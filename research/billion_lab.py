"""
The Billion lab: search every combination, and find out what searching is worth.

    IDEAS_DATA=/path python research/billion_lab.py --rows     # after ideas_study.build()
    IDEAS_DATA=/path python research/billion_lab.py --search   # the real search, then the same on scrambled data
    IDEAS_DATA=/path python research/billion_lab.py --final    # the one winner, 2024-2026

THE PROTOCOL, WRITTEN BEFORE ANY RESULT WAS SEEN
1. Universe, costs and prices as in spring_lab.py: Rs 10 crore a day, delisted shares included,
   bought at the next open, sold at the close 20 sessions after the signal, 0.49% a round trip.
2. A rule is one to three conditions on the share (15 readings, each in the top or bottom 10, 20 or
   40% of the day's universe) and up to three on the market (8 readings, above or below their
   2017-20 quintile edges). It buys every share that qualifies, equal money, if there are 5 or more.
   Every such combination is tried on lists made each fifth session.
3. SEARCH on 2017-20: the average basket, for rules with at least 20 lists whose market conditions
   occur in at least 8 separate 20-session blocks.
4. CONFIRM on 2021-23: of the 100,000 best, those with at least 10 lists there. The winner has the
   highest lower-of-the-two averages.
5. FINAL on 2024-26, once, one basket at a time. The bars are spring_lab's:
   MINIMUM at least 90% of baskets at +10% or more; AVERAGE 10% or more; EDGE beats the same share
   conditions on random dates, p < 0.05.
6. LUCK: the search is repeated on scrambled data, returns shuffled among the shares of a day and
   the market conditions slid along the calendar. No rule there can work, so its best is what luck gives.
Windows that cross from one period into the next are dropped. 2022-26 was read by earlier studies.
"""
import argparse
import itertools
import json
import os
import time

import numpy as np
import pandas as pd

import ideas_study as S
import spring_lab as L

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "billion-lab.json")
CACHE = os.path.join(S.DATA, "billion.pkl")
WIN = os.path.join(S.DATA, "billion_top.pkl")
HOLD, STEP, COST, TOP = 20, 5, L.COST, 100_000
CUTS = (.10, .20, .40)
ERAS = dict(search=("2017-01-01", "2020-12-31"), confirm=("2021-01-01", "2023-12-31"), final=("2024-01-01", "2026-12-31"))


def rows():
    D, P = pd.read_pickle(L.CACHE), S.Panel()
    U, C = D["U"], P.C
    R = C.pct_change(fill_method=None).clip(-.5, .5)
    tr = (np.maximum(P.H, C.shift(1)) - np.minimum(P.L, C.shift(1))) / C.shift(1)
    turn = P.VAL.replace(0, np.nan)
    f = dict(D["share"], amp=D["amp"], ret63=C / C.shift(63) - 1, squeeze=tr.rolling(10).mean() / tr.rolling(60, min_periods=40).mean(),
             upvol=(turn * (R > 0)).rolling(21, min_periods=15).sum() / turn.rolling(21, min_periods=15).sum())
    names = list(f)
    ranks = np.stack([v.where(U).rank(axis=1, pct=True).values.astype("float32") for v in f.values()], axis=2)
    ok = U.values & ~D["locked"].values & np.isfinite(D["fwd"].values)
    pd.to_pickle(dict(ranks=ranks, ok=ok, fwd=D["fwd"].values - COST, names=names, dates=U.index,
                      mkt=D["mkt"][["b20", "b200", "m1", "m5", "m21", "m63", "mvol", "low10"]]), CACHE)
    print(ranks.shape, names)


def era(D, name, step=STEP):
    d, (a, b) = D["dates"], ERAS[name]
    lo, hi = d.searchsorted(pd.Timestamp(a)), min(d.searchsorted(pd.Timestamp(b), side="right"), len(d)) - HOLD - 1
    return np.arange(max(lo, 260), hi, step)


def conditions(D):
    return [(i, top, c) for i in range(len(D["names"])) for top in (True, False) for c in CUTS]


def share_rules(D):
    c = conditions(D)
    same = lambda t: len({c[k][0] for k in t}) == len(t)          # two cuts of one reading say one thing
    return c, [t for n in (1, 2, 3) for t in itertools.combinations(range(len(c)), n) if same(t)]


