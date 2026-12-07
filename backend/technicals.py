"""
technicals.py — the price side of the screener, for every stock the scan reads

WHAT THIS IS
The query screener (fundamentals_query.py) could ask about a company's
accounts and nothing about its chart. This gives every scanned stock one row
of price figures and a list of what its chart is doing, so one query can mix
the two:

    ROE > 18 AND Price vs DMA 200 > 0 AND RSI < 45
    Chart pattern contains "cup" AND Relative strength rank > 70
    Breakout contains "52-week high"

Three things come out of one stock's daily bars:

  fields     returns over five windows, the 50 and 200 day averages and where
             the price stands against them, the 52-week range, RSI, ADX, ATR,
             relative volume and turnover.

  breakouts  a chart pattern that was still forming on the previous close and
             closed through its trigger on a later bar, and three plain events
             (a fresh 52-week high, a tight range broken upward, the 200-day
             average reclaimed). Each carries the session it happened.

  forming    patterns present on the latest bar that have not broken either
             way, with the distance to the trigger.

Daily bars are read as they are and again resampled to weeks, so both lists
exist on two timeframes.

A BREAKOUT IS AN EVENT, NOT A STATE
patterns.py calls a shape "confirmed" whenever the last close is beyond its
trigger. That is true the day it breaks and still true four months and forty
percent later, which is fine on one stock's page and useless across a market:
a list of "confirmed cup and handle" would be mostly stocks that broke out
long ago. Here a breakout is dated. The detector is run on the bars up to the
session BEFORE, where the shape must still be forming; the breakout is the
bar that then closes through the trigger that was already drawn. Nothing
about the trigger is learned from the bar that breaks it. The same definition
is what research/patterns_lab.py replays over ten years, so the hit rates in
pattern_stats.json describe exactly the rows this module publishes.

SPLITS AND BONUSES
A 1:1 bonus halves the price overnight. Left in, it is a 50% crash to every
detector here: a breakdown, a failed pattern, a new 52-week low. adjust()
removes any overnight gap that sits within 5% of a simple split or bonus
ratio, the rule research/ideas_study.py settled on (NSE's widest price band
is 20%, so an open more than 21% from the previous close is not trading).
A feed that is already adjusted has no such gaps and passes through
untouched. The one thing this gets wrong on purpose: a stock in F&O has no
band, and if one really opens a fifth lower its fall is smoothed away as if
it were a bonus. That is a few sessions a decade against dozens of splits a
year.

WHAT IS PUBLISHED, AND WHY NOT EVERYTHING
QUALITY below is the result of the replay: which events led the average stock
afterwards in BOTH halves of the history, and under what conditions. An event
that did not is still detected and still searchable, and is labelled as
having no measured lead. Nothing here is a recommendation; a row says what
the chart did and how often that was followed by a rise.

NO EXTERNAL DEPENDENCIES beyond numpy and pandas, which the scan already uses.
"""

import datetime as dt
import json
import math
import os
import threading

import numpy as np
import pandas as pd

import patterns as PT
from engine import adx as _adx_series, atr as _atr_series, rsi as _rsi_series

HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get("DATA_DIR", "").strip() or HERE
try:
    os.makedirs(DATA_DIR, exist_ok=True)
except Exception:
    DATA_DIR = HERE
STORE = os.path.join(DATA_DIR, "technicals.json")
STATS_FILE = os.path.join(HERE, "pattern_stats.json")

MIN_BARS = 120            # nothing is said about a stock with less history
DETECT_DAILY = 300        # bars a daily detector looks at
DETECT_WEEKLY = 160       # and a weekly one
MIN_WEEKS = 80            # patterns.py needs 80 bars on any timeframe
FRESH = {"1D": 5, "1W": 2}    # bars a breakout stays on the list
FORMING_MAX_ATR = 3.0     # a shape further than this from its trigger is not "forming"
YEAR = 250                # sessions in the 52-week window

