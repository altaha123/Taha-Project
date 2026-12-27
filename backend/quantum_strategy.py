"""Long-only experiments shared by the offline replay and live paper ledger."""
from functools import lru_cache
import json
from pathlib import Path

import numpy as np
import quantum_model as trees

TERMS = (5, 10, 60)
COST = .49
CAPITAL = 1_000_000
VERSION = 'path-2026-1'
MODEL = Path(__file__).with_name('quantum_strategy.json')


def distance(atr, n):
    """Percentage of the next open. ATR is measured at the signal close."""
    if n == 60:
        return np.round(np.clip(2.5 * atr, 7, 15), 2).astype(float)
    return np.round(np.clip(1.7 * atr, 4, 10), 2).astype(float)


def evaluate(paths, stops, n, *, capped=False):
    """Vectorised cohorts of complete, continuity-checked OHLC paths.

    The open has priority. Within ambiguous sessions charge the stop first.
    A trailing floor calculated from a close only applies on the next bar.
    """
    if n not in TERMS or paths.shape[1:] != (n, 4):
        raise ValueError('Invalid price path')
    entry = paths[:, 0, 0]
    price = paths[:, -1, 3].copy()
    floor = entry * (1 - stops / 100)
    when = np.full(len(paths), n - 1)
    reason = np.full(len(paths), 'Time', dtype='<U8')
    active = np.ones(len(paths), dtype=bool)
    milestones = np.zeros(len(paths))
    previous = np.zeros(len(paths))
    high_close = entry.copy()
    for i in range(n):
        op, high, low, close = paths[:, i].T
        if n != 60 or capped:
            goal = entry * (1.20 if n == 60 else 1.10)
            hit = active & (op >= goal - 1e-8)
            hit |= active & (low > floor + 1e-8) & (high >= goal - 1e-8)
            price[hit], reason[hit], when[hit], milestones[hit] = goal[hit], 'Target', i, (20 if n == 60 else 10)
            active[hit] = False
        sell = active & (low <= floor + 1e-8)
        price[sell] = np.minimum(op[sell], floor[sell])
        reason[sell] = np.where(op[sell] < floor[sell], 'Gap',
                                np.where(floor[sell] >= entry[sell], 'Trail', 'Stop'))
        when[sell] = i
        active[sell] = False
        if n == 60:
            move = 100 * (close / entry - 1)
            held = np.minimum(previous, move)
            milestones[active] = np.maximum(milestones[active], held[active])
            previous = move
            high_close = np.maximum(high_close, close)
            trail = high_close * (1 - .7 * stops / 100)
            floor = np.where(high_close >= 1.20 * entry - 1e-8, np.maximum(entry, trail), floor)
    return dict(net=100 * (price / entry - 1) - COST, held=milestones, reason=reason,
                when=when, price=price, entry=entry)


def market_ok(week, breadth):
    return (week >= 0) & (breadth >= .45)


@lru_cache(maxsize=1)
def load():
    pack = json.loads(MODEL.read_text())
    if pack['version'] != VERSION:
        raise ValueError('Strategy model version mismatch')
    return pack


def predict(x, atr, turnover, model, n):
    """Score before selecting. Net score buckets are determined on calibration data only."""
    preds = {}
    for k, head in model['goals'].items():
        score = trees.raw(x, head)
        preds[k] = np.interp(score, head['x'], head['p'])
    primary = '20' if n == 60 else '10'
    if n == 60:
        preds['35'] = np.minimum(preds['35'], preds['20'])
        preds['50'] = np.minimum(preds['50'], preds['35'])
    ret = model['return']
    signal = trees.margin(x, ret)
    ids = np.searchsorted(ret['edges'], signal)
    mean = np.asarray(ret['means'])[ids]
    variance = np.asarray(ret['variances'])[ids]
    stop = distance(atr, n)
    # Quadratic log-growth approximation, half Kelly. Half the risk of full Kelly,
    # 0.75% stop risk, 12% capital and 0.1% of normal daily traded value at most.
    weight = np.minimum(.12, .75 / (stop + COST))
    weight = np.minimum(weight, turnover * 1e7 * .001 / CAPITAL)
    weight = np.minimum(weight, .5 * np.maximum(0, mean) * 100 / np.maximum(1, variance))
    weight = np.floor(weight * 10000) / 10000
    growth = weight * mean - .5 * weight ** 2 * variance / 100
    # Guard against low-probability positive skew. Break ties with unrounded forecasts.
    allowed = (preds[primary] >= model['min_p']) & (growth > 0) & (weight > 0)
    return dict(p=preds, stop=stop, mean=mean, weight=weight, growth=growth,
                signal=signal, allowed=allowed, primary=primary)


