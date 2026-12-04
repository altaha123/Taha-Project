"""
test_wealth_billing_fixes.py — the paid Wealth Desk's money paths.

  1. A plan is activated from the order the server stored at checkout: not
     from the plan the browser names, not for another desk, and only once.
  2. A webhook activates only a stored order, and only when at least its price
     was captured; whatever `notes` a payment carries is ignored.
  3. Client fee payment links are made with the platform's Razorpay key only
     for desks named in WEALTH_PAYLINK_EMAILS.
  4. CGST and SGST on an invoice are equal and the parts add up to the total.
  5. The rebalancer orders whole shares, never invents a one-share order, and
     never buys more than the cash the client has after the sells.

Razorpay is never called: requests.post is replaced in every test that
reaches it.
"""
import hashlib
import hmac
import json
import os
import tempfile

import pytest

import accounts
import wealth as W
import wealth_billing as WB
import wealth_mf as WMF


@pytest.fixture(autouse=True)
def fresh_db(monkeypatch):
    with tempfile.TemporaryDirectory() as d:
        accounts.reset_for_tests(os.path.join(d, "accounts.db"))
        WMF.reset_for_tests(os.path.join(d, "amfi.json"))
        monkeypatch.setenv("AMFI_NAV_OFFLINE", "1")
        for k in ("WEALTH_BILLING_ENFORCE", "RAZORPAY_KEY_ID", "RAZORPAY_KEY_SECRET",
                  "RAZORPAY_WEBHOOK_SECRET", "WEALTH_PAYLINK_EMAILS"):
            monkeypatch.delenv(k, raising=False)
        yield d
        accounts.reset_for_tests(os.path.join(d, "accounts.db"))


def _make_user(email):
    tok = accounts.start_login(email)["token"]
    done = accounts.complete_login(tok)
    return accounts.user_for_session(done["session"])


def _desk(email, name="Desk"):
    u = _make_user(email)
    W.save_desk(u["id"], {"display_name": name, "reg_kind": "none"})
    return u


class _Resp:
    def __init__(self, data):
        self._data = data

    def raise_for_status(self):
        pass

    def json(self):
        return self._data


def _razorpay(monkeypatch):
    """Keys set, and a stand-in for Razorpay that hands out order and link ids."""
    import requests
    monkeypatch.setenv("RAZORPAY_KEY_ID", "rzp_test_123")
    monkeypatch.setenv("RAZORPAY_KEY_SECRET", "topsecret_key")
    monkeypatch.setenv("RAZORPAY_WEBHOOK_SECRET", "whsec_999")
    calls = []

    def post(url, **kw):
        calls.append((url, kw))
        n = len(calls)
        if url.endswith("/orders"):
            return _Resp({"id": f"order_{n}", "amount": kw["json"]["amount"]})
        return _Resp({"id": f"plink_{n}", "short_url": f"https://rzp.io/i/{n}"})

    monkeypatch.setattr(requests, "post", post)
    return calls


def _sig(order_id, payment_id):
    return hmac.new(b"topsecret_key", f"{order_id}|{payment_id}".encode(), hashlib.sha256).hexdigest()


def _hook(event):
    body = json.dumps(event).encode("utf-8")
    return WB.handle_webhook(body, hmac.new(b"whsec_999", body, hashlib.sha256).hexdigest())


# ── 1. Checkout verification ────────────────────────────────────────────────

def test_the_plan_activated_is_the_plan_ordered_not_the_one_the_browser_names(monkeypatch):
    u = _desk("pay@example.com")
    _razorpay(monkeypatch)
    co = WB.create_checkout(u["id"], "advisor", "monthly")
    assert co["mode"] == "razorpay" and co["amount_paise"] == 249900

    st = WB.verify_payment(u["id"], co["order_id"], "pay_1", _sig(co["order_id"], "pay_1"),
                           "enterprise", "yearly")
    assert st["plan"] == "advisor" and st["billing_cycle"] == "monthly"
    assert st["client_limit"] == 30 and st["amount_inr"] == pytest.approx(2499.0)


