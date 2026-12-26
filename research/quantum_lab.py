"""Offline walk-forward research for the Ideas desk. Commands in QUANTUM.md."""
from pathlib import Path
import sys
import json
import datetime as dt
from collections import deque
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
import beta
if __package__:
    from research import beta_study as lab
else:
    import beta_study as lab

CACHE = lab.DATA.parent / 'quantum'
KEYS = list(beta.upside_model()['keys'])
HORIZONS = {2: 3, 5: 5, 10: 10, 20: 15, 60: 25}


def build():
    """Build from the point-in-time universe. Do not filter inputs on future availability."""
    import hashlib
    paths = [(day, path) for day, path in lab.dates() if path.exists()]
    stamp = ','.join(day.strftime('%Y%m%d') for day, _ in paths)
    if hashlib.sha256(stamp.encode()).hexdigest() != lab.CALENDAR:
        raise ValueError('Check the NSE archive calendar')
    assemble(paths)


def assemble(paths):
    """Inputs and outcomes from the given session files. The nightly job passes its own five years."""
    CACHE.mkdir(parents=True, exist_ok=True)
    history = deque(maxlen=21)
    parts, daily = [], []
    for i, (day, path) in enumerate(paths):
        bars = lab.read(day, path.read_bytes())
        history.append(bars)
        if day.year < 2017:
            continue
        daily.append(pd.DataFrame([(i, s, b.isin, *b[2:6]) for s, b in bars.items()],
                                  columns=['idx','symbol','isin','o','h','l','c']))
        syms, f = beta.features(list(history), extended=True)
        frame = pd.DataFrame(f, dtype='float32')
        frame['symbol'], frame['idx'] = syms, i
        parts.append(frame)
        if i%250 == 0:
            print(day, len(syms), flush=True)
    panel = pd.concat(daily, ignore_index=True)
    del daily
    panel.sort_values(['symbol','idx'], inplace=True, ignore_index=True)
    prev = panel.shift(1)
    reset = ((panel.idx != prev.idx+1) | (panel['isin'] != prev['isin']) |
             (panel.symbol != prev.symbol) | ((panel.o/prev.c-1).abs() >= .21))
    del prev
    panel['segment'] = reset.cumsum()
    panel.to_pickle(CACHE/'bars.pkl')
    df = pd.concat(parts, ignore_index=True).merge(panel[['idx','symbol','c','segment']],
                                                    on=['idx','symbol'], validate='1:1')
    del parts
    positions = pd.MultiIndex.from_frame(panel[['idx','symbol']]).get_indexer(pd.MultiIndex.from_frame(df[['idx','symbol']]))
    assert positions.min() >= 0
    entry = panel.o.shift(-1).to_numpy()[positions]
    locked = (panel.h == panel.l).shift(-1).to_numpy()[positions].astype(bool)
    for n, pct in HORIZONS.items():
        high = panel.h.rolling(n).max().shift(-n).to_numpy()[positions]
        low = panel.l.rolling(n).min().shift(-n).to_numpy()[positions]
        last = panel.c.shift(-n).to_numpy()[positions]
        valid = ((panel.segment.shift(-n).to_numpy()[positions] == df.segment.to_numpy()) & ~locked)
        df[f'y{n}'] = np.where(valid, (high*100 >= entry*(100+pct)), np.nan)
        df[f'r{n}'] = np.where(valid, 100*(last/entry-1), np.nan)
        df[f'd{n}'] = np.where(valid, 100*(low/entry-1), np.nan)
    days = [str(d) for d, _ in paths]
    (CACHE/'calendar.json').write_text(json.dumps(days))
    df['date'] = np.asarray(days)[df.idx]
    df.to_pickle(CACHE/'panel.pkl')
    print('Created', len(df))


def export(clf, x):
    import quantum_model as qm
    trees = []
    for tree in json.loads(clf.get_booster().save_raw(raw_format='json'))['learner']['gradient_booster']['model']['trees']:
        trees.append([[int(f),float(c),int(l if l>=0 else i),int(r if r>=0 else i)]
                      for i,(f,c,l,r) in enumerate(zip(tree['split_indices'],tree['split_conditions'],
                                                        tree['left_children'],tree['right_children']))])
    base = float(clf.predict(x[:1], output_margin=True, iteration_range=(0,1))[0])
    node = 0
    while trees[0][node][2] != node:
        f,c,l,r = trees[0][node]
        node = l if x[0,f] < np.float32(c) else r
    model = dict(depth=3, base=base-trees[0][node][1], trees=trees)
    if hasattr(clf,'predict_proba'):
        np.testing.assert_allclose(qm.raw(x, model), clf.predict_proba(x)[:,1],atol=2e-6)
    else:
        np.testing.assert_allclose(qm.margin(x, model), clf.predict(x),atol=2e-6)
    return model


def reliability(y, p):
    from sklearn.metrics import roc_auc_score
    valid = np.isfinite(y)
    y,p = y[valid],p[valid]
    return dict(count=len(y), auc=round(float(roc_auc_score(y,p)),4),
                brier=round(float(np.mean((p-y)**2)),5),
                predicted=round(float(np.mean(p))*100,2), observed=round(float(y.mean())*100,2))


def split(df, year, n, days):
    """Two years for calibration. Purge labels that cross each cut."""
    i = df.idx.to_numpy()
    valid = df[f'y{n}'].notna().to_numpy()
    a,b,c = np.searchsorted(days,[str(year-2),str(year),str(year+1)])
    return (i+n<a)&valid, (i>=a)&(i+n<b)&valid, (i>=b)&(i<c)&(i+n<len(days))


