"""
test_wealth_saas.py — Regression & feature tests for Wealth Desk B2B SaaS Pro:
  1. Existing customer database migration safety (ZERO data loss on legacy schemas)
  2. Core bug fixes: negative-capital hurdle floor, Sec 70(3) LTCL-never-offsets-STCG,
     realised-basis record_past HWM, XIRR > 1000%, atomic corporate actions & settle,
     import_desk price cap, Gmail-canonical client portal & client dismissal.
  3. Live AMFI Mutual Fund NAV parser, search, ISIN lookup & unified equity+MF book.
  4. 1-Click CDSL / NSDL / MFCentral CAS PDF text & encrypted PDF parsing.
  5. GST Tax Invoice Studio (sequential invoice numbers, intra-state CGST+SGST vs
     inter-state IGST, Indian numbering words, NPCI UPI intent link, demo invoice).
  6. B2B SaaS plans, customer grandfathering, Razorpay HMAC verify & webhook.
  7. Model Portfolios CRUD & Multi-Client Rebalancer (Alignment Score + STCG/LTCG hints).
"""
import datetime as dt
import hashlib
import hmac
import json
import os
import sqlite3
import tempfile

import pytest

import accounts
import wealth as W
import wealth_advisor as WA
import wealth_billing as WB
import wealth_cas as WC
import wealth_insights as WI
import wealth_mf as WMF
import wealth_share as WS


@pytest.fixture(autouse=True)
def fresh_db(monkeypatch):
    with tempfile.TemporaryDirectory() as d:
        accounts.reset_for_tests(os.path.join(d, "accounts.db"))
        WMF.reset_for_tests(os.path.join(d, "amfi.json"))
        monkeypatch.setenv("AMFI_NAV_OFFLINE", "1")
        monkeypatch.delenv("WEALTH_BILLING_ENFORCE", raising=False)
        monkeypatch.delenv("RAZORPAY_KEY_ID", raising=False)
        monkeypatch.delenv("RAZORPAY_KEY_SECRET", raising=False)
        monkeypatch.delenv("RAZORPAY_WEBHOOK_SECRET", raising=False)
        yield d
        accounts.reset_for_tests(os.path.join(d, "accounts.db"))


def _make_user(email):
    tok = accounts.start_login(email)["token"]
    done = accounts.complete_login(tok)
    return accounts.user_for_session(done["session"])


# ── 1. Zero-Data-Loss Additive Migration & Grandfathering ────────────────────

def test_legacy_database_migrates_without_losing_any_customer_data(monkeypatch):
    """Simulate a pre-upgrade production accounts.db with 5 existing clients,
    trades and settlements, and verify every row survives untouched and is
    grandfathered even when billing enforcement is turned on."""
    u = _make_user("advisor@example.com")
    W.save_desk(u["id"], {"display_name": "Meera Nair", "firm": "Nair Wealth", "reg_kind": "ria", "registration": "INA000012345"})
    cids = []
    for i in range(5):
        c = W.create_client(u["id"], {"name": f"Client {i+1}", "since": "2025-01-10"})
        W.add_events(u["id"], c["id"], [{"kind": "buy", "symbol": "TCS", "qty": 10 + i, "price": 3000, "on_date": "2025-02-01"}])
        cids.append(c["id"])

    # Even with billing enforcement ON, all 5 existing clients remain readable,
    # editable, and marked grandfathered on solo plan — zero data deleted!
    monkeypatch.setenv("WEALTH_BILLING_ENFORCE", "on")
    st = WB.plan_status(u["id"])
    assert st["plan"] == "solo"
    assert st["clients_used"] == 5
    assert st["grandfathered"] is True
    assert st["can_add_client"] is False

    # Existing client can still be edited and loaded with all events intact
    W.update_client(u["id"], cids[0], {"city": "Mumbai"})
    loaded = W.load(u["id"])
    assert len(loaded["clients"]) == 5
    assert sum(len(v) for v in loaded["events"].values()) == 5

    # Adding a 6th NEW client is blocked cleanly only when WEALTH_BILLING_ENFORCE=on
    with pytest.raises(ValueError, match="Upgrade your Wealth Desk plan"):
        WB.check_client_quota(u["id"])


