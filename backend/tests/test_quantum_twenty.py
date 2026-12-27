"""End-to-end daily shortlist, sources, quantum features and prospective results."""
import datetime as dt
import json
from contextlib import closing

import numpy as np
import pytest

import market_calendar as market
import morning
import policy_brief
import quantum_catalysts as cat
import quantum_circuit as circuit
import quantum_evidence as evidence
import quantum_paper as paper
import quantum_twenty as q

DAY = dt.date(2026, 12, 7)
NOW = dt.datetime.combine(DAY, dt.time(8, 55), market.IST)
DATES = [DAY-dt.timedelta(days=i) for i in range(7, 2, -1)]


def share(sym='TEST', p=20, **kw):
    r = dict(symbol=sym, name='Test', isin='IN'+sym, sector='Power', levels={'20': dict(p=p)},
             change_pct=2, week_pct=4, month_pct=8, relative_pct=3, close=100, atr_pct=3,
             turnover_cr=12, volume_pressure=.1, delivery=None, delivered=None, repeat=None,
             events=[], policies=[], buyers=[])
    return dict(r, **kw)


def test_nuclear_theme_is_dated_and_specific_and_direct_stock_direction_wins(monkeypatch):
    it = dict(title='SHANTI Act notified', date='2026-12-03', source='PIB',
              sectors=['Power'], stocks=[dict(symbol='X', direction='hurt', reason='cost')], impact='mixed')
    assert policy_brief.worth_reading(it)
    assert 'Power' in policy_brief.read_by_rules(it)['sectors']
    rows = [share(s) for s in ['NTPC', 'BHEL', 'X', 'UNRELATED']]
    doc = [dict(it, impact='positive'), dict(it, first_seen='2026-12-08'), dict(it, date='2025-12-03')]
    got = evidence.policies(doc, rows, DAY)
    assert set(got) == {'NTPC', 'BHEL', 'X'}
    assert len(got['NTPC']) == 1 and 0 < got['NTPC'][0]['effect'] < 1
    assert got['X'][0]['effect'] == -1
    assert not q.describe(share('X', policies=got['X']), False)[2]
    assert evidence.policies([dict(it, title='SHANTI Bill proposed')], rows, DAY)['BHEL'][0]['effect'] == 0
    monkeypatch.setattr(policy_brief, 'brief', lambda **k: dict(items=doc))
    assert cat._load_policy(str(DAY))[0]['X'][0]['impact'] == 'negative'


def test_deals_are_netted_deduplicated_and_not_inferred():
    def trade(client, side, qty, **kw):
        return dict(dict(symbol='A', client=client, kind='block', price=100,
                         side=side, qty=qty, date=str(DATES[-1])), **kw)
    b = trade('XYZ MUTUAL FUND', 'BUY', 500000)
    rows = [b,b,trade('XYZ MUTUAL FUND','SELL',200000),trade('New','BUY',300000),
            trade('New','SELL',295000),trade('Late','BUY',1000000,date=str(DAY))]
    people = evidence.clients(rows, [str(d) for d in DATES])
    assert len(people['A']) == 1
    assert people['A'][0]['value_cr'] == 3 and people['A'][0]['institutional']
    _, x, _ = q.describe(share(buyers=people['A']), False)
    assert x[5] == x[6] == 1
    r, x, _ = q.describe(share(delivery=75,delivered=2,repeat=3), False)
    assert x[3] == x[4] == 1 and x[5] == x[6] == 0 and not r['buyers']


def test_quantum_profile_is_normalised_and_can_change_order():
    strong, weak = circuit.REFERENCES
    assert np.linalg.norm(circuit.state(strong)) == pytest.approx(1)
    assert circuit.contrast(strong) > 0 > circuit.contrast(weak)
    rows = [share('A',week_pct=1), share('B',week_pct=6)]
    doc = q._rank(rows, set(), np.array([0.] * (len(q.PRIOR)-1) + [4.]), np.zeros_like(q.PRIOR[:-1]))
    assert doc['lists']['hybrid'] == ['B', 'A']
    assert doc['lists']['classical'] == ['A', 'B']


def test_risk_and_warnings_veto_high_scores_and_small_lists_stay_small():
    bad = [share('BAD', 99, events=[dict(kind='press', text='Plant suspended')]), share('HOT', 99, week_pct=25),
           share('WARN', 99)]
    doc = q._rank(bad+[share('OK')], {'WARN'}, q.PRIOR, q.PRIOR[:-1])
    assert len(doc['universe']) == 4
    assert doc['lists']['hybrid'] == ['OK']
    assert q._rank(bad, {'WARN'}, q.PRIOR, q.PRIOR[:-1])['rows'] == []


def test_feeds_and_repeated_delivery(monkeypatch):
    import special
    import money_flow_store
    monkeypatch.setattr(special, '_load_cache', lambda: {'panel': True})
    monkeypatch.setattr(money_flow_store, 'deals_since', lambda d: [])
    monkeypatch.setattr(policy_brief, 'brief', lambda **k: dict(items=[]))
    monkeypatch.setattr(cat, '_load_transformation', lambda d: {})
    history = dict(zip(map(str,DATES),[100,150,105,160,190]))
    monkeypatch.setattr(evidence.setup_signals, 'panel_delivery', lambda *a:
                        {'TEST': dict(median20=100, history=history, pct=70, value_x=2)})
    row = share()
    news = dict(filings={'TEST':[dict(text='New order', kinds=['order'], at=str(DATES[-1]))]})
    data = dict(filings=dict(rows=[dict(symbol='TEST', headline='Fraud', at='2026-12-07T09:00:00+05:30')]))
    evidence.collect([row], DATES, NOW, data, {}, news)
    assert row['repeat'] == 3 and row['delivery'] == 70
    assert len(row['events']) == 1 and q.describe(row, False)[1][9] > 0


