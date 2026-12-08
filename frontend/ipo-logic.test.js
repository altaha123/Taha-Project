/* Node test for ipo-logic.js, run by CI. No browser needed.
 *
 * The IPO desk helps a reader decide whether to apply. Everything it decides
 * rather than draws is in ipo-logic.js, and pinned here:
 *
 *   1. Clocks run on India time whatever zone the reader is in, and bidding
 *      shuts at 5 pm on the last day.
 *   2. An application's cost and category, and the chance of allotment, are
 *      arithmetic the reader can check.
 *   3. Filters and orders never lose an issue, and one without a figure
 *      goes last rather than first.
 *   4. The reader's own decisions survive a browser that throws on storage.
 */

const fs = require("fs");
const vm = require("vm");
const assert = require("assert");

const sandbox = { window: {} };
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(__dirname + "/ipo-logic.js", "utf8"), sandbox);
const L = sandbox.window.AltahaIPOLogic;
assert.ok(L, "ipo-logic.js did not register window.AltahaIPOLogic");
assert.strictEqual(typeof require("./ipo-logic.js").countdown, "function", "node can load it too");

let n = 0;
function test(name, fn) { fn(); n++; }
/* Values made inside the vm belong to another realm, so both sides go through JSON. */
const plain = v => (v === undefined ? v : JSON.parse(JSON.stringify(v)));
const eq = (a, b, m) => assert.deepStrictEqual(plain(a), plain(b), m);

/* 12:00 IST on 8 Dec 2026 is 06:30 UTC. */
const noon = Date.UTC(2026, 11, 8, 6, 30);

test("India time, whatever the reader's zone", () => {
  eq(L.ist(noon), { iso: "2026-12-08", minute: 720, dow: 2 });
  eq(L.ist(Date.UTC(2026, 11, 8, 19, 0)), { iso: "2026-12-09", minute: 30, dow: 3 });
  assert.strictEqual(L.at("2026-12-08", 17 * 60), Date.UTC(2026, 11, 8, 11, 30));
  assert.ok(isNaN(L.at("soon", 0)));
  assert.strictEqual(L.dayWords("2026-12-11"), "Fri 11 Dec");
  assert.strictEqual(L.dayWords("2026-12-11", true), "Fri 11 Dec 2026");
  assert.strictEqual(L.dayWords(null), "");
});

test("a span reads in two units", () => {
  assert.strictEqual(L.span(5 * 3600000), "5h 00m");
  assert.strictEqual(L.span(2 * 86400000 + 4 * 3600000 + 5), "2d 4h");
  assert.strictEqual(L.span(12 * 60000 + 8000), "12m 08s");
  assert.strictEqual(L.span(0), "0m");
  assert.strictEqual(L.span(-5), "0m");
});

test("an open issue counts down to 5 pm on its last day", () => {
  const c = L.countdown({ stage: "open", open: "2026-12-04", close: "2026-12-08" }, noon);
  assert.strictEqual(c.kind, "closes");
  assert.strictEqual(c.ms, 5 * 3600000);
  assert.strictEqual(c.text, "Closes today, in 5h 00m");
  assert.strictEqual(c.live, true);
  assert.strictEqual(c.urgent, false);
  const late = L.countdown({ stage: "open", close: "2026-12-08" }, noon + 3 * 3600000);
  assert.strictEqual(late.urgent, true);
  const tomorrow = L.countdown({ stage: "open", close: "2026-12-09" }, noon);
  assert.strictEqual(tomorrow.text, "Closes in 1d 5h");
  const over = L.countdown({ stage: "open", close: "2026-12-08" }, noon + 6 * 3600000);
  eq([over.kind, over.live], ["closed", false]);
});

test("an upcoming issue counts down only when it is near", () => {
  const near = L.countdown({ stage: "upcoming", open: "2026-12-09" }, noon);
  assert.strictEqual(near.text, "Opens in 22h 00m");
  assert.strictEqual(near.live, true);
  const far = L.countdown({ stage: "upcoming", open: "2026-12-15" }, noon);
  assert.strictEqual(far.text, "Opens Tue 15 Dec");
  assert.strictEqual(far.live, false);
});