def order(scores):
    """Rank qualifying shares by calibrated upside probability, then expected return score,
    then risk-adjusted growth — avoiding lowest-ATR inversion when calibration deciles tie."""
    return np.lexsort((-scores['growth'], -scores['signal'],
                       -scores['p'][scores['primary']], ~scores['allowed']))


def daily(symbols, features):
    pack = load()
    x = np.column_stack([features[k] for k in pack['keys']]).astype('float32')
    week, breadth = features['market_pct'][0], features['breadth'][0]
    result = dict(version=VERSION, market=bool(market_ok(week, breadth)),
                  week=round(float(week), 3), breadth=round(float(breadth * 100), 2), plans={})
    for n in TERMS:
        model = pack['models'][str(n)]
        scores = predict(x, x[:, pack['keys'].index('atr_pct')],
                         x[:, pack['keys'].index('turnover_cr')], model, n)
        ids = order(scores)
        selected = [int(i) for i in ids if scores['allowed'][i]][:3] if result['market'] else []
        items = []
        for i in ids[:8]:
            items.append(dict(symbol=symbols[i], stop=float(scores['stop'][i]),
                              weight=round(float(scores['weight'][i] * 100), 2) if i in selected else 0,
                              turnover_cr=float(x[i, pack['keys'].index('turnover_cr')]),
                              mean=round(float(scores['mean'][i]), 3),
                              p={k:round(float(p[i] * 100), 2) for k,p in scores['p'].items()},
                              eligible=bool(scores['allowed'][i])))
        result['plans'][str(n)] = dict(rows=items, count=len(selected),
                                      minimum=round(100 * model['min_p'], 2))
    return result


def cohort(picks, paths, n, cash, *, extra=0., stress=False, fixed=False, capped=False):
    """One paper group. Reserve capital for the entire window, even on early exits."""
    equity = np.full(n, float(cash))
    trades = []
    missing = 0
    valid = []
    if len(picks) != len(paths):
        raise ValueError('Mismatched picks and paths')
    for item, path in zip(picks, paths):
        if path is None:
            missing += 1
            if stress:
                equity -= cash * item['weight'] / 100 * .20
        else:
            valid.append((item, path))
    if valid:
        bars = np.asarray([path for _,path in valid], dtype=float)
        stops = np.array([5. if fixed else item['stop'] for item,_ in valid])
        result = evaluate(bars, stops, n, capped=capped)
        for i,(item,_) in enumerate(valid):
            entry = result['entry'][i]
            limit = min(cash * item['weight'] / 100, item['turnover_cr'] * 1e4)
            qty = int(limit // entry)
            if not qty:
                continue
            end = int(result['when'][i])
            cost = qty * entry * (COST + extra) / 100
            pnl = qty * (result['price'][i] - entry) - cost
            equity[:end] += qty * (bars[i,:end,3] - entry) - cost / 2
            equity[end:] += pnl
            trades.append(dict(symbol=item['symbol'], qty=qty, entry=float(entry), end=end,
                               exit=round(float(result['price'][i]),4), reason=str(result['reason'][i]),
                               net=round(float(result['net'][i])-extra,3), pnl=round(float(pnl),2),
                               held=round(float(result['held'][i]),3)))
    return equity, trades, missing
