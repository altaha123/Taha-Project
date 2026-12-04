"""Regression tests for Step 2 fixes: accuracy, holiday guards, screener safety,
analytics allowlist, digest P&L/500-user cutoff, and Wealth Desk portal consent."""
import datetime as dt
import importlib.util
import pathlib
import re
import sys

import pandas as pd
import pytest

BACKEND = pathlib.Path(__file__).resolve().parents[1]
ROOT = BACKEND.parent
sys.path.insert(0, str(BACKEND))


# 1. Daily Digest P&L only counts costed holdings + SQL unsent filter before LIMIT
def test_digest_pnl_ignores_uncosted_holdings():
    import digest as D

    idx = pd.bdate_range("2025-01-01", periods=65)
    f_a = pd.DataFrame({"Open": 100.0, "High": 102.0, "Low": 98.0, "Close": [100.0] * 64 + [110.0], "Volume": 10_000}, index=idx)
    f_b = pd.DataFrame({"Open": 200.0, "High": 202.0, "Low": 198.0, "Close": [200.0] * 64 + [200.0], "Volume": 10_000}, index=idx)

    def resolve(sym):
        return sym, None, {"AAA": f_a, "BBB": f_b}[sym]

    # AAA: 10 @ 100 cost, now 110 (+100 pnl, +10%). BBB: 100 @ NO avg_price (worth 20,000).
    # Old bug computed (1100 + 20000) - 1000 = +20,100 (+2010% fake profit!).
    d = D.build_digest(
        [{"symbol": "AAA", "qty": 10, "avg_price": 100.0},
         {"symbol": "BBB", "qty": 100}],
        resolve=resolve,
    )
    t = d["totals"]
    assert t["value"] == 21100.0
    assert t["cost"] == 1000.0
    assert t["costed_value"] == 1100.0
    assert t["costed_count"] == 1
    assert t["pnl"] == 100.0
    assert t["pnl_pct"] == 10.0


def test_digest_recipients_filters_sent_before_limit(tmp_path, monkeypatch):
    import accounts

    db_path = str(tmp_path / "acc.db")
    monkeypatch.setenv("ACCOUNTS_DB", db_path)
    accounts._local.conn = None
    monkeypatch.setitem(accounts._state, "path", db_path)

    uids = []
    for i in range(4):
        u = accounts.complete_oauth_login(f"u{i}@example.com")["user"]
        accounts.set_digest_opt_in(u["id"], True)
        accounts.save_holdings(u["id"], [{"symbol": "TCS", "qty": 1}])
        uids.append(u["id"])

    # Mark first 2 as sent for today; asking for limit=2 must return users 2 & 3 (NOT 0 & 1!).
    accounts.record_send(uids[0], "daily", "2026-12-04", True, "ok")
    accounts.record_send(uids[1], "daily", "2026-12-04", True, "ok")
    batch = accounts.digest_recipients(unsent_kind="daily", unsent_date="2026-12-04", limit=2)
    assert [p["id"] for p in batch] == uids[2:]


# 2. WOW Orders 3-tuple resolve unpack
def test_wow_orders_market_cap_cr_yahoo_fallback(monkeypatch):
    import data_source
    import social_posts
    import wow_orders as wo

    wo._mcap_cache.clear()
    monkeypatch.setattr(wo, "company_facts", lambda sym: {})
    monkeypatch.setattr(social_posts, "_market_cap_cr", lambda sym: None)

    class DummyTicker:
        info = {"marketCap": 25_000_000_000}  # 2,500 Cr

    monkeypatch.setattr(data_source, "resolve", lambda sym: ("ACME.NS", DummyTicker(), None))
    assert wo.market_cap_cr("ACME") == pytest.approx(2500.0)


# 3. XBRL SME half-yearly ROA annualises by actual period length (x2, not x4) + latest_bse_result reads rows
def test_xbrl_half_year_roa_and_bse_rows(monkeypatch):
    import announcements as ann
    import xbrl

    parsed_6m = {
        "ok": True,
        "period": {"from": "2026-04-01", "to": "2026-09-30"},
        "facts": {"RevenueFromOperations": 500.0, "ProfitLossForPeriod": 50.0, "NetSegmentAssets": 1000.0},
    }
    norm = xbrl.normalise(parsed_6m)
    # 50 PAT over 6 months / 1000 assets -> 100 annualised / 1000 = 10.0% (NOT 20.0%)
    assert norm["roa_annualised_pct"] == pytest.approx(10.0)

    monkeypatch.setattr(
        ann,
        "feed",
        lambda limit=200, symbol=None: {
            "rows": [{"category": "Financial Results", "headline": "Q2 results", "at": "2026-11-10T12:00:00"}]
        },
    )
    assert xbrl.latest_bse_result("TCS") == "2026-11-10"