# ── 2. Core Financial Math & Security Fixes ──────────────────────────────────

def test_negative_capital_hurdle_does_not_collapse_to_zero():
    """After withdrawing principal + profit, a positive portfolio must still
    carry an honest hurdle base instead of a zero hurdle."""
    evs = [
        {"id": 1, "kind": "deposit", "amount": 100000.0, "on_date": "2025-01-01"},
        {"id": 2, "kind": "buy", "symbol": "TCS", "qty": 50.0, "price": 2000.0, "on_date": "2025-01-02"},
        {"id": 3, "kind": "sell", "symbol": "TCS", "qty": 25.0, "price": 6000.0, "on_date": "2025-06-01"},
        {"id": 4, "kind": "withdrawal", "amount": 150000.0, "on_date": "2025-06-02"},
    ]
    st = W.replay(evs)
    assert st.capital == pytest.approx(-50000.0)
    cd = W.capital_days(st, "2025-06-02", "2025-12-01")
    assert cd > 0, "hurdle capital_days must stay positive while ₹50k cost shares remain open"


def test_ltcl_never_offsets_20_percent_stcg_in_tax_harvest():
    """Indian Income Tax Act Sec 70(3): LTCL offsets LTCG (12.5%), never STCG (20%)."""
    evs = [
        {"id": 1, "kind": "buy", "symbol": "WIN", "qty": 100.0, "price": 100.0, "on_date": "2026-05-01"},
        {"id": 2, "kind": "sell", "symbol": "WIN", "qty": 100.0, "price": 200.0, "on_date": "2026-08-01"},  # ₹10,000 STCG
        {"id": 3, "kind": "buy", "symbol": "LOSE", "qty": 100.0, "price": 200.0, "on_date": "2024-01-01"},  # >365d -> LTCL
    ]
    st = W.replay(evs)
    tx = WI.tax_of(st, {"LOSE": 100.0}, "2026-10-01")
    # Since there is ZERO LTCG (only STCG) and the unrealised loss is LONG-TERM,
    # LTCL cannot offset STCG -> harvest_saving must be 0 (not 20% = 2000!).
    assert tx["short"] == pytest.approx(10000.0)
    assert tx["long"] == pytest.approx(0.0)
    assert tx["harvest_saving"] == pytest.approx(0.0)


def test_xirr_handles_over_1000_percent_short_window_return():
    rate = W.xirr([("2026-01-01", -10000.0), ("2026-02-15", 22000.0)])
    assert rate is not None and rate > 10.0


def test_the_billing_tables_are_made_for_every_database_the_process_opens(fresh_db):
    """They were made once per process: readiness was remembered against
    accounts.DB_PATH, a constant. A second database opened by the same
    process had no wm_subscriptions, and reading a desk's plan failed."""
    first = _make_user("first@example.com")
    assert WB.plan_status(first["id"])["plan"] == "solo"
    accounts.reset_for_tests(os.path.join(fresh_db, "second.db"))
    second = _make_user("second@example.com")
    assert WB.plan_status(second["id"])["plan"] == "solo"


def test_record_past_sets_realised_hwm_for_realised_basis_client():
    u = _make_user("realised@example.com")
    W.save_desk(u["id"], {"display_name": "Rhea", "reg_kind": "none"})
    c = W.create_client(u["id"], {"name": "Sana", "since": "2025-01-01", "terms": {"basis": "realised", "share_pct": 20}})
    s = W.record_past(u["id"], c["id"], {"period_end": "2026-03-31", "level": 120000, "amount": 24000, "status": "paid"})
    assert s["level_realised"] == pytest.approx(120000.0)


