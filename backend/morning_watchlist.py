"""
Altaha Screener — Morning Watchlist Engine

Fuses pre-breakout footprints across the full ~2,300 NSE main-board universe
(down to ₹1.5 Cr/day turnover, including recent IPOs <380 sessions without
200-DMA vetoes) so awakening small/mid-cap setups are surfaced BEFORE they
break out:

  1. impulse_flag  — Prior impulse thrust -> tight dry-up / inside-bar flag at EMA20
  2. ipo_coil      — Recent listing (<=380 sessions) coiled in a tight base near high
  3. stealth_accum — Up/down volume imbalance or multi-day delivery surge in a tight box
  4. ema_pullback  — Quiet multi-day pullback resting on rising EMA20 after prior thrust
  5. vcp_catalyst  — Tightening VCP / base or order-win / bulk-deal catalyst near trigger

Every candidate carries an objective Readiness Score (0-100), exact Trigger price,
Invalidation level, Risk %, Sector Money Flow alignment, Catalyst hook, and live
session overlay (Triggered / Gap-Up / In Zone / Coiling / Extended / Invalidated)
whenever intraday quotes are available.

Pure factual observations of published NSE/NSDL exchange data — never advice.
"""
from __future__ import annotations

import datetime as dt
import math
import time
from typing import Any, Dict, List, Optional

try:
    import listings
except Exception:  # pragma: no cover
    listings = None

try:
    import tape_ideas
except Exception:  # pragma: no cover
    tape_ideas = None

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))

BUCKETS = [
    {"id": "all", "label": "All setups", "short": "All"},
    {"id": "impulse_flag", "label": "Impulse & Inside-Bar Flag", "short": "Impulse Flag"},
    {"id": "ipo_coil", "label": "IPO & Recent Listings", "short": "IPO Bases"},
    {"id": "stealth_accum", "label": "Stealth Delivery", "short": "Stealth Delivery"},
    {"id": "ema_pullback", "label": "EMA20 Dry-Up Pullback", "short": "EMA20 Pullback"},
    {"id": "vcp_catalyst", "label": "VCP & Catalysts", "short": "VCP & Catalysts"},
]

DISCLAIMER = (
    "Factual measurements of NSE price, volume, delivery, and corporate filing data. "
    "Descriptive watch list only — not investment advice."
)


def _num(x: Any) -> Optional[float]:
    try:
        v = float(x)
        return v if math.isfinite(v) else None
    except (TypeError, ValueError):
        return None


def _sym(x: Any) -> str:
    return str(x or "").strip().upper().replace(".NS", "").replace(".BO", "")


def _cap_tier(mcap_cr: Optional[float]) -> str:
    if mcap_cr is None or mcap_cr <= 0:
        return "Small/Mid"
    if mcap_cr >= 20000:
        return "Largecap"
    if mcap_cr >= 5000:
        return "Midcap"
    if mcap_cr >= 1000:
        return "Smallcap"
    return "Microcap"


def _company_name(sym: str, *fallbacks: Optional[str]) -> str:
    if listings is not None:
        try:
            return listings.company_name(sym, *fallbacks)
        except Exception:
            pass
    for fb in fallbacks:
        if fb and str(fb).strip():
            return str(fb).strip()
    return sym


def _collect_moneyflow_context() -> Dict[str, Any]:
    """Read cached Money Flow snapshot (never triggers network calls)."""
    out = {
        "tone": None, "fii_1d": None, "dii_1d": None, "fao_long_pct": None,
        "inflow_sectors": [], "sector_by_slug": {}, "sector_by_name": {},
        "leaders": {}, "as_of": None,
    }
    try:
        import money_flow as mf
        snap = mf.latest()
        if not isinstance(snap, dict) or not snap.get("available"):
            return out
        out["as_of"] = snap.get("as_of")
        latest_m = (snap.get("market") or {}).get("latest") or {}
        out["fii_1d"] = _num(latest_m.get("fii"))
        out["dii_1d"] = _num(latest_m.get("dii"))
        ins = snap.get("insights") or {}
        verd = ins.get("verdict") or {}
        out["tone"] = verd.get("tone")
        fao = ins.get("fao") or {}
        if fao.get("available") and isinstance(fao.get("fii"), dict):
            out["fao_long_pct"] = _num(fao["fii"].get("idx_long_pct"))
        for r in (ins.get("daily_sectors") or []):
            slug = str(r.get("slug") or "").strip().lower()
            short = str(r.get("short") or "").strip().lower()
            if slug:
                out["sector_by_slug"][slug] = r
            if short:
                out["sector_by_name"][short] = r
        out["inflow_sectors"] = [
            r.get("short") for r in (verd.get("inflow_leaders") or [])[:4] if r.get("short")
        ]
        for r in (ins.get("leaders") or []):
            s = _sym(r.get("symbol"))
            if s:
                out["leaders"][s] = r
    except Exception:
        pass
    return out


