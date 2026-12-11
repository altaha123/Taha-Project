/* Stock Battle's two dropdowns, in a real browser.

   Each corner of Market › Stock Battle is a box that is also a dropdown.
   What would fail silently:

     · the caret opening nothing, or a list that never closes;
     · typing a company's name finding nothing, because the list was matched
       on symbols alone;
     · a company listed on BSE alone being offered, when the arena can only
       score an NSE listing;
     · a pick filling the box but leaving the old fight on the page;
     · the stock already in the other corner being picked against itself;
     · a battle shared as last battle's card, or as no battle at all: the row
       of networks under the verdict must name the two stocks on the page;
     · a shared link opening the default pair instead of the one it names.

   Provider calls are fulfilled from fixtures; nothing here touches a network. */

const fs = require('node:fs'), path = require('node:path'),
      http = require('node:http'), assert = require('node:assert/strict');
const { chromium } = require('playwright');

const root = path.resolve('frontend');
const universe = [
  { s: 'BEL', n: 'Bharat Electronics Limited', x: 'NSE' },
  { s: 'HAL', n: 'Hindustan Aeronautics Limited', x: 'NSE' },
  { s: 'TCS', n: 'Tata Consultancy Services Limited', x: 'NSE' },
  { s: 'INFY', n: 'Infosys Limited', x: 'NSE' },
  { s: 'RELIANCE', n: 'Reliance Industries Limited', x: 'NSE' },
  { s: 'RELINFRA', n: 'Reliance Infrastructure Limited', x: 'NSE' },
  { s: 'AAKAAR', n: 'Aakaar Medical Technologies Limited', x: 'NSE SME' },
  { s: '500012', n: 'Reliance Andhra Petro Limited', x: 'BSE', t: 'ANDHRAPET' }
];
const stock = sym => ({
  symbol: sym, name: sym + ' Limited', sector: 'Industrials', currency: 'INR', price: 100, change_pct: 1,
  ratios: { pe: 20, roe: 15, roce: 18, market_cap: 5e11 },
  scoring: { score: sym.length * 9, band: 'Good' }, technical: { score: 60 }, fundamental: { score: 55, f_score: 6 }
});

const server = http.createServer((req, res) => {
  const file = path.join(root, decodeURIComponent(req.url.split('?')[0] === '/' ? '/index.html' : req.url.split('?')[0]));
  if (!file.startsWith(root + path.sep)) { res.writeHead(403).end(); return; }
  try {
    res.setHeader('Content-Type', file.endsWith('.js') ? 'text/javascript; charset=utf-8'
      : file.endsWith('.css') ? 'text/css; charset=utf-8'
      : file.endsWith('.html') ? 'text/html; charset=utf-8' : 'application/octet-stream');
    res.end(fs.readFileSync(file));
  } catch (_) { res.writeHead(404).end(); }
});

