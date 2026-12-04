/* The browser tab's title on the main page, in a real Chromium. No live
   calls: everything off this machine is answered with an empty payload.

   Every tool on index.html used to share one title, so a row of tabs, a
   bookmark and the history list all read "Free NSE Stock Screener ...".
   What this asserts:
     · the home page keeps the title it is served with
     · a tool is named for itself: "Screener · Altaha Screener"
     · a door's own page (an "Overview") goes by the door: "Market · ..."
     · back home, the served title comes back
     · the full-window chart (?chart=) keeps its own "TCS · Altaha Chart" */
const fs = require('node:fs'), path = require('node:path'),
      http = require('node:http'), assert = require('node:assert/strict');
const { chromium } = require('playwright');

const root = path.resolve('frontend');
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

const SERVED = (/<title>([^<]*)<\/title>/.exec(fs.readFileSync(path.join(root, 'index.html'), 'utf8'))[1])
  .replace(/&amp;/g, '&');

(async () => {
  await new Promise(r => server.listen(0, '127.0.0.1', r));
  const base = `http://127.0.0.1:${server.address().port}`;
  const browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH || undefined });
  try {
    const context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
    await context.addInitScript(() => localStorage.setItem('altaha-guide-dismissed', '1'));
    await context.route('**/*', route => {
      const u = new URL(route.request().url());
      if (u.hostname === '127.0.0.1') return route.continue();
      const type = route.request().resourceType();
      if (['font', 'image'].includes(type)) return route.abort();
      if (type === 'script' || type === 'stylesheet') {
        return route.fulfill({ body: '', contentType: type === 'script' ? 'text/javascript' : 'text/css' });
      }
      return route.fulfill({ json: { available: false, rows: [], items: [], indices: [] } });
    });
    const page = await context.newPage(), errors = [];
    page.on('pageerror', e => errors.push(String(e.stack || e)));
    const titled = t => page.waitForFunction(w => document.title === w, t, { timeout: 8000 })
      .catch(async () => { assert.fail(`wanted the title "${t}", the tab says "${await page.title()}"`); });

    await page.goto(base + '/index.html');
    await page.waitForFunction(() => window.AltahaNav && typeof window.AltahaNav.go === 'function');
    await titled(SERVED);

    await page.evaluate(() => window.AltahaNav.go('research', 'query', true));
    await titled('Screener · Altaha Screener');

    await page.evaluate(() => window.AltahaNav.go('discover', 'today', true));
    await titled('Market · Altaha Screener');

    await page.evaluate(() => window.AltahaNav.go('discover', 'deals', true));
    await titled('Big trades · Altaha Screener');

    await page.evaluate(() => window.AltahaNav.go('research', 'ideahub', true));
    await titled(SERVED);

    // An address opens a tool by itself, with its name.
    await page.goto(base + '/index.html#research/query');
    await titled('Screener · Altaha Screener');

    // The full-window chart names itself, and the doors do not rename it.
    await page.goto(base + '/index.html?chart=TCS');
    await titled('TCS · Altaha Chart');
    await page.waitForTimeout(500);
    assert.equal(await page.title(), 'TCS · Altaha Chart');

    assert.deepEqual(errors.filter(e => !/lightweight|LightweightCharts|createChart/i.test(e)), [], errors.join('\n'));
    await context.close();
    console.log('page titles: ok');
  } finally {
    await browser.close();
    server.close();
  }
})().catch(e => { console.error(e); process.exit(1); });
