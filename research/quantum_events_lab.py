"""Do filings, and how the market takes them, point to what a share does next?

    python research/quantum_events_lab.py fetch      NSE's filings and daily files, once, 2017 on
    python research/quantum_events_lab.py build      one row per company per session with news
    python research/quantum_events_lab.py test       the comparison, research/quantum-events.json
    python research/quantum_events_lab.py publish    the sums the site starts from

DECLARED BEFORE ANY RESULT WAS SEEN, 27 December 2026
Universe: company shares, Rs 20 or more, Rs 5 crore or more traded on the median of 20 days, delisted
companies included. An event is priced on the first session whose close came after the filing (15:30).
Bought at the next open. Held 5, 20 or 60 sessions, sold at the close. The lead is over the average
share of the same universe bought at the same open, after 0.49% (0.80% under Rs 10 crore a day).

Methods, each seeing only outcomes complete by the day it ranks:
  points   fixed points by kind, as the Catalysts page scored them, plus its price confirmation
  move     the first-day move alone
  kinds    the average lead of each kind so far, shrunk
  cells    the same, split by a bad, quiet or good first day
  ridge    kinds, first-day move, volume, trend, range and size together, updated every day
  prices   the ridge without the kinds: what is left if nobody reads the filing
  trees    boosted trees on the ridge's inputs, refitted each January

Rule: each day, the five highest of the day's events whose expected lead is above their cost (points
and move, which expect nothing in rupees, take their five highest above their usual level).
Chosen on 2019-2022: the method and horizon with the highest t on the net lead among those with 500
picks (Newey-West over the holding period). `trees` and `prices` are references and cannot be chosen,
because the server cannot update the first daily and the second is the control.

ADDED AFTER THE RESULT, the same day: no method had an edge. The averages by kind showed that shares
which fell on their results went on lagging, in both periods. `warning` measures that, beside shares
that fell as hard with nothing filed. It was found by looking, so it is evidence to be watched live
and not a declared test. It is a reason to wait, not a way to make money: nothing is sold short.
Then read once on 2023-2026. "Edge" means a net lead with t > 2 there. "News helps" means ridge beats
prices there with t > 2 on the same days. Twelve choices were possible, so a t near 2 is weak.
"""
import datetime as dt
import gzip
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

for _name in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS'):
    os.environ.setdefault(_name, '1')      # the work is split by process instead
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/'backend'))
import bhav_archive
import quantum_events as q

DATA = Path(os.environ.get('IDEAS_DATA') or HERE/'.ideas-data')
START, END = dt.date(2016, 11, 1), dt.date(2026, 12, 26)
OUT = HERE/'quantum-events.json'
BASE = HERE.parent/'backend'/'quantum_events.json'
FIRST, SECOND = ('2019-01-01', '2022-12-31'), ('2023-01-01', '2026-12-31')
TOP = 5
FELL = q.FELL
METHODS = ('points', 'move', 'kinds', 'cells', 'ridge', 'prices', 'trees')
CHOICES = ('points', 'move', 'kinds', 'cells', 'ridge')
POINTS = dict(order=18, results=20, capacity=14, approval=14, deal=14, trouble=-24, pledge=-24, call=8)


