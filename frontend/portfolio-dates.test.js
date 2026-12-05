/* The buy date read out of a broker's file.
 *
 * A date in a file is a calendar day, not a moment. It used to be handed to
 * Date, read at local midnight and written back in UTC, so in India
 * "05-Jan-2024" came out as the 4th. "12.11.2026" (12 November, as India
 * writes it) was read the American way as 11 December, and "12/31/2024" was
 * stored as month 31. Today's-change and holding-period figures hang off this
 * date, so it is worked out by arithmetic and an impossible one is refused.
 */
'use strict';
process.env.TZ = 'Asia/Kolkata';       // where the readers are, and where the old code went wrong
const assert = require('node:assert/strict');

global.window = {};
global.document = {
  getElementById: () => null,
  createElement: () => ({ style: {}, classList: { add() {} }, setAttribute() {}, appendChild() {} })
};
require('./portfolio.js');
const P = global.window.AltahaPortfolio;
const d = P.cleanDate;

// ── India's order is the default: day, month, year ───────────────────────────

assert.equal(d('05-01-2024'), '2024-01-05');
assert.equal(d('05/01/2024'), '2024-01-05');
assert.equal(d('12.11.2026'), '2026-11-12', '12 November, not 11 December');
assert.equal(d('5/1/24'), '2024-01-05', 'short day, month and year');
assert.equal(d(' 31-12-2023 '), '2023-12-31');
assert.equal(d('05-01-2024 10:15:00'), '2024-01-05', 'a time after the date is ignored');

// ── A month by name, with no step through a time zone ────────────────────────

assert.equal(d('05-Jan-2024'), '2024-01-05', 'not the 4th in India');
assert.equal(d('5 January 2024'), '2024-01-05');
assert.equal(d('01-Mar-24'), '2024-03-01');
assert.equal(d('05/Sept/2024'), '2024-09-05');
assert.equal(d('Jan 5, 2024'), '2024-01-05');
assert.equal(d('January 5 2024'), '2024-01-05');
assert.equal(d('31-Dec-2023'), '2023-12-31', 'the last day of a year stays in that year');

// ── Year first ───────────────────────────────────────────────────────────────

assert.equal(d('2024-01-05'), '2024-01-05');
assert.equal(d('2024-01-05T00:00:00+05:30'), '2024-01-05');
assert.equal(d('2024/1/5'), '2024-01-05');
assert.equal(d('2024.01.05'), '2024-01-05');

// ── Month first only when day-first is impossible ────────────────────────────

assert.equal(d('12/31/2024'), '2024-12-31', 'there is no month 31, so this is 31 December');
assert.equal(d('1/13/2024'), '2024-01-13');
assert.equal(d('13/1/2024'), '2024-01-13');

// ── An impossible date is no date ────────────────────────────────────────────

assert.equal(d('13/13/2024'), null);
assert.equal(d('31/02/2024'), null, 'February has no 31st');
assert.equal(d('29/02/2023'), null, '2023 is not a leap year');
assert.equal(d('29/02/2024'), '2024-02-29');
assert.equal(d('2024-13-01'), null);
assert.equal(d('2024-02-30'), null);
assert.equal(d('00/01/2024'), null);
assert.equal(d('32-Jan-2024'), null);
assert.equal(d('05-Foo-2024'), null);
assert.equal(d('not a date'), null);
assert.equal(d('45000'), null, 'a bare number is not guessed at');
assert.equal(d(''), null);
assert.equal(d(null), null);
assert.equal(d(undefined), null);

// ── And it reaches the rows an import produces ───────────────────────────────

const rows = P.rowsFromMap([['Symbol', 'Qty', 'Avg', 'Date'],
                            ['TCS', '10', '3500', '05-Jan-2024'],
                            ['INFY', '5', '1500', '12.11.2026'],
                            ['ITC', '1', '400', '13/13/2024']], 0, { symbol: 0, qty: 1, buy: 2, date: 3 });
assert.deepEqual(rows.map(function (r) { return r.date; }), ['2024-01-05', '2026-11-12', null]);

console.log('Portfolio dates: a buy date is read as a calendar day, India\'s order first.');
