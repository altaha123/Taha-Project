/* The IPO desk, in a real browser.

   Most of what can go wrong on this page goes wrong quietly: a card that
   counts down to the wrong hour, a ring left undrawn because the class that
   releases it never came off, a lot stepper that prints NaN, a section that
   stays invisible with motion switched off, a risk search that loses the
   list. None of them throws. So the page is driven end to end at desktop and
   phone width against the server's real answers: both fixtures are what
   /ipo and /ipo/INTEGRIS returned at noon on 8 December 2026, a day with
   eight issues taking bids (frontend/tests/fixtures/ipo-*.json).

   The clock is pinned to that noon, so "Closes today, in 5h" is the same
   every run. Provider calls are fulfilled from fixtures; nothing here
   touches a network. */

const fs = require('node:fs'), path = require('node:path'),
      http = require('node:http'), assert = require('node:assert/strict');
const { chromium } = require('playwright');

const root = path.resolve('frontend');
const output = path.resolve('test-results/ipo');
fs.mkdirSync(output, { recursive: true });
const BOARD = JSON.parse(fs.readFileSync(path.join(root, 'tests/fixtures/ipo-board.json'), 'utf8'));
const DETAIL = JSON.parse(fs.readFileSync(path.join(root, 'tests/fixtures/ipo-detail.json'), 'utf8'));
const NOON = Date.UTC(2026, 11, 8, 6, 30);          // 12:00 in India

const server = http.createServer((req, res) => {
  const file = path.join(root, decodeURIComponent(
    req.url.split('?')[0] === '/' ? '/index.html' : req.url.split('?')[0]));
  if (!file.startsWith(root + path.sep)) { res.writeHead(403).end(); return; }
  try {
    res.setHeader('Content-Type',
      file.endsWith('.js') ? 'text/javascript; charset=utf-8'
      : file.endsWith('.css') ? 'text/css; charset=utf-8'
      : file.endsWith('.html') ? 'text/html; charset=utf-8'
      : file.endsWith('.webp') ? 'image/webp' : 'application/octet-stream');
    res.end(fs.readFileSync(file));
  } catch (_) { res.writeHead(404).end(); }
});

