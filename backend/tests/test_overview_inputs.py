import pandas as pd
import pytest
from data_source import overview_inputs, dividend_yield_pct


def inputs():
    hist = pd.DataFrame({"Dividends": 0., "Stock Splits": 0.},
                        index=pd.bdate_range("2025-12-15", "2026-12-14", tz="Asia/Kolkata"))
    hist.iloc[-100, 0] = 6
    bs = pd.DataFrame({pd.Timestamp("2026-03-31"): [9040300000000., 13532472634.]},
                      index=["Common Stock Equity", "Ordinary Shares Number"])
    return bs, hist


def test_profile_outage_supplies_dated_inputs_without_mutation():
    bs, hist = inputs()
    raw = {}
    data, sources = overview_inputs(raw, bs, hist, 1283.7)
    assert data["bookValue"] == pytest.approx(668.04, abs=.1)
    assert round(data["priceToBook"], 2) == 1.92
    assert dividend_yield_pct(data, 1283.7) == .47
    assert sources["book_value"] == "2026-03-31"
    assert sources["dividend_yield"] == "2026-12-14"
    assert not raw
    raw = {"bookValue": 720., "priceToBook": 1.8, "dividendYield": 0.}
    assert overview_inputs(raw, bs, hist, 1283.7)[0] == raw


def test_reject_incomplete_history_and_incomparable_or_stale_equity():
    bs, hist = inputs()
    for frame in (hist.tail(160), hist.drop(hist.index[70:90]), hist * 0):
        data, _ = overview_inputs({}, bs, frame, 100)
        assert dividend_yield_pct(data, 100) is None
    for raw in ({"sharesOutstanding": 200}, {"currency": "USD", "financialCurrency": "INR"}):
        assert "bookValue" not in overview_inputs(raw, bs, hist, 100)[0]
    hist.iloc[-1, 1] = 2
    assert "bookValue" not in overview_inputs({}, bs, hist, 100)[0]
    bs.columns = [pd.Timestamp("2024-03-31")]
    assert "bookValue" not in overview_inputs({}, bs, hist * 0, 100)[0]
