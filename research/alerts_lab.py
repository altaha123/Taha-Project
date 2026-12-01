"""
The alerts lab: the live breakout engine, replayed over real intraday bars.

    python research/alerts_lab_fetch.py          # the bars, once
    python research/alerts_lab.py report         # every run -> research/alerts-lab.json
    python research/alerts_lab.py replay NAME '{"SURGE": 3.0}'    # one variant

WHY
---
December 2026. The live record said what the owner said: of 105 Classic calls
71 hit the stop loss, 21 the target. A record that small cannot say which rule
is at fault, and changing a rule and waiting a month for the next 100 calls is
not a way to find out. So this drives backend/breakouts.py itself, the code
that sends the alerts, over every session the intraday history still holds,
and marks each call against the bars after it.

HOW
---
For each session: the levels are built from the daily bars up to the day
before (breakouts.read_daily, ingest), exactly as the nightly scan does; each
stock's volume profile from its five sessions of 5-minute bars before; then
check_live() is called pass after pass on a quote made from the bars so far
(last price, cumulative volume, the day's open, high, low and VWAP). What
check_live() returns is the call, with its own stop and target.

Each call is then walked forward bar by bar to 15:15: the stop is hit when a
bar's low trades it (a resting stop-loss order), the target when a high does,
the stop first when one bar does both.

Two sets of sessions that share no day:

    recent    the 30 days of 1-minute bars: a pass a minute, the nearest
              thing here to the live 20 seconds. Checked against the live
              log of 1 December: 12 of that day's 15 Classic calls came out
              at the same minute, level and price.
    earlier   the two months before, which only 5-minute bars reach: a pass
              every five minutes. Its first pass is 09:20 with no tape
              behind it, so it cannot show the 09:20 rush, and "holding a
              pass" there is holding five minutes.

Rules were chosen on `recent` and then read on `earlier`.

WHAT IT FOUND
-------------
1. The calls as they were are close to a coin flip. Over 10,695 Classic
   calls the average result was within a few hundredths of a risk of zero in
   both periods, before costs. With a target two risks away that alone puts
   about six calls in ten on the stop.
2. Nothing in the call picks the winners. The score, the size of the volume
   burst, the kind of level, the time of day, the index: none separated good
   from bad in both periods. A score fitted on `recent` (steadier stocks,
   further past VWAP) looked real there (rank correlation with the result
   +0.09, t 3.5 across days) and was nothing on `earlier` (+0.01, t 0.6). It
   was not built.
3. The stop was inside the noise. 12-19% of the day's first fifteen calls
   were stopped inside five minutes. A stop no nearer than 0.4 of the stock's
   daily range took 58-60% stopped to 49-50% in both periods, the average
   result no worse. Shipped: BO_STOP_ATR.
4. The 09:20 rush and the first-sight call. On `recent`, starting at 09:30
   and asking the break to hold a minute took the first fifteen from 49%
   stopped to 38% and from +0.09 to +0.22 risks a call (t 3.2 across 17 days,
   the same in each half of them). `earlier` showed no change either way and
   is a poor test of it. Shipped: BO_START_MIN, BO_CONFIRM_PASSES.
5. The nightly record read the candles as one block, the stop first, and so
   counted a target reached before the stop as a stop loss: 65% stopped and
   -0.15 risks where the same candles in order say 59% and +0.05. Fixed in
   intraday.mark_outcomes().

WHAT IT IS NOT
--------------
No order book (Select's book rule is silent) and no money-flow quadrant (its
+/-5 points are missing); the entry is the close of the bar the call fired
in, with no slippage and no costs. Two to three months is one market mood.
It measures one rule against another on the same days. It does not promise
either one's future: fewer stop losses held in both periods, a profit in one.
"""

import datetime as dt
import glob
import gzip
import json
import os
import pickle
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.environ.get("ALERTS_LAB_CACHE", "").strip() or os.path.join(HERE, ".cache", "alerts-lab")
RUNS = os.path.join(CACHE, "runs")
os.makedirs(RUNS, exist_ok=True)
os.environ.setdefault("DATA_DIR", os.path.join(CACHE, "data"))
os.environ["BO_CHECKPOINT_SEC"] = "0"
sys.path.insert(0, os.path.join(HERE, "..", "backend"))
sys.path.insert(0, HERE)

