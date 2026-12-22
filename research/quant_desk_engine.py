"""
The self-learning engine: does better portfolio mathematics rescue the signals?

    IDEAS_DATA=/path python research/quant_desk_engine.py     # after quant_desk_lab.py --features --train

DECLARED BEFORE THE RUN. Eighty versions: five scores x 10 or 25 shares x keep-while-good
or replace-all x equal or inverse-volatility weights x full or volatility-scaled exposure.
The best Sharpe on 2016-21 is the one read on 2022-26. The bar is the lab's EDGE test:
ahead of the average share with t > 2, and ahead of the Nifty 500.

Two scores teach themselves, with no yearly refit, from windows already finished:
  adaptive  each of 32 signals weighted by its own rank correlation over the last two years
            (mean over spread, so an erratic signal counts for little)
  hedge     multiplicative weights (Freund-Schapire) over the signals: losers fade, winners grow

Differences from the lab: 0.49% is charged on the part of the basket that changes, not on
all of it, and the average share is charged nothing. Cash earns nothing.
"""
import itertools
import json
import os

import numpy as np
import pandas as pd

import ideas_study as S
import quant_desk_lab as Q

OUT = os.path.join(Q.HERE, "quant-desk-engine.json")
LAG = 5                       # lists are 5 sessions apart and a window needs 21: five lists back is finished
SCORES = ["leader", "ridge", "blend", "adaptive", "hedge"]


def learn(rows, scored):
    skip = {"date", "i", "name", "fwd", "locked", "touch", "dip", "first", "n500", *Q.MARKET}
    keys = [k for k in rows if k not in skip]
    X = rows[keys].groupby(rows["date"]).rank(pct=True).fillna(.5) - .5
    y = rows.groupby("date")["fwd"].rank(pct=True) - .5
    num = X.mul(y, axis=0).groupby(rows["date"]).mean()
    ic = num.div(np.sqrt((X ** 2).groupby(rows["date"]).mean().mul((y ** 2).groupby(rows["date"]).mean(), axis=0)) + 1e-9)
    known = ic.shift(LAG)                                   # finished windows only
    w = known.rolling(100, min_periods=50).mean() / (known.rolling(100, min_periods=50).std() + .02)
    signed = pd.concat([known, -known.rename(columns=lambda c: "-" + c)], axis=1).fillna(0)
    h = np.exp(2 * signed.ewm(halflife=100).mean() * 100)
    h = h.div(h.sum(axis=1), axis=0)
    h = h[keys] - h[["-" + k for k in keys]].values
    for name, W in (("adaptive", w), ("hedge", h)):
        rows[name] = (X.values * W.reindex(rows["date"]).fillna(0).values).sum(axis=1)
    return scored.merge(rows[["date", "name", "adaptive", "hedge"]], on=["date", "name"])


def run(days, col, n, keep, inv, scale):
    out = []
    for k in range(4):                                      # four schedules, each every 20 sessions
        held = pd.Series(dtype=float)
        for day in days[k::4]:
            order = day.sort_values([col, "name"], ascending=[False, True])
            rank = pd.Series(np.arange(len(order)), order["name"].values)
            stay = [s for s in held.index if keep and rank.get(s, 1e9) < 3 * n][:n]
            fresh = order[~order["locked"] & ~order["name"].isin(stay)]["name"].tolist()
            names = stay + fresh[:n - len(stay)]
            d = day.set_index("name").loc[names]
            w = 1 / d["vol_60"].fillna(d["vol_60"].median()) if inv else pd.Series(1.0, names)
            w = w / w.sum()
            if scale:
                w = w * min(1, .15 / (day["mkt_vol"].iloc[0] * np.sqrt(252)))
            moved = w.sub(held, fill_value=0).abs().sum() / 2
            out.append((day["date"].iloc[0], k, (w * d["fwd"]).sum() - moved * S.ROUND_TRIP_COST_PCT / 100,
                        day["fwd"].mean(), day["n500"].iloc[0], moved))
            held = w
    return pd.DataFrame(out, columns=["date", "k", "net", "avg", "n500", "moved"]).sort_values("date")


def score(t):
    p = [g for _, g in t.groupby("k")]
    c = lambda x: round(100 * float(np.mean([(1 + g[x]).prod() ** (12.6 / len(g)) - 1 for g in p])), 1)
    fall = min(((1 + g.net).cumprod() / (1 + g.net).cumprod().cummax().clip(lower=1) - 1).min() for g in p)
    return dict(month=round(100 * t.net.mean(), 2), year=c("net"), nifty500_year=c("n500"), average_share_year=c("avg"),
                sharpe=round(t.net.mean() / t.net.std() * 12.6 ** .5, 2),
                nifty500_sharpe=round(t.n500.mean() / t.n500.std() * 12.6 ** .5, 2), worst_fall=round(100 * fall, 1),
                months_up=round(100 * (t.net > 0).mean(), 1), months_over_10=round(100 * (t.net >= .1).mean(), 1),
                replaced=round(100 * t.moved.mean()), nifty500_month=round(100 * t.n500.mean(), 2),
                t_vs_average=round(float(S.newey_west_t((t.net - t.avg).values, 5)), 2),
                t_vs_nifty500=round(float(S.newey_west_t((t.net - t.n500).values, 5)), 2))


def main():
    df = learn(pd.read_pickle(Q.ROWS), pd.read_pickle(Q.SCORED))
    df = df[df["fwd"].notna()]
    early = [g for _, g in df[df["date"] < pd.Timestamp(Q.SPLIT) - pd.Timedelta(days=35)].groupby("date")]
    late = [g for _, g in df[df["date"] >= Q.SPLIT].groupby("date")]
    specs = list(itertools.product(SCORES, (10, 25), (False, True), (False, True), (False, True)))
    dev = {s: score(run(early, *s)) for s in specs}
    best = max(dev, key=lambda s: dev[s]["sharpe"])
    t = run(late, *best)
    res = score(t)
    after = {s: score(run(late, *s)) for s in specs}
    label = lambda s: f"{s[0]} | {s[1]} | {'keep' if s[2] else 'replace'} | {'inverse vol' if s[3] else 'equal'} | {'scaled' if s[4] else 'full'}"
    res["by_year"] = {int(y): [round(100 * g[c].mean(), 2) for c in ("net", "avg", "n500")] for y, g in t.groupby(t.date.dt.year)}
    ok = res["t_vs_average"] > 2 and res["month"] > res["nifty500_month"]
    json.dump(dict(chosen=label(best), edge=bool(ok), dev=dev[best], check=res, all_dev={label(s): v for s, v in dev.items()},
                   after_the_fact_all_2022_26={label(s): v for s, v in after.items()}), open(OUT, "w"), indent=1)
    print("CHOSEN", label(best), "EDGE", ok); print(json.dumps(dict(dev=dev[best], check=res), indent=1))
    A = pd.DataFrame([dict(zip(("score", "n", "keep", "inv", "scale"), s), dev=dev[s]["sharpe"], late=after[s]["sharpe"],
                           year=after[s]["year"], fall=after[s]["worst_fall"], t=after[s]["t_vs_average"], moved=after[s]["replaced"]) for s in specs])
    for c in ("score", "n", "keep", "inv", "scale"):
        print(A.groupby(c)[["dev", "late", "year", "fall", "t", "moved"]].mean().round(2).to_string())
    print(A.sort_values("dev", ascending=False).head(8).to_string())


if __name__ == "__main__":
    main()
