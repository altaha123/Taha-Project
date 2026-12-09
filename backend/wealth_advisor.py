"""
wealth_advisor.py — The Altaha Advisor Intelligence & Decision Engine.

Turns a wealth manager's client book from a passive ledger into an institutional
Morning Command Center built specifically for Indian RAs, RIAs, PMS desks & MFDs:

  1. ACTION RADAR (`build_radar`):
     Scores EVERY stock and mutual fund held across all clients by combining:
       · Altaha Multi-Factor Score (position_score + momentum/quality/value)
       · Real NSE XBRL Fundamentals (Revenue/PAT YoY growth, OPM, Debt/Equity)
       · SEBI Mutual Fund Institutional Ownership (how many MF schemes own it)
       · Live BSE/NSE Filings & Press (regulatory/pledge warnings vs order wins)
       · Sector Momentum vs Nifty
       · Client Portfolio Fit (concentration, stop/target, P&L, risk profile)
       · India 365-Day LTCG Tax Clock (exact ₹ saved by waiting for 12.5% LTCG)
       · AMFI Regular-vs-Direct MF Commission Leakage Detector (₹/yr & 10-yr drag)
     Assigns a transparent Conviction Score (0-100), clear Verdict
     (EXIT_REVIEW | TRIM_BOOK | SWITCH_DIRECT | TAX_WAIT | ADD_CONVICTION | CORE_HOLD),
     5-Factor Breakdown, plain-English "Why & What To Do" bullets, eligible clients
     who don't own winners yet, and a 1-click SEBI-safe WhatsApp research draft.

  2. STRESS TEST LAB (`stress_test`):
     Instant crash / rally / custom-sector shock simulation across the entire book
     showing exact ₹ impact, which clients breach their High-Water Mark (affecting
     manager fees!), and which holdings drive the biggest drawdown.

  3. CLIENT-WINNING PORTFOLIO MRI (`client_mri`):
     A+ to D Portfolio Diagnostic Audit (0-100) quantifying exact ₹ left on the
     table (Regular MF leakage + Tax-Loss Harvest + LTCG Tax Clock) — built to
     close new HNI prospects in a single meeting and print under the firm's logo.

  4. AI RESEARCH MEMO (`ai_research_memo`):
     Optional Claude-powered 4-bullet SEBI-safe client memo grounded strictly in
     the dossier's real numbers (with a crisp deterministic fallback when no key).

ZERO NEW DEPENDENCIES. Pure Python stdlib + modules already in backend/.
READ-ONLY: never modifies or deletes any customer data.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import os
import threading

import wealth as W
import wealth_mf as WMF

# India equity / equity-MF STCG (20%) vs LTCG (12.5%) rate differential
STCG_RATE = 0.20
LTCG_RATE = 0.125
LTCG_SPREAD = STCG_RATE - LTCG_RATE          # 7.5% tax saved by crossing 365 days
LTCG_WINDOW_DAYS = 60                        # flag profitable lots within 60 days of 1 year

# Typical Indian Regular vs Direct MF Total Expense Ratio (TER) commission drag
TER_DRAG_EQUITY = 0.0090                     # 0.90% / yr typical equity regular commission
TER_DRAG_HYBRID = 0.0075
TER_DRAG_DEBT = 0.0035

VERDICT_META = {
    "EXIT_REVIEW":    {"label": "Exit / Review Now",   "tone": "loss",    "rank": 0},
    "SWITCH_DIRECT":  {"label": "Switch to Direct MF", "tone": "warning", "rank": 1},
    "TRIM_BOOK":      {"label": "Trim / Book Profit",  "tone": "warning", "rank": 2},
    "TAX_WAIT":       {"label": "Hold for LTCG",       "tone": "info",    "rank": 3},
    "ADD_CONVICTION": {"label": "Accumulate / Roll Out", "tone": "gain",  "rank": 4},
    "CORE_HOLD":      {"label": "Core Hold",           "tone": "neutral", "rank": 5},
}

STRESS_PRESETS = {
    "crash_20": {
        "id": "crash_20",
        "name": "Sharp Market Correction",
        "subtitle": "Broad −20% equity sell-off & −14% equity MF drawdown",
        "equity_pct": -20.0, "mf_equity_pct": -14.0, "mf_debt_pct": 1.0,
        "sector_overrides": {"FMCG": -10.0, "Pharma": -11.0, "Utilities": -12.0, "Retail": -26.0, "Defence": -25.0},
    },
    "midcap_25": {
        "id": "midcap_25",
        "name": "Mid & Small-Cap Shakeout",
        "subtitle": "−25% high-beta / Mid & Small-Cap MFs, −9% defensive large caps",
        "equity_pct": -14.0, "mf_equity_pct": -18.0, "mf_debt_pct": 0.5,
        "sector_overrides": {"Defence": -26.0, "Capital goods": -24.0, "Retail": -24.0, "Mid Cap MF": -25.0,
                             "Small Cap MF": -28.0, "Banks": -9.0, "FMCG": -6.0, "IT": -10.0},
    },
    "it_banks_shock": {
        "id": "it_banks_shock",
        "name": "IT & Banking Drawdown",
        "subtitle": "Global recession + NIM compression: −22% IT, −16% Banks/NBFC",
        "equity_pct": -8.0, "mf_equity_pct": -11.0, "mf_debt_pct": 1.5,
        "sector_overrides": {"IT": -22.0, "Banks": -16.0, "NBFC": -19.0, "Pharma": 4.0, "FMCG": 2.0},
    },
    "rate_cut": {
        "id": "rate_cut",
        "name": "RBI Rate-Cut & Capex Rally",
        "subtitle": "+15% Banks/NBFC/Realty/Capital Goods & +10% Equity MFs",
        "equity_pct": 10.0, "mf_equity_pct": 10.0, "mf_debt_pct": 3.5,
        "sector_overrides": {"Banks": 15.0, "NBFC": 18.0, "Capital goods": 16.0, "Realty": 20.0, "Defence": 14.0},
    },
}

_r = W._r


def _num(v):
    return W._num(v)


def _clamp(v, lo=0.0, hi=100.0):
    return max(lo, min(hi, float(v)))


def long_term_from(buy) -> dt.date:
    """The first day a lot bought on `buy` is long-term for Indian tax.

    The law says held for MORE than twelve months, so the first anniversary
    itself is still short-term: bought 4 Dec 2025, long-term from 5 Dec 2026.
    A lot bought on 29 February completes its twelve months on 28 February."""
    d = buy if isinstance(buy, dt.date) else W._d(buy)
    try:
        anniversary = d.replace(year=d.year + 1)
    except ValueError:
        anniversary = d.replace(year=d.year + 1, day=28)
    return anniversary + dt.timedelta(days=1)


def is_long_term(buy, on) -> bool:
    return (on if isinstance(on, dt.date) else W._d(on)) >= long_term_from(buy)


def _ter_drag_for(category: str) -> float:
    c = (category or "").lower()
    if "debt" in c or "liquid" in c:
        return TER_DRAG_DEBT
    if "hybrid" in c:
        return TER_DRAG_HYBRID
    return TER_DRAG_EQUITY


def _compound_10y_leak(value: float, drag: float, gross_cagr: float = 0.12) -> float:
    """Extra 10-year terminal wealth retained by avoiding annual TER commission drag."""
    if value <= 0 or drag <= 0:
        return 0.0
    direct_end = value * ((1.0 + gross_cagr) ** 10)
    regular_end = value * ((1.0 + max(0.0, gross_cagr - drag)) ** 10)
    return round(max(0.0, direct_end - regular_end), 0)


# ---------------------------------------------------------------------------
# Live data collectors (graceful fallback when DB/caches are cold or in tests)
# ---------------------------------------------------------------------------

def gather_fundamentals(symbols: list[str]) -> dict:
    """Read cached NSE XBRL quarterly/balance-sheet fundamentals & profiles."""
    eq_syms = sorted({s for s in symbols or [] if s and not W.is_mf_symbol(s)})
    if not eq_syms:
        return {}
    out = {}
    try:
        import fundamentals_store as FS
        latest = FS.latest_for(eq_syms) or {}
        profs = FS.profiles_for(eq_syms) or {}
        for sym in eq_syms:
            lat = latest.get(sym) or {}
            q = lat.get("quarter") or {}
            bal = lat.get("balance") or {}
            prof = profs.get(sym) or {}
            item = {
                "period": q.get("label") or q.get("period_end"),
                "revenue_cr": _num(q.get("revenue_cr")),
                "pat_cr": _num(q.get("pat_cr")),
                "opm_pct": _num(q.get("opm_pct")),
                "net_margin_pct": _num(q.get("net_margin_pct")),
                "revenue_yoy_pct": _num(q.get("revenue_yoy_pct")),
                "pat_yoy_pct": _num(q.get("pat_yoy_pct")),
                "debt_equity_x": _num(bal.get("debt_equity_x")),
                "pe": _num(prof.get("trailing_pe") or prof.get("pe")),
                "roe_pct": _num(prof.get("roe_pct") or (prof.get("roe") * 100 if _num(prof.get("roe")) and abs(prof.get("roe")) < 2 else prof.get("roe"))),
                "mcap_cr": _num(prof.get("market_cap_cr")),
            }
            if any(v is not None for k, v in item.items() if k != "period"):
                out[sym] = item
    except Exception:
        pass
    return out


def gather_mf_ownership(symbols: list[str]) -> dict:
    """Count how many Indian Mutual Fund schemes hold each equity (smart-money signal)."""
    eq_syms = sorted({s for s in symbols or [] if s and not W.is_mf_symbol(s)})
    if not eq_syms:
        return {}
    out = {}
    try:
        import holdings_store as HS
        as_of = HS.latest_fund_month()
        if not as_of:
            return {}
        for sym in eq_syms[:60]:
            rows = HS.funds_holding(sym, as_of=as_of) or []
            if rows:
                out[sym] = {
                    "schemes": len(rows),
                    "amcs": len({r["amc_id"] for r in rows if r.get("amc_id")}),
                    "top_funds": [r["scheme"] for r in rows[:3] if r.get("scheme")],
                    "as_of": as_of,
                }
    except Exception:
        pass
    return out


def gather_price_action(symbols: list[str]) -> dict:
    """Batch Price Action Entry/Stop/Target timing + 18-bar mini-charts for every
    equity held across the advisor's client book (zero network calls)."""
    eq_syms = sorted({s for s in symbols or [] if s and not W.is_mf_symbol(s)})
    if not eq_syms:
        return {}
    try:
        import price_action as pa
        return pa.timing_for(eq_syms) or {}
    except Exception:
        return {}


