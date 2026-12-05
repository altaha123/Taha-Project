/* ═══════════════════════════════════════════════════════════════════════════
   Altaha Screener — investors.js

   Investor portfolios, assembled by inverting the shareholding filings.

   THE THING THIS VIEW MUST NEVER LET A READER BELIEVE
   That it is showing a portfolio. It is showing the part of one that crossed
   1% of a company's equity, as at a quarter end up to four months ago. A
   ₹400 crore position in a large cap sits below that line and does not appear
   at all. So the floor and the lag are on the page itself — in the header of
   every portfolio, not folded away in a footnote — because a reader who takes
   this for a live holdings list has been misled even though every number on
   it is correct.

   WHY EVERY TOTAL COMES APART
   "Vijay Kedia holds 20.91% of Atul Auto" is 18.20% in his own name plus
   2.71% through Kedia Securities. "Rekha Jhunjhunwala holds 14.37% of Metro
   Brands" is three family trusts of which she is trustee — which is not the
   same as owning the shares, and a reader may reasonably think it should not
   be added up at all. So the constituents are rendered under every rolled-up
   position with what each one is. A total you cannot take apart is an
   assertion; one you can is evidence.

   WHAT IS NOT CLAIMED
   A company dropping off the list is labelled "no longer disclosed", never
   "sold" — below 1% the filing simply stops naming a holder, and it does not
   say which happened. A promoter stake is labelled as one, because an
   investor's own company is not a stock pick. No target, no entry, no
   instruction.
   ═══════════════════════════════════════════════════════════════════════════ */

