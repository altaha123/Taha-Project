"""What the scan hands leaders.rank(): completed bars, and a listing age that
is the company's, not the length of the frame it downloaded."""
import datetime as dt

import numpy as np
import pandas as pd
import pytest

import leaders
import scan

TODAY = dt.date(2026, 12, 16)


def frame(sessions, end=TODAY):
    idx = pd.bdate_range(end=pd.Timestamp(end), periods=sessions)
    return _bars(idx)


def window(days, end=TODAY):
    """Every weekday of a `days`-calendar-day request, as the feed returns it."""
    return _bars(pd.bdate_range(start=pd.Timestamp(end - dt.timedelta(days=days)), end=pd.Timestamp(end)))


def _bars(idx):
    sessions = len(idx)
    c = np.linspace(100, 160, sessions)
    return pd.DataFrame({"Open": c, "High": c * 1.01, "Low": c * 0.99, "Close": c,
                         "Volume": np.full(sessions, 1e6)}, index=idx)


@pytest.fixture(autouse=True)
def weekdays(monkeypatch):
    import market_calendar
    monkeypatch.setattr(market_calendar, "trading_day", lambda d: d.weekday() < 5)


def test_a_live_session_ranks_on_yesterdays_close_not_todays_forming_bar():
    df = frame(300)
    settled = scan._settled(df, True, TODAY.isoformat())
    assert len(settled) == 299 and str(settled.index[-1])[:10] != TODAY.isoformat()
    # The leader signals then read the last completed close.
    assert leaders.signals(settled)["price"] == round(float(df["Close"].iloc[-2]), 2)


def test_after_the_close_or_on_an_old_frame_nothing_is_dropped():
    df = frame(300)
    assert len(scan._settled(df, False, TODAY.isoformat())) == 300
    assert len(scan._settled(frame(300, end=TODAY - dt.timedelta(days=1)), True, TODAY.isoformat())) == 300


def test_a_company_listed_years_ago_is_established_whatever_the_frame_holds():
    # A 400-day request returns about 270 bars; the emerging list takes 127-380.
    df = window(scan.DHAN_SCAN_DAYS)
    assert leaders.EMERGING_MIN_SESSIONS <= len(df) <= leaders.EMERGING_MAX_SESSIONS
    assert scan._listed_sessions("2004-08-25", df, scan.DHAN_SCAN_DAYS, today=TODAY) == scan.ESTABLISHED_SESSIONS
    # With no listing date, a frame that starts at its window's edge is no age either.
    assert scan._listed_sessions(None, df, scan.DHAN_SCAN_DAYS, today=TODAY) == scan.ESTABLISHED_SESSIONS


def test_a_recent_listing_is_counted_in_trading_days_from_its_listing_date():
    listed = TODAY - dt.timedelta(days=300)
    df = frame(200)
    n = scan._listed_sessions(listed.isoformat(), df, scan.DHAN_SCAN_DAYS, today=TODAY)
    assert n == int(np.busday_count(listed, TODAY + dt.timedelta(days=1)))
    assert leaders.EMERGING_MIN_SESSIONS <= n <= leaders.EMERGING_MAX_SESSIONS


def test_without_a_listing_date_a_frame_that_starts_inside_its_window_is_its_age():
    df = frame(150)
    assert scan._listed_sessions(None, df, scan.YF_SCAN_DAYS, today=TODAY) == 150


def test_an_old_company_on_a_short_frame_is_not_on_the_emerging_list():
    """End to end through leaders.rank(): the bar count alone used to admit it."""
    rng = np.random.default_rng(7)
    cands = []
    for i in range(40):
        idx = pd.bdate_range(start=pd.Timestamp(TODAY - dt.timedelta(days=scan.DHAN_SCAN_DAYS)),
                             end=pd.Timestamp(TODAY))
        n = len(idx)
        steps = rng.normal(0.002, 0.012, n)
        c = 100 * np.exp(np.cumsum(steps))
        df = pd.DataFrame({"Open": c, "High": c * 1.01, "Low": c * 0.99, "Close": c,
                           "Volume": np.full(n, 2e6)}, index=idx)
        cands.append({"symbol": f"S{i}", "leader_sig": leaders.signals(df),
                      "listed_sessions": scan._listed_sessions(None, df, scan.DHAN_SCAN_DAYS, today=TODAY)})
    blocks = leaders.rank(cands)
    assert blocks
    for b in blocks.values():
        e = b["lists"]["emerging"]
        assert not e["eligible"] and "Listed more than" in e["why_not"]
