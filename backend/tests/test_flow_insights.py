from datetime import date, timedelta
from types import SimpleNamespace

import pytest

import flow_insights as desk
import money_flow_config as config


def test_sentiment_requires_cash_and_coverage_and_preserves_flat():
    days = [dict(fii=0, dii=0)] * 20
    assert desk.sentiment(days, [], 0, 0, None)['score'] is None
    cards = [dict(rs=dict(rs_1m=x), fpi=dict(period_end='p', latest_cr=x)) for x in (1, -1)]
    assert desk.sentiment(days, cards, 2, 1, 'p')['score'] == 50
    assert desk.sentiment(days, cards, 2, 1, 'new')['coverage'] == 80
    assert desk.sentiment(days[:-1]+[dict(fii=None, dii=0)], cards, 2, 1, 'p')['score'] is None
    assert desk.sentiment(days[:4], cards, 2, 1, 'p')['score'] is None


def test_pressure_normalized_and_recent_acceleration():
    days = [dict(fii=-5, dii=10)]*15 + [dict(fii=5, dii=10)]*5
    signal = desk.sentiment(days, [], 30, 3, None)
    assert signal['parts'][0]['value'] == 100
    assert signal['parts'][3]['value'] == 87.5
    assert signal['parts'][5]['value'] == 10


def dates(n):
    return [(date(2026, 1, 1) + timedelta(i)).isoformat() for i in range(n)]


def test_event_after_last_observation_ist_and_no_partial_or_missing_windows():
    ds = dates(26)
    market = {config.BENCHMARK: list(zip(ds, [100]*6 + [80, 100, 100, 100, 110] + [120]*15))}
    flows = [dict(date=ds[i], updated_utc=ds[i]+'T20:00:00+00:00', fii_net=v)
             for i, v in enumerate([-3, -2, -1, 10])]
    event, = desk.events(flows, [], market)
    assert event['known'] == ds[4] and event['entry'] == ds[5]
    assert event['results'] == {5: [10, 10, -20], 20: [20, 20, -20]}
    flows[1]['updated_utc'] = ds[8]+'T12:00:00+00:00'
    assert not desk.events(flows, [], market)
    assert not desk.events(flows[:2]+flows[3:], [], market)


def test_sector_reversal_uses_observation_time_clean_index_and_complete_closes():
    ds = dates(100)
    spec = next(s for s in config.SECTORS if s['fit'] == 'clean')
    rows = [dict(sector=spec['name'], period_start=ds[i*15], period_end=ds[i*15+14],
                 updated_utc=ds[i*15+21]+'T13:00:00+00:00', equity_net_inr_cr=v)
            for i, v in enumerate([-3, -2, -1, 6])]
    bars = {config.BENCHMARK: [(t, 100) for t in ds],
            spec['index']: [(t, 200 if t == ds[72] else 100) for t in ds]}
    event, = desk.events([], rows, bars)
    assert event['entry'] == ds[67]
    assert event['results'][5] == [100, 0, 0]
    bars[spec['index']].pop(69)
    assert not desk.events([], rows, bars)
    rows[1]['period_end'] = ds[27]
    assert not desk.events([], rows, bars)


@pytest.mark.parametrize('reply,expected', [('[1,2,0]', True), ('[1,1,0]', False),
                                            ('[3,100,0]', False), ('Invented claim', False)])
def test_model_can_only_select_supplied_facts(monkeypatch, reply, expected):
    import score_explain as ai
    payload = dict(market=dict(latest=dict(date='2026-01-03', fii=-20, dii=25),
                               sessions_in_5d=5, fii_5d=-50, dii_5d=80), fpi={})
    fallback = desk.commentary(payload, [])
    monkeypatch.setenv('GROQ_API_KEY', 'test')
    monkeypatch.setattr(ai, 'cached', lambda *a: None)
    monkeypatch.setattr(ai, 'gate', lambda: None)
    monkeypatch.setattr(ai, '_add_tokens', lambda n: None)
    monkeypatch.setattr(ai, '_store', lambda *a: None)
    response = SimpleNamespace(json=lambda: dict(choices=[dict(message=dict(content=reply))]))
    monkeypatch.setattr(ai, '_post', lambda *a: response)
    out = desk.commentary(payload, [], use_ai=True)
    assert out['ai'] is expected
    assert set(out['lines']) <= set(fallback['lines'])
