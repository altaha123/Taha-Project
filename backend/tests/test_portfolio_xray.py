"""Unit tests for backend/portfolio_xray.py and Portfolio Review Step-Up upgrades."""
import datetime as dt
import json
import pathlib
import sys

import pytest

BACKEND = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

import portfolio  # noqa: E402
import portfolio_xray as PX  # noqa: E402


NOW = dt.datetime(2026, 12, 4, 12, 0, tzinfo=PX.IST)
SCAN = {
    "scanned_at": "2026-12-04T09:15:00+05:30",
    "rankings": [
        {"symbol": "ICICIBANK", "name": "ICICI Bank", "sector": "Financial Services", "composite": 82, "price": 1350.0},
        {"symbol": "INFY", "name": "Infosys", "sector": "Information Technology", "composite": 76, "price": 1820.0},
        {"symbol": "SUNPHARMA", "name": "Sun Pharma", "sector": "Healthcare", "composite": 79, "price": 1780.0},
    ],
}


def _row(sym, value, cost, score, sector, buy_date=None, qty=10):
    return {
        "symbol": sym,
        "name": sym + " Ltd",
        "qty": qty,
        "price": value / qty,
        "value": value,
        "cost": cost,
        "buy_price": cost / qty if cost else None,
        "buy_date": buy_date,
        "composite": score,
        "sector": sector,
        "technical": 68,
        "fundamental": 72,
        "price_as_of": NOW.isoformat(),
        "price_source": "Test fixture",
        "altaha_score_v4": {"position": {"confidence": 0.85, "pillars": {"quality": score}}, "factor_ledger": []},
    }


def test_build_report_attaches_json_safe_xray_with_tax_clock_and_stress():
    # HAL bought 350 days ago (16 days to LTCG!), HDFCBANK >1yr winner for Rs 1.25L step-up, TCS STCL loser
    rows = [
        _row("HDFCBANK", 500_000, 350_000, 74, "Financial Services", buy_date="2025-05-01", qty=250),
        _row("HAL",      300_000, 200_000, 81, "Industrials",        buy_date="2025-12-19", qty=60),
        _row("TCS",      200_000, 240_000, 48, "Information Technology", buy_date="2026-06-01", qty=50),
    ]
    rep = portfolio.build_report(rows, SCAN, now=NOW)
    json.dumps(rep, allow_nan=False)

    x = rep["xray"]
    assert x["available"] is True
    assert x["mri_grade"] in ("A+", "A", "B+", "B", "C", "D")
    assert 0 <= x["mri_score"] <= 100
    assert len(x["pillars"]) == 5

    # Tax radar: HAL has 16 days left to cross 365 days -> 100,000 gain * 7.5% = 7,500 saved!
    tax = x["tax"]
    assert len(tax["ltcg_clock"]) == 1
    assert tax["ltcg_clock"][0]["symbol"] == "HAL"
    assert tax["ltcg_clock"][0]["days_left"] == 16
    assert tax["ltcg_clock"][0]["tax_saved"] == pytest.approx(7500.0)

    # Rs 1.25L tax-free step-up: HDFCBANK has Rs 1,50,000 LTCG -> full Rs 1,25,000 room unlocked!
    assert tax["ltcg_free_harvestable"] == pytest.approx(125_000.0)
    assert tax["ltcg_free_tax_saved"] == pytest.approx(15_625.0)
    assert tax["ltcg_meter_pct"] == pytest.approx(100.0)

    # Sec 70(3) STCL harvest: TCS has Rs 40,000 STCL offsetting HAL's Rs 1,00,000 STCG @ 20% = Rs 8,000
    assert len(tax["harvest_losses"]) == 1
    assert tax["harvest_losses"][0]["symbol"] == "TCS"
    assert tax["harvest_losses"][0]["bucket"] == "short"
    assert tax["sec70_saving"] == pytest.approx(8000.0)

    # Crash Stress Lab: all 5 scenarios populated with finite rupee impacts
    st = x["stress"]
    assert st["available"] is True
    assert len(st["scenarios"]) == 5
    covid = next(s for s in st["scenarios"] if s["id"] == "covid_2020")
    assert covid["impact_inr"] < 0
    assert covid["worst_stock"]["symbol"] == "HDFCBANK"

    # Privacy-safe share card contains ZERO rupee amounts
    sc = x["share_card"]
    assert sc["grade"] == x["mri_grade"]
    assert "total_value" not in sc and "total_pnl" not in sc


def test_ltcl_cannot_illegally_offset_stcg_in_tax_radar():
    # Only a short-term gain (1,00,000 STCG) and a long-term loss (50,000 LTCL).
    # Under Sec 70(3), LTCL CANNOT offset STCG -> sec70_saving MUST be 0.0!
    rows = [
        _row("WINCO",  200_000, 100_000, 75, "Energy", buy_date="2026-08-01", qty=100),
        _row("LOSECO", 100_000, 150_000, 42, "Energy", buy_date="2024-01-01", qty=100),
    ]
    rep = portfolio.build_report(rows, SCAN, now=NOW)
    assert rep["xray"]["tax"]["sec70_saving"] == 0.0


def test_xray_degrades_cleanly_without_buy_dates_or_costs():
    rows = [_row("RELIANCE", 250_000, None, 72, "Energy", buy_date=None, qty=100)]
    rep = portfolio.build_report(rows, SCAN, now=NOW)
    x = rep["xray"]
    assert x["available"] is True
    assert x["tax"]["costed_count"] == 0
    assert x["tax"]["total_tax_opportunity"] == 0.0
    assert x["stress"]["available"] is True


def test_xray_uses_fundamental_extras_and_never_fakes_zero_mf_when_store_cold():
    # Reproduces small-cap portfolio (e.g. RACLGEAR / TARIL) when monthly AMC
    # packs are cold/empty and XBRL is absent: must populate Profit YoY,
    # Earnings Health, and Institutional FII+DII % instead of blank / fake 0 MF.
    r1 = _row("TARIL", 200_000, 150_000, 74, "Industrials", buy_date="2025-05-01", qty=200)
    r1["fundamental_extras"] = {
        "rev_growth": 23.7, "pat_growth": 31.2, "roe": 17.5, "de": 0.04,
        "institutions_pct": 14.8, "promoter_pct": 64.2,
    }
    r2 = _row("RACLGEAR", 150_000, 140_000, 62, "Consumer Cyclical", buy_date="2025-06-01", qty=150)
    r2["fundamental_extras"] = {
        "rev_growth": 19.7, "roe": 13.9, "de": 0.17,
        "institutions_pct": 3.2, "promoter_pct": 53.8,
    }
    rep = portfolio.build_report([r1, r2], SCAN, now=NOW)
    x = rep["xray"]
    by_sym = {h["symbol"]: h for h in x["holdings"]}
    assert by_sym["TARIL"]["rev_yoy"] == pytest.approx(23.7)
    assert by_sym["TARIL"]["pat_yoy"] == pytest.approx(31.2)
    assert by_sym["TARIL"]["earnings_tag"] == "Earnings Accelerating"
    assert by_sym["TARIL"]["institutions_pct"] == pytest.approx(14.8)
    assert by_sym["RACLGEAR"]["earnings_tag"] == "Strong Top-Line"
    assert x["earnings_accel_pct"] == pytest.approx(100.0)
    assert x["mf_backed_pct"] > 50.0  # TARIL (200k / 350k = 57.1%) backed by >=8% FII+DII!