# ---------------------------------------------------------------------------
# 1. Unified Stock & MF Action Radar
# ---------------------------------------------------------------------------

def build_radar(book: dict, scan_rows: list = None, filings: list = None, press: list = None,
                momentum: dict = None, fundamentals: dict = None, mf_ownership: dict = None,
                price_action: dict = None, on: str = None) -> dict:
    """Analyze every stock & mutual fund across the entire client book and return
    actionable Advisor Decision Dossiers, LTCG Tax Clocks, and Regular MF Leaks."""
    as_of_iso = on or book.get("as_of") or W.today().isoformat()
    as_of_d = W._d(as_of_iso)
    live_clients = [c for c in book.get("clients") or [] if c.get("status") != "closed"]
    aum = _num((book.get("totals") or {}).get("aum")) or 0.0

    # Index scan rows (Altaha multi-factor scores & metrics)
    scan_by = {}
    for r in scan_rows or []:
        sym = str(r.get("symbol") or "").upper()
        if sym:
            scan_by[sym] = r

    # Index sector momentum
    sec_mom = {}
    for m in (momentum or {}).get("sectors") or []:
        if m.get("sector"):
            sec_mom[m["sector"]] = {
                "1M": _num((m.get("returns") or {}).get("1M")),
                "rel_1M": _num((m.get("relative") or {}).get("1M")),
            }

    # Index recent material filings & press by symbol (last 14 days)
    filings_by = {}
    for f in filings or []:
        sym = str(f.get("symbol") or "").upper()
        if not sym:
            continue
        cat = str(f.get("category") or "Filing")
        imp = str(f.get("importance") or "low").lower()
        if cat in ("Trading window", "Compliance", "Other") and imp not in ("high", "critical"):
            continue
        filings_by.setdefault(sym, []).append({
            "kind": "filing", "category": cat, "importance": imp,
            "headline": str(f.get("headline") or "")[:180],
            "url": f.get("pdf") or f.get("url") or "",
            "at": f.get("at") or "",
        })
    for p in press or []:
        for raw_s in p.get("symbols") or []:
            sym = str(raw_s).upper()
            filings_by.setdefault(sym, []).append({
                "kind": "press", "category": str(p.get("source") or "Press"), "importance": "medium",
                "headline": str(p.get("headline") or p.get("title") or "")[:180],
                "url": p.get("url") or "",
                "at": p.get("when_iso") or p.get("published_at") or "",
            })

    # Index active recommendations by symbol
    recs_by = {}
    for r in book.get("recs") or []:
        if r.get("status") == "open":
            recs_by[str(r["symbol"]).upper()] = r

    # Group all holdings across live clients
    by_sym = {}
    client_mf_cats = {}  # client_id -> {category: [symbols]}
    for c in live_clients:
        cid = c["id"]
        for h in c.get("holdings") or []:
            sym = str(h["symbol"]).upper()
            is_mf = W.is_mf_symbol(sym) or h.get("asset_class") == "mf"
            if is_mf:
                cat = h.get("sector") or "Mutual Fund"
                client_mf_cats.setdefault(cid, {}).setdefault(cat, []).append(sym)
            entry = by_sym.setdefault(sym, {
                "symbol": sym, "is_mf": is_mf,
                "name": h.get("name") or sym,
                "sector": h.get("sector") or ("Mutual Fund" if is_mf else "Other"),
                "amc": h.get("amc"),
                "ltp": _num(h.get("ltp")),
                "change_pct": _num(h.get("change_pct")),
                "score": _num(h.get("score")),
                "total_value": 0.0, "total_cost": 0.0, "total_pnl": 0.0, "total_qty": 0.0,
                "holders": [], "max_weight": 0.0,
            })
            val = _num(h.get("value")) or 0.0
            cost = _num(h.get("cost")) or 0.0
            pnl = _num(h.get("pnl")) or 0.0
            wt = _num(h.get("weight")) or 0.0
            entry["total_value"] += val
            entry["total_cost"] += cost
            entry["total_pnl"] += pnl
            entry["total_qty"] += _num(h.get("qty")) or 0.0
            if wt > entry["max_weight"]:
                entry["max_weight"] = wt
            if not entry["ltp"] and _num(h.get("ltp")):
                entry["ltp"] = _num(h.get("ltp"))
            if entry["score"] is None and _num(h.get("score")) is not None:
                entry["score"] = _num(h.get("score"))

            # Inspect FIFO lots for India 365-Day LTCG Tax Clock. The 20% /
            # 12.5% clock is the rule for shares and equity funds only: a debt,
            # liquid, gold or overseas fund gets no clock and no STCG/LTCG label.
            equity_taxed = (not is_mf) or WMF.is_equity_taxed(sym, h.get("sector"), h.get("name"))
            ltcg_soon = None
            all_long = True
            for lot in h.get("lots") or []:
                lt_from = long_term_from(lot["date"])
                days_to_lt = (lt_from - as_of_d).days
                if days_to_lt > 0:
                    all_long = False
                ltp_v = _num(h.get("ltp"))
                if equity_taxed and 1 <= days_to_lt <= LTCG_WINDOW_DAYS and ltp_v and lot.get("price"):
                    lot_gain = (ltp_v - float(lot["price"])) * float(lot["qty"])
                    if lot_gain > 2000.0:
                        unlock_date = lt_from.isoformat()
                        tax_save = round(lot_gain * LTCG_SPREAD, 0)
                        if ltcg_soon is None or days_to_lt < ltcg_soon["days_left"]:
                            ltcg_soon = {
                                "days_left": days_to_lt, "unlock_date": unlock_date,
                                "qty": _r(lot["qty"], 4), "gain": _r(lot_gain, 0),
                                "tax_saved": tax_save, "buy_date": lot["date"],
                            }

            entry["holders"].append({
                "client_id": cid, "name": c["name"], "color": c.get("color") or "gold",
                "risk": c.get("risk") or "moderate", "phone": c.get("phone") or "",
                "qty": _r(h.get("qty"), 4), "avg": _r(h.get("avg"), 2),
                "value": _r(val, 2), "pnl": _r(pnl, 2), "pnl_pct": _r(h.get("pnl_pct"), 1),
                "weight": _r(wt, 1), "all_long": all_long, "ltcg_soon": ltcg_soon,
                "equity_taxed": equity_taxed,
            })

    all_syms = sorted(by_sym.keys())
    if fundamentals is None:
        fundamentals = gather_fundamentals(all_syms)
    if mf_ownership is None:
        mf_ownership = gather_mf_ownership(all_syms)
    if price_action is None:
        price_action = gather_price_action(all_syms)

    # Build Decision Dossiers
    dossiers = []
    tax_clocks = []
    mf_leaks = []

    for sym, e in by_sym.items():
        e["holders"].sort(key=lambda x: -x["value"])
        pnl_pct = (100.0 * e["total_pnl"] / e["total_cost"]) if e["total_cost"] > 1 else 0.0
        book_wt = (100.0 * e["total_value"] / aum) if aum > 0 else 0.0
        holder_ids = {h["client_id"] for h in e["holders"]}

        # Collect LTCG Tax Clocks for this symbol
        sym_clocks = []
        for h in e["holders"]:
            if h["ltcg_soon"]:
                clk = dict(h["ltcg_soon"], symbol=sym, name=e["name"], asset_class="mf" if e["is_mf"] else "equity",
                           client_id=h["client_id"], client_name=h["name"], client_color=h["color"])
                sym_clocks.append(clk)
                tax_clocks.append(clk)

        # Eligible non-holders with idle cash (> ₹25k) for roll-out suggestions
        eligible_non = []
        for c in live_clients:
            if c["id"] in holder_ids:
                continue
            cash = _num(c.get("cash")) or 0.0
            if cash >= 25000.0:
                eligible_non.append({
                    "client_id": c["id"], "name": c["name"], "color": c.get("color") or "gold",
                    "risk": c.get("risk") or "moderate", "cash": _r(cash, 0),
                })
        eligible_non.sort(key=lambda x: -x["cash"])

        if e["is_mf"]:
            d = _analyze_mf(e, book_wt, pnl_pct, sym_clocks, eligible_non, client_mf_cats, mf_leaks)
        else:
            d = _analyze_equity(
                e, book_wt, pnl_pct, sym_clocks, eligible_non,
                scan_by.get(sym) or {},
                fundamentals.get(sym) or {},
                mf_ownership.get(sym) or {},
                filings_by.get(sym) or [],
                sec_mom.get(e["sector"]) or {},
                recs_by.get(sym),
                price_action.get(sym),
            )
        dossiers.append(d)

    # Sort by action urgency first, then rupee exposure
    dossiers.sort(key=lambda d: (VERDICT_META[d["verdict"]]["rank"], -d["total_value"]))
    tax_clocks.sort(key=lambda x: (x["days_left"], -x["tax_saved"]))
    mf_leaks.sort(key=lambda x: -x["annual_saving"])

    counts = {k: 0 for k in VERDICT_META}
    value_by = {k: 0.0 for k in VERDICT_META}
    for d in dossiers:
        counts[d["verdict"]] += 1
        value_by[d["verdict"]] = round(value_by[d["verdict"]] + d["total_value"], 2)

    tot_harvest = sum(_num((c.get("tax") or {}).get("harvest_saving")) or 0.0 for c in live_clients)
    tot_ltcg_save = sum(x["tax_saved"] for x in tax_clocks)
    tot_mf_annual = sum(x["annual_saving"] for x in mf_leaks)
    tot_mf_10y = sum(x["ten_year_saving"] for x in mf_leaks)

    # Top 3 immediate morning decisions for Overview command strip
    priority = [d for d in dossiers if d["verdict"] != "CORE_HOLD"][:4]
    if not priority:
        priority = dossiers[:3]

    pa_exit_n = sum(1 for d in dossiers if (d.get("price_action") or {}).get("state") == "exit_warn")
    pa_buy_n = sum(1 for d in dossiers if (d.get("price_action") or {}).get("state") in ("enter_now", "watch_trigger", "near_support"))
    pa_charted_n = sum(1 for d in dossiers if (d.get("price_action") or {}).get("available"))

    return {
        "as_of": as_of_iso,
        "summary": {
            "total_securities": len(dossiers),
            "equities": sum(1 for d in dossiers if d["asset_class"] == "equity"),
            "mfs": sum(1 for d in dossiers if d["asset_class"] == "mf"),
            "action_needed": sum(counts[k] for k in ("EXIT_REVIEW", "SWITCH_DIRECT", "TRIM_BOOK", "TAX_WAIT")),
            "counts": counts,
            "value_by_verdict": value_by,
            "ltcg_tax_saving": round(tot_ltcg_save, 0),
            "harvest_tax_saving": round(tot_harvest, 0),
            "mf_annual_saving": round(tot_mf_annual, 0),
            "mf_ten_year_saving": round(tot_mf_10y, 0),
            "total_savings_spotted": round(tot_ltcg_save + tot_harvest + tot_mf_annual, 0),
            "chart_signals": {"exit_warnings": pa_exit_n, "buy_zones": pa_buy_n, "charted": pa_charted_n},
        },
        "priority": priority,
        "dossiers": dossiers,
        "tax_clocks": tax_clocks,
        "mf_leaks": mf_leaks,
        "stress_presets": list(STRESS_PRESETS.values()),
        "note": ("Decision support built from Altaha Multi-Factor scores, NSE XBRL filings, AMFI NAVs "
                 "and your clients' live FIFO ledgers. Review every signal before advising clients."),
    }


