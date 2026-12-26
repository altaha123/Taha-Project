"""
Train, check and export the Quant Desk that runs on the server (backend/quant_desk.py).

    IDEAS_DATA=/path python research/quant_desk_build.py --rows     # inputs, by the server's own features()
    IDEAS_DATA=/path python research/quant_desk_build.py --check    # walk-forward, 2016-2026
    IDEAS_DATA=/path python research/quant_desk_build.py --export   # final fit, backend/quant_desk_model.json

DECLARED BEFORE THE RUN. The server has no delivery history or price-made industries at hand, so
the live engine drops them. Nothing else about the rule chosen in quant_desk_engine.py moves:
three opinions, 25 shares, keep while in the first 75, equal weights, review every 20 sessions.
It ships only if 2022-26 still beats the Nifty 500 after costs and is within two points a year
of the fuller engine's 17.2%.

The risk meter: the chance that the high of the next 21 sessions touches +10% on the next open,
and, separately, that the low touches -10%. Each test year is fitted on data that ended two
years earlier and calibrated on the two years between, as the live one is. It ships only if in
2022-26 both sides order shares better than the plain 21-session range does.

IT DID NOT. Boosted trees on 33 inputs scored AUC 0.625 (up) and 0.600 (down) in 2022-26; the
plain range scored 0.648 and 0.641. So the meter is the range itself: what happened, in every
earlier year, to shares with today's average daily range. fit_side() below is that table.
"""
import argparse
import json
import os
import warnings
from multiprocessing import Pool

import numpy as np
import pandas as pd

import ideas_study as S
import quant_desk_engine as E
import quant_desk as D

warnings.filterwarnings("ignore")
ROWS = os.path.join(S.DATA, "desk_rows.pkl")
STUDY = os.path.join(S.DATA, "desk_study.json")
HOLD, STEP = 21, 5
OPT = dict(learning_rate=.03, num_leaves=15, min_child_samples=500, subsample=.7, subsample_freq=1,
           colsample_bytree=.5, reg_lambda=20, verbose=-1, n_jobs=4, random_state=7)
G = {}


def one(i):
    w = slice(i - D.WINDOW + 1, i + 1)
    cols, f = D.features(*(G[k][w] for k in ("o", "h", "l", "c", "v")), G["raw"][i])
    if not f:
        return None
    d = pd.DataFrame(f)
    d.insert(0, "date", G["dates"][i]); d.insert(1, "i", i); d.insert(2, "name", G["names"][cols])
    n = len(G["dates"])
    if i + HOLD < n:
        e = np.where(np.isfinite(G["c"][i + 1, cols]), G["o"][i + 1, cols], np.nan)
        d["fwd"] = G["last"][i + HOLD, cols] / e - 1
        d["touch"] = np.nanmax(G["h"][i + 1:i + HOLD + 1, cols], axis=0) / e - 1
        d["dip"] = np.nanmin(G["l"][i + 1:i + HOLD + 1, cols], axis=0) / e - 1
        d["locked"] = ~(G["h"][i + 1, cols] > G["l"][i + 1, cols])
        d["n500"] = G["n500"][i + HOLD] / G["n500"][i] - 1
    return d


def rows():
    p = pd.read_pickle(os.path.join(S.DATA, "panel.pkl"))
    for k, name in dict(o="open", h="high", l="low", c="close", v="value", raw="raw_close").items():
        G[k] = p[name].values.astype("float64")
    G["dates"], G["names"] = p["close"].index, p["close"].columns.values
    G["last"] = D._fill(G["c"])
    G["n500"] = pd.read_pickle(os.path.join(S.DATA, "index.pkl"))["NIFTY 500"].reindex(G["dates"]).ffill().values
    with Pool(4) as pool:                                   # forked: the panel is shared, not copied
        got = pool.map(one, range(D.WINDOW - 1, len(G["dates"]), STEP), chunksize=8)
    df = pd.concat([g for g in got if g is not None], ignore_index=True)
    df.to_pickle(ROWS)
    print(df.shape, df["date"].min().date(), df["date"].max().date(), int(df.groupby("date").size().median()))


def design(df):
    own = [k for k in df if k not in {"date", "i", "name", "fwd", "touch", "dip", "locked", "n500", *D.MARKET}]
    X = df.groupby("date")[own].transform(D.pct_rank)
    return own, X.values


def export_trees(m, x):
    """LightGBM's own dump, as backend/quant_desk.trees reads it, checked against LightGBM."""
    out = []
    for t in m.booster_.dump_model()["tree_info"]:
        nodes = []

        def walk(n):
            at = len(nodes); nodes.append(None)
            if "leaf_value" in n:
                nodes[at] = [0, float(f"{n['leaf_value']:.9g}"), at, at]
            else:
                assert n["decision_type"] == "<="
                nodes[at] = [n["split_feature"], n["threshold"], None, None]
                nodes[at][2] = walk(n["left_child"]); nodes[at][3] = walk(n["right_child"])
            return at
        walk(t["tree_structure"])
        out.append(nodes)
    fitted = dict(base=0, trees=out)
    np.testing.assert_allclose(D.trees(x[:4000], fitted), m.predict(x[:4000], raw_score=True), atol=1e-6)
    return fitted


