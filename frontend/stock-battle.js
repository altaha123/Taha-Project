/* ═══════════════════════════════════════════════════════════════════════════
   Altaha Screener — stock-battle.js
   Stock Battle Arena: 1v1 head-to-head showdown inside Market (#discover/battle).

   Fetches both fighters in parallel from /analyze?ticker=<SYM>.NS, computes a
   6-axis SVG radar comparison and round-by-round Tale of the Tape tug-of-war,
   and crowns a winner with a plain-English CA verdict + 1-click shareable text.
   ═══════════════════════════════════════════════════════════════════════════ */
(function () {
  'use strict';

  var API = (typeof API_BASE !== 'undefined' && API_BASE)
    ? API_BASE : (window.API_BASE || 'https://taha-project.onrender.com');

  var RIVALRIES = [
    { a: 'TRENT',      b: 'TITAN',      tag: 'Retail Titans' },
    { a: 'BEL',        b: 'HAL',        tag: 'Defence Giants' },
    { a: 'HDFCBANK',   b: 'ICICIBANK',  tag: 'Private Banks' },
    { a: 'TCS',        b: 'INFY',       tag: 'IT Bellwethers' },
    { a: 'DIXON',      b: 'KAYNES',     tag: 'EMS Rockets' },
    { a: 'BAJFINANCE', b: 'JIOFIN',     tag: 'FinTech vs NBFC' }
  ];

  var booted = false;
  var cache = {};
  var state = { a: 'BEL', b: 'HAL', busy: false, seq: 0, last: null };

  function $(id) { return document.getElementById(id); }
  function esc(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }
  function num(v) {
    var n = Number(v);
    return (v !== null && v !== undefined && v !== '' && isFinite(n)) ? n : null;
  }
  function clamp(v, lo, hi) { return Math.max(lo, Math.min(hi, v)); }
  function cleanSym(s) {
    return String(s || '').trim().toUpperCase().replace(/\.(NS|BO)$/i, '').replace(/[^A-Z0-9&_-]/g, '');
  }
  function fmtPrice(v, cur) {
    var n = num(v);
    if (n === null) return '—';
    var pfx = (!cur || cur === 'INR') ? '₹' : '$';
    return pfx + n.toLocaleString('en-IN', { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  }
  function fmtCap(v, cur) {
    var n = num(v);
    if (n === null || n <= 0) return '—';
    if (!cur || cur === 'INR') {
      if (n >= 1e7) return '₹' + Math.round(n / 1e7).toLocaleString('en-IN') + ' Cr';
      if (n >= 1e5) return '₹' + (n / 1e5).toFixed(1) + ' L';
    }
    return '₹' + Math.round(n).toLocaleString('en-IN');
  }
  function fmtPct(v, dp) {
    var n = num(v);
    return n === null ? '—' : n.toFixed(dp == null ? 1 : dp) + '%';
  }
  function fmtX(v, dp) {
    var n = num(v);
    return n === null ? '—' : n.toFixed(dp == null ? 1 : dp) + '×';
  }

  function logoHtml(sym, side) {
    var safe = cleanSym(sym);
    var init = safe.slice(0, 2) || 'EQ';
    return '<span class="sba-logo is-' + side + '" aria-hidden="true"><i>' + esc(init) + '</i>' +
      (safe ? '<img loading="lazy" decoding="async" alt="" src="https://images.dhan.co/symbol/' +
        encodeURIComponent(safe) + '.png" onerror="this.remove()">' : '') +
      '</span>';
  }

  /* Extract normalized fighter stats from /analyze payload */
  function extract(d, fallbackSym) {
    d = d || {};
    var sym = cleanSym(d.symbol || fallbackSym);
    var r = d.ratios || {};
    var sc = d.scoring || {};
    var t = d.technical || {};
    var f = d.fundamental || {};
    var v4 = d.altaha_score_v4 || {};
    var pillars = v4.pillars || sc.pillars || {};

    var overall = num(sc.score);
    if (overall === null) overall = num(v4.score);
    if (overall === null && num(t.score) !== null && num(f.score) !== null) {
      overall = Math.round((Number(t.score) + Number(f.score)) / 2);
    }
    var tech = num(t.score);
    var fund = num(f.score);
    var pe = num(r.pe);
    var pb = num(r.price_to_book);
    var roe = num(r.roe);
    var roce = num(r.roce);
    var de = num(r.debt_to_equity);
    var fscore = num(f.f_score);
    var mcap = num(r.market_cap);
    var chg = num(d.change_pct);

    var secStr = String(d.sector || d.industry || '').toLowerCase();
    var isLender = /(bank|finance|nbfc|insurance|lender|financial)/.test(secStr) ||
      (sc.model && sc.model.key === 'lender');

    /* 6-axis normalized 0..100 radar coordinates */
    function pVal(k, fallback) {
      var p = pillars[k];
      var v = (p && typeof p === 'object') ? num(p.score) : num(p);
      return v !== null ? clamp(Math.round(v), 5, 100) : fallback;
    }
    var axScore = overall !== null ? clamp(Math.round(overall), 5, 100) : 50;
    var axQuality = pVal('quality', fund !== null ? clamp(Math.round(fund), 10, 100)
      : (roe !== null ? clamp(Math.round(roe * 3.2), 10, 100) : 50));
    var axGrowth = pVal('growth', pVal('acceleration', fund !== null ? clamp(Math.round(fund), 10, 100) : 50));
    var axValue = pVal('value', pe !== null && pe > 0 ? clamp(Math.round(108 - pe * 1.4), 12, 96) : 50);
    var axMomentum = pVal('momentum', tech !== null ? clamp(Math.round(tech), 10, 100) : 50);
    var axStrength = pVal('financial_strength', fscore !== null ? clamp(Math.round((fscore / 9) * 100), 10, 100)
      : (de !== null && de >= 0 ? clamp(Math.round(92 - de * 28), 10, 95) : 55));

    return {
      sym: sym,
      name: d.name || sym,
      sector: d.sector || d.industry || 'NSE Equity',
      currency: d.currency || 'INR',
      price: num(d.price),
      change_pct: chg,
      band: sc.band || (overall != null ? (overall >= 60 ? 'Strong' : overall >= 55 ? 'Good' : overall >= 40 ? 'Average' : 'Weak') : 'Unranked'),
      overall: overall,
      tech: tech,
      fund: fund,
      pe: pe,
      pb: pb,
      roe: roe,
      roce: roce,
      de: de,
      fscore: fscore,
      mcap: mcap,
      isLender: isLender,
      axes: [axScore, axQuality, axGrowth, axValue, axMomentum, axStrength]
    };
  }

  /* Build head-to-head rounds */
  function buildRounds(A, B) {
    var defs = [
      { label: 'Altaha Score',       a: A.overall, b: B.overall, fmt: function (v) { return v == null ? '—' : Math.round(v) + ' / 100'; }, mode: 'high' },
      { label: 'Momentum Score',     a: A.tech,    b: B.tech,    fmt: function (v) { return v == null ? '—' : Math.round(v) + ' / 100'; }, mode: 'high' },
      { label: 'Fundamental Score',  a: A.fund,    b: B.fund,    fmt: function (v) { return v == null ? '—' : Math.round(v) + ' / 100'; }, mode: 'high' },
      { label: 'Valuation (P/E)',    a: A.pe,      b: B.pe,      fmt: function (v) { return fmtX(v, 1); }, mode: 'low_pos' },
      { label: 'Return on Equity',   a: A.roe,     b: B.roe,     fmt: function (v) { return fmtPct(v, 1); }, mode: 'high' },
      { label: 'ROCE',               a: A.roce,    b: B.roce,    fmt: function (v) { return fmtPct(v, 1); }, mode: 'high', skip: A.isLender || B.isLender },
      { label: 'Piotroski F-Score',  a: A.fscore,  b: B.fscore,  fmt: function (v) { return v == null ? '—' : Math.round(v) + ' / 9'; }, mode: 'high' },
      { label: 'Market Cap',         a: A.mcap,    b: B.mcap,    fmt: function (v) { return fmtCap(v, 'INR'); }, mode: 'info' }
    ];

    var winsA = 0, winsB = 0, ties = 0;
    var rounds = [];
    defs.forEach(function (r) {
      if (r.skip) return;
      if (r.a === null && r.b === null) return;
      var win = 'tie';
      if (r.mode === 'high' && r.a !== null && r.b !== null) {
        if (Math.abs(r.a - r.b) > 0.05) win = r.a > r.b ? 'a' : 'b';
      } else if (r.mode === 'low_pos' && r.a !== null && r.b !== null && r.a > 0 && r.b > 0) {
        if (Math.abs(r.a - r.b) > 0.2) win = r.a < r.b ? 'a' : 'b';
      }
      if (r.mode !== 'info') {
        if (win === 'a') winsA++;
        else if (win === 'b') winsB++;
        else if (r.a !== null && r.b !== null) ties++;
      }
      /* Compute bar fill percentages (relative to max of the pair) */
      var wa = 0, wb = 0;
      if (r.a !== null || r.b !== null) {
        var aa = Math.max(0, r.a || 0), bb = Math.max(0, r.b || 0);
        var mx = Math.max(aa, bb, 1);
        wa = r.a !== null ? Math.max(8, Math.round((aa / mx) * 100)) : 0;
        wb = r.b !== null ? Math.max(8, Math.round((bb / mx) * 100)) : 0;
      }
      rounds.push({
        label: r.label, aTxt: r.fmt(r.a), bTxt: r.fmt(r.b),
        win: win, info: r.mode === 'info', wa: wa, wb: wb
      });
    });

    var champ = winsA > winsB ? 'a' : (winsB > winsA ? 'b' : 'tie');
    return { rounds: rounds, winsA: winsA, winsB: winsB, ties: ties, champ: champ };
  }

  /* 6-axis animated hexagonal SVG Radar Chart */
  function radarSvg(A, B) {
    var LABELS = ['Score', 'Quality', 'Growth', 'Value', 'Momentum', 'Strength'];
    var cx = 180, cy = 152, R = 104, N = 6;
    function pt(i, frac) {
      var ang = -Math.PI / 2 + (i * 2 * Math.PI) / N;
      return [cx + Math.cos(ang) * R * frac, cy + Math.sin(ang) * R * frac];
    }
    var rings = [0.25, 0.5, 0.75, 1].map(function (f) {
      var pts = [];
      for (var i = 0; i < N; i++) { var p = pt(i, f); pts.push(p[0].toFixed(1) + ',' + p[1].toFixed(1)); }
      return '<polygon class="sba-r-grid" points="' + pts.join(' ') + '"/>';
    }).join('');
    var spokes = '', labs = '';
    for (var i = 0; i < N; i++) {
      var p1 = pt(i, 1), pl = pt(i, 1.22);
      spokes += '<line class="sba-r-spoke" x1="' + cx + '" y1="' + cy + '" x2="' + p1[0].toFixed(1) + '" y2="' + p1[1].toFixed(1) + '"/>';
      labs += '<text class="sba-r-lab" x="' + pl[0].toFixed(1) + '" y="' + (pl[1] + 4).toFixed(1) + '" text-anchor="middle">' + LABELS[i] + '</text>';
    }
    function poly(axes, cls) {
      var pts = [], dots = '';
      for (var j = 0; j < N; j++) {
        var f = clamp((axes[j] || 0) / 100, 0.08, 1);
        var p = pt(j, f);
        pts.push(p[0].toFixed(1) + ',' + p[1].toFixed(1));
        dots += '<circle class="sba-r-dot ' + cls + '" cx="' + p[0].toFixed(1) + '" cy="' + p[1].toFixed(1) + '" r="3.5"/>';
      }
      return '<g class="sba-r-series ' + cls + '"><polygon class="sba-r-poly ' + cls + '" points="' + pts.join(' ') + '"/>' + dots + '</g>';
    }
    return '<svg class="sba-radar-svg" viewBox="0 0 360 304" role="img" aria-label="Head-to-head radar chart comparing ' +
      esc(A.sym) + ' and ' + esc(B.sym) + '">' +
      rings + spokes + poly(A.axes, 'is-a') + poly(B.axes, 'is-b') + labs +
    '</svg>';
  }

  function scoreRing(val, side) {
    var r = 28, circ = 2 * Math.PI * r;
    var pct = val == null ? 0 : clamp(val, 0, 100) / 100;
    var off = circ * (1 - pct);
    return '<div class="sba-ring is-' + side + '">' +
      '<svg viewBox="0 0 68 68" aria-hidden="true">' +
        '<circle class="sba-ring-t" cx="34" cy="34" r="' + r + '"/>' +
        '<circle class="sba-ring-v" cx="34" cy="34" r="' + r + '" style="stroke-dasharray:' + circ.toFixed(1) + ';--sba-off:' + off.toFixed(1) + ';stroke-dashoffset:' + off.toFixed(1) + '"/>' +
      '</svg>' +
      '<b>' + (val == null ? '—' : Math.round(val)) + '</b>' +
    '</div>';
  }

  function fighterCard(F, side, isWinner, wins, oppWins) {
    var chg = F.change_pct;
    var chgCls = chg == null ? '' : (chg > 0 ? 'up' : (chg < 0 ? 'dn' : ''));
    var chgTxt = chg == null ? '' : ((chg > 0 ? '+' : '') + chg.toFixed(2) + '%');
    return '<article class="sba-fighter is-' + side + (isWinner ? ' is-winner' : '') + '">' +
      '<div class="sba-f-top">' +
        logoHtml(F.sym, side) +
        '<div class="sba-f-id">' +
          '<div class="sba-f-sym-row">' +
            '<a class="sba-f-sym" href="stock.html?ticker=' + encodeURIComponent(F.sym) + '">' + esc(F.sym) + '</a>' +
            (isWinner ? '<span class="sba-crown">Winner · ' + wins + '–' + oppWins + '</span>' : '') +
          '</div>' +
          '<div class="sba-f-name">' + esc(F.name) + '</div>' +
          '<span class="sba-f-sec">' + esc(F.sector) + '</span>' +
        '</div>' +
        scoreRing(F.overall, side) +
      '</div>' +
      '<div class="sba-f-foot">' +
        '<div class="sba-f-px"><b>' + esc(fmtPrice(F.price, F.currency)) + '</b>' +
          (chgTxt ? '<span class="sba-chg ' + chgCls + '">' + esc(chgTxt) + '</span>' : '') +
        '</div>' +
        '<span class="sba-band">' + esc(F.band) + '</span>' +
      '</div>' +
    '</article>';
  }

  function buildVerdict(A, B, res) {
    var aWins = res.rounds.filter(function (r) { return !r.info && r.win === 'a'; }).map(function (r) { return r.label; });
    var bWins = res.rounds.filter(function (r) { return !r.info && r.win === 'b'; }).map(function (r) { return r.label; });
    if (res.champ === 'tie') {
      return 'Dead heat (' + res.winsA + '–' + res.winsB + '): ' + A.sym + ' leads on ' +
        (aWins.slice(0, 2).join(' & ') || 'selected checks') + ', while ' + B.sym + ' counters on ' +
        (bWins.slice(0, 2).join(' & ') || 'its own strengths') + '.';
    }
    var W = res.champ === 'a' ? A : B, L = res.champ === 'a' ? B : A;
    var wList = res.champ === 'a' ? aWins : bWins;
    var lList = res.champ === 'a' ? bWins : aWins;
    var scoreStr = Math.max(res.winsA, res.winsB) + '–' + Math.min(res.winsA, res.winsB);
    return W.sym + ' takes the showdown ' + scoreStr + ' over ' + L.sym + ' — winning on ' +
      wList.slice(0, 3).join(', ') +
      (lList.length ? ', while ' + L.sym + ' holds the edge on ' + lList.slice(0, 2).join(' & ') + '.' : '.');
  }

  function renderArena(A, B) {
    var out = $('sba-arena');
    if (!out) return;
    var res = buildRounds(A, B);
    var verdict = buildVerdict(A, B, res);
    state.last = { A: A, B: B, res: res, verdict: verdict };

    var roundsHtml = res.rounds.map(function (r, idx) {
      return '<div class="sba-round" style="--sba-i:' + idx + '">' +
        '<div class="sba-r-val is-a' + (r.win === 'a' ? ' is-win' : '') + '">' +
          (r.win === 'a' ? '<span class="sba-win-dot" aria-label="Winner">★</span>' : '') +
          '<b>' + esc(r.aTxt) + '</b>' +
        '</div>' +
        '<div class="sba-r-mid">' +
          '<div class="sba-r-lbl">' + esc(r.label) + '</div>' +
          '<div class="sba-tug" aria-hidden="true">' +
            '<div class="sba-tug-l"><span class="sba-bar is-a' + (r.win === 'a' ? ' is-win' : '') + '" style="--sba-w:' + r.wa + '%"></span></div>' +
            '<div class="sba-tug-r"><span class="sba-bar is-b' + (r.win === 'b' ? ' is-win' : '') + '" style="--sba-w:' + r.wb + '%"></span></div>' +
          '</div>' +
        '</div>' +
        '<div class="sba-r-val is-b' + (r.win === 'b' ? ' is-win' : '') + '">' +
          '<b>' + esc(r.bTxt) + '</b>' +
          (r.win === 'b' ? '<span class="sba-win-dot" aria-label="Winner">★</span>' : '') +
        '</div>' +
      '</div>';
    }).join('');

    out.innerHTML =
      '<div class="sba-faceoff">' +
        fighterCard(A, 'a', res.champ === 'a', res.winsA, res.winsB) +
        '<div class="sba-vs-mid" aria-hidden="true"><span>VS</span><small>' + res.winsA + ' – ' + res.winsB + '</small></div>' +
        fighterCard(B, 'b', res.champ === 'b', res.winsB, res.winsA) +
      '</div>' +
      '<div class="sba-verdict">' +
        '<div class="sba-verdict-top">' +
          '<span class="sba-v-eyebrow">Tale of the Tape</span>' +
          '<button type="button" class="sba-copy-btn" id="sba-copy">Copy Scorecard</button>' +
        '</div>' +
        '<p class="sba-v-text">' + esc(verdict) + '</p>' +
        '<div class="sba-v-links">' +
          '<a class="sba-open-link" href="stock.html?ticker=' + encodeURIComponent(A.sym) + '">Open ' + esc(A.sym) + ' Dossier →</a>' +
          '<a class="sba-open-link" href="stock.html?ticker=' + encodeURIComponent(B.sym) + '">Open ' + esc(B.sym) + ' Dossier →</a>' +
        '</div>' +
      '</div>' +
      '<div class="sba-grid">' +
        '<section class="sba-panel sba-radar-panel">' +
          '<div class="sba-panel-h"><h3>6-Axis DNA Radar</h3>' +
            '<div class="sba-legend">' +
              '<span><i class="sba-dot is-a"></i>' + esc(A.sym) + '</span>' +
              '<span><i class="sba-dot is-b"></i>' + esc(B.sym) + '</span>' +
            '</div>' +
          '</div>' +
          radarSvg(A, B) +
        '</section>' +
        '<section class="sba-panel sba-rounds-panel">' +
          '<div class="sba-panel-h"><h3>Round-by-Round Scorecard</h3>' +
            '<span class="sba-tally">' + esc(A.sym) + ' ' + res.winsA + ' · ' + res.winsB + ' ' + esc(B.sym) + '</span>' +
          '</div>' +
          '<div class="sba-rounds">' + roundsHtml + '</div>' +
        '</section>' +
      '</div>';

    var copyBtn = $('sba-copy');
    if (copyBtn) {
      copyBtn.addEventListener('click', function () {
        var txt = 'Altaha Stock Battle: ' + A.sym + ' vs ' + B.sym + '\n' +
          verdict + '\n' +
          res.rounds.map(function (r) { return r.label + ': ' + A.sym + ' ' + r.aTxt + ' vs ' + B.sym + ' ' + r.bTxt; }).join('\n') +
          '\nhttps://altahascreener.in/#discover/battle';
        if (navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard.writeText(txt).then(function () {
            copyBtn.textContent = 'Copied!';
            setTimeout(function () { copyBtn.textContent = 'Copy Scorecard'; }, 1800);
          }).catch(function () {});
        }
      });
    }
  }

  function fetchStock(sym) {
    var s = cleanSym(sym);
    if (cache[s]) return Promise.resolve(cache[s]);
    return fetch(API + '/analyze?ticker=' + encodeURIComponent(s + '.NS'))
      .then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); })
      .then(function (d) {
        if (!d || d.error) throw new Error((d && d.error) || 'Not found');
        cache[s] = d;
        return d;
      });
  }

  function fight(symA, symB) {
    var a = cleanSym(symA), b = cleanSym(symB);
    var out = $('sba-arena');
    if (!out) return;
    if (!a || !b) {
      out.innerHTML = '<div class="sba-empty">Enter two NSE ticker symbols above (for example, BEL and HAL) to launch a showdown.</div>';
      return;
    }
    if (a === b) {
      out.innerHTML = '<div class="sba-empty">Pick two different stocks — ' + esc(a) + ' cannot battle itself.</div>';
      return;
    }
    state.a = a; state.b = b;
    var inpA = $('sba-in-a'), inpB = $('sba-in-b');
    if (inpA) inpA.value = a;
    if (inpB) inpB.value = b;

    var mySeq = ++state.seq;
    out.innerHTML =
      '<div class="sba-loading" aria-busy="true">' +
        '<div class="sba-pulse-ring"></div>' +
        '<b>Stepping into the arena: ' + esc(a) + ' vs ' + esc(b) + '…</b>' +
        '<span>Comparing Altaha Score, fundamentals, valuation &amp; momentum</span>' +
      '</div>';

    Promise.all([fetchStock(a), fetchStock(b)])
      .then(function (pair) {
        if (mySeq !== state.seq) return;
        renderArena(extract(pair[0], a), extract(pair[1], b));
      })
      .catch(function (err) {
        if (mySeq !== state.seq) return;
        out.innerHTML = '<div class="sba-empty">Could not load both stocks (' + esc(err && err.message ? err.message : 'network error') +
          '). Check the NSE ticker spelling and try again.</div>';
      });
  }

  function mount() {
    var root = $('sba-root');
    if (!root || booted) return;
    booted = true;

    var presets = RIVALRIES.map(function (r) {
      return '<button type="button" class="sba-preset" data-a="' + esc(r.a) + '" data-b="' + esc(r.b) + '">' +
        '<b>' + esc(r.a) + '</b> <i>vs</i> <b>' + esc(r.b) + '</b>' +
        '<span>' + esc(r.tag) + '</span>' +
      '</button>';
    }).join('');

    root.innerHTML =
      '<div class="sba-stage">' +
        '<header class="sba-head">' +
          '<div class="sba-eyebrow">Market Arena · 1v1 Head-to-Head</div>' +
          '<h2>Stock <i>Battle</i> Arena</h2>' +
          '<p>Put any two NSE stocks in the ring — compare Altaha Score, valuation, ROE/ROCE, momentum &amp; Piotroski strength side by side.</p>' +
        '</header>' +
        '<form class="sba-form-bar" id="sba-form" autocomplete="off">' +
          '<label class="sba-field is-a"><span>Corner A</span>' +
            '<input id="sba-in-a" type="text" value="' + esc(state.a) + '" placeholder="e.g. BEL" maxlength="20" aria-label="First stock symbol">' +
          '</label>' +
          '<button type="button" class="sba-swap" id="sba-swap" title="Swap fighters" aria-label="Swap stocks">⇄</button>' +
          '<label class="sba-field is-b"><span>Corner B</span>' +
            '<input id="sba-in-b" type="text" value="' + esc(state.b) + '" placeholder="e.g. HAL" maxlength="20" aria-label="Second stock symbol">' +
          '</label>' +
          '<button type="submit" class="sba-go">Fight</button>' +
        '</form>' +
        '<div class="sba-presets" role="group" aria-label="Classic NSE rivalries">' + presets + '</div>' +
        '<div id="sba-arena"></div>' +
      '</div>';

    $('sba-form').addEventListener('submit', function (e) {
      e.preventDefault();
      fight($('sba-in-a').value, $('sba-in-b').value);
    });
    $('sba-swap').addEventListener('click', function () {
      var a = $('sba-in-a').value, b = $('sba-in-b').value;
      $('sba-in-a').value = b; $('sba-in-b').value = a;
      fight(b, a);
    });
    root.querySelectorAll('.sba-preset').forEach(function (btn) {
      btn.addEventListener('click', function () {
        fight(btn.getAttribute('data-a'), btn.getAttribute('data-b'));
      });
    });

    fight(state.a, state.b);
  }

  function watch() {
    var view = $('view-battle');
    if (!view) return;
    var obs = new MutationObserver(function () {
      if (view.style.display !== 'none' && !booted) mount();
    });
    obs.observe(view, { attributes: true, attributeFilter: ['style'] });
    if (view.style.display !== 'none' && !booted) mount();
  }

  window.AltahaStockBattle = { fight: fight, mount: mount };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', watch);
  else watch();
})();