def fetch():
    import requests
    ann, bhav = DATA/'ann', DATA/'bhav'
    for p in (ann, bhav):
        p.mkdir(parents=True, exist_ok=True)
    web = requests.Session()
    web.headers.update({'User-Agent': 'Mozilla/5.0', 'Accept': 'application/json'})
    keep = ('an_dt', 'exchdisstime', 'desc', 'attchmntText', 'symbol', 'sm_isin', 'smIndustry', 'attchmntFile')
    day = dt.date(2016, 12, 26)
    while day <= END:
        path = ann/f'{day}.json.gz'
        if not path.exists():
            last = min(day+dt.timedelta(days=6), END)
            r = web.get('https://www.nseindia.in/api/corporate-announcements', timeout=120, params=dict(
                index='equities', from_date=day.strftime('%d-%m-%Y'), to_date=last.strftime('%d-%m-%Y')))
            r.raise_for_status()
            path.write_bytes(gzip.compress(json.dumps([{k: x.get(k) for k in keep} for x in r.json()]).encode()))
            time.sleep(1)
        day += dt.timedelta(days=7)
    http = bhav_archive._session()
    for i in range((END-START).days+1):
        day = START+dt.timedelta(days=i)
        path = bhav/day.strftime('%Y%m%d.zip')
        if day.weekday() < 5 and not path.exists():
            state, body, _ = bhav_archive.fetch(http, 'cm', day)
            if state == 'blocked':
                raise RuntimeError(f'Could not check {day}, retry later')
            if state == 'ok':
                path.write_bytes(body)
            time.sleep(.2)


def panel():
    """Daily arrays by company, one column per symbol and ISIN run. NaN where it did not trade."""
    files = sorted((DATA/'bhav').glob('*.zip'))
    days = [dt.datetime.strptime(p.stem, '%Y%m%d').date() for p in files]
    with ProcessPoolExecutor(4) as pool:
        read = list(pool.map(_read, zip(days, files), chunksize=20))
    # A renamed symbol keeps its ISIN; a split changes the ISIN and keeps the symbol.
    # Columns are symbols, and a changed ISIN is caught by the price jump beside it.
    names = sorted({s for d in read for s in d})
    where = {s: i for i, s in enumerate(names)}
    cube = np.full((6, len(days), len(names)), np.nan, dtype='float64')
    for t, d in enumerate(read):
        idx = [where[s] for s in d]
        cube[:, t, idx] = np.array(list(d.values())).T
    return days, names, cube


def _read(job):
    import beta_study
    day, path = job
    return {s: tuple(b[2:]) for s, b in beta_study.read(day, path.read_bytes()).items()}


def adjust(cube):
    """Undo splits, bonuses and demergers: see quantum_events.step."""
    o, c = cube[0], cube[3]
    last = np.full(c.shape[1], np.nan)
    factor = np.ones_like(c)
    for t in range(1, len(c)):
        last = np.where(np.isfinite(c[t-1]), c[t-1], last)
        ratio = o[t]/last
        jump = np.isfinite(ratio) & ((ratio < .79) | (ratio > 1.5))
        factor[t, jump] = ratio[jump]
    # Bring earlier prices onto today's footing.
    back = np.ones_like(c)
    back[:-1] = np.cumprod(factor[::-1], axis=0)[::-1][1:]
    out = cube.copy()
    out[:4] *= back
    out[4] /= back
    print('overnight steps removed', int((factor != 1).sum()), flush=True)
    return out


def _label(path):
    """(filings, [(symbol, first day its close could react, kinds)]) for one week."""
    rows, out = json.loads(gzip.open(path).read()), []
    for r in rows:
        found = q.kinds(r['desc'], r['attchmntText'])
        when = found and (q.stamp(r['exchdisstime']) or q.stamp(r['an_dt']))
        if when:
            out.append(((r['symbol'] or '').strip(), when.date()+dt.timedelta(days=int(when.time() > dt.time(15, 30))), found))
    return len(rows), out


