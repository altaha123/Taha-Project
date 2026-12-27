"""Prospective 20-session research. Freeze the complete universe before entry.
Learn from one-day closes and complete twenty-day paths, never from a preview.
"""
from contextlib import closing
import datetime as dt
import numpy as np

import quantum_circuit as circuit
import quantum_evidence as evidence
import quantum_paper as paper

VERSION = 'twenty-1'
SIZES = (5, 10, 15)
FREEZE = dt.time(8, 55)
FEATURES = ('15% price model', 'momentum', 'volume pressure', 'delivery', 'repeated delivery',
            'net deals', 'institutional buying', 'orders', 'earnings', 'filings', 'press',
            'policy', 'risk', 'volatility', 'delivery observed', 'buyer record', 'quantum')
# Initial research weights, not probabilities. Forward regression learns corrections.
PRIOR = np.array([24, 9, 4, 6, 4, 6, 4, 7, 6, 5, 3, 7, -10, -3, 0, 5, 4.])
TERMS = (1, 20)


def clip(x):
    return min(1., max(-1., float(x)))


def describe(r, warning):
    levels = r['levels']['20']
    events = [e for e in r['events'] if e['kind'] != 'deal']

    def strength(kind):
        return max([0]+[(e.get('score') or 0)/12 for e in events if e['kind'] == kind])

    press = [e['text'] for e in events if e['kind'] == 'press']
    negative = any(e['kind'] == 'caution' or evidence.ADVERSE.search(e['text']) for e in events)
    head = 1 if any(evidence.SUPPORT.search(t) for t in press) else 0
    policy = r['policies']
    downs = [p['effect'] for p in policy if p['effect'] < 0]
    effect = min(downs) if downs else max((p['effect'] for p in policy), default=0)
    mult, pct = r.get('delivered'), r.get('delivery')
    direction = 1 if r['volume_pressure'] > 0 else -1 if r['volume_pressure'] < 0 else 0
    delivery = direction*clip(max(0, (mult or 1)-1))*min(1, (pct or 0)/45)
    repeat = direction*min(1, (r['repeat'] or 0)/3)
    buyers = r['buyers']
    net = sum(p['value_cr']*(1 if p['side']=='buy' else -1) for p in buyers)
    scale = max(1, .25*r['turnover_cr'])
    deals = clip(net/scale)
    funds = clip(sum(p['value_cr']*(1 if p['side']=='buy' else -1)
                     for p in buyers if p['institutional'])/scale)
    history = [b['history_signal'] for b in buyers if b['side']=='buy' and 'history_signal' in b]
    buyer_record = sum(history)/len(history) if history else 0
    trend = clip((r['relative_pct'] + r['week_pct'])/15)
    order, profit = strength('order'), strength('results')
    filing = max(strength('filing'), strength('transformation'))
    risk = min(1, max(0, r['month_pct']-20)/20 + max(0, r['week_pct']-12)/10)
    inputs = [trend, (delivery+repeat)/2, (deals+funds)/2,
              clip(max(order, profit, filing, head*.4) + effect - int(negative))]
    inputs = [round(v, 5) for v in inputs]
    q = circuit.contrast(inputs)
    x = [clip((levels['p']-20)/30), trend, clip(r['volume_pressure']*3), delivery, repeat,
         deals, funds, order, profit, filing, head, effect, risk, clip(r['atr_pct']/8),
         int(pct is not None), buyer_record, q]
    reasons = []
    if warning or negative:
        reasons.append('Recent adverse disclosure or results warning')
    if downs:
        reasons.append('Potential adverse policy impact')
    if risk:
        reasons.append('Already rose sharply')
    if r['atr_pct'] >= 5:
        reasons.append('Wide daily price swings')
    info = dict(symbol=r['symbol'], name=r['name'], sector=r.get('sector'), close=r['close'],
                change=r['change_pct'], week=r['week_pct'], atr=r['atr_pct'], price_p=levels['p'],
                delivery=pct, multiple=mult, repeat=r['repeat'], buyers=buyers[:8],
                events=events[:6], policies=policy[:4], risks=reasons, inputs=inputs,
                quantum=round(q, 6))
    # Negative disclosures override momentum. Block high extension and avoid promoting
    # a price spike in a falling trend without any supporting evidence.
    ok = not (warning or negative or effect < 0 or risk >= 1)
    ok = ok and (trend > 0 or max(order, profit, filing, delivery, deals, effect, head) > 0)
    return info, [round(float(v), 6) for v in x], ok


def _tables(db):
    db.executescript('''
        CREATE TABLE IF NOT EXISTS twenty_runs(
          version TEXT, day TEXT, saved TEXT, snapshot BLOB, PRIMARY KEY(version,day));
        CREATE TABLE IF NOT EXISTS twenty_results(
          version TEXT, day TEXT, n INTEGER, finished TEXT, stats BLOB, PRIMARY KEY(version,day,n));
    ''')


