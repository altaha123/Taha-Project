"""
The Spring lab: can a rule that mostly stays in cash make 10% in 20 sessions?

    IDEAS_DATA=/path python research/spring_lab.py --rows      # after ideas_study.build()
    IDEAS_DATA=/path python research/spring_lab.py --dev       # compare the candidates, to 2021 only
    IDEAS_DATA=/path python research/spring_lab.py --holdout   # the one chosen rule, 2022-2026

THE IDEA
Earlier studies here found that the size of a share's next move can be forecast but its
direction cannot (QUANT-DESK.md, QUANTUM.md), and that the exceptions clustered on market
rebounds. Every method so far had to hold shares all the time. This one trades only after
a market-wide washout, and then buys the shares that amplify the market.

THE PROTOCOL, WRITTEN BEFORE ANY RESULT WAS SEEN
1. Universe: ideas_study's company shares, delisted ones included, median turnover of at least
   Rs 10 crore a day, price Rs 20 or more, a year of history.
2. Breadth is the share of the universe above its own 20-day average. A washout is breadth at
   or under 10% or 20%. The entry signal is one of:
     now     the first close of the washout
     upday   the first close within 10 sessions after it when the average share rises 1.5% or more
     thrust  the first close within 10 sessions after it when breadth is back to 40% or more
3. Ten shares, equal money, by one of: amplifier (beta x volatility), fallen (worst 21 sessions),
   leader (momentum, closeness to the high, trend), strong amplifier (amplifier among the better
   half of leaders), any (the whole universe, the control: timing with no picking).
4. A second family: boosted trees that forecast the absolute 20-session return from share and
   market readings, refitted each January on finished windows, buying the top ten only when their
   mean forecast is 4%, 6% or 8% or more, and otherwise holding cash.
5. Signal at the close of t, bought at the open of t+1, sold at the close of t+20. One basket at a
   time. Costs 0.49% a round trip. A share locked at one price on t+1 stays cash.
6. Signals to November 2021 choose: the best average basket among rules with at least 8 baskets.
   That one rule is read on 2022-2026 once. 33 rules are tried.
7. The bars, on 2022-2026 after costs:
   MINIMUM  at least 90% of baskets end at +10% or more. This is what "10% minimum" means.
   AVERAGE  the average basket makes 10% or more.
   EDGE     it beats baskets picked the same way on random dates, p < 0.05.
2022-2026 has been read by earlier studies here, one of which suggested this idea, so it is a
check and not untouched evidence.

Changed before any result was seen: NSE's archive now refuses files before 2016, so choosing
uses signals from 2017 to November 2021, and the forecast family starts in 2018.
"""
import argparse
import json
import os
import warnings

import numpy as np
import pandas as pd

import ideas_study as S

warnings.filterwarnings("ignore")
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "spring-lab.json")
CACHE = os.path.join(S.DATA, "spring.pkl")
HOLD, N, COST = 20, 10, S.ROUND_TRIP_COST_PCT / 100
DEV_END, SPLIT = pd.Timestamp("2021-11-30"), pd.Timestamp("2022-01-01")
PICKS = ("amplifier", "fallen", "leader", "strong amplifier", "any")


