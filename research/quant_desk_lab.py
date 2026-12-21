"""
The Quant Desk lab: can anything pick NSE shares that rise 10-15% in a month?

    IDEAS_DATA=/path python research/quant_desk_lab.py --fetch      # NSE files from June 2011 (slow, once)
    IDEAS_DATA=/path python research/quant_desk_lab.py --features
    IDEAS_DATA=/path python research/quant_desk_lab.py --train      # walk-forward scores
    IDEAS_DATA=/path python research/quant_desk_lab.py --dev        # compare the candidates, 2016-2021 only
    IDEAS_DATA=/path python research/quant_desk_lab.py --holdout    # the one chosen rule, 2022-2026
    IDEAS_DATA=/path python research/quant_desk_lab.py --after      # what was looked at once that was known

Needs scikit-learn and lightgbm (research only; neither is deployed).

THE PROTOCOL, WRITTEN BEFORE ANY RESULT WAS SEEN
1. Universe: company shares (delisted ones included), median turnover of at
   least Rs 10 crore a day over 60 sessions, price Rs 20 or more, a year of history.
2. A signal uses bars up to the close of day t. Bought at the open of t+1, sold at the
   close of t+21. A share locked at one price on t+1 cannot be bought: that slot stays cash.
3. Models are refitted each January on windows that had finished before that January.
4. Candidates are compared on 2016-2021 ONLY. The one with the best net return per unit
   of risk (Sharpe) goes to 2022-2026, once.
5. It ships only if, on 2022-2026 and after costs, it passes both:
   ASK   the average month makes 10% or more, and at least 90% of months make a profit.
         (A "sure" 10-15% a month; 90% is already softer than sure.)
   EDGE  it beats the average share in the universe with t > 2, and beats the Nifty 500.
   EDGE without ASK is a finding to report, not a feature to ship.
6. Costs: 0.49% per round trip (ideas_study.ROUND_TRIP_COST_PCT), charged on every
   pick every month even if it is held over. No tax. Prices exclude dividends.

2022-2026 has been looked at by earlier studies in this folder, so it is a check, not
untouched evidence.

"QUANTUM"
There is no quantum computer here and no known quantum advantage in forecasting prices.
What the field does study is choosing a basket as a QUBO (a yes/no choice per share,
reward less shared risk), the form quantum annealers take. qubo_pick() solves that same
problem by simulated annealing on an ordinary processor, and it is a candidate like any other.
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
OUT = os.path.join(HERE, "quant-desk-lab.json")
ROWS = os.path.join(S.DATA, "quant_rows.pkl")
SCORED = os.path.join(S.DATA, "quant_scored.pkl")
HOLD, STEP, N, COST = 21, 5, 10, S.ROUND_TRIP_COST_PCT / 100
FIRST, SPLIT = 2016, "2022-01-01"
MARKET = ["mkt_21", "mkt_200", "mkt_vol", "breadth"]     # the same for every share on a day


def fetch():
    """Prices, the Nifty 500 and delivery. June 2011 is where NSE's files start to carry an ISIN."""
    import datetime as dt
    import urllib.request
    S.START = dt.date(2011, 6, 22)
    S.fetch()
    os.makedirs(os.path.join(S.DATA, "full"), exist_ok=True)
    day = dt.date(2020, 1, 1)
    while day <= dt.date.today():
        if day.weekday() < 5:
            S._get("https://archives.nseindia.com/products/content/sec_bhavdata_full_%s.csv" % day.strftime("%d%m%Y"),
                   os.path.join(S.DATA, "full", day.strftime("%Y%m%d")))
        day += dt.timedelta(days=1)
    S.build()
    yahoo_index(json.load(urllib.request.urlopen(urllib.request.Request(
        "https://query1.finance.yahoo.com/v8/finance/chart/%5ECRSLDX?period1=1293840000&period2=1893456000&interval=1d",
        headers={"User-Agent": "Mozilla/5.0"}), timeout=40)))


