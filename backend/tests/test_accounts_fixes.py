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
