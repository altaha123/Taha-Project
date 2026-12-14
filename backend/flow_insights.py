"""Daily evidence for the Money Flow desk. No request-time model calls."""
from bisect import bisect_right
from collections import defaultdict
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from statistics import mean

import money_flow_config as C

IST = timezone(timedelta(hours=5, minutes=30))


def sentiment(days, cards, scored, hot, period):
    # Map a signed net to [0, 100] using the absolute turnover of net flows.
    def pressure(key, count):
        series = [r.get(key) for r in days[-count:]]
        if len(series) != count or None in series:
            return None
        return 50 + 50 * sum(series) / (sum(map(abs, series)) or 1)

    f, d, slow = pressure('fii', 5), pressure('dii', 5), pressure('fii', 20)
    move = (50 + (f - slow) / 2) if f is not None and slow is not None else None
    flow = [(r.get('fpi') or {}).get('latest_cr') for r in cards
            if period and (r.get('fpi') or {}).get('period_end') == period]
    strength = [(r.get('rs') or {}).get('rs_1m') for r in cards]

    def share(rows):
        known = [v for v in rows if v is not None]
        return 100 * sum(v > 0 for v in known) / len(known) if known else None

    metrics = [('FII pressure', 25, f), ('DII pressure', 20, d),
               ('Sectors with inflows', 20, share(flow)), ('FII acceleration', 15, move),
               ('Beating Nifty · 1M', 10, share(strength)),
               ('Accumulation breadth', 10, 100 * hot / scored if scored else None)]
    used = sum(w for _, w, v in metrics if v is not None)
    score = None
    if used >= 70 and f is not None and d is not None:
        score = round(sum(w*v for _, w, v in metrics if v is not None)/used)
    return dict(score=score, coverage=used, parts=[
        dict(label=k, weight=w, value=round(v, 1) if v is not None else None)
        for k, w, v in metrics])


def events(cash, filings, indices):
    """Use only data already stored before entry. Late imports cannot earn past returns."""
    bench = dict(indices.get(C.BENCHMARK, []))
    dates = sorted(bench)
    positions = {day: i for i, day in enumerate(dates)}
    out = []

    def record(kind, rows, series, label, date):
        stamps = [datetime.fromisoformat(r['updated_utc']).astimezone(IST).date().isoformat()
                  for r in rows if r.get('updated_utc')]
        if len(stamps) != len(rows):
            return
        known = max(date, *stamps)
        # A bulk backfill is not a new reversal. Drop stale imports rather
        # than counting many unrelated reversals at the same entry price.
        age = datetime.fromisoformat(known) - datetime.fromisoformat(date)
        if age.days > (15 if kind == 'fpi' else 3):
            return
        start = bisect_right(dates, known)
        if start >= len(dates) or not series.get(dates[start]) or dates[start] <= known:
            return
        values = {}
        for n in (5, 20, 60):
            window = dates[start:start+n+1]
            if len(window) != n+1 or any(not series.get(t) or not bench[t] for t in window):
                continue
            peak, dd = series[window[0]], 0
            for day in window:
                peak = max(peak, series[day])
                dd = min(dd, series[day]/peak-1)
            values[n] = [round(100*(x[window[-1]]/x[window[0]]-1), 2)
                         for x in (series, bench)] + [round(100*dd, 2)]
        if values:
            out.append(dict(kind=kind, label=label, date=date, known=known,
                            entry=dates[start], results=values))

    for i in range(3, len(cash)):
        group = cash[i-3:i+1]
        day = cash[i]['date']
        if day not in positions or positions[day] < 3 or [r['date'] for r in group] != dates[positions[day]-3:positions[day]+1]:
            continue
        for side in ('fii', 'dii'):
            key = side + '_net'
            if all((r.get(key) or 0) < 0 for r in group[:-1]) and (group[-1].get(key) or 0) > 0:
                record(side, group, bench, 'Nifty 50', day)

    sectors = defaultdict(list)
    for r in filings:
        sectors[r['sector']].append(r)
    for spec in C.SECTORS:
        if spec.get('fit') != 'clean' or not indices.get(spec['index']):
            continue
        rows = sectors[spec['name']]
        series = dict(indices[spec['index']])
        for i in range(3, len(rows)):
            group = rows[i-3:i+1]
            if any(not b.get('period_start') or
                   (datetime.fromisoformat(b['period_start']) - datetime.fromisoformat(a['period_end'])).days != 1
                   for a, b in zip(group, group[1:])):
                continue
            if all((r['equity_net_inr_cr'] or 0) < 0 for r in group[:-1]) and (group[-1]['equity_net_inr_cr'] or 0) > 0:
                record('fpi', group, series, spec['short'], rows[i]['period_end'])
    return sorted(out, key=lambda e: e['entry'], reverse=True)


