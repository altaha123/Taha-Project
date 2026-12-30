"""The 10% Upmove page: a paper test that waits in cash for a market washout. research/SPRING.md.

When 80% or more of the liquid shares are under their own 20-day average, it notes ten shares to
buy at the next open and sell at the close of the 20th session, one basket at a time. It uses the
Quant Desk's price store and universe. A row is only ever written before 09:15 IST on its session.
Never sends an order or an alert.
"""
import datetime as dt
import json

import numpy as np

import market_calendar as market
import quant_desk as desk

VERSION = 'spring-1'
LEVEL, SIZE, HOLD, COST = .20, 10, 20, .49
# research/spring-lab.json and volatility-lab.json, 2022-26 after costs. A test compares them.
STUDY = dict(baskets=20, average=4.2, up=65.0, at_10=30.0, worst=-11.2, nifty500=1.6, crash=-40.2,
             touched=60.3, any_touched=35.0, any_day=.29)
BY_RANGE = ((2.2, 20.1, 15.0), (2.9, 30.1, 23.8), (3.4, 35.8, 29.6), (4.1, 40.8, 35.2), (5.3, 48.1, 44.1))
_cache = {}


def tables(db):
    db.execute('''CREATE TABLE IF NOT EXISTS spring(version TEXT, day TEXT, asof TEXT, saved TEXT,
                  breadth REAL, picks TEXT, result TEXT, PRIMARY KEY(version, day))''')
    db.execute('CREATE TABLE IF NOT EXISTS spring_watch(version TEXT, asof TEXT, seen TEXT, PRIMARY KEY(version, asof))')


def breadth(close, cols):
    """Share of the universe above its own 20-session average."""
    c = desk._fill(close[-60:, cols])[-20:]
    return float((c[-1] > c.mean(axis=0)).mean())


def choose(f, symbols):
    """Ten shares: beta x volatility, among the better half on momentum, trend and nearness to the high."""
    r = desk.pct_rank
    leader = (r(f['mom_12_1']/f['vol_252'])+r(f['mom_6_1']/f['vol_252'])+r(f['near_high'])+r(f['trend_q']))/4
    amp = np.where(leader >= .5, f['beta']*f['vol_60'], -np.inf)
    return [symbols[i] for i in sorted(range(len(symbols)), key=lambda i: (-amp[i], symbols[i]))[:SIZE] if np.isfinite(amp[i])]


def watch(days, symbols, names, a, raw):
    """How close the signal is, and the ten shares that fit the recipe at this close."""
    cols, f = desk.features(*a, raw[-1])
    if not f:
        return None
    at = [symbols[j] for j in cols]
    row = lambda i: dict(symbol=at[i], name=names.get(at[i]) or at[i], close=round(float(raw[-1, cols[i]]), 2),
                         range=round(100*float(f['atr'][i]), 1), year=round(100*float(f['mom_12_1'][i]), 1),
                         high=round(100*float(f['near_high'][i]-1), 1))
    return dict(asof=days[-1], breadth=breadth(a[3], cols), week=breadth(a[3][:-5], cols), rows=[row(at.index(s)) for s in choose(f, at)])


def record(db, days, symbols, names, a, raw, session, now):
    """Keep this close's reading. Before the open, save it for the session, with a basket when the
    market is washed out and none is open."""
    tables(db)
    seen = watch(days, symbols, names, a, raw)
    if not seen:
        return
    day = str(session)
    with db:
        db.execute('INSERT OR REPLACE INTO spring_watch VALUES (?,?,?)', (VERSION, seen['asof'], json.dumps(seen)))
        if now >= dt.datetime.combine(session, dt.time(9, 15), market.IST):
            return
        if db.execute('SELECT 1 FROM spring WHERE version=? AND day=?', (VERSION, day)).fetchone():
            return
        last = db.execute('SELECT MAX(day) FROM spring WHERE version=? AND picks IS NOT NULL', (VERSION,)).fetchone()[0]
        held = db.execute('SELECT COUNT(*) FROM days WHERE n>0 AND day>=? AND day<?', (last, day)).fetchone()[0] if last else HOLD
        picks = json.dumps([r['symbol'] for r in seen['rows']]) if seen['breadth'] <= LEVEL and held >= HOLD else None
        db.execute('INSERT INTO spring(version,day,asof,saved,breadth,picks) VALUES (?,?,?,?,?,?)',
                   (VERSION, day, days[-1], now.isoformat(timespec='seconds'), seen['breadth'], picks))


