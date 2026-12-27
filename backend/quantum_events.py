"""What a filing says, how the market took it, and what usually followed.

One reader for the ten-year study (research/quantum_events_lab.py) and for the live site, so what
is live is what was tested. A filing is given one or more kinds by printed keyword rules, joined
to the first session whose close came after it, and described by that session's move against the
median share. A ridge regression turns that into an expected lead over the average share.

The regression is kept as two small tables of sums. A finished outcome is added to them, so the
site learns from every result without a training job. Nothing here reads the network.
"""
import datetime as dt
import re

import numpy as np

VERSION = 'news-2026-1'
WINDOW = 21
TERMS = (5, 20, 60)
COST = ((10., .49), (5., .80))      # round trip %, by crores traded a day
MIN_PRICE, MIN_TURNOVER = 20., 5.
CLIP = {5: 25., 20: 40., 60: 70.}   # training labels only, never a reported result
RIDGE = 300.
KINDS = dict(
    order='Order win', results='Quarterly results', capacity='New plant or capacity',
    approval='Drug or product approval', deal='Acquisition or merger', funds='Raising money',
    buyback='Buyback', bonus='Bonus or split', dividend='Dividend', upgrade='Rating upgrade',
    downgrade='Rating downgrade', trouble='Regulatory or legal trouble', leaving='Key person leaving',
    pledge='Promoter pledge', call='Investor call or presentation', press='Press release',
    stake='Large holder bought or sold', query='Exchange asked a question', board='Board meeting outcome')

_I = re.I
_SKIP = re.compile(
    r'trading window|newspaper (?:publication|advertisement)|shareholding pattern|'
    r'loss of share cert|duplicate share|reconciliation of share|scrutini[sz]er|voting results|'
    r'compliance certificate|certificate under|postal ballot|\bESOP|\bESPS|\bESOS|'
    r'registrar & share|address change|book closure|corporate governance report', _I)
_NOT_ORDER = re.compile(r'(?:court|tribunal|sebi|nclt|nclat|assessment|demand|penalt\w*|tax|gst|interim|'
                        r'adjudicat\w*|high court|supreme court|appellate)\W+(?:\w+\W+){0,4}orders?\b|'
                        r'orders? (?:passed|under section|dated|of the)', _I)
