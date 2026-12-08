/* Altaha — IPO desk (Market → IPOs)

   WHAT THIS TAB IS FOR
   A reader deciding whether to apply to a public issue. The board lists every
   issue on NSE by where it stands (taking bids, opening soon, waiting to
   list, recently listed). Opening one answers, in order: which company is
   it, how is the bidding going, what would applying cost and what are the
   odds, what is the grey market paying, is the business growing, is the
   price fair against its peers, what does its own prospectus warn about,
   and how the evidence adds up.

   WHERE IT COMES FROM
   The server (backend/ipo.py, /ipo and /ipo/{symbol}) reads NSE's issue
   lists and bid figures and the Red Herring Prospectus from the exchange's
   archive. This file draws that, and asks again every minute while bids are
   being taken and the tab is the one on screen. The rules it follows rather
   than draws (clocks, odds, orders) are in ipo-logic.js.

   THE GREY-MARKET PREMIUM has no official source. The page shows quotes the
   site's owner has recorded, says so, and says when there is none.

   Nothing here says apply or do not apply. The evidence is set out for and
   against; the last line of the page says that in the server's own words.

   MOTION
   Things arrive in a "pre" state and are released on the next frame, so a
   ring draws and a bar fills once, when it is first seen. The resting state
   needs no script and no animation: with motion switched off, or a script
   that never runs, everything is simply there. A count that runs up always
   ends on the exact figure.

   ADDRESS
   #discover/ipo is the board, #discover/ipo/SYMBOL one issue. Cards are
   plain links, so Back and a shared link both work.
*/

