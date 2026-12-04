"""The ledger routes pass a retried request's idempotency_key through, so
a trade sent twice by a flaky connection is written once."""
import importlib

import pytest


@pytest.fixture
def routes(monkeypatch, tmp_path):
    import accounts
    accounts.reset_for_tests(str(tmp_path / "accounts.db"))
    import wealth_routes
    importlib.reload(wealth_routes)
    calls = []

    def fake(fn_name):
        def f(*a, **k):
            calls.append((fn_name, k.get("idem_key")))
            return {"added": 1, "duplicate": len([c for c in calls if c[1] and c[1] == k.get("idem_key")]) > 1}
        return f

    monkeypatch.setattr(wealth_routes, "_manager", lambda auth: {"id": 7, "email": "pm@example.com"})
    monkeypatch.setattr(wealth_routes, "_note", lambda *a, **k: calls.append(("note", None)))
    monkeypatch.setattr(wealth_routes, "_cname", lambda u, c: "Client")
    monkeypatch.setattr(wealth_routes.W, "add_events", fake("add"))
    monkeypatch.setattr(wealth_routes.W, "import_rows", fake("import"))
    return wealth_routes, calls


def test_the_events_route_passes_the_key_and_notes_a_trade_once(routes):
    r, calls = routes
    body = {"kind": "buy", "symbol": "TCS", "qty": 1, "price": 3500, "idempotency_key": "abcd1234"}
    assert r.wealth_add_events(1, body, None)["duplicate"] is False
    assert r.wealth_add_events(1, body, None)["duplicate"] is True
    assert ("add", "abcd1234") in calls
    assert [c for c in calls if c[0] == "note"] == [("note", None)]


def test_the_import_route_passes_the_key(routes):
    r, calls = routes
    r.wealth_import(1, {"text": "TCS,1,3500", "idempotency_key": "efgh5678"}, None)
    assert ("import", "efgh5678") in calls


def test_without_a_key_nothing_changes(routes):
    r, calls = routes
    r.wealth_add_events(1, {"kind": "buy", "symbol": "TCS", "qty": 1, "price": 3500}, None)
    assert ("add", None) in calls
