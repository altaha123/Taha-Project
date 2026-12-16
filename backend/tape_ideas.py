"""Five daily technical lists with optional intraday alerts.

Price and liquidity determine eligibility. Dated delivery, sector participation,
relative strength and available filings provide supporting evidence. A
fundamental score alone never excludes a candidate.
"""

import datetime as dt
import json
import math
import os
import statistics
import threading

import listings
import setup_signals as signals

HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get("DATA_DIR", "").strip() or HERE
try:
    os.makedirs(DATA_DIR, exist_ok=True)
except Exception:
    DATA_DIR = HERE

FEED_FILE = os.path.join(DATA_DIR, "tape_ideas_feed.json")
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))

MIN_BARS = 25
MIN_PRICE = 15.0
MIN_TURNOVER_CR = 1.5      # 20D median OR max of last 5 sessions >= ₹1.5 Cr
DEFAULT_LIMIT = 5
DEFAULT_SECTOR_CAP = 2
MAX_STORED = 450           # bound the on-disk candidate feed (keeps quiet pre-breakout coils too)

TAPE_LISTS = ("breakout", "technical", "quick", "flow", "emerging")


def _replay():
    try:
        with open(os.path.join(HERE, "tape_replay.json"), encoding="utf-8") as f:
            study = json.load(f)
        if study.get("recipe") == signals.RECIPE:
            return {key: {**stats, "start": study["start"], "end": study["end"],
                          "scans": study["scans"]} for key, stats in study["outcomes"].items()}
    except (OSError, ValueError, KeyError):
        pass
    return {}


HISTORICAL = _replay()

TAPE_SPECS = {
    "breakout": {
        "label": "Breakouts",
        "setup": "Ranges, flags and retests",
        "setup_key": "pick_breakout",
        "hold_sessions": 10,
        "hold_days": 14,
        "hold_text": "1–2 weeks",
        "exit_pct": 5.5,
        "idea": "Contracting bases, clean +2%–6% resistance breaks and retests in leading trends.",
        "empty": "No qualifying base, breakout or retest today.",
        "method": "Checks 5, 10 and 15-session bases, 20-session highs, flags, VCPs and retests. Single-day spikes above +7.5% are marked extended instead of chased. Tracked over 10 sessions with closing-basis exit and breakeven trail after +5%.",
    },
    "technical": {
        "label": "Trend Pullbacks",
        "setup": "Trend continuation",
        "setup_key": "pick_technical",
        "hold_sessions": 10,
        "hold_days": 14,
        "hold_text": "1–2 weeks",
        "exit_pct": 5.0,
        "idea": "Strong uptrends pausing on shrinking volume (dry-up flags) or turning up from EMA support.",
        "empty": "No qualifying low-volume flag or moving average recovery today.",
        "method": "Flags follow a 6% one-day, 10% three-day or 14% five-day surge with genuinely contracting volume. EMA-10/20 recoveries require rising averages and active bounce volume. Tracked over 10 sessions with breakeven trail after +5%.",
    },
    "quick": {
        "label": "Swing Dips",
        "setup": "Confirmed Bounce",
        "setup_key": "pick_quick",
        "hold_sessions": 5,
        "hold_days": 7,
        "hold_text": "2–5 days",
        "exit_pct": 4.5,
        "idea": "Oversold uptrend stocks printing an early +1%–4.5% green reversal candle off support.",
        "empty": "No qualifying early reversal candle today.",
        "method": "A five-day flush or low RSI in an uptrend followed by a green candle reclaiming the prior midpoint on active volume. Already-spent +5%+ bounces are marked extended. Mean-reversion horizon of 5 sessions with +5.5%–7.5% target zone.",
    },
    "flow": {
        "label": "Money Flow",
        "setup": "Money Flow",
        "setup_key": "pick_flow",
        "hold_sessions": 10,
        "hold_days": 14,
        "hold_text": "1–2 weeks",
        "exit_pct": 5.5,
        "idea": "Quiet accumulation, high-delivery surges and sustained multi-day participation.",
        "empty": "No qualifying accumulation or delivery-backed participation signal today.",
        "method": "Prioritizes silent range accumulation, multi-day active up days and ≥ 40% high-delivery surges over single-day spikes. Low-delivery intraday churn and +7.5%+ blowoffs are penalized or marked extended. Tracked over 10 sessions.",
    },
    "emerging": {
        "label": "Emerging",
        "setup": "Emerging",
        "setup_key": "pick_emerging",
        "hold_sessions": 10,
        "hold_days": 14,
        "hold_text": "1–2 weeks",
        "exit_pct": 6.0,
        "idea": "Recent listings, IPO/long bases, first post-breakout pullbacks and awakening mid/small caps.",
        "empty": "No qualifying emerging setup today.",
        "method": "Recent listings require 25–380 sessions. Prioritizes IPO bases, 60-session long bases and first pullbacks over single-day spikes. Penalizes <₹40 low-priced stocks and price-band locks. Tracked over 10 sessions with breakeven trail after +5%.",
    },
}

_lock = threading.Lock()
_mem = {"feed": None}


def _now_ist():
    return dt.datetime.now(IST)


def _finite(v):
    try:
        x = float(v)
        return x if math.isfinite(x) else None
    except (TypeError, ValueError):
        return None


def _ema(vals, span):
    if not vals:
        return None
    k = 2.0 / (span + 1.0)
    e = float(vals[0])
    for v in vals[1:]:
        e = float(v) * k + e * (1.0 - k)
    return e


def _rsi(closes, period=2):
    if len(closes) < period + 2:
        return None
    gains, losses = [], []
    tail = closes[-(period + 8):]
    for i in range(1, len(tail)):
        d = tail[i] - tail[i - 1]
        gains.append(max(d, 0.0))
        losses.append(max(-d, 0.0))
    if len(gains) < period:
        return None
    ag = sum(gains[:period]) / period
    al = sum(losses[:period]) / period
    for g, l in zip(gains[period:], losses[period:]):
        ag = (ag * (period - 1) + g) / period
        al = (al * (period - 1) + l) / period
    if al <= 1e-12:
        return 100.0 if ag > 0 else 50.0
    rs = ag / al
    return 100.0 - (100.0 / (1.0 + rs))


def _median(vals, default=0.0):
    clean = [float(x) for x in vals if _finite(x) is not None and float(x) > 0]
    if not clean:
        return default
    return float(statistics.median(clean))


def _extract_ohlcv(data, drop_partial=False, today=None):
    """
    Accept either a pandas DataFrame (Open/High/Low/Close/Volume) or a list of
    OHLCV tuples/lists/dicts. Returns (o, h, l, c, v, asof) or None.
    """
    if data is None:
        return None

    # pandas DataFrame path (duck-typed so we never require importing pandas)
    if hasattr(data, "columns") and hasattr(data, "iloc"):
        try:
            frame = data.dropna(subset=["Close"])
            if len(frame) < MIN_BARS:
                return None
            idx_last = frame.index[-1]
            asof = idx_last.date().isoformat() if hasattr(idx_last, "date") else str(idx_last)[:10]
            if drop_partial and today and asof == today:
                frame = frame.iloc[:-1]
                if len(frame) < MIN_BARS:
                    return None
                idx_last = frame.index[-1]
                asof = idx_last.date().isoformat() if hasattr(idx_last, "date") else str(idx_last)[:10]
            sessions = int(len(frame))
            tail = frame.iloc[-260:]
            c = [float(x) for x in tail["Close"].tolist()]
            o = [float(x) if _finite(x) is not None else c[i]
                 for i, x in enumerate(tail["Open"].tolist())] if "Open" in tail.columns else list(c)
            h = [float(x) if _finite(x) is not None else c[i]
                 for i, x in enumerate(tail["High"].tolist())] if "High" in tail.columns else list(c)
            lo = [float(x) if _finite(x) is not None else c[i]
                  for i, x in enumerate(tail["Low"].tolist())] if "Low" in tail.columns else list(c)
            v = [max(0.0, float(x)) if _finite(x) is not None else 0.0
                 for x in tail["Volume"].tolist()] if "Volume" in tail.columns else [0.0] * len(c)
            return o, h, lo, c, v, asof, sessions
        except Exception:
            return None

    # List of [o, h, l, c] or [o, h, l, c, v] or chart candles [ts, o, h, l, c, ..., v] or dicts
    if isinstance(data, (list, tuple)) and len(data) >= MIN_BARS:
        o, h, lo, c, v = [], [], [], [], []
        asof = today or _now_ist().date().isoformat()
        for row in data[-260:]:
            if isinstance(row, dict):
                cv = _finite(row.get("close") if "close" in row else row.get("c"))
                if cv is None or cv <= 0:
                    continue
                ov = _finite(row.get("open") if "open" in row else row.get("o")) or cv
                hv = _finite(row.get("high") if "high" in row else row.get("h")) or max(ov, cv)
                lv = _finite(row.get("low") if "low" in row else row.get("l")) or min(ov, cv)
                vv = _finite(row.get("volume") if "volume" in row else row.get("v")) or 0.0
                if row.get("date") or row.get("time"):
                    asof = str(row.get("date") or row.get("time"))[:10]
            elif isinstance(row, (list, tuple)):
                if len(row) >= 6 and row[0] > 1e8:
                    # /chart candle shape: [epoch_ts, o, h, l, c, ..., vol]
                    ts, ov, hv, lv, cv = row[0], _finite(row[1]), _finite(row[2]), _finite(row[3]), _finite(row[4])
                    vv = _finite(row[-1]) or 0.0
                    try:
                        asof = dt.datetime.fromtimestamp(ts, dt.timezone.utc).strftime("%Y-%m-%d")
                    except Exception:
                        pass
                elif len(row) >= 4:
                    ov, hv, lv, cv = _finite(row[0]), _finite(row[1]), _finite(row[2]), _finite(row[3])
                    vv = _finite(row[4]) if len(row) >= 5 else 0.0
                else:
                    continue
                if cv is None or cv <= 0:
                    continue
                ov = ov or cv
                hv = hv or max(ov, cv)
                lv = lv or min(ov, cv)
            else:
                continue
            o.append(ov); h.append(hv); lo.append(lv); c.append(cv); v.append(max(0.0, vv or 0.0))
        if len(c) < MIN_BARS:
            return None
        return o, h, lo, c, v, asof, len(data)
    return None