def train():
    from sklearn.isotonic import IsotonicRegression
    from xgboost import XGBClassifier
    import quantum_model as qm
    df = pd.read_pickle(CACHE/'panel.pkl')
    days = json.loads((CACHE/'calendar.json').read_text())
    x = df[KEYS].to_numpy(dtype=np.float32)
    for year in [2024,2025,2026]:
        pack = dict(keys=KEYS,year=year,models={})
        for n, target in HORIZONS.items():
            train,cal,test = split(df,year,n,days)
            y = df[f'y{n}'].to_numpy()
            model = XGBClassifier(n_estimators=48,max_depth=3,learning_rate=.10,reg_lambda=20,
                     min_child_weight=100,random_state=13,n_jobs=2,tree_method='hist')
            model.fit(x[train], y[train])
            fitted = export(model,x[test])
            pred = qm.raw(x[cal],fitted)
            edges = np.unique(np.quantile(pred,[.1,.2,.3,.4,.5,.6,.7,.8,.9,.95,.98,.99,.995]))
            ids = np.searchsorted(edges,pred)
            means,tails,centers,rates,counts = [],[],[],[],[]
            future=df.loc[cal,f'r{n}'].to_numpy()-.49
            for k in np.unique(ids):
                mask=ids==k
                means.append(round(float(future[mask].mean()),3))
                tails.append(round(float(np.quantile(future[mask],.05)),3))
                centers.append(float(pred[mask].mean()))
                rates.append(float(y[cal][mask].mean()))
                counts.append(int(mask.sum()))
            assert len(means)==len(edges)+1
            iso=IsotonicRegression().fit(centers,rates,sample_weight=counts)
            fitted.update(x=iso.X_thresholds_.tolist(),p=iso.y_thresholds_.tolist(),
                          mean=means,tail=tails,edges=edges.tolist(),target=target,
                          training=int(train.sum()),calibration=int(cal.sum()))
            p=qm.raw(x[test],fitted)
            df.loc[test,f's{n}']=p
            df.loc[test,f'p{n}']=np.interp(p,fitted['x'],fitted['p'])
            pack['models'][str(n)]=fitted
            print('fit',year,n,train.sum(),cal.sum(),test.sum(),flush=True)
        (CACHE/f'fit{year}.json').write_text(json.dumps(pack,allow_nan=False,separators=(',',':')))
    df[df.date>='2024'].to_pickle(CACHE/'scored.pkl')


def replay_data(scored, days):
    """Ordered fixed-size cohorts. Missing forward bars never cause a replacement."""
    bars=pd.read_pickle(CACHE/'bars.pkl')
    lookup=pd.MultiIndex.from_frame(bars[['idx','symbol']])
    prices=bars[['o','h','l','c']].to_numpy()
    out={}
    for n in HORIZONS:
        cols=['idx','symbol',f'y{n}',f's{n}','atr_pct']
        data=scored.loc[scored[f's{n}'].notna(),cols]
        dates=np.sort(data.idx.unique())[::n]
        baskets=[]
        for day, group in data[data.idx.isin(dates)].groupby('idx'):
            assert day+n<len(days)
            batch=dict(day=days[day],dates=days[day+1:day+n+1],picks=[],range=[])
            for name,order in [('picks',f's{n}'),('range','atr_pct')]:
                top=group.sort_values(order,ascending=False,kind='stable').head(3)
                for _,r in top.iterrows():
                    i=lookup.get_loc((day,r.symbol))
                    batch[name].append([r.symbol,prices[i+1:i+n+1].tolist() if pd.notna(r[f'y{n}']) else []])
            baskets.append(batch)
        out[n]=baskets
    return out


def report():
    import quantum_model as qm
    df=pd.read_pickle(CACHE/'scored.pkl')
    days=json.loads((CACHE/'calendar.json').read_text())
    table={}
    for n,target in HORIZONS.items():
        scores=df[df[f'p{n}'].notna()]
        y=scores[f'y{n}'].to_numpy()
        p=scores[f'p{n}'].to_numpy()
        t=reliability(y,p)
        t['bins']=[]
        for lo in np.arange(0,1,.1):
            b=(p>=lo)&(p<lo+.1)&np.isfinite(y)
            if b.any():
                t['bins'].append([int(b.sum()),round(100*p[b].mean(),2),round(100*y[b].mean(),2)])
        t['years']={}
        for year,g in scores.groupby(scores.date.str[:4]):
            best=g.sort_values(f's{n}',ascending=False,kind='stable').groupby('idx').head(3)
            t['years'][year]=dict(count=len(best),unknown=int(best[f'y{n}'].isna().sum()),
                                   hits=round(100*best[f'y{n}'].fillna(0).mean(),2),
                                   net=round(best[f'r{n}'].mean()-.49,2))
        table[n]=t
    compare=json.loads((CACHE/'challengers.json').read_text())
    if len(compare)!=9:
        raise ValueError('Run quantum_challengers.py first')
    payload=dict(study=table,challengers=compare,through=days[-1],batches=replay_data(df,days))
    (CACHE/'report.json').write_text(json.dumps(payload,allow_nan=False,separators=(',',':')))
    print('Checked reports for',days[-1])
    return payload


def publish():
    import shutil
    import quantum_model as qm
    report()
    shutil.copyfile(CACHE/'fit2026.json',qm.MODEL)
    shutil.copyfile(CACHE/'report.json',ROOT/'frontend'/'quantum-study.json')


if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('stages',nargs='+',choices=['build','train','report','publish'])
    for stage in p.parse_args().stages:
        globals()[stage]()