def build():
    days, names, raw = panel()
    cube = adjust(raw)
    where = {s: i for i, s in enumerate(names)}
    news = [{} for _ in days]
    first = np.array(days, dtype='datetime64[D]')
    total = labelled = 0
    with ProcessPoolExecutor(4) as pool:
        for count, rows in pool.map(_label, sorted((DATA/'ann').glob('*.gz')), chunksize=4):
            total += count
            for symbol, day, found in rows:
                j, t = where.get(symbol), int(np.searchsorted(first, np.datetime64(day)))
                if j is not None and t < len(days):
                    news[t].setdefault(j, set()).update(found)
                    labelled += 1
    print('filings', total, 'labelled', labelled, flush=True)
    o, h, low, c, v, value = cube
    X, D, S, Y, C, F, K = [], [], [], [], [], [], []
    base, quiet = np.full((len(days), 3), np.nan), np.full((len(days), 3), np.nan)
    for t in range(q.WINDOW-1, len(days)-1):
        ok, f = q.inputs(*(a[t-q.WINDOW+1:t+1] for a in cube))
        if not ok.any():
            continue
        entry = o[t+1]
        # A share that opened and stayed at one price could not be bought.
        can = ok & np.isfinite(entry) & (h[t+1] > low[t+1])
        y = np.full((3, len(names)), np.nan)
        for k, n in enumerate(q.TERMS):
            if t+n < len(days):
                # A share that stopped trading is sold at its last price.
                part = c[t+1:t+n+1]
                seen = np.isfinite(part)
                at = n-1-np.argmax(seen[::-1], axis=0)
                y[k] = np.where(seen.any(axis=0), part[at, np.arange(len(names))]/entry-1, np.nan)*100
                y[k][~can] = np.nan
                base[t, k] = np.nanmean(y[k])
        # The control for the warning: shares that fell as hard with nothing filed for a week.
        fell = can & (f['react'] <= FELL)
        fell[[j for u in range(t-4, t+1) for j in news[u]]] = False
        if fell.sum():
            seen = np.isfinite(y[:, fell])
            quiet[t] = np.where(seen.any(axis=1), np.nansum(y[:, fell], axis=1)/np.maximum(1, seen.sum(axis=1)), np.nan)-base[t]
        for j, found in news[t].items():
            if can[j]:
                X.append(q.row(found, f, j))
                D.append(t); S.append(j); Y.append(y[:, j]-base[t]); C.append(q.cost(f['turnover_cr'][j]))
                F.append([f[k][j] for k in ('move_pct', 'volume_x', 'turnover_cr')])
    np.savez_compressed(DATA/'events.npz', X=np.array(X, 'float32'), t=np.array(D), s=np.array(S), y=np.array(Y, 'float32'),
                        cost=np.array(C, 'float32'), f=np.array(F, 'float32'), base=base, quiet=quiet,
                        days=np.array([str(d) for d in days]), names=np.array(names))
    print('events', len(D), 'dates', len(set(D)), flush=True)


def publish():
    """The sums behind the chosen method, for the site to go on adding to."""
    d, found = dict(np.load(DATA/'events.npz')), json.loads(OUT.read_text())
    method, n = found['chosen'].split()
    if method not in ('kinds', 'cells', 'ridge'):
        method = 'ridge'            # points and moves cannot learn
    Z, sums = q.design(method, d['X'].astype(float)), {}
    for k, term in enumerate(q.TERMS):
        y = d['y'][:, k].astype(float)
        ok = np.isfinite(y) & (d['t']+term < len(d['days']))
        yc = np.clip(y[ok], -q.CLIP[term], q.CLIP[term])
        sums[term] = dict(n=int(ok.sum()), xx=[[round(float(v), 4) for v in r] for r in Z[ok].T@Z[ok]],
                          xy=[round(float(v), 4) for v in Z[ok].T@yc])
    BASE.write_text(json.dumps(dict(
        version=q.VERSION, method=method, term=int(n), through=found['to'], sums=sums,
        record=dict(first=found['table'][found['chosen']]['first'], second=found['table'][found['chosen']]['second'],
                    years=found['table'][found['chosen']]['years'], edge=found['edge'], news_helps=found['news_helps'], warning=found['warning'],
                    events=found['events'], sessions=found['sessions']),
        kinds={k: {a: v[a] for a in v} for k, v in found['kinds'].items()}), separators=(',', ':')))
    print(BASE, BASE.stat().st_size)


def newey(x, lag):
    x = np.asarray(x, float)
    e = x-x.mean()
    s = e@e/len(x)
    for k in range(1, min(lag, len(x)-1)+1):
        s += 2*(1-k/(lag+1))*(e[k:]@e[:-k])/len(x)
    return float(x.mean()/np.sqrt(max(s, 1e-18)/len(x)))


