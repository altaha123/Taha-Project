"""
A close carried forward from the last day a stock traded is not a current price.

The delivery panel holds a column per symbol and a row per session. The latest
price was each column filled forward to the last row, so a stock that was
delisted, renamed or moved out of the equity series in March still had a
"Current price" in November, and a market cap and a P/E worked out from it,
with nothing on the row to say what day the price was from.
"""
import numpy as np
import pandas as pd
import pytest

import fundamentals_query as Q
import lens_metrics as LM
from test_fundamentals_query import TODAY, _fill, store  # noqa: F401  (fixture)

DAYS = pd.bdate_range("2026-11-02", periods=20)          # 20 sessions, the last is 27 Nov


def _panel():
    n = len(DAYS)
    live = np.linspace(100, 119, n)
    gone = np.where(np.arange(n) <= n - 1 - 11, 50.0, np.nan)        # last close 11 sessions back
    quiet = np.where(np.arange(n) <= n - 1 - 10, 70.0, np.nan)       # 10 back: still counted
    return pd.DataFrame({"LIVE": live, "GONE": gone, "QUIET": quiet,
                         "NEVER": np.full(n, np.nan), "ZERO": np.zeros(n)},
                        index=DAYS).astype("float32")


def test_a_price_is_the_last_real_close_and_knows_its_day():
    p = LM._latest(_panel())
    assert p["LIVE"] == pytest.approx(119.0) and p.dates["LIVE"] == "2026-11-27"
    assert p["QUIET"] == pytest.approx(70.0) and p.dates["QUIET"] == "2026-11-13"
    assert isinstance(p["LIVE"], float)


def test_a_close_more_than_ten_sessions_old_is_not_a_price():
    p = LM._latest(_panel())
    assert "GONE" not in p and "GONE" not in p.dates
    assert p.stale["GONE"] == "2026-11-12"               # when it last traded, kept to say so
    assert "NEVER" not in p and "NEVER" not in p.stale
    assert "ZERO" not in p                               # as before: zero is not a price


def test_a_whole_panel_that_is_behind_is_not_emptied():
    # The panel's own last day is the measure, not today's date: a panel that
    # has not been refreshed for a month is stale everywhere, and blanking
    # every price in the product for that would be a worse fault than this one.
    assert set(LM._latest(_panel().iloc[:5])) == {"LIVE", "GONE", "QUIET"}


def test_latest_prices_reads_the_panel_and_survives_its_absence(monkeypatch):
    import special
    monkeypatch.setattr(special, "_load_cache", lambda: {"close": _panel()})
    got = LM.latest_prices()
    assert set(got) == {"LIVE", "QUIET"} and got.dates["LIVE"] == "2026-11-27"
    monkeypatch.setattr(special, "_load_cache", lambda: None)
    assert LM.latest_prices() == {}
    monkeypatch.setattr(special, "_load_cache", lambda: {"close": _panel().iloc[:0]})
    assert LM.latest_prices() == {}


class _C:
    def __init__(self, symbol):
        self.symbol = symbol


def test_a_stock_that_stopped_trading_does_not_borrow_the_profile_price():
    prices = LM._latest(_panel())
    profile = {"last_price": 48.0}
    assert LM._price(_C("GONE"), {"prices": prices, "company": profile}) is None
    # One the panel never held is read from its profile, as it always was.
    assert LM._price(_C("ELSEWHERE"), {"prices": prices, "company": profile}) == 48.0
    assert LM._price(_C("LIVE"), {"prices": prices, "company": profile}) == pytest.approx(119.0)
    # A plain dict, which is what callers and tests pass, behaves as before.
    assert LM._price(_C("X"), {"prices": {"X": 10.0}}) == 10.0
    assert LM._price(_C("X"), {"prices": {}, "company": profile}) == 48.0
    assert LM._price(_C("X"), {"company": profile}) == 48.0


def _acme_as(store, column):
    prices = LM._latest(_panel().rename(columns={column: "ACME"}))
    rows = Q.build(store._connect(), today=TODAY, prices=prices,
                   profiles={"ACME": {"company": "Acme Ltd", "issued_shares": 1e8,
                                      "last_price": 48.0}}, holdings={})
    return {r["symbol"]: r for r in rows}["ACME"]


def test_the_screener_row_carries_the_day_of_its_price(store):
    _fill(store)
    a = _acme_as(store, "LIVE")
    assert a["price"] == pytest.approx(119.0) and a["price_date"] == "2026-11-27"
    assert a["market_cap"] == pytest.approx(1190.0)


def test_the_screener_row_of_a_stock_that_stopped_trading_has_no_price_or_anything_made_from_it(store):
    _fill(store)
    a = _acme_as(store, "GONE")
    for k in ("price", "price_date", "market_cap", "pe", "earnings_yield", "pb",
              "enterprise_value", "ev_ebitda", "dividend_yield"):
        assert a[k] is None, k
    assert a["sales"] == 1331.0 and a["roe"] is not None      # what is not from the price stands


def test_a_price_with_no_known_day_says_so(store):
    _fill(store)
    rows = Q.build(store._connect(), today=TODAY, prices={"ACME": 320.0},
                   profiles={"ACME": {"issued_shares": 1e8}}, holdings={})
    a = {r["symbol"]: r for r in rows}["ACME"]
    assert a["price"] == 320.0 and a["price_date"] is None


def test_the_query_results_carry_the_day_too(store):
    _fill(store)
    rows = [_acme_as(store, "LIVE")]
    out = Q.run_rows(rows, "Market cap > 100")
    assert out["results"][0]["price_date"] == "2026-11-27"
    assert "price_date" not in [c["id"] for c in out["columns"]]   # not a field to query on


def test_the_lens_summary_has_no_market_cap_for_a_stock_that_stopped_trading():
    prices = LM._latest(_panel())
    inc = [{"symbol": "GONE", "company": "Gone Ltd", "basis": "consolidated", "freq": "annual",
            "period_end": "2026-03-31", "months": 12, "revenue_cr": 100.0, "pat_cr": 10.0,
            "eps_basic": 5.0}]
    for sym, want in (("GONE", None), ("LIVE", pytest.approx(1190.0))):
        c = LM.Company(sym, [dict(inc[0], symbol=sym)], [], [], today=TODAY)
        _m, summary = LM.company_metrics(c, [], {"prices": prices,
                                                 "company": {"issued_shares": 1e8, "last_price": 48.0}})
        assert summary["mcap_cr"] == want