def commentary(payload, sectors, use_ai=False):
    """The model edits by selecting verified sentences. It cannot invent numbers."""
    market = payload['market']
    facts = []
    for k in ('fii', 'dii'):
        v = market.get('latest', {}).get(k)
        if v is not None:
            facts.append(f"{market['latest']['date']} · {k.upper()} net cash flow was ₹{v:+,.0f} crore.")
    f, d = market.get('fii_5d'), market.get('dii_5d')
    if f is not None and d is not None and market.get('sessions_in_5d') == 5:
        facts.append(f"Over five recorded sessions, FIIs and DIIs together posted ₹{f+d:+,.0f} crore.")
        if f < 0 < d:
            facts.append(f"Domestic buying equalled {100*d/abs(f):.0f}% of foreign selling over five recorded sessions.")
    period = (payload['fpi'].get('latest_period') or {}).get('end')
    ranked = sorted(((c['fpi']['latest_cr'], c['short']) for c in sectors if period and
                     (c.get('fpi') or {}).get('period_end') == period and c['fpi'].get('latest_cr') is not None))
    for v, name in ([ranked[-1]] if ranked and ranked[-1][0] > 0 else []) + ([ranked[0]] if ranked and ranked[0][0] < 0 else []):
        facts.append(f"Fortnight to {period} · {name} saw the largest reported sector {'inflow' if v>0 else 'outflow'} at ₹{abs(v):,.0f} crore.")
    for v, name in sorted(ranked, key=lambda pair: -abs(pair[0])):
        c = next(c for c in sectors if c['short'] == name)
        rs = (c.get('rs') or {}).get('rs_1m')
        if rs is not None and rs*v < 0:
            facts.append(f"{name} posted ₹{v:+,.0f} crore in the fortnight to {period}, while its one-month performance vs Nifty was {rs:+.1f} points.")
    if use_ai and len(facts) > 3:
        try:
            import score_explain as ai
            key = 'MF-' + hashlib.sha256(json.dumps(facts).encode()).hexdigest()[:16]
            hit = ai.cached(key, 'flow')
            if hit:
                return hit
            if ai.configured() and not ai.gate():
                body = dict(model=ai.MODEL, temperature=0, max_completion_tokens=700, messages=[
                    dict(role='system', content='Edit an Indian market brief. Pick three distinct facts that best explain cash flows and sector divergences. Return only a JSON array of three zero-based indices.'),
                    dict(role='user', content=json.dumps(dict(enumerate(facts))))])
                if ai.MODEL.startswith('openai/gpt-oss'):
                    body.update(reasoning_effort='low', include_reasoning=False)
                response = ai._post(ai.GROQ_URL, {'Authorization': 'Bearer '+os.environ['GROQ_API_KEY'],
                                    'Content-Type': 'application/json'}, body, 10).json()
                ai._add_tokens(response.get('usage', {}).get('total_tokens') or 0)
                selected = json.loads(response['choices'][0]['message']['content'])
                if (isinstance(selected, list) and len(selected) == len(set(selected)) == 3
                        and all(type(i) is int and 0 <= i < len(facts) for i in selected)):
                    result = dict(ai=True, lines=[facts[i] for i in selected], model=ai.MODEL)
                    ai._store(key, 'flow', result)
                    return result
        except Exception:
            pass  # Missing provider, quota or invalid output leaves the factual brief available.
    return dict(ai=False, lines=facts[:6])


def build(payload, table, cards, panel_day, graded, cash, filings, frames):
    period = (payload['fpi'].get('latest_period') or {}).get('end')
    score = sentiment(payload['market']['days'], cards, len(graded),
                      sum(r['score'] >= 60 for r in graded), period)
    bench = frames.get(C.BENCHMARK, [])
    changes = {t: round((v/bench[i-1][1]-1)*100, 2) for i, (t, v) in enumerate(bench)
               if i and bench[i-1][1] and v}
    return dict(sentiment=score, delivery_date=panel_day.isoformat() if panel_day else None,
                index_date=bench[-1][0] if bench else None,
                universe={s: [C.slug(r['sector']), r['price']] for s, r in table.items()},
                leaders=sorted([{k: r.get(k) for k in (
                    'symbol','score','deliv_5d','vol_ratio_5d','deliv_ratio','range10',
                    'chg_5d','near_high','up_vol_days','reasons','closes')} |
                    {'slug': C.slug(r['sector']), 'net': (r.get('deals') or {}).get('net_cr')}
                    for r in graded if r['score'] >= 60],
                    key=lambda r: -r['score'])[:100],
                calendar=[dict(date=r['date'], nifty=changes.get(r['date']),
                               **{k:r.get(k) for k in ('fii_net','dii_net','fii_buy','dii_buy','fii_sell','dii_sell')})
                          for r in cash],
                studies=events(cash, filings, frames), brief=commentary(payload, cards))