test("after bidding, the clock names the listing day and says when it is a guess", () => {
  assert.strictEqual(L.countdown({ stage: "closed", listing_expected: "2026-12-11" }, noon).text, "Lists Fri 11 Dec (expected)");
  assert.strictEqual(L.countdown({ stage: "closed", listing: "2026-12-10", listing_expected: "2026-12-11" }, noon).text, "Lists Thu 10 Dec");
  assert.strictEqual(L.countdown({ stage: "listed", listing: "2026-12-03" }, noon).text, "Listed Thu 3 Dec");
  assert.strictEqual(L.countdown({}, noon).text, "Dates to be announced");
  assert.strictEqual(L.countdown(null, noon).live, false);
});

test("progress through the bidding window", () => {
  const i = { open: "2026-12-08", close: "2026-12-08" };
  assert.strictEqual(L.progress(i, L.at("2026-12-08", 600)), 0);
  assert.strictEqual(L.progress(i, L.at("2026-12-08", 810)), 0.5);
  assert.strictEqual(L.progress(i, L.at("2026-12-09", 0)), 1);
  assert.strictEqual(L.progress({}, noon), null);
});

test("figures are written the Indian way", () => {
  assert.strictEqual(L.rupees(14663), "₹14,663");
  assert.strictEqual(L.rupees(123456789), "₹12,34,56,789");
  assert.strictEqual(L.rupees(42.5), "₹42.50");
  assert.strictEqual(L.rupees(-8), "−₹8");
  assert.strictEqual(L.rupees(null), "—");
  assert.strictEqual(L.crore(1112.6), "₹1,113 Cr");
  assert.strictEqual(L.crore(42.31), "₹42.3 Cr");
  assert.strictEqual(L.crore(4.2), "₹4.20 Cr");
  assert.strictEqual(L.times(1.92), "1.92×");
  assert.strictEqual(L.times(43.27), "43.3×");
  assert.strictEqual(L.times(312.4), "312×");
  assert.strictEqual(L.times(undefined), "—");
  assert.strictEqual(L.pct(46.12), "46.1%");
  assert.strictEqual(L.signed(8.94), "+8.9");
  assert.strictEqual(L.signed(-3), "−3.0");
  assert.strictEqual(L.signed(0), "0.0");
});

test("the price shown is the band until there is an issue price", () => {
  assert.strictEqual(L.band({ band_low: 450, band_high: 473, stage: "open" }), "₹450 to ₹473");
  assert.strictEqual(L.band({ band_low: 81, band_high: 81, stage: "open" }), "₹81");
  assert.strictEqual(L.band({ band_low: 163, band_high: 172, issue_price: 172, stage: "listed" }), "₹172");
  assert.strictEqual(L.band({ issue_price: 99 }), "₹99");
  assert.strictEqual(L.band({}), "—");
});

test("what an application costs and which category it is counted in", () => {
  eq(L.application(31, 473, 1), { lots: 1, shares: 31, amount: 14663, bucket: "retail", bucketWords: "Retail (up to ₹2 lakh)" });
  assert.strictEqual(L.application(31, 473, 13).bucket, "retail");          // ₹1,90,619
  assert.strictEqual(L.application(31, 473, 14).bucket, "snii");            // ₹2,05,282
  assert.strictEqual(L.application(31, 473, 69).bucket, "bnii");            // above ₹10 lakh
  assert.strictEqual(L.application(31, 473, 0).lots, 1);
  assert.strictEqual(L.application(null, 473, 1), null);
  assert.strictEqual(L.maxRetailLots(31, 473), 13);
  assert.strictEqual(L.maxRetailLots(1200, 106), 1);
  assert.strictEqual(L.maxRetailLots(0, 0), 0);
  assert.strictEqual(L.bucket(200000), "retail");
  assert.strictEqual(L.bucket(200001), "snii");
  assert.strictEqual(L.bucket(0), null);
});

