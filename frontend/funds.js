/* ═══════════════════════════════════════════════════════════════════════════
   Altaha Screener — funds.js

   Fund house portfolios, from the monthly disclosures SEBI requires.

   HOW THIS DIFFERS FROM THE INVESTOR VIEW, AND WHY THAT MATTERS ON SCREEN
   The two pages look alike and are built on opposite kinds of data. The
   investor side reads quarterly shareholding filings, which name a holder only
   above 1% — so those portfolios are a floor. This side reads a fund's own
   monthly portfolio statement, which is COMPLETE: every position, however
   small, with an ISIN on each row. A reader moving between the two will carry
   assumptions from one to the other, so each page states its own limits in its
   own words rather than sharing a single vague disclaimer.

   THE ONE THING THIS PAGE MUST NOT IMPLY
   That it covers the industry. AMFI lists 53 fund houses and publishes a
   directory, not a feed; each pack comes from that AMC's own website and many
   build their download list in JavaScript. The count read is printed at the
   top of the list, and a fund house that is absent is absent because it has
   not been READ — never because it holds nothing.

   PERCENTAGES ARE NOT ADDED
   A company held by twenty-two schemes has twenty-two weights, each a share of
   a different portfolio. Adding them produces a number that means nothing, so
   scheme weights are not shown at all. What is shown is each holding's rupee
   value across the house and its share of the house's listed equity: one
   share of one total.
   ═══════════════════════════════════════════════════════════════════════════ */

