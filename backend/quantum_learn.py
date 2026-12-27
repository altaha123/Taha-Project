"""Nightly learning for Quantum Research, with the original model kept as referee.

A job outside the server refits the five touch models on every outcome complete so far
(research/quantum_nightly.py) and posts the result here. Before each open both models' forecasts
are frozen together. When the outcomes are in, both are graded on the same shares. The learner
is shown because it passed research/quantum_daily.py; if its live record is clearly worse than
the original at a horizon, that horizon goes back to the original by itself.
"""
import datetime as dt
import json
import logging
import math
import threading

import numpy as np

import market_calendar as market
import morning
import quantum_model as model

log = logging.getLogger(__name__)
_lock = threading.Lock()
_cached = None
PROOF = 60                  # graded mornings before the referee may act
LIMIT = 2_000_000           # bytes


def _path():
    return morning.ROOT/'quantum_learned.json'


def load():
    """The newest accepted model, or None. A damaged file means the original is used."""
    global _cached
    try:
        path = _path()
        stamp = (str(path), path.stat().st_mtime_ns)
    except OSError:
        return None
    with _lock:
        if not _cached or _cached[0] != stamp:
            try:
                pack = json.loads(path.read_text())
                check(pack)
            except Exception:
                log.exception('Learned model unreadable')
                pack = None
            _cached = stamp, pack
        return _cached[1]


def check(pack):
    """Refuse anything that is not a complete, finite, well-formed set of five models."""
    if pack['keys'] != model.load()['keys'] or set(pack['models']) != {str(n) for n in model.HORIZONS}:
        raise ValueError('Wrong inputs or horizons')
    dt.date.fromisoformat(pack['through'])
    for n, m in pack['models'].items():
        if m['target'] != model.HORIZONS[int(n)] or m['depth'] != 3 or not 10 <= len(m['trees']) <= 200:
            raise ValueError(f'Wrong shape at {n} sessions')
        if m['training'] < 200_000:
            raise ValueError(f'Too few examples at {n} sessions')
        for tree in m['trees']:
            t = np.asarray(tree, float)
            if t.ndim != 2 or t.shape[1] != 4 or not 1 <= len(t) <= 15 or not np.isfinite(t).all():
                raise ValueError('Broken tree')
            if t[:, 0].min() < 0 or t[:, 0].max() >= len(pack['keys']) or t[:, 2:].min() < 0 or t[:, 2:].max() >= len(t):
                raise ValueError('Broken tree link')
        k = len(m['edges'])
        if len(m['mean']) != k+1 or len(m['tail']) != k+1 or len(m['x']) != len(m['p']) or len(m['x']) < 2:
            raise ValueError('Broken tables')
        numbers = [m['base'], *m['edges'], *m['mean'], *m['tail'], *m['x'], *m['p']]
        if not np.isfinite(np.asarray(numbers, float)).all() or np.any(np.diff(m['edges']) < 0) \
                or np.any(np.diff(m['x']) <= 0) or np.any(np.diff(m['p']) < 0):
            raise ValueError('Broken tables')


def _db():
    import quantum_paper
    return quantum_paper.connect()


def _tables(db):
    # One statement at a time: executescript would commit the caller's transaction.
    db.execute('CREATE TABLE IF NOT EXISTS lessons(day TEXT, n INTEGER, finished TEXT, body TEXT, PRIMARY KEY(day,n))')
    db.execute('CREATE TABLE IF NOT EXISTS students(through TEXT PRIMARY KEY, trained TEXT, body TEXT)')


