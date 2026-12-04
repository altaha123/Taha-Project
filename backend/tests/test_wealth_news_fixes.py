"""Filing briefs: a ceiling on model reads per day as well as per hour."""
import datetime as dt
import os
import tempfile

import pytest

import wealth_news as N


@pytest.fixture(autouse=True)
def fresh():
    with tempfile.TemporaryDirectory() as d:
        N.reset_for_tests(os.path.join(d, "briefs.json"))
        yield
        N.reset_for_tests(os.path.join(d, "briefs.json"))


def _items(prefix, n):
    return [{"id": f"{prefix}{i}", "url": f"https://x.example/{prefix}{i}.pdf", "symbol": "TCS",
             "headline": "h", "category": "Results"} for i in range(n)]


def _ok(reads):
    return lambda it, t: reads.append(it["id"]) or {"status": "ready", "text": "b"}


def _daily_with(monkeypatch, value):
    import importlib.util
    if value is None:
        monkeypatch.delenv("WEALTH_NEWS_DAILY", raising=False)
    else:
        monkeypatch.setenv("WEALTH_NEWS_DAILY", value)
    spec = importlib.util.spec_from_file_location("wealth_news_env", N.__file__)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.DAILY


def test_the_daily_cap_defaults_to_300_and_can_be_overridden(monkeypatch):
    assert _daily_with(monkeypatch, None) == 300
    assert _daily_with(monkeypatch, "7") == 7


def test_reading_stops_at_the_daily_ceiling_even_when_the_hour_has_room(monkeypatch):
    monkeypatch.setattr(N, "HOURLY", 100)
    monkeypatch.setattr(N, "DAILY", 3)
    monkeypatch.setattr(N, "MAX_PER_RUN", 50)
    reads = []
    t = [dt.datetime(2026, 12, 4, 10, 0, tzinfo=N.IST).timestamp()]
    monkeypatch.setattr(N.time, "time", lambda: t[0])
    assert N.work(_items("a", 2), reader=_ok(reads), extract=lambda url: "text") == 2
    t[0] += 2 * 3600                                    # a later hour, same day
    assert N.work(_items("b", 5), reader=_ok(reads), extract=lambda url: "text") == 1
    assert reads == ["a0", "a1", "b0"]
    t[0] += 24 * 3600                                   # the next day starts afresh
    assert N.work(_items("c", 5), reader=_ok(reads), extract=lambda url: "text") == 3
