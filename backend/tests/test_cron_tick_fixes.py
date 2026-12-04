"""
/cron/tick: the after-close marking of tracked ideas, and the daily tidy-up.

The marking pass takes minutes. The tick ran it inline and recorded "done for
today" only when it finished, so every tick that arrived in the meantime (an
external cron every five minutes, the scheduled workflow, a manual call)
started the same pass again, each one holding a request thread and reading
the same price feeds.

Everything else the tick does is switched off here; nothing reaches a feed.
"""
import datetime as dt
import threading

import pytest

import main

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
EVENING = dt.datetime(2026, 11, 20, 17, 0, tzinfo=IST)      # a Friday, after the close


@pytest.fixture
def tick(monkeypatch):
    """The tick with only the marking and the tidy-up left live."""
    passes = []
    monkeypatch.setattr(main.ann, "poll_if_stale", lambda *a, **k: None)
    monkeypatch.setattr(main, "fwd_labels", None)
    monkeypatch.setattr(main, "wow_orders", None)
    monkeypatch.setattr(main, "_start_digest_clock", lambda: False)
    monkeypatch.setitem(main.intraday._state, "running", True)
    monkeypatch.setattr(main.intraday, "market_open", lambda: False)
    monkeypatch.setattr(main.intraday, "day_result", lambda: 0)
    monkeypatch.setattr(main.intraday, "now_ist", lambda: EVENING)
    monkeypatch.setattr(main.tracker, "update_all",
                        lambda limit=25, force=False: passes.append(limit) or {"updated": 0})
    monkeypatch.setitem(main._track_day, "on", None)
    if hasattr(main, "_purge_day"):
        monkeypatch.setitem(main._purge_day, "on", EVENING.date())   # not under test here
    return passes


def test_the_marking_runs_once_a_day(tick):
    assert main.cron_tick()["awake"] is True
    assert main.cron_tick()["awake"] is True
    assert tick == [150]
    assert main._track_day["on"] == EVENING.date()


def test_no_marking_before_the_close(tick, monkeypatch):
    monkeypatch.setattr(main.intraday, "now_ist", lambda: EVENING.replace(hour=15))
    main.cron_tick()
    assert tick == [] and main._track_day["on"] is None


def test_a_tick_that_arrives_during_the_pass_does_not_start_another(tick, monkeypatch):
    started, release = threading.Event(), threading.Event()
    claimed = []

    def slow_pass(limit=25, force=False):
        tick.append(limit)
        claimed.append(main._track_day["on"])      # what a second tick would see
        started.set()
        assert release.wait(10), "the test never let the pass finish"
        return {"updated": 0}

    monkeypatch.setattr(main.tracker, "update_all", slow_pass)
    first = threading.Thread(target=main.cron_tick, daemon=True)
    first.start()
    try:
        assert started.wait(10), "the first tick never started marking"
        # The day is claimed before the pass, not after it.
        assert claimed == [EVENING.date()]
        # Three more ticks while the first is still marking: each answers at
        # once and none of them marks.
        for _ in range(3):
            assert main.cron_tick()["awake"] is True
        assert tick == [150]
    finally:
        release.set()
        first.join(10)
    assert not first.is_alive()
    main.cron_tick()
    assert tick == [150], "the pass ran again after it had finished"


def test_a_pass_that_fails_is_tried_again(tick, monkeypatch):
    def boom(limit=25, force=False):
        tick.append("failed")
        raise RuntimeError("price feed down")

    monkeypatch.setattr(main.tracker, "update_all", boom)
    assert main.cron_tick()["awake"] is True, "a failed pass must not fail the tick"
    assert main._track_day["on"] is None, "a failed pass was recorded as done"
    assert main._marking.acquire(blocking=False), "the lock was left held"
    main._marking.release()

    monkeypatch.setattr(main.tracker, "update_all",
                        lambda limit=25, force=False: tick.append(limit) or {"updated": 0})
    main.cron_tick()
    assert tick == ["failed", 150]


def test_the_tick_waits_its_turn_behind_a_manual_marking_pass(tick):
    """/tracker/update holds the same lock. The tick steps aside without
    claiming the day, so the next tick still does the marking."""
    assert main._marking.acquire(blocking=False)
    try:
        assert main.cron_tick()["awake"] is True
        assert tick == [] and main._track_day["on"] is None
    finally:
        main._marking.release()
    main.cron_tick()
    assert tick == [150]
