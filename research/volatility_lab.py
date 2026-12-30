"""
The Volatility lab: which shares make a 10% up-move inside 20 sessions?

    IDEAS_DATA=/path python research/volatility_lab.py --rows      # after spring_lab.py --rows
    IDEAS_DATA=/path python research/volatility_lab.py --dev       # choose the law, to November 2021
    IDEAS_DATA=/path python research/volatility_lab.py --holdout   # the one law, 2022-2026

THE LAW. A share has not one volatility but many, and they disagree. Escape is how many times over its own
upward energy covers the distance to +10%, bent by those disagreements:

    ESCAPE = UP x sqrt(20) / ln(1.10)  x  TILT^a x COIL^b x NIGHT^c x ALONE^d x CHOP^e

  UP     size of up days only, the geometric mean over four clocks: 5, 21, 63 and 252 sessions
  TILT   size of up days over size of down days, over the same four clocks
  COIL   the year's volatility over the last ten days': a spring pressed below its usual length
  NIGHT  volatility between close and open over volatility between open and close
  ALONE  volatility left after the market's part is removed, over the whole
  CHOP   average daily range over close-to-close volatility: movement that has gone nowhere yet
Each power a to e is -1, 0 or 1: 243 laws. The parts are standard; this law is made up for this study.

THE PROTOCOL, WRITTEN BEFORE ANY RESULT WAS SEEN
1. Universe, prices and costs as in spring_lab.py. Ten shares every fifth session, bought at the next open.
2. A HIT is a share whose high reaches +10% within 20 sessions. A CLEAN hit gets there before its low has
   been 10% down; a day that does both counts as the fall.
3. The law with the most clean hits to November 2021 is chosen and read once on 2022-2026.
4. MONEY is each share sold at +10% when it gets there, otherwise at the close of the 20th session, after 0.49%.
5. The bars on 2022-2026:
     SURE     90% of its shares hit
     HALF     50% of its shares hit
     BETTER   more clean hits than ranking by plain volatility (average daily range), t > 2
     MONEY    the average trade makes money and beats the average share traded the same way, t > 2
6. Also reported for the chosen law: its hits on Spring's washout signals (SPRING.md).
"""
import argparse
import itertools
import json
import os
import pickle

import numpy as np
import pandas as pd

import ideas_study as S
import spring_lab as L

HERE = os.path.dirname(os.path.abspath(__file__))
OUT, CACHE = os.path.join(HERE, "volatility-lab.json"), os.path.join(S.DATA, "volatility.pkl")
PARTS, HOLD, STEP, N, GOAL = ("tilt", "coil", "night", "alone", "chop"), 20, 5, 10, .10
LAWS = list(itertools.product((-1, 0, 1), repeat=len(PARTS)))


def rows():
    D, p = pd.read_pickle(L.CACHE), pickle.load(open(os.path.join(S.DATA, "panel.pkl"), "rb"))
    U, dates = D["U"].values, D["U"].index
    raw = p["close"].astype("float64")
    C = raw.ffill(limit=10)
    O, H, Lo = (p[k].astype("float64").fillna(C) for k in ("open", "high", "low"))
    R = C.pct_change(fill_method=None).clip(-.5, .5)
    size = lambda f, n: np.sqrt((f ** 2).rolling(n, min_periods=max(3, int(n * .7))).mean()).clip(lower=1e-4)
    clocks = (5, 21, 63, 252)
    up = sum(np.log(size(R.clip(lower=0), n)) for n in clocks) / 4
    down = sum(np.log(size(R.clip(upper=0), n)) for n in clocks) / 4
    night, dayt = size((O / C.shift(1) - 1).clip(-.5, .5), 63), size((C / O - 1).clip(-.5, .5), 63)
    beta, m = D["share"]["beta"], D["mkt"].m1
    rest = R - beta.shift(1).mul(m, axis=0)
    tr = (np.maximum(H, C.shift(1)) - np.minimum(Lo, C.shift(1))) / C.shift(1)
    atr = tr.rolling(21, min_periods=15).mean()
    part = dict(up=up, tilt=up - down, coil=np.log(size(R, 252) / size(R, 10)), night=np.log(night / dayt),
                alone=np.log(size(rest, 126) / size(R, 126)), chop=np.log(atr / size(R, 21)), atr=atr)
    o, h, l, c, can = O.values, H.values, Lo.values, raw.ffill().values, ~D["locked"].values
    b20, out = D["mkt"].b20.values, []
    every = set(range(273, len(c) - HOLD - 1, STEP)) | set(L.signals(D, .20, "now"))
    for i in sorted(every):
        k = np.flatnonzero(U[i] & can[i] & (o[min(i + 1, len(o) - 1)] > 0))
        if len(k) < 50 or i + HOLD >= len(c):
            continue
        e, w = o[i + 1, k], slice(i + 1, i + 1 + HOLD)
        u, d = h[w][:, k] >= e * (1 + GOAL), l[w][:, k] <= e * (1 - GOAL)
        first = lambda x: np.where(x.any(axis=0), x.argmax(axis=0), 99)
        fu, fd, end = first(u), first(d), c[i + HOLD, k] / e - 1
        day = pd.DataFrame({q: v.values[i, k] for q, v in part.items()})
        day.insert(0, "i", i); day["date"] = dates[i]; day["listed"] = (i - 273) % STEP == 0
        day["hit"], day["fell"], day["clean"] = fu < 99, fd < 99, (fu < 99) & (fu < fd)
        day["money"], day["when"] = np.where(fu < 99, GOAL, end) - L.COST, np.where(fu < 99, fu + 1, np.nan)
        out.append(day)
    df = pd.concat(out, ignore_index=True).dropna(subset=["up", *PARTS, "atr"])
    df.to_pickle(CACHE)
    print(df.shape, df.date.min(), df.date.max(), df[["hit", "clean", "fell"]].mean().round(3).to_dict())


