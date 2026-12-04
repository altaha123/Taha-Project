"""
How large a request may be.

Nothing limited a request's body. FastAPI reads all of it into memory before
a route runs — before its login check, too — so one 300 MB POST to any public
route could take the 512 MB instance down.

Checked two ways: against a three-line app with small limits, so the edges
(exactly at the limit, one byte over, no declared length) are cheap to hit;
and against the real app, so the middleware is known to be installed, to be
outermost, and to answer in a way a browser on the site can read.
"""
import json

import pytest
from fastapi import Body, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.testclient import TestClient

import main

MB = 1024 * 1024


def _padded(size: int, **fields) -> bytes:
    """A JSON object of exactly `size` bytes."""
    base = json.dumps({**fields, "pad": ""}).encode()
    return json.dumps({**fields, "pad": "a" * (size - len(base))}).encode()


def _chunks(data: bytes, step: int = 64 * 1024):
    """Sent as a stream, so the request carries no Content-Length."""
    for i in range(0, len(data), step):
        yield data[i:i + step]


# ── A small app, small limits ────────────────────────────────────────────────

@pytest.fixture
def small(monkeypatch):
    monkeypatch.setattr(main, "MAX_BODY_BYTES", 1000)
    monkeypatch.setattr(main, "BODY_LIMITS", (("/upload", 5000),))
    app = FastAPI()

    @app.post("/echo")
    def echo(payload: dict = Body(...)):
        return {"pad": len(payload["pad"])}

    @app.post("/upload/photo")
    def upload(payload: dict = Body(...)):
        return {"pad": len(payload["pad"])}

    @app.post("/nobody")
    def nobody():
        return {"ok": True}

    app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"])
    app.add_middleware(main.BodyLimitMiddleware)
    return TestClient(app)


def test_a_request_at_the_limit_is_served(small):
    r = small.post("/echo", content=_padded(1000), headers={"Content-Type": "application/json"})
    assert r.status_code == 200 and r.json()["pad"] > 900


def test_one_byte_over_the_limit_is_refused(small):
    r = small.post("/echo", content=_padded(1001), headers={"Content-Type": "application/json"})
    assert r.status_code == 413
    assert "too large" in r.json()["detail"] and r.json()["limit_bytes"] == 1000
    # A browser on the site has to be allowed to read the refusal.
    assert r.headers["access-control-allow-origin"] == "*"


def test_a_route_that_reads_no_body_refuses_a_large_one_too(small):
    assert small.post("/nobody", content=b"x" * 1001).status_code == 413
    assert small.post("/nobody", content=b"x" * 1000).status_code == 200


def test_a_request_with_no_declared_length_is_counted_as_it_arrives(small):
    head = {"Content-Type": "application/json", "Origin": "https://altahascreener.in"}
    ok = small.post("/echo", content=_chunks(_padded(1000), 100), headers=head)
    assert "content-length" not in ok.request.headers
    assert ok.status_code == 200

    over = small.post("/echo", content=_chunks(_padded(1001), 100), headers=head)
    assert "content-length" not in over.request.headers
    assert over.status_code == 413 and "too large" in over.json()["detail"]
    assert over.headers["access-control-allow-origin"] == "*"


def test_an_upload_route_takes_more_but_not_anything(small):
    head = {"Content-Type": "application/json"}
    assert small.post("/upload/photo", content=_padded(5000), headers=head).status_code == 200
    assert small.post("/upload/photo", content=_padded(5001), headers=head).status_code == 413
    assert small.post("/upload/photo", content=_chunks(_padded(5001), 500),
                      headers=head).status_code == 413
    # The larger limit belongs to that route, not to its neighbours.
    assert small.post("/echo", content=_padded(5000), headers=head).status_code == 413


def test_requests_that_are_not_posts_are_untouched(small):
    assert small.get("/echo").status_code == 405
    assert small.options("/echo", headers={
        "Origin": "https://altahascreener.in",
        "Access-Control-Request-Method": "POST"}).status_code == 200


# ── The real app ─────────────────────────────────────────────────────────────

def test_the_limit_is_installed_outside_everything_else():
    """app.user_middleware lists the outermost first. Anything outside this
    one would read the body before it was counted."""
    assert main.app.user_middleware[0].cls is main.BodyLimitMiddleware


def test_the_default_is_two_megabytes_and_each_upload_clears_its_own_cap():
    import research_deck
    import wealth_cas
    assert main._body_limit("/auth/request-link") == 2 * MB
    assert main._body_limit("/wealth/clients/3/import") == 2 * MB
    # Base64 makes a file a third larger, and it travels inside JSON.
    assert main._body_limit("/admin/research/media") > research_deck.MAX_UPLOAD_BYTES * 4 / 3 + MB
    assert main._body_limit("/wealth/cas/parse") > wealth_cas.MAX_PDF_BYTES * 1.4 + MB
    assert main._body_limit("/wealth/restore") > 25 * MB      # the page's own cap on the file
    assert max(limit for _p, limit in main.BODY_LIMITS) <= 32 * MB


def test_every_route_given_a_larger_limit_exists():
    """A limit for a path nobody serves is a limit that has drifted."""
    posts = {r.path for r in main.app.routes if "POST" in (getattr(r, "methods", None) or ())}
    for prefix, _limit in main.BODY_LIMITS:
        assert prefix in posts, prefix


def test_the_real_app_refuses_an_oversized_post_before_the_route_runs(monkeypatch):
    called = []
    monkeypatch.setattr(main, "_site", lambda: called.append("route ran") or "x")
    c = TestClient(main.app)
    head = {"Content-Type": "application/json", "Origin": "https://altahascreener.in"}

    r = c.post("/auth/request-link", content=_padded(2 * MB + 1, email="not-an-address"),
               headers=head)
    assert r.status_code == 413 and "2 MB" in r.json()["detail"]
    assert r.headers["access-control-allow-origin"] == "*"

    # The same, sent as a stream: nothing declares the size.
    r = c.post("/auth/request-link",
               content=_chunks(_padded(2 * MB + 1, email="not-an-address")), headers=head)
    assert r.status_code == 413 and "2 MB" in r.json()["detail"]
    assert r.headers["access-control-allow-origin"] == "*"
    assert called == []


def test_the_real_app_still_serves_a_request_at_the_limit():
    """Exactly 2 MB reaches the route, which answers for itself: 400, because
    the address in it is not one."""
    c = TestClient(main.app)
    r = c.post("/auth/request-link", content=_padded(2 * MB, email="not-an-address"),
               headers={"Content-Type": "application/json"})
    assert r.status_code == 400 and "email address" in r.json()["detail"]
