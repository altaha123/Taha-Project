/* Run with Playwright and lightweight-charts@4.1.3 on NODE_PATH:
     node frontend/tests/patterns-switch-browser.cjs

   The patterns panel under the Charts tab follows the chart. What would fail
   silently:

     · a symbol being typed in the box sent to the engine a letter at a time
       (/patterns?ticker=IN on the way to INFY);
     · a stock switched while the previous read was still out leaving the
       panel on the previous stock, under the new stock's chart;
     · a slow answer for the previous stock painted after the switch.

   Provider calls are fulfilled from fixtures; nothing here touches a network. */
const fs = require('node:fs'), path = require('node:path'), http = require('node:http'), assert = require('node:assert/strict');
const { chromium } = require('playwright');
const root = path.resolve(__dirname, '..');
const LWC = fs.readFileSync(path.join(path.dirname(require.resolve('lightweight-charts/package.json')), 'dist', 'lightweight-charts.standalone.production.js'), 'utf8');
const TYPES = { '.js': 'text/javascript', '.css': 'text/css', '.html': 'text/html', '.png': 'image/png', '.ico': 'image/x-icon', '.webp': 'image/webp' };

/* Weekday daily candles ending in Nov 2026. */
function candles(n, seed) {
  let s = seed || 7;
  const rnd = () => { s = (s * 1103515245 + 12345) & 0x7fffffff; return s / 0x7fffffff; };
  const out = []; let px = 1300, t = Date.UTC(2026, 10, 20) / 1000;
  while (out.length < n) {
    const d = new Date(t * 1000).getUTCDay();
    if (d === 0 || d === 6) { t -= 86400; continue; }
    const o = px, c = Math.max(50, o * (1 + (rnd() - 0.49) * 0.03)), h = Math.max(o, c) * (1 + rnd() * 0.008), l = Math.min(o, c) * (1 - rnd() * 0.008);
    out.push([t, +o.toFixed(2), +h.toFixed(2), +l.toFixed(2), +c.toFixed(2), null, null, null, null, Math.round(2e6 + rnd() * 9e6)]);
    px = c; t -= 86400;
  }
  return out.reverse();
}

const patterns = sym => ({ available: true, symbol: sym, timeframe: 'daily', as_of: '2026-11-20',
  last_close: 1300, atr: 21.5, count: 0, patterns: [], forward: null, disclaimer: 'Not advice.' });

const server = http.createServer((req, res) => {
  const url = decodeURIComponent(req.url.split('?')[0]);
  const file = path.join(root, url === '/' ? '/index.html' : url);
  if (!file.startsWith(root + path.sep) || !fs.existsSync(file) || fs.statSync(file).isDirectory()) { res.writeHead(404).end(); return; }
  res.setHeader('Content-Type', TYPES[path.extname(file)] || 'application/octet-stream');
  res.end(fs.readFileSync(file));
});

const ready = (page, sym) => page.waitForFunction(s => window.AltahaCharts && AltahaCharts.state().bars > 0 &&
  AltahaCharts.state().sym === s && !document.getElementById('cw-msg').classList.contains('on'), sym, { timeout: 20000 });

(async () => {
  await new Promise(r => server.listen(0, r));
  const base = 'http://localhost:' + server.address().port;
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH || undefined });
  try {
    const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    const page = await context.newPage();
    const errors = [], asked = [];
    let slow = null;                       // a symbol whose patterns take 2.5 s
    page.on('pageerror', e => errors.push(e.message));
    await context.route('**/*', route => {
      const u = new URL(route.request().url());
      if (u.hostname === 'localhost') return route.continue();
      if (/lightweight-charts/.test(u.href)) return route.fulfill({ contentType: 'text/javascript', body: LWC });
      if (u.pathname === '/chart') {
        const tk = u.searchParams.get('ticker') || 'X', c = candles(600, tk.length * 13 + 7), last = c[c.length - 1][4];
        return route.fulfill({ json: { ticker: tk, range: u.searchParams.get('range') || '1D', live: false,
          candles: c, last, prev_close: last * 1.006, levels: { supports: [], resistances: [] } } });
      }
      if (u.pathname === '/patterns') {
        const tk = u.searchParams.get('ticker');
        asked.push(tk);
        if (tk === slow) return new Promise(r => setTimeout(r, 2500)).then(() => route.fulfill({ json: patterns(tk) }));
        return route.fulfill({ json: patterns(tk) });
      }
      if (u.pathname === '/universe') return route.fulfill({ json: { rows: [{ s: 'RELIANCE', n: 'Reliance Industries' }, { s: 'TCS', n: 'Tata Consultancy Services' }, { s: 'INFY', n: 'Infosys' }], count: 3 } });
      if (u.pathname.indexOf('/stream') === 0) return route.abort();
      if (/fonts\.g|googleapis|gstatic/.test(u.hostname)) return route.abort();
      return route.fulfill({ json: { available: false, rows: [], items: [], patterns: [] } });
    });
    const panel = () => page.evaluate(() => (document.getElementById('patpanel') || {}).textContent || '');
    const shows = sym => page.waitForFunction(s => new RegExp(s + ' · 2026-11-20').test(
      (document.getElementById('patpanel') || {}).textContent || ''), sym, { timeout: 8000 });

    await page.goto(base + '/?q=TCS&go=charts');
    await ready(page, 'TCS');
    await shows('TCS');
    /* The panel may read the first chart twice as the tab settles; what
       matters below is which symbols are asked for, not how often. */
    const symbols = () => Array.from(new Set(asked));
    assert.deepEqual(symbols(), ['TCS']);

    /* ── 1 · A symbol being typed is not a symbol asked for ── */
    await page.fill('#cw-in', 'inf');
    await page.waitForTimeout(2300);       // two turns of the panel's one-second watch
    assert.deepEqual(symbols(), ['TCS'], 'a half-typed symbol was sent to the engine: ' + asked.join(', '));
    assert.match(await panel(), /TCS · 2026-11-20/, 'the panel left the chart that is still on screen');
    await page.locator('#cw-sug .cw-pop-i', { hasText: 'INFY' }).dispatchEvent('pointerdown');
    await ready(page, 'INFY');
    await shows('INFY');
    assert.deepEqual(symbols(), ['TCS', 'INFY']);

    /* ── 2 · A stock switched while the last read is still out ── */
    slow = 'RELIANCE';
    await page.evaluate(() => AltahaCharts.open('RELIANCE'));
    await page.waitForFunction(() => /Reading the chart for RELIANCE/.test(document.getElementById('patpanel').textContent), null, { timeout: 5000 });
    await page.evaluate(() => AltahaCharts.open('TCS'));
    await ready(page, 'TCS');
    await shows('TCS').catch(() => { throw new Error('the panel stayed on the previous stock after a quick switch'); });
    await page.waitForTimeout(3000);       // the slow answer for RELIANCE has long since arrived
    assert.match(await panel(), /TCS · 2026-11-20/, 'a late answer for the previous stock painted over the current one');
    assert.equal(asked[asked.length - 1], 'TCS');
    assert.equal(await page.evaluate(() => AltahaCharts.sym()), 'TCS');

    assert.deepEqual(errors, [], 'no page errors');
    await context.close();
    console.log('patterns panel: follows the loaded chart through typing and quick switches');
  } finally {
    await browser.close();
    server.close();
  }
})().catch(e => { console.error(e); process.exit(1); });