def accept(pack, now=None):
    """Check a new model, compare it with the original on real shares, then put it in place."""
    from contextlib import closing
    import quantum_paper as paper
    now = now or market.now()
    check(pack)
    if pack['through'] > str(now.date()):
        raise ValueError('The model claims to know the future')
    current = load()
    if current and pack['through'] < current['through']:
        raise ValueError('Older than the model in use')
    with closing(_db()) as db, db:
        _tables(db)
        last = db.execute('SELECT snapshot FROM runs WHERE version=? ORDER BY day DESC LIMIT 1', (paper.VERSION,)).fetchone()
        if last:
            rows = paper.unpack(last[0])['rows']
            f = {k: np.array([r[k] for r in rows], float) for k in pack['keys']}
            ours, new = model.score(f), model.score(f, pack)
            for n in model.HORIZONS:
                a, b = ours[n]['odds'], new[n]['odds']
                corr = float(np.corrcoef(a, b)[0, 1]) if len(a) > 1 else float('nan')
                if not np.isfinite(corr) or corr < .7 or abs(a.mean()-b.mean()) > .15:
                    raise ValueError(f'Too far from the original at {n} sessions')
        before = current['through'] if current else ''
        news = {k: sum(c for d, c in v if d > before) if before else None for k, v in pack['report'].pop('finished').items()}
        body = dict(pack['report'], added=news, rows={n: m['training'] for n, m in pack['models'].items()})
        path = _path()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix('.tmp')
        tmp.write_text(json.dumps(pack, allow_nan=False, separators=(',', ':')))
        tmp.replace(path)
        db.execute('INSERT OR REPLACE INTO students VALUES(?,?,?)',
                   (pack['through'], now.isoformat(timespec='seconds'), json.dumps(body, allow_nan=False)))
    try:
        import quantum
        quantum.relearn()
    except Exception:
        log.exception('The page will show the new model after its next daily build')
    return dict(accepted=True, through=pack['through'], added=news)


def _auc(y, p):
    order = np.argsort(p, kind='stable')
    s = p[order]
    first, last = np.searchsorted(s, s), np.searchsorted(s, s, side='right')
    rank = np.empty(len(p))
    rank[order] = (first+last+1)/2
    a = y.sum()
    b = len(y)-a
    return float((rank[y == 1].sum()-a*(a+1)/2)/(a*b)) if a and b else None


def _mark(rows, outcomes, n, field):
    """One model's report for one morning at one horizon."""
    k = str(n)
    seen = [(r[field][k], outcomes[r['symbol']]) for r in rows if outcomes.get(r['symbol'])]
    if len(seen) < 20:
        return None
    p = np.array([v['p'] for v, _ in seen])/100
    y = np.array([o['hit'] for _, o in seen], float)
    top = [o['net'] for v, o in seen if v['rank'] <= 3]
    auc = _auc(y, -np.array([v['rank'] for v, _ in seen], float))
    return dict(said=round(100*float(p.mean()), 2), was=round(100*float(y.mean()), 2), count=len(seen),
                error=round(float(np.mean((p-y)**2)), 6), order=round(auc, 4) if auc is not None else None,
                top=round(float(np.mean(top)), 3) if top else None)


def grade(db, version):
    """Turn each newly finished set of outcomes into one lesson, once."""
    import quantum_paper as paper
    _tables(db)
    due = db.execute('''SELECT t.day,t.n,t.finished,t.result FROM terms t LEFT JOIN lessons l ON l.day=t.day AND l.n=t.n
                        WHERE t.version=? AND t.result IS NOT NULL AND l.day IS NULL ORDER BY t.day,t.n''', (version,)).fetchall()
    held = None
    for day, n, finished, blob in due:
        if not held or held[0] != day:
            held = day, paper.unpack(db.execute('SELECT snapshot FROM runs WHERE version=? AND day=?', (version, day)).fetchone()[0])['rows']
        outcomes = paper.unpack(blob)
        body = dict(original=_mark(held[1], outcomes, n, 'levels'),
                    learned=_mark(held[1], outcomes, n, 'learned') if held[1] and all('learned' in r for r in held[1]) else None)
        db.execute('INSERT OR IGNORE INTO lessons VALUES(?,?,?,?)', (day, n, finished, json.dumps(body, allow_nan=False)))


def _t(d, lag):
    """Newey-West t: overlapping mornings are not independent evidence."""
    d = np.asarray(d, float)
    e = d-d.mean()
    v = e@e/len(e)
    for j in range(1, min(lag, len(e)-1)+1):
        v += 2*(1-j/(lag+1))*(e[j:]@e[:-j])/len(e)
    return float(d.mean()/math.sqrt(v/len(d))) if v > 1e-15 else 0.


