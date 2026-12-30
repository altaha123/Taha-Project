"""Altaha's recovery experiment. Same decision and exit functions in replay and paper mode."""
import itertools
import json
from functools import lru_cache
from pathlib import Path

import numpy as np

VERSION = "rebound-1"
TERMS = (10, 20)
STOPS = (4, 6, 8, 10)
COST = .49                          # percentage points of entry value
TARGET = 10 + COST
SIZE = 5
WEIGHT = .05                       # per slot, no leverage or reinvestment within a batch
STUDY = Path(__file__).with_name("rebound_study.json")
# 256 timing rules and 1,024 cross-sectional rankings. Order is part of the version.
GATES = list(itertools.product((10, 20, 30, 100), (-5, -3, -1, 100),
                               (30, 45, 55, 65), (0, 10, 20, 30)))
RANKS = list(itertools.product(range(4), repeat=5))
FACTORS = (
    ("range near 3%", "range near 4.5%", "range near 6%", "wide daily range"),
    ("early momentum", "relative strength on weak days", "upside vs downside volatility", "intraday strength"),
    ("five-day dip", "three-day dip", "near the prior high", "five-day strength"),
    ("strong close", "quiet pullback", "positive volume pressure", "contracting range"),
    ("shallow worst day", "small downside vs range", "strongest up day", "frequent gains"),
)


@lru_cache(maxsize=1)
def study():
    data = json.loads(STUDY.read_text())
    if data["version"] != VERSION:
        raise ValueError("Wrong rebound study version")
    return data


def _percentiles(values):
    # Average rank for ties. Scale to integer points before comparing recipes.
    values = np.asarray(values)
    _, inverse, counts = np.unique(values, return_inverse=True, return_counts=True)
    return (2 * counts.cumsum() - counts)[inverse].astype(np.int32)


def inputs(f):
    """Use the existing liquid EQ cohort and its 20 trailing daily returns."""
    r = np.stack([f[f"day_{i}"] for i in range(20)])
    breadth = (r > 0).mean(axis=1) * 100
    prior = breadth[-6:-1].min()
    # Worst rolling week ending anywhere in the previous five sessions.
    weeks = [np.median((1 + r[i-5:i]).prod(axis=0) - 1) * 100 for i in range(15, 20)]
    state = [float(prior), float(min(weeks)), float(breadth[-1]), float(breadth[-1] - prior)]
    weak = np.argsort(np.median(r, axis=1), kind="stable")[:5]
    atr = f["atr_pct"]
    groups = (
        (-abs(atr-3), -abs(atr-4.5), -abs(atr-6), atr),
        ((1+r[:15]).prod(axis=0), r[weak].sum(axis=0) / atr, f["asymmetry"],
         f["month_pct"] - 20*f["gap_bias"]),
        (-f["week_pct"], -(1+r[-3:]).prod(axis=0), f["breakout_pct"], f["week_pct"]),
        (f["location"], -f["volume_x"], f["volume_pressure"], -f["range_ratio"]),
        (f["worst_day"], -f["down_rms"]/atr, f["best_day"], (r > 0).sum(axis=0)),
    )
    return state, np.array([[_percentiles(x) for x in group] for group in groups])


def passes(state, gate):
    low, week, now, gain = state
    sell, damage, turn, jump = gate
    return low <= sell and week <= damage and now >= turn and gain >= jump


def leaders(points, recipe):
    """Ties go to the alphabetically first symbol, as in beta.features."""
    total = sum(group[i] for group, i in zip(points, recipe))
    return np.argsort(-total, kind="stable")[:SIZE]


# The follow-up experiment is fixed separately from the unsuccessful recovery search.
DECLINE_BREADTH = 10
DISCOUNT = 2
LIMIT_STOP = 8
LIMIT_RANK = (1, 0, 0, 3, 2)


