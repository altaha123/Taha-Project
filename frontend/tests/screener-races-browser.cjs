/* Late answers on the home page, in a real browser.

   Three boxes on index.html each fire a request and paint whatever comes
   back. Asked twice in quick succession, the slower answer used to land last
   and paint over the newer one. What would fail silently:

     · the analyse box naming one stock and the scorecard showing another;
     · the results card showing the company asked for first, not last;
     · a filings filter showing the previous filter's rows;
     · the first-load check-back on Filings running twice after a filter is
       pressed, so the page polls the exchange feed double;
     · the position sizer offering more shares than the capital can buy.

   Provider calls are fulfilled from fixtures; nothing here touches a network. */

const fs = require('node:fs'), path = require('node:path'),
      http = require('node:http'), assert = require('node:assert/strict');
const { chromium } = require('playwright');

const root = path.resolve('frontend');

const analysis = (ticker, plan) => ({
  name: ticker + ' Limited', ticker: ticker + '.NS', exchange: 'NSE', currency: 'INR',
  price: 100, atr_pct: 2.1, percentile: 60,
  verdict: { tone: 'good', score: 61, label: 'Constructive', summary: 'A summary.', basis: 'A basis.' },
  technical: { score: 60, checks: [] },
  fundamental: { score: null, checks: [] },
  plan: plan || null, plain: null, setup: null, levels: null,
  volume_series: null, shareholding: null, disclaimer: 'Not advice.'
});

/* Entry 100, stop 99.5: half a rupee at risk a share. One per cent of
   ₹1,00,000 is ₹1,000, so the risk rule alone asks for 2,000 shares, which is
   ₹2,00,000 of stock. */
const TIGHT = { stance: 'BUY ZONE', entry: 100, stop: 99.5, risk_pct: 0.5, targets: [103], rr: 6 };

const results = sym => ({
  available: true, symbol: sym, name: sym + ' Limited', quarter: 'Q2 FY27',
  as_of: '2026-09-30', filed_at: '13-Oct-2026 16:34:09', basis: 'consolidated',
  pat_cr: 81.38, pat_yoy_pct: 117.9, pat_yoy_base_cr: 37.35, revenue_cr: 739.44,
  revenue_yoy_pct: 60.7, net_margin_pct: 11, net_margin_yoy_pct: 8.1,
  revenue_series: [{ period: 'Q2 FY27', value_cr: 739.44 }, { period: 'Q1 FY27', value_cr: 572.34 }],
  pat_series: [{ period: 'Q2 FY27', value_cr: 81.38 }, { period: 'Q1 FY27', value_cr: 64.29 }],
  bullets: [], note: '', disclaimer: ''
});

const filing = sym => ({ symbol: sym, company: sym + ' Limited', headline: 'A filing by ' + sym,
  at: '2026-10-14T10:00:00+05:30', category: 'Results', importance: 'high',
  pdf: 'https://www.bseindia.com/x/' + sym + '.pdf' });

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

const later = (ms, fn) => new Promise(res => setTimeout(res, ms)).then(fn);

