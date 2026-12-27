"""The filing reader, the event ledger and the daily learning behind Quantum Research."""
import datetime as dt
import json

import numpy as np
import pytest

import market_calendar as market
import morning
import quantum
import quantum_events as q
import quantum_news as news
import quantum_paper as paper


@pytest.mark.parametrize('subject,text,want', [
    ('Bagging/Receiving of orders/contracts', 'Skipper Limited has informed the Exchange regarding order of Rs 1520 Cr', ('order',)),
    ('Updates', 'IRB has now received Letter of Award from NHAI for the project', ('order',)),
    ('Updates', 'The Hon\'ble High Court passed an order dated 3 May in favour of the company', ()),
    ('Financial Result Updates', 'submitted the financial results for the period ended March 31', ('results',)),
    ('Press Release', 'press release titled "Lupin receives US FDA approval for generic tablets"', ('approval',)),
    ('Press Release', 'press release titled "A new logo"', ('press',)),
    ('Disclosure under SEBI Takeover Regulations', 'Substantial Acquisition of Shares', ('stake',)),
    ('Clarification', 'The Exchange has sought clarification on the news item', ('query',)),
    ('Analysts/Institutional Investor Meet/Con. Call Updates', 'Transcript of the call on financial results', ('call',)),
    ('Awarding of order(s)/contract(s)', 'about Awarding of order(s)', ()),
    ('Monitoring Agency Report', 'in relation to preferential issue', ()),
    ('Trading Window', 'closure of trading window', ()),
    ('Outcome of Board Meeting', 'Outcome of Board Meeting held on May 20', ('board',)),
])
def test_kinds(subject, text, want):
    assert q.kinds(subject, text) == want


def test_a_filing_after_the_close_belongs_to_the_next_session():
    days = [dt.date(2026, 12, 23), dt.date(2026, 12, 24)]
    rows = [dict(symbol='A', desc='Press Release', attchmntText='press release', an_dt=f'{d}-Dec-2026 {t}')
            for d, t in ((23, '15:29:00'), (23, '15:31:00'), (24, '15:30:00'), (24, '15:30:01'))]
    got = news.read(rows, *days)['A']['filings']
    assert [f['at'][8:16] for f in got] == ['23T15:31', '24T15:30']


def test_outcome_undoes_a_split_and_keeps_a_fall():
    bar = lambda o, c, isin='I': [isin, o, max(o, c)+1, min(o, c)-1, c]
    assert news.outcome([bar(100, 100), bar(50, 55, 'J')]) == pytest.approx(10)
    assert news.outcome([bar(100, 100), bar(82, 60)]) == pytest.approx(-40)
    assert news.outcome([bar(100, 110), None]) == pytest.approx(10)
    assert news.outcome([None, bar(1, 1)]) is None
    assert news.outcome([['I', 5, 5, 5, 5]]) is None


def _history(days, shares=150, seed=3):
    rng = np.random.default_rng(seed)
    price, out = np.full(shares, 200.), []
    for _ in days:
        op = price*(1+rng.normal(0, .003, shares))
        price = op*(1+rng.normal(0, .01, shares))
        out.append({f'S{i:03}': morning.Bar(f'INE{i:03}', f'Share {i}', op[i], max(op[i], price[i])*1.004,
                                            min(op[i], price[i])*.996, price[i], 1e6, 3e8) for i in range(shares)})
    return out


@pytest.fixture
def desk(tmp_path, monkeypatch):
    monkeypatch.setattr(morning, 'ROOT', tmp_path)
    monkeypatch.setattr(market, 'trading_day', lambda day: day.weekday() < 5)
    size = q.design('ridge', np.zeros((1, len(q.COLUMNS)))).shape[1]
    empty = dict(n=0, xx=np.zeros((size, size)).tolist(), xy=np.zeros(size).tolist())
    pack = dict(version=q.VERSION, method='ridge', term=5, through='2026-01-01', sums={str(n): empty for n in q.TERMS},
                record={}, kinds={k: {f'all {n}': [0, None] for n in q.TERMS} for k in q.KINDS})
    monkeypatch.setattr(news, 'base', lambda: pack)
    return pack


