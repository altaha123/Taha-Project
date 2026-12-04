"""
The feeds behind the scanner: caches, token refresh, exchange calls.

Each test pins a bug found in review:
  * two threads trimming the price cache at once could raise KeyError out of
    a price lookup;
  * two threads meeting an expired Dhan token both logged in, Dhan allows
    one login in two minutes, and the loser's caller got no bars;
  * one call to the exchange could hold a request thread for minutes;
  * the scan's time stamp carried no zone.
"""
import datetime as dt
import importlib.util
import os
import sys
import threading
import time
import types

import pytest

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


# ---------------------------------------------------------------------------
# 7. Trimming the price cache while another thread trims it
# ---------------------------------------------------------------------------

class _Entry(tuple):
    """A cache entry that, when its age is read, lets "another thread" in to
    evict a different key: exactly the interleaving that used to raise."""
    cache = None
    victim = None

    def __getitem__(self, i):
        if i == 0 and self.cache is not None:
            self.cache.pop(self.victim, None)
        return tuple.__getitem__(self, i)


def test_the_price_cache_can_be_trimmed_while_another_thread_trims_it(monkeypatch):
    import data_source
    cache = {}
    monkeypatch.setattr(data_source, "_CACHE", cache)
    monkeypatch.setattr(data_source, "MAX_CACHE", 12)
    first = _Entry((1.0, "v", 60))
    first.cache, first.victim = cache, "k11"
    cache["k0"] = first
    for i in range(1, 12):
        cache[f"k{i}"] = (float(i + 1), "v", 60)
    data_source._cput("new", "fresh")                   # used to raise KeyError('k11')
    assert cache["new"][1] == "fresh"
    assert len(cache) <= 12
    assert "k0" not in cache and "k10" in cache, "the oldest go, the newest stay"


