/* One display identity for Ideas and Track Record. Always keep the original
   symbol on the row for navigation, quote requests and portfolio matching. */
(function () {
  'use strict';
  var cached;

  function directory() {
    if (cached) return cached;
    cached = Object.create(null);
    try {
      var data = JSON.parse(localStorage.getItem('altaha-universe-v4') || '{}');
      if (data.day === new Date().toISOString().slice(0, 10)) {
        (data.rows || []).forEach(function (r) { cached[r.s] = r; });
      }
    } catch (_) { /* Search storage is optional. */ }
    return cached;
  }

  function bare(s) {
    return String(s || '').trim().toUpperCase().replace(/\.(NS|BO)$/, '');
  }

  window.AltahaStockLabel = function (row, quote) {
    var key = bare(row.symbol);
    var ticker = /^\d+$/.test(key) ? '' : key;
    function company(candidate) {
      var name = String(candidate || '').trim(), token = bare(name);
      if (!token || token === key || /^(?:\d+|NAN|N\/A|NONE|NULL)$/.test(token)) return '';
      return name;
    }
    var name = company(row.name) || company(quote && quote.name);
    if (!name) {
      var listing = directory()[key] || {};
      name = company(listing.n) || company(listing.t);
    }
    return { title: name || ticker || 'Name unavailable', subtitle: name ? ticker : '' };
  };
})();
