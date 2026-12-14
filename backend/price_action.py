"""
Altaha Screener — Price action setups, read from the live bars

WHAT THIS IS FOR
----------------
One page under Ideas that answers: which liquid stocks are showing a
price-action setup right now? The method is the one Rayner Teo teaches
(tradingwithrayner.com) and it is four questions, asked in this order:

    M  Market structure   Is the stock in an uptrend, a downtrend or a range?
    A  Area of value      Is the price at a support or resistance zone?
    E  Entry trigger      Has a candle shown the other side stepping in?
    E  Exit               Where is the stop, where is the target, and is the
                          reward worth the risk?

A setup is listed only when the trend allows it and the price is at a zone.
Each of the four is then shown as a tick, and a setup needs three of them to
be listed, so a reader can see what it has and what it is still waiting for: a zone that is weak or was approached
badly loses the A, no trigger candle yet loses the first E, a far stop or a
near target loses the last.

THE SETUPS
----------
    Pullback to support     uptrend, price back at a tested support zone
    Break and retest        a ceiling broke, and price is back on it from above
    At the bottom of range  sideways market, price at the floor of the range
    Breakout with strength  through resistance after higher lows or a tight
                            buildup under it (never a breakout out of nowhere)
    Coiling under resistance  the same build-up, not yet through
    False break             price pushed through a level and closed back
                            inside: the traders who chased it are trapped

Each has a mirror for falling prices (rally into resistance, breakdown,
support under pressure, false break above resistance). In the cash market
those are mostly a warning to somebody who holds the stock.

HOW IT READS THE BARS
---------------------
1. After the close the universe scan hands every liquid stock's daily bars to
   read_daily(), which keeps what the next session needs: the support and
   resistance zones (levels.py), the trend, the ATR and the last 45 bars.
   ingest() keeps that for the PA_UNIVERSE most-traded stocks. No data call
   of its own.

2. During the session intraday.py takes one bulk quote every 20 seconds for
   its alerts. It hands the same quote to note_quotes(), which keeps a
   reference and nothing else. Today's candle so far is the quote's open,
   high, low and last price.

3. board() reads every stock's stored bars with today's candle on the end
   and names the setup, if there is one. It runs when the page asks, at most
   once every PA_CACHE_SEC, never inside the alert pass.

A SETUP ON AN UNFINISHED CANDLE IS NOT A SETUP YET
--------------------------------------------------
A hammer at 11:00 can be a plain red candle by 15:30. So every row carries
a status:

    watching    at the level, everything else in place, no trigger candle yet
    forming     the trigger is there on today's unfinished candle
    confirmed   the trigger is there on a candle that has closed

The method enters on the open after the trigger candle closes. "Forming" is
a heads-up, and the page says so.

STOPS AND TARGETS
-----------------
The stop goes where the idea is proven wrong, one ATR beyond the level or
the candle's extreme, never just under support where everybody's stop sits.
The target is just before the next tested zone in the way. Reward smaller
than the risk loses the Exit tick. A stop more than 8% away is not listed at
all: the price is too far from the level for the level to be the reason.

The mirror: every rule is written once, for rising prices. A falling-price
setup is found by turning the chart upside down (negating the prices),
running the same rules, and turning the answer back.
"""

import datetime as dt
import json
import os
import threading
import time

import numpy as np

from levels import compute_levels


def _f(name, default):
    try:
        return float(os.environ.get(name, "").strip() or default)
    except ValueError:
        return default


def _i(name, default):
    try:
        return int(float(os.environ.get(name, "").strip() or default))
    except ValueError:
        return default


UNIVERSE = _i("PA_UNIVERSE", 400)                 # most-traded stocks read live
MIN_TURNOVER_CR = _f("PA_MIN_TURNOVER_CR", 15.0)  # 60-day average, rupees crore a day
MIN_PRICE = _f("PA_MIN_PRICE", 50.0)
MIN_BARS = 120                                    # sessions of history a stock needs
TAIL = 45                                         # daily bars kept per stock
MIN_SCAN = _i("PA_MIN_SCAN", 150)                 # a smaller scan does not replace the feed
CACHE_SEC = _i("PA_CACHE_SEC", 15)
QUOTE_GAP_DAYS = 5                                # a quote this far past the bars is not "the next bar"

ATR_STOP = _f("PA_ATR_STOP", 1.0)                 # stop buffer, in ATRs
MIN_RR = _f("PA_MIN_RR", 1.0)                      # Rayner's floor: make at least what you risk
MAX_RISK_PCT = _f("PA_MAX_RISK_PCT", 8.0)
MIN_STRENGTH = 40                                 # zones weaker than this are not kept at all
KEY_ZONES = _i("PA_KEY_ZONES", 2)                 # zones a side a setup may be built on
MIN_TICKS = _i("PA_MIN_TICKS", 3)                 # of the four, to be listed

HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get("DATA_DIR", "").strip() or HERE
FEED_FILE = os.path.join(DATA_DIR, "price_action_feed.json")
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))

DISCLAIMER = ("These are chart readings by fixed rules, not advice. A setup is a reason to "
              "look at a chart, never a reason on its own to trade. Altaha is not registered "
              "with SEBI as an investment adviser or a research analyst.")

_lock = threading.Lock()
_mem = {"feed": None}
_live = {"snap": None, "at": 0.0, "day": None}
_cache = {"at": 0.0, "key": None, "board": None}


def now_ist():
    return dt.datetime.now(IST)


def session_live(t=None):
    """09:15 to 15:30 IST on an NSE trading day: today's daily bar is still forming."""
    t = t or now_ist()
    try:
        import market_calendar as mc
        is_td = mc.trading_day(t.date())
    except Exception:
        is_td = t.weekday() < 5
    mso = (t.hour * 60 + t.minute) - 555
    return is_td and 0 <= mso < 375