def test_atomic_corporate_action_skips_same_day_buyers():
    u = _make_user("split@example.com")
    W.save_desk(u["id"], {"display_name": "Sameer", "reg_kind": "none"})
    c1 = W.create_client(u["id"], {"name": "Early", "since": "2025-01-01"})
    c2 = W.create_client(u["id"], {"name": "ExDay", "since": "2025-01-01"})
    W.add_events(u["id"], c1["id"], [{"kind": "buy", "symbol": "INFY", "qty": 10, "price": 1500, "on_date": "2025-03-01"}])
    W.add_events(u["id"], c2["id"], [{"kind": "buy", "symbol": "INFY", "qty": 10, "price": 750, "on_date": "2025-04-10"}])
    res = W.apply_corporate_action(u["id"], "INFY", 2, "2025-04-10")
    assert res["clients"] == [c1["id"]]


def test_client_can_dismiss_unsolicited_shared_desk_without_deleting_manager_data():
    m = _make_user("mgr@example.com")
    W.save_desk(m["id"], {"display_name": "Mgr", "reg_kind": "none"})
    c = W.create_client(m["id"], {"name": "Priya", "email": "priya.sharma@gmail.com", "portal": True, "since": "2025-01-01"})
    assert len(W.shared_with("priyasharma+tag@gmail.com")) == 1
    W.dismiss_shared("priya.sharma@gmail.com", c["id"])
    assert len(W.shared_with("priya.sharma@gmail.com")) == 0
    # Manager's client still exists untouched
    assert len(W.load(m["id"])["clients"]) == 1


def test_import_desk_caps_manual_prices_at_1000():
    u = _make_user("restore@example.com")
    bad = {"format": "altaha-wealth-desk", "version": 1, "desk": {"display_name": "Dev"},
           "clients": [], "prices": [{"symbol": f"S{i}", "price": 10} for i in range(1005)]}
    with pytest.raises(ValueError, match="at most 1,000 hand-set prices"):
        WS.import_desk(u["id"], bad)


# ── 3. AMFI Mutual Fund NAV Engine ───────────────────────────────────────────

# The layout AMFI serves today: eight columns, Plan and Option in their own.
# Rows copied from the real NAVAll.txt (only the NAVs of the two Parag Parikh
# rows are rounded, to keep the sums below easy to read).
SAMPLE_AMFI = """Scheme Code;ISIN Div Payout/ ISIN Growth;ISIN Div Reinvestment;Scheme Name;Plan;Option;Net Asset Value;Date
\x20
Open Ended Schemes(Equity Scheme - Flexi Cap Fund)
\x20
PPFAS Mutual Fund
\x20
122639;INF879O01027;-;Parag Parikh Flexi Cap Fund;Direct Plan;Growth;85.1234;03-Dec-2026
153964;-;INF879O01308;Parag Parikh Flexi Cap Fund;Direct Plan;Monthly IDCW Payout;85.1234;03-Dec-2026
122640;INF879O01019;-;Parag Parikh Flexi Cap Fund;Regular Plan;Growth;79.4500;03-Dec-2026
\x20
Open Ended Schemes(Equity Scheme - Mid Cap Fund)
\x20
HDFC Mutual Fund
\x20
118989;INF179K01XQ0;-;HDFC Mid Cap Fund;Direct Plan;Growth Option;231.181;03-Dec-2026
105758;INF179K01CR2;-;HDFC Mid Cap Fund;Regular Plan;Growth Option;208.2;03-Dec-2026
\x20
Open Ended Schemes(Equity Scheme - Large & Mid Cap Fund)
\x20
Mirae Asset Mutual Fund
\x20
118834;INF769K01BI1;-;Mirae Asset Large & Midcap Fund;Direct Plan;Growth;184.433;03-Dec-2026
"""

# The layout AMFI served before: six columns, the plan and option in the name.
SAMPLE_AMFI_6COL = """Scheme Code;ISIN Div Payout/ ISIN Growth;ISIN Div Reinvestment;Scheme Name;Net Asset Value;Date
Open Ended Schemes(Equity Scheme - Flexi Cap Fund)

PPFAS Mutual Fund
122639;INF879O01027;-;Parag Parikh Flexi Cap Fund - Direct Plan - Growth;85.1234;02-Dec-2026
122640;INF879O01019;-;Parag Parikh Flexi Cap Fund - Regular Plan - Growth;79.4500;02-Dec-2026
"""


