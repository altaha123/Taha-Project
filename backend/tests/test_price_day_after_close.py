"""The pick lists must not go blank at 15:30 IST.

A morning scan prices its rows on the previous session. The lists used to
keep only rows priced on the session that is latest *now*, so the moment
today's close made today the latest session every list emptied, and stayed
empty ("Nothing passed every test in this scan") until an evening scan
finished. The day a scan shows is the day that scan priced.
"""
import datetime as dt

import pytest

import call_log as log
import idea_outcomes as book
import ideas

MON = dt.datetime(2026, 12, 14, 17, tzinfo=log.IST)
TUE_MORNING = dt.datetime(2026, 12, 15, 6, 38, tzinfo=log.IST)
TUE_AFTER_CLOSE = dt.datetime(2026, 12, 15, 16, 31, tzinfo=log.IST)


@pytest.fixture(autouse=True)
def weekdays(monkeypatch):
    monkeypatch.setattr(book.market, "trading_day", lambda d: d.weekday() < 5)


def _scan(at, dates):
    return {"scanned_at_ist": at.isoformat(), "idea_dates": dates}


def test_morning_scan_still_shows_after_the_close(monkeypatch):
    scan = _scan(TUE_MORNING, {"ABC": "2026-12-14", "XYZ": "2026-12-14", "OLD": "2026-12-11"})
    for now in (TUE_MORNING, TUE_AFTER_CLOSE):
        monkeypatch.setattr(book.market, "now", lambda now=now: now)
        assert ideas._price_day(scan) == "2026-12-14"


def test_evening_scan_shows_todays_session(monkeypatch):
    monkeypatch.setattr(book.market, "now", lambda: TUE_AFTER_CLOSE)
    scan = _scan(TUE_AFTER_CLOSE, {"ABC": "2026-12-15", "OLD": "2026-12-14"})
    assert ideas._price_day(scan) == "2026-12-15"


def test_a_feed_that_had_not_settled_falls_back_to_the_scans_own_session(monkeypatch):
    monkeypatch.setattr(book.market, "now", lambda: TUE_AFTER_CLOSE)
    scan = _scan(TUE_AFTER_CLOSE, {"A": "2026-12-14", "B": "2026-12-14", "C": "2026-12-11"})
    assert ideas._price_day(scan) == "2026-12-14"


def test_no_dates_and_no_stamp(monkeypatch):
    monkeypatch.setattr(book.market, "now", lambda: TUE_AFTER_CLOSE)
    assert ideas._price_day({}) is None
    assert ideas._price_day({"idea_dates": {}}) == "2026-12-15"
    assert ideas._price_day({"idea_dates": {"A": "2026-12-15"}}) == "2026-12-15"


def test_an_old_scan_shown_is_still_not_recorded_as_todays_call(tmp_path, monkeypatch):
    monkeypatch.setattr(log, "DB_PATH", str(tmp_path / "calls.db"))
    row = {"symbol": "ABC", "price_asof": "2026-12-14", "tape_engine": True,
           "plan": {"entry": 90, "stop": 85.5, "risk_pct": 5, "aim_pct": 10, "style": "hold"}}
    book.publish("quick", "tape-v1", [row], _scan(TUE_MORNING, {"ABC": "2026-12-14"}),
                 now=TUE_AFTER_CLOSE)
    assert book.report()["total"] == 0
