"""
portfolio_xray.py — Unique, India-specific Portfolio X-Ray Intelligence Engine.

Pure, read-only, zero new dependencies. Enriches every Portfolio Review payload
(`report["xray"]`) with five interactive diagnostic engines designed specifically
for Indian retail & HNI equity investors:

  1. 5-Pillar Portfolio MRI Grade (A+ to D) + plain-English Money Doctor verdict
  2. India Tax Optimizer:
       - 365-Day LTCG Tax Clock (profitable lots within 60 days of crossing 1 yr)
       - Rs 1.25 Lakh annual Tax-Free LTCG Step-Up Harvest Meter
       - Income Tax Act Sec 70(3) compliant Tax-Loss Harvesting (STCL vs LTCL)
  3. Institutional & Earnings X-Ray:
       - Indian Mutual Fund institutional backing from local `holdings_store`
       - Real NSE XBRL quarterly Revenue/PAT YoY, OPM, Debt/Equity & ROE from
         local `fundamentals_store`
  4. 5 Iconic Indian Market Crash & Macro Stress Replay Scenarios + sector map
     for live client-side custom sector shock sliders (-30% to +30%)
  5. Smart Fresh-Cash Deployment blueprint (existing strong holdings with cap
     headroom + leading-sector candidates from the scan)

Strictly additive and fail-safe: missing local SQLite stores or missing buy
dates degrade cleanly with transparent notes and never break a report.
"""
from __future__ import annotations

import datetime as dt
import math

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))

# Indian equity capital gains tax rules (FY 2024-25 onwards)
STCG_RATE = 20.0
LTCG_RATE = 12.5
LTCG_EXEMPT = 125_000.0
LT_DAYS = 365
LTCG_CLOCK_WINDOW = 60

# 5 real Indian market stress/macro scenarios with sector-specific shock %
STRESS_SCENARIOS = [
    {
        "id": "covid_2020",
        "name": "COVID March 2020 Crash",
        "subtitle": "Sharp global liquidity panic — banks & autos hit hardest, pharma resilient",
        "nifty_pct": -32.0,
        "default_pct": -30.0,
        "shocks": {
            "Financial Services": -40.0,
            "Consumer Cyclical": -38.0,
            "Real Estate": -42.0,
            "Industrials": -36.0,
            "Basic Materials": -35.0,
            "Energy": -30.0,
            "Information Technology": -22.0,
            "Communication Services": -18.0,
            "Consumer Defensive": -12.0,
            "Utilities": -20.0,
            "Healthcare": 5.0,
        },
    },
    {
        "id": "it_rate_2022",
        "name": "2022 IT & Rate-Hike Selloff",
        "subtitle": "Global Fed rate hikes crush IT & high-P/E growth; energy & banks hold up",
        "nifty_pct": -12.0,
        "default_pct": -14.0,
        "shocks": {
            "Information Technology": -28.0,
            "Consumer Cyclical": -18.0,
            "Real Estate": -18.0,
            "Healthcare": -14.0,
            "Communication Services": -12.0,
            "Basic Materials": -10.0,
            "Industrials": -6.0,
            "Consumer Defensive": -2.0,
            "Financial Services": -6.0,
            "Utilities": 4.0,
            "Energy": 10.0,
        },
    },
    {
        "id": "sharp_correction",
        "name": "Sharp -18% Market Pullback",
        "subtitle": "High-beta PSUs, capex, realty & mid-caps correct faster than defensives",
        "nifty_pct": -15.0,
        "default_pct": -18.0,
        "shocks": {
            "Industrials": -24.0,
            "Real Estate": -26.0,
            "Basic Materials": -22.0,
            "Utilities": -20.0,
            "Consumer Cyclical": -18.0,
            "Financial Services": -15.0,
            "Energy": -16.0,
            "Information Technology": -12.0,
            "Communication Services": -12.0,
            "Healthcare": -8.0,
            "Consumer Defensive": -7.0,
        },
    },
    {
        "id": "crude_rupee",
        "name": "Crude $110 + Rupee Slide",
        "subtitle": "Oil spike & weak INR squeeze autos/paints/chemicals while lifting IT & Pharma",
        "nifty_pct": -10.0,
        "default_pct": -10.0,
        "shocks": {
            "Consumer Cyclical": -18.0,
            "Basic Materials": -16.0,
            "Energy": -14.0,
            "Industrials": -12.0,
            "Financial Services": -10.0,
            "Real Estate": -12.0,
            "Consumer Defensive": -8.0,
            "Utilities": -6.0,
            "Communication Services": -5.0,
            "Information Technology": 9.0,
            "Healthcare": 7.0,
        },
    },
    {
        "id": "rbi_rally",
        "name": "RBI Rate-Cut Bull Rally",
        "subtitle": "Lower borrowing costs lift banks, real estate, autos & domestic capex",
        "nifty_pct": 14.0,
        "default_pct": 12.0,
        "shocks": {
            "Financial Services": 18.0,
            "Real Estate": 22.0,
            "Consumer Cyclical": 17.0,
            "Industrials": 15.0,
            "Basic Materials": 12.0,
            "Utilities": 10.0,
            "Communication Services": 11.0,
            "Energy": 9.0,
            "Consumer Defensive": 7.0,
            "Information Technology": 6.0,
            "Healthcare": 5.0,
        },
    },
]


def _num(v):
    try:
        f = float(v)
        return f if math.isfinite(f) else None
    except (TypeError, ValueError):
        return None


def _r(v, dp=2):
    return round(float(v), dp) if v is not None and math.isfinite(float(v)) else None


def _parse_date(raw):
    if not raw:
        return None
    s = str(raw).strip()[:10]
    try:
        return dt.date.fromisoformat(s)
    except ValueError:
        return None


def _today(now=None) -> dt.date:
    if isinstance(now, dt.datetime):
        return now.astimezone(IST).date() if now.tzinfo else now.date()
    if isinstance(now, dt.date):
        return now
    return dt.datetime.now(IST).date()


def _fy_end(day: dt.date) -> dt.date:
    yr = day.year if day.month <= 3 else day.year + 1
    return dt.date(yr, 3, 31)


def _grade(score):
    if score is None:
        return "—"
    if score >= 85:
        return "A+"
    if score >= 75:
        return "A"
    if score >= 65:
        return "B+"
    if score >= 55:
        return "B"
    if score >= 45:
        return "C"
    return "D"


