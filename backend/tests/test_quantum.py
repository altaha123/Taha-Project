"""Research safeguards use only synthetic bars and the shipped scoring artefacts."""
import datetime as dt
import json

import pandas as pd
import pytest

import market_calendar as market
import morning
import quantum
import quantum_model as model
import quantum_paper as paper
from research import quantum_lab as lab


def history():
    return [{s: morning.Bar('INE'+s, s, 100, 104, 96, 100, 2e6, 2e8)
             for s in 'DCBA'} for _ in range(21)]


def test_five_horizons_stable_ranks_and_missing_stock():
    h = history()
    h[2].pop('C')
    result = quantum.forecast(h)
    assert [v['symbol'] for v in result['rows']] == list('ABD')
    assert len(result['regime']['track']) == 20
    assert model.HORIZONS == lab.HORIZONS
    for n in model.HORIZONS:
        levels = [row['levels'][str(n)] for row in result['rows']]
        assert [r['rank'] for r in levels] == [1, 2, 3]
        assert all(0 <= r['p'] <= 100 for r in levels)
    json.dumps(result, allow_nan=False)
    h[-1] = {}
    assert not quantum.forecast(h)['rows']


def test_fold_boundaries_no_overlapping_labels():
    days = [f'{y}-01-0{d}' for y in range(2021, 2025) for d in range(1, 5)]
    frame = pd.DataFrame({'idx': range(16), 'y2': [1.0]*16})
    frame.loc[12,'y2'] = float('nan')
    train, cal, test = lab.split(frame, 2024, 2, days)
    assert frame.index[train].tolist() == [0,1]
    assert frame.index[cal].tolist() == [4,5,6,7,8,9]
    # Unverifiable cases must stay in the candidate universe at selection.
    assert frame.index[test].tolist() == [12,13]


def test_context_requires_matching_day_and_complete_inputs():
    day = '2026-12-18'
    row = quantum.forecast(history())['rows'][0]
    scan = {'A': {'asof': day, 'sector': 'Tech', 'financials': {
        'revenue_yoy_pct': 12, 'pat_yoy_pct': 13, 'roce_pct': 20, 'debt_equity_x': 0}}}
    stale = dict(row, **quantum.context(row, scan, {}, {}, {}, '2026-12-17'))
    assert stale['sector'] is None and 'Compounders' not in quantum.signals(stale)
    same = dict(row, **quantum.context(row, scan, {}, {}, {}, day))
    assert 'Compounders' in quantum.signals(same)
    assert 'Turnaround' not in quantum.signals(same)


def test_forward_record_freezes_predictions_and_observes_full_horizon(tmp_path, monkeypatch):
    monkeypatch.setattr(morning, 'ROOT', tmp_path)
    monkeypatch.setattr(market, 'trading_day', lambda day: day.weekday() < 5)
    h = history()
    data = quantum.forecast(h)
    session = dt.date(2026, 12, 21)
    now = dt.datetime.combine(session, dt.time(8,30), market.IST)
    dates = [session - dt.timedelta(days=3)]
    assert paper.record(data, dates, h[:1], session, now.replace(hour=10))['days'] == 0
    first = paper.record(data, dates, h[:1], session, now)
    assert first['days'] == 1 and first['stats']['2']['verified'] == 0
    data['rows'][0]['levels']['2']['p'] = 99
    second = paper.record(data, dates, h[:1], session, now)
    assert first == second
    h[1]['B'] = h[1]['B']._replace(isin='NEW')
    h[1].pop('C')
    h[1]['A'] = h[1]['A']._replace(close=99)
    later = session + dt.timedelta(days=2)
    final = paper.record(data, [session, session+morning.DAY], h[:2], later, now.replace(day=23))
    report = final['stats']['2']
    assert report['verified'] == report['hits'] == 1
    assert report['net'] == pytest.approx(-1.49)
    assert report['missing'] == 2
    assert report['all_count'] == 2  # includes the unselected share
    assert report['shadow'] == pytest.approx(report['squared'])
    assert final['stats']['5']['all_count'] == 0
    assert paper.record(data, [session, session+morning.DAY], h[:2], later, now.replace(day=23)) == final


def test_price_gap_and_locked_entry_are_unverified():
    r = dict(isin='A', close=100)
    good = ['A',100,103,99,100]
    assert paper.settle(r,[good,good],2)['hit']
    for invalid in (None, ['A',125,128,124,125], ['A',100,100,100,100]):
        assert paper.settle(r,[invalid,good],2) is None


def test_reference_only_enriches_matching_companies():
    shares = [{'symbol':'360ONE', 'isin':'INE466L01038'}]
    assert quantum._industry_map(shares) == {'360ONE': 'Financial Services'}
    assert not quantum._industry_map([dict(shares[0],isin='NEW')])
    assert not quantum._industry_map([dict(shares[0],symbol='RENAMED')])
    fallback = {'sector':'Finance','financials':{'pat_yoy_pct':12}}
    row = shares[0]
    tape = {'360ONE': {'asof':'2026-12-17', 'sector':'Wrong day','sector_shift':3}}
    context = quantum.context(row,tape,{},{},{},'2026-12-18',fallback)
    assert context['sector'] == 'Finance' and context['shift'] is None
    assert context['sector_source'] == 'directory' and context['financials_source'] == 'filings'
    assert context['facts']['pat_yoy_pct'] == 12
    tape['360ONE'].update(asof='2026-12-18',sector='Current',financials={'pat_yoy_pct':-1})
    context = quantum.context(row,tape,{},{},{},'2026-12-18',fallback)
    assert context['sector'] == 'Current' and context['facts']['pat_yoy_pct'] == -1


def test_fallback_uses_only_dated_statements(monkeypatch):
    import fund_snapshot
    import fundamentals_store
    import scan
    day = dt.date(2026,12,18)
    monkeypatch.setattr(fundamentals_store, '_connect', lambda: None)
    def reports(*args):
        return {'A':[{'filed_at':None},{'filed_at':'2026-12-19'},{'filed_at':str(day)}],
                'B':[{'filed_at':'2026-12-19'}]}
    monkeypatch.setattr(scan, '_snapshot_rows', reports)
    def build(*tables,sector,asof):
        assert len(tables) == 4 and all(t == [{'filed_at':str(day)}] for t in tables)
        assert sector == 'Finance' and asof == day
        return {'filed_at':str(day), 'pat_yoy_pct':10}
    monkeypatch.setattr(fund_snapshot, 'build', build)
    result = quantum._statements(['A','B'], {'A':'Finance'}, day)
    assert list(result) == ['A'] and result['A']['pat_yoy_pct'] == 10