def yahoo_index(body):
    """Yahoo's Nifty 500 closes, with NSE's own where Yahoo has none. Stops if the two disagree."""
    r = body["chart"]["result"][0]
    when = pd.to_datetime(r["timestamp"], unit="s", utc=True).tz_convert("Asia/Kolkata").tz_localize(None).normalize()
    s = pd.Series(r["indicators"]["quote"][0]["close"], index=when, name="NIFTY 500").dropna()
    s = s[~s.index.duplicated(keep="last")]
    path = os.path.join(S.DATA, "index.pkl")
    nse = pd.read_pickle(path)["NIFTY 500"].dropna()
    worst = float((s / nse - 1).abs().max())
    assert worst < .001, f"Yahoo and NSE differ by {worst:.2%}"
    s.combine_first(nse).rename("NIFTY 500").to_frame().to_pickle(path)


def delivery(index, columns):
    """Delivered share of volume, from sec_bhavdata_full (2020 on). Missing before."""
    out = {}
    folder = os.path.join(S.DATA, "full")
    for f in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
        try:
            d = pd.read_csv(os.path.join(folder, f), skipinitialspace=True)
        except UnicodeDecodeError:                   # 8 Aug 2022 is a spreadsheet, not a CSV
            continue
        d.columns = [c.strip() for c in d.columns]
        d = d[d["SERIES"].astype(str).str.strip().isin(["EQ", "BE"])]
        s = pd.to_numeric(d["DELIV_PER"], errors="coerce")
        s.index = d["SYMBOL"].astype(str).str.strip()
        out[pd.Timestamp(f[:8])] = s[~s.index.duplicated()]
    # Renamed companies lose their older readings (missing, not wrong).
    return pd.DataFrame(out).T.reindex(index=index, columns=columns).astype("float64")


def clusters(R, U, k=25):
    """Industries read from the prices: each January, group shares whose last year moved
    together. Today's industry file would know which companies survived; this cannot."""
    from sklearn.cluster import KMeans
    lab = pd.DataFrame(np.nan, index=R.index, columns=R.columns)
    years = R.index.year
    for y in sorted(set(years)):
        start = int(np.argmax(years == y))
        if start < 252:
            continue
        names = R.columns[U.iloc[start - 1].values]
        X = R.iloc[start - 252:start][names]
        X = X.sub(X.mean(axis=1), axis=0).fillna(0)
        Z = (X / (X.std() + 1e-9)).T.values
        lab.loc[years == y, names] = np.tile(
            KMeans(k, n_init=3, random_state=0).fit_predict(Z), (int((years == y).sum()), 1))
    return lab


