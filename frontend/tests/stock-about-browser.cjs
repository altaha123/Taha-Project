/* The company card at the top of a stock's Overview, in a real Chromium.
   Run from the repository root: node frontend/tests/stock-about-browser.cjs

   What this is guarding:
     · THE COMPANY COMES FIRST, WITH ITS FIGURES BESIDE IT. "What this company
       does" is the first card, Key figures starts on the same line to its
       right, and neither column ends far short of the other. The card used
       to sit under the figures and the chart with an empty column beside it.
     · THE BUSINESS IS THREE NUMBERED STEPS: what it sells, who buys from it,
       how it makes money, in that order.
     · A WORD A READER MAY NOT KNOW OPENS A PICTURE: on hover, on keyboard
       focus and on a tap. It closes when the pointer or focus leaves, on
       Escape, on a second tap and on a tap elsewhere. It is underlined once
       on the card however often it is used.
     · A PRODUCT OPENS ONE TOO, and leads with the picture of a word in its
       own name where there is one.
     · THE CARD NEVER RUNS OFF THE SCREEN, on a desktop or a phone.
     · NOTHING HERE IS NEEDED TO SHOW THE COMPANY. An older server that sends
       no story, and a glossary that fails to load, each leave a readable card
       and no error.

   The story is shaped as backend/company_story.py build_story() returns it. */

const fs = require('node:fs'), path = require('node:path'),
      http = require('node:http'), assert = require('node:assert/strict');
const { chromium } = require('playwright');

const root = path.resolve('frontend');
const fx = JSON.parse(fs.readFileSync(path.join(root, 'tests/fixtures/stock-page.json'), 'utf8'));

const story = {
  curated: true, visual_theme: 'pharma',
  simple_summary: 'Northfield Pharma develops and makes drugs for other pharma companies (a CDMO), and sells its own generics. Its CDMO arm is the larger one.',
  how_it_earns: 'Fees from drug companies that hire it, and sales of generics and APIs to hospitals.',
  customers: ['Global Drug Companies', 'Hospitals', '<b>Families</b>'],
  products: [
    { name: 'Contract Drug Making (CDMO)', icon: 'gear', desc: 'Develops and manufactures APIs for other drug companies.' },
    { name: 'Hospital Medicines', icon: 'spark', desc: 'Anaesthetics and intensive-care injectables.' },
    { name: 'Consumer <i>Healthcare</i>', icon: 'bag', desc: 'Brands sold over the counter at chemists.' },
  ],
};
const profile = { description: 'Northfield Pharma Limited operates as a pharmaceutical company. '.repeat(8),
                  employees: 7120, website: 'https://www.northfield.example', sector: 'Healthcare',
                  industry: 'Drug Manufacturers - Specialty & Generic' };

const types = { '.js': 'text/javascript; charset=utf-8', '.css': 'text/css; charset=utf-8',
                '.html': 'text/html; charset=utf-8', '.png': 'image/png' };
const server = http.createServer((req, res) => {
  const p = decodeURIComponent(req.url.split('?')[0]);
  const file = path.join(root, p === '/' ? '/index.html' : p);
  if (!file.startsWith(root + path.sep)) { res.writeHead(403).end(); return; }
  try {
    res.setHeader('Content-Type', types[path.extname(file)] || 'application/octet-stream');
    res.end(fs.readFileSync(file));
  } catch (_) { res.writeHead(404).end(); }
});

const year = Array.from({ length: 120 }, (_, i) => {
  const v = 880 + i * 2.3 + (i % 7) * 4;
  return [new Date(Date.UTC(2025, 10, 20) + i * 3 * 86400000).toISOString().slice(0, 10), v, v, v, v, 1000];
});

async function open(browser, port, opts) {
  opts = opts || {};
  const context = await browser.newContext(Object.assign({ viewport: { width: 1440, height: 1000 } }, opts.context));
  const page = await context.newPage(), errors = [];
  page.on('pageerror', e => errors.push(String(e.stack || e)));
  await context.route('**/*', route => {
    const u = new URL(route.request().url());
    if (u.hostname === '127.0.0.1') {
      if (opts.noTerms && u.pathname === '/company-terms.js') return route.abort();
      return route.continue();
    }
    if (u.hostname !== 'taha-project.onrender.com') return route.abort();
    switch (u.pathname) {
      case '/analyze': {
        const a = JSON.parse(JSON.stringify(fx.analyze));
        a.profile = Object.assign({}, a.profile || {}, profile);
        if (opts.story !== null) a.business_story = opts.story || story;
        return route.fulfill({ json: a });
      }
      case '/chart': return route.fulfill({ json: { currency: 'INR', day_change_pct: 0.84, candles: year } });
      case '/stock/news': return route.fulfill({ json: fx.news });
      case '/stock/filings': return route.fulfill({ json: Object.assign({}, fx.filings, { rows: fx.filings.rows.slice(0, 3), count: 3 }) });
    }
    return route.fulfill({ json: { available: false, rows: [], items: [] } });
  });
  await page.goto(`http://127.0.0.1:${port}/stock.html?ticker=NORTHBANK`, { waitUntil: 'domcontentloaded' });
  await page.locator('#kgrid .ktile').first().waitFor();
  await page.locator('#brief').waitFor();
  return { context, page, errors };
}

