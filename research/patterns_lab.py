"""
patterns_lab.py — do the screener's chart events lead anything?

    python research/patterns_lab.py --fetch     # ten years of daily bars
    python research/patterns_lab.py --run       # replay every session
    python research/patterns_lab.py --report    # the tables, and pattern_stats.json

WHAT IS REPLAYED
backend/technicals.py turns a chart into dated events: a pattern that was
still forming on one close and was closed through on the next bar, and three
plain breakouts. This walks every session of every stock, asks that module
what it would have published on that close using only the bars that existed,
and follows each event forward.

    entry      the next bar's open (nobody trades the close that made the event)
    outcome    the return to the close 5, 10, 20 and 60 sessions later
               (4, 12 and 26 weeks for weekly bars)
    lead       that return less the average of every stock in the study over
               the same sessions. A rising market lifts every pattern; the lead
               is what is left
    race       for a shape with a target and a stop, which was touched first

An event of the same kind in the same stock inside 20 sessions (8 weeks) of a
counted one is not counted again, so one long move is not five successes.

HOW A RULE IS CHOSEN
The history is cut once, at 1 January 2022, the cut research/ideas_study.py
uses. Conditions (volume on the breakout bar, how far the close ran past the
trigger, trend, relative strength) are compared on the first half only, each
against a threshold written here before the run. What was chosen there is
then read on the second half and both are printed. A kind of event "holds"
when it led in both halves; nothing is chosen on the second half.

WHAT THIS CANNOT SAY
The stocks are today's Nifty Total Market list, so a company that was
delisted is missing and a company that grew into the list is present before
it qualified. That flatters every absolute return here; it flatters the
market average the same way, which is why the lead is the figure to read.
Prices are Yahoo's, adjusted for splits, bonuses and dividends. Costs are not
taken off the lead (the average stock would pay them too); the absolute
returns are shown before and after a 0.49% round trip. Many kinds of event and
several conditions were compared, so a t of 2 here is weaker evidence than a t
of 2 on a single question asked once.
"""

import argparse
import csv
import datetime as dt
import json
import math
import os
import pickle
import random
import sys
import time
from multiprocessing import Pool

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.join(HERE, "..", "backend")
sys.path.insert(0, BACKEND)

import technicals as T  # noqa: E402

DATA = os.environ.get("PATTERNS_DATA", "").strip() or os.path.join(HERE, ".patterns-data")
START = "2014-06-01"
FIRST_EVENT = "2016-01-01"                  # a year and a half of bars before the first event
SPLIT = "2022-01-01"                        # chosen before, checked after
HORIZONS = {"1D": (5, 10, 20, 60), "1W": (4, 12, 26)}
MAIN = {"1D": 20, "1W": 12}                 # the horizon a kind is judged on
COOLDOWN = {"1D": 20, "1W": 8}
RACE = {"1D": 60, "1W": 26}
COST_PCT = 0.49
MIN_N = 150                                 # events before a kind is judged at all
MIN_N_HALF = 50

# The conditions compared, each with the threshold declared before the run.
GATES = {
    "vol_x_min": 1.5,          # breakout bar traded 1.5x its 50-session average
    "ext_atr_max": 1.0,        # closed no more than one ATR past the trigger
    "close_pos_min": 0.6,      # closed in the top 40% of the bar's range (bottom, for a fall)
    "above_200": True,         # above the 200-day average (below, for a fall)
    "rs_min": 70,              # relative strength rank 70 or better (30 or worse, for a fall)
    "confidence_min": 100,     # every one of the detector's own checks passed
}


# --------------------------------------------------------------------------
# 1. Fetch
# --------------------------------------------------------------------------