def _analyze_equity(e, book_wt, pnl_pct, sym_clocks, eligible_non, scan, fund, mf_own, news_list, smom, rec, pa_timing=None):
    sym = e["symbol"]
    score = _num(scan.get("position_score"))
    if score is None:
        score = e["score"]
    rev_yoy = fund.get("revenue_yoy_pct")
    pat_yoy = fund.get("pat_yoy_pct")
    opm = fund.get("opm_pct")
    de = fund.get("debt_equity_x")
    pe = fund.get("pe")
    roe = fund.get("roe_pct")
    sec_1m = smom.get("1M")
    rel_1m = smom.get("rel_1M")

    # 1. Five transparent pillar scores (0-100)
    p_score = _clamp(score if score is not None else 55.0)
    # Fundamentals pillar
    f_pts = 55.0
    if rev_yoy is not None:
        f_pts += 12 if rev_yoy >= 15 else (6 if rev_yoy >= 5 else (-10 if rev_yoy < -5 else 0))
    if pat_yoy is not None:
        f_pts += 15 if pat_yoy >= 20 else (7 if pat_yoy >= 5 else (-14 if pat_yoy < -10 else 0))
    if opm is not None:
        f_pts += 8 if opm >= 18 else (-6 if opm < 6 else 0)
    if de is not None:
        f_pts += 6 if de <= 0.4 else (-10 if de > 1.5 else 0)
    if roe is not None:
        f_pts += 8 if roe >= 16 else (-6 if roe < 8 else 0)
    p_fund = _clamp(f_pts)

    # Portfolio Fit pillar (penalize single-client overconcentration > 20%)
    p_fit = _clamp(88.0 - max(0.0, e["max_weight"] - 16.0) * 3.0)

    # News & Smart Money pillar
    bad_cats = {"Regulatory action", "Pledge"}
    good_cats = {"Order win", "Results", "Buyback", "Capacity / capex"}
    has_bad_news = any(n["category"] in bad_cats for n in news_list)
    has_good_news = any(n["category"] in good_cats and n["importance"] in ("high", "critical") for n in news_list)
    n_pts = 58.0
    if has_bad_news:
        n_pts -= 32.0
    if has_good_news:
        n_pts += 18.0
    if mf_own.get("schemes", 0) >= 15:
        n_pts += 14.0
    elif mf_own.get("schemes", 0) >= 5:
        n_pts += 7.0
    if rel_1m is not None:
        n_pts += 8.0 if rel_1m > 1.5 else (-8.0 if rel_1m < -2.0 else 0.0)
    p_news = _clamp(n_pts)

    # Tax Timing pillar
    p_tax = 92.0 if sym_clocks else (78.0 if all(h["all_long"] for h in e["holders"]) else 60.0)

    conviction = round(0.38 * p_score + 0.24 * p_fund + 0.16 * p_fit + 0.14 * p_news + 0.08 * p_tax)

    # 2. Action Verdict + Plain-English Advisor Reasoning
    reasons = []
    stop_hit = bool(rec and rec.get("state") == "stop")
    target_hit = bool(rec and rec.get("state") == "target")
    overweight_clients = [h for h in e["holders"] if h["weight"] >= 22.0]

    verdict = "CORE_HOLD"
    action_headline = "Stay invested — thesis and portfolio weight are balanced."

    if stop_hit or has_bad_news or (score is not None and score < 42) or (pnl_pct <= -15 and (score is None or score < 55)):
        verdict = "EXIT_REVIEW"
        if stop_hit:
            reasons.append(f"Breached your open stop-loss of {W._inr(rec['stop'])} (currently {W._inr(e['ltp'])}).")
        if has_bad_news:
            bad_h = next(n for n in news_list if n["category"] in bad_cats)
            reasons.append(f"Red-flag disclosure: {bad_h['category']} — \"{bad_h['headline'][:95]}\".")
        if score is not None and score < 42:
            reasons.append(f"Weak Altaha Score ({score:.0f}/100) signals fading momentum and relative underperformance.")
        if pnl_pct <= -12:
            reasons.append(f"Book is down {pnl_pct:.1f}% ({W._inr(e['total_pnl'])}) across {len(e['holders'])} client(s) — check if capital is better deployed elsewhere or tax-harvested before 31 Mar.")
        action_headline = f"Review immediately for exit or tax-loss harvest across {len(e['holders'])} client(s)."
    elif target_hit or overweight_clients or (pnl_pct >= 45 and (score is None or score < 68)):
        verdict = "TRIM_BOOK"
        if target_hit:
            reasons.append(f"Hit your call target of {W._inr(rec['target'])} — consider locking partial gains.")
        if overweight_clients:
            top_ow = overweight_clients[0]
            reasons.append(f"Concentration alert: {sym} is {top_ow['weight']:.1f}% of {top_ow['name']}'s portfolio (recommended single-stock cap ≤ 20%).")
        if pnl_pct >= 45:
            reasons.append(f"Strong run-up (+{pnl_pct:.1f}%). Trimming 20-30% de-risks the book while letting winners ride.")
        if sym_clocks:
            c0 = sym_clocks[0]
            reasons.append(f"Tax tip: wait {c0['days_left']} days ({c0['unlock_date']}) for {c0['client_name']}'s lot to turn LTCG and save {W._inr(c0['tax_saved'])} in tax!")
        action_headline = f"Trim overweight position or book partial profits ({W._inr(e['total_value'])} held)."
    elif sym_clocks:
        verdict = "TAX_WAIT"
        c0 = sym_clocks[0]
        reasons.append(f"LTCG Tax Clock: {c0['client_name']}'s {c0['qty']:g} shares turn long-term in {c0['days_left']} days (on {c0['unlock_date']}).")
        reasons.append(f"Selling on or after {c0['unlock_date']} drops tax from 20% STCG to 12.5% LTCG — saving ~{W._inr(c0['tax_saved'])} legally.")
        action_headline = f"Hold {c0['days_left']} more days to unlock 12.5% LTCG and save {W._inr(c0['tax_saved'])}."
    elif (score is not None and score >= 68) or (has_good_news and pnl_pct >= 0):
        verdict = "ADD_CONVICTION"
        if score is not None:
            reasons.append(f"High Altaha Conviction Score ({score:.0f}/100) showing strong trend & peer leadership.")
        if has_good_news:
            gh = next(n for n in news_list if n["category"] in good_cats)
            reasons.append(f"Fresh catalyst ({gh['category']}): \"{gh['headline'][:95]}\".")
        if eligible_non:
            tot_idle = sum(x["cash"] for x in eligible_non)
            reasons.append(f"Roll-out opportunity: {len(eligible_non)} client(s) don't own {sym} yet and hold {W._inr(tot_idle)} idle cash.")
        action_headline = (f"High-conviction winner — consider rolling out to {len(eligible_non)} uninvested client(s)."
                           if eligible_non else f"Strong compounder ({score:.0f}/100) — accumulate on dips.")
    else:
        if score is not None:
            reasons.append(f"Balanced Altaha Score ({score:.0f}/100) with no concentration or disclosure red flags.")
        reasons.append(f"Held across {len(e['holders'])} client(s) ({book_wt:.1f}% of book, {pnl_pct:+.1f}% overall return).")

    # Add real fundamental & smart-money highlights
    if rev_yoy is not None or pat_yoy is not None:
        parts = []
        if rev_yoy is not None:
            parts.append(f"Revenue {rev_yoy:+.1f}% YoY")
        if pat_yoy is not None:
            parts.append(f"PAT {pat_yoy:+.1f}% YoY")
        if opm is not None:
            parts.append(f"OPM {opm:.1f}%")
        if de is not None:
            parts.append(f"D/E {de:.2f}x")
        reasons.append("Latest NSE XBRL results: " + " · ".join(parts) + ".")
    if mf_own.get("schemes"):
        reasons.append(f"Institutional backing: held by {mf_own['schemes']} Indian Mutual Fund schemes across {mf_own['amcs']} AMCs.")
    if sec_1m is not None:
        reasons.append(f"Sector pulse ({e['sector']}): {sec_1m:+.1f}% over 1M" + (f" ({rel_1m:+.1f}% vs Nifty)." if rel_1m is not None else "."))
    if pa_timing and pa_timing.get("available") and pa_timing.get("summary"):
        reasons.append("Chart timing: " + pa_timing["summary"])

    meta = VERDICT_META[verdict]
    wa = _draft_whatsapp(sym, e["name"], False, meta["label"], action_headline, reasons[:4])
    return {
        "symbol": sym, "name": e["name"], "asset_class": "equity", "sector": e["sector"],
        "ltp": _r(e["ltp"], 2), "change_pct": _r(e["change_pct"], 2),
        "altaha_score": _r(score, 1) if score is not None else None,
        "conviction": conviction,
        "verdict": verdict, "verdict_label": meta["label"], "tone": meta["tone"],
        "action_headline": action_headline,
        "reasons": reasons[:6],
        "factors": [
            {"label": "Altaha Score", "value": round(p_score)},
            {"label": "Fundamentals", "value": round(p_fund)},
            {"label": "Portfolio Fit", "value": round(p_fit)},
            {"label": "News & MFs", "value": round(p_news)},
            {"label": "Tax Timing", "value": round(p_tax)},
        ],
        "fundamentals": fund,
        "mf_ownership": mf_own,
        "price_action": pa_timing,
        "news": news_list[:4],
        "total_value": _r(e["total_value"], 2),
        "total_pnl": _r(e["total_pnl"], 2),
        "pnl_pct": _r(pnl_pct, 1),
        "book_weight": _r(book_wt, 1),
        "max_client_weight": _r(e["max_weight"], 1),
        "holders": e["holders"],
        "eligible_non_holders": eligible_non[:6],
        "tax_clocks": sym_clocks,
        "whatsapp": wa,
    }