def read_daily(data, drop_partial=False, today=None, symbol=None, meta=None):
    """
    Extract compact pure-tape momentum & swing signals from one stock's daily
    OHLCV history. Returns a dict if the stock clears minimal liquidity and
    price sanity, else None.
    """
    today = today or _now_ist().date().isoformat()
    parsed = _extract_ohlcv(data, drop_partial=drop_partial, today=today)
    if parsed is None:
        return None
    o, h, lo, c, v, asof, sessions = parsed
    n = len(c)
    px = c[-1]
    prev_c = c[-2]
    if any(not _finite(x) or x <= 0 for x in v[-MIN_BARS:]):
        return None
    if any(not math.isfinite(z) or z <= 0 for col in (o, h, lo, c) for z in col):
        return None
    if px < MIN_PRICE or prev_c <= 0:
        return None

    # Recent turnover (rupees crore): admit dormant names that JUST woke up!
    t_series = [c[i] * v[i] / 1e7 for i in range(n)]
    t_today = t_series[-1]
    t_20d = _median(t_series[max(0, n - 21):n - 1], default=0.0)
    t_max5 = max(t_series[-5:]) if n >= 5 else t_today
    if max(t_20d, t_max5) < MIN_TURNOVER_CR:
        return None

    # Quiet baseline volume: if the stock exploded in the last few days, its
    # 20-day median can already be elevated; compare against BOTH 20-day median
    # and the quieter window before the last 5 sessions.
    vol_today = v[-1]
    vol_prev = v[-2]
    vol_med20 = _median(v[max(0, n - 21):n - 1], default=0.0)
    vol_quiet = _median(v[max(0, n - 30):max(1, n - 6)], default=vol_med20) if n >= 16 else vol_med20
    rvol = round(vol_today / vol_med20, 2) if vol_med20 > 0 else 1.0
    rvol_quiet = round(vol_today / vol_quiet, 2) if vol_quiet > 0 else rvol
    vol_vs_prev = round(vol_today / vol_prev, 2) if vol_prev > 0 else 1.0
    t_base = min(t_20d, _median(t_series[max(0, n - 30):max(1, n - 6)], default=t_20d)) if n >= 16 else t_20d
    t_mult = round(t_today / max(t_base, 0.25), 2) if t_today > 0 else 1.0

    # Price returns & candle anatomy
    chg1d = (px / prev_c - 1.0) * 100.0
    ret5d = (px / c[-6] - 1.0) * 100.0 if n >= 6 else 0.0
    ret10d = (px / c[-11] - 1.0) * 100.0 if n >= 11 else ret5d
    ret20d = (px / c[-21] - 1.0) * 100.0 if n >= 21 else ret10d
    ret60d = (px / c[-61] - 1.0) * 100.0 if n >= 61 else ret20d

    day_rng = max(h[-1] - lo[-1], 1e-6)
    close_pos = max(0.0, min(1.0, (px - lo[-1]) / day_rng))

    # Moving averages & 14-day ATR%
    ema10 = _ema(c[-40:], 10)
    ema20 = _ema(c[-60:], 20)
    sma50 = sum(c[-50:]) / 50.0 if n >= 50 else ema20
    trs = []
    for i in range(max(1, n - 20), n):
        tr = max(h[i] - lo[i], abs(h[i] - c[i - 1]), abs(lo[i] - c[i - 1]))
        trs.append(tr)
    atr14_slice = trs[-14:] if len(trs) >= 14 else trs
    atr14 = (sum(atr14_slice) / len(atr14_slice)) if atr14_slice else (px * 0.03)
    atr14_pct = (atr14 / px) * 100.0
    atr5 = (sum(trs[-5:]) / len(trs[-5:])) if len(trs) >= 5 else atr14
    atr20 = (sum(trs) / len(trs)) if trs else atr14
    coil_ratio = round(atr5 / atr20, 2) if atr20 > 0 else 1.0

    # 20-session strictly advancing vs declining volume footprint (stealth-buying tell; flat days excluded)
    up_v20 = sum(v[i] for i in range(max(1, n - 20), n) if c[i] > c[i - 1])
    dn_v20 = sum(v[i] for i in range(max(1, n - 20), n) if c[i] < c[i - 1])
    up_days_20 = sum(1 for i in range(max(1, n - 20), n) if c[i] > c[i - 1])
    dn_days_20 = sum(1 for i in range(max(1, n - 20), n) if c[i] < c[i - 1])
    up_dn_vol_20 = round(up_v20 / max(dn_v20, 1.0), 2) if (up_days_20 >= 3 and dn_days_20 >= 1 and up_v20 > 0) else 0.0

    # Inside bar or NR4 tight bar right before breakout (e.g. ARROWGREEN Dec 15)
    day_rng_pct = (day_rng / px) * 100.0 if px > 0 else 99.0
    is_inside = bool(n >= 2 and h[-1] <= h[-2] * 1.002 and lo[-1] >= lo[-2] * 0.998)
    recent_rngs = [max(h[i] - lo[i], 1e-6) for i in range(max(0, n - 4), n)]
    is_nr4 = bool(len(recent_rngs) == 4 and day_rng <= min(recent_rngs) * 1.02 and day_rng_pct <= 3.8)
    tight_bar = is_inside or is_nr4 or (atr14 > 0 and day_rng <= 0.62 * atr14 and day_rng_pct <= 3.5)

    rsi2 = _rsi(c, 2)
    prev_rsi2 = _rsi(c[:-1], 2)

    # Prior highs & swing lows (strictly excluding today for breakout comparison)
    high10 = max(h[max(0, n - 11):n - 1])
    high20 = max(h[max(0, n - 21):n - 1])
    high60 = max(h[max(0, n - 61):n - 1])
    high252 = max(h)
    from_high_pct = max(0.0, (high252 - px) / high252 * 100.0) if high252 > 0 else 0.0

    low5 = min(lo[max(0, n - 5):])
    low10 = min(lo[max(0, n - 10):])
    prev_high = h[-2]
    prev_low = lo[-2]
    prev_mid = (prev_high + prev_low) / 2.0

    m = meta or {}
    x = signals.features(o, h, lo, c, v, t_series, _ema, _rsi, m, asof)
    delivery = m.get("delivery")
    if delivery and delivery.get("asof") != asof:
        delivery = None

    # Prior coils (before today)
    def _coil_width(bars_back):
        s_idx = max(0, n - 1 - bars_back)
        e_idx = n - 1
        if e_idx - s_idx < 3:
            return 99.0, 0.0, 0.0
        hi_w = max(h[s_idx:e_idx])
        lo_w = min(lo[s_idx:e_idx])
        if lo_w <= 0:
            return 99.0, hi_w, lo_w
        return (hi_w - lo_w) / lo_w * 100.0, hi_w, lo_w

    coil5_w, coil5_hi, coil5_lo = _coil_width(5)
    coil10_w, coil10_hi, coil10_lo = _coil_width(10)
    coil15_w, coil15_hi, coil15_lo = _coil_width(15)

    # ── 1. Tight-Coil → Volume Shock Breakout ──────────────────────────────
    coil_break = None
    best_coil = None
    for span, w_pct, c_hi, c_lo in ((5, coil5_w, coil5_hi, coil5_lo),
                                    (10, coil10_w, coil10_hi, coil10_lo),
                                    (15, coil15_w, coil15_hi, coil15_lo)):
        max_w = 11.0 if span == 5 else (16.0 if span == 10 else 20.0)
        if w_pct <= max_w and c_hi > 0:
            best_coil = (span, w_pct, c_hi, c_lo)
            break

    vol_shock = max(rvol, rvol_quiet)
    if (best_coil is not None
            and px > best_coil[2] * 1.001
            and chg1d >= 2.0
            and close_pos >= 0.56
            and vol_shock >= 2.0
            and t_today >= 3.0):
        span, w_pct, c_hi, c_lo = best_coil
        coil_break = {
            "kind": "coil_ignition",
            "label": f"{span}D Tight Coil Ignition",
            "coil_days": span,
            "coil_width_pct": round(w_pct, 1),
            "trigger": round(c_hi, 2),
            "stop_anchor": round(max(c_lo, px * 0.935), 2),
            "vol_mult": round(vol_shock, 1),
            "sessions_ago": 0,
        }
    elif (px > high20 * 1.001
          and chg1d >= 3.0
          and close_pos >= 0.62
          and vol_shock >= 2.5
          and t_today >= 4.0):
        coil_break = {
            "kind": "range_breakout",
            "label": "20D High Volume Breakout" if px <= high60 else "60D High Volume Breakout",
            "coil_days": 20,
            "coil_width_pct": round(coil10_w, 1),
            "trigger": round(high20, 2),
            "stop_anchor": round(max(low5, px * 0.935), 2),
            "vol_mult": round(vol_shock, 1),
            "sessions_ago": 0,
        }
    else:
        close_hi20 = max(c[max(0, n - 21):n - 1])
        if (px > close_hi20 * 1.005
                and chg1d >= 4.0
                and close_pos >= 0.65
                and vol_shock >= 3.0
                and t_today >= 5.0):
            coil_break = {
                "kind": "closing_breakout",
                "label": "20D Closing-High Surge",
                "coil_days": 20,
                "coil_width_pct": round(coil10_w, 1),
                "trigger": round(close_hi20, 2),
                "stop_anchor": round(max(low5, px * 0.935), 2),
                "vol_mult": round(vol_shock, 1),
                "sessions_ago": 0,
            }

    # ── 2. High-Tight Flag (Prior Power Thrust → Shrinking-Vol Pause → Launch) ──
    # Explicitly detects the IVALUE Dec 9 (+18%) → Dec 10–11 (vol ÷ 8) → Dec 14 (+13%)
    # anatomy — BOTH on Dec 11 (ready / coiling) AND on Dec 14 (flag breakout!).
    htf = None
    best_thrust = None
    # Scan bars from 2 to 8 sessions back for a power impulse peak
    for back in range(2, min(9, n - 5)):
        idx = n - 1 - back
        c_end = c[idx]
        # 1-day jump >= +6% or 3-day surge >= +10% or 5-day surge >= +14%
        j1 = (c_end / c[idx - 1] - 1.0) * 100.0 if idx >= 1 else 0.0
        j3 = (c_end / c[idx - 3] - 1.0) * 100.0 if idx >= 3 else j1
        j5 = (c_end / c[idx - 5] - 1.0) * 100.0 if idx >= 5 else j3
        peak_v = max(v[max(0, idx - 2):idx + 1])
        base_v = _median(v[max(0, idx - 22):max(1, idx - 3)], default=vol_quiet)
        thrust_vmult = (peak_v / base_v) if base_v > 0 else 1.0
        power = max(j1, j3 * 0.85, j5 * 0.72)
        if (j1 >= 6.0 or j3 >= 10.0 or j5 >= 14.0) and thrust_vmult >= 1.8:
            if best_thrust is None or power > best_thrust["power"]:
                best_thrust = {
                    "idx": idx,
                    "back": back,
                    "power": power,
                    "move_pct": round(max(j1, j3), 1),
                    "peak_high": max(h[max(0, idx - 1):idx + 1]),
                    "peak_vol": peak_v,
                    "vmult": round(thrust_vmult, 1),
                }

    if best_thrust is not None:
        t_idx = best_thrust["idx"]
        peak_hi = best_thrust["peak_high"]
        peak_vol = max(best_thrust["peak_vol"], 1.0)
        # Pullback bars strictly between thrust peak and today
        pb_slice_all = range(t_idx + 1, n)
        pb_prev = range(t_idx + 1, n - 1)  # excluding today (if today broke out)
        # Case A: Today broke out of the high-tight flag! (e.g. IVALUE Dec 14)
        if len(pb_prev) >= 1:
            pb_vols = [v[i] for i in pb_prev]
            pb_low = min(lo[i] for i in pb_prev)
            pb_high = max(h[i] for i in pb_prev)
            min_pb_vol = min(pb_vols)
            dry_ratio = min_pb_vol / peak_vol
            pull_depth_pct = (peak_hi - pb_low) / peak_hi * 100.0 if peak_hi > 0 else 99.0
            if (dry_ratio <= 0.55
                    and pull_depth_pct <= 18.0
                    and pb_low >= ema20 * 0.965
                    and px > prev_high
                    and chg1d >= 2.5
                    and close_pos >= 0.58
                    and (vol_vs_prev >= 1.5 or vol_shock >= 2.2)
                    and t_today >= 3.0):
                htf = {
                    "state": "breakout",
                    "label": f"{len(pb_prev)}D High-Tight Flag Break",
                    "thrust_pct": best_thrust["move_pct"],
                    "flag_days": len(pb_prev),
                    "dry_ratio": round(dry_ratio, 2),
                    "trigger": round(prev_high, 2),
                    "stop_anchor": round(max(pb_low, px * 0.935), 2),
                    "vol_expand": round(max(vol_vs_prev, vol_shock), 1),
                }
        # Case B: Still coiling in the shrinking-volume flag! (e.g. IVALUE Dec 11)
        if htf is None and len(pb_slice_all) >= 1:
            pb_vols = [v[i] for i in pb_slice_all]
            pb_low = min(lo[i] for i in pb_slice_all)
            min_pb_vol = min(pb_vols)
            last_dry_ratio = v[-1] / peak_vol
            pull_depth_pct = (peak_hi - pb_low) / peak_hi * 100.0 if peak_hi > 0 else 99.0
            vol_contracting = (vol_vs_prev <= 0.85) or (rvol <= 1.0)
            if (last_dry_ratio <= 0.40
                    and vol_contracting
                    and pull_depth_pct <= 16.0
                    and px >= ema20 * 0.985
                    and chg1d >= -2.2
                    and t_today >= 2.0):
                # Trigger = break above today's or yesterday's high on volume
                trig = round(h[-1], 2)
                htf = {
                    "state": "ready",
                    "label": f"{len(pb_slice_all)}D Dry-Up Flag Ready",
                    "thrust_pct": best_thrust["move_pct"],
                    "flag_days": len(pb_slice_all),
                    "dry_ratio": round(last_dry_ratio, 2),
                    "trigger": trig,
                    "stop_anchor": round(max(pb_low, px * 0.94), 2),
                    "vol_expand": round(1.0 / max(last_dry_ratio, 0.05), 1),
                }

    # ── 3. EMA-10 / EMA-20 Pocket Pivot Pullback ───────────────────────────
    ema_pullback = None
    dist_ema20 = ((px - ema20) / ema20 * 100.0) if ema20 else 99.0
    dist_ema10 = ((px - ema10) / ema10 * 100.0) if ema10 else 99.0
    dipped_near_ema = any(
        (lo[i] <= ema20 * 1.025 and c[i] >= ema20 * 0.97) or
        (lo[i] <= ema10 * 1.018 and c[i] >= ema10 * 0.975)
        for i in range(max(0, n - 3), n)
    )
    if (dipped_near_ema
            and px > ema20
            and (ret20d >= 6.0 or (sma50 and ema20 > sma50 and ret60d >= 8.0))
            and -1.0 <= dist_ema20 <= 6.5
            and chg1d >= 0.8
            and close_pos >= 0.55
            and (rvol >= 0.75 or vol_vs_prev >= 1.15)
            and t_today >= 3.0):
        ema_pullback = {
            "label": "EMA-20 Turn-Up Pullback" if abs(dist_ema20) <= abs(dist_ema10) + 1.5 else "EMA-10 Fast Pullback",
            "dist_ema20_pct": round(dist_ema20, 1),
            "trigger": round(prev_high, 2),
            "stop_anchor": round(max(min(lo[-3:]), px * 0.945), 2),
        }

    # ── 4. Confirmed Bounce Dip (NO Falling Knives!) ───────────────────────
    confirmed_dip = None
    prior_5d = (c[-2] / c[-7] - 1.0) * 100.0 if n >= 7 else ret5d
    was_oversold = (prior_5d <= -3.5) or (prev_rsi2 is not None and prev_rsi2 <= 22.0) or (ret5d <= -3.5)
    uptrend_ok = (sma50 and px >= sma50 * 0.95) or (ret60d >= 5.0)
    green_confirm = (
        px > o[-1]
        and chg1d >= 1.0
        and close_pos >= 0.56
        and px >= prev_mid
        and (vol_vs_prev >= 1.05 or rvol >= 1.10)
    )
    # A single green candle in a persistent decline is insufficient.
    prior_trend = c[-6] >= c[-25] * 1.05 and c[-6] > _ema(c[-65:-5], 20)
    trend_holds = px >= sma50 * .98 and (x["rising"] or prior_trend or (ret20d > 0 and x["near_support"]))
    if was_oversold and uptrend_ok and trend_holds and green_confirm and t_today >= 3.0:
        confirmed_dip = {
            "label": "Confirmed Green Bounce",
            "prior_drop_pct": round(min(prior_5d, ret5d), 1),
            "prev_rsi2": round(prev_rsi2, 0) if prev_rsi2 is not None else None,
            "reclaimed_high": px > prev_high,
            "stop_anchor": round(max(min(lo[-1], prev_low), px * 0.945), 2),
        }

    # ── 5. Individual Smart-Money Turnover Shock ───────────────────────────
    money_shock = None
    # An 8×+ activity surge (like IVALUE Dec 4: +5.3% on 495 Cr / 220× vol)
    # is captured even if intraday volatility left an upper wick; moderate 2.4–8×
    # shocks must close firmly in the upper half.
    shock_ok = (
        (t_mult >= 8.0 and chg1d >= 4.0 and close_pos >= 0.22 and t_today >= 10.0)
        or (t_mult >= 2.4 and chg1d >= 1.5 and close_pos >= 0.54 and t_today >= 5.0)
    )
    active = (x["silent"] or x["sustained"]) and t_today >= 3 and chg1d >= -0.5
    if shock_ok or active:
        money_shock = {
            "label": ("Silent accumulation" if x["silent"] else "Sustained accumulation"
                      if x["sustained"] else "Fresh inflow"),
            "turnover_mult": round(t_mult, 1),
            "turnover_today_cr": round(t_today, 1),
            "turnover_20d_cr": round(t_20d, 1),
            "stop_anchor": round(max(lo[-1], low5, px * 0.935), 2),
        }

    # ── 6. Recent listings, long bases and awakening stocks ──
    emerging_rocket = None
    # A truncated fallback slice (e.g. 45-bar price_action feed) does NOT know
    # the real listing age — never mislabel established stocks as young listings.
    listed = (meta or {}).get("listed")
    age = None
    if listed and not (meta or {}).get("truncated_history") and sessions <= 380:
        try:
            import market_calendar
            start = dt.date.fromisoformat(listed)
            span = (dt.date.fromisoformat(asof) - start).days
            if 0 <= span <= 640:
                age = sum(market_calendar.trading_day(start + dt.timedelta(days=i))
                          for i in range(span + 1))
        except (TypeError, ValueError):
            pass
    is_young = age is not None and MIN_BARS <= age <= 380
    is_awakening = (t_20d <= 25.0 and t_today >= 5.0 and t_mult >= 3.0 and chg1d >= 2.5)
    ipo_base = is_young and px > high20 and coil15_w <= 25 and vol_shock >= 1.8
    if ((is_young and from_high_pct <= 14.0 and (ret20d >= 6.0 or vol_shock >= 2.0) and chg1d >= -2.5 and t_today >= 2.5)
            or (is_awakening and from_high_pct <= 18.0)
            or ((x["long_base"] or x["first_pullback"]) and t_today >= 3 and from_high_pct <= 15)):
        emerging_rocket = {
            "label": ("First post-breakout pullback" if x["first_pullback"] else
                      "IPO base breakout" if ipo_base else "Long base breakout" if x["long_base"]
                      else "Awakening stock" if is_awakening else "Recent listing"),
            "young": is_young,
            "sessions": age if is_young else sessions,
            "awakening": bool(is_awakening),
            "from_high_pct": round(from_high_pct, 1),
            "turnover_mult": round(t_mult, 1),
            "stop_anchor": round(max(low5, px * 0.935), 2),
        }

    if not coil_break and not (htf and htf["state"] == "breakout"):
        rt = x["retest"]
        if rt or x["watch"]:
            coil_break = dict(kind="retest" if rt else "watch",
                              label="Breakout retest" if rt else "VCP forming",
                              coil_days=20 if rt else 15, coil_width_pct=round(coil15_w, 1),
                              trigger=rt["trigger"] if rt else x["top"],
                              stop_anchor=round(min(lo[-3:]), 2), vol_mult=vol_shock)
    # ── 7. Pre-Breakout Morning Watchlist Footprint (BEFORE the big candle!) ──
    # Catches coiling small/mid-caps & recent IPOs 1-3 sessions before launch:
    #   · impulse_flag : prior thrust -> 1-7d dry-up / inside-bar flag at EMA20 (ARROWGREEN Dec 15)
    #   · ipo_coil     : recent listing (<380d) in tight 5-15d box near top (AJAXENGG Dec 11, RUBICON Dec 14)
    #   · stealth_accum: strong up/down vol or delivery inside tight coil near resistance
    #   · ema_pullback : prior thrust -> quiet 3-8d pullback resting on rising EMA20 (BAJAJHCARE Dec 11)
    #   · vcp_coil     : tightening volatility contraction within 3.8% of trigger
    pre_breakout = None
    ema20_prev5 = _ema(c[-65:-5], 20) if n >= 26 else ema20
    ema20_rising = bool(ema20 and ema20_prev5 and ema20 >= ema20_prev5 * 0.996)
    not_blown_off = chg1d <= 5.5 and (not ema20 or px <= ema20 * 1.12)
    if not_blown_off and ema20 and max(t_20d, t_max5) >= MIN_TURNOVER_CR:
        # Look back 2..10 sessions for an earlier impulse thrust (even without huge vol spike)
        prior_thrust = None
        for back in range(2, min(11, n - 4)):
            idx = n - 1 - back
            j1 = (c[idx] / c[idx - 1] - 1.0) * 100.0 if idx >= 1 else 0.0
            j3 = (c[idx] / c[idx - 3] - 1.0) * 100.0 if idx >= 3 else j1
            if j1 >= 4.0 or j3 >= 8.0:
                if prior_thrust is None or max(j1, j3) > prior_thrust["move_pct"]:
                    prior_thrust = {
                        "idx": idx, "back": back,
                        "move_pct": round(max(j1, j3), 1),
                        "peak_high": max(h[max(0, idx - 1):idx + 1]),
                    }
        # 7a. Impulse + Tight Flag / Inside Bar at EMA20
        if prior_thrust is not None and px >= ema20 * 0.975:
            pb_lo = min(lo[prior_thrust["idx"] + 1:])
            pb_hi = max(h[prior_thrust["idx"] + 1:])
            pull_pct = (prior_thrust["peak_high"] - pb_lo) / max(prior_thrust["peak_high"], 1e-6) * 100.0
            if pull_pct <= 16.0 and (tight_bar or (htf and htf.get("state") == "ready") or coil5_w <= 6.5):
                trig = round(max(h[-1], h[-2]) if is_inside else min(pb_hi, max(h[-2:])), 2)
                away = max(0.0, (trig / px - 1.0) * 100.0)
                if away <= 4.5:
                    stop = round(max(min(pb_lo, lo[-1]) * 0.995, px * 0.93), 2)
                    pre_breakout = {
                        "bucket": "impulse_flag",
                        "label": "Inside-Bar Flag at EMA20" if is_inside else "Impulse Tight Flag",
                        "trigger": trig, "away_pct": round(away, 2),
                        "stop": stop, "risk_pct": round(max(1.5, (trig - stop) / max(trig, 1e-6) * 100.0), 1),
                        "coil_width_pct": round(min(coil5_w, coil10_w), 1),
                        "inside_bar": is_inside,
                        "detail": f"+{prior_thrust['move_pct']}% impulse {prior_thrust['back']}d ago → {round(day_rng_pct, 1)}% tight pause near EMA20",
                    }
        # 7b. IPO / Recent Listing Tight Base or High-Tight Flag (<= 2 years listed, no 200-DMA veto)
        is_recent_ipo = is_young
        if not is_recent_ipo and listed and asof:
            try:
                is_recent_ipo = 0 <= (dt.date.fromisoformat(asof) - dt.date.fromisoformat(listed)).days <= 730
            except (TypeError, ValueError):
                is_recent_ipo = False
        if pre_breakout is None and is_recent_ipo:
            box_hi = coil5_hi if coil5_w <= 7.5 else coil10_hi
            box_lo = coil5_lo if coil5_w <= 7.5 else coil10_lo
            box_w = coil5_w if coil5_w <= 7.5 else coil10_w
            trig = round(max(box_hi, h[-1]), 2)
            away = max(0.0, (trig / px - 1.0) * 100.0)
            if box_w <= 12.5 and px >= ema20 * 0.985 and away <= 4.0 and from_high_pct <= 18.0:
                stop = round(max(box_lo * 0.995, px * 0.935), 2)
                pre_breakout = {
                    "bucket": "ipo_coil",
                    "label": "IPO High-Tight Base" if box_w <= 6.5 else "IPO Tight Coil",
                    "trigger": trig, "away_pct": round(away, 2),
                    "stop": stop, "risk_pct": round(max(1.5, (trig - stop) / max(trig, 1e-6) * 100.0), 1),
                    "coil_width_pct": round(box_w, 1),
                    "inside_bar": is_inside,
                    "detail": f"Recent listing ({age or sessions}d) coiled in {round(box_w, 1)}% box, {round(away, 1)}% below trigger",
                }
        # 7c. Stealth Delivery / Up-Down Volume Accumulation inside tight range
        if pre_breakout is None:
            deliv_mult = (delivery or {}).get("mult") or 0.0
            stealth_ok = (up_dn_vol_20 >= 1.85 and ret20d >= 2.0) or deliv_mult >= 1.4 or x["silent"] or x["sustained"]
            trig = round(max(coil10_hi, h[-1]), 2)
            away = max(0.0, (trig / px - 1.0) * 100.0)
            if stealth_ok and 2.2 <= coil10_w <= 13.0 and px >= ema20 * 0.98 and away <= 4.2 and from_high_pct <= 22.0:
                stop = round(max(coil10_lo * 0.995, px * 0.935), 2)
                pre_breakout = {
                    "bucket": "stealth_accum",
                    "label": "Stealth Delivery Coil" if deliv_mult >= 1.4 else "Pocket-Pivot Accumulation",
                    "trigger": trig, "away_pct": round(away, 2),
                    "stop": stop, "risk_pct": round(max(1.5, (trig - stop) / max(trig, 1e-6) * 100.0), 1),
                    "coil_width_pct": round(coil10_w, 1),
                    "inside_bar": is_inside,
                    "detail": f"Up/Dn vol {up_dn_vol_20:.1f}×" + (f" · Deliv {deliv_mult:.1f}×" if deliv_mult >= 1.2 else "") + f" inside {round(coil10_w, 1)}% 10D box",
                }
        # 7d. Quiet Multi-Day Pullback resting on rising EMA20 (BAJAJHCARE Dec 11 anatomy)
        if pre_breakout is None and ema20_rising and -2.2 <= dist_ema20 <= 3.0:
            had_trend = (prior_thrust is not None) or ret20d >= 4.0 or ret60d >= 8.0
            if had_trend and coil10_w <= 12.0 and chg1d >= -2.5:
                trig = round(max(h[-2:], default=h[-1]), 2)
                away = max(0.0, (trig / px - 1.0) * 100.0)
                if away <= 4.5:
                    stop = round(max(min(lo[-3:], default=lo[-1]) * 0.99, ema20 * 0.965, px * 0.94), 2)
                    pre_breakout = {
                        "bucket": "ema_pullback",
                        "label": "EMA20 Dry-Up Pullback",
                        "trigger": trig, "away_pct": round(away, 2),
                        "stop": stop, "risk_pct": round(max(1.5, (trig - stop) / max(trig, 1e-6) * 100.0), 1),
                        "coil_width_pct": round(coil10_w, 1),
                        "inside_bar": is_inside,
                        "detail": f"Quiet pullback resting {dist_ema20:+.1f}% from rising EMA20 · {round(coil10_w, 1)}% 10D range",
                    }
        # 7e. Tight VCP / Volatility Contraction near trigger
        if pre_breakout is None and px >= ema20 * 0.985:
            trig = round(x["top"] if x["watch"] else max(coil10_hi, h[-1]), 2)
            away = max(0.0, (trig / px - 1.0) * 100.0)
            if (x["watch"] or (coil_ratio <= 0.85 and coil10_w <= 11.0)) and away <= 3.8 and from_high_pct <= 20.0:
                stop = round(max((x["floor"] if x["watch"] else coil10_lo) * 0.995, px * 0.935), 2)
                pre_breakout = {
                    "bucket": "vcp_catalyst",
                    "label": "Tight VCP Coil",
                    "trigger": trig, "away_pct": round(away, 2),
                    "stop": stop, "risk_pct": round(max(1.5, (trig - stop) / max(trig, 1e-6) * 100.0), 1),
                    "coil_width_pct": round(coil10_w, 1),
                    "inside_bar": is_inside,
                    "detail": f"Volatility contracted ({coil_ratio:.2f}× ATR) · {round(coil10_w, 1)}% range, {round(away, 1)}% to trigger",
                }

    # The event universe survives even when no price pattern has fired.
    # A new filing can therefore surface a stock between end-of-day scans.
    levels = m.get("early_levels")
    if levels is not None and symbol and all(.70 < b/a < 1.30 for a, b in zip(c[-21:], c[-20:])):
        impulse = any(1.04 <= c[i]/c[i-1] < 1.30 and v[i] >= 2 * _median(v[i-20:i])
                      for i in range(max(20, n-11), n-1))
        first = (chg1d >= 2 and rvol >= 2 and vol_prev < 1.5*vol_med20 and close_pos >= .60)
        width = max(h[-60:])/min(lo[-60:])-1
        reverse = (n >= 60 and .20 < width <= .35 and px >= max(h[-60:])*.96
                   and px > sma50 and coil10_w <= 12 and ema20_rising)
        levels[symbol] = dict(asof=asof, price=round(px, 2), high=round(h[-1], 2),
                              high60=round(max(h[-60:]), 2), high20=round(max(h[-20:]), 2),
                              low5=round(low5, 2),
                              closes_20=[round(z, 2) for z in c[-20:]],
                              turnover_20d_cr=round(t_20d, 2), rvol=rvol,
                              chg1d_pct=round(chg1d, 2), coil10_w=round(coil10_w, 2),
                              first=first, reversal=reverse, impulse=impulse, pre_breakout=pre_breakout,
                              delivery={k: delivery[k] for k in ("value_x", "value_cr", "pct", "prior_impulse", "asof")
                                        if delivery and k in delivery})
    delivery_signal = delivery and delivery["mult"] >= 1.5 and chg1d >= 1
    # Only keep rows that matched at least one tape setup (keeps feed compact!)
    if not any((coil_break, htf, ema_pullback, confirmed_dip, money_shock, emerging_rocket,
                delivery_signal, pre_breakout, m.get("deal_candidate") and chg1d >= .5)):
        return None

    return {
        "recipe": signals.RECIPE,
        "signals": x, "delivery": delivery, "turnover_base_cr": round(max(t_base, .25), 2),
        "symbol": str(symbol or m.get("symbol") or "").strip().upper(),
        "name": m.get("name") or symbol or "",
        "sector": m.get("sector") or None,
        "asof": asof,
        "listed": listed,
        "sessions": sessions,
        "price": round(px, 2),
        "open": round(o[-1], 2),
        "high": round(h[-1], 2),
        "low": round(lo[-1], 2),
        "prev_close": round(prev_c, 2),
        "chg1d_pct": round(chg1d, 2),
        "ret5d_pct": round(ret5d, 1),
        "ret10d_pct": round(ret10d, 1),
        "ret20d_pct": round(ret20d, 1),
        "ret60d_pct": round(ret60d, 1),
        "close_pos": round(close_pos, 2),
        "atr14_pct": round(atr14_pct, 2),
        "ema10": round(ema10, 2) if ema10 else None,
        "ema20": round(ema20, 2) if ema20 else None,
        "sma50": round(sma50, 2) if sma50 else None,
        "rsi2": round(rsi2, 1) if rsi2 is not None else None,
        "rvol": round(rvol, 2),
        "rvol_quiet": round(rvol_quiet, 2),
        "vol_vs_prev": round(vol_vs_prev, 2),
        "turnover_today_cr": round(t_today, 1),
        "turnover_20d_cr": round(t_20d, 1),
        "turnover_mult": round(t_mult, 1),
        "from_high_pct": round(from_high_pct, 1),
        "high20": round(high20, 2),
        "high252": round(high252, 2),
        "low5": round(low5, 2),
        "coil_break": coil_break,
        "htf": htf,
        "ema_pullback": ema_pullback,
        "confirmed_dip": confirmed_dip,
        "money_shock": money_shock,
        "emerging_rocket": emerging_rocket,
        "pre_breakout": pre_breakout,
        "up_dn_vol_20": up_dn_vol_20,
        "coil_ratio": coil_ratio,
        "coil10_w": round(coil10_w, 1),
        "inside_bar": is_inside,
        "closes_20": [round(val, 2) for val in c[-20:]],
    }


