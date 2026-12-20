"""Walk-forward replay of Beta's long-only, target-first ranking.
Run from the repository root after fetching both NSE archives in BETA.md.
The training library is only used offline. See --help for the stages.
"""
import argparse
from collections import deque
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
from pathlib import Path
import sys

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'backend'), str(ROOT / 'research')]
import beta
import beta_study as lab
import beta_stress as early

CACHE = lab.DATA.parent / 'upside'
COST = lab.COST


def files():
    calendar = {}
    for start, end, digest in [(early.START, early.END, early.CALENDAR),
                               (lab.START, lab.END, lab.CALENDAR)]:
        items = {d: p for d, p in lab.dates(start, end) if p.exists()}
        stamp = ','.join(d.strftime('%Y%m%d') for d in items)
        if hashlib.sha256(stamp.encode()).hexdigest() != digest:
            raise ValueError('Missing or changed NSE calendar. Fetch both study archives.')
        calendar.update(items)
    return sorted(calendar.items())


def year_frame(args):
    year, paths = args
    idx = [i for i, (day, _) in enumerate(paths) if day.year == year]
    window = deque(maxlen=beta.WINDOW + beta.HOLD)
    frames = []
    for day, path in paths[idx[0]-beta.WINDOW+1:idx[-1]+1+beta.HOLD]:
        window.append((day, lab.read(day, path.read_bytes())))
        if len(window) < window.maxlen:
            continue
        signal = window[beta.WINDOW-1][0]
        history = [bars for _, bars in list(window)[:beta.WINDOW]]
        future = [bars for _, bars in list(window)[beta.WINDOW:]]
        symbols, f = beta.features(history, extended=True)
        if not symbols:
            continue
        # Keep unverified observations in ranking. Only the outcome is missing.
        rows = []
        for symbol in symbols:
            last = history[-1][symbol]
            bars = [s.get(symbol) for s in future]
            rows.append([v for b in bars for v in b[2:6]] if lab.outcome(last, bars)
                        else [np.nan] * (4*beta.HOLD))
        df = pd.DataFrame(f)
        df['symbol'], df['date'], df['end'] = symbols, str(signal), str(day)
        df[[k+str(i) for i in range(1, beta.HOLD+1) for k in 'ohlc']] = np.asarray(rows)
        frames.append(df)
    frame = pd.concat(frames, ignore_index=True)
    frame.to_pickle(CACHE / f'{year}.pkl')
    return year, len(frame)


def build(workers):
    CACHE.mkdir(parents=True, exist_ok=True)
    paths = files()
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for result in pool.map(year_frame, [(y, paths) for y in range(2012, 2027)]):
            print(result, flush=True)


def race(df, stop=5, target=10, trail=None):
    """One long position. Resolve opening gaps first, then the daily range."""
    entry = df.o1.to_numpy()
    floor = entry*(1-np.asarray(stop)/100)
    ceiling = entry*(1+target/100)
    active = np.isfinite(entry)
    price = df.c5.to_numpy().copy()
    event = np.where(active, 'time', 'missing').astype('U8')
    ambiguous = np.zeros(len(df), bool)
    gap = np.zeros(len(df), bool)
    for i in range(1, beta.HOLD+1):
        o, h, low, c = [df[k+str(i)].to_numpy() for k in 'ohlc']
        down = active & (o < ceiling-1e-9) & (low <= floor+1e-9)
        up = active & (o > floor+1e-9) & (h >= ceiling-1e-9)
        ambiguous |= up & down
        gap |= down & (o < floor-1e-9)
        price[up], event[up] = ceiling[up], 'target'
        # A stop wins an unresolved tie. A gap can lose more than the stop.
        price[down], event[down] = np.minimum(o, floor)[down], 'stop'
        active &= ~(up | down)
        if trail:
            floor = np.maximum(floor, c*(1-trail/100))
    net = 100*(price/entry-1)-COST
    return pd.DataFrame(dict(event=event, net=net, ambiguous=ambiguous, gap=gap), index=df.index)


def fit(train, keys):
    from sklearn.ensemble import HistGradientBoostingClassifier

    clf = HistGradientBoostingClassifier(max_iter=55, learning_rate=.075,
        max_leaf_nodes=8, max_depth=4, min_samples_leaf=500, l2_regularization=100,
        max_bins=128, early_stopping=False, random_state=920)
    clf.fit(train[keys].to_numpy(), train.event.to_numpy())
    trees = []
    for stage in clf._predictors:
        for predictor in stage:
            tree = []
            for i, n in enumerate(predictor.nodes):
                tree.append([0, 0, i, i, float(n['value'])] if n['is_leaf'] else [
                    int(n['feature_idx']), float(n['num_threshold']), int(n['left']), int(n['right']), 0])
            trees.append(tree)
    fitted = dict(keys=keys, classes=clf.classes_.tolist(), trees=trees, recipe=beta.RACE,
                  intercept=clf._baseline_prediction[0].tolist(), depth=clf.max_depth)
    return clf, fitted