def baskets(D, idx, c, trip, rng=None):
    """Mean net return of every share rule on every list date. NaN where fewer than five qualify."""
    T3 = np.array([(t + (t[-1],) * 3)[:3] for t in trip])
    out = np.full((len(idx), len(trip)), np.nan, "float32")
    for r, i in enumerate(idx):
        k = np.flatnonzero(D["ok"][i])
        if len(k) < 50:
            continue
        y = D["fwd"][i, k].astype("float32")
        if rng is not None:
            y = rng.permutation(y)
        q = D["ranks"][i, k]
        M = np.stack([(q[:, f] > 1 - z) if top else (q[:, f] <= z) for f, top, z in c], axis=1).astype("float32")
        n3, s3 = np.empty((len(c),) * 3, "float32"), np.empty((len(c),) * 3, "float32")
        for a in range(len(c)):
            g = M[:, a] > 0
            n3[a] = M[g].T @ M[g]
            s3[a] = (M[g] * y[g, None]).T @ M[g]
        n, s = n3[T3[:, 0], T3[:, 1], T3[:, 2]], s3[T3[:, 0], T3[:, 1], T3[:, 2]]
        good = n >= 5
        out[r, good] = s[good] / n[good]
    return out


def gates(D, idx):
    """Up to three market conditions, with edges fixed on the search period."""
    base = D["mkt"].iloc[era(D, "search")]
    one = [(k, side, q, float(base[k].quantile(q))) for k in base for q in (.2, .4, .6, .8) for side in ("above", "below")]
    m = D["mkt"].iloc[idx]
    G1 = np.stack([(m[k] > e if side == "above" else m[k] <= e).values for k, side, q, e in one])
    combos = [()] + [t for n in (1, 2, 3) for t in itertools.combinations(range(len(one)), n)
                     if len({(one[k][0], one[k][1]) for k in t}) == n]
    G = np.ones((len(combos), len(idx)), bool)
    for j in range(3):
        has = np.array([len(t) > j for t in combos])
        G[has] &= G1[[t[j] for t in combos if len(t) > j]]
    return one, combos, G


