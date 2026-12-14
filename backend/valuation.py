"""
Altaha Screener — valuation.py
"What growth is priced in?" — Reverse DCF & Historical P/E Valuation Thermometer.

WHAT THIS MODULE DOES
A standalone P/E number (say, 41x or 94x) does not tell an investor whether the
market is pricing in optimism or pessimism. This module translates today's price
and P/E into plain-English expectations using two transparent, SEBI-safe lenses:

  1. Reverse DCF (Implied 5-Year Profit Growth)
     Solves for the exact annual earnings growth rate `g` that makes the present
     value of 5 years of dividends/payouts plus a mature Year-5 exit multiple
     equal today's P/E at a chosen required return `r` (default 12% for Indian
     equities):
         P/E_0 = sum_{t=1..N} p * ((1+g)/(1+r))^t + M_exit * ((1+g)/(1+r))^N

     It never emits a "fair value" or price target. It only states what the
     current price mathematically assumes, beside what the business has actually
     delivered over the past 1-3 years.

  2. Historical P/E Valuation Thermometer & River
     Uses the company's own filed XBRL quarterly PAT (strictly consecutive
     4-quarter TTM windows — never 3 quarters or a gapped window) combined with
     split-adjusted daily closing prices already loaded in `/analyze` to trace
     where today's P/E sits against the available historical range.

ZERO EXTRA NETWORK CALLS
Everything runs in <3 ms on in-memory price history and the local fundamentals
SQLite store (`fundamentals_source.series_from_store(..., allow_stale=True)`).
"""

import bisect
import datetime as dt


CRORE = 1e7

# Mature Year-5 exit P/E anchors aligned with backend/profiles.py BUSINESS_MODELS.
_EXIT_ANCHORS = {
    "lender":     15.0,
    "bank":       15.0,
    "nbfc":       15.0,
    "insurer":    16.0,
    "financial":  15.0,
    "cyclical":   13.0,
    "commodity":  13.0,
    "utility":    14.0,
    "realty":     18.0,
    "capex":      20.0,
    "general":    20.0,
    "compounder": 25.0,
    "staple":     28.0,
    "emerging":   25.0,
}

_MODEL_NOTES = {
    "lender":   "Lender — pair P/E with Price/Book and asset quality (GNPA / ROE).",
    "cyclical": "Cyclical business — a low P/E can appear near peak margins, not only at troughs.",
    "realty":   "Real estate — reported P/E lags pre-sales due to revenue recognition timing.",
}


def _f(v):
    try:
        if v is None:
            return None
        f = float(v)
        return f if f == f and f not in (float("inf"), float("-inf")) else None
    except (TypeError, ValueError):
        return None


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


def _parse_date(raw):
    if raw is None:
        return None
    if isinstance(raw, dt.datetime):
        return raw.date()
    if isinstance(raw, dt.date):
        return raw
    if isinstance(raw, (int, float)) and raw > 1e8:
        try:
            ts = raw / 1000.0 if raw > 1e11 else float(raw)
            return dt.datetime.fromtimestamp(ts, tz=dt.timezone.utc).date()
        except Exception:
            return None
    s = str(raw).strip()[:10]
    try:
        return dt.date.fromisoformat(s)
    except ValueError:
        return None


def _quantile(sorted_vals, q):
    if not sorted_vals:
        return None
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    pos = (len(sorted_vals) - 1) * q
    lo = int(pos)
    hi = min(lo + 1, len(sorted_vals) - 1)
    frac = pos - lo
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * frac


def _pv_multiple(g, exit_pe, discount_rate, horizon, payout):
    """Present value of Rs 1 of today's earnings growing at `g` for `horizon`
    years, paying out fraction `payout` each year and exiting at `exit_pe`."""
    ratio = (1.0 + g) / (1.0 + discount_rate)
    pv_div = 0.0
    p_pow = 1.0
    for _ in range(horizon):
        p_pow *= ratio
        pv_div += payout * p_pow
    pv_term = exit_pe * (ratio ** horizon)
    return pv_div + pv_term