def train_years(frame):
    keys = list(beta.model()['terms']) + ['up_rms', 'down_rms', 'asymmetry']
    pieces = []
    for year in range(2022, 2027):
        # Purge all labels crossing the refit boundary, including the five
        # sessions at the end of December. Include unverified rows at scoring.
        train = frame[(frame.end < str(year)) & (frame.event != 'missing')]
        test = frame[frame.date.str.startswith(str(year))].copy()
        print('Fit', year, len(train), len(test), flush=True)
        clf, fitted = fit(train, keys)
        p = beta.probabilities(test, fitted)
        np.testing.assert_allclose(p, clf.predict_proba(test[keys].to_numpy()), atol=1e-10)
        test['p_first'] = p[:, 1]
        pieces.append(test)
        fitted.update(year=year, train_count=len(train), trained_through=train.end.max())
        (CACHE / f'fit-{year}.json').write_text(json.dumps(fitted, allow_nan=False))
    pd.concat(pieces, ignore_index=True).to_pickle(CACHE / 'predictions.pkl')


def train():
    frame = pd.concat([pd.read_pickle(CACHE/f'{y}.pkl') for y in range(2012, 2027)], ignore_index=True)
    frame = pd.concat([frame, race(frame, beta.RACE['stop'], beta.TARGET)], axis=1)
    train_years(frame)


def select(frame, score_order=False, **gates):
    returns = frame[list(beta.RETURNS)].to_numpy()
    p = frame.p_first.to_numpy()
    rank_by = p if score_order else frame.atr_pct.to_numpy()
    chosen = []
    for idx in frame.groupby('date', sort=False).indices.values():
        chosen.extend(idx[beta.select_upside(p[idx], returns[idx], rank_by[idx], **gates)])
    return frame.iloc[chosen]