def _date(idx):
    try:
        return idx.date().isoformat()
    except Exception:
        return str(idx)[:10]


# ---------------------------------------------------------------------------
# After the close: what one stock carries into its next session
# ---------------------------------------------------------------------------

def _trend(c):
    """('up' | 'down' | 'side', one line saying why)."""
    n = len(c)
    px = float(c[-1])
    sma50 = float(c[-50:].mean())
    if n >= 220:
        long_now, long_then = float(c[-200:].mean()), float(c[-220:-20].mean())
        name = "200-day average"
    else:
        long_now, long_then = sma50, float(c[-70:-20].mean())
        name = "50-day average"
    if px > long_now and long_now > long_then and px > sma50:
        return "up", "Uptrend: the price is above its rising " + name + "."
    if px < long_now and long_now < long_then and px < sma50:
        return "down", "Downtrend: the price is below its falling " + name + "."
    return "side", "Sideways: the price is not clearly above or below a moving " + name + "."


def read_daily(df, drop_partial=None, today=None, min_turnover_cr=None):
    """
    What price action needs from one stock's daily bars, or None.

    `drop_partial` drops a last bar dated today while the session is open, so
    a mid-day read never files a half-formed candle as a closed one.
    `min_turnover_cr=0` lets portfolio/client holdings (including small-caps)
    use the exact same support/resistance & candle engine.
    """
    try:
        frame = df.dropna(subset=["Close"])
    except Exception:
        return None
    if frame is None or len(frame) < MIN_BARS:
        return None
    if drop_partial is None:
        drop_partial = session_live()
    today = today or now_ist().date().isoformat()
    if drop_partial and _date(frame.index[-1]) == today:
        frame = frame.iloc[:-1]
    frame = frame.iloc[-260:]
    n = len(frame)
    if n < MIN_BARS:
        return None

    c = np.asarray(frame["Close"], dtype=float)
    px = float(c[-1])
    if not (np.isfinite(px) and px >= (1.0 if min_turnover_cr == 0 else MIN_PRICE)):
        return None

    def col(name):
        if name not in frame.columns:
            return c.copy()
        a = np.asarray(frame[name], dtype=float)
        return np.where(np.isfinite(a), a, c)

    o, h, low = col("Open"), col("High"), col("Low")
    v = (np.nan_to_num(np.asarray(frame["Volume"], dtype=float))
         if "Volume" in frame.columns else np.zeros(n))
    turnover_cr = float((c[-60:] * v[-60:]).mean() / 1e7)
    floor_cr = MIN_TURNOVER_CR if min_turnover_cr is None else float(min_turnover_cr)
    # The floor is applied here, not only in ingest(): the scan holds one of
    # these per candidate until it finishes, and two thousand of them is
    # memory the instance does not have.
    if turnover_cr < floor_cr:
        return None

    avg_vol20 = float(v[-21:-1].mean()) if len(v) >= 21 else float(v[-20:].mean())
    last_vol = float(v[-1]) if len(v) else 0.0
    if not np.isfinite(avg_vol20) or avg_vol20 <= 0:
        avg_vol20 = 0.0
    if not np.isfinite(last_vol) or last_vol < 0:
        last_vol = 0.0

    tr = np.maximum(h[1:] - low[1:], np.maximum(np.abs(h[1:] - c[:-1]), np.abs(low[1:] - c[:-1])))
    atr = float(tr[-14:].mean())
    if not (np.isfinite(atr) and atr > 0):
        return None

    try:
        lv = compute_levels(frame, max_each=4, min_dist=0.0)
    except Exception:
        lv = None
    # Every zone is kept as something a target can run into. Only the two
    # strongest on each side are "key": the obvious levels, the ones a setup
    # may be built on. A chart with eight lines on it has a line everywhere.
    zones = []
    for side in ("supports", "resistances"):
        found = [z for z in ((lv or {}).get(side) or []) if (z.get("strength") or 0) >= MIN_STRENGTH]
        best = sorted(found, key=lambda z: -z["strength"])[:KEY_ZONES]
        for z in found:
            lo, hi = z["zone"]
            zones.append({"lo": round(float(lo), 2), "hi": round(float(hi), 2),
                          "strength": int(z["strength"]), "touches": int(z.get("touches") or 1),
                          "key": any(z is b for b in best)})
    if not any(z["key"] for z in zones):
        if min_turnover_cr == 0:
            # Portfolio holding fallback: anchor support/resistance to 20-day swing floor/ceiling
            lo20, hi20 = float(low[-20:].min()), float(h[-20:].max())
            zones = [
                {"lo": round(max(0.01, lo20 - 0.25 * atr), 2), "hi": round(lo20 + 0.25 * atr, 2),
                 "strength": 1, "touches": 1, "key": True},
                {"lo": round(max(0.01, hi20 - 0.25 * atr), 2), "hi": round(hi20 + 0.25 * atr, 2),
                 "strength": 1, "touches": 1, "key": True},
            ]
        else:
            return None

    trend, trend_note = _trend(c)
    bars = np.round(np.column_stack([o, h, low, c])[-TAIL:], 2).astype(np.float32)
    return {"asof": _date(frame.index[-1]), "close": round(px, 2), "atr": round(atr, 2),
            "sma50": round(float(c[-50:].mean()), 2), "trend": trend, "trend_note": trend_note,
            "zones": zones, "bars": bars, "volumes": v[-TAIL:].tolist(), "turnover_cr": round(turnover_cr, 1),
            "avg_vol": round(avg_vol20, 0), "last_vol": round(last_vol, 0)}


def _read_json(path, default):
    try:
        with open(path) as fh:
            return json.load(fh)
    except Exception:
        return default


