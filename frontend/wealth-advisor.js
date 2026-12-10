/* ═══════════════════════════════════════════════════════════════════════════
   Altaha Wealth Desk — Advisor Intelligence UI (wealth-advisor.js)
   Plugs into wealth.js via window.AltahaWealthAdvisor(KIT).

   Features:
   1. Morning Advisor Command Center strip right on Overview (#overview)
   2. Flagship "Action Desk" tab (#action) with 4 live sub-modes:
        · Stock & MF Decisions (5-bucket Action Radar + Conviction Gauges)
        · India 365-Day LTCG Tax Clock & Regular→Direct MF Commission Leaks
        · Portfolio Stress Test Lab (4 Crash/Rally presets + custom sector shocks)
        · Client-Winning Portfolio MRI Audit (A+ to D report card + White-Label PDF)
   3. Interactive Stock & MF Deep-Dive Dossier Modal + AI Research Memo Copilot
   4. 1-Click "Auto-Build Model from My Book" + Starter Templates on Rebalance
   ═══════════════════════════════════════════════════════════════════════════ */
(function () {
  'use strict';

  window.AltahaWealthAdvisor = function (K) {
    var S = K.S, esc = K.esc, num = K.num, finite = K.finite, inr = K.inr, px = K.px, signed = K.signed,
        short = K.short, pct = K.pct, qty = K.qty, tone = K.tone, day = K.day, initials = K.initials,
        logo = K.logo, plural = K.plural, toast = K.toast, ic = K.ic, api = K.api, go = K.go,
        clients = K.clients, clientById = K.clientById, pv = K.pv, modal = K.modal,
        closeModal = K.closeModal, waLink = K.waLink, waNumber = K.waNumber, safeUrl = K.safeUrl, API = K.API;

    var AD = {
      radar: null, radarAt: 0, radarBusy: false, radarErr: '',
      tab: 'radar',          // radar | tax | stress | mri
      filter: 'ALL',         // ALL | EXIT_REVIEW | SWITCH_DIRECT | TRIM_BOOK | TAX_WAIT | ADD_CONVICTION | CORE_HOLD
      asset: 'all',          // all | equity | mf
      stressPreset: 'crash_20',
      stressCustom: {},
      stressData: null, stressBusy: false,
      mriCid: 0, mriData: null, mriBusy: false,
      pitchMode: 'prospect',  // prospect | client
      tdData: null, tdBusy: false, tdErr: '', tdName: '', tdRisk: 'moderate'
    };

    var VERDICT_FILTERS = [
      ['ALL', 'All Holdings'],
      ['EXIT_REVIEW', 'Exit / Review'],
      ['SWITCH_DIRECT', 'Switch Direct MF'],
      ['TRIM_BOOK', 'Trim / Profit'],
      ['TAX_WAIT', 'Hold for LTCG'],
      ['ADD_CONVICTION', 'Accumulate'],
      ['CORE_HOLD', 'Core Hold']
    ];

    /* ── Loaders ────────────────────────────────────────────────────────── */
    function fetchRadar(force) {
      if (S.mode !== 'desk' && S.mode !== 'demo') return;
      if (AD.radarBusy) return;
      if (!force && AD.radar && (Date.now() - AD.radarAt) < 120000) return;
      AD.radarBusy = true; AD.radarErr = '';
      var job = S.mode === 'demo'
        ? fetch(API + '/wealth/demo/radar').then(function (r) { if (!r.ok) throw new Error('Radar unavailable (' + r.status + ')'); return r.json(); })
        : api('/wealth/advisor/radar');
      job.then(function (d) {
        AD.radar = d; AD.radarAt = Date.now(); AD.radarBusy = false; AD.radarErr = '';
        paintRadarSlots();
      }, function (e) {
        AD.radarBusy = false; AD.radarErr = (e && e.message) || 'Could not load Advisor Radar.';
        paintRadarSlots();
      });
    }

    function paintRadarSlots() {
      var cmd = document.querySelector('[data-adv-cmd]');
      if (cmd) cmd.innerHTML = overviewStripBody();
      var desk = document.querySelector('[data-adv-desk]');
      if (desk) desk.innerHTML = actionDeskBody();
      // Update Action Desk badge count in top tab bar if present
      var badge = document.querySelector('.wd-tab[data-go="action"] .wd-badge');
      var cnt = AD.radar && AD.radar.summary ? AD.radar.summary.action_needed : 0;
      if (badge) { badge.textContent = cnt; badge.hidden = !cnt; }
    }

    function runStress(presetId, customShocks) {
      AD.stressPreset = presetId || AD.stressPreset || 'crash_20';
      if (customShocks !== undefined) AD.stressCustom = customShocks;
      AD.stressBusy = true;
      paintRadarSlots();
      var body = { preset: AD.stressPreset, custom_shocks: AD.stressCustom };
      var job = S.mode === 'demo'
        ? fetch(API + '/wealth/demo/stress', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }).then(function (r) { return r.json(); })
        : api('/wealth/advisor/stress', { method: 'POST', body: body });
      job.then(function (d) {
        AD.stressData = d; AD.stressBusy = false;
        paintRadarSlots();
      }).catch(function (e) {
        AD.stressBusy = false;
        toast((e && e.message) || 'Stress test failed.', true);
        paintRadarSlots();
      });
    }

    function loadMri(cid, openAsModal) {
      if (!cid) {
        var live = clients().filter(function (c) { return c.status !== 'closed'; });
        if (!live.length) return;
        cid = live[0].id;
      }
      AD.mriCid = cid;
      AD.mriBusy = true;
      if (openAsModal) {
        modal({ title: 'Portfolio MRI Diagnostic', wide: true, cancel: 'Close', noFocus: true,
                body: '<div class="wd-skel"><i style="height:260px"></i></div>' });
      } else {
        paintRadarSlots();
      }
      var job = S.mode === 'demo'
        ? fetch(API + '/wealth/demo/mri/' + encodeURIComponent(cid)).then(function (r) { if (!r.ok) throw new Error('Could not build MRI.'); return r.json(); })
        : api('/wealth/advisor/mri/' + encodeURIComponent(cid));
      job.then(function (d) {
        AD.mriData = d; AD.mriBusy = false;
        if (openAsModal) showMriModal(d);
        else paintRadarSlots();
      }).catch(function (e) {
        AD.mriBusy = false;
        if (openAsModal) closeModal();
        toast((e && e.message) || 'Could not run Portfolio MRI.', true);
        paintRadarSlots();
      });
    }

    /* ── Helper badges ──────────────────────────────────────────────────── */
    function verdictPill(d) {
      return '<span class="wda-vpill t-' + esc(d.tone) + '">' + esc(d.verdict_label) + '</span>';
    }

    function gaugeHTML(score, toneCls) {
      var s = Math.max(0, Math.min(100, Math.round(num(score))));
      var cls = toneCls || (s >= 72 ? 'gain' : s >= 48 ? 'warning' : 'loss');
      return '<div class="wda-gauge t-' + esc(cls) + '" title="Advisor Conviction Score: ' + s + '/100">' +
        '<b>' + s + '</b><small>/100</small></div>';
    }

    function metricPills(d) {
      var pills = [];
      if (d.asset_class === 'mf') {
        /* "Unknown": AMFI gave no name for the fund, so it is neither praised as Direct nor flagged as Regular. */
        pills.push(d.plan_type === 'Unknown' ? '<span class="wda-mpill">Plan not known</span>'
          : '<span class="wda-mpill ' + (d.plan_type === 'Regular' ? 'warn' : 'ok') + '">' + esc(d.plan_type || 'Direct') + ' Plan</span>');
        if (d.annual_commission_drag > 200) pills.push('<span class="wda-mpill bad">Drag ' + esc(short(d.annual_commission_drag)) + '/yr</span>');
        if (d.sector) pills.push('<span class="wda-mpill">' + esc(d.sector) + '</span>');
      } else {
        if (d.altaha_score != null) pills.push('<span class="wda-mpill ' + (d.altaha_score >= 68 ? 'ok' : d.altaha_score < 42 ? 'bad' : '') + '">Altaha Score ' + Math.round(d.altaha_score) + '</span>');
        if (d.forensic && window.AltahaForensic) pills.push(window.AltahaForensic.pill(d.forensic, { hideUnrated: true }));
        if (d.price_action && window.AltahaTiming) pills.push(window.AltahaTiming.pill(d.price_action, { compact: true }));
        var f = d.fundamentals || {};
        if (f.revenue_yoy_pct != null) pills.push('<span class="wda-mpill ' + (f.revenue_yoy_pct >= 10 ? 'ok' : f.revenue_yoy_pct < 0 ? 'bad' : '') + '">Rev ' + (f.revenue_yoy_pct > 0 ? '+' : '') + f.revenue_yoy_pct.toFixed(0) + '% YoY</span>');
        if (f.pat_yoy_pct != null) pills.push('<span class="wda-mpill ' + (f.pat_yoy_pct >= 12 ? 'ok' : f.pat_yoy_pct < 0 ? 'bad' : '') + '">PAT ' + (f.pat_yoy_pct > 0 ? '+' : '') + f.pat_yoy_pct.toFixed(0) + '% YoY</span>');
        if (f.opm_pct != null) pills.push('<span class="wda-mpill">OPM ' + f.opm_pct.toFixed(0) + '%</span>');
        if (f.debt_equity_x != null) pills.push('<span class="wda-mpill">D/E ' + f.debt_equity_x.toFixed(1) + 'x</span>');
        var mo = d.mf_ownership || {};
        if (mo.schemes) pills.push('<span class="wda-mpill ok">' + mo.schemes + ' MFs hold it</span>');
      }
      if (d.tax_clocks && d.tax_clocks.length) {
        pills.push('<span class="wda-mpill info">LTCG in ' + d.tax_clocks[0].days_left + 'd · save ' + esc(short(d.tax_clocks[0].tax_saved)) + '</span>');
      }
      return pills.length ? '<div class="wda-mpills">' + pills.slice(0, 5).join('') + '</div>' : '';
    }

    function dossierCardHTML(d, compact) {
      var who = (d.holders || []).slice(0, 4).map(function (h) {
        return '<span class="wd-av sm c-' + esc(h.color) + '" title="' + esc(h.name + ' · ' + short(h.value)) + '">' + esc(initials(h.name)) + '</span>';
      }).join('');
      var title = d.asset_class === 'mf' ? esc(d.name) : esc(d.symbol) + (d.name && d.name !== d.symbol ? ' <small class="wd-muted">' + esc(d.name) + '</small>' : '');
      return '<article class="wda-card t-' + esc(d.tone) + '">' +
        '<div class="wda-card-top">' +
          '<div class="wda-card-id">' + logo(d.symbol, 'sm') + '<div style="min-width:0"><h4>' + title + '</h4>' +
            '<div class="wda-card-meta">' + verdictPill(d) +
              '<span class="pv">' + esc(short(d.total_value)) + '</span>' +
              '<span class="' + tone(d.pnl_pct) + '">' + esc(pct(d.pnl_pct, 1)) + '</span>' +
              (d.ltp ? '<span class="wd-muted">LTP ' + esc(px(d.ltp)) + '</span>' : '') +
            '</div></div></div>' +
          gaugeHTML(d.conviction, d.tone === 'neutral' ? 'gain' : d.tone) +
        '</div>' +
        '<p class="wda-headline">' + esc(d.action_headline) + '</p>' +
        metricPills(d) +
        (!compact && d.reasons && d.reasons.length
          ? '<ul class="wda-reasons">' + d.reasons.slice(0, 3).map(function (r) { return '<li>' + esc(r) + '</li>'; }).join('') + '</ul>' : '') +
        '<div class="wda-card-foot">' +
          '<span class="wda-who"><span class="wd-stack">' + who + '</span><span>' + plural((d.holders || []).length, 'client') +
            (d.eligible_non_holders && d.eligible_non_holders.length && d.verdict === 'ADD_CONVICTION'
              ? ' · <b>+' + d.eligible_non_holders.length + ' ready to add</b>' : '') + '</span></span>' +
          '<div class="wda-acts">' +
            '<button type="button" class="wd-btn sm primary" data-act="adv-dossier" data-sym="' + esc(d.symbol) + '">Dossier &amp; Action</button>' +
            (d.asset_class === 'equity'
              ? '<button type="button" class="wd-btn sm" data-act="adv-rationale" data-sym="' + esc(d.symbol) + '" data-side="' + (d.verdict === 'EXIT_REVIEW' || d.verdict === 'TRIM_BOOK' ? 'sell' : 'buy') + '">' + ic('shield') + 'SEBI Rationale</button>'
              : '') +
            (d.asset_class === 'equity' ? '<button type="button" class="wd-btn sm" data-act="adv-call" data-sym="' + esc(d.symbol) + '" data-side="' + (d.verdict === 'EXIT_REVIEW' || d.verdict === 'TRIM_BOOK' ? 'sell' : 'buy') + '">' + (d.verdict === 'EXIT_REVIEW' || d.verdict === 'TRIM_BOOK' ? 'Draft Sell' : 'Draft Call') + '</button>' : '') +
          '</div>' +
        '</div>' +
      '</article>';
    }

    /* ── 1 · Morning Command Center Strip on Overview (#overview) ───────── */
    function overviewStrip() {
      if (!clients().length) return '';
      return '<section class="wda-cmd wd-rise" data-adv-cmd>' + overviewStripBody() + '</section>';
    }

    function overviewStripBody() {
      if (!AD.radar) {
        if (AD.radarErr) return '<p class="wd-muted" style="margin:0">' + esc(AD.radarErr) + '</p>';
        return '<div class="wda-cmd-head"><div><p class="wd-kick">Advisor Decision Engine</p><h3>Scanning every stock &amp; mutual fund across your book…</h3></div></div>';
      }
      var sm = AD.radar.summary || {}, cnt = sm.counts || {}, pri = AD.radar.priority || [];
      if (!sm.total_securities) {
        return '<div class="wda-cmd-head"><div><p class="wd-kick">Advisor Decision Engine</p><h3>Add holdings to unlock live Stock &amp; MF Action Signals</h3>' +
          '<p class="wd-muted" style="margin:4px 0 0">Altaha scores every stock &amp; mutual fund, tracks India 365-day LTCG tax clocks, catches Regular MF commission leaks, and runs market crash stress tests.</p></div>' +
          '<button type="button" class="wd-btn primary sm" data-go="action">Open Action Desk ›</button></div>';
      }
      return '<div class="wda-cmd-head">' +
          '<div><p class="wd-kick">Morning Advisor Command Center · Stocks &amp; Mutual Funds</p>' +
            '<h3>What needs your decision today</h3></div>' +
          '<div class="wda-cmd-pills">' +
            (cnt.EXIT_REVIEW ? '<button type="button" class="wda-pill t-loss" data-act="adv-jump" data-v="EXIT_REVIEW"><b>' + cnt.EXIT_REVIEW + '</b> Exit / Review</button>' : '') +
            (cnt.SWITCH_DIRECT ? '<button type="button" class="wda-pill t-warning" data-act="adv-jump" data-v="SWITCH_DIRECT"><b>' + cnt.SWITCH_DIRECT + '</b> Regular MF Leaks</button>' : '') +
            (cnt.TRIM_BOOK ? '<button type="button" class="wda-pill t-warning" data-act="adv-jump" data-v="TRIM_BOOK"><b>' + cnt.TRIM_BOOK + '</b> Trim / Profit</button>' : '') +
            (cnt.TAX_WAIT ? '<button type="button" class="wda-pill t-info" data-act="adv-jump" data-v="TAX_WAIT"><b>' + cnt.TAX_WAIT + '</b> LTCG Clocks</button>' : '') +
            (cnt.ADD_CONVICTION ? '<button type="button" class="wda-pill t-gain" data-act="adv-jump" data-v="ADD_CONVICTION"><b>' + cnt.ADD_CONVICTION + '</b> Conviction Adds</button>' : '') +
            (sm.total_savings_spotted > 500 ? '<button type="button" class="wda-pill t-gain" data-act="adv-tab-go" data-v="tax"><b>' + esc(short(sm.total_savings_spotted)) + '</b> tax &amp; fee savings</button>' : '') +
          '</div>' +
        '</div>' +
        '<div class="wda-grid">' + pri.slice(0, 4).map(function (d) { return dossierCardHTML(d, true); }).join('') + '</div>' +
        '<div class="wda-launch">' +
          '<button type="button" class="wd-btn primary sm" data-go="action">' + ic('target') + 'Open Full Action Desk (' + sm.total_securities + ' holdings)</button>' +
          '<button type="button" class="wd-btn sm" data-act="adv-tab-go" data-v="timing">' + ic('pulse') + 'Chart Entry &amp; Exit Levels' +
            (sm.chart_signals && (sm.chart_signals.exit_warnings + sm.chart_signals.buy_zones) > 0
              ? ' (' + (sm.chart_signals.exit_warnings + sm.chart_signals.buy_zones) + ')' : '') + '</button>' +
          '<button type="button" class="wd-btn sm" data-act="adv-tab-go" data-v="tax">' + ic('clock') + 'LTCG Tax Clock &amp; MF Leaks</button>' +
          '<button type="button" class="wd-btn sm" data-act="adv-tab-go" data-v="stress">' + ic('pulse') + 'Market Crash Stress Lab</button>' +
          '<button type="button" class="wd-btn sm" data-act="adv-tab-go" data-v="mri">' + ic('shield') + 'White-Label Pitch PDF</button>' +
          '<button type="button" class="wd-btn sm" data-go="models">' + ic('swap') + '1-Click Rebalancer</button>' +
        '</div>';
    }

    /* ── 2 · Flagship "Action Desk" Tab (#action) ───────────────────────── */
    function actionDeskView() {
      fetchRadar(false);
      return '<div class="wd-sec" style="margin-top:4px"><div>' +
          '<h2>Advisor Action Desk</h2>' +
          '<p>Live decision support across every stock &amp; mutual fund your clients own — powered by Altaha Scores, NSE XBRL results, MF ownership, LTCG Tax Clocks &amp; Crash Stress Tests.</p>' +
        '</div>' +
        '<button type="button" class="wd-btn" data-act="adv-refresh">' + ic('spark') + 'Refresh signals</button></div>' +
        '<div data-adv-desk>' + actionDeskBody() + '</div>';
    }

    function actionDeskBody() {
      if (!AD.radar) {
        return AD.radarErr
          ? '<div class="wd-empty"><h3>Action Desk did not load</h3><p>' + esc(AD.radarErr) + '</p><button type="button" class="wd-btn primary" data-act="adv-refresh">Try again</button></div>'
          : '<div class="wd-skel"><i style="height:140px"></i><i style="height:260px"></i></div>';
      }
      var r = AD.radar, sm = r.summary || {}, cs = sm.chart_signals || {};
      var chartN = (cs.exit_warnings || 0) + (cs.buy_zones || 0);
      var subTabs = [
        ['radar', 'Stock & MF Decisions (' + (sm.total_securities || 0) + ')'],
        ['timing', 'Chart Timing' + (chartN ? ' (' + chartN + ')' : '')],
        ['tax', 'LTCG Tax Clock & MF Leaks (' + ((r.tax_clocks || []).length + (r.mf_leaks || []).length) + ')'],
        ['stress', 'Market Stress Lab'],
        ['mri', 'White-Label Pitch PDF']
      ];
      var nav = '<div class="wd-tools"><div class="wd-seg" role="tablist">' + subTabs.map(function (t) {
        return '<button type="button" data-act="adv-sub" data-v="' + t[0] + '" class="' + (AD.tab === t[0] ? 'on' : '') + '" aria-pressed="' + (AD.tab === t[0]) + '">' + t[1] + '</button>';
      }).join('') + '</div></div>';

      var inner = '';
      if (AD.tab === 'timing') inner = timingPane(r);
      else if (AD.tab === 'tax') inner = taxAndLeaksPane(r);
      else if (AD.tab === 'stress') inner = stressPane(r);
      else if (AD.tab === 'mri') inner = mriPane();
      else inner = radarPane(r);
      return nav + inner + '<p class="wd-note">' + esc(r.note || '') + '</p>';
    }

    /* ── Sub-Tab A2: Advisor Client-Book Chart Entry & Exit Desk ─────────── */
    function timingPane(r) {
      var eqs = (r.dossiers || []).filter(function (d) { return d.asset_class === 'equity'; });
      var T = window.AltahaTiming;
      if (!eqs.length) {
        return '<div class="wd-empty"><h3>No equity holdings on your book yet</h3><p>Add client stocks to see live Support, Resistance, 1-ATR Stop-Losses, and Candlestick Entry/Exit signals.</p></div>';
      }
      var exits = eqs.filter(function (d) { return d.price_action && d.price_action.state === 'exit_warn'; });
      var buys = eqs.filter(function (d) { var s = d.price_action && d.price_action.state; return s === 'enter_now' || s === 'watch_trigger' || s === 'near_support'; });
      var nearRes = eqs.filter(function (d) { return d.price_action && d.price_action.state === 'near_resistance'; });
      var charted = eqs.filter(function (d) { return d.price_action && d.price_action.available; }).length;

      function advisorTicket(d, mode) {
        if (!T || !d.price_action) return '';
        var hdr = d.symbol + ' · ' + short(d.total_value) + ' across ' + plural((d.holders || []).length, 'client') +
          (mode === 'buy' && (d.eligible_non_holders || []).length ? (' · ' + d.eligible_non_holders.length + ' clients with idle cash') : '');
        var side = mode === 'exit' ? 'sell' : 'buy';
        return '<div class="wd-panel" style="margin-bottom:14px">' +
          T.ticket(d.price_action, { heading: hdr, sizer: mode !== 'exit' }) +
          '<div class="wd-acts" style="margin-top:8px">' +
            '<button type="button" class="wd-btn sm primary" data-act="adv-call" data-sym="' + esc(d.symbol) + '" data-side="' + side + '">' + ic('call') + (mode === 'exit' ? 'Draft Sell Call (Auto-Filled)' : 'Draft Buy Call (Auto-Filled)') + '</button>' +
            '<button type="button" class="wd-btn sm" data-act="adv-rationale" data-sym="' + esc(d.symbol) + '" data-side="' + side + '">' + ic('shield') + 'SEBI Rationale PDF</button>' +
            '<button type="button" class="wd-btn sm" data-act="adv-dossier" data-sym="' + esc(d.symbol) + '">Open Full Dossier</button>' +
            '<a class="wd-btn sm wa" href="' + esc(waLink('', d.whatsapp || '')) + '" target="_blank" rel="noopener noreferrer">' + ic('wa') + 'WhatsApp Client Note</a>' +
          '</div></div>';
      }

      var rows = eqs.map(function (d) {
        var tm = d.price_action;
        var pill = tm && T ? T.pill(tm, { compact: true }) : '<span class="wd-muted">Chart syncing</span>';
        var sup = tm && tm.support ? (px(tm.support[0]) + '–' + px(tm.support[1])) : '—';
        var res = tm && tm.resistance ? (px(tm.resistance[0]) + '–' + px(tm.resistance[1])) : 'Open highs';
        var stp = tm && finite(tm.stop) ? px(tm.stop) : '—';
        var tgt = tm && finite(tm.target) ? px(tm.target) : (tm && tm.available ? 'Trail 20DMA' : '—');
        return '<tr><td><b>' + esc(d.symbol) + '</b><small>' + esc(short(d.total_value)) + ' · ' + plural((d.holders || []).length, 'client') + '</small></td>' +
          '<td>' + pill + '</td>' +
          '<td>' + esc(sup) + '</td><td>' + esc(res) + '</td>' +
          '<td class="dn"><b>' + esc(stp) + '</b>' + (tm && finite(tm.risk_pct) ? '<small>−' + Number(tm.risk_pct).toFixed(1) + '%</small>' : '') + '</td>' +
          '<td class="up">' + esc(tgt) + '</td>' +
          '<td><button type="button" class="wd-btn sm" data-act="adv-dossier" data-sym="' + esc(d.symbol) + '">Chart &amp; Dossier</button></td></tr>';
      }).join('');

      return '<div class="wd-kpis" style="margin-bottom:16px">' +
          K.kpi('Bearish / Exit alerts', exits.length, 'Client holdings rejecting resistance / downtrend', 'alert', 'c-rose', 1) +
          K.kpi('Active buy / add zones', buys.length, 'Pullback support or breakout setups', 'target', 'c-green', 2) +
          K.kpi('Near resistance', nearRes.length, 'Within ~2% of overhead supply', 'pulse', 'c-gold', 3) +
          K.kpi('Stocks charted', charted + ' / ' + eqs.length, 'Live support, resistance & 1-ATR stops', 'shield', 'c-blue', 4) +
        '</div>' +
        (exits.length ? '<h3 style="margin:0 0 10px">Bearish Warnings Across Client Book</h3>' + exits.slice(0, 4).map(function (d) { return advisorTicket(d, 'exit'); }).join('') : '') +
        (buys.length ? '<h3 style="margin:12px 0 10px">Actionable Buy / Roll-Out Zones</h3>' + buys.slice(0, 4).map(function (d) { return advisorTicket(d, 'buy'); }).join('') : '') +
        '<div class="wd-panel"><h3>All Client Equity Chart Levels <small>Support, Resistance, 1-ATR Protective Stop &amp; Target</small></h3>' +
          '<div class="wd-table-wrap"><table class="wd-table"><thead><tr><th>Stock</th><th>Chart Timing</th><th>Support</th><th>Resistance</th><th>1-ATR Stop</th><th>Target</th><th>Action</th></tr></thead><tbody>' + rows + '</tbody></table></div></div>';
    }

    function radarPane(r) {
      var sm = r.summary || {}, cnt = sm.counts || {}, list = r.dossiers || [];
      if (!list.length) {
        return '<div class="wd-empty"><h3>No holdings to analyze yet</h3><p>Add stocks, mutual funds, or upload a client’s CAS PDF to see live advisor signals here.</p></div>';
      }
      var filtered = list.filter(function (d) {
        if (AD.filter !== 'ALL' && d.verdict !== AD.filter) return false;
        if (AD.asset !== 'all' && d.asset_class !== AD.asset) return false;
        return true;
      });
      var filters = '<div class="wda-filters">' + VERDICT_FILTERS.map(function (f) {
        var c = f[0] === 'ALL' ? list.length : (cnt[f[0]] || 0);
        return '<button type="button" class="wda-fbtn' + (AD.filter === f[0] ? ' on' : '') + '" data-act="adv-filter" data-v="' + f[0] + '">' +
          esc(f[1]) + ' <b>' + c + '</b></button>';
      }).join('') +
        '<div class="wd-seg" style="margin-left:auto">' +
          [['all', 'All'], ['equity', 'Stocks (' + sm.equities + ')'], ['mf', 'MFs (' + sm.mfs + ')']].map(function (a) {
            return '<button type="button" data-act="adv-asset" data-v="' + a[0] + '" class="' + (AD.asset === a[0] ? 'on' : '') + '">' + a[1] + '</button>';
          }).join('') +
        '</div></div>';

      return '<div class="wd-kpis" style="margin-bottom:16px">' +
          K.kpi('Action needed', sm.action_needed || 0, 'Exit, Trim, Direct MF switch or LTCG wait', 'alert', 'c-rose', 1) +
          K.kpi('Conviction leaders', cnt.ADD_CONVICTION || 0, 'High-score winners to accumulate / roll out', 'target', 'c-green', 2) +
          K.kpi('Tax & fee savings', pv(esc(short(sm.total_savings_spotted || 0))), 'LTCG clock + harvest + Regular MF drag', 'coins', 'c-gold', 3) +
          K.kpi('Book covered', sm.total_securities || 0, sm.equities + ' stocks · ' + sm.mfs + ' AMFI MFs', 'pulse', 'c-blue', 4) +
        '</div>' +
        filters +
        (filtered.length
          ? '<div class="wda-grid">' + filtered.map(function (d) { return dossierCardHTML(d, false); }).join('') + '</div>'
          : '<div class="wd-empty"><p style="margin:0">No holdings in this bucket right now — your book is clean here!</p></div>');
    }

    /* ── Sub-Tab B: India 365-Day LTCG Tax Clock & Regular MF Leaks ─────── */
    function taxAndLeaksPane(r) {
      var clocks = r.tax_clocks || [], leaks = r.mf_leaks || [], sm = r.summary || {};
      var clockHtml = clocks.length
        ? '<div class="wd-table-wrap"><table class="wd-table"><thead><tr><th>Client</th><th>Holding</th><th>Bought On</th><th>Turns LTCG On</th><th>Days Left</th><th>Unrealised Gain</th><th>Tax Saved by Waiting</th></tr></thead><tbody>' +
          clocks.map(function (c) {
            return '<tr><td><button type="button" class="wd-link" data-go="client/' + c.client_id + '"><b class="pv">' + esc(c.client_name) + '</b></button></td>' +
              '<td><b>' + esc(c.asset_class === 'mf' ? c.name : c.symbol) + '</b><small>' + esc(qty(c.qty)) + (c.asset_class === 'mf' ? ' units' : ' sh') + '</small></td>' +
              '<td>' + esc(day(c.buy_date)) + '</td>' +
              '<td><b>' + esc(day(c.unlock_date)) + '</b></td>' +
              '<td><span class="wda-vpill t-info">' + c.days_left + ' days</span></td>' +
              '<td class="up pv">' + esc(inr(c.gain, 0)) + '</td>' +
              '<td class="up pv"><b>' + esc(inr(c.tax_saved, 0)) + '</b><small>20% → 12.5%</small></td></tr>';
          }).join('') + '</tbody></table></div>'
        : '<p class="wd-muted" style="margin:0">No profitable lots are within 60 days of crossing the 1-year LTCG mark right now. As lots approach day 305–364, they automatically appear here so you never accidentally trigger 20% STCG.</p>';

      var leakHtml = leaks.length
        ? '<div class="wd-table-wrap"><table class="wd-table"><thead><tr><th>Regular Plan Held</th><th>Direct Counterpart (AMFI)</th><th>Value</th><th>Annual Leak</th><th>10-Yr Compounded Loss</th><th>Clients</th></tr></thead><tbody>' +
          leaks.map(function (l) {
            return '<tr><td><b>' + esc(l.name) + '</b><small>' + esc(l.amc) + ' · ~' + l.drag_pct + '%/yr commission</small></td>' +
              '<td>' + (l.direct_name ? '<b>' + esc(l.direct_name) + '</b><small>' + esc(l.direct_symbol) + '</small>' : '<span class="wd-muted">Search Direct plan in AMFI picker</span>') + '</td>' +
              '<td class="pv">' + esc(inr(l.total_value, 0)) + '</td>' +
              '<td class="dn pv"><b>' + esc(inr(l.annual_saving, 0)) + '/yr</b></td>' +
              '<td class="dn pv"><b>' + esc(inr(l.ten_year_saving, 0)) + '</b></td>' +
              '<td>' + esc((l.clients || []).map(function (x) { return x.name; }).join(', ')) + '</td></tr>';
          }).join('') + '</tbody></table></div>'
        : '<div class="wd-allclear">' + ic('check') + '<span><b>Zero Regular-Plan Mutual Fund commission leakage!</b> Every mutual fund currently on this desk is on a low-cost Direct Plan. Import any prospect’s CAS PDF to instantly expose hidden Regular-plan leaks.</span></div>';

      return '<div class="wd-panel" style="margin-bottom:16px">' +
          '<h3>⏳ India 365-Day LTCG Tax Clock <small>Save 7.5% tax (20% STCG → 12.5% LTCG) · ' + esc(inr(sm.ltcg_tax_saving || 0, 0)) + ' spotted</small></h3>' +
          clockHtml + '</div>' +
        '<div class="wd-panel">' +
          '<h3>💸 Regular vs Direct Mutual Fund Leakage Detector <small>' + (leaks.length ? esc(inr(sm.mf_annual_saving || 0, 0)) + '/yr · ' + esc(inr(sm.mf_ten_year_saving || 0, 0)) + ' over 10 yrs' : 'All funds clean') + '</small></h3>' +
          leakHtml + '</div>';
    }

    /* ── Sub-Tab C: Portfolio Stress Test Lab ───────────────────────────── */
    function stressPane(r) {
      if (!AD.stressData && !AD.stressBusy) { runStress(AD.stressPreset, {}); }
      var presets = r.stress_presets || [];
      var cards = '<div class="wda-presets">' + presets.map(function (p) {
        var on = AD.stressPreset === p.id;
        return '<button type="button" class="wda-preset' + (on ? ' on' : '') + '" data-act="adv-stress" data-v="' + esc(p.id) + '">' +
          '<b>' + esc(p.name) + '</b><small>' + esc(p.subtitle) + '</small></button>';
      }).join('') + '</div>';

      if (AD.stressBusy || !AD.stressData) {
        return cards + '<div class="wd-skel"><i style="height:220px"></i></div>';
      }
      var d = AD.stressData, sm = d.summary || {}, secs = d.sectors || [];
      var sliders = secs.length
        ? '<div class="wd-panel" style="margin-bottom:16px"><h3>Fine-tune custom sector shock <small>drag any sector −30% to +30%</small></h3>' +
          '<div class="wda-shock-grid">' + secs.slice(0, 6).map(function (sec) {
            var v = (d.scenario && d.scenario.overrides && d.scenario.overrides[sec] != null) ? d.scenario.overrides[sec] : (AD.stressCustom[sec] || 0);
            return '<label class="wdp-sl"><span>' + esc(sec) + ' <b data-sh-v="' + esc(sec) + '">' + (v > 0 ? '+' : '') + v + '%</b></span>' +
              '<input type="range" min="-30" max="30" step="2" value="' + v + '" data-adv-shock="' + esc(sec) + '"></label>';
          }).join('') + '</div>' +
          '<div class="wd-acts" style="margin-top:12px"><button type="button" class="wd-btn primary sm" data-act="adv-stress-apply">Apply custom shock</button>' +
            '<button type="button" class="wd-btn sm ghost" data-act="adv-stress-reset">Reset to preset</button></div></div>' : '';

      var rows = (d.clients || []).map(function (c) {
        var drv = c.biggest_driver;
        return '<tr><td><button type="button" class="wd-link" data-go="client/' + c.client_id + '"><b class="pv">' + esc(c.name) + '</b></button><small>' + esc(c.risk) + ' · Cash ' + c.cash_buffer_pct + '%</small></td>' +
          '<td class="pv">' + esc(short(c.before)) + '</td>' +
          '<td class="pv"><b>' + esc(short(c.after)) + '</b></td>' +
          '<td class="' + tone(c.delta) + ' pv"><b>' + esc(signed(c.delta, 0)) + '</b><small>' + esc(pct(c.delta_pct, 1)) + '</small></td>' +
          '<td class="' + tone(c.fee_delta) + ' pv">' + esc(signed(c.fee_delta, 0)) + (c.drops_below_hwm ? '<small class="dn">Breaches HWM</small>' : '') + '</td>' +
          '<td>' + (drv ? '<b>' + esc(drv.symbol) + '</b><small class="' + tone(drv.delta) + '">' + esc(signed(drv.delta, 0)) + ' (' + (drv.shock_pct > 0 ? '+' : '') + drv.shock_pct + '%)</small>' : '—') + '</td></tr>';
      }).join('');

      return cards +
        '<div class="wd-kpis" style="margin:16px 0">' +
          K.kpi('Stressed book value', pv(esc(short(sm.after_aum))), 'From ' + esc(short(sm.before_aum)), 'pulse', 'c-blue', 1) +
          K.kpi('Book impact', '<span class="' + tone(sm.delta_aum) + ' pv">' + esc(signed(sm.delta_aum, 0)) + '</span>', esc(pct(sm.delta_pct, 1)) + ' move', 'down', 'c-rose', 2) +
          K.kpi('Your fee at risk', '<span class="' + tone(sm.fee_at_risk) + ' pv">' + esc(signed(sm.fee_at_risk, 0)) + '</span>', 'Accrued ' + esc(short(sm.before_fee)) + ' → ' + esc(short(sm.after_fee)), 'coins', 'c-gold', 3) +
          K.kpi('HWM breaches', sm.hwm_breaches + ' of ' + sm.clients, 'Clients dropping below profit mark', 'alert', 'c-violet', 4) +
        '</div>' +
        sliders +
        '<div class="wd-panel"><h3>Client vulnerability ranking <small>most impacted first</small></h3>' +
          '<div class="wd-table-wrap"><table class="wd-table"><thead><tr><th>Client</th><th>Now</th><th>After Shock</th><th>Impact</th><th>Your Fee Delta</th><th>#1 Risk Driver</th></tr></thead><tbody>' + rows + '</tbody></table></div></div>';
    }

    /* ── Sub-Tab D: Client-Winning Portfolio MRI Audit ──────────────────── */
    function mriReportHTML(m) {
      var sv = m.savings || {}, d = m.desk || {}, br = d.branding || {};
      var logoImg = safeUrl(br.logo_url) ? '<img class="wdp-inv-logo" src="' + esc(safeUrl(br.logo_url)) + '" alt="">' : '';
      var gradeCls = m.score >= 80 ? 'gain' : m.score >= 60 ? 'warning' : 'loss';
      return '<div class="wda-mri">' +
        '<div class="wda-mri-top">' +
          '<div class="wdp-inv-brand">' + logoImg + '<div>' +
            '<small class="wd-kick">' + esc(d.firm || 'Wealth Desk') + (d.reg_short ? ' · ' + esc(d.reg_short) + ' ' + esc(d.registration || '') : '') + ' · Portfolio MRI Diagnostic</small>' +
            '<h3 style="margin:4px 0 2px">' + esc(m.name) + '</h3>' +
            '<p style="margin:0">' + esc(m.risk.toUpperCase()) + ' profile · Value <b class="pv">' + esc(inr(m.value, 0)) + '</b> · Return ' + esc(pct(m.profit_pct, 1)) + (m.xirr != null ? ' · XIRR ' + esc(pct(m.xirr, 1)) : '') + '</p>' +
          '</div></div>' +
          '<div class="wda-grade t-' + gradeCls + '"><b>' + esc(m.grade) + '</b><small>' + m.score + '/100 Health</small></div>' +
        '</div>' +
        '<div class="wda-mri-unlock">' +
          '<div><small>Immediate Year-1 Value Unlock Spotted</small><b class="pv">' + esc(inr(sv.total_year_one || 0, 0)) + '</b></div>' +
          '<div><small>Regular MF Drag / yr</small><b class="pv">' + esc(inr(sv.annual_mf_leak || 0, 0)) + '</b><span>' + (sv.ten_year_mf_leak ? esc(short(sv.ten_year_mf_leak)) + ' over 10 yrs' : 'Direct plans clean') + '</span></div>' +
          '<div><small>Tax-Loss Harvest</small><b class="pv">' + esc(inr(sv.tax_harvest || 0, 0)) + '</b><span>Before 31 March</span></div>' +
          '<div><small>LTCG Tax Clock</small><b class="pv">' + esc(inr(sv.ltcg_wait || 0, 0)) + '</b><span>Saved by waiting</span></div>' +
        '</div>' +
        '<div class="wda-pillars">' + (m.pillars || []).map(function (p) {
          var cls = p.status === 'strong' ? 'gain' : p.status === 'warn' ? 'warning' : 'loss';
          return '<div class="wda-pillar"><div class="wda-pillar-h"><b>' + esc(p.name) + '</b><span class="wda-vpill t-' + cls + '">' + p.score + '/100</span></div>' +
            '<div class="wdp-meter"><i class="t-' + cls + '" style="width:' + p.score + '%"></i></div>' +
            '<small>' + esc(p.detail) + '</small></div>';
        }).join('') + '</div>' +
        '<div class="wda-roadmap"><h4>Advisor Action Roadmap (Top Fixes)</h4><ol>' +
          (m.roadmap || []).map(function (step) { return '<li>' + esc(step) + '</li>'; }).join('') +
        '</ol></div>' +
      '</div>';
    }

    /* ── Sub-Tab D: White-Label Prospect Teardown & Client MRI Pitch Studio ─ */
    function runTeardown(payload) {
      AD.tdBusy = true; AD.tdErr = '';
      paintRadarSlots();
      var job = S.mode === 'demo'
        ? fetch(API + '/wealth/demo/teardown', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload || {}) })
            .then(function (r) { return r.json().then(function (b) { if (!r.ok) throw new Error(b.detail || 'Teardown failed.'); return b; }); })
        : api('/wealth/advisor/teardown', { method: 'POST', body: payload || {} });
      job.then(function (d) {
        AD.tdData = d; AD.tdBusy = false; AD.tdErr = '';
        paintRadarSlots();
      }).catch(function (e) {
        AD.tdBusy = false; AD.tdErr = (e && e.message) || 'Could not generate prospect teardown.';
        toast(AD.tdErr, true);
        paintRadarSlots();
      });
    }

    function teardownReportHTML(t) {
      var sv = t.savings || {}, d = t.desk || {}, br = d.branding || {};
      var logoImg = safeUrl(br.logo_url) ? '<img class="wdp-inv-logo" src="' + esc(safeUrl(br.logo_url)) + '" alt="">'
        : '<div class="wda-wl-mono">' + esc(initials(d.firm || 'WD')) + '</div>';
      var gradeCls = t.score >= 80 ? 'gain' : t.score >= 60 ? 'warning' : 'loss';

      var baRows = (t.before_after || []).map(function (r) {
        return '<tr><td><b>' + esc(r.metric) + '</b></td><td class="dn">' + esc(r.current) + '</td>' +
          '<td class="up"><b>' + esc(r.proposed) + '</b></td><td><span class="wda-vpill t-gain">' + esc(r.win) + '</span></td></tr>';
      }).join('');

      var mfSection = (t.mf_leaks || []).length
        ? '<div class="wda-wl-sec"><h4>Regular → Direct Mutual Fund Commission Bleed</h4>' +
            '<div class="wd-table-wrap"><table class="wd-table"><thead><tr><th>Current Regular Fund</th><th>Value</th><th>Annual Bleed</th><th>10-Yr Wealth Lost</th><th>Recommended Direct Twin</th></tr></thead><tbody>' +
            (t.mf_leaks || []).map(function (m) {
              return '<tr><td><b>' + esc(m.name) + '</b><small>' + esc(m.category) + '</small></td>' +
                '<td class="pv">' + esc(inr(m.value, 0)) + '</td>' +
                '<td class="dn pv"><b>' + esc(inr(m.annual_saving, 0)) + '/yr</b></td>' +
                '<td class="dn pv"><b>' + esc(short(m.ten_year_saving)) + '</b></td>' +
                '<td class="up">' + esc(m.direct_name) + '</td></tr>';
            }).join('') +
            '</tbody></table></div></div>'
        : '';

      var forSection = (t.forensic_flags || []).length
        ? '<div class="wda-wl-sec"><h4>Forensic Trap &amp; Governance Warnings Found in Prospect’s Stocks</h4>' +
            '<div class="wda-wl-flags">' + (t.forensic_flags || []).map(function (f) {
              return '<div class="wda-wl-flag ' + (f.verdict === 'TRAP' ? 'is-bad' : 'is-warn') + '">' +
                '<div><span class="wda-vpill t-' + (f.verdict === 'TRAP' ? 'loss' : 'warning') + '">' + esc(f.verdict) + (f.score != null ? ' · ' + f.score + '/100' : '') + '</span> ' +
                  '<b>' + esc(f.symbol) + '</b> · ' + esc(inr(f.value, 0)) + ' (' + f.weight + '%)</div>' +
                '<p>' + esc(f.headline) + '</p></div>';
            }).join('') + '</div></div>'
        : '';

      var modelPills = ((t.proposed_model && t.proposed_model.targets) || []).map(function (x) {
        return '<span class="wda-mpill ok">' + esc(x.symbol) + ' · ' + x.weight + '%</span>';
      }).join('');

      return '<div class="wda-mri wda-wl-deck">' +
        '<div class="wda-mri-top">' +
          '<div class="wdp-inv-brand">' + logoImg + '<div>' +
            '<small class="wd-kick">' + esc(d.firm || 'Wealth Advisory Desk') + (d.registration ? ' · ' + esc(d.reg_short || 'SEBI Reg') + ' ' + esc(d.registration) : '') + ' · Confidential Prospect Portfolio Teardown</small>' +
            '<h3 style="margin:4px 0 2px">' + esc(t.prospect_name) + '</h3>' +
            '<p style="margin:0">' + esc(String(t.risk || 'moderate').toUpperCase()) + ' Mandate · Current Portfolio <b class="pv">' + esc(inr(t.value, 0)) + '</b> (' + t.holdings_count + ' holdings) · Audited ' + esc(t.as_of || '') + '</p>' +
          '</div></div>' +
          '<div class="wda-grade t-' + gradeCls + '"><b>' + esc(t.grade) + '</b><small>' + t.score + '/100 Health</small></div>' +
        '</div>' +
        '<div class="wda-mri-unlock">' +
          '<div><small>10-Year Total Wealth Unlocked</small><b class="pv">' + esc(short(sv.total_ten_year || 0)) + '</b><span>Fees + taxes saved under our desk</span></div>' +
          '<div><small>Immediate Year-1 Cash Saved</small><b class="pv">' + esc(inr(sv.total_year_one || 0, 0)) + '</b><span>MF fee cut + FY tax harvest</span></div>' +
          '<div><small>Regular MF Drag / yr</small><b class="pv">' + esc(inr(sv.annual_mf_leak || 0, 0)) + '</b><span>' + (sv.ten_year_mf_leak ? esc(short(sv.ten_year_mf_leak)) + ' over 10 yrs' : 'Clean Direct plans') + '</span></div>' +
          '<div><small>Capital Exposed to Traps/Risk</small><b class="pv">' + esc(short((sv.trap_capital_exposed || 0) + (sv.chart_risk_exposed || 0))) + '</b><span>Forensic traps &amp; chart warnings</span></div>' +
        '</div>' +
        '<div class="wda-pillars">' + (t.pillars || []).map(function (p) {
          var cls = p.status === 'strong' ? 'gain' : p.status === 'warn' ? 'warning' : 'loss';
          return '<div class="wda-pillar"><div class="wda-pillar-h"><b>' + esc(p.name) + '</b><span class="wda-vpill t-' + cls + '">' + p.score + '/100</span></div>' +
            '<div class="wdp-meter"><i class="t-' + cls + '" style="width:' + p.score + '%"></i></div>' +
            '<small>' + esc(p.detail) + '</small></div>';
        }).join('') + '</div>' +
        '<div class="wda-wl-sec wda-print-break"><h4>Before vs After · Why Switch to ' + esc(d.firm || 'Our Desk') + '</h4>' +
          '<p class="wd-muted" style="margin:0 0 10px">Side-by-side impact of moving from the prospect’s current portfolio into <b>' + esc((t.proposed_model && t.proposed_model.name) || 'Our House Model') + '</b>:</p>' +
          '<div class="wd-table-wrap"><table class="wd-table"><thead><tr><th>Diagnostic Dimension</th><th>Prospect’s Current Book</th><th>Our Proposed Portfolio</th><th>Client Benefit</th></tr></thead><tbody>' + baRows + '</tbody></table></div>' +
          (modelPills ? '<div class="wda-mpills" style="margin-top:10px">' + modelPills + '</div>' : '') +
        '</div>' +
        mfSection +
        forSection +
        '<div class="wda-roadmap"><h4>Recommended 90-Day Transition Roadmap</h4><ol>' +
          (t.roadmap || []).map(function (step) { return '<li>' + esc(step) + '</li>'; }).join('') +
        '</ol></div>' +
        '<footer class="wda-wl-foot">' +
          '<div><b>Prepared exclusively by ' + esc(d.display_name || d.firm || 'Principal Advisor') + '</b> · ' + esc(d.firm || '') + (d.registration ? ' (' + esc(d.reg_short || 'SEBI Reg') + ' ' + esc(d.registration) + ')' : '') + '</div>' +
          '<small>Diagnostic generated strictly from prospect holdings &amp; statutory filings. Investments in securities market are subject to market risks.</small>' +
        '</footer>' +
      '</div>';
    }

    function mriPane() {
      var modeBar = '<div class="wd-tools" style="margin-bottom:12px"><div class="wd-seg" role="tablist">' +
        '<button type="button" data-act="adv-pitch-mode" data-v="prospect" class="' + (AD.pitchMode === 'prospect' ? 'on' : '') + '">🎯 New Prospect Teardown (Close Clients)</button>' +
        '<button type="button" data-act="adv-pitch-mode" data-v="client" class="' + (AD.pitchMode === 'client' ? 'on' : '') + '">Existing Client Review PDF</button>' +
      '</div>' +
      (AD.pitchMode === 'prospect' && AD.tdData ? '<button type="button" class="wd-btn primary sm" data-act="adv-td-print">' + ic('print') + 'Print White-Label Pitch PDF</button>' : '') +
      (AD.pitchMode === 'client' && AD.mriData ? '<button type="button" class="wd-btn primary sm" data-act="adv-mri-print">' + ic('print') + 'Print Branded MRI PDF</button>' : '') +
      '</div>';

      if (AD.pitchMode === 'prospect') {
        var studio = '<div class="wd-panel wda-td-studio" style="margin-bottom:16px">' +
          '<div class="wda-td-head"><div><small class="wd-kick">60-Second White-Label Client Closer</small>' +
            '<h3 style="margin:4px 0 4px">Drop any Prospect’s CAS PDF → Print a Branded Teardown Under Your Logo</h3>' +
            '<p class="wd-muted" style="margin:0">Quantifies hidden Regular MF commissions (1-yr &amp; 10-yr), STCG tax bombs, Forensic Traps, and −20% crash loss vs your house Model Portfolio. Processed strictly in memory — zero prospect data saved.</p>' +
          '</div></div>' +
          '<div class="wda-td-form">' +
            '<label><span>Prospect Name</span><input type="text" class="wd-in" data-td-name placeholder="e.g. Rajesh &amp; Meera Mehta" value="' + esc(AD.tdName) + '"></label>' +
            '<label><span>Risk Mandate</span><select class="wd-select" data-td-risk>' +
              ['conservative', 'moderate', 'aggressive'].map(function (rk) {
                return '<option value="' + rk + '"' + (AD.tdRisk === rk ? ' selected' : '') + '>' + rk.charAt(0).toUpperCase() + rk.slice(1) + '</option>';
              }).join('') +
            '</select></label>' +
            '<label><span>Prospect CAS PDF (CDSL / NSDL / MFCentral)</span><input type="file" accept=".pdf,application/pdf" class="wd-in" data-td-file></label>' +
            '<label><span>PDF Password (if PAN/DOB protected)</span><input type="password" class="wd-in" data-td-pass placeholder="Optional"></label>' +
          '</div>' +
          '<div class="wd-acts" style="margin-top:12px">' +
            '<button type="button" class="wd-btn primary sm" data-act="adv-td-cas"' + (AD.tdBusy ? ' disabled' : '') + '>' + ic('spark') + (AD.tdBusy ? 'Building Teardown…' : 'Analyze Prospect CAS PDF') + '</button>' +
            '<button type="button" class="wd-btn sm" data-act="adv-td-sample"' + (AD.tdBusy ? ' disabled' : '') + '>Load ₹84.5L Sample HNI Prospect</button>' +
            (AD.tdErr ? '<span class="wd-err">' + esc(AD.tdErr) + '</span>' : '') +
          '</div>' +
        '</div>';
        if (AD.tdBusy) return modeBar + studio + '<div class="wd-skel"><i style="height:320px"></i></div>';
        if (!AD.tdData) {
          // Auto-load the ₹84.5L sample teardown on first open in demo mode so advisors immediately see the finished PDF!
          if (S.mode === 'demo' && !AD.tdErr) { runTeardown({ sample: true }); return modeBar + studio + '<div class="wd-skel"><i style="height:320px"></i></div>'; }
          return modeBar + studio;
        }
        return modeBar + studio + teardownReportHTML(AD.tdData);
      }

      var live = clients().filter(function (c) { return c.status !== 'closed'; });
      if (!live.length) return modeBar + '<div class="wd-empty"><p style="margin:0">Add a client first to run a Portfolio MRI Audit.</p></div>';
      if (!AD.mriCid) AD.mriCid = live[0].id;
      if ((!AD.mriData || AD.mriData.client_id !== AD.mriCid) && !AD.mriBusy) { loadMri(AD.mriCid, false); }
      var picker = '<div class="wd-tools">' +
        '<label><span class="wd-sr">Choose client</span><select class="wd-select" data-adv-mri-pick>' +
          live.map(function (c) { return '<option value="' + c.id + '"' + (c.id === AD.mriCid ? ' selected' : '') + '>' + esc(c.name) + ' (' + esc(short(c.value)) + ')</option>'; }).join('') +
        '</select></label>' +
      '</div>';
      if (AD.mriBusy || !AD.mriData) return modeBar + picker + '<div class="wd-skel"><i style="height:280px"></i></div>';
      return modeBar + picker + mriReportHTML(AD.mriData);
    }

    /* ── 1-Click SEBI-Compliant Call Rationale PDF Modal ────────────────── */
    function rationaleReportHTML(r) {
      var d = r.desk || {}, br = d.branding || {}, tp = r.trade_plan || {}, f = r.fundamentals || {}, mo = r.mf_ownership || {};
      var logoImg = safeUrl(br.logo_url) ? '<img class="wdp-inv-logo" src="' + esc(safeUrl(br.logo_url)) + '" alt="">'
        : '<div class="wda-wl-mono">' + esc(initials(d.firm || 'RA')) + '</div>';
      var sideCls = r.side === 'SELL' || r.side === 'TRIM' ? 'loss' : 'gain';
      var svgHtml = (r.price_action && window.AltahaTiming && r.price_action.spark_ohlc)
        ? '<div class="wda-rat-chart">' + window.AltahaTiming.svgChart(r.price_action, 332, 155) + '</div>' : '';
      var forPill = (r.forensic && window.AltahaForensic) ? window.AltahaForensic.pill(r.forensic) : '';
      return '<div class="wda-rat-sheet">' +
        '<div class="wda-mri-top">' +
          '<div class="wdp-inv-brand">' + logoImg + '<div>' +
            '<small class="wd-kick">' + esc(d.firm || 'Wealth Advisory Desk') + (d.registration ? ' · ' + esc(d.reg_short || 'SEBI Reg') + ' ' + esc(d.registration) : '') + ' · Research Call Rationale</small>' +
            '<h3 style="margin:4px 0 2px"><span class="wda-vpill t-' + sideCls + '">' + esc(r.side) + '</span> ' + esc(r.symbol) + ' · ' + esc(r.name) + '</h3>' +
            '<p style="margin:0">' + esc(r.sector) + ' · Horizon: <b>' + esc(r.horizon) + '</b> · Logged ' + esc(r.timestamp_ist) + '</p>' +
          '</div></div>' +
          '<div class="wda-rat-hash"><small>AUDIT FINGERPRINT</small><b>' + esc(r.doc_id) + '</b><code>SHA-256: ' + esc(r.sha256) + '</code></div>' +
        '</div>' +
        '<div class="wda-rat-plan">' +
          '<div><span>CMP</span><b>' + (tp.cmp ? esc(px(tp.cmp)) : '—') + '</b></div>' +
          '<div><span>Entry Zone</span><b>' + (tp.entry ? esc(px(tp.entry)) : 'CMP') + '</b></div>' +
          '<div><span>Stop-Loss (1 ATR)</span><b class="dn">' + (tp.stop ? esc(px(tp.stop)) : '—') + '</b>' + (tp.risk_pct ? '<small>−' + tp.risk_pct + '%</small>' : '') + '</div>' +
          '<div><span>Target</span><b class="up">' + (tp.target ? esc(px(tp.target)) : 'Trail 20DMA') + '</b>' + (tp.reward_pct ? '<small>+' + tp.reward_pct + '%</small>' : '') + '</div>' +
          '<div><span>Reward : Risk</span><b>' + (tp.rr ? (tp.rr.toFixed(1) + ' : 1') : '—') + '</b></div>' +
        '</div>' +
        '<div class="wda-rat-body">' +
          '<div class="wda-rat-col">' +
            '<h4>Documented Research Rationale</h4>' +
            '<ul class="wda-reasons">' + (r.rationale_bullets || []).map(function (b) { return '<li>' + esc(b) + '</li>'; }).join('') + '</ul>' +
            '<h4 style="margin-top:12px">Key Risk Factors &amp; Invalidation</h4>' +
            '<ul class="wda-reasons">' + (r.risk_factors || []).map(function (b) { return '<li>' + esc(b) + '</li>'; }).join('') + '</ul>' +
          '</div>' +
          '<div class="wda-rat-side">' +
            svgHtml +
            (forPill ? '<div class="wda-rat-for"><small>10-Point Forensic Integrity</small><div>' + forPill + '</div></div>' : '') +
            '<div class="wda-rat-fgrid">' +
              '<div><span>Rev YoY</span><b>' + (f.revenue_yoy_pct != null ? pct(f.revenue_yoy_pct, 1) : '—') + '</b></div>' +
              '<div><span>PAT YoY</span><b>' + (f.pat_yoy_pct != null ? pct(f.pat_yoy_pct, 1) : '—') + '</b></div>' +
              '<div><span>OPM</span><b>' + (f.opm_pct != null ? f.opm_pct.toFixed(1) + '%' : '—') + '</b></div>' +
              '<div><span>MFs Holding</span><b>' + (mo.schemes ? mo.schemes + ' schemes' : '—') + '</b></div>' +
            '</div>' +
          '</div>' +
        '</div>' +
        '<div class="wda-rat-disc"><b>Mandatory Regulatory &amp; Risk Disclosures</b><ul>' +
          (r.sebi_disclosures || []).map(function (x) { return '<li>' + esc(x) + '</li>'; }).join('') +
        '</ul></div>' +
      '</div>';
    }

    function openRationaleModal(sym, side) {
      var s = String(sym || '').toUpperCase();
      var sd = String(side || 'buy').toLowerCase();
      modal({
        title: 'SEBI-Compliant Call Rationale · ' + esc(s), wide: true, cancel: 'Done', noFocus: true,
        sub: 'Generating timestamped compliance rationale sheet & SHA-256 audit hash…',
        body: '<div class="wd-skel"><i style="height:260px"></i></div>'
      });
      var payload = { symbol: s, side: sd };
      var job = S.mode === 'demo'
        ? fetch(API + '/wealth/demo/rationale', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) }).then(function (r) { return r.json(); })
        : api('/wealth/advisor/rationale', { method: 'POST', body: payload });
      job.then(function (res) {
        modal({
          title: 'SEBI Research Call Rationale · ' + esc(res.symbol), wide: true, cancel: 'Done', noFocus: true,
          sub: 'Ref ' + esc(res.doc_id) + ' · Logged ' + esc(res.timestamp_ist) + ' · SHA-256 ' + esc(res.sha256),
          body: rationaleReportHTML(res) +
            '<div class="wdp-inv-acts">' +
              '<button type="button" class="wd-btn primary" data-rat-print>' + ic('print') + 'Print / Save Compliance PDF</button>' +
              '<button type="button" class="wd-btn" data-rat-copy>Copy Client Broadcast</button>' +
              '<a class="wd-btn wa" href="' + esc(waLink('', res.whatsapp_broadcast || '')) + '" target="_blank" rel="noopener noreferrer">' + ic('wa') + 'Send WhatsApp Broadcast</a>' +
            '</div>',
          wire: function (form) {
            var pb = form.querySelector('[data-rat-print]');
            if (pb) pb.addEventListener('click', function () { printHtml(rationaleReportHTML(res)); });
            var cb = form.querySelector('[data-rat-copy]');
            if (cb) cb.addEventListener('click', function () {
              if (navigator.clipboard && navigator.clipboard.writeText) {
                navigator.clipboard.writeText(res.whatsapp_broadcast || '').then(function () { toast('Client broadcast copied!'); });
              }
            });
          }
        });
      }).catch(function (e) {
        closeModal();
        toast((e && e.message) || 'Could not build SEBI rationale.', true);
      });
    }

    function showMriModal(m) {
      modal({
        title: 'Portfolio MRI · ' + esc(m.name), wide: true, cancel: 'Done', noFocus: true,
        sub: 'Grade ' + esc(m.grade) + ' (' + m.score + '/100) · Print under your firm logo for client reviews & prospect meetings.',
        body: mriReportHTML(m) + '<div class="wdp-inv-acts"><button type="button" class="wd-btn primary" data-mri-print>' + ic('print') + 'Print Branded MRI PDF</button></div>',
        wire: function (form) {
          var b = form.querySelector('[data-mri-print]');
          if (b) b.addEventListener('click', function () { printHtml(mriReportHTML(m)); });
        }
      });
    }

    function printHtml(html) {
      var pr = K.$('wd-print');
      if (!pr) return;
      pr.innerHTML = html;
      document.body.classList.add('wd-printing');
      var done = function () { document.body.classList.remove('wd-printing'); window.removeEventListener('afterprint', done); };
      window.addEventListener('afterprint', done);
      setTimeout(function () { try { window.print(); } catch (e) {} setTimeout(done, 1500); }, 60);
    }

    /* ── 3 · Interactive Stock / MF Deep-Dive Dossier Modal + AI Copilot ── */
    function openDossier(sym) {
      var s = String(sym || '').toUpperCase();
      function show(d) {
        if (!d) { toast('No live dossier for ' + s + ' yet.'); return; }
        var isMf = d.asset_class === 'mf';
        var f = d.fundamentals || {}, mo = d.mf_ownership || {};
        var fundGrid = !isMf && (f.revenue_yoy_pct != null || f.pat_yoy_pct != null || f.opm_pct != null || f.pe != null || f.roe_pct != null || mo.schemes)
          ? '<div class="wda-stat-grid">' +
              statCell('Rev YoY', f.revenue_yoy_pct != null ? pct(f.revenue_yoy_pct, 1) : '—', tone(f.revenue_yoy_pct)) +
              statCell('PAT YoY', f.pat_yoy_pct != null ? pct(f.pat_yoy_pct, 1) : '—', tone(f.pat_yoy_pct)) +
              statCell('OPM', f.opm_pct != null ? f.opm_pct.toFixed(1) + '%' : '—') +
              statCell('Debt / Eq', f.debt_equity_x != null ? f.debt_equity_x.toFixed(2) + 'x' : '—') +
              statCell('P/E · ROE', (f.pe != null ? f.pe.toFixed(1) + 'x' : '—') + ' · ' + (f.roe_pct != null ? f.roe_pct.toFixed(0) + '%' : '—')) +
              statCell('MF Backing', mo.schemes ? mo.schemes + ' schemes' : '—', mo.schemes >= 10 ? 'up' : '') +
            '</div>' : '';

        var mfBox = isMf && d.direct_counterpart
          ? '<div class="wd-demo" style="margin:0"><span>💸 <b>Direct Twin Found:</b> Switch to <b>' + esc(d.direct_counterpart.name) + '</b> (' + esc(d.direct_counterpart.symbol) + ') to save ~<b>' + esc(inr(d.annual_commission_drag, 0)) + '/yr</b> (' + esc(short(d.ten_year_commission_drag)) + ' over 10 yrs).</span></div>' : '';

        var factorsHtml = '<div class="wda-factors">' + (d.factors || []).map(function (x) {
          var cls = x.value >= 70 ? 'gain' : x.value >= 45 ? 'warning' : 'loss';
          return '<div><span>' + esc(x.label) + ' <b>' + x.value + '</b></span><div class="wdp-meter"><i class="t-' + cls + '" style="width:' + x.value + '%"></i></div></div>';
        }).join('') + '</div>';

        var holdersRows = (d.holders || []).map(function (h) {
          var clk = h.ltcg_soon ? '<span class="wda-vpill t-info">LTCG in ' + h.ltcg_soon.days_left + 'd (save ' + esc(short(h.ltcg_soon.tax_saved)) + ')</span>'
            : h.equity_taxed === false ? '<span class="wd-muted">Tax depends on fund type</span>'   /* debt, liquid, gold: not the share rates */
            : (h.all_long ? '<span class="wd-muted">Long-term (12.5%)</span>' : '<span class="wd-muted">Short-term (20%)</span>');
          return '<tr><td><button type="button" class="wd-link" data-go="client/' + h.client_id + '"><b class="pv">' + esc(h.name) + '</b></button></td>' +
            '<td>' + esc(qty(h.qty)) + '</td><td>' + esc(px(h.avg)) + '</td><td class="pv">' + esc(inr(h.value, 0)) + '</td>' +
            '<td class="' + tone(h.pnl_pct) + '">' + esc(pct(h.pnl_pct, 1)) + '</td><td>' + h.weight.toFixed(1) + '%</td><td>' + clk + '</td></tr>';
        }).join('');

        var nonHtml = (d.eligible_non_holders || []).length
          ? '<div class="wd-panel" style="padding:12px"><small class="wd-kick">Clients Not Holding ' + esc(d.symbol) + ' Yet (With Idle Cash)</small>' +
            '<div class="wda-non-list">' + d.eligible_non_holders.map(function (x) {
              return '<button type="button" class="wd-chip" data-go="client/' + x.client_id + '">' + esc(x.name) + ' · <b>' + esc(short(x.cash)) + ' cash</b> (' + esc(x.risk) + ')</button>';
            }).join('') + '</div></div>' : '';

        var newsHtml = (d.news || []).length
          ? '<div class="wd-panel" style="padding:12px"><small class="wd-kick">Recent Filings &amp; Press</small><ul class="wda-reasons" style="margin-top:6px">' +
            d.news.map(function (n) {
              var u = safeUrl(n.url);
              return '<li><b>' + esc(n.category) + ':</b> ' + (u ? '<a href="' + esc(u) + '" target="_blank" rel="noopener noreferrer">' + esc(n.headline) + ' ↗</a>' : esc(n.headline)) + '</li>';
            }).join('') + '</ul></div>' : '';

        var paTicketHtml = (!isMf && d.price_action && window.AltahaTiming)
          ? window.AltahaTiming.ticket(d.price_action, { heading: 'Advisor Chart Timing · Entry, Stop-Loss & Target', sizer: d.price_action.side !== 'bearish' })
          : '';
        var forCardHtml = (!isMf && d.forensic && window.AltahaForensic && (d.forensic.available || (d.forensic.flags && d.forensic.flags.length)))
          ? window.AltahaForensic.card(d.forensic, { heading: '10-Point Forensic Trap Audit · ' + d.symbol, compact: true })
          : '';

        modal({
          title: (isMf ? esc(d.name) : esc(d.symbol) + ' · ' + esc(d.name)), wide: true, cancel: 'Done', noFocus: true,
          sub: esc(d.sector) + ' · LTP ' + esc(px(d.ltp)) + ' · Book Value ' + esc(inr(d.total_value, 0)) + ' (' + esc(pct(d.pnl_pct, 1)) + ')',
          body: '<div class="wda-dos-wrap">' +
            '<div class="wda-dos-hero"><div>' + verdictPill(d) + '<h4 style="margin:8px 0 4px">' + esc(d.action_headline) + '</h4>' +
              '<ul class="wda-reasons">' + (d.reasons || []).map(function (r) { return '<li>' + esc(r) + '</li>'; }).join('') + '</ul></div>' +
              gaugeHTML(d.conviction, d.tone === 'neutral' ? 'gain' : d.tone) + '</div>' +
            forCardHtml +
            paTicketHtml +
            mfBox + factorsHtml + fundGrid +
            '<div class="wd-panel" style="padding:12px"><small class="wd-kick">Who Holds It Across Your Book</small>' +
              '<div class="wd-table-wrap" style="margin-top:8px"><table class="wd-table"><thead><tr><th>Client</th><th>Qty</th><th>Avg</th><th>Value</th><th>P&amp;L</th><th>Wt</th><th>Tax Clock</th></tr></thead><tbody>' + holdersRows + '</tbody></table></div></div>' +
            nonHtml + newsHtml +
            '<div class="wda-memo-box" data-memo-box hidden></div>' +
            '<div class="wdp-inv-acts">' +
              (!isMf ? '<button type="button" class="wd-btn primary" data-act="adv-call" data-sym="' + esc(d.symbol) + '" data-side="' + (d.verdict === 'EXIT_REVIEW' || d.verdict === 'TRIM_BOOK' ? 'sell' : 'buy') + '">' + ic('call') + (d.verdict === 'EXIT_REVIEW' || d.verdict === 'TRIM_BOOK' ? 'Draft Sell Call' : 'Draft Buy Call') + '</button>' : '') +
              (!isMf ? '<button type="button" class="wd-btn" data-act="adv-rationale" data-sym="' + esc(d.symbol) + '" data-side="' + (d.verdict === 'EXIT_REVIEW' || d.verdict === 'TRIM_BOOK' ? 'sell' : 'buy') + '">' + ic('shield') + 'SEBI Rationale PDF</button>' : '') +
              '<button type="button" class="wd-btn" data-dos-memo="' + esc(d.symbol) + '">' + ic('spark') + 'Draft AI Client Memo</button>' +
              '<a class="wd-btn wa" href="' + esc(waLink('', d.whatsapp || '')) + '" target="_blank" rel="noopener noreferrer">' + ic('wa') + 'Share on WhatsApp</a>' +
              (!isMf ? '<a class="wd-btn ghost" href="stock.html?ticker=' + encodeURIComponent(d.symbol) + '" target="_blank" rel="noopener noreferrer">Full Stock Page ↗</a>' : '') +
            '</div></div>',
          wire: function (form) {
            var mbtn = form.querySelector('[data-dos-memo]');
            var mbox = form.querySelector('[data-memo-box]');
            if (mbtn && mbox) {
              mbtn.addEventListener('click', function () {
                mbtn.disabled = true;
                mbox.hidden = false;
                mbox.innerHTML = '<p class="wd-muted" style="margin:0">Drafting SEBI-safe research memo…</p>';
                var job = S.mode === 'demo'
                  ? Promise.resolve({ source: 'quantitative', headline: d.name + ' — ' + d.verdict_label,
                      bullets: [d.action_headline].concat(d.reasons || []).slice(0, 4), whatsapp: d.whatsapp })
                  : api('/wealth/advisor/memo', { method: 'POST', body: { symbol: d.symbol } });
                job.then(function (res) {
                  mbtn.disabled = false;
                  mbox.innerHTML = '<div style="display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:6px">' +
                    '<b>' + esc(res.headline) + '</b><span class="wdp-mf-pill">' + (res.source === 'claude' ? 'Claude AI' : 'Quant Memo') + '</span></div>' +
                    '<ul class="wda-reasons">' + (res.bullets || []).map(function (b) { return '<li>' + esc(b) + '</li>'; }).join('') + '</ul>' +
                    '<div class="wd-acts" style="margin-top:8px"><a class="wd-btn sm wa" href="' + esc(waLink('', res.whatsapp || '')) + '" target="_blank" rel="noopener noreferrer">' + ic('wa') + 'Send Memo on WhatsApp</a></div>';
                }).catch(function (e) {
                  mbtn.disabled = false;
                  mbox.innerHTML = '<p class="wd-err" style="margin:0">' + esc((e && e.message) || 'Could not draft memo.') + '</p>';
                });
              });
            }
          }
        });
      }

      if (AD.radar && AD.radar.dossiers) {
        show(AD.radar.dossiers.filter(function (x) { return x.symbol === s; })[0]);
        return;
      }
      var job = S.mode === 'demo' ? fetch(API + '/wealth/demo/radar').then(function (r) { return r.json(); }) : api('/wealth/advisor/radar');
      job.then(function (r) {
        AD.radar = r; AD.radarAt = Date.now();
        show((r.dossiers || []).filter(function (x) { return x.symbol === s; })[0]);
      }).catch(function (e) { toast((e && e.message) || 'Could not load dossier.', true); });
    }

    function statCell(label, val, cls) {
      return '<div class="wda-stat"><small>' + esc(label) + '</small><b class="' + (cls || '') + '">' + esc(val) + '</b></div>';
    }

    /* ── 4 · 1-Click Rebalancer Auto-Build & Starter Templates ──────────── */
    var MODEL_TEMPLATES = [
      { id: 'tpl-core', name: 'Core India Compounders + FlexiCap',
        description: 'Balanced large-cap compounders anchored by 25% Direct Mutual Funds and 5% cash.',
        targets: [{ symbol: 'MF:122639', weight: 15 }, { symbol: 'MF:118989', weight: 10 }, { symbol: 'HDFCBANK', weight: 15 },
                  { symbol: 'ICICIBANK', weight: 12 }, { symbol: 'RELIANCE', weight: 12 }, { symbol: 'HAL', weight: 11 },
                  { symbol: 'BHARTIARTL', weight: 10 }, { symbol: 'LT', weight: 10 }] },
      { id: 'tpl-growth', name: 'High-Conviction India Growth',
        description: 'Focused multi-cap leaders in Defence, Capital Goods, Telecom & Mid-Cap MF.',
        targets: [{ symbol: 'MF:118989', weight: 20 }, { symbol: 'HAL', weight: 15 }, { symbol: 'LT', weight: 15 },
                  { symbol: 'BHARTIARTL', weight: 15 }, { symbol: 'ICICIBANK', weight: 15 }, { symbol: 'SUNPHARMA', weight: 12 }] },
      { id: 'tpl-defensive', name: 'Conservative Quality & Dividend',
        description: 'Lower-volatility bluechips + FlexiCap MF + 12% cash cushion for conservative mandates.',
        targets: [{ symbol: 'MF:122639', weight: 25 }, { symbol: 'HDFCBANK', weight: 18 }, { symbol: 'ITC', weight: 15 },
                  { symbol: 'SUNPHARMA', weight: 15 }, { symbol: 'TCS', weight: 15 }] }
    ];

    function emptyModelsTemplatesHTML() {
      var hasHoldings = (S.book && S.book.exposures && S.book.exposures.length > 0);
      return '<div class="wda-tpl-wrap">' +
        (hasHoldings ? '<article class="wdp-mod-card on"><div><span class="wdp-mf-pill" style="margin:0 0 8px">Instant · Uses Your Real Clients</span>' +
          '<h3>✨ Auto-Build Model from My Book</h3>' +
          '<p>Reads your clients’ actual top holdings right now, normalizes them into a clean 95% target portfolio, and runs the Multi-Client Rebalancer in 1 click.</p></div>' +
          '<div class="wd-acts"><button type="button" class="wd-btn primary sm" data-act="adv-model-auto">' + ic('spark') + 'Auto-Build &amp; Run Now</button></div></article>' : '') +
        MODEL_TEMPLATES.map(function (t) {
          return '<article class="wdp-mod-card"><div><h3>' + esc(t.name) + '</h3><p>' + esc(t.description) + '</p>' +
            '<div class="wdp-mod-tags" style="margin-top:8px">' + t.targets.slice(0, 6).map(function (x) {
              return '<span>' + esc(x.symbol) + ' ' + x.weight + '%</span>';
            }).join('') + '</div></div>' +
            '<div class="wd-acts"><button type="button" class="wd-btn sm primary" data-act="adv-model-tpl" data-v="' + esc(t.id) + '">' + ic('plus') + 'Load &amp; Run Rebalancer</button></div></article>';
        }).join('') +
      '</div>';
    }

    function autoBuildModel() {
      var exps = (S.book && S.book.exposures || []).slice(0, 8);
      if (!exps.length) { toast('Add holdings to a client first.', true); return; }
      var tot = exps.reduce(function (s, e) { return s + Math.max(0, num(e.value)); }, 0) || 1;
      var targets = [], sumW = 0;
      exps.forEach(function (e, i) {
        var w = i === exps.length - 1 ? Math.max(2, Math.round((95 - sumW) * 10) / 10) : Math.max(3, Math.round((95 * num(e.value) / tot) * 10) / 10);
        if (sumW + w > 98) w = Math.max(1, Math.round((98 - sumW) * 10) / 10);
        sumW += w;
        targets.push({ symbol: e.symbol, weight: w, name: e.name || e.symbol });
      });
      createAndRunModel({ name: 'My House Book Model', description: 'Auto-built from your top book exposures (95% invested · 5% cash).', targets: targets });
    }

    function createAndRunModel(payload) {
      api('/wealth/models', { method: 'POST', body: payload }).then(function (d) {
        toast('Model "' + d.model.name + '" created — running Rebalancer…');
        if (window.AltahaWealthPro && K.runProModel) K.runProModel(d.model.id);
        else { go('models'); K.reload(''); }
      }).catch(function (e) { toast((e && e.message) || 'Could not create model.', true); });
    }

    /* ── Events & Action Dispatcher ─────────────────────────────────────── */
    document.addEventListener('input', function (e) {
      var t = e.target;
      if (t && t.dataset && t.dataset.advShock) {
        var sec = t.dataset.advShock, v = +t.value;
        AD.stressCustom[sec] = v;
        var lbl = document.querySelector('[data-sh-v="' + sec.replace(/"/g, '\\"') + '"]');
        if (lbl) lbl.textContent = (v > 0 ? '+' : '') + v + '%';
      }
    });
    document.addEventListener('change', function (e) {
      var t = e.target;
      if (t && t.matches && t.matches('[data-adv-mri-pick]')) {
        loadMri(+t.value, false);
      }
    });

    function act(el, c) {
      var a = el.dataset.act;
      switch (a) {
        case 'adv-refresh': AD.radarAt = 0; AD.radar = null; fetchRadar(true); paintRadarSlots(); return true;
        case 'adv-sub': AD.tab = el.dataset.v || 'radar'; paintRadarSlots(); return true;
        case 'adv-tab-go': AD.tab = el.dataset.v || 'radar'; go('action'); return true;
        case 'adv-jump': AD.tab = 'radar'; AD.filter = el.dataset.v || 'ALL'; go('action'); return true;
        case 'adv-filter': AD.filter = el.dataset.v || 'ALL'; paintRadarSlots(); return true;
        case 'adv-asset': AD.asset = el.dataset.v || 'all'; paintRadarSlots(); return true;
        case 'adv-dossier': closeModal(); openDossier(el.dataset.sym); return true;
        case 'adv-call': {
          closeModal();
          var sym = el.dataset.sym, side = el.dataset.side || 'buy';
          var d = AD.radar && (AD.radar.dossiers || []).filter(function (x) { return x.symbol === sym; })[0];
          K.recModal(null);
          setTimeout(function () {
            var m = K.$('wd-modal');
            if (!m) return;
            var rSide = m.querySelector('input[name="action"][value="' + side + '"]');
            if (rSide) rSide.checked = true;
            var sEl = m.querySelector('input[name="symbol"]');
            if (sEl) sEl.value = sym;
            var pEl = m.querySelector('input[name="price"]');
            if (pEl && d) pEl.value = (d.price_action && finite(d.price_action.entry)) ? d.price_action.entry : (d.ltp || '');
            var stEl = m.querySelector('input[name="stop"]');
            if (stEl && d && d.price_action && finite(d.price_action.stop)) stEl.value = d.price_action.stop;
            var tgEl = m.querySelector('input[name="target"]');
            if (tgEl && d && d.price_action && finite(d.price_action.target)) tgEl.value = d.price_action.target;
          }, 40);
          return true;
        }
        case 'adv-stress': AD.stressCustom = {}; runStress(el.dataset.v, {}); return true;
        case 'adv-stress-apply': runStress(AD.stressPreset, AD.stressCustom); return true;
        case 'adv-stress-reset': AD.stressCustom = {}; runStress(AD.stressPreset, {}); return true;
        case 'adv-mri': closeModal(); loadMri(c ? c.id : +el.dataset.id, true); return true;
        case 'adv-mri-print': if (AD.mriData) printHtml(mriReportHTML(AD.mriData)); return true;
        case 'adv-pitch-mode': AD.pitchMode = el.dataset.v || 'prospect'; paintRadarSlots(); return true;
        case 'adv-td-print': if (AD.tdData) printHtml(teardownReportHTML(AD.tdData)); return true;
        case 'adv-td-sample': {
          var nmEl = document.querySelector('[data-td-name]');
          var rkEl = document.querySelector('[data-td-risk]');
          AD.tdName = nmEl ? nmEl.value.trim() : '';
          AD.tdRisk = rkEl ? rkEl.value : 'moderate';
          runTeardown({ sample: true, prospect_name: AD.tdName || 'Rajesh & Meera Mehta (Sample HNI Prospect)', risk: AD.tdRisk });
          return true;
        }
        case 'adv-td-cas': {
          var fIn = document.querySelector('[data-td-file]');
          var pIn = document.querySelector('[data-td-pass]');
          var nIn = document.querySelector('[data-td-name]');
          var rIn = document.querySelector('[data-td-risk]');
          AD.tdName = nIn ? nIn.value.trim() : '';
          AD.tdRisk = rIn ? rIn.value : 'moderate';
          var file = fIn && fIn.files && fIn.files[0];
          if (!file) { toast('Choose a CDSL/NSDL/MFCentral CAS PDF first, or click Load Sample Prospect.', true); return true; }
          var reader = new FileReader();
          reader.onload = function () {
            var res = String(reader.result || '');
            var b64 = res.indexOf(',') >= 0 ? res.split(',')[1] : res;
            runTeardown({ pdf_base64: b64, password: pIn ? pIn.value : '', prospect_name: AD.tdName, risk: AD.tdRisk });
          };
          reader.onerror = function () { toast('Could not read the selected PDF file.', true); };
          reader.readAsDataURL(file);
          return true;
        }
        case 'adv-rationale': closeModal(); openRationaleModal(el.dataset.sym, el.dataset.side || 'buy'); return true;
        case 'adv-model-auto': autoBuildModel(); return true;
        case 'adv-model-tpl': {
          var tpl = MODEL_TEMPLATES.filter(function (t) { return t.id === el.dataset.v; })[0];
          if (tpl) createAndRunModel({ name: tpl.name, description: tpl.description, targets: tpl.targets });
          return true;
        }
      }
      return false;
    }

    function after() {
      if (window.AltahaTiming) window.AltahaTiming.wire(document.body);
      if (window.AltahaForensic) window.AltahaForensic.wire(document.body);
      if ((S.mode === 'desk' || S.mode === 'demo') && (S.view === 'overview' || S.view === 'action')) {
        fetchRadar(false);
      }
    }

    function actionBadge() {
      return (AD.radar && AD.radar.summary) ? (AD.radar.summary.action_needed || 0) : 0;
    }

    return {
      overviewStrip: overviewStrip,
      actionDeskView: actionDeskView,
      openDossier: openDossier,
      emptyModelsTemplatesHTML: emptyModelsTemplatesHTML,
      actionBadge: actionBadge,
      act: act,
      after: after
    };
  };
})();
