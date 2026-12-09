/* ═══════════════════════════════════════════════════════════════════════════
   Altaha — Shared Price Action Timing Widget (timing-widget.js)
   Renders inline Timing Pills, 18-bar SVG Candlestick Mini-Charts with
   Support/Resistance zones, Stop -> Entry -> Target Rulers, and an
   interactive Position Sizer across Ideas, Portfolio Review, and Wealth Desk.
   ═══════════════════════════════════════════════════════════════════════════ */
(function (root) {
  'use strict';
  if (root.AltahaTiming) return;

  function esc(s) {
    return String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;')
      .replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }
  function finite(v) { return v !== null && v !== undefined && v !== '' && isFinite(Number(v)); }
  function px(v) {
    if (!finite(v)) return '—';
    var n = Number(v);
    var dp = n >= 1000 ? 0 : n >= 100 ? 1 : 2;
    return '₹' + n.toLocaleString('en-IN', { minimumFractionDigits: dp, maximumFractionDigits: dp });
  }
  function inrShort(v) {
    if (!finite(v)) return '—';
    var n = Math.abs(Number(v));
    if (n >= 1e7) return '₹' + (n / 1e7).toFixed(2) + ' Cr';
    if (n >= 1e5) return '₹' + (n / 1e5).toFixed(2) + ' L';
    return '₹' + Math.round(n).toLocaleString('en-IN');
  }

  function toneClass(t) {
    if (!t) return 't-neutral';
    var tn = t.tone || '';
    if (tn === 'good' || t.state === 'enter_now') return 't-good';
    if (tn === 'bad' || t.state === 'exit_warn') return 't-bad';
    if (tn === 'warn' || t.state === 'stretched' || t.state === 'near_resistance') return 't-warn';
    if (tn === 'info' || t.state === 'watch_trigger' || t.state === 'near_support') return 't-info';
    return 't-neutral';
  }

  /* ── 1. Compact Inline Timing Pill (for Ideas rows, Portfolio, Wealth) ── */
  function pill(t, opts) {
    if (!t || !t.available) return '';
    opts = opts || {};
    var cls = toneClass(t);
    var extra = '';
    if (opts.compact) {
      if (t.state === 'enter_now' && finite(t.rr)) extra = ' <b>' + Number(t.rr).toFixed(1) + 'R</b>';
      else if (finite(t.rel_vol) && t.rel_vol >= 1.5) extra = ' <b>' + Number(t.rel_vol).toFixed(1) + 'x vol</b>';
    } else {
      var bits = [];
      if (t.state === 'enter_now' && finite(t.rr)) bits.push(Number(t.rr).toFixed(1) + 'R');
      if (finite(t.rel_vol) && t.rel_vol >= 1.4) bits.push(Number(t.rel_vol).toFixed(1) + 'x vol');
      else if (finite(t.risk_pct) && t.state !== 'mid_range') bits.push(Number(t.risk_pct).toFixed(1) + '% risk');
      if (bits.length) extra = ' <b>' + esc(bits.join(' · ')) + '</b>';
    }
    var tip = t.summary || t.badge || '';
    return '<span class="at-pill ' + cls + '" title="' + esc(tip) + '">' +
      '<i class="at-dot" aria-hidden="true"></i>' + esc(t.badge || 'Chart levels') + extra + '</span>';
  }

  /* ── 2. 18-Bar Inline SVG Candlestick Mini-Chart with Zones & Guides ──── */
  function svgChart(t, W, H) {
    if (!t || !t.spark_ohlc || t.spark_ohlc.length < 4) return '';
    W = W || 332;
    H = H || 160;
    var bars = t.spark_ohlc;
    var bull = t.side !== 'bearish';
    var padL = 8, padR = 74, padT = 12, padB = 12;
    var cw = W - padL - padR, ch = H - padT - padB;

    var lo = Infinity, hi = -Infinity;
    bars.forEach(function (b) {
      if (b[2] < lo) lo = b[2];
      if (b[1] > hi) hi = b[1];
    });
    var guides = [t.stop, t.entry, t.target];
    if (t.support) guides.push(t.support[0], t.support[1]);
    if (t.resistance) guides.push(t.resistance[0], t.resistance[1]);
    guides.forEach(function (g) {
      if (finite(g)) {
        var v = Number(g);
        // Only stretch viewport for levels within 25% of recent candles so chart stays readable
        if (v >= lo * 0.80 && v <= hi * 1.25) {
          if (v < lo) lo = v;
          if (v > hi) hi = v;
        }
      }
    });
    if (!(hi > lo)) { hi = lo + 1; }
    var span = hi - lo;
    lo -= span * 0.08;
    hi += span * 0.08;
    span = hi - lo;

    function yOf(v) {
      return padT + (hi - v) / span * ch;
    }

    var out = '';
    // Subtle horizontal gridlines
    [0.25, 0.5, 0.75].forEach(function (f) {
      var gy = padT + ch * f;
      out += '<line class="at-grid-ln" x1="' + padL + '" y1="' + gy.toFixed(1) + '" x2="' + (padL + cw) + '" y2="' + gy.toFixed(1) + '"/>';
    });

    // Shaded support & resistance zones
    if (t.support && finite(t.support[0]) && finite(t.support[1])) {
      var y1 = Math.max(padT, Math.min(H - padB, yOf(t.support[1])));
      var y2 = Math.max(padT, Math.min(H - padB, yOf(t.support[0])));
      var sh = Math.max(8, y2 - y1);
      out += '<rect class="at-z-sup" x="' + padL + '" y="' + y1.toFixed(1) + '" width="' + cw + '" height="' + sh.toFixed(1) + '" rx="2"/>';
      out += '<text class="at-zl g-tgt" x="' + (padL + 4) + '" y="' + (y1 + Math.min(10, sh - 1)).toFixed(1) + '">SUPPORT</text>';
    }
    if (t.resistance && finite(t.resistance[0]) && finite(t.resistance[1])) {
      var r1 = Math.max(padT, Math.min(H - padB, yOf(t.resistance[1])));
      var r2 = Math.max(padT, Math.min(H - padB, yOf(t.resistance[0])));
      var rh = Math.max(8, r2 - r1);
      out += '<rect class="at-z-res" x="' + padL + '" y="' + r1.toFixed(1) + '" width="' + cw + '" height="' + rh.toFixed(1) + '" rx="2"/>';
      out += '<text class="at-zl g-stp" x="' + (padL + 4) + '" y="' + (r1 + Math.min(10, rh - 1)).toFixed(1) + '">RESIST</text>';
    }

    // Guide lines: Stop, Target, Last Price
    var usedLabelYs = [];
    function guide(val, cls, lbl) {
      if (!finite(val)) return;
      var v = Number(val);
      if (v < lo || v > hi) return;
      var y = yOf(v);
      usedLabelYs.push(y);
      out += '<line class="at-g ' + cls + '" x1="' + padL + '" y1="' + y.toFixed(1) + '" x2="' + (padL + cw) + '" y2="' + y.toFixed(1) + '"/>';
      out += '<text class="at-gl ' + cls + '" x="' + (padL + cw + 5) + '" y="' + (y + 3).toFixed(1) + '">' + esc(lbl) + '</text>';
    }
    guide(t.target, bull ? 'g-tgt' : 'g-sup', (bull ? 'T ' : 'SUP ') + px(t.target).replace('₹', ''));
    guide(t.stop, 'g-stp', (bull ? 'S ' : 'INV ') + px(t.stop).replace('₹', ''));

    // Candlesticks
    var step = cw / bars.length;
    var bw = Math.max(4.5, Math.min(10, step * 0.62));
    bars.forEach(function (b, idx) {
      var o = b[0], h = b[1], l = b[2], c = b[3];
      var x = padL + (idx + 0.5) * step;
      var up = c >= o;
      var cls = up ? 'up' : 'dn';
      var yh = yOf(h), yl = yOf(l), yo = yOf(o), yc = yOf(c);
      var top = Math.min(yo, yc), bh = Math.max(2.2, Math.abs(yc - yo));
      out += '<line class="at-wk ' + cls + '" x1="' + x.toFixed(1) + '" y1="' + yh.toFixed(1) + '" x2="' + x.toFixed(1) + '" y2="' + yl.toFixed(1) + '"/>';
      out += '<rect class="at-bd ' + cls + '" x="' + (x - bw / 2).toFixed(1) + '" y="' + top.toFixed(1) + '" width="' + bw.toFixed(1) + '" height="' + bh.toFixed(1) + '" rx="1.2"/>';
      if (idx === bars.length - 1) {
        out += '<line class="at-g g-now" x1="' + padL + '" y1="' + yc.toFixed(1) + '" x2="' + (padL + cw) + '" y2="' + yc.toFixed(1) + '"/>';
        out += '<circle class="at-now ' + cls + '" cx="' + x.toFixed(1) + '" cy="' + yc.toFixed(1) + '" r="3.6"/>';
        var collides = usedLabelYs.some(function (ly) { return Math.abs(ly - yc) < 12; });
        if (!collides) {
          out += '<text class="at-gl g-now" x="' + (padL + cw + 5) + '" y="' + (yc + 3).toFixed(1) + '">' + esc(px(c).replace('₹', '')) + '</text>';
        }
      }
    });

    return '<svg class="at-svg" viewBox="0 0 ' + W + ' ' + H + '" role="img" aria-label="18-day candlestick chart with support, resistance, stop and target levels">' + out + '</svg>';
  }

  /* ── 3. Visual Stop -> Entry -> Target Risk/Reward Ruler ──────────────── */
  function ruler(t) {
    if (!t || !finite(t.entry) || !finite(t.stop)) return '';
    var e = Number(t.entry), s = Number(t.stop), tg = finite(t.target) ? Number(t.target) : null;
    var bull = t.side !== 'bearish';
    var risk = Math.abs(e - s);
    if (!(risk > 0)) return '';
    var rew = tg !== null ? Math.abs(tg - e) : null;
    var rr = rew !== null ? rew / risk : null;
    var riskShare = rr !== null ? Math.max(18, Math.min(72, 100 / (1 + rr))) : 35;
    var rewShare = 100 - riskShare;
    var riskPct = (risk / e * 100).toFixed(1);
    var rewPct = rew !== null ? (rew / e * 100).toFixed(1) : null;

    if (!bull) {
      // Holder-friendly bearish framing: downside floor on left, resistance invalidation on right
      return '<div class="at-ruler">' +
        '<div class="at-ruler-top">' +
          '<span class="dn">' + (tg !== null ? ('Next support ' + px(tg) + ' (−' + rewPct + '%)') : 'Downside open') + '</span>' +
          '<b>Now ' + px(e) + '</b>' +
          '<span>Invalidates ' + px(s) + ' (+' + riskPct + '%)</span>' +
        '</div>' +
        '<div class="at-ruler-bar" aria-hidden="true">' +
          '<i class="at-rb-risk" style="width:' + rewShare.toFixed(1) + '%"></i>' +
          '<i class="at-rb-neut" style="width:' + riskShare.toFixed(1) + '%"></i>' +
        '</div>' +
        '<div class="at-ruler-rr">Bearish signal · <b>Holders: tighten trailing stop or trim overweight</b></div>' +
      '</div>';
    }

    return '<div class="at-ruler">' +
      '<div class="at-ruler-top">' +
        '<span class="dn">Stop ' + px(s) + ' (−' + riskPct + '%)</span>' +
        '<b>Entry ' + px(e) + '</b>' +
        '<span class="up">' + (tg !== null ? ('Target ' + px(tg) + ' (+' + rewPct + '%)') : 'Trail 20DMA') + '</span>' +
      '</div>' +
      '<div class="at-ruler-bar" aria-hidden="true">' +
        '<i class="at-rb-risk" style="width:' + riskShare.toFixed(1) + '%"></i>' +
        '<i class="at-rb-rew" style="width:' + rewShare.toFixed(1) + '%"></i>' +
      '</div>' +
      (rr !== null ? '<div class="at-ruler-rr">Reward : Risk <b>' + rr.toFixed(1) + ' : 1</b></div>' : '<div class="at-ruler-rr">Open upside · <b>Trail stop under 20-day avg</b></div>') +
    '</div>';
  }

  /* ── 4. Interactive Position Sizer Calculation ────────────────────────── */
  function sizerSummary(entry, stop, target, riskBudget) {
    var e = Number(entry), s = Number(stop), rb = Number(riskBudget);
    var perShare = Math.abs(e - s);
    if (!(e > 0) || !(perShare > 0) || !(rb >= 500)) {
      return '<span>Enter a risk amount (min ₹500) to calculate share quantity.</span>';
    }
    var shares = Math.max(1, Math.floor(rb / perShare));
    var cap = shares * e;
    var maxLoss = shares * perShare;
    var profit = finite(target) && Number(target) > e ? shares * (Number(target) - e) : null;
    return '<span>Buy <b>' + shares.toLocaleString('en-IN') + ' shares</b></span>' +
      '<span>Capital <b>' + inrShort(cap) + '</b></span>' +
      '<span class="dn">Max risk <b>' + inrShort(maxLoss) + '</b></span>' +
      (profit !== null ? '<span class="up">At target <b>+' + inrShort(profit) + '</b></span>' : '');
  }

  /* ── 5. Full Sniper Trade Ticket (Ideas Peek, Portfolio X-Ray, Wealth) ── */
  function ticket(t, opts) {
    if (!t || !t.available) return '';
    opts = opts || {};
    var bull = t.side !== 'bearish';
    var showSizer = opts.sizer !== false && bull && finite(t.entry) && finite(t.stop) && Number(t.entry) > Number(t.stop);
    var riskDef = opts.defaultRisk || 5000;
    var trendLbl = t.trend === 'up' ? 'Uptrend' : t.trend === 'down' ? 'Downtrend' : 'Sideways';
    var supTxt = t.support ? (px(t.support[0]) + '–' + px(t.support[1])) : '—';
    var resTxt = t.resistance ? (px(t.resistance[0]) + '–' + px(t.resistance[1])) : 'Open highs';

    var sizerHtml = showSizer
      ? '<div class="at-sizer" data-at-e="' + esc(t.entry) + '" data-at-s="' + esc(t.stop) + '" data-at-t="' + esc(t.target || '') + '">' +
          '<div class="at-sz-head">' +
            '<label><span>Position Sizer · Max risk (₹)</span>' +
              '<input type="number" class="at-sz-in" min="500" step="500" value="' + riskDef + '" aria-label="Max rupee risk"></label>' +
            '<div class="at-sz-chips">' +
              [2500, 5000, 10000, 25000].map(function (v) {
                return '<button type="button" class="at-sz-chip' + (v === riskDef ? ' on' : '') + '" data-at-risk="' + v + '">' + inrShort(v) + '</button>';
              }).join('') +
            '</div>' +
          '</div>' +
          '<div class="at-sz-out">' + sizerSummary(t.entry, t.stop, t.target, riskDef) + '</div>' +
        '</div>'
      : '';

    return '<div class="at-ticket ' + toneClass(t) + (opts.compact ? ' is-compact' : '') + '">' +
      '<div class="at-tk-head">' +
        '<div class="at-tk-left">' +
          '<span class="at-kicker">' + esc(opts.heading || 'Price Action Entry & Exit Timing') + '</span>' +
          '<div class="at-tk-badges">' + pill(t, { compact: true }) +
            '<span class="at-meta-tag">' + esc(trendLbl) + '</span>' +
            (finite(t.rel_vol) ? '<span class="at-meta-tag' + (t.rel_vol >= 1.5 ? ' hi' : '') + '">' + Number(t.rel_vol).toFixed(1) + 'x vol</span>' : '') +
          '</div>' +
        '</div>' +
      '</div>' +
      '<p class="at-summary">' + esc(t.summary || '') + '</p>' +
      '<div class="at-grid">' +
        '<div class="at-chart-box">' + svgChart(t, 332, 160) + '</div>' +
        '<div class="at-levels-col">' +
          '<div class="at-lv-grid">' +
            '<div><span>' + (t.state === 'stretched' ? 'Pullback Entry' : t.setup === 'coiled' ? 'Breakout Above' : bull ? 'Entry Near' : 'Rejection Zone') + '</span><b>' + px(t.entry) + '</b></div>' +
            '<div><span>' + (bull ? 'Stop-Loss (1 ATR)' : 'Invalidation') + '</span><b class="dn">' + px(t.stop) + '</b></div>' +
            '<div><span>' + (bull ? 'Target' : 'Next Support') + '</span><b class="up">' + (finite(t.target) ? px(t.target) : 'Trail 20DMA') + '</b></div>' +
            '<div><span>Support / Resist</span><b>' + esc(supTxt) + '</b><small>Res: ' + esc(resTxt) + '</small></div>' +
          '</div>' +
          ruler(t) +
        '</div>' +
      '</div>' +
      sizerHtml +
    '</div>';
  }

  /* ── 6. Delegated Listener for Position Sizer Chips & Input ───────────── */
  function wire(container) {
    if (!container || container.__atWired) return;
    container.__atWired = true;
    function update(box, val) {
      if (!box) return;
      var out = box.querySelector('.at-sz-out');
      if (out) out.innerHTML = sizerSummary(box.dataset.atE, box.dataset.atS, box.dataset.atT, val);
    }
    container.addEventListener('click', function (ev) {
      var chip = ev.target.closest && ev.target.closest('[data-at-risk]');
      if (!chip || !container.contains(chip)) return;
      var box = chip.closest('.at-sizer');
      if (!box) return;
      var v = Number(chip.getAttribute('data-at-risk')) || 5000;
      var inp = box.querySelector('.at-sz-in');
      if (inp) inp.value = v;
      box.querySelectorAll('.at-sz-chip').forEach(function (b) { b.classList.toggle('on', b === chip); });
      update(box, v);
    });
    container.addEventListener('input', function (ev) {
      if (!ev.target || !ev.target.classList || !ev.target.classList.contains('at-sz-in')) return;
      var box = ev.target.closest('.at-sizer');
      if (!box) return;
      var v = Number(ev.target.value) || 0;
      box.querySelectorAll('.at-sz-chip').forEach(function (b) {
        b.classList.toggle('on', Number(b.getAttribute('data-at-risk')) === v);
      });
      update(box, v);
    });
  }

  root.AltahaTiming = {
    pill: pill,
    svgChart: svgChart,
    ruler: ruler,
    ticket: ticket,
    wire: wire
  };
  if (typeof module !== 'undefined') module.exports = root.AltahaTiming;
})(typeof window !== 'undefined' ? window : globalThis);
