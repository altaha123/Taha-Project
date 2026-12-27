"""Dated, public evidence for the 20-session experiment. No network calls."""
import datetime as dt
import logging
import re
from collections import defaultdict

import deals
import early_sources
import quantum_catalysts as catalysts
import quantum_events
import setup_signals

log = logging.getLogger(__name__)

# These are hypotheses about businesses to research, never government endorsements.
# Require a dated policy AND a matching company disclosure or a specific exposure.
NUCLEAR = re.compile(r'\b(?:shanti (?:act|bill)|nuclear (?:power|energy|capacity|reactors?|plants?)|'
                     r'atomic energy|small modular reactors?|npcil|bhavini|phwr)\b', re.I)
EXPOSURES = {'NTPC': 'nuclear generation projects', 'BHEL': 'nuclear plant equipment',
             'LT': 'reactor engineering and construction', 'MTARTECH': 'nuclear components'}
ADVERSE = re.compile(r'\b(?:ban(?:ned)?|halt(?:ed)?|withdrawn|cancelled|penalt(?:y|ies)|'
                     r'suspended|suspension|sanctions?|fraud|defaults?|prohibition|revoked|'
                     r'not approved|show cause|insolvency|raids?|recall|enforcement action)\b', re.I)
SUPPORT = re.compile(r'\b(?:approved|enacted|assent|notified|incentives?|subsidy|'
                     r'commissioned|awarded|secures|wins|cleared|expansion|comes into force)\b', re.I)


def policies(items, rows, today):
    """Map individual directions first. Require evidence beyond broad industry membership."""
    out = defaultdict(list)
    for item in items:
        date = item.get('date') or item.get('first_seen')
        if not date or not str(today-dt.timedelta(days=30)) <= date <= str(today):
            continue
        if (item.get('first_seen') or '') > str(today):
            continue
        text = ' '.join(dict.fromkeys(filter(None, [item.get('title'), item.get('summary')])))
        if not text:
            continue
        direct = {s: (d, why) for s, d, why in catalysts.policy_mentions(item)}
        nuclear = NUCLEAR.search(text)
        for r in rows:
            sym = r['symbol']
            if sym in direct:
                direction, reason = direct[sym]
                tag = 'Company impact estimate'
            elif nuclear and (sym in EXPOSURES or any(NUCLEAR.search(e['text']) for e in r['events'])):
                reason = EXPOSURES.get(sym, 'nuclear activity in company news')
                direction = item.get('impact')
                tag = 'Possible nuclear link'
            elif r.get('sector') in (item.get('sectors') or []) and not nuclear:
                # Only transmit an industry effect if company news corroborates the topic.
                import policy_brief
                evidence = ' '.join(e['text'] for e in r['events']).lower()
                if not evidence or not any(policy_brief._has(text.lower(), w) and policy_brief._has(evidence, w)
                                           for words, secs in policy_brief.TOPICS if r['sector'] in secs for w in words):
                    continue
                direction, reason, tag = item.get('impact'), 'same topic in company news', 'Possible sector link'
            else:
                continue
            if sym not in direct:
                if ADVERSE.search(text):
                    direction = 'negative'
                elif direction in ('none', 'unclear', None) and SUPPORT.search(text):
                    direction = 'positive'
                if re.search(r'\b(proposed|draft|consultation|bill)\b', text, re.I) and not re.search(
                        r'\b(assent|enacted|notified|comes into force)\b', text, re.I):
                    direction = 'unclear'
            sign = {'positive': 1, 'negative': -1}.get(direction, 0)
            out[sym].append(dict(at=date, kind='policy', url=item.get('link'),
                                 text=f"{item.get('source') or 'Policy'} · {tag} · {reason} · {text}"[:320],
                                 effect=sign * (1 if sym in direct else .45)))
    return out


def clients(records, days):
    """One net per client per session. No inference from volume or delivery."""
    grouped, out = defaultdict(list), defaultdict(list)
    for rec in records:
        date = str(deals._sort_date(rec.get('date')))
        if date not in days or not rec.get('client') or rec.get('kind') not in ('bulk', 'block'):
            continue
        r = deals._row(rec.get('symbol'), rec.get('name'), rec['client'], rec.get('side'),
                       rec.get('qty'), rec.get('price'), date, rec['kind'])
        if r['side'] in ('BUY', 'SELL') and r['client'] and r['value'] and r['value'] > 0:
            grouped[date].append(r)
    for day in sorted(grouped, reverse=True):
        for deal in deals.net_by_symbol(grouped[day]):
            for side in ('buyers', 'sellers'):
                for person in deal['top_'+side]:
                    if person['value_cr'] >= 1:
                        out[deal['symbol']].append(dict(person, at=day, side='buy' if side == 'buyers' else 'sell'))
    return out