# ---------------------------------------------------------------------------
# 1. Local SQLite X-Ray Lookups (strictly read-only, graceful offline fallback)
# ---------------------------------------------------------------------------

def _gather_mf_backing(symbols: list) -> tuple:
    """Return ({SYMBOL: {scheme_count, amc_count, top_schemes, qtr_holders, qtr_mf_count}}, amc_store_live).

    Reads monthly AMC fund_holdings across EACH AMC's newest month (so a single
    AMC uploading a newer month never hides the other 30+ AMCs from the prior
    month), AND falls back to NSE quarterly ≥1% shareholding disclosures in
    holdings_store.holders_of() for small/mid-caps or when monthly packs are cold.
    """
    out = {}
    if not symbols:
        return out, False
    try:
        import holdings_store as hs
    except Exception:
        return out, False

    amc_store_live = False
    latest_by_amc = {}
    try:
        fn_amc = getattr(hs, "fund_latest_by_amc", None)
        if callable(fn_amc):
            latest_by_amc = fn_amc() or {}
        if not latest_by_amc:
            lm_fn = getattr(hs, "latest_fund_month", None)
            if callable(lm_fn) and lm_fn():
                amc_store_live = True
        else:
            amc_store_live = True
    except Exception:
        latest_by_amc = {}

    # Batch query fund_holdings across each AMC's latest month when available
    fund_rows_by_sym = {}
    if amc_store_live:
        conn_fn = getattr(hs, "_connect", None)
        if callable(conn_fn) and latest_by_amc:
            try:
                conn = conn_fn()
                syms_up = sorted({(s or "").strip().upper() for s in symbols if s})
                marks = ",".join("?" * len(syms_up))
                rows = conn.execute(
                    "SELECT symbol, amc_id, scheme, as_of, value_lakh, pct_nav"
                    " FROM fund_holdings WHERE symbol IN (%s)" % marks, syms_up
                ).fetchall()
                for r in rows:
                    amc = r["amc_id"]
                    if latest_by_amc.get(amc) and r["as_of"] != latest_by_amc[amc]:
                        continue
                    fund_rows_by_sym.setdefault(r["symbol"], []).append(dict(r))
            except Exception:
                fund_rows_by_sym = {}
        else:
            fn = getattr(hs, "funds_holding", None)
            if callable(fn):
                for sym in symbols:
                    try:
                        fund_rows_by_sym[sym] = fn(sym) or []
                    except Exception:
                        pass

    holders_fn = getattr(hs, "holders_of", None)

    for sym in symbols:
        rows = fund_rows_by_sym.get(sym) or []
        schemes = []
        amcs = set()
        seen_scheme = set()
        for r in rows:
            name = str(r.get("scheme") or r.get("fund") or r.get("name") or "").strip()
            amc = str(r.get("amc_id") or r.get("amc") or r.get("house") or "").strip()
            key = (amc.lower(), name.lower())
            if key in seen_scheme:
                continue
            seen_scheme.add(key)
            pct = _num(r.get("pct_nav") or r.get("pct"))
            val = _num(r.get("value_lakh")) or 0.0
            if amc:
                amcs.add(amc)
            if name:
                schemes.append((val, pct or 0.0, name))
        schemes.sort(key=lambda x: (-x[0], -x[1]))
        top = [s[2][:48] for s in schemes[:3]]

        # Quarterly NSE ≥1% non-promoter institutional / MF holders
        qtr_holders = []
        qtr_mf_count = 0
        if callable(holders_fn):
            try:
                hrows = holders_fn(sym) or []
                for hr in hrows:
                    if hr.get("promoter"):
                        continue
                    hname = str(hr.get("holder_raw") or "").strip()
                    hkind = str(hr.get("kind") or "").lower()
                    low = hname.lower()
                    is_mf = ("mutual fund" in low or "mf" in hkind or "mutual" in hkind
                             or "asset management" in low or "amc" in low)
                    is_inst = is_mf or any(k in low or k in hkind for k in (
                        "fund", "insurance", "bank", "fpi", "fii", "dii", "trust",
                        "capital", "lifecorp", "lic ", "vanguard", "blackrock",
                        "morgan", "goldman", "fidelity", "nomura", "govt", "sovereign"
                    ))
                    if is_mf:
                        qtr_mf_count += 1
                    if is_inst and hname:
                        hp = _num(hr.get("pct"))
                        lbl = f"{hname[:36]} ({hp:.1f}%)" if hp is not None else hname[:40]
                        if lbl not in qtr_holders:
                            qtr_holders.append(lbl)
            except Exception:
                pass

        out[sym] = {
            "scheme_count": len(seen_scheme) if amc_store_live else None,
            "amc_count": len(amcs) if amc_store_live else None,
            "top_schemes": top,
            "qtr_holders": qtr_holders[:3],
            "qtr_mf_count": qtr_mf_count,
        }
    return out, amc_store_live


def _classify_earnings(rev_yoy, pat_yoy, roe=None, de=None):
    """Plain-English earnings health tag + tone from quarterly/annual metrics."""
    if rev_yoy is not None and pat_yoy is not None:
        if rev_yoy >= 15 and pat_yoy >= 20:
            return "Earnings Accelerating", "good"
        if rev_yoy >= 8 and pat_yoy >= 8:
            return "Steady Compounder", "good"
        if pat_yoy < -10:
            return "Profit Contracting", "bad"
        if rev_yoy < 0:
            return "Sales Slowing", "warn"
        if pat_yoy >= 10:
            return "Profit Growing", "good"
        return "Mixed Quarter", "neutral"
    if rev_yoy is not None:
        if rev_yoy >= 18 and (roe is None or roe >= 12):
            return "Strong Top-Line", "good"
        if rev_yoy >= 8:
            return "Growing Sales", "good"
        if rev_yoy < 0:
            return "Sales Slowing", "warn"
        return "Steady Sales", "neutral"
    if pat_yoy is not None:
        if pat_yoy >= 15:
            return "Profit Growing", "good"
        if pat_yoy < -10:
            return "Profit Contracting", "bad"
        return "Steady Profit", "neutral"
    if roe is not None:
        if roe >= 15 and (de is None or de <= 0.5):
            return "High ROE · Low Debt", "good"
        if roe < 5:
            return "Low Return on Equity", "warn"
        return "Profitable Core", "neutral"
    return None, None


