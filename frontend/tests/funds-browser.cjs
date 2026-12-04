/* The fund house portfolios view in a real Chromium, against fixtures produced
   by the real backend modules (backend/tests/make_funds_fixture.py).

   What is guarded here is the difference between this page and the investor
   one. They look alike and rest on opposite kinds of data, and a reader who
   carries assumptions from one to the other will be wrong:

     · COVERAGE MUST BE STATED. AMFI lists 53 fund houses and publishes a
       directory, not a feed. A page showing four of them while looking like
       it shows the industry is the failure mode, so the count read is on the
       page and an absent fund house is absent because it was not READ.
     · a debt holding in the same workbook must never appear as an equity
       position.
     · a holding whose ISIN is not on NSE's equity list must be shown
       separately, not dropped — otherwise the weights silently fail to
       reconcile against the fund's real book.
     · scheme weights must NOT be added together. A company held by two
       schemes has two weights of two different portfolios, so neither is
       shown: the one percentage is a holding's share of the house's listed
       equity, by sector and by stock, and each column adds up to 100.
     · the monthly cadence and its lag must be on the page. */
const fs = require('node:fs'), path = require('node:path'),
      http = require('node:http'), assert = require('node:assert/strict');
const { chromium } = require('playwright');

const root = path.resolve('frontend'), output = path.resolve('test-results/funds');
fs.mkdirSync(output, { recursive: true });

const fx = n => JSON.parse(
  fs.readFileSync(path.join(root, 'tests/fixtures/funds-' + n + '.json'), 'utf8'));

const directory = fx('directory');
const fund20 = fx('20');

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

const num = t => Number(String(t).replace(/[^0-9.\-]/g, ''));

async function openTab(page, id) {
  await page.waitForLoadState('load');
  // The homepage re-applies its default tab up to about a second after load,
  // so a view opened inside that window is silently hidden again.
  await page.waitForTimeout(1200);
  for (let attempt = 0; attempt < 6; attempt++) {
    await page.evaluate(t => window.AltahaNav.go('screener', t, true), id);
    try {
      await page.locator('#view-' + id).waitFor({ state: 'visible', timeout: 2000 });
      await page.waitForTimeout(400);
      if (await page.locator('#view-' + id).isVisible()) return;
    } catch (_) { /* retry */ }
  }
  assert.fail('could not open the ' + id + ' view');
}