def _write_json(path, blob):
    tmp = path + ".tmp"
    try:
        with open(tmp, "w") as fh:
            json.dump(blob, fh)
        os.replace(tmp, path)
    except Exception:
        pass


def _feed():
    if _mem["feed"] is None:
        _mem["feed"] = _read_json(FEED_FILE, {}) or {}
    return _mem["feed"]


def universe():
    """Symbols in the stored feed, most traded first."""
    return list((_feed().get("stocks") or {}).keys())


def ingest(reads, meta=None, now=None, force=False):
    """
    Keep one pass over the market's daily bars. `reads` is {SYMBOL:
    read_daily()}. Returns the feed, or None when the pass is too small to
    stand for the market (unless `force`).
    """
    reads = {s: r for s, r in (reads or {}).items() if r}
    if not reads or (len(reads) < MIN_SCAN and not force):
        return None
    meta = meta or {}
    now = now or now_ist()
    dates = {}
    for r in reads.values():
        dates[r["asof"]] = dates.get(r["asof"], 0) + 1
    asof = max(dates, key=lambda d: (dates[d], d))
    pool = [(s, r) for s, r in reads.items() if r["asof"] == asof]
    pool.sort(key=lambda x: -x[1]["turnover_cr"])

    stocks = {}
    for sym, r in pool[:UNIVERSE]:
        row = {k: r[k] for k in ("close", "atr", "sma50", "trend", "trend_note", "zones", "turnover_cr")}
        if r.get("avg_vol"):
            row["avg_vol"] = round(float(r["avg_vol"]), 0)
        if r.get("last_vol"):
            row["last_vol"] = round(float(r["last_vol"]), 0)
        row["bars"] = [[round(float(x), 2) for x in b] for b in np.asarray(r["bars"]).tolist()]
        if r.get("volumes"):
            row["volumes"] = r["volumes"]
        m = meta.get(sym) or {}
        if m.get("sector"):
            row["sector"] = m["sector"]
        if m.get("name"):
            row["name"] = m["name"]
        stocks[sym] = row
    feed = {"asof": asof, "built_at": now.isoformat(timespec="minutes"),
            "scanned": len(reads), "stocks": stocks}
    with _lock:
        _mem["feed"] = feed
        _cache["board"] = None
        _write_json(FEED_FILE, feed)
    return feed


def rebuild(symbols, fetch, now=None):
    """Build the feed straight from daily bars, without waiting for the scan.
    `fetch(symbol)` returns a daily frame or None."""
    reads = {}
    for s in symbols or []:
        try:
            reads[str(s).upper()] = read_daily(fetch(s))
        except Exception:
            continue
    return ingest(reads, now=now, force=True)


def behind(now=None):
    """True when the stored bars end before the last session that closed."""
    asof = _feed().get("asof")
    if not asof:
        return True
    now = now or now_ist()
    last = now.date()
    if not (now.weekday() < 5 and (now.hour * 60 + now.minute) >= 930):
        last -= dt.timedelta(days=1)
    while last.weekday() >= 5:
        last -= dt.timedelta(days=1)
    try:
        return dt.date.fromisoformat(asof) < last
    except ValueError:
        return True


# ---------------------------------------------------------------------------
# During the session
# ---------------------------------------------------------------------------

def note_quotes(snap, now=None):
    """Called by the live loop with the bulk quote it just took. Keeps the
    reference; nothing is computed here, so the alert pass is not slowed."""
    if not snap:
        return
    now = now or now_ist()
    _live["snap"], _live["at"], _live["day"] = snap, time.time(), now.date().isoformat()


