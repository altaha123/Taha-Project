"""
BSE and NSE refuse cloud data-centre IPs with HTTP 403, so production can
route exchange requests through an Indian proxy (EXCHANGE_PROXY). These tests
cover the three things that matter about that:
  · the proxy is used on every request, even when HTTPS_PROXY is also set
    (requests lets the environment override Session.proxies);
  · the proxy's password never reaches a page or a diagnostic;
  · when every source fails, the feed says it is unavailable rather than
    letting the page call an empty list a quiet week.
"""
import pytest

import announcements as A


def _with_proxy(monkeypatch, url):
    monkeypatch.setattr(A, "EXCHANGE_PROXY", url)
    monkeypatch.setattr(A, "PROXIES", {"http": url, "https": url} if url else {})


def test_every_exchange_request_goes_through_the_proxy(monkeypatch):
    url = "http://user:hunter22@in.proxy.example:8000"
    _with_proxy(monkeypatch, url)
    monkeypatch.setenv("HTTPS_PROXY", "http://some-other-proxy:1")
    seen = {}

    def fake_request(self, method, u, **kw):
        seen.update(kw)
        raise RuntimeError("stop")

    monkeypatch.setattr(A.requests.Session, "request", fake_request)
    try:
        A._session.request("GET", "https://api.bseindia.com/x")
    except RuntimeError:
        pass
    assert seen["proxies"] == {"http": url, "https": url}


def test_without_the_setting_requests_go_direct(monkeypatch):
    _with_proxy(monkeypatch, "")
    seen = {}

    def fake_request(self, method, u, **kw):
        seen.update(kw)
        raise RuntimeError("stop")

    monkeypatch.setattr(A.requests.Session, "request", fake_request)
    try:
        A._session.request("GET", "https://api.bseindia.com/x")
    except RuntimeError:
        pass
    assert not seen.get("proxies")
    assert A._proxy_label() == ""


def test_the_proxy_password_is_never_shown(monkeypatch):
    url = "http://user:hunter22@in.proxy.example:8000"
    _with_proxy(monkeypatch, url)
    msg = A._scrub("ProxyError at " + url + " with hunter22")
    assert "hunter22" not in msg
    assert A._proxy_label() == "in.proxy.example:8000"


def test_a_failed_feed_is_reported_as_unavailable_not_empty(monkeypatch):
    monkeypatch.setitem(A._state, "items", [])
    monkeypatch.setitem(A._state, "last_poll", "2026-12-04T14:08:00+05:30")
    monkeypatch.setitem(A._state, "error", "No source returned rows. Attempts: NSE: HTTP 403")
    assert A.feed()["unavailable"] is True


def test_a_feed_with_stored_filings_is_not_unavailable(monkeypatch):
    monkeypatch.setitem(A._state, "items", [{"importance": "high", "category": "Results", "symbol": "ABC"}])
    monkeypatch.setitem(A._state, "last_poll", "2026-12-04T14:08:00+05:30")
    monkeypatch.setitem(A._state, "error", "NSE list: timeout")
    assert A.feed()["unavailable"] is False


def test_before_the_first_poll_the_feed_is_loading_not_unavailable(monkeypatch):
    monkeypatch.setitem(A._state, "items", [])
    monkeypatch.setitem(A._state, "last_poll", None)
    monkeypatch.setitem(A._state, "error", None)
    assert A.feed()["unavailable"] is False


# ---------------------------------------------------------------------------
# A proxy value copied from an example is ignored, not used
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("bad", [
    "http://username:password@host:port",     # the example, pasted as is
    "http://user:pass@host",                   # no port
    "in.proxy.example:8000",                   # no scheme
    "ftp://u:p@in.proxy.example:21",
])
def test_an_unusable_proxy_value_is_reported_not_used(bad):
    assert A._proxy_problem(bad)


def test_a_real_proxy_value_is_accepted():
    assert A._proxy_problem("http://abc123:xyz789@in.provider.com:8000") == ""
    assert A._proxy_problem("") == ""


# ---------------------------------------------------------------------------
# The market-wide NSE feed goes the way NSE accepts from a data centre
# ---------------------------------------------------------------------------

class _JsonResp:
    status_code = 200

    def __init__(self, body):
        self._body = body

    def json(self):
        return self._body


def _nse_row(sym="ABC"):
    return {"desc": "Bagging/Receiving of orders/contracts", "attchmntText": "Order received",
            "symbol": sym, "sm_name": sym + " Ltd", "an_dt": "04-Dec-2026 10:00:00",
            "sort_date": "2026-12-04 10:00:00",
            "attchmntFile": "https://nsearchives.nseindia.com/corporate/x.pdf"}


def _fake_nse_http(monkeypatch, answer):
    import sys
    import types
    asked = []

    def get(url, params=None, referer=None, timeout=None):
        asked.append((url, params))
        return answer
    mod = types.SimpleNamespace(available=lambda: True, get=get)
    monkeypatch.setitem(sys.modules, "nse_http", mod)
    return asked


def test_the_nse_feed_uses_the_browser_handshake_first(monkeypatch):
    asked = _fake_nse_http(monkeypatch, _JsonResp({"data": [_nse_row()]}))

    def plain(*a, **k):
        raise AssertionError("the plain session must not be asked when nse_http answered")
    monkeypatch.setattr(A, "_nse_rows_plain", plain)
    out, note = A._nse_rows(3)
    assert note == "NSE: 1 rows" and out[0]["symbol"] == "ABC"
    url, params = asked[0]
    assert url.endswith("/api/corporate-announcements")
    assert params["index"] == "equities" and params["from_date"] and params["to_date"]


def test_a_refused_handshake_falls_back_to_the_plain_session(monkeypatch):
    _fake_nse_http(monkeypatch, None)
    monkeypatch.setattr(A, "_nse_rows_plain", lambda s, t: ([], "NSE: HTTP 403"))
    out, note = A._nse_rows(3)
    assert out == [] and note == "NSE: refused | plain NSE: HTTP 403"
