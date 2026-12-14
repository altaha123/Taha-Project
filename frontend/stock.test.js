// Exercise the stock page's own functions without starting a network request.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync(__dirname + '/stock.js', 'utf8');
const box = {querySelectorAll: () => []};
const sandbox = {window: {}, document: {getElementById: () => box}};
vm.runInNewContext(source.replace("if (document.readyState === 'loading') {",
  "window.test = {yearPlan, paintTimeMachine, valSolveImplied}; return; if (false) {"), sandbox);
const {yearPlan, paintTimeMachine, valSolveImplied} = sandbox.window.test;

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
console.log('Stock valuation and Time Machine checks passed');
