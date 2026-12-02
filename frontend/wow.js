/* ═══════════════════════════════════════════════════════════════════════════
   Altaha Screener — wow.js

   WOW orders: order wins measured against the company that won them.

   THE ONE JUDGEMENT THIS VIEW MAKES
   An order is "WOW" when its DISCLOSED value is at least a set share of market
   capitalisation. The threshold comes from the API and is printed on the page,
   because a rule the reader cannot see is a rule they cannot argue with.

   HOW THE PAGE IS LAID OUT, AND WHY
   The WOW orders are the page, so they come first and get the room: who won
   what from whom, how big it is against the company, and a bar that shows
   that size at a glance. Everything else is still here and one line each —
   the smaller orders, the bids and memoranda that are not orders yet, the
   orders with no rupee value — and opens to the same detail when asked.

   WHAT IT WILL NOT DO
   An order whose value the company did not disclose is shown — it happened,
   and hiding it would misrepresent the day — but it is never ranked, never
   given an estimated number, and never described as small. "Not disclosed" and
   "small" are different facts and this page keeps them apart. A lowest bid or
   a memorandum of understanding is never called WOW: it is not an order.

   No target, no entry, no instruction. An order is an event with a size.

   NOTHING HERE WAITS ON THE SERVER READING A PDF
   /wow-orders answers with whatever has been read and says whether more is
   being read behind it. While it is, this asks again every few seconds.
   ═══════════════════════════════════════════════════════════════════════════ */

