"""Nightly learning: what may be accepted, what is graded, and when the original takes over."""
from contextlib import closing
import copy
import datetime as dt
import json

import pytest
from fastapi.testclient import TestClient

import bhav_archive
import market_calendar as market
import morning
import quant_desk_feed
import quantum
import quantum_learn as learn
import quantum_model as model
import quantum_paper as paper
import research_clock


@pytest.fixture(autouse=True)
def place(tmp_path, monkeypatch):
    monkeypatch.setattr(morning, 'ROOT', tmp_path)
    monkeypatch.setattr(market, 'trading_day', lambda day: day.weekday() < 5)


def pack(through='2026-12-18', shift=0.):
    """The shipped model dressed as a nightly one."""
    p = copy.deepcopy(model.load())
    for m in p['models'].values():
        m['base'] += shift
    return dict(p, through=through, report=dict(finished={str(n): [['2026-12-17', 600], ['2026-12-18', 610]] for n in model.HORIZONS},
                                                inputs={}, sessions=2500, first='2017-01-02'))


NOW = dt.datetime(2026, 12, 21, 8, tzinfo=market.IST)


def history(k=30):
    return [{f'S{i:02d}': morning.Bar(f'INE{i}', f'S{i:02d}', 100, 102+i/10, 98-i/20, 100+(i % 5)/5, 2e6, 2e8) for i in range(k)} for _ in range(21)]


def test_only_a_sound_and_newer_model_is_accepted():
    assert learn.load() is None
    out = learn.accept(pack('2026-12-17'), NOW)
    assert out['accepted'] and out['added']['5'] is None and learn.load()['through'] == '2026-12-17'
    assert learn.accept(pack('2026-12-18'), NOW)['added']['5'] == 610
    for bad in (pack('2026-12-10'), pack('2026-12-30')):
        with pytest.raises(ValueError):
            learn.accept(bad, NOW)

    def broken(change):
        p = pack()
        change(p['models']['10'])
        with pytest.raises((ValueError, KeyError)):
            learn.accept(p, NOW)
    broken(lambda m: m.update(base=float('nan')))
    broken(lambda m: m['trees'][0][0].__setitem__(2, 99))
    broken(lambda m: m['trees'][0][0].__setitem__(0, 40))
    broken(lambda m: m.update(training=5000))
    broken(lambda m: m['mean'].pop())
    broken(lambda m: m.update(p=m['p'][::-1]))
    broken(lambda m: m.pop('edges'))
    assert learn.load()['through'] == '2026-12-18'


def test_a_damaged_file_falls_back_to_the_original():
    learn.accept(pack(), NOW)
    learn._path().write_text('{"keys":')
    assert learn.load() is None
    assert 'learned' not in quantum.forecast(history())['rows'][0]


def test_a_model_far_from_the_original_is_refused():
    session = dt.date(2026, 12, 21)
    paper.record(quantum.forecast(history()), [dt.date(2026, 12, 18)], history()[:1], session, NOW)
    with pytest.raises(ValueError, match='Too far'):
        learn.accept(pack(shift=3), NOW)


def test_both_models_are_saved_and_the_saved_one_is_shown():
    session, dates = dt.date(2026, 12, 21), [dt.date(2026, 12, 18)]
    learn.accept(pack('2026-12-17', .1), NOW)
    first = quantum.forecast(history())
    assert first['rows'][0]['learned'] != first['rows'][0]['levels']
    want, plain = first['rows'][0]['learned'], first['rows'][0]['levels']
    ledger = paper.record(first, dates, history()[:1], session, NOW)
    # A newer model that lands after the morning was saved waits for the next one.
    learn.accept(pack('2026-12-18', .3), NOW)
    again = quantum.forecast(history())
    ledger = paper.record(again, dates, history()[:1], session, NOW)
    learn.apply(again['rows'], ledger)
    row = again['rows'][0]
    assert ledger['learning']['using'] == '2026-12-17' and ledger['learning']['through'] == '2026-12-18'
    # Opt-in referee keeps the original model live until 60 mornings prove t > 2.
    assert row['levels'] == plain and row['original'] == {n: v['p'] for n, v in plain.items()} and 'learned' not in row
    assert 'frozen' not in ledger


def test_a_first_model_shows_at_once_but_does_not_claim_saved_forecasts(monkeypatch):
    session, dates = dt.date(2026, 12, 21), [dt.date(2026, 12, 18)]
    base = quantum.forecast(history())
    ledger = paper.record(base, dates, history()[:1], session, NOW)
    learn.apply(base['rows'], ledger, base['student'])
    monkeypatch.setattr(quantum, '_snapshot', (tuple(dates), base, ledger))
    learn.accept(pack(), NOW)
    now = quantum._snapshot[2]['learning']
    assert now['nights'] == 1 and now['through'] == '2026-12-18' and now['using'] is None
    # The same after a restart, when the forecast is built again with the new model at hand.
    again = quantum.forecast(history())
    ledger = paper.record(again, dates, history()[:1], session, NOW)
    learn.apply(again['rows'], ledger, again['student'])
    assert ledger['learning']['using'] is None and 'original' not in again['rows'][0]


def lesson(db, i, better, n=5):
    side = lambda e: dict(said=30, was=31, count=600, error=e, order=.65, top=-.5)
    day = str(dt.date(2026, 1, 1)+dt.timedelta(days=i))
    db.execute('INSERT INTO lessons VALUES(?,?,?,?)', (day, n, day, json.dumps(dict(original=side(.2), learned=side(.2-better*(1+i % 3))))))