def _swing_plan(px, stop_anchor, atr14_pct, called_on=None, hold_days=14, hold_text="1–2 weeks", key=None):
    """
    Daily swing geometry:
      · Exit / stop anchored at swing/flag low, clamped strictly to 3.5%–6.5%
      · Swing Dips (quick): realistic mean-reversion target +5.5% to +7.5% over 5 sessions.
      · Trend/Momentum lists (breakout, technical, flow, emerging): +8% to +14% over
        10 sessions, with closing-basis stop protection (plus 1.5× intraday catastrophe guard)
        and breakeven stop trail once +5% in favour.
    """
    px = float(px)
    atr_risk = max(3.5, min(6.5, (float(atr14_pct or 3.0)) * 1.35))
    raw_risk = ((px - float(stop_anchor)) / px * 100.0) if (stop_anchor and float(stop_anchor) < px) else atr_risk
    risk_pct = round(max(3.5, min(6.5, raw_risk if 3.2 <= raw_risk <= 6.8 else atr_risk)), 1)
    stop = round(px * (1.0 - risk_pct / 100.0), 2)
    is_dip = key == "quick"
    if is_dip:
        aim_pct = round(max(5.5, min(7.5, risk_pct * 1.5)), 1)
    else:
        aim_pct = round(max(8.0, min(14.0, risk_pct * 2.0)), 1)
    aim = round(px * (1.0 + aim_pct / 100.0), 2)
    day = called_on or _now_ist().date()
    if isinstance(day, str):
        try:
            day = dt.date.fromisoformat(day[:10])
        except Exception:
            day = _now_ist().date()
    review = (day + dt.timedelta(days=hold_days)).isoformat()
    plan = {
        "style": "hold",
        "entry": round(px, 2),
        "stop": stop,
        "risk_pct": risk_pct,
        "aim": aim,
        "aim_pct": aim_pct,
        "hold_days": hold_days,
        "hold_text": hold_text,
        "review_on": review,
    }
    if is_dip:
        plan["note"] = (f"Mean-reversion horizon ({hold_text}). Tight invalidation below "
                        f"₹{stop:,.2f} (−{risk_pct:.1f}%); quick bounce zone ₹{aim:,.2f} (+{aim_pct:.1f}%).")
    else:
        plan["stop_mode"] = "close"
        plan["trail_be_pct"] = 5.0
        plan["note"] = (f"Swing horizon ({hold_text}). Closing exit below ₹{stop:,.2f} (−{risk_pct:.1f}%), "
                        f"trail stop to entry after +5%; target zone ₹{aim:,.2f} (+{aim_pct:.0f}%).")
    return plan


