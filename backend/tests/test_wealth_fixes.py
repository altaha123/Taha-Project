"""
Wealth desk: regressions for the money-maths fixes.

Each test here pins a quiet wrong number: a pasted price cut at its
thousands comma, a "Stock" column read as a sale, a past day valued with
today's share count, a retried request that doubles a trade.
"""
import datetime as dt
import os
import tempfile

import pytest

import accounts
import wealth as W


@pytest.fixture(autouse=True)
def fresh_db():
    with tempfile.TemporaryDirectory() as d:
        accounts.reset_for_tests(os.path.join(d, "accounts.db"))
        yield
        accounts.reset_for_tests(os.path.join(d, "accounts.db"))


def person(email):
    done = accounts.complete_login(accounts.start_login(email)["token"])
    return accounts.user_for_session(done["session"])


def days_ago(n):
    return (W.today() - dt.timedelta(days=n)).isoformat()


def quote(sym, ltp, prev=None, closes=None, dates=None):
    return {"symbol": sym, "ltp": ltp, "prev_close": prev or ltp, "change_pct": 0.0,
            "spark": closes or [], "spark_dates": dates or [], "name": sym.title(), "sector": "Tests"}


def desk(uid, **terms):
    return W.save_desk(uid, {"display_name": "Nadia Rahman", "reg_kind": "pms",
                             "registration": "INP000001234", "terms": terms})


def client(uid, **kw):
    return W.create_client(uid, dict({"name": "Ayesha Kapoor", "since": days_ago(400)}, **kw))


# ── Paste import ─────────────────────────────────────────────────────────

def test_a_quoted_price_with_a_thousands_comma_is_read_whole():
    rows = W.parse_import('Symbol,Qty,Price\nTCS,10,"3,500.50"\n"INFY","1,000","1,500"')
    assert [(r["symbol"], r["qty"], r["price"]) for r in rows] == \
        [("TCS", 10, 3500.5), ("INFY", 1000, 1500)]
    bare = W.parse_import('TCS,10,"3,500.50"')
    assert (bare[0]["qty"], bare[0]["price"]) == (10, 3500.5)
    semi = W.parse_import('Symbol;Qty;Price\nTCS;10;"3,500.50"')
    assert semi[0]["price"] == 3500.5


def test_an_unquoted_thousands_comma_is_refused_not_cut():
    # TCS,10,3,500.50 under a three-column header used to import at a price of 3.
    with pytest.raises(ValueError, match="Row 1"):
        W.parse_import("Symbol,Qty,Price\nTCS,10,3,500.50")
    # Trailing empty cells are not extra values.
    assert W.parse_import("Symbol,Qty,Price\nTCS,10,3500,,")[0]["price"] == 3500


def test_only_the_words_for_a_sale_make_a_sale():
    words = ("sell", "Sold", "S", "SALE", "buy", "Bought", "b", "Purchase", "")
    text = "Symbol,Type,Qty,Price\n" + "\n".join(f"TCS,{w},10,3500" for w in words)
    assert [r["kind"] for r in W.parse_import(text)] == ["sell"] * 4 + ["buy"] * 5
    for word in ("Stock", "Equity", "short", "SIP"):
        with pytest.raises(ValueError, match="Row 2"):
            W.parse_import(f"Symbol,Type,Qty,Price\nINFY,buy,5,1500\nTCS,{word},10,3500")


# ── A past day is valued with that day's shares at that day's price ──────
# The quote history is split-adjusted: after a 1:1 bonus every earlier close
# is halved. The ledger on an earlier day holds the pre-bonus share count, so
# the two multiplied together halved the past and drew a 100% jump.

def bonus_book(closes_before=50.0, manual=False):
    """1,000 TCS bought at 100; a 1:1 bonus five days ago; 50 a share now."""
    u = person("nadia@example.com")
    desk(u["id"], share_pct=20, fixed_pct=0, hurdle_pct=0, gst_pct=0)
    c = client(u["id"])
    W.add_events(u["id"], c["id"], [
        {"kind": "buy", "symbol": "TCS", "qty": 1000, "price": 100, "on_date": days_ago(60)},
        {"kind": "split", "symbol": "TCS", "qty": 2, "on_date": days_ago(5)}])
    if manual:
        W.set_price(u["id"], "TCS", 50)
    dates = [days_ago(n) for n in range(20, -1, -1)]
    closes = [closes_before if d < days_ago(5) else 50.0 for d in dates]
    return u, c, {"TCS": quote("TCS", 50, closes=closes, dates=dates)}


def test_a_bonus_does_not_halve_the_days_before_it():
    u, c, quotes = bonus_book()
    book = W.compute_book(W.load(u["id"]), quotes)
    spark = book["clients"][0]["spark"]
    # 1,000 shares at 100 before the bonus, 2,000 at 50 after: 1,00,000 throughout.
    assert spark["values"] == [100000.0] * len(spark["dates"]) and len(spark["dates"]) == 21
    assert book["spark"]["values"] == spark["values"]
    assert book["clients"][0]["value"] == 100000