def _collect_special_delivery() -> Dict[str, Dict[str, Any]]:
    """Read cached Delivery Trends signals if present (no network)."""
    out: Dict[str, Dict[str, Any]] = {}
    try:
        import special
        st = special.payload()
        for r in ((st or {}).get("signals") or []) + ((st or {}).get("signals_live") or []):
            s = _sym(r.get("symbol"))
            if s and s not in out:
                out[s] = r
    except Exception:
        pass
    return out


def _collect_catalysts() -> Dict[str, Dict[str, Any]]:
    """Collect recent WOW order wins & bulk/block deals (pure local/cache)."""
    cats: Dict[str, Dict[str, Any]] = {}
    try:
        import wow_orders
        data = wow_orders.latest() if hasattr(wow_orders, "latest") else None
        for r in ((data or {}).get("rows") or [])[:60]:
            s = _sym(r.get("symbol"))
            if not s or s in cats:
                continue
            pct = _num(r.get("pct_of_mcap"))
            amt = _num(r.get("order_cr"))
            label = f"Order win ₹{amt:,.0f} Cr" if amt else "Material order win"
            if pct:
                label += f" ({pct:.1f}% of mcap)"
            cats[s] = {"kind": "order", "text": label, "score": 12.0}
    except Exception:
        pass
    try:
        import deals
        dd = deals.latest() if hasattr(deals, "latest") else None
        for r in ((dd or {}).get("rows") or [])[:80]:
            s = _sym(r.get("symbol"))
            if not s or s in cats:
                continue
            side = str(r.get("side") or r.get("action") or "").upper()
            if "BUY" in side or side == "B":
                val = _num(r.get("value_cr"))
                cats[s] = {
                    "kind": "deal",
                    "text": f"Bulk/block inflow ₹{val:,.1f} Cr" if val else "Recent bulk/block activity",
                    "score": 9.0,
                }
    except Exception:
        pass
    return cats


def _fundamental_map(payload: Optional[dict]) -> Dict[str, Dict[str, Any]]:
    """Index factor_universe / rankings rows for bonus context (never a veto)."""
    out: Dict[str, Dict[str, Any]] = {}
    if not isinstance(payload, dict):
        return out
    for key in ("factor_universe", "rankings"):
        for r in (payload.get(key) or []):
            if not isinstance(r, dict):
                continue
            s = _sym(r.get("symbol"))
            if not s or s in out:
                continue
            out[s] = r
    return out


