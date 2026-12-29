"""
Regression tests for the December 2026 anti-hallucination & anti-downtrend fixes:
  1. Dhan post-midnight EOD bar recovery & bulk-quote pass-through.
  2. News headline mapping (`headline` -> `title`), crash/adverse URL-slug
     filtering, concall freshness, and catalyst rank-jump discipline.
  3. Live post-scan drawdown vetoes, forensic TRAP vetoes, lagging-sector
     vetoes, climax blow-off volume vetoes, and Stage-3 breakdown vetoes across
     select_picks, confluence, and select_tape_picks.
  4. Bar-date staleness (`price_asof` vs latest completed NSE session),
     420-day Nifty 200-DMA history, and broad-market 50-DMA breadth overlay.
  5. Query Screener sliver-equity / exceptional-writeback ROE & PE outlier
     suppression and active-price-first default ordering.
"""

import datetime as dt
import importlib.util
import os
import types

import numpy as np
import pandas as pd
import pytest

import fundamentals_query as Q
import ideas
import leaders
import tape_ideas

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load_real_dhan_source(tmp_path):
    spec = importlib.util.spec_from_file_location(
        "dhan_source_real", os.path.join(BACKEND_DIR, "dhan_source.py")
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod._PREV_FILE = str(tmp_path / "prev_close.json")
    return mod


# ── 1. Dhan post-midnight EOD bar recovery ──────────────────────────────────

def _base_df(last_day="2026-12-24", rows=5):
    end = pd.Timestamp(last_day)
    idx = pd.bdate_range(end=end, periods=rows)
    return pd.DataFrame({
        "Open": np.linspace(100.0, 104.0, len(idx)),
        "High": np.linspace(102.0, 106.0, len(idx)),
        "Low": np.linspace(99.0, 103.0, len(idx)),
        "Close": np.linspace(101.0, 105.0, len(idx)),
        "Volume": np.full(len(idx), 500_000.0),
    }, index=idx)


def test_dhan_append_today_recovers_missing_session_after_midnight_from_bulk_quotes(monkeypatch, tmp_path):
    dhan_mod = _load_real_dhan_source(tmp_path)
    # At 01:30 IST on Tuesday 29 Dec 2026, Dhan's historical endpoint still ends on
    # 24 Dec (or missed Monday 28 Dec). _append_today must recover Monday 28 Dec
    # under 2026-12-28 using the pre-fetched bulk quote without calling bulk_quotes().
    ist = dt.timezone(dt.timedelta(hours=5, minutes=30))
    now_0130 = dt.datetime(2026, 12, 29, 1, 30, tzinfo=ist)

    class FrozenDT(dt.datetime):
        @classmethod
        def now(cls, tz=None):
            return now_0130

    monkeypatch.setattr(dhan_mod, "dt", types.SimpleNamespace(
        datetime=FrozenDT, date=dt.date, timedelta=dt.timedelta, timezone=dt.timezone,
    ))
    monkeypatch.setattr(dhan_mod.market_calendar, "trading_day",
                        lambda d: d.weekday() < 5 and d != dt.date(2026, 12, 25))
    monkeypatch.setattr(dhan_mod, "bulk_quotes",
                        lambda *a, **k: pytest.fail("bulk quotes provided; bulk_quotes() must not be called"))

    df = _base_df("2026-12-24")
    bulk = {
        "ACME": {
            "open": 106.0, "high": 111.5, "low": 105.2, "ltp": 110.0,
            "volume": 820_000, "last_trade_time": "28/12/2026 15:29:54",
        }
    }
    out = dhan_mod._append_today("ACME", df, quotes=bulk)
    assert out.index[-1] == pd.Timestamp("2026-12-28")
    assert float(out.iloc[-1]["Close"]) == pytest.approx(110.0)
    assert float(out.iloc[-1]["Volume"]) == pytest.approx(820_000.0)
    assert "today_missing" not in out.attrs

    # Zero-volume or stale-date quotes must NEVER fabricate a settled session bar.
    bad_zero = {"ACME": dict(bulk["ACME"], volume=0)}
    assert dhan_mod._append_today("ACME", _base_df("2026-12-24"), quotes=bad_zero).index[-1] == pd.Timestamp("2026-12-24")
    bad_date = {"ACME": dict(bulk["ACME"], last_trade_time="24/12/2026 15:29:00")}
    assert dhan_mod._append_today("ACME", _base_df("2026-12-24"), quotes=bad_date).index[-1] == pd.Timestamp("2026-12-24")

    # Once 2026-12-28 is already in df, post-midnight / weekend runs make zero quote calls.
    df_up_to_date = _base_df("2026-12-28")
    assert len(dhan_mod._append_today("ACME", df_up_to_date)) == len(df_up_to_date)


# ── 2. News headline mapping, crash-slug rejection & catalyst rank guard ────

def test_news_index_reads_headline_and_filters_crash_slugs_and_weak_catalysts(monkeypatch):
    now_iso = dt.datetime.now(dt.timezone.utc).isoformat()
    fake_items = [
        {
            "symbols": ["CYIENTDLM"],
            "headline": "Cyient DLM shares have crashed over 35% in three sessions",
            "url": "https://www.livemint.com/market/cyient-dlm-shares-have-crashed-over-35-in-the-past-three-trading-sessions.html",
            "published": now_iso,
            "age_minutes": 30,
            "source": "Mint",
        },
        {
            "symbols": ["SLUGONLY"],
            # Even if an RSS item arrived with missing headline text, URL slug catches crash
            "headline": "",
            "url": "https://example.com/markets/slugonly-hits-lower-circuit-after-sebi-order.html",
            "published": now_iso,
            "age_minutes": 45,
            "source": "ET",
        },
        {
            "symbols": ["CLEANCO"],
            "headline": "CleanCo inaugurates new aerospace facility in Hyderabad",
            "url": "https://example.com/companies/cleanco-inaugurates-new-aerospace-facility.html",
            "published": now_iso,
            "age_minutes": 40,
            "source": "BS",
        },
    ]
    monkeypatch.setattr(ideas, "market_news", None)
    monkeypatch.setattr(ideas, "news_feed", types.SimpleNamespace(feed=lambda limit=200, max_age_hours=72: fake_items))
    monkeypatch.setattr(ideas, "wow_orders", None)
    monkeypatch.setattr(ideas, "concalls", None)

    by_sym, _mkt = ideas._news_index(72)
    assert by_sym["CYIENTDLM"][0]["title"] == "Cyient DLM shares have crashed over 35% in three sessions"
    assert "None" not in (by_sym["CYIENTDLM"][0]["title"] or "")

    # Crash story must NEVER produce a positive catalyst bundle, and MUST trigger crash veto
    assert ideas.catalysts("CYIENTDLM", by_sym["CYIENTDLM"], order=None) is None
    assert ideas._crash_news_reason(by_sym["CYIENTDLM"]) is not None
    assert ideas._crash_news_reason(by_sym["SLUGONLY"]) is not None

    # Clean press story maps title properly with 0.3 score (below CATALYST_REORDER_MIN = 0.5)
    clean_cat = ideas.catalysts("CLEANCO", by_sym["CLEANCO"], order=None)
    assert clean_cat is not None
    assert "CleanCo inaugurates new aerospace facility" in clean_cat["lines"][0]
    assert clean_cat["score"] == pytest.approx(0.3)
    assert clean_cat["score"] < ideas.CATALYST_REORDER_MIN


# ── 3. Anti-downtrend, climax, lagging-sector, live-crash & forensic vetoes ─

def _ranked_row(sym, key, rank, price=200.0, sector="Capital Goods",
                ext50=4.0, rsi=58.0, up_dn=1.35, b_vol=2.4, base_top=192.0,
                ret5d=3.0, ret1m=6.0, ret3m=14.0, ret12m=35.0, below52=6.0,
                fundamentals=None):
    return {
        "symbol": sym,
        "name": f"{sym} Ltd",
        "sector": sector,
        "price": price,
        "avg_turnover_cr": 25.0,
        "leader": {
            "recipe": leaders.RECIPE,
            "universe": 500,
            "lists": {key: {"rank": rank, "score": round(95.0 - rank, 1), "why": ["Passed gates"]}},
            "parts": {"leader": 82},
            "facts": {
                "sma50": round(price / (1.0 + ext50 / 100.0), 2),
                "sma200": round(price * 0.85, 2),
                "return_5d_pct": ret5d,
                "return_1m_pct": ret1m,
                "return_3m_pct": ret3m,
                "return_12m_pct": ret12m,
                "below_high_pct": below52,
                "volatility_pct": 28.0,
            },
            "technicals": {
                "above_50d": ext50 >= 0,
                "ext_50d_pct": ext50,
                "rsi": rsi,
                "up_down_volume": up_dn,
                "rel_volume": b_vol,
                "launch": [{
                    "sessions_ago": 0, "close": price, "rel_volume": b_vol,
                    "a": {"base": 40, "low": round(base_top * 0.88, 2), "top": base_top, "width_pct": 12.0},
                }],
            },
            "sector_flow": {"sector": sector, "rank": 2, "of": 12, "breadth_pct": 68, "month_pct": 4.2},
            "quarter": {"pat_yoy_pct": 24.0, "revenue_yoy_pct": 18.0},
            "fundamentals": fundamentals if fundamentals is not None else {
                "is_financial": False, "roce_pct": 24.0, "cfo_to_pat": 1.15,
                "debt_equity_x": 0.15, "f_score": 7, "pe": 26.0,
            },
        },
    }


def _stub_feeds(monkeypatch, outlook=None, news_idx=None, live_quotes=None, forensic_map=None):
    monkeypatch.setattr(ideas, "market_regime", lambda: {
        "benchmark": "Nifty 50", "close": 24500.0, "ma50": 24100.0, "ma200": 23200.0,
        "pct_vs_50dma": 1.66, "pct_vs_200dma": 5.60, "change_5d_pct": 0.8,
        "ok": True, "traffic_light": "green", "traffic_label": "Risk-On · Full Conviction",
        "sizing_note": "Trend healthy.", "label": "Index above 50-DMA.",
    })
    monkeypatch.setattr(ideas, "sector_outlook", lambda: outlook or {})
    monkeypatch.setattr(ideas, "_news_index", lambda hours: (news_idx or {}, []))
    monkeypatch.setattr(ideas, "_filing_for", lambda sym, hours, cats: None)
    monkeypatch.setattr(ideas, "_live_prices_for", lambda syms: live_quotes or {})
    monkeypatch.setattr(ideas, "_forensic_traps_for", lambda syms: forensic_map or {})
    monkeypatch.setattr(ideas, "_upcoming_results_index", lambda: {})
    monkeypatch.setattr(ideas, "_deals_index", lambda: {})
    monkeypatch.setattr(ideas, "_order_for", lambda sym: None)
    monkeypatch.setattr(ideas, "_policy_for", lambda sym: None)
    monkeypatch.setattr(ideas, "_concall_for", lambda sym: None)
    monkeypatch.setattr(ideas, "tracker", None)


def test_select_picks_vetoes_climax_distribution_live_crash_lagging_sector_and_traps(monkeypatch):
    now_iso = dt.datetime.now(dt.timezone.utc).isoformat()
    outlook = {
        "Media": {"sector": "Media", "index_name": "NIFTY MEDIA", "state": "Lagging",
                  "relative": {"3M": -9.5, "1M": -4.2}, "above_200dma_pct": 18},
        "Capital Goods": {"sector": "Capital Goods", "index_name": "NIFTY IND DEFENCE", "state": "Leading",
                          "relative": {"3M": 6.4, "1M": 2.1}, "above_200dma_pct": 74},
    }
    news_idx = {
        "CRASHNEWS": [{"title": "CrashNews shares plunge 20% to lower circuit", "url": "https://x/crash", "when": now_iso}],
        "PRESSONLY": [{"title": "PressOnly wins industry award", "url": "https://x/award", "when": now_iso}],
    }
    live_quotes = {
        "LIVEDUMP": 175.0,     # -12.5% below 200 scan close -> vetoed!
        "CLEAN1": 202.0,
        "PRESSONLY": 201.0,
    }
    forensic_map = {
        "TRAPCO": {"available": True, "verdict": "TRAP", "score": 28},
    }
    _stub_feeds(monkeypatch, outlook=outlook, news_idx=news_idx,
                live_quotes=live_quotes, forensic_map=forensic_map)

    rows = [
        _ranked_row("LIVEDUMP", "breakout", 1, price=200.0),
        _ranked_row("CLIMAX", "breakout", 2, b_vol=22.5),               # 22.5x climax spike
        _ranked_row("DISTRIB", "breakout", 3, up_dn=0.78),              # prior distribution < 0.90
        _ranked_row("LAGGINGSEC", "breakout", 4, sector="Media"),       # Lagging NSE sector
        _ranked_row("CRASHNEWS", "breakout", 5),                        # crash / lower-circuit news
        _ranked_row("TRAPCO", "breakout", 6),                           # statutory forensic TRAP
        _ranked_row("CLEAN1", "breakout", 7),                           # clean rank 7
        _ranked_row("PRESSONLY", "breakout", 8),                        # clean rank 8 + 0.3 press story
    ]
    payload = {
        "scanned_at": "29 Dec 2026, 16:10",
        "scanned_at_ist": "2026-12-29T16:10:00+05:30",
        "idea_dates": {r["symbol"]: "2026-12-29" for r in rows},
        "factor_universe": rows,
    }
    out = ideas.select_picks(payload, "breakout", limit=5)
    # Every toxic / climax / crashing candidate is filtered out; CLEAN1 stays ahead of PRESSONLY
    # because a lone 0.3 press story (< 0.5 CATALYST_REORDER_MIN) must never jump rank!
    assert [r["symbol"] for r in out["rows"]] == ["CLEAN1", "PRESSONLY"]
    assert out["rows"][0]["live_price"] == 202.0
    assert any("Filtered out by live downtrend / exhaustion guards" in n for n in out["selection_notes"])


def test_stage3_month_quick_long_and_confluence_vetoes(monkeypatch):
    _stub_feeds(monkeypatch, forensic_map={"TRAPBOTH": {"available": True, "verdict": "TRAP", "score": 22}})
    ideas._confluence_cache.update(key=None, at=0.0, value=None)

    month_broken = _ranked_row("LOTUSLIKE", "month", 1, ext50=-4.8, rsi=41.0)
    month_clean = _ranked_row("GOODMONTH", "month", 2, ext50=2.5, rsi=54.0)
    quick_knife = _ranked_row("FALLKNIFE", "quick", 1, ret12m=-8.0, ret1m=-15.0, below52=28.0)
    quick_clean = _ranked_row("GOODDIP", "quick", 2, ret12m=28.0, ret1m=-5.0, below52=9.0)
    long_unfiled = _ranked_row("UNFILED", "long", 1, fundamentals={
        "is_financial": False, "roce_pct": None, "cfo_to_pat": None, "debt_equity_x": 0.2, "f_score": 6, "pe": 22.0,
    })
    long_clean = _ranked_row("GOODLONG", "long", 2)

    # Multi-desk symbol with forensic TRAP must never appear in confluence()
    trap_multi = _ranked_row("TRAPBOTH", "month", 1)
    trap_multi["leader"]["lists"]["breakout"] = {"rank": 1, "score": 94.0, "why": ["Breakout"]}
    good_multi = _ranked_row("GOODBOTH", "month", 3)
    good_multi["leader"]["lists"]["breakout"] = {"rank": 2, "score": 92.0, "why": ["Breakout"]}

    all_rows = [month_broken, month_clean, quick_knife, quick_clean, long_unfiled, long_clean, trap_multi, good_multi]
    payload = {"scanned_at": "29 Dec 2026, 16:10", "factor_universe": all_rows}

    assert [r["symbol"] for r in ideas.select_picks(payload, "month", limit=5)["rows"]] == ["GOODMONTH", "GOODBOTH"]
    assert [r["symbol"] for r in ideas.select_picks(payload, "quick", limit=5)["rows"]] == ["GOODDIP"]
    assert [r["symbol"] for r in ideas.select_picks(payload, "long", limit=5)["rows"]] == ["GOODLONG"]

    conf = ideas.confluence(payload)
    conf_syms = [r["symbol"] for r in conf["rows"]]
    assert "GOODBOTH" in conf_syms
    assert "TRAPBOTH" not in conf_syms


# ── 4. Bar-date staleness, 420-day 200-DMA window & breadth regime overlay ──

def test_bar_staleness_flags_missed_completed_sessions_and_breadth_downgrades_green(monkeypatch):
    import idea_outcomes
    ist = dt.timezone(dt.timedelta(hours=5, minutes=30))
    # Tuesday 29 Dec 2026 afternoon: Monday 28 Dec and Tuesday 29 Dec are completed,
    # while scan payload's bars are stuck on 24 Dec 2026 (even though scan ran 3h ago!).
    monkeypatch.setattr(idea_outcomes.market, "now", lambda: dt.datetime(2026, 12, 29, 16, 0, tzinfo=ist))
    monkeypatch.setattr(idea_outcomes, "latest", lambda now: dt.date(2026, 12, 29))
    monkeypatch.setattr(idea_outcomes.market, "trading_day",
                        lambda d: d.weekday() < 5 and d != dt.date(2026, 12, 25))

    fresh_looking = {"days": 0, "hours": 3.0, "warn": False, "text": "Scanned 3h ago."}
    payload = {"scanned_at_ist": "2026-12-29T03:32:00+05:30"}
    stale = ideas._bar_staleness(fresh_looking, "2026-12-24", payload)
    assert stale["warn"] is True
    assert stale["sessions_behind"] == 2
    assert "24 Dec 2026" in stale["text"]

    # Breadth overlay: green Nifty with only 20% of universe > 50-DMA downgrades to red;
    # 35% downgrades to amber; 60% stays green.
    green = {"ok": True, "traffic_light": "green", "traffic_label": "Risk-On · Full Conviction"}
    make_cohort = lambda pct_above: [
        {"leader": {"technicals": {"above_50d": i < pct_above}}} for i in range(100)
    ]
    red_out = ideas._attach_breadth_regime(green, make_cohort(20))
    assert red_out["traffic_light"] == "red" and red_out["ok"] is False and red_out["breadth_50d_pct"] == 20.0
    amber_out = ideas._attach_breadth_regime(green, make_cohort(35))
    assert amber_out["traffic_light"] == "amber" and amber_out["breadth_50d_pct"] == 35.0
    green_out = ideas._attach_breadth_regime(green, make_cohort(60))
    assert green_out["traffic_light"] == "green" and green_out["breadth_50d_pct"] == 60.0

    # _index_frame() must request >= 400 calendar days from Dhan so 200-DMA has >= 200 bars.
    asked_days = []
    idx = pd.bdate_range("2025-11-01", periods=260)
    idx_df = pd.DataFrame({"Close": np.linspace(22000.0, 24500.0, len(idx))}, index=idx)
    monkeypatch.setattr(ideas, "dhan", types.SimpleNamespace(
        configured=lambda: True,
        daily_ohlcv=lambda sym, days=400: asked_days.append(days) or idx_df,
    ))
    ideas._regime_cache.update(day=None, value=None)
    reg = ideas.market_regime()
    assert asked_days and asked_days[0] >= 400
    assert reg["pct_vs_200dma"] is not None


# ── 5. Query Screener outlier & unpriced-row guardrails ─────────────────────

def test_screener_suppresses_sliver_equity_roe_mirage_and_sorts_priced_shares_first():
    import lens_metrics as LM

    # SUPREMEINF-like company: ₹4,000 Cr assets, ₹10 Cr sliver equity (<2% of assets),
    # operating loss (PBT before exceptional = -150 Cr) flipped to +200 Cr PAT by one-off writeback.
    inc = [{
        "symbol": "MIRAGE", "company": "Mirage Infra Ltd", "basis": "consolidated",
        "freq": "annual", "period_end": "2026-03-31", "months": 12,
        "revenue_cr": 120.0, "ebitda_cr": -20.0, "pbt_cr": 200.0,
        "pbt_before_exceptional_cr": -150.0, "finance_cost_cr": 80.0,
        "pat_cr": 200.0, "eps_basic": 40.0,
    }]
    bal = [{
        "symbol": "MIRAGE", "basis": "consolidated", "period_end": "2026-03-31",
        "total_assets_cr": 4000.0, "total_equity_cr": 10.0, "equity_to_owners_cr": 10.0,
        "current_assets_cr": 300.0, "current_liabilities_cr": 900.0,
        "total_borrowings_cr": 3100.0,
    }]
    comp = LM.Company("MIRAGE", inc, bal, [], today=dt.date(2026, 12, 29))
    row = Q.company_row(comp, {"prices": {"MIRAGE": 16.0}, "company": {"issued_shares": 5e7}},
                        today=dt.date(2026, 12, 29))
    assert row["roe"] is None
    assert row["pe"] is None

    # Default sort puts actively priced companies ahead of delisted/unpriced rows.
    sample = [
        {"symbol": "DELIST", "name": "Delisted Ltd", "price": None, "market_cap": None, "roe": 95.0},
        {"symbol": "PGHH", "name": "P&G Hygiene", "price": 6576.0, "market_cap": 21346.0, "roe": 82.0},
        {"symbol": "COLPAL", "name": "Colgate", "price": 1603.0, "market_cap": 43599.0, "roe": 78.0},
    ]
    res = Q.run_rows(sample, "ROE > 12")
    assert [r["symbol"] for r in res["results"]] == ["PGHH", "COLPAL", "DELIST"]


# ── 6. Small & Mid-Cap focus, pre-cutoff catalyst boost & GICS proxy exempt ─

def test_smid_cap_filter_gics_proxy_exempt_and_pre_cutoff_catalyst_boost(monkeypatch):
    outlook = {
        # Broad GICS proxy (proxy_note set) must NOT falsely veto a Chemicals /
        # Packaging small-cap whose own NSE industry money flow is healthy!
        "Basic Materials": {
            "sector": "Basic Materials", "index_name": "Nifty Metal", "state": "Lagging",
            "proxy_note": "Metal index used for materials; chemicals and cement are not in it.",
            "relative": {"3M": -6.0, "1M": -2.5}, "above_200dma_pct": 30,
        },
    }
    _stub_feeds(monkeypatch, outlook=outlook)
    orders_map = {
        "KSHLIKE": {"date": "2026-12-26", "value_cr": 1850.0, "pct_of_market_cap": 27.2,
                    "headline": "₹1,850 Cr order", "confident": True},
    }
    monkeypatch.setattr(ideas, "_order_for", lambda sym: orders_map.get(sym))

    # Ranks 1..5 are > ₹35,000 Cr mega-caps (or > ₹225 Cr/day unfiled-mcap heavyweights like MCX);
    # Rank 6 is a ₹4,500 Cr specialty chemical company in Basic Materials (with healthy NSE industry rank 3/12);
    # Rank 8 is KSHLIKE (₹7,900 Cr, +85% sales, +62% PAT, 27.2% MCap order win) — must jump to #1 even at limit=5!
    megacaps = [
        _ranked_row(f"MEGA{i}", "emerging", i, sector="Healthcare", fundamentals={
            "is_financial": False, "market_cap_cr": 60000.0 + i * 5000,
            "revenue_yoy_pct": 10.0, "pat_yoy_pct": 12.0, "roce_pct": 16.0,
            "cfo_to_pat": 1.0, "debt_equity_x": 0.1, "f_score": 6, "pe": 35.0,
        })
        for i in range(1, 5)
    ]
    unfiled_heavy = _ranked_row("MCXLIKE", "emerging", 5, sector="Financial Services", fundamentals={
        "is_financial": True, "market_cap_cr": None, "roe_pct": 18.0,
    })
    unfiled_heavy["avg_turnover_cr"] = 780.0

    chem_smid = _ranked_row("CHEMSMID", "emerging", 6, sector="Basic Materials", fundamentals={
        "is_financial": False, "market_cap_cr": 4500.0,
        "revenue_yoy_pct": 32.0, "pat_yoy_pct": 48.0, "roce_pct": 22.0,
        "cfo_to_pat": 1.1, "debt_equity_x": 0.2, "f_score": 7, "pe": 21.0,
    })
    ksh_smid = _ranked_row("KSHLIKE", "emerging", 8, sector="Industrials", fundamentals={
        "is_financial": False, "market_cap_cr": 7900.0,
        "revenue_yoy_pct": 85.0, "pat_yoy_pct": 62.0, "roce_pct": 19.0,
        "cfo_to_pat": 1.05, "debt_equity_x": 0.25, "f_score": 7, "pe": 24.0,
    })

    payload = {"scanned_at": "29 Dec 2026, 16:10", "factor_universe": megacaps + [unfiled_heavy, chem_smid, ksh_smid]}

    # 1. With max_mcap_cr=35000 (default home-page Small & Mid-Cap mode) and limit=5:
    # all mega-caps and MCXLIKE are excluded, CHEMSMID survives the GICS proxy, and KSHLIKE jumps to #1!
    smid_out = ideas.select(payload, horizon="emerging", limit=5, max_mcap_cr=35000)
    assert [r["symbol"] for r in smid_out["rows"]] == ["KSHLIKE", "CHEMSMID"]
    assert smid_out["rows"][0]["story"]["tag"] == "Order win"

    # 2. Even with max_mcap_cr=None (Large Caps included) and limit=5, pre-cutoff catalyst evaluation
    # lifts KSHLIKE (rank 8, 27.2% MCap order) into #1 instead of chopping at rank 5 before checking orders!
    all_out = ideas.select(payload, horizon="emerging", limit=5)
    assert all_out["rows"][0]["symbol"] == "KSHLIKE"
    assert len(all_out["rows"]) == 5

    # 3. Raw transcript notices and generic listicles never become card story badges.
    boilerplate_cat = {"concall": {"quarter": "Q2", "headline": "Transcript of the Analyst and Investor Call", "weight": None},
                       "news": [{"title": "Top 10 stocks to buy in 2027: brokerage target prices"}]}
    assert ideas._row_story(cat_bundle=boilerplate_cat) is None
    exp_story = ideas._row_story(transformation={"reason": "Commercial production", "detail": "Busbar plant commissioned", "confirmed": True})
    assert exp_story["tag"] == "Commercial production" and exp_story["tone"] == "gain"

