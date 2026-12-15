/* The Wealth desk's second file (wealth-plus.js) in a real Chromium. No live
   calls: the book is the fixture backend/tests/make_wealth_fixture.py writes
   from the real compute_book(), insights and all.

   What this is guarding — every one of these fails without a sound:
     · INSIGHTS IS ONE PAGE OF THE SERVER'S NUMBERS: a row per sector with the
       book's weight beside the market's news, the stock ideas and the
       client-by-client losses to book before 31 March are the fixture's, a
       headline carrying markup is text, and a harvest message names the
       client's own stocks. Nothing on it writes.
     · COMMISSION IS CHARGED ON WHAT THE MANAGER SAYS: switching to booked
       profit asks first, then sends that one term for every client.
     · A PROFIT BOOKED IS CONGRATULATED: a sale typed in at a profit opens
       the message for that client, with the sale's own numbers, the fee and
       what they keep; the WhatsApp link carries what was edited; a client
       whose terms have a hurdle gets no per-sale fee line unless ticked.
     · THE X-RAY ADDS UP: one row per stock held, and a stock's window lists
       exactly the clients who hold it.
     · SHARING SENDS WHAT WAS TYPED: an email and a role; a changed role; a
       removal. Nothing is sent before the button is pressed.
     · A MOVE CANNOT HAPPEN BY ACCIDENT: without MOVE typed nothing is sent;
       with it, both emails and the access to keep are.
     · AN OFFER IS ACCEPTED ON PURPOSE: the banner names who and how much,
       and accepting asks first; on an account with a desk it sends merge.
     · THE NEW OWNER DECIDES WHO IS LET IN: the old owner's request to keep
       a seat is a box to tick, unticked when the desk joins one that already
       has clients, and what is sent is what the box says.
     · A BACKUP ROUND-TRIPS: the download is the server's document, and a
       file chosen for restore is sent whole, to the caller's own desk.
     · SOMEBODY ELSE'S DESK: every request carries ?desk=, a viewer is shown
       no way to add anything, and a write never leaves the browser.
     · SEARCH FINDS A CLIENT: Ctrl+K, a name, Enter, and their page is open.
     · A GOAL IS SAVED AS TYPED.
     · A CLIENT'S OWN VIEW cannot change their goal.
     · WHAT IS TYPED IS TEXT: a member's email carrying markup never runs.
     · A PHONE FITS: no sideways scroll on any new view. */
const fs = require('node:fs'), path = require('node:path'),
      http = require('node:http'), assert = require('node:assert/strict');
const { chromium } = require('playwright');

const root = path.resolve('frontend'), output = path.resolve('test-results/wealth-plus');
fs.mkdirSync(output, { recursive: true });
const BOOK = JSON.parse(fs.readFileSync(path.join(root, 'tests/fixtures/wealth-demo.json'), 'utf8'));
const NEWS = JSON.parse(fs.readFileSync(path.join(root, 'tests/fixtures/wealth-news.json'), 'utf8'));
const PULSE = JSON.parse(fs.readFileSync(path.join(root, 'tests/fixtures/wealth-pulse.json'), 'utf8'));
const ROLES = [{ id: 'viewer', label: 'Viewer', hint: 'Sees everything, changes nothing.' },
               { id: 'partner', label: 'Partner', hint: 'Works the desk with you.' }];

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

function own(access) {
  const b = JSON.parse(JSON.stringify(BOOK));
  b.demo = false;
  b.desk.firm = 'Rahman Wealth';
  b.access = access || { role: 'owner', owner: true, can_write: true, owner_id: 1, me: 'nadia@example.com' };
  return b;
}

function fresh(opts) {
  return Object.assign({
    desk: true, desks: [], incoming: [], shared: [], writes: [], gets: [], book: own(),
    members: [{ id: 7, email: 'assistant@example.com', role: 'viewer', role_label: 'Viewer', note: '', created_at: '2026-11-01T10:00:00+00:00', last_seen: null }],
    outgoing: null
  }, opts || {});
}