NK = len(q._NAMES)


def scores(d, method, k):
    """Expected lead of every event, using only outcomes finished by its own session."""
    n = q.TERMS[k]
    X, t, y = d['X'].astype(float), d['t'], d['y'][:, k].astype(float)
    known = np.isfinite(y)
    yc = np.clip(np.where(known, y, 0), -q.CLIP[n], q.CLIP[n])
    T = len(d['days'])
    out = np.full(len(t), np.nan)
    kinds, react = X[:, 9:9+NK], X[:, 1]
    if method == 'points':
        pts = kinds@np.array([POINTS.get(a, 6 if a != 'query' else 0) for a in q._NAMES])
        return pts+6*(react > 0)+5*((X[:, 3] >= .15) & (X[:, 2] >= np.log(1.3)))
    if method == 'move':
        return react
    order = np.split(np.arange(len(t)), np.searchsorted(t, np.arange(1, T)))
    if method == 'trees':
        from sklearn.ensemble import HistGradientBoostingRegressor
        years = np.array([int(x[:4]) for x in d['days']])[t]
        for year in range(2019, 2027):
            start = t[years == year].min()
            train = known & (t+n < start)
            m = HistGradientBoostingRegressor(max_iter=150, learning_rate=.04, max_leaf_nodes=12, min_samples_leaf=300,
                                              l2_regularization=50, random_state=1).fit(X[train][:, 1:9+NK], yc[train])
            out[years == year] = m.predict(X[years == year][:, 1:9+NK])
        return out
    Z = q.design(method, X)
    xx, xy = np.zeros((Z.shape[1],)*2), np.zeros(Z.shape[1])
    for day in range(T):
        done = day-n                # entered at done+1, finished at done+n = day
        if done >= 0 and len(order[done]):
            i = order[done][known[order[done]]]
            xx += Z[i].T@Z[i]
            xy += Z[i].T@yc[i]
        if len(order[day]) and xx[0, 0] > 3000:
            out[order[day]] = Z[order[day]]@q.solve(xx, xy)
    return out


def picks(d, s, method, k):
    """Row numbers of each day's five, best first."""
    t, floor = d['t'], d['cost'] if method not in ('points', 'move') else None
    keep = np.isfinite(s) & (s > floor if floor is not None else s > (25 if method == 'points' else 1))
    keep &= np.isfinite(d['y'][:, k])
    ids = np.flatnonzero(keep)
    ids = ids[np.lexsort((d['s'][ids], -s[ids], t[ids]))]
    new = np.r_[True, np.diff(t[ids]) > 0]
    place = np.arange(len(ids))-np.maximum.accumulate(np.where(new, np.arange(len(ids)), 0))
    return ids[place < TOP]


def report(d, ids, k, span):
    days = d['days'][d['t'][ids]]
    ids = ids[(days >= span[0]) & (days <= span[1])]
    if len(ids) < 30:
        return dict(picks=len(ids))
    y, c, t = d['y'][ids, k].astype(float), d['cost'][ids].astype(float), d['t'][ids]
    net, own = y-c, y+d['base'][t, k]-c
    by = np.array([net[t == a].mean() for a in np.unique(t)])
    return dict(picks=len(ids), days=len(by), lead=round(float(by.mean()), 2), t=round(newey(by, q.TERMS[k]), 2),
                made=round(float(own.mean()), 2), up=round(100*float((own > 0).mean()), 1), median=round(float(np.median(own)), 2),
                worst=round(float(np.percentile(own, 5)), 1), best=round(float(np.percentile(own, 95)), 1),
                average_share=round(float(d['base'][t, k].mean()), 2), big=round(100*float((own >= 10).mean()), 1))


def _job(a):
    method, k = a
    d = dict(np.load(DATA/'events.npz'))
    s = scores(d, method, k)
    return a, s, picks(d, s, method, k)