# Overnight gaps that are corporate actions (see the note above).
_GAP_LOW, _GAP_HIGH, _SNAP = 0.79, 1.27, 0.05
_FRACS = np.array(sorted({a / b for b in range(1, 21) for a in range(1, b + 1)}
                         | {1 / 25, 1 / 50, 1 / 100, 1.5, 2.0, 2.5, 3.0, 4.0, 5.0, 10.0, 20.0}))

# The plain breakouts.
HIGH_QUIET = 20           # a 52-week high counts when none was made in this many sessions
BASE_BARS = 40            # the range a "tight range" breakout is measured over
BASE_MAX_PCT = 20.0       # and how tall that range may be, as % of its low
RECLAIM_BELOW = 20        # sessions under the 200-day average before a reclaim counts
VOL_BASE = 50             # sessions in the volume baseline


# ---------------------------------------------------------------------------
# The bars
# ---------------------------------------------------------------------------

def _clean(df):
    """Open/High/Low/Close/Volume, floats, oldest first, no empty closes."""
    if df is None or not len(df):
        return None
    cols = [c for c in ("Open", "High", "Low", "Close", "Volume") if c in df.columns]
    if not {"High", "Low", "Close"} <= set(cols):
        return None
    out = df[cols].astype("float64")
    if "Open" not in out:
        out["Open"] = out["Close"].shift(1).fillna(out["Close"])
    if "Volume" not in out:
        out["Volume"] = 0.0
    out = out.dropna(subset=["Close"])
    out = out[out["Close"] > 0]
    out["Volume"] = out["Volume"].fillna(0.0)
    for c in ("Open", "High", "Low"):
        out[c] = out[c].fillna(out["Close"])
    return out[["Open", "High", "Low", "Close", "Volume"]]


def adjust(df):
    """
    (bars with splits and bonuses removed, [(date, factor), ...]).

    Prices before each event are multiplied by its factor and volumes divided
    by it, so the whole series is in today's shares.
    """
    df = _clean(df)
    if df is None or len(df) < 2:
        return df, []
    o, c = df["Open"].to_numpy(), df["Close"].to_numpy()
    gap = np.ones(len(df))
    ok = (c[:-1] >= 5) & (o[1:] > 0)
    gap[1:][ok] = o[1:][ok] / c[:-1][ok]
    at = np.where((gap < _GAP_LOW) | (gap > _GAP_HIGH))[0]
    events = []
    factor = np.ones(len(df))
    for i in at:
        g = float(gap[i])
        j = int(np.argmin(np.abs(np.log(_FRACS / g))))
        f = float(_FRACS[j])
        if abs(f / g - 1.0) > _SNAP or abs(f - 1.0) < 1e-9:
            continue                    # a real gap, or one no ratio explains
        factor[i] = f
        events.append((_day(df.index[i]), round(f, 4)))
    if not events:
        return df, []
    # Everything before bar i is scaled by factor[i] and by every later one.
    logf = np.log(factor)
    scale = np.exp(np.cumsum(logf[::-1])[::-1] - logf)
    out = df.copy()
    for col in ("Open", "High", "Low", "Close"):
        out[col] = out[col].to_numpy() * scale
    out["Volume"] = out["Volume"].to_numpy() / scale
    return out, events


def weekly(df):
    """
    Completed weeks only. A week still trading is not a weekly candle: its
    "close" is Tuesday's, and a weekly breakout read from it can be gone by
    Friday. The last week is kept when its last session is a Friday, or when
    the bars have already moved on to a later week.
    """
    if df is None or not len(df):
        return None
    idx = pd.DatetimeIndex(df.index)
    if idx.tz is not None:
        idx = idx.tz_localize(None)
    d = df.copy()
    d.index = idx
    w = d.resample("W-FRI").agg({"Open": "first", "High": "max", "Low": "min",
                                 "Close": "last", "Volume": "sum"}).dropna(subset=["Close"])
    if len(w) and idx[-1].weekday() < 4:
        w = w.iloc[:-1]
    return w


def _day(x):
    try:
        return pd.Timestamp(x).date().isoformat()
    except Exception:
        return str(x)[:10]


