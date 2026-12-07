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
    edge       that return less the average of the stocks in the same fifth of
               the market by relative strength on the day of the event. Stocks
               that have been rising go on rising a little, breakout or no
               breakout; a breakout only earns its name if it beats those
    race       for a shape with a target and a stop, which was touched first

An event of the same kind in the same stock inside 20 sessions (8 weeks) of a
counted one is not counted again, so one long move is not five successes.

HOW A KIND IS JUDGED
The history is cut once, at 1 January 2022, the cut research/ideas_study.py
uses. A kind of event is "proven" when its edge over peers was in the
direction the shape promises in both halves and its t on monthly averages is
2 or more; "contrary" when it did the opposite in both; "unproven" otherwise.
The conditions traders attach to a breakout (volume on the bar, how far the
close ran past the trigger, trend, relative strength, the detector's own
score) are each written below with a threshold before the run, and reported
for both halves. One "helps" only if the events that met it had an edge above
zero and above the rest in both.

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
    """
    Per timeframe {horizon: frame of forward returns, date by stock}: each
    stock's return from the next bar's open to the close `horizon` bars on.
    And the daily relative strength rank, 1 to 100, of every stock on every
    session: the rank of its blended 3, 6 and 12-month return ranks, which is
    what technicals.rank publishes.
    """
    fwd = {}
    for tf in ("1D", "1W"):
        cols = {hz: {} for hz in HORIZONS[tf]}
        for s, df in bars.items():
            x = df if tf == "1D" else T.weekly(df)
            if x is None or len(x) < 60:
                continue
            entry = x["Open"].shift(-1)
            for hz in HORIZONS[tf]:
                cols[hz][s] = (x["Close"].shift(-hz) / entry - 1.0) * 100.0
        fwd[tf] = {hz: pd.DataFrame(v) for hz, v in cols.items()}
    close = pd.DataFrame({s: df["Close"] for s, df in bars.items()}).sort_index().ffill(limit=5)
    ranks = [(close / close.shift(k) - 1.0).rank(axis=1, pct=True) for k in (63, 126, 250)]
    blend = sum(r.fillna(0) for r in ranks) / sum(r.notna().astype(float) for r in ranks).where(
        sum(r.notna().astype(int) for r in ranks) >= 2)
    rs = (blend.rank(axis=1, pct=True) * 100.0)
    return fwd, rs


def _fifth(rs):
    """Which fifth of the market a rank is in: 1 the weakest, 5 the strongest."""
    return np.ceil(rs / 20.0).clip(1, 5)


