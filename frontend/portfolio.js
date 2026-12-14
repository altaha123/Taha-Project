/* ═══════════════════════════════════════════════════════════════════════════
   Altaha Screener — Portfolio Review
   ═══════════════════════════════════════════════════════════════════════════

   Replaces the in-page portfolio code entirely. Four things changed:

   1. CSV parsing is a real parser. The previous one was line.split(','),
      which breaks on the first quoted company name containing a comma —
      i.e. on every actual broker export. This one handles quoted fields,
      escaped quotes, tabs, semicolons, preamble rows above the header, and
      maps broker column names onto ours. Anything it can't place, the user
      maps by hand rather than being told the file is invalid.

   2. Analysis is job-based. Start returns an id, the client polls, progress
      is visible. A fifty-holding book no longer risks dying at a proxy.

   3. The book persists in localStorage under named portfolios. Nothing is
      sent anywhere except the symbols and quantities needed to score them,
      and nothing is stored server-side.

   4. Charts are hand-rolled SVG. No charting library, so the bundle stays
      where it is.
   ═══════════════════════════════════════════════════════════════════════════ */

(function () {
  'use strict';

  var API = (typeof API_BASE !== 'undefined' && API_BASE) || '';
  var MAX_ROWS = 50;
  var STORE_KEY = 'altaha-portfolios';
  /* What is on the screen right now, saved as it is typed.
     STORE_KEY holds portfolios somebody deliberately named and saved. This
     holds the one they are working on, which until now lived only in memory:
     upload a broker file, reload the page, and twenty-one holdings were gone
     with nothing saying so. A list you can see is a list you expect to still
     be there. */
  var DRAFT_KEY = 'altaha-portfolio-draft-v1';
  /* Whether this reader said they hold anything. Asked once, then remembered:
     a question that reappears on every visit stops being a question and starts
     being an obstacle. */
  var FORK_KEY = 'altaha-portfolio-fork-v1';
  var POLICY_KEY = 'altaha-policy';

  function $(id) { return document.getElementById(id); }
  function el(tag, cls, txt) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (txt !== undefined) n.textContent = txt;
    return n;
  }
  function esc(s) {
    return String(s === null || s === undefined ? '' : s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }
  function inr(n) {
    if (n === null || n === undefined || !isFinite(n)) return '\u2014';
    return '\u20B9' + Math.round(n).toLocaleString('en-IN');
  }
  function inrShort(n) {
    if (n === null || n === undefined || !isFinite(n)) return '\u2014';
    var a = Math.abs(n), s = n < 0 ? '\u2212' : '';
    if (a >= 1e7) return s + '\u20B9' + (a / 1e7).toFixed(2) + ' Cr';
    if (a >= 1e5) return s + '\u20B9' + (a / 1e5).toFixed(2) + ' L';
    return s + '\u20B9' + Math.round(a).toLocaleString('en-IN');
  }
  function pct(n, dp) {
    if (n === null || n === undefined || !isFinite(n)) return '\u2014';
    return n.toFixed(dp === undefined ? 1 : dp) + '%';
  }

  /* ── 1. CSV PARSING ─────────────────────────────────────────────────────
     A proper state machine. Handles quoted fields containing the delimiter,
     doubled quotes as escapes, and CRLF inside quotes. Delimiter is sniffed
     from the first non-empty line rather than assumed to be a comma, because
     several brokers export semicolon-separated files and Excel does too in
     locales where the comma is a decimal separator. */

  function sniffDelimiter(text) {
    var line = text.split(/\r?\n/).find(function (l) { return l.trim(); }) || '';
    var counts = { ',': 0, ';': 0, '\t': 0, '|': 0 };
    var inQ = false;
    for (var i = 0; i < line.length; i++) {
      var c = line[i];
      if (c === '"') inQ = !inQ;
      else if (!inQ && counts[c] !== undefined) counts[c]++;
    }
    var best = ',', bestN = 0;
    Object.keys(counts).forEach(function (d) {
      if (counts[d] > bestN) { bestN = counts[d]; best = d; }
    });
    return best;
  }

  function parseCSV(text, delim) {
    delim = delim || sniffDelimiter(text);
    var rows = [], field = '', row = [], inQ = false;

    for (var i = 0; i < text.length; i++) {
      var c = text[i];
      if (inQ) {
        if (c === '"') {
          if (text[i + 1] === '"') { field += '"'; i++; }
          else inQ = false;
        } else field += c;
        continue;
      }
      if (c === '"') { inQ = true; continue; }
      if (c === delim) { row.push(field); field = ''; continue; }
      if (c === '\n') { row.push(field); rows.push(row); row = []; field = ''; continue; }
      if (c === '\r') continue;
      field += c;
    }
    if (field.length || row.length) { row.push(field); rows.push(row); }

    return rows
      .map(function (r) { return r.map(function (f) { return f.trim(); }); })
      .filter(function (r) { return r.some(function (f) { return f !== ''; }); });
  }

  /* Broker column vocabularies. Matching is on a normalised key — lowercase,
     punctuation and spaces stripped — so "Avg. cost", "avg cost" and
     "AvgCost" all collapse to the same thing. */

  var COLUMN_HINTS = {
    symbol: ['symbol', 'instrument', 'tradingsymbol', 'scrip', 'scripname',
             'stockname', 'stock', 'company', 'companyname', 'security',
             'securityname', 'name', 'ticker', 'nsecode', 'bsecode'],
    qty: ['qty', 'quantity', 'shares', 'holdingqty', 'netqty', 'totalqty',
          'quantityavailable', 'freeqty', 'balance', 'units', 'noofshares'],
    // "Avg. Buy Rate" is Dhan's, and it matched nothing here: the file
    // imported, the quantities were right, and the cost basis was silently
    // dropped — which is the whole profit-and-loss column gone, with no error
    // anywhere. Matching is a prefix test, so these stay specific enough not
    // to swallow the "Buy Value" column sitting next to it.
    buy: ['buyprice', 'avgcost', 'averagecost', 'avgprice', 'averageprice',
          'buyavg', 'avgbuyprice', 'averagebuyprice', 'costprice', 'price',
          'purchaseprice', 'rate', 'avgtradedprice',
          'avgbuyrate', 'averagebuyrate', 'buyrate', 'avgrate', 'averagerate',
          'netavgprice', 'avgnetprice', 'avgtradeprice', 'holdingavgprice'],
    date: ['buydate', 'purchasedate', 'date', 'tradedate', 'transactiondate',
           'dateofpurchase']
  };

  function normKey(s) {
    return String(s || '').toLowerCase().replace(/[^a-z0-9]/g, '');
  }

  function matchColumn(header, kind) {
    var k = normKey(header);
    if (!k) return false;
    var hints = COLUMN_HINTS[kind];
    if (hints.indexOf(k) !== -1) return true;
    return hints.some(function (h) { return k === h || k.indexOf(h) === 0; });
  }

  /* Find the header row. Broker exports frequently carry two or three lines
     of account metadata before it, so scan the first fifteen rows for the one
     that looks most like a header — that is, the one where the most cells
     match a known column name. */

  function findHeader(rows) {
    var best = { index: -1, score: 0, map: null };
    var limit = Math.min(15, rows.length);

    for (var i = 0; i < limit; i++) {
      var cells = rows[i], map = {}, score = 0;
      for (var c = 0; c < cells.length; c++) {
        ['symbol', 'qty', 'buy', 'date'].forEach(function (kind) {
          if (map[kind] === undefined && matchColumn(cells[c], kind)) {
            map[kind] = c; score++;
          }
        });
      }
      if (map.symbol !== undefined && map.qty !== undefined && score > best.score) {
        best = { index: i, score: score, map: map };
      }
    }
    return best.index === -1 ? null : best;
  }

  function cleanNumber(raw) {
    if (raw === null || raw === undefined) return null;
    var s = String(raw).replace(/[\u20B9$,\s]/g, '').replace(/[()]/g, '');
    if (s === '' || s === '-' || s === '\u2014') return null;
    var n = Number(s);
    return isFinite(n) ? n : null;
  }

  function cleanSymbol(raw) {
    return String(raw || '').trim().toUpperCase()
      .replace(/\.(NS|BO)$/i, '')
      .replace(/[^A-Z0-9&\-]/g, '');
  }

  /* A buy date is a calendar day, so it is worked out by arithmetic and never
     through Date: read at local midnight and written back in UTC, "05-Jan-2024"
     became the 4th in India. India writes day, month, year, so that is the
     order unless it is impossible (12/31/2024 has no month 31, so it is
     31 December). A date that cannot exist is no date. */
  var MONTHS = { jan: 1, feb: 2, mar: 3, apr: 4, may: 5, jun: 6, jul: 7, aug: 8, sep: 9, oct: 10, nov: 11, dec: 12 };

  function ymd(y, m, d) {
    y = +y; m = +m; d = +d;
    if (y < 100) y += 2000;
    if (!(y >= 1900 && y <= 2100) || !(m >= 1 && m <= 12) || !(d >= 1)) return null;
    var leap = (y % 4 === 0 && y % 100 !== 0) || y % 400 === 0;
    if (d > [31, leap ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1]) return null;
    return y + '-' + ('0' + m).slice(-2) + '-' + ('0' + d).slice(-2);
  }

  function cleanDate(raw) {
    if (!raw) return null;
    var s = String(raw).trim();
    var m = s.match(/^(\d{4})[-\/.](\d{1,2})[-\/.](\d{1,2})(?!\d)/);
    if (m) return ymd(m[1], m[2], m[3]);
    var time = '(?:[ T]+\\d{1,2}:\\d{2}.*)?$';
    m = s.match(new RegExp('^(\\d{1,2})[-\\/. ](\\d{1,2}|[A-Za-z]{3,9})[-\\/. ,]+(\\d{4}|\\d{2})' + time));
    if (m) {
      if (isNaN(+m[2])) return ymd(m[3], MONTHS[m[2].slice(0, 3).toLowerCase()], m[1]);
      // Month first only where day first cannot be: 12/31 yes, 12/11 never.
      if (+m[2] > 12 && +m[1] <= 12) return ymd(m[3], m[1], m[2]);
      return ymd(m[3], m[2], m[1]);
    }
    m = s.match(new RegExp('^([A-Za-z]{3,9})[-\\/. ]+(\\d{1,2})[-\\/. ,]+(\\d{4})' + time));
    if (m) return ymd(m[3], MONTHS[m[1].slice(0, 3).toLowerCase()], m[2]);
    return null;
  }

  /* Broker files end with a totals line — Dhan's reads
     "Investment,1060205.80,Current Value,..." — and a totals line has a
     number in the quantity column, so it imports as a holding of ten lakh
     shares of a company called INVESTMENT. Matched whole, never as a prefix,
     so a real company is never dropped for starting with one of these. */
  var SUMMARY_ROW = /^(investment|total|grand\s+total|net\s+total|sub\s*total|summary|overall|opening\s+balance|closing\s+balance)$/i;

  function rowsFromMap(rows, headerIndex, map) {
    var out = [];
    for (var i = headerIndex + 1; i < rows.length; i++) {
      var cells = rows[i];
      var raw = String(cells[map.symbol] === undefined ? '' : cells[map.symbol]).trim();
      var sym = cleanSymbol(raw);
      var qty = cleanNumber(cells[map.qty]);
      if (!raw || SUMMARY_ROW.test(raw) || qty === null || qty <= 0) continue;
      out.push({
        // raw is what the broker wrote. Dhan writes "Himadri Speciality
        // Chemical"; Zerodha writes HSCL. Which one this is gets decided in
        // the resolver below, so the parser does not have to guess.
        symbol: sym,
        raw: raw,
        qty: qty,
        buy: map.buy !== undefined ? cleanNumber(cells[map.buy]) : null,
        date: map.date !== undefined ? cleanDate(cells[map.date]) : null
      });
    }
    return out;
  }

  /* ── 1b. NAMES INTO SYMBOLS ─────────────────────────────────────────────
     Half the brokers export a ticker and half export a company name. Dhan
     exports "Himadri Speciality Chemical"; everything downstream of here —
     scoring, filings, the daily email — is keyed on HSCL. Stripped of its
     punctuation that name became HIMADRISPECIALITYCHEMICAL, which matches no
     stock on any exchange, so a Dhan file imported twenty-one holdings and
     scored none of them.

     /universe already ships symbol and company name for every NSE equity, and
     shell.js already caches it for the search box. This reads that same cache
     rather than fetching a second copy of 2,300 rows into the same browser.

     THE FILE NEVER LEAVES THE BROWSER. A broker statement carries the client
     code, the mobile number and the email address in its first five lines.
     Matching happens here, against a list already on this machine, and only
     the symbols and quantities are ever sent anywhere. */

  var UNI_KEY = 'altaha-universe-v4';        // shared with shell.js, same shape (see its note)
  var NAME_NOISE = /\b(limited|ltd|private|pvt|company|co|corporation|corp|inc|plc|the)\b/g;

  function normName(str) {
    return String(str || '').toLowerCase()
      .replace(/&/g, ' and ')                // "Transformers & Rectifiers" is
      .replace(/[^a-z0-9]+/g, ' ')           // "Transformers And Rectifiers"
      .replace(NAME_NOISE, ' ')              // on the exchange
      .replace(/\s+/g, ' ').trim();
  }

  function indexUniverse(rows) {
    var bySymbol = {}, byName = {}, list = [];
    (rows || []).forEach(function (r) {
      var sym = String((r && (r.s || r.symbol)) || '').trim().toUpperCase();
      if (!sym) return;
      bySymbol[sym] = true;
      var n = normName(r.n || r.name);
      if (!n) return;
      (byName[n] = byName[n] || []).push(sym);
      list.push({ n: n, s: sym });
    });
    return { bySymbol: bySymbol, byName: byName, list: list };
  }

  /* A symbol if the exchange knows it as one, otherwise a name. Checking the
     symbol first matters: PRAVEG is both a valid ticker and the whole of that
     company's name, and the ticker is the answer that cannot be wrong. */
  function resolveOne(raw, idx) {
    var sym = cleanSymbol(raw);
    if (sym && idx.bySymbol[sym]) return { symbol: sym, candidates: [] };

    var key = normName(raw);
    if (!key) return { symbol: null, candidates: [] };

    var exact = idx.byName[key];
    if (exact && exact.length === 1) return { symbol: exact[0], candidates: [] };
    if (exact && exact.length > 1) return { symbol: null, candidates: exact.slice(0, 6) };

    // "Transformers And Rectifiers" against "Transformers And Rectifiers
    // (India)" — the broker drops the bracketed part, so a unique name
    // starting with theirs is the answer.
    var starts = idx.list.filter(function (r) { return r.n.indexOf(key + ' ') === 0; });
    if (starts.length === 1) return { symbol: starts[0].s, candidates: [] };
    if (starts.length > 1) {
      return { symbol: null, candidates: starts.slice(0, 6).map(function (r) { return r.s; }) };
    }

    // Nothing clean. Offer the closest few rather than a blank refusal.
    var want = key.split(' ');
    var scored = [];
    idx.list.forEach(function (r) {
      var have = r.n.split(' '), hit = 0;
      want.forEach(function (w) { if (have.indexOf(w) !== -1) hit++; });
      if (!hit) return;
      var score = hit / Math.max(want.length, have.length);
      if (score >= 0.5) scored.push({ s: r.s, score: score });
    });
    scored.sort(function (a, b) { return b.score - a.score; });
    return { symbol: null, candidates: scored.slice(0, 5).map(function (r) { return r.s; }) };
  }

  function resolveRows(parsed, idx) {
    var rows = [], unresolved = [];
    parsed.forEach(function (p) {
      var hit = resolveOne(p.raw || p.symbol, idx);
      if (hit.symbol) {
        rows.push({ symbol: hit.symbol, raw: p.raw, qty: p.qty, buy: p.buy, date: p.date });
      } else {
        unresolved.push({ row: p, candidates: hit.candidates });
      }
    });
    return { rows: rows, unresolved: unresolved };
  }

  function loadUniverse() {
    try {
      var cached = JSON.parse(localStorage.getItem(UNI_KEY) || 'null');
      if (cached && cached.rows && cached.rows.length &&
          cached.day === new Date().toISOString().slice(0, 10)) {
        return Promise.resolve(cached.rows);
      }
    } catch (e) {}
    return fetchJSON(API + '/universe?v=4', {}, 15000)
      .then(function (d) {
        var rows = (d && d.rows) || [];
        if (rows.length && d.v >= 4) {       // an older server's list is not saved (shell.js note)
          try {
            localStorage.setItem(UNI_KEY, JSON.stringify({
              day: new Date().toISOString().slice(0, 10), rows: rows
            }));
          } catch (e) {}
        }
        return rows;
      })
      .catch(function () { return []; });
  }

  /* Safe JSON fetch with AbortController timeout (works on every browser
     including older Safari where AbortSignal.timeout throws) and clean error
     messages when Render returns a 502/503 HTML cold-start page. */
  function fetchJSON(url, opts, timeoutMs) {
    opts = Object.assign({}, opts || {});
    var ctl = null, timer = null;
    if (typeof AbortController !== 'undefined' && timeoutMs) {
      ctl = new AbortController();
      opts.signal = ctl.signal;
      timer = setTimeout(function () { try { ctl.abort(); } catch (e) {} }, timeoutMs);
    }
    return fetch(url, opts).then(function (res) {
      if (timer) clearTimeout(timer);
      return res.text().then(function (txt) {
        var d = null;
        try { d = txt ? JSON.parse(txt) : {}; } catch (e) { d = null; }
        if (!res.ok) {
          var msg = (d && d.detail) ? String(d.detail)
            : (res.status >= 502 && res.status <= 504)
              ? 'Altaha engine is waking up. Retrying in a moment'
              : 'Server returned HTTP ' + res.status;
          var err = new Error(msg);
          err.status = res.status;
          throw err;
        }
        if (d === null) {
          var perr = new Error('Altaha engine is waking up. Please retry in a few seconds');
          perr.status = 502;
          throw perr;
        }
        return d;
      });
    }, function (e) {
      if (timer) clearTimeout(timer);
      if (e && e.name === 'AbortError') {
        var te = new Error('The request timed out while the engine was busy');
        te.status = 408;
        throw te;
      }
      throw e;
    });
  }

  /* ── 2. STATE ───────────────────────────────────────────────────────────── */

  var state = {
    rows: [],
    report: null,
    pollTimer: null,
    jobId: null,
    pendingCSV: null,
    activeName: null, revision: -1, request: 0, snapshotKey: null, pollErrors: 0
  };

  function readStore() {
    try { return JSON.parse(localStorage.getItem(STORE_KEY) || '{}'); }
    catch (e) { return {}; }
  }
  function writeStore(obj) {
    try { localStorage.setItem(STORE_KEY, JSON.stringify(obj)); return true; }
    catch (e) { return false; }
  }
  function readPolicy() {
    var p = null;
    try { p = JSON.parse(localStorage.getItem(POLICY_KEY) || 'null'); }
    catch (e) { return null; }
    // 45 was the form's default floor before the review moved to one scale
    // (backend/score_bands.py), where weak starts below 40. A stored 45 is
    // that untouched default, so it moves with the scale once.
    if (p && p.min_composite === 45 && !p.scale) { p.min_composite = 40; p.scale = 1; writePolicy(p); }
    return p;
  }
  function writePolicy(p) {
    try { localStorage.setItem(POLICY_KEY, JSON.stringify(p)); } catch (e) {}
  }

  /* The rulebook is no longer a form the user fills in before getting value.
     The backend applies sensible guardrails silently; this stays only so a
     future settings drawer has somewhere to write to. */
  function currentPolicy() {
    var saved = readPolicy();
    var out = saved || {};
    document.querySelectorAll('[data-pf-policy]').forEach(function(input) {
      var value = Number(input.value);
      if (input.value !== '' && Number.isFinite(value)) out[input.dataset.pfPolicy] = value;
    });
    writePolicy(out);
    return out;
  }

  /* ── 3. HOLDINGS EDITOR ─────────────────────────────────────────────────── */

  function addRow(data) {
    data = data || {};
    if (state.rows.length >= MAX_ROWS) {
      note('Limit is ' + MAX_ROWS + ' holdings per analysis.', 'warn');
      return;
    }
    state.rows.push({
      symbol: data.symbol || '', qty: data.qty || '',
      buy: data.buy === undefined ? '' : (data.buy === null ? '' : data.buy),
      date: data.date || ''
    });
    renderRows();
    return true;
  }

  function saveDraft() {
    var rows = state.rows.filter(function (r) { return r.symbol; });
    try {
      if (rows.length) localStorage.setItem(DRAFT_KEY, JSON.stringify({ rows: rows }));
      else localStorage.removeItem(DRAFT_KEY);
    } catch (e) { /* a full or blocked store is not worth an error here */ }
    queueAccountSave();
  }

  function readDraft() {
    try {
      var d = JSON.parse(localStorage.getItem(DRAFT_KEY) || 'null');
      if (!d || !Array.isArray(d.rows)) return [];
      return d.rows.filter(function (r) { return r && r.symbol; }).slice(0, MAX_ROWS);
    } catch (e) { return []; }
  }

  var draftWired = false;

  /* ── 3a. THE HOLDINGS LEDGER ─────────────────────────────────────────────
     Readers said this editor was unattractive and took too much room: every
     holding was a block of four labelled form boxes, so twenty-one stocks ran
     to 2,300px on a laptop and 6,000px on a phone, and none of it said how the
     portfolio was doing. Now each holding is one line of a ledger — a coloured
     badge, the symbol with the company's name under it, quantity and average
     cost typed in place, then today's price, value, profit and a 30-session
     line — under one header instead of labels repeated on every row. Above it,
     a board: what the holdings are worth now, what they cost, the profit, the
     day's move and an allocation strip in the badges' colours.

     The inputs are still real inputs (.pf_sym, .pf_qty, .pf_buy, .pf_date) and
     the model is still state.rows, so saving, importing and analysing are
     untouched. Prices come from /watchlist/quotes, the endpoint the watchlists
     use (delayed, cached server-side). A price that has not arrived shows a
     dash and the board says so; nothing is estimated. Nothing here is a call:
     it is arithmetic on what the reader typed and the last traded price. */

  var LIVE = { q: {}, names: null, uniRows: [], uniIndex: null, inflight: {}, at: 0, timer: null, tick: null, sort: '' };
  var SORT_KEY = 'altaha-pf-sort-v1';
  try { LIVE.sort = localStorage.getItem(SORT_KEY) || ''; } catch (e) {}

  /* The colour of a holding in the allocation strip, its legend and the
     hairline under its row: the six chart tokens in order, by size, so the
     largest is always the first series colour and no two neighbours in the
     strip share one. A holding with no weight yet has none. */
  function tones(F) {
    var map = {};
    F.rows.filter(function (f) { return f.weight; })
      .sort(function (a, b) { return b.weight - a.weight; })
      .forEach(function (f, i) { map[f.r.symbol] = 'var(--chart-' + (i % 6 + 1) + ')'; });
    return function (sym) { return map[sym] || ''; };
  }
  /* The company's mark over its initials. The same image host the Wealth desk
     uses (wealth.js), keyed by NSE symbol, so a small company with no website
     on file still has one. Asked for once per symbol, and only for a symbol
     that is real (it has a quote or is in the exchange's list), not for each
     half-typed one. The initials stay underneath: they are what shows until
     the mark has loaded, and for good if the host has none (it answers 403).
     A board repaints on every tick, so a tile already showing this symbol's
     mark is left alone. */
  var LOGO_HOST = 'https://images.dhan.co/symbol/';
  function paintAv(av, sym, known) {
    sym = sym || '';
    if (av.dataset.sym !== sym) {
      av.dataset.sym = sym;
      av.dataset.mark = '';
      av.textContent = sym ? sym.replace(/[^A-Z0-9]/g, '').slice(0, 2) : '+';
      av.classList.toggle('empty', !sym);
      av.classList.remove('has-img');
    }
    if (!sym || !known || av.dataset.mark === sym) return;
    av.dataset.mark = sym;
    var img = new Image();
    img.alt = '';
    img.decoding = 'async';
    img.referrerPolicy = 'no-referrer';
    img.onload = function () {
      if (img.naturalWidth < 24 || av.dataset.sym !== sym || !av.isConnected) return;
      av.appendChild(img);
      av.classList.add('has-img');
    };
    img.src = LOGO_HOST + encodeURIComponent(sym) + '.png';
  }
  function num(v) { var n = Number(v); return v !== '' && v !== null && v !== undefined && isFinite(n) ? n : null; }
  function px(n) {
    if (n === null || !isFinite(n)) return '—';
    return '₹' + n.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }
  function signed(n, f) {
    if (n === null || !isFinite(n)) return '—';
    return (n > 0 ? '+' : n < 0 ? '−' : '') + f(Math.abs(n));
  }
  function upDn(n) { return n === null || !isFinite(n) || n === 0 ? '' : n > 0 ? ' up' : ' dn'; }
  function still() {
    try {
      return document.documentElement.dataset.motion === 'off' ||
        window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    } catch (e) { return false; }
  }

  var SYM_ALIASES = {
    'L&T': 'LT', 'LARSEN': 'LT', 'ZOMATO': 'ETERNAL', 'HDFC': 'HDFCBANK',
    'SBI': 'SBIN', 'STATE BANK': 'SBIN', 'BAJAJ FINANCE': 'BAJFINANCE',
    'RELIANCE': 'RELIANCE', 'TATA MOTORS': 'TATAMOTORS', 'TATA STEEL': 'TATASTEEL',
    'ICICI': 'ICICIBANK', 'KOTAK': 'KOTAKBANK', 'AXIS': 'AXISBANK',
    'INFOSYS': 'INFY', 'HINDUSTAN UNILEVER': 'HINDUNILVR', 'HUL': 'HINDUNILVR',
    'SUN PHARMA': 'SUNPHARMA', 'MARUTI': 'MARUTI', 'MAHINDRA': 'M&M',
    'BHARTI': 'BHARTIARTL', 'AIRTEL': 'BHARTIARTL', 'DMART': 'DMART'
  };

  function loadNames() {
    if (LIVE.names) return;
    LIVE.names = {};
    loadUniverse().then(function (rows) {
      LIVE.uniRows = (rows || []).filter(function (r) { return r && r.s; });
      LIVE.uniIndex = indexUniverse(LIVE.uniRows);
      var list = document.getElementById('pf_symlist');
      if (!list) {
        list = el('datalist');
        list.id = 'pf_symlist';
        document.body.appendChild(list);
      }
      var html = [];
      LIVE.uniRows.forEach(function (r) {
        LIVE.names[r.s] = r.n || '';
        html.push('<option value="' + esc(r.s) + '">' + esc(r.n || '') + '</option>');
      });
      list.innerHTML = html.join('');
      paintBoard();
    });
  }

  /* Custom fast autocomplete popover on .pf_sym so typing a company name like
     "Bajaj Finance" or "Larsen" finds BAJFINANCE / LT cleanly instead of
     mangling it into an invalid symbol on blur. */
  var AC = { box: null, input: null, pick: null, items: [], idx: -1 };
  function closeAC() {
    if (AC.box) { AC.box.hidden = true; AC.box.innerHTML = ''; }
    AC.input = null; AC.pick = null; AC.items = []; AC.idx = -1;
  }
  function searchUniverse(raw) {
    var q = String(raw || '').trim();
    if (!q || !LIVE.uniRows.length) return [];
    var up = q.toUpperCase();
    var low = q.toLowerCase();
    var alias = SYM_ALIASES[up];
    var exact = [], starts = [], contains = [], seen = {};
    function push(arr, r) {
      if (seen[r.s]) return;
      seen[r.s] = 1;
      arr.push(r);
    }
    if (alias && LIVE.names && Object.prototype.hasOwnProperty.call(LIVE.names, alias)) {
      push(exact, { s: alias, n: LIVE.names[alias] || '' });
    }
    for (var i = 0; i < LIVE.uniRows.length; i++) {
      var r = LIVE.uniRows[i];
      var s = r.s, n = (r.n || '').toLowerCase();
      if (s === up) push(exact, r);
      else if (s.indexOf(up) === 0) push(starts, r);
      else if (n.indexOf(low) === 0 || n.indexOf(' ' + low) !== -1) push(starts, r);
      else if (s.indexOf(up) !== -1 || n.indexOf(low) !== -1) push(contains, r);
      if (exact.length + starts.length >= 24) break;
    }
    return exact.concat(starts, contains).slice(0, 8);
  }
  function openAC(input, onPick) {
    if (typeof document === 'undefined' || !document.body) return;
    var items = searchUniverse(input.value);
    if (!items.length || (items.length === 1 && items[0].s === cleanSymbol(input.value))) {
      closeAC(); return;
    }
    if (!AC.box) {
      AC.box = el('div', 'pf-ac');
      AC.box.setAttribute('role', 'listbox');
      AC.box.hidden = true;
      AC.box.addEventListener('mousedown', function (ev) {
        var btn = ev.target.closest && ev.target.closest('[data-ac-sym]');
        if (!btn) return;
        ev.preventDefault();
        var fn = AC.pick, s = btn.getAttribute('data-ac-sym');
        closeAC();
        if (fn) fn(s);
      });
      document.body.appendChild(AC.box);
    }
    AC.input = input; AC.pick = onPick; AC.items = items; AC.idx = 0;
    AC.box.innerHTML = items.map(function (r, i) {
      return '<button type="button" class="pf-ac-it' + (i === 0 ? ' on' : '') + '" role="option" data-ac-sym="' + esc(r.s) + '">' +
        '<b>' + esc(r.s) + '</b><span>' + esc(r.n || '') + '</span></button>';
    }).join('');
    var rect = input.getBoundingClientRect();
    AC.box.style.left = Math.max(8, Math.min(rect.left + window.scrollX, window.innerWidth - 290)) + 'px';
    AC.box.style.top = (rect.bottom + window.scrollY + 4) + 'px';
    AC.box.style.minWidth = Math.max(240, rect.width) + 'px';
    AC.box.hidden = false;
  }
  function moveAC(delta) {
    if (!AC.box || AC.box.hidden || !AC.items.length) return false;
    AC.idx = (AC.idx + delta + AC.items.length) % AC.items.length;
    AC.box.querySelectorAll('.pf-ac-it').forEach(function (n, i) {
      n.classList.toggle('on', i === AC.idx);
    });
    return true;
  }

  /* Prices for every symbol on screen that has none yet, or whose price is
     older than two minutes. The server fetches at most a few new names per
     call and names the rest as pending; those are asked for again shortly. */
  function loadQuotes(force, tries) {
    var now = Date.now();
    var stale = force || now - LIVE.at > 120000;
    var want = [];
    state.rows.forEach(function (r) {
      var s = r.symbol;
      if (!s || s.length < 2 || LIVE.inflight[s] || want.indexOf(s) > -1) return;
      if (stale || !LIVE.q[s]) want.push(s);
    });
    if (!want.length) return;
    if (stale) LIVE.at = now;
    var chunks = [];
    for (var i = 0; i < want.length; i += 50) chunks.push(want.slice(i, i + 50));
    chunks.forEach(function (chunk) {
      chunk.forEach(function (s) { LIVE.inflight[s] = 1; });
      var ctl = null, timer = null;
      try { ctl = new AbortController(); timer = setTimeout(function () { ctl.abort(); }, 45000); } catch (e) {}
      fetch(API + '/watchlist/quotes?symbols=' + encodeURIComponent(chunk.join(',')), ctl ? { signal: ctl.signal } : {})
        .then(function (r) { return r.ok ? r.json() : null; })
        .catch(function () { return null; })
        .then(function (d) {
          if (timer) clearTimeout(timer);
          chunk.forEach(function (s) { delete LIVE.inflight[s]; });
          if (!d) return;
          (d.rows || []).forEach(function (q) {
            if (q && q.symbol && isFinite(q.ltp)) LIVE.q[q.symbol] = q;
          });
          paintBoard();
          if ((d.pending || []).length && (tries || 0) < 6) {
            setTimeout(function () { loadQuotes(false, (tries || 0) + 1); }, 1500);
          }
        });
    });
  }

  /* Where the prices on screen came from. One source: its name. More than
     one: the commonest, then how many rows came from each of the others. It
     used to be the first row's source alone, so "Dhan (live)" could sit over
     rows priced from an old scan. */
  function sourceLine(sources) {
    var count = {}, order = [];
    (sources || []).forEach(function (s) {
      s = s || 'delayed';
      if (!count[s]) { count[s] = 0; order.push(s); }
      count[s]++;
    });
    if (!order.length) return 'delayed';
    order.sort(function (a, b) { return count[b] - count[a]; });
    return order.map(function (s, i) {
      return i ? count[s] + ' from ' + (/scan/i.test(s) ? 'the last scan' : s) : s;
    }).join(' · ');
  }

  var quoteSoon = null;
  function quotesSoon() {
    clearTimeout(quoteSoon);
    quoteSoon = setTimeout(function () { loadQuotes(false); }, 700);
  }

  /* While the review is on screen and the tab is visible, prices refresh
     every two minutes. Nothing runs for a reader who is elsewhere. */
  function startTicker() {
    if (LIVE.tick) return;
    LIVE.tick = setInterval(function () {
      var v = $('view-portfolio');
      if (document.visibilityState !== 'visible' || !v || v.offsetParent === null) return;
      loadQuotes(true);
    }, 120000);
  }

  function spark(vals, up) {
    vals = (vals || []).filter(function (v) { return isFinite(v); });
    if (vals.length < 2) return '';
    var mn = Math.min.apply(null, vals), mx = Math.max.apply(null, vals), rg = (mx - mn) || 1;
    var pts = vals.map(function (v, i) {
      return (i / (vals.length - 1) * 96).toFixed(1) + ',' + (2 + (1 - (v - mn) / rg) * 24).toFixed(1);
    }).join(' ');
    return '<svg viewBox="0 0 96 28" preserveAspectRatio="none" class="pf-spark' + (up ? ' up' : ' dn') +
      '" aria-hidden="true"><polyline points="' + pts + '"/></svg>';
  }

  /* Today's date on the exchange's calendar, YYYY-MM-DD, whatever the
     reader's own time zone. */
  function istToday(now) {
    var t = (now === undefined ? Date.now() : +now) + 330 * 60000;
    return new Date(t).toISOString().slice(0, 10);
  }

  /* The price a holding's day is measured from. Normally yesterday's close.
     A holding bought today never saw yesterday's close: the move from there
     to the buy price happened before the reader owned it, so the day starts
     at what they paid — as every broker counts it. */
  function dayOpenPrice(prevClose, buy, date, today) {
    if (date && buy !== null && buy > 0 && String(date).slice(0, 10) >= today) return buy;
    return isFinite(prevClose) && prevClose > 0 ? prevClose : null;
  }

  /* One pass over the model: every row's figures, and the totals. */
  function figures() {
    var today = istToday();
    var out = { rows: [], value: 0, cost: 0, costed: 0, valuedCost: 0, day: 0, dayBase: 0,
                priced: 0, named: 0, up: 0, dn: 0 };
    state.rows.forEach(function (r) {
      var q = r.symbol ? LIVE.q[r.symbol] : null;
      var qty = num(r.qty), buy = num(r.buy);
      var f = { r: r, q: q, qty: qty, buy: buy, ltp: q ? q.ltp : null, value: null, cost: null, pl: null, plPct: null, day: null };
      if (r.symbol && qty > 0) {
        out.named++;
        if (buy !== null && buy > 0) { f.cost = qty * buy; out.cost += f.cost; }
        if (q && isFinite(q.ltp)) {
          out.priced++;
          f.value = qty * q.ltp;
          out.value += f.value;
          var open = dayOpenPrice(q.prev_close, buy, r.date, today);
          if (open !== null) {
            f.day = qty * (q.ltp - open);
            out.day += f.day;
            out.dayBase += qty * open;
          }
          if (f.cost !== null) {
            f.pl = f.value - f.cost;
            f.plPct = 100 * f.pl / f.cost;
            out.costed += f.value;
            out.valuedCost += f.cost;
            if (f.pl > 0) out.up++; else if (f.pl < 0) out.dn++;
          }
        }
      }
      out.rows.push(f);
    });
    out.weightBase = out.value > 0 ? out.value : out.cost;
    out.rows.forEach(function (f) {
      var w = out.value > 0 ? f.value : f.cost;
      f.weight = w && out.weightBase ? 100 * w / out.weightBase : null;
    });
    return out;
  }

  function paintBoard() {
    var F = figures();
    var host = $('pf_rows');
    if (!host) return;
    var tone = tones(F);

    // Two small honours, only once there is a list to rank: the largest
    // holding and the best return. They describe the past; neither is a call.
    var big = null, best = null;
    if (F.named >= 3) {
      F.rows.forEach(function (f) {
        if (f.weight !== null && (!big || f.weight > big.weight)) big = f;
        if (f.plPct !== null && f.plPct > 0 && (!best || f.plPct > best.plPct)) best = f;
      });
    }

    F.rows.forEach(function (f, i) {
      var row = host.children[i];
      if (!row) return;
      var sym = f.r.symbol;
      var av = row.querySelector('.pf-av');
      if (av) paintAv(av, sym, !!f.q || !!(sym && LIVE.names && Object.prototype.hasOwnProperty.call(LIVE.names, sym)));
      var name = row.querySelector('.pf-name');
      if (name) {
        var nm = sym && LIVE.names ? (LIVE.names[sym] || '') : '';
        var tags = '';
        if (big && f === big) tags += '<i class="pf-tag">Biggest</i>';
        if (best && f === best) tags += '<i class="pf-tag gold">Top gainer</i>';
        name.innerHTML = tags + '<span>' + esc(nm || (sym ? '' : 'Type a symbol, e.g. RELIANCE')) + '</span>';
      }
      var price = row.querySelector('.pf-price');
      if (price) {
        if (f.q) {
          price.innerHTML = '<b>' + px(f.ltp) + '</b><small class="' + upDn(f.q.change_pct).trim() + '">' +
            signed(f.q.change_pct, function (v) { return v.toFixed(2) + '%'; }) + ' today</small>';
        } else {
          price.innerHTML = sym ? '<b class="pf-wait">—</b><small>' + (LIVE.inflight[sym] ? 'fetching' : 'no price yet') + '</small>' : '';
        }
      }
      var val = row.querySelector('.pf-val');
      if (val) {
        if (f.value !== null) {
          val.innerHTML = '<b>' + inr(f.value) + '</b>' + (f.pl !== null
            ? '<small class="pf-pl' + upDn(f.pl) + '">' + signed(f.pl, inr) + '<span class="pf-sep"> ·</span> ' + signed(f.plPct, function (v) { return v.toFixed(1) + '%'; }) + '</small>'
            : '<small>add avg cost for P&amp;L</small>');
        } else if (f.cost !== null) {
          val.innerHTML = '<b>' + inr(f.cost) + '</b><small>invested</small>';
        } else {
          val.innerHTML = '';
        }
      }
      /* Profit and loss in a column of its own on a wide screen, so neither
         it nor the value is cut short; a narrow one keeps it under the value. */
      var plc = row.querySelector('.pf-plc');
      if (plc) {
        plc.innerHTML = f.pl !== null
          ? '<b class="' + upDn(f.pl).trim() + '">' + signed(f.pl, inr) + '</b><small class="' + upDn(f.pl).trim() + '">' +
            signed(f.plPct, function (v) { return v.toFixed(1) + '%'; }) + '</small>'
          : (f.value !== null ? '<b class="pf-wait">—</b><small>add avg cost</small>' : '');
      }
      var tr = row.querySelector('.pf-trend');
      if (tr) tr.innerHTML = f.q ? spark(f.q.spark, (f.q.spark || []).length < 2 || f.q.spark[f.q.spark.length - 1] >= f.q.spark[0]) : '';
      var bar = row.querySelector('.pf-wbar');
      if (bar) {
        bar.style.width = f.weight !== null ? Math.max(1, Math.min(100, f.weight)).toFixed(1) + '%' : '0';
        bar.style.background = sym ? tone(sym) : '';
        row.title = f.weight !== null ? sym + ': ' + f.weight.toFixed(1) + '% of the portfolio' : '';
      }
      row.classList.toggle('has-date', !!f.r.date);
    });

    paintSummary(F, tone);

    var count = $('pf_count');
    if (count) {
      count.textContent = F.named
        ? F.named + (F.named === 1 ? ' stock' : ' stocks') + ' · max ' + MAX_ROWS
        : 'Add up to ' + MAX_ROWS + ' stocks';
    }
  }

  var boardAnimated = false;

  function paintSummary(F, tone) {
    var host = $('pf_board');
    if (!host) return;
    if (!F.named) { host.innerHTML = ''; host.hidden = true; boardAnimated = false; return; }
    var firstShow = !boardAnimated || host.hidden;
    host.hidden = false;
    if (firstShow) {
      boardAnimated = true;
      host.classList.add('is-entering');
      clearTimeout(host._animTimer);
      host._animTimer = setTimeout(function () { host.classList.remove('is-entering'); }, 750);
    }
    var pl = F.valuedCost ? F.costed - F.valuedCost : null;
    var plPct = F.valuedCost ? 100 * pl / F.valuedCost : null;
    var dayPct = F.dayBase ? 100 * F.day / F.dayBase : null;
    var shown = F.value > 0;
    var segs = F.rows.filter(function (f) { return f.weight; })
      .sort(function (a, b) { return b.weight - a.weight; });
    var strip = segs.map(function (f) {
      return '<i data-pfsym="' + esc(f.r.symbol) + '" style="width:' + f.weight.toFixed(2) + '%;background:' + tone(f.r.symbol) + '" title="' +
        esc(f.r.symbol + ' ' + f.weight.toFixed(1) + '% — click to jump to row') + '"></i>';
    }).join('');
    var legend = segs.slice(0, 6).map(function (f) {
      return '<button type="button" class="pf-leg-chip" data-pfsym="' + esc(f.r.symbol) + '"><i style="background:' + tone(f.r.symbol) + '"></i>' + esc(f.r.symbol) + ' <b>' + f.weight.toFixed(1) + '%</b></button>';
    }).join('') + (segs.length > 6 ? '<span class="pf-more">+' + (segs.length - 6) + ' more</span>' : '');
    var sorts = [['', 'As entered'], ['value', 'Biggest'], ['gain', 'Best return'], ['az', 'A-Z']];

    var wlTotal = F.up + F.dn;
    var winPct = wlTotal ? Math.round(100 * F.up / wlTotal) : 0;
    var wlBar = wlTotal
      ? '<div class="pf-wl-bar" aria-hidden="true"><i class="up" style="width:' + winPct + '%"></i><i class="dn" style="width:' + (100 - winPct) + '%"></i></div>'
      : '';

    var plTone = pl === null ? '' : (pl >= 0 ? ' is-up' : ' is-dn');
    var dayTone = !F.dayBase ? '' : (F.day >= 0 ? ' is-up' : ' is-dn');

    // Live spotlight chips (Top Gainer, Biggest Drag, Live MRI Grade Jump)
    var topGain = null, topDrag = null;
    F.rows.forEach(function (f) {
      if (f.plPct !== null && f.plPct > 0 && (!topGain || f.plPct > topGain.plPct)) topGain = f;
      if (f.plPct !== null && f.plPct < 0 && (!topDrag || f.plPct < topDrag.plPct)) topDrag = f;
    });
    var spots = [];
    if (topGain) {
      spots.push('<button type="button" class="pf-spot up" data-pfsym="' + esc(topGain.r.symbol) + '"><span>Top gainer</span><b>' +
        esc(topGain.r.symbol) + ' +' + topGain.plPct.toFixed(1) + '%</b></button>');
    }
    if (topDrag) {
      spots.push('<button type="button" class="pf-spot dn" data-pfsym="' + esc(topDrag.r.symbol) + '"><span>Biggest drag</span><b>' +
        esc(topDrag.r.symbol) + ' ' + topDrag.plPct.toFixed(1) + '%</b></button>');
    }
    if (segs.length >= 2) {
      spots.push('<button type="button" class="pf-spot" data-pfsym="' + esc(segs[0].r.symbol) + '"><span>Top weight</span><b>' +
        esc(segs[0].r.symbol) + ' ' + segs[0].weight.toFixed(1) + '%</b></button>');
    }
    var xr = state.report && state.report.xray;
    if (xr && xr.available && xr.mri_grade) {
      spots.push('<button type="button" class="pf-spot mri" data-pfjump="xray"><span>Live MRI</span><b>Grade ' +
        esc(xr.mri_grade) + (xr.mri_score != null ? ' · ' + xr.mri_score + '/100' : '') + ' ↓</b></button>');
    }

    host.innerHTML =
      '<div class="pf-stats">' +
        '<div class="pf-stat pf-stat-main"><span>' + (shown ? 'Worth now' : 'Invested') + '</span>' +
          '<b>' + inrShort(shown ? F.value : F.cost) + '</b>' +
          wlBar +
          '<small>' + F.named + (F.named === 1 ? ' stock' : ' stocks') +
          (wlTotal ? ' · <em class="up">' + F.up + ' in profit</em> · <em class="dn">' + F.dn + ' in loss</em>' : '') + '</small></div>' +
        (shown && F.cost ? '<div class="pf-stat pf-stat-cost"><span>Invested</span><b>' + inrShort(F.cost) + '</b><small>at your average cost</small></div>' : '') +
        '<div class="pf-stat pf-stat-pl' + plTone + '"><span>Profit / loss</span><b class="' + upDn(pl).trim() + '">' + (pl !== null ? signed(pl, inrShort) : '—') + '</b>' +
          '<small class="' + upDn(pl).trim() + '">' + (plPct !== null ? signed(plPct, function (v) { return v.toFixed(1) + '%'; }) + ' overall' : 'add avg costs to see it') + '</small></div>' +
        '<div class="pf-stat pf-stat-day' + dayTone + '"><span><i class="pf-pulse-dot" aria-hidden="true"></i>Today</span><b class="' + upDn(F.day).trim() + '">' + (F.dayBase ? signed(F.day, inrShort) : '—') + '</b>' +
          '<small class="' + upDn(F.day).trim() + '">' + (dayPct !== null ? signed(dayPct, function (v) { return v.toFixed(2) + '%'; }) : 'waiting for prices') + '</small></div>' +
      '</div>' +
      (strip ? '<div class="pf-strip-head"><span>Portfolio concentration · click any slice to spotlight</span><b>' + segs.length + ' priced</b></div>' +
        '<div class="pf-strip" role="img" aria-label="How the portfolio is split, largest first">' + strip + '</div>' +
        '<div class="pf-legend">' + legend + '</div>' : '') +
      (spots.length ? '<div class="pf-spots">' + spots.join('') + '</div>' : '') +
      '<div class="pf-boardfoot">' +
        '<div class="pf-sort" role="group" aria-label="Sort holdings">' + sorts.map(function (s) {
          return '<button type="button" data-pfsort="' + s[0] + '" aria-pressed="' + (LIVE.sort === s[0]) + '">' + s[1] + '</button>';
        }).join('') + '</div>' +
        '<span class="pf-src">' + (F.priced
          ? 'Prices ' + esc(sourceLine(F.rows.filter(function (f) { return f.value !== null; })
              .map(function (f) { return f.q.source; }))) + ' · ' + F.priced + ' of ' + F.named + ' priced'
          : 'Reading prices…') + '</span>' +
      '</div>';
  }

  /* Sorting reorders the list itself, so what is saved is what is seen.
     Empty rows stay at the bottom, where a new one is being typed. */
  function sortRows(by) {
    LIVE.sort = by;
    try { localStorage.setItem(SORT_KEY, by); } catch (e) {}
    if (!by) { paintBoard(); return; }
    var F = figures();
    var key = {};
    F.rows.forEach(function (f) {
      key[state.rows.indexOf(f.r)] = by === 'value' ? -(f.value !== null ? f.value : (f.cost || 0))
        : by === 'gain' ? -(f.plPct !== null ? f.plPct : -1e9) : 0;
    });
    var idx = state.rows.map(function (r, i) { return i; });
    idx.sort(function (a, b) {
      var ra = state.rows[a], rb = state.rows[b];
      if (!ra.symbol !== !rb.symbol) return ra.symbol ? -1 : 1;
      if (by === 'az') return ra.symbol < rb.symbol ? -1 : ra.symbol > rb.symbol ? 1 : 0;
      return key[a] - key[b] || a - b;
    });
    state.rows = idx.map(function (i) { return state.rows[i]; });
    renderRows();
  }

  function setLedgerCollapsed(collapsed) {
    var sec = $('pf_ledger_sec');
    var btn = $('pf_ledger_toggle');
    if (!sec) return;
    sec.classList.toggle('is-collapsed', !!collapsed);
    if (btn) {
      var n = state.rows.filter(function (r) { return r.symbol; }).length;
      btn.setAttribute('aria-expanded', collapsed ? 'false' : 'true');
      btn.textContent = collapsed ? ('Show ' + (n ? n + ' holdings' : 'list')) : 'Collapse list';
    }
  }

  function applyRowFilter() {
    var inp = $('pf_filter');
    var host = $('pf_rows');
    if (!inp || !host) return;
    var q = String(inp.value || '').trim().toUpperCase();
    for (var i = 0; i < host.children.length; i++) {
      var row = host.children[i];
      if (!q) { row.hidden = false; continue; }
      var sym = (row.querySelector('.pf_sym') && row.querySelector('.pf_sym').value || '').toUpperCase();
      var nm = (row.querySelector('.pf-name') && row.querySelector('.pf-name').textContent || '').toUpperCase();
      row.hidden = sym.indexOf(q) === -1 && nm.indexOf(q) === -1;
    }
  }

  function jumpToHolding(sym) {
    if (!sym) return;
    setLedgerCollapsed(false);
    var flt = $('pf_filter');
    if (flt && flt.value) { flt.value = ''; applyRowFilter(); }
    var host = $('pf_rows');
    if (!host) return;
    for (var i = 0; i < host.children.length; i++) {
      var row = host.children[i];
      var s = row.querySelector('.pf_sym');
      if (s && s.value === sym) {
        row.scrollIntoView({ behavior: 'smooth', block: 'center' });
        row.classList.remove('pf-flash');
        void row.offsetWidth;
        row.classList.add('pf-flash');
        setTimeout(function (el) { el.classList.remove('pf-flash'); }, 1400, row);
        break;
      }
    }
  }

  function wireBoard() {
    var b = $('pf_board');
    if (!b || b._wired) return;
    b._wired = true;
    b.addEventListener('click', function (e) {
      var s = e.target.closest && e.target.closest('[data-pfsort]');
      if (s) { sortRows(s.dataset.pfsort); return; }
      var symEl = e.target.closest && e.target.closest('[data-pfsym]');
      if (symEl) { jumpToHolding(symEl.dataset.pfsym); return; }
      var jmp = e.target.closest && e.target.closest('[data-pfjump="xray"]');
      if (jmp) {
        var xr = $('pf_xray');
        if (xr && !xr.hidden) xr.scrollIntoView({ behavior: 'smooth', block: 'start' });
      }
    });
  }

  function renderRows() {
    var host = $('pf_rows');
    if (!host) return;
    host.innerHTML = '';
    if (!draftWired) {
      // One delegated listener rather than one per input per render: the row's
      // own handler has already written to the model by the time this fires.
      host.addEventListener('input', saveDraft);
      host.addEventListener('change', saveDraft);
      draftWired = true;
    }
    loadNames();
    wireBoard();
    startTicker();

    state.rows.forEach(function (r, i) {
      var row = el('div', 'pfrow');
      var n = i + 1;
      row.innerHTML =
        '<span class="pf-av" aria-hidden="true"></span>' +
        '<label class="pf-field pf-field-symbol"><span class="pf-lbl">Stock</span>' +
          '<input class="pf_sym" list="pf_symlist" placeholder="Symbol" spellcheck="false" autocomplete="off" ' +
          'aria-label="Symbol, row ' + n + '" value="' + esc(r.symbol) + '">' +
          '<small class="pf-name"></small></label>' +
        '<label class="pf-field pf-field-qty"><span class="pf-lbl">Qty</span><input inputmode="decimal" class="pf_qty" type="number" min="0" step="any" placeholder="0" ' +
          'aria-label="Quantity, row ' + n + '" value="' + esc(r.qty) + '"></label>' +
        '<label class="pf-field pf-field-buy"><span class="pf-lbl">Avg</span><input inputmode="decimal" class="pf_buy" type="number" min="0" step="any" placeholder="optional" ' +
          'aria-label="Average buy price, row ' + n + '" value="' + esc(r.buy) + '"></label>' +
        '<div class="pf-live pf-price"></div>' +
        '<div class="pf-live pf-val"></div>' +
        '<div class="pf-live pf-plc"></div>' +
        '<div class="pf-live pf-trend"></div>' +
        '<label class="pf-field pf-field-date"><span class="pf-lbl">Bought</span><input class="pf_date" type="date" ' +
          'aria-label="Buy date, row ' + n + '" value="' + esc(r.date) + '"></label>' +
        '<button class="pfdel" type="button" aria-label="Remove row ' + n + '" title="Remove">' +
          '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18"/></svg></button>' +
        '<span class="pf-wbar" aria-hidden="true"></span>';

      var sym = row.querySelector('.pf_sym');
      var qty = row.querySelector('.pf_qty');

      /* On a phone a row opens a second line (the buy date) while it has
         focus. Closing it the instant focus leaves moved everything below
         it, including Analyse, between the finger going down and coming up:
         the tap landed on empty space and did nothing. The row now stays
         open a moment after focus leaves, so the tap that took the focus
         lands on what was under it. */
      row.addEventListener('focusin', function () {
        clearTimeout(row._closing);
        row.classList.add('is-open');
      });
      row.addEventListener('focusout', function () {
        clearTimeout(row._closing);
        row._closing = setTimeout(function () {
          if (!row.contains(document.activeElement)) row.classList.remove('is-open');
        }, 400);
      });

      function applySym(newSym) {
        r.symbol = cleanSymbol(newSym);
        sym.value = r.symbol;
        validateRow(row, r);
        clearNote();
        paintBoard();
        quotesSoon();
        saveDraft();
      }
      sym.addEventListener('input', function () {
        var raw = sym.value;
        var clean = cleanSymbol(raw);
        r.symbol = clean;
        validateRow(row, r);
        clearNote();
        paintBoard();
        quotesSoon();
        openAC(sym, function (picked) {
          applySym(picked);
          if (qty && !qty.value) qty.focus();
        });
      });
      sym.addEventListener('keydown', function (ev) {
        if (AC.input === sym && AC.box && !AC.box.hidden) {
          if (ev.key === 'ArrowDown') { ev.preventDefault(); moveAC(1); return; }
          if (ev.key === 'ArrowUp') { ev.preventDefault(); moveAC(-1); return; }
          if (ev.key === 'Escape') { closeAC(); return; }
          if (ev.key === 'Enter' && AC.items[AC.idx]) {
            ev.preventDefault();
            var pick = AC.items[AC.idx].s;
            closeAC();
            applySym(pick);
            if (qty && !qty.value) qty.focus();
            return;
          }
        }
      });
      sym.addEventListener('blur', function () {
        if (AC.input === sym) closeAC();
        var raw = String(sym.value || '').trim();
        var up = raw.toUpperCase();
        var resolved = SYM_ALIASES[up];
        if (!resolved && raw && LIVE.uniIndex && !LIVE.uniIndex.bySymbol[cleanSymbol(raw)]) {
          var hit = resolveOne(raw, LIVE.uniIndex);
          if (hit && hit.symbol) resolved = hit.symbol;
        }
        if (resolved) {
          applySym(resolved);
        } else {
          sym.value = r.symbol;
        }
      });
      qty.addEventListener('input', function () {
        r.qty = qty.value; validateRow(row, r); clearNote(); paintBoard();
      });
      row.querySelector('.pf_buy').addEventListener('input', function () {
        r.buy = this.value; paintBoard();
      });
      row.querySelector('.pf_date').addEventListener('input', function () {
        r.date = this.value; row.classList.toggle('has-date', !!r.date);
      });
      row.querySelector('.pfdel').addEventListener('click', function () {
        state.rows.splice(i, 1); renderRows(); clearNote();
      });

      host.appendChild(row);
    });

    paintBoard();
    applyRowFilter();
    loadQuotes(false);
    saveDraft();
  }

  /* Inline validation, live. The old module validated only on submit and had
     no way to show which row was at fault — a single banner said "add at
     least one holding" while the user was looking at holdings they had just
     typed. Marking the offending field directly removes that whole class of
     confusion. */
  function validateRow(row, r) {
    var symOK = !!r.symbol;
    var qtyOK = Number(r.qty) > 0;
    var touched = r.symbol !== '' || String(r.qty) !== '';
    row.querySelector('.pf_sym').classList.toggle('bad', touched && !symOK);
    row.querySelector('.pf_qty').classList.toggle('bad', touched && !qtyOK);
  }

  function collect() {
    return state.rows
      .filter(function (r) { return r.symbol && Number(r.qty) > 0; })
      .map(function (r) {
        var buy = r.buy === '' || r.buy === null ? null : Number(r.buy);
        return {
          symbol: r.symbol,
          qty: Number(r.qty),
          buy_price: isFinite(buy) ? buy : null,
          buy_date: r.date || null
        };
      });
  }

  function note(msg, kind) {
    var n = $('pf_note');
    if (!n) return;
    n.textContent = msg;
    n.className = 'brun-note' + (kind ? ' ' + kind : '');
  }
  function clearNote() { note('', ''); }

  /* ── 4. IMPORT ──────────────────────────────────────────────────────────── */

  function ingestText(text, sourceLabel) {
    var rows = parseCSV(text);
    if (!rows.length) { note('That file appears to be empty.', 'warn'); return; }

    var found = findHeader(rows);
    if (!found) {
      // Nothing recognisable. Rather than reject the file, show the user
      // their own columns and let them say which is which.
      state.pendingCSV = rows;
      openMapper(rows);
      return;
    }

    var parsed = rowsFromMap(rows, found.index, found.map);
    if (!parsed.length) {
      state.pendingCSV = rows;
      openMapper(rows);
      return;
    }
    finishImport(parsed, sourceLabel, found.map);
  }

  /* Everything that produces rows comes through here — the recognised path and
     the hand-mapped one — so a name-based file works the same either way. */
  function finishImport(parsed, sourceLabel, map) {
    loadUniverse().then(function (universe) {
      // No list: the endpoint is down, or this browser is offline. Import what
      // the file says rather than blocking on a lookup that is an improvement
      // to the import, not a precondition for it.
      if (!universe.length) { applyImport(parsed, sourceLabel, map, 0); return; }
      var out = resolveRows(parsed, indexUniverse(universe));
      if (out.unresolved.length) openResolver(out, sourceLabel, map);
      else applyImport(out.rows, sourceLabel, map, 0);
    });
  }

  function applyImport(parsed, sourceLabel, map, skipped) {
    // Merge duplicate symbols cleanly (sum qty, weighted average buy price, earliest buy date)
    var merged = {}, order = [], dupes = 0;
    (parsed || []).forEach(function (p) {
      var s = cleanSymbol(p.symbol);
      if (!s || !(Number(p.qty) > 0)) return;
      var q = Number(p.qty);
      var b = p.buy === null || p.buy === undefined || p.buy === '' ? null : Number(p.buy);
      if (b !== null && (!isFinite(b) || b <= 0)) b = null;
      if (!merged[s]) {
        merged[s] = { symbol: s, qty: q, _cost: b !== null ? q * b : 0, _hasCost: b !== null, date: p.date || '' };
        order.push(s);
      } else {
        dupes++;
        var m = merged[s];
        m.qty += q;
        if (m._hasCost && b !== null) m._cost += q * b;
        else m._hasCost = false;
        if (p.date && (!m.date || p.date < m.date)) m.date = p.date;
      }
    });
    var list = order.map(function (s) {
      var m = merged[s];
      return {
        symbol: m.symbol,
        qty: Math.round(m.qty * 10000) / 10000,
        buy: m._hasCost ? Math.round((m._cost / m.qty) * 100) / 100 : '',
        date: m.date || ''
      };
    });
    var over = list.length > MAX_ROWS;
    state.rows = list.slice(0, MAX_ROWS);
    renderRows();

    var bits = ['Loaded ' + state.rows.length + ' holdings'];
    if (sourceLabel) bits.push('from ' + sourceLabel);
    if (dupes) bits.push('(' + dupes + ' duplicate ' + (dupes === 1 ? 'row' : 'rows') + ' merged)');
    if (over) bits.push('(first ' + MAX_ROWS + ' of ' + list.length + ')');
    var loaded = bits.join(' ');
    if (skipped) loaded += ', ' + skipped + ' row' + (skipped === 1 ? '' : 's') + ' skipped';
    if (map && map.buy === undefined) loaded += '. No cost column found, so profit and loss is unavailable';
    note(loaded, state.rows.length ? 'good' : 'warn');
  }

  /* Column mapper — the fallback that makes any broker's file work. */
  function openMapper(rows) {
    var panel = $('pf_mapper');
    if (!panel) return;
    var headerRow = rows[0] || [];

    var options = headerRow.map(function (h, i) {
      return '<option value="' + i + '">' + esc(h || ('Column ' + (i + 1))) + '</option>';
    }).join('');

    panel.innerHTML =
      '<div class="pfmap-head">We could not recognise the columns in that file. ' +
      'Tell us which is which. The first few rows are shown below.</div>' +
      '<div class="pfmap-grid">' +
        '<label><span>Symbol</span><select id="map_symbol">' + options + '</select></label>' +
        '<label><span>Quantity</span><select id="map_qty">' + options + '</select></label>' +
        '<label><span>Buy price <i>optional</i></span><select id="map_buy">' +
          '<option value="">None</option>' + options + '</select></label>' +
        '<label><span>Header row</span><select id="map_head">' +
          rows.slice(0, 10).map(function (r, i) {
            return '<option value="' + i + '">Row ' + (i + 1) + ': ' +
                   esc(r.slice(0, 4).join(' | ').slice(0, 48)) + '</option>';
          }).join('') + '</select></label>' +
      '</div>' +
      '<div class="pfmap-preview">' +
        rows.slice(0, 4).map(function (r) {
          return '<div>' + r.slice(0, 6).map(function (c) {
            return '<span>' + esc(c.slice(0, 20)) + '</span>';
          }).join('') + '</div>';
        }).join('') +
      '</div>' +
      '<div class="pfmap-act">' +
        '<button type="button" class="pfbtn" id="map_go">Use these columns</button>' +
        '<button type="button" class="pfbtn ghost" id="map_cancel">Cancel</button>' +
      '</div>';

    panel.style.display = 'block';

    $('map_go').addEventListener('click', function () {
      var map = {
        symbol: Number($('map_symbol').value),
        qty: Number($('map_qty').value)
      };
      if ($('map_buy').value !== '') map.buy = Number($('map_buy').value);
      var head = Number($('map_head').value);
      var parsed = rowsFromMap(state.pendingCSV, head, map);
      if (!parsed.length) {
        panel.querySelector('.pfmap-head').textContent =
          'No usable rows with that mapping. Check the quantity column holds numbers.';
        return;
      }
      closeMapper();
      finishImport(parsed, 'your mapping', map);
    });
    $('map_cancel').addEventListener('click', closeMapper);
  }

  function closeMapper() {
    var panel = $('pf_mapper');
    if (panel) { panel.style.display = 'none'; panel.innerHTML = ''; }
    state.pendingCSV = null;
  }

  /* Name resolver — shown only for the rows the list could not place.
     A broker file is somebody's actual money, so a wrong guess silently
     imported is worse than a question asked. The ones that matched are
     already counted; these are the leftovers. */
  function openResolver(out, sourceLabel, map) {
    var panel = $('pf_mapper');
    if (!panel) { applyImport(out.rows, sourceLabel, map, out.unresolved.length); return; }

    panel.innerHTML =
      '<div class="pfmap-head">' +
        esc(out.rows.length + ' holding' + (out.rows.length === 1 ? '' : 's') + ' matched. ') +
        esc(out.unresolved.length === 1
            ? 'This one we could not place. Pick the right stock, or leave it out.'
            : 'These ' + out.unresolved.length + ' we could not place. Pick the right stock, or leave them out.') +
      '</div>' +
      '<div class="pfmap-grid">' +
        out.unresolved.map(function (u, i) {
          var label = u.row.raw || u.row.symbol;
          return '<label><span>' + esc(label) + '</span>' +
            '<select id="res_' + i + '">' +
              '<option value="">Leave this one out</option>' +
              u.candidates.map(function (sym) {
                return '<option value="' + esc(sym) + '">' + esc(sym) + '</option>';
              }).join('') +
            '</select></label>';
        }).join('') +
      '</div>' +
      '<div class="pfmap-act">' +
        '<button type="button" class="pfbtn" id="res_go">Add to portfolio</button>' +
        '<button type="button" class="pfbtn ghost" id="res_skip">Leave them all out</button>' +
      '</div>';

    panel.style.display = 'block';

    function done(rows, skipped) {
      panel.style.display = 'none';
      panel.innerHTML = '';
      state.pendingCSV = null;
      applyImport(rows, sourceLabel, map, skipped);
    }

    $('res_go').addEventListener('click', function () {
      var rows = out.rows.slice(), skipped = 0;
      out.unresolved.forEach(function (u, i) {
        var pick = $('res_' + i);
        var sym = pick ? pick.value : '';
        if (!sym) { skipped++; return; }
        rows.push({ symbol: sym, raw: u.row.raw, qty: u.row.qty, buy: u.row.buy, date: u.row.date });
      });
      done(rows, skipped);
    });
    $('res_skip').addEventListener('click', function () {
      done(out.rows, out.unresolved.length);
    });
  }

  /* ── 5. SAVED PORTFOLIOS ────────────────────────────────────────────────── */

  /* A portfolio named and saved while signed in is that account's. It stays in
     the browser it was saved in, but only its own account is offered it: the
     picker used to hand it to anybody, signed in as somebody else or not at
     all, and loading it there saved it into their account a moment later.
     One saved signed out, or before saves carried an owner, has none and is
     the browser's, as before. */
  function offered(entry) {
    return !!entry && (!entry.owner || entry.owner === me());
  }

  function closeManage() {
    var m = $('pf_manage') || document.querySelector('.pf-manage');
    if (m) m.open = false;
  }

  function refreshSaved() {
    var sel = $('pf_saved');
    if (!sel) return;
    var store = readStore();
    var names = Object.keys(store).filter(function (n) { return offered(store[n]); }).sort();
    // If activeName was cleared across a page reload, match the current rows against saved snapshots
    if (!state.activeName && names.length) {
      var curSig = signature(collect());
      if (curSig !== '[]') {
        for (var k = 0; k < names.length; k++) {
          var cand = (store[names[k]].rows || []).filter(function (r) { return r.symbol && Number(r.qty) > 0; }).map(function (r) {
            return { symbol: r.symbol, qty: Number(r.qty), buy_price: r.buy === '' || r.buy == null ? null : Number(r.buy), buy_date: r.date || null };
          });
          if (signature(cand) === curSig) { state.activeName = names[k]; break; }
        }
      }
    }
    if (names.indexOf(state.activeName) === -1) state.activeName = null;
    sel.innerHTML = '<option value="">Saved portfolios\u2026</option>' +
      names.map(function (n) {
        return '<option value="' + esc(n) + '"' +
               (n === state.activeName ? ' selected' : '') + '>' + esc(n) + '</option>';
      }).join('');
    var active = state.activeName || '';
    var del = $('pf_delete');
    if (del) del.disabled = !active;
    var ren = $('pf_rename');
    if (ren) ren.disabled = !active;
    var delSub = $('pf_delete_sub');
    if (delSub) delSub.textContent = active ? ('Remove "' + active + '" from saved list') : 'Select a saved portfolio first';
    var renSub = $('pf_rename_sub');
    if (renSub) renSub.textContent = active ? ('Rename "' + active + '"') : 'Select a saved portfolio first';
    var mSub = $('pf_manage_sub');
    if (mSub) mSub.textContent = active ? ('Active: "' + active + '"') : 'Organise, export, or reset your holdings list';
    var mg = $('pf_manage');
    if (mg) mg.classList.toggle('has-active', !!active);
    // A picker with nothing in it is one more control to puzzle over.
    sel.hidden = !names.length;
    var lab = document.querySelector('label[for="pf_saved"]');
    if (lab) lab.hidden = !names.length;
  }

  function renameSaved() {
    var sel = $('pf_saved');
    var oldName = state.activeName || (sel && sel.value) || '';
    if (!oldName) return;
    var next = prompt('Rename "' + oldName + '" to:', oldName);
    if (!next) return;
    next = next.trim().slice(0, 40);
    if (!next || next === oldName) { closeManage(); return; }
    var store = readStore();
    if (!store[oldName]) return;
    store[next] = store[oldName];
    delete store[oldName];
    if (!writeStore(store)) {
      note('Could not rename: browser storage is blocked.', 'warn');
      return;
    }
    state.activeName = next;
    refreshSaved();
    closeManage();
    note('Renamed portfolio to "' + next + '".', 'good');
  }

  function saveCurrent() {
    // Not until it is known whose list this is: see "Whose list this is".
    if (sweep()) return;
    if (unconfirmed()) { note('Still checking who is signed in. Try again in a moment.', 'warn'); return; }
    var holdings = collect();
    if (!holdings.length) { note('Nothing to save yet.', 'warn'); return; }
    var name = prompt('Name this portfolio', state.activeName || 'My portfolio');
    if (!name) return;
    name = name.trim().slice(0, 40);
    if (!name) return;

    var store = readStore();
    store[name] = {
      rows: state.rows.map(function (r) { return Object.assign({}, r); }),
      saved_at: new Date().toISOString(),
      owner: me() || undefined
    };
    if (!writeStore(store)) {
      note('Could not save: browser storage is full or blocked.', 'warn');
      return;
    }
    state.activeName = name;
    refreshSaved();
    if (window.AltahaAuth && window.AltahaAuth.authed()) {
      note('Saved as "' + name + '".', 'good');
      serverSave(false);
    } else {
      note('Saved as "' + name + '". It stays in this browser only, so ' +
           'sign in to keep it on your account.', 'good');
      if (window.AltahaTrack) {
        window.AltahaTrack('portfolio_saved',
          { holdings: holdings.length, destination: 'browser' });
      }
    }
  }

  function loadSaved(name) {
    if (!name) return;
    var entry = readStore()[name];
    if (!offered(entry)) return;
    state.rows = (entry.rows || []).slice(0, MAX_ROWS).map(function (r) { return Object.assign({}, r); });
    state.activeName = name;
    renderRows();
    refreshSaved();
    note('Loaded "' + name + '".', 'good');
  }

  function deleteSaved() {
    var sel = $('pf_saved');
    var name = state.activeName || (sel && sel.value) || '';
    if (!name) return;
    if (!confirm('Delete saved portfolio "' + name + '"? This cannot be undone.')) return;
    var store = readStore();
    delete store[name];
    writeStore(store);
    state.activeName = null;
    refreshSaved();
    closeManage();
    note('Deleted saved portfolio "' + name + '". Rows remain in the editor — use Clear holdings to empty.', 'good');
  }

  /* ── 6. ANALYSIS ────────────────────────────────────────────────────────── */

  function setBusy(on, msg) {
    var btn = $('pf_go');
    if (btn) {
      btn.disabled = on;
      btn.classList.toggle('is-busy', !!on);
      btn.textContent = on ? 'Analysing\u2026' : 'Analyse portfolio';
    }
    var st = $('pf_state');
    if (st) {
      st.style.display = on || msg ? 'block' : 'none';
      if (msg) st.innerHTML = msg;
    }
  }

  function progressBar(done, total) {
    var p = total ? Math.round(100 * done / total) : 0;
    return '<div class="pfprog"><i style="width:' + p + '%"></i></div>' +
           '<div class="pfprogtx">Processed ' + done + ' of ' + total + ' holdings</div>';
  }

  /* The JSON body of an answer, or an Error whose message is fit to show.
     A gateway's 502 is an HTML page, and res.json() on it throws "Unexpected
     token '<'", which used to be put in front of the reader as it came. */
  function readJson(res, fallback) {
    return res.json().catch(function () { return null; }).then(function (d) {
      if (res.ok && d) return d;
      var e = new Error((d && d.detail) || fallback);
      e.status = res.status;
      throw e;
    });
  }

  function analyse() {
    var holdings = collect();
    if (!holdings.length) {
      note('Enter a symbol and a quantity in at least one row.', 'warn');
      state.rows.forEach(function (r, i) {
        var row = $('pf_rows').children[i];
        if (row) validateRow(row, r);
      });
      return;
    }
    clearNote();
    closeMapper();
    var report = $('pf_report');
    if (report) report.style.display = 'none';

    clearTimeout(state.pollTimer);
    state.request += 1;
    var request = state.request;
    state.revision = -1; state.pollErrors = 0;
    state.shouldScroll = true;
    state.snapshotKey = state.activeName ? 'named:' + state.activeName : 'symbols:' + holdings.map(function(h){ return h.symbol; }).sort().join(',');
    setBusy(true, progressBar(0, holdings.length) + '<div class="pi-skeleton" aria-hidden="true"></div>');
    var policy = currentPolicy();

    // The session goes along when there is one: once Pro is being asked for,
    // the server checks the plan on this call (402 without one, 401 signed out).
    var startHeaders = { 'Content-Type': 'application/json' };
    var sessionToken = window.AltahaAuth && window.AltahaAuth.token && window.AltahaAuth.token();
    if (sessionToken) startHeaders.Authorization = 'Bearer ' + sessionToken;
    fetchJSON(API + '/portfolio/start', {
      method: 'POST',
      headers: startHeaders,
      body: JSON.stringify({ holdings: holdings, policy: policy })
    }, 25000)
      .then(function (d) { if (request !== state.request) return; state.jobId = d.job_id; poll(request); })
      .catch(function (err) {
        if (request !== state.request) return;
        if (err.status === 402) {
          setBusy(false, '<b>The portfolio action plan is part of Altaha Pro.</b> ' +
            '<a href="pro.html?from=portfolio">See the plans</a>');
        } else if (err.status === 401) {
          setBusy(false, '<b>Sign in to run the portfolio action plan.</b> ' +
            '<a href="signin.html?next=' + encodeURIComponent('index.html#portfolio') + '">Sign in</a>');
        } else {
          setBusy(false, '<b>' + esc(err.message || 'Analysis could not start.') + '</b>');
        }
      });
  }

  function poll(request) {
    clearTimeout(state.pollTimer);
    if(request !== state.request) return;
    fetchJSON(API + '/portfolio/status?job=' + encodeURIComponent(state.jobId), {}, 20000)
      .then(function(d) {
        if(request !== state.request) return;
        state.pollErrors=0;
        if(d.report && d.revision !== state.revision) {
          state.revision=d.revision;
          if(d.status === 'done' && window.PortfolioIntelligence) window.PortfolioIntelligence.acceptSnapshot(d.report,state.snapshotKey);
          render(d.report);
          if(state.shouldScroll && (d.status === 'done' || d.revision >= 1)) {
            state.shouldScroll = false;
            var target = ($('pf_xray') && !$('pf_xray').hidden) ? $('pf_xray')
              : ($('pf_plan') && !$('pf_plan').hidden) ? $('pf_plan') : $('pf_report');
            if(target && target.scrollIntoView && !still()) {
              try { target.scrollIntoView({ behavior: 'smooth', block: 'start' }); } catch (e) {}
            }
          }
        }
        if(d.status === 'running') {
          setBusy(true,progressBar(d.done,d.total)+'<p>'+esc(d.stage || 'Analysing')+'</p>');
          state.pollTimer=setTimeout(function(){poll(request);},1400); return;
        }
        setBusy(false,d.status === 'error' ? esc(d.error || 'Analysis failed. Please retry.') : '');
      }).catch(function(err) {
        if(request !== state.request) return;
        state.pollErrors++;
        if(state.pollErrors < 4 && err.status !== 404) {
          setBusy(true,'Connection interrupted. Retrying; available results remain visible.');
          state.pollTimer=setTimeout(function(){poll(request);},2000*state.pollErrors);
        } else setBusy(false,esc(String(err.message).replace(/\.$/,''))+'. Run Analyse portfolio to retry.');
      });
  }

  /* ── 7. CHARTS ──────────────────────────────────────────────────────────── */
  /* Hand-rolled SVG. Every chart reads its colours from the stylesheet's
     custom properties, so dark mode needs no separate code path. */

  // The six series tokens, in order. Markup can name a token directly.
  var PALETTE = [1, 2, 3, 4, 5, 6].map(function (i) { return 'var(--chart-' + i + ')'; });

  function svg(w, h, body, label) {
    return '<svg viewBox="0 0 ' + w + ' ' + h + '" role="img" ' +
           'aria-label="' + esc(label || '') + '" class="pfsvg">' + body + '</svg>';
  }

  /* Donut — where the money sits. */
  function chartDonut(sectors) {
    var total = sectors.reduce(function (a, s) { return a + s.weight_pct; }, 0) || 1;
    var cx = 110, cy = 110, r = 84, thick = 30;
    var angle = -Math.PI / 2, out = '';

    sectors.forEach(function (s, i) {
      var frac = s.weight_pct / total;
      if (frac <= 0) return;
      var sweep = frac * Math.PI * 2;
      var end = angle + sweep;
      var large = sweep > Math.PI ? 1 : 0;
      var x1 = cx + r * Math.cos(angle), y1 = cy + r * Math.sin(angle);
      var x2 = cx + r * Math.cos(end), y2 = cy + r * Math.sin(end);
      out += '<path d="M ' + x1.toFixed(1) + ' ' + y1.toFixed(1) +
             ' A ' + r + ' ' + r + ' 0 ' + large + ' 1 ' + x2.toFixed(1) + ' ' + y2.toFixed(1) +
             '" fill="none" stroke="' + PALETTE[i % PALETTE.length] + '" ' +
             'stroke-width="' + thick + '"><title>' + esc(s.sector) + ': ' +
             pct(s.weight_pct) + '</title></path>';
      angle = end;
    });

    out += '<text x="' + cx + '" y="' + (cy - 4) + '" text-anchor="middle" class="pfsvg-big">' +
           sectors.length + '</text>' +
           '<text x="' + cx + '" y="' + (cy + 14) + '" text-anchor="middle" class="pfsvg-sm">' +
           (sectors.length === 1 ? 'sector' : 'sectors') + '</text>';

    var legend = sectors.map(function (s, i) {
      return '<div class="pflg"><i style="background:' + PALETTE[i % PALETTE.length] + '"></i>' +
             '<span>' + esc(s.sector) + '</span><b>' + pct(s.weight_pct) + '</b></div>';
    }).join('');

    return '<div class="pfchart-split">' +
             svg(220, 220, out, 'Sector allocation') +
             '<div class="pflegend">' + legend + '</div>' +
           '</div>';
  }

  /* Active weight — your book against the index, diverging from centre. */
  function chartActive(sectors) {
    var rows = sectors.filter(function (s) { return s.active_weight_pct !== null; });
    if (!rows.length) return '';
    rows.sort(function (a, b) { return b.active_weight_pct - a.active_weight_pct; });

    var max = Math.max.apply(null, rows.map(function (s) {
      return Math.abs(s.active_weight_pct);
    })) || 1;
    var W = 620, mid = 300, barMax = 230, rowH = 30, pad = 16;
    var h = pad * 2 + rows.length * rowH + 18;
    var out = '<line x1="' + mid + '" y1="' + (pad - 4) + '" x2="' + mid + '" y2="' +
              (h - pad - 8) + '" class="pfaxis"/>';

    rows.forEach(function (s, i) {
      var y = pad + i * rowH;
      var w = Math.abs(s.active_weight_pct) / max * barMax;
      var over = s.active_weight_pct >= 0;
      var x = over ? mid : mid - w;
      out += '<rect x="' + x.toFixed(1) + '" y="' + y + '" width="' + w.toFixed(1) +
             '" height="17" rx="2" fill="' + (over ? 'var(--pf-over)' : 'var(--pf-under)') +
             '"><title>' + esc(s.sector) + ': you ' + pct(s.weight_pct) +
             ', index ' + pct(s.benchmark_weight_pct) + '</title></rect>';
      var lx = over ? mid - 8 : mid + 8;
      out += '<text x="' + lx + '" y="' + (y + 13) + '" class="pfsvg-sm" text-anchor="' +
             (over ? 'end' : 'start') + '">' + esc(s.sector) + '</text>';
      var vx = over ? mid + w + 8 : mid - w - 8;
      out += '<text x="' + vx.toFixed(1) + '" y="' + (y + 13) + '" class="pfsvg-num" ' +
             'text-anchor="' + (over ? 'start' : 'end') + '">' +
             (s.active_weight_pct >= 0 ? '+' : '') + s.active_weight_pct.toFixed(1) + '</text>';
    });

    out += '<text x="' + (mid - 8) + '" y="' + (h - 6) + '" class="pfsvg-sm" text-anchor="end">' +
           'underweight the index</text>' +
           '<text x="' + (mid + 8) + '" y="' + (h - 6) + '" class="pfsvg-sm">overweight</text>';

    return svg(W, h, out, 'Active weight versus the index');
  }

  /* Momentum quadrant. Relative strength across, direction of travel up. */
  function chartQuadrant(sectors) {
    var rows = sectors.filter(function (s) {
      return s.relative && s.relative['3M'] !== null && s.relative['3M'] !== undefined;
    });
    if (rows.length < 2) return '';

    var W = 620, H = 380, pad = 46;
    var xs = rows.map(function (s) { return s.relative['3M']; });
    var ys = rows.map(function (s) {
      var six = s.relative['6M'];
      return six === null || six === undefined ? 0 : s.relative['3M'] - six;
    });
    var xMax = Math.max(6, Math.max.apply(null, xs.map(Math.abs)) * 1.25);
    var yMax = Math.max(4, Math.max.apply(null, ys.map(Math.abs)) * 1.25);

    function px(v) { return pad + (v + xMax) / (2 * xMax) * (W - pad * 2); }
    function py(v) { return H - pad - (v + yMax) / (2 * yMax) * (H - pad * 2); }

    var cx = px(0), cy = py(0);
    var out =
      '<rect x="' + cx + '" y="' + pad + '" width="' + (W - pad - cx) + '" height="' + (cy - pad) +
        '" fill="var(--pf-q-lead)"/>' +
      '<rect x="' + pad + '" y="' + pad + '" width="' + (cx - pad) + '" height="' + (cy - pad) +
        '" fill="var(--pf-q-improve)"/>' +
      '<rect x="' + cx + '" y="' + cy + '" width="' + (W - pad - cx) + '" height="' + (H - pad - cy) +
        '" fill="var(--pf-q-weaken)"/>' +
      '<rect x="' + pad + '" y="' + cy + '" width="' + (cx - pad) + '" height="' + (H - pad - cy) +
        '" fill="var(--pf-q-lag)"/>' +
      '<line x1="' + pad + '" y1="' + cy + '" x2="' + (W - pad) + '" y2="' + cy + '" class="pfaxis"/>' +
      '<line x1="' + cx + '" y1="' + pad + '" x2="' + cx + '" y2="' + (H - pad) + '" class="pfaxis"/>' +
      '<text x="' + (W - pad - 8) + '" y="' + (pad + 16) + '" class="pfsvg-sm" text-anchor="end">Leading</text>' +
      '<text x="' + (pad + 8) + '" y="' + (pad + 16) + '" class="pfsvg-sm">Improving</text>' +
      '<text x="' + (W - pad - 8) + '" y="' + (H - pad - 8) + '" class="pfsvg-sm" text-anchor="end">Weakening</text>' +
      '<text x="' + (pad + 8) + '" y="' + (H - pad - 8) + '" class="pfsvg-sm">Lagging</text>';

    var maxW = Math.max.apply(null, rows.map(function (s) { return s.weight_pct || 0; })) || 1;

    rows.forEach(function (s, i) {
      var x = px(s.relative['3M']);
      var six = s.relative['6M'];
      var y = py(six === null || six === undefined ? 0 : s.relative['3M'] - six);
      var held = s.weight_pct || 0;
      var r = held > 0 ? 7 + Math.sqrt(held / maxW) * 16 : 5;
      var fill = held > 0 ? 'var(--pf-dot-held)' : 'var(--pf-dot-idle)';
      out += '<circle cx="' + x.toFixed(1) + '" cy="' + y.toFixed(1) + '" r="' + r.toFixed(1) +
             '" fill="' + fill + '" fill-opacity="' + (held > 0 ? '.62' : '.28') +
             '" stroke="' + (held > 0 ? 'var(--pf-dot-held)' : 'var(--pf-dot-idle)') +
             '" stroke-width="1.2"><title>' + esc(s.sector) + ': ' + esc(s.state) +
             '. You hold ' + pct(held) + '</title></circle>' +
             '<text x="' + x.toFixed(1) + '" y="' + (y - r - 5).toFixed(1) +
             '" class="pfsvg-sm" text-anchor="middle">' + esc(shortSector(s.sector)) + '</text>';
    });

    out += '<text x="' + (W / 2) + '" y="' + (H - 10) +
           '" class="pfsvg-sm" text-anchor="middle">3-month return vs Nifty 50 \u2192</text>';

    return svg(W, H, out, 'Sector momentum quadrant');
  }

  function shortSector(s) {
    var map = {
      'Financial Services': 'Financials', 'Consumer Defensive': 'Cons. staples',
      'Consumer Cyclical': 'Cons. cyclical', 'Communication Services': 'Comms',
      'Basic Materials': 'Materials', 'Information Technology': 'Tech'
    };
    return map[s] || s;
  }

  /* Quality against weight. The quadrant that costs money is top-left:
     large positions carrying weak scores. No other retail dashboard shows
     this, and it is the single most useful view of a book. */
  function chartQualityWeight(holdings, policy) {
    var rows = holdings.filter(function (h) { return h.composite !== null && h.composite !== undefined; });
    if (rows.length < 2) return '';

    var W = 620, H = 360, pad = 52;
    var maxW = Math.max.apply(null, rows.map(function (h) { return h.weight_pct; }));
    var xTop = Math.max(maxW * 1.15, policy.max_stock_pct * 1.3);

    function px(v) { return pad + (v / xTop) * (W - pad * 2); }
    function py(v) { return H - pad - (v / 100) * (H - pad * 2); }

    var capX = px(policy.max_stock_pct);
    var floorY = py(policy.min_composite);

    var out =
      '<rect x="' + capX + '" y="' + floorY + '" width="' + (W - pad - capX) +
        '" height="' + (H - pad - floorY) + '" fill="var(--pf-q-lag)"/>' +
      '<line x1="' + capX + '" y1="' + pad + '" x2="' + capX + '" y2="' + (H - pad) +
        '" class="pfrule"/>' +
      '<line x1="' + pad + '" y1="' + floorY + '" x2="' + (W - pad) + '" y2="' + floorY +
        '" class="pfrule"/>' +
      '<text x="' + (capX + 6) + '" y="' + (pad + 12) + '" class="pfsvg-sm">your ' +
        policy.max_stock_pct + '% cap</text>' +
      '<text x="' + (pad + 4) + '" y="' + (floorY - 6) + '" class="pfsvg-sm">your score floor ' +
        policy.min_composite + '</text>' +
      '<text x="' + (W - pad - 6) + '" y="' + (H - pad - 8) + '" class="pfsvg-sm" ' +
        'text-anchor="end">large position, low score</text>';

    rows.forEach(function (h) {
      var x = px(h.weight_pct), y = py(h.composite);
      var breach = h.weight_pct > policy.max_stock_pct || h.composite < policy.min_composite;
      out += '<circle cx="' + x.toFixed(1) + '" cy="' + y.toFixed(1) + '" r="6" fill="' +
             (breach ? 'var(--pf-bad)' : 'var(--pf-good)') + '" fill-opacity=".75"><title>' +
             esc(h.symbol) + ': ' + pct(h.weight_pct) + ' of book, score ' +
             h.composite + '</title></circle>' +
             '<text x="' + (x + 9).toFixed(1) + '" y="' + (y + 4).toFixed(1) +
             '" class="pfsvg-sm">' + esc(h.symbol) + '</text>';
    });

    out += '<text x="' + (W / 2) + '" y="' + (H - 12) + '" class="pfsvg-sm" text-anchor="middle">' +
           'weight in the book \u2192</text>' +
           '<text x="14" y="' + (H / 2) + '" class="pfsvg-sm" transform="rotate(-90 14 ' +
           (H / 2) + ')" text-anchor="middle">composite score \u2192</text>';

    return svg(W, H, out, 'Score against weight');
  }

  /* Contribution in rupees. Percentages hide the fact that a 40% gain on a
     small position matters less than a 9% gain on a large one. */
  function chartContribution(contributors) {
    if (!contributors || contributors.length < 2) return '';
    var top = contributors.slice(0, 5);
    var bottom = contributors.slice(-5).filter(function (c) {
      return top.indexOf(c) === -1;
    });
    var rows = top.concat(bottom);
    if (!rows.length) return '';

    var max = Math.max.apply(null, rows.map(function (c) { return Math.abs(c.pnl); })) || 1;
    var W = 620, mid = 250, barMax = 250, rowH = 28, pad = 14;
    var h = pad * 2 + rows.length * rowH;
    var out = '<line x1="' + mid + '" y1="' + (pad - 4) + '" x2="' + mid + '" y2="' +
              (h - pad + 2) + '" class="pfaxis"/>';

    rows.forEach(function (c, i) {
      var y = pad + i * rowH;
      var w = Math.abs(c.pnl) / max * barMax;
      var up = c.pnl >= 0;
      var x = up ? mid : mid - w;
      out += '<rect x="' + x.toFixed(1) + '" y="' + y + '" width="' + w.toFixed(1) +
             '" height="16" rx="2" fill="' + (up ? 'var(--pf-good)' : 'var(--pf-bad)') +
             '"><title>' + esc(c.symbol) + ': ' + inr(c.pnl) + '</title></rect>' +
             '<text x="' + (mid - (up ? 8 : w + 8)).toFixed(1) + '" y="' + (y + 12) +
             '" class="pfsvg-sm" text-anchor="end">' + esc(c.symbol) + '</text>' +
             '<text x="' + (up ? mid + w + 8 : mid - w - 8).toFixed(1) + '" y="' + (y + 12) +
             '" class="pfsvg-num" text-anchor="' + (up ? 'start' : 'end') + '">' +
             inrShort(c.pnl) + '</text>';
    });

    return svg(W, h, out, 'Contribution to profit and loss');
  }

  /* ── 8. RENDER ──────────────────────────────────────────────────────────── */

  var ACTION_META = {
    EXIT:   { label: 'Exit',   cls: 'exit' },
    REDUCE: { label: 'Reduce', cls: 'reduce' },
    REVIEW: { label: 'Review', cls: 'review' },
    HOLD:   { label: 'Hold',   cls: 'hold' },
    ADD:    { label: 'Add',    cls: 'add' }
  };

  function render(d) {
    state.report = d;
    var host = $('pf_report');
    if (!host) return;
    host.style.display = 'block';
    if (window.PortfolioIntelligence && d.intelligence_version) window.PortfolioIntelligence.mount(d);
    else host.innerHTML = buildReport(d, false);
    // The review opens on the action plan (portfolio-plan.js): what to do
    // with each holding. The story and the full report are one button each,
    // closed until asked for. With neither plan nor story — scripts missing,
    // or nothing to tell yet — the report shows exactly as it always did.
    var planned = !!(window.PortfolioPlan && $('pf_plan') && window.PortfolioPlan.mount($('pf_plan'), d));
    if (window.PortfolioXRay && $('pf_xray')) {
      window.PortfolioXRay.mount($('pf_xray'), d, {
        planHost: $('pf_plan'),
        onStory: function () { setStory(true); },
        onFull: function () { setFull(true, 'xray'); }
      });
    }
    paintBoard();
    var told = !!(window.PortfolioStory && $('pf_story') &&
                  window.PortfolioStory.mount($('pf_story'), d, { onFull: function (from) { setFull(true, from); } }));
    if ($('pf_story')) $('pf_story').hidden = !(told && storyOpen);
    if ($('pf_storybtn')) $('pf_storybtn').hidden = !told;
    var fullbar = $('pf_fullbar');
    if (fullbar) fullbar.hidden = !(planned || told);
    host.style.display = (!(planned || told) || fullOpen) ? 'block' : 'none';
    var bar = $('pf_reportact');
    if (bar) bar.style.display = 'flex';
    bindReport();
    // Staged updates retain the reader’s scroll position.
  }

  var storyOpen = false;
  function setStory(open) {
    var host = $('pf_story'), btn = $('pf_storybtn');
    if (!host || !host.innerHTML) return;
    var opening = open && !storyOpen;
    storyOpen = open;
    host.hidden = !open;
    if (btn) {
      btn.setAttribute('aria-expanded', open ? 'true' : 'false');
      btn.textContent = open ? 'Hide the story' : 'Watch the 2-minute story';
    }
    if (!opening) return;
    if (window.AltahaTrack) window.AltahaTrack('portfolio_story_opened', { from: 'button' });
    var reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    host.scrollIntoView({ behavior: reduce ? 'auto' : 'smooth', block: 'start' });
  }

  var fullOpen = false;
  function setFull(open, from) {
    var host = $('pf_report'), btn = $('pf_full');
    var opening = open && !fullOpen;
    fullOpen = open;
    if (host) host.style.display = open ? 'block' : 'none';
    if (btn) {
      btn.setAttribute('aria-expanded', open ? 'true' : 'false');
      btn.textContent = open ? 'Hide the full report' : 'Read the full report';
    }
    if (!opening || !host) return;
    // Charts measure their container when they draw; one drawn while the
    // report was hidden measured nothing. Redraw now it can be seen.
    if (window.PortfolioIntelligence && state.report && state.report.intelligence_version) {
      window.PortfolioIntelligence.mount(state.report);
    }
    if (window.AltahaTrack) window.AltahaTrack('portfolio_full_report_opened', { from: from || 'button' });
    var reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    host.scrollIntoView({ behavior: reduce ? 'auto' : 'smooth', block: 'start' });
  }

  /* One builder for both the on-page report and the downloadable file, so
     the two can never drift apart. `flat` drops interactive affordances that
     make no sense in a saved document. */
  function buildReport(d, flat) {
    if (window.PortfolioIntelligence && d.intelligence_version) return window.PortfolioIntelligence.build(d, flat);
    var pol = d.policy || {};
    var conc = d.concentration || {};
    var mom = d.sector_momentum || {};
    var sum = d.summary || {};
    var counts = sum.counts || {};

    var pnlTxt, pnlCls = 'mute';
    if (d.total_pnl === null || d.total_pnl === undefined) {
      pnlTxt = 'No buy prices entered. Profit and loss unavailable';
    } else {
      pnlTxt = (d.total_pnl >= 0 ? '+' : '\u2212') + inr(Math.abs(d.total_pnl)) +
               ' (' + (d.total_pnl_pct >= 0 ? '+' : '') + d.total_pnl_pct + '%) against cost ' +
               inr(d.total_cost);
      pnlCls = d.total_pnl >= 0 ? 'up' : 'down';
    }

    var html = '';

    /* ── Hero ─────────────────────────────────────────────────────────── */
    html +=
      '<section class="pfhero">' +
        '<div class="pfhero-top">' +
          '<div class="pfhero-val">' +
            '<span class="k">Portfolio value</span>' +
            '<span class="v">' + inr(d.total_value) + '</span>' +
            '<span class="s ' + pnlCls + '">' + esc(pnlTxt) + '</span>' +
          '</div>' +
          '<div class="pfhero-score">' +
            scoreDial(d.weighted_score, d.grade) +
          '</div>' +
        '</div>' +
        '<p class="pfhero-say">' + esc(sum.text || '') + '</p>' +
        '<div class="pfactionbar">' +
          ['EXIT', 'REDUCE', 'REVIEW', 'HOLD', 'ADD'].map(function (a) {
            var n = counts[a] || 0;
            return '<div class="pfab ' + ACTION_META[a].cls + (n ? '' : ' zero') + '">' +
                   '<b>' + n + '</b><span>' + ACTION_META[a].label + '</span></div>';
          }).join('') +
        '</div>' +
      '</section>';

    /* ── Actions ──────────────────────────────────────────────────────── */
    var actionable = (d.holdings || []).filter(function (h) {
      var a = (h.advice || {}).action;
      return a === 'EXIT' || a === 'REDUCE' || a === 'REVIEW' || a === 'ADD';
    });

    html += '<section class="psec"><div class="lh"><h3>What to do</h3>' +
            '<span>' + actionable.length + ' of ' + (d.holdings || []).length +
            ' holdings</span></div>';
    html += actionable.length
      ? actionable.map(function (h) { return actionCard(h, flat); }).join('')
      : '<div class="pff good">Nothing is flagged. Every holding passes on ' +
        'current evidence at its current weight.</div>';
    html += '</section>';

    /* ── Charts ───────────────────────────────────────────────────────── */
    html += '<section class="psec"><div class="lh"><h3>Where the money sits</h3>' +
            '<span>By current value</span></div>' + chartDonut(d.sectors || []) + '</section>';

    if (mom.available) {
      var active = chartActive(d.sectors || []);
      if (active) {
        html += '<section class="psec"><div class="lh"><h3>Against the index</h3>' +
          '<span>Nifty 500 weights, ' + esc(mom.benchmark_weights_asof || '') + '</span></div>' +
          '<p class="pfnote">Holding 30% financials is not by itself a bet, because the index ' +
          'already carries roughly that much. This is the difference.</p>' + active + '</section>';
      }
      var quad = chartQuadrant(mom.sectors || []);
      if (quad) {
        html += '<section class="psec"><div class="lh"><h3>Sector momentum</h3>' +
          '<span>Measured ' + esc(mom.measured_at || '') + '</span></div>' +
          '<p class="pfnote">Every NSE sector index against the Nifty 50. Filled circles ' +
          'are sectors you hold, sized by weight. Measured past return, not a forecast.</p>' +
          quad + '</section>';
      }
      html += '<section class="psec"><div class="lh"><h3>Sector detail</h3>' +
        '<span>Your weight against index returns</span></div>' +
        sectorTable(d.sectors || []) + '</section>';
    }

    var qw = chartQualityWeight(d.holdings || [], { max_stock_pct: 15, min_composite: (d.score_bands && d.score_bands.weak) || 40 });
    if (qw) {
      html += '<section class="psec"><div class="lh"><h3>Score against weight</h3>' +
        '<span>The corner that costs money</span></div>' +
        '<p class="pfnote">Bottom right is where losses come from: large positions ' +
        'carrying weak scores.</p>' + qw + '</section>';
    }

    var contrib = chartContribution(d.contributors || []);
    if (contrib) {
      html += '<section class="psec"><div class="lh"><h3>What moved the book</h3>' +
        '<span>Unrealised, in rupees</span></div>' +
        '<p class="pfnote">In rupees rather than percentages: a 40% gain on a small ' +
        'position moves less money than a 9% gain on a large one.</p>' + contrib + '</section>';
    }

    /* ── Ledger ───────────────────────────────────────────────────────── */
    html += '<section class="psec"><div class="lh"><h3>Every holding</h3>' +
      '<span>' + conc.count + ' names \u00B7 effective ' + conc.effective_n + '</span></div>' +
      ledger(d, flat) +
      ((d.failed || []).length
        ? '<div class="ideas-note">Could not analyse: ' +
          d.failed.map(function (f) { return esc(f.symbol) + ' (' + esc(f.error) + ')'; })
            .join(', ') + '</div>'
        : '') +
      '</section>';

    html += '<p class="disc">' + esc(d.disclaimer || '') + '</p>';
    return html;
  }

  /* A dial rather than a number in a box. */
  function scoreDial(score, grade) {
    var v = score === null || score === undefined ? 0 : score;
    var R = 52, C = 2 * Math.PI * R, span = 0.75, off = C * (1 - span * (v / 100));
    return '<svg viewBox="0 0 130 130" class="pfdial" role="img" aria-label="Weighted score ' +
      v + ' out of 100">' +
      '<circle cx="65" cy="65" r="' + R + '" fill="none" stroke="var(--border)" ' +
        'stroke-width="9" stroke-dasharray="' + (C * span) + ' ' + C + '" ' +
        'transform="rotate(135 65 65)" stroke-linecap="round"/>' +
      '<circle cx="65" cy="65" r="' + R + '" fill="none" stroke="var(--text-primary)" ' +
        'stroke-width="9" stroke-dasharray="' + (C * span) + ' ' + C + '" ' +
        'stroke-dashoffset="' + (C * span - C * span * (v / 100)) + '" ' +
        'transform="rotate(135 65 65)" stroke-linecap="round"/>' +
      '<text x="65" y="66" text-anchor="middle" class="pfdial-v">' +
        (score === null || score === undefined ? '\u2014' : v) + '</text>' +
      '<text x="65" y="84" text-anchor="middle" class="pfdial-k">' + esc(grade) + '</text>' +
      '</svg>';
  }

  function actionCard(h, flat) {
    var a = h.advice || {};
    var meta = ACTION_META[a.action] || ACTION_META.HOLD;
    var news = a.news;

    var alts = (a.alternatives || []).length
      ? '<div class="pfalt"><span class="k">Same sector, scoring higher</span>' +
        a.alternatives.map(function (p) {
          return '<span class="pfaltpill"><b>' + esc(p.symbol) + '</b> ' + p.composite +
                 '<i>+' + p.gap + '</i></span>';
        }).join('') + '</div>'
      : '';

    return '<article class="pfact ' + meta.cls + '">' +
      '<div class="pfact-head">' +
        '<span class="pfact-tag">' + meta.label + '</span>' +
        '<span class="pfact-sym">' + esc(h.symbol) + '</span>' +
        '<span class="pfact-meta">' + pct(h.weight_pct) + ' of book \u00B7 score ' +
          (h.composite === null || h.composite === undefined ? '\u2014' : h.composite) +
          ' \u00B7 ' + esc(h.sector || 'sector n/a') + '</span>' +
        '<span class="pfact-conv ' + esc(a.conviction) + '">' + esc(a.conviction) + '</span>' +
      '</div>' +
      '<p class="pfact-say">' + esc(a.headline || '') + '</p>' +
      '<ul class="pfact-why">' +
        (a.reasons || []).map(function (r) { return '<li>' + esc(r) + '</li>'; }).join('') +
      '</ul>' +
      (news ? '<div class="pfnews ' + esc(news.importance) + '">' +
        '<span class="k">' + esc(news.category) + '</span>' + esc(news.headline) +
        (news.pdf && !flat ? ' <a href="' + esc(news.pdf) + '" target="_blank" rel="noopener">filing</a>' : '') +
        '</div>' : '') +
      alts +
      '</article>';
  }

  function ledger(d, flat) {
    return '<div class="pfledger"><div class="pfl-head">' +
      '<span>Holding</span><span>Qty \u00D7 price</span><span>Value</span>' +
      '<span>P&amp;L</span><span>Score</span><span>Call</span></div>' +
      (d.holdings || []).map(function (r) {
        var a = r.advice || {};
        var meta = ACTION_META[a.action] || ACTION_META.HOLD;
        var pnl = (r.pnl_pct === null || r.pnl_pct === undefined) ? '\u2014' :
          '<span class="' + (r.pnl_pct >= 0 ? 'up' : 'down') + '">' +
          (r.pnl_pct >= 0 ? '+' : '') + r.pnl_pct + '%</span>';
        return '<div class="pfl-row">' +
          '<span class="nm">' + esc(r.symbol) +
            '<small>' + esc(r.sector || 'sector n/a') +
            (r.sector_source === 'bundled map' ? ' \u00B7 inferred' : '') +
            ' \u00B7 ' + pct(r.weight_pct) + '</small></span>' +
          '<span class="mono">' + r.qty + ' \u00D7 \u20B9' +
            Number(r.price).toLocaleString('en-IN') + '</span>' +
          '<span class="mono">' + inrShort(r.value) + '</span>' +
          '<span class="mono">' + pnl + '</span>' +
          '<span class="mono sc' + (r.composite >= 72 ? ' hi' : r.composite < 40 ? ' lo' : '') +
            '">' + (r.composite === null || r.composite === undefined ? '\u2014' : r.composite) +
            '</span>' +
          '<span class="pftag ' + meta.cls + '">' + meta.label + '</span>' +
          '</div>';
      }).join('') + '</div>';
  }

  /* The mark, base64'd.

     The report is a single file with no network — that is the whole point of
     it — so a <img src="altaha-logo.png"> would render as a broken icon the
     moment the file is emailed to somebody. 79x72, quantised, ~6KB of text:
     small enough to carry, large enough to print at 34px without softening. */
  var MARK = 'data:image/png;base64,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';

  var reportBound = false;
  function bindReport() {
    if (reportBound) return;          // buttons live outside #pf_report and survive re-renders
    reportBound = true;
    var full = $('pf_full');
    if (full) full.addEventListener('click', function () { setFull(!fullOpen, 'button'); });
    var story = $('pf_storybtn');
    if (story) story.addEventListener('click', function () { setStory(!storyOpen); });
    var btn = $('pf_dl');
    if (btn) btn.addEventListener('click', downloadReport);
    var pr = $('pf_print');
    if (pr) pr.addEventListener('click', printReport);
  }

  /* ── Shareable report ───────────────────────────────────────────────────
     A single self-contained HTML file: styles inline, charts already SVG, no
     network dependency. It opens in any browser, prints cleanly to PDF, and
     can be sent as an attachment. No server-side PDF library needed, and no
     native print dialog appearing without warning the way Save as PDF used
     to on the Screener. */

  function reportDocument(d) {
    if (window.PortfolioIntelligence && d.intelligence_version) return window.PortfolioIntelligence.exportHTML(d, collectStyles());
    var when = new Date().toLocaleString('en-IN',
      { dateStyle: 'medium', timeStyle: 'short' });
    var body = buildReport(d, true);
    var css = collectStyles();

    // data-theme="light": a printout is always the light palette. The live
    // tokens.css is linked by absolute URL so the tokens and the fonts load
    // in the new window; the copied rules below carry the file offline.
    return '<!DOCTYPE html><html lang="en" data-theme="light"><head><meta charset="utf-8">' +
      '<meta name="viewport" content="width=device-width,initial-scale=1">' +
      '<title>Altaha Portfolio Review, ' + when + '</title>' +
      '<link rel="stylesheet" href="' + esc(tokensURL()) + '">' +
      '<style>' + css + '</style></head><body><div class="wrap">' +
      '<header class="rpt-head">' +
        '<div class="rpt-brand"><img class="rpt-mark" src="' + MARK + '" alt="">' +
          '<span>Altaha <i>Screener</i></span></div>' +
        '<div class="rpt-sub">Portfolio Review</div>' +
        '<div class="rpt-when">Generated ' + esc(when) + '</div>' +
      '</header>' + body +
      '<footer class="rpt-foot">Generated by Altaha Screener. Scores are ' +
      'computations from public data using disclosed formulas. Markets carry ' +
      'risk of loss.</footer>' +
      '</div></body></html>';
  }

  function tokensURL() {
    try { return new URL('tokens.css', location.href).href; } catch (e) { return 'tokens.css'; }
  }

  /* Pull the live stylesheets so the saved file looks like the site. Same-origin
     sheets expose cssRules; anything that throws is skipped rather than
     breaking the export. */
  function collectStyles() {
    var out = [];
    for (var i = 0; i < document.styleSheets.length; i++) {
      try {
        var rules = document.styleSheets[i].cssRules;
        for (var j = 0; j < rules.length; j++) {
          // @font-face is left to the linked tokens.css: a copied rule keeps
          // its relative url() and, in a saved file, would point at nothing
          // and still win over the linked one.
          if (rules[j].type === 5) continue;
          out.push(rules[j].cssText);
        }
      } catch (e) { /* cross-origin sheet, skip */ }
    }
    out.push(
      'body{margin:0;padding:34px 20px;background:var(--surface);color:var(--text-primary);' +
        'font-family:var(--font-sans);line-height:var(--lh-body)}' +
      '.wrap{max-width:860px;margin:0 auto}' +
      '.rpt-head{border-bottom:2px solid var(--border-strong);padding-bottom:16px;margin-bottom:28px}' +
      '.rpt-brand{font-family:var(--font-display);font-size:var(--fs-h1);letter-spacing:var(--ls-heading);' +
        'display:flex;align-items:center;gap:11px}' +
      '.rpt-brand i{color:var(--text-secondary);font-style:italic}' +
      '.rpt-mark{height:34px;width:auto;display:block}' +
      '.rpt-sub{font-size:var(--fs-label);letter-spacing:var(--ls-label);text-transform:uppercase;' +
        'color:var(--text-muted);margin-top:6px}' +
      '.rpt-when{font-size:var(--fs-label);color:var(--text-muted);margin-top:3px}' +
      '.rpt-foot{margin-top:36px;padding-top:14px;border-top:1px solid var(--border);' +
        'font-size:var(--fs-label);color:var(--text-muted)}' +
      '@media print{body{padding:0}.psec,.pfact,.pfhero{break-inside:avoid}' +
        '.pfact,.pfhero,.pfledger{page-break-inside:avoid}}');
    return out.join('\n');
  }

  function downloadReport() {
    if (!state.report) { note('Run an analysis first.', 'warn'); return; }
    var blob = new Blob([reportDocument(state.report)], { type: 'text/html;charset=utf-8' });
    var a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = 'altaha-portfolio-review-' +
      new Date().toISOString().slice(0, 10) + '.html';
    a.click();
    setTimeout(function () { URL.revokeObjectURL(a.href); }, 1500);
    note('Report saved. Open it in any browser, or attach it to a message.', 'good');
  }

  function printReport() {
    if (!state.report) { note('Run an analysis first.', 'warn'); return; }
    var w = window.open('', '_blank');
    if (!w) { note('Your browser blocked the popup. Allow it and try again.', 'warn'); return; }
    w.document.write(reportDocument(state.report));
    w.document.close();
    // Let the SVG lay out before the print dialog measures the page.
    setTimeout(function () { w.focus(); w.print(); }, 700);
  }

  function fmtMeasured(b) {
    if (b.rule === 'min_holdings') return b.measured + ' vs ' + b.limit + ' min';
    if (b.rule === 'min_composite') return b.measured + ' vs ' + b.limit + ' floor';
    if (b.rule === 'review_drawdown') return b.measured + '% vs ' + b.limit + '%';
    return Number(b.measured).toFixed(1) + '% vs ' + Number(b.limit).toFixed(0) + '% cap';
  }

  function stat(label, value, tip) {
    return '<div class="pfstat"' + (tip ? ' title="' + esc(tip) + '"' : '') + '>' +
           '<span class="k">' + esc(label) + '</span>' +
           '<span class="v">' + esc(value === null || value === undefined ? '\u2014' : value) +
           '</span></div>';
  }

  function sectorTable(sectors) {
    return '<div class="pfsectbl"><div class="pfst-head">' +
      '<span>Sector</span><span>You</span><span>Index</span><span>Active</span>' +
      '<span>3M vs Nifty</span><span>State</span></div>' +
      sectors.map(function (s) {
        var rel = s.relative && s.relative['3M'];
        return '<div class="pfst-row">' +
          '<span class="nm">' + esc(s.sector) + '<small>' + s.count + ' holding' +
            (s.count === 1 ? '' : 's') + (s.index_name ? ' \u00B7 ' + esc(s.index_name) : '') +
            '</small></span>' +
          '<span>' + pct(s.weight_pct) + '</span>' +
          '<span class="mute">' + (s.benchmark_weight_pct !== null ? pct(s.benchmark_weight_pct) : '\u2014') + '</span>' +
          '<span class="' + (s.active_weight_pct > 0 ? 'up' : s.active_weight_pct < 0 ? 'down' : '') + '">' +
            (s.active_weight_pct === null || s.active_weight_pct === undefined ? '\u2014' :
             (s.active_weight_pct > 0 ? '+' : '') + s.active_weight_pct.toFixed(1)) + '</span>' +
          '<span class="' + (rel > 0 ? 'up' : rel < 0 ? 'down' : '') + '">' +
            (rel === null || rel === undefined ? '\u2014' : (rel > 0 ? '+' : '') + rel.toFixed(1) + '%') + '</span>' +
          '<span class="pfstate ' + esc(String(s.state || '').toLowerCase()) + '">' +
            esc(s.state || '\u2014') + '</span>' +
        '</div>';
      }).join('') + '</div>';
  }

  function holdingRow(r, d, pol) {
    var breach = r.weight_pct > pol.max_stock_pct ||
                 (r.composite !== null && r.composite < pol.min_composite);
    var pnl = (r.pnl_pct === null || r.pnl_pct === undefined) ? '' :
      '<span class="' + (r.pnl_pct >= 0 ? 'up' : 'down') + '">' +
      (r.pnl_pct >= 0 ? '+' : '') + r.pnl_pct + '%</span>';

    var peers = (r.peers && r.peers.length)
      ? 'Sector peers by score: ' + r.peers.map(function (p) {
          return '<b>' + esc(p.symbol) + '</b> ' + (p.composite === null ? '\u2014' : p.composite);
        }).join(', ')
      : esc(d.peers_note || 'No same-sector peers in the last scan.');

    return '<details class="pfh' + (breach ? ' breach' : '') + '"><summary>' +
      '<span class="sym">' + esc(r.symbol) + '<small>' + esc(r.sector || 'sector n/a') +
        (r.sector_source === 'bundled map' ? ' \u00B7 inferred' : '') +
        ' \u00B7 ' + pct(r.weight_pct) + ' of book</small></span>' +
      '<span class="m">' + r.qty + ' \u00D7 \u20B9' +
        Number(r.price).toLocaleString('en-IN') + '</span>' +
      '<span class="m">' + pnl + '</span>' +
      '<span class="setup">' + esc(r.setup || '\u2014') + '</span>' +
      '<span class="comp' + (r.composite >= 72 ? ' hi' : r.composite < 40 ? ' lo' : '') + '">' +
        (r.composite === null || r.composite === undefined ? '\u2014' : r.composite) + '</span>' +
      '</summary><div class="body">' +
        '<div class="pfpeer">Value ' + inr(r.value) +
          (r.cost !== null && r.cost !== undefined ? ' \u00B7 cost ' + inr(r.cost) : '') +
          ' \u00B7 Technical ' + (r.technical === null ? '\u2014' : r.technical) +
          ' \u00B7 Fundamental ' + (r.fundamental === null ? '\u2014' : r.fundamental) +
          (r.horizon && r.horizon !== '\u2014' ? ' \u00B7 typical hold ' + esc(r.horizon) : '') +
          '. The full ledger is in the Screener</div>' +
        '<div class="pfpeer">' + peers + '</div>' +
      '</div></details>';
  }

  /* ── 9. EXPORT ──────────────────────────────────────────────────────────── */

  function csvCell(v) {
    if (v === null || v === undefined) return '';
    var s = String(v);
    if (/^[=+\-@\t\r]/.test(s)) s = "'" + s;
    if (/[",\n\r]/.test(s)) s = '"' + s.replace(/"/g, '""') + '"';
    return s;
  }

  function exportCSV() {
    var d = state.report;
    if (!d) { note('Run an analysis first.', 'warn'); return; }
    var lines = [['Symbol', 'Sector', 'Qty', 'Price', 'Value', 'Cost',
                  'BuyDate', 'PnL', 'PnL%', 'Weight%', 'Score', 'Setup'].join(',')];
    (d.holdings || []).forEach(function (r) {
      lines.push([
        csvCell(r.symbol), csvCell(r.sector || ''), r.qty, r.price, r.value,
        r.cost === null ? '' : r.cost, csvCell(r.buy_date || ''),
        r.pnl === null ? '' : r.pnl, r.pnl_pct === null ? '' : r.pnl_pct,
        r.weight_pct, r.composite === null ? '' : r.composite,
        csvCell(r.setup || '')
      ].join(','));
    });
    var blob = new Blob([lines.join('\n')], { type: 'text/csv;charset=utf-8' });
    var a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = 'altaha-portfolio-' + new Date().toISOString().slice(0, 10) + '.csv';
    a.click();
    URL.revokeObjectURL(a.href);
  }

  function exportHoldingsCSV() {
    if (state.report) { exportCSV(); return; }
    var F = figures();
    var rows = F.rows.filter(function (f) { return f.r.symbol; });
    if (!rows.length) { note('Add at least one holding before exporting.', 'warn'); closeManage(); return; }
    var lines = [['Symbol', 'Qty', 'AvgCost', 'BuyDate', 'LivePrice', 'Value', 'PnL'].join(',')];
    rows.forEach(function (f) {
      lines.push([
        csvCell(f.r.symbol), f.qty || '', f.buy === null ? '' : f.buy, csvCell(f.r.date || ''),
        f.ltp === null ? '' : f.ltp, f.value === null ? '' : f.value.toFixed(2),
        f.pl === null ? '' : f.pl.toFixed(2)
      ].join(','));
    });
    var blob = new Blob([lines.join('\n')], { type: 'text/csv;charset=utf-8' });
    var a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = 'altaha-holdings-' + new Date().toISOString().slice(0, 10) + '.csv';
    a.click();
    URL.revokeObjectURL(a.href);
    closeManage();
    note('Exported ' + rows.length + ' holdings to CSV.', 'good');
  }

  /* ── 10. INIT ───────────────────────────────────────────────────────────── */

  /* One empty row, and nothing left on the page describing the list that
     was there: not its report, its story or its plan. */
  function emptyTable() {
    state.rows = []; state.activeName = null; state.report = null; boardAnimated = false;
    // A review still running is of the list that has just gone: without this
    // its report was drawn under an empty table a few seconds later.
    state.request += 1;
    clearTimeout(state.pollTimer);
    setBusy(false, '');
    try { localStorage.removeItem(DRAFT_KEY); } catch (e) {}
    var flt = $('pf_filter'); if (flt) flt.value = '';
    setLedgerCollapsed(false);
    addRow(); refreshSaved(); clearNote();
    var rep = $('pf_report'); if (rep) rep.style.display = 'none';
    var act = $('pf_reportact'); if (act) act.style.display = 'none';
    if (window.PortfolioXRay) window.PortfolioXRay.destroy($('pf_xray'));
    if (window.PortfolioStory) window.PortfolioStory.destroy($('pf_story'));
    if (window.PortfolioPlan) window.PortfolioPlan.destroy($('pf_plan'));
    var fb = $('pf_fullbar'); if (fb) fb.hidden = true;
  }

  function init() {
    if (!$('pf_rows')) return;

    // Whatever was on the screen last time comes back. Start with one empty
    // row, not three pre-filled samples: sample rows made users unsure whether
    // to edit or replace them.
    if (!state.rows.length) {
      var draft = readDraft();
      if (draft.length) state.rows = draft;
    }
    // Unless it was an account's list and that account is not the one here:
    // decided before anything is drawn, so it is never on the screen at all.
    var gone = whyStale();
    if (gone) forgetList();
    if (!state.rows.length) addRow();

    $('pf_addrow').addEventListener('click', function () {
      // The new line is at the bottom of a list that may be long: bring it to
      // the reader and put the cursor in it.
      setLedgerCollapsed(false);
      var flt = $('pf_filter');
      if (flt && flt.value) { flt.value = ''; applyRowFilter(); }
      if (!addRow()) return;
      var rows = document.querySelectorAll('#pf_rows .pfrow');
      var last = rows[rows.length - 1];
      if (!last) return;
      last.scrollIntoView({ block: 'center', behavior: still() ? 'auto' : 'smooth' });
      var input = last.querySelector('.pf_sym');
      if (input) input.focus({ preventScroll: true });
    });
    $('pf_go').addEventListener('click', analyse);

    $('pf_file').addEventListener('change', function (ev) {
      var f = ev.target.files && ev.target.files[0];
      if (!f) return;
      var reader = new FileReader();
      reader.onload = function () { ingestText(String(reader.result), f.name); };
      reader.onerror = function () { note('That file could not be read.', 'warn'); };
      reader.readAsText(f);
      ev.target.value = '';
    });

    // Paste straight from a broker's web page. The clipboard carries the
    // table as tab-separated text, which the same parser handles.
    var paste = $('pf_paste');
    if (paste) {
      paste.addEventListener('paste', function (ev) {
        var text = (ev.clipboardData || window.clipboardData).getData('text');
        if (!text || !text.trim()) return;
        ev.preventDefault();
        ingestText(text, 'pasted table');
        paste.value = '';
      });
    }

    $('pf_tmpl').href = 'data:text/csv;charset=utf-8,' + encodeURIComponent(
      'Symbol,Quantity,BuyPrice,BuyDate\n' +
      'RELIANCE,10,2450,2024-06-14\n' +
      'TCS,5,3900,2024-08-02\n' +
      'HDFCBANK,15,,\n');

    var upload = $('pf_upload');
    if (upload) upload.addEventListener('click', function () { $('pf_file').click(); });

    // 1-Click Try Sample Portfolio (with realistic Indian buy prices & LTCG/STCG buy dates)
    var sampleBtn = $('pf_sample');
    if (sampleBtn) sampleBtn.addEventListener('click', function () {
      var daysAgo = function (d) {
        var dt = new Date(Date.now() + 330 * 60000 - d * 86400000);
        return dt.toISOString().slice(0, 10);
      };
      var sample = [
        { symbol: 'HDFCBANK', qty: 180, buy: 1480, date: daysAgo(460) },  // >1yr LTCG winner + overweight
        { symbol: 'RELIANCE', qty: 140, buy: 1280, date: daysAgo(410) },  // >1yr LTCG winner
        { symbol: 'HAL',      qty: 42,  buy: 3950, date: daysAgo(346) },  // 20 days to LTCG Tax Clock!
        { symbol: 'TCS',      qty: 45,  buy: 3980, date: daysAgo(210) },  // STCL Tax-Loss Harvest candidate
        { symbol: 'TRENT',    qty: 28,  buy: 5850, date: daysAgo(155) },  // High-beta growth
        { symbol: 'BAJFINANCE', qty: 140, buy: 760, date: daysAgo(352) }, // 14 days to LTCG Tax Clock!
        { symbol: 'SUNPHARMA', qty: 70, buy: 1490, date: daysAgo(495) },  // Defensive pharma
        { symbol: 'TATASTEEL', qty: 600, buy: 168, date: daysAgo(290) }   // Cyclical metals
      ];
      var fork = $('pf_fork');
      if (fork) fork.style.display = 'none';
      try { localStorage.setItem(FORK_KEY, 'has'); } catch (e) {}
      state.activeName = null;
      applyImport(sample, 'sample Indian portfolio', { symbol: 0, qty: 1, buy: 2, date: 3 }, 0);
      if (window.AltahaTrack) window.AltahaTrack('portfolio_sample_loaded', { holdings: sample.length });
      analyse();
    });

    // 1-Click CDSL / NSDL / MFCentral CAS PDF Importer (decrypted strictly in memory)
    var casBtn = $('pf_cas_btn'), casBox = $('pf_cas_box'), casGo = $('pf_cas_go'),
        casCancel = $('pf_cas_cancel'), casFile = $('pf_cas_file'), casPass = $('pf_cas_pass'), casErr = $('pf_cas_err');
    if (casBtn && casBox) {
      casBtn.addEventListener('click', function () {
        casBox.hidden = !casBox.hidden;
        if (!casBox.hidden && casFile) casFile.focus();
      });
    }
    if (casCancel && casBox) casCancel.addEventListener('click', function () { casBox.hidden = true; });
    if (casGo && casFile) {
      casGo.addEventListener('click', function () {
        var f = casFile.files && casFile.files[0];
        if (!f) { if (casErr) casErr.textContent = 'Pick a CDSL, NSDL or MFCentral CAS PDF file first.'; return; }
        if (f.size > 8 * 1024 * 1024) { if (casErr) casErr.textContent = 'PDF is larger than 8 MB.'; return; }
        if (casErr) casErr.textContent = '';
        casGo.disabled = true; casGo.textContent = 'Reading PDF…';
        var reader = new FileReader();
        reader.onload = function () {
          var b64 = String(reader.result || '').split(',').pop() || '';
          fetchJSON(API + '/portfolio/cas/parse', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ pdf_base64: b64, password: casPass ? casPass.value : '' })
          }, 30000).then(function (d) {
            casGo.disabled = false; casGo.textContent = 'Read CAS PDF';
            var eqs = (d && d.equities) || [];
            if (!eqs.length) {
              if (casErr) casErr.textContent = 'No equity holdings found in that CAS PDF (or password did not match).';
              return;
            }
            var parsed = eqs.map(function (h) {
              return { symbol: h.symbol || h.isin || '', raw: h.name || h.symbol || '', qty: h.qty, buy: h.avg_price || h.price || null, date: null };
            });
            casBox.hidden = true;
            if (casPass) casPass.value = '';
            casFile.value = '';
            finishImport(parsed, 'CAS PDF', { symbol: 0, qty: 1, buy: 2 });
          }).catch(function (err) {
            casGo.disabled = false; casGo.textContent = 'Read CAS PDF';
            if (casErr) casErr.textContent = (err && err.message) || 'Could not parse that CAS PDF.';
          });
        };
        reader.onerror = function () {
          casGo.disabled = false; casGo.textContent = 'Read CAS PDF';
          if (casErr) casErr.textContent = 'Could not read that file.';
        };
        reader.readAsDataURL(f);
      });
    }

    $('pf_save').addEventListener('click', saveCurrent);
    $('pf_delete').addEventListener('click', deleteSaved);
    if ($('pf_rename')) $('pf_rename').addEventListener('click', renameSaved);
    if ($('pf_export_quick')) $('pf_export_quick').addEventListener('click', exportHoldingsCSV);
    $('pf_saved').addEventListener('change', function () { loadSaved(this.value); });
    $('pf_clear').addEventListener('click', function () {
      if (!confirm('Clear all rows?')) return;
      emptyTable();
      closeManage();
      queueAccountSave();
      note('All holdings cleared.', 'good');
    });
    var exp = $('pf_export');
    if (exp) exp.addEventListener('click', exportCSV);

    // Click-outside & Escape auto-close for the animated Manage Portfolio popover
    document.addEventListener('click', function (ev) {
      var mg = $('pf_manage');
      if (mg && mg.open && !mg.contains(ev.target)) mg.open = false;
    });
    document.addEventListener('keydown', function (ev) {
      if (ev.key === 'Escape') closeManage();
    });

    // Holdings live filter & 1-click collapse toggle
    var fltInp = $('pf_filter');
    if (fltInp) fltInp.addEventListener('input', applyRowFilter);
    var togBtn = $('pf_ledger_toggle');
    if (togBtn) {
      togBtn.addEventListener('click', function () {
        var sec = $('pf_ledger_sec');
        setLedgerCollapsed(!(sec && sec.classList.contains('is-collapsed')));
      });
    }

    var policy = readPolicy() || {};
    var panel = el('details','pi-policy');
    panel.innerHTML = '<summary>Your portfolio policy</summary><div class="pi-policy-grid">'+[
      ['max_stock_pct','Maximum stock weight %',15,2,100],['max_sector_pct','Maximum sector weight %',35,5,100],
      ['min_composite','Minimum Altaha Score',40,0,100],['review_drawdown','Review drawdown %',25,5,90],
      ['min_holdings','Minimum effective holdings',8,1,50],['max_unclassified_pct','Maximum unclassified %',20,0,100]
    ].map(function(p){return '<label>'+p[1]+'<input type="number" data-pf-policy="'+p[0]+'" min="'+p[3]+'" max="'+p[4]+'" value="'+esc(policy[p[0]] === undefined ? p[2] : policy[p[0]])+'"></label>';}).join('')+'</div>';
    $('pf_rows').parentElement.insertBefore(panel,$('pf_rows').nextSibling);
    wireFork();
    refreshSaved();
    renderRows();
    if (gone) sayWhyGone(gone);
    paintAccount();
    serverLoad();
    // Who is signed in has changed, or has just become known: the list on the
    // screen and the named ones offered are both decided by that.
    window.addEventListener('altaha-auth', function () {
      sweep(); refreshSaved(); paintAccount(); serverLoad();
    });
  }

  /* ── 5a. THE FORK ─────────────────────────────────────────────────────────
     This page reviews holdings somebody already owns. Arriving with none, the
     honest answer is not an empty table with an Analyse button under it — it
     is that the review is not the page they need yet, and where the right one
     is. Asked once and remembered, and never asked at all of somebody who
     already has rows. */

  function wireFork() {
    var fork = $('pf_fork');
    if (!fork) return;

    var decided = '';
    try { decided = localStorage.getItem(FORK_KEY) || ''; } catch (e) {}
    var hasRows = state.rows.some(function (r) { return r.symbol; });
    if (decided || hasRows) return;      // nothing to ask

    fork.style.display = 'flex';

    function settle(answer) {
      try { localStorage.setItem(FORK_KEY, answer); } catch (e) {}
      fork.style.display = 'none';
    }

    $('pf_fork_yes').addEventListener('click', function () {
      settle('has');
      var first = document.querySelector('#pf_rows .pf_sym');
      if (first) first.focus();
    });

    $('pf_fork_no').addEventListener('click', function () {
      settle('not');
      if (window.AltahaNav && typeof window.AltahaNav.go === 'function') {
        window.AltahaNav.go('planner', null, true);
      } else {
        location.hash = '#planner';
      }
      // After the tab has swapped, put them at the questions rather than at
      // the top of a page they then have to search. The questions are the
      // planner's last tab now, so that tab is opened before it is scrolled to.
      if (window.AltahaPlanner) window.AltahaPlanner.open('risk');
      setTimeout(function () {
        var target = $('riskprofile');
        if (target) target.scrollIntoView({ block: 'start', behavior: 'smooth' });
      }, 220);
    });
  }

  /* ── 5b. THE ACCOUNT ──────────────────────────────────────────────────────
     Saving to localStorage keeps a portfolio on one browser. Saving to an
     account keeps it on the person. This panel is the whole difference, and
     it stays out of the way entirely for anyone signed out — the portfolio
     tools work exactly as they did, because a screener that demands a login
     before it will do arithmetic is a screener people leave. */

  function serverSave(silent) {
    if (!tokened()) return Promise.resolve(false);
    // Every way of saving comes through here, so this is where a list another
    // account left in this browser is stopped. See "Whose list this is".
    if (sweep()) return Promise.resolve(false);
    if (unconfirmed()) {
      say('Still checking who is signed in. Try again in a moment.', 'warn');
      return Promise.resolve(false);
    }
    var holdings = collect().map(function (h) {
      return { symbol: h.symbol, qty: h.qty, avg_price: h.buy_price, buy_date: h.buy_date };
    });
    var sent = signature(collect());
    return window.AltahaAuth.fetch('/me/portfolio', {
      method: 'PUT', body: JSON.stringify({ holdings: holdings })
    }).then(function (r) { return r.ok ? r.json() : null; })
      .then(function (d) {
        // "silent" means do not announce a success. It never meant hide a
        // failure: for two releases a blocked PUT returned false here and the
        // page went on looking exactly as if the save had worked.
        if (!d) { say('Saved in this browser, but not to your account. Try again in a moment.', 'warn'); return false; }
        if (window.AltahaTrack) {
          window.AltahaTrack('portfolio_saved',
            { holdings: d.saved, destination: 'account' });
        }
        markSynced(sent);
        if (!silent) {
          say(d.saved + ' holding' + (d.saved === 1 ? '' : 's') +
              ' saved to your account. The daily email uses this list.', 'good');
        }
        paintAccount();
        return true;
      }).catch(function () {
        say('Could not reach your account to save that. It is still in this browser.', 'warn');
        return false;
      });
  }

  /* ── One portfolio on every computer ─────────────────────────────────────
     Signed in, the ACCOUNT's copy is the portfolio. It used to be pulled only
     into an empty table and pushed only when Save was pressed, so a second
     computer that already held an older list kept showing it for ever, and
     an edit made without pressing Save never left the machine it was typed
     on. Now:
       · every change is sent to the account a moment after it is made
       · on load, on sign-in and whenever the tab is looked at again, the
         account's copy replaces this browser's, UNLESS this browser has a
         change it has not yet managed to send, which is newer and is sent
     What this browser last agreed with the account on is remembered, which
     is how "an unsent change" is told from "an old copy". */
  var SYNC_KEY = 'altaha-portfolio-synced';
  var saveTimer = null, lastPull = 0;

  function signature(list) {
    return JSON.stringify((list || []).map(function (h) {
      return [String(h.symbol).toUpperCase(), Number(h.qty),
              h.buy_price == null ? null : Number(h.buy_price), h.buy_date || null];
    }).sort(function (x, y) { return x[0] < y[0] ? -1 : x[0] > y[0] ? 1 : 0; }));
  }
  function me() {
    var u = window.AltahaAuth && window.AltahaAuth.user && window.AltahaAuth.user();
    return (u && u.email) || '';
  }
  function readSynced() {
    try { return JSON.parse(localStorage.getItem(SYNC_KEY) || 'null') || {}; } catch (e) { return {}; }
  }
  function markSynced(sig) {
    try { localStorage.setItem(SYNC_KEY, JSON.stringify({ who: me(), sig: sig, out: outMark() })); } catch (e) {}
  }
  /* A row with a symbol and no quantity yet is somebody mid-sentence. */
  function midEdit() {
    return state.rows.some(function (r) { return r.symbol && !(Number(r.qty) > 0); });
  }

  /* ── Whose list this is ───────────────────────────────────────────────────
     Once the list in this browser has agreed with an account it is that
     ACCOUNT's copy, not the browser's, and markSynced() records whose. It
     used to outlive the session it came from. Signing out left it on the
     screen for whoever sat down next, and the next account to sign in with
     nothing saved was handed it by the rule below written for a list typed
     signed out ("an account with nothing saved takes what this browser
     holds"). One reader's holdings ended up saved under another reader's
     email, and in that reader's daily email. So the list leaves with its
     account:
       · its account signed out of this browser: it goes
       · somebody else is signed in: it goes, and is never sent
       · the session simply lapsed: it goes, unless it holds a change the
         account never received, which is kept for its owner to send
     A list typed signed out has no owner. It is whoever is sitting here's,
     and still goes to the first account that signs in. */
  function tokened() { return !!(window.AltahaAuth && window.AltahaAuth.authed()); }
  /* Changes each time somebody signs out of this browser on purpose (auth.js).
     Compared for a change, never as a time: a clock that is put back must not
     make a reader's own list look older than their last sign-out. */
  function outMark() {
    return (window.AltahaAuth && window.AltahaAuth.signOutMark && window.AltahaAuth.signOutMark()) || '';
  }

  /* '' while the list is this reader's to see, otherwise why it is not. */
  function whyStale() {
    var synced = readSynced(), who = synced.who || '';
    if (!who) return '';
    if (tokened() && me() && me() !== who) return 'other';
    if (outMark() !== (synced.out || '')) return 'out';
    // Signed in as its own account, or not yet told as whom. Not known is
    // asked again when /auth/me answers, and unconfirmed() keeps the list
    // from being saved anywhere meanwhile.
    if (tokened()) return '';
    return signature(collect()) === synced.sig ? 'lapsed' : '';
  }
  function unconfirmed() {
    var who = readSynced().who || '';
    return !!who && tokened() && who !== me();
  }
  function forgetList() {
    state.rows = []; state.activeName = null;
    try { localStorage.removeItem(DRAFT_KEY); localStorage.removeItem(SYNC_KEY); } catch (e) {}
  }
  /* Said once, where the list was: a portfolio that vanishes without a word
     reads as a portfolio that was lost. Nothing is said to somebody signing
     straight back in, whose own list is already on its way from the account. */
  function sayWhyGone(why) {
    if (why === 'other') {
      note('This browser was showing another account\'s portfolio, so it has been taken off the screen. Nothing was copied to this account.', '');
    } else if (!tokened()) {
      note('You are signed out, so your account\'s portfolio is no longer shown on this browser. Sign in to see it again.', '');
    }
  }
  function sweep() {
    var why = whyStale();
    if (!why) return false;
    forgetList();
    emptyTable();
    sayWhyGone(why);
    return true;
  }
  function queueAccountSave() {
    if (!window.AltahaAuth || !window.AltahaAuth.authed() || !me()) return;
    clearTimeout(saveTimer);
    saveTimer = setTimeout(function () {
      var synced = readSynced();
      if (midEdit() || synced.who !== me()) return;        // first agree with the account, then follow it
      if (signature(collect()) !== synced.sig) serverSave(true);
    }, 1500);
  }

  function serverLoad() {
    if (!window.AltahaAuth || !window.AltahaAuth.authed()) return;
    lastPull = Date.now();
    window.AltahaAuth.fetch('/me/portfolio')
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (d) {
        if (!d || !Array.isArray(d.holdings) || !me()) return;
        sweep();      // before anything here is compared with, or sent to, this account
        var server = d.holdings.map(function (h) {
          return { symbol: h.symbol, qty: h.qty, buy_price: h.avg_price, buy_date: h.buy_date || null };
        });
        var theirs = signature(server), mine = signature(collect()), synced = readSynced();
        if (theirs === mine) { markSynced(theirs); paintAccount(); return; }
        if (midEdit()) return;
        // A change made here that the account has not had yet is the newer one.
        if (synced.who === me() && synced.sig !== mine) { serverSave(true); return; }
        // An account with nothing saved takes what this browser holds. After
        // the sweep above that is a list typed signed out or this account's
        // own, never one another account left here.
        if (!server.length) { if (collect().length) serverSave(true); return; }
        state.rows = d.holdings.slice(0, MAX_ROWS).map(function (h) {
          return { symbol: h.symbol, qty: String(h.qty),
                   buy: h.avg_price == null ? '' : String(h.avg_price), date: h.buy_date || '' };
        });
        markSynced(theirs);
        window.dispatchEvent(new CustomEvent('altaha-portfolio-ready'));
        renderRows();
        saveDraft();
        // "Do you already hold stocks?" was asked of an empty table. It is
        // not a question to leave above the holdings that have just arrived.
        var fork = $('pf_fork'); if (fork) fork.style.display = 'none';
        note('Loaded ' + d.holdings.length + ' holding' +
             (d.holdings.length === 1 ? '' : 's') + ' from your account.', 'good');
        paintAccount();
      }).catch(function () {});
  }
  /* Another computer may have changed the list while this tab sat open. */
  function pullIfStale() {
    if (document.visibilityState === 'visible' && Date.now() - lastPull > 20000) serverLoad();
  }
  // Guarded: the import tests load this file against a bare document.
  if (typeof document.addEventListener === 'function') document.addEventListener('visibilitychange', pullIfStale);
  if (typeof window.addEventListener === 'function') window.addEventListener('focus', pullIfStale);

  /* The last thing this panel said, kept outside the markup it is rendered
     into. serverSave() repaints the panel on success, which threw away the
     message the button had just written — so the button announced what it was
     doing, saved, and fell silent again, which looks exactly like a button
     that does nothing. */
  var acctMsg = { text: '', kind: '' };

  function say(msg, kind) {
    acctMsg = { text: msg || '', kind: kind || '' };
    var n = $('pf_acctnote');
    if (n) {
      n.textContent = acctMsg.text;
      n.className = 'pfacct-note' + (acctMsg.kind ? ' ' + acctMsg.kind : '');
    }
    note(msg, kind);
  }

  function paintAccount() {
    var box = $('pf_account');
    if (!box) return;
    var user = window.AltahaAuth && window.AltahaAuth.user();

    // This line sat above the box reading "Saved in this browser — sign in",
    // directly on top of a box reading "Signed in as ...". Two sentences
    // contradicting each other is worse than either being wrong alone.
    var lede = $('pf_lede');
    if (lede) {
      lede.innerHTML = user
        ? 'Your holdings against their scores, sectors and exposures. ' +
          'Press <b>Save</b> to keep this list on your account.'
        : 'Your holdings against their scores, sectors and exposures. Saved in ' +
          'this browser. <a href="signin.html">Sign in</a> to keep them on your account.';
    }

    if (!user) {
      box.innerHTML = '<div class="pfacct"><b>Keep this portfolio</b>' +
        '<span>Saved to your account instead of this browser, plus one email ' +
        'after the close.</span>' +
        '<a class="pfbtn" href="signin.html">Sign in with email</a></div>';
      return;
    }
    // One slim strip, not a panel: who is signed in, that saving goes to the
    // account, and the daily email. It used to take a third of a laptop
    // screen above the holdings it was about.
    var initial = String(user.email || '?').charAt(0).toUpperCase();
    box.innerHTML = '<div class="pfacct on">' +
      '<span class="pfacct-av" aria-hidden="true">' + esc(initial) + '</span>' +
      '<span class="pfacct-who"><b>Signed in as ' + esc(user.email) + '</b>' +
      '<span>Saving stores this list on your account.</span></span>' +
      '<label class="pfacct-opt pfacct-switch"><input type="checkbox" role="switch" id="pf_digest"' +
      (user.digest_opt_in ? ' checked' : '') + '><i aria-hidden="true"></i> Daily portfolio email</label>' +
      '<button class="pfbtn ghost" type="button" id="pf_sendtest">Send today\'s email</button>' +
      // The answer used to be written to the note beside the holdings table,
      // several screens below this button. Pressing it looked like pressing a
      // dead button, which is how a working feature gets reported as broken.
      '<p class="pfacct-note' + (acctMsg.kind ? ' ' + acctMsg.kind : '') +
        '" id="pf_acctnote" role="status" aria-live="polite">' + esc(acctMsg.text) + '</p>' +
      '</div>';



    var opt = $('pf_digest');
    if (opt) opt.addEventListener('change', function () {
      var on = this.checked;
      window.AltahaAuth.fetch('/me/digest/settings', {
        method: 'POST', body: JSON.stringify({ opt_in: on })
      }).then(function (r) {
        // Refused (the daily email is part of Pro once Pro is being asked
        // for): put the box back and say so, instead of claiming it is on.
        if (r && !r.ok) {
          opt.checked = !on;
          say(r.status === 402 ? 'The daily email is part of Altaha Pro. See the plans on the Pro page.'
            : 'That could not be saved just now.', 'warn');
          return;
        }
        if (window.AltahaTrack) window.AltahaTrack('digest_opt_in_changed', { opt_in: on });
        say(on ? 'The daily email is on.' : 'The daily email is off.', 'good');
      }).catch(function () {});
    });

    var test = $('pf_sendtest');
    if (test) test.addEventListener('click', function () {
      var btn = this;
      // The server answers "Save a portfolio first" when the account holds
      // nothing, which is right and was invisible. Saying it here, before the
      // request, costs a round trip nobody needed.
      if (!collect().length) {
        say('Add at least one holding first. The email reports on what you hold.', 'warn');
        return;
      }
      btn.disabled = true;
      say('Sending today\'s email to ' + user.email + '…');
      serverSave(true).then(function (saved) {
        // The email reports on what the ACCOUNT holds. Sending after a failed
        // save would mail a list the account never received, which is a worse
        // answer than no email: it looks like confirmation.
        if (!saved) { btn.disabled = false; return null; }
        return window.AltahaAuth.fetch('/me/digest/send-test', { method: 'POST' });
      }).then(function (r) { return r ? r.json() : null; })
        .then(function (d) {
          if (!d) return;                 // serverSave has already said why
          btn.disabled = false;
          if (d && d.sent) say('Sent to ' + user.email + ', subject: "' + d.subject + '".', 'good');
          else say((d && d.detail) || 'Could not send that right now.', 'warn');
        }).catch(function () {
          btn.disabled = false;
          say('Could not send that right now.', 'warn');
        });
    });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }

  function flowHoldings() {
    if (unconfirmed() || whyStale() || (readSynced().who && !me())) return [];
    return collect();
  }
  window.AltahaPortfolio = { flowHoldings: flowHoldings, parseCSV: parseCSV, findHeader: findHeader, init: init, collect: collect,
    rowsFromMap: rowsFromMap, normName: normName, indexUniverse: indexUniverse,
    resolveOne: resolveOne, resolveRows: resolveRows, istToday: istToday, dayOpenPrice: dayOpenPrice,
    cleanDate: cleanDate, sourceLine: sourceLine, readJson: readJson };
})();