def _num(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return v if np.isfinite(v) and v > 0 else None


def live_bar(q):
    """Today's candle so far from one quote row: [open, high, low, last]."""
    if not isinstance(q, dict):
        return None
    o, h, low, c = _num(q.get("open")), _num(q.get("high")), _num(q.get("low")), _num(q.get("ltp"))
    if c is None or o is None:
        return None
    h = max(x for x in (h, o, c) if x is not None)
    low = min(x for x in (low, o, c) if x is not None)
    return [o, h, low, c]


# ---------------------------------------------------------------------------
# The rules, written once, for rising prices
# ---------------------------------------------------------------------------

def _mirror(P):
    """The same bars upside down: [o, h, l, c] -> [-o, -l, -h, -c]."""
    P = np.asarray(P, dtype=float)
    return np.column_stack([-P[:, 0], -P[:, 2], -P[:, 1], -P[:, 3]])


def _swing_lows(P, k=2, look=30):
    """(index, price) of each swing low in the last `look` bars."""
    low = P[:, 2]
    n = len(low)
    out = []
    for i in range(max(k, n - look), n - k):
        if low[i] <= low[i - k:i + k + 1].min():
            if out and i - out[-1][0] <= k:
                if low[i] < out[-1][1]:
                    out[-1] = (i, float(low[i]))
                continue
            out.append((i, float(low[i])))
    return out


def _higher_lows(P, lo, hi, atr):
    """
    A staircase of higher lows into a ceiling: the last three swing lows or
    more, each higher than the one before, with the highs still capped by the
    zone. Returns {'n': lows in the run, 'low': the last one} or None.
    Buyers paying more each time, right under resistance, is strength.
    """
    lows = _swing_lows(P)
    if len(lows) < 3:
        return None
    run = [lows[-1]]
    for i in range(len(lows) - 2, -1, -1):
        if lows[i][1] < run[0][1] - 0.1 * atr:
            run.insert(0, lows[i])
        else:
            break
    if len(run) < 3:
        return None
    first = run[0][0]
    if P[first:, 1].max() > hi + 0.5 * atr:          # already been through it
        return None
    if run[-1][1] < lo - 4 * atr:                    # not climbing INTO this zone
        return None
    return {"n": len(run), "low": run[-1][1]}


def _buildup(P, lo, hi, atr):
    """
    A tight consolidation pressed against a ceiling: 8 to 15 bars whose whole
    range fits in about 2.5 ATRs, with the top of the range at the zone and
    not through it. Returns {'n': bars, 'low': its low} or None.
    """
    for n in (15, 12, 10, 8):
        if len(P) < n:
            continue
        w = P[-n:]
        top, low = float(w[:, 1].max()), float(w[:, 2].min())
        if top - low > (3.0 if n > 10 else 2.5) * atr:
            continue
        if top < lo - 0.75 * atr or top > hi + 0.25 * atr:
            continue
        return {"n": n, "low": low}
    return None


def _broke_recently(P, hi, look=20):
    """Bars since the close first went above `hi` after 15 closes at or under
    it, if that happened in the last `look` bars. Else None."""
    c = P[:, 3]
    n = len(c)
    for i in range(n - 2, max(15, n - look) - 1, -1):
        if c[i] > hi and c[i - 1] <= hi and c[i - 15:i].max() <= hi:
            return n - i
    return None


def _trigger(b, prev, atr):
    """'hammer' | 'engulfing' | None for the bar `b`. The rules are Rayner's:
    a hammer closes in the top quarter of its range with a lower wick at
    least twice its body; an engulfing bar is green and its body covers the
    red body before it. A bar under half an ATR tall says nothing."""
    o, h, low, c = b
    r = h - low
    if r < 0.5 * atr:
        return None
    body = abs(c - o)
    wick = min(o, c) - low
    if (c - low) / r >= 0.75 and wick >= 2 * body and wick >= 0.5 * r:
        return "hammer"
    po, pc = float(prev[0]), float(prev[3])
    if pc < po and c > o and o <= pc + 0.05 * atr and c >= po and body >= 0.4 * atr:
        return "engulfing"
    return None


def _target(zones, zone, entry, atr, fallback=None):
    """Just before the next zone in the way, or the fallback, or None."""
    above = [z["lo"] for z in zones
             if z is not zone and z["touches"] >= 2 and z["lo"] > entry + 0.5 * atr]
    if above:
        return min(above)
    if fallback is not None and fallback > entry + 0.5 * atr:
        return fallback
    return None


def _rising(P, b, zones, atr, trend):
    """
    Every rising-price setup on bar `b`, given the bars before it. Prices and
    zones are as given; the caller passes them upside down for the mirror.
    """
    o, h, low, c = b
    pc = float(P[-1, 3])
    r = h - low
    cp = (c - low) / r if r > 0 else 0.5
    out = []
    for z in zones:
        if not z.get("key", True):
            continue
        lo, hi = z["lo"], z["hi"]
        proven = z["strength"] >= 50 and z["touches"] >= 2
        s = None

        # False break: through the floor and back above it in one bar, off a
        # floor the closes had been holding (a level lost last week and poked
        # at today is not a floor any more).
        if (float(P[-5:, 3].min()) >= lo and low < lo - 0.1 * atr and c > lo
                and cp >= 0.6 and r >= 0.5 * atr):
            if trend != "down":
                s = {"kind": "false_break", "entry": c, "stop": low - ATR_STOP * atr,
                     "trigger": "false_break", "e": True, "a": proven,
                     "m": True}
                s["target"] = _target(zones, z, c, atr)

        # Pullback, retest or range low: came down to the zone and is holding it.
        elif (low <= hi + 0.25 * atr and c >= lo and pc >= lo and c <= hi + 1.0 * atr
              and max(pc, float(P[-5:, 3].max())) > hi and trend != "down"):
            trig = _trigger(b, P[-1], atr)
            since = _broke_recently(P, hi)
            crawl = _higher_lows(_mirror(P), -hi, -lo, atr)     # lower highs into this floor
            kind = "retest" if since else ("pullback" if trend == "up" else "range_low")
            s = {"kind": kind, "entry": c, "stop": min(low, lo) - ATR_STOP * atr,
                 "trigger": trig, "e": trig is not None, "a": proven and not crawl,
                 "m": True, "crawl": bool(crawl), "since": since}
            swing = float(P[-20:, 1].max()) - 0.1 * atr
            s["target"] = _target(zones, z, c, atr, fallback=swing)

        # Breakout, or coiling for one: only with strength shown beforehand.
        elif pc <= hi and c >= lo - 0.5 * atr and trend != "down":
            ev_hl, ev_bu = _higher_lows(P, lo, hi, atr), _buildup(P, lo, hi, atr)
            ev = ev_bu or ev_hl
            if ev:
                base = {"hl": ev_hl["n"] if ev_hl else 0, "bu": ev_bu["n"] if ev_bu else 0,
                        "stop": ev["low"] - ATR_STOP * atr, "m": True}
                if c > hi:
                    late = c > hi + atr
                    s = dict(base, kind="breakout", entry=c, trigger="breakout",
                             e=not late, a=proven and not late, late=late)
                    s["target"] = _target(zones, z, c, atr)
                elif h <= hi + 0.1 * atr:
                    s = dict(base, kind="coiled", entry=hi, trigger=None, e=False, a=proven)
                    s["target"] = _target(zones, z, hi, atr)

        if not s:
            continue
        risk = s["entry"] - s["stop"]
        if risk <= 0:
            continue
        s["risk_pct"] = risk / abs(s["entry"]) * 100
        # Not listed at all: a stop this far away means the price is not at
        # the level, and a breakout that has already run is one the method
        # does not chase.
        if s["risk_pct"] > MAX_RISK_PCT or s.get("late"):
            continue
        s["rr"] = (s["target"] - s["entry"]) / risk if s.get("target") is not None else None
        open_road = s["kind"] in ("breakout", "coiled") and s["rr"] is None
        s["x"] = s["risk_pct"] <= MAX_RISK_PCT and (open_road or (s["rr"] or 0) >= MIN_RR)
        s["zone"] = z
        # Three of the four, or it is not a setup yet: a price near a line.
        if s["m"] + s["a"] + s["e"] + s["x"] < MIN_TICKS:
            continue
        out.append(s)
    return out


# ---------------------------------------------------------------------------
# Turning a finding into a row a person can read
# ---------------------------------------------------------------------------

TITLES = {
    ("bullish", "pullback"): "Pullback to support",
    ("bullish", "retest"): "Break and retest",
    ("bullish", "range_low"): "At the bottom of its range",
    ("bullish", "breakout"): "Breakout with strength",
    ("bullish", "coiled"): "Coiling under resistance",
    ("bullish", "false_break"): "False break below support",
    ("bearish", "pullback"): "Rally into resistance",
    ("bearish", "retest"): "Retest of a broken floor",
    ("bearish", "range_low"): "At the top of its range",
    ("bearish", "breakout"): "Breakdown through support",
    ("bearish", "coiled"): "Support under pressure",
    ("bearish", "false_break"): "False break above resistance",
}
TRIGGERS = {
    ("bullish", "hammer"): "hammer", ("bullish", "engulfing"): "bullish engulfing",
    ("bearish", "hammer"): "shooting star", ("bearish", "engulfing"): "bearish engulfing",
}
STATUS_ORDER = {"forming": 0, "confirmed": 0, "watching": 1, "late": 2}


def _px(v):
    if v is None:
        return None
    v = abs(float(v))
    return f"{v:,.0f}" if v >= 1000 else f"{v:,.1f}"


def _row(sym, ctx, s, side, b, forming, prev_close):
    """One finding as the page prints it. `s` is in the frame it was found in:
    upside down for a bearish one, so every price is turned back here."""
    sign = 1.0 if side == "bullish" else -1.0
    z = s["zone"]
    lo, hi = (z["lo"], z["hi"]) if sign > 0 else (-z["hi"], -z["lo"])
    entry, stop = sign * s["entry"], sign * s["stop"]
    target = sign * s["target"] if s.get("target") is not None else None
    kind = s["kind"]
    bull = sign > 0
    floor, ceiling = ("support", "resistance") if bull else ("resistance", "support")
    zone_txt = _px(lo) if _px(lo) == _px(hi) else f"{_px(lo)} to {_px(hi)}"
    tested = f"tested {z['touches']} times" if z["touches"] > 1 else "tested once"

    if s.get("late"):
        status = "late"
    elif not s["e"]:
        status = "watching"
    else:
        status = "forming" if forming else "confirmed"

    trig = TRIGGERS.get((side, s.get("trigger")))
    candle = "Today's candle so far" if forming else "The last candle"
    why = [ctx.get("trend_note") or ""]
    warn = []

    if kind in ("pullback", "retest", "range_low"):
        where = {"pullback": f"The price has come back to {floor} at {zone_txt}, a zone {tested}.",
                 "retest": (f"The price closed through {zone_txt} about {s.get('since')} sessions ago "
                            f"and is back on it from the other side. A broken {ceiling} often turns into {floor}."),
                 "range_low": f"The price is at the {'bottom' if bull else 'top'} of its range, {zone_txt}, a zone {tested}."}[kind]
        why.append(where)
        if trig:
            why.append(f"{candle} is a {trig}: {'sellers pushed it down and buyers pushed it back' if bull else 'buyers pushed it up and sellers pushed it back'}.")
        else:
            why.append(f"No trigger candle yet. The method waits for a {'hammer or a bullish engulfing' if bull else 'shooting star or a bearish engulfing'} candle here.")
        if s.get("crawl"):
            warn.append(f"The price came into this zone in a series of {'lower highs' if bull else 'higher lows'}. "
                        f"A level approached that way breaks more often than it holds.")
    elif kind in ("breakout", "coiled"):
        ev = []
        if s.get("bu"):
            ev.append(f"a tight {s['bu']}-session buildup")
        if s.get("hl"):
            ev.append(f"{s['hl']} {'higher lows' if bull else 'lower highs'} in a row")
        ev = " and ".join(ev)
        if kind == "coiled":
            why.append(f"The price is pressed against {ceiling} at {zone_txt} after {ev}. "
                       f"{'Buyers are paying more each time right under the ceiling' if bull else 'Sellers are accepting less each time right above the floor'}.")
            why.append(f"Not through yet. The setup starts on a close {'above' if bull else 'below'} {_px(hi if bull else lo)}.")
        else:
            why.append(f"The price is {'above' if bull else 'below'} {ceiling} at {zone_txt}, and it got there after {ev}, not out of nowhere.")
            if s.get("late"):
                warn.append(f"It is already more than one day's normal range past the level. "
                            f"The method does not chase: it waits for a pullback or a retest of {_px(hi if bull else lo)}.")
    else:
        why.append(f"The price went {'below' if bull else 'above'} {floor} at {zone_txt} and came back "
                   f"{'above' if bull else 'below'} it. Traders who {'sold the break' if bull else 'bought the break'} are now on the wrong side.")
        if forming:
            why.append("This only counts if the candle still closes back inside the level at the 3:30 pm close.")

    risk_pct = s["risk_pct"]
    rr = s.get("rr")
    exit_txt = f"Stop at {_px(stop)}, one ATR beyond the {'low' if bull else 'high'}: {risk_pct:.1f}% from the entry."
    if target is not None:
        exit_txt += f" Target just before the next {ceiling}, {_px(target)}. Reward is {rr:.1f} times the risk."
    else:
        exit_txt += f" No {ceiling} in the way, so there is no fixed target: the method trails the stop under the 20-day average."
    why.append(exit_txt)
    if risk_pct > MAX_RISK_PCT:
        warn.append(f"The stop is {risk_pct:.1f}% away. That is too far for a clean entry.")
    elif rr is not None and rr < MIN_RR:
        warn.append(f"The next {ceiling} is close: the reward is only {rr:.1f} times the risk.")

    ticks = {"m": bool(s["m"]), "a": bool(s["a"]), "e": bool(s["e"]), "x": bool(s["x"])}
    pc = float(prev_close)
    last = float(b[3])
    rel_vol = ctx.get("_rel_vol")
    return {
        "symbol": sym, "name": ctx.get("name"), "sector": ctx.get("sector"),
        "side": side, "setup": kind, "title": TITLES[(side, kind)], "status": status,
        "trigger": trig, "price": round(last, 2),
        "change_pct": round((last - pc) / pc * 100, 2) if pc else None,
        "zone": [round(lo, 2), round(hi, 2)], "zone_strength": z["strength"], "zone_touches": z["touches"],
        "entry": round(entry, 2), "stop": round(stop, 2),
        "target": round(target, 2) if target is not None else None,
        "risk_pct": round(risk_pct, 1), "rr": round(rr, 1) if rr is not None else None,
        "rel_vol": round(float(rel_vol), 2) if rel_vol is not None else None,
        "ticks": ticks, "score": sum(ticks.values()),
        "why": [w for w in why if w], "warn": warn,
    }


def _rel_vol_for(ctx, quote=None):
    avg_v = _num(ctx.get("avg_vol"))
    if not avg_v:
        return None
    cur_v = _num((quote or {}).get("volume")) if isinstance(quote, dict) else _num(ctx.get("last_vol"))
    if not cur_v:
        return None
    return round(cur_v / avg_v, 2)


def _spark_ohlc(prior, b, n=18):
    seq = [list(map(float, x[:4])) for x in (prior or [])[-(n - 1):]]
    if b is not None:
        seq.append([round(float(x), 2) for x in b[:4]])
    return [[round(v, 2) for v in row] for row in seq]


def _nearest_zones(zones, price):
    sup, res = None, None
    for z in zones or []:
        lo, hi = _num(z.get("lo")), _num(z.get("hi"))
        if lo is None or hi is None:
            continue
        if lo <= price * 1.005:
            if sup is None or hi > sup["hi"]:
                sup = {"lo": round(lo, 2), "hi": round(hi, 2),
                       "strength": int(z.get("strength") or 0), "touches": int(z.get("touches") or 1)}
        if lo > price * 1.003:
            if res is None or lo < res["lo"]:
                res = {"lo": round(lo, 2), "hi": round(hi, 2),
                       "strength": int(z.get("strength") or 0), "touches": int(z.get("touches") or 1)}
    return sup, res


def timing_for_ctx(sym, ctx, quote=None, forming=False):
    """Unified Entry / Stop / Target timing dossier for ONE stock (whether an
    active candle setup fired today OR it is between zones). Never returns
    noise — always answers: Enter now, Watch trigger, Stretched/Wait,
    Near resistance, Bearish warning, or Mid-range + exact protective stop."""
    if not isinstance(ctx, dict):
        return None
    bars = ctx.get("bars") or []
    if len(bars) < 20:
        return None
    live = live_bar(quote) if quote else None
    if live is not None:
        prior, b = bars, [float(x) for x in live]
    else:
        prior, b = bars[:-1], [float(x) for x in bars[-1]]
    price = float(b[3])
    if not (np.isfinite(price) and price > 0):
        return None
    atr = _num(ctx.get("atr")) or (price * 0.025)
    trend = ctx.get("trend") or "side"
    zones = ctx.get("zones") or []
    rel_vol = _rel_vol_for(ctx, quote if live is not None else None)
    spark = _spark_ohlc(prior, b, n=18)
    sup, res = _nearest_zones(zones, price)
    sup_z = [sup["lo"], sup["hi"]] if sup else None
    res_z = [res["lo"], res["hi"]] if res else None
    dist_sup = round((price - sup["hi"]) / price * 100, 1) if sup else None
    dist_res = round((res["lo"] - price) / price * 100, 1) if res else None

    ctx_v = dict(ctx, _rel_vol=rel_vol)
    found = setups(sym, ctx_v, live=live, forming=forming) if len(prior) >= 30 else []
    vol_tag = f" · {rel_vol:.1f}x vol" if (rel_vol is not None and rel_vol >= 1.4) else ""

    if found:
        best = found[0]
        bull = best["side"] == "bullish"
        trig = best["status"] in ("confirmed", "forming")
        rr = best.get("rr")
        risk_pct = best.get("risk_pct")
        if bull:
            strong_vol = (rel_vol is None) or (rel_vol >= 0.85)
            good_rr = (rr is None) or (rr >= 1.2)
            if trig and good_rr and strong_vol:
                state, tone = "enter_now", "good"
                badge = f"Entry zone · {best['title']}"
            else:
                state, tone = "watch_trigger", "info"
                badge = f"Watch trigger · {best['title']}"
            if best["setup"] == "coiled":
                summary = (f"Coiling below ₹{_px(best['entry'])}. Enters on close above ₹{_px(best['entry'])}, "
                           f"stop ₹{_px(best['stop'])} ({risk_pct:.1f}% risk)"
                           + (f", target ₹{_px(best['target'])} ({rr:.1f}R)." if best.get("target") else ", trail 20DMA."))
            else:
                summary = (f"{best['title']}{vol_tag} — Entry near ₹{_px(best['entry'])}, "
                           f"stop ₹{_px(best['stop'])} ({risk_pct:.1f}% risk)"
                           + (f", target ₹{_px(best['target'])} ({rr:.1f}R)." if best.get("target") else ", trail 20DMA."))
        else:
            if trig:
                state, tone = "exit_warn", "bad"
                badge = f"Bearish alert · {best['title']}"
            else:
                state, tone = "near_resistance", "warn"
                badge = f"At resistance · {best['title']}"
            summary = (f"{best['title']}{vol_tag} near ₹{_px(best['zone'][0])}–₹{_px(best['zone'][1])}. "
                       f"Holders: tighten stop / protect gains"
                       + (f" (next support ₹{_px(best['target'])})." if best.get("target") else "."))
        return {
            "available": True, "symbol": sym, "state": state, "tone": tone,
            "badge": badge, "summary": summary,
            "side": best["side"], "setup": best["setup"], "title": best["title"],
            "status": best["status"], "trigger": best.get("trigger"),
            "price": round(price, 2), "entry": best["entry"], "stop": best["stop"],
            "target": best.get("target"), "risk_pct": risk_pct, "rr": rr,
            "zone": best["zone"], "support": sup_z, "resistance": res_z,
            "dist_support_pct": dist_sup, "dist_resist_pct": dist_res,
            "trend": trend, "rel_vol": rel_vol, "atr": round(atr, 2),
            "why": best.get("why") or [], "warn": best.get("warn") or [],
            "spark_ohlc": spark, "asof": ctx.get("asof"),
        }

    # No active trigger candle today — still compute exact Support, Resistance & 1-ATR Protective Stop!
    prot_stop = round(sup["lo"] - ATR_STOP * atr, 2) if sup else round(max(1.0, price - 2.0 * atr), 2)
    if prot_stop >= price:
        prot_stop = round(max(1.0, price - 1.5 * atr), 2)
    risk_pct = round((price - prot_stop) / price * 100, 1)
    tgt = res["lo"] if res else None
    rr = round((tgt - price) / (price - prot_stop), 1) if (tgt and price > prot_stop and tgt > price) else None

    if dist_sup is not None and dist_sup <= 2.5 and trend != "down":
        state, tone = "near_support", "info"
        badge = f"Near support ₹{_px(sup['hi'])}"
        summary = (f"Sitting {max(0.0, dist_sup):.1f}% above support (₹{_px(sup['lo'])}–₹{_px(sup['hi'])}). "
                   f"Wait for a reversal candle; protective stop sits at ₹{_px(prot_stop)} ({risk_pct:.1f}% risk).")
    elif dist_res is not None and dist_res <= 2.2:
        state, tone = "near_resistance", "warn"
        badge = f"Near resistance ₹{_px(res['lo'])}"
        summary = (f"Only {max(0.0, dist_res):.1f}% below resistance at ₹{_px(res['lo'])}. "
                   f"Fresh buyers should wait for a clean breakout; holders watch for rejection (stop ₹{_px(prot_stop)}).")
    elif (dist_sup is not None and dist_sup >= 7.5) or risk_pct > 9.0:
        state, tone = "stretched", "warn"
        badge = (f"Stretched +{dist_sup:.0f}% · Wait pullback" if dist_sup is not None else "Extended · Wait pullback")
        summary = (f"Price is extended above support"
                   + (f" (₹{_px(sup['lo'])}–₹{_px(sup['hi'])}, {dist_sup:.1f}% below)" if sup else "")
                   + f". Avoid chasing — better entry on a pullback; trail stop at ₹{_px(prot_stop)}.")
    elif trend == "down":
        state, tone = "exit_warn", "bad"
        badge = "Downtrend · Below key averages"
        summary = (f"Trading in a downtrend below its 50/200-day averages. "
                   + (f"Nearest floor ₹{_px(sup['lo'])}; " if sup else "")
                   + f"protective stop ₹{_px(prot_stop)}.")
    else:
        state, tone = "mid_range", "neutral"
        badge = "Mid-range · Hold / Trail"
        summary = (f"Between key zones"
                   + (f" (support ₹{_px(sup['hi'])}" if sup else "")
                   + (f", resistance ₹{_px(res['lo'])})" if (sup and res) else (")" if sup else ""))
                   + f". Protective stop ₹{_px(prot_stop)} ({risk_pct:.1f}% below).")

    return {
        "available": True, "symbol": sym, "state": state, "tone": tone,
        "badge": badge, "summary": summary,
        "side": "bearish" if trend == "down" else "bullish",
        "setup": None, "title": badge, "status": "levels", "trigger": None,
        "price": round(price, 2),
        "entry": round(sup["hi"], 2) if (state == "stretched" and sup) else round(price, 2),
        "stop": prot_stop, "target": round(tgt, 2) if tgt is not None else None,
        "risk_pct": risk_pct, "rr": rr,
        "zone": sup_z or res_z, "support": sup_z, "resistance": res_z,
        "dist_support_pct": dist_sup, "dist_resist_pct": dist_res,
        "trend": trend, "rel_vol": rel_vol, "atr": round(atr, 2),
        "why": [ctx.get("trend_note") or "", summary], "warn": [],
        "spark_ohlc": spark, "asof": ctx.get("asof"),
    }


def timing_from_history(sym, df, quote=None, now=None):
    """Compute timing_for_ctx directly from a daily DataFrame (for small-cap
    holdings outside the top-400 feed, or when the feed is cold)."""
    try:
        ctx = read_daily(df, min_turnover_cr=0.0)
        if not ctx:
            return None
        ctx["bars"] = [[round(float(x), 2) for x in b] for b in np.asarray(ctx["bars"]).tolist()]
        return timing_for_ctx(str(sym).upper(), ctx, quote=quote, forming=session_live(now))
    except Exception:
        return None


def timing_for(symbols, live_quotes=None, histories=None, now=None):
    """Batch Entry / Stop / Target timing lookup for Ideas, Portfolio Review,
    and Wealth Desk. Zero network calls — reads in-memory feed + optional
    DataFrames in `histories` for holdings outside the top-400 liquid universe."""
    syms = []
    seen = set()
    for s in symbols or []:
        u = str(s or "").strip().upper().replace(".NS", "").replace(".BO", "")
        if u and u not in seen:
            seen.add(u)
            syms.append(u)
    if not syms:
        return {}
    now = now or now_ist()
    feed = _feed()
    stocks = feed.get("stocks") or {}
    snap, forming = _mode(feed, now)
    qmap = live_quotes if isinstance(live_quotes, dict) else snap
    hmap = histories if isinstance(histories, dict) else {}
    out = {}
    for sym in syms:
        q = (qmap or {}).get(sym)
        ctx = stocks.get(sym)
        res = None
        if ctx is not None:
            try:
                res = timing_for_ctx(sym, ctx, quote=q, forming=forming)
            except Exception:
                res = None
        if res is None and sym in hmap and hmap[sym] is not None:
            res = timing_from_history(sym, hmap[sym], quote=q, now=now)
        if res is not None:
            out[sym] = res
    return out


def setups(sym, ctx, live=None, forming=False):
    """
    Every setup on one stock, best first. `live` is today's candle so far
    ([open, high, low, last]); without it the last stored bar is the one read.
    """
    bars = ctx.get("bars") or []
    if live is not None:
        prior, b = bars, [float(x) for x in live]
    else:
        prior, b = bars[:-1], [float(x) for x in bars[-1]] if bars else None
    if b is None or len(prior) < 30:
        return []
    P = np.asarray(prior, dtype=float)
    atr = float(ctx["atr"])
    zones = ctx.get("zones") or []
    trend = ctx.get("trend") or "side"
    rows = []
    for s in _rising(P, b, zones, atr, trend):
        rows.append(_row(sym, ctx, s, "bullish", b, forming, P[-1, 3]))
    flipped = [{"lo": -z["hi"], "hi": -z["lo"], "strength": z["strength"], "touches": z["touches"],
                "key": z.get("key", True)} for z in zones]
    down = {"up": "down", "down": "up"}.get(trend, "side")
    mb = [-b[0], -b[2], -b[1], -b[3]]
    for s in _rising(_mirror(P), mb, flipped, atr, down):
        rows.append(_row(sym, ctx, s, "bearish", b, forming, P[-1, 3]))
    rows.sort(key=lambda r: (STATUS_ORDER[r["status"]], -r["score"], -r["zone_strength"],
                             0 if r["side"] == "bullish" else 1))
    return rows


# ---------------------------------------------------------------------------
# The board the page reads
# ---------------------------------------------------------------------------

METHOD = [
    {"k": "m", "name": "Market structure", "text": "Is the stock rising, falling or moving sideways? Rising: only bullish setups. Falling: only bearish ones."},
    {"k": "a", "name": "Area of value", "text": "Is the price at a support or resistance zone that has turned it before? Nothing is listed in the middle of nowhere."},
    {"k": "e", "name": "Entry trigger", "text": "Has a candle shown the other side stepping in: a hammer, an engulfing candle, a false break, or a break after a buildup?"},
    {"k": "x", "name": "Exit", "text": "With the stop one ATR beyond the level and the target just before the next zone, is the reward at least as big as the risk?"},
]


def _mode(feed, now):
    """(quotes or None, forming). Quotes are used when they are from a
    session after the stored bars, so they are the next candle."""
    snap, day, asof = _live["snap"], _live["day"], feed.get("asof")
    if not snap or not day or not asof:
        return None, False
    try:
        gap = (dt.date.fromisoformat(day) - dt.date.fromisoformat(asof)).days
    except ValueError:
        return None, False
    if gap <= 0 or gap > QUOTE_GAP_DAYS:
        return None, False
    return snap, bool(session_live(now) and day == now.date().isoformat())


def board(now=None):
    """Everything the Price action page shows. Cached for CACHE_SEC."""
    now = now or now_ist()
    feed = _feed()
    stocks = feed.get("stocks") or {}
    key = (feed.get("asof"), feed.get("built_at"), _live["at"])
    with _lock:
        hit = _cache["board"]
        if hit is not None and _cache["key"] == key and time.time() - _cache["at"] < CACHE_SEC:
            return hit
    base = {"asof": feed.get("asof"), "built_at": feed.get("built_at"), "universe": len(stocks),
            "market_open": session_live(now), "method": METHOD, "disclaimer": DISCLAIMER,
            "updated": now.isoformat(timespec="seconds")}
    if not stocks:
        return dict(base, state="empty", live=False, forming=False, setups=[], counts={},
                    note="The daily bars have not been read yet. They are read after each close.")

    snap, forming = _mode(feed, now)
    rows, read = [], 0
    for sym, ctx in stocks.items():
        try:
            if snap is not None:
                q = snap.get(sym)
                bar = live_bar(q)
                if bar is None:
                    continue
                found = setups(sym, dict(ctx, _rel_vol=_rel_vol_for(ctx, q)), live=bar, forming=forming)
            else:
                found = setups(sym, dict(ctx, _rel_vol=_rel_vol_for(ctx)), forming=False)
            read += 1
        except Exception:
            continue
        if found:
            rows.append(found[0])
    rows.sort(key=lambda r: (STATUS_ORDER[r["status"]], -r["score"], -r["zone_strength"], r["symbol"]))
    counts = {}
    for r in rows:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
        counts[r["side"]] = counts.get(r["side"], 0) + 1
    out = dict(base, state="ok", live=snap is not None, forming=forming, read=read,
               quote_age_s=(int(time.time() - _live["at"]) if snap is not None else None),
               quote_day=_live["day"] if snap is not None else None,
               setups=rows, counts=counts)
    with _lock:
        _cache.update(at=time.time(), key=key, board=out)
    return out
