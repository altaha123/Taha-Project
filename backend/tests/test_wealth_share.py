"""
Wealth desk: sharing a desk, moving it to another email, and the backup file.

What must never happen here, and would never raise if it did:
  · a desk handed to an address nobody controls, or to somebody who never
    said yes, because the owner mistyped one letter;
  · a move that carries the clients across and leaves their ledgers behind;
  · a viewer who can book a trade, or a partner who can give the desk away;
  · a stranger reading a desk by putting its number in the address;
  · a restore that overwrites the book it was meant to add to;
  · a single row of anybody's ledger lost along the way.
"""
import datetime as dt
import json
import os
import tempfile

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

import accounts
import wealth as W
import wealth_share as WS


@pytest.fixture(autouse=True)
def fresh_db():
    with tempfile.TemporaryDirectory() as d:
        accounts.reset_for_tests(os.path.join(d, "accounts.db"))
        yield
        accounts.reset_for_tests(os.path.join(d, "accounts.db"))


@pytest.fixture
def routes(monkeypatch):
    import wealth_routes
    monkeypatch.setattr(wealth_routes, "QUOTES", {})
    return wealth_routes


@pytest.fixture
def http(routes):
    app = FastAPI()
    app.include_router(routes.router)
    return TestClient(app)


def person(email):
    done = accounts.complete_login(accounts.start_login(email)["token"])
    return {"Authorization": "Bearer " + done["session"]}, accounts.user_for_session(done["session"])


def days_ago(n):
    return (W.today() - dt.timedelta(days=n)).isoformat()


def a_desk(uid, name="Nadia Rahman"):
    W.save_desk(uid, {"display_name": name, "firm": "Rahman Wealth", "reg_kind": "pms",
                      "registration": "INP000001234", "terms": {"share_pct": 20}})
    c1 = W.create_client(uid, {"name": "Ayesha Kapoor", "code": "AK-01", "since": days_ago(500),
                               "goal": {"name": "Retire", "amount": 5000000, "by": "2040-03-31"}})
    c2 = W.create_client(uid, {"name": "Rohan Shah", "code": "RS-02", "since": days_ago(300)})
    rec = W.create_rec(uid, {"symbol": "TCS", "action": "buy", "price": 3000, "target": 3600, "stop": 2700,
                             "on_date": days_ago(200)})
    W.add_events(uid, c1["id"], [
        {"kind": "deposit", "on_date": days_ago(500), "amount": 1000000},
        {"kind": "buy", "on_date": days_ago(200), "symbol": "TCS", "qty": 100, "price": 3010,
         "rec_id": rec["id"], "rec_price": 3000},
        {"kind": "sell", "on_date": days_ago(20), "symbol": "TCS", "qty": 40, "price": 3400}])
    W.add_events(uid, c2["id"], [{"kind": "buy", "on_date": days_ago(100), "symbol": "UNLISTED", "qty": 10, "price": 500}])
    W.set_price(uid, "UNLISTED", 650)
    W.record_past(uid, c1["id"], {"period_end": days_ago(90), "level": 20000, "amount": 4000, "status": "paid",
                                  "paid_on": days_ago(80)})
    return c1, c2, rec


def snapshot(uid):
    """Everything on a desk that must survive a move, without the ids of the
    account it sits on."""
    d = W.load(uid)
    return {
        "clients": sorted((c["name"], c["since"], json.dumps(c["terms"], sort_keys=True), json.dumps(c["goal"]))
                          for c in d["clients"]),
        "events": sorted((e["kind"], e["symbol"] or "", e["qty"] or 0, e["price"] or 0, e["amount"] or 0,
                          e["on_date"], e["rec_price"] or 0, bool(e["rec_id"]))
                         for evs in d["events"].values() for e in evs),
        "settlements": sorted((s["period_end"], s["amount"], s["status"]) for ss in d["settlements"].values()
                              for s in ss),
        "recs": sorted((r["symbol"], r["price"], r["target"]) for r in d["recs"]),
        "prices": sorted((s, p["price"]) for s, p in d["prices"].items()),
    }


# ── Access ───────────────────────────────────────────────────────────────

