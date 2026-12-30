"""The Quant Desk, live: its own price store, frozen daily ranks and a paper basket.

One small file on the data volume (morning_cache/desk.sqlite) holds about 300 sessions of NSE
prices, each morning's ranks as they stood before the open, and each review of the basket. The
paper value is always recomputed from the reviews and the prices, so nothing can drift. A rank
is only ever written before 09:15 IST on its session: a late start leaves a gap, never a backdate.
"""
from contextlib import closing
import csv
import datetime as dt
import io
import json
import logging
import sqlite3
import threading
import time
import zlib

import numpy as np

import backup
import beta_feed
import bhav_archive
import market_calendar as market
import morning
import quant_desk as desk
import spring

log = logging.getLogger(__name__)
_lock = threading.Lock()
_running = False
_snapshot = None
_retry = 0
_progress = None
SETTLE = 21
SPARE = 40                  # sessions kept beyond the window, for the basket and the settled months


def _db():
    morning.ROOT.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(morning.ROOT/'desk.sqlite', timeout=15)
    db.executescript('''
        CREATE TABLE IF NOT EXISTS days(day TEXT PRIMARY KEY, n INTEGER, bars BLOB, n500_open REAL, n500_close REAL);
        CREATE TABLE IF NOT EXISTS runs(version TEXT, day TEXT, saved TEXT, ranks BLOB, settled TEXT,
                                       PRIMARY KEY(version, day));
        CREATE TABLE IF NOT EXISTS reviews(version TEXT, day TEXT, saved TEXT, held TEXT, everyone BLOB, moved REAL,
                                          PRIMARY KEY(version, day));
    ''')
    return db


def _pack(obj):
    return zlib.compress(json.dumps(obj, separators=(',', ':'), allow_nan=False).encode(), 6)


def _unpack(blob):
    return json.loads(zlib.decompress(blob))


def _index(http, day):
    """Nifty 500 open and close, or blanks. A missing index never stops a rank."""
    try:
        r = http.get(f'{bhav_archive.HOSTS[0]}/content/indices/ind_close_all_{day:%d%m%Y}.csv', timeout=30)
        for row in csv.DictReader(io.StringIO(r.content.decode('utf-8-sig'))):
            if row['Index Name'].strip().upper() == 'NIFTY 500':
                return float(row['Open Index Value']), float(row['Closing Index Value'])
    except Exception:
        log.warning('Nifty 500 unavailable for %s', day)
    return None, None


def _download(day, client, http):
    """One session's bars, or None when NSE published no file (a holiday)."""
    body = None
    if client:
        try:
            body = client.get(bhav_archive.key('cm', day))
        except Exception:
            log.warning('Archive miss for %s, asking NSE', day)
    if not body:
        state, body, _ = bhav_archive.fetch(http, 'cm', day)
        if state == 'absent':
            return None
        if state != 'ok':
            raise ValueError(f'NSE file unavailable for {day}')
    return morning.read_day(day, body)


def fill(db, last):
    """Bring the store up to `last`. Saves each session, so a restart carries on where it stopped."""
    global _progress
    want = desk.WINDOW+SPARE
    held = dict(db.execute('SELECT day,n FROM days'))
    client = backup.R2() if backup.configured() else None
    http = bhav_archive._session()
    day, sessions = last, 0
    try:
        while sessions < want:
            if (last-day).days > 2*want:
                raise ValueError('Too few NSE sessions found')
            key = str(day)
            if day.weekday() < 5 and key not in held:
                bars = _download(day, client, http)
                if bars is None and (day == last or (dt.date.today()-day).days <= bhav_archive.SETTLE_DAYS):
                    raise ValueError(f'NSE file for {day} is not out')
                index = _index(http, day) if bars and (last-day).days <= 2*SPARE else (None, None)
                rows = {s: [b.isin, b.open, b.high, b.low, b.close, b.value, b.name] for s, b in (bars or {}).items()}
                with db:
                    db.execute('INSERT OR IGNORE INTO days VALUES (?,?,?,?,?)', (key, len(rows), _pack(rows), *index))
                held[key] = len(rows)
            sessions += bool(held.get(key))
            _progress = [sessions, want]
            day -= morning.DAY
    finally:
        http.close()
    first = db.execute('SELECT MIN(day) FROM reviews').fetchone()[0]
    with db:
        db.execute('DELETE FROM days WHERE day<? AND day<?', (str(day), first or '9999'))
    # An index file that failed on the day is asked for again while it matters.
    blank = db.execute('SELECT day FROM days WHERE n>0 AND n500_close IS NULL AND day>=? ORDER BY day DESC LIMIT 5',
                       (first or '9999',)).fetchall()
    if blank:
        http = bhav_archive._session()
        try:
            for (key,) in blank:
                with db:
                    db.execute('UPDATE days SET n500_open=?,n500_close=? WHERE day=?', (*_index(http, dt.date.fromisoformat(key)), key))
        finally:
            http.close()


