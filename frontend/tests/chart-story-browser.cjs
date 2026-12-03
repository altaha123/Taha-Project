/* Run with Playwright and lightweight-charts@4.1.3 on NODE_PATH:
     node frontend/tests/chart-story-browser.cjs

   What is marked on a chart the moment it opens, on the real Charts tab with
   real candles (Aarti Pharmalabs, daily, to 3 Dec 2026). chart-story.test.js
   proves the reading is right; this proves it reaches the screen. Every way
   it can fail to is silent: a canvas that stays blank, marks that stay behind
   when they are switched off, a panel that never fills, a label under the
   legend on a phone.

   - the marks are drawn without anyone asking, and say what the reading says
   - the same reading is printed in sentences under the chart and in the strip
     above it
   - the Patterns chip clears the canvas, the choice survives a reload, and
     the sentences stay
   - a pan, a timeframe with too few candles and a second symbol leave no
     stale marks
   - a phone: drawn, no sideways scroll
   and no page errors anywhere. */
const fs = require('node:fs'), path = require('node:path'), http = require('node:http'), assert = require('node:assert/strict');
const { chromium } = require('playwright');
const root = path.resolve(__dirname, '..');
const out = path.resolve(root, '..', 'test-results', 'chart-story');
fs.mkdirSync(out, { recursive: true });
const LWC = fs.readFileSync(path.join(path.dirname(require.resolve('lightweight-charts/package.json')), 'dist', 'lightweight-charts.standalone.production.js'), 'utf8');
const TYPES = { '.js': 'text/javascript', '.css': 'text/css', '.html': 'text/html', '.png': 'image/png', '.ico': 'image/x-icon', '.webp': 'image/webp' };
const FIX = { AARTIPHARM: require('./fixtures/story-aartipharm.json').candles, QPOWER: require('./fixtures/story-qpower.json').candles };
const rowsOf = sym => FIX[sym].map(c => [c[0], c[1], c[2], c[3], c[4], null, null, null, null, c[5]]);

const server = http.createServer((req, res) => {
  const url = decodeURIComponent(req.url.split('?')[0]);
  const file = path.join(root, url === '/' ? '/index.html' : url);
  if (!file.startsWith(root + path.sep) || !fs.existsSync(file) || fs.statSync(file).isDirectory()) { res.writeHead(404).end(); return; }
  res.setHeader('Content-Type', TYPES[path.extname(file)] || 'application/octet-stream');
  res.end(fs.readFileSync(file));
});

async function open(browser, base, opts) {
  const context = await browser.newContext(Object.assign({ viewport: { width: 1440, height: 900 } }, opts || {}));
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  await context.route('**/*', route => {
    const u = new URL(route.request().url());
    if (u.hostname === 'localhost') return route.continue();
    if (/lightweight-charts/.test(u.href)) return route.fulfill({ contentType: 'text/javascript', body: LWC });
    if (u.pathname === '/chart') {
      const tk = u.searchParams.get('ticker') || 'AARTIPHARM', r = u.searchParams.get('range') || '1D';
      if (!FIX[tk]) return route.fulfill({ status: 404, json: { detail: 'No such symbol.' } });
      /* The weekly feed here is forty candles: fewer than a reading needs. */
      const c = r === '1W' ? rowsOf(tk).filter((_, i) => i % 5 === 0).slice(-40) : rowsOf(tk), last = c[c.length - 1][4];
      return route.fulfill({ json: { ticker: tk, range: r, live: false, candles: c, last, prev_close: c[c.length - 2][4] } });
    }
    if (u.pathname === '/universe') return route.fulfill({ json: { rows: [{ s: 'AARTIPHARM', n: 'Aarti Pharmalabs' }, { s: 'QPOWER', n: 'Quality Power' }], count: 2 } });
    if (u.pathname.indexOf('/stream') === 0) return route.abort();
    if (/fonts\.g|googleapis|gstatic/.test(u.hostname)) return route.abort();
    /* The engine is asleep: /patterns has nothing. The marks must not need it. */
    return route.fulfill({ json: { available: false, rows: [], items: [], patterns: [] } });
  });
  await page.goto(base + '/#research/charts');
  await page.waitForSelector('#cw-in');
  return { context, page, errors };
}
async function load(page, sym) {
  await page.fill('#cw-in', sym);
  await page.click('#cw-go');
  await page.waitForFunction(s => window.AltahaCharts && AltahaCharts.state().bars > 0 && AltahaCharts.state().sym === s &&
    !document.getElementById('cw-msg').classList.contains('on'), sym, { timeout: 20000 });
  await page.waitForFunction(() => window.AltahaPatterns && AltahaPatterns.story(), null, { timeout: 10000 });
  await page.waitForTimeout(500);
}
/* How much of the overlay canvas has anything on it. */
const ink = page => page.evaluate(() => {
  const cv = document.getElementById('cw-pat-ov');
  if (!cv || !cv.width) return 0;
  const d = cv.getContext('2d').getImageData(0, 0, cv.width, cv.height).data;
  let n = 0;
  for (let i = 3; i < d.length; i += 4) if (d[i]) n++;
  return n;
});
async function pickTf(page, k) {
  const b = page.locator(`#cw-tfs button[data-r="${k}"]`);
  if (await b.isVisible()) await b.click();
  else {
    await page.click('#cw-tfs button.on');
    await page.locator('.cw-pop-tf .cw-pop-i').filter({ hasText: new RegExp('^' + k + '$') }).click();
  }
}

