"""
Tests for the Morning Watchlist pre-breakout engine, dual-tier awakening
small-cap universe, Screener high-alpha fields, and SEBI-safe wording.

Verifies the exact pre-breakout price footprints of ARROWGREEN (Dec 15),
AJAXENGG (Dec 11), RUBICON (Dec 14), and BAJAJHCARE (Dec 11) BEFORE their
subsequent 10-32% rallies.
"""
import re
import fundamentals_query as FQ
import morning_watchlist as MW
import tape_ideas as TI

ADVICE_RE = re.compile(r"\b(buy|sell|should|recommend)\b", re.I)


def _arrowgreen_pre_dec16():
    # Quiet trend -> Dec 8 +8.4% impulse -> 5D dry-up pullback -> Dec 15 2.1% inside bar at EMA20
    base = [[615 + i * 0.8, 628 + i * 0.8, 610 + i * 0.8, 620 + i * 0.8, 80_000] for i in range(25)]
    real = [
        [635.0, 652.9, 628.3, 635.9, 90_000],
        [635.0, 662.3, 632.2, 645.3, 110_000],
        [648.5, 707.4, 647.5, 699.5, 420_000],   # Dec 8: +8.4% impulse
        [699.5, 716.9, 676.2, 680.7, 190_000],   # Dec 9
        [680.7, 695.0, 662.7, 668.7, 120_000],   # Dec 10
        [668.7, 681.6, 658.7, 677.9, 95_000],    # Dec 11
        [685.3, 686.8, 659.1, 662.8, 85_000],    # Dec 14
        [669.4, 676.0, 662.0, 668.3, 65_000],    # Dec 15: 2.1% inside bar at EMA20 (~668)
    ]
    return base + real


def _ajaxengg_pre_dec14():
    # Recent IPO (<380 sessions) in 10D tight 4.4% box above EMA20 + Dec 11 pocket pivot
    base = [[550 + i * 2.0, 565 + i * 2.0, 545 + i * 2.0, 558 + i * 2.0, 70_000] for i in range(20)]
    box = [
        [595.0, 602.0, 590.0, 593.6, 65_000],
        [593.6, 600.4, 585.6, 588.9, 55_000],
        [588.9, 607.9, 584.6, 602.4, 95_000],
        [597.0, 603.7, 591.0, 596.8, 60_000],
        [592.5, 598.2, 590.0, 591.8, 52_000],
        [591.9, 600.0, 581.9, 589.8, 58_000],
        [589.8, 607.0, 588.0, 597.5, 88_000],
        [601.0, 607.6, 587.6, 593.4, 62_000],
        [598.0, 599.3, 589.5, 593.6, 50_000],
        [594.2, 606.4, 589.1, 598.6, 82_000],
        [593.6, 617.0, 591.1, 609.0, 145_000],   # Dec 11: quiet pocket pivot before Dec 14 +7.2%
    ]
    return base + box


def _rubicon_pre_dec15():
    # Recent IPO in tight high-tight flag 1.7% below ₹2034 trigger
    base = [[1650 + i * 10.0, 1690 + i * 10.0, 1635 + i * 10.0, 1670 + i * 10.0, 28_000] for i in range(20)]
    flag = [
        [1870.5, 1962.8, 1865.0, 1948.7, 65_000],
        [1948.6, 1982.6, 1908.9, 1971.9, 52_000],
        [1971.9, 1976.2, 1903.0, 1925.3, 30_000],
        [1926.3, 1987.0, 1926.3, 1980.2, 48_000],
        [1980.5, 2031.3, 1935.0, 1970.0, 42_000],
        [1970.0, 1979.6, 1930.5, 1950.8, 25_000],
        [1950.8, 2006.9, 1950.6, 1977.8, 36_000],
        [1970.0, 2010.0, 1966.0, 1987.2, 32_000],
        [1979.8, 2002.5, 1960.0, 1979.8, 24_000],
        [2030.5, 2034.5, 1979.0, 1999.2, 44_000],  # Dec 14: 1.7% below trigger
    ]
    return base + flag


def _bajajhcare_pre_dec14():
    # Prior +4% thrust Dec 1 -> 7 quiet pullback sessions resting on rising EMA20 (~341)
    base = [[310 + i * 1.4, 318 + i * 1.4, 306 + i * 1.4, 314 + i * 1.4, 95_000] for i in range(25)]
    pb = [
        [350.0, 371.8, 346.0, 361.7, 260_000],   # Dec 1: +4% thrust
        [359.7, 363.0, 353.3, 355.5, 110_000],
        [359.5, 361.2, 353.7, 356.0, 95_000],
        [358.9, 361.4, 350.8, 357.5, 92_000],
        [358.8, 361.7, 349.0, 351.7, 88_000],
        [355.0, 356.3, 349.0, 350.7, 80_000],
        [350.7, 356.5, 343.4, 347.0, 78_000],
        [344.7, 350.6, 342.0, 344.1, 74_000],
        [342.2, 349.9, 340.0, 341.3, 72_000],    # Dec 11: quiet EMA20 pullback before +12% Dec 14
    ]
    return base + pb