def rows():
    P = S.Panel()
    U = P.universe(10)
    C, H, L, O = P.C, P.H, P.L, P.O
    R = C.pct_change(fill_method=None).clip(-.5, .5)
    m = R.where(U.shift(1, fill_value=False)).mean(axis=1).fillna(0)
    roll = lambda f, n: f.rolling(n, min_periods=int(n * .7))
    mm = roll(m, 126).mean()
    beta = (roll(R.mul(m, axis=0), 126).mean() - roll(R, 126).mean().mul(mm, axis=0)).div(roll(m, 126).var(), axis=0)
    rk = lambda f: f.where(U).rank(axis=1, pct=True)
    leader = (rk(P.mom_12_1 / P.vol_252) + rk(P.mom_6_1 / P.vol_252) + rk(P.near_high) + rk(P.trend_q)) / 4
    amp = (beta * P.vol_60).where(U)
    above = lambda n: ((C > roll(C, n).mean()) & U).sum(axis=1) / U.sum(axis=1).clip(lower=1)
    mkt = pd.DataFrame(dict(b20=above(20), b200=above(200), m1=m, m5=m.rolling(5).sum(), m21=m.rolling(21).sum(),
                            m63=m.rolling(63).sum(), mvol=m.rolling(21).std()))
    mkt["low10"] = mkt.b20.rolling(10).min()
    entry = O.shift(-1)
    locked = (H.shift(-1) == L.shift(-1)) | ~P.traded.shift(-1, fill_value=False)
    last = C.ffill()
    fwd = (last.shift(-HOLD) / entry - 1).where(U)
    fwd.iloc[-HOLD:] = np.nan
    touch = (H.shift(-HOLD).rolling(HOLD).max() / entry - 1).where(U)
    share = dict(leader=leader, beta=beta, vol=P.vol_60, ret5=P.ret_5, ret21=P.ret_21, high=P.near_high,
                 mom=P.mom_12_1, over200=C / P.sma200 - 1, size=np.log(P.turn60), shock=P.vol_shock,
                 maxday=roll(R, 21).max())
    pd.to_pickle(dict(U=U, amp=amp, fallen=(-P.ret_21).where(U), leader=leader, fwd=fwd, touch=touch,
                      locked=locked, mkt=mkt, n500=P.N500, share=share), CACHE)
    print(U.shape, U.index[0], U.index[-1], "median shares", U.sum(axis=1)[U.sum(axis=1) > 0].median())


def scores(D):
    return {"amplifier": D["amp"], "fallen": D["fallen"], "leader": D["leader"],
            "strong amplifier": D["amp"].where(D["leader"] >= .5), "any": None}


def basket(D, score, i):
    """Net return of one basket signalled at close i, with what its shares did."""
    f, lock, u = D["fwd"].values[i], D["locked"].values[i], D["U"].values[i]
    if score is None:
        ix = np.flatnonzero(u & ~lock & np.isfinite(f))
        n = len(ix)
    else:
        s = np.where(u, score.values[i], np.nan)
        ix = np.argsort(np.where(np.isfinite(s), -s, np.inf), kind="stable")[:N]
        ix, n = ix[np.isfinite(s[ix]) & ~lock[ix] & np.isfinite(f[ix])], N
    r = f[ix] - COST
    return dict(net=r.sum() / max(n, 1), shares=r, touch=D["touch"].values[i][ix])


def signals(D, level, how):
    b, m = D["mkt"].b20.values, D["mkt"].m1.values
    live = D["U"].sum(axis=1).values >= 50
    end, i, out = len(b) - HOLD, 0, []
    while i < end:
        if not (live[i] and b[i] <= level):
            i += 1
            continue
        hit = i if how == "now" else next((j for j in range(i + 1, min(i + 11, end))
                                           if (m[j] >= .015 if how == "upday" else b[j] >= .40)), None)
        if hit is None:
            i += 1                                   # still washed out: look again tomorrow
            continue
        out.append(hit)
        i = hit + HOLD
    return out


def forecast(D):
    """Absolute 20-session return, refitted each January on windows that had finished."""
    import lightgbm as lgb
    pos = np.arange(260, len(D["U"]), 5)
    u = D["U"].values
    where = [(i, j) for i in pos for j in np.flatnonzero(u[i])]
    ii, jj = map(np.array, zip(*where))
    def table(a, b):
        t = {k: v.values[a, b] for k, v in D["share"].items()}
        t.update({k: D["mkt"][k].values[a] for k in ("b20", "b200", "m5", "m21", "m63", "mvol", "low10")})
        return pd.DataFrame(t).astype("float32")
    X, y, dates = table(ii, jj), D["fwd"].values[ii, jj], D["U"].index
    pred = np.full(u.shape, np.nan, "float32")
    for yr in range(2018, 2027):
        cut = int(dates.searchsorted(pd.Timestamp(yr, 1, 1)))
        tr = (ii < cut - HOLD - 1) & np.isfinite(y)
        g = lgb.LGBMRegressor(n_estimators=200, learning_rate=.03, num_leaves=15, min_child_samples=1000, subsample=.7,
                              subsample_freq=1, colsample_bytree=.6, reg_lambda=20, verbose=-1, n_jobs=4, random_state=7
                              ).fit(X[tr], np.clip(y[tr], -.4, .6))
        a, b = np.nonzero(u & (dates.year == yr)[:, None])
        if len(a):
            pred[a, b] = g.predict(table(a, b))
    return pd.DataFrame(pred, index=dates, columns=D["U"].columns)