# 4. Delivery spike uses delivered rupees and ignores unadjusted 2:1 split days
def test_scan_delivery_spike_ignores_unadjusted_split(monkeypatch):
    import scan
    import special

    dates = pd.bdate_range("2026-10-01", periods=30)
    # Stock undergoes a 2-for-1 unadjusted split on day 27: price halves, qty doubles, delivered rupees flat.
    closes = [1000.0] * 26 + [500.0] * 4
    qtys = [10_000.0] * 26 + [20_000.0] * 4
    delivs = [50.0] * 30
    cache = {
        "close": pd.DataFrame({"SPLITCO": closes}, index=dates),
        "qty": pd.DataFrame({"SPLITCO": qtys}, index=dates),
        "deliv": pd.DataFrame({"SPLITCO": delivs}, index=dates),
    }
    monkeypatch.setitem(special._state, "panel", cache)
    monkeypatch.setattr(special, "_load_cache", lambda: cache)
    monkeypatch.setattr(scan, "headroom_mb", lambda: 200.0)
    res = scan._delivery_spikes(["SPLITCO"], dates[-1].date())
    assert res.get("SPLITCO") is False


# 5. holdings_store SQL OR/AND precedence with period_end filter
def test_holdings_store_period_filter_respects_parens(tmp_path, monkeypatch):
    import holdings_store as hs

    monkeypatch.setenv("HOLDINGS_DB", str(tmp_path / "h.db"))
    hs._local.conn = None
    hs._local.path = None
    conn = hs._connect()
    with conn:
        conn.execute(
            "INSERT INTO holdings(symbol, period_end, slot, holder_raw, holder_key, holder_base, pct, shares, kind, promoter, first_seen_utc) "
            "VALUES('TCS','2026-06-30',0,'HDFC MF','hdfc mf','hdfc',2.1,100,'public',0,'2026-07-01T00:00:00Z'),"
            "('TCS','2026-09-30',0,'HDFC MF','hdfc mf','hdfc',2.5,120,'public',0,'2026-10-01T00:00:00Z')"
        )
    rows = hs.positions_for_keys(["hdfc mf"], period_end="2026-09-30")
    assert len(rows) == 1 and rows[0]["period_end"] == "2026-09-30"


# 6. fund_workbook converts Crores -> Lakhs properly
def test_fund_workbook_crores_converted_to_lakhs():
    import fund_workbook as fw

    header = ("Name of the Instrument", "ISIN", "Industry", "Quantity",
              "Market/Fair Value (Rs. in Crores)", "% to Net Assets")
    rows = [("Test Fund",), (), header,
            ("Reliance Industries Limited", "INE002A01018", "Energy", 1000, 12.5, 5.0)]
    out = fw.parse_sheet(rows)
    assert len(out) == 1
    assert out[0]["value_lakh"] == pytest.approx(1250.0)


# 7. NSE holiday guards across intraday, breakouts, price_action, dhan_source + short-fetch date tie
def test_nse_holiday_guards_and_dhan_short_window(monkeypatch):
    import breakouts
    import intraday
    import market_calendar as mc
    import price_action

    # Load real dhan_source directly (conftest.py stubs sys.modules["dhan_source"]).
    spec = importlib.util.spec_from_file_location("_real_dhan_source", str(BACKEND / "dhan_source.py"))
    ds = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ds)

    # Pretend Tuesday 2026-11-24 is a listed NSE trading holiday
    monkeypatch.setattr(mc, "holiday", lambda d: "Guru Nanak Jayanti" if d == dt.date(2026, 11, 24) else None)
    hol_noon = dt.datetime(2026, 11, 24, 12, 0, tzinfo=mc.IST)
    assert intraday.market_open(hol_noon) is False
    assert breakouts.session_live(hol_noon) is False
    assert price_action.session_live(hol_noon) is False
    assert ds._session_day(hol_noon) == "2026-11-23"

    # Short 3-day window (Wed-Fri) stamped at 18:30 UTC (= 00:00 IST next day) must stay Wed-Fri, not Tue-Thu
    stamps = [
        int(dt.datetime(2026, 12, 1, 18, 30, tzinfo=dt.timezone.utc).timestamp()),  # 2026-12-02 IST (Wed)
        int(dt.datetime(2026, 12, 2, 18, 30, tzinfo=dt.timezone.utc).timestamp()),  # 2026-12-03 IST (Thu)
        int(dt.datetime(2026, 12, 3, 18, 30, tzinfo=dt.timezone.utc).timestamp()),  # 2026-12-04 IST (Fri)
    ]
    dates = ds._session_dates(stamps)
    assert [d.strftime("%Y-%m-%d") for d in dates] == ["2026-12-02", "2026-12-03", "2026-12-04"]


