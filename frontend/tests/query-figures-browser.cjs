/* Two small things the screener's table says, in a real Chromium, against the
   recorded responses in tests/fixtures/query.json (bent here as described).

     · A FIGURE THAT ROUNDS TO ZERO HAS NO SIGN. A ROCE of -0.04 used to print
       as "-0%"; it prints "0%", and a real -3.2 still prints "-3.2%".
     · A LIST LONGER THAN THE DOWNLOAD SAYS SO. The server returns at most 500
       rows at once, so the CSV of a 1,243-company list holds 500 of them; the
       line beside the button says "the first 500 of 1,243 rows". A short list
       carries no such line. */
const fs = require('node:fs'), path = require('node:path'),
      http = require('node:http'), assert = require('node:assert/strict');
const { chromium } = require('playwright');

const root = path.resolve('frontend');
const fx = JSON.parse(fs.readFileSync(path.join(root, 'tests/fixtures/query.json'), 'utf8'));
const Q = 'ROCE > 20\nDebt to equity < 0.5\nMarket cap > 1000';
const base = fx.queries[Q + '||'].body;

const server = http.createServer((req, res) => {
  const p = decodeURIComponent(req.url.split('?')[0]);
  const file = path.join(root, p === '/' ? '/index.html' : p);
  if (!file.startsWith(root + path.sep)) { res.writeHead(403).end(); return; }
  try {
    res.setHeader('Content-Type', file.endsWith('.js') ? 'text/javascript; charset=utf-8'
      : file.endsWith('.css') ? 'text/css; charset=utf-8'
      : file.endsWith('.html') ? 'text/html; charset=utf-8' : 'application/octet-stream');
    res.end(fs.readFileSync(file));
  } catch (_) { res.writeHead(404).end(); }
});

async function open(browser, count) {
  const body = JSON.parse(JSON.stringify(base));
  body.count = count;
  body.results[0].roce = -0.04;
  body.results[1].roce = -3.2;
  const context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
  await context.route('**/*', route => {
    const u = new URL(route.request().url());
    if (u.hostname === '127.0.0.1') return route.continue();
    const type = route.request().resourceType();
    if (['font', 'image'].includes(type)) return route.abort();
    if (type === 'script' || type === 'stylesheet') {
      return route.fulfill({ body: '', contentType: type === 'script' ? 'text/javascript' : 'text/css' });
    }
    if (u.pathname === '/fundamentals/query/fields') return route.fulfill({ json: fx.fields });
    if (u.pathname === '/fundamentals/query') return route.fulfill({ json: body });
    return route.fulfill({ json: { available: false, rows: [], items: [] } });
  });
  const page = await context.newPage(), errors = [];
  page.on('pageerror', e => errors.push(String(e.stack || e)));
  await page.goto(server.base + '/index.html#research/query/' + encodeURIComponent(Q));
  await page.waitForSelector('.qs-table tbody tr');
  return { context, page, errors };
}

(async () => {
  await new Promise(r => server.listen(0, '127.0.0.1', r));
  server.base = `http://127.0.0.1:${server.address().port}`;
  const browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH || undefined });
  try {
    {
      const t = await open(browser, 1243);
      const cells = await t.page.locator('.qs-table tbody tr').evaluateAll(rows => rows.map(r => r.innerText));
      assert.doesNotMatch(cells[0], /-0%/, 'a figure that rounds to zero kept its minus sign: ' + cells[0]);
      assert.match(cells[0], /(^|\s)0%/);
      assert.match(cells[1], /-3\.2%/, 'a real negative figure lost its sign');
      const note = t.page.locator('#qs-csvnote');
      assert.ok(await note.isVisible(), 'a 1,243-row list said nothing about a 500-row download');
      assert.equal((await note.innerText()).trim(), 'The download holds the first 500 of 1,243 rows');
      assert.ok(await t.page.locator('#qs-csv').isVisible());
      assert.deepEqual(t.errors, [], t.errors.join('\n'));
      await t.context.close();
    }
    {
      const t = await open(browser, 2);
      assert.equal(await t.page.locator('#qs-csvnote').count(), 0, 'a short list was said to be cut short');
      assert.deepEqual(t.errors, [], t.errors.join('\n'));
      await t.context.close();
    }
    console.log('query figures: ok');
  } finally {
    await browser.close();
    server.close();
  }
})().catch(e => { console.error(e); process.exit(1); });
