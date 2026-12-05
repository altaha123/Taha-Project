"""
Tracker: the add-day bar, the IST day, lost adds and a save that fails.

Each test pins a bug found in review:
  * the bar of the day an idea was added counted toward its best, its worst
    and its target/stop, though the entry is that day's CLOSE: a row added
    after a 94-109 day with target 108 / stop 95 was stamped at once;
  * "today" was the server's UTC day, not the Indian one;
  * add() checked for a duplicate and appended outside the lock, so a remove
    or purge landing during the price fetch lost the add, and two quick
    clicks made two rows with one id;
  * a ledger that could not be written said nothing at all.
"""
import datetime as dt
import threading
import types

import numpy as np
import pandas as pd
import pytest

from conftest import ohlcv


def _idea(sym="ACME", price=100.0, **kw):
    row = {"symbol": sym, "name": f"{sym} Ltd", "price": price,
           "setup_key": "momentum_breakout", "setup": "Momentum Breakout",
           "sector": "Energy", "composite": 75, "setup_fit": 80,
           "avg_turnover_cr": 12.0}
    row.update(kw)
    return row


def _flat(n=30):
    """Thirty quiet sessions at 100, ending today (or the last weekday)."""
    df = ohlcv(np.full(n, 100.0), tz="Asia/Kolkata")
    df["High"] = 101.0
    df["Low"] = 99.0
    return df


def _wide(df, pos):
    """Give one bar a 94-109 range around an unchanged 100 close."""
    df.iloc[pos, df.columns.get_loc("High")] = 109.0
    df.iloc[pos, df.columns.get_loc("Low")] = 94.0
    return df


def _planned(t, df, added_on, monkeypatch):
    monkeypatch.setattr(t, "_resolve", lambda s: (s, None, df))
    monkeypatch.setattr(t, "_bench_cache", {"day": None, "df": None})
    t.add(_idea("PLANCO", plan={"entry": 100.0, "stop": 95.0, "t1": 108.0, "rr": 2}),
          source="manual")
    r = t._load()[0]
    r["added_on"] = added_on
    r["added_price"] = 100.0
    t._save()
    t.update_all(limit=3, force=True)
    return t._load()[0]


# ---------------------------------------------------------------------------
# 1. The add day's own bar is before the entry, not after it
# ---------------------------------------------------------------------------

def test_the_add_days_bar_does_not_hit_the_target_or_the_stop(clean_tracker, monkeypatch):
    t = clean_tracker
    df = _wide(_flat(), -1)                       # the add day ranged 94-109
    added_on = df.index[-1].date().isoformat()
    r = _planned(t, df, added_on, monkeypatch)
    assert r["outcome"] == "OPEN" and r["status"] == "LIVE"
    assert r["target_hit"] is None and r["stop_hit"] is None
    # Marked to the close all the same: a day-0 row is priced, not blank, and
    # no error is reported for the bar that does not exist yet.
    assert r["last_price"] == 100.0 and r["return_pct"] == 0.0
    assert r["max_gain_pct"] == 0.0 and r["max_drawdown_pct"] == 0.0
    assert r["mark_error"] is None


def test_the_bar_after_the_add_day_counts(clean_tracker, monkeypatch):
    t = clean_tracker
    df = _flat()
    df.iloc[-1, df.columns.get_loc("High")] = 109.0     # the NEXT session reaches 108
    df.iloc[-1, df.columns.get_loc("Low")] = 98.0
    _wide(df, -2)                                       # the add day itself: ignored
    added_on = df.index[-2].date().isoformat()
    r = _planned(t, df, added_on, monkeypatch)
    assert r["outcome"] == "TARGET"
    assert r["target_hit"]["on"] == df.index[-1].date().isoformat()
    assert r["max_gain_pct"] == 9.0, "best is the later bar's high, 109 on 100"
    assert r["max_drawdown_pct"] == -2.0, "worst is the later bar's low, not the add day's 94"


def test_the_index_is_still_measured_from_the_add_days_close(clean_tracker, monkeypatch):
    """The entry is the add day's close, so the index's base is that day's
    close too: only the high and low of the add day are before the entry."""
    t = clean_tracker
    df = _flat()
    df.iloc[-1, df.columns.get_loc("Close")] = 110.0
    added_on = df.index[-2].date().isoformat()
    r = _planned(t, df, added_on, monkeypatch)
    assert r["bench_return_pct"] == 10.0


