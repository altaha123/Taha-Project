/* Research uses the desk's full holdings list, including positions outside
   the top 40 exposures. Only public data is cached, keyed by ticker. */
window.AltahaWealthResearch = function (K, advisor, printHtml) {
  'use strict';
  const { S, esc, ic, px, pct, short, signed, num, finite, tone, day, plural } = K;
  const cache = new Map();
  const isFund = symbol => /^MF:/i.test(symbol);
  const path = (...symbols) => '#action' + symbols.map(s => '/' + encodeURIComponent(s)).join('');
  const stock = (sym, pane, text) => '<a class="wr-link" target="_blank" rel="noopener" href="stock.html?ticker=' +
    encodeURIComponent(sym) + '&amp;pane=' + pane + '">' + text + ' ' + ic('trade') + '</a>';
  const fmt = (n, unit = '%', dp = 1) => finite(n) ? Number(n).toLocaleString('en-IN', {maximumFractionDigits:dp}) + unit : '—';
  const cr = n => finite(n) ? fmt(n / 1e7, '', 2) : '—';
  let asset = 'all', order = 'review', verdict = '', shock = -10;
  const dossiers = () => new Map((advisor().radar?.dossiers || []).map(d => [d.symbol, d]));

  const lab = window.AltahaWealthLab(K,{paint,path,fmt,options,sourceLink,facts,results,printHtml});

  function selected() {
    const parts = location.hash.split('/').slice(1, 3);
    if (['watch','archive','attribution'].includes(parts[0])) return [];
    if (['earnings','valuation','fit','financials','ownership','risks','notes','committee'].includes(parts[1])) parts.pop();
    try {
      return [...new Set(parts.map(s => decodeURIComponent(s).toUpperCase().replace(/\.(NS|BO)$/, ''))
        .filter(s => /^[A-Z0-9&.:-]{1,32}$/.test(s)))];
    } catch (_) { return []; }
  }

  function rows(items, brief) {
    if (!items.length) return '<p class="wr-empty">No positions here. Search for a company or change the filters.</p>';
    const prompts = brief ? null : new Map(K.review.list().map(r=>[r.position.symbol,r]));
    const showDay = !brief && order === 'day';
    const showLoss = !brief && order === 'loss';
    return '<div class="wr-list' + (brief ? ' brief' : '') + '">' +
      '<div class="wr-row wr-label"><span>Holding</span><span class="wr-trend">Trend</span><span>' + (showDay ? 'Impact' : showLoss ? 'P&amp;L' : 'Today') + '</span>' +
      '<span>Value</span>' + (brief ? '' : '<span class="wr-wide">Weight</span><span class="wr-wide">P&amp;L %</span><span class="wr-signal">Review</span>') + '</div>' +
      items.map(r => {
        const prompt = prompts?.get(r.symbol);
        const fund = isFund(r.symbol);
        const priced = r.priced !== false;
        return '<a class="wr-row" href="' + path(r.symbol) + '">' +
          '<span class="wr-id">' + K.logo(r.symbol) + '<span><b>' + esc(fund ? r.name || r.symbol : r.symbol) + '</b>' +
          '<small>' + esc(plural(r.holders.length, 'client') + ' · ' + (r.sector || r.name || r.symbol)) + '</small></span></span>' +
          '<span class="wr-trend" style="--a:var(--wr-teal)">' + K.spark(r.spark) + '</span>' +
          '<span class="' + (showDay || showLoss ? 'pv ' : '') + tone(showDay ? r.day : showLoss ? r.pnl : r.change_pct) + '">' +
          (showDay ? signed(priced && finite(r.change_pct) ? r.day : null, 0) : showLoss ? signed(priced ? r.pnl : null, 0) : pct(r.change_pct)) +
          '</span><span class="pv">' + short(r.value) +
          (!priced ? '<small>At cost</small>' : '') + '</span>' +
          (brief ? '' : '<span class="wr-wide">' + fmt(r.weight) + '</span><span class="wr-wide ' + tone(priced ? r.pnl_pct : null) + '">' +
            (priced ? pct(r.pnl_pct, 1) : '—') + '</span><span class="wr-signal' + (prompt?.rank ? '' : ' empty') + '">' + esc(prompt?.rank ? prompt.title : 'Monitor') + '</span>') + '</a>';
      }).join('') + '</div>';
  }

  function overview() {
    const positions = K.positions();
    return '<section class="wr-box"><div class="wr-head"><h3>Top holdings</h3>' +
      '<a href="#action" class="wr-link">Research all ' + ic('trade') + '</a></div>' +
      rows(positions.slice(0, 5), true) + '</section>';
  }

  function options(pairs, active) {
    return pairs.map(([k, name]) => '<option value="' + esc(k) + '"' + (k === active ? ' selected' : '') + '>' + esc(name) + '</option>').join('');
  }

  function holdings(list, ad) {
    const ds = dossiers();
    const views = new Map([['', 'All model views']]);
    ds.forEach(d => { if (d.verdict) views.set(d.verdict, d.verdict_label); });
    if (!views.has(verdict) && !ad.radarBusy) verdict = '';
    const filtered = list.filter(r => (asset === 'all' || isFund(r.symbol) === (asset === 'mf')) &&
      (!verdict || ds.get(r.symbol)?.verdict === verdict));
    if (order === 'review') {
      const rank = new Map(K.review.list().map(r=>[r.position.symbol,r.rank]));
      filtered.sort((a,b)=>rank.get(b.symbol)-rank.get(a.symbol));
    }
    if (order === 'day') filtered.sort((a,b) => Math.abs(num(b.day)) - Math.abs(num(a.day)));
    if (order === 'loss') filtered.sort((a,b) => (a.priced ? a.pnl : Infinity) - (b.priced ? b.pnl : Infinity));
    if (order === 'name') filtered.sort((a,b) => a.symbol.localeCompare(b.symbol));
    if (order === 'clients') filtered.sort((a,b) => b.holders.length - a.holders.length);
    return '<section class="wr-box"><div class="wr-head"><h3>Client holdings <small>· ' + filtered.length + '</small></h3>' +
      '<div class="wr-controls"><select aria-label="Asset type" data-wr="asset">' + options([['all','All assets'],['stocks','Stocks'],['mf','Mutual funds']], asset) + '</select>' +
      (ds.size ? '<select aria-label="Model view" data-wr="verdict">' + options([...views], verdict) + '</select>' : '') +
      '<select aria-label="Sort holdings" data-wr="order">' + options([['review','Priority checks'],['value','Largest positions'],['day','Largest daily impact'],['loss','Lowest ₹ P&L'],['clients','Most clients'],['name','Symbol A–Z']], order) + '</select></div></div>' +
      rows(filtered, false) + '</section><p class="wd-note">As of ' + esc(day(S.book.as_of)) +
      '. Weight uses total portfolio value including cash. Model views reflect the whole desk. Check each client’s circumstances separately.</p>';
  }

  function view() {
    const [sym, other] = selected();
    const compare = sym && !isFund(sym) && !other;
    if (['archive','attribution'].includes(location.hash.split('/')[1])) return '<div data-wr-body></div>';
    return '<div class="wr-searchbar">' + (sym ? '<a class="wr-link" href="#action">' + ic('back') + 'Holdings</a>' : '') +
      '<form class="wr-search" role="search" autocomplete="off">' + ic('search') +
      '<input type="search" aria-label="Find a stock or fund" placeholder="Search by company or ticker" maxlength="90" required>' +
      '<button type="submit" class="wr-link">Open ' + ic('trade') + '</button>' +
      '<div class="wr-results" hidden></div></form>' +
      (compare ? '<button class="wd-btn sm" type="button" data-wr-compare aria-pressed="false">' + ic('swap') + 'Compare</button>' : '') +
      (other ? '<a class="wr-link" href="' + path(sym) + '">End comparison</a>' : '') + '</div>' +
      '<div data-wr-body></div>';
  }

  function suggest(form) {
    const q = form.querySelector('input').value.trim().toUpperCase();
    const results = form.querySelector('.wr-results');
    results.hidden = !q;
    if (!q) { results.innerHTML = ''; return; }
    const [sym] = selected();
    const compare = form.dataset.compare === 'yes';
    const matches = new Map();
    for (const row of [...K.positions(), ...(S.uni || [])]) {
      const code = String(row.symbol || row.s || ''), name = String(row.name || row.n || '');
      if (!code || !/^[A-Z0-9&.:-]{1,32}$/i.test(code) || (compare && (code === sym || isFund(code)))) continue;
      const rank = code === q ? 0 : code.startsWith(q) ? 1 : name.toUpperCase().includes(q) ? 2 : 3;
      if (rank < 3 && !matches.has(code)) matches.set(code, {code, name, rank});
    }
    if (/^[A-Z0-9&.-]{1,20}$/.test(q) && !matches.size && (!compare || q !== sym))
      matches.set(q, {code:q, name:'Look up ticker'});
    results.innerHTML = [...matches.values()].sort((a,b) => a.rank - b.rank).slice(0, 7).map(r =>
      '<a href="' + (compare ? path(sym, r.code) : path(r.code)) + '"><b>' + esc(r.code) + '</b><span>' + esc(r.name) + '</span></a>'
    ).join('') || '<p class="wr-empty">' + (compare && q === sym ? 'Choose a different stock.' : 'No match. Try an exchange ticker.') + '</p>';
  }

  // Never send client names, quantities or desk identifiers to the stock APIs.
  function data(symbol) {
    if (isFund(symbol)) return {};
    let entry = cache.get(symbol);
    if (entry && Date.now() - entry.at < 300000) return entry;
    entry = {at:Date.now(), pending:2};
    cache.set(symbol, entry);
    if (cache.size > 32) cache.delete(cache.keys().next().value);
    for (const key of ['analyze','fundamentals']) {
      const controller = new AbortController();
      const timeout = setTimeout(() => controller.abort(), 30000);
      fetch(K.API + '/' + key + '?ticker=' + encodeURIComponent(symbol) + (key === 'fundamentals' ? '&quarters=8' : ''),
        {signal:controller.signal}).then(r => r.ok ? r.json() : null)
        .then(result => { if (result && result.available !== false) entry[key] = result; })
        .catch(() => { /* Individual sources can fail independently. */ })
        .finally(() => {
          clearTimeout(timeout);
          entry.pending--;
          if (cache.get(symbol) === entry && selected().includes(symbol)) paint();
        });
    }
    return entry;
  }

  function snapshot(symbol, positions, ds) {
    const position = positions.find(r => r.symbol === symbol);
    const d = ds.get(symbol);
    const source = data(symbol);
    const a = source.analyze || {}, ratios = a.ratios || {}, score = a.altaha_score_v4 || {};
    const filings = source.fundamentals, q = filings?.rows?.[0], f = d?.fundamentals || {};
    const fund = isFund(symbol);
    const price = position?.priced ? position.ltp : a.price;
    const quote = position?.priced ? px(price) : finite(price) ? (a.currency === 'USD' ? '$' + price : px(price)) : '—';
    const name = position?.name || a.name || filings?.company || d?.name || symbol;
    function growth(key, fallback) {
      if (!q) return pct(fallback,1);
      const delta = q.yoy?.[key];
      if (delta?.kind === 'loss_to_profit') return 'Back to profit';
      if (delta?.kind === 'profit_to_loss') return 'Now in loss';
      return pct(delta?.pct,1);
    }
    const lender = (score.business_model || a.business_model) === 'lender';
    return {symbol, position, name, d, fund, quote, score, a, source, filings,
      metrics: [
        ['Reporting period', q?.label || q?.period_end || f.period || '—'],
        ['Revenue YoY', growth('revenue', f.revenue_yoy_pct)],
        ['Net profit YoY', growth('pat', f.pat_yoy_pct)],
        ['Net margin', fmt(q ? q.ratios?.net_margin_pct : f.net_margin_pct)],
        ['Return on equity', fmt(ratios.roe ?? f.roe_pct)],
        ['P/E', fmt(ratios.pe ?? f.pe, '×')],
        ['P/B', fmt(ratios.price_to_book, '×')],
        ['Debt / equity', lender ? 'N/A' : fmt(ratios.debt_to_equity ?? f.debt_equity_x, '×', 2)]
      ]};
  }

  function facts(pairs) {
    return '<dl class="wr-facts">' + pairs.map(([k,v]) => '<div><dt>' + esc(k) + '</dt><dd>' + esc(v) + '</dd></div>').join('') + '</dl>';
  }

  function sourceLink(url, label) {
    const safe = K.safeUrl(url);
    return safe ? '<a class="wr-link" href="' + esc(safe) + '" target="_blank" rel="noopener noreferrer">' + esc(label) + ic('trade') + '</a>' : esc(label);
  }

  // Use the filing's own comparison period. Four positions back is unreliable
  // for companies with gaps in their reporting history.
  function quarterChange(x) {
    const rows = x.filings?.rows || [], latest = rows[0];
    if (!latest?.yoy_against) return '';
    const prior = rows.find(q => q.label === latest.yoy_against);
    if (!prior) return '';
    const before = prior.ratios?.net_margin_pct, now = latest.ratios?.net_margin_pct;
    if (!finite(before) || !finite(now)) return '';
    const delta = Math.round((now - before) * 100) / 100;
    const movement = !delta ? 'was unchanged' : (delta > 0 ? 'rose ' : 'fell ') + fmt(Math.abs(delta), ' percentage points', 2);
    return '<p class="wr-change">Net margin ' + movement + ' from ' + fmt(before, '%', 2) + ' in ' +
      esc(prior.label) + ' to ' + fmt(now, '%', 2) + ' in ' + esc(latest.label) + '.</p>';
  }

  function results(x) {
    const quarters = (x.filings?.rows || []).slice(0, 8);
    if (!quarters.length) return '';
    const latest = quarters[0];
    const metrics = [['Revenue', r => cr(r.values?.revenue)], ['Net profit', r => cr(r.values?.pat)],
      ['Net margin', r => fmt(r.ratios?.net_margin_pct)], ['EPS (₹)', r => fmt(r.values?.eps_basic, '', 2)]];
    return '<section class="wr-box"><div class="wr-head"><h3>Quarterly results</h3><small>₹ crore · ' +
      esc(x.filings.basis || 'Reported') + '</small></div>' + quarterChange(x) + '<div class="wr-scroll" tabindex="0" role="region" aria-label="Quarterly filings"><table><thead><tr><th>Period</th>' +
      quarters.map(q => '<th>' + sourceLink(q.source, q.label || q.period_end) + '</th>').join('') + '</tr></thead><tbody>' +
      metrics.map(([label, get]) => '<tr><th>' + label + '</th>' + quarters.map(q => '<td>' + esc(get(q)) + '</td>').join('') + '</tr>').join('') +
      '</tbody></table></div><small>Latest filing · ' + esc(latest.filed_at || latest.period_end) + ' · ' + esc(latest.audited || 'Audit status unknown') + '</small></section>';
  }

  function evidence(x) {
    const s = x.score;
    const f = x.d?.forensic;
    const groups = [['Strengths', s.what_helped], ['Weaknesses', s.what_hurt]];
    const lines = groups.map(([title, factors]) => {
      const list = (factors || []).filter(y => y.label && finite(y.percentile)).slice(0, 3);
      return list.length ? '<div><h4>' + title + '</h4>' + list.map(y =>
        '<p>' + esc(y.label) + ' <b>' + fmt(y.percentile, '', 0) + '/100</b>' +
        (finite(y.peer_count) ? '<small> · ' + num(y.peer_count) + ' peers</small>' : '') + '</p>').join('') + '</div>' : '';
    }).join('');
    const caution = f && ['TRAP','CAUTION'].includes(f.verdict) ? '<p class="wr-warning">' + esc(f.headline || f.verdict) + '</p>' : '';
    const limits = s.data_quality?.confidence_reasons || [];
    return '<section class="wr-box"><div class="wr-head"><h3>Peer ranks</h3>' + stock(x.symbol, 'scores', 'Score details') + '</div>' +
      (lines ? '<small>Percentile by factor · ' + esc(day(s.as_of)) + '</small><div class="wr-evidence">' + lines + '</div>'
        : '<p class="wd-muted">' + (x.source.pending ? 'Checking peer data…' : 'Peer ranks unavailable.') + '</p>') +
      caution + (limits.length ? '<p class="wr-warning">' + esc(limits.join(' · ')) + '</p>' : '') + '</section>';
  }

  function exposure(x) {
    const p = x.position;
    if (!p) return '<section class="wr-box"><h3>Client exposure</h3><p>No open position on this desk.</p></section>';
    return '<section class="wr-box"><div class="wr-head"><h3>Client exposure</h3><small>' + fmt(p.weight) + ' of book</small></div>' +
      '<div class="wr-exposure"><b class="pv">' + K.inr(p.value,0) + '</b><span class="' + tone(p.pnl_pct) + '">' +
      (p.priced ? pct(p.pnl_pct) + ' P&amp;L' : 'At cost') + '</span></div>' +
      (p.priced ? '<label class="wr-shock">Price scenario<select data-wr="shock" aria-label="Price scenario">' +
        options([-20,-10,-5,5,10,20].map(n => [n, pct(n,0)]), shock) + '</select><b class="pv">' + signed(p.value * shock / 100, 0) + '</b></label>' : '') +
      '<div class="wr-holder wr-label"><span>Client</span><span>Weight</span><span>' + (p.priced ? 'Impact' : 'Cost') + '</span></div>' +
      p.holders.map(h => '<a class="wr-holder" href="#client/' + num(h.id) + '"><span class="pv">' + esc(h.name) +
        '<small>' + K.qty(h.qty) + ' at ' + px(h.avg) + '</small></span><span>' + fmt(h.weight) + '</span><span class="pv">' +
        (p.priced ? signed(h.value * shock / 100, 0) : short(h.value)) + '</span></a>').join('') +
      (p.priced ? '<small>Change in value if only this price moves. Excludes taxes and costs.</small>' : '') + '</section>';
  }

  function calls(x) {
    const prior = (S.book.recs || []).filter(r => r.symbol === x.symbol && r.status === 'open');
    const canWrite = S.book.access?.can_write !== false;
    if (x.fund || (!canWrite && !prior.length)) return '';
    return '<section class="wr-box"><div class="wr-head"><h3>Open calls</h3>' +
      (canWrite ? '<button class="wr-link" data-wr-draft>' + ic('plus') + 'Draft call</button>' : '') + '</div>' +
      (prior.length ? prior.map(r => '<p class="wr-call pv"><b>' + esc(r.action) + ' · ' + px(r.price) + '</b> · ' + esc(day(r.on_date)) +
        '<br>' + esc(r.thesis && r.thesis!=='Sample call.' ? r.thesis : 'No thesis recorded.') + '</p>').join('') : '<small>No open calls for this symbol.</small>') + '</section>';
  }

  function detail(x) {
    const {symbol, d, position:p, fund, source} = x;
    const model = d ? '<section class="wr-box"><div class="wr-head"><h3>Model view</h3><small>' + esc(day(advisor().radar.as_of)) + '</small></div>' +
        '<b>' + esc(d.verdict_label) + '</b><p>' + esc(d.reasons?.[0] || d.action_headline) + '</p>' +
        '<button class="wr-link" data-act="adv-report" data-sym="' + esc(symbol) + '">Full report &amp; memo ' + ic('trade') + '</button></section>' : '';
    if (!fund) {
      const links = '<div class="wr-links">' + [['info','Company page'],['chart','Chart'],['funda','Financials'],['peers','Peers'],['owners','Ownership'],['news','Filings']].map(([id, label]) => stock(symbol, id, label)).join('') + '</div>';
      const update = !source.pending && (!source.analyze || !x.filings?.rows?.length)
        ? '<p class="wr-warning">' + (!source.analyze ? 'Stock analysis unavailable. ' : '') +
          (!x.filings?.rows?.length ? 'Quarterly filings unavailable. ' : '') + 'Check the symbol or refresh data.</p>' : '';
      return lab.summary(x) + '<div class="wr-grid wr-detail"><div class="wr-stack">' +
        update + results(x) + evidence(x) + '</div><div class="wr-stack">' +
        exposure(x) + calls(x) + model + links + '</div></div>';
    }
    const note = '<button type="button" class="wr-link" data-wr-note' + (source.pending || !lab.ready() ? ' disabled' : '') + '>' + ic('edit') + 'Research note</button>';
    const metrics = [['Plan',d?.plan_type || 'Unknown'],['NAV date',p?.navDate || '—'], ['Average cost',px(p?.avg)],['Units',K.qty(p?.qty)]];
    const review=K.review.company(x);
    const news = (d?.news || []).map(n => '<p><small>' + esc(n.category) + '</small><br>' + sourceLink(n.url, n.headline) + '</p>').join('');
    return '<div class="wr-grid wr-detail"><div class="wr-stack"><section class="wr-box"><div class="wr-head"><div class="wr-id">' +
      K.logo(symbol) + '<span><h3>' + esc(symbol) + '</h3><small>' + esc(x.name) + '</small></span></div><strong>' + x.quote + '</strong></div>' +
      '<small>' + esc([p?.sector || x.a.profile?.sector, p?.priced ? p.source : '', p?.priced ? day(S.book.as_of) : x.score.as_of].filter(Boolean).join(' · ')) + '</small>' +
      (p?.spark?.length > 1 && p.priced ? '<div class="wr-price">' + K.spark(p.spark) + '<small>Last ' + p.spark.length + ' sessions</small></div>' : '') +
      (review.rank ? '<div class="wv-fund"><b>'+esc(review.title)+'</b><p class="pv">'+esc(review.why)+' '+esc(review.next)+'</p></div>' : '') +
      facts(metrics) + (source.pending ? '<small role="status">Checking market data and filings…</small>' : '') + '<div class="wr-actions">' + note + '</div></section></div><div class="wr-stack">' + lab.thesis(x) + exposure(x) + model +
      (news ? '<section class="wr-box"><h3>News &amp; filings</h3>' + news + '</section>' : '') + '</div></div>';
  }

  function compare(xs) {
    const fields = [['Price', x => x.quote],['Score date', x => x.score.as_of || '—'],['Invest score / 100', x => fmt(x.score.invest?.final_score, '')],
      ...xs[0].metrics.map(([name], i) => [name, x => x.metrics[i][1]]),
      ['Reporting basis', x => x.filings?.basis || '—'],['Portfolio weight', x => x.position ? fmt(x.position.weight) : 'Not held'],
      ['Clients', x => x.position?.holders.length || 0]];
    return '<section class="wr-box"><div class="wr-head"><h3>Compare stocks</h3><small>' +
      (xs.some(x => x.source.pending) ? 'Loading…' : 'Missing figures are shown as —') + '</small></div>' +
      '<div class="wr-compare"><div><b>Metric</b>' + xs.map(x => '<a class="wr-link" href="' + path(x.symbol) + '">' + esc(x.symbol) + ic('trade') + '</a>').join('') + '</div>' +
      fields.map(([name, get]) => '<div><span>' + name + '</span>' + xs.map(x => '<b>' + esc(get(x)) + '</b>').join('') + '</div>').join('') +
      '</div><p class="wd-note">Check the dates, reporting basis and industry before comparing results. N/A indicates a metric that does not apply.</p></section>';
  }

  function paint() {
    const target = document.querySelector('[data-wr-body]');
    if (!target || !S.book || S.view !== 'action') return;
    lab.start();
    const focus = target.contains(document.activeElement) ? document.activeElement : null;
    const name = focus?.name, pos = focus?.selectionStart;
    const active = target.contains(document.activeElement) ? document.activeElement.dataset.wr : null;
    const scroll = target.querySelector('.wr-scroll')?.scrollLeft;
    const expanded = new Set([...target.querySelectorAll('details[open] summary')].map(el=>el.textContent));
    const list = K.positions(), ds = dossiers(), ad = advisor();
    const xs = selected().map(s => snapshot(s, list, ds));
    const status = ad.radarErr ? '<p class="wr-warning">Desk signals unavailable. ' +
      '<button class="wr-link" data-act="adv-refresh">Retry</button></p>' : ad.radarBusy ? '<p class="wd-note">Reading desk signals…</p>' : '';
    target.innerHTML = status + lab.status() + (!xs.length ? lab.list(location.hash.split('/')[1], () => holdings(list,ad)) :
      xs.length === 2 && !xs.some(x => x.fund) ? compare(xs) : lab.company(xs[0],detail));
    lab.bind(target,xs[0]);
    target.querySelectorAll('details summary').forEach(el=>{
      if (expanded.has(el.textContent)) el.parentElement.open=true;
    });
    if (name) {
      const field = target.querySelector('[name="'+CSS.escape(name)+'"]');
      field?.focus({preventScroll:true});
      if (field && pos != null) field.setSelectionRange(pos,pos);
    }
    if (scroll && target.querySelector('.wr-scroll')) target.querySelector('.wr-scroll').scrollLeft = scroll;
    if (active) target.querySelector('[data-wr="' + active + '"]')?.focus({preventScroll:true});
    target.querySelectorAll('[data-wr-note]').forEach(el=>el.onclick = () => lab.note(xs[0]));
    const draft = target.querySelector('[data-wr-draft]');
    if (draft) draft.onclick = () => K.recModal(null, false, xs[0].symbol);

  }

  function after() {
    const form = document.querySelector('.wr-search');
    if (!form) { paint(); return; }
    if (form.dataset.wired) return;
    form.dataset.wired = '1';
    const input = form.querySelector('input'), results = form.querySelector('.wr-results');
    const toggle = document.querySelector('[data-wr-compare]');
    if (toggle) toggle.onclick = () => {
      const enabled = form.dataset.compare !== 'yes';
      form.dataset.compare = enabled ? 'yes' : 'no';
      toggle.setAttribute('aria-pressed', String(enabled));
      input.placeholder = enabled ? 'Find a stock to compare' : 'Search by company or ticker';
      input.focus();
      suggest(form);
    };
    input.onfocus = () => {
      suggest(form);
      K.universe().then(() => { if (document.activeElement === input) suggest(form); });
    };
    input.oninput = () => suggest(form);
    results.onclick = e => {
      if (e.target.closest('a')) { input.value = ''; results.hidden = true; }
    };
    form.onfocusout = e => { if (!form.contains(e.relatedTarget)) results.hidden = true; };
    form.onkeydown = e => {
      if (e.key === 'Escape') results.hidden = true;
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault();
        const next = e.key === 'ArrowDown' ? e.target.nextElementSibling : e.target.previousElementSibling;
        if (e.target === input) {
          results.hidden = false;
          results.querySelector('a')?.focus();
        } else if (next) next.focus();
        else input.focus();
      }
    };
    form.onsubmit = e => {
      e.preventDefault();
      const link = results.querySelector('a');
      if (link) { results.hidden = true; input.value = ''; location.hash = link.hash; }
    };
    document.querySelector('[data-wr-body]').onchange = e => {
      const key = e.target.dataset.wr;
      if (!key) return;
      if (key === 'asset') asset = e.target.value;
      if (key === 'order') order = e.target.value;
      if (key === 'verdict') verdict = e.target.value;
      if (key === 'shock') shock = Number(e.target.value);
      paint();
    };
    paint();
  }

  return {view, after, paint, overview, journal:lab.journal, invalidate() { cache.clear(); lab.invalidate(); },
    reset() { cache.clear(); lab.reset(); asset = 'all'; verdict = ''; order = 'review'; shock = -10; }};
};
