"""The Quant Desk: slow ranks, two-sided risk and a paper basket. research/QUANT-DESK.md.

One features() serves the training script (research/quant_desk_build.py) and this server, so
what is live is what was tested. NumPy only. Never sends an order.
"""
from functools import lru_cache
import json
from pathlib import Path

import numpy as np

WINDOW = 274                # 252 sessions of history, a month skipped, and today
SIZE, KEEP, REVIEW = 25, 75, 20
COST = .49                  # % of the value that changes hands, round trip
MIN_TURNOVER, MIN_PRICE, MIN_TRADED = 1e8, 20, 240
MOVE = 10
MODEL = Path(__file__).with_name('quant_desk_model.json')
LEADER = ('mom_12_1', 'mom_6_1', 'near_high', 'trend_q')
MARKET = ('mkt_21', 'mkt_vol', 'breadth')
# Standard NSE split, bonus and consolidation ratios only — avoids erasing genuine
# >21% overnight F&O crashes that fall outside standard corporate-action ratios.
FRACS = np.array(sorted({
    1/100, 1/50, 1/25, 1/20, 1/10, 1/8, 1/6, 1/5, 1/4, 1/3, 2/5, 1/2,
    3/5, 2/3, 3/4, 4/5, 5/6, 1.5, 2., 2.5, 3., 4., 5., 10., 20.
}))


def adjust(o, h, low, c):
    """Remove splits and bonuses only when an overnight gap (>21% down or >27% up)
    matches a standard NSE split/bonus ratio within 3%. Genuine F&O overnight crashes
    that do not match a split ratio are preserved."""
    last = _fill(c)
    with np.errstate(invalid='ignore', divide='ignore'):
        gap = o[1:]/last[:-1]
        events = np.argwhere(((gap < .79) | (gap > 1.27)) & (last[:-1] >= 5))
    for t, j in events:
        g = gap[t, j]
        near = FRACS[np.argmin(abs(np.log(FRACS/g)))]
        if abs(near/g - 1) > .03:
            continue
        for a in (o, h, low, c):
            a[:t+1, j] *= near
    return o, h, low, c


def _fill(a):
    """Carry the last price over sessions a share missed."""
    seen = np.where(np.isfinite(a), np.arange(len(a))[:, None], -1)
    at = np.maximum.accumulate(seen, axis=0)
    return np.where(at >= 0, np.take_along_axis(a, np.maximum(at, 0), axis=0), np.nan)


def features(o, h, low, c, value, raw):
    """One cross-section from WINDOW sessions (rows) by shares (columns), prices adjusted.
    `raw` is the last session's own close. Returns the eligible columns and their inputs."""
    if len(c) != WINDOW:
        raise ValueError(f'The Quant Desk needs {WINDOW} sessions')
    value = np.nan_to_num(value.astype(float))
    traded = np.isfinite(c)
    keep = np.flatnonzero(traded[-1] & (traded[-253:].sum(axis=0) >= MIN_TRADED) & traded[:22].any(axis=0)
                          & (np.median(value[-60:], axis=0) >= MIN_TURNOVER) & (np.nan_to_num(raw) >= MIN_PRICE))
    if len(keep) < 50:
        return keep, {}
    was = traded[:, keep]
    c = _fill(c[:, keep].astype(float))
    o, h, low = (np.where(was, a[:, keep], c).astype(float) for a in (o, h, low))
    v = value[:, keep]
    ok = np.isfinite(c[-253])
    keep, c, o, h, low, v = keep[ok], c[:, ok], o[:, ok], h[:, ok], low[:, ok], v[:, ok]
    r = np.clip(np.nan_to_num(c[1:]/c[:-1]-1), -.5, .5)
    tr = np.nan_to_num((np.maximum(h[1:], c[:-1])-np.minimum(low[1:], c[:-1]))/c[:-1])
    m = r.mean(axis=1)
    t = np.arange(90.)-44.5
    lp = np.log(c[-90:])
    lp = lp-lp.mean(axis=0)
    corr = (t@lp)/np.sqrt((t@t)*(lp**2).sum(axis=0)+1e-12)
    vol = lambda n: r[-n:].std(axis=0)
    b = m[-126:]-m[-126:].mean()
    r63 = r[-63:]-r[-63:].mean(axis=0)
    # How often the past year's months touched +10%, and how often they fell 10%.
    starts = range(0, 232, 11)
    yc, yh, yl = c[-253:], h[-253:], low[-253:]
    ups = np.mean([np.nanmax(yh[s+1:s+22], axis=0) >= 1.10*yc[s] for s in starts], axis=0)
    dips = np.mean([np.nanmin(yl[s+1:s+22], axis=0) <= .90*yc[s] for s in starts], axis=0)
    f = dict(
        mom_12_1=c[-22]/c[-253]-1, mom_6_1=c[-22]/c[-127]-1, ret_63=c[-1]/c[-64]-1, ret_21=c[-1]/c[-22]-1,
        ret_5=c[-1]/c[-6]-1, near_high=c[-1]/h[-252:].max(axis=0), trend_q=corr**2*np.sign(corr),
        vol_252=vol(252), vol_60=vol(60), vol_21=vol(21),
        vol_shock=np.log((v[-5:].mean(axis=0)+1)/(np.median(v[-65:-5], axis=0)+1)),
        size=np.log(np.median(v[-60:], axis=0)), over_50=c[-1]/c[-50:].mean(axis=0)-1,
        over_200=c[-1]/c[-200:].mean(axis=0)-1, breakout_55=c[-1]/h[-56:-1].max(axis=0)-1,
        squeeze=tr[-10:].mean(axis=0)/(tr[-60:].mean(axis=0)+1e-9), atr=tr[-21:].mean(axis=0),
        max_day=r[-21:].max(axis=0), min_day=r[-21:].min(axis=0),
        skew=(r63**3).mean(axis=0)/((r63**2).mean(axis=0)**1.5+1e-12),
        steady=(r[-126:] > 0).mean(axis=0), beta=(b@(r[-126:]-r[-126:].mean(axis=0)))/(b@b+1e-12),
        up_volume=(v[-21:]*(r[-21:] > 0)).sum(axis=0)/(v[-21:].sum(axis=0)+1),
        illiquid=np.log((abs(r[-63:])/(v[-63:]+1e5)).mean(axis=0)+1e-16),
        overnight=np.nansum(o[-63:]/c[-64:-1]-1, axis=0), intraday=np.nansum(c[-63:]/o[-63:]-1, axis=0),
        past_ups=ups, past_dips=dips,
        mkt_21=np.full(len(keep), np.prod(1+m[-21:])-1), mkt_vol=np.full(len(keep), m[-21:].std()),
        breadth=np.full(len(keep), (c[-1] > c[-200:].mean(axis=0)).mean()))
    return keep, f


