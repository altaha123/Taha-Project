"""
The universe scan feeding the screener's price side.

The scan already holds every liquid stock's daily bars; technicals.py needs a
longer run of them than the scan's own readers do. What is pinned: the longer
history is asked for once and the 400-day frame everything else reads is cut
from it unchanged in span; a broker that will not serve the longer range is
asked for it five times and no more.
"""
import datetime as dt

import pandas as pd
import pytest

from conftest import ohlcv, ramp

import scan


@pytest.fixture
def dhan(monkeypatch):
    calls = []

    class Dhan:
        long_ok = True

        @staticmethod
        def daily_ohlcv(symbol, days=400, **_k):
            calls.append((symbol, days))
            if days > 400 and not Dhan.long_ok:
                return None
            n = int(days * 5 / 7)
            return ohlcv(ramp(100, 200, n), end=pd.Timestamp(dt.date.today()))

    monkeypatch.setattr(scan, "dhan", Dhan)
    monkeypatch.setattr(scan, "_long_history", {"refused": 0})
    Dhan.calls = calls
    return Dhan


def test_one_request_serves_the_scan_and_the_chart_reader(dhan):
    if scan.technicals is None:
        pytest.skip("technicals not importable")
    df, long_df = scan._dhan_bars("ABC")
    assert dhan.calls == [("ABC", scan.TECH_HISTORY_DAYS)]
    assert len(long_df) > len(df) > 250
    first = pd.Timestamp(df.index[0]).date()
    assert first >= dt.date.today() - dt.timedelta(days=scan.DHAN_SCAN_DAYS)
    assert df.index[-1] == long_df.index[-1]
    assert list(df.columns) == list(long_df.columns)


def test_a_broker_that_refuses_the_long_range_stops_being_asked(dhan):
    if scan.technicals is None:
        pytest.skip("technicals not importable")
    dhan.long_ok = False
    for i in range(8):
        df, long_df = scan._dhan_bars("S%d" % i)
        assert df is not None and long_df is None
    long_asks = [c for c in dhan.calls if c[1] > 400]
    assert len(long_asks) == 5 and len(dhan.calls) == 8 + 5


def test_a_long_history_that_comes_back_resets_the_count(dhan):
    if scan.technicals is None:
        pytest.skip("technicals not importable")
    dhan.long_ok = False
    for i in range(3):
        scan._dhan_bars("S%d" % i)
    dhan.long_ok = True
    assert scan._dhan_bars("OK")[1] is not None
    assert scan._long_history["refused"] == 0