import breakouts as bo                     # noqa: E402
import alerts_lab_fetch as F               # noqa: E402

IST = bo.IST
BARS = 375                                 # 09:15 .. 15:29
LAST = 360                                 # bars 0..359 end by 15:15, the square-off
INDEX = F.INDEX


# ---------------------------------------------------------------------------
# Bars
# ---------------------------------------------------------------------------

def _arr(x):
    return np.array([np.nan if v is None else v for v in x], dtype=float)


def daily(sym):
    d = F.load(F.path("daily", sym))
    if not d or not d.get("t"):
        return None
    idx = pd.to_datetime(np.array(d["t"], dtype="int64") + 19800, unit="s").normalize()
    df = pd.DataFrame({"Open": _arr(d["open"]), "High": _arr(d["high"]), "Low": _arr(d["low"]),
                       "Close": _arr(d["close"]), "Volume": _arr(d["volume"])}, index=idx)
    df = df[~df.index.duplicated(keep="last")].dropna(subset=["Close"])
    return df[df["Close"] > 0]


def intraday(sym, kind="m1", step=1):
    """{date: {o,h,l,c,v: arrays on the session's grid}} from every cached
    chunk. A minute nobody traded is NaN (volume 0)."""
    n = BARS // step
    days = {}
    for file in sorted(glob.glob(os.path.join(CACHE, kind, f"{glob.escape(sym)}_*.json.gz"))):
        d = F.load(file)
        if not d or not d.get("t"):
            continue
        t = np.array(d["t"], dtype="int64") + 19800
        day = t // 86400
        slot = (t % 86400 - (9 * 3600 + 15 * 60))
        ok = (slot >= 0) & (slot < BARS * 60) & (slot % (60 * step) == 0)
        o, h, low, c, v = (_arr(d[k]) for k in ("open", "high", "low", "close", "volume"))
        for dd in np.unique(day[ok]):
            m = ok & (day == dd)
            key = (dt.date(1970, 1, 1) + dt.timedelta(days=int(dd))).isoformat()
            g = days.setdefault(key, {k: np.full(n, np.nan) for k in "ohlc"} | {"v": np.zeros(n)})
            j = (slot[m] // (60 * step)).astype(int)
            good = np.isfinite(c[m])
            j = j[good]
            g["o"][j], g["h"][j], g["l"][j], g["c"][j] = o[m][good], h[m][good], low[m][good], c[m][good]
            g["v"][j] = np.nan_to_num(v[m][good])
    return days


def _pick(name, build):
    file = os.path.join(CACHE, name + ".pkl")
    if os.path.exists(file):
        with open(file, "rb") as fh:
            return pickle.load(fh)
    out = build()
    with open(file + ".tmp", "wb") as fh:
        pickle.dump(out, fh, protocol=4)
    os.replace(file + ".tmp", file)
    return out


def all_daily():
    return _pick("daily", lambda: {s: df for s in F.symbols() + [INDEX]
                                   if (df := daily(s)) is not None and len(df) > 60})


def all_m1():
    return _pick("m1", lambda: {s: g for s in F.liquid() + [INDEX] if (g := intraday(s, "m1", 1))})


def all_m5():
    return _pick("m5i", lambda: {s: g for s in F.liquid() + [INDEX] if (g := intraday(s, "m5", 5))})


def sessions(bars_, step=1):
    """Sessions the history covers whole: the index proxy traded most of
    its bars."""
    need = 300 // step
    return sorted(d for d, g in bars_[INDEX].items() if int(np.isfinite(g["c"]).sum()) >= need)


# ---------------------------------------------------------------------------
# One session
# ---------------------------------------------------------------------------

def build_day(day, D, m1, m5, step=1):
    """Everything one session's replay needs: the feed (levels as the scan
    would have left them the evening before), the volume profiles, and the
    bar matrices for the universe. `step` 5 replays the 5-minute bars (a
    pass every five minutes), which reach back two months further."""
    if step == 5:
        m1 = m5
    nb = BARS // step
    cal = [x.date().isoformat() for x in D[INDEX].index]
    prev = max(x for x in cal if x < day)
    stamp = pd.Timestamp(prev)
    reads = {}
    for sym, df in D.items():
        if sym == INDEX:
            continue
        fr = df.loc[:stamp]
        if len(fr) and fr.index[-1] == stamp:
            r = bo.read_daily(fr, drop_partial=False)
            if r:
                reads[sym] = r
    bo._mem.clear()
    bo._mem.update({"feed": None, "day": None})
    now = dt.datetime.fromisoformat(prev + "T16:00:00").replace(tzinfo=IST)
    feed = bo.ingest(reads, now=now, send=False, force=True)
    syms = [s for s in feed["levels"] if s in m1 and day in m1[s]]

    profiles = {}
    for sym in list(feed["levels"])[:int(bo._cfg("select")["UNIVERSE"])]:
        g = m5.get(sym) or {}
        past = sorted(x for x in g if x < day and int(np.isfinite(g[x]["c"]).sum()) >= 60)[-5:]
        if len(past) >= 2:
            cum = np.array([np.cumsum(g[x]["v"]) for x in past])
            profiles[sym] = [float(v) for v in np.median(cum, axis=0)]

    n = len(syms)
    M = {k: np.full((n, nb), np.nan, dtype=np.float64) for k in ("o", "h", "l", "c")}
    V = np.zeros((n, nb))
    for i, s in enumerate(syms):
        g = m1[s][day]
        for k in "ohlc":
            M[k][i] = g[k]
        V[i] = g["v"]
    pc = np.array([reads[s]["close"] for s in syms])
    # A split or a bad print between the daily and the minute bars: left out.
    first = np.array([row[np.isfinite(row)][0] if np.isfinite(row).any() else np.nan for row in M["c"]])
    bad = ~np.isfinite(first) | (np.abs(first / pc - 1) > 0.21)
    px = pd.DataFrame(M["c"]).ffill(axis=1).values
    tp = np.where(np.isfinite(M["c"]), (M["h"] + M["l"] + M["c"]) / 3.0, 0.0)
    cumv = np.cumsum(V, axis=1)
    with np.errstate(divide="ignore", invalid="ignore"):
        vwap = np.where(cumv > 0, np.cumsum(tp * V, axis=1) / cumv, np.nan)
    hi = np.fmax.accumulate(np.where(np.isfinite(M["h"]), M["h"], -np.inf), axis=1)
    lo = np.fmin.accumulate(np.where(np.isfinite(M["l"]), M["l"], np.inf), axis=1)
    opn = np.array([row[np.isfinite(row)][0] if np.isfinite(row).any() else np.nan for row in M["o"]])
    gi = m1[INDEX][day]
    ipx = pd.Series(gi["c"]).ffill().values
    ipc = float(D[INDEX].loc[:stamp, "Close"].iloc[-1])
    return {"day": day, "prev": prev, "feed": feed, "profiles": profiles, "syms": syms, "step": step,
            "M": M, "V": V, "px": px, "cumv": cumv, "vwap": vwap, "hi": hi, "lo": lo,
            "opn": opn, "pc": pc, "bad": bad, "index_pct": (ipx / ipc - 1) * 100}


def apply(patch):
    """A variant: {"NAME": value} sets breakouts.NAME (the Classic lane and
    the shared rules), {"select": {...}} the Select lane's own."""
    for k, v in (patch or {}).items():
        if k == "select":
            bo.SELECT.update(v)
        elif k == "lanes":
            bo.LANES = tuple(v)
        else:
            if not hasattr(bo, k):
                raise KeyError(k)
            setattr(bo, k, v)


def replay_day(day, B):
    """The engine over one session, a pass a minute. Returns its calls,
    every one the rules made (no daily cap), each with the bar it fired on."""
    bo._mem.clear()
    bo._mem.update({"feed": B["feed"], "day": None})
    bo.save_profiles(B["profiles"], B["prev"])
    syms, px, cumv, vwap, hi, lo = B["syms"], B["px"], B["cumv"], B["vwap"], B["hi"], B["lo"]
    y, mo, dd = (int(x) for x in day.split("-"))
    log, done = [], set()
    row = {s: i for i, s in enumerate(syms)}
    step = B["step"]
    last = LAST // step
    for k in range(BARS // step - 1):
        now = dt.datetime(y, mo, dd, 9, 15, tzinfo=IST) + dt.timedelta(minutes=(k + 1) * step)
        snap = {}
        for i, s in enumerate(syms):
            p = px[i, k]
            if B["bad"][i] or not np.isfinite(p) or cumv[i, k] <= 0:
                continue
            snap[s] = {"ltp": float(p), "volume": float(cumv[i, k]), "prev_close": float(B["pc"][i]),
                       "open": float(B["opn"][i]), "high": float(hi[i, k]), "low": float(lo[i, k]),
                       "vwap": float(vwap[i, k]) if np.isfinite(vwap[i, k]) else 0.0}
        ip = B["index_pct"][k]
        index_pct = round(float(ip), 2) if np.isfinite(ip) else None
        # What the live tracker would have told the engine about earlier calls
        # (a second call on a stock is refused after a stopped one).
        for a in log:
            if a.get("live_outcome") is None and k >= last - 1:
                a["live_outcome"] = "OPEN_AT_CLOSE"
            if a.get("live_outcome") is None:
                p = px[row[a["symbol"]], k]
                sign = 1 if a["direction"] == "UP" else -1
                if sign * (p - a["stop"]) <= 0:
                    a["live_outcome"] = "STOP"
                elif sign * (p - a["target"]) >= 0:
                    a["live_outcome"] = "TARGET"
        for a in bo.check_live(snap, now=now, index_pct=index_pct, fired=done, log=log):
            a["k"], a["step"] = k, step
            lv = B["feed"]["levels"][a["symbol"]]
            a["atr"] = lv.get("atr")
            a["rank"] = row[a["symbol"]]
            log.append(a)
            if a["engine"] == "classic":
                done.add((a["symbol"], a["direction"]))
    for a in log:
        a.pop("live_outcome", None)
    return log


def _one(args):
    patch, day, step = args
    D, m1, m5 = _DATA
    apply(patch)
    return day, replay_day(day, build_day(day, D, m1, m5, step))


_DATA = None


def data():
    global _DATA
    if _DATA is None:
        _DATA = (all_daily(), all_m1(), all_m5())
    return _DATA


def split():
    """The sessions, in two sets that share no day.

    recent   every session the 1-minute bars cover: replayed a pass a minute
    earlier  the sessions before those, which only the 5-minute bars reach:
             replayed a pass every five minutes. Rules are chosen on
             `recent`; `earlier` is looked at once, after, to see whether
             what was chosen holds on days it was not chosen on.
    """
    _D, m1, m5 = data()
    recent = sessions(m1)[1:]
    earlier = [d for d in sessions(m5, 5)[6:] if d < recent[0]]
    return recent, earlier


def replay(name, patch=None, step=1, days=None, workers=4):
    """One run of the engine over a set of sessions. Cached by name."""
    out = os.path.join(RUNS, f"{name}.{step}m.json")
    if os.path.exists(out):
        with open(out) as fh:
            return json.load(fh)
    data()
    recent, earlier = split()
    days = days or (recent if step == 1 else earlier)
    import multiprocessing as mp
    with mp.get_context("fork").Pool(workers) as pool:
        res = dict(pool.map(_one, [(patch, d, step) for d in days], chunksize=1))
    calls = [a for d in days for a in res[d]]
    with open(out, "w") as fh:
        json.dump(calls, fh, default=float)
    return calls


# ---------------------------------------------------------------------------
# What a call did next
# ---------------------------------------------------------------------------

_BARS = {}


def bars(day, sym, step=1):
    """(high, low, close) of one stock's session, from the bar cache."""
    key = (day, sym, step)
    if key not in _BARS:
        g = data()[1 if step == 1 else 2][sym][day]
        c = pd.Series(g["c"]).ffill().values
        _BARS[key] = (np.where(np.isfinite(g["h"]), g["h"], c), np.where(np.isfinite(g["l"]), g["l"], c), c)
    return _BARS[key]


def walk(a, stop=None, target=None, cost_at=None, time_stop=None):
    """
    One call, from the bar after it fired to the square-off.

    stop / target   prices (default: the call's own)
    cost_at         once this many risks in front, the stop moves to the entry
    time_stop       minutes; out at the close of that bar if still open

    Returns r (in risks of THIS stop), pct, how it ended, minutes held, and
    the best and worst point in percent.
    """
    step = int(a.get("step") or 1)
    last = LAST // step
    h, low, c = bars(a["date"], a["symbol"], step)
    sign = 1 if a["direction"] == "UP" else -1
    entry = a["entry"]
    stop = a["stop"] if stop is None else stop
    target = a["target"] if target is None else target
    risk = abs(entry - stop)
    k0 = int(a["k"]) + 1
    if cost_at is None and time_stop is None:
        return _walk_fast(sign, entry, stop, target, risk, h[k0:last], low[k0:last], c, last, step)
    best = worst = 0.0
    live_stop, moved = stop, False
    out, exit_ = "OPEN_AT_CLOSE", None
    j = k0
    for j in range(k0, last):
        hi_, lo_ = (h[j], low[j]) if sign > 0 else (low[j], h[j])     # favourable, adverse
        if sign * (lo_ - live_stop) <= 0:
            out, exit_ = ("COST" if moved else "STOP"), live_stop
            worst = min(worst, sign * (live_stop - entry) / entry * 100)
            break
        worst = min(worst, sign * (lo_ - entry) / entry * 100)
        if sign * (hi_ - target) >= 0:
            out, exit_ = "TARGET", target
            best = max(best, sign * (target - entry) / entry * 100)
            break
        best = max(best, sign * (hi_ - entry) / entry * 100)
        if cost_at is not None and not moved and sign * (hi_ - entry) >= cost_at * risk:
            live_stop, moved = entry, True
        if time_stop is not None and (j - k0 + 1) * step >= time_stop:
            out, exit_ = "TIME", c[j]
            break
    if exit_ is None:
        exit_ = c[min(last, len(c)) - 1]
    pct = sign * (exit_ - entry) / entry * 100
    return {"r": pct / (risk / entry * 100) if risk > 0 else 0.0, "pct": pct, "out": out,
            "mins": (j - k0 + 1) * step, "mfe": best, "mae": worst}


def _walk_fast(sign, entry, stop, target, risk, h, low, c, last, step):
    """walk() with a fixed stop and target, without the loop."""
    fav, adv = (h, low) if sign > 0 else (low, h)
    hit_s = np.flatnonzero(sign * (adv - stop) <= 0)
    hit_t = np.flatnonzero(sign * (fav - target) >= 0)
    i_s = int(hit_s[0]) if hit_s.size else None
    i_t = int(hit_t[0]) if hit_t.size else None
    pnl = lambda x: sign * (x - entry) / entry * 100          # noqa: E731
    if i_s is not None and (i_t is None or i_s <= i_t):
        out, exit_, n = "STOP", stop, i_s + 1
        best = max(0.0, float(pnl(fav[:i_s]).max())) if i_s else 0.0
        worst = min(0.0, float(pnl(adv[:i_s]).min()) if i_s else 0.0, pnl(stop))
    elif i_t is not None:
        out, exit_, n = "TARGET", target, i_t + 1
        best = max(0.0, float(pnl(fav[:i_t]).max()) if i_t else 0.0, pnl(target))
        worst = min(0.0, float(pnl(adv[:i_t + 1]).min()))
    else:
        out, exit_, n = "OPEN_AT_CLOSE", c[min(last, len(c)) - 1], max(len(h), 1)
        best = max(0.0, float(pnl(fav).max())) if len(h) else 0.0
        worst = min(0.0, float(pnl(adv).min())) if len(h) else 0.0
    pct = pnl(exit_)
    return {"r": pct / (risk / entry * 100) if risk > 0 else 0.0, "pct": pct, "out": out,
            "mins": n * step, "mfe": best, "mae": worst}


def summary(rows, cost_pct=0.0):
    """rows: [(call, walk())]. The record of a set of calls."""
    n = len(rows)
    if not n:
        return {"calls": 0}
    r = np.array([w["r"] for _a, w in rows])
    pct = np.array([w["pct"] for _a, w in rows]) - cost_pct
    outs = [w["out"] for _a, w in rows]
    days = len({a["date"] for a, _w in rows})
    by_day = {}
    for (a, _w), x in zip(rows, r):
        by_day.setdefault(a["date"], []).append(x)
    dm = np.array([np.mean(v) for v in by_day.values()])
    # Calls on one day rise and fall together, so the test that counts is
    # across days: the average of each day's average, against its spread.
    t = float(dm.mean() / dm.std(ddof=1) * np.sqrt(len(dm))) if len(dm) > 2 and dm.std(ddof=1) > 0 else None
    return {"calls": n, "days": days, "per_day": round(n / max(days, 1), 1),
            "days_in_profit": int((dm > 0).sum()), "t_across_days": None if t is None else round(t, 1),
            "stopped_pct": round(100 * outs.count("STOP") / n),
            "target_pct": round(100 * outs.count("TARGET") / n),
            "profitable_pct": round(100 * float((pct > 0).mean())),
            "avg_r": round(float(r.mean()), 3), "avg_pct": round(float(pct.mean()), 3),
            "total_pct": round(float(pct.sum()), 1),
            "stopped_in_5min_pct": round(100 * sum(1 for _a, w in rows
                                                   if w["out"] == "STOP" and w["mins"] <= 5) / n)}


def capped(calls, cap=15, engine="classic"):
    """The calls a daily cap would have let through: in the order they
    fired, the best score first within a minute."""
    out, used = [], {}
    for a in sorted((a for a in calls if a["engine"] == engine),
                    key=lambda a: (a["date"], a["k"], -a["score"])):
        if not cap or used.get(a["date"], 0) < cap:
            used[a["date"]] = used.get(a["date"], 0) + 1
            out.append(a)
    return out


# ---------------------------------------------------------------------------
# The report
# ---------------------------------------------------------------------------

OUT = os.environ.get("ALERTS_LAB_OUT", "").strip() or os.path.join(HERE, "alerts-lab.json")
# Classic as it was on 1 December 2026: from 09:20, a call on the first pass
# that showed the break, the stop just back inside the level.
WAS = {"STOP_ATR": 0.0, "START_MIN": 5, "CONFIRM_PASSES": 1}
# What changed, one step at a time; the last step is the rules as shipped.
STEPS = (
    ("as it was", "was", WAS),
    ("+ the stop outside the stock's noise", "step-floor", {"START_MIN": 5, "CONFIRM_PASSES": 1}),
    ("+ no calls before 09:30", "step-0930", {"CONFIRM_PASSES": 1}),
    ("+ the break must hold a minute (as shipped)", "now", {}),
)
FLOORS = (0.0, 0.2, 0.25, 0.3, 0.4, 0.5)
# Rules that sound right, each on top of the rules as shipped.
TRIED = {
    "the break must hold two minutes, not one": {"CONFIRM_PASSES": 3},
    "start at 09:45": {"START_MIN": 30},
    "ask for 3x volume, not 2x": {"SURGE": 3.0},
    "longs only": {"SHORTS": False},
    "no call with the index 0.2% against it": {"REGIME": 0.2},
}
PERIODS = (("recent", 1), ("earlier", 5))


def _rr(a, rr):
    sign = 1 if a["direction"] == "UP" else -1
    return a["entry"] + sign * rr * abs(a["entry"] - a["stop"])


def _rec(rows, rr=None):
    return summary([(a, walk(a, target=None if rr is None else _rr(a, rr))) for a in rows])


def _lanes_of(calls):
    return {"classic_first_15": capped(calls),
            "classic_every_call": [a for a in calls if a["engine"] == "classic"],
            "select": [a for a in calls if a["engine"] == "select"]}


def _split_by(rows, keyfn, order):
    groups = {}
    for a in rows:
        groups.setdefault(keyfn(a), []).append(a)
    return {k: _rec(groups[k]) for k in order if k in groups}


def _band(edges, labels):
    def f(x):
        for e, lab in zip(edges, labels):
            if x < e:
                return lab
        return labels[-1]
    return f


def _old_marking(rows, m5):
    """The nightly record as it read the 5-minute candles until now (the
    session's high and low after the call, the stop first) against the same
    candles read in order."""
    tally = {"as_it_was": {"STOP": 0, "TARGET": 0, "OPEN_AT_CLOSE": 0, "r": []},
             "in_order": {"STOP": 0, "TARGET": 0, "OPEN_AT_CLOSE": 0, "r": []}}
    for a in rows:
        g = m5[a["symbol"]].get(a["date"])
        if g is None:
            continue
        j0 = -(-(int(a["k"]) + 1) // 5)          # the first candle starting at or after the call
        ok = np.isfinite(g["h"][j0:LAST // 5]) & np.isfinite(g["l"][j0:LAST // 5])
        h, low, c = g["h"][j0:LAST // 5][ok], g["l"][j0:LAST // 5][ok], g["c"][j0:LAST // 5][ok]
        if not len(h):
            continue
        up = a["direction"] == "UP"
        sign = 1 if up else -1
        adverse, fav = (low.min(), h.max()) if up else (h.max(), low.min())
        block = ("STOP" if sign * (adverse - a["stop"]) <= 0
                 else "TARGET" if sign * (fav - a["target"]) >= 0 else "OPEN_AT_CLOSE")
        seq = "OPEN_AT_CLOSE"
        for hi_, lo_ in zip(h, low):
            adv, fv = (lo_, hi_) if up else (hi_, lo_)
            if sign * (adv - a["stop"]) <= 0:
                seq = "STOP"
                break
            if sign * (fv - a["target"]) >= 0:
                seq = "TARGET"
                break
        risk = abs(a["entry"] - a["stop"])
        for name, out in (("as_it_was", block), ("in_order", seq)):
            tally[name][out] += 1
            tally[name]["r"].append(2.0 if out == "TARGET" else -1.0 if out == "STOP"
                                    else sign * (c[-1] - a["entry"]) / risk)
    out = {}
    for name, t in tally.items():
        n = len(t["r"])
        out[name] = {"calls": n, "stopped_pct": round(100 * t["STOP"] / n),
                     "target_pct": round(100 * t["TARGET"] / n), "avg_r": round(float(np.mean(t["r"])), 3)}
    return out


def report():
    recent, earlier = split()
    _D, _m1, m5 = data()
    runs = {"was": WAS, "now": {}}
    out = {
        "note_on_the_two_periods": (
            "recent is a pass a minute, close to the live 20 seconds. earlier is a pass every "
            "five minutes: its first pass is 09:20 with five minutes of tape behind it, so it "
            "cannot show the 09:20 rush the live engine had, and 'holding a minute' there is "
            "holding five. Read recent for the size of a change and earlier for whether it "
            "turns out the other way on days it was not chosen on."),
        "what": ("backend/breakouts.py replayed over 1-minute bars (recent) and 5-minute bars "
                 "(earlier). Every figure is before costs; a stop is a resting order hit by a "
                 "bar's low, and one bar that trades both the stop and the target is a stop."),
        "sessions": {"recent": {"from": recent[0], "to": recent[-1], "n": len(recent), "pass_minutes": 1},
                     "earlier": {"from": earlier[0], "to": earlier[-1], "n": len(earlier), "pass_minutes": 5}},
        "how_to_read": {"stopped_pct": "calls that hit the stop loss", "target_pct": "calls that hit the target",
                        "profitable_pct": "calls that made money, however they ended",
                        "avg_r": "average result in risks (one risk = entry to stop)",
                        "avg_pct": "average result as a percent of the entry price",
                        "t_across_days": "the average of each day's average result against its spread; "
                                         "under about 2 it is not told apart from luck"},
    }
    calls = {(name, per): replay(name, patch, step) for name, patch in runs.items() for per, step in PERIODS}

    for name in runs:
        out[name] = {per: {lane: _rec(rows) for lane, rows in _lanes_of(calls[name, per]).items()}
                     for per, _s in PERIODS}

    # Classic's first fifteen calls a day, one change at a time.
    out["steps"] = {label: {per: _rec(capped(replay(name, patch, step))) for per, step in PERIODS}
                    for label, name, patch in STEPS}

    # How far away the stop is, on the rules as they were otherwise.
    out["stop_floor"] = {}
    for k in FLOORS:
        row = {}
        for per, step in PERIODS:
            first = capped(replay(f"floor-{k:g}", dict(WAS, STOP_ATR=k), step))
            row[per] = {f"target_{rr:g}_risks": _rec(first, rr) for rr in (2.0, 1.5, 1.0)}
        out["stop_floor"][f"{k:g}"] = row

    # What does not tell a good call from a bad one. The rules as they were,
    # every Classic call.
    out["what_does_not_separate"] = {}
    cuts = {
        "score": (lambda a: _band((55, 60, 65, 70), ("50-54", "55-59", "60-64", "65-69", "70+"))(a["score"]),
                  ("50-54", "55-59", "60-64", "65-69", "70+")),
        "volume_burst": (lambda a: _band((2.5, 3.5, 5, 8), ("under 2.5x", "2.5-3.5x", "3.5-5x", "5-8x", "8x+"))(a["rvol"]),
                         ("under 2.5x", "2.5-3.5x", "3.5-5x", "5-8x", "8x+")),
        "time": (lambda a: _band((15, 60, 195, 285), ("by 09:30", "09:30-10:15", "10:15-12:30", "12:30-14:00", "after 14:00"))
                 (int(a["k"]) * int(a.get("step") or 1)),
                 ("by 09:30", "09:30-10:15", "10:15-12:30", "12:30-14:00", "after 14:00")),
        "setup": (lambda a: a.get("setup"), sorted(set(bo.SETUP.values()))),
        "direction": (lambda a: a["direction"], ("UP", "DOWN")),
        "index_with_the_call": (lambda a: _band((-0.2, 0.2, 1.0), ("against by 0.2%+", "flat", "with by 0.2-1%", "with by 1%+"))
                                ((1 if a["direction"] == "UP" else -1) * (a.get("regime") or 0.0)),
                                ("against by 0.2%+", "flat", "with by 0.2-1%", "with by 1%+")),
        "stop_in_daily_ranges": (lambda a: _band((0.15, 0.25, 0.35), ("under 0.15", "0.15-0.25", "0.25-0.35", "0.35+"))
                                 (a["risk_pct"] / a["atr"]),
                                 ("under 0.15", "0.15-0.25", "0.25-0.35", "0.35+")),
    }
    for per, _s in PERIODS:
        every = [a for a in calls["was", per] if a["engine"] == "classic"]
        out["what_does_not_separate"][per] = {name: _split_by(every, fn, order)
                                              for name, (fn, order) in cuts.items()}

    out["tried"] = {}
    for label, patch in TRIED.items():
        key = "tried-" + "-".join(f"{k}{v}" for k, v in patch.items())
        out["tried"][label] = {per: {lane: _rec(rows) for lane, rows in _lanes_of(replay(key, patch, step)).items()
                                     if lane != "select"}
                               for per, step in PERIODS}

    out["record_bug"] = _old_marking(capped(calls["was", "recent"]), m5)

    with open(OUT, "w") as fh:
        json.dump(out, fh, indent=1)

    def line(label, s):
        if not s.get("calls"):
            return
        print(f"  {label:42s} n={s['calls']:5d}  stopped {s['stopped_pct']:3d}%  target {s['target_pct']:3d}%  "
              f"made money {s['profitable_pct']:3d}%  avg {s['avg_r']:+.2f}R {s['avg_pct']:+.2f}%  "
              f"within 5 min {s['stopped_in_5min_pct']:2d}%  t {s['t_across_days']}")
    for per, _s in PERIODS:
        print(f"== {per}: {out['sessions'][per]['from']} to {out['sessions'][per]['to']} "
              f"({out['sessions'][per]['n']} sessions)")
        for name in runs:
            for lane, s in out[name][per].items():
                line(f"{name}: {lane}", s)
        for label, row in out["steps"].items():
            line("step: " + label[:36], row[per])
        for k, row in out["stop_floor"].items():
            for tgt, s in row[per].items():
                line(f"floor {k} of daily range, {tgt}", s)
        for label, row in out["tried"].items():
            line("tried: " + label[:34], row[per]["classic_first_15"])
    print("record:", out["record_bug"])
    return out


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "replay"
    if cmd == "report":
        report()
    elif cmd == "replay":
        name = sys.argv[2] if len(sys.argv) > 2 else "base"
        patch = json.loads(sys.argv[3]) if len(sys.argv) > 3 else None
        step = int(sys.argv[4]) if len(sys.argv) > 4 else 1
        calls = replay(name, patch, step)
        for eng in ("classic", "select"):
            rows = [(a, walk(a)) for a in (capped(calls) if eng == "classic"
                                           else [a for a in calls if a["engine"] == eng])]
            print(eng, summary(rows))