(async () => {
  await new Promise(r => server.listen(8777, '127.0.0.1', r));
  const browser = await chromium.launch({
    headless: true,
    executablePath: process.env.CHROMIUM_PATH || undefined,
  });
  const context = await browser.newContext({ viewport: { width: 1280, height: 1000 } });
  // Member tools (gate.js) open for a signed-in reader.
  await context.addInitScript(() => localStorage.setItem('altaha-session-v1', 'tok-test'));
  const page = await context.newPage(), errors = [];
  let directoryCalls = 0;
  page.on('pageerror', e => errors.push(String(e && (e.stack || e.message || e))));

  await context.route('**/*', route => {
    const u = new URL(route.request().url());
    if (u.hostname === '127.0.0.1') return route.continue();
    if (['font', 'stylesheet', 'image'].includes(route.request().resourceType())) return route.abort();
    // An external <script src> answered with JSON throws "Unexpected token
    // ':'" — the stub's fault, and it would drown the page errors this checks.
    if (route.request().resourceType() === 'script') {
      return route.fulfill({ body: '', contentType: 'text/javascript' });
    }
    if (u.pathname === '/funds') { directoryCalls++; return route.fulfill({ json: directory }); }
    if (u.pathname === '/fund') return route.fulfill({ json: fund20 });
    return route.fulfill({ json: { available: false, rows: [], items: [] } });
  });

  await page.goto('http://127.0.0.1:8777/', { waitUntil: 'domcontentloaded' });
  await page.waitForLoadState('load');
  await page.waitForTimeout(1200);
  assert.equal(directoryCalls, 0, 'the fund list must not load before its tab is opened');

  await openTab(page, 'funds');
  await page.locator('.iv-card').first().waitFor({ state: 'visible' });
  assert.ok(await page.locator('#view-funds').isVisible());
  assert.equal(directoryCalls, 1);

  // A fund house card is the investor card with no picture on it. Its lines
  // sit one under another from the same left edge; a picture column given to
  // the shared card, not only to the cards that have a picture, scatters them
  // across two columns. That was written once and caught before it shipped.
  const fundCard = page.locator('#funds-body .iv-card').first();
  const [fundName, fundTag] = [await fundCard.locator('b').boundingBox(),
                               await fundCard.locator('.iv-kind').boundingBox()];
  assert.ok(Math.abs(fundName.x - fundTag.x) < 1 && fundTag.y >= fundName.y + fundName.height - 1,
    'the lines of a fund house card must be stacked from one left edge');

  // ── COVERAGE IS PART OF THE ANSWER ───────────────────────────────────────
  const cover = await page.locator('.iv-cover').first().innerText();
  assert.match(cover, new RegExp(String(directory.read) + '\\b'));
  assert.match(cover, /of 53 fund houses read so far/i,
    'an absent fund house must read as not yet read, not as holding nothing');
  // The lag, and that this is the whole book, before any portfolio is opened.
  assert.match(cover, /six weeks/i);
  assert.match(cover, /full holdings/i);

  // ── One fund house ───────────────────────────────────────────────────────
  // One summary line, then the same book twice: by sector and by stock.
  await page.locator('.iv-card').first().click();
  await page.locator('#fh-rows tr').first().waitFor();

  const asof = await page.locator('.iv-asof').innerText();
  assert.match(asof, /August 2026/);
  assert.match(asof, /six weeks/i);
  // The headline is what the house holds in listed shares, in rupees: the
  // five positions add up to 711.72 crore, shown to the crore, and the Gold
  // ETF's 191.81 is not in it.
  assert.match(asof, /₹712 cr\b/i, 'the headline is not the sum of the listed positions');
  assert.match(asof, /5 listed companies/);
  assert.match(asof, /4 sectors/);

  // ── A debt holding must never be an equity position ──────────────────────
  const stocks = page.locator('#fh-rows tr');
  const listText = await page.locator('.fh-tbl').innerText();
  assert.ok(!/National Housing Bank/i.test(await page.locator('#funds-body').innerText()),
    'a debenture in the same workbook must not appear as an equity position');
  assert.match(listText, /RELIANCE/);
  assert.match(listText, /Reliance Industries Limited/);
  assert.equal(await stocks.count(), 5);

  // ── Scheme weights are NEVER summed, and no longer shown ─────────────────
  // BHEL is held by two schemes, at 2.01% of one and 3.33% of the other.
  // Neither weight is on the page, and nor is their sum: the one percentage
  // shown is BHEL's rupee value over the house's listed equity, 141.63 of
  // 711.72 crore.
  const bhel = stocks.filter({ hasText: 'BHEL' });
  assert.match(await bhel.locator('.fh-v').innerText(), /₹/, 'a position across a house is a rupee value');
  assert.equal(num(await bhel.locator('.fh-p').innerText()), 19.9);
  const bookText = await page.locator('#funds-body').innerText();
  for (const never of ['5.34', '2.01', '3.33', 'Large Cap Fund', 'Mid Cap Fund']) {
    assert.ok(!bookText.includes(never), `a scheme weight or a scheme name is on the page (${never})`);
  }
  // One share of one total, so the column adds up.
  const shares = (await stocks.locator('.fh-p').allInnerTexts()).map(num);
  assert.ok(Math.abs(shares.reduce((a, b) => a + b, 0) - 100) < 0.2, 'the shares of equity do not add up to 100: ' + shares);

  // Positions are ranked by what the house actually holds, in rupees.
  const nums = (await stocks.locator('.fh-v').allInnerTexts()).map(num);
  assert.deepEqual(nums, [...nums].sort((a, b) => b - a),
    'positions must be ranked by value across the house');
  assert.deepEqual(await stocks.locator('.fh-sym').allInnerTexts(), ['ICICIBANK', 'RELIANCE', 'BHEL', 'HDFCBANK', 'LT']);

  // ── The same book by sector ──────────────────────────────────────────────
  // Two banks make one row; it is the largest, and it opens to its stocks.
  const sectors = page.locator('#fh-secs .fh-sec');
  assert.deepEqual(await sectors.locator('summary .fh-nm').allInnerTexts(),
    ['Banks', 'Petroleum Products', 'Electrical Equipment', 'Construction']);
  const banks = sectors.first();
  assert.match(await banks.locator('summary .fh-n').innerText(), /2 stocks/);
  assert.equal(num(await banks.locator('summary .fh-p').innerText()), 50.1);
  assert.equal(await banks.locator('.fh-sub').isVisible(), false, 'a sector opened by itself');
  await banks.locator('summary').click();
  assert.deepEqual(await banks.locator('.fh-sub .fh-sym').allInnerTexts(), ['ICICIBANK', 'HDFCBANK']);
  const sectorShares = (await sectors.locator('summary .fh-p').allInnerTexts()).map(num);
  assert.ok(Math.abs(sectorShares.reduce((a, b) => a + b, 0) - 100) < 0.2, 'the sectors do not add up to 100: ' + sectorShares);

  // The find box narrows the stocks by name, symbol or sector, and says so
  // when nothing matches.
  await page.locator('#fh-find').fill('bank');
  assert.deepEqual(await stocks.locator('.fh-sym').allInnerTexts(), ['ICICIBANK', 'HDFCBANK']);
  await page.locator('#fh-find').fill('zzz');
  assert.match(await page.locator('#fh-rows .fh-none').innerText(), /No holding matches/);
  await page.locator('#fh-find').fill('');
  assert.equal(await stocks.count(), 5);

  // ── An unmatched ISIN is counted, not dropped ────────────────────────────
  // The Gold ETF is not an NSE-listed share. It is not a position and not in
  // the total, and the page says how much sits outside it.
  const also = await page.locator('.fh-note', { hasText: 'Also held' }).innerText();
  assert.match(also, /₹192 cr\b/i);
  assert.match(also, /\b1 holdings? that (are|is) not/);
  assert.match(also, /Not counted above/i);

  // ── The pack it came from is one click away ──────────────────────────────
  assert.ok(await page.locator('.iv-asof a[href*="barodabnpparibasmf"]').count() >= 1);

  // ── Phone through desktop, both themes ───────────────────────────────────
  for (const width of [320, 390, 768, 1280]) {
    await page.setViewportSize({ width, height: 1000 });
    for (const theme of ['light', 'dark']) {
      await page.evaluate(t => document.documentElement.dataset.theme = t, theme);
      await page.waitForTimeout(60);
      const over = await page.evaluate(() =>
        document.documentElement.scrollWidth - document.documentElement.clientWidth);
      assert.ok(over <= 1, `horizontal overflow ${over}px at ${width}`);
      const shot = await page.locator('#funds-body').boundingBox();
      await page.screenshot({
        path: path.join(output, `funds-${width}-${theme}.png`),
        fullPage: true,
        clip: shot
          ? { x: 0, y: Math.max(0, shot.y), width, height: Math.min(shot.height, 2600) }
          : undefined,
      });
    }
  }
  await page.setViewportSize({ width: 1280, height: 1000 });
  await page.evaluate(() => document.documentElement.dataset.theme = 'light');

  // ── Nothing read yet ─────────────────────────────────────────────────────
  const page2 = await context.newPage();
  await context.route('**/funds*', async route => {
    if (new URL(route.request().url()).pathname !== '/funds') return route.fallback();
    await new Promise(r => setTimeout(r, 700));
    route.fulfill({ json: { available: false, funds: [], read: 0,
                            listed_with_amfi: 53,
                            message: 'No fund house portfolio has been read yet.' } });
  });
  await page2.goto('http://127.0.0.1:8777/', { waitUntil: 'domcontentloaded' });
  await openTab(page2, 'funds');
  const loading = page2.locator('#funds-body .iv-empty.is-loading');
  try {
    await loading.waitFor({ timeout: 1500 });
    assert.match(await loading.innerText(), /Loading the fund houses/i);
  } catch (_) { /* already settled: the assertion below is the one that counts */ }
  const settled = page2.locator('#funds-body .iv-empty:not(.is-loading)');
  await settled.waitFor();
  assert.match(await settled.innerText(), /No fund house portfolio has been read/i);
  assert.equal(await page2.locator('#funds-body .fh-block, #funds-body .iv-card').count(), 0);

  // ── The engine down: something to press, and the tab asks again too ──────
  const page3 = await context.newPage();
  let down = true, asks = 0;
  await context.route('**/funds*', route => {
    if (new URL(route.request().url()).pathname !== '/funds') return route.fallback();
    asks++;
    return down ? route.fulfill({ status: 503, json: {} }) : route.fulfill({ json: directory });
  });
  await page3.goto('http://127.0.0.1:8777/', { waitUntil: 'domcontentloaded' });
  await openTab(page3, 'funds');
  await page3.locator('#funds-retry').waitFor();
  assert.match(await page3.locator('#funds-body .iv-empty').innerText(), /unreachable/i);
  const failedAsks = asks;
  // Still down: pressing it asks once more and says the same.
  await page3.locator('#funds-retry').click();
  await page3.waitForTimeout(300);
  assert.equal(asks, failedAsks + 1, '"Try again" did not ask again');
  await page3.locator('#funds-retry').waitFor();
  // Leaving the tab and coming back asks again by itself.
  down = false;
  await page3.evaluate(() => window.AltahaNav.go('screener', 'investors', true));
  await page3.locator('#view-investors').waitFor({ state: 'visible' });
  await page3.evaluate(() => window.AltahaNav.go('screener', 'funds', true));
  await page3.locator('#funds-body .iv-card').first().waitFor({ state: 'visible', timeout: 5000 })
    .catch(() => { throw new Error('a fund list that failed once was never asked for again on reopening the tab'); });
  assert.equal(asks, failedAsks + 2);

  assert.deepEqual(errors, [], 'page errors: ' + errors.join('\n'));
  await browser.close();
  server.close();
  console.log('fund house portfolios ok — screenshots in ' +
    path.relative(process.cwd(), output));
})().catch(e => { console.error(e); process.exit(1); });
