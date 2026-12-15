/* Money Flow institutional & daily tape desk. Separate clocks; never infer buyer identity from delivery. */
(function(root, factory) {
  const desk = factory();
  if (typeof module === 'object' && module.exports) module.exports = desk;
  else root.AltahaFlowDesk = desk;
})(typeof window !== 'undefined' ? window : this, function() {
  'use strict';
  const esc = x => String(x ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const valid = Number.isFinite;
  const sum = xs => xs.length && xs.every(valid) ? xs.reduce((a, b) => a + b, 0) : null;
  const amount = x => valid(x) ? (x < 0 ? '−' : x > 0 ? '+' : '') + Math.abs(x).toLocaleString('en-IN', {maximumFractionDigits: 1}) : '—';
  const amount0 = x => valid(x) ? (x < 0 ? '−' : x > 0 ? '+' : '') + Math.round(Math.abs(x)).toLocaleString('en-IN') : '—';
  const tone = x => x > 0 ? 'positive' : x < 0 ? 'negative' : '';
  const ink = (x, suffix = '') => '<b class="' + tone(x) + '">' + amount(x) + (valid(x) ? suffix : '') + '</b>';
  const ink0 = (x, suffix = '') => '<b class="' + tone(x) + '">' + amount0(x) + (valid(x) ? suffix : '') + '</b>';
  const plain = (x, suffix) => valid(x) ? x.toLocaleString('en-IN', {maximumFractionDigits: 2}) + suffix : '—';
  const date = iso => iso ? new Date(iso + 'T00:00:00Z').toLocaleDateString('en-IN', {timeZone: 'UTC', day: 'numeric', month: 'short', year: 'numeric'}) : 'Unavailable';
  const shortDate = iso => iso ? new Date(iso + 'T00:00:00Z').toLocaleDateString('en-IN', {timeZone: 'UTC', day: 'numeric', month: 'short'}) : '—';
  const cards = d => (d.sectors || []).concat(d.unscored || []);
  const latest = (d, c) => c?.fpi?.period_end && c.fpi.period_end === d.fpi?.latest_period?.end ? c.fpi.latest_cr : null;
  const metric = (label, value) => '<div><small>' + esc(label) + '</small><strong>' + value + '</strong></div>';
  const button = (key, val, name, on = false) => '<button type="button" data-fd="' + key + '" data-val="' + esc(val) + '" aria-pressed="' + on + '">' + esc(name) + '</button>';
  const group = (label, html) => '<div class="fd-actions" role="group" aria-label="' + esc(label) + '">' + html + '</div>';
  const sector = c => '<button type="button" class="fd-link" data-sector="' + esc(c.slug) + '">' + esc(c.short) + ' ↗</button>';
  const head = (name, note, controls = '') => '<div class="fd-head"><div><h3>' + esc(name) + '</h3><p>' + esc(note) + '</p></div>' + controls + '</div>';
  const box = (key, content, extra = '') => '<section id="fd-' + key + '" class="fd-panel ' + extra + '">' + content + '</section>';
  const nothing = text => '<p class="fd-note">' + esc(text) + '</p>';
  const table = (headers, rows) => '<div class="fd-scroll"><table><thead><tr>' + headers.map(h => '<th scope="col">' + esc(h) + '</th>').join('') + '</tr></thead><tbody>' + rows.map(row => '<tr>' + row.map(x => '<td>' + x + '</td>').join('') + '</tr>').join('') + '</tbody></table></div>';

  function confClass(label) {
    const s = String(label || '').toLowerCase();
    if (s.includes('confirmed') || s.includes('leadership') || s.includes('double buying') || s.includes('tailwind') || s.includes('risk-on') || s.includes('bullish')) return 'fd-chip chip-in';
    if (s.includes('early') || s.includes('emerging') || s.includes('improving') || s.includes('handover') || s.includes('squeeze') || s.includes('covering') || s.includes('fpi-led')) return 'fd-chip chip-early';
    if (s.includes('diverg') || s.includes('hidden') || s.includes('caution') || s.includes('hedg')) return 'fd-chip chip-warn';
    if (s.includes('distrib') || s.includes('weak') || s.includes('double exit') || s.includes('headwind') || s.includes('bearish')) return 'fd-chip chip-out';
    return 'fd-chip chip-flat';
  }
  const badge = label => '<span class="' + confClass(label) + '">' + esc(label || 'Balanced') + '</span>';

  const WATCH_KEY = 'altaha-watchlist-v1';
  function watchedSet() {
    if (typeof window === 'undefined') return new Set();
    try {
      if (window.AltahaWatchlist?.symbols) return new Set(window.AltahaWatchlist.symbols().map(s => String(s).toUpperCase().replace(/\.NS$/, '')));
      const raw = JSON.parse(localStorage.getItem(WATCH_KEY) || '[]');
      return new Set((Array.isArray(raw) ? raw : []).map(s => String(s).toUpperCase().replace(/\.NS$/, '')));
    } catch { return new Set(); }
  }
  function toggleWatch(sym) {
    if (typeof window === 'undefined') return false;
    const clean = String(sym || '').toUpperCase().replace(/\.NS$/, '');
    if (!clean) return false;
    try {
      const cur = JSON.parse(localStorage.getItem(WATCH_KEY) || '[]');
      const arr = Array.isArray(cur) ? cur.map(s => String(s).toUpperCase().replace(/\.NS$/, '')) : [];
      const idx = arr.indexOf(clean);
      const added = idx < 0;
      if (added) arr.unshift(clean); else arr.splice(idx, 1);
      localStorage.setItem(WATCH_KEY, JSON.stringify(arr));
      if (window.AltahaWatchlist?.reload) window.AltahaWatchlist.reload();
      return added;
    } catch { return false; }
  }

  function spark(xs, label) {
    if (!xs || xs.length < 2 || !xs.every(valid)) return '';
    const lo = Math.min(...xs), span = Math.max(...xs) - lo;
    const pts = xs.map((x, i) => [i * 120 / (xs.length - 1), span ? 32 - 28 * (x - lo) / span : 18]);
    const path = 'M' + pts.map(([x, y]) => x.toFixed(1) + ' ' + y.toFixed(1)).join(' L');
    return '<svg class="fd-spark" viewBox="0 0 120 38" preserveAspectRatio="none" role="img" aria-label="' + esc(label + ' · ' + xs.join(', ')) + '"><path d="' + path + ' V38H0Z" fill="currentColor" opacity=".1"/><path d="' + path + '" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" fill="none"/></svg>';
  }

  function miniBars(xs, label) {
    if (!xs || !xs.length) return '<span class="fd-muted">—</span>';
    const max = Math.max(1, ...xs.map(v => Math.abs(valid(v) ? v : 0)));
    const W = 68, H = 24, step = W / xs.length, bw = Math.max(1.8, step - 1.2);
    const rects = xs.map((v, i) => {
      if (!valid(v) || v === 0) return '';
      const h = Math.max(1.5, Math.abs(v) / max * (H / 2 - 1.5));
      const y = v > 0 ? H / 2 - h : H / 2;
      return '<rect class="' + (v > 0 ? 'mb-in' : 'mb-out') + '" x="' + (i * step).toFixed(1) + '" y="' + y.toFixed(1) + '" width="' + bw.toFixed(1) + '" height="' + h.toFixed(1) + '" rx="1"/>';
    }).join('');
    return '<svg class="fd-minibars" viewBox="0 0 ' + W + ' ' + H + '" role="img" aria-label="' + esc(label) + '"><line x1="0" x2="' + W + '" y1="' + (H / 2) + '" y2="' + (H / 2) + '"/>' + rects + '</svg>';
  }

  function pressureBar(pct) {
    if (!valid(pct)) return '—';
    const clamped = Math.max(0, Math.min(100, pct));
    const cls = clamped >= 56 ? 'positive' : clamped <= 44 ? 'negative' : '';
    return '<div class="fd-pbar"><span class="' + cls + '">' + Math.round(clamped) + '%</span><i><b style="width:' + clamped.toFixed(0) + '%" class="' + cls + '"></b></i></div>';
  }

  function cashSummary(d, windowSize) {
    const days = d.market?.days || [], recent = days.slice(-windowSize);
    const totals = ['fii', 'dii'].map(k => sum(recent.map(r => r[k])));
    return totals.concat(sum(totals)).map((v, i) => {
      const points = days.slice(-20).map(r => i === 2 ? sum([r.fii, r.dii]) : r[['fii', 'dii'][i]]);
      return '<div class="fd-total ' + tone(v) + '"><span>' + ['FII · Foreign', 'DII · Domestic', 'Combined net'][i] + '</span><strong>' + amount(v) + '</strong><small>' + (v === null ? 'Incomplete' : v > 0 ? 'Net buying' : v < 0 ? 'Net selling' : 'Balanced') + '</small>' + spark(points, 'Net ₹ crore, last ' + points.length + ' recorded sessions') + '</div>';
    }).join('');
  }

  function clocksStrip(d) {
    const ins = d.insights || {};
    const cashDay = d.market?.latest?.date;
    const delivDay = ins.delivery_date;
    const fpiEnd = d.fpi?.latest_period?.end;
    const faoDay = ins.fao?.available ? ins.fao.date : null;
    const items = [
      ['Daily Delivery', delivDay ? date(delivDay) : 'Awaiting'],
      ['FII / DII Cash', cashDay ? date(cashDay) : 'Unavailable'],
      faoDay ? ['F&O OI', date(faoDay)] : null,
      ['NSDL FPI', fpiEnd ? date(fpiEnd) : 'Unavailable'],
    ].filter(Boolean);
    return '<div class="fd-clocks">' + items.map(([k, v]) => '<span><small>' + esc(k) + '</small><b>' + esc(v) + '</b></span>').join('') + '</div>';
  }

  function macroStrip(live) {
    const m = live?.macro;
    if (!m || !m.available || !(m.items || []).length) return '';
    return '<div class="fd-macro-bar">' +
      '<div class="fd-macro-head">' + badge(m.backdrop) + '<small>' + esc(m.note || '') + '</small></div>' +
      '<div class="fd-macro-items">' + m.items.map(x => {
        const val = (x.unit === '₹' || x.unit === '$') ? x.unit + plain(x.value, '') : plain(x.value, x.unit || '');
        const cls = x.favorable ? 'positive' : 'negative';
        return '<div class="fd-mpill"><small>' + esc(x.label) + '</small><b>' + esc(val) + '</b><em class="' + cls + '">' + esc(amount(x.chg_pct)) + '%</em></div>';
      }).join('') + '</div></div>';
  }

  function verdictCard(d, s) {
    const days = d.market?.days || [], n = days.length;
    const windows = [1, 5, 20, 60].filter(k => k <= n);
    const v = d.insights?.verdict;
    const live = s.live?.intraday;
    const livePill = live?.available
      ? '<span class="fd-live-pill">Live ' + esc(live.source || 'Dhan') + (valid(live.nifty_pct) ? ' · Nifty ' + amount(live.nifty_pct) + '%' : '') + '</span>'
      : '';
    const controls = '<div class="fd-controls-row">' +
      group('Recorded cash sessions', windows.map(k => button('cash', k, k + 'D', s.cash === k)).join('')) +
      '<button type="button" class="fd-share-btn" data-fd="shareCard" data-val="open">Share Card</button>' +
      '</div>';
    const topHead = '<div class="fd-head"><div><div class="fd-verdict-top"><span class="fd-tone-pill">' + esc(v?.tone || 'Daily Money Flow') + '</span>' + livePill + '<small>NSE cash · Provisional · ₹ crore · ' + date(days[n - 1]?.date) + '</small></div>' +
      (v?.headline ? '<p class="fd-headline">' + esc(v.headline) + '</p>' : '') + '</div>' + controls + '</div>';

    let actionGrid = '';
    if (v && (v.inflow_leaders?.length || v.outflow_leaders?.length)) {
      const renderItem = (r, isOut) => {
        const net = valid(r.net_5d_cr) ? ink0(r.net_5d_cr, ' Cr') : ink(r.rs_5d, '%');
        const sub = [
          valid(r.rs_5d) ? '5D vs Nifty ' + amount(r.rs_5d) + '%' : null,
          valid(r.deliv_surge_5d) ? r.deliv_surge_5d.toFixed(2) + '× deliv' : null,
          valid(r.share_shift_5d_bps) && Math.abs(r.share_shift_5d_bps) >= 5 ? (r.share_shift_5d_bps > 0 ? '+' : '−') + Math.abs(Math.round(r.share_shift_5d_bps)) + ' bps share' : null,
        ].filter(Boolean).join(' · ');
        return '<button type="button" class="fd-vrow ' + (isOut ? 'is-out' : 'is-in') + '" data-sector="' + esc(r.slug) + '">' +
          '<div><b>' + esc(r.short) + '</b><small>' + esc(sub || r.confluence || '') + '</small></div>' +
          '<div class="fd-vrow-r">' + net + badge(r.confluence) + '</div></button>';
      };
      const signals = (v.early_rotations || []).map(r => ({...r, _kind: 'early'}))
        .concat((v.divergences || []).map(r => ({...r, _kind: 'div'}))).slice(0, 3);
      const col3Body = signals.length
        ? signals.map(r => renderItem(r, r._kind === 'div')).join('')
        : '<div class="fd-vsummary">' +
            metric('5D Inflow sectors', String(v.inflow_sectors_5d ?? 0)) +
            metric('5D Outflow sectors', String(v.outflow_sectors_5d ?? 0)) +
            metric('Cap-tier leader', esc(d.cap_rotation?.leader || 'Balanced')) +
          '</div>' + nothing('Daily delivery flow and NSDL fortnightly FPI are currently aligned across leading sectors.');
      actionGrid = '<div class="fd-vgrid">' +
        '<div class="fd-vcol"><div class="fd-vcol-h positive">Money flowing IN · 5D tape</div>' + (v.inflow_leaders || []).map(r => renderItem(r, false)).join('') + '</div>' +
        '<div class="fd-vcol"><div class="fd-vcol-h negative">Money draining OUT · 5D tape</div>' + (v.outflow_leaders || []).map(r => renderItem(r, true)).join('') + '</div>' +
        '<div class="fd-vcol"><div class="fd-vcol-h">Early shifts & divergences</div>' + col3Body + '</div>' +
      '</div>';
    }
    return topHead + '<div class="fd-totals" aria-live="polite">' + cashSummary(d, s.cash) + '</div>' + actionGrid;
  }

  function overview(d, s) {
    const navItems = [
      ['verdict', 'Today'],
      ['daily', 'Daily sectors'],
      ['fao', 'F&O & MFs'],
      ['river', 'Money River'],
      ['pulse', 'Overview'],
      ['rotation', 'Sector rotation'],
      ['smart', 'Smart money'],
      ['history', 'History'],
      ['portfolio', 'My portfolio'],
      ['alerts', 'Alerts'],
    ];
    return clocksStrip(d) +
      '<div id="fd-macro">' + macroStrip(s.live) + '</div>' +
      '<nav class="fd-nav" aria-label="Money Flow sections">' + navItems.map(([k, v]) => button('jump', k, v, k === 'verdict')).join('') + '</nav>' +
      box('verdict', verdictCard(d, s), 'fd-verdict');
  }

  function stealthScatter(rows) {
    const pts = (rows || []).filter(r => valid(r.net_5d_pct_base) && valid(r.rs_5d));
    if (pts.length < 3) return '';
    const W = 760, H = 310, L = 52, R = 18, T = 22, B = 36;
    const xs = pts.map(r => r.net_5d_pct_base), ys = pts.map(r => r.rs_5d);
    const maxX = Math.max(15, ...xs.map(Math.abs)) * 1.15;
    const maxY = Math.max(1.5, ...ys.map(Math.abs)) * 1.18;
    const X = v => L + (v + maxX) / (2 * maxX) * (W - L - R);
    const Y = v => H - B - (v + maxY) / (2 * maxY) * (H - T - B);
    const cx = X(0), cy = Y(0);

    const placed = [];
    const sorted = pts.slice().sort((a, b) => (Math.abs(b.net_5d_pct_base) + Math.abs(b.rs_5d) * 5) - (Math.abs(a.net_5d_pct_base) + Math.abs(a.rs_5d) * 5));
    const dots = sorted.map(r => {
      const px = X(r.net_5d_pct_base), py = Y(r.rs_5d);
      const rad = Math.max(4.5, Math.min(10, 4.5 + ((r.deliv_surge_5d || 1) - 0.8) * 5));
      const cls = r.net_5d_pct_base >= 0 && r.rs_5d >= 0 ? 'q-in'
        : r.net_5d_pct_base >= 0 && r.rs_5d < 0 ? 'q-stealth'
        : r.net_5d_pct_base < 0 && r.rs_5d >= 0 ? 'q-trap' : 'q-out';
      const w = r.short.length * 6.2 + 8;
      let labelSvg = '';
      const tries = [
        [px + rad + 4, py + 3, 'start', px + rad + 3, px + rad + 4 + w, py - 8, py + 6],
        [px - rad - 4, py + 3, 'end', px - rad - 4 - w, px - rad - 3, py - 8, py + 6],
        [px, py - rad - 4, 'middle', px - w / 2, px + w / 2, py - rad - 16, py - rad - 2],
        [px, py + rad + 12, 'middle', px - w / 2, px + w / 2, py + rad + 2, py + rad + 16],
      ];
      for (const [lx, ly, anchor, x0, x1, y0, y1] of tries) {
        if (x0 < L || x1 > W - R || y0 < T || y1 > H - B) continue;
        if (!placed.some(b => x0 < b.x1 && x1 > b.x0 && y0 < b.y1 && y1 > b.y0)) {
          placed.push({x0, x1, y0, y1});
          labelSvg = '<text class="fd-qlab" x="' + lx.toFixed(1) + '" y="' + ly.toFixed(1) + '" text-anchor="' + anchor + '">' + esc(r.short) + '</text>';
          break;
        }
      }
      const tipText = r.short + ': 5D Net ' + amount0(r.net_5d_cr) + ' Cr (' + amount(r.net_5d_pct_base) + '% norm) · 5D Alpha ' + amount(r.rs_5d) + '% · Deliv ' + (valid(r.deliv_surge_5d) ? r.deliv_surge_5d.toFixed(2) + '×' : '—');
      return '<g class="fd-qdot ' + cls + '" data-sector="' + esc(r.slug) + '" role="button" tabindex="0" aria-label="' + esc(tipText) + '">' +
        '<title>' + esc(tipText) + '</title>' +
        '<circle cx="' + px.toFixed(1) + '" cy="' + py.toFixed(1) + '" r="' + rad.toFixed(1) + '"/>' +
        labelSvg + '</g>';
    }).join('');

    return '<div class="fd-stealth-wrap">' +
      '<div class="fd-subbar"><div><h4>Flow vs Price · Stealth Accumulation Map</h4><p>5D Delivery Money Flow intensity (horizontal) vs 5D Alpha against Nifty 50 (vertical). Bottom-right flags money entering before price breaks out; top-left flags hollow rallies.</p></div></div>' +
      '<svg class="fd-stealth-svg" viewBox="0 0 ' + W + ' ' + H + '" role="img" aria-label="Sector 5D delivery flow versus 5D alpha scatter plot">' +
        '<rect class="fd-qbg qbg-trap" x="' + L + '" y="' + T + '" width="' + (cx - L).toFixed(1) + '" height="' + (cy - T).toFixed(1) + '"/>' +
        '<rect class="fd-qbg qbg-in" x="' + cx.toFixed(1) + '" y="' + T + '" width="' + (W - R - cx).toFixed(1) + '" height="' + (cy - T).toFixed(1) + '"/>' +
        '<rect class="fd-qbg qbg-out" x="' + L + '" y="' + cy.toFixed(1) + '" width="' + (cx - L).toFixed(1) + '" height="' + (H - B - cy).toFixed(1) + '"/>' +
        '<rect class="fd-qbg qbg-stealth" x="' + cx.toFixed(1) + '" y="' + cy.toFixed(1) + '" width="' + (W - R - cx).toFixed(1) + '" height="' + (H - B - cy).toFixed(1) + '"/>' +
        '<line class="fd-qaxis" x1="' + cx.toFixed(1) + '" x2="' + cx.toFixed(1) + '" y1="' + T + '" y2="' + (H - B) + '"/>' +
        '<line class="fd-qaxis" x1="' + L + '" x2="' + (W - R) + '" y1="' + cy.toFixed(1) + '" y2="' + cy.toFixed(1) + '"/>' +
        '<text class="fd-qtag qtag-trap" x="' + (L + 8) + '" y="' + (T + 14) + '">HOLLOW RALLY · PRICE UP / FLOW OUT</text>' +
        '<text class="fd-qtag qtag-in" x="' + (W - R - 8) + '" y="' + (T + 14) + '" text-anchor="end">CONFIRMED BREAKOUT · FLOW IN + PRICE UP</text>' +
        '<text class="fd-qtag qtag-out" x="' + (L + 8) + '" y="' + (H - B - 8) + '">ACTIVE OUTFLOW</text>' +
        '<text class="fd-qtag qtag-stealth" x="' + (W - R - 8) + '" y="' + (H - B - 8) + '" text-anchor="end">STEALTH ACCUMULATION · MONEY IN EARLY</text>' +
        '<text class="fd-qfoot" x="' + (W - R) + '" y="' + (H - 8) + '" text-anchor="end">Stronger 5D Delivery Inflow →</text>' +
        '<text class="fd-qfoot" x="' + L + '" y="' + (H - 8) + '">← Delivery Outflow</text>' +
        '<text class="fd-qfoot" transform="translate(14 ' + (T + 4) + ') rotate(-90)" text-anchor="end">5D Alpha vs Nifty →</text>' +
        dots +
      '</svg></div>';
  }

  function dailyMatrix(d, s) {
    const raw = d.insights?.daily_sectors || [];
    const live = s.live?.intraday;
    const win = s.dailyWin || '5d';
    const hasLive = !!(live && live.available && (live.sectors || []).length);

    if (!raw.length && !hasLive) {
      return head('Daily sector money flow', 'Everyday delivery rupee flow, turnover share rotation, and price alpha across all NSE sectors.') +
        nothing('Daily delivery panels will populate this matrix on the next compute.');
    }

    const winBtns = [['1d', '1D'], ['5d', '5D'], ['20d', '20D']].concat(hasLive ? [['live', 'Live Today']] : []);

    if (win === 'live' && hasLive) {
      const controls = '<div class="fd-controls-row">' +
        group('Daily flow horizon', winBtns.map(([k, l]) => button('dailyWin', k, l, win === k)).join('')) + '</div>';
      const rows = live.sectors.map(r => [
        sector(r),
        ink(r.change_pct, '%'),
        ink(r.alpha_pct, '%'),
        pressureBar(r.above_vwap_pct),
        esc((r.adv ?? 0) + ' / ' + (r.dec ?? 0)),
        '₹' + plain(r.turnover_cr, ' Cr'),
        r.top_mover ? '<a class="fd-link" href="stock.html?ticker=' + encodeURIComponent(r.top_mover.symbol) + '">' + esc(r.top_mover.symbol) + ' ' + ink(r.top_mover.chg, '%') + '</a>' : '—',
      ]);
      return head('Live intraday sector pulse · ' + esc(live.source || 'Dhan'),
        'Live constituent quotes vs Nifty 50 (' + (valid(live.nifty_pct) ? amount(live.nifty_pct) + '%' : '—') + '). Above VWAP % measures intraday institutional buying control.', controls) +
        table(['Sector', 'Live 1D', 'Vs Nifty', 'Above VWAP', 'Adv / Dec', 'Live Turnover', 'Top Mover'], rows);
    }

    const filter = s.dailyFilter || 'all';
    const sortBy = s.dailySort || 'score';
    const netKey = win === '1d' ? 'net_1d_cr' : win === '20d' ? 'net_20d_cr' : 'net_5d_cr';
    const bpKey = win === '1d' ? 'buy_pressure_1d' : win === '20d' ? 'buy_pressure_20d' : 'buy_pressure_5d';
    const surgeKey = win === '1d' ? 'deliv_surge_1d' : 'deliv_surge_5d';
    const shiftKey = win === '1d' ? 'share_shift_1d_bps' : 'share_shift_5d_bps';
    const rsKey = win === '1d' ? 'rs_1d' : win === '20d' ? 'rs_1m' : 'rs_5d';

    let rows = raw.filter(r => {
      if (filter === 'all') return true;
      const cf = String(r.confluence || '').toLowerCase();
      if (filter === 'inflow') return cf.includes('confirmed') || cf.includes('improving');
      if (filter === 'early') return cf.includes('early');
      if (filter === 'divergence') return cf.includes('diverg');
      if (filter === 'distribution') return cf.includes('distrib') || cf.includes('weak');
      return true;
    });

    const valOf = (r, key) => valid(r[key]) ? r[key] : -Infinity;
    rows = rows.slice().sort((a, b) => {
      if (sortBy === 'net') return valOf(b, netKey) - valOf(a, netKey);
      if (sortBy === 'outflow') return (valid(a[netKey]) ? a[netKey] : Infinity) - (valid(b[netKey]) ? b[netKey] : Infinity);
      if (sortBy === 'surge') return valOf(b, surgeKey) - valOf(a, surgeKey);
      if (sortBy === 'share') return valOf(b, shiftKey) - valOf(a, shiftKey);
      if (sortBy === 'rs') return valOf(b, rsKey) - valOf(a, rsKey);
      return valOf(b, 'daily_score') - valOf(a, 'daily_score');
    });

    const winLabel = win === '1d' ? 'Today (1D)' : win === '20d' ? '20 Sessions' : '5 Sessions';
    const controls = '<div class="fd-controls-row">' +
      group('Daily flow horizon', winBtns.map(([k, l]) => button('dailyWin', k, l, win === k)).join('')) +
      '<select data-fd-choice="dailySort" aria-label="Sort daily sector flows">' +
        [['score', 'Daily score'], ['net', 'Biggest inflows'], ['outflow', 'Biggest outflows'], ['surge', 'Delivery surge'], ['share', 'Turnover share gain'], ['rs', 'Alpha vs Nifty']].map(([k, l]) => '<option value="' + k + '" ' + (sortBy === k ? 'selected' : '') + '>' + esc(l) + '</option>').join('') +
      '</select></div>';

    const filters = '<div class="fd-filter-pills" role="group" aria-label="Filter daily sector signal">' +
      [['all', 'All (' + raw.length + ')'], ['inflow', 'Inflow'], ['early', 'Early rotation'], ['divergence', 'Divergence'], ['distribution', 'Distribution']]
        .map(([k, l]) => button('dailyFilter', k, l, filter === k)).join('') + '</div>';

    const bodyRows = rows.map(r => {
      const ds = valid(r.daily_score) ? Math.round(r.daily_score) : null;
      const scoreCell = ds === null ? '—' : '<span class="fd-score-pill ' + (ds >= 62 ? 'in' : ds <= 38 ? 'out' : 'mid') + '">' + ds + '</span>';
      const shift = r[shiftKey];
      const shiftStr = valid(shift) ? '<b class="' + tone(shift) + '">' + (shift > 0 ? '+' : shift < 0 ? '−' : '') + Math.abs(Math.round(shift)) + ' bps</b>' : '—';
      const surge = r[surgeKey];
      const surgeStr = valid(surge) ? '<b class="' + (surge >= 1.2 ? 'positive' : surge <= 0.8 ? 'negative' : '') + '">' + surge.toFixed(2) + '×</b>' : '—';
      const brStr = valid(r.breadth_pct) ? Math.round(r.breadth_pct) + '%' + (valid(r.breadth_delta_5d) && Math.abs(r.breadth_delta_5d) >= 1 ? ' <small class="' + tone(r.breadth_delta_5d) + '">(' + amount0(r.breadth_delta_5d) + ')</small>' : '') : '—';
      return [
        sector(r) + '<small class="fd-sub-cell">' + esc(r.quadrant || '—') + (r.streak_days ? ' · ' + (r.streak_days > 0 ? '+' + r.streak_days + 'd' : '−' + Math.abs(r.streak_days) + 'd') : '') + '</small>',
        scoreCell,
        ink0(r[netKey], ' Cr'),
        pressureBar(r[bpKey]),
        surgeStr,
        shiftStr,
        ink(r[rsKey], '%'),
        brStr,
        miniBars(r.spark_20d, r.short + ' 20-session daily net delivery flow'),
        ink0(r.fpi_latest_cr, ' Cr'),
        badge(r.confluence),
      ];
    });

    const delivNote = d.insights?.delivery_date ? 'Updated to ' + date(d.insights.delivery_date) + ' · ' : '';
    return head('Daily sector money flow · ' + winLabel,
      delivNote + 'Net delivery flow = delivered ₹ Cr in advancing stocks minus declining stocks. Turnover shift measures how much of NSE’s daily cash pie rotated into each sector vs its 20-session norm.', controls) +
      filters +
      (bodyRows.length
        ? table(['Sector', 'Score', 'Net (' + win.toUpperCase() + ')', 'Buy %', 'Deliv ×', 'Share', 'Vs Nifty', '>50DMA', '20D Tape', 'FPI', 'Verdict'], bodyRows)
        : nothing('No sectors match this filter right now.')) +
      stealthScatter(raw);
  }

  function faoSection(d, s) {
    const fao = (s.live?.fao?.available ? s.live.fao : d.insights?.fao) || {};
    const mf = d.insights?.mf_flows || {};
    let faoHtml = '';
    if (fao.available && fao.fii) {
      const f = fao.fii, cl = fao.client || {}, di = fao.dii || {}, pr = fao.pro || {};
      const lp = Math.max(0, Math.min(100, f.idx_long_pct ?? 50));
      const histPts = (fao.history || []).map(x => x.fii_long_pct);
      faoHtml = box('fao-card',
        head('F&O institutional positioning',
          'NSE Participant-wise Open Interest · ' + date(fao.date) + ' · ' + fao.sessions + ' sessions tracked',
          '<div class="fd-controls-row">' + badge(fao.zone) + badge(fao.regime) + '</div>') +
        '<p class="fd-fao-note">' + esc(fao.note || '') + '</p>' +
        '<div class="fd-fao-meter">' +
          '<div class="fd-fao-mhead"><span>FII Index Futures Long %</span><strong>' + plain(lp, '%') + (valid(f.long_pct_chg_1d) ? ' <small class="' + tone(f.long_pct_chg_1d) + '">(' + amount(f.long_pct_chg_1d) + ' pts 1D)</small>' : '') + '</strong></div>' +
          '<div class="fd-fao-track"><span class="z-short" style="width:22%"></span><span class="z-mid" style="width:53%"></span><span class="z-long" style="width:25%"></span><i class="fd-fao-pin" style="left:' + lp.toFixed(1) + '%"></i></div>' +
          '<div class="fd-fao-ticks"><span>0% Extreme Short (&lt;22%)</span><span>50% Neutral</span><span>Crowded Long (&gt;75%) 100%</span></div>' +
        '</div>' +
        '<div class="fd-fao-grid">' +
          '<div class="fd-fcard"><small>FII Index Futures</small><strong>' + ink0(f.idx_net) + '</strong><span>' + (valid(f.idx_chg_1d) ? '1D ' + amount0(f.idx_chg_1d) + ' contracts' : 'Net contracts') + '</span>' + spark(histPts, 'FII Index Futures Long %') + '</div>' +
          '<div class="fd-fcard"><small>FII Stock Futures</small><strong>' + ink0(f.stk_net) + '</strong><span>' + plain(f.stk_long_pct, '% long') + (valid(f.stk_chg_1d) ? ' · 1D ' + amount0(f.stk_chg_1d) : '') + '</span></div>' +
          '<div class="fd-fcard"><small>FII Index Options</small><strong>Calls ' + ink0(f.call_net) + '</strong><span>Puts ' + ink0(f.put_net) + '</span></div>' +
          '<div class="fd-fcard"><small>Client · DII · Pro (Idx Long %)</small><strong>Retail ' + plain(cl.idx_long_pct, '%') + '</strong><span>DII ' + plain(di.idx_long_pct, '%') + ' · Pro ' + plain(pr.idx_long_pct, '%') + '</span></div>' +
        '</div>');
    } else {
      faoHtml = box('fao-card',
        head('F&O institutional positioning', 'NSE Participant-wise Open Interest (Client, DII, FII, Pro)') +
        nothing('F&O positioning loads from NSE participant OI files on the evening run or live pulse check.'));
    }

    let mfHtml = '';
    if (mf.available && (mf.rows || []).length) {
      const pills = '<div class="fd-mf-tags">' +
        (mf.double_buying?.length ? '<div><small>Double Buying (FPI + MF)</small><b>' + esc(mf.double_buying.join(', ')) + '</b></div>' : '') +
        (mf.domestic_handover?.length ? '<div><small>Domestic Handover (MF absorbing FPI)</small><b>' + esc(mf.domestic_handover.join(', ')) + '</b></div>' : '') +
        (mf.double_exit?.length ? '<div><small>Double Exit</small><b>' + esc(mf.double_exit.join(', ')) + '</b></div>' : '') +
      '</div>';
      mfHtml = box('mf',
        head('Domestic Mutual Funds vs FPIs',
          'Month-over-month allocation shift across ' + mf.matched_amcs + ' matched AMCs (' + shortDate(mf.prev_month) + ' → ' + shortDate(mf.latest_month) + ') paired with NSDL FPI flows.') +
        pills +
        table(['Sector', 'MF Weight', 'MF Shift', 'MF Δ (₹ Cr)', 'FPI (3F ₹ Cr)', 'Tug-of-War'], mf.rows.slice(0, 14).map(r => [
          sector(r),
          plain(r.mf_weight_pct, '%'),
          '<b class="' + tone(r.mf_shift_bps) + '">' + (r.mf_shift_bps > 0 ? '+' : r.mf_shift_bps < 0 ? '−' : '') + Math.abs(Math.round(r.mf_shift_bps)) + ' bps</b>',
          ink0(r.mf_delta_cr, ' Cr'),
          ink0(r.fpi_sum3_cr, ' Cr'),
          badge(r.tug),
        ])));
    }
    return '<div id="fd-fao">' + faoHtml + mfHtml + '</div>';
  }

  // Aggregate the small tails separately so all six displayed streams reconcile.
  function streams(heat, i, expanded) {
    const rows = (heat.rows || []).map(r => ({...r, value: r.cells[i]?.net_cr})).filter(r => valid(r.value));
    const split = [1, -1].map(sign => rows.filter(r => sign * r.value > 0).sort((a, b) => Math.abs(b.value) - Math.abs(a.value)));
    const limits = [Math.max(3, 6 - split[1].length), Math.max(3, 6 - split[0].length)];
    return {known: rows.length, groups: split.map((xs, k) => {
      const limit = limits[k];
      if (expanded || xs.length <= limit) return xs;
      const tail = xs.slice(limit - 1);
      return xs.slice(0, limit - 1).concat({short: 'Other ' + (k ? 'outflows' : 'inflows') + ' (' + tail.length + ')', value: sum(tail.map(r => r.value))});
    })};
  }

  function dailyStreams(dailyRows, key, expanded) {
    const rows = (dailyRows || []).map(r => ({short: r.short, slug: r.slug, value: r[key]})).filter(r => valid(r.value) && r.value !== 0);
    const split = [1, -1].map(sign => rows.filter(r => sign * r.value > 0).sort((a, b) => Math.abs(b.value) - Math.abs(a.value)));
    const limits = [Math.max(3, 6 - split[1].length), Math.max(3, 6 - split[0].length)];
    return {known: rows.length, totalRows: (dailyRows || []).length, groups: split.map((xs, k) => {
      const limit = limits[k];
      if (expanded || xs.length <= limit) return xs;
      const tail = xs.slice(limit - 1);
      return xs.slice(0, limit - 1).concat({short: 'Other ' + (k ? 'outflows' : 'inflows') + ' (' + tail.length + ')', value: sum(tail.map(r => r.value))});
    })};
  }

  function river(d, s) {
    const mode = s.riverMode || 'fpi';
    const hasDaily = (d.insights?.daily_sectors || []).length > 0;
    const modePicker = hasDaily ? group('Money River source',
      [['fpi', 'FPI Fortnight'], ['d5', 'Daily 5D'], ['d1', 'Today 1D'], ['d20', 'Daily 20D']]
        .map(([k, l]) => button('riverMode', k, l, mode === k)).join('')) : '';

    let groups, known, totalRows, subtitle, extraControls = '', insight = '', footNote = '';

    if (mode === 'fpi') {
      const heat = d.heatmap || {}, periods = heat.periods || [], i = s.period, p = periods[i];
      if (!p) return head('Money River', 'Awaiting the first NSDL report.', modePicker);
      const res = streams(heat, i, s.expanded);
      groups = res.groups; known = res.known; totalRows = (heat.rows || []).length;
      subtitle = 'FPI equity · ₹ crore · ' + date(p.start) + ' – ' + date(p.end);
      extraControls = group('NSDL fortnight', button('period', -1, '‹') + '<select data-fd-choice="fortnight" aria-label="NSDL period">' + periods.map((t, j) => '<option value="' + j + '" ' + (i === j ? 'selected' : '') + '>' + date(t.end) + '</option>').join('') + '</select>' + button('period', 1, '›') + button('replay', 0, s.playing ? 'Pause' : 'Replay', s.playing));
      const changes = (heat.rows || []).map(r => ({name: r.short, now: r.cells[i]?.net_cr, prior: r.cells[i - 1]?.net_cr}))
        .filter(r => valid(r.now) && valid(r.prior)).map(r => ({...r, delta: r.now - r.prior}))
        .sort((a, b) => Math.abs(b.delta) - Math.abs(a.delta));
      const shift = changes[0];
      insight = shift && shift.delta ? '<div class="fd-shift"><span>Largest fortnight shift</span> ' + esc(shift.name) + ' · ' + ink(shift.prior) + ' → ' + ink(shift.now) + ' Cr</div>' : '';
      footNote = 'Width reflects size in this fortnight. Net excludes non-sector rows. Select any sector for daily flow, FPI history, and stocks.';
    } else {
      const key = mode === 'd1' ? 'net_1d_cr' : mode === 'd20' ? 'net_20d_cr' : 'net_5d_cr';
      const label = mode === 'd1' ? 'Today (1D)' : mode === 'd20' ? 'Last 20 sessions' : 'Last 5 sessions';
      const res = dailyStreams(d.insights?.daily_sectors || [], key, s.expanded);
      groups = res.groups; known = res.known; totalRows = res.totalRows;
      subtitle = 'Daily delivery tape · Net ₹ crore · ' + label + ' · To ' + date(d.insights?.delivery_date);
      footNote = 'Delivered ₹ Cr in advancing stocks minus declining stocks across NSE bhavcopy constituents. Select any sector to drill down.';
    }

    const controls = '<div class="fd-river-controls">' + modePicker + extraControls + '</div>';
    const title = head('Money River', subtitle, controls);
    const shown = groups.flat(), n = shown.length;
    const totals = groups.map(rows => sum(rows.map(x => x.value)) ?? 0);
    if (!n) return title + nothing(known ? 'No non-zero reported flows.' : 'No sector data for this period.');

    const peak = Math.max(...shown.map(r => Math.abs(r.value))), height = n * 52;
    let start = 0, paths = '', labels = '', sums = '';
    groups.forEach((rows, k) => {
      if (!rows.length) return;
      const centre = (start + rows.length / 2) * 52;
      let y = centre - (Math.abs(totals[k]) / peak * 41 + 3 * (rows.length - 1)) / 2;
      const color = k ? 'var(--flow-outhead)' : 'var(--flow-inhead)';
      sums += '<div style="grid-row:span ' + rows.length + '"><small style="color:' + color + '">' + (k ? 'Outflows' : 'Inflows') + '</small><strong>' + amount0(totals[k]) + '</strong></div>';
      rows.forEach(r => {
        const h = Math.max(2, Math.abs(r.value) / peak * 41), end = (start + 0.5) * 52 - h / 2;
        const path = 'M0 ' + y + ' C175 ' + y + ' 211 ' + end + ' 400 ' + end + ' v' + h + ' C211 ' + (end + h) + ' 175 ' + (y + h) + ' 0 ' + (y + h) + 'Z';
        const line = 'M0 ' + (y + h / 2) + ' C175 ' + (y + h / 2) + ' 211 ' + (end + h / 2) + ' 400 ' + (end + h / 2);
        paths += '<g data-band="' + start + '"><path d="' + path + '" fill="url(#fd-r' + k + ')"/><path d="M0 ' + y + 'v' + h + ' M400 ' + end + 'v' + h + '" stroke="' + color + '" stroke-width="4"/>' +
          (h > 3 ? '<path class="fd-current" d="' + line + '" fill="none" pathLength="100" stroke="' + color + '" stroke-width="1.5" stroke-dasharray="6 94" style="animation-delay:' + Math.min(400, start * 45) + 'ms;animation-direction:' + (k ? 'reverse' : 'normal') + '"/>' : '') + '</g>';
        labels += '<button type="button" data-stream="' + start + '" ' + (r.slug ? 'data-sector="' + esc(r.slug) + '"' : 'data-fd="expand"') + '><span>' + esc(r.short) + '</span>' + ink0(r.value) + '</button>';
        y += h + 3; start++;
      });
    });

    return title + '<div class="fd-streams" style="--rows:' + n + '"><div class="fd-sums">' + sums + '</div><div class="fd-water"><svg viewBox="0 0 400 ' + height + '" preserveAspectRatio="none" aria-hidden="true"><defs>' +
      ['var(--flow-in)', 'var(--flow-out)'].map((color, k) => '<linearGradient id="fd-r' + k + '"><stop stop-color="' + color + '" stop-opacity=".35"/><stop offset="1" stop-color="' + color + '" stop-opacity=".92"/></linearGradient>').join('') +
      '</defs>' + paths + '</svg></div><div class="fd-names">' + labels + '</div></div><div class="fd-foot"><span>' + known + ' of ' + totalRows + ' reported rows · Net ' + ink0(sum(totals), ' Cr') + '</span>' +
      (n > 6 || shown.some(r => !r.slug) ? button('expand', 0, s.expanded ? 'Show biggest flows' : 'Show all flows') : '') + '</div>' +
      insight + '<small>' + esc(footNote) + '</small>';
  }

  function pulse(d) {
    const m = d.insights?.sentiment, score = m?.score, brief = d.insights?.brief;
    const bands = ['Strong distribution', 'Distribution', 'Neutral', 'Accumulation', 'Strong accumulation'];
    const trend = (d.insights?.trend || []).map(r => r.score).concat(score);
    const dial = '<div class="fd-gauge"><svg viewBox="0 0 200 114" role="img" aria-label="Sentiment ' + (score ?? 'unavailable') + ' out of 100">' +
      ['var(--dial-sell)', 'var(--dial-weak)', 'var(--dial-mid)', 'var(--dial-firm)', 'var(--dial-buy)'].map((v, i) => '<path d="M16 100A84 84 0 0 1 184 100" pathLength="100" fill="none" stroke="' + v + '" stroke-width="13" stroke-dasharray="19 81" stroke-dashoffset="' + (-i * 20) + '"/>').join('') +
      (valid(score) ? '<circle cx="16" cy="100" r="7" fill="var(--mf-ink)" stroke="var(--mf-card)" stroke-width="3" style="transform-origin:100px 100px;transform:rotate(' + score * 1.8 + 'deg)"/>' : '') +
      '<text x="100" y="94" text-anchor="middle" font-family="var(--font-display)" font-size="48" fill="currentColor">' + (score ?? '—') + '</text></svg><b>' + (valid(score) ? bands[Math.min(4, Math.floor(score / 20))] : 'Insufficient coverage') + '</b>' + spark(trend, 'Sentiment, recorded snapshots') + '</div>';
    const bars = m?.parts?.length ? '<div class="fd-sent-bars">' + m.parts.map(x => {
      const v = valid(x.value) ? Math.max(0, Math.min(100, x.value)) : null;
      return '<div class="fd-sbar"><span>' + esc(x.label) + '</span><i><b style="width:' + (v ?? 0).toFixed(0) + '%"></b></i><em>' + (v === null ? '—' : Math.round(v)) + '</em></div>';
    }).join('') + '</div>' : '';
    const method = '<details><summary>How the index works' + (m ? ' · ' + m.coverage + '% coverage' : '') + '</summary>' +
      (m ? table(['Input', 'Weight', 'Score'], m.parts.map(x => [esc(x.label), x.weight + '%', plain(x.value, '')])) : '') +
      nothing('Experimental, 0–100. Pressure measures five-session net buying relative to absolute net flows. Acceleration compares five and twenty sessions. Breadth counts positive sectors and actively accumulating stocks. Both cash series and 70% weight coverage are required.') + '</details>';
    const briefLines = brief?.lines?.length ? brief.lines : ['The next evening snapshot will populate this brief.'];
    const copyBtn = d.insights?.morning_brief?.text ? '<button type="button" data-fd="copyBrief" data-val="1">Copy brief</button>' : '';
    return '<div class="fd-pair">' + box('pulse', head('Institutional sentiment', 'Participation composite · 0–100') + dial + bars + method) +
      box('brief', head(brief?.ai ? 'AI-curated daily brief' : 'Daily brief', brief?.ai ? 'Verified facts selected by ' + brief.model : 'Key takeaways across cash, daily delivery tape & NSDL FPI', copyBtn) +
      '<ul class="fd-facts">' + briefLines.map(line => '<li>' + esc(line) + '</li>').join('') + '</ul>' +
      nothing('Index closes · ' + date(d.insights?.index_date) + '   /   Delivery · ' + date(d.insights?.delivery_date))) + '</div>';
  }

  function battle(d, s) {
    const days = (d.market?.days || []).slice(-s.cash);
    const f = sum(days.map(r => r.fii)), b = sum(days.map(r => r.dii)), v = Math.abs(f) + Math.abs(b);
    const complete = valid(f) && valid(b);
    const text = !complete ? 'Incomplete figures' : !v ? 'Both flows flat' : f < 0 && b > 0 ? 'Domestic buying covered ' + Math.round(100 * b / -f) + '% of foreign selling' : f > 0 && b < 0 ? 'Foreign buying covered ' + Math.round(100 * f / -b) + '% of domestic selling' : f * b === 0 ? 'One side flat' : f > 0 ? 'Both groups bought' : 'Both groups sold';
    const leaders = ['fii', 'dii'].map(k => {
      const known = days.filter(x => valid(x[k])).sort((a, b) => a[k] - b[k]);
      return [k.toUpperCase(), ...[known.at(-1), known[0]].map(x => x ? ink(x[k]) + ' · ' + date(x.date) : '—')];
    });
    return head('FII vs DII', text, group('Comparison period', [1, 5, 20, 60].filter(n => n <= (d.market?.days?.length || 0)).map(n => button('cash', n, n + 'D', n === s.cash)).join(''))) +
      '<div class="fd-foot"><span>FII ' + ink(f, ' Cr') + '</span><span>DII ' + ink(b, ' Cr') + '</span></div>' +
      (complete && v ? '<div class="fd-bar"><i style="width:' + 100 * Math.abs(f) / v + '%"></i></div>' + nothing('Share of absolute net activity · FII ' + Math.round(100 * Math.abs(f) / v) + '% / DII ' + (100 - Math.round(100 * Math.abs(f) / v)) + '% · ' + days.length + ' recorded session' + (days.length === 1 ? '' : 's')) : '') +
      (days.length > 1 ? table(['₹ crore', 'Highest net', 'Lowest net'], leaders) : '');
  }

  function signal(d, c) {
    const flow = latest(d, c), rs = c.rs?.rs_1m;
    if (!valid(flow) || !valid(rs) || flow === 0 || rs === 0) return 'Inconclusive';
    if (flow > 0 && c.quadrant === 'Improving') return 'Emerging';
    if (flow > 0 && rs > 0) return 'Leadership';
    if (flow < 0 && rs > 0) return 'Hidden weakness';
    if (flow < 0 && rs < 0) return 'Distribution';
    return 'Inflow, price lagging';
  }

  function radar(d, s) {
    const choices = ['All', 'Emerging', 'Leadership', 'Hidden weakness', 'Distribution', 'Inflow, price lagging', 'Inconclusive'];
    const dailyMap = new Map((d.insights?.daily_sectors || []).map(r => [r.slug, r]));
    const list = cards(d).filter(c => !s.signal || signal(d, c) === choices[s.signal]);
    return head('Smart money radar', 'Pairs daily delivery tape with latest NSDL fortnight and one-month relative strength vs Nifty 50.',
      '<select aria-label="Sector signal" data-fd-choice="signal">' + choices.map((x, i) => '<option value="' + i + '" ' + (i === s.signal ? 'selected' : '') + '>' + esc(x) + '</option>').join('') + '</select>') +
      (list.length ? table(['Sector', '5D Tape · ₹ Cr', 'FPI · ₹ Cr', 'Vs Nifty · 1M', 'Rotation', 'Signal'], list.map(c => {
        const dm = dailyMap.get(c.slug);
        return [sector(c), ink0(dm?.net_5d_cr), ink0(latest(d, c)), ink(c.rs?.rs_1m, ' pts'), esc(c.quadrant || '—'), badge(signal(d, c))];
      })) : nothing('No sectors meet this combination.')) +
      nothing('Emerging pairs inflows with improving momentum. Leadership pairs inflows with outperformance. Hidden weakness flags outflows despite price strength. Distribution pairs outflows with underperformance.');
  }

  function detector(d, s) {
    const isDist = s.screen === 'dist';
    const distList = d.insights?.distribution || [];
    const allLeaders = d.insights?.leaders || [];
    const watched = watchedSet();

    // Find a sector rival for 1-click Battle launch
    const peerOf = r => {
      const same = allLeaders.find(x => x.slug === r.slug && x.symbol !== r.symbol);
      if (same) return same.symbol;
      const c = cards(d).find(x => x.slug === r.slug);
      const top = (c?.top_stocks || []).find(x => x.symbol !== r.symbol);
      return top ? top.symbol : 'NIFTYBEES';
    };

    const list = isDist ? distList : allLeaders.filter(r => {
      if (s.screen === 'inflow') return r.sector_confluence === 'Confirmed Inflow' || r.sector_confluence === 'Early Rotation';
      if (s.screen === 'streak') return (r.deliv_streak || 0) >= 2;
      if (s.screen === 'quiet') return valid(r.range10) && r.range10 <= 6 && r.deliv_ratio > 1 && r.vol_ratio_5d > 1;
      if (s.screen === 'high') return valid(r.near_high) && r.near_high >= -3;
      if (s.screen === 'surge') return valid(r.deliv_val_ratio) && r.deliv_val_ratio >= 1.35;
      if (s.screen === 'deals') return r.net > 0;
      return s.screen !== '80' || r.score >= 80;
    });

    const filters = [
      ['all', 'All'],
      ['inflow', 'Inflow sectors'],
      ['streak', 'Streak 2d+'],
      ['quiet', 'Tight range'],
      ['high', 'Near high'],
      ['surge', 'Delivery surge'],
      ['deals', 'Net deals +'],
      ['80', '80+'],
      ['dist', 'Distribution (' + distList.length + ')'],
    ];

    const quickBtns = r => {
      const isW = watched.has(r.symbol);
      const rival = peerOf(r);
      return '<div class="fd-card-acts">' +
        '<button type="button" class="fd-mini-act' + (isW ? ' is-on' : '') + '" data-fd="watch" data-val="' + esc(r.symbol) + '">' + (isW ? '★ Watching' : '☆ Watch') + '</button>' +
        '<a class="fd-mini-act" href="?go=battle&amp;a=' + encodeURIComponent(r.symbol) + '&amp;b=' + encodeURIComponent(rival) + '#discover/battle">Battle ↗</a>' +
      '</div>';
    };

    const renderAccum = r => {
      const c = cards(d).find(x => x.slug === r.slug);
      const dispScore = valid(r.flow_score) ? Math.max(r.score || 0, r.flow_score) : r.score;
      const pills = [
        r.tag ? '<span class="fd-chip chip-early">' + esc(r.tag) + '</span>' : '',
        (r.deliv_streak || 0) >= 2 ? '<span class="fd-chip chip-in">' + r.deliv_streak + 'd streak</span>' : '',
        valid(r.altaha_score) ? '<span class="fd-chip chip-flat">Altaha ' + r.altaha_score + '</span>' : '',
      ].filter(Boolean).join('');
      return '<article class="fd-stock-card">' +
        '<div class="fd-foot"><a href="stock.html?ticker=' + encodeURIComponent(r.symbol) + '">' + esc(r.symbol) + ' ↗</a><span class="fd-stock-badges">' + pills + '<b>' + Math.round(dispScore) + ' / 100</b></span></div>' +
        '<div class="fd-foot"><small>' + esc(c?.short || '') + (valid(r.chg_5d) ? ' · 5D ' + amount(r.chg_5d) + '%' : '') + '</small>' + spark(r.closes, 'Closing prices ₹') + '</div>' +
        '<div class="fd-factors">' +
          metric('5D delivery', plain(r.deliv_5d, '%')) +
          metric('Deliv ₹ surge', valid(r.deliv_val_ratio) ? r.deliv_val_ratio.toFixed(2) + '×' : plain(r.vol_ratio_5d, '×')) +
          metric('10D range', plain(r.range10, '%')) +
        '</div>' +
        quickBtns(r) +
        '<details><summary>Why it stands out</summary>' +
          nothing((r.reasons || []).join(' ') || 'Elevated delivery rupee turnover and price-volume support vs 20-session baseline.') +
          nothing('Volume ' + plain(r.vol_ratio_5d, '×') + ' · 5D deliv ₹ ' + plain(r.deliv_cr_5d, ' Cr/d') + ' · 20D high gap ' + plain(r.near_high, '%') + ' · Net deals (30D) ' + amount(r.net) + ' Cr') +
        '</details></article>';
    };

    const renderDist = r => {
      const c = cards(d).find(x => x.slug === r.slug);
      return '<article class="fd-stock-card is-dist">' +
        '<div class="fd-foot"><a href="stock.html?ticker=' + encodeURIComponent(r.symbol) + '">' + esc(r.symbol) + ' ↗</a><span class="fd-stock-badges"><span class="fd-chip chip-out">Distribution</span>' + (valid(r.altaha_score) ? '<span class="fd-chip chip-flat">Altaha ' + r.altaha_score + '</span>' : '') + '<b class="negative">' + amount(r.chg_5d) + '%</b></span></div>' +
        '<div class="fd-foot"><small>' + esc(c?.short || '') + ' · 1D ' + amount(r.chg_1d) + '%</small>' + spark(r.closes, 'Closing prices ₹') + '</div>' +
        '<div class="fd-factors">' +
          metric('5D delivery', plain(r.deliv_5d, '%')) +
          metric('5D volume', plain(r.vol_ratio_5d, '×')) +
          metric('30D deals', valid(r.net) ? amount(r.net) + ' Cr' : '—') +
        '</div>' +
        quickBtns(r) +
      '</article>';
    };

    return head('Hidden accumulation & distribution',
      'Active institutional footprint across NSE · Delivery to ' + date(d.insights?.delivery_date),
      group('Accumulation filters', filters.map(([k, l]) => button('screen', k, l, k === s.screen)).join(''))) +
      nothing(isDist
        ? 'Distribution flags liquid stocks falling 2%+ over 5 sessions on elevated volume, heavy delivery, or net block selling.'
        : 'Ranks stocks by delivered rupee surge, multi-day streaks, up-volume days, and bulk/block deals — fused with Altaha Score v4 quality when available.') +
      (list.length
        ? '<div class="fd-leaders">' + list.slice(0, s.more ? 80 : 6).map(isDist ? renderDist : renderAccum).join('') + '</div>' +
          (list.length > 6 ? '<div class="fd-more-wrap">' + button('more', 0, s.more ? 'Show fewer' : 'Show all ' + list.length) + '</div>' : '')
        : nothing('No qualifying stocks with enough data for this filter.'));
  }

  function dealsTape(d, s) {
    const raw = d.insights?.recent_deals || [];
    if (!raw.length) return '';
    const side = s.dealSide || 'all';
    const list = raw.filter(r => side === 'all' || r.side === side);
    const controls = group('Deal side', [['all', 'All (' + raw.length + ')'], ['BUY', 'Buys'], ['SELL', 'Sells']].map(([k, l]) => button('dealSide', k, l, side === k)).join(''));
    return box('deals',
      head('Institutional bulk & block tape', 'Non-market-maker exchange disclosures over the last 30 days (proprietary trading desks excluded).', controls) +
      (list.length ? table(['Date', 'Stock', 'Sector', 'Client', 'Side', 'Type', 'Value'], list.slice(0, 18).map(r => [
        esc(shortDate(r.date)),
        '<a class="fd-link" href="stock.html?ticker=' + encodeURIComponent(r.symbol) + '">' + esc(r.symbol) + ' ↗</a>',
        r.slug ? sector({slug: r.slug, short: r.short}) : esc(r.short || '—'),
        '<span class="fd-client">' + esc(r.client) + '</span>',
        '<span class="fd-chip ' + (r.side === 'BUY' ? 'chip-in' : 'chip-out') + '">' + esc(r.side) + '</span>',
        esc(r.kind === 'block' ? 'Block' : 'Bulk'),
        '<b>₹' + plain(r.value_cr, ' Cr') + '</b>',
      ])) : nothing('No institutional deals match this filter.')));
  }

  function calendar(d, s) {
    const series = d.insights?.calendar || [], months = [...new Set(series.map(x => x.date.slice(0, 7)))];
    const month = months.includes(s.month) ? s.month : months.at(-1);
    const days = series.filter(x => x.date.startsWith(month)), current = days.find(x => x.date === s.day) || days.at(-1);
    if (!current) return head('Flow calendar', 'The next recorded cash-market snapshot will populate the calendar.');
    const net = r => s.side === 'both' ? sum([r.fii_net, r.dii_net]) : r[s.side + '_net'];
    const maximum = Math.max(1, ...days.map(r => Math.abs(net(r))));
    const controls = '<select data-fd-choice="month" aria-label="Calendar month">' + months.slice().reverse().map(m => '<option ' + (m === month ? 'selected' : '') + '>' + m + '</option>').join('') + '</select>' +
      group('Participant', ['fii', 'dii', 'both'].map((k, i) => button('side', k, ['FII', 'DII', 'Net'][i], s.side === k)).join(''));
    const total = sum(days.map(net));
    return head('Flow calendar', days.length + ' recorded sessions · ' + amount(total) + ' Cr net · Blanks are unrecorded days', controls) +
      '<div class="fd-cal">' + ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'].map(day => '<small>' + day + '</small>').join('') +
      days.map(day => {
        const when = new Date(day.date + 'T00:00:00Z'), x = net(day);
        const index = (new Date(month + '-01T00:00:00Z').getUTCDay() + 6) % 7 + when.getUTCDate() - 1;
        return '<button class="' + tone(x) + '" style="grid-column:' + (index % 7 + 1) + ';grid-row:' + (2 + Math.floor(index / 7)) + ';--intensity:' + (6 + Math.abs(x) / maximum * 20) + '%" data-fd="day" data-val="' + esc(day.date) + '" aria-label="' + date(day.date) + ' ' + amount(x) + ' crore" aria-pressed="' + (day === current) + '"><small>' + when.getUTCDate() + '</small><b>' + amount0(x) + '</b></button>';
      }).join('') + '</div><div class="fd-foot"><b>' + date(current.date) + '</b><span>Nifty 50 ' + ink(current.nifty, '%') + '</span></div>' +
      table(['₹ crore', 'Purchases', 'Sales', 'Net'], ['fii', 'dii'].map(k => [k.toUpperCase(), plain(current[k + '_buy'], ''), plain(current[k + '_sell'], ''), ink(current[k + '_net'])]));
  }

  function study(d, s) {
    const verified = (d.insights?.studies || []).filter(r => r.kind === s.study);
    const archived = (d.insights?.studies_archive || []).filter(r => r.kind === s.study);
    const useArchive = (s.studyMode === 'archive') || (!verified.length && archived.length > 0);
    const list = useArchive ? archived : verified;
    const controls = '<div class="fd-controls-row">' +
      group('First positive net after three negatives', ['fii', 'dii', 'fpi'].map((k, i) => button('study', k, ['FII turns', 'DII turns', 'Sector FPI turns'][i], k === s.study)).join('')) +
      (verified.length && archived.length && verified.length !== archived.length
        ? group('Study sample', [['live', 'Live-verified (' + verified.length + ')'], ['archive', '2Y Archive (' + archived.length + ')']].map(([k, l]) => button('studyMode', k, l, (useArchive ? 'archive' : 'live') === k)).join(''))
        : '') +
      '</div>';
    const rows = [5, 20, 60].map(n => {
      const data = list.map(e => e.results[n]).filter(Boolean);
      if (!data.length) return [n + 'D', 0, '—', '—', '—', '—'];
      const avg = i => sum(data.map(r => r[i])) / data.length;
      return [n + 'D', data.length, ink(avg(0), '%'), ink(avg(1), '%'), plain(100 * data.filter(x => x[0] > 0).length / data.length, '%'), ink(Math.min(...data.map(x => x[2])), '%')];
    });
    const modeTag = useArchive ? ' · Archive study (T+1 / +8d publication lag)' : ' · Live-verified timestamps';
    return head('Historical signal study', 'First net buying after three consecutive ' + (s.study === 'fpi' ? 'selling fortnights · Matched sector indices' : 'selling sessions · Nifty 50') + modeTag, controls) +
      (list.length
        ? table(['Horizon', 'Events', 'Mean return', 'Nifty 50', 'Positive', 'Worst drawdown'], rows) +
          '<details><summary>Inspect entry dates and returns (' + list.length + ' events)</summary>' +
          table(['Index', 'Period end', 'Known by', 'Entry close', '5D', '20D', '60D'], list.map(e => [esc(e.label), esc(e.date), esc(e.known), esc(e.entry), ...[5, 20, 60].map(n => ink(e.results[n]?.[0], '%'))])) + '</details>'
        : nothing('No completed events with at least five later closes yet.')) +
      nothing(useArchive
        ? 'Archive mode tests stored history using conservative release lags (next close for daily FII/DII; period end + 8 calendar days for NSDL sector FPI). Forward returns use closing prices before costs; events can overlap.'
        : 'Entry uses the first Nifty session after all four observations were stored or last revised, in India time. Imports over 3 days late for cash or 15 days late for sectors are excluded. Forward returns use closing prices, before costs.');
  }

  function exposure(d, holdings) {
    const universe = d.insights?.universe || {}, bySector = new Map(cards(d).map(c => [c.slug, c]));
    const dailyMap = new Map((d.insights?.daily_sectors || []).map(r => [r.slug, r]));
    const grouped = new Map();
    for (const h of holdings) {
      const sym = String(h.symbol).toUpperCase().replace(/\.NS$/, '');
      if (valid(+h.qty) && +h.qty > 0) grouped.set(sym, (grouped.get(sym) || 0) + Number(h.qty));
    }
    return [...grouped].map(([symbol, qty]) => {
      const [slug, price] = Array.isArray(universe[symbol]) ? universe[symbol] : [];
      const c = bySector.get(slug);
      const dm = dailyMap.get(slug);
      return {symbol, c, daily: dm, flow: latest(d, c), value: valid(price) && price > 0 ? qty * price : null};
    }).sort((a, b) => b.value - a.value);
  }

  function positions(d) {
    return exposure(d, typeof window !== 'undefined' ? window.AltahaPortfolio?.flowHoldings?.() || [] : []);
  }

  function portfolio(d) {
    const rows = positions(d), priced = rows.filter(r => r.value), total = sum(priced.map(r => r.value));
    const weight = sign => plain(100 * priced.filter(r => Math.sign(r.flow || 0) === sign).reduce((a, b) => a + b.value, 0) / total, '%');
    return head('My portfolio', 'Current holdings · Delivery closes on ' + date(d.insights?.delivery_date) + ' · Calculated in this browser',
      '<a class="fd-link" href="#portfolio/portfolio">Portfolio review ↗</a>') +
      (!rows.length ? nothing('Add holdings in Portfolio review to see your sector money-flow alignment here.') :
      (total ? '<div class="fd-factors">' + metric('Inflow sectors', weight(1)) + metric('Outflow sectors', weight(-1)) + metric('Flat or unknown', weight(0)) + '</div>' : '') +
      nothing(priced.length + ' of ' + rows.length + ' holdings priced. Weights use priced holdings only. Sector flows do not identify purchases of these stocks.') +
      table(['Holding', 'Weight', 'Sector', '5D Tape · ₹ Cr', 'FPI · ₹ Cr', 'Signal'], rows.map(r => [esc(r.symbol), r.value ? plain(r.value * 100 / total, '%') : '—', r.c ? sector(r.c) : '—', ink0(r.daily?.net_5d_cr), ink0(r.flow), r.c ? badge(r.daily?.confluence || signal(d, r.c)) : 'Unmapped'])));
  }

  const rules = {turn:'FII turns positive', pace:'FII selling intensifies', flip:'Sector reverses after 3 outflows', lead:'New leadership', cross:'Stock crosses 80', risk:'Holding in distribution sector', deal:'Net bulk / block buying ≥ ₹10 Cr', diverge:'Price and flows diverge'};
  function matches(d, prefs, held) {
    const found = [], ins = d.insights || {}, m = d.market || {}, ds = m.days || [];
    function add(key, msg) { if (prefs[key]) found.push(msg); }
    if (ds.at(-1)?.fii > 0 && ds.at(-2)?.fii < 0) add('turn', 'FII selling turned to buying on ' + date(ds.at(-1).date));
    if (m.sessions_in_20d === 20 && valid(m.fii_5d) && m.fii_20d < 0 && m.fii_5d / 5 < m.fii_20d / 20 * 1.25) add('pace', 'Five-session FII selling pace exceeded the 20-session average by over 25%.');
    const chosen = slug => !prefs.sector || slug === prefs.sector;
    for (const c of cards(d).filter(c => chosen(c.slug))) {
      const cells = d.heatmap?.rows?.find(r => r.slug === c.slug)?.cells.slice(-4) || [];
      const periods = d.heatmap?.periods?.slice(-4) || [];
      const consecutive = periods.length === 4 && periods.slice(1).every((p, i) => Date.parse(p.start) - Date.parse(periods[i].end) === 86400000);
      if (consecutive && cells.length === 4 && cells.slice(0, 3).every(r => r.net_cr < 0) && cells[3].net_cr > 0) add('flip', c.short + ' reversed to inflow after three outflows.');
      if (ins.previous?.[c.slug] && c.quadrant === 'Leading' && ins.previous[c.slug] !== 'Leading') add('lead', c.short + ' entered Leading.');
      if (latest(d, c) * c.rs?.rs_1m < 0) add('diverge', c.short + ' · FPI ' + amount(latest(d, c)) + ' Cr vs relative performance ' + amount(c.rs.rs_1m) + ' pts.');
    }
    for (const r of ins.leaders || []) {
      if (!chosen(r.slug)) continue;
      if (r.score >= 80 && valid(r.previous) && r.previous < 80) add('cross', r.symbol + ' crossed 80 · ' + r.score);
      if (r.net >= 10) add('deal', r.symbol + ' · ' + amount(r.net) + ' Cr net deals over 30 days.');
    }
    for (const r of held) if (r.c && chosen(r.c.slug) && signal(d, r.c) === 'Distribution') add('risk', r.symbol + ' · ' + r.c.short + ' is in distribution.');
    return found;
  }

  const prefsKey = 'altaha.flow-alerts.v1';
  function preferences() { try { return JSON.parse(localStorage.getItem(prefsKey)) || {}; } catch { return {}; } }
  function alerts(d) {
    const prefs = preferences(), list = matches(d, prefs, positions(d));
    return head('My flow alerts', 'Saved on this device · Checks when Money Flow opens and every 15 minutes while visible.',
      '<select data-fd-choice="alertSector" aria-label="Alert sector"><option value="">All sectors</option>' + cards(d).map(c => '<option value="' + esc(c.slug) + '" ' + (prefs.sector === c.slug ? 'selected' : '') + '>' + esc(c.short) + '</option>').join('') + '</select>') +
      '<div class="fd-rules">' + Object.entries(rules).map(([k, label]) => '<label><input type="checkbox" data-rule="' + k + '" ' + (prefs[k] ? 'checked' : '') + '>' + label + '</label>').join('') + '</div>' +
      nothing('Cash alerts cover the whole market. Stock alerts cover the displayed accumulation universe. Crossings require a previous stored score.') +
      '<div class="fd-foot">' + button('notify', 0, prefs.notify ? 'Disable browser notifications' : 'Enable browser notifications', !!prefs.notify) + '<span aria-live="polite" id="fd-notice">' + list.length + ' matches</span></div>' +
      (list.length ? '<ul class="fd-facts">' + list.map(x => '<li>' + esc(x) + '</li>').join('') + '</ul>' : '');
  }

  /* ── Shareable Daily Money Flow Canvas Card (100% token-driven colours) ── */
  function renderShareCanvas(d, s, canvas) {
    if (!canvas || !canvas.getContext) return;
    const cs = getComputedStyle(document.documentElement);
    const tok = (name, fb) => (cs.getPropertyValue(name) || '').trim() || fb;
    const bg0 = tok('--flow-background', ''), bg1 = tok('--flow-depth', '');
    const fg = tok('--flow-type', ''), gold = tok('--flow-gold', ''), mute = tok('--flow-secondary', '');
    const pos = tok('--flow-positive', ''), neg = tok('--flow-negative', ''), line = tok('--flow-line', '');
    const ctx = canvas.getContext('2d');
    const W = 1200, H = 675;
    canvas.width = W; canvas.height = H;

    const grad = ctx.createLinearGradient(0, 0, W, H);
    grad.addColorStop(0, bg0); grad.addColorStop(1, bg1);
    ctx.fillStyle = grad; ctx.fillRect(0, 0, W, H);

    // Header
    ctx.fillStyle = gold;
    ctx.font = '600 18px Inter, sans-serif'; // theme-ok: canvas export pixels
    ctx.fillText('ALTAHA SCREENER · DAILY MONEY FLOW SNAPSHOT', 56, 62);
    ctx.fillStyle = fg;
    ctx.font = '500 48px Fraunces, Georgia, serif'; // theme-ok: canvas export pixels
    ctx.fillText('Where Institutional Money Moved', 56, 122);
    ctx.fillStyle = mute;
    ctx.font = '400 20px Inter, sans-serif'; // theme-ok: canvas export pixels
    const v = d.insights?.verdict || {};
    ctx.fillText('Session of ' + date(d.as_of) + '   ·   ' + (v.tone || 'Daily Sector Flow'), 56, 158);

    ctx.strokeStyle = line; ctx.lineWidth = 1;
    ctx.beginPath(); ctx.moveTo(56, 182); ctx.lineTo(W - 56, 182); ctx.stroke();

    // Top KPI row
    const m = d.market?.latest || {};
    const fao = (s.live?.fao?.available ? s.live.fao : d.insights?.fao) || {};
    const kpis = [
      ['FII CASH', amount0(m.fii) + ' Cr', (m.fii || 0) >= 0 ? pos : neg],
      ['DII CASH', amount0(m.dii) + ' Cr', (m.dii || 0) >= 0 ? pos : neg],
      ['COMBINED NET', amount0(sum([m.fii, m.dii])) + ' Cr', (sum([m.fii, m.dii]) || 0) >= 0 ? pos : neg],
      fao.available && fao.fii
        ? ['FII F&O INDEX LONG', plain(fao.fii.idx_long_pct, '%'), fao.fii.idx_long_pct >= 50 ? pos : gold]
        : ['SENTIMENT SCORE', (d.insights?.sentiment?.score ?? '—') + ' / 100', gold],
    ];
    kpis.forEach(([label, val, col], i) => {
      const x = 56 + i * 276;
      ctx.fillStyle = mute;
      ctx.font = '600 14px Inter, sans-serif'; // theme-ok: canvas export pixels
      ctx.fillText(label, x, 224);
      ctx.fillStyle = col;
      ctx.font = '500 34px Fraunces, Georgia, serif'; // theme-ok: canvas export pixels
      ctx.fillText(val, x, 266);
    });

    // Two columns: Flowing IN vs Draining OUT
    const drawList = (title, col, items, x0) => {
      ctx.fillStyle = col;
      ctx.font = '600 16px Inter, sans-serif'; // theme-ok: canvas export pixels
      ctx.fillText(title, x0, 336);
      (items || []).slice(0, 3).forEach((r, idx) => {
        const y = 382 + idx * 72;
        ctx.strokeStyle = line;
        ctx.strokeRect(x0, y - 30, 520, 58);
        ctx.fillStyle = fg;
        ctx.font = '600 22px Inter, sans-serif'; // theme-ok: canvas export pixels
        ctx.fillText(r.short || '', x0 + 18, y + 6);
        ctx.fillStyle = col;
        ctx.textAlign = 'right';
        ctx.font = '600 22px Inter, sans-serif'; // theme-ok: canvas export pixels
        ctx.fillText(amount0(r.net_5d_cr) + ' Cr', x0 + 502, y + 6);
        ctx.textAlign = 'left';
      });
    };
    drawList('MONEY FLOWING IN · 5D DELIVERY TAPE', pos, v.inflow_leaders, 56);
    drawList('MONEY DRAINING OUT · 5D DELIVERY TAPE', neg, v.outflow_leaders, 624);

    // Footer
    ctx.fillStyle = mute;
    ctx.font = '400 15px Inter, sans-serif'; // theme-ok: canvas export pixels
    ctx.fillText('Published NSE/NSDL exchange data, arranged · Not investment advice', 56, H - 36);
    ctx.fillStyle = gold;
    ctx.textAlign = 'right';
    ctx.font = '600 18px Inter, sans-serif'; // theme-ok: canvas export pixels
    ctx.fillText('altahascreener.in', W - 56, H - 36);
    ctx.textAlign = 'left';
  }

  function openShareModal(d, s) {
    let el = document.getElementById('fd-share-modal');
    if (el) el.remove();
    el = document.createElement('div');
    el.id = 'fd-share-modal';
    el.className = 'fd-modal';
    const briefText = d.insights?.morning_brief?.text || (d.insights?.verdict?.headline || 'Altaha Money Flow');
    const url = 'https://altahascreener.in/#discover/flows';
    el.innerHTML = '<div class="fd-modal-scrim" data-close-share></div>' +
      '<div class="fd-modal-box" role="dialog" aria-modal="true" aria-label="Share Money Flow Snapshot">' +
        '<div class="fd-head"><div><h3>Share Daily Money Flow</h3><p>High-resolution 1200×675 card &amp; factual brief for WhatsApp or X.</p></div><button type="button" class="fd-close-x" data-close-share aria-label="Close">×</button></div>' +
        '<canvas class="fd-share-canvas" width="1200" height="675"></canvas>' +
        '<div class="fd-share-actions">' +
          '<button type="button" class="fd-share-pri" data-share-act="download">Download PNG</button>' +
          '<button type="button" data-share-act="copyImg">Copy image</button>' +
          '<button type="button" data-share-act="copyText">Copy brief</button>' +
          '<a class="fd-link" target="_blank" rel="noopener" href="https://wa.me/?text=' + encodeURIComponent(briefText + '\n' + url) + '">WhatsApp ↗</a>' +
          '<a class="fd-link" target="_blank" rel="noopener" href="https://x.com/intent/post?text=' + encodeURIComponent(briefText) + '&amp;url=' + encodeURIComponent(url) + '">Post on X ↗</a>' +
        '</div>' +
        '<small class="fd-share-msg" aria-live="polite"></small>' +
      '</div>';
    document.body.appendChild(el);
    const canvas = el.querySelector('canvas');
    renderShareCanvas(d, s, canvas);
    const msg = el.querySelector('.fd-share-msg');
    const close = () => { el.remove(); document.removeEventListener('keydown', onKey); };
    const onKey = e => { if (e.key === 'Escape') close(); };
    document.addEventListener('keydown', onKey);
    el.addEventListener('click', async e => {
      if (e.target.closest('[data-close-share]')) { close(); return; }
      const act = e.target.closest('[data-share-act]')?.dataset.shareAct;
      if (!act) return;
      if (act === 'download') {
        const a = document.createElement('a');
        a.download = 'altaha-money-flow-' + (d.as_of || 'today') + '.png';
        a.href = canvas.toDataURL('image/png');
        a.click();
        msg.textContent = 'Saved PNG card.';
      } else if (act === 'copyImg') {
        try {
          const blob = await new Promise(res => canvas.toBlob(res, 'image/png'));
          await navigator.clipboard.write([new ClipboardItem({'image/png': blob})]);
          msg.textContent = 'Image copied to clipboard.';
        } catch { msg.textContent = 'Clipboard image copy unavailable in this browser — use Download PNG.'; }
      } else if (act === 'copyText') {
        try { await navigator.clipboard.writeText(briefText + '\n' + url); msg.textContent = 'Morning flow brief copied.'; }
        catch { msg.textContent = 'Could not copy brief.'; }
      }
    });
  }

  function create(d) {
    return {
      cash: 1, period: (d.heatmap?.periods?.length || 0) - 1, expanded: false, playing: false,
      riverMode: 'fpi', dailyWin: '5d', dailyFilter: 'all', dailySort: 'score',
      screen: 'all', dealSide: 'all', signal: 0, side: 'both', study: 'fii', studyMode: 'auto', more: false,
      live: null,
    };
  }

  function layout(d, s, views) {
    return overview(d, s) +
      box('daily', dailyMatrix(d, s)) +
      faoSection(d, s) +
      box('river', river(d, s), 'fd-ocean') +
      pulse(d) +
      box('battle', battle(d, s)) +
      views.tiles + views.market + views.heat +
      '<div id="fd-rotation">' + views.rotation + views.caps + '</div>' +
      box('smart', radar(d, s)) +
      box('detector', detector(d, s)) +
      dealsTape(d, s) +
      box('history', calendar(d, s)) +
      box('study', study(d, s)) +
      box('portfolio', portfolio(d)) +
      box('alerts', alerts(d)) +
      views.ranking;
  }

  function wire(host, d, s, still) {
    const get = sel => host.querySelector(sel), many = sel => Array.from(host.querySelectorAll(sel));
    const ctrl = new AbortController(), opts = {signal: ctrl.signal};
    let timer, frame;
    function update(key, fn) {
      const target = get('#fd-' + key);
      if (target) target.innerHTML = fn(d, s);
    }
    function applyLive(liveData) {
      if (!liveData || !host.isConnected) return;
      s.live = liveData;
      const mEl = get('#fd-macro'); if (mEl) mEl.innerHTML = macroStrip(liveData);
      update('verdict', verdictCard);
      update('daily', dailyMatrix);
      const faoWrap = get('#fd-fao'); if (faoWrap) faoWrap.outerHTML = faoSection(d, s);
    }
    function stop() { clearTimeout(timer); s.playing = false; }
    function paintRiver() {
      const oldPositions = new Map();
      if (!still()) many('[data-stream][data-sector]').forEach(el => {
        oldPositions.set(el.dataset.sector, el.getBoundingClientRect().top);
      });
      update('river', river);
      if (oldPositions.size) many('[data-stream][data-sector]').forEach(el => {
        const previous = oldPositions.get(el.dataset.sector);
        if (!valid(previous) || !el.animate) return;
        const offset = Math.max(-56, Math.min(56, previous - el.getBoundingClientRect().top));
        if (offset) el.animate([{transform: 'translateY(' + offset + 'px)', opacity: 0.45}, {transform: 'translateY(0)', opacity: 1}],
          {duration: 430, easing: 'cubic-bezier(.2,.8,.2,1)'});
      });
      many('[data-fd="period"]').forEach(b => {
        b.disabled = s.period + Number(b.dataset.val) < 0 || s.period + Number(b.dataset.val) >= (d.heatmap?.periods?.length || 0);
        b.setAttribute('aria-label', b.dataset.val === '1' ? 'Next fortnight' : 'Previous fortnight');
      });
    }
    function replay() {
      if (!host.isConnected || !host.offsetWidth || document.hidden) { stop(); paintRiver(); return; }
      s.period++;
      if (s.period >= d.heatmap.periods.length - 1) stop();
      paintRiver();
      if (s.playing) timer = setTimeout(replay, 1900);
    }
    function refreshBook() { update('portfolio', portfolio); update('alerts', alerts); }
    function notify() {
      const prefs = preferences();
      if (!prefs.notify || window.Notification?.permission !== 'granted') return;
      const count = matches(d, prefs, positions(d)).length;
      const stamp = [d.as_of, d.market?.latest?.date, d.fpi?.latest_period?.end].join('/');
      if (count && prefs.last !== stamp) try {
        new Notification('Altaha · Money Flow', {body: count + ' matches in your flow alerts.', tag: 'altaha-flow'});
        localStorage.setItem(prefsKey, JSON.stringify({...prefs, last: stamp}));
      } catch { const n = get('#fd-notice'); if (n) n.textContent = 'Browser delivery unavailable. Alerts remain on this page.'; }
    }
    function save(key, value) {
      try { localStorage.setItem(prefsKey, JSON.stringify({...preferences(), [key]: value})); update('alerts', alerts); }
      catch { const n = get('#fd-notice'); if (n) n.textContent = 'Settings could not be saved on this device.'; }
    }
    host.addEventListener('click', async e => {
      const b = e.target.closest('[data-fd]'); if (!b || !host.contains(b)) return;
      const key = b.dataset.fd, val = b.dataset.val;
      if (key === 'jump') {
        if (val !== 'river' && s.playing) { stop(); paintRiver(); }
        const dest = get('#fd-' + val), bar = get('.fd-nav');
        if (!dest) return;
        const barOffset = bar ? (parseFloat(getComputedStyle(bar).top) || 0) + bar.offsetHeight + 14 : 72;
        const top = dest.getBoundingClientRect().top + scrollY - barOffset;
        window.scrollTo({top: Math.max(0, top), behavior: still() ? 'instant' : 'smooth'});
        return;
      }
      if (key === 'shareCard') { openShareModal(d, s); return; }
      if (key === 'copyBrief') {
        try {
          await navigator.clipboard.writeText(d.insights?.morning_brief?.text || '');
          b.textContent = 'Copied ✓';
          setTimeout(() => { if (b.isConnected) b.textContent = 'Copy brief'; }, 2000);
        } catch {}
        return;
      }
      if (key === 'watch') {
        const added = toggleWatch(val);
        b.classList.toggle('is-on', added);
        b.textContent = added ? '★ Watching' : '☆ Watch';
        return;
      }
      if (key === 'period' || key === 'replay' || key === 'expand' || key === 'riverMode') {
        const wasPlaying = s.playing; stop();
        if (key === 'expand') s.expanded = !s.expanded;
        if (key === 'riverMode') { s.riverMode = val; s.expanded = false; }
        if (key === 'period') s.period += Number(val);
        if (key === 'replay' && !wasPlaying && d.heatmap.periods.length > 1) {
          s.riverMode = 'fpi';
          if (s.period === d.heatmap.periods.length - 1) s.period = 0;
          s.playing = true; timer = setTimeout(replay, 1900);
        }
        paintRiver();
      }
      if (key === 'dailyWin' || key === 'dailyFilter') {
        s[key] = val;
        update('daily', dailyMatrix);
      }
      if (key === 'dealSide') {
        s.dealSide = val;
        const wrap = get('#fd-deals');
        if (wrap) wrap.outerHTML = dealsTape(d, s);
      }
      if (key === 'cash') {
        s.cash = Number(val);
        const tot = get('.fd-totals');
        if (tot) tot.innerHTML = cashSummary(d, s.cash);
        update('battle', battle);
        many('[data-fd="cash"]').forEach(el => el.setAttribute('aria-pressed', el.dataset.val === val));
      }
      if (key === 'screen' || key === 'more') {
        if (key === 'screen') { s.screen = val; s.more = false; } else s.more = !s.more;
        update('detector', detector);
      }
      if (key === 'side' || key === 'day') { s[key] = val; update('history', calendar); }
      if (key === 'study' || key === 'studyMode') { s[key] = val; update('study', study); }
      if (key === 'notify') {
        if (preferences().notify) save('notify', false);
        else {
          try {
            if (!window.Notification || await Notification.requestPermission() !== 'granted') throw Error();
            save('notify', true); notify();
          } catch { const n = get('#fd-notice'); if (n) n.textContent = 'Permission unavailable. In-page alerts still work.'; }
        }
      }
      if (!b.isConnected && e.detail === 0) {
        const next = many('[data-fd]').find(x => x.dataset.fd === key && x.dataset.val === val && !x.disabled);
        next?.focus({preventScroll: true});
      }
    }, opts);
    host.addEventListener('change', e => {
      const {fdChoice: k, rule} = e.target.dataset, v = e.target.value;
      if (rule) save(rule, e.target.checked);
      if (k === 'alertSector') save('sector', v);
      if (k === 'fortnight') { stop(); s.riverMode = 'fpi'; s.period = +v; paintRiver(); }
      if (k === 'dailySort') { s.dailySort = v; update('daily', dailyMatrix); }
      if (k === 'signal') { s.signal = +v; update('smart', radar); }
      if (k === 'month') { s.month = v; s.day = ''; update('history', calendar); }
      if (k || rule) get(k ? '[data-fd-choice="' + k + '"]' : '[data-rule="' + rule + '"]')?.focus({preventScroll: true});
    }, opts);
    function focus(e) {
      const node = e.target.closest('[data-stream]');
      many('[data-band]').forEach(el => el.classList.toggle('fd-dim', !!node && node.dataset.stream !== el.dataset.band));
    }
    const riverNode = get('#fd-river');
    if (riverNode) {
      ['pointerover', 'focusin'].forEach(name => riverNode.addEventListener(name, focus, opts));
      ['pointerleave', 'focusout'].forEach(name => riverNode.addEventListener(name, () => many('.fd-dim').forEach(el => el.classList.remove('fd-dim')), opts));
    }
    function navState() {
      frame = null;
      const bar = get('.fd-nav'); if (!bar?.offsetWidth) return;
      const buttons = many('[data-fd="jump"]');
      const active = buttons.filter(b => {
        const el = get('#fd-' + b.dataset.val);
        return el && el.getBoundingClientRect().top <= bar.getBoundingClientRect().bottom + 36;
      }).pop() || buttons[0];
      buttons.forEach(b => b.setAttribute('aria-pressed', b === active));
    }
    window.addEventListener('scroll', () => { if (!frame) frame = requestAnimationFrame(navState); }, {...opts, passive: true});
    window.addEventListener('resize', () => { if (!frame) frame = requestAnimationFrame(navState); }, {...opts, passive: true});
    window.addEventListener('altaha-auth', refreshBook, opts);
    window.addEventListener('storage', refreshBook, opts);
    window.addEventListener('altaha-portfolio-ready', refreshBook, opts);
    paintRiver(); notify(); navState();
    const gauge = get('.fd-gauge circle');
    if (gauge && !still() && gauge.animate && 'IntersectionObserver' in window) {
      const io = new IntersectionObserver(events => {
        if (!events.some(e => e.isIntersecting)) return;
        io.disconnect();
        gauge.animate([{transform: 'rotate(0deg)'}, {transform: gauge.style.transform}],
          {duration: 900, easing: 'cubic-bezier(.2,.8,.2,1)'});
      });
      io.observe(gauge.parentNode);
      ctrl.signal.addEventListener('abort', () => io.disconnect());
    }
    return {applyLive, refreshBook, stop: () => { stop(); paintRiver(); }, destroy: () => { stop(); ctrl.abort(); cancelAnimationFrame(frame); }};
  }
  return {create, layout, wire, streams, exposure, matches, signal, cashSummary, radar, study, dailyMatrix, verdictCard, faoSection, stealthScatter};
});