def test_a_desk_is_shared_by_email_and_a_gmail_address_is_one_inbox_however_it_is_typed():
    _, owner = person("nadia@example.com")
    a_desk(owner["id"])
    m = WS.add_member(owner["id"], {"email": "First.Last+work@Gmail.com", "role": "partner"}, owner["email"])
    assert m["role"] == "partner"
    assert WS.role_for(owner["id"], "firstlast@gmail.com") == "partner"
    assert WS.role_for(owner["id"], "somebody@else.com") is None
    # Asking again changes the role and does not add a second seat.
    WS.add_member(owner["id"], {"email": "firstlast@gmail.com", "role": "viewer"})
    assert [x["role"] for x in WS.members(owner["id"])] == ["viewer"]
    desks = WS.desks_for("first.last@gmail.com")
    assert [(d["owner_id"], d["role"], d["clients"]) for d in desks] == [(owner["id"], "viewer", 2)]
    with pytest.raises(ValueError):
        WS.add_member(owner["id"], {"email": "nadia@example.com", "role": "viewer"})
    with pytest.raises(ValueError):
        WS.add_member(owner["id"], {"email": "x@example.com", "role": "owner"})


def test_a_viewer_reads_a_partner_writes_and_only_the_owner_shares_or_moves(http):
    oh, owner = person("nadia@example.com")
    vh, _ = person("viewer@example.com")
    ph, _ = person("partner@example.com")
    sh, _ = person("stranger@example.com")
    c1, _, _ = a_desk(owner["id"])
    assert http.post("/wealth/share/members", headers=oh, json={"email": "viewer@example.com", "role": "viewer"}).status_code == 200
    assert http.post("/wealth/share/members", headers=oh, json={"email": "partner@example.com", "role": "partner"}).status_code == 200
    q = {"desk": owner["id"]}

    book = http.get("/wealth/book", headers=vh, params=q)
    assert book.status_code == 200
    assert book.json()["access"] == {"role": "viewer", "owner_id": owner["id"], "me": "viewer@example.com",
                                     "can_write": False, "owner": False}
    assert len(book.json()["clients"]) == 2
    # A viewer changes nothing, by any route.
    for method, path, body in (("post", "/wealth/clients", {"name": "Sneaked In"}),
                               ("post", f"/wealth/clients/{c1['id']}/events", {"kind": "deposit", "on_date": days_ago(1), "amount": 5}),
                               ("delete", f"/wealth/clients/{c1['id']}", None),
                               ("put", "/wealth/prices", {"symbol": "TCS", "price": 1})):
        r = http.request(method.upper(), path, headers=vh, params=q, json=body)
        assert r.status_code == 403, (path, r.text)
    assert len(W.load(owner["id"])["clients"]) == 2

    # A partner works the desk...
    r = http.post("/wealth/clients", headers=ph, params=q, json={"name": "Brought By Partner"})
    assert r.status_code == 200
    assert "Brought By Partner" in [c["name"] for c in W.load(owner["id"])["clients"]]
    # ...but cannot share it, move it, back it up, restore into it, rename it or close it.
    for method, path, body in (("get", "/wealth/share", None),
                               ("post", "/wealth/share/members", {"email": "friend@example.com", "role": "partner"}),
                               ("post", "/wealth/share/transfer", {"email": "partner@example.com"}),
                               ("get", "/wealth/backup.json", None),
                               ("post", "/wealth/restore", {"backup": {}}),
                               ("put", "/wealth/desk", {"display_name": "Mine Now"}),
                               ("post", "/wealth/terms/apply", {"terms": {"share_pct": 50}}),
                               ("delete", "/wealth/desk", {"confirm": "DELETE"})):
        r = http.request(method.upper(), path, headers=ph, params=q, json=body)
        assert r.status_code == 403, (path, r.status_code, r.text)
    assert W.get_desk(owner["id"])["display_name"] == "Nadia Rahman"
    assert all(c["terms"]["share_pct"] == 20 for c in W.load(owner["id"])["clients"])
    assert not W.has_desk(accounts.user_for_session(ph["Authorization"].split()[1])["id"])
    # The owner changes one term for everybody, in one request.
    r = http.post("/wealth/terms/apply", headers=oh, json={"terms": {"basis": "realised"}})
    assert r.status_code == 200 and r.json()["clients"] == 3
    assert {c["terms"]["basis"] for c in W.load(owner["id"])["clients"]} == {"realised"}

    # Somebody the desk was never shared with cannot tell it exists.
    assert http.get("/wealth/book", headers=sh, params=q).status_code == 404
    assert http.get("/wealth/activity", headers=sh, params=q).status_code == 404
    # The trail names who did what.
    acts = http.get("/wealth/activity", headers=oh).json()["activity"]
    assert ("partner@example.com", "Added a client", "Brought By Partner") in [(a["actor"], a["verb"], a["detail"]) for a in acts]

    # Access taken away is gone at the next request.
    mid = [m for m in WS.members(owner["id"]) if m["email"] == "viewer@example.com"][0]["id"]
    assert http.delete(f"/wealth/share/members/{mid}", headers=oh).status_code == 200
    assert http.get("/wealth/book", headers=vh, params=q).status_code == 404