@pytest.mark.parametrize('better,count,active', [(.01, 59, False), (-.01, 60, False), (.01, 60, True)])
def test_the_learned_model_activates_only_on_clear_live_proof(better, count, active):
    learn.accept(pack(), NOW)
    with closing(paper.connect()) as db:
        for i in range(count):
            lesson(db, i, better)
        s = learn.state(db, paper.VERSION, '2026-12-18', dt.date(2026, 12, 21))
    assert s['score']['5']['active'] is active and s['score']['2']['active'] is False
    rows = [dict(symbol='A', levels={n: dict(p=1) for n in s['score']}, learned={n: dict(p=2) for n in s['score']})]
    learn.apply(rows, dict(learning=s, frozen=None))
    assert rows[0]['levels']['5']['p'] == (2 if active else 1) and rows[0]['levels']['2']['p'] == 1


def test_constant_degenerate_model_is_refused():
    session = dt.date(2026, 12, 21)
    paper.record(quantum.forecast(history()), [dt.date(2026, 12, 18)], history()[:1], session, NOW)
    flat = pack()
    for m in flat['models'].values():
        m['trees'] = [[[0, 0.0, 0, 0]]] * 10
        m['x'] = [0.0, 1.0]
        m['p'] = [0.3, 0.3]
    with pytest.raises(ValueError, match='Too far'):
        learn.accept(flat, NOW)


def test_outcomes_become_one_lesson_and_a_missed_morning_is_named():
    learn.accept(pack('2026-12-17', .1), NOW)
    h, session = history(), dt.date(2026, 12, 21)
    paper.record(quantum.forecast(h), [dt.date(2026, 12, 18)], h[:1], session, NOW)
    later = [session, session+morning.DAY]
    for _ in range(2):
        out = paper.record(quantum.forecast(h), later, h[:2], dt.date(2026, 12, 23), NOW.replace(day=23, hour=10))['learning']
    s = out['score']['2']
    assert s['graded'] == s['mornings'] == 1 and out['score']['5']['graded'] == 0
    assert out['missed'] == ['2026-12-22']
    assert out['diary'][0]['items'][0]['count'] == 30


def test_a_fault_in_the_lessons_never_loses_the_morning(monkeypatch):
    def fail(*_):
        raise RuntimeError
    monkeypatch.setattr(learn, 'grade', fail)
    out = paper.record(quantum.forecast(history()), [dt.date(2026, 12, 18)], history()[:1], dt.date(2026, 12, 21), NOW)
    assert out['days'] == 1 and out['learning'] is None


def test_the_clock_runs_before_the_open_one_record_at_a_time(monkeypatch):
    asked, state = [], {'quantum': 'building', 'desk': 'ready'}
    monkeypatch.setattr(quantum, 'feed', lambda payload, warm: asked.append('quantum') or {'status': state['quantum']})
    monkeypatch.setattr(quant_desk_feed, 'feed', lambda warm: asked.append('desk') or {'status': state['desk']})
    for quiet in (NOW.replace(hour=6), NOW.replace(hour=9, minute=15), NOW.replace(day=20)):
        assert research_clock.tick(now=quiet) is None
    assert not asked
    assert research_clock.tick(now=NOW) == 'quantum' and asked == ['quantum']
    state['quantum'] = 'ready'
    assert research_clock.tick(now=NOW) == 'done' and asked == ['quantum', 'quantum', 'desk']


def test_admin_routes(monkeypatch):
    import main
    client = TestClient(main.app)
    monkeypatch.setattr(main, 'ADMIN_KEY', 'secret')
    good = {'X-Admin-Key': 'secret'}
    assert client.post('/admin/quantum/model', json=pack()).status_code == 401
    assert client.get('/admin/bhavcopy/file?day=2026-12-18').status_code == 401
    assert client.post('/admin/quantum/model', content='[1]', headers=good).status_code == 422
    assert client.post('/admin/quantum/model', content='x'*(learn.LIMIT+1), headers=good).status_code == 413
    assert client.post('/admin/quantum/model', json=pack(), headers=good).json()['accepted']
    held = {'bhavcopy/cm/2026/20261218.csv.zip': b'zip', bhav_archive.ABSENT_KEY: b'{"cm":["2026-01-26"]}'}

    class Bucket:
        def get(self, key):
            return held.get(key)
    monkeypatch.setattr(main.backup_job, 'configured', lambda: True)
    monkeypatch.setattr(main.backup_job, 'R2', Bucket)
    ask = lambda day: client.get('/admin/bhavcopy/file', params=dict(day=day), headers=good)
    assert ask('2026-12-18').content == b'zip'
    assert [ask(d).status_code for d in ('2026-01-26', '2017-01-02', 'x')] == [404, 409, 400]


def test_older_years_need_only_the_price_file():
    today = dt.date(2026, 12, 26)
    empty = {k: set() for k in bhav_archive.KINDS}
    days = bhav_archive.todo({k: {} for k in bhav_archive.KINDS}, empty, today)
    assert days[-1] == bhav_archive.PRICES_FROM
    start = bhav_archive.window(today)[0]
    needs = lambda day: bhav_archive._needs(day, {k: {} for k in bhav_archive.KINDS}, empty, start)
    assert needs(dt.date(2018, 1, 2)) == ['cm'] and needs(dt.date(2026, 12, 1)) == ['cm', 'full']
