"""Unit tests for backend/valuation.py — Reverse DCF & Historical P/E Thermometer."""

import datetime as dt
import valuation as V


def _make_quarters(pat_vals_cr, start_end="2026-09-30"):
    """Build consecutive quarterly XBRL rows newest-first."""
    d = dt.date.fromisoformat(start_end)
    rows = []
    for i, pat_cr in enumerate(pat_vals_cr):
        rows.append({
            "period_end": d.isoformat(),
            "filed_at": (d + dt.timedelta(days=30)).isoformat(),
            "label": f"Q{((d.month - 1) // 3) + 1} FY{str(d.year + (1 if d.month >= 4 else 0))[2:]}",
            "values": {"pat": pat_cr * 1e7, "revenue": abs(pat_cr) * 6e7},
        })
        # Step back ~3 months to previous quarter-end
        m = d.month - 3
        y = d.year
        if m <= 0:
            m += 12
            y -= 1
        day = 31 if m in (3, 12) else 30
        d = dt.date(y, m, day)
    return rows


def _make_hist(start_date="2025-09-01", days=420, base_px=100.0, end_px=120.0):
    d0 = dt.date.fromisoformat(start_date)
    out = []
    for i in range(days):
        d = d0 + dt.timedelta(days=i)
        if d.weekday() < 5:
            frac = i / max(1, days - 1)
            px = base_px + (end_px - base_px) * frac
            out.append((d.isoformat(), round(px, 2)))
    return out


def test_solve_implied_growth_monotonic_and_exact():
    # Higher P/E at same exit P/E must strictly require higher growth
    g_low = V.solve_implied_growth(15.0, 20.0, discount_rate=0.12, horizon=5, payout=0.20)
    g_mid = V.solve_implied_growth(30.0, 20.0, discount_rate=0.12, horizon=5, payout=0.20)
    g_hi = V.solve_implied_growth(60.0, 20.0, discount_rate=0.12, horizon=5, payout=0.20)
    assert g_low < g_mid < g_hi
    # Round-trip check: plugging solved g back into _pv_multiple reproduces target P/E
    pv = V._pv_multiple(g_mid / 100.0, 20.0, 0.12, 5, 0.20)
    assert abs(pv - 30.0) < 0.15


def test_loss_making_never_prints_pe_or_dcf():
    rows = _make_quarters([-10, -15, -5, 2])
    out = V.build_valuation("LOSS.NS", price=120.0, market_cap=5000e7, xbrl_rows=rows)
    assert out["status"] == "loss_making"
    assert out["pe_now"] is None
    assert out["reverse_dcf"] is None


def test_gapped_quarters_do_not_form_ttm_pe():
    rows = [
        {"period_end": "2026-09-30", "label": "Q2 FY27", "values": {"pat": 25e7}},
        {"period_end": "2026-06-30", "label": "Q1 FY27", "values": {"pat": 25e7}},
        {"period_end": "2026-03-31", "label": "Q4 FY26", "values": {"pat": 25e7}},
        {"period_end": "2025-06-30", "label": "Q1 FY26", "values": {"pat": 25e7}},  # missing Q3 & Q2 FY26
    ]
    out = V.build_valuation("GAP.NS", price=100.0, market_cap=2000e7, xbrl_rows=rows)
    assert out["status"] == "unavailable"
    assert out["pe_now"] is None


def test_full_xbrl_pe_river_and_reverse_dcf():
    # Growing company: 16 quarters of PAT ramping from 20 cr/qtr -> 50 cr/qtr
    pats = [50, 48, 45, 42, 40, 38, 35, 33, 30, 28, 26, 25, 23, 22, 21, 20]
    rows = _make_quarters(pats)
    hist = _make_hist("2025-09-01", days=420, base_px=80.0, end_px=120.0)
    # TTM PAT = 185 cr; mcap = 3700 cr -> PE = 20.0x
    out = V.build_valuation(
        "GROW.NS",
        price=120.0,
        market_cap=3700e7,
        pe=None,
        currency="INR",
        business_model={"key": "compounder", "name": "Asset-light compounder"},
        hist=hist,
        xbrl_rows=rows,
    )
    assert out["status"] == "ok"
    assert out["pe_now"] == 20.0
    assert out["pe_source"] == "xbrl_ttm"
    assert out["actual_growth_label"] == "3Y PAT CAGR"
    assert out["actual_growth_pct"] > 20.0
    assert out["reverse_dcf"]["implied_growth_pct"] is not None
    assert len(out["reverse_dcf"]["scenarios"]) == 3
    assert out["history"] is not None
    assert out["history"]["samples"] >= 10
    assert out["history"]["min_pe"] <= out["history"]["median_pe"] <= out["history"]["max_pe"]


