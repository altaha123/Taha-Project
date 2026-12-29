"""The Spring paper test on made-up prices: no network, no archive."""
from contextlib import closing
import datetime as dt
import json
from pathlib import Path

import numpy as np
import pytest

import market_calendar as market
import morning
import quant_desk as desk
import quant_desk_feed as feed
import spring

SESSION = dt.date(2026, 12, 21)


def at(day, h=8, m=0):
    return dt.datetime.combine(day, dt.time(h, m), market.IST)


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(morning, 'ROOT', tmp_path)
    monkeypatch.setattr(spring, '_cache', {})
    with closing(feed._db()) as db:
        spring.tables(db)
        yield db


def prices(fall, k=60, seed=1):
    """`fall` is the part of the shares pushed under their 20-day average at the end."""
    rng = np.random.default_rng(seed)
    c = 100*np.exp(np.cumsum(rng.normal(.001, .012, (desk.WINDOW, k)), axis=0))
    n = int(fall*k)
    c[-1, :n], c[-1, n:] = c[-21:-1, :n].mean(axis=0)*.9, c[-21:-1, n:].mean(axis=0)*1.05
    o = np.vstack([c[:1], c[:-1]])
    return np.stack([o, np.maximum(o, c)*1.01, np.minimum(o, c)*.99, c, np.full_like(c, 2e8)])


def record(db, a, session=SESSION, now=None):
    spring.record(db, ['2026-12-18'], [f'S{i:02}' for i in range(a.shape[2])], a, a[3], session, now or at(session))


def rows(db):
    return db.execute('SELECT day,breadth,picks FROM spring ORDER BY day').fetchall()


def put(db, day, bars, index=(100., 100.)):
    sheet = {s: [b[0], *b[1:], 1e9, s] for s, b in bars.items()}
    with db:
        db.execute('INSERT INTO days VALUES (?,?,?,?,?)', (str(day), len(sheet), feed._pack(sheet), *index))


def test_it_waits_until_the_market_is_washed_out(store):
    record(store, prices(.70))
    (_, level, picks), = rows(store)
    assert level == pytest.approx(.30) and picks is None


def test_a_washout_saves_ten_shares_once_and_only_before_the_open(store):
    a = prices(.80)
    record(store, a, now=at(SESSION, 9, 15))
    assert rows(store) == []
    record(store, a, now=at(SESSION, 9, 14))
    record(store, prices(.90, seed=2), now=at(SESSION, 9, 14))
    (_, level, picks), = rows(store)
    assert level == pytest.approx(.20) and len(set(json.loads(picks))) == 10


def test_no_second_basket_until_twenty_sessions_have_closed(store):
    a = prices(.90)
    record(store, a)
    days = [SESSION+dt.timedelta(days=i) for i in range(21)]
    for d in days[:19]:
        put(store, d, {'A': ['1', 1, 2, 1, 1]})
    record(store, a, days[19])
    assert rows(store)[-1][2] is None
    put(store, days[19], {'A': ['1', 1, 2, 1, 1]})
    record(store, a, days[20])
    assert rows(store)[-1][2] is not None


def test_only_the_stronger_half_can_be_chosen():
    n = 40
    up = np.linspace(.01, 1, n)
    f = dict(mom_12_1=up, mom_6_1=up, near_high=up, trend_q=up, vol_252=np.ones(n), beta=up[::-1].copy(), vol_60=np.ones(n))
    names = [f'S{i:02}' for i in range(n)]
    # The weakest shares have the highest beta; the choice starts at the middle instead.
    assert spring.choose(f, names) == names[20:30] or spring.choose(f, names) == names[19:29]


def basket(db, picks):
    with db:
        db.execute('INSERT INTO spring VALUES (?,?,?,?,?,?,NULL)', (spring.VERSION, str(SESSION), 'x', at(SESSION).isoformat(), .15, json.dumps(picks)))


def test_the_grade_matches_a_hand_count_with_a_split_and_a_locked_share(store, monkeypatch):
    monkeypatch.setattr(spring, 'HOLD', 2)
    basket(store, ['A', 'B', 'C', 'D'])
    assert spring.feed()['baskets'][0]['result'] is None and spring.feed()['open']
    put(store, SESSION, {'A': ['1', 100, 112, 99, 110], 'B': ['2', 50, 51, 49, 50], 'C': ['3', 10, 10, 10, 10]}, (200., 202.))
    got = spring.feed()
    assert got['open'] and got['live']['baskets'] == 0 and got['baskets'][0]['result']['sessions'] == 1
    # B splits one into two overnight. C was locked at one price and D never traded: both stay cash.
    put(store, SESSION+dt.timedelta(days=1), {'A': ['1', 110, 125, 109, 120], 'B': ['2B', 25, 26, 24, 24], 'C': ['3', 11, 12, 11, 12]}, (202., 210.))
    got = spring.feed()
    r = got['baskets'][0]['result']
    assert [x['net'] for x in r['rows']] == [pytest.approx(19.51), pytest.approx(-4.49), None, None]
    assert r['net'] == pytest.approx((19.51-4.49)/4, abs=.01) and r['index'] == 5.0 and r['done'] and not got['open']
    assert got['live'] == dict(baskets=1, average=r['net'], up=100.0, at_10=0.0)
    assert json.loads(store.execute('SELECT result FROM spring').fetchone()[0]) == r


def test_a_basket_whose_first_session_never_traded_is_not_counted(store, monkeypatch):
    monkeypatch.setattr(spring, 'HOLD', 2)
    basket(store, ['A'])
    put(store, SESSION+dt.timedelta(days=1), {'A': ['1', 1, 2, 1, 1]})
    got = spring.feed()
    assert got['baskets'][0]['result']['void'] and got['live']['baskets'] == 0 and not got['open']


def test_the_page_quotes_the_published_study():
    study = json.loads((Path(__file__).parents[2]/'research'/'spring-lab.json').read_text())
    late, early = study['holdout'], study['dev'][study['chosen']]
    assert spring.STUDY == dict({k: late[k] for k in ('baskets', 'average', 'up', 'at_10', 'worst', 'nifty500')}, crash=early['worst'])
    assert study['verdict'] == dict(minimum=False, average=False, edge=True)


def test_a_spring_fault_never_stops_the_desk(store, monkeypatch):
    monkeypatch.setattr(feed, 'fill', lambda *a: None)
    monkeypatch.setattr(feed, 'rank', lambda *a: [])
    monkeypatch.setattr(feed, '_freeze', lambda *a: None)
    assert feed.build(SESSION, SESSION, at(SESSION))['rows'] == []
