/* ═══════════════════════════════════════════════════════════════════════════
   Altaha Screener — heatmap.js
   Live Finviz-style NSE Market Heatmap (#discover/heatmap).

   Squarified nested sector treemap of live NSE flagship stocks across all 11
   sectors, with three switchable lenses (Today's Move, Altaha Score, 12M Trend),
   sector zoom, instant search highlighting, breadth pulse bar, and 1-click
   jump into any Stock Page or 1v1 Stock Battle.
   ═══════════════════════════════════════════════════════════════════════════ */
(function () {
  'use strict';

  var API = (typeof API_BASE !== 'undefined' && API_BASE)
    ? API_BASE
    : (window.API_BASE || 'https://taha-project.onrender.com');

  function $(id) { return document.getElementById(id); }
  function esc(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }
  function num(v) {
    if (v == null || v === '' || isNaN(Number(v))) return null;
    return Number(v);
  }
  function fmtPct(v) {
    var n = num(v);
    if (n === null) return '—';
    return (n > 0 ? '+' : '') + n.toFixed(n >= 10 || n <= -10 ? 1 : 2) + '%';
  }
  function fmtPx(v) {
    var n = num(v);
    if (n === null) return '—';
    return '\u20b9' + n.toLocaleString('en-IN', { minimumFractionDigits: n >= 1000 ? 0 : 1, maximumFractionDigits: n >= 1000 ? 0 : 2 });
  }
  function fmtCapCr(cr) {
    var n = num(cr);
    if (n === null || n <= 0) return '—';
    if (n >= 100000) return '\u20b9' + (n / 100000).toFixed(2) + 'L Cr';
    return '\u20b9' + Math.round(n).toLocaleString('en-IN') + ' Cr';
  }

  /* ── Squarified Treemap (Bruls-Huizing-van Wijk) ─────────────────────────
     Returns array of { x, y, w, h, data } strictly inside [x, x+w] x [y, y+h]. */
  function squarify(items, x, y, w, h) {
    if (!items.length || w <= 0 || h <= 0) return [];
    var total = 0;
    for (var i = 0; i < items.length; i++) total += Math.max(0.0001, items[i].weight);
    var scale = (w * h) / total;
    var areas = items.map(function (it) {
      return { area: Math.max(0.0001, it.weight) * scale, data: it.data };
    });

    var out = [];
    var rx = x, ry = y, rw = w, rh = h;
    var idx = 0;

    function worstAspect(row, side) {
      if (!row.length || side <= 0) return Infinity;
      var s = 0, mx = 0, mn = Infinity;
      for (var k = 0; k < row.length; k++) {
        var a = row[k].area;
        s += a;
        if (a > mx) mx = a;
        if (a < mn) mn = a;
      }
      var s2 = s * s, w2 = side * side;
      return Math.max((w2 * mx) / s2, s2 / (w2 * mn));
    }

    function placeRow(row) {
      var s = 0;
      for (var k = 0; k < row.length; k++) s += row[k].area;
      if (rw >= rh) {
        var colW = rh > 0 ? s / rh : 0;
        var cy = ry;
        for (var k2 = 0; k2 < row.length; k2++) {
          var th = colW > 0 ? row[k2].area / colW : 0;
          out.push({ x: rx, y: cy, w: colW, h: th, data: row[k2].data });
          cy += th;
        }
        rx += colW;
        rw = Math.max(0, rw - colW);
      } else {
        var rowH = rw > 0 ? s / rw : 0;
        var cx = rx;
        for (var k3 = 0; k3 < row.length; k3++) {
          var tw = rowH > 0 ? row[k3].area / rowH : 0;
          out.push({ x: cx, y: ry, w: tw, h: rowH, data: row[k3].data });
          cx += tw;
        }
        ry += rowH;
        rh = Math.max(0, rh - rowH);
      }
    }

    while (idx < areas.length) {
      var side = Math.min(rw, rh);
      var row = [areas[idx++]];
      var curWorst = worstAspect(row, side);
      while (idx < areas.length) {
        row.push(areas[idx]);
        var nextWorst = worstAspect(row, side);
        if (nextWorst <= curWorst) {
          curWorst = nextWorst;
          idx++;
        } else {
          row.pop();
          break;
        }
      }
      placeRow(row);
    }
    return out;
  }

  /* ── Semantic Heat Buckets (7 stepped classes styled via tokens.css) ───── */
  function metricValue(st, lens) {
    if (lens === 'score') return num(st.score);
    if (lens === 'trend') return num(st.momentum_12m);
    return num(st.change_pct);
  }

  function heatBucket(st, lens) {
    var v = metricValue(st, lens);
    if (v === null) return 'mhm-na';
    if (lens === 'score') {
      if (v >= 74) return 'mhm-p3';
      if (v >= 64) return 'mhm-p2';
      if (v >= 55) return 'mhm-p1';
      if (v >= 46) return 'mhm-0';
      if (v >= 38) return 'mhm-n1';
      if (v >= 30) return 'mhm-n2';
      return 'mhm-n3';
    }
    if (lens === 'trend') {
      if (v >= 35) return 'mhm-p3';
      if (v >= 18) return 'mhm-p2';
      if (v >= 4)  return 'mhm-p1';
      if (v > -4)  return 'mhm-0';
      if (v > -16) return 'mhm-n1';
      if (v > -30) return 'mhm-n2';
      return 'mhm-n3';
    }
    // Today's 1D move %
    if (v >= 2.5)  return 'mhm-p3';
    if (v >= 1.1)  return 'mhm-p2';
    if (v >= 0.2)  return 'mhm-p1';
    if (v > -0.2)  return 'mhm-0';
    if (v > -1.1)  return 'mhm-n1';
    if (v > -2.5)  return 'mhm-n2';
    return 'mhm-n3';
  }

  function formatLensMetric(st, lens) {
    var v = metricValue(st, lens);
    if (v === null) return '—';
    if (lens === 'score') return 'Score ' + Math.round(v);
    return fmtPct(v);
  }

  function formatLensShort(st, lens) {
    var v = metricValue(st, lens);
    if (v === null) return '—';
    if (lens === 'score') return String(Math.round(v));
    return (v > 0 ? '+' : '') + v.toFixed(Math.abs(v) >= 10 ? 0 : 1) + '%';
  }

  function sectorLensAvg(sec, lens) {
    if (lens === 'change') return num(sec.change_pct);
    var vals = [];
    (sec.stocks || []).forEach(function (st) {
      var v = metricValue(st, lens);
      if (v !== null) vals.push(v);
    });
    if (!vals.length) return null;
    var sum = 0;
    for (var i = 0; i < vals.length; i++) sum += vals[i];
    return sum / vals.length;
  }

  function stockMapBySym(data) {
    var m = {};
    ((data && data.sectors) || []).forEach(function (sec) {
      (sec.stocks || []).forEach(function (st) { m[st.symbol] = st; });
    });
    return m;
  }

  /* ── Client fallback if older API lacks /market/heatmap ───────────────── */
  function fromSectorOverview(ov) {
    var rows = (ov && ov.rows) || [];
    var sectors = [], up = 0, down = 0, flat = 0, total = 0, nifty = null;
    rows.forEach(function (sr) {
      if (nifty === null && sr.benchmark_pct != null) nifty = num(sr.benchmark_pct);
      var sts = (sr.stocks || []).map(function (st) {
        var chg = num(st.change_pct), ltp = num(st.ltp), vol = num(st.volume);
        var turn = (ltp && vol) ? (ltp * vol) / 1e7 : 25;
        if (chg !== null) { if (chg > 0.05) up++; else if (chg < -0.05) down++; else flat++; }
        total++;
        return {
          symbol: st.symbol, name: st.symbol, sector: sr.sector,
          ltp: ltp, change_pct: chg,
          market_cap_cr: Math.max(1500, Math.round(turn * 160)),
          turnover_cr: Number(turn.toFixed(1)),
          score: null, momentum_12m: null, cap_bucket: 'large', rival: null
        };
      });
      sts.sort(function (a, b) { return (b.market_cap_cr || 0) - (a.market_cap_cr || 0); });
      sts.forEach(function (st, i) { st.rival = sts.length >= 2 ? sts[i === 0 ? 1 : i - 1].symbol : null; });
      if (sts.length) {
        sectors.push({
          sector: sr.sector, change_pct: num(sr.change_pct) || 0,
          total_mcap_cr: sts.reduce(function (a, b) { return a + (b.market_cap_cr || 0); }, 0),
          up: sr.up || 0, down: sr.down || 0, flat: sr.flat || 0, total: sts.length, stocks: sts
        });
      }
    });
    sectors.sort(function (a, b) { return b.total_mcap_cr - a.total_mcap_cr; });
    var byChg = sectors.slice().sort(function (a, b) { return a.change_pct - b.change_pct; });
    return {
      available: sectors.length > 0,
      as_of: ov && ov.as_of,
      source: ov && ov.source,
      nifty_pct: nifty,
      breadth: { up: up, down: down, flat: flat, total: total },
      highlights: byChg.length ? {
        hottest_sector: { sector: byChg[byChg.length - 1].sector, change_pct: byChg[byChg.length - 1].change_pct },
        coldest_sector: { sector: byChg[0].sector, change_pct: byChg[0].change_pct }
      } : {},
      sectors: sectors
    };
  }

  /* ── State & Render ───────────────────────────────────────────────────── */
  var state = {
    booted: false,
    loading: false,
    data: null,
    bySym: {},
    lens: 'change',       // 'change' | 'score' | 'trend'
    sizing: 'mcap',       // 'mcap' | 'equal'
    zoomSector: null,     // null or sector name
    query: '',
    selectedSym: null,
    hoveredSym: null,
    ro: null
  };

  function stockUrl(sym) {
    return 'stock.html?ticker=' + encodeURIComponent(sym);
  }
  function battleUrl(a, b) {
    return './?go=battle&a=' + encodeURIComponent(a) + '&b=' + encodeURIComponent(b) + '#discover/battle';
  }

  function renderInspector() {
    var bar = $('mhm-insp');
    if (!bar || !state.data) return;
    var sym = state.hoveredSym || state.selectedSym;
    var st = sym ? state.bySym[sym] : null;
    if (!st) {
      // Pick top gainer or largest stock as default hint
      var hl = state.data.highlights || {};
      var defSym = (hl.top_gainer && hl.top_gainer.symbol) ||
        (state.data.sectors[0] && state.data.sectors[0].stocks[0] && state.data.sectors[0].stocks[0].symbol);
      st = defSym ? state.bySym[defSym] : null;
    }
    if (!st) { bar.innerHTML = ''; return; }

    var chgTone = st.change_pct > 0.05 ? 'is-up' : (st.change_pct < -0.05 ? 'is-dn' : '');
    var safeSym = String(st.symbol || '').replace(/[^A-Z0-9&_-]/g, '');
    var logo = '<span class="mhm-i-logo" aria-hidden="true"><i>' + esc(safeSym.slice(0, 2)) + '</i>' +
      '<img loading="lazy" decoding="async" referrerpolicy="no-referrer" alt="" src="https://images.dhan.co/symbol/' +
      encodeURIComponent(safeSym) + '.png" onerror="this.remove()"></span>';

    bar.innerHTML =
      '<div class="mhm-i-id">' + logo +
        '<div class="mhm-i-copy">' +
          '<div class="mhm-i-top"><b>' + esc(st.symbol) + '</b><span class="mhm-i-sec">' + esc(st.sector) + '</span></div>' +
          '<span class="mhm-i-nm">' + esc(st.name || st.symbol) + '</span>' +
        '</div>' +
      '</div>' +
      '<div class="mhm-i-stats tnum">' +
        '<div><span>Price</span><b>' + esc(fmtPx(st.ltp)) + '</b></div>' +
        '<div><span>Today</span><b class="' + chgTone + '">' + esc(fmtPct(st.change_pct)) + '</b></div>' +
        '<div><span>Altaha Score</span><b>' + (st.score != null ? st.score + '/100' : '—') + '</b></div>' +
        '<div><span>12M Trend</span><b>' + (st.momentum_12m != null ? esc(fmtPct(st.momentum_12m)) : '—') + '</b></div>' +
        '<div><span>Market Cap</span><b>' + esc(fmtCapCr(st.market_cap_cr)) + '</b></div>' +
      '</div>' +
      '<div class="mhm-i-acts">' +
        '<a class="mhm-btn mhm-btn-p" href="' + stockUrl(st.symbol) + '">Open Stock \u2192</a>' +
        (st.rival
          ? '<a class="mhm-btn" href="' + battleUrl(st.symbol, st.rival) + '">\u2694 Battle ' + esc(st.rival) + '</a>'
          : '') +
      '</div>';
  }

  var SEC_SHORT = {
    'Financial Services': 'Financials',
    'Communication Services': 'Telecom',
    'Consumer Cyclical': 'Auto & Retail',
    'Consumer Defensive': 'FMCG',
    'Basic Materials': 'Materials',
    'Real Estate': 'Realty',
    'Technology': 'IT & Tech'
  };

  function renderCanvas() {
    var stage = $('mhm-stage');
    var crumb = $('mhm-crumb');
    if (!stage || !state.data) return;

    var q = state.query.trim().toLowerCase();
    var allSectors = state.data.sectors || [];
    var sectors = state.zoomSector
      ? allSectors.filter(function (s) { return s.sector === state.zoomSector; })
      : allSectors;

    if (crumb) {
      if (state.zoomSector) {
        crumb.hidden = false;
        crumb.innerHTML = '<button type="button" class="mhm-back" id="mhm-back">\u2190 All ' +
          allSectors.length + ' sectors</button><span class="mhm-cr-cur">' + esc(state.zoomSector) + '</span>';
        var bk = $('mhm-back');
        if (bk) bk.addEventListener('click', function () { state.zoomSector = null; renderCanvas(); });
      } else {
        crumb.hidden = true;
        crumb.innerHTML = '';
      }
    }

    var isMobile = stage.clientWidth > 0 && stage.clientWidth <= 680;
    if (isMobile) {
      renderMobileGrid(stage, sectors, q);
      return;
    }

    var W = Math.max(640, stage.clientWidth || 960);
    var H = state.zoomSector ? 460 : Math.max(540, Math.min(640, Math.round(W * 0.56)));
    stage.className = 'mhm-stage is-tree';
    stage.style.height = H + 'px';

    // Mild power compression (0.68) keeps mega-sectors prominent while ensuring
    // smaller sectors (Utilities, Realty, Telecom) stay wide and crisp — never 29px slivers.
    var secItems = sectors.map(function (s) {
      var wgt = state.sizing === 'equal'
        ? Math.max(1, (s.stocks || []).length)
        : Math.pow(Math.max(1500, s.total_mcap_cr || 1500), 0.55);
      return { weight: wgt, data: s };
    });
    var secBoxes = squarify(secItems, 0, 0, W, H);

    var html = [];
    for (var i = 0; i < secBoxes.length; i++) {
      var sb = secBoxes[i];
      var sec = sb.data;
      var pad = 3;
      var sx = Math.round(sb.x + pad), sy = Math.round(sb.y + pad);
      var sw = Math.max(0, Math.round(sb.x + sb.w - pad) - sx);
      var sh = Math.max(0, Math.round(sb.y + sb.h - pad) - sy);
      var headH = 24;
      var avg = sectorLensAvg(sec, state.lens);
      var avgTxt = avg == null ? '' : (state.lens === 'score' ? 'Avg ' + Math.round(avg) : fmtPct(avg));
      var avgCls = avg == null ? '' : (state.lens === 'score' ? (avg >= 58 ? 'is-up' : (avg < 46 ? 'is-dn' : '')) : (avg > 0.05 ? 'is-up' : (avg < -0.05 ? 'is-dn' : '')));

      var innerW = Math.max(0, sw - 6);
      var innerH = Math.max(0, sh - headH - 4);
      var stItems = (sec.stocks || []).map(function (st) {
        return { weight: state.sizing === 'equal' ? 1 : Math.pow(Math.max(500, st.market_cap_cr || 500), 0.78), data: st };
      });
      var tileBoxes = squarify(stItems, 3, headH + 1, innerW, innerH);

      var tilesHtml = [];
      for (var j = 0; j < tileBoxes.length; j++) {
        var tb = tileBoxes[j];
        var st = tb.data;
        var tx = Math.round(tb.x) + 1, ty = Math.round(tb.y) + 1;
        var tw = Math.max(2, Math.round(tb.x + tb.w) - 1 - tx);
        var th = Math.max(2, Math.round(tb.y + tb.h) - 1 - ty);
        var bkt = heatBucket(st, state.lens);
        var matches = !q || st.symbol.toLowerCase().indexOf(q) !== -1 ||
          (st.name && st.name.toLowerCase().indexOf(q) !== -1) ||
          sec.sector.toLowerCase().indexOf(q) !== -1;
        var sel = state.selectedSym === st.symbol;

        var inner = '';
        if (tw >= 88 && th >= 58) {
          inner = '<b class="mhm-t-sym">' + esc(st.symbol) + '</b>' +
            '<span class="mhm-t-val tnum">' + esc(formatLensMetric(st, state.lens)) + '</span>' +
            '<small class="mhm-t-px tnum">' + esc(fmtPx(st.ltp)) + '</small>';
        } else if (tw >= 52 && th >= 36) {
          inner = '<b class="mhm-t-sym">' + esc(st.symbol) + '</b>' +
            '<span class="mhm-t-val tnum">' + esc(formatLensShort(st, state.lens)) + '</span>';
        } else if (tw >= 36 && th >= 22) {
          inner = '<b class="mhm-t-sym is-xs">' + esc(st.symbol.slice(0, 7)) + '</b>';
        }

        tilesHtml.push(
          '<button type="button" class="mhm-tile ' + bkt + (matches ? '' : ' is-dim') + (sel ? ' is-sel' : '') + (tw < 36 || th < 22 ? ' is-tiny' : '') + '"' +
          ' data-sym="' + esc(st.symbol) + '"' +
          ' title="' + esc(st.symbol + ' (' + (st.name || '') + ') · ' + formatLensMetric(st, state.lens) + ' · ' + fmtPx(st.ltp)) + '"' +
          ' style="left:' + tx + 'px;top:' + ty + 'px;width:' + tw + 'px;height:' + th + 'px">' +
          inner + '</button>'
        );
      }

      var secLabel = sw < 235 && SEC_SHORT[sec.sector] ? SEC_SHORT[sec.sector] : sec.sector;
      html.push(
        '<div class="mhm-sec" style="left:' + sx + 'px;top:' + sy + 'px;width:' + sw + 'px;height:' + sh + 'px">' +
          '<button type="button" class="mhm-sec-h" data-sec="' + esc(sec.sector) + '" title="Click to zoom into ' + esc(sec.sector) + '">' +
            '<span>' + esc(secLabel) + '</span>' +
            (avgTxt && sw >= 108 ? '<b class="tnum ' + avgCls + '">' + esc(avgTxt) + '</b>' : '') +
          '</button>' +
          tilesHtml.join('') +
        '</div>'
      );
    }

    stage.innerHTML = html.join('');
  }

  function renderMobileGrid(stage, sectors, q) {
    stage.className = 'mhm-stage is-mob';
    stage.style.height = 'auto';
    var html = sectors.map(function (sec) {
      var avg = sectorLensAvg(sec, state.lens);
      var avgTxt = avg == null ? '' : (state.lens === 'score' ? 'Avg ' + Math.round(avg) : fmtPct(avg));
      var avgCls = avg == null ? '' : (state.lens === 'score' ? (avg >= 58 ? 'is-up' : (avg < 46 ? 'is-dn' : '')) : (avg > 0.05 ? 'is-up' : (avg < -0.05 ? 'is-dn' : '')));
      var cards = (sec.stocks || []).map(function (st) {
        var bkt = heatBucket(st, state.lens);
        var matches = !q || st.symbol.toLowerCase().indexOf(q) !== -1 ||
          (st.name && st.name.toLowerCase().indexOf(q) !== -1) ||
          sec.sector.toLowerCase().indexOf(q) !== -1;
        var sel = state.selectedSym === st.symbol;
        return '<button type="button" class="mhm-m-tile ' + bkt + (matches ? '' : ' is-dim') + (sel ? ' is-sel' : '') + '" data-sym="' + esc(st.symbol) + '">' +
          '<b>' + esc(st.symbol) + '</b><span class="tnum">' + esc(formatLensShort(st, state.lens)) + '</span>' +
        '</button>';
      }).join('');
      return '<section class="mhm-m-sec">' +
        '<header class="mhm-m-h"><span>' + esc(sec.sector) + '</span><b class="tnum ' + avgCls + '">' + esc(avgTxt) + '</b></header>' +
        '<div class="mhm-m-grid">' + cards + '</div>' +
      '</section>';
    }).join('');
    stage.innerHTML = html;
  }

  function renderLegend() {
    var leg = $('mhm-legend');
    if (!leg) return;
    var labels = state.lens === 'score'
      ? ['<30', '35', '42', '50', '60', '68', '75+']
      : (state.lens === 'trend'
          ? ['-30%', '-18%', '-6%', '0%', '+8%', '+20%', '+35%']
          : ['-3%', '-1.5%', '-0.4%', '0%', '+0.4%', '+1.5%', '+3%']);
    var classes = ['mhm-n3', 'mhm-n2', 'mhm-n1', 'mhm-0', 'mhm-p1', 'mhm-p2', 'mhm-p3'];
    leg.innerHTML = classes.map(function (c, i) {
      return '<span class="mhm-leg-b ' + c + ' tnum">' + labels[i] + '</span>';
    }).join('');
  }

  function renderShell() {
    var root = $('mhm-root');
    if (!root) return;
    var d = state.data;
    if (!d || !d.available) {
      root.innerHTML = '<div class="mhm-empty">Live market heatmap data is warming up. Please try again in a moment.</div>';
      return;
    }

    var br = d.breadth || { up: 0, down: 0, flat: 0, total: 1 };
    var upPct = br.total ? Math.round((br.up / br.total) * 100) : 50;
    var dnPct = br.total ? Math.round((br.down / br.total) * 100) : 50;
    var hl = d.highlights || {};

    var pills = [];
    if (d.nifty_pct != null) {
      pills.push('<span class="mhm-chip tnum">Nifty <b class="' + (d.nifty_pct >= 0 ? 'is-up' : 'is-dn') + '">' + esc(fmtPct(d.nifty_pct)) + '</b></span>');
    }
    if (hl.hottest_sector) {
      pills.push('<button type="button" class="mhm-chip is-click tnum" data-zoom="' + esc(hl.hottest_sector.sector) + '">Hottest: <b>' +
        esc(hl.hottest_sector.sector) + ' ' + esc(fmtPct(hl.hottest_sector.change_pct)) + '</b></button>');
    }
    if (hl.coldest_sector) {
      pills.push('<button type="button" class="mhm-chip is-click tnum" data-zoom="' + esc(hl.coldest_sector.sector) + '">Weakest: <b>' +
        esc(hl.coldest_sector.sector) + ' ' + esc(fmtPct(hl.coldest_sector.change_pct)) + '</b></button>');
    }
    if (hl.top_gainer) {
      pills.push('<button type="button" class="mhm-chip is-click tnum" data-pick="' + esc(hl.top_gainer.symbol) + '">Top mover: <b class="is-up">' +
        esc(hl.top_gainer.symbol) + ' ' + esc(fmtPct(hl.top_gainer.change_pct)) + '</b></button>');
    }

    root.innerHTML =
      '<div class="mhm-wrap">' +
        '<header class="mhm-head">' +
          '<div>' +
            '<span class="mhm-kicker">LIVE NSE MARKET PULSE</span>' +
            '<h1 class="mhm-title">Market Heatmap</h1>' +
            '<p class="mhm-lead">All 11 NSE sectors and ' + br.total + ' flagship stocks at a glance. Click any sector to zoom in, or click any stock to inspect or battle its top rival.</p>' +
          '</div>' +
          '<div class="mhm-breadth">' +
            '<div class="mhm-b-nums tnum"><span class="is-up"><b>' + br.up + '</b> Advancing</span><span class="is-dn"><b>' + br.down + '</b> Declining</span></div>' +
            '<div class="mhm-b-bar"><i class="is-up" style="width:' + upPct + '%"></i><i class="is-dn" style="width:' + dnPct + '%"></i></div>' +
            (d.as_of ? '<small class="mhm-asof">Updated ' + esc(d.as_of) + '</small>' : '') +
          '</div>' +
        '</header>' +
        '<div class="mhm-highlights">' + pills.join('') + '</div>' +
        '<div class="mhm-bar">' +
          '<div class="mhm-ctrl-grp">' +
            '<span class="mhm-lbl">Color by</span>' +
            '<div class="mhm-segs" id="mhm-lenses" role="group" aria-label="Color heatmap by">' +
              '<button type="button" class="mhm-seg on" data-lens="change" aria-pressed="true">Today\u2019s Move</button>' +
              '<button type="button" class="mhm-seg" data-lens="score" aria-pressed="false">Altaha Score</button>' +
              '<button type="button" class="mhm-seg" data-lens="trend" aria-pressed="false">12M Trend</button>' +
            '</div>' +
          '</div>' +
          '<div class="mhm-ctrl-grp">' +
            '<span class="mhm-lbl">Tile size</span>' +
            '<div class="mhm-segs" id="mhm-sizing" role="group" aria-label="Tile sizing">' +
              '<button type="button" class="mhm-seg on" data-sz="mcap" aria-pressed="true">Market Cap</button>' +
              '<button type="button" class="mhm-seg" data-sz="equal" aria-pressed="false">Equal</button>' +
            '</div>' +
          '</div>' +
          '<div class="mhm-search">' +
            '<input type="search" id="mhm-q" placeholder="Filter ticker or sector\u2026" aria-label="Filter heatmap stocks"/>' +
          '</div>' +
        '</div>' +
        '<div class="mhm-insp" id="mhm-insp"></div>' +
        '<div class="mhm-crumb" id="mhm-crumb" hidden></div>' +
        '<div class="mhm-stage" id="mhm-stage"></div>' +
        '<footer class="mhm-foot">' +
          '<div class="mhm-legend" id="mhm-legend"></div>' +
          '<span class="mhm-note">Tile area reflects market cap. Hover or tap any tile for live details.</span>' +
        '</footer>' +
      '</div>';

    // Wire events
    var lenses = $('mhm-lenses');
    if (lenses) lenses.addEventListener('click', function (ev) {
      var b = ev.target.closest('button[data-lens]');
      if (!b) return;
      state.lens = b.getAttribute('data-lens');
      lenses.querySelectorAll('button').forEach(function (x) {
        var on = x === b;
        x.classList.toggle('on', on);
        x.setAttribute('aria-pressed', on ? 'true' : 'false');
      });
      renderLegend();
      renderCanvas();
    });

    var sz = $('mhm-sizing');
    if (sz) sz.addEventListener('click', function (ev) {
      var b = ev.target.closest('button[data-sz]');
      if (!b) return;
      state.sizing = b.getAttribute('data-sz');
      sz.querySelectorAll('button').forEach(function (x) {
        var on = x === b;
        x.classList.toggle('on', on);
        x.setAttribute('aria-pressed', on ? 'true' : 'false');
      });
      renderCanvas();
    });

    var qIn = $('mhm-q');
    if (qIn) qIn.addEventListener('input', function () {
      state.query = qIn.value || '';
      renderCanvas();
    });

    root.addEventListener('click', function (ev) {
      var z = ev.target.closest('[data-zoom]');
      if (z) {
        var sec = z.getAttribute('data-zoom');
        state.zoomSector = state.zoomSector === sec ? null : sec;
        renderCanvas();
        return;
      }
      var pk = ev.target.closest('[data-pick]');
      if (pk) {
        state.selectedSym = pk.getAttribute('data-pick');
        state.hoveredSym = null;
        renderInspector();
        renderCanvas();
        return;
      }
      var sh = ev.target.closest('.mhm-sec-h[data-sec]');
      if (sh) {
        var sName = sh.getAttribute('data-sec');
        state.zoomSector = state.zoomSector === sName ? null : sName;
        renderCanvas();
        return;
      }
      var tile = ev.target.closest('[data-sym]');
      if (tile) {
        state.selectedSym = tile.getAttribute('data-sym');
        state.hoveredSym = null;
        renderInspector();
        var stageEl = $('mhm-stage');
        if (stageEl) {
          stageEl.querySelectorAll('.is-sel').forEach(function (n) { n.classList.remove('is-sel'); });
          tile.classList.add('is-sel');
        }
      }
    });

    var stageEl = $('mhm-stage');
    if (stageEl) {
      stageEl.addEventListener('mouseover', function (ev) {
        var tile = ev.target.closest('[data-sym]');
        if (!tile) return;
        var sym = tile.getAttribute('data-sym');
        if (sym !== state.hoveredSym) {
          state.hoveredSym = sym;
          renderInspector();
        }
      });
      stageEl.addEventListener('mouseleave', function () {
        if (state.hoveredSym) {
          state.hoveredSym = null;
          renderInspector();
        }
      });
      if (typeof ResizeObserver !== 'undefined') {
        if (state.ro) try { state.ro.disconnect(); } catch (e) {}
        var rafId = 0;
        state.ro = new ResizeObserver(function () {
          if (rafId) cancelAnimationFrame(rafId);
          rafId = requestAnimationFrame(function () {
            rafId = 0;
            if (stageEl.clientWidth > 0) renderCanvas();
          });
        });
        state.ro.observe(stageEl);
      }
    }

    renderLegend();
    renderInspector();
    renderCanvas();
  }

  function load() {
    var root = $('mhm-root');
    if (!root || state.loading) return;
    state.loading = true;
    root.innerHTML =
      '<div class="mhm-wrap"><div class="mhm-skel-box"><div class="mhm-skel-t">Loading live NSE Market Heatmap\u2026</div></div></div>';

    fetch(API + '/market/heatmap')
      .then(function (r) {
        if (!r.ok) throw new Error('HTTP ' + r.status);
        return r.json();
      })
      .catch(function () {
        return fetch(API + '/sector/overview?window=1D&stocks=1')
          .then(function (r) { return r.ok ? r.json() : null; })
          .then(fromSectorOverview);
      })
      .then(function (d) {
        state.loading = false;
        state.data = d;
        state.bySym = stockMapBySym(d);
        renderShell();
      })
      .catch(function () {
        state.loading = false;
        root.innerHTML = '<div class="mhm-empty">Could not load live heatmap right now. Please refresh in a moment.</div>';
      });
  }

  function mount() {
    if (state.booted && state.data) {
      renderCanvas();
      return;
    }
    state.booted = true;
    load();
  }

  function watchView() {
    var view = $('view-heatmap');
    if (!view) return;
    if (view.style.display !== 'none') mount();
    if (typeof MutationObserver !== 'undefined') {
      new MutationObserver(function () {
        if (view.style.display !== 'none') mount();
      }).observe(view, { attributes: true, attributeFilter: ['style'] });
    }
  }

  window.AltahaHeatmap = { mount: mount, reload: load };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', watchView);
  } else {
    watchView();
  }
})();
