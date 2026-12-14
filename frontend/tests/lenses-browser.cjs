/* The Lenses views in a real Chromium, against responses produced by the real
   backend (backend/tests/make_lenses_fixture.py).

   What is guarded:
     · the Research menu carries a LENSES column in the same shape as the
       others, on desktop and in the mobile drawer, and both items route;
     · the index shows every lens, a count per live lens, and "Coming soon"
       with its reason, never a count, for the blocked ones;
     · a lens page lists its rules, marks each rule ✓ / ✗ / – with the figure
       behind it on hover, and keeps near misses in a collapsible section;
     · the same page ranks the companies that meet several lenses, with a
       badge per lens met, and the old Convergence addresses open it there;
     · the stock page carries no lenses: the card was taken off it, and the
       page no longer loads this file or asks for a company's lens results;
     · every view carries the notice, and no view uses the words the site's
       SEBI position rules out. */
const fs = require('node:fs'), path = require('node:path'),
      http = require('node:http'), assert = require('node:assert/strict');
const { chromium } = require('playwright');

const root = path.resolve('frontend'), output = path.resolve('test-results/lenses');
fs.mkdirSync(output, { recursive: true });
const fx = JSON.parse(fs.readFileSync(path.join(root, 'tests/fixtures/lenses.json'), 'utf8'));
// The quarterly screens under the lens cards (screens.js), produced by the
// real module in backend/tests/make_fundamentals_fixture.py.
const screensFx = JSON.parse(fs.readFileSync(
  path.join(root, 'tests/fixtures/fundamentals-screens.json'), 'utf8'));
const screenCalls = [];
const NOTICE = /Rules-based filters on past filings\. Not investment advice\./;
const BANNED = /\b(buy|sell|target|recommend|top picks|best stocks|should|opportunity)\b/i;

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

/* The Run job, as the API reports it. The test moves it through its states. */
let runStatus = { available: true, running: false, phase: 'idle', computes: 0,
                  profiled: 75, universe: 2319 };
const runCalls = [];

function answer(u, req) {
  const p = u.pathname;
  if (p === '/admin/lenses/run' && req.method() === 'POST') {
    runCalls.push(req.headers()['x-admin-key']);
    runStatus = { ...runStatus, running: true, phase: 'reading', companies_read: 50, computes: 1,
                  started: true };
    return runStatus;
  }
  if (p === '/api/lenses/run') return runStatus;
  if (p === '/fundamentals/screens') { screenCalls.push('index'); return screensFx.index; }
  let sm = p.match(/^\/fundamentals\/screens\/([a-z_]+)$/);
  if (sm) { screenCalls.push(sm[1]); return screensFx.detail[sm[1]]; }
  if (p === '/api/lenses') return fx.index;
  if (p === '/api/lenses/convergence') return fx.convergence[u.searchParams.get('min_lenses') || '3'];
  let m = p.match(/^\/api\/lenses\/stock\/(.+)$/);
  if (m) return fx.stock[decodeURIComponent(m[1])] || fx.stock.NOPE;
  m = p.match(/^\/api\/lenses\/([a-z]+)$/);
  if (m) return fx.lens[m[1]];
  return null;
}

async function wire(context) {
  await context.route('**/*', route => {
    const u = new URL(route.request().url());
    if (u.hostname === '127.0.0.1') return route.continue();
    const type = route.request().resourceType();
    if (['font', 'stylesheet', 'image'].includes(type)) return route.abort();
    if (type === 'script') return route.fulfill({ body: '', contentType: 'text/javascript' });
    const body = answer(u, route.request());
    if (body) return route.fulfill({ json: body });
    return route.fulfill({ json: { available: false, rows: [], items: [] } });
  });
}

async function viewText(page, id) {
  return (await page.locator('#' + id).innerText());
}

