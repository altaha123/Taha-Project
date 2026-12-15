/* Private workspace. The only requests to public data feeds are by security. */
window.AltahaWealthLab = function (K, H) {
  'use strict';
  const {S, esc, ic, field, px, pct, signed, day, finite} = K;
  const {path, fmt, options, sourceLink, facts, paint, printHtml} = H;
  const M = window.AltahaWealthModels;
  const latest = new Map(), drafts = new Map(), models = new Map(), feeds = new Map();
  const demo = () => S.mode === 'demo';
  const writable = () => demo() || S.book.access?.can_write !== false;
  const clients = () => K.clients().filter(c => c.status !== 'closed');
  const ready = () => loaded && !loadError;
  const current = symbol => latest.get(symbol)?.data || {watch:false, guidance:[], status:'Researching', decision:'Observe'};
  const num = s => s === '' || s == null ? null : Number(s);
  const today = () => K.today().slice(0,10);
  const session = () => demo() ? 'Sample desk · changes last until reload.' : writable() ? 'Saved revisions are shared with this desk.' : 'Read-only desk.';
  const choices = labels => labels.map(l => [l,l]);
  const input = (label, key, v, type='number', attrs='') => field(label,
    `<input type="${type}" name="${key}" value="${esc(v ?? '')}" ${type === 'number' ? 'step="any"' : ''} ${attrs}>`);
  const select = (label, key, items, v) => field(label, `<select name="${key}">${options(items,v)}</select>`);
  const table = (headers, rows) => `<div class="wr-scroll" tabindex="0"><table><thead><tr>${headers.map(h=>'<th>'+h+'</th>').join('')}</tr></thead>
    <tbody>${rows.map(([title,...values])=>`<tr><th scope="row">${title}</th>${values.map(v=>'<td>'+v+'</td>').join('')}</tr>`).join('')}</tbody></table></div>`;
  const action = (key, label, primary=false, disabled=false) => `<button type="button" class="${primary ? 'wd-btn primary sm' : 'wr-link'}" data-lab="${key}" ${disabled ? 'disabled' : ''}>${label}</button>`;
  const noteFields = [['thesis','Investment thesis'],['risks','Risks and contrary evidence'],['next','What to check next']];
  const scenario = ['Bear', 'Base', 'Bull'];
  let generation = 0, loaded = false, busy = false, loadError = '', history, sample, fit, attribution, watchScope;
  function reset() {
    generation++;
    companyUI?.reset();
    for (const m of [latest, drafts, models, feeds]) m.clear();
    loaded = busy = false;
    loadError = '';
    history = {q:'',symbol:'',rows:[],state:'idle'};
    sample = [];
    watchScope = 'watch';
    fit = {target:'5', risk:'', months:'36'};
    attribution = {client:'',group:'stock',period:'daily',index:''};
  }
  let companyUI;
  reset();
  const notify=()=>document.dispatchEvent(new Event("wealth-journal"));

  async function start() {
    if (loaded || busy || loadError) return;
    if (demo()) { loaded = true; return; }
    busy = true;
    const token = generation;
    try {
      const result = await K.api('/wealth/research');
      if (token !== generation) return;
      if (!Array.isArray(result.items)) throw new Error('No archive response.');
      latest.clear();
      result.items.forEach(r => latest.set(r.symbol, r));
      loaded = true;
    } catch (e) {
      if (token === generation) loadError = e.message;
    } finally {
      if (token === generation) { busy = false; paint(); notify(); }
    }
  }

  function status() {
    return loadError ? `<p class="wr-warning">Saved research unavailable. ${esc(loadError)} ${action('retry','Retry')}</p>` : '';
  }

  function feed(url) {
    const hit = feeds.get(url);
    if (hit && Date.now() - hit.at < 300000) return hit;
    const entry = {pending:true, at:Date.now()};
    feeds.set(url,entry);
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 20000);
    fetch(K.API + url, {signal:controller.signal}).then(r => r.ok ? r.json() : null)
      .then(data => { if (data?.available !== false) entry.data = data; })
      .catch(() => {}).finally(() => {
        clearTimeout(timer);
        entry.pending = false;
        if (feeds.get(url) === entry) {
          paint();
          if (url.startsWith('/watchlist/quotes?')) notify();
        }
      });
    return entry;
  }

  function change(v, pp) {
    return typeof v === 'string' ? v : finite(v) ? pct(v,1).replace('%',pp ? ' pp' : '%') : '—';
  }
  function capture(x, edit) {
    const q = x.filings?.rows?.[0], before = current(x.symbol);
    const d = {...before,...edit};
    d.guidance = d.guidance.map(g => M.reconcile(g,x.filings));
    const flags = M.flags(d,q,today());
    if (before.evidence?.basis && x.filings?.basis && x.filings.basis !== before.evidence.basis)
      flags.push('Reporting basis changed');
    const metrics = x.fund ? [['Plan',x.d?.plan_type || 'Unknown'],['NAV date',x.position?.navDate || '—']] : x.metrics;
    d.evidence = {
      name:x.name, price:x.quote, as_of:String(x.position?.priced ? S.book.as_of : x.score.as_of || ''),
      period:q?.period_end || null, basis:x.filings?.basis || '', filed:q?.filed_at || '', source:K.safeUrl(q?.source),
      metrics:Object.fromEntries(metrics), flags,
      changes:M.earnings(x.filings?.rows).filter(c=>c.material).map(c =>
        c.name + ' · ' + change(c.annual,c.pp) + ' YoY · ' + change(c.sequential,c.pp) + ' QoQ')
    };
    return d;
  }

  async function save(x, action, edit, base = latest.get(x.symbol)?.id || 0) {
    if (!writable() || !ready()) throw new Error('Wait for saved research or refresh the desk.');
    const token = generation;
    const body = {symbol:x.symbol, action, data:capture(x, edit), base};
    const r = demo() ? {...body, id:sample.length+1, author:'Sample analyst', at:new Date().toISOString()} :
      await K.api('/wealth/research', {method:'POST',body});
    if (token !== generation) return false;
    if (!r?.id || r.symbol !== x.symbol || !r.data) throw new Error('Save was not confirmed. Reload to check the archive.');
    if (demo()) sample.unshift(r);
    r.quarter = latest.get(x.symbol)?.quarter;
    r.original = latest.get(x.symbol)?.original || (action === 'Thesis' ?
      {at:r.at,thesis:r.data.thesis,decision:r.data.decision,evidence:r.data.evidence} : null);
    companyUI.saved(x.symbol,action,base,r.id);
    latest.set(x.symbol,r);
    notify();
    history = {...history,state:'idle',rows:[]};
    if (action === 'Thesis') drafts.delete(x.symbol);
    for (const map of [drafts,models]) {
      const draft = map.get(x.symbol);
      if (draft?.baseRevision === base) draft.baseRevision = r.id;
    }
    if (action === 'Valuation') models.delete(x.symbol);
    paint();
    K.toast(demo() ? 'Updated for this session.' : 'Research saved.');
    return false;
  }

  function report(r) {
    const desk = S.book.desk, b = desk.branding || {}, d = r.data, e = d.evidence;
    const palette = {gold:'var(--wr-report-gold)',green:'var(--wr-report-green)',blue:'var(--wr-report-blue)',rose:'var(--wr-report-rose)',violet:'var(--wr-report-violet)',slate:'var(--wr-report-slate)'};
    const accent = Object.hasOwn(palette,b.accent) ? palette[b.accent] : palette.green;
    const logo = K.safeUrl(b.logo_url);
    const m = d.model, v = M.valuation(m);
    const date = day(r.at.slice(0,10));
    const text = (key,label) => d[key] ? `<section><h2>${label}</h2><p>${esc(d[key])}</p></section>` : '';
    return `<article class="wr-paper">
      <header class="ph" style="border-color:${accent}"><div>
      ${logo ? `<img referrerpolicy="no-referrer" src="${esc(logo)}" alt="">` : ''}
      <b style="color:${accent}">${esc(desk.firm || desk.display_name || 'Altaha')}</b>
      <small>${esc([b.tagline,desk.reg_short,desk.registration].filter(Boolean).join(' · '))}</small></div>
      <div>${demo() ? 'Sample · ' : ''}${r.id ? 'Research record ' + r.id : 'Research draft'}<small>${esc(date)} · ${esc(desk.display_name)}</small></div></header>
      <h1>${esc(e.name)}</h1>
      <b>${esc(r.symbol)} · ${esc(e.price)} ${esc(e.as_of)} &nbsp; / &nbsp; ${esc(d.decision)} · ${esc(d.status)}</b>
      ${e.flags.length ? '<p>'+esc(e.flags.join(' · '))+'</p>' : ''}
      <div class="sum">${Object.entries(e.metrics).map(([label,val])=>`<div><small>${esc(label)}</small><b>${esc(val)}</b></div>`).join('')}</div>
      ${d.conviction && d.conviction!=='Unrated'?'<p>Conviction · '+esc(d.conviction)+'</p>':''}${text('catalyst','Catalyst or invalidation event')}${text('thesis','Investment thesis') + text('risks','Risks and contrary evidence') + text('next','What to check next')}
      ${d.review || finite(d.growth) || finite(d.margin) ? `<p>Review ${esc(d.review || 'unscheduled')} · Minimum revenue growth ${fmt(d.growth)} · Minimum net margin ${fmt(d.margin)}</p>` : ''}
      ${v ? `<section><h2>Equity valuation · ${esc(m.as_of)}</h2>
        <p>Five-year DCF · FCFE per share ${px(m.flow)} · Cost of equity ${fmt(m.rate)} · Perpetual growth ${fmt(m.terminal)} · Reference ${px(m.price)}</p>
        ${table(['Scenario','Growth','Fair value','Upside'],v.cases.map((c,i)=>[scenario[i],fmt(m[scenario[i].toLowerCase()]),px(c.value),pct((c.value/m.price-1)*100,1)]))}
        <p>Implied growth ${fmt(v.implied)} · Terminal share of base value ${fmt(v.cases[1].share)}. ${esc(m.rationale)}</p></section>` : ''}
      ${companyUI.segmentTable(d.segments)}
      ${d.projection?companyUI.projected(d.projection,true):''}
      ${e.changes.length ? '<h2>Material changes</h2><p>'+esc(e.changes.join('\n'))+'</p>' : ''}
      ${d.guidance.length ? '<h2>Management commitments</h2>'+d.guidance.map(g=>guidanceLine(g)).join('') : ''}
      ${b.footer_note ? '<p class="fine">'+esc(b.footer_note)+'</p>' : ''}
      <p class="fine">${e.source ? sourceLink(e.source,'Quarterly filing')+' · '+esc(e.basis+' · '+e.filed) : 'No linked quarterly filing'} · Altaha Screener · Analyst-entered assumptions and decisions. Verify sources, disclosures and suitability before distribution. ${esc(b.address || '')}</p>
    </article>`;
  }

  function note(x) {
    const r = latest.get(x.symbol), d = {...current(x.symbol),...drafts.get(x.symbol)};
    const edit = writable() && ready();
    const base = d.baseRevision ?? r?.id ?? 0;
    const read = form => {
      const fd = new FormData(form);
      return {thesis:fd.get('note0'),risks:fd.get('note1'),next:fd.get('note2'),status:fd.get('status'),conviction:fd.get('conviction'),catalyst:fd.get('catalyst'),
        decision:fd.get('decision'),review:fd.get('review') || null,growth:num(fd.get('growth')),margin:num(fd.get('margin'))};
    };
    K.modal({
      title:esc(x.symbol)+' · Research note', sub:session() + ' Print excludes client positions.',
      body:`<fieldset class="wd-form wl-fields" ${edit ? '' : 'disabled'}>
        ${select('Thesis status','status',choices(['Researching','Intact','Under review','Broken']),d.status)}
        ${select('Decision','decision',choices(['Observe','Buy','Hold','Reduce','Exit','Pass']),d.decision)}
        ${noteFields.map(([key,label],i)=>field(label,`<textarea rows="2" maxlength="1500" name="note${i}">${esc(d[key] || '')}</textarea>`,'','full')).join('')}
        ${select('Conviction','conviction',choices(['Unrated','Low','Medium','High']),d.conviction||'Unrated')}
        ${input('Catalyst or invalidation event','catalyst',d.catalyst,'text','maxlength="1000"')}
        ${input('Review on','review',d.review,'date')}
        ${x.fund ? '' : input('Min. revenue YoY (%)','growth',d.growth) + input('Min. net margin (%)','margin',d.margin)}
      </fieldset>`,
      extra:`<button type="button" class="wd-btn sm" data-wr-print>${ic('print')} Print / PDF</button>`,
      cancel:'Done', submit:edit ? (demo() ? 'Save in tab' : 'Save revision') : '',
      onSubmit:edit ? (_, form) => {
        if (!form.reportValidity()) throw new Error('Check the highlighted fields.');
        const data = read(form);
        if (!data.thesis.trim()) throw new Error('Add an investment thesis before saving.');
        return save(x,'Thesis',data,base);
      } : null,
      wire(form) {
        if (edit) form.oninput = () => drafts.set(x.symbol,{...read(form),baseRevision:base});
        form.querySelector('[data-wr-print]').onclick = () => printHtml(report({
          symbol:x.symbol,at:today(),data:capture(x,edit ? read(form) : {})}));
      }
    });
  }

  function thesis(x) {
    const d = current(x.symbol);
    if (!d.thesis && !d.model && !d.projection && !d.segments && !d.guidance.length) return '';
    const flags = capture(x,{}).evidence.flags;
    const v = M.valuation(d.model);
    return `<section class="wr-box wl-thesis"><div class="wr-head"><h3>${esc(d.status)} · ${esc(d.decision)}</h3>
      ${action('history','History')}</div>
      ${flags.length ? '<p class="wr-warning">'+esc(flags.join(' · '))+'</p>' : ''}
      ${d.thesis ? '<p class="pv">'+esc(d.thesis)+'</p>' : ''}
      ${d.risks ? '<p class="pv">Contrary evidence · '+esc(d.risks)+'</p>' : ''}
      ${d.catalyst ? '<p class="pv">Catalyst · '+esc(d.catalyst)+'</p>' : ''}
      ${d.projection || d.segments ? '<p><a class="wr-link" href="'+path(x.symbol)+'/financials">View saved financials</a></p>' : ''}
      ${d.next ? '<small class="pv">Next · '+esc(d.next)+'</small>' : ''}
      ${v ? '<p>Base value '+px(v.cases[1].value)+' · '+esc(day(d.model.as_of))+'</p>' : ''}
      ${d.review ? '<p>Review '+esc(day(d.review))+'</p>' : ''}${originalCase(x)}</section>`;
  }

  function originalCase(x) {
    const first = latest.get(x.symbol)?.original;
    if (!first) return '';
    const old = first.evidence;
    const lines = x.fund ? [] : x.metrics.slice(0,4).map(([label,value])=>
      [esc(label),esc(old.metrics[label] || '—'),esc(value)]);
    return `<details class="wl-original"><summary>Original case · ${esc(day(first.at.slice(0,10)))}</summary>
      <p class="pv">${esc(first.decision)} · ${esc(first.thesis)}</p>
      ${table(['','Original','Current'],[['Price',esc(old.price),x.quote], ...lines])}
      <small>Check for changes of reporting basis and share splits.</small></details>`;
  }

  function checks(r) {
    const {data:d,quarter:q} = r, e = d.evidence;
    const due = d.review && d.review <= today();
    const saved = e.flags.filter(f=>f !== 'Review due');
    if (!q || (e.period && q.period_end < e.period)) return {due,saved,live:false};
    const info = {ratios:{net_margin_pct:q.net_margin_pct},yoy:{revenue:{pct:q.revenue_yoy_pct}}};
    const flags = M.flags(d,info,today()).filter(f=>f !== 'Review due');
    if (e.period && q.period_end > e.period) flags.unshift('New results');
    if (e.basis && q.basis !== e.basis) flags.unshift('Reporting basis changed');
    return {due,saved:flags,live:true,label:q.label};
  }
  function needsReview(r) {
    const result = checks(r);
    return result.due || result.saved.length || r.data.status === 'Broken';
  }

  function attention() {
    if (!ready()) return '';
    const due = [...latest.values()].filter(needsReview);
    if (!due.length) return '';
    return `<div class="wl-due"><b>${due.length} due for review</b>
      ${due.slice(0,4).map(r=>`<a class="wr-link" href="${path(r.symbol)}">${esc(r.symbol)}</a>`).join('')}
      ${due.length>4 ? action('reviews','See all') : ''}</div>`;
  }

  function quotesFor(symbols) {
    const quotes = new Map();
    let pending = false;
    for (let i=0; i<symbols.length; i+=100) {
      const batch = feed('/watchlist/quotes?symbols='+encodeURIComponent(symbols.slice(i,i+100).join(',')));
      pending ||= batch.pending || !!batch.data?.pending?.length;
      batch.data?.rows?.forEach(q=>quotes.set(q.symbol,q));
    }
    return {quotes,pending};
  }

  // Batch the quote requests, including names outside any client portfolio.
  function watchlist() {
    const all = [...latest.values()];
    const rows = all.filter(r=>watchScope === 'all' ? r.data.thesis || r.data.watch || r.data.model || r.data.projection || r.data.segments || r.data.guidance.length :
      watchScope === 'due' ? needsReview(r) : r.data.watch)
      .sort((a,b)=>(a.data.review || '9999').localeCompare(b.data.review || '9999'));
    const held = new Map(K.positions().map(p=>[p.symbol,p]));
    const symbols = rows.map(r=>r.symbol).filter(s=>!held.has(s) && !s.startsWith('MF:')).sort();
    const {quotes,pending}=quotesFor(symbols);
    return `<section class="wr-box"><div class="wr-head"><h3>Watchlist · ${rows.length}</h3>
      <div class="wr-controls"><small>${session()}</small>
      <select data-scope aria-label="Research to show">${options([['watch','Watching'],['all','All research'],['due','Review due']],watchScope)}</select></div></div>
      ${rows.length ? rows.map(({symbol,data:d,at})=>{
        const p = held.get(symbol), e = d.evidence, q = quotes.get(symbol);
        const price = p?.priced ? p.ltp : q?.ltp;
        const {due,saved:flags,live,label:period} = checks(latest.get(symbol));
        const check = flags.length ? flags.join(' · ') : p ? 'Held' : 'Not held';
        const valuation = M.valuation(d.model);
        const upside = valuation && price > 0 ? ' · '+pct(100*(valuation.cases[1].value/price-1),1)+' to base' : '';
        const label = p?.priced ? day(S.book.as_of) : finite(price) ? (/^Dhan/.test(q.source || '') ? q.source : day(q.last_date || q.scan_date)) : 'Saved · '+day(e.as_of || at.slice(0,10));
        return `<a class="wl-entry" href="${path(symbol)}"><span><b>${esc(symbol)}</b><small>${esc(e.name)}</small></span>
          <span>${esc(d.status)} · ${esc(d.decision)}<small class="pv">${esc(d.next || d.thesis || 'Add a thesis')}</small></span>
          <span class="${due ? 'dn' : ''}">${due ? 'Review due' : 'Review'} · ${esc(d.review || 'Unscheduled')}
          <small>${esc(check+(live ? ' · '+period : ' · Saved'))}</small></span>
          <span>${finite(price) ? px(price) : esc(e.price)}<small>${esc(label+upside)}</small></span></a>`;
      }).join('') : '<p>'+(watchScope === 'due' ? 'No reviews due.' : 'Search for a company above and choose Watch. You can follow a stock before any client owns it.')+'</p>'}
      <small>${pending ? 'Quotes pending. Use Refresh data to check again. ' : ''}Checks use the latest stored quarter or the saved revision where marked. Open a company to verify filings and guidance.</small></section>`;
  }

  async function searchArchive(more=false) {
    const h = history;
    h.state = 'loading';
    const before = more && h.rows.length ? h.rows[h.rows.length-1].id : 0;
    const params = new URLSearchParams({q:h.q,symbol:h.symbol,before,on:h.on||''});
    try {
      const result = demo() ? {items:sample.filter(r => (!h.on || r.at.slice(0,10)<=h.on) && (!h.symbol || r.symbol===h.symbol) &&
        JSON.stringify(r).toLowerCase().includes(h.q.toLowerCase()))} : await K.api('/wealth/research/archive?'+params);
      if (history !== h) return;
      if (!Array.isArray(result.items)) throw new Error('Missing archive.');
      h.rows = (more ? h.rows : []).concat(result.items || []);
      h.more = result.more;
      h.state = 'ready';
    } catch (_) { h.state = 'error'; }
    if (history === h) paint();
  }

  function archive() {
    const h = history;
    if (h.state === 'idle') queueMicrotask(()=>{ if (h === history && h.state === 'idle') searchArchive(); });
    return `<section class="wr-box"><div class="wr-head"><h3>${esc(h.symbol)} Research archive</h3>
      <form class="wl-query"><input aria-label="Search research history" name="query" type="search" maxlength="150" placeholder="Ticker, thesis, author or date" value="${esc(h.input ?? h.q)}">
      <input name="on" aria-label="Decisions through date" title="Show decisions through this date (UTC)" type="date" value="${esc(h.through??h.on??'')}"><button class="wd-btn sm">Search</button>${action('clear','Reset')}</form></div>
      ${h.rows.map(r=>`<button class="wl-entry" type="button" data-revision="${r.id}">
        <span>${esc(day(r.at.slice(0,10)))}<small>${esc(r.action)} ${r.imported ? '· Imported' : ''}</small></span>
        <span><b>${esc(r.symbol)} · ${esc(r.data.decision)}</b><small class="pv">${esc(r.data.thesis || r.data.evidence.name)}</small></span>
        <span>${esc(r.data.status)}<small class="pv">${esc(r.author)}</small></span><span>View ↗</span></button>`).join('')}
      ${h.state === 'error' ? action('retryArchive','Could not load history · Retry') : h.state !== 'ready' ? '<p>Reading history…</p>' :
        h.more ? action('more','Older revisions') : h.rows.length ? '' : '<p>No matching revisions. Save a research note, valuation or commitment to build a history.</p>'}
    </section>`;
  }

  const callFeed = x => feed('/concall?ticker='+encodeURIComponent(x.symbol));
  function guidanceLine(g, i) {
    return `<section class="wl-promise"><b>${sourceLink(g.source,g.given)} · ${esc(M.measures[g.metric])} ${g.op === 'gte' ? '≥' : '≤'} ${fmt(g.target,'',2)}</b>
      <p>“${esc(g.quote)}”</p>
      <small>${esc(g.period)} · ${esc(g.basis)} · ${M.outcome(g)} ${finite(g.actual) ? '· '+sourceLink(g.filing,'Actual '+fmt(g.actual,'',2)) : ''}</small>
      ${Number.isInteger(i) && writable() ? action('edit-'+i,'Edit') : ''}</section>`;
  }

  function earnings(x) {
    const q = x.filings?.rows?.[0];
    const call = callFeed(x), c = call.data;
    const changes = M.earnings(x.filings?.rows);
    const rows = current(x.symbol).guidance.map(g=>M.reconcile(g,x.filings));
    const due = rows.filter(g=>finite(g.actual)), met = due.filter(g=>M.outcome(g)==='Met');
    const quotes = (c?.digest?.guidance || []).filter(g => g.said).slice(0,5);
    return `<div class="wr-grid"><div class="wr-stack"><section class="wr-box">
      <div class="wr-head"><h3>What changed</h3><small>${esc(q?.label || '')} · ₹ crore or %</small></div>
      ${changes.length ? table(['Metric','Reported','YoY','QoQ'],changes.map(r=>[
        (r.material ? '<span class="wl-mark" aria-label="Material change"></span>' : '')+r.name,fmt(r.current,r.pp ? '%' : '',2),
        change(r.annual,r.pp),change(r.sequential,r.pp)])) : '<p>Quarterly comparisons unavailable.</p>'}
      <small>Dots mark a swing of at least 10%, a margin move of 1 percentage point or a change of sign. YoY uses the filing’s comparison period. QoQ requires consecutive quarters.</small></section>
      ${H.results(x)}
      <section class="wr-box"><div class="wr-head"><h3>Management statements</h3>${c?.pdf ? sourceLink(c.pdf,c.quarter || 'Transcript') : ''}</div>
      ${quotes.length ? quotes.map((g,i)=>`<div class="wl-promise"><p>“${esc(g.said)}”</p><small>${esc(g.by || 'Check speaker in transcript')}</small>
        ${writable() ? action('quote-'+i,'Track statement') : ''}</div>`).join('') :
        '<p>'+(call.pending ? 'Reading transcript…' : 'No extracted guidance available. Add a sourced commitment manually.')+'</p>'}
      </section></div>
      <aside class="wr-box wl-aside"><div class="wr-head"><h3>Guidance record</h3>${writable() ? action('guidance','Add target',true) : ''}</div>
      <strong>${due.length ? met.length+' of '+due.length+' met' : 'No graded targets'}</strong>
      <p>${rows.length-due.length} pending · Only targets matched to a reported quarter and basis count. Pending targets include missing results.</p>
      ${rows.map((g,i)=>guidanceLine(g,i)).join('')}
      <small>Analyst-selected statements. Save a revision to keep the latest outcomes.</small></aside></div>`;
  }

  function commitment(x, index, quoteIndex) {
    const r = latest.get(x.symbol), rows = current(x.symbol).guidance;
    const call = callFeed(x).data;
    const quote = call?.digest?.guidance?.filter(g=>g.said)[quoteIndex];
    const g = rows[index] || {basis:x.filings?.basis,quote:quote?.said,source:quote ? call?.pdf : ''};
    K.modal({title:esc(x.symbol)+' · Management target',sub:'Confirm the statement, speaker and reporting basis against the source.',
      body:`<div class="wd-form">
        ${field('Management commitment',`<textarea rows="3" maxlength="1000" required name="quote">${esc(g.quote || '')}</textarea>`,'','full')}
        ${field('Source document',`<input name="source" type="url" required maxlength="1500" placeholder="https://" value="${esc(g.source || '')}">`,'','full')}
        ${input('Statement date','given',g.given,'date','required max="'+today()+'"')}
        ${input('Target quarter end','period',g.period,'date','required')}
        ${select('Measure','metric',Object.entries(M.measures),g.metric)}
        ${select('Reporting basis','basis',choices(['consolidated','standalone']),g.basis)}
        ${select('Test','op',[['gte','At least'],['lte','At most']],g.op)}
        ${input('Target','target',g.target,'number','required')}
      </div>`,
      submit:demo() ? 'Track in tab' : 'Save target',
      onSubmit(fd,form) {
        const item = Object.fromEntries(fd);
        item.quote = item.quote.trim();
        item.target = num(item.target);
        if (!form.reportValidity() || !item.quote || !K.safeUrl(item.source) || Math.abs(item.target)>1e9)
          throw new Error('Enter the commitment, source, dates and target.');
        if (item.given >= item.period || !/-(03-31|06-30|09-30|12-31)$/.test(item.period))
          throw new Error('Choose a quarter end after the statement date.');
        const guidance = rows.slice();
        if (guidance[index]) guidance[index] = item;
        else guidance.unshift(item);
        return save(x,'Guidance',{guidance},r?.id || 0);
      }});
  }

  function modelInputs(x) {
    const saved = current(x.symbol).model;
    return models.get(x.symbol) || saved || {price:x.position?.priced ? x.position.ltp : x.a.price,
      flow:'',bear:2,base:8,bull:14,rate:13,terminal:4,rationale:''};
  }
  function readModel(form) {
    const m = {as_of:today()};
    for (const [k,v] of new FormData(form)) m[k] = k === 'rationale' ? v : num(v);
    return m;
  }

  function valuationOutput(m) {
    const v = M.valuation(m);
    if (!v) return `<h3>Scenario values</h3><p>Enter positive cash flow and a reference price. Keep bear ≤ base ≤ bull (−95% to 200%) and cost of equity above perpetual growth.</p>`;
    const mid = v.cases[1];
    return `<div class="wr-head"><h3>Base fair value</h3><strong>${px(mid.value)}</strong></div>
      ${table(['Case','Growth','Fair value','Upside'],v.cases.map((c,i)=>[
        scenario[i],fmt(m[scenario[i].toLowerCase()]),px(c.value),pct((c.value/m.price-1)*100,1)]))}
      <h4>Reverse DCF</h4>
      <p class="wr-change">${finite(v.implied) ? 'At '+px(m.price)+', implied five-year FCFE growth is <b>'+fmt(v.implied,'%',2)+'</b> a year.' :
        'Implied growth is outside the −95% to 200% range.'}</p>
      <p>Terminal value accounts for ${fmt(mid.share)} of the base value.</p>
      <h4>Sensitivity · ₹ per share</h4>
      <small>Cost of equity down the rows, perpetual growth across the columns</small>
      ${table(['Rate ↓', ...[-1,0,1].map(n=>fmt(m.terminal+n))],[-1,0,1].map(n=>[fmt(m.rate+n), ...[-1,0,1].map(t=>
        px(M.dcf(m.flow,m.base,m.rate+n,m.terminal+t)?.value))]))}
      <details><summary>Check the base calculation</summary>
      ${table(['Year','FCFE','Present value'],mid.years.map((y,i)=>[i+1,px(y.amount),px(y.pv)]).concat([['Terminal','',px(mid.tail)]]))}
      <p>Cash flow compounds for five years. Year six cash flow divided by the spread between cost of equity and perpetual growth gives terminal value. All flows are discounted to today at year end.</p></details>`;
  }

  function valuation(x) {
    if (x.a.currency && x.a.currency !== 'INR') return '<section class="wr-box">The equity model supports INR securities only.</section>';
    const m = modelInputs(x);
    const saved = current(x.symbol).model;
    const cash = feed('/fundamentals/position?ticker='+encodeURIComponent(x.symbol));
    const rows = cash.data?.cashflow?.rows?.slice(0,3);
    return `<div class="wr-grid wl-model"><div class="wr-stack"><section class="wr-box">
      <div class="wr-head"><h3>Equity DCF</h3><small>${saved ? 'Saved '+esc(day(saved.as_of))+' · Reference '+px(saved.price) : 'Illustrative rates · set your own'}</small></div>
      <form class="wd-form wl-fields" data-model>
      ${input('Normalised FCFE / share (₹)','flow',m.flow,'number','required min="0.0001" max="10000000"')}
      ${input('Reference price (₹)','price',m.price,'number','required min="0.0001" max="100000000"')}
      ${input('Cost of equity (%)','rate',m.rate,'number','required min="0.01" max="60"')}
      ${input('Perpetual growth (%)','terminal',m.terminal,'number','required min="-10" max="15"')}
      <div class="full wl-trio">${scenario.map(s=>input(s+' CAGR (%)',s.toLowerCase(),m[s.toLowerCase()],'number','required min="-95" max="200"')).join('')}</div>
      ${field('Assumption sources and normalisation',`<textarea name="rationale" rows="2" maxlength="1000">${esc(m.rationale || '')}</textarea>`,'','full')}
      <div class="full wr-head"><small>${session()}</small>${writable() ? '<button class="wd-btn primary sm" type="submit">'+(demo() ? 'Save in tab' : 'Save valuation')+'</button>' : ''}</div>
      </form></section>
      <section class="wr-box"><details><summary>Cash flow evidence</summary><p>Use recurring free cash flow to equity after reinvestment and net borrowing, per diluted share. Check financing and exceptional items. For lenders, assess regulatory capital needs.</p>
      ${rows?.length && cash.data.unit === 'crore' ? table(['₹ crore','Operations','Capex','FCF'],rows.map(q=>[sourceLink(q.source,q.label),...['cfo','capex','fcf'].map(k=>fmt(q.values?.[k],'',1))])) :
        '<small>'+(cash.pending ? 'Checking annual filings…' : 'Annual cash flows unavailable.')+'</small>'}
      <small>Reported FCF is a starting point. The model requires your own FCFE estimate.</small></details></section></div>
      <section class="wr-box wl-aside" data-model-output aria-live="polite">${valuationOutput(m)}</section></div>`;
  }

  function fitOutput(x) {
    const target = num(fit.target), months = num(fit.months);
    if (target === null || !(target >= 0 && target <= 100 && months > 0 && months <= 600))
      return '<p>Set a target weight from 0 to 100% and a positive holding period of up to 600 months.</p>';
    const sector = x.position?.sector || x.a.profile?.sector;
    const rows = clients().filter(c=>target>0 || c.holdings.some(h=>h.symbol===x.symbol));
    return rows.map(c=>{
      const r = M.suitability(c,x.symbol,sector,target,months,fit.risk);
      return `<a class="wl-fit pv" href="#client/${c.id}"><span><b>${esc(c.name)}</b>
        <small>${esc(c.risk || 'Unclassified')} · Cash ${K.short(c.cash)}</small></span>
        <span>${fmt(r.now)} → ${fmt(target)}<small>Trade ${signed(r.amount,0)} · Sector ${fmt(r.sectorWeight)}</small></span>
        <span><b>${r.reasons.length ? 'Review' : 'Within selected limits'}</b>
        <small>${esc(r.reasons.join(' · ') || 'Verify mandate, liquidity and costs')}</small></span></a>`;
    }).join('') || '<p>No applicable clients.</p>';
  }

  function clientFit(x) {
    if (fit.symbol !== x.symbol) fit = {symbol:x.symbol, target:'5',months:'36',risk:''};
    return `<section class="wr-box"><div class="wr-head"><h3>Client fit</h3><small>Pre-trade check · cash funded · no orders</small></div>
      <form class="wl-trio" data-client-fit>
        ${input('Target portfolio weight (%)','target',fit.target,'number','min="0" max="100"')}
        ${input('Holding period (months)','months',fit.months,'number','min="1" max="600"')}
        ${select('Your stock risk assessment','risk',[['','Unassessed'],['1','Low'],['2','Moderate'],['3','High']],fit.risk)}
      </form>
      <div data-fit-output aria-live="polite">${fitOutput(x)}</div>
      <details><summary>How the limits work</summary>
      <p>A saved single-stock limit overrides the profile guide. Illustrative maximum stock / sector weights · ${Object.entries(M.limits).map(([k,v])=>k+' '+v.join('% / ')+'%').join(', ')}%. Stock risk must fit the profile. The check uses current portfolio risk, goal date, available cash and proposed concentration. Set target to zero for an exit. Trades are estimates before rounding, tax and costs. Confirm the client’s mandate independently.</p></details></section>`;
  }

  function attributionView() {
    const a = attribution, lifetime = a.period === 'lifetime';
    const series = lifetime ? {} : feed('/chart?ticker=%5ENSEI&range=1M');
    const chart = series.data;
    const matched = chart?.ticker === '^NSEI' && chart.as_of?.slice(0,10) === S.book.as_of;
    const benchmark = a.index !== '' ? num(a.index) : matched ? chart.day_change_pct : null;
    const all = clients();
    const cs = all.filter(c=>!a.client || String(c.id)===a.client);
    const sector = !lifetime && a.group === 'sector';
    const result = M.attribution(cs,benchmark,sector,lifetime);
    const sorted = result.rows, positive = sorted[0], negative = sorted[sorted.length-1];
    const measure = r => r?.excess ?? r?.move;
    const contribution = n => finite(n) ? (n>0?'+':'')+fmt(n,' bp',1) : '—';
    const driver = r => esc(r.name)+' '+(finite(r.excess) ? contribution(r.excess) : signed(r.move,0));
    const drivers = [measure(positive)>0 ? 'Largest contributor · '+driver(positive) : '',
      measure(negative)<0 ? 'Largest drag · '+driver(negative) : ''].filter(Boolean).join(' &nbsp; / &nbsp; ');
    return `<section class="wr-box"><div class="wr-head"><h3>Performance attribution</h3><small>${esc(day(S.book.as_of))}</small></div>
      <form class="wl-filters" data-attribution>
      ${select('Portfolio','client',[['','Whole desk'], ...all.map(c=>[String(c.id),c.name])],a.client)}
      ${select('Period','period',[['daily','Daily price move'],['lifetime','Since inception']],a.period)}
      ${lifetime ? '' : select('Group by','group',[['stock','Security'],['sector','Sector']],a.group)+
        input('Benchmark return (%)','index',a.index,'number','min="-100" max="1000" placeholder="'+(finite(benchmark) ? 'Nifty 50 · '+pct(benchmark) : 'Enter same-day return')+'"')}
      </form>
      <div class="pv">${lifetime ? facts([['Net profit',signed(result.total,0)],['Realised',signed(cs.reduce((s,c)=>s+c.realised,0),0)],
        ['Unrealised',signed(cs.reduce((s,c)=>s+c.unrealised,0),0)],['Dividends less charges',signed(cs.reduce((s,c)=>s+c.dividends-c.charges,0),0)]]) :
        facts([['Daily change',signed(result.total,0)],['Portfolio',pct(result.ret)], [a.index !== '' ? 'Manual benchmark' : 'Nifty 50',pct(benchmark)],['Excess',contribution(finite(result.excess) ? 100*result.excess : null)]])}
      ${result.missing ? `<p class="wr-warning">${result.missing} positions have incomplete prices. Totals include known changes only. Relative attribution unavailable.</p>` : ''}
      ${drivers ? '<p class="wr-change">'+drivers+'</p>' : ''}
      ${!lifetime && !finite(benchmark) ? '<p>'+(series.pending ? 'Checking Nifty 50…' : 'No same-date index return. Enter a comparable benchmark above to see excess contributions.')+'</p>' : ''}
      ${table(lifetime ? ['Security or item','Net P&L'] : [sector ? 'Sector' : 'Security','Start weight','₹ move','Contribution','Excess'],
        sorted.map(r=>[esc(r.name)+(r.incomplete ? ' *' : ''), ...(lifetime ? [signed(r.move,0)] :
          [fmt(r.weight),signed(r.move,0),contribution(r.bps),contribution(r.excess)])]))}</div>
      <small>${lifetime ? 'Realised sales plus unrealised gains on open lots, dividends and charges. Excludes advisory fees and tax.' :
        'Today’s quantities revalued from previous closes, including cash. Excess subtracts the benchmark return on each starting weight. 100 bp = 1 percentage point. Quote times may differ. Excludes flows, trades, charges and dividends.'}</small></section>`;
  }

  function bind(target,x) {
    if (x) companyUI.bind(target,x);
    const form = target.querySelector('[data-model]');
    if (form) {
      const base = models.get(x.symbol)?.baseRevision ?? latest.get(x.symbol)?.id ?? 0;
      form.oninput = () => {
        const data = readModel(form);
        models.set(x.symbol,{...data,baseRevision:base});
        target.querySelector('[data-model-output]').innerHTML = valuationOutput(data);
      };
      form.onsubmit = async e => {
        e.preventDefault();
        const model = readModel(form);
        if (!M.valuation(model)) return K.toast('Check growth order and discount rate.',true);
        const submit = form.querySelector('button');
        if (!submit) return;
        submit.disabled = true;
        try { await save(x,'Valuation',{model},base); }
        catch (err) { K.toast(err.message,true); submit.disabled = false; }
      };
    }
    const check = target.querySelector('[data-client-fit]');
    if (check) {
      check.onsubmit = e=>e.preventDefault();
      check.oninput = () => {
        Object.assign(fit,Object.fromEntries(new FormData(check)));
        target.querySelector('[data-fit-output]').innerHTML = fitOutput(x);
      };
    }
    const portfolio = target.querySelector('[data-attribution]');
    if (portfolio) {
      portfolio.onsubmit = e=>{ e.preventDefault(); portfolio.onchange(); };
      portfolio.oninput = e=>{
        if (e.target.name === 'index' && e.target.validity.valid) attribution.index = e.target.value;
      };
      portfolio.onchange = () => {
        if (!portfolio.reportValidity()) return;
        Object.assign(attribution,Object.fromEntries(new FormData(portfolio)));
        paint();
      };
    }
    const scope = target.querySelector('[data-scope]');
    if (scope) scope.onchange = () => { watchScope = scope.value; paint(); };
    const query = target.querySelector('.wl-query:not([data-evidence])');
    if (query) {
      query.oninput = () => { history.input = query.elements.query.value; history.through = query.elements.on.value; };
      query.onsubmit = e => {
        e.preventDefault();
        history = {q:query.querySelector('input').value.trim(),on:query.elements.on.value,symbol:history.symbol,rows:[],state:'idle'};
        paint();
      };
    }
    target.onclick = async e => {
      const btn = e.target.closest('[data-lab],[data-revision]');
      if (!btn) return;
      const key = btn.dataset.lab;
      if (btn.dataset.revision) {
        const r = history.rows.find(row=>String(row.id)===btn.dataset.revision);
        if (!r) return;
        K.modal({title:esc(r.symbol)+' · '+esc(r.action),sub:esc(r.author)+' · '+esc(r.at)+(r.imported ? ' · Imported' : ''),
          body:'<div class="wl-preview">'+report(r)+'</div>',wide:true,cancel:'Done',
          extra:'<button type="button" class="wr-link" data-open>Open company</button><button class="wd-btn primary" type="button" data-report>Print / PDF</button>',
          wire(form) {
            form.querySelector('[data-report]').onclick = ()=>printHtml(report(r));
            form.querySelector('[data-open]').onclick = ()=>{ K.closeModal(); location.hash=path(r.symbol); };
          }});
        return;
      }
      if (key === 'reviews') { watchScope = 'due'; location.hash='#action/watch'; }
      if (key === 'retry') { loadError=''; start(); }
      if (key === 'history' || key === 'clear') {
        history = {q:'',symbol:key === 'clear' ? '' : x.symbol,rows:[],state:'idle'};
        if (key === 'clear') paint();
        else location.hash = '#action/archive';
      }
      if (key === 'more' || key === 'retryArchive') searchArchive(key === 'more');
      if (!x || !writable()) return;
      if (key === 'watch') {
        btn.disabled = true;
        const watch = !current(x.symbol).watch;
        try { await save(x,watch ? 'Watch' : 'Unwatch',{watch}); }
        catch (err) { K.toast(err.message,true); btn.disabled=false; }
      }
      if (key === 'guidance') commitment(x);
      if (key.startsWith('quote-')) commitment(x,undefined,Number(key.slice(6)));
      if (key.startsWith('edit-')) commitment(x,Number(key.slice(5)));
    };
  }

  function list(view, holdings) {
    if (view === 'attribution') return attributionView();
    if (view === 'archive') return archive();
    if (view === 'watch') return ready() ? watchlist() : loadError ? '' : '<p>Reading watchlist…</p>';
    return attention()+holdings();
  }
  companyUI=window.AltahaCompany(K,{...H,table,feed,latest,current,ready,writable,save,note,thesis,capture,change,input,action,session});
  function company(x, detail) {
    const tab = location.hash.split('/')[2] || '';
    const views = {'': ['Overview',detail], financials:['Financials',companyUI.financials],
      earnings:['Earnings',x=>earnings(x)+companyUI.management(x)], valuation:['Valuation',valuation],
      ownership:['Ownership',companyUI.ownership], risks:['Risks',companyUI.risks], committee:['Committee',companyUI.committee],
      fit:['Client fit',clientFit], notes:['Notes',companyUI.notes]};
    const selected = !x.fund && Object.hasOwn(views,tab) ? tab : '';
    const watch = current(x.symbol).watch;
    return companyUI.header(x,watch)+`<div class="wl-tabs">
      ${x.fund ? '' : Object.entries(views).map(([k,[label]])=>`<a href="${path(x.symbol)+(k ? '/'+k : '')}" ${k === selected ? 'aria-current="page"' : ''}>${label}</a>`).join('')}

    </div>
    ${selected && (x.source.pending || busy) ? '<p>Reading company data…</p>' : views[selected][1](x)}`;
  }
  return {start,status,bind,company,list,thesis,note,reset,ready,summary:companyUI.summary,journal:{start,status,attention,quotesFor,showDue(){watchScope='due';location.hash='#action/watch';},retry(){loadError='';start();},rows:()=>[...latest.values()]},
    invalidate() {
      feeds.clear();
      if (!demo()) {
        loaded = false;
        loadError = '';
        history = {...history,rows:[],state:'idle'};
      }
    }};
};
