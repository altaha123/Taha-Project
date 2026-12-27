"""The Quant Desk on made-up prices: no network, no archive."""
from contextlib import closing
import datetime as dt
import json

import numpy as np
import pytest
from fastapi.testclient import TestClient

import market_calendar as market
import morning
import quant_desk as desk
import quant_desk_feed as feed


def prices(n=desk.WINDOW, k=60, seed=1):
    rng = np.random.default_rng(seed)
    c = 100*np.exp(np.cumsum(rng.normal(0, .02, (n, k)), axis=0))
    o = np.vstack([c[:1], c[:-1]])*(1+rng.normal(0, .003, (n, k)))
    h, low = np.maximum(o, c)*1.01, np.minimum(o, c)*.99
    return o, h, low, c, np.full((n, k), 2e8)


def test_scores_use_today_and_the_past_only_and_split_changes_nothing():
    o, h, low, c, v = prices()
    cols, f = desk.features(o, h, low, c, v, c[-1])
    assert len(cols) == 60 and all(np.isfinite(x).all() for x in f.values())
    s = desk.score(f)
    assert all(((s[k] >= 0) & (s[k] <= 1)).all() for k in ('blend', 'up', 'down'))
    # A 1:2 split and a 10:1 consolidation, as NSE prints them.
    raw = [a.copy() for a in (o, h, low, c)]
    for a in raw:
        a[:150, 3] *= 2
        a[:100, 7] /= 10
    split = desk.adjust(*raw)
    np.testing.assert_allclose(split[3], c, rtol=.02)
    again = desk.score(desk.features(*split, v, c[-1])[1])
    np.testing.assert_allclose(again['blend'], s['blend'], atol=.05)


def test_fo_overnight_crash_is_not_erased_as_split():
    o, h, low, c, _ = prices(n=10, k=2, seed=2)
    # Column 0 suffers a real -28% overnight F&O crash (gap = 0.72, not within 3% of standard split ratio)
    for a in (o, h, low, c):
        a[5:, 0] = a[4, 0] * 0.72
    before = c[4, 0]
    desk.adjust(o, h, low, c)
    assert c[4, 0] == pytest.approx(before)
    assert c[5, 0] == pytest.approx(before * 0.72)


def test_single_missing_nifty500_day_does_not_blank_future_curve(store):
    days = [dt.date(2026, 12, d) for d in (14, 15, 16)]
    early = lambda d: dt.datetime.combine(d, dt.time(8), market.IST)
    feed._freeze(store, ranks('ABC'), days[0], early(days[0]))
    put(store, days[0], {'A': ['1', 100, 105, 99, 102], 'B': ['2', 50, 52, 49, 51], 'C': ['3', 10, 11, 9, 10]}, (200., 202.))
    # Day 1 missing Nifty 500 CSV (None, None)
    put(store, days[1], {'A': ['1', 102, 106, 100, 104], 'B': ['2', 51, 53, 50, 52], 'C': ['3', 10, 11, 9, 10]}, (None, None))
    put(store, days[2], {'A': ['1', 104, 108, 102, 106], 'B': ['2', 52, 54, 51, 53], 'C': ['3', 10, 11, 9, 10]}, (204., 210.))
    got = feed.basket(store, days[2])['curve']
    assert got[0][3] == pytest.approx(101.0)
    assert got[1][3] == pytest.approx(101.0)
    assert got[2][3] == pytest.approx(105.0)


def test_thin_new_and_untraded_shares_are_left_out():
    o, h, low, c, v = prices()
    v[:, 0] = 5e7
    for a in (o, h, low, c):
        a[:60, 1] = np.nan
        a[-1, 2] = np.nan
    cols, _ = desk.features(o, h, low, c, v, c[-1])
    assert not {0, 1, 2} & set(cols.tolist()) and len(cols) == 57
    with pytest.raises(ValueError):
        desk.features(o[1:], h[1:], low[1:], c[1:], v[1:], c[-1])


def test_a_holding_stays_until_it_leaves_the_first_places():
    ranked = list('ABCDEFGH')
    assert desk.review([], ranked, 3, 5) == ['A', 'B', 'C']
    assert desk.review(['E', 'F', 'Z'], ranked, 3, 5) == ['E', 'A', 'B']


def test_chances_never_fall_as_the_range_grows():
    pack = desk.model()
    for side in ('up', 'down'):
        assert (np.diff(pack[side]['p']) >= 0).all() and (np.diff(pack[side]['x']) > 0).all()
    assert abs(pack['proof']['risk']['up']['said']-pack['proof']['risk']['up']['happened']) < 2


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(morning, 'ROOT', tmp_path)
    monkeypatch.setattr(desk, 'SIZE', 2)
    monkeypatch.setattr(desk, 'KEEP', 2)
    monkeypatch.setattr(desk, 'REVIEW', 2)
    with closing(feed._db()) as db:
        yield db


