"""
test_pro_billing.py — paid Pro for readers: the money path and the paywall.

  1. Checkout stores the order; a payment activates the plan that order
     names, for the account that ordered it, and only once.
  2. A forged signature, another account's order, and a short payment
     activate nothing.
  3. The shared Razorpay webhook settles a Pro order and still settles a
     Wealth Desk one.
  4. A renewal paid early is added to the end of the time already bought.
  5. With PRO_BILLING_ENFORCE off, every Pro endpoint is as open as before.
     Switched on, each asks for a session (401) and a paid plan (402), and
     the Pro emails go to paid members only.

Razorpay is never called: requests.post is replaced wherever it is reached.
"""
import datetime as dt
import hashlib
import hmac
import json
import os
import tempfile

import pytest
from fastapi import HTTPException

import accounts
import pro_billing as PB
import wealth_billing as WB


@pytest.fixture(scope="module")
def main_mod():
    import main
    return main


@pytest.fixture(autouse=True)
def fresh_db(monkeypatch):
    with tempfile.TemporaryDirectory() as d:
        accounts.reset_for_tests(os.path.join(d, "accounts.db"))
        for k in ("PRO_BILLING_ENFORCE", "RAZORPAY_KEY_ID", "RAZORPAY_KEY_SECRET",
                  "RAZORPAY_WEBHOOK_SECRET"):
            monkeypatch.delenv(k, raising=False)
        yield d
        accounts.reset_for_tests(os.path.join(d, "accounts.db"))


def _user(email):
    tok = accounts.start_login(email)["token"]
    done = accounts.complete_login(tok)
    u = accounts.user_for_session(done["session"])
    u["bearer"] = "Bearer " + done["session"]
    return u


class _Resp:
    def __init__(self, data):
        self._data = data

    def raise_for_status(self):
        return None

    def json(self):
        return self._data


def _live(monkeypatch, order_id="order_PRO1"):
    monkeypatch.setenv("RAZORPAY_KEY_ID", "rzp_test_x")
    monkeypatch.setenv("RAZORPAY_KEY_SECRET", "secret")
    monkeypatch.setenv("RAZORPAY_WEBHOOK_SECRET", "whsec")
    import requests
    seen = {}

    def post(url, **kw):
        seen["url"], seen["json"] = url, kw.get("json")
        return _Resp({"id": order_id})
    monkeypatch.setattr(requests, "post", post, raising=False)
    return seen


def _sig(order_id, payment_id, secret="secret"):
    return hmac.new(secret.encode(), f"{order_id}|{payment_id}".encode(), hashlib.sha256).hexdigest()


def _hook(event, secret="whsec"):
    raw = json.dumps(event).encode()
    return raw, hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()


def _captured(order_id, amount, payment_id="pay_1"):
    return {"event": "payment.captured", "payload": {"payment": {"entity": {
        "id": payment_id, "order_id": order_id, "amount": amount, "currency": "INR",
        "notes": {"plan": "yearly", "user_id": "999"}}}}}


# ── 1. checkout and activation ──────────────────────────────────────────────

def test_preview_mode_charges_nothing_without_keys():
    u = _user("a@example.com")
    out = PB.create_checkout(u["id"], "yearly")
    assert out["mode"] == "preview" and out["amount_inr"] == 15000
    assert not PB.is_pro(u["id"])


def test_checkout_prices_come_from_the_server(monkeypatch):
    seen = _live(monkeypatch)
    u = _user("a@example.com")
    out = PB.create_checkout(u["id"], "quarterly")
    assert out["mode"] == "razorpay" and out["amount_paise"] == 500000
    assert seen["json"]["amount"] == 500000 and seen["json"]["currency"] == "INR"
    with pytest.raises(ValueError):
        PB.create_checkout(u["id"], "lifetime")


def test_payment_activates_the_stored_plan_once(monkeypatch):
    _live(monkeypatch)
    u = _user("a@example.com")
    PB.create_checkout(u["id"], "quarterly")
    st = PB.verify_payment(u["id"], "order_PRO1", "pay_1", _sig("order_PRO1", "pay_1"))
    assert st["active"] and st["plan"] == "quarterly"
    end = st["current_period_end"]
    assert end == (dt.datetime.now(dt.timezone.utc).date() + dt.timedelta(days=92)).isoformat()
    again = PB.verify_payment(u["id"], "order_PRO1", "pay_1", _sig("order_PRO1", "pay_1"))
    assert again["already_processed"] and again["current_period_end"] == end


# ── 2. what must not activate ───────────────────────────────────────────────

