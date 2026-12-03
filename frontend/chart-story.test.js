/* node frontend/chart-story.test.js

   chart-story.js decides what gets drawn on a chart the moment it opens, so
   a mistake here is a line on the wrong candles in front of every reader.
   It is checked three ways:

   - against two real charts (Aarti Pharmalabs and Quality Power, daily, to
     3 Dec 2026) whose marks were first drawn by hand by a person, so the
     expected answer did not come from this code
   - against shapes built from arithmetic, where the right answer is known
     exactly and the mirror image must read as the mirror
   - against noise and broken input, where the right answer is to say little
     and never to throw */
const assert = require('node:assert/strict');
const S = require('./chart-story.js');

const fixture = name => require('./tests/fixtures/' + name + '.json').candles
  .map(c => ({ time: c[0], open: c[1], high: c[2], low: c[3], close: c[4], volume: c[5] }));
const day = t => new Date(t * 1000).toISOString().slice(0, 10);
const near = (got, want, tol, what) =>
  assert.ok(Math.abs(got - want) <= tol, `${what}: got ${got}, want ${want} (within ${tol})`);
const of = (r, type) => r.items.filter(i => i.type === type);

/* ── Aarti Pharmalabs: triangle, HH/HL, resistance, tight range, BO candle ── */
{
  const rows = fixture('story-aartipharm'), r = S.read(rows);
  assert.ok(r.ok, 'the chart is read');

  /* May to August: a falling line over the highs, a rising one under the
     lows, ended by the gap of 10 August on enormous volume. */
  const tri = r.structures.find(s => s.name === 'Symmetrical triangle' && day(rows[s.i0 + r.offset].time) === '2026-05-05');
  assert.ok(tri, 'the summer triangle is found, starting at the May high');
  assert.equal(day(rows[tri.brk + r.offset].time), '2026-08-10');
  assert.equal(tri.side, 1, 'it broke upward');
  assert.ok(tri.edge.p1 < tri.edge.p0 && tri.far.p1 > tri.far.p0, 'falling top, rising floor');
  const gap = of(r, 'break').find(b => day(b.at.t) === '2026-08-10');
  assert.ok(gap && gap.vol > 10, 'the breakout candle carries its volume multiple');

  /* The October high, held for six weeks, broken on 12 November. */
  const res = r.structures.find(s => s.kind === 'level' && day(rows[s.i0 + r.offset].time) === '2026-09-30');
  assert.ok(res, 'the October resistance is found');
  near(res.edge.p0, 1002.4, 0.01, 'resistance level');
  assert.equal(day(rows[res.brk + r.offset].time), '2026-11-12');
  const line = of(r, 'line').find(l => l.label === 'Resistance' && day(l.a.t) === '2026-09-30');
  assert.ok(line && line.a.p === line.b.p, 'drawn as a flat line labelled Resistance');

  /* Thirteen candles between 979.65 and 1068.4, then today's candle. */
  const box = of(r, 'box').pop();
  assert.equal(day(box.a.t), '2026-11-13');
  assert.equal(day(box.b.t), '2026-12-02');
  near(box.a.p, 1068.4, 0.01, 'range top');
  near(box.b.p, 979.65, 0.01, 'range bottom');

  const bo = of(r, 'break').filter(b => b.recent);
  assert.equal(bo.length, 1, 'exactly one candle is THE breakout candle');
  assert.equal(bo[0].text, 'BO candle');
  assert.equal(bo[0].at.i, rows.length - 1, 'and it is the newest one');
  assert.equal(bo[0].at.p, rows[rows.length - 1].high, 'marked at its high');

  /* The swings a person labelled on this chart, and how. */
  const sw = Object.fromEntries(of(r, 'swing').map(s => [day(s.at.t), s.text]));
  assert.equal(sw['2026-08-11'], 'HH');
  assert.equal(sw['2026-09-16'], 'HL');
  assert.equal(sw['2026-09-30'], 'HH');
  assert.equal(sw['2026-10-23'], 'HL');

  assert.match(r.notes[0].text, /^Tight range: 13 bars .* Broken upward by the close of 03 Dec 26/);
  assert.ok(r.notes.some(n => /Symmetrical triangle, 67 bars from 05 May 26\. Broken upward by the close of 10 Aug 26 on 22\.\d times its usual volume\./.test(n.text)));
}

