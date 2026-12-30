"""Long-only Ideas research. Keep daily forecasts separate from later public evidence."""
import csv
import datetime as dt
from pathlib import Path
import logging
import threading
import time

import numpy as np

import beta
import beta_feed
import early_sources
import market_calendar as market
import morning
import quantum_catalysts as catalysts
import quantum_learn as learn
import quantum_model as model
import quantum_news as news
import quantum_paper as paper
import quantum_strategy as strategy
import quantum_twenty as twenty
import rebound
import rebound_paper
from setup_signals import number

log = logging.getLogger(__name__)
_lock = threading.Lock()
_running = False
_snapshot = None
_retry = 0
STRATEGIES = ('Beta', 'Momentum', 'Accumulation', 'Earnings', 'Breakout', 'Turnaround', 'Compounders')


def regime(traces):
    """Three-state Gaussian hidden Markov filter with fixed priors. Current cohort only."""
    track = []
    prob = np.ones(3)/3
    transition = np.full((3,3),.06)+.82*np.eye(3)
    # Daily market median in percentage points and percentage advancing.
    means = np.array([[-.9,27.], [0,50.], [.9,73.]])
    widths = np.array([[1.3,18], [.65,14], [1.3,18]])
    for daily in traces.T:
        point = np.array([np.median(daily)*100,100*np.mean(daily>0)])
        z = (point-means)/widths
        prob = (prob@transition)*np.exp(-.5*(z*z).sum(axis=1))/widths.prod(axis=1)
        prob /= prob.sum()
        track.append([*point,*(100*prob)])
    data = np.asarray(track)
    median = data[:,0]
    shift = (np.mean(median[-5:])-np.mean(median[:-5]))/max(.1,np.std(median))
    state = ['Selling pressure','Mixed market','Broad advance'][int(np.argmax(prob))]
    if median[-1] <= -2.5 and data[-1,1] < 20:
        state='Market stress'
    elif shift>1 and data[-1,1]>55:
        state='Recovery'
    elif np.std(median[-5:])>max(.8,1.75*np.std(median[:-5])):
        state='Volatility expansion'
    elif np.sum(median[-6:-1])>3 and data[-1,1]<35:
        state='Fading rally'
    return dict(state=state,shift=round(float(shift),2),track=data.round(2).tolist())


def diagnostics(r):
    """Short-window descriptive measures, never additions to the trained feature vector."""
    price = np.cumprod(1+r,axis=1)
    vol = np.maximum(np.std(r,axis=1),1e-6)
    blocks = r.reshape(len(r),5,4).sum(axis=2)
    hurst = np.log(np.maximum(blocks.std(axis=1),1e-6)/vol)/np.log(4)
    up = np.clip((r>0).mean(axis=1),1e-8,1-1e-8)
    entropy = -(up*np.log2(up)+(1-up)*np.log2(1-up))
    haar = ((r[:,::2]-r[:,1::2])**2).sum(axis=1)/np.maximum(2*(r*r).sum(axis=1),1e-9)
    # Katz dimension on a time-normalised log price trace.
    y=np.cumsum(r/vol[:,None],axis=1)
    length=np.hypot(1,r/vol[:,None]).sum(axis=1)
    diameter=np.hypot(np.arange(1,21),y).max(axis=1)
    fractal=np.log(20)/np.maximum(.1,np.log(20*diameter/length))
    variance=vol**2
    level, error = np.ones(len(r)), 1.
    for j in range(20):
        variance=.05*vol**2+.10*r[:,j]**2+.85*variance
        error+=.12
        gain=error/(error+1)
        level+=gain*(price[:,j]-level)
        error*=1-gain
    return dict(hurst=hurst,entropy=entropy,haar=haar,fractal=fractal,
                garch=np.sqrt(variance)*100,kalman=(price[:,-1]/level-1)*100,
                skew=np.mean(((r-r.mean(axis=1)[:,None])/vol[:,None])**3,axis=1))


def levels(scores):
    """Per share, each horizon's chance, rank and tested outcome of similar scores."""
    ranks={n:np.argsort(np.argsort(-s['signal'],kind='stable')) for n,s in scores.items()}
    size=len(next(iter(ranks.values())))
    return [{str(n):dict(p=round(100*float(s['odds'][i]),2),rank=int(ranks[n][i])+1,
                         mean=float(s['mean'][i]),tail=float(s['tail'][i])) for n,s in scores.items()} for i in range(size)]