def fetch():
    import yfinance as yf
    os.makedirs(DATA, exist_ok=True)
    with open(os.path.join(BACKEND, "nse_industries.csv"), encoding="utf-8-sig") as fh:
        syms = [r["Symbol"].strip() for r in csv.DictReader(fh)]
    bars, missing = {}, []
    for i in range(0, len(syms), 40):
        chunk, d = syms[i:i + 40], None
        for _try in range(3):
            try:
                d = yf.download(" ".join(s + ".NS" for s in chunk), start=START, interval="1d",
                                group_by="ticker", auto_adjust=True, threads=False, progress=False)
                break
            except Exception:
                time.sleep(3)
        for s in chunk:
            try:
                df = d[s + ".NS"].dropna(subset=["Close"])
                if len(df) < 200:
                    raise ValueError
                bars[s] = df[["Open", "High", "Low", "Close", "Volume"]].astype("float64")
            except Exception:
                missing.append(s)
        print(i + len(chunk), len(bars), flush=True)
        time.sleep(0.5 + random.random())
    with open(os.path.join(DATA, "bars.pkl"), "wb") as fh:
        pickle.dump({"bars": bars, "missing": missing}, fh, protocol=4)
    print("%d stocks kept, %d without enough history" % (len(bars), len(missing)))


def load_bars():
    with open(os.path.join(DATA, "bars.pkl"), "rb") as fh:
        blob = pickle.load(fh)
    out = {}
    for s, df in blob["bars"].items():
        df, _ = T.adjust(df)
        if df is not None and len(df) >= 400:
            idx = pd.DatetimeIndex(df.index)
            df.index = idx.tz_localize(None) if idx.tz is not None else idx
            out[s] = df
    return out


# --------------------------------------------------------------------------
# 2. Replay
# --------------------------------------------------------------------------

def _race(side, h, low, b, stop, target, span):
    """'target', 'stop' or 'open': which level bars b+1.. touched first. A bar
    that touches both is counted as the stop."""
    if stop is None or target is None:
        return None
    for j in range(b + 1, min(len(h), b + 1 + span)):
        if side == "up":
            if low[j] <= stop:
                return "stop"
            if h[j] >= target:
                return "target"
        else:
            if h[j] >= stop:
                return "stop"
            if low[j] <= target:
                return "target"
    return "open"


def replay_symbol(job):
    sym, df = job
    out = []
    frames = (("1D", df, T.DETECT_DAILY, True), ("1W", T.weekly(df), T.DETECT_WEEKLY, False))
    for tf, bars, look, plain in frames:
        if bars is None or len(bars) < 120:
            continue
        o, h, low, c = (bars[k].to_numpy() for k in ("Open", "High", "Low", "Close"))
        n, last_seen = len(bars), {}
        first = int(np.searchsorted(bars.index.values, np.datetime64(FIRST_EVENT)))
        for b in range(max(first, 100), n - 1):
            found = T.breakout_at(bars, b, look)
            if plain:
                found += T.plain_breakouts(bars, b)
            for ev in found:
                k = (ev["key"], ev["side"])
                if b - last_seen.get(k, -10 ** 9) < COOLDOWN[tf]:
                    continue
                last_seen[k] = b
                entry = float(o[b + 1])
                if not entry > 0:
                    continue
                rec = {"sym": sym, "tf": tf, "date": bars.index[b], "key": ev["key"],
                       "side": ev["side"], "detector": ev["detector"], "name": ev["name"],
                       "vol_x": ev["vol_x"], "ext_atr": ev["ext_atr"], "close_pos": ev["close_pos"],
                       "above_200": ev["above_200"], "from_high": ev["from_high"],
                       "confidence": ev["confidence"], "height_atr": ev["height_atr"],
                       "atr_pct": ev["atr_pct"]}
                for hz in HORIZONS[tf]:
                    rec["r%d" % hz] = (float(c[b + hz]) / entry - 1.0) * 100.0 if b + hz < n else np.nan
                rec["race"] = _race(ev["side"], h, low, b, ev["stop"], ev["target"], RACE[tf])
                out.append(rec)
    return out