def _gather_fundamentals(symbols: list) -> dict:
    """Return {SYMBOL: {rev_yoy, pat_yoy, opm, de, roe, pe, period}} from fundamentals_store.

    fundamentals_store.latest_for() takes a LIST of symbols and returns nested
    {SYMBOL: {"basis", "quarter": {...}, "balance": {...}, "annual": {...}}}.
    """
    out = {}
    if not symbols:
        return out
    try:
        import fundamentals_store as fs
    except Exception:
        return out
    latest_map = {}
    latest_fn = getattr(fs, "latest_for", None)
    if callable(latest_fn):
        try:
            latest_map = latest_fn(symbols) or {}
        except Exception:
            latest_map = {}
    profs = {}
    prof_fn = getattr(fs, "profiles_for", None)
    if callable(prof_fn):
        try:
            profs = prof_fn(symbols) or {}
        except Exception:
            profs = {}
    for sym in symbols:
        entry = {}
        lat = latest_map.get(sym) if isinstance(latest_map, dict) else None
        if isinstance(lat, dict):
            q = lat.get("quarter") if isinstance(lat.get("quarter"), dict) else lat
            bal = lat.get("balance") if isinstance(lat.get("balance"), dict) else {}
            ann = lat.get("annual") if isinstance(lat.get("annual"), dict) else {}
            entry["period"] = q.get("label") or q.get("period_end") or q.get("period")
            entry["rev_yoy"] = _num(q.get("revenue_yoy_pct") if "revenue_yoy_pct" in q else q.get("rev_yoy"))
            entry["pat_yoy"] = _num(q.get("pat_yoy_pct") if "pat_yoy_pct" in q else q.get("pat_yoy"))
            entry["opm"] = _num(q.get("opm_pct") if "opm_pct" in q else q.get("ebitda_margin_pct"))
            entry["net_margin"] = _num(q.get("net_margin_pct"))
            entry["de"] = _num(bal.get("debt_equity_x") if "debt_equity_x" in bal else q.get("debt_equity"))
            eq = _num(bal.get("total_equity_cr"))
            ann_pat = _num(ann.get("pat_cr"))
            if eq and eq > 0 and ann_pat is not None:
                entry["roe"] = round(100.0 * ann_pat / eq, 1)
            elif q.get("roe_pct") is not None or q.get("roe") is not None:
                entry["roe"] = _num(q.get("roe_pct") if "roe_pct" in q else q.get("roe"))
        p = profs.get(sym) if isinstance(profs, dict) else None
        if isinstance(p, dict):
            if entry.get("roe") is None:
                rv = _num(p.get("roe_pct") or p.get("roe"))
                entry["roe"] = round(rv * 100.0, 1) if (rv is not None and abs(rv) < 2.0 and "roe_pct" not in p) else rv
            if entry.get("de") is None:
                entry["de"] = _num(p.get("debt_equity_x") or p.get("debt_equity") or p.get("de"))
            entry["pe"] = _num(p.get("pe") or p.get("trailing_pe"))
        if any(v is not None for k, v in entry.items() if k != "period"):
            out[sym] = entry
    return out


# ---------------------------------------------------------------------------
# 2. India Tax Optimizer (LTCG 365-Day Clock + Rs 1.25L Harvest + Loss Harvest)
# ---------------------------------------------------------------------------

