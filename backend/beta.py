"""Beta proprietary technique. Shared, point-in-time feature and ranking code.

Prices are unadjusted NSE equity bhavcopies. The next opening price and the
five subsequent highs are outcomes only. Nothing here reads them.
"""
import json
from functools import lru_cache
from pathlib import Path

import numpy as np

WINDOW = 21
HOLD = 5
TARGET = 10
DIP = 7
LIMIT = 3
DECLINE = -3.0
VERSION = 1
MODEL = Path(__file__).with_name("beta_model.json")


def features(history, *, extended=False):
    """One cross-section. Return symbols in stable tie order and one array per input."""
    if len(history) != WINDOW:
        raise ValueError("Beta needs 21 completed sessions")
    last = history[-1]
    symbols = sorted(s for s, b in last.items()
                     if b.close >= 50 and b.value >= 5e7 and b.high > b.low
                     and all(s in day and day[s].isin == b.isin for day in history[:-1]))
    if not symbols:
        return [], {}
    # Bar's six numeric fields follow ISIN and company name.
    o, h, low, c, v, value = np.array([[day[s][2:] for s in symbols] for day in history]).transpose(2, 0, 1)
    gaps = o[1:] / c[:-1] - 1
    ret = c[1:] / c[:-1] - 1
    turnover = np.median(value[:-1], axis=0) / 1e7
    # Avoid discontinuities and shares with one-price sessions. Exclude a
    # close pinned to an apparent price band (the band itself isn't in CM).
    pinned = ((c[-1] == h[-1]) | (c[-1] == low[-1])) & (abs(ret[-1]) >= .048)
    keep = ((turnover >= 10) & (abs(gaps).max(axis=0) < .21)
            & (h > low).all(axis=0) & ~pinned)
    if not keep.any():
        return [], {}
    tr = (np.maximum(h[1:], c[:-1]) - np.minimum(low[1:], c[:-1])) / c[:-1]
    location = (c[-1] - low[-1]) / (h[-1] - low[-1])
    daily = ret[-1]
    week = c[-1] / c[-6] - 1
    vol = v[-1] / np.median(v[:-1], axis=0)
    atr = tr.mean(axis=0)
    market = np.median(week[keep])
    breadth = (daily[keep] > 0).mean()
    f = dict(
        turnover_cr=turnover, volume_x=vol,
        sustained_x=np.minimum(v[-1], v[-2]) / np.median(v[:-2], axis=0),
        change_pct=daily * 100, week_pct=week * 100,
        month_pct=(c[-1] / c[0] - 1) * 100,
        gap_pct=gaps[-1] * 100, location=location,
        breakout_pct=(c[-1] / h[:-1].max(axis=0) - 1) * 100,
        atr_pct=atr * 100, atr5_pct=tr[-5:].mean(axis=0) * 100,
        range_ratio=tr[-3:].mean(axis=0) / np.maximum(atr, 1e-8),
        volatility=ret.std(axis=0) * 100,
        upside_pct=(h[1:] / o[1:] - 1).mean(axis=0) * 100,
        downside_pct=(1 - low[1:] / o[1:]).mean(axis=0) * 100,
        best_day=ret.max(axis=0) * 100, worst_day=ret.min(axis=0) * 100,
        gap_bias=gaps.mean(axis=0) * 100,
        volume_pressure=(v[1:] * np.sign(ret)).sum(axis=0) / v[1:].sum(axis=0),
        relative_pct=(week - market) * 100,
        breadth=np.full_like(week, breadth), market_pct=np.full_like(week, market * 100),
        close_volume=(location - .5) * np.log1p(vol),
        impulse=daily / np.maximum(atr, 1e-8),
    )
    if extended:
        up = np.sqrt(np.mean(np.maximum(ret, 0)**2, axis=0))
        down = np.sqrt(np.mean(np.minimum(ret, 0)**2, axis=0))
        # Zero returns count on both sides. One basis point stabilises flat histories.
        f.update(up_rms=up*100, down_rms=down*100, asymmetry=up/(down+.0001))
        f.update({f"day_{i}": r for i, r in enumerate(ret)})
    return np.asarray(symbols)[keep].tolist(), {k: a[keep] for k, a in f.items()}


def predict(f, model):
    """Three regularised additive logits. The lab exports only cuts and weights."""
    logits = np.tile(model["intercept"], (len(f["atr_pct"]), 1))
    for key, term in model["terms"].items():
        bins = np.searchsorted(term["cuts"], f[key], side="right")
        logits += np.asarray(term["weights"])[bins]
    return (1 / (1 + np.exp(-logits))).T


