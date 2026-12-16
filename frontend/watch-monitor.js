/* Watchlist monitor. Uses the list's batched quote and fetches longer charts
   only for the selected stock. No poll per stock or synthetic data points. */
(function () {
  'use strict';

  function positive(x) { return Number.isFinite(x) && x > 0; }
  function dayOf(t) { return new Date(t + 330 * 60000).toISOString().slice(0, 10); }
  function clock(t) { return new Date(t + 330 * 60000).toISOString().slice(11, 16); }
  function live(q, now) {
    const at = Date.parse(q && q.quote_at);
    return !!(q && q.source === 'Dhan (live)' && positive(q.ltp) && !q.failed &&
      Math.abs(now - at) < 60000 && dayOf(at) === dayOf(now));
  }
  function position(q) {
    if (q.failed) return null;
    if (!positive(q.low) || !positive(q.high) || !positive(q.ltp) ||
        q.high <= q.low || q.ltp < q.low || q.ltp > q.high) return null;
    return (q.ltp - q.low) / (q.high - q.low);
  }
  function hit(q, rule, now) {
    return !!(rule && !rule.hit && positive(rule.price) && live(q, now) &&
      Date.parse(q.quote_at) > rule.created &&
      (rule.side === 'above' ? q.ltp >= rule.price : rule.side === 'below' && q.ltp <= rule.price));
  }
  function series(q, range, candles, now) {
    const intra = range === '1D' || range === '5D';
    let pts = range === '1M'
      ? (q.spark || []).map((px, i) => ({ px, day: (q.spark_dates || [])[i] }))
      : (candles || []).filter(c => c && positive(c[0]) && c[0] < 1e11).map(c => ({
          px: c[4], day: dayOf(c[0] * 1000), time: intra ? clock(c[0] * 1000) : ''
        }));
    pts = pts.filter(p => positive(p.px));
    // Preserve all historical candles. Only the last daily point can be
    // provisional. Intraday charts always show the provider's actual bars.
    if (!intra && pts.length && live(q, now)) {
      const last = pts[pts.length - 1], day = dayOf(now);
      if (last.day === day) pts.pop();
      if (last.day && last.day <= day) pts.push({ px: q.ltp, day, tick: true });
    }
    return range === '1M' ? pts.slice(-22) : pts;
  }
  if (typeof module !== 'undefined' && module.exports) {
    module.exports = { live, position, hit, series };
    return;
  }

  window.AltahaWatchMonitor = function (ctx) {
    const { S, $, esc, pct, inr, tone, get, spark, readJSON, writeJSON, who, niceDate,
      listById, paintStage, toast, isMine, copyMenu, since, refreshQuotes } = ctx;
    const wide = matchMedia('(min-width: 1000px)');
    const cache = new Map();
    const ranges = { '1D': '1DAY', '5D': '5DAY', '1M': '1M', '3M': '3M', '1Y': '1Y' };
    const chartIcon = '<svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 3v18h18M6 15l5-6 4 3 6-8"/></svg>';
    let symbol = '', range = '1M', filter = 'All', active, scope, rules = {};
    let chartPoints = [], cursor = null, events = [], selection = '', previousKey = '';
    function rulesKey() { return 'altaha-watch-levels-v1:' + encodeURIComponent(who()); }
    function syncScope() {
      if (scope === rulesKey()) return;
      scope = rulesKey();
      const saved = readJSON(scope, {});
      rules = {};
      for (const [s, rule] of Object.entries(saved || {})) {
        if (!ctx.validSym(s) || !positive(rule?.price) || !['above', 'below'].includes(rule.side)) continue;
        if (rule.hit && !Number.isFinite(Date.parse(rule.hit))) continue;
        rules[s] = rule;
      }
      events = [];
      symbol = '';
    }
    function current() { return listById(S.active) || listById('main'); }
    function source(q) {
      if (q.failed) return 'Refresh failed';
      if (!positive(q.ltp)) return 'No quote';
      if (live(q, Date.now())) return 'Live';
      if (q.source === 'Dhan (live)') return 'Stale';
      if (q.source === 'Dhan (snapshot)') return 'Snapshot';
      return q.source === 'Universe scan price' ? 'Scan' : 'Delayed';
    }
    function observe(q, prev) {
      syncScope();
      const s = q.symbol, now = Date.now(), rule = rules[s];
      if (!live(q, now)) return;
      let label = '';
      if (hit(q, rule, now)) {
        rule.hit = q.quote_at;
        rule.at = q.ltp;
        writeJSON(scope, rules);
        label = 'Alert · ' + rule.side + ' ' + inr(rule.price);
        toast(s + ' at ' + inr(q.ltp) + ' · ' + label);
      } else if (live(prev, now) && q.quote_at !== prev.quote_at) {
        if (positive(prev.high) && q.ltp > prev.high) label = 'New day high';
        else if (positive(prev.low) && q.ltp < prev.low) label = 'New day low';
        else if (positive(q.vwap) && positive(prev.vwap) && (q.ltp >= q.vwap) !== (prev.ltp >= prev.vwap))
          label = q.ltp >= q.vwap ? 'Crossed above VWAP' : 'Crossed below VWAP';
        else if (Math.abs(q.ltp / prev.ltp - 1) >= 0.005) label = pct(100 * (q.ltp / prev.ltp - 1)) + ' since last check';
      }
      if (label) {
        events.unshift({ s, label, px: q.ltp, at: Date.parse(q.quote_at) });
        events.length = Math.min(events.length, 60);
      }
    }
    function activity(l) {
      const recent = events.filter(e => l.symbols.includes(e.s) && dayOf(e.at) === dayOf(Date.now())).slice(0, 5);
      return !recent.length ? '' : '<section class="wm-events"><h4>Session activity</h4>' + recent.map(e =>
        '<button data-wl-open="' + esc(e.s) + '"><small>' + clock(e.at) + '</small><b>' + esc(e.s) + '</b>' +
        esc(e.label) + '<strong>' + inr(e.px) + '</strong></button>').join('') + '</section>';
    }
    function status(l) {
      if (!l.symbols.length) return '';
      const quotes = l.symbols.map(s => S.q[s] || {}), n = quotes.length;
      const fresh = quotes.filter(q => live(q, Date.now())).length;
      const failed = quotes.some(q => q.failed);
      const busy = l.symbols.some(s => ctx.inflight[s]);
      const label = failed ? 'Refresh failed' : !S.checked ? 'Checking prices' :
        !S.marketOpen ? 'Market closed' : fresh ? fresh + '/' + n + ' live' : 'Live feed unavailable';
      return '<div class="wm-status"><strong class="' + (fresh && !failed ? 'wm-on' : '') + '">' + label + '</strong>' +
        '<small>' + (S.checked ? 'Checked ' + clock(S.checked) + ' IST · ' + (S.marketOpen ? '20s' : '60s') : '') + '</small>' +
        '<button type="button" data-wm-refresh ' + (busy ? 'disabled' : '') + '>' + (busy ? 'Checking…' : '↻ Refresh') + '</button></div>';
    }
    function chartLink(s, full) {
      return '<a class="wm-link" href="stock.html?ticker=' + encodeURIComponent(s) + '&amp;pane=chart" target="_blank" rel="noopener" title="Open full chart for ' +
        esc(s) + '" aria-label="Open full chart for ' + esc(s) + '">' + chartIcon + (full ? ' Full chart' : '') + '</a>';
    }
    function row(r) {
      const q = r.q || {}, s = esc(r.s), pos = position(q), rule = rules[r.s];
      const tag = source(q), change = tone(q.change_pct);
      const signal = rule ? (rule.hit ? 'Alert hit' : (rule.side === 'above' ? '≥ ' : '≤ ') + inr(rule.price))
        : pos != null && pos >= .9 ? 'Near high' : pos != null && pos <= .1 ? 'Near low'
        : positive(q.vwap) ? (q.ltp > q.vwap ? 'Above VWAP' : q.ltp < q.vwap ? 'Below VWAP' : 'At VWAP') : '—';
      return '<div class="wm-row" data-sym="' + s + '">' +
        '<button class="wm-stock" data-wl-open="' + s + '" aria-label="View ' + s + ' chart and details" aria-pressed="' + (symbol === r.s) + '">' +
        '<div><b>' + s + '</b><small>' + esc(q.name || q.sector || '—') + '</small></div>' +
        '<div class="wm-trend">' + spark(q, 80, 26) + '</div>' +
        '<div><b class="' + (S.flash[r.s] ? 'wm-flash ' + S.flash[r.s] : '') + '">' + inr(q.ltp) + '</b>' +
        '<small class="' + (tag === 'Live' ? 'wm-on' : '') + '">' + tag + '</small></div>' +
        '<div><strong class="wm-change ' + change + '">' + pct(q.change_pct) + '</strong></div>' +
        '<div class="wm-signal">' + esc(signal) +
        (pos == null ? '' : '<i class="wm-meter"><i style="left:' + pos * 100 + '%"></i></i>') + '</div>' +
        '</button>' + chartLink(r.s) + '</div>';
    }
    function board(l, rows) {
      syncScope();
      if (active !== l.id) { active = l.id; filter = 'All'; symbol = ''; }
      if (filter === 'Alerts' && !rows.some(r => rules[r.s]) && $('wm-dialog').open) filter = 'All';
      const filters = {
        All: () => true, Gainers: r => r.q && r.q.change_pct > 0, Losers: r => r.q && r.q.change_pct < 0,
        '±2%': r => r.q && Math.abs(r.q.change_pct) >= 2,
        'Near high': r => position(r.q || {}) >= .9,
        'Near low': r => { const p = position(r.q || {}); return p != null && p <= .1; },
        Alerts: r => !!rules[r.s]
      };
      const shown = rows.filter(filters[filter]);
      if (!$('wm-dialog').open && !shown.some(r => r.s === symbol)) symbol = (shown.find(r => r.q && r.q.ltp) || shown[0] || {}).s || '';
      return '<div class="wm-layout"><div class="wm-left">' + activity(l) + '<div class="wm-board">' +
        '<div class="wm-filters" role="group" aria-label="Filter stocks">' + Object.keys(filters).map(f =>
          '<button data-wm-filter="' + f + '" aria-pressed="' + (f === filter) + '">' + f + ' <small>' +
          rows.filter(filters[f]).length + '</small></button>').join('') + '</div>' +
        '<div class="wm-head"><div><div>Stock</div><div class="wm-trend">30 closes</div><div>Last price</div><div>Day %</div>' +
        '<div class="wm-signal" title="Near high and low mean the outer 10% of the day’s range">Day range</div></div><small>Chart</small></div>' +
        (shown.length ? shown.map(row).join('') : '<p class="wm-msg">No matches. <button data-wm-filter="All">Show all stocks</button></p>') +
        '</div></div><aside id="wm-dock" aria-label="Selected stock"></aside></div>';
    }

    function graph() {
      const el = $('wm-plot');
      if (!el || !symbol) return;
      const q = S.q[symbol] || {}, key = symbol + '/' + range, now = Date.now();
      let entry = cache.get(key);
      if (range !== '1M' && (!entry || (!entry.loading && now - entry.at >= (range.endsWith('D') ? 60000 : 300000)))) {
        entry = { at: now, loading: true, data: entry && entry.data };
        if (cache.size >= 24) cache.delete(cache.keys().next().value);
        cache.set(key, entry);
        get('/chart?ticker=' + encodeURIComponent(symbol) + '&range=' + ranges[range], 18000).then(d => {
          Object.assign(entry, {loading: false, data: d, at: Date.now()});
          if (symbol + '/' + range === key && cache.get(key) === entry) graph();
        });
      }
      const pts = series(q, range, entry && entry.data && entry.data.candles, now);
      if (pts.length < 2) {
        el.innerHTML = '<p class="wm-msg">' + (entry && entry.loading ? 'Loading chart…' :
          range.endsWith('D') ? 'Intraday history unavailable. <button data-wm-range="1M">See daily closes</button>' :
          'Price history unavailable.') + '</p>';
        return;
      }
      const lo = Math.min(...pts.map(p => p.px)), hi = Math.max(...pts.map(p => p.px));
      const last = pts[pts.length - 1], first = pts[0];
      const gain = (last.px / first.px - 1) * 100;
      const color = gain > 0 ? 'var(--gain)' : gain < 0 ? 'var(--loss)' : 'var(--text-secondary)';
      chartPoints = pts.map((p, i) => ({
        x: +(4 + 392 * i / (pts.length - 1)).toFixed(2),
        y: hi === lo ? 80 : +(143 - 126 * (p.px - lo) / (hi - lo)).toFixed(2),
        label: [niceDate(p.day), p.time, p.tick ? 'Live' : ''].filter(Boolean).join(' ') + ' · ' + inr(p.px)
      }));
      const line = chartPoints.map(p => p.x + ',' + p.y).join(' ');
      const end = chartPoints[chartPoints.length - 1];
      el.innerHTML = '<div class="wm-axis"><output id="wm-read"></output><strong class="' + tone(gain) + '">' +
        pct(gain) + ' on chart</strong></div><div class="wm-graph">' +
        '<svg viewBox="0 0 400 160" preserveAspectRatio="none" style="color:' + color + '" aria-hidden="true">' +
        '<defs><linearGradient id="wm-fill" x2="0" y2="1"><stop stop-color="currentColor" stop-opacity=".28"/>' +
        '<stop offset="1" stop-color="currentColor" stop-opacity="0"/></linearGradient></defs>' +
        [17, 59, 101, 143].map(y => '<path d="M4 ' + y + 'h392" stroke="var(--border)" stroke-dasharray="4 5"/>').join('') +
        '<polygon points="4,160 ' + line + ' 396,160" fill="url(#wm-fill)"/>' +
        '<polyline class="wm-line" pathLength="1" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round" points="' + line + '"/>' +
        '<circle cx="396" cy="' + end.y + '" r="4" fill="currentColor"/>' +
        '<g id="wm-cross"><path d="M0 0v160" stroke="var(--text-secondary)" stroke-dasharray="3 3"/><circle r="4" fill="currentColor"/></g></svg>' +
        '<input type="range" aria-label="Explore historical prices" id="wm-cursor" min="0" max="' + (pts.length - 1) + '"></div>' +
        '<div class="wm-axis"><small>' + esc(niceDate(first.day)) + '</small><small>' +
        (range === '1D' ? '5 min' : range === '5D' ? '15 min' : 'Daily') + ' · ' + inr(lo) + ' – ' + inr(hi) +
        '</small><small>' + esc(niceDate(last.day)) + '</small></div>';
      const slider = $('wm-cursor');
      slider.oninput = () => inspect(+slider.value);
      slider.onpointermove = e => {
        const rect = slider.getBoundingClientRect();
        inspect(Math.round((e.clientX - rect.left) / rect.width * (pts.length - 1)));
      };
      slider.onpointerleave = slider.onblur = () => inspect(null);
      inspect(cursor);
    }
    function inspect(i) {
      cursor = i == null ? null : Math.max(0, Math.min(chartPoints.length - 1, i));
      const index = cursor == null ? chartPoints.length - 1 : cursor;
      const p = chartPoints[index], cross = $('wm-cross');
      $('wm-read').textContent = p.label;
      $('wm-cursor').value = index;
      $('wm-cursor').setAttribute('aria-valuetext', p.label);
      cross.style.display = cursor == null ? 'none' : '';
      cross.setAttribute('transform', 'translate(' + p.x + ' 0)');
      cross.querySelector('circle').setAttribute('cy', p.y);
    }

    function detail() {
      const q = S.q[symbol] || {}, pos = position(q), s = esc(symbol), l = current();
      const rule = rules[symbol], added = since(l, symbol), tag = source(q);
      const spread = positive(q.vwap) && positive(q.ltp) ? 100 * (q.ltp / q.vwap - 1) : null;
      const px = q.ltp, day = positive(q.prev_close) && positive(px) ? px - q.prev_close : null;
      const stamp = Date.parse(q.quote_at);
      const data = [
        ['Prev close', inr(q.prev_close)], ['Open', inr(q.open)], ['Volume', positive(q.volume) ? q.volume.toLocaleString('en-IN') : '—'],
        ['VWAP', inr(q.vwap)], ['vs VWAP', pct(spread), tone(spread)], ['Score', q.score == null ? '—' : Math.round(q.score) + '/100'],
        ['Week', pct(q.week_pct), tone(q.week_pct)], ['Month', pct(q.month_pct), tone(q.month_pct)],
        ['Since added', added ? pct(added.pct) : '—', added && tone(added.pct)]
      ];
      return '<div class="wm-panel"><header><div><h3>' + s + '</h3><small>' + esc(q.name || q.sector || '') + '</small></div>' +
        chartLink(symbol, true) + '<button class="wm-close" data-wm-close aria-label="Close stock chart">×</button></header>' +
        '<div class="wm-price"><strong>' + inr(px) + '</strong><b class="' + tone(q.change_pct) + '">' +
        (day == null ? '' : (day < 0 ? '−' : day > 0 ? '+' : '') + inr(Math.abs(day)) + ' · ') + pct(q.change_pct) + '</b></div>' +
        '<small class="wm-stamp ' + (tag === 'Live' ? 'wm-on' : '') + '">' + tag + (Number.isFinite(stamp) ? ' · Dhan · ' +
          niceDate(dayOf(stamp)) + ' ' + clock(stamp) + ' IST' : ' · ' + esc(niceDate(q.last_date || q.scan_date))) + '</small>' +
        '<div class="wm-periods" role="group" aria-label="Price history period">' + Object.keys(ranges).map(k =>
          '<button data-wm-range="' + k + '" aria-pressed="' + (range === k) + '">' + k + '</button>').join('') + '</div>' +
        '<div id="wm-plot"></div>' +
        (pos == null ? '' : '<div class="wm-axis wm-range"><b>' + inr(q.low) + '</b><small>Day range</small><b>' + inr(q.high) +
          '</b></div><div class="wm-meter"><i style="left:' + pos * 100 + '%"></i></div>') +
        '<dl>' + data.map(([label, value, cls]) => '<div><dt>' + label + '</dt><dd class="' + (cls || '') + '">' + value + '</dd></div>').join('') + '</dl>' +
        (rule ? '<div class="wm-rule"><strong>' + (rule.hit ? 'Alert hit · ' + inr(rule.at) + ' · ' + niceDate(dayOf(Date.parse(rule.hit))) + ' ' + clock(Date.parse(rule.hit)) + ' IST' : 'Price alert') +
          '</strong> ' + (rule.side === 'above' ? '≥ ' : '≤ ') + inr(rule.price) + '<button data-wm-clear>Clear</button></div>' :
          '<form id="wm-alert"><label>Price alert<select aria-label="Alert direction"><option value="above">At or above</option><option value="below">At or below</option></select></label>' +
          '<input aria-label="Alert price in rupees" required type="number" inputmode="decimal" min="0.01" step=".01" placeholder="₹ Price"><button>Set alert</button></form>') +
        '<small>One alert per stock on this device. Checked on live quotes while this list is open.</small>' +
        '<footer><a href="stock.html?ticker=' + encodeURIComponent(symbol) + '">Stock analysis</a>' +
        (isMine(l) && l.symbols.includes(symbol) ? copyMenu(l, symbol) +
          '<button class="wm-remove" data-remove="' + s + '">Remove</button>' : '') + '</footer></div>';
    }

    function preserve() {
      const form = $('wm-alert'), focus = document.activeElement;
      const state = form ? [form.elements[0].value, form.elements[1].value] : null;
      return { state, scroll: document.querySelector('.wm-filters')?.scrollLeft, index: form ? Array.from(form.elements).indexOf(focus) : -1,
        period: focus?.dataset.wmRange, graph: focus?.id === 'wm-cursor',
        close: !!focus?.hasAttribute('data-wm-close'), row: focus?.dataset.wlOpen, filter: focus?.dataset.wmFilter };
    }
    function mount(saved) {
      syncScope();
      const dock = $('wm-dock'), dialog = $('wm-dialog');
      if (!dialog) return;
      if (saved && !dialog.open) {
        const filters = document.querySelector('.wm-filters');
        if (filters) filters.scrollLeft = saved.scroll || 0;
        const focus = [...document.querySelectorAll('.wm-stock,.wm-filters button')].find(b =>
          (saved.row && saved.row === b.dataset.wlOpen) || (saved.filter && saved.filter === b.dataset.wmFilter));
        focus?.focus({preventScroll:true});
      }
      const host = dialog.open ? dialog : wide.matches && dock;
      if (!host || !symbol) return;
      if (dialog.open && dock) dock.replaceChildren();
      const key = symbol + '/' + range;
      host.classList.toggle('wm-enter', previousKey !== key);
      if (previousKey !== key) cursor = null;
      previousKey = key;
      host.innerHTML = detail();
      graph();
      if (saved && selection === symbol) {
        if (saved.state && $('wm-alert')) {
          const fields = $('wm-alert').elements;
          fields[0].value = saved.state[0];
          fields[1].value = saved.state[1];
          fields[saved.index]?.focus({preventScroll:true});
        }
        if (saved.close) host.querySelector('.wm-close')?.focus({preventScroll:true});
        if (saved.period) host.querySelector('.wm-periods [aria-pressed=true]')?.focus({preventScroll:true});
        if (saved.graph) $('wm-cursor')?.focus({preventScroll:true});
      }
      selection = symbol;
    }
    function open(s) {
      if (!s || !ctx.validSym(s)) return;
      symbol = s;
      const dock = $('wm-dock'), dialog = $('wm-dialog');
      if (wide.matches && dock && current().symbols.includes(s)) {
        if (![...document.querySelectorAll('.wm-stock')].some(b => b.dataset.wlOpen === s)) {
          filter = 'All';
          paintStage(true);
        } else {
          document.querySelectorAll('.wm-stock').forEach(b => b.setAttribute('aria-pressed', b.dataset.wlOpen === s));
          mount(preserve());
        }
        const box = $('wm-dock').getBoundingClientRect();
        if (box.top < 0 || box.top > innerHeight - 350) $('wm-dock').scrollIntoView({ block: 'start' });
      } else {
        if (dock) dock.replaceChildren();
        if (!dialog.open) dialog.showModal();
        mount();
        dialog.scrollTop = 0;
        dialog.querySelector('.wm-close')?.focus({ preventScroll: true });
      }
    }
    function close() {
      const d = $('wm-dialog');
      if (d && d.open) { d.close(); d.replaceChildren(); }
    }
    function bind() {
      $('wm-dialog').addEventListener('close', () => {
        $('wm-dialog').replaceChildren();
        if (S.mode === 'monitor') paintStage(true);
      });
      wide.addEventListener('change', () => { close(); if (S.visible) paintStage(true); });
      window.addEventListener('storage', e => {
        if (e.key === rulesKey() || e.key === null) { scope = null; if (S.visible) paintStage(true); }
      });
      $('view-watchlists').addEventListener('submit', e => {
        if (e.target.id !== 'wm-alert') return;
        e.preventDefault();
        const fields = e.target.elements, price = fields[1].valueAsNumber;
        if (!positive(price)) return;
        rules[symbol] = { side: fields[0].value, price, created: Date.now() };
        if (!writeJSON(scope, rules)) { delete rules[symbol]; fields[1].setCustomValidity('Cannot save alerts on this device.'); fields[1].reportValidity(); return; }
        paintStage(true);
      });
    }
    function click(e) {
      const t = e.target, action = t.closest('button,a');
      if (t.closest('[data-remove],[data-copy]')) { if (t.closest('[data-remove]')) close(); return false; }
      if (action) {
        const d = action.dataset;
        if (d.wlOpen) { open(d.wlOpen); return true; }
        if (d.wmFilter) {
          filter = d.wmFilter;
          paintStage(true);
          document.querySelector('.wm-filters [aria-pressed=true]')?.scrollIntoView({block:'nearest', inline:'nearest'});
          return true;
        }
        if (d.wmRefresh != null) { refreshQuotes(true); action.disabled = true; action.textContent = 'Checking…'; return true; }
        if (d.wmClose != null) { close(); return true; }
        if (d.wmClear != null) {
          const kept = rules[symbol];
          delete rules[symbol];
          if (!writeJSON(scope, rules)) { rules[symbol] = kept; action.textContent = 'Could not clear'; return true; }
          paintStage(true);
          return true;
        }
        if (d.wmRange) { range = d.wmRange; mount(preserve()); return true; }
        if (action.matches('a[href^="stock.html?ticker="]') && !action.closest('.wm-panel') &&
            !e.ctrlKey && !e.metaKey && !e.shiftKey && !e.altKey) {
          e.preventDefault(); open(new URL(action.href).searchParams.get('ticker')); return true;
        }
        return false;
      }
      const row = t.closest('.wl-card,.wl-lane');
      if (row && !t.closest('select,label')) { open(row.dataset.sym); return true; }
      return false;
    }
    return { board, mount, preserve, observe, bind, click, close, status, chartLink, source };
  };
})();