def limit_paths(raw, closes, discount=DISCOUNT):
    """One session only. Require a trade below the limit, never assume queue priority.

    In a gap down the opening print takes precedence. For an intraday entry
    ignore the session high because it might have preceded the fill. Only a
    close at or above target proves a post-entry hit. The low still counts.
    """
    bars = np.array(raw, dtype=float, copy=True)
    if discount:
        level = np.asarray(closes)*(1-discount/100)
        opening = bars[:, 0, 0]
        missed = np.isfinite(opening) & (bars[:, 0, 2] >= level)
        later = opening > level
        bars[later, 0, 0] = level[later]
        bars[later, 0, 1] = np.maximum(level[later], bars[later, 0, 3])
        bars[missed] = np.nan
    else:
        missed = np.zeros(len(raw), dtype=bool)
    return bars, missed


def limit_result(raw, closes, discount=DISCOUNT):
    bars, missed = limit_paths(raw, closes, discount)
    net, why, when = exits(bars, LIMIT_STOP)
    why = why.astype("<U8")
    why[missed] = "unfilled"
    return net, why, when, bars


def scan(symbols, f, last):
    if len(symbols) < SIZE:
        return None
    state, points = inputs(f)
    rows = []
    if state[2] <= DECLINE_BREADTH:
        for i in leaders(points, LIMIT_RANK):
            s = symbols[i]
            b = last[s]
            rows.append(dict(symbol=s, name=b.name, isin=b.isin, close=b.close,
                             limit=round(b.close*(1-DISCOUNT/100), 4),
                             atr=round(float(f["atr_pct"][i]), 2),
                             week=round(float(f["week_pct"][i]), 2)))
    plans = {}
    report = study()
    for term, result in report["limit"].items():
        # Keep the full parameter sweep in the offline study, out of the daily API.
        plans[term] = dict(rows=rows if term == "20" else [], recovery=report["plans"][term]["test"],
                           **{k: result[k] for k in ("design", "check", "test", "continuous")})
    return dict(breadth=state[2], threshold=DECLINE_BREADTH, discount=DISCOUNT,
                stop=LIMIT_STOP, plans=plans, count=len(symbols), version=VERSION,
                cost=COST, target=TARGET, weight=WEIGHT, size=SIZE, history=report["history"])


def path(row, bars):
    """Raw OHLC until the first unreliable bar. Never inspect later data to choose a stock."""
    prior = row["close"]
    for bar in bars:
        if (not bar or bar[0] != row["isin"] or bar[2] <= bar[3]
                or abs(bar[1]/prior - 1) >= .21):
            break
        yield bar[1:5]
        prior = bar[4]


def exits(bars, stop, cost=COST):
    """Evaluate N equally long paths. NaN denotes missing prices. Day one is entry.

    Returns net %, reason, zero-based exit offset. An opening gap is observed
    first. Otherwise a same-bar collision goes to the stop. A completed exit
    is final even when a later session is missing.
    """
    prices = np.asarray(bars, dtype=float)
    o, h, low, c = prices.transpose(2, 0, 1)
    entry = o[:, :1]
    floor = entry * (1 - stop/100)
    goal = entry * (1 + TARGET/100)
    missing = ~np.isfinite(prices).all(axis=2)
    hit = (o >= goal - 1e-9) | ((low > floor + 1e-9) & (h >= goal - 1e-9))
    stopped = (low <= floor + 1e-9) & ~hit
    event = hit | stopped | missing
    event[:, -1] = True
    days = event.argmax(axis=1)
    j = np.arange(len(days)), days
    price = np.where(hit[j], goal[:, 0], np.where(stopped[j], np.minimum(o[j], floor[:, 0]), c[j]))
    net = 100 * (price / entry[:, 0] - 1) - cost
    net[missing[j]] = np.nan
    reason = np.select([missing[j], hit[j], stopped[j]], ["unknown", "target", "stop"], default="time")
    return net.round(8), reason, days
