"""
Companies listed too recently to score.

The engine needs MIN_SESSIONS sessions of prices. A company with fewer was
answered with "Couldn't find X. Check the spelling", which is wrong for about
a hundred real companies at any time. These lock in:
  * resolve() raises NewListing, a NotFound, with the short history, so every
    other caller still treats the company as "cannot score";
  * a short history is never cached where other callers would read it as
    long enough;
  * /analyze still answers 404, with a body that names the company, its
    listing date and what it has traded, and a plain "couldn't find" for a
    symbol no exchange lists.
"""
import pandas as pd
import pytest
from fastapi import HTTPException

import data_source
import listings


def _bars(n, start="2026-09-17", price=100.0):
    idx = pd.bdate_range(start, periods=n)
    closes = [price + i for i in range(n)]
    return pd.DataFrame({"Open": closes, "High": [c + 2 for c in closes],
                         "Low": [c - 2 for c in closes], "Close": closes,
                         "Volume": [1000] * n}, index=idx)


@pytest.fixture
def yahoo(monkeypatch):
    """A fake Yahoo whose history length per ticker is set by the test."""
    lengths = {}

    class T:
        def __init__(self, name):
            self.name = name

        def history(self, **kw):
            n = lengths.get(self.name, 0)
            return _bars(n) if n else pd.DataFrame()

    monkeypatch.setattr(data_source, "yf", type("Y", (), {"Ticker": T}))
    monkeypatch.setattr(data_source, "dhan", None)
    monkeypatch.setattr(data_source, "_CACHE", {})
    monkeypatch.setattr(data_source.settled_bars, "keep", lambda k, df: df)
    return lengths


def test_a_short_history_is_a_new_listing_not_a_missing_company(yahoo):
    yahoo["STEAMHOUSE.NS"] = 53
    with pytest.raises(data_source.NewListing) as e:
        data_source.resolve("STEAMHOUSE")
    assert e.value.sym == "STEAMHOUSE.NS" and len(e.value.hist) == 53
    # Still a NotFound, so the scan and the portfolios are unchanged.
    assert isinstance(e.value, data_source.NotFound)


def test_a_short_history_is_not_cached_for_other_callers(yahoo):
    yahoo["STEAMHOUSE.NS"] = 53
    with pytest.raises(data_source.NewListing):
        data_source.resolve("STEAMHOUSE")
    assert not [k for k in data_source._CACHE if k.startswith("px::")]


def test_sixty_sessions_is_enough_to_score(yahoo):
    yahoo["STEAMHOUSE.NS"] = data_source.MIN_SESSIONS
    sym, _t, h = data_source.resolve("STEAMHOUSE")
    assert sym == "STEAMHOUSE.NS" and len(h) == data_source.MIN_SESSIONS


def test_a_symbol_with_no_prices_anywhere_is_still_not_found(yahoo):
    with pytest.raises(data_source.NotFound) as e:
        data_source.resolve("NOSUCHCO")
    assert not isinstance(e.value, data_source.NewListing)


def test_a_short_us_history_is_not_called_an_indian_listing(yahoo):
    yahoo["NEWUS"] = 10
    with pytest.raises(data_source.NotFound) as e:
        data_source.resolve("NEWUS")
    assert not isinstance(e.value, data_source.NewListing)


def test_nse_listing_dates_are_read_in_both_formats():
    assert listings.listing_date("27-Nov-26") == "2026-11-27"
    assert listings.listing_date("17-SEP-2026") == "2026-09-17"
    assert listings.listing_date("") is None
    rows = listings.parse_sme("SYMBOL,NAME_OF_COMPANY,SERIES,DATE_OF_LISTING,PAID_UP_VALUE,ISIN_NUMBER,FACE_VALUE,\n"
                              "WATRANA,Watrana Rentals Limited,ST,27-Nov-26,10,INE11NS01011,10,\n")
    assert rows[0]["d"] == "2026-11-27"


# ---------------------------------------------------------------------------
# /analyze
# ---------------------------------------------------------------------------

@pytest.fixture
def main_mod():
    import main
    return main


def _detail(main_mod, ticker):
    with pytest.raises(HTTPException) as e:
        main_mod.analyze(ticker)
    assert e.value.status_code == 404
    return e.value.detail


def test_analyze_says_a_new_listing_is_new(main_mod, yahoo, monkeypatch):
    yahoo["STEAMHOUSE.NS"] = 53
    monkeypatch.setattr(main_mod, "_main_board_listing",
                        lambda base: {"n": "Steamhouse India Limited", "d": "2026-09-17"}
                        if base == "STEAMHOUSE" else None)
    d = _detail(main_mod, "STEAMHOUSE")
    assert d["reason"] == "new_listing"
    assert d["name"] == "Steamhouse India Limited" and d["listed_on"] == "2026-09-17"
    assert d["sessions"] == 53 and d["min_sessions"] == 60 and d["has_prices"] is True
    assert d["price"] == 152.0 and d["first_session"] == "2026-09-17"
    assert len(d["closes"]) == 53
    assert "Check the spelling" not in d["message"]


def test_analyze_says_a_listed_company_without_prices_is_new(main_mod, yahoo, monkeypatch):
    monkeypatch.setattr(main_mod.listings, "info",
                        lambda s: {"s": "WATRANA", "n": "Watrana Rentals Limited", "x": "NSE SME",
                                   "d": "2026-11-27", "lot": 600}
                        if listings.clean(s) == "WATRANA" else None)
    d = _detail(main_mod, "WATRANA")
    assert d["reason"] == "new_listing" and d["has_prices"] is False and d["sessions"] == 0
    assert d["name"] == "Watrana Rentals Limited" and d["listed_on"] == "2026-11-27"
    assert "not available" in d["message"]


def test_analyze_still_says_couldnt_find_for_a_typo(main_mod, yahoo, monkeypatch):
    monkeypatch.setattr(main_mod.listings, "info", lambda s: None)
    monkeypatch.setattr(main_mod, "_main_board_listing", lambda base: None)
    d = _detail(main_mod, "RELIANSE")
    assert isinstance(d, str) and "Couldn't find" in d