def _quality_badge(sym, fund_row):
    """
    Honest quality/risk tag — NEVER a hard exclusion. Tells the trader in one
    glance whether a fast tape mover has strong fundamentals or is pure
    momentum requiring strict stop discipline.
    """
    comp = _finite((fund_row or {}).get("composite"))
    trap = (fund_row or {}).get("forensic_risk") or (fund_row or {}).get("trap_flag")
    if comp is not None and comp < 50:
        return {
            "code": "pure_momentum",
            "tone": "warn",
            "label": f"Pure Momentum · Score {int(round(comp))} · Tight Exit",
            "detail": (f"Altaha fundamental score is {comp:.0f}/100. This setup is driven by "
                       "volume and price action, not fundamentals — respect the tight exit level."),
        }
    if trap:
        return {
            "code": "pure_momentum_trap",
            "tone": "warn",
            "label": "Pure Momentum · Forensic Flag · Tight Exit",
            "detail": "Forensic screen flagged accounting/balance-sheet cautions. Treat strictly as a short-term tape setup.",
        }
    if comp is not None and comp >= 65:
        return {
            "code": "quality_momentum",
            "tone": "gain",
            "label": f"Quality + Momentum · Score {int(round(comp))}",
            "detail": f"Altaha Score {comp:.0f}/100: strong fundamentals backing the tape move.",
        }
    return {
        "code": "tape_momentum",
        "tone": "info",
        "label": "Tape Momentum · Tight Exit",
        "detail": "Selected purely on volume shock, tightness and price action — manage with the tight exit level.",
    }