const pop = page => page.locator('#tp-pop');
const shown = page => page.evaluate(() => { const p = document.getElementById('tp-pop'); return !!p && !p.hidden; });
async function onScreen(page) {
  const b = await pop(page).boundingBox(), vp = page.viewportSize();
  assert.ok(b.x >= 0 && b.x + b.width <= vp.width + 1, 'the card runs off the side of the screen: ' + JSON.stringify(b));
  assert.ok(b.y >= 0, 'the card runs off the top of the screen: ' + JSON.stringify(b));
}

(async () => {
  await new Promise(r => server.listen(0, '127.0.0.1', r));
  const port = server.address().port;
  const browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH || undefined });
  try {
    /* ── 1. The company first, its figures beside it ─────────────────────── */
    {
      const { context, page, errors } = await open(browser, port);
      const first = sel => page.locator(sel).evaluateAll(els => els.filter(e => !e.hidden).map(e => e.id || e.className));
      assert.equal((await first('.ov-main > *'))[0], 'brief', 'the company is not the first card');
      assert.match((await first('.ov-rail > *'))[0], /stk-key/, 'the figures are not at the top of the rail');
      // The cards rise into place one after another; measure once they have.
      await page.waitForTimeout(900);
      const about = await page.locator('#brief').boundingBox(), key = await page.locator('.stk-key').boundingBox();
      assert.ok(Math.abs(about.y - key.y) <= 2, 'the company and its figures do not start on one line');
      assert.ok(about.x + about.width < key.x, 'the figures are not beside the company');
      // Neither column ends far short of the other: that was the empty gap.
      await page.locator('#ov-spark svg').waitFor();
      const h = await page.evaluate(() => [document.querySelector('.ov-main').offsetHeight, document.querySelector('.ov-rail').offsetHeight]);
      assert.ok(Math.abs(h[0] - h[1]) < 420, 'one column ends far short of the other: ' + h);
      // In the rail the figures are two to a row.
      const xs = await page.locator('#kgrid .ktile').evaluateAll(t => [...new Set(t.map(e => Math.round(e.getBoundingClientRect().x)))]);
      assert.equal(xs.length, 2);

      // Three numbered steps, in order.
      assert.deepEqual(await page.locator('.bs-step h3').allInnerTexts().then(a => a.map(t => t.replace(/\s+/g, ' ').trim().toUpperCase())),
        ['1 WHAT IT SELLS', '2 WHO BUYS FROM IT', '3 HOW IT MAKES MONEY']);
      assert.equal(await page.locator('.bs-prod').count(), 3);
      // What the server sent is text, never markup.
      assert.equal(await page.locator('#brief-story b b, #brief-story .bs-cust b, #brief-story .bs-p-copy i').count(), 0);
      assert.match(await page.locator('.bs-custs').innerText(), /<b>Families<\/b>/);

      // A word is underlined once, where it is first met.
      assert.deepEqual(await page.locator('.tp-term').evaluateAll(a => a.map(b => [b.dataset.term, b.textContent])),
        [['cdmo', 'CDMO'], ['generic', 'generics'], ['api', 'APIs']]);
      assert.match(await page.locator('#brief-tag').innerText(), /open a picture/i);

      /* ── 2. Hover: the picture, the letters spelt out, the meaning ─────── */
      assert.equal(await shown(page), false);
      const cdmo = page.locator('.tp-term[data-term="cdmo"]');
      await cdmo.hover();
      await pop(page).waitFor();
      assert.equal(await cdmo.getAttribute('aria-describedby'), 'tp-pop');
      assert.equal(await pop(page).getAttribute('role'), 'tooltip');
      assert.equal(await pop(page).locator('.tp-flow figure').count(), 3, 'the picture is not three steps');
      assert.match(await pop(page).innerText(), /Contract Development and Manufacturing Organisation/);
      assert.match(await pop(page).innerText(), /for other drug companies/);
      await onScreen(page);
      await page.mouse.move(5, 5);
      await page.waitForFunction(() => document.getElementById('tp-pop').hidden);
      assert.equal(await cdmo.getAttribute('aria-describedby'), null);

      // A drawing, for a word that has one.
      await page.locator('.tp-term[data-term="generic"]').hover();
      await pop(page).locator('.tp-art svg').waitFor();
      assert.match(await pop(page).innerText(), /Original brand[\s\S]*Generic[\s\S]*same medicine/i);
      await page.mouse.move(5, 5);
      await page.waitForFunction(() => document.getElementById('tp-pop').hidden);

      /* ── 3. A product ──────────────────────────────────────────────────── */
      await page.locator('.bs-prod[data-prod="0"]').hover();
      await pop(page).waitFor();
      let text = await pop(page).innerText();
      assert.match(text, /Contract Drug Making \(CDMO\)/);
      assert.equal(await pop(page).locator('.tp-flow').count(), 1, 'a product named for a CDMO did not lead with its picture');
      assert.match(text, /Active Pharmaceutical Ingredient/, 'a word in the product\'s description is not explained');
      await onScreen(page);
      // Moving within the product is not leaving it.
      await page.locator('.bs-prod[data-prod="0"] p').hover();
      assert.equal(await shown(page), true);
      await page.locator('.bs-prod[data-prod="2"]').hover();
      await page.waitForFunction(() => /Consumer/.test(document.getElementById('tp-pop').textContent));
      assert.equal(await pop(page).locator('.tp-scene').count(), 1);
      assert.equal(await pop(page).locator('i').evaluateAll(a => a.filter(e => e.textContent === 'Healthcare').length), 0,
        'a product\'s name was written into the card as markup');
      await page.mouse.move(5, 5);
      await page.waitForFunction(() => document.getElementById('tp-pop').hidden);

      /* ── 4. Keyboard ───────────────────────────────────────────────────── */
      await cdmo.focus();
      await pop(page).waitFor();
      await page.keyboard.press('Escape');
      assert.equal(await shown(page), false, 'Escape left the card open');
      await page.locator('.bs-prod[data-prod="1"]').focus();
      await pop(page).waitFor();
      assert.match(await pop(page).innerText(), /Hospital Medicines/);
      await page.keyboard.press('Tab');
      await page.waitForFunction(() => /Consumer/.test(document.getElementById('tp-pop').textContent));
      await page.evaluate(() => document.activeElement.blur());
      assert.equal(await shown(page), false, 'the card stayed open after focus left');

      // The page scrolling takes the card away: it would be left behind.
      await cdmo.hover();
      await pop(page).waitFor();
      await page.mouse.wheel(0, 300);
      await page.waitForFunction(() => document.getElementById('tp-pop').hidden);

      // The provider's own description is still there, folded.
      await page.locator('#brief-more').click();
      assert.equal(await page.locator('#brief-body.open').count(), 1);
      assert.match(await page.locator('#brief-meta').innerText(), /7,120 employees/);
      assert.deepEqual(errors, []);
      await context.close();
    }

    /* ── 5. A phone: the order, a tap, and nothing off the screen ────────── */
    {
      const { context, page, errors } = await open(browser, port, {
        context: { viewport: { width: 390, height: 800 }, hasTouch: true, isMobile: true } });
      const y = async sel => (await page.locator(sel).boundingBox()).y;
      assert.ok(await y('#brief') < await y('.stk-key'), 'on a phone the figures are above the company');
      assert.ok(await y('.stk-key') < await y('#ov-score'), 'on a phone the score is above the figures');
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), 'the page scrolls sideways');

      const cdmo = page.locator('.tp-term[data-term="cdmo"]');
      // Brought into view first: the card closes when the page scrolls, and
      // the scroll a test does to reach the word is not a reader's tap.
      await cdmo.scrollIntoViewIfNeeded();
      await page.waitForTimeout(300);
      await cdmo.tap();
      await pop(page).waitFor();
      await onScreen(page);
      await page.waitForTimeout(450);
      await cdmo.tap();
      assert.equal(await shown(page), false, 'a second tap did not close the card');
      await page.locator('.bs-prod[data-prod="1"]').scrollIntoViewIfNeeded();
      await page.waitForTimeout(300);
      await page.locator('.bs-prod[data-prod="1"]').tap();
      await pop(page).waitFor();
      assert.match(await pop(page).innerText(), /Hospital Medicines/);
      await onScreen(page);
      await page.locator('#brief-h').tap();
      assert.equal(await shown(page), false, 'a tap elsewhere did not close the card');
      assert.deepEqual(errors, []);
      await context.close();
    }

    /* ── 6. A server that sends no story ─────────────────────────────────── */
    {
      const { context, page, errors } = await open(browser, port, { story: null });
      assert.equal(await page.locator('#brief').isVisible(), true);
      assert.equal(await page.locator('.bs-banner, .bs-step, .tp-term').count(), 0);
      assert.match(await page.locator('#brief-body').innerText(), /Northfield Pharma Limited operates/);
      assert.match(await page.locator('#brief-tag').innerText(), /Drug Manufacturers/i);
      assert.deepEqual(errors, []);
      await context.close();
    }

    /* ── 7. The glossary did not load ────────────────────────────────────── */
    {
      const { context, page, errors } = await open(browser, port, { noTerms: true });
      assert.match(await page.locator('.bs-summary').innerText(), /\(a CDMO\)/);
      assert.equal(await page.locator('.bs-step').count(), 3);
      assert.equal(await page.locator('.tp-term, [data-prod]').count(), 0, 'something offers a picture that cannot be shown');
      assert.doesNotMatch(await page.locator('#brief-tag').innerText(), /picture/i);
      assert.deepEqual(errors, []);
      await context.close();
    }

    console.log('stock About: the company is first with its figures beside it; words and products open a picture by hover, key and tap');
  } finally {
    await browser.close(); server.close();
  }
})().catch(e => { console.error(e); server.close(); process.exit(1); });
