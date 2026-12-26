"""Does learning every day help the Quantum Research forecasts?

Four ways to forecast each day, each using only outcomes already complete by that close:
  fixed      the yearly model as published
  counting   the page's first experiment: every share counts, by decile, on a prior of 20
  careful    logit(p) -> a + b*logit(p), refitted daily; a day counts as a few shares, not 600
  factors    careful's idea on all 27 inputs, so the ranking can change too

Declared before any result was seen. Settings are chosen on 2020-2023 (lowest mean daily Brier
error over the five horizons). 2024-2026 is then read once.
  A correction ships if its Brier error is lower than fixed on average and on 4 of 5 horizons.
  Factors may change the ranks only if, besides that, within-day AUC rises on 4 of 5 horizons
  with t > 2 on their average, and the first three's mean net return is not lower.

Added after that study failed all three learners, each run once with no settings to choose:
  fresh      the whole model refitted every quarter on everything complete by then, no lag years.
             Must pass both rules above.
  window     fresh again, seeing only the last five years: what the site's own archive holds.
             Same rules. This is the one the nightly job runs.
  gate       careful, shown only while its graded record leads fixed with t > 2 over at least 60
             mornings. A safety check: it must not raise the Brier error by 0.1% on average.

  python research/quantum_lab.py build
  python research/quantum_daily.py score study fresh window gate
"""
import json
import sys

import numpy as np
import pandas as pd

import quantum_lab as lab
import quantum_model as qm

CACHE, KEYS, HORIZONS = lab.CACHE, lab.KEYS, lab.HORIZONS
DEV, TEST = ('2020', '2024'), ('2024', '2027')
STRENGTH = (2, 5, 15)            # shares' worth of evidence in one day
MEMORY = (60, 250, 1000)         # sessions until a lesson counts half
FIVE_YEARS = 1240                 # sessions
OUT = lab.ROOT/'research'/'quantum-daily.json'


def logit(p):
    p = np.clip(p, .005, .995)
    return np.log(p/(1-p))


def sigmoid(x):
    return 1/(1+np.exp(-np.clip(x, -30, 30)))


def score():
    """Yearly walk-forward scores from 2020, with quantum_lab's own settings and splits."""
    from sklearn.isotonic import IsotonicRegression
    from xgboost import XGBClassifier
    df = pd.read_pickle(CACHE/'panel.pkl')
    days = json.loads((CACHE/'calendar.json').read_text())
    x = df[KEYS].to_numpy(dtype=np.float32)
    keep = df[['idx', 'date', 'symbol']].copy()
    for n in HORIZONS:
        y = df[f'y{n}'].to_numpy()
        p, raw = np.full(len(df), np.nan), np.full(len(df), np.nan)
        for year in range(2020, 2027):
            train, cal, _ = lab.split(df, year, n, days)
            test = (df.date.str[:4] == str(year)).to_numpy()
            m = XGBClassifier(n_estimators=48, max_depth=3, learning_rate=.10, reg_lambda=20, min_child_weight=100,
                              random_state=13, n_jobs=4, tree_method='hist').fit(x[train], y[train])
            c = m.predict_proba(x[cal])[:, 1]
            ids = np.searchsorted(np.unique(np.quantile(c, [.1, .2, .3, .4, .5, .6, .7, .8, .9, .95, .98, .99, .995])), c)
            g = pd.DataFrame(dict(i=ids, c=c, y=y[cal])).groupby('i').agg(c=('c', 'mean'), y=('y', 'mean'), k=('y', 'size'))
            iso = IsotonicRegression().fit(g.c, g.y, sample_weight=g.k)
            raw[test] = m.predict_proba(x[test])[:, 1]
            p[test] = np.interp(raw[test], iso.X_thresholds_, iso.y_thresholds_)
        keep[f's{n}'], keep[f'p{n}'], keep[f'y{n}'], keep[f'r{n}'] = raw, p, y, df[f'r{n}']
        print('scored', n, flush=True)
    keep = pd.concat([keep, df[KEYS]], axis=1)
    keep[keep.date >= '2020'].to_pickle(CACHE/'daily.pkl')


