/* Altaha — Price action

   WHAT THIS TAB IS FOR
   Which liquid stocks are showing a price-action setup on the latest candle.
   During market hours that candle is today's, read from the live quotes, so
   the list changes as the session goes. The method is four questions in a
   fixed order (trend, level, trigger candle, exit); every card shows which
   of the four its setup has.

   The reading is done on the server (backend/price_action.py, /price-action).
   This file draws it and asks again every POLL seconds while the tab is the
   one on screen and the market is open.

   A setup on an unfinished candle is "Forming": it can still change before
   the close, and the card says so. Nothing here is advice; the last line of
   the page says that in the server's own words.
*/

(function () {
  'use strict';
  if (window.AltahaPriceAction) return;

  var API = (typeof API_BASE !== 'undefined' && API_BASE) ? API_BASE
    : (window.API_BASE || 'https://taha-project.onrender.com');
  var POLL = 30000;

  var S = { data: null, error: null, loading: false, built: false, timer: null, on: false,
            status: 'all', side: 'all', seq: 0 };
  try {
    var kept = JSON.parse(localStorage.getItem('altaha-pa-filter') || '{}');
    if (kept.status) S.status = kept.status;
    if (kept.side) S.side = kept.side;
  } catch (e) { /* a private window: the filter just is not remembered */ }

  function $(id) { return document.getElementById(id); }
  function esc(s) {
    return String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;')
      .replace(/>/g, '&gt;').replace(/"/g, '&quot;');
  }
  function finite(v) { return v !== null && v !== undefined && v !== '' && isFinite(v); }
  function px(v) {
    if (!finite(v)) return '—';
    v = Number(v);
    var dp = v >= 1000 ? 0 : v >= 100 ? 1 : 2;
    return v.toLocaleString('en-IN', { minimumFractionDigits: dp, maximumFractionDigits: dp });
  }
  function day(iso) {
    if (!iso) return '';
    var d = new Date(String(iso).slice(0, 10) + 'T00:00:00');
    if (isNaN(d)) return String(iso);
    return d.toLocaleDateString('en-IN', { weekday: 'short', day: 'numeric', month: 'short' });
  }
  function clock(iso) {
    var d = new Date(iso);
    if (isNaN(d)) return '';
    return d.toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit', timeZone: 'Asia/Kolkata' });
  }

  var STATUS = { forming: 'Forming now', confirmed: 'Confirmed at close', watching: 'Waiting for a trigger' };
  var TICKS = [['m', 'Trend'], ['a', 'Level'], ['e', 'Trigger'], ['x', 'Exit']];

  function triggered(r) { return r.status === 'forming' || r.status === 'confirmed'; }
  function shown() {
    var rows = (S.data && S.data.setups) || [];
    return rows.filter(function (r) {
      if (S.status === 'triggered' && !triggered(r)) return false;
      if (S.status === 'watching' && r.status !== 'watching') return false;
      if (S.side !== 'all' && r.side !== S.side) return false;
      return true;
    });
  }

  function statusLine(d) {
    var read = finite(d.read) ? d.read : d.universe;
    if (d.live && d.forming) {
      var age = finite(d.quote_age_s) ? (d.quote_age_s < 90 ? d.quote_age_s + ' seconds' : Math.round(d.quote_age_s / 60) + ' minutes') : '';
      return ['live', '<span><span class="pa-dot"></span><b>Live.</b> Reading today’s candle as it forms' +
        (age ? ', from quotes ' + esc(age) + ' old' : '') + '.</span>' +
        '<span>' + esc(read) + ' stocks read at ' + esc(clock(d.updated)) + '.</span>' +
        '<span>A setup marked Forming can still change before the 3:30 pm close.</span>'];
    }
    if (d.live) {
      return ['', '<span><span class="pa-dot"></span><b>Market closed.</b> These are the setups on the candle that closed on ' +
        esc(day(d.quote_day)) + '.</span><span>' + esc(read) + ' stocks read.</span>'];
    }
    if (d.market_open) {
      return ['', '<span><span class="pa-dot"></span><b>Live quotes are not arriving right now.</b> ' +
        'This shows the last closed candle, ' + esc(day(d.asof)) + ', until they do.</span>'];
    }
    return ['', '<span><span class="pa-dot"></span><b>Market closed.</b> These are the setups on the last closed candle, ' +
      esc(day(d.asof)) + '.</span><span>' + esc(read) + ' stocks read.</span>'];
  }

  function howBlock(d) {
    var four = (d.method || []).map(function (m) {
      return '<div><b><i>' + esc(String(m.k).toUpperCase() === 'X' ? 'E' : String(m.k).toUpperCase()) + '</i>' +
        esc(m.name) + '</b><p>' + esc(m.text) + '</p></div>';
    }).join('');
    return '<details class="pa-how" id="pa-how"><summary>How to read a card' +
      '<span>Four questions, asked in order. A setup needs three of the four to be listed.</span></summary>' +
      '<div class="pa-four">' + four + '</div>' +
      '<p class="pa-words"><b>Waiting for a trigger:</b> the price is at the level and the rest is in place, but no candle has shown a turn yet. ' +
      '<b>Forming now:</b> the trigger is there on today’s unfinished candle. ' +
      '<b>Confirmed at close:</b> the trigger is there on a candle that has closed. ' +
      'The method enters on the next open after a confirmed trigger, never in the middle of a candle. ' +
      '<b>ATR</b> is the stock’s average daily range; the stop sits one ATR beyond the level so ordinary noise does not hit it.</p>' +
      '</details>';
  }

  function chip(group, value, label, n) {
    var on = S[group] === value;
    return '<button type="button" class="chip" aria-pressed="' + on + '" data-g="' + group + '" data-v="' + value + '">' +
      esc(label) + (finite(n) ? '<em>' + n + '</em>' : '') + '</button>';
  }

  function filters(d) {
    var rows = d.setups || [];
    var nt = rows.filter(triggered).length, nw = rows.length - nt;
    var nb = rows.filter(function (r) { return r.side === 'bullish'; }).length;
    return '<div class="pa-filters">' +
      '<div class="pa-group"><span>Show</span>' +
        chip('status', 'all', 'All', rows.length) +
        chip('status', 'triggered', 'Trigger showing', nt) +
        chip('status', 'watching', 'Waiting for a trigger', nw) + '</div>' +
      '<div class="pa-group"><span>Direction</span>' +
        chip('side', 'all', 'Both') +
        chip('side', 'bullish', 'Bullish', nb) +
        chip('side', 'bearish', 'Bearish', rows.length - nb) + '</div>' +
      '</div>';
  }

  function card(r) {
    var bull = r.side === 'bullish';
    var chg = finite(r.change_pct)
      ? ' <span class="' + (r.change_pct > 0 ? 'chg-up' : r.change_pct < 0 ? 'chg-down' : '') + '">' +
        Math.abs(r.change_pct).toFixed(2) + '%</span>' : '';
    var ticks = TICKS.map(function (t) {
      var on = r.ticks && r.ticks[t[0]];
      return '<li class="' + (on ? 'on' : '') + '">' + t[1] +
        '<span class="pa-sr">' + (on ? ' yes' : ' not yet') + '</span></li>';
    }).join('');
    var zone = r.zone && px(r.zone[0]) !== px(r.zone[1]) ? px(r.zone[0]) + ' – ' + px(r.zone[1]) : px(r.zone && r.zone[0]);
    var entryLabel = r.setup === 'coiled' ? (bull ? 'Starts above' : 'Starts below') : 'Entry near';
    var levels =
      '<div><dt>Level</dt><dd>' + zone + '</dd></div>' +
      '<div><dt>' + entryLabel + '</dt><dd>' + px(r.entry) + '</dd></div>' +
      '<div><dt>Stop</dt><dd>' + px(r.stop) + '</dd></div>' +
      '<div><dt>Target</dt><dd>' + (finite(r.target) ? px(r.target) : 'Trail') + '</dd></div>' +
      '<div><dt>Reward : risk</dt><dd>' + (finite(r.rr) ? Number(r.rr).toFixed(1) + ' : 1' : '—') + '</dd></div>' +
      '<div><dt>Risk</dt><dd>' + (finite(r.risk_pct) ? Number(r.risk_pct).toFixed(1) + '%' : '—') + '</dd></div>';
    var why = (r.why || []).map(function (w) { return '<li>' + esc(w) + '</li>'; }).join('');
    var warn = (r.warn || []).map(function (w) { return '<p class="pa-warn">' + esc(w) + '</p>'; }).join('');
    return '<article class="pa-card">' +
      '<div class="pa-top">' +
        '<a class="pa-sym" href="stock.html?ticker=' + encodeURIComponent(r.symbol) + '">' + esc(r.symbol) + '</a>' +
        '<span class="pa-px">₹' + px(r.price) + chg + '</span>' +
        '<span class="pa-pill ' + esc(r.status) + '">' + esc(STATUS[r.status] || r.status) + '</span>' +
      '</div>' +
      '<h3 class="pa-title">' + esc(r.title) +
        '<span class="pa-side">' + (bull ? '▲ Bullish' : '▼ Bearish') +
        (r.sector ? ' · ' + esc(r.sector) : '') + '</span></h3>' +
      '<ul class="pa-ticks" aria-label="What this setup has">' + ticks + '</ul>' +
      '<dl class="pa-levels">' + levels + '</dl>' +
      '<ul class="pa-why">' + why + '</ul>' + warn +
      '</article>';
  }

  function body() {
    var d = S.data;
    if (S.error && !d) {
      return '<p class="pa-err">' + esc(S.error) + '<button type="button" id="pa-retry">Try again</button></p>';
    }
    if (!d) {
      return '<p class="pa-wait">Reading the bars…<small>The first answer can take a few seconds if the server was asleep.</small></p>';
    }
    if (d.state !== 'ok') {
      return '<p class="pa-none">' + (d.building
        ? 'Reading a year of daily bars for the most-traded stocks. This takes about two minutes and happens once.'
        : esc(d.note || 'The daily bars have not been read yet.')) +
        '<small>The page fills in by itself when they are in.</small></p>' +
        '<p class="pa-disc">' + esc(d.disclaimer || '') + '</p>';
    }
    var st = statusLine(d);
    var rows = shown();
    var list = rows.length
      ? '<div class="pa-list">' + rows.map(card).join('') + '</div>'
      : '<p class="pa-none">' + ((d.setups || []).length
          ? 'No setup matches these filters.'
          : 'No stock is showing a setup on this candle.') +
        '<small>That is normal. Most stocks, most of the time, are in the middle of nowhere, and the method’s first rule is to wait.</small></p>';
    return '<p class="pa-status ' + st[0] + '" role="status">' + st[1] + '</p>' +
      howBlock(d) + filters(d) + list +
      (S.error ? '<p class="pa-err">' + esc(S.error) + '</p>' : '') +
      '<p class="pa-disc">' + esc(d.disclaimer || '') + ' Bearish setups are shown because they warn a holder; ' +
      'shares cannot be sold short overnight in the cash market.</p>';
  }

  function draw() {
    var root = $('view-priceaction');
    if (!root) return;
    var how = $('pa-how'), open = how && how.open;
    if (!S.built) {
      root.innerHTML = '<div class="pa">' +
        '<header class="pa-head"><p class="pa-kick">Ideas</p><h2>Price action</h2>' +
        '<p class="pa-lede">Stocks that are at a support or resistance level right now, and what the candle there is saying. ' +
        'Read from the live bars of the most-traded NSE stocks during market hours, and from the last closed candle after them.</p></header>' +
        '<div id="pa-body"></div></div>';
      S.built = true;
      root.addEventListener('click', function (ev) {
        var b = ev.target.closest('button');
        if (!b) return;
        if (b.id === 'pa-retry') { load(); return; }
        if (b.dataset.g) {
          S[b.dataset.g] = b.dataset.v;
          try { localStorage.setItem('altaha-pa-filter', JSON.stringify({ status: S.status, side: S.side })); } catch (e) { /* not remembered */ }
          draw();
        }
      });
    }
    $('pa-body').innerHTML = body();
    if (open && $('pa-how')) $('pa-how').open = true;
  }

  function load() {
    if (S.loading) return;
    S.loading = true;
    var seq = ++S.seq;
    var ctl = ('AbortController' in window) ? new AbortController() : null;
    var kill = setTimeout(function () { if (ctl) ctl.abort(); }, 45000);
    fetch(API + '/price-action', ctl ? { signal: ctl.signal } : undefined)
      .then(function (r) {
        if (!r.ok) throw new Error('The server answered ' + r.status + '.');
        return r.json();
      })
      .then(function (d) { if (seq === S.seq) { S.data = d; S.error = null; } })
      .catch(function () {
        if (seq === S.seq) S.error = 'Could not reach the server. ' + (S.data ? 'Showing the last answer.' : '');
      })
      .then(function () {
        clearTimeout(kill);
        S.loading = false;
        if (S.on) { draw(); schedule(); }
      });
  }

  /* Ask again while this tab is on screen and there is something to wait
     for: an open market, or the first read of the bars. */
  function schedule() {
    clearTimeout(S.timer);
    if (!S.on) return;
    var d = S.data || {};
    var waiting = !S.data || d.market_open || d.building || d.state !== 'ok';
    S.timer = setTimeout(function () {
      if (document.hidden) { schedule(); return; }
      load();
    }, waiting ? POLL : POLL * 10);
  }

  function open() {
    S.on = true;
    draw();
    load();
  }
  function close() {
    S.on = false;
    clearTimeout(S.timer);
  }

  // A #research/priceaction address can switch to the tab before this
  // deferred file has run, and then nobody called open(). Check once the
  // page has settled, the way strategy-lab.js does.
  function openIfShowing() {
    var v = $('view-priceaction');
    if (v && v.style.display === 'block' && !S.built) open();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', function () { setTimeout(openIfShowing, 0); });
  else setTimeout(openIfShowing, 0);

  window.AltahaPriceAction = { open: open, close: close };
})();
