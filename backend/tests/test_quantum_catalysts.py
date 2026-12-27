"""Tests for the Quantum Research Stage 2 Catalyst Intelligence Brain."""
import datetime as dt
import json

import pytest

import market_calendar as market
import morning
import quantum_catalysts as cat
import quantum_paper as paper


def _row(symbol='ACME', **overrides):
    base = dict(
        symbol=symbol, name=f'{symbol} Industries Ltd', isin=f'INE{symbol}01',
        sector='Capital Goods', close=250.0, change_pct=2.5, week_pct=4.0, month_pct=8.0,
        relative_pct=2.1, atr_pct=3.5, turnover_cr=25.0, volume_x=1.8, location=0.8,
        volume_pressure=0.4, delivery=52.0, delivered=2.1,
        facts=dict(roce_pct=22.0, cfo_to_pat=0.95, debt_equity_x=0.3, pledge_pct=0.0,
                   revenue_yoy_pct=18.0, pat_yoy_pct=24.0, prev_pat_yoy_pct=12.0),
        events=[],
    )
    base.update(overrides)
    return base


def test_material_order_win_with_ca_hygiene_scores_high():
    row = _row(events=[dict(
        kind='order', score=12, at='2026-12-26T10:00:00+05:30',
        text='Order ₹400.0 Cr · 8.0% of market cap · 28.5% of trailing sales',
        url='https://nsearchives.nseindia.com/order.pdf',
    )])
    res = cat.score_row(row)
    assert res is not None
    assert res['tier'] == 'high' and res['score'] >= 75
    assert res['primary_kind'] == 'order'
    assert res['pillars']['materiality'] >= 30
    assert res['pillars']['smart_money'] >= 18
    assert res['pillars']['hygiene'] == 20.0
    assert res['red_flags'] == []


def test_mou_trap_and_already_chased_penalised():
    row = _row(
        week_pct=24.0, month_pct=42.0, delivery=28.0, delivered=0.9,
        facts=dict(roce_pct=4.0, cfo_to_pat=-0.5, debt_equity_x=2.8, pledge_pct=25.0),
        events=[dict(
            kind='order', score=6, at='2026-12-26T10:00:00+05:30',
            text='Signed non-binding MoU for potential ₹100 Cr project',
            url='https://nsearchives.nseindia.com/mou.pdf',
        )],
    )
    res = cat.score_row(row)
    assert res is not None
    assert res['tier'] == 'caution'
    assert res['score'] < 30
    assert any('MoU' in f for f in res['red_flags'])
    assert any('ran up' in f for f in res['red_flags'])
    assert any('pledge' in f.lower() for f in res['red_flags'])
    assert any('cash flow' in f.lower() for f in res['red_flags'])


def test_regulatory_caution_and_negative_news_shield():
    row = _row(events=[
        dict(kind='caution', score=-12, at='2026-12-26T11:00:00+05:30',
             text='USFDA Form 483 with 6 observations at manufacturing unit'),
        dict(kind='press', score=0, at='2026-12-26T12:00:00+05:30',
             text='Company faces GST raid and show cause notice'),
    ])
    res = cat.score_row(row)
    assert res is not None
    assert res['tier'] == 'caution'
    assert res['pillars']['risk'] <= -30
    assert len(res['red_flags']) >= 2


def test_transformation_concall_and_policy_confluence():
    row = _row(events=[])
    res = cat.score_row(
        row,
        transformations=[dict(kind='transformation', confirmed=True, reason='Capacity addition',
                              at='2026-12-26', text='New 500 MW plant commissioned')],
        concall=dict(kind='concall', key_call=True, at='2026-12-25', text='Q2 earnings call · Key call · Raised FY27 guidance'),
        policy_sym=[dict(kind='policy', impact='positive', at='2026-12-24', text='PIB (positive): PLI tranche approved')],
    )
    assert res is not None
    assert res['tier'] == 'high' and res['score'] >= 80
    assert {'transformation', 'concall', 'policy'} <= set(res['families'])
    assert res['horizon'] == '20–60 sessions'


def test_catalyst_pre_open_freeze_and_5d_grading(tmp_path, monkeypatch):
    monkeypatch.setattr(morning, 'ROOT', tmp_path)
    monkeypatch.setattr(market, 'trading_day', lambda day: day.weekday() < 5)
    monkeypatch.setattr(cat, '_load_transformation', lambda asof: {})
    monkeypatch.setattr(cat, '_load_concalls', lambda now: {})
    monkeypatch.setattr(cat, '_load_policy', lambda asof: ({}, {}))

    session = dt.date(2026, 12, 14)
    prev_evening = dt.datetime(2026, 12, 13, 19, 30, tzinfo=market.IST)
    morning_pre = dt.datetime.combine(session, dt.time(8, 30), market.IST)

    row = _row(symbol='WIN1', close=100.0, events=[dict(
        kind='results', score=12, at='2026-12-13T18:00:00+05:30',
        text='Q2 · sales +22.0% · profit +35.0% YoY · historical EPS surprise +1.8σ',
    )])

    # Evening before must NOT freeze tomorrow's catalyst ledger
    eve_board = cat.build([row], '2026-12-11', session, prev_evening, record=True, allow_ai=False)
    assert eve_board['scorecard']['frozen_days'] == 0

    # Pre-open on session morning freezes the catalyst
    am_board = cat.build([row], '2026-12-11', session, morning_pre, record=True, allow_ai=False)
    assert am_board['scorecard']['frozen_days'] == 1
    assert am_board['counts']['high'] == 1

    # Seed 5 trading days of bars (+12% gain from 100 open to 112 close)
    with paper.connect() as db:
        for i in range(5):
            d = session + dt.timedelta(days=i)
            prices = {'WIN1': ['INEWIN101', 100.0 + i * 2, 105.0 + i * 2, 99.0 + i * 2, 104.0 + i * 2]}
            db.execute('INSERT OR IGNORE INTO bars VALUES (?,?)', (str(d), paper.pack(prices)))

    later = dt.datetime(2026, 12, 21, 10, 0, tzinfo=market.IST)
    graded = cat.build([row], '2026-12-18', dt.date(2026, 12, 21), later, record=True, allow_ai=False)
    t5 = graded['scorecard']['terms']['5']
    assert t5['verified'] == 1
    assert t5['win_pct'] == 100.0
    assert t5['avg_net'] == pytest.approx(11.51, abs=0.05)
    assert t5['by_kind'][0]['kind'] == 'results'
    json.dumps(graded, allow_nan=False)


def test_sector_circular_never_scores_a_company():
    tail = dict(kind='policy', impact='positive', at='2026-12-24', text='PIB (positive): two railway lines in Odisha')
    assert cat.score_row(_row(delivery=None, delivered=None), policy_sector=[tail]) is None
    order = [dict(kind='order', score=12, at='2026-12-26T10:00:00+05:30', text='Order ₹550.0 Cr · 31.2% of trailing sales')]
    alone, beside = (cat.score_row(_row(events=order), policy_sector=p) for p in (None, [tail]))
    assert alone['score'] == beside['score'] and 'policy' not in beside['families']


def test_two_filings_about_one_project_count_once():
    one = dict(kind='transformation', confirmed=False, reason='Capacity addition', at='2026-12-23', text='Capacity addition')
    first, second = (cat.score_row(_row(), transformations=t) for t in ([one], [one, dict(one, reason='Business expansion')]))
    assert first['pillars'] == second['pillars']