def fit_order(X, y, on):
    import lightgbm as lgb
    from sklearn.linear_model import Ridge
    line = Ridge(alpha=1000, fit_intercept=True).fit(X[on] - .5, y[on]).coef_
    return line, lgb.LGBMRegressor(n_estimators=200, **OPT).fit(X[on], y[on])


def fit_side(atr, hit):
    """Range to chance: thirty equal groups, then the closest curve that never falls."""
    from sklearn.isotonic import IsotonicRegression
    g = pd.DataFrame(dict(z=atr, y=hit, g=pd.qcut(atr, 30, labels=False, duplicates="drop"))).groupby("g")
    iso = IsotonicRegression().fit(g["z"].mean(), g["y"].mean(), sample_weight=g.size())
    return iso.X_thresholds_, iso.y_thresholds_


def before(df, year):
    """Rows whose 21 sessions had finished before that January."""
    return ((df["date"] < pd.Timestamp(year, 1, 1) - pd.Timedelta(days=45)) & df["fwd"].notna()).values


def check():
    from sklearn.metrics import roc_auc_score
    df = pd.read_pickle(ROWS)
    own, X = design(df)
    y = df.groupby("date")["fwd"].rank(pct=True).values
    up, down = (df["touch"] >= .10).values.astype(int), (df["dip"] <= -.10).values.astype(int)
    rk = lambda v: pd.Series(v, df.index).groupby(df["date"]).transform(D.pct_rank)
    line, tree = np.full(len(df), np.nan), np.full(len(df), np.nan)
    for k in ("up", "down"):
        df[k] = np.nan
    for yr in range(2016, 2027):
        full = before(df, yr)
        te = (df["date"].dt.year == yr).values
        coef, m = fit_order(X, y, full)
        line[te], tree[te] = (X[te] - .5) @ coef, m.predict(X[te])
        for k, hit in (("up", up), ("down", down)):
            df.loc[te, k] = np.interp(df.loc[te, "atr"], *fit_side(df.loc[full, "atr"], hit[full]))
        print(yr, int(full.sum()), int(te.sum()), flush=True)
    df["blend"] = (rk(X[:, [own.index(k) for k in D.LEADER]].mean(axis=1)) + rk(line) + rk(tree)) / 3
    d = df[(df["date"].dt.year >= 2016) & df["fwd"].notna()].copy()
    d["mkt_vol"] = d["mkt_vol"].fillna(0)
    out = {}
    parts = {}
    for name, a, b in (("2016-21", "2016", "2021-11-27"), ("2022-26", "2022", "2027")):
        g = [x for _, x in d[(d["date"] >= a) & (d["date"] < b)].groupby("date")]
        parts[name] = E.run(g, "blend", D.SIZE, True, False, False)
        out[name] = E.score(parts[name])
    both = pd.concat(parts.values())
    out["by_year"] = {int(k): [round(100 * v[c].mean(), 2) for c in ("net", "avg", "n500")]
                      for k, v in both.groupby(both["date"].dt.year)}
    late = d[(d["date"] >= "2022") & ~d["locked"].astype(bool)]
    risk = {}
    for k, hit in (("up", late["touch"] >= .10), ("down", late["dip"] <= -.10)):
        bins = []
        for lo in range(0, 100, 10):
            q = (late[k] >= lo / 100) & (late[k] < lo / 100 + .1)
            if q.sum() >= 200:
                bins.append([int(q.sum()), round(100 * late.loc[q, k].mean(), 1), round(100 * hit[q].mean(), 1),
                             int(late.loc[q, "date"].nunique())])
        risk[k] = dict(count=len(late), auc=round(roc_auc_score(hit, late[k]), 3),
                       said=round(100 * late[k].mean(), 1), happened=round(100 * hit.mean(), 1), bins=bins)
    out["risk"] = risk
    json.dump(out, open(STUDY, "w"), indent=1, default=float)
    df.to_pickle(os.path.join(S.DATA, "desk_scored.pkl"))
    print(json.dumps(out, indent=1, default=float))


def final():
    df = pd.read_pickle(ROWS)
    study = json.load(open(STUDY))
    own, X = design(df)
    y = df.groupby("date")["fwd"].rank(pct=True).values
    done = df["fwd"].notna().values
    coef, m = fit_order(X, y, done)
    pack = dict(rule=dict(window=D.WINDOW, size=D.SIZE, keep=D.KEEP, review=D.REVIEW, cost=D.COST, move=D.MOVE),
                version="desk-2026-1", through=str(df.loc[done, "date"].max().date()), own=own, line=[round(float(v), 9) for v in coef],
                tree=export_trees(m, X[done]))
    for k, hit in (("up", df["touch"] >= .10), ("down", df["dip"] <= -.10)):
        a, b = fit_side(df.loc[done, "atr"], hit.values[done].astype(int))
        pack[k] = dict(x=[round(float(v), 7) for v in a], p=[round(float(v), 5) for v in b])
    pack["proof"] = study
    D.MODEL.write_text(json.dumps(pack, separators=(",", ":"), allow_nan=False), encoding="utf-8")
    print("exported", D.MODEL.stat().st_size // 1024, "KB through", pack["through"])


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    for k in ("rows", "check", "export"):
        a.add_argument("--" + k, action="store_true")
    a = a.parse_args()
    if a.rows: rows()
    if a.check: check()
    if a.export: final()
