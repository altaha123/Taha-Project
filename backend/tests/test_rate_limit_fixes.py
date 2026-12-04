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


# ── Signing in ───────────────────────────────────────────────────────────────

def test_the_sign_in_ceilings_are_generous():
    """Indian mobile carriers put thousands of people behind one address. A
    ceiling tight enough to stop one person would lock out a neighbourhood."""
    assert main.AUTH_LINKS_PER_HOUR == 60
    assert main.AUTH_CODES_PER_HOUR == 120


def test_one_address_cannot_ask_for_sign_in_emails_without_end(fresh, monkeypatch):
    monkeypatch.setattr(main, "AUTH_LINKS_PER_HOUR", 3)
    flood = req(cf_connecting_ip="198.51.100.9")
    for i in range(3):
        assert main.auth_request_link({"email": "p%d@example.com" % i}, flood)["sent"] is True
    with pytest.raises(HTTPException) as e:
        main.auth_request_link({"email": "p9@example.com"}, flood)
    assert e.value.status_code == 429 and "try again later" in e.value.detail
    assert len(fresh) == 3, "the email over the limit was sent anyway"
    # Somebody else signs in as usual.
    other = req(cf_connecting_ip="198.51.100.10")
    assert main.auth_request_link({"email": "other@example.com"}, other)["sent"] is True


def test_the_real_ceiling_is_the_one_enforced(fresh):
    flood = req(cf_connecting_ip="198.51.100.9")
    for i in range(main.AUTH_LINKS_PER_HOUR):
        main.auth_request_link({"email": "p%d@example.com" % i}, flood)
    with pytest.raises(HTTPException) as e:
        main.auth_request_link({"email": "one.more@example.com"}, flood)
    assert e.value.status_code == 429 and len(fresh) == main.AUTH_LINKS_PER_HOUR


def test_one_address_cannot_guess_codes_without_end(fresh, monkeypatch):
    monkeypatch.setattr(main, "AUTH_CODES_PER_HOUR", 3)
    guesser = req(cf_connecting_ip="198.51.100.9")
    for i in range(3):
        with pytest.raises(HTTPException) as e:
            main.auth_verify_code({"email": "v%d@example.com" % i, "code": "000000"}, guesser)
        assert e.value.status_code == 400
    with pytest.raises(HTTPException) as e:
        main.auth_verify_code({"email": "v9@example.com", "code": "000000"}, guesser)
    assert e.value.status_code == 429 and "try again later" in e.value.detail
    # Asking for emails is counted apart from trying codes.
    assert main.auth_request_link({"email": "p@example.com"}, guesser)["sent"] is True


def test_a_real_sign_in_by_code_still_works_under_the_limit(fresh, monkeypatch):
    import re
    texts = []
    import mailer
    monkeypatch.setattr(mailer, "send",
                        lambda to, subject, html, text="", unsubscribe_url="":
                        (texts.append(text), (True, "test"))[1])
    who = req(cf_connecting_ip="198.51.100.9")
    main.auth_request_link({"email": "reader@example.com"}, who)
    code = re.search(r"\b(\d{6})\b", texts[-1]).group(1)
    out = main.auth_verify_code({"email": "reader@example.com", "code": code}, who)
    assert out["token"] and out["user"]["email"] == "reader@example.com"


def test_an_hour_later_the_count_starts_again(fresh, monkeypatch):
    monkeypatch.setattr(main, "AUTH_LINKS_PER_HOUR", 2)
    who = req(cf_connecting_ip="198.51.100.9")
    long_ago = main.time.time() - 3700
    main._auth_hits[("link", "198.51.100.9")] = [long_ago, long_ago]
    assert main.auth_request_link({"email": "a@example.com"}, who)["sent"] is True
    assert len(main._auth_hits[("link", "198.51.100.9")]) == 1, "old entries are dropped"


def test_a_call_with_no_request_is_not_counted(fresh, monkeypatch):
    """The other endpoint tests, and anything in the server that calls these
    handlers itself, pass no request."""
    monkeypatch.setattr(main, "AUTH_LINKS_PER_HOUR", 1)
    for i in range(3):
        assert main.auth_request_link({"email": "p%d@example.com" % i})["sent"] is True
    assert main._auth_hits == {}


def test_the_limiter_cannot_grow_without_bound(fresh):
    for i in range(5600):
        assert main._auth_throttle("link", req(cf_connecting_ip="10.%d.%d.1" % (i // 250, i % 250)),
                                   main.AUTH_LINKS_PER_HOUR) is False
    assert len(main._auth_hits) <= 5001
    assert max(len(v) for v in main._auth_hits.values()) <= main.AUTH_LINKS_PER_HOUR


def test_over_http_the_limit_reads_the_request(fresh, monkeypatch):
    """The handlers take the request as an optional argument; this is the
    check that FastAPI really hands it over, and that the page gets words."""
    from fastapi.testclient import TestClient
    monkeypatch.setattr(main, "AUTH_LINKS_PER_HOUR", 2)
    monkeypatch.setattr(main, "AUTH_CODES_PER_HOUR", 1)
    c = TestClient(main.app)
    head = {"CF-Connecting-IP": "198.51.100.9"}
    for i in range(2):
        assert c.post("/auth/request-link", json={"email": "p%d@example.com" % i},
                      headers=head).status_code == 200
    r = c.post("/auth/request-link", json={"email": "p9@example.com"}, headers=head)
    assert r.status_code == 429 and isinstance(r.json()["detail"], str)
    assert c.post("/auth/request-link", json={"email": "q@example.com"},
                  headers={"CF-Connecting-IP": "198.51.100.10"}).status_code == 200

    assert c.post("/auth/verify-code", json={"email": "p0@example.com", "code": "000000"},
                  headers=head).status_code == 400
    assert c.post("/auth/verify-code", json={"email": "p0@example.com", "code": "000000"},
                  headers=head).status_code == 429