def build_tax_radar(holdings: list, today: dt.date) -> dict:
    fy_end = _fy_end(today)
    days_to_fy_end = max(0, (fy_end - today).days)
    fy_label = f"FY {fy_end.year - 1}-{str(fy_end.year)[2:]}"

    ltcg_clock = []       # Profitable STCG holdings within 60d of becoming LTCG
    harvest_losses = []   # Unrealised losers (STCL / LTCL)
    ltcg_winners = []     # Profitable >365d holdings eligible for Rs 1.25L tax-free step-up

    dated_count = 0
    costed_count = 0
    st_gain_open = 0.0
    lt_gain_open = 0.0
    st_loss_open = 0.0
    lt_loss_open = 0.0
    undated_gain_open = 0.0
    undated_loss_open = 0.0

    for h in holdings:
        sym = h.get("symbol")
        val = _num(h.get("value"))
        cost = _num(h.get("cost"))
        pnl = _num(h.get("pnl"))
        if val is None or cost is None or pnl is None:
            continue
        costed_count += 1
        bdate = _parse_date(h.get("buy_date"))
        held_days = (today - bdate).days if (bdate and bdate <= today) else None
        if held_days is not None:
            dated_count += 1
        is_long = held_days is not None and held_days > LT_DAYS

        if pnl > 1.0:
            if held_days is None:
                undated_gain_open += pnl
            elif is_long:
                lt_gain_open += pnl
                ltcg_winners.append({
                    "symbol": sym,
                    "name": h.get("name") or sym,
                    "qty": h.get("qty"),
                    "price": _r(h.get("price")),
                    "value": _r(val),
                    "gain": _r(pnl),
                    "pnl_pct": _r(h.get("pnl_pct"), 1),
                    "held_days": held_days,
                    "buy_date": bdate.isoformat(),
                })
            else:
                st_gain_open += pnl
                days_left = (LT_DAYS + 1) - held_days
                if 0 < days_left <= LTCG_CLOCK_WINDOW:
                    unlock_on = bdate + dt.timedelta(days=LT_DAYS + 1)
                    tax_saved = pnl * (STCG_RATE - LTCG_RATE) / 100.0
                    ltcg_clock.append({
                        "symbol": sym,
                        "name": h.get("name") or sym,
                        "qty": h.get("qty"),
                        "gain": _r(pnl),
                        "pnl_pct": _r(h.get("pnl_pct"), 1),
                        "held_days": held_days,
                        "days_left": days_left,
                        "unlock_date": unlock_on.isoformat(),
                        "tax_saved": _r(tax_saved),
                        "stcg_tax": _r(pnl * STCG_RATE / 100.0),
                        "ltcg_tax": _r(pnl * LTCG_RATE / 100.0),
                    })
        elif pnl < -1.0:
            loss = abs(pnl)
            bucket = "unknown" if held_days is None else ("long" if is_long else "short")
            if bucket == "long":
                lt_loss_open += loss
                max_offset_rate = LTCG_RATE
                note = "LTCL can legally offset LTCG (12.5%) only under Sec 70(3)."
            elif bucket == "short":
                st_loss_open += loss
                max_offset_rate = STCG_RATE
                note = "STCL can offset both 20% STCG and 12.5% LTCG under Sec 70(3)."
            else:
                undated_loss_open += loss
                max_offset_rate = LTCG_RATE
                note = "Add buy date to confirm STCL (20%) vs LTCL (12.5%) tax offset."
            harvest_losses.append({
                "symbol": sym,
                "name": h.get("name") or sym,
                "qty": h.get("qty"),
                "loss": _r(loss),
                "pnl_pct": _r(h.get("pnl_pct"), 1),
                "bucket": bucket,
                "held_days": held_days,
                "est_tax_shield": _r(loss * max_offset_rate / 100.0),
                "note": note,
            })

    ltcg_clock.sort(key=lambda x: (x["days_left"], -x["tax_saved"]))
    ltcg_winners.sort(key=lambda x: -x["gain"])
    harvest_losses.sort(key=lambda x: -x["loss"])

    # Rs 1.25L annual LTCG tax-free harvesting meter
    ltcg_free_harvestable = min(lt_gain_open, LTCG_EXEMPT)
    ltcg_free_tax_saved = ltcg_free_harvestable * LTCG_RATE / 100.0
    ltcg_meter_pct = min(100.0, round(100.0 * ltcg_free_harvestable / LTCG_EXEMPT, 1)) if LTCG_EXEMPT else 0.0

    # Sec 70(3) compliant maximum tax shield if harvested against open gains
    # STCL offsets STCG first (20%), then LTCG above exemption (12.5%);
    # LTCL offsets ONLY LTCG above exemption (12.5%).
    tax_before = (
        st_gain_open * STCG_RATE / 100.0
        + max(0.0, lt_gain_open - LTCG_EXEMPT) * LTCG_RATE / 100.0
    )
    st_used_st = min(st_loss_open, st_gain_open)
    st_rem = max(0.0, st_loss_open - st_used_st)
    after_st = max(0.0, st_gain_open - st_used_st)
    after_lt = max(0.0, lt_gain_open - (st_rem + lt_loss_open))
    tax_after = (
        after_st * STCG_RATE / 100.0
        + max(0.0, after_lt - LTCG_EXEMPT) * LTCG_RATE / 100.0
    )
    sec70_saving = max(0.0, tax_before - tax_after)
    clock_saving = sum(x["tax_saved"] for x in ltcg_clock)
    total_tax_opportunity = round(clock_saving + ltcg_free_tax_saved + sec70_saving, 2)

    return {
        "fy": fy_label,
        "fy_end": fy_end.isoformat(),
        "days_to_fy_end": days_to_fy_end,
        "costed_count": costed_count,
        "dated_count": dated_count,
        "total_count": len(holdings),
        "needs_buy_dates": costed_count > 0 and dated_count == 0,
        "st_gain_open": _r(st_gain_open),
        "lt_gain_open": _r(lt_gain_open),
        "st_loss_open": _r(st_loss_open),
        "lt_loss_open": _r(lt_loss_open),
        "undated_gain_open": _r(undated_gain_open),
        "undated_loss_open": _r(undated_loss_open),
        "ltcg_clock": ltcg_clock[:10],
        "ltcg_clock_saving": _r(clock_saving),
        "ltcg_exempt_limit": LTCG_EXEMPT,
        "ltcg_free_harvestable": _r(ltcg_free_harvestable),
        "ltcg_free_tax_saved": _r(ltcg_free_tax_saved),
        "ltcg_meter_pct": ltcg_meter_pct,
        "ltcg_winners": ltcg_winners[:8],
        "harvest_losses": harvest_losses[:10],
        "sec70_saving": _r(sec70_saving),
        "total_tax_opportunity": total_tax_opportunity,
        "rates": {"stcg": STCG_RATE, "ltcg": LTCG_RATE, "exempt": LTCG_EXEMPT},
    }


# ---------------------------------------------------------------------------
# 3. Crash & Macro Stress Test Lab
# ---------------------------------------------------------------------------

def build_stress_lab(holdings: list, total_value: float) -> dict:
    if not holdings or total_value <= 0:
        return {"available": False, "scenarios": [], "sector_weights": []}

    sector_map = {}
    for h in holdings:
        sec = h.get("sector") or "Unclassified"
        val = _num(h.get("value")) or 0.0
        if val <= 0:
            continue
        b = sector_map.setdefault(sec, {"sector": sec, "value": 0.0, "symbols": []})
        b["value"] += val
        b["symbols"].append(h["symbol"])

    sector_weights = sorted(
        [
            {
                "sector": s["sector"],
                "value": _r(s["value"]),
                "weight_pct": _r(100.0 * s["value"] / total_value, 2),
                "count": len(s["symbols"]),
                "symbols": s["symbols"],
            }
            for s in sector_map.values()
        ],
        key=lambda x: -x["weight_pct"],
    )

    scenarios = []
    worst_crash_pct = 0.0
    for sc in STRESS_SCENARIOS:
        shocks = sc["shocks"]
        default_pct = sc["default_pct"]
        total_delta = 0.0
        worst_stock = None
        best_stock = None
        for h in holdings:
            val = _num(h.get("value")) or 0.0
            if val <= 0:
                continue
            sec = h.get("sector") or "Unclassified"
            s_pct = shocks.get(sec, default_pct)
            delta = val * s_pct / 100.0
            total_delta += delta
            if worst_stock is None or delta < worst_stock["impact_inr"]:
                worst_stock = {
                    "symbol": h["symbol"],
                    "sector": sec,
                    "shock_pct": s_pct,
                    "impact_inr": _r(delta),
                }
            if best_stock is None or delta > best_stock["impact_inr"]:
                best_stock = {
                    "symbol": h["symbol"],
                    "sector": sec,
                    "shock_pct": s_pct,
                    "impact_inr": _r(delta),
                }
        impact_pct = 100.0 * total_delta / total_value
        vs_nifty = impact_pct - sc["nifty_pct"]
        if sc["id"] == "sharp_correction":
            worst_crash_pct = abs(impact_pct)
        scenarios.append({
            "id": sc["id"],
            "name": sc["name"],
            "subtitle": sc["subtitle"],
            "nifty_pct": sc["nifty_pct"],
            "impact_inr": _r(total_delta),
            "impact_pct": _r(impact_pct, 2),
            "value_after": _r(total_value + total_delta),
            "vs_nifty_pp": _r(vs_nifty, 2),
            "resilient": vs_nifty >= 0,
            "worst_stock": worst_stock,
            "best_stock": best_stock,
        })

    return {
        "available": True,
        "total_value": _r(total_value),
        "sharp_pullback_pct": _r(worst_crash_pct, 2),
        "scenarios": scenarios,
        "sector_weights": sector_weights,
    }