test("the chance of allotment is shares on offer over shares bid", () => {
  const o = L.odds(8);
  assert.strictEqual(o.chance, 0.125);
  assert.strictEqual(o.oneIn, 8);
  assert.ok(/1 in 8/.test(o.text));
  assert.strictEqual(L.odds(0.6).chance, 1);
  assert.strictEqual(L.odds(1).chance, 1);
  assert.strictEqual(L.odds(null).known, false);
  // It never promises: no figure, no chance.
  assert.strictEqual(L.odds(undefined).chance, null);
});

test("the grey-market arithmetic shows its working", () => {
  eq(L.expected(40, 31, 0.125), { ifAllotted: 1240, weighted: 155 });
  eq(L.expected(-10, 31, 1), { ifAllotted: -310, weighted: -310 });
  assert.strictEqual(L.expected(null, 31, 1), null);
  assert.ok(Math.abs(L.listingGain(172, 189.2) - 10) < 1e-9);
  assert.strictEqual(L.listingGain(0, 10), null);
});

const ISSUES = [
  { symbol: "A", name: "Alpha Tech", stage: "open", board: "main", close: "2026-12-10", times: 1.1, score: 70, size_cr: 600, gmp: { pct: 4 } },
  { symbol: "B", name: "Beta Foods", stage: "open", board: "sme", close: "2026-12-08", times: 12.5, score: null, size_cr: 40 },
  { symbol: "C", name: "Cee Pharma", stage: "open", board: "main", close: "2026-12-09", times: null, score: 55, total_cr: 2000, gmp: { pct: 21 } },
  { symbol: "D", name: "Dee Finance", stage: "upcoming", board: "main", open: "2026-12-12" },
  { symbol: "E", name: "Eee Mills", stage: "listed", board: "sme", listing: "2026-12-03" },
  { symbol: "F", name: "Eff Steel", stage: "listed", board: "main", listing: "2026-12-07" }
];
const syms = rows => rows.map(r => r.symbol);

test("filters keep what they say and nothing else", () => {
  eq(syms(L.keep(ISSUES, { stage: "open" })), ["A", "B", "C"]);
  eq(syms(L.keep(ISSUES, { stage: "open", board: "sme" })), ["B"]);
  eq(syms(L.keep(ISSUES, { stage: "open", board: "all", q: "pharma" })), ["C"]);
  eq(syms(L.keep(ISSUES, { q: "  E " })), ["A", "B", "C", "D", "E", "F"].filter(s => /e/i.test(ISSUES.find(i => i.symbol === s).name + s)));
  eq(syms(L.keep(ISSUES, {})), ["A", "B", "C", "D", "E", "F"]);
  eq(L.keep(null, { stage: "open" }), []);
});

test("an order puts what has no figure last, and loses nothing", () => {
  const open = L.keep(ISSUES, { stage: "open" });
  eq(syms(L.order(open, "closing")), ["B", "C", "A"]);
  eq(syms(L.order(open, "times")), ["B", "A", "C"]);
  eq(syms(L.order(open, "score")), ["A", "C", "B"]);
  eq(syms(L.order(open, "gmp")), ["C", "A", "B"]);
  eq(syms(L.order(open, "size")), ["C", "A", "B"]);
  eq(syms(L.order(open, "nonsense")), ["A", "B", "C"]);
  const listed = L.keep(ISSUES, { stage: "listed" });
  eq(syms(L.order(listed, "recent")), ["F", "E"]);
  eq(syms(L.order(listed, "gain", { gains: { E: 40, F: -5 } })), ["E", "F"]);
  eq(syms(L.order(listed, "gain")), ["E", "F"]);
  assert.strictEqual(open.length, 3, "order must not change the list it is given");
});

test("counts, and the stage to open on", () => {
  eq(L.counts(ISSUES), { open: 3, upcoming: 1, closed: 0, listed: 2 });
  assert.strictEqual(L.firstStage(ISSUES), "open");
  assert.strictEqual(L.firstStage(ISSUES.filter(i => i.stage !== "open")), "upcoming");
  assert.strictEqual(L.firstStage([]), "open");
  L.STAGES.forEach(s => assert.ok(L.SORTS[s.id].length >= 2, "every stage has an order to choose"));
});