(async () => {
  await new Promise(r => server.listen(8781, '127.0.0.1', r));
  const browser = await chromium.launch({ headless: true,
    executablePath: process.env.CHROMIUM_PATH || undefined });
  const errors = [];

  // ── Desktop: the Research menu ─────────────────────────────────────────
  const desk = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
  // Member tools (gate.js) open for a signed-in reader.
  await desk.addInitScript(() => localStorage.setItem('altaha-session-v1', 'tok-test'));
  await wire(desk);
  const page = await desk.newPage();
  page.on('pageerror', e => errors.push(String(e && (e.stack || e.message || e))));
  await page.goto('http://127.0.0.1:8781/', { waitUntil: 'load' });
  await page.waitForTimeout(1200);

  // The Ideas door: its page has the styles in its row of research tools, and its menu
  // carries them as one tool. Convergence was a second entry for the same
  // idea and is a section of the styles page now.
  await page.locator('.sh-door[data-sec="research"]').click();
  await page.locator('#view-ideahub .idk-tool[data-goto="research/lenses"]').waitFor({ state: 'visible' });
  assert.match(await page.locator('#view-ideahub .idk-tool[data-goto="research/lenses"]').innerText(), /Investor styles/);
  await page.mouse.move(720, 860);
  await page.locator('.sh-doorwrap[data-sec="research"]').hover();
  const bar = page.locator('#sh-mega-research');
  await bar.locator('.sh-item[data-tab="lenses"]').waitFor({ state: 'visible' });
  assert.match(await bar.locator('.sh-item[data-tab="lenses"]').innerText(), /Investor styles/);
  assert.equal(await bar.locator('.sh-item[data-tab="convergence"]').count(), 0, 'Convergence is still a tool of its own in the menu');
  // The menu lists names only; what a tool is for is its tooltip.
  assert.match(await bar.locator('.sh-item[data-tab="lenses"]').getAttribute('title'), /agree/);
  await page.screenshot({ path: path.join(output, 'menu-desktop.png') });

  // ── The index ──────────────────────────────────────────────────────────
  await bar.locator('.sh-item[data-tab="lenses"]').click();
  await page.locator('#view-lenses .ln-card').first().waitFor({ state: 'visible' });
  assert.ok(await page.locator('#view-lenses').isVisible());
  assert.match(page.url(), /#research\/lenses$/);
  assert.equal(await page.locator('.ln-card').count(), 10);
  assert.equal(await page.locator('.ln-card.is-soon').count(), 3);
  for (const id of ['moat', 'coffeecan', 'capcycle']) {
    const card = page.locator('.ln-card[data-lens="' + id + '"]');
    assert.match(await card.innerText(), /Coming soon/i);
    assert.equal(await card.locator('.ln-count').count(), 0, id + ' must not show a count');
  }
  const qglp = page.locator('.ln-card[data-lens="qglp"]');
  assert.match(await qglp.innerText(), /Raamdeo Agrawal/i);
  await page.waitForTimeout(1800);      // let the count-up finish
  assert.equal(await qglp.locator('.ln-count b').innerText(),
    String(fx.index.lenses.find(l => l.id === 'qglp').counts.pass));
  assert.match(await viewText(page, 'view-lenses'), NOTICE);
  assert.doesNotMatch(await viewText(page, 'view-lenses'), BANNED);
  await page.screenshot({ path: path.join(output, 'index-desktop.png'), fullPage: true });

  const visibleStyles = page.locator('.ln-card:visible');
  const search = page.locator('#ln-search');
  await page.locator('[data-ln-filter="live"]').click();
  assert.equal(await visibleStyles.count(), 7);
  await search.fill('  lynch ');
  assert.equal(await visibleStyles.count(), 1);
  assert.equal(await visibleStyles.first().getAttribute('data-lens'), 'tenbagger');
  await page.locator('[data-ln-filter="soon"]').click();
  assert.equal(await visibleStyles.count(), 0);
  await page.locator('#ln-clear').click();
  assert.equal(await search.inputValue(), '');
  assert.equal(await visibleStyles.count(), 10);
  await page.emulateMedia({ reducedMotion: 'reduce' });
  assert.equal(await page.locator('.ln-sun').evaluate(el => getComputedStyle(el).animationName), 'none');
  assert.equal(await qglp.evaluate(el => getComputedStyle(el).animationName), 'none');
  await page.emulateMedia({ reducedMotion: 'no-preference' });

  // ── Quarterly screens, under the cards ─────────────────────────────────
  // The three screens with their counts; matches fetched only when one is
  // opened, each carrying the figures that met the condition, in the units
  // they are measured in. A stale company that would otherwise match is not
  // listed.
  const items = page.locator('#screens-body details.sc-item');
  await items.first().waitFor({ state: 'visible' });
  assert.equal(await items.count(), 3);
  assert.deepEqual(await items.evaluateAll(els => els.map(e => e.getAttribute('data-screen'))),
    ['steady_growers', 'turnarounds', 'fcf_compounders']);
  assert.deepEqual(screenCalls, ['index'], 'no screen is fetched until it is opened');
  const grow = page.locator('#screens-body details[data-screen="steady_growers"]');
  assert.match(await grow.locator('summary').innerText(), /Fast growers with expanding margins\s+3 companies/);
  await grow.locator('summary').click();
  await grow.locator('.sc-table tbody tr').first().waitFor();
  // What it looks for, its exact rule and its order, before the companies.
  const growFx = screensFx.index.screens.find(x => x.id === 'steady_growers');
  assert.equal(await grow.locator('.sc-desc').innerText(), growFx.description);
  assert.equal(await grow.locator('.sc-rule').innerText(), growFx.rule);
  assert.equal(await grow.locator('.sc-order').innerText(), growFx.order);
  assert.equal(await grow.locator('.sc-table tbody tr').count(), 3);
  const trent = await grow.locator('.sc-table tbody tr', { hasText: 'TRENT' }).innerText();
  assert.match(trent, /Revenue YoY, Q1 FY27 26\.8%/);
  assert.match(trent, /Operating margin vs a year earlier \+1\.5 pts/, 'a margin change is in points, signed');
  const lender = await grow.locator('.sc-table tbody tr', { hasText: 'BAJFINANCE' }).innerText();
  assert.doesNotMatch(lender, /Operating margin/, 'a lender is shown without an operating margin');
  const turn = page.locator('#screens-body details[data-screen="turnarounds"]');
  assert.match(await turn.locator('summary').innerText(), /Operational turnarounds\s+1 company/);
  await turn.locator('summary').click();
  await turn.locator('.sc-table tbody tr').first().waitFor();
  assert.equal(await turn.locator('.sc-table tbody tr').count(), 1);
  const turnRow = await turn.locator('.sc-table tbody tr').innerText();
  assert.match(turnRow, /VODAIDEA/);
  assert.match(turnRow, /-₹6,400 cr/, 'the year-ago loss is printed, not implied');
  assert.match(turnRow, /Net margin vs a year earlier \+63\.8 pts/);
  const cash = page.locator('#screens-body details[data-screen="fcf_compounders"]');
  await cash.locator('summary').click();
  await cash.locator('.sc-table tbody tr').first().waitFor();
  const cashRows = await cash.locator('.sc-table tbody tr').allInnerTexts();
  assert.equal(cashRows.length, 2);
  assert.match(cashRows[0], /PAGEIND/, 'the company with a free cash flow yield comes first');
  assert.match(cashRows[0], /FCF yield 1\.5%/);
  assert.match(cashRows[0], /ROCE 49\.2%/);
  assert.match(cashRows[0], /Operating cash flow ÷ PAT, FY26 1\.29×/);
  assert.match(cashRows[1], /ECLERX/);
  assert.doesNotMatch(cashRows[1], /FCF yield/, 'no price, no yield: never a yield of 0');
  assert.deepEqual(screenCalls, ['index', 'steady_growers', 'turnarounds', 'fcf_compounders']);
  assert.doesNotMatch(await page.locator('#screens-body').innerText(), /OLDCO/);
  assert.match(await page.locator('#screens-body').innerText(), /not a recommendation/);
  assert.doesNotMatch(await viewText(page, 'view-lenses'), BANNED);
  await page.screenshot({ path: path.join(output, 'screens-desktop.png'), fullPage: true });

  // ── The Run button ─────────────────────────────────────────────────────
  const runBtn = page.locator('#ln-runbtn');
  assert.ok(await runBtn.isVisible(), 'the Lenses page has a Run button');
  assert.match(await page.locator('#ln-runst').innerText(), /75 of 2,319 companies/);
  page.once('dialog', d => d.accept('test-key'));
  await runBtn.click();
  await page.waitForFunction(() => /Reading industry and ownership: 50/.test(
    document.getElementById('ln-runst').textContent));
  assert.deepEqual(runCalls, ['test-key'], 'the key goes in the X-Admin-Key header');
  assert.equal(await runBtn.isDisabled(), true, 'Run cannot be pressed twice while running');
  assert.ok(await page.locator('#ln-stopbtn').isVisible());
  runStatus = { ...runStatus, running: false, phase: 'done', computes: 3, profiled: 125,
                message: 'Every company has been read.' };
  await page.waitForFunction(() => /Every company has been read/.test(
    (document.getElementById('ln-runst') || {}).textContent || ''), null, { timeout: 15000 });
  assert.equal(await page.locator('#ln-runbtn').isDisabled(), false);
  await page.screenshot({ path: path.join(output, 'run-desktop.png') });

  // ── One lens ───────────────────────────────────────────────────────────
  await qglp.click();
  await page.locator('.ln-hero').waitFor({ state: 'visible' });
  assert.match(page.url(), /#research\/lenses\/qglp$/);
  assert.equal(await page.locator('#screens-body').isVisible(), false,
    'the screens belong to the lens index, not a lens page');
  assert.equal(await page.locator('.ln-rulelist li').count(), 4);
  const passRow = page.locator('.ln-results .ln-table tbody tr').first();
  assert.match(await passRow.innerText(), /GROW/);
  assert.equal(await passRow.locator('.ln-cell.is-pass').count(), 4);
  const tip = await passRow.locator('.ln-cell').first().getAttribute('title');
  assert.match(tip, /^Passes: Return on equity above 20% · \d/, 'hover shows the value: ' + tip);
  assert.match(await passRow.innerText(), /4 of 4/);
  const near = page.locator('details.ln-near');
  assert.equal(await near.getAttribute('open'), null, 'near misses start collapsed');
  await near.locator('summary').click();
  const nearRow = near.locator('tbody tr').first();
  assert.match(await nearRow.innerText(), /STEADY/);
  assert.equal(await nearRow.locator('.ln-cell.is-fail').count(), 1);
  assert.match(await viewText(page, 'view-lenses'), NOTICE);
  assert.doesNotMatch(await viewText(page, 'view-lenses'), BANNED);
  await page.screenshot({ path: path.join(output, 'lens-desktop.png'), fullPage: true });

  // A deep link lands on the lens, and back returns to the index.
  await page.goto('http://127.0.0.1:8781/#research/lenses/moat', { waitUntil: 'load' });
  await page.locator('.ln-soonbox').waitFor({ state: 'visible', timeout: 8000 });
  assert.match(await page.locator(".ln-soonbox").innerText(), /Coming soon/i);
  assert.equal(await page.locator('.ln-table').count(), 0, 'a coming-soon lens lists no companies');
  await page.locator('.ln-back a').click();
  await page.locator('.ln-card').first().waitFor({ state: 'visible' });

  // ── Where the lenses agree: a section of the same page ─────────────────
  // The cards and the companies that meet several of them are one page. The
  // list is under the cards, and a line in the heading jumps to it.
  const together = page.locator('#view-lenses #ln-together');
  await together.locator('.ln-convbar').waitFor({ state: 'visible' });
  assert.ok(await page.locator('#view-lenses .ln-card').first().isVisible(), 'the cards left the page the list is on');
  assert.equal(await page.locator('#view-convergence, #tab-convergence').count(), 0, 'the old Convergence view is still in the document');
  assert.match(await together.innerText(), /meet several lenses at once/i);
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.locator('#ln-jump').click();
  await page.waitForFunction(() => document.getElementById('ln-together').getBoundingClientRect().top < innerHeight * 0.6);
  assert.match(page.url(), /#research\/lenses\/convergence$/);
  await together.locator('.ln-chip[data-min="2"]').click();
  await together.locator('.ln-conv li').first().waitFor({ state: 'visible' });
  assert.equal(await together.locator('.ln-chip[data-min="2"]').getAttribute('aria-pressed'), 'true');
  const first = together.locator('.ln-conv li').first();
  assert.match(await first.innerText(), /GROW/);
  const badges = first.locator('.ln-badge');
  assert.equal(await badges.count(), fx.convergence['2'].stocks[0].lenses.length);
  assert.match(await viewText(page, 'view-lenses'), NOTICE);
  assert.doesNotMatch(await viewText(page, 'view-lenses'), BANNED);
  await page.screenshot({ path: path.join(output, 'convergence-desktop.png'), fullPage: true });
  // An address somebody saved while Convergence was a page of its own, and a
  // button that still asks for it by that name, both open this page at the list.
  for (const old of ['#research/convergence', '#convergence']) {
    await page.goto('http://127.0.0.1:8781/' + old, { waitUntil: 'load' });
    await page.locator('#view-lenses #ln-together .ln-convbar').waitFor({ state: 'visible' });
    await page.waitForFunction(() => document.getElementById('ln-together').getBoundingClientRect().top < innerHeight * 0.6,
                               null, { timeout: 6000 }).catch(() => assert.fail(old + ' did not open at the list'));
    assert.ok(await page.locator('#view-lenses').isVisible(), old + ' no longer opens the styles page');
  }
  await page.evaluate(() => window.AltahaNav.go('research', 'ideahub', true));
  await page.evaluate(() => window.AltahaNav.go('research', 'convergence', true));
  await page.locator('#view-lenses #ln-together .ln-convbar').waitFor({ state: 'visible' });
  assert.match(page.url(), /#research\/lenses\/convergence$/);
  await page.locator('#ln-together .ln-chip[data-min="2"]').click();
  await page.locator('#ln-together .ln-conv li .ln-badge').first().click();
  await page.locator('.ln-hero').waitFor({ state: 'visible' });

  // ── Dark theme: tokens, not a second stylesheet ────────────────────────
  await page.evaluate(() => document.documentElement.setAttribute('data-theme', 'dark'));
  await page.evaluate(() => window.AltahaNav.go('research', 'lenses', true));
  await page.waitForTimeout(1600);
  const bg = await page.locator('.ln-card').first().evaluate(n => getComputedStyle(n).backgroundColor);
  assert.notEqual(bg, 'rgb(255, 255, 255)', 'cards take the dark card colour');
  await page.screenshot({ path: path.join(output, 'index-dark.png'), fullPage: true });

  // ── The stock page carries no lenses ───────────────────────────────────
  // The card was removed from the company page. Nothing of it is left to
  // half-render, and the page does not spend a request on results it never
  // shows.
  const sp = await desk.newPage();
  sp.on('pageerror', e => errors.push(String(e && (e.stack || e.message || e))));
  const lensAsks = [];
  sp.on('request', r => { if (r.url().includes('/api/lenses')) lensAsks.push(r.url()); });
  await sp.goto('http://127.0.0.1:8781/stock.html?ticker=GROW', { waitUntil: 'load' });
  await sp.waitForTimeout(600);
  assert.equal(await sp.locator('#stk-lenses, .ln-strip, .ln-badge').count(), 0,
    'the lens card is still on the stock page');
  assert.equal(await sp.locator('script[src*="lenses.js"], link[href*="lenses.css"]').count(), 0);
  assert.deepEqual(lensAsks, [], 'the stock page still asks for lens results');

  // ── Mobile: the Me sheet carries every door, and the views fit ─────────
  const mob = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  // Member tools (gate.js) open for a signed-in reader.
  await mob.addInitScript(() => localStorage.setItem('altaha-session-v1', 'tok-test'));
  await wire(mob);
  const mp = await mob.newPage();
  mp.on('pageerror', e => errors.push(String(e && (e.stack || e.message || e))));
  await mp.goto('http://127.0.0.1:8781/', { waitUntil: 'load' });
  await mp.waitForTimeout(1200);
  await mp.locator('#sh-me').click();
  const drawer = mp.locator('#sh-drawer');
  await drawer.waitFor({ state: 'visible' });
  const dtext = await drawer.innerText();
  assert.match(dtext, /Investor styles/);
  assert.doesNotMatch(dtext, /Convergence/);
  await mp.screenshot({ path: path.join(output, 'menu-mobile.png') });
  await drawer.locator('.sh-item[data-tab="lenses"]').click();
  await mp.locator('#view-lenses .ln-card').first().waitFor({ state: 'visible' });
  const overflow = await mp.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  assert.ok(overflow <= 1, 'no horizontal page scroll on a phone: ' + overflow);
  await mp.waitForTimeout(1600);
  await mp.screenshot({ path: path.join(output, 'index-mobile.png'), fullPage: true });
  await mp.locator('.ln-card[data-lens="qglp"]').click();
  await mp.locator('.ln-table').first().waitFor({ state: 'visible' });
  const overflow2 = await mp.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  assert.ok(overflow2 <= 1, 'the rule table scrolls inside its box, not the page: ' + overflow2);
  await mp.screenshot({ path: path.join(output, 'lens-mobile.png'), fullPage: true });

  const mine = errors.filter(e => /lenses\.js|AltahaLenses|ln-/.test(e));
  assert.deepEqual(mine, [], 'lenses.js raised: ' + mine.join('\n'));
  await browser.close();
  server.close();
  console.log('lenses browser test: ok');
})().catch(e => { console.error(e); process.exit(1); });