def filings(data, now):
    """Include significant filings outside the latest exchange batch and after its close."""
    out = defaultdict(list)
    for r in (data.get('filings') or {}).get('rows', []):
        at = early_sources._when(r.get('at'))
        text = r.get('headline') or ''
        if not at or not dt.timedelta() <= now-at <= dt.timedelta(days=7):
            continue
        kinds = quantum_events.kinds(text, '')
        if kinds or ADVERSE.search(text):
            out[r.get('symbol')].append(dict(at=at.isoformat(), text=text[:240], url=r.get('pdf'),
                                             kind='caution' if 'trouble' in kinds else 'filing', score=0))
    return out


def collect(rows, dates, now, data, sources, news):
    """Source failures are visible. A missing feed cannot manufacture a signal."""
    days = [str(d) for d in dates[-5:]]
    coverage = {k: sources.get(k, 'waiting') for k in ('filings', 'orders', 'results', 'news', 'delivery', 'deals')}
    raw = list((data.get('deals') or {}).get('rows', []))
    try:
        import money_flow_store
        raw += money_flow_store.deals_since(days[0])
    except Exception:
        log.warning('Stored block and bulk deals unavailable', exc_info=True)
    people = clients(raw, days)
    coverage['deals'] = max((str(deals._sort_date(row.get('date'))) for row in raw
                             if str(deals._sort_date(row.get('date'))) in days), default='no dated records')
    try:
        import policy_brief
        brief = policy_brief.brief(days=31, today=now.date())
        coverage['policy'] = f"{len(brief['items'])} recent items" if brief['items'] else 'no recent items'
    except Exception:
        log.exception('Policy archive unavailable')
        brief, coverage['policy'] = None, 'unavailable'
    delivery = {}
    try:
        import special
        panel = special._load_cache()
        if panel:
            delivery = setup_signals.panel_delivery(panel, [r['symbol'] for r in rows], days[-1])
    except Exception:
        log.exception('Delivery history unavailable')
    more = filings(data, now)
    # The general Ideas feed keeps just one press item per company. An older
    # adverse headline must survive a later routine headline during this window.
    for article in data.get('news') or []:
        title = article.get('headline') or ''
        at = early_sources._when(article.get('when_iso'))
        if at and dt.timedelta() <= now-at < dt.timedelta(days=2) and (ADVERSE.search(title) or SUPPORT.search(title)):
            for symbol in article.get('symbols') or []:
                more[str(symbol).upper()].append(dict(at=at.isoformat(), text=title[:215],
                                                     url=article.get('url'), kind='press', score=0))
    expansions = catalysts._load_transformation(days[-1])
    for r in rows:
        sym = r['symbol']
        for f in news.get('filings', {}).get(sym, []):
            kinds = set(f['kinds'])
            material = kinds & {'capacity', 'approval', 'order', 'buyback', 'upgrade', 'deal'}
            danger = kinds & {'trouble', 'downgrade', 'pledge'}
            more[sym].append(dict(f, kind='caution' if danger else 'filing', score=5 if material else 0))
        for item in expansions.get(sym, [])[:1]:
            if str(item.get('at'))[:10] <= str(now.date()):
                more[sym].append(dict(item, score=9 if item.get('confirmed') else 3))
        seen = {}
        for e in r['events'] + more.get(sym, []):
            key = (e.get('at', '')[:10], e['text'])
            if key not in seen or e['kind'] == 'caution' or (seen[key]['kind'] != 'caution' and
                    (e.get('score') or 0) > (seen[key].get('score') or 0)):
                seen[key] = e
        r['events'] = sorted(seen.values(), key=lambda e: -(e.get('score') or 0))
    links = policies(brief['items'], rows, now.date()) if brief else {}
    for r in rows:
        sym = r['symbol']
        rec = delivery.get(sym, {})
        r['buyers'] = people.get(sym, [])
        r['policies'] = sorted(links.get(sym, []), key=lambda p: -abs(p['effect']))
        r['delivery'] = rec.get('pct', r.get('delivery'))
        r['delivered'] = rec.get('value_x', r.get('delivered'))
        hist = rec.get('history', {})
        r['repeat'] = (sum(hist[d] >= 1.5 * rec['median20'] for d in days)
                       if all(d in hist for d in days) else None)
    coverage['delivery'] = f"{sum(r['delivery'] is not None for r in rows)} of {len(rows)} shares"
    return coverage
