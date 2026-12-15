/* Advisor tools on Wealth Desk. The Research tab keeps the old #action
   addresses and delegates company research to wealth-research.js. */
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
      stressPreset: 'crash_20',
      stressCustom: {},
      stressData: null, stressBusy: false,
      mriCid: 0, mriData: null, mriBusy: false,
      pitchMode: 'client',  // prospect | client
      tdData: null, tdBusy: false, tdErr: '', tdName: '', tdRisk: 'moderate'
    };

    var research = window.AltahaWealthResearch(K, function () { return AD; }, printHtml);
    function reset() {
      AD.radar = AD.stressData = AD.mriData = AD.tdData = null;
      AD.mriCid = 0;
      AD.tdName = AD.tdErr = AD.stressErr = AD.mriErr = '';
      AD.stressBusy = AD.tdBusy = AD.mriBusy = false;
      AD.stressCustom = {};
      AD.pitchMode = 'client';
      AD.radarAt = 0;
      AD.radarBusy = false;
      AD.radarErr = '';
      AD.tab = 'radar';
      research.reset();
    }

    /* ── Loaders ────────────────────────────────────────────────────────── */
    function fetchRadar(force) {
      if (S.mode !== 'desk' && S.mode !== 'demo') return;
      if (AD.radarBusy) return;
      if (!force && AD.radar && (Date.now() - AD.radarAt) < 120000) return;
      var deskId = S.desk;
      AD.radarBusy = true; AD.radarErr = '';
      var job = S.mode === 'demo'
        ? fetch(API + '/wealth/demo/radar').then(function (r) { if (!r.ok) throw new Error('Radar unavailable (' + r.status + ')'); return r.json(); })
        : api('/wealth/advisor/radar');
      job.then(function (d) {
        if (deskId !== S.desk || !S.book) return;
        AD.radar = d; AD.radarAt = Date.now(); AD.radarBusy = false; AD.radarErr = '';
        paintRadarSlots();
      }, function (e) {
        if (deskId !== S.desk || !S.book) return;
        AD.radarBusy = false; AD.radarErr = (e && e.message) || 'Could not load Advisor Radar.';
        paintRadarSlots();
      });
    }

    function paintRadarSlots() {
      var desk = document.querySelector('[data-adv-desk]');
      if (!desk) return;
      if (AD.tab === 'radar' && desk.querySelector('[data-wr-body]')) {
        research.paint();
      } else {
        desk.innerHTML = actionDeskBody();
        research.after();
      }
    }

    function runStress(presetId, customShocks) {
      AD.stressPreset = presetId || AD.stressPreset || 'crash_20';
      if (customShocks !== undefined) AD.stressCustom = customShocks;
      var deskId = S.desk;
      AD.stressErr = '';
      AD.stressBusy = true;
      paintRadarSlots();
      var body = { preset: AD.stressPreset, custom_shocks: AD.stressCustom };
      var job = S.mode === 'demo'
        ? fetch(API + '/wealth/demo/stress', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }).then(function (r) { return r.json(); })
        : api('/wealth/advisor/stress', { method: 'POST', body: body });
      job.then(function (d) {
        if (deskId !== S.desk || !S.book) return;
        AD.stressData = d; AD.stressBusy = false;
        paintRadarSlots();
      }).catch(function (e) {
        if (deskId !== S.desk || !S.book) return;
        AD.stressBusy = false;
        AD.stressErr = 'The stress test could not be completed.';
        paintRadarSlots();
      });
    }

    function loadMri(cid, openAsModal) {
      if (!cid) {
        var live = clients().filter(function (c) { return c.status !== 'closed'; });
        if (!live.length) return;
        cid = live[0].id;
      }
      var deskId = S.desk;
      AD.mriErr = '';
      AD.mriCid = cid;
      AD.mriBusy = true;
      if (openAsModal) {
        modal({ title: 'Portfolio review', wide: true, cancel: 'Close', noFocus: true,
                body: '<div class="wd-skel"><i style="height:260px"></i></div>' });
      } else {
        paintRadarSlots();
      }
      var job = S.mode === 'demo'
        ? fetch(API + '/wealth/demo/mri/' + encodeURIComponent(cid)).then(function (r) { if (!r.ok) throw new Error('Could not build MRI.'); return r.json(); })
        : api('/wealth/advisor/mri/' + encodeURIComponent(cid));
      job.then(function (d) {
        if (deskId !== S.desk || !S.book || AD.mriCid !== cid) return;
        AD.mriData = d; AD.mriBusy = false;
        if (openAsModal) showMriModal(d);
        else paintRadarSlots();
      }).catch(function (e) {
        if (deskId !== S.desk || !S.book || AD.mriCid !== cid) return;
        AD.mriBusy = false;
        AD.mriErr = 'The report could not be loaded.';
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

    function actionDeskView() {
      fetchRadar(false);
      var path = location.hash.split('/')[1];
      AD.tab = ['timing', 'tax', 'stress', 'mri'].indexOf(path) >= 0 ? path : 'radar';
      var section = ['watch','archive','attribution'].indexOf(path) >= 0 ? path : AD.tab;
      var company = path && section === 'radar';
      if (company) return '<div data-adv-desk>'+actionDeskBody()+'</div>';
      return '<div class="wr-title"><h2>Research</h2>' +
        '<button type="button" class="wr-link" data-act="adv-refresh">' + ic('swap') + 'Refresh data</button></div>' +
        (company ? '' : '<nav class="wr-tools" aria-label="Research tools">' +
        [['radar','Holdings'], ['watch','Watchlist'], ['attribution','Attribution'], ['archive','Archive'], ['timing','Charts'], ['tax','Tax & costs'], ['stress','Stress test'], ['mri','Reports']].map(function (t) {
          return '<a href="#action' + (t[0] === 'radar' ? '' : '/' + t[0]) + '"' +
            (section === t[0] ? ' aria-current="page"' : '') + '>' + t[1] + '</a>';
        }).join('') + '</nav>') + '<div data-adv-desk>' + actionDeskBody() + '</div>';
    }

    function actionDeskBody() {
      if (AD.tab === 'radar') return research.view();
      if (!AD.radar) {
        return AD.radarErr
          ? '<div class="wd-empty"><h3>Research data unavailable</h3><p>' + esc(AD.radarErr) + '</p><button type="button" class="wd-btn primary" data-act="adv-refresh">Try again</button></div>'
          : '<div class="wd-skel"><i style="height:140px"></i><i style="height:260px"></i></div>';
      }
      var r = AD.radar;
      var inner = AD.tab === 'timing' ? timingPane(r) : AD.tab === 'tax' ? taxAndLeaksPane(r) :
        AD.tab === 'stress' ? stressPane(r) : mriPane();
      return inner + '<p class="wd-note">' + esc(r.note || '') + '</p>';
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
            '<button type="button" class="wd-btn sm" data-act="adv-rationale" data-sym="' + esc(d.symbol) + '" data-side="' + side + '">' + ic('shield') + 'Rationale PDF</button>' +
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
      if (AD.stressErr) return '<p class="wr-warning">' + AD.stressErr + ' <button class="wr-link" data-act="adv-stress-reset">Retry</button></p>';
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

    /* ── Sub-Tab D: Client-Winning portfolio review ──────────────────── */
    function mriReportHTML(m) {
      var sv = m.savings || {}, d = m.desk || {}, br = d.branding || {};
      var logoImg = safeUrl(br.logo_url) ? '<img class="wdp-inv-logo" src="' + esc(safeUrl(br.logo_url)) + '" alt="">' : '';
      var gradeCls = m.score >= 80 ? 'gain' : m.score >= 60 ? 'warning' : 'loss';
      return '<div class="wda-mri">' +
        '<div class="wda-mri-top">' +
          '<div class="wdp-inv-brand">' + logoImg + '<div>' +
            '<small class="wd-kick">' + esc(d.firm || 'Wealth Desk') + (d.reg_short ? ' · ' + esc(d.reg_short) + ' ' + esc(d.registration || '') : '') + ' · Portfolio review</small>' +
            '<h3 style="margin:4px 0 2px">' + esc(m.name) + '</h3>' +
            '<p style="margin:0">' + esc(m.risk.toUpperCase()) + ' profile · Value <b class="pv">' + esc(inr(m.value, 0)) + '</b> · Return ' + esc(pct(m.profit_pct, 1)) + (m.xirr != null ? ' · XIRR ' + esc(pct(m.xirr, 1)) : '') + '</p>' +
          '</div></div>' +
          '<div class="wda-grade t-' + gradeCls + '"><b>' + esc(m.grade) + '</b><small>' + m.score + '/100 Health</small></div>' +
        '</div>' +
        '<div class="wda-mri-unlock">' +
          '<div><small>Estimated first-year savings</small><b class="pv">' + esc(inr(sv.total_year_one || 0, 0)) + '</b></div>' +
          '<div><small>Regular MF Drag / yr</small><b class="pv">' + esc(inr(sv.annual_mf_leak || 0, 0)) + '</b><span>' + (sv.ten_year_mf_leak ? esc(short(sv.ten_year_mf_leak)) + ' over 10 yrs' : 'Direct plans clean') + '</span></div>' +
          '<div><small>Tax-Loss Harvest</small><b class="pv">' + esc(inr(sv.tax_harvest || 0, 0)) + '</b><span>Before 31 March</span></div>' +
          '<div><small>LTCG Tax Clock</small><b class="pv">' + esc(inr(sv.ltcg_wait || 0, 0)) + '</b><span>Potential tax savings</span></div>' +
        '</div>' +
        '<div class="wda-pillars">' + (m.pillars || []).map(function (p) {
          var cls = p.status === 'strong' ? 'gain' : p.status === 'warn' ? 'warning' : 'loss';
          return '<div class="wda-pillar"><div class="wda-pillar-h"><b>' + esc(p.name) + '</b><span class="wda-vpill t-' + cls + '">' + p.score + '/100</span></div>' +
            '<div class="wdp-meter"><i class="t-' + cls + '" style="width:' + p.score + '%"></i></div>' +
            '<small>' + esc(p.detail) + '</small></div>';
        }).join('') + '</div>' +
        '<div class="wda-roadmap"><h4>Review priorities</h4><ol>' +
          (m.roadmap || []).map(function (step) { return '<li>' + esc(step) + '</li>'; }).join('') +
        '</ol></div>' +
      '</div>';
    }

    /* ── Sub-Tab D: White-Label Prospect Teardown & Client MRI Pitch Studio ─ */
    function runTeardown(payload) {
      var deskId = S.desk;
      AD.tdBusy = true; AD.tdErr = '';
      paintRadarSlots();
      var job = S.mode === 'demo'
        ? fetch(API + '/wealth/demo/teardown', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload || {}) })
            .then(function (r) { return r.json().then(function (b) { if (!r.ok) throw new Error(b.detail || 'Teardown failed.'); return b; }); })
        : api('/wealth/advisor/teardown', { method: 'POST', body: payload || {} });
      job.then(function (d) {
        if (deskId !== S.desk || !S.book) return;
        AD.tdData = d; AD.tdBusy = false; AD.tdErr = '';
        paintRadarSlots();
      }).catch(function (e) {
        if (deskId !== S.desk || !S.book) return;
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
        '<button type="button" data-act="adv-pitch-mode" data-v="prospect" class="' + (AD.pitchMode === 'prospect' ? 'on' : '') + '">Prospect review</button>' +
        '<button type="button" data-act="adv-pitch-mode" data-v="client" class="' + (AD.pitchMode === 'client' ? 'on' : '') + '">Client review</button>' +
      '</div>' +
      (AD.pitchMode === 'prospect' && AD.tdData ? '<button type="button" class="wd-btn primary sm" data-act="adv-td-print">' + ic('print') + 'Print White-Label Pitch PDF</button>' : '') +
      (AD.pitchMode === 'client' && AD.mriData ? '<button type="button" class="wd-btn primary sm" data-act="adv-mri-print">' + ic('print') + 'Print client report</button>' : '') +
      '</div>';

      if (AD.pitchMode === 'prospect') {
        var studio = '<div class="wd-panel wda-td-studio" style="margin-bottom:16px">' +
          '<div class="wda-td-head"><div><small class="wd-kick">Portfolio review</small>' +
            '<h3 style="margin:4px 0 4px">Compare a statement with your model portfolio</h3>' +
            '<p class="wd-muted" style="margin:0">Check fund costs, tax exposure, accounting flags and the impact of a 20% market fall.</p>' +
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
            '<button type="button" class="wd-btn sm" data-act="adv-td-sample"' + (AD.tdBusy ? ' disabled' : '') + '>Try a sample statement</button>' +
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
      if (!live.length) return modeBar + '<div class="wd-empty"><p style="margin:0">Add a client first to run a portfolio review.</p></div>';
      if (!live.some(function (c) { return c.id === AD.mriCid; })) AD.mriCid = live[0].id;
      if (AD.mriErr) return modeBar + '<p class="wr-warning">' + AD.mriErr + ' <button class="wr-link" data-act="adv-retry-report">Retry</button></p>';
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
        title: 'Portfolio review · ' + esc(m.name), wide: true, cancel: 'Done', noFocus: true,
        sub: 'Grade ' + esc(m.grade) + ' (' + m.score + '/100) · Print under your firm logo for client reviews & prospect meetings.',
        body: mriReportHTML(m) + '<div class="wdp-inv-acts"><button type="button" class="wd-btn primary" data-mri-print>' + ic('print') + 'Print client report</button></div>',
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
            '<td class="' + tone(h.pnl_pct) + '">' + esc(pct(h.pnl_pct, 1)) + '</td><td>' + (finite(h.weight) ? Number(h.weight).toFixed(1) + '%' : '—') + '</td><td>' + clk + '</td></tr>';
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
              (!isMf ? '<button type="button" class="wd-btn" data-act="adv-rationale" data-sym="' + esc(d.symbol) + '" data-side="' + (d.verdict === 'EXIT_REVIEW' || d.verdict === 'TRIM_BOOK' ? 'sell' : 'buy') + '">' + ic('shield') + 'Rationale PDF</button>' : '') +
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
                mbox.innerHTML = '<p class="wd-muted" style="margin:0">Drafting research memo…</p>';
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
        case 'adv-retry-report': loadMri(AD.mriCid, false); return true;
        case 'adv-refresh':
          AD.radarAt = 0;
          AD.radar = AD.stressData = AD.mriData = null;
          AD.mriErr = AD.stressErr = '';
          research.invalidate();
          fetchRadar(true);
          paintRadarSlots();
          K.loadBook(true).catch(function () { toast('Could not update positions. Showing the previous book.', true); });
          return true;
        case 'adv-dossier': closeModal(); go('action/' + encodeURIComponent(el.dataset.sym)); return true;
        case 'adv-report': openDossier(el.dataset.sym); return true;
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
      research.after();
    }

    return {
      paint: research.paint, reset: reset,
      overviewStrip: research.overview, journal: research.journal,
      actionDeskView: actionDeskView,
      openDossier: openDossier,
      emptyModelsTemplatesHTML: emptyModelsTemplatesHTML,
      act: act,
      after: after
    };
  };
})();
