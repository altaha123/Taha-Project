/* Two things the portfolio page says about its own data.
 *
 * Where the prices came from: the footer used to print the first row's
 * source, so "Dhan (live)" could sit over a board where most rows were priced
 * from an old scan. It now names every source and how many rows each priced.
 *
 * What went wrong: a gateway's 502 is an HTML page, and reading it as JSON
 * put "Unexpected token '<'" in front of the reader. An answer that is not
 * JSON now reads as the plain sentence the page already had for that call.
 */
'use strict';
const assert = require('node:assert/strict');

global.window = {};
global.document = {
  getElementById: () => null,
  createElement: () => ({ style: {}, classList: { add() {} }, setAttribute() {}, appendChild() {} })
};
require('./portfolio.js');
const P = global.window.AltahaPortfolio;

// ── The price-source line ────────────────────────────────────────────────────

const src = P.sourceLine;
assert.equal(src(['Dhan (live)', 'Dhan (live)']), 'Dhan (live)', 'one source is just its name');
assert.equal(src(['Dhan (live)', 'Universe scan price', 'Universe scan price', 'Universe scan price']),
  'Universe scan price · 1 from Dhan (live)', 'the commonest source leads, not the first row');
assert.equal(src(['Dhan (live)', 'Dhan (live)', 'Dhan (live)', 'Universe scan price']),
  'Dhan (live) · 1 from the last scan');
assert.equal(src(['Dhan (live)', 'Dhan (live)', 'Yahoo Finance (daily, delayed)', 'Universe scan price', 'Universe scan price']),
  'Dhan (live) · 2 from the last scan · 1 from Yahoo Finance (daily, delayed)');
assert.equal(src(['Dhan (live)', undefined]), 'Dhan (live) · 1 from delayed', 'a row with no source is counted, not hidden');
assert.equal(src([]), 'delayed');
assert.equal(src(null), 'delayed');

// ── An answer that is not JSON ───────────────────────────────────────────────

const html = { ok: false, status: 502, json: () => Promise.reject(new SyntaxError("Unexpected token '<'")) };
const said = { ok: false, status: 429, json: () => Promise.resolve({ detail: 'Too many requests. Wait a minute.' }) };
const bare = { ok: false, status: 404, json: () => Promise.resolve({}) };
const good = { ok: true, status: 200, json: () => Promise.resolve({ job_id: 'j1' }) };
const page = { ok: true, status: 200, json: () => Promise.reject(new SyntaxError("Unexpected token '<'")) };

function refused(res, fallback) {
  return P.readJson(res, fallback).then(
    function () { assert.fail('an answer that failed was read as a good one'); },
    function (e) { return e; });
}

(async function () {
  let e = await refused(html, 'Analysis could not start.');
  assert.equal(e.message, 'Analysis could not start.', 'not the parser\'s own words');
  assert.equal(e.status, 502, 'the status is kept, so the poll still knows a 404 from a blip');

  e = await refused(said, 'Analysis unavailable');
  assert.equal(e.message, 'Too many requests. Wait a minute.', 'what the server said is still shown');
  assert.equal(e.status, 429);

  e = await refused(bare, 'Analysis unavailable');
  assert.equal(e.message, 'Analysis unavailable');
  assert.equal(e.status, 404);

  e = await refused(page, 'Analysis unavailable');
  assert.equal(e.message, 'Analysis unavailable', 'a 200 that is not JSON is not an answer either');

  assert.deepEqual(await P.readJson(good, 'Analysis could not start.'), { job_id: 'j1' });

  console.log('Portfolio answers: the price footer names every source, and a broken answer reads as a sentence.');
})().catch(function (err) { console.error(err); process.exit(1); });