def test_the_desk_list_says_which_desks_i_can_open_and_a_member_can_leave(http):
    oh, owner = person("nadia@example.com")
    ph, _ = person("partner@example.com")
    a_desk(owner["id"])
    WS.add_member(owner["id"], {"email": "partner@example.com", "role": "partner"})
    info = http.get("/wealth/desk", headers=ph).json()
    assert info["desk"] is None
    assert [(d["owner_id"], d["display_name"], d["role"]) for d in info["desks"]] == [(owner["id"], "Nadia Rahman", "partner")]
    assert http.post("/wealth/share/leave", headers=ph, json={"owner_id": owner["id"]}).status_code == 200
    assert http.get("/wealth/desk", headers=ph).json()["desks"] == []
    assert len(W.load(owner["id"])["clients"]) == 2          # leaving took nothing with it


# ── Moving a desk ────────────────────────────────────────────────────────

def test_a_move_is_an_offer_and_nothing_moves_until_it_is_accepted():
    _, owner = person("nadia@example.com")
    _, other = person("new@example.com")
    a_desk(owner["id"])
    before = snapshot(owner["id"])
    with pytest.raises(ValueError):                       # to itself
        WS.start_transfer(owner["id"], {"email": "nadia@example.com"})
    with pytest.raises(ValueError):                       # typed twice, differently
        WS.start_transfer(owner["id"], {"email": "new@example.com", "confirm_email": "nwe@example.com"})
    t = WS.start_transfer(owner["id"], {"email": "new@example.com", "confirm_email": "new@example.com"})
    assert t["status"] == "pending" and t["counts"]["clients"] == 2
    assert snapshot(owner["id"]) == before and not W.has_desk(other["id"])
    with pytest.raises(ValueError):                       # one offer at a time
        WS.start_transfer(owner["id"], {"email": "third@example.com"})
    assert [x["id"] for x in WS.incoming("new@example.com")] == [t["id"]]
    assert WS.incoming("third@example.com") == []
    WS.cancel_transfer(owner["id"])
    assert WS.incoming("new@example.com") == []
    assert snapshot(owner["id"]) == before


def test_only_the_person_it_was_offered_to_can_accept_or_decline():
    _, owner = person("nadia@example.com")
    _, other = person("new@example.com")
    _, thief = person("thief@example.com")
    a_desk(owner["id"])
    t = WS.start_transfer(owner["id"], {"email": "new@example.com"})
    with pytest.raises(LookupError):
        WS.accept_transfer(t["id"], thief)
    with pytest.raises(LookupError):
        WS.decline_transfer(t["id"], "thief@example.com")
    assert W.has_desk(owner["id"]) and not W.has_desk(thief["id"])
    WS.decline_transfer(t["id"], "new@example.com")
    with pytest.raises(LookupError):                      # declined is final
        WS.accept_transfer(t["id"], other)
    assert W.has_desk(owner["id"])