def test_lender_uses_bank_exit_pe_and_caveat():
    out = V.build_valuation(
        "HDFCBANK.NS",
        price=900.0,
        market_cap=1300000e7,
        pe=16.0,
        pb=2.4,
        business_model={"key": "lender", "name": "Lender"},
        fund_extras={"pat_growth": 14.0},
    )
    assert out["status"] == "ok"
    assert out["is_financial"] is True
    assert out["reverse_dcf"]["exit_pe"] == 15.0
    assert out["model_note"] and "Price/Book" in out["model_note"]


def test_extreme_pe_returns_honest_guard():
    out = V.build_valuation("THIN.NS", price=500.0, market_cap=5000e7, pe=420.0)
    assert out["status"] == "extreme_pe"
    assert out["reverse_dcf"] is None


def test_corrupted_post_split_provider_pe_falls_back_to_xbrl():
    # Simulates Yahoo returning a split-mismatched trailingPE (2.4x) while audited
    # NSE XBRL TTM PAT (325 cr) vs market cap (4110 cr) gives 12.6x.
    rows = _make_quarters([85, 82, 80, 78])
    out = V.build_valuation(
        "CCAVENUE.NS",
        price=118.3,
        market_cap=4110e7,
        pe=2.4,
        currency="INR",
        business_model={"key": "compounder", "name": "Asset-light compounder"},
        xbrl_rows=rows,
    )
    assert out["status"] == "ok"
    assert out["pe_source"] == "xbrl_ttm"
    assert abs(out["pe_now"] - 12.6) < 0.2
    assert out["badge"] == "Looks Underpriced"


def test_single_missing_quarter_cannot_replace_provider_or_reuse_old_ttm():
    rows = _make_quarters([25] * 10)
    del rows[2]
    out = V.build_valuation("GAP.NS", price=100, market_cap=2000e7, pe=8, xbrl_rows=rows)
    assert out["pe_now"] == 8
    assert out["pe_source"] == "provider"
    assert out["ttm_through"] is None
    assert out["actual_growth_pct"] is None
    assert out["history"] is None


def test_growth_matches_calendar_years_across_holes():
    rows = _make_quarters([30] * 4 + [20] * 4 + [15] * 4)
    del rows[4]  # Missing year-ago comparator. Two years ago is still complete.
    out = V.build_valuation("GAP.NS", price=100, market_cap=2000e7, xbrl_rows=rows)
    assert out["actual_growth_label"] == "2Y PAT CAGR"
    assert out["actual_growth_pct"] == 41.4
    assert out["actual_rev_cagr_pct"] == 41.4
    assert out["recent_pat_yoy_pct"] is None


def test_pe_history_waits_for_all_four_filings_and_excludes_same_day():
    rows = _make_quarters([100, 25, 25, 25, 25])
    rows[0]["filed_at"] = "2026-11-02 18:00:00"
    dates = [dt.date(2026, 11, day) for day in range(1, 7)]
    hist = [(d, 100) for d in dates]
    out = V.build_valuation("LATE.NS", price=100, market_cap=3500e7, xbrl_rows=rows, hist=hist)
    points = out["history"]["points"]
    assert [p["pe"] for p in points] == [35, 35, 20, 20, 20, 20]
    assert out["history"]["span_label"] == "5 days"
    # A later revision of an older component also limits the history.
    rows[2]["filed_at"] = "2026-11-02"
    out = V.build_valuation("LATE.NS", price=100, market_cap=3500e7, xbrl_rows=rows, hist=hist)
    assert out["history"]["points"][0]["date"] == "2026-11-03"
    assert out["history"]["zone"] == "fair"


def test_no_invented_history_without_known_filing_dates():
    rows = _make_quarters([25] * 4)
    hist = _make_hist("2026-08-01", days=60)
    for filed in ("2026-10-30", None):
        rows[0]["filed_at"] = filed
        out = V.build_valuation("EARLY.NS", price=100, market_cap=2000e7, xbrl_rows=rows, hist=hist)
        assert out["pe_now"] == 20
        assert out["history"] is None


def test_current_provider_pe_does_not_overwrite_the_last_historical_close():
    rows = _make_quarters([25] * 4)
    hist = [(dt.date(2026, 11, day), 90) for day in range(1, 6)]
    out = V.build_valuation("NOW.NS", price=100, market_cap=2000e7, pe=24,
                            xbrl_rows=rows, hist=hist)
    assert out["pe_now"] == 24
    point = out["history"]["points"][-1]
    assert point["price"] == 90
    assert point["pe"] == 18
    assert point["ttm_through"] == "2026-09-30"
    assert point["filed_at"] == "2026-10-30"