def scores(predictions, rule):
    touch, finish, dip = predictions
    return np.where(touch >= rule["floor"],
                    touch + rule["finish"] * finish - rule["dip"] * dip, -np.inf)


def top(score):
    """Stable because features() supplies alphabetical order. Never pad a short list."""
    valid = np.flatnonzero(np.isfinite(score))
    return valid[np.argsort(-score[valid], kind="stable")[:LIMIT]]


@lru_cache(maxsize=1)
def model():
    data = json.loads(MODEL.read_text(encoding="utf-8"))
    if (data["version"], data["target"], data["hold"], data["dip"], data["limit"]) != (
            VERSION, TARGET, HOLD, DIP, LIMIT):
        raise ValueError("Rebuild the Beta study for this recipe")
    return data


# The original additive model above stays available to reproduce the comparison.
# The live list gates on upward first crossings and ranks by range capacity.
UPSIDE = MODEL.with_name("beta_upside.json")
RACE = dict(version=2, target=TARGET, stop=5, hold=HOLD, floor=.20, session_floor=.30,
            correlation=.85, limit=LIMIT, decline=DECLINE, cost=.49)
RETURNS = tuple(f"day_{i}" for i in range(WINDOW-1))


@lru_cache(maxsize=1)
def upside_model():
    data = json.loads(UPSIDE.read_text(encoding="utf-8"))
    if data["recipe"] != RACE or data["classes"] != ["stop", "target", "time"]:
        raise ValueError("Rebuild the upside study for this recipe")
    return data


def record():
    return upside_model()["proof"]


def probabilities(inputs, fitted):
    """Score the exported decision trees without loading the training library."""
    x = np.column_stack([inputs[key] for key in fitted["keys"]])
    if not np.isfinite(x).all():
        raise ValueError("Incomplete Beta inputs")
    logits = np.tile(np.asarray(fitted["intercept"], dtype=float), (len(x), 1))
    ids = np.arange(len(x))
    for k, tree in enumerate(fitted["trees"]):
        # Each node is [column, threshold, left, right, value]. Leaves point
        # to themselves so uneven branches can be evaluated together.
        column, threshold, left, right, value = np.asarray(tree).T
        node = np.zeros(len(x), dtype=int)
        for _ in range(fitted["depth"]):
            smaller = x[ids, column.astype(int)[node]] <= threshold[node]
            node = np.where(smaller, left[node], right[node]).astype(int)
        logits[:, k % 3] += value[node]
    p = np.exp(logits - logits.max(axis=1, keepdims=True))
    return p / p.sum(axis=1, keepdims=True)


def select_upside(target, returns, atr, *, floor=RACE["floor"], session_floor=RACE["session_floor"]):
    """Require upside evidence, then order by average true range."""
    valid = np.flatnonzero(np.isfinite(target) & np.isfinite(atr) & (target >= floor))
    if not len(valid) or target[valid].max() < session_floor:
        return []
    order = valid[np.argsort(-atr[valid], kind="stable")]
    selected, traces = [], []
    for i in order:
        if not np.isfinite(returns[i]).all():
            continue
        trace = returns[i] - np.mean(returns[i])
        length = np.linalg.norm(trace)
        if length > 0:
            trace = trace / length
        if any(np.dot(other, trace) >= RACE["correlation"] for other in traces):
            continue
        selected.append(i)
        traces.append(trace)
        if len(selected) >= LIMIT:
            break
    return selected


def rank(history, fitted=None):
    symbols, f = features(history, extended=True)
    if not symbols:
        return dict(eligible=0, rows=[])
    fitted = fitted or upside_model()
    probs = probabilities(f, fitted)
    selected = select_upside(probs[:, 1], np.column_stack([f[k] for k in RETURNS]), f["atr_pct"])
    rows = []
    for i in selected:
        symbol = symbols[i]
        bar = history[-1][symbol]
        rows.append(dict(
            symbol=symbol, name=bar.name, close=bar.close, prior_high=bar.high,
            target_first_pct=round(float(probs[i, 1]) * 100, 1),
            **{k: round(float(f[k][i]), 2) for k in (
                "turnover_cr", "volume_x", "change_pct", "week_pct", "atr_pct",
                "breakout_pct", "relative_pct", "asymmetry", "range_ratio")}))
    market = float(f["market_pct"][0])
    # Truncate so an abstention just below the threshold never displays as 30%.
    best = int(float(probs[:, 1].max())*10000)/100
    return dict(eligible=len(symbols), rows=rows, market_pct=round(market, 2),
                best_score_pct=best,
                breadth_pct=round(float(f["breadth"][0])*100, 1), decline=market <= DECLINE)