# 8. engine.py missing debt != 10/10 + tracker.py same-bar stop+target -> STOP + action_plan.py 1-share strong HOLD
def test_engine_missing_debt_tracker_same_bar_and_action_plan_one_share():
    import action_plan as AP
    import engine
    import tracker

    fin = pd.DataFrame({"2026": [100e7, 1000e7, 150e7], "2025": [80e7, 850e7, 120e7]},
                       index=["Net Income", "Total Revenue", "EBIT"])
    bs = pd.DataFrame({"2026": [1000e7, 500e7], "2025": [950e7, 450e7]},
                      index=["Total Assets", "Stockholders Equity"])
    cf = pd.DataFrame({"2026": [120e7]}, index=["Operating Cash Flow"])
    fs = engine.fundamental_score(fin, bs, cf, {})
    assert fs["extras"]["de"] is None
    assert not any(c["name"] == "Debt / Equity" for c in fs["checks"])

    # Same daily bar hits both target (110) and stop (90) -> STOP wins conservatively
    win = pd.DataFrame({"High": [115.0], "Low": [85.0], "Close": [100.0]},
                       index=pd.bdate_range("2026-11-01", periods=1))
    hit_t, hit_s = tracker._first_touch(win, target=110.0, stop=90.0)
    assert hit_t is None and hit_s is not None

    # 1 share of MRF worth 1.3L in a 5L portfolio (26% > 15% cap), strong score 78 -> HOLD, never "Sell all 1 shares"
    r = {"symbol": "MRF", "name": "MRF Ltd", "sector": "Auto", "composite": 78, "weight_pct": 26.0,
         "pnl_pct": 12.0, "qty": 1, "price": 130000.0, "value": 130000.0, "buy_price": 116000.0,
         "altaha_score_v4": {"position": {"final_score": 78}}}
    out = AP.call(r, 500000.0, {"max_stock_pct": 15.0, "min_composite": 45, "review_drawdown": 25.0})
    assert out["action"] == "HOLD" and out["move"] is None


# 9. fundamentals_query.py malformed inputs raise clean QueryError (never 500)
def test_fundamentals_query_malformed_inputs_never_500():
    import fundamentals_query as fq

    for bad in [
        "ROE .5 > 1",
        "(" * 130 + "ROE > 10" + ")" * 130,
        '-"pharma" > 0',
        'ROE + "text" > 5',
    ]:
        with pytest.raises(fq.QueryError):
            fq.parse(bad)


# 10. Frontend invariants: advisors.html unhidden, Filings [data-open] scoped, analytics.js zero dropped events
def test_frontend_step2_invariants():
    adv = (ROOT / "frontend/advisors.html").read_text(encoding="utf-8")
    assert "gate.js" not in adv

    idx = (ROOT / "frontend/index.html").read_text(encoding="utf-8")
    assert 'document.querySelectorAll("[data-open]")' not in idx
    assert '$("frows").querySelectorAll("[data-open]")' in idx

    an = (ROOT / "frontend/analytics.js").read_text(encoding="utf-8")
    m = re.search(r"var\s+EVENTS\s*=\s*\{(.*?)\n\s*\};", an, re.S)
    allowed = set(re.findall(r"^\s*([a-z0-9_]+)\s*:\s*\[", m.group(1), re.M))
    for needed in [
        "advisors_viewed", "advisor_chat_started", "broker_order_placed",
        "query_run", "query_ai_ask", "ideas_pillar", "score_explained",
        "strategy_lab_run", "wealth_rebalance_run", "research_read",
    ]:
        assert needed in allowed, f"missing analytics event: {needed}"


# 11. Wealth Desk client portal consent accept/dismiss
def test_wealth_portal_accept_and_dismiss(tmp_path, monkeypatch):
    import accounts
    import wealth as W

    db_path = str(tmp_path / "w.db")
    monkeypatch.setenv("ACCOUNTS_DB", db_path)
    accounts._local.conn = None
    monkeypatch.setitem(accounts._state, "path", db_path)
    W._local.ready = None

    m = accounts.complete_oauth_login("mgr@example.com")["user"]
    accounts.complete_oauth_login("cli@example.com")
    W.save_desk(m["id"], {"display_name": "Mgr", "firm": "Alpha", "reg_kind": "none"})
    cl = W.create_client(m["id"], {"name": "Client One", "email": "cli@example.com", "portal": True})

    entries = W.shared_with("cli@example.com")
    assert len(entries) == 1
    view0 = W.client_view(entries[0], {})
    assert view0["accepted"] is False

    W.accept_shared("cli@example.com", cl["id"])
    view1 = W.client_view(W.shared_with("cli@example.com")[0], {})
    assert view1["accepted"] is True

    W.dismiss_shared("cli@example.com", cl["id"])
    assert W.shared_with("cli@example.com") == []