def test_a_signed_payment_for_an_order_this_server_never_made_activates_nothing(monkeypatch):
    u = _desk("pay@example.com")
    _razorpay(monkeypatch)
    with pytest.raises(ValueError, match="does not match a checkout"):
        WB.verify_payment(u["id"], "order_abc", "pay_xyz", _sig("order_abc", "pay_xyz"), "enterprise", "yearly")
    assert WB.plan_status(u["id"])["plan"] == "solo"


def test_one_desks_paid_order_cannot_be_replayed_on_another_desk(monkeypatch):
    a = _desk("a@example.com")
    b = _desk("b@example.com")
    _razorpay(monkeypatch)
    co = WB.create_checkout(a["id"], "firm", "yearly")
    sig = _sig(co["order_id"], "pay_1")
    assert WB.verify_payment(a["id"], co["order_id"], "pay_1", sig, "firm", "yearly")["plan"] == "firm"

    with pytest.raises(ValueError, match="does not match a checkout"):
        WB.verify_payment(b["id"], co["order_id"], "pay_1", sig, "firm", "yearly")
    assert WB.plan_status(b["id"])["plan"] == "solo"


def test_an_order_activates_once_and_a_repeat_does_not_extend_the_period(monkeypatch):
    u = _desk("pay@example.com")
    _razorpay(monkeypatch)
    co = WB.create_checkout(u["id"], "advisor", "monthly")
    sig = _sig(co["order_id"], "pay_1")
    first = WB.verify_payment(u["id"], co["order_id"], "pay_1", sig)
    assert first["plan"] == "advisor" and not first.get("already_processed")

    # A month on, the same three values are sent again.
    conn = WB._conn()
    conn.execute("UPDATE wm_subscriptions SET current_period_end='2020-01-31' WHERE user_id=?", (u["id"],))
    conn.commit()
    again = WB.verify_payment(u["id"], co["order_id"], "pay_1", sig)
    assert again["already_processed"] is True
    assert again["current_period_end"] == "2020-01-31" and again["status"] == "expired"


def test_a_bad_signature_is_refused_before_the_order_is_looked_at(monkeypatch):
    u = _desk("pay@example.com")
    _razorpay(monkeypatch)
    co = WB.create_checkout(u["id"], "advisor", "monthly")
    for bad in ("bad_sig", "ß" * 64):
        with pytest.raises(ValueError, match="verification failed"):
            WB.verify_payment(u["id"], co["order_id"], "pay_1", bad)
    assert WB.plan_status(u["id"])["plan"] == "solo"


def test_preview_mode_stores_no_order_and_upgrades_nothing():
    u = _desk("pay@example.com")
    co = WB.create_checkout(u["id"], "firm", "yearly")
    assert co["mode"] == "preview" and co["amount_inr"] == 69999
    assert WB._conn().execute("SELECT COUNT(*) AS n FROM wm_billing_orders").fetchone()["n"] == 0
    with pytest.raises(ValueError, match="not configured"):
        WB.verify_payment(u["id"], "order_1", "pay_1", "sig")
    assert WB.plan_status(u["id"])["plan"] == "solo"


# ── 2. Webhook ──────────────────────────────────────────────────────────────

def _captured(order_id, amount, notes=None, pay_id="pay_wh1"):
    return {"event": "payment.captured", "payload": {"payment": {"entity": {
        "id": pay_id, "order_id": order_id, "amount": amount, "currency": "INR", "notes": notes or {}}}}}


def test_a_one_rupee_payment_with_enterprise_in_its_notes_activates_nothing(monkeypatch):
    u = _desk("pay@example.com")
    _razorpay(monkeypatch)
    notes = {"product": "altaha-wealth-desk", "user_id": str(u["id"]), "plan": "enterprise", "cycle": "yearly"}

    # No stored order at all: the notes alone used to be enough.
    assert _hook(_captured("order_none", 100, notes))["handled"] == "ignored"
    assert WB.plan_status(u["id"])["plan"] == "solo"

    # A real Advisor order, but only one rupee captured against it.
    co = WB.create_checkout(u["id"], "advisor", "monthly")
    assert _hook(_captured(co["order_id"], 100, notes))["handled"] == "amount_mismatch"
    assert WB.plan_status(u["id"])["plan"] == "solo"


