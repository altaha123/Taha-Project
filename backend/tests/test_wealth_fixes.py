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