def test_accepting_moves_every_row_and_loses_none():
    _, owner = person("nadia@example.com")
    _, other = person("new@example.com")
    a_desk(owner["id"])
    WS.add_member(owner["id"], {"email": "assistant@example.com", "role": "viewer"})
    WS.log(owner["id"], "nadia@example.com", "Added a client", "Ayesha Kapoor")
    before = snapshot(owner["id"])
    conn = W._conn()
    rows_before = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                   for t in ("wm_clients", "wm_events", "wm_settlements", "wm_recs", "wm_prices")}
    t = WS.start_transfer(owner["id"], {"email": "new@example.com", "keep_role": "viewer"})
    out = WS.accept_transfer(t["id"], other)
    assert out["moved"]["clients"] == 2 and out["moved"]["entries"] == 4 and not out["moved"]["merged"]

    assert snapshot(other["id"]) == before
    assert [c["goal"]["amount"] for c in W.load(other["id"])["clients"] if c["goal"]] == [5000000.0]
    assert WS.history(other["id"], "new@example.com")[0]["moved"]["clients"] == 2
    assert W.get_desk(other["id"])["display_name"] == "Nadia Rahman"
    assert not W.has_desk(owner["id"]) and W.load(owner["id"]) is None
    # Not one row was created or destroyed: the same rows, on another account.
    for table, n in rows_before.items():
        assert conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == n
        assert conn.execute(f"SELECT COUNT(*) FROM {table} WHERE user_id=?", (owner["id"],)).fetchone()[0] == 0
    # A trade still points at the call it was booked on.
    d = W.load(other["id"])
    rec_ids = {r["id"] for r in d["recs"]}
    linked = [e for evs in d["events"].values() for e in evs if e["rec_id"]]
    assert linked and all(e["rec_id"] in rec_ids for e in linked)
    # The book still opens and adds up on the new account.
    book = W.compute_book(d, {})
    assert book["totals"]["clients"] == 2 and not any(c["errors"] for c in book["clients"])
    # The old owner kept the seat they asked for. The person THEY had let in
    # did not come across: who opens this desk is now the new owner's say.
    assert WS.role_for(other["id"], "nadia@example.com") == "viewer"
    assert WS.role_for(other["id"], "assistant@example.com") is None
    assert out["moved"]["access_ended"] == ["assistant@example.com"] and out["moved"]["kept"] == "viewer"
    assert conn.execute("SELECT COUNT(*) FROM wm_members WHERE user_id=?", (owner["id"],)).fetchone()[0] == 0
    assert WS.incoming("new@example.com") == []
    assert any(a["verb"] == "Took over the desk" for a in WS.activity(other["id"]))
    assert any(a["detail"] == "Ayesha Kapoor" for a in WS.activity(other["id"]))   # the trail came too


def test_moving_onto_an_account_that_has_a_desk_merges_and_never_overwrites():
    _, owner = person("nadia@example.com")
    _, other = person("new@example.com")
    a_desk(owner["id"])
    a_desk(other["id"], name="Their Own Desk")            # same client codes, on purpose
    W.set_price(other["id"], "UNLISTED", 700)
    mine_before, theirs = snapshot(other["id"]), snapshot(owner["id"])
    t = WS.start_transfer(owner["id"], {"email": "new@example.com"})
    with pytest.raises(ValueError):                       # not without saying merge
        WS.accept_transfer(t["id"], other)
    assert snapshot(other["id"]) == mine_before and snapshot(owner["id"]) == theirs
    out = WS.accept_transfer(t["id"], other, merge=True)
    assert out["moved"]["merged"] and out["moved"]["renamed"] == {"AK-01": "AK-01-2", "RS-02": "RS-02-2"}
    assert out["moved"]["profile"]["display_name"] == "Nadia Rahman"   # the incoming profile is on the record
    d = W.load(other["id"])
    assert d["desk"]["display_name"] == "Their Own Desk"
    assert len(d["clients"]) == 4 and len({c["code"] for c in d["clients"]}) == 4
    after = snapshot(other["id"])
    assert after["events"] == sorted(mine_before["events"] + theirs["events"])
    assert after["settlements"] == sorted(mine_before["settlements"] + theirs["settlements"])
    assert d["prices"]["UNLISTED"]["price"] == 700        # the price already set here stands
    assert not W.has_desk(owner["id"])


