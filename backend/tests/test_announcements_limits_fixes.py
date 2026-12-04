"""
/announcements/refresh and /announcements/probe: who may call them, and for
how many days.

Both were open to anybody and both make the server fetch from the exchanges.
`days` was passed straight into `range(days)`, a page at a time with pauses
between, so ?days=100000 was a request that held a worker more or less for
ever. No page calls either route.

Nothing here reaches an exchange: the poll and the probe are replaced, or
their fetchers are.
"""
import datetime as dt

import pytest
from fastapi.testclient import TestClient

import announcements as ann
import main

KEY = "test-admin-key"


@pytest.fixture
def api(monkeypatch):
    asked = []
    monkeypatch.setattr(main.ann, "poll", lambda days=None: asked.append(("poll", days)) or {"ok": 1})
    monkeypatch.setattr(main.ann, "probe", lambda days=2: asked.append(("probe", days)) or {"ok": 1})
    monkeypatch.setattr(main.ann, "poll_if_stale",
                        lambda seconds=None, background=True: asked.append(("stale", None)) or {"ok": 1})
    monkeypatch.setattr(main, "ADMIN_KEY", KEY)
    return TestClient(main.app), asked


@pytest.mark.parametrize("path", ["/announcements/refresh", "/announcements/probe",
                                  "/announcements/refresh?wait=false"])
def test_neither_route_answers_without_the_admin_key(api, path):
    c, asked = api
    assert c.get(path).status_code == 401
    assert c.get(path, headers={"X-Admin-Key": "wrong"}).status_code == 401
    assert asked == [], "the exchanges were polled for a request with no key"


def test_the_key_works_in_the_header_and_in_the_query(api):
    c, asked = api
    assert c.get("/announcements/refresh", headers={"X-Admin-Key": KEY}).status_code == 200
    assert c.get("/announcements/refresh?key=" + KEY).status_code == 200
    assert c.get("/announcements/probe", headers={"X-Admin-Key": KEY}).status_code == 200
    assert c.get("/announcements/refresh?wait=false&key=" + KEY).status_code == 200
    assert asked == [("poll", 3), ("poll", 3), ("probe", 2), ("stale", None)]


@pytest.mark.parametrize("given,served", [(1, 1), (3, 3), (7, 7), (8, 7), (100000, 7),
                                          (0, 1), (-5, 1)])
def test_a_call_may_ask_for_a_week_at_most(api, given, served):
    c, asked = api
    head = {"X-Admin-Key": KEY}
    assert c.get("/announcements/refresh?days=%d" % given, headers=head).status_code == 200
    assert c.get("/announcements/probe?days=%d" % given, headers=head).status_code == 200
    assert asked == [("poll", served), ("probe", served)]


def test_reading_the_feed_stays_open(api, monkeypatch):
    c, _asked = api
    monkeypatch.setattr(main.ann, "diagnose", lambda: {"ok": 1})
    assert c.get("/announcements/diag").status_code == 200


# ── The poller itself ────────────────────────────────────────────────────────

@pytest.fixture
def offline_poll(monkeypatch):
    """poll() with every fetch recorded instead of made, and no pauses."""
    days = []
    monkeypatch.setattr(ann, "_build_maps", lambda: None)
    monkeypatch.setattr(ann, "_fetch_day", lambda day, page: (days.append(day), ([], "none"))[1])
    monkeypatch.setattr(ann, "_nse_rows", lambda d=None: ([], "none"))
    monkeypatch.setattr(ann.time, "sleep", lambda s: None)
    saved = dict(ann._state)
    yield days
    ann._state.clear()
    ann._state.update(saved)


def test_the_poller_never_walks_back_without_end(offline_poll):
    ann.poll(days=10 ** 9)
    assert 0 < len(offline_poll) <= ann.MAX_POLL_DAYS
    today = dt.datetime.now(ann.IST).date()
    assert min(offline_poll) >= today - dt.timedelta(days=ann.MAX_POLL_DAYS)


def test_the_poller_still_reads_the_windows_its_own_callers_ask_for(offline_poll):
    """The order backfill reads up to 120 days through this same function;
    a week's ceiling here would have cut that short without a word."""
    assert ann.MAX_POLL_DAYS >= 120
    ann.poll(days=45)
    weekdays_in_45 = sum(1 for back in range(45) if back == 0 or
                         (dt.datetime.now(ann.IST).date() - dt.timedelta(days=back)).weekday() < 5)
    assert len(offline_poll) == weekdays_in_45
    offline_poll.clear()
    ann.poll(days=0)                      # nonsense means the default, as before
    assert 1 <= len(offline_poll) <= ann.LOOKBACK_DAYS


def test_the_probe_looks_back_a_week_at_most(monkeypatch):
    class Quiet:
        class cookies:
            @staticmethod
            def get_dict():
                return {}

        def get(self, *a, **k):
            raise RuntimeError("offline")

    monkeypatch.setattr(ann, "_session", Quiet())
    monkeypatch.setattr(ann, "_warm_session", lambda: None)
    monkeypatch.setattr(ann.requests, "get", Quiet().get, raising=False)
    for asked in (10 ** 12, 8, 7):
        first, last = ann.probe(days=asked)["date_range"].split(" to ")
        span = dt.datetime.strptime(last, "%Y%m%d") - dt.datetime.strptime(first, "%Y%m%d")
        assert span.days == 7
    first, last = ann.probe(days=2)["date_range"].split(" to ")
    assert (dt.datetime.strptime(last, "%Y%m%d") - dt.datetime.strptime(first, "%Y%m%d")).days == 2