def _outcome(r, bars):
    prior = r['close']
    for bar in bars:
        if not bar or bar[0] != r['isin'] or bar[1] <= 0 or bar[4] <= 0 or abs(bar[1]/prior-1) >= .21:
            return None
        prior = bar[4]
    if bars[0][2] == bars[0][3]:
        return None
    op = bars[0][1]
    peak = 100*(max(b[2] for b in bars)/op-1)
    low = 100*(min(b[3] for b in bars)/op-1)
    net = 100*(prior/op-1)-paper.COST
    return dict(hits=[int(peak+1e-8 >= t) for t in (10,15,20)], net=net, low=low, peak=peak)


def _stats(rows):
    return dict(count=len(rows), hits=[sum(r['hits'][j] for r in rows) for j in range(3)],
                net=round(sum(r['net'] for r in rows), 5))


def _grade(doc, path, n):
    features, targets, observed = [], [], {}
    for row in doc['universe']:
        sym = row['symbol']
        outcome = _outcome(row, [b.get(sym) for b in path])
        if not outcome:
            continue
        observed[sym] = outcome
        features.append(row['x'])
        if n == 1:
            targets.append(clip(outcome['net']/5))
        else:
            # Sustain gains as well as touching the milestones. Penalise deep falls.
            a, b, c = outcome['hits']
            targets.append(.2*(a+b+c) + .3*clip(outcome['net']/15) + .1*clip(outcome['low']/10))
    # Count a client only on the trading session immediately following a disclosure.
    # A five-session display window must not train on the same trade five times.
    clients = {}
    if n == 20 and observed:
        base = np.mean([o['hits'][1] for o in observed.values()])
        for row in doc['universe']:
            if row['symbol'] not in observed:
                continue
            for client in row['new_buyers']:
                hit = observed[row['symbol']]['hits'][1]
                stats = clients.setdefault(client, [0, 0, 0.])
                stats[0] += 1
                stats[1] += hit
                stats[2] += float(hit-base)
    size = len(FEATURES)
    x = np.array(features).reshape(-1, size)
    y = np.array(targets)
    if len(x):
        x -= x.mean(axis=0)
        y -= y.mean()
    groups = {}
    for method, symbols in doc['lists'].items():
        for k in SIZES:
            vals = [observed[s] for s in symbols[:k] if s in observed]
            groups[method+str(k)] = dict(_stats(vals), missing=len(symbols[:k])-len(vals))
    detail = [dict(symbol=s, net=round(observed[s]['net'], 2), peak=round(observed[s]['peak'], 2),
                   low=round(observed[s]['low'], 2)) if s in observed else dict(symbol=s)
              for s in doc['lists']['hybrid']]
    return dict(xx=(x.T@x).tolist(), xy=(x.T@y).tolist(), count=len(y), groups=groups, detail=detail, clients=clients)


def _mature(db, asof):
    for n in TERMS:
        pending = db.execute('''SELECT day FROM twenty_runs r WHERE version=? AND day<=?
          AND NOT EXISTS (SELECT 1 FROM twenty_results g WHERE g.version=r.version AND g.day=r.day AND g.n=?)
          ORDER BY day''', (VERSION, asof, n)).fetchall()
        for day, in pending:
            dates = paper._window(day, asof, n)
            if len(dates) < n:
                break
            prices = dict(db.execute('SELECT day,prices FROM bars WHERE day BETWEEN ? AND ?', (day, dates[-1])))
            if any(d not in prices for d in dates):
                continue
            doc = paper.unpack(db.execute('SELECT snapshot FROM twenty_runs WHERE version=? AND day=?',
                                          (VERSION, day)).fetchone()[0])
            stats = _grade(doc, [paper.unpack(prices[d]) for d in dates], n)
            db.execute('INSERT OR IGNORE INTO twenty_results VALUES(?,?,?,?,?)',
                       (VERSION, day, n, dates[-1], paper.pack(stats)))


