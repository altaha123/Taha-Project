/* The same deterministic calculations drive the interactive views and the report. */
(function (root, build) {
  const models = build();
  if (typeof module === 'object' && module.exports) module.exports = models;
  else root.AltahaWealthModels = models;
})(globalThis, function () {
  'use strict';
  const valid = Number.isFinite;

  // Cash flow to equity, year-end discounting, perpetuity starting in year 6.
  function dcf(flow, growth, rate, terminal) {
    if (![flow, growth, rate, terminal].every(valid) || flow <= 0 || growth <= -100 ||
        rate <= 0 || rate <= terminal || terminal <= -100) return null;
    const years = Array.from({length:5}, (_, i) => {
      const amount = flow * (1 + growth / 100) ** (i + 1);
      return {amount, pv:amount / (1 + rate / 100) ** (i + 1)};
    });
    const tail = years[4].pv * (100 + terminal) / (rate - terminal);
    const value = years.reduce((pv, y) => pv + y.pv, tail);
    return valid(value) ? {value, years, tail, share:100 * tail / value} : null;
  }

  function valuation(m) {
    if (!m || !(m.price > 0 && m.price <= 1e8 && m.flow <= 1e7 && m.rate <= 60 &&
        m.terminal >= -10 && m.terminal <= 15 && m.bear >= -95 && m.bull <= 200 &&
        m.bear <= m.base && m.base <= m.bull)) return null;
    const calc = g => dcf(m.flow, g, m.rate, m.terminal);
    const cases = ['bear','base','bull'].map(k => calc(m[k]));
    if (cases.some(v => !v)) return null;
    let lo = -95, hi = 200, implied = null;
    if (calc(lo).value <= m.price && calc(hi).value >= m.price) {
      for (let i = 0; i < 55; i++) {
        const mid = (lo + hi) / 2;
        if (calc(mid).value < m.price) lo = mid;
        else hi = mid;
      }
      implied = (lo + hi) / 2;
    }
    return {cases, implied};
  }

  const measures = {revenue:'Revenue (₹ cr)', pat:'Net profit (₹ cr)', growth:'Revenue YoY (%)',
    opm:'Operating margin (%)', margin:'Net margin (%)'};
  function metric(q, key) {
    if (key === 'growth') return q?.yoy?.revenue?.pct;
    if (key === 'margin' || key === 'opm') return q?.ratios?.[key === 'margin' ? 'net_margin_pct' : 'opm_pct'];
    const n = q?.values?.[key];
    return valid(n) ? n / 1e7 : null;
  }

  function reconcile(g, filings) {
    // Preserve the last verified outcome when a period drops out of the feed.
    const row = filings?.basis === g.basis && g.given < g.period &&
      filings.rows?.find(q => q.period_end === g.period);
    const actual = row && metric(row, g.metric);
    return valid(actual) ? {...g, actual, filing:row.source || ''} : g;
  }

  function outcome(g) {
    if (!valid(g.actual)) return 'Pending';
    return (g.op === 'gte' ? g.actual >= g.target : g.actual <= g.target) ? 'Met' : 'Missed';
  }

  function flags(d, q, today) {
    const result = [];
    if (d.review && d.review <= today) result.push('Review due');
    for (const k of ['growth', 'margin']) {
      if (!valid(d[k])) continue;
      const actual = metric(q, k);
      if (!valid(actual)) result.push(measures[k] + ' unavailable');
      else if (actual < d[k]) result.push(measures[k].replace(' (%)','') + ' below ' + d[k] + '%');
    }
    if (d.guidance?.some(g => outcome(g) === 'Missed')) result.push('Missed guidance');
    return result;
  }

  function earnings(rows) {
    const q = rows?.[0];
    if (!q) return [];
    const year = q.yoy_against && rows.find(r => r.label === q.yoy_against);
    const gap = (Date.parse(q.period_end) - Date.parse(rows[1]?.period_end)) / 86400000;
    const prior = gap >= 80 && gap <= 100 ? rows[1] : null;
    const changes = [];
    for (const [key, name, pp] of [['revenue','Revenue'],['pat','Profit'],['opm','Operating margin',true],
      ['margin','Net margin',true],['finance_cost','Finance costs'],['other_income','Other income']]) {
      const current = metric(q,key);
      if (!valid(current)) continue;
      const delta = (from, yoy) => {
        const was = metric(from,key);
        if (valid(was)) {
          if (pp) return current - was;
          if (was < 0 && current >= 0) return 'Loss reversed';
          if (was >= 0 && current < 0) return 'Turned negative';
          if (was !== 0) return (current - was) / Math.abs(was) * 100;
        }
        return yoy && !pp ? q.yoy?.[key]?.pct : null;
      };
      const annual = delta(year, true), sequential = delta(prior, false);
      const material = v => typeof v === 'string' || (valid(v) && Math.abs(v) >= (pp ? 1 : 10));
      changes.push({name, current, pp, annual, sequential, material:material(annual) || material(sequential)});
    }
    return changes;
  }

  // Full investment in the comparison index is the counterfactual. Security
  // excess = local P&L minus the return on the same initial capital in the index.
  function attribution(clients, benchmark, sector = false, lifetime = false) {
    const map = new Map();
    let start = 0, missing = 0, total = 0;
    function add(name, capital, move, incomplete = false) {
      const row = map.get(name) || {name, capital:0, move:0, incomplete:false};
      row.capital += capital;
      row.move += move;
      row.incomplete ||= incomplete;
      map.set(name, row);
      start += capital;
      total += move;
    }
    for (const c of clients) {
      for (const h of c.holdings) {
        const known = h.priced && (lifetime ? valid(h.pnl) : h.prev_close > 0 && valid(h.day_change));
        if (!known) missing++;
        const move = known ? (lifetime ? h.pnl : h.day_change) : 0;
        add(sector ? h.sector || 'Unclassified' : h.symbol, h.value - move, move, !known);
      }
      if (lifetime) {
        for (const sale of c.closed || []) add(sale.symbol, 0, sale.pnl);
        add('Dividends', 0, c.dividends);
        add('Charges', 0, -c.charges);
      } else add('Cash', c.cash, 0);
    }
    const relative = !lifetime && !missing && valid(benchmark) && start > 0;
    const rows = [...map.values()].map(r => ({...r, weight:start > 0 ? 100*r.capital/start : null,
      bps:start > 0 ? 10000*r.move/start : null,
      excess:relative ? 10000*(r.move - r.capital * benchmark/100)/start : null}))
      .sort((a,b) => (b.excess ?? b.move) - (a.excess ?? a.move));
    const ret = start > 0 && !lifetime ? 100*total/start : null;
    return {rows, total, missing, ret, excess:relative ? ret - benchmark : null};
  }

  // Indicative pre-trade constraints, in percentage points of current NAV.
  const limits = {conservative:[5,20], moderate:[10,30], aggressive:[15,40]};
  function clientLimits(c) {
    const guide=limits[c.risk];
    return guide ? [c.stock_limit_pct ?? guide[0],guide[1]] : null;
  }
  function suitability(c, symbol, sector, target, months, risk) {
    const reasons = [], h = c.holdings.find(row => row.symbol === symbol);
    const now = c.value > 0 ? 100 * (h?.value || 0) / c.value : null;
    const amount = valid(now) ? (target - now) * c.value / 100 : null;
    const cap = clientLimits(c);
    const increasing = amount > 0.01;
    const sectorWeight = sector && valid(now) ? target + c.holdings.reduce((total, r) =>
      total + (r.symbol !== symbol && r.sector === sector ? 100*r.value/c.value : 0), 0) : null;
    if (!valid(now)) reasons.push('No positive portfolio value');
    if (c.status !== 'active') reasons.push('Inactive mandate');
    if (!cap) reasons.push('Risk profile missing');
    if (c.holdings.some(r => !r.priced)) reasons.push('Unpriced holdings');
    if (increasing && (!valid(c.cash) || amount > c.cash + .01)) reasons.push('Insufficient cash');
    if (target > 0) {
      if (!risk) reasons.push('Assess stock risk');
      else if (cap && Number(risk) > Object.keys(limits).indexOf(c.risk) + 1) reasons.push('Stock risk above profile');
      if (cap && target > cap[0]) reasons.push('Stock limit ' + cap[0] + '%');
      if (cap && sectorWeight > cap[1]) reasons.push('Sector limit ' + cap[1] + '%');
      if (!sector || c.holdings.some(r => !r.sector)) reasons.push('Sector data incomplete');
      if (!c.risk_fit?.fit) reasons.push('Portfolio risk unknown');
      if (c.risk_fit?.fit === 'above') reasons.push('Portfolio risk above profile');
      if (!valid(c.goal_view?.days_left)) reasons.push('Confirm time horizon');
      else if (c.goal_view.days_left < months * 365.25/12) reasons.push('Goal falls inside holding period');
    }
    return {now, amount, sectorWeight, reasons};
  }

  return {dcf, valuation, measures, metric, earnings, reconcile, outcome, flags, attribution, limits, clientLimits, suitability};
});