def chosen_days(pred, bar):
    p = np.sort(np.nan_to_num(pred.values, nan=-9), axis=1)[:, -N:].mean(axis=1)
    out, i = [], 0
    while i < len(p) - HOLD:
        if p[i] >= bar:
            out.append(i)
            i += HOLD
        else:
            i += 1
    return out


def rules(D):
    sc, out = scores(D), {}
    for level in (.10, .20):
        for how in ("now", "upday", "thrust"):
            days = signals(D, level, how)
            for k in PICKS:
                out[f"breadth {level:.0%}, {how}, {k}"] = (sc[k], days)
    pred = forecast(D)
    for bar in (.04, .06, .08):
        out[f"forecast {bar:.0%}"] = (pred, chosen_days(pred, bar))
    return out


def summary(D, score, days):
    if not days:
        return dict(baskets=0)
    b = [basket(D, score, i) for i in days]
    net = np.array([x["net"] for x in b])
    sh, tc = np.concatenate([x["shares"] for x in b]), np.concatenate([x["touch"] for x in b])
    n5 = D["n500"].values
    nif = np.array([n5[i + HOLD] / n5[i] - 1 for i in days])
    r = lambda x: round(100 * float(x), 1)
    return dict(baskets=len(net), average=r(net.mean()), median=r(np.median(net)), up=r((net > 0).mean()),
                at_10=r((net >= .10).mean()), worst=r(net.min()), best=r(net.max()), nifty500=r(np.nanmean(nif)) if np.isfinite(nif).any() else None,
                shares_touching_10=r((tc >= .10).mean()), shares_ending_10=r((sh >= .10).mean()), shares_up=r((sh > 0).mean()))


def dev():
    D = pd.read_pickle(CACHE)
    dates, res = D["U"].index, {}
    for k, (s, days) in rules(D).items():
        res[k] = summary(D, s, [i for i in days if dates[i] <= DEV_END])
    ok = {k: v for k, v in res.items() if v["baskets"] >= 8}
    best = max(ok, key=lambda k: ok[k]["average"])
    json.dump(dict(chosen=best, trials=len(res), dev=res), open(OUT, "w"), indent=1)
    print(pd.DataFrame(res).T.to_string())
    print("CHOSEN:", best)


def holdout():
    D, saved = pd.read_pickle(CACHE), json.load(open(OUT))
    dates = D["U"].index
    score, days = rules(D)[saved["chosen"]]
    days = [i for i in days if dates[i] >= SPLIT]
    s = summary(D, score, days)
    s["list"] = [dict(signal=str(dates[i].date()), net=round(100 * basket(D, score, i)["net"], 1)) for i in days]
    pool = np.arange(int(dates.searchsorted(SPLIT)), len(dates) - HOLD)
    if score is not None and "forecast" in saved["chosen"]:
        pool = pool[np.isfinite(score.values[pool]).any(axis=1)]
    every = np.array([basket(D, score, i)["net"] for i in pool])
    rng = np.random.default_rng(1)
    if days:
        draws = np.array([rng.choice(every, len(days), replace=False).mean() for _ in range(5000)])
        s["random_dates_average"] = round(100 * float(every.mean()), 2)
        s["p_against_random_dates"] = round(float((draws >= s["average"] / 100).mean()), 4)
    saved["holdout"] = s
    saved["verdict"] = dict(minimum=bool(days and s["at_10"] >= 90), average=bool(days and s["average"] >= 10),
                            edge=bool(days and s["p_against_random_dates"] < .05))
    json.dump(saved, open(OUT, "w"), indent=1)
    print(json.dumps({k: saved[k] for k in ("chosen", "holdout", "verdict")}, indent=1))


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    for k in ("rows", "dev", "holdout"):
        a.add_argument("--" + k, action="store_true")
    a = a.parse_args()
    if a.rows: rows()
    if a.dev: dev()
    if a.holdout: holdout()