def _r(v, dp=2):
    try:
        f = float(v)
    except Exception:
        return None
    return round(f, dp) if math.isfinite(f) else None


# ---------------------------------------------------------------------------
# The figures
# ---------------------------------------------------------------------------

def indicators(df):
    """One stock's price figures on its latest bar. Unknowns are None."""
    c = df["Close"].to_numpy()
    h, low, v = df["High"].to_numpy(), df["Low"].to_numpy(), df["Volume"].to_numpy()
    n, last = len(c), float(c[-1])

    def ret(k):
        return _r((last / c[-1 - k] - 1.0) * 100.0) if n > k and c[-1 - k] > 0 else None

    def sma(k):
        return float(c[-k:].mean()) if n >= k else None

    d50, d200 = sma(50), sma(200)
    win = min(n, YEAR)
    hi, lo = float(h[-win:].max()), float(low[-win:].min())
    a = float(_atr_series(df, 14).iloc[-1])
    r = float(_rsi_series(df["Close"], 14).iloc[-1])
    try:
        ax = float(_adx_series(df, 14).iloc[-1])
    except Exception:
        ax = float("nan")
    vb = float(v[-VOL_BASE - 1:-1].mean()) if n > VOL_BASE else float("nan")
    turn = float((c[-20:] * v[-20:]).mean() / 1e7) if n >= 20 else float("nan")
    r20 = (float(h[-20:].max()) - float(low[-20:].min())) / last * 100.0 if n >= 20 else float("nan")
    return {
        "close": _r(last),
        "ret_1w": ret(5), "ret_1m": ret(21), "ret_3m": ret(63), "ret_6m": ret(126),
        "ret_1y": ret(YEAR),
        "dma_50": _r(d50), "dma_200": _r(d200),
        "price_vs_dma_50": _r((last / d50 - 1.0) * 100.0) if d50 else None,
        "price_vs_dma_200": _r((last / d200 - 1.0) * 100.0) if d200 else None,
        # A year of bars, or the figure is "the high since listing" under a
        # 52-week label.
        "high_52w": _r(hi) if n >= YEAR else None,
        "low_52w": _r(lo) if n >= YEAR else None,
        "from_52w_high": _r((1.0 - last / hi) * 100.0) if n >= YEAR and hi > 0 else None,
        "from_52w_low": _r((last / lo - 1.0) * 100.0) if n >= YEAR and lo > 0 else None,
        "rsi": _r(r, 1), "adx": _r(ax, 1),
        "atr_pct": _r(a / last * 100.0) if last > 0 else None,
        "volume_ratio": _r(v[-1] / vb) if vb and vb > 0 else None,
        "avg_turnover": _r(turn),
        "range_20d": _r(r20, 1),
    }


# ---------------------------------------------------------------------------
# Chart patterns, as events
# ---------------------------------------------------------------------------

def _detect(win):
    """Every detector's reading of these bars, whatever its status."""
    c = PT._ctx(win)
    piv = PT._alternating(PT._pivots(win))
    out = []
    for key, fn in PT.DETECTORS:
        try:
            res = fn(win, c, piv)
        except Exception:
            continue
        if res:
            res["key"] = key
            out.append(res)
    return out, c


def _edges(res):
    """
    (upper, lower): the level a close above breaks the shape upward, and the
    level a close below breaks it downward. A one-way shape has one edge; a
    triangle with no lean and a flat range have both.
    """
    t, inv = res.get("trigger"), res.get("invalidation")
    if t is None:
        return None, None
    d = res.get("direction")
    if d == "bullish":
        return t, None
    if d == "bearish":
        return None, t
    if inv is None:
        return None, None
    return max(t, inv), min(t, inv)


def _slug(res):
    """One id per shape a reader would name: the triangle detector returns five."""
    return str(res.get("name") or res.get("key") or "").lower().replace(" ", "_")