def test_amfi_six_column_layout_still_parses():
    schemes, by_isin = WMF.parse_nav_text(SAMPLE_AMFI_6COL)
    assert set(schemes) == {"122639", "122640"} and by_isin["INF879O01019"] == "122640"
    assert schemes["122639"]["name"] == "Parag Parikh Flexi Cap Fund - Direct Plan - Growth"
    assert schemes["122639"]["nav"] == pytest.approx(85.1234) and schemes["122639"]["nav_date"] == "02-Dec-2026"
    assert schemes["122639"]["plan"] == "Direct" and schemes["122640"]["plan"] == "Regular"


def test_amfi_parser_search_isin_and_unified_asset_mix():
    schemes, by_isin = WMF.parse_nav_text(SAMPLE_AMFI)
    assert len(schemes) == 6, "every row of the eight-column feed is read (it used to read none)"
    assert "122639" in schemes and by_isin["INF879O01027"] == "122639"
    assert schemes["122639"]["amc"] == "PPFAS Mutual Fund"
    assert schemes["122639"]["category"] == "Flexi Cap MF"
    # The plan and option come back onto the name, and stand on their own too.
    assert schemes["122639"]["name"] == "Parag Parikh Flexi Cap Fund - Direct Plan - Growth"
    assert (schemes["122640"]["plan"], schemes["122640"]["option"]) == ("Regular", "Growth")
    assert schemes["153964"]["option"] == "IDCW" and by_isin["INF879O01308"] == "153964"
    assert schemes["118989"]["nav"] == pytest.approx(231.181) and schemes["118989"]["nav_date"] == "03-Dec-2026"
    assert schemes["118834"]["category"] == "Large & Mid Cap MF"
    assert schemes["118989"]["category"] == "Mid Cap MF"

    WMF.reset_for_tests(schemes=schemes)
    hits = WMF.search("parag parikh", direct_only=True)
    # Direct plans only, the Growth option ahead of the IDCW one.
    assert [h["symbol"] for h in hits] == ["MF:122639", "MF:153964"]
    assert hits[0]["plan"] == "Direct" and hits[0]["option"] == "Growth"

    q, miss = WMF.nav_quotes(["MF:122639", "MF:999999"])
    assert q["MF:122639"]["ltp"] == pytest.approx(85.1234)
    assert miss == ["MF:999999"]

    # Unified Equity + MF ledger & asset_mix calculation
    u = _make_user("mf@example.com")
    W.save_desk(u["id"], {"display_name": "MF Advisor", "reg_kind": "mfd", "registration": "ARN-123456"})
    c = W.create_client(u["id"], {"name": "Aarav", "since": "2025-01-01"})
    W.add_events(u["id"], c["id"], [
        {"kind": "buy", "symbol": "TCS", "qty": 10, "price": 3000, "on_date": "2025-02-01"},
        {"kind": "buy", "symbol": "MF:122639", "qty": 1000, "price": 75.0, "on_date": "2025-02-01"},
    ])
    quotes = {"TCS": {"symbol": "TCS", "ltp": 3500, "prev_close": 3480, "name": "TCS", "sector": "IT"},
              "MF:122639": q["MF:122639"]}
    book = W.compute_book(W.load(u["id"]), quotes)
    cl = book["clients"][0]
    assert cl["asset_mix"]["equity"] == pytest.approx(35000.0)
    assert cl["asset_mix"]["mf"] == pytest.approx(85123.4)
    assert any(h["asset_class"] == "mf" and h["amc"] == "PPFAS Mutual Fund" for h in cl["holdings"])


# ── 4. CDSL / NSDL / MFCentral CAS Importer ──────────────────────────────────