def test_the_webhook_activates_the_stored_order_once(monkeypatch):
    u = _desk("pay@example.com")
    _razorpay(monkeypatch)
    co = WB.create_checkout(u["id"], "advisor", "monthly")
    notes = {"product": "altaha-wealth-desk", "user_id": "999999", "plan": "enterprise", "cycle": "yearly"}

    out = _hook(_captured(co["order_id"], 249900, notes))
    assert out["handled"] == "subscription_activated"
    st = WB.plan_status(u["id"])
    assert st["plan"] == "advisor" and st["billing_cycle"] == "monthly"

    # Razorpay delivers again, and the browser's own confirmation arrives late.
    conn = WB._conn()
    conn.execute("UPDATE wm_subscriptions SET current_period_end='2099-01-01' WHERE user_id=?", (u["id"],))
    conn.commit()
    assert _hook(_captured(co["order_id"], 249900, notes))["handled"] == "already_processed"
    late = WB.verify_payment(u["id"], co["order_id"], "pay_wh1", _sig(co["order_id"], "pay_wh1"))
    assert late["already_processed"] is True and late["current_period_end"] == "2099-01-01"


def test_order_paid_is_read_from_the_order_entity_when_no_payment_is_attached(monkeypatch):
    u = _desk("pay@example.com")
    _razorpay(monkeypatch)
    co = WB.create_checkout(u["id"], "firm", "monthly")
    ev = {"event": "order.paid", "payload": {"order": {"entity": {
        "id": co["order_id"], "amount": 699900, "amount_paid": 699900, "currency": "INR"}}}}
    assert _hook(ev)["handled"] == "subscription_activated"
    assert WB.plan_status(u["id"])["plan"] == "firm"


@pytest.mark.parametrize("body", [b"[]", b"5", b'"x"', b"null",
                                  b'{"event":"payment.captured","payload":5}',
                                  b'{"event":"payment.captured","payload":{"payment":"x"}}',
                                  b'{"event":"payment_link.paid","payload":{"payment_link":{"entity":[1]}}}'])
def test_a_signed_webhook_that_is_not_the_expected_shape_is_answered_not_crashed(monkeypatch, body):
    _razorpay(monkeypatch)
    sig = hmac.new(b"whsec_999", body, hashlib.sha256).hexdigest()
    try:
        out = WB.handle_webhook(body, sig)
    except ValueError as e:
        assert "Malformed" in str(e)
    else:
        assert out["handled"] == "ignored"


# ── 3. Client fee payment links ─────────────────────────────────────────────

def _invoiced_desk(email):
    u = _make_user(email)
    W.save_desk(u["id"], {"display_name": "Nadia", "firm": "Rahman Wealth", "reg_kind": "none",
                          "terms": {"share_pct": 20}})
    W.save_branding(u["id"], {"upi_id": "rahman@icici"})
    c = W.create_client(u["id"], {"name": "Mumbai Client", "since": "2025-01-01", "terms": {"share_pct": 20}})
    W.add_events(u["id"], c["id"], [{"kind": "buy", "symbol": "TCS", "qty": 100, "price": 1000, "on_date": "2025-01-05"}])
    s = W.settle(u["id"], c["id"], {"TCS": {"symbol": "TCS", "ltp": 1500}})
    return u, s


@pytest.mark.parametrize("allow", [None, "", "someone.else@example.com"])
def test_a_desk_not_on_the_allowlist_gets_the_upi_fallback_and_razorpay_is_not_called(monkeypatch, allow):
    u, s = _invoiced_desk("advisor@example.com")
    calls = _razorpay(monkeypatch)
    if allow is not None:
        monkeypatch.setenv("WEALTH_PAYLINK_EMAILS", allow)
    out = WB.create_paylink(u["id"], s["id"])
    assert calls == [], "the platform's Razorpay key must not be used for this desk's client"
    assert out["url"] == "" and out["mode"] == "upi_only"
    assert out["upi_link"].startswith("upi://pay?pa=rahman") and out["invoice_no"] and out["message"]
    assert WB.get_or_create_invoice(u["id"], s["id"])["razorpay_link_url"] == ""


def test_a_desk_on_the_allowlist_still_gets_its_razorpay_link(monkeypatch):
    u, s = _invoiced_desk("advisor@example.com")
    calls = _razorpay(monkeypatch)
    monkeypatch.setenv("WEALTH_PAYLINK_EMAILS", "other@example.com, Advisor@Example.com ")
    out = WB.create_paylink(u["id"], s["id"])
    assert len(calls) == 1 and calls[0][0].endswith("/payment_links")
    assert out["mode"] == "razorpay" and out["url"].startswith("https://rzp.io/")
    assert WB.get_or_create_invoice(u["id"], s["id"])["razorpay_link_url"] == out["url"]