async function wire(context, state) {
  await context.addInitScript(() => { try { localStorage.setItem('altaha-session-v1', 'tok-test'); } catch (e) {} });
  await context.route('**/*', async route => {
    const req = route.request(), u = new URL(req.url()), m = req.method();
    if (u.hostname === '127.0.0.1') return route.continue();
    const type = req.resourceType();
    if (['font', 'image'].includes(type)) return route.abort();
    if (type === 'script' || type === 'stylesheet') {
      return route.fulfill({ body: '', contentType: type === 'script' ? 'text/javascript' : 'text/css' });
    }
    const p = u.pathname, body = () => JSON.parse(req.postData() || '{}'), desk = u.searchParams.get('desk');
    if (p === '/auth/me') return route.fulfill({ json: { email: 'nadia@example.com' } });
    if (p === '/wealth/demo') return route.fulfill({ json: BOOK });
    if (p === '/wealth/demo/news' || p === '/wealth/news') return route.fulfill({ json: NEWS });
    if (p === '/wealth/demo/pulse' || p === '/wealth/pulse') return route.fulfill({ json: state.pulse || PULSE });
    if (p === '/wealth/demo/radar' || p === '/wealth/advisor/radar') return route.fulfill({ json: { as_of: BOOK.as_of, summary: { total_securities: 1, equities: 1, mfs: 0, action_needed: 0, counts: { EXIT_REVIEW: 0, SWITCH_DIRECT: 0, TRIM_BOOK: 0, TAX_WAIT: 0, ADD_CONVICTION: 1, CORE_HOLD: 0 }, total_savings_spotted: 0 }, priority: [], dossiers: [], tax_clocks: [], mf_leaks: [], stress_presets: [], note: '' } });
    if (!p.startsWith('/wealth/')) return route.fulfill({ status: 404, json: { detail: 'not here' } });
    if (m === 'GET') state.gets.push({ p, desk });
    else state.writes.push({ m, p, desk, body: m === 'DELETE' && !req.postData() ? {} : body() });
    if (p === '/wealth/desk' && m === 'GET') {
      return route.fulfill({ json: { desk: state.desk ? state.book.desk : null, email: 'nadia@example.com', user_id: 1, shared: state.shared.length,
        desks: state.desks, incoming: state.incoming, registrations: BOOK.vocab.registrations, default_terms: BOOK.desk.terms, fee_note: BOOK.fee_note } });
    }
    if (p === '/wealth/book') {
      if (desk) return route.fulfill({ json: own({ role: 'viewer', owner: false, can_write: false, owner_id: +desk, me: 'nadia@example.com' }) });
      return state.desk ? route.fulfill({ json: state.book }) : route.fulfill({ status: 403, json: { detail: 'Set up your wealth desk first.' } });
    }
    if (p === '/wealth/shared') return route.fulfill({ json: { portfolios: state.shared } });
    if (p === '/wealth/activity') return route.fulfill({ json: { activity: [{ id: 1, actor: 'partner@example.com', verb: 'Added a client', detail: 'Brought By Partner', client_id: 9, at: '2026-11-05T09:42:00+00:00' }] } });
    if (p === '/wealth/share' && m === 'GET') {
      return route.fulfill({ json: { owner_email: 'nadia@example.com', members: state.members, outgoing: state.outgoing, history: [],
        counts: { clients: 5, entries: 26, calls: 15, settlements: 6, prices: 0 }, limits: { members: 12 }, roles: ROLES } });
    }
    if (p === '/wealth/share/members' && m === 'POST') {
      const b = body();
      if (!/@/.test(b.email || '')) return route.fulfill({ status: 400, json: { detail: 'Email: that does not look like an email address.' } });
      state.members.push({ id: 8, email: b.email, role: b.role, role_label: b.role === 'partner' ? 'Partner' : 'Viewer', note: '', created_at: '', last_seen: null });
      return route.fulfill({ json: { member: state.members[state.members.length - 1] } });
    }
    if (/\/wealth\/share\/members\/\d+$/.test(p) && m === 'PUT') {
      const id = +p.split('/').pop(), mem = state.members.find(x => x.id === id);
      if (mem) { mem.role = body().role; mem.role_label = mem.role === 'partner' ? 'Partner' : 'Viewer'; }
      return route.fulfill({ json: { member: mem } });
    }
    if (/\/wealth\/share\/members\/\d+$/.test(p) && m === 'DELETE') {
      const id = +p.split('/').pop();
      state.members = state.members.filter(x => x.id !== id);
      return route.fulfill({ json: { removed: 'x' } });
    }
    if (p === '/wealth/share/transfer' && m === 'POST') {
      state.outgoing = { id: 3, from_email: 'nadia@example.com', to_email: body().email, keep_role: body().keep_role, note: '', status: 'pending', created_at: '2026-11-05T10:00:00+00:00' };
      return route.fulfill({ json: { transfer: state.outgoing } });
    }
    if (p === '/wealth/share/transfer' && m === 'DELETE') { state.outgoing = null; return route.fulfill({ json: { cancelled: 1 } }); }
    if (/\/transfer\/\d+\/accept$/.test(p)) { state.incoming = []; state.desk = true; return route.fulfill({ json: { accepted: 4, moved: { clients: 5, entries: 26 }, desk: state.book.desk } }); }
    if (p === '/wealth/backup.json') return route.fulfill({ json: { format: 'altaha-wealth-desk', version: 1, desk: state.book.desk, clients: [{ name: 'Ayesha Kapoor', events: [] }], recs: [], prices: [], counts: { clients: 1, entries: 0, calls: 0, settlements: 0, prices: 0 } } });
    if (p === '/wealth/restore') return route.fulfill({ json: { clients: body().backup.clients.length, entries: 3, calls: 0, settlements: 0, prices: 0, desk_created: false } });
    if (/\/wealth\/clients\/\d+$/.test(p) && m === 'PUT') return route.fulfill({ json: { client: state.book.clients[0] } });
    if (p === '/wealth/terms/apply') {
      state.book.totals.basis = body().terms.basis;
      return route.fulfill({ json: { clients: state.book.clients.length, terms: state.book.desk.terms, terms_label: '' } });
    }
    if (/\/events$/.test(p) && m === 'POST') {
      // The sale joins the book as a booking, as the server's would.
      const e = body().events[0], c = state.book.clients.find(x => String(x.id) === p.split('/')[3]);
      if (e.kind === 'sell' && c) {
        const cost = 1000 * +e.qty, proceeds = +e.price * +e.qty, profit = proceeds - cost, share = c.terms.share_pct;
        c.bookings.rows.unshift({ event_id: 9001, symbol: e.symbol.toUpperCase(), date: e.on_date, qty: +e.qty, cost, proceeds, bought: '2026-01-05', price: +e.price,
          avg_buy: 1000, charges: 0, profit, pct: 100 * profit / cost, days: 300, term: 'short', share_pct: share,
          commission: profit > 0 ? share / 100 * profit : 0, keeps: profit > 0 ? profit * (1 - share / 100) : profit, billed: false });
      }
      return route.fulfill({ json: { ids: [9001], added: 1, warning: null } });
    }
    if (/\/settle$/.test(p)) return route.fulfill({ json: { settlement: { id: 77, amount: 1234, status: 'due' } } });
    return route.fulfill({ json: { ok: true } });
  });
}

