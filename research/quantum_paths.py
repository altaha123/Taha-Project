"""Rebuild the path-dependent long-only experiment from the checked NSE panel."""
import argparse
import json

import numpy as np
import pandas as pd

import quantum_lab as lab
import quantum_model as trees
import quantum_strategy as strategy

CACHE = lab.CACHE
DAYS = json.loads((CACHE/'calendar.json').read_text())
PANEL = CACHE/'paths.pkl'
YEARS = (2024, 2025, 2026)


def build():
    frame = pd.read_pickle(CACHE/'panel.pkl')
    bars = pd.read_pickle(CACHE/'bars.pkl')
    lookup = pd.MultiIndex.from_frame(bars[['idx','symbol']])
    pos = lookup.get_indexer(pd.MultiIndex.from_frame(frame[['idx','symbol']]))
    assert pos.min() >= 0
    frame['pos'] = pos
    prices = bars[['o','h','l','c']].to_numpy()
    for n in strategy.TERMS:
        valid = np.flatnonzero(frame[f'y{n}'].notna())
        out = np.full((len(frame), 2), np.nan)
        stops = strategy.distance(frame.atr_pct.to_numpy(), n)
        for start in range(0, len(valid), 40000):
            ids = valid[start:start+40000]
            batch = prices[pos[ids,None] + np.arange(1,n+1)]
            res = strategy.evaluate(batch, stops[ids], n)
            out[ids] = np.column_stack([res['held'], res['net']])
        frame[f'held{n}'], frame[f'net{n}'] = out.T
        print('Outcomes', n, len(valid), flush=True)
    frame.to_pickle(PANEL)


def fit():
    from xgboost import XGBClassifier, XGBRegressor
    from sklearn.isotonic import IsotonicRegression

    df = pd.read_pickle(PANEL)
    x = df[lab.KEYS].to_numpy('float32')
    params = dict(n_estimators=40,max_depth=3,learning_rate=.095,reg_lambda=30,
                  min_child_weight=140,random_state=37,n_jobs=3,tree_method='hist')
    for year in YEARS:
        pack = dict(version=strategy.VERSION, keys=lab.KEYS, models={}, year=year)
        for n in strategy.TERMS:
            train, cal, test = lab.split(df,year,n,DAYS)
            model = dict(goals={}, training=int(train.sum()), calibration=int(cal.sum()))
            for target in ([20,35,50] if n==60 else [10]):
                y = (df[f'held{n}'].to_numpy()+1e-8 >= target).astype(int)
                clf = XGBClassifier(**params).fit(x[train],y[train])
                head = lab.export(clf,x[test])
                scores = trees.raw(x[cal],head)
                # Smooth the far tail by grouping scores before fitting monotone probabilities.
                bins = np.searchsorted(np.unique(np.quantile(scores,np.arange(.05,1,.05))),scores)
                groups = [bins==b for b in np.unique(bins)]
                iso = IsotonicRegression().fit([scores[g].mean() for g in groups],
                        [y[cal][g].mean() for g in groups],sample_weight=[g.sum() for g in groups])
                head.update(x=iso.X_thresholds_.tolist(),p=iso.y_thresholds_.tolist())
                model['goals'][str(target)] = head
                if target in (10,20):
                    model['min_p'] = float(np.quantile(np.interp(scores,head['x'],head['p']),.75))
            net = df[f'net{n}'].to_numpy()
            reg = XGBRegressor(**params).fit(x[train],np.clip(net[train],-25,80))
            head = lab.export(reg,x[test])
            scores = trees.margin(x[cal],head)
            edges = np.unique(np.quantile(scores,np.arange(.1,1,.1)))
            groups = np.searchsorted(edges,scores)
            values = [net[cal][groups==i] for i in range(len(edges)+1)]
            assert all(len(v) for v in values)
            head.update(edges=edges.tolist(),means=[float(v.mean()) for v in values],
                        variances=[float(v.var()) for v in values])
            model['return'] = head
            pack['models'][str(n)] = model
            print('Fit',year,n,train.sum(),cal.sum(),test.sum(),flush=True)
        (CACHE/f'paths{year}.json').write_text(json.dumps(pack,allow_nan=False,separators=(',',':')))


