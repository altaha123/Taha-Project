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

def _gather_mf_backing(symbols: list) -> dict:
    """Return {SYMBOL: {scheme_count, top_schemes, total_pct}} from holdings_store."""
    out = {}
    if not symbols:
        return out
    try:
        import holdings_store as hs
    except Exception:
        return out
    fn = getattr(hs, "funds_holding", None)
    if not callable(fn):
        return out
    for sym in symbols:
        try:
            rows = fn(sym) or []
        except Exception:
            continue
        if not rows:
            out[sym] = {"scheme_count": 0, "top_schemes": [], "amc_count": 0}
            continue
        schemes = []
        amcs = set()
        for r in rows:
            name = str(r.get("scheme") or r.get("fund") or r.get("name") or "").strip()
            amc = str(r.get("amc") or r.get("house") or "").strip()
            pct = _num(r.get("pct_nav") or r.get("pct"))
            if amc:
                amcs.add(amc)
            if name:
                schemes.append((pct or 0.0, name, amc))
        schemes.sort(key=lambda x: -x[0])
        top = [s[1][:48] for s in schemes[:3]]
        out[sym] = {
            "scheme_count": len(rows),
            "amc_count": len(amcs),
            "top_schemes": top,
        }
    return out


def _gather_fundamentals(symbols: list) -> dict:
    """Return {SYMBOL: {rev_yoy, pat_yoy, opm, de, roe, pe, period, tag}} from fundamentals_store."""
    out = {}
    if not symbols:
        return out
    try:
        import fundamentals_store as fs
    except Exception:
        return out
    latest_fn = getattr(fs, "latest_for", None)
    prof_fn = getattr(fs, "profiles_for", None)
    profs = {}
    if callable(prof_fn):
        try:
            profs = prof_fn(symbols) or {}
        except Exception:
            profs = {}
    for sym in symbols:
        entry = {}
        row = None
        if callable(latest_fn):
            try:
                row = latest_fn(sym)
            except Exception:
                row = None
        if isinstance(row, dict):
            entry["period"] = row.get("period_end") or row.get("period")
            entry["rev_yoy"] = _num(row.get("revenue_yoy_pct") if "revenue_yoy_pct" in row else row.get("rev_yoy"))
            entry["pat_yoy"] = _num(row.get("pat_yoy_pct") if "pat_yoy_pct" in row else row.get("pat_yoy"))
            entry["opm"] = _num(row.get("ebitda_margin_pct") if "ebitda_margin_pct" in row else row.get("opm_pct"))
            entry["net_margin"] = _num(row.get("net_margin_pct"))
            entry["de"] = _num(row.get("debt_equity") if "debt_equity" in row else row.get("de"))
            entry["roe"] = _num(row.get("roe_pct") if "roe_pct" in row else row.get("roe"))
        p = profs.get(sym) if isinstance(profs, dict) else None
        if isinstance(p, dict):
            if entry.get("roe") is None:
                entry["roe"] = _num(p.get("roe_pct") or p.get("roe"))
            if entry.get("de") is None:
                entry["de"] = _num(p.get("debt_equity") or p.get("de"))
            if entry.get("rev_yoy") is None:
                entry["rev_yoy"] = _num(p.get("revenue_yoy_pct") or p.get("sales_yoy"))
            if entry.get("pat_yoy") is None:
                entry["pat_yoy"] = _num(p.get("pat_yoy_pct") or p.get("profit_yoy"))
            entry["pe"] = _num(p.get("pe") or p.get("trailing_pe"))
        # Tag earnings health in plain English
        ry, py = entry.get("rev_yoy"), entry.get("pat_yoy")
        if ry is not None and py is not None:
            if ry >= 15 and py >= 20:
                entry["tag"] = "Earnings Accelerating"
                entry["tone"] = "good"
            elif ry >= 8 and py >= 8:
                entry["tag"] = "Steady Compounder"
                entry["tone"] = "good"
            elif py < -10:
                entry["tag"] = "Profit Contracting"
                entry["tone"] = "bad"
            elif ry < 0:
                entry["tag"] = "Sales Slowing"
                entry["tone"] = "warn"
            else:
                entry["tag"] = "Mixed Quarter"
                entry["tone"] = "neutral"
        if any(v is not None for k, v in entry.items() if k not in ("period", "tag", "tone")):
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

