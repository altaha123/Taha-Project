"""Replay Beta using daily NSE CM archives in the existing Ideas data directory.

python research/beta_study.py --fetch
OPENBLAS_NUM_THREADS=1 python research/beta_study.py --publish

SciPy is used only for the offline fit. Production only needs NumPy.
"""
import argparse
import csv
import datetime as dt
import hashlib
import io
import itertools
import json
import math
import os
import sys
import time
from collections import deque
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "backend"))
import beta
import bhav_archive
import morning

DATA = Path(os.environ.get("IDEAS_DATA") or HERE / ".ideas-data") / "bhav"
START, END = dt.date(2016, 10, 3), dt.date(2026, 12, 18)
COST = .49  # percentage points, round trip, as in the Ideas study
LABELS = ["touch", "finish", "dip"]
# Pin the exact weekday file calendar. A missing archive must not silently
# advance the fifth session or shorten the training and validation samples.
CALENDAR = "20e4fbc79252148c62e7946925999f9266798a83d72488062f6f82e56ca78ed4"


def dates(start=START, end=END):
    for i in range((end - start).days + 1):
        day = start + dt.timedelta(days=i)
        if day.weekday() < 5:
            yield day, DATA / day.strftime("%Y%m%d.zip")


def fetch(start=START, end=END):
    DATA.mkdir(parents=True, exist_ok=True)
    with bhav_archive._session() as http:
        for day, path in dates(start, end):
            if path.exists():
                continue
            state, body, _ = bhav_archive.fetch(http, "cm", day)
            if state == "blocked":
                raise RuntimeError(f"Could not check {day}, retry later")
            if state == "ok":
                read(day, body)
                path.write_bytes(body)
            time.sleep(.2)


def read(day, body):
    if day >= bhav_archive.UDIFF_FROM:
        return morning.read_day(day, body)
    # CM's older layout lacks company names. Match the live reader's filters.
    result = {}
    # 13 July 2020 was published with a two-digit year.
    stamps = {day.strftime(fmt).upper() for fmt in ("%d-%b-%Y", "%d-%b-%y")}
    for r in csv.DictReader(io.StringIO(bhav_archive._text("cm", body) or "")):
        if r["TIMESTAMP"].strip().upper() not in stamps:
            raise ValueError(f"Wrong date in {day}")
        if r["SERIES"].strip() != "EQ" or not r["ISIN"].startswith("INE"):
            continue
        try:
            nums = [float(r[k]) for k in ("OPEN", "HIGH", "LOW", "CLOSE", "TOTTRDQTY", "TOTTRDVAL")]
        except (TypeError, ValueError):
            continue
        o, h, low, c, _, _ = nums
        sym = r["SYMBOL"].strip()
        if sym and all(math.isfinite(x) and x > 0 for x in nums) and low <= min(o, c) <= max(o, c) <= h:
            result[sym] = morning.Bar(r["ISIN"], sym, *nums)
    if len(result) < 600:
        raise ValueError(f"Incomplete NSE equity file for {day}")
    return result


def outcome(last, future):
    """No replacing a missing or locked observation by the next stock in rank."""
    if len(future) != beta.HOLD:
        raise ValueError("Expected five sessions")
    prev = last
    for bar in future:
        if not bar or bar.isin != last.isin or abs(bar.open / prev.close - 1) >= .21:
            return None
        prev = bar
    if future[0].high == future[0].low:
        return None
    base = future[0].open
    peak = max(b.high for b in future)
    trough = min(b.low for b in future)
    close = future[-1].close
    return (peak * 100 >= base * (100 + beta.TARGET), close * 100 >= base * (100 + beta.TARGET),
            trough * 100 <= base * (100 - beta.DIP), (close / base - 1) * 100,
            (trough / base - 1) * 100, (base / last.close - 1) * 100)


def replay(start=START, end=END, calendar=CALENDAR):
    window = deque(maxlen=beta.WINDOW + beta.HOLD)
    frames, sessions = [], []
    files = [(day, path) for day, path in dates(start, end) if path.exists()]
    stamp = ",".join(day.strftime("%Y%m%d") for day, _ in files)
    if hashlib.sha256(stamp.encode()).hexdigest() != calendar:
        raise ValueError(f"Calendar mismatch, found {len(files)}. Check --fetch.")
    for day, path in files:
        sessions.append(str(day))
        window.append((day, read(day, path.read_bytes())))
        if len(window) < window.maxlen:
            continue
        signal = window[beta.WINDOW - 1][0]
        if signal.year <= start.year:
            continue
        bars = [s for _, s in window]
        history, future = bars[:beta.WINDOW], bars[beta.WINDOW:]
        syms, f = beta.features(history)
        if not syms:
            raise ValueError(f"No eligible companies on {signal}")
        result = [outcome(history[-1][s], [d.get(s) for d in future]) for s in syms]
        df = pd.DataFrame(f)
        df["symbol"], df["date"], df["end"] = syms, str(signal), str(day)
        df["complete"] = [r is not None for r in result]
        columns = LABELS + ["ret", "low", "gap"]
        df[columns] = np.array([r or (False, False, False, np.nan, np.nan, np.nan) for r in result])
        frames.append(df)
        if len(frames) % 250 == 0:
            print("Replayed through", day, flush=True)
    return pd.concat(frames, ignore_index=True), list(f), sessions