# ---------------------------------------------------------------------------
# 2. "Today" is the Indian day
# ---------------------------------------------------------------------------

def test_today_is_the_indian_date_not_the_servers(monkeypatch):
    import tracker

    class At(dt.datetime):
        @classmethod
        def now(cls, tz=None):
            utc = dt.datetime(2026, 12, 3, 20, 0, tzinfo=dt.timezone.utc)   # 01:30 IST on the 4th
            return utc.astimezone(tz) if tz else utc.replace(tzinfo=None)

    class Day(dt.date):
        @classmethod
        def today(cls):
            return dt.date(2026, 12, 3)             # the server's (UTC) day

    monkeypatch.setattr(tracker, "dt", types.SimpleNamespace(
        datetime=At, date=Day, timedelta=dt.timedelta, timezone=dt.timezone))
    assert tracker._today() == "2026-12-04"
    assert tracker._days_since("2026-12-04") == 0, "a row added just now is 0 days old, not -1"


# ---------------------------------------------------------------------------
# 3. An add is never lost, and never made twice
# ---------------------------------------------------------------------------

def test_an_add_survives_a_remove_that_lands_during_the_price_fetch(clean_tracker, monkeypatch):
    t = clean_tracker
    t.add(_idea("OLD"), source="auto", force=True)
    old_id = t._load()[0]["id"]

    def fetch(sym):
        t.remove(old_id)                  # another request, while the feed is being read
        return 123.0
    monkeypatch.setattr(t, "_last_close", fetch)
    res = t.add(_idea("NEW"), source="manual")
    assert res["added"]
    assert [r["symbol"] for r in t._load()] == ["NEW"], "the add was appended to an orphaned list"
    assert t.listing(source="manual")["count"] == 1


def test_an_add_survives_a_purge_that_lands_during_the_price_fetch(clean_tracker, monkeypatch):
    t = clean_tracker
    t.add(_idea("AUTO1"), source="auto", force=True)

    def fetch(sym):
        t.purge(source="auto")
        return 123.0
    monkeypatch.setattr(t, "_last_close", fetch)
    assert t.add(_idea("NEW"), source="manual")["added"]
    assert [r["symbol"] for r in t._load()] == ["NEW"]


def test_two_quick_clicks_make_one_row(clean_tracker, monkeypatch):
    t = clean_tracker
    inside = threading.Barrier(2, timeout=5)

    def fetch(sym):
        try:
            inside.wait()                 # both clicks are past the first check
        except threading.BrokenBarrierError:
            pass
        return 123.0
    monkeypatch.setattr(t, "_last_close", fetch)
    out = []
    threads = [threading.Thread(target=lambda: out.append(t.add(_idea("TWICE"), source="manual")))
               for _ in range(2)]
    for th in threads:
        th.start()
    for th in threads:
        th.join(10)
    rows = t._load()
    assert len(rows) == 1, "two rows with the same id"
    assert sorted(bool(o["added"]) for o in out) == [False, True]
    assert [o for o in out if not o["added"]][0].get("already") is True


def test_remove_and_purge_keep_the_same_list(clean_tracker):
    t = clean_tracker
    t.add(_idea("A"), source="auto", force=True)
    t.add(_idea("B"), source="manual")
    rows = t._load()
    assert t.purge(source="auto") == {"removed": 1, "remaining": 1}
    assert t._load() is rows
    assert t.remove(rows[0]["id"]) == {"removed": 1}
    assert t._load() is rows and rows == []


# ---------------------------------------------------------------------------
# 4. A ledger that cannot be written says so
# ---------------------------------------------------------------------------

def test_a_failed_save_is_reported_not_swallowed(clean_tracker, monkeypatch, tmp_path, capsys):
    t = clean_tracker
    assert t._save() is True
    good = t.add(_idea("FINE"), source="manual")
    assert good["added"] and good["saved"] is True

    monkeypatch.setattr(t, "TRACK_FILE", str(tmp_path / "no-such-dir" / "tracked.json"))
    assert t._save() is False
    assert "[tracker] save failed" in capsys.readouterr().out
    res = t.add(_idea("LOST"), source="manual")
    assert res["added"] is True and res["saved"] is False
    many = t.add_many([_idea("M1"), _idea("M2")], source="auto", force=True)
    assert many["added"] == 2 and many["saved"] is False