def test_without_razorpay_keys_the_answer_is_the_same_shape_as_before(monkeypatch):
    u, s = _invoiced_desk("advisor@example.com")
    monkeypatch.setenv("WEALTH_PAYLINK_EMAILS", "advisor@example.com")
    out = WB.create_paylink(u["id"], s["id"])
    assert set(out) == {"url", "upi_link", "invoice_no", "mode", "message"} and out["mode"] == "upi_only"


# ── 4. CGST and SGST are equal, and the invoice adds up ─────────────────────

@pytest.mark.parametrize("total, gst", [(11800.07, 1800.01), (11800.0, 1800.0), (1180.05, 180.01),
                                        (59000.33, 9000.05), (118.01, 18.01), (100.03, 0.03)])
def test_cgst_equals_sgst_and_the_parts_add_up_to_the_total(total, gst):
    sp = WB._compute_tax_split(total, gst, "27", "27")
    assert sp["cgst"] == sp["sgst"] and sp["igst"] == 0.0
    assert sp["total"] == total, "what the client is asked to pay does not move"
    assert round(sp["subtotal"] + sp["cgst"] + sp["sgst"], 2) == total
    assert 0 <= round(gst - (sp["cgst"] + sp["sgst"]), 2) <= 0.01


def test_an_even_gst_amount_and_an_inter_state_invoice_are_split_as_before():
    assert WB._compute_tax_split(11800.0, 1800.0, "27", "27") == {
        "subtotal": 10000.0, "cgst": 900.0, "sgst": 900.0, "igst": 0.0, "total": 11800.0}
    assert WB._compute_tax_split(11800.07, 1800.01, "27", "07") == {
        "subtotal": 10000.06, "cgst": 0.0, "sgst": 0.0, "igst": 1800.01, "total": 11800.07}
    assert WB._compute_tax_split(5000.0, 0.0, "27", "27")["subtotal"] == 5000.0


# ── 5. The rebalancer ───────────────────────────────────────────────────────

def _book_for(u, quotes):
    return W.compute_book(W.load(u["id"]), quotes)


def test_a_gap_smaller_than_one_share_is_not_turned_into_buy_one():
    u = _desk("reb@example.com")
    c = W.create_client(u["id"], {"name": "Kabir", "since": "2025-01-01"})
    W.add_events(u["id"], c["id"], [
        {"kind": "deposit", "amount": 1000000, "on_date": "2025-01-01"},
        {"kind": "buy", "symbol": "MRF", "qty": 2, "price": 135000, "on_date": "2025-01-05"},     # 27%
    ])
    quotes = {"MRF": {"symbol": "MRF", "ltp": 135000, "prev_close": 135000, "name": "MRF"}}
    # 27.3% wanted: Rs 3,000 more of a Rs 1,35,000 share.
    model = {"name": "M", "targets": [{"symbol": "MRF", "weight": 27.3}], "cash_weight": 72.7}
    rc = WB.rebalance_book(_book_for(u, quotes), model, quotes=quotes)["clients"][0]
    mrf = rc["trades"][0]
    assert mrf["delta_val"] == pytest.approx(3000.0)
    assert mrf["action"] == "HOLD" and mrf["qty"] == 0 and mrf["est_val"] == 0
    assert rc["buy_total"] == 0 and rc["action_count"] == 0