def state(db, version, asof, session):
    """Everything the What I learned page shows. Plain sums over the lessons, so it cannot drift."""
    _tables(db)
    lessons = [(d, n, f, json.loads(b)) for d, n, f, b in db.execute('SELECT day,n,finished,body FROM lessons ORDER BY day,n')]
    pack = load()
    score = {}
    for n in model.HORIZONS:
        graded = [b for _, m, _, b in lessons if m == n and b['original']]
        both = [b for b in graded if b['learned']]
        mean = lambda rows, who, k: round(float(np.mean([b[who][k] for b in rows if b[who][k] is not None])), 4) \
            if any(b[who][k] is not None for b in rows) else None
        # Opt-in referee: a learned model runs in shadow mode until it beats the
        # original over PROOF (60) mornings with Newey-West t > 2.
        row = dict(graded=len(graded), mornings=len(both), t=None, better=None, active=False)
        recent = graded[-20:]
        if recent:
            who = lambda b: b['learned'] or b['original']
            row.update(said=round(float(np.mean([who(b)['said'] for b in recent])), 1),
                       was=round(float(np.mean([who(b)['was'] for b in recent])), 1))
        if both:
            gain = [b['original']['error']-b['learned']['error'] for b in both]
            row.update(better=round(100*sum(gain)/sum(b['original']['error'] for b in both), 2),
                       original={k: mean(both, 'original', k) for k in ('order', 'top')},
                       learned={k: mean(both, 'learned', k) for k in ('order', 'top')})
            if len(both) >= PROOF:
                row['t'] = round(_t(gain, n), 2)
                row['active'] = bool(pack) and row['t'] > 2
        score[str(n)] = row
    diary = {}
    for day, n, finished, b in lessons:
        if b['original']:
            diary.setdefault(finished, []).append(dict(n=n, morning=day, **{k: (b['learned'] or b['original'])[k] for k in ('said', 'was', 'count', 'top')}))
    runs = {d for d, in db.execute('SELECT day FROM runs WHERE version=?', (version,))}
    missed = []
    if runs:
        day = dt.date.fromisoformat(min(runs))
        while str(day) <= asof:
            if market.trading_day(day) and str(day) not in runs:
                missed.append(str(day))
            day += morning.DAY
    students = [dict(json.loads(b), through=t, trained=w) for t, w, b in
                db.execute('SELECT through,trained,body FROM students ORDER BY through DESC LIMIT 10')]
    return dict(score=score, diary=[dict(day=d, items=diary[d]) for d in sorted(diary, reverse=True)[:10]],
                students=students, nights=db.execute('SELECT COUNT(*) FROM students').fetchone()[0],
                missed=missed[-10:][::-1], saved=len(runs), proof=PROOF, through=pack['through'] if pack else None)


def frozen(db, version, session):
    """The learner's forecasts as saved for this session. A model that arrives later waits a day."""
    import quantum_paper as paper
    row = db.execute('SELECT snapshot FROM runs WHERE version=? AND day=?', (version, str(session))).fetchone()
    if not row:
        return None
    doc = paper.unpack(row[0])
    return dict(rows={r['symbol']: r.get('learned') for r in doc['rows']}, student=doc.get('student'))


def apply(rows, ledger, student=None):
    """Show the learner where it is active. The saved record keeps both."""
    learning = (ledger or {}).get('learning')
    held = (ledger or {}).pop('frozen', None)
    if learning:
        # Which model today's forecasts came from. It can be older than the newest one held.
        learning['using'] = held['student'] if held else student
    for r in rows:
        mine = r.pop('learned', None)
        if held is not None:
            mine = held['rows'].get(r['symbol'])
        if not learning or not mine:
            continue
        r['original'] = {n: v['p'] for n, v in r['levels'].items()}
        r['levels'] = {n: mine[n] if learning['score'][n]['active'] else v for n, v in r['levels'].items()}