(function () {
  'use strict';

  var API = (typeof API_BASE !== 'undefined' && API_BASE)
    ? API_BASE : 'https://taha-project.onrender.com';

  var loaded = false;
  var directory = null;

  function $(id) { return document.getElementById(id); }
  function esc(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }
  function cr(v) {
    var n = Number(v);
    if (!isFinite(n)) return '—';
    if (n >= 100000) return '₹' + (n / 100000).toFixed(2) + ' lakh cr';
    if (n >= 1) return '₹' + n.toLocaleString('en-IN', { maximumFractionDigits: 0 }) + ' cr';
    return '₹' + (n * 100).toFixed(1) + ' lakh';
  }
  function pct(v) {
    var n = Number(v);
    return isFinite(n) ? n.toFixed(2) + '%' : '—';
  }
  function monthName(iso) {
    if (!iso) return '';
    try {
      var d = new Date(iso + 'T00:00:00');
      return d.toLocaleDateString('en-IN', { month: 'long', year: 'numeric' });
    } catch (e) { return String(iso); }
  }

  /* ── The directory ─────────────────────────────────────────────────────── */

  function paintDirectory(d) {
    var box = $('funds-body');
    if (!box) return;
    if (!d || !d.available || !(d.funds || []).length) {
      box.innerHTML = '<div class="iv-empty">' +
        esc((d && d.message) ||
            'No fund house portfolio has been read yet. The monthly packs are ' +
            'fetched one asset manager at a time.') + '</div>';
      return;
    }
    var cards = d.funds.map(function (f) {
      return '<button type="button" class="iv-card" data-id="' + esc(f.amc_id) + '">' +
        '<b>' + esc(f.amc_name || f.amc_id) + '</b>' +
        '<span class="iv-kind">' + esc(String(f.schemes || 0)) + ' schemes</span>' +
        '<span class="iv-about">' + esc(String(f.rows || 0)) +
          ' disclosed positions</span>' +
        '</button>';
    }).join('');

    box.innerHTML =
      /* One line: coverage, month, and that this is the whole book. A fund
         house not listed has not been read, which "so far" says. */
      '<p class="iv-cover"><b>' + esc(String(d.read)) + '</b> of ' +
      esc(String(d.listed_with_amfi)) + ' fund houses read so far · ' +
      esc(monthName(d.month)) + ' · full holdings, about six weeks old</p>' +
      '<div class="iv-grid">' + cards + '</div>';

    box.querySelectorAll('.iv-card').forEach(function (b) {
      b.addEventListener('click', function () { open(b.getAttribute('data-id')); });
    });
  }

  /* ── One fund house ────────────────────────────────────────────────────
     Two plain views of the same book, each one click to fold: where the
     money sits by sector, and stock by stock. No scheme names and no
     per-scheme weights: a reader wants to know what the fund house owns,
     not which of its hundred schemes owns it.

     THE ONE PERCENTAGE SHOWN
     "% of equity" is a position's rupee value over the rupee value of every
     listed company the house holds. That is one share of one total, so it
     adds up. The scheme weights (each a share of a different scheme) are
     never added and are no longer shown here. */

  var STOCKS_FIRST = 25, SECTORS_FIRST = 12;

  function share(v, total) {
    var n = total ? 100 * v / total : 0;
    return n >= 10 ? n.toFixed(1) + '%' : n >= 0.01 ? n.toFixed(2) + '%' : '<0.01%';
  }
  function symLink(p) {
    return p.symbol
      ? '<a class="fh-sym" href="stock.html?ticker=' + encodeURIComponent(p.symbol) + '">' + esc(p.symbol) + '</a>'
      : '<span class="fh-sym">' + esc(p.isin) + '</span>';
  }
  function barCell(v, top) {
    var w = top ? Math.max(1, Math.min(100, 100 * v / top)) : 0;
    return '<span class="fh-bar" aria-hidden="true"><i style="width:' + w.toFixed(1) + '%"></i></span>';
  }

  function sectorsOf(positions) {
    var by = {};
    positions.forEach(function (p) {
      var k = p.industry || 'Other';
      if (!by[k]) by[k] = { name: k, value: 0, stocks: [] };
      by[k].value += Number(p.value_cr) || 0;
      by[k].stocks.push(p);
    });
    return Object.keys(by).map(function (k) { return by[k]; })
      .sort(function (a, b) { return b.value - a.value; });
  }

  function sectorRows(sectors, total, from, to) {
    var top = sectors.length ? sectors[0].value : 0;
    return sectors.slice(from, to).map(function (g) {
      var n = g.stocks.length;
      return '<details class="fh-sec">' +
        '<summary>' +
          '<span class="fh-nm">' + esc(g.name) + '</span>' +
          '<span class="fh-n">' + n + (n === 1 ? ' stock' : ' stocks') + '</span>' +
          '<span class="fh-v tnum">' + esc(cr(g.value)) + '</span>' +
          '<span class="fh-p tnum">' + share(g.value, total) + '</span>' +
          barCell(g.value, top) +
        '</summary>' +
        '<ol class="fh-sub">' + g.stocks.map(function (p) {
          return '<li><span class="fh-st">' + symLink(p) + '<span class="fh-co">' + esc(p.name) + '</span></span>' +
            '<span class="fh-v tnum">' + esc(cr(p.value_cr)) + '</span>' +
            '<span class="fh-p tnum">' + share(p.value_cr, total) + '</span><span></span></li>';
        }).join('') + '</ol>' +
        '</details>';
    }).join('');
  }

  function stockRows(list, total, top, from) {
    return list.map(function (p, i) {
      return '<tr>' +
        '<td class="fh-rk tnum">' + (from + i + 1) + '</td>' +
        '<td>' + symLink(p) + '<span class="fh-co">' + esc(p.name) + '</span></td>' +
        '<td class="fh-ind">' + esc(p.industry || '') + '</td>' +
        '<td class="fh-v tnum">' + esc(cr(p.value_cr)) + '</td>' +
        '<td class="fh-p tnum">' + share(p.value_cr, total) + '</td>' +
        '<td class="fh-bc">' + barCell(p.value_cr, top) + '</td>' +
        '</tr>';
    }).join('');
  }

  function paintFund(d) {
    var box = $('funds-body');
    if (!box) return;
    var back = '<button type="button" class="iv-back" id="fund-back">' +
      '&larr; All fund houses</button>';

    if (!d || !d.available) {
      box.innerHTML = back + '<div class="iv-empty">' +
        esc((d && d.message) || 'Nothing could be read for this fund house.') +
        '</div>';
      wireBack();
      return;
    }

    var pos = (d.positions || []).slice().sort(function (a, b) { return (b.value_cr || 0) - (a.value_cr || 0); });
    var total = pos.reduce(function (t, p) { return t + (Number(p.value_cr) || 0); }, 0);
    var sectors = sectorsOf(pos);
    var topStock = pos.length ? pos[0].value_cr : 0;
    var others = d.not_on_nse || [];
    var otherVal = others.reduce(function (t, p) { return t + (Number(p.value_cr) || 0); }, 0);

    var head =
      '<h3 class="iv-name">' + esc(d.name || d.amc_id) + '</h3>' +
      '<p class="iv-asof"><b>' + esc(cr(total)) + '</b> in ' + esc(String(pos.length)) +
        ' listed compan' + (pos.length === 1 ? 'y' : 'ies') + ' · ' + esc(String(sectors.length)) + ' sectors · ' +
        esc(monthName(d.month)) + ', about six weeks old' +
        (d.source ? ' · <a href="' + esc(webHref(d.source)) + '" target="_blank" rel="noopener">Source</a>' : '') +
      '</p>';

    if (!pos.length) {
      box.innerHTML = back + head + '<div class="iv-empty">No listed equity in this pack.</div>';
      wireBack();
      return;
    }

    var sectorBlock =
      '<details class="fh-block" open><summary class="fh-bh">By sector <span>' + sectors.length + '</span></summary>' +
        '<div class="fh-head fh-sechead"><span>Sector</span><span>Stocks</span><span>Value</span><span>% of equity</span><span></span></div>' +
        '<div class="fh-secs" id="fh-secs">' + sectorRows(sectors, total, 0, SECTORS_FIRST) + '</div>' +
        (sectors.length > SECTORS_FIRST
          ? '<button type="button" class="fh-more" id="fh-secmore">Show all ' + sectors.length + ' sectors</button>' : '') +
      '</details>';

    var stockBlock =
      '<details class="fh-block" open><summary class="fh-bh">By stock <span>' + pos.length + '</span></summary>' +
        '<input type="search" class="fh-find" id="fh-find" placeholder="Find a stock or sector" aria-label="Find a stock or sector">' +
        '<table class="fh-tbl"><thead><tr><th class="fh-rk">#</th><th>Stock</th><th class="fh-ind">Sector</th>' +
          '<th class="fh-v">Value</th><th class="fh-p">% of equity</th><th class="fh-bc"></th></tr></thead>' +
          '<tbody id="fh-rows">' + stockRows(pos.slice(0, STOCKS_FIRST), total, topStock, 0) + '</tbody></table>' +
        (pos.length > STOCKS_FIRST
          ? '<button type="button" class="fh-more" id="fh-stockmore">Show all ' + pos.length + ' stocks</button>' : '') +
      '</details>';

    var foot = (others.length
        ? '<p class="fh-note">Also held: ' + esc(cr(otherVal)) + ' in ' + others.length +
          ' holdings that are not NSE-listed shares, such as fund units. Not counted above.</p>' : '') +
      '<p class="fh-note">Values are from the fund house’s monthly disclosure, all schemes together.</p>';

    box.innerHTML = back + head + sectorBlock + stockBlock + foot;
    wireBack();

    var secMore = $('fh-secmore');
    if (secMore) secMore.addEventListener('click', function () {
      $('fh-secs').insertAdjacentHTML('beforeend', sectorRows(sectors, total, SECTORS_FIRST, sectors.length));
      secMore.remove();
    });
    var stockMore = $('fh-stockmore'), find = $('fh-find'), body = $('fh-rows');
    var all = false;
    function draw() {
      var q = (find.value || '').trim().toLowerCase();
      var list = q ? pos.filter(function (p) {
        return [p.symbol, p.name, p.industry].join(' ').toLowerCase().indexOf(q) > -1;
      }) : (all ? pos : pos.slice(0, STOCKS_FIRST));
      body.innerHTML = list.length ? stockRows(list, total, topStock, 0)
        : '<tr><td colspan="6" class="fh-none">No holding matches “' + esc(q) + '”.</td></tr>';
      if (stockMore) stockMore.hidden = !!q || all;
    }
    if (stockMore) stockMore.addEventListener('click', function () { all = true; draw(); });
    if (find) find.addEventListener('input', draw);
  }

  function wireBack() {
    var b = $('fund-back');
    if (b) b.addEventListener('click', function () { paintDirectory(directory); });
  }

  /* An address somebody else wrote (here, a fund house's own page)
     is followed only over http or https, or as a path on this site. Escaping
     it does not stop "javascript:" from being an address; anything else
     becomes "#". */
  function webHref(u) {
    u = String(u == null ? '' : u).trim();
    return /^https?:\/\//i.test(u) || /^\/(?![\/\\])/.test(u) ? u : '#';
  }

  /* ── Loading ───────────────────────────────────────────────────────────── */

  function busy(msg) {
    var box = $('funds-body');
    if (box) {
      box.innerHTML = '<div class="iv-empty is-loading" aria-busy="true">' +
        esc(msg) + '</div>';
    }
  }

  /* "Try again" had nothing to press, and the list was marked as loaded
     before it was asked for, so coming back to the tab did not ask again. */
  function fail(again) {
    var box = $('funds-body');
    if (box) {
      // data-nosnippet: not to be quoted by a search engine as the page.
      box.innerHTML = '<div class="iv-empty" data-nosnippet>The engine is unreachable. ' +
        'If it has been idle it takes about thirty seconds to wake. Try again.' +
        (again ? '<div><button type="button" class="iv-back" id="funds-retry" style="margin:12px 0 0">Try again</button></div>' : '') +
        '</div>';
      if (again) $('funds-retry').addEventListener('click', again);
    }
  }

  function open(id) {
    busy('Reading the monthly portfolio…');
    fetch(API + '/fund?amc=' + encodeURIComponent(id))
      .then(function (r) { if (!r.ok) throw new Error('down'); return r.json(); })
      .then(paintFund)
      .catch(function () { fail(function () { open(id); }); });
  }

  function load() {
    busy('Loading the fund houses…');
    fetch(API + '/funds')
      .then(function (r) { if (!r.ok) throw new Error('down'); return r.json(); })
      .then(function (d) { directory = d; paintDirectory(d); })
      .catch(function () { loaded = false; fail(function () { loaded = true; load(); }); });
  }

  function watch() {
    var view = $('view-funds');
    if (!view) return;
    var seen = new MutationObserver(function () {
      if (view.style.display !== 'none' && !loaded) { loaded = true; load(); }
    });
    seen.observe(view, { attributes: true, attributeFilter: ['style'] });
    if (view.style.display !== 'none' && !loaded) { loaded = true; load(); }
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', watch);
  } else { watch(); }
})();
