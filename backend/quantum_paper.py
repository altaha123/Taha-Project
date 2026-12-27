"""Append-only forward experiment. Public signals only, no brokerage or account data."""
from contextlib import closing
import datetime as dt
import json
import sqlite3
import zlib

import logging

import market_calendar as market
import morning
import quantum_learn as learn
import quantum_model as model
import quantum_strategy as strategy

log = logging.getLogger(__name__)
VERSION = 'qr-2026-1'
COST = .49


def pack(obj):
    return zlib.compress(json.dumps(obj, separators=(',',':'), allow_nan=False).encode(), 3)


def unpack(blob):
    return json.loads(zlib.decompress(blob))


def settle(row, path, n):
    """Label a previously saved forecast. A missing session never moves the finish line."""
    prior=row['close']
    for b in path:
        if not b or b[0]!=row['isin'] or abs(b[1]/prior-1)>=.21:
            return None
        prior=b[4]
    if len(path)!=n or path[0][2]==path[0][3]:
        return None
    op=path[0][1]
    peak=100*(max(b[2] for b in path)/op-1)
    low=100*(min(b[3] for b in path)/op-1)
    return dict(open=op,close=prior,hit=peak+1e-8>=model.HORIZONS[n],
                peak=round(peak,2),low=round(low,2),net=round(100*(prior/op-1)-COST,3))


def _window(day, asof, n):
    cursor = dt.date.fromisoformat(day)
    dates = []
    while str(cursor) <= asof and len(dates) < n:
        if market.trading_day(cursor):
            dates.append(str(cursor))
        cursor += morning.DAY
    return dates


def _can_freeze(session, now):
    """Freeze a morning snapshot only on the session morning before 09:15 IST,
    never on the previous evening before nightly jobs complete."""
    return now.date() == session and now < dt.datetime.combine(session, dt.time(9, 15), market.IST)


