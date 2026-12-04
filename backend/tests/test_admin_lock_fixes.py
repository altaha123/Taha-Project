"""
The admin key: closed when it is unset, and in front of every route that
writes something shared.

Two things were wrong. The guard in main.py (and the copies in the social and
news routers) let everybody through when ADMIN_KEY was not set, so a deploy
that lost one environment variable opened every control endpoint without
anything looking different. And four /tracker routes that write the one
published track-record ledger had no guard at all.

The handlers are called over HTTP here, through the app's own routing, so the
header and the query string are both read the way a real request's are.
Nothing a route would actually DO is allowed to run: the tracker is replaced.
"""
import pytest
from fastapi import HTTPException

KEY = "test-admin-key"

TRACKER_WRITES = [
    ("/tracker/backfill", None),
    ("/tracker/add", {"symbol": "INFY"}),
    ("/tracker/remove?id=abc", None),
    ("/tracker/update", None),
    ("/tracker/purge-auto", None),
]


@pytest.fixture
def api(monkeypatch):
    """The app, with the tracker's writes recorded instead of made."""
    from fastapi.testclient import TestClient
    import main

    calls = []

    def note(name, answer):
        return lambda *a, **k: (calls.append(name), answer)[1]

    monkeypatch.setattr(main.tracker, "add", note("add", {"added": True}))
    monkeypatch.setattr(main.tracker, "remove", note("remove", {"removed": True}))
    monkeypatch.setattr(main.tracker, "update_all", note("update", {"updated": 0}))
    monkeypatch.setattr(main.tracker, "purge", note("purge", {"removed": 0}))
    monkeypatch.setattr(main.tracker, "listing", note("listing", {"count": 0}))
    monkeypatch.setattr(main, "_autotrack", note("backfill", {"added": 0}))
    monkeypatch.setitem(main._state, "payload", {"scanned_at": "now"})
    monkeypatch.setattr(main, "ADMIN_KEY", KEY)
    return TestClient(main.app), main, calls


def _post(c, path, body, key=None, **kw):
    if key is not None:                      # ?key=, beside any query already there
        path += ("&" if "?" in path else "?") + "key=" + key
    return c.post(path, json=body, **kw) if body is not None else c.post(path, **kw)


# ── The tracker's ledger ─────────────────────────────────────────────────────

@pytest.mark.parametrize("path,body", TRACKER_WRITES)
def test_a_tracker_write_without_the_key_is_refused(api, path, body):
    c, _main, calls = api
    assert _post(c, path, body).status_code == 401
    assert _post(c, path, body, headers={"X-Admin-Key": "wrong"}).status_code == 401
    assert _post(c, path, body, key="wrong").status_code == 401
    assert calls == [], "the ledger was written by a request with no key"


@pytest.mark.parametrize("path,body", TRACKER_WRITES)
def test_a_tracker_write_takes_the_key_in_the_header_or_the_query(api, path, body):
    c, _main, calls = api
    assert _post(c, path, body, headers={"X-Admin-Key": KEY}).status_code == 200
    assert _post(c, path, body, key=KEY).status_code == 200
    assert calls, "the route did nothing with the right key"


def test_reading_the_tracker_stays_open(api, monkeypatch):
    c, main, _calls = api
    monkeypatch.setattr(main.tracker, "stats", lambda source="": {"n": 0})
    monkeypatch.setattr(main.tracker, "export_csv", lambda: "symbol\n")
    assert c.get("/tracker/list").status_code == 200
    assert c.get("/tracker/stats").status_code == 200
    assert c.get("/tracker/export.csv").status_code == 200


# ── Closed when ADMIN_KEY is unset ───────────────────────────────────────────

@pytest.mark.parametrize("path,body", TRACKER_WRITES + [
    ("/scan/start", None), ("/intraday/stop", None), ("/special/refresh", None),
    ("/jobs/concalls", None), ("/admin/backup", None)])
def test_no_admin_key_on_the_server_means_closed_not_open(api, monkeypatch, path, body):
    c, main, calls = api
    monkeypatch.setattr(main, "ADMIN_KEY", "")
    for kw in ({}, {"headers": {"X-Admin-Key": "anything"}}, {"key": "anything"},
               {"key": ""}):
        r = _post(c, path, body, **kw)
        assert r.status_code == 401, (path, kw, r.status_code)
        assert "ADMIN_KEY is not set on the server" in r.json()["detail"]
    assert calls == []


@pytest.mark.parametrize("path", ["/jobs/daily-digest", "/jobs/policy-brief",
                                  "/jobs/weekly-brief"])
def test_the_mailing_jobs_are_closed_without_a_key_on_the_server(api, monkeypatch, path):
    c, main, _calls = api
    monkeypatch.setattr(main, "ADMIN_KEY", "")
    r = c.post(path, headers={"X-Admin-Key": "anything"})
    assert r.status_code == 403 and "ADMIN_KEY is not set" in r.json()["detail"]
    monkeypatch.setattr(main, "ADMIN_KEY", KEY)
    assert c.post(path).status_code == 403
    assert c.post(path, headers={"X-Admin-Key": "wrong"}).status_code == 403


def test_the_guard_itself(monkeypatch):
    import main
    monkeypatch.setattr(main, "ADMIN_KEY", "")
    for given in ("", "x", None, 0):
        assert main._admin_key_ok(given) is False
    with pytest.raises(HTTPException) as e:
        main._require_admin("")
    assert e.value.status_code == 401 and "not set" in e.value.detail

    monkeypatch.setattr(main, "ADMIN_KEY", KEY)
    assert main._admin_key_ok(KEY) is True
    main._require_admin(KEY)
    # A key with letters outside ASCII is a wrong key, not a server error.
    for given in ("", KEY + "x", KEY[:-1], "ключ", None):
        assert main._admin_key_ok(given) is False
        with pytest.raises(HTTPException) as e:
            main._require_admin(given)
        assert e.value.status_code == 401 and "not set" not in e.value.detail


# ── The routers that keep their own copy of the guard ────────────────────────

@pytest.mark.parametrize("module", ["social_routes", "news_routes"])
def test_the_social_routers_are_closed_without_a_key_on_the_server(monkeypatch, module):
    mod = __import__(module)
    monkeypatch.delenv("ADMIN_KEY", raising=False)
    for given in (None, "", "anything"):
        with pytest.raises(HTTPException) as e:
            mod._check_admin(given)
        assert e.value.status_code == 401
        assert "ADMIN_KEY is not set on the server" in e.value.detail
    monkeypatch.setenv("ADMIN_KEY", KEY)
    mod._check_admin(KEY)
    for given in (None, "", "wrong", "ключ"):
        with pytest.raises(HTTPException) as e:
            mod._check_admin(given)
        assert e.value.status_code == 401 and e.value.detail == "admin key required"


@pytest.mark.parametrize("module", ["broker_routes", "forum_routes", "advisor_routes"])
def test_the_member_routers_compare_the_key_safely(monkeypatch, module):
    mod = __import__(module)
    monkeypatch.setenv("ADMIN_KEY", KEY)
    mod._admin(KEY, None)
    mod._admin("", KEY)
    for key, header in (("", None), ("wrong", None), ("", "wrong"), ("ключ", None),
                        (KEY, "wrong")):
        with pytest.raises(HTTPException) as e:
            mod._admin(key, header)
        assert e.value.status_code == 401
    monkeypatch.delenv("ADMIN_KEY", raising=False)
    with pytest.raises(HTTPException) as e:
        mod._admin("", "")
    assert e.value.status_code == 401
