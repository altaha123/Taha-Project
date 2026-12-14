/* ═══════════════════════════════════════════════════════════════════════════
   Altaha Screener — lenses.js

   Lenses: named investing philosophies, each applied as a set of rules to
   every company whose statements the site has read. Two views on the
   homepage, both behind Ideas › Investor styles:

     #research/lenses          every lens as a card, with how many companies
                               meet it, and under the cards the companies
                               that meet several lenses at once
     #research/lenses/<id>     one lens: the idea, its rules, the companies
                               that meet every judged rule, and the near misses

   ONE PAGE, NOT TWO
   "Companies that meet several lenses" used to be a tool of its own called
   Convergence, listed beside this one in the menu. It is the same idea seen
   from the other end (which stocks, rather than which style), so it is a
   section of this page now. #research/lenses/convergence opens the page at
   that section, and so do the old #research/convergence addresses, which
   nav.js sends here.

   WHAT THE PAGE SAYS, AND WHAT IT NEVER SAYS
   The wording is factual and nothing else: a company "meets Gorilla criteria"
   or "passes 3 of 4 rules". Every view carries the notice the API sends with
   the data. A rule that could not be judged is shown as a dash with the
   reason, never as a pass or a fail.

   Everything is read from the nightly run the API caches; nothing is
   computed here except layout.
   ═══════════════════════════════════════════════════════════════════════════ */

