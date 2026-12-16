/* Early Opportunities stays independent of Ideas tab changes and their keyboard focus. */
(function () {
  'use strict';
  var KEY = 'altaha.early.alerts.v1';
  var names = { watching: 'Watching', near: 'Near breakout', pending: 'Awaiting confirmation',
    triggered: 'Confirmed', gap: 'Gap up', extended: 'Extended', failed: 'Failed' };
  var phases = { live: 'Live', waiting: 'Awaiting scan', pre: 'Pre-market', closed: 'Market closed',
    delayed: 'Quotes delayed', stale: 'Old scan · alerts paused' };
  var sources = { delivery: 'Delivery', deals: 'Big deals', news: 'News', orders: 'Orders',
    sectors: 'Sector flow', filings: 'Filings', calendar: 'Results calendar', results: 'Reported results' };
  var root, load, timer, data, busy, old, filter = 'all', query = '', limit = 8, volumeSort = '';
  var seen = new Set(), primed = false, bound = false, reload = false;
  function guest() { return document.documentElement.classList.contains('gate-out'); }
  function read(k) { try { return localStorage.getItem(k); } catch (_) { return null; } }
  function save(k, value) { try { localStorage.setItem(k, value); } catch (_) {} }
  function enabled() {
    return !guest() && window.Notification && Notification.permission === 'granted' && read(KEY) === 'on';
  }
  function esc(t) {
    return String(t == null ? '' : t).replace(/[&<>"']/g, function (x) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[x];
    });
  }
  function cash(x) {
    return Number.isFinite(x) ? '₹' + x.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : '—';
  }
  function clock(t) { return String(t || '').slice(11, 16); }
  function date(t) {
    if (!t) return '';
    var d = new Date(t);
    return isNaN(d) ? esc(t) : d.toLocaleDateString('en-IN', { day: 'numeric', month: 'short', timeZone: 'Asia/Kolkata' });
  }
  function id(k) { return root.querySelector('#eo-' + k); }
  function icon(path) {
    return '<svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="' + path + '"/></svg>';
  }
  var chevron = icon('m6 9 6 6 6-6');
  var bell = icon('M5 9a7 7 0 0 1 14 0v4l2 4H3l2-4ZM10 20q2 3 4 0');
  var art = '<svg class="eo-dawn" viewBox="0 0 360 100" aria-hidden="true" preserveAspectRatio="xMidYMax meet">' +
    '<defs><linearGradient id="eo-light" x2="0" y2="1"><stop stop-color="currentColor"/><stop offset="1" stop-color="currentColor" stop-opacity=".18"/></linearGradient></defs>' +
    '<g class="eo-sun"><circle cx="169" cy="58" r="37" fill="url(#eo-light)"/><g fill="none" stroke="currentColor"><circle cx="169" cy="58" r="43" opacity=".5"/><circle cx="169" cy="58" r="50" opacity=".28"/></g></g>' +
    '<path fill="currentColor" opacity=".24" d="M0 100l58-34 22 7 47-30 50 23 40-19 13 7 28-12 102 58Z"/>' +
    '<path class="eo-ridge" opacity=".38" d="M4 100l62-21 23 3 53-23 25 15 18-2 29 7 31-19 27 10 34-3 54 33Z"/>' +
    '<path class="eo-ridge" opacity=".8" d="M54 100l39-12 28 2 35-11 33 9 38-16 17 5 49-24 67 47Z"/>' +
    '<g stroke="currentColor" fill="none" stroke-linecap="round"><path opacity=".8" d="M71 37q6-1 9 4 1-6 8-7m7-10q4 0 6 4 2-5 6-5"/>' +
    '<path class="eo-trace" stroke-width="2" pathLength="1" d="M30 84l49-21 25 8 20-15 20 5 14-9 12 3 20-15 14 3 18-8 16 3 34-20"/>' +
    '</g><circle cx="272" cy="18" r="8" opacity=".18" fill="currentColor"/><circle cx="272" cy="18" r="3.5" fill="currentColor"/></svg>';
  function shell() {
    return '<button class="eo-open" id="eo-toggle" type="button" aria-expanded="false" aria-controls="eo-body">' +
      '<span class="eo-title"><strong>Early Opportunities</strong><span id="eo-summary">Watch setups before a breakout</span></span>' +
      art + '<span class="eo-action"><span id="eo-cta">Explore</span>' + chevron + '</span></button>' +
      '<section id="eo-body" aria-label="Early Opportunities" hidden>' +
      '<div class="eo-toolbar"><div id="eo-status"></div>' +
      '<label class="eo-search">' + icon('M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0zm-2 5 6 6') +
      '<input type="search" id="eo-search" aria-label="Find a stock" placeholder="Find a stock"></label>' +
      '<button type="button" id="eo-alerts"></button>' +
      '<button type="button" id="eo-refresh" aria-label="Refresh opportunities" title="Refresh">' + icon('M20 5v6h-6m6 0a8 8 0 1 0-2 7') + '</button></div>' +
      '<div id="eo-notice" role="status"></div><div class="eo-tools"><div id="eo-filters" aria-label="Filter by setup"></div>' +
      '<select id="eo-select" aria-label="Filter by setup"></select></div>' +
      '<div id="eo-sort"></div><div id="eo-list"></div><button id="eo-more" type="button" hidden></button>' +
      '<details class="eo-info"><summary>How alerts work &amp; data freshness</summary>' +
      '<p>Levels use completed sessions. A live alert needs a five-minute close above the trigger on at least twice the median volume for that interval over the prior 20 sessions. We also check liquidity and available market depth. Gaps of 2.5% above the level and moves of 6% or more are excluded.</p>' +
      '<p>Delivery compares delivered value with its prior 20-session median. Delivery and deals arrive after disclosure. Headlines give context. Charts show up to 20 daily closes. Times are IST. These are observations, not trade recommendations.</p>' +
      '<p>Browser alerts work while this site stays open. Background tabs may receive them late. You can turn them off here.</p><div id="eo-health"></div></details></section>';
  }

  function spark(prices) {
    var series = (prices || []).filter(Number.isFinite);
    if (series.length < 2) return '';
    var lo = Math.min.apply(null, series), span = Math.max.apply(null, series) - lo;
    var pts = series.map(function (p, i) {
      return [3 + 104 * i / (series.length - 1), span ? 32 - 26 * (p - lo) / span : 19].map(Math.round);
    });
    var last = pts[pts.length - 1];
    return '<svg class="eo-spark ' + (last[1] > pts[0][1] ? 'eo-down' : '') +
      '" viewBox="0 0 110 38" role="img" aria-label="' + series.length + ' session closes, from ' + cash(series[0]) + ' to ' + cash(series[series.length-1]) + '">' +
      '<path d="M' + pts.join('L') + 'V37H3Z" fill="currentColor" opacity=".09"/>' +
      '<polyline points="' + pts.join(' ') + '" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/>' +
      '<circle cx="107" cy="' + last[1] + '" r="2.6" fill="currentColor"/></svg>';
  }
  function metric(label, value) {
    return '<span><small>' + esc(label) + '</small><b>' + esc(value) + '</b></span>';
  }
  function card(r, opened) {
    var sym = esc(r.symbol), a = r.alert, reason = r.reasons[0] || (r.evidence[0] || {}).text || '';
    var distance = Math.abs(r.distance).toFixed(1) + '% ' + (r.distance < 0 ? 'above' : 'away');
    var ranks = r.morning;
    var tag = ranks && volumeSort ? 'Morning #' + ranks.original + ' · ' + (volumeSort === 'volume' ? 'Volume' : 'Delivery') + ' #' + ranks[volumeSort] :
      (data.groups[r.groups.includes(filter) ? filter : r.groups[0]] || '');
    var details = r.reasons.map(function (x) { return '<li>' + esc(x) + '</li>'; }).join('');
    var stories = r.evidence.map(function (e) {
      var text = esc(e.text);
      if (/^https:\/\//.test(e.url)) text = '<a href="' + esc(e.url) + '" target="_blank" rel="noopener noreferrer">' + text + icon('M6 18 18 6m-10 0h10v10') + '</a>';
      return '<li><b>' + esc(e.kind) + ' · ' + date(e.at) + '</b> ' + text + '</li>';
    }).join('');
    var stats = (r.stop ? metric('Invalidation', cash(r.stop)) : '') +
      (r.volume_x != null ? metric('Daily volume', r.volume_x + '×') : '') +
      (r.delivery_x != null ? metric('Delivery value', r.delivery_x + '×') : '') +
      (r.delivery_pct != null ? metric('Delivered', r.delivery_pct + '%') : '') +
      (r.turnover ? metric('Median turnover', '₹' + r.turnover + ' Cr') : '') +
      (r.first ? metric('First quote · ' + clock(r.first_at), cash(r.first)) : '') +
      (r.since_pct != null ? metric('Since first quote', (r.since_pct > 0 ? '+' : '') + r.since_pct + '%') : '');
    return '<details class="eo-row" data-symbol="' + sym + '"' + (opened ? ' open' : '') + '><summary>' +
      '<span class="eo-name"><b>' + sym + '</b><small>' + esc(r.name === r.symbol ? (r.sector || tag) : r.name) + '</small></span>' +
      '<span class="eo-why"><b>' + esc(tag) + '</b><small>' + esc(reason) + '</small></span>' +
      '<span class="eo-chart">' + spark(r.closes) + '</span>' +
      '<span class="eo-price"><b>' + cash(r.price) + '</b><small>' + (r.quote_at ? clock(r.quote_at) + ' IST' : 'Last close') + '</small></span>' +
      '<span class="eo-level"><b>' + cash(r.trigger) + '</b><small>' + (r.distance === 0 ? 'At trigger' : distance) + '</small></span>' +
      '<span class="eo-state"><span class="eo-badge" data-state="' + esc(r.state) + '">' + esc(names[r.state]) + '</span>' + chevron + '</span></summary>' +
      '<div class="eo-detail">' +
      (a ? '<p class="eo-confirm">Confirmed at ' + clock(a.at) + ' IST · ' + cash(a.price) + ' · ' + a.bar_volume_x + '× five-minute volume · ' +
        (a.depth === 'spread' ? 'Spread checked' : 'Aggregate depth only') + '</p>' : '') +
      (r.caution ? '<p class="eo-down">Adverse filing under review · alerts paused</p>' : '') +
      (r.turnover < 1 ? '<p class="eo-down">Low turnover · watch only</p>' : '') +
      '<div class="eo-stats">' + metric('Trigger', cash(r.trigger)) + stats + '</div>' +
      (r.sector ? '<p>' + esc(r.sector) + (r.flow ? ' · ' + esc(r.flow) : '') + '</p>' : '') +
      '<ul>' + details + stories + '</ul>' +
      '<a class="eo-link" href="stock.html?ticker=' + encodeURIComponent(r.symbol) + '" data-t="' + sym + '">Analyse ' + sym + icon('M6 18 18 6m-10 0h10v10') + '</a></div></details>';
  }
  function button(key, text, selected, attr) {
    return '<button type="button" data-' + attr + '="' + esc(key) + '" aria-pressed="' + selected + '">' + esc(text) + '</button>';
  }
  function replace(el, html) {
    if (el.innerHTML === html) return;
    var focus = el.contains(document.activeElement) && document.activeElement;
    var index = focus ? Array.from(el.querySelectorAll('button')).indexOf(focus) : -1;
    el.innerHTML = html;
    if (index >= 0 && el.querySelectorAll('button')[index]) el.querySelectorAll('button')[index].focus({preventScroll:true});
  }
  function renderRows() {
    if (!data || data.compact) return;
    var rows = data.rows.filter(function (r) {
      return (filter === 'all' || (filter === 'confirmed' ? !!r.alert : r.groups.includes(filter))) &&
        (!volumeSort || (r.morning && r.morning[volumeSort])) &&
        (r.symbol + ' ' + r.name).toLowerCase().includes(query);
    });
    if (volumeSort) rows.sort(function (a,b) { return a.morning[volumeSort] - b.morning[volumeSort]; });
    var groups = Object.assign({ all: 'All ' + data.rows.length }, data.groups);
    if (!guest()) groups.confirmed = 'Alerts ' + data.rows.filter(function (r) { return r.alert; }).length;
    replace(id('filters'), Object.keys(groups).map(function (k) { return button(k, groups[k], k === filter, 'filter'); }).join(''));
    replace(id('select'), Object.keys(groups).map(function (k) { return '<option value="' + esc(k) + '">' + esc(groups[k]) + '</option>'; }).join(''));
    id('select').value = filter;
    replace(id('sort'), filter !== 'volume' ? '' : button('', 'All volume setups', !volumeSort, 'sort') +
      button('volume', 'Extra 5 by volume', volumeSort === 'volume', 'sort') +
      button('delivery', 'Extra 5 by delivery', volumeSort === 'delivery', 'sort'));
    var list = id('list'), opened = new Set();
    list.querySelectorAll('details[open]').forEach(function (d) { opened.add(d.dataset.symbol); });
    var focus = list.contains(document.activeElement) && document.activeElement;
    var active = focus && focus.closest('details');
    // Pin an expanded stock in its current slot while live rankings change.
    list.querySelectorAll('details').forEach(function (d, index) {
      if (!d.open && d !== active) return;
      var rank = rows.findIndex(function (r) { return r.symbol === d.dataset.symbol; });
      if (rank >= 0 && index < limit) rows.splice(index, 0, rows.splice(rank, 1)[0]);
    });
    var html = rows.length ? '<div class="eo-head" aria-hidden="true"><span>Stock</span><span>Setup</span><span>20 sessions</span><span>Price</span><span>Trigger</span><span>Status</span></div>' +
      rows.slice(0, limit).map(function (r) { return card(r, opened.has(r.symbol)); }).join('') :
      '<p class="eo-empty">' + (data.status === 'waiting' ? 'Waiting for a completed scan.' : 'No matching setups. Try another filter.') + '</p>';
    if (list.innerHTML !== html) {
      list.innerHTML = html;
      if (active) {
        var target = Array.from(list.querySelectorAll('details')).find(function (d) { return d.dataset.symbol === active.dataset.symbol; });
        if (target) (target.querySelectorAll('summary,a')[Array.from(active.querySelectorAll('summary,a')).indexOf(focus)] || target.firstChild).focus({preventScroll:true});
      }
    }
    id('more').hidden = rows.length <= limit;
    id('more').textContent = 'Show ' + Math.min(20, rows.length - limit) + ' more · ' + rows.length + ' total';
  }
  function alertButton() {
    var el = id('alerts');
    el.hidden = guest() || !window.Notification;
    el.setAttribute('aria-pressed', !!enabled());
    el.innerHTML = bell + (enabled() ? 'Alerts on' : 'Enable alerts');
  }
  function notify(rows, now) {
    if (guest()) return;
    var fresh = [];
    rows.forEach(function (row) {
      var a = row.alert;
      if (!a || seen.has(a.id)) return;
      seen.add(a.id);
      var age = Date.parse(now) - Date.parse(a.at);
      if (primed && age >= 0 && age <= 90000 && row.state === 'triggered' && row.quote_at && !row.caution) fresh.push(row);
    });
    primed = true;
    if (!fresh.length) return;
    var text = fresh.map(function (r) { return r.symbol + ' above ' + cash(r.trigger) + ' · ' + r.alert.bar_volume_x + '× volume'; }).join('  ·  ');
    id('notice').textContent = 'Confirmed at ' + clock(now) + ' IST · ' + text;
    if (!enabled()) return;
    fresh.forEach(function (r) {
      var key = 'altaha.early.last.' + r.symbol;
      if (read(key) === r.alert.id) return;
      try {
        var n = new Notification(r.symbol + ' · breakout confirmed', {
          body: cash(r.alert.price) + ' above ' + cash(r.trigger) + ' · ' + r.alert.bar_volume_x + '× volume',
          tag: r.alert.id
        });
        n.onclick = function () { window.focus(); n.close(); };
        save(key, r.alert.id);
      } catch (_) { id('notice').textContent = 'Browser notifications unavailable. Alerts will appear here.'; save(KEY, 'off'); alertButton(); }
    });
  }
  function paint() {
    alertButton();
    if (old) {
      id('status').textContent = 'Refresh failed' + (data ? ' · last update ' + clock(data.at) + ' IST' : '') + '. Tap refresh to retry.';
      id('summary').textContent = 'Connection interrupted';
      id('list').textContent = '';
      id('more').hidden = true;
      id('notice').textContent = '';
      data = null;
      return;
    }
    if (!data) return;
    var status = guest() && data.status === 'live' ? 'Daily levels' : phases[data.status];
    var at = data.asof ? ' · levels from ' + date(data.asof) : '';
    var count = guest() ? data.near_close : data.near;
    if (!Number.isFinite(count)) count = data.rows.filter(function (r) { return r.state === 'near'; }).length;
    var alerts = data.rows.filter(function (r) { return r.alert; }).length;
    id('summary').textContent = status + (alerts ? ' · ' + alerts + ' confirmed today' : count ? ' · ' + count + ' near breakout' : '');
    id('status').innerHTML = '<strong data-live="' + (data.status === 'live' && !guest()) + '">' + esc(status) + '</strong>' + at +
      (guest() ? ' · Sign in for live alerts' : ' · ' + clock(data.at) + ' IST') +
      (!data.persisted ? ' · History unavailable' : '');
    id('health').innerHTML = Object.entries(data.sources || {}).map(function (pair) {
      var h = pair[1];
      return '<span>' + esc(sources[pair[0]]) + ' · ' + esc(h.status) + (h.asof ? ' · ' + date(h.asof) : '') + (h.read_at ? ' · checked ' + clock(h.read_at) : '') + '</span>';
    }).join('') + (data.status === 'live' && !guest() ? '<span>Fresh quotes · ' + data.coverage + ' / ' + data.universe + '</span>' : '');
    if (data.status === 'live') notify(data.rows, data.at);
    else if (data.status === 'pre' || data.status === 'delayed') primed = true;
    if (!id('body').hidden && !data.compact) renderRows();
    if (data.compact) id('list').textContent = '';
  }
  function schedule() {
    clearTimeout(timer);
    if (!root || !root.isConnected) return;
    var active = enabled() || (!document.hidden && root.getClientRects().length && (!guest() || !id('body').hidden));
    if (active) timer = setTimeout(refresh, data && data.status === 'closed' ? 120000 : 20000);
  }
  function refresh() {
    if (!root.isConnected) return;
    if (busy) { reload = true; return; }
    busy = true;
    id('refresh').disabled = true;
    if (!data || data.compact) id('status').textContent = 'Checking setups…';
    var initialList = !guest() && !document.hidden && !id('body').hidden && !query && filter === 'all';
    var compact = id('body').hidden;
    load('/ideas/early' + (compact ? '?compact=true' : initialList ? '?shown=true' : ''), 16000).then(function (d) {
      old = !d || !Array.isArray(d.rows);
      if (!old) {
        if (!data || d.asof !== data.asof || d.status !== 'live') id('notice').textContent = '';
        if (guest()) {
          d.rows = d.rows.filter(function (r) { return !r.hidden; }).map(function (r) {
            var distance = (r.trigger / r.close - 1) * 100;
            return Object.assign({}, r, { alert:null, first:null, quote_at:null, since_pct:null, price:r.close,
              distance:distance, state:distance <= 1.2 ? 'near' : 'watching' });
          }).sort(function (a,b) { return b.score-a.score; });
        }
        data = d; data.compact = compact;
      }
      paint();
    }).catch(function () { old = true; paint(); }).finally(function () {
      busy = false; id('refresh').disabled = false;
      if (reload) { reload = false; refresh(); } else schedule();
    });
  }
  function mount(el, fetchJSON) {
    if (!el || root === el) return;
    root = el; load = fetchJSON; root.innerHTML = shell();
    id('toggle').onclick = function () {
      var opening = id('body').hidden;
      id('body').hidden = !opening;
      id('toggle').setAttribute('aria-expanded', opening);
      id('cta').textContent = opening ? 'Close' : 'Explore';
      if (opening) { paint(); refresh(); } else schedule();
    };
    id('alerts').onclick = async function () {
      if (guest() || !window.Notification) return;
      if (enabled()) { save(KEY, 'off'); id('notice').textContent = 'Browser alerts turned off.'; }
      else {
        var ok = false;
        try { ok = (await Notification.requestPermission()) === 'granted'; } catch (_) {}
        save(KEY, ok ? 'on' : 'off');
        id('notice').textContent = enabled() ? 'Alerts are on while this site stays open.' :
          'Browser alerts are unavailable. Check site permissions. You can still follow alerts here.';
      }
      alertButton(); schedule();
    };
    id('select').onchange = function () { filter = this.value; volumeSort = ''; limit = 8; renderRows(); };
    id('search').oninput = function () { query = this.value.trim().toLowerCase(); limit = 8; renderRows(); };
    id('refresh').onclick = refresh;
    id('more').onclick = function () {
      var index = limit; limit += 20; renderRows();
      var next = id('list').querySelectorAll('summary')[index]; if (next) next.focus();
    };
    root.addEventListener('click', function (e) {
      var b = e.target.closest('[data-filter],[data-sort]');
      if (!b) return;
      if ('filter' in b.dataset) { filter = b.dataset.filter; volumeSort = ''; }
      else volumeSort = b.dataset.sort;
      limit = 8; renderRows();
    });
    if (!bound) {
      bound = true;
      window.addEventListener('altaha-auth', function () {
        data = null; filter = 'all'; volumeSort = ''; primed = false;
        ['list','filters','select','status','sort','notice','health','summary'].forEach(function (k) { id(k).textContent = ''; });
        refresh();
      });
      document.addEventListener('visibilitychange', function () {
        if (!document.hidden && (!id('body').hidden || enabled())) refresh(); else schedule();
      });
      window.addEventListener('altaha:navigate', function () { setTimeout(schedule, 0); });
    }
    refresh();
  }
  window.AltahaEarly = { mount: mount };
})();