(async () => {
  await new Promise(resolve => server.listen(8776, '127.0.0.1', resolve));
  const browser = await chromium.launch({
    headless: true, executablePath: process.env.CHROMIUM_PATH || undefined });
  const errors = [], asked = [], posted = [];
  let detail = DETAIL, boardStatus = 200;

  async function context(width, opts = {}) {
    const ctx = await browser.newContext({ viewport: { width, height: 900 }, hasTouch: width < 600,
      reducedMotion: opts.reduced ? 'reduce' : 'no-preference' });
    await ctx.addInitScript(() => { localStorage.setItem('altaha-guide-dismissed', '1'); });
    if (opts.admin) await ctx.addInitScript(() => localStorage.setItem('altaha-admin-key', 'k-test'));
    // Noon on a bidding day, and moving from there, so the clocks tick.
    await ctx.addInitScript(t => {
      const Real = Date, start = Real.now();
      class Pinned extends Real {
        constructor(...a) { if (a.length) super(...a); else super(t + (Real.now() - start)); }
        static now() { return t + (Real.now() - start); }
      }
      window.Date = Pinned;
    }, NOON);
    await ctx.route('**/*', route => {
      const u = new URL(route.request().url());
      if (u.hostname === '127.0.0.1') return route.continue();
      if (['script', 'font', 'stylesheet'].includes(route.request().resourceType())) return route.abort();
      if (u.pathname === '/ipo') {
        asked.push('/ipo');
        if (boardStatus !== 200) return route.fulfill({ status: boardStatus, json: { detail: 'down' } });
        return route.fulfill({ json: BOARD });
      }
      if (u.pathname === '/ipo/gmp' || u.pathname === '/ipo/gmp/delete') {
        posted.push({ path: u.pathname, key: route.request().headers()['x-admin-key'], body: JSON.parse(route.request().postData() || '{}') });
        return route.fulfill({ json: { ok: true } });
      }
      if (u.pathname.startsWith('/ipo/')) {
        const sym = decodeURIComponent(u.pathname.split('/')[2]);
        asked.push('/ipo/' + sym);
        if (sym !== 'INTEGRIS') return route.fulfill({ status: 404, json: { detail: 'No such issue' } });
        return route.fulfill({ json: detail });
      }
      if (u.pathname === '/watchlist/quotes') {
        asked.push('/watchlist/quotes?' + u.searchParams.get('symbols'));
        return route.fulfill({ json: { rows: [{ symbol: 'MATANGI', ltp: 189.2 }], pending: [] } });
      }
      if (u.pathname === '/market') return route.fulfill({ json: { indices: [], status: 'closed' } });
      return route.fulfill({ json: { available: false, rows: [], symbols: [], book: [], items: [],
                                     sectors: [], rankings: [], status: 'idle' } });
    });
    return ctx;
  }

  const base = 'http://127.0.0.1:8776/';
  const ours = () => errors.filter(e => /ipo(-logic)?\.js/.test(e));
  const open = BOARD.issues.filter(i => i.stage === 'open');
  const listed = BOARD.issues.filter(i => i.stage === 'listed');
  /* Nothing with words in it may be left invisible or stuck in its pre state. */
  const hidden = page => page.evaluate(() => {
    const bad = [];
    document.querySelectorAll('#view-ipo .ipo-pre').forEach(el => bad.push('pre: ' + el.className));
    document.querySelectorAll('#view-ipo .ipo-card, #view-ipo .ipo-sec, #view-ipo .ipo-stage, #view-ipo .ipo-side li').forEach(el => {
      if (el.offsetParent === null) return;
      let o = 1;
      for (let n = el; n && n.nodeType === 1; n = n.parentElement) o *= parseFloat(getComputedStyle(n).opacity);
      if (o < 0.99) bad.push('faint: ' + el.className + ' ' + o);
    });
    return bad;
  });
  /* Walk a page top to bottom, then give every section the time the page
     itself allows: a section the reader scrolled past faster than a frame
     was drawn is released by a timer four seconds on (watch() in ipo.js).
     A fixed sleep here raced that on a slow runner. */
  const walk = async page => {
    const tall = await page.evaluate(() => document.documentElement.scrollHeight);
    for (let y = 0; y < tall; y += 600) { await page.evaluate(v => window.scrollTo(0, v), y); await page.waitForTimeout(90); }
    const until = Date.now() + 9000;
    while ((await hidden(page)).length && Date.now() < until) await page.waitForTimeout(200);
  };

  /* ── 1 · Desktop: the board ──────────────────────────────────────────── */

  let ctx = await context(1280);
  let page = await ctx.newPage();
  page.on('pageerror', e => errors.push(String(e.stack || e)));
  await page.goto(base + '#discover/ipo', { waitUntil: 'domcontentloaded' });
  await page.locator('.ipo-card[data-sym]').first().waitFor();
  assert.equal(await page.title().then(t => /IPO/.test(t)), true, 'the tab names itself in the title');
  assert.equal(await page.locator('.ipo-card[data-sym]').count(), open.length, 'opens on the issues taking bids');
  await page.waitForTimeout(1500);                    // the counts run up, then stop
  assert.deepEqual((await page.locator('.ipo-stage b').allInnerTexts()).map(Number),
    [BOARD.counts.open, BOARD.counts.upcoming, BOARD.counts.closed, BOARD.counts.listed], 'the counts end on the exact figure');
  assert.ok((await page.locator('.ipo-status').innerText()).includes('Bidding is open'), 'says bids are being taken');

  // The card: name, clock on India time, ring, grey market, evidence.
  const card = page.locator('.ipo-card[data-sym="INTEGRIS"]');
  assert.ok((await card.locator('h3').innerText()).includes('Integris Medtech'));
  assert.match(await card.locator('.ipo-clock').innerText(), /^Closes today, in 4h 5\dm$/, 'closes at 5 pm IST, five hours from noon');
  assert.equal(await card.locator('.ipo-ring b').innerText(), '1.95×', 'the ring ends on the exact figure');
  const dash = await card.locator('.ipo-ring .fg').evaluate(el => parseFloat(getComputedStyle(el).strokeDasharray));
  assert.ok(dash > 160, 'an oversubscribed issue has a full ring, drawn (' + dash + ')');
  assert.ok((await card.locator('.ipo-gmp').innerText()).includes('₹55'), 'the recorded grey-market quote');
  assert.ok((await card.locator('.ipo-ev').innerText()).includes('78'), 'the evidence score');
  assert.ok((await page.locator('.ipo-card[data-sym="SBTAPES"] .ipo-gmp').innerText()).includes('No grey-market quote'),
    'an issue nobody has quoted says so, and shows no figure');
  await page.waitForTimeout(1200);
  assert.deepEqual(await hidden(page), [], 'nothing on the board is left in its pre state');

  // Order and filters.
  const order = () => page.locator('.ipo-card[data-sym]').evaluateAll(els => els.map(e => e.dataset.sym));
  await page.selectOption('#ipo-sort', 'times');
  const byTimes = open.slice().sort((a, b) => (b.times ?? -1) - (a.times ?? -1)).map(i => i.symbol);
  assert.deepEqual(await order(), byTimes, 'most subscribed first');
  await page.locator('[data-brd="sme"]').click();
  assert.deepEqual((await order()).sort(), open.filter(i => i.board === 'sme').map(i => i.symbol).sort(), 'SME only');
  await page.locator('[data-brd="all"]').click();
  await page.fill('#ipo-q', 'gears');
  await page.waitForTimeout(300);
  assert.deepEqual(await order(), ['MILEGEARS'], 'the search finds a company by name');
  assert.equal(await page.evaluate(() => document.activeElement.id), 'ipo-q', 'typing keeps the caret in the box');
  await page.fill('#ipo-q', 'zzzz');
  await page.waitForTimeout(300);
  assert.ok((await page.locator('.ipo-none').innerText()).includes('No issue matches'));
  await page.fill('#ipo-q', '');
  await page.waitForTimeout(300);

  // Side by side.
  await page.locator('.ipo-card[data-sym="INTEGRIS"] [data-cmp]').check();
  assert.ok((await page.locator('.ipo-cmp-hint').innerText()).includes('Integris Medtech'));
  await page.locator('.ipo-card[data-sym="TMCINDIA"] [data-cmp]').check();
  assert.equal(await page.locator('.ipo-cmptable thead th').count(), 3, 'two issues side by side');
  assert.ok(!/NaN|undefined/.test(await page.locator('.ipo-cmptable').innerText()));
  await page.locator('[data-act="cmp-clear"]').click();
  assert.equal(await page.locator('.ipo-cmptable').count(), 0);

  // The other stages; what has listed is priced from the quote route.
  await page.locator('[data-stage="upcoming"]').click();
  assert.equal(await page.locator('.ipo-card[data-sym]').count(), BOARD.counts.upcoming);
  assert.match(await page.locator('.ipo-card[data-sym="INCRDFIN"] .ipo-clock').innerText(), /^Opens in 2\dh \d\dm$/);
  await page.locator('[data-stage="listed"]').click();
  assert.equal(await page.locator('.ipo-card[data-sym]').count(), listed.length);
  await page.locator('.ipo-card[data-sym="MATANGI"] .ipo-lead.move').waitFor();
  assert.ok(asked.some(a => a.startsWith('/watchlist/quotes?') && a.includes('MATANGI')), 'last prices are asked for once, for this tab');
  assert.equal(await page.locator('.ipo-card[data-sym="MATANGI"] .ipo-lead b').innerText(), '10.0%', '189.2 against an issue price of 172');
  assert.equal(await page.locator('.ipo-card[data-sym="MATANGI"] .ipo-gmp').count(), 0, 'no grey-market line once it trades');
  await page.screenshot({ path: path.join(output, 'board-listed.png') });
  await page.locator('[data-stage="open"]').click();
  await page.screenshot({ path: path.join(output, 'board.png'), fullPage: true });

  /* ── 2 · Desktop: one issue ──────────────────────────────────────────── */

  await page.locator('.ipo-card[data-sym="INTEGRIS"] h3 a').click();
  await page.locator('#ipo-s-verdict').waitFor();
  assert.equal(new URL(page.url()).hash, '#discover/ipo/INTEGRIS', 'an issue has an address of its own');
  assert.ok(await page.locator('#ipo-board').isHidden());
  assert.equal(await page.locator('.ipo-hero h2').innerText(), 'Integris Medtech');
  assert.match(await page.locator('.ipo-hero .ipo-clock').innerText(), /^Closes today, in 4h 5\dm$/);
  // Walk the page so every section arrives, then check nothing stayed hidden.
  await walk(page);
  assert.deepEqual(await hidden(page), [], 'every section arrived');
  assert.equal(await page.locator('.ipo-hero .ipo-dial-n b').innerText(), String(DETAIL.score.value), 'the dial ends on the score');
  const text = await page.locator('#ipo-detail').innerText();
  assert.ok(!/NaN|undefined|null|\[object/.test(text), 'no unformatted value reaches the page');

  // Which company it is.
  assert.ok((await page.locator('#ipo-s-company .ipo-quote').innerText()).includes('medical products'), 'in the company’s own words');
  assert.ok((await page.locator('#ipo-s-company .ipo-who').innerText()).includes('2008'));
  assert.ok((await page.locator('#ipo-s-company .ipo-split').innerText()).includes('to shareholders who are selling'));
  // Dates: five, with what is only expected marked.
  assert.equal(await page.locator('.ipo-line li').count(), 5);
  assert.ok((await page.locator('.ipo-line li.today').innerText()).includes('Bidding closes'));
  assert.ok((await page.locator('.ipo-line li').nth(4).innerText()).includes('expected'));
  // Bidding: every category, bars inside their track, the 1× line in one place.
  const cats = DETAIL.subscription.cats.filter(c => c.key !== 'total');
  assert.equal(await page.locator('.ipo-cats li').count(), cats.length);
  const bars = await page.locator('.ipo-cats li').evaluateAll(els => els.map(li => {
    const t = li.querySelector('.ipo-track').getBoundingClientRect(), f = li.querySelector('.ipo-track i').getBoundingClientRect(),
          o = li.querySelector('.one').getBoundingClientRect();
    return { fill: f.width / t.width, one: o.left, left: t.left };
  }));
  bars.forEach((b, k) => assert.ok(b.fill > 0 && b.fill <= 1.001, 'bar ' + k + ' is drawn inside its track'));
  const ones = bars.map(b => b.one);
  assert.ok(Math.max(...ones) - Math.min(...ones) < 1.5, 'the 1× line is in one place for every category: ' + ones.join(', '));
  assert.equal(await page.locator('.ipo-cols span').count(), DETAIL.demand.points.length, 'a column for each price in the band');

  // Applying: the stepper does the arithmetic and moves the category.
  const lot = DETAIL.info.lot, top = DETAIL.issue.band_high;
  const money = () => page.locator('#ipo-apply-body .ipo-facts dd').nth(1).innerText();
  assert.equal(await money(), '₹' + (lot * top).toLocaleString('en-IN'));
  assert.ok(await page.locator('[data-act="lots-"]').isDisabled(), 'cannot go below one lot');
  assert.ok((await page.locator('.ipo-odds').innerText()).includes('1 in 2'), 'retail at 1.93× is about one in two');
  await page.locator('[data-act="lots+"]').click();
  assert.equal(await page.locator('#ipo-lots').innerText(), '2');
  assert.equal(await money(), '₹' + (2 * lot * top).toLocaleString('en-IN'));
  assert.equal(await page.evaluate(() => document.activeElement.getAttribute('data-act')), 'lots+', 'the button keeps focus for a keyboard');
  await page.locator('[data-act="lots-max"]').click();
  const max = Math.floor(200000 / (lot * top));
  assert.equal(await page.locator('#ipo-lots').innerText(), String(max));
  assert.ok((await page.locator('#ipo-apply-body').innerText()).includes('Retail (up to ₹2 lakh)'));
  await page.locator('[data-act="lots+"]').click();
  assert.ok((await page.locator('#ipo-apply-body').innerText()).includes('Small HNI'), 'one lot past ₹2 lakh is counted as a different category');

  // Grey market: the quote, what it implies, and that it is unofficial.
  const gmp = await page.locator('#ipo-s-gmp').innerText();
  assert.ok(gmp.includes('₹55') && gmp.includes('₹528'), 'the quote and the listing it implies');
  assert.ok(/No exchange publishes it/.test(gmp), 'says plainly that it is unofficial');
  assert.equal(await page.locator('#ipo-gmp-form').count(), 0, 'the owner’s form is not shown to a reader');
  const d = await page.locator('.ipo-gmpchart path').getAttribute('d');
  assert.ok(d && d.startsWith('M') && !/NaN/.test(d));

  // Growth and price.
  assert.equal(await page.locator('.ipo-year').count(), DETAIL.metrics.years.length);
  assert.ok((await page.locator('.ipo-year').first().innerText()).includes('Loss'), 'the loss year is called a loss');
  assert.equal(await page.locator('.ipo-pe-track .me').count(), 1);
  const me = await page.locator('.ipo-pe-track').evaluate(t => {
    const r = t.getBoundingClientRect(), m = t.querySelector('.me').getBoundingClientRect(), g = t.querySelector('.range').getBoundingClientRect();
    return { me: (m.left + m.width / 2 - r.left) / r.width, lo: (g.left - r.left) / r.width };
  });
  assert.ok(me.me > 0.05 && me.me < me.lo, 'a P/E below every peer sits left of the peers’ range');

  // Risks: the first few, all of them, a kind, a search.
  const risks = DETAIL.rhp.risks;
  assert.equal(await page.locator('.ipo-risks li').count(), risks.top.length);
  await page.locator('[data-act="risk-all"]').click();
  assert.equal(await page.locator('.ipo-risks li').count(), risks.all.length);
  const flag = risks.flags[0];
  await page.locator('.ipo-flags [data-tag="' + flag.key + '"]').click();
  assert.equal(await page.locator('.ipo-risks li').count(), risks.all.filter(r => r.tags.includes(flag.key)).length, 'narrowed to one kind');
  assert.equal(await page.locator('.ipo-flags [data-tag="' + flag.key + '"]').getAttribute('aria-pressed'), 'true');
  await page.locator('.ipo-flags [data-tag="' + flag.key + '"]').click();
  await page.fill('#ipo-rq', 'customers');
  await page.waitForTimeout(300);
  const hits = risks.all.filter(r => r.title.toLowerCase().includes('customers')).length;
  assert.equal(await page.locator('.ipo-risks li').count(), hits, 'the search reads every risk factor');
  assert.equal(await page.evaluate(() => document.activeElement.id), 'ipo-rq');
  assert.ok(/p\. \d+/.test(await page.locator('.ipo-risks li').first().innerText()), 'each risk carries its page in the prospectus');

  // The evidence: every check on exactly one side, and no instruction.
  const sides = await page.locator('.ipo-side').evaluateAll(els => els.map(e => e.querySelectorAll('li').length));
  assert.deepEqual(sides, [DETAIL.score.good, DETAIL.score.mixed, DETAIL.score.bad]);
  const verdict = await page.locator('#ipo-s-verdict').innerText();
  assert.ok(verdict.includes('not a recommendation'), 'the disclaimer is on the page');
  assert.ok(!/\b(you should apply|subscribe|avoid|must apply)\b/i.test(text), 'the page never tells the reader what to do');
  assert.equal(await page.locator('.ipo-docs a').count(), 4, 'the prospectus and the exchange page are one click away');
  for (const a of await page.locator('.ipo-docs a').all()) {
    assert.ok((await a.getAttribute('rel')).includes('noopener'));
    assert.match(await a.getAttribute('href'), /^https:\/\/(nsearchives|www)\.nseindia\.com\//);
  }

  // The reader's own call: kept on the device, and marked on the board.
  await page.locator('[data-choice="apply"]').click();
  assert.equal(await page.locator('[data-choice="apply"]').getAttribute('aria-pressed'), 'true');
  await page.fill('#ipo-note', 'one lot, at cut-off');
  assert.ok((await page.locator('.ipo-hero .ipo-mine').innerText()).includes('applying'));
  const kept = await page.evaluate(() => JSON.parse(localStorage.getItem('altaha-ipo-decisions')));
  assert.equal(kept.INTEGRIS.choice, 'apply');
  assert.equal(kept.INTEGRIS.note, 'one lot, at cut-off');
  await page.screenshot({ path: path.join(output, 'issue.png'), fullPage: true });

  // Back is the board, with the mark on the card; forward is the issue.
  await page.goBack();
  await page.locator('.ipo-card[data-sym="INTEGRIS"]').waitFor();
  assert.ok(await page.locator('#ipo-detail').isHidden());
  assert.ok((await page.locator('.ipo-card[data-sym="INTEGRIS"] .ipo-mine').innerText()).includes('applying'));
  await page.goForward();
  await page.locator('#ipo-s-verdict').waitFor();
  assert.equal(await page.locator('#ipo-note').inputValue(), 'one lot, at cut-off', 'the note is still there');
  await page.locator('.ipo-back a').click();
  await page.locator('.ipo-card[data-sym]').first().waitFor();
  assert.equal(new URL(page.url()).hash, '#discover/ipo');

  // Leaving the tab stops the asking; the door menu lists the tool.
  const before = asked.length;
  await page.evaluate(() => { location.hash = '#discover/today'; });
  await page.waitForTimeout(800);
  assert.equal(await page.locator('#view-ipo').evaluate(el => el.style.display), 'none');
  assert.ok(asked.length - before <= 1, 'the desk goes quiet when it is left (the Market page asks once for its own card)');
  await ctx.close();

  /* ── 3 · A shared link, an unknown symbol, a server that is down ─────── */

  ctx = await context(1280);
  page = await ctx.newPage();
  page.on('pageerror', e => errors.push(String(e.stack || e)));
  await page.goto(base + '#discover/ipo/INTEGRIS', { waitUntil: 'domcontentloaded' });
  await page.locator('#ipo-s-verdict').waitFor();
  assert.equal(await page.locator('.ipo-hero h2').innerText(), 'Integris Medtech', 'a shared link opens on the issue');
  await page.goto(base + '#discover/ipo/NOSUCH', { waitUntil: 'domcontentloaded' });
  await page.reload({ waitUntil: 'domcontentloaded' });
  await page.locator('#ipo-detail .ipo-none').waitFor();
  assert.ok((await page.locator('#ipo-detail .ipo-none').innerText()).includes('NOSUCH'), 'an unknown symbol is named, not left spinning');
  boardStatus = 503;
  await page.locator('.ipo-back a').click();
  await page.locator('#ipo-board .ipo-none').waitFor();
  assert.ok((await page.locator('#ipo-board .ipo-none').innerText()).includes('Could not reach the server'));
  boardStatus = 200;
  await page.locator('[data-act="retry"]').click();
  await page.locator('.ipo-card[data-sym]').first().waitFor();
  await ctx.close();

  /* ── 4 · A prospectus still being read, and an issue nobody has quoted ── */

  detail = JSON.parse(JSON.stringify(DETAIL));
  detail.rhp = { state: 'reading' };
  detail.metrics = null; detail.valuation = {}; detail.gmp = null; detail.gmp_history = [];
  detail.checks = detail.checks.filter(c => c.source === 'NSE');
  detail.score = { value: null, band: 'thin', label: 'Too little could be read to score this issue', good: 0, mixed: 3, bad: 0, read: 3, coverage: 30, missing: ['growth'] };
  ctx = await context(1280);
  page = await ctx.newPage();
  page.on('pageerror', e => errors.push(String(e.stack || e)));
  await page.goto(base + '#discover/ipo/INTEGRIS', { waitUntil: 'domcontentloaded' });
  await page.locator('#ipo-s-verdict').waitFor();
  assert.equal(await page.locator('.ipo-hero .ipo-dial-n b').innerText(), '—', 'no score is shown as no score, not as zero');
  assert.ok((await page.locator('#ipo-s-risks').innerText()).includes('Reading the prospectus'));
  assert.ok((await page.locator('#ipo-s-numbers').innerText()).includes('Reading the prospectus'));
  assert.ok((await page.locator('#ipo-s-gmp').innerText()).includes('No grey-market quote has been recorded'));
  assert.ok(!/NaN|undefined|\[object/.test(await page.locator('#ipo-detail').innerText()));
  // The page asks again by itself, and fills in when the reading arrives.
  detail = DETAIL;
  await page.locator('#ipo-s-risks .ipo-risks').waitFor({ timeout: 15000 });
  assert.equal(await page.locator('.ipo-hero .ipo-dial-n b').innerText().then(t => /^\d+$/.test(t)), true);
  await ctx.close();

  /* ── 5 · The owner records a quote ───────────────────────────────────── */

  ctx = await context(1280, { admin: true });
  page = await ctx.newPage();
  page.on('pageerror', e => errors.push(String(e.stack || e)));
  await page.goto(base + '#discover/ipo/INTEGRIS', { waitUntil: 'domcontentloaded' });
  await page.locator('#ipo-gmp-form').waitFor();
  await page.fill('#ipo-gmp-form [name="gmp"]', '61.5');
  await page.fill('#ipo-gmp-form [name="source"]', 'Desk');
  await page.locator('#ipo-gmp-form button[type="submit"]').click();
  await page.waitForFunction(() => /Recorded/.test(document.getElementById('ipo-gmp-msg').textContent));
  assert.deepEqual(posted[0], { path: '/ipo/gmp', key: 'k-test', body: { symbol: 'INTEGRIS', gmp: 61.5, source: 'Desk', note: '' } },
    'the key goes in the header, never in the address');
  await page.locator('[data-act="gmp-del"]').first().click();
  await page.waitForTimeout(300);
  assert.equal(posted[1].path, '/ipo/gmp/delete');
  assert.equal(typeof posted[1].body.id, 'number');
  await ctx.close();

  /* ── 6 · Motion switched off: everything is simply there ─────────────── */

  ctx = await context(1280, { reduced: true });
  page = await ctx.newPage();
  page.on('pageerror', e => errors.push(String(e.stack || e)));
  await page.goto(base + '#discover/ipo', { waitUntil: 'domcontentloaded' });
  await page.locator('.ipo-card[data-sym]').first().waitFor();
  assert.deepEqual(await hidden(page), [], 'reduced motion: nothing waits to be revealed');
  assert.equal(await page.locator('.ipo-card[data-sym="INTEGRIS"] .ipo-ring b').innerText(), '1.95×', 'no count-up to wait for');
  const anim = await page.evaluate(() => [...document.querySelectorAll('#view-ipo *')].filter(el => {
    const s = getComputedStyle(el); return s.animationName !== 'none' || parseFloat(s.transitionDuration) > 0;
  }).length);
  assert.equal(anim, 0, 'reduced motion: no animation and no transition anywhere on the desk');
  await page.goto(base + '#discover/ipo/INTEGRIS', { waitUntil: 'domcontentloaded' });
  await page.reload({ waitUntil: 'domcontentloaded' });
  await page.locator('#ipo-s-verdict').waitFor();
  assert.deepEqual(await hidden(page), [], 'reduced motion: every section of an issue is visible without scrolling to it');
  const ring = await page.locator('#ipo-s-demand .ipo-ring .fg').evaluate(el => parseFloat(getComputedStyle(el).strokeDasharray));
  assert.ok(ring > 160, 'reduced motion: the ring is drawn, not waiting');
  await ctx.close();

  /* ── 7 · A phone ─────────────────────────────────────────────────────── */

  ctx = await context(390);
  page = await ctx.newPage();
  page.on('pageerror', e => errors.push(String(e.stack || e)));
  await page.goto(base + '#discover/ipo', { waitUntil: 'domcontentloaded' });
  await page.locator('.ipo-card[data-sym]').first().waitFor();
  await page.waitForTimeout(1200);
  let spill = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  assert.ok(spill <= 1, 'the board fits a phone (' + spill + 'px over)');
  await page.screenshot({ path: path.join(output, 'board-phone.png') });
  await page.locator('.ipo-card[data-sym="INTEGRIS"] .ipo-go').tap();
  await page.locator('#ipo-s-verdict').waitFor();
  await walk(page);
  spill = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  assert.ok(spill <= 1, 'an issue fits a phone (' + spill + 'px over)');
  const wide = await page.evaluate(() => [...document.querySelectorAll('#view-ipo .ipo-sec, #view-ipo .ipo-sec *')]
    .filter(el => el.getBoundingClientRect().right > innerWidth + 1 && !el.closest('.ipo-scroll, .ipo-jumps')).map(el => el.className).slice(0, 5));
  assert.deepEqual(wide, [], 'nothing in a section runs past the edge');
  assert.deepEqual(await hidden(page), []);
  const tap = await page.locator('[data-act="lots+"]').boundingBox();
  assert.ok(tap.width >= 40 && tap.height >= 40, 'the stepper is big enough for a thumb');
  await page.screenshot({ path: path.join(output, 'issue-phone.png'), fullPage: true });
  await ctx.close();

  assert.deepEqual(ours(), [], 'no script error from the desk');
  assert.deepEqual(errors, [], 'no script error on the page');
  await browser.close();
  server.close();
  console.log('ipo-browser: the board, an issue, the owner’s form, motion off and a phone all hold');
})().catch(err => { console.error(err); process.exit(1); });
