/* The header search box when the company list does not arrive, in a real
   browser.

   The box matches what is typed against /universe, fetched once per visit.
   What would fail silently:

     · the list failing once (a sleeping server) and the box having no
       companies for the rest of the visit, however long the reader stays;
     · typing a symbol and pressing Enter doing nothing at all, because there
       was no company row to open;
     · the list being asked for again on every keystroke while the server is
       down.

   Provider calls are fulfilled from fixtures; nothing here touches a network. */

const fs = require('node:fs'), path = require('node:path'),
      http = require('node:http'), assert = require('node:assert/strict');
const { chromium } = require('playwright');

const root = path.resolve('frontend');

const UNIVERSE = { v: 4, rows: [
  { s: 'TCS', n: 'Tata Consultancy Services Limited' },
  { s: 'RELIANCE', n: 'Reliance Industries Limited' }] };

const server = http.createServer((req, res) => {
  const file = path.join(root, decodeURIComponent(
    req.url.split('?')[0] === '/' ? '/index.html' : req.url.split('?')[0]));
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

(async () => {
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  const origin = 'http://127.0.0.1:' + server.address().port;
  const browser = await chromium.launch({
    headless: true, executablePath: process.env.CHROMIUM_PATH || undefined });
  const context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
  await context.addInitScript(() => localStorage.setItem('altaha-guide-dismissed', '1'));
  const errors = [];

  /* 'down': the request fails. 'empty': the server answers with no rows, as
     it does when its own source is unreachable. 'up': the list. */
  let universe = 'down', universeCalls = 0;

  await context.route('**/*', route => {
    const u = new URL(route.request().url());
    if (u.hostname === '127.0.0.1') return route.continue();
    if (['script', 'font', 'stylesheet'].includes(route.request().resourceType())) return route.abort();
    if (u.pathname === '/universe') {
      universeCalls += 1;
      if (universe === 'down') return route.abort();
      return route.fulfill({ json: universe === 'empty' ? { v: 4, rows: [] } : UNIVERSE });
    }
    return route.fulfill({ json: { available: false, rows: [], symbols: [], book: [],
                                   items: [], sectors: [], rankings: [], status: 'idle' } });
  });

  const open = async () => {
    const page = await context.newPage();
    page.on('pageerror', e => errors.push(String(e.stack)));
    await page.goto(origin + '/', { waitUntil: 'domcontentloaded' });
    await page.waitForSelector('#sh-q');
    return page;
  };
  const stocks = page => page.locator('#sh-ac .row.stock .s').allTextContents();

  /* ── 1 · No list: a typed symbol and Enter still opens the company ─────── */

  let page = await open();
  await page.waitForTimeout(600);
  assert.ok(universeCalls >= 1, 'the list was not asked for on opening');
  await page.locator('#sh-q').click();
  await page.keyboard.type('tcs');
  assert.deepEqual(await stocks(page), [], 'company rows without a company list');
  await Promise.all([
    page.waitForURL(u => /stock\.html\?ticker=TCS$/.test(String(u)), { timeout: 5000 }),
    page.keyboard.press('Enter')]);
  await page.close();

  /* Words that are not a symbol are not sent to the stock page. */
  page = await open();
  await page.locator('#sh-q').click();
  await page.keyboard.type('low debt companies');
  await page.keyboard.press('Enter');
  await page.waitForTimeout(400);
  assert.ok(!/stock\.html/.test(page.url()), 'a phrase was opened as if it were a symbol');
  await page.close();

  /* ── 2 · The list is asked for again, after a pause, and then it works ─── */

  /* Other parts of the page read the same list for their own boxes when the
     page opens, so the count is taken from here on. */
  universe = 'empty';
  page = await open();
  await page.waitForTimeout(1200);
  universeCalls = 0;
  await page.locator('#sh-q').click();
  await page.keyboard.type('re');
  await page.waitForTimeout(300);
  assert.equal(universeCalls, 0, 'the list was asked for again at once, with no pause');
  universe = 'up';
  await page.waitForTimeout(3000);           // the first pause is three seconds
  await page.keyboard.type('l');
  await page.waitForFunction(() => document.querySelector('#sh-ac.open .row.stock'), null, { timeout: 5000 })
    .catch(() => { throw new Error('the company list was never asked for again after it failed'); });
  assert.deepEqual(await stocks(page), ['RELIANCE']);
  assert.equal(universeCalls, 1);
  /* With the list in hand it is not asked for again. */
  await page.keyboard.type('i');
  await page.waitForTimeout(300);
  assert.equal(universeCalls, 1, 'a good list was fetched again');
  await Promise.all([
    page.waitForURL(u => /stock\.html\?ticker=RELIANCE$/.test(String(u)), { timeout: 5000 }),
    page.keyboard.press('Enter')]);
  await page.close();

  assert.deepEqual(errors, [], 'the page threw:\n' + errors.join('\n'));
  await browser.close();
  server.close();
  console.log('header search: all assertions passed');
})().catch(e => { console.error(e); server.close(); process.exit(1); });