async function noSideways(page, label) {
  const sw = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  assert.ok(sw <= 0, `${label}: sideways scroll of ${sw}px on a phone`);
}

async function clean(page, label) {
  const bad = await page.evaluate(() => {
    const t = document.getElementById('wd').innerText;
    const m = t.match(/.{0,30}(NaN|undefined|Infinity|\[object Object\]).{0,30}/);
    return m ? m[0] : '';
  });
  assert.equal(bad, '', `${label}: "${bad}"`);
}

(async () => {
  await new Promise(r => server.listen(0, '127.0.0.1', r));
  const base = `http://127.0.0.1:${server.address().port}`;
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH || undefined });
  const errors = [];
  const open = async (state, hash, viewport) => {
    const ctx = await browser.newContext({ viewport: viewport || { width: 1366, height: 900 }, acceptDownloads: true });
    await wire(ctx, state);
    const page = await ctx.newPage();
    page.on('pageerror', e => errors.push(`${hash || 'overview'}: ${e.message}`));
    await page.goto(`${base}/wealth.html${hash ? '#' + hash : ''}`);
    await page.waitForSelector('.wd-bar');
    return { ctx, page };
  };
  const I = BOOK.insights;

  try {
    // ── Insights show the server's numbers ─────────────────────────────
    {
      const state = fresh();
      const { ctx, page } = await open(state, 'overview');
      await page.click('.wv-extra > summary');
      await page.waitForSelector('.wd-glance');
      const tiles = await page.locator('.wd-glance .wd-gt').allInnerTexts();
      assert.equal(tiles.length, 4, 'four tiles under the hero');
      const lossToBook = BOOK.clients.reduce((s, c) => s + (c.tax ? c.tax.harvest_total : 0), 0);
      assert.ok(/31 mar/i.test(tiles[3]) && tiles[3].replace(/[^\d.]/g, '').length > 0, 'the fourth tile is the losses to book by 31 March');
      assert.ok(lossToBook > 0);
      assert.ok(/win/.test(tiles[1]) && tiles[1].includes(String(I.booked.wins)), 'the booked tile counts the year\'s wins');
      assert.equal(await page.locator('.wd-cals li').count(), Math.min(3, I.calendar.filter(e => e.kind === 'fee' || e.kind === 'fy').length));
      assert.ok(await page.locator('#wd-heat .wd-tile').count() >= 10, 'the heat map has a tile per stock');
      await clean(page, 'overview');

      // Insights: one page, no tabs within it.
      state.pulse = JSON.parse(JSON.stringify(PULSE));
      state.pulse.sectors[0].headlines.unshift({ symbol: 'SBIN', text: '<img src=x onerror=window.__xss=1> Profit up', kind: 'Results', at: '2026-11-05T05:00:00+00:00', url: 'https://www.bseindia.com/x.pdf', held: true, hot: true });
      await page.click('.wd-tab[data-go=insights]');
      await page.waitForSelector('.wd-sx');
      assert.equal(await page.locator('#wd-pulse .wd-seg').count(), 0, 'no tabs inside Insights');
      const shownSectors = PULSE.sectors.filter(r => r.weight > 0.05 || r.news > 0).slice(0, 12);
      assert.equal(await page.locator('.wd-sx').count(), shownSectors.length, 'a row per sector the book holds or the news is about');
      const hot = PULSE.sectors.filter(r => r.tag === 'in_news_light').map(r => r.sector);
      assert.ok(hot.length && (await page.innerText('.wd-sxhot')).includes(hot[0]), 'a sector in the news that the book barely holds is called out');
      await page.locator('.wd-sx summary').first().click();
      await page.waitForSelector('.wd-sx[open] .wd-heads li');
      assert.equal(await page.evaluate(() => window.__xss), undefined, 'a headline carrying markup did not run');
      assert.equal(await page.locator('.wd-idea').count(), PULSE.ideas.buy.length, 'a card per idea');
      assert.deepEqual(await page.locator('.wd-idea .n b').allInnerTexts(), PULSE.ideas.buy.map(x => x.symbol));
      assert.equal(await page.locator('.wd-hv').count(), PULSE.harvest.clients.length, 'a card per client with losses to book');
      // The figure counts up to its value, so it is read once the count has
      // landed: one frame early it shows the number before (145 for 146).
      await page.waitForFunction(want => {
        const b = document.querySelector('.wd-count b');
        return !!b && b.textContent.trim() === want;
      }, String(PULSE.harvest.days_left), { timeout: 5000 }).catch(() => {});
      assert.equal((await page.textContent('.wd-count b')).trim(), String(PULSE.harvest.days_left), 'the days left to 31 March');
      await clean(page, 'insights');
      await page.screenshot({ path: `${output}/insights.png`, fullPage: true });

      // Tell a client: their own stocks, their own saving.
      const first = PULSE.harvest.clients[0];
      await page.click(`.wd-hv [data-act=harvest-tell][data-id="${first.id}"]`);
      await page.waitForSelector('#wd-modal [data-wa-text]');
      const msg = await page.inputValue('#wd-modal [data-wa-text]');
      first.stocks.forEach(x => assert.ok(msg.includes(x.symbol), 'the message names ' + x.symbol));
      assert.ok(/31 March/.test(msg), 'and the date');
      await page.click('#wd-modal [data-close]');

      // An idea becomes a call in one tap, the stock filled in.
      await page.click('.wd-idea [data-act=idea-call]');
      await page.waitForSelector('#wd-modal [name=symbol]');
      assert.equal(await page.inputValue('#wd-modal [name=symbol]'), PULSE.ideas.buy[0].symbol);
      await page.click('#wd-modal [data-close]');

      // A tile of the heat map names who holds the stock.
      await page.click('.wd-tab[data-go=overview]');
      await page.click('.wv-extra > summary');
      await page.waitForSelector('#wd-heat .wd-tile');
      await page.click('#wd-heat .wd-tile[data-sym="HAL"]');
      await page.waitForSelector('#wd-modal[open]');
      const holders = BOOK.clients.filter(c => c.holdings.some(h => h.symbol === 'HAL')).map(c => c.name);
      const shown = await page.locator('#wd-modal tbody tr b').allInnerTexts();
      assert.deepEqual(shown.sort(), holders.slice().sort(), 'the window lists exactly who holds HAL');
      await page.click('#wd-modal [data-close]');
      assert.equal(state.writes.length, 0, 'looking at insights writes nothing');
      await ctx.close();
    }

    // ── Sharing, moving, backing up ────────────────────────────────────
    {
      const state = fresh();
      state.members.push({ id: 9, email: '<img src=x onerror=window.__xss=1>@example.com', role: 'viewer', role_label: 'Viewer', note: '', created_at: '', last_seen: null });
      const { ctx, page } = await open(state, 'overview');
      await page.click('[data-act=desk-share]');
      await page.waitForSelector('.wd-people li');
      assert.equal(await page.locator('.wd-people li').count(), 3, 'the owner and both people with access');
      assert.equal(await page.evaluate(() => window.__xss), undefined, 'an email carrying markup did not run');
      assert.equal(state.writes.length, 0, 'opening the window writes nothing');

      await page.click('[data-act=member-add]');
      await page.waitForFunction(() => /email/i.test(document.querySelector('#wd-modal .wd-err').textContent));
      await page.fill('#wd-modal [name=m_email]', 'partner@example.com');
      await page.selectOption('#wd-modal [name=m_role]', 'partner');
      await page.click('[data-act=member-add]');
      await page.waitForFunction(() => document.querySelectorAll('.wd-people li').length === 4);
      let w = state.writes.filter(x => x.p === '/wealth/share/members' && x.body.email === 'partner@example.com')[0];
      assert.deepEqual(w.body, { email: 'partner@example.com', role: 'partner' }, 'the email and the access chosen are sent');

      await page.selectOption('[data-member-role="7"]', 'partner');
      await page.waitForFunction(() => document.querySelector('[data-member-role="7"]').value === 'partner');
      w = state.writes.filter(x => x.m === 'PUT' && x.p === '/wealth/share/members/7')[0];
      assert.deepEqual(w.body, { role: 'partner' }, 'a changed role is sent for that person');
      await page.click('[data-act=member-remove][data-mid="7"]');
      await page.waitForFunction(() => document.querySelectorAll('.wd-people li').length === 3);
      assert.ok(state.writes.some(x => x.m === 'DELETE' && x.p === '/wealth/share/members/7'), 'a removal is sent');
      await page.screenshot({ path: `${output}/share-people.png` });

      // Move: nothing leaves without MOVE typed.
      await page.click('[data-act=share-tab][data-v=move]');
      await page.fill('#wd-modal [name=t_email]', 'new@example.com');
      await page.fill('#wd-modal [name=t_email2]', 'new@example.com');
      await page.selectOption('#wd-modal [name=t_keep]', 'viewer');
      await page.click('[data-act=transfer-start]');
      await page.waitForFunction(() => /MOVE/.test(document.querySelector('#wd-modal .wd-err').textContent));
      assert.ok(!state.writes.some(x => x.p === '/wealth/share/transfer'), 'without MOVE typed, no move is sent');
      await page.fill('#wd-modal [name=t_confirm]', 'move');
      await page.click('[data-act=transfer-start]');
      await page.waitForSelector('[data-act=transfer-cancel]');
      w = state.writes.filter(x => x.p === '/wealth/share/transfer' && x.m === 'POST')[0];
      assert.deepEqual(w.body, { email: 'new@example.com', confirm_email: 'new@example.com', keep_role: 'viewer', note: '' });
      assert.ok((await page.innerText('.wd-shbody')).includes('new@example.com'), 'the waiting offer names who it is for');
      await page.screenshot({ path: `${output}/share-move-waiting.png` });
      await page.click('[data-act=transfer-cancel]');
      await page.waitForSelector('#wd-modal [name=t_email]');
      assert.ok(state.writes.some(x => x.p === '/wealth/share/transfer' && x.m === 'DELETE'), 'withdrawing the offer is sent');

      // Backup: the download is the server's document; a restore sends the file.
      await page.click('[data-act=share-tab][data-v=backup]');
      const [dl] = await Promise.all([page.waitForEvent('download'), page.click('[data-act=backup-download]')]);
      const saved = JSON.parse(fs.readFileSync(await dl.path(), 'utf8'));
      assert.equal(saved.format, 'altaha-wealth-desk');
      assert.match(dl.suggestedFilename(), /^altaha-wealth-desk-.*\.json$/);
      const doc = { format: 'altaha-wealth-desk', version: 1, desk: { display_name: 'Old Desk' }, counts: { clients: 2, entries: 3, calls: 0, settlements: 0 },
        clients: [{ name: 'One', events: [] }, { name: 'Two', events: [] }], recs: [], prices: [] };
      await page.setInputFiles('#wd-restore-file', { name: 'desk.json', mimeType: 'application/json', buffer: Buffer.from(JSON.stringify(doc)) });
      await page.waitForSelector('[data-act=restore-run]');
      assert.ok(!state.writes.some(x => x.p === '/wealth/restore'), 'choosing a file restores nothing yet');
      await page.click('[data-act=restore-run]');
      await page.waitForFunction(() => !document.querySelector('[data-act=restore-run]'));
      w = state.writes.filter(x => x.p === '/wealth/restore')[0];
      assert.deepEqual(w.body.backup.clients.map(c => c.name), ['One', 'Two'], 'the whole file is sent');
      assert.equal(w.desk, null, 'a restore goes to my own desk');
      // A file that is not a backup says so and sends nothing.
      const before = state.writes.length;
      await page.setInputFiles('#wd-restore-file', { name: 'x.json', mimeType: 'application/json', buffer: Buffer.from('{"hello":1}') });
      await page.waitForFunction(() => /not a wealth desk backup/.test(document.querySelector('#wd-modal .wd-err').textContent));
      assert.equal(state.writes.length, before);
      await ctx.close();
    }

    // ── A desk offered to me ───────────────────────────────────────────
    {
      const state = fresh({ incoming: [{ id: 4, from_email: 'old@example.com', to_email: 'nadia@example.com', keep_role: 'viewer', note: 'Moving to my work email', status: 'pending',
        desk: { display_name: 'Old Desk', firm: 'Old Firm' }, seats: 2, counts: { clients: 12, entries: 340, calls: 8, settlements: 20, prices: 1 } }] });
      const { ctx, page } = await open(state, 'overview');
      await page.waitForSelector('.wd-offer');
      const offer = await page.innerText('.wd-offer');
      assert.ok(/Old Desk/.test(offer) && /12 clients/.test(offer) && /340 ledger entries/.test(offer), 'the offer says whose desk and how much is in it');
      assert.ok(/added to it/.test(offer), 'an account with a desk is told the clients will be added to it');
      await page.click('[data-act=offer-accept]');
      await page.waitForSelector('#wd-modal[open]');
      assert.ok(!state.writes.some(x => /accept/.test(x.p)), 'accepting asks first');
      const ask = await page.innerText('#wd-modal .wd-mb');
      assert.ok(/2 other people .* lose access/.test(ask), 'the people the old owner let in are said to lose access');
      assert.ok(/old@example\.com keep viewer access/.test(ask) && /clients already on it/.test(ask), 'the seat asked for is spelled out');
      assert.equal(await page.isChecked('#wd-modal [name=keep]'), false, 'on a desk with clients of its own, the seat starts refused');
      await page.waitForTimeout(350);
      await page.screenshot({ path: `${output}/offer-confirm.png` });
      await page.click('#wd-modal [type=submit]');
      await page.waitForFunction(() => !document.querySelector('.wd-offer'));
      const w = state.writes.filter(x => /transfer\/4\/accept$/.test(x.p))[0];
      assert.deepEqual(w.body, { merge: true, keep: false }, 'on an account with a desk, accepting sends merge and refuses the seat unless ticked');
      await ctx.close();
    }
    {
      // Ticked, the seat is granted: what is sent is what the box says.
      const state = fresh({ desk: false, incoming: [{ id: 6, from_email: 'old@example.com', to_email: 'nadia@example.com', keep_role: 'partner', note: '', status: 'pending',
        desk: { display_name: 'Old Desk', firm: '' }, seats: 0, counts: { clients: 2, entries: 9, calls: 1, settlements: 0, prices: 0 } }] });
      const ctx = await browser.newContext({ viewport: { width: 1366, height: 900 } });
      await wire(ctx, state);
      const page = await ctx.newPage();
      page.on('pageerror', e => errors.push(`offer, keep: ${e.message}`));
      await page.goto(`${base}/wealth.html`);
      await page.waitForSelector('.wd-offer');
      await page.click('[data-act=offer-accept]');
      await page.waitForSelector('#wd-modal [name=keep]');
      assert.equal(await page.isChecked('#wd-modal [name=keep]'), true, 'on a plain move the seat the offer asked for starts ticked');
      assert.ok(/partner can add and change/i.test(await page.innerText('#wd-modal .wd-mb')), 'and says what a partner can do');
      await page.uncheck('#wd-modal [name=keep]');
      await page.click('#wd-modal [type=submit]');
      await page.waitForSelector('.wd-bar');
      assert.deepEqual(state.writes.filter(x => /transfer\/6\/accept$/.test(x.p))[0].body, { merge: false, keep: false });
      await ctx.close();
    }
    {
      // On an account with no desk, the offer is the first thing on the page.
      const state = fresh({ desk: false, incoming: [{ id: 5, from_email: 'old@example.com', to_email: 'nadia@example.com', keep_role: '', note: '', status: 'pending',
        desk: { display_name: 'Old Desk', firm: '' }, counts: { clients: 2, entries: 9, calls: 1, settlements: 0, prices: 0 } }] });
      const ctx = await browser.newContext({ viewport: { width: 1366, height: 900 } });
      await wire(ctx, state);
      const page = await ctx.newPage();
      page.on('pageerror', e => errors.push(`offer, no desk: ${e.message}`));
      await page.goto(`${base}/wealth.html`);
      await page.waitForSelector('.wd-offer');
      assert.ok(/becomes yours/.test(await page.innerText('.wd-offer')));
      await page.click('[data-act=offer-accept]');
      await page.click('#wd-modal [type=submit]');
      await page.waitForSelector('.wd-bar');
      assert.deepEqual(state.writes.filter(x => /transfer\/5\/accept$/.test(x.p))[0].body, { merge: false });
      await ctx.close();
    }

    // ── Somebody else's desk, as a viewer ──────────────────────────────
    {
      const state = fresh({ desk: false, desks: [{ owner_id: 42, display_name: 'Nadia Rahman', firm: 'Rahman Wealth', role: 'viewer', role_label: 'Viewer', owner_email: 'owner@example.com', clients: 5 }] });
      const { ctx, page } = await open(state, '');
      await page.waitForSelector('.wd-member');
      assert.ok(state.gets.some(g => g.p === '/wealth/book' && g.desk === '42'), 'the book is asked for with the desk it is about');
      assert.equal(await page.locator('.wd-bar [data-act=add-client]').count(), 0, 'a viewer has no Add client');
      assert.equal(await page.locator('.wd-bar [data-act=desk-share]').count(), 0, 'and cannot share somebody else\'s desk');
      assert.ok(/view only/i.test(await page.innerText('.wd-bar')), 'the bar says view only');
      // A write is refused before it leaves the browser.
      await page.click('.wd-tab[data-go=calls]');
      await page.waitForSelector('.wd-rec');
      await page.click('.wd-rec [data-act=close-rec]');
      await page.waitForSelector('#wd-modal[open]');
      await page.fill('#wd-modal [name=close_price]', '100');
      await page.click('#wd-modal [type=submit]');
      await page.waitForSelector('#wd-toast.on');
      assert.ok(/not change it/.test(await page.textContent('#wd-toast')));
      assert.equal(state.writes.length, 0, 'a viewer\'s change never leaves the browser');
      // The Desk tab is theirs to leave, not to edit.
      await page.click('.wd-tab[data-go=settings]');
      await page.waitForSelector('[data-act=leave-desk]');
      assert.equal(await page.locator('[data-form=desk]').count(), 0, 'no profile form on somebody else\'s desk');
      assert.equal(await page.locator('[data-act=del-desk]').count(), 0, 'and no way to close it');
      await page.waitForFunction(() => /Brought By Partner/.test(document.querySelector('[data-activity]').textContent));
      assert.ok(state.gets.some(g => g.p === '/wealth/activity' && g.desk === '42'), 'the trail is this desk\'s');
      await page.screenshot({ path: `${output}/viewer-desk.png`, fullPage: true });
      await ctx.close();
    }

    // ── Search, a goal, a client's Health and Tax ──────────────────────
    {
      const state = fresh();
      const ayesha = BOOK.clients.find(c => c.name === 'Ayesha Kapoor');
      const { ctx, page } = await open(state, 'overview');
      await page.click('.wv-extra > summary');
      await page.waitForSelector('.wd-glance');
      await page.keyboard.press('Control+k');
      await page.waitForSelector('#wd-pal[open]');
      await page.fill('#wd-pal-q', 'ayesha');
      assert.equal(await page.locator('#wd-pal-list li[data-pal]').count(), 1, 'search finds the one client by name');
      await page.keyboard.press('Enter');
      await page.waitForSelector('.wd-chero');
      assert.ok(page.url().endsWith('#client/' + ayesha.id), 'Enter opens their page');
      await page.screenshot({ path: `${output}/client.png`, fullPage: true });

      // Four tabs, no more; the goal is on the page.
      assert.deepEqual(await page.locator('[data-ctab]').evaluateAll(n => n.map(x => x.dataset.ctab)), ['holdings', 'ledger', 'fees', 'profile']);
      assert.ok((await page.innerText('#wd-view')).includes(ayesha.goal_view.name), 'their goal is on the page');

      // A goal is saved as typed.
      await page.click('.wd-goal [data-act=goal]');
      await page.waitForSelector('#wd-modal [name=goal_amount]');
      await page.fill('#wd-modal [name=goal_name]', 'A house');
      await page.fill('#wd-modal [name=goal_amount]', '1,50,00,000');
      await page.fill('#wd-modal [name=goal_by]', '2035-03-31');
      await page.click('#wd-modal [type=submit]');
      await page.waitForFunction(() => !document.querySelector('#wd-modal[open]'));
      const w = state.writes.filter(x => x.m === 'PUT' && x.p === '/wealth/clients/' + ayesha.id)[0];
      assert.deepEqual(w.body, { goal: { name: 'A house', amount: '15000000', by: '2035-03-31' } }, 'only the goal is sent, as typed');

      // Clients as a table: every client, one row each.
      await page.click('.wd-tab[data-go=clients]');
      await page.waitForSelector('.wd-cards .wd-card');
      await page.click('[data-act=layout][data-v=table]');
      await page.waitForSelector('#wd-cardgrid table');
      assert.equal(await page.locator('#wd-cardgrid tbody tr').count(), BOOK.clients.length);
      await clean(page, 'clients table');
      await page.click('#wd-cardgrid tbody tr');
      await page.waitForSelector('.wd-chero');
      await ctx.close();
    }

    // ── Commission: charged on what, billed how, and a profit congratulated ─
    {
      const state = fresh();
      // Ayesha here is on a plain share of profit: no hurdle, no fixed fee.
      state.book.clients.forEach(c => { if (c.name === 'Ayesha Kapoor') { c.phone = '98200 12345'; c.bookings.exact = true; } });
      const ayesha = state.book.clients.find(c => c.name === 'Ayesha Kapoor'), arjun = state.book.clients.find(c => c.name === 'Arjun Mehta');
      const { ctx, page } = await open(state, 'fees');
      await page.waitForSelector('.wd-money');
      await page.waitForTimeout(1300);                                   // the count-up
      const steps = await page.locator('.wd-step3 b').allInnerTexts();
      assert.deepEqual(steps.map(x => x.replace(/[^\d]/g, '')), [BOOK.totals.accrued, BOOK.totals.due, BOOK.totals.collected_fy].map(v => String(Math.round(v))),
        'earned, billed and received are the book\'s own three figures');
      const feed = [];
      BOOK.clients.forEach(c => c.bookings.rows.forEach(b => feed.push(b)));
      assert.equal(await page.locator('.wd-wins .wd-win').count(), Math.min(9, feed.length), 'a card for every sale');
      await clean(page, 'commission');
      await page.screenshot({ path: `${output}/commission.png`, fullPage: true });

      // Switching what commission is charged on asks first, then sends one term.
      await page.click('.wd-basis [data-v=realised]');
      await page.waitForSelector('#wd-modal[open]');
      assert.ok(!state.writes.some(x => x.p === '/wealth/terms/apply'), 'the switch asks first');
      assert.ok(new RegExp(BOOK.clients.length + ' clients').test(await page.innerText('#wd-modal .wd-mb')), 'and says how many clients it changes');
      await page.click('#wd-modal [type=submit]');
      await page.waitForFunction(() => document.querySelector('.wd-basis [data-v=realised]').classList.contains('on'));
      assert.deepEqual(state.writes.find(x => x.p === '/wealth/terms/apply').body, { terms: { basis: 'realised' } });
      assert.equal(await page.locator('.wd-tip2').count(), 0, 'on booked profit there is nothing on paper to warn about');

      // "Bill it" lists who has earned something, each one a tap from an invoice.
      await page.click('[data-act=bill-pick]');
      await page.waitForSelector('#wd-modal .wd-people li');
      assert.equal(await page.locator('#wd-modal .wd-people li').count(), BOOK.clients.filter(c => c.fee.total > 0.5).length);
      await page.click('#wd-modal .wd-people li [data-act=m-settle]');
      await page.waitForSelector('#wd-modal [name=as_of]');
      await page.click('#wd-modal [type=submit]');
      await page.waitForFunction(() => !document.querySelector('#wd-modal[open]'));
      assert.ok(state.writes.some(x => /\/settle$/.test(x.p)), 'billing sends the settlement');

      // A booking already on the desk can be congratulated from its card.
      const first = ayesha.bookings.rows[0];
      await page.click(`.wd-win [data-act=win][data-id="${ayesha.id}"]`);
      await page.waitForSelector('.wd-cheer');
      let msg = await page.inputValue('#wd-modal [data-wa-text]');
      assert.ok(msg.includes('Congratulations, Ayesha') && msg.includes('*' + first.symbol + '*'), 'the message is to this client, about this stock');
      assert.ok(msg.includes('Our fee (' + first.share_pct + '% of profit)') && msg.includes('You keep:'), 'with the fee and what they keep');
      let href = await page.getAttribute('#wd-modal [data-win-link]', 'href');
      assert.ok(href.startsWith('https://wa.me/919820012345?text='), 'it opens their own chat');
      await page.uncheck('#wd-modal [data-win=fee]');
      msg = await page.inputValue('#wd-modal [data-wa-text]');
      assert.ok(!/Our fee/.test(msg), 'unticked, the fee is left out');
      await page.fill('#wd-modal [data-wa-text]', 'Well done!');
      href = await page.getAttribute('#wd-modal [data-win-link]', 'href');
      assert.ok(href.endsWith('?text=' + encodeURIComponent('Well done!')), 'the link carries what was edited');
      await page.screenshot({ path: `${output}/congratulate.png` });
      await page.click('#wd-modal [data-close]');

      // A sale typed in at a profit opens the congratulation by itself.
      await page.evaluate(id => { location.hash = '#client/' + id; }, arjun.id);
      await page.waitForSelector('.wd-chero');
      await page.click('.wd-acts [data-act=add-event][data-kind=sell]');
      await page.waitForSelector('#wd-modal [name=symbol]');
      await page.fill('#wd-modal [name=symbol]', 'TITAN');
      await page.fill('#wd-modal [name=qty]', '10');
      await page.fill('#wd-modal [name=price]', '1500');
      await page.click('#wd-modal [type=submit]');
      await page.waitForSelector('.wd-cheer');
      const cheer = await page.innerText('.wd-cheer');
      assert.ok(/5,000/.test(cheer) && /TITAN/i.test(cheer), 'the profit of the sale just typed is on the card');
      // Arjun's terms have a hurdle, so the fee is not promised sale by sale.
      assert.equal(await page.isChecked('#wd-modal [data-win=fee]'), false, 'a hurdle client gets no per-sale fee line by default');
      assert.ok(!/Our fee/.test(await page.inputValue('#wd-modal [data-wa-text]')));
      assert.ok(/hurdle or a fixed fee/.test(await page.innerText('#wd-modal .wd-mb')), 'and the page says why');
      await ctx.close();
    }

    // ── A client's own view ─────────────────────────────────────────────
    {
      const mine = JSON.parse(JSON.stringify(BOOK.clients[0]));
      ['notes', 'tags', 'portal', 'alerts', 'errors', 'health', 'risk_fit', 'concentration'].forEach(k => delete mine[k]);
      const state = fresh({ desk: false, shared: [{ desk: { display_name: 'Nadia Rahman', firm: 'Rahman Wealth', reg_label: '', reg_short: 'SEBI PMS', registration: 'INP000000000' }, client: mine }] });
      const ctx = await browser.newContext({ viewport: { width: 1366, height: 900 } });
      await wire(ctx, state);
      const page = await ctx.newPage();
      page.on('pageerror', e => errors.push(`portal: ${e.message}`));
      await page.goto(`${base}/wealth.html`);
      await page.waitForSelector('.wd-chero');
      assert.equal(await page.locator('.wd-goal [data-act=goal]').count(), 0, 'a client cannot change their goal');
      await page.click('[data-ctab=fees]');
      await page.waitForSelector('.wd-receipt');
      assert.equal(await page.locator('[data-act=win], [data-act=settle]').count(), 0, 'and has no buttons on their fees');
      await clean(page, 'portal fees');
      await ctx.close();
    }

    // ── A phone fits ───────────────────────────────────────────────────
    {
      const state = fresh();
      const { ctx, page } = await open(state, 'overview', { width: 390, height: 844 });
      for (const h of ['overview', 'insights', 'client/1', 'client/1/fees', 'fees', 'settings']) {
        await page.evaluate(x => { location.hash = '#' + x; }, h);
        await page.waitForTimeout(350);
        await noSideways(page, h);
      }
      await page.click('[data-act=desk-share]');
      await page.waitForSelector('.wd-people li');
      await noSideways(page, 'share window');
      await page.screenshot({ path: `${output}/phone-share.png` });
      await ctx.close();
    }

    assert.deepEqual(errors, [], 'no script errors');
    console.log('wealth desk plus: insights, ideas, losses to book, commission, congratulations, sharing, moving, backup, offers, a viewer\'s desk, search, goals, a client\'s view and a phone all pass');
  } finally {
    await browser.close();
    server.close();
  }
})().catch(e => { console.error(e); process.exit(1); });