(async () => {
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  const origin = 'http://127.0.0.1:' + server.address().port;
  const browser = await chromium.launch({
    headless: true, executablePath: process.env.CHROMIUM_PATH || undefined });
  const context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
  await context.addInitScript(() => localStorage.setItem('altaha-guide-dismissed', '1'));
  const page = await context.newPage(), errors = [];
  page.on('pageerror', e => errors.push(String(e.stack)));

  /* What /announcements answers is set by each part of the test. */
  let filingsAnswer = () => ({ rows: [], count: 0 });
  let filingsCalls = [];

  await context.route('**/*', route => {
    const u = new URL(route.request().url());
    if (u.hostname === '127.0.0.1') return route.continue();
    if (['script', 'font', 'stylesheet'].includes(route.request().resourceType())) return route.abort();
    if (u.pathname === '/analyze') {
      const t = u.searchParams.get('ticker');
      // The first stock asked for is the slow one.
      if (t === 'SLOWCO') return later(900, () => route.fulfill({ json: analysis('SLOWCO') }));
      if (t === 'MISSING') return later(900, () => route.fulfill({ status: 404, json: { detail: 'No such symbol: MISSING' } }));
      if (t === 'TIGHT') return route.fulfill({ json: analysis('TIGHT', TIGHT) });
      return route.fulfill({ json: analysis(t) });
    }
    if (u.pathname === '/results') {
      const t = u.searchParams.get('ticker');
      if (t === 'SLOWCO') return later(900, () => route.fulfill({ json: results('SLOWCO') }));
      return route.fulfill({ json: results(t) });
    }
    if (u.pathname === '/announcements') {
      filingsCalls.push(u.search);
      return filingsAnswer(u, route);
    }
    return route.fulfill({ json: { available: false, rows: [], symbols: [], book: [],
                                   items: [], sectors: [], rankings: [], status: 'idle' } });
  });

  await page.goto(origin + '/', { waitUntil: 'domcontentloaded' });
  await page.waitForFunction(() => typeof window.analyse === 'function' &&
    typeof getResults === 'function' && typeof loadFilings === 'function');
  await page.waitForTimeout(1500);   // let the page's own start-up reads finish

  /* ── 1 · Two stocks asked for: the card is the second one's ────────────── */

  await page.evaluate(() => { window.analyse('SLOWCO'); window.analyse('FASTCO'); });
  await page.waitForFunction(() => /FASTCO/.test(document.getElementById('csym').textContent));
  await page.waitForTimeout(1400);   // the slow answer has arrived by now
  assert.equal(await page.locator('#tk').inputValue(), 'FASTCO');
  assert.match(await page.locator('#csym').innerText(), /^FASTCO/,
    'the slower answer for the first stock painted over the second');
  assert.equal(await page.locator('#cname').innerText(), 'FASTCO Limited');

  /* A late "no such symbol" for the first must not hide the second's card. */
  await page.evaluate(() => { window.analyse('MISSING'); window.analyse('FASTCO'); });
  await page.waitForTimeout(1400);
  assert.equal(await page.evaluate(() => document.getElementById('result').style.display), 'block',
    'a late error for an earlier stock hid the card of the stock asked for last');
  assert.ok(!/No such symbol/.test(await page.evaluate(() => document.getElementById('state').textContent)));

  /* ── 2 · The position sizer never offers more than the capital buys ────── */

  await page.evaluate(() => window.analyse('TIGHT'));
  await page.waitForFunction(() => /TIGHT/.test(document.getElementById('csym').textContent));
  const size = () => page.evaluate(() => ['pshares', 'pval', 'ploss'].map(
    id => Number(document.getElementById(id).textContent.replace(/,/g, ''))));
  assert.equal(await page.locator('#pcap').inputValue(), '100000');
  assert.deepEqual(await size(), [1000, 100000, 500],
    'the sizer offered a position larger than the capital, or a loss for shares it did not show');
  /* Where the risk rule is the tighter limit it still decides. */
  await page.evaluate(() => { const s = document.getElementById('prisk'); s.value = '0.5';
    s.dispatchEvent(new Event('change')); });
  assert.deepEqual(await size(), [1000, 100000, 500]);
  await page.evaluate(() => { _plan = Object.assign({}, _plan, { stop: 90 }); sizePosition(); });
  assert.deepEqual(await size(), [50, 5000, 500], 'the risk rule no longer sizes an ordinary stop');

  /* ── 3 · Two results asked for: the card is the second one's ───────────── */

  await page.evaluate(() => { getResults('SLOWCO'); getResults('FASTCO'); });
  await page.waitForFunction(() => document.getElementById('rsym').textContent === 'FASTCO');
  await page.waitForTimeout(1400);
  assert.equal(await page.locator('#rsym').evaluate(el => el.textContent), 'FASTCO',
    'the slower results answer painted over the company asked for last');
  assert.equal(await page.locator('#rtk').inputValue(), 'FASTCO');

  /* ── 4 · A filings filter shows its own rows, not the previous filter's ── */

  filingsAnswer = (u, route) => u.searchParams.get('min_importance') === 'medium'
    ? later(900, () => route.fulfill({ json: { rows: [filing('OLDCO')], count: 1 } }))
    : route.fulfill({ json: { rows: [filing('NEWCO')], count: 1 } });
  await page.evaluate(() => { fImp = 'medium'; loadFilings(); });
  await page.evaluate(() => document.querySelector('#fimpbar [data-imp="high"]').click());
  await page.waitForFunction(() => /NEWCO/.test(document.getElementById('frows').textContent));
  await page.waitForTimeout(1400);
  const shown = await page.evaluate(() => document.getElementById('frows').textContent);
  assert.ok(/NEWCO/.test(shown) && !/OLDCO/.test(shown),
    'the previous filter’s late answer replaced the rows of the filter now chosen');

  /* ── 5 · One check-back while the exchange is still being read, not two ─── */

  filingsAnswer = (u, route) => route.fulfill({ json: { rows: [], first_load: true, refreshing: true } });
  filingsCalls = [];
  await page.evaluate(() => { fImp = 'medium'; loadFilings(); });
  await page.waitForTimeout(300);
  await page.evaluate(() => document.querySelector('#fimpbar [data-imp="high"]').click());
  await page.waitForTimeout(6200);   // one check-back period (5 s) and a little
  assert.equal(filingsCalls.length, 3,
    'pressing a filter left the earlier check-back running beside the new one: ' + filingsCalls.join(' '));
  assert.match(filingsCalls[2], /min_importance=high/);
  filingsAnswer = (u, route) => route.fulfill({ json: { rows: [filing('NEWCO')], count: 1 } });
  await page.evaluate(() => loadFilings());

  assert.deepEqual(errors, [], 'the page threw:\n' + errors.join('\n'));
  await browser.close();
  server.close();
  console.log('screener races: all assertions passed');
})().catch(e => { console.error(e); server.close(); process.exit(1); });
