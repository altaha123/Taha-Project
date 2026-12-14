// Exercise the stock page's own functions without starting a network request.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync(__dirname + '/stock.js', 'utf8');
const box = {querySelectorAll: () => []};
const sandbox = {window: {}, document: {getElementById: () => box}};
vm.runInNewContext(source.replace("if (document.readyState === 'loading') {",
  "window.test = {yearPlan, paintTimeMachine, valSolveImplied, scoreMoves, matchedPrices}; return; if (false) {"), sandbox);
const {yearPlan, paintTimeMachine, valSolveImplied, scoreMoves, matchedPrices} = sandbox.window.test;

// A zero dividend must not silently become a 20% payout when JS takes over.
assert.equal(valSolveImplied(20, 20, 12, 5, 0), 12);
assert.ok(valSolveImplied(20, 20, 12, 5, null) < 12);

// Exchange midnight is still the previous UTC day. Include a leap year
// and an anniversary that falls on a weekend.
const rows = [];
for (let ms = Date.UTC(2023, 0, 25); ms <= Date.UTC(2024, 0, 31); ms += 86400000) {
  const d = new Date(ms);
  if (d.getUTCDay() % 6) rows.push([ms / 1000 - 19800, 0, 0, 0, 100 + d.getUTCMonth()]);
}
const plan = yearPlan(rows, 'INR');
assert.equal(plan.start, '2023-01-31');
assert.equal(plan.end, '2024-01-31');
assert.equal(plan.purchases.length, 12);
assert.equal(plan.purchases[0].factor, 1.07);
assert.equal(plan.purchases[1].close, 101); // Feb 28
assert.equal(plan.purchases[3].close, 104); // Apr 30 was Sunday, use May 1
assert.equal(plan.purchases[11].factor, Math.pow(1.07, 30 / 365));
const closes = rows.slice(plan.purchases[0].index).map(row => row[4]);
paintTimeMachine(closes, 'INR', plan);
assert.match(box.innerHTML, /₹1,07,000/);
assert.equal(box.hidden, false);
for (const invalid of [rows.slice(-20), rows.slice(-150), rows.slice().reverse(),
    rows.filter((_, i) => i < 50 || i > 80), rows.concat([[null, 0, 0, 0, 110]])]) {
  assert.equal(yearPlan(invalid, 'INR'), null);
}
paintTimeMachine(closes, 'INR', null);
assert.equal(box.hidden, true);

// Confidence and changing pillar weights must both enter the point bridge.
const old = {final_score: 60, confidence: .5, contribution: [
  {pillar: 'quality', weight: .75, pillar_score: 80},
  {pillar: 'growth', weight: .25, pillar_score: 40}
]};
const now = {final_score: 54, confidence: .8, contribution: [
  {pillar: 'quality', weight: .5, pillar_score: 70},
  {pillar: 'momentum', weight: .5, pillar_score: 40}
]};
const moves = scoreMoves(old, now);
assert.equal(moves.length, 3);
assert.equal(moves.reduce((sum, m) => sum + m.delta, 0), -6);
assert.equal(moves.find(m => m.name === 'Growth').delta, 1.25);
assert.equal(scoreMoves(old, {...now, final_score: 59}).length, 0);
assert.equal(scoreMoves(null, now).length, 0);
const index = new Map([['2023-01-25', 18000], ['2023-01-26', 18100]]);
assert.equal(matchedPrices(rows.slice(0, 2), index, 'INR').length, 2);
assert.equal(matchedPrices(rows.slice(0, 3), index, 'INR').length, 1);
assert.equal(matchedPrices(rows.slice(0, 2), index, 'USD').length, 1);
index.set('2023-01-27', 18300);
index.delete('2023-01-26');
const comparison = matchedPrices(rows.slice(0, 3), index, 'INR');
assert.deepEqual(Array.from(comparison[1]), [18000, null, 18300]);
console.log('Stock overview checks passed');
