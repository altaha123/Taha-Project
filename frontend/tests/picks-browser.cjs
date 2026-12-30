/* The pick lists on the Ideas home page, in a real browser.

   The lists used to have a page of their own (Stock picks, with the
   universe-scan card above it). It was removed in December 2026: the home
   page (ideas-desk.js) shows every list, and "See all" opens the whole list
   in place. What this pins, none of which throws when it breaks:

     · Ideas opens on the Fundamentals door, its four lists as equal tiles, and the first
       list's top five picks on the first screen. The Technicals & Charts
       door holds the six setup lists and no Morning Watchlist, "technical" shown as Trend Pullbacks
     · a tile switches the list; "See all" shows every pick of it in the
       server's order, on the same page, and folds back to five
     · every address the removed page had (#research/ideas/long, #ideas/week,
       #ideas/position…) opens that list, or the one that replaced it, on the
       home page; a name that is no list opens the page as it always opens
     · a list rebuilt since the study last ran says its record is being
       measured and prints none; once measured, the study's own figures; a
       scan ranked the old way or with an earlier recipe says so
     · an unreachable API says so and offers a retry
     · between results seasons the results list says when it fills in
     · on a 390px phone the doors are one row of three, every tile fits, a
       pick is on the first screen and nothing scrolls sideways
     · the words describe, never advise: no buy, sell, should or recommend

   /ideas is fulfilled from fixtures/picks.json: the real engine's answer
   (leaders.rank, ideas.select) on the study's price panel and the companies'
   filings as they stood that day (backend/tests/make_picks_fixture.py),
   trimmed to the fields the page reads. */

const fs = require('node:fs'), path = require('node:path'),
      http = require('node:http'), assert = require('node:assert/strict');
const { chromium } = require('playwright');

const root = path.resolve('frontend');
const output = path.resolve('test-results/picks');
fs.mkdirSync(output, { recursive: true });
const FIX = JSON.parse(fs.readFileSync(path.join(root, 'tests/fixtures/picks.json'), 'utf8'));
/* A live catalyst on the first breakout pick, as ideas.catalysts() writes one.
   The fixture is made from the price panel, which has no orders or calls. */
const CATALYST = 'Order worth ₹420 crore, 6.1% of its market value, disclosed 2026-11-20';
FIX.breakout.rows[0].catalysts = { lines: [CATALYST], score: 2.2 };
/* The live-only facts (pledges, the industry's Money Flow quadrant) have no
   history, so the fixture has none; one pick carries them here. */
Object.assign(FIX.long.rows[0].leader.fundamentals, { pledge_pct: 0, sector_mf_quadrant: 'Leading' });
/* How the list's own calls have done (main.py, _live_record). */
const LIVE = { calls: 12, closed: 8, closed_up: 5, closed_avg_pct: 2.4, open: 4, open_up: 3, since: '2026-11-09' };
/* A record in the study's shape, for a list once the study has measured it. */
const STUDIED = {
  list_dates: 410, picks: 6150, up_pct: 56.2, avg_pct: 2.31, median_pct: 1.4, index_avg_pct: 1.05, worst_5pct: -14.8,
  avg_after_costs_pct: 1.82, from: '2018-06-01',
  by_half: { '2018-21': { up_pct: 55.1, avg_pct: 2.2, index_avg_pct: 1.2 }, '2022-26': { up_pct: 57.3, avg_pct: 2.4, index_avg_pct: 0.9 } }
};
const TARGET = { target_pct: 12, sold: { up_pct: 58.4, avg_pct: 1.92 }, held: { up_pct: 56.2, avg_pct: 2.31 } };
const HOLD = ['month', 'results', 'long'];
const HOLD_LABELS = ['Swing / This month', 'After results', 'Long term'];
const SETUP_LABELS = ['Breakouts', 'Trend pullbacks', 'Swing dips', 'Money flow', 'Emerging'];
const SETUPS = ['breakout', 'technical', 'quick', 'flow', 'emerging'];
/* The same lists as the desk's cards name them. */
const DESK_HOLD = ['Swing / This Month', 'After Results', 'Long Term', 'Business Transformation'];
const DESK_SETUPS = ['Alpha 20 · Demat Recoil', 'Breakouts', 'Trend Pullbacks', 'Swing Dips', 'Money Flow', 'Emerging', 'Beta proprietary technique'];
const CHIPS = ['~ 1 month', '~ 1 month', '~ 1 year', 'Volume breakout'];
/* Advice words the new copy never uses. */
const ADVICE = /\b(buy|sell|should|recommend)/i;
const PORT = 8793;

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

/* mode: 'picks' (the lists, as the fixture has them), 'measuring' (the three
   lists before the study has measured them), 'studied' (the three lists once
   it has), 'legacy' (a scan from before the lists), 'oldrecipe' (the lists,
   ranked before a recipe changed), 'down' (the API does not answer),
   'offseason' (nobody has reported lately), 'weak' (the index is under its
   200-day average). */
