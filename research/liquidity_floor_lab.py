"""
The three fundamental Ideas lists, replayed with a lower liquidity floor.

    python research/liquidity_floor_lab.py --floor 5     # Rs 5 crore a day
    python research/liquidity_floor_lab.py --floor 2     # Rs 2 crore a day
    python research/liquidity_floor_lab.py --compare 10 5 2

WHY
Until 16 December 2026 the engine ranked only companies whose median day over
60 sessions traded Rs 10 crore or more (backend/leaders.py, MIN_TURNOVER_RS):
about 690 of the 2,600 NSE companies that trade. This lab measured lower
floors; the engine then moved to Rs 2 crore, and its replay at that floor now
lives in DATA itself (ENGINE_FLOOR_CR), the Rs 10 crore one under
DATA/floor_10/. It asks what the same three recipes (M3, R4, L1), and the
five setup lists (--setups), do as the pool reaches down to Rs 5 or Rs 2 crore.

WHAT CHANGES, AND WHAT DOES NOT
The replay is research/fundamental_ideas_lab.py's own: the engine itself
(leaders.rank), every fifth session from 2017, filings cut point in time,
bought at the next open. Two things move with --floor: the engine's floor
(leaders.MIN_TURNOVER_RS) and the turnover down to which the replay hands it
candidates (ideas_study.CANDIDATE_TURNOVER: Rs 3 crore, or three quarters of
the floor if that is lower). The
pool every percentile is taken over grows, so the ranks of the Rs 10 crore
names move too. Candidates and picks are kept under DATA/floor_<n>/, apart
from the published replay at the engine's floor.

COSTS
A thin stock costs more to trade than a liquid one's 0.49% round trip: the
spread is wider and an order moves the price. The comparison charges each pick by its own 60-session median turnover on the
list date, an assumption stated beside every figure:

    Rs 10 crore or more   0.49%   (ideas_study.COST_TIERS, which the published
                                   records charge too)
    Rs 5 to 10 crore      0.80%
    Rs 2 to 5 crore       1.30%

Leads are measured against two averages: every Rs 10 crore stock (the
benchmark the records had until the floor moved) and every stock in the lower floor's own pool,
held over the same sessions, so a lead that is only the small-company premium
shows up as one.
"""
import argparse
import json
import os
import pickle
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "backend"))

import ideas_study as S                      # noqa: E402
import fundamental_ideas_lab as L            # noqa: E402

OUT = os.path.join(HERE, "liquidity-floor-lab.json")
CHOSEN = {"month": "M3", "results": "R4", "long": "L1"}
TIERS = S.COST_TIERS                         # (from this turnover, round trip %)
cost_pct = S.cost_pct
# The engine's floor as shipped: its replay lives in DATA itself, any other
# floor's under DATA/floor_<n>/. Read before any floor is set.
ENGINE_FLOOR_CR = S.floor_cr()


def _point_at(floor_cr):
    """Redirect the lab's caches and set both floors. Called before any pool
    forks, so every worker inherits it."""
    import leaders
    d = S.DATA if floor_cr == ENGINE_FLOOR_CR else os.path.join(S.DATA, f"floor_{floor_cr:g}")
    os.makedirs(d, exist_ok=True)
    L.CAND_DIR = os.path.join(d, "fil_candidates")
    L.PICKS_FILE = os.path.join(d, "fil_picks.pkl")
    L.COVERAGE_DIR = os.path.join(d, "fil_coverage")
    leaders.MIN_TURNOVER_RS = float(floor_cr) * 1e7
    S.CANDIDATE_TURNOVER = min(3e7, float(floor_cr) * 1e7 * 0.75)
    return d


def run(floor_cr, procs):
    _point_at(floor_cr)
    L.prepare(procs)
    L.replay(procs)


def _picks(floor_cr):
    _point_at(floor_cr)
    with open(L.PICKS_FILE, "rb") as f:
        got = pickle.load(f)
    out = {}
    for tab, key in CHOSEN.items():
        name = next(n for n in got["sets"] if key in n.split("/"))
        out[tab] = (got["picks"].get(name) or {}).get(tab) or []
    return out


