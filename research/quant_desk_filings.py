"""
Does new information help where more mathematics did not? Company results in the engine.

    IDEAS_DATA=/path python research/quant_desk_filings.py --prepare   # after quant_desk_lab.py --features --train
    IDEAS_DATA=/path python research/quant_desk_filings.py --test

Needs income_quarterly.csv, balance_quarterly.csv and cashflow_annual.csv in IDEAS_DATA, from
/fundamentals/table?table=income&freq=quarterly&format=csv and its balance and cashflow twins.

DECLARED BEFORE THE RUN
Four arms and no search: price inputs or price + filings, learning the next 21 sessions or
the average of 21 and 63. The trading rule is the one quant_desk_engine.py chose on 2016-21,
unchanged: rank by ridge + trees + momentum, 25 shares, keep while good, equal weights.
Read on 2020-2026, refitted each January on finished windows. Bars, both at t > 2:
  HELPS  filings + both horizons beats price + 21 sessions, date by date
  EDGE   it beats the average share of the same universe
Then the stress tests, whatever the answer: double costs, buying a day late, large shares only,
the ten best picks removed, and 1,000 random baskets.

KNOWN BIAS
The filings table holds companies listed TODAY. A company with a filing on file is therefore
one that survived, and "no filing" would tell a model who died. So every arm, and the average
share, uses only shares with a filing visible that day. That makes the comparison fair and
every absolute return too good.
"""
import argparse
import json
import os
import warnings

import numpy as np
import pandas as pd

import ideas_study as S
import quant_desk_engine as E
import quant_desk_lab as Q

warnings.filterwarnings("ignore")
OUT = os.path.join(Q.HERE, "quant-desk-filings.json")
READY = os.path.join(S.DATA, "quant_filings.pkl")
FIRST = 2020


def visible(df, index):
    """First session whose close came after the filing (15:30 cut-off), as ideas_study.load_results."""
    filed = pd.to_datetime(df["filed_at"], errors="coerce")
    end = pd.to_datetime(df["period_end"], errors="coerce")
    lag = (filed - end).dt.days
    df = df[(lag >= 5) & (lag <= 200)].copy()               # later is a refiling, not the news
    filed = filed[df.index]
    late = (filed.dt.hour * 60 + filed.dt.minute) > 15 * 60 + 30
    day = filed.dt.normalize()
    df["i"] = np.where(late, index.searchsorted(day.values, "right"), index.searchsorted(day.values, "left"))
    df["end"] = end[df.index]
    return df[df["i"] < len(index)]


def table(name, index, names):
    d = pd.read_csv(os.path.join(S.DATA, name + ".csv"))
    d = d[d["symbol"].isin(names)]
    # One basis per company and period: the group's figures where it files them.
    d["group"] = (d["basis"] == "consolidated").astype(int)
    d = visible(d, index).sort_values(["symbol", "end", "group", "i"])
    # The first filing of the preferred basis, never a later correction.
    top = d.groupby(["symbol", "end"])["group"].transform("max")
    return d[d["group"] == top].drop_duplicates(["symbol", "end"], keep="first")