def make_features():
    P = S.Panel()
    U = P.universe(10)
    C, H, L, O = P.C, P.H, P.L, P.O
    R = C.pct_change(fill_method=None).clip(-.5, .5)
    m = R.where(U.shift(1, fill_value=False)).mean(axis=1).fillna(0)
    roll = lambda f, n: f.rolling(n, min_periods=int(n * .7))
    tr = (np.maximum(H, C.shift(1)) - np.minimum(L, C.shift(1))) / C.shift(1)
    beta = roll(R.mul(m, axis=0), 126).mean().sub(roll(R, 126).mean().mul(roll(m, 126).mean(), axis=0)).div(roll(m, 126).var(), axis=0)
    resid = R - beta.shift(1).mul(m, axis=0)
    turn = P.VAL.replace(0, np.nan)
    f = dict(
        mom_12_1=P.mom_12_1, mom_6_1=P.mom_6_1, ret_63=C / C.shift(63) - 1, ret_21=P.ret_21, ret_5=P.ret_5,
        near_high=P.near_high, trend_q=P.trend_q, vol_252=P.vol_252, vol_60=P.vol_60,
        vol_21=roll(R, 21).std(), vol_shock=P.vol_shock, size_turn=np.log(P.turn60),
        over_50=C / P.sma50 - 1, over_200=C / P.sma200 - 1,
        breakout_55=C / H.shift(1).rolling(55, min_periods=40).max() - 1,
        squeeze=roll(tr, 10).mean() / roll(tr, 60).mean(), atr=roll(tr, 21).mean(),
        max_day=roll(R, 21).max(), min_day=roll(R, 21).min(), skew=roll(R, 63).skew(),
        steady=roll((R > 0).astype(float), 126).mean(), beta=beta,
        resid_mom=roll(resid, 231).sum().shift(21) / (roll(resid, 231).std().shift(21) + 1e-6),
        up_volume=roll(turn * (R > 0), 21).sum() / roll(turn, 21).sum(),
        illiquid=np.log(roll(R.abs() / turn, 63).mean()),
        overnight=roll(O / C.shift(1) - 1, 63).sum(), intraday=roll(C / O - 1, 63).sum(),
        past_hits=(H.rolling(21).max() / C.shift(21) - 1 >= .10).astype(float).rolling(252, min_periods=150).mean(),
    )
    d = delivery(C.index, C.columns)
    f["delivery"] = roll(d, 21).mean()
    f["delivery_up"] = roll(d, 5).mean() / roll(d, 63).mean()
    lab = clusters(R, U)
    n500 = P.N500
    extra = {"mkt_21": n500 / n500.shift(21) - 1, "mkt_200": n500 / n500.rolling(200).mean() - 1,
             "mkt_vol": n500.pct_change().rolling(21).std(),
             "breadth": ((C > P.sma200) & U).sum(axis=1) / U.sum(axis=1).clip(lower=1)}
    entry = O.shift(-1)
    locked = (H.shift(-1) == L.shift(-1)) | ~P.traded.shift(-1, fill_value=False)
    last = P.C.ffill()                               # a share that stops trading leaves at its last price
    out = last.shift(-HOLD)
    high = H.shift(-HOLD).rolling(HOLD).max()
    low = L.shift(-HOLD).rolling(HOLD).min()
    # Did it reach +10% before it had fallen 7%? Same day both: counted as the fall.
    first = pd.DataFrame(0.0, index=C.index, columns=C.columns)
    open_ = pd.DataFrame(True, index=C.index, columns=C.columns)
    for h in range(1, HOLD + 1):
        dn = open_ & (L.shift(-h) <= entry * .93)
        up = open_ & ~dn & (H.shift(-h) >= entry * 1.10)
        first[up] = 1.0
        open_ &= ~(dn | up)
    rows = []
    for i in range(300, len(C), STEP):
        keep = U.iloc[i].values
        day = pd.DataFrame({k: v.values[i][keep] for k, v in f.items()})
        day.insert(0, "date", C.index[i]); day.insert(1, "i", i); day.insert(2, "name", C.columns[keep])
        g = pd.Series(lab.values[i][keep])
        for k in ("ret_21", "mom_6_1"):
            day["ind_" + k] = day[k].groupby(g).transform("mean").fillna(day[k].mean())
        for k, v in extra.items():
            day[k] = v.iloc[i]
        done = i + HOLD < len(C)
        fwd = (out / entry - 1).values[i][keep] if done else np.nan
        day["fwd"], day["locked"] = fwd, locked.values[i][keep]
        day["touch"] = (high / entry - 1).values[i][keep] if done else np.nan
        day["dip"] = (low / entry - 1).values[i][keep] if done else np.nan
        day["first"] = first.values[i][keep] if done else np.nan
        # The index bought and sold with the picks; its open is not in the file, so its close on t.
        day["n500"] = n500.iloc[i + HOLD] / n500.iloc[i] - 1 if done else np.nan
        rows.append(day)
    df = pd.concat(rows, ignore_index=True)
    df.to_pickle(ROWS)
    print(df.shape, df.date.min(), df.date.max(), "median stocks/day", df.groupby("date").size().median())


