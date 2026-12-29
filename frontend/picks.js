/* ═══════════════════════════════════════════════════════════════════════════
   Altaha — the pick lists

   WHAT THIS IS
   The eight lists the Ideas home page (ideas-desk.js) shows, and the one
   request that fetches each. Three are ranked on the company's filings as
   well as its chart (Swing / This month, After results, Long term): they
   are the Fundamentals door. Five are ranked on what the chart or the money
   is doing (Breakouts, Trend pullbacks, Swing dips, Money flow, Emerging):
   they are the Technicals & Charts door. The Morning Watchlist was one of
   them until 17 December 2026.

   The lists used to have a page of their own (Stock picks, with the
   universe-scan animation above it) and a panel on the old Ideas door. Both
   went in December 2026: the home page shows every list, and "See all"
   opens the whole list in place. What is left here is what the home page
   needs: the lists' names, the names older links still use, and the loader.

   WHERE THE NUMBERS COME FROM
   /ideas?horizon=<key>. The order is the server's, and so is the tested
   record (`tested`, from the study file the API ships). Nothing here
   computes or rounds a return it was not given.

   OLD NAMES
   This week and Momentum were folded into Swing / This month and Long term.
   An address that names one of them (or the older trade, position, medium,
   invest) opens the list that took its place, as the server does
   (leaders.ALIASES).
   ═══════════════════════════════════════════════════════════════════════════ */

(function () {
  'use strict';
  if (typeof window !== 'undefined' && window.AltahaPicks) return;

  var LISTS = [
    /* By holding time: the three lists that read the company's filings. */
    { key: 'month',     label: 'Swing / This month', pillar: 'fundamentals' },
    { key: 'results',   label: 'After results',      pillar: 'fundamentals' },
    { key: 'long',      label: 'Long term',          pillar: 'fundamentals' },
    /* The setup lists: picked on what the chart or the tape is doing now.
       "technical" is shown as Trend pullbacks: what the list is, and never
       "Technicals" inside the Technicals & Charts door. The key is the API's. */
    { key: 'breakout',  label: 'Breakouts',          pillar: 'technicals' },
    { key: 'technical', label: 'Trend pullbacks',    pillar: 'technicals' },
    { key: 'quick',     label: 'Swing dips',         pillar: 'technicals' },
    { key: 'flow',      label: 'Money flow',         pillar: 'technicals' },
    { key: 'emerging',  label: 'Emerging',           pillar: 'technicals' }
  ];
  var KEYS = LISTS.map(function (l) { return l.key; });
  /* Lists folded into others, and older names still in links: each opens
     the list that took its place (the server's leaders.ALIASES). */
  var ALIASES = { week: 'month', trade: 'month', momentum: 'long', position: 'long', medium: 'long', invest: 'long' };
  var FRESH_MS = 120000;

  function finite(v) { return v != null && v !== '' && isFinite(Number(v)); }
  function valid(key) { return KEYS.indexOf(key) !== -1; }

  /* The list a name opens: its own, the one that replaced it, or null. */
  function resolve(name) {
    var k = String(name == null ? '' : name).trim().toLowerCase();
    if (Object.prototype.hasOwnProperty.call(ALIASES, k)) k = ALIASES[k];
    return valid(k) ? k : null;
  }

  /* Which of the home page's doors a list is behind, or null for no list. */
  function pillarOf(name) {
    var k = resolve(name);
    return k ? LISTS[KEYS.indexOf(k)].pillar : null;
  }

  /* A list ranked the tested way (every scan since the lists were built). */
  function isTested(d) { return !!(d && d.method_key === 'tested_lists'); }

  /* "Updated today", from the scan's own staleness. */
  function updatedText(d) {
    if (!d || !d.scanned_at) return '';
    var days = d.staleness && finite(d.staleness.days) ? Number(d.staleness.days) : null;
    var when = days === 0 ? 'today' : days === 1 ? 'yesterday' : days != null ? days + ' days ago'
      : String(d.scanned_at).split(',')[0];
    return 'Updated ' + when;
  }

  var cache = {};
  var API = (typeof API_BASE !== 'undefined' && API_BASE) ? API_BASE
    : ((typeof window !== 'undefined' && window.API_BASE) || 'https://taha-project.onrender.com');

  var TAPE_KEYS = { breakout: 1, technical: 1, quick: 1, flow: 1, emerging: 1 };
  var SMID_CAP_CR = 35000;

  /* One list. Kept for two minutes; `fresh` asks again inside them, as after
     a new scan. Null when the server could not be reached. */
  function load(key, fresh, opts) {
    var incLarge = !!(opts && opts.includeLarge);
    var ckey = key + (incLarge ? ':all' : ':smid');
    var hit = cache[ckey];
    if (!fresh && hit && Date.now() - hit.at < FRESH_MS) return Promise.resolve(hit.data);
    var ctl = null, timer = null;
    try { ctl = new AbortController(); } catch (e) {}
    if (ctl) timer = setTimeout(function () { try { ctl.abort(); } catch (e) {} }, 45000);
    var isTape = !!TAPE_KEYS[key];
    var lim = isTape ? 10 : 15;
    var path = '/ideas?horizon=' + key + '&limit=' + lim +
      (isTape ? '&mode=tape' : '') +
      (incLarge ? '' : '&max_mcap_cr=' + SMID_CAP_CR);
    return fetch(API + path, ctl ? { signal: ctl.signal } : {})
      .then(function (r) { if (timer) clearTimeout(timer); return r.ok ? r.json() : null; })
      .then(function (d) {
        if (d) cache[ckey] = { at: Date.now(), data: d };
        return d;
      })
      .catch(function () { if (timer) clearTimeout(timer); return null; });
  }

  var api = {
    LISTS: LISTS, ALIASES: ALIASES, valid: valid, resolve: resolve, pillarOf: pillarOf,
    isTested: isTested, updatedText: updatedText, load: load
  };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  if (typeof window !== 'undefined') window.AltahaPicks = api;
})();
