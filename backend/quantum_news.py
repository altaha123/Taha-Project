"""Quantum Research reads the day's filings, ranks them and learns from what followed.

Each evening's build keeps every filing event of the last session, not only the ones picked: a
system cannot learn from what it did not save. The next morning up to five are frozen before 09:15.
When a holding period ends, each saved event's result against the average share joins the sums the
ranking is solved from (quantum_events.py), so tomorrow's ranking knows today's outcomes.

Two lists come out. The five are on trial: no way of buying on news beat the average share after
costs in the study, so they are never called picks until their own live record proves it. The
warnings are shares that fell on their results, which did go on lagging in both halves of the study.

The starting sums and the tested record come from research/quantum_events_lab.py. The exchange is
asked once per session, on the build's own thread, never in a request.
"""
from contextlib import closing
import datetime as dt
from functools import lru_cache
import json
import logging
from pathlib import Path

import numpy as np

import market_calendar as market
import quantum_events as q
import quantum_paper as paper

log = logging.getLogger(__name__)
BASE = Path(__file__).with_name('quantum_events.json')
TOP = 5
PROOF = 240      # finished mornings before the live record may call the five proven


@lru_cache(maxsize=1)
def base():
    pack = json.loads(BASE.read_text())
    if pack['version'] != q.VERSION or set(pack['sums']) != {str(n) for n in q.TERMS}:
        raise ValueError('Rebuild the event study for this version')
    return pack


def _tables(db):
    db.executescript('''
        CREATE TABLE IF NOT EXISTS news_days(version TEXT, day TEXT, saved TEXT, body BLOB NOT NULL, PRIMARY KEY(version,day));
        CREATE TABLE IF NOT EXISTS news_picks(version TEXT, day TEXT, asof TEXT, saved TEXT, body BLOB NOT NULL, PRIMARY KEY(version,day));
        CREATE TABLE IF NOT EXISTS news_results(version TEXT, day TEXT, n INTEGER, finished TEXT, body BLOB NOT NULL,
                                               PRIMARY KEY(version,day,n));''')


def _fetch(first, last):
    """NSE's announcements for these dates. Raises when either trading day is missing from the answer."""
    import announcements
    import nse_http
    rows = nse_http.rows(nse_http.get_json(
        announcements.NSE_ANN.split('?')[0], referer=announcements.NSE_ANN_PAGE,
        params={'index': 'equities', 'from_date': first.strftime('%d-%m-%Y'), 'to_date': last.strftime('%d-%m-%Y')}))
    seen = {str(r.get('an_dt', ''))[:11].lower() for r in rows}
    if any(d.strftime('%d-%b-%Y').lower() not in seen for d in (first, last)):
        raise ValueError('Incomplete NSE announcement range')
    return rows


def read(rows, previous, last):
    """{symbol: evidence} for filings first priced on `last`: after the previous close, up to this one."""
    start, end = (dt.datetime.combine(d, dt.time(15, 30)) for d in (previous, last))
    out = {}
    for r in rows:
        when = q.stamp(r.get('exchdisstime')) or q.stamp(r.get('an_dt'))
        found = q.kinds(r.get('desc'), r.get('attchmntText'))
        symbol = str(r.get('symbol') or '').strip()
        if not found or not when or not symbol or not start < when <= end:
            continue
        url = str(r.get('attchmntFile') or '')
        item = out.setdefault(symbol, dict(kinds=[], filings=[]))
        item['kinds'] += [k for k in found if k not in item['kinds']]
        text = ' '.join(str(r.get('attchmntText') or r.get('desc') or '').split())
        item['filings'].append(dict(at=when.isoformat(timespec='seconds'), kinds=list(found), text=text[:280],
                                    url=url if url.startswith('https://') else None))
    return out


