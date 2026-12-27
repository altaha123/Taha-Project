/* The news strip above the stock tape, in a real browser.
 *
 * What this asserts:
 *   · headlines from /social/news/feed?sort=coverage move above the tape, each
 *     linked to its own story, with the outlet named
 *   · share tips are left out, and so is an address that is not http(s)
 *   · the slide is seamless: two equal halves, each at least as wide as the strip
 *   · it stops under the pointer
 *   · the page makes room for it: --sh-chrome-h is the header's real height
 *   · with no news the row is gone, and the last good copy stands in for a
 *     feed that cannot be read
 *   · on a phone, and with reduced motion, it is swiped and shows no copies
 *
 * Provider calls are fulfilled from fixtures; nothing here touches a network.
 */
const fs = require('node:fs'), path = require('node:path'), http = require('node:http');
const assert = require('node:assert/strict');
const { chromium } = require('playwright');
const root = path.resolve('frontend'), out = path.resolve('test-results/news-strip');
const PORT = 8793;
const TYPES = { '.js': 'text/javascript', '.css': 'text/css', '.html': 'text/html', '.png': 'image/png', '.woff2': 'font/woff2' };

const story = (title, link, corroboration = 1) => ({
  lead: { title, link, publication: 'Mint' }, corroboration,
  newest_iso: new Date(Date.now() - 2.5 * 3600000).toISOString()
});
const feed = { clusters: [
  story('RBI holds the repo rate at 5.25% <b>again</b>', 'https://example.com/rbi', 3),
  story('Best 3 stocks to buy this week', 'https://example.com/tips'),
  story('A story with a bad address', 'javascript:alert(1)'),
  story('FPIs sell Rs 1 lakh crore of Indian equities in 2026', 'https://example.com/fpi')
] };

const server = http.createServer((req, res) => {
  const p = decodeURIComponent(req.url.split('?')[0]);
  const name = path.join(root, p === '/' ? '/index.html' : p);
  if (!name.startsWith(root + path.sep)) { res.writeHead(403).end(); return; }
  try {
    const body = fs.readFileSync(name);
    res.setHeader('Content-Type', TYPES[path.extname(name)] || 'application/octet-stream');
    res.end(body);
  } catch (e) { res.writeHead(404).end(); }
});

async function open(browser, { news, width = 1280, reduced, file = 'index.html', saved }) {
  const context = await browser.newContext({ viewport: { width, height: 800 }, deviceScaleFactor: 2,
    hasTouch: width < 600, reducedMotion: reduced ? 'reduce' : 'no-preference' });
  await context.addInitScript(s => {
    localStorage.setItem('altaha-session-v1', 'tok-test');
    localStorage.setItem('altaha-guide-dismissed', '1');
    if (s) localStorage.setItem('altaha-news-strip-v1', s);
  }, saved ? JSON.stringify(saved) : null);
  const asked = [];
  await context.route('**/*', route => {
    const u = new URL(route.request().url());
    if (u.hostname === '127.0.0.1') return route.continue();
    if (['script', 'font', 'stylesheet', 'image'].includes(route.request().resourceType())) return route.abort();
    const headers = { 'access-control-allow-origin': '*' };
    if (u.pathname === '/social/news/feed' && u.searchParams.get('sort') === 'coverage') {
      asked.push(u.search);
      return news ? route.fulfill({ json: news, headers }) : route.fulfill({ status: 503, json: {}, headers });
    }
    if (u.pathname === '/market') return route.fulfill({ json: { status: 'closed', indices: [{ label: 'NIFTY 50', level: 25280.4, change_pct: -0.96 }] }, headers });
    return route.fulfill({ json: { available: false, rows: [], rankings: [], sectors: [], items: [], status: 'idle' }, headers });
  });
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', e => errors.push(String(e.stack || e)));
  await page.goto(`http://127.0.0.1:${PORT}/${file}`, { waitUntil: 'domcontentloaded' });
  await page.locator('.sh-bar').waitFor();
  return { page, errors, asked, close: async () => { assert.deepEqual(errors, [], errors.join('\n')); await context.close(); } };
}

const measure = page => page.evaluate(() => {
  const strip = document.getElementById('sh-news'), rail = document.getElementById('sh-newsrail');
  const probe = document.createElement('div');
  probe.style.cssText = 'position:absolute;height:var(--sh-chrome-h)';
  document.body.appendChild(probe);
  const reserved = probe.offsetHeight; probe.remove();
  const all = [...rail.querySelectorAll('.sh-story')], seen = all.filter(a => a.offsetWidth);
  return {
    strip: strip.offsetHeight, chrome: document.querySelector('.sh-chrome').offsetHeight, reserved,
    above: strip.getBoundingClientRect().bottom <= document.getElementById('sh-ticker').getBoundingClientRect().top + 0.5,
    originals: all.filter(a => !a.classList.contains('is-copy')).map(a => ({ text: a.innerText, href: a.href, rel: a.rel })),
    total: all.length, seen: seen.length, rail: rail.offsetWidth, box: rail.parentNode.offsetWidth,
    anim: getComputedStyle(rail).animationName, play: getComputedStyle(rail).animationPlayState,
    overflow: document.documentElement.scrollWidth > innerWidth + 1
  };
});