(function () {
  'use strict';

  var API = (typeof API_BASE !== 'undefined' && API_BASE)
    ? API_BASE : 'https://taha-project.onrender.com';
  var NOTICE = 'Rules-based filters on past filings. Not investment advice.';
  var REDUCED = false;
  try { REDUCED = window.matchMedia('(prefers-reduced-motion: reduce)').matches; } catch (e) {}

  var cache = { index: null, lens: {}, convergence: {} };

  function $(id) { return document.getElementById(id); }
  function esc(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }
  function getJSON(path) {
    return fetch(API + path, { headers: { Accept: 'application/json' } }).then(function (r) {
      if (!r.ok) throw new Error('HTTP ' + r.status);
      return r.json();
    });
  }
  function stockHref(sym) { return 'stock.html?ticker=' + encodeURIComponent(sym); }
  function plural(n, one, many) { return n + ' ' + (n === 1 ? one : many); }

  function when(run) {
    if (!run || !run.finished_utc) return '';
    try {
      var d = new Date(run.finished_utc);
      return d.toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' });
    } catch (e) { return ''; }
  }

  function footer() {
    return '<p class="ln-notice" role="note">' + esc(NOTICE) + '</p>';
  }

  function loading(host, what) {
    host.innerHTML = '<div class="ln-state"><span class="ln-spin" aria-hidden="true"></span>' +
      'Loading ' + esc(what) + '…</div>' + footer();
  }

  function failed(host, retry) {
    host.innerHTML = '<div class="ln-state">The lens results could not be loaded. ' +
      'The server may be waking up; this takes about thirty seconds.' +
      '<button type="button" class="ln-btn">Try again</button></div>' + footer();
    var b = host.querySelector('.ln-btn');
    if (b) b.addEventListener('click', retry);
  }

  /* A number that counts up to its value once it scrolls into view. The real
     figure is in the page until then, so a screen reader, a print or anything
     that reads the card before it is on screen never sees a false zero. */
  function countUp(node) {
    var end = Number(node.getAttribute('data-count')) || 0;
    node.textContent = end.toLocaleString('en-IN');
    if (REDUCED || end === 0 || !('IntersectionObserver' in window)) return;
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (en) {
        if (!en.isIntersecting) return;
        io.disconnect();
        var t0 = null, dur = 550;
        function step(ts) {
          if (t0 === null) t0 = ts;
          var p = Math.min(1, (ts - t0) / dur);
          var eased = 1 - Math.pow(1 - p, 3);
          node.textContent = Math.round(end * eased).toLocaleString('en-IN');
          if (p < 1) requestAnimationFrame(step);
        }
        requestAnimationFrame(step);
      });
    }, { threshold: 0.4 });
    io.observe(node);
  }

  /* ── The address: #research/lenses[/<id>] ─────────────────────────────── */

  function hashParts() {
    return (location.hash || '').replace(/^#/, '').split('/');
  }
  var TOGETHER = 'convergence';       // the address of the section, not a lens
  function lensFromHash() {
    var p = hashParts();
    var id = (p[1] === 'lenses' && p[2]) ? decodeURIComponent(p[2]) : null;
    return id === TOGETHER ? null : id;
  }
  function wantsTogether() {
    var p = hashParts();
    return p[1] === TOGETHER || p[0] === TOGETHER || (p[1] === 'lenses' && p[2] === TOGETHER);
  }

  /* ── 1 · The index ────────────────────────────────────────────────────── */

  var GLYPH = {
    gorilla:   '<path d="M4 20h16"/><path d="M6 20V10l6-5 6 5v10"/><path d="M10 20v-5h4v5"/>',
    moat:      '<path d="M3 17c3 2 6 2 9 0s6-2 9 0"/><path d="M6 13V6h12v7"/><path d="M10 13V9h4v4"/>',
    tenbagger: '<path d="M4 19 10 13l4 3 6-8"/><path d="M15 8h5v5"/>',
    coffeecan: '<path d="M6 7h11v9a4 4 0 0 1-4 4H10a4 4 0 0 1-4-4Z"/><path d="M17 10h1.5a2.5 2.5 0 0 1 0 5H17"/><path d="M9 3v2M12 3v2M15 3v2"/>',
    qglp:      '<rect x="4" y="4" width="7" height="7" rx="1.5"/><rect x="13" y="4" width="7" height="7" rx="1.5"/><rect x="4" y="13" width="7" height="7" rx="1.5"/><rect x="13" y="13" width="7" height="7" rx="1.5"/>',
    akre:      '<path d="M5 10h14"/><path d="M7 10l-2 10M12 10v10M17 10l2 10"/><path d="M4 7h16"/>',
    nomad:     '<circle cx="12" cy="12" r="8"/><path d="m15.5 8.5-2 5-5 2 2-5Z"/>',
    cannibal:  '<circle cx="12" cy="12" r="8"/><path d="M12 12 19 8.5M12 12l7 3.5"/>',
    owner:     '<circle cx="12" cy="8" r="3.5"/><path d="M5 20a7 7 0 0 1 14 0"/>',
    capcycle:  '<path d="M20 12a8 8 0 1 1-2.3-5.7"/><path d="M20 4v4h-4"/>'
  };
  function glyph(id) {
    return '<span class="ln-glyph" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" ' +
      'stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">' +
      (GLYPH[id] || GLYPH.nomad) + '</svg></span>';
  }

  // Decorative landscape, independent of prices and screening results.
  function landscape() {
    return '<svg class="ln-hills" viewBox="0 0 540 240" aria-hidden="true" focusable="false">' +
      '<defs><linearGradient id="ln-dawn" x2="0" y2="1"><stop stop-color="var(--lens-dawn)"/><stop offset="1" stop-color="var(--lens-dusk)"/></linearGradient>' +
      '<pattern id="ln-hatch" width="5" height="5" patternUnits="userSpaceOnUse" patternTransform="rotate(32)"><path stroke="var(--lens-hatch)" stroke-opacity=".32" d="M0 0V5"/></pattern></defs>' +
      '<g fill="none" stroke="var(--lens-halo)" stroke-opacity=".27"><circle cx="343" cy="112" r="86"/><circle cx="343" cy="112" r="110" stroke-dasharray="1 5"/><circle cx="343" cy="112" r="143"/></g>' +
      '<circle class="ln-sun" cx="343" cy="112" r="64" fill="url(#ln-dawn)"/>' +
      '<path fill="var(--lens-far)" d="M0 209 118 140 148 150 216 98 233 112 268 88 347 145 450 79 512 119 540 98V240H0Z"/>' +
      '<path fill="var(--lens-mid)" d="M0 225 124 160 177 177 266 117 323 154 416 98 446 112 501 67 540 90V240H0Z"/>' +
      '<path fill="url(#ln-hatch)" d="M177 177 266 117 238 158 259 149 191 201ZM323 154 416 98 394 130 407 125 350 169ZM446 112 501 67 480 106 502 95 437 148Z"/>' +
      '<path fill="var(--lens-near)" d="M0 223 148 169 222 194 266 173 290 177 382 132 424 150 540 98V240H0Z"/>' +
      '<path fill="var(--lens-base)" d="M0 240 90 217 200 226 306 191 368 202 472 148 496 153 540 126V240Z"/>' +
      '<path class="ln-ridge" fill="none" stroke="var(--lens-ridge)" stroke-width="1.5" pathLength="1" d="M90 217 200 226 306 191 368 202 472 148 496 153 540 126"/>' +
      '<path stroke="var(--lens-birds)" fill="none" d="M181 66q7 0 10 6 3-7 11-8m-40 18q5 0 8 4 2-5 8-6m270-42h12m-6-6v12"/></svg>';
  }

  var filter = 'all', query = '';
  function wireGallery(host) {
    var search = $('ln-search'), cards = host.querySelectorAll('.ln-card');
    var buttons = host.querySelectorAll('[data-ln-filter]');
    function update() {
      var shown = 0, term = query.trim().toLowerCase();
      cards.forEach(function (card) {
        var status = card.classList.contains('is-soon') ? 'soon' : 'live';
        card.hidden = (filter !== 'all' && filter !== status) ||
          !card.querySelector('.ln-description').textContent.toLowerCase().includes(term);
        if (!card.hidden) card.style.setProperty('--i', Math.min(shown++, 6));
      });
      buttons.forEach(function (button) {
        button.setAttribute('aria-pressed', button.dataset.lnFilter === filter);
      });
      $('ln-empty').hidden = shown > 0;
      $('ln-found').textContent = plural(shown, 'style', 'styles') + ' shown';
    }
    buttons.forEach(function (button) {
      button.onclick = function () { filter = button.dataset.lnFilter; update(); };
    });
    search.value = query;
    search.oninput = function () { query = search.value; update(); };
    $('ln-clear').onclick = function () {
      filter = 'all'; search.value = query = ''; update(); search.focus();
    };
    update();
  }

  function renderIndex(host, d) {
    var live = d.lenses.filter(function (l) { return l.status === 'live'; }).length;
    var html = '<header class="ln-banner">' + landscape() +
      '<div><h2>Investor <em>styles</em></h2>' +
      '<p>Explore the rules behind each investing style and see which companies match.</p>' +
      '<a href="#research/lenses/' + TOGETHER + '" id="ln-jump">See where styles overlap <span aria-hidden="true">↓</span></a></div></header>' +
      '<div class="ln-tools"><div role="group" aria-label="Filter styles">' +
      '<button type="button" data-ln-filter="all">All styles <span>' + d.lenses.length + '</span></button>' +
      '<button type="button" data-ln-filter="live">Live <span>' + live + '</span></button>' +
      '<button type="button" data-ln-filter="soon">Coming soon <span>' + (d.lenses.length - live) + '</span></button></div>' +
      '<label><svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="10" cy="10" r="7"/><path d="m15 15 6 6"/></svg>' +
      '<input type="search" id="ln-search" aria-label="Search styles and investors" placeholder="Search styles or investors"></label></div>' +
      '<span class="sc-vh" id="ln-found" role="status"></span>' +
      '<div id="ln-empty" hidden>No matching styles. <button type="button" id="ln-clear">Clear filters</button></div>' +
      '<div class="ln-grid">';
    var ordered = d.lenses.slice().sort(function (a, b) {
      return Number(b.status === 'live') - Number(a.status === 'live');
    });
    ordered.forEach(function (l, i) {
      var soon = l.status !== 'live';
      var c = l.counts || {};
      html += '<a class="ln-card' + (soon ? ' is-soon' : '') + '" href="#research/lenses/' +
        encodeURIComponent(l.id) + '" data-lens="' + esc(l.id) + '" style="--i:' + i + '">' +
        '<span class="ln-card-top">' + glyph(l.id) +
          (soon ? '<span class="ln-soon">Coming soon</span>'
                : '<span class="ln-rules">' + plural(l.rules.length, 'rule', 'rules') + '</span>') +
        '</span>' +
        '<span class="ln-description"><span class="ln-name">' + esc(l.name) + '</span> ' +
        '<span class="ln-orig">' + esc(l.originator) + '</span> ' +
        '<span class="ln-idea">' + esc(l.idea) + '</span></span>' +
        (soon
          ? '<span class="ln-why">' + esc(l.coming_soon_reason || '') + '</span>'
          : !d.run ? '<span class="ln-why">Awaiting first run</span>'
          : '<span class="ln-count"><b data-count="' + (c.pass || 0) + '">' + (c.pass || 0) + '</b>' +
            '<span>' + ((c.pass || 0) === 1 ? 'company meets it' : 'companies meet it') +
            '<i>' + esc(plural(c.near_miss || 0, 'near miss', 'near misses')) + '</i></span></span>') +
        '<span class="ln-arrow" aria-hidden="true">→</span></a>';
    });
    html += '</div><div class="ln-meta">' +
      (d.run ? 'Screened ' + n(d.run.companies) + ' companies · ' + esc(when(d.run)) : 'Awaiting first run') +
      '</div>' + runPanel();
    /* Style overlap. Filled by showConvergence() once the cards are
       on the page, so the cards never wait for it. */
    html += '<section class="ln-together" id="ln-together" aria-labelledby="ln-together-h">' +
      '<header class="ln-together-head"><p class="ln-kicker">Style overlap</p>' +
      '<h3 id="ln-together-h">Companies that meet several lenses at once</h3></header>' +
      '<div id="convergence-body"></div></section>';
    html += footer();
    host.innerHTML = html;
    wireGallery(host);
    showConvergence();
    var jump = host.querySelector('#ln-jump');
    if (jump) jump.addEventListener('click', function (ev) {
      ev.preventDefault();
      try { history.replaceState(null, '', '#research/lenses/' + TOGETHER); } catch (e) {}
      scrollToTogether();
    });

    Array.prototype.forEach.call(host.querySelectorAll('.ln-count b'), countUp);
    wireRun(host);
    Array.prototype.forEach.call(host.querySelectorAll('.ln-card'), function (a) {
      a.addEventListener('click', function (ev) {
        ev.preventDefault();
        openLens(a.getAttribute('data-lens'), true);
      });
    });
  }

  /* `together`: open at the companies-that-meet-several section. */
  function showIndex(together) {
    var host = $('lenses-body');
    if (!host) return;
    function done() { if (together) scrollToTogether(); }
    if (cache.index) { renderIndex(host, cache.index); done(); return; }
    loading(host, 'lenses');
    getJSON('/api/lenses').then(function (d) {
      cache.index = d;
      if (!lensFromHash()) { renderIndex(host, d); done(); }
    }).catch(function () { failed(host, function () { showIndex(together); }); });
  }

  function scrollToTogether() {
    var sec = $('ln-together');
    if (!sec) return;
    var chrome = document.querySelector('.sh-chrome');
    function go() {
      var y = sec.getBoundingClientRect().top + window.scrollY - ((chrome && chrome.offsetHeight) || 0) - 14;
      window.scrollTo({ top: Math.max(0, y), behavior: REDUCED ? 'auto' : 'smooth' });
    }
    // Twice: the cards above settle their height a moment after they are drawn.
    go(); setTimeout(go, 350);
  }

  /* ── The Run button ───────────────────────────────────────────────────────
     Starts one background job on the API: compute every lens now, then read
     industry and ownership for the companies not yet read, recomputing as it
     goes. The page polls for progress, so the tab can be closed and reopened.
     The admin key is asked for once, held in memory for this tab only, and
     sent as a header, never stored and never put in a URL. */

  var RUN_KEY = '';
  var runTimer = null;
  var lastComputes = null;
  var runState = null;

  function runKey(force) {
    if (!RUN_KEY || force) {
      RUN_KEY = window.prompt('Admin key: the value set as ADMIN_KEY on Render.\n\n' +
        'Kept for this browser tab only and sent as a header.') || '';
    }
    return RUN_KEY;
  }

  function runPanel() {
    return '<div class="ln-run" id="ln-run">' +
      '<button type="button" class="ln-runbtn" id="ln-runbtn">' +
        '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8 5v14l11-7z"/></svg>' +
        '<span>Run</span></button>' +
      '<button type="button" class="ln-stopbtn" id="ln-stopbtn" hidden>Stop</button>' +
      '<span class="ln-runst" id="ln-runst" aria-live="polite">' +
        esc(runText(runState) || 'Computes every lens now, then reads industry and ownership ' +
        'for companies not yet read.') + '</span></div>';
  }

  function n(v) { return Number(v || 0).toLocaleString('en-IN'); }

  function runText(st) {
    if (!st || !st.available) return '';
    var read = st.profiled != null && st.universe
      ? n(st.profiled) + ' of ' + n(st.universe) + ' companies have industry and ownership read'
      : '';
    if (st.running) {
      var what = st.phase === 'computing' ? 'Computing the lenses'
        : st.phase === 'waiting' ? 'The exchange is refusing; waiting before the next slice'
        : st.phase === 'reading' ? 'Reading industry and ownership: ' + n(st.companies_read) +
          ' companies this run'
        : 'Starting';
      return what + (read ? ' · ' + read : '') + ' · computed ' + n(st.computes) + '×';
    }
    if (st.error) return 'The last run stopped with an error: ' + st.error;
    if (st.phase === 'done') {
      return (st.message ? st.message + ' ' : 'Run finished. ') + (read ? read + '.' : '');
    }
    return read ? read + '.' : '';
  }

  function paintRun(st) {
    runState = st;
    var b = $('ln-runbtn'), x = $('ln-stopbtn'), t = $('ln-runst');
    if (!b || !t) return;
    var busy = !!(st && st.running);
    b.disabled = busy;
    b.classList.toggle('is-busy', busy);
    b.querySelector('span').textContent = busy ? 'Running…' : 'Run';
    if (x) x.hidden = !busy;
    var txt = runText(st);
    if (txt) t.textContent = txt;
    t.classList.toggle('is-error', !!(st && st.error && !busy));
  }

  function pollRun() {
    clearTimeout(runTimer);
    getJSON('/api/lenses/run').then(function (st) {
      paintRun(st);
      /* Each finished compute changes the counts, so the cards are refreshed
         while the job keeps going rather than only at the end. */
      if (lastComputes !== null && st.computes !== lastComputes) refreshCounts();
      lastComputes = st.computes;
      if (st.running) runTimer = setTimeout(pollRun, 4000);
      else if (st.phase === 'done' || st.phase === 'error') refreshCounts();
    }).catch(function () { runTimer = setTimeout(pollRun, 10000); });
  }

  function refreshCounts() {
    cache.lens = {};
    cache.convergence = {};
    getJSON('/api/lenses').then(function (d) {
      cache.index = d;
      var host = $('lenses-body');
      if (host && !lensFromHash() && $('ln-run')) renderIndex(host, d);
    }).catch(function () {});
  }

  function adminPost(path) {
    var k = runKey();
    if (!k) return Promise.reject(new Error('no key'));
    return fetch(API + path, { method: 'POST', headers: { 'X-Admin-Key': k } }).then(function (r) {
      if (r.status === 401) { RUN_KEY = ''; throw new Error('key'); }
      if (!r.ok) throw new Error('HTTP ' + r.status);
      return r.json();
    });
  }

  function wireRun(host) {
    var b = host.querySelector('#ln-runbtn'), x = host.querySelector('#ln-stopbtn');
    if (!b) return;
    b.addEventListener('click', function () {
      var t = $('ln-runst');
      if (t) t.textContent = 'Starting…';
      adminPost('/admin/lenses/run').then(function (st) {
        lastComputes = 0;
        paintRun(st);
        pollRun();
      }).catch(function (e) {
        if (!t) return;
        t.textContent = e.message === 'key' ? 'The admin key was not accepted. Press Run to try again.'
          : e.message === 'no key' ? 'Run needs the admin key.'
          : 'The run could not be started. The server may be waking up; try again in a minute.';
        t.classList.add('is-error');
      });
    });
    if (x) x.addEventListener('click', function () {
      adminPost('/admin/lenses/run/stop').then(paintRun).catch(function () {});
    });
    if (runState) paintRun(runState);
    else pollRun();
  }

  /* ── 2 · One lens ─────────────────────────────────────────────────────── */

  var MARK = { pass: '✓', fail: '✗', na: '–' };
  var WORD = { pass: 'Passes', fail: 'Does not pass', na: 'Not judged' };

  function ruleCell(r, i) {
    var res = r.result || 'na';
    var tip = WORD[res] + ': ' + r.label +
      (r.display ? ' · ' + r.display : '') + (r.note ? ' · ' + r.note : '');
    return '<td class="ln-cell is-' + res + '" title="' + esc(tip) + '" aria-label="Rule ' +
      (i + 1) + ': ' + esc(tip) + '"><span>' + MARK[res] + '</span>' +
      (r.display ? '<small>' + esc(r.display) + '</small>' : '') + '</td>';
  }

  function table(rows, rules, caption) {
    if (!rows.length) return '';
    var h = '<div class="ln-tablewrap"><table class="ln-table"><caption class="ln-sr">' +
      esc(caption) + '</caption><thead><tr><th scope="col">Company</th>';
    rules.forEach(function (r, i) {
      h += '<th scope="col" title="' + esc(r.label) + '">R' + (i + 1) + '</th>';
    });
    h += '<th scope="col">Rules passed</th></tr></thead><tbody>';
    rows.forEach(function (s) {
      h += '<tr><th scope="row"><a href="' + stockHref(s.symbol) + '">' +
        '<b>' + esc(s.symbol) + '</b><span>' + esc(s.company || '') + '</span></a>' +
        (s.industry ? '<em>' + esc(s.industry) + '</em>' : '') + '</th>';
      s.rules.forEach(function (r, i) { h += ruleCell(r, i); });
      h += '<td class="ln-score">' + s.passed + ' of ' + s.total +
        (s.na ? '<small>' + s.na + ' not judged</small>' : '') + '</td></tr>';
    });
    return h + '</tbody></table></div>';
  }

  function renderLens(host, d) {
    var l = d.lens, soon = l.status !== 'live', c = d.counts || {};
    var html = '<nav class="ln-back"><a href="#research/lenses">← Investor styles</a></nav>' +
      '<header class="ln-hero">' + glyph(l.id) +
      '<p class="ln-kicker">' + esc(l.originator) + '</p>' +
      '<h2>' + esc(l.name) + '</h2>' +
      '<p class="ln-hero-idea">' + esc(l.idea) + '</p></header>';

    html += '<section class="ln-rulebox" aria-label="Rules"><h3>The rules</h3><ol class="ln-rulelist">';
    l.rules.forEach(function (r, i) {
      html += '<li><span class="ln-rn">R' + (i + 1) + '</span>' + esc(r.label) + '</li>';
    });
    html += '</ol><p class="ln-small">A rule that cannot be computed from a company\'s filings ' +
      '(too little history, a line not filed) is not judged. A company is listed only when at least ' +
      Math.round((l.min_coverage || 0.75) * 100) + '% of the rules could be judged.</p></section>';

    if (soon) {
      html += '<div class="ln-soonbox"><b>Coming soon.</b> ' + esc(l.coming_soon_reason || '') +
        '</div>' + footer();
      host.innerHTML = html;
      wireBack(host);
      return;
    }

    var passing = d.passing || [], near = d.near_misses || [];
    html += '<section class="ln-results"><h3>' +
      (passing.length ? plural(passing.length, 'company meets', 'companies meet') + ' ' +
        esc(l.name) + ' criteria' : 'No company meets every judged rule in the latest run') +
      '</h3>' +
      '<p class="ln-small">Hover or tap a mark for the figure behind it. ' +
      (c.insufficient ? esc(plural(c.insufficient, 'company has', 'companies have')) +
        ' too little data to judge. ' : '') +
      (d.run ? 'Computed ' + esc(when(d.run)) + '.' : '') + '</p>' +
      table(passing, l.rules, 'Companies that meet ' + l.name + ' criteria') + '</section>';

    if (near.length) {
      html += '<details class="ln-near"><summary>Near misses <span>' + near.length +
        ' pass all but one judged rule</span></summary>' +
        table(near, l.rules, 'Near misses for ' + l.name) + '</details>';
    }
    html += footer();
    host.innerHTML = html;
    wireBack(host);
  }

  function wireBack(host) {
    var a = host.querySelector('.ln-back a');
    if (a) a.addEventListener('click', function (ev) {
      ev.preventDefault();
      history.pushState(null, '', '#research/lenses');
      showIndex();
      scrollTop();
    });
  }

  function scrollTop() {
    var v = $('view-lenses');
    if (!v) return;
    var chrome = document.querySelector('.sh-chrome');
    var y = v.getBoundingClientRect().top + window.scrollY - ((chrome && chrome.offsetHeight) || 0) - 12;
    window.scrollTo({ top: Math.max(0, y), behavior: REDUCED ? 'instant' : 'smooth' });
  }

  function openLens(id, push) {
    var host = $('lenses-body');
    if (!host || !id) return;
    if (push) history.pushState(null, '', '#research/lenses/' + encodeURIComponent(id));
    scrollTop();
    if (cache.lens[id]) { renderLens(host, cache.lens[id]); return; }
    loading(host, 'the lens');
    getJSON('/api/lenses/' + encodeURIComponent(id)).then(function (d) {
      cache.lens[id] = d;
      if (lensFromHash() === id) renderLens(host, d);
    }).catch(function () { failed(host, function () { openLens(id, false); }); });
  }

  function routeLenses(together) {
    var id = lensFromHash();
    if (id) openLens(id, false); else showIndex(together || wantsTogether());
  }

  /* ── 3 · Convergence ──────────────────────────────────────────────────── */

  var convMin = 3;

  function renderConvergence(host, d) {
    var rows = d.stocks || [];
    var html = '<div class="ln-convbar" role="group" aria-label="Minimum lenses met">' +
      '<span>Meets at least</span>';
    [2, 3, 4].forEach(function (n) {
      html += '<button type="button" class="ln-chip' + (n === convMin ? ' on' : '') +
        '" data-min="' + n + '" aria-pressed="' + (n === convMin) + '">' + n + ' lenses</button>';
    });
    html += '</div>';
    if (!rows.length) {
      html += '<div class="ln-state">No company meets ' + convMin + ' or more lenses in the latest run.</div>';
    } else {
      html += '<ol class="ln-conv">';
      rows.forEach(function (s, i) {
        html += '<li style="--i:' + Math.min(i, 20) + '"><span class="ln-rank">' + (i + 1) + '</span>' +
          '<a class="ln-conv-co" href="' + stockHref(s.symbol) + '"><b>' + esc(s.symbol) + '</b>' +
          '<span>' + esc(s.company || '') + '</span>' +
          (s.industry ? '<em>' + esc(s.industry) + '</em>' : '') + '</a>' +
          '<span class="ln-conv-n"><b>' + s.passed + '</b> of ' + (d.live_lenses || 0) + ' live lenses</span>' +
          '<span class="ln-badges">' + s.lenses.map(function (l) {
            return '<a class="ln-badge is-pass" href="#research/lenses/' + encodeURIComponent(l.id) +
              '" data-goto-lens="' + esc(l.id) + '">' + esc(l.name) + '</a>';
          }).join('') + '</span></li>';
      });
      html += '</ol>';
    }
    host.innerHTML = html;

    Array.prototype.forEach.call(host.querySelectorAll('.ln-chip'), function (b) {
      b.addEventListener('click', function () {
        convMin = Number(b.getAttribute('data-min')) || 3;
        showConvergence();
      });
    });
    Array.prototype.forEach.call(host.querySelectorAll('[data-goto-lens]'), function (a) {
      a.addEventListener('click', function (ev) {
        ev.preventDefault();
        openLens(a.getAttribute('data-goto-lens'), true);
      });
    });
  }

  function showConvergence() {
    var host = $('convergence-body');
    if (!host) return;
    var key = String(convMin);
    if (cache.convergence[key]) { renderConvergence(host, cache.convergence[key]); return; }
    host.innerHTML = '<div class="ln-state"><span class="ln-spin" aria-hidden="true"></span>Loading the companies…</div>';
    getJSON('/api/lenses/convergence?min_lenses=' + convMin).then(function (d) {
      cache.convergence[key] = d;
      // The reader may have opened a lens while this was on its way.
      var now = $('convergence-body');
      if (now) renderConvergence(now, d);
    }).catch(function () {
      var now = $('convergence-body');
      if (!now) return;
      now.innerHTML = '<div class="ln-state">This list could not be loaded. ' +
        '<button type="button" class="ln-btn">Try again</button></div>';
      now.querySelector('.ln-btn').addEventListener('click', showConvergence);
    });
  }

  /* ── Wiring ───────────────────────────────────────────────────────────── */

  window.addEventListener('altaha:navigate', function (ev) {
    var d = (ev && ev.detail) || {};
    // `sub` is how nav.js says an old Convergence address brought the reader here.
    if (d.tab === 'lenses') routeLenses(d.sub === TOGETHER);
  });
  window.addEventListener('hashchange', function () {
    var p = hashParts();
    if (p[1] === 'lenses') routeLenses();
  });

  function boot() {
    var tl = $('tab-lenses');
    if (tl) tl.addEventListener('click', function () { setTimeout(routeLenses, 0); });
    var v = $('view-lenses');
    if (v && v.style.display !== 'none') routeLenses();
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();

  window.AltahaLenses = { open: openLens, index: showIndex,
    convergence: function () { if (window.AltahaNav) window.AltahaNav.go('research', TOGETHER, true); } };
})();