def market_panels(bars):
    """Per timeframe: {horizon: Series by date}, the average stock's return from
    the next open to the close `horizon` bars on. And the daily RS rank panel."""
    out = {}
    for tf in ("1D", "1W"):
        cols = {hz: {} for hz in HORIZONS[tf]}
        for s, df in bars.items():
            x = df if tf == "1D" else T.weekly(df)
            if x is None or len(x) < 60:
                continue
            entry = x["Open"].shift(-1)
            for hz in HORIZONS[tf]:
                cols[hz][s] = (x["Close"].shift(-hz) / entry - 1.0) * 100.0
        out[tf] = {hz: pd.DataFrame(v).mean(axis=1) for hz, v in cols.items()}
    close = pd.DataFrame({s: df["Close"] for s, df in bars.items()}).sort_index().ffill(limit=5)
    ranks = [(close / close.shift(k) - 1.0).rank(axis=1, pct=True) for k in (63, 126, 250)]
    blend = sum(r.fillna(0) for r in ranks) / sum(r.notna().astype(float) for r in ranks).where(
        sum(r.notna().astype(int) for r in ranks) >= 2)
    rs = (blend.rank(axis=1, pct=True) * 100.0)
    return out, rs


def run(workers=4):
    bars = load_bars()
    print("%d stocks, %d to %d sessions each" % (len(bars), min(map(len, bars.values())),
                                                 max(map(len, bars.values()))), flush=True)
    t0 = time.time()
    jobs = sorted(bars.items())
    rows = []
    with Pool(workers) as pool:
        for i, part in enumerate(pool.imap_unordered(replay_symbol, jobs, chunksize=4)):
            rows.extend(part)
            if (i + 1) % 50 == 0:
                print("  %d/%d stocks, %d events, %.0fs" % (i + 1, len(jobs), len(rows),
                                                            time.time() - t0), flush=True)
    ev = pd.DataFrame(rows)
    mkt, rs = market_panels(bars)
    for tf in ("1D", "1W"):
        m = ev["tf"] == tf
        for hz in HORIZONS[tf]:
            ev.loc[m, "m%d" % hz] = mkt[tf][hz].reindex(ev.loc[m, "date"]).to_numpy()
    # Relative strength on the event's own bar (a weekly bar is dated its
    # Friday, which may be a holiday: the last session on or before it).
    rs_long = rs.stack().rename("rs")
    daily = ev["tf"] == "1D"
    ev.loc[daily, "rs"] = rs_long.reindex(pd.MultiIndex.from_arrays(
        [ev.loc[daily, "date"], ev.loc[daily, "sym"]])).to_numpy()
    rs_w = rs.resample("W-FRI").last().stack().rename("rs")
    ev.loc[~daily, "rs"] = rs_w.reindex(pd.MultiIndex.from_arrays(
        [ev.loc[~daily, "date"], ev.loc[~daily, "sym"]])).to_numpy()
    ev.to_pickle(os.path.join(DATA, "events.pkl"))
    print("%d events in %.0fs" % (len(ev), time.time() - t0))


# --------------------------------------------------------------------------
# 3. Read
# --------------------------------------------------------------------------

def _t_monthly(lead, dates):
    """t of the mean lead, on monthly averages: forty breakouts in one week
    are one observation of that week, not forty."""
    g = pd.Series(lead.to_numpy(), index=pd.DatetimeIndex(dates)).dropna()
    if len(g) < 3:
        return None
    m = g.groupby([g.index.year, g.index.month]).mean()
    if len(m) < 6 or not m.std(ddof=1) > 0:
        return None
    return float(m.mean() / (m.std(ddof=1) / math.sqrt(len(m))))