def _score_candidate(key, snap, deal=None, deliv=None):
    """
    Return (score_0_100, pattern_label, why_list, evidence_list, stop_anchor)
    for one list key, or None if the stock does not match that tape setup.
    """
    px = snap["price"]
    vol_shock = max(snap.get("rvol") or 1.0, snap.get("rvol_quiet") or 1.0)
    t_mult = snap.get("turnover_mult") or 1.0
    t_cr = snap.get("turnover_today_cr") or 0.0
    chg = snap.get("chg1d_pct") or 0.0
    cpos = snap.get("close_pos") or 0.5
    from_hi = snap.get("from_high_pct") or 0.0
    ev = []

    def add_ev(factor, detail, met=True):
        ev.append({"factor": factor, "detail": detail, "share_pct": None,
                   "points": 1 if met else 0, "of": 1})

    def _sweet_move(pct, peak=4.0, width=4.0, max_pts=7.0):
        # Bell-shaped reward peaking at clean breakout/bounce moves without rewarding +12% blowoffs.
        return max(0.0, max_pts * (1.0 - min(1.0, abs(pct - peak) / width)))

    if key == "breakout":
        cb = snap.get("coil_break")
        htf = snap.get("htf") if (snap.get("htf") or {}).get("state") == "breakout" else None
        if not cb and not htf:
            return None
        if htf and (not cb or htf.get("vol_expand", 0) >= cb.get("vol_mult", 0) * 0.7):
            pat = htf["label"]
            stop_anchor = htf["stop_anchor"]
            score = (
                48.0
                + min(13.0, math.log1p(max(htf["vol_expand"], 1.0)) * 5.0)
                + _sweet_move(chg, peak=4.5, width=4.5, max_pts=7.0)
                + min(7.0, cpos * 7.0)
                + max(0.0, 5.0 - from_hi * 0.35)
            )
            why = [
                f"{pat} · +{chg:.1f}% on {htf['vol_expand']:.1f}× volume expansion",
                f"Prior +{htf['thrust_pct']:.0f}% thrust dried up to {int(htf['dry_ratio']*100)}% vol, then broke ₹{htf['trigger']:,.2f}",
                f"Turnover ₹{t_cr:,.1f} Cr ({t_mult:.1f}× normal)",
            ]
            add_ev("High-tight flag", f"+{htf['thrust_pct']:.0f}% prior thrust paused {htf['flag_days']} sessions with volume shrinking to {int(htf['dry_ratio']*100)}%.")
            add_ev("Launch bar", f"Closed up {chg:.1f}%, clearing ₹{htf['trigger']:,.2f} on {htf['vol_expand']:.1f}× volume (top {max(1, 100 - int(cpos*100))}% of range).")
            add_ev("Turnover", f"₹{t_cr:,.1f} Cr traded today ({t_mult:.1f}× baseline).")
        else:
            pat = cb["label"]
            stop_anchor = cb["stop_anchor"]
            score = (
                46.0
                + min(14.0, math.log1p(max(vol_shock, 1.0)) * 5.2)
                + min(8.0, max(0.0, 18.0 - cb["coil_width_pct"]) * 0.5)
                + _sweet_move(chg, peak=4.0, width=4.0, max_pts=6.0)
                + min(6.0, cpos * 6.0)
                + max(0.0, 5.0 - from_hi * 0.35)
            )
            why = [
                f"{pat} · {vol_shock:.1f}× volume shock (+{chg:.1f}%)",
                f"Broke {cb['coil_days']}D range ({cb['coil_width_pct']:.1f}% wide) above ₹{cb['trigger']:,.2f}",
                f"Closed in top {max(1, 100 - int(cpos*100))}% of day's range · ₹{t_cr:,.1f} Cr turnover",
            ]
            add_ev("Tight coil", f"{cb['coil_days']}-session base {cb['coil_width_pct']:.1f}% wide before breaking ₹{cb['trigger']:,.2f}.")
            add_ev("Volume shock", f"{vol_shock:.1f}× usual volume (₹{t_cr:,.1f} Cr today), closing +{chg:.1f}%.")
            add_ev("Near high", f"{from_hi:.1f}% below the available high.")
        if cb and pat == cb["label"] and cb.get("kind") in ("watch", "retest"):
            score = min(score, 74.0)
            why = [f"{pat} · resistance ₹{cb['trigger']:,.2f} · {vol_shock:.1f}× volume"]
            ev = []
            add_ev("Resistance", "Await a volume breakout." if cb["kind"] == "watch"
                   else "Price revisited a previously cleared 20-day high and closed above it.")
        return round(min(84.0, score), 1), pat, why, ev, stop_anchor

    if key == "technical":
        htf = snap.get("htf")
        ep = snap.get("ema_pullback")
        if htf:
            pat = htf["label"]
            stop_anchor = htf["stop_anchor"]
            dry_bonus = max(0.0, (0.45 - htf["dry_ratio"]) * 28.0)
            score = (
                48.0
                + min(11.0, htf["thrust_pct"] * 0.45)
                + min(12.0, dry_bonus)
                + (5.0 if htf["state"] == "breakout" else 4.0)
                + max(0.0, 4.0 - from_hi * 0.25)
            )
            if htf["state"] == "ready":
                why = [
                    f"{pat} · vol dried to {int(htf['dry_ratio']*100)}% of thrust · watch above ₹{htf['trigger']:,.2f}",
                    f"Follows +{htf['thrust_pct']:.0f}% power surge · EMA-20 ₹{snap['ema20']:,.2f}",
                ]
                add_ev("Power thrust", f"Surged +{htf['thrust_pct']:.0f}% recently on heavy volume.")
                add_ev("Volume dry-up", f"Rested {htf['flag_days']} sessions with volume shrinking to {int(htf['dry_ratio']*100)}% of peak.")
                add_ev("Launch trigger", f"Watch for a volume break above ₹{htf['trigger']:,.2f}.")
            else:
                why = [
                    f"{pat} · turning up +{chg:.1f}% on {htf['vol_expand']:.1f}× vol",
                    f"After +{htf['thrust_pct']:.0f}% surge and {htf['flag_days']}-day dry-up flag",
                ]
                add_ev("Power thrust", f"Surged +{htf['thrust_pct']:.0f}% on heavy volume.")
                add_ev("Flag turn-up", f"Turned up +{chg:.1f}% out of {htf['flag_days']}D dry-up flag above ₹{htf['trigger']:,.2f}.")
            return round(min(82.0, score), 1), pat, why, ev, stop_anchor
        if ep:
            pat = ep["label"]
            stop_anchor = ep["stop_anchor"]
            score = (
                46.0
                + min(12.0, max(0.0, snap.get("ret20d_pct") or 0.0) * 0.45)
                + _sweet_move(chg, peak=2.5, width=3.0, max_pts=7.0)
                + min(7.0, cpos * 7.0)
                + max(0.0, 6.0 - abs(ep["dist_ema20_pct"]))
            )
            why = [
                f"{pat} · +{chg:.1f}% green bounce off moving average",
                f"20D gain +{snap.get('ret20d_pct', 0):.0f}% · {ep['dist_ema20_pct']:+.1f}% vs EMA-20 · {vol_shock:.1f}× vol",
            ]
            add_ev("Active trend", f"+{snap.get('ret20d_pct', 0):.1f}% over 20 sessions, EMA-20 ₹{snap['ema20']:,.2f}.")
            add_ev("Green turn-up", f"Closed +{chg:.1f}% in upper {int(cpos*100)}% of day's range.")
            return round(min(80.0, score), 1), pat, why, ev, stop_anchor
        return None

    if key == "quick":
        cd = snap.get("confirmed_dip")
        if not cd:
            return None
        pat = (snap.get("signals") or {}).get("candle", cd["label"])
        stop_anchor = cd["stop_anchor"]
        score = (
            48.0
            + min(10.0, max(0.0, 7.0 - abs(abs(cd["prior_drop_pct"]) - 5.0)) * 1.4)
            + _sweet_move(chg, peak=2.5, width=2.5, max_pts=8.0)
            + (6.0 if cd.get("reclaimed_high") else 3.0)
            + min(6.0, cpos * 6.0)
        )
        why = [
            f"{pat} · +{chg:.1f}% green bounce after {cd['prior_drop_pct']:.1f}% flush",
            f"Reclaimed prior {'high' if cd.get('reclaimed_high') else 'midpoint'} on {snap.get('vol_vs_prev', 1.0):.1f}× yesterday's volume",
        ]
        add_ev("Short-term flush", f"Pulled back {cd['prior_drop_pct']:.1f}% in 5 sessions while holding trend support.")
        add_ev("Green confirmation", f"Reversed +{chg:.1f}% closing in top {max(1, 100 - int(cpos*100))}% of range on {snap.get('vol_vs_prev', 1.0):.1f}× prior vol.")
        return round(min(80.0, score), 1), pat, why, ev, stop_anchor

    if key == "flow":
        ms = snap.get("money_shock")
        has_buy_deal = bool(deal and str(deal.get("side") or "").upper() == "BUY" and (_finite(deal.get("net_cr")) or 0) >= 2.0)
        deliv_mult = _finite((deliv or {}).get("mult")) or 0.0
        deliv_pct = _finite((deliv or {}).get("pct")) or 0.0
        has_deliv = deliv_mult >= 1.5 and chg >= 1.0
        if not ms and not (has_buy_deal and chg >= 0.5) and not has_deliv:
            return None
        pat = ms["label"] if ms else "Fresh inflow"
        stop_anchor = (ms["stop_anchor"] if ms else max(snap.get("low5") or px * 0.94, px * 0.94))
        deal_bonus = 7.0 if has_buy_deal else 0.0
        deliv_bonus = min(8.0, (deliv_mult - 1.0) * 4.0) if has_deliv else 0.0
        score = (
            46.0
            + min(13.0, math.log1p(max(t_mult, 1.0)) * 5.0)
            + _sweet_move(chg, peak=3.0, width=4.0, max_pts=6.0)
            + deal_bonus + deliv_bonus
        )
        bits = [f"{t_mult:.1f}× turnover (₹{t_cr:,.1f} Cr today, {chg:+.1f}%)"]
        if has_buy_deal:
            bits.append(f"Net {'block' if deal.get('block') else 'bulk'} inflow ₹{float(deal['net_cr']):,.1f} Cr")
        if has_deliv:
            bits.append(f"Delivery {deliv_pct:.0f}% ({deliv_mult:.1f}× usual)")
        why = bits + [f"Baseline ₹{snap.get('turnover_base_cr', snap.get('turnover_20d_cr', 0)):,.1f} Cr → ₹{t_cr:,.1f} Cr today"]
        add_ev("Turnover", f"₹{t_cr:,.1f} Cr traded today vs ₹{snap.get('turnover_base_cr', snap.get('turnover_20d_cr', 0)):,.1f} Cr baseline ({t_mult:.1f}×).")
        if has_buy_deal:
            add_ev("Large deal", f"Net {'block' if deal.get('block') else 'bulk'} inflow ₹{float(deal['net_cr']):,.1f} Cr ({deal.get('client') or 'disclosed client'}).")
        if has_deliv:
            add_ev("Delivery surge", f"Delivery {deliv_pct:.0f}% ({deliv_mult:.1f}× prior 20-day median quantity).")
        add_ev("Price action", f"Session {chg:+.1f}% (top {max(1, 100 - int(cpos*100))}% of range).")
        return round(min(82.0, score), 1), pat, why, ev, stop_anchor

    if key == "emerging":
        em = snap.get("emerging_rocket")
        if not em:
            return None
        pat = em["label"]
        stop_anchor = em["stop_anchor"]
        score = (
            47.0
            + min(12.0, math.log1p(max(t_mult, vol_shock)) * 4.8)
            + min(9.0, max(0.0, snap.get("ret20d_pct") or 0.0) * 0.35)
            + max(0.0, 8.0 - from_hi * 0.5)
            + _sweet_move(chg, peak=4.0, width=4.5, max_pts=5.0)
        )
        if pat in ("Long base breakout", "First post-breakout pullback", "IPO base breakout"):
            why = [f"{pat} · {vol_shock:.1f}× volume · {from_hi:.1f}% below high"]
        elif em.get("awakening"):
            why = [
                f"Quiet stock awakening · {t_mult:.1f}× turnover shock (₹{t_cr:,.1f} Cr, +{chg:.1f}%)",
                f"Within {from_hi:.1f}% of high · 20D move {snap.get('ret20d_pct', 0):+.0f}%",
            ]
            add_ev("Awakening volume", f"Baseline ₹{snap.get('turnover_20d_cr', 0):,.1f} Cr/day surged {t_mult:.1f}× to ₹{t_cr:,.1f} Cr today.")
        else:
            why = [
                f"Recent listing ({em['sessions']} sessions) · {from_hi:.1f}% from high · {vol_shock:.1f}× vol",
                f"20D return {snap.get('ret20d_pct', 0):+.0f}% · ₹{t_cr:,.1f} Cr turnover",
            ]
            add_ev("Recent listing", f"{em['sessions']} trading sessions on NSE, holding within {from_hi:.1f}% of its high.")
        add_ev("Momentum", f"20D return {snap.get('ret20d_pct', 0):+.1f}%, today {chg:+.1f}%.")
        return round(min(82.0, score), 1), pat, why, ev, stop_anchor

    return None


