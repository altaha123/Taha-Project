/* Opening Market, in a real browser.

   Market reads /market for the index levels each time it is opened. What
   would fail silently:

     · the levels asked for twice on every opening when the header's own
       copy was not in yet (a sleeping server pays for both);
     · a failed read wiping good levels off the screen;
     · no word at all when the levels cannot be had.

   Provider calls are fulfilled from fixtures; nothing here touches a network. */

const fs = require('node:fs'), path = require('node:path'),
      http = require('node:http'), assert = require('node:assert/strict');
const { chromium } = require('playwright');

const root = path.resolve('frontend');
const indices = [{ label: 'NIFTY 50', level: 25800.6, change: 285.4, change_pct: 1.12 }];

const server = http.createServer((req, res) => {
  const file = path.join(root, decodeURIComponent(req.url.split('?')[0] === '/' ? '/index.html' : req.url.split('?')[0]));
  if (!file.startsWith(root + path.sep)) { res.writeHead(403).end(); return; }
  try {
    res.setHeader('Content-Type', file.endsWith('.js') ? 'text/javascript; charset=utf-8'
      : file.endsWith('.css') ? 'text/css; charset=utf-8'
      : file.endsWith('.html') ? 'text/html; charset=utf-8' : 'application/octet-stream');
    res.end(fs.readFileSync(file));
  } catch (_) { res.writeHead(404).end(); }
});

(async () => {
  await new Promise(r => server.listen(0, '127.0.0.1', r));
  const origin = 'http://127.0.0.1:' + server.address().port;
  const browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH || undefined });
  const context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
  await context.addInitScript(() => localStorage.setItem('altaha-guide-dismissed', '1'));
  const page = await context.newPage(), errors = [];
  page.on('pageerror', e => errors.push(String(e.stack)));

  let up = false, asks = 0;
  await context.route('**/*', route => {
    const u = new URL(route.request().url());
    if (u.hostname === '127.0.0.1') return route.continue();
    if (['script', 'font', 'stylesheet'].includes(route.request().resourceType())) return route.abort();
    if (u.pathname === '/market') {
      asks += 1;
      return up ? route.fulfill({ json: { indices, status: 'open' } })
                : route.fulfill({ status: 503, json: { detail: 'asleep' } });
    }
    return route.fulfill({ json: { available: false, rows: [], rankings: [], sectors: [], items: [], status: 'idle' } });
  });

  /* ── 1 · The engine asleep: Market says so, and asks once per opening ──── */

  await page.goto(origin + '/#discover/today', { waitUntil: 'domcontentloaded' });
  await page.waitForSelector('#drt-pill');
  await page.waitForFunction(() => /unavailable/i.test(document.getElementById('drt-pill').textContent), null, { timeout: 8000 })
    .catch(() => { throw new Error('Market said nothing when the index levels could not be read'); });
  await page.waitForTimeout(1500);          // the page's own start-up reads are done
  let before = asks;
  await page.evaluate(() => window.AltahaDoors.open('today', true));
  await page.waitForTimeout(900);
  assert.equal(asks - before, 1, 'opening Market asked for the index levels ' + (asks - before) + ' times');

  /* ── 2 · The engine back: the levels are painted ───────────────────────── */

  up = true;
  await page.evaluate(() => window.AltahaDoors.open('today', true));
  await page.waitForFunction(() => /25,800\.60/.test(document.getElementById('drt-level').textContent), null, { timeout: 5000 });
  assert.match(await page.locator('#drt-pill').innerText(), /1\.12%/);

  /* ── 3 · A read that fails afterwards leaves the good levels alone ─────── */

  up = false;
  before = asks;
  await page.evaluate(() => window.AltahaDoors.open('today', true));
  await page.waitForTimeout(900);
  assert.equal(asks - before, 1);
  assert.match(await page.locator('#drt-level').innerText(), /25,800\.60/,
    'a failed read wiped the index level off the page');
  assert.doesNotMatch(await page.locator('#drt-pill').innerText(), /unavailable/i);

  assert.deepEqual(errors.filter(e => /doors\.js|shell\.js|nav\.js/.test(e)), []);
  await browser.close(); server.close();
  console.log('Market open: one read of the index levels, and a failed one costs nothing');
})().catch(e => { console.error(e); server.close(); process.exit(1); });
