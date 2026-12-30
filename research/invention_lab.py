"""
The Invention lab: four measures made up for this study, and whether they know anything.

    IDEAS_DATA=/path python research/invention_lab.py --rows      # after spring_lab.py --rows
    IDEAS_DATA=/path python research/invention_lab.py --dev       # signs and the choice, to November 2021
    IDEAS_DATA=/path python research/invention_lab.py --holdout   # the one chosen, 2022-2026

THE MEASURES. z is a share's daily return less the average share's, over its own 60-session volatility.
  DEBT  Shares pass moves to one another a little late. P[i,j] is how far i's last five sessions go with
        j's next one, over 250 sessions. Only the one-way part is kept, F = P - P', so that two shares
        that merely move together, and a share's own momentum, cancel exactly. What j is owed is the sum
        over i of F[i,j] x (i's last five sessions).
  LOOP  Draw 60 sessions as a path: across, the sum of z; up, the sum of log turnover less its mean.
        The signed area swept, half the sum of (x dy - y dx), is zero if price and volume move in step
        and changes sign with which of them goes first.
  FLIP  Holders are followed by the price they paid: each day a part of them, that day's turnover over
        its 250-session sum, sells to new ones at that day's price. Flip is the part whose paper loss
        became a profit over the last ten sessions, less the part that went the other way.
  ROAD  Shares are cars on a road, placed by 12-month momentum. Speed is the change of place in 21
        sessions. Road is the mean speed of the 20 cars just ahead less that of the 20 just behind:
        above zero, the road ahead is opening.
The pieces are old (covariance, area, a queue, ranks); the combinations are, as far as I know, new.

THE PROTOCOL, WRITTEN BEFORE ANY RESULT WAS SEEN
1. Universe, prices and costs as in spring_lab.py. Lists every fifth session, bought at the next open,
   sold at the close 20 sessions after the signal, ten shares, 0.49%.
2. Theory does not fix the signs, so each measure takes the sign of its mean rank correlation with the
   next 20 sessions in 2017 to November 2021.
3. Six candidates: the four, TENSION (their mean rank), and TENSION with the known leader score, half each.
4. The best average list to November 2021 is read once on 2022-2026. The bars there, after costs:
     MINIMUM  at least 90% of lists end at +10% or more
     AVERAGE  the average list makes 10% or more
     EDGE     it beats the average share with t > 2 (Newey-West)
     NEW      its rank correlation with the next 20 sessions, after removing leader, volatility, 5- and
              21-session return, size and beta, has t > 2. This asks if the invention knows something
              the old measures do not.
2022-2026 has been read many times by other studies here. These measures have not been tried on it.
"""
import argparse
import json
import os
import pickle

import numpy as np
import pandas as pd

import ideas_study as S
import spring_lab as L

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "invention-lab.json")
CACHE = os.path.join(S.DATA, "invention.pkl")
FOUR, STEP, N, HOLD = ("debt", "loop", "flip", "road"), 5, 10, 20
KNOWN = ("leader", "vol", "ret5", "ret21", "size", "beta")
rank = lambda x: pd.Series(x).rank(pct=True).values


def debt(z):
    """z: 250 sessions by shares, no gaps."""
    five = np.cumsum(np.vstack([np.zeros((1, z.shape[1])), z]), axis=0)
    five = five[5:] - five[:-5]                       # five[k]: sessions k..k+4
    P = five[:-1].T @ z[5:] / len(z)
    return (P - P.T).T @ five[-1]


def loop(z, lv):
    x, y = np.cumsum(z, axis=0), np.cumsum(lv - lv.mean(axis=0), axis=0)
    return .5 * (x[:-1] * np.diff(y, axis=0) - y[:-1] * np.diff(x, axis=0)).sum(axis=0) / len(z) ** 2


