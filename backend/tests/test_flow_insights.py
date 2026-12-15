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


def test_archive_events_evaluates_backfilled_rows_with_conservative_lag():
    ds = dates(100)
    spec = next(s for s in config.SECTORS if s['fit'] == 'clean')
    # Backfill sets updated_utc far in the future, disqualifying live events()
    rows = [dict(sector=spec['name'], period_start=ds[i * 15], period_end=ds[i * 15 + 14],
                 updated_utc='2027-01-01T13:00:00+00:00', equity_net_inr_cr=v)
            for i, v in enumerate([-3, -2, -1, 6])]
    bars = {config.BENCHMARK: [(t, 100) for t in ds],
            spec['index']: [(t, 125 if t == ds[73] else 100) for t in ds]}
    assert desk.events([], rows, bars) == []
    arch = desk.archive_events([], rows, bars)
    assert len(arch) == 1
    assert arch[0]['archive'] is True
    assert arch[0]['entry'] == ds[68]  # period_end ds[59] + 8d = ds[67] -> next close ds[68]
    assert arch[0]['results'][5] == [25.0, 0.0, 0.0]


def test_upsert_flows_preserves_original_updated_utc_when_values_unchanged(tmp_path, monkeypatch):
    import money_flow_store as store
    monkeypatch.setattr(store, 'DB_PATH', str(tmp_path / 'ts.db'))
    day = '2026-11-10'
    flow = {day: {'fii': {'buy': 100.0, 'sell': 80.0, 'net': 20.0},
                  'dii': {'buy': 90.0, 'sell': 60.0, 'net': 30.0}}}
    store.upsert_flows(flow)
    with store._tx() as conn:
        conn.execute("UPDATE inst_flow_daily SET updated_utc='2026-11-10T14:00:00+00:00' WHERE date=?", (day,))
    # Re-upserting identical figures must NOT clobber historical updated_utc
    store.upsert_flows(flow)
    got = store._connect().execute("SELECT updated_utc FROM inst_flow_daily WHERE date=?", (day,)).fetchone()[0]
    assert got == '2026-11-10T14:00:00+00:00'
    # Revising an actual value DOES refresh updated_utc
    flow[day]['fii']['net'] = 25.0
    store.upsert_flows(flow)
    got2 = store._connect().execute("SELECT updated_utc FROM inst_flow_daily WHERE date=?", (day,)).fetchone()[0]
    assert got2 != '2026-11-10T14:00:00+00:00'


def test_overview_auto_upgrades_legacy_snapshot_missing_insights(tmp_path, monkeypatch):
    import money_flow as M
    import money_flow_store as store
    import moneyflow_fixture as F
    monkeypatch.setattr(store, 'DB_PATH', str(tmp_path / 'up.db'))
    monkeypatch.setitem(M._members, 'map', F.members())
    monkeypatch.setitem(M._names, 'map', {})
    M._cache.update(at=0.0, payload=None)
    M._recompute_guard.update(at=0.0)
    F.seed(store)
    monkeypatch.setattr(M, '_panel', lambda: F.panel())
    # Seed a legacy pre-v2 snapshot without insights (exactly like live production before upgrade)
    store.save_snapshot(F.TODAY.isoformat(), {'available': True, 'as_of': F.TODAY.isoformat()}, [], [])
    page = M.overview()
    assert page['schema_version'] == M.SNAPSHOT_VERSION
    assert page['insights']['verdict']['headline']
    assert len(page['insights']['daily_sectors']) == 3
    assert page['insights']['daily_sectors'][0]['sector'] == F.IT
    assert page['insights']['daily_sectors'][0]['net_5d_cr'] > 0
    assert page['insights']['daily_sectors'][0]['confluence'] == 'Confirmed Inflow'
    assert page['insights']['leaders']
    assert page['insights']['recent_deals']
    # Sector detail also carries daily tape flow and 20D dates
    detail = M.sector_detail('information-technology')
    assert detail['daily']['sector'] == F.IT
    assert len(detail['daily']['spark_20d']) > 5
    assert len(detail['daily_dates']) == len(detail['daily']['spark_20d'])