# ---------------------------------------------------------------------------
# 4. Smart Fresh-Cash Deployment Candidates
# ---------------------------------------------------------------------------

def build_deploy_candidates(report: dict, scan_payload: dict | None, policy: dict) -> dict:
    holdings = report.get("holdings") or []
    total_value = _num(report.get("total_value")) or 0.0
    max_stock = _num(policy.get("max_stock_pct")) or 15.0
    max_sector = _num(policy.get("max_sector_pct")) or 35.0

    sector_w = {s["sector"]: _num(s.get("weight_pct")) or 0.0 for s in (report.get("sectors") or [])}
    held_syms = {h["symbol"] for h in holdings}

    # Existing holdings that are strong (score >= 55) and below stock + sector cap
    existing_picks = []
    for h in holdings:
        sc = _num(h.get("composite"))
        px = _num(h.get("price"))
        w = _num(h.get("weight_pct")) or 0.0
        sec = h.get("sector") or "Unclassified"
        if sc is None or sc < 50 or not px or px <= 0:
            continue
        if w >= max_stock - 0.5:
            continue
        if sec != "Unclassified" and sector_w.get(sec, 0.0) >= max_sector - 1.0:
            continue
        existing_picks.append({
            "symbol": h["symbol"],
            "name": h.get("name") or h["symbol"],
            "sector": sec,
            "price": _r(px),
            "score": _r(sc, 1),
            "current_weight_pct": _r(w, 2),
            "current_value": _r(h.get("value")),
            "kind": "existing",
        })
    existing_picks.sort(key=lambda x: (-x["score"], x["current_weight_pct"]))

    # New high-conviction ideas from underweight / leading sectors in the scan
    new_picks = []
    scan_rows = (scan_payload or {}).get("rankings") or []
    for r in scan_rows:
        sym = r.get("symbol")
        if not sym or sym in held_syms:
            continue
        sc = _num(r.get("composite"))
        px = _num(r.get("price"))
        sec = r.get("sector") or "Unclassified"
        if sc is None or sc < 65 or not px or px <= 0:
            continue
        if sec != "Unclassified" and sector_w.get(sec, 0.0) >= max_sector - 2.0:
            continue
        new_picks.append({
            "symbol": sym,
            "name": r.get("name") or sym,
            "sector": sec,
            "price": _r(px),
            "score": _r(sc, 1),
            "current_weight_pct": 0.0,
            "current_value": 0.0,
            "kind": "new_idea",
        })
        if len(new_picks) >= 12:
            break
    new_picks.sort(key=lambda x: -x["score"])

    return {
        "max_stock_pct": max_stock,
        "max_sector_pct": max_sector,
        "existing": existing_picks[:8],
        "new_ideas": new_picks[:6],
        "total_value": _r(total_value),
    }


# ---------------------------------------------------------------------------
# 5. Master Portfolio X-Ray Builder
# ---------------------------------------------------------------------------

def _gather_price_action(symbols: list, histories=None, now=None) -> dict:
    """Read live Price Action Entry/Stop/Target timing + 18-bar mini-charts for
    every holding (using price_action feed + daily histories fallback for small-caps)."""
    if not symbols:
        return {}
    try:
        import price_action as pa
        return pa.timing_for(symbols, histories=histories, now=now) or {}
    except Exception:
        return {}


def _gather_forensic(symbols: list, holdings: list) -> dict:
    """Run read-only 10-point Forensic Trap Audit across all portfolio equity symbols."""
    if not symbols:
        return {}
    try:
        import forensic_trap as ft
        meta = {h["symbol"]: {"name": h.get("name"), "sector": h.get("sector")}
                for h in holdings if h.get("symbol")}
        return ft.analyze_batch(symbols, meta_by_sym=meta) or {}
    except Exception:
        return {}