def _live_mtm(db, plan, dates, n):
    """Mark an open pending book against the latest completed close in bars."""
    if not plan['picks'] or not dates:
        return None
    open_rec = db.execute('SELECT prices FROM bars WHERE day=?', (dates[0],)).fetchone()
    last_rec = db.execute('SELECT prices FROM bars WHERE day=?', (dates[-1],)).fetchone()
    if not open_rec or not last_rec:
        return None
    opens, lasts = unpack(open_rec[0]), unpack(last_rec[0])
    items, total_pnl = [], 0.0
    for item in plan['picks']:
        b0, b1 = opens.get(item['symbol']), lasts.get(item['symbol'])
        if not b0 or not b1 or b0[0] != item['isin'] or b1[0] != item['isin'] or b0[2] == b0[3]:
            items.append(dict(symbol=item['symbol'], entry=None, current=None, net=None, pnl=None, status='Unverified'))
            continue
        entry, cur = float(b0[1]), float(b1[4])
        limit = min(plan['cash'] * item['weight'] / 100, item['turnover_cr'] * 1e4)
        qty = int(limit // entry)
        net = round(100 * (cur / entry - 1) - COST / 2, 2)
        pnl = round(qty * (cur - entry) - qty * entry * COST / 200, 2) if qty else 0.0
        total_pnl += pnl
        floor = entry * (1 - item['stop'] / 100)
        goal = entry * (1.20 if n == 60 else 1.10)
        status = 'Target zone' if cur >= goal else 'Stop zone' if cur <= floor else 'Open'
        items.append(dict(symbol=item['symbol'], entry=round(entry, 2), current=round(cur, 2),
                          net=net, pnl=pnl, status=status))
    return dict(asof=dates[-1], equity=round(plan['cash'] + total_pnl, 2),
                pnl=round(total_pnl, 2), items=items)


def _finish_book(db, plan, dates, n):
    """Settle only from the exact future dates, even after a brief outage."""
    if not plan['picks']:
        return dict(cash=float(plan['cash']), end=dates[-1], trades=[], missing=0)
    paths = [[] for _ in plan['picks']]
    for day in dates:
        record = db.execute('SELECT prices FROM bars WHERE day=?', (day,)).fetchone()
        prices = unpack(record[0]) if record else {}
        for i, item in enumerate(plan['picks']):
            paths[i].append(prices.get(item['symbol']))
    checked = []
    for item, path in zip(plan['picks'], paths):
        # Same missing, locked, ISIN and discontinuity rules as the model labels.
        valid = settle(item, path, n) is not None
        checked.append([b[1:] for b in path] if valid else None)
    nav, trades, missing = strategy.cohort(plan['picks'], checked, n, plan['cash'])
    for t in trades:
        t['finish'] = dates[t['end']]
    return dict(cash=float(nav[-1]), end=dates[-1], trades=trades, missing=missing)


def _books(db, data, session, asof, now):
    """One independent, non-overlapping ₹10 lakh paper portfolio per horizon."""
    daily = data.get('strategy')
    if not daily or daily.get('version') != strategy.VERSION:
        return None
    db.execute('''CREATE TABLE IF NOT EXISTS forward_books(
        version TEXT, n INTEGER, day TEXT, saved TEXT, plan BLOB NOT NULL, result BLOB,
        PRIMARY KEY(version,n,day))''')
    summaries = {}
    for n in strategy.TERMS:
        key = (strategy.VERSION, n)
        cash = strategy.CAPITAL
        history = []
        pending = None
        total = missing = closed = 0
        for day, saved, blob, label in db.execute(
                'SELECT day,saved,plan,result FROM forward_books WHERE version=? AND n=? ORDER BY day',key):
            plan = unpack(blob)
            if label is None:
                # Cash-only pauses settle after 1 session so a single red morning
                # never locks out a 60-session book for three months.
                need = n if plan['picks'] else 1
                dates = _window(day, asof, need)
                if len(dates) == need:
                    label = pack(_finish_book(db, plan, dates, n))
                    db.execute('UPDATE forward_books SET result=? WHERE version=? AND n=? AND day=? AND result IS NULL',
                               (label, *key, day))
                else:
                    mtm = _live_mtm(db, plan, dates, n)
                    pending = dict(day=day, saved=saved, elapsed=len(dates), need=need, mtm=mtm, **plan)
                    break
            actual = unpack(label)
            cash = actual['cash']
            missing += actual['missing']
            closed += 1
            total += len(actual['trades'])
            history.append(dict(day=day, **actual))
        if pending is None and data['rows'] and _can_freeze(session, now):
            by_name = {r['symbol']:r for r in data['rows']}
            picks = []
            for item in daily['plans'][str(n)]['rows']:
                if item['weight'] <= 0:
                    continue
                row = by_name[item['symbol']]
                picks.append(dict(item, isin=row['isin'], close=row['close']))
            plan = dict(cash=cash, picks=picks, market=daily['market'])
            saved = now.isoformat(timespec='seconds')
            db.execute('INSERT OR IGNORE INTO forward_books VALUES(?,?,?,?,?,NULL)',
                       (*key, str(session), saved, pack(plan)))
            pending = dict(day=str(session), saved=saved, elapsed=0, need=(n if picks else 1), mtm=None, **plan)
        summaries[str(n)] = dict(cash=round(cash,2), total=total, missing=missing, closed=closed,
                                 history=history[-12:][::-1], pending=pending)
    return dict(version=strategy.VERSION, plans=summaries)


def _mature(db,asof):
    # Only revisit still-open horizons. Early sessions can be recovered from
    # the shared daily cache during short outages.
    active=db.execute('''SELECT p.day,t.n FROM runs p JOIN terms t ON t.version=p.version AND t.day=p.day
                        WHERE p.version=? AND t.result IS NULL AND p.day<=? ORDER BY p.day''',
                      (VERSION,asof)).fetchall()
    for day,n in active:
        dates=_window(day,asof,n)
        if len(dates)<n:
            continue
        doc=unpack(db.execute('SELECT snapshot FROM runs WHERE version=? AND day=?',(VERSION,day)).fetchone()[0])
        paths={r['symbol']:[] for r in doc['rows']}
        for d in dates:
            record=db.execute('SELECT prices FROM bars WHERE day=?',(d,)).fetchone()
            prices=unpack(record[0]) if record else {}
            for s,v in paths.items():
                v.append(prices.get(s))
        outcomes={r['symbol']:settle(r,paths[r['symbol']],n) for r in doc['rows']}
        db.execute('UPDATE terms SET result=?,finished=?,summary=? WHERE version=? AND day=? AND n=? AND result IS NULL',
                   (pack(outcomes),dates[-1],pack(_metrics(doc['rows'],day,n,outcomes,dates[-1])),VERSION,day,n))


def _empty():
    return dict(verified=0,missing=0,hits=0,net=0.,all_count=0,squared=0.,shadow=0.,
                rows=[],buckets=[[0,0] for _ in range(10)])


def _metrics(rows,day,n,results=None,end=None):
    """Keep compact per-session summaries so reads never replay the full archive."""
    stats=_empty()
    for row in rows:
        sym=row['symbol']
        pred=row['levels'][str(n)]
        actual=results.get(sym) if results else None
        if actual:
            p=pred['p']/100
            bucket=stats['buckets'][min(int(p*10),9)]
            bucket[0]+=int(actual['hit'])
            bucket[1]+=1
            stats['squared']+=(actual['hit']-p)**2
            stats['shadow']+=(actual['hit']-pred['shadow'])**2
            stats['all_count']+=1
        if pred['rank']<=3:
            if actual:
                stats['verified']+=1
                stats['net']+=actual['net']
                stats['hits']+=int(actual['hit'])
            elif results is not None:
                stats['missing']+=1
            stats['rows'].append(dict(symbol=sym,session=day,end=end,p=pred['p'],result=actual))
    return stats


def _summary(db):
    report={str(n):_empty() for n in model.HORIZONS}
    for n,blob in db.execute('SELECT n,summary FROM terms WHERE version=? ORDER BY day',(VERSION,)):
        stats=report[str(n)]
        record=unpack(blob)
        for k in ('verified','missing','hits','net','all_count','squared','shadow'):
            stats[k]+=record[k]
        for bucket,(hits,count) in zip(stats['buckets'],record['buckets']):
            bucket[0]+=hits
            bucket[1]+=count
        stats['rows']=(stats['rows']+record['rows'])[-30:]
    for stats in report.values():
        stats['rows'].reverse()
    return report


def connect():
    morning.ROOT.mkdir(parents=True,exist_ok=True)
    db=sqlite3.connect(morning.ROOT/'research.sqlite',timeout=8)
    db.executescript('''
        CREATE TABLE IF NOT EXISTS bars(day TEXT PRIMARY KEY, prices BLOB);
        CREATE TABLE IF NOT EXISTS runs(version TEXT, day TEXT, saved TEXT, snapshot BLOB,
                                       PRIMARY KEY(version,day));
        CREATE TABLE IF NOT EXISTS terms(version TEXT, day TEXT, n INTEGER, result BLOB, finished TEXT, summary BLOB NOT NULL,
                                        PRIMARY KEY(version,day,n));
    ''')
    return db


def _learning(db,asof,session):
    """The learner's lessons are an extra. A fault there never costs the saved record."""
    db.execute('SAVEPOINT learning')
    try:
        learn.grade(db,VERSION)
        result=dict(learning=learn.state(db,VERSION,asof,session),frozen=learn.frozen(db,VERSION,session))
        db.execute('RELEASE learning')
        return result
    except Exception:
        log.exception('Could not update the lessons')
        db.execute('ROLLBACK TO learning')
        return dict(learning=None,frozen=None)


def lessons(asof,using):
    """The Learned page's figures on their own, for when a new model arrives between daily builds."""
    with closing(connect()) as db, db:
        return dict(learn.state(db,VERSION,str(asof),None),using=using)


def record(data,dates,history,session,now):
    with closing(connect()) as db, db:
        for d,bars in zip(dates,history):
            if not db.execute('SELECT 1 FROM bars WHERE day=?',(str(d),)).fetchone():
                prices={s:[b.isin,b.open,b.high,b.low,b.close] for s,b in bars.items()}
                db.execute('INSERT OR IGNORE INTO bars VALUES (?,?)',(str(d),pack(prices)))
        _mature(db,str(dates[-1]))
        day=str(session)
        saved=db.execute('SELECT saved FROM runs WHERE day=? AND version=?',(day,VERSION)).fetchone()
        stats=_summary(db)
        if not saved and data['rows'] and _can_freeze(session, now):
            rows=[]
            for r in data['rows']:
                levels={}
                for k,v in r['levels'].items():
                    p=v['p']/100
                    hits,count=stats[k]['buckets'][min(int(10*p),9)]
                    levels[k]=dict(v,shadow=round((20*p+hits)/(20+count),6))
                rows.append(dict(r,levels=levels))
            db.execute('INSERT OR IGNORE INTO runs VALUES (?,?,?,?)',
                       (VERSION,day,now.isoformat(timespec='seconds'),pack(dict(data,rows=rows))))
            db.executemany('INSERT OR IGNORE INTO terms(version,day,n,summary) VALUES(?,?,?,?)',
                           [(VERSION,day,n,pack(_metrics(rows,day,n))) for n in model.HORIZONS])
            stats=_summary(db)
            saved=db.execute('SELECT saved FROM runs WHERE day=? AND version=?',(day,VERSION)).fetchone()
        books=_books(db,data,session,str(dates[-1]),now)
        return dict(saved=saved[0] if saved else None,version=VERSION,stats=stats,books=books,**_learning(db,str(dates[-1]),session),
                    days=db.execute('SELECT COUNT(*) FROM runs WHERE version=?',(VERSION,)).fetchone()[0])