def learn(x, offset, y, prior, strength, memory):
    """One pass through the days. Yields each day's coefficients before its outcomes are known.

    x, offset, y are lists by day. A Bayesian logistic update: the evidence of day u joins once
    its horizon is over, and older evidence fades back towards `prior`, never past it."""
    k = x[0].shape[1]
    base = np.eye(k)*np.asarray(prior[1])
    centre = np.asarray(prior[0], float)
    fade = .5**(1/memory)
    info, vec = np.zeros((k, k)), np.zeros(k)
    w = centre.copy()
    while True:
        u = yield w
        if u is None:
            continue
        ok = np.isfinite(y[u])
        info, vec = info*fade, vec*fade
        if ok.any():
            xu = x[u][ok]
            eta = xu@w
            p = sigmoid(eta+offset[u][ok])
            v = np.maximum(p*(1-p), 1e-4)
            share = strength/ok.sum()
            info = info+(xu*(v*share)[:, None]).T@xu
            vec = vec+xu.T@((v*(eta-0)+y[u][ok]-p)*share)
        w = np.linalg.solve(base+info, base@centre+vec)
        w = np.clip(w, centre-1.5, centre+1.5)


def run(x, offset, y, idx, n, prior, strength, memory):
    gen = learn(x, offset, y, prior, strength, memory)
    w = next(gen)
    done, out = 0, []
    for i, day in enumerate(idx):
        while done < i and idx[done]+n <= day:
            w = gen.send(done)
            done += 1
        out.append(sigmoid(offset[i]+x[i]@w))
    return out, w


def counting(p, y, idx, n):
    hits, count = np.zeros(10), np.zeros(10)
    done, out = 0, []
    for i, day in enumerate(idx):
        while done < i and idx[done]+n <= day:
            ok = np.isfinite(y[done])
            b = np.minimum((p[done][ok]*10).astype(int), 9)
            np.add.at(hits, b, y[done][ok])
            np.add.at(count, b, 1)
            done += 1
        b = np.minimum((p[i]*10).astype(int), 9)
        out.append((20*p[i]+hits[b])/(20+count[b]))
    return out


def auc(y, p):
    r = pd.Series(p).rank().to_numpy()
    a = y.sum()
    b = len(y)-a
    return (r[y == 1].sum()-a*(a+1)/2)/(a*b) if a and b else np.nan


def newey(d, lag):
    d = np.asarray(d)[np.isfinite(d)]
    e = d-d.mean()
    v = e@e/len(e)
    for j in range(1, lag+1):
        v += 2*(1-j/(lag+1))*(e[j:]@e[:-j])/len(e)
    return float(d.mean()/np.sqrt(max(v, 1e-18)/len(d)))


def load(n):
    df = pd.read_pickle(CACHE/'daily.pkl')
    g = [v for _, v in df.groupby('idx', sort=True)]
    idx = [int(v.idx.iloc[0]) for v in g]
    dates = np.array([v.date.iloc[0] for v in g])
    get = lambda c: [v[c].to_numpy(dtype=float) for v in g]
    z = []
    for v in g:
        r = v[KEYS].rank(pct=True).to_numpy()-.5
        r[:, v[KEYS].nunique().to_numpy() == 1] = 0        # market-wide inputs do not rank
        z.append(np.column_stack([np.ones(len(v)), r]))
    return idx, dates, get(f'p{n}'), get(f's{n}'), get(f'y{n}'), get(f'r{n}'), z


def measure(preds, ranks, y, r, dates, span):
    keep = np.flatnonzero((dates >= span[0]) & (dates < span[1]))
    brier, order, net, said, was = [], [], [], [], []
    for i in keep:
        ok = np.isfinite(y[i])
        if ok.sum() < 20:
            continue
        p, t = preds[i][ok], y[i][ok]
        brier.append(np.mean((p-t)**2))
        order.append(auc(t, ranks[i][ok]))
        net.append(np.nanmean(np.r_[r[i][np.argsort(-ranks[i], kind='stable')[:3]], np.nan]))
        said.append(p.mean())
        was.append(t.mean())
    return dict(brier=np.array(brier), auc=np.array(order), net=np.array(net)-.49, said=np.array(said), was=np.array(was))


