/* ═══════════════════════════════════════════════════════════════════════════
   Altaha Wealth Desk Pro — wealth-pro.js
   Plugs into wealth.js via window.AltahaWealthPro(KIT).

   Features:
   1. Pure-JS ISO-18004 QR Code SVG generator (zero external API leaks)
   2. Flagship B2B SaaS Landing Page + Interactive Practice Revenue/ROI Simulator
      + Live Monthly/Yearly INR Pricing Grid
   3. Live AMFI Mutual Fund Picker (14,000+ schemes) + Asset Mix Bar
   4. 1-Click CDSL / NSDL / MFCentral CAS PDF Importer (in-memory decrypt)
   5. Indian GST Tax Invoice Studio (CGST+SGST / IGST, Indian words, scannable
      UPI QR, Razorpay Payment Link, WhatsApp share, Print PDF)
   6. White-Label Firm Branding Studio + Razorpay SaaS Subscription Checkout
   7. Model Portfolios & 1-Click Multi-Client Rebalancer (Alignment Score + Tax)
   8. Boardroom Mode Full-Screen Client Presentation Deck (6 slides + privacy)
   ═══════════════════════════════════════════════════════════════════════════ */
(function () {
  'use strict';

  /* ── Minimal ISO 18004 Byte-Mode QR Code SVG Generator (Versions 1..10, EC L)
     Generates a real, scannable UPI QR code 100% locally in the browser with
     zero network requests. ────────────────────────────────────────────── */
  var QR = (function () {
    var EXP = new Array(512), LOG = new Array(256);
    for (var i = 0, x = 1; i < 255; i++) { EXP[i] = x; LOG[x] = i; x <<= 1; if (x & 256) x ^= 285; }
    for (var j = 255; j < 512; j++) EXP[j] = EXP[j - 255];
    function gfMul(a, b) { return a && b ? EXP[LOG[a] + LOG[b]] : 0; }
    function rsPoly(ecLen) {
      var p = [1];
      for (var k = 0; k < ecLen; k++) {
        var nxt = new Array(p.length + 1).fill(0);
        for (var m = 0; m < p.length; m++) { nxt[m] ^= p[m]; nxt[m + 1] ^= gfMul(p[m], EXP[k]); }
        p = nxt;
      }
      return p;
    }
    function rsEncode(data, ecLen) {
      var gen = rsPoly(ecLen), out = data.concat(new Array(ecLen).fill(0));
      for (var k = 0; k < data.length; k++) {
        var factor = out[k];
        if (factor) for (var m = 0; m < gen.length; m++) out[k + m] ^= gfMul(gen[m], factor);
      }
      return out.slice(data.length);
    }
    // Version table (Level L): [totalCodewords, ecPerBlock, numBlocksGroup1, dataPerBlock1, numBlocksGroup2, dataPerBlock2, alignPositions]
    var VER = [
      null,
      [26, 7, 1, 19, 0, 0, []],
      [44, 10, 1, 34, 0, 0, [6, 18]],
      [70, 15, 1, 55, 0, 0, [6, 22]],
      [100, 20, 1, 80, 0, 0, [6, 26]],
      [134, 26, 1, 108, 0, 0, [6, 30]],
      [172, 18, 2, 68, 0, 0, [6, 34]],
      [196, 20, 2, 78, 0, 0, [6, 22, 38]],
      [242, 24, 2, 97, 0, 0, [6, 24, 42]],
      [292, 30, 2, 116, 0, 0, [6, 26, 46]],
      [346, 18, 2, 68, 2, 69, [6, 28, 50]]
    ];
    function utf8Bytes(str) {
      var out = [];
      for (var k = 0; k < str.length; k++) {
        var c = str.charCodeAt(k);
        if (c < 128) out.push(c);
        else if (c < 2048) out.push(192 | (c >> 6), 128 | (c & 63));
        else out.push(224 | (c >> 12), 128 | ((c >> 6) & 63), 128 | (c & 63));
      }
      return out;
    }
    function formatBits(mask) {
      // EC Level L = 01
      var d = (1 << 3) | mask, rem = d << 10;
      for (var k = 14; k >= 10; k--) if ((rem >> k) & 1) rem ^= 0x537 << (k - 10);
      return ((d << 10) | rem) ^ 0x5412;
    }
    function versionBits(v) {
      var rem = v << 12;
      for (var k = 17; k >= 12; k--) if ((rem >> k) & 1) rem ^= 0x1f25 << (k - 12);
      return (v << 12) | rem;
    }
    function makeMatrix(text) {
      var bytes = utf8Bytes(String(text || '')), ver = 0;
      for (var v = 1; v < VER.length; v++) {
        var cap = VER[v][2] * VER[v][3] + VER[v][4] * VER[v][5];
        var hdr = v < 10 ? 2 : 3;
        if (bytes.length + hdr <= cap) { ver = v; break; }
      }
      if (!ver) return null;
      var spec = VER[ver], totalData = spec[2] * spec[3] + spec[4] * spec[5];
      var bits = [];
      function push(val, len) { for (var b = len - 1; b >= 0; b--) bits.push((val >> b) & 1); }
      push(4, 4); // Byte mode
      push(bytes.length, ver < 10 ? 8 : 16);
      bytes.forEach(function (b) { push(b, 8); });
      for (var t = 0; t < 4 && bits.length < totalData * 8; t++) bits.push(0);
      while (bits.length % 8) bits.push(0);
      var cw = [];
      for (var idx = 0; idx < bits.length; idx += 8) {
        var byteVal = 0;
        for (var b2 = 0; b2 < 8; b2++) byteVal = (byteVal << 1) | bits[idx + b2];
        cw.push(byteVal);
      }
      var pad = [0xEC, 0x11], pi = 0;
      while (cw.length < totalData) { cw.push(pad[pi & 1]); pi++; }
      // Split into RS blocks & interleave
      var blocks = [], ecBlocks = [], off = 0, g;
      for (g = 0; g < spec[2]; g++) { var bl = cw.slice(off, off + spec[3]); off += spec[3]; blocks.push(bl); ecBlocks.push(rsEncode(bl, spec[1])); }
      for (g = 0; g < spec[4]; g++) { var bl2 = cw.slice(off, off + spec[5]); off += spec[5]; blocks.push(bl2); ecBlocks.push(rsEncode(bl2, spec[1])); }
      var finalBits = [], maxD = Math.max(spec[3], spec[5]);
      for (var c = 0; c < maxD; c++) blocks.forEach(function (bl) { if (c < bl.length) for (var b3 = 7; b3 >= 0; b3--) finalBits.push((bl[c] >> b3) & 1); });
      for (var e = 0; e < spec[1]; e++) ecBlocks.forEach(function (ec) { for (var b4 = 7; b4 >= 0; b4--) finalBits.push((ec[e] >> b4) & 1); });

      var size = ver * 4 + 17;
      var mat = [], fn = [];
      for (var r = 0; r < size; r++) { mat.push(new Array(size).fill(0)); fn.push(new Array(size).fill(0)); }
      function setFn(r, c, v) { if (r >= 0 && r < size && c >= 0 && c < size) { mat[r][c] = v ? 1 : 0; fn[r][c] = 1; } }
      function finder(r0, c0) {
        for (var dr = -1; dr <= 7; dr++) for (var dc = -1; dc <= 7; dc++) {
          var on = (dr >= 0 && dr <= 6 && dc >= 0 && dc <= 6) && (dr === 0 || dr === 6 || dc === 0 || dc === 6 || (dr >= 2 && dr <= 4 && dc >= 2 && dc <= 4));
          setFn(r0 + dr, c0 + dc, on ? 1 : 0);
        }
      }
      finder(0, 0); finder(0, size - 7); finder(size - 7, 0);
      for (var k = 8; k < size - 8; k++) { setFn(6, k, (k & 1) === 0); setFn(k, 6, (k & 1) === 0); }
      var ap = spec[6];
      for (var a1 = 0; a1 < ap.length; a1++) for (var a2 = 0; a2 < ap.length; a2++) {
        var ar = ap[a1], ac = ap[a2];
        if ((ar < 9 && ac < 9) || (ar < 9 && ac > size - 10) || (ar > size - 10 && ac < 9)) continue;
        for (var dr2 = -2; dr2 <= 2; dr2++) for (var dc2 = -2; dc2 <= 2; dc2++) {
          setFn(ar + dr2, ac + dc2, Math.max(Math.abs(dr2), Math.abs(dc2)) !== 1);
        }
      }
      // Reserve format info + dark module
      for (var f = 0; f < 9; f++) { if (!fn[8][f]) setFn(8, f, 0); if (!fn[f][8]) setFn(f, 8, 0); }
      for (var f2 = 0; f2 < 8; f2++) { setFn(8, size - 1 - f2, 0); setFn(size - 1 - f2, 8, 0); }
      setFn(size - 8, 8, 1);
      if (ver >= 7) {
        var vb = versionBits(ver);
        for (var vi = 0; vi < 18; vi++) {
          var bit = (vb >> vi) & 1, vr = Math.floor(vi / 3), vc = size - 11 + (vi % 3);
          setFn(vr, vc, bit); setFn(vc, vr, bit);
        }
      }
      // Place data bits (mask 0: (r + c) % 2 === 0 — clean & fast)
      var mask = 0, bi = 0, up = true;
      for (var col = size - 1; col >= 1; col -= 2) {
        if (col === 6) col--;
        for (var step = 0; step < size; step++) {
          var row = up ? size - 1 - step : step;
          for (var dx = 0; dx < 2; dx++) {
            var cc = col - dx;
            if (fn[row][cc]) continue;
            var bitVal = bi < finalBits.length ? finalBits[bi++] : 0;
            if (((row + cc) & 1) === 0) bitVal ^= 1;
            mat[row][cc] = bitVal;
          }
        }
        up = !up;
      }
      // Write format bits
      var fb = formatBits(mask);
      for (var fi = 0; fi <= 5; fi++) setFn(8, fi, (fb >> (14 - fi)) & 1);
      setFn(8, 7, (fb >> 8) & 1); setFn(8, 8, (fb >> 7) & 1); setFn(7, 8, (fb >> 6) & 1);
      for (var fi2 = 9; fi2 < 15; fi2++) setFn(14 - fi2, 8, (fb >> (14 - fi2)) & 1);
      for (var fi3 = 0; fi3 < 8; fi3++) setFn(size - 1 - fi3, 8, (fb >> (14 - fi3)) & 1);
      for (var fi4 = 8; fi4 < 15; fi4++) setFn(8, size - 15 + fi4, (fb >> (14 - fi4)) & 1);
      return mat;
    }
    function svg(text) {
      var m = makeMatrix(text);
      if (!m) return '';
      var n = m.length, q = 3, dim = n + q * 2, d = '';
      for (var r = 0; r < n; r++) for (var c = 0; c < n; c++) if (m[r][c]) d += 'M' + (c + q) + ',' + (r + q) + 'h1v1h-1z';
      return '<svg viewBox="0 0 ' + dim + ' ' + dim + '" shape-rendering="crispEdges" role="img" aria-label="Scannable UPI payment QR code">' +
        '<rect width="' + dim + '" height="' + dim + '" fill="#FFFFFF"/>' + // theme-ok: QR white quiet zone
        '<path d="' + d + '" fill="#0F1A30"/></svg>'; // theme-ok: QR dark modules for mobile scanners
    }
    // Whether text fits the largest version drawn here (10-L, 271 bytes).
    function fits(text) {
      var top = VER[VER.length - 1];
      return utf8Bytes(String(text || '')).length + 3 <= top[2] * top[3] + top[4] * top[5];
    }
    return { svg: svg, fits: fits };
  })();

  // A payee name in Hindi is three bytes a letter and then percent-encoded, so
  // a long one pushes the UPI link past what a QR here can hold. The name, and
  // after it the note, are cut a letter at a time until it fits; the payment
  // address and the amount are never touched. '' when even that is not enough.
  function fitUpi(link) {
    link = String(link || '');
    if (!link || QR.fits(link)) return link;
    var q = link.indexOf('?');
    if (q < 0) return '';
    var parts = link.slice(q + 1).split('&');
    function build() { return link.slice(0, q + 1) + parts.join('&'); }
    ['pn', 'tn'].forEach(function (key) {
      for (var i = 0; i < parts.length; i++) {
        if (parts[i].indexOf(key + '=') !== 0) continue;
        var val;
        try { val = Array.from(decodeURIComponent(parts[i].slice(key.length + 1))); } catch (e) { val = []; }
        while (val.length > 1 && !QR.fits(build())) {
          val.pop();
          parts[i] = key + '=' + encodeURIComponent(val.join('').trim() || val[0]);
        }
      }
    });
    return QR.fits(build()) ? build() : '';
  }

  window.AltahaWealthPro = function (K) {
    var S = K.S, esc = K.esc, num = K.num, finite = K.finite, inr = K.inr, px = K.px, signed = K.signed,
        short = K.short, pct = K.pct, qty = K.qty, tone = K.tone, day = K.day, today = K.today,
        initials = K.initials, plural = K.plural, toast = K.toast, ic = K.ic, api = K.api, go = K.go,
        reload = K.reload, render = K.render, clients = K.clients, clientById = K.clientById, pv = K.pv,
        spark = K.spark, area = K.area, donut = K.donut, field = K.field, opt = K.opt, modal = K.modal,
        closeModal = K.closeModal, confirmModal = K.confirmModal, waLink = K.waLink, waNumber = K.waNumber,
        track = K.track, signedIn = K.signedIn, numv = K.numv, safeUrl = K.safeUrl, API = K.API;

    var PRO = {
      cycle: 'yearly',
      plans: null,
      models: null,
      modelsBusy: false,
      activeModelId: null,
      reb: null,
      rebBusy: false,
      deck: null
    };

    var DEFAULT_PLANS = [
      { id: 'solo', name: 'Solo', tagline: 'Start managing your first clients free', monthly_inr: 0, yearly_inr: 0,
        client_limit: 3, seat_limit: 0, white_label: false,
        features: ['Up to 3 active clients', 'Live NSE/BSE stocks + AMFI Mutual Fund NAVs', 'Profit-share, HWM & hurdle fee engine',
                   '1-Click Broker Excel & CAS PDF import', 'Client read-only portal & WhatsApp briefs'] },
      { id: 'advisor', name: 'Advisor', tagline: 'For independent RIAs, MFDs & sub-brokers', monthly_inr: 2499, yearly_inr: 24999,
        client_limit: 30, seat_limit: 2, white_label: false, popular: true,
        features: ['Up to 30 active clients · 2 team seats', 'GST Tax Invoice Studio + scannable UPI QR',
                   'Model Portfolios & 1-click multi-client rebalancer', 'Boardroom Mode executive client presentations',
                   'AI filing briefs, Tax-Loss Harvesting & X-Ray'] },
      { id: 'firm', name: 'Firm', tagline: 'Full white-label desk for wealth practices & PMS', monthly_inr: 6999, yearly_inr: 69999,
        client_limit: 150, seat_limit: 10, white_label: true,
        features: ['Up to 150 active clients · 10 team seats', 'White-Label Client Portal (your firm logo & brand)',
                   'White-Label PDF statements & GST invoices', 'Razorpay Payment Links inside client invoices',
                   'Role-based access (Viewer / Partner) & audit log'] },
      { id: 'enterprise', name: 'Enterprise', tagline: 'Multi-advisor desks & boutique PMS houses', monthly_inr: 14999, yearly_inr: 149999,
        client_limit: 300, seat_limit: 25, white_label: true,
        features: ['Up to 300 active clients · 25 team seats', 'Everything in Firm + white-glove onboarding',
                   'Dedicated JSON backups & multi-desk transfers', 'Priority support & custom billing workflows'] }
    ];

    var STATES = [
      ['', 'Select state (for CGST+SGST vs IGST)'], ['01', '01 · Jammu & Kashmir'], ['02', '02 · Himachal Pradesh'],
      ['03', '03 · Punjab'], ['04', '04 · Chandigarh'], ['05', '05 · Uttarakhand'], ['06', '06 · Haryana'],
      ['07', '07 · Delhi'], ['08', '08 · Rajasthan'], ['09', '09 · Uttar Pradesh'], ['10', '10 · Bihar'],
      ['19', '19 · West Bengal'], ['21', '21 · Odisha'], ['23', '23 · Madhya Pradesh'], ['24', '24 · Gujarat'],
      ['27', '27 · Maharashtra'], ['29', '29 · Karnataka'], ['30', '30 · Goa'], ['32', '32 · Kerala'],
      ['33', '33 · Tamil Nadu'], ['36', '36 · Telangana'], ['37', '37 · Andhra Pradesh']
    ];

    function isMf(sym) { return /^MF:/i.test(String(sym || '')); }

    /* ── 1 · Asset Mix Bar (Equities · Mutual Funds · Cash) ─────────────── */
    function assetMixBar(mix, light) {
      if (!mix) return '';
      var eq = num(mix.equity_pct), mf = num(mix.mf_pct), ca = num(mix.cash_pct);
      if (eq + mf + ca <= 0.1) return '';
      return '<div class="wdp-mix' + (light ? ' light' : '') + '" aria-label="Asset mix">' +
        '<div class="wdp-mix-bar">' +
          (eq > 0.2 ? '<i class="eq" style="width:' + eq.toFixed(1) + '%"></i>' : '') +
          (mf > 0.2 ? '<i class="mf" style="width:' + mf.toFixed(1) + '%"></i>' : '') +
          (ca > 0.2 ? '<i class="ca" style="width:' + ca.toFixed(1) + '%"></i>' : '') +
        '</div>' +
        '<div class="wdp-mix-leg">' +
          '<span><i class="eq"></i>Equities ' + eq.toFixed(0) + '%</span>' +
          (mf > 0.05 ? '<span><i class="mf"></i>Mutual Funds ' + mf.toFixed(0) + '%</span>' : '') +
          (ca > 0.05 ? '<span><i class="ca"></i>Cash ' + ca.toFixed(0) + '%</span>' : '') +
        '</div></div>';
    }

    /* ── 2 · Plan Pill in Desk Bar ──────────────────────────────────────── */
    function planPill() {
      var b = S.book && S.book.billing;
      if (!b || !b.plan_name) return '';
      var warn = b.clients_used >= b.client_limit && !b.demo;
      return '<button type="button" class="wdp-plan-pill' + (warn ? ' warn' : '') + '" data-act="pro-upgrade" title="Manage your Wealth Desk plan & usage">' +
        '<b>' + esc(b.plan_name) + '</b><span>' + b.clients_used + '/' + b.client_limit + '</span></button>';
    }

    /* ── 3 · Flagship B2B SaaS Landing Page + Interactive ROI Simulator ─── */
    function plansCardsHTML(isDesk) {
      var list = PRO.plans || DEFAULT_PLANS;
      var yr = PRO.cycle === 'yearly';
      var cur = (S.book && S.book.billing && S.book.billing.plan) || 'solo';
      return list.map(function (p) {
        var price = yr ? p.yearly_inr : p.monthly_inr;
        var per = price === 0 ? 'free forever' : yr ? '/ year (2 months free)' : '/ month';
        var cta;
        if (isDesk) {
          if (p.id === cur) cta = '<button type="button" class="wd-btn" disabled>Current plan</button>';
          else if (p.id === 'solo') cta = '<button type="button" class="wd-btn ghost" disabled>Starter tier</button>';
          else cta = '<button type="button" class="wd-btn ' + (p.popular ? 'primary' : '') + '" data-act="pro-checkout" data-plan="' + esc(p.id) + '">' + ic('spark') + 'Upgrade to ' + esc(p.name) + '</button>';
        } else {
          cta = p.id === 'solo'
            ? '<a class="wd-btn" href="signin.html?next=wealth.html">Start free (3 clients)</a>'
            : '<a class="wd-btn ' + (p.popular ? 'primary' : '') + '" href="signin.html?next=wealth.html">Start ' + esc(p.name) + ' ›</a>';
        }
        return '<article class="wdp-plan' + (p.popular ? ' pop' : '') + '">' +
          (p.popular ? '<span class="wdp-plan-badge">Most popular</span>' : '') +
          '<h3>' + esc(p.name) + '</h3>' +
          '<p class="wdp-plan-tag">' + esc(p.tagline) + '</p>' +
          '<div class="wdp-plan-amt"><b>' + (price === 0 ? '₹0' : esc(inr(price, 0))) + '</b><small>' + per + '</small></div>' +
          '<ul>' + p.features.map(function (f) { return '<li>' + ic('check') + '<span>' + esc(f) + '</span></li>'; }).join('') + '</ul>' +
          cta + '</article>';
      }).join('');
    }

    function landing() {
      var demoQr = QR.svg('upi://pay?pa=rahmanwealth@icici&pn=Rahman%20Wealth&am=15341.00&cu=INR&tn=Invoice%20RW-2026-27-001');
      return '<div class="wdp-land-wrap">' +
        '<section class="wd-land">' +
          '<div>' +
            '<span class="wdp-eyebrow">' + ic('spark') + 'Built for Indian RIAs, PMS desks, MFDs & sub-brokers</span>' +
            '<h1>Run your entire wealth practice. <em>From CAS import to GST invoice.</em></h1>' +
            '<p class="lede">Unify every client’s NSE/BSE stocks and AMFI Mutual Funds live. Import CDSL/NSDL CAS PDFs in one click, ' +
              'rebalance your whole book against model portfolios, present in Boardroom Mode, and collect profit-share or AUM fees with GST invoices and scannable UPI QR codes.</p>' +
            '<div class="wd-land-cta">' +
              '<a class="wd-btn primary" href="signin.html?next=wealth.html">' + ic('lock') + 'Start free (up to 3 clients)</a>' +
              '<a class="wd-btn" href="wealth.html?demo=1">' + ic('spark') + 'Explore live interactive demo</a>' +
            '</div>' +
            '<div class="wdp-trust">' +
              '<span>' + ic('check') + 'No credit card needed</span>' +
              '<span>' + ic('check') + '14,000+ AMFI Mutual Funds</span>' +
              '<span>' + ic('check') + 'SEBI-safe private ledger</span>' +
              '<span>' + ic('check') + '1-Click CDSL/NSDL CAS PDF</span>' +
            '</div>' +
          '</div>' +
          '<div class="wd-stage" aria-hidden="true">' +
            '<div class="wd-float f1 dark c-gold"><p class="wd-kick">Book value · Equities + AMFI MFs</p><p class="wd-big">₹7,62,56,240</p>' +
              '<div class="wd-hero-sub"><span class="wd-pill up">+₹1,24,800 today</span><span class="wd-pill">42 clients</span></div>' +
              assetMixBar({ equity_pct: 76, mf_pct: 19, cash_pct: 5 }) + '</div>' +
            '<div class="wd-float f2 c-rose"><div class="wd-card-top"><span class="wd-av">AK</span><span class="wd-card-n"><b>Ayesha Kapoor</b><small>AK-01 · 92% model aligned</small></span></div>' +
              '<div class="wd-card-v" style="margin-top:10px"><b>₹28.9 L</b><span class="ret up">+15.4%</span></div>' + spark([10, 12, 11, 14, 13, 16, 18, 17, 20, 22]) + '</div>' +
            '<div class="wd-float f3"><p class="wd-kick">GST Invoice · RW/2026-27/001</p>' +
              '<div style="display:flex;gap:12px;align-items:center;margin-top:8px">' +
                '<div style="flex:1"><ol class="wd-steps" style="margin:0">' +
                  '<li class="wd-step"><span><b>20% share</b><small>above 8% hurdle</small></span><span class="v">₹13,001</span></li>' +
                  '<li class="wd-step"><span><b>CGST + SGST</b><small>9% + 9%</small></span><span class="v">₹2,340</span></li>' +
                  '<li class="wd-step total"><span><b>Total due</b></span><span class="v">₹15,341</span></li></ol></div>' +
                '<div style="width:68px;flex-shrink:0">' + demoQr + '</div>' +
              '</div></div>' +
          '</div>' +
        '</section>' +

        '<section class="wdp-sim" data-pro-sim>' +
          '<div>' +
            '<h2>Calculate your practice revenue &amp; ROI</h2>' +
            '<p class="wdp-sim-sub">Slide to match your client book and see your projected annual fees — and how many Excel hours Wealth Desk gives back every month.</p>' +
            '<div class="wdp-sliders">' +
              '<label class="wdp-sl"><span>Active clients <b data-sim-v="clients">25</b></span><input type="range" min="3" max="150" step="1" value="25" data-sim="clients"></label>' +
              '<label class="wdp-sl"><span>Avg portfolio <b data-sim-v="avg">₹25 L</b></span><input type="range" min="5" max="200" step="5" value="25" data-sim="avg"></label>' +
              '<label class="wdp-sl"><span>Annual return <b data-sim-v="ret">16%</b></span><input type="range" min="8" max="26" step="1" value="16" data-sim="ret"></label>' +
              '<label class="wdp-sl"><span>Profit share <b data-sim-v="share">15%</b></span><input type="range" min="0" max="25" step="1" value="15" data-sim="share"></label>' +
              '<label class="wdp-sl" style="grid-column:1/-1"><span>Fixed advisory / AUM fee <b data-sim-v="fixed">0.5% / yr</b></span><input type="range" min="0" max="2" step="0.1" value="0.5" data-sim="fixed"></label>' +
            '</div>' +
          '</div>' +
          '<div class="wdp-sim-out">' +
            '<div><small>Projected annual practice fees</small><p class="wdp-sim-big" data-sim-out="rev">₹18,12,500</p></div>' +
            '<div class="wdp-sim-grid">' +
              '<div><small>Total AUM managed</small><b data-sim-out="aum">₹6.25 Cr</b></div>' +
              '<div><small>Hours saved vs Excel</small><b data-sim-out="hrs">37 hrs/mo</b></div>' +
            '</div>' +
            '<div class="wdp-sim-roi" data-sim-out="roi">Recommended: <b>Advisor (₹2,499/mo)</b> · pays for itself 60× over.</div>' +
          '</div>' +
        '</section>' +

        '<section>' +
          '<div class="wdp-price-head">' +
            '<div><h2>Simple B2B pricing in Rupees</h2><p>Start free with 3 clients. Upgrade as your practice scales — existing client data is never locked or deleted.</p></div>' +
            '<div class="wd-seg" role="group" aria-label="Billing cycle">' +
              '<button type="button" data-act="pro-cycle" data-v="monthly" class="' + (PRO.cycle === 'monthly' ? 'on' : '') + '">Monthly</button>' +
              '<button type="button" data-act="pro-cycle" data-v="yearly" class="' + (PRO.cycle === 'yearly' ? 'on' : '') + '">Yearly <span class="wdp-save-tag">Save 2 mo</span></button>' +
            '</div>' +
          '</div>' +
          '<div class="wdp-plans" data-pro-plans>' + plansCardsHTML(false) + '</div>' +
        '</section>' +

        '<div class="wd-feats">' +
          featCard('pulse', 'Equities + 14,000 AMFI Mutual Funds', 'Track NSE/BSE shares alongside live AMFI Direct & Regular Mutual Fund NAVs in one unified ledger, XIRR and Asset Mix.') +
          featCard('in', '1-Click CDSL / NSDL / MFCentral CAS PDF', 'Drop a client’s password-protected CAS PDF — decrypted strictly in memory, mapping stocks and mutual funds ready for review.') +
          featCard('bill', 'GST Tax Invoice Studio + Scannable UPI QR', 'Sequential GST invoices with auto CGST+SGST vs IGST split, Indian rupee words, SAC 997152, embedded UPI QR and Razorpay pay links.') +
          featCard('swap', 'Model Portfolios & 1-Click Rebalancer', 'Build Equity + MF target models, score every client’s alignment (0–100%), flag STCG/LTCG tax impact and send WhatsApp orders.') +
          featCard('spark', 'Boardroom Presentation Mode', 'One click turns any client’s portfolio into a 6-slide keyboard-driven executive review deck with live privacy blur.') +
          featCard('shield', 'White-Label Client Portal', 'Clients sign in to see their portfolio under your firm’s logo, tagline, GSTIN and registration — read-only, zero private notes.') +
        '</div>' +
      '</div>';
    }

    function featCard(icon, h, p) {
      return '<div class="wd-feat"><span class="ic">' + ic(icon) + '</span><h3>' + esc(h) + '</h3><p>' + esc(p) + '</p></div>';
    }

    function wireSim(root) {
      var box = (root || document).querySelector('[data-pro-sim]');
      if (!box || box._wired) return;
      box._wired = true;
      function update() {
        var n = +(box.querySelector('[data-sim=clients]') || {}).value || 25;
        var avgL = +(box.querySelector('[data-sim=avg]') || {}).value || 25;
        var ret = +(box.querySelector('[data-sim=ret]') || {}).value || 16;
        var share = +(box.querySelector('[data-sim=share]') || {}).value || 15;
        var fix = +(box.querySelector('[data-sim=fixed]') || {}).value || 0;
        var aum = n * avgL * 100000;
        var profit = aum * (ret / 100);
        var rev = profit * (share / 100) + aum * (fix / 100);
        var hrs = Math.round(n * 1.5);
        var tier = n <= 3 ? { name: 'Solo (₹0/mo)', yr: 0 }
          : n <= 30 ? { name: 'Advisor (₹2,499/mo)', yr: 24999 }
          : n <= 150 ? { name: 'Firm (₹6,999/mo)', yr: 69999 }
          : { name: 'Enterprise (₹14,999/mo)', yr: 149999 };
        box.querySelector('[data-sim-v=clients]').textContent = n;
        box.querySelector('[data-sim-v=avg]').textContent = avgL >= 100 ? '₹' + (avgL / 100).toFixed(avgL % 100 ? 1 : 0) + ' Cr' : '₹' + avgL + ' L';
        box.querySelector('[data-sim-v=ret]').textContent = ret + '%';
        box.querySelector('[data-sim-v=share]').textContent = share + '%';
        box.querySelector('[data-sim-v=fixed]').textContent = fix.toFixed(1) + '% / yr';
        box.querySelector('[data-sim-out=rev]').textContent = inr(rev, 0);
        box.querySelector('[data-sim-out=aum]').textContent = short(aum);
        box.querySelector('[data-sim-out=hrs]').textContent = hrs + ' hrs/mo';
        var mult = tier.yr > 0 ? Math.max(1, Math.round(rev / tier.yr)) : 0;
        box.querySelector('[data-sim-out=roi]').innerHTML = tier.yr === 0
          ? 'Recommended: <b>' + esc(tier.name) + '</b> — start managing up to 3 clients free.'
          : 'Recommended: <b>' + esc(tier.name) + '</b>' + (mult > 1 ? ' · pays for itself <b>' + mult + '×</b> over.' : '.');
      }
      box.addEventListener('input', update);
      update();
    }

    /* ── 4 · Live AMFI Mutual Fund Picker Modal ─────────────────────────── */
    function mfModal(c) {
      var picked = null, rowsCache = [], timer = null;
      modal({
        title: 'Add Indian Mutual Fund (AMFI)', color: c.color, wide: true, submit: ic('check') + 'Add mutual fund', noFocus: true,
        sub: 'Live NAVs across 14,000+ AMFI India schemes. Enter invested ₹ amount or units — the other calculates automatically.',
        body: '<div class="wdp-mf-search">' +
            '<input type="search" data-mf-q placeholder="Search Parag Parikh, HDFC Mid-Cap, UTI Nifty 50, ISIN or scheme code…" autocomplete="off">' +
            '<label class="wd-toggle" style="margin:0"><input type="checkbox" data-mf-dir checked> Direct plans only</label>' +
          '</div>' +
          '<div class="wdp-mf-list" data-mf-list><p class="wd-muted" style="padding:12px;margin:0">Loading popular AMFI schemes…</p></div>' +
          '<div class="wdp-mf-picked" data-mf-picked hidden></div>' +
          '<div class="wd-form">' +
            field('Invested amount (₹) <em>optional</em>', '<input name="mf_amt" inputmode="decimal" placeholder="e.g. 2,50,000">') +
            field('Units', '<input name="mf_units" inputmode="decimal" placeholder="e.g. 2958.58">', 'Auto-calculated if you enter invested ₹ amount.') +
            field('Purchase NAV (₹)', '<input name="mf_nav" inputmode="decimal" placeholder="Latest AMFI NAV">') +
            field('Purchase date', '<input name="mf_date" type="date" max="' + today() + '" value="' + today() + '">') +
            field('Note <em>optional</em>', '<input name="mf_note" maxlength="200" placeholder="SIP, lump sum, folio #…">', '', 'full') +
          '</div>',
        wire: function (form) {
          var qEl = form.querySelector('[data-mf-q]'), dirEl = form.querySelector('[data-mf-dir]');
          var listEl = form.querySelector('[data-mf-list]'), pickEl = form.querySelector('[data-mf-picked]');
          function drawList(rows) {
            rowsCache = rows || [];
            if (!rowsCache.length) { listEl.innerHTML = '<p class="wd-muted" style="padding:12px;margin:0">No mutual fund matched that search.</p>'; return; }
            listEl.innerHTML = rowsCache.map(function (r, i) {
              var on = picked && picked.symbol === r.symbol;
              return '<button type="button" class="wdp-mf-row' + (on ? ' on' : '') + '" data-mf-i="' + i + '">' +
                '<div><b>' + esc(r.name) + '</b><small>' + esc(r.amc) + ' · ' + esc(r.category) + ' · ' + esc(r.plan) + ' · ' + esc(r.symbol) + '</small></div>' +
                '<div class="nav"><b>' + esc(px(r.nav)) + '</b><small>' + esc(r.nav_date || 'AMFI NAV') + '</small></div></button>';
            }).join('');
          }
          function runSearch() {
            var q = qEl.value.trim(), dir = dirEl.checked ? '1' : '0';
            fetch(API + '/wealth/mf/search?q=' + encodeURIComponent(q) + '&direct=' + dir + '&limit=25')
              .then(function (r) { return r.ok ? r.json() : { rows: [] }; })
              .then(function (d) { drawList(d.rows || []); })
              .catch(function () { listEl.innerHTML = '<p class="wd-muted" style="padding:12px;margin:0">Could not reach AMFI search right now.</p>'; });
          }
          qEl.addEventListener('input', function () { clearTimeout(timer); timer = setTimeout(runSearch, 200); });
          dirEl.addEventListener('change', runSearch);
          listEl.addEventListener('click', function (e) {
            var b = e.target.closest && e.target.closest('[data-mf-i]');
            if (!b) return;
            picked = rowsCache[+b.dataset.mfI];
            pickEl.hidden = false;
            pickEl.innerHTML = '<span><b>' + esc(picked.name) + '</b> (' + esc(picked.symbol) + ')</span><b>NAV ' + esc(px(picked.nav)) + '</b>';
            form.mf_nav.value = String(picked.nav);
            var amt = +numv(form.mf_amt.value);
            if (amt > 0 && picked.nav > 0) form.mf_units.value = (amt / picked.nav).toFixed(4);
            drawList(rowsCache);
          });
          form.mf_amt.addEventListener('input', function () {
            var amt = +numv(form.mf_amt.value), nav = +numv(form.mf_nav.value);
            if (amt > 0 && nav > 0) form.mf_units.value = (amt / nav).toFixed(4);
          });
          form.mf_nav.addEventListener('input', function () {
            var amt = +numv(form.mf_amt.value), nav = +numv(form.mf_nav.value);
            if (amt > 0 && nav > 0) form.mf_units.value = (amt / nav).toFixed(4);
          });
          runSearch();
        },
        onSubmit: function (fd) {
          if (!picked) return Promise.reject(new Error('Pick a mutual fund scheme from the list first.'));
          var units = numv(fd.get('mf_units')), nav = numv(fd.get('mf_nav'));
          if (!(+units > 0)) return Promise.reject(new Error('Enter units or an invested ₹ amount.'));
          if (!(+nav > 0)) return Promise.reject(new Error('Enter the purchase NAV.'));
          return api('/wealth/clients/' + c.id + '/events', {
            method: 'POST',
            body: { events: [{ kind: 'buy', symbol: picked.symbol, qty: units, price: nav, on_date: fd.get('mf_date') || today(), note: fd.get('mf_note') || picked.name.slice(0, 120) }] }
          }).then(function (d) {
            track('wealth_mf_added', { symbol: picked.symbol });
            if (d.warning) toast(d.warning);
            return picked.name.slice(0, 42) + ' added to ' + c.name + '’s portfolio.';
          });
        }
      });
    }

    /* ── 5 · 1-Click CDSL / NSDL / MFCentral CAS PDF Importer ───────────── */
    function casBoxHTML(c) {
      return '<div class="wdp-cas-box" data-cas-box="' + c.id + '">' +
        '<div class="wdp-cas-head"><b>' + ic('file') + '1-Click CDSL / NSDL / MFCentral CAS PDF</b><span class="wdp-mf-pill">Equities + Mutual Funds</span></div>' +
        '<p class="wd-muted" style="margin:0;font-size:var(--fs-small)">Imports both Demat stocks and Direct/Regular Mutual Funds in one shot. Decrypted strictly in memory — your PDF and PAN password are never saved.</p>' +
        '<div class="wdp-cas-row">' +
          '<input type="file" data-cas-file accept=".pdf,application/pdf" aria-label="Choose CAS PDF">' +
          '<input type="password" data-cas-pw placeholder="PDF password (e.g. PAN in UPPERCASE)" autocomplete="off">' +
          '<button type="button" class="wd-btn primary sm" data-cas-go>' + ic('spark') + 'Read CAS PDF</button>' +
        '</div><p class="wd-err" data-cas-err role="status" style="margin:0"></p></div>';
    }

    function wireCasBox(form, c) {
      var box = form.querySelector('[data-cas-box]');
      if (!box || box._wired) return;
      box._wired = true;
      var fileEl = box.querySelector('[data-cas-file]'), pwEl = box.querySelector('[data-cas-pw]');
      var btn = box.querySelector('[data-cas-go]'), errEl = box.querySelector('[data-cas-err]');
      btn.addEventListener('click', function () {
        var f = fileEl.files && fileEl.files[0];
        if (!f) { errEl.textContent = 'Choose a CDSL, NSDL or MFCentral CAS PDF file first.'; return; }
        if (f.size > 8 * 1024 * 1024) { errEl.textContent = 'PDF is larger than 8 MB.'; return; }
        if (S.mode === 'demo') { toast('CAS PDF import is live once you sign in to your own desk.'); return; }
        errEl.style.color = 'var(--text-muted)';
        errEl.textContent = 'Decrypting and matching Equities + AMFI Mutual Funds…';
        btn.disabled = true;
        var reader = new FileReader();
        reader.onerror = function () { btn.disabled = false; errEl.style.color = ''; errEl.textContent = 'Could not read that file.'; };
        reader.onload = function () {
          var b64 = String(reader.result || '').split(',')[1] || '';
          api('/wealth/cas/parse', { method: 'POST', body: { pdf_base64: b64, password: pwEl.value || '', filename: f.name } })
            .then(function (res) {
              btn.disabled = false;
              var matched = (res.rows || []).map(function (r) {
                return { symbol: r.symbol, qty: r.qty, avg: r.avg, close: r.close, isin: r.isin, label: r.name || r.symbol, how: 'isin', candidates: [] };
              });
              var unm = (res.unmatched || []).map(function (u) {
                return { symbol: '', qty: u.qty, avg: u.close, close: u.close, isin: u.isin, label: u.name || u.isin, how: '', candidates: [] };
              });
              var allRows = matched.concat(unm);
              if (!allRows.length) throw new Error('No equity or mutual fund holdings were detected in this CAS PDF.');
              track('wealth_cas_imported', { equities: res.summary.equities, mfs: res.summary.mfs });
              toast('CAS read: ' + res.summary.equities + ' stocks + ' + res.summary.mfs + ' mutual funds.');
              K.reviewModal(c, { meta: { as_of: res.as_of, client: res.holder_name || '' }, rows: allRows, idx: { bySymbol: {} } });
            }).catch(function (e) {
              btn.disabled = false;
              errEl.style.color = '';
              errEl.textContent = (e && e.message) || 'Could not read this CAS PDF.';
            });
        };
        reader.readAsDataURL(f);
      });
    }

    /* ── 6 · Indian GST Tax Invoice Studio + Scannable UPI QR ───────────── */
    function invoiceHTML(inv) {
      var s = inv.seller || {}, b = inv.buyer || {}, a = inv.amounts || {};
      var logoImg = safeUrl(s.logo_url) ? '<img class="wdp-inv-logo" src="' + esc(safeUrl(s.logo_url)) + '" alt="">' : '';
      var taxRows = '';
      if (inv.tax_mode === 'IGST') {
        taxRows = '<div><span>IGST (' + num(a.gst_pct) + '%)</span><b>' + esc(inr(a.igst, 2)) + '</b></div>';
      } else if (inv.tax_mode === 'CGST+SGST') {
        var halfPct = (num(a.gst_pct) / 2).toFixed(1).replace(/\.0$/, '');
        taxRows = '<div><span>CGST (' + halfPct + '%)</span><b>' + esc(inr(a.cgst, 2)) + '</b></div>' +
                  '<div><span>SGST (' + halfPct + '%)</span><b>' + esc(inr(a.sgst, 2)) + '</b></div>';
      }
      var upiQr = fitUpi(inv.upi_link);
      var qrSvg = upiQr ? QR.svg(upiQr) : '';
      var qrPanel = qrSvg
        ? '<div class="wdp-qr-box">' + qrSvg + '<small>Scan with GPay · PhonePe · Paytm</small>' +
          '<span class="wdp-qr-vpa">' + esc(s.upi_id) + '</span></div>'
        : inv.upi_link
          ? '<div class="wd-panel" style="padding:12px"><small class="wd-muted">These UPI payment details are too long for a QR code. Clients can pay to ' + esc(s.upi_id || 'your UPI ID') + ' or use Pay via UPI App.</small></div>'
          : '<div class="wd-panel" style="padding:12px"><small class="wd-muted">Add your firm’s UPI ID in Desk → White-Label &amp; GST to embed a scannable UPI QR code on every invoice.</small></div>';

      return '<div class="wdp-inv">' +
        '<div class="wdp-inv-top">' +
          '<div class="wdp-inv-brand">' + logoImg + '<div>' +
            '<h4>' + esc(s.firm) + '</h4>' +
            '<p>' + esc(s.display_name) + (s.reg_short ? ' · ' + esc(s.reg_short) + (s.registration ? ' ' + esc(s.registration) : '') : '') + '</p>' +
            (s.address ? '<p>' + esc(s.address) + '</p>' : '') +
            (s.gstin ? '<p><b>GSTIN:</b> ' + esc(s.gstin) + (s.state_name ? ' (' + esc(s.state_name) + ' · ' + esc(s.state_code) + ')' : '') + '</p>' : '') +
          '</div></div>' +
          '<div class="wdp-inv-meta">' +
            '<small>' + (inv.tax_mode === 'NON_GST' ? 'INVOICE / BILL OF SUPPLY' : 'TAX INVOICE') + '</small>' +
            '<b>' + esc(inv.invoice_no) + '</b>' +
            '<div>Issued: ' + esc(day(inv.issued_on)) + '</div>' +
            '<div>Due: ' + esc(day(inv.due_on)) + '</div>' +
            '<div style="margin-top:6px"><span class="wd-pst ' + esc(inv.status) + '">' + esc(inv.status === 'nil' ? 'nothing due' : inv.status) + '</span>' +
              (inv.paid_on ? ' · ' + esc(day(inv.paid_on)) : '') + '</div>' +
          '</div>' +
        '</div>' +
        '<div class="wdp-inv-parties">' +
          '<div><small>Billed to</small><b>' + esc(b.name) + '</b>' +
            '<div>' + [b.code, b.city].filter(Boolean).map(esc).join(' · ') + '</div>' +
            (b.gstin ? '<div>GSTIN: ' + esc(b.gstin) + '</div>' : '') +
            (b.state_name ? '<div>Place of supply: ' + esc(b.state_name) + ' (' + esc(b.state_code) + ')</div>' : '') +
          '</div>' +
          '<div><small>Fee Agreement &amp; Period</small><b>' + esc(day(inv.period.start)) + ' → ' + esc(day(inv.period.end)) + '</b>' +
            '<div>' + esc(inv.period.terms_label || '') + '</div>' +
            '<div>SAC Code: ' + esc(inv.sac_code || '997152') + '</div>' +
          '</div>' +
        '</div>' +
        '<table class="wdp-inv-tbl"><thead><tr><th>Description</th><th>SAC</th><th>Amount</th></tr></thead><tbody>' +
          (inv.lines || []).map(function (ln) {
            return '<tr><td>' + esc(ln.description) + '</td><td>' + esc(ln.sac || inv.sac_code) + '</td><td>' + esc(inr(ln.amount, 2)) + '</td></tr>';
          }).join('') +
        '</tbody></table>' +
        '<div class="wdp-inv-foot">' +
          '<div>' +
            '<div class="wdp-inv-totals">' +
              '<div><span>Taxable value</span><b>' + esc(inr(a.subtotal, 2)) + '</b></div>' +
              taxRows +
              '<div class="grand"><span>Total Payable</span><b>' + esc(inr(a.total, 2)) + '</b></div>' +
            '</div>' +
            '<p class="wdp-inv-words">' + esc(a.in_words || '') + '</p>' +
            (s.footer_note ? '<p class="wd-note" style="margin-top:8px">' + esc(s.footer_note) + '</p>' : '') +
            (!s.white_label ? '<p class="wd-note" style="margin-top:6px">Generated via Altaha Wealth Desk · ' + esc(inv.disclaimer || '') + '</p>' : '') +
          '</div>' +
          qrPanel +
        '</div>' +
      '</div>';
    }

    function invoiceModal(sid) {
      var isDemo = S.mode === 'demo';
      var job = isDemo
        ? fetch(API + '/wealth/demo/invoice/' + encodeURIComponent(sid)).then(function (r) { if (!r.ok) throw new Error('Could not open sample invoice.'); return r.json(); })
        : api('/wealth/invoices/' + encodeURIComponent(sid));
      modal({
        title: 'GST Tax Invoice Studio', wide: true, cancel: 'Close', noFocus: true,
        body: '<div class="wd-skel"><i style="height:260px"></i></div>'
      });
      job.then(function (d) {
        var inv = d.invoice;
        if (!inv) throw new Error('Invoice unavailable.');
        track('wealth_invoice_opened', { invoice_no: inv.invoice_no, tax_mode: inv.tax_mode });
        var first = (inv.buyer.name || '').split(' ')[0] || 'there';
        var waMsg = 'Hi ' + first + ',\n\nPlease find your portfolio advisory invoice ' + inv.invoice_no +
          ' for ' + day(inv.period.start) + ' to ' + day(inv.period.end) + '.\n\n' +
          'Total payable: *' + inr(inv.amounts.total, 2) + '*\n' +
          (inv.seller.upi_id ? 'Pay via UPI: ' + inv.seller.upi_id + '\n' : '') +
          (inv.razorpay_link_url ? 'Or pay online: ' + inv.razorpay_link_url + '\n' : '') +
          '\nThank you,\n' + inv.seller.firm;
        var isManager = S.mode === 'desk' || S.mode === 'demo';
        var acts = '<div class="wdp-inv-acts">' +
          '<button type="button" class="wd-btn primary" data-inv-print>' + ic('print') + 'Print / Save PDF</button>' +
          (isManager ? '<a class="wd-btn wa" href="' + esc(waLink(waNumber(inv.buyer.phone), waMsg)) + '" target="_blank" rel="noopener noreferrer">' + ic('wa') + 'Send on WhatsApp</a>' : '') +
          (inv.upi_link ? '<a class="wd-btn" href="' + esc(inv.upi_link) + '">' + ic('rupee') + 'Pay via UPI App</a>' : '') +
          (inv.razorpay_link_url ? '<a class="wd-btn" href="' + esc(safeUrl(inv.razorpay_link_url)) + '" target="_blank" rel="noopener noreferrer">' + ic('share') + 'Razorpay Pay Link ↗</a>'
            : (isManager && inv.status === 'due' && !isDemo ? '<button type="button" class="wd-btn" data-inv-paylink="' + inv.settlement_id + '">' + ic('spark') + 'Create Razorpay Link</button>' : '')) +
        '</div>';
        modal({
          title: 'GST Tax Invoice · ' + esc(inv.invoice_no), wide: true, cancel: 'Done', noFocus: true,
          sub: (inv.demo ? 'Sample invoice preview · ' : '') + esc(inv.buyer.name) + ' · ' + esc(inr(inv.amounts.total, 2)),
          body: invoiceHTML(inv) + acts,
          wire: function (form) {
            var pbtn = form.querySelector('[data-inv-print]');
            if (pbtn) pbtn.addEventListener('click', function () {
              var pr = K.$('wd-print');
              if (!pr) return;
              pr.innerHTML = invoiceHTML(inv);
              document.body.classList.add('wd-printing');
              var done = function () { document.body.classList.remove('wd-printing'); window.removeEventListener('afterprint', done); };
              window.addEventListener('afterprint', done);
              setTimeout(function () { try { window.print(); } catch (e) {} setTimeout(done, 1500); }, 60);
            });
            var lbtn = form.querySelector('[data-inv-paylink]');
            if (lbtn) lbtn.addEventListener('click', function () {
              lbtn.disabled = true;
              api('/wealth/invoices/' + inv.settlement_id + '/paylink', { method: 'POST', body: {} })
                .then(function (res) {
                  if (res.url) { toast('Razorpay payment link ready!'); invoiceModal(sid); }
                  else { toast(res.message || 'Use the UPI QR code to accept payment.'); lbtn.disabled = false; }
                }).catch(function (e) { toast(e.message, true); lbtn.disabled = false; });
            });
          }
        });
      }).catch(function (e) {
        closeModal();
        toast((e && e.message) || 'Could not load invoice.', true);
      });
    }

    /* ── 7 · Model Portfolios & 1-Click Multi-Client Rebalancer ─────────── */
    function loadModels(force) {
      if (PRO.modelsBusy) return;
      if (PRO.models && !force) return;
      PRO.modelsBusy = true;
      var job = S.mode === 'demo'
        ? fetch(API + '/wealth/demo/models').then(function (r) { return r.ok ? r.json() : { models: [] }; })
        : api('/wealth/models');
      job.then(function (d) {
        PRO.models = d.models || [];
        PRO.modelsBusy = false;
        if (!PRO.activeModelId && PRO.models.length) PRO.activeModelId = PRO.models[0].id;
        if (S.view === 'models') {
          var el = K.$('wd-models-body');
          if (el) el.innerHTML = modelsBody();
        }
      }).catch(function () { PRO.modelsBusy = false; });
    }

    function runRebalance(modelId) {
      PRO.activeModelId = modelId;
      PRO.rebBusy = true;
      var el = K.$('wd-models-body');
      if (el) el.innerHTML = modelsBody();
      var job = S.mode === 'demo'
        ? fetch(API + '/wealth/demo/rebalance', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ model_id: modelId }) }).then(function (r) { return r.json(); })
        : api('/wealth/models/' + modelId + '/rebalance', { method: 'POST', body: {} });
      job.then(function (res) {
        PRO.reb = res;
        PRO.rebBusy = false;
        track('wealth_rebalance_run', { clients: res.summary.clients, orders: res.summary.total_orders });
        var box = K.$('wd-models-body');
        if (box) box.innerHTML = modelsBody();
      }).catch(function (e) {
        PRO.rebBusy = false;
        toast((e && e.message) || 'Could not compute rebalance.', true);
        var box = K.$('wd-models-body');
        if (box) box.innerHTML = modelsBody();
      });
    }

    function modelModal(existing) {
      var rows = (existing && existing.targets && existing.targets.length)
        ? existing.targets.map(function (t) { return { symbol: t.symbol, weight: t.weight, name: t.name || '' }; })
        : [{ symbol: 'MF:122639', weight: 20 }, { symbol: 'HDFCBANK', weight: 15 }, { symbol: 'RELIANCE', weight: 15 }, { symbol: 'TCS', weight: 15 }];
      function trHtml(r) {
        return '<tr data-mrow><td><input data-f="symbol" list="wd-syms" autocapitalize="characters" value="' + esc(r.symbol || '') + '" placeholder="TCS or MF:122639"></td>' +
          '<td><input data-f="weight" inputmode="decimal" value="' + esc(r.weight || '') + '" placeholder="%"></td>' +
          '<td><button type="button" class="wd-rowbtn" data-mdel aria-label="Remove">✕</button></td></tr>';
      }
      modal({
        title: existing ? 'Edit Model Portfolio' : 'Create Model Portfolio', wide: true, submit: ic('check') + 'Save model',
        sub: 'Combine NSE equities and AMFI Mutual Funds (MF:<code>). Any unallocated weight automatically stays as target Cash.',
        body: '<div class="wd-form">' +
            field('Model name', '<input name="m_name" required maxlength="60" value="' + esc(existing ? existing.name : '') + '" placeholder="e.g. Core India Compounders">') +
            field('Description <em>optional</em>', '<input name="m_desc" maxlength="200" value="' + esc(existing ? existing.description : '') + '" placeholder="Balanced large-cap + FlexiCap MF">') +
          '</div>' +
          '<div class="wd-table-wrap"><table class="wd-table wd-addrows"><thead><tr><th>Stock or MF:code</th><th>Target Weight %</th><th></th></tr></thead>' +
          '<tbody data-mrows>' + rows.map(trHtml).join('') + '</tbody></table></div>' +
          '<div class="wd-addbar"><button type="button" class="wd-btn sm" data-mmore>' + ic('plus') + 'Add security</button>' +
            '<span class="wd-muted" style="font-size:var(--fs-small)" data-msum></span></div>',
        wire: function (form) {
          var tb = form.querySelector('[data-mrows]'), sumEl = form.querySelector('[data-msum]');
          function recalc() {
            var tot = 0;
            tb.querySelectorAll('[data-f=weight]').forEach(function (i) { tot += (+numv(i.value) || 0); });
            var cash = Math.max(0, 100 - tot);
            sumEl.innerHTML = 'Invested: <b>' + tot.toFixed(1) + '%</b> · Target Cash: <b>' + cash.toFixed(1) + '%</b>' +
              (tot > 100.05 ? ' <span style="color:var(--loss)">(exceeds 100%)</span>' : '');
          }
          tb.addEventListener('input', recalc);
          form.querySelector('[data-mmore]').addEventListener('click', function () {
            tb.insertAdjacentHTML('beforeend', trHtml({ symbol: '', weight: '' }));
            recalc();
          });
          tb.addEventListener('click', function (e) {
            var b = e.target.closest && e.target.closest('[data-mdel]');
            if (!b) return;
            if (tb.querySelectorAll('tr[data-mrow]').length > 1) b.closest('tr').remove();
            recalc();
          });
          recalc();
        },
        onSubmit: function (fd, form) {
          var targets = [];
          form.querySelectorAll('tr[data-mrow]').forEach(function (tr) {
            var sym = String(tr.querySelector('[data-f=symbol]').value || '').trim().toUpperCase();
            var wt = +numv(tr.querySelector('[data-f=weight]').value);
            if (sym && wt > 0) targets.push({ symbol: sym, weight: wt });
          });
          if (!targets.length) return Promise.reject(new Error('Add at least one stock or mutual fund weight.'));
          var body = { name: fd.get('m_name'), description: fd.get('m_desc'), targets: targets };
          var url = existing ? '/wealth/models/' + existing.id : '/wealth/models';
          return api(url, { method: existing ? 'PUT' : 'POST', body: body }).then(function (d) {
            PRO.models = null; PRO.activeModelId = d.model.id; PRO.reb = null;
            loadModels(true);
            return 'Model portfolio saved.';
          });
        }
      });
    }

    function modelsBody() {
      if (!PRO.models) return '<div class="wd-skel"><i style="height:180px"></i><i style="height:220px"></i></div>';
      var list = PRO.models, canWrite = !(S.book && S.book.access && S.book.access.can_write === false);
      if (!list.length) {
        var tpls = K.emptyModelsTemplatesHTML ? K.emptyModelsTemplatesHTML() : '';
        return (tpls ? '<p class="wd-muted" style="margin:0 0 12px">Start in 1 click from your own clients’ holdings or pick an institutional starter template below:</p>' + tpls : '') +
          '<div class="wd-empty" style="margin-top:16px"><h3>Or build a custom Model Portfolio from scratch</h3>' +
          '<p>Define target weights across NSE stocks and AMFI Mutual Funds, then check every client’s drift and exact Buy/Sell orders in one click.</p>' +
          (canWrite ? '<button type="button" class="wd-btn primary" data-act="pro-model-new">' + ic('plus') + 'Create custom model</button>' : '') + '</div>';
      }
      var cards = '<div class="wdp-mod-grid">' + list.map(function (m) {
        var on = PRO.activeModelId === m.id;
        return '<article class="wdp-mod-card' + (on ? ' on' : '') + '">' +
          '<div><h3>' + esc(m.name) + '</h3>' + (m.description ? '<p>' + esc(m.description) + '</p>' : '') + '</div>' +
          '<div class="wdp-mod-tags">' + (m.targets || []).slice(0, 8).map(function (t) {
            return '<span>' + esc(t.symbol) + ' ' + num(t.weight).toFixed(0) + '%</span>';
          }).join('') + (m.cash_weight > 0.5 ? '<span>Cash ' + num(m.cash_weight).toFixed(0) + '%</span>' : '') + '</div>' +
          '<div class="wd-acts">' +
            '<button type="button" class="wd-btn primary sm" data-act="pro-rebalance" data-mid="' + m.id + '">' + ic('swap') + 'Run Rebalancer</button>' +
            (canWrite && !m.demo ? '<button type="button" class="wd-btn sm" data-act="pro-model-edit" data-mid="' + m.id + '">Edit</button>' +
              '<button type="button" class="wd-btn sm ghost danger" data-act="pro-model-del" data-mid="' + m.id + '">Delete</button>' : '') +
          '</div></article>';
      }).join('') + '</div>';

      var rebHtml = '';
      if (PRO.rebBusy) {
        rebHtml = '<div class="wd-skel"><i style="height:120px"></i><i style="height:180px"></i></div>';
      } else if (PRO.reb && PRO.reb.model && PRO.reb.model.id === PRO.activeModelId) {
        var r = PRO.reb, sm = r.summary || {};
        rebHtml = '<div class="wd-panel"><h3>Rebalance Plan · ' + esc(r.model.name) +
          ' <small>Avg alignment ' + sm.avg_alignment + '% · ' + plural(sm.total_orders, 'order') + ' across ' + plural(sm.clients, 'client') + '</small></h3>' +
          '<div class="wd-kpis" style="margin:12px 0">' +
            K.kpi('Book alignment', sm.avg_alignment + '%', 'L1 model overlap score', 'target', 'c-gold', 1) +
            K.kpi('Total buys', pv(esc(short(sm.total_buy))), 'Across underweight positions', 'up', 'c-green', 2) +
            K.kpi('Total sells / exits', pv(esc(short(sm.total_sell))), 'Trimming drift & off-model', 'down', 'c-rose', 3) +
            K.kpi('Orders ready', sm.total_orders, 'Min trade ₹' + Math.round(r.min_trade_inr || 2500).toLocaleString('en-IN'), 'swap', 'c-blue', 4) +
          '</div>' +
          '<div class="wdp-reb-list">' + (r.clients || []).map(function (rc, idx) {
            var ringCls = rc.alignment >= 80 ? 'hi' : rc.alignment >= 55 ? 'mid' : 'lo';
            var rows = (rc.trades || []).map(function (t) {
              return '<tr><td class="wd-sym"><b>' + esc(t.asset_class === 'mf' ? t.name : t.symbol) + '</b>' +
                (t.asset_class === 'mf' ? '<span class="wdp-mf-pill">MF</span>' : '') + '</td>' +
                '<td>' + t.current_wt.toFixed(1) + '%</td><td>' + t.target_wt.toFixed(1) + '%</td>' +
                '<td class="' + tone(-t.drift_pct) + '">' + (t.drift_pct > 0 ? '+' : '') + t.drift_pct.toFixed(1) + '%</td>' +
                '<td><span class="wdp-act-tag ' + esc(t.action) + '">' + esc(t.action) + '</span></td>' +
                '<td>' + (t.qty ? esc(qty(t.qty)) + (t.asset_class === 'mf' ? ' u' : '') : '—') + '</td>' +
                '<td class="pv">' + (t.est_val ? esc(inr(t.est_val, 0)) : '—') + '</td>' +
                '<td>' + (t.tax_hint ? '<span class="wdp-tax-hint">' + esc(t.tax_hint) + '</span>' : '<span class="wd-muted">—</span>') + '</td></tr>';
            }).join('');
            return '<details class="wdp-reb-card"' + (idx === 0 ? ' open' : '') + '>' +
              '<summary>' +
                '<div class="wdp-reb-left"><span class="wd-av sm c-' + esc(rc.color) + '">' + esc(initials(rc.name)) + '</span>' +
                  '<div><b class="pv">' + esc(rc.name) + '</b><small style="display:block;color:var(--text-muted)">' + esc(short(rc.value)) + ' · Cash ' + rc.cash_wt + '% (target ' + rc.target_cash_wt + '%)</small></div></div>' +
                '<div class="wdp-reb-right">' +
                  '<span class="wdp-score-ring ' + ringCls + '">' + rc.alignment + '% aligned</span>' +
                  '<span class="up pv">Buy ' + esc(short(rc.buy_total)) + '</span>' +
                  '<span class="dn pv">Sell ' + esc(short(rc.sell_total)) + '</span>' +
                  '<a class="wd-btn sm wa" href="' + esc(waLink(waNumber(rc.phone), rc.whatsapp)) + '" target="_blank" rel="noopener noreferrer" onclick="event.stopPropagation()">' + ic('wa') + 'WhatsApp Plan</a>' +
                '</div>' +
              '</summary>' +
              '<div class="wdp-reb-body"><div class="wd-table-wrap"><table class="wd-table"><thead><tr>' +
                '<th>Security</th><th>Now</th><th>Target</th><th>Drift</th><th>Action</th><th>Qty</th><th>Est. Value</th><th>Tax Hint</th>' +
              '</tr></thead><tbody>' + rows + '</tbody></table></div></div>' +
            '</details>';
          }).join('') + '</div></div>';
      } else {
        rebHtml = '<div class="wd-panel"><p class="wd-muted" style="margin:0">Click <b>Run Rebalancer</b> on any model above to score every client’s portfolio drift, exact shares/units to buy or sell, and STCG/LTCG tax warnings.</p></div>';
      }
      return cards + rebHtml;
    }

    function modelsView() {
      var canWrite = !(S.book && S.book.access && S.book.access.can_write === false);
      loadModels(false);
      return '<div class="wd-sec" style="margin-top:4px"><div><h2>Model Portfolios &amp; 1-Click Rebalancer</h2>' +
        '<p>Compare every client against your house Equity + Mutual Fund models, with exact share counts and STCG/LTCG tax alerts.</p></div>' +
        (canWrite ? '<button type="button" class="wd-btn primary" data-act="pro-model-new">' + ic('plus') + 'New model</button>' : '') + '</div>' +
        '<div id="wd-models-body">' + modelsBody() + '</div>';
    }

    /* ── 8 · White-Label Branding Studio & SaaS Subscription Panels ─────── */
    function settingsPanels() {
      var b = S.book || {}, desk = b.desk || {}, br = desk.branding || {}, bill = b.billing || null;
      var html = '';
      if (bill) {
        var pctUsed = Math.min(100, Math.round(100 * bill.clients_used / Math.max(1, bill.client_limit)));
        html += '<div class="wd-panel" style="margin-top:16px"><h3>Wealth Desk Plan &amp; Billing <small>' + esc(bill.plan_name) + ' tier</small></h3>' +
          '<div style="display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap">' +
            '<div style="flex:1;min-width:220px">' +
              '<b>' + bill.clients_used + ' of ' + bill.client_limit + ' active clients used</b>' +
              (bill.grandfathered ? ' <span class="wd-chip warn">Grandfathered · existing data always safe</span>' : '') +
              '<div class="wdp-meter' + (pctUsed >= 90 ? ' warn' : '') + '"><i style="width:' + pctUsed + '%"></i></div>' +
              '<small class="wd-muted">Team seats: ' + bill.seats_used + ' / ' + bill.seat_limit + ' · White-Label Portal: ' + (bill.white_label ? 'Included' : 'Available on Firm & Enterprise') + '</small>' +
            '</div>' +
            '<button type="button" class="wd-btn primary" data-act="pro-upgrade">' + ic('spark') + (bill.plan === 'solo' ? 'Upgrade plan' : 'Manage plan') + '</button>' +
          '</div></div>';
      }
      var stateOpts = STATES.map(function (st) { return opt(st[0], st[1], br.state_code || ''); }).join('');
      html += '<form class="wd-panel" style="margin-top:16px" data-pro-branding>' +
        '<h3>White-Label Branding, GST &amp; UPI Studio <small>for invoices, statements &amp; client portal</small></h3>' +
        '<div class="wd-form">' +
          field('Firm logo URL <em>optional</em>', '<input name="logo_url" type="url" maxlength="300" value="' + esc(br.logo_url || '') + '" placeholder="https://yourfirm.in/logo.png">', 'Must start with https://. Appears on invoices, Boardroom Mode &amp; client portal.') +
          field('Firm tagline <em>optional</em>', '<input name="tagline" maxlength="120" value="' + esc(br.tagline || '') + '" placeholder="Long-term Indian equity &amp; MF advisory">') +
          field('Your GSTIN <em>optional</em>', '<input name="gstin" maxlength="15" autocapitalize="characters" value="' + esc(br.gstin || '') + '" placeholder="27AABCR1234F1Z5">', 'Auto-detects your 2-digit GST state code.') +
          field('State (Place of Supply)', '<select name="state_code">' + stateOpts + '</select>', 'Same state = CGST+SGST; different state = IGST.') +
          field('SAC code', '<input name="sac_code" maxlength="12" value="' + esc(br.sac_code || '997152') + '" placeholder="997152">', '997152 = Portfolio &amp; financial advisory services.') +
          field('Invoice prefix', '<input name="invoice_prefix" maxlength="8" autocapitalize="characters" value="' + esc(br.invoice_prefix || 'INV') + '" placeholder="RW">', 'Numbers become RW/2026-27/001.') +
          field('Firm UPI ID (VPA) <em>for QR code</em>', '<input name="upi_id" maxlength="80" value="' + esc(br.upi_id || '') + '" placeholder="yourfirm@icici">', 'Embeds a live scannable UPI QR code on every GST invoice.') +
          field('UPI Payee Name', '<input name="upi_name" maxlength="80" value="' + esc(br.upi_name || '') + '" placeholder="Rahman Wealth Advisors">') +
          field('Office address <em>optional</em>', '<input name="address" maxlength="240" value="' + esc(br.address || '') + '" placeholder="Suite 1402, BKC, Mumbai 400051">', '', 'full') +
          field('Custom invoice / statement footer', '<input name="footer_note" maxlength="240" value="' + esc(br.footer_note || '') + '" placeholder="Thank you for your continued trust.">', '', 'full') +
        '</div>' +
        '<label class="wd-toggle" style="margin-top:10px"><input type="checkbox" name="white_label"' + (br.white_label ? ' checked' : '') + '> White-Label Client Portal &amp; Statements (show your firm brand prominently)</label>' +
        '<div class="wd-acts" style="margin-top:14px">' +
          '<button type="submit" class="wd-btn primary">' + ic('check') + 'Save branding &amp; GST profile</button>' +
          '<button type="button" class="wd-btn" data-act="pro-preview-portal">' + ic('eye') + 'Preview Client Portal</button>' +
          '<span class="wd-err" role="alert"></span>' +
        '</div></form>';
      return html;
    }

    function wireSettings(root) {
      var form = (root || document).querySelector('[data-pro-branding]');
      if (!form || form._wired) return;
      form._wired = true;
      form.addEventListener('submit', function (e) {
        e.preventDefault();
        var fd = new FormData(form), errEl = form.querySelector('.wd-err'), btn = form.querySelector('[type=submit]');
        errEl.textContent = ''; btn.disabled = true;
        var body = {
          logo_url: fd.get('logo_url'), tagline: fd.get('tagline'), gstin: fd.get('gstin'),
          state_code: fd.get('state_code'), sac_code: fd.get('sac_code'), invoice_prefix: fd.get('invoice_prefix'),
          upi_id: fd.get('upi_id'), upi_name: fd.get('upi_name'), address: fd.get('address'),
          footer_note: fd.get('footer_note'), white_label: fd.get('white_label') === 'on'
        };
        api('/wealth/branding', { method: 'PUT', body: body }).then(function () {
          track('wealth_branding_saved', { white_label: body.white_label });
          return reload('Firm branding & GST profile saved.');
        }).catch(function (err) {
          if (err && err.demo) toast(err.message);
          else errEl.textContent = (err && err.message) || 'Could not save branding.';
        }).then(function () { btn.disabled = false; });
      });
    }

    function upgradeModal() {
      function openDraw() {
        modal({
          title: 'Upgrade Altaha Wealth Desk', wide: true, cancel: 'Close', noFocus: true,
          sub: 'Scale your wealth practice with GST invoices, Model Rebalancer, team seats and full White-Label branding.',
          body: '<div style="display:flex;justify-content:flex-end;margin-bottom:12px">' +
              '<div class="wd-seg" role="group">' +
                '<button type="button" data-act="pro-cycle" data-v="monthly" class="' + (PRO.cycle === 'monthly' ? 'on' : '') + '">Monthly</button>' +
                '<button type="button" data-act="pro-cycle" data-v="yearly" class="' + (PRO.cycle === 'yearly' ? 'on' : '') + '">Yearly <span class="wdp-save-tag">Save 2 mo</span></button>' +
              '</div></div>' +
            '<div class="wdp-plans" data-pro-plans>' + plansCardsHTML(true) + '</div>' +
            '<p class="wd-note" style="margin-top:12px">Payments processed securely in INR via Razorpay (UPI, Cards, NetBanking). Your existing client records are always safe and exportable.</p>'
        });
      }
      if (!PRO.plans) {
        fetch(API + '/wealth/billing/plans').then(function (r) { return r.ok ? r.json() : null; }).then(function (d) {
          if (d && d.plans) PRO.plans = d.plans;
          openDraw();
        }).catch(openDraw);
      } else openDraw();
    }

    function loadRazorpaySdk() {
      if (window.Razorpay) return Promise.resolve();
      return new Promise(function (resolve, reject) {
        var s = document.createElement('script');
        s.src = 'https://checkout.razorpay.com/v1/checkout.js';
        s.onload = resolve;
        s.onerror = function () { reject(new Error('Could not load Razorpay checkout script.')); };
        document.head.appendChild(s);
      });
    }

    function startCheckout(planId) {
      if (S.mode === 'demo') { toast('Sign in to your own desk to upgrade plans.'); return; }
      api('/wealth/billing/checkout', { method: 'POST', body: { plan: planId, cycle: PRO.cycle } }).then(function (res) {
        if (res.mode !== 'razorpay') {
          toast(res.message || 'Upgrade interest noted.');
          return;
        }
        return loadRazorpaySdk().then(function () {
          var desk = (S.book && S.book.desk) || {};
          var rzp = new window.Razorpay({
            key: res.key_id, amount: res.amount_paise, currency: res.currency || 'INR',
            name: 'Altaha Wealth Desk', description: res.description, order_id: res.order_id,
            prefill: { name: desk.display_name || '' },
            handler: function (pay) {
              api('/wealth/billing/verify', {
                method: 'POST',
                body: { order_id: pay.razorpay_order_id, payment_id: pay.razorpay_payment_id,
                        signature: pay.razorpay_signature, plan: res.plan, cycle: res.cycle }
              }).then(function () {
                closeModal();
                track('wealth_plan_upgraded', { plan: res.plan, cycle: res.cycle });
                reload('Welcome to Wealth Desk ' + res.plan_name + '!');
              }).catch(function (e) { toast(e.message, true); });
            }
          });
          rzp.open();
        });
      }).catch(function (e) { toast((e && e.message) || 'Checkout could not start.', true); });
    }

    /* ── 9 · Branded Client Portal Banner + Live Preview ────────────────── */
    function portalBanner(p) {
      var d = p.desk || {}, br = d.branding || {};
      var logoImg = safeUrl(br.logo_url) ? '<img src="' + esc(safeUrl(br.logo_url)) + '" alt="">' : '';
      return '<div class="wdp-portal-banner">' +
        '<div class="wdp-portal-id">' + logoImg + '<div>' +
          '<b>' + esc(d.firm || d.display_name) + '</b>' +
          (br.tagline ? '<small style="display:block;color:var(--text-secondary)">' + esc(br.tagline) + '</small>' : '') +
          '<small style="color:var(--text-muted)">' + esc(d.display_name) + (d.reg_short ? ' · ' + esc(d.reg_short) + ' ' + esc(d.registration || '') : '') +
            ' · read-only portfolio view</small>' +
        '</div></div>' +
        '<button type="button" class="wd-btn sm ghost" data-act="pro-dismiss-portal" data-id="' + p.client.id + '">Hide this portfolio</button>' +
      '</div>';
    }

    function previewPortalModal() {
      var b = S.book || {}, d = b.desk || {}, br = d.branding || {};
      var sampleC = (b.clients || [])[0];
      var logoImg = safeUrl(br.logo_url) ? '<img class="wdp-inv-logo" src="' + esc(safeUrl(br.logo_url)) + '" alt="">' : '<span class="wd-mono" aria-hidden="true">' + esc((d.firm || d.display_name || 'W').charAt(0).toUpperCase()) + '</span>';
      modal({
        title: 'Client Portal Live Preview', wide: true, cancel: 'Close', noFocus: true,
        sub: 'This is the white-label header and read-only view your clients see when they sign in.',
        body: '<div class="wdp-portal-banner" style="margin-bottom:12px"><div class="wdp-portal-id">' + logoImg + '<div>' +
            '<b>' + esc(d.firm || d.display_name || 'Your Firm') + '</b>' +
            (br.tagline ? '<small style="display:block;color:var(--text-secondary)">' + esc(br.tagline) + '</small>' : '') +
            '<small style="color:var(--text-muted)">Managed by ' + esc(d.display_name || '') + (d.reg_short ? ' · ' + esc(d.reg_short) + ' ' + esc(d.registration || '') : '') + '</small>' +
          '</div></div><span class="wd-chip">Read-only · Private</span></div>' +
          (sampleC ? '<div class="wd-panel"><div style="display:flex;justify-content:space-between;align-items:baseline;flex-wrap:wrap;gap:10px">' +
            '<div><small class="wd-muted">Client portfolio</small><h3 style="margin:2px 0 0">' + esc(sampleC.name) + '</h3></div>' +
            '<div style="text-align:right"><b style="font-family:var(--font-display);font-size:var(--fs-h1)">' + esc(inr(sampleC.value, 0)) + '</b>' +
              '<div class="' + tone(sampleC.profit) + '">' + esc(signed(sampleC.profit, 0)) + ' (' + esc(pct(sampleC.profit_pct, 1)) + ')</div></div></div>' +
            assetMixBar(sampleC.asset_mix, true) + '</div>' : '<p class="wd-muted">Add a client to preview their live numbers here.</p>') +
          (br.footer_note ? '<p class="wd-note">' + esc(br.footer_note) + '</p>' : '')
      });
    }

    /* ── 10 · Boardroom Mode — Full-Screen 6-Slide Executive Deck ───────── */
    var SLIDES = ['Overview', 'Allocation', 'Holdings', 'Goal Plan', 'Tax Harvest', 'Fees & GST'];

    function openBoardroom(c) {
      if (!c) return;
      PRO.deck = { cid: c.id, slide: 0, priv: S.priv };
      track('wealth_boardroom_opened', { client_id: c.id });
      drawDeck();
    }

    function closeBoardroom() {
      var el = K.$('wd-deck');
      if (el) { el.hidden = true; el.innerHTML = ''; }
      PRO.deck = null;
    }

    function deckSlideHTML(c, idx) {
      var f = c.fee || {}, gv = c.goal_view || null, tx = c.tax || {};
      if (idx === 0) {
        return '<p class="wd-kick">Portfolio Review · ' + esc(day(S.book.as_of)) + '</p>' +
          '<h2 class="pv">' + esc(c.name) + '</h2>' +
          '<div class="wd-deck-kpis">' +
            '<div class="wd-deck-kpi"><small>Portfolio Value</small><b class="pv">' + esc(inr(c.value, 0)) + '</b></div>' +
            '<div class="wd-deck-kpi"><small>Net Profit</small><b class="pv ' + tone(c.profit) + '">' + esc(signed(c.profit, 0)) + '</b></div>' +
            '<div class="wd-deck-kpi"><small>Return / XIRR</small><b>' + esc(pct(c.profit_pct, 1)) + (c.xirr != null ? ' · ' + esc(pct(c.xirr, 1)) : '') + '</b></div>' +
            '<div class="wd-deck-kpi"><small>Capital Invested</small><b class="pv">' + esc(short(c.capital)) + '</b></div>' +
          '</div>' +
          assetMixBar(c.asset_mix, true) +
          '<div>' + area(c.spark && c.spark.values, c.spark && c.spark.dates, { light: true, label: c.name + ' value trend' }) + '</div>';
      }
      if (idx === 1) {
        return '<p class="wd-kick">Diversification</p><h2>Asset &amp; Sector Mix</h2>' +
          assetMixBar(c.asset_mix, true) +
          donut((c.sectors || []).map(function (s) { return { label: s.sector, value: s.value, color: s.sector === 'Cash' ? 'var(--border-strong)' : null }; }), short(c.value), 'total value');
      }
      if (idx === 2) {
        var top = (c.holdings || []).slice(0, 10);
        return '<p class="wd-kick">Portfolio Positions</p><h2>Top Equity &amp; Mutual Fund Holdings</h2>' +
          '<div class="wd-table-wrap"><table class="wd-table"><thead><tr><th>Security</th><th>Qty</th><th>Avg Cost</th><th>Live Price</th><th>Value</th><th>P&amp;L</th><th>Weight</th></tr></thead><tbody>' +
          top.map(function (h) {
            return '<tr><td class="wd-sym"><b>' + esc(h.asset_class === 'mf' ? (h.name || h.symbol) : h.symbol) + '</b>' +
              (h.asset_class === 'mf' ? '<span class="wdp-mf-pill">MF</span>' : '') + '</td>' +
              '<td>' + esc(qty(h.qty)) + '</td><td>' + esc(px(h.avg)) + '</td><td>' + (h.priced ? esc(px(h.ltp)) : '—') + '</td>' +
              '<td class="pv">' + esc(inr(h.value, 0)) + '</td><td class="' + tone(h.pnl) + ' pv">' + esc(signed(h.pnl, 0)) + ' (' + esc(pct(h.pnl_pct, 1)) + ')</td>' +
              '<td>' + (finite(h.weight) ? h.weight.toFixed(1) + '%' : '—') + '</td></tr>';
          }).join('') + '</tbody></table></div>';
      }
      if (idx === 3) {
        if (!gv) {
          return '<p class="wd-kick">Goal Trajectory</p><h2>No financial goal set yet</h2>' +
            '<p class="wd-muted">Set a target corpus and date on this client’s profile to track milestone progress and required CAGR during quarterly reviews.</p>';
        }
        return '<p class="wd-kick">Goal Trajectory</p><h2>' + esc(gv.name) + '</h2>' +
          '<div class="wd-deck-kpis">' +
            '<div class="wd-deck-kpi"><small>Current Value</small><b class="pv">' + esc(inr(c.value, 0)) + '</b></div>' +
            '<div class="wd-deck-kpi"><small>Target Corpus</small><b class="pv">' + esc(inr(gv.amount, 0)) + '</b></div>' +
            '<div class="wd-deck-kpi"><small>Progress</small><b>' + num(gv.pct).toFixed(0) + '%</b></div>' +
            '<div class="wd-deck-kpi"><small>Target Date</small><b>' + esc(day(gv.by)) + '</b></div>' +
          '</div>' +
          '<div class="wdp-meter" style="height:14px"><i style="width:' + Math.min(100, num(gv.pct)).toFixed(1) + '%"></i></div>' +
          '<p class="wd-muted">' + (gv.need_cagr != null ? 'Requires approximately <b>' + gv.need_cagr + '% annualised growth</b> to reach target on schedule.' : 'Target corpus reached!') + '</p>';
      }
      if (idx === 4) {
        var hv = tx.harvest || [];
        return '<p class="wd-kick">Indian Capital Gains &amp; Tax Planning</p><h2>Tax-Loss Harvest Opportunities</h2>' +
          '<div class="wd-deck-kpis">' +
            '<div class="wd-deck-kpi"><small>FY Short-Term Gains</small><b class="pv">' + esc(signed(tx.short || 0, 0)) + '</b></div>' +
            '<div class="wd-deck-kpi"><small>FY Long-Term Gains</small><b class="pv">' + esc(signed(tx.long || 0, 0)) + '</b></div>' +
            '<div class="wd-deck-kpi"><small>Unrealised Losses</small><b class="pv">' + esc(inr(tx.harvest_total || 0, 0)) + '</b></div>' +
            '<div class="wd-deck-kpi"><small>Est. Tax Saving</small><b class="pv up">' + esc(inr(tx.harvest_saving || 0, 0)) + '</b></div>' +
          '</div>' +
          (hv.length ? '<div class="wd-table-wrap"><table class="wd-table"><thead><tr><th>Holding</th><th>Qty</th><th>Term</th><th>Unrealised Loss</th></tr></thead><tbody>' +
            hv.slice(0, 8).map(function (h) {
              return '<tr><td><b>' + esc(h.symbol) + '</b></td><td>' + esc(qty(h.qty)) + '</td><td>' + esc((h.term || 'short').toUpperCase()) + '</td><td class="dn pv">' + esc(inr(h.loss, 0)) + '</td></tr>';
            }).join('') + '</tbody></table></div>'
            : '<p class="wd-muted">No material unrealised losses to harvest right now. All positions are healthy.</p>');
      }
      var lastStl = (c.settlements || [])[0];
      return '<p class="wd-kick">Transparent Billing</p><h2>Current Period Fee &amp; GST Invoice</h2>' +
        '<p class="wd-muted" style="margin:-8px 0 0">' + esc(c.terms_label || '') + '</p>' +
        '<ol class="wd-steps">' + (f.steps || []).map(function (s) {
          var v = s.unit === 'days' ? plural(s.value, 'day') : s.key === 'gain' ? signed(s.value) : inr(s.value);
          return '<li class="wd-step' + (s.key === 'total' ? ' total' : '') + '"><span><b>' + esc(s.label) + '</b><small>' + esc(s.formula) + '</small></span><span class="v pv">' + esc(v) + '</span></li>';
        }).join('') + '</ol>' +
        (lastStl ? '<div class="wd-acts"><button type="button" class="wd-btn primary" data-deck-inv="' + lastStl.id + '">' + ic('bill') + 'Open Latest GST Invoice &amp; UPI QR</button></div>' : '');
    }

    function drawDeck() {
      var d = PRO.deck, el = K.$('wd-deck');
      if (!d || !el) return;
      var c = clientById(d.cid);
      if (!c) { closeBoardroom(); return; }
      var desk = (S.book && S.book.desk) || {}, br = desk.branding || {};
      var logoImg = safeUrl(br.logo_url) ? '<img src="' + esc(safeUrl(br.logo_url)) + '" alt="">' : '';
      el.className = 'wd-deck' + (d.priv ? ' priv' : '');
      el.hidden = false;
      el.innerHTML =
        '<header class="wd-deck-top">' +
          '<div class="wd-deck-brand">' + logoImg + '<div><b>' + esc(desk.firm || desk.display_name || 'Wealth Desk') + '</b>' +
            '<small>' + esc(br.tagline || desk.reg_short || 'Executive Portfolio Review') + '</small></div></div>' +
          '<div class="wd-acts">' +
            '<button type="button" class="wd-btn sm" data-deck-priv>' + ic(d.priv ? 'eyeoff' : 'eye') + (d.priv ? 'Unblur' : 'Privacy Blur') + '</button>' +
            '<button type="button" class="wd-btn sm" data-deck-print>' + ic('print') + 'Print PDF</button>' +
            '<button type="button" class="wd-btn sm primary" data-deck-close>Exit (Esc)</button>' +
          '</div>' +
        '</header>' +
        '<div class="wd-deck-stage"><article class="wd-deck-slide">' + deckSlideHTML(c, d.slide) + '</article></div>' +
        '<footer class="wd-deck-bot">' +
          '<button type="button" class="wd-btn sm" data-deck-prev' + (d.slide === 0 ? ' disabled' : '') + '>' + ic('back') + 'Previous</button>' +
          '<div class="wd-deck-dots">' + SLIDES.map(function (nm, i) {
            return '<button type="button" data-deck-go="' + i + '" class="' + (d.slide === i ? 'on' : '') + '">' + (i + 1) + '. ' + nm + '</button>';
          }).join('') + '</div>' +
          '<button type="button" class="wd-btn sm primary" data-deck-next' + (d.slide === SLIDES.length - 1 ? ' disabled' : '') + '>Next ›</button>' +
        '</footer>';
      K.wireCharts(el);
    }

    document.addEventListener('click', function (e) {
      var t = e.target && e.target.closest ? e.target : null;
      if (!t || !PRO.deck) return;
      if (t.closest('[data-deck-close]')) { closeBoardroom(); return; }
      if (t.closest('[data-deck-priv]')) { PRO.deck.priv = !PRO.deck.priv; drawDeck(); return; }
      if (t.closest('[data-deck-print]')) { var c = clientById(PRO.deck.cid); if (c) K.printStatement(c, S.book.desk); return; }
      if (t.closest('[data-deck-prev]') && PRO.deck.slide > 0) { PRO.deck.slide--; drawDeck(); return; }
      if (t.closest('[data-deck-next]') && PRO.deck.slide < SLIDES.length - 1) { PRO.deck.slide++; drawDeck(); return; }
      var g = t.closest('[data-deck-go]');
      if (g) { PRO.deck.slide = +g.dataset.deckGo; drawDeck(); return; }
      var inv = t.closest('[data-deck-inv]');
      if (inv) { closeBoardroom(); invoiceModal(+inv.dataset.deckInv); }
    });

    document.addEventListener('keydown', function (e) {
      if (!PRO.deck) return;
      if (e.key === 'Escape') { closeBoardroom(); return; }
      if (e.key === 'ArrowRight' || e.key === ' ') { if (PRO.deck.slide < SLIDES.length - 1) { e.preventDefault(); PRO.deck.slide++; drawDeck(); } }
      if (e.key === 'ArrowLeft') { if (PRO.deck.slide > 0) { e.preventDefault(); PRO.deck.slide--; drawDeck(); } }
    });

    /* ── Action dispatcher for all Pro buttons ──────────────────────────── */
    function act(el, c) {
      var a = el.dataset.act;
      switch (a) {
        case 'pro-cycle':
          PRO.cycle = el.dataset.v === 'monthly' ? 'monthly' : 'yearly';
          K.segOn(el);
          document.querySelectorAll('[data-pro-plans]').forEach(function (box) {
            box.innerHTML = plansCardsHTML(!!box.closest('#wd-modal'));
          });
          return true;
        case 'pro-mf': closeModal(); if (c) mfModal(c); return true;
        case 'pro-invoice': invoiceModal(+el.dataset.sid); return true;
        case 'pro-boardroom': closeModal(); if (c) openBoardroom(c); return true;
        case 'pro-upgrade': upgradeModal(); return true;
        case 'pro-checkout': startCheckout(el.dataset.plan); return true;
        case 'pro-preview-portal': previewPortalModal(); return true;
        case 'pro-accept-portal':
          api('/wealth/shared/' + el.dataset.id + '/accept', { method: 'POST', body: {}, mine: true }).then(function () {
            (S.shared || []).forEach(function (x) {
              if (String(x.client.id) === String(el.dataset.id)) x.accepted = true;
            });
            toast('Portfolio invitation approved');
            render();
          }).catch(function (e) { toast((e && e.message) || 'Could not approve invitation'); });
          return true;
        case 'pro-dismiss-portal':
          confirmModal('Hide this shared portfolio?', 'This hides the portfolio from your view without deleting any of your manager’s records.', 'Hide portfolio', function () {
            return api('/wealth/shared/' + el.dataset.id + '/dismiss', { method: 'POST', body: {}, mine: true }).then(function () {
              S.shared = (S.shared || []).filter(function (x) { return String(x.client.id) !== String(el.dataset.id); });
              render();
              return false;
            });
          });
          return true;
        case 'pro-model-new': modelModal(null); return true;
        case 'pro-model-edit': {
          var m = (PRO.models || []).filter(function (x) { return String(x.id) === String(el.dataset.mid); })[0];
          if (m) modelModal(m);
          return true;
        }
        case 'pro-model-del':
          confirmModal('Delete this model portfolio?', 'Client holdings are not affected.', 'Delete model', function () {
            return api('/wealth/models/' + el.dataset.mid, { method: 'DELETE' }).then(function () {
              PRO.models = null; PRO.reb = null; loadModels(true); return 'Model portfolio deleted.';
            });
          });
          return true;
        case 'pro-rebalance': runRebalance(+el.dataset.mid); return true;
      }
      return false;
    }

    function after(root) {
      wireSim(root);
      wireSettings(root);
    }

    function runModelNow(modelId) {
      PRO.models = null;
      PRO.activeModelId = modelId;
      PRO.reb = null;
      go('models');
      loadModels(true);
      runRebalance(modelId);
    }

    return {
      isMf: isMf,
      assetMixBar: assetMixBar,
      planPill: planPill,
      landing: landing,
      mfModal: mfModal,
      casBoxHTML: casBoxHTML,
      wireCasBox: wireCasBox,
      invoiceModal: invoiceModal,
      modelsView: modelsView,
      runModelNow: runModelNow,
      settingsPanels: settingsPanels,
      portalBanner: portalBanner,
      openBoardroom: openBoardroom,
      act: act,
      after: after
    };
  };
  window.AltahaWealthPro.fitUpi = fitUpi;
})();