def _analyze_mf(e, book_wt, pnl_pct, sym_clocks, eligible_non, client_mf_cats, mf_leaks):
    sym = e["symbol"]
    nm = e["name"] or sym
    cat = e["sector"] or "Mutual Fund"
    # Direct, Regular, or not known. A fund AMFI has no name for (the holding
    # then shows as its bare MF:<code>) is not known: it must not be praised
    # as a clean Direct plan, nor charged with a Regular plan's commission.
    plan = WMF.plan_kind(sym, "" if nm == sym else nm)
    is_reg = plan == "Regular"
    equity_taxed = all(h.get("equity_taxed", True) for h in e["holders"])
    direct_twin = WMF.find_direct_counterpart(sym, nm) if is_reg else None
    drag = _ter_drag_for(cat) if is_reg else 0.0
    annual_save = round(e["total_value"] * drag, 0) if is_reg else 0.0
    ten_yr_save = _compound_10y_leak(e["total_value"], drag) if is_reg else 0.0

    # Detect category overlap (client holding 2+ MFs in the same category)
    overlap_clients = []
    risk_mismatch = []
    for h in e["holders"]:
        same_cat = (client_mf_cats.get(h["client_id"]) or {}).get(cat) or []
        if len(same_cat) >= 2:
            overlap_clients.append(h["name"])
        if h["risk"] == "conservative" and ("small cap" in cat.lower() or "mid cap" in cat.lower()) and h["weight"] >= 20:
            risk_mismatch.append(f"{h['name']} (Conservative) has {h['weight']:.0f}% in {cat}")

    reasons = []
    verdict = "CORE_HOLD"
    action_headline = ("Clean Direct-plan Mutual Fund — core compounding allocation." if plan == "Direct"
                       else "Mutual fund holding — plan type (Direct or Regular) not confirmed.")

    if is_reg and annual_save >= 500:
        verdict = "SWITCH_DIRECT"
        reasons.append(f"Regular Plan commission drag (~{drag*100:.2f}%/yr) is quietly costing clients ~{W._inr(annual_save)}/year (~{W._inr(ten_yr_save)} over 10 years at 12% CAGR).")
        if direct_twin:
            reasons.append(f"Exact Direct counterpart found: {direct_twin['name']} ({direct_twin['symbol']} · NAV {W._inr(direct_twin['nav'])}).")
        long_ready = [h["name"] for h in e["holders"] if h["all_long"]]
        if not equity_taxed:
            reasons.append("A switch is a sale for tax: check the exit load and the tax on the gain first (this fund is not taxed like shares); route all future SIPs to Direct immediately.")
        elif long_ready:
            reasons.append(f"Zero exit load & LTCG-eligible right now for: {', '.join(long_ready[:3])}.")
        else:
            reasons.append("Check 12-month exit-load / STCG window before switching units; route all future SIPs to Direct immediately.")
        action_headline = f"Switch Regular → Direct Plan to save ~{W._inr(annual_save)}/yr ({W._inr(ten_yr_save)} over 10 yrs)."
        mf_leaks.append({
            "symbol": sym, "name": nm, "amc": e.get("amc") or "Mutual Fund", "category": cat,
            "total_value": _r(e["total_value"], 2), "drag_pct": round(drag * 100, 2),
            "annual_saving": annual_save, "ten_year_saving": ten_yr_save,
            "direct_symbol": direct_twin["symbol"] if direct_twin else "",
            "direct_name": direct_twin["name"] if direct_twin else "",
            "clients": [{"id": h["client_id"], "name": h["name"], "value": h["value"], "all_long": h["all_long"]} for h in e["holders"]],
        })
    elif sym_clocks:
        verdict = "TAX_WAIT"
        c0 = sym_clocks[0]
        reasons.append(f"LTCG Tax Clock: {c0['client_name']}'s units turn long-term in {c0['days_left']} days (on {c0['unlock_date']}), saving ~{W._inr(c0['tax_saved'])} in tax.")
        action_headline = f"Wait {c0['days_left']} days before redeeming to lock 12.5% LTCG."
    elif risk_mismatch:
        verdict = "TRIM_BOOK"
        reasons.append("Risk-profile mismatch: " + "; ".join(risk_mismatch[:2]) + ".")
        action_headline = "Review MF allocation against client's stated risk profile."
    else:
        if plan == "Direct":
            reasons.append(f"Direct Plan ({cat}) — zero distributor trail commission drag.")
        else:
            reasons.append("AMFI's feed does not say whether this is a Direct or a Regular plan — check the "
                           "statement before assuming there is no commission drag.")
        reasons.append(f"Held by {len(e['holders'])} client(s) ({book_wt:.1f}% of book, {pnl_pct:+.1f}% gain).")
        if plan == "Direct" and eligible_non and pnl_pct >= 8:
            verdict = "ADD_CONVICTION"
            reasons.append(f"{len(eligible_non)} client(s) have idle cash and could use this core {cat} anchor.")
            action_headline = f"Strong Direct-plan core fund — consider for {len(eligible_non)} uninvested client(s)."

    if overlap_clients:
        reasons.append(f"Category overlap notice: {', '.join(overlap_clients[:3])} hold 2+ funds in {cat} — consider consolidating.")

    p_cost = 25 if is_reg else (95 if plan == "Direct" else 60)
    p_fit = 55 if (risk_mismatch or overlap_clients) else 86
    p_perf = _clamp(60 + pnl_pct * 1.1)
    p_tax = 92 if sym_clocks else (82 if all(h["all_long"] for h in e["holders"]) else 62)
    conviction = round(0.35 * p_cost + 0.25 * p_fit + 0.25 * p_perf + 0.15 * p_tax)

    meta = VERDICT_META[verdict]
    wa = _draft_whatsapp(sym, nm, True, meta["label"], action_headline, reasons[:3])
    return {
        "symbol": sym, "name": nm, "asset_class": "mf", "sector": cat, "amc": e.get("amc") or "Mutual Fund",
        "plan_type": plan or "Unknown",
        "direct_counterpart": direct_twin,
        "annual_commission_drag": annual_save,
        "ten_year_commission_drag": ten_yr_save,
        "ltp": _r(e["ltp"], 2), "change_pct": _r(e["change_pct"], 2),
        "altaha_score": None,
        "conviction": conviction,
        "verdict": verdict, "verdict_label": meta["label"], "tone": meta["tone"],
        "action_headline": action_headline,
        "reasons": reasons[:5],
        "factors": [
            {"label": "Cost Efficiency", "value": round(p_cost)},
            {"label": "Return Track", "value": round(p_perf)},
            {"label": "Portfolio Fit", "value": round(p_fit)},
            {"label": "Tax Timing", "value": round(p_tax)},
        ],
        "fundamentals": {}, "mf_ownership": {}, "news": [],
        "total_value": _r(e["total_value"], 2),
        "total_pnl": _r(e["total_pnl"], 2),
        "pnl_pct": _r(pnl_pct, 1),
        "book_weight": _r(book_wt, 1),
        "max_client_weight": _r(e["max_weight"], 1),
        "holders": e["holders"],
        "eligible_non_holders": eligible_non[:6],
        "tax_clocks": sym_clocks,
        "whatsapp": wa,
    }