def put(db, day, bars, index=(100., 100.)):
    rows = {s: [b[0], *b[1:], 1e9, s] for s, b in bars.items()}
    with db:
        db.execute('INSERT INTO days VALUES (?,?,?,?,?)', (str(day), len(rows), feed._pack(rows), *index))


def ranks(symbols):
    return [dict(symbol=s, up=30., down=20.) for s in symbols]


def test_ranks_are_saved_once_and_only_before_the_open(store):
    session = dt.date(2026, 12, 21)
    at = lambda h, m: dt.datetime.combine(session, dt.time(h, m), market.IST)
    count = lambda: store.execute('SELECT COUNT(*) FROM runs').fetchone()[0]
    feed._freeze(store, ranks('ABC'), session, at(9, 15))
    assert count() == 0
    feed._freeze(store, ranks('ABC'), session, at(9, 14))
    feed._freeze(store, ranks('CBA'), session, at(9, 14))
    assert count() == 1
    assert json.loads(store.execute('SELECT held FROM reviews').fetchone()[0]) == ['A', 'B']


def test_paper_value_matches_a_hand_count(store):
    days = [dt.date(2026, 12, d) for d in (14, 15, 16)]
    early = lambda d: dt.datetime.combine(d, dt.time(8), market.IST)
    feed._freeze(store, ranks('ABC'), days[0], early(days[0]))
    assert feed.basket(store, dt.date(2026, 12, 11))['curve'] == []
    #        isin  open  high  low  close
    put(store, days[0], {'A': ['1', 100, 112, 99, 110], 'B': ['2', 50, 51, 49, 50], 'C': ['3', 10, 11, 9, 10]}, (200., 202.))
    # A is renamed overnight and B splits one into two.
    put(store, days[1], {'A2': ['1', 110, 122, 109, 120], 'B': ['2B', 25, 26, 24, 25], 'C': ['3', 10, 11, 9, 10]}, (202., 204.))
    cost = 1-desk.COST/100
    got = feed.basket(store, days[1])['curve']
    assert got[0] == [str(days[0]), pytest.approx(100*cost*1.05, abs=.002), pytest.approx(100*(1.1+1+1)/3, abs=.002), 101.0]
    assert got[1] == [str(days[1]), pytest.approx(100*cost*1.10, abs=.002), pytest.approx(100*(1.2+1+1)/3, abs=.002), 102.0]
    # Two sessions on, B leaves for C at the open.
    feed._freeze(store, ranks(['A2', 'C', 'B']), days[2], early(days[2]))
    put(store, days[2], {'A2': ['1', 130, 131, 129, 130], 'B': ['2B', 25, 26, 24, 26], 'C': ['3', 10, 12, 9, 11]}, (204., 210.))
    got = feed.basket(store, days[2])
    assert got['reviews'][0]['held'] == ['A2', 'C']
    # The name changed, so the paper record counts A2 as bought afresh: both halves pay.
    start = 100*cost*(1.3+1)/2*cost
    assert got['curve'][2][1] == pytest.approx(start*(1+1.1)/2, abs=.003)
    assert got['curve'][2][3] == pytest.approx(105, abs=.002)
    assert len(got['curve']) == 3


def test_settling_waits_for_the_whole_month(store, monkeypatch):
    monkeypatch.setattr(feed, 'SETTLE', 2)
    days = [dt.date(2026, 12, d) for d in (14, 15)]
    feed._freeze(store, ranks('ABC'), days[0], dt.datetime.combine(days[0], dt.time(8), market.IST))
    put(store, days[0], {'A': ['1', 100, 105, 99, 101], 'B': ['2', 50, 51, 44, 50], 'C': ['3', 10, 10, 10, 10]})
    assert feed.settle(store, days[0])['mornings'] == 0
    put(store, days[1], {'A': ['1', 101, 111, 100, 110], 'B': ['2', 50, 51, 49, 45], 'C': ['3', 10, 20, 9, 20]})
    done = feed.settle(store, days[1])
    # C opened locked at one price, so nobody could have bought it.
    assert done['mornings'] == 1 and done['cases'] == 2
    assert (done['up_was'], done['down_was'], done['average']) == (50, 50, 0)


def test_the_route_is_the_owners(monkeypatch):
    import main
    monkeypatch.setattr(feed, 'feed', lambda: {'status': 'building'})
    client = TestClient(main.app)
    assert client.get('/ideas/quantum/desk').status_code == 401
    monkeypatch.setattr(main, 'ADMIN_KEY', 'secret')
    assert client.get('/ideas/quantum/desk', headers={'X-Admin-Key': 'wrong'}).status_code == 401
    assert client.get('/ideas/quantum/desk', headers={'X-Admin-Key': 'secret'}).json() == {'status': 'building'}