test("the ring is full at one times and counts the laps", () => {
  const half = L.ring(0.5, 10);
  assert.ok(Math.abs(half.dash - Math.PI * 10) < 1e-9);
  assert.strictEqual(half.full, false);
  const many = L.ring(3.4, 10);
  assert.ok(Math.abs(many.dash - many.circ) < 1e-9);
  eq([many.full, many.laps], [true, 3]);
  eq([L.ring(null).dash, L.ring(-2).dash], [0, 0]);
});

test("category bars share one scale that always shows the 1× line", () => {
  const s = L.barScale([{ times: 0.4 }, { times: 0.9 }]);
  assert.strictEqual(s.top, 1.25);
  assert.strictEqual(s.one, 80);
  assert.strictEqual(s.width(0.625), 50);
  const big = L.barScale([{ times: 50 }, { times: 2 }, { times: null }]);
  assert.ok(big.width(50) < 100 && big.width(50) > 90);
  assert.ok(big.one < 3);
  assert.strictEqual(big.width(null), 0);
  assert.strictEqual(L.barScale([]).top, 1.25);
});

test("the dial and the sparkline stay inside their box", () => {
  assert.strictEqual(L.dial(50, 10).angle, 0);
  assert.strictEqual(L.dial(150, 10).angle, 90);
  assert.strictEqual(L.dial(null, 10).dash, 0);
  const s = L.spark([10, 20, 15], 100, 30, 0);
  eq(s.points, [[0, 30], [50, 0], [100, 15]]);
  assert.strictEqual(s.d, "M0 30 L50 0 L100 15");
  eq(L.spark([5, 5], 10, 10, 0).points, [[0, 5], [10, 5]]);
  eq(L.spark([7], 10, 10, 0).points, [[5, 5]]);
  assert.strictEqual(L.spark([], 10, 10), null);
  assert.strictEqual(L.spark([null, "x"], 10, 10), null);
});

test("bids at each price come out of the cumulative figures", () => {
  const rows = L.demandAt([{ price: 12, qty: 800 }, { price: 10, qty: 1000 }, { price: 11, qty: 900 }]);
  eq(rows.map(r => [r.price, r.qty]), [[10, 100], [11, 100], [12, 800]]);
  assert.strictEqual(rows[2].share, 80);
  assert.strictEqual(rows[2].height, 100);
  eq(L.demandAt([]), []);
  eq(L.demandAt(null), []);
});

test("a P/E is placed against the peers the prospectus names", () => {
  const s = L.peScale(19.6, { low: 36.06, high: 51.55, avg: 43.81 });
  assert.ok(s.pe < s.low && s.low < s.avg && s.avg < s.high && s.high < 100);
  assert.strictEqual(L.peScale(19.6, {}), null);
  assert.strictEqual(L.peScale(null, { low: 10 }), null);
  assert.strictEqual(L.place(5, 0, 10), 50);
  assert.strictEqual(L.place(50, 0, 10), 100);
  assert.strictEqual(L.place(5, 3, 3), null);
});

test("revenue and profit bars share a scale, oldest year first", () => {
  const bars = L.yearBars([{ label: "FY26", revenue: 200, pat: 20 }, { label: "FY25", revenue: 100, pat: -10 }]);
  eq(bars.map(b => b.label), ["FY25", "FY26"]);
  eq([bars[1].rev, bars[1].prof, bars[1].loss], [100, 10, false]);
  eq([bars[0].rev, bars[0].prof, bars[0].loss], [50, 5, true]);
  eq(L.yearBars([]), []);
  eq(L.yearBars([{ label: "FY26" }]), []);
});

