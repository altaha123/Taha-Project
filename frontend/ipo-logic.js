/* Altaha — the IPO desk's decisions (Market → IPOs)

   WHAT THIS IS
   The parts of the IPO desk that are rules rather than drawing: how long an
   issue has left, what an application costs and which category it falls in,
   roughly what the chance of allotment is at the current subscription, which
   issues a filter keeps and in what order, where a point sits on a chart.
   ipo.js draws; this decides. It is kept apart so a node test
   (ipo-logic.test.js) can pin every rule without a browser.

   TIME
   Bidding runs 10:00 to 17:00 India time on each day of an issue, wherever
   the reader is. "Now" is always converted to IST by adding five and a half
   hours to UTC, never by trusting the browser's zone.

   ODDS
   When the retail portion is oversubscribed, shares are given by a draw of
   lots: every applicant gets one lot or nothing. The exchange publishes how
   many SHARES were bid for during the issue, not how many applications, so
   the chance shown is shares on offer ÷ shares bid. It is a floor, not the
   figure: applicants who bid for more than one lot make the real chance a
   little better than this.

   No DOM, no storage of its own (the page hands its storage in), no network.
   Loaded as a plain script (window.AltahaIPOLogic) and by node
   (module.exports). */
(function (root, factory) {
  'use strict';
  var api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  if (root) root.AltahaIPOLogic = api;
})(typeof window !== 'undefined' ? window : null, function () {
  'use strict';

  var IST_MS = 5.5 * 3600 * 1000;
  var OPEN_MIN = 10 * 60, CLOSE_MIN = 17 * 60;
  var DAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
  var MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

  function finite(v) { return v !== null && v !== undefined && v !== '' && isFinite(v); }
  function pad(n) { return (n < 10 ? '0' : '') + n; }

  /* ── time ─────────────────────────────────────────────────────────────── */

  /* The wall clock in India at `ms`. */
  function ist(ms) {
    var d = new Date(ms + IST_MS);
    return { iso: d.getUTCFullYear() + '-' + pad(d.getUTCMonth() + 1) + '-' + pad(d.getUTCDate()),
             minute: d.getUTCHours() * 60 + d.getUTCMinutes(), dow: d.getUTCDay() };
  }

  /* The instant, in ms, of `minute` past midnight IST on the day `iso`. */
  function at(iso, minute) {
    var p = String(iso || '').slice(0, 10).split('-');
    if (p.length !== 3) return NaN;
    return Date.UTC(+p[0], +p[1] - 1, +p[2]) + minute * 60000 - IST_MS;
  }

  function dayWords(iso, withYear) {
    var p = String(iso || '').slice(0, 10).split('-');
    if (p.length !== 3 || !finite(p[0]) || !finite(p[1]) || !finite(p[2])) return '';
    var d = new Date(Date.UTC(+p[0], +p[1] - 1, +p[2]));
    return DAYS[d.getUTCDay()] + ' ' + (+p[2]) + ' ' + MONTHS[+p[1] - 1] + (withYear ? ' ' + p[0] : '');
  }

  /* "2d 4h", "4h 12m", "12m 08s": two units, so it fits a card and still
     moves while the reader watches near the end. */
  function span(ms) {
    if (!finite(ms) || ms <= 0) return '0m';
    var s = Math.floor(ms / 1000);
    var d = Math.floor(s / 86400), h = Math.floor((s % 86400) / 3600), m = Math.floor((s % 3600) / 60);
    if (d >= 1) return d + 'd ' + h + 'h';
    if (h >= 1) return h + 'h ' + pad(m) + 'm';
    return m + 'm ' + pad(s % 60) + 's';
  }

  /* What the clock on a card says.
       { kind, ms, text, live, urgent }
     `live` is true when the text counts down and should be redrawn each
     second; `urgent` in the last three hours of bidding. */
  function countdown(issue, nowMs) {
    issue = issue || {};
    var stage = issue.stage;
    if (stage === 'open' && issue.close) {
      var left = at(issue.close, CLOSE_MIN) - nowMs;
      if (!(left > 0)) return { kind: 'closed', ms: 0, text: 'Bidding has closed', live: false, urgent: false };
      var t = ist(nowMs);
      var today = t.iso === String(issue.close).slice(0, 10);
      return { kind: 'closes', ms: left, live: true, urgent: left <= 3 * 3600000,
               text: (today ? 'Closes today, in ' : 'Closes in ') + span(left) };
    }
    if (stage === 'upcoming' && issue.open) {
      var until = at(issue.open, OPEN_MIN) - nowMs;
      if (!(until > 0)) return { kind: 'opens', ms: 0, text: 'Opening now', live: false, urgent: false };
      return { kind: 'opens', ms: until, live: until < 48 * 3600000, urgent: false,
               text: until < 48 * 3600000 ? 'Opens in ' + span(until) : 'Opens ' + dayWords(issue.open) };
    }
    if (stage === 'closed') {
      var day = issue.listing || issue.listing_expected;
      return { kind: 'lists', ms: 0, live: false, urgent: false,
               text: day ? 'Lists ' + dayWords(day) + (issue.listing ? '' : ' (expected)') : 'Awaiting listing' };
    }
    if (stage === 'listed') {
      return { kind: 'listed', ms: 0, live: false, urgent: false,
               text: issue.listing ? 'Listed ' + dayWords(issue.listing) : 'Listed' };
    }
    return { kind: 'unknown', ms: 0, text: issue.open ? 'Opens ' + dayWords(issue.open) : 'Dates to be announced',
             live: false, urgent: false };
  }

  /* How far through its bidding window an open issue is, 0 to 1, counting
     only the hours bids are taken (10:00 to 17:00 on each day). */
  function progress(issue, nowMs) {
    issue = issue || {};
    if (!issue.open || !issue.close) return null;
    var first = at(issue.open, OPEN_MIN), last = at(issue.close, CLOSE_MIN);
    if (!(last > first)) return null;
    if (nowMs <= first) return 0;
    if (nowMs >= last) return 1;
    return Math.max(0, Math.min(1, (nowMs - first) / (last - first)));
  }

  /* ── money and figures ────────────────────────────────────────────────── */

  function rupees(v, dp) {
    if (!finite(v)) return '—';
    v = Number(v);
    var d = dp === undefined ? (Math.abs(v) >= 1000 || v === Math.round(v) ? 0 : 2) : dp;
    return (v < 0 ? '−' : '') + '₹' + Math.abs(v).toLocaleString('en-IN', { minimumFractionDigits: d, maximumFractionDigits: d });
  }
  function crore(v) {
    if (!finite(v)) return '—';
    v = Number(v);
    var a = Math.abs(v), d = a >= 100 ? 0 : a >= 10 ? 1 : 2;
    return (v < 0 ? '−' : '') + '₹' + a.toLocaleString('en-IN', { minimumFractionDigits: d, maximumFractionDigits: d }) + ' Cr';
  }
  function times(v) {
    if (!finite(v)) return '—';
    v = Number(v);
    return (v >= 100 ? Math.round(v) : v >= 10 ? v.toFixed(1) : v.toFixed(2)) + '×';
  }
  function pct(v, dp) {
    if (!finite(v)) return '—';
    return Number(v).toFixed(dp === undefined ? 1 : dp) + '%';
  }
  function signed(v, dp) {
    if (!finite(v)) return '—';
    v = Number(v);
    return (v > 0 ? '+' : v < 0 ? '−' : '') + Math.abs(v).toFixed(dp === undefined ? 1 : dp);
  }
  function band(issue) {
    issue = issue || {};
    var lo = issue.band_low, hi = issue.band_high;
    if (finite(issue.issue_price) && !(finite(hi) && issue.stage !== 'listed')) return rupees(issue.issue_price);
    if (!finite(hi)) return finite(issue.issue_price) ? rupees(issue.issue_price) : '—';
    if (!finite(lo) || Number(lo) === Number(hi)) return rupees(hi);
    return rupees(lo) + ' to ' + rupees(hi);
  }

  /* ── applying ─────────────────────────────────────────────────────────── */

  var RETAIL_MAX = 200000, SMALL_HNI_MAX = 1000000;

  /* Which bucket an application of `amount` rupees is counted in. */
  function bucket(amount) {
    if (!finite(amount) || amount <= 0) return null;
    if (amount <= RETAIL_MAX) return 'retail';
    if (amount <= SMALL_HNI_MAX) return 'snii';
    return 'bnii';
  }
  var BUCKET_WORDS = { retail: 'Retail (up to ₹2 lakh)', snii: 'Small HNI (₹2 lakh to ₹10 lakh)', bnii: 'Large HNI (above ₹10 lakh)' };

  /* What `lots` lots cost at `price`. An SME issue has a minimum of two lots
     for an individual, which the server sends as min_lots. */
  function application(lot, price, lots) {
    if (!finite(lot) || !finite(price) || !(lot > 0) || !(price > 0)) return null;
    lots = Math.max(1, Math.floor(Number(lots) || 1));
    var shares = lot * lots, amount = shares * price;
    return { lots: lots, shares: shares, amount: amount, bucket: bucket(amount), bucketWords: BUCKET_WORDS[bucket(amount)] || '' };
  }
  function maxRetailLots(lot, price) {
    if (!finite(lot) || !finite(price) || !(lot * price > 0)) return 0;
    return Math.floor(RETAIL_MAX / (lot * price));
  }

  /* The chance of getting shares at the current subscription of the bucket
     applied in. See ODDS at the top of this file. */
  function odds(timesNow) {
    if (!finite(timesNow)) return { known: false, chance: null, text: 'The subscription figure for this category has not been published yet.' };
    var t = Number(timesNow);
    if (t <= 1) {
      return { known: true, chance: 1, oneIn: 1,
               text: 'This category is not fully subscribed yet, so at this figure every valid application would get shares.' };
    }
    var chance = 1 / t;
    return { known: true, chance: chance, oneIn: Math.round(t),
             text: 'About 1 in ' + Math.round(t) + ' at the current figure. It is a draw of lots: you get one lot or nothing.' };
  }

  /* What the application is "worth" at the grey-market quote: the gain on
     one lot if allotted, times the chance of being allotted. Returned so the
     page can show its working, never as a forecast. */
  function expected(gmp, lot, chance) {
    if (!finite(gmp) || !finite(lot) || !finite(chance)) return null;
    return { ifAllotted: gmp * lot, weighted: gmp * lot * chance };
  }

  function listingGain(issuePrice, ltp) {
    if (!finite(issuePrice) || !finite(ltp) || !(issuePrice > 0)) return null;
    return 100 * (ltp - issuePrice) / issuePrice;
  }

  /* ── the board ────────────────────────────────────────────────────────── */

  var STAGES = [
    { id: 'open', label: 'Open now', empty: 'No issue is taking bids right now.' },
    { id: 'upcoming', label: 'Opening soon', empty: 'No issue has announced its dates.' },
    { id: 'closed', label: 'Awaiting listing', empty: 'Nothing is between closing and listing.' },
    { id: 'listed', label: 'Recently listed', empty: 'Nothing has listed in the last few weeks.' }
  ];
  var SORTS = {
    open: [['closing', 'Closing soonest'], ['times', 'Most subscribed'], ['score', 'Evidence score'], ['gmp', 'Grey-market premium'], ['size', 'Largest']],
    upcoming: [['opening', 'Opening soonest'], ['score', 'Evidence score'], ['gmp', 'Grey-market premium'], ['size', 'Largest']],
    closed: [['listing', 'Listing soonest'], ['times', 'Most subscribed'], ['gmp', 'Grey-market premium'], ['size', 'Largest']],
    listed: [['recent', 'Most recent'], ['gain', 'Biggest move since issue'], ['size', 'Largest']]
  };

  function keep(issues, f) {
    f = f || {};
    var q = String(f.q || '').trim().toLowerCase();
    return (issues || []).filter(function (i) {
      if (f.stage && i.stage !== f.stage) return false;
      if (f.board && f.board !== 'all' && i.board !== f.board) return false;
      if (q && (String(i.name || '') + ' ' + String(i.symbol || '')).toLowerCase().indexOf(q) < 0) return false;
      return true;
    });
  }

  function gmpPct(i) { return i && i.gmp && finite(i.gmp.pct) ? Number(i.gmp.pct) : null; }

  /* Sorted copy. Whatever has no figure for the chosen order goes last, in
     the order the exchange lists it. */
  function order(issues, key, extra) {
    extra = extra || {};
    var val = {
      closing: function (i) { return i.close ? -Date.parse(i.close) : null; },
      opening: function (i) { return i.open ? -Date.parse(i.open) : null; },
      listing: function (i) { var d = i.listing || i.listing_expected; return d ? -Date.parse(d) : null; },
      recent: function (i) { return i.listing ? Date.parse(i.listing) : null; },
      times: function (i) { return finite(i.times) ? Number(i.times) : null; },
      score: function (i) { return finite(i.score) ? Number(i.score) : null; },
      gmp: gmpPct,
      size: function (i) { return finite(i.total_cr) ? Number(i.total_cr) : finite(i.size_cr) ? Number(i.size_cr) : null; },
      gain: function (i) { var g = (extra.gains || {})[i.symbol]; return finite(g) ? Number(g) : null; }
    }[key];
    var rows = (issues || []).map(function (i, k) { return { i: i, k: k, v: val ? val(i) : null }; });
    rows.sort(function (a, b) {
      if (a.v === null && b.v === null) return a.k - b.k;
      if (a.v === null) return 1;
      if (b.v === null) return -1;
      return (b.v - a.v) || (a.k - b.k);
    });
    return rows.map(function (r) { return r.i; });
  }

  function counts(issues) {
    var c = { open: 0, upcoming: 0, closed: 0, listed: 0 };
    (issues || []).forEach(function (i) { if (c[i.stage] !== undefined) c[i.stage]++; });
    return c;
  }

  /* The stage a reader most likely wants first: whatever has something in it,
     in the order of the tabs. */
  function firstStage(issues) {
    var c = counts(issues);
    for (var k = 0; k < STAGES.length; k++) if (c[STAGES[k].id]) return STAGES[k].id;
    return 'open';
  }

  /* ── drawing arithmetic ───────────────────────────────────────────────── */

  /* A ring that fills to one full turn at 1×. `laps` is how many whole times
     over the issue has been taken. */
  function ring(timesNow, r) {
    r = r || 26;
    var c = 2 * Math.PI * r, t = finite(timesNow) ? Math.max(0, Number(timesNow)) : 0;
    var frac = Math.min(1, t);
    return { r: r, circ: c, dash: frac * c, gap: c - frac * c, frac: frac, laps: Math.floor(t), full: t >= 1 };
  }

  /* Bars for subscription by category share one scale, so two bars can be
     compared by eye. The scale always leaves room to see the 1× line. */
  function barScale(cats) {
    var max = 0;
    (cats || []).forEach(function (c) { if (finite(c.times)) max = Math.max(max, Number(c.times)); });
    var top = Math.max(1.25, max * 1.08);
    return { top: top, one: 100 / top, width: function (t) { return finite(t) ? Math.max(0, Math.min(100, 100 * Number(t) / top)) : 0; } };
  }

  /* The half-circle dial for the evidence score. */
  function dial(value, r) {
    r = r || 64;
    var half = Math.PI * r, v = finite(value) ? Math.max(0, Math.min(100, Number(value))) : 0;
    return { r: r, half: half, dash: half * v / 100, angle: -90 + 180 * v / 100 };
  }

  /* A line through `values`, as an SVG path inside w × h. */
  function spark(values, w, h, padding) {
    var v = (values || []).filter(finite).map(Number);
    if (!v.length) return null;
    padding = padding === undefined ? 3 : padding;
    var lo = Math.min.apply(null, v), hi = Math.max.apply(null, v);
    if (lo === hi) { lo -= 1; hi += 1; }
    var pts = v.map(function (y, k) {
      var x = v.length === 1 ? w / 2 : padding + (w - 2 * padding) * k / (v.length - 1);
      return [Math.round(x * 100) / 100, Math.round((padding + (h - 2 * padding) * (1 - (y - lo) / (hi - lo))) * 100) / 100];
    });
    return { d: 'M' + pts.map(function (p) { return p[0] + ' ' + p[1]; }).join(' L'), last: pts[pts.length - 1],
             first: pts[0], lo: lo, hi: hi, points: pts };
  }

  /* Bids AT each price, from the exchange's cumulative figures (which count
     a bid at every price at or below its own). The top of the band also holds
     the cut-off bids. */
  function demandAt(points) {
    var p = (points || []).filter(function (x) { return finite(x.price) && finite(x.qty); })
      .slice().sort(function (a, b) { return a.price - b.price; });
    if (!p.length) return [];
    var rows = p.map(function (x, k) {
      var next = k + 1 < p.length ? p[k + 1].qty : 0;
      return { price: x.price, qty: Math.max(0, x.qty - next) };
    });
    var total = rows.reduce(function (s, r) { return s + r.qty; }, 0) || 1;
    var max = Math.max.apply(null, rows.map(function (r) { return r.qty; })) || 1;
    rows.forEach(function (r) { r.share = 100 * r.qty / total; r.height = 100 * r.qty / max; });
    return rows;
  }

  /* Where a figure sits between two ends, 0 to 100, clamped. */
  function place(v, lo, hi) {
    if (!finite(v) || !finite(lo) || !finite(hi) || hi === lo) return null;
    return Math.max(0, Math.min(100, 100 * (v - lo) / (hi - lo)));
  }

  /* The scale for "this issue's P/E against the peers the prospectus names":
     wide enough to hold the peers' range and the issue itself. */
  function peScale(pe, peer) {
    peer = peer || {};
    var vals = [pe, peer.low, peer.high, peer.avg].filter(finite).map(Number);
    if (vals.length < 2) return null;
    var hi = Math.max.apply(null, vals) * 1.12, lo = 0;
    return { lo: lo, hi: hi, pe: place(pe, lo, hi), low: place(peer.low, lo, hi), high: place(peer.high, lo, hi), avg: place(peer.avg, lo, hi) };
  }

  /* Heights for a year's revenue and profit bars, sharing one scale. A loss
     hangs below the line. */
  function yearBars(years) {
    var rows = (years || []).slice().reverse();          // oldest first, left to right
    var max = 0;
    rows.forEach(function (y) {
      if (finite(y.revenue)) max = Math.max(max, Math.abs(y.revenue));
      if (finite(y.pat)) max = Math.max(max, Math.abs(y.pat));
    });
    if (!max) return [];
    return rows.map(function (y) {
      return { label: y.label, revenue: y.revenue, pat: y.pat, margin: y.margin,
               rev: finite(y.revenue) ? 100 * Math.abs(y.revenue) / max : 0,
               prof: finite(y.pat) ? Math.max(2, 100 * Math.abs(y.pat) / max) : 0,
               loss: finite(y.pat) && y.pat < 0 };
    });
  }

  /* ── the evidence ─────────────────────────────────────────────────────── */

  function sides(checks) {
    var out = { good: [], mixed: [], bad: [], unknown: [] };
    (checks || []).forEach(function (c) { (out[c.tone] || out.unknown).push(c); });
    return out;
  }
  var BAND_WORDS = { 'for': 'Mostly favourable', mixed: 'Mixed', against: 'Mostly unfavourable', thin: 'Not enough read' };
  function bandWord(b) { return BAND_WORDS[b] || ''; }

  /* ── risk factors ─────────────────────────────────────────────────────── */

  function findRisks(all, q, tag) {
    q = String(q || '').trim().toLowerCase();
    var words = q ? q.split(/\s+/) : [];
    return (all || []).filter(function (r) {
      if (tag && (r.tags || []).indexOf(tag) < 0) return false;
      var t = String(r.title || '').toLowerCase();
      for (var k = 0; k < words.length; k++) if (t.indexOf(words[k]) < 0) return false;
      return true;
    });
  }

  /* ── the reader's own decision ────────────────────────────────────────── */

  var KEY = 'altaha-ipo-decisions';
  var CHOICES = [['apply', 'I am applying'], ['skip', 'I am skipping it'], ['wait', 'Still deciding']];

  function loadDecisions(store) {
    try {
      var d = JSON.parse((store && store.getItem(KEY)) || '{}');
      return d && typeof d === 'object' && !Array.isArray(d) ? d : {};
    } catch (e) { return {}; }
  }
  /* Returns the whole map after the change. A choice of null forgets it. */
  function saveDecision(store, symbol, choice, note, nowMs) {
    var all = loadDecisions(store);
    var sym = String(symbol || '').toUpperCase();
    if (!sym) return all;
    var ok = CHOICES.some(function (c) { return c[0] === choice; });
    if (!ok && !String(note || '').trim()) delete all[sym];
    else all[sym] = { choice: ok ? choice : null, note: String(note || '').slice(0, 400), at: nowMs || 0 };
    // Keep the newest sixty: this is a notebook, not an archive.
    var keys = Object.keys(all);
    if (keys.length > 60) {
      keys.sort(function (a, b) { return (all[a].at || 0) - (all[b].at || 0); })
        .slice(0, keys.length - 60).forEach(function (k) { delete all[k]; });
    }
    try { if (store) store.setItem(KEY, JSON.stringify(all)); } catch (e) { /* a private window: not remembered */ }
    return all;
  }
  function choiceWord(choice) {
    for (var k = 0; k < CHOICES.length; k++) if (CHOICES[k][0] === choice) return CHOICES[k][1];
    return '';
  }

  /* ── when to ask again ────────────────────────────────────────────────── */

  /* Seconds until the next read. Fast while bids are being taken or a
     prospectus is still being read, slow otherwise. */
  function pollDelay(state) {
    state = state || {};
    if (state.reading || state.warming) return 6;
    if (state.bidding && state.open) return state.detail ? 45 : 60;
    return 600;
  }

  return {
    ist: ist, at: at, dayWords: dayWords, span: span, countdown: countdown, progress: progress,
    rupees: rupees, crore: crore, times: times, pct: pct, signed: signed, band: band, finite: finite,
    bucket: bucket, application: application, maxRetailLots: maxRetailLots, odds: odds, expected: expected,
    listingGain: listingGain,
    STAGES: STAGES, SORTS: SORTS, keep: keep, order: order, counts: counts, firstStage: firstStage,
    ring: ring, barScale: barScale, dial: dial, spark: spark, demandAt: demandAt, place: place, peScale: peScale,
    yearBars: yearBars, sides: sides, bandWord: bandWord, findRisks: findRisks,
    CHOICES: CHOICES, loadDecisions: loadDecisions, saveDecision: saveDecision, choiceWord: choiceWord,
    pollDelay: pollDelay, RETAIL_MAX: RETAIL_MAX
  };
});