def test_parse_fao_oi_csv_and_positioning_regime():
    import money_flow_sources as S
    sample = (
        '""Participant wise Open Interest (no. of contracts) in Equity Derivatives as on Dec 14, 2026"",,,,,,,,,,,,,,\n'
        'Client Type,Future Index Long,Future Index Short,Future Stock Long,Future Stock Short       ,'
        'Option Index Call Long,Option Index Put Long,Option Index Call Short,Option Index Put Short,'
        'Option Stock Call Long,Option Stock Put Long,Option Stock Call Short,Option Stock Put Short,'
        'Total Long Contracts,Total Short Contracts\n'
        'Client,163879,80265,3317432,263624,4573890,3515270,4428678,4000860,0,0,0,0,0,0\n'
        'DII,43453,29389,354150,4502202,12465,60519,1820,1374,0,0,0,0,0,0\n'
        'FII,47607,133756,3467998,2692181,740167,912723,910476,637767,0,0,0,0,0,0\n'
        'Pro,31276,42805,754408,435981,1357008,1161181,1342556,1009692,0,0,0,0,0,0\n'
        'TOTAL,286215,286215,7893988,7893988,0,0,0,0,0,0,0,0,0,0\n'
    )
    day, parsed = S.parse_fao_oi_csv(sample)
    assert day.isoformat() == '2026-12-14'
    assert set(parsed) == {'Client', 'DII', 'FII', 'Pro'}
    assert parsed['FII']['fut_idx_long'] == 47607.0
    pos = desk.fao_positioning([{'date': '2026-12-14', 'participants': parsed}],
                               market={'latest': {'fii': -444.0}})
    assert pos['available'] is True
    assert pos['fii']['idx_long_pct'] == 26.2
    assert pos['fii']['stk_net'] == 3467998 - 2692181
    assert pos['zone'] == 'Bearish Hedged'
    assert pos['regime'] == 'Index-Hedged Stock Accumulation'


def test_mf_sector_flows_matches_common_amcs_and_classifies_tug_of_war(tmp_path):
    import sqlite3
    db_path = tmp_path / 'holdings.db'
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute(
        'CREATE TABLE fund_holdings (amc_id TEXT, scheme TEXT, as_of TEXT, isin TEXT,'
        ' symbol TEXT, name TEXT, industry TEXT, quantity REAL, value_lakh REAL, pct_nav REAL, first_seen_utc TEXT)'
    )
    rows = [
        # Two common AMCs across 2026-10-31 and 2026-11-30; AMC3 only in Nov must be ignored.
        ('AMC1', 'S1', '2026-10-31', 'I1', 'INFY', 'Infosys', 'IT', 100, 10000, 10, 't'),
        ('AMC2', 'S2', '2026-10-31', 'I2', 'TATASTEEL', 'Tata Steel', 'Metals', 100, 10000, 10, 't'),
        ('AMC1', 'S1', '2026-11-30', 'I1', 'INFY', 'Infosys', 'IT', 150, 15000, 15, 't'),
        ('AMC2', 'S2', '2026-11-30', 'I2', 'TATASTEEL', 'Tata Steel', 'Metals', 80, 7000, 7, 't'),
        ('AMC3', 'S3', '2026-11-30', 'I2', 'TATASTEEL', 'Tata Steel', 'Metals', 999, 99900, 99, 't'),
    ]
    conn.executemany('INSERT INTO fund_holdings VALUES (?,?,?,?,?,?,?,?,?,?,?)', rows)
    conn.commit()
    fake_hs = SimpleNamespace(_connect=lambda: conn)
    members = {'INFY': 'Information Technology', 'TATASTEEL': 'Metals & Mining'}
    cards = [
        {'sector': 'Information Technology', 'short': 'IT', 'slug': 'information-technology',
         'fpi': {'latest_cr': 3000, 'sum3_cr': 5000}},
        {'sector': 'Metals & Mining', 'short': 'Metals', 'slug': 'metals-mining',
         'fpi': {'latest_cr': -2000, 'sum3_cr': -4000}},
    ]
    res = desk.mf_sector_flows(members, cards, holdings_mod=fake_hs)
    conn.close()
    assert res['available'] is True and res['matched_amcs'] == 2
    by_s = {r['short']: r for r in res['rows']}
    assert by_s['IT']['tug'] == 'Double Buying' and by_s['IT']['mf_delta_cr'] == 50.0
    assert by_s['Metals']['tug'] == 'Double Exit' and by_s['Metals']['mf_delta_cr'] == -30.0