def _live_alert_row(key, a, fund_idx=None, called_on=None):
    """Turn a live intraday UP breakout alert into a top-ranked Ideas row."""
    sym = str(a.get("symbol") or "").strip().upper()
    if not sym:
        return None
    entry = _finite(a.get("entry")) or _finite(a.get("price"))
    price = _finite(a.get("live_price"))
    price = entry if price is None else price
    stop, target = _finite(a.get("stop")), _finite(a.get("target"))
    live_pnl = _finite(a.get("live_pnl_pct"))
    if (not entry or not stop or not target or not 0 < stop < entry < target
            or not stop < price < target or price < entry * 0.995
            or (live_pnl is not None and live_pnl < 0)
            or a.get("outcome") or a.get("live_outcome")):
        return None
    risk_pct = round((entry - stop) / entry * 100.0, 1)
    aim_pct = round((target - entry) / entry * 100.0, 1)
    lane = str(a.get("engine") or a.get("lane") or "").lower()
    if not lane:
        lane = "swing" if (a.get("hold_days") or str(a.get("kind") or "").startswith("SW_")) else (
            "select" if (a.get("select") or a.get("is_select")) else "classic")
    lane_lbl = "📈 LIVE SWING" if lane == "swing" else ("★ LIVE SELECT" if lane == "select" else "⚡ LIVE BREAKOUT")
    setup_lbl = str(a.get("setup") or a.get("headline") or "Intraday Breakout")
    rvol = _finite(a.get("rvol")) or _finite(a.get("day_rvol"))
    spec = TAPE_SPECS[key]
    fund = (fund_idx or {}).get(sym) or {}
    qbadge = _quality_badge(sym, fund)
    why = [
        f"{lane_lbl} · {setup_lbl}" + (f" ({rvol:.1f}× vol)" if rvol else ""),
        f"Triggered at {a.get('time') or 'live'} near ₹{float(a.get('entry') or entry):,.2f}",
    ]
    return {
        "symbol": sym,
        "name": listings.company_name(sym, fund.get("name"), a.get("name")),
        "sector": fund.get("sector") or a.get("sector"),
        "price": round(price, 2),
        "composite": fund.get("composite"),
        "list": key,
        "setup": spec["setup"],
        "setup_key": spec["setup_key"],
        "horizon": spec["hold_text"],
        "pattern": f"LIVE NOW · {setup_lbl}",
        "live_now": True,
        "timing": dict(state="extended" if price > entry * 1.06 else "confirmed",
                       trigger=entry, invalidation=stop, distance_pct=round((entry/price-1)*100, 2)),
        "primary_setup": key, "matches": [key],
        "live_lane": lane,
        "live_time": a.get("time"),
        "tape_engine": True,
        "rvol": round(rvol, 1) if rvol else None,
        "chg1d_pct": _finite(a.get("live_pnl_pct")),
        "conviction": round(max(85.0, float(_finite(a.get("score")) or 86.0)), 1),
        "rank_score": round(max(85.0, float(_finite(a.get("score")) or 86.0)), 1),
        "conviction_band": "High",
        "conviction_why": "Firing live in today's session on heavy volume.",
        "why": why,
        "thesis": spec["idea"],
        "quality_tag": qbadge,
        "cautions": [qbadge] if qbadge["tone"] == "warn" else [],
        "plan": {
            "style": "hold",
            "entry": round(float(a.get("entry") or entry), 2),
            "stop": round(stop, 2),
            "risk_pct": risk_pct,
            "aim": round(target, 2),
            "aim_pct": aim_pct,
            "hold_days": int(_finite(a.get("hold_days")) or spec["hold_days"]),
            "hold_text": "Live session" if lane != "swing" else "5–15 days",
            "note": f"Live trigger ₹{float(a.get('entry') or entry):,.2f} · exit ₹{stop:,.2f} (−{risk_pct:.1f}%) · target ₹{target:,.2f} (+{aim_pct:.1f}%).",
        },
        "evidence": [
            {"factor": "Live trigger", "detail": f"{lane_lbl} fired at {a.get('time') or 'session'} on {setup_lbl}.", "points": 1, "of": 1, "share_pct": None},
            {"factor": "Levels", "detail": f"Trigger ₹{float(a.get('entry') or entry):,.2f}, exit ₹{stop:,.2f}, target ₹{target:,.2f}.", "points": 1, "of": 1, "share_pct": None},
        ],
    }