(function () {
  'use strict';
  if (window.AltahaIPO) return;
  var L = window.AltahaIPOLogic;
  if (!L) return;

  var API = (typeof API_BASE !== 'undefined' && API_BASE) ? API_BASE
    : (window.API_BASE || 'https://taha-project.onrender.com');
  var ADMIN_STORE = 'altaha-admin-key';
  var PREFS = 'altaha-ipo-view';

  var S = {
    on: false, built: false, timer: null, tick: null,
    board: null, boardErr: null, boardAt: 0, boardBusy: false, boardSeq: 0, boardDrawn: false,
    stage: null, brd: 'all', sort: {}, q: '', compare: [],
    sym: null, detail: null, detailErr: null, detailBusy: false, detailSeq: 0, sig: {},
    lots: null, riskQ: '', riskTag: null, riskAll: false,
    decisions: {}, quotes: {}, quotesAt: 0, quotesBusy: false, last: {}, note: null
  };
  try {
    var kept = JSON.parse(localStorage.getItem(PREFS) || '{}');
    if (kept.brd) S.brd = kept.brd;
    if (kept.sort && typeof kept.sort === 'object') S.sort = kept.sort;
  } catch (e) { /* a private window: the view just is not remembered */ }
  try { S.decisions = L.loadDecisions(localStorage); } catch (e) { S.decisions = {}; }

  function $(id) { return document.getElementById(id); }
  function esc(s) {
    return String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;')
      .replace(/>/g, '&gt;').replace(/"/g, '&quot;');
  }
  var finite = L.finite;
  function clock(iso) {
    var d = new Date(iso);
    if (isNaN(d)) return '';
    return d.toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit', timeZone: 'Asia/Kolkata' });
  }
  function stamp(iso) {
    var d = new Date(iso);
    if (isNaN(d)) return '';
    return d.toLocaleDateString('en-IN', { day: 'numeric', month: 'short', timeZone: 'Asia/Kolkata' }) + ', ' + clock(iso);
  }
  function shortName(name) {
    return String(name || '').replace(/\s+(Limited|Ltd\.?)\s*$/i, '').trim();
  }
  function shares(n) {
    if (!finite(n)) return '—';
    n = Number(n);
    if (n >= 1e7) return (n / 1e7).toFixed(2) + ' crore';
    if (n >= 1e5) return (n / 1e5).toFixed(1) + ' lakh';
    return Math.round(n).toLocaleString('en-IN');
  }
  function motionOff() {
    try {
      if (document.documentElement.getAttribute('data-motion') === 'off') return true;
      return window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    } catch (e) { return true; }
  }
  function adminKey() {
    try { return localStorage.getItem(ADMIN_STORE) || sessionStorage.getItem(ADMIN_STORE) || ''; } catch (e) { return ''; }
  }
  function savePrefs() {
    try { localStorage.setItem(PREFS, JSON.stringify({ brd: S.brd, sort: S.sort })); } catch (e) { /* not remembered */ }
  }
  function symFromHash() {
    var parts = (location.hash || '').replace(/^#/, '').split('/');
    var k = parts.indexOf('ipo');
    var raw = k >= 0 ? decodeURIComponent(parts[k + 1] || '') : '';
    raw = raw.toUpperCase();
    return /^[A-Z0-9&-]{1,20}$/.test(raw) ? raw : null;
  }
  function href(sym) { return '#discover/ipo' + (sym ? '/' + encodeURIComponent(sym) : ''); }

  /* ── motion ───────────────────────────────────────────────────────────── */

  /* Put `el` (and what is in it) in its pre state, and let go of it on the
     next painted frame. A timer lets go too, for a tab that is not painting. */
  function arrive(el) {
    if (!el || motionOff()) return;
    el.classList.add('ipo-pre');
    var done = false;
    function go() { if (!done) { done = true; el.classList.remove('ipo-pre'); counts(el); } }
    if (window.requestAnimationFrame) requestAnimationFrame(function () { requestAnimationFrame(go); });
    setTimeout(go, 320);
  }

  /* Sections of an issue arrive as they are scrolled to. */
  var seen = null;
  function watch(root) {
    if (motionOff() || !('IntersectionObserver' in window)) return;
    if (!seen) {
      seen = new IntersectionObserver(function (entries) {
        entries.forEach(function (en) {
          if (!en.isIntersecting) return;
          seen.unobserve(en.target);
          en.target.classList.remove('ipo-pre');
          counts(en.target);
        });
      }, { rootMargin: '0px 0px -8% 0px', threshold: 0.05 });
    }
    var list = [].slice.call(root.querySelectorAll('.ipo-sec'));
    list.forEach(function (sec) { sec.classList.add('ipo-pre'); seen.observe(sec); });
    // Whatever the observer has not released in a while is released anyway:
    // a section must never stay invisible because a callback did not come.
    setTimeout(function () {
      list.forEach(function (sec) { if (sec.classList.contains('ipo-pre')) { seen.unobserve(sec); sec.classList.remove('ipo-pre'); } });
    }, 4000);
  }

  var FORMAT = {
    times: L.times,
    int: function (v) { return String(Math.round(v)); },
    pct: function (v) { return L.pct(v, 1); },
    cr: L.crore,
    rs: function (v) { return L.rupees(v, 0); }
  };
  /* Run the figures in `root` up from nothing to their value. The element
     already holds its final text; this only plays over it. */
  function counts(root) {
    if (motionOff() || !root) return;
    [].forEach.call(root.querySelectorAll('[data-n]'), function (el) {
      if (el.getAttribute('data-ran')) return;
      el.setAttribute('data-ran', '1');
      var to = Number(el.getAttribute('data-n')), fmt = FORMAT[el.getAttribute('data-f')] || FORMAT.int;
      var final = el.textContent;
      if (!isFinite(to) || !window.requestAnimationFrame) return;
      var t0 = null, dur = 900, over = false;
      function end() { if (!over) { over = true; el.textContent = final; } }
      function step(ts) {
        if (over) return;
        if (t0 === null) t0 = ts;
        var p = Math.min(1, (ts - t0) / dur), e = 1 - Math.pow(1 - p, 3);
        if (p >= 1) { end(); return; }
        el.textContent = fmt(to * e);
        requestAnimationFrame(step);
      }
      requestAnimationFrame(step);
      setTimeout(end, dur + 250);
    });
  }

  /* ── pieces shared by the board and an issue ──────────────────────────── */

  function ringSvg(timesNow, size) {
    var g = L.ring(timesNow, 26);
    return '<span class="ipo-ring' + (g.full ? ' full' : '') + (size ? ' ' + size : '') + '" role="img" aria-label="Subscribed ' +
      esc(L.times(timesNow)) + '">' +
      '<svg viewBox="0 0 64 64" aria-hidden="true"><circle class="bg" cx="32" cy="32" r="26"/>' +
      '<circle class="fg" cx="32" cy="32" r="26" style="--dash:' + g.dash.toFixed(2) + '"/></svg>' +
      '<b data-n="' + Number(timesNow) + '" data-f="times">' + esc(L.times(timesNow)) + '</b></span>';
  }

  function gmpChip(g, big) {
    if (!g || !finite(g.value)) return '<span class="ipo-gmp none">No grey-market quote</span>';
    var v = Number(g.value), dir = v > 0 ? 'chg-up' : v < 0 ? 'chg-down' : '';
    return '<span class="ipo-gmp' + (g.stale ? ' stale' : '') + (big ? ' big' : '') + '">' +
      '<i>GMP</i> <b class="' + dir + '">' + esc(L.rupees(Math.abs(v))) + '</b>' +
      (finite(g.pct) ? ' <span>' + esc(L.signed(g.pct, 1)) + '%</span>' : '') +
      (g.stale ? ' <em>old quote</em>' : '') + '</span>';
  }

  function sparkSvg(points, cls) {
    var s = L.spark((points || []).map(function (p) { return p.gmp; }), 96, 28, 3);
    if (!s || s.points.length < 2) return '';
    return '<svg class="ipo-spark ' + (cls || '') + '" viewBox="0 0 96 28" aria-hidden="true">' +
      '<path d="' + s.d + '" pathLength="1"/><circle cx="' + s.last[0] + '" cy="' + s.last[1] + '" r="2.5"/></svg>';
  }

  function decisionMark(sym) {
    var d = S.decisions[sym];
    if (!d || !d.choice) return '';
    return '<span class="ipo-mine ' + esc(d.choice) + '">' + esc(L.choiceWord(d.choice)) + '</span>';
  }

  function evidenceLine(i) {
    if (finite(i.score)) {
      return '<span class="ipo-ev" title="' + esc(i.verdict || '') + '"><span class="ipo-evbar"><i style="--w:' + Number(i.score) + '%"></i></span>' +
        '<span>Evidence <b>' + Math.round(i.score) + '</b> of 100 · ' + esc(L.bandWord(i.band)) + '</span></span>';
    }
    if (i.rhp === 'reading') return '<span class="ipo-ev wait"><span class="ipo-spin"></span>Reading the prospectus…</span>';
    if (i.band === 'thin') return '<span class="ipo-ev wait">Not enough published yet to weigh</span>';
    return '<span class="ipo-ev wait">Open it to weigh the evidence</span>';
  }

  /* ════════════════════════════ THE BOARD ════════════════════════════════ */

  function statusLine(b) {
    var open = (b.counts || {}).open || 0;
    var read = b.asof ? ' Read at ' + esc(clock(b.asof)) + '.' : '';
    if (b.bidding_now && open) {
      return '<p class="ipo-status live" role="status"><span class="ipo-dot"></span><span><b>Bidding is open.</b> ' +
        open + (open === 1 ? ' issue is' : ' issues are') + ' taking bids until 5 pm; the figures refresh every minute.' + read + '</span></p>';
    }
    if (open) {
      return '<p class="ipo-status" role="status"><span class="ipo-dot"></span><span><b>Bidding is shut for the day.</b> ' +
        open + (open === 1 ? ' issue reopens' : ' issues reopen') + ' at 10 am on the next working day.' + read + '</span></p>';
    }
    return '<p class="ipo-status" role="status"><span class="ipo-dot"></span><span><b>No issue is taking bids right now.</b>' + read + '</span></p>';
  }

  /* The open issues, passing by. A second copy follows the first so the loop
     has no seam; it is hidden from readers and stopped when motion is off. */
  function tape(b) {
    var rows = L.order(L.keep(b.issues, { stage: 'open' }), 'times').filter(function (i) { return finite(i.times); });
    if (rows.length < 3) return '';
    var one = rows.map(function (i) {
      var was = S.last[i.symbol], up = finite(was) && i.times > was;
      return '<a href="' + href(i.symbol) + '" tabindex="-1"><span class="t-ticker">' + esc(i.symbol) + '</span> <b>' + esc(L.times(i.times)) + '</b>' +
        (up ? ' <span class="chg-up" title="Up since the last read"></span>' : '') +
        (i.gmp && finite(i.gmp.pct) ? ' <em>GMP ' + esc(L.signed(i.gmp.pct, 0)) + '%</em>' : '') + '</a>';
    }).join('');
    return '<div class="ipo-tape" aria-hidden="true"><div class="ipo-tape-run" style="--secs:' + Math.max(24, rows.length * 6) + 's">' +
      '<div>' + one + '</div><div>' + one + '</div></div></div>';
  }

  function stageTabs(b) {
    var c = L.counts(b.issues);
    return '<div class="ipo-stages" role="tablist" aria-label="Where the issue stands">' + L.STAGES.map(function (s) {
      var on = S.stage === s.id;
      return '<button type="button" role="tab" class="ipo-stage' + (on ? ' on' : '') + '" aria-selected="' + on + '" data-stage="' + s.id + '">' +
        '<b data-n="' + c[s.id] + '" data-f="int">' + c[s.id] + '</b><span>' + esc(s.label) + '</span></button>';
    }).join('') + '</div>';
  }

  function tools() {
    var sorts = L.SORTS[S.stage] || [], cur = S.sort[S.stage] || (sorts[0] || [])[0];
    function chip(v, label) {
      return '<button type="button" class="chip" aria-pressed="' + (S.brd === v) + '" data-brd="' + v + '">' + label + '</button>';
    }
    return '<div class="ipo-tools">' +
      '<div class="ipo-group"><span>Board</span>' + chip('all', 'All') + chip('main', 'Mainboard') + chip('sme', 'SME') + '</div>' +
      '<label class="ipo-group"><span>Order</span><select id="ipo-sort" class="field">' + sorts.map(function (o) {
        return '<option value="' + o[0] + '"' + (o[0] === cur ? ' selected' : '') + '>' + esc(o[1]) + '</option>';
      }).join('') + '</select></label>' +
      '<label class="ipo-group ipo-find"><span class="ipo-sr">Find an issue</span>' +
      '<input id="ipo-q" class="field" type="search" placeholder="Find a company" autocomplete="off" value="' + esc(S.q) + '"></label>' +
      '</div>';
  }

  function cardLead(i) {
    if ((i.stage === 'open' || i.stage === 'closed') && finite(i.times)) return ringSvg(i.times);
    if (i.stage === 'listed') {
      var q = S.quotes[i.symbol], g = q && finite(q.ltp) ? L.listingGain(i.issue_price, q.ltp) : null;
      if (finite(g)) {
        return '<span class="ipo-lead move"><b class="' + (g >= 0 ? 'chg-up' : 'chg-down') + '">' + esc(Math.abs(g).toFixed(1)) + '%</b><small>since issue</small></span>';
      }
      return '<span class="ipo-lead"><b>' + esc(L.band(i)) + '</b><small>issue price</small></span>';
    }
    var day = i.stage === 'upcoming' ? i.open : (i.listing || i.listing_expected);
    var p = String(day || '').split('-');
    if (p.length === 3) {
      return '<span class="ipo-lead date"><b>' + (+p[2]) + '</b><small>' + esc(L.dayWords(day).split(' ')[2] || '') + '</small></span>';
    }
    return '<span class="ipo-lead"><b>—</b><small>dates awaited</small></span>';
  }

  function card(i, k, now) {
    var cd = L.countdown(i, now), sym = i.symbol;
    var facts = [['Price', L.band(i)]];
    if (i.stage === 'listed') {
      var q = S.quotes[sym];
      facts.push(['Last price', q && finite(q.ltp) ? L.rupees(q.ltp, 2) : '—']);
      if (finite(i.times_detail)) facts.push(['Was subscribed', L.times(i.times_detail)]);
      else facts.push(['Listed', i.listing ? L.dayWords(i.listing) : '—']);
    } else {
      facts.push(['Minimum', finite(i.min_amount) ? L.rupees(i.min_amount, 0) : '—']);
      facts.push(['Size', L.crore(finite(i.total_cr) ? i.total_cr : i.size_cr)]);
    }
    var prog = i.stage === 'open' ? L.progress(i, now) : null;
    var picked = S.compare.indexOf(sym) >= 0;
    return '<article class="ipo-card' + (cd.urgent ? ' urgent' : '') + '" style="--i:' + Math.min(k, 12) + '" data-sym="' + esc(sym) + '">' +
      '<div class="ipo-card-top">' + cardLead(i) +
        '<div class="ipo-card-id"><h3><a href="' + href(sym) + '">' + esc(shortName(i.name) || sym) + '</a></h3>' +
        '<p class="ipo-sub"><span class="t-ticker">' + esc(sym) + '</span><span>' + (i.board === 'sme' ? 'SME' : 'Mainboard') + '</span>' + decisionMark(sym) + '</p>' +
        '<p class="ipo-clock' + (cd.urgent ? ' urgent' : '') + '"' + (cd.live ? ' data-cd="' + esc(sym) + '"' : '') + '>' + esc(cd.text) + '</p></div>' +
      '</div>' +
      (prog !== null ? '<div class="ipo-time" title="How much of the bidding window has gone"><i style="--w:' + (100 * prog).toFixed(1) + '%"></i></div>' : '') +
      (i.about ? '<p class="ipo-about">' + esc(i.about) + '</p>' : '') +
      '<dl class="ipo-facts">' + facts.map(function (f) { return '<div><dt>' + f[0] + '</dt><dd>' + esc(f[1]) + '</dd></div>'; }).join('') + '</dl>' +
      '<div class="ipo-card-foot">' + (i.stage === 'listed' ? '' : gmpChip(i.gmp) + sparkSvg(i.gmp && i.gmp.points)) + evidenceLine(i) + '</div>' +
      '<div class="ipo-card-acts"><label class="ipo-cmp"><input type="checkbox" data-cmp="' + esc(sym) + '"' + (picked ? ' checked' : '') + '> Compare</label>' +
        '<a class="ipo-go" href="' + href(sym) + '" aria-label="Open ' + esc(shortName(i.name) || sym) + '">Open<span aria-hidden="true"> →</span></a></div>' +
      '</article>';
  }

  function shownIssues(b) {
    var rows = L.keep(b.issues, { stage: S.stage, board: S.brd, q: S.q });
    var sorts = L.SORTS[S.stage] || [], key = S.sort[S.stage] || (sorts[0] || [])[0];
    var gains = {};
    rows.forEach(function (i) {
      var q = S.quotes[i.symbol];
      if (q && finite(q.ltp)) gains[i.symbol] = L.listingGain(i.issue_price, q.ltp);
    });
    return L.order(rows, key, { gains: gains });
  }

  function gridHtml(b) {
    var rows = shownIssues(b), now = Date.now();
    if (!rows.length) {
      var st = L.STAGES.filter(function (s) { return s.id === S.stage; })[0] || {};
      var any = L.keep(b.issues, { stage: S.stage }).length;
      return '<p class="ipo-none">' + (any ? 'No issue matches these filters.' : esc(st.empty || 'Nothing here.')) +
        (S.stage === 'open' ? '<small>Issues come in clusters. The Opening soon tab shows what is next.</small>' : '') + '</p>';
    }
    return rows.map(function (i, k) { return card(i, k, now); }).join('');
  }

  function compareHtml(b) {
    var by = {};
    (b.issues || []).forEach(function (i) { by[i.symbol] = i; });
    var rows = S.compare.map(function (s) { return by[s]; }).filter(Boolean);
    if (!rows.length) return '';
    if (rows.length === 1) {
      return '<div class="ipo-cmpbox"><p class="ipo-cmp-hint"><b>' + esc(shortName(rows[0].name)) + '</b> is picked. Tick one or two more to see them side by side.' +
        '<button type="button" class="btn-ghost" data-act="cmp-clear">Clear</button></p></div>';
    }
    var now = Date.now();
    function line(label, fn) {
      return '<tr><th scope="row">' + label + '</th>' + rows.map(function (i) { return '<td class="num">' + fn(i) + '</td>'; }).join('') + '</tr>';
    }
    return '<div class="ipo-cmpbox"><div class="ipo-cmp-head"><h3>Side by side</h3>' +
      '<button type="button" class="btn-ghost" data-act="cmp-clear">Clear</button></div>' +
      '<div class="ipo-scroll"><table class="ipo-cmptable"><thead><tr><th></th>' + rows.map(function (i) {
        return '<th scope="col" class="num"><a href="' + href(i.symbol) + '">' + esc(shortName(i.name)) + '</a></th>';
      }).join('') + '</tr></thead><tbody>' +
      line('Where it stands', function (i) { return esc(L.countdown(i, now).text); }) +
      line('Price', function (i) { return esc(L.band(i)); }) +
      line('Minimum application', function (i) { return esc(finite(i.min_amount) ? L.rupees(i.min_amount, 0) : '—'); }) +
      line('Issue size', function (i) { return esc(L.crore(finite(i.total_cr) ? i.total_cr : i.size_cr)); }) +
      line('Subscribed overall', function (i) { return esc(L.times(finite(i.times) ? i.times : i.times_detail)); }) +
      line('Institutions', function (i) { return esc(L.times(i.qib)); }) +
      line('Retail', function (i) { return esc(L.times(i.retail)); }) +
      line('Grey-market premium', function (i) { return i.gmp && finite(i.gmp.pct) ? esc(L.signed(i.gmp.pct, 1)) + '%' : '—'; }) +
      line('Goes to sellers, not the company', function (i) { return esc(finite(i.ofs_pct) ? L.pct(i.ofs_pct, 0) : '—'); }) +
      line('Evidence score', function (i) { return finite(i.score) ? '<b>' + Math.round(i.score) + '</b> · ' + esc(L.bandWord(i.band)) : '—'; }) +
      line('For · in between · against', function (i) { return finite(i.good) ? i.good + ' · ' + i.mixed + ' · ' + i.bad : '—'; }) +
      '</tbody></table></div>' +
      '<p class="ipo-fine">A dash means the figure has not been published or read yet. Open an issue for the working behind each line.</p></div>';
  }

  var HOW = '<details class="ipo-how"><summary>How to read this page<span>What the figures mean, and where they come from.</span></summary><div class="ipo-how-in">' +
    '<div><b>Subscribed</b><p>Shares bid for, divided by shares on offer, across NSE and BSE. 1× means the issue is exactly covered. The ring fills at 1×.</p></div>' +
    '<div><b>Grey-market premium (GMP)</b><p>What unlisted shares are quoted at informally, above the issue price. It is unofficial, unregulated and often wrong. Shown only when a quote has been recorded.</p></div>' +
    '<div><b>Evidence score</b><p>Published facts weighed for and against: demand, growth, profit, debt, cash, price against peers, who gets the money, and the warnings in the prospectus. It is arithmetic, not advice.</p></div>' +
    '<div><b>Dates</b><p>Bids are taken 10 am to 5 pm. Allotment is the next working day after closing, listing on the third. Dates not yet reached are expected, not confirmed.</p></div>' +
    '</div></details>';

  function boardHtml() {
    var b = S.board;
    var head = '<header class="ipo-head"><p class="ipo-kick">Market</p><h2>IPO desk</h2>' +
      '<p class="ipo-lede">Every public issue on NSE: which company it is, how the bidding is going, what the grey market is paying, ' +
      'and what its own prospectus warns about. Open one to weigh whether to apply.</p></header>';
    if (!b) {
      if (S.boardErr) {
        return head + '<p class="ipo-none">' + esc(S.boardErr) + '<small><button type="button" class="btn-secondary" data-act="retry">Try again</button></small></p>';
      }
      return head + '<div class="ipo-grid" aria-busy="true">' + [0, 1, 2, 3, 4, 5].map(function () {
        return '<div class="ipo-card ipo-ghost"><div class="skeleton ipo-sk-a"></div><div class="skeleton ipo-sk-b"></div><div class="skeleton ipo-sk-c"></div></div>';
      }).join('') + '</div><p class="ipo-fine">Asking the exchange for its issue lists…</p>';
    }
    if (b.available === false || !(b.issues || []).length) {
      return head + '<p class="ipo-none">' + esc(b.message || 'The exchange’s issue lists could not be read just now.') +
        '<small>This page fills in by itself when they can be. <button type="button" class="btn-secondary" data-act="retry">Try again</button></small></p>' +
        '<p class="ipo-disc">' + esc(b.disclaimer || '') + '</p>';
    }
    return head + statusLine(b) + tape(b) + stageTabs(b) + tools() +
      '<div class="ipo-grid" id="ipo-grid">' + gridHtml(b) + '</div>' +
      '<div id="ipo-compare">' + compareHtml(b) + '</div>' +
      (S.boardErr ? '<p class="ipo-err">' + esc(S.boardErr) + '</p>' : '') +
      (b.warming ? '<p class="ipo-fine"><span class="ipo-spin"></span>Filling in each issue’s details and reading prospectuses. Cards update by themselves.</p>' : '') +
      HOW + '<p class="ipo-disc">' + esc(b.disclaimer || '') + '</p>';
  }

  /* `fresh` plays the arrival: on the first paint and when the reader
     changes what is shown, never on a background refresh. */
  function drawBoard(fresh) {
    var box = $('ipo-board');
    if (!box) return;
    var q = $('ipo-q'), hadFocus = q && document.activeElement === q, caret = hadFocus ? q.selectionStart : 0;
    var how = box.querySelector('.ipo-how'), open = how && how.open;
    box.innerHTML = boardHtml();
    if (open && box.querySelector('.ipo-how')) box.querySelector('.ipo-how').open = true;
    if (hadFocus && $('ipo-q')) { $('ipo-q').focus(); try { $('ipo-q').setSelectionRange(caret, caret); } catch (e) { /* not a text field */ } }
    if (fresh && S.board) { arrive(box.querySelector('.ipo-stages')); arrive($('ipo-grid')); }
    S.boardDrawn = !!S.board;
  }

  function drawGrid(fresh) {
    var g = $('ipo-grid');
    if (!g || !S.board) return drawBoard(fresh);
    g.innerHTML = gridHtml(S.board);
    if (fresh) arrive(g);
    var c = $('ipo-compare');
    if (c) c.innerHTML = compareHtml(S.board);
  }

  /* ════════════════════════════ ONE ISSUE ════════════════════════════════ */

  function sec(id, kicker, title, body, extra) {
    return '<section class="ipo-sec' + (extra ? ' ' + extra : '') + '" id="ipo-s-' + id + '" aria-labelledby="ipo-h-' + id + '">' +
      '<div class="ipo-sec-head"><p class="ipo-kick">' + kicker + '</p><h3 id="ipo-h-' + id + '">' + title + '</h3></div>' + body + '</section>';
  }
  function src(text) { return '<p class="ipo-src">' + text + '</p>'; }
  function page(n) { return finite(n) ? 'p. ' + Number(n) : ''; }

  function dialSvg(sc) {
    var v = sc && finite(sc.value) ? Number(sc.value) : null, g = L.dial(v, 64);
    return '<div class="ipo-dial" role="img" aria-label="' + (v === null ? 'Not enough read to score' : 'Evidence score ' + v + ' of 100') + '">' +
      '<svg viewBox="0 0 160 88" aria-hidden="true"><path class="bg" d="M16 80 A64 64 0 0 1 144 80"/>' +
      '<path class="fg" d="M16 80 A64 64 0 0 1 144 80" style="--dash:' + g.dash.toFixed(2) + '"/></svg>' +
      '<div class="ipo-dial-n">' + (v === null ? '<b>—</b>' : '<b data-n="' + v + '" data-f="int">' + v + '</b>') + '<small>of 100</small></div></div>';
  }

  function heroHtml(d) {
    var i = d.issue || {}, info = d.info || {}, sc = d.score || {}, size = info.size || {};
    var cd = L.countdown(i, Date.now());
    var chips = ['<span class="chip">' + (i.board === 'sme' ? 'SME board' : 'Mainboard') + '</span>'];
    if (info.method) chips.push('<span class="chip">' + esc(info.method) + '</span>');
    if (i.kind) chips.push('<span class="chip">' + esc(i.kind) + '</span>');
    var facts = [
      ['Price', L.band(i)],
      ['Minimum application', finite(d.min_amount) ? L.rupees(d.min_amount, 0) + (finite(info.lot) ? ' · ' + (d.min_lots > 1 ? d.min_lots + ' lots of ' : '') + info.lot + ' shares' : '') : '—'],
      ['Issue size', L.crore(finite(size.total_cr) ? size.total_cr : i.size_cr)],
      [i.listing ? 'Listed' : 'Listing', i.listing ? L.dayWords(i.listing, true) : (i.listing_expected ? L.dayWords(i.listing_expected) + ' (expected)' : '—')]
    ];
    var counts3 = finite(sc.read) && sc.read ? '<p class="ipo-tally"><span class="for">' + sc.good + ' for</span><span class="mid">' + sc.mixed + ' in between</span><span class="against">' + sc.bad + ' against</span></p>' : '';
    return '<div class="ipo-hero">' +
      '<div class="ipo-hero-main">' +
        '<p class="ipo-chips"><span class="t-ticker">' + esc(d.symbol) + '</span>' + chips.join('') + decisionMark(d.symbol) + '</p>' +
        '<h2>' + esc(shortName(i.name || info.name) || d.symbol) + '</h2>' +
        '<p class="ipo-clock big' + (cd.urgent ? ' urgent' : '') + '"' + (cd.live ? ' data-cd="' + esc(d.symbol) + '"' : '') + '>' + esc(cd.text) + '</p>' +
        '<dl class="ipo-facts wide">' + facts.map(function (f) { return '<div><dt>' + f[0] + '</dt><dd>' + esc(f[1]) + '</dd></div>'; }).join('') + '</dl>' +
      '</div>' +
      '<div class="ipo-hero-score">' + dialSvg(sc) +
        '<p class="ipo-verdict">' + esc(sc.label || '') + '</p>' + counts3 +
        '<p class="ipo-fine">' + (finite(sc.coverage) ? 'Read ' + sc.coverage + '% of what this page looks for. ' : '') +
        '<a href="#ipo-s-verdict" data-jump="verdict">See the evidence</a></p>' +
      '</div></div>';
  }

  var JUMPS = [['company', 'The company'], ['dates', 'Dates'], ['demand', 'Bidding'], ['apply', 'Applying'], ['gmp', 'Grey market'],
               ['numbers', 'Growth'], ['price', 'Price'], ['risks', 'Risks'], ['verdict', 'Evidence']];
  function jumpsHtml() {
    return '<nav class="ipo-jumps" aria-label="Sections of this issue">' + JUMPS.map(function (j) {
      return '<a href="#ipo-s-' + j[0] + '" data-jump="' + j[0] + '">' + j[1] + '</a>';
    }).join('') + '</nav>';
  }

  function readingNote(rhp, what) {
    var st = (rhp || {}).state;
    if (st === 'reading') return '<p class="ipo-wait"><span class="ipo-spin"></span>Reading the prospectus. ' + what + ' will appear here in a moment.</p>';
    if (st === 'unreadable') return '<p class="ipo-wait">The prospectus could not be read by this page. ' + what + ' is in the document itself, linked at the end.</p>';
    if (st === 'none') return '<p class="ipo-wait">The exchange has not published a prospectus for this issue yet.</p>';
    return '<p class="ipo-wait">' + what + ' could not be found in the prospectus by this page.</p>';
  }

  function companyHtml(d) {
    var rhp = d.rhp || {}, info = d.info || {}, size = info.size || {}, i = d.issue || {};
    var biz = rhp.business && rhp.business.text
      ? '<blockquote class="ipo-quote">' + esc(rhp.business.text) + '<cite>In the company’s own words, Red Herring Prospectus ' + esc(page(rhp.business.page)) + '</cite></blockquote>'
      : readingNote(rhp, 'What the company does');
    var year = new Date().getFullYear();
    var who = [];
    if (finite(rhp.founded)) who.push(['Incorporated', rhp.founded + ' · ' + Math.max(0, year - rhp.founded) + ' years ago']);
    if ((rhp.promoters || []).length) who.push(['Promoters', rhp.promoters.join(', ')]);
    if ((info.managers || []).length) who.push(['Lead managers', info.managers.join(', ')]);
    if (info.registrar) who.push(['Registrar', info.registrar]);
    if (finite(info.face_value)) who.push(['Face value', L.rupees(info.face_value)]);
    var whoHtml = who.length ? '<dl class="ipo-who">' + who.map(function (w) { return '<div><dt>' + w[0] + '</dt><dd>' + esc(w[1]) + '</dd></div>'; }).join('') + '</dl>' : '';

    var money = '';
    if (finite(size.total_cr) && (finite(size.fresh_cr) || finite(size.ofs_cr))) {
      var fresh = finite(size.fresh_cr) ? size.fresh_cr : 0, ofs = finite(size.ofs_cr) ? size.ofs_cr : 0, tot = (fresh + ofs) || 1;
      money = '<div class="ipo-split"><p class="ipo-label">Where the ' + esc(L.crore(size.total_cr)) + ' goes</p>' +
        '<div class="ipo-splitbar"><i class="fresh" style="--w:' + (100 * fresh / tot).toFixed(1) + '%"></i><i class="ofs" style="--w:' + (100 * ofs / tot).toFixed(1) + '%"></i></div>' +
        '<p class="ipo-legend"><span class="fresh">' + esc(L.crore(fresh)) + ' to the company (fresh issue)</span>' +
        '<span class="ofs">' + esc(L.crore(ofs)) + ' to shareholders who are selling</span></p></div>';
    }
    var obj = '';
    if (rhp.objects && (rhp.objects.rows || []).length) {
      var k = rhp.objects.to_crore, max = 0;
      rhp.objects.rows.forEach(function (r) { if (finite(r.amount)) max = Math.max(max, r.amount); });
      obj = '<div class="ipo-objects"><p class="ipo-label">What the company says its share is for</p><ul>' + rhp.objects.rows.map(function (r) {
        var amt = finite(r.amount) ? (finite(k) ? L.crore(r.amount * k) : Number(r.amount).toLocaleString('en-IN')) : 'Not stated yet';
        return '<li><span>' + esc(r.what) + '</span><b>' + esc(amt) + '</b>' +
          '<span class="ipo-bar"><i style="--w:' + (finite(r.amount) && max ? (100 * r.amount / max).toFixed(1) : 0) + '%"></i></span></li>';
      }).join('') + '</ul>' + src('Objects of the issue, prospectus ' + esc(page(rhp.objects.page)) + '. An indented line is part of the line above it.') + '</div>';
    }
    return sec('company', 'Which company is it?', esc(shortName(i.name || info.name) || d.symbol),
      '<div class="ipo-two"><div>' + biz + '</div><div>' + whoHtml + '</div></div>' + money + obj);
  }

  function datesHtml(d) {
    var steps = d.timeline || [];
    if (!steps.length) return '';
    var reached = -1;
    steps.forEach(function (s, k) { if (s.done || s.today) reached = k; });
    var fill = steps.length > 1 ? Math.max(0, reached / (steps.length - 1)) : 0;
    return sec('dates', 'When does what happen?', 'Five dates',
      '<ol class="ipo-line" style="--fill:' + fill.toFixed(3) + '">' + steps.map(function (s) {
        return '<li class="' + (s.done ? 'done' : '') + (s.today ? ' today' : '') + '"><span class="ipo-node"></span>' +
          '<b>' + esc(s.label) + '</b><span>' + (s.date ? esc(L.dayWords(s.date)) : 'To be announced') +
          (s.today ? ' · today' : s.expected ? ' · expected' : '') + '</span></li>';
      }).join('') + '</ol>' +
      src('Bids are taken from 10 am to 5 pm. The exchange does not publish allotment and listing dates ahead of time: the ones marked expected follow SEBI’s timetable of listing on the third working day after bids close.'));
  }

  function demandHtml(d) {
    var subs = d.subscription, i = d.issue || {};
    if (!subs || !(subs.cats || []).length) {
      var why = i.stage === 'upcoming' ? 'Bidding has not opened yet. Subscription by category will appear here from the first morning.'
        : 'The exchange has not published bid figures for this issue.';
      return sec('demand', 'How is the bidding going?', 'Subscription', '<p class="ipo-wait">' + why + '</p>');
    }
    var cats = subs.cats.filter(function (c) { return c.key !== 'total'; });
    var scale = L.barScale(cats);
    var total = subs.cats.filter(function (c) { return c.key === 'total'; })[0];
    var rows = cats.map(function (c) {
      var child = c.key === 'bnii' || c.key === 'snii';
      var was = S.last[d.symbol + ':' + c.key], up = finite(was) && finite(c.times) && c.times > was;
      return '<li class="' + (child ? 'child' : '') + (finite(c.times) && c.times >= 1 ? ' full' : '') + '">' +
        '<div class="ipo-cat"><b title="' + esc(c.hint || '') + '">' + esc(c.label) + '</b><small>' + esc(c.hint || '') + '</small></div>' +
        '<div class="ipo-track"><i style="--w:' + scale.width(c.times).toFixed(2) + '%"></i><span class="one" style="left:' + scale.one.toFixed(2) + '%"></span></div>' +
        '<div class="ipo-val"><b' + (finite(c.times) ? ' data-n="' + Number(c.times) + '" data-f="times"' : '') + '>' + esc(L.times(c.times)) + '</b>' +
        (up ? '<span class="chg-up" title="Up since the last read"></span>' : '') +
        '<small>' + esc(shares(c.bid)) + ' bid for ' + esc(shares(c.offered)) + '</small></div></li>';
    }).join('');
    var head = '<div class="ipo-demand-top">' + (finite(subs.total) ? ringSvg(subs.total, 'lg') : '') +
      '<div><p class="ipo-big">' + (finite(subs.total)
        ? (subs.total >= 1 ? 'Subscribed ' + esc(L.times(subs.total)) : esc(L.pct(100 * subs.total, 0)) + ' of the issue is bid for')
        : 'Bids are coming in') + '</p>' +
      '<p class="ipo-fine">' + (total ? esc(shares(total.bid)) + ' shares bid for ' + esc(shares(total.offered)) + ' on offer. ' : '') +
      esc(subs.book || '') + (subs.asof ? ', as of ' + esc(stamp(subs.asof)) : '') + '.' +
      (d.bidding_now && i.stage === 'open' ? ' <span class="ipo-livetag"><span class="ipo-dot"></span>Live</span>' : '') + '</p></div></div>';

    var dm = d.demand, curve = '';
    if (dm && (dm.points || []).length > 1) {
      var bars = L.demandAt(dm.points);
      curve = '<div class="ipo-curve"><p class="ipo-label">Where in the price band the bids are</p>' +
        '<div class="ipo-cols" role="img" aria-label="Share of bids at each price in the band">' + bars.map(function (b) {
          return '<span title="' + esc(L.rupees(b.price)) + ': ' + esc(L.pct(b.share, 1)) + ' of bids"><i style="--h:' + Math.max(1.5, b.height).toFixed(1) + '%"></i></span>';
        }).join('') + '</div>' +
        '<p class="ipo-axis"><span>' + esc(L.rupees(bars[0].price)) + '</span><span>' + esc(L.rupees(bars[bars.length - 1].price)) + '</span></p>' +
        '<p class="ipo-fine">' + (finite(dm.at_top_pct) ? esc(L.pct(dm.at_top_pct, 1)) + ' of the shares bid for are at the top of the band' : '') +
        (finite(dm.cutoff_pct) ? ', and ' + esc(L.pct(dm.cutoff_pct, 1)) + ' are at cut-off (whatever price is finally set)' : '') +
        '. Bids clustered at the top mean the issue is likely to be priced there.</p></div>';
    }
    return sec('demand', 'How is the bidding going?', 'Subscription', head +
      '<ul class="ipo-cats">' + rows + '</ul>' +
      '<p class="ipo-fine">The thin line marks 1×, where a category is exactly covered. Institutions usually bid on the last afternoon, so a low figure for them before then says little.</p>' + curve);
  }

  function catTimes(d, bucket) {
    var by = {};
    (((d.subscription || {}).cats) || []).forEach(function (c) { by[c.key] = c.times; });
    var tryKeys = bucket === 'retail' ? ['retail', 'total'] : bucket === 'snii' ? ['snii', 'nii', 'total'] : ['bnii', 'nii', 'total'];
    for (var k = 0; k < tryKeys.length; k++) if (finite(by[tryKeys[k]])) return { times: by[tryKeys[k]], key: tryKeys[k] };
    return { times: null, key: null };
  }

  function applyBody(d) {
    var info = d.info || {}, i = d.issue || {};
    var price = finite(i.issue_price) ? i.issue_price : i.band_high;
    var minLots = Math.max(1, d.min_lots || 1);
    if (!finite(info.lot) || !finite(price)) return '<p class="ipo-wait">The lot size has not been published yet.</p>';
    if (S.lots === null || S.lots < minLots) S.lots = minLots;
    var a = L.application(info.lot, price, S.lots), ct = catTimes(d, a.bucket), o = L.odds(ct.times);
    var g = d.gmp && finite(d.gmp.value) ? L.expected(d.gmp.value, a.shares, 1) : null;
    var allot = (d.timeline || []).filter(function (s) { return s.key === 'allot'; })[0];
    var oddsBox = '';
    if (i.stage === 'open' || i.stage === 'closed') {
      var pctNow = o.known ? Math.round(100 * o.chance) : null;
      oddsBox = '<div class="ipo-odds"><p class="ipo-label">Chance of getting shares</p>' +
        (o.known ? '<p class="ipo-oddsn"><b>' + (o.chance >= 1 ? 'Likely' : 'About 1 in ' + o.oneIn) + '</b>' +
          (o.chance < 1 ? '<span>roughly ' + Math.max(1, pctNow) + '%</span>' : '') + '</p>' +
          '<div class="ipo-bar chance"><i style="--w:' + Math.max(1, 100 * o.chance).toFixed(1) + '%"></i></div>' : '') +
        '<p class="ipo-fine">' + esc(o.text) + (o.known && ct.key ? ' Worked from the ' + (ct.key === 'total' ? 'whole issue’s' : 'category’s') + ' figure of ' + esc(L.times(ct.times)) +
        '; the real chance depends on the number of applications, published after allotment.' : '') + '</p></div>';
    } else if (i.stage === 'upcoming') {
      oddsBox = '<div class="ipo-odds"><p class="ipo-label">Chance of getting shares</p><p class="ipo-fine">Known once bids start coming in. It depends on how many times the category you apply in is subscribed.</p></div>';
    }
    var maxRetail = L.maxRetailLots(info.lot, price);
    return '<div class="ipo-apply">' +
      '<div class="ipo-calc"><p class="ipo-label">Lots</p>' +
        '<div class="ipo-stepper"><button type="button" class="btn-secondary" data-act="lots-" aria-label="One lot fewer"' + (S.lots <= minLots ? ' disabled' : '') + '>−</button>' +
        '<output id="ipo-lots" aria-live="polite">' + a.lots + '</output>' +
        '<button type="button" class="btn-secondary" data-act="lots+" aria-label="One lot more">+</button></div>' +
        (maxRetail > minLots ? '<button type="button" class="btn-ghost" data-act="lots-max">Most a retail applicant can take: ' + maxRetail + '</button>' : '') +
      '</div>' +
      '<dl class="ipo-facts wide"><div><dt>Shares</dt><dd>' + a.shares.toLocaleString('en-IN') + '</dd></div>' +
        '<div><dt>Money blocked</dt><dd>' + esc(L.rupees(a.amount, 0)) + '</dd></div>' +
        '<div><dt>Counted as</dt><dd>' + esc(a.bucketWords) + '</dd></div>' +
        (g ? '<div><dt>If allotted, at the grey-market quote</dt><dd class="' + (g.ifAllotted >= 0 ? 'chg-up' : 'chg-down') + '">' + esc(L.rupees(Math.abs(g.ifAllotted), 0)) + '</dd></div>' : '') +
      '</dl>' + oddsBox + '</div>' +
      '<p class="ipo-fine">Worked at ' + esc(L.rupees(price)) + ' a share' + (finite(i.issue_price) ? '' : ', the top of the band, which is what a cut-off bid pays') +
      (minLots > 1 ? '. An individual must apply for at least ' + minLots + ' lots in an SME issue' : '') +
      '. The money is blocked in your own bank account and released if you get nothing' +
      (allot && allot.date ? ', by ' + esc(L.dayWords(allot.date)) + (allot.expected ? ' (expected)' : '') : '') + '.</p>';
  }
  function applyHtml(d) {
    var i = d.issue || {};
    if (i.stage === 'listed') return '';
    return sec('apply', 'What would applying cost?', 'Your application', '<div id="ipo-apply-body">' + applyBody(d) + '</div>');
  }

  function gmpHtml(d) {
    var g = d.gmp, i = d.issue || {}, hist = d.gmp_history || [], body;
    if (g && finite(g.value)) {
      var s = L.spark(hist.map(function (h) { return h.gmp; }), 320, 72, 6);
      var chart = s && s.points.length > 1
        ? '<svg class="ipo-gmpchart" viewBox="0 0 320 72" role="img" aria-label="Grey-market premium over ' + hist.length + ' quotes">' +
          '<path d="' + s.d + '" pathLength="1"/><circle cx="' + s.last[0] + '" cy="' + s.last[1] + '" r="3"/></svg>' +
          '<p class="ipo-axis"><span>' + esc(stamp(hist[0].at)) + '</span><span>' + esc(stamp(hist[hist.length - 1].at)) + '</span></p>'
        : '<p class="ipo-fine">One quote so far. A line appears with the second.</p>';
      var v = Number(g.value);
      body = '<div class="ipo-two"><div>' +
        '<p class="ipo-gmpn"><b class="' + (v > 0 ? 'chg-up' : v < 0 ? 'chg-down' : '') + '">' + esc(L.rupees(Math.abs(v))) + '</b>' +
        '<span>a share ' + (v >= 0 ? 'above' : 'below') + ' the issue price' + (finite(g.pct) ? ' · ' + esc(L.signed(g.pct, 1)) + '%' : '') + '</span></p>' +
        '<dl class="ipo-facts wide">' +
          (finite(g.implied) ? '<div><dt>Implies a listing near</dt><dd>' + esc(L.rupees(g.implied)) + '</dd></div>' : '') +
          (finite(g.lot_gain) ? '<div><dt>On one lot</dt><dd class="' + (g.lot_gain >= 0 ? 'chg-up' : 'chg-down') + '">' + esc(L.rupees(Math.abs(g.lot_gain), 0)) + '</dd></div>' : '') +
          (finite(g.change) ? '<div><dt>Since the quote before</dt><dd class="' + (g.change >= 0 ? 'chg-up' : 'chg-down') + '">' + esc(L.rupees(Math.abs(g.change))) + '</dd></div>' : '') +
        '</dl>' +
        '<p class="ipo-fine">Quoted ' + esc(stamp(g.at)) + (g.source ? ', source: ' + esc(g.source) : '') + (g.note ? '. ' + esc(g.note) : '') +
        (g.stale ? '. <b>This quote is more than a day and a half old.</b>' : '.') + '</p></div><div>' + chart + '</div></div>';
    } else {
      body = '<p class="ipo-wait">No grey-market quote has been recorded for this issue' + (i.stage === 'listed' ? '.' : ' yet.') + '</p>';
    }
    var admin = '';
    if (adminKey() && i.stage !== 'listed') {
      admin = '<form class="ipo-admin" id="ipo-gmp-form"><p class="ipo-label">Record a quote (owner)</p>' +
        '<label><span>Premium, ₹ a share</span><input class="field" name="gmp" type="number" step="0.5" required inputmode="decimal"></label>' +
        '<label><span>Source</span><input class="field" name="source" type="text" maxlength="80" placeholder="Where it was quoted"></label>' +
        '<label><span>Note</span><input class="field" name="note" type="text" maxlength="200"></label>' +
        '<button type="submit" class="btn-secondary">Record</button><span class="ipo-fine" id="ipo-gmp-msg" role="status"></span>' +
        (hist.length ? '<ul class="ipo-quotes">' + hist.slice().reverse().slice(0, 8).map(function (h) {
          return '<li><span>' + esc(stamp(h.at)) + '</span><b>' + esc(L.rupees(h.gmp)) + '</b><span>' + esc(h.source || h.via || '') + '</span>' +
            '<button type="button" class="btn-ghost" data-act="gmp-del" data-id="' + Number(h.id) + '">Remove</button></li>';
        }).join('') + '</ul>' : '') + '</form>';
    }
    return sec('gmp', 'What is the grey market paying?', 'Grey-market premium', body +
      '<p class="ipo-caution">' + esc(d.gmp_note || '') + '</p>' + admin);
  }

  function tile(label, value, note, cls) {
    return '<div class="ipo-tile"><p class="ipo-label">' + label + '</p><p class="ipo-tilev' + (cls ? ' ' + cls : '') + '">' + value + '</p>' +
      (note ? '<p class="ipo-fine">' + note + '</p>' : '') + '</div>';
  }

  function numbersHtml(d) {
    var m = d.metrics, rhp = d.rhp || {};
    if (!m || !(m.years || []).length) return sec('numbers', 'Is the business growing?', 'Three years of figures', readingNote(rhp, 'Revenue and profit'));
    var bars = L.yearBars(m.years), cr = m.unit_known;
    function amt(v) { return !finite(v) ? '—' : cr ? L.crore(v) : Number(v).toLocaleString('en-IN'); }
    var chart = '<div class="ipo-years" role="img" aria-label="Revenue and profit by year">' + bars.map(function (b) {
      return '<div class="ipo-year"><div class="ipo-pair">' +
        '<span class="rev" title="' + esc((m.revenue_label || 'Revenue') + ' ' + amt(b.revenue)) + '"><i style="--h:' + b.rev.toFixed(1) + '%"></i></span>' +
        '<span class="' + (b.loss ? 'lossbar' : 'prof') + '" title="' + (b.loss ? 'Loss ' : 'Profit ') + esc(amt(b.pat)) + '"><i style="--h:' + b.prof.toFixed(1) + '%"></i></span></div>' +
        '<b>' + esc(b.label) + '</b><span>' + esc(amt(b.revenue)) + '</span>' +
        '<span class="' + (b.loss ? 'neg' : '') + '">' + (finite(b.pat) ? (b.loss ? 'Loss ' : 'Profit ') + esc(amt(Math.abs(b.pat))) : 'Profit —') + '</span></div>';
    }).join('') + '</div>' +
      '<p class="ipo-legend"><span class="rev">' + esc(m.revenue_label || 'Revenue') + '</span><span class="prof">Profit after tax</span></p>';
    var y0 = m.years[0];
    var tiles = [
      tile('Sales growth, a year', finite(m.revenue_cagr) ? esc(L.signed(m.revenue_cagr, 0)) + '%' : (finite(m.revenue_growth) ? esc(L.signed(m.revenue_growth, 0)) + '%' : '—'),
        finite(m.revenue_cagr) ? 'Compounded over ' + (m.years.length - 1) + ' years' + (finite(m.revenue_growth) ? '; ' + esc(L.signed(m.revenue_growth, 0)) + '% in ' + esc(y0.label) : '') : (finite(m.revenue_growth) ? 'In ' + esc(y0.label) : '')),
      tile('Profit margin', finite(m.margin) ? esc(L.pct(m.margin, 1)) : '—', 'Profit after tax as a share of sales, ' + esc(y0.label) +
        ((m.loss_years || []).length ? '. Made a loss in ' + esc(m.loss_years.join(', ')) : '')),
      tile('Return on equity', finite(m.ronw) ? esc(L.pct(m.ronw, 1)) : '—', 'Profit on each ₹100 of shareholders’ money'),
      m.lender ? tile('Debt', 'A lender', 'It borrows to lend, so its debt is its raw material')
        : tile('Debt to equity', finite(m.debt_equity) ? esc(Number(m.debt_equity).toFixed(2)) + '×' : (m.negative_equity ? 'Negative equity' : '—'),
          finite(m.borrowings) && cr ? esc(L.crore(m.borrowings)) + ' borrowed at ' + esc(m.balance_label || '') : ''),
      m.lender ? '' : tile('Cash against profit', finite(m.cfo_to_pat) ? esc(Number(m.cfo_to_pat).toFixed(2)) + '×' : (m.cfo_latest_positive === false ? 'Negative' : m.cfo_latest_positive ? 'Positive' : '—'),
        'Cash from operations for each ₹1 of reported profit, over the years shown')
    ].join('');
    var stub = '';
    if (m.stub && finite(m.stub.revenue)) {
      stub = '<p class="ipo-stub"><b>Since then:</b> in the period to ' + esc(m.stub.label) + ', ' + esc((m.revenue_label || 'revenue').toLowerCase()) + ' was ' + esc(amt(m.stub.revenue)) +
        (finite(m.stub.revenue_growth) ? ', ' + esc(L.signed(m.stub.revenue_growth, 0)) + '% on the same period a year before' : '') +
        (finite(m.stub.pat) ? ', and profit ' + esc(amt(m.stub.pat)) + (finite(m.stub.pat_prev) ? ' against ' + esc(amt(m.stub.pat_prev)) : '') : '') + '.</p>';
    }
    return sec('numbers', 'Is the business growing?', 'Three years of figures', chart + stub + '<div class="ipo-tiles">' + tiles + '</div>' +
      src('Restated figures from the prospectus’s summary of financial information' + (m.pages && finite(m.pages.revenue) ? ', ' + esc(page(m.pages.revenue)) : '') +
        (cr ? '' : '. The table’s unit could not be read, so amounts are shown as printed') + '.'));
  }

  function priceHtml(d) {
    var v = d.valuation || {}, i = d.issue || {}, rhp = d.rhp || {};
    if (!finite(v.pe) && !finite(v.market_cap)) {
      return sec('price', 'Is the price fair?', 'Price against earnings', v.loss_making
        ? '<p class="ipo-wait">The company made a loss in its latest full year, so it has no price-to-earnings figure to compare.</p>'
        : readingNote(rhp, 'What the price is against earnings'));
    }
    var s = finite(v.pe) ? L.peScale(v.pe, v.peer_pe) : null, scale = '';
    if (s) {
      scale = '<div class="ipo-pe" role="img" aria-label="P/E of ' + esc(Number(v.pe).toFixed(1)) + ' against listed peers between ' +
        esc(String(v.peer_pe.low)) + ' and ' + esc(String(v.peer_pe.high)) + '">' +
        '<div class="ipo-pe-track">' +
          (finite(s.low) && finite(s.high) ? '<span class="range" style="left:' + s.low.toFixed(1) + '%;width:' + (s.high - s.low).toFixed(1) + '%"></span>' : '') +
          (finite(s.avg) ? '<span class="avg" style="left:' + s.avg.toFixed(1) + '%"></span>' : '') +
          '<span class="me" style="--x:' + s.pe.toFixed(1) + '%"><b>' + esc(Number(v.pe).toFixed(1)) + '×</b></span></div>' +
        '<p class="ipo-legend"><span class="me">This issue</span><span class="range">Peers, lowest to highest: ' + esc(String(v.peer_pe.low)) + ' to ' + esc(String(v.peer_pe.high)) +
        '</span>' + (finite(v.peer_pe.avg) ? '<span class="avg">Peer average ' + esc(String(v.peer_pe.avg)) + '</span>' : '') + '</p></div>';
    }
    var tiles = [
      tile('Price to earnings', finite(v.pe) ? esc(Number(v.pe).toFixed(1)) + '×' : (v.loss_making ? 'Loss-making' : '—'), esc(v.pe_basis || '')),
      tile('Value of the whole company', finite(v.market_cap) ? esc(L.crore(v.market_cap)) : '—', 'At ' + esc(L.rupees(v.at)) + ' a share, after the new shares'),
      tile('Price to book', finite(v.price_to_book) ? esc(Number(v.price_to_book).toFixed(1)) + '×' : '—', 'Against its own net worth before the issue')
    ].join('');
    return sec('price', 'Is the price fair?', 'Price against earnings', scale + '<div class="ipo-tiles">' + tiles + '</div>' +
      src('The peers are the listed companies the prospectus itself names' + (v.peer_pe && finite(v.peer_pe.page) ? ' (' + esc(page(v.peer_pe.page)) + ')' : '') +
        '. A lower multiple than peers is cheaper on paper; it does not say why.' + (i.board === 'sme' ? ' SME issues are thinly traded after listing.' : '')));
  }

  function riskList(r) {
    var filtered = S.riskQ || S.riskTag;
    var rows = filtered ? L.findRisks(r.all, S.riskQ, S.riskTag) : (S.riskAll ? r.all : r.top);
    if (!rows.length) return '<p class="ipo-wait">No risk factor matches.</p>';
    return '<ol class="ipo-risks">' + rows.map(function (x) {
      return '<li' + (x.external ? ' class="ext"' : '') + '><span class="n">' + x.n + '</span><p>' + esc(x.title) + '</p>' +
        '<span class="ipo-rmeta">' + (x.external ? '<em>General</em>' : '') + (x.tags || []).slice(0, 3).map(function (t) { return '<em>' + esc(tagWord(r, t)) + '</em>'; }).join('') +
        (finite(x.page) ? '<span>' + esc(page(x.page)) + '</span>' : '') + '</span></li>';
    }).join('') + '</ol>' +
      (!filtered && r.all.length > r.top.length
        ? '<button type="button" class="btn-secondary" data-act="risk-all">' + (S.riskAll ? 'Show only the first ' + r.top.length : 'Show all ' + r.all.length + ' risk factors') + '</button>' : '') +
      (filtered ? '<p class="ipo-fine">' + rows.length + ' of ' + r.all.length + ' risk factors.</p>' : '');
  }
  function tagWord(r, key) {
    for (var k = 0; k < (r.flags || []).length; k++) if (r.flags[k].key === key) return r.flags[k].label;
    return key;
  }
  function risksHtml(d) {
    var rhp = d.rhp || {}, r = rhp.risks;
    if (!r || !(r.all || []).length) return sec('risks', 'What does the prospectus warn about?', 'Risk factors', readingNote(rhp, 'The risk factors'));
    var flags = (r.flags || []).map(function (f) {
      return '<button type="button" class="chip' + (f.serious ? ' serious' : '') + '" aria-pressed="' + (S.riskTag === f.key) + '" data-tag="' + esc(f.key) + '">' +
        esc(f.label) + '<em>' + f.count + '</em></button>';
    }).join('');
    return sec('risks', 'What does the prospectus warn about?', 'Risk factors',
      '<p class="ipo-big">' + r.count + ' risk factors, ' + r.internal + ' about the company itself</p>' +
      '<p class="ipo-fine">A company lists its risks in rough order of weight, so the first few matter most. Every prospectus has dozens; what they are about is what differs.</p>' +
      '<div class="ipo-flags" role="group" aria-label="What the company’s own risks are about">' + flags + '</div>' +
      '<label class="ipo-find"><span class="ipo-sr">Search the risk factors</span><input id="ipo-rq" class="field" type="search" placeholder="Search the risk factors" autocomplete="off" value="' + esc(S.riskQ) + '"></label>' +
      '<div id="ipo-risk-list">' + riskList(r) + '</div>' +
      src('Headings of the numbered risk factors in the Red Herring Prospectus' + ((r.pages || []).length ? ', from ' + esc(page(r.pages[0])) : '') +
        '. The marked kinds are the ones that describe this company rather than every company. Read the full text before you invest.'));
  }

  var TONE = { good: ['for', 'In favour'], mixed: ['mid', 'In between'], bad: ['against', 'Against'] };
  function verdictHtml(d) {
    var sc = d.score || {}, sides = L.sides(d.checks), links = d.links || {};
    function col(tone) {
      var rows = sides[tone], meta = TONE[tone];
      return '<div class="ipo-side ' + meta[0] + '"><h4>' + meta[1] + '<em>' + rows.length + '</em></h4>' +
        (rows.length ? '<ul>' + rows.map(function (c, k) {
          return '<li style="--i:' + k + '"><p><b>' + esc(c.label) + '</b><span>' + esc(c.value || '') + '</span></p><p>' + esc(c.note) + '</p>' +
            '<small>' + esc(c.source || '') + '</small></li>';
        }).join('') + '</ul>' : '<p class="ipo-fine">Nothing.</p>') + '</div>';
    }
    var unread = sides.unknown.length
      ? '<div class="ipo-unread"><p class="ipo-label">Could not be read</p><ul>' + sides.unknown.map(function (c) {
          return '<li><b>' + esc(c.label) + '</b> ' + esc(c.note) + '</li>';
        }).join('') + '</ul></div>' : '';
    var mine = S.decisions[d.symbol] || {};
    var own = '<div class="ipo-own"><p class="ipo-label">Your own call</p><div class="ipo-choices" role="group" aria-label="Your own call on this issue">' +
      L.CHOICES.map(function (c) {
        return '<button type="button" class="chip" aria-pressed="' + (mine.choice === c[0]) + '" data-choice="' + c[0] + '">' + esc(c[1]) + '</button>';
      }).join('') + '</div>' +
      '<label><span class="ipo-sr">A note to yourself</span><textarea id="ipo-note" class="field" rows="2" maxlength="400" placeholder="A note to yourself: why, and how many lots">' + esc(mine.note || '') + '</textarea></label>' +
      '<p class="ipo-fine">Kept on this device only. It marks the issue on the board so you can find it again.</p></div>';
    var docs = [['rhp', 'Red Herring Prospectus'], ['ratios', 'Basis of the issue price'], ['anchor', 'Anchor allocation'], ['nse', 'This issue on NSE']]
      .filter(function (x) { return links[x[0]]; })
      .map(function (x) { return '<a href="' + esc(links[x[0]]) + '" target="_blank" rel="noopener noreferrer">' + x[1] + '<span aria-hidden="true"> ↗</span></a>'; }).join('');
    return sec('verdict', 'How does it add up?', 'The evidence, for and against',
      '<div class="ipo-sum">' + dialSvg(sc) + '<div><p class="ipo-big">' + esc(sc.label || '') + '</p>' +
      '<p class="ipo-fine">A favourable line counts in full, one in between counts half, one against counts nothing, and heavier matters weigh more. ' +
      (finite(sc.coverage) ? 'This reading covers ' + sc.coverage + '% of what the page looks for. ' : '') +
      'The grey market, when quoted, counts least of all.</p></div></div>' +
      '<div class="ipo-sides">' + col('good') + col('mixed') + col('bad') + '</div>' + unread + own +
      (docs ? '<p class="ipo-docs">' + docs + '</p>' : '') +
      '<p class="ipo-disc">' + esc(d.disclaimer || '') + '</p>');
  }

  var PARTS = [
    ['hero', heroHtml, function (d) { return [d.issue, d.score, d.min_amount, S.decisions[d.symbol]]; }],
    ['company', companyHtml, function (d) { return [d.rhp && d.rhp.state, d.rhp && d.rhp.read_at, d.info]; }],
    ['dates', datesHtml, function (d) { return [d.timeline]; }],
    ['demand', demandHtml, function (d) { return [d.subscription, d.demand, d.bidding_now, (d.issue || {}).stage]; }],
    ['apply', applyHtml, function (d) { return [d.info && d.info.lot, d.issue, d.subscription, d.gmp && d.gmp.value, d.min_lots]; }],
    ['gmp', gmpHtml, function (d) { return [d.gmp, d.gmp_history, !!adminKey()]; }],
    ['numbers', numbersHtml, function (d) { return [d.metrics, d.rhp && d.rhp.state]; }],
    ['price', priceHtml, function (d) { return [d.valuation, d.rhp && d.rhp.state]; }],
    ['risks', risksHtml, function (d) { return [d.rhp && d.rhp.state, d.rhp && d.rhp.read_at]; }],
    ['verdict', verdictHtml, function (d) { return [d.checks, d.score, d.links]; }]
  ];

  function detailShell() {
    return '<p class="ipo-back"><a href="' + href() + '"><span aria-hidden="true">← </span>All issues</a>' +
      '<button type="button" class="btn-ghost" data-act="share">Copy link</button></p>' +
      '<div id="ipo-p-hero"></div>' + jumpsHtml() +
      PARTS.slice(1).map(function (p) { return '<div id="ipo-p-' + p[0] + '"></div>'; }).join('') +
      '<p class="ipo-err" id="ipo-derr" hidden></p>';
  }

  function drawDetail() {
    var box = $('ipo-detail');
    if (!box) return;
    var d = S.detail;
    if (!d) {
      S.sig = {};
      var by = boardIssue(S.sym), name = by ? shortName(by.name) : S.sym;
      box.innerHTML = '<p class="ipo-back"><a href="' + href() + '"><span aria-hidden="true">← </span>All issues</a></p>' +
        (S.detailErr
          ? '<p class="ipo-none">' + esc(S.detailErr) + '<small><button type="button" class="btn-secondary" data-act="retry">Try again</button></small></p>'
          : '<div class="ipo-hero" aria-busy="true"><div class="ipo-hero-main"><p class="ipo-chips"><span class="t-ticker">' + esc(S.sym) + '</span></p><h2>' + esc(name) + '</h2>' +
            '<div class="skeleton ipo-sk-b"></div><div class="skeleton ipo-sk-c"></div></div></div><p class="ipo-fine">Asking the exchange about this issue…</p>');
      return;
    }
    var first = !$('ipo-p-hero');
    if (first) { box.innerHTML = detailShell(); S.sig = {}; }
    var focusId = document.activeElement && document.activeElement.id;
    PARTS.forEach(function (p) {
      var sig = JSON.stringify(p[2](d));
      if (S.sig[p[0]] === sig) return;
      var slot = $('ipo-p-' + p[0]);
      if (!slot) return;
      var was = S.sig[p[0]] !== undefined;
      S.sig[p[0]] = sig;
      slot.innerHTML = p[1](d);
      if (!was) { if (p[0] === 'hero') arrive(slot); else watch(slot); }
    });
    if (focusId && $(focusId) && document.activeElement !== $(focusId)) {
      try { $(focusId).focus(); } catch (e) { /* gone */ }
    }
    var err = $('ipo-derr');
    if (err) { err.hidden = !S.detailErr; err.textContent = S.detailErr || ''; }
  }

  function boardIssue(sym) {
    var rows = (S.board && S.board.issues) || [];
    for (var k = 0; k < rows.length; k++) if (rows[k].symbol === sym) return rows[k];
    return null;
  }

  /* ════════════════════════════ LOADING ══════════════════════════════════ */

  function getJson(path, opts) {
    var ctl = ('AbortController' in window) ? new AbortController() : null;
    var kill = setTimeout(function () { if (ctl) ctl.abort(); }, 45000);
    opts = opts || {};
    if (ctl) opts.signal = ctl.signal;
    return fetch(API + path, opts).then(function (r) {
      clearTimeout(kill);
      if (!r.ok) { var e = new Error('status ' + r.status); e.status = r.status; throw e; }
      return r.json();
    }, function (e) { clearTimeout(kill); throw e; });
  }

  function remember(b) {
    // What each figure was at the last read, so a rise can be marked.
    (S.board && S.board.issues || []).forEach(function (i) { if (finite(i.times)) S.last[i.symbol] = i.times; });
    return b;
  }

  function loadBoard(fresh) {
    if (S.boardBusy) return;
    S.boardBusy = true;
    var seq = ++S.boardSeq;
    getJson('/ipo').then(function (b) {
      if (seq !== S.boardSeq) return;
      remember(b);
      S.board = b; S.boardErr = null; S.boardAt = Date.now();
      if (!S.stage || !L.counts(b.issues)[S.stage]) S.stage = S.stage && S.boardDrawn ? S.stage : L.firstStage(b.issues);
    }).catch(function () {
      if (seq === S.boardSeq) S.boardErr = 'Could not reach the server.' + (S.board ? ' Showing the last answer.' : '');
    }).then(function () {
      S.boardBusy = false;
      if (!S.on) return;
      if (!S.sym) { drawBoard(fresh || !S.boardDrawn); loadQuotes(); }
      schedule();
    });
  }

  function loadDetail() {
    if (S.detailBusy || !S.sym) return;
    S.detailBusy = true;
    var seq = ++S.detailSeq, sym = S.sym;
    getJson('/ipo/' + encodeURIComponent(sym)).then(function (d) {
      if (seq !== S.detailSeq || sym !== S.sym) return;
      if (S.detail) {
        (((S.detail.subscription || {}).cats) || []).forEach(function (c) { if (finite(c.times)) S.last[sym + ':' + c.key] = c.times; });
      }
      S.detail = d; S.detailErr = null;
    }).catch(function (e) {
      if (seq !== S.detailSeq || sym !== S.sym) return;
      S.detailErr = e && e.status === 404 ? 'No issue with the symbol ' + sym + ' is on the exchange’s lists.'
        : 'Could not reach the server.' + (S.detail ? ' Showing the last answer.' : '');
    }).then(function () {
      S.detailBusy = false;
      if (!S.on || sym !== S.sym) return;
      drawDetail();
      schedule();
    });
  }

  /* Last prices for what has listed, from the watchlist's quote route. Asked
     for only when that tab is the one showing. */
  function loadQuotes() {
    if (S.quotesBusy || !S.board || S.stage !== 'listed' || Date.now() - S.quotesAt < 60000) return;
    var syms = L.keep(S.board.issues, { stage: 'listed' }).filter(function (i) { return finite(i.issue_price); })
      .map(function (i) { return i.symbol; }).slice(0, 40);
    if (!syms.length) return;
    S.quotesBusy = true;
    getJson('/watchlist/quotes?symbols=' + encodeURIComponent(syms.join(','))).then(function (q) {
      (q.rows || []).forEach(function (r) { if (r && r.symbol) S.quotes[r.symbol] = r; });
      S.quotesAt = Date.now();
    }).catch(function () { /* the cards keep their issue price */ }).then(function () {
      S.quotesBusy = false;
      if (S.on && !S.sym && S.stage === 'listed') drawGrid(false);
    });
  }

  function schedule() {
    clearTimeout(S.timer);
    if (!S.on) return;
    var wait;
    if (S.sym) {
      var d = S.detail || {};
      wait = L.pollDelay({ reading: (d.rhp || {}).state === 'reading', bidding: d.bidding_now, open: (d.issue || {}).stage === 'open', detail: true });
      if (!S.detail) wait = 20;
    } else {
      var b = S.board || {};
      wait = L.pollDelay({ warming: b.warming, bidding: b.bidding_now, open: ((b.counts || {}).open || 0) > 0 });
      if (!S.board) wait = 20;
    }
    S.timer = setTimeout(function () {
      if (document.hidden) { schedule(); return; }
      if (S.sym) loadDetail(); else loadBoard(false);
    }, wait * 1000);
  }

  /* The clocks. One timer for the whole tab, and only while it is showing. */
  function startTick() {
    clearInterval(S.tick);
    S.tick = setInterval(function () {
      if (!S.on || document.hidden) return;
      var now = Date.now(), root = $('view-ipo');
      if (!root) return;
      [].forEach.call(root.querySelectorAll('[data-cd]'), function (el) {
        var sym = el.getAttribute('data-cd');
        var i = (S.sym && S.detail && S.detail.symbol === sym) ? S.detail.issue : boardIssue(sym);
        if (!i) return;
        var cd = L.countdown(i, now);
        if (el.textContent !== cd.text) el.textContent = cd.text;
        el.classList.toggle('urgent', !!cd.urgent);
      });
    }, 1000);
  }

  /* ════════════════════════════ EVENTS ═══════════════════════════════════ */

  function toast(el, text) {
    if (!el) return;
    var was = el.textContent;
    el.textContent = text;
    setTimeout(function () { if (el.textContent === text) el.textContent = was; }, 1800);
  }

  function post(path, body) {
    return getJson(path, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Admin-Key': adminKey() }, body: JSON.stringify(body) });
  }

  function onClick(ev) {
    var t = ev.target;
    var jump = t.closest('[data-jump]');
    if (jump) {
      var to = $('ipo-s-' + jump.getAttribute('data-jump'));
      if (to) {
        ev.preventDefault();
        to.classList.remove('ipo-pre');
        to.scrollIntoView({ behavior: motionOff() ? 'auto' : 'smooth', block: 'start' });
        var h = to.querySelector('h3');
        if (h) { h.setAttribute('tabindex', '-1'); h.focus({ preventScroll: true }); }
      }
      return;
    }
    var b = t.closest('button');
    if (!b) return;
    var act = b.getAttribute('data-act');
    if (b.dataset.stage) {
      S.stage = b.dataset.stage; drawBoard(true); loadQuotes();
      var again = $('view-ipo').querySelector('.ipo-stage.on');
      if (again) again.focus();
      return;
    }
    if (b.dataset.brd) { S.brd = b.dataset.brd; savePrefs(); drawBoard(true); return; }
    if (b.dataset.tag) {
      S.riskTag = S.riskTag === b.dataset.tag ? null : b.dataset.tag;
      S.sig.risks = undefined; redrawPart('risks');
      return;
    }
    if (b.dataset.choice && S.detail) {
      var cur = S.decisions[S.detail.symbol] || {}, pick = cur.choice === b.dataset.choice ? null : b.dataset.choice;
      S.decisions = L.saveDecision(safeStore(), S.detail.symbol, pick, ($('ipo-note') || {}).value || '', Date.now());
      S.sig.verdict = undefined; S.sig.hero = undefined; redrawPart('verdict'); redrawPart('hero');
      return;
    }
    if (act === 'retry') { if (S.sym) { S.detailErr = null; drawDetail(); loadDetail(); } else { S.boardErr = null; drawBoard(false); loadBoard(true); } return; }
    if (act === 'cmp-clear') { S.compare = []; drawGrid(false); return; }
    if (act === 'risk-all') { S.riskAll = !S.riskAll; redrawRisks(); return; }
    if (act === 'lots+' || act === 'lots-' || act === 'lots-max') {
      var d = S.detail, info = (d || {}).info || {}, min = Math.max(1, (d || {}).min_lots || 1);
      var price = finite(d.issue.issue_price) ? d.issue.issue_price : d.issue.band_high;
      if (act === 'lots-max') S.lots = Math.max(min, L.maxRetailLots(info.lot, price));
      else S.lots = Math.max(min, Math.min(5000, (S.lots || min) + (act === 'lots+' ? 1 : -1)));
      var body = $('ipo-apply-body');
      if (body) { body.innerHTML = applyBody(d); var keep = body.querySelector('[data-act="' + act + '"]'); if (keep && !keep.disabled) keep.focus(); }
      return;
    }
    if (act === 'share') {
      var done = function () { toast(b, 'Link copied'); };
      try { navigator.clipboard.writeText(location.href).then(done, function () { toast(b, 'Copy the address from the bar above'); }); }
      catch (e) { toast(b, 'Copy the address from the bar above'); }
      return;
    }
    if (act === 'gmp-del' && S.detail) {
      b.disabled = true;
      post('/ipo/gmp/delete', { id: Number(b.getAttribute('data-id')) }).then(function () { loadDetail(); }, function () { b.disabled = false; toast($('ipo-gmp-msg'), 'Could not remove it.'); });
    }
  }

  function safeStore() { try { return localStorage; } catch (e) { return null; } }
  function redrawPart(id) {
    if (!S.detail) return;
    PARTS.forEach(function (p) {
      if (p[0] !== id) return;
      var slot = $('ipo-p-' + id);
      if (slot) { slot.innerHTML = p[1](S.detail); S.sig[id] = JSON.stringify(p[2](S.detail)); }
    });
  }
  function redrawRisks() {
    var list = $('ipo-risk-list'), r = S.detail && S.detail.rhp && S.detail.rhp.risks;
    if (list && r) list.innerHTML = riskList(r);
  }

  var typing = null;
  function onInput(ev) {
    var t = ev.target;
    if (t.id === 'ipo-q') { S.q = t.value; clearTimeout(typing); typing = setTimeout(function () { drawGrid(false); }, 120); return; }
    if (t.id === 'ipo-rq') { S.riskQ = t.value; clearTimeout(typing); typing = setTimeout(redrawRisks, 120); return; }
    if (t.id === 'ipo-note' && S.detail) {
      var cur = S.decisions[S.detail.symbol] || {};
      S.decisions = L.saveDecision(safeStore(), S.detail.symbol, cur.choice || null, t.value, Date.now());
    }
  }
  function onChange(ev) {
    var t = ev.target;
    if (t.id === 'ipo-sort') { S.sort[S.stage] = t.value; savePrefs(); drawGrid(true); return; }
    if (t.getAttribute && t.getAttribute('data-cmp')) {
      var sym = t.getAttribute('data-cmp'), at = S.compare.indexOf(sym);
      if (t.checked && at < 0) { S.compare.push(sym); if (S.compare.length > 3) { S.compare.shift(); drawGrid(false); return; } }
      if (!t.checked && at >= 0) S.compare.splice(at, 1);
      var c = $('ipo-compare');
      if (c && S.board) c.innerHTML = compareHtml(S.board);
    }
  }
  function onSubmit(ev) {
    if (ev.target.id !== 'ipo-gmp-form' || !S.detail) return;
    ev.preventDefault();
    var f = ev.target, msg = $('ipo-gmp-msg'), v = Number(f.gmp.value);
    if (!isFinite(v)) { msg.textContent = 'Enter the premium as a number.'; return; }
    msg.textContent = 'Recording…';
    post('/ipo/gmp', { symbol: S.detail.symbol, gmp: v, source: f.source.value, note: f.note.value }).then(function () {
      msg.textContent = 'Recorded.';
      S.boardAt = 0;
      loadDetail();
    }, function (e) {
      msg.textContent = e && e.status === 401 ? 'The admin key was not accepted.' : e && e.status === 400 ? 'That figure is outside what the price band allows.' : 'Could not record it.';
    });
  }

  /* ════════════════════════════ OPEN AND CLOSE ═══════════════════════════ */

  function build() {
    var root = $('view-ipo');
    if (!root || S.built) return !!root;
    root.innerHTML = '<div class="ipo"><div id="ipo-board"></div><div id="ipo-detail" hidden></div></div>';
    root.addEventListener('click', onClick);
    root.addEventListener('input', onInput);
    root.addEventListener('change', onChange);
    root.addEventListener('submit', onSubmit);
    S.built = true;
    return true;
  }

  /* Show what the address names: the board, or one issue. */
  function sync() {
    if (!S.on || !build()) return;
    var sym = symFromHash(), board = $('ipo-board'), detail = $('ipo-detail');
    if (sym) {
      if (sym !== S.sym) {
        S.sym = sym; S.detail = null; S.detailErr = null; S.detailSeq++; S.detailBusy = false;
        S.lots = null; S.riskQ = ''; S.riskTag = null; S.riskAll = false; S.sig = {};
        board.hidden = true; detail.hidden = false;
        drawDetail();
        loadDetail();
        try { $('view-ipo').scrollIntoView({ block: 'start' }); } catch (e) { /* an old browser */ }
      } else if (!S.detail && !S.detailBusy) { loadDetail(); }
    } else {
      var came = !!S.sym;
      S.sym = null; S.detail = null; S.detailSeq++; S.detailBusy = false;
      detail.hidden = true; detail.innerHTML = ''; board.hidden = false;
      if (came || !S.boardDrawn) drawBoard(true);
      if (!S.board || Date.now() - S.boardAt > 60000) loadBoard(!S.boardDrawn);
      else { loadQuotes(); schedule(); }
    }
  }

  function open() {
    var was = S.on;
    S.on = true;
    if (!was) startTick();
    sync();
  }
  function close() {
    S.on = false;
    clearTimeout(S.timer);
    clearInterval(S.tick);
  }

  window.addEventListener('hashchange', function () { if (S.on) sync(); });
  document.addEventListener('visibilitychange', function () {
    if (!document.hidden && S.on && !S.sym && S.board && Date.now() - S.boardAt > 90000) loadBoard(false);
  });

  // A #discover/ipo address can switch to the tab before this deferred file
  // has run, and then nobody called open(). Check once the page has settled.
  function openIfShowing() {
    var v = $('view-ipo');
    if (v && v.style.display === 'block' && !S.built) open();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', function () { setTimeout(openIfShowing, 0); });
  else setTimeout(openIfShowing, 0);

  window.AltahaIPO = { open: open, close: close };
})();
