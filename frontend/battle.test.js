/* Node test for battle.js, run by CI. No browser needed.
 *
 * Stock Battle decides its rounds twice: in the browser, for the page
 * (battle.js), and on the API, for the card a battle is shared as
 * (backend/og.py: battle_read, battle_rounds, battle_verdict). A card that
 * says 6–1 over a page that says 5–2 is the failure, and nothing would crash.
 *
 * tests/fixtures/battle-parity.json holds pairs of /analyze payloads and what
 * comes of each. This file holds battle.js to it, and
 * backend/tests/test_og.py holds og.py to the same file. Change a round on
 * one side and its own test fails until the fixture and the other side agree.
 */

const fs = require("fs");
const vm = require("vm");
const assert = require("assert");

function load(search) {
  const sandbox = {
    window: {}, location: { search: search || "" }, navigator: {}, setTimeout, console, URLSearchParams,
    document: { readyState: "complete", getElementById: () => null, addEventListener() {} },
  };
  sandbox.window.document = sandbox.document;
  vm.createContext(sandbox);
  vm.runInContext(fs.readFileSync(__dirname + "/battle.js", "utf8"), sandbox);
  return sandbox;
}

const B = load().window.AltahaStockBattle;
assert.ok(B && B.read && B.rounds && B.verdict, "battle.js did not register its three deciders");

const cases = JSON.parse(fs.readFileSync(__dirname + "/tests/fixtures/battle-parity.json", "utf8"));
assert.ok(cases.length >= 9, "the parity fixture has lost its cases");

// The fixture comes out of this realm's JSON; the answers out of the script's.
const plain = v => JSON.parse(JSON.stringify(v));

for (const c of cases) {
  const A = B.read(c.a, c.symA), Z = B.read(c.b, c.symB), res = B.rounds(A, Z);
  const pick = F => ({ sym: F.sym, name: F.name, sector: F.sector, band: F.band, isLender: F.isLender, axes: F.axes });
  assert.deepStrictEqual(plain(pick(A)), c.expect.a, c.name + ": corner A");
  assert.deepStrictEqual(plain(pick(Z)), c.expect.b, c.name + ": corner B");
  assert.deepStrictEqual(plain(res.rounds), c.expect.rounds, c.name + ": the rounds");
  assert.deepStrictEqual([res.winsA, res.winsB, res.ties, res.champ],
    [c.expect.winsA, c.expect.winsB, c.expect.ties, c.expect.champ], c.name + ": the tally");
  assert.strictEqual(B.verdict(A, Z, res), c.expect.verdict, c.name + ": the verdict");
}

/* ── a round is decided on the figures as printed ──────────────────────── */

const stock = (score, extra) => Object.assign({ scoring: { score }, technical: {}, fundamental: {}, ratios: {} }, extra);
let res = B.rounds(B.read(stock(53.6), "A"), B.read(stock(54.4), "B"));
assert.deepStrictEqual([res.rounds[0].aTxt, res.rounds[0].bTxt, res.rounds[0].win], ["54 / 100", "54 / 100", "tie"],
  "two corners that print the same score were given a winner");
res = B.rounds(B.read(stock(53.4), "A"), B.read(stock(53.6), "B"));
assert.deepStrictEqual([res.rounds[0].aTxt, res.rounds[0].bTxt, res.rounds[0].win], ["53 / 100", "54 / 100", "b"]);

/* ── a lender has no ROCE round; "Financial Services" alone is not one ─── */

const labels = (a, b) => B.rounds(B.read(a, "A"), B.read(b, "B")).rounds.map(r => r.label);
const withRoce = extra => stock(50, Object.assign({ ratios: { roce: 10 } }, extra));
assert.ok(labels(withRoce(), withRoce()).includes("ROCE"));
for (const lender of [{ sector: "Private Bank" }, { scoring: { score: 50, model: { key: "lender" } } }]) {
  assert.ok(!labels(withRoce(lender), withRoce()).includes("ROCE"),
    "a lender was given a ROCE round: " + JSON.stringify(lender));
}
/* /analyze puts the sector under `profile`. An exchange or an asset manager
   is "Financial Services" there and has a ROCE worth comparing: for these
   payloads a lender is one the scoring model calls a lender. */
assert.ok(labels(withRoce({ profile: { sector: "Financial Services" }, scoring: { score: 50, model: { key: "compounder" } } }),
                 withRoce()).includes("ROCE"), "an exchange lost its ROCE round to its sector's name");

/* ── what the share sheet is handed ────────────────────────────────────── */

const first = cases[0];
const A = B.read(first.a, first.symA), Z = B.read(first.b, first.symB), r0 = B.rounds(A, Z);
const payload = plain(B.payload(A, Z, r0));
assert.deepStrictEqual([payload.kind, payload.a, payload.b, payload.wins_a, payload.wins_b, payload.champ],
  ["battle", "RELTD", "HAL", 1, 6, "b"]);
assert.ok(payload.rounds.length === 7 && !payload.rounds.some(r => r.label === "Market Cap"),
  "the post's rounds must be the scored ones");
assert.deepStrictEqual(payload.rounds[0], { label: "Altaha Score", a: "36 / 100", b: "54 / 100", win: "b" });
assert.ok(!/1995|1836|2315/.test(JSON.stringify(payload)), "a price level reached the share payload");

/* ── a shared battle fills both corners from its address ───────────────── */

// The opening fight is state.a against state.b, and fight() writes both into the two boxes.
const opening = search => {
  const s = load(search), boxes = {};
  const el = () => ({ value: "", innerHTML: "", addEventListener() {}, setAttribute() {}, removeAttribute() {},
                      querySelectorAll: () => [], classList: { add() {}, remove() {}, toggle() {} } });
  s.document.getElementById = id => (boxes[id] = boxes[id] || el());
  s.fetch = () => new Promise(() => {});
  s.window.AltahaStockBattle.mount();
  return [boxes["sba-in-a"].value, boxes["sba-in-b"].value];
};
assert.deepStrictEqual(opening(""), ["BEL", "HAL"]);
assert.deepStrictEqual(opening("?go=battle&a=reltd&b=HAL.NS"), ["RELTD", "HAL"]);
assert.deepStrictEqual(opening("?go=battle&a=M%26M&b=BAJAJ-AUTO"), ["M&M", "BAJAJ-AUTO"]);
// Half an address, the same stock twice, or another tool's parameters: the default pair.
assert.deepStrictEqual(opening("?go=battle&a=TCS"), ["BEL", "HAL"]);
assert.deepStrictEqual(opening("?go=battle&a=TCS&b=tcs"), ["BEL", "HAL"]);
assert.deepStrictEqual(opening("?go=wow&a=TCS&b=INFY"), ["BEL", "HAL"]);

console.log("battle.js: " + cases.length + " parity cases, printed-figure rounds, lenders, the share payload and the shared address");