def test_share_counts_are_rounded_down_for_buys_and_sells():
    u = _desk("reb@example.com")
    c = W.create_client(u["id"], {"name": "Kabir", "since": "2025-01-01"})
    W.add_events(u["id"], c["id"], [
        {"kind": "deposit", "amount": 100000, "on_date": "2025-01-01"},
        {"kind": "buy", "symbol": "AAA", "qty": 40, "price": 1000, "on_date": "2025-01-05"},      # 40%
    ])
    quotes = {"AAA": {"symbol": "AAA", "ltp": 1000, "prev_close": 1000, "name": "AAA"},
              "BBB": {"symbol": "BBB", "ltp": 300, "prev_close": 300, "name": "BBB"}}
    # AAA 40% -> 32.3% is 7.7 shares to sell; BBB 0 -> 10.25% is 34.17 to buy.
    model = {"name": "M", "targets": [{"symbol": "AAA", "weight": 32.3}, {"symbol": "BBB", "weight": 10.25}]}
    by = {t["symbol"]: t for t in WB.rebalance_book(_book_for(u, quotes), model, quotes=quotes)["clients"][0]["trades"]}
    assert (by["AAA"]["action"], by["AAA"]["qty"], by["AAA"]["est_val"]) == ("SELL", 7.0, 7000.0)
    assert (by["BBB"]["action"], by["BBB"]["qty"], by["BBB"]["est_val"]) == ("BUY", 34.0, 10200.0)


def test_buys_never_add_up_to_more_than_the_cash_and_the_sells():
    u = _desk("reb@example.com")
    c = W.create_client(u["id"], {"name": "Kabir", "since": "2025-01-01"})
    W.add_events(u["id"], c["id"], [
        {"kind": "deposit", "amount": 100000, "on_date": "2025-01-01"},
        # Off the model, but under the minimum trade: it is left, so it frees no cash.
        {"kind": "buy", "symbol": "XXX", "qty": 2, "price": 1000, "on_date": "2025-01-05"},
    ])
    quotes = {"XXX": {"symbol": "XXX", "ltp": 1000, "prev_close": 1000, "name": "XXX"},
              "BBB": {"symbol": "BBB", "ltp": 700, "prev_close": 700, "name": "BBB"},
              "MF:122639": {"symbol": "MF:122639", "ltp": 80.0, "prev_close": 80.0,
                            "name": "Parag Parikh Flexi Cap Fund - Direct Plan - Growth", "sector": "Flexi Cap MF"}}
    model = {"name": "M", "targets": [{"symbol": "BBB", "weight": 60.0}, {"symbol": "MF:122639", "weight": 40.0}]}
    rc = WB.rebalance_book(_book_for(u, quotes), model, quotes=quotes)["clients"][0]
    by = {t["symbol"]: t for t in rc["trades"]}
    assert rc["cash"] == 98000.0 and by["XXX"]["action"] == "HOLD"
    # The larger gap is filled first, in whole shares; the fund takes what is left.
    assert (by["BBB"]["qty"], by["BBB"]["est_val"]) == (85.0, 59500.0)
    assert by["MF:122639"]["action"] == "BUY" and by["MF:122639"]["qty"] == pytest.approx(481.25)
    assert rc["buy_total"] <= rc["cash"] + rc["sell_total"]
    assert rc["buy_total"] == pytest.approx(98000.0) and rc["net_cash_delta"] == pytest.approx(-98000.0)


def test_a_buy_cut_below_the_minimum_trade_is_dropped():
    u = _desk("reb@example.com")
    c = W.create_client(u["id"], {"name": "Kabir", "since": "2025-01-01"})
    W.add_events(u["id"], c["id"], [
        {"kind": "deposit", "amount": 100000, "on_date": "2025-01-01"},
        {"kind": "buy", "symbol": "XXX", "qty": 2, "price": 1200, "on_date": "2025-01-05"},
    ])
    quotes = {"XXX": {"symbol": "XXX", "ltp": 1200, "prev_close": 1200, "name": "XXX"},
              "BBB": {"symbol": "BBB", "ltp": 970, "prev_close": 970, "name": "BBB"},
              "CCC": {"symbol": "CCC", "ltp": 500, "prev_close": 500, "name": "CCC"}}
    model = {"name": "M", "targets": [{"symbol": "BBB", "weight": 97.0}, {"symbol": "CCC", "weight": 3.0}]}
    rc = WB.rebalance_book(_book_for(u, quotes), model, quotes=quotes)["clients"][0]
    by = {t["symbol"]: t for t in rc["trades"]}
    # BBB takes 100 shares (Rs 97,000) of the Rs 97,600 cash; Rs 600 is no trade.
    assert by["BBB"]["qty"] == 100.0 and by["CCC"]["action"] == "HOLD" and by["CCC"]["qty"] == 0
    assert rc["buy_total"] == 97000.0 and rc["action_count"] == 1
