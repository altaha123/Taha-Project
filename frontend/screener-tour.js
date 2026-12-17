/* Altaha Screener — Interactive Product Demo Theater (Wealth-Desk cinema style)
   6 auto-playing animated chapters covering the entire screener:
     01 Stock Ideas & Morning Watchlist
     02 0–100 Stock Scorecard & Forensics
     03 Institutional Money Flow & Money River
     04 Custom Screener & High-Alpha Presets
     05 Live Charts, VCP Patterns & Stock Battle
     06 Portfolio X-Ray & Live Swing Radar
   Descriptive product walkthrough — illustrative figures only, never advice. */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.AltahaDemoTour = factory();
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  var SEEN_KEY = 'altaha-demo-seen-v1';
  var DURATION_MS = 8200;

  var CHAPTERS = [
    {
      num: '01',
      short: 'Ideas',
      kicker: 'STOCK IDEAS & BREAKOUT RADAR',
      caption: 'Spot tight pre-breakout bases, leaders and IPO coils in one desk.',
      cta: 'Open Stock Ideas',
      action: 'morning',
      scene: sceneMorning,
    },
    {
      num: '02',
      short: 'Scorecard',
      kicker: '0–100 STOCK SCORECARD',
      caption: 'Type any NSE stock for an instant 0–100 score with every check shown.',
      cta: 'Try live scorecard',
      action: 'stock',
      scene: sceneScorecard,
    },
    {
      num: '03',
      short: 'Money Flow',
      kicker: 'INSTITUTIONAL MONEY FLOW',
      caption: 'Track where FII, DII, F&O and delivery volume are rotating every day.',
      cta: 'Explore Money Flow',
      action: 'flows',
      scene: sceneMoneyFlow,
    },
    {
      num: '04',
      short: 'Screener',
      kicker: 'CUSTOM QUERY SCREENER',
      caption: 'Filter 2,300+ NSE stocks with one-click momentum presets or your own formula.',
      cta: 'Open Screener',
      action: 'query',
      scene: sceneScreener,
    },
    {
      num: '05',
      short: 'Charts',
      kicker: 'CHARTS, PATTERNS & BATTLE',
      caption: 'Inspect VCP breakouts on live charts or compare two leaders head-to-head.',
      cta: 'Launch Stock Battle',
      action: 'battle',
      scene: sceneChartsBattle,
    },
    {
      num: '06',
      short: 'Portfolio',
      kicker: 'PORTFOLIO X-RAY & SWING RADAR',
      caption: 'Audit your holdings for concentration, overlap and live breakout triggers.',
      cta: 'Review Portfolio',
      action: 'portfolio',
      scene: scenePortfolio,
    },
  ];

  var _modal = null;
  var _state = {
    open: false,
    idx: 0,
    playing: true,
    speed: 1,
    elapsed: 0,
    raf: null,
    lastTick: 0,
    lastFocus: null,
  };

  function reducedMotion() {
    try {
      return document.documentElement.dataset.motion === 'off' ||
        window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    } catch (e) { return false; }
  }

  function cursorSVG() {
    return '<svg class="st-cur" viewBox="0 0 28 28" aria-hidden="true">' +
      '<path d="M5 3l16 11-7 1.4-3.6 7.6z" fill="currentColor" stroke="var(--flow-background)" stroke-width="1.8" stroke-linejoin="round"/>' +
    '</svg>';
  }

  /* ── Scene 01: Stock Ideas + Circular Morning Watchlist Orb ── */
  function sceneMorning() {
    return '<div class="st-scene st-s1">' +
      '<div class="st-mock-top">' +
        '<span class="st-brand-dot">A</span><span class="st-mock-nav"><b>Ideas</b><i>Market</i><i>Portfolio</i></span>' +
        '<span class="st-mock-pill is-gain">Market Risk-On</span>' +
        '<span class="st-mock-orb"><i>25</i></span>' +
      '</div>' +
      '<div class="st-s1-sheet">' +
        '<div class="st-s1-hd"><b>Stock Ideas · Breakout Radar</b><span class="st-badge is-gain">LIVE · 25 SETUPS</span>' +
          '<span class="st-s1-tabs"><b>All</b><i>Impulse Flag</i><i>IPO Bases</i><i>Stealth</i></span></div>' +
        '<div class="st-s1-grid">' +
          '<div class="st-mini-card is-d1">' +
            '<div class="st-mc-h"><div><b>RUBICON</b><small>Midcap · IPO Tight Flag</small></div><span class="st-ring is-gain">86</span></div>' +
            '<div class="st-mc-tags"><span class="st-badge is-gain">Healthcare Inflow</span><span class="st-badge is-gold">At trigger</span></div>' +
            '<div class="st-mc-rail"><span>Stop ₹1,893</span><b>0.5% away</b><span>₹2,035</span></div>' +
            '<div class="st-bar"><i class="st-bar-fill is-p88"></i></div>' +
            '<p class="st-mc-note">+5.9% impulse → 2.8% tight pause near EMA20</p>' +
            '<div class="st-mc-meta"><span>Up/Dn <b>4.6×</b></span><span>Deliv <b>1.9×</b></span><span>Coil <b>5.2%</b></span></div>' +
          '</div>' +
          '<div class="st-mini-card is-d2">' +
            '<div class="st-mc-h"><div><b>AJAXENGG</b><small>Midcap · IPO High-Tight</small></div><span class="st-ring is-gold">77</span></div>' +
            '<div class="st-mc-tags"><span class="st-badge is-gold">Cap Goods Rotation</span><span class="st-badge is-gain">Catalyst</span></div>' +
            '<div class="st-mc-rail"><span>Stop ₹579</span><b>0.1% away</b><span>₹617</span></div>' +
            '<div class="st-bar"><i class="st-bar-fill is-p94"></i></div>' +
            '<p class="st-mc-note">Order win ₹240 Cr · tight 4.4% 10-day coil</p>' +
            '<div class="st-mc-meta"><span>Up/Dn <b>3.1×</b></span><span>Coil <b>4.4%</b></span><span>Risk <b>6.2%</b></span></div>' +
          '</div>' +
          '<div class="st-mini-card is-d3">' +
            '<div class="st-mc-h"><div><b>ARROWGREEN</b><small>Smallcap · EMA20 Flag</small></div><span class="st-ring is-gain">74</span></div>' +
            '<div class="st-mc-tags"><span class="st-badge is-gain">Above trigger</span><span class="st-badge is-gold">2.4× Deliv</span></div>' +
            '<div class="st-mc-rail"><span>Stop ₹655</span><b class="is-gain">Crossed +4.4%</b><span>₹687</span></div>' +
            '<div class="st-bar"><i class="st-bar-fill is-p100"></i></div>' +
            '<p class="st-mc-note">+9.4% impulse → inside-bar coil breakout</p>' +
            '<div class="st-mc-meta"><span>Up/Dn <b>3.4×</b></span><span>Deliv <b>2.4×</b></span><span>Risk <b>4.6%</b></span></div>' +
          '</div>' +
        '</div>' +
      '</div>' +
      '<div class="st-cur-wrap is-c1">' + cursorSVG() + '<span class="st-ripple"></span></div>' +
    '</div>';
  }

  /* ── Scene 02: 0-100 Stock Scorecard + Forensic Checks ── */
  function sceneScorecard() {
    return '<div class="st-scene st-s2">' +
      '<div class="st-searchbar">' +
        '<span class="st-s-ic">⌕</span>' +
        '<span class="st-typed">AJAXENGG</span>' +
        '<span class="st-caret"></span>' +
        '<span class="st-kbd">Enter ↵</span>' +
      '</div>' +
      '<div class="st-s2-body">' +
        '<div class="st-gauge-card">' +
          '<svg class="st-gauge-svg" viewBox="0 0 120 120" aria-hidden="true">' +
            '<circle cx="60" cy="60" r="48" class="st-g-bg"/>' +
            '<circle cx="60" cy="60" r="48" class="st-g-arc"/>' +
          '</svg>' +
          '<div class="st-gauge-val"><b>82</b><small>of 100</small></div>' +
          '<span class="st-badge is-gain">STRONG STRUCTURE</span>' +
        '</div>' +
        '<div class="st-s2-pillars">' +
          '<div class="st-s2-hd"><b>Ajax Engineering Ltd</b><small>NSE · Capital Goods · Midcap</small></div>' +
          '<div class="st-meter"><span>Fundamental Quality</span><b>86</b><div class="st-bar"><i class="st-bar-fill is-p86"></i></div></div>' +
          '<div class="st-meter"><span>Technical Trend &amp; Base</span><b>84</b><div class="st-bar"><i class="st-bar-fill is-p84"></i></div></div>' +
          '<div class="st-meter"><span>Institutional Accumulation</span><b>79</b><div class="st-bar"><i class="st-bar-fill is-p79"></i></div></div>' +
          '<div class="st-checks">' +
            '<span class="st-chk is-d1">✓ Piotroski 8/9</span>' +
            '<span class="st-chk is-d2">✓ Zero Pledge</span>' +
            '<span class="st-chk is-d3">✓ Cashflow Match</span>' +
            '<span class="st-chk is-d4">✓ 0 Forensic Flags</span>' +
          '</div>' +
        '</div>' +
      '</div>' +
      '<div class="st-cur-wrap is-c2">' + cursorSVG() + '<span class="st-ripple"></span></div>' +
    '</div>';
  }

  /* ── Scene 03: Institutional Money Flow + Money River ── */
  function sceneMoneyFlow() {
    return '<div class="st-scene st-s3">' +
      '<div class="st-s3-kpis">' +
        '<div class="st-kpi is-d1"><small>FII CASH</small><b class="is-loss">−₹412 Cr</b></div>' +
        '<div class="st-kpi is-d2"><small>DII + MF</small><b class="is-gain">+₹1,845 Cr</b></div>' +
        '<div class="st-kpi is-d3"><small>COMBINED NET</small><b class="is-gain">+₹1,433 Cr</b></div>' +
        '<div class="st-kpi is-d4"><small>F&amp;O LONG %</small><b class="is-gold">64.2%</b></div>' +
      '</div>' +
      '<div class="st-s3-main">' +
        '<div class="st-river">' +
          '<div class="st-river-hd"><b>Money River · Daily Sector Rotation</b><span class="st-badge is-gold">LIVE PULSE</span></div>' +
          '<svg class="st-river-svg" viewBox="0 0 430 156" aria-hidden="true">' +
            '<path class="st-flow is-in is-f1" d="M12,78 C105,78 140,26 232,26"/>' +
            '<path class="st-flow is-in is-f2" d="M12,78 C110,78 145,62 232,62"/>' +
            '<path class="st-flow is-in is-f3" d="M12,78 C110,78 145,98 232,98"/>' +
            '<path class="st-flow is-out is-f4" d="M12,78 C105,78 140,134 232,134"/>' +
            '<rect x="240" y="13" width="182" height="26" rx="6" class="st-rnode is-in"/>' +
            '<text x="250" y="30" class="st-rtxt is-in">Healthcare · +₹4,280 Cr</text>' +
            '<rect x="240" y="49" width="170" height="26" rx="6" class="st-rnode is-in"/>' +
            '<text x="250" y="66" class="st-rtxt is-in">Cap Goods · +₹3,140 Cr</text>' +
            '<rect x="240" y="85" width="150" height="26" rx="6" class="st-rnode is-gold"/>' +
            '<text x="250" y="102" class="st-rtxt is-gold">IT Services · Early</text>' +
            '<rect x="240" y="121" width="136" height="26" rx="6" class="st-rnode is-out"/>' +
            '<text x="250" y="138" class="st-rtxt is-out">FMCG · −₹1,210 Cr</text>' +
          '</svg>' +
        '</div>' +
        '<div class="st-scatter">' +
          '<div class="st-river-hd"><b>Stealth Accumulation</b></div>' +
          '<div class="st-quad">' +
            '<span class="st-q-lbl">High Deliv · Tight Base</span>' +
            '<i class="st-dot is-p1"><b>RUBICON</b></i>' +
            '<i class="st-dot is-p2"><b>ARROWGREEN</b></i>' +
            '<i class="st-dot is-p3"><b>BAJAJHCARE</b></i>' +
            '<i class="st-dot is-p4"></i>' +
            '<i class="st-dot is-p5"></i>' +
          '</div>' +
        '</div>' +
      '</div>' +
      '<div class="st-cur-wrap is-c3">' + cursorSVG() + '<span class="st-ripple"></span></div>' +
    '</div>';
  }

  /* ── Scene 04: Custom Query Screener & High-Alpha Presets ── */
  function sceneScreener() {
    return '<div class="st-scene st-s4">' +
      '<div class="st-presets">' +
        '<span class="st-chip is-on">Impulse Tight Flag</span>' +
        '<span class="st-chip">IPO High-Tight Base</span>' +
        '<span class="st-chip">Stealth Delivery</span>' +
        '<span class="st-chip">Earnings Momentum</span>' +
      '</div>' +
      '<div class="st-formula">' +
        '<span class="st-tok">Up/Dn Vol &gt; 2.5</span><span class="st-op">AND</span>' +
        '<span class="st-tok">Delivery × &gt; 1.6</span><span class="st-op">AND</span>' +
        '<span class="st-tok">10d Coil &lt; 8%</span>' +
        '<span class="st-count">2,340 → <b>14 matches</b></span>' +
      '</div>' +
      '<div class="st-table">' +
        '<div class="st-tr st-th"><span>Stock</span><span>Sector</span><span>Up/Dn Vol</span><span>Deliv ×</span><span>Coil</span><span>Score</span></div>' +
        '<div class="st-tr is-d1"><b>RUBICON</b><i>Healthcare</i><span class="is-gain">4.6×</span><span class="is-gain">1.9×</span><span>5.2%</span><b class="is-gain">86</b></div>' +
        '<div class="st-tr is-d2"><b>ARROWGREEN</b><i>Packaging</i><span class="is-gain">3.4×</span><span class="is-gain">2.4×</span><span>6.1%</span><b class="is-gain">74</b></div>' +
        '<div class="st-tr is-d3"><b>AJAXENGG</b><i>Cap Goods</i><span class="is-gain">3.1×</span><span>1.5×</span><span>4.4%</span><b class="is-gold">77</b></div>' +
        '<div class="st-tr is-d4"><b>BAJAJHCARE</b><i>Healthcare</i><span class="is-gain">3.0×</span><span class="is-gain">1.6×</span><span>5.8%</span><b class="is-gold">78</b></div>' +
      '</div>' +
      '<div class="st-cur-wrap is-c4">' + cursorSVG() + '<span class="st-ripple"></span></div>' +
    '</div>';
  }

  /* ── Scene 05: Live VCP Chart + Head-to-Head Stock Battle ── */
  function sceneChartsBattle() {
    return '<div class="st-scene st-s5">' +
      '<div class="st-chart-box">' +
        '<div class="st-river-hd"><b>RUBICON · Daily VCP Contraction</b><span class="st-badge is-gain">EMA20 + BREAKOUT</span></div>' +
        '<svg class="st-chart-svg" viewBox="0 0 360 158" aria-hidden="true">' +
          '<line x1="16" y1="44" x2="344" y2="44" class="st-trig-line"/>' +
          '<path class="st-ema-line" d="M22,126 C82,112 130,96 184,88 C236,80 278,66 336,42"/>' +
          '<path class="st-price-line" d="M22,130 L52,102 L78,118 L112,72 L144,96 L178,64 L208,78 L240,56 L266,62 L292,48 L314,50 L338,22"/>' +
          '<circle cx="338" cy="22" r="5" class="st-bk-dot"/>' +
          '<rect x="28" y="138" width="12" height="14" rx="2" class="st-vol"/>' +
          '<rect x="64" y="134" width="12" height="18" rx="2" class="st-vol"/>' +
          '<rect x="106" y="128" width="12" height="24" rx="2" class="st-vol"/>' +
          '<rect x="172" y="136" width="12" height="16" rx="2" class="st-vol"/>' +
          '<rect x="234" y="142" width="12" height="10" rx="2" class="st-vol"/>' +
          '<rect x="286" y="144" width="12" height="8" rx="2" class="st-vol"/>' +
          '<rect x="332" y="110" width="14" height="42" rx="2" class="st-vol is-surge"/>' +
        '</svg>' +
        '<div class="st-chart-foot"><span>Trigger ₹2,035</span><span class="is-gain">Volume 2.8× median</span></div>' +
      '</div>' +
      '<div class="st-battle-box">' +
        '<div class="st-river-hd"><b>Stock Battle</b><span class="st-badge is-gold">HEAD TO HEAD</span></div>' +
        '<div class="st-vs-head"><div><b>RUBICON</b><small class="is-gain">86 / 100</small></div><i>VS</i><div><b>BAJAJHCARE</b><small class="is-gold">78 / 100</small></div></div>' +
        '<div class="st-duel"><span>Momentum</span><div class="st-bar"><i class="st-bar-fill is-p88"></i></div><b>88 vs 74</b></div>' +
        '<div class="st-duel"><span>Quality</span><div class="st-bar"><i class="st-bar-fill is-p84"></i></div><b>84 vs 79</b></div>' +
        '<div class="st-duel"><span>Delivery ×</span><div class="st-bar"><i class="st-bar-fill is-p79"></i></div><b>1.9× vs 1.6×</b></div>' +
      '</div>' +
      '<div class="st-cur-wrap is-c5">' + cursorSVG() + '<span class="st-ripple"></span></div>' +
    '</div>';
  }

  /* ── Scene 06: Portfolio X-Ray & Live Swing Breakout Radar ── */
  function scenePortfolio() {
    return '<div class="st-scene st-s6">' +
      '<div class="st-xray-box">' +
        '<div class="st-river-hd"><b>Portfolio X-Ray</b><span class="st-badge is-gain">HEALTH 84 / 100</span></div>' +
        '<div class="st-xray-row">' +
          '<svg class="st-donut" viewBox="0 0 110 110" aria-hidden="true">' +
            '<circle cx="55" cy="55" r="40" class="st-d-bg"/>' +
            '<circle cx="55" cy="55" r="40" class="st-d-a"/>' +
            '<circle cx="55" cy="55" r="40" class="st-d-b"/>' +
          '</svg>' +
          '<div class="st-xray-list">' +
            '<div class="st-xl is-d1"><b>Healthcare</b><span>32% · Sector Inflow</span></div>' +
            '<div class="st-xl is-d2"><b>Capital Goods</b><span>28% · Leaders</span></div>' +
            '<div class="st-xl is-d3"><b>Financials</b><span>24% · Core</span></div>' +
            '<div class="st-xl is-d4"><b>Overlap Check</b><span class="is-gain">Balanced · Low Drag</span></div>' +
          '</div>' +
        '</div>' +
      '</div>' +
      '<div class="st-alert-col">' +
        '<div class="st-alert is-d1">' +
          '<span class="st-badge is-gain">SWING RADAR · LIVE</span>' +
          '<b>AJAXENGG crossed ₹617.00</b>' +
          '<small>IPO High-Tight Base · 3.1× volume · Stop ₹579</small>' +
        '</div>' +
        '<div class="st-alert is-d2">' +
          '<span class="st-badge is-gold">EARNINGS ALERT</span>' +
          '<b>Results calendar · 3 holdings this week</b>' +
          '<small>Concall transcripts &amp; filings linked in one click</small>' +
        '</div>' +
      '</div>' +
      '<div class="st-cur-wrap is-c6">' + cursorSVG() + '<span class="st-ripple"></span></div>' +
    '</div>';
  }

  function runAction(action) {
    close();
    if (action === 'morning') {
      if (window.AltahaNav && window.AltahaNav.go) window.AltahaNav.go('research', 'ideahub');
      setTimeout(function () {
        if (window.AltahaMorningWatchlist && window.AltahaMorningWatchlist.open) {
          window.AltahaMorningWatchlist.open();
        }
      }, 120);
      return;
    }
    if (action === 'stock') {
      if (window.AltahaOpenStock) window.AltahaOpenStock('AJAXENGG', 'demo');
      else location.href = 'stock.html?ticker=AJAXENGG';
      return;
    }
    var map = {
      flows: ['discover', 'flows'],
      query: ['research', 'query'],
      battle: ['discover', 'battle'],
      portfolio: ['portfolio', 'portfolio'],
    };
    var target = map[action];
    if (target) {
      if (window.AltahaNav && window.AltahaNav.go) window.AltahaNav.go(target[0], target[1]);
      else location.hash = '#' + target[0] + '/' + target[1];
    }
  }

  function fmtTime(ms) {
    var s = Math.max(0, Math.floor(ms / 1000));
    var m = Math.floor(s / 60);
    var r = s % 60;
    return m + ':' + (r < 10 ? '0' : '') + r;
  }

  function updateBars() {
    if (!_modal) return;
    var segs = _modal.querySelectorAll('.st-seg-fill');
    var pct = Math.min(100, (_state.elapsed / DURATION_MS) * 100);
    segs.forEach(function (el, i) {
      el.style.width = (i < _state.idx ? 100 : i > _state.idx ? 0 : pct).toFixed(2) + '%';
    });
    var tm = _modal.querySelector('[data-st-time]');
    if (tm) {
      var curMs = _state.idx * DURATION_MS + _state.elapsed;
      var totMs = CHAPTERS.length * DURATION_MS;
      tm.textContent = fmtTime(curMs) + ' / ' + fmtTime(totMs);
    }
  }

  function paintScene() {
    if (!_modal) return;
    var ch = CHAPTERS[_state.idx] || CHAPTERS[0];
    var stage = _modal.querySelector('[data-st-stage]');
    if (stage) {
      stage.innerHTML = ch.scene() +
        '<div class="st-capbar">' +
          '<span class="st-cap-num">' + ch.num + '</span>' +
          '<span class="st-cap-k">' + ch.kicker + '</span>' +
          '<span class="st-cap-txt">' + ch.caption + '</span>' +
          '<span class="st-cap-tag">ILLUSTRATIVE DATA</span>' +
        '</div>';
    }
    var cta = _modal.querySelector('[data-st-cta]');
    if (cta) {
      cta.dataset.stAction = ch.action;
      cta.textContent = ch.cta + ' ↗';
    }
    _modal.querySelectorAll('[data-st-jump]').forEach(function (b, i) {
      var on = i === _state.idx;
      b.classList.toggle('is-on', on);
      b.setAttribute('aria-current', on ? 'true' : 'false');
    });
    var pp = _modal.querySelector('[data-st-toggle]');
    if (pp) {
      pp.setAttribute('aria-label', _state.playing ? 'Pause demo' : 'Play demo');
      pp.textContent = _state.playing ? '❚❚ Pause' : '▶ Play';
    }
    var sp = _modal.querySelector('[data-st-speed]');
    if (sp) sp.textContent = _state.speed + '×';
    _modal.classList.toggle('is-paused', !_state.playing);
    updateBars();
  }

  function stopLoop() {
    if (_state.raf) { cancelAnimationFrame(_state.raf); _state.raf = null; }
  }

  function tick(now) {
    if (!_state.open || !_state.playing) { _state.raf = null; return; }
    if (!_state.lastTick) _state.lastTick = now;
    var dt = Math.min(120, now - _state.lastTick) * _state.speed;
    _state.lastTick = now;
    _state.elapsed += dt;
    if (_state.elapsed >= DURATION_MS) {
      _state.elapsed = 0;
      _state.idx = (_state.idx + 1) % CHAPTERS.length;
      paintScene();
    } else {
      updateBars();
    }
    _state.raf = requestAnimationFrame(tick);
  }

  function startLoop() {
    stopLoop();
    if (!_state.open || !_state.playing) return;
    _state.lastTick = 0;
    _state.raf = requestAnimationFrame(tick);
  }

  function go(idx) {
    _state.idx = (idx + CHAPTERS.length) % CHAPTERS.length;
    _state.elapsed = 0;
    paintScene();
    if (_state.playing) startLoop();
  }

  function togglePlay() {
    _state.playing = !_state.playing;
    paintScene();
    if (_state.playing) startLoop();
    else stopLoop();
  }

  function ensureModal() {
    if (_modal && document.body.contains(_modal)) return _modal;
    var el = document.createElement('div');
    el.id = 'st-modal';
    el.className = 'st-modal';
    el.hidden = true;
    el.innerHTML =
      '<div class="st-scrim" data-st-close></div>' +
      '<div class="st-box" role="dialog" aria-modal="true" aria-labelledby="st-title" tabindex="-1">' +
        '<header class="st-hd">' +
          '<div class="st-hd-l">' +
            '<span class="st-hd-orb" aria-hidden="true">' +
              '<svg viewBox="0 0 24 24"><polygon points="8,5 19,12 8,19" fill="currentColor"/></svg>' +
            '</span>' +
            '<div>' +
              '<h2 id="st-title">Altaha Screener tour</h2>' +
              '<p class="st-sub">48-second guided demo · Ideas, 0–100 Scores, Money Flow, Screener, Charts &amp; Portfolio</p>' +
            '</div>' +
          '</div>' +
          '<div class="st-hd-r">' +
            '<button type="button" class="st-cta" data-st-cta data-st-action="morning">Open Stock Ideas ↗</button>' +
            '<button type="button" class="st-x" data-st-close aria-label="Close demo">×</button>' +
          '</div>' +
        '</header>' +
        '<div class="st-stage-wrap">' +
          '<div class="st-stage" data-st-stage></div>' +
        '</div>' +
        '<div class="st-rail" role="tablist" aria-label="Demo chapters">' +
          CHAPTERS.map(function (c, i) {
            return '<button type="button" class="st-seg" data-st-jump="' + i + '" aria-label="Chapter ' + c.num + ': ' + c.kicker + '">' +
              '<span class="st-seg-track"><i class="st-seg-fill"></i></span>' +
              '<span class="st-seg-lbl"><b>' + c.num + '</b> ' + c.short + '</span>' +
            '</button>';
          }).join('') +
        '</div>' +
        '<footer class="st-ctrl">' +
          '<div class="st-ctrl-l">' +
            '<button type="button" class="st-btn" data-st-toggle>❚❚ Pause</button>' +
            '<button type="button" class="st-btn" data-st-prev aria-label="Previous chapter">←</button>' +
            '<button type="button" class="st-btn" data-st-next aria-label="Next chapter">→</button>' +
            '<span class="st-time" data-st-time>0:00 / 0:49</span>' +
          '</div>' +
          '<div class="st-ctrl-r">' +
            '<button type="button" class="st-btn" data-st-speed aria-label="Playback speed">1×</button>' +
            '<span class="st-hint">Space · ←/→ · Esc</span>' +
          '</div>' +
        '</footer>' +
      '</div>';

    document.body.appendChild(el);
    el.addEventListener('click', function (e) {
      var t = e.target;
      if (t.closest && t.closest('[data-st-close]')) { close(); return; }
      if (t.closest && t.closest('[data-st-toggle]')) { togglePlay(); return; }
      if (t.closest && t.closest('[data-st-prev]')) { go(_state.idx - 1); return; }
      if (t.closest && t.closest('[data-st-next]')) { go(_state.idx + 1); return; }
      if (t.closest && t.closest('[data-st-speed]')) {
        _state.speed = _state.speed === 1 ? 1.5 : 1;
        paintScene();
        return;
      }
      var jp = t.closest && t.closest('[data-st-jump]');
      if (jp) { go(Number(jp.dataset.stJump) || 0); return; }
      var cta = t.closest && t.closest('[data-st-cta]');
      if (cta) { runAction(cta.dataset.stAction); }
    });

    document.addEventListener('keydown', function (e) {
      if (!_state.open) return;
      if (e.key === 'Escape') { e.preventDefault(); close(); }
      else if (e.key === 'ArrowRight') { e.preventDefault(); go(_state.idx + 1); }
      else if (e.key === 'ArrowLeft') { e.preventDefault(); go(_state.idx - 1); }
      else if (e.key === ' ' && !/BUTTON|INPUT|TEXTAREA|SELECT/.test((document.activeElement || {}).tagName || '')) {
        e.preventDefault(); togglePlay();
      }
    });

    _modal = el;
    return el;
  }

  function open(startIdx) {
    var el = ensureModal();
    _state.lastFocus = document.activeElement;
    _state.idx = typeof startIdx === 'number' ? Math.max(0, Math.min(CHAPTERS.length - 1, startIdx)) : 0;
    _state.elapsed = 0;
    _state.playing = !reducedMotion();
    _state.open = true;
    try { localStorage.setItem(SEEN_KEY, '1'); } catch (e) {}
    var btn = document.getElementById('sh-demo');
    if (btn) btn.classList.remove('is-fresh');
    el.hidden = false;
    document.documentElement.classList.add('st-locked');
    paintScene();
    requestAnimationFrame(function () {
      el.classList.add('is-open');
      var box = el.querySelector('.st-box');
      if (box) box.focus();
    });
    if (_state.playing) startLoop();
    if (window.AltahaTrack) window.AltahaTrack('screener_demo_opened', {});
  }

  function close() {
    if (!_modal || !_state.open) return;
    _state.open = false;
    stopLoop();
    _modal.classList.remove('is-open');
    document.documentElement.classList.remove('st-locked');
    _modal.hidden = true;
    if (_state.lastFocus && _state.lastFocus.focus && document.contains(_state.lastFocus)) {
      _state.lastFocus.focus();
    }
  }

  return {
    open: open,
    close: close,
    go: go,
    togglePlay: togglePlay,
    chapters: CHAPTERS,
  };
});