test("the evidence is sorted into its sides", () => {
  const s = L.sides([{ key: "a", tone: "good" }, { key: "b", tone: "bad" }, { key: "c", tone: "mixed" },
                     { key: "d", tone: "unknown" }, { key: "e", tone: "something new" }]);
  eq([s.good.length, s.mixed.length, s.bad.length, s.unknown.length], [1, 1, 1, 2]);
  assert.strictEqual(L.bandWord("for"), "Mostly favourable");
  assert.strictEqual(L.bandWord("thin"), "Not enough read");
  assert.strictEqual(L.bandWord("?"), "");
  // The page weighs evidence. It never tells the reader what to do.
  ["for", "mixed", "against", "thin"].forEach(b => assert.ok(!/apply|subscribe|avoid|buy|sell/i.test(L.bandWord(b))));
});

test("risk factors can be searched and narrowed to one kind", () => {
  const all = [{ n: 1, title: "We incurred a restated loss in Fiscal 2024", tags: ["losses"] },
               { n: 2, title: "Our top five customers contributed 71% of revenue", tags: ["customers"] },
               { n: 3, title: "Our customers may delay payment, a loss to us", tags: ["customers", "working"] }];
  eq(L.findRisks(all, "", null).map(r => r.n), [1, 2, 3]);
  eq(L.findRisks(all, "LOSS", null).map(r => r.n), [1, 3]);
  eq(L.findRisks(all, "customers loss", null).map(r => r.n), [3]);
  eq(L.findRisks(all, "", "customers").map(r => r.n), [2, 3]);
  eq(L.findRisks(all, "top", "losses"), []);
  eq(L.findRisks(null, "x", null), []);
});

test("the reader's own decision is kept, changed and forgotten", () => {
  const mem = {};
  const store = { getItem: k => (k in mem ? mem[k] : null), setItem: (k, v) => { mem[k] = v; } };
  let all = L.saveDecision(store, "integris", "apply", "one lot", 5);
  eq(all, { INTEGRIS: { choice: "apply", note: "one lot", at: 5 } });
  eq(L.loadDecisions(store), all);
  all = L.saveDecision(store, "INTEGRIS", "skip", "", 6);
  assert.strictEqual(all.INTEGRIS.choice, "skip");
  all = L.saveDecision(store, "INTEGRIS", null, "", 7);
  eq(all, {});
  all = L.saveDecision(store, "ACOL", "not a choice", "just a note", 8);
  eq(all, { ACOL: { choice: null, note: "just a note", at: 8 } });
  eq(L.saveDecision(store, "", "apply", "", 9), all);
  assert.strictEqual(L.choiceWord("apply"), "I am applying");
  assert.strictEqual(L.choiceWord("x"), "");
});

test("a browser that throws on storage costs the memory, not the page", () => {
  const broken = { getItem() { throw new Error("denied"); }, setItem() { throw new Error("denied"); } };
  eq(L.loadDecisions(broken), {});
  eq(L.saveDecision(broken, "ACOL", "wait", "", 1), { ACOL: { choice: "wait", note: "", at: 1 } });
  eq(L.loadDecisions(null), {});
  eq(L.loadDecisions({ getItem: () => "[1,2]" }), {});
  eq(L.loadDecisions({ getItem: () => "not json" }), {});
});

test("the notebook does not grow without end", () => {
  const mem = {};
  const store = { getItem: k => (k in mem ? mem[k] : null), setItem: (k, v) => { mem[k] = v; } };
  let all;
  for (let k = 0; k < 70; k++) all = L.saveDecision(store, "S" + k, "wait", "", k + 1);
  assert.strictEqual(Object.keys(all).length, 60);
  assert.ok(!all.S0 && all.S69);
});

test("it asks again quickly only while there is something to wait for", () => {
  assert.strictEqual(L.pollDelay({ reading: true }), 6);
  assert.strictEqual(L.pollDelay({ warming: true }), 6);
  assert.strictEqual(L.pollDelay({ bidding: true, open: true }), 60);
  assert.strictEqual(L.pollDelay({ bidding: true, open: true, detail: true }), 45);
  assert.strictEqual(L.pollDelay({ bidding: true, open: false }), 600);
  assert.strictEqual(L.pollDelay({}), 600);
  assert.strictEqual(L.pollDelay(), 600);
});

console.log("ipo-logic: " + n + " groups passed");