def test_no_late_freeze_daily_learning_no_replay_and_no_early_targets(tmp_path, monkeypatch):
    monkeypatch.setattr(morning, 'ROOT', tmp_path)
    monkeypatch.setattr(market, 'trading_day', lambda d: d.weekday()<5)
    monkeypatch.setattr(evidence, 'collect', lambda *args: {})
    rows = [share(str(i), 35-i) for i in range(21)]

    rows[0]['buyers'] = [dict(client='Buyer A', at=str(DATES[-1]), value_cr=2, institutional=False, side='buy')]

    def run(now, session=DAY, dates=DATES):
        return q.daily(rows, dates, session, now, {}, {}, {}, lambda: now)

    for now in (NOW.replace(hour=7), NOW.replace(hour=9,minute=15)):
        assert not run(now)['saved']
    board = run(NOW)
    assert board['saved'] and len(board['rows']) == 15 and board['rows'][0]['symbol'] == '0'
    rows[0]['levels']['20']['p'] = 0
    assert run(NOW.replace(hour=10)) == board
    assert board['learning']['terms']['1']['count'] == 0
    days = [DAY+dt.timedelta(days=i) for i in range(30) if (DAY+dt.timedelta(days=i)).weekday()<5]
    with closing(paper.connect()) as db, db:
        for i,d in enumerate(days[:20]):
            bars = {str(j): ['IN'+str(j),100,120 if j<5 else 111,90,95 if j<5 else 105] for j in range(21)}
            if i == 2:
                bars.pop('7')
                bars['8'][0] = 'OTHER'
            db.execute('INSERT INTO bars VALUES (?,?)',(str(d),paper.pack(bars)))

    def graded(i):
        return run(dt.datetime.combine(days[i], dt.time(8), market.IST), days[i], days[:i])
    first = graded(1)
    assert first['learning']['terms']['1']['count'] == 21
    assert first['learning']['changes']
    assert not graded(19)['learning']['performance']
    final = graded(20)
    assert final == graded(20)
    report = final['learning']
    assert report['terms']['20']['count'] == 19
    assert report['buyers_learned'] == 1
    assert first['learning']['buyers_learned'] == 0
    assert report['performance']['hybrid5']['hits'] == [5,5,5]
    assert report['performance']['hybrid5']['net'] == pytest.approx(-5.49)
    assert report['performance']['hybrid10']['missing'] == 2
    assert report['performance']['hybrid15']['count'] == 13
    assert report['last']['rows'][0]['peak'] == 20
    json.dumps(final, allow_nan=False)


def test_daily_worker_uses_trained_price_score_and_revisits_preview(monkeypatch, tmp_path):
    import quantum
    import money_flow_store
    import special
    import early_sources
    monkeypatch.setattr(morning,'ROOT',tmp_path)
    monkeypatch.setattr(market,'trading_day',lambda d:d.weekday() < 5)
    monkeypatch.setattr(market,'now',lambda:NOW)
    monkeypatch.setattr(quantum,'_snapshot',None)
    monkeypatch.setattr(quantum,'_running',False)
    monkeypatch.setattr(quantum,'_retry',0)
    dates = morning.sessions(DAY)
    early = NOW.replace(hour=7)
    monkeypatch.setattr(quantum,'_snapshot',(tuple(dates),{'twenty':{'saved':None}},None,early))
    hist = [{sym:morning.Bar('IN'+sym,sym,100,102,98,100,2e6,2e8) for sym in ('NTPC','TEST')} for d in dates]
    monkeypatch.setattr(morning,'load_history',lambda dates:hist)
    monkeypatch.setattr(quantum,'reference',lambda *a:{})
    monkeypatch.setattr(early_sources,'warm',lambda:None)
    monkeypatch.setattr(early_sources,'read',lambda now:({},{}))
    monkeypatch.setattr(quantum.news,'daily',lambda *a,**k:dict(status='ready'))
    monkeypatch.setattr(cat,'build',lambda *a,**k:None)
    monkeypatch.setattr(cat,'_load_transformation',lambda d:{})
    monkeypatch.setattr(money_flow_store,'deals_since',lambda d:[])
    monkeypatch.setattr(special,'_load_cache',lambda:None)
    monkeypatch.setattr(policy_brief,'brief',lambda **k:dict(items=[
        dict(date='2026-12-04',title='SHANTI Act notified',source='PIB')]))

    class Synchronous:
        def __init__(self, target, args, **kw):
            self.target, self.args = target, args

        def start(self):
            calls.append((self.target,self.args))

    calls=[]
    monkeypatch.setattr(quantum.threading,'Thread',Synchronous)
    assert quantum.feed(warm=True)['status']=='building'
    target,args = calls.pop()
    target(*args)
    feed = quantum.feed()
    assert feed['twenty']['saved']
    assert feed['twenty']['rows'][0]['symbol']=='NTPC'
    assert feed['twenty']['rows'][0]['price_p']==feed['rows'][0]['levels']['20']['p']
    assert not calls
    json.dumps(feed, allow_nan=False)