def _learn(db, asof):
    """Ridge on daily centred examples. A separate fit excludes the quantum feature."""
    weights = PRIOR.copy()
    classic = PRIOR[:-1].copy()
    report = dict(saved=db.execute('SELECT COUNT(*) FROM twenty_runs WHERE version=?', (VERSION,)).fetchone()[0],
                  terms={}, performance={}, last=None)
    groups, clients = {}, {}
    for n in TERMS:
        xx, xy = np.zeros((len(PRIOR), len(PRIOR))), np.zeros_like(PRIOR)
        count = days = 0
        latest = None
        for day, end, blob in db.execute('''SELECT day,finished,stats FROM twenty_results
                WHERE version=? AND n=? AND finished<=? ORDER BY day''', (VERSION, n, asof)):
            data = paper.unpack(blob)
            xx += data['xx']
            xy += data['xy']
            count += data['count']
            days += 1
            latest = end
            if n == 20:
                for name, values in data['clients'].items():
                    clients.setdefault(name, np.zeros(3))
                    clients[name] += values
                report['last'] = dict(day=day, end=end, rows=data['detail'])
                for key, rec in data['groups'].items():
                    tot = groups.setdefault(key, dict(count=0, hits=np.zeros(3), net=0, missing=0))
                    for field in tot:
                        tot[field] += rec[field]
        report['terms'][str(n)] = dict(count=count, days=days, through=latest)
        # Shrink noisy short-term corrections much more than the actual objective.
        system = xx + np.eye(len(PRIOR))*500
        scale = 5 if n == 1 else 100
        weights += scale*np.linalg.solve(system, xy)
        classic += scale*np.linalg.solve(system[:-1, :-1], xy[:-1])
    for key, rec in groups.items():
        count = rec['count']
        report['performance'][key] = dict(count=count, missing=rec['missing'],
            hits=rec['hits'].astype(int).tolist(), net=round(rec['net']/count, 2) if count else None)
    report['changes'] = [dict(feature=FEATURES[i], delta=round(float(weights[i]-PRIOR[i]), 2))
                         for i in np.argsort(-abs(weights-PRIOR))[:4] if abs(weights[i]-PRIOR[i]) >= .005]
    report['buyers_learned'] = len(clients)
    return weights, classic, report, clients


def _rank(rows, warned, weights, classic, clients=None, asof=None):
    universe, info, eligible = [], {}, []
    for r in rows:
        sym = r['symbol']
        buyers = []
        for b in r['buyers']:
            if b['side'] == 'buy' and b['client'] in (clients or {}):
                count, hits, excess = clients[b['client']]
                b = dict(b, past=int(count), hits=int(hits), history_signal=clip(excess/(count+20)))
            buyers.append(b)
        item, x, ok = describe(dict(r, buyers=buyers), sym in warned)
        new_buyers = sorted({b['client'] for b in buyers if b['side']=='buy' and b['at']==asof})
        universe.append(dict(symbol=sym, isin=r['isin'], close=r['close'], x=x, new_buyers=new_buyers))
        if not ok:
            continue
        contributions = weights*x
        item.update(score=round(float(contributions.sum()), 4),
                    classical=round(float(classic@x[:-1]), 4),
                    drivers=[FEATURES[i] for i in np.argsort(-contributions) if contributions[i] > .25][:3])
        info[sym] = item
        eligible.append(sym)
    lists = {key: sorted(eligible, key=lambda s: (-info[s][field], s))[:15]
             for key, field in [('hybrid', 'score'), ('classical', 'classical'), ('price', 'price_p')]}
    return dict(universe=universe, lists=lists, rows=[info[s] for s in lists['hybrid']],
                eligible=len(eligible), quantum_weight=round(float(weights[-1]), 5))


def daily(rows, dates, session, now, data, sources, news, clock):
    """Build on the worker. Reopening an already saved session never changes its list."""
    asof, day = str(dates[-1]), str(session)
    with closing(paper.connect()) as db, db:
        _tables(db)
        _mature(db, asof)
        weights, classic, report, clients = _learn(db, asof)
        saved = db.execute('SELECT saved,snapshot FROM twenty_runs WHERE version=? AND day=?',
                           (VERSION,day)).fetchone()
        if saved:
            stamp, blob = saved
            doc = paper.unpack(blob)
        else:
            stamp = None
            coverage = evidence.collect(rows, dates, now, data, sources, news or {})
            coverage['NSE filings'] = (news or {}).get('status', 'unavailable')
            warned = set((news or {}).get('active_warnings', ()))
            doc = _rank(rows, warned, weights, classic, clients, asof)
            doc.update(coverage=coverage, observed=now.isoformat(timespec='seconds'))
            end = clock()
            if rows and paper._can_freeze(session, end) and end.time() >= FREEZE:
                stamp = end.isoformat(timespec='seconds')
                db.execute('INSERT OR IGNORE INTO twenty_runs VALUES(?,?,?,?)',
                           (VERSION, day, stamp, paper.pack(doc)))
                stamp, blob = db.execute('SELECT saved,snapshot FROM twenty_runs WHERE version=? AND day=?',
                                          (VERSION,day)).fetchone()
                doc = paper.unpack(blob)
                report['saved'] = db.execute('SELECT COUNT(*) FROM twenty_runs WHERE version=?', (VERSION,)).fetchone()[0]
        return dict(version=VERSION, saved=stamp, session=day, asof=asof, rows=doc['rows'],
                    eligible=doc['eligible'], screened=len(doc['universe']), coverage=doc['coverage'],
                    observed=doc['observed'], quantum_weight=doc['quantum_weight'], learning=report)