def train():
    import lightgbm as lgb
    from sklearn.linear_model import Ridge
    df = pd.read_pickle(ROWS)
    skip = {"date", "i", "name", "fwd", "locked", "touch", "dip", "first", "n500"}
    keys = [k for k in df if k not in skip]
    own = [k for k in keys if k not in MARKET]
    X = df[own].groupby(df["date"]).rank(pct=True)
    Xr = X.fillna(.5) - .5
    X[MARKET] = df[MARKET]
    y = df.groupby("date")["fwd"].rank(pct=True)
    big = (df["touch"] >= .15).astype(int)            # the "great up-move" itself
    leader = X[["mom_12_1", "mom_6_1", "near_high", "trend_q"]].mean(axis=1)
    for c in ("ridge", "tree", "p10", "p15"):
        df[c] = np.nan
    df["leader"] = leader
    opt = dict(n_estimators=300, learning_rate=.03, num_leaves=15, min_child_samples=500, subsample=.7,
               subsample_freq=1, colsample_bytree=.5, reg_lambda=20, verbose=-1, n_jobs=4, random_state=7)
    dates = np.sort(df["date"].unique())
    imp = None
    for yr in range(FIRST, 2027):
        cut = pd.Timestamp(yr, 1, 1)
        # Purge: the window must have ended before January. 21 sessions is under 45 days.
        tr = ((df["date"] < cut - pd.Timedelta(days=45)) & df["fwd"].notna()).values
        te = (df["date"].dt.year == yr).values
        w = (1 / df.groupby("date")["fwd"].transform("size")).values
        w = w / w[tr].mean()
        df.loc[te, "ridge"] = Ridge(alpha=1000).fit(Xr[tr], y[tr], sample_weight=w[tr]).predict(Xr[te])
        g = lgb.LGBMRegressor(**opt).fit(X.loc[tr, own], y[tr], sample_weight=w[tr])
        df.loc[te, "tree"] = g.predict(X.loc[te, own])
        c10 = lgb.LGBMClassifier(**opt).fit(X[tr], (df["touch"] >= .10)[tr].astype(int))
        df.loc[te, "p10"] = c10.predict_proba(X[te])[:, 1]
        c15 = lgb.LGBMClassifier(**opt).fit(X[tr], big[tr])
        df.loc[te, "p15"] = c15.predict_proba(X[te])[:, 1]
        imp = pd.Series(g.booster_.feature_importance("gain"), own).sort_values(ascending=False)
        print(yr, int(tr.sum()), int(te.sum()), flush=True)
    df = df[df["date"].dt.year >= FIRST].copy()
    rk = lambda c: df.groupby("date")[c].rank(pct=True)
    df["blend"] = (rk("ridge") + rk("tree") + rk("leader")) / 3
    df["upmove"] = (rk("p15") + rk("blend")) / 2      # likely to move a lot AND ranked to rise
    df.to_pickle(SCORED)
    print((imp / imp.sum()).head(12).round(3).to_string())


# ---- choosing ---------------------------------------------------------------

def plain_pick(day, col):
    return day.sort_values([col, "name"], ascending=[False, True]).index[:N]


def spread_pick(day, col, R):
    """Top names, skipping one whose last 126 sessions move with a pick already made."""
    got = []
    for ix in plain_pool(day, col, 60):
        r = R[day.at[ix, "name"]]
        if all(np.corrcoef(r, R[day.at[j, "name"]])[0, 1] < .5 for j in got):
            got.append(ix)
        if len(got) == N:
            break
    return got


def plain_pool(day, col, n):
    return day.sort_values([col, "name"], ascending=[False, True]).index[:n]


def qubo_pick(day, col, R, pool=40, risk=1.0, seed=0):
    """min  -reward.x + risk * x'Cx / N,  exactly N ones. Swap moves keep the count."""
    ix = plain_pool(day, col, pool)
    A = np.nan_to_num(np.column_stack([R[day.at[j, "name"]] for j in ix]))
    Cv = np.cov(A.T)
    Cv = Cv / np.mean(np.diag(Cv))
    s = day.loc[ix, col].values
    s = (s - s.mean()) / (s.std() + 1e-9)
    rng = np.random.default_rng(seed)
    x = np.zeros(len(ix), bool); x[:N] = True
    energy = lambda z: -s[z].sum() + risk * Cv[np.ix_(z, z)].sum() / N * 3
    e = energy(x); best, be = x.copy(), e
    for t in np.geomspace(2, .02, 1500):
        z = x.copy()
        z[rng.choice(np.flatnonzero(x))] = False
        z[rng.choice(np.flatnonzero(~x))] = True
        n = energy(z)
        if n < e or rng.random() < np.exp((e - n) / t):
            x, e = z, n
            if e < be:
                best, be = x.copy(), e
    return ix[best]


CANDIDATES = {
    # name: (score, how the basket is chosen, market gate)
    "momentum rule": ("leader", "top", False), "linear model": ("ridge", "top", False),
    "tree model": ("tree", "top", False), "blend": ("blend", "top", False),
    "up-move hunter": ("upmove", "top", False), "chance of +15% only": ("p15", "top", False),
    "blend, uncorrelated": ("blend", "spread", False), "blend, QUBO basket": ("blend", "qubo", False),
    "blend, market gate": ("blend", "top", True), "up-move hunter, market gate": ("upmove", "top", True),
    "up-move hunter, QUBO, gate": ("upmove", "qubo", True), "blend, QUBO, gate": ("blend", "qubo", True),
}