def test_a_merge_lets_nobody_into_the_clients_the_receiver_already_had():
    """The sender picks a partner and asks to stay a partner, then offers a
    one-client desk to somebody who runs a real one. Accepting must not hand
    either of them the receiver's own clients."""
    _, sender = person("sender@example.com")
    _, victim = person("victim@example.com")
    W.save_desk(sender["id"], {"display_name": "Sender"})
    W.create_client(sender["id"], {"name": "Bait"})
    WS.add_member(sender["id"], {"email": "mallory@example.com", "role": "partner"})
    a_desk(victim["id"], name="Victim's Desk")
    t = WS.start_transfer(sender["id"], {"email": "victim@example.com", "keep_role": "partner"})
    assert WS.incoming("victim@example.com")[0]["seats"] == 1          # the receiver is told somebody was let in
    out = WS.accept_transfer(t["id"], victim, merge=True)
    assert out["moved"]["kept"] == "" and out["moved"]["access_ended"] == ["mallory@example.com"]
    assert WS.role_for(victim["id"], "mallory@example.com") is None
    assert WS.role_for(victim["id"], "sender@example.com") is None
    assert WS.members(victim["id"]) == [] and WS.desks_for("mallory@example.com") == []
    assert len(W.load(victim["id"])["clients"]) == 3


def test_the_old_owner_keeps_a_seat_only_when_the_new_owner_says_so():
    def move(keep, merge=False):
        n = move.n = getattr(move, "n", 0) + 1
        _, a = person(f"from{n}@example.com")
        _, b = person(f"to{n}@example.com")
        W.save_desk(a["id"], {"display_name": "From"})
        W.create_client(a["id"], {"name": "Somebody"})
        if merge:
            W.save_desk(b["id"], {"display_name": "To"})
        t = WS.start_transfer(a["id"], {"email": b["email"], "keep_role": "partner"})
        WS.accept_transfer(t["id"], b, merge=merge, keep=keep)
        return WS.role_for(b["id"], a["email"])
    assert move(None) == "partner"                # a plain move: as the offer said
    assert move(False) is None                    # refused
    assert move(True) == "partner"
    assert move(None, merge=True) is None         # a merge: only on a plain yes
    assert move(True, merge=True) == "partner"


def test_an_offer_withdrawn_while_it_is_being_accepted_moves_nothing(monkeypatch):
    _, owner = person("nadia@example.com")
    _, other = person("new@example.com")
    a_desk(owner["id"])
    t = WS.start_transfer(owner["id"], {"email": "new@example.com"})
    real = WS._pending_for

    def withdrawn_just_after_the_check(conn, tid, email):
        row = real(conn, tid, email)              # still pending when read...
        WS.cancel_transfer(owner["id"])           # ...and withdrawn before anything moves
        return row
    monkeypatch.setattr(WS, "_pending_for", withdrawn_just_after_the_check)
    with pytest.raises(LookupError):
        WS.accept_transfer(t["id"], other)
    assert W.has_desk(owner["id"]) and not W.has_desk(other["id"])
    assert len(W.load(owner["id"])["clients"]) == 2
    assert W._conn().execute("SELECT status FROM wm_transfers WHERE id=?", (t["id"],)).fetchone()[0] == "cancelled"


def test_a_client_code_made_free_is_still_a_code():
    _, owner = person("nadia@example.com")
    W.save_desk(owner["id"], {"display_name": "Nadia"})
    conn = W._conn()
    long = "ABCDEFGHIJKLMNOP"                     # sixteen characters, the most a code can be
    taken = {long} | {f"{long[:16 - len(f'-{n}')]}-{n}" for n in range(2, 120)}
    code = WS._free_code(conn, owner["id"], long, taken)
    assert len(code) <= 16 and code not in taken and W._CODE_RE.match(code)