def prepare():
    P = S.Panel()
    C, ix = P.C, P.C.index
    q = table("income_quarterly", ix, C.columns)
    q = q.sort_values(["symbol", "end"])
    g = q.groupby("symbol")
    four = (q["end"] - g["end"].shift(4)).dt.days.between(350, 380)
    d4 = (q["pat_cr"] - g["pat_cr"].shift(4)).where(four)
    q["surprise"] = d4 / (d4.groupby(q["symbol"]).transform(lambda x: x.shift(1).rolling(8, min_periods=3).std()) + 1e-6)
    q["opm_change"] = (q["opm_pct"] - g["opm_pct"].shift(4)).where(four)
    q["pat_accel"] = q["pat_yoy_pct"] - g["pat_yoy_pct"].shift(1)
    q["rev_accel"] = q["revenue_yoy_pct"] - g["revenue_yoy_pct"].shift(1)
    q["ttm"] = g["pat_cr"].transform(lambda x: x.rolling(4).sum())
    q["ttm_eps"] = g["eps_basic"].transform(lambda x: x.rolling(4).sum())
    ret = C.pct_change(fill_method=None)
    U = P.universe(10)
    odd = ret.sub(ret.where(U).mean(axis=1), axis=0).values
    col = {n: j for j, n in enumerate(C.columns)}
    j = q["symbol"].map(col).values
    i = q["i"].values
    q["result_day"] = odd[i, j]
    q["yield_then"] = q["ttm_eps"] / P.RAW.values[i, j]
    q["adj_then"] = C.values[i, j]
    b = table("balance_quarterly", ix, C.columns)[["symbol", "i", "debt_equity_x", "total_equity_cr"]]
    c = table("cashflow_annual", ix, C.columns)
    c = c[c["months"] == 12][["symbol", "i", "cfo_cr", "fcf_cr"]]
    keep = ["surprise", "opm_change", "pat_accel", "rev_accel", "ttm", "result_day", "yield_then", "adj_then",
            "revenue_yoy_pct", "ebitda_yoy_pct", "pat_yoy_pct", "opm_pct", "interest_cover_x", "net_margin_pct"]
    q = q[["symbol", "i"] + keep].assign(seen=q["i"])
    rows = pd.read_pickle(Q.SCORED).drop(columns=["ridge", "tree", "blend", "upmove", "p10", "p15"])
    old = pd.read_pickle(Q.ROWS)
    rows = pd.concat([old[old["date"].dt.year < Q.FIRST].assign(leader=np.nan), rows]).sort_values("i")
    for part in (q, b, c):
        part = part.rename(columns={"symbol": "name"}).sort_values("i")
        rows = pd.merge_asof(rows.sort_values("i"), part, on="i", by="name")
    rows = rows[rows["seen"].notna() & (rows["i"] - rows["seen"] <= 130)].copy()
    now = C.values[rows["i"].values, rows["name"].map(col).values]
    rows["f_age"] = rows["i"] - rows["seen"]
    rows["f_result_day"] = rows["result_day"]
    rows["f_result_fresh"] = rows["result_day"] * np.exp(-rows["f_age"] / 30)
    rows["f_since"] = now / rows["adj_then"] - 1
    rows["f_earn_yield"] = rows["yield_then"] * rows["adj_then"] / now
    rows["f_roe"] = (rows["ttm"] / rows["total_equity_cr"]).where(rows["total_equity_cr"] > 0)
    rows["f_cash"] = ((rows["cfo_cr"] - rows["ttm"]) / rows["total_equity_cr"]).where(rows["total_equity_cr"] > 0)
    for k in ("surprise", "opm_change", "pat_accel", "rev_accel", "revenue_yoy_pct", "ebitda_yoy_pct", "pat_yoy_pct",
              "opm_pct", "interest_cover_x", "net_margin_pct", "debt_equity_x"):
        rows["f_" + k] = rows[k]
    last, O = C.ffill().values, P.O.values
    a, nn = rows["i"].values, rows["name"].map(col).values
    n = len(ix)
    at = lambda M, h: np.where(a + h < n, M[np.minimum(a + h, n - 1), nn], np.nan)
    rows["fwd63"] = at(last, 63) / at(O, 1) - 1
    rows["fwd_late"] = at(last, 22) / at(O, 2) - 1
    extra = [k for k in rows if k in set(keep) | {"seen", "cfo_cr", "fcf_cr", "total_equity_cr", "debt_equity_x"}]
    rows = rows.drop(columns=extra).sort_values(["date", "name"]).reset_index(drop=True)
    rows = score_arms(rows)
    rows.to_pickle(READY)
    f = [k for k in rows if k.startswith("f_")]
    print("rows", len(rows), rows["date"].min(), "coverage", rows[f].notna().mean().round(2).to_dict())


def score_arms(rows):
    import lightgbm as lgb
    from sklearn.linear_model import Ridge
    out = {"date", "i", "name", "fwd", "fwd63", "fwd_late", "locked", "touch", "dip", "first", "n500", "leader", *Q.MARKET}
    keys = [k for k in rows if k not in out]
    by = rows["date"]
    X = rows[keys].groupby(by).rank(pct=True)
    y = {h: rows.groupby("date")[c].rank(pct=True) for h, c in ((21, "fwd"), (63, "fwd63"))}
    rows["leader"] = X[["mom_12_1", "mom_6_1", "near_high", "trend_q"]].mean(axis=1)
    price = [k for k in keys if not k.startswith("f_")]
    opt = dict(n_estimators=300, learning_rate=.03, num_leaves=15, min_child_samples=500, subsample=.7,
               subsample_freq=1, colsample_bytree=.5, reg_lambda=20, verbose=-1, n_jobs=4, random_state=7)
    rk = lambda s: s.groupby(by).rank(pct=True)
    part = {}
    for info, cols in (("price", price), ("filings", keys)):
        for h, purge in ((21, 45), (63, 110)):
            r, t = pd.Series(np.nan, rows.index), pd.Series(np.nan, rows.index)
            for yr in range(FIRST, 2027):
                tr = (by < pd.Timestamp(yr, 1, 1) - pd.Timedelta(days=purge)) & y[h].notna()
                te = by.dt.year == yr
                r[te] = Ridge(alpha=1000).fit(X.loc[tr, cols].fillna(.5) - .5, y[h][tr]).predict(X.loc[te, cols].fillna(.5) - .5)
                m = lgb.LGBMRegressor(**opt).fit(X.loc[tr, cols], y[h][tr])
                t[te] = m.predict(X.loc[te, cols])
            part[info, h] = (rk(r) + rk(t)) / 2
            print(info, h, flush=True)
    imp = pd.Series(m.booster_.feature_importance("gain"), cols).sort_values(ascending=False)
    print((imp / imp.sum()).head(15).round(3).to_dict())
    for info in ("price", "filings"):
        rows[info + "_21"] = (2 * part[info, 21] + rk(rows["leader"])) / 3
        rows[info + "_both"] = (part[info, 21] + part[info, 63] + rk(rows["leader"])) / 3
    return rows


