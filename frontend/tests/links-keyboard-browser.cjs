/* Other people's addresses, and controls a keyboard can reach, in a real
   browser.

   Several lists print a link whose address was written by somebody else: the
   exchange (a filing's PDF), a news feed, a fund house. What would fail
   silently:

     · an address that is not a web address ("javascript:…") put on the page
       as a link, escaped but still live;
     · the symbol on a filing, and on a big-trades row, opening the stock
       for a mouse and being unreachable from a keyboard;
     · the position sizer's two boxes having no name for a screen reader.

   Provider calls are fulfilled from fixtures; nothing here touches a network. */

const fs = require('node:fs'), path = require('node:path'),
      http = require('node:http'), assert = require('node:assert/strict');
const { chromium } = require('playwright');

const root = path.resolve('frontend');
const HOSTILE = 'javascript:window.__pwned=1';

const filing = (sym, pdf) => ({ symbol: sym, company: sym + ' Limited', headline: 'A filing by ' + sym,
  at: '2026-10-14T10:00:00+05:30', category: 'Results', importance: 'high', pdf });

const FILINGS = { count: 4, rows: [
  filing('GOODCO', 'https://www.bseindia.com/x/GOODCO.pdf'),
  filing('BADCO', HOSTILE),
  filing('OWNCO', '/files/OWNCO.pdf'),
  filing('ELSECO', '//evil.example/x.pdf')] };

const SOCIAL = { posting_mode: 'draft', items: [
  { id: 1, symbol: 'HELDCO', company: 'Held Co', headline: 'Outcome of board meeting', pdf: HOSTILE,
    evidence_ok: false, category_label: 'Board', exchange: 'BSE', time_ist: '10:00' },
  { id: 2, symbol: 'OPENCO', company: 'Open Co', headline: 'Order received', pdf: HOSTILE,
    evidence_ok: true, restated: { body: 'Open Co received an order.' }, x_post: 'Open Co received an order.',
    category_label: 'Order', exchange: 'BSE', time_ist: '10:05' },
  { id: 3, symbol: 'FINECO', company: 'Fine Co', headline: 'Order received', pdf: 'https://www.bseindia.com/x/3.pdf',
    evidence_ok: true, restated: { body: 'Fine Co received an order.' }, x_post: 'Fine Co received an order.',
    category_label: 'Order', exchange: 'BSE', time_ist: '10:06' }] };

const story = (title, link) => ({ lead: { title, link, publication: 'A Paper', when_ist: '10:00' },
  corroboration: 1, themes: ['Markets'], members: [{ title }], publications: ['A Paper'], speculative: false });
const NEWS = { total_clusters: 2, total_stories: 2, clusters: [
  story('A hostile story', HOSTILE), story('A real story', 'https://news.example/a-real-story')] };

