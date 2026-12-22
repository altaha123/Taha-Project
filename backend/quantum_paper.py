"""Append-only forward experiment. Public signals only, no brokerage or account data."""
from contextlib import closing
import datetime as dt
import json
import sqlite3
import zlib

import market_calendar as market
import morning
import quantum_model as model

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


def _mature(db,asof):
    # Only revisit still-open horizons. Early sessions can be recovered from
    # the shared daily cache during short outages.
    active=db.execute('''SELECT p.day,t.n FROM runs p JOIN terms t ON t.version=p.version AND t.day=p.day
                        WHERE p.version=? AND t.result IS NULL AND p.day<=? ORDER BY p.day''',
                      (VERSION,asof)).fetchall()
    for day,n in active:
        cursor=dt.date.fromisoformat(day)
        dates=[]
        while str(cursor)<=asof and len(dates)<n:
            if market.trading_day(cursor):
                dates.append(str(cursor))
            cursor+=morning.DAY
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


def record(data,dates,history,session,now):
    morning.ROOT.mkdir(parents=True,exist_ok=True)
    with closing(sqlite3.connect(morning.ROOT/'research.sqlite',timeout=8)) as db, db:
        db.executescript('''
            CREATE TABLE IF NOT EXISTS bars(day TEXT PRIMARY KEY, prices BLOB);
            CREATE TABLE IF NOT EXISTS runs(version TEXT, day TEXT, saved TEXT, snapshot BLOB,
                                           PRIMARY KEY(version,day));
            CREATE TABLE IF NOT EXISTS terms(version TEXT, day TEXT, n INTEGER, result BLOB, finished TEXT, summary BLOB NOT NULL,
                                            PRIMARY KEY(version,day,n));
        ''')
        for d,bars in zip(dates,history):
            if not db.execute('SELECT 1 FROM bars WHERE day=?',(str(d),)).fetchone():
                prices={s:[b.isin,b.open,b.high,b.low,b.close] for s,b in bars.items()}
                db.execute('INSERT OR IGNORE INTO bars VALUES (?,?)',(str(d),pack(prices)))
        _mature(db,str(dates[-1]))
        day=str(session)
        saved=db.execute('SELECT saved FROM runs WHERE day=? AND version=?',(day,VERSION)).fetchone()
        stats=_summary(db)
        if not saved and data['rows'] and now<dt.datetime.combine(session,dt.time(9,15),market.IST):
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
        return dict(saved=saved[0] if saved else None,version=VERSION,stats=stats,
                    days=db.execute('SELECT COUNT(*) FROM runs WHERE version=?',(VERSION,)).fetchone()[0])