ARMS = ["price_21", "price_both", "filings_21", "filings_both"]
RULE = (25, True, False, False)


def t_of(x):
    return round(float(S.newey_west_t(np.asarray(x), 5)), 2)


def test():
    rows = pd.read_pickle(READY)
    d = rows[(rows["date"].dt.year >= FIRST) & rows["fwd"].notna()]
    days = lambda q: [g for _, g in q.groupby("date")]
    base = days(d)
    runs = {a: E.run(base, a, *RULE) for a in ARMS}
    res = {a: E.score(t) for a, t in runs.items()}
    for a in ARMS:
        res[a]["rank_ic"] = round(float(d.groupby("date").apply(lambda x: x[a].corr(x["fwd"], method="spearman")).mean()), 4)
        for name, lo, hi in (("2020-22", 2020, 2022), ("2023-26", 2023, 2026)):
            t = runs[a][runs[a]["date"].dt.year.between(lo, hi)]
            res[a][name] = E.score(t)
    main, ctrl = runs["filings_both"], runs["price_21"]
    gain = main["net"].values - ctrl["net"].values
    out = dict(universe_median=int(d.groupby("date").size().median()), arms=res,
               helps=dict(month=round(100 * gain.mean(), 2), t=t_of(gain)))
    out["verdict"] = dict(helps=out["helps"]["t"] > 2, edge=res["filings_both"]["t_vs_average"] > 2)
    out["by_year"] = {int(y): {k: round(100 * g[k].mean(), 2) for k in ("net", "avg", "n500")} for y, g in main.groupby(main["date"].dt.year)}

    stress = {}
    keepcost = S.ROUND_TRIP_COST_PCT
    S.ROUND_TRIP_COST_PCT = 2 * keepcost
    stress["double costs"] = E.score(E.run(base, "filings_both", *RULE))
    S.ROUND_TRIP_COST_PCT = keepcost
    late = d.dropna(subset=["fwd_late"]).copy(); late["fwd"] = late["fwd_late"]
    stress["bought a day late"] = E.score(E.run(days(late), "filings_both", *RULE))
    big = d[d.groupby("date")["size_turn"].rank(pct=True) >= .5]
    stress["larger half by turnover"] = E.score(E.run(days(big), "filings_both", *RULE))
    # Without the ten names that added most, taken out of the whole test.
    first = d[d.groupby("date")["filings_both"].rank(ascending=False) <= 25]
    stars = first.groupby("name")["fwd"].sum().nlargest(10).index
    stress["ten best companies never existed"] = E.score(E.run(days(d[~d["name"].isin(stars)]), "filings_both", *RULE))
    out["stress"] = stress
    rng = np.random.default_rng(3)
    F = [g["fwd"].values for g in base]
    rand = np.array([[f[rng.choice(len(f), 25, replace=False)].mean() for f in F] for _ in range(1000)])
    # Random baskets pay the same trading costs the engine paid.
    mine = main.groupby("date")["net"].mean().values
    paid = (main["moved"] * keepcost / 100).mean()
    out["random_baskets_beaten_pct"] = round(100 * float((mine.mean() > rand.mean(axis=1) - paid).mean()), 1)
    json.dump(out, open(OUT, "w"), indent=1, default=lambda x: x.item() if hasattr(x, "item") else str(x))
    show = ["month", "year", "average_share_year", "nifty500_year", "sharpe", "worst_fall", "months_up", "months_over_10", "replaced", "t_vs_average", "t_vs_nifty500"]
    print(pd.DataFrame(res).T[show + ["rank_ic"]].to_string())
    print(pd.DataFrame(stress).T[show].to_string())
    print(out["helps"], out["verdict"], out["random_baskets_beaten_pct"], out["universe_median"]); print(out["by_year"])
    for a in ARMS: print(a, {k: (res[a][k]["year"], res[a][k]["average_share_year"], res[a][k]["t_vs_average"]) for k in ("2020-22", "2023-26")})


if __name__ == "__main__":
    a = argparse.ArgumentParser(); a.add_argument("--prepare", action="store_true"); a.add_argument("--test", action="store_true")
    a = a.parse_args()
    if a.prepare: prepare()
    if a.test: test()