def rank_list(key, snaps, *, limit=DEFAULT_LIMIT, sector_cap=DEFAULT_SECTOR_CAP,
              deals_idx=None, delivery_idx=None, live_alerts=None,
              fundamental_idx=None, exclude_adverse=None, called_on=None,
              regime_weak=False):
    """
    Rank up to five picks for each technical list on the Ideas page (or up to
    two leaders when the broader index regime is weak/hostile).
    Zero fundamental/score vetoes. Max `sector_cap` per sector.
    """
    if key not in TAPE_SPECS:
        return []
    spec = TAPE_SPECS[key]
    lim = max(1, min(int(limit or DEFAULT_LIMIT), 15))
    if regime_weak:
        lim = min(lim, 2)
    cap = max(1, int(sector_cap or DEFAULT_SECTOR_CAP))
    fund_idx = fundamental_idx or {}
    deals_idx = deals_idx or {}
    delivery_idx = delivery_idx or {}
    adverse_set = set(exclude_adverse or ())

    chosen = []
    seen = set()
    per_sector = {}

    # 1. Live market-hours UP breakouts bubble to the top of Breakouts & Money Flow
    if live_alerts and key in ("breakout", "flow"):
        max_live = min(2 if key == "breakout" else 1, lim)
        live_up = []
        for a in live_alerts:
            if not isinstance(a, dict) or not a.get("symbol"):
                continue
            if str(a.get("direction") or "UP").upper() == "DOWN":
                continue
            if a.get("outcome") in ("STOP", "CLOSED"):
                continue
            sym = str(a["symbol"]).strip().upper()
            if sym in adverse_set:
                continue
            lane = str(a.get("engine") or a.get("lane") or "").lower()
            prio = 0 if lane == "swing" else (1 if lane == "select" else 2)
            sc = _finite(a.get("score")) or 65.0
            live_up.append((prio, -sc, a))
        live_up.sort(key=lambda t: (t[0], t[1]))
        for _, _, a in live_up:
            if len(chosen) >= max_live:
                break
            sym = str(a["symbol"]).strip().upper()
            if sym in seen:
                continue
            # An upward price alert alone is insufficient evidence for Money Flow.
            daily = snaps.get(sym) if isinstance(snaps, dict) else None
            if key == "flow" and (not daily or not _score_candidate(
                    key, daily, deals_idx.get(sym), delivery_idx.get(sym) or daily.get("delivery"))):
                continue
            row = _live_alert_row(key, a, fund_idx=fund_idx, called_on=called_on)
            if not row:
                continue
            row["primary_setup"] = "breakout"
            if daily:
                row["matches"] = [k for k in TAPE_LISTS if k == "breakout" or _score_candidate(
                    k, daily, deals_idx.get(sym), delivery_idx.get(sym) or daily.get("delivery"))]
                row["delivery"] = delivery_idx.get(sym) or daily.get("delivery")
            sec = row.get("sector") or "Unknown"
            if sec != "Unknown" and per_sector.get(sec, 0) >= cap:
                continue
            seen.add(sym)
            if sec != "Unknown":
                per_sector[sec] = per_sector.get(sec, 0) + 1
            chosen.append(row)

    # 2. Score every pure-tape snapshot for this list
    scored = []
    for raw in (snaps.values() if isinstance(snaps, dict) else (snaps or [])):
        if not isinstance(raw, dict):
            continue
        sym = str(raw.get("symbol") or "").strip().upper()
        if not sym or sym in seen or sym in adverse_set:
            continue
        delivery = delivery_idx.get(sym) or raw.get("delivery")
        if delivery and delivery.get("asof") and delivery["asof"] != raw.get("asof"):
            delivery = None
        deal = deals_idx.get(sym)
        res = _score_candidate(key, raw, deal=deal, deliv=delivery)
        if res is None:
            continue
        score, pat, why, ev, stop_anchor = res
        choices = {}
        for other in TAPE_LISTS:
            candidate = res if other == key else _score_candidate(other, raw, deal, delivery)
            if not candidate:
                continue
            base, label, _, _, anchor = candidate
            adjust, reasons, warnings, size = signals.assess(raw, other, label, fund_idx.get(sym) or {}, delivery, deal)
            timing = signals.timing(raw, other, label, anchor)
            if timing["state"] == "extended":
                adjust -= 18
                warnings.append("Extended move · wait for pullback")
            points = round(min(96.0, max(0.0, base + adjust)), 1)
            choices[other] = (points, timing, reasons, warnings, size)
        primary = max(choices, key=lambda k: (choices[k][1]["state"] == "confirmed", choices[k][0]))
        score, timing, reasons, warnings, size = choices[key]
        # Weak-market throttle: require strong non-extended leaders outperforming Nifty.
        if regime_weak:
            rs_val = raw.get("relative20")
            if timing["state"] == "extended" or score < 62.0 or (rs_val is not None and rs_val < 0):
                continue
        extra = dict(primary_setup=primary, matches=list(choices), timing=timing,
                     signals=raw.get("signals"), delivery=delivery, size_band=size,
                     high=raw.get("high252"), ema20=raw.get("ema20"), ema10=raw.get("ema10"))
        flag = raw.get("htf") or {}
        if flag.get("label") == pat:
            extra.update(flag_days=flag["flag_days"], dry_ratio=flag["dry_ratio"])
        elif key == "breakout":
            extra["base_days"] = (raw.get("coil_break") or {}).get("coil_days")
        elif key == "quick":
            extra["prior_drop_pct"] = raw["confirmed_dip"]["prior_drop_pct"]
        why.extend(reasons)
        state_prio = 0 if timing["state"] in ("confirmed", "near_trigger") else (1 if timing["state"] == "developing" else 2)
        prim_prio = 0 if primary == key else 1
        scored.append((state_prio, prim_prio, -score, -(raw.get("turnover_today_cr") or 0.0), sym, raw, pat, why, ev, stop_anchor, extra, warnings))

    scored.sort(key=lambda t: (t[0], t[1], t[2], t[3], t[4]))

    for _sp, _pp, neg_score, _nt, sym, raw, pat, why, ev, stop_anchor, extra, warnings in scored:
        score = -neg_score
        if len(chosen) >= lim:
            break
        fund = fund_idx.get(sym) or {}
        sec = raw.get("sector") or fund.get("sector") or "Unknown"
        if sec != "Unknown" and per_sector.get(sec, 0) >= cap:
            continue
        if sec != "Unknown":
            per_sector[sec] = per_sector.get(sec, 0) + 1
        seen.add(sym)
        qbadge = _quality_badge(sym, fund)
        plan = _swing_plan(raw["price"], stop_anchor, raw.get("atr14_pct"),
                           called_on=called_on, hold_days=spec["hold_days"],
                           hold_text=spec["hold_text"], key=key)
        vol_mult = max(raw.get("rvol") or 1.0, raw.get("rvol_quiet") or 1.0)
        extra["timing"]["invalidation"] = plan["stop"]
        if extra["timing"]["state"] in ("developing", "near_trigger"):
            plan["style"] = "watch"
            plan["note"] = "Await confirmation above the marked level."
        band = "High" if score >= 82 else ("Moderate" if score >= 68 else "Speculative")
        chosen.append({
            **extra,
            "symbol": sym,
            "name": listings.company_name(sym, raw.get("name"), fund.get("name")),
            "sector": None if sec == "Unknown" else sec,
            "price": raw["price"],
            "price_asof": raw.get("asof"),
            "listed": raw.get("listed"),
            "composite": fund.get("composite"),
            "avg_turnover_cr": raw.get("turnover_20d_cr"),
            "list": key,
            "setup": spec["setup"],
            "setup_key": spec["setup_key"],
            "horizon": spec["hold_text"],
            "pattern": pat,
            "tape_engine": True,
            "live_now": False,
            "rvol": round(vol_mult, 1),
            "turnover_mult": raw.get("turnover_mult"),
            "turnover_today_cr": raw.get("turnover_today_cr"),
            "chg1d_pct": raw.get("chg1d_pct"),
            "ret5d_pct": raw.get("ret5d_pct"),
            "ret20d_pct": raw.get("ret20d_pct"),
            "from_high_pct": raw.get("from_high_pct"),
            "conviction": score,
            "rank_score": score,
            "conviction_band": band,
            "conviction_why": f"Setup rank #{len(chosen) + 1} on {spec['label']}.",
            "why": why,
            "thesis": spec["idea"],
            "evidence": ev,
            "plan": plan,
            "quality_tag": qbadge,
            "cautions": ([dict(tone="warn", label=w, detail="") for w in warnings]
                         + ([qbadge] if qbadge["tone"] == "warn" else [])),
            "pick_rank": len(chosen) + 1,
        })

    for idx, row in enumerate(chosen, 1):
        row["pick_rank"] = idx
    return chosen