def play(df, spec, returns):
    """One row per list date. The gate holds cash when the Nifty 500 is under its 200-day average."""
    col, how, gate = spec
    out, picks = [], []
    for d, day in df.groupby("date"):
        i = int(day["i"].iloc[0])
        if gate and day["mkt_200"].iloc[0] < 0:
            p = day.iloc[:0]
        elif how == "top":
            p = day.loc[plain_pick(day, col)]
        else:
            R = returns.iloc[i - 125:i + 1]
            p = day.loc[(spread_pick if how == "spread" else qubo_pick)(day, col, R)]
        good = p[~p["locked"]]
        out.append(dict(date=d, i=i, net=(good["fwd"] - COST).sum() / N, avg=day["fwd"].mean() - COST,
                        n500=day["n500"].iloc[0], n=len(good)))
        picks.append(good)
    return pd.DataFrame(out).set_index("date"), pd.concat(picks)


def summary(t, p):
    """Lists overlap (every 5 sessions, held 21), so t is Newey-West and the compounded
    figures average the separate schedules that each reinvest every 21 sessions or so."""
    paths = [t.iloc[k::4] for k in range(4)]          # 20 sessions apart: next list one day early
    per = 252 / 20
    cagr = lambda c: 100 * float(np.mean([(1 + q[c]).prod() ** (per / len(q)) - 1 for q in paths]))
    dd = [((1 + q["net"]).cumprod() / (1 + q["net"]).cumprod().cummax().clip(lower=1) - 1).min() for q in paths]
    r = lambda x: round(float(100 * x), 2)
    return dict(
        lists=len(t), month_avg=r(t["net"].mean()), month_median=r(t["net"].median()),
        months_up=r((t["net"] > 0).mean()), months_over_10=r((t["net"] >= .10).mean()),
        months_under_minus_10=r((t["net"] <= -.10).mean()), worst_month=r(t["net"].min()),
        sharpe=round(float(t["net"].mean() / t["net"].std() * np.sqrt(per)), 2),
        cagr=round(cagr("net"), 1), nifty500_cagr=round(cagr("n500"), 1), average_share_cagr=round(cagr("avg"), 1),
        worst_fall=r(min(dd)), average_share_month=r(t["avg"].mean()), nifty500_month=r(t["n500"].mean()),
        lead_t=round(float(S.newey_west_t((t["net"] - t["avg"]).values, 5)), 2),
        picks=len(p), pick_avg=r(p["fwd"].mean() - COST), pick_median=r(p["fwd"].median() - COST),
        picks_touch_10=r((p["touch"] >= .10).mean()), picks_10_before_minus_7=r(p["first"].mean()),
        picks_end_over_10=r((p["fwd"] >= .10).mean()), picks_end_under_minus_10=r((p["fwd"] <= -.10).mean()))


def load():
    df = pd.read_pickle(SCORED)
    df = df[df["fwd"].notna()]
    returns = S.Panel().C.pct_change(fill_method=None).fillna(0)
    return df, returns


def dev():
    df, R = load()
    # A window that ends after the split belongs to neither side.
    d = df[df["date"] < pd.Timestamp(SPLIT) - pd.Timedelta(days=35)]
    res = {k: summary(*play(d, v, R)) for k, v in CANDIDATES.items()}
    best = max(res, key=lambda k: res[k]["sharpe"])
    json.dump(dict(chosen=best, dev=res), open(OUT, "w"), indent=1)
    show = ["month_avg", "months_up", "months_over_10", "sharpe", "cagr", "worst_fall", "lead_t", "picks_touch_10", "picks_10_before_minus_7"]
    print(pd.DataFrame(res).T[show].to_string()); print("CHOSEN:", best)


def confidence(d):
    """How sure can sure get? Shares sorted by the model's own chance of touching +10%."""
    out = []
    for lo, hi in [(0, .2), (.2, .3), (.3, .4), (.4, .5), (.5, .6), (.6, .7), (.7, 1.01)]:
        q = d[(d["p10"] >= lo) & (d["p10"] < hi) & ~d["locked"]]
        if len(q):
            out.append(dict(said=f"{lo*100:.0f}-{min(hi, 1)*100:.0f}%", n=len(q), touched_10=round(100 * float((q.touch >= .1).mean()), 1),
                            before_minus_7=round(100 * float(q["first"].mean()), 1), ended_over_10=round(100 * float((q.fwd >= .1).mean()), 1),
                            fell_10=round(100 * float((q.dip <= -.1).mean()), 1), avg_net=round(100 * float(q.fwd.mean() - COST), 2)))
    return out


