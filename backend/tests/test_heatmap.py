"""Unit tests for backend/heatmap.py — Live NSE Market Heatmap."""

import heatmap as HM


def test_build_heatmap_merges_live_quotes_and_scan_metadata():
    ov = {
        "as_of": "2026-12-14 11:30 IST",
        "rows": [
            {
                "sector": "Financial Services",
                "change_pct": 0.92,
                "benchmark_pct": 0.45,
                "stocks": [
                    {"symbol": "HDFCBANK", "change_pct": 1.4, "ltp": 880.0, "volume": 5000000},
                    {"symbol": "ICICIBANK", "change_pct": 0.6, "ltp": 1310.0, "volume": 4000000},
                ],
            },
            {
                "sector": "Technology",
                "change_pct": -0.85,
                "benchmark_pct": 0.45,
                "stocks": [
                    {"symbol": "TCS", "change_pct": -1.2, "ltp": 4120.0, "volume": 1200000},
                    {"symbol": "INFY", "change_pct": -0.5, "ltp": 1890.0, "volume": 2100000},
                ],
            },
        ],
    }
    scan = [
        {
            "symbol": "HDFCBANK", "name": "HDFC Bank Limited",
            "market_cap": 1340000e7, "position_score": 71.4,
            "altaha_score_v4": {
                "market_cap_bucket": "large",
                "factor_ledger": [{"factor": "momentum_12_1", "value": 18.2}, {"factor": "high_52w", "value": 94.5}],
            },
        },
        {
            "symbol": "TCS", "name": "Tata Consultancy Services",
            "market_cap": 1490000e7, "position_score": 66.0,
            "altaha_score_v4": {"market_cap_bucket": "large", "factor_ledger": [{"factor": "momentum_12_1", "value": 9.4}]},
        },
    ]

    out = HM.build_heatmap(ov, scan_rows=scan)
    assert out["available"] is True
    assert out["nifty_pct"] == 0.45
    assert out["breadth"] == {"up": 2, "down": 2, "flat": 0, "total": 4}
    assert out["highlights"]["hottest_sector"]["sector"] == "Financial Services"
    assert out["highlights"]["coldest_sector"]["sector"] == "Technology"
    assert out["highlights"]["top_gainer"]["symbol"] == "HDFCBANK"
    assert out["highlights"]["top_loser"]["symbol"] == "TCS"

    fin = next(s for s in out["sectors"] if s["sector"] == "Financial Services")
    hdfc = fin["stocks"][0]
    assert hdfc["symbol"] == "HDFCBANK"
    assert hdfc["score"] == 71
    assert hdfc["momentum_12m"] == 18.2
    assert hdfc["rival"] == "ICICIBANK"


def test_build_heatmap_empty_overview_degrades_cleanly():
    out = HM.build_heatmap({"rows": []}, scan_rows=[])
    assert out["available"] is False
    assert out["sectors"] == []