def describe(df, tf, hz=None):
    """One line of figures for a set of events at one horizon."""
    hz = hz or MAIN[tf]
    d = df.dropna(subset=["r%d" % hz, "m%d" % hz])
    if not len(d):
        return {"n": 0}
    r, lead = d["r%d" % hz], d["r%d" % hz] - d["m%d" % hz]
    out = {"n": int(len(d)), "ret": round(float(r.mean()), 2),
           "ret_net": round(float(r.mean()) - COST_PCT, 2),
           "median": round(float(r.median()), 2),
           "rose_pct": round(float((r > 0).mean() * 100), 1),
           "lead": round(float(lead.mean()), 2),
           "beat_pct": round(float((lead > 0).mean() * 100), 1),
           "t": None}
    t = _t_monthly(lead, d["date"])
    out["t"] = None if t is None else round(t, 1)
    race = d["race"].dropna()
    decided = race[race != "open"]
    if len(decided) >= 30:
        out["target_first_pct"] = round(float((decided == "target").mean() * 100), 1)
        out["undecided_pct"] = round(float((race == "open").mean() * 100), 1)
    return out


def halves(df, tf, hz=None):
    a, b = df[df["date"] < SPLIT], df[df["date"] >= SPLIT]
    return {"all": describe(df, tf, hz), "h1": describe(a, tf, hz), "h2": describe(b, tf, hz)}


def passes(df, side, name, thr):
    """The rows meeting one condition. For a fall the trend, the close and the
    relative strength are read the other way up."""
    if name == "vol_x_min":
        return df["vol_x"] >= thr
    if name == "ext_atr_max":
        return df["ext_atr"] <= thr
    if name == "confidence_min":
        return df["confidence"] >= thr
    if name == "close_pos_min":
        return df["close_pos"] >= thr if side == "up" else df["close_pos"] <= 1 - thr
    if name == "above_200":
        return df["above_200"] == (side == "up")
    if name == "rs_min":
        return df["rs"] >= thr if side == "up" else df["rs"] <= 100 - thr
    raise KeyError(name)


def signed(x, side):
    """A lead in the direction of the event: positive is the event being right."""
    return None if x is None else (x if side == "up" else -x)


def choose_gates(df, tf, side):
    """On the first half only: the conditions whose rows led the rest. The
    pattern conditions are judged on patterns, the others on everything."""
    hz = MAIN[tf]
    h1 = df[(df["date"] < SPLIT)].dropna(subset=["r%d" % hz, "m%d" % hz])
    chosen, table = {}, []
    for name, thr in GATES.items():
        pool = h1[h1[name.rsplit("_", 1)[0] if name != "above_200" else "above_200"].notna()]
        if len(pool) < 400:
            continue
        m = passes(pool, side, name, thr)
        on, off = pool[m], pool[~m]
        if len(on) < 150 or len(off) < 150:
            continue
        lead_on = signed(float((on["r%d" % hz] - on["m%d" % hz]).mean()), side)
        lead_off = signed(float((off["r%d" % hz] - off["m%d" % hz]).mean()), side)
        keep = lead_on > lead_off + 0.25 and lead_on > 0
        table.append({"gate": name, "threshold": thr, "n_on": int(len(on)), "n_off": int(len(off)),
                      "lead_on": round(lead_on, 2), "lead_off": round(lead_off, 2), "kept": bool(keep)})
        if keep:
            chosen[name] = thr
    return chosen, table


def apply_rules(df, side, rules):
    m = pd.Series(True, index=df.index)
    for name, thr in rules.items():
        m &= passes(df, side, name, thr).fillna(False)
    return df[m]