def build_xray(report: dict, scan_payload: dict | None = None, now=None) -> dict:
    """Build `report["xray"]`: 5-pillar MRI grade, Tax Radar, Institutional &
    Quarterly Earnings X-Ray, Crash Stress Lab, and Fresh-Cash Deploy Blueprint."""
    holdings = report.get("holdings") or []
    total_value = _num(report.get("total_value")) or 0.0
    policy = report.get("policy") or {}
    conc = report.get("concentration") or {}
    today = _today(now)

    if not holdings or total_value <= 0:
        return {"available": False, "reason": "Add at least one priced holding to generate Portfolio X-Ray."}

    symbols = [h["symbol"] for h in holdings if h.get("symbol")]
    mf_map = _gather_mf_backing(symbols)
    fund_map = _gather_fundamentals(symbols)

    # Enrich per-holding X-Ray rows
    xray_holdings = []
    mf_backed_val = 0.0
    mf_measured_val = 0.0
    accel_val = 0.0
    weak_earn_val = 0.0
    for h in holdings:
        sym = h["symbol"]
        val = _num(h.get("value")) or 0.0
        mf = mf_map.get(sym)
        fd = fund_map.get(sym) or {}
        if mf is not None:
            mf_measured_val += val
            if mf.get("scheme_count", 0) >= 3:
                mf_backed_val += val
        if fd.get("tone") == "good":
            accel_val += val
        elif fd.get("tone") == "bad":
            weak_earn_val += val

        # Fallback to provider annual extras if XBRL row absent
        fex = h.get("fundamental_extras") or {}
        vinfo = h.get("valuation") or {}
        rev_yoy = fd.get("rev_yoy") if fd.get("rev_yoy") is not None else _num(fex.get("rev_growth"))
        roe = fd.get("roe") if fd.get("roe") is not None else _num(fex.get("roe") or fex.get("roce"))
        de = fd.get("de") if fd.get("de") is not None else _num(fex.get("de"))
        pe = fd.get("pe") if fd.get("pe") is not None else _num(vinfo.get("pe"))

        xray_holdings.append({
            "symbol": sym,
            "name": h.get("name") or sym,
            "sector": h.get("sector") or "Unclassified",
            "weight_pct": _r(h.get("weight_pct"), 2),
            "value": _r(val),
            "score": _r(h.get("composite"), 1),
            "pnl_pct": _r(h.get("pnl_pct"), 1),
            "buy_date": h.get("buy_date"),
            "mf_schemes": mf.get("scheme_count") if mf is not None else None,
            "mf_amcs": mf.get("amc_count") if mf is not None else None,
            "mf_top": mf.get("top_schemes") if mf is not None else [],
            "rev_yoy": _r(rev_yoy, 1),
            "pat_yoy": _r(fd.get("pat_yoy"), 1),
            "opm": _r(fd.get("opm"), 1),
            "de": _r(de, 2),
            "roe": _r(roe, 1),
            "pe": _r(pe, 1),
            "period": fd.get("period"),
            "earnings_tag": fd.get("tag"),
            "earnings_tone": fd.get("tone"),
        })

    mf_backed_pct = round(100.0 * mf_backed_val / mf_measured_val, 1) if mf_measured_val > 0 else None

    tax = build_tax_radar(holdings, today)
    stress = build_stress_lab(holdings, total_value)
    deploy = build_deploy_candidates(report, scan_payload, policy)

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
        {"id": "institutional", "label": "MF Backing", "score": p_inst,
         "detail": f"{mf_backed_pct:.0f}% capital in 3+ Indian Mutual Funds" if mf_backed_pct is not None else "MF store offline"},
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
        "earnings_accel_pct": _r(100.0 * accel_val / total_value, 1) if accel_val else 0.0,
        "earnings_weak_pct": _r(100.0 * weak_earn_val / total_value, 1) if weak_earn_val else 0.0,
        "holdings": xray_holdings,
        "tax": tax,
        "stress": stress,
        "deploy": deploy,
        "share_card": share_card,
    }