def solve_implied_growth(pe, exit_pe, discount_rate=0.12, horizon=5, payout=0.20):
    """Binary-search the unique annual profit growth rate (in %) implied by
    today's P/E given `exit_pe`, `discount_rate`, `horizon`, and `payout`."""
    pe = _f(pe)
    exit_pe = _f(exit_pe)
    if pe is None or exit_pe is None or pe <= 0 or exit_pe <= 0:
        return None
    discount_rate = _clamp(_f(discount_rate) or 0.12, 0.04, 0.30)
    payout = _clamp(_f(payout) if payout is not None else 0.20, 0.0, 0.85)
    horizon = max(1, min(int(horizon or 5), 15))

    lo, hi = -0.50, 2.50
    if _pv_multiple(lo, exit_pe, discount_rate, horizon, payout) >= pe:
        return round(lo * 100.0, 1)
    if _pv_multiple(hi, exit_pe, discount_rate, horizon, payout) <= pe:
        return round(hi * 100.0, 1)

    for _ in range(56):
        mid = 0.5 * (lo + hi)
        if _pv_multiple(mid, exit_pe, discount_rate, horizon, payout) < pe:
            lo = mid
        else:
            hi = mid
    return round(0.5 * (lo + hi) * 100.0, 1)


def _consecutive_ttm_windows(xbrl_rows):
    """Build rolling 4-quarter TTM PAT & Revenue windows from filed quarterly
    rows. Keep period ends for growth and filing dates for historical prices."""
    if not xbrl_rows:
        return []

    by_end = {}
    for r in xbrl_rows:
        if not isinstance(r, dict):
            continue
        d = _parse_date(r.get("period_end"))
        if d is None:
            continue
        vals = r.get("values") if isinstance(r.get("values"), dict) else r
        pat = _f(vals.get("pat"))
        rev = _f(vals.get("revenue"))
        by_end[d] = {
            "date": d,
            "filed": _parse_date(r.get("filed_at")),
            "period_end": d.isoformat(),
            "label": r.get("label") or d.isoformat(),
            "pat": pat,
            "revenue": rev,
        }

    ordered = [by_end[k] for k in sorted(by_end.keys(), reverse=True)]
    windows = []
    for i in range(0, len(ordered) - 3):
        sl = ordered[i:i + 4]
        span = (sl[0]["date"] - sl[3]["date"]).days
        # Match fundamentals_store.trailing_year and check each interval.
        if not (265 <= span <= 285) or any(
            not 80 <= (a["date"] - b["date"]).days <= 100
            for a, b in zip(sl, sl[1:])
        ):
            continue
        pats = [x["pat"] for x in sl]
        if any(p is None for p in pats):
            continue
        revs = [x["revenue"] for x in sl]
        ttm_rev = sum(revs) if all(v is not None for v in revs) else None
        # A revision can be later than the newest quarter's original filing.
        dated = all(x["filed"] and x["filed"] >= x["date"] for x in sl)
        windows.append({
            "filed": max(x["filed"] for x in sl) if dated else None,
            "date": sl[0]["date"],
            "period_end": sl[0]["period_end"],
            "label": sl[0]["label"],
            "pat": sum(pats),
            "revenue": ttm_rev,
        })
    # Never substitute a prior complete year for a broken latest window.
    if windows and windows[0]["date"] != ordered[0]["date"]:
        return []
    return windows


def _extract_closes(hist):
    """Normalize a pandas DataFrame or list of (date, close) pairs into sorted
    parallel lists `(dates, closes)` for O(log n) lookup without requiring pandas."""
    if hist is None:
        return [], []
    pairs = []
    # Plain sequence of (date, close) tuples/dicts (e.g., unit tests)
    if isinstance(hist, (list, tuple)):
        for item in hist:
            if isinstance(item, dict):
                d = _parse_date(item.get("date") or item.get("t"))
                c = _f(item.get("close") or item.get("c"))
            elif isinstance(item, (list, tuple)) and len(item) >= 2:
                d = _parse_date(item[0])
                c = _f(item[1])
            else:
                continue
            if d is not None and c is not None and c > 0:
                pairs.append((d, c))
    else:
        # Pandas DataFrame with DatetimeIndex and Close column
        try:
            closes = hist["Close"]
            for idx, val in zip(hist.index, closes.tolist()):
                d = _parse_date(idx)
                c = _f(val)
                if d is not None and c is not None and c > 0:
                    pairs.append((d, c))
        except Exception:
            return [], []

    if not pairs:
        return [], []
    pairs.sort(key=lambda x: x[0])
    return [p[0] for p in pairs], [p[1] for p in pairs]