def _build_money_leak(holdings: list, xray_holdings: list, tax: dict, timing_radar: dict,
                      policy: dict, total_value: float) -> tuple[dict, dict]:
    """Assemble both `forensic_radar` and the Portfolio Money-Leak Scanner ledger."""
    traps, cautions = [], []
    clean_cnt = audited_cnt = 0
    trap_val = caution_val = 0.0
    for row in xray_holdings:
        fr = row.get("forensic")
        if not fr or not fr.get("available"):
            continue
        audited_cnt += 1
        v = str(fr.get("verdict") or "").upper()
        item = {
            "symbol": row["symbol"], "name": row["name"], "sector": row["sector"],
            "weight_pct": row["weight_pct"], "value": row["value"],
            "pnl_pct": row["pnl_pct"], "forensic": fr,
        }
        if v == "TRAP":
            traps.append(item)
            trap_val += row["value"] or 0.0
        elif v == "CAUTION":
            cautions.append(item)
            caution_val += row["value"] or 0.0
        elif v == "CLEAN":
            clean_cnt += 1
    traps.sort(key=lambda x: -(x.get("value") or 0))
    cautions.sort(key=lambda x: -(x.get("value") or 0))
    forensic_radar = {
        "available": audited_cnt > 0,
        "traps": traps,
        "cautions": cautions,
        "counts": {
            "traps": len(traps),
            "cautions": len(cautions),
            "clean": clean_cnt,
            "audited": audited_cnt,
        },
        "trap_value": _r(trap_val, 0),
        "caution_value": _r(caution_val, 0),
    }

    # Regular Mutual Fund commission leak (if any Regular plan MF rows are present)
    mf_reg_val = mf_ann_leak = mf_10y_leak = 0.0
    for h in holdings:
        nm = f"{h.get('name') or ''} {h.get('symbol') or ''}".lower()
        if ("regular" in nm and ("fund" in nm or "plan" in nm or str(h.get("symbol") or "").startswith("MF:"))):
            hv = _num(h.get("value")) or 0.0
            mf_reg_val += hv
            drag = 0.009
            mf_ann_leak += hv * drag
            mf_10y_leak += hv * ((1.12 ** 10) - ((1.12 - drag) ** 10))

    # Tax leaks (STCG -> LTCG clock + FY loss harvesting + unused 1.25L step-up)
    ltcg_clock_inr = _num(tax.get("ltcg_clock_saving")) or 0.0
    sec70_inr = _num(tax.get("sec70_saving")) or 0.0
    stepup_inr = _num(tax.get("ltcg_free_tax_saved")) or 0.0
    tax_saving_inr = _num(tax.get("total_tax_opportunity")) or (ltcg_clock_inr + sec70_inr + stepup_inr)

    # Bearish Price Action exposure
    exits = timing_radar.get("exit_warnings") or []
    chart_risk_inr = sum((_num(e.get("value")) or 0.0) for e in exits)

    # Single-stock concentration excess above policy cap
    cap = _num(policy.get("max_stock_pct")) or 15.0
    conc_excess = 0.0
    over_syms = []
    for h in holdings:
        wt = _num(h.get("weight_pct")) or 0.0
        if wt > cap and len(holdings) > 1:
            conc_excess += ((wt - cap) / 100.0) * total_value
            over_syms.append(f"{h['symbol']} ({wt:.1f}%)")

    saveable_yr1 = round(tax_saving_inr + mf_ann_leak, 0)
    capital_at_risk = round(trap_val + chart_risk_inr, 0)

    # Ranked Portfolio Surgery Prescription
    surgery = []
    if traps:
        syms = ", ".join(x["symbol"] for x in traps[:3])
        surgery.append({
            "id": "forensic_traps", "tone": "bad", "tag": "FORENSIC TRAP",
            "title": f"Review {len(traps)} Forensic Trap holding{'s' if len(traps) > 1 else ''} ({syms})",
            "rupee_impact": _r(trap_val, 0), "rupee_label": "capital in TRAP stocks",
            "action_tab": "leaks",
            "detail": f"₹{trap_val:,.0f} sits in stock(s) with critical cash-flow, promoter-pledge, or governance red flags. Audit immediately before adding.",
        })
    if ltcg_clock_inr >= 500:
        c0 = (tax.get("ltcg_clock") or [{}])[0]
        surgery.append({
            "id": "ltcg_clock", "tone": "info", "tag": "STCG TAX BOMB",
            "title": f"Do NOT sell {c0.get('symbol', 'nearing-LTCG lots')} early — wait {c0.get('days_left', '')}d for 12.5% LTCG",
            "rupee_impact": _r(ltcg_clock_inr, 0), "rupee_label": "tax saved by waiting",
            "action_tab": "tax",
            "detail": f"Holding past 365 days cuts tax from 20% STCG to 12.5% LTCG — saving ₹{ltcg_clock_inr:,.0f} cleanly.",
        })
    if (sec70_inr + stepup_inr) >= 500:
        surgery.append({
            "id": "tax_harvest", "tone": "good", "tag": "FREE TAX RECOVERY",
            "title": "Harvest FY tax-free LTCG step-up & Sec 70(3) loss offset before 31 March",
            "rupee_impact": _r(sec70_inr + stepup_inr, 0), "rupee_label": "legal FY tax savings",
            "action_tab": "tax",
            "detail": f"Use your ₹1.25 Lakh tax-free LTCG bucket (₹{stepup_inr:,.0f} saved) and book eligible tax losses (₹{sec70_inr:,.0f} saved).",
        })
    if exits:
        esyms = ", ".join(x["symbol"] for x in exits[:3])
        surgery.append({
            "id": "chart_risk", "tone": "bad", "tag": "CHART BREAKDOWN",
            "title": f"Tighten 1-ATR trailing stops on {len(exits)} bearish holding{'s' if len(exits) > 1 else ''} ({esyms})",
            "rupee_impact": _r(chart_risk_inr, 0), "rupee_label": "exposed to bearish chart",
            "action_tab": "timing",
            "detail": f"₹{chart_risk_inr:,.0f} is rejecting resistance or trading in a downtrend — check exact protective stop-loss levels in Entry & Exit.",
        })
    if mf_ann_leak >= 300:
        surgery.append({
            "id": "mf_leak", "tone": "warn", "tag": "COMMISSION BLEED",
            "title": f"Switch ₹{mf_reg_val:,.0f} from Regular to Direct Mutual Funds",
            "rupee_impact": _r(mf_ann_leak, 0), "rupee_label": f"saved/yr (₹{mf_10y_leak:,.0f} in 10 yrs)",
            "action_tab": "leaks",
            "detail": f"Regular plans silently deduct ~0.9%/yr in distributor trail commissions — compounding to ₹{mf_10y_leak:,.0f} lost over 10 years.",
        })
    if cautions and not traps:
        csyms = ", ".join(x["symbol"] for x in cautions[:3])
        surgery.append({
            "id": "forensic_caution", "tone": "warn", "tag": "FORENSIC CAUTION",
            "title": f"Verify {len(cautions)} holding{'s' if len(cautions) > 1 else ''} with forensic warning flags ({csyms})",
            "rupee_impact": _r(caution_val, 0), "rupee_label": "capital under caution",
            "action_tab": "leaks",
            "detail": f"₹{caution_val:,.0f} shows moderate accounting, leverage, or promoter-selling flags worth monitoring.",
        })
    if conc_excess >= 10_000 and over_syms:
        surgery.append({
            "id": "concentration", "tone": "warn", "tag": "CONCENTRATION RISK",
            "title": f"Trim overweight stock{'s' if len(over_syms) > 1 else ''} ({', '.join(over_syms[:2])}) toward {cap:.0f}% cap",
            "rupee_impact": _r(conc_excess, 0), "rupee_label": "above single-stock cap",
            "action_tab": "whatif",
            "detail": f"Simulate trimming excess concentration in the What-If Lab while checking tax impact before placing any order.",
        })

    money_leak = {
        "available": True,
        "tax_saving_inr": _r(tax_saving_inr, 0),
        "ltcg_clock_inr": _r(ltcg_clock_inr, 0),
        "sec70_saving_inr": _r(sec70_inr, 0),
        "ltcg_stepup_inr": _r(stepup_inr, 0),
        "mf_regular_value": _r(mf_reg_val, 0),
        "mf_annual_leak_inr": _r(mf_ann_leak, 0),
        "mf_ten_year_leak_inr": _r(mf_10y_leak, 0),
        "trap_capital_inr": _r(trap_val, 0),
        "trap_count": len(traps),
        "caution_capital_inr": _r(caution_val, 0),
        "caution_count": len(cautions),
        "chart_risk_inr": _r(chart_risk_inr, 0),
        "chart_risk_count": len(exits),
        "concentration_excess_inr": _r(conc_excess, 0),
        "total_saveable_yr1_inr": saveable_yr1,
        "total_capital_at_risk_inr": capital_at_risk,
        "surgery": surgery[:6],
    }
    return forensic_radar, money_leak


