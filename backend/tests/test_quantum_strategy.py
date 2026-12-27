"""The same OHLC rules must govern training, historical replay and paper records."""
import datetime as dt
import json
from pathlib import Path

import numpy as np
import pytest

import market_calendar as market
import morning
import quantum_paper as paper
import quantum_strategy as strategy


def path(first, n=5):
    return np.array([first + [[100,102,99,101]]*(n-len(first))], dtype=float)


def test_target_requires_surviving_the_stop():
    bars = np.concatenate([
        path([[100,110,95,103]]),
        path([[100,102,99,101],[91,112,90,105]]),
        path([[100,102,99,101],[112,113,90,100]]),
        path([[100,104,96,103],[102,110,99,105]]),
        path([[100,102,99,100]])])
    out = strategy.evaluate(bars, np.full(5,5.), 5)
    assert list(out['reason']) == ['Stop','Gap','Target','Target','Time']
    assert list(out['held']) == [0,0,10,10,0]
    assert out['net'] == pytest.approx([-5.49,-9.49,9.51,9.51,.51])
    assert list(out['when']) == [0,1,1,1,4]


def test_trend_uses_consecutive_closes_and_previous_floor():
    bars = np.concatenate([
        path([[100,125,94,120],[120,122,111,118]],60),
        path([[100,125,95,120],[121,140,114,137],[137,154,132,150],
              [151,156,145,152],[150,158,137,138]],60)])
    res = strategy.evaluate(bars,np.array([10.,10.]),60)
    assert list(res['reason']) == ['Trail','Trail']
    assert res['price'] == pytest.approx([111.6,141.36])
    assert res['held'] == pytest.approx([0,50])
    assert res['when'].tolist() == [1,4]
    capped = strategy.evaluate(bars,np.array([10.,10.]),60,capped=True)
    assert capped['net'] == pytest.approx([19.51,19.51])
    assert list(capped['held']) == [20,20]


def test_order_prefers_higher_probability_over_lower_atr():
    scores = dict(
        allowed=np.array([True, True]),
        p={'10': np.array([0.20, 0.42])},
        primary='10',
        signal=np.array([0.5, 0.9]),
        growth=np.array([0.12, 0.08]),  # lower ATR gave larger weight/growth to index 0
    )
    assert strategy.order(scores).tolist() == [1, 0]


def test_risk_and_market_gates():
    assert strategy.distance(np.array([1.,4.,11.]),5).tolist() == [4,6.8,10]
    assert strategy.distance(np.array([1.,4.,11.]),60).tolist() == [7,10,15]
    assert strategy.market_ok(0,.45)
    assert not strategy.market_ok(-.1,.9)
    assert not strategy.market_ok(4,.44)
    features = {k:np.ones(4) for k in strategy.load()['keys']}
    features['market_pct'] *= -1
    result = strategy.daily(list('ABCD'), features)
    json.dumps(result,allow_nan=False)
    for n,plan in result['plans'].items():
        assert plan['count'] == 0
        for item in plan['rows']:
            assert item['weight'] == 0
            if n=='60':
                p=item['p']
                assert 0<=p['50']<=p['35']<=p['20']<=100


def test_unverified_slot_is_never_substituted():
    item = dict(symbol='A',weight=10,turnover_cr=20,stop=5)
    bars = path([[100,111,97,108]])[0]
    curve,trades,lost = strategy.cohort([item,item],[bars,None],5,1e6)
    assert lost == len(trades) == 1
    assert trades[0]['qty'] == 1000
    assert curve[-1] == pytest.approx(1009510)
    stress = strategy.cohort([item,item],[bars,None],5,1e6,stress=True)[0]
    assert stress[-1] == pytest.approx(989510)


def test_frozen_book_does_not_overlap_or_rewrite(tmp_path,monkeypatch):
    monkeypatch.setattr(morning,'ROOT',tmp_path)
    monkeypatch.setattr(market,'trading_day',lambda day:day.weekday()<5)
    first = dt.date(2026,12,14)
    now = dt.datetime.combine(first,dt.time(8,30),market.IST)
    bar = morning.Bar('INEA','Alpha',100,112,99,105,2e6,2e8)
    row = dict(symbol='A',isin='INEA',close=100,levels={str(n):dict(p=22,rank=1) for n in (2,5,10,20,60)})
    item = dict(symbol='A',weight=10,stop=5,turnover_cr=20)
    signal = dict(version=strategy.VERSION,market=True,plans={str(n):dict(rows=[item]) for n in strategy.TERMS})
    def record(dates,clock):
        return paper.record(dict(rows=[row],strategy=signal),dates,[{'A':bar} for _ in dates],
                            clock.date(),clock)['books']['plans']
    start = [first-3*morning.DAY]
    assert record(start,now.replace(hour=10))['5']['pending'] is None
    original = record(start,now)
    item['weight'] = 0
    assert record(start,now) == original
    before = record([first],now+morning.DAY)
    assert before['5']['pending']['day'] == str(first)
    assert before['5']['pending']['elapsed'] == 1
    end = now+7*morning.DAY
    next_book = record([first+i*morning.DAY for i in range(5)],end)
    assert next_book['5']['cash'] == pytest.approx(1009510)
    assert next_book['5']['closed'] == 1
    assert next_book['5']['pending']['picks'] == []
    assert next_book['5']['pending']['need'] == 1
    assert next_book['10']['closed'] == 0
    assert record([first+4*morning.DAY],end) == next_book
    # Cash-only pause settles after 1 trading session instead of locking out for 5/60 sessions
    day_after = end + morning.DAY
    item['weight'] = 10
    reopened = record([end.date()], day_after)
    assert reopened['5']['closed'] == 2
    assert len(reopened['5']['pending']['picks']) == 1


def test_evening_visit_does_not_prematurely_freeze_next_morning(tmp_path,monkeypatch):
    monkeypatch.setattr(morning,'ROOT',tmp_path)
    monkeypatch.setattr(market,'trading_day',lambda day:day.weekday()<5)
    session = dt.date(2026,12,15)
    prev_evening = dt.datetime(2026,12,14,19,30,tzinfo=market.IST)
    bar = morning.Bar('INEA','Alpha',100,112,99,105,2e6,2e8)
    row = dict(symbol='A',isin='INEA',close=100,levels={str(n):dict(p=22,rank=1) for n in (2,5,10,20,60)})
    item = dict(symbol='A',weight=10,stop=5,turnover_cr=20)
    signal = dict(version=strategy.VERSION,market=True,plans={str(n):dict(rows=[item]) for n in strategy.TERMS})
    out = paper.record(dict(rows=[row],strategy=signal),[dt.date(2026,12,14)],[{'A':bar}],session,prev_evening)
    assert out['days'] == 0
    assert out['books']['plans']['5']['pending'] is None


def test_published_results_reconcile():
    study=json.loads((Path(__file__).parents[2]/'frontend'/'quantum-paths.json').read_text())
    assert study['version'] == strategy.load()['version']
    for key,report in study['results'].items():
        assert len(report['history']) == report['trades']
        assert report['curve'][0] == strategy.CAPITAL
        assert len(report['curve']) == report['groups']+1
        assert report['curve'][-1] == report['cash']
        assert strategy.CAPITAL+sum(t['pnl'] for t in report['history']) == pytest.approx(report['cash'],abs=.5)
        assert all(t['start'] <= t['finish'] <= report['end'] for t in report['history'])
        assert strategy.load()['models'][key]['training'] > 400000