async function open(browser, size, mode) {
  const context = await browser.newContext({ viewport: size, hasTouch: size.width < 600 });
  // about:blank, between two loads, has no storage of its own.
  await context.addInitScript(() => { try { localStorage.setItem('altaha-guide-dismissed', '1'); } catch (e) {} });
  const state = { mode, asked: [], quotes: [], errors: [] };
  await context.route('**/*', route => {
    const u = new URL(route.request().url());
    if (u.hostname === '127.0.0.1') return route.continue();
    if (['script', 'font', 'stylesheet', 'image'].includes(route.request().resourceType())) return route.abort();
    const cors = { 'access-control-allow-origin': '*' };
    if (u.pathname === '/chart' && mode === 'signals') {
      const candles = Array.from({length:80}, (_,i) => {
        const c = 100 + Math.sin(i/4)*3 + i/4;
        return [Date.UTC(2026,0,1+i)/1000,c-.4,c+1,c-1,c,200000+i*500];
      });
      return route.fulfill({ json: {candles}, headers: cors });
    }
    if (u.pathname === '/options/expiries') return route.fulfill({ headers: cors,
      json: { ticker: u.searchParams.get('ticker'), expiries: ['2026-12-29'] } });
    if (u.pathname === '/options/chain') return route.fulfill({ headers: cors,
      json: { ticker: u.searchParams.get('ticker'), expiry: u.searchParams.get('expiry'), pcr_oi: 1.12 } });
    if (u.pathname === '/ideas/alpha20') return route.fulfill({ json: { status: 'unavailable' } });
    if (u.pathname === '/ideas/beta') {
      if (state.mode === 'down') return route.abort();
      if (u.searchParams.has('confirm')) return route.fulfill({ headers: cors, json: {
        session: '2026-12-21', confirmation: { symbol: u.searchParams.get('confirm'), opening: 130,
          target: 143, close: 135, above_high: true, at: '09:25', volume_x: 3 } } });
      return route.fulfill({ headers: cors, json: {
        status: 'ready', asof: '2026-12-18', session: '2026-12-21', opened: size.width >= 600, eligible: 300,
        market_pct: 1.23, decline: false, breadth_pct: 60, best_score_pct: state.mode === 'offseason' ? 19 : 32,
        proof: { version: 2, start: '2024-01-01', through: '2026-12-18', signals: 100, target: 23, unknown: 1,
          dates: 35, sessions: 726, stop: 50, time: 26, first_pct: 23, touch_pct: 31, finish_pct: 11,
          matched_pct: 6.5, net_pct: -.3, median_pct: -5.49, gap_stops: 2, ambiguous: 3,
          loss_pct: 55, cost_pct: .49, worst_five_mean_pct: -10.1, matched_prior: { target: 17, first_pct: 17 },
          matched_atr: { target: 21, first_pct: 21 }, decline: { threshold: -3, dates: 4, target: 3, signals: 12 } },
        rows: state.mode === 'offseason' ? [] : [
          { symbol: 'A&B', name: 'A & B <Text>', close: 125.50, change_pct: -2, volume_x: 3, prior_high: 131,
            target_first_pct: 32, relative_pct: 2.2, asymmetry: 1.32, range_ratio: .9,
            context: { delivery_pct: 44, events: [{ kind: 'filing', at: '2026-12-17', text: '<b>New filing</b>' }] },
            week_pct: 7, atr_pct: 4.21, turnover_cr: 23.2 }]
      } });
    }
    if (u.pathname === '/ideas/transformation') {
      const row = { name: 'Example Industries Limited', symbol: '512065', reason: 'Capacity addition',
        filed: '2026-12-01', source: 'https://nsearchives.nseindia.in/corporate/filing.pdf' };
      return route.fulfill({ headers: cors, json: { asof: '2026-12-14', recent_sessions: 5,
        rows: state.mode === 'offseason' ? [] : [{ ...row, confirmed: '2026-12-11', volume_x: 2.34, close: 1001.25, prior_high: 1001.20 }],
        watch: [{ ...row, symbol: 'WATCH', name: 'Another Company', remaining: 4 }] } });
    }
    if (u.pathname === '/ideas') {
      const h = u.searchParams.get('horizon');
      state.asked.push(h);
      const fix = FIX[h] || FIX.month;
      if (mode === 'signals' && SETUPS.includes(h)) {
        const rows = ['confirmed','near_trigger','extended','developing','invalidated'].map((status, i) => ({
          symbol: 'CHART'+i, price: 120, tape_engine: true, list: h, pattern: 'Test setup',
          why: ['Signal details'], matches: [h,'flow'], primary_setup: i ? 'flow' : h,
          signals: { support: 114, rsi14: 55, resistance: 125, listing_open: 97 },
          timing: { state: status, trigger: i ? 122 : 119, invalidation: 113 },
          delivery: {qty: 85000, mult: 1.6, pct: 43, history: {'2026-03-21':85000}},
          plan: {style:'hold', entry:120, stop:113, aim:134}
        }));
        const historical = {start:'2025-09-25',end:'2025-11-14',scans:34,closed:12,win_pct:50,
          avg_win:2,avg_loss:-3,avg_net:-0.5,unresolved:1,cost_pct:0.49,max_drawdown_pct:-8};
        return route.fulfill({json:{...fix,engine:'tape',rows,count:rows.length,historical},headers:cors});
      }
      if (state.mode === 'names' && h === 'emerging') {
        const base = FIX.month.rows[0];
        const rows = [
          { ...base, symbol: '512065', name: 'Example Industrial Equipment & Engineering Limited' },
          { ...base, symbol: '599999', name: '599999.BO' },
          { ...base, symbol: 'SGRL', name: 'SGRL' },
          { ...base, symbol: '3MINDIA', name: '3M India Limited' }
        ];
        return route.fulfill({ json: { ...fix, rows, count: rows.length }, headers: cors });
      }
      if (state.mode === 'down') return route.abort();
      if (state.mode === 'legacy') return route.fulfill({ json: FIX.legacy, headers: cors });
      if (state.mode === 'oldrecipe') {
        return route.fulfill({ json: { ...fix, tested: null, target_test: null, recipe_current: false },
                               headers: cors });
      }
      if (state.mode === 'offseason' && h === 'results') {
        return route.fulfill({ json: FIX.results_empty, headers: cors });
      }
      if (state.mode === 'weak') {
        return route.fulfill({ json: { ...fix, regime: { ok: false, label: 'Index below its 50-day average — trend setups fail more often here.' },
          market_test: { state: 'below_200d', text: 'The index is under its 200-day average. In the test, picks made on days like this averaged +9.2% (64 in 100 rose), against +4.4% on the other days. The list is not held back in either.' } },
                               headers: cors });
      }
      if (state.mode === 'measuring' && HOLD.includes(h)) {
        return route.fulfill({ json: { ...fix, study_current: false, tested: null, target_test: null, market_test: null,
                                       live: h === 'month' ? LIVE : null }, headers: cors });
      }
      if (state.mode === 'studied' && HOLD.includes(h)) {
        return route.fulfill({ json: { ...fix, study_current: true, tested: STUDIED, target_test: TARGET,
                                       live: h === 'month' ? LIVE : null }, headers: cors });
      }
      // The month list's calls so far, as the server tallies them: made by
      // the list it replaced while the new one is being measured.
      return route.fulfill({ json: h === 'month' ? { ...fix, live: LIVE } : fix, headers: cors });
    }
    if (u.pathname === '/watchlist/quotes') { state.quotes.push(u.searchParams.get('symbols') || ''); return route.fulfill({ json: { rows: [] }, headers: cors }); }
    if (u.pathname === '/scan/status') {
      return route.fulfill({ json: { status: 'done', done: 100, total: 100, scored: 200 }, headers: cors });
    }
    return route.fulfill({ json: {}, headers: cors });
  });
  const page = await context.newPage();
  page.on('pageerror', e => state.errors.push(String(e.stack || e)));
  return { context, page, state };
}