def evidence(history, found):
    """The day's events as the regression sees them, and the shares they are compared with."""
    last = history[-1]
    names = sorted(last)
    nan = (float('nan'),) * 6
    cube = np.array([[d[s][2:] if s in d and d[s].isin == last[s].isin else nan for s in names] for d in history],
                    dtype=float).transpose(2, 0, 1)
    ok, f = q.inputs(*cube)
    events = []
    for i, s in enumerate(names):
        if ok[i] and s in found:
            events.append(dict(symbol=s, name=last[s].name, isin=last[s].isin, close=last[s].close,
                               x=[round(float(v), 5) for v in q.row(found[s]['kinds'], f, i)],
                               move=round(float(f['move_pct'][i]), 2), volume_x=round(float(f['volume_x'][i]), 2),
                               turnover_cr=round(float(f['turnover_cr'][i]), 2), atr_pct=round(float(f['atr_pct'][i]), 2),
                               react=round(float(f['react'][i]), 2), kinds=found[s]['kinds'], filings=found[s]['filings'][:4]))
    return dict(events=events, universe=[[s, last[s].isin] for i, s in enumerate(names) if ok[i]])


def outcome(bars):
    """Open to last close, %, across the holding sessions. None if it could not be bought."""
    first = bars[0]
    if not first or first[2] == first[3]:
        return None
    held, factor, last = first[1], 1., first[4]
    for i, b in enumerate(bars):
        if not b:
            continue                # suspended: valued at its last price
        if i:
            near = q.step(b[1] / last)
            if near:
                factor /= near
        last = b[4]
    return 100 * (last * factor / held - 1)


def _mature(db, asof):
    done = set(db.execute('SELECT day,n FROM news_results WHERE version=?', (q.VERSION,)))
    for day, in db.execute('SELECT day FROM news_days WHERE version=? ORDER BY day', (q.VERSION,)).fetchall():
        for n in q.TERMS:
            if (day, n) in done:
                continue
            after = str(dt.date.fromisoformat(day) + dt.timedelta(days=1))
            dates = paper._window(after, asof, n)
            if len(dates) < n:
                continue
            bars = []
            for d in dates:
                got = db.execute('SELECT prices FROM bars WHERE day=?', (d,)).fetchone()
                bars.append(paper.unpack(got[0]) if got else None)
            if any(b is None for b in bars):
                continue            # a missing file never becomes a result
            body = paper.unpack(db.execute('SELECT body FROM news_days WHERE version=? AND day=?', (q.VERSION, day)).fetchone()[0])
            made = {s: outcome([b.get(s) for b in bars]) for s, _ in body['universe']}
            known = [v for v in made.values() if v is not None]
            if len(known) < 100:
                continue
            average = float(np.mean(known))
            result = dict(average=round(average, 3), made={e['symbol']: round(made[e['symbol']], 3) for e in body['events']
                                                           if made.get(e['symbol']) is not None})
            db.execute('INSERT OR IGNORE INTO news_results VALUES(?,?,?,?,?)', (q.VERSION, day, n, dates[-1], paper.pack(result)))


def learned(db):
    """The study's sums plus every live result so far, solved again. {term: (weights, live events)}"""
    pack, out = base(), {}
    days = {}
    for n in q.TERMS:
        sums = pack['sums'][str(n)]
        xx, xy, count = np.array(sums['xx']), np.array(sums['xy']), 0
        for day, blob in db.execute('SELECT day,body FROM news_results WHERE version=? AND n=? ORDER BY day', (q.VERSION, n)):
            if day <= pack['through'] and _in_study(day, n, pack['through']):
                continue
            if day not in days:
                days[day] = paper.unpack(db.execute('SELECT body FROM news_days WHERE version=? AND day=?', (q.VERSION, day)).fetchone()[0])
            result = paper.unpack(blob)
            part = [(e['x'], result['made'][e['symbol']] - result['average']) for e in days[day]['events'] if e['symbol'] in result['made']]
            if part:
                Z = q.design(pack['method'], np.array([p[0] for p in part]))
                y = np.clip([p[1] for p in part], -q.CLIP[n], q.CLIP[n])
                xx += Z.T @ Z
                xy += Z.T @ y
                count += len(part)
        out[n] = q.solve(xx, xy), count
    return out