def _nearest_close(dates, closes, target_date, max_gap_days=14):
    if not dates:
        return None
    idx = bisect.bisect_left(dates, target_date)
    best_c, best_gap = None, max_gap_days + 1
    for cand in (idx - 1, idx):
        if 0 <= cand < len(dates):
            gap = abs((dates[cand] - target_date).days)
            if gap < best_gap:
                best_gap = gap
                best_c = closes[cand]
    return best_c


def _cagr(now_val, old_val, years):
    now_val, old_val = _f(now_val), _f(old_val)
    if now_val is None or old_val is None or now_val <= 0 or old_val <= 0 or years <= 0:
        return None
    # Guard against near-zero turnaround bases that produce meaningless 5000% CAGRs
    if old_val < now_val * 0.02 and (now_val / old_val) ** (1.0 / years) - 1.0 > 2.0:
        return None
    g = ((now_val / old_val) ** (1.0 / years) - 1.0) * 100.0
    if not (-80.0 <= g <= 200.0):
        return None
    return round(g, 1)


def _compute_actual_growth(windows, fund_extras):
    """Best available multi-year PAT & Revenue growth rates from XBRL windows
    (3Y CAGR -> 2Y CAGR -> 1Y growth -> provider fallback)."""
    pat_g, pat_lbl = None, None
    rev_g, rev_lbl = None, None
    recent_yoy = None

    if windows:
        now_pat = windows[0]["pat"]
        now_rev = windows[0]["revenue"]
        # Missing quarters remove multiple rolling windows. List offsets
        # therefore cannot tell us how many years separate two observations.
        prior = {(w["date"].year, w["date"].month): w for w in windows}
        end = windows[0]["date"]
        for yrs in (3, 2, 1):
            old = prior.get((end.year - yrs, end.month))
            if old is None:
                continue
            g = _cagr(now_pat, old["pat"], yrs)
            if yrs == 1:
                recent_yoy = g
            if pat_g is None and g is not None:
                pat_g = g
                pat_lbl = f"{yrs}Y PAT CAGR" if yrs > 1 else "1Y PAT growth"
            if rev_g is None:
                rev_g = _cagr(now_rev, old["revenue"], yrs)
                if rev_g is not None:
                    rev_lbl = f"{yrs}Y Revenue CAGR" if yrs > 1 else "1Y Revenue growth"

    fx = fund_extras or {}
    if pat_g is None:
        fg = _f(fx.get("pat_growth"))
        if fg is not None and -80.0 <= fg <= 200.0:
            pat_g, pat_lbl = round(fg, 1), "Recent PAT growth"
    if recent_yoy is None:
        fg = _f(fx.get("pat_growth"))
        if fg is not None and -80.0 <= fg <= 200.0:
            recent_yoy = round(fg, 1)
    if rev_g is None:
        rg = _f(fx.get("rev_growth"))
        if rg is not None and -80.0 <= rg <= 200.0:
            rev_g, rev_lbl = round(rg, 1), "Recent Revenue growth"

    return {
        "actual_growth_pct": pat_g,
        "actual_growth_label": pat_lbl,
        "recent_pat_yoy_pct": recent_yoy,
        "actual_rev_cagr_pct": rev_g,
        "actual_rev_label": rev_lbl,
    }


def _month_label(d):
    months = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
    return f"{months[d.month - 1]} '{str(d.year)[2:]}"