def report():
    ev = pd.read_pickle(os.path.join(DATA, "events.pkl"))
    out = {"built": dt.date.today().isoformat(),
           "method": {"entry": "next bar's open", "lead": "return less the average stock's, same bars",
                      "split": SPLIT, "cooldown_bars": COOLDOWN, "main_horizon_bars": MAIN,
                      "cost_pct_round_trip": COST_PCT, "t": "on monthly averages",
                      "universe": "Nifty Total Market constituents as listed today",
                      "stocks": int(ev["sym"].nunique()),
                      "from": str(ev["date"].min().date()), "to": str(ev["date"].max().date())},
           "gates_declared": GATES, "events": {}, "gates": {}}
    for tf in ("1D", "1W"):
        d = ev[ev["tf"] == tf]
        hz = MAIN[tf]
        out["events"][tf], out["gates"][tf] = {}, {}
        print("\n" + "=" * 100 + "\n%s bars · judged at %d bars · %d events\n" % (tf, hz, len(d)) + "=" * 100)
        rules = {}
        for side in ("up", "down"):
            rules[side], table = choose_gates(d[d["side"] == side], tf, side)
            out["gates"][tf][side] = {"chosen": rules[side], "compared": table}
            print("\nConditions compared on %s events before %s (lead in the event's direction):" % (side, SPLIT))
            for g in table:
                print("  %-16s %-5s  with %6.2f (n %5d)   without %6.2f (n %5d)   %s" % (
                    g["gate"], g["threshold"], g["lead_on"], g["n_on"], g["lead_off"], g["n_off"],
                    "KEPT" if g["kept"] else ""))
        print("\n%-34s %6s %7s %7s %6s %6s | %14s | %14s | %s" % (
            "event", "n", "ret", "lead", "t", "rose%", "h1 lead (n)", "h2 lead (n)", "target first"))
        for (key, side), g in sorted(d.groupby(["key", "side"]), key=lambda kv: -len(kv[1])):
            hv = halves(g, tf)
            a, h1, h2 = hv["all"], hv["h1"], hv["h2"]
            if a["n"] < 30:
                continue
            enough = a["n"] >= MIN_N and h1["n"] >= MIN_N_HALF and h2["n"] >= MIN_N_HALF
            holds = bool(enough and signed(h1["lead"], side) > 0 and signed(h2["lead"], side) > 0
                         and a["t"] is not None and signed(a["t"], side) >= 2.0)
            row = {"name": g["name"].iloc[0], "side": side, "horizon_bars": hz, **a,
                   "h1": h1, "h2": h2, "holds": holds, "enough": bool(enough),
                   "by_horizon": {str(x): describe(g, tf, x) for x in HORIZONS[tf]}}
            strong = apply_rules(g, side, rules[side]) if rules[side] else g.iloc[0:0]
            if rules[side] and len(strong) >= 60:
                sv = halves(strong, tf)
                ok = (sv["h1"]["n"] >= 25 and sv["h2"]["n"] >= 25
                      and signed(sv["h1"]["lead"], side) > 0 and signed(sv["h2"]["lead"], side) > 0
                      and signed(sv["all"]["lead"], side) > signed(a["lead"], side))
                if ok:
                    # The filtered set is judged on its own: a kind that only
                    # works with the conditions must not lend its name to the
                    # events that do not meet them.
                    row["strong"] = {"rules": rules[side], **sv["all"], "h1": sv["h1"], "h2": sv["h2"],
                                     "holds": bool(sv["all"]["t"] is not None
                                                   and signed(sv["all"]["t"], side) >= 2.0)}
            out["events"][tf]["%s:%s" % (key, side)] = row
            print("%-34s %6d %7.2f %7.2f %6s %6.1f | %7.2f (%4d) | %7.2f (%4d) | %s%s" % (
                ("%s %s" % (key, side))[:34], a["n"], a["ret"], a["lead"], a["t"], a["rose_pct"],
                h1.get("lead", float("nan")), h1["n"], h2.get("lead", float("nan")), h2["n"],
                a.get("target_first_pct", "-"), "   HOLDS" if row["holds"] else ""))
            if "strong" in row:
                s = row["strong"]
                print("%-34s %6d %7.2f %7.2f %6s %6.1f | %7.2f (%4d) | %7.2f (%4d) | %s%s" % (
                    "    with the kept conditions", s["n"], s["ret"], s["lead"], s["t"], s["rose_pct"],
                    s["h1"]["lead"], s["h1"]["n"], s["h2"]["lead"], s["h2"]["n"],
                    s.get("target_first_pct", "-"), "   HOLDS" if s["holds"] else ""))
    with open(os.path.join(BACKEND, "pattern_stats.json"), "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=1, sort_keys=True)
        fh.write("\n")
    print("\nwrote backend/pattern_stats.json")
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    if a.fetch:
        fetch()
    if a.run:
        run(a.workers)
    if a.report:
        report()
