"""
Accounts: regressions for the saved portfolio and the sign-in limits.

A holding bought in two lots that saves as the second lot alone, and a
six-digit code that can be guessed without limit by respelling a Gmail
address, are both quiet: nothing errors, the number or the door is just
wrong.
"""
import datetime as dt
import os
import tempfile

import pytest

import accounts as A


@pytest.fixture(autouse=True)
def fresh_db():
    with tempfile.TemporaryDirectory() as d:
        A.reset_for_tests(os.path.join(d, "accounts.db"))
        yield
        A.reset_for_tests(os.path.join(d, "accounts.db"))


def login(email="reader@example.com"):
    started = A.start_login(email)
    assert "token" in started, started
    done = A.complete_login(started["token"])
    assert "session" in done, done
    return done


# ── A holding bought in more than one lot ────────────────────────────────────

def test_two_lots_of_one_scrip_are_added_up_not_replaced():
    u = login()["user"]
    r = A.save_holdings(u["id"], [
        {"symbol": "INFY", "qty": 10, "avg_price": 1400, "buy_date": "2024-03-05"},
        {"symbol": "TCS", "qty": 2, "avg_price": 3500},
        {"symbol": "infy.ns", "qty": 5, "avg_price": 1500, "buy_date": "2023-11-20"},
    ])
    assert r["saved"] == 2 and r["rejected"] == []
    infy = [h for h in A.get_holdings(u["id"]) if h["symbol"] == "INFY"][0]
    assert infy["qty"] == 15
    # (10 x 1400 + 5 x 1500) / 15: the cost is the same rupees as before.
    assert infy["avg_price"] == pytest.approx(21500 / 15, abs=1e-3)
    assert infy["buy_date"] == "2023-11-20"


def test_the_average_is_weighted_over_the_lots_that_gave_one():
    u = login()["user"]
    A.save_holdings(u["id"], [
        {"symbol": "INFY", "qty": 10, "avg_price": 1400},
        {"symbol": "INFY", "qty": 90},                        # no cost given
        {"symbol": "INFY", "qty": 30, "avg_price": 1600, "buy_date": "not a date"},
        {"symbol": "WIPRO", "qty": 4},
        {"symbol": "WIPRO", "qty": 6, "buy_date": "2024-01-02"},
    ])
    got = {h["symbol"]: h for h in A.get_holdings(u["id"])}
    assert got["INFY"]["qty"] == 130
    assert got["INFY"]["avg_price"] == pytest.approx((10 * 1400 + 30 * 1600) / 40)
    assert got["INFY"]["buy_date"] is None
    assert got["WIPRO"]["qty"] == 10 and got["WIPRO"]["avg_price"] is None
    assert got["WIPRO"]["buy_date"] == "2024-01-02"


def test_a_merged_holding_reads_back_and_saves_again_unchanged():
    """The browser re-sends what it was given: a second save must not drift."""
    u = login()["user"]
    A.save_holdings(u["id"], [{"symbol": "INFY", "qty": 10, "avg_price": 1400},
                              {"symbol": "INFY", "qty": 5, "avg_price": 1500}])
    first = A.get_holdings(u["id"])
    A.save_holdings(u["id"], first)
    assert A.get_holdings(u["id"]) == first


def test_a_second_lot_of_a_held_scrip_does_not_count_against_the_limit():
    u = login()["user"]
    rows = [{"symbol": f"SYM{i}", "qty": 1} for i in range(A.MAX_HOLDINGS)]
    r = A.save_holdings(u["id"], rows + [{"symbol": "SYM0", "qty": 2}])
    assert r["saved"] == A.MAX_HOLDINGS and r["rejected"] == []
    assert [h for h in A.get_holdings(u["id"]) if h["symbol"] == "SYM0"][0]["qty"] == 3


# ── The sign-in limits are per inbox, not per spelling ───────────────────────
# a.b@gmail.com, ab@gmail.com and ab+x@googlemail.com are one inbox and sign
# in to one account, so they must share one quota of emails and of guesses.

SPELLINGS = ["victim@gmail.com", "v.ictim@gmail.com", "vic.tim@gmail.com", "victim+a@gmail.com",
             "victim+b@googlemail.com", "v.i.c.t.i.m@gmail.com", "victim+c@gmail.com"]


def wrong_code(*started):
    taken = {s["code"] for s in started}
    return next(c for c in ("000000", "111111", "222222", "333333", "444444",
                            "555555", "666666", "777777") if c not in taken)