def flip(c, value, back=10):
    """c, value: 250 sessions by shares."""
    share = value / value.sum(axis=0)
    stay = np.cumprod((1 - share)[::-1], axis=0)[::-1]        # part of day s's buyers still there, sales on s included
    held = share * np.vstack([stay[1:], np.ones((1, c.shape[1]))])
    held /= held.sum(axis=0)
    old = held[:-back]
    now, then, paid = c[-1], c[-1 - back], c[:-back]
    return (old * ((paid > then) & (paid <= now))).sum(axis=0) - (old * ((paid <= then) & (paid > now))).sum(axis=0)


def road(place, before, k=20):
    o = np.argsort(place, kind="stable")
    v = (place - before)[o]
    s = np.concatenate([[0.], np.cumsum(v)])
    i, n = np.arange(len(o)), len(o)
    mean = lambda a, b: (s[b] - s[a]) / np.maximum(b - a, 1)
    out = np.empty(n)
    out[o] = mean(i + 1, np.minimum(i + 1 + k, n)) * (i < n - 1) - mean(np.maximum(i - k, 0), i)
    return out


def rows():
    D = pd.read_pickle(L.CACHE)
    p = pickle.load(open(os.path.join(S.DATA, "panel.pkl"), "rb"))
    C = p["close"].astype("float64").ffill(limit=10)
    val = p["value"].astype("float64").fillna(0).values
    R = C.pct_change(fill_method=None).clip(-.5, .5)
    m = D["mkt"].m1
    e = R.sub(m, axis=0)
    z = (e / R.rolling(60, min_periods=40).std().shift(1)).clip(-5, 5).fillna(0).values
    c, U, mom = C.values, D["U"].values, D["share"]["mom"].values
    ok = U & ~D["locked"].values
    lv = np.log(np.maximum(val, 1e5))
    out = []
    for i in range(273, len(c), STEP):
        k = np.flatnonzero(U[i])
        if len(k) < 50:
            continue
        w = slice(i - 249, i + 1)
        prev = mom[i - 21, k]
        day = pd.DataFrame(dict(i=i, date=C.index[i], j=k, debt=debt(z[w][:, k]), loop=loop(z[i - 59:i + 1][:, k], lv[i - 59:i + 1][:, k]),
                                flip=flip(pd.DataFrame(c[w][:, k]).bfill().values, val[w][:, k]),
                                road=road(rank(mom[i, k]), np.where(np.isfinite(prev), rank(prev), .5))))
        for q in KNOWN:
            day[q] = rank(D["share"][q].values[i, k])
        day["fwd"], day["can"] = D["fwd"].values[i, k], ok[i, k]
        out.append(day)
    df = pd.concat(out, ignore_index=True)
    df.to_pickle(CACHE)
    print(df.shape, df.date.min(), df.date.max(), df[list(FOUR)].isna().mean().to_dict())


def ic(d, x, clean=False):
    """Rank correlation with what followed, list by list."""
    out = []
    for _, g in d.assign(x=x).dropna(subset=["fwd", "x"]).groupby("i"):
        a, b = rank(g.x), rank(g.fwd)
        if clean:
            K = np.column_stack([np.ones(len(g)), g[list(KNOWN)].fillna(.5).values])
            a = a - K @ np.linalg.lstsq(K, a, rcond=None)[0]
        out.append(np.corrcoef(a, b)[0, 1])
    return np.array(out)


def table(d, x):
    lists = []
    for i, g in d.assign(x=x).dropna(subset=["fwd", "x"]).groupby("i"):
        t = g.sort_values(["x", "j"], ascending=[False, True]).head(N)
        lists.append((i, ((t.fwd - L.COST) * t.can).sum() / N, (g.fwd[g.can] - L.COST).mean()))
    t = np.array(lists)
    net, avg, a, b = t[:, 1], t[:, 2], ic(d, x), ic(d, x, True)
    r, nw = lambda v: round(100 * float(v), 2), lambda v: round(float(S.newey_west_t(v, 4)), 2)
    return dict(lists=len(t), average=r(net.mean()), any_share=r(avg.mean()), lead_t=nw(net - avg), up=r((net > 0).mean()),
                at_10=r((net >= .10).mean()), worst=r(net.min()), ic=round(float(a.mean()), 4), ic_t=nw(a), new_ic=round(float(b.mean()), 4), new_t=nw(b))