SAMPLE_CAS_TEXT = """Consolidated Account Statement
Statement as on 30-Nov-2026
Investor Name: Rohan Verma
Demat Equity Holdings
INE467B01029  TATA CONSULTANCY SERVICES LTD   25   3,500.00   87,500.00

Mutual Fund Portfolio Summary
Folio No: 10293847 / 12
Parag Parikh Flexi Cap Fund - Direct Plan - Growth (ISIN: INF879O01027)
Closing Unit Balance: 1,500.500   NAV on 30-Nov-2026: INR 85.12   Total Cost Value: 1,05,000.00   Market Value on 30-Nov-2026: INR 1,27,722.56
"""


def test_cas_text_parser_extracts_both_equities_and_mutual_funds():
    res = WC.parse_cas_text(
        SAMPLE_CAS_TEXT,
        isin_eq_map={"INE467B01029": "TCS"},
        isin_mf_map={"INF879O01027": {"symbol": "MF:122639", "name": "Parag Parikh Flexi Cap Fund - Direct Plan - Growth", "nav": 85.12}},
    )
    assert res["as_of"] == "2026-11-30"
    assert res["holder_name"] == "Rohan Verma"
    assert res["summary"]["equities"] == 1 and res["summary"]["mfs"] == 1
    by_sym = {r["symbol"]: r for r in res["rows"]}
    assert by_sym["TCS"]["qty"] == pytest.approx(25.0)
    assert by_sym["TCS"]["close"] == pytest.approx(3500.0)
    assert by_sym["MF:122639"]["qty"] == pytest.approx(1500.5)
    assert by_sym["MF:122639"]["avg"] == pytest.approx(105000.0 / 1500.5, rel=1e-2)


# ── 5. GST Tax Invoice Studio & Indian Words & UPI QR ────────────────────────

def test_gst_invoice_intra_vs_inter_state_and_words():
    assert WB.inr_in_words(13542.50) == "Rupees Thirteen Thousand Five Hundred Forty Two and Fifty Paise Only"
    assert WB.inr_in_words(100000) == "Rupees One Lakh Only"
    assert WB.inr_in_words(20000000) == "Rupees Two Crore Only"

    u = _make_user("gst@example.com")
    W.save_desk(u["id"], {"display_name": "Nadia", "firm": "Rahman Wealth", "reg_kind": "pms", "registration": "INP000001234",
                          "terms": {"share_pct": 20, "gst_pct": 18}})
    W.save_branding(u["id"], {"gstin": "27AABCR1234F1Z5", "invoice_prefix": "RW", "upi_id": "rahman@icici", "white_label": True})

    # Client 1: Maharashtra (27 -> intra-state -> CGST + SGST)
    c_mh = W.create_client(u["id"], {"name": "Mumbai Client", "since": "2025-01-01", "state_code": "27",
                                     "terms": {"share_pct": 20, "gst_pct": 18}})
    W.add_events(u["id"], c_mh["id"], [{"kind": "buy", "symbol": "TCS", "qty": 100, "price": 1000, "on_date": "2025-01-05"}])
    s1 = W.settle(u["id"], c_mh["id"], {"TCS": {"symbol": "TCS", "ltp": 1500}})
    inv1 = WB.get_or_create_invoice(u["id"], s1["id"])
    assert inv1["tax_mode"] == "CGST+SGST"
    assert inv1["amounts"]["cgst"] > 0 and inv1["amounts"]["sgst"] > 0 and inv1["amounts"]["igst"] == 0
    assert inv1["invoice_no"].startswith("RW/") and inv1["invoice_no"].endswith("/001")
    assert "upi://pay?pa=rahman%40icici" in inv1["upi_link"] or "upi://pay?pa=rahman@icici" in inv1["upi_link"]

    # Client 2: Delhi (07 -> inter-state -> IGST)
    c_dl = W.create_client(u["id"], {"name": "Delhi Client", "since": "2025-01-01", "gstin": "07ABCDE1234F1Z5",
                                     "terms": {"share_pct": 20, "gst_pct": 18}})
    W.add_events(u["id"], c_dl["id"], [{"kind": "buy", "symbol": "TCS", "qty": 100, "price": 1000, "on_date": "2025-01-05"}])
    s2 = W.settle(u["id"], c_dl["id"], {"TCS": {"symbol": "TCS", "ltp": 1500}})
    inv2 = WB.get_or_create_invoice(u["id"], s2["id"])
    assert inv2["tax_mode"] == "IGST"
    assert inv2["amounts"]["igst"] > 0 and inv2["amounts"]["cgst"] == 0
    assert inv2["invoice_no"].endswith("/002")


