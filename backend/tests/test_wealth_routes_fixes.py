"""Wealth desk routes: a malformed request is answered with a plain 400, never
a 500, and the plan limits hold on every way a client can come back to a desk
(only when WEALTH_BILLING_ENFORCE is on; off, nothing changes).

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


# ── 2. Plan limits on every way a client comes back (ENFORCE on only) ───────
def full_solo_desk(email, closed=1):
    """A Solo desk (3 active clients allowed) holding 3 active clients and
    `closed` closed ones."""
    auth, u = person(email)
    W.save_desk(u["id"], {"display_name": email.split("@")[0], "firm": "Rahman Wealth"})
    active = [W.create_client(u["id"], {"name": f"Active {i}", "since": "2025-01-01"}) for i in range(3)]
    shut = [W.create_client(u["id"], {"name": f"Closed {i}", "since": "2025-01-01", "status": "closed"})
            for i in range(closed)]
    return auth, u, active, shut


@pytest.fixture
def enforce(monkeypatch):
    monkeypatch.setenv("WEALTH_BILLING_ENFORCE", "on")


def test_with_enforcement_off_nothing_is_capped(http, monkeypatch):
    monkeypatch.delenv("WEALTH_BILLING_ENFORCE", raising=False)
    auth, u, active, shut = full_solo_desk("nadia@example.com")
    assert http.put(f"/wealth/clients/{shut[0]['id']}", json={"status": "active"}, headers=auth).status_code == 200
    backup = WS.export_desk(u["id"])
    r = http.post("/wealth/restore", json={"backup": backup}, headers=auth)
    assert r.status_code == 200 and r.json()["clients"] == 4
    assert http.put("/wealth/branding", json={"white_label": True}, headers=auth).status_code == 200
    assert W.get_desk(u["id"])["branding"]["white_label"] is True


def test_reopening_a_closed_client_counts_against_the_plan(http, enforce):
    auth, u, active, shut = full_solo_desk("nadia@example.com")
    r = http.put(f"/wealth/clients/{shut[0]['id']}", json={"status": "active"}, headers=auth)
    assert "Solo plan includes up to 3 active clients" in _plain(r)
    assert W._client_row(W._conn(), u["id"], shut[0]["id"])["status"] == "closed"
    # Everything else about a closed client can still be edited, and an
    # active one can be paused, closed and edited as before.
    assert http.put(f"/wealth/clients/{shut[0]['id']}", json={"notes": "Left in March"}, headers=auth).status_code == 200
    assert http.put(f"/wealth/clients/{shut[0]['id']}", json={"status": "closed", "city": "Pune"}, headers=auth).status_code == 200
    assert http.put(f"/wealth/clients/{active[0]['id']}", json={"status": "paused"}, headers=auth).status_code == 200
    assert http.put(f"/wealth/clients/{active[0]['id']}", json={"status": "active"}, headers=auth).status_code == 200
    # With room on the plan the same reopen goes through.
    assert http.put(f"/wealth/clients/{active[1]['id']}", json={"status": "closed"}, headers=auth).status_code == 200
    assert http.put(f"/wealth/clients/{shut[0]['id']}", json={"status": "active"}, headers=auth).status_code == 200


def test_restoring_a_backup_counts_its_active_clients(http, enforce):
    auth, u, active, shut = full_solo_desk("nadia@example.com")
    backup = WS.export_desk(u["id"])
    before = len(W.load(u["id"])["clients"])
    r = http.post("/wealth/restore", json={"backup": backup}, headers=auth)
    assert "up to 3 active clients" in _plain(r)
    assert len(W.load(u["id"])["clients"]) == before
    # A backup of closed clients only adds no active client, and is taken.
    only_closed = dict(backup, clients=[c for c in backup["clients"] if c.get("status") == "closed"])
    r = http.post("/wealth/restore", json={"backup": only_closed}, headers=auth)
    assert r.status_code == 200 and r.json()["clients"] == 1
    # On a plan with room the whole file is taken.
    WB._activate_plan(u["id"], "advisor", "monthly")
    r = http.post("/wealth/restore", json={"backup": backup}, headers=auth)
    assert r.status_code == 200 and r.json()["clients"] == 4


def test_a_restore_with_no_backup_in_it_is_still_a_plain_400(http, enforce):
    auth, u, active, shut = full_solo_desk("nadia@example.com")
    for body in ({}, {"backup": "x"}, {"backup": {"clients": 5}}, {"backup": {"clients": ["x", 3]}}):
        _plain(http.post("/wealth/restore", json=body, headers=auth))


def test_merging_an_offered_desk_counts_its_active_clients(http, enforce):
    auth_a, a, _, _ = full_solo_desk("sender@example.com")
    auth_b, b, _, _ = full_solo_desk("receiver@example.com")
    t = WS.start_transfer(a["id"], {"email": "receiver@example.com"})
    r = http.post(f"/wealth/share/transfer/{t['id']}/accept", json={"merge": True}, headers=auth_b)
    assert "up to 3 active clients" in _plain(r)
    assert len(W.load(a["id"])["clients"]) == 4 and len(W.load(b["id"])["clients"]) == 4
    WB._activate_plan(b["id"], "advisor", "monthly")
    r = http.post(f"/wealth/share/transfer/{t['id']}/accept", json={"merge": True}, headers=auth_b)
    assert r.status_code == 200 and len(W.load(b["id"])["clients"]) == 8


def test_an_offer_that_is_not_yours_reads_as_not_there(http, enforce):
    auth_a, a, _, _ = full_solo_desk("sender@example.com")
    auth_c, c, _, _ = full_solo_desk("stranger@example.com")
    t = WS.start_transfer(a["id"], {"email": "receiver@example.com"})
    assert http.post(f"/wealth/share/transfer/{t['id']}/accept", json={"merge": True}, headers=auth_c).status_code == 404


def test_white_label_needs_a_plan_that_includes_it(http, enforce):
    auth, u, _, _ = full_solo_desk("nadia@example.com")
    r = http.put("/wealth/branding", json={"white_label": True, "gstin": "27AABCR1234F1Z5"}, headers=auth)
    assert "White-label" in _plain(r)
    assert W.get_desk(u["id"])["branding"]["white_label"] is False
    # The rest of the form saves without it.
    assert http.put("/wealth/branding", json={"white_label": False, "gstin": "27AABCR1234F1Z5"}, headers=auth).status_code == 200
    assert W.get_desk(u["id"])["branding"]["gstin"] == "27AABCR1234F1Z5"
    WB._activate_plan(u["id"], "firm", "monthly")
    assert http.put("/wealth/branding", json={"white_label": True}, headers=auth).status_code == 200
    assert W.get_desk(u["id"])["branding"]["white_label"] is True