def _in_study(day, n, through):
    """An event whose result was already complete when the study was published is in its sums."""
    return len(paper._window(str(dt.date.fromisoformat(day) + dt.timedelta(days=1)), through, n)) >= n


def rank(events, weights, term):
    """Expected lead of each event, best first, and whether it clears its own trading cost."""
    if not events:
        return []
    Z = q.design(base()['method'], np.array([e['x'] for e in events]))
    ahead = {n: Z @ w for n, (w, _) in weights.items()}
    rows = []
    for i, e in enumerate(events):
        lead, fee = float(ahead[term][i]), q.cost(e['turnover_cr'])
        rows.append(dict({k: v for k, v in e.items() if k != 'x'}, lead=round(lead, 2), cost=fee, passed=lead > fee,
                         labels=[q.KINDS[k] for k in e['kinds']], warned=q.warns(e['kinds'], e['react'])))
    return sorted(rows, key=lambda r: (-r['lead'], r['symbol']))


def _t(x, lag):
    """Newey-West t of a mean, for holding periods that overlap."""
    x = np.asarray(x, float)
    e = x - x.mean()
    var = e @ e / len(x) + 2 * sum((1 - k / (lag + 1)) * (e[k:] @ e[:-k]) / len(x) for k in range(1, min(lag, len(x) - 1) + 1))
    return float(x.mean() / np.sqrt(max(var, 1e-12) / len(x)))


def _score(db):
    """The frozen five after costs, and every warning, each against the average share."""
    term, rows, by, slow = base()['term'], [], [], {n: [] for n in q.TERMS}
    results = {(d, n): (end, blob) for d, n, end, blob in db.execute(
        'SELECT day,n,finished,body FROM news_results WHERE version=?', (q.VERSION,))}
    for day, asof, blob in db.execute('SELECT day,asof,body FROM news_picks WHERE version=? ORDER BY day', (q.VERSION,)).fetchall():
        frozen, got = paper.unpack(blob), results.get((asof, term))
        result, leads = paper.unpack(got[1]) if got else None, []
        for p in frozen['five']:
            made = result['made'].get(p['symbol']) if result else None
            if made is not None:
                leads.append(made - result['average'] - p['cost'])
            rows.append(dict(symbol=p['symbol'], day=day, lead=p['lead'], labels=p['labels'], end=got[0] if got else None,
                             net=round(made - p['cost'], 2) if made is not None else None, ahead=round(leads[-1], 2) if made is not None else None))
        if leads:
            by.append(float(np.mean(leads)))
        for n in q.TERMS:
            got = results.get((asof, n))
            if got and frozen['warned']:
                result = paper.unpack(got[1])
                slow[n] += [result['made'][s] - result['average'] for s in frozen['warned'] if s in result['made']]
    done = [r for r in rows if r['net'] is not None]
    t = _t(by, term) if len(by) >= PROOF else None
    return dict(mornings=db.execute('SELECT COUNT(*) FROM news_picks WHERE version=?', (q.VERSION,)).fetchone()[0],
                picks=len(rows), finished=len(done), up=sum(r['net'] > 0 for r in done), graded=len(by), proof=PROOF,
                t=round(t, 2) if t is not None else None, proven=bool(t is not None and t > 2),
                net=round(float(np.mean([r['net'] for r in done])), 2) if done else None,
                ahead=round(float(np.mean(by)), 2) if by else None, rows=rows[-25:][::-1],
                warned={str(n): dict(count=len(v), lead=round(float(np.mean(v)), 2) if v else None,
                                     behind=round(100 * float(np.mean(np.array(v) < 0)), 1) if v else None) for n, v in slow.items()})