def grade(db, day, picks, prices):
    """A basket against its opening prices so far, or None before its first close.
    `prices(db, start, end, symbols)` returns the sessions and their split-adjusted bars."""
    ahead = [d for d, in db.execute('SELECT day FROM days WHERE n>0 AND day>=? ORDER BY day LIMIT ?', (day, HOLD))]
    if not ahead:
        return None
    if ahead[0] != day:
        return dict(sessions=0, done=True, void=True, end=None, net=None, index=None, rows=[])
    days, a = prices(db, ahead[0], ahead[-1], picks)
    close, top, rows = desk._fill(a[3])[-1], np.nan_to_num(a[1]).max(axis=0), []
    for j, s in enumerate(picks):
        # No trade, or one price all day, on the first session: it could not be bought and stays cash.
        ok = a[1, 0, j] > a[2, 0, j]
        rows.append(dict(symbol=s, entry=round(float(a[0, 0, j]), 2) if ok else None,
                         net=round(100*float(close[j]/a[0, 0, j]-1)-COST, 2) if ok else None,
                         peak=round(100*float(top[j]/a[0, 0, j]-1), 2) if ok else None))
    start = db.execute('SELECT n500_open FROM days WHERE day=?', (day,)).fetchone()[0]
    end = db.execute('SELECT n500_close FROM days WHERE day=?', (days[-1],)).fetchone()[0]
    return dict(sessions=len(days), done=len(days) == HOLD, void=False, end=days[-1], rows=rows,
                net=round(sum(r['net'] or 0 for r in rows)/max(len(rows), 1), 2),
                index=round(100*(end/start-1), 2) if start and end else None)


def view(db, prices):
    """What the page shows. Finished baskets are graded once and kept."""
    tables(db)
    seen = db.execute('SELECT seen FROM spring_watch WHERE version=? ORDER BY asof DESC LIMIT 1', (VERSION,)).fetchone()
    latest = json.loads(seen[0]) if seen else None
    if latest:
        # "Washed out" is decided on the exact figure, before it is rounded for show.
        latest.update(signal=latest['breadth'] <= LEVEL, breadth=round(100*latest['breadth'], 1), week=round(100*latest['week'], 1))
    mornings, baskets = db.execute('SELECT COUNT(*) FROM spring WHERE version=?', (VERSION,)).fetchone()[0], []
    for day, saved, level, picks, result in db.execute(
            'SELECT day,saved,breadth,picks,result FROM spring WHERE version=? AND picks IS NOT NULL ORDER BY day DESC', (VERSION,)).fetchall():
        got = json.loads(result) if result else grade(db, day, json.loads(picks), prices)
        # A missing index figure is asked for again later, so the grade is not final without it.
        if got and got['done'] and not result and (got['void'] or got['index'] is not None):
            with db:
                db.execute('UPDATE spring SET result=? WHERE version=? AND day=?', (json.dumps(got), VERSION, day))
        baskets.append(dict(day=day, saved=saved, breadth=round(100*level, 1), picks=json.loads(picks), result=got))
    done = [b['result'] for b in baskets if b['result'] and b['result']['done'] and not b['result']['void']]
    peaks = [r['peak'] for d in done for r in d['rows'] if r['peak'] is not None]
    live = dict(baskets=len(done), touched=round(100*float(np.mean([p >= 10 for p in peaks])), 1) if peaks else None,
                average=round(float(np.mean([d['net'] for d in done])), 2) if done else None,
                up=round(100*float(np.mean([d['net'] > 0 for d in done])), 1) if done else None,
                at_10=round(100*float(np.mean([d['net'] >= 10 for d in done])), 1) if done else None)
    return dict(version=VERSION, level=100*LEVEL, hold=HOLD, study=STUDY, by_range=BY_RANGE, mornings=mornings,
                live=live, baskets=baskets, latest=latest, open=bool(baskets and not (baskets[0]['result'] or {}).get('done')))


def feed():
    """Read the store only. The Quant Desk's morning build keeps it up to date."""
    from contextlib import closing
    import quant_desk_feed as store
    with closing(store._db()) as db:
        tables(db)
        key = (db.execute('SELECT MAX(day),COUNT(n500_close) FROM days').fetchone(), db.execute('SELECT COUNT(*) FROM spring').fetchone(),
               db.execute('SELECT MAX(asof) FROM spring_watch').fetchone())
        if _cache.get('key') != key:
            _cache.update(key=key, value=view(db, store._matrix_from))
        return _cache['value']