def _draft_whatsapp(sym, name, is_mf, verdict_label, headline, bullets):
    title = name if is_mf else f"{sym} ({name})" if (name and name != sym) else sym
    lines = [f"*Portfolio Review Note: {title}*", f"Status: *{verdict_label}*", "", headline]
    for b in bullets:
        lines.append(f"• {b}")
    lines.append("\nPlease reply if you'd like to discuss or proceed. (Investments are subject to market risks.)")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 2. Portfolio Stress Test Lab (Crash / Rally / Custom Sector Shocks)
# ---------------------------------------------------------------------------

def stress_test(book: dict, preset_id: str = "crash_20", custom_shocks: dict = None,
                client_id: int = None) -> dict:
    """Simulate a market crash, rally, or custom sector shock across the book
    and compute exact rupee drawdown + High-Water Mark fee impact."""
    preset = STRESS_PRESETS.get(preset_id) or STRESS_PRESETS["crash_20"]
    overrides = dict(preset.get("sector_overrides") or {})
    if isinstance(custom_shocks, dict):
        for sec, val in custom_shocks.items():
            v = _num(val)
            if v is not None:
                overrides[str(sec)] = max(-50.0, min(50.0, v))

    live = [c for c in book.get("clients") or [] if c.get("status") != "closed"]
    if client_id is not None:
        live = [c for c in live if int(c["id"]) == int(client_id)]

    before_aum = after_aum = 0.0
    before_fee = after_fee = 0.0
    hwm_breaches = 0
    client_rows = []

    for c in live:
        val_now = _num(c.get("value")) or 0.0
        cash = _num(c.get("cash")) or 0.0
        delta_mv = 0.0
        worst_h = None

        for h in c.get("holdings") or []:
            hv = _num(h.get("value")) or 0.0
            sec = h.get("sector") or "Other"
            is_mf = W.is_mf_symbol(h["symbol"]) or h.get("asset_class") == "mf"
            if sec in overrides:
                shock = overrides[sec]
            elif is_mf:
                shock = preset["mf_debt_pct"] if "debt" in sec.lower() or "liquid" in sec.lower() else preset["mf_equity_pct"]
            else:
                shock = preset["equity_pct"]
            dh = hv * shock / 100.0
            delta_mv += dh
            if worst_h is None or dh < worst_h["delta"]:
                worst_h = {"symbol": h["symbol"], "name": h.get("name") or h["symbol"], "delta": round(dh, 0), "shock_pct": shock}

        val_after = max(0.0, val_now + delta_mv)
        pct_chg = (100.0 * delta_mv / val_now) if val_now > 1 else 0.0

        # Re-run exact fee_math under stressed portfolio value!
        fee_now = _num((c.get("fee") or {}).get("total")) or 0.0
        w = (c.get("fee") or {}).get("whatif") or {}
        if w and c.get("terms"):
            mm = W.fee_math(c["terms"], (w.get("level") or 0) + delta_mv, w.get("base") or 0,
                            w.get("capital_days") or 0, w.get("days") or 0)
            fee_after = mm["total"]
            drops_below_hwm = bool((c["terms"].get("share_pct") or 0) > 0 and ((w.get("level") or 0) + delta_mv) < (w.get("base") or 0))
        else:
            fee_after = fee_now
            drops_below_hwm = False
        if drops_below_hwm:
            hwm_breaches += 1

        before_aum += val_now
        after_aum += val_after
        before_fee += fee_now
        after_fee += fee_after

        client_rows.append({
            "client_id": c["id"], "name": c["name"], "color": c.get("color") or "gold",
            "risk": c.get("risk") or "moderate",
            "before": _r(val_now, 0), "after": _r(val_after, 0),
            "delta": _r(delta_mv, 0), "delta_pct": _r(pct_chg, 1),
            "cash_buffer_pct": _r(100.0 * max(cash, 0.0) / val_now, 1) if val_now > 1 else 0.0,
            "fee_before": _r(fee_now, 0), "fee_after": _r(fee_after, 0),
            "fee_delta": _r(fee_after - fee_now, 0),
            "drops_below_hwm": drops_below_hwm,
            "biggest_driver": worst_h,
        })

    client_rows.sort(key=lambda x: x["delta"])
    delta_aum = after_aum - before_aum
    return {
        "scenario": {"id": preset["id"], "name": preset["name"], "subtitle": preset["subtitle"], "overrides": overrides},
        "summary": {
            "before_aum": _r(before_aum, 0), "after_aum": _r(after_aum, 0),
            "delta_aum": _r(delta_aum, 0),
            "delta_pct": _r(100.0 * delta_aum / before_aum, 1) if before_aum > 1 else 0.0,
            "before_fee": _r(before_fee, 0), "after_fee": _r(after_fee, 0),
            "fee_at_risk": _r(after_fee - before_fee, 0),
            "hwm_breaches": hwm_breaches,
            "clients": len(client_rows),
        },
        "clients": client_rows,
        "sectors": [s["sector"] for s in (book.get("sectors") or []) if s["sector"] != "Cash"][:12],
    }