def forecast(history):
    symbols,f=beta.features(history,extended=True)
    if not symbols:
        return dict(rows=[],regime=None)
    scores=model.score(f)
    traces=np.column_stack([f[k] for k in beta.RETURNS])
    diag=diagnostics(traces)
    beta_list={r['symbol']:r['target_first_pct'] for r in beta.rank(history)['rows']}
    table=levels(scores)
    # Tonight's learner beside the original. Both are frozen, so both can be graded.
    student=learn.load()
    taught=levels(model.score(f,student)) if student else None
    rows=[]
    for i,sym in enumerate(symbols):
        last=history[-1][sym]
        fields={k:round(float(f[k][i]),3) for k in model.load()['keys']}
        if taught:
            fields['learned']=taught[i]
        rows.append(dict(symbol=sym,name=last.name,isin=last.isin,close=last.close,
                         beta=beta_list.get(sym),levels=table[i],trace=(traces[i]*100).round(4).tolist(),
                         stats={k:round(float(v[i]),3) for k,v in diag.items()},**fields))
    try:
        plans=strategy.daily(symbols,f)
    except Exception:
        log.exception('Strategy forecasts unavailable')
        plans=None
    try:
        recovery = rebound.scan(symbols, f, history[-1])
    except Exception:
        log.exception('Rebound screen unavailable')
        recovery = None
    return dict(rows=rows,regime=regime(traces),strategy=plans,rebound=recovery,student=student['through'] if student else None)


FACTS = ('revenue_yoy_pct','pat_yoy_pct','prev_pat_yoy_pct','roce_pct',
         'debt_equity_x','pledge_pct','cfo_to_pat')


def _industry_map(rows):
    """Static identity labels only. Never use the directory to select the universe."""
    with Path(__file__).with_name('nse_industries.csv').open(encoding='utf-8-sig') as f:
        industries={(r['Symbol'].strip(),r['ISIN Code'].strip()):r['Industry'].strip()
                    for r in csv.DictReader(f) if r['Industry'].strip() and r['ISIN Code'].strip()}
    return {r['symbol']:industries[(r['symbol'],r['isin'])] for r in rows
            if (r['symbol'],r['isin']) in industries}


def _statements(symbols,industries,day):
    """Use the existing local store, with no network calls or live-only overlays."""
    import scan
    import leaders
    import fund_snapshot
    import fundamentals_store

    conn=fundamentals_store._connect()
    result={}
    for start in range(0,len(symbols),scan.SNAPSHOT_CHUNK):
        chunk=symbols[start:start+scan.SNAPSHOT_CHUNK]
        tables=[scan._snapshot_rows(conn,k,chunk,day) for k in ('quarterly','annual','cashflow','balance')]
        for sym in chunk:
            records=[[r for r in table.get(sym,()) if r.get('filed_at') and
                      str(r['filed_at'])[:10]<=str(day)] for table in tables]
            if not records[0]:
                continue
            facts=fund_snapshot.build(*records,sector=industries.get(sym),asof=day)
            if facts and facts.get('filed_at'):
                result[sym]={k:number(facts.get(k)) for k in FACTS}
                known=any(number(facts.get(k)) is not None for k in ('pat_ttm_cr','pat_cr'))
                # The reason, or False for a profit, or None when the filings do not say.
                result[sym]['loss']=(leaders.loss_text(facts) or False) if known else None
    return result


def reference(rows,day):
    # Once per daily build, after ranking. Neither source is required for a forecast.
    try:
        sectors=_industry_map(rows)
    except Exception:
        log.exception('NSE industry directory unavailable')
        sectors={}
    try:
        statements=_statements([r['symbol'] for r in rows],sectors,day)
    except Exception:
        log.exception('Filed financial statements unavailable')
        statements={}
    return {s:dict(sector=sectors.get(s),financials=statements.get(s))
            for s in sectors.keys()|statements.keys()}