def candidates(d, sign):
    g = d.groupby("i")
    r = {k: g[k].rank(pct=True) if sign[k] > 0 else 1 - g[k].rank(pct=True) for k in FOUR}
    r["tension"] = sum(r[k] for k in FOUR) / 4
    r["tension + leader"] = (g["leader"].rank(pct=True) + r["tension"].groupby(d["i"]).rank(pct=True)) / 2
    return r


def dev():
    d = pd.read_pickle(CACHE)
    d = d[(d.date >= "2017-01-01") & (d.date <= L.DEV_END)]
    raw = {k: float(ic(d, d[k]).mean()) for k in FOUR}
    sign = {k: 1 if v >= 0 else -1 for k, v in raw.items()}
    res = {k: table(d, x) for k, x in candidates(d, sign).items()}
    res["(leader alone, known)"] = table(d, d["leader"])
    best = max((k for k in res if k[0] != "("), key=lambda k: res[k]["average"])
    json.dump(dict(chosen=best, sign=sign, dev=res), open(OUT, "w"), indent=1)
    print(sign); print(pd.DataFrame(res).T.to_string()); print("CHOSEN:", best)


def holdout():
    saved, d = json.load(open(OUT)), pd.read_pickle(CACHE)
    d = d[(d.date >= L.SPLIT) & d.fwd.notna()]
    r = candidates(d, saved["sign"])
    h = saved["holdout"] = table(d, r[saved["chosen"]])
    saved["verdict"] = dict(minimum=h["at_10"] >= 90, average=h["average"] >= 10, edge=h["lead_t"] > 2, new=h["new_t"] > 2)
    saved["after_the_fact"] = {k: table(d, x) for k, x in r.items() if k != saved["chosen"]}
    saved["after_the_fact"]["(leader alone, known)"] = table(d, d["leader"])
    json.dump(saved, open(OUT, "w"), indent=1)
    print(json.dumps(dict(chosen=saved["chosen"], holdout=h, verdict=saved["verdict"]), indent=1))
    print(pd.DataFrame(saved["after_the_fact"]).T.to_string())


def check():
    """Each measure on a case whose answer is known."""
    rng, owed = np.random.default_rng(0), []
    for _ in range(40):                               # one sample is noisy, the average is not
        z = rng.normal(size=(250, 40)); z[1:, 1] += .8 * z[:-1, 0]; z[-5:, 0] = 2.
        owed.append(debt(z))
    a = np.mean(owed, axis=0); assert a.argmax() == 1 and 6 < a[1] < 10 and np.abs(np.delete(a, [0, 1])).max() < 3
    same = rng.normal(size=(250, 1)).repeat(2, axis=1); assert np.allclose(debt(same), 0)
    t = np.arange(60) / 60 * 2 * np.pi
    x, y = np.sin(t), np.sin(t - 1)                 # y follows x
    one = loop(np.diff(x, prepend=0)[:, None], np.diff(y, prepend=0)[:, None]); two = loop(np.diff(y, prepend=0)[:, None], np.diff(x, prepend=0)[:, None])
    assert one * two < 0
    c = np.full((250, 1), 100.); c[-11:-1] = 90; c[-1] = 101
    assert flip(c, np.ones((250, 1)))[0] > .85 and flip(np.full((250, 1), 5.), np.ones((250, 1)))[0] == 0
    place = np.arange(100) / 100.; before = place.copy(); before[60:] -= .1
    r = road(place, before); assert r[59] == r.max() and abs(r[10]) < 1e-9
    print("the four measures do what they say")


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    for k in ("check", "rows", "dev", "holdout"):
        a.add_argument("--" + k, action="store_true")
    a = a.parse_args()
    if a.check: check()
    if a.rows: rows()
    if a.dev: dev()
    if a.holdout: holdout()