(function () {
  'use strict';

  var API = (typeof API_BASE !== 'undefined' && API_BASE)
    ? API_BASE : 'https://taha-project.onrender.com';

  var loaded = false;
  var directory = null;
  var current = null;
  var dirFilter = 'all';
  var dirQuery = '';
  var posFilter = 'all';
  var posSort = 'stake';
  var quoteCache = {};

  function $(id) { return document.getElementById(id); }
  function esc(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }
  function pct(v, dp) {
    var n = Number(v);
    return isFinite(n) ? n.toFixed(dp == null ? 2 : dp) + '%' : '—';
  }
  function fmtShares(v) {
    var n = Number(v);
    if (!isFinite(n) || n <= 0) return '';
    if (n >= 1e7) return (n / 1e7).toFixed(2) + ' Cr shares';
    if (n >= 1e5) return (n / 1e5).toFixed(2) + ' L shares';
    return Math.round(n).toLocaleString('en-IN') + ' shares';
  }
  function fmtPrice(v) {
    var n = Number(v);
    if (!isFinite(n) || n <= 0) return '';
    return '₹' + n.toLocaleString('en-IN', { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  }
  function toneIndex(str) {
    var h = 0, s = String(str || '');
    for (var i = 0; i < s.length; i++) h = ((h * 31) + s.charCodeAt(i)) | 0;
    return Math.abs(h) % 4;
  }

  var RELATION_TAG = {
    self: 'own name',
    family: 'family',
    entity: 'their company',
    trust: 'family trust',
    joint: 'held jointly'
  };

  var CHANGE_WORD = {
    added: 'added', trimmed: 'trimmed', held: 'unchanged',
    'new': 'new this quarter', unknown: ''
  };

  /* ── The picture beside a name ─────────────────────────────────────────────
     Two initials, with a picture laid over them where investor-pictures.js
     holds one. A picture that does not load removes itself and the initials
     are what is left, so no card ever shows a broken image. What may be a
     picture, and why most names have none, is in that file. */

  function picture(id) {
    var all = window.AltahaInvestorPictures || {};
    return Object.prototype.hasOwnProperty.call(all, id) ? all[id] : null;
  }

  function initials(name) {
    var w = String(name || '').replace(/[^A-Za-zÀ-ɏ ]/g, ' ').trim()
      .split(/\s+/).filter(Boolean);
    if (!w.length) return '?';
    return (w[0][0] + (w.length > 1 ? w[w.length - 1][0] : (w[0][1] || ''))).toUpperCase();
  }

  function symInitials(sym) {
    var clean = String(sym || '').replace(/[^A-Za-z0-9]/g, '').toUpperCase();
    return clean.slice(0, 2) || 'EQ';
  }

  /* `i` is anything with an id, a name and a kind: a directory row or a
     portfolio. A company is a rounded square and a person a circle, picture
     or not, so the two read differently before a single one has a picture. */
  function avatar(i, cls) {
    var pic = picture(i.id);
    var hasMedia = !!(pic && pic.src);
    return '<span class="iv-av' + (i.kind === 'fund' ? ' is-org' : '') +
      (pic && pic.kind === 'logo' ? ' is-logo' : '') +
      (hasMedia ? ' has-pic' : '') +
      (cls ? ' ' + cls : '') +
      '" data-tone="' + toneIndex(i.id || i.name) + '" aria-hidden="true"><i>' +
      esc(initials(i.name)) + '</i>' +
      (hasMedia
        ? '<img loading="lazy" decoding="async" alt="" src="' + esc(pic.src) +
          '" onerror="this.remove()">'
        : '') +
      '</span>';
  }

  /* A free licence asks for the author, the licence and what was changed to
     be named where the picture is shown. This is that, not a courtesy. */
  function linked(text, href) {
    return href
      ? '<a href="' + esc(href) + '" target="_blank" rel="noopener">' + esc(text) + '</a>'
      : esc(text);
  }
  function credit(pic) {
    if (!pic || pic.kind !== 'photo' || !pic.credit) return '';
    return linked(pic.credit, pic.source) +
      (pic.license ? ', ' + linked(pic.license, pic.license_url) : '') +
      (pic.changes ? ', ' + esc(pic.changes) : '');
  }

  /* ── The directory ─────────────────────────────────────────────────────── */

  function renderDirectoryCards(d) {
    var grid = document.querySelector('#investors-body .iv-grid');
    if (!grid || !d) return;
    var q = dirQuery.trim().toLowerCase();
    var list = (d.investors || []).filter(function (i) {
      if (dirFilter === 'active' && !(i.positions > 0)) return false;
      if (dirFilter === 'individual' && i.kind === 'fund') return false;
      if (dirFilter === 'fund' && i.kind !== 'fund') return false;
      if (q) {
        var hay = ((i.name || '') + ' ' + (i.about || '') + ' ' + (i.id || '')).toLowerCase();
        if (hay.indexOf(q) === -1) return false;
      }
      return true;
    });

    if (!list.length) {
      grid.innerHTML = '<div class="iv-empty iv-span-all">No investors match "' +
        esc(dirQuery || dirFilter) + '".</div>';
      return;
    }

    /* The holding count goes on the card. Clicking a name and landing on an
       empty page reads as a broken feature; the same emptiness, labelled
       before the click, reads as a ledger still being filled. */
    grid.innerHTML = list.map(function (i, idx) {
      var n = i.positions;
      var tag = n == null
        ? (i.kind === 'fund' ? 'fund' : 'individual')
        : (n > 0 ? n + ' holding' + (n === 1 ? '' : 's') : 'none found yet');
      return '<button type="button" class="iv-card has-av' +
        (n === 0 ? ' is-empty' : '') + (n > 0 ? ' has-pos' : '') +
        '" data-id="' + esc(i.id) + '" style="--iv-i:' + Math.min(idx, 18) + '">' +
        avatar(i) +
        '<span class="iv-card-t">' +
        '<b>' + esc(i.name) + '</b>' +
        '<span class="iv-kind">' + esc(tag) + '</span>' +
        '<span class="iv-about">' + esc(i.about || '') + '</span>' +
        '</span>' +
        '</button>';
    }).join('');

    grid.querySelectorAll('.iv-card').forEach(function (b) {
      b.addEventListener('click', function () { open(b.getAttribute('data-id')); });
    });
  }

  function paintDirectory(d) {
    var box = $('investors-body');
    if (!box) return;
    if (!d || !d.available || !(d.investors || []).length) {
      box.innerHTML = '<div class="iv-empty">' +
        esc((d && d.message) || 'The investor list could not be read.') + '</div>';
      return;
    }
    var led = d.ledger || {};
    var all = d.investors || [];
    var nActive = all.filter(function (i) { return i.positions > 0; }).length;
    var nInd = all.filter(function (i) { return i.kind !== 'fund'; }).length;
    var nFund = all.filter(function (i) { return i.kind === 'fund'; }).length;

    var credits = all.map(function (i) {
      var c = credit(picture(i.id));
      return c ? esc(i.name) + ' by ' + c : '';
    }).filter(Boolean);

    /* One line: the 1% floor, the quarterly cadence, and how much of the
       exchange the ledger has read. A portfolio built from 300 companies out
       of 2,000 is a sample, and the count is what says so. Never started and
       part-way through are not the same situation, so "0 read" is not shown
       for a collector that has not run. */
    var read = '';
    if (led.companies_read != null) {
      read = !led.companies_read && led.attempted === 0
        ? ' · <b>nothing read yet</b>'
        : ' · <b>' + esc(String(led.companies_read)) +
          (led.universe ? ' of ' + esc(String(led.universe)) : '') +
          '</b> companies read so far';
    }
    var cover = '<p class="iv-cover">Stakes above 1%, from quarterly filings' +
      (led.latest_period ? ', to ' + esc(led.latest_period) : '') + read +
      (led.persistent === false ? ' · <b>not stored between restarts</b>' : '') +
      '</p>';

    function pill(key, label) {
      return '<button type="button" class="iv-pill' + (dirFilter === key ? ' is-on' : '') +
        '" data-dir-filter="' + key + '">' + esc(label) + '</button>';
    }
    var toolbar =
      '<div class="iv-toolbar">' +
        '<input type="search" class="iv-search" id="iv-dir-search" value="' + esc(dirQuery) +
          '" placeholder="Search ' + all.length + ' investors &amp; funds…" aria-label="Search investors">' +
        '<div class="iv-pills" role="group" aria-label="Filter investors">' +
          pill('all', 'All (' + all.length + ')') +
          (nActive ? pill('active', 'With holdings (' + nActive + ')') : '') +
          pill('individual', 'Individuals (' + nInd + ')') +
          pill('fund', 'Funds (' + nFund + ')') +
        '</div>' +
      '</div>';

    box.innerHTML =
      cover +
      toolbar +
      '<div class="iv-grid"></div>' +
      (credits.length
        ? '<p class="iv-credit">Photographs: ' + credits.join('; ') + '.</p>'
        : '');

    renderDirectoryCards(d);

    var inp = $('iv-dir-search');
    if (inp) {
      inp.addEventListener('input', function () {
        dirQuery = inp.value || '';
        renderDirectoryCards(d);
      });
    }
    box.querySelectorAll('[data-dir-filter]').forEach(function (btn) {
      btn.addEventListener('click', function () {
        dirFilter = btn.getAttribute('data-dir-filter') || 'all';
        box.querySelectorAll('[data-dir-filter]').forEach(function (b) {
          b.classList.toggle('is-on', b === btn);
        });
        renderDirectoryCards(d);
      });
    });
  }

  /* ── One portfolio ─────────────────────────────────────────────────────── */

  function partsList(parts, cls) {
    if (!parts || !parts.length) return '';
    return '<ul class="iv-parts' + (cls ? ' ' + cls : '') + '">' +
      parts.map(function (p) {
        return '<li>' +
          '<span class="nm">' + esc(p.name) + '</span>' +
          '<span class="rel">' + esc(RELATION_TAG[p.relation] || p.relation) + '</span>' +
          '<span class="vv">' + pct(p.pct) + '</span>' +
          '</li>';
      }).join('') + '</ul>';
  }

  function companyLogo(sym) {
    var safe = String(sym || '').toUpperCase().replace(/[^A-Z0-9&_-]/g, '');
    return '<span class="iv-co-logo" data-tone="' + toneIndex(safe) + '" aria-hidden="true">' +
      '<i>' + esc(symInitials(safe)) + '</i>' +
      (safe
        ? '<img loading="lazy" decoding="async" alt="" src="https://images.dhan.co/symbol/' +
          encodeURIComponent(safe) + '.png" onerror="this.remove()">'
        : '') +
      '</span>';
  }

  function quoteBadgeHtml(sym) {
    var q = quoteCache[sym];
    if (!q || !(Number(q.price) > 0)) return '';
    var ch = Number(q.change_pct);
    var hasCh = isFinite(ch) && Math.abs(ch) >= 0.05;
    var cls = ch > 0 ? 'up' : (ch < 0 ? 'dn' : '');
    var chText = hasCh ? ((ch > 0 ? '+' : '') + ch.toFixed(1) + '%') : '';
    return '<span class="iv-q-price">' + esc(fmtPrice(q.price)) + '</span>' +
      (chText ? '<span class="iv-q-chg ' + cls + '">' + esc(chText) + '</span>' : '');
  }

  function positionRow(p, maxPct, idx) {
    var ch = p.change || {};
    var tone = ch.kind === 'added' ? 'up'
             : (ch.kind === 'new' ? 'new'
             : (ch.kind === 'trimmed' ? 'dn' : 'flat'));
    var move = CHANGE_WORD[ch.kind] || '';
    if (ch.delta != null && (ch.kind === 'added' || ch.kind === 'trimmed')) {
      move += ' ' + (ch.delta > 0 ? '+' : '') + Number(ch.delta).toFixed(2) + ' pp';
    }
    var relW = maxPct > 0 ? Math.max(4, Math.min(100, Math.round((Number(p.pct || 0) / maxPct) * 100))) : 0;
    var sharesTxt = fmtShares(p.shares);
    var qHtml = quoteBadgeHtml(p.symbol);

    return '<li class="iv-pos" data-sym="' + esc(p.symbol) + '" style="--iv-i:' + Math.min(idx || 0, 16) + '">' +
      '<div class="iv-pos-head">' +
        companyLogo(p.symbol) +
        '<span class="iv-pos-id">' +
          '<a class="sym" href="stock.html?ticker=' + encodeURIComponent(p.symbol) +
            '">' + esc(p.symbol) + '</a>' +
          (p.promoter
            ? '<span class="iv-flag" title="The investor is a promoter of this ' +
              'company. Their own business, not a position taken in someone ' +
              'else&rsquo;s.">promoter stake</span>' : '') +
          '<span class="iv-quote" data-quote-sym="' + esc(p.symbol) + '">' + qHtml + '</span>' +
        '</span>' +
        '<span class="vv">' + pct(p.pct) + '</span>' +
        (move ? '<span class="mv ' + tone + '">' + esc(move) + '</span>' : '') +
      '</div>' +
      '<div class="iv-bar-wrap">' +
        '<div class="iv-bar-track" aria-hidden="true">' +
          '<span class="iv-bar-fill ' + tone + '" style="--bar-w:' + relW + '%"></span>' +
        '</div>' +
        (sharesTxt ? '<span class="iv-shares">' + esc(sharesTxt) + '</span>' : '') +
      '</div>' +
      /* The breakdown, whenever the headline is a sum of more than one row.
         This is the part that keeps the total honest. */
      (p.split ? partsList(p.parts) : '') +
      (p.beside && p.beside.length
        ? '<p class="iv-beside">Also on this register, not added to the total ' +
          'because the filing does not say how it divides:</p>' +
          partsList(p.beside, 'is-beside')
        : '') +
      '</li>';
  }

  /* Hydrate live price & day change for disclosed holdings in one batch call.
     Gracefully silent when offline or when quotes are unavailable. */
  function hydrateQuotes(symbols) {
    var missing = (symbols || []).filter(function (s) {
      return s && !Object.prototype.hasOwnProperty.call(quoteCache, s);
    }).slice(0, 40);
    if (!missing.length) return;
    fetch(API + '/watchlist/quotes?symbols=' + encodeURIComponent(missing.join(',')))
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (data) {
        if (!data) return;
        var rows = Array.isArray(data) ? data : (data.quotes || data.data || []);
        if (Array.isArray(rows)) {
          rows.forEach(function (q) {
            var s = q && (q.symbol || q.ticker);
            if (s) quoteCache[String(s).toUpperCase()] = q;
          });
        } else if (rows && typeof rows === 'object') {
          Object.keys(rows).forEach(function (k) {
            quoteCache[k.toUpperCase()] = rows[k];
          });
        }
        document.querySelectorAll('#investors-body .iv-quote[data-quote-sym]').forEach(function (el) {
          var sym = el.getAttribute('data-quote-sym');
          var html = quoteBadgeHtml(sym);
          if (html) el.innerHTML = html;
        });
      })
      .catch(function () { /* offline / fixture mode: leave empty cleanly */ });
  }

  /* Who this page is about: the picture, the name, the line about them, and
     whose photograph it is. The same on a full portfolio and an empty one. */
  function whoHead(d) {
    var named = d && d.name;
    var by = named ? credit(picture(d.id)) : '';
    return '<div class="iv-who-head">' +
      (named ? avatar(d, 'lg') : '') +
      '<div>' +
        '<h3 class="iv-name">' + esc(named || 'Not found') + '</h3>' +
        ((d && d.about) ? '<p class="iv-about">' + esc(d.about) + '</p>' : '') +
      '</div></div>' +
      (by ? '<p class="iv-credit">Photograph by ' + by + '.</p>' : '');
  }

  function renderHoldingsList(d) {
    var ul = document.querySelector('#investors-body .iv-list.iv-holdings');
    if (!ul || !d) return;
    var all = d.positions || [];
    var maxPct = all.reduce(function (m, p) { return Math.max(m, Number(p.pct || 0)); }, 0);

    var filtered = all.filter(function (p) {
      if (posFilter === 'all') return true;
      var k = (p.change && p.change.kind) || '';
      return k === posFilter;
    });

    filtered = filtered.slice().sort(function (a, b) {
      if (posSort === 'alpha') return String(a.symbol || '').localeCompare(String(b.symbol || ''));
      if (posSort === 'move') {
        var da = (a.change && a.change.delta != null) ? Number(a.change.delta)
               : ((a.change && a.change.kind === 'new') ? 999 : -999);
        var db = (b.change && b.change.delta != null) ? Number(b.change.delta)
               : ((b.change && b.change.kind === 'new') ? 999 : -999);
        if (db !== da) return db - da;
      }
      return Number(b.pct || 0) - Number(a.pct || 0);
    });

    if (!filtered.length) {
      ul.innerHTML = '<li class="iv-empty iv-span-all">No holdings in this filter.</li>';
      return;
    }
    ul.innerHTML = filtered.map(function (p, idx) {
      return positionRow(p, maxPct, idx);
    }).join('');
  }

  function paintPortfolio(d) {
    var box = $('investors-body');
    if (!box) return;
    posFilter = 'all';
    posSort = 'stake';

    var back = '<button type="button" class="iv-back" id="iv-back">' +
      '&larr; All investors</button>';

    if (!d || !d.available) {
      /* An empty portfolio is a statement about the LEDGER, not about the
         investor, and the page has to say which. Without the coverage line a
         reader concludes the person holds nothing. */
      var cov = d && d.coverage;
      box.innerHTML = back +
        whoHead(d) +
        '<div class="iv-empty">' + esc((d && d.message) ||
          'Nothing could be read for this investor.') + '</div>' +
        (cov && cov.companies_read != null
          ? '<p class="iv-cover"><b>' + esc(String(cov.companies_read)) +
            '</b> companies read so far' +
            (cov.latest_period ? ', to ' + esc(cov.latest_period) : '') +
            ' · fills in nightly</p>'
          : '') +
        (d && d.entities && d.entities.length
          ? '<p class="iv-looking">Names being looked for: ' +
            d.entities.map(function (e) { return '<b>' + esc(e.alias) + '</b>'; })
              .join(', ') + '.</p>'
          : '');
      wireBack();
      return;
    }

    /* A redirect is a statement of fact and gets said before anything else. */
    var redirect = d.redirected_from
      ? '<p class="iv-redirect">You asked for <b>' + esc(d.redirected_from.name) +
        '</b>. ' + esc(d.redirected_from.about || '') + '</p>'
      : '';

    var positions = d.positions || [];
    var counted = positions.length;
    var topPos = positions[0] || null;
    var nNew = 0, nAdd = 0, nTrim = 0, nHeld = 0;
    positions.forEach(function (p) {
      var k = p.change && p.change.kind;
      if (k === 'new') nNew++;
      else if (k === 'added') nAdd++;
      else if (k === 'trimmed') nTrim++;
      else if (k === 'held') nHeld++;
    });

    var head =
      whoHead(d) +
      redirect +
      '<p class="iv-asof"><b>' + esc(d.period || '') + '</b> · ' +
        esc(String(counted)) + ' disclosed holding' + (counted === 1 ? '' : 's') +
        (d.compared_with ? ', compared with ' + esc(d.compared_with) : '') +
        ' · stakes below 1% are not filed</p>';

    var kpis = counted
      ? '<div class="iv-kpis">' +
          '<div class="iv-kpi"><span class="iv-kpi-l">Disclosed holdings</span>' +
            '<b class="iv-kpi-v">' + esc(String(counted)) + '</b>' +
            '<span class="iv-kpi-s">' + esc(d.period || 'Latest quarter') + '</span></div>' +
          '<div class="iv-kpi"><span class="iv-kpi-l">Largest stake</span>' +
            '<b class="iv-kpi-v">' + (topPos ? pct(topPos.pct) : '—') + '</b>' +
            '<span class="iv-kpi-s">' + esc(topPos ? topPos.symbol : '') + '</span></div>' +
          '<div class="iv-kpi"><span class="iv-kpi-l">New / Added</span>' +
            '<b class="iv-kpi-v is-up">' + esc(String(nNew + nAdd)) + '</b>' +
            '<span class="iv-kpi-s">' + (nNew ? nNew + ' new, ' + nAdd + ' added' : 'vs prior quarter') + '</span></div>' +
          '<div class="iv-kpi"><span class="iv-kpi-l">Trimmed</span>' +
            '<b class="iv-kpi-v is-dn">' + esc(String(nTrim)) + '</b>' +
            '<span class="iv-kpi-s">' + (nHeld ? nHeld + ' unchanged' : 'vs prior quarter') + '</span></div>' +
        '</div>'
      : '';

    function fPill(key, label) {
      return '<button type="button" class="iv-pill' + (posFilter === key ? ' is-on' : '') +
        '" data-pos-filter="' + key + '">' + esc(label) + '</button>';
    }
    function sPill(key, label) {
      return '<button type="button" class="iv-sort-btn' + (posSort === key ? ' is-on' : '') +
        '" data-pos-sort="' + key + '">' + esc(label) + '</button>';
    }

    var controls = counted > 1
      ? '<div class="iv-controls">' +
          '<div class="iv-pills" role="group" aria-label="Filter holdings">' +
            fPill('all', 'All (' + counted + ')') +
            (nNew ? fPill('new', 'New (' + nNew + ')') : '') +
            (nAdd ? fPill('added', 'Added (' + nAdd + ')') : '') +
            (nTrim ? fPill('trimmed', 'Trimmed (' + nTrim + ')') : '') +
            (nHeld ? fPill('held', 'Unchanged (' + nHeld + ')') : '') +
          '</div>' +
          '<div class="iv-sorts" role="group" aria-label="Sort holdings">' +
            '<span class="iv-sort-lbl">Sort</span>' +
            sPill('stake', 'Stake %') +
            sPill('move', 'QoQ Move') +
            sPill('alpha', 'A–Z') +
          '</div>' +
        '</div>'
      : '';

    var list = counted
      ? '<ul class="iv-list iv-holdings"></ul>'
      : '<div class="iv-empty">No disclosed holdings in this quarter.</div>';

    var gone = (d.no_longer_disclosed || []).length
      ? '<h4 class="iv-h4">No longer disclosed</h4>' +
        '<p class="iv-sub">Fell below 1% or was sold; the filing does not say which.</p>' +
        '<ul class="iv-list is-gone">' +
          d.no_longer_disclosed.map(function (x) {
            return '<li class="iv-pos"><div class="iv-pos-head">' +
              companyLogo(x.symbol) +
              '<a class="sym" href="stock.html?ticker=' +
                encodeURIComponent(x.symbol) + '">' + esc(x.symbol) + '</a>' +
              '<span class="vv was">was ' + pct(x.was_pct) + '</span>' +
              '</div></li>';
          }).join('') + '</ul>'
      : '';

    var who = (d.entities || []).length
      ? '<h4 class="iv-h4">Names counted as ' + esc(d.name) + '</h4>' +
        '<ul class="iv-who">' + d.entities.map(function (e) {
          return '<li><b>' + esc(e.alias) + '</b>, ' +
            esc(e.relation_word || e.relation) + '</li>';
        }).join('') + '</ul>'
      : '';

    var notes = (d.notes || []).length
      ? '<div class="iv-notes">' + d.notes.map(function (n) {
          return '<p>' + esc(n) + '</p>';
        }).join('') + '</div>'
      : '';

    box.innerHTML = back + head + kpis + controls + list + gone + who + notes;
    if (counted) {
      renderHoldingsList(d);
      hydrateQuotes(positions.map(function (p) { return p.symbol; }));
    }

    box.querySelectorAll('[data-pos-filter]').forEach(function (btn) {
      btn.addEventListener('click', function () {
        posFilter = btn.getAttribute('data-pos-filter') || 'all';
        box.querySelectorAll('[data-pos-filter]').forEach(function (b) {
          b.classList.toggle('is-on', b === btn);
        });
        renderHoldingsList(d);
      });
    });
    box.querySelectorAll('[data-pos-sort]').forEach(function (btn) {
      btn.addEventListener('click', function () {
        posSort = btn.getAttribute('data-pos-sort') || 'stake';
        box.querySelectorAll('[data-pos-sort]').forEach(function (b) {
          b.classList.toggle('is-on', b === btn);
        });
        renderHoldingsList(d);
      });
    });
    wireBack();
  }

  function wireBack() {
    var b = $('iv-back');
    if (b) b.addEventListener('click', function () { paintDirectory(directory); });
  }

  /* ── Loading ───────────────────────────────────────────────────────────── */

  function busy(msg) {
    var box = $('investors-body');
    if (box) {
      box.innerHTML = '<div class="iv-empty is-loading" aria-busy="true">' +
        esc(msg) + '</div>';
    }
  }

  function open(id) {
    current = id;
    busy('Reading the filings…');
    fetch(API + '/investor?id=' + encodeURIComponent(id))
      .then(function (r) { if (!r.ok) throw new Error('down'); return r.json(); })
      .then(paintPortfolio)
      .catch(function () { fail(function () { open(id); }); });
  }

  /* "Try again" had nothing to press, and the list was marked as loaded
     before it was asked for, so coming back to the tab did not ask again. */
  function fail(again) {
    var box = $('investors-body');
    if (box) {
      // data-nosnippet: not to be quoted by a search engine as the page.
      box.innerHTML = '<div class="iv-empty" data-nosnippet>The engine is unreachable. ' +
        'If it has been idle it takes about thirty seconds to wake. Try again.' +
        (again ? '<div><button type="button" class="iv-back" id="investors-retry" style="margin:12px 0 0">Try again</button></div>' : '') +
        '</div>';
      if (again) $('investors-retry').addEventListener('click', again);
    }
  }

  function load() {
    busy('Loading the investor list…');
    fetch(API + '/investors')
      .then(function (r) { if (!r.ok) throw new Error('down'); return r.json(); })
      .then(function (d) { directory = d; paintDirectory(d); })
      .catch(function () { loaded = false; fail(function () { loaded = true; load(); }); });
  }

  /* Loaded when the tab is first opened, never on page load. */
  function watch() {
    var view = $('view-investors');
    if (!view) return;
    var seen = new MutationObserver(function () {
      if (view.style.display !== 'none' && !loaded) { loaded = true; load(); }
    });
    seen.observe(view, { attributes: true, attributeFilter: ['style'] });
    if (view.style.display !== 'none' && !loaded) { loaded = true; load(); }
  }

  /* Called by the admin panel when a sweep finishes, so the cards fill in
     rather than sitting stale behind a panel that just said it read 2,000
     companies. */
  window.AltahaLedgerDone = function () {
    if (loaded) load();
  };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', watch);
  } else { watch(); }
})();