def fit(train, keys):
    """Equal-frequency bins plus tails. Ridge shrinks sparse bins toward zero."""
    from scipy.optimize import minimize
    from scipy.sparse import csr_matrix
    from scipy.special import expit
    terms, columns, offset = {}, [], 1
    for key in keys:
        cuts = np.unique(np.quantile(train[key], [.01, .05, .1, .2, .3, .4, .5, .6, .7, .8, .9, .95, .99]))
        columns.append(offset + np.searchsorted(cuts, train[key], side="right"))
        terms[key] = dict(cuts=cuts.tolist())
        offset += len(cuts) + 1
    indices = np.column_stack([np.zeros(len(train), dtype=int)] + columns)
    design = csr_matrix((np.ones(indices.size), indices.ravel(),
                         np.arange(0, indices.size + 1, indices.shape[1])), shape=(len(train), offset))

    def logistic(label):
        y = train[label].to_numpy()
        penalty = 100.

        def loss(w):
            z = design @ w
            reg = w * penalty
            reg[0] = 0
            return (np.logaddexp(0, z).sum() - y @ z + .5 * w @ reg,
                    design.T @ (expit(z) - y) + reg)

        res = minimize(loss, np.zeros(offset), jac=True, method="L-BFGS-B",
                       options=dict(ftol=1e-10, maxiter=300))
        if not res.success:
            raise RuntimeError(res.message)
        return res.x

    weights = np.column_stack([logistic(label) for label in LABELS]).round(8)
    i = 1
    for t in terms.values():
        stop = i + len(t["cuts"]) + 1
        t["weights"] = weights[i:stop].tolist()
        i = stop
    return dict(version=beta.VERSION, hold=beta.HOLD, target=beta.TARGET, dip=beta.DIP,
                limit=beta.LIMIT, terms=terms, intercept=weights[0].tolist())


def select(frame, score):
    """Same top-three function and alphabetical tie break as the API."""
    picks = []
    for idx in frame.groupby("date", sort=False).indices.values():
        picks.extend(idx[beta.top(score[idx])])
    return frame.iloc[picks]


def metrics(frame):
    ok = frame[frame.complete]
    rates = {k + "_pct": round(float(frame[k].mean()) * 100, 2) for k in LABELS}
    net = ok.ret - COST
    return dict(signals=len(frame), dates=frame.date.nunique(), unknown=len(frame) - len(ok),
                hits=int(frame.touch.sum()), **rates, close_net_pct=round(net.mean(), 2),
                median_net_pct=round(net.median(), 2), loss_pct=round((net < 0).mean()*100, 2),
                p05_net_pct=round(net.quantile(.05), 2), worst_low_pct=round(ok.low.min(), 2),
                target_proxy_net_pct=round(np.where(ok.touch, beta.TARGET - COST, net).mean(), 2))


def choose(validation, pred):
    trials = []
    for w, d, floor in itertools.product([0, .5, 1, 2], [0, .25, .5, .75, 1, 1.5], [.15, .2, .25, .3]):
        rule = dict(finish=w, dip=d, floor=floor)
        chosen = select(validation, beta.scores(pred, rule))
        if chosen.empty:
            continue
        m = metrics(chosen)
        # Require broad coverage and prefer variants profitable at the fifth
        # close after costs. Optimise target frequency with a downside penalty.
        utility = m["touch_pct"] + .5 * (m["finish_pct"] - m["dip_pct"])
        trials.append(dict(rule=rule, utility=round(utility, 3), **m))
    covered = [t for t in trials if t["dates"] >= .4 * validation.date.nunique()]
    winner = max(covered, key=lambda t: (t["close_net_pct"] > 0, t["utility"], t["signals"]))
    return winner, trials


def interval(chosen, universe):
    """Paired 20-session moving-block bootstrap, preserving within-date clustering."""
    n = universe.groupby("date").touch.mean()
    daily = chosen.groupby("date").touch.agg(["sum", "size"]).reindex(n.index, fill_value=0)
    rng = np.random.default_rng(147)
    starts = rng.integers(0, len(n), (3000, math.ceil(len(n)/20), 1))
    idx = ((starts + np.arange(20)) % len(n)).reshape(3000, -1)[:, :len(n)]
    count = daily["size"].to_numpy()[idx].sum(axis=1)
    hits = daily["sum"].to_numpy()[idx].sum(axis=1)
    expected = (daily["size"] * n).to_numpy()[idx].sum(axis=1)
    return dict(touch_ci=np.percentile(100 * hits / count, [2.5, 97.5]).round(2).tolist(),
                excess_ci_pp=np.percentile(100 * (hits - expected) / count, [2.5, 97.5]).round(2).tolist())


