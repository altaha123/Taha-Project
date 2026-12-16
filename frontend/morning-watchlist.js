/* Altaha Screener — Morning Watchlist Circle Launcher & Focused Sheet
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

  var SUN_SVG = '<svg viewBox="0 0 24 24" aria-hidden="true">' +
    '<path d="M12 3v2.5M5.6 7.1l1.8 1.8M18.4 7.1l-1.8 1.8M3 16h18"/>' +
    '<path d="M7.5 16a4.5 4.5 0 0 1 9 0"/>' +
    '<path d="M6 20h12"/>' +
  '</svg>';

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
    var W = 76, H = 22;
    var pts = xs.map(function (v, i) {
      return (i * W / (xs.length - 1)).toFixed(1) + ',' + (H - 3 - (v - lo) / span * (H - 6)).toFixed(1);
    }).join(' ');
    var up = xs[xs.length - 1] >= xs[0];
    return '<svg class="mw-spark ' + (up ? 'is-up' : 'is-dn') + '" viewBox="0 0 ' + W + ' ' + H +
      '" role="img" aria-label="' + esc(label || '20-session close trend') + '">' +
      '<polyline fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" points="' + pts + '"/></svg>';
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
    return '<span class="mw-pill ' + cls + '">' + esc(lv.label + chg) + '</span>';
  }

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
        '<span>Stop <b>' + inr(stop) + '</b></span>' +
        '<span class="mw-rail-now">' + inr(px) + (awayText ? ' <em>· ' + esc(awayText) + '</em>' : '') + '</span>' +
        '<span>' + (dn ? 'Level ' : 'Trigger ') + '<b>' + inr(trig) + '</b></span>' +
      '</div>' +
      '<div class="mw-rail-track" aria-hidden="true">' +
        '<span class="mw-rail-fill" style="width:' + pos.toFixed(1) + '%"></span>' +
        '<i class="mw-rail-pin" style="left:' + pos.toFixed(1) + '%"></i>' +
      '</div>' +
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
    var sub = [r.name && r.name !== r.symbol ? r.name : null, r.cap_tier].filter(Boolean).join(' · ');

    var tags = [
      '<span class="mw-tag ' + bucketTone(r.bucket) + '">' + esc(r.setup_label) + '</span>',
      r.is_ipo ? '<span class="mw-tag is-ipo">IPO</span>' : '',
      r.sector_verdict ? '<span class="mw-tag ' + sectorTone(r.sector_verdict) + '">' + esc((r.sector_short || 'Sector') + ' · ' + r.sector_verdict) + '</span>' : '',
      livePill(r),
    ].filter(Boolean).join('');

    var stats = [
      num(r.up_dn_vol) && r.up_dn_vol > 0 ? '<span>Up/Dn <b>' + r.up_dn_vol.toFixed(1) + '×</b></span>' : '',
      num(r.deliv_mult) && r.deliv_mult > 0 ? '<span>Deliv <b>' + r.deliv_mult.toFixed(1) + '×</b></span>' : '',
      num(r.coil_width_pct) ? '<span>Coil <b>' + r.coil_width_pct.toFixed(1) + '%</b></span>' : '',
      num(r.risk_pct) ? '<span>Risk <b>' + r.risk_pct.toFixed(1) + '%</b></span>' : '',
      num(r.altaha_score) ? '<span>Score <b>' + r.altaha_score + '</b></span>' : '',
    ].filter(Boolean).join('');

    var hook = r.catalyst
      ? '<p class="mw-hook is-cat"><b>Catalyst</b> ' + esc(r.catalyst) + '</p>'
      : (r.detail ? '<p class="mw-hook">' + esc(r.detail) + '</p>' : '');

    return '<article class="mw-card" data-mw-sym="' + esc(r.symbol) + '">' +
      '<div class="mw-card-h">' +
        '<div class="mw-id">' +
          '<a class="mw-sym" href="stock.html?ticker=' + encodeURIComponent(r.symbol) + '">' + esc(r.symbol) + '</a>' +
          '<small class="mw-name">' + esc(sub) + '</small>' +
        '</div>' +
        '<div class="mw-score-col">' +
          sparkSvg(r.closes, r.symbol + ' 20-session trend') +
          '<span class="mw-ready ' + rCls + '" title="Breakout Readiness Score (0-100)">' + r.readiness + '</span>' +
        '</div>' +
      '</div>' +
      '<div class="mw-tags">' + tags + '</div>' +
      railHTML(r) +
      (stats ? '<div class="mw-stats">' + stats + '</div>' : '') +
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
      '<th>Stock</th><th>Setup</th><th>Ready</th><th>Price</th><th>Trigger</th><th>Away</th><th>Stop · Risk</th><th>Up/Dn</th><th>Deliv</th><th>Sector Flow</th><th></th>' +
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
        '<td><button type="button" class="mw-act-sm' + (isW ? ' is-on' : '') + '" data-mw-watch="' + esc(r.symbol) + '" aria-label="Watch ' + esc(r.symbol) + '">' + (isW ? '★' : '☆') + '</button></td>' +
      '</tr>';
    }).join('') + '</tbody></table></div>';
  }

  function render(data, state) {
    state = state || {};
    if (!data || !data.available || !(data.rows || []).length) {
      return '<div class="mw-loading"><p>Loading pre-breakout setups across NSE…</p></div>';
    }
    var c = data.counts || {}, b = data.backdrop || {};
    var rows = filterAndSort(data.rows, state);
    var watched = watchedSet();

    var metaBits = [fmtDate(data.as_of)];
    if (b.money_flow_tone) metaBits.push(b.money_flow_tone);
    if (num(b.fii_cash_cr) && num(b.dii_cash_cr)) metaBits.push('FII ' + cr(b.fii_cash_cr) + ' · DII ' + cr(b.dii_cash_cr));
    if (num(b.fao_long_pct)) metaBits.push('F&O Long ' + b.fao_long_pct.toFixed(1) + '%');
    if ((b.inflow_sectors || []).length) metaBits.push('Inflow: ' + b.inflow_sectors.slice(0, 3).join(', '));

    var buckets = (data.buckets || []).map(function (bk) {
      var cnt = bk.id === 'all' ? (c.total || 0) : (c[bk.id] || 0);
      var on = (state.bucket || 'all') === bk.id;
      return '<button type="button" class="mw-tab' + (on ? ' is-on' : '') + '" data-mw-bucket="' + esc(bk.id) + '" aria-pressed="' + (on ? 'true' : 'false') + '">' +
        esc(bk.short || bk.label) + ' <i>' + cnt + '</i></button>';
    }).join('');

    var toolbar = '<div class="mw-bar">' +
      '<div class="mw-tabs" role="group" aria-label="Morning watchlist buckets">' + buckets + '</div>' +
      '<div class="mw-tools">' +
        '<button type="button" class="mw-chip' + (state.smallOnly ? ' is-on' : '') + '" data-mw-toggle="smallOnly" aria-pressed="' + (!!state.smallOnly) + '">Small/Mid</button>' +
        (data.market_open ? '<button type="button" class="mw-chip' + (state.liveOnly ? ' is-on' : '') + '" data-mw-toggle="liveOnly" aria-pressed="' + (!!state.liveOnly) + '">Live (' + (c.triggered_live || 0) + ')</button>' : '') +
        '<select class="mw-select" data-mw-sort aria-label="Sort morning watchlist">' +
          [['readiness', 'Readiness'], ['away', 'Closest'], ['deliv', 'Delivery ×'], ['ud', 'Up/Dn vol'], ['live', 'Day move']].map(function (o) {
            return '<option value="' + o[0] + '"' + ((state.sort || 'readiness') === o[0] ? ' selected' : '') + '>' + esc(o[1]) + '</option>';
          }).join('') +
        '</select>' +
        '<div class="mw-seg" role="group" aria-label="Display mode">' +
          '<button type="button" data-mw-view="cards" aria-pressed="' + ((state.view || 'cards') === 'cards') + '">Cards</button>' +
          '<button type="button" data-mw-view="table" aria-pressed="' + (state.view === 'table') + '">Table</button>' +
        '</div>' +
      '</div>' +
    '</div>';

    var body = !rows.length
      ? '<p class="mw-empty">No setups match this filter right now. Switch back to All.</p>'
      : (state.view === 'table'
          ? tableHTML(rows, watched)
          : '<div class="mw-grid">' + rows.map(function (r, idx) {
              var peer = (rows[(idx + 1) % rows.length] || {}).symbol;
              return cardHTML(r, watched, peer && peer !== r.symbol ? peer : 'NIFTYBEES');
            }).join('') + '</div>');

    return '<div class="mw-sheet-top">' +
        '<div class="mw-sheet-title">' +
          '<span class="mw-orb-sm" aria-hidden="true">' + SUN_SVG + '</span>' +
          '<div>' +
            '<div class="mw-title-row"><h2 id="mw-sheet-h">Morning Watchlist</h2>' +
              (data.market_open ? '<span class="mw-live-dot">Live</span>' : '<span class="mw-ready-dot">Pre-market</span>') +
            '</div>' +
            '<p class="mw-meta-line">' + esc(metaBits.join(' · ')) + '</p>' +
          '</div>' +
        '</div>' +
        '<div class="mw-sheet-acts">' +
          '<button type="button" class="mw-ghost" data-mw-copy>Copy brief</button>' +
          '<button type="button" class="mw-ghost" data-mw-refresh title="Refresh quotes">↻</button>' +
          '<button type="button" class="mw-x" data-mw-close aria-label="Close Morning Watchlist">×</button>' +
        '</div>' +
      '</div>' +
      toolbar +
      '<div class="mw-sheet-body">' + body +
        '<p class="mw-disc">' + esc(data.disclaimer || 'Descriptive exchange data only — not investment advice.') + '</p>' +
      '</div>';
  }

  /* Shared controller: circular hero launcher button + focused modal sheet */
  var _state = { bucket: 'all', sort: 'readiness', view: 'cards', smallOnly: false, liveOnly: false };
  var _data = null;
  var _loading = false;
  var _sheet = null;
  var _lastFocus = null;

  function syncOrbs() {
    if (typeof document === 'undefined') return;
    var n = (_data && _data.counts && _data.counts.total) || 0;
    var trig = (_data && _data.counts && _data.counts.triggered_live) || 0;
    document.querySelectorAll('[data-mw-orb]').forEach(function (btn) {
      var badge = btn.querySelector('.mw-orb-n');
      if (badge) {
        badge.textContent = n > 0 ? String(n) : '';
        badge.hidden = n <= 0;
      }
      btn.classList.toggle('has-live', !!(_data && _data.market_open && trig > 0));
      btn.title = n > 0
        ? 'Morning Watchlist · ' + n + ' pre-breakout setups' + (trig ? ' (' + trig + ' live)' : '')
        : 'Morning Watchlist';
    });
  }

  function paintSheet() {
    if (!_sheet || _sheet.hidden) return;
    var box = _sheet.querySelector('.mw-sheet-box');
    if (box) box.innerHTML = render(_data, _state);
  }

  function fetchWatchlist(force) {
    if (_loading && !force) return Promise.resolve(_data);
    _loading = true;
    var qs = '?limit=36' + (force ? '&_t=' + Date.now() : '');
    return fetch(API + '/morning-watchlist' + qs)
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (d) {
        _loading = false;
        if (d && d.available && (d.rows || []).length) {
          _data = d;
          syncOrbs();
          paintSheet();
        }
        return _data;
      })
      .catch(function () { _loading = false; return _data; });
  }

  function ensureSheet() {
    if (_sheet && document.body.contains(_sheet)) return _sheet;
    var el = document.createElement('div');
    el.id = 'mw-sheet';
    el.className = 'mw-sheet';
    el.hidden = true;
    el.innerHTML = '<div class="mw-scrim" data-mw-close></div>' +
      '<div class="mw-sheet-box" role="dialog" aria-modal="true" aria-labelledby="mw-sheet-h" tabindex="-1"></div>';
    document.body.appendChild(el);
    el.addEventListener('click', function (e) {
      var t = e.target;
      if (t.closest && t.closest('[data-mw-close]')) { close(); return; }
      var bk = t.closest && t.closest('[data-mw-bucket]');
      if (bk) { _state.bucket = bk.dataset.mwBucket; return paintSheet(); }
      var tg = t.closest && t.closest('[data-mw-toggle]');
      if (tg) { _state[tg.dataset.mwToggle] = !_state[tg.dataset.mwToggle]; return paintSheet(); }
      var vw = t.closest && t.closest('[data-mw-view]');
      if (vw) { _state.view = vw.dataset.mwView; return paintSheet(); }
      var wb = t.closest && t.closest('[data-mw-watch]');
      if (wb) {
        var added = toggleWatch(wb.dataset.mwWatch);
        wb.classList.toggle('is-on', added);
        wb.textContent = wb.classList.contains('mw-act-sm') ? (added ? '★' : '☆') : (added ? '★ Watching' : '☆ Watch');
        return;
      }
      var cp = t.closest && t.closest('[data-mw-copy]');
      if (cp && _data && _data.brief_text) {
        try {
          navigator.clipboard.writeText(_data.brief_text);
          cp.textContent = 'Copied ✓';
          setTimeout(function () { if (cp.isConnected) cp.textContent = 'Copy brief'; }, 2000);
        } catch (err) {}
        return;
      }
      if (t.closest && t.closest('[data-mw-refresh]')) { fetchWatchlist(true); }
    });
    el.addEventListener('change', function (e) {
      if (e.target && e.target.matches && e.target.matches('[data-mw-sort]')) {
        _state.sort = e.target.value;
        paintSheet();
      }
    });
    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape' && _sheet && !_sheet.hidden) close();
    });
    _sheet = el;
    return el;
  }

  function open(opts) {
    opts = opts || {};
    if (opts.bucket) _state.bucket = opts.bucket;
    if (opts.data) { _data = opts.data; syncOrbs(); }
    var el = ensureSheet();
    _lastFocus = document.activeElement;
    el.hidden = false;
    document.documentElement.classList.add('mw-locked');
    paintSheet();
    requestAnimationFrame(function () {
      el.classList.add('is-open');
      var box = el.querySelector('.mw-sheet-box');
      if (box) box.focus();
    });
    if (!_data) fetchWatchlist(false);
  }

  function close() {
    if (!_sheet || _sheet.hidden) return;
    _sheet.classList.remove('is-open');
    document.documentElement.classList.remove('mw-locked');
    _sheet.hidden = true;
    if (_lastFocus && _lastFocus.focus && document.contains(_lastFocus)) _lastFocus.focus();
  }

  /* Circular launcher HTML placed right in the top Ideas hero bar */
  function orbHTML() {
    return '<button type="button" class="mw-orb" data-mw-orb data-tip="Morning Watchlist" aria-label="Open Morning Watchlist" title="Morning Watchlist · Pre-breakout setups">' +
      SUN_SVG +
      '<span class="mw-orb-n" hidden></span>' +
    '</button>';
  }

  function init() {
    fetchWatchlist(false);
  }

  return {
    render: render,
    orbHTML: orbHTML,
    init: init,
    open: open,
    close: close,
    reload: fetchWatchlist,
    filterAndSort: filterAndSort,
    railHTML: railHTML,
  };
});