def join(ev, bars):
    """
    Each event beside the two things it is measured against, over its own
    bars: the average stock (m), and the average stock in the same fifth of
    the market by relative strength on the day of the event (p, its peers).
    Returns the events and, per timeframe, how each fifth did on its own.
    """
    fwd, rs = market_panels(bars)
    ev = ev.drop(columns=[c for c in ev.columns if c[:1] in "mp" and c[1:].isdigit()] + ["rs"],
                 errors="ignore").copy()
    fifths = {}
    for tf in ("1D", "1W"):
        m = ev["tf"] == tf
        any_f = fwd[tf][MAIN[tf]]
        # A weekly bar is dated its Friday, which may be a holiday: the rank
        # of the last session on or before it.
        r = (rs if tf == "1D" else rs.resample("W-FRI").last()).reindex(
            index=any_f.index, columns=any_f.columns)
        ev.loc[m, "rs"] = r.stack().reindex(pd.MultiIndex.from_arrays(
            [ev.loc[m, "date"], ev.loc[m, "sym"]])).to_numpy()
        bucket, mine = _fifth(r), _fifth(ev.loc[m, "rs"])
        for hz, f in fwd[tf].items():
            f = f.reindex(index=r.index, columns=r.columns)
            ev.loc[m, "m%d" % hz] = f.mean(axis=1).reindex(ev.loc[m, "date"]).to_numpy()
            peers = pd.DataFrame({k: f.where(bucket == k).mean(axis=1) for k in range(1, 6)})
            ev.loc[m, "p%d" % hz] = peers.stack().reindex(pd.MultiIndex.from_arrays(
                [ev.loc[m, "date"], mine])).to_numpy()
            if hz == MAIN[tf]:
                lead = peers.sub(f.mean(axis=1), axis=0)
                lead = lead[lead.index >= FIRST_EVENT].dropna(how="all")
                rows = []
                for k in range(1, 6):
                    x = lead[k].dropna()
                    mo = x.groupby([x.index.year, x.index.month]).mean()
                    rows.append({"fifth": k, "lead": round(float(x.mean()), 2),
                                 "h1": round(float(x[x.index < SPLIT].mean()), 2),
                                 "h2": round(float(x[x.index >= SPLIT].mean()), 2),
                                 "t": round(float(mo.mean() / (mo.std(ddof=1) / math.sqrt(len(mo)))), 1),
                                 "months_ahead_pct": round(float((mo > 0).mean() * 100), 0)})
                fifths[tf] = {"horizon_bars": hz, "fifths": rows}
    return ev, fifths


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
    pd.DataFrame(rows).to_pickle(os.path.join(DATA, "events.pkl"))
    print("%d events in %.0fs" % (len(rows), time.time() - t0))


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
    d = df.dropna(subset=["r%d" % hz, "m%d" % hz, "p%d" % hz])
    if not len(d):
        return {"n": 0}
    r = d["r%d" % hz]
    lead, edge = r - d["m%d" % hz], r - d["p%d" % hz]
    out = {"n": int(len(d)), "ret": round(float(r.mean()), 2),
           "ret_net": round(float(r.mean()) - COST_PCT, 2),
           "median": round(float(r.median()), 2),
           "rose_pct": round(float((r > 0).mean() * 100), 1),
           "lead": round(float(lead.mean()), 2),
           "beat_pct": round(float((lead > 0).mean() * 100), 1),
           "edge": round(float(edge.mean()), 2),
           "beat_peers_pct": round(float((edge > 0).mean() * 100), 1)}
    for name, x in (("t", lead), ("t_edge", edge)):
        t = _t_monthly(x, d["date"])
        out[name] = None if t is None else round(t, 1)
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
    """A figure in the direction of the event: positive is the event being right."""
    return None if x is None else (x if side == "up" else -x)


def compare_conditions(df, tf, side):
    """
    Each condition written at the top of this file, on every event of one
    direction: the edge over peers of the events that met it and of those
    that did not, in each half. A condition "helps" when the events that met
    it had an edge above zero, and above the rest, in BOTH halves.
    """
    hz = MAIN[tf]
    d = df.dropna(subset=["r%d" % hz, "p%d" % hz])
    table = []
    for name, thr in GATES.items():
        col = "above_200" if name == "above_200" else name.rsplit("_", 1)[0]
        pool = d[d[col].notna()]
        if len(pool) < 400:
            continue
        m = passes(pool, side, name, thr)
        row = {"condition": name, "threshold": thr}
        ok = True
        for half, sel in (("h1", pool["date"] < SPLIT), ("h2", pool["date"] >= SPLIT)):
            on, off = pool[m & sel], pool[~m & sel]
            if len(on) < 100 or len(off) < 100:
                ok = False
                continue
            e_on = signed(float((on["r%d" % hz] - on["p%d" % hz]).mean()), side)
            e_off = signed(float((off["r%d" % hz] - off["p%d" % hz]).mean()), side)
            row[half] = {"with": round(e_on, 2), "n_with": int(len(on)),
                         "without": round(e_off, 2), "n_without": int(len(off))}
            ok = ok and e_on > 0 and e_on > e_off + 0.25
        row["helps"] = bool(ok)
        table.append(row)
    return table


def verdict(a, h1, h2, side):
    """
    proven    beat its peers, in the event's direction, in both halves, t >= 2
    contrary  did the opposite of what the shape promises, in both halves
    unproven  everything else, which includes "too few to say"
    """
    enough = a["n"] >= MIN_N and h1["n"] >= MIN_N_HALF and h2["n"] >= MIN_N_HALF
    if not enough or a.get("t_edge") is None:
        return "unproven", bool(enough)
    e1, e2, t = signed(h1["edge"], side), signed(h2["edge"], side), signed(a["t_edge"], side)
    if e1 > 0 and e2 > 0 and t >= 2.0:
        return "proven", True
    if e1 < 0 and e2 < 0 and t <= -2.0:
        return "contrary", True
    return "unproven", True