def holdout():
    saved = json.load(open(OUT))
    df, R = load()
    d = df[df["date"] >= SPLIT]
    t, p = play(d, CANDIDATES[saved["chosen"]], R)
    s = summary(t, p)
    rng, x, L = np.random.default_rng(1), t["net"].values, 8
    boot = [np.concatenate([x[(np.arange(L) + k) % len(x)] for k in rng.integers(0, len(x), len(x) // L + 1)])[:len(x)].mean() for _ in range(5000)]
    s["month_avg_95pct"] = [round(100 * float(v), 2) for v in np.percentile(boot, [2.5, 97.5])]
    s["by_year"] = {int(y): dict(month_avg=round(100 * g.net.mean(), 2), average_share=round(100 * g.avg.mean(), 2),
                                 nifty500=round(100 * g.n500.mean(), 2), months_up=round(100 * (g.net > 0).mean(), 1))
                    for y, g in t.groupby(t.index.year)}
    base = d[~d["locked"]]
    s["any_share"] = dict(touch_10=round(100 * float((base.touch >= .1).mean()), 1), before_minus_7=round(100 * float(base["first"].mean()), 1),
                          end_over_10=round(100 * float((base.fwd >= .1).mean()), 1), end_under_minus_10=round(100 * float((base.fwd <= -.1).mean()), 1))
    saved["holdout"] = s
    saved["confidence"] = confidence(d)
    saved["verdict"] = dict(ask=bool(s["month_avg"] >= 10 and s["months_up"] >= 90),
                            edge=bool(s["lead_t"] > 2 and s["month_avg"] > s["nifty500_month"]))
    saved["verdict"]["ships"] = all(saved["verdict"].values())
    json.dump(saved, open(OUT, "w"), indent=1)
    t.to_pickle(os.path.join(S.DATA, "quant_holdout.pkl"))
    print(json.dumps({k: saved[k] for k in ("chosen", "holdout", "verdict")}, indent=1))
    print(pd.DataFrame(saved["confidence"]).to_string())


def after():
    """AFTER THE FACT: chosen by nobody in advance, so evidence of nothing on its own.
    Every candidate on 2022-2026, and whether the model's surest calls were many or few."""
    saved = json.load(open(OUT))
    df, R = load()
    late = df[df["date"] >= SPLIT]
    early = df[df["date"] < pd.Timestamp(SPLIT) - pd.Timedelta(days=35)]
    note = dict(all_candidates_2022_26={k: summary(*play(late, v, R)) for k, v in CANDIDATES.items()})
    for era, d in (("2016-21", early), ("2022-26", late)):
        d = d[~d["locked"]]
        g = d[d["p10"] >= .7].groupby("date").agg(n=("fwd", "size"), sure=("fwd", "mean"), n500=("n500", "first"))
        g["any"] = d.groupby("date")["fwd"].mean()
        g = g[g["n"] >= 5]
        spell = (g.index.to_series().diff().dt.days > 45).cumsum()
        r = lambda x: round(100 * float(x), 2)
        note["said_70pct_" + era] = dict(
            share_dates=int(g["n"].sum()), list_dates=len(g), of_list_dates=int(d["date"].nunique()),
            separate_spells=int(spell.nunique()), these_shares=r(g["sure"].mean()), any_share_same_dates=r(g["any"].mean()),
            nifty500_same_dates=r(g["n500"].mean()), worst_date=r(g["sure"].min()), dates_up=r((g["sure"] > 0).mean()))
    saved["after_the_fact"] = note
    json.dump(saved, open(OUT, "w"), indent=1)
    print(json.dumps({k: v for k, v in note.items() if k.startswith("said")}, indent=1))


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    for k in ("fetch", "features", "train", "dev", "holdout", "after"):
        a.add_argument("--" + k, action="store_true")
    a = a.parse_args()
    if a.fetch: fetch()
    if a.features: make_features()
    if a.train: train()
    if a.dev: dev()
    if a.holdout: holdout()
    if a.after: after()
