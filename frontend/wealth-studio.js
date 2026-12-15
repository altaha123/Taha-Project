/* The desk shell and portfolio workbench. All personal data stays inside the
   desk. The public feed only receives one exchange ticker per price series. */
window.AltahaStudio = function (K, ADV) {
  'use strict';
  const {S,esc,ic,day,pct,short,signed,finite,field,px,opt} = K;
  const A=window.AltahaAnalysis, journal=ADV.journal;
  const clients=()=>K.clients().filter(c=>c.status!=='closed');
  const fmt=(n,u='%',dp=1)=>finite(n)?Number(n).toLocaleString('en-IN',{maximumFractionDigits:dp})+u:'—';
  const link=s=>'#action/'+encodeURIComponent(s);
  const series=new Map();
  let session=0, selection='', allocations=[], sim={};
  const live=()=>['desk','demo'].includes(S.mode)&&!!S.book;
  function reset() {
    session++; selection=''; allocations=[]; sim={}; series.clear();
    document.querySelector('#wd-print')?.replaceChildren();
  }
  const menu=[['overview','Today','cal'],['portfolio','Portfolio','pie'],['clients','Clients','users'],
    ['action','Research','search'],['reports','Reports','file'],['calls','Calls','target'],
    ['news','News & filings','news'],['insights','Insights','pulse'],['models','Rebalance','swap'],
    ['fees','Fees','coins'],['settings','Settings','gear']];
  const sections=()=>S.shared?.length?[...menu,['mine','Shared with me','share']]:menu;
  function nav() {
    const current=S.view==='client'?'clients':S.view;
    const tabs=sections(), d=S.book.desk;
    const tab=([id,title,icon])=>`<button class="wd-tab ${current===id?'on':''}" data-go="${id}" ${current===id?'aria-current="page"':''}>${ic(icon)}${title}</button>`;
    return `<a href="index.html" class="ws-brand" aria-label="Back to Altaha Screener"><img src="wealth-mark.svg" alt=""><span>Altaha<small>Wealth Desk</small></span></a>
      ${tabs.slice(0,5).map(tab).join('')}
      <div class="ws-watch"><div><a href="#action/watch" data-watch-title>Watchlist</a><a href="#action" aria-label="Research a new company">${ic('plus')}</a></div><div data-rail></div></div>
      <div class="ws-tools">${tabs.slice(5).map(tab).join('')}</div>
      <a class="ws-person" href="#settings"><b>${esc(K.initials(d.display_name || 'A'))}</b><span>${esc(d.display_name)}<small>${esc(d.firm || d.reg_short || 'Desk settings')}</small></span></a>
      <select class="wr-more" aria-label="More desk sections"><option value="">More</option>${tabs.slice(5).map(([id,label])=>opt(id,label,current)).join('')}<option value="tour">Video tour</option></select>`;
  }
  function breadcrumb() {
    const current=sections().find(t=>t[0]===S.view)?.[1] || 'Clients';
    return `<div class="ws-crumb"><a href="index.html" title="Altaha Screener"><img src="wealth-mark.svg" alt="Altaha"></a><span>Wealth Desk</span><i>/</i><b>${current}</b></div>`;
  }
  function refreshJournal() {
    if (!live()) return;
    const rail=document.querySelector('[data-rail]');
    const all=journal.rows(), watched=all.filter(r=>r.data.watch).sort((a,b)=>b.id-a.id);
    if (rail && rail.parentElement.offsetWidth) {
      const held=K.positions();
      const positions=new Map(held.map(p=>[p.symbol,p]));
      const keys=watched.slice(0,4).map(r=>r.symbol);
      const {quotes}=journal.quotesFor(keys.filter(s=>!positions.has(s)&&!s.startsWith('MF:')).sort());
      const display=keys.length ? keys.map(s=>positions.get(s)||quotes.get(s)||{symbol:s,saved:true}) : held;
      document.querySelector('[data-watch-title]').textContent=watched.length?'Watchlist':'Top holdings';
      document.querySelector('[data-watch-title]').href=watched.length?'#action/watch':'#action';
      rail.innerHTML=display.slice(0,4).map(p=>`<a class="ws-stock ${location.hash.split('/')[1]===encodeURIComponent(p.symbol)?'active':''}" href="${link(p.symbol)}">
        <span>${esc(p.symbol)}</span><b class="${K.tone(p.change_pct)}">${p.saved?'Saved':pct(p.change_pct)}</b></a>`).join('')||'<a href="#action">Find a company →</a>';
    }
    const box=document.querySelector('[data-due]');
    if (box) {
      box.innerHTML=journal.status()||journal.attention();
      box.onclick=e=>{
        if (e.target.closest('[data-lab=reviews]')) journal.showDue();
        if (e.target.closest('[data-lab=retry]')) journal.retry();
      };
    }
    const recent=document.querySelector('[data-recent]');
    if (recent) recent.innerHTML=all.slice().sort((a,b)=>b.id-a.id).slice(0,6).map(r=>
      `<a href="${link(r.symbol)}" class="ws-line"><b>${esc(r.symbol)}</b><span>${esc(r.data.status)} · ${esc(r.data.decision)}</span><small>${esc(day(r.at))} ${ic('trade')}</small></a>`).join('')||
      (journal.status()?'<p>Saved research unavailable. <a href="#action">Check research</a></p>':'')||'<p>Save your first research note from a company overview.</p>';
  }

  function today() {
    const b=S.book;
    return `<section class="ws-welcome"><div><small>${esc(day(b.as_of))} &nbsp; · &nbsp; ${b.market_open?'Market open':'Market closed'}</small>
      <h2>Today</h2></div><img src="wealth-skyline.svg" alt="" class="ws-city">
      <button class="wd-btn sm" data-ws="tour">${ic('play')} Desk tour</button></section>
      <div data-due></div>`;
  }
  function priorities() {
    const rows=K.positions().filter(p=>p.priced && finite(p.change_pct)).sort((a,b)=>Math.abs(b.day)-Math.abs(a.day)).slice(0,4);
    const items=(S.book.insights?.calendar||[]).slice().sort((a,b)=>a.date.localeCompare(b.date)).slice(0,3);
    return `<div class="ws-panels"><section class="wr-box"><div class="wr-head"><h3>What moved the book</h3><a class="wr-link" href="#action/attribution">Attribution ${ic('trade')}</a></div>
      ${rows.map(p=>`<a class="ws-mover" href="${link(p.symbol)}">${K.logo(p.symbol)}<span><b>${esc(p.symbol)}</b><small>${esc(p.sector || p.name || '')}</small></span>
        <span class="ws-bar"><i class="${p.day<0?'loss':''}" style="--length:${Math.abs(p.day)/(Math.abs(rows[0].day)||1)*50}%"></i></span>
        <span class="${K.tone(p.day)} pv">${signed(p.day,0)}</span></a>`).join('')||'<p>Waiting for comparable closing prices.</p>'}
      </section><section class="wr-box"><div class="wr-head"><h3>Coming up</h3><a class="wr-link" href="#clients">Clients ${ic('trade')}</a></div>
      ${items.map(i=>`<a class="ws-date" href="#${i.client_id?'client/'+Number(i.client_id)+(i.kind==='fee'?'/fees':''):'insights'}"><b>${esc(K.dshort(i.date))}</b><span class="pv">${esc(i.text)}</span></a>`).join('')||'<p>No upcoming client events in the desk calendar.</p>'}
      </section></div>`;
  }
  function clientHeader() {
    const list=clients();
    if (!list.length) return '';
    return `<div class="ws-client-summary">
      ${[['Active mandates',list.filter(c=>c.status==='active').length],['Above risk profile',list.filter(c=>c.risk_fit?.fit==='above').length],
        ['Goals behind',list.filter(c=>c.goal_view?.status==='behind').length],['Available cash',short(list.reduce((a,c)=>a+c.cash,0))]].map(([label,n])=>`<div><small>${label}</small><b class="pv">${n}</b></div>`).join('')}</div>`;
  }

  const table=(headers,rows)=>`<div class="wr-scroll" tabindex="0"><table><thead><tr>${headers.map(v=>'<th>'+v+'</th>').join('')}</tr></thead>
    <tbody>${rows.map(([title,...cells])=>`<tr><th>${title}</th>${cells.map(c=>'<td>'+c+'</td>').join('')}</tr>`).join('')}</tbody></table></div>`;
  const facts=rows=>`<dl class="wr-facts">${rows.map(([label,n])=>`<div><dt>${label}</dt><dd>${n}</dd></div>`).join('')}</dl>`;
  function bookClient() { return clients().find(c=>String(c.id)===selection)||clients()[0]; }
  const choose=(key,items,current)=>`<select name="${key}">${items.map(([id,n])=>opt(id,n,current)).join('')}</select>`;
  const period=()=>location.hash.split('/')[1]||'';
  function portfolio() {
    const c=bookClient(), mode=period();
    const head=`<div class="wr-title"><h2>Portfolio</h2>${c?K.journey.printLink(c,false):''}${c?'<div class="wr-controls pv">'+choose('portfolio',clients().map(c=>[c.id,c.name]),c.id)+'</div>':''}</div>
      <nav class="wr-tools" aria-label="Portfolio tools">${[['portfolio','Overview'],['portfolio/simulate','Trade simulator'],['portfolio/xray','X-ray'],['models','Model portfolios'],['action/attribution','Attribution'],['action/stress','Stress test']].map(([href,n])=>`<a href="#${href}" ${location.hash.slice(1)===href?'aria-current="page"':''}>${n}</a>`).join('')}</nav>`;
    if (!c) return head+'<section class="wr-box"><p>Open a client portfolio to start modelling.</p><a href="#clients" class="wr-link">Clients →</a></section>';
    if (mode==='simulate') return head+simulation(c);
    if (mode==='xray') return head+xray(c);
    return head+`<div class="wr-grid"><section class="wr-box pv"><div class="wr-head"><h3>${esc(c.name)}</h3><a class="wr-link" href="#client/${c.id}">Client ledger ${ic('trade')}</a></div>
      ${facts([['Value',short(c.value)],['Daily move',pct(c.day_pct)],['Return on capital',pct(c.profit_pct)],['Cash',short(c.cash)]])}
      <small>Portfolio value · ${c.spark?.dates?.length||0} available sessions</small>
      ${K.area(c.spark?.values||[],c.spark?.dates||[],{label:'Portfolio value in rupees'})}
      </section><section class="wr-box"><div class="wr-head"><h3>Mandate</h3><small>${esc(c.risk)}</small></div>
      <p class="pv">${esc(c.risk_fit?.note || 'Risk profile unavailable.')}</p>
      <p>Single-stock limit · <a class="wr-link" href="#client/${c.id}/profile">${c.stock_limit_pct?fmt(c.stock_limit_pct)+' · Edit':'Set limit'}</a></p>
      <a class="wd-btn primary sm" href="#portfolio/simulate">Simulate trade</a></section></div>
      <div class="wr-box wj-inside">${K.journey.summary(c)}<div class="wj-two">${K.journey.drivers(c,4)}${K.journey.goal(c)||'<div><h3>Goal</h3><p>No goal saved.</p><a class="wr-link" href="#client/'+c.id+'/profile">Open client profile</a></div>'}</div></div>
      ${K.review.portfolio(c)}
      <section class="wr-box pv"><div class="wr-head"><h3>Positions</h3><a class="wr-link" href="#portfolio/xray">Check overlap ${ic('trade')}</a></div>
      ${table(['Holding','Weight','Price','Today','Value','P&L'],c.holdings.map(h=>[`<a class="wr-link" href="${link(h.symbol)}">${esc(h.symbol)}</a>`,fmt(h.weight),h.priced?px(h.ltp):'At cost',h.priced?pct(h.change_pct):'—',short(h.value),h.priced?signed(h.pnl,0):'—']))}
      <small>Includes cash in the weight denominator.</small></section>`;
  }

  function simulation(c) {
    const choices=K.positions().filter(h=>!h.symbol.startsWith('MF:')).map(h=>h.symbol);
    const selected=sim.target||c.holdings.find(h=>!h.symbol.startsWith('MF:'))?.symbol||choices[0]||'';
    return `<section class="wr-box"><div class="wr-head"><h3>Trade simulator</h3><small>Illustration only · no trades placed</small></div>
      <form class="wl-filters" data-simulation>
      ${field('Stock ticker',`<input required name="target" list="ws-tickers" maxlength="24" value="${esc(selected)}"><datalist id="ws-tickers">${choices.map(s=>`<option>${esc(s)}</option>`).join('')}</datalist>`)}
      ${field('Target weight (%)',`<input required name="weight" min="0" max="100" step="any" type="number" value="${esc(sim.weight??5)}">`)}
      ${field('Pay for buys with',choose('source',[['','Available cash'],...c.holdings.map(h=>[h.symbol,h.symbol])],sim.source||''))}
      <button type="submit" class="wd-btn primary">Run scenario</button></form>
      <div data-sim-results class="pv" aria-live="polite"><p>Enter a target weight and a funding source. Reductions go to cash.</p></div></section>`;
  }
  async function prices(symbols,range,callback) {
    const key=session, todo=[...new Set(symbols)];
    const out={};
    async function load() {
      while (todo.length && key===session) {
        const s=todo.shift(), id=s+range;
        let req=series.get(id);
        if (!req || Date.now()-req.at>300000) {
          const task=fetch(K.API+'/chart?ticker='+encodeURIComponent(s)+'&range='+range,{signal:AbortSignal.timeout(25000)})
            .then(r=>r.ok?r.json():null).then(d=>d?.candles||[]).catch(()=>[]);
          req={task,at:Date.now()}; series.set(id,req);
        }
        out[s]=await req.task;
      }
    }
    await Promise.all(Array.from({length:Math.min(3,todo.length)},load));
    if (key===session && live()) callback(out);
  }
  let run=0;
  function simulate(form) {
    const result=document.querySelector('[data-sim-results]'), c=bookClient();
    const ticket=++run;
    sim=Object.fromEntries(new FormData(form));
    const target=sim.target.trim().toUpperCase().replace(/\.(NS|BO)$/,'');
    if (!/^[A-Z0-9&.-]{1,20}$/.test(target)) { result.textContent='Enter an exchange ticker.';return; }
    const t=A.trade(c,target,Number(sim.weight),sim.source,S.book.as_of);
    if (!t) { result.innerHTML='<p class="wr-warning">Check the target amount. Choose another holding or enough cash to fund the full trade.</p>';return; }
    const holding=K.positions().find(h=>h.symbol===target);
    const cap=window.AltahaWealthModels.clientLimits(c);
    const sector=holding?.sector;
    const exposure=w=>sector?Object.entries(w).reduce((a,[s,n])=>a+(c.holdings.find(h=>h.symbol===s)?.sector===sector||s===target?n:0),0):null;
    const stockWarning=cap && +sim.weight>cap[0];
    const sectorWarning=cap && exposure(t.after)>cap[1];
    const warned=stockWarning || sectorWarning;
    const keys=Object.keys(t.after).filter(s=>!s.startsWith('MF:'));
    const stocks=w=>Object.fromEntries(keys.map(s=>[s,w[s]||0]));
    const funds=w=>Object.entries(w).reduce((a,[s,n])=>s.startsWith('MF:')?a+n:a,0);
    const excluded=funds(t.before)>0||funds(t.after)>0;
    const coverage=excluded?`<p class="wr-warning">Direct stock risk only. Fund weights (${fmt(funds(t.before))} before, ${fmt(funds(t.after))} after) are held flat. Actual portfolio risk can differ.</p>`:'';
    result.innerHTML=facts([['Trade value',signed(t.change,0)],['Cash after trade',short(t.cash)],['Realised gain',signed(t.tax?.gain,0)],['Estimated tax',short(t.tax?.tax)]])+
      `<p class="${warned?'wr-warning':'wr-change'}">${esc(target)} · ${fmt(t.before[target]||0)} → ${fmt(t.after[target])}. ${sector ? esc(sector)+' · '+fmt(exposure(t.before))+' → '+fmt(exposure(t.after)) : 'Confirm sector exposure separately.'} ${stockWarning?(c.stock_limit_pct?'Above the saved single-stock limit.':'Above the illustrative stock guide.'):''} ${sectorWarning?'Above the illustrative sector guide.':''}</p>
      <div data-risk>Checking common price dates…</div>
      <small>Gross values before costs. FIFO tax uses the client’s rates and remaining exemption. Excludes loss offsets, surcharge and cess. Unavailable estimates show —.</small>
      <p><a class="wr-link" href="${link(target)}/fit">Review client fit ${ic('trade')}</a></p>`;
    const risk=result.querySelector('[data-risk]');
    if (keys.length>35) {
      risk.innerHTML='<p>Risk projection requires up to 35 direct stocks with dated closes.</p>';return;
    }
    prices(keys,'6M',data=>{
      if (!risk.isConnected||ticket!==run) return;
      const maps=Object.fromEntries(keys.map(s=>[s,A.closes(data[s]).filter(([d])=>d<=S.book.as_of)]));
      const common=maps[keys[0]].filter(([d])=>keys.every(s=>maps[s].some(([date])=>date===d))).map(row=>row[0]);
      for (const s of keys) maps[s]=maps[s].filter(([d])=>common.includes(d));
      const pre=A.risk(stocks(t.before),maps),post=A.risk(stocks(t.after),maps);
      if (!pre||!post) {risk.innerHTML='<p>Risk comparison unavailable. A minimum of 21 matching closes is required for every stock.</p>';return;}
      risk.innerHTML=coverage+table(['Risk measure','Before','After'],[['Annualised volatility',fmt(pre.vol),fmt(post.vol)],['Max drawdown',fmt(pre.drawdown),fmt(post.drawdown)]])+
        '<small>Constant weights · '+Math.max(pre.sessions,post.sessions)+' common sessions · cash earns zero. Historical scenario, no forecast.</small>'+
        (post.budget.length?'<h4>Risk contribution</h4>'+table(['Stock','Capital','Variance share'],post.budget.map(r=>[esc(r.s),fmt(t.after[r.s]),fmt(r.share)])):'')+
        (post.pairs.length?'<p>Highest correlation · '+post.pairs.slice(0,3).map(p=>esc(p.s+' / '+p.t)+' '+fmt(p.corr,'',2)).join(' · ')+'</p>':'');
    });
  }

  function xray(c) {
    const funds=c.holdings.filter(h=>h.symbol.startsWith('MF:'));
    const report=A.lookThrough(c,allocations);
    const rows=report.rows, overlap=rows.filter(r=>r.funds.length+(r.direct>0?1:0)>1);
    const bySector=new Map();
    for (const h of c.holdings) bySector.set(h.sector||'Unclassified',(bySector.get(h.sector||'Unclassified')||0)+h.value);
    const weight=n=>fmt(c.value>0?n*100/c.value:null);
    return `<section class="wr-box"><div class="wr-head"><h3>Portfolio X-ray</h3><small>Direct holdings and disclosed fund weights</small></div>
      <div class="pv">${facts([['Known issuers',rows.length],['Overlaps',overlap.length],['Unmapped funds',short(report.unknown)],['Top five weight',weight(rows.slice(0,5).reduce((a,r)=>a+r.value,0))]])}</div>
      ${funds.length?`<details><summary>Add scheme disclosures</summary><p>Paste one row per constituent with the scheme code, ticker and weight in percent. This replaces the current tab’s mapping for this portfolio. Use disclosures from the same month.</p>
      <form data-funds class="wd-form">${field('Scheme codes · '+funds.map(f=>esc(f.symbol)).join(', '),`<textarea name="lines" maxlength="55000" placeholder="${esc(funds[0].symbol)}, TCS, 4.2">${esc(allocations.map(r=>[r.fund,r.symbol,r.weight].join(', ')).join('\n'))}</textarea>`,'','full')}
      <button class="wd-btn sm">Apply weights</button><span role="alert"></span></form></details>`:''}
      <div class="pv">${table(['Issuer','Direct','Via funds','Combined weight','Held through'],rows.map(r=>[`<a href="${link(r.symbol)}" class="wr-link">${esc(r.symbol)}</a>`,short(r.direct),short(r.value-r.direct),weight(r.value),esc(r.funds.join(', ')||'Direct only')]))}</div>
      <small>Unmapped scheme weight stays separate. Overlap includes a stock held directly and via a fund, or through multiple funds.</small>
      <details><summary>Sector and fund category concentration</summary><div class="pv">${table(['Category','Value','Weight'],[...bySector].sort((a,b)=>b[1]-a[1]).map(([s,v])=>[esc(s),short(v),weight(v)]))}</div></details></section>`;
  }
  function parseFunds(form) {
    const funds=new Set(bookClient().holdings.filter(h=>h.symbol.startsWith('MF:')).map(h=>h.symbol)), seen=new Set();
    const rows=form.elements.lines.value.trim().split(/\n/).filter(s=>s.trim()).map((line,i)=>{
      const [fund,symbol,v,...more]=line.trim().toUpperCase().split(/[,\t]/).map(s=>s.trim());
      if (more.length||!funds.has(fund)||!symbol||!/^[A-Z0-9&.-]{1,24}$/.test(symbol)||!v||seen.has(fund+' '+symbol))
        throw Error('Check scheme, ticker or duplicate on row '+(i+1));
      seen.add(fund+' '+symbol);
      return {fund,symbol,weight:Number(v.replace(/%$/,''))};
    });
    A.lookThrough(bookClient(),rows);
    allocations=rows;
    K.render();
  }

  function performance() {
    const recs=S.book.recs||[];
    const rows=A.calls(recs,{},[],S.book.as_of);
    return `<div class="wr-title"><h2>Analyst performance</h2><a href="#reports" class="wr-link">All reports</a></div>
      <section class="wr-box"><div class="wr-head"><h3>Recorded calls</h3><button class="wd-btn sm" data-ws="benchmark">Compare with Nifty 50</button></div>
      <div data-performance class="pv">${performanceBody(rows)}</div>
      <p>Equal-weight price returns from recorded call prices to the closing price or current mark. Sell calls invert the move. Excludes costs, cash flows and dividends.</p>
      <small>Benchmark comparison uses dated closes over up to five years for the latest 30 distinct symbols. Target dates and adverse moves use closes only. Dates outside coverage show —.</small></section>`;
  }
  function performanceBody(rows) {
    const scored=rows.filter(r=>finite(r.ret)), closed=scored.filter(r=>r.status==='closed');
    const avg=(list,key)=>A.mean(list.map(r=>r[key]).filter(Number.isFinite));
    const ratio=list=>list.length?fmt(100*list.filter(r=>r.ret>0).length/list.length):'—';
    const groups=[...new Set(scored.map(r=>r.sector||'Other'))];
    return facts([['Closed hit rate',ratio(closed)],['Closed calls',closed.length],['Average return',pct(avg(scored,'ret'))],['Mean excess',fmt(avg(scored,'relative'),' pp')]])+
      table(['Call','Date','Status','Return','Excess','Worst move','Target reached'],rows.map(r=>[`<a class="wr-link" href="${link(r.symbol)}">${esc(r.symbol+' · '+r.action)}</a>`,esc(day(r.on_date)),esc(r.status),pct(r.ret),fmt(r.relative,' pp'),pct(r.adverse),r.hit===false?'No':r.hit?esc(day(r.hit)):'—']))+
      (groups.length?'<details><summary>By sector</summary>'+table(['Sector','Graded','Average return','Positive'],groups.map(g=>{
        const list=scored.filter(r=>(r.sector||'Other')===g);
        return [esc(g),list.length,pct(avg(list,'ret')),ratio(list)];
      }))+'</details>':'<p>No graded calls.</p>');
  }
  function reports() {
    if (period()==='performance') return performance();
    return `<div class="wr-title"><h2>Reports</h2><a class="wr-link" href="#action/archive">Research archive ${ic('trade')}</a></div>
      <section class="wr-box wj-reports"><div class="wr-head"><h3>Client portfolio reports</h3><small>Review performance, milestones and holdings · Print or save as PDF</small></div>
      ${clients().length?K.journey.roster(clients()):'<a href="#clients">Add a client to get started</a>'}</section>
      <div class="ws-report-grid">${[['reports/performance','Analyst performance','Review decisions against Nifty 50.','pulse'],['action/mri','Risk report','Check allocation and sources of risk.','users'],['action/archive','Decision replay','Revisit a dated thesis and its evidence.','clock'],['action/attribution','Attribution','Trace profit and daily impact.','pie']].map(([href,title,sub,icon])=>`<a href="#${href}" class="wr-box">${ic(icon)}<h3>${title}</h3><p>${sub}</p></a>`).join('')}</div>
      <div class="ws-panels"><section class="wr-box"><div class="wr-head"><h3>Recent research</h3><a href="#action" class="wr-link">New note ${ic('trade')}</a></div><div data-recent></div></section>
      <section class="wr-box"><h3>Client statements</h3>${clients().map(c=>`<button class="ws-line" data-act="statement" data-id="${c.id}"><span class="pv">${esc(c.name)}</span><small>Print / PDF</small>${ic('print')}</button>`).join('')||'<p>No clients yet.</p>'}</section></div>`;
  }

  function tour() {
    K.modal({title:'Wealth Desk tour',sub:'28 seconds · Sample portfolios and illustrative research',wide:true,cancel:'Done',noFocus:true,
      body:`<video class="ws-tour" playsinline muted controls preload="none" poster="wealth-tour.jpg?v=2" src="wealth-tour.mp4?v=2" aria-label="28-second Wealth Desk walkthrough with on-screen captions"> <a href="wealth-tour.mp4">Download the video</a></video>
        <p class="wd-note">Today highlights reviews and price moves. Portfolio lets you test an allocation. Clients opens the ledger. Research brings the evidence together. Reports opens a review you can share with a client.</p>`,
      wire(form) {
        const v=form.querySelector('video');
        form.closest('dialog').addEventListener('close',()=>v.pause(),{once:true});
        if (document.documentElement.dataset.motion!=='off' && !matchMedia('(prefers-reduced-motion: reduce)').matches) v.play().catch(()=>{});
      }});
  }
  document.addEventListener('click',e=>{
    const b=e.target.closest('[data-ws]');
    if (!b) return;
    if (b.dataset.ws==='tour') return tour();
    if (!live()) return;
    if (b.dataset.ws==='size') {
      selection=b.dataset.id;
      sim={target:b.dataset.symbol, weight:b.dataset.weight};
      allocations=[];
      K.go('portfolio/simulate');
    }
    if (b.dataset.ws==='draft' && S.book.access?.can_write!==false)
      K.recModal(null,false,b.dataset.symbol);
    if (b.dataset.ws==='logout') window.AltahaAuth?.signOut();
    if (b.dataset.ws==='theme') K.$('sh-theme')?.click();
    if (b.dataset.ws==='benchmark') {
      const box=document.querySelector('[data-performance]');
      const recs=S.book.recs||[];
      b.disabled=true;b.textContent='Matching dates…';
      const symbols=[...new Set(recs.slice().sort((a,b)=>b.on_date.localeCompare(a.on_date)).map(r=>r.symbol))].slice(0,30);
      prices([...symbols,'^NSEI'],'5Y',data=>{
        if (!box.isConnected) return;
        box.innerHTML=performanceBody(A.calls(recs,data,data['^NSEI'],S.book.as_of));
        b.disabled=false;b.textContent='Compare with Nifty 50';
        if (!data['^NSEI']?.length) K.toast('Benchmark history unavailable.');
      });
    }
  });
  function after() {
    if (!live()) return;
    journal.start(); refreshJournal();
    const picker=document.querySelector('select[name=portfolio]');
    if (picker) {
      picker.setAttribute('aria-label','Client portfolio');
      picker.onchange=()=>{selection=picker.value;sim={};allocations=[];K.render();};
    }
    const trade=document.querySelector('[data-simulation]');
    if (trade) {
      trade.onsubmit=e=>{e.preventDefault();simulate(trade);};
      trade.oninput=()=>{document.querySelector('[data-sim-results]').textContent='Run the scenario to update your estimates.';};
    }
    const funds=document.querySelector('[data-funds]');
    if (funds) funds.onsubmit=e=>{e.preventDefault();try {parseFunds(funds);} catch(err) {funds.querySelector('[role=alert]').textContent=err.message;}};
  }
  document.addEventListener('wealth-journal',refreshJournal);
  return {today,priorities,portfolio,reports,nav,breadcrumb,clientHeader,reset,after,tour,refreshJournal};
};