def groups(df, prices, n):
    """Select each day's book before checking forward prices or label availability."""
    batches = []
    probs, labels = [], []
    for year in YEARS:
        fitted = json.loads((CACHE/f'paths{year}.json').read_text())['models'][str(n)]
        test = lab.split(df,year,n,DAYS)[2]
        panel = df.loc[test].reset_index(drop=True)
        x = panel[lab.KEYS].to_numpy('float32')
        scores = strategy.predict(x,panel.atr_pct.to_numpy(),panel.turnover_cr.to_numpy(),fitted,n)
        probs.extend(scores['p'][scores['primary']])
        labels.extend(panel[f'held{n}'])
        for idx, ids in panel.groupby('idx',sort=True).indices.items():
            sub = {k:v[ids] for k,v in scores.items() if isinstance(v,np.ndarray)}
            sub.update(primary=scores['primary'],p={k:v[ids] for k,v in scores['p'].items()})
            choices = [ids[i] for i in strategy.order(sub)[:3] if sub['allowed'][i]]
            picks, paths = [], []
            row = panel.iloc[ids[0]]
            enabled = strategy.market_ok(row.market_pct,row.breadth)
            for i in choices:
                r = panel.iloc[i]
                picks.append(dict(symbol=r.symbol,stop=float(scores['stop'][i]),
                                  weight=round(100*float(scores['weight'][i]),2),turnover_cr=r.turnover_cr))
                paths.append(prices[r.pos+1:r.pos+1+n] if np.isfinite(r[f'y{n}']) else None)
            batches.append((int(idx),enabled,picks,paths))
    observed = np.asarray(labels)
    y = np.where(np.isnan(observed),np.nan,observed+1e-8 >= (20 if n==60 else 10))
    return batches,lab.reliability(y,np.asarray(probs))


def replay(batches,n,market=True,equal=False,**options):
    from datetime import date
    cash = strategy.CAPITAL
    curve, daily = [cash], [cash]
    missing = flat = paused = 0
    trades = []
    for idx,enabled,picks,paths in batches:
        if market and not enabled:
            paused += 1
            picks, paths = [], []
        if not picks:
            flat += 1
        if equal:
            picks = [dict(v,weight=10) for v in picks]
        nav,book,lost = strategy.cohort(picks,paths,n,cash,**options)
        cash = float(nav[-1])
        daily.extend(nav)
        curve.append(round(cash,2))
        missing += lost
        for t in book:
            t.update(start=DAYS[idx+1],finish=DAYS[idx+1+t['end']])
            trades.append(t)
    a, b = DAYS[batches[0][0]], DAYS[batches[-1][0]+n]
    years = (date.fromisoformat(b)-date.fromisoformat(a)).days/365.2425
    dd = min(np.asarray(daily)/np.maximum.accumulate(daily)-1)
    return dict(start=a,end=b,cash=round(cash,2),trades=len(trades),unknown=missing,
                dd=round(100*float(dd),2),cagr=round(100*((cash/strategy.CAPITAL)**(1/years)-1),2),
                winners=sum(t['net']>0 for t in trades),groups=len(batches),paused=paused,flat=flat,
                curve=curve,history=trades)


def publish():
    import shutil
    df = pd.read_pickle(PANEL)
    df = df[df.date>='2024'].reset_index(drop=True)
    prices = pd.read_pickle(CACHE/'bars.pkl')[['o','h','l','c']].to_numpy()
    study = {'version':strategy.VERSION,'results':{}}
    for n in strategy.TERMS:
        all_days,reliability = groups(df,prices,n)
        assert np.all(np.diff([g[0] for g in all_days])==1)
        primary = all_days[::n]
        report = replay(primary,n)
        report['checks'] = {}
        for key,config in [('unfiltered',{'market':False}),('fixed',{'fixed':True}),
                           ('equal',{'equal':True}),('expensive',{'extra':.50}),('stress',{'stress':True})]:
            trial = replay(primary,n,**config)
            report['checks'][key]={k:trial[k] for k in ('cagr','dd','trades')}
        if n==60:
            trial = replay(primary,n,capped=True)
            report['checks']['capped']={k:trial[k] for k in ('cagr','dd','trades')}
        offsets = [replay(all_days[offset::n],n)['cagr'] for offset in range(n)]
        report['starts'] = [min(offsets),round(float(np.median(offsets)),2),max(offsets)]
        report['accuracy'] = reliability
        print(n, {k:v for k,v in report.items() if k not in ('history','curve')},flush=True)
        study['results'][n] = report
    shutil.copyfile(CACHE/'paths2026.json',strategy.MODEL)
    (lab.ROOT/'frontend'/'quantum-paths.json').write_text(json.dumps(study,allow_nan=False,separators=(',',':')))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('stages',nargs='+',choices=['build','fit','publish'])
    for stage in parser.parse_args().stages:
        globals()[stage]()