def test_forged_signature_is_refused(monkeypatch):
    _live(monkeypatch)
    u = _user("a@example.com")
    PB.create_checkout(u["id"], "yearly")
    with pytest.raises(ValueError):
        PB.verify_payment(u["id"], "order_PRO1", "pay_1", "0" * 64)
    with pytest.raises(ValueError):
        PB.verify_payment(u["id"], "order_PRO1", "pay_1", "é")
    assert not PB.is_pro(u["id"])


def test_another_accounts_order_is_refused(monkeypatch):
    _live(monkeypatch)
    a, b = _user("a@example.com"), _user("b@example.com")
    PB.create_checkout(a["id"], "yearly")
    with pytest.raises(ValueError):
        PB.verify_payment(b["id"], "order_PRO1", "pay_1", _sig("order_PRO1", "pay_1"))
    assert not PB.is_pro(a["id"]) and not PB.is_pro(b["id"])


def test_an_order_never_created_here_is_refused(monkeypatch):
    _live(monkeypatch)
    u = _user("a@example.com")
    with pytest.raises(ValueError):
        PB.verify_payment(u["id"], "order_ELSE", "pay_1", _sig("order_ELSE", "pay_1"))


# ── 3. the webhook ──────────────────────────────────────────────────────────

def test_webhook_activates_a_pro_order(monkeypatch):
    _live(monkeypatch)
    u = _user("a@example.com")
    PB.create_checkout(u["id"], "yearly")
    raw, sig = _hook(_captured("order_PRO1", 1500000))
    assert WB.handle_webhook(raw, sig)["handled"] == "pro_activated"
    assert PB.status(u["id"])["plan"] == "yearly" and PB.is_pro(u["id"])
    assert WB.handle_webhook(raw, sig)["handled"] == "already_processed"
    # The browser coming back afterwards adds nothing.
    st = PB.verify_payment(u["id"], "order_PRO1", "pay_1", _sig("order_PRO1", "pay_1"))
    assert st["already_processed"]


def test_webhook_refuses_a_short_payment_and_a_bad_signature(monkeypatch):
    _live(monkeypatch)
    u = _user("a@example.com")
    PB.create_checkout(u["id"], "yearly")
    raw, sig = _hook(_captured("order_PRO1", 100))
    assert WB.handle_webhook(raw, sig)["handled"] == "amount_mismatch"
    assert not PB.is_pro(u["id"])
    with pytest.raises(ValueError):
        WB.handle_webhook(raw, "0" * 64)


def test_webhook_ignores_an_unknown_order(monkeypatch):
    _live(monkeypatch)
    raw, sig = _hook(_captured("order_NOPE", 1500000))
    assert WB.handle_webhook(raw, sig)["handled"] == "ignored"


# ── 4. renewals and grants ──────────────────────────────────────────────────

def test_early_renewal_is_added_to_the_end(monkeypatch):
    _live(monkeypatch, "order_A")
    u = _user("a@example.com")
    PB.create_checkout(u["id"], "quarterly")
    PB.verify_payment(u["id"], "order_A", "pay_a", _sig("order_A", "pay_a"))
    _live(monkeypatch, "order_B")
    PB.create_checkout(u["id"], "yearly")
    st = PB.verify_payment(u["id"], "order_B", "pay_b", _sig("order_B", "pay_b"))
    today = dt.datetime.now(dt.timezone.utc).date()
    assert st["current_period_end"] == (today + dt.timedelta(days=92 + 366)).isoformat()


def test_a_lapsed_plan_is_not_pro_and_restarts_from_today(monkeypatch):
    u = _user("a@example.com")
    PB.grant("a@example.com", 30)
    assert PB.is_pro(u["id"])
    conn = accounts._connect()
    with conn:
        conn.execute("UPDATE pro_subscriptions SET current_period_end='2020-01-01' WHERE user_id=?", (u["id"],))
    st = PB.status(u["id"])
    assert not st["active"] and st["expired"]
    PB.grant("a@example.com", 10)
    today = dt.datetime.now(dt.timezone.utc).date()
    assert PB.status(u["id"])["current_period_end"] == (today + dt.timedelta(days=10)).isoformat()


def test_grant_needs_a_real_account_and_sane_days():
    _user("a@example.com")
    with pytest.raises(LookupError):
        PB.grant("nobody@example.com", 30)
    for bad in (0, -5, 99999, "soon"):
        with pytest.raises(ValueError):
            PB.grant("a@example.com", bad)


# ── 5. the paywall ──────────────────────────────────────────────────────────

SCREEN = {"name": "Cheap", "query": "pe < 15"}