def lists(d, x):
    """The ten highest of every list, averaged."""
    t = d.assign(x=np.asarray(x)).sort_values(["i", "x"], ascending=[True, False], kind="stable").groupby("i").head(N)
    return t.groupby("i")[["hit", "clean", "fell", "money", "when"]].mean()


def law(d, powers):
    return d["up"] + sum(a * d[k] for a, k in zip(powers, PARTS))


def show(t, any_):
    r, nw = lambda v: round(100 * float(v), 1), lambda v: round(float(S.newey_west_t(np.asarray(v, float), 4)), 2) if len(v) > 9 else None
    return dict(lists=len(t), hit=r(t.hit.mean()), clean=r(t.clean.mean()), fell_10=r(t.fell.mean()), money=round(100 * float(t.money.mean()), 2),
                money_lead_t=nw(t.money - any_.money), lists_all_ten=r((t.hit >= .999).mean()), lists_over_half=r((t.hit >= .5).mean()))


def split(which):
    d = pd.read_pickle(CACHE)
    return d[(d.date >= "2017-01-01") & (d.date <= L.DEV_END)] if which == "dev" else d[d.date >= L.SPLIT]


def dev():
    a = split("dev"); d = a[a.listed]
    any_ = d.groupby("i")[["hit", "clean", "fell", "money"]].mean()
    score = {p: lists(d, law(d, p)).clean.mean() for p in LAWS}
    best = max(score, key=score.get)
    res = dict(chosen=dict(zip(PARTS, best)), laws=len(LAWS), dev=dict(chosen=show(lists(d, law(d, best)), any_), up_alone=show(lists(d, d["up"]), any_),
               plain_volatility=show(lists(d, d["atr"]), any_), any_share=show(any_, any_)))
    json.dump(res, open(OUT, "w"), indent=1)
    print(res["chosen"]); print(pd.DataFrame(res["dev"]).T.to_string())


def holdout():
    res = json.load(open(OUT)); p = tuple(res["chosen"].values())
    a = split("late"); d = a[a.listed]
    any_ = d.groupby("i")[["hit", "clean", "fell", "money"]].mean()
    mine, plain = lists(d, law(d, p)), lists(d, d["atr"])
    h = res["holdout"] = dict(chosen=show(mine, any_), plain_volatility=show(plain, any_), any_share=show(any_, any_))
    h["better_t"] = round(float(S.newey_west_t((mine.clean - plain.clean).values, 4)), 2)
    c = h["chosen"]
    res["verdict"] = dict(sure=c["hit"] >= 90, half=c["hit"] >= 50, better=h["better_t"] > 2, money=c["money"] > 0 and (c["money_lead_t"] or 0) > 2)
    D = pd.read_pickle(L.CACHE)
    res["at_washouts"] = {}
    for name, x in (("2017-21", split("dev")), ("2022-26", a)):
        x = x[x.i.isin(L.signals(D, .20, "now"))]
        g = x.groupby("i")[["hit", "clean", "fell", "money"]].mean()
        res["at_washouts"][name] = dict(chosen=show(lists(x, law(x, p)), g), any_share=show(g, g))
    # Plain volatility in fifths: the chance up and the chance down.
    q = d.groupby("i")["atr"].rank(pct=True)
    res["by_volatility"] = [dict(fifth=k + 1, daily_range=round(100 * float(g.atr.median()), 1), up_10=round(100 * float(g.hit.mean()), 1), down_10=round(100 * float(g.fell.mean()), 1),
                                 money=round(100 * float(g.money.mean()), 2)) for k, g in d.groupby(pd.cut(q, 5, labels=False))]
    json.dump(res, open(OUT, "w"), indent=1)
    print(res["chosen"], json.dumps(res["verdict"]), "better_t", h["better_t"])
    print(pd.DataFrame({k: v for k, v in h.items() if isinstance(v, dict)}).T.to_string())
    for k, v in res["at_washouts"].items(): print(k); print(pd.DataFrame(v).T.to_string())
    print(pd.DataFrame(res["by_volatility"]).to_string())


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    for k in ("rows", "dev", "holdout"):
        a.add_argument("--" + k, action="store_true")
    a = a.parse_args()
    if a.rows: rows()
    if a.dev: dev()
    if a.holdout: holdout()