def horizon(n):
    idx, dates, p, s, y, r, z = load(n)
    one = [np.column_stack([np.ones(len(v)), logit(v)]) for v in p]
    zero = [np.zeros(len(v)) for v in p]
    off = [logit(v) for v in p]
    res = dict(fixed=measure(p, s, y, r, dates, ('2020', '2027')))
    res['counting'] = measure(counting(p, y, idx, n), s, y, r, dates, ('2020', '2027'))
    for a in STRENGTH:
        for m in MEMORY:
            q, _ = run(one, zero, y, idx, n, ([0, 1], [1, 4]), a, m)
            res[f'careful {a} {m}'] = measure(q, s, y, r, dates, ('2020', '2027'))
            q, _ = run(z, off, y, idx, n, ([0]*28, [1]+[4]*27), a, m)
            res[f'factors {a} {m}'] = measure(q, q, y, r, dates, ('2020', '2027'))
    live = [d for i, d in enumerate(dates) if np.isfinite(y[i]).sum() >= 20]
    return n, np.array(live), res


def study():
    from multiprocessing import Pool
    with Pool(4) as pool:
        got = {n: (d, r) for n, d, r in pool.imap_unordered(horizon, [60, 20, 10, 5, 2])}
    pd.to_pickle(got, CACHE/'daily-study.pkl')
    pick = lambda n, name, span: {k: v[(got[n][0] >= span[0]) & (got[n][0] < span[1])] for k, v in got[n][1][name].items()}
    names = list(got[2][1])
    dev = {k: float(np.mean([pick(n, k, DEV)['brier'].mean()/pick(n, 'fixed', DEV)['brier'].mean()-1 for n in HORIZONS]))*100 for k in names}
    chosen = {f: min((k for k in names if k.startswith(f)), key=dev.get) for f in ('careful', 'factors')}
    report = dict(dev={k: round(v, 3) for k, v in dev.items()}, chosen=chosen, test={})
    for label in ['fixed', 'counting', *chosen.values()]:
        rows = {}
        gains = []
        for n in HORIZONS:
            a, b = pick(n, label, TEST), pick(n, 'fixed', TEST)
            gap = lambda v: 100*float(np.mean(np.abs(pd.Series(v['said']-v['was']).rolling(60).mean().dropna())))
            gains.append(a['auc']-b['auc'])
            rows[n] = dict(brier=round(float(a['brier'].mean()), 5), better=round(100*(1-a['brier'].mean()/b['brier'].mean()), 2),
                           t=round(newey(b['brier']-a['brier'], n), 2) if label != 'fixed' else None,
                           auc=round(float(np.nanmean(a['auc'])), 4), net=round(float(np.nanmean(a['net'])), 2),
                           gap=round(gap(a), 2))
        size = min(map(len, gains))
        rows['auc_t'] = round(newey(np.nanmean([g[:size] for g in gains], axis=0), 20), 2) if label != 'fixed' else None
        report['test'][label] = rows
    OUT.write_text(json.dumps(report, indent=1))
    for k, v in sorted(dev.items(), key=lambda t: t[1]):
        print(f'{k:20s} dev Brier change {v:+.3f}%')
    for k, v in report['test'].items():
        print(k, 'auc t', v['auc_t'])
        for n in HORIZONS:
            print('   ', n, v[n])


def _fresh(job):
    from xgboost import XGBClassifier
    n, cut, end, first = job
    df = pd.read_pickle(CACHE/f'fresh{n}.pkl')
    x, y, i = df[KEYS].to_numpy(dtype=np.float32), df['y'].to_numpy(), df.idx.to_numpy()
    train, test = (i >= first) & (i+n < cut) & np.isfinite(y), (i >= cut) & (i < end)
    m = XGBClassifier(n_estimators=48, max_depth=3, learning_rate=.10, reg_lambda=20, min_child_weight=100,
                      random_state=13, n_jobs=1, tree_method='hist').fit(x[train], y[train])
    return n, np.flatnonzero(test), m.predict_proba(x[test])[:, 1]