def search(D, rng=None, sizes=(10**3, 10**5, 10**7)):
    c, trip = share_rules(D)
    a, b = era(D, "search"), era(D, "confirm")
    A, B = baskets(D, a, c, trip, rng), baskets(D, b, c, trip, rng)
    one, combos, GA = gates(D, a)
    _, _, GB = gates(D, b)
    if rng is not None:
        GA, GB = np.roll(GA, rng.integers(20, len(a) - 20), 1), np.roll(GB, rng.integers(20, len(b) - 20), 1)
    blocks = np.arange(len(a)) // (HOLD // STEP)
    spread = np.add.reduceat(GA, np.flatnonzero(np.diff(blocks, prepend=-1)), axis=1) > 0
    keep = np.flatnonzero((spread.sum(axis=1) >= 8) & (GA.sum(axis=1) >= 20))
    GA, GB = GA[keep].astype("float32"), GB[keep].astype("float32")
    best, tried, valid = [], len(combos) * len(trip), 0
    pick = np.random.default_rng(5)
    small = {n: (-9., None) for n in sizes}
    floor = -9.
    for s in range(0, len(trip), 4000):
        x = A[:, s:s + 4000]
        have = np.isfinite(x).astype("float32")
        n = GA @ have
        avg = (GA @ np.nan_to_num(x)) / np.maximum(n, 1)
        avg[n < 20] = -9
        valid += int((avg > -9).sum())
        for z in sizes:                                   # what a smaller search would have found
            h = pick.integers(0, avg.size, max(1, int(round(z * avg.size / (len(keep) * len(trip))))))
            v = avg.ravel()[h]; j = int(v.argmax())
            if v[j] > small[z][0]:
                small[z] = (float(v[j]), (int(h[j] // avg.shape[1]), s + int(h[j] % avg.shape[1])))
        g, t = np.nonzero(avg > floor) if floor > -9 else np.unravel_index(np.argpartition(avg.ravel(), -TOP)[-TOP:], avg.shape)
        best.append(np.column_stack([avg[g, t], g, t + s]))
        if sum(map(len, best)) > 4 * TOP or floor == -9:
            z = np.concatenate(best); z = z[np.argpartition(z[:, 0], -TOP)[-TOP:]] if len(z) > TOP else z
            best, floor = [z], float(z[:, 0].min())
    z = np.concatenate(best); z = z[np.argsort(-z[:, 0], kind="stable")][:TOP]
    def confirm(g, t):
        x = B[GB[g] > 0, t]; x = x[np.isfinite(x)]
        return (float(x.mean()), len(x)) if len(x) else (np.nan, 0)
    later = np.array([confirm(int(g), int(t)) for _, g, t in z])
    enough = later[:, 1] >= 10
    low = np.where(enough, np.minimum(z[:, 0], later[:, 0]), -9)
    w = int(low.argmax())
    p = lambda v: round(100 * float(v), 2)
    name = lambda g, t: dict(share=[f"{D['names'][c[k][0]]} {'top' if c[k][1] else 'bottom'} {c[k][2]:.0%}" for k in trip[int(t)]],
                             market=[f"{one[k][0]} {one[k][1]} {one[k][3]:.3f}" for k in combos[keep[int(g)]]])
    curve = [dict(rules=n, found=p(v), later=p(confirm(*gt)[0]), later_lists=confirm(*gt)[1]) for n, (v, gt) in small.items() if gt]
    curve.append(dict(rules=tried, found=p(z[0, 0]), later=p(later[0, 0]), later_lists=int(later[0, 1])))
    res = dict(tried=tried, measurable=valid, best_found=p(z[0, 0]), best_found_rule=name(z[0, 1], z[0, 2]),
               top_1000=dict(found=p(z[:1000, 0].mean()), later=p(np.nanmean(later[:1000, 0]))),
               top_100000=dict(found=p(z[:, 0].mean()), later=p(np.nanmean(later[:, 0]))),
               any_share=dict(search=p(D["fwd"][a][D["ok"][a]].mean()), confirm=p(D["fwd"][b][D["ok"][b]].mean())),
               by_size=curve, winner=dict(name(z[w, 1], z[w, 2]), search=p(z[w, 0]), confirm=p(later[w, 0]), confirm_lists=int(later[w, 1])))
    return res, dict(trip=trip[int(z[w, 2])], gate=combos[keep[int(z[w, 1])]])


def main_search():
    D, t0 = pd.read_pickle(CACHE), time.time()
    real, win = search(D)
    pd.to_pickle(win, WIN)
    print(json.dumps(real, indent=1), round(time.time() - t0), "s", flush=True)
    luck = []
    for k in range(5):
        r, _ = search(D, np.random.default_rng(100 + k))
        luck.append(dict(best_found=r["best_found"], top_1000=r["top_1000"], winner_search=r["winner"]["search"], winner_confirm=r["winner"]["confirm"]))
        print("scrambled", luck[-1], round(time.time() - t0), "s", flush=True)
    json.dump(dict(real=real, scrambled=luck), open(OUT, "w"), indent=1)


def final():
    D, w, saved = pd.read_pickle(CACHE), pd.read_pickle(WIN), json.load(open(OUT))
    c, _ = share_rules(D)
    idx = era(D, "final", 1)
    one, combos, G = gates(D, idx)
    x, g = baskets(D, idx, c, [w["trip"]])[:, 0], G[combos.index(w["gate"])]
    take, i = [], 0
    while i < len(idx):
        if g[i] and np.isfinite(x[i]):
            take.append(i); i += HOLD
        else:
            i += 1
    r, pool = x[take], x[np.isfinite(x)]
    rng = np.random.default_rng(1)
    p = float((np.array([rng.choice(pool, len(r)).mean() for _ in range(5000)]) >= r.mean()).mean()) if len(r) else None
    q = lambda v: round(100 * float(v), 1)
    saved["final"] = dict(baskets=len(r), **(dict(average=q(r.mean()), up=q((r > 0).mean()), at_10=q((r >= .10).mean()), worst=q(r.min()),
                          best=q(r.max()), p_against_random_dates=p, list=[dict(signal=str(D["dates"][idx[k]].date()), net=q(x[k])) for k in take]) if len(r) else {}))
    saved["verdict"] = dict(minimum=bool(len(r) and (r >= .10).mean() >= .9), average=bool(len(r) and r.mean() >= .10), edge=bool(len(r) and p < .05))
    json.dump(saved, open(OUT, "w"), indent=1)
    print(json.dumps(dict(winner=saved["real"]["winner"], final=saved["final"], verdict=saved["verdict"]), indent=1))


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    for k in ("rows", "search", "final"):
        a.add_argument("--" + k, action="store_true")
    a = a.parse_args()
    if a.rows: rows()
    if a.search: main_search()
    if a.final: final()