def stats(picks):
    ok = picks[picks.event != 'missing']
    if ok.empty:
        return dict(signals=len(picks), unknown=len(picks))
    counts = {e: int((picks.event == e).sum()) for e in ['target', 'stop', 'time']}
    return dict(signals=len(picks), dates=picks.date.nunique(), unknown=len(picks)-len(ok),
                **counts, first_pct=round(100*counts['target']/len(picks), 2),
                touch_pct=round(100*picks.touch.mean(), 2),
                finish_pct=round(100*picks.finish.mean(), 2),
                ambiguous=int(ok.ambiguous.sum()), gap_stops=int(ok.gap.sum()),
                net_pct=round(ok.net.mean(), 2), median_pct=round(ok.net.median(), 2),
                loss_pct=round(100*(ok.net < 0).mean(), 2),
                worst_five_mean_pct=round(ok.net.nsmallest((len(ok)+19)//20).mean(), 2),
                hold_net_pct=round(ok.ret.mean()-COST, 2))


def uncertainty(test, chosen, matched):
    """Calendar blocks keep clustered names, quiet days and overlapping windows together."""
    dates = test.date.unique()
    rng = np.random.default_rng(147)
    starts = rng.integers(0, len(dates), (3000, (len(dates)+19)//20, 1))
    indices = ((starts + np.arange(20)) % len(dates)).reshape(3000, -1)[:, :len(dates)]
    def ratio(values):
        by_day = values.groupby(chosen.date).agg(['sum', 'count']).reindex(dates, fill_value=0)
        samples = by_day.to_numpy()[indices].sum(axis=1)
        good = samples[:, 1] > 0
        return np.percentile(samples[good, 0]/samples[good, 1], [2.5, 97.5]).round(2).tolist()
    hit = (chosen.event == 'target').astype(float)
    other = (matched.event == 'target').groupby(matched.date).mean()
    return dict(net_ci=ratio(chosen.net), atr_delta_ci_pp=ratio(100*(hit-chosen.date.map(other))))


def compare(test):
    # Both daily benchmarks run even when Beta abstains. For a like-for-like
    # comparison also restrict them to the same dates and number of slots.
    chosen = select(test)
    old = beta.model()
    prior = lab.select(test, beta.scores(beta.predict(test, old), old['rule']))
    atr = lab.select(test, test.atr_pct.to_numpy())
    slots = chosen.groupby('date').size()
    def matched(baseline):
        return baseline[baseline.groupby('date').cumcount() < baseline.date.map(slots)]
    ci = lab.interval(chosen.assign(touch=chosen.event == 'target'),
                      test[['date', 'event']].assign(touch=test.event == 'target'))
    matched_rate = chosen.date.map((test.event == 'target').groupby(test.date).mean()).mean()
    decline = chosen[chosen.market_pct <= beta.DECLINE]
    return dict(**stats(chosen), **uncertainty(test, chosen, matched(atr)),
                start=test.date.min(), through=test.end.max(),
                version=beta.RACE['version'], cost_pct=COST, sessions=test.date.nunique(),
                matched_pct=round(100*matched_rate, 2), first_ci=ci['touch_ci'],
                excess_ci_pp=ci['excess_ci_pp'], prior=stats(prior), atr=stats(atr),
                matched_prior=stats(matched(prior)), matched_atr=stats(matched(atr)),
                decline=dict(threshold=beta.DECLINE, **stats(decline)))


def publish():
    if COST != beta.RACE['cost']:
        raise ValueError('Reconcile the study and screener cost assumption')
    frame = pd.read_pickle(CACHE/'predictions.pkl')
    frame['touch'] = frame[[f'h{i}' for i in range(1, 6)]].max(axis=1)*100 >= frame.o1*110
    frame['finish'] = frame.c5*100 >= frame.o1*110
    frame['ret'] = 100*(frame.c5/frame.o1-1)
    test = frame[frame.date >= '2024'].copy()
    proof = compare(test)
    picks = select(test)
    # Simulate alternative exits on the identical long entries. Never use
    # these outcomes to replace a name or select the best exit in hindsight.
    exits = {}
    for key, stop, target, trail in [
            ('tight', 3, 10, None), ('wide', 7, 10, None),
            ('one_atr', picks.atr_pct, 10, None), ('target_only', 100, 10, None),
            ('trailing_five', 5, np.inf, 5)]:
        result = race(picks, stop, target, trail)
        exits[key] = stats(picks.assign(**result))
    partial = .5*(race(picks, 5, 5).net+picks.net)
    split = dict(net_pct=round(partial.mean(), 2), loss_pct=round(100*(partial.dropna()<0).mean(), 2))
    proof['exits'] = dict(half_at_five=split['net_pct'],
                          **{k: v['net_pct'] for k, v in exits.items()})
    fitted = json.loads((CACHE/'fit-2026.json').read_text())
    assert fitted['recipe'] == beta.RACE
    comparisons = []
    for stage, sub in [('2022–23', frame[frame.end < '2024']), ('2024–26', test)]:
        for gate in [.20, .25, .30]:
            for order in ['score', 'range']:
                floors = [gate] if order == 'score' else sorted({0, .15, .20, min(.25, gate), gate})
                for floor in floors:
                    result = select(sub, score_order=order == 'score', floor=floor, session_floor=gate)
                    comparisons.append(dict(period=stage, gate=gate, floor=floor, order=order, **stats(result)))
    report = dict(recipe=beta.RACE, files=len(files()), year=fitted['year'],
                  training_rows=fitted['train_count'], trained_through=fitted['trained_through'],
                  proof=proof, earlier=stats(select(frame[frame.end < '2024'])),
                  yearly={y: stats(select(g)) for y, g in frame.groupby(frame.date.str[:4])},
                  staggered=[stats(picks[picks.date.isin(test.date.unique()[i::5])]) for i in range(5)],
                  exits=exits, half_at_five=split, comparisons=comparisons, bands={k: dict(mean_score_pct=round(100*g.p_first.mean(), 2), **stats(g))
                    for k, g in picks.groupby(pd.cut(picks.p_first, [.2, .25, .30, 1], right=False,
                    labels=['20_to_25', '25_to_30', '30_plus']), observed=True)})
    (ROOT/'research/beta-upside.json').write_text(json.dumps(report, indent=2, allow_nan=False)+'\n')
    beta.UPSIDE.write_text(json.dumps(dict(fitted, proof=proof), allow_nan=False)+'\n')
    print(json.dumps(proof, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build', action='store_true', help='Rebuild yearly observations from cached NSE files')
    parser.add_argument('--workers', type=int, default=2)
    parser.add_argument('--train', action='store_true', help='Fit and check all five model vintages')
    parser.add_argument('--publish', action='store_true', help='Export the report and API model locally')
    args = parser.parse_args()
    if not (args.build or args.train or args.publish):
        parser.error('Choose one or more stages')
    if args.build:
        build(args.workers)
    if args.train:
        train()
    if args.publish:
        publish()