def context(row,scan,levels,delivery,events,day,reference=None):
    sym=row['symbol']
    tape=scan.get(sym) or {}
    if tape.get('asof')!=day:
        tape={}
    level=levels.get(sym) or {}
    if level.get('asof')!=day:
        level={}
    d=delivery.get(sym) or level.get('delivery') or {}
    if d.get('asof')!=day:
        d={}
    fallback=reference or {}
    fund=tape.get('financials') or fallback.get('financials') or {}
    facts={k:number(fund.get(k)) for k in FACTS}
    sector=tape.get('sector') or level.get('sector')
    items=events.get(sym,[])
    return dict(sector=sector or fallback.get('sector'),delivery=number(d.get('pct')),
                sector_source='scan' if sector else 'directory' if fallback.get('sector') else None,
                financials_source='scan' if tape.get('financials') else 'filings' if fund else None,
                delivered=number(d.get('value_x')),shift=number(tape.get('sector_shift')),
                loss=(fallback.get('financials') or {}).get('loss'),
                facts=facts,events=[{k:v for k,v in e.items() if k in ('at','kind','text','url','score')}
                                    for e in items])


def signals(r):
    """Independent research lists. Missing fundamentals can never pass a test."""
    scores={}
    f=r['facts']
    rev,pat,prior=f['revenue_yoy_pct'],f['pat_yoy_pct'],f['prev_pat_yoy_pct']
    if r['beta'] is not None:
        scores['Beta']=r['atr_pct']
    if r['relative_pct']>0 and r['week_pct']>0 and r['month_pct']>0:
        scores['Momentum']=r['relative_pct']+.25*r['month_pct']
    if (r['delivery'] or 0)>=40 and (r['delivered'] or 0)>=1.5 and r['volume_pressure']>0:
        scores['Accumulation']=r['delivered']*r['delivery']
    results=[e for e in r['events'] if e['kind']=='results' and e['score']>0]
    if results:
        scores['Earnings']=results[0]['score']+r['relative_pct']*.1
    if r['breakout_pct']>=0 and r['volume_x']>=1.5 and r['location']>=.7:
        scores['Breakout']=r['volume_x']*r['location']
    if None not in (rev,pat,prior) and rev>0 and pat>0 and prior<0:
        scores['Turnaround']=min(200,pat)-max(-200,prior)
    if (rev or 0)>10 and (pat or 0)>10 and (f['roce_pct'] or 0)>=18 and f['debt_equity_x'] is not None and 0<=f['debt_equity_x']<=1:
        scores['Compounders']=f['roce_pct']+min(50,rev)+min(50,pat)
    return scores


def enrich(base,payload,day,now,session=None,record_catalysts=False):
    data,health=early_sources.read(now)
    try:
        events=early_sources.events(data,now)
    except Exception:
        log.exception('Research event coverage unavailable')
        events={}
    delivery=data.get('delivery') or {}
    deliveries=delivery.get('values',{}) if delivery.get('as_of')==day else {}
    rows=[]
    groups={}
    for original in base['rows']:
        row=dict(original,**context(original,payload.get('tape_ideas') or {},
                                  payload.get('early_levels') or {},deliveries,events,day,
                                  base.get('reference',{}).get(original['symbol'])))
        row['signals']=signals(row)
        rows.append(row)
        if row['sector']:
            groups.setdefault(row['sector'],[]).append(row)
    sectors=[]
    for sector,items in groups.items():
        shifts=[s['shift'] for s in items if s['shift'] is not None]
        sectors.append(dict(name=sector,count=len(items),breadth=round(100*sum(s['change_pct']>0 for s in items)/len(items),1),
                            shift=round(float(np.median(shifts)),2) if shifts else None,
                            week=round(float(np.median([s['week_pct'] for s in items])),2),
                            lead=max(items,key=lambda s:s['relative_pct'])['symbol']))
    sectors.sort(key=lambda v:-v['week'])
    lists={k:[s['symbol'] for s in sorted((r for r in rows if k in r['signals']),
             key=lambda s:-s['signals'][k])[:3]] for k in STRATEGIES}
    try:
        cat_board=catalysts.build(rows,day,session or now.date(),now,record=record_catalysts,allow_ai=True)
    except Exception:
        log.exception('Catalyst board unavailable')
        cat_board=None
    return dict(rows=rows,regime=base['regime'],strategy=base.get('strategy'),student=base.get('student'),
                catalysts=cat_board,sectors=sectors,lists=lists,sources={k:v['status'] for k,v in health.items()})