# ---------------------------------------------------------------------------
# Feed persistence & Day-1 fallback from price_action_feed.json
# ---------------------------------------------------------------------------

def _trim_feed(reads):
    """Keep the strongest MAX_STORED tape candidates so disk/RAM stays tiny."""
    items = []
    for sym, r in (reads or {}).items():
        if not isinstance(r, dict):
            continue
        r = dict(r, symbol=str(sym or r.get("symbol") or "").strip().upper())
        if not r["symbol"]:
            continue
        power = max(r.get("rvol") or 1.0, r.get("rvol_quiet") or 1.0, r.get("turnover_mult") or 1.0)
        if r.get("htf"):
            power += 5.0
        if r.get("coil_break"):
            power += 4.0
        if r.get("confirmed_dip") or r.get("ema_pullback"):
            power += 4.0
        if r.get("pre_breakout"):
            pb = r["pre_breakout"]
            power += 4.5 + (1.5 if pb.get("inside_bar") else 0.0) + max(0.0, 2.0 - (pb.get("away_pct") or 2.0) * 0.4)
        power = max(power, (r.get("delivery") or {}).get("mult", 0))
        items.append((power, r["symbol"], r))
    items.sort(key=lambda t: (-t[0], t[1]))
    return {sym: r for _, sym, r in items[:MAX_STORED]}


def ingest(reads, meta=None, now=None):
    """Persist one full-universe pure-tape pass to disk and memory."""
    enriched = {}
    meta = meta or {}
    for sym, r in (reads or {}).items():
        if not r:
            continue
        s = str(sym).strip().upper()
        m = meta.get(s) or {}
        row = dict(r, symbol=s)
        if m.get("sector") and not row.get("sector"):
            row["sector"] = m["sector"]
        row["name"] = listings.company_name(s, row.get("name"), m.get("name"))
        enriched[s] = row
    kept = _trim_feed(enriched)
    if not kept:
        return None
    dates = {}
    for r in kept.values():
        d = r.get("asof")
        if d:
            dates[d] = dates.get(d, 0) + 1
    asof = max(dates, key=lambda d: (dates[d], d)) if dates else _now_ist().date().isoformat()
    feed = {
        "asof": asof,
        "built_at": (now or _now_ist()).isoformat(timespec="minutes"),
        "count": len(kept),
        "stocks": kept,
    }
    with _lock:
        _mem["feed"] = feed
        tmp = FEED_FILE + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(feed, fh)
            os.replace(tmp, FEED_FILE)
        except Exception:
            pass
    return feed


def load_feed():
    """Read the persisted tape feed from memory or disk (never raises)."""
    with _lock:
        if _mem["feed"] is not None:
            return _mem["feed"]
        try:
            with open(FEED_FILE, encoding="utf-8") as fh:
                data = json.load(fh)
            if isinstance(data, dict) and data.get("stocks"):
                _mem["feed"] = data
                return data
        except Exception:
            pass
    return None


def from_price_action_feed(pa_feed):
    """
    Day-1 fallback before the first post-deploy universe scan completes:
    reads the 45-bar daily history already sitting in price_action_feed.json
    and extracts pure-tape setups immediately.
    """
    stocks = (pa_feed or {}).get("stocks") or {}
    if not stocks:
        return {}
    asof = (pa_feed or {}).get("asof")
    out = {}
    for sym, rec in stocks.items():
        bars = rec.get("bars")
        if not bars or len(bars) < MIN_BARS:
            continue
        volumes = rec.get("volumes") or []
        if not asof or len(volumes) != len(bars) or any(len(b) < 4 for b in bars):
            continue
        ohlcv = [[*b[:4], v] for b, v in zip(bars, volumes)]
        snap = read_daily(ohlcv, today=asof, symbol=sym, meta={
            "sector": rec.get("sector"),
            "name": rec.get("name"),
            "truncated_history": True,
        })
        if snap:
            out[str(sym).strip().upper()] = snap
    return out


def available_snaps(payload=None):
    """
    Return the best available pure-tape snapshot dict {SYMBOL: snap}:
      1. payload['tape_ideas'] (from the latest universe scan)
      2. persisted tape_ideas_feed.json on disk
      3. Day-1 fallback derived from price_action_feed.json (if present)
    """
    if isinstance(payload, dict) and isinstance(payload.get("tape_ideas"), dict) and payload["tape_ideas"]:
        return payload["tape_ideas"]
    feed = load_feed()
    if feed and feed.get("stocks"):
        return feed["stocks"]
    try:
        import price_action as _pa
        pa_f = _pa._feed()
        if pa_f and pa_f.get("stocks"):
            return from_price_action_feed(pa_f)
    except Exception:
        pass
    return {}