def test_saves_every_event_freezes_in_the_morning_and_learns_from_the_result(desk):
    days = [d for i in range(60) if (d := dt.date(2026, 9, 1)+dt.timedelta(days=i)).weekday() < 5][:30]
    history = _history(days)
    asof, session = days[20], days[21]
    order = [dict(symbol=f'S{i:03}', desc='Bagging/Receiving of orders/contracts', attchmntText='order received',
                  an_dt=asof.strftime('%d-%b-%Y 11:00:00')) for i in range(30)]
    asked = []

    def fetch(a, b):
        asked.append((a, b))
        return order
    evening = dt.datetime.combine(asof, dt.time(19), market.IST)
    morning_ = dt.datetime.combine(session, dt.time(8), market.IST)
    first = news.daily(history[:21], days[:21], session, evening, fetch)
    assert first['events'] == 30 and first['live']['mornings'] == 0
    desk['sums']['5']['xy'][0] = 5.0; desk['sums']['5']['xx'][0][0] = 1.0        # expects +5% of everything
    again = news.daily(history[:21], days[:21], session, morning_, fetch)
    assert asked == [(days[19], asof)]                                          # the saved day is not asked for twice
    assert again['live']['mornings'] == 1 and len(again['five']) == 5 and again['learned']['5'] == 0
    with paper.connect() as db:
        for d, bars in zip(days, history):
            db.execute('INSERT INTO bars VALUES(?,?)', (str(d), paper.pack({s: [b.isin, b.open, b.high, b.low, b.close] for s, b in bars.items()})))
    later = news.daily(history[5:26], days[5:26], days[26], dt.datetime.combine(days[25], dt.time(20), market.IST), lambda a, b: [])
    assert later['learned'] == {'5': 30, '20': 0, '60': 0}
    assert later['live']['finished'] == 5
    pick = later['live']['rows'][0]
    path = [history[i][pick['symbol']] for i in range(21, 26)]
    assert pick['net'] == pytest.approx(100*(path[-1].close/path[0].open-1)-.49, abs=.011)


def test_a_failed_read_is_never_recorded_as_a_quiet_day(desk):
    days = [d for i in range(40) if (d := dt.date(2026, 9, 1)+dt.timedelta(days=i)).weekday() < 5][:21]

    def fail(a, b):
        raise ValueError('refused')
    now = dt.datetime.combine(days[20]+dt.timedelta(days=1), dt.time(8), market.IST)
    got = news.daily(_history(days), days, now.date(), now, fail)
    assert got['status'] == 'unavailable' and got['days'] == 0 and got['live']['mornings'] == 0


def test_an_evening_build_is_repeated_before_the_open(monkeypatch):
    """Same dates, but only a build on the session's morning may record the forecast."""
    monkeypatch.setattr(market, 'trading_day', lambda day: day.weekday() < 5)
    started = []

    class Thread:
        def __init__(self, **k): pass
        def start(self): started.append(1)
    monkeypatch.setattr(quantum.threading, 'Thread', Thread)
    session = dt.date(2026, 12, 15)
    evening, early = (dt.datetime.combine(d, t, market.IST) for d, t in ((dt.date(2026, 12, 14), dt.time(20)), (session, dt.time(7))))
    monkeypatch.setattr(quantum, '_retry', 0)
    for built, want in ((evening, 'building'), (None, 'building'), (early, 'ready')):
        started.clear()
        monkeypatch.setattr(quantum, '_running', False)
        monkeypatch.setattr(quantum, '_snapshot', (tuple(morning.sessions(session)), {}, None, built))
        monkeypatch.setattr(market, 'now', lambda: early)
        assert quantum.feed(warm=True)['status'] == want
        assert bool(started) == (want == 'building')


def test_a_share_that_fell_on_its_results_is_warned_about_not_listed():
    assert q.warns(['results'], -.75) and q.warns(['press', 'board'], -2)
    assert not q.warns(['results'], -.5) and not q.warns(['press'], -2)


def test_a_warning_stays_for_five_sessions(desk):
    days = [d for i in range(60) if (d := dt.date(2026, 9, 1)+dt.timedelta(days=i)).weekday() < 5][:30]
    history = _history(days)
    b = history[20]['S001']
    history[20]['S001'] = b._replace(close=b.open*.93, low=b.open*.92)
    row = dict(symbol='S001', desc='Financial Result Updates', attchmntText='financial results', an_dt=days[20].strftime('%d-%b-%Y 11:00:00'))
    seen = []
    for t in range(20, 27):
        now = dt.datetime.combine(days[t], dt.time(20), market.IST)
        got = news.daily(history[t-20:t+1], days[t-20:t+1], days[t+1], now, lambda a, b: [row])
        seen.append([(r['symbol'], r['fell']) for r in got['warned']])
        assert 'S001' not in [r['symbol'] for r in got['five']] or not got['warned']
    assert seen == [[('S001', str(days[20]))]]*5+[[]]*2


def test_published_sums_match_the_code():
    pack = news.base()
    width = q.design(pack['method'], np.zeros((1, len(q.COLUMNS)))).shape[1]
    assert all(np.array(s['xx']).shape == (width, width) and len(s['xy']) == width for s in pack['sums'].values())
    assert json.loads((news.BASE.parent.parent/'research'/'quantum-events.json').read_text())['edge'] == pack['record']['edge']


def test_the_five_are_called_proven_only_after_enough_live_mornings():
    assert news._t([1., 1.2, .8, 1.1] * 60, 5) > 2 > abs(news._t([1., -1.] * 60, 5))
    assert news.PROOF >= 4 * max(q.TERMS)