# Matched on the subject line first: these are not the company announcing anything new.
_STAKE = re.compile(r'SAST|takeover regulation|insider trading', _I)
_QUERY = re.compile(r'exchange ha[sd] sought|clarification|spurt in volume|price movement|news verification|movement in price', _I)
_NOTICE = re.compile(r'members of the exchange are hereby', _I)
_RULES = (
    ('trouble', r'penalt|show cause|warning letter|import alert|form[ -]?483|insolvency|\bCIRP\b|'
                r'search and seizure|income tax (?:raid|survey|search)|\bdefault(?:ed)? (?:in|on|of)|fraud|'
                r'prosecution|suspension of (?:trading|operations|production)|strike|lock-?out|fire (?:at|in|incident|broke)|'
                r'demand (?:notice|order)|show-cause'),
    ('order', r'letters? of (?:award|intent|acceptance)|\bLo[AI]\b|work orders?|purchase orders?|'
              r'(?:bagg|receiv|secur|award|w[io]n|receipt|receiving)\w*\W+(?:\w+\W+){0,6}(?:orders?|contracts?|projects?)\b|'
              r'orders?/contracts?|(?:new|repeat|export|fresh) orders?|L-?1 bidder|lowest bidder'),
    ('results', r'financial results?|quarterly results?|un-?audited results?|audited results?|limited review'),
    ('capacity', r'commercial production|capacity (?:addition|expansion)|expansion of (?:the )?(?:\w+ ){0,3}(?:capacity|plant|facilit)|'
                 r'commission(?:ed|ing|s) (?:of )?|greenfield|brownfield|new (?:plant|manufacturing|facility)|production[ -]linked'),
    ('approval', r'(?:US ?FDA|\bdrug\b|\bANDA\b|\bDCGI\b|\bCDSCO\b|\bEMA\b).{0,60}(?:approv|\bnod\b|clearance)|'
                 r'(?:approv|\bnod\b).{0,60}(?:US ?FDA|\bANDA\b|\bDCGI\b|\bCDSCO\b)|patent (?:has been )?granted|grant of patent|'
                 r'establishment inspection report|\bEIR\b'),
    ('deal', r'acquisition|acquir(?:e|es|ed|ing)\b|merger|amalgamation|scheme of arrangement|demerger|slump sale|'
             r'divest|open offer|joint venture|strategic (?:partnership|alliance|investment)'),
    ('buyback', r'buy-?back'),
    ('bonus', r'\bbonus\b|stock split|sub-?division'),
    ('funds', r'fund ?rais|raising of (?:funds|capital)|preferential (?:issue|allotment)|\bQIP\b|qualified institution\w* placement|'
              r'rights issue|warrants|\bFCCB'),
    ('dividend', r'\bdividend\b'),
    ('upgrade', r'(?:rating|ratings).{0,80}(?:upgrad)|upgrad.{0,60}rating'),
    ('downgrade', r'(?:rating|ratings).{0,80}(?:downgrad)|downgrad.{0,60}rating'),
    ('leaving', r'(?:resign\w*|cessation|demise|step\w* down).{0,140}(?:managing director|chief (?:executive|financial)|\bCFO\b|\bCEO\b|auditor|chairman)|'
                r'(?:managing director|chief (?:executive|financial)|\bCFO\b|\bCEO\b|auditor\w*|chairman).{0,80}(?:resign\w*|cessation|demise)|'
                r'resignation of (?:chief|managing|statutory)'),
    ('pledge', r'\bpledge|encumbrance|invocation of (?:shares|pledge)'),
    ('call', r'investor (?:meet|presentation|conference)|analysts?/|con\.? ?call|earnings call|analyst meet|transcript'),
    ('press', r'press release|media release'),
)
_RULES = tuple((k, re.compile(p, _I)) for k, p in _RULES)
_NAMES = tuple(KINDS)


def kinds(subject, text):
    """Kinds a filing belongs to. Routine paperwork has none."""
    whole = f'{subject or ""} . {text or ""}'
    if _SKIP.search(whole) and not re.search(r'financial results?', whole, _I):
        return ()
    if _NOTICE.search(whole):
        return ()
    if re.search(r'analysts|investor meet|con\. call', subject or '', _I):
        return ('call',)            # a transcript that mentions results is not the results
    if re.search(r'^awarding of|monitoring agency', subject or '', _I):
        return ()
    if _STAKE.search(subject or '') or re.search(r'substantial acquisition', whole, _I):
        return ('stake',)
    if _QUERY.search(subject or '') or re.search(r'exchange ha[sd] sought', whole, _I):
        return ('query',)
    found = [k for k, rule in _RULES if rule.search(whole)]
    if not found and re.search(r'outcome of board meeting', subject or '', _I):
        found = ['board']
    if 'order' in found and _NOT_ORDER.search(whole) and not re.match(r'bagging|award', subject or '', _I):
        found.remove('order')
    if 'buyback' in found or 'bonus' in found:
        found = [k for k in found if k not in ('press', 'dividend')]
    # A press release about something named is that thing.
    if len(found) > 1:
        found = [k for k in found if k not in ('press', 'call')] or found
    return tuple(found)


def stamp(text):
    for fmt in ('%d-%b-%Y %H:%M:%S', '%Y-%m-%d %H:%M:%S', '%Y-%m-%dT%H:%M:%S'):
        try:
            return dt.datetime.strptime(str(text or '').strip()[:20].strip(), fmt)
        except ValueError:
            continue
    return None


def priced_on(when, sessions):
    """Index of the first session whose close came after the filing. None if none has yet."""
    day = when.date()
    if when.time() > dt.time(15, 30):
        day += dt.timedelta(days=1)
    i = int(np.searchsorted(np.asarray(sessions, dtype='datetime64[D]'), np.datetime64(day)))
    return i if i < len(sessions) else None