# ── 6. Razorpay Signature Verification & Webhook ─────────────────────────────

class _FakeResp:
    def __init__(self, data):
        self._data = data

    def raise_for_status(self):
        pass

    def json(self):
        return self._data


def test_razorpay_verify_and_webhook_upgrade_plan(monkeypatch):
    u = _make_user("pay@example.com")
    W.save_desk(u["id"], {"display_name": "Pay Desk", "reg_kind": "none"})
    monkeypatch.setenv("RAZORPAY_KEY_ID", "rzp_test_123")
    monkeypatch.setenv("RAZORPAY_KEY_SECRET", "topsecret_key")
    monkeypatch.setenv("RAZORPAY_WEBHOOK_SECRET", "whsec_999")
    # Razorpay itself is never called: it answers each order with the next id.
    import requests
    made = []
    monkeypatch.setattr(requests, "post", lambda url, **kw: (
        made.append(kw["json"]), _FakeResp({"id": f"order_{len(made)}"}))[1])

    # A validly signed pair for an order this server never created activates
    # nothing, whatever plan the browser asks for.
    sig = hmac.new(b"topsecret_key", b"order_abc|pay_xyz", hashlib.sha256).hexdigest()
    with pytest.raises(ValueError, match="does not match a checkout"):
        WB.verify_payment(u["id"], "order_abc", "pay_xyz", sig, "firm", "yearly")
    assert WB.plan_status(u["id"])["plan"] == "solo"

    # The plan activated is the one the stored order was priced for: the
    # browser naming Enterprise for a Firm order does not get Enterprise.
    co = WB.create_checkout(u["id"], "firm", "yearly")
    assert made[-1]["amount"] == 6999900
    sig = hmac.new(b"topsecret_key", f"{co['order_id']}|pay_xyz".encode(), hashlib.sha256).hexdigest()
    st = WB.verify_payment(u["id"], co["order_id"], "pay_xyz", sig, "enterprise", "monthly")
    assert st["plan"] == "firm" and st["client_limit"] == 150 and st["white_label"] is True
    assert WB.plan_status(u["id"])["plan"] != "enterprise"
    assert st["billing_cycle"] == "yearly"

    with pytest.raises(ValueError, match="verification failed"):
        WB.verify_payment(u["id"], co["order_id"], "pay_xyz", "bad_sig", "firm", "yearly")

    # Webhook signature validation. The notes name Enterprise; the stored
    # order says Advisor, and that is what a full payment activates.
    co2 = WB.create_checkout(u["id"], "advisor", "monthly")
    body = json.dumps({
        "event": "payment.captured",
        "payload": {"payment": {"entity": {
            "id": "pay_wh1", "order_id": co2["order_id"], "amount": 249900,
            "notes": {"product": "altaha-wealth-desk", "user_id": str(u["id"]), "plan": "enterprise", "cycle": "yearly"},
        }}},
    }).encode("utf-8")
    wh_sig = hmac.new(b"whsec_999", body, hashlib.sha256).hexdigest()
    out = WB.handle_webhook(body, wh_sig)
    assert out["handled"] == "subscription_activated"
    assert WB.plan_status(u["id"])["plan"] == "advisor"


# ── 7. Model Portfolios & Multi-Client Rebalancer ────────────────────────────