# ---------------------------------------------------------------------------
# 3. Client-Winning Portfolio MRI / Prospect Diagnostic Audit
# ---------------------------------------------------------------------------

def client_mri(client: dict, radar: dict, desk: dict = None) -> dict:
    """Build an executive A+ to D Portfolio Diagnostic Report Card showing exact
    rupees saved and top 5 portfolio fixes — designed for client & prospect meetings."""
    cid = client["id"]
    val = _num(client.get("value")) or 0.0
    cash = _num(client.get("cash")) or 0.0
    holdings = client.get("holdings") or []
    by_sym = {d["symbol"]: d for d in (radar.get("dossiers") or [])}

    weak_val = strong_val = reg_mf_val = reg_annual = reg_10y = 0.0
    weak_list = []
    overweight = []
    for h in holdings:
        hv = _num(h.get("value")) or 0.0
        wt = _num(h.get("weight")) or 0.0
        d = by_sym.get(h["symbol"]) or {}
        if h.get("asset_class") == "mf":
            if d.get("plan_type") == "Regular":
                reg_mf_val += hv
                drag = _ter_drag_for(h.get("sector") or "")
                reg_annual += hv * drag
                reg_10y += _compound_10y_leak(hv, drag)
        else:
            sc = d.get("altaha_score")
            if sc is not None and sc < 45:
                weak_val += hv
                weak_list.append({"symbol": h["symbol"], "score": sc, "value": _r(hv, 0), "pnl_pct": h.get("pnl_pct")})
            elif sc is not None and sc >= 68:
                strong_val += hv
        if wt >= 20.0 and len(holdings) > 1:
            overweight.append({"symbol": h["symbol"], "weight": _r(wt, 1), "value": _r(hv, 0)})

    # Tax & LTCG clock for this client
    harvest_save = _num((client.get("tax") or {}).get("harvest_saving")) or 0.0
    clocks = [x for x in (radar.get("tax_clocks") or []) if x["client_id"] == cid]
    ltcg_save = sum(x["tax_saved"] for x in clocks)

    # 5 Audit Pillars (each scored 0-100)
    weak_pct = (100.0 * weak_val / val) if val > 1 else 0.0
    s_quality = _clamp(92.0 - weak_pct * 2.2)
    s_mf = _clamp(96.0 - (45.0 if reg_mf_val > 0 else 0.0) - (100.0 * reg_mf_val / max(val, 1)) * 0.4)
    top3_wt = sum(_num(h.get("weight")) or 0.0 for h in holdings[:3])
    s_conc = _clamp(95.0 - max(0.0, top3_wt - 50.0) * 1.4 - len(overweight) * 12.0)
    s_tax = _clamp(92.0 - (18.0 if harvest_save > 3000 else 0.0) - (10.0 if ltcg_save > 2000 else 0.0))
    cash_pct = (100.0 * max(cash, 0.0) / val) if val > 1 else 0.0
    s_deploy = _clamp(90.0 - max(0.0, cash_pct - 15.0) * 1.8)

    overall = round(0.28 * s_quality + 0.22 * s_mf + 0.22 * s_conc + 0.16 * s_tax + 0.12 * s_deploy)
    grade = ("A+" if overall >= 90 else "A" if overall >= 82 else "B+" if overall >= 74
             else "B" if overall >= 65 else "C" if overall >= 52 else "D")

    def status_of(s):
        return "strong" if s >= 80 else ("warn" if s >= 60 else "critical")

    pillars = [
        {"name": "Stock Quality & Momentum", "score": round(s_quality), "status": status_of(s_quality),
         "detail": (f"{W._inr(weak_val)} ({weak_pct:.0f}%) in low-scored laggards (<45)" if weak_val > 0
                    else f"Clean quality profile — {W._inr(strong_val)} in high-conviction leaders")},
        {"name": "Mutual Fund Cost Efficiency", "score": round(s_mf), "status": status_of(s_mf),
         "detail": (f"Losing ~{W._inr(reg_annual)}/yr ({W._inr(reg_10y)} over 10 yrs) in Regular Plan commissions"
                    if reg_annual > 200 else "Zero Regular-plan commission leakage detected")},
        {"name": "Diversification & Concentration", "score": round(s_conc), "status": status_of(s_conc),
         "detail": (f"{len(overweight)} position(s) exceed 20% single-stock cap · Top 3 = {top3_wt:.0f}%"
                    if overweight else f"Well diversified across {len(holdings)} holdings · Top 3 = {top3_wt:.0f}%")},
        {"name": "Tax & LTCG Optimization", "score": round(s_tax), "status": status_of(s_tax),
         "detail": (f"{W._inr(harvest_save + ltcg_save)} in immediate tax savings / LTCG timing spotted"
                    if (harvest_save + ltcg_save) > 500 else "Tax lots and holding periods are efficiently positioned")},
        {"name": "Capital Deployment", "score": round(s_deploy), "status": status_of(s_deploy),
         "detail": (f"{W._inr(cash)} ({cash_pct:.0f}%) sitting idle in cash — ready to deploy into high-conviction ideas"
                    if cash_pct > 15 else f"Healthy cash buffer ({cash_pct:.0f}% · {W._inr(cash)})")},
    ]

    roadmap = []
    if reg_annual > 200:
        roadmap.append(f"Switch Regular MFs ({W._inr(reg_mf_val)}) to Direct Plans — saves ~{W._inr(reg_annual)}/year ({W._inr(reg_10y)} over 10 years).")
    if weak_list:
        names = ", ".join(x["symbol"] for x in weak_list[:3])
        roadmap.append(f"Review/exit weak-scoring holdings ({names} · {W._inr(weak_val)}) and rotate into Altaha 75+ leaders.")
    if overweight:
        ow = overweight[0]
        roadmap.append(f"Trim {ow['symbol']} from {ow['weight']}% down toward 15% to protect portfolio against single-stock drawdown.")
    if harvest_save > 500:
        roadmap.append(f"Book unrealised losses before 31 March to legally save ~{W._inr(harvest_save)} in capital gains tax.")
    if clocks:
        c0 = clocks[0]
        roadmap.append(f"Wait {c0['days_left']} days ({c0['unlock_date']}) before selling {c0['symbol']} to lock 12.5% LTCG (saves {W._inr(c0['tax_saved'])}).")
    if cash_pct > 18 and cash > 50000:
        roadmap.append(f"Stagger {W._inr(cash * 0.7)} of idle cash into high-conviction Equity + Direct FlexiCap MF tranches.")
    if not roadmap:
        roadmap.append("Portfolio passes all 5 institutional checks — maintain quarterly rebalancing and SIP discipline.")

    total_value_unlock = round(reg_annual + harvest_save + ltcg_save, 0)
    return {
        "client_id": cid, "name": client["name"], "code": client.get("code") or "",
        "risk": client.get("risk") or "moderate", "value": _r(val, 0),
        "profit": _r(client.get("profit"), 0), "profit_pct": _r(client.get("profit_pct"), 1),
        "xirr": client.get("xirr"), "asset_mix": client.get("asset_mix"),
        "score": overall, "grade": grade,
        "savings": {
            "annual_mf_leak": round(reg_annual, 0),
            "ten_year_mf_leak": round(reg_10y, 0),
            "tax_harvest": round(harvest_save, 0),
            "ltcg_wait": round(ltcg_save, 0),
            "total_year_one": total_value_unlock,
        },
        "pillars": pillars,
        "roadmap": roadmap[:6],
        "weak_holdings": weak_list,
        "overweight": overweight,
        "tax_clocks": clocks,
        "desk": {
            "firm": (desk or {}).get("firm") or (desk or {}).get("display_name") or "Wealth Desk",
            "display_name": (desk or {}).get("display_name") or "",
            "registration": (desk or {}).get("registration") or "",
            "reg_short": (desk or {}).get("reg_short") or "",
            "branding": (desk or {}).get("branding") or W.DEFAULT_BRANDING,
        },
    }


