"""
The index's daily closes are cached per day — per day in India.

The cache was keyed on the server's own date, and the server keeps UTC. Its
"today" therefore turned over at 05:30 in India, not at midnight: for the
first five and a half hours of every Indian day the track record's "index
over the same days" was still yesterday's read.

The clock is the one the rest of main.py reads for India (intraday.now_ist),
set here; the feed is replaced.
"""
import datetime as dt
import time

import pandas as pd
import pytest

import main

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


def at(text):
    return dt.datetime.strptime(text, "%Y-%m-%d %H:%M").replace(tzinfo=IST)


@pytest.fixture
def feed(monkeypatch):
    """A feed that counts its reads and answers with a close per read."""
    reads = []

    def frame():
        reads.append(1)
        return pd.DataFrame(
            {"Close": [250.0, 250.0 + len(reads)]},
            index=pd.to_datetime(["2026-11-19", "2026-11-20"]).tz_localize("Asia/Kolkata"))

    monkeypatch.setattr(main.tracker, "_benchmark_frame", frame)
    monkeypatch.setattr(main, "_index_cache", {"day": None, "closes": None, "retry_at": 0.0})
    return reads


def closes_after(reads, n):
    """Ask, then wait for the background read (if one was started) to land."""
    main._index_closes()
    for _ in range(300):
        if len(reads) >= n and not main._index_busy.locked():
            break
        time.sleep(0.01)
    return main._index_closes()


def test_the_day_turns_over_at_midnight_in_india(feed, monkeypatch):
    # 23:50 IST on the 20th is 18:20 UTC on the 20th.
    monkeypatch.setattr(main.intraday, "now_ist", lambda: at("2026-11-20 23:50"))
    assert closes_after(feed, 1)[-1] == ("2026-11-20", 251.0)
    assert feed == [1]
    # 00:10 IST on the 21st is 18:40 UTC, still the 20th for the server. A new
    # day in India all the same, so the feed is read again.
    monkeypatch.setattr(main.intraday, "now_ist", lambda: at("2026-11-21 00:10"))
    assert closes_after(feed, 2)[-1] == ("2026-11-20", 252.0)
    assert feed == [1, 1]
    assert main._index_cache["day"] == dt.date(2026, 11, 21)


def test_one_indian_day_is_one_read_even_across_the_servers_midnight(feed, monkeypatch):
    # 05:00 IST on the 20th is 23:30 UTC on the 19th ...
    monkeypatch.setattr(main.intraday, "now_ist", lambda: at("2026-11-20 05:00"))
    assert closes_after(feed, 1)[-1] == ("2026-11-20", 251.0)
    # ... and 06:00 IST is 00:30 UTC on the 20th: the server's date has
    # changed, India's has not.
    monkeypatch.setattr(main.intraday, "now_ist", lambda: at("2026-11-20 06:00"))
    monkeypatch.setattr(main.tracker, "_benchmark_frame",
                        lambda: pytest.fail("the feed was read twice in one Indian day"))
    assert main._index_closes()[-1] == ("2026-11-20", 251.0)
    assert feed == [1]