def test_a_settlement_dated_before_a_bonus_is_valued_at_the_price_that_traded():
    u, c, quotes = bonus_book()
    done = W.settle(u["id"], c["id"], quotes, as_of=days_ago(10))
    # Bought at 100, trading at 100 ten days ago: no profit, and no loss of 50,000.
    assert done["level_total"] == 0 and done["computed"] == 0


def test_a_history_that_is_not_adjusted_is_left_as_it_is():
    """Where the closes themselves step down by the bonus on its day, they
    are already the prices that traded, and are not multiplied again."""
    u, c, quotes = bonus_book(closes_before=100.0)
    spark = W.compute_book(W.load(u["id"]), quotes)["clients"][0]["spark"]
    assert spark["values"] == [100000.0] * 21
    assert W.settle(u["id"], c["id"], quotes, as_of=days_ago(10))["level_total"] == 0


def test_a_hand_set_price_still_stands_for_every_date():
    u, c, quotes = bonus_book(manual=True)
    spark = W.compute_book(W.load(u["id"]), quotes)["clients"][0]["spark"]
    assert spark["values"][-1] == 100000.0 and spark["values"][0] == 50000.0


# ── A request that arrives twice is written once ─────────────────────────

BUY = {"kind": "buy", "symbol": "TCS", "qty": 10, "price": 3500, "on_date": None}


def test_a_retried_request_does_not_double_the_trade():
    u = person("nadia@example.com")
    desk(u["id"])
    c, other = client(u["id"]), client(u["id"], name="Bilal Shah")
    buy = dict(BUY, on_date=days_ago(3))
    first = W.add_events(u["id"], c["id"], [buy, dict(buy, symbol="INFY")], idem_key="req-0001-abcd")
    again = W.add_events(u["id"], c["id"], [buy, dict(buy, symbol="INFY")], idem_key="req-0001-abcd")
    assert first["added"] == 2 and "duplicate" not in first
    assert again == {"ids": first["ids"], "added": 0, "warning": None, "duplicate": True}
    assert len(W.load(u["id"])["events"][c["id"]]) == 2
    # Another request, or the same name on another client, is its own.
    assert W.add_events(u["id"], c["id"], [buy], idem_key="req-0002-abcd")["added"] == 1
    assert W.add_events(u["id"], other["id"], [buy], idem_key="req-0001-abcd")["added"] == 1
    # Without a name nothing is assumed: two identical trades are two trades.
    W.add_events(u["id"], other["id"], [buy])
    W.add_events(u["id"], other["id"], [buy])
    assert len(W.load(u["id"])["events"][other["id"]]) == 3
    pasted = W.import_rows(u["id"], c["id"], "ITC,5,400", idem_key="paste-0001-abcd")
    assert pasted["added"] == 1
    assert W.import_rows(u["id"], c["id"], "ITC,5,400", idem_key="paste-0001-abcd")["duplicate"] is True


def test_a_refused_entry_writes_nothing_and_leaves_no_lock_behind():
    u = person("nadia@example.com")
    desk(u["id"])
    c = client(u["id"])
    sell = {"kind": "sell", "symbol": "TCS", "qty": 10, "price": 3500, "on_date": days_ago(1)}
    with pytest.raises(ValueError, match="only 0 were held"):
        W.add_events(u["id"], c["id"], [dict(BUY, on_date=days_ago(3), symbol="INFY"), sell], idem_key="req-0003-abcd")
    assert W._conn().in_transaction is False
    assert W.load(u["id"])["events"][c["id"]] == []
    with pytest.raises(ValueError, match="reference"):
        W.add_events(u["id"], c["id"], [dict(BUY, on_date=days_ago(3))], idem_key="x y")
    # The name was never used, so the corrected request goes through under it.
    assert W.add_events(u["id"], c["id"], [dict(BUY, on_date=days_ago(3))], idem_key="req-0003-abcd")["added"] == 1


def test_a_ledger_made_before_request_names_existed_gains_the_column():
    import sqlite3
    path = accounts._state["path"]
    raw = sqlite3.connect(path)
    raw.execute("CREATE TABLE wm_events (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, "
                "client_id INTEGER NOT NULL, kind TEXT NOT NULL, symbol TEXT, qty REAL, price REAL, "
                "amount REAL, charges REAL NOT NULL DEFAULT 0, rec_id INTEGER, rec_price REAL, "
                "on_date TEXT NOT NULL, note TEXT, created_at TEXT NOT NULL)")
    raw.execute("INSERT INTO wm_events(user_id, client_id, kind, amount, on_date, created_at) "
                "VALUES(99, 99, 'deposit', 500, '2025-01-01', '2025-01-01')")
    raw.commit()
    raw.close()
    accounts.reset_for_tests(path)
    u = person("nadia@example.com")
    desk(u["id"])
    c = client(u["id"])
    assert W.add_events(u["id"], c["id"], [dict(BUY, on_date=days_ago(3))], idem_key="req-0004-abcd")["added"] == 1
    conn = W._conn()
    assert conn.execute("SELECT amount, idem_key FROM wm_events WHERE user_id=99").fetchone()[:] == (500, None)
    accounts.reset_for_tests(path)             # a second open changes nothing
    assert "idem_key" in {r["name"] for r in W._conn().execute("PRAGMA table_info(wm_events)")}


