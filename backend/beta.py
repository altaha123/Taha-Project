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


def features(history):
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


@lru_cache(maxsize=1)
def record():
    fitted = model()
    stress = json.loads(MODEL.with_name("beta_stress.json").read_text(encoding="utf-8"))
    if (stress["version"], stress["rule"], stress["decline_pct"]) != (VERSION, fitted["rule"], DECLINE):
        raise ValueError("Rebuild the Beta stress test for this recipe")
    return dict(fitted["proof"], earlier_decline=stress["decline"])


def rank(history, fitted=None):
    symbols, f = features(history)
    if not symbols:
        return dict(eligible=0, rows=[])
    fitted = fitted or model()
    selected = top(scores(predict(f, fitted), fitted["rule"]))
    rows = []
    for i in selected:
        symbol = symbols[i]
        bar = history[-1][symbol]
        rows.append(dict(symbol=symbol, name=bar.name, close=bar.close,
                         **{k: round(float(f[k][i]), 2) for k in (
                             "turnover_cr", "volume_x", "change_pct", "week_pct",
                             "atr_pct", "breakout_pct", "relative_pct")}))
    market = float(f["market_pct"][0])
    return dict(eligible=len(symbols), rows=rows, market_pct=round(market, 2),
                decline=market <= DECLINE)