def diagnostics(frame, selected):
    """Exploratory cuts after seeing the primary result. Never re-fit on them."""
    subset = selected[selected.market_pct <= beta.DECLINE]
    control = frame[frame.date.isin(subset.date)]
    atr = select(control, control.atr_pct.to_numpy())
    return dict(decline=metrics(subset), eligible=metrics(control), atr=metrics(atr),
                recovery=metrics(subset[subset.breadth >= .6]),
                high_range=metrics(selected[selected.atr_pct >= 5]),
                rising_market=metrics(selected[selected.market_pct > 0]))


def study(frame, keys, sessions):
    # No forward observation used to fit or select crosses a split.
    train = frame[(frame.end < "2022") & frame.complete]
    validation = frame[(frame.date >= "2022") & (frame.end < "2024")]
    test = frame[frame.date >= "2024"]
    print("Fitting on", len(train), "complete observations", flush=True)
    model = fit(train, keys)
    winner, trials = choose(validation, beta.predict(validation, model))
    model["rule"] = winner["rule"]
    print("Frozen validation choice", winner, flush=True)
    pred = beta.predict(test, model)
    selected = select(test, beta.scores(pred, model["rule"])).copy()
    selected["rank"] = selected.groupby("date").cumcount() + 1
    proof = dict(start=test.date.min(), through=test.end.max(), cost_pct=COST,
                 **metrics(selected), **interval(selected, test))
    matched = test.groupby("date").touch.mean().loc[selected.date]
    proof["matched_pct"] = round(matched.mean() * 100, 2)
    proof["total_dates"] = test.date.nunique()
    model["proof"] = proof
    comparisons = {key: metrics(select(test, score)) for key, score in {
        "volume": test.volume_x.to_numpy(), "momentum": test.week_pct.to_numpy(),
        "reversal": -test.week_pct.to_numpy(), "breakout": test.breakout_pct.to_numpy(),
        "atr": test.atr_pct.to_numpy(), "touch_only": pred[0]}.items()}
    # Each of the five offsets independently samples a non-overlapping
    # schedule. Keep an empty date empty instead of sliding to tomorrow.
    phase = selected.date.map({d: i % beta.HOLD for i, d in enumerate(test.date.unique())})
    weekly = {str(i): metrics(selected[(phase == i) & (selected["rank"] == 1)]) for i in range(beta.HOLD)}
    checks = dict(validation=diagnostics(validation, select(validation, beta.scores(
        beta.predict(validation, model), model["rule"]))), recent=diagnostics(test, selected))
    proof["decline"] = dict(threshold=beta.DECLINE, **checks["recent"]["decline"])
    proof["atr"] = comparisons["atr"]
    proof["top"] = metrics(selected[selected["rank"] == 1])
    ok = selected[selected.complete]
    # Measure how much opening gaps, repeated names and costs matter.
    dedup = []
    last = {}
    calendar = {d: i for i, d in enumerate(test.date.unique())}
    for i, r in selected.iterrows():
        if calendar[r.date] - last.get(r.symbol, -beta.HOLD) >= beta.HOLD:
            dedup.append(i)
            last[r.symbol] = calendar[r.date]
    robustness = dict(no_overlap_same_stock=metrics(selected.loc[dedup]),
                      open_within_2pct=metrics(ok[ok.gap.abs() <= 2]),
                      plus_one_pct_cost=round(ok.ret.mean() - COST - 1, 2),
                      touched_and_dipped=int(((ok.touch == 1) & (ok.dip == 1)).sum()),
                      touched_then_closed_negative=int(((ok.touch == 1) & (ok.ret < 0)).sum()))
    by_regime = {k: metrics(g) for k, g in selected.groupby(
        np.where(selected.market_pct >= 0, "market_up_5d", "market_down_5d"))}
    report = dict(files=len(sessions), first=sessions[0], last=sessions[-1],
                  train=len(train), features=keys, validation_choice=winner,
                  holdout=proof, unfiltered=metrics(test), comparisons=comparisons,
                  by_year={k: metrics(g) for k, g in selected.groupby(selected.date.str[:4])},
                  by_rank={str(k): metrics(g) for k, g in selected.groupby("rank")},
                  weekly=weekly, robustness=robustness, by_regime=by_regime, exploratory=checks, trials=trials)
    print(json.dumps({k: v for k, v in report.items() if k != "trials"}, indent=2))
    return model, report, selected


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--publish", action="store_true")
    args = parser.parse_args()
    if args.fetch:
        fetch()
    else:
        frame, keys, sessions = replay()
        model, report, selected = study(frame, keys, sessions)
        selected.to_csv(DATA.parent / "beta-holdout.csv", index=False)
        if args.publish:
            for path, value in [(beta.MODEL, model), (HERE / "beta-study.json", report)]:
                path.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8")