/* ── Quality Power: descending triangle, resistance, BO candle, volume ───── */
{
  const rows = fixture('story-qpower'), r = S.read(rows);
  const tri = r.structures.find(s => s.name === 'Descending triangle');
  assert.ok(tri, 'the descending triangle is found');
  assert.equal(day(rows[tri.i0 + r.offset].time), '2026-06-19');
  assert.equal(day(rows[tri.brk + r.offset].time), '2026-08-10');
  assert.ok(Math.abs(tri.far.p1 - tri.far.p0) < 0.25 * Math.abs(tri.edge.p1 - tri.edge.p0), 'a flat floor under a falling top');

  const last = r.structures[r.structures.length - 1];
  assert.equal(last.kind, 'level');
  near(last.edge.p0, 1681, 0.01, 'the October high is the resistance');
  assert.equal(last.brk + r.offset, rows.length - 1, 'broken by the newest candle');
  assert.equal(of(r, 'break').filter(b => b.recent).length, 1);
  assert.equal(of(r, 'volume')[0].text, 'Volume buildup');
  assert.match(r.notes[0].text, /resistance at 1681.*Broken upward by the close of 03 Dec 26 on 1\.6 times its usual volume/);

  /* The day before the breakout the same line is there, unbroken, and no
     candle is called a breakout. Nothing is read from candles that have not
     happened. */
  const before = S.read(rows.slice(0, -1));
  const open = before.structures[before.structures.length - 1];
  near(open.edge.p0, 1681, 0.01, 'same level a day earlier');
  assert.equal(open.brk, -1, 'not yet broken');
  assert.equal(of(before, 'break').filter(b => b.recent).length, 0);
  assert.ok(of(before, 'line').some(l => l.open && l.label === 'Resistance'), 'drawn as a live line');
  assert.match(before.notes.find(n => /1681/.test(n.text)).text, /not yet broken/);
}

/* ── Built shapes ────────────────────────────────────────────────────────── */

/* A candle series from a list of closes: small bodies, small wicks, so the
   shape is in the closes and nowhere else. */
function series(closes, vol) {
  return closes.map((c, i) => {
    const o = i ? closes[i - 1] : c;
    return { time: 1700000000 + i * 86400, open: o, high: Math.max(o, c) + 0.4, low: Math.min(o, c) - 0.4,
             close: c, volume: vol ? vol(i) : 1000 };
  });
}
const flip = rows => rows.map(r => ({ time: r.time, open: 300 - r.open, high: 300 - r.low, low: 300 - r.high,
                                      close: 300 - r.close, volume: r.volume }));
function ramp(from, to, n) { const a = []; for (let i = 1; i <= n; i++) a.push(from + (to - from) * i / n); return a; }

/* A run up to 120, three failures there with real pullbacks between, then a
   close through it on four times the volume. */
const flat = [].concat(ramp(80, 100, 40), ramp(100, 120, 14), ramp(120, 106, 10), ramp(106, 119.6, 10),
                       ramp(119.6, 108, 9), ramp(108, 119.7, 9), ramp(119.7, 112, 6), ramp(112, 119, 6), [124, 126]);
{
  const rows = series(flat, i => i === flat.length - 2 ? 4000 : 1000), r = S.read(rows);
  const s = r.structures[r.structures.length - 1];
  assert.equal(s.kind, 'level');
  assert.equal(s.side, 1);
  near(s.edge.p0, 120.4, 0.01, 'the level is the first high');
  assert.ok(s.edge.touches >= 3, 'each return to it is a touch');
  assert.equal(s.brk, flat.length - 2, 'broken by the first close above it');
  const b = of(r, 'break').pop();
  assert.equal(b.text, 'BO candle');
  near(b.vol, 4, 0.01, 'volume against the twenty bars before');

  /* Upside down, every word turns over and every bar stays where it was. */
  const m = S.read(flip(rows)), t = m.structures[m.structures.length - 1];
  assert.equal(t.side, -1);
  assert.equal(t.i0, s.i0);
  assert.equal(t.brk, s.brk);
  near(t.edge.p0, 300 - 120.4, 0.01, 'mirrored level');
  assert.equal(of(m, 'break').pop().text, 'Breakdown candle');
  assert.ok(of(m, 'line').some(l => l.label === 'Support'));
  assert.match(m.notes.find(n => /Broken downward/.test(n.text)).text, /upport at 179\.6/);
}

/* A wick through a level is a touch, not a break: the same shape, but the
   candle that pokes above closes back under. */
{
  const rows = series(flat.slice(0, -2).concat([118.5, 118]));
  rows[rows.length - 2].high = 121.2;
  const r = S.read(rows), s = r.structures[r.structures.length - 1];
  assert.equal(s.brk, -1, 'no close above, no breakout');
  assert.equal(of(r, 'break').filter(b => b.recent).length, 0);
}