def test():
    d = dict(np.load(DATA/'events.npz'))
    jobs = [(m, k) for m in METHODS for k in range(3)]
    with ProcessPoolExecutor(4) as pool:
        done = {a: (s, p) for a, s, p in pool.map(_job, jobs)}
    table = {}
    for (m, k), (s, p) in done.items():
        table[f'{m} {q.TERMS[k]}'] = dict(first=report(d, p, k, FIRST), second=report(d, p, k, SECOND),
                                         years={str(y): report(d, p, k, (f'{y}-01-01', f'{y}-12-31')) for y in range(2019, 2027)})
    able = {a: v['first'] for a, v in table.items() if a.split()[0] in CHOICES and v['first'].get('picks', 0) >= 500}
    chosen = max(able, key=lambda a: able[a]['t'])
    n = int(chosen.split()[1]); k = q.TERMS.index(n)

    def daily(m):
        ids = done[m, k][1]
        net = d['y'][ids, k].astype(float)-d['cost'][ids]
        return {t: net[d['t'][ids] == t].mean() for t in np.unique(d['t'][ids]) if SECOND[0] <= d['days'][t] <= SECOND[1]}
    a, b = daily('ridge'), daily('prices')
    both = [a[t]-b[t] for t in sorted(a.keys() & b.keys())]
    second = table[chosen]['second']
    def warning(kk, span):
        y, day = d['y'][:, kk].astype(float), d['days'][d['t']]
        on = (d['X'][:, [9+q._NAMES.index(a) for a in ('results', 'board')]] > 0).any(axis=1) & (d['X'][:, 1] <= FELL)
        on &= np.isfinite(y) & (day >= span[0]) & (day <= span[1])
        t = d['t'][on]
        by = {a: y[on][t == a].mean() for a in np.unique(t)}
        same = {a: d['quiet'][a, kk] for a in by if np.isfinite(d['quiet'][a, kk])}
        gap = [by[a]-same[a] for a in sorted(same)]
        lags = q.TERMS[kk]
        return dict(events=int(on.sum()), lead=round(float(np.mean(list(by.values()))), 2), t=round(newey(list(by.values()), lags), 1),
                    behind=round(100*float((y[on] < 0).mean()), 1), without_news=round(float(np.mean(list(same.values()))), 2),
                    gap=round(float(np.mean(gap)), 2), gap_t=round(newey(gap, lags), 1))
    warnings = {str(n): dict(first=warning(kk, FIRST), second=warning(kk, SECOND)) for kk, n in enumerate(q.TERMS)}
    kinds = {}
    for name in q._NAMES:
        on = d['X'][:, 9+q._NAMES.index(name)] > 0
        kinds[name] = {}
        for kk, term in enumerate(q.TERMS):
            y = d['y'][:, kk]
            for label, part in (('all', on), ('good', on & (d['X'][:, 1] >= .75)), ('bad', on & (d['X'][:, 1] <= -.75))):
                z = y[part & np.isfinite(y)]
                kinds[name][f'{label} {term}'] = [int(len(z)), round(float(z.mean()), 2) if len(z) else None]
    result = dict(generated=str(dt.date.today()), sessions=len(d['days']), to=str(d['days'][-1]), events=len(d['t']),
                  chosen=chosen, edge=bool(second.get('t', 0) > 2), news_helps=dict(days=len(both), lead=round(float(np.mean(both)), 2) if both else None,
                  t=round(newey(both, n), 2) if len(both) > 30 else None), warning=warnings, table=table, kinds=kinds)
    OUT.write_text(json.dumps(result, indent=1)+'\n')
    for a, v in table.items():
        print(f"{a:10}", *(f"{p}: {x.get('picks')} lead {x.get('lead')} t {x.get('t')} made {x.get('made')} up {x.get('up')}" for p, x in (('19-22', v['first']), ('23-26', v['second']))), sep=' | ')
    print({k: v for k, v in result.items() if k not in ('table', 'kinds')})


if __name__ == '__main__':
    for step in sys.argv[1:]:
        globals()[step]()
