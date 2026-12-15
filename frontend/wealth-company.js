/* Company workbench. Feed URLs only carry public security identifiers or
   document keywords. Notes, positions and forecasts never enter those URLs. */
window.AltahaCompany = function(K,H) {
  'use strict';
  const {S,ic,esc,pct,px,day,finite} = K;
  const {path,fmt,table,feed,latest,current,ready,writable,save,thesis,action,input,sourceLink,paint,facts}=H;
  const A=window.AltahaAnalysis,M=window.AltahaWealthModels;
  const ranges={'1M':22,'3M':63,'6M':126,'1Y':252,'3Y':756,'5Y':1260};
  const drafts=new Map(), segmentsDrafts=new Map(), search=new Map(), graphs=new WeakMap();
  let range='1Y', lastSymbol='';
  const sym=x=>encodeURIComponent(x.symbol);
  const more=(x,pane,name)=>`<a class="wr-link" href="${path(x.symbol)}/${pane}">${name} ${ic('trade')}</a>`;
  const price=x=>x.position?.priced?x.position.ltp:x.a.price;
  const q=x=>x.filings?.rows?.[0];
  const label=d=>/^\d{4}-\d{2}-\d{2}/.test(d||'') ? day(d) : d||'—';
  const pp=n=>finite(n)?pct(n,2).replace('%',' pp'):'—';
  const source=x=>feed('/stock/filings?ticker='+sym(x)+'&limit=60&held=1');
  const audit=x=>feed('/forensic/'+sym(x));
  function header(x,watch) {
    if (x.symbol!==lastSymbol) {range='1Y';lastSymbol=x.symbol;}
    return `<div class="ws-company"><div class="wr-id">${K.logo(x.symbol)}<div>
      <h2>${esc(x.name)}</h2><small>${esc([x.symbol,x.position?.sector||x.a.profile?.sector,x.a.profile?.industry].filter(Boolean).join(' · '))}</small></div></div>
      <div class="ws-actions">${writable()?action('watch',watch?'✓ Watching':'+ Watch',false,!ready()||x.source.pending):''}
      <button class="wd-btn sm primary" data-wr-note ${!ready()||x.source.pending?'disabled':''}>${ic('edit')} ${writable()?'Record decision':'Read decision'}</button>
      <button class="wd-ic" aria-label="Refresh data" title="Refresh data" data-act="adv-refresh">${ic('swap')}</button></div></div>`;
  }
  function performance(x) {
    const span=range==='3Y'?'5Y':range, count=ranges[range];
    const own=feed('/chart?ticker='+sym(x)+'&range='+span);
    const idx=feed('/chart?ticker=%5ENSEI&range='+span);
    let data=A.chart(own.data?.candles,idx.data?.candles,count);
    const last=x.position?.spark;
    let fallback=false;
    if (data.length<2 && last?.length>1 && last.every(p=>finite(p)&&p>0)) {
      fallback=true;
      data=last.map((p,i)=>({p,d:'Session '+(i+1),stock:100*(p/last[0]-1),index:null}));
    }
    const pending=own.pending||idx.pending;
    graphs.set(x,data);
    const final=data.at(-1), benchmark=finite(final?.index);
    const title=`<div class="wr-head"><h3>Price performance</h3><div class="ws-range">${Object.keys(ranges).map(k=>
      `<button type="button" data-range="${k}" aria-pressed="${range===k}">${k}</button>`).join('')}</div></div>`;
    if (data.length<2) return title+`<div class="ws-nochart">${pending?'Loading price history…':'No dated price history is available for this range.'}</div>`;
    const values=data.flatMap(r=>[r.stock,r.index]).filter(Number.isFinite);
    const lo=Math.min(0,...values),hi=Math.max(0,...values);
    const step=[.25,.5,1,2,5,10,20,25,50,100,200,500,1000,2000].find(n=>n*5>=hi-lo)||Math.ceil((hi-lo)/5);
    const min=Math.floor(lo/step)*step,max=Math.max(min+step,Math.ceil(hi/step)*step);
    const w=620, height=220;
    const tx=i=>i*w/(data.length-1);
    const ty=v=>height-height*(v-min)/(max-min);
    const line=key=>data.map((r,i)=>(i?'L':'M')+tx(i).toFixed(1)+' '+ty(r[key]).toFixed(1)).join(' ');
    const path1=line('stock');
    const ticks=Array.from({length:Math.round((max-min)/step)+1},(_,i)=>min+i*step);
    const axis=[0,.25,.5,.75,1].map(frac=>{
      const r=data[Math.round(frac*(data.length-1))];
      return `<small>${esc(fallback?r.d:label(r.d))}</small>`;
    }).join('');
    return title+`<div class="ws-legend"><span>${esc(x.symbol)} <b>${pct(final.stock)}</b></span>${benchmark?`<span>Nifty 50 <b>${pct(final.index)}</b></span>`:''}</div>
      <div class="ws-plot" tabindex="0" role="slider" aria-label="Daily performance. Use arrow keys to inspect values" aria-valuemin="1" aria-valuemax="${data.length}" aria-valuenow="${data.length}">
      <svg viewBox="0 0 620 220" preserveAspectRatio="none" aria-hidden="true">
        <defs><linearGradient id="ws-fill" x1="0" y1="0" x2="0" y2="1"><stop stop-color="var(--wr-teal)" stop-opacity=".18"/><stop offset="1" stop-color="var(--wr-teal)" stop-opacity="0"/></linearGradient></defs>
        ${ticks.map(v=>`<path class="ws-gridline" d="M0 ${ty(v)} H620"/>`).join('')}
        <path d="${path1}V220H0Z" fill="url(#ws-fill)"/>
        ${benchmark?`<path class="ws-index" d="${line('index')}" pathLength="1"/>`:''}
        <path class="ws-series" d="${path1}" pathLength="1"/>
      </svg>
      ${ticks.map(v=>`<span class="ws-tick" style="top:${ty(v)/height*100}%">${fmt(v,'%',2)}</span>`).join('')}
      <b class="ws-point" style="top:${ty(final.stock)/height*100}%"></b>
      <i hidden></i><output hidden></output></div>
      <div class="ws-scale">${axis}</div><small class="ws-caption">${fallback?'Holdings feed · last '+data.length+' sessions. Selected range unavailable.':
        pending?'Matching benchmark dates…':benchmark?data.length+' common closes · price return':data.length+' closes · benchmark unavailable'}</small>`;
  }

  function wireGraph(el,x) {
    const data=graphs.get(x);
    if (!el || !data) return;
    const tip=el.querySelector('output'), cursor=el.querySelector('i');
    let index=data.length-1;
    function show(i) {
      index=Math.max(0,Math.min(data.length-1,i));
      const r=data[index], frac=index/(data.length-1);
      const text=label(r.d)+' · '+(x.a.currency==='USD'?'$'+r.p:px(r.p))+' · '+pct(r.stock)+(finite(r.index)?' · Nifty '+pct(r.index):'');
      tip.hidden=cursor.hidden=false;
      tip.textContent=text;
      cursor.style.left=100*frac+'%';
      tip.style.left=100*frac+'%';
      tip.style.transform='translateX(-'+100*frac+'%)';
      el.setAttribute('aria-valuenow',index+1); el.setAttribute('aria-valuetext',text);
    }
    el.onpointermove=e=>show(Math.round((e.clientX-el.getBoundingClientRect().left)/el.clientWidth*(data.length-1)));
    el.onkeydown=e=>{
      if (['ArrowRight','ArrowLeft','Home','End'].includes(e.key)) {
        e.preventDefault();
        show(e.key==='Home'?0:e.key==='End'?data.length-1:index+(e.key==='ArrowRight'?1:-1));
      }
    };
    el.onblur=el.onpointerleave=()=>{cursor.hidden=tip.hidden=true;};
  }

  function changes(x) {
    const d=latest.get(x.symbol), evidence=d?.data.evidence, filing=source(x);
    const changes=[], last=q(x);
    const reviewed=d?.at, changedPeriod=last?.period_end && (!evidence?.period||last.period_end>evidence.period);
    if (changedPeriod) {
      for (const r of M.earnings(x.filings.rows).filter(r=>r.material).slice(0,3)) {
        const detail=finite(r.annual)||typeof r.annual==='string'?H.change(r.annual,r.pp)+' YoY':H.change(r.sequential,r.pp)+' QoQ';
        changes.push([last.label,r.name+' · '+detail,sourceLink(last.source,'Quarterly results')]);
      }
    }
    for (const f of filing.data?.rows||[]) {
      if (!f.headline || (reviewed && !(Date.parse(f.at)>Date.parse(reviewed)))) continue;
      changes.push([label(f.at),f.headline,sourceLink(f.pdf,f.category||'Filing')]);
      if (changes.length>=8) break;
    }
    const render=([t,n,l])=>`<div class="ws-event">${ic('file')}<small>${esc(t)}</small><span>${esc(n)}</span>${l}</div>`;
    return `<section class="wr-box ws-changes"><div class="wr-head"><h3>${d?'What changed since your last save':'Latest results and filings'}</h3>
      ${d?action('history','Review history'):more(x,'earnings','Earnings')}</div>
      ${changes.length?changes.slice(0,3).map(render).join('')+(changes.length>3?'<details><summary>Show all updates</summary>'+changes.slice(3).map(render).join('')+'</details>':''):
      '<p>'+(filing.pending?'Reading filings…':!filing.data?'Exchange feed unavailable.':'No matching changes in the available records.')+'</p>'}
      ${reviewed?'<small>Compared with '+esc(label(reviewed))+' · latest quarter and up to 60 cached exchange announcements</small>':''}</section>`;
  }
  function summary(x) {
    const d=current(x.symbol), e=H.capture(x,{}).evidence, ratio=x.a.ratios||{}, v=M.valuation(d.model);
    const value=v?.cases[1].value, review=K.review.company(x);
    const rev=latest.get(x.symbol), prior=review.call||(S.book.recs||[]).find(r=>r.symbol===x.symbol && r.status==='open');
    const lender=(x.score.business_model||x.a.business_model)==='lender';
    const headline=[['Market price',x.quote],['Market cap',x.a.currency==='USD'?'—':finite(ratio.market_cap)?'₹'+fmt(ratio.market_cap/1e7,' Cr',0):'—'],
      ['P/E ratio',fmt(ratio.pe??x.d?.fundamentals?.pe,'×')],lender?['ROE',x.metrics[4][1]]:['ROCE',fmt(ratio.roce)],['Debt / equity',x.metrics[7][1]]];
    return `<div class="ws-numbers">${headline.map(([k,n],i)=>`<div><small>${k}</small><b>${esc(n)}</b>${i===0 && finite(x.position?.change_pct)?`<span class="${K.tone(x.position.change_pct)}">${pct(x.position.change_pct)}</span>`:''}</div>`).join('')}</div>
      <div class="ws-focus"><section class="wr-box ws-chart">${performance(x)}</section>
      <section class="wr-box ws-case wv-case">
      <div class="wr-head"><h3>${esc(review.title)}</h3></div>
      <p class="pv">${esc(review.why)} ${esc(review.next)}</p>
      <div class="wv-intent"><b class="ws-tag">${esc(rev?'Your view · '+d.decision:prior?'Open '+prior.action+' call':'No view saved')}</b>
        <small>${rev?esc(label(rev.at)):prior?esc(label(prior.on_date)):''}</small></div>
      ${d.thesis||prior?.thesis&&prior.thesis!=='Sample call.'?`<p class="pv">${esc(d.thesis||prior.thesis)}</p>`:''}
      ${e.flags.length?`<p class="wr-warning">${esc(e.flags.join(' · '))}</p>`:''}
      ${d.next?`<p class="pv">Next · ${esc(d.next)}</p>`:''}
      <div class="ws-base"><small>${v?'Base case fair value':prior?.target?'Open call target':'Base case fair value'}</small>
      <div><strong>${px(value??prior?.target)}</strong> ${v&&price(x)>0?`<b class="${K.tone(value-price(x))}">${pct((value/price(x)-1)*100,1)} vs price</b>`:''}</div>
      ${more(x,'valuation',v?'Open valuation':'Build valuation')}</div></section></div>
      ${K.review.evidence(x)}${K.review.fit(review)}
      ${changes(x)}
      <section class="wr-box ws-company-info">
      <div class="wr-head"><h3>Business and fundamentals</h3>${more(x,'committee','Investment committee')}</div>
      ${x.a.profile?.description?`<p>${esc(x.a.profile.description)}</p>`:''}
      ${facts(x.metrics)}
      <small>${esc([x.position?.source||x.score.as_of,x.filings?.basis].filter(Boolean).join(' · '))}</small>
      ${thesis(x)}</section>`;
  }

  const fields=[['sales','Revenue · ₹ cr'],['cash','Opening cash · ₹ cr'],['debt','Debt · ₹ cr'],['equity','Opening equity · ₹ cr'],
    ['growth','Sales CAGR %'],['margin','EBITDA margin %'],['tax','Tax rate %'],['depreciation','D&A / sales %'],['capex','Capex / sales %'],
    ['working','NWC / sales %'],['interest','Interest on debt %'],['payout','Dividend payout %']];
  function projected(m,printing=false) {
    const years=A.forecast(m);
    if (!years) return '<p class="wr-warning">Enter all starting figures and assumptions. Revenue must be positive. Rates other than growth and operating margin must be between 0 and 100%.</p>';
    return `<section><h3>Five-year projection · ₹ crore</h3>
      <small>${esc(m.anchor)} · Debt held constant</small>
      ${table(['Measure',...years.map(y=>'Y'+y.year)],
        [['sales','Sales'],['ebitda','EBITDA'],['pre','Pre-tax earnings'],['profit','Net profit'],
         ['cfo','Operating cash flow'],['capex','Capital spending'],['fcf','Free cash flow'],['dividends','Dividends'],
         ['cash','Closing cash'],['other','Net operating assets'],['debt','Debt'],['equity','Equity']].map(([k,n])=>[n,...years.map(y=>fmt(y[k],'',1))]))}
      ${years.some(y=>y.cash<0)?'<p class="wr-warning">The forecast has a funding gap. Review investment and dividend assumptions.</p>':''}
      ${printing?'<p>'+esc(fields.map(([k,n])=>n+' '+m[k]).join(' · '))+'</p><p>'+esc(m.notes)+'</p>':''}</section>`;
  }
  function annual(x) {
    const feeds=['income','balance','cashflow'].map(t=>feed('/fundamentals/table?table='+t+'&symbol='+sym(x)+(t==='income'?'&freq=annual':'')+'&limit=60'));
    const series=feeds.map(f=>(f.data?.rows||[]).filter(r=>r.period_end).sort((a,b)=>b.period_end.localeCompare(a.period_end)));
    const basis=x.filings?.basis||series[0][0]?.basis;
    const rows=series.map((s,i)=>s.filter(r=>(!basis||r.basis===basis) && (i===1||!r.months||r.months===12)));
    const years=rows[0].slice(0,10).map(i=>[i,...rows.slice(1).map(series=>series.find(r=>i.period_end===r.period_end))]);
    return {basis,pending:feeds.some(f=>f.pending),years};
  }
  function segmentTable(data) {
    if (!data?.rows.length) return '';
    const sum=data.rows.reduce((n,r)=>n+r.sales,0);
    return `<h4>Segment mix · ${sourceLink(data.source,data.period)}</h4>
      ${table(['Segment','Sales · ₹ cr','Sales mix','Growth','Operating margin'],data.rows.map(r=>[esc(r.name),
        fmt(r.sales,'',1),sum?fmt(100*r.sales/sum):'—',r.prior?pct(100*(r.sales/r.prior-1),1):'—',r.sales?fmt(100*r.profit/r.sales):'—']))}
      <small>Analyst inputs. Mix uses total entered sales before eliminations. Check reporting basis and comparable periods.</small>`;
  }
  function segments(x) {
    const d=current(x.symbol).segments, draft=segmentsDrafts.get(x.symbol);
    const rows=d?.rows.map(r=>[r.name,r.prior,r.sales,r.profit].join('\t')).join('\n');
    return `<details class="wr-box ws-segments"><summary>Business segments</summary>
      <div data-segment-report>${segmentTable(d)}</div>
      ${writable()?`<form data-segments>
        <p>Paste four columns from the same filing. Use a segment name, prior year sales, current sales and operating profit in ₹ crore, separated by tabs or commas. Omit thousands separators.</p>
        <div class="wd-form">
        ${input('Period and basis','period',draft?.period??d?.period,'text','maxlength="80" required')}
        ${input('Source filing URL','source',draft?.source??d?.source,'url','maxlength="1500" required')}
        ${K.field('Reported segments',`<textarea rows="3" name="rows" maxlength="5000" placeholder="Retail, 29000, 32000, 2300" required>${esc(draft?.rows??rows??'')}</textarea>`,'','full')}</div>
        <button class="wd-btn sm" type="submit">${S.mode==='demo'?'Save in tab':'Save segment mix'}</button>
        <p role="alert"></p></form>`:d?'':'<p>No saved segments.</p>'}</details>`;
  }
  function bindSegments(form,x) {
    if (!form) return;
    const base=segmentsDrafts.get(x.symbol)?.base??latest.get(x.symbol)?.id??0;
    form.oninput=()=>segmentsDrafts.set(x.symbol,{...Object.fromEntries(new FormData(form)),base});
    form.onsubmit=async e=>{
      e.preventDefault();
      const data=Object.fromEntries(new FormData(form));
      const submit=form.querySelector('button');
      try {
        data.source=K.safeUrl(data.source.trim());
        data.period=data.period.trim();
        data.rows=A.divisions(data.rows);
        if (!data.period || !data.source || !data.rows.length) throw Error('Check the period, filing URL and rows.');
        submit.disabled=true;
        await save(x,'Segments',{segments:data},base);
      } catch (err) {form.querySelector('[role=alert]').textContent=err.message; submit.disabled=false;}
    };
  }

  function saved(symbol,action,base,id) {
    if (action==='Segments') segmentsDrafts.delete(symbol);
    if (action==='Projection') drafts.delete(symbol);
    for (const draft of [drafts.get(symbol),segmentsDrafts.get(symbol)]) {
      if (draft?.base===base) draft.base=id;
    }
  }


  function financials(x) {
    const {basis,pending,years}=annual(x);
    const [i,b]=years[0]||[];
    const first=years.length?i.label||i.period_end:'Manual inputs';
    const model=drafts.get(x.symbol)||current(x.symbol).projection||{
      sales:i?.revenue_cr,cash:b?.cash_and_equivalents_cr,debt:b?.total_borrowings_cr,equity:b?.total_equity_cr,
      growth:8,margin:i?.opm_pct??15,tax:25,capex:6,depreciation:4,working:12,interest:9,payout:20,anchor:first+' · '+(basis||'analyst basis'),notes:''};
    const metrics=[[0,'revenue','Sales'],[0,'ebitda','EBITDA'],[0,'pat','Net profit'],[2,'cfo','Cash from operations'],[2,'capex','Capital spending'],
      [2,'fcf','Free cash flow'],[2,'dividends_paid','Dividends'],[2,'share_buyback','Buybacks'],[1,'trade_receivables','Trade receivables'],
      [1,'total_assets','Assets'],[1,'total_equity','Equity'],[1,'net_debt','Net debt']];
    return `<div class="wr-stack"><section class="wr-box"><div class="wr-head"><h3>Annual financials</h3><small>${esc(basis||'Reported')} · ₹ crore · up to 10 years</small></div>
      ${years.length?table(['Financial year',...years.map(([inc])=>sourceLink(inc.source_url,inc.label||inc.period_end))],
        metrics.map(([n,k,l])=>[l,...years.map(r=>sourceLink(r[n]?.source_url,fmt(r[n]?.[k+'_cr'],'',1)))])):'<p>'+(pending?'Reading statements…':'No annual statements for this reporting basis. Use sourced opening figures below.')+'</p>'}</section>
      ${segments(x)}
      <div class="ws-projection"><form class="wr-box" data-forecast><div class="wr-head"><h3>Financial model</h3></div>
        ${(x.score.business_model||x.a.business_model)==='lender'?'<p class="wr-warning">This model is for operating companies. It does not model deposits or regulatory capital.</p>':'<p>Illustrative rates · verify the opening figures and rates before saving.</p>'}
        <div class="wd-form">${fields.map(([k,n])=>input(n,k,model[k],'number','required')).join('')}
        ${K.field('Assumption sources',`<textarea name="notes" rows="2" maxlength="1000">${esc(model.notes||'')}</textarea>`,'','full')}</div>
        <input type="hidden" name="anchor" value="${esc(model.anchor)}">
        ${writable()?`<button class="wd-btn primary" type="submit">${S.mode==='demo'?'Save in tab':'Save projection'}</button>`:''}<p role="alert"></p></form>
        <section class="wr-box"><div data-projection>${projected(model)}</div>
        <details><summary>Calculation notes</summary><p>EBITDA less depreciation and interest yields pre-tax earnings. Tax applies to positive profits. Operating cash adds depreciation and deducts incremental working capital. Cash after capex and dividends flows into the balance sheet. Net operating assets are equity plus debt less cash. This simplified industrial model excludes new financing and is unsuitable for lenders.</p></details></section></div>
        ${H.results(x)}</div>`;
  }
  function ownership(x) {
    const f=feed('/shareholding?ticker='+sym(x)+'&quarters=12'),o=f.data;
    const filings=(source(x).data?.rows||[]).filter(r=>/insider|pledge|encumbrance|SAST|acquisition of shares|related party/i.test(r.category+' '+r.headline));
    const names=[...(o?.names?.promoters||[]),...(o?.names?.public||[])];
    const last=o?.history?.at(-1);
    return `<section class="wr-box"><div class="wr-head"><h3>Ownership</h3>${last?sourceLink(last.source,last.period):''}</div>
      ${o?.split?.length?table(['Group','Share','Quarter change','Year change'],o.split.map(r=>[esc(r.label),fmt(r.pct,'%',2),pp(r.change_qoq),pp(r.change_yoy)])):
        '<p>'+(f.pending?'Reading ownership filings…':'Ownership filing unavailable.')+'</p>'}
      ${names.length?'<h4>Disclosed holders</h4>'+table(['Holder','Holding','Quarter change'],names.map(n=>[sourceLink(n.source,n.name),fmt(n.pct,'%',2),pp(n.change_qoq)])):''}
      ${o?.history?.length && o?.split?.length?'<details><summary>Ownership history</summary>'+table(['Quarter',...o.split.map(r=>esc(r.label))],o.history.slice().reverse().map(r=>[sourceLink(r.source,r.period),...o.split.map(s=>fmt(r[s.key],'% ',2))]))+'</details>':''}
      <h4>Insider, pledge and related-party disclosures</h4>
      ${filings.length?filings.map(r=>`<p>${sourceLink(r.pdf,r.headline)}</p>`).join(''):'<p>No matching records among the available exchange announcements.</p>'}
      ${more(x,'risks','Check governance risks')}</section>`;
  }
  function risks(x) {
    const f=audit(x),o=f.data||x.d?.forensic;
    return `<section class="wr-box"><div class="wr-head"><h3>Forensic accounting</h3><small>${o?.checks_run?esc(o.checks_run+' of '+o.checks_total+' checks'):'Coverage varies by issuer'}</small></div>
      <p>${esc(o?.headline || (f.pending?'Checking reported figures…':'Insufficient evidence for a forensic verdict.'))}</p>
      ${(o?.flags||[]).map(g=>`<details class="ws-flag" ${g.severity!=='pass'?'open':''}><summary><b>${esc(g.severity)}</b> ${esc(g.title)} · ${esc(g.metric)}</summary><p>${esc(g.detail)}</p><small>${esc(g.source)}</small></details>`).join('')}
      <p>Indicators for further checks. A flag alone cannot establish misconduct.</p>
      ${more(x,'financials','Inspect statements')}</section>`;
  }
  function management(x) {
    const source=feed('/wealth/evidence?symbol='+sym(x));
    const calls=source.data?.calls||[];
    return `<section class="wr-box"><div class="wr-head"><h3>Management timeline</h3><small>${calls.length} calls · up to 20 quarters</small></div>
      ${calls.length?calls.map((c,i)=>`<details class="ws-flag" ${i<2?'open':''}><summary>${esc(c.quarter)} · ${c.lines.length} extracts</summary>${c.lines.map(t=>'<p>'+esc(t)+'</p>').join('')}${sourceLink(c.url,'Read transcript')}</details>`).join(''):'<p>'+(source.pending?'Loading transcripts…':'No additional transcripts in the archive.')+'</p>'}
      <p>Compare the wording across calls and log measurable targets above. Extracts need analyst verification.</p></section>`;
  }
  function committee(x) {
    const d=current(x.symbol),v=M.valuation(d.model), f=audit(x).data||x.d?.forensic, qtr=q(x);
    const points=[['Business quality',x.metrics[4][1]+' ROE · '+x.metrics[3][1]+' net margin','financials'],
      ['Growth',x.metrics[1][1]+' revenue YoY · '+x.metrics[2][1]+' profit YoY','earnings'],
      ['Management',d.guidance.length?d.guidance.map(g=>M.outcome(M.reconcile(g,x.filings))).join(' · '):'No tracked targets','earnings'],
      ['Balance sheet',x.metrics[7][1]+' debt / equity','financials'],
      ['Governance checks',f?.headline||'Evidence pending or unavailable','risks'],
      ['Valuation',v?'Bear '+px(v.cases[0].value)+' · Base '+px(v.cases[1].value)+' · Bull '+px(v.cases[2].value):'Set valuation assumptions','valuation']];
    return `<section class="wr-box"><div class="wr-head"><h3>Investment committee</h3><b class="ws-tag">${esc(d.decision)} · ${esc(d.conviction||'Unrated')}</b></div>
      ${points.map(([k,val,pane])=>`<a class="ws-line" href="${path(x.symbol)}/${pane}"><b>${k}</b><span>${esc(val)}</span>${ic('trade')}</a>`).join('')}
      <div class="ws-panels">${[['Bull case',d.thesis,x.score.what_helped],['Bear case',d.risks,x.score.what_hurt]].map(([k,t,signals])=>
        `<div><h4>${k}</h4><p class="pv">${esc(t||'Record your assessment.')}</p>${(signals||[]).slice(0,3).map(r=>'<p>'+esc(r.label)+' · '+fmt(r.percentile,'/100')+' peer rank</p>').join('')}</div>`).join('')}</div>
      <p class="pv">Open questions · ${esc(d.next||'What would invalidate this case?')}</p>
      ${qtr?sourceLink(qtr.source,'Latest quarterly filing'):''}
      <button class="wd-btn primary sm" data-wr-note>${writable()?'Record decision':'Read decision'}</button></section>`;
  }
  function notes(x) {
    const s=search.get(x.symbol)||{};
    return `<div class="wr-stack"><section class="wr-box"><div class="wr-head"><h3>Research notebook</h3>${action('history','Decision replay')}</div>
      ${thesis(x)||'<p>No saved research yet.</p>'}
      <button class="wd-btn sm" data-wr-note>${writable()?'Edit research note':'Read research note'}</button></section>
      <section class="wr-box"><h3>Ask the filings</h3><p>Find evidence in cached reports, earnings calls and exchange disclosures. Only enter public keywords.</p>
      <form data-evidence class="wl-query"><input name="keywords" aria-label="Document keywords" required maxlength="160" value="${esc(s.query||'')}" placeholder="What changed in capital spending?"><button class="wd-btn primary sm">Find evidence</button></form>
      <div data-answers>${s.html||''}</div></section></div>`;
  }
  async function find(x,form) {
    const query=form.elements.keywords.value.trim(), box=form.parentElement.querySelector('[data-answers]');
    const state={query,html:'<p>Checking documents…</p>'};
    search.set(x.symbol,state);
    box.innerHTML=state.html;
    try {
      const r=await fetch(K.API+'/wealth/evidence?symbol='+sym(x)+'&terms='+encodeURIComponent(query),{signal:AbortSignal.timeout(20000)});
      if (!r.ok) throw Error();
      const response=await r.json();
      const financial=M.earnings(x.filings?.rows).filter(m=>query.toLowerCase().includes(m.name.toLowerCase()));
      state.html=financial.map(m=>`<p>${esc(m.name)} · ${fmt(m.current,m.pp?'%':' Cr',2)} · ${sourceLink(q(x).source,q(x).label)}</p>`).join('')+
        `<p>${Number(response.indexed)} cached documents with text · ${Number(response.documents)} sources considered</p>`+
        (response.matches.map(m=>`<section class="ws-flag">${sourceLink(m.url,m.title)} · ${m.excerpt?'Document extract':'Headline or call extract'}<p>${esc(m.text)}</p></section>`).join('')||'<p>No matching extracts. Try a product, segment or accounting term.</p>');
    } catch (_) {state.html='<p>Document search unavailable. Use the linked exchange filings.</p>';}
    if (search.get(x.symbol)===state && location.hash===path(x.symbol)+'/notes') {
      const active=document.querySelector('[data-answers]');
      if (active) active.innerHTML=state.html;
    }
  }
  function bind(target,x) {
    const tab=target.querySelector('.wl-tabs [aria-current]');
    if (tab) {
      const bar=tab.parentElement;
      const delta=tab.getBoundingClientRect().left-bar.getBoundingClientRect().left;
      if (delta<0 || delta+tab.offsetWidth>bar.clientWidth) bar.scrollLeft+=delta-18;
    }
    wireGraph(target.querySelector('.ws-plot'),x);
    target.querySelectorAll('[data-range]').forEach(b=>b.onclick=()=>{range=b.dataset.range;paint();});
    const ask=target.querySelector('[data-evidence]');
    if (ask) {
      ask.oninput=()=>search.set(x.symbol,{query:ask.elements.keywords.value});
      ask.onsubmit=e=>{e.preventDefault();find(x,ask);};
    }
    bindSegments(target.querySelector('[data-segments]'),x);
    const model=target.querySelector('[data-forecast]');
    if (!model) return;
    const base=drafts.get(x.symbol)?.base??latest.get(x.symbol)?.id??0;
    function read() {
      const item=Object.fromEntries(new FormData(model));
      fields.forEach(([k])=>{item[k]=item[k]===''?null:Number(item[k]);});
      return item;
    }
    model.oninput=()=>{
      const m=read();
      drafts.set(x.symbol,{...m,base});
      target.querySelector('[data-projection]').innerHTML=projected(m);
    };
    model.onsubmit=async e=>{
      e.preventDefault();
      const projection=read();
      if (!writable()||!A.forecast(projection)) return;
      const submit=model.querySelector('button');
      submit.disabled=true;
      try {await save(x,'Projection',{projection},base);}
      catch (err) {model.querySelector('[role=alert]').textContent=err.message; submit.disabled=false;}
    };
  }
  return {header,summary,financials,ownership,risks,committee,notes,bind,management,projected,segmentTable,saved,
    reset(){drafts.clear();segmentsDrafts.clear();search.clear();range='1Y';lastSymbol='';}};
};