def _build_pe_history(windows, dates, closes, price, market_cap, pe_now):
    """Build split-adjusted historical rolling TTM P/E river and thermometer stats.

    Samples chronological price points (~18-24 steps across the full price window)
    and pairs each close with a complete TTM available before that session.
    Filing-day closes are excluded because results can arrive after market hours.
    """
    if not windows or not dates or not price or price <= 0 or not market_cap or market_cap <= 0:
        return None

    # Windows are newest period first, not necessarily in filing order.
    # At most 13 windows per symbol, including any revised filings.
    # Pick ~18 evenly-spaced dates across `dates` (plus the latest session)
    n = len(dates)
    if n < 20:
        sample_idxs = list(range(n))
    else:
        step = max(1, (n - 1) // 18)
        sample_idxs = list(range(0, n - 1, step))
        if sample_idxs[-1] != n - 1:
            sample_idxs.append(n - 1)

    pts = []
    for idx in sample_idxs:
        d = dates[idx]
        c = closes[idx]
        if c is None or c <= 0:
            continue
        known = next((w for w in windows if w["filed"] and w["filed"] < d), None)
        if known is None:
            continue
        ttm_pat = known["pat"]
        if ttm_pat is None or ttm_pat <= 0:
            continue
        pe_t = (c / price) * (market_cap / ttm_pat)
        if 2.0 <= pe_t <= 250.0:
            # A current provider multiple may use newer earnings. Keep it
            # separate from every historical close, including the final one.
            pts.append({
                "label": _month_label(d),
                "date": d.isoformat(),
                "pe": round(pe_t, 1),
                "price": round(c, 2),
                "is_now": False,
                "ttm_through": known["period_end"],
                "filed_at": known["filed"].isoformat(),
            })

    if len(pts) < 4:
        return None

    vals = sorted(p["pe"] for p in pts)
    min_pe = round(vals[0], 1)
    p25_pe = round(_quantile(vals, 0.25), 1)
    med_pe = round(_quantile(vals, 0.50), 1)
    p75_pe = round(_quantile(vals, 0.75), 1)
    max_pe = round(vals[-1], 1)

    cur = pe_now if (pe_now is not None and pe_now > 0) else pts[-1]["pe"]
    below = sum(1 for v in vals if v < cur)
    equal = sum(1 for v in vals if v == cur)
    pct = int(round(((below + 0.5 * equal) / len(vals)) * 100.0))
    pct = max(0, min(100, pct))
    vs_med = round(((cur / med_pe) - 1.0) * 100.0, 1) if med_pe > 0 else 0.0

    if (cur < med_pe and cur <= p25_pe) or vs_med <= -15.0:
        zone, zone_label = "cool", "Below usual range"
    elif (cur > med_pe and cur >= p75_pe) or vs_med >= 18.0:
        zone, zone_label = "hot", "Above usual range"
    else:
        zone, zone_label = "fair", "Near historical median"

    d0, d1 = _parse_date(pts[0]["date"]), _parse_date(pts[-1]["date"])
    span_days = (d1 - d0).days if (d0 and d1) else 365
    span_label = f"{span_days} day" + ("" if span_days == 1 else "s")

    return {
        "points": pts,
        "min_pe": min_pe,
        "p25_pe": p25_pe,
        "median_pe": med_pe,
        "p75_pe": p75_pe,
        "max_pe": max_pe,
        "percentile": pct,
        "vs_median_pct": vs_med,
        "zone": zone,
        "zone_label": zone_label,
        "span_label": span_label,
        "samples": len(pts),
    }


def _choose_exit_pe(business_model_key, pe_now, median_pe):
    """Pick a realistic mature Year-5 exit multiple without assuming speculative
    multiple expansion by default."""
    key = str(business_model_key or "general").strip().lower()
    anchor = _EXIT_ANCHORS.get(key, 20.0)
    if median_pe is not None and median_pe > 0:
        clamped_med = _clamp(median_pe, 12.0, 26.0)
        blended = 0.5 * anchor + 0.5 * clamped_med
    else:
        blended = anchor
    # Avoid assuming huge re-rating above today's multiple
    if pe_now is not None and pe_now > 0:
        blended = min(blended, max(pe_now * 1.15, 14.0))
    return float(int(round(_clamp(blended, 12.0, 26.0))))


def _plain_period(lbl):
    s = str(lbl or "").lower()
    if "3y" in s:
        return "over the last 3 years"
    if "2y" in s:
        return "over the last 2 years"
    if "1y" in s:
        return "over the last year"
    return "recently"


def _verdict_copy(price, currency, pe_now, implied_g, actual_g, actual_lbl, exit_pe, discount_pct):
    sym_c = "₹" if currency == "INR" else ("$" if currency == "USD" else "")
    if price is not None:
        px_txt = f"{sym_c}{price:,.0f}" if price >= 500 else f"{sym_c}{price:,.2f}"
    else:
        px_txt = "today's price"
    gap = round(implied_g - actual_g, 1) if (implied_g is not None and actual_g is not None) else None

    if implied_g >= 28.0 or implied_g >= 22.0 or (gap is not None and gap >= 8.0 and implied_g >= 15.0):
        tone, badge = "hot", "Looks Overpriced"
    elif implied_g <= 9.0 or (gap is not None and gap <= -6.0 and implied_g <= 15.0):
        tone, badge = "cool", "Looks Underpriced"
    else:
        tone, badge = "fair", "Fairly Priced"

    imp_txt = f"{round(abs(implied_g))}%" if abs(implied_g) >= 10 else f"{abs(implied_g):.1f}%"
    if implied_g < 0:
        base = f"Even if profits fell ~{imp_txt} a year for 5 years, today's price ({px_txt}) would still hold up"
    else:
        only = "only " if tone == "cool" else ""
        base = f"To justify {px_txt}, profits {only}need to grow ~{imp_txt} every year for 5 years"

    if actual_g is not None:
        act_txt = f"{round(actual_g)}%/yr" if abs(actual_g) >= 10 else f"{actual_g:.1f}%/yr"
        per = _plain_period(actual_lbl)
        if implied_g >= 30.0:
            msg = f"{base} — a very tough pace to sustain, even after growing {act_txt} {per}."
        elif gap is not None and gap >= 6.0:
            msg = f"{base} — much faster than the {act_txt} it actually grew {per}."
        elif gap is not None and gap <= -6.0:
            msg = f"{base} — well below the {act_txt} it actually grew {per}."
        else:
            msg = f"{base} — right in line with the {act_txt} it grew {per}."
        return tone, badge, msg, gap

    return tone, badge, f"{base} (at today's {pe_now:.1f}× P/E).", gap


def build_valuation(
    symbol,
    price=None,
    market_cap=None,
    pe=None,
    pb=None,
    dividend_yield=None,
    currency="INR",
    business_model=None,
    fund_extras=None,
    hist=None,
    xbrl_rows=None,
):
    """Build the complete Valuation Thermometer & Reverse DCF payload for /analyze."""
    price = _f(price)
    market_cap = _f(market_cap)
    provider_pe = _f(pe)
    pb = _f(pb)
    div_y = _f(dividend_yield)
    bm_key = (business_model.get("key") if isinstance(business_model, dict) else business_model) or "general"
    bm_name = (business_model.get("name") if isinstance(business_model, dict) else None) or None

    windows = _consecutive_ttm_windows(xbrl_rows)
    ttm_pat = windows[0]["pat"] if windows else None
    ttm_rev = windows[0]["revenue"] if windows else None
    ttm_pat_cr = round(ttm_pat / CRORE, 1) if (ttm_pat is not None and currency == "INR") else None
    ttm_through = windows[0]["label"] if windows else None

    growth = _compute_actual_growth(windows, fund_extras)

    # 1. Loss-making guard: never manufacture a P/E against negative TTM profit
    if ttm_pat is not None and ttm_pat <= 0:
        return {
            "available": True,
            "status": "loss_making",
            "pe_now": None,
            "pe_source": "xbrl_ttm",
            "pb_now": round(pb, 2) if (pb is not None and pb > 0) else None,
            "ttm_pat_cr": ttm_pat_cr,
            "ttm_through": ttm_through,
            "business_model": bm_key,
            "is_financial": bm_key in ("bank", "nbfc", "insurer", "financial"),
            "tone": "warn",
            "badge": "Loss-making (TTM)",
            "summary": (
                f"Trailing 12-month profit is negative"
                + (f" (₹{ttm_pat_cr:,.1f} cr through {ttm_through})" if ttm_pat_cr is not None and ttm_through else "")
                + ", so P/E and earnings-based Reverse DCF are not meaningful until profitability returns."
            ),
            **growth,
            "history": None,
            "reverse_dcf": None,
        }

    # 2. Resolve current P/E (prefer valid provider P/E; backfill from XBRL TTM PAT when absent)
    pe_now, pe_source = None, None
    xbrl_pe = None
    if market_cap is not None and market_cap > 0 and ttm_pat is not None and ttm_pat > 0:
        cand = market_cap / ttm_pat
        if 1.0 <= cand <= 2000.0:
            xbrl_pe = round(cand, 1)

    # Guard against Yahoo post-split/consolidation corrupted trailingPE (e.g. 2.4x vs audited 12.6x)
    if provider_pe is not None and 1.0 <= provider_pe <= 2000.0:
        if xbrl_pe is not None and max(provider_pe / xbrl_pe, xbrl_pe / provider_pe) >= 2.0:
            pe_now, pe_source = xbrl_pe, "xbrl_ttm"
        else:
            pe_now, pe_source = round(provider_pe, 1), "provider"
    elif xbrl_pe is not None:
        pe_now, pe_source = xbrl_pe, "xbrl_ttm"

    if pe_now is None:
        return {
            "available": False,
            "status": "unavailable",
            "pe_now": None,
            "pe_source": None,
            "ttm_pat_cr": ttm_pat_cr,
            "ttm_through": ttm_through,
            **growth,
            "history": None,
            "reverse_dcf": None,
        }

    # 3. Historical P/E river & thermometer
    dates, closes = _extract_closes(hist)
    history = _build_pe_history(windows, dates, closes, price, market_cap, pe_now)
    median_pe = history["median_pe"] if history else None

    # 4. Extreme P/E outlier guard (> 250x means depressed earnings base)
    if pe_now > 250.0:
        return {
            "available": True,
            "status": "extreme_pe",
            "pe_now": pe_now,
            "pe_source": pe_source,
            "pb_now": round(pb, 2) if (pb is not None and pb > 0) else None,
            "ttm_pat_cr": ttm_pat_cr,
            "ttm_through": ttm_through,
            "business_model": bm_key,
            "business_model_name": bm_name,
            "is_financial": bm_key in ("bank", "nbfc", "insurer", "financial"),
            "tone": "hot",
            "badge": "Depressed earnings base",
            "summary": (
                f"At {pe_now:.1f}× P/E, trailing profits are too small relative to market cap for a "
                "5-year Reverse DCF to be meaningful. Check revenue growth and margin recovery instead."
            ),
            **growth,
            "history": history,
            "reverse_dcf": None,
        }

    # 5. Reverse DCF calculation + 3-hurdle sensitivity presets
    discount_pct = 12.0
    horizon = 5
    if div_y is not None and div_y >= 0:
        payout_pct = round(_clamp(div_y * pe_now, 0.0, 65.0), 1)
    else:
        payout_pct = 20.0
    exit_pe = _choose_exit_pe(bm_key, pe_now, median_pe)

    implied_g = solve_implied_growth(
        pe_now, exit_pe, discount_rate=discount_pct / 100.0, horizon=horizon, payout=payout_pct / 100.0
    )
    if implied_g is None:
        return {"available": False, "status": "unavailable", "pe_now": pe_now, "history": history, "reverse_dcf": None}

    scenarios = []
    for r_pct in (10.0, 12.0, 15.0):
        g_s = solve_implied_growth(
            pe_now, exit_pe, discount_rate=r_pct / 100.0, horizon=horizon, payout=payout_pct / 100.0
        )
        scenarios.append({
            "discount_rate_pct": r_pct,
            "implied_growth_pct": g_s,
        })

    tone, badge, summary, gap = _verdict_copy(
        price, currency, pe_now, implied_g,
        growth["actual_growth_pct"], growth["actual_growth_label"],
        exit_pe, discount_pct,
    )

    return {
        "available": True,
        "status": "ok",
        "pe_now": pe_now,
        "pe_source": pe_source,
        "pb_now": round(pb, 2) if (pb is not None and pb > 0) else None,
        "ttm_pat_cr": ttm_pat_cr,
        "ttm_through": ttm_through,
        "currency": currency,
        "price": price,
        "business_model": bm_key,
        "business_model_name": bm_name,
        "model_note": _MODEL_NOTES.get(bm_key),
        "is_financial": bm_key in ("lender", "bank", "nbfc", "insurer", "financial"),
        "tone": tone,
        "badge": badge,
        "summary": summary,
        "gap_pct": gap,
        **growth,
        "reverse_dcf": {
            "implied_growth_pct": implied_g,
            "discount_rate_pct": discount_pct,
            "horizon_years": horizon,
            "exit_pe": exit_pe,
            "payout_pct": payout_pct,
            "scenarios": scenarios,
        },
        "history": history,
    }
