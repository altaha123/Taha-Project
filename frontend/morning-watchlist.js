/* Altaha Screener — Morning Watchlist Desk
   Pre-breakout small/mid-cap coils, IPO bases, impulse flags, stealth delivery
   accumulation & catalyst setups across ~2,300 NSE stocks.
   Descriptive exchange observations only — never advice. */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.AltahaMorningWatchlist = factory();
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  var API = (typeof API_BASE !== 'undefined' && API_BASE)
    ? API_BASE
    : ((typeof window !== 'undefined' && window.API_BASE) || 'https://taha-project.onrender.com');
  var WATCH_KEY = 'altaha-watchlist-v1';

  var esc = function (s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  };
  var num = function (v) { return typeof v === 'number' && isFinite(v); };
  var inr = function (v) {
    if (!num(v)) return '—';
    var dp = v >= 1000 ? 0 : 2;
    return '₹' + v.toLocaleString('en-IN', { minimumFractionDigits: dp, maximumFractionDigits: dp });
  };
  var pct = function (v, dp) {
    if (!num(v)) return '—';
    var p = dp == null ? 1 : dp;
    return (v > 0 ? '+' : v < 0 ? '−' : '') + Math.abs(v).toFixed(p) + '%';
  };
  var cr = function (v) {
    if (!num(v)) return '—';
    var a = Math.abs(v);
    var s = a >= 10000 ? (a / 1000).toFixed(1) + 'k' : Math.round(a).toLocaleString('en-IN');
    return (v > 0 ? '+' : v < 0 ? '−' : '') + '₹' + s + ' Cr';
  };
  var fmtDate = function (iso) {
    if (!iso || !/^\d{4}-\d{2}-\d{2}/.test(String(iso))) return iso || 'Latest close';
    var dt = new Date(String(iso).slice(0, 10) + 'T00:00:00Z');
    return dt.toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' });
  };

  function watchedSet() {
    try {
      if (typeof window !== 'undefined' && window.AltahaWatchlist && window.AltahaWatchlist.symbols) {
        return new Set(window.AltahaWatchlist.symbols().map(function (s) { return String(s).toUpperCase().replace(/\.(NS|BO)$/, ''); }));
      }
      var raw = JSON.parse(localStorage.getItem(WATCH_KEY) || '[]');
      return new Set((Array.isArray(raw) ? raw : []).map(function (s) { return String(s).toUpperCase().replace(/\.(NS|BO)$/, ''); }));
    } catch (e) { return new Set(); }
  }

  function toggleWatch(sym) {
    var clean = String(sym || '').toUpperCase().replace(/\.(NS|BO)$/, '');
    if (!clean) return false;
    try {
      var list = JSON.parse(localStorage.getItem(WATCH_KEY) || '[]');
      if (!Array.isArray(list)) list = [];
      var idx = list.findIndex(function (s) { return String(s).toUpperCase().replace(/\.(NS|BO)$/, '') === clean; });
      var added = idx < 0;
      if (added) list.unshift(clean);
      else list.splice(idx, 1);
      localStorage.setItem(WATCH_KEY, JSON.stringify(list.slice(0, 100)));
      if (typeof window !== 'undefined') {
        if (window.AltahaWatchlist && window.AltahaWatchlist.reload) window.AltahaWatchlist.reload();
        window.dispatchEvent(new Event('storage'));
      }
      return added;
    } catch (e) { return false; }
  }

  function sparkSvg(vals, label) {
    var xs = (vals || []).filter(num);
    if (xs.length < 3) return '';
    var lo = Math.min.apply(null, xs), hi = Math.max.apply(null, xs), span = hi - lo || 1;
    var W = 96, H = 28;
    var pts = xs.map(function (v, i) {
      return (i * W / (xs.length - 1)).toFixed(1) + ',' + (H - 3 - (v - lo) / span * (H - 6)).toFixed(1);
    }).join(' ');
    var up = xs[xs.length - 1] >= xs[0];
    return '<svg class="mw-spark ' + (up ? 'is-up' : 'is-dn') + '" viewBox="0 0 ' + W + ' ' + H +
      '" role="img" aria-label="' + esc(label || '20-session close trend') + '">' +
      '<polyline fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" points="' + pts + '"/></svg>';
  }

  function bucketTone(bucket) {
    if (bucket === 'impulse_flag') return 'is-impulse';
    if (bucket === 'ipo_coil') return 'is-ipo';
    if (bucket === 'stealth_accum') return 'is-stealth';
    if (bucket === 'ema_pullback') return 'is-ema';
    return 'is-vcp';
  }

  function sectorTone(verdict) {
    var t = String(verdict || '').toLowerCase();
    if (t.indexOf('confirmed inflow') >= 0) return 'is-gain';
    if (t.indexOf('early') >= 0 || t.indexOf('improv') >= 0) return 'is-hl';
    if (t.indexOf('distrib') >= 0 || t.indexOf('weak') >= 0) return 'is-loss';
    return 'is-flat';
  }

  function livePill(r) {
    var lv = r.live;
    if (!lv || !lv.label) return '';
    var cls = lv.state === 'triggered' || lv.state === 'gap_up' ? 'is-gain'
      : lv.state === 'in_zone' ? 'is-hl'
      : lv.state === 'extended' ? 'is-warn'
      : lv.state === 'invalidated' ? 'is-loss' : 'is-flat';
    var chg = num(lv.change_pct) ? ' · ' + pct(lv.change_pct, 1) : '';
    var rv = num(lv.rvol) && lv.rvol >= 1.5 ? ' · ' + lv.rvol.toFixed(1) + '×' : '';
    return '<span class="mw-pill ' + cls + '">' + esc(lv.label + chg + rv) + '</span>';
  }

  /* Visual Stop -> Current -> Trigger horizontal rail */
  function railHTML(r) {
    var px = (r.live && num(r.live.ltp)) ? r.live.ltp : r.price;
    var trig = r.trigger, stop = r.stop;
    if (!num(px) || !num(trig)) return '';
    var dn = r.direction === 'DOWN';
    var lo = num(stop) ? Math.min(stop, px, trig) : Math.min(px, trig) * 0.95;
    var hi = num(stop) ? Math.max(stop, px, trig) : Math.max(px, trig) * 1.02;
    var span = Math.max(hi - lo, 0.01);
    var pos = Math.max(4, Math.min(96, ((px - lo) / span) * 100));
    var away = (r.live && num(r.live.away_pct)) ? r.live.away_pct : r.away_pct;
    var awayText = num(away) ? (away <= 0 ? 'Crossed' : away.toFixed(1) + '% away') : '';
    return '<div class="mw-rail">' +
      '<div class="mw-rail-top">' +
        '<span><small>Invalidation</small> <b>' + inr(stop) + '</b></span>' +
        '<span class="mw-rail-now">' + inr(px) + (awayText ? ' · <em>' + esc(awayText) + '</em>' : '') + '</span>' +
        '<span><small>' + (dn ? 'Breakdown' : 'Trigger') + '</small> <b>' + inr(trig) + '</b></span>' +
      '</div>' +
      '<div class="mw-rail-track" aria-hidden="true">' +
        '<span class="mw-rail-fill" style="width:' + pos.toFixed(1) + '%"></span>' +
        '<i class="mw-rail-pin" style="left:' + pos.toFixed(1) + '%"></i>' +
      '</div>' +
      (num(r.risk_pct) ? '<div class="mw-rail-foot"><span>Trigger-to-stop risk: ' + r.risk_pct.toFixed(1) + '%</span>' +
        (num(r.turnover_cr) ? '<span>Avg ₹' + r.turnover_cr.toFixed(1) + ' Cr/d</span>' : '') + '</div>' : '') +
    '</div>';
  }

  function filterAndSort(rows, state) {
    var list = (rows || []).filter(function (r) {
      if (state.bucket && state.bucket !== 'all') {
        if (state.bucket === 'ipo_coil') { if (r.bucket !== 'ipo_coil' && !r.is_ipo) return false; }
        else if (r.bucket !== state.bucket) return false;
      }
      if (state.smallOnly && r.cap_tier === 'Largecap') return false;
      if (state.liveOnly && !(r.live && (r.live.state === 'triggered' || r.live.state === 'gap_up' || r.live.state === 'in_zone'))) return false;
      return true;
    }).slice();

    var by = state.sort || 'readiness';
    list.sort(function (a, b) {
      if (by === 'away') {
        var aa = (a.live && num(a.live.away_pct)) ? a.live.away_pct : (num(a.away_pct) ? a.away_pct : 99);
        var ba = (b.live && num(b.live.away_pct)) ? b.live.away_pct : (num(b.away_pct) ? b.away_pct : 99);
        return aa - ba;
      }
      if (by === 'deliv') return (b.deliv_mult || 0) - (a.deliv_mult || 0);
      if (by === 'ud') return (b.up_dn_vol || 0) - (a.up_dn_vol || 0);
      if (by === 'live') return ((b.live && b.live.change_pct) || -99) - ((a.live && a.live.change_pct) || -99);
      return (b.readiness || 0) - (a.readiness || 0);
    });
    return list;
  }

  function cardHTML(r, watched, peer) {
    var isW = watched.has(r.symbol);
    var rCls = r.readiness >= 78 ? 'is-high' : r.readiness >= 62 ? 'is-mid' : 'is-base';
    var capMeta = r.cap_tier + (num(r.market_cap_cr) ? ' · ₹' + Math.round(r.market_cap_cr).toLocaleString('en-IN') + ' Cr' : '');
    var tags = [
      '<span class="mw-tag ' + bucketTone(r.bucket) + '">' + esc(r.setup_label) + '</span>',
      r.is_ipo ? '<span class="mw-tag is-ipo">IPO' + (r.sessions ? ' · ' + r.sessions + 'd' : '') + '</span>' : '',
      r.inside_bar ? '<span class="mw-tag is-impulse">Inside bar</span>' : '',
      r.sector_verdict ? '<span class="mw-tag ' + sectorTone(r.sector_verdict) + '">' + esc((r.sector_short || 'Sector') + ': ' + r.sector_verdict) + '</span>' : '',
    ].filter(Boolean).join('');

    var metrics = '<div class="mw-metrics">' +
      '<div><small>Up/Dn Vol</small><b>' + (num(r.up_dn_vol) && r.up_dn_vol > 0 ? r.up_dn_vol.toFixed(1) + '×' : '—') + '</b></div>' +
      '<div><small>Deliv Surge</small><b>' + (num(r.deliv_mult) && r.deliv_mult > 0 ? r.deliv_mult.toFixed(1) + '×' : '—') + '</b></div>' +
      '<div><small>10D Coil</small><b>' + (num(r.coil_width_pct) ? r.coil_width_pct.toFixed(1) + '%' : '—') + '</b></div>' +
      '<div><small>Altaha</small><b>' + (num(r.altaha_score) ? r.altaha_score : '—') + '</b></div>' +
    '</div>';

    var hook = r.catalyst
      ? '<p class="mw-hook is-cat"><b>Catalyst</b> ' + esc(r.catalyst) + '</p>'
      : (r.detail ? '<p class="mw-hook">' + esc(r.detail) + '</p>' : '');

    return '<article class="mw-card" data-mw-sym="' + esc(r.symbol) + '">' +
      '<div class="mw-card-h">' +
        '<div class="mw-id">' +
          '<a class="mw-sym" href="stock.html?ticker=' + encodeURIComponent(r.symbol) + '">' + esc(r.symbol) + ' ↗</a>' +
          '<small class="mw-name">' + esc(r.name && r.name !== r.symbol ? r.name : (r.sector || capMeta)) + '</small>' +
          '<small class="mw-cap">' + esc(capMeta) + '</small>' +
        '</div>' +
        '<div class="mw-score-col">' +
          '<span class="mw-ready ' + rCls + '" title="Breakout Readiness Score (0-100)">' + r.readiness + '<small>/100</small></span>' +
          sparkSvg(r.closes, r.symbol + ' 20-session trend') +
        '</div>' +
      '</div>' +
      '<div class="mw-tags">' + tags + livePill(r) + '</div>' +
      railHTML(r) +
      metrics +
      hook +
      '<div class="mw-acts">' +
        '<button type="button" class="mw-act' + (isW ? ' is-on' : '') + '" data-mw-watch="' + esc(r.symbol) + '">' + (isW ? '★ Watching' : '☆ Watch') + '</button>' +
        '<a class="mw-act" href="stock.html?ticker=' + encodeURIComponent(r.symbol) + '&amp;pane=chart">Chart ↗</a>' +
        '<a class="mw-act" href="?go=battle&amp;a=' + encodeURIComponent(r.symbol) + '&amp;b=' + encodeURIComponent(peer || 'NIFTYBEES') + '#discover/battle">Battle ↗</a>' +
      '</div>' +
    '</article>';
  }

  function tableHTML(rows, watched) {
    if (!rows.length) return '';
    return '<div class="mw-scroll"><table class="mw-table"><thead><tr>' +
      '<th>Stock</th><th>Setup</th><th>Ready</th><th>Price</th><th>Trigger</th><th>Away</th><th>Stop · Risk</th><th>Up/Dn</th><th>Deliv ×</th><th>Sector Flow</th><th>Action</th>' +
    '</tr></thead><tbody>' + rows.map(function (r) {
      var isW = watched.has(r.symbol);
      var px = (r.live && num(r.live.ltp)) ? r.live.ltp : r.price;
      var away = (r.live && num(r.live.away_pct)) ? r.live.away_pct : r.away_pct;
      return '<tr>' +
        '<td><a class="mw-sym" href="stock.html?ticker=' + encodeURIComponent(r.symbol) + '">' + esc(r.symbol) + '</a>' +
          '<small class="mw-sub">' + esc(r.cap_tier) + (r.is_ipo ? ' · IPO' : '') + '</small></td>' +
        '<td><span class="mw-tag ' + bucketTone(r.bucket) + '">' + esc(r.setup_label) + '</span></td>' +
        '<td><span class="mw-ready-sm">' + r.readiness + '</span></td>' +
        '<td><b>' + inr(px) + '</b>' + (r.live && num(r.live.change_pct) ? '<small class="mw-sub ' + (r.live.change_pct >= 0 ? 'up' : 'dn') + '">' + pct(r.live.change_pct, 1) + '</small>' : '') + '</td>' +
        '<td><b>' + inr(r.trigger) + '</b></td>' +
        '<td>' + (num(away) ? (away <= 0 ? '<b class="up">Crossed</b>' : away.toFixed(1) + '%') : '—') + '</td>' +
        '<td>' + inr(r.stop) + (num(r.risk_pct) ? '<small class="mw-sub">' + r.risk_pct.toFixed(1) + '% risk</small>' : '') + '</td>' +
        '<td>' + (num(r.up_dn_vol) && r.up_dn_vol > 0 ? r.up_dn_vol.toFixed(1) + '×' : '—') + '</td>' +
        '<td>' + (num(r.deliv_mult) && r.deliv_mult > 0 ? r.deliv_mult.toFixed(1) + '×' : '—') + '</td>' +
        '<td>' + (r.sector_verdict ? '<span class="mw-tag ' + sectorTone(r.sector_verdict) + '">' + esc(r.sector_verdict) + '</span>' : '—') + '</td>' +
        '<td><button type="button" class="mw-act-sm' + (isW ? ' is-on' : '') + '" data-mw-watch="' + esc(r.symbol) + '">' + (isW ? '★' : '☆') + '</button></td>' +
      '</tr>';
    }).join('') + '</tbody></table></div>';
  }

  function render(data, state) {
    if (!data || !data.available || !(data.rows || []).length) return '';
    state = state || {};
    var c = data.counts || {}, b = data.backdrop || {};
    var rows = filterAndSort(data.rows, state);
    var shown = state.expanded ? rows : rows.slice(0, state.limit || 9);
    var watched = watchedSet();

    var backdropBits = [];
    if (b.money_flow_tone) backdropBits.push('<span class="mw-bchip is-hl">' + esc(b.money_flow_tone) + '</span>');
    if (num(b.fii_cash_cr)) backdropBits.push('<span class="mw-bchip">FII ' + esc(cr(b.fii_cash_cr)) + '</span>');
    if (num(b.dii_cash_cr)) backdropBits.push('<span class="mw-bchip">DII ' + esc(cr(b.dii_cash_cr)) + '</span>');
    if (num(b.fao_long_pct)) backdropBits.push('<span class="mw-bchip">F&amp;O Long ' + b.fao_long_pct.toFixed(1) + '%</span>');
    if ((b.inflow_sectors || []).length) backdropBits.push('<span class="mw-bchip is-gain">Inflow: ' + esc(b.inflow_sectors.slice(0, 3).join(', ')) + '</span>');

    var kpis = '<div class="mw-kpis">' +
      '<div class="mw-kpi"><small>Setups ready</small><strong>' + (c.total || 0) + '</strong><span>Full NSE · ₹1.5 Cr+</span></div>' +
      '<div class="mw-kpi"><small>Small &amp; Mid-Cap</small><strong>' + (c.small_mid || 0) + '</strong><span>Includes awakening names</span></div>' +
      '<div class="mw-kpi"><small>' + (data.market_open ? 'Triggered live' : 'IPO &amp; Impulse') + '</small><strong>' +
        (data.market_open ? (c.triggered_live || 0) : ((c.ipo_coil || 0) + (c.impulse_flag || 0))) + '</strong><span>' +
        (data.market_open ? 'Crossing trigger today' : 'Recent listings &amp; tight flags') + '</span></div>' +
      '<div class="mw-kpi"><small>Catalyst-backed</small><strong>' + (c.catalyst_backed || 0) + '</strong><span>Orders, deals &amp; delivery</span></div>' +
    '</div>';

    var buckets = (data.buckets || []).map(function (bk) {
      var cnt = bk.id === 'all' ? (c.total || 0) : (c[bk.id] || 0);
      var on = (state.bucket || 'all') === bk.id;
      return '<button type="button" class="mw-pill-btn' + (on ? ' is-on' : '') + '" data-mw-bucket="' + esc(bk.id) + '" aria-pressed="' + (on ? 'true' : 'false') + '">' +
        esc(bk.short || bk.label) + ' <i>' + cnt + '</i></button>';
    }).join('');

    var controls = '<div class="mw-ctrl-row">' +
      '<div class="mw-buckets" role="group" aria-label="Morning watchlist setups">' + buckets + '</div>' +
      '<div class="mw-right-ctrl">' +
        '<button type="button" class="mw-tog' + (state.smallOnly ? ' is-on' : '') + '" data-mw-toggle="smallOnly" aria-pressed="' + (!!state.smallOnly) + '">Small/Mid only</button>' +
        (data.market_open ? '<button type="button" class="mw-tog' + (state.liveOnly ? ' is-on' : '') + '" data-mw-toggle="liveOnly" aria-pressed="' + (!!state.liveOnly) + '">Active live</button>' : '') +
        '<select class="mw-select" data-mw-sort aria-label="Sort morning watchlist">' +
          [['readiness', 'Readiness score'], ['away', 'Closest to trigger'], ['deliv', 'Delivery surge'], ['ud', 'Up/Dn volume'], ['live', 'Live day move']].map(function (o) {
            return '<option value="' + o[0] + '"' + ((state.sort || 'readiness') === o[0] ? ' selected' : '') + '>' + esc(o[1]) + '</option>';
          }).join('') +
        '</select>' +
        '<div class="mw-view-seg" role="group" aria-label="Display mode">' +
          '<button type="button" data-mw-view="cards" aria-pressed="' + ((state.view || 'cards') === 'cards') + '">Cards</button>' +
          '<button type="button" data-mw-view="table" aria-pressed="' + (state.view === 'table') + '">Table</button>' +
        '</div>' +
      '</div>' +
    '</div>';

    var body = !shown.length
      ? '<p class="mw-empty">No setups match this filter right now. Try switching to All setups.</p>'
      : (state.view === 'table'
          ? tableHTML(shown, watched)
          : '<div class="mw-grid">' + shown.map(function (r, idx) {
              var peer = (shown[(idx + 1) % shown.length] || {}).symbol;
              return cardHTML(r, watched, peer && peer !== r.symbol ? peer : 'NIFTYBEES');
            }).join('') + '</div>');

    var moreBtn = rows.length > (state.limit || 9)
      ? '<div class="mw-more-wrap"><button type="button" class="mw-more-btn" data-mw-expand>' +
          (state.expanded ? 'Show top ' + (state.limit || 9) : 'Show all ' + rows.length + ' setups') + '</button></div>'
      : '';

    return '<section class="mw-desk" aria-labelledby="mw-desk-title">' +
      '<header class="mw-head">' +
        '<div>' +
          '<div class="mw-kicker-row"><span class="mw-kicker">Pre-market &amp; live setup desk</span>' +
            (data.market_open ? '<span class="mw-live-dot">Live session</span>' : '<span class="mw-ready-dot">Ready before 9:15 AM</span>') +
          '</div>' +
          '<h2 class="mw-title" id="mw-desk-title">Morning Watchlist</h2>' +
          '<p class="mw-sub-head">As of ' + esc(fmtDate(data.as_of)) + ' · Coiling small/mid-caps, IPO bases, impulse inside-bar flags &amp; stealth delivery setups before they break out.</p>' +
        '</div>' +
        '<div class="mw-head-acts">' +
          '<button type="button" class="mw-copy-btn" data-mw-copy>Copy brief</button>' +
          '<button type="button" class="mw-copy-btn" data-mw-refresh>↻ Refresh</button>' +
        '</div>' +
      '</header>' +
      (backdropBits.length ? '<div class="mw-backdrop">' + backdropBits.join('') + '</div>' : '') +
      kpis +
      controls +
      body +
      moreBtn +
      '<p class="mw-disc">' + esc(data.disclaimer || 'Descriptive exchange data only — not investment advice.') + '</p>' +
    '</section>';
  }

  function mount(hostEl, opts) {
    if (!hostEl) return null;
    opts = opts || {};
    var state = { bucket: 'all', sort: 'readiness', view: 'cards', smallOnly: false, liveOnly: false, expanded: false, limit: opts.limit || 9 };
    var data = opts.data || null;

    function paint() {
      if (!data || !data.available || !(data.rows || []).length) {
        hostEl.hidden = true;
        hostEl.innerHTML = '';
        return;
      }
      hostEl.hidden = false;
      hostEl.innerHTML = render(data, state);
    }

    function load(force) {
      var qs = '?limit=' + encodeURIComponent(opts.fetchLimit || 36) + (force ? '&_t=' + Date.now() : '');
      return fetch(API + '/morning-watchlist' + qs)
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (d) {
          if (d && d.available && (d.rows || []).length) {
            data = d;
            paint();
          } else {
            paint();
          }
        })
        .catch(function () { paint(); });
    }

    if (!hostEl._mwBound) {
      hostEl._mwBound = true;
      hostEl.addEventListener('click', function (e) {
        var t = e.target;
        var bk = t.closest && t.closest('[data-mw-bucket]');
        if (bk) { state.bucket = bk.dataset.mwBucket; state.expanded = false; return paint(); }
        var tg = t.closest && t.closest('[data-mw-toggle]');
        if (tg) { state[tg.dataset.mwToggle] = !state[tg.dataset.mwToggle]; state.expanded = false; return paint(); }
        var vw = t.closest && t.closest('[data-mw-view]');
        if (vw) { state.view = vw.dataset.mwView; return paint(); }
        if (t.closest && t.closest('[data-mw-expand]')) { state.expanded = !state.expanded; return paint(); }
        var wb = t.closest && t.closest('[data-mw-watch]');
        if (wb) {
          var added = toggleWatch(wb.dataset.mwWatch);
          wb.classList.toggle('is-on', added);
          wb.textContent = wb.classList.contains('mw-act-sm') ? (added ? '★' : '☆') : (added ? '★ Watching' : '☆ Watch');
          return;
        }
        var cp = t.closest && t.closest('[data-mw-copy]');
        if (cp && data && data.brief_text) {
          try {
            navigator.clipboard.writeText(data.brief_text);
            cp.textContent = 'Copied ✓';
            setTimeout(function () { if (cp.isConnected) cp.textContent = 'Copy brief'; }, 2000);
          } catch (err) {}
          return;
        }
        if (t.closest && t.closest('[data-mw-refresh]')) { load(true); }
      });
      hostEl.addEventListener('change', function (e) {
        if (e.target && e.target.matches && e.target.matches('[data-mw-sort]')) {
          state.sort = e.target.value;
          paint();
        }
      });
    }

    if (data) paint();
    else load(false);
    return { reload: load, paint: paint, setData: function (d) { data = d; paint(); } };
  }

  return { render: render, mount: mount, filterAndSort: filterAndSort, railHTML: railHTML };
});