def matrix(db, last, count=None, since=None):
    """Prices by session and company, splits removed. A company is followed back through a new
    symbol by its ISIN and through a new ISIN by its symbol."""
    if since:
        found = db.execute('SELECT day,bars FROM days WHERE n>0 AND day>=? AND day<=? ORDER BY day DESC', (since, str(last)))
    else:
        found = db.execute('SELECT day,bars FROM days WHERE n>0 AND day<=? ORDER BY day DESC LIMIT ?', (str(last), count))
    days, sheets, symbols, names = [], [], None, None
    for day, blob in found:
        bars = _unpack(blob)
        if symbols is None:
            symbols = sorted(bars)
            names = {s: bars[s][6] for s in symbols}
            at = list(symbols)
            isin = [bars[s][0] for s in symbols]
        by_isin = {b[0]: s for s, b in bars.items()}
        sheet = np.full((len(symbols), 5), np.nan)
        for j, s in enumerate(at):
            if s not in bars:
                s = by_isin.get(isin[j])
            if s is None:
                continue
            b = bars[s]
            at[j], isin[j] = s, b[0]
            sheet[j] = b[1:6]
        days.append(day)
        sheets.append(sheet)
    if not sheets:
        raise ValueError('No stored sessions')
    a = np.array(sheets[::-1]).transpose(2, 0, 1)
    raw = a[3].copy()
    desk.adjust(*a[:4])
    return days[::-1], symbols, names, a, raw


def rank(db, last):
    days, symbols, names, a, raw = matrix(db, last, desk.WINDOW)
    if days[-1] != str(last) or len(days) != desk.WINDOW:
        raise ValueError('Price store incomplete')
    cols, f = desk.features(*a, raw[-1])
    if not f:
        raise ValueError('Too few eligible shares')
    s = desk.score(f)
    syms = [symbols[j] for j in cols]
    rows = []
    for place, i in enumerate(desk.order(s['blend'], syms), 1):
        rows.append(dict(
            symbol=syms[i], name=names[syms[i]], close=round(float(raw[-1, cols[i]]), 2), rank=place,
            up=round(100*float(s['up'][i]), 1), down=round(100*float(s['down'][i]), 1),
            momentum=round(100*float(s['rule'][i])), linear=round(100*float(s['line'][i])), trees=round(100*float(s['tree'][i])),
            year=round(100*float(f['mom_12_1'][i]), 1), month=round(100*float(f['ret_21'][i]), 1),
            high=round(100*float(f['near_high'][i]-1), 1), range=round(100*float(f['atr'][i]), 2)))
    return rows


def _freeze(db, rows, session, now):
    """Save this session's ranks, and review the basket when it is due. Before the open only."""
    version, day = desk.model()['version'], str(session)
    if now >= dt.datetime.combine(session, dt.time(9, 15), market.IST):
        return
    if db.execute('SELECT 1 FROM runs WHERE version=? AND day=?', (version, day)).fetchone():
        return
    saved = now.isoformat(timespec='seconds')
    ranks = [[r['symbol'], r['up'], r['down']] for r in rows]
    with db:
        db.execute('INSERT INTO runs(version,day,saved,ranks) VALUES (?,?,?,?)', (version, day, saved, _pack(ranks)))
        past = db.execute('SELECT day,held FROM reviews WHERE version=? ORDER BY day DESC LIMIT 1', (version,)).fetchone()
        if past:
            gone = db.execute('SELECT COUNT(*) FROM days WHERE n>0 AND day>=? AND day<?', (past[0], day)).fetchone()[0]
            if gone < desk.REVIEW:
                return
        before = json.loads(past[1]) if past else []
        held = desk.review(before, [r['symbol'] for r in rows], desk.SIZE, desk.KEEP)
        moved = 1-len(set(held) & set(before))/desk.SIZE
        db.execute('INSERT INTO reviews VALUES (?,?,?,?,?,?)',
                   (version, day, saved, json.dumps(held), _pack([r['symbol'] for r in rows]), moved))