def _sector_flow_for(sector: Optional[str], slug: Optional[str], mf_ctx: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    if slug and slug.lower() in mf_ctx["sector_by_slug"]:
        return mf_ctx["sector_by_slug"][slug.lower()]
    if not sector:
        return None
    sec_l = sector.strip().lower()
    if sec_l in mf_ctx["sector_by_name"]:
        return mf_ctx["sector_by_name"][sec_l]
    for k, v in mf_ctx["sector_by_name"].items():
        if k in sec_l or sec_l in k:
            return v
    return None


def _score_candidate(row: Dict[str, Any]) -> Dict[str, Any]:
    """
    Transparent 0-100 Readiness Score across 5 objective pillars:
      · proximity_coil (0-25): closeness to trigger + tightness of coil + inside bar
      · smart_money    (0-25): up/down volume ratio + 5D delivery surge + streak
      · momentum_rs    (0-20): 20D/60D strength & proximity to 52W high (works for young IPOs)
      · catalyst_qual  (0-15): order win / deal / earnings / Altaha Score (bonus only)
      · sector_flow    (0-15): daily sector money flow confluence
    """
    away = _num(row.get("away_pct"))
    coil_w = _num(row.get("coil_width_pct"))
    inside = bool(row.get("inside_bar"))
    coil_ratio = _num(row.get("coil_ratio"))

    # 1. Proximity & Coil Tightness (0-25)
    prox = 10.0
    if away is not None:
        if away <= 1.2:
            prox = 14.0
        elif away <= 2.5:
            prox = 11.5
        elif away <= 3.8:
            prox = 8.5
        else:
            prox = 5.0
    tight = 5.0
    if coil_w is not None:
        if coil_w <= 5.5:
            tight = 9.0
        elif coil_w <= 9.0:
            tight = 7.0
        elif coil_w <= 13.0:
            tight = 4.5
        else:
            tight = 2.5
    if inside:
        tight += 2.0
    if coil_ratio is not None and coil_ratio <= 0.80:
        tight += 1.5
    p_coil = min(25.0, round(prox + tight, 1))

    # 2. Smart-Money Footprint (0-25)
    ud = _num(row.get("up_dn_vol")) or 0.0
    deliv_x = _num(row.get("deliv_mult")) or 0.0
    streak = int(row.get("deliv_streak") or 0)
    sm = 4.0
    if ud >= 4.0:
        sm += 11.0
    elif ud >= 2.2:
        sm += 8.0
    elif ud >= 1.5:
        sm += 5.0
    if deliv_x >= 2.0:
        sm += 9.0
    elif deliv_x >= 1.4:
        sm += 6.5
    elif deliv_x >= 1.15:
        sm += 3.5
    if streak >= 2:
        sm += min(3.0, streak * 1.0)
    p_smart = min(25.0, round(sm, 1))

    # 3. Relative Strength & Trend (0-20)
    ret20 = _num(row.get("ret20d_pct"))
    from_hi = _num(row.get("from_high_pct"))
    leader = _num(row.get("leader_score"))
    rs = 6.0
    if ret20 is not None:
        if ret20 >= 12.0:
            rs += 7.0
        elif ret20 >= 5.0:
            rs += 5.0
        elif ret20 >= 0.0:
            rs += 2.5
    if from_hi is not None:
        if from_hi <= 5.0:
            rs += 6.0
        elif from_hi <= 12.0:
            rs += 4.5
        elif from_hi <= 20.0:
            rs += 2.5
    if leader is not None and leader >= 70:
        rs += 3.0
    p_rs = min(20.0, round(rs, 1))

    # 4. Catalyst & Quality Bonus (0-15, never vetoes low-score rockets)
    altaha = _num(row.get("altaha_score"))
    cat = row.get("catalyst")
    cq = 3.0
    if cat:
        cq += 7.0
    if altaha is not None:
        if altaha >= 75:
            cq += 5.5
        elif altaha >= 60:
            cq += 3.5
        elif altaha >= 45:
            cq += 2.0
    if row.get("is_ipo"):
        cq += 2.0
    p_cat = min(15.0, round(cq, 1))

    # 5. Sector Money Flow Alignment (0-15)
    sf_verdict = str(row.get("sector_verdict") or "").lower()
    sf_score = _num(row.get("sector_daily_score"))
    sf = 6.0
    if "confirmed inflow" in sf_verdict:
        sf = 15.0
    elif "early rotation" in sf_verdict or "improving" in sf_verdict:
        sf = 12.5
    elif sf_score is not None:
        sf = max(3.0, min(14.0, sf_score * 0.15))
    elif "distrib" in sf_verdict:
        sf = 3.0
    p_sf = min(15.0, round(sf, 1))

    total = min(99, max(25, round(p_coil + p_smart + p_rs + p_cat + p_sf)))
    return {
        "readiness": int(total),
        "parts": {
            "coil": p_coil,
            "smart_money": p_smart,
            "strength": p_rs,
            "catalyst": p_cat,
            "sector_flow": p_sf,
        },
    }


def _apply_live_overlay(rows: List[Dict[str, Any]], quotes: Optional[Dict[str, Dict[str, Any]]]) -> int:
    """Attach live Dhan LTP, day move, and breakout state without mutating EOD trigger."""
    if not quotes:
        return 0
    triggered_n = 0
    for r in rows:
        q = quotes.get(r["symbol"])
        if not q:
            continue
        ltp = _num(q.get("ltp") or q.get("price"))
        if ltp is None or ltp <= 0:
            continue
        chg = _num(q.get("change_pct"))
        rvol = _num(q.get("rvol"))
        op = _num(q.get("open"))
        trig = _num(r.get("trigger"))
        stop = _num(r.get("stop"))
        dn = r.get("direction") == "DOWN"

        state = "coiling"
        state_label = "Coiling"
        if trig and trig > 0:
            if not dn:
                if stop and ltp <= stop:
                    state, state_label = "invalidated", "Below stop"
                elif ltp >= trig * 1.06:
                    state, state_label = "extended", "Extended >6%"
                    triggered_n += 1
                elif op and op >= trig * 1.025 and ltp >= trig:
                    state, state_label = "gap_up", "Gap above trigger"
                    triggered_n += 1
                elif ltp >= trig:
                    state, state_label = "triggered", "Above trigger"
                    triggered_n += 1
                elif (trig - ltp) / trig * 100.0 <= 1.2:
                    state, state_label = "in_zone", "At trigger"
            else:
                if ltp <= trig:
                    state, state_label = "triggered", "Below breakdown"
                    triggered_n += 1
                elif (ltp - trig) / trig * 100.0 <= 1.2:
                    state, state_label = "in_zone", "At support"

        r["live"] = {
            "ltp": round(ltp, 2),
            "change_pct": round(chg, 2) if chg is not None else None,
            "rvol": round(rvol, 1) if rvol is not None else None,
            "state": state,
            "label": state_label,
            "away_pct": round(((trig - ltp) / ltp * 100.0) if (trig and not dn) else ((ltp - trig) / ltp * 100.0 if trig else 0.0), 2) if trig else None,
        }
    return triggered_n


def _format_brief(as_of: str, backdrop: Dict[str, Any], rows: List[Dict[str, Any]]) -> str:
    lines = [f"Altaha Morning Watchlist ({as_of or 'Latest Close'})"]
    b_parts = []
    if backdrop.get("money_flow_tone"):
        b_parts.append(str(backdrop["money_flow_tone"]))
    if backdrop.get("fao_long_pct") is not None:
        b_parts.append(f"FII F&O Long {backdrop['fao_long_pct']:.1f}%")
    if backdrop.get("inflow_sectors"):
        b_parts.append("Inflow: " + ", ".join(backdrop["inflow_sectors"][:3]))
    if b_parts:
        lines.append(" · ".join(b_parts))
    lines.append("")
    for r in rows[:10]:
        trig = f"₹{r['trigger']:,.2f}" if r.get("trigger") else "—"
        stop = f"₹{r['stop']:,.2f}" if r.get("stop") else "—"
        away = f"{r['away_pct']:.1f}% away" if r.get("away_pct") is not None else ""
        lines.append(
            f"• {r['symbol']} [{r['setup_label']}] · Close ₹{r['price']:,.2f} · "
            f"Trigger {trig} ({away}) · Stop {stop} · Readiness {r['readiness']}"
        )
    lines.append("")
    lines.append("Factual exchange data only · altahascreener.in")
    return "\n".join(lines)


def build(
    payload: Optional[dict] = None,
    *,
    limit: int = 30,
    include_short: bool = False,
    live_quotes: Optional[Dict[str, Dict[str, Any]]] = None,
    market_open: bool = False,
    regime: Optional[dict] = None,
    mf_ctx: Optional[Dict[str, Any]] = None,
    special_map: Optional[Dict[str, Dict[str, Any]]] = None,
    catalysts_map: Optional[Dict[str, Dict[str, Any]]] = None,
    breakouts_near: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Build the unified Morning Watchlist payload. Never raises; degrades
    gracefully when optional feeds are absent.
    """
    payload = payload or {}
    mf_ctx = _collect_moneyflow_context() if mf_ctx is None else mf_ctx
    special_map = _collect_special_delivery() if special_map is None else special_map
    catalysts_map = _collect_catalysts() if catalysts_map is None else catalysts_map
    fund_map = _fundamental_map(payload)

    snaps: Dict[str, Dict[str, Any]] = {}
    if tape_ideas is not None:
        try:
            snaps = tape_ideas.available_snaps(payload) or {}
        except Exception:
            snaps = {}

    if breakouts_near is None:
        try:
            import breakouts
            bs = breakouts.status()
            breakouts_near = list((bs or {}).get("near") or [])
        except Exception:
            breakouts_near = []

    candidates: Dict[str, Dict[str, Any]] = {}
    as_of_dates: List[str] = []

    def _enrich_and_put(sym: str, base: Dict[str, Any], priority: int) -> None:
        if not sym or (listings is not None and listings.is_sme(sym)):
            return
        prev = candidates.get(sym)
        if prev is not None and prev["_prio"] >= priority:
            return
        f = fund_map.get(sym) or {}
        mf_ldr = mf_ctx["leaders"].get(sym) or {}
        sp = special_map.get(sym) or {}
        cat = catalysts_map.get(sym)

        sector = base.get("sector") or f.get("sector") or sp.get("sector")
        slug = mf_ldr.get("slug")
        sf = _sector_flow_for(sector, slug, mf_ctx)

        mcap = _num(f.get("market_cap_cr") or f.get("mcap_cr") or (f.get("fundamentals") or {}).get("market_cap_cr"))
        altaha_sc = _num(f.get("score") or f.get("composite") or mf_ldr.get("altaha_score"))
        deliv_mult = _num(base.get("deliv_mult")) or _num(mf_ldr.get("deliv_val_ratio")) or _num(sp.get("delivery_mult") or sp.get("mult"))
        deliv_pct = _num(base.get("deliv_pct")) or _num(mf_ldr.get("deliv_5d")) or _num(sp.get("delivery_pct"))
        deliv_streak = int(mf_ldr.get("deliv_streak") or 0)
        turnover_cr = _num(base.get("turnover_cr")) or _num(f.get("avg_turnover_cr"))

        row = {
            "_prio": priority,
            "symbol": sym,
            "name": _company_name(sym, base.get("name"), f.get("name")),
            "sector": sector,
            "sector_slug": (sf or {}).get("slug") or slug,
            "sector_short": (sf or {}).get("short") or sector,
            "sector_verdict": (sf or {}).get("confluence") or mf_ldr.get("sector_confluence"),
            "sector_daily_score": _num((sf or {}).get("daily_score")),
            "bucket": base["bucket"],
            "setup_label": base["setup_label"],
            "direction": base.get("direction", "UP"),
            "price": round(float(base["price"]), 2),
            "trigger": round(float(base["trigger"]), 2) if _num(base.get("trigger")) else None,
            "stop": round(float(base["stop"]), 2) if _num(base.get("stop")) else None,
            "away_pct": round(float(base["away_pct"]), 2) if _num(base.get("away_pct")) is not None else None,
            "risk_pct": round(float(base["risk_pct"]), 1) if _num(base.get("risk_pct")) is not None else None,
            "coil_width_pct": _num(base.get("coil_width_pct")),
            "coil_ratio": _num(base.get("coil_ratio")),
            "inside_bar": bool(base.get("inside_bar")),
            "up_dn_vol": _num(base.get("up_dn_vol")),
            "deliv_mult": round(deliv_mult, 2) if deliv_mult is not None else None,
            "deliv_pct": round(deliv_pct, 1) if deliv_pct is not None else None,
            "deliv_streak": deliv_streak,
            "chg1d_pct": _num(base.get("chg1d_pct")),
            "ret5d_pct": _num(base.get("ret5d_pct")),
            "ret20d_pct": _num(base.get("ret20d_pct")),
            "from_high_pct": _num(base.get("from_high_pct")),
            "turnover_cr": round(turnover_cr, 1) if turnover_cr is not None else None,
            "market_cap_cr": round(mcap, 0) if mcap is not None else None,
            "cap_tier": _cap_tier(mcap),
            "altaha_score": round(altaha_sc) if altaha_sc is not None else None,
            "leader_score": _num(base.get("leader_score")) or _num((f.get("leader") or {}).get("score")),
            "is_ipo": bool(base.get("is_ipo")),
            "sessions": base.get("sessions"),
            "catalyst": (cat["text"] if cat else base.get("catalyst")),
            "detail": base.get("detail") or "",
            "closes": base.get("closes") or mf_ldr.get("closes") or [],
            "source": base.get("source") or "tape",
            "live": None,
        }
        sc = _score_candidate(row)
        row["readiness"] = sc["readiness"]
        row["score_parts"] = sc["parts"]
        candidates[sym] = row

    # ── Source 1: Full-universe pure-tape snapshots (₹1.5 Cr+, IPOs included!) ──
    for sym_raw, s in snaps.items():
        if not isinstance(s, dict):
            continue
        sym = _sym(sym_raw or s.get("symbol"))
        px = _num(s.get("price"))
        if not sym or not px or px <= 0:
            continue
        if s.get("asof"):
            as_of_dates.append(str(s["asof"]))

        pb = s.get("pre_breakout")
        htf = s.get("htf")
        cb = s.get("coil_break")
        ep = s.get("ema_pullback")
        em = s.get("emerging_rocket")
        deliv = s.get("delivery") or {}
        sig = s.get("signals") or {}
        sessions = s.get("sessions")
        listed_dt = s.get("listed")
        is_ipo = bool((em or {}).get("young"))
        if not is_ipo and listed_dt and s.get("asof"):
            try:
                span_d = (dt.date.fromisoformat(str(s["asof"])[:10]) - dt.date.fromisoformat(str(listed_dt)[:10])).days
                is_ipo = 0 <= span_d <= 730
            except ValueError:
                is_ipo = False

        # Prefer explicit pre_breakout setup (catches BEFORE the big move!)
        if isinstance(pb, dict) and _num(pb.get("trigger")):
            _enrich_and_put(sym, {
                "name": s.get("name"), "sector": s.get("sector"),
                "bucket": pb["bucket"], "setup_label": pb["label"],
                "price": px, "trigger": pb["trigger"], "stop": pb["stop"],
                "away_pct": pb.get("away_pct"), "risk_pct": pb.get("risk_pct"),
                "coil_width_pct": pb.get("coil_width_pct") or s.get("coil10_w"),
                "coil_ratio": s.get("coil_ratio"), "inside_bar": pb.get("inside_bar"),
                "up_dn_vol": s.get("up_dn_vol_20"),
                "deliv_mult": deliv.get("mult"), "deliv_pct": deliv.get("pct"),
                "chg1d_pct": s.get("chg1d_pct"), "ret5d_pct": s.get("ret5d_pct"),
                "ret20d_pct": s.get("ret20d_pct"), "from_high_pct": s.get("from_high_pct"),
                "turnover_cr": max(_num(s.get("turnover_20d_cr")) or 0.0, _num(s.get("turnover_today_cr")) or 0.0),
                "is_ipo": is_ipo, "sessions": sessions,
                "detail": pb.get("detail") or "",
                "closes": s.get("closes_20") or [],
                "source": "tape_pre",
            }, priority=5)
        elif isinstance(htf, dict) and htf.get("state") == "ready" and _num(htf.get("trigger")):
            trig = float(htf["trigger"])
            stop = float(htf.get("stop_anchor") or round(px * 0.94, 2))
            away = max(0.0, (trig / px - 1.0) * 100.0)
            _enrich_and_put(sym, {
                "name": s.get("name"), "sector": s.get("sector"),
                "bucket": "impulse_flag", "setup_label": htf.get("label") or "Dry-Up Flag Ready",
                "price": px, "trigger": trig, "stop": stop,
                "away_pct": away, "risk_pct": max(1.5, (trig - stop) / max(trig, 1e-6) * 100.0),
                "coil_width_pct": s.get("coil10_w"), "coil_ratio": s.get("coil_ratio"),
                "inside_bar": bool(s.get("inside_bar")), "up_dn_vol": s.get("up_dn_vol_20"),
                "deliv_mult": deliv.get("mult"), "deliv_pct": deliv.get("pct"),
                "chg1d_pct": s.get("chg1d_pct"), "ret5d_pct": s.get("ret5d_pct"),
                "ret20d_pct": s.get("ret20d_pct"), "from_high_pct": s.get("from_high_pct"),
                "turnover_cr": max(_num(s.get("turnover_20d_cr")) or 0.0, _num(s.get("turnover_today_cr")) or 0.0),
                "is_ipo": is_ipo, "sessions": sessions,
                "detail": f"+{htf.get('thrust_pct', 0)}% thrust → {htf.get('flag_days', 2)}d volume dry-up",
                "closes": s.get("closes_20") or [],
                "source": "tape_htf",
            }, priority=4)
        elif isinstance(cb, dict) and cb.get("kind") in ("watch", "retest") and _num(cb.get("trigger")):
            trig = float(cb["trigger"])
            stop = float(cb.get("stop_anchor") or round(px * 0.94, 2))
            away = max(0.0, (trig / px - 1.0) * 100.0)
            if away <= 4.5:
                _enrich_and_put(sym, {
                    "name": s.get("name"), "sector": s.get("sector"),
                    "bucket": "ipo_coil" if is_ipo else "vcp_catalyst",
                    "setup_label": cb.get("label") or "VCP Forming",
                    "price": px, "trigger": trig, "stop": stop,
                    "away_pct": away, "risk_pct": max(1.5, (trig - stop) / max(trig, 1e-6) * 100.0),
                    "coil_width_pct": cb.get("coil_width_pct") or s.get("coil10_w"),
                    "coil_ratio": s.get("coil_ratio"), "inside_bar": bool(s.get("inside_bar")),
                    "up_dn_vol": s.get("up_dn_vol_20"),
                    "deliv_mult": deliv.get("mult"), "deliv_pct": deliv.get("pct"),
                    "chg1d_pct": s.get("chg1d_pct"), "ret5d_pct": s.get("ret5d_pct"),
                    "ret20d_pct": s.get("ret20d_pct"), "from_high_pct": s.get("from_high_pct"),
                    "turnover_cr": max(_num(s.get("turnover_20d_cr")) or 0.0, _num(s.get("turnover_today_cr")) or 0.0),
                    "is_ipo": is_ipo, "sessions": sessions,
                    "detail": f"{cb.get('coil_days', 15)}d base · {round(away, 1)}% to trigger",
                    "closes": s.get("closes_20") or [],
                    "source": "tape_vcp",
                }, priority=4)
        elif isinstance(ep, dict) and _num(ep.get("trigger")):
            trig = float(ep["trigger"])
            stop = float(ep.get("stop_anchor") or round(px * 0.945, 2))
            away = max(0.0, (trig / px - 1.0) * 100.0)
            if away <= 4.5:
                _enrich_and_put(sym, {
                    "name": s.get("name"), "sector": s.get("sector"),
                    "bucket": "ema_pullback", "setup_label": ep.get("label") or "EMA20 Turn-Up",
                    "price": px, "trigger": trig, "stop": stop,
                    "away_pct": away, "risk_pct": max(1.5, (trig - stop) / max(trig, 1e-6) * 100.0),
                    "coil_width_pct": s.get("coil10_w"), "coil_ratio": s.get("coil_ratio"),
                    "inside_bar": bool(s.get("inside_bar")), "up_dn_vol": s.get("up_dn_vol_20"),
                    "deliv_mult": deliv.get("mult"), "deliv_pct": deliv.get("pct"),
                    "chg1d_pct": s.get("chg1d_pct"), "ret5d_pct": s.get("ret5d_pct"),
                    "ret20d_pct": s.get("ret20d_pct"), "from_high_pct": s.get("from_high_pct"),
                    "turnover_cr": max(_num(s.get("turnover_20d_cr")) or 0.0, _num(s.get("turnover_today_cr")) or 0.0),
                    "is_ipo": is_ipo, "sessions": sessions,
                    "detail": f"Resting {ep.get('dist_ema20_pct', 0):+.1f}% from rising EMA20",
                    "closes": s.get("closes_20") or [],
                    "source": "tape_ema",
                }, priority=3)
        elif sig.get("silent") or sig.get("sustained") or (deliv.get("mult") or 0) >= 1.5:
            trig = float(_num(s.get("high20")) or px * 1.02)
            away = max(0.0, (trig / px - 1.0) * 100.0)
            if away <= 5.0 and (_num(s.get("chg1d_pct")) or 0.0) <= 5.5:
                stop = float(_num(s.get("low5")) or round(px * 0.94, 2))
                _enrich_and_put(sym, {
                    "name": s.get("name"), "sector": s.get("sector"),
                    "bucket": "stealth_accum", "setup_label": "Quiet Delivery Accumulation",
                    "price": px, "trigger": trig, "stop": stop,
                    "away_pct": away, "risk_pct": max(1.5, (trig - stop) / max(trig, 1e-6) * 100.0),
                    "coil_width_pct": s.get("coil10_w"), "coil_ratio": s.get("coil_ratio"),
                    "inside_bar": bool(s.get("inside_bar")), "up_dn_vol": s.get("up_dn_vol_20"),
                    "deliv_mult": deliv.get("mult"), "deliv_pct": deliv.get("pct"),
                    "chg1d_pct": s.get("chg1d_pct"), "ret5d_pct": s.get("ret5d_pct"),
                    "ret20d_pct": s.get("ret20d_pct"), "from_high_pct": s.get("from_high_pct"),
                    "turnover_cr": max(_num(s.get("turnover_20d_cr")) or 0.0, _num(s.get("turnover_today_cr")) or 0.0),
                    "is_ipo": is_ipo, "sessions": sessions,
                    "detail": "Sustained delivery participation inside range",
                    "closes": s.get("closes_20") or [],
                    "source": "tape_accum",
                }, priority=3)

    # ── Source 1b: 08:00 IST NSE bhavcopy momentum watchlist (morning.py cached only, no thread spawn) ──
    try:
        import morning as _am
        am_feed = getattr(_am, "_snapshot", None)
        if am_feed is None:
            _p = getattr(_am, "ROOT", None)
            if _p is not None and (_p / "latest.json").exists():
                import json as _json
                am_feed = _json.loads((_p / "latest.json").read_bytes())
        if isinstance(am_feed, dict) and am_feed.get("status") == "ready":
            if am_feed.get("asof"):
                as_of_dates.append(str(am_feed["asof"]))
            for mr in (am_feed.get("rows") or [])[:25]:
                sym = _sym(mr.get("symbol"))
                px = _num(mr.get("close"))
                hi = _num(mr.get("high"))
                lo = _num(mr.get("low"))
                if not sym or not px or px <= 0:
                    continue
                trig = round(max(hi or px, px * 1.003), 2)
                stop = round(max(lo or px * 0.945, px * 0.935), 2)
                away = max(0.0, (trig / px - 1.0) * 100.0)
                _enrich_and_put(sym, {
                    "name": mr.get("name"), "sector": None,
                    "bucket": "stealth_accum",
                    "setup_label": "08:00 IST Volume Leader",
                    "price": px, "trigger": trig, "stop": stop,
                    "away_pct": away, "risk_pct": max(1.5, (trig - stop) / max(trig, 1e-6) * 100.0),
                    "up_dn_vol": _num(mr.get("sustained_x")) or _num(mr.get("volume_x")),
                    "chg1d_pct": _num(mr.get("day_pct")),
                    "turnover_cr": _num(mr.get("turnover_cr")),
                    "detail": (
                        f"08:00 IST scan · {mr.get('volume_x', '—')}× vol "
                        f"(2d sustained {mr.get('sustained_x', '—')}×) · {mr.get('hits4', 0)} sessions ≥+4% from open"
                    ),
                    "source": "morning_8am",
                }, priority=4)
    except Exception:
        pass

    # ── Source 2: Money Flow tight-range delivery leaders (works immediately on Day 1!) ──
    for sym, ldr in mf_ctx["leaders"].items():
        closes = ldr.get("closes") or []
        px = _num(closes[-1]) if closes else _num((fund_map.get(sym) or {}).get("price"))
        rng10 = _num(ldr.get("range10"))
        near_hi = _num(ldr.get("near_high"))  # negative pct below 20D high, e.g. -1.8
        d_mult = _num(ldr.get("deliv_val_ratio")) or _num(ldr.get("deliv_ratio"))
        if not px or px <= 0:
            continue
        if (rng10 is not None and rng10 <= 9.0) or (near_hi is not None and near_hi >= -4.0 and (d_mult or 0) >= 1.3):
            hi = max(closes[-10:]) if len(closes) >= 3 else px * 1.015
            lo = min(closes[-10:]) if len(closes) >= 3 else px * 0.945
            trig = max(hi, px * 1.005)
            away = max(0.0, (trig / px - 1.0) * 100.0)
            stop = max(lo * 0.995, px * 0.94)
            _enrich_and_put(sym, {
                "sector": None, "bucket": "stealth_accum",
                "setup_label": ldr.get("tag") or "Delivery Accumulation Coil",
                "price": px, "trigger": trig, "stop": stop,
                "away_pct": away, "risk_pct": max(1.5, (trig - stop) / max(trig, 1e-6) * 100.0),
                "coil_width_pct": rng10, "deliv_mult": d_mult, "deliv_pct": _num(ldr.get("deliv_5d")),
                "ret5d_pct": _num(ldr.get("chg_5d")),
                "detail": f"5D delivery {ldr.get('deliv_5d', '—')}% · {ldr.get('deliv_streak', 0)}d streak · {rng10:.1f}% 10D range"
                          if rng10 is not None else "High delivery accumulation near 20D high",
                "closes": closes, "source": "moneyflow",
            }, priority=3)

    # ── Source 3: leaders.py breakout_watch (VCP Launchpad & Base Turnaround) ──
    for w in (payload.get("breakout_watch") or []):
        sym = _sym(w.get("symbol"))
        top = _num(w.get("top"))
        away = _num(w.get("to_top_pct"))
        if not sym or not top or away is None:
            continue
        px = round(top / (1.0 + away / 100.0), 2)
        low = _num(w.get("low")) or round(px * 0.94, 2)
        stop = max(low, round(px * 0.935, 2))
        _enrich_and_put(sym, {
            "name": w.get("name"), "sector": w.get("sector"),
            "bucket": "vcp_catalyst", "setup_label": w.get("pattern") or "VCP Launchpad",
            "price": px, "trigger": top, "stop": stop,
            "away_pct": away, "risk_pct": max(1.5, (top - stop) / max(top, 1e-6) * 100.0),
            "coil_width_pct": _num(w.get("width_pct")),
            "turnover_cr": _num(w.get("turnover_cr")),
            "leader_score": _num(w.get("leader")),
            "catalyst": w.get("catalyst"),
            "detail": f"{w.get('base', 40)}d {w.get('pattern') or 'base'} · {away:.1f}% below ₹{top:,.2f}",
            "source": "vcp_watch",
        }, priority=2)

    # ── Source 4: breakouts.py near (bullish by default; bearish only if include_short) ──
    for b in (breakouts_near or []):
        sym = _sym(b.get("symbol"))
        direction = str(b.get("dir") or "UP").upper()
        if direction == "DOWN" and not include_short:
            continue
        lvl = _num(b.get("level"))
        away = _num(b.get("away_pct"))
        if not sym or not lvl or away is None or away > 3.5:
            continue
        px = round(lvl / (1.0 + away / 100.0), 2) if direction == "UP" else round(lvl * (1.0 + away / 100.0), 2)
        stop = round(px * (0.945 if direction == "UP" else 1.055), 2)
        kind = str(b.get("kind") or "BASE")
        lbl = ("52W High Test" if kind == "HIGH52" else "Base Breakdown Watch" if direction == "DOWN" else "Multi-Week Base")
        _enrich_and_put(sym, {
            "name": b.get("name"), "sector": b.get("sector"),
            "bucket": "vcp_catalyst", "setup_label": lbl, "direction": direction,
            "price": px, "trigger": lvl, "stop": stop,
            "away_pct": away, "risk_pct": 5.5,
            "coil_width_pct": _num(b.get("width_pct")),
            "detail": f"{b.get('sessions', '')}d base · {away:.1f}% from ₹{lvl:,.2f}".strip(),
            "source": "breakouts_near",
        }, priority=1)

    rows = list(candidates.values())
    for r in rows:
        r.pop("_prio", None)

    # Sort: highest Readiness Score first, then closest to trigger, then symbol
    rows.sort(key=lambda r: (
        -r["readiness"],
        r["away_pct"] if r.get("away_pct") is not None else 99.0,
        r["symbol"],
    ))
    rows = rows[:max(1, min(int(limit or 30), 60))]

    triggered_live = _apply_live_overlay(rows, live_quotes)

    as_of = max(as_of_dates) if as_of_dates else (mf_ctx.get("as_of") or dt.datetime.now(IST).date().isoformat())
    counts = {
        "total": len(rows),
        "impulse_flag": sum(1 for r in rows if r["bucket"] == "impulse_flag"),
        "ipo_coil": sum(1 for r in rows if r["bucket"] == "ipo_coil" or r.get("is_ipo")),
        "stealth_accum": sum(1 for r in rows if r["bucket"] == "stealth_accum"),
        "ema_pullback": sum(1 for r in rows if r["bucket"] == "ema_pullback"),
        "vcp_catalyst": sum(1 for r in rows if r["bucket"] == "vcp_catalyst"),
        "triggered_live": triggered_live,
        "small_mid": sum(1 for r in rows if r.get("cap_tier") in ("Smallcap", "Midcap", "Microcap", "Small/Mid")),
        "catalyst_backed": sum(1 for r in rows if r.get("catalyst")),
    }
    backdrop = {
        "regime": (regime or {}).get("label") if isinstance(regime, dict) else None,
        "regime_ok": (regime or {}).get("ok") if isinstance(regime, dict) else None,
        "money_flow_tone": mf_ctx.get("tone"),
        "fii_cash_cr": mf_ctx.get("fii_1d"),
        "dii_cash_cr": mf_ctx.get("dii_1d"),
        "fao_long_pct": mf_ctx.get("fao_long_pct"),
        "inflow_sectors": mf_ctx.get("inflow_sectors") or [],
    }
    return {
        "available": bool(rows),
        "as_of": as_of,
        "scanned_at": payload.get("scanned_at"),
        "market_open": bool(market_open),
        "backdrop": backdrop,
        "counts": counts,
        "buckets": BUCKETS,
        "rows": rows,
        "brief_text": _format_brief(as_of, backdrop, rows),
        "disclaimer": DISCLAIMER,
    }


def featured_symbols(payload: Optional[dict] = None, limit: int = 20) -> List[str]:
    """Return top Morning Watchlist symbols for /watchlist/featured."""
    try:
        res = build(payload, limit=limit, include_short=False)
        return [r["symbol"] for r in (res.get("rows") or [])[:limit]]
    except Exception:
        return []