def test_the_move_works_through_the_routes_and_the_new_owner_sees_the_offer(http):
    oh, owner = person("nadia@example.com")
    nh, new = person("new@example.com")
    a_desk(owner["id"])
    r = http.post("/wealth/share/transfer", headers=oh, json={"email": "new@example.com", "confirm_email": "new@example.com", "keep_role": "partner"})
    assert r.status_code == 200
    info = http.get("/wealth/desk", headers=nh).json()
    assert info["desk"] is None and info["incoming"][0]["desk"]["display_name"] == "Nadia Rahman"
    assert info["incoming"][0]["counts"]["clients"] == 2
    tid = info["incoming"][0]["id"]
    assert http.post(f"/wealth/share/transfer/{tid}/accept", headers=oh, json={}).status_code == 404   # not the owner's to accept
    assert http.post(f"/wealth/share/transfer/{tid}/accept", headers=nh, json={"keep": True}).status_code == 200
    assert http.get("/wealth/book", headers=nh).json()["totals"]["clients"] == 2
    assert http.get("/wealth/book", headers=oh).status_code == 403                 # the old account has no desk of its own now
    again = http.get("/wealth/book", headers=oh, params={"desk": new["id"]})       # but kept a partner's seat
    assert again.status_code == 200 and again.json()["access"]["role"] == "partner"


def test_closing_a_desk_withdraws_its_offer_and_its_seats():
    _, owner = person("nadia@example.com")
    a_desk(owner["id"])
    WS.add_member(owner["id"], {"email": "viewer@example.com", "role": "viewer"})
    WS.start_transfer(owner["id"], {"email": "new@example.com"})
    W.delete_desk(owner["id"])
    assert WS.incoming("new@example.com") == [] and WS.desks_for("viewer@example.com") == []
    assert WS.role_for(owner["id"], "viewer@example.com") is None


# ── The backup file ──────────────────────────────────────────────────────

def test_a_backup_restored_on_a_new_account_is_the_same_desk():
    _, owner = person("nadia@example.com")
    _, other = person("new@example.com")
    a_desk(owner["id"])
    first = W.load(owner["id"])["clients"][0]
    W.update_client(owner["id"], first["id"], {"stock_limit_pct": 13.25, "report_comment": "Client review."})
    doc = json.loads(json.dumps(WS.export_desk(owner["id"])))     # as it would travel: through a file
    out = WS.import_desk(other["id"], doc)
    assert out == {"clients": 2, "entries": 4, "calls": 1, "settlements": 1, "prices": 1, "desk_created": True}
    assert snapshot(other["id"]) == snapshot(owner["id"])
    assert W.get_desk(other["id"])["registration"] == "INP000001234"
    # The original is untouched: a backup is a copy.
    assert len(W.load(owner["id"])["clients"]) == 2
    # The copy's trades point at the copy's calls, not the original's.
    mine, theirs = W.load(other["id"]), W.load(owner["id"])
    restored = next(c for c in mine["clients"] if c["code"] == first["code"])
    assert restored["stock_limit_pct"] == 13.25
    assert restored["report_comment"] == {"text": "Client review.", "on": W.today().isoformat()}
    assert {r["id"] for r in mine["recs"]}.isdisjoint({r["id"] for r in theirs["recs"]})
    assert all(e["rec_id"] in {r["id"] for r in mine["recs"]}
               for evs in mine["events"].values() for e in evs if e["rec_id"])


def test_a_restore_adds_to_a_desk_and_changes_nothing_already_on_it():
    _, owner = person("nadia@example.com")
    a_desk(owner["id"])
    before = snapshot(owner["id"])
    doc = WS.export_desk(owner["id"])
    WS.import_desk(owner["id"], doc)
    d = W.load(owner["id"])
    assert len(d["clients"]) == 4 and len({c["code"] for c in d["clients"]}) == 4
    after = snapshot(owner["id"])
    assert after["events"] == sorted(before["events"] * 2)
    assert d["desk"]["display_name"] == "Nadia Rahman"


def test_a_file_that_is_not_a_backup_or_is_broken_writes_nothing():
    _, owner = person("nadia@example.com")
    _, other = person("new@example.com")
    a_desk(owner["id"])
    doc = WS.export_desk(owner["id"])
    before = snapshot(owner["id"])
    for bad in (None, {}, {"format": "something-else", "clients": []}, {"format": WS.BACKUP_FORMAT, "version": 99, "clients": []}):
        with pytest.raises(ValueError):
            WS.import_desk(owner["id"], bad)
    broken = json.loads(json.dumps(doc))
    broken["clients"][1]["events"][0]["qty"] = -5          # the second client, so the first has been read already
    with pytest.raises(ValueError):
        WS.import_desk(owner["id"], broken)
    assert snapshot(owner["id"]) == before
    with pytest.raises(ValueError):
        WS.import_desk(other["id"], broken)
    assert not W.has_desk(other["id"])                      # a failed restore does not leave an empty desk behind