def measure(P, U10, Uf, floor_cr, tab, picks):
    hold, exit_pct = L.TABS[tab]
    df = S.run_list(P, picks, hold, exit_pct)
    col = {n: j for j, n in enumerate(P.C.columns)}
    row = {d: i for i, d in enumerate(P.C.index)}
    turn = P.turn60.values
    df["turnover"] = [turn[row[d], col[n]] for d, n in zip(df["date"], df["name"])]
    df["cost"] = [cost_pct(t) / 100.0 for t in df["turnover"]]
    (f0, f1), (s0, s1) = L.WINDOWS[tab]
    rec = {}
    for wname, (a, b) in (("first", (f0, f1)), ("second", (s0, s1)), ("all", ("1900-01-01", "2100-01-01"))):
        d = df[(df["date"] >= a) & (df["date"] <= b)]
        if not len(d):
            rec[wname] = {"picks": 0}
            continue
        base = L.window_record(P, U10, d, hold, a, b)
        own = L.window_record(P, Uf, d, hold, a, b)
        per_cost = d.groupby("date")["cost"].mean()
        mean_cost = float(per_cost.mean() * 100)
        thin = d[d["turnover"] < 10e7]
        rec[wname] = {
            "picks": int(len(d)), "list_dates": int(d["date"].nunique()),
            "under_10cr_pct": round(float((d["turnover"] < 10e7).mean() * 100), 1),
            "under_5cr_pct": round(float((d["turnover"] < 5e7).mean() * 100), 1),
            "up_pct": base["up_pct"], "avg_pct": base["avg_pct"], "median_pct": base["median_pct"],
            "worst_5pct": base["worst_5pct"], "exit_hit_pct": base["exit_hit_pct"],
            "avg_cost_pct": round(mean_cost, 2),
            "avg_net_pct": round(base["avg_pct"] - mean_cost, 2),
            "vs_10cr_avg_stock_pct": base["vs_avg_stock_pct"], "vs_10cr_avg_stock_t": base["vs_avg_stock_t"],
            "vs_10cr_avg_stock_net_pct": (None if base["vs_avg_stock_pct"] is None
                                          else round(base["vs_avg_stock_pct"] - mean_cost, 2)),
            "vs_own_pool_pct": own["vs_avg_stock_pct"], "vs_own_pool_t": own["vs_avg_stock_t"],
            "vs_own_pool_net_pct": (None if own["vs_avg_stock_pct"] is None
                                    else round(own["vs_avg_stock_pct"] - mean_cost, 2)),
            # The picks a lower floor let in, on their own: what they made
            # before and after their own costs.
            "thin_picks": int(len(thin)),
            "thin_avg_pct": round(float(thin["ret"].mean() * 100), 2) if len(thin) else None,
            "thin_avg_net_pct": (round(float((thin["ret"] - thin["cost"]).mean() * 100), 2)
                                 if len(thin) else None),
        }
    return rec


def compare(floors):
    P = S.Panel()
    U10 = P.universe(10)
    result = {"tiers_round_trip_pct": [{"from_cr": f / 1e7, "cost_pct": c} for f, c in TIERS],
              "chosen": CHOSEN, "windows": {t: L.WINDOWS[t] for t in CHOSEN}, "floors": {}}
    for f in floors:
        Uf = P.universe(f)
        picks = _picks(f)
        pool = Uf.sum(axis=1)
        dates = P.C.index[L._dates(P)]
        result["floors"][f"{f:g}"] = {
            "pool_median": int(pool.reindex(dates).median()),
            "pool_last": int(pool.iloc[-1]),
            "lists": {tab: measure(P, U10, Uf, f, tab, picks[tab]) for tab in CHOSEN},
        }
    result["generated"] = str(pd.Timestamp.today().date())
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=1, default=str)
    return result


# --------------------------------------------------------------------------
# The chart-setup lists (Technicals & Charts)
# --------------------------------------------------------------------------

SETUP_OUT = os.path.join(HERE, "liquidity-floor-setups.json")
SETUP_KEYS = ("breakout", "technical", "quick", "flow", "emerging")