def _context(df, b, atr_val):
    """What surrounded bar b: volume, where it closed in its range, the trend."""
    c, h, low, v = (df[k].to_numpy() for k in ("Close", "High", "Low", "Volume"))
    base = float(v[max(0, b - VOL_BASE):b].mean()) if b >= 10 else 0.0
    rng = float(h[b] - low[b])
    d200 = float(c[b - 199:b + 1].mean()) if b >= 199 else None
    d50 = float(c[b - 49:b + 1].mean()) if b >= 49 else None
    hi = float(h[max(0, b - YEAR + 1):b + 1].max())
    return {
        "vol_x": _r(v[b] / base) if base > 0 else None,
        "close_pos": _r((c[b] - low[b]) / rng) if rng > 0 else None,
        "above_200": None if d200 is None else bool(c[b] > d200),
        "above_50": None if d50 is None else bool(c[b] > d50),
        "from_high": _r((1.0 - c[b] / hi) * 100.0, 1) if hi > 0 else None,
        "atr_pct": _r(atr_val / c[b] * 100.0) if c[b] > 0 else None,
    }


def breakout_at(df, b, look):
    """
    Patterns that were forming on bar b-1 and that bar b closed through.

    `df` is the whole series; only bars up to b are read. Returns
    [{key, name, side, trigger, stop, target, confidence, ...}], one per shape.
    """
    if b < PT.PIVOT_K * 2 + 80:
        return []
    start = max(0, b - look)
    win = df.iloc[start:b]
    if len(win) < 80:
        return []
    found, c = _detect(win)
    close_b = float(df["Close"].iloc[b])
    out = []
    for res in found:
        if res["status"] != "forming":
            continue
        up, down = _edges(res)
        side = None
        if up is not None and close_b > up:
            side, level = "up", up
        elif down is not None and close_b < down:
            side, level = "down", down
        if side is None:
            continue
        height = abs((res.get("target") or level) - res["trigger"])
        if res["direction"] == "neutral":
            stop = down if side == "up" else up
        else:
            stop = res.get("invalidation")
        target = level + height if side == "up" else level - height
        ev = {
            "key": _slug(res), "detector": res["key"], "name": res["name"], "side": side,
            "trigger": _r(level), "stop": _r(stop), "target": _r(target),
            "confidence": res.get("confidence"),
            "ext_atr": _r(abs(close_b - level) / c["atr"]) if c["atr"] else None,
            "height_atr": _r(height / c["atr"], 1) if c["atr"] else None,
        }
        ev.update(_context(df, b, c["atr"]))
        out.append(ev)
    return out


def forming_now(df, look):
    """Patterns on the latest bar that have broken neither way."""
    win = df.iloc[-look:]
    if len(win) < 80:
        return []
    found, c = _detect(win)
    last = float(win["Close"].iloc[-1])
    out = []
    for res in found:
        if res["status"] != "forming":
            continue
        up, down = _edges(res)
        d = res["direction"]
        level = up if d != "bearish" else down
        if level is None or last <= 0:
            continue
        # A double top whose trigger is a quarter below the price is a fact
        # about last spring, not about a chart that is setting up.
        if c["atr"] and abs(level - last) > FORMING_MAX_ATR * c["atr"]:
            continue
        out.append({
            "key": _slug(res), "detector": res["key"], "name": res["name"],
            "lean": d, "trigger": _r(level),
            # How far the close is from the trigger, in % of the price: a
            # bullish shape 1.8 under its trigger reads 1.8, and so does a
            # bearish one 1.8 above its own.
            "gap_pct": _r(abs(level - last) / last * 100.0),
            "lower": _r(down) if d == "neutral" else None,
            "confidence": res.get("confidence"),
        })
    return out