def report():
    ev, fifths = join(pd.read_pickle(os.path.join(DATA, "events.pkl")), load_bars())
    out = {"built": dt.date.today().isoformat(),
           "method": {"entry": "next bar's open",
                      "lead": "return less the average stock's, same bars",
                      "edge": "return less the average of stocks in the same fifth of the market "
                              "by relative strength that day, same bars",
                      "split": SPLIT, "cooldown_bars": COOLDOWN, "main_horizon_bars": MAIN,
                      "cost_pct_round_trip": COST_PCT, "t": "on monthly averages",
                      "universe": "Nifty Total Market constituents as listed today",
                      "stocks": int(ev["sym"].nunique()),
                      "from": str(ev["date"].min().date()), "to": str(ev["date"].max().date())},
           "relative_strength": fifths, "conditions_declared": GATES, "events": {}, "conditions": {}}
    for tf in ("1D", "1W"):
        d = ev[ev["tf"] == tf]
        hz = MAIN[tf]
        out["events"][tf], out["conditions"][tf] = {}, {}
        print("\n" + "=" * 118 + "\n%s bars · judged at %d bars · %d events\n" % (tf, hz, len(d)) + "=" * 118)
        print("\nRelative strength on its own: each fifth of the market against the average stock")
        for f in fifths[tf]["fifths"]:
            print("  fifth %d   lead %6.2f   before %s %6.2f   after %6.2f   t %5.1f   ahead in %3.0f%% of months" % (
                f["fifth"], f["lead"], SPLIT[:4], f["h1"], f["h2"], f["t"], f["months_ahead_pct"]))
        for side in ("up", "down"):
            table = compare_conditions(d[d["side"] == side], tf, side)
            out["conditions"][tf][side] = table
            print("\nConditions on %s events: edge over peers, in the event's direction" % side)
            for g in table:
                a, b = g.get("h1"), g.get("h2")
                print("  %-16s %-5s  %s | %s   %s" % (
                    g["condition"], g["threshold"],
                    "h1 with %6.2f (n %5d) without %6.2f" % (a["with"], a["n_with"], a["without"]) if a else "h1 -",
                    "h2 with %6.2f (n %5d) without %6.2f" % (b["with"], b["n_with"], b["without"]) if b else "h2 -",
                    "HELPS" if g["helps"] else ""))
        print("\n%-32s %6s %6s %6s %6s | %6s %6s %6s | %13s | %13s | %6s  %s" % (
            "event", "n", "ret", "rose%", "lead", "edge", "t", "beat%", "h1 edge (n)", "h2 edge (n)", "tgt1st", "verdict"))
        for (key, side), g in sorted(d.groupby(["key", "side"]), key=lambda kv: -len(kv[1])):
            hv = halves(g, tf)
            a, h1, h2 = hv["all"], hv["h1"], hv["h2"]
            if a["n"] < 30:
                continue
            v, enough = verdict(a, h1, h2, side)
            out["events"][tf]["%s:%s" % (key, side)] = {
                "name": g["name"].iloc[0], "side": side, "horizon_bars": hz, **a,
                "h1": h1, "h2": h2, "verdict": v, "enough": enough,
                "by_horizon": {str(x): describe(g, tf, x) for x in HORIZONS[tf]}}
            print("%-32s %6d %6.2f %6.1f %6.2f | %6.2f %6s %6.1f | %6.2f (%4d) | %6.2f (%4d) | %6s  %s" % (
                ("%s %s" % (key, side))[:32], a["n"], a["ret"], a["rose_pct"], a["lead"], a["edge"],
                a["t_edge"], a["beat_peers_pct"], h1.get("edge", float("nan")), h1["n"],
                h2.get("edge", float("nan")), h2["n"], a.get("target_first_pct", "-"),
                v.upper() if v != "unproven" else ""))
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