def _growth(symbols, a, wanted):
    """Mean value of an equal stake in each share from the first session's open: one figure a close.
    A share with no trade that day could not be bought and stays as cash, as in the study."""
    at = {s: j for j, s in enumerate(symbols)}
    lines = []
    for s in wanted:
        j = at.get(s)
        locked = j is None or not a[1, 0, j] > a[2, 0, j]
        lines.append(np.ones(a.shape[1]) if locked else desk._fill(a[3][:, j:j+1])[:, 0]/a[0, 0, j])
    return np.mean(lines, axis=0)


def _matrix_from(db, start, last, wanted):
    """Prices from a review on, by the symbols of that day: a rename or a delisting cannot lose a holding."""
    found = db.execute('SELECT day,bars FROM days WHERE n>0 AND day>=? AND day<=? ORDER BY day', (start, last)).fetchall()
    sheets, days = [], []
    at, isin = list(wanted), [None]*len(wanted)
    for day, blob in found:
        bars = _unpack(blob)
        by_isin = {b[0]: s for s, b in bars.items()}
        sheet = np.full((len(wanted), 5), np.nan)
        for j, s in enumerate(at):
            if s not in bars:
                s = by_isin.get(isin[j])
            if s:
                at[j], isin[j] = s, bars[s][0]
                sheet[j] = bars[s][1:6]
        sheets.append(sheet)
        days.append(day)
    if not sheets:
        return [], None
    a = np.array(sheets).transpose(2, 0, 1)
    desk.adjust(*a[:4])
    return days, a


def basket(db, last):
    """The paper basket, the average eligible share and the Nifty 500, from the first review."""
    version = desk.model()['version']
    reviews = db.execute('SELECT day,held,everyone,moved FROM reviews WHERE version=? ORDER BY day', (version,)).fetchall()
    curve, mine, avg, idx = [], 100., 100., 100.
    index = {d: (o, c) for d, o, c in db.execute('SELECT day,n500_open,n500_close FROM days WHERE n>0')}
    log_rows, whole = [], True
    for k, (day, held, everyone, moved) in enumerate(reviews):
        held, everyone = json.loads(held), _unpack(everyone)
        # Up to and including the next review's morning: the old basket is sold at that open.
        nxt = reviews[k+1][0] if k+1 < len(reviews) else None
        days, a = _matrix_from(db, day, nxt or str(last), everyone)
        log_rows.append(dict(day=day, held=held, replaced=round(100*moved)))
        if not days:
            break
        g, m = _growth(everyone, a, held), _growth(everyone, a, everyone)
        if nxt and days[-1] == nxt:
            for line, wanted in ((g, held), (m, everyone)):
                at = [everyone.index(s) for s in wanted]
                close = desk._fill(a[3])
                now = np.where(np.isfinite(a[0, -1, at]), a[0, -1, at], close[-1, at])
                ok = a[1, 0, at] > a[2, 0, at]
                line[-1] = np.mean(np.where(ok, now/a[0, 0, at], 1))
        mine *= 1-moved*desk.COST/100
        start = index.get(day, (None, None))[0]
        last_idx_val = start
        period_ok = bool(start)
        for i, d in enumerate(days):
            end = nxt and d == nxt
            o, c = index.get(d, (None, None))
            value = (o if end else c)
            if value:
                last_idx_val = value
            if not end:
                idx_val = round(idx * last_idx_val / start, 3) if (whole and period_ok and last_idx_val) else None
                curve.append([d, round(mine*g[i], 3), round(avg*m[i], 3), idx_val])
        mine, avg = mine*g[-1], avg*m[-1]
        if whole and period_ok and last_idx_val:
            idx *= last_idx_val / start
        elif not period_ok:
            whole = False
    return dict(curve=curve, reviews=log_rows[::-1])