def plain_breakouts(df, b):
    """
    The three events that need no shape, on bar b:

      high_52w       the highest close in a year, the first in HIGH_QUIET sessions
      range_breakout a close above everything in a BASE_BARS-session range no
                     taller than BASE_MAX_PCT
      dma200_reclaim a close above the 200-day average after RECLAIM_BELOW
                     sessions under it
    and the mirror of the first, low_52w.
    """
    c, h, low = df["Close"].to_numpy(), df["High"].to_numpy(), df["Low"].to_numpy()
    out = []
    if b < YEAR + HIGH_QUIET:
        return out
    a = float(_true_range(df, b - 14, b).mean())
    cb = float(c[b])

    def ev(key, name, side, level, stop):
        e = {"key": key, "detector": key, "name": name, "side": side,
             "trigger": _r(level), "stop": _r(stop), "target": None, "confidence": None,
             "ext_atr": _r(abs(cb - level) / a) if a > 0 else None, "height_atr": None}
        e.update(_context(df, b, a))
        return e

    prior = c[b - YEAR:b]
    run = np.maximum.accumulate(c[b - YEAR - HIGH_QUIET:b])
    # "First in HIGH_QUIET sessions": none of the previous sessions was itself
    # a yearly closing high.
    was_high = c[b - HIGH_QUIET:b] >= run[-HIGH_QUIET:] - 1e-9
    if cb > prior.max() and not was_high.any():
        out.append(ev("high_52w", "52-week high", "up", float(prior.max()),
                      float(low[b - 10:b + 1].min())))
    run_lo = np.minimum.accumulate(c[b - YEAR - HIGH_QUIET:b])
    was_low = c[b - HIGH_QUIET:b] <= run_lo[-HIGH_QUIET:] + 1e-9
    if cb < prior.min() and not was_low.any():
        out.append(ev("low_52w", "52-week low", "down", float(prior.min()),
                      float(h[b - 10:b + 1].max())))

    top, bot = float(h[b - BASE_BARS:b].max()), float(low[b - BASE_BARS:b].min())
    if bot > 0 and (top / bot - 1.0) * 100.0 <= BASE_MAX_PCT and cb > top and c[b - 1] <= top:
        out.append(ev("range_breakout", "Tight range breakout", "up", top, bot))

    if b >= 200 + RECLAIM_BELOW:
        csum = np.cumsum(np.insert(c[:b + 1], 0, 0.0))
        d200 = (csum[200:] - csum[:-200]) / 200.0          # d200[k] is the average ending bar k+199
        ma_b = float(d200[b - 199])
        below = c[b - RECLAIM_BELOW:b] < d200[b - RECLAIM_BELOW - 199:b - 199]
        if cb > ma_b and below.all():
            out.append(ev("dma200_reclaim", "200-day average reclaimed", "up", ma_b,
                          float(low[b - 10:b + 1].min())))
    return out


def _true_range(df, lo, hi):
    h, low, c = df["High"].to_numpy(), df["Low"].to_numpy(), df["Close"].to_numpy()
    lo = max(1, lo)
    return np.maximum(h[lo:hi + 1] - low[lo:hi + 1],
                      np.maximum(np.abs(h[lo:hi + 1] - c[lo - 1:hi]),
                                 np.abs(low[lo:hi + 1] - c[lo - 1:hi])))


def _holding(df, b, ev):
    """Has every close since bar b stayed on the breakout's side of its level?"""
    after = df["Close"].to_numpy()[b + 1:]
    if not len(after):
        return True
    return bool((after > ev["trigger"]).all() if ev["side"] == "up" else (after < ev["trigger"]).all())


def recent_breakouts(df, tf, look, plain=True):
    """
    Breakouts on the last FRESH[tf] bars that are still holding, newest first,
    one per shape. `age` is bars since: 0 is the latest bar.
    """
    n = len(df)
    seen, out = set(), []
    for age in range(FRESH[tf]):
        b = n - 1 - age
        found = breakout_at(df, b, look)
        if plain:
            found += plain_breakouts(df, b)
        for ev in found:
            if ev["key"] in seen or not _holding(df, b, ev):
                continue
            seen.add(ev["key"])
            ev["age"] = age
            ev["on"] = _day(df.index[b])
            ev["tf"] = tf
            out.append(ev)
    return out