def _worker(dates,session,payload):
    global _snapshot,_running,_retry
    try:
        early_sources.warm()
        history=morning.load_history(dates)
        base=forecast(history)
        base['reference']=reference(base['rows'],dates[-1])
        now=market.now()
        ready=enrich(base,payload,str(dates[-1]),now,session=session,record_catalysts=False)
        try:
            ledger=paper.record(ready,dates,history,session,now)
        except Exception:
            log.exception('Could not update the forward research ledger')
            ledger=None
        try:
            base['rebound'] = rebound_paper.record(base.get('rebound'), dates[-1], session) if ledger else None
        except Exception:
            log.exception('Rebound paper record unavailable')
            base['rebound'] = None
        if ready.get('catalysts'):
            try:
                ready['catalysts']['scorecard']=catalysts.record_catalysts(
                    ready['catalysts']['items'],str(dates[-1]),session,now)
            except Exception:
                log.exception('Could not freeze catalyst scorecard')
        learn.apply(base['rows'],ledger,base.get('student'))
        research={}
        try:
            base['news']=news.daily(history,dates,session,market.now(),research=research)
        except Exception:
            log.exception('Filing events unavailable')
            base['news']=None
        try:
            # Use the active price model and a single dated read of the event feeds.
            observed=market.now()
            data,health=early_sources.read(observed)
            events=early_sources.events(data,observed)
            rows=[]
            for r, context_row in zip(base['rows'],ready['rows']):
                symbol=r['symbol']
                rows.append(dict(context_row,levels=r['levels'],events=events.get(symbol,[])))
            research['status']=(base['news'] or {}).get('status','unavailable')
            base['twenty']=twenty.daily(rows,dates,session,observed,data,
                {k:v['status'] for k,v in health.items()},research,market.now)
        except Exception:
            log.exception('20-session research unavailable')
            base['twenty']=None
        with _lock:
            # Without the day's filings the morning is not done: leave it due, and ask again in two minutes.
            whole=bool(base['news'] and base['news']['status']=='ready' and base.get('rebound'))
            _snapshot=(tuple(dates),base,ledger,now if whole and base['twenty'] else None)
            _retry=0 if whole and base['twenty'] else time.monotonic()+120
    except Exception:
        log.exception('Quantum research unavailable')
        with _lock:
            _retry=time.monotonic()+90
    finally:
        with _lock:
            _running=False


def relearn():
    """Show a new model's arrival at once. The day's saved forecasts stay as they are."""
    with _lock:
        snap=_snapshot
        if not snap or not snap[2] or not snap[2].get('learning'):
            return
        asof=snap[0][-1]
        using=snap[2]['learning'].get('using')
    updated=paper.lessons(asof,using)
    with _lock:
        if _snapshot and _snapshot[2] and _snapshot[2].get('learning'):
            _snapshot[2]['learning']=updated


def feed(payload=None,warm=False):
    global _running
    now=market.now()
    session=beta_feed.reference_session(now)
    dates=morning.sessions(session)
    payload=payload or {}
    info=dict(asof=str(dates[-1]),session=str(session),opened=session==now.date() and now.time()>=dt.time(9,15),
              targets=model.HORIZONS,year=model.load()['year'])
    with _lock:
        cached=_snapshot if _snapshot and _snapshot[0]==tuple(dates) else None
        # An evening build has the same dates as the next morning's but may not record a forecast.
        # Build once more on the session's own morning, or nothing is ever saved to learn from.
        due=not cached or (paper._can_freeze(session,now) and not (cached[3] and paper._can_freeze(session,cached[3])))
        # The early build grades yesterday. Revisit after the policy and deal feeds warm up.
        if cached and paper._can_freeze(session,now) and now.time() >= twenty.FREEZE:
            due = due or not (cached[1].get('twenty') or {}).get('saved')
        if due and time.monotonic()<_retry:
            if not cached:
                return dict(info,status='unavailable')
        elif due and not _running:
            _running=True
            try:
                threading.Thread(target=_worker,args=(dates,session,payload),daemon=True,name='quantum-daily').start()
            except Exception:
                _running=False
                raise
    if warm or not cached:
        return dict(info,status='building' if due else 'ready')
    _,base,ledger,_=cached
    try:
        import spring
        washout=spring.feed()
    except Exception:
        log.exception('Spring record unavailable')
        washout=None
    return dict(info,spring=washout,rebound=base.get('rebound'),status='ready',ledger=ledger,news=base.get('news'),twenty=base.get('twenty'),**enrich(base,payload,info['asof'],now,session=session,record_catalysts=True))