(async () => {
  await new Promise(r => server.listen(0, '127.0.0.1', r));
  const origin = 'http://127.0.0.1:' + server.address().port;
  const browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH || undefined });

  async function open(viewport, address) {
    const context = await browser.newContext({ viewport });
    await context.addInitScript(() => {
      localStorage.setItem('altaha-guide-dismissed', '1');
      /* A network's share address opens in a new window; keep the address. */
      window.__opened = [];
      window.open = url => { window.__opened.push(String(url)); return null; };
    });
    const page = await context.newPage(), errors = [], fights = [];
    page.on('pageerror', e => errors.push(String(e.stack)));
    await context.route('**/*', route => {
      const u = new URL(route.request().url());
      if (u.hostname === '127.0.0.1') return route.continue();
      if (['script', 'font', 'stylesheet', 'image'].includes(route.request().resourceType())) return route.abort();
      if (u.pathname === '/universe') return route.fulfill({ json: { rows: universe, count: universe.length, v: 4 } });
      if (u.pathname === '/analyze') {
        const sym = u.searchParams.get('ticker').replace(/\.NS$/, '');
        fights.push(sym);
        return route.fulfill({ json: stock(sym) });
      }
      return route.fulfill({ json: { available: false, rows: [], rankings: [], sectors: [], items: [], status: 'idle' } });
    });
    await page.goto(origin + (address || '/#discover/battle'), { waitUntil: 'domcontentloaded' });
    await page.waitForSelector('#sba-in-a');
    await page.waitForSelector('.sba-faceoff');
    return { context, page, errors, fights };
  }
  const corner = (page, side, sym) => page.waitForFunction(([s, want]) => {
    const el = document.querySelector('.sba-fighter.is-' + s + ' .sba-f-sym');
    return !!el && el.textContent === want;
  }, [side, sym]);
  const symbols = page => page.locator('.sba-fighter .sba-f-sym').allInnerTexts();
  const options = (page, side) => page.locator('#sba-list-' + side + ' .sba-opt-s').allInnerTexts();

  /* ── 1 · The caret opens the short list, and closes it ─────────────────── */

  let { context, page, errors } = await open({ width: 1280, height: 900 });
  assert.deepEqual(await symbols(page), ['BEL', 'HAL']);
  assert.equal(await page.locator('#sba-list-a').isHidden(), true);
  await page.click('#sba-caret-a');
  await page.waitForSelector('#sba-list-a .sba-opt');
  assert.equal(await page.getAttribute('#sba-in-a', 'aria-expanded'), 'true');
  const popular = await options(page, 'a');
  assert.ok(popular.length >= 10 && popular.includes('TCS') && popular.includes('TITAN'),
    'the caret did not list the stocks of the classic match-ups: ' + popular);
  await page.click('#sba-caret-a');
  assert.equal(await page.locator('#sba-list-a').isHidden(), true, 'the caret did not close the list');
  assert.equal(await page.getAttribute('#sba-in-a', 'aria-expanded'), 'false');

  /* ── 2 · The stock in the other corner cannot be picked ────────────────── */

  await page.click('#sba-caret-a');
  const hal = page.locator('#sba-list-a .sba-opt', { has: page.locator('.sba-opt-s', { hasText: /^HAL$/ }) });
  assert.equal(await hal.getAttribute('aria-disabled'), 'true');
  await hal.click({ force: true });
  assert.equal(await page.inputValue('#sba-in-a'), 'BEL', 'the other corner\'s stock was picked against itself');

  /* ── 3 · A pick fills the box, closes the list and runs the fight ──────── */

  await page.locator('#sba-list-a .sba-opt', { has: page.locator('.sba-opt-s', { hasText: /^TCS$/ }) }).click();
  assert.equal(await page.inputValue('#sba-in-a'), 'TCS');
  assert.equal(await page.locator('#sba-list-a').isHidden(), true);
  await corner(page, 'a', 'TCS');
  assert.deepEqual(await symbols(page), ['TCS', 'HAL']);

  /* ── 4 · Typing a name narrows the exchange, NSE only, by keyboard ─────── */

  await page.click('#sba-in-b');
  await page.keyboard.type('reliance');
  await page.waitForFunction(() => document.querySelectorAll('#sba-list-b .sba-opt').length === 2);
  assert.deepEqual(await options(page, 'b'), ['RELIANCE', 'RELINFRA'],
    'a name did not find its companies, or a BSE-only company was offered');
  await page.keyboard.press('ArrowDown');
  await page.keyboard.press('ArrowDown');
  assert.equal(await page.getAttribute('#sba-in-b', 'aria-activedescendant'), 'sba-opt-b-1');
  await page.keyboard.press('Enter');
  await corner(page, 'b', 'RELINFRA');
  assert.deepEqual(await symbols(page), ['TCS', 'RELINFRA']);

  /* ── 5 · Escape closes; a name sent with Fight is its best match ───────── */

  await page.click('#sba-in-b');
  await page.keyboard.type('aak');
  await page.waitForSelector('#sba-list-b .sba-opt');
  assert.match(await page.locator('#sba-list-b .sba-opt').first().innerText(), /SME/);
  await page.keyboard.press('Escape');
  assert.equal(await page.locator('#sba-list-b').isHidden(), true, 'Escape left the list open');
  await page.fill('#sba-in-b', 'infosys');
  await page.keyboard.press('Escape');
  await page.click('.sba-go');
  await corner(page, 'b', 'INFY');

  /* ── 6 · Nothing matches: the list says so ─────────────────────────────── */

  await page.click('#sba-in-a');
  await page.keyboard.type('zzzz');
  await page.waitForSelector('#sba-list-a .sba-list-none');
  assert.match(await page.locator('#sba-list-a .sba-list-none').innerText(), /No NSE company matches/);
  await page.keyboard.press('Tab');
  assert.equal(await page.locator('#sba-list-a').isHidden(), true, 'leaving the box left the list open');

  assert.deepEqual(errors.filter(e => /battle\.js/.test(e)), []);
  if (process.env.BATTLE_SHOTS) {
    await page.click('#sba-caret-a');
    await page.waitForSelector('#sba-list-a .sba-opt');
    await page.screenshot({ path: path.join(process.env.BATTLE_SHOTS, 'battle-desktop.png') });
  }
  await context.close();

  /* ── 7 · The battle on the page is the battle that is shared ───────────── */

  ({ context, page, errors } = await open({ width: 1280, height: 900 }));
  await page.waitForSelector('#sba-share [data-to="x"]');
  assert.match(await page.locator('.sba-share').innerText(), /share this battle/i);
  for (const to of ['x', 'wa', 'tg', 'sheet', 'copy']) {
    assert.equal(await page.locator('#sba-share [data-to="' + to + '"]').count(), 1, 'no ' + to + ' button under the verdict');
  }
  const opened = async () => decodeURIComponent((await page.evaluate(() => window.__opened)).pop() || '');
  await page.click('#sba-share [data-to="x"]');
  let sent = await opened();
  assert.match(sent, /^https:\/\/x\.com\/intent\/post\?text=BEL vs HAL: /, 'X was not handed the battle: ' + sent);
  assert.match(sent, /url=https:\/\/altahascreener\.in\/share\/battle\/BEL\/HAL$/, sent);
  assert.match(sent, /Altaha Score: \d+ vs \d+/, 'the post carries no round: ' + sent);
  await page.click('#sba-share [data-to="wa"]');
  sent = await opened();
  assert.match(sent, /^https:\/\/wa\.me\/\?text=BEL vs HAL: /);
  assert.match(sent, /\nhttps:\/\/altahascreener\.in\/share\/battle\/BEL\/HAL$/, 'WhatsApp was not handed the link: ' + sent);

  /* The sheet shows the card itself, for this pair. */
  await page.click('#sba-share [data-to="sheet"]');
  await page.waitForSelector('#shsheet:not([hidden])');
  assert.equal(await page.locator('#shttl').innerText(), 'BEL vs HAL: stock battle');
  assert.match(await page.getAttribute('#shcardimg', 'src'), /\/og\/battle\.png\?a=BEL&b=HAL$/);
  await page.keyboard.press('Escape');
  assert.equal(await page.locator('#shsheet').isHidden(), true);

  /* Another fight: the row follows it, corners in the order on the page. */
  await page.click('#sba-swap');
  await corner(page, 'a', 'HAL');
  await page.click('#sba-share [data-to="x"]');
  assert.match(await opened(), /\/share\/battle\/HAL\/BEL$/, 'the share row kept the last battle');
  assert.deepEqual(errors.filter(e => /battle\.js|share\.js/.test(e)), []);
  if (process.env.BATTLE_SHOTS) {
    await page.locator('.sba-verdict').scrollIntoViewIfNeeded();
    await page.screenshot({ path: path.join(process.env.BATTLE_SHOTS, 'battle-share-desktop.png') });
  }
  await context.close();

  /* ── 8 · A shared link opens the battle it names ───────────────────────── */

  let fights;
  ({ context, page, errors, fights } = await open({ width: 1280, height: 900 }, '/?go=battle&a=tcs&b=INFY'));
  await corner(page, 'a', 'TCS');
  assert.deepEqual(await symbols(page), ['TCS', 'INFY']);
  assert.deepEqual([await page.inputValue('#sba-in-a'), await page.inputValue('#sba-in-b')], ['TCS', 'INFY']);
  assert.deepEqual(fights, ['TCS', 'INFY'], 'the default pair was fetched before the shared one: ' + fights);
  assert.deepEqual(errors.filter(e => /battle\.js/.test(e)), []);
  await context.close();

  /* ── 9 · On a phone neither list runs off the screen, nor the share row ── */

  ({ context, page, errors } = await open({ width: 390, height: 800 }));
  for (const side of ['a', 'b']) {
    await page.click('#sba-caret-' + side);
    await page.waitForSelector('#sba-list-' + side + ' .sba-opt');
    const box = await page.locator('#sba-list-' + side).boundingBox();
    assert.ok(box.x >= 0 && box.x + box.width <= 390,
      'corner ' + side + '\'s list runs off a phone: ' + JSON.stringify(box));
    if (process.env.BATTLE_SHOTS) await page.screenshot({ path: path.join(process.env.BATTLE_SHOTS, 'battle-phone-' + side + '.png') });
    await page.click('#sba-caret-' + side);
  }
  await page.waitForSelector('#sba-share [data-to="wa"]');
  for (const b of await page.locator('#sba-share button').all()) {
    const box = await b.boundingBox();
    assert.ok(box && box.x >= 0 && box.x + box.width <= 390, 'a share button runs off a phone: ' + JSON.stringify(box));
    assert.ok(box.height >= 40, 'a share button is too small to press: ' + JSON.stringify(box));
  }
  if (process.env.BATTLE_SHOTS) {
    await page.locator('.sba-verdict').scrollIntoViewIfNeeded();
    await page.screenshot({ path: path.join(process.env.BATTLE_SHOTS, 'battle-share-phone.png') });
  }
  assert.deepEqual(errors.filter(e => /battle\.js/.test(e)), []);

  await browser.close(); server.close();
  console.log('Stock Battle: both corners open as dropdowns, search the NSE list, a pick runs the fight, and the battle on the page is the one shared');
})().catch(e => { console.error(e); server.close(); process.exit(1); });
