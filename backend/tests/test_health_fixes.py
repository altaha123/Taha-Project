"""
/health is public, and it printed where the accounts database lives on the
server's disk. It still reports everything else about the store — the
counts, and whether it can be opened at all — which is what the page is for.
"""
import json
import os
import tempfile

import pytest

import accounts as A
import main


@pytest.fixture
def health(monkeypatch):
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "accounts.db")
        A.reset_for_tests(path)
        A.complete_login(A.start_login("reader@example.com")["token"])

        def no_feed(sym):
            raise RuntimeError("offline")

        monkeypatch.setattr(main, "resolve", no_feed)
        yield main.health(), path, d


def test_the_public_health_page_names_no_path_on_the_server(health):
    out, path, folder = health
    assert A.stats()["path"] == path, "the store still knows where it is"
    assert "path" not in out["accounts"]
    text = json.dumps(out, default=str)
    assert path not in text and folder not in text


def test_everything_else_it_reported_is_still_there(health):
    out, _path, _folder = health
    assert out["accounts"]["ok"] is True and out["accounts"]["users"] == 1
    for field in ("with_holdings", "with_watchlist", "risk_profiled", "opted_in", "sessions"):
        assert field in out["accounts"], field
    for field in ("sentry", "email", "accounts", "digest", "data_layer"):
        assert field in out, field


def test_a_store_that_cannot_be_opened_still_says_so_without_the_path(health, monkeypatch):
    _out, path, _folder = health
    monkeypatch.setattr(A, "stats", lambda: {"ok": False, "error": "OperationalError: locked",
                                             "path": path})
    out = main.health()
    assert out["accounts"] == {"ok": False, "error": "OperationalError: locked"}