def test_catches_all_four_target_archetypes_before_breakout():
    snaps = {}
    for sym, bars, listed in (
        ("ARROWGREEN", _arrowgreen_pre_dec16(), None),
        ("AJAXENGG", _ajaxengg_pre_dec14(), "2025-02-17"),
        ("RUBICON", _rubicon_pre_dec15(), "2025-06-10"),
        ("BAJAJHCARE", _bajajhcare_pre_dec14(), None),
    ):
        snap = TI.read_daily(bars, today="2026-12-15", symbol=sym, meta={"listed": listed})
        assert snap is not None, f"{sym} should not be dropped by tape_ideas.read_daily"
        assert snap.get("pre_breakout") is not None, f"{sym} missing pre_breakout footprint"
        snaps[sym] = snap

    assert snaps["ARROWGREEN"]["pre_breakout"]["bucket"] == "impulse_flag"
    assert snaps["ARROWGREEN"]["pre_breakout"]["inside_bar"] is True
    assert snaps["AJAXENGG"]["pre_breakout"]["bucket"] in ("ipo_coil", "stealth_accum")
    assert snaps["RUBICON"]["pre_breakout"]["bucket"] in ("ipo_coil", "impulse_flag")
    assert snaps["BAJAJHCARE"]["pre_breakout"]["bucket"] in ("ema_pullback", "impulse_flag")

    payload = {
        "scanned_at": "16 Dec 2026, 08:30",
        "tape_ideas": snaps,
        "rankings": [
            {"symbol": "ARROWGREEN", "name": "Arrow Greentech Limited", "sector": "Packaging", "market_cap_cr": 1150, "composite": 72},
            {"symbol": "AJAXENGG", "name": "Ajax Engineering Limited", "sector": "Capital Goods", "market_cap_cr": 7400, "composite": 68},
            {"symbol": "RUBICON", "name": "Rubicon Research Limited", "sector": "Healthcare", "market_cap_cr": 14200, "composite": 74},
            {"symbol": "BAJAJHCARE", "name": "Bajaj HealthCare Limited", "sector": "Healthcare", "market_cap_cr": 1380, "composite": 64},
        ],
    }
    mf_ctx = {
        "tone": "Selective accumulation", "fii_1d": -412, "dii_1d": 1231, "fao_long_pct": 25.9,
        "inflow_sectors": ["Healthcare", "Capital Goods"],
        "sector_by_slug": {},
        "sector_by_name": {
            "healthcare": {"slug": "pharma", "short": "Healthcare", "confluence": "Confirmed Inflow", "daily_score": 78},
            "capital goods": {"slug": "capital-goods", "short": "Capital Goods", "confluence": "Early Rotation", "daily_score": 68},
        },
        "leaders": {}, "as_of": "2026-12-15",
    }
    res = MW.build(
        payload, limit=20, market_open=True, mf_ctx=mf_ctx,
        special_map={}, catalysts_map={"AJAXENGG": {"kind": "order", "text": "Order win ₹240 Cr (3.2% of mcap)", "score": 12.0}},
        breakouts_near=[{"symbol": "ONGC", "dir": "DOWN", "kind": "BASE_DN", "level": 218.0, "away_pct": 0.2}],
        live_quotes={
            "ARROWGREEN": {"ltp": 692.0, "open": 672.6, "change_pct": 3.55, "rvol": 4.2},
            "RUBICON": {"ltp": 2022.0, "open": 2005.0, "change_pct": 1.14, "rvol": 1.8},
        },
    )
    assert res["available"] is True
    syms = {r["symbol"] for r in res["rows"]}
    assert {"ARROWGREEN", "AJAXENGG", "RUBICON", "BAJAJHCARE"} <= syms
    # Bearish breakdowns excluded by default
    assert "ONGC" not in syms

    by_sym = {r["symbol"]: r for r in res["rows"]}
    assert by_sym["ARROWGREEN"]["is_ipo"] is False
    assert by_sym["BAJAJHCARE"]["is_ipo"] is False
    assert by_sym["AJAXENGG"]["is_ipo"] is True
    assert by_sym["RUBICON"]["is_ipo"] is True
    assert by_sym["ARROWGREEN"]["live"]["state"] == "triggered"
    assert by_sym["RUBICON"]["live"]["state"] == "in_zone"
    assert res["counts"]["triggered_live"] == 1
    assert res["counts"]["small_mid"] >= 4
    assert by_sym["AJAXENGG"]["catalyst"] == "Order win ₹240 Cr (3.2% of mcap)"

    # SEBI compliance: zero advice words anywhere in rendered copy
    assert not ADVICE_RE.search(res["brief_text"])
    assert not ADVICE_RE.search(res["disclaimer"])
    for r in res["rows"]:
        for k in ("setup_label", "detail", "catalyst"):
            if r.get(k):
                assert not ADVICE_RE.search(str(r[k])), f"Advice word in {k}: {r[k]}"


def test_screener_parses_new_high_alpha_fields_and_examples():
    q = (
        "Market cap < 15000 AND Up down volume > 1.8 AND "
        "Delivery surge 5D > 1.4 AND Coil range 10D < 10 AND "
        "Listing sessions < 380 AND Sector flow score > 55"
    )
    ast, used = FQ.parse(q)
    assert ast is not None
    assert set(used) == {
        "market_cap", "up_dn_vol", "deliv_surge_5d",
        "coil_10d", "listing_sessions", "sector_flow_score",
    }
    # Every example in EXAMPLES must parse cleanly
    for ex in FQ.EXAMPLES:
        node, fields = FQ.parse(ex["query"])
        assert node is not None and fields, f"Failed to parse example {ex['name']}"