def inputs(o, h, low, c, v, value):
    """Descriptions of one session from 21 completed ones, arrays (21, shares).

    Returns (eligible, features). The median is taken over eligible shares only.
    """
    with np.errstate(all='ignore'):
        full = np.isfinite(c).all(axis=0) & (c > 0).all(axis=0)
        turnover = np.median(value[:-1], axis=0) / 1e7
        gaps = o[1:] / c[:-1] - 1
        eligible = full & (c[-1] >= MIN_PRICE) & (turnover >= MIN_TURNOVER) & (abs(gaps).max(axis=0) < .21) & (h[-1] > low[-1])
        ret = c[-1] / c[-2] - 1
        tr = ((np.maximum(h[1:-1], c[:-2]) - np.minimum(low[1:-1], c[:-2])) / c[:-2]).mean(axis=0)
        week = c[-1] / c[-6] - 1
        prior = c[-2] / c[0] - 1
        if not eligible.any():
            return eligible, {}
        mid = lambda x: np.median(x[eligible])
        move = (ret - mid(ret)) * 100
        f = dict(
            move_pct=move, react=np.clip(move / np.maximum(tr * 100, .5), -4, 4),
            volume=np.clip(np.log(np.maximum(v[-1], 1) / np.maximum(np.median(v[:-1], axis=0), 1)), -2, 3),
            close_at=(c[-1] - low[-1]) / np.maximum(h[-1] - low[-1], 1e-9) - .5,
            before=np.clip((prior - mid(prior)) * 10, -4, 4),
            range_=np.log(np.maximum(tr * 100, .5)) - 1.1,
            size=np.log(np.maximum(turnover, 1e-3)) - 3.4,
            market=np.full_like(ret, np.clip(mid(week) * 20, -2, 2)))
        f['volume_x'] = v[-1] / np.maximum(np.median(v[:-1], axis=0), 1)
        f['turnover_cr'], f['atr_pct'] = turnover, tr * 100
    return eligible, f


NUMBERS = ('react', 'volume', 'close_at', 'before', 'range_', 'size', 'market')
# Every kind has its own average and its own answer to a good or bad first day.
COLUMNS = ('one',) + NUMBERS + ('react_sq',) + tuple(f'{k}' for k in _NAMES) + tuple(f'{k}*react' for k in _NAMES)


def row(found, f, i):
    """One event as the regression sees it."""
    x = np.zeros(len(COLUMNS))
    x[0] = 1
    x[1:8] = [f[k][i] for k in NUMBERS]
    react = x[1]
    x[8] = react * abs(react) / 4
    for k in found:
        j = _NAMES.index(k)
        x[9 + j] = 1
        x[9 + len(_NAMES) + j] = react
    return x


def cost(turnover_cr):
    for floor, c in COST:
        if turnover_cr >= floor:
            return c
    return 1.30


# How far a share must lag the market on the day, in its own usual daily ranges, to have fallen on its news.
FELL = -.75


def warns(found, react):
    """Fell on its results, or on what its board decided."""
    return bool({'results', 'board'} & set(found)) and react <= FELL


def solve(xx, xy):
    """Ridge weights from the running sums. The intercept is not shrunk."""
    pull = np.full(len(xx), RIDGE)
    pull[0] = 1e-6
    return np.linalg.solve(np.asarray(xx) + np.diag(pull), np.asarray(xy))


def design(method, X):
    """The columns each learnable method uses. Shared by the study and the site."""
    n = len(_NAMES)
    if method == 'ridge':
        return X
    if method == 'prices':
        return X[:, :9]
    found = X[:, 9:9 + n]
    if method == 'cells':
        third = np.digitize(X[:, 1], [-.75, .75])
        found = np.concatenate([found * (third == b)[:, None] for b in range(3)], axis=1)
    return np.concatenate([np.ones((len(X), 1)), found], axis=1)


def step(ratio):
    """The overnight ratio to take out when a share opens 21% or more down, or half as high again.

    Price bands stop most shares opening that far away, so these are splits, bonuses, demergers and
    consolidations: every large case checked by hand in 2016-2026 was. Real crashes open inside the
    band and stay in the record. A true gap beyond it would be missed, which is a known limit.
    """
    return ratio if ratio < .79 or ratio > 1.5 else None