(async () => {
  await new Promise(r => server.listen(0, r));
  const base = 'http://localhost:' + server.address().port;
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH || undefined });
  try {
    /* ── Desktop ── */
    {
      const { context, page, errors } = await open(browser, base);
      await load(page, 'AARTIPHARM');

      const story = await page.evaluate(() => AltahaPatterns.story());
      assert.ok(story.ok, 'the candles on screen were read');
      const kinds = new Set(story.items.map(i => i.type));
      for (const k of ['line', 'box', 'break', 'swing', 'arc']) assert.ok(kinds.has(k), k + ' is among the marks');
      assert.equal(story.items.filter(i => i.type === 'break' && i.recent).length, 1, 'one breakout candle');
      assert.ok(story.items.some(i => i.type === 'break' && i.vol > 10), 'volume reached the reading (the August gap)');

      assert.ok(await ink(page) > 3000, 'the marks are on the chart without anyone asking');
      assert.equal(await page.getAttribute('.cw-foot [data-pat]', 'aria-pressed'), 'true');
      await page.evaluate(() => { const r = document.getElementById('cw').getBoundingClientRect(); window.scrollBy(0, r.top - 120); });
      await page.screenshot({ path: path.join(out, 'desktop.png') });

      /* In sentences, under the chart and in the strip above it. */
      const notes = await page.$$eval('#patstory .patnotes li span', e => e.map(x => x.textContent));
      assert.match(notes[0], /^Tight range: 13 bars between 979\.6 and 1068 from 13 Nov 26\. Broken upward by the close of 03 Dec 26/);
      assert.ok(notes.some(t => /Symmetrical triangle, 67 bars from 05 May 26\. Broken upward by the close of 10 Aug 26 on 22\.\d times its usual volume\./.test(t)));
      assert.ok(notes.some(t => /^Resistance at 1002, with a basing pattern under it/.test(t)));
      assert.match(await page.textContent('#patstory .patdisc'), /recommendation to buy or sell/);
      assert.match(await page.textContent('#patbar'), /On this chart\s*Tight range: 13 bars/);

      /* A pan redraws; it does not leave the marks where the candles were. */
      const before = await ink(page);
      await page.evaluate(() => { const T = AltahaChartTap.get(), n = T.rows.length; T.chart.timeScale().setVisibleLogicalRange({ from: n - 60, to: n + 6 }); });
      await page.waitForTimeout(500);
      const zoomed = await ink(page);
      assert.ok(zoomed > 1500 && zoomed !== before, 'redrawn for the new view');
      await page.evaluate(() => { const T = AltahaChartTap.get(), n = T.rows.length; T.chart.timeScale().setVisibleLogicalRange({ from: 0, to: 80 }); });
      await page.waitForTimeout(500);
      assert.ok(await ink(page) > 0, 'older structures are marked too');

      /* Off means off, and stays off. The sentences stay: they are not marks. */
      await page.click('.cw-foot [data-pat]');
      await page.waitForTimeout(300);
      assert.equal(await ink(page), 0, 'the chip clears the canvas');
      await page.reload();
      await page.waitForSelector('#cw-in');
      await load(page, 'AARTIPHARM');
      assert.equal(await ink(page), 0, 'still off after a reload');
      assert.ok((await page.$$('#patstory .patnotes li')).length >= 4, 'the reading is still printed');
      await page.click('.cw-foot [data-pat]');
      await page.waitForTimeout(400);
      assert.ok(await ink(page) > 3000, 'and back on');

      /* Another symbol replaces the reading; it does not add to it. */
      await load(page, 'QPOWER');
      await page.waitForFunction(() => /1681/.test(document.getElementById('patstory').textContent), null, { timeout: 5000 });
      const q = await page.$$eval('#patstory .patnotes li span', e => e.map(x => x.textContent));
      assert.match(q[0], /resistance at 1681.*Broken upward by the close of 03 Dec 26 on 1\.6 times its usual volume/);
      assert.ok(!q.some(t => /979\.6/.test(t)), 'nothing left over from the last symbol');
      assert.ok(await page.evaluate(() => AltahaPatterns.story().items.some(i => i.type === 'volume')), 'volume buildup is marked');

      /* Forty weekly candles are too few to read: nothing drawn, nothing claimed. */
      await pickTf(page, '1W');
      await page.waitForFunction(() => AltahaCharts.state().tf === '1W' && AltahaCharts.state().bars === 40, null, { timeout: 10000 });
      await page.waitForFunction(() => AltahaPatterns.story() && !AltahaPatterns.story().ok, null, { timeout: 5000 });
      await page.waitForTimeout(400);
      assert.equal(await ink(page), 0, 'no marks on a chart too short to read');
      assert.equal(await page.$eval('#patstory', e => e.hidden), true);

      assert.deepEqual(errors, [], 'no page errors on desktop');
      await context.close();
    }

    /* ── A phone ── */
    {
      const { context, page, errors } = await open(browser, base, { viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });
      await load(page, 'AARTIPHARM');
      assert.ok(await ink(page) > 800, 'drawn on a phone');
      assert.ok((await page.$$('#patstory .patnotes li')).length >= 4);
      const wide = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      assert.ok(wide <= 1, 'no sideways scroll (' + wide + 'px)');
      await page.evaluate(() => { const r = document.getElementById('cw').getBoundingClientRect(); window.scrollBy(0, r.top - 60); });
      await page.screenshot({ path: path.join(out, 'phone.png') });
      await page.evaluate(() => document.getElementById('patstory').scrollIntoView());
      await page.screenshot({ path: path.join(out, 'phone-reading.png') });
      assert.deepEqual(errors, [], 'no page errors on a phone');
      await context.close();
    }
    console.log('chart-story-browser: all checks passed');
  } finally {
    await browser.close();
    server.close();
  }
})().catch(e => { console.error(e); process.exit(1); });
