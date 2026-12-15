/* The price side of the screener (#research/query) in a real Chromium,
   against responses produced by the real endpoints from charts built to a
   known shape (backend/tests/make_query_fixture.py, chart_fixture).

   What is guarded is that a chart query is honest about itself:
     · the chart cards sit under their own heading, apart from the business;
     · a breakout card runs like any other, and the table shows what broke
       out and how long ago, with the replay's verdict on that kind in words;
     · the results say which scan answered and how many shares it read, and a
       company the scan never reached is counted as missing, not as failing;
     · the record is one tap away, says in its first line that strength held
       up and breakouts did not, lists every kind tested including the ones
       that did worse, and shows relative strength by fifth;
     · a list nobody fits still says which scan it asked;
     · a query about the accounts alone says nothing about any scan;
     · a ready-made idea made of chart cards lights them and runs;
     · no horizontal page scroll at phone width, and no page errors. */
const fs = require('node:fs'), path = require('node:path'),
      http = require('node:http'), assert = require('node:assert/strict');
const { chromium } = require('playwright');

const root = path.resolve('frontend'), output = path.resolve('test-results/query-chart');
fs.mkdirSync(output, { recursive: true });
const fx = JSON.parse(fs.readFileSync(path.join(root, 'tests/fixtures/query-chart.json'), 'utf8'));

const server = http.createServer((req, res) => {
  const p = decodeURIComponent(req.url.split('?')[0]);
  const file = path.join(root, p === '/' ? '/index.html' : p);
  if (!file.startsWith(root + path.sep)) { res.writeHead(403).end(); return; }
  try {
    res.setHeader('Content-Type',
      file.endsWith('.js') ? 'text/javascript; charset=utf-8'
      : file.endsWith('.css') ? 'text/css; charset=utf-8'
      : file.endsWith('.html') ? 'text/html; charset=utf-8'
      : 'application/octet-stream');
    res.end(fs.readFileSync(file));
  } catch (_) { res.writeHead(404).end(); }
});

const missing = [];
async function wire(context) {
  await context.route('**/*', route => {
    const u = new URL(route.request().url());
    if (u.hostname === '127.0.0.1') return route.continue();
    const type = route.request().resourceType();
    if (['font', 'image'].includes(type)) return route.abort();
    if (type === 'script' || type === 'stylesheet') {
      return route.fulfill({ body: '', contentType: type === 'script' ? 'text/javascript' : 'text/css' });
    }
    if (u.pathname === '/fundamentals/query/fields') return route.fulfill({ json: fx.fields });
    if (u.pathname === '/fundamentals/query') {
      const s = u.searchParams;
      const key = [s.get('q'), s.get('sort') || '', s.get('order') || ''].join('|');
      const hit = fx.queries[key];
      if (!hit) { missing.push(key); return route.fulfill({ status: 500, json: { detail: 'no fixture for ' + key } }); }
      return route.fulfill({ status: hit.status, json: hit.body });
    }
    return route.fulfill({ json: { available: false, rows: [], items: [] } });
  });
}