def test_a_backup_is_held_to_what_the_desk_itself_would_accept():
    """A restore is a way to type a whole ledger in at once, so it gets the
    checks typing gets. Each of these would otherwise be stored and then
    break the client it landed on."""
    _, owner = person("nadia@example.com")
    _, other = person("new@example.com")
    a_desk(owner["id"])
    good = json.loads(json.dumps(WS.export_desk(owner["id"])))
    before = snapshot(owner["id"])

    def broken(change):
        doc = json.loads(json.dumps(good))
        change(doc)
        return doc

    tomorrow = (W.today() + dt.timedelta(days=1)).isoformat()
    cases = {
        "a sale of shares never bought": lambda d: d["clients"][0]["events"].append(
            {"kind": "sell", "on_date": days_ago(5), "symbol": "NEVER", "qty": 50, "price": 10}),
        "money out that was never in": lambda d: d["clients"][1]["events"].append(
            {"kind": "withdrawal", "on_date": days_ago(5), "amount": 9e10}),
        "a settlement in the future": lambda d: d["clients"][0]["settlements"][0].update(period_end=tomorrow),
        "a settlement that ends before it starts": lambda d: d["clients"][0]["settlements"][0].update(
            period_start=days_ago(10), period_end=days_ago(20)),
        "a negative bill": lambda d: d["clients"][0]["settlements"][0].update(amount=-5),
        "a high-water mark nobody could reach": lambda d: d["clients"][0]["settlements"][0].update(level_total=1e13),
        "settlements that are not a list": lambda d: d["clients"][0].update(settlements=5),
        "more settlements than a lifetime": lambda d: d["clients"][0].update(
            settlements=[d["clients"][0]["settlements"][0]] * (WS.MAX_SETTLEMENTS + 1)),
        "a version that is not a number": lambda d: d.update(version=[1]),
        "a price dated nonsense": lambda d: d["prices"][0].update(as_of="not a date"),
    }
    for what, change in cases.items():
        with pytest.raises(ValueError):
            WS.import_desk(owner["id"], broken(change))
        assert snapshot(owner["id"]) == before, what
        with pytest.raises(ValueError):
            WS.import_desk(other["id"], broken(change))
        assert not W.has_desk(other["id"]), f"{what}: left an empty desk behind"
    # A working that is too large to be one is dropped; the settlement is kept.
    fat = broken(lambda d: d["clients"][0]["settlements"][0].update(detail={"x": "y" * (WS.MAX_DETAIL + 1)}))
    WS.import_desk(other["id"], fat)
    assert [s["detail"] for ss in W.load(other["id"])["settlements"].values() for s in ss] == [{}]


def test_closing_a_desk_that_arrived_by_a_move_keeps_nothing_about_it():
    _, owner = person("nadia@example.com")
    _, other = person("new@example.com")
    a_desk(owner["id"])
    t = WS.start_transfer(owner["id"], {"email": "new@example.com"})
    WS.accept_transfer(t["id"], other)
    assert WS.history(other["id"], "new@example.com")[0]["moved"]["profile"]["display_name"] == "Nadia Rahman"
    W.delete_desk(other["id"])
    assert WS.history(other["id"], "new@example.com")[0]["moved"] is None


def test_the_backup_route_is_the_owners_and_restore_goes_into_my_own_desk(http):
    oh, owner = person("nadia@example.com")
    nh, new = person("new@example.com")
    a_desk(owner["id"])
    doc = http.get("/wealth/backup.json", headers=oh).json()
    assert doc["format"] == WS.BACKUP_FORMAT and len(doc["clients"]) == 2
    assert http.get("/wealth/backup.json", headers=nh).status_code == 403          # no desk
    r = http.post("/wealth/restore", headers=nh, json={"backup": doc})
    assert r.status_code == 200 and r.json()["desk_created"]
    assert http.get("/wealth/book", headers=nh).json()["totals"]["clients"] == 2
    assert http.post("/wealth/restore", headers=nh, json={"backup": {"nope": 1}}).status_code == 400
