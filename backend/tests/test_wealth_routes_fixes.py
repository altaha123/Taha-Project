"""Wealth desk routes: a malformed request is answered with a plain 400, never
a 500.

No network: quotes and the market pulse are fixed tables."""
import os
import tempfile

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import accounts
import wealth as W
import wealth_billing as WB
import wealth_share as WS


@pytest.fixture(autouse=True)
def fresh_db():
    with tempfile.TemporaryDirectory() as d:
        accounts.reset_for_tests(os.path.join(d, "accounts.db"))
        yield
        accounts.reset_for_tests(os.path.join(d, "accounts.db"))


@pytest.fixture
def routes(monkeypatch):
    import wealth_routes
    monkeypatch.setattr(wealth_routes, "QUOTES", {"TCS": {"symbol": "TCS", "ltp": 3500.0}})
    monkeypatch.setattr(wealth_routes, "PULSE", ([], [], [], {}))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    return wealth_routes


@pytest.fixture
def http(routes):
    app = FastAPI()
    app.include_router(routes.router)
    return TestClient(app, raise_server_exceptions=False)


def person(email):
    done = accounts.complete_login(accounts.start_login(email)["token"])
    return {"Authorization": "Bearer " + done["session"]}, accounts.user_for_session(done["session"])


def desk_with_tcs(email="nadia@example.com"):
    auth, u = person(email)
    W.save_desk(u["id"], {"display_name": "Nadia Rahman", "firm": "Rahman Wealth"})
    c = W.create_client(u["id"], {"name": "Ayesha Kapoor", "since": "2025-01-01"})
    W.add_events(u["id"], c["id"], [{"kind": "buy", "symbol": "TCS", "qty": 10, "price": 3000, "on_date": "2025-01-05"}])
    return auth, u, c


def _plain(r):
    """A 400 with a sentence a person can read, not a traceback or a 500."""
    assert r.status_code == 400, (r.status_code, r.text)
    msg = r.json()["detail"]
    assert isinstance(msg, str) and msg and "Traceback" not in msg and "invalid literal" not in msg
    return msg


# ── 1. Bad input is a 400 ───────────────────────────────────────────────────
@pytest.mark.parametrize("body", [
    {"model_id": "x"},
    {"model_id": [1]},
    {"min_trade_inr": "x"},
    {"min_trade_inr": {"a": 1}},
    {"min_trade_inr": "nan"},
    {"client_ids": 5},
    {"client_ids": "abc"},
    {"client_ids": ["x"]},
    {"client_ids": [{"id": 1}]},
])
def test_demo_rebalance_refuses_bad_input_plainly(http, body):
    _plain(http.post("/wealth/demo/rebalance", json=body))


def test_demo_rebalance_still_runs_with_good_or_no_input(http):
    assert http.post("/wealth/demo/rebalance", json={}).status_code == 200
    r = http.post("/wealth/demo/rebalance", json={"model_id": 1, "min_trade_inr": 5000, "client_ids": []})
    assert r.status_code == 200 and "clients" in r.json()
    assert http.post("/wealth/demo/rebalance", json={"model_id": "1", "min_trade_inr": "5000"}).status_code == 200


@pytest.mark.parametrize("body", [
    {"min_trade_inr": "x"},
    {"client_ids": 5},
    {"client_ids": ["x"]},
])
def test_rebalance_on_a_real_desk_refuses_bad_input_plainly(http, body):
    auth, u, c = desk_with_tcs()
    m = WB.save_model(u["id"], {"name": "Core", "targets": [{"symbol": "TCS", "weight": 60}]})
    _plain(http.post(f"/wealth/models/{m['id']}/rebalance", json=body, headers=auth))
    ok = http.post(f"/wealth/models/{m['id']}/rebalance", json={"client_ids": [c["id"]]}, headers=auth)
    assert ok.status_code == 200


@pytest.mark.parametrize("body", [
    {"client_id": "x"},
    {"client_id": [1]},
    {"client_id": {"id": 1}},
])
def test_stress_test_refuses_a_bad_client_plainly(http, body):
    _plain(http.post("/wealth/demo/stress", json=body))
    auth, u, c = desk_with_tcs()
    _plain(http.post("/wealth/advisor/stress", json=body, headers=auth))


def test_stress_test_still_runs(http):
    assert http.post("/wealth/demo/stress", json={}).status_code == 200
    assert http.post("/wealth/demo/stress", json={"preset": "crash_20", "custom_shocks": "nonsense"}).status_code == 200
    auth, u, c = desk_with_tcs()
    r = http.post("/wealth/advisor/stress", json={"client_id": c["id"]}, headers=auth)
    assert r.status_code == 200
    assert http.post("/wealth/advisor/stress", json={"client_id": str(c["id"])}, headers=auth).status_code == 200


@pytest.mark.parametrize("body", [
    {},
    {"symbol": ""},
    {"symbol": None},
    {"symbol": "!!!"},
    {"symbol": ["TCS"]},
    {"symbol": {"a": 1}},
    {"symbol": "X" * 200},
])
def test_memo_refuses_a_missing_or_bad_symbol_plainly(http, body):
    auth, u, c = desk_with_tcs()
    _plain(http.post("/wealth/advisor/memo", json=body, headers=auth))


def test_memo_for_a_stock_nobody_holds_is_a_404_and_a_held_one_is_drafted(http):
    auth, u, c = desk_with_tcs()
    assert http.post("/wealth/advisor/memo", json={"symbol": "INFY"}, headers=auth).status_code == 404
    r = http.post("/wealth/advisor/memo", json={"symbol": "tcs"}, headers=auth)
    assert r.status_code == 200 and r.json()["bullets"]