def window():
    fresh('window', FIVE_YEARS)


def fresh(name='fresh', span=10**6):
    """Refit each quarter on all complete outcomes. The boosted log-loss needs no lagged calibration."""
    from multiprocessing import Pool
    panel = pd.read_pickle(CACHE/'panel.pkl')
    q = panel.drop_duplicates('idx').sort_values('idx')
    q = q[q.date >= '2020']
    cuts = q.groupby(q.date.str[:4]+((q.date.str[5:7].astype(int)-1)//3).astype(str)).idx.min().tolist()
    ends = cuts[1:]+[10**9]
    for n in HORIZONS:
        panel[['idx', *KEYS]].assign(y=panel[f'y{n}']).to_pickle(CACHE/f'fresh{n}.pkl')
    out = {n: np.full(len(panel), np.nan) for n in HORIZONS}
    with Pool(4) as pool:
        for n, where, p in pool.imap_unordered(_fresh, [(n, a, b, a-span) for a, b in zip(cuts, ends) for n in HORIZONS]):
            out[n][where] = p
    f = panel[['idx', 'symbol']].assign(**{f'f{n}': v for n, v in out.items()})
    daily = pd.read_pickle(CACHE/'daily.pkl')
    daily = daily.drop(columns=[c for c in daily if c[0] == 'f' and c[1:].isdigit()]).merge(f, on=['idx', 'symbol'], validate='1:1')
    report, gains = {}, {'dev': [], 'test': []}
    for n in HORIZONS:
        g = [v for _, v in daily.groupby('idx', sort=True)]
        dates = np.array([v.date.iloc[0] for v in g])
        get = lambda c: [v[c].to_numpy(dtype=float) for v in g]
        y, r = get(f'y{n}'), get(f'r{n}')
        for label, span in (('dev', DEV), ('test', TEST)):
            a = measure(get(f'f{n}'), get(f'f{n}'), y, r, dates, span)
            b = measure(get(f'p{n}'), get(f's{n}'), y, r, dates, span)
            gains[label].append(a['auc']-b['auc'])
            report[f'{label} {n}'] = dict(better=round(100*float(1-a['brier'].mean()/b['brier'].mean()), 2), t=round(newey(b['brier']-a['brier'], n), 2),
                auc=round(float(np.nanmean(a['auc'])), 4), fixed_auc=round(float(np.nanmean(b['auc'])), 4),
                net=round(float(np.nanmean(a['net'])), 2), fixed_net=round(float(np.nanmean(b['net'])), 2))
    for label, v in gains.items():
        size = min(map(len, v))
        report[f'{label} auc_t'] = round(newey(np.nanmean([d[:size] for d in v], axis=0), 20), 2)
    save(name, report)


def gate():
    got = pd.read_pickle(CACHE/'daily-study.pkl')
    name = json.loads(OUT.read_text())['chosen']['careful']
    report = {}
    for n in HORIZONS:
        dates, res = got[n]
        a, b = res[name]['brier'], res['fixed']['brier']
        # A live record starts on the first test morning and sees an outcome n sessions late.
        keep = np.flatnonzero(dates >= TEST[0])
        lead, on, shown = b[keep]-a[keep], [], []
        for i in range(len(keep)):
            past = lead[:max(0, i-n)]
            use = len(past) >= 60 and newey(past, n) > 2
            on.append(use)
            shown.append(a[keep][i] if use else b[keep][i])
        report[n] = dict(on=round(100*float(np.mean(on)), 1), better=round(100*float(1-np.mean(shown)/b[keep].mean()), 3))
    report['average'] = round(float(np.mean([report[n]['better'] for n in HORIZONS])), 3)
    save('gate', report)


def save(key, value):
    doc = json.loads(OUT.read_text())
    doc[key] = value
    OUT.write_text(json.dumps(doc, indent=1))
    for k, v in value.items():
        print(key, k, v)


if __name__ == '__main__':
    for stage in sys.argv[1:]:
        globals()[stage]()