/* A break that fails is not kept as a break. Price closes above 120, then
   falls straight back through it. */
{
  const r = S.read(series(flat.concat(ramp(126, 104, 8))));
  assert.ok(!r.structures.some(s => s.kind === 'level' && s.brk === flat.length - 2), 'the failed break is withdrawn');
}

/* ── Rules that hold on any chart ────────────────────────────────────────── */
function noise(n, seed) {
  let s = seed, px = 500;
  const rnd = () => { s = (s * 1103515245 + 12345) & 0x7fffffff; return s / 0x7fffffff; };
  const out = [];
  for (let i = 0; i < n; i++) {
    const o = px, c = Math.max(5, o * (1 + (rnd() - 0.5) * 0.04));
    out.push({ time: 1600000000 + i * 86400, open: o, high: Math.max(o, c) * (1 + rnd() * 0.01),
               low: Math.min(o, c) * (1 - rnd() * 0.01), close: c, volume: Math.round(1e5 + rnd() * 9e5) });
    px = c;
  }
  return out;
}
for (const rows of [fixture('story-aartipharm'), fixture('story-qpower'), noise(700, 3), noise(700, 11), noise(90, 5)]) {
  const r = S.read(rows);
  assert.ok(r.ok);
  /* Every mark sits on a real candle, at that candle's own time. */
  const points = [];
  r.items.forEach(it => ['a', 'b', 'at'].forEach(k => it[k] && points.push(it[k])) || (it.pts || []).forEach(q => points.push(q)));
  points.forEach(q => {
    assert.ok(Number.isInteger(q.i) && q.i >= 0 && q.i < rows.length, 'index on the chart');
    assert.equal(q.t, rows[q.i].time, 'time matches the candle');
    assert.ok(Number.isFinite(q.p), 'a real price');
  });
  /* A break is a close beyond the line it broke, on the side it broke to. */
  r.structures.filter(s => s.brk >= 0).forEach(s => {
    const c = rows[s.brk + r.offset].close;
    assert.ok(s.side > 0 ? c > s.edge.p1 : c < s.edge.p1, 'closed beyond the line');
    assert.equal(s.end, s.brk);
  });
  /* One reading per stretch of candles. */
  r.structures.forEach((a, i) => r.structures.slice(i + 1).forEach(b => {
    const live = a.side !== b.side && a.brk < 0 && b.brk < 0 && !a.far && !b.far && !a.arc && !b.arc;
    const o = Math.min(a.end, b.end) - Math.max(a.i0, b.i0);
    assert.ok(live || o <= 0.25 * Math.min(a.end - a.i0, b.end - b.i0) + 1e-9, 'structures do not share candles');
  }));
  assert.ok(of(r, 'break').filter(b => b.recent).length <= 1, 'at most one newest breakout');
  assert.deepEqual(S.read(rows).items, r.items, 'the same candles read the same way twice');
}

/* Only the newest 520 bars are read, and the marks still land on the right
   candles of the longer array. */
{
  const tail = fixture('story-aartipharm'), rows = noise(400, 9).map((r, i) => Object.assign(r, { time: tail[0].time - (400 - i) * 86400 })).concat(tail);
  const r = S.read(rows);
  assert.equal(r.offset, rows.length - 520);
  const bo = of(r, 'break').find(b => b.recent);
  assert.equal(bo.at.i, rows.length - 1);
}

/* Too little, or broken, input is refused rather than guessed at. */
assert.equal(S.read([]).ok, false);
assert.equal(S.read(null).ok, false);
assert.equal(S.read(noise(40, 1)).ok, false);
{
  const rows = noise(200, 2);
  rows[150] = { time: rows[150].time, open: 1, high: 1, low: 2, close: 1 };
  const r = S.read(rows);
  assert.equal(r.ok, false, 'a candle with its high under its low stops the reading');
  assert.deepEqual(r.items, []);
}
/* No volume at all (an index) still reads; it simply says nothing of volume. */
{
  const r = S.read(fixture('story-qpower').map(x => Object.assign({}, x, { volume: 0 })));
  assert.ok(r.ok && r.structures.length);
  assert.equal(of(r, 'volume').length, 0);
  assert.ok(of(r, 'break').every(b => b.vol == null));
  assert.ok(!r.notes.some(n => /volume/i.test(n.text)));
}

console.log('chart-story.test.js: all checks passed');