def _lessons(db, weights, term):
    """What a good first day after each kind is worth, in the study and with the live results added."""
    pack = base()
    start = q.solve(np.array(pack['sums'][str(term)]['xx']), np.array(pack['sums'][str(term)]['xy']))
    now = weights[term][0]
    f = {k: np.array([0.]) for k in q.NUMBERS}
    out = []
    for k in q.KINDS:
        pair = []
        for react in (1.5, -1.5):
            Z = q.design(pack['method'], np.array([q.row([k], dict(f, react=np.array([react])), 0)]))
            pair.append((round(float((Z @ start)[0]), 2), round(float((Z @ now)[0]), 2)))
        good, bad = pair
        out.append(dict(kind=k, label=q.KINDS[k], seen=pack['kinds'][k][f'all {term}'][0], good=good[1], bad=bad[1],
                        change=round(good[1] - good[0], 3)))
    return sorted(out, key=lambda r: -r['good'])


def daily(history, dates, session, now, fetch=_fetch, research=None):
    """Save, learn, rank, and before the open freeze. Called once by the evening or morning build."""
    pack, asof = base(), str(dates[-1])
    with closing(paper.connect()) as db, db:
        _tables(db)
        have = db.execute('SELECT body FROM news_days WHERE version=? AND day=?', (q.VERSION, asof)).fetchone()
    status = 'ready'
    if not have:
        try:
            body = evidence(history, read(fetch(dates[-2], dates[-1]), dates[-2], dates[-1]))
        except Exception:
            log.exception('Exchange filings unavailable for %s', asof)
            body, status = None, 'unavailable'
    with closing(paper.connect()) as db, db:
        if not have and body:
            db.execute('INSERT OR IGNORE INTO news_days VALUES(?,?,?,?)', (q.VERSION, asof, now.isoformat(timespec='seconds'), paper.pack(body)))
        elif have:
            body = paper.unpack(have[0])
        _mature(db, asof)
        weights, term = learned(db), pack['term']
        rows = rank(body['events'], weights, term) if body else []
        warned = sorted((r for r in rows if r['warned']), key=lambda r: r['react'])
        # The lag was measured over the next five sessions, so a warning stays up that long.
        fresh, still = {r['symbol'] for r in warned}, []
        for day, blob in db.execute('SELECT day,body FROM news_days WHERE version=? AND day<? AND day>=? ORDER BY day DESC',
                                    (q.VERSION, asof, str(dates[-5]))).fetchall():
            for r in sorted(rank(paper.unpack(blob)['events'], weights, term), key=lambda r: r['react']):
                if r['warned'] and r['symbol'] not in fresh:
                    fresh.add(r['symbol'])
                    still.append(dict(r, fell=day, close=history[-1][r['symbol']].close if r['symbol'] in history[-1] else r['close']))
        if research is not None:
            research.update(active_warnings=sorted(fresh), filings={r['symbol']: r['filings'] for r in rows})
        five = [r for r in rows if r['passed'] and r['symbol'] not in fresh][:TOP]
        # An empty list is a decision too. A failed read is not, and is never saved as one.
        if body and paper._can_freeze(session, now):
            db.execute('INSERT OR IGNORE INTO news_picks VALUES(?,?,?,?,?)', (
                q.VERSION, str(session), asof, now.isoformat(timespec='seconds'), paper.pack(dict(
                    five=[{k: r[k] for k in ('symbol', 'isin', 'lead', 'cost', 'labels', 'close')} for r in five],
                    warned=[r['symbol'] for r in warned]))))
        return dict(status=status, asof=asof, session=str(session), term=term, five=five, warned=([dict(r, fell=asof) for r in warned] + still)[:20],
                    warned_count=len(warned) + len(still),
                    events=len(rows), live=_score(db), lessons=_lessons(db, weights, term),
                    learned={str(n): weights[n][1] for n in q.TERMS}, days=db.execute(
                        'SELECT COUNT(*) FROM news_days WHERE version=?', (q.VERSION,)).fetchone()[0],
                    through=pack['through'], record=pack['record'])
