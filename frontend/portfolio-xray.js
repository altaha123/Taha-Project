/* Altaha Screener — Portfolio X-Ray & Interactive Lab
   Zero dependencies, 100% pure tokens.css styling, zero XSS (every dynamic
   string passes through esc()). Sits cleanly above #pf_plan without altering
   #pf_plan, #pf_story or #pf_report contracts. */
(function (root) {
  'use strict';

  var finite = function (v) { return typeof v === 'number' && isFinite(v); };
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function inr(v) {
    if (!finite(v)) return '—';
    return (v < 0 ? '−' : '') + '₹' + Math.round(Math.abs(v)).toLocaleString('en-IN');
  }
  function inrShort(v) {
    if (!finite(v)) return '—';
    var a = Math.abs(v), s = v < 0 ? '−' : '';
    if (a >= 1e7) return s + '₹' + (a / 1e7).toFixed(2) + ' Cr';
    if (a >= 1e5) return s + '₹' + (a / 1e5).toFixed(2) + ' L';
    return s + '₹' + Math.round(a).toLocaleString('en-IN');
  }
  function signedInr(v) {
    if (!finite(v)) return '—';
    return (v > 0 ? '+' : v < 0 ? '−' : '') + inrShort(Math.abs(v));
  }
  function pct(v, dp) {
    if (!finite(v)) return '—';
    return v.toFixed(dp == null ? 1 : dp) + '%';
  }
  function signedPct(v, dp) {
    if (!finite(v)) return '—';
    return (v > 0 ? '+' : v < 0 ? '−' : '') + Math.abs(v).toFixed(dp == null ? 1 : dp) + '%';
  }
  function track(name, props) {
    try { if (root.AltahaTrack) root.AltahaTrack(name, props || {}); } catch (e) {}
  }

  /* ── Local Interactive State (resets cleanly on new portfolio) ─────────── */
  var ST = {
    report: null,
    opts: {},
    tab: 'plan',           // plan | leaks | timing | whatif | stress | tax | xray
    simOn: {},             // symbol -> bool (toggled actions in What-If)
    cashIn: 100000,        // Fresh cash to deploy (INR)
    cashMode: 'both',      // existing | both
    scenarioId: 'sharp_correction',
    sliders: {},           // sector -> custom shock %
    shareOpen: false,
    timingOpen: '',        // expanded symbol in Entry & Exit table
    forOpen: '',           // expanded symbol in Forensic Audit table
    mfEst: 1500000,        // interactive Regular MF leak estimator (₹15L default)
    key: ''
  };

  function gradeTone(g) {
    if (!g) return 'neutral';
    if (g === 'A+' || g === 'A') return 'good';
    if (g === 'B+' || g === 'B') return 'mid';
    return 'bad';
  }

  function pillarTone(score) {
    if (!finite(score)) return 'neutral';
    if (score >= 70) return 'good';
    if (score >= 48) return 'mid';
    return 'bad';
  }

  /* ── 1. MRI Command Bar Header & Tabs ─────────────────────────────────── */

  function headerHTML(x, d) {
    var g = x.mri_grade || '—';
    var sc = finite(x.mri_score) ? x.mri_score : null;
    var taxOpp = (x.tax && finite(x.tax.total_tax_opportunity)) ? x.tax.total_tax_opportunity : 0;
    var clockN = (x.tax && x.tax.ltcg_clock) ? x.tax.ltcg_clock.length : 0;
    var movesN = ((d.action_plan && d.action_plan.actions) || []).filter(function (a) { return a.action !== 'HOLD'; }).length;

    var pillars = (x.pillars || []).map(function (p) {
      var val = finite(p.score) ? p.score : null;
      var t = pillarTone(val);
      return '<div class="px-pil t-' + t + '">' +
        '<div class="px-pil-top"><span>' + esc(p.label) + '</span><b>' + (val === null ? '—' : val + '/100') + '</b></div>' +
        '<div class="px-pil-bar" aria-hidden="true"><i style="width:' + (val === null ? 0 : Math.max(4, Math.min(100, val))) + '%"></i></div>' +
        '<small>' + esc(p.detail || '') + '</small>' +
      '</div>';
    }).join('');

    var tr = x.timing_radar || {};
    var trCnt = tr.counts || {};
    var exitN = trCnt.exit_warnings || 0;
    var buyN = trCnt.buy_zones || 0;
    var timingBadge = exitN ? (exitN + ' alert' + (exitN === 1 ? '' : 's'))
      : (buyN ? (buyN + ' buy zone' + (buyN === 1 ? '' : 's')) : (trCnt.covered ? (trCnt.covered + ' charted') : 'Levels'));

    var ml = x.money_leak || {};
    var fr = x.forensic_radar || {};
    var frCnt = fr.counts || {};
    var trapN = frCnt.traps || 0;
    var cautN = frCnt.cautions || 0;
    var yr1Save = finite(ml.total_saveable_yr1_inr) ? ml.total_saveable_yr1_inr : taxOpp;
    var leakBadge = trapN ? (trapN + ' TRAP' + (trapN === 1 ? '' : 'S'))
      : (yr1Save >= 500 ? inrShort(yr1Save) : (cautN ? (cautN + ' caution') : 'Scanner'));

    var tabs = [
      ['plan',   'Action Plan',      movesN ? movesN + ' moves' : 'Ready'],
      ['leaks',  'Money Leaks',      leakBadge],
      ['timing', 'Entry & Exit',     timingBadge],
      ['whatif', 'What-If & Cash',   'Simulator'],
      ['stress', 'Crash Stress',     '5 shocks'],
      ['tax',    'Tax Clock',        taxOpp >= 500 ? inrShort(taxOpp) : (clockN ? clockN + ' clocks' : 'Audit')],
      ['xray',   'MF & Earnings',    finite(x.mf_backed_pct) ? Math.round(x.mf_backed_pct) + '% MF' : 'X-Ray']
    ];

    /* ── Dramatic Portfolio Money-Leak & Forensic Trap Scanner Banner ──── */
    var trapCap = finite(ml.trap_capital_inr) ? ml.trap_capital_inr : 0;
    var chartCap = finite(ml.chart_risk_inr) ? ml.chart_risk_inr : 0;
    var hasUrgent = trapN > 0 || exitN > 0 || yr1Save >= 500;
    var leakBanner = '<div class="px-leak-hero' + (trapN > 0 ? ' has-trap' : (hasUrgent ? ' has-leak' : ' is-clean')) + '">' +
      '<div class="px-lh-top">' +
        '<div class="px-lh-copy">' +
          '<span class="px-lh-kicker">Portfolio Money-Leak &amp; Forensic Trap Scanner</span>' +
          '<h4 class="px-lh-title">' +
            (trapN > 0
              ? ('🚨 ' + inrShort(trapCap) + ' flagged in ' + trapN + ' Forensic Trap' + (trapN === 1 ? '' : 's') +
                 (yr1Save >= 500 ? (' · Plus ' + inrShort(yr1Save) + ' in saveable taxes &amp; fees') : ''))
              : (yr1Save >= 500
                  ? ('Found ' + inrShort(yr1Save) + ' in immediate tax &amp; fee leaks' +
                     (chartCap > 0 ? (' + ' + inrShort(chartCap) + ' facing bearish chart risk') : ''))
                  : (chartCap > 0
                      ? (inrShort(chartCap) + ' sitting in bearish chart setups — review 1-ATR stops')
                      : 'Zero critical traps or urgent tax leaks detected — run the Regular-MF bleed check'))) +
          '</h4>' +
        '</div>' +
        '<button type="button" class="px-lh-cta" data-px-tab="leaks">Open Surgery Plan →</button>' +
      '</div>' +
      '<div class="px-lh-tiles">' +
        '<button type="button" class="px-lh-tile' + (yr1Save >= 500 ? ' is-good' : '') + '" data-px-tab="tax">' +
          '<span>Tax Savings Spotted</span>' +
          '<b>' + (yr1Save >= 500 ? inr(yr1Save) : '₹0') + '</b>' +
          '<small>' + (clockN ? (clockN + ' STCG→LTCG clock' + (clockN > 1 ? 's' : '')) : 'FY LTCG &amp; Sec 70(3)') + '</small>' +
        '</button>' +
        '<button type="button" class="px-lh-tile' + (trapN > 0 ? ' is-bad' : (cautN > 0 ? ' is-warn' : ' is-good')) + '" data-px-tab="leaks">' +
          '<span>Forensic Trap Risk</span>' +
          '<b>' + (trapN > 0 ? (trapN + ' TRAP · ' + inrShort(trapCap)) : (cautN > 0 ? (cautN + ' Caution') : '0 Traps')) + '</b>' +
          '<small>' + (frCnt.audited ? (frCnt.audited + ' stocks XBRL-audited') : '10-point cash &amp; pledge check') + '</small>' +
        '</button>' +
        '<button type="button" class="px-lh-tile' + (exitN > 0 ? ' is-bad' : (buyN > 0 ? ' is-good' : '')) + '" data-px-tab="timing">' +
          '<span>Bearish Chart Exposure</span>' +
          '<b>' + (exitN > 0 ? (exitN + ' alert · ' + inrShort(chartCap)) : (buyN > 0 ? (buyN + ' dip-buy zone' + (buyN > 1 ? 's' : '')) : 'All clear')) + '</b>' +
          '<small>' + (exitN > 0 ? 'Tighten 1-ATR trailing stops' : 'Daily support &amp; stop radar') + '</small>' +
        '</button>' +
        '<button type="button" class="px-lh-tile' + ((ml.mf_annual_leak_inr || 0) >= 300 ? ' is-warn' : '') + '" data-px-tab="leaks">' +
          '<span>Regular MF Fee Bleed</span>' +
          '<b>' + ((ml.mf_annual_leak_inr || 0) >= 300 ? (inrShort(ml.mf_annual_leak_inr) + '/yr') : 'Check MFs') + '</b>' +
          '<small>' + ((ml.mf_ten_year_leak_inr || 0) >= 1000 ? (inrShort(ml.mf_ten_year_leak_inr) + ' lost in 10 yrs') : 'Interactive 10-yr leak calculator') + '</small>' +
        '</button>' +
      '</div>' +
    '</div>';

    return '<div class="px-card px-head">' +
      '<div class="px-hero">' +
        '<div class="px-grade t-' + gradeTone(g) + '" aria-label="Portfolio MRI Grade ' + esc(g) + '">' +
          '<span class="px-grade-k">MRI Grade</span>' +
          '<b>' + esc(g) + '</b>' +
          '<small>' + (sc !== null ? sc + ' / 100' : 'Provisional') + '</small>' +
        '</div>' +
        '<div class="px-hero-copy">' +
          '<div class="px-hero-top">' +
            '<span class="px-eyebrow">Portfolio X-Ray · Money Doctor</span>' +
            '<button type="button" class="px-share-btn" data-px-act="toggle-share">' +
              (ST.shareOpen ? 'Close Share Card' : 'Share Scorecard') +
            '</button>' +
          '</div>' +
          '<p class="px-diag">' + esc(x.diagnosis || '') + '</p>' +
          '<div class="px-pillars">' + pillars + '</div>' +
        '</div>' +
      '</div>' +
      leakBanner +
      (ST.shareOpen ? shareCardHTML(x) : '') +
      '<div class="px-tabs" role="tablist" aria-label="Portfolio X-Ray interactive tools">' +
        tabs.map(function (t) {
          var on = ST.tab === t[0];
          return '<button type="button" role="tab" aria-selected="' + (on ? 'true' : 'false') +
            '" class="px-tab' + (on ? ' on' : '') + '" data-px-tab="' + t[0] + '">' +
            '<span>' + esc(t[1]) + '</span><em>' + esc(t[2]) + '</em></button>';
        }).join('') +
      '</div>' +
    '</div>';
  }

  /* ── Privacy-Safe Shareable Scorecard (ZERO rupee figures!) ────────────── */

  function shareText(x) {
    var c = x.share_card || {};
    var lines = [
      'My Indian Equity Portfolio X-Ray on Altaha:',
      '• MRI Grade: ' + (c.grade || '—') + ' (' + (c.score != null ? c.score + '/100' : '—') + ')',
      '• Holdings: ' + (c.holdings_count || 0) + ' stocks (' + (c.effective_bets || '—') + ' effective bets)',
      '• Top Sector: ' + (c.top_sector || 'Diversified')
    ];
    if (finite(c.mf_backed_pct)) lines.push('• Backed by 3+ Indian Mutual Funds: ' + Math.round(c.mf_backed_pct) + '%');
    if (finite(c.sharp_pullback_pct)) lines.push('• Sharp -18% Pullback Stress: -' + c.sharp_pullback_pct.toFixed(1) + '%');
    lines.push('Check your own portfolio free at https://altahascreener.in/#portfolio');
    return lines.join('\n');
  }

  function shareCardHTML(x) {
    var c = x.share_card || {};
    var txt = shareText(x);
    var wa = 'https://wa.me/?text=' + encodeURIComponent(txt);
    var tw = 'https://twitter.com/intent/tweet?text=' + encodeURIComponent(txt);
    return '<div class="px-share-box">' +
      '<div class="px-share-preview">' +
        '<div class="px-share-badge t-' + gradeTone(c.grade) + '"><b>' + esc(c.grade || '—') + '</b><span>' + (c.score != null ? c.score + '/100' : '') + '</span></div>' +
        '<div class="px-share-meta">' +
          '<h4>Privacy-Safe Portfolio Scorecard <span>Zero ₹ amounts shared</span></h4>' +
          '<p>' + esc((c.holdings_count || 0) + ' stocks · ' + (c.effective_bets || '—') + ' effective bets · Top sector: ' + (c.top_sector || 'Diversified') +
            (finite(c.mf_backed_pct) ? ' · ' + Math.round(c.mf_backed_pct) + '% MF-backed' : '')) + '</p>' +
          '<div class="px-share-acts">' +
            '<button type="button" class="px-btn primary" data-px-act="copy-share">Copy scorecard text</button>' +
            '<a class="px-btn" href="' + esc(wa) + '" target="_blank" rel="noopener">Share on WhatsApp ↗</a>' +
            '<a class="px-btn" href="' + esc(tw) + '" target="_blank" rel="noopener">Post on X ↗</a>' +
            '<span class="px-share-msg" id="px_share_msg" role="status"></span>' +
          '</div>' +
        '</div>' +
      '</div>' +
    '</div>';
  }

  /* ── 2. What-If Rebalance Simulator & Fresh-Cash Allocator ────────────── */

  function computeWhatIf(d) {
    var holdings = d.holdings || [];
    var plan = (d.action_plan && d.action_plan.actions) || [];
    var bySym = {};
    holdings.forEach(function (h) { bySym[h.symbol] = h; });

    var beforeVal = 0, beforeScoreSum = 0, beforeScoredVal = 0;
    holdings.forEach(function (h) {
      var v = finite(h.value) ? h.value : 0;
      beforeVal += v;
      if (finite(h.composite)) { beforeScoreSum += h.composite * v; beforeScoredVal += v; }
    });
    var beforeScore = beforeScoredVal > 0 ? beforeScoreSum / beforeScoredVal : null;
    var beforeConc = d.concentration || {};

    // Simulate selected moves
    var afterMap = {};
    holdings.forEach(function (h) {
      afterMap[h.symbol] = {
        symbol: h.symbol, value: finite(h.value) ? h.value : 0,
        score: finite(h.composite) ? h.composite : null,
        sector: h.sector || 'Unclassified'
      };
    });

    var cashFreed = 0, cashNeeded = 0, estTax = 0, toggledCount = 0;
    var todayMs = Date.now() + 330 * 60000;

    plan.forEach(function (a) {
      if (a.action === 'HOLD' || !ST.simOn[a.symbol] || !a.move) return;
      var h = bySym[a.symbol];
      if (!h) return;
      var mv = finite(a.move.value) ? a.move.value : 0;
      if (mv <= 0) return;
      toggledCount++;
      if (a.move.side === 'sell') {
        var cur = afterMap[a.symbol];
        var sellVal = Math.min(cur.value, mv);
        cur.value = Math.max(0, cur.value - sellVal);
        cashFreed += sellVal;
        // Estimate tax on profit slice sold
        if (finite(h.pnl) && h.pnl > 0 && finite(h.value) && h.value > 0) {
          var gainSlice = h.pnl * (sellVal / h.value);
          var longTerm = false;
          if (h.buy_date) {
            var bd = Date.parse(h.buy_date);
            if (isFinite(bd) && (todayMs - bd) / 86400000 > 365) longTerm = true;
          }
          estTax += gainSlice * (longTerm ? 0.125 : 0.20);
        }
        // If switch alternative exists, route freed cash into top switch pick
        var alt = (a.alternatives || [])[0];
        if (alt && alt.symbol && finite(alt.score)) {
          if (!afterMap[alt.symbol]) {
            afterMap[alt.symbol] = { symbol: alt.symbol, value: 0, score: alt.score, sector: h.sector || 'Unclassified' };
          }
          afterMap[alt.symbol].value += sellVal;
          cashNeeded += sellVal;
        }
      } else if (a.move.side === 'buy') {
        afterMap[a.symbol].value += mv;
        cashNeeded += mv;
      }
    });

    var afterRows = Object.values(afterMap).filter(function (r) { return r.value > 1; });
    var afterVal = afterRows.reduce(function (s, r) { return s + r.value; }, 0);
    var aScoreSum = 0, aScoredVal = 0, hhi = 0, top1 = 0;
    afterRows.forEach(function (r) {
      var w = afterVal > 0 ? r.value / afterVal : 0;
      hhi += w * w;
      if (w * 100 > top1) top1 = w * 100;
      if (finite(r.score)) { aScoreSum += r.score * r.value; aScoredVal += r.value; }
    });
    var afterScore = aScoredVal > 0 ? aScoreSum / aScoredVal : beforeScore;
    var afterEff = hhi > 0 ? 1 / hhi : (beforeConc.effective_n || 0);

    return {
      toggledCount: toggledCount,
      beforeScore: beforeScore, afterScore: afterScore,
      beforeTop1: beforeConc.top1_pct, afterTop1: top1,
      beforeEff: beforeConc.effective_n, afterEff: afterEff,
      cashFreed: cashFreed, cashNeeded: cashNeeded,
      netCash: cashFreed - cashNeeded,
      estTax: estTax
    };
  }

  function computeCashPlan(d, cashIn, mode) {
    var dep = (d.xray && d.xray.deploy) || {};
    var pool = (dep.existing || []).slice();
    if (mode === 'both') pool = pool.concat(dep.new_ideas || []);
    if (!pool.length || !(cashIn >= 1000)) return { rows: [], deployed: 0, leftover: cashIn };

    var totalNow = finite(dep.total_value) ? dep.total_value : (finite(d.total_value) ? d.total_value : 0);
    var totalAfter = totalNow + cashIn;
    var maxStock = finite(dep.max_stock_pct) ? dep.max_stock_pct : 15;
    var maxSector = finite(dep.max_sector_pct) ? dep.max_sector_pct : 35;

    var secVal = {};
    (d.sectors || []).forEach(function (s) { secVal[s.sector] = finite(s.value) ? s.value : 0; });

    // Score-weighted allocation respecting stock & sector caps
    var picks = pool.slice(0, 6);
    var scoreTotal = picks.reduce(function (s, p) { return s + Math.max(10, (p.score || 50) - 35); }, 0) || 1;
    var remaining = cashIn, out = [];

    picks.forEach(function (p) {
      if (remaining < p.price) return;
      var desired = cashIn * (Math.max(10, (p.score || 50) - 35) / scoreTotal);
      var stockCapRoom = Math.max(0, (maxStock / 100) * totalAfter - (p.current_value || 0));
      var curSec = secVal[p.sector] || 0;
      var secCapRoom = p.sector === 'Unclassified' ? desired : Math.max(0, (maxSector / 100) * totalAfter - curSec);
      var alloc = Math.min(remaining, desired, stockCapRoom, secCapRoom);
      var shares = Math.floor(alloc / p.price);
      if (shares < 1) return;
      var cost = shares * p.price;
      remaining -= cost;
      secVal[p.sector] = curSec + cost;
      var afterW = totalAfter > 0 ? 100 * ((p.current_value || 0) + cost) / totalAfter : 0;
      out.push({
        symbol: p.symbol, name: p.name, sector: p.sector, kind: p.kind,
        score: p.score, price: p.price, shares: shares, amount: cost, after_weight_pct: afterW
      });
    });

    return { rows: out, deployed: cashIn - remaining, leftover: remaining };
  }

  function cashRowsHTML(d, cashIn, mode) {
    var cashPlan = computeCashPlan(d, cashIn, mode);
    return cashPlan.rows.length
      ? '<div class="px-tbl-wrap"><table class="px-tbl"><thead><tr>' +
          '<th>Stock</th><th>Type</th><th>Score</th><th class="num">Price</th><th class="num">Buy Shares</th><th class="num">Amount</th><th class="num">Weight After</th>' +
        '</tr></thead><tbody>' + cashPlan.rows.map(function (r) {
          return '<tr><td><a href="stock.html?ticker=' + encodeURIComponent(r.symbol) + '" target="_blank" rel="noopener"><b>' + esc(r.symbol) + '</b></a><small>' + esc(r.sector) + '</small></td>' +
            '<td><span class="px-pill ' + (r.kind === 'new_idea' ? 't-mid' : 't-good') + '">' + (r.kind === 'new_idea' ? 'New idea' : 'Add to core') + '</span></td>' +
            '<td><b>' + Math.round(r.score) + '</b>/100</td>' +
            '<td class="num">' + inr(r.price) + '</td>' +
            '<td class="num"><b>' + r.shares + '</b></td>' +
            '<td class="num">' + inr(r.amount) + '</td>' +
            '<td class="num">' + pct(r.after_weight_pct) + '</td></tr>';
        }).join('') + '</tbody></table></div>' +
        '<p class="px-note">Deploys <b>' + inr(cashPlan.deployed) + '</b> across ' + cashPlan.rows.length + ' high-conviction stocks while keeping every holding inside your stock &amp; sector caps' +
        (cashPlan.leftover >= 1 ? ' (residual cash: ' + inr(cashPlan.leftover) + ').' : '.') + '</p>'
      : '<p class="px-empty">Enter at least ₹10,000 (or switch to "Include new ideas") to compute whole-share deployment within your policy caps.</p>';
  }

  function whatIfHTML(d) {
    var moves = ((d.action_plan && d.action_plan.actions) || []).filter(function (a) { return a.action !== 'HOLD' && a.move; });
    var sim = computeWhatIf(d);
    var scoreDelta = (finite(sim.afterScore) && finite(sim.beforeScore)) ? sim.afterScore - sim.beforeScore : 0;
    var top1Delta = (finite(sim.afterTop1) && finite(sim.beforeTop1)) ? sim.afterTop1 - sim.beforeTop1 : 0;
    var effDelta = (finite(sim.afterEff) && finite(sim.beforeEff)) ? sim.afterEff - sim.beforeEff : 0;

    var movesList = moves.length
      ? '<div class="px-sim-list">' + moves.map(function (a) {
          var on = !!ST.simOn[a.symbol];
          var alt = (a.alternatives || [])[0];
          return '<label class="px-sim-row' + (on ? ' on' : '') + '">' +
            '<input type="checkbox" data-px-sim="' + esc(a.symbol) + '"' + (on ? ' checked' : '') + '>' +
            '<span class="px-sim-tag t-' + esc(a.action.toLowerCase()) + '">' + esc(a.action) + '</span>' +
            '<span class="px-sim-main"><b>' + esc(a.symbol) + '</b><small>' + esc(a.todo) +
              (alt ? ' → Rotate into <b>' + esc(alt.symbol) + '</b> (' + Math.round(alt.score) + '/100)' : '') +
            '</small></span>' +
            '<span class="px-sim-amt">' + inrShort(a.move.value) + '</span>' +
          '</label>';
        }).join('') + '</div>'
      : '<p class="px-empty">No urgent Exit/Trim/Add moves flagged — try the Fresh-Cash Allocator below to deploy new money cleanly.</p>';

    var cashRows = '<div id="px_deploy_out">' + cashRowsHTML(d, ST.cashIn, ST.cashMode) + '</div>';

    return '<div class="px-panel">' +
      '<div class="px-card">' +
        '<div class="px-sec-head"><div><h3>What-If Rebalance Simulator</h3>' +
          '<p>Tick or untick suggested moves below to preview your exact Before → After portfolio health and tax impact before placing a single trade.</p></div>' +
          (moves.length ? '<div class="px-sec-acts"><button type="button" class="px-btn sm" data-px-act="sim-all">Select all</button><button type="button" class="px-btn sm" data-px-act="sim-none">Clear</button></div>' : '') +
        '</div>' +
        '<div class="px-kpis">' +
          '<div class="px-kpi"><span>Portfolio Score</span><b>' + (finite(sim.beforeScore) ? Math.round(sim.beforeScore) : '—') + ' → ' + (finite(sim.afterScore) ? Math.round(sim.afterScore) : '—') + '</b>' +
            '<small class="' + (scoreDelta > 0.2 ? 'up' : scoreDelta < -0.2 ? 'dn' : '') + '">' + (Math.abs(scoreDelta) >= 0.2 ? (scoreDelta > 0 ? '+' : '−') + Math.abs(scoreDelta).toFixed(1) + ' pts change' : 'Toggle moves below') + '</small></div>' +
          '<div class="px-kpi"><span>Largest Stock Risk</span><b>' + pct(sim.beforeTop1) + ' → ' + pct(sim.afterTop1) + '</b>' +
            '<small class="' + (top1Delta < -0.2 ? 'up' : top1Delta > 0.2 ? 'dn' : '') + '">' + (Math.abs(top1Delta) >= 0.2 ? signedPct(top1Delta) + ' concentration' : 'Unchanged') + '</small></div>' +
          '<div class="px-kpi"><span>Effective Bets</span><b>' + (finite(sim.beforeEff) ? sim.beforeEff.toFixed(1) : '—') + ' → ' + (finite(sim.afterEff) ? sim.afterEff.toFixed(1) : '—') + '</b>' +
            '<small class="' + (effDelta > 0.1 ? 'up' : '') + '">' + (effDelta > 0.1 ? '+' + effDelta.toFixed(1) + ' better spread' : '1 ÷ HHI spread') + '</small></div>' +
          '<div class="px-kpi"><span>Est. Tax on Sells</span><b>' + inrShort(sim.estTax) + '</b>' +
            '<small>' + (sim.cashFreed > 0 ? inrShort(sim.cashFreed) + ' rotated / freed' : 'No sells selected') + '</small></div>' +
        '</div>' +
        movesList +
      '</div>' +
      '<div class="px-card">' +
        '<div class="px-sec-head"><div><h3>Smart Fresh-Cash Allocator</h3>' +
          '<p>Got new money to invest? Enter any amount to see exact share counts across strong holdings &amp; leading sectors — never breaching your risk limits.</p></div></div>' +
        '<div class="px-cash-bar">' +
          '<label class="px-cash-in"><span>Fresh cash (₹)</span><input type="number" id="px_cash_amt" min="0" step="5000" value="' + esc(ST.cashIn) + '"></label>' +
          '<div class="px-cash-chips">' +
            [25000, 50000, 100000, 250000, 500000].map(function (v) {
              return '<button type="button" class="px-btn sm' + (ST.cashIn === v ? ' on' : '') + '" data-px-cash="' + v + '">' + inrShort(v) + '</button>';
            }).join('') +
          '</div>' +
          '<div class="px-cash-mode">' +
            '<button type="button" class="px-btn sm' + (ST.cashMode === 'existing' ? ' on' : '') + '" data-px-cmode="existing">Existing winners only</button>' +
            '<button type="button" class="px-btn sm' + (ST.cashMode === 'both' ? ' on' : '') + '" data-px-cmode="both">Include new ideas</button>' +
          '</div>' +
        '</div>' +
        cashRows +
      '</div>' +
    '</div>';
  }

  /* ── 3. Indian Crash & Macro Stress Test Lab ──────────────────────────── */

  function computeCustomStress(d, sliders) {
    var holdings = d.holdings || [];
    var total = finite(d.total_value) ? d.total_value : 0;
    var delta = 0, rows = [];
    holdings.forEach(function (h) {
      var val = finite(h.value) ? h.value : 0;
      var sec = h.sector || 'Unclassified';
      var sh = finite(sliders[sec]) ? sliders[sec] : 0;
      var imp = val * sh / 100;
      delta += imp;
      rows.push({ symbol: h.symbol, sector: sec, value: val, shock: sh, impact: imp });
    });
    rows.sort(function (a, b) { return a.impact - b.impact; });
    return {
      total: total, delta: delta,
      after: total + delta,
      pct: total > 0 ? 100 * delta / total : 0,
      rows: rows
    };
  }

  function stressHTML(d) {
    var st = (d.xray && d.xray.stress) || {};
    if (!st.available) return '<div class="px-card"><p class="px-empty">Add priced holdings to run Indian crash &amp; macro stress tests.</p></div>';
    var scenarios = st.scenarios || [];
    var sectors = st.sector_weights || [];
    var activeSc = scenarios.filter(function (s) { return s.id === ST.scenarioId; })[0] || scenarios[0];

    // If sliders empty, seed from active scenario
    var hasSlider = Object.keys(ST.sliders).length > 0;
    var effSliders = {};
    sectors.forEach(function (s) {
      if (hasSlider && finite(ST.sliders[s.sector])) effSliders[s.sector] = ST.sliders[s.sector];
      else effSliders[s.sector] = activeSc ? (activeSc.impact_pct || 0) : 0;
    });
    // Actually compute live impact: if custom sliders untouched, show exact activeSc numbers; if dragged, show live slider numbers!
    var live = hasSlider ? computeCustomStress(d, ST.sliders) : null;
    var showDelta = live ? live.delta : (activeSc ? activeSc.impact_inr : 0);
    var showPct = live ? live.pct : (activeSc ? activeSc.impact_pct : 0);
    var showAfter = live ? live.after : (activeSc ? activeSc.value_after : st.total_value);
    var hardest = live ? (live.rows[0] || null) : (activeSc ? activeSc.worst_stock : null);

    return '<div class="px-panel">' +
      '<div class="px-card">' +
        '<div class="px-sec-head"><div><h3>Indian Crash &amp; Macro Stress Lab</h3>' +
          '<p>Replay iconic Indian market shocks on your actual holdings, or drag individual sector sliders below to build your own stress scenario.</p></div>' +
          (hasSlider ? '<button type="button" class="px-btn sm" data-px-act="stress-reset">Reset sliders</button>' : '') +
        '</div>' +
        '<div class="px-sc-grid">' + scenarios.map(function (sc) {
          var on = !hasSlider && ST.scenarioId === sc.id;
          var pos = sc.impact_pct >= 0;
          var isRally = finite(sc.nifty_pct) && sc.nifty_pct > 0;
          var pillCls = sc.resilient ? 't-good' : (isRally ? 't-mid' : 't-bad');
          var pillTxt = sc.resilient
            ? (isRally ? 'Outperforms Nifty' : 'Beats Nifty')
            : (isRally ? 'Lags Nifty' : 'Harder hit');
          return '<button type="button" class="px-sc' + (on ? ' on' : '') + '" data-px-sc="' + esc(sc.id) + '">' +
            '<div class="px-sc-top"><b>' + esc(sc.name) + '</b><span class="px-pill ' + pillCls + '">' +
              pillTxt + '</span></div>' +
            '<div class="px-sc-num ' + (pos ? 'up' : 'dn') + '">' + signedInr(sc.impact_inr) + ' <em>(' + signedPct(sc.impact_pct) + ')</em></div>' +
            '<small>' + esc(sc.subtitle) + '</small>' +
          '</button>';
        }).join('') + '</div>' +
        '<div class="px-kpis">' +
          '<div class="px-kpi"><span>' + (hasSlider ? 'Custom Shock Impact' : esc(activeSc.name)) + '</span>' +
            '<b class="' + (showDelta >= 0 ? 'up' : 'dn') + '">' + signedInr(showDelta) + '</b>' +
            '<small>' + signedPct(showPct) + ' portfolio move</small></div>' +
          '<div class="px-kpi"><span>Portfolio Value After</span><b>' + inrShort(showAfter) + '</b>' +
            '<small>From ' + inrShort(st.total_value) + ' today</small></div>' +
          '<div class="px-kpi"><span>vs Nifty 50</span><b>' + (hasSlider ? 'Custom' : signedPct(activeSc.vs_nifty_pp) + ' pp') + '</b>' +
            '<small>' + (hasSlider ? 'Live sector sliders active' : 'Nifty moves ' + signedPct(activeSc.nifty_pct)) + '</small></div>' +
          '<div class="px-kpi"><span>#1 Risk Driver</span><b>' + esc(hardest ? hardest.symbol : '—') + '</b>' +
            '<small class="dn">' + (hardest ? signedInr(hardest.impact_inr != null ? hardest.impact_inr : hardest.impact) + ' impact' : '') + '</small></div>' +
        '</div>' +
        '<h4 class="px-subh">Custom Sector Shock Sliders (−30% to +30%)</h4>' +
        '<div class="px-sliders">' + sectors.map(function (s) {
          var cur = hasSlider && finite(ST.sliders[s.sector]) ? ST.sliders[s.sector] : 0;
          var imp = s.value * cur / 100;
          return '<div class="px-sl-row">' +
            '<div class="px-sl-lbl"><b>' + esc(s.sector) + '</b><small>' + pct(s.weight_pct) + ' · ' + s.count + ' stock' + (s.count === 1 ? '' : 's') + '</small></div>' +
            '<input type="range" min="-30" max="30" step="1" value="' + cur + '" data-px-sl="' + esc(s.sector) + '" aria-label="Shock percent for ' + esc(s.sector) + '">' +
            '<div class="px-sl-val ' + (cur > 0 ? 'up' : cur < 0 ? 'dn' : '') + '"><b>' + signedPct(cur, 0) + '</b><small>' + signedInr(imp) + '</small></div>' +
          '</div>';
        }).join('') + '</div>' +
      '</div>' +
    '</div>';
  }

  /* ── 4. India Tax Clock & Harvest Radar ───────────────────────────────── */

  function taxHTML(d) {
    var t = (d.xray && d.xray.tax) || {};
    var clock = t.ltcg_clock || [];
    var losses = t.harvest_losses || [];
    var winners = t.ltcg_winners || [];
    var meterPct = finite(t.ltcg_meter_pct) ? t.ltcg_meter_pct : 0;

    return '<div class="px-panel">' +
      '<div class="px-card">' +
        '<div class="px-sec-head"><div><h3>India Equity Tax Optimizer · ' + esc(t.fy || 'Current FY') + '</h3>' +
          '<p>Built for Indian tax rules: 20% STCG (≤365 days), 12.5% LTCG (&gt;365 days), ₹1.25 Lakh annual tax-free LTCG step-up, and Sec 70(3) loss set-off before 31 March (' + esc(t.days_to_fy_end || 0) + ' days left).</p></div></div>' +
        (t.needs_buy_dates
          ? '<div class="px-banner"><b>Unlock your 365-day LTCG Tax Clock:</b> You entered buy prices, but no buy dates yet. Tap any stock row above and add its <b>Bought</b> date — then click Analyse to see exact LTCG countdown dates and your ₹1.25L tax-free harvest room.</div>'
          : '') +
        (t.costed_count === 0
          ? '<div class="px-banner"><b>Add average buy prices &amp; buy dates above</b> to activate your 365-day LTCG Tax Clock, ₹1.25 Lakh tax-free harvest gauge, and Sec 70(3) loss harvesting.</div>'
          : '') +
        '<div class="px-kpis">' +
          '<div class="px-kpi"><span>Total Tax Opportunity</span><b class="up">' + inr(t.total_tax_opportunity || 0) + '</b><small>Clock + ₹1.25L step-up + loss shield</small></div>' +
          '<div class="px-kpi"><span>LTCG Clock Savings</span><b>' + inr(t.ltcg_clock_saving || 0) + '</b><small>' + clock.length + ' stock' + (clock.length === 1 ? '' : 's') + ' within 60d of 1 yr</small></div>' +
          '<div class="px-kpi"><span>Tax-Free LTCG Room</span><b>' + inr(t.ltcg_free_harvestable || 0) + '</b><small>Saves ' + inr(t.ltcg_free_tax_saved || 0) + ' @ 12.5%</small></div>' +
          '<div class="px-kpi"><span>Sec 70(3) Loss Shield</span><b>' + inr(t.sec70_saving || 0) + '</b><small>' + losses.length + ' loss candidate' + (losses.length === 1 ? '' : 's') + '</small></div>' +
        '</div>' +

        '<div class="px-meter-box">' +
          '<div class="px-meter-top"><b>₹1.25 Lakh Annual Tax-Free LTCG Step-Up Meter</b><span>' + inr(t.ltcg_free_harvestable || 0) + ' of ₹1,25,000 (' + meterPct.toFixed(0) + '%)</span></div>' +
          '<div class="px-meter-track" aria-hidden="true"><i style="width:' + meterPct + '%"></i></div>' +
          '<small>' + (winners.length
            ? 'You can book up to ' + inr(t.ltcg_free_harvestable || 0) + ' of long-term profit across ' + winners.slice(0, 3).map(function (w) { return w.symbol; }).join(', ') + ' and re-buy immediately to permanently step up your cost basis tax-free.'
            : 'No long-term (&gt;365 days) profitable holdings detected yet. Add buy dates older than 1 year to measure your tax-free step-up room.') + '</small>' +
        '</div>' +

        '<h4 class="px-subh">365-Day LTCG Tax Clock (Wait &amp; Save 7.5% Tax)</h4>' +
        (clock.length
          ? '<div class="px-tbl-wrap"><table class="px-tbl"><thead><tr><th>Stock</th><th class="num">Unrealised Gain</th><th class="num">Wait</th><th>LTCG Unlocks</th><th class="num">Tax Saved</th></tr></thead><tbody>' +
            clock.map(function (c) {
              return '<tr><td><b>' + esc(c.symbol) + '</b><small>Held ' + c.held_days + ' days</small></td>' +
                '<td class="num up">' + inr(c.gain) + ' <small>(' + signedPct(c.pnl_pct) + ')</small></td>' +
                '<td class="num"><span class="px-pill t-mid">' + c.days_left + ' days</span></td>' +
                '<td>' + esc(c.unlock_date) + '</td>' +
                '<td class="num up"><b>' + inr(c.tax_saved) + '</b></td></tr>';
            }).join('') + '</tbody></table></div>'
          : '<p class="px-empty">No profitable holding is within 60 days of completing 365 days right now.</p>') +

        '<h4 class="px-subh">Sec 70(3) Tax-Loss Harvesting Candidates (Before 31 March)</h4>' +
        (losses.length
          ? '<div class="px-tbl-wrap"><table class="px-tbl"><thead><tr><th>Stock</th><th>Bucket</th><th class="num">Unrealised Loss</th><th class="num">Max Tax Shield</th><th>Income Tax Rule</th></tr></thead><tbody>' +
            losses.map(function (l) {
              var bLbl = l.bucket === 'short' ? 'STCL (20% / 12.5%)' : l.bucket === 'long' ? 'LTCL (12.5% only)' : 'Add buy date';
              return '<tr><td><b>' + esc(l.symbol) + '</b><small>' + signedPct(l.pnl_pct) + '</small></td>' +
                '<td><span class="px-pill ' + (l.bucket === 'short' ? 't-good' : 't-mid') + '">' + esc(bLbl) + '</span></td>' +
                '<td class="num dn">' + inr(-l.loss) + '</td>' +
                '<td class="num up"><b>' + inr(l.est_tax_shield) + '</b></td>' +
                '<td><small>' + esc(l.note) + '</small></td></tr>';
            }).join('') + '</tbody></table></div>'
          : '<p class="px-empty">None of your costed holdings are sitting at an unrealised loss.</p>') +
      '</div>' +
    '</div>';
  }

  /* ── 5. Institutional Mutual Fund Backing & NSE Quarterly Earnings X-Ray ── */

  function xrayHTML(d) {
    var x = d.xray || {};
    var rows = x.holdings || [];
    var mfSub = x.mf_basis === 'amc'
      ? 'Capital in 3+ Indian MFs or ≥8% FII+DII'
      : 'Capital with ≥8% FII+DII or ≥1% MF holders';
    return '<div class="px-panel">' +
      '<div class="px-card">' +
        '<div class="px-sec-head"><div><h3>Institutional, MF Backing &amp; Quarterly Earnings X-Ray</h3>' +
          '<p>See Indian Mutual Fund schemes, NSE institutional &amp; promoter ownership alongside real quarterly/annual Sales YoY, Profit YoY, ROE, and Debt/Equity.</p></div></div>' +
        '<div class="px-kpis">' +
          '<div class="px-kpi"><span>Institutional &amp; MF Backing</span><b>' + (finite(x.mf_backed_pct) ? pct(x.mf_backed_pct, 0) : '—') + '</b><small>' + mfSub + '</small></div>' +
          '<div class="px-kpi"><span>Earnings Growing</span><b class="up">' + pct(x.earnings_accel_pct || 0, 0) + '</b><small>Capital in healthy YoY growers</small></div>' +
          '<div class="px-kpi"><span>Profit Contracting</span><b class="' + ((x.earnings_weak_pct || 0) > 0 ? 'dn' : '') + '">' + pct(x.earnings_weak_pct || 0, 0) + '</b><small>Capital with falling YoY profit</small></div>' +
          '<div class="px-kpi"><span>Stocks X-Rayed</span><b>' + rows.length + '</b><small>Live MF + NSE filings join</small></div>' +
        '</div>' +
        '<div class="px-tbl-wrap"><table class="px-tbl"><thead><tr>' +
          '<th>Stock</th><th class="num">Weight</th><th>Institutional / MF Backing</th><th class="num">Sales YoY</th><th class="num">Profit YoY</th><th class="num">ROE</th><th class="num">D/E</th><th>Earnings Health</th>' +
        '</tr></thead><tbody>' + rows.map(function (r) {
          var mfTxt = '';
          var promSub = finite(r.promoter_pct) ? ('Promoter ' + r.promoter_pct.toFixed(1) + '%') : '';
          var instSub = finite(r.institutions_pct) ? ('FII+DII ' + r.institutions_pct.toFixed(1) + '%') : '';
          if (finite(r.mf_schemes) && r.mf_schemes > 0) {
            mfTxt = '<b>' + r.mf_schemes + ' MF scheme' + (r.mf_schemes === 1 ? '' : 's') + '</b>' +
              (r.mf_top && r.mf_top.length ? '<small>' + esc(r.mf_top.slice(0, 2).join(' · ')) + '</small>' : (instSub ? '<small>' + esc(instSub) + '</small>' : ''));
          } else if (r.qtr_holders && r.qtr_holders.length) {
            mfTxt = '<b>' + (r.qtr_mf_count > 0 ? (r.qtr_mf_count + ' MF' + (r.qtr_mf_count === 1 ? '' : 's') + ' (≥1%)') : (r.qtr_holders.length + ' Inst. (≥1%)')) + '</b>' +
              '<small>' + esc(r.qtr_holders.slice(0, 2).join(' · ')) + '</small>';
          } else if (finite(r.institutions_pct)) {
            var icls = r.institutions_pct >= 15 ? 't-good' : (r.institutions_pct >= 5 ? 't-mid' : '');
            mfTxt = (icls ? '<span class="px-pill ' + icls + '">' + r.institutions_pct.toFixed(1) + '% FII+DII</span>' : '<b>' + r.institutions_pct.toFixed(1) + '% FII+DII</b>') +
              (promSub ? '<small>' + esc(promSub) + '</small>' : '');
          } else if (r.mf_schemes === 0) {
            mfTxt = '<span class="px-pill t-mid">No MF schemes</span>' + (promSub ? '<small>' + esc(promSub) + '</small>' : '');
          } else if (promSub) {
            mfTxt = '<span class="px-mute">' + esc(promSub) + '</span>';
          } else {
            mfTxt = '<span class="px-mute">Syncing</span>';
          }
          var tag = r.earnings_tag
            ? '<span class="px-pill t-' + (r.earnings_tone === 'good' ? 'good' : r.earnings_tone === 'bad' ? 'bad' : 'mid') + '">' + esc(r.earnings_tag) + '</span>' +
              (r.period ? '<small>' + esc(r.period) + '</small>' : '')
            : '<span class="px-mute">—</span>';
          return '<tr>' +
            '<td><a href="stock.html?ticker=' + encodeURIComponent(r.symbol) + '" target="_blank" rel="noopener"><b>' + esc(r.symbol) + '</b></a><small>' + esc(r.sector) + '</small></td>' +
            '<td class="num">' + pct(r.weight_pct) + '</td>' +
            '<td>' + mfTxt + '</td>' +
            '<td class="num ' + (finite(r.rev_yoy) ? (r.rev_yoy >= 0 ? 'up' : 'dn') : '') + '">' + signedPct(r.rev_yoy) + '</td>' +
            '<td class="num ' + (finite(r.pat_yoy) ? (r.pat_yoy >= 0 ? 'up' : 'dn') : '') + '">' + signedPct(r.pat_yoy) + '</td>' +
            '<td class="num">' + pct(r.roe) + '</td>' +
            '<td class="num">' + (finite(r.de) ? r.de.toFixed(2) : '—') + '</td>' +
            '<td>' + tag + '</td>' +
          '</tr>';
        }).join('') + '</tbody></table></div>' +
      '</div>' +
    '</div>';
  }

  /* ── 5b. Price Action Entry, Stop-Loss & Exit Levels Radar ─────────────── */

  function timingHTML(d) {
    var x = d.xray || {};
    var rows = x.holdings || [];
    var tr = x.timing_radar || {};
    var cnt = tr.counts || {};
    var exits = tr.exit_warnings || [];
    var buys = tr.buy_zones || [];
    var T = root.AltahaTiming;

    function ticketBlock(list, heading, sizer) {
      if (!list.length) return '';
      return '<div class="px-pa-stack">' + list.slice(0, 4).map(function (it) {
        var hdr = it.symbol + ' (' + pct(it.weight_pct) + ' of book · ' + (finite(it.pnl_pct) ? signedPct(it.pnl_pct) + ' P&L' : 'held') + ') · ' + heading;
        return T ? T.ticket(it.timing, { heading: hdr, sizer: sizer }) : '';
      }).join('') + '</div>';
    }

    var tableRows = rows.map(function (r) {
      var tm = r.timing;
      var open = ST.timingOpen === r.symbol;
      var pill = tm && T ? T.pill(tm, { compact: true }) : '<span class="px-mute">Chart syncing</span>';
      var sup = tm && tm.support ? (inr(tm.support[0]) + '–' + inr(tm.support[1])) : '—';
      var res = tm && tm.resistance ? (inr(tm.resistance[0]) + '–' + inr(tm.resistance[1])) : 'Open highs';
      var stp = tm && finite(tm.stop) ? inr(tm.stop) : '—';
      var rsk = tm && finite(tm.risk_pct) ? ('−' + Number(tm.risk_pct).toFixed(1) + '%') : '';
      var btn = tm && tm.available
        ? '<button type="button" class="px-btn sm' + (open ? ' on' : '') + '" data-px-chart="' + esc(r.symbol) + '">' + (open ? 'Hide chart' : 'Chart ▾') + '</button>'
        : '<span class="px-mute">—</span>';
      var mainRow = '<tr>' +
        '<td><a href="stock.html?ticker=' + encodeURIComponent(r.symbol) + '" target="_blank" rel="noopener"><b>' + esc(r.symbol) + '</b></a><small>' + pct(r.weight_pct) + ' weight</small></td>' +
        '<td>' + pill + '</td>' +
        '<td class="num">' + esc(sup) + '</td>' +
        '<td class="num">' + esc(res) + '</td>' +
        '<td class="num dn"><b>' + esc(stp) + '</b>' + (rsk ? '<small>' + esc(rsk) + '</small>' : '') + '</td>' +
        '<td class="num">' + btn + '</td>' +
      '</tr>';
      var expRow = (open && tm && T)
        ? '<tr class="px-pa-exp"><td colspan="6">' + T.ticket(tm, { heading: r.symbol + ' · Support, Resistance, Trailing Stop & Entry Timing', sizer: tm.side !== 'bearish' }) + '</td></tr>'
        : '';
      return mainRow + expRow;
    }).join('');

    return '<div class="px-panel">' +
      '<div class="px-card">' +
        '<div class="px-sec-head"><div><h3>Price Action Entry, Stop-Loss &amp; Exit Radar</h3>' +
          '<p>Exact chart support, resistance, 1-ATR trailing stop-losses, and live candle triggers specifically for the stocks you own — zero random market noise.</p></div></div>' +
        '<div class="px-kpis">' +
          '<div class="px-kpi"><span>Bearish / Exit Alerts</span><b class="' + ((cnt.exit_warnings || 0) > 0 ? 'dn' : '') + '">' + (cnt.exit_warnings || 0) + '</b><small>Rejection at resistance or downtrend</small></div>' +
          '<div class="px-kpi"><span>Dip-Buy / Add Zones</span><b class="' + ((cnt.buy_zones || 0) > 0 ? 'up' : '') + '">' + (cnt.buy_zones || 0) + '</b><small>At support or breakout trigger</small></div>' +
          '<div class="px-kpi"><span>Near Resistance</span><b>' + (cnt.resistance_watch || 0) + '</b><small>Within ~2% of overhead supply</small></div>' +
          '<div class="px-kpi"><span>Holdings Charted</span><b>' + (cnt.covered || 0) + ' / ' + rows.length + '</b><small>Daily support &amp; 1-ATR stop engine</small></div>' +
        '</div>' +
        (exits.length ? '<h4 class="px-subh">Bearish Warnings · Protect Profits &amp; Review Stops</h4>' + ticketBlock(exits, 'Bearish Warning', false) : '') +
        (buys.length ? '<h4 class="px-subh">Active Buy / Add Zones · Support &amp; Breakout Setups</h4>' + ticketBlock(buys, 'Buy / Add Timing', true) : '') +
        '<h4 class="px-subh">All Holdings · Support, Resistance &amp; 1-ATR Protective Stops</h4>' +
        (rows.length
          ? '<div class="px-tbl-wrap"><table class="px-tbl"><thead><tr>' +
              '<th>Stock</th><th>Chart Timing Signal</th><th class="num">Support Zone</th><th class="num">Resistance</th><th class="num">1-ATR Stop</th><th class="num">Mini-Chart</th>' +
            '</tr></thead><tbody>' + tableRows + '</tbody></table></div>'
          : '<p class="px-empty">Add holdings above to calculate chart support, resistance, and trailing stop-losses.</p>') +
      '</div>' +
    '</div>';
  }

  /* ── 6. Portfolio Money-Leak Scanner & Forensic Trap Surgery Tab ─────── */

  function mfBleedOutHTML(amt) {
    var v = Math.max(0, Number(amt) || 0);
    var yr1 = v * 0.009;
    var yr10 = v * (Math.pow(1.12, 10) - Math.pow(1.111, 10));
    var yr20 = v * (Math.pow(1.12, 20) - Math.pow(1.111, 20));
    return '<div class="px-mf-calc-out">' +
      '<div><span>Year-1 Hidden Commission</span><b class="dn">' + inr(yr1) + '/yr</b><small>~0.90% typical Regular equity TER gap</small></div>' +
      '<div><span>10-Year Wealth Destroyed</span><b class="dn">' + inrShort(yr10) + '</b><small>Compounded at 12% CAGR</small></div>' +
      '<div><span>20-Year Wealth Destroyed</span><b class="dn">' + inrShort(yr20) + '</b><small>Switching to Direct keeps this for you</small></div>' +
    '</div>';
  }

  function leaksHTML(d) {
    var x = d.xray || {};
    var ml = x.money_leak || {};
    var fr = x.forensic_radar || {};
    var frCnt = fr.counts || {};
    var traps = fr.traps || [];
    var cautions = fr.cautions || [];
    var rows = x.holdings || [];
    var F = root.AltahaForensic;

    var surgeryList = (ml.surgery || []).length
      ? '<div class="px-surg-list">' + (ml.surgery || []).map(function (s, idx) {
          return '<div class="px-surg-item t-' + esc(s.tone || 'warn') + '">' +
            '<div class="px-surg-num">' + (idx + 1) + '</div>' +
            '<div class="px-surg-body">' +
              '<div class="px-surg-top">' +
                '<span class="px-surg-tag">' + esc(s.tag || '') + '</span>' +
                '<b>' + esc(s.title || '') + '</b>' +
              '</div>' +
              '<p>' + esc(s.detail || '') + '</p>' +
            '</div>' +
            '<div class="px-surg-right">' +
              '<b class="' + (s.tone === 'good' || s.tone === 'info' ? 'up' : 'dn') + '">' + inrShort(s.rupee_impact) + '</b>' +
              '<small>' + esc(s.rupee_label || '') + '</small>' +
              (s.action_tab && s.action_tab !== 'leaks'
                ? '<button type="button" class="px-btn sm" data-px-tab="' + esc(s.action_tab) + '">Fix now →</button>' : '') +
            '</div>' +
          '</div>';
        }).join('') + '</div>'
      : '<p class="px-empty">No urgent tax bombs, forensic traps, or commission leaks flagged on the uploaded holdings.</p>';

    var flaggedCards = (traps.concat(cautions)).length && F
      ? '<div class="px-pa-stack">' + traps.concat(cautions).map(function (item) {
          var hd = item.symbol + ' (' + pct(item.weight_pct) + ' of portfolio · ' + inrShort(item.value) + ') · Forensic Audit';
          return F.card(item.forensic, { heading: hd });
        }).join('') + '</div>'
      : '';

    var auditRows = rows.map(function (r) {
      var fo = r.forensic;
      var open = ST.forOpen === r.symbol;
      var pill = (fo && F) ? F.pill(fo) : '<span class="px-mute">Pending filings</span>';
      var sc = (fo && finite(fo.score)) ? (fo.score + '/100') : '—';
      var topFlag = (fo && fo.flags && fo.flags.length && fo.flags[0].severity !== 'pass')
        ? (fo.flags[0].title + ' (' + fo.flags[0].metric + ')')
        : (fo && fo.verdict === 'CLEAN' ? 'All checked cash-flow, pledge &amp; filing tests clean' : 'Limited statutory filings');
      var btn = (fo && fo.flags && fo.flags.length)
        ? '<button type="button" class="px-btn sm' + (open ? ' on' : '') + '" data-px-for="' + esc(r.symbol) + '">' + (open ? 'Hide audit' : 'Audit ▾') + '</button>'
        : '<span class="px-mute">—</span>';
      var trMain = '<tr>' +
        '<td><a href="stock.html?ticker=' + encodeURIComponent(r.symbol) + '" target="_blank" rel="noopener"><b>' + esc(r.symbol) + '</b></a><small>' + inrShort(r.value) + ' · ' + pct(r.weight_pct) + '</small></td>' +
        '<td>' + pill + '</td>' +
        '<td class="num"><b>' + esc(sc) + '</b></td>' +
        '<td>' + esc(topFlag) + '</td>' +
        '<td class="num">' + btn + '</td>' +
      '</tr>';
      var trExp = (open && fo && F)
        ? '<tr class="px-pa-exp"><td colspan="5">' + F.card(fo, { heading: r.symbol + ' · Full 10-Point Forensic Audit', expandPassed: true }) + '</td></tr>'
        : '';
      return trMain + trExp;
    }).join('');

    var estVal = (ml.mf_regular_value && ml.mf_regular_value > 0) ? ml.mf_regular_value : ST.mfEst;
    var mfCalc = '<div class="px-mf-calc">' +
      '<div class="px-mf-calc-h">' +
        '<div><h4>Hidden Regular Mutual Fund Commission Bleed Check</h4>' +
          '<p>Regular MF plans silently deduct ~0.9%/yr in distributor commissions compared to Direct plans. Slide or enter your total Regular MF holdings to see your 10-year wealth bleed:</p></div>' +
        '<div class="px-mf-chips">' +
          [500000, 1500000, 3000000, 5000000].map(function (v) {
            return '<button type="button" class="px-btn sm' + (estVal === v ? ' on' : '') + '" data-px-mfest="' + v + '">' + inrShort(v) + '</button>';
          }).join('') +
        '</div>' +
      '</div>' +
      '<div id="px_mf_bleed_out">' + mfBleedOutHTML(estVal) + '</div>' +
    '</div>';

    return '<div class="px-panel">' +
      '<div class="px-card">' +
        '<div class="px-sec-head"><div><h3>Portfolio Surgery · Money-Leak &amp; Forensic Trap Prescription</h3>' +
          '<p>Every avoidable rupee leak (STCG tax bombs, FY tax-loss recovery, Regular MF commissions) and high-risk forensic trap spotted across your holdings.</p></div></div>' +
        '<div class="px-kpis">' +
          '<div class="px-kpi"><span>Year-1 Tax &amp; Fee Savings</span><b class="up">' + inr(ml.total_saveable_yr1_inr || 0) + '</b><small>Direct rupee savings spotted</small></div>' +
          '<div class="px-kpi"><span>Forensic Traps Found</span><b class="' + ((frCnt.traps || 0) > 0 ? 'dn' : 'up') + '">' + (frCnt.traps || 0) + ' TRAP · ' + (frCnt.cautions || 0) + ' Caution</b><small>' + inrShort(ml.trap_capital_inr || 0) + ' in TRAP stocks</small></div>' +
          '<div class="px-kpi"><span>Bearish Chart Exposure</span><b class="' + ((ml.chart_risk_count || 0) > 0 ? 'dn' : '') + '">' + inrShort(ml.chart_risk_inr || 0) + '</b><small>' + (ml.chart_risk_count || 0) + ' stock(s) rejecting resistance</small></div>' +
          '<div class="px-kpi"><span>Excess Over Cap</span><b>' + inrShort(ml.concentration_excess_inr || 0) + '</b><small>Above single-stock safety cap</small></div>' +
        '</div>' +
        '<h4 class="px-subh">Step-by-Step Portfolio Surgery</h4>' +
        surgeryList +
        (flaggedCards ? '<h4 class="px-subh">Flagged Forensic Trap &amp; Caution Holdings</h4>' + flaggedCards : '') +
        mfCalc +
        '<h4 class="px-subh">All Holdings · 10-Point Forensic Integrity Audit</h4>' +
        '<div class="px-tbl-wrap"><table class="px-tbl"><thead><tr>' +
          '<th>Stock</th><th>Forensic Verdict</th><th class="num">Integrity</th><th>Key Finding</th><th class="num">Report</th>' +
        '</tr></thead><tbody>' + auditRows + '</tbody></table></div>' +
      '</div>' +
    '</div>';
  }

  /* ── Mount & Wiring ───────────────────────────────────────────────────── */

  function paint(host) {
    var d = ST.report;
    var x = d && d.xray;
    if (!host || !x || !x.available) {
      if (host) { host.hidden = true; host.innerHTML = ''; }
      return;
    }
    var body = '';
    if (ST.tab === 'leaks') body = leaksHTML(d);
    else if (ST.tab === 'timing') body = timingHTML(d);
    else if (ST.tab === 'whatif') body = whatIfHTML(d);
    else if (ST.tab === 'stress') body = stressHTML(d);
    else if (ST.tab === 'tax') body = taxHTML(d);
    else if (ST.tab === 'xray') body = xrayHTML(d);

    host.innerHTML = '<div class="px-wrap">' + headerHTML(x, d) + body + '</div>';
    host.hidden = false;

    // Keep #pf_plan visible on the default 'plan' tab and cleanly tucked away
    // when exploring an interactive lab tab (and always visible on initial load!).
    var planHost = ST.opts.planHost;
    if (planHost) {
      var hasPlan = !!(d.action_plan && d.action_plan.available && (d.action_plan.actions || []).length);
      planHost.hidden = !(hasPlan && ST.tab === 'plan');
    }
  }

  function wire(host) {
    if (host.__pxWired) return;
    host.__pxWired = true;
    if (root.AltahaTiming) root.AltahaTiming.wire(host);
    if (root.AltahaForensic) root.AltahaForensic.wire(host);

    host.addEventListener('click', function (e) {
      var mfBtn = e.target.closest && e.target.closest('[data-px-mfest]');
      if (mfBtn && host.contains(mfBtn)) {
        ST.mfEst = Number(mfBtn.getAttribute('data-px-mfest')) || 1500000;
        paint(host);
        return;
      }
      var foBtn = e.target.closest && e.target.closest('[data-px-for]');
      if (foBtn && host.contains(foBtn)) {
        var fsym = foBtn.getAttribute('data-px-for');
        ST.forOpen = ST.forOpen === fsym ? '' : fsym;
        paint(host);
        return;
      }
      var ch = e.target.closest && e.target.closest('[data-px-chart]');
      if (ch && host.contains(ch)) {
        var sym = ch.getAttribute('data-px-chart');
        ST.timingOpen = ST.timingOpen === sym ? '' : sym;
        paint(host);
        return;
      }
      var tab = e.target.closest && e.target.closest('[data-px-tab]');
      if (tab && host.contains(tab)) {
        ST.tab = tab.getAttribute('data-px-tab');
        track('portfolio_xray_tab', { tab: ST.tab });
        paint(host);
        return;
      }
      var act = e.target.closest && e.target.closest('[data-px-act]');
      if (act && host.contains(act)) {
        var k = act.getAttribute('data-px-act');
        if (k === 'toggle-share') { ST.shareOpen = !ST.shareOpen; paint(host); return; }
        if (k === 'copy-share') {
          var txt = shareText(ST.report.xray);
          var msg = document.getElementById('px_share_msg');
          if (navigator.clipboard && navigator.clipboard.writeText) {
            navigator.clipboard.writeText(txt).then(function () {
              if (msg) msg.textContent = 'Copied scorecard to clipboard!';
            }).catch(function () { if (msg) msg.textContent = 'Copy blocked by browser.'; });
          } else if (msg) {
            msg.textContent = 'Ready to share via WhatsApp or X.';
          }
          track('share_clicked', { kind: 'portfolio_scorecard', action: 'copy', from: 'xray' });
          return;
        }
        if (k === 'sim-all') {
          ((ST.report.action_plan && ST.report.action_plan.actions) || []).forEach(function (a) {
            if (a.action !== 'HOLD' && a.move) ST.simOn[a.symbol] = true;
          });
          paint(host); return;
        }
        if (k === 'sim-none') { ST.simOn = {}; paint(host); return; }
        if (k === 'stress-reset') { ST.sliders = {}; paint(host); return; }
      }
      var sc = e.target.closest && e.target.closest('[data-px-sc]');
      if (sc && host.contains(sc)) {
        ST.scenarioId = sc.getAttribute('data-px-sc');
        ST.sliders = {};
        paint(host); return;
      }
      var cashBtn = e.target.closest && e.target.closest('[data-px-cash]');
      if (cashBtn && host.contains(cashBtn)) {
        ST.cashIn = Number(cashBtn.getAttribute('data-px-cash')) || 100000;
        paint(host); return;
      }
      var cmode = e.target.closest && e.target.closest('[data-px-cmode]');
      if (cmode && host.contains(cmode)) {
        ST.cashMode = cmode.getAttribute('data-px-cmode') || 'both';
        paint(host); return;
      }
    });

    host.addEventListener('change', function (e) {
      var cb = e.target.closest && e.target.closest('[data-px-sim]');
      if (cb && host.contains(cb)) {
        ST.simOn[cb.getAttribute('data-px-sim')] = !!cb.checked;
        paint(host); return;
      }
      if (e.target && e.target.id === 'px_cash_amt') {
        var v = Number(e.target.value);
        ST.cashIn = isFinite(v) && v >= 0 ? v : 0;
        paint(host); return;
      }
    });

    host.addEventListener('input', function (e) {
      if (e.target && e.target.id === 'px_cash_amt') {
        var cv = Number(e.target.value);
        ST.cashIn = isFinite(cv) && cv >= 0 ? cv : 0;
        var outBox = document.getElementById('px_deploy_out');
        if (outBox && ST.report) outBox.innerHTML = cashRowsHTML(ST.report, ST.cashIn, ST.cashMode);
        return;
      }
      var sl = e.target.closest && e.target.closest('[data-px-sl]');
      if (sl && host.contains(sl)) {
        var sec = sl.getAttribute('data-px-sl');
        ST.sliders[sec] = Number(sl.value) || 0;
        // Update slider value text smoothly without destroying focus, then refresh KPIs
        var row = sl.closest('.px-sl-row');
        var sectors = (ST.report.xray && ST.report.xray.stress && ST.report.xray.stress.sector_weights) || [];
        var sObj = sectors.filter(function (x) { return x.sector === sec; })[0];
        if (row && sObj) {
          var valBox = row.querySelector('.px-sl-val');
          var imp = sObj.value * ST.sliders[sec] / 100;
          if (valBox) {
            valBox.className = 'px-sl-val ' + (ST.sliders[sec] > 0 ? 'up' : ST.sliders[sec] < 0 ? 'dn' : '');
            valBox.innerHTML = '<b>' + signedPct(ST.sliders[sec], 0) + '</b><small>' + signedInr(imp) + '</small>';
          }
        }
        var live = computeCustomStress(ST.report, ST.sliders);
        var kpis = host.querySelectorAll('.px-panel .px-kpi');
        if (kpis.length >= 4) {
          kpis[0].innerHTML = '<span>Custom Shock Impact</span><b class="' + (live.delta >= 0 ? 'up' : 'dn') + '">' + signedInr(live.delta) + '</b><small>' + signedPct(live.pct) + ' portfolio move</small>';
          kpis[1].innerHTML = '<span>Portfolio Value After</span><b>' + inrShort(live.after) + '</b><small>From ' + inrShort(live.total) + ' today</small>';
          kpis[2].innerHTML = '<span>vs Nifty 50</span><b>Custom</b><small>Live sector sliders active</small>';
          var hard = live.rows[0];
          kpis[3].innerHTML = '<span>#1 Risk Driver</span><b>' + esc(hard ? hard.symbol : '—') + '</b><small class="dn">' + (hard ? signedInr(hard.impact) + ' impact' : '') + '</small>';
        }
      }
    });
  }

  function mount(host, report, opts) {
    if (!host) return false;
    var x = report && report.xray;
    if (!x || !x.available) {
      host.hidden = true; host.innerHTML = '';
      return false;
    }
    var newKey = (report.holdings || []).map(function (h) { return h.symbol + ':' + h.qty; }).join(',');
    if (ST.key !== newKey) {
      ST.key = newKey;
      ST.tab = 'plan';
      ST.shareOpen = false;
      ST.sliders = {};
      ST.simOn = {};
      // Default-select urgent Exit & Trim moves in What-If Simulator so opening
      // the tab immediately demonstrates the Before -> After score improvement!
      ((report.action_plan && report.action_plan.actions) || []).forEach(function (a) {
        if ((a.action === 'EXIT' || a.action === 'TRIM') && a.move) ST.simOn[a.symbol] = true;
      });
    }
    ST.report = report;
    ST.opts = opts || {};
    wire(host);
    paint(host);
    return true;
  }

  function destroy(host) {
    ST.report = null; ST.key = ''; ST.tab = 'plan'; ST.shareOpen = false;
    if (host) { host.innerHTML = ''; host.hidden = true; }
  }

  root.PortfolioXRay = { mount: mount, destroy: destroy, computeWhatIf: computeWhatIf, computeCashPlan: computeCashPlan };
  if (typeof module !== 'undefined') module.exports = root.PortfolioXRay;
})(typeof window !== 'undefined' ? window : globalThis);