(async () => {
  await new Promise(r => server.listen(PORT, '127.0.0.1', r));
  fs.mkdirSync(out, { recursive: true });
  const browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH || undefined });
  try {
    for (const file of ['index.html', 'stock.html?ticker=RELIANCE']) {
      const t = await open(browser, { news: feed, file });
      await t.page.locator('.sh-story').first().waitFor();
      const m = await measure(t.page);
      assert.equal(m.originals.length, 2, 'tips or unsafe links reached the strip');
      assert.match(m.originals[0].text, /repo rate at 5\.25% <b>again<\/b>[\s\S]*Mint · 2h ago · 3 outlets/);
      assert.equal(m.originals[0].href, 'https://example.com/rbi');
      assert.match(m.originals[0].rel, /noopener/);
      assert.ok(m.above, 'the strip is not above the tape');
      // The stock page draws two of the header's hairlines outside its rows.
      assert.ok(Math.abs(m.chrome - m.reserved) <= 2, 'the page does not reserve the header\'s real height');
      assert.equal(m.strip, 34);
      assert.equal(m.anim, 'shMarquee');
      assert.equal(m.total % 4, 0, 'the two halves differ');
      assert.ok(m.rail / 2 >= m.box - 1 || m.total === 48, `half the rail is ${m.rail / 2}px in a ${m.box}px strip`);
      assert.equal(m.overflow, false);
      await t.page.mouse.move(640, 15);
      await t.page.waitForFunction(() => getComputedStyle(document.getElementById('sh-newsrail')).animationPlayState === 'paused', null, { timeout: 3000 })
        .catch(async () => assert.fail('the strip moves under the pointer; there: ' + await t.page.evaluate(() => { const n = document.elementFromPoint(640, 15); return n.tagName + '.' + n.className; })));
      await t.page.locator('.sh-chrome').screenshot({ path: path.join(out, file.split('.')[0] + '.png') });
      await t.close();
    }

    // Nothing to show: the row goes, and the page takes its height back.
    for (const news of [null, { clusters: [] }]) {
      const t = await open(browser, { news });
      await t.page.waitForFunction(() => !document.documentElement.classList.contains('sh-has-news'));
      const m = await measure(t.page);
      assert.equal(m.strip, 0);
      assert.equal(m.chrome, m.reserved);
      await t.close();
    }

    // A feed that cannot be read: a recent copy stands in, an old one does not.
    const items = [{ title: 'Saved story', href: 'https://example.com/s', src: 'Mint', at: Date.now() - 3600000, outlets: 1 }];
    let t = await open(browser, { news: null, saved: { at: Date.now() - 3600000, items } });
    await t.page.waitForTimeout(800);
    assert.equal(t.asked.length, 1);
    assert.match((await measure(t.page)).originals[0].text, /Saved story/);
    await t.close();
    t = await open(browser, { news: null, saved: { at: Date.now() - 7 * 3600000, items } });
    await t.page.waitForFunction(() => !document.documentElement.classList.contains('sh-has-news'));
    await t.close();

    // Swiped, not moving: a phone, and a reader who asked for less motion.
    for (const o of [{ width: 390 }, { reduced: true }]) {
      t = await open(browser, { news: feed, ...o });
      await t.page.locator('.sh-story').first().waitFor();
      const m = await measure(t.page);
      assert.equal(m.anim, 'none');
      assert.equal(m.seen, 2, 'copies are showing');
      assert.equal(m.chrome, m.reserved);
      assert.equal(m.overflow, false);
      if (o.width) {
        const moved = await t.page.evaluate(() => { const b = document.querySelector('#sh-news .sh-railbox'); b.scrollLeft = 9999; return b.scrollLeft; });
        assert.ok(moved > 0, 'the strip cannot be swiped');
        await t.page.evaluate(() => { document.querySelector('#sh-news .sh-railbox').scrollLeft = 0; });
        await t.page.screenshot({ path: path.join(out, 'phone.png') });
      }
      await t.close();
    }
    console.log('news strip: ok');
  } finally {
    await browser.close();
    server.close();
  }
})().catch(e => { console.error(e); process.exit(1); });