# ---------------------------------------------------------------------------
# Which events are worth a reader's attention
#
# Filled from research/patterns_lab.py. `grade(ev)` returns "strong" for an
# event that meets the conditions under which its kind led the average stock
# in both halves of the replay, "plain" for one whose kind led without them,
# and "unproven" for a kind with no measured lead.
# ---------------------------------------------------------------------------

def stats():
    """The replay's results, as research/patterns_lab.py wrote them."""
    try:
        with open(STATS_FILE, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return {}


_stats_cache = {"at": None, "v": {}}


def _stats():
    try:
        m = os.path.getmtime(STATS_FILE)
    except OSError:
        m = None
    if _stats_cache["at"] != m:
        _stats_cache.update(at=m, v=stats())
    return _stats_cache["v"]


def gate(ev, rules):
    """
    Does this event meet every condition in `rules`? Unknown is a no. For a
    break downward the close, the trend and the relative strength are read
    the other way up (a weak close, under the 200-day, a laggard), exactly as
    the replay that chose the rules read them.
    """
    up = ev.get("side") != "down"
    for k, want in (rules or {}).items():
        if k == "vol_x_min":
            ok = ev.get("vol_x") is not None and ev["vol_x"] >= want
        elif k == "ext_atr_max":
            ok = ev.get("ext_atr") is not None and ev["ext_atr"] <= want
        elif k == "confidence_min":
            ok = ev.get("confidence") is not None and ev["confidence"] >= want
        elif k == "from_high_max":
            ok = ev.get("from_high") is not None and ev["from_high"] <= want
        elif k == "close_pos_min":
            v = ev.get("close_pos")
            ok = v is not None and (v >= want if up else v <= 1 - want)
        elif k == "above_200":
            v = ev.get("above_200")
            ok = v is not None and v is (bool(want) if up else not want)
        elif k == "rs_min":
            v = ev.get("rs")
            ok = v is not None and (v >= want if up else v <= 100 - want)
        else:
            ok = False          # a rule this build does not know is not met
        if not ok:
            return False
    return True


def grade(ev):
    """
    'strong', 'plain' or 'unproven' for a breakout, from the replay.

      strong    this kind, with the conditions the replay kept, led the average
                stock in both halves of ten years, and this event meets them
      plain     this kind led in both halves without any conditions
      unproven  everything else, including a kind that only worked with the
                conditions when this event does not meet them
    """
    s = ((_stats().get("events") or {}).get(ev.get("tf") or "1D") or {}).get(
        "%s:%s" % (ev.get("key"), ev.get("side")))
    if not s:
        return "unproven"
    st = s.get("strong") or {}
    if st.get("holds") and gate(ev, st.get("rules")):
        return "strong"
    return "plain" if s.get("holds") else "unproven"


RULE_WORDS = {
    "vol_x_min": "volume at least %s times its usual",
    "ext_atr_max": "closed no more than %s ATR past the level",
    "close_pos_min": "closed in the top %s of the day's range",
    "above_200": "above its 200-day average",
    "rs_min": "relative strength rank above %s",
    "confidence_min": "pattern score of %s",
    "from_high_max": "within %s%% of its 52-week high",
}


def rules_text(rules, side="up"):
    """The kept conditions, in words, for an upward or a downward break."""
    out = []
    for k, v in (rules or {}).items():
        if k == "above_200":
            out.append("above its 200-day average" if side != "down" else "below its 200-day average")
        elif k == "close_pos_min":
            pct = "%d%%" % round((1 - v) * 100)
            out.append("closed in the %s %s of the day's range" % ("top" if side != "down" else "bottom", pct))
        elif k == "rs_min":
            out.append("relative strength rank %s" % (("above %g" % v) if side != "down"
                                                      else ("below %g" % (100 - v))))
        elif k in RULE_WORDS:
            out.append(RULE_WORDS[k] % ("%g" % v))
    return out


def record():
    """
    What the replay measured for each kind of breakout, small enough to send
    with a page of results: how many times it happened, how the stock did
    over the next weeks against the average stock, and whether that held in
    both halves of the history. Empty when no replay has been committed.
    """
    st = _stats()
    kinds = []
    for tf in ("1D", "1W"):
        for k, s in sorted(((st.get("events") or {}).get(tf) or {}).items(),
                           key=lambda kv: -(kv[1].get("n") or 0)):
            key, side = k.rsplit(":", 1)
            row = {"key": key, "side": side, "tf": tf, "name": s.get("name"),
                   "bars": s.get("horizon_bars"), "n": s.get("n"), "ret": s.get("ret"),
                   "lead": s.get("lead"), "beat_pct": s.get("beat_pct"),
                   "rose_pct": s.get("rose_pct"), "holds": bool(s.get("holds")),
                   "enough": bool(s.get("enough"))}
            st_ = s.get("strong")
            if st_:
                row["strong"] = {"n": st_.get("n"), "ret": st_.get("ret"), "lead": st_.get("lead"),
                                 "beat_pct": st_.get("beat_pct"), "rose_pct": st_.get("rose_pct"),
                                 "holds": bool(st_.get("holds")),
                                 "rules": rules_text(st_.get("rules"), side)}
            kinds.append(row)
    m = st.get("method") or {}
    return {"built": st.get("built"), "from": m.get("from"), "to": m.get("to"),
            "stocks": m.get("stocks"), "split": m.get("split"),
            "cost_pct": m.get("cost_pct_round_trip"), "kinds": kinds}


# ---------------------------------------------------------------------------
# One stock, then the market
# ---------------------------------------------------------------------------

def read(df, drop_partial=False, today=None):
    """
    Everything this module says about one stock's daily bars, or None when
    there is too little history. Small enough to hold for every stock in the
    scan: a row of figures and two short lists.
    """
    df, actions = adjust(df)
    if df is None:
        return None
    today = today or dt.date.today().isoformat()
    if drop_partial and len(df) and _day(df.index[-1]) == today:
        df = df.iloc[:-1]
    if len(df) < MIN_BARS:
        return None
    out = {"asof": _day(df.index[-1]), "f": indicators(df), "adjusted": len(actions)}
    out["breakouts"] = recent_breakouts(df, "1D", DETECT_DAILY)
    out["forming"] = [dict(p, tf="1D") for p in forming_now(df, DETECT_DAILY)]
    w = weekly(df)
    if w is not None and len(w) >= MIN_WEEKS:
        out["breakouts"] += recent_breakouts(w, "1W", DETECT_WEEKLY, plain=False)
        out["forming"] += [dict(p, tf="1W") for p in forming_now(w, DETECT_WEEKLY)]
    return out


def _pct_rank(values):
    """{key: 1..99} by value, ties sharing the lower rank."""
    items = sorted((v, k) for k, v in values.items() if v is not None)
    n = len(items)
    if n < 20:
        return {}
    out = {}
    for i, (_v, k) in enumerate(items):
        out[k] = int(max(1, min(99, round(100.0 * (i + 0.5) / n))))
    return out


def rank(rows):
    """
    Relative strength, across the stocks read: each of the 3, 6 and 12 month
    returns is ranked 1 to 99, the three ranks are averaged and the average
    ranked again. Written into each row's figures as rs_rank, and onto each
    breakout as rs so its grade can use it.
    """
    parts = [_pct_rank({s: (r["f"] or {}).get(k) for s, r in rows.items()})
             for k in ("ret_3m", "ret_6m", "ret_1y")]
    blend = {}
    for s in rows:
        got = [p[s] for p in parts if s in p]
        blend[s] = sum(got) / len(got) if len(got) >= 2 else None
    final = _pct_rank(blend)
    for s, r in rows.items():
        r["f"]["rs_rank"] = final.get(s)
        for ev in r.get("breakouts") or []:
            ev["rs"] = final.get(s)
            ev["grade"] = grade(ev)
    return rows


_lock = threading.Lock()
_mem = {"mtime": None, "data": None}


def bank(rows, now=None, merge=False):
    """
    Rank and store what one scan read. Returns the number of stocks kept.

    `merge` is for a pass that stopped part-way: the stocks it did not reach
    keep the row the last full pass gave them (each row carries its own date),
    where replacing the file would have emptied the screener for them.
    """
    rows = {s: r for s, r in (rows or {}).items() if r}
    if not rows:
        return 0
    if merge:
        rows = dict((load().get("rows") or {}), **rows)
    rank(rows)
    days = sorted(r["asof"] for r in rows.values())
    blob = {"as_of": days[-1], "built_utc": (now or dt.datetime.now(dt.timezone.utc))
            .isoformat(timespec="seconds"), "count": len(rows), "rows": rows}
    tmp = STORE + ".tmp"
    with _lock:
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(blob, fh, separators=(",", ":"))
        os.replace(tmp, STORE)
        _mem.update(mtime=None, data=None)
    return len(rows)


def load():
    """The stored scan: {as_of, built_utc, count, rows}. Empty before the first."""
    try:
        m = os.path.getmtime(STORE)
    except OSError:
        return {"as_of": None, "built_utc": None, "count": 0, "rows": {}}
    with _lock:
        if _mem["mtime"] == m and _mem["data"] is not None:
            return _mem["data"]
        try:
            with open(STORE, encoding="utf-8") as fh:
                data = json.load(fh)
        except Exception:
            data = {"as_of": None, "built_utc": None, "count": 0, "rows": {}}
        _mem.update(mtime=m, data=data)
        return data


def version():
    """Changes when a new scan is stored, so a cache built on it can tell."""
    try:
        return os.path.getmtime(STORE)
    except OSError:
        return None


# ---------------------------------------------------------------------------
# The words a row is shown and searched in
# ---------------------------------------------------------------------------

_TF_WORD = {"1D": "daily", "1W": "weekly"}


def _ago(age, tf):
    unit = "session" if tf == "1D" else "week"
    if age == 0:
        return "today" if tf == "1D" else "this week"
    return "%d %s%s ago" % (age, unit, "" if age == 1 else "s")


def breakout_text(evs, tf=None):
    """'Cup and handle, broke up today · 52-week high, 2 sessions ago'"""
    parts = []
    for e in evs or []:
        if tf and e.get("tf") != tf:
            continue
        if e["detector"] == e["key"] and e["key"] in ("high_52w", "low_52w", "range_breakout",
                                                     "dma200_reclaim"):
            s = "%s, %s" % (e["name"], _ago(e["age"], e["tf"]))
        else:
            s = "%s, broke %s %s" % (e["name"], e["side"], _ago(e["age"], e["tf"]))
        if e.get("grade") == "strong":
            s += " (strong)"
        parts.append(s)
    return " · ".join(parts) or None


def forming_text(ps, tf):
    """'Ascending triangle, 1.8% from trigger · Rectangle range, 3.2% from trigger'"""
    parts = ["%s, %s%% from trigger" % (p["name"], ("%.1f" % p["gap_pct"]))
             for p in sorted((p for p in ps or [] if p.get("tf") == tf),
                             key=lambda p: p.get("gap_pct") if p.get("gap_pct") is not None else 1e9)]
    return " · ".join(parts) or None


def screener_row(r):
    """The flat fields fundamentals_query adds to a company's row."""
    if not r:
        return {}
    f = dict(r.get("f") or {})
    f.pop("close", None)
    bo, fm = r.get("breakouts") or [], r.get("forming") or []
    daily_fm = [p for p in fm if p.get("tf") == "1D"]
    near = [p["gap_pct"] for p in daily_fm if p.get("gap_pct") is not None and p.get("lean") != "bearish"]
    f.update(
        breakout=breakout_text(bo, "1D"),
        breakout_weekly=breakout_text(bo, "1W"),
        pattern=forming_text(fm, "1D"),
        pattern_weekly=forming_text(fm, "1W"),
        pattern_gap=min(near) if near else None,
        breakout_age=min((e["age"] for e in bo if e.get("tf") == "1D"), default=None),
        tech_date=r.get("asof"),
    )
    return f