def build_xray(report: dict, scan_payload: dict | None = None, now=None, histories=None) -> dict:
    """Build `report["xray"]`: 5-pillar MRI grade, Tax Radar, Institutional &
    Quarterly Earnings X-Ray, Price Action Entry/Exit Radar, Crash Stress Lab,
    and Fresh-Cash Deploy Blueprint."""
    holdings = report.get("holdings") or []
    total_value = _num(report.get("total_value")) or 0.0
    policy = report.get("policy") or {}
    conc = report.get("concentration") or {}
    today = _today(now)

    if not holdings or total_value <= 0:
        return {"available": False, "reason": "Add at least one priced holding to generate Portfolio X-Ray."}

    symbols = [h["symbol"] for h in holdings if h.get("symbol")]
    mf_map, amc_store_live = _gather_mf_backing(symbols)
    fund_map = _gather_fundamentals(symbols)
    pa_map = _gather_price_action(symbols, histories=histories, now=now)
    forensic_map = _gather_forensic(symbols, holdings)

    # Enrich per-holding X-Ray rows
    xray_holdings = []
    mf_backed_val = 0.0
    mf_measured_val = 0.0
    accel_val = 0.0
    weak_earn_val = 0.0
    for h in holdings:
        sym = h["symbol"]
        val = _num(h.get("value")) or 0.0
        mf = mf_map.get(sym) or {}
        fd = fund_map.get(sym) or {}

        # Merge XBRL quarterly + provider annual extras so even small-caps & IPOs populate
        fex = h.get("fundamental_extras") or {}
        vinfo = h.get("valuation") or {}
        rev_yoy = fd.get("rev_yoy") if fd.get("rev_yoy") is not None else _num(fex.get("rev_growth"))
        pat_yoy = fd.get("pat_yoy") if fd.get("pat_yoy") is not None else _num(fex.get("pat_growth"))
        roe = fd.get("roe") if fd.get("roe") is not None else _num(fex.get("roe") or fex.get("roce"))
        de = fd.get("de") if fd.get("de") is not None else _num(fex.get("de"))
        pe = fd.get("pe") if fd.get("pe") is not None else _num(vinfo.get("pe"))
        inst_pct = _num(fex.get("institutions_pct"))
        prom_pct = _num(fex.get("promoter_pct"))

        tag, tone = _classify_earnings(rev_yoy, pat_yoy, roe, de)
        if tone == "good":
            accel_val += val
        elif tone == "bad":
            weak_earn_val += val

        scheme_cnt = mf.get("scheme_count")
        qtr_holders = mf.get("qtr_holders") or []
        qtr_mf_cnt = mf.get("qtr_mf_count") or 0
        has_inst_signal = (scheme_cnt is not None) or bool(qtr_holders) or (inst_pct is not None)
        if has_inst_signal:
            mf_measured_val += val
            backed = (
                (scheme_cnt is not None and scheme_cnt >= 3)
                or qtr_mf_cnt >= 1
                or (inst_pct is not None and inst_pct >= 8.0)
            )
            if backed:
                mf_backed_val += val

        xray_holdings.append({
            "symbol": sym,
            "name": h.get("name") or sym,
            "sector": h.get("sector") or "Unclassified",
            "weight_pct": _r(h.get("weight_pct"), 2),
            "value": _r(val),
            "score": _r(h.get("composite"), 1),
            "pnl_pct": _r(h.get("pnl_pct"), 1),
            "buy_date": h.get("buy_date"),
            "mf_schemes": scheme_cnt,
            "mf_amcs": mf.get("amc_count"),
            "mf_top": mf.get("top_schemes") or [],
            "qtr_holders": qtr_holders,
            "qtr_mf_count": qtr_mf_cnt,
            "institutions_pct": _r(inst_pct, 1),
            "promoter_pct": _r(prom_pct, 1),
            "rev_yoy": _r(rev_yoy, 1),
            "pat_yoy": _r(pat_yoy, 1),
            "opm": _r(fd.get("opm"), 1),
            "de": _r(de, 2),
            "roe": _r(roe, 1),
            "pe": _r(pe, 1),
            "period": fd.get("period"),
            "earnings_tag": tag,
            "earnings_tone": tone,
            "timing": pa_map.get(sym),
            "forensic": forensic_map.get(sym),
        })

    # Build Portfolio Price Action Entry / Exit Radar
    exit_warnings, buy_zones, resist_watch = [], [], []
    for row in xray_holdings:
        tm = row.get("timing")
        if not tm or not tm.get("available"):
            continue
        item = {
            "symbol": row["symbol"], "name": row["name"], "sector": row["sector"],
            "weight_pct": row["weight_pct"], "value": row["value"],
            "score": row["score"], "pnl_pct": row["pnl_pct"], "timing": tm,
        }
        st = tm.get("state")
        if st == "exit_warn":
            exit_warnings.append(item)
        elif st in ("enter_now", "watch_trigger", "near_support"):
            buy_zones.append(item)
        elif st == "near_resistance":
            resist_watch.append(item)
    exit_warnings.sort(key=lambda x: -(x.get("weight_pct") or 0))
    buy_zones.sort(key=lambda x: (0 if x["timing"].get("state") == "enter_now" else 1, -(x.get("score") or 0)))
    resist_watch.sort(key=lambda x: -(x.get("weight_pct") or 0))
    timing_radar = {
        "available": bool(pa_map),
        "exit_warnings": exit_warnings,
        "buy_zones": buy_zones,
        "resistance_watch": resist_watch,
        "counts": {
            "exit_warnings": len(exit_warnings),
            "buy_zones": len(buy_zones),
            "resistance_watch": len(resist_watch),
            "covered": len(pa_map),
        },
    }

    mf_backed_pct = round(100.0 * mf_backed_val / mf_measured_val, 1) if mf_measured_val > 0 else None
    mf_basis = "amc" if amc_store_live else ("inst" if mf_measured_val > 0 else "none")

    tax = build_tax_radar(holdings, today)
    stress = build_stress_lab(holdings, total_value)
    deploy = build_deploy_candidates(report, scan_payload, policy)
    forensic_radar, money_leak = _build_money_leak(holdings, xray_holdings, tax, timing_radar, policy, total_value)

    # ── 5-Pillar MRI Grade (0-100) ────────────────────────────────────────
    # 1. Conviction / Quality (weighted Altaha score)
    w_score = _num(report.get("weighted_score"))
    p_conv = int(round(max(0.0, min(100.0, w_score)))) if w_score is not None else None

    # 2. Diversification / Spread (effective holdings + top-1 cap discipline)
    eff_n = _num(conc.get("effective_n")) or 1.0
    top1 = _num(conc.get("top1_pct")) or 100.0
    cap = _num(policy.get("max_stock_pct")) or 15.0
    spread_raw = min(100.0, eff_n * 9.5)
    if top1 > cap:
        spread_raw -= min(35.0, (top1 - cap) * 1.4)
    p_spread = int(round(max(10.0, min(100.0, spread_raw))))

    # 3. Crash Resilience (based on Sharp -18% Pullback vs Nifty -15%)
    pullback = _num(stress.get("sharp_pullback_pct"))
    if pullback is not None:
        res_raw = 85.0 - max(0.0, (pullback - 12.0) * 4.0)
        p_resil = int(round(max(20.0, min(98.0, res_raw))))
    else:
        p_resil = None

    # 4. Institutional MF Backing
    p_inst = int(round(max(15.0, min(98.0, 25.0 + 0.72 * mf_backed_pct)))) if mf_backed_pct is not None else None

    # 5. Tax Hygiene (penalise unharvested STCL / nearing-LTCG traps / unused 1.25L step-up)
    if tax["costed_count"] > 0:
        tax_pen = 0.0
        if tax["needs_buy_dates"]:
            tax_pen += 18.0
        if tax["ltcg_clock"]:
            tax_pen += min(25.0, len(tax["ltcg_clock"]) * 9.0)
        if tax["sec70_saving"] > 1000:
            tax_pen += min(22.0, tax["sec70_saving"] / 2000.0)
        if tax["ltcg_free_harvestable"] >= 25_000:
            tax_pen += 10.0
        p_tax = int(round(max(30.0, min(96.0, 94.0 - tax_pen))))
    else:
        p_tax = None

    pillars = [
        {"id": "conviction", "label": "Stock Quality", "score": p_conv,
         "detail": f"Weighted Altaha Score {p_conv}/100" if p_conv is not None else "Pending scan scores"},
        {"id": "spread", "label": "Diversification", "score": p_spread,
         "detail": f"{eff_n:.1f} effective bets · top stock {top1:.1f}%"},
        {"id": "resilience", "label": "Crash Resilience", "score": p_resil,
         "detail": f"-{pullback:.1f}% in a sharp pullback (vs -15% Nifty)" if pullback is not None else "Unavailable"},
        {"id": "institutional", "label": "Inst. & MF Backing", "score": p_inst,
         "detail": (
             f"{mf_backed_pct:.0f}% capital in 3+ Indian MFs / ≥8% FII+DII"
             if mf_backed_pct is not None else "Institutional data pending"
         )},
        {"id": "tax", "label": "Tax Hygiene", "score": p_tax,
         "detail": (
             f"₹{tax['total_tax_opportunity']:,.0f} tax opportunity found"
             if tax["total_tax_opportunity"] >= 500
             else ("Add buy dates to unlock 365-day LTCG clock" if tax["needs_buy_dates"]
                   else "Clean tax posture — no urgent leaks")
         ) if p_tax is not None else "Add buy prices to audit tax"},
    ]

    scored_pillars = [p["score"] for p in pillars if p["score"] is not None]
    mri_score = int(round(sum(scored_pillars) / len(scored_pillars))) if scored_pillars else None
    mri_grade = _grade(mri_score)

    # Plain-English 1-line Money Doctor diagnosis
    diagnosis_bits = []
    if p_conv is not None:
        if p_conv >= 65:
            diagnosis_bits.append(f"Strong underlying stock quality ({p_conv}/100)")
        elif p_conv >= 48:
            diagnosis_bits.append(f"Solid core quality ({p_conv}/100) with a few laggards to clean up")
        else:
            diagnosis_bits.append(f"Below-average stock evidence ({p_conv}/100) needs pruning")
    if top1 > cap:
        top_sym = holdings[0]["symbol"]
        diagnosis_bits.append(f"{top_sym} at {top1:.1f}% creates single-stock risk above your {cap:.0f}% cap")
    if tax["ltcg_clock"]:
        c0 = tax["ltcg_clock"][0]
        diagnosis_bits.append(f"waiting {c0['days_left']}d on {c0['symbol']} drops tax from 20% to 12.5% (saves ₹{c0['tax_saved']:,.0f})")
    elif tax["ltcg_free_tax_saved"] >= 2000:
        diagnosis_bits.append(f"₹{tax['ltcg_free_harvestable']:,.0f} of tax-free LTCG step-up is unlocked before 31 Mar")
    elif tax["sec70_saving"] >= 1000:
        diagnosis_bits.append(f"₹{tax['sec70_saving']:,.0f} of legal tax-loss offset available before 31 Mar")
    if not diagnosis_bits:
        diagnosis_bits.append("Well-balanced portfolio — use What-If Lab & Crash Stress Test to tune your next move.")
    diagnosis = "; ".join(diagnosis_bits[:2]) + "."
    diagnosis = diagnosis[0].upper() + diagnosis[1:]

    # Privacy-safe shareable scorecard summary (ZERO rupee figures!)
    share_card = {
        "grade": mri_grade,
        "score": mri_score,
        "weighted_score": p_conv,
        "holdings_count": len(holdings),
        "effective_bets": _r(eff_n, 1),
        "top_sector": (report.get("sectors") or [{}])[0].get("sector") or "Diversified",
        "mf_backed_pct": mf_backed_pct,
        "sharp_pullback_pct": stress.get("sharp_pullback_pct"),
        "pillars": [{"label": p["label"], "score": p["score"]} for p in pillars if p["score"] is not None],
    }

    return {
        "available": True,
        "mri_score": mri_score,
        "mri_grade": mri_grade,
        "diagnosis": diagnosis,
        "pillars": pillars,
        "mf_backed_pct": mf_backed_pct,
        "mf_basis": mf_basis,
        "earnings_accel_pct": _r(100.0 * accel_val / total_value, 1) if accel_val else 0.0,
        "earnings_weak_pct": _r(100.0 * weak_earn_val / total_value, 1) if weak_earn_val else 0.0,
        "holdings": xray_holdings,
        "timing_radar": timing_radar,
        "forensic_radar": forensic_radar,
        "money_leak": money_leak,
        "tax": tax,
        "stress": stress,
        "deploy": deploy,
        "share_card": share_card,
    }