(async () => {
  await new Promise(r => server.listen(0, '127.0.0.1', r));
  const base = 'http://127.0.0.1:' + server.address().port;
  const browser = await chromium.launch({ headless: true,
    executablePath: process.env.CHROMIUM_PATH || undefined });
  const errors = [];
  try {
    for (const width of [1280, 390]) {
      const context = await browser.newContext({ viewport: { width, height: 900 } });
      await wire(context);
      const page = await context.newPage();
      page.on('pageerror', e => errors.push(String(e)));
      await page.goto(base + '/index.html#research/query');
      await page.waitForSelector('.qz-wish-main');
      const hash = () => page.evaluate(() => decodeURIComponent(location.hash));
      const syms = () => page.locator('.qs-table tbody th[scope=row] b').allInnerTexts();
      const count = n => page.waitForFunction(k => (document.getElementById('qz-n') || {}).textContent === k, String(n));
      const lit = () => page.locator('.qz-wish.on').evaluateAll(ns => ns.map(n =>
        n.dataset.wishbox + ':' + ((n.querySelector('.qz-level.on') || {}).textContent || '')));
      const act = async sel => {
        await page.locator(sel).evaluate(n => n.scrollIntoView({ block: 'center' }));
        await page.locator(sel).click();
      };
      const tap = async sel => {
        await page.locator(sel).evaluate(n => n.scrollIntoView({ block: 'center' }));
        await page.locator(sel).click();
      };

      // A · the chart cards are there, under their own heading, after the business ones
      if (width === 390) await tap('.qz-group:has(.qz-sub) summary');
      assert.equal(await page.locator('.qz-sub').count(), 1);
      for (const key of ['breakout', 'setup']) {
        const figure = page.locator('.qz-wish-main[data-wish="' + key + '"] .qz-pattern');
        assert.ok(await figure.isVisible(), key + ' should illustrate resistance');
        assert.equal(await figure.locator('path').count(), 2);
      }
      assert.match(await page.locator('.qz-sub').innerText(), /share price and its chart[\s\S]*last market scan/i);
      const order = await page.locator('#qz-wishes .qz-wish, #qz-wishes .qz-sub').evaluateAll(ns => ns.map(n =>
        n.classList.contains('qz-sub') ? '—' : n.dataset.wishbox));
      assert.deepEqual(order.slice(order.indexOf('—')), ['—', 'trend', 'leader', 'breakout', 'setup']);
      assert.equal(order.indexOf('—'), 10, 'a chart card sits among the business cards');

      // B · a breakout card is a question like any other, and says which scan answered it
      await tap('.qz-wish-main[data-wish="breakout"]');
      await page.waitForSelector('.qs-table');
      await count(1);
      assert.equal(await hash(), '#research/query/Breakout contains "52-week high"');
      assert.deepEqual(await syms(), ['GAMMA']);
      assert.match(await page.locator('.qz-wish.on .qz-note').innerText(), /no better than other shares that were just as strong/);
      assert.match(await page.locator('.qs-table tbody tr').first().innerText(), /52-week high, 2 sessions ago/);
      const note = await page.locator('#qs-chart').innerText();
      assert.match(note, /market scan of 4 Dec 2026/);
      assert.match(note, /read 33 actively traded shares/);
      assert.match(note, /not a forecast and not a recommendation/);
      // DELTA was never read by the scan: missing, not failed.
      assert.match(await page.locator('#qz-board .qz-unk').innerText(), /1 company is left out/);

      // C · another setting, and the verdict on that kind travels with the row
      await tap('.qz-level[data-wish="breakout"][data-level="2"]');
      await count(1);
      await page.waitForFunction(() => /ACME/.test((document.querySelector('.qs-table tbody') || {}).textContent || ''));
      assert.equal(await hash(), '#research/query/Breakout contains "broke up"');
      assert.deepEqual(await syms(), ['ACME']);
      assert.match(await page.locator('.qs-table tbody tr').first().innerText(),
        /Cup and handle, broke up 2 sessions ago \(record: lagged\)/);

      // D · the record: what held up, what did not, nothing left out
      const rec = page.locator('#qs-record');
      assert.equal(await rec.evaluate(n => n.open), false, 'the record opens itself over the results');
      await tap('#qs-record > summary');
      assert.match(await rec.locator('.qs-record-lede').innerText(),
        /Strength held up\. Breakouts on their own did not\.[\s\S]*no upward kind beat other shares that were just as strong/);
      const kinds = fx.queries['Breakout contains "broke up"||'].body.chart.record.kinds;
      assert.ok(kinds.length >= 20);
      assert.equal(await rec.locator('table:not(.qs-rec-rs) tbody tr').count(), kinds.length, 'a kind that was tested is not shown');
      // Every kind has a verdict, and most of them are "no different": said, not hidden.
      const said = await rec.locator('td.qs-verdict').allInnerTexts();
      assert.equal(said.length, kinds.length);
      assert.equal(said.filter(t => /No different/.test(t)).length, kinds.filter(k => k.verdict === 'unproven').length);
      assert.ok(said.filter(t => /No different/.test(t)).length >= 15);
      assert.equal(said.filter(t => /Beat similar shares/.test(t)).length, 0, 'an upward breakout is shown as proven');
      const cup = rec.locator('table:not(.qs-rec-rs)').first().locator('tbody tr', { hasText: 'Cup and handle' });
      assert.match(await cup.innerText(), /Did worse than similar shares/);
      // A break down that followed through is a share that fell behind: not shown as good news.
      const down = rec.locator('table:not(.qs-rec-rs)').first().locator('tbody tr', { hasText: /Rectangle range\s*\(break down\)/ });
      assert.match(await down.innerText(), /Fell behind similar shares/);
      assert.equal(await down.locator('.qs-held').count(), 0);
      const top = rec.locator('.qs-rec-rs').first().locator('tbody tr').first();
      assert.match(await top.innerText(), /Strongest fifth[\s\S]*\+0\.9%[\s\S]*in 100/);
      assert.equal(await rec.locator('.qs-rec-rs').count(), 2);
      assert.match(await rec.innerText(), /The past is not a promise/);
      await page.screenshot({ path: path.join(output, 'record-' + width + '.png'), fullPage: true });

      // E · nobody fits: the page still says which scan it asked
      await act('#qz-reset');
      await tap('.qz-wish-main[data-wish="setup"]');
      await count(0);
      assert.equal(await hash(), '#research/query/Chart pattern contains "from trigger"\nDistance to trigger < 5');
      assert.match(await page.locator('#qs-chart').innerText(), /market scan of 4 Dec 2026/);

      // F · a question about the accounts alone says nothing about any scan
      await act('#qz-reset');
      await tap('.qz-wish-main[data-wish="profit"]');
      await count(2);
      await page.waitForSelector('.qs-table');
      assert.equal(await page.locator('#qs-chart').count(), 0, 'an accounts query is described as a chart reading');

      // G · a ready-made idea made of chart cards
      await act('#qz-reset');
      if (width === 390) await tap('#qz-more-ideas');
      await page.locator('.qz-recipe[data-recipe="strong"]').evaluate(n => n.scrollIntoView({ block: 'center', inline: 'center' }));
      await page.locator('.qz-recipe[data-recipe="strong"]').click();
      await count(1);
      assert.deepEqual(await lit(), ['trend:Firmly up', 'leader:Top 20%']);   // in the order the cards sit
      await page.waitForFunction(() => /BETA/.test((document.querySelector('.qs-table tbody') || {}).textContent || ''));
      assert.deepEqual(await syms(), ['BETA']);
      assert.equal(await page.locator('.qz-bar').count(), 3);

      if (width === 390) {
        const over = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
        assert.ok(over <= 1, 'the page scrolls sideways at phone width by ' + over + 'px');
      }
      await context.close();
    }
    assert.deepEqual(missing, [], 'the page asked for something the fixture does not hold: ' + missing.join(' · '));
    assert.deepEqual(errors, [], 'page errors: ' + errors.join('\n'));
    console.log('query chart ok — screenshots in test-results/query-chart');
  } finally {
    await browser.close();
    server.close();
  }
})().catch(e => { console.error(e); process.exit(1); });
