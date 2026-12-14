/* The company card at the top of a stock's Overview, in a real Chromium.
   Run from the repository root: node frontend/tests/stock-about-browser.cjs

   What this is guarding:
     · The company description leads, followed by the ratios, then the
       interactive score and performance chart.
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
        if (opts.research) {
          a.business_model = {key: 'industrial'};
          a.ratio_sources = {book_value: '2026-03-31', price_date: '2026-11-19'};
          a.ratios.book_value = 53;
          a.valuation = {available: true, status: 'ok', price: 100, pe_now: 10,
            actual_growth_pct: 10, actual_growth_label: '3Y PAT CAGR',
            reverse_dcf: {implied_growth_pct: 14, exit_pe: 10, discount_rate_pct: 10,
                          payout_pct: 0, horizon_years: 5, scenarios: []}};
        }
        if (opts.history) {
          const previous = JSON.parse(JSON.stringify(a.altaha_score_v4.position));
          previous.confidence *= 0.5;
          previous.final_score = 50 + (previous.final_score - 50) * 0.5;
          a.previous_score = {as_of: '2026-10-19', position: previous, ratios: {pe: 10.8}};
          a.peers.pe.median = 13.7;
        }
        a.profile = Object.assign({}, a.profile || {}, profile);
        if (opts.story !== null) a.business_story = opts.story || story;
        return route.fulfill({ json: a });
      }
      case '/chart': {
        const ticker = u.searchParams.get('ticker');
        const candles = ticker === '^NSEI' ? year.map(r => [r[0], 0, 0, 0, 18000]) : year;
        return route.fulfill({ json: { ticker, currency: 'INR', day_change_pct: 0.84, candles } });
      }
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
    for (const width of [390, 1360]) {
      const { context, page, errors } = await open(browser, port, {
        research: true, context: {viewport: {width, height: 900}}});
      await page.locator('#case-spread').waitFor();
      assert.equal(await page.locator('#case-values strong').count(), 3);
      const base = page.locator('#case-values strong').nth(1);
      const initial = await base.innerText();
      const bear = await page.locator('#case-values strong').first().innerText();
      await page.locator('#case-spread').press('ArrowRight');
      assert.equal(await base.innerText(), initial);
      assert.notEqual(await page.locator('#case-values strong').first().innerText(), bear);
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
      await page.locator('#kgrid .ktile').last().click();
      assert.match(await page.locator('#ratio-note').innerText(), /31 Mar 2026/);
      await page.locator('#case-news').click();
      assert.ok(await page.locator('#pane-news').isVisible());
      assert.deepEqual(errors, []);
      await context.close();
    }
    // A comparable scan supports one horizon only. Never reuse it on the others.
    {
      const { context, page, errors } = await open(browser, port, { history: true });
      await page.locator('#ov-changes').waitFor();
      await page.locator('#ov-changes summary').first().click();
      assert.match(await page.locator('#ov-changes details[open]').innerText(), /confidence/);
      await page.locator('#ov-period select').selectOption('invest');
      assert.equal(await page.locator('#ov-changes').isVisible(), false);
      assert.equal(await page.locator('#hz [data-hz="invest"]').getAttribute('aria-pressed'), 'true');
      await page.locator('#kgrid .ktile').nth(1).click();
      assert.match(await page.locator('#ratio-note').innerText(), /10.8×/);
      assert.match(await page.locator('#kgrid').innerText(), /13.7×/);
      await page.locator('#perf-legend span').nth(1).waitFor();
      await page.locator('#perf-range button').first().click();
      assert.match(await page.locator('#perf-legend').innerText(), /Nifty 50 0%/);
      assert.deepEqual(errors, []);
      await context.close();
    }

    /* ── 1. The company first, its figures below it ─────────────────────── */
    {
      const { context, page, errors } = await open(browser, port);
      await page.locator('#ov-spark svg').waitFor();
      await page.waitForTimeout(900);
      const bounds = sel => page.locator(sel).boundingBox();
      const about = await bounds('#brief'), key = await bounds('.stk-key');
      const score = await bounds('#ov-score'), price = await bounds('#ov-price');
      assert.ok(about.y + about.height <= key.y, 'ratios must follow the business');
      assert.ok(key.y + key.height <= score.y, 'score must follow ratios');
      assert.ok(Math.abs(score.y - price.y) < 2 && score.x < price.x, 'desktop score and price should share a row');
      await page.locator('#kgrid .ktile').nth(2).click();
      assert.match(await page.locator('#ratio-note').innerText(), /book value per share/);
      await page.locator('#kgrid .ktile').nth(2).click();
      assert.match(await page.locator('#ratio-note').innerText(), /Select a figure/);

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
      // The ratio clicks can leave the term beneath the sticky header.
      await cdmo.evaluate(el => el.scrollIntoView({block: 'center', behavior: 'instant'}));
      await page.mouse.move(5, 5);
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

    console.log('stock About: the company is first with its figures below it; words and products open a picture by hover, key and tap');
  } finally {
    await browser.close(); server.close();
  }
})().catch(e => { console.error(e); server.close(); process.exit(1); });