const DEALS = { available: true, source: 'live', as_on: '14 Oct 2026', counts: { bulk: 1, block: 0, short: 0 },
  total_symbols: 1, caveat: '', symbols: [{ symbol: 'DEALCO', name: 'Deal Co Limited', net_cr: 12.5,
    gross_cr: 30, deals: 2, top_buyers: [], top_sellers: [], reading: 'Net buying.' }] };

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
  await context.addInitScript(() => {
    localStorage.setItem('altaha-guide-dismissed', '1');
    localStorage.setItem('altaha-session-v1', 'tok-test');   // member tools open
  });
  const page = await context.newPage(), errors = [], analysed = [];
  page.on('pageerror', e => errors.push(String(e.stack)));

  await context.route('**/*', route => {
    const u = new URL(route.request().url());
    // By origin, not host name: on a local address the social desk asks port 8000.
    if (u.origin === origin) return route.continue();
    if (['script', 'font', 'stylesheet'].includes(route.request().resourceType())) return route.abort();
    if (u.pathname === '/announcements') return route.fulfill({ json: FILINGS });
    if (u.pathname === '/social/feed') return route.fulfill({ json: SOCIAL });
    if (u.pathname === '/social/news/feed') return route.fulfill({ json: NEWS });
    if (u.pathname === '/deals') return route.fulfill({ json: DEALS });
    if (u.pathname === '/analyze') analysed.push(u.searchParams.get('ticker'));
    return route.fulfill({ json: { available: false, rows: [], symbols: [], book: [],
                                   items: [], sectors: [], rankings: [], status: 'idle' } });
  });

  await page.goto(origin + '/', { waitUntil: 'domcontentloaded' });
  await page.waitForFunction(() => typeof loadFilings === 'function' && window.AltahaSocial && window.AltahaNav);
  await page.waitForTimeout(1500);   // let the page's own start-up settle

  /* ── 1 · The position sizer's boxes have names ─────────────────────────── */

  assert.ok(await page.locator('#pcap').getAttribute('aria-label'), 'the capital box has no name');
  assert.ok(await page.locator('#prisk').getAttribute('aria-label'), 'the risk box has no name');

  /* ── 2 · A filing's link is only ever a web address ────────────────────── */

  await page.evaluate(() => loadFilings());
  await page.waitForFunction(() => /ELSECO/.test(document.getElementById('frows').textContent));
  assert.deepEqual(await page.locator('#frows a.fpdf').evaluateAll(a => a.map(x => x.getAttribute('href'))),
    ['https://www.bseindia.com/x/GOODCO.pdf', '#', '/files/OWNCO.pdf', '#'],
    'a filing link that is not a web address was put on the page');
  const chip = page.locator('#frows [data-open="GOODCO"]');
  assert.equal(await chip.getAttribute('role'), 'button');
  assert.equal(await chip.getAttribute('tabindex'), '0', 'the symbol on a filing cannot be reached by keyboard');

  /* ── 3 · The social desk: a filing's PDF and a headline's address ──────── */

  await page.evaluate(() => { window.AltahaSocial.open(); window.AltahaSocial.tab('filings'); });
  await page.waitForFunction(() => document.querySelectorAll('#as-list .as-row').length === 3, null, { timeout: 6000 })
    .catch(async () => { throw new Error('the social desk did not list the filings: ' +
      await page.evaluate(() => { try { return document.getElementById('as-list').outerHTML.slice(0, 600); } catch (e) { return String(e); } })); });
  assert.deepEqual(await page.locator('#as-list a[href]').evaluateAll(a => a.map(x => [x.textContent, x.getAttribute('href')])),
    [['Read the PDF', '#'], ['Open the filing', '#'], ['Open the filing', 'https://www.bseindia.com/x/3.pdf']]);
  await page.evaluate(() => window.AltahaSocial.tab('news'));
  await page.waitForFunction(() => /A real story/.test(document.getElementById('as-list').textContent));
  assert.deepEqual(await page.locator('#as-list .as-headline a').evaluateAll(a => a.map(x => x.getAttribute('href'))),
    ['#', 'https://news.example/a-real-story'], 'a headline whose address is not a web address was linked');
  await page.evaluate(() => window.AltahaSocial.close());

  /* ── 4 · Big trades: the symbol answers to the keyboard ────────────────── */

  await page.evaluate(() => window.AltahaNav.go('discover', 'deals', true));
  const sym = page.locator('.dl-sym[data-t="DEALCO"]').first();
  await sym.waitFor({ timeout: 8000 });
  assert.equal(await sym.getAttribute('role'), 'button');
  assert.equal(await sym.getAttribute('tabindex'), '0', 'the symbol on a big trade cannot be reached by keyboard');
  await sym.focus();
  await page.keyboard.press('Enter');
  await page.waitForTimeout(500);
  assert.deepEqual(analysed, ['DEALCO'], 'Enter on a big trade’s symbol did not open it');
  await sym.focus();
  await page.keyboard.press('Space');
  await page.waitForTimeout(500);
  assert.deepEqual(analysed, ['DEALCO', 'DEALCO'], 'Space on a big trade’s symbol did not open it');

  /* ── 5 · Enter on a filing's symbol opens the company ──────────────────── */

  await page.evaluate(() => switchTab('filings'));   // on screen, so it can take the focus
  await page.locator('#frows [data-open="GOODCO"]').waitFor({ state: 'visible' });
  assert.equal(await page.evaluate(() => window.__pwned), undefined);
  assert.deepEqual(errors, [], 'the page threw:\n' + errors.join('\n'));
  await page.evaluate(() => document.querySelector('#frows [data-open="GOODCO"]').focus());
  await Promise.all([
    page.waitForURL(u => /stock\.html\?ticker=GOODCO$/.test(String(u)), { timeout: 5000 }),
    page.keyboard.press('Enter')]).catch(() => { throw new Error('Enter on a filing’s symbol did nothing'); });

  await browser.close();
  server.close();
  console.log('links and keyboard: all assertions passed');
})().catch(e => { console.error(e); server.close(); process.exit(1); });
