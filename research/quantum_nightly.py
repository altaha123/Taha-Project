"""Refit the Quantum Research touch models on the NSE history from October 2016 up to tonight.

Run by .github/workflows/quantum-learn.yml. The method is the `fresh` study in quantum_daily.py:
quantum_lab's inputs, labels and tree settings, every complete outcome, no lag years.
The API holds the NSE files and the admin key; nothing is published anywhere else.

  IDEAS_DATA=/some/folder API=https://... ADMIN_KEY=... python research/quantum_nightly.py fetch learn send
"""
import datetime as dt
import hashlib
import json
import os
import sys
import time

import numpy as np
import pandas as pd

import beta_study
import quantum_lab as lab

RECENT = 500                     # sessions behind the "similar scores" tables
CUTS = [.1, .2, .3, .4, .5, .6, .7, .8, .9, .95, .98, .99, .995]
PACK = lab.CACHE/'learned.json'


def files():
    return sorted((dt.datetime.strptime(p.name[:8], '%Y%m%d').date(), p) for p in beta_study.DATA.glob('*.zip'))


def fetch():
    """Bring the local folder up to date from the site's archive. Weekdays only, as in the study."""
    import requests
    api, folder = os.environ['API'], beta_study.DATA
    folder.mkdir(parents=True, exist_ok=True)
    http = requests.Session()
    http.headers['X-Admin-Key'] = os.environ['ADMIN_KEY']
    today = dt.datetime.now(dt.timezone(dt.timedelta(hours=5, minutes=30))).date()
    first = beta_study.START
    absent = folder/'absent.json'
    known = set(json.loads(absent.read_text())) if absent.exists() else set()
    got = waiting = 0
    for i in range((today-first).days+1):
        day = first+dt.timedelta(days=i)
        path = folder/f'{day:%Y%m%d}.zip'
        if day.weekday() > 4 or path.exists() or str(day) in known:
            continue
        for attempt in range(4):
            try:
                r = http.get(f'{api}/admin/bhavcopy/file', params=dict(day=str(day)), timeout=90)
                if r.status_code in (200, 404, 409):
                    break
                if r.status_code == 401:
                    raise SystemExit('The admin key was refused.')
            except requests.RequestException as exc:
                print('waiting:', type(exc).__name__, flush=True)
            time.sleep(10*(attempt+1))
        else:
            raise SystemExit(f'The archive did not answer for {day}. Nothing was changed.')
        if r.status_code == 200:
            beta_study.read(day, r.content)
            path.write_bytes(r.content)
            got += 1
        elif r.status_code == 404:
            known.add(str(day))
        elif (today-day).days <= 14:
            continue                 # not archived yet or recent holiday: keep fetching newer sessions
        else:
            waiting += 1
    absent.write_text(json.dumps(sorted(known)))
    held = files()
    if waiting:
        raise SystemExit(f'The archive still lacks {waiting} old days (it fills in each evening). Nothing was trained.')
    print(f'{got} new files, {len(held)} held, {held[0][0]} to {held[-1][0]}')


def learn():
    from xgboost import XGBClassifier
    held = files()
    # The same sessions the study read, or the result would not be the tested method.
    studied = ','.join(f'{d:%Y%m%d}' for d, _ in held if d <= beta_study.END)
    if hashlib.sha256(studied.encode()).hexdigest() != beta_study.CALENDAR:
        raise SystemExit('The price history differs from the tested calendar. Nothing was trained.')
    lab.assemble(held)
    df = pd.read_pickle(lab.CACHE/'panel.pkl')
    days = [str(d) for d, _ in held]
    end = len(days)
    x, i = df[lab.KEYS].to_numpy(dtype=np.float32), df.idx.to_numpy()
    if not np.isfinite(x).all():
        raise ValueError('Missing inputs')
    make = lambda: XGBClassifier(n_estimators=48, max_depth=3, learning_rate=.10, reg_lambda=20, min_child_weight=100,
                                 random_state=13, n_jobs=os.cpu_count(), tree_method='hist')
    pack = dict(keys=lab.KEYS, year=int(days[-1][:4]), through=days[-1], models={},
                report=dict(finished={}, inputs={}, sessions=end, first=str(df.date.min())))
    for n, target in lab.HORIZONS.items():
        y, r = df[f'y{n}'].to_numpy(), df[f'r{n}'].to_numpy()
        known = np.isfinite(y)
        model = make().fit(x[known], y[known])
        fitted = lab.export(model, x[known][-20000:])
        # What similar scores went on to earn comes from a twin that never saw those outcomes.
        cut = end-RECENT
        late = known & (i >= cut)
        twin = make().fit(x[known & (i+n < cut)], y[known & (i+n < cut)]).predict_proba(x[late])[:, 1]
        bucket = np.searchsorted(np.quantile(twin, CUTS), twin)
        net = pd.Series(r[late]-.49).groupby(bucket)
        table = pd.DataFrame(dict(mean=net.mean(), tail=net.quantile(.05))).reindex(range(len(CUTS)+1)).ffill().bfill()
        fitted.update(x=[0., 1.], p=[0., 1.], edges=np.quantile(model.predict_proba(x[late])[:, 1], CUTS).tolist(),
                      mean=table['mean'].round(3).tolist(), tail=table['tail'].round(3).tolist(),
                      target=target, training=int(known.sum()))
        pack['models'][str(n)] = fitted
        done = pd.Series(i[known]+n).value_counts().sort_index().tail(30)
        pack['report']['finished'][str(n)] = [[days[k], int(v)] for k, v in done.items() if k < end]
        gain = pd.Series(model.feature_importances_, lab.KEYS).sort_values(ascending=False)
        pack['report']['inputs'][str(n)] = [[k, round(100*float(v), 1)] for k, v in gain.head(3).items()]
        print(n, 'sessions:', int(known.sum()), 'examples,', ', '.join(gain.index[:3]), flush=True)
    import quantum_learn
    quantum_learn.check(pack)
    PACK.write_text(json.dumps(pack, allow_nan=False, separators=(',', ':')))
    print('Trained through', days[-1], PACK.stat().st_size, 'bytes')


def send():
    import requests
    for attempt in range(5):
        try:
            r = requests.post(f"{os.environ['API']}/admin/quantum/model", data=PACK.read_bytes(), timeout=120,
                              headers={'X-Admin-Key': os.environ['ADMIN_KEY'], 'Content-Type': 'application/json'})
        except requests.RequestException as exc:
            print('waiting:', type(exc).__name__, flush=True)
        else:
            print(r.status_code, r.text[:300])
            if r.ok:
                return
            if r.status_code < 500:
                break
        time.sleep(20*(attempt+1))
    raise SystemExit('The new model was not accepted. The site keeps the one it has.')


if __name__ == '__main__':
    for stage in sys.argv[1:]:
        globals()[stage]()