def settle(db, last):
    """What happened in the 21 sessions after each frozen morning, once they have passed."""
    version = desk.model()['version']
    for day, blob in db.execute('SELECT day,ranks FROM runs WHERE version=? AND settled IS NULL ORDER BY day', (version,)).fetchall():
        ahead = [d for d, in db.execute('SELECT day FROM days WHERE n>0 AND day>=? AND day<=? ORDER BY day LIMIT ?', (day, str(last), SETTLE))]
        if len(ahead) < SETTLE:
            break
        ranks = _unpack(blob)
        _, a = _matrix_from(db, day, ahead[-1], [r[0] for r in ranks])
        o, h, low = a[0, 0], np.nanmax(np.nan_to_num(a[1]), axis=0), np.nanmin(np.nan_to_num(a[2], nan=np.inf), axis=0)
        ok = np.isfinite(o) & (a[1, 0] > a[2, 0])
        if not ok.any() or ahead[0] != day:
            done = dict(n=0)
        else:
            end = desk._fill(a[3])[-1]/o-1
            said = np.array([r[1:] for r in ranks])
            top = ok & (np.arange(len(ranks)) < desk.SIZE)
            done = dict(n=int(ok.sum()), up_said=float(said[ok, 0].mean()), up_was=100*float((h >= 1.1*o)[ok].mean()),
                        down_said=float(said[ok, 1].mean()), down_was=100*float((low <= .9*o)[ok].mean()),
                        top=100*float(end[top].mean()) if top.any() else None, average=100*float(end[ok].mean()))
        with db:
            db.execute('UPDATE runs SET settled=? WHERE version=? AND day=?', (json.dumps(done), version, day))
    done = [dict(json.loads(s), day=d) for d, s in db.execute(
        'SELECT day,settled FROM runs WHERE version=? AND settled IS NOT NULL ORDER BY day', (version,))]
    done = [d for d in done if d['n']]
    mean = lambda k: round(float(np.mean([d[k] for d in done if d[k] is not None])), 2) if done else None
    return dict(mornings=len(done), cases=sum(d['n'] for d in done),
                **{k: mean(k) for k in ('up_said', 'up_was', 'down_said', 'down_was', 'top', 'average')})


def build(last, session, now):
    with closing(_db()) as db:
        fill(db, last)
        rows = rank(db, last)
        _freeze(db, rows, session, now)
        try:
            days, symbols, names, a, raw = matrix(db, last, desk.WINDOW)
            spring.record(db, days, symbols, names, a, raw, session, now)
        except Exception:
            log.exception('Spring could not be recorded for %s', session)
        version = desk.model()['version']
        saved = db.execute('SELECT saved FROM runs WHERE version=? AND day=?', (version, str(session))).fetchone()
        frozen = db.execute('SELECT COUNT(*) FROM runs WHERE version=?', (version,)).fetchone()[0]
        paper = basket(db, last)
        held = set(paper['reviews'][0]['held']) if paper['reviews'] else set()
        for r in rows:
            r['held'] = r['symbol'] in held
        return dict(rows=rows, paper=paper, settled=settle(db, last), saved=saved[0] if saved else None, frozen=frozen)


def _worker(last, session):
    global _running, _snapshot, _retry
    try:
        result = build(last, session, market.now())
        with _lock:
            _snapshot = (str(last), str(session)), result
            _retry = 0
    except Exception:
        log.exception('Quant Desk unavailable for %s', session)
        with _lock:
            _retry = time.monotonic()+120
    finally:
        with _lock:
            _running = False


def feed(warm=False):
    """Never waits for NSE. The first build reads about 310 daily files and takes some minutes."""
    global _running
    pack = desk.model()
    session = beta_feed.reference_session(market.now())
    last = morning.sessions(session)[-1]
    info = dict(asof=str(last), session=str(session), version=pack['version'], through=pack['through'],
                rule=pack['rule'], proof=pack['proof'])
    with _lock:
        ready = _snapshot[1] if _snapshot and _snapshot[0] == (str(last), str(session)) else None
        if not ready and not _running:
            if time.monotonic() < _retry:
                return dict(info, status='unavailable', progress=_progress)
            _running = True
            try:
                threading.Thread(target=_worker, args=(last, session), daemon=True, name='quant-desk').start()
            except Exception:
                _running = False
                raise
    if not ready or warm:
        return dict(info, status='ready' if ready else 'building', progress=_progress)
    return dict(info, status='ready', **ready)