# ---------------------------------------------------------------------------
# 4. Optional AI Research Copilot Memo (Claude when key set, instant fallback)
# ---------------------------------------------------------------------------

# Each AI memo is a paid model call: a desk gets MEMO_DAILY of them a day
# (IST), the same holding asked for again that day is answered from memory,
# and past the cap the quantitative memo is returned as it is without a key.
MEMO_DAILY = int(os.environ.get("WEALTH_MEMO_DAILY", "40") or 40)
AI_NOTE = "Drafted with AI — review before sending."
_memo_lock = threading.Lock()
_memo_day = {"date": None, "used": {}, "cache": {}}


def ai_research_memo(dossier: dict, desk: dict = None, desk_id=None) -> dict:
    """Draft a crisp 4-bullet SEBI-safe client research memo for any holding."""
    api_key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    firm = (desk or {}).get("firm") or (desk or {}).get("display_name") or "Your Advisory Desk"

    # Deterministic structured memo (instant, zero cost, always works)
    fallback_bullets = [
        f"Position Status: {dossier['verdict_label']} (Advisor Conviction {dossier['conviction']}/100) — {dossier['action_headline']}",
        *dossier.get("reasons", [])[:3],
    ]
    fallback = {
        "source": "quantitative",
        "symbol": dossier["symbol"],
        "headline": f"{dossier['name']} — {dossier['verdict_label']}",
        "bullets": fallback_bullets[:4],
        "whatsapp": dossier.get("whatsapp") or "",
        "disclaimer": f"Prepared for review by {firm}. Market-linked securities are subject to market risks.",
    }
    if not api_key:
        return fallback

    who = str(desk_id if desk_id is not None else firm)
    ckey = (who, dossier["symbol"])
    with _memo_lock:
        today = W.today().isoformat()
        if _memo_day["date"] != today:
            _memo_day.update(date=today, used={}, cache={})
        if ckey in _memo_day["cache"]:
            hit = _memo_day["cache"][ckey]
            return dict(hit, bullets=list(hit["bullets"]))
        if _memo_day["used"].get(who, 0) >= MEMO_DAILY:
            return fallback
        _memo_day["used"][who] = _memo_day["used"].get(who, 0) + 1

    try:
        import anthropic
        client = anthropic.Anthropic(timeout=20.0, max_retries=1)
        facts = {
            "symbol": dossier["symbol"], "name": dossier["name"], "asset_class": dossier["asset_class"],
            "sector": dossier["sector"], "ltp": dossier["ltp"], "pnl_pct": dossier["pnl_pct"],
            "altaha_score": dossier.get("altaha_score"), "conviction": dossier["conviction"],
            "verdict": dossier["verdict_label"], "fundamentals": dossier.get("fundamentals"),
            "mf_ownership": dossier.get("mf_ownership"), "reasons": dossier.get("reasons"),
            "holders_count": len(dossier.get("holders") or []),
            "total_value_inr": dossier["total_value"],
        }
        prompt = (
            "Write a crisp, institutional-grade 4-bullet client portfolio memo for an Indian SEBI-registered "
            "RIA/RA reviewing this holding. Use ONLY the exact numbers in the JSON below — never invent metrics. "
            "No guarantees or hype. Plain, confident Indian wealth-management English (use ₹, Lakh, Crore). "
            "Return JSON: {\"headline\": str, \"bullets\": [str, str, str, str], \"whatsapp\": str}.\n\n"
            + json.dumps(facts, ensure_ascii=False)
        )
        resp = client.messages.create(
            model=os.environ.get("WEALTH_AI_MODEL", "claude-sonnet-5-5"),
            max_tokens=500,
            messages=[{"role": "user", "content": prompt}],
        )
        txt = "".join(b.text for b in resp.content if getattr(b, "type", None) == "text").strip()
        start, end = txt.find("{"), txt.rfind("}")
        if start != -1 and end > start:
            parsed = json.loads(txt[start:end + 1])
            bullets = [str(x).strip() for x in (parsed.get("bullets") or []) if str(x).strip()][:4]
            if bullets:
                # The page prints the bullets; the last one says a model wrote them.
                out = {
                    "source": "claude",
                    "symbol": dossier["symbol"],
                    "headline": str(parsed.get("headline") or fallback["headline"])[:120],
                    "bullets": bullets + [AI_NOTE],
                    "whatsapp": str(parsed.get("whatsapp") or fallback["whatsapp"])[:1200],
                    "disclaimer": fallback["disclaimer"],
                    "ai_drafted": True,
                    "ai_note": AI_NOTE,
                }
                with _memo_lock:
                    if _memo_day["date"] == today:
                        _memo_day["cache"][ckey] = out
                return dict(out, bullets=list(out["bullets"]))
    except Exception:
        pass
    return fallback