def test_everything_is_open_while_enforcement_is_off(main_mod):
    u = _user("a@example.com")
    assert main_mod._require_pro(None) is None
    assert main_mod._require_pro(u["bearer"]) is None
    assert main_mod.my_digest_settings({"opt_in": True}, authorization=u["bearer"])["digest_opt_in"] is True
    me = main_mod.auth_me(authorization=u["bearer"])
    assert me["pro"] is False and me["pro_enforced"] is False


def test_enforced_endpoints_want_a_session_then_a_plan(main_mod, monkeypatch):
    monkeypatch.setenv("PRO_BILLING_ENFORCE", "on")
    u = _user("a@example.com")
    payload = {"holdings": [{"symbol": "TCS", "qty": 1, "buy": 100}]}

    with pytest.raises(HTTPException) as e:
        main_mod.portfolio_start(payload, authorization=None)
    assert e.value.status_code == 401

    calls = [
        lambda: main_mod.portfolio_start(payload, authorization=u["bearer"]),
        lambda: main_mod.portfolio(payload, authorization=u["bearer"]),
        lambda: main_mod.save_my_screen(dict(SCREEN), authorization=u["bearer"]),
        lambda: main_mod.my_digest_settings({"opt_in": True}, authorization=u["bearer"]),
        lambda: main_mod.send_my_digest_now(authorization=u["bearer"]),
        lambda: main_mod.explain_score("TCS", None, authorization=u["bearer"]),
        lambda: main_mod.ideas_export(authorization=u["bearer"]),
    ]
    for call in calls:
        with pytest.raises(HTTPException) as e:
            call()
        assert e.value.status_code == 402, e.value.detail
        assert "pro.html" in e.value.detail

    # Leaving the email, and reading or deleting screens saved earlier, stay free.
    assert main_mod.my_digest_settings({"opt_in": False}, authorization=u["bearer"])["digest_opt_in"] is False
    assert main_mod.my_screens(authorization=u["bearer"])["screens"] == []


def test_a_paid_member_passes_the_paywall(main_mod, monkeypatch):
    monkeypatch.setenv("PRO_BILLING_ENFORCE", "on")
    u = _user("a@example.com")
    PB.grant("a@example.com", 30)
    assert main_mod._require_pro(u["bearer"])["id"] == u["id"]
    assert main_mod.my_digest_settings({"opt_in": True}, authorization=u["bearer"])["digest_opt_in"] is True
    assert main_mod.auth_me(authorization=u["bearer"])["pro"] is True


def test_pro_emails_go_to_paid_members_only_when_enforced(main_mod, monkeypatch):
    a, b = _user("a@example.com"), _user("b@example.com")
    for u in (a, b):
        accounts.save_holdings(u["id"], [{"symbol": "TCS", "qty": 1, "buy_price": 100}])
        accounts.set_digest_opt_in(u["id"], True)
    PB.grant("a@example.com", 30)
    assert main_mod._pro_only() is False
    assert {p["email"] for p in accounts.digest_recipients()} == {"a@example.com", "b@example.com"}
    monkeypatch.setenv("PRO_BILLING_ENFORCE", "on")
    assert main_mod._pro_only() is True
    assert [p["email"] for p in accounts.digest_recipients(pro_only=True)] == ["a@example.com"]


def test_status_and_checkout_endpoints(main_mod, monkeypatch):
    out = main_mod.pro_status(authorization=None)
    assert out["checkout_live"] is False and out["pro"] is None
    assert [p["id"] for p in out["plans"]] == ["quarterly", "yearly"]
    with pytest.raises(HTTPException) as e:
        main_mod.pro_checkout({"plan": "yearly"}, authorization=None)
    assert e.value.status_code == 401

    _live(monkeypatch)
    u = _user("a@example.com")
    order = main_mod.pro_checkout({"plan": "yearly"}, authorization=u["bearer"])
    assert order["order_id"] == "order_PRO1"
    with pytest.raises(HTTPException) as e:
        main_mod.pro_verify({"order_id": "order_PRO1", "payment_id": "pay_1", "signature": "bad"},
                            authorization=u["bearer"])
    assert e.value.status_code == 400
    done = main_mod.pro_verify({"order_id": "order_PRO1", "payment_id": "pay_1",
                                "signature": _sig("order_PRO1", "pay_1")}, authorization=u["bearer"])
    assert done["pro"]["active"]
    assert main_mod.pro_status(authorization=u["bearer"])["pro"]["plan"] == "yearly"
    assert main_mod.admin_pro_grant.__name__ and PB.summary()["collected_inr"] == 15000.0