const url = hash => `http://127.0.0.1:${PORT}/index.html${hash}`;
const rupees = s => Number(String(s).replace(/[^0-9.]/g, ''));
const pct = v => Math.round(Number(v)) + '%';
const boxes = (loc) => loc.evaluateAll(ns => ns.map(n => {
  const b = n.getBoundingClientRect(); return { left: b.left, right: b.right, top: b.top, w: b.width, h: b.height };
}));

/* The top five of a list on the desk: the server's order, its price, its
   target and exit, and its first fact. */
async function checkRows(desk, key) {
  const fix = FIX[key];
  const shown = v => (Math.round(v * 100) / 100 >= 1000 ? Math.round(v) : v);
  const n = Math.min(5, fix.rows.length);
  const rows = desk.locator('.idk-row');
  assert.equal(await rows.count(), n, `${key}: the desk shows the top five`);
  for (let i = 0; i < n; i++) {
    const row = rows.nth(i), r = fix.rows[i];
    assert.equal(await row.getAttribute('data-t'), r.symbol, `${key}: the desk reordered the list`);
    assert.equal(rupees(await row.locator('.idk-row-px b').innerText()), shown(r.price), `${r.symbol} shows the wrong price`);
    const why = r.why.filter(w => !(r.pattern && w === r.pattern))[0];
    if (why) assert.equal((await row.locator('.idk-thesis').innerText()).trim(), why, `${r.symbol}: the thesis is not the server's`);
    if (r.plan && r.plan.style === 'hold') {
      if (r.plan.aim != null) assert.equal(rupees((await row.locator('.idk-badge.is-aim').innerText()).split('+')[0]), shown(r.plan.aim), `${r.symbol} shows the wrong target`);
      assert.equal(rupees((await row.locator('.idk-badge.is-exit').innerText()).split('−')[0]), shown(r.plan.stop), `${r.symbol} shows the wrong exit price`);
    }
    assert.doesNotMatch(await row.innerText(), ADVICE, `${r.symbol}: the row gives advice`);
  }
}
/* The one-line record on a strategy card. */
const proof = (desk, key) => desk.locator(`.idk-strat[data-list="${key}"] .idk-proof`).innerText();
async function checkExample(page, label) {
  const art = page.locator('.idk-example > svg');
  const box = await art.boundingBox();
  assert.ok(box.width >= 240 && box.height >= 100, 'the strategy illustration disappeared or became too small');
  assert.equal(await art.locator('text').textContent(), label);
  assert.equal(await art.locator('.idk-volume').count(), 21);
  await page.emulateMedia({reducedMotion: 'no-preference'});
  await page.locator('[data-replay]').click({timeout:3000});
  assert.ok(await art.evaluate(n => n.getAnimations({subtree:true}).some(a => a.playState === 'running')));
  await page.emulateMedia({reducedMotion: 'reduce'});
  assert.equal(await art.evaluate(n => n.getAnimations({subtree:true}).length), 0);
  assert.ok(await art.isVisible());
  assert.equal(await page.locator('[data-replay]').isVisible(), false);
  const highlighted = await page.locator('.idk-door').evaluateAll(tabs => tabs
    .filter(n => getComputedStyle(n, '::after').opacity !== '0').map(n => n.getAttribute('aria-selected')));
  assert.deepEqual(highlighted, ['true'], 'only the active tab should be underlined with reduced motion');
}

const pressed = desk => desk.locator('.idk-strat[aria-pressed="true"]').getAttribute('data-list');