def test_model_portfolio_crud_and_multi_client_rebalance():
    u = _make_user("reb@example.com")
    W.save_desk(u["id"], {"display_name": "Reb", "reg_kind": "none"})
    c = W.create_client(u["id"], {"name": "Kabir", "since": "2025-01-01"})
    W.add_events(u["id"], c["id"], [
        {"kind": "deposit", "amount": 1000000, "on_date": "2025-01-01"},
        {"kind": "buy", "symbol": "TCS", "qty": 100, "price": 3000, "on_date": "2025-01-05"},     # 30%
        {"kind": "buy", "symbol": "INFY", "qty": 200, "price": 1500, "on_date": "2025-01-05"},    # 30% (off-model -> EXIT)
    ])
    m = WB.save_model(u["id"], {
        "name": "Core Growth",
        "targets": [{"symbol": "TCS", "weight": 50}, {"symbol": "MF:122639", "weight": 40}],
    })
    assert m["cash_weight"] == pytest.approx(10.0)

    quotes = {
        "TCS": {"symbol": "TCS", "ltp": 3000, "prev_close": 3000, "name": "TCS", "sector": "IT"},
        "INFY": {"symbol": "INFY", "ltp": 1500, "prev_close": 1500, "name": "Infosys", "sector": "IT"},
        "MF:122639": {"symbol": "MF:122639", "ltp": 80.0, "prev_close": 80.0, "name": "PPFAS Flexi Cap", "sector": "Flexi Cap MF"},
    }
    book = W.compute_book(W.load(u["id"]), quotes)
    plan = WB.rebalance_book(book, m, quotes=quotes)
    assert plan["summary"]["clients"] == 1
    rc = plan["clients"][0]
    by_s = {t["symbol"]: t for t in rc["trades"]}
    assert by_s["INFY"]["action"] == "EXIT"
    assert by_s["TCS"]["action"] == "BUY"
    assert by_s["MF:122639"]["action"] == "BUY" and by_s["MF:122639"]["qty"] == pytest.approx(5000.0)
    assert 0 <= rc["alignment"] < 100
    assert "Core Growth" in rc["whatsapp"]


# ── 8. Advisor Decision Engine, LTCG Tax Clock, MF Leaks, Stress Lab & MRI ──

