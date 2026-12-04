"""
The static site's response headers (frontend/vercel.json).

The site sent none: any page could be framed by another origin, and the
self-hosted fonts were re-validated on every visit. What is checked here is
the configuration Vercel reads, since there is no Vercel in a test run.
"""
import json
import os

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _config():
    with open(os.path.join(REPO, "frontend", "vercel.json"), encoding="utf-8") as f:
        return json.load(f)


def _headers_for(source):
    hit = [h for h in _config()["headers"] if h["source"] == source]
    assert len(hit) == 1, "expected exactly one headers entry for %s" % source
    return {h["key"]: h["value"] for h in hit[0]["headers"]}


def test_every_page_carries_the_basic_security_headers():
    h = _headers_for("/(.*)")
    assert h["X-Content-Type-Options"] == "nosniff"
    assert h["Referrer-Policy"] == "strict-origin-when-cross-origin"
    assert h["X-Frame-Options"] == "SAMEORIGIN"


def test_the_content_policy_only_says_who_may_frame_the_site():
    """The pages use inline scripts and CDNs. A script-src or default-src here
    would break them, so the policy is the framing rule and nothing else."""
    assert _headers_for("/(.*)")["Content-Security-Policy"] == "frame-ancestors 'self'"


def test_fonts_are_cached_for_a_long_time_and_nothing_else_is():
    assert _headers_for("/fonts/(.*)")["Cache-Control"] == "public, max-age=31536000, immutable"
    assert "Cache-Control" not in _headers_for("/(.*)")
    assert os.path.isdir(os.path.join(REPO, "frontend", "fonts"))


def test_what_was_already_configured_is_still_there():
    cfg = _config()
    assert cfg["$schema"] == "https://openapi.vercel.sh/vercel.json"
    assert _headers_for("/og/:path*")["Cache-Control"] == "public, max-age=3600, s-maxage=86400"
    for source in ("/stock-:symbol", "/sector-:slug", "/stocks", "/sitemap.xml"):
        assert _headers_for(source) == {"x-vercel-enable-rewrite-caching": "1"}
