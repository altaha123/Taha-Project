"""Unit tests for backend/forensic_trap.py (10-point Indian Forensic Trap Detector)."""
import sys
import pathlib

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import forensic_trap as FT


def test_clean_bluechip_company():
    inc = [
        {"basis": "consolidated", "freq": "annual", "period_end": "2026-03-31", "company": "Clean Tech Ltd",
         "revenue_cr": 10000, "other_income_cr": 200, "other_income_share_pct": 8.0, "pbt_cr": 2500,
         "exceptional_cr": 0, "tax_cr": 625, "tax_rate_pct": 25.0, "pat_cr": 1875, "interest_cover_x": 24.0},
        {"basis": "consolidated", "freq": "annual", "period_end": "2025-03-31",
         "revenue_cr": 8500, "pat_cr": 1550},
        {"basis": "consolidated", "freq": "annual", "period_end": "2024-03-31",
         "revenue_cr": 7400, "pat_cr": 1300},
    ]
    bal = [
        {"basis": "consolidated", "period_end": "2026-03-31", "trade_receivables_cr": 1200,
         "debt_equity_x": 0.12, "equity_capital_cr": 100, "goodwill_cr": 50, "other_intangibles_cr": 20,
         "total_equity_cr": 8000, "cwip_cr": 120, "total_assets_cr": 11000, "current_ratio_x": 2.1},
        {"basis": "consolidated", "period_end": "2025-03-31", "trade_receivables_cr": 1050,
         "equity_capital_cr": 100},
    ]
    cf = [
        {"basis": "consolidated", "months": 12, "period_end": "2026-03-31", "cfo_cr": 2100},
        {"basis": "consolidated", "months": 12, "period_end": "2025-03-31", "cfo_cr": 1700},
        {"basis": "consolidated", "months": 12, "period_end": "2024-03-31", "cfo_cr": 1400},
    ]
    shp = [
        {"period_end": "2026-06-30", "promoter_pct": 62.5, "pledge_pct": 0.0},
        {"period_end": "2025-06-30", "promoter_pct": 62.0, "pledge_pct": 0.0},
    ]
    filings = [{"headline": "Board meeting outcome — dividend declared"}]

    res = FT.analyze_from_data("CLEANTECH", inc, bal, cf, shp, filings, sector="Information Technology")
    assert res["verdict"] == "CLEAN"
    assert res["tone"] == "good"
    assert res["score"] >= 90
    assert res["critical_count"] == 0
    assert res["warn_count"] == 0
    assert res["checks_run"] >= 8
    assert "CLEANTECH" in res["share_text"]


def test_forensic_trap_detects_fake_profits_pledge_and_auditor_exit():
    inc = [
        {"basis": "standalone", "freq": "annual", "period_end": "2026-03-31", "company": "Shady Infra Ltd",
         "revenue_cr": 500, "other_income_cr": 60, "other_income_share_pct": 52.0, "pbt_cr": 115,
         "exceptional_cr": 10, "tax_cr": 4, "tax_rate_pct": 3.5, "pat_cr": 111, "interest_cover_x": 1.1},
        {"basis": "standalone", "freq": "annual", "period_end": "2025-03-31",
         "revenue_cr": 480, "pat_cr": 95},
    ]
    bal = [
        {"basis": "standalone", "period_end": "2026-03-31", "trade_receivables_cr": 240,
         "debt_equity_x": 2.45, "equity_capital_cr": 140, "goodwill_cr": 120,
         "total_equity_cr": 220, "cwip_cr": 90, "total_assets_cr": 850, "current_ratio_x": 0.78},
        {"basis": "standalone", "period_end": "2025-03-31", "trade_receivables_cr": 140,
         "equity_capital_cr": 100},
    ]
    cf = [
        {"basis": "standalone", "months": 12, "period_end": "2026-03-31", "cfo_cr": -45},
        {"basis": "standalone", "months": 12, "period_end": "2025-03-31", "cfo_cr": -30},
    ]
    shp = [
        {"period_end": "2026-06-30", "promoter_pct": 38.0, "pledge_pct": 44.0},
        {"period_end": "2025-06-30", "promoter_pct": 46.5, "pledge_pct": 18.0},
    ]
    filings = [{"headline": "Resignation of Statutory Auditor effective immediately"}]

    res = FT.analyze_from_data("SHADYINFRA", inc, bal, cf, shp, filings, sector="Industrials")
    assert res["verdict"] == "TRAP"
    assert res["tone"] == "bad"
    assert res["score"] < 45
    assert res["critical_count"] >= 4
    ids = {f["id"]: f["severity"] for f in res["flags"]}
    assert ids["cfo_pat"] == "critical"
    assert ids["pledge"] == "critical"
    assert ids["promoter_dump"] == "critical"
    assert ids["governance_filings"] == "critical"
    assert ids["receivables"] == "critical"
    assert ids["leverage"] == "critical"


def test_bank_skips_industrial_debt_and_cfo_checks():
    inc = [
        {"basis": "consolidated", "freq": "annual", "period_end": "2026-03-31",
         "revenue_cr": 200000, "other_income_cr": 35000, "pbt_cr": 80000, "pat_cr": 60000,
         "operating_profit_pre_provision_cr": 95000, "provisions_cr": 15000},
    ]
    bal = [
        {"basis": "consolidated", "period_end": "2026-03-31", "deposits_cr": 2200000,
         "debt_equity_x": 6.5, "equity_capital_cr": 760, "total_equity_cr": 450000, "total_assets_cr": 3400000},
        {"basis": "consolidated", "period_end": "2025-03-31", "equity_capital_cr": 755},
    ]
    cf = [{"basis": "consolidated", "months": 12, "period_end": "2026-03-31", "cfo_cr": -50000}]
    shp = [
        {"period_end": "2026-06-30", "promoter_pct": 0.0, "pledge_pct": 0.0},
        {"period_end": "2025-06-30", "promoter_pct": 0.0, "pledge_pct": 0.0},
    ]
    res = FT.analyze_from_data("HDFCBANK", inc, bal, cf, shp, [{"headline": "Quarterly earnings release"}],
                               sector="Financial Services", industry="Private Sector Bank")
    assert res["is_financial"] is True
    assert res["verdict"] == "CLEAN"
    ids = {f["id"] for f in res["flags"]}
    assert "cfo_pat" not in ids
    assert "leverage" not in ids


def test_unrated_when_insufficient_filings():
    res = FT.analyze_from_data("NEWIPO", [], [], [], [], [])
    assert res["verdict"] == "UNRATED"
    assert res["available"] is False
    assert res["score"] is None