def test_respelling_a_gmail_address_does_not_buy_more_sign_in_emails():
    for addr in SPELLINGS[:A.MAX_LINKS_PER_EMAIL_PER_HOUR]:
        assert "token" in A.start_login(addr), addr
    assert "error" in A.start_login(SPELLINGS[A.MAX_LINKS_PER_EMAIL_PER_HOUR])
    assert "error" in A.start_login("victim@gmail.com")
    # Another inbox is untouched, and dots still matter everywhere but Gmail.
    assert "token" in A.start_login("someoneelse@gmail.com")
    for _ in range(A.MAX_LINKS_PER_EMAIL_PER_HOUR):
        assert "token" in A.start_login("a.b@example.com")
    assert "token" in A.start_login("ab@example.com")


def test_respelling_a_gmail_address_does_not_buy_more_guesses():
    """Five wrong codes is five, whichever spellings they are typed against
    and however many codes were asked for."""
    started = [A.start_login(a) for a in SPELLINGS[:3]]
    bad = wrong_code(*started)
    said = [A.complete_login_code(SPELLINGS[i % 3], bad)["error"] for i in range(A.MAX_CODE_ATTEMPTS)]
    assert "Too many" in said[-1]
    # Every code that was live is now spent, under every spelling.
    for s, addr in zip(started, SPELLINGS[:3]):
        assert "error" in A.complete_login_code(addr, s["code"])
        assert "error" in A.complete_login_code("victim@gmail.com", s["code"])
    conn = A._connect()
    assert conn.execute("SELECT COUNT(*) FROM login_tokens WHERE used_at IS NULL").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 0


def test_a_wrong_guess_counts_once_however_many_codes_are_live():
    first = A.start_login("reader@example.com")
    second = A.start_login("reader@example.com")
    said = A.complete_login_code("reader@example.com", wrong_code(first, second))
    assert str(A.MAX_CODE_ATTEMPTS - 1) in said["error"]
    assert "session" in A.complete_login_code("reader@example.com", second["code"])


def test_the_code_from_an_earlier_email_still_signs_in():
    """Two emails asked for, the first one opened: its code is unexpired and
    unused, so it works, and it does not burn a try against the newer one."""
    first = A.start_login("reader@example.com")
    second = A.start_login("reader@example.com")
    if first["code"] == second["code"]:                      # one in 900,000
        return
    done = A.complete_login_code("reader@example.com", first["code"])
    assert done.get("user", {}).get("email") == "reader@example.com", done
    # Used once is used: the first code is dead, the second is still good.
    assert "error" in A.complete_login_code("reader@example.com", first["code"])
    assert "session" in A.complete_login_code("reader@example.com", second["code"])


def test_a_code_sent_to_one_spelling_signs_in_the_same_account_under_another():
    home = A.complete_oauth_login("first.last@gmail.com")["user"]
    started = A.start_login("firstlast@gmail.com")
    done = A.complete_login_code("First.Last+x@googlemail.com", started["code"])
    assert done["user"]["id"] == home["id"]
    # Somebody else's inbox is still somebody else's.
    other = A.start_login("firstlast2@gmail.com")
    assert "error" in A.complete_login_code("firstlast@gmail.com", other["code"]) or \
        other["code"] == started["code"]


def test_an_expired_earlier_code_is_still_refused():
    first = A.start_login("reader@example.com")
    conn = A._connect()
    with conn:
        conn.execute("UPDATE login_tokens SET expires_at=?",
                     (A._iso(A._now() - dt.timedelta(minutes=1)),))
    second = A.start_login("reader@example.com")
    if first["code"] != second["code"]:
        assert "error" in A.complete_login_code("reader@example.com", first["code"])
    assert "session" in A.complete_login_code("reader@example.com", second["code"])


# ── Housekeeping ─────────────────────────────────────────────────────────────

def test_housekeeping_can_run_again_and_again_without_reopening_the_quota():
    live = login()["session"]
    conn = A._connect()
    # An old spent sign-in and an old dead session: both go, once.
    old = A._iso(A._now() - dt.timedelta(hours=3))
    with conn:
        conn.execute("UPDATE login_tokens SET created_at=?, expires_at=?", (old, old))
        conn.execute("INSERT INTO sessions(token_hash,user_id,created_at,expires_at) VALUES('dead',1,?,?)",
                     (old, old))
    # This hour's emails to one address, already expired: they still count.
    for _ in range(A.MAX_LINKS_PER_EMAIL_PER_HOUR):
        A.start_login("flooded@example.com")
    with conn:
        conn.execute("UPDATE login_tokens SET expires_at=? WHERE email='flooded@example.com'",
                     (A._iso(A._now() - dt.timedelta(minutes=1)),))
    pending = A.start_login("waiting@example.com")

    first = A.purge_expired()
    assert first == {"sessions_removed": 1, "login_tokens_removed": 1}
    assert A.purge_expired() == {"sessions_removed": 0, "login_tokens_removed": 0}
    assert "error" in A.start_login("flooded@example.com")
    assert A.user_for_session(live) is not None
    assert "session" in A.complete_login(pending["token"])