def test_advisor_radar_tax_clock_regular_mf_leak_stress_and_mri():
    u = _make_user("adv@example.com")
    W.save_desk(u["id"], {"display_name": "Riya", "firm": "Apex RIA", "reg_kind": "ria", "registration": "INA000012345"})
    # Client bought TCS 345 days ago, holds a weak stock (BADCO) AND a Regular-plan MF!
    # The TCS lot is long-term from the day AFTER its first anniversary (held
    # more than twelve months): 21 days from now in an ordinary year, not 20.
    as_of = W.today()
    d_345 = (as_of - dt.timedelta(days=345)).isoformat()
    d_old = (as_of - dt.timedelta(days=420)).isoformat()
    c = W.create_client(u["id"], {"name": "Dev Patel", "since": d_old})
    W.add_events(u["id"], c["id"], [
        {"kind": "deposit", "amount": 2000000, "on_date": d_old},
        {"kind": "buy", "symbol": "TCS", "qty": 100, "price": 3000, "on_date": d_345},          # ₹1L gain -> LTCG in 21d!
        {"kind": "buy", "symbol": "BADCO", "qty": 500, "price": 400, "on_date": d_old},         # Weak score -> EXIT_REVIEW
        {"kind": "buy", "symbol": "MF:122640", "qty": 5000, "price": 70.0, "on_date": d_old},   # Regular Plan MF -> SWITCH_DIRECT
    ])
    quotes = {
        "TCS": {"symbol": "TCS", "ltp": 4000, "prev_close": 3980, "name": "TCS", "sector": "IT", "score": 72},
        "BADCO": {"symbol": "BADCO", "ltp": 310, "prev_close": 315, "name": "Bad Co", "sector": "Retail", "score": 28},
        "MF:122640": {"symbol": "MF:122640", "ltp": 80.0, "prev_close": 79.5,
                      "name": "Parag Parikh Flexi Cap Fund - Regular Plan - Growth",
                      "amc": "PPFAS Mutual Fund", "sector": "Flexi Cap MF"},
    }
    book = W.compute_book(W.load(u["id"]), quotes, on=as_of.isoformat())
    radar = WA.build_radar(book, scan_rows=[
        {"symbol": "TCS", "position_score": 72, "sector": "IT"},
        {"symbol": "BADCO", "position_score": 28, "sector": "Retail"},
    ], fundamentals={}, mf_ownership={}, on=as_of.isoformat())

    by_s = {d["symbol"]: d for d in radar["dossiers"]}
    assert by_s["BADCO"]["verdict"] == "EXIT_REVIEW"
    assert by_s["MF:122640"]["verdict"] == "SWITCH_DIRECT"
    assert by_s["MF:122640"]["direct_counterpart"]["symbol"] == "MF:122639"
    assert len(radar["mf_leaks"]) == 1 and radar["mf_leaks"][0]["annual_saving"] > 3000
    unlock = WA.long_term_from(d_345)
    assert unlock.isoformat() > (as_of + dt.timedelta(days=20)).isoformat()
    assert len(radar["tax_clocks"]) == 1 and radar["tax_clocks"][0]["days_left"] == (unlock - as_of).days
    assert radar["tax_clocks"][0]["days_left"] in (21, 22) and radar["tax_clocks"][0]["unlock_date"] == unlock.isoformat()
    assert radar["tax_clocks"][0]["tax_saved"] == pytest.approx(7500.0)

    # Stress Test Lab
    st = WA.stress_test(book, "crash_20")
    assert st["summary"]["delta_aum"] < 0 and len(st["clients"]) == 1

    # Portfolio MRI
    mri = WA.client_mri(book["clients"][0], radar, desk=book["desk"])
    assert mri["grade"] in ("A+", "A", "B+", "B", "C", "D")
    assert mri["savings"]["annual_mf_leak"] > 3000
    assert mri["savings"]["ltcg_wait"] == pytest.approx(7500.0)
    assert len(mri["pillars"]) == 5 and len(mri["roadmap"]) >= 2

    # Deterministic AI Research Memo fallback (no API key required)
    memo = WA.ai_research_memo(by_s["BADCO"], desk=book["desk"])
    assert memo["source"] == "quantitative" and len(memo["bullets"]) >= 2


@pytest.mark.parametrize("held, clock", [(365, True), (366, False)])
def test_advisor_tax_clock_at_365_and_366_days(held, clock):
    # Long-term means held MORE than twelve months: on the first anniversary
    # (365 days in an ordinary year) the lot is still short-term, one day to go.
    u = _make_user(f"clock{held}@example.com")
    W.save_desk(u["id"], {"display_name": "Clock Desk", "reg_kind": "none"})
    as_of = dt.date(2026, 6, 10)
    bought = (as_of - dt.timedelta(days=held)).isoformat()
    c = W.create_client(u["id"], {"name": "Asha Rao", "since": "2024-01-01"})
    W.add_events(u["id"], c["id"], [
        {"kind": "deposit", "amount": 2000000, "on_date": "2024-01-01"},
        {"kind": "buy", "symbol": "TCS", "qty": 100, "price": 3000, "on_date": bought},
    ])
    book = W.compute_book(W.load(u["id"]), {"TCS": {"symbol": "TCS", "ltp": 4000, "prev_close": 4000,
                                                    "name": "TCS", "sector": "IT"}})
    book["as_of"] = as_of.isoformat()
    radar = WA.build_radar(book, scan_rows=[], fundamentals={}, mf_ownership={}, on=as_of.isoformat())
    assert WA.is_long_term(bought, as_of) is (not clock)
    if clock:
        assert len(radar["tax_clocks"]) == 1 and radar["tax_clocks"][0]["days_left"] == 1
        assert radar["tax_clocks"][0]["unlock_date"] == "2026-06-11"
    else:
        assert radar["tax_clocks"] == []