def setups(floors, procs):
    """The five chart lists, replayed by ideas_study.setup_picks (the engine
    itself, every fifth session) at each floor, measured with each list's own
    hold and sell rule, against the average stock in the floor's own pool,
    after the tiered costs above."""
    import shutil
    import leaders
    root = S.DATA
    P = S.Panel()
    R = S.load_results(P)
    sectors_csv = os.path.join(root, "nse_industries.csv")
    if not os.path.exists(sectors_csv):
        shutil.copy(os.path.join(HERE, "..", "backend", "nse_industries.csv"), sectors_csv)
    S.SECTORS_CSV = sectors_csv
    sectors = S.load_sectors()
    U10 = P.universe(10)
    col = {n: j for j, n in enumerate(P.C.columns)}
    row = {d: i for i, d in enumerate(P.C.index)}
    turn = P.turn60.values
    result = {"tiers_round_trip_pct": [{"from_cr": f / 1e7, "cost_pct": c} for f, c in TIERS],
              "split": S.SPLIT, "sectors": len(sectors), "floors": {}}
    for f in floors:
        d = root if f == ENGINE_FLOOR_CR else os.path.join(root, f"floor_{f:g}")
        os.makedirs(d, exist_ok=True)
        S.DATA = d                                   # setup_picks caches here
        leaders.MIN_TURNOVER_RS = float(f) * 1e7
        S.CANDIDATE_TURNOVER = min(3e7, float(f) * 1e7 * 0.75)
        Uf = P.universe(f)
        Y, _m = S.young_universe(P, Uf, min_cr=f)
        picks = S.setup_picks(P, Y, sectors, procs=procs, R=R)
        lists = {}
        for key in SETUP_KEYS:
            spec = leaders.LISTS[key]
            hold, exit_pct = spec["hold_sessions"], spec["exit_pct"]
            sma5 = spec.get("sell_rule") == "sma5"
            trail = spec.get("trail_after") if spec.get("sell_rule") == "sma50" else None
            ran = S.run_setup(P, picks.get(key) or [], hold, exit_pct, above_sma5=sma5,
                              below_sma50_after=trail)
            if not len(ran):
                lists[key] = {"picks": 0}
                continue
            held = hold if not (sma5 or trail is not None) else max(1, int(round(float(ran["held"].mean()))))
            ran["turnover"] = [turn[row[a], col[n]] for a, n in zip(ran["date"], ran["name"])]
            ran["cost"] = [cost_pct(t) / 100.0 for t in ran["turnover"]]
            own = S.vs_average_stock(P, Uf, ran, held)
            base = S.vs_average_stock(P, U10, ran, held)
            halves = {"2017-21": ran[ran["date"] < S.SPLIT], "2022-26": ran[ran["date"] >= S.SPLIT], "all": ran}
            rec = {}
            for h, g in halves.items():
                if not len(g):
                    continue
                cost = float(g.groupby("date")["cost"].mean().mean() * 100)
                o = own if h == "all" else own["by_half"][h]
                b = base if h == "all" else base["by_half"][h]
                thin = g[g["turnover"] < 10e7]
                rec[h] = {
                    "picks": int(len(g)), "up_pct": round(float((g["ret"] > 0).mean() * 100), 1),
                    "avg_pct": round(float(g["ret"].mean() * 100), 2),
                    "median_pct": round(float(g["ret"].median() * 100), 2),
                    "under_10cr_pct": round(float((g["turnover"] < 10e7).mean() * 100), 1),
                    "avg_cost_pct": round(cost, 2),
                    "avg_net_pct": round(float(g["ret"].mean() * 100) - cost, 2),
                    "vs_10cr_avg_stock_net_pct": round(b["excess_pct"] - cost, 2), "vs_10cr_t": b["t"],
                    "vs_own_pool_net_pct": round(o["excess_pct"] - cost, 2), "vs_own_pool_t": o["t"],
                    "thin_picks": int(len(thin)),
                    "thin_avg_net_pct": (round(float((thin["ret"] - thin["cost"]).mean() * 100), 2)
                                         if len(thin) else None),
                }
            lists[key] = rec
        result["floors"][f"{f:g}"] = lists
    S.DATA = root
    result["generated"] = str(pd.Timestamp.today().date())
    with open(SETUP_OUT, "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=1, default=str)
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--floor", type=float)
    ap.add_argument("--compare", type=float, nargs="+")
    ap.add_argument("--setups", type=float, nargs="+")
    ap.add_argument("--procs", type=int, default=4)
    a = ap.parse_args()
    if a.floor:
        run(a.floor, a.procs)
    if a.setups:
        print(json.dumps(setups(a.setups, a.procs), indent=1, default=str))
    if a.compare:
        r = compare(a.compare)
        print(json.dumps(r, indent=1, default=str))


if __name__ == "__main__":
    main()