def test_many_threads_filling_the_price_cache_never_raise(monkeypatch):
    import data_source
    monkeypatch.setattr(data_source, "_CACHE", {})
    monkeypatch.setattr(data_source, "MAX_CACHE", 9)
    errors = []

    def fill(n):
        try:
            for i in range(400):
                data_source._cput(f"t{n}-{i}", i)
        except Exception as e:                          # pragma: no cover - the bug
            errors.append(repr(e))
    threads = [threading.Thread(target=fill, args=(n,)) for n in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(20)
    assert errors == []
    assert len(data_source._CACHE) <= 9 + 6


# ---------------------------------------------------------------------------
# 8. One Dhan login at a time
# ---------------------------------------------------------------------------

@pytest.fixture
def dhan(monkeypatch):
    """The real dhan_source (the suite runs on a stub of it), with
    auto-refresh switched on and an expired token."""
    spec = importlib.util.spec_from_file_location(
        "dhan_source_engines", os.path.join(BACKEND, "dhan_source.py"))
    dhan_source = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(dhan_source)
    monkeypatch.setattr(dhan_source, "CLIENT_ID", "1000")
    monkeypatch.setattr(dhan_source, "DHAN_PIN", "1111")
    monkeypatch.setattr(dhan_source, "TOTP_SECRET", "JBSWY3DPEHPK3PXP")
    monkeypatch.setattr(dhan_source, "_token", {"value": "old", "issued": time.time() - 60,
                                                "source": "env", "error": None, "last_attempt": 0})
    monkeypatch.setattr(dhan_source, "_status", {"ok": None, "checked": 0, "detail": ""})
    monkeypatch.setitem(sys.modules, "pyotp", types.SimpleNamespace(
        TOTP=lambda secret: types.SimpleNamespace(now=lambda: "123456")))
    return dhan_source


def _reply(status, body=None, text=""):
    return types.SimpleNamespace(status_code=status, text=text, json=lambda: (body or {}))


def test_a_second_thread_waits_for_the_login_and_uses_its_token(dhan, monkeypatch):
    logins, started, release = [], threading.Event(), threading.Event()

    def post(url, params=None, timeout=None, **_kw):
        logins.append(url)
        started.set()
        assert release.wait(5)
        if len(logins) > 1:                             # Dhan: one login every two minutes
            return _reply(400, text="Token can be generated once every 2 minutes")
        return _reply(200, {"accessToken": "fresh"})
    monkeypatch.setattr(dhan, "requests", types.SimpleNamespace(post=post))

    got = {}
    a = threading.Thread(target=lambda: got.update(a=dhan.refresh_token(force=True)))
    a.start()
    assert started.wait(5)                              # the first login is with Dhan

    def second():
        got["b"] = dhan.refresh_token(force=True)
        got["b_token"] = dhan._token["value"]           # what its retry would be sent with
    b = threading.Thread(target=second)
    b.start()
    b.join(0.3)
    waited = b.is_alive()
    release.set()
    a.join(5)
    b.join(5)
    assert waited, "the second caller went ahead with the expired token"
    assert got == {"a": True, "b": True, "b_token": "fresh"}
    assert len(logins) == 1, "two logins were sent; Dhan refuses the second"


def test_a_login_that_failed_is_not_repeated_inside_dhans_two_minutes(dhan, monkeypatch):
    logins = []

    def post(url, params=None, timeout=None, **_kw):
        logins.append(url)
        return _reply(400, text="invalid totp")
    monkeypatch.setattr(dhan, "requests", types.SimpleNamespace(post=post))
    assert dhan.refresh_token(force=True) is False
    assert dhan.refresh_token(force=True) is True       # as before: the old token is all there is
    assert len(logins) == 1


@pytest.mark.parametrize("fetch", ["daily_ohlcv", "intraday_ohlcv"])
def test_the_retry_after_a_fresh_token_waits_its_turn_too(dhan, monkeypatch, fetch):
    """Dhan allows a fixed number of history requests a second. The retry
    after an expired token went out without waiting for its slot."""
    order = []

    def post(url, json=None, headers=None, timeout=None, **_kw):
        order.append("request")
        return _reply(401 if order.count("request") == 1 else 200, {})
    monkeypatch.setattr(dhan, "requests", types.SimpleNamespace(post=post))
    monkeypatch.setattr(dhan, "_throttle_hist", lambda: order.append("wait"))
    monkeypatch.setattr(dhan, "refresh_token", lambda force=False: True)
    monkeypatch.setattr(dhan, "security_id", lambda s: "2885")
    monkeypatch.setattr(dhan, "_segment", lambda s: "NSE_EQ")
    getattr(dhan, fetch)("RELIANCE")
    assert order == ["wait", "request", "wait", "request"]


# ---------------------------------------------------------------------------
# 5. A call to the exchange can be given a deadline
# ---------------------------------------------------------------------------

class _Exchange:
    """NSE on a bad day, on a clock the test owns. `answer` is what every
    request gets: "hang" (no reply until the timeout), or a status code."""

    def __init__(self, clock, answer):
        self.clock, self.answer, self.calls = clock, answer, []

    def get(self, url, timeout=None, **kw):
        self.calls.append((url, timeout))
        if self.answer == "hang":
            self.clock["t"] += timeout
            raise OSError("timed out")
        self.clock["t"] += 0.2
        return types.SimpleNamespace(status_code=self.answer, text="", json=lambda: {"data": [1]})


@pytest.fixture
def nse(monkeypatch):
    import nse_http
    clock = {"t": 5000.0}

    def sleep(seconds):
        clock["t"] += seconds
    monkeypatch.setattr(nse_http, "time", types.SimpleNamespace(
        time=lambda: clock["t"], monotonic=lambda: clock["t"], sleep=sleep))
    monkeypatch.setattr(nse_http, "_sessions", {})
    monkeypatch.setattr(nse_http, "TIMEOUT", 30)
    monkeypatch.setattr(nse_http, "RETRIES", 2)
    monkeypatch.setattr(nse_http, "BACKOFF", 1.5)

    def install(answer):
        ex = _Exchange(clock, answer)
        monkeypatch.setattr(nse_http, "session", lambda referer=nse_http.NSE_HOME: ex)
        return ex
    return nse_http, clock, install


@pytest.mark.parametrize("answer", ["hang", 403], ids=["no-reply", "refused"])
def test_a_call_with_a_deadline_gives_the_thread_back_in_time(nse, answer):
    nse_http, clock, install = nse
    ex = install(answer)
    began = clock["t"]
    got = nse_http.get_json("https://nse.test/api", referer="https://nse.test/page",
                            deadline=nse_http.INTERACTIVE_DEADLINE)
    assert got is None
    assert clock["t"] - began <= 20.0 + 1e-6, "the call outlived its deadline"
    assert all(0 < t <= 10.0 for _url, t in ex.calls), "one request waited longer than 10 s"


def test_without_a_deadline_the_long_patience_is_unchanged(nse):
    """A nightly crawl still waits as it always did: three attempts of 30 s
    after a 2 x 30 s warm-up."""
    nse_http, clock, install = nse
    ex = install("hang")
    began = clock["t"]
    assert nse_http.get("https://nse.test/api", referer="https://nse.test/page") is None
    assert [t for _url, t in ex.calls] == [30, 30, 30, 30, 30]
    assert clock["t"] - began == 150 + 1.5 + 3.0


def test_a_deadline_does_not_get_in_the_way_of_an_answer(nse):
    nse_http, clock, install = nse
    ex = install(200)
    got = nse_http.get_json("https://nse.test/api", referer="https://nse.test/page", deadline=20)
    assert got == {"data": [1]}
    assert [url for url, _t in ex.calls] == [nse_http.NSE_HOME, "https://nse.test/page",
                                            "https://nse.test/api"]


def test_a_warm_up_cut_short_by_the_deadline_is_done_again_next_time(nse):
    nse_http, clock, install = nse
    ex = install("hang")
    nse_http.get("https://nse.test/api", referer="https://nse.test/page", deadline=8)
    # All 8 s went on the home page: the referer page was never asked for,
    # so the session is not marked as warm.
    assert [t for _url, t in ex.calls] == [8.0]
    assert nse_http._sessions.get("https://nse.test/page", {}).get("warm", 0.0) == 0.0


# ---------------------------------------------------------------------------
# 12. The scan says when it finished, with its zone
# ---------------------------------------------------------------------------

def test_the_scan_carries_its_time_in_india_beside_the_old_stamp(monkeypatch):
    import scan
    real = dt.datetime

    class At(dt.datetime):
        @classmethod
        def now(cls, tz=None):
            utc = real(2026, 12, 3, 20, 5, 30, tzinfo=dt.timezone.utc)      # 01:35 IST on the 4th
            return utc.astimezone(tz) if tz else utc.replace(tzinfo=None)   # the server runs on UTC

    monkeypatch.setattr(scan, "dt", types.SimpleNamespace(
        datetime=At, date=dt.date, timedelta=dt.timedelta, timezone=dt.timezone))
    p = scan._build_payload([], "test", 0, False, 0, 0, 0, 0, 0)
    # The old field is exactly what it was: every reader of it (the call log
    # keys its records on this string) goes on working.
    assert p["scanned_at"] == "03 Dec 2026, 20:05"
    assert p["scanned_at_ist"] == "2026-12-04T01:35+05:30"
    assert dt.datetime.fromisoformat(p["scanned_at_ist"]).utcoffset() == dt.timedelta(hours=5, minutes=30)
    partial = scan._build_payload([], "test", 0, False, 0, 0, 0, 0, 0, partial=True)
    assert partial["scanned_at"] == "03 Dec 2026, 20:05 (partial, scan in progress)"
    assert partial["scanned_at_ist"] == "2026-12-04T01:35+05:30"