(function () {
  'use strict';

  var API = (typeof API_BASE !== 'undefined' && API_BASE)
    ? API_BASE : 'https://taha-project.onrender.com';

  var MAX_POLLS = 60;            // four minutes of asking again, then stop
  var BAR_FULL = 50;             // the bar is full at half the company's value

  var loaded = false, timer = null, polls = 0, lastPaint = '';

  /* A shared card links to ?go=wow&q=SYMBOL&id=KEY. `want` is that order,
     `pinned` its row when the week on the page does not hold it, and `last`
     the list as last answered, so the page can be drawn again once the
     pinned order arrives. */
  var want = (function () {
    try {
      var P = new URLSearchParams(location.search);
      if ((P.get('go') || '').trim().toLowerCase() !== 'wow') return null;
      var sym = (P.get('q') || '').trim().toUpperCase().replace(/[^A-Z0-9&.\-]/g, '').slice(0, 20);
      var id = (P.get('id') || '').toLowerCase().replace(/[^0-9a-f]/g, '').slice(0, 24);
      return sym ? { sym: sym, id: id } : null;
    } catch (e) { return null; }
  })();
  var pinned = null, last = null, arrived = false;

  /* ── The filters ─────────────────────────────────────────────────────────
     A row of plain dropdowns above the list: when it was filed, how big the
     order is in rupees, how big against the company, which kind, the order
     of the list, and a search box. They work on what the page already has;
     a date range reaching past the week the live feed reads is asked of the
     ledger (/wow-orders/history), which keeps every order once read. */
  var DEFAULTS = { period: '7', from: '', to: '', minVal: '0', minPct: '0', show: 'all', sort: 'pct', q: '' };
  var F = {};
  Object.keys(DEFAULTS).forEach(function (k) { F[k] = DEFAULTS[k]; });
  var LIVE_DAYS = 7;
  var hist = { key: '', rows: null, loading: false, failed: false, since: null };

  function $(id) { return document.getElementById(id); }
  function esc(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }
  function link(url) {
    return /^https?:\/\//i.test(String(url || '')) ? esc(url) : '';
  }
  function cr(v) {
    var n = Number(v);
    if (v == null || !isFinite(n)) return '—';
    if (n === 0) return '₹0';
    if (n >= 100000) return '₹' + (n / 100000).toFixed(2) + ' lakh cr';
    if (n >= 1) return '₹' + n.toLocaleString('en-IN', { maximumFractionDigits: n >= 100 ? 0 : 2 }) + ' cr';
    return '₹' + (n * 100).toFixed(2) + ' lakh';
  }
  function pctText(p) {
    var n = Number(p);
    if (!isFinite(n)) return '—';
    if (n >= 10) return Math.round(n) + '%';
    if (n >= 0.1) return n.toFixed(1) + '%';
    return '<0.1%';
  }
  function day(iso) {
    if (!iso) return '';
    try {
      return new Date(iso).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' });
    } catch (e) { return String(iso).slice(0, 10); }
  }
  function visible() {
    var view = $('view-wow');
    return !!view && view.style.display !== 'none';
  }
  function plural(n, one, many) { return n + ' ' + (n === 1 ? one : many); }

  /* Dates as YYYY-MM-DD, in India's day, since that is the day a filing is dated. */
  function todayIST() {
    try { return new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Kolkata' }).format(new Date()); }
    catch (e) { return new Date().toISOString().slice(0, 10); }
  }
  function addDays(iso, n) {
    var d = new Date(iso + 'T00:00:00Z');
    d.setUTCDate(d.getUTCDate() + n);
    return d.toISOString().slice(0, 10);
  }
  function rowDate(r) { return String(r.date || r.at || '').slice(0, 10); }
  function shortDay(iso) {
    try {
      return new Date(iso + 'T00:00:00Z').toLocaleDateString('en-IN', { day: 'numeric', month: 'short', timeZone: 'UTC' });
    } catch (e) { return iso; }
  }

  function range() {
    var t = todayIST();
    if (F.period === 'custom') {
      var a = F.from || addDays(t, -(LIVE_DAYS - 1)), b = F.to || t;
      return a <= b ? [a, b] : [b, a];
    }
    return [addDays(t, -(Number(F.period) - 1)), t];
  }
  /* Whether the range reaches past what the live feed holds. */
  function needHistory() { return range()[0] < addDays(todayIST(), -(LIVE_DAYS - 1)); }

  function periodLabel() {
    if (F.period === 'custom') {
      var r = range();
      return r[0] === r[1] ? 'on ' + shortDay(r[0]) : 'from ' + shortDay(r[0]) + ' to ' + shortDay(r[1]);
    }
    return { '1': 'today', '3': 'in the last 3 days', '7': 'this week', '30': 'in the last 30 days',
             '90': 'in the last 90 days', '365': 'in the last year' }[F.period] || 'this week';
  }

  function filtersOn() {
    return Object.keys(DEFAULTS).some(function (k) { return F[k] !== DEFAULTS[k]; });
  }

  function loadHistory() {
    var r = range(), key = r.join('|');
    if (hist.key === key && (hist.rows || hist.loading)) return;
    hist.key = key; hist.rows = null; hist.loading = true; hist.failed = false;
    fetch(API + '/wow-orders/history?start=' + r[0] + '&end=' + r[1])
      .then(function (res) { if (!res.ok) throw new Error('down'); return res.json(); })
      .then(function (h) {
        if (hist.key !== key) return;
        hist.rows = (h && h.rows) || [];
        hist.since = (h && h.recording_since) || null;
      })
      .catch(function () { if (hist.key === key) { hist.failed = true; hist.rows = []; } })
      .then(function () {
        if (hist.key !== key) return;
        hist.loading = false;
        repaint();
      });
  }

  /* The rows the filters start from: the live week, and the ledger when the
     range reaches further back, each order once. */
  function sourceRows(d) {
    var live = (d && d.rows) || [], all = live;
    if (needHistory()) {
      var seen = {};
      all = [];
      live.concat(hist.rows || []).forEach(function (r) {
        var k = r.pdf || r.key || (r.symbol + '|' + r.at);
        if (seen[k]) return;
        seen[k] = true;
        all.push(r);
      });
    }
    var rg = range();
    return all.filter(function (r) { var x = rowDate(r); return x >= rg[0] && x <= rg[1]; });
  }

  function applyFilters(rows) {
    var minVal = Number(F.minVal) || 0, minPct = Number(F.minPct) || 0;
    var q = F.q.trim().toLowerCase();
    return rows.filter(function (r) {
      var firm = (r.stage || 'order') === 'order';
      if (minVal > 0 && !(r.value_cr != null && r.value_cr >= minVal)) return false;
      if (minPct > 0 && !(r.pct_of_market_cap != null && r.pct_of_market_cap >= minPct)) return false;
      if (F.show === 'wow' && !r.wow) return false;
      if (F.show === 'firm' && !firm) return false;
      if (F.show === 'valued' && r.value_cr == null) return false;
      if (q) {
        var hay = [r.company, r.symbol, r.customer, r.nature, r.kind].join(' ').toLowerCase();
        if (hay.indexOf(q) < 0) return false;
      }
      return true;
    });
  }

  function sortRows(rows) {
    var at = function (r) { return String(r.at || r.date || ''); };
    var num = function (v) { return v == null ? -Infinity : Number(v); };
    var by = {
      pct: function (a, b) {
        return (num(b.pct_of_market_cap) - num(a.pct_of_market_cap)) ||
          (num(b.value_cr) - num(a.value_cr)) || (at(b) < at(a) ? -1 : at(b) > at(a) ? 1 : 0);
      },
      value: function (a, b) {
        return (num(b.value_cr) - num(a.value_cr)) || (num(b.pct_of_market_cap) - num(a.pct_of_market_cap));
      },
      'new': function (a, b) { return at(b) < at(a) ? -1 : at(b) > at(a) ? 1 : 0; },
      old: function (a, b) { return at(a) < at(b) ? -1 : at(a) > at(b) ? 1 : 0; }
    }[F.sort] || null;
    var out = rows.slice();
    if (by) out.sort(function (a, b) { var x = by(a, b); return isNaN(x) ? 0 : x; });
    return out;
  }

  function sortNote() {
    return { pct: 'Largest against its company first.', value: 'Largest in rupees first.',
             'new': 'Newest filing first.', old: 'Oldest filing first.' }[F.sort] || '';
  }

  function tally(rows) {
    var c = { orders: rows.length, with_value: 0, value_not_disclosed: 0, unread: 0, wow: 0 };
    rows.forEach(function (r) {
      if (r.wow) c.wow++;
      if (r.value_cr != null) c.with_value++;
      else if (r.value_state === 'unread') c.unread++;
      else c.value_not_disclosed++;
    });
    return c;
  }

  function opt(v, label, cur) {
    return '<option value="' + esc(v) + '"' + (String(cur) === String(v) ? ' selected' : '') + '>' + esc(label) + '</option>';
  }
  function sel(key, label, opts) {
    return '<label class="wf"><span>' + label + '</span><select data-f="' + key + '">' +
      opts.map(function (o) { return opt(o[0], o[1], F[key]); }).join('') + '</select></label>';
  }

  function filterBar() {
    var t = todayIST();
    return sel('period', 'Filed', [['1', 'Today'], ['3', 'Last 3 days'], ['7', 'Last 7 days'], ['30', 'Last 30 days'],
        ['90', 'Last 90 days'], ['365', 'Last year'], ['custom', 'Pick dates…']]) +
      '<span class="wf-dates"' + (F.period === 'custom' ? '' : ' hidden') + '>' +
        '<label class="wf"><span>From</span><input type="date" data-f="from" max="' + t + '" value="' + esc(F.from) + '"></label>' +
        '<label class="wf"><span>To</span><input type="date" data-f="to" max="' + t + '" value="' + esc(F.to) + '"></label>' +
      '</span>' +
      sel('minVal', 'Order value', [['0', 'Any'], ['10', '₹10 cr+'], ['50', '₹50 cr+'], ['100', '₹100 cr+'],
        ['500', '₹500 cr+'], ['1000', '₹1,000 cr+'], ['10000', '₹10,000 cr+']]) +
      sel('minPct', 'Vs market cap', [['0', 'Any'], ['1', '1%+'], ['5', '5%+'], ['10', '10%+'], ['25', '25%+'], ['50', '50%+']]) +
      sel('show', 'Show', [['all', 'All orders'], ['wow', 'WOW only'], ['firm', 'Firm orders only'], ['valued', 'With a value only']]) +
      sel('sort', 'Sort', [['pct', 'Biggest vs company'], ['value', 'Biggest in ₹'], ['new', 'Newest filed'], ['old', 'Oldest filed']]) +
      '<label class="wf wf-q"><span>Search</span><input type="search" data-f="q" placeholder="Company or customer" value="' + esc(F.q) + '"></label>' +
      '<button type="button" class="wf-clear"' + (filtersOn() ? '' : ' hidden') + '>Clear</button>';
  }

  function repaint() { lastPaint = ''; if (last) paint(last); }

  var qTimer = null;
  function mountFilters() {
    var body = $('wow-body');
    if (!body || $('wow-filters')) return;
    var bar = document.createElement('form');
    bar.id = 'wow-filters';
    bar.className = 'wo-filters';
    bar.setAttribute('role', 'search');
    bar.setAttribute('aria-label', 'Filter orders');
    bar.innerHTML = filterBar();
    body.parentNode.insertBefore(bar, body);
    bar.addEventListener('submit', function (e) { e.preventDefault(); });
    function sync() {
      var dates = bar.querySelector('.wf-dates');
      if (dates) dates.hidden = F.period !== 'custom';
      var clear = bar.querySelector('.wf-clear');
      if (clear) clear.hidden = !filtersOn();
    }
    function take(e) {
      var k = e.target.getAttribute('data-f');
      if (!k) return;
      F[k] = e.target.value;
      sync();
      if (k === 'q') { clearTimeout(qTimer); qTimer = setTimeout(repaint, 150); return; }
      repaint();
    }
    bar.addEventListener('change', take);
    bar.addEventListener('input', function (e) { if (e.target.getAttribute('data-f') === 'q') take(e); });
    bar.addEventListener('click', function (e) {
      if (!e.target.closest('.wf-clear')) return;
      resetFilters();
    });
  }

  function resetFilters() {
    Object.keys(DEFAULTS).forEach(function (k) { F[k] = DEFAULTS[k]; });
    var bar = $('wow-filters');
    if (bar) bar.innerHTML = filterBar();
    repaint();
  }

  /* ── What a row says ──────────────────────────────────────────────────── */

  var STAGE = {
    l1: { tag: 'Lowest bidder', verb: 'lowest bid', why: 'Lowest bidder: the order has not been awarded yet' },
    mou: { tag: 'MoU', verb: 'memorandum of understanding', why: 'A memorandum of understanding, not an order' },
    update: { tag: 'Update', verb: 'order', why: 'An update to an order filed earlier' }
  };

  /* The bar: the order against the company, full at half the company's
     value, with a tick where WOW begins. */
  function bar(r, threshold) {
    var p = r.pct_of_market_cap;
    if (p == null) return '';
    var w = Math.max(1.5, Math.min(100, 100 * p / BAR_FULL));
    var t = Math.min(100, 100 * threshold / BAR_FULL);
    return '<span class="wo-bar' + (p >= BAR_FULL ? ' over' : '') + '" role="img" aria-label="' +
      esc(pctText(p)) + ' of market cap">' +
      '<i style="width:' + w.toFixed(1) + '%"></i>' +
      '<u style="left:' + t.toFixed(1) + '%"></u></span>';
  }

  /* "₹2,691 cr order from NTPC Green Energy Limited" — the sentence the
     exchange's headline never is. Built only from what the filing states. */
  function sentence(r) {
    var st = STAGE[r.stage];
    var what = st ? st.verb : (r.kind ? r.kind.toLowerCase() : 'order');
    var from = r.customer ? ' from <b>' + esc(r.customer) + '</b>' : '';
    if (r.value_cr != null) {
      return '<b class="wo-val tnum">' + cr(r.value_cr) + '</b> ' + esc(what) + from;
    }
    return esc(what.charAt(0).toUpperCase() + what.slice(1)) + from;
  }

  function noValue(r) {
    if (r.value_state === 'confidential') return 'The company says the value is confidential';
    if (r.value_state === 'unread') return 'The filing has not been read yet';
    if (r.size_text) return 'No rupee value. Size as filed: ' + r.size_text;
    return 'The filing states no rupee value';
  }

  /* A length of sales a reader can picture: weeks, then months, then years. */
  function span(months) {
    var m = Number(months);
    if (m < 0.25) return 'under a week';
    if (m < 1) return 'about ' + plural(Math.max(1, Math.round(m * 4.35)), 'week', 'weeks');
    if (m < 18) {
      var r1 = Math.round(m * 10) / 10;
      return (r1 % 1 === 0 ? String(r1) : r1.toFixed(1)) + (r1 === 1 ? ' month' : ' months');
    }
    return (m / 12).toFixed(1) + ' years';
  }

  function chips(r) {
    var out = [];
    if (r.market_cap_cr != null) out.push(['Market cap', cr(r.market_cap_cr)]);
    if (r.months_of_sales != null) {
      out.push(['Against sales', span(r.months_of_sales) + ' of ' +
        (r.sales_year ? esc(r.sales_year) + ' ' : 'a year’s ') + 'sales']);
    }
    if (r.period) out.push(['To be done', esc(r.period)]);
    out.push(['Filed', esc(day(r.at)) + (r.filings > 1 ? ' · ' + r.filings + ' filings' : '')]);
    return '<dl class="wo-facts">' + out.map(function (c) {
      return '<div><dt>' + c[0] + '</dt><dd>' + c[1] + '</dd></div>';
    }).join('') + '</dl>';
  }

  function cautions(r) {
    var out = '';
    if (r.outsized) {
      out += '<p class="wo-warn">This order is larger than the whole company’s market cap. ' +
        'That does happen to small companies; it is also what a misread figure looks like. ' +
        'Open the filing before relying on it.</p>';
    }
    if (r.stage !== 'order' && STAGE[r.stage]) {
      out += '<p class="wo-warn soft">' + esc(STAGE[r.stage].why) + ', so it is not counted as WOW.</p>';
    }
    return out;
  }

  function flags(r) {
    var f = '';
    if (r.value_cr != null && !r.value_confident) {
      f += '<em class="fl soft" title="The filing states this figure but does not label it as the order value">unlabelled figure</em>';
    }
    if (r.currency_converted) {
      f += '<em class="fl soft" title="Converted from US dollars at an assumed rate' +
        (r.fx_rate ? ' of ₹' + esc(r.fx_rate) : '') + '">converted</em>';
    }
    return f;
  }

  function evidence(r) {
    if (!r.excerpt) return '';
    return '<details class="wo-ev" data-k="ev:' + esc(r.pdf || r.symbol) + '">' +
      '<summary>Where this figure came from</summary>' +
      '<blockquote>' + esc(r.excerpt) + '</blockquote>' +
      '<p class="basis">' + esc(r.value_basis || '') +
        (r.currency_converted && r.fx_rate
          ? ' · US dollars converted at ₹' + esc(r.fx_rate) + ', an assumed rate' : '') +
      '</p></details>';
  }

  function coName(r) {
    return r.symbol
      ? '<a href="stock.html?ticker=' + encodeURIComponent(r.symbol) + '">' + esc(r.company || r.symbol) + '</a>'
      : esc(r.company || 'Unnamed company');
  }

  /* The Share button. Only on what the server will draw a card for: a firm
     order, with a value the filing labels as the order's, sized against the
     company. A bid, a memorandum and an unlabelled figure have none.
     share.js opens its sheet for anything carrying data-share. */
  var SHARE_ICON = '<svg viewBox="0 0 24 24" aria-hidden="true">' +
    '<path d="M4 12v7a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-7"/>' +
    '<path d="M12 3v13"/><path d="M8 7l4-4 4 4"/></svg>';

  function shareable(r) {
    return !!(r.symbol && r.key && r.value_cr != null && r.value_confident &&
      (r.stage || 'order') === 'order' && r.pct_of_market_cap != null);
  }

  function shareButton(r) {
    if (!shareable(r)) return '';
    var payload = { kind: 'wow', ticker: r.symbol, id: r.key, company: r.company || r.symbol,
                    value_cr: r.value_cr, pct_of_market_cap: r.pct_of_market_cap,
                    market_cap_cr: r.market_cap_cr, customer: r.customer || '',
                    order_kind: r.kind || '' };
    return '<button class="shbtn wo-share" type="button" data-share="' +
      esc(JSON.stringify(payload)) + '" aria-label="Share ' + esc(r.company || r.symbol) +
      '’s order">' + SHARE_ICON + 'Share</button>';
  }

  /* How a row is found again: by a shared link, and by the page itself. */
  function ident(r) {
    return (r.symbol ? ' data-sym="' + esc(String(r.symbol).toUpperCase()) + '"' : '') +
      (r.key ? ' data-key="' + esc(r.key) + '"' : '');
  }

  /* Everything under the top line. Shared by a WOW card and an opened row. */
  function detail(r) {
    var pdf = link(r.pdf);
    return (r.nature ? '<p class="wo-for">' + esc(r.nature) + '</p>' : '') +
      (r.value_cr == null ? '<p class="wo-for none">' + esc(noValue(r)) + '</p>' : '') +
      chips(r) + cautions(r) +
      '<div class="wo-foot">' + evidence(r) +
        (pdf ? '<a class="wo-pdf" href="' + pdf + '" target="_blank" rel="noopener">Open the filing →</a>' : '') +
        shareButton(r) +
      '</div>';
  }

  /* A WOW order: the full card. Also how an order a link was sent for is
     shown above the list, WOW or not. */
  function card(r, threshold, rank) {
    return '<article class="wo is-card' + (r.wow ? ' is-wow' : '') + '"' + ident(r) + '>' +
      '<div class="wo-meter">' +
        (rank ? '<span class="wo-rank tnum">' + rank + '</span>' : '') +
        '<span class="wo-pct tnum' + (r.wow ? ' wow' : '') + '">' + esc(pctText(r.pct_of_market_cap)) + '</span>' +
        '<span class="wo-of">of market cap</span>' +
        bar(r, threshold) +
      '</div>' +
      '<div class="wo-body">' +
        '<div class="wo-co">' + coName(r) +
          (r.wow ? '<em class="fl wow">WOW</em>' : '') +
          (r.kind ? '<em class="fl soft">' + esc(r.kind) + '</em>' : '') + flags(r) +
          (r.at ? '<span class="wo-day">Filed ' + esc(day(r.at)) + '</span>' : '') +
        '</div>' +
        '<p class="wo-hl">' + sentence(r) + '</p>' +
        detail(r) +
      '</div>' +
      '</article>';
  }

  /* Every other order: one line, which opens. */
  function line(r, threshold) {
    var st = STAGE[r.stage];
    var size;
    if (r.pct_of_market_cap != null) {
      size = '<span class="wo-pct tnum">' + esc(pctText(r.pct_of_market_cap)) + '</span>' +
        '<span class="wo-of">of market cap</span>' + bar(r, threshold);
    } else if (r.value_cr != null) {
      size = '<span class="wo-pct tnum none">—</span><span class="wo-of">market cap unavailable</span>';
    } else {
      size = '<span class="wo-pct tnum none">—</span><span class="wo-of">' +
        (r.value_state === 'confidential' ? 'value confidential'
          : (r.value_state === 'unread' ? 'not read yet' : 'value not disclosed')) + '</span>';
    }
    return '<details class="wo wo-row"' + ident(r) + ' data-k="row:' + esc(r.pdf || (r.symbol + r.at)) + '">' +
      '<summary>' +
        '<span class="wo-co">' + coName(r) +
          (st ? '<em class="fl soft">' + esc(st.tag) + '</em>' : '') + flags(r) +
          (r.at ? '<span class="wo-day">' + esc(day(r.at)) + '</span>' : '') + '</span>' +
        '<span class="wo-hl">' + sentence(r) + '</span>' +
        '<span class="wo-size">' + size + '</span>' +
      '</summary>' +
      '<div class="wo-body">' + detail(r) + '</div>' +
      '</details>';
  }

  /* ── The top of the page ───────────────────────────────────────────────── */

  function lead(d, groups, c, when) {
    var t = d.threshold_pct, wow = groups.wow;
    var top = wow[0] || groups.sized[0];
    var biggest = groups.wow.concat(groups.sized).slice().sort(function (a, b) {
      return (b.value_cr || 0) - (a.value_cr || 0);
    })[0];
    var say = wow.length
      ? '<b class="tnum">' + wow.length + '</b> ' + (wow.length === 1 ? 'order' : 'orders') +
        ' ' + esc(when) + ' ' + (wow.length === 1 ? 'is' : 'are') + ' big enough to matter'
      : 'No order ' + esc(when) + ' is big enough to be called WOW';
    function tile(label, r, big, sub) {
      if (!r) return '';
      return '<div class="wo-tile"><span class="lb">' + label + '</span>' +
        '<span class="vv tnum">' + big + '</span>' +
        '<span class="sub">' + esc(r.company || r.symbol || '') + (sub ? ' · ' + sub : '') + '</span></div>';
    }
    return '<section class="wo-lead">' +
      '<h3 class="wo-say">' + say + '</h3>' +
      '<p class="wo-rule"><b>WOW</b> = an order worth at least <b>' + esc(String(t)) +
        '%</b> of the company’s market cap.</p>' +
      '<div class="wo-tiles">' +
        tile('Biggest against its company', top,
          top ? esc(pctText(top.pct_of_market_cap)) : '', top ? cr(top.value_cr) + ' order' : '') +
        tile('Biggest in rupees', biggest, biggest ? cr(biggest.value_cr) : '',
          biggest && biggest.pct_of_market_cap != null ? esc(pctText(biggest.pct_of_market_cap)) + ' of market cap' : '') +
        '<div class="wo-tile"><span class="lb">' + (filtersOn() ? 'Matching filings' : 'Read this week') + '</span>' +
          '<span class="vv tnum">' + (c.orders || 0) + '</span>' +
          '<span class="sub">order filings · ' + (c.with_value || 0) + ' state a rupee value</span></div>' +
      '</div>' +
      '</section>';
  }

  function counts(d, c) {
    return '<div class="wo-counts">' +
      '<span><b class="tnum">' + (c.wow || 0) + '</b> WOW</span>' +
      '<span><b class="tnum">' + (c.with_value || 0) + '</b> with a disclosed value</span>' +
      '<span><b class="tnum">' + (c.value_not_disclosed || 0) + '</b> value not disclosed</span>' +
      (c.unread ? '<span><b class="tnum">' + c.unread + '</b> not read yet</span>' : '') +
      (d.reading ? '<span class="st is-on" role="status">Checking for new filings…</span>' : '') +
      '<span class="thr">threshold ' + esc(String(d.threshold_pct)) + '% of market cap</span>' +
      '</div>';
  }

  function group(title, n, note, body, open) {
    if (!n) return '';
    return '<section class="wo-group">' +
      '<h3 class="wo-gh">' + title + ' <span class="tnum">' + n + '</span></h3>' +
      '<p class="wo-gn">' + note + '</p>' +
      '<div class="wo-list' + (open ? '' : ' rows') + '">' + body + '</div>' +
      '</section>';
  }

  function quarterBlock(q) {
    if (!q) return '';
    var now = q.this_quarter, prev = q.previous_quarter;
    var delta = '';
    if (q.change_pct != null) {
      delta = '<span class="wq-delta ' + (q.change_pct >= 0 ? 'up' : 'dn') + '">' +
        (q.change_pct >= 0 ? '+' : '') + q.change_pct + '%</span>';
    } else {
      delta = '<span class="wq-delta flat">not comparable yet</span>';
    }
    function side(b) {
      return '<div class="wq-side' + (b.partial ? ' partial' : '') + '">' +
        '<div class="lb">' + esc(b.label) + '</div>' +
        '<div class="vv tnum">' + cr(b.total_cr) + '</div>' +
        '<div class="sub">' + b.with_value + ' of ' + b.orders +
          ' orders disclosed a value · ' + b.companies + ' companies</div>' +
        (b.biggest ? '<div class="sub big">Biggest: ' + esc(b.biggest.company || b.biggest.symbol || '') +
          ' ' + cr(b.biggest.value_cr) + '</div>' : '') +
        (b.partial ? '<div class="sub warn">Recording started part-way through this quarter</div>' : '') +
        '</div>';
    }
    return '<section class="wq">' +
      '<h3>All disclosed orders, this quarter against last</h3>' +
      '<div class="wq-grid">' + side(prev) +
        '<div class="wq-arrow">' + delta + '</div>' + side(now) + '</div>' +
      '<p class="wq-note">' + esc(q.caveat) + '</p>' +
      '</section>';
  }

  /* ── Painting ──────────────────────────────────────────────────────────── */

  function keepOpen(box) {
    var state = {};
    box.querySelectorAll('details[data-k]').forEach(function (el) {
      state[el.getAttribute('data-k')] = el.open;
    });
    return state;
  }
  function restoreOpen(box, state) {
    box.querySelectorAll('details[data-k]').forEach(function (el) {
      var k = el.getAttribute('data-k');
      if (Object.prototype.hasOwnProperty.call(state, k)) el.open = state[k];
    });
  }

  function waiting() {
    return '<div class="wo-empty is-loading" aria-busy="true">' +
      '<b>Reading this week’s order filings…</b>' +
      '<span class="wo-skel"></span><span class="wo-skel"></span><span class="wo-skel"></span></div>';
  }

  function paint(d) {
    var box = $('wow-body');
    if (!box) return;
    if (!d || !d.available) {
      box.innerHTML = '<div class="wo-empty">' +
        esc((d && d.message) || 'The orders feed could not be read.') + '</div>';
      return;
    }
    mountFilters();
    var older = needHistory();
    if (older) loadHistory();
    // An unchanged answer is not repainted: a reader who has opened a row
    // should not have the list rebuilt under them every few seconds.
    var sig = JSON.stringify([d.rows, d.counts, d.reading, d.note, d.quarter, pinned, F,
      older ? [hist.key, hist.loading, hist.rows && hist.rows.length] : 0]);
    if (sig === lastPaint) return;
    lastPaint = sig;

    var t = d.threshold_pct, open = keepOpen(box);
    if (older && hist.loading) {
      var rg = range();
      box.innerHTML = '<div class="wo-empty is-loading" aria-busy="true">' +
        '<b>Finding orders filed from ' + esc(shortDay(rg[0])) + ' to ' + esc(shortDay(rg[1])) + '…</b>' +
        '<span class="wo-skel"></span><span class="wo-skel"></span><span class="wo-skel"></span></div>';
      return;
    }
    var base = sourceRows(d);
    if (!base.length && !pinned && !filtersOn()) {
      box.innerHTML = d.reading ? waiting()
        : '<div class="wo-empty">No order announcements this week.</div>' +
          (d.note ? '<p class="wo-note">' + esc(d.note) + '</p>' : '');
      return;
    }
    var rows = sortRows(applyFilters(base));
    var firm = rows.filter(function (r) { return (r.stage || 'order') === 'order'; });
    var g = {
      wow: firm.filter(function (r) { return r.wow; }),
      sized: firm.filter(function (r) { return !r.wow && r.value_cr != null; }),
      blank: firm.filter(function (r) { return r.value_cr == null; }),
      soft: rows.filter(function (r) { return (r.stage || 'order') !== 'order'; })
    };
    var one = function (r) { return line(r, t); };
    var c = tally(rows);
    var rg2 = range();
    var gap = older && hist.since && rg2[0] < hist.since
      ? '<p class="wo-note">Orders are recorded from ' + esc(shortDay(hist.since)) + '; nothing filed earlier is held.</p>' : '';
    var failed = older && hist.failed
      ? '<p class="wo-note">The older orders could not be read just now, so only this week’s are shown.</p>' : '';
    var none = !rows.length
      ? '<div class="wo-empty">No orders ' + esc(periodLabel()) + ' match these filters. ' +
        '<button type="button" class="wo-retry wf-reset">Clear filters</button></div>' : '';

    box.innerHTML = failed + gap + (rows.length ? lead(d, g, c, periodLabel()) + counts(d, c) : none) +
      (pinned ? group('The order you were sent', 1,
        'Filed ' + esc(day(pinned.at)) + ', before the week listed below.',
        card(pinned, t, 0), true) : '') +
      group('WOW orders', g.wow.length,
        sortNote(),
        g.wow.map(function (r, i) { return card(r, t, i + 1); }).join(''), true) +
      group('Other orders with a value', g.sized.length,
        'Under ' + esc(String(t)) + '% of market cap.',
        g.sized.map(one).join('')) +
      group('Not firm orders', g.soft.length,
        'Lowest bids, MoUs and updates. Never counted as WOW.',
        g.soft.map(one).join('')) +
      group('No rupee value', g.blank.length,
        'No amount disclosed. Never ranked.',
        g.blank.map(one).join('')) +
      quarterBlock(d.quarter) +
      (d.note ? '<p class="wo-note">' + esc(d.note) + '</p>' : '') +
      '<p class="wo-src">' + esc(d.source) + '</p>';
    restoreOpen(box, open);
    var reset = box.querySelector('.wf-reset');
    if (reset) reset.addEventListener('click', resetFilters);
  }

  /* ── Arriving from a shared card ──────────────────────────────────────── */

  function find(box) {
    var hit = null, bySym = null;
    box.querySelectorAll('.wo[data-sym]').forEach(function (el) {
      if (el.getAttribute('data-sym') !== want.sym) return;
      if (!bySym) bySym = el;
      if (!hit && want.id && (el.getAttribute('data-key') || '').indexOf(want.id) === 0) hit = el;
    });
    return hit || bySym;
  }

  function reveal() {
    var box = $('wow-body');
    if (!box || !want || !visible()) return;
    var el = find(box);
    if (!el) return;
    if (el.tagName === 'DETAILS') el.open = true;
    el.classList.add('is-arrived');
    var calm = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    try { el.scrollIntoView({ block: 'start', behavior: calm ? 'auto' : 'smooth' }); }
    catch (e) { el.scrollIntoView(); }
  }

  /* Once, when the list has been read. The page lists a week and a link can
     be older than that, so an order that is not in it is asked for by name
     and shown above the list rather than quietly not being there. */
  function arrive(d) {
    if (!want || arrived || !d || !d.available) return;
    var rows = d.rows || [];
    var here = rows.some(function (r) {
      return String(r.symbol || '').toUpperCase() === want.sym &&
        (!want.id || String(r.key || '').indexOf(want.id) === 0);
    });
    // While the server is still reading, the order may yet turn up in the list.
    if (!here && d.reading) return;
    arrived = true;
    if (here) { setTimeout(reveal, 80); return; }
    fetch(API + '/wow-order?ticker=' + encodeURIComponent(want.sym) +
          (want.id ? '&id=' + encodeURIComponent(want.id) : ''))
      .then(function (r) { if (!r.ok) throw new Error('down'); return r.json(); })
      .then(function (one) {
        if (!one || !one.available || !one.row) { setTimeout(reveal, 80); return; }
        pinned = one.row;
        if (last) paint(last);
        setTimeout(reveal, 80);
      })
      .catch(function () { setTimeout(reveal, 80); });
  }

  function again(seconds) {
    clearTimeout(timer);
    if (!seconds || polls >= MAX_POLLS) return;
    timer = setTimeout(function () {
      if (visible()) { polls++; load(true); }
    }, Math.max(3, seconds) * 1000);
  }

  function load(quiet) {
    var box = $('wow-body');
    if (box && !quiet) {
      lastPaint = '';
      box.innerHTML = waiting();
    }
    fetch(API + '/wow-orders?days=7')
      .then(function (r) { if (!r.ok) throw new Error('down'); return r.json(); })
      .then(function (d) {
        last = d;
        paint(d);
        arrive(d);
        again(d && d.reading ? (d.poll_seconds || 4) : 0);
      })
      .catch(function () {
        // A background refresh that fails leaves what is on screen alone.
        if (quiet) { again(15); return; }
        if (box) {
          // data-nosnippet: a search engine that runs this page while the API
          // is asleep must not quote this line as what the page says.
          box.innerHTML = '<div class="wo-empty" data-nosnippet>The engine is unreachable. ' +
            'If it has been idle it takes about thirty seconds to wake. ' +
            '<button type="button" class="wo-retry">Try again</button></div>';
          var b = box.querySelector('.wo-retry');
          if (b) b.addEventListener('click', function () { polls = 0; load(false); });
        }
      });
  }

  /* Loaded when the tab is first opened, never on page load: this reads PDFs. */
  function watch() {
    var view = $('view-wow');
    if (!view) return;
    var seen = new MutationObserver(function () {
      if (view.style.display !== 'none' && !loaded) { loaded = true; load(false); }
    });
    seen.observe(view, { attributes: true, attributeFilter: ['style'] });
    if (view.style.display !== 'none' && !loaded) { loaded = true; load(false); }
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', watch);
  } else { watch(); }

  window.AltahaWow = { paint: paint };
})();
