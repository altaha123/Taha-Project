/* Review prompts for the adviser. Keep current levels separate from a past
   crossing, and a client concentration check separate from the stock thesis. */
(function(root) {
  'use strict';

  function assess(position, calls, clients, limits) {
    const fund=position.symbol.startsWith('MF:');
    const people=(position.holders||[]).map(h=>{
      const client=clients.get(h.id);
      const mandate=!fund && client?.stock_limit_pct>0;
      const cap=fund?null:mandate?client.stock_limit_pct:limits[client?.risk]?.[0];
      const excess=Number.isFinite(h.weight)&&cap ? Math.max(0,h.weight-cap) : 0;
      return {...h,cap,mandate,excess,risk:client?.risk};
    }).sort((a,b)=>Number(b.mandate&&b.excess>0)-Number(a.mandate&&a.excess>0)||b.excess-a.excess);
    const over=people.filter(p=>p.excess>0);
    const price=position.ltp;
    const marked=price>0&&position.priced!==false;
    const scores=[];
    for(const call of calls) {
      if(call.status!=='open'||call.symbol!==position.symbol) continue;
      const sign=call.action==='sell'?-1:1;
      const stop=call.stop>0&&sign*(price-call.stop)<=0;
      const target=call.target>0&&sign*(price-call.target)>=0;
      if(marked&&stop) scores.push({rank:100,kind:'stop',call,current:true});
      else if(marked&&target) scores.push({rank:80,kind:'target',call,current:true});
      else if(call.hit?.kind==='stop'||call.hit?.kind==='target')
        scores.push({rank:call.hit.kind==='stop'?75:65,kind:call.hit.kind,call,current:false});
    }
    if(!marked) scores.push({rank:90,kind:'price'});
    if(over.length) scores.push({rank:over[0].mandate?85:Math.min(24,over[0].excess),kind:'weight'});
    const flag=scores.sort((a,b)=>b.rank-a.rank)[0]||{rank:0,kind:'watch'};
    return {...flag,position,price,people,over,fund};
  }

  if(typeof module==='object'&&module.exports) module.exports={assess};
  if(!root) return;
  root.AltahaReview=function(K) {
    const {esc,day,px,S,ic,short}=K;
    const fmt=v=>K.finite(v)?Number(v).toLocaleString('en-IN',{minimumFractionDigits:1,maximumFractionDigits:2})+'%':'—';
    const link=s=>'#action/'+encodeURIComponent(s);
    function explain(p, clients) {
      const item=assess(p,S.book.recs||[],clients,root.AltahaWealthModels.limits);
      const {kind,price,call,current,over}=item;
      let title,why,next;
      if(kind==='price'){
        title='Verify price';
        why='No usable market quote.'+(item.people.length?' The position is carried at cost.':'');
        next='Confirm the latest price before assessing returns or sizing.';
      } else if(kind==='weight'){
        title=over[0].mandate?'Above client limit':'Test a smaller position';
        why=fmt(over[0].weight)+' vs '+fmt(over[0].cap)+(over[0].mandate?' single-stock limit.':' illustrative '+over[0].risk+' guide.');
        next='Compare a reduction with the client’s actual mandate and the tax cost of selling.';
      } else if(kind==='watch') {
        title=item.people.length?'Monitor the thesis':'Check the investment case';
        why=item.people.length?'No price or position flag in the available data.':'No client currently holds this security.';
        next='Check the latest results, downside and fair value before making a call.';
      } else {
        const stop=kind==='stop', buy=call.action==='buy';
        const crossed=call.hit?.kind===kind&&call.hit.on?' on '+day(call.hit.on):'';
        title=stop?(current?'Review stop now':'Revisit earlier stop'):(current?'Reassess target':'Revisit earlier target');
        why=(buy?'Buy':'Sell')+' call reached its '+px(call[kind])+' '+kind+crossed+'. Now '+px(price)+'.';
        next=stop?(current?'Check what changed. Compare closing the call with revising its risk limit.':'The price is back inside the stop. Check whether the thesis survived the move.'):
          current?'Update fair value and compare the remaining upside with downside risk.':'The price has moved back from the target. Revisit fair value before renewing the call.';
      }
      return {...item,title,why,next};
    }
    function list() {
      const clients=new Map(K.clients().map(c=>[c.id,c]));
      return K.positions().map(p=>explain(p,clients)).sort((a,b)=>b.rank-a.rank);
    }
    function queue(rows, client=false) {
      const flagged=rows.filter(r=>r.rank>=40);
      const guides=rows.filter(r=>r.rank>0&&r.rank<40);
      const line=r=>{
        const {position:p,title,why,people,kind}=r;
        const affected=kind==='weight'?r.over:people;
        return `<a href="${link(p.symbol)}" class="wv-row" data-review="${kind}">
          ${K.logo(p.symbol)}
          <span><strong>${esc(p.symbol)} <i>·</i> <span>${esc(title)}</span></strong>
          <small class="pv">${esc(why)}</small></span>
          ${client?'':`<span class="pv">${esc(affected[0]?.name||'')}${affected.length>1?' +'+(affected.length-1):''}</span>`}
          ${ic('trade')}</a>`;
      };
      const n=client?2:4;
      return `<section class="wr-box wv-queue"><div class="wr-head"><h3>${client?'Portfolio checks':'Review first'} <small>· ${flagged.length}</small></h3>
        <a class="wr-link" href="#action">Research ${ic('trade')}</a></div>
        ${flagged.slice(0,n).map(line).join('')||'<p>No price triggers or saved limits breached.</p>'}
        ${flagged.length>n?`<details><summary>Show ${flagged.length-n} more checks</summary>${flagged.slice(n).map(line).join('')}</details>`:''}
        ${guides.length?`<details><summary>Illustrative position checks · ${guides.length}</summary>${guides.map(line).join('')}</details>`:''}
        <small>Review open calls and client limits. Illustrative checks use risk profiles when no limit is saved.</small></section>`;
    }
    function overview(clients) {
      return `<div class="wv-daily">${queue(list())}
        <section class="wr-box wv-clients"><div class="wr-head"><h3>Client portfolios</h3><a class="wr-link" href="#clients">All clients ${ic('trade')}</a></div>
        <div class="wd-cards">${clients.map(c=>`<div class="wv-person">
          <button class="wd-card" data-go="client/${c.id}"><span class="pv">${esc(K.initials(c.name))}</span>
          <span class="pv"><b>${esc(c.name)}</b><small>${short(c.value)} &nbsp; <span class="${K.tone(c.profit)}">${K.pct(c.profit_pct,1)}</span></small></span></button>
          <a href="#client/${c.id}/report" class="wr-link" aria-label="Portfolio report for ${esc(c.name)}">${ic('file')} Report</a></div>`).join('')||'<p>No open portfolios.</p>'}</div>
        <small>Current value and return on net capital</small></section></div>`;
    }
    function portfolio(c) {
      const client=new Map([[c.id,c]]);
      const rows=c.holdings.map(h=>explain({...h,holders:[{id:c.id,name:c.name,weight:h.weight}]},client))
        .sort((a,b)=>b.rank-a.rank);
      return queue(rows,true);
    }
    function company(x) {
      return explain(x.position||{symbol:x.symbol,ltp:x.a.price,holders:[]},new Map(K.clients().map(c=>[c.id,c])));
    }
    function evidence(x) {
      const r=x.filings?.rows?.[0], desk=x.d;
      if(!r && !desk?.verdict_label) return '';
      const metrics=x.metrics.slice(1,4).filter(a=>a[1]&&a[1]!=='—');
      const signal=desk?.verdict_label?`<a href="#action/${encodeURIComponent(x.symbol)}/committee"><small>Desk model</small>
        <b>${esc(desk.verdict_label)}</b></a>`:'';
      return `<div class="wv-evidence">
        ${r?`<a href="#action/${encodeURIComponent(x.symbol)}/earnings"><small>Reported results</small><b>${esc(r.label||r.period_end)} ${ic('trade')}</b></a>
        ${metrics.map(([key,n])=>`<div><small>${esc(key)}</small><b>${esc(n)}</b></div>`).join('')}`:''}
        ${signal}</div>`;
    }
    function fit(r) {
      const sym=esc(r.position.symbol);
      const writable=S.book.access?.can_write!==false;
      return `<section class="wr-box wv-fit"><div class="wr-head"><h3>Client impact <small>· ${r.people.length}</small></h3>
        ${writable?`<button class="wr-link" data-ws="draft" data-symbol="${sym}">Draft call ${ic('trade')}</button>`:''}</div>
        ${r.people.map(h=>`<div class="wv-client">
          <a class="pv" href="#client/${h.id}"><b>${esc(h.name)}</b><small>${esc(h.risk)} · ${short(h.value)}</small></a>
          <span class="pv">${fmt(h.weight)}<small>${h.cap?(h.mandate?'Limit ':'Guide ')+fmt(h.cap):'No limit'}</small></span>
          <span>${r.kind==='price'?'Verify price first':h.excess?'Test reducing by '+Number(h.excess.toFixed(2))+' percentage points':h.cap?(h.mandate?'Within client limit':'Within position guide'):'Confirm position size'}</span>
          ${r.kind!=='price'?`<button type="button" class="wd-btn sm" data-ws="size" data-id="${h.id}" data-symbol="${sym}" data-weight="${h.excess?h.cap:h.weight}">${ic('swap')} Simulate</button>`:''}</div>`).join('')||'<p>No client exposure. Check suitability and funding before proposing a position.</p>'}
        <small>A saved limit takes precedence over the illustrative risk profile guide. Simulations and drafts do not place orders.</small></section>`;
    }
    return {list,overview,portfolio,company,fit,evidence};
  };
})(typeof window==='undefined'?null:window);