(async () => {
  await new Promise(resolve => server.listen(PORT, '127.0.0.1', resolve));
  const browser = await chromium.launch({
    headless: true, executablePath: process.env.CHROMIUM_PATH || undefined });

  /* ── 1 · Ideas answers its own question, on the first screen ─────────── */

  let { context, page, state } = await open(browser, { width: 1280, height: 900 }, 'picks');
  await page.goto(url('#research'));
  const panel = page.locator('#view-ideahub .idk');
  await panel.locator('.idk-row').first().waitFor({ state: 'visible' });

  assert.deepEqual((await panel.locator('.idk-door .idk-long').allInnerTexts()).map(t => t.trim()),
                   ['Fundamentals', 'Technicals & Charts', 'Swing & Radar'], 'the three doors changed');
  assert.equal(await panel.locator('#idk-tab-fundamentals').getAttribute('aria-selected'), 'true', 'a visit opens on Fundamentals');
  const holdRow = panel.locator('.idk-strat');
  assert.deepEqual(await holdRow.evaluateAll(ns => ns.map(n => n.dataset.list)), [...HOLD, 'transformation']);
  assert.deepEqual((await holdRow.locator('.idk-strat-name').allInnerTexts()).map(t => t.trim()), DESK_HOLD);
  assert.deepEqual((await holdRow.locator('.idk-hold').allInnerTexts()).map(t => t.trim()), CHIPS);
  const cards = await boxes(holdRow);
  const feature = await panel.locator('.idk-feature').boundingBox();
  cards.forEach((card, i) => {
    assert.ok(card.left === cards[0].left && card.right < feature.x);
    if (i) assert.ok(card.top >= cards[i-1].top + cards[i-1].h - 1);
  });
  assert.equal(await pressed(panel), 'month', 'a first visit should open on Swing / This month');

  // Picks on the first screen.
  const firstPick = await panel.locator('.idk-row').first().boundingBox();
  assert.ok(firstPick.y < 650, `the first pick is ${Math.round(firstPick.y)}px down: not on the first screen`);

  // Where each list's record stands, in one line.
  for (const key of HOLD) {
    const f = FIX[key], line = await proof(panel, key);
    if (f.study_current === false || !f.tested) assert.match(line, /being measured/, `${key}: no record, and no line saying why`);
    else assert.equal(line.trim(), Math.round(f.tested.up_pct) + '/100 up · ' + (f.tested.avg_pct >= 0 ? '+' : '\u2212') +
                      Math.abs(f.tested.avg_pct).toFixed(1) + '% avg', `${key}: the record is not the study’s`);
  }
  await checkRows(panel, 'month');
  // "See all" can be read: it is a link in cognac, not ink on ink.
  const seeAll = await panel.locator('.idk-seeall').evaluate(n => { const c = getComputedStyle(n); return [c.color, c.backgroundColor]; });
  assert.notEqual(seeAll[0], seeAll[1], 'the "See all" button is the same colour as its own text');
  const doorText = await panel.innerText();
  assert.doesNotMatch(doorText, /\bWAIT\b|R:R|Stop loss|BUY RANGE/i, 'the old trade plan is back on the door');
  assert.doesNotMatch(doorText, /This week|Momentum/, 'a replaced list is still named on the door');
  // Its doors and its lists describe; the one line that says "not
  // recommendations" is the disclaimer under them.
  assert.doesNotMatch(await panel.locator('#idk-doors, #idk-panel').evaluateAll(ns => ns.map(n => n.innerText).join(' ')), ADVICE,
                      'the desk gives advice');
  await page.screenshot({ path: path.join(output, 'door-desktop.png') });

  await panel.locator('[data-list="transformation"]').click();
  await checkExample(page, '20-day high');
  const combined = panel.locator('#idk-picks');
  await combined.locator('.idk-change-watch').waitFor();
  assert.match(page.url(), /#ideas\/fundamentals\/transformation$/);
  assert.match(await combined.innerText(), /Example Industries Limited/);
  assert.doesNotMatch(await combined.innerText(), /512065|Another Company/);
  assert.match(await combined.innerText(), /2\.34× volume/);
  assert.match(await combined.innerText(), /1,001\.25.*1,001\.20/);
  assert.equal(await combined.locator('a[target="_blank"]').first().getAttribute('href'), 'https://nsearchives.nseindia.in/corporate/filing.pdf');
  await combined.locator('summary').click();
  assert.match(await combined.innerText(), /4 sessions left/);
  await panel.locator('[data-list="month"]').click();

  // The second door: the six setup lists, each with its sketch. None is
  // called "Technicals" inside a door called Technicals & Charts.
  await panel.locator('#idk-tab-technicals').click();
  await panel.locator('.idk-strat[data-list="breakout"]').waitFor();
  // Exactly these seven, Alpha 20 first and open: the Morning Watchlist is gone from the desk,
  // its tile, its button in the header and its link under Breakouts alike.
  assert.deepEqual(await panel.locator('.idk-strat').evaluateAll(ns => ns.map(n => n.dataset.list)), ['alpha20', ...SETUPS, 'beta']);
  assert.deepEqual((await panel.locator('.idk-strat-name').allInnerTexts()).map(t => t.trim()), DESK_SETUPS);
  assert.equal(await panel.locator('.idk-strat svg.idk-sketch').count(), 7, 'a setup lost its sketch');
  assert.match(page.url(), /#ideas\/technicals$/);
  assert.equal(await pressed(panel), 'alpha20');
  // With no NSE history to read, it says so and names no share.
  await panel.getByText(/full-delivery history is unavailable/).waitFor();
  assert.equal(await panel.locator('.idk-row').count(), 0);
  await panel.locator('.idk-strat[data-list="breakout"]').click();
  await checkExample(page, 'Resistance');
  assert.equal(await page.locator('[data-mw-orb], [data-jump-mw]').count(), 0, 'a Morning Watchlist control is left');
  assert.doesNotMatch(await panel.innerText(), /Morning Watchlist/);
  await panel.locator('[data-list="beta"]').click();
  await panel.locator('.idk-beta-row').waitFor();
  assert.match(page.url(), /#ideas\/technicals\/beta$/);
  assert.match(await panel.locator('.idk-beta-row').innerText(), /A & B <Text>/);
  assert.match(await panel.locator('.idk-beta-row a').getAttribute('href'), /A%26B/);
  assert.match(await panel.locator('.idk-beta-chart').innerText(), /23.0%/);
  await panel.locator('.idk-beta-detail summary').click();
  assert.match(await panel.locator('.idk-beta-detail').innerText(), /<b>New filing<\/b>/);
  await panel.locator('[data-beta-check="bar"]').click();
  await panel.getByText(/Breakout confirmed at 3×/).waitFor();
  assert.match(await panel.locator('.idk-beta-detail').innerText(), /₹143.00/);
  await panel.locator('[data-beta-check="oi"]').click();
  await panel.getByText(/open interest 1.12/).waitFor();
  await panel.locator('.idk-beta-study summary').click();
  assert.match(await panel.locator('.idk-beta-study').innerText(), /23 of 100/);
  await panel.locator('[data-beta-decline]').click();
  assert.equal(await panel.locator('.idk-beta-row').count(), 0);
  assert.match(await panel.locator('#idk-picks').innerText(), /No broad decline/);
  await panel.locator('[data-beta-decline]').click();
  assert.equal(await panel.locator('.idk-beta-row').count(), 1);
  assert.ok(!state.asked.includes('beta'));
  await panel.locator('[data-list="breakout"]').click();
  await panel.locator('#idk-tab-fundamentals').click();
  await panel.locator('.idk-strat[data-list="month"]').waitFor();

  /* ── 2 · A tile switches the list ──────────────────────────────────────── */

  await panel.locator('.idk-strat[data-list="results"]').click();
  await panel.locator(`.idk-row[data-t="${FIX.results.rows[0].symbol}"]`).waitFor();
  await checkRows(panel, 'results');
  assert.match(page.url(), /#ideas\/fundamentals\/results$/);

  await panel.locator('.idk-strat[data-list="long"]').click();
  await panel.locator(`.idk-row[data-t="${FIX.long.rows[0].symbol}"]`).waitFor();
  await checkRows(panel, 'long');
  assert.ok(state.asked.includes('long'));


  /* ── 3 · "See all" opens the whole list, in place ─────────────────────── */

  const all = FIX.long.rows.length;
  assert.ok(all > 5, 'the fixture has a long list to open');
  const see = panel.locator('.idk-seeall[data-see="long"]');
  assert.match(await see.innerText(), new RegExp('See all ' + all + ' picks'));
  assert.equal(await see.getAttribute('aria-expanded'), 'false');
  await see.click();
  await page.waitForFunction(n => document.querySelectorAll('#view-ideahub .idk-row').length === n, all);
  assert.deepEqual(await panel.locator('.idk-row').evaluateAll(ns => ns.map(n => n.dataset.t)), FIX.long.rows.map(r => r.symbol),
                   'the whole list is not in the server’s order');
  assert.equal(await page.locator('#view-ideahub').isVisible(), true, '"See all" left the home page');
  assert.match(page.url(), /#ideas\/fundamentals\/long$/, '"See all" changed the address');
  assert.equal(await panel.locator('.idk-seeall[data-see="long"]').getAttribute('aria-expanded'), 'true');
  assert.match(await panel.locator('.idk-seeall[data-see="long"]').innerText(), /Show the top 5/);
  // The day's price is asked for the picks now on show, not only the first five.
  assert.ok(state.quotes.some(q => q.includes(FIX.long.rows[all - 1].symbol)), 'no live price asked for the picks "See all" revealed');
  await panel.locator('.idk-seeall[data-see="long"]').click();
  await page.waitForFunction(() => document.querySelectorAll('#view-ideahub .idk-row').length === 5);
  // A list of five or fewer has nothing more to open, and says so.
  await panel.locator('#idk-tab-technicals').click();
  await panel.locator(`.idk-row[data-t="${FIX.breakout.rows[0].symbol}"]`).waitFor();
  assert.equal(FIX.breakout.rows.length <= 5, true, 'the fixture’s breakout list is short');
  assert.equal(await panel.locator('.idk-seeall[data-see]').count(), 0, 'a short list offers "See all"');
  assert.match(await panel.locator('.idk-picks-f').innerText(), new RegExp('All ' + FIX.breakout.rows.length + ' picks'));
  // The removed page is not on this one, under any of its old names.
  assert.equal(await page.locator('#view-ideas, #idearows, #scan-universe, #genbtn2').count(), 0, 'the Stock picks page is back');
  assert.equal(await page.locator('#view-ideahub [data-goto="research/ideas"]').count(), 0, 'a link on the home page still asks for the Stock picks page');
  assert.deepEqual(state.errors, [], 'the page threw');
  await context.close();

  /* ── 3b · The removed page's addresses open the list here ─────────────── */

  ({ context, page, state } = await open(browser, { width: 1280, height: 900 }, 'picks'));
  // A choice the old page remembered on this browser is not followed: the
  // home page opens the same way for everybody.
  await context.addInitScript(() => { try { localStorage.setItem('altaha-pick-list', 'long'); } catch (e) {} });
  for (const [hash, door, list, address] of [
    ['#research/ideas', 'fundamentals', 'month', '#ideas/fundamentals'],
    ['#ideas/week', 'fundamentals', 'month', '#ideas/fundamentals'],
    ['#research/ideas/momentum', 'fundamentals', 'long', '#ideas/fundamentals/long'],
    ['#ideas/position', 'fundamentals', 'long', '#ideas/fundamentals/long'],
    ['#ideas/results', 'fundamentals', 'results', '#ideas/fundamentals/results'],
    ['#research/ideas/technical', 'technicals', 'technical', '#ideas/technicals/technical'],
    ['#ideas/flow', 'technicals', 'flow', '#ideas/technicals/flow'],
    ['#research/ideas/nonsense', 'fundamentals', 'month', '#ideas/fundamentals']]) {
    await page.goto('about:blank');
    await page.goto(url(hash));
    await page.locator(`#view-ideahub .idk-row[data-t="${FIX[list].rows[0].symbol}"]`).waitFor();
    const st = await page.evaluate(() => window.AltahaIdeasDesk.state());
    assert.equal(st.pillar, door, `${hash} did not open the ${door} door`);
    assert.equal(st.chosen[door], list, `${hash} did not open ${list}`);
    assert.equal(await page.evaluate(() => location.hash), address, `${hash} left the address as it was`);
    assert.equal(await page.locator('#view-ideahub').isVisible(), true);
  }
  assert.ok(!state.asked.some(h => ['week', 'momentum', 'position', 'nonsense'].includes(h)), 'the page asked the server for an old name');
  // Once the address names a list, a reload opens what was on screen.
  await page.goto(url('#ideas/technicals/quick'));
  await page.reload();
  await page.locator(`#view-ideahub .idk-row[data-t="${FIX.quick.rows[0].symbol}"]`).waitFor();
  assert.equal(await pressed(page.locator('#view-ideahub')), 'quick');
  assert.deepEqual(state.errors, [], 'the page threw on an old address');
  await context.close();

  /* ── 3d · Once the study has measured the new lists ───────────────────── */

  ({ context, page, state } = await open(browser, { width: 1280, height: 900 }, 'studied'));
  await page.goto(url('#research'));
  await page.locator('#view-ideahub .idk-row').first().waitFor();
  for (const key of HOLD) {
    await page.locator(`#view-ideahub .idk-strat[data-list="${key}"] .idk-proof b`).first().waitFor();
    assert.equal((await proof(page.locator('#view-ideahub'), key)).trim(),
                 Math.round(STUDIED.up_pct) + '/100 up · +' + STUDIED.avg_pct.toFixed(1) + '% avg', `${key}: the record is not the study’s`);
  }
  assert.deepEqual(state.errors, [], 'the page threw on a measured list');
  await context.close();

  /* ── 3e · Before the study has measured them ──────────────────────────── */
  // The record in the study file is the replaced list's: none is printed,
  // nor the calls the replaced list made. One plain line says the record is
  // being measured. A setup list was measured on its own recipe: its record stands.

  ({ context, page, state } = await open(browser, { width: 1280, height: 900 }, 'measuring'));
  await page.goto(url('#research'));
  await page.locator('#view-ideahub .idk-row').first().waitFor();
  for (const key of HOLD) {
    await page.locator(`#view-ideahub .idk-strat[data-list="${key}"] .idk-proof`).filter({ hasText: /measured/ }).waitFor();
    assert.equal(await page.locator(`#view-ideahub .idk-strat[data-list="${key}"] .idk-proof b`).count(), 0,
                 `${key}: the replaced list’s record is printed beside the new one`);
  }
  assert.doesNotMatch(await page.locator('#view-ideahub .idk').innerText(), /closed calls rose/, 'the replaced list’s calls are printed beside the new one');
  await page.locator('#view-ideahub #idk-tab-technicals').click();
  await page.locator('#view-ideahub .idk-strat[data-list="technical"] .idk-proof b').first().waitFor();
  assert.deepEqual(state.errors, [], 'the page threw on a list being measured');
  await context.close();

  /* ── 4 · A scan from before the lists still draws ─────────────────────── */

  ({ context, page, state } = await open(browser, { width: 1280, height: 900 }, 'legacy'));
  await page.goto(url('#research'));
  await page.locator('#view-ideahub .idk-row').first().waitFor();
  await page.locator('#view-ideahub .idk-strat[data-list="month"] .idk-proof').filter({ hasText: /old way/ }).waitFor();
  assert.equal(await page.locator('#view-ideahub .idk-proof b').count(), 0, 'an untested list is showing a tested record');
  assert.equal(await page.locator('#view-ideahub .idk-row').count(), Math.min(5, FIX.legacy.rows.length));
  assert.deepEqual(state.errors, [], 'the page threw on an old scan');
  await context.close();

  /* ── 4b · A scan ranked with an earlier recipe shows no record ────────── */
  // After a deploy that changes a recipe, the scan on disk keeps its old ranks
  // until the next one. The server sends no record; the page says why, once.

  ({ context, page, state } = await open(browser, { width: 1280, height: 900 }, 'oldrecipe'));
  await page.goto(url('#research'));
  await page.locator('#view-ideahub .idk-row').first().waitFor();
  await page.locator('#view-ideahub .idk-strat[data-list="month"] .idk-proof').filter({ hasText: /previous recipe/ }).waitFor();
  assert.equal(await page.locator('#view-ideahub .idk-proof b').count(), 0, 'a record was printed beside an older recipe');
  assert.doesNotMatch(await page.locator('#view-ideahub .idk').innerText(), /being measured/, 'two lines say why there is no record');
  assert.deepEqual(state.errors, [], 'the page threw on an older recipe');
  await context.close();

  /* ── 4c · Between results seasons the results list says when it fills in ── */

  ({ context, page, state } = await open(browser, { width: 1280, height: 900 }, 'offseason'));
  const between = FIX.results_empty.empty_text;
  assert.match(between, /Companies report again from about \d+ \w+|reporting now/, 'the fixture does not name the next season');
  await page.goto(url('#ideas/results'));
  await page.locator('#view-ideahub .idk-picks .idk-quiet').waitFor();
  assert.equal(await page.locator('#view-ideahub .idk-row').count(), 0);
  assert.ok((await page.locator('#view-ideahub .idk-picks').innerText()).includes(between), 'the desk does not say when the list fills in');
  assert.match(await page.locator('#view-ideahub .idk-strat[data-list="results"] .idk-count').innerText(), /^0 picks$/);
  await page.screenshot({ path: path.join(output, 'results-between-seasons.png') });
  await page.goto(url('#ideas/fundamentals/transformation'));
  await page.reload();
  await page.locator('#idk-picks .idk-quiet').filter({ hasText: 'No new volume breakouts' }).waitFor();
  assert.equal(await page.locator('#idk-picks > .idk-rows li').count(), 0);
  assert.deepEqual(state.errors, [], 'the page threw on an empty list');
  await context.close();

  /* ── 5 · An API that does not answer says so ──────────────────────────── */

  ({ context, page, state } = await open(browser, { width: 1280, height: 900 }, 'down'));
  await page.goto(url('#research'));
  const retry = page.locator('#view-ideahub .idk-picks .idk-retry');
  await retry.waitFor({ state: 'visible' });
  assert.match(await page.locator('#view-ideahub .idk-picks .idk-quiet').innerText(), /could not be loaded/);
  state.mode = 'picks';
  await retry.click();
  await page.locator('#view-ideahub .idk-row').first().waitFor();
  // The rest of the page is still there: every other tool stays reachable.
  assert.equal(await page.locator('#view-ideahub .idk-tool').count(), 8);
  await context.close();

  /* ── 6 · A 390px phone ─────────────────────────────────────────────────── */

  ({ context, page, state } = await open(browser, { width: 390, height: 800 }, 'names'));
  await page.goto(url('#ideas/technicals/emerging'));
  const namedPick = page.locator('#view-ideahub .idk-row[data-t="512065"]');
  await namedPick.waitFor();
  assert.equal(await namedPick.locator('.idk-row-sym').innerText(), 'Example Industrial Equipment & Engineering Limited');
  assert.doesNotMatch(await namedPick.innerText(), /512065/);
  assert.equal(await namedPick.getAttribute('href'), 'stock.html?ticker=512065');
  assert.equal(await page.locator('.idk-row[data-t="599999"] .idk-row-sym').innerText(), 'Name unavailable');
  assert.equal(await page.locator('.idk-row[data-t="SGRL"] .idk-row-name').count(), 0);
  assert.equal(await page.locator('.idk-row[data-t="3MINDIA"] .idk-row-sym').innerText(), '3M India Limited');
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth) <= 390);
  assert.deepEqual(state.errors, []);
  await context.close();

  for (const mode of ['picks', 'studied', 'measuring']) {
    ({ context, page, state } = await open(browser, { width: 390, height: 800 }, mode));
    await page.goto(url('#research'));
    await page.locator('#view-ideahub .idk-row').first().waitFor();
    // The three doors are one row of three pills, every one on the screen and big enough to tap.
    const tabs = await boxes(page.locator('#view-ideahub .idk-door'));
    assert.equal(tabs.length, 3);
    tabs.forEach((t, i) => {
      assert.ok(t.left >= 0 && t.right <= 390, `door ${i + 1} runs off a phone screen (${Math.round(t.right)}px)`);
      assert.ok(t.h >= 38, `door ${i + 1} is ${Math.round(t.h)}px tall: too small to tap`);
      assert.ok(Math.abs(t.top - tabs[0].top) < 1, `door ${i + 1} is not on the row`);
    });
    assert.deepEqual((await page.locator('#view-ideahub .idk-door .idk-short').allInnerTexts()).map(t => t.trim()),
                     ['Fundamentals', 'Charts', 'Alerts']);
    // The selected strategy and first pick take priority over the closed list.
    const toggle = page.locator('#idk-switch');
    assert.equal(await page.locator('#idk-options').isVisible(), false);
    await toggle.click();
    assert.equal(await page.locator('#idk-options').isVisible(), true);
    assert.deepEqual((await page.locator('#view-ideahub .idk-strat .idk-hold').allInnerTexts()).map(t => t.trim()), CHIPS);
    await page.keyboard.press('Escape');
    assert.equal(await toggle.getAttribute('aria-expanded'), 'false');
    const first = (await page.locator('#view-ideahub .idk-row').first().boundingBox()).y;
    const dock = await page.locator('.ux-bottom').boundingBox();
    if (first + 48 > dock.y) await page.screenshot({ path: path.join(output, 'oversize.png'), fullPage: true });
    assert.ok(first + 48 <= dock.y, `${mode}: the first pick is ${Math.round(first)}px down a phone`);
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth) <= 390, `${mode}: the home page scrolls sideways on a phone`);
    if (mode === 'picks') {
      await page.screenshot({ path: path.join(output, 'door-phone.png') });
      await toggle.click();
      await page.locator('#view-ideahub [data-list="transformation"]').click();
      assert.equal(await toggle.getAttribute('aria-expanded'), 'false');
      await checkExample(page, '20-day high');
      await page.locator('#idk-picks summary').click();
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth) <= 390);
      await page.screenshot({ path: path.join(output, 'transformation-phone.png'), fullPage: true });
      await toggle.click();
      await page.locator('#view-ideahub [data-list="month"]').click();
      // The whole list, and the seven setups, fit a phone too.
      await page.locator('#view-ideahub .idk-seeall[data-see="month"]').click();
      await page.waitForFunction(n => document.querySelectorAll('#view-ideahub .idk-row').length === n, FIX.month.rows.length);
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth) <= 390, 'the whole list scrolls sideways on a phone');
      const badges = await page.locator('#view-ideahub .idk-row .idk-badge, #view-ideahub .idk-row .idk-thesis').evaluateAll(ns => ns.map(n => n.getBoundingClientRect().right));
      badges.forEach((r, i) => assert.ok(r <= 390, `fact ${i + 1} runs off a phone screen`));
      await page.evaluate(() => window.scrollTo(0, 820));
      await page.locator('#view-ideahub #idk-tab-technicals').click();
      const nav = await page.locator('#idk-doors').boundingBox();
      assert.ok((await page.locator('.idk-feature').boundingBox()).y >= nav.y + nav.height,
        'the new strategy is hidden behind the sticky navigation');
      await toggle.click();
      await page.locator('#view-ideahub .idk-strat[data-list="breakout"]').click();
      await checkExample(page, 'Resistance');
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth) <= 390);
      await page.screenshot({ path: path.join(output, 'charts-phone.png') });
      await toggle.click();
      await page.locator('#view-ideahub .idk-strat[data-list="emerging"]').waitFor();
      const tiles = await boxes(page.locator('#view-ideahub .idk-strat'));
      assert.equal(tiles.length, 7);
      tiles.forEach((t, i) => assert.ok(t.left >= 0 && t.right <= 390, `setup ${i + 1} runs off a phone screen`));
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth) <= 390, 'the setups scroll sideways on a phone');
      await page.screenshot({ path: path.join(output, 'setups-phone.png') });
    }
    assert.deepEqual(state.errors, [], `the page threw on a phone (${mode})`);
    await context.close();
  }

  for (const mode of ['picks', 'offseason', 'down']) {
    const { context, page, state } = await open(browser, { width: 390, height: 844 }, mode);
    await page.goto(url('#ideas/technicals/beta'));
    if (mode === 'down') {
      await page.locator('[data-retry="beta"]').waitFor();
      state.mode = 'picks';
      await page.locator('[data-retry="beta"]').click();
    }
    if (mode === 'offseason') await page.getByText(/No share cleared/).waitFor();
    else {
      await page.locator('.idk-beta-row').waitFor();
      await page.locator('.idk-beta-detail summary').click();
      assert.equal(await page.locator('[data-beta-check="bar"]').count(), 0);
      assert.match(await page.locator('.idk-beta-detail').innerText(), /start after 09:20 IST/);
      assert.doesNotMatch(await page.locator('#idk-picks').innerText(), /undefined|NaN/);
    }
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth) <= 390);
    assert.equal(await pressed(page), 'beta');
    assert.deepEqual(state.errors, []);
    await context.close();
  }

  for (const width of [390, 1280]) {
    const { context, page, state } = await open(browser, { width, height: 900 }, 'signals');
    await page.goto(url('#ideas/technicals/breakout'));
    await page.locator('#idk-tab-technicals').click();
    for (const k of SETUPS) {
      if (width === 390) await page.locator('#idk-switch').click();
      await page.locator('.idk-strat[data-list="'+k+'"]').click();
      const picks = page.locator('#idk-picks');
      await picks.locator('.idk-history summary').click();
      assert.match(await picks.locator('.idk-history').innerText(), /34 daily scans/);
      await picks.locator('[data-timing-only]').click();
      assert.equal(await picks.locator('.idk-row').count(), 1);
      await picks.locator('[data-peek]').click();
      const chart = picks.locator('.idk-chart');
      await chart.locator('svg').waitFor({timeout:5000});
      assert.match(await chart.innerText(), /Invalid/);
      assert.ok(await chart.locator('.idk-chart-pan').evaluate(n => n.scrollWidth <= n.clientWidth + 1),
        'the price chart clips its first candles or last label');
      await chart.locator('[data-span="30"]').click();
      assert.equal(await chart.locator('[data-span="30"]').getAttribute('aria-pressed'), 'true');
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth) <= width);
      if (k === 'flow') await chart.screenshot({path:path.join(output,'flow-'+width+'.png')});
      await picks.locator('[data-timing-only]').click();
      assert.equal(await picks.locator('.idk-row').count(), 5);
      if (k !== 'flow') {
        await picks.locator('[data-primary-only]').click();
        assert.equal(await picks.locator('.idk-row').count(), 1);
      }
    }
    assert.deepEqual(state.errors, []);
    await context.close();
  }
  await browser.close();
  server.close();
  console.log('picks: the Ideas home page, four lists and seven setups (no Morning Watchlist), See all in place, the removed page’s addresses, ' +
              'measuring and measured records, old scan, older recipe, results between seasons, unreachable API and phone all hold');
})().catch(err => {
  console.error(err && err.stack || err);
  console.log(`::error title=Stock picks::${String(err && err.message || err).split('\n')[0]}`);
  process.exit(1);
});
