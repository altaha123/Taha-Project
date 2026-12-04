"""
Who a visitor is, for the rate limits, and the two sign-in routes that had
no limit at all.

The limits were keyed on the first X-Forwarded-For entry, which is whatever
the caller chose to send: a proxy appends its own entry after it. Anybody who
changed that header on each request was a new visitor every time.

Handlers are called directly, as the other endpoint tests do, with a request
that carries only what the code reads: headers and the socket's peer.
"""
import os
import tempfile
import types

import pytest
from fastapi import HTTPException

import accounts as A
import main


def req(client="10.0.0.1", **headers):
    return types.SimpleNamespace(
        headers={k.replace("_", "-"): v for k, v in headers.items()},
        client=types.SimpleNamespace(host=client) if client else None)


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    """A clean database, a mailer that records, and empty limiters."""
    sent = []
    with tempfile.TemporaryDirectory() as d:
        A.reset_for_tests(os.path.join(d, "accounts.db"))
        import mailer
        monkeypatch.setattr(mailer, "send",
                            lambda to, subject, html, text="", unsubscribe_url="":
                            (sent.append(to), (True, "test"))[1])
        monkeypatch.setattr(mailer, "provider", lambda: "test")
        monkeypatch.setattr(main, "_waitlist_hits", {})
        monkeypatch.setattr(main, "_auth_hits", {}, raising=False)
        yield sent


# ── Which address counts ─────────────────────────────────────────────────────

def test_the_address_the_edge_reports_wins_over_the_one_the_caller_typed():
    r = req(cf_connecting_ip="198.51.100.9", x_forwarded_for="1.2.3.4, 10.0.0.2")
    assert main._client_ip(r) == "198.51.100.9"
    r = req(true_client_ip=" 198.51.100.7 ", x_forwarded_for="1.2.3.4")
    assert main._client_ip(r) == "198.51.100.7"
    r = req(cf_connecting_ip="198.51.100.9", true_client_ip="198.51.100.7")
    assert main._client_ip(r) == "198.51.100.9"


def test_without_those_headers_nothing_changes():
    assert main._client_ip(req(x_forwarded_for="203.0.113.7, 10.0.0.2")) == "203.0.113.7"
    assert main._client_ip(req(client="192.0.2.5")) == "192.0.2.5"
    assert main._client_ip(req(client=None)) == "unknown"
    assert main._client_ip(req(client=None), default=None) is None
    assert main._client_ip(None) == "unknown"
    # An empty header is no header.
    assert main._client_ip(req(cf_connecting_ip="  ", x_forwarded_for="203.0.113.7")) == "203.0.113.7"


def test_changing_the_forwarded_header_no_longer_resets_the_waitlist_limit():
    """What the old key allowed: a new X-Forwarded-For per request, a new
    visitor per request, and no ceiling on the rows written."""
    for i in range(main.WAITLIST_PER_HOUR):
        main.join_pro_waitlist(
            req(cf_connecting_ip="198.51.100.9", x_forwarded_for="10.9.9.%d" % i),
            {"email": "p%d@example.com" % i})
    with pytest.raises(HTTPException) as e:
        main.join_pro_waitlist(
            req(cf_connecting_ip="198.51.100.9", x_forwarded_for="10.9.9.250"),
            {"email": "one.more@example.com"})
    assert e.value.status_code == 429
    # Somebody else, behind the same forged header, is unaffected.
    assert main.join_pro_waitlist(
        req(cf_connecting_ip="198.51.100.10", x_forwarded_for="10.9.9.250"),
        {"email": "other@example.com"})["joined"]


def test_the_explanation_limit_is_keyed_on_the_same_address(monkeypatch):
    seen = []
    fake = types.SimpleNamespace(
        configured=lambda: True, cached=lambda k, h: None,
        gate=lambda visitor=None: seen.append(visitor) or {"available": False},
        explain=lambda *a, **k: {})
    monkeypatch.setattr(main, "score_explain", fake)
    main.explain_score("RELIANCE", req(cf_connecting_ip="198.51.100.9",
                                       x_forwarded_for="1.2.3.4"))
    main.explain_score("RELIANCE", req(x_forwarded_for="203.0.113.7, 10.0.0.2"))
    main.explain_score("RELIANCE", req(client=None))
    assert seen == ["198.51.100.9", "203.0.113.7", None]