def pct_rank(x):
    """0 to 1 within the day, ties sharing their average."""
    x = np.asarray(x, dtype=float)
    s = np.sort(x)
    return (np.searchsorted(s, x, 'left')+np.searchsorted(s, x, 'right')+1)/(2*len(x))


@lru_cache(maxsize=1)
def model():
    pack = json.loads(MODEL.read_text(encoding='utf-8'))
    if pack['rule'] != dict(window=WINDOW, size=SIZE, keep=KEEP, review=REVIEW, cost=COST, move=MOVE):
        raise ValueError('Rebuild the Quant Desk model for this rule')
    return pack


def trees(x, fitted):
    """Sum of leaves. A node is [column, cut, left, right]; a leaf points at itself and holds its value."""
    out = np.full(len(x), float(fitted['base']))
    rows = np.arange(len(x))
    for tree in fitted['trees']:
        col, cut, left, right = np.asarray(tree, dtype=float).T
        col, left, right = col.astype(int), left.astype(int), right.astype(int)
        at = np.zeros(len(x), dtype=int)
        while True:
            to = np.where(x[rows, col[at]] <= cut[at], left[at], right[at])
            if (to == at).all():
                break
            at = to
        out += cut[at]
    return out


def score(f, pack=None):
    """Blend of three opinions for order. The two chances are read off the daily range alone:
    it beat a trained model at both (research/quant_desk_build.py)."""
    pack = pack or model()
    ranks = {k: pct_rank(f[k]) for k in pack['own']}
    x = np.column_stack([ranks[k] for k in pack['own']])
    rule = np.mean([ranks[k] for k in LEADER], axis=0)
    line = (x-.5)@np.asarray(pack['line'])
    tree = trees(x, pack['tree'])
    out = dict(rule=pct_rank(rule), line=pct_rank(line), tree=pct_rank(tree))
    out['blend'] = (out['rule']+out['line']+out['tree'])/3
    for side in ('up', 'down'):
        out[side] = np.interp(f['atr'], pack[side]['x'], pack[side]['p'])
    return out


def order(blend, symbols):
    """Best first, equal scores by symbol."""
    return sorted(range(len(symbols)), key=lambda i: (-blend[i], symbols[i]))


def review(held, ranked, size, keep):
    """Hold a share while it ranks in the first `keep`; fill the rest from the top."""
    place = {s: i for i, s in enumerate(ranked)}
    stay = [s for s in held if place.get(s, keep) < keep][:size]
    return stay+[s for s in ranked if s not in set(stay)][:size-len(stay)]