# ── The client portal ────────────────────────────────────────────────────

def test_the_portal_finds_a_client_however_many_others_are_shared(monkeypatch):
    """The address was matched after the first 500 portal clients were taken,
    so the 501st client to be shared a portfolio saw nothing."""
    monkeypatch.setattr(W, "MAX_CLIENTS", 10 ** 6)       # many desks' worth, on one for brevity
    u = person("nadia@example.com")
    desk(u["id"])
    first = client(u["id"], email="first@example.com", portal=True)
    conn = W._conn()
    cols = [r["name"] for r in conn.execute("PRAGMA table_info(wm_clients)") if r["name"] != "id"]
    pick = ", ".join(":code" if c == "code" else ":email" if c == "email" else c for c in cols)
    with conn:
        for i in range(520):
            conn.execute(f"INSERT INTO wm_clients({', '.join(cols)}) SELECT {pick} FROM wm_clients WHERE id=:id",
                         {"code": f"F{i}", "email": f"filler{i}@gmail.com", "id": first["id"]})
    last = client(u["id"], name="Zoya Khan", email="zoya.khan@gmail.com", portal=True)
    assert conn.execute("SELECT COUNT(*) FROM wm_clients WHERE portal=1").fetchone()[0] == 522
    assert [e["client"]["id"] for e in W.shared_with("zoyakhan+home@gmail.com")] == [last["id"]]
    assert [e["client"]["id"] for e in W.shared_with("Zoya.Khan@gmail.com")] == [last["id"]]
    assert [e["client"]["id"] for e in W.shared_with("first@example.com")] == [first["id"]]
    assert W.shared_with("nobody@example.com") == []


# ── Closing a desk ───────────────────────────────────────────────────────

def test_deleting_a_desk_takes_its_invoices_and_model_portfolios_with_it():
    import wealth_billing
    u, other = person("nadia@example.com"), person("other@example.com")
    conn = wealth_billing._conn()
    now = W._now_iso()
    for who in (u, other):
        desk(who["id"])
        with conn:
            conn.execute("INSERT INTO wm_invoices(user_id, client_id, settlement_id, invoice_no, issued_on, "
                         "due_on, created_at) VALUES(?,?,?,?,?,?,?)",
                         (who["id"], 1, who["id"], "INV-1", "2026-01-01", "2026-01-15", now))
            conn.execute("INSERT INTO wm_models(user_id, name, created_at, updated_at) VALUES(?,?,?,?)",
                         (who["id"], "Core", now, now))
    W.delete_desk(u["id"])
    for table in ("wm_invoices", "wm_models"):
        left = [r["user_id"] for r in conn.execute(f"SELECT user_id FROM {table}")]
        assert left == [other["id"]], table


def test_deleting_a_desk_works_on_a_database_without_the_billing_tables():
    u = person("nadia@example.com")
    desk(u["id"])
    client(u["id"])
    conn = W._conn()
    names = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert "wm_invoices" not in names and "wm_models" not in names
    assert W.delete_desk(u["id"])["wm_clients"] == 1
    assert W.get_desk(u["id"]) is None


# ── The day's change ─────────────────────────────────────────────────────

def test_shares_bought_today_start_their_day_at_what_was_paid():
    """Bought at 110 today with yesterday's close at 100 and the price still
    110: nothing has been made today. It used to show +1,000 on the day."""
    u = person("nadia@example.com")
    desk(u["id"])
    c = client(u["id"])
    today = W.today().isoformat()
    W.add_events(u["id"], c["id"], [
        {"kind": "buy", "symbol": "TCS", "qty": 100, "price": 110, "on_date": today},
        {"kind": "buy", "symbol": "INFY", "qty": 10, "price": 90, "on_date": days_ago(30)},
        {"kind": "buy", "symbol": "INFY", "qty": 5, "price": 108, "on_date": today},
    ])
    book = W.compute_book(W.load(u["id"]), {"TCS": quote("TCS", 110, prev=100),
                                            "INFY": quote("INFY", 110, prev=100)})
    got = {h["symbol"]: h for h in book["clients"][0]["holdings"]}
    assert got["TCS"]["day_change"] == 0 and got["TCS"]["pnl"] == 0
    # The older lot moved 100 -> 110 today; today's lot moved 108 -> 110.
    assert got["INFY"]["day_change"] == 10 * 10 + 5 * 2
    assert book["clients"][0]["day_change"] == 110
    assert book["totals"]["day_change"] == 110
    assert isinstance(got["INFY"]["lots"], list) and len(got["INFY"]["lots"]) == 2
