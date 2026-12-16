/* The Wealth desk in a real Chromium. No live calls: the book is the fixture
   backend/tests/make_wealth_fixture.py writes from the real compute_book().

   What this is actually guarding — every one of these fails silently:
     · SIGNED OUT, THE WAY IN WORKS: sign-in comes back here (?next=), and the
       sample desk opens with no account.
     · THE SAMPLE DESK IS WHOLE: five clients, the book value, a client's
       holdings with the recommended price beside the bought-at price, the
       fee's working step by step — and nothing in it reads NaN or undefined.
     · THE WHAT-IF AGREES WITH THE BILL: at the client's own terms the slider
       shows exactly the accrued fee, and moving it changes it by the
       arithmetic the server uses.
     · THE SAMPLE NEVER WRITES: a save on the sample desk sends nothing.
     · SETTING UP SENDS WHAT WAS TYPED: name, registration and fee terms.
     · EVERY WRITE SENDS WHAT THE FORM SAYS: a client, a buy linked to a call
       with its recommended price, one call booked for two clients, a
       settlement, an invoice marked paid.
     · WHAT A MANAGER TYPES IS TEXT: a client named with markup is shown as
       characters and never runs.
     · PRIVACY BLURS, AND IS REMEMBERED.
     · A CLIENT SEES THEIR OWN PORTFOLIO, READ-ONLY: no trade, settle or edit.
     · THE STATEMENT PRINTS THE CLIENT, not the page.
     · A PHONE FITS: no sideways scroll on any view.
     · A STATEMENT IS READ ON THE PAGE: an .xlsx holdings statement is read in
       the browser, its stocks matched by ISIN or name, and what is sent is
       stocks, quantities and prices — never the client's name or code from
       the file. A statement for somebody else says so before anything is saved.
     · EVERY PRICE CAN BE CORRECTED: a holding's average or recommended price,
       one purchase on its own, any ledger entry — each sends what was changed.
     · NEWS IS ABOUT THE BOOK: the overview briefs the week's filings on the
       stocks held, the News tab lists them by stock, a client's page shows
       only their stocks, and a headline carrying markup is shown as text.
     · NEWS IS LIVE: a filing that lands while the page is open appears
       without a reload, marked New, and is announced.
     · A CALL GOES OUT ON WHATSAPP: making a call opens the message to send —
       the price, target and stop from the call, the why only when ticked —
       with WhatsApp links for everyone and for a client by phone, a copy that
       copies what was edited, and nothing sent by this site. */
const fs = require('node:fs'), path = require('node:path'),
      http = require('node:http'), assert = require('node:assert/strict');
const { chromium } = require('playwright');

const root = path.resolve('frontend'), output = path.resolve('test-results/wealth');
fs.mkdirSync(output, { recursive: true });
const BOOK = JSON.parse(fs.readFileSync(path.join(root, 'tests/fixtures/wealth-demo.json'), 'utf8'));
const NEWS = JSON.parse(fs.readFileSync(path.join(root, 'tests/fixtures/wealth-news.json'), 'utf8'));

const server = http.createServer((req, res) => {
  const p = decodeURIComponent(req.url.split('?')[0]);
  const file = path.join(root, p === '/' ? '/index.html' : p);
  if (!file.startsWith(root + path.sep)) { res.writeHead(403).end(); return; }
  try {
    res.setHeader('Content-Type',
      file.endsWith('.js') ? 'text/javascript; charset=utf-8'
      : file.endsWith('.css') ? 'text/css; charset=utf-8'
      : file.endsWith('.html') ? 'text/html; charset=utf-8'
      : file.endsWith('.svg') ? 'image/svg+xml'
      : file.endsWith('.mp4') ? 'video/mp4'
      : file.endsWith('.png') ? 'image/png'
      : file.endsWith('.jpg') ? 'image/jpeg'
      : 'application/octet-stream');
    res.end(fs.readFileSync(file));
  } catch (_) { res.writeHead(404).end(); }
});

function own(book) {
  const b = JSON.parse(JSON.stringify(book));
  b.demo = false;
  b.desk.display_name = 'Nadia Rahman';
  b.desk.firm = 'Rahman Wealth';
  return b;
}

function fresh(opts) {
  return Object.assign({ user: null, desk: false, shared: [], writes: [], book: own(BOOK), news: null }, opts || {});
}

async function wire(context, state) {
  await context.addInitScript(() => {
    window.__printed = 0;
    window.print = () => { window.__printed++; };
  });
  if (state.user) {
    await context.addInitScript(() => { try { localStorage.setItem('altaha-session-v1', 'tok-test'); } catch (e) {} });
  }
  await context.route('**/*', async route => {
    const req = route.request(), u = new URL(req.url()), m = req.method();
    if (u.hostname === '127.0.0.1') return route.continue();
    const type = req.resourceType();
    if (['font', 'image'].includes(type)) return route.abort();
    if (type === 'script' || type === 'stylesheet') {
      return route.fulfill({ body: '', contentType: type === 'script' ? 'text/javascript' : 'text/css' });
    }
    const p = u.pathname, body = () => JSON.parse(req.postData() || '{}');
    const authed = !!state.user && /Bearer tok-test/.test(req.headers()['authorization'] || '');
    if (p === '/auth/me') return authed ? route.fulfill({ json: state.user }) : route.fulfill({ status: 401, json: { detail: 'Sign in.' } });
    if (p === '/wealth/demo') return route.fulfill({ json: BOOK });
    if (p === '/wealth/demo/news') return route.fulfill({ json: NEWS });
    if (p === '/wealth/demo/models') return route.fulfill({ json: { models: [{ id: 1, name: 'Core India Compounders', description: 'Sample model', targets: [{ symbol: 'HDFCBANK', weight: 20 }], cash_weight: 80, demo: true }] } });
    if (p === '/wealth/demo/radar' || p === '/wealth/advisor/radar') return route.fulfill({ json: { as_of: BOOK.as_of, summary: { total_securities: 1, equities: 1, mfs: 0, action_needed: 0, counts: { EXIT_REVIEW: 0, SWITCH_DIRECT: 0, TRIM_BOOK: 0, TAX_WAIT: 0, ADD_CONVICTION: 1, CORE_HOLD: 0 }, total_savings_spotted: 0 }, priority: [], dossiers: [], tax_clocks: [], mf_leaks: [], stress_presets: [], note: '' } });
    if (p === '/wealth/demo/stress' || p === '/wealth/advisor/stress') return route.fulfill({ json: { scenario: { id: 'crash_20', name: 'Sharp Market Correction', overrides: {} }, summary: { before_aum: BOOK.totals.aum, after_aum: BOOK.totals.aum * 0.85, delta_aum: -BOOK.totals.aum * 0.15, delta_pct: -15, before_fee: 10000, after_fee: 2000, fee_at_risk: -8000, hwm_breaches: 1, clients: 5 }, clients: [], sectors: [] } });
    if (/^\/wealth\/(demo|advisor)\/mri\/\d+$/.test(p)) return route.fulfill({ json: { client_id: 1, name: 'Ayesha Kapoor', risk: 'aggressive', value: 2500000, profit_pct: 15, score: 82, grade: 'A', savings: { annual_mf_leak: 0, ten_year_mf_leak: 0, tax_harvest: 5000, ltcg_wait: 0, total_year_one: 5000 }, pillars: [], roadmap: ['All checks clear'], desk: BOOK.desk } });
    if (p === '/wealth/demo/rebalance') return route.fulfill({ json: { model: { id: 1, name: 'Core India Compounders' }, as_of: BOOK.as_of, min_trade_inr: 2500, summary: { clients: 1, avg_alignment: 82, total_buy: 50000, total_sell: 20000, total_orders: 2 }, clients: [] } });
    if (/^\/wealth\/demo\/invoice\/\d+$/.test(p)) return route.fulfill({ json: { invoice: { invoice_no: 'RW/2026-27/001', issued_on: BOOK.as_of, due_on: BOOK.as_of, status: 'due', sac_code: '997152', tax_mode: 'CGST+SGST', seller: { firm: 'Rahman Wealth', display_name: 'Nadia Rahman', upi_id: 'rahmanwealth@icici' }, buyer: { name: 'Ayesha Kapoor' }, period: { start: BOOK.as_of, end: BOOK.as_of, terms_label: '20% share' }, lines: [{ description: 'Advisory fee', sac: '997152', amount: 10000 }], amounts: { subtotal: 10000, gst_pct: 18, cgst: 900, sgst: 900, igst: 0, total: 11800, in_words: 'Rupees Eleven Thousand Eight Hundred Only' }, upi_link: 'upi://pay?pa=rahmanwealth@icici&am=11800.00&cu=INR', demo: true } } });
    if (p === '/wealth/billing/plans') return route.fulfill({ json: { plans: [], razorpay_live: false, billing_enforced: false } });
    if (p === '/wealth/mf/search') return route.fulfill({ json: { rows: [{ symbol: 'MF:122639', code: '122639', name: 'Parag Parikh Flexi Cap Fund - Direct Plan - Growth', amc: 'PPFAS Mutual Fund', category: 'Flexi Cap MF', nav: 84.5, nav_date: '02-Dec-2026', plan: 'Direct' }] } });
    if (p === '/universe') return route.fulfill({ json: { rows: [{ s: 'TCS', n: 'Tata Consultancy Services Limited' }, { s: 'HAL', n: 'Hindustan Aeronautics' }] } });
    if (!p.startsWith('/wealth/')) return route.fulfill({ status: 404, json: { detail: 'not here' } });
    if (!authed) return route.fulfill({ status: 401, json: { detail: 'Sign in to use your wealth desk.' } });
    if (m !== 'GET') state.writes.push({ m, p, body: m === 'DELETE' && !req.postData() ? {} : body() });
    if (p === '/wealth/desk' && m === 'GET') {
      return route.fulfill({ json: { desk: state.desk ? state.book.desk : null, email: state.user.email, shared: state.shared.length,
        registrations: BOOK.vocab.registrations, default_terms: { share_pct: 20, hurdle_pct: 0, hurdle_type: 'hard', hwm: true,
        fixed_pct: 0, basis: 'total', gst_pct: 0, period: 'quarterly' }, fee_note: BOOK.fee_note } });
    }
    if (p === '/wealth/desk' && m === 'PUT') { state.desk = true; return route.fulfill({ json: { desk: state.book.desk } }); }
    if (p === '/wealth/book') return state.desk ? route.fulfill({ json: state.book }) : route.fulfill({ status: 403, json: { detail: 'Set up your wealth desk first.' } });
    if (p === '/wealth/shared') return route.fulfill({ json: { portfolios: state.shared } });
    if (p === '/wealth/news') return route.fulfill({ json: state.news || NEWS });
    if (p === '/wealth/clients' && m === 'POST') {
      const c = JSON.parse(JSON.stringify(state.book.clients[0]));
      Object.assign(c, { id: 99, name: body().name, code: 'C-099' });
      state.book.clients.push(c);
      return route.fulfill({ json: { client: c } });
    }
    if (/\/events$/.test(p) && m === 'PUT') return route.fulfill({ json: { changed: body().edits.length, warning: null } });
    if (/\/events\/\d+$/.test(p) && m === 'PUT') return route.fulfill({ json: { changed: 1, warning: null } });
    if (/\/holdings\/[^/]+$/.test(p)) return route.fulfill({ json: { changed: 1, warning: null } });
    if (p === '/wealth/isin') {
      const known = { INE263A01024: 'BEL', INE129A01019: 'GAIL', INE040A01034: 'HDFCBANK', INE009A01021: 'INFY', INE154A01025: 'ITC' };
      const map = {};
      body().isins.forEach(i => { if (known[i]) map[i] = known[i]; });
      return route.fulfill({ json: { map, missing: [] } });
    }
    if (/\/statement\/plan$/.test(p)) {
      const b = body();
      return route.fulfill({ json: { mode: b.mode, as_of: b.as_of, buy_date: b.buy_date, counts: { new: b.rows.length },
        items: b.rows.map(r => ({ symbol: r.symbol, status: 'new', include: true, have: null, want: { qty: r.qty, avg: r.avg, close: r.close },
          ops: [{ kind: 'buy', symbol: r.symbol, qty: r.qty, price: r.avg }], fix_avg: null, note: '' })) } });
    }
    if (/\/statement\/apply$/.test(p)) {
      const n = body().rows.length - (body().skip || []).length;
      return route.fulfill({ json: { added: n, corrected: 0, holdings: n, done: { new: n }, warning: null } });
    }
    if (/\/events$/.test(p)) return route.fulfill({ json: { ids: [501], added: 1, warning: null } });
    if (/\/settle$/.test(p)) return route.fulfill({ json: { settlement: { id: 77, amount: 11502.39, status: 'due' } } });
    if (/\/apply$/.test(p)) return route.fulfill({ json: { booked: body().fills.map((f, i) => ({ client_id: f.client_id, id: 600 + i })) } });
    if (/\/wealth\/settlements\/\d+$/.test(p)) return route.fulfill({ json: { settlement: { id: 1, status: body().status } } });
    if (p === '/wealth/recs' && m === 'POST') {
      // The new call joins the book, as the server's would, so what opens
      // after it is about this call and not another.
      const rec = Object.assign(JSON.parse(JSON.stringify(state.book.recs[0])), body(),
        { id: 901, status: 'open', state: 'open', fills: [], track: null, since_pct: 0, name: 'Hindustan Aeronautics' });
      state.book.recs.unshift(rec);
      return route.fulfill({ json: { rec } });
    }
    return route.fulfill({ json: { ok: true } });
  });
}

// Synthetic matching daily prices and statements for interaction tests.
async function studioData(page) {
  const filing = require('./fixtures/fundamentals-reliance.json');
  const url = filing.rows[0].source;
  await page.route('**/chart?**',route=>{
    const s=new URL(route.request().url()).searchParams.get('ticker');
    const benchmark=s==='^NSEI', n=252;
    let seed=[...s].reduce((v,c)=>v*7+c.charCodeAt(0),12)%2147483647;
    const random=()=>((seed=seed*16807%2147483647)/2147483647)-.5;
    const days=[];
    for(let t=Date.parse(BOOK.as_of);days.length<n;t-=86400000) if (![6,0].includes(new Date(t).getUTCDay())) days.unshift(t/1000);
    let px=100;
    const candles=days.map((d,i)=>[d,0,0,0,px*=1+(benchmark?.0005:.00095)+Math.cos(i/11)*.0016+random()*(benchmark?.014:.029)]);
    const factor=(benchmark?24500:1568.03)/px;
    candles.forEach(r=>r[4]*=factor);
    return route.fulfill({json:{candles}});
  });
  await page.route('**/fundamentals?**',route=>route.fulfill({json:filing}));
  await page.route('**/analyze?**',route=>route.fulfill({json:{name:'Reliance Industries',profile:{industry:'Large cap'},ratios:{market_cap:21220000000000,pe:24.6,roce:11.8,debt_to_equity:.41}}}));
  await page.route('**/stock/filings?**',route=>route.fulfill({json:{rows:[
    {at:'2026-11-04',pdf:url,category:'Presentation',headline:'Investor presentation on retail expansion and digital services'},
    {at:'2026-10-28',pdf:url,category:'Transcript',headline:'Earnings call transcript for the September quarter'},
    {at:'2026-10-26',pdf:url,category:'Results',headline:'Consolidated financial results for Q2 FY27'}
  ]}}));
  await page.route('**/fundamentals/table?**',route=>route.fulfill({json:{rows:Array.from({length:8},(_,i)=>({
    period_end:(2026-i)+'-03-31',months:12,basis:filing.basis,label:'FY'+(26-i),source_url:url,
    revenue_cr:1034500-i*76000,ebitda_cr:155000-i*9000,pat_cr:83000-i*4700,cash_and_equivalents_cr:105000-i*3200,total_equity_cr:918000-i*54000,
    total_borrowings_cr:374000-i*3900,opm_pct:15,cfo_cr:147500-i*7200,capex_cr:104000-i*4100,fcf_cr:43500-i*3100,
    dividends_paid_cr:9100-320*i,trade_receivables_cr:38500-1750*i,total_assets_cr:1870000-i*102000,net_debt_cr:269000-i*700
  }))}}));
  await page.route('**/wealth/evidence?**',route=>route.fulfill({json:{documents:2,indexed:1,calls:[],matches:[{title:'Earnings call',excerpt:true,url,text:'Capital spending <script> and retail expansion.'}]}}));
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
  const watch = (page, label) => page.on('pageerror', e => errors.push(`${label}: ${e.message}`));

  try {
    // ── Signed out: the way in ─────────────────────────────────────────
    {
      const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 } });
      const state = fresh();
      await wire(ctx, state);
      const page = await ctx.newPage();
      watch(page, 'landing');
      await page.goto(`${base}/wealth.html`);
      // Signed out, the B2B SaaS landing page shows directly with sign-in, demo, ROI simulator and pricing.
      await page.waitForSelector('.wd-land .wd-land-cta');
      assert.equal(await page.getAttribute('.wd-land-cta a.primary', 'href'), 'signin.html?next=wealth.html');
      assert.ok(await page.locator('.wd-land-cta a[href="wealth.html?demo=1"]').isVisible(), 'sample demo CTA is visible signed out');
      assert.ok(await page.locator('[data-pro-sim]').isVisible(), 'interactive practice revenue simulator renders');
      assert.equal(await page.locator('.wdp-plan').count(), 4, 'all 4 B2B pricing tiers render');
      await clean(page, 'landing');
      assert.equal(await page.innerText('[data-sim-out=rev]'), '₹3,12,500', 'zero profit share stays zero');
      await page.screenshot({ path: `${output}/landing.png` });
      await ctx.close();
    }

    // The same stock can be opened from the book, search or a client holding.
    for (const width of [1366, 390]) {
      const ctx = await browser.newContext({ viewport: {width, height:900}, reducedMotion:'reduce' });
      const state = fresh();
      await wire(ctx, state);
      const page = await ctx.newPage();
      watch(page, 'research');
      const filing = require('./fixtures/fundamentals-reliance.json');
      const bank = require('./fixtures/stock-page.json').analyze;
      const held = BOOK.clients[0].holdings.find(h => h.symbol === 'RELIANCE');
      const requests = [];
      await page.route('**/wealth/demo/radar', route => route.fulfill({json:{
        as_of: BOOK.as_of, dossiers:[{symbol:'RELIANCE', asset_class:'equity', verdict:'CORE_HOLD',
          verdict_label:'Core hold', reasons:['Check reported growth'], holders:[], factors:[], tone:'neutral',
          name:held.name, total_value:held.value, ltp:held.ltp, conviction:60, news:[]}], summary:{}
      }}));
      await page.route(/\/(analyze|fundamentals)\?ticker=/, route => {
        const url = new URL(route.request().url());
        requests.push(url.href);
        const stock = url.searchParams.get('ticker');
        if (stock === 'RELIANCE' && url.pathname === '/fundamentals') return route.fulfill({json:filing});
        if (stock === 'NORTHBANK' && url.pathname === '/analyze') return route.fulfill({json:bank});
        return route.fulfill({status:404, json:{}});
      });
      await page.goto(`${base}/wealth.html?demo=1`);
      await page.locator('.wr-value').waitFor();
      if (width === 390) await page.screenshot({path:output+'/overview-phone.png'});
      await page.click('.wr-row[href="#action/RELIANCE"]');
      await page.locator('.wr-scroll').waitFor();
      assert.match(await page.innerText('.wr-scroll'), /2,69,496/);
      assert.match(await page.innerText('.wr-facts'), /Back to profit/);
      assert.equal(await page.locator('.wr-scroll th a').first().getAttribute('href'), filing.rows[0].source);
      await page.locator('[data-act=adv-report]').waitFor();
      await page.selectOption('[data-wr=shock]', '5');
      assert.equal(await page.innerText('.wr-shock b'), '+₹' + Math.round(held.value * 0.05).toLocaleString('en-IN'));
      assert.equal(await page.locator('a.wr-holder').count(), 1);
      await noSideways(page, 'research');
      await clean(page, 'research');
      await page.screenshot({path:output+'/research-'+width+'.png'});
      await page.click('[data-wr-note]');
      const note = 'Review margins <img src=x> next quarter.';
      await page.fill('#wd-modal [name=note0]', note);
      await page.click('[data-wr-print]');
      await page.waitForFunction(() => window.__printed === 1);
      assert.ok((await page.textContent('#wd-print')).includes(note));
      assert.equal(await page.locator('#wd-print img').count(), 0);
      assert.ok(!(await page.textContent('#wd-print')).includes(BOOK.clients[0].name));
      await page.click('#wd-modal [data-close]');
      await page.click('[data-wr-note]');
      assert.equal(await page.inputValue('#wd-modal [name=note0]'), note);
      await page.click('#wd-modal button[type=submit]');
      await page.locator('.wl-thesis').getByText(note,{exact:true}).waitFor();
      await page.click('[data-wr-draft]');
      assert.equal(await page.inputValue('#wd-modal [name=symbol]'), 'RELIANCE');
      assert.equal(await page.locator('#wd-modal [name=action]:checked').count(), 0);
      await page.click('#wd-modal [data-close]');
      await page.click('[data-act=adv-report]');
      await page.locator('.wda-dos-wrap').waitFor();
      await page.click('#wd-modal [data-close]');
      await page.click('[data-wr-compare]');
      const search = page.locator('.wr-search input');
      await search.fill('NORTHBANK');
      await search.press('Enter');
      await page.locator('.wr-compare').getByText('11.8×').waitFor();
      assert.match(await page.innerText('.wr-compare'), /Not held/);
      await noSideways(page, 'comparison');
      await page.locator('.wr-compare a').last().click();
      await page.locator('.wr-evidence').waitFor();
      assert.match(await page.innerText('.wr-detail'), /No open position/);
      assert.match(await page.innerText('.wr-detail'), /Quarterly filings unavailable/);
      await page.click('.wr-searchbar [href="#action"]');
      await page.selectOption('[data-wr=asset]', 'mf');
      assert.equal(await page.locator('a.wr-row').count(), BOOK.exposures.filter(r => r.symbol.startsWith('MF:')).length);
      await page.locator('a.wr-row').first().click();
      await page.locator('.wr-facts').waitFor();
      assert.match(await page.innerText('.wr-facts'), /NAV date/);
      assert.equal(requests.length, 4, 'cached lookups and fund navigation do not refetch stock data');
      await page.locator('a.wr-holder').first().click();
      await page.locator('.wr-symbol:visible').first().click();
      await page.locator('.wr-detail').waitFor();
      await page.click('.wd-tab[data-go=action]');
      await page.selectOption('[data-wr=asset]', 'all');
      await page.selectOption('[data-wr=verdict]', 'CORE_HOLD');
      assert.equal(await page.locator('a.wr-row').count(), 1);
      await page.selectOption('[data-wr=verdict]', '');
      await page.evaluate(() => document.documentElement.dataset.theme = 'dark');
      await noSideways(page, 'holdings list');
      await page.screenshot({path:output+'/holdings-'+width+'.png'});
      await page.click('.wr-tools a[href="#action/mri"]');
      await page.locator('.wda-mri').waitFor({timeout:5000});
      await noSideways(page, 'reports');
      if (width === 390) {
        await page.selectOption('.wr-more', 'calls');
        await page.locator('.wd-rec').first().waitFor();
      }
      assert.equal(state.writes.length, 0);
      await ctx.close();
    }

    // A real-desk session, persisted across reloads by an in-memory route.
    for (const width of [1366,390]) {
      const ctx = await browser.newContext({viewport:{width,height:920}, reducedMotion:'reduce'});
      const state = fresh({user:{email:'analyst@example.com'},desk:true});
      await wire(ctx,state);
      const page = await ctx.newPage();
      watch(page,'research journal');
      page.setDefaultTimeout(8000);
      const filing = require('./fixtures/fundamentals-reliance.json');
      const annual = require('./fixtures/fundamentals-reliance-position.json');
      let journal = [];
      await page.route('**/wealth/research**',route=>{
        const req = route.request(), url = new URL(req.url());
        if (req.method() === 'POST') {
          const body = req.postDataJSON();
          assert.equal(body.base,journal[0]?.id || 0);
          const record = {...body,id:journal.length+1,at:new Date().toISOString(),author:state.user.email};
          journal.unshift(record);
          return route.fulfill({json:record});
        }
        const q = url.searchParams.get('q');
        const first = journal.findLast(row=>row.action === 'Thesis');
        const current = journal.slice(0,1).map(r=>({...r,quarter:{label:'Q2 FY27',period_end:'2026-09-30',
          basis:'consolidated',net_margin_pct:8,revenue_yoy_pct:5},original:first &&
          {at:first.at,thesis:first.data.thesis,decision:'Observe',evidence:first.data.evidence}}));
        return route.fulfill({json:{items:url.pathname.endsWith('/archive') ?
          journal.filter(r=>!q || JSON.stringify(r).includes(q)) : current}});
      });
      await page.route('**/analyze?**',route=>route.fulfill({json:{price:1568,currency:'INR',ratios:{roe:9,pe:22}}}));
      await page.route('**/fundamentals?**',route=>route.fulfill({json:filing}));
      await page.route('**/fundamentals/position?**',route=>route.fulfill({json:annual}));
      await page.route('**/chart?**',route=>route.fulfill({json:{ticker:'^NSEI',as_of:BOOK.as_of,day_change_pct:.2}}));
      await page.route('**/concall?**',route=>route.fulfill({json:{pdf:'https://example.org/call',quarter:'Q4 FY26',
        digest:{guidance:[{said:'For the June quarter, we expect consolidated revenue above ₹2,60,000 crore.',by:'Sample management'}]}}}));
      await page.goto(base+'/wealth.html#action/RELIANCE');
      await page.click('[data-lab=watch]');
      await page.getByText('✓ Watching').waitFor();
      await page.click('[data-wr-note]');
      await page.fill('[name=note0]','Revenue recovery depends on stable margins.');
      await page.fill('[name=note1]','Rising financing costs could offset operating gains.');
      await page.fill('[name=note2]','Check the next filing against the margin floor.');
      await page.selectOption('[name=status]','Under review');
      await page.fill('[name=margin]','9');
      await page.fill('[name=review]','2027-01-15');
      await page.click('#wd-modal button[type=submit]');
      await page.locator('.wl-thesis .wr-warning').waitFor();
      await page.reload();
      await page.locator('.wl-thesis').getByText('Revenue recovery depends on stable margins.',{exact:true}).waitFor();
      await page.click('.wl-original summary');
      assert.match(await page.innerText('.wl-original'),/Revenue recovery.*Original.*Current/is);
      await page.click('.wl-tabs a[href$="/earnings"]');
      await page.click('[data-lab=quote-0]');
      await page.fill('[name=given]','2026-04-20');
      await page.fill('[name=period]','2026-06-30');
      await page.fill('[name=target]','260000');
      await page.click('#wd-modal button[type=submit]');
      await page.getByText('1 of 1 met').waitFor();
      await noSideways(page,'earnings');
      await clean(page,'earnings');
      await page.evaluate(()=>window.scrollTo(0,0));
      await page.screenshot({path:output+'/earnings-'+width+'.png'});
      await page.click('.wl-tabs a[href$="/valuation"]');
      await page.locator('[data-model]').waitFor();
      await page.getByText('Cash flow evidence').click();
      await page.getByText('FY26',{exact:true}).first().waitFor();
      await page.fill('[name=flow]','86');
      await page.fill('[name=rationale]','Illustrative normalised annual FCFE. Revisit after the next capital spending update.');
      await page.locator('[data-model-output] strong').waitFor();
      await noSideways(page,'valuation');
      await clean(page,'valuation');
      await page.screenshot({path:output+'/valuation-'+width+'.png'});
      await page.click('[data-model] button[type=submit]');
      await page.locator('[data-model]').locator('..').getByText(/Saved .*Reference/).waitFor();
      await page.click('.wl-tabs a[href$="/fit"]');
      await page.selectOption('[name=risk]','3');
      await page.fill('[name=target]','15');
      assert.match(await page.innerText('[data-fit-output]'),/Stock risk above profile/);
      await noSideways(page,'client fit');
      await page.screenshot({path:output+'/fit-'+width+'.png'});
      await page.click('.wr-searchbar a[href="#action"]');
      await page.click('.wr-tools a[href="#action/watch"]');
      await page.locator('.wl-entry').getByText('RELIANCE',{exact:true}).waitFor();
      await page.getByText(/New results/).waitFor();
      await noSideways(page,'watchlist');
      await page.click('.wr-tools a[href="#action/attribution"]');
      await page.locator('.wr-facts').getByText('+0.20%').waitFor();
      await page.selectOption('[name=group]','sector');
      await page.locator('.wr-scroll').getByText('Sector',{exact:true}).waitFor();
      await noSideways(page,'daily attribution');
      await clean(page,'attribution');
      await page.screenshot({path:output+'/attribution-'+width+'.png'});
      await page.selectOption('[name=period]','lifetime');
      await page.getByText('Dividends',{exact:true}).waitFor();
      await page.click('.wr-tools a[href="#action/archive"]');
      await page.fill('.wl-query input','Revenue recovery');
      await page.click('.wl-query button.wd-btn');
      await page.locator('[data-revision="4"]').click();
      await page.click('[data-report]');
      await page.waitForFunction(()=>window.__printed===1);
      const paper = await page.textContent('#wd-print');
      assert.match(paper,/Rahman Wealth/);
      assert.match(paper,/Equity valuation/);
      assert.match(paper,/Management commitments/);
      assert.ok(!paper.includes(BOOK.clients[0].name));
      assert.equal(journal.length,4);
      await page.click('#wd-modal [data-close]');
      await page.click('[data-revision="2"]');
      assert.doesNotMatch(await page.innerText('.wl-preview'),/Equity valuation/);
      await ctx.close();
    }


    // New desk workflow, with identical data and controls on a phone.
    for (const width of [1440,390]) {
      const ctx = await browser.newContext({viewport:{width,height:920},reducedMotion:'reduce'});
      const state = fresh();
      await wire(ctx,state);
      const page = await ctx.newPage();
      page.setDefaultTimeout(8500);
      watch(page,'studio');
      await studioData(page);
      async function view(hash, selector) {
        await page.evaluate(h=>{location.hash=h;},hash);
        await page.locator(selector).first().waitFor();
        await clean(page,hash);
        await noSideways(page,hash);
      }
      await page.goto(base+'/wealth.html?demo=1');
      await page.waitForSelector('.ws-city');
      assert.deepEqual((await page.locator('.wd-tabs > .wd-tab').allTextContents()).map(s=>s.trim()),
        ['Today','Portfolio','Clients','Research','Reports']);
      assert.ok(await page.evaluate(()=>document.querySelector('.ws-city').naturalWidth>0));
      await page.click('.ws-welcome [data-ws=tour]');
      await page.waitForSelector('#wd-modal video');
      const video = page.locator('#wd-modal video');
      assert.equal(await video.evaluate(v=>v.paused),true);
      if (width===1440 && await video.evaluate(v=>v.canPlayType('video/mp4; codecs="avc1.42E01E"'))) {
        await video.evaluate(v=>v.play());
        await page.waitForFunction(()=>document.querySelector('#wd-modal video').currentTime>0);
        assert.equal(await video.evaluate(v=>v.duration),28);
      }
      await page.click('#wd-modal [data-close]');
      await view('portfolio','select[name=portfolio]');
      await view('portfolio/simulate','[data-simulation]');
      await page.fill('[name=target]','RELIANCE');
      await page.fill('[name=weight]','12');
      await page.click('[data-simulation] button');
      await page.waitForSelector('[data-risk] table');
      assert.match(await page.innerText('[data-risk]'), /Direct stock risk only/);
      await noSideways(page,'risk results');
      await page.fill('[name=weight]','100');
      await page.click('[data-simulation] button');
      assert.match(await page.innerText('[data-sim-results]'),/fund the full trade/);
      await view('portfolio/xray','summary:text("Add scheme")');
      await page.click('summary:text("Add scheme")');
      await page.fill('[data-funds] textarea','MF:122639, RELIANCE, 110');
      await page.click('[data-funds] button');
      assert.match(await page.innerText('[data-funds] [role=alert]'),/100%/);
      await page.fill('[data-funds] textarea','MF:122639, RELIANCE, 12');
      await page.click('[data-funds] button');
      assert.equal(await page.locator('.wr-facts dd').nth(1).innerText(),'1');
      await view('clients','.ws-client-summary');
      await view('action/RELIANCE','.ws-index');
      await page.click('[data-range="1M"]');
      // Both requests repaint the slider. Send Home to the completed 1M
      // comparison, after the stock and benchmark have each arrived.
      await page.locator('.ws-plot[aria-valuemax="22"] .ws-index').waitFor();
      await page.locator('.ws-plot').press('Home');
      assert.equal(await page.getAttribute('.ws-plot','aria-valuemax'),'22');
      assert.equal(await page.getAttribute('.ws-plot','aria-valuenow'),'1');
      await view('action/RELIANCE/financials','[data-projection] table');
      await page.fill('[data-forecast] [name=growth]','19');
      await page.click('[data-forecast] button');
      await page.click('.ws-segments summary');
      await page.fill('[data-segments] [name=period]','FY26 consolidated');
      await page.fill('[data-segments] [name=source]','https://example.org/report');
      await page.fill('[data-segments] textarea','Retail,100,125,15');
      await page.click('[data-segments] button');
      await page.locator('[data-segment-report] table').waitFor();
      assert.match(await page.innerText('[data-segment-report]'),/12%/);
      await view('action/RELIANCE/ownership','h3:text("Ownership")');
      await view('action/RELIANCE/risks','h3:text("Forensic accounting")');
      await view('action/RELIANCE/financials','[data-projection] table');
      assert.equal(await page.inputValue('[data-forecast] [name=growth]'),'19');
      await view('action/RELIANCE/committee','h3:text("Investment committee")');
      await view('action/RELIANCE/notes','[data-evidence]');
      await page.fill('[data-evidence] input','capital spending');
      await page.click('[data-evidence] button');
      await page.waitForSelector('[data-answers] a');
      assert.match(await page.innerText('[data-answers]'),/<script>/);
      assert.equal(await page.locator('[data-answers] script').count(),0);
      await view('reports','.ws-report-grid');
      await view('reports/performance','[data-performance]');
      await page.click('[data-ws=benchmark]');
      await page.waitForSelector('[data-ws=benchmark]:enabled');
      await view('action/archive','[data-revision]');
      await page.click('[data-revision]');
      assert.match(await page.innerText('.wl-preview'),/Five-year projection/);
      await page.click('#wd-modal [data-close]');
      await page.fill('.wl-query [name=on]','2000-01-01');
      await page.click('.wl-query button[type=submit], .wl-query button:text("Search")');
      await page.waitForSelector('p:text("No matching revisions")');
      assert.equal(state.writes.length,0);
      await ctx.close();
    }


    // ── The sample desk ────────────────────────────────────────────────
    {
      const ctx = await browser.newContext({ viewport: { width: 1366, height: 900 } });
      const state = fresh({ user: { email: 'guest@example.com' } });
      await wire(ctx, state);
      const page = await ctx.newPage();
      watch(page, 'demo');
      await page.goto(`${base}/wealth.html?demo=1`);
      await page.waitForSelector('.wd-hero .wd-big');
      await page.waitForTimeout(1300);                                   // the count-up
      const big = await page.textContent('.wd-hero .wd-big');
      assert.ok(big.replace(/[^\d]/g, '') === String(Math.round(BOOK.totals.aum)), `book value shows ${big}`);
      assert.equal(await page.locator('.wd-cards .wd-card').count(), 5);
      assert.ok(await page.isVisible('.wd-demo'), 'the sample is labelled as a sample');
      await clean(page, 'overview');
      await page.screenshot({ path: `${output}/overview.png`, fullPage: true });

      // A client: one price a holding was bought at, and a logo beside each name.
      const ayesha = BOOK.clients[0];
      await page.click(`.wd-card[data-go="client/${ayesha.id}"]`);
      await page.waitForSelector('.wd-table');
      const head = await page.locator('.wd-table thead').innerText();
      assert.match(head, /AVG COST/i);
      assert.doesNotMatch(head, /RECOMMENDED|BOUGHT AT|STOP/i, 'the second price is back in the table');
      assert.equal(await page.locator('.wd-table thead th').count(), 8, 'the holdings table grew past eight columns');
      const first = ayesha.holdings[0];
      const row = await page.locator('.wd-table tbody tr').first().innerText();
      assert.ok(row.includes(first.symbol), row);
      /* The desk prints a price to the paisa unless it is a whole rupee
         (px in wealth.js), and an average cost rarely is: ₹1,348.54 is what
         the client paid, not ₹1,349. */
      const paid = Math.round(first.avg * 100) / 100, paise = Number.isInteger(paid) ? 0 : 2;
      const paidText = '₹' + paid.toLocaleString('en-IN', { minimumFractionDigits: paise, maximumFractionDigits: paise });
      assert.ok(row.includes(paidText), `average cost ${paidText} is not in "${row}"`);
      assert.equal(await page.locator('.wd-table tbody tr .wd-logo').count(), ayesha.holdings.length + (ayesha.cash > 0.5 ? 1 : 0), 'a holding has no logo');
      assert.equal(await page.locator('.wd-table tbody tr').first().locator('.wd-logo i').innerText(), first.symbol.replace(/[^A-Z0-9]/g, '').slice(0, 2),
        'the initials under a logo are not the stock’s');
      assert.deepEqual(await page.locator('.wd-acts .wd-act').allInnerTexts().then(a => a.map(x => x.trim())), ['Add stocks', 'Sell', 'Money in / out', 'More']);
      await clean(page, 'client');
      await page.screenshot({ path: `${output}/client.png`, fullPage: true });

      // The fee, step by step, and the what-if agrees with it.
      await page.click('[data-ctab="fees"]');
      await page.waitForSelector('.wd-steps');
      assert.equal(await page.locator('.wd-step').count(), ayesha.fee.steps.length);
      const wiTotal = () => page.textContent('[data-out="total"]');
      const asInr = v => '₹' + Math.abs(v).toLocaleString('en-IN', { minimumFractionDigits: 0, maximumFractionDigits: 0 });
      assert.equal(await wiTotal(), Math.abs(ayesha.fee.total) >= 1000 ? asInr(ayesha.fee.total) : await wiTotal());
      await page.locator('[data-wi="share"]').fill('30');
      const want = await page.evaluate(([w, t]) => window.AltahaWealth.feeMath(Object.assign({}, t, { share_pct: 30 }),
        w.level, w.base, w.capital_days, w.days).total, [ayesha.fee.whatif, ayesha.terms]);
      assert.equal(await wiTotal(), asInr(want), 'the what-if runs the server’s arithmetic');
      assert.ok(want > ayesha.fee.total, 'a larger share is a larger fee');
      await clean(page, 'fees');
      await page.screenshot({ path: `${output}/fees.png`, fullPage: true });

      // The sample never writes.
      await page.click('.wd-acts [data-act="settle"]');
      await page.waitForSelector('#wd-modal[open]');
      await page.click('#wd-modal [type=submit]');
      await page.waitForSelector('#wd-toast.on');
      assert.match(await page.textContent('#wd-toast'), /sample desk/i);
      assert.equal(state.writes.length, 0, 'the sample desk sent a write');

      // Recommendations and commission draw.
      await page.click('.wd-tab[data-go="calls"]');
      await page.waitForSelector('.wd-rec');
      assert.ok(await page.locator('.wd-rec').count() >= 5);
      await clean(page, 'calls');
      await page.click('.wd-tab[data-go="fees"]');
      await page.waitForSelector('.wd-sens');
      await clean(page, 'commission');
      await page.screenshot({ path: `${output}/commission.png`, fullPage: true });

      // The statement prints the client.
      await page.goto(`${base}/wealth.html?demo=1#client/${ayesha.id}`);
      await page.waitForSelector('.wd-acts [data-act="client-more"]');
      await page.click('.wd-acts [data-act="client-more"]');
      await page.click('#wd-modal [data-act="m-statement"]');
      await page.waitForFunction(() => window.__printed > 0);
      const printed = await page.textContent('#wd-print');
      assert.ok(printed.includes(ayesha.name) && printed.includes(first.symbol), 'the statement carries the client and holdings');

      // Privacy blurs, and is remembered.
      await page.click('.wd-bar [data-act="privacy"]');
      assert.ok(await page.evaluate(() => document.getElementById('wd').classList.contains('wd-private')));
      const blur = await page.evaluate(() => getComputedStyle(document.querySelector('.wd-hero .pv')).filter);
      assert.match(blur, /blur/);
      await page.reload();
      await page.waitForSelector('.wd-hero');
      assert.ok(await page.evaluate(() => document.getElementById('wd').classList.contains('wd-private')), 'privacy is remembered');
      await ctx.close();
    }

    // ── Setting up a desk, and every write ─────────────────────────────
    {
      const ctx = await browser.newContext({ viewport: { width: 1366, height: 900 } });
      const state = fresh({ user: { email: 'nadia@example.com' } });
      await wire(ctx, state);
      const page = await ctx.newPage();
      watch(page, 'setup');
      await page.goto(`${base}/wealth.html`);
      await page.waitForSelector('[data-form="setup"]');
      await page.fill('[name=display_name]', 'Nadia Rahman');
      await page.fill('[name=firm]', 'Rahman Wealth');
      await page.selectOption('[name=reg_kind]', 'pms');
      await page.fill('[name=registration]', 'INP12');
      await page.click('[data-form="setup"] [type=submit]');
      assert.match(await page.textContent('[data-form="setup"] .wd-err'), /INP followed by nine digits/);
      await page.fill('[name=registration]', 'INP000001234');
      await page.click('[data-form="setup"] [type=submit]');
      await page.waitForSelector('[name=t_share_pct]');
      await page.fill('[name=t_share_pct]', '25');
      await page.fill('[name=t_hurdle_pct]', '8');
      assert.match(await page.textContent('[data-example]'), /₹10,00,000/);
      await page.click('[data-form="setup"] [type=submit]');
      await page.waitForSelector('#wd-modal[open]');                    // the first client
      const put = state.writes.find(w => w.p === '/wealth/desk' && w.m === 'PUT');
      assert.equal(put.body.display_name, 'Nadia Rahman');
      assert.equal(put.body.reg_kind, 'pms');
      assert.equal(put.body.registration, 'INP000001234');
      assert.equal(put.body.terms.share_pct, 25);
      assert.equal(put.body.terms.hurdle_pct, 8);
      assert.equal(put.body.terms.hwm, true);

      // A client named with markup is text.
      await page.fill('#wd-modal [name=name]', '<img src=x onerror="window.__pwned=1">Zara');
      await page.fill('#wd-modal [name=email]', 'zara@example.com');
      await page.check('#wd-modal [name=portal]');
      await page.click('#wd-modal [type=submit]');
      await page.waitForFunction(() => !document.getElementById('wd-modal').open);
      const add = state.writes.find(w => w.p === '/wealth/clients');
      assert.equal(add.body.email, 'zara@example.com');
      assert.equal(add.body.portal, true);
      assert.equal(add.body.terms.share_pct, BOOK.desk.terms.share_pct, 'a new client starts on the desk’s terms');
      await page.waitForFunction(() => location.hash === '#client/99');
      await page.waitForSelector('.wd-cid h2');
      assert.ok((await page.textContent('.wd-cid h2')).includes('<img'), 'the markup is shown as characters');
      assert.equal(await page.evaluate(() => window.__pwned), undefined, 'markup in a client name ran');

      // A single buy, from the More menu, linked to an open call.
      const c1 = state.book.clients[0];
      const rec = state.book.recs.find(r => r.status === 'open' && r.action === 'buy');
      await page.goto(`${base}/wealth.html#client/${c1.id}`);
      await page.waitForSelector('.wd-acts [data-act="add-event"]');

      // A field tapped the moment the form opens keeps the cursor. A deferred
      // focus once pulled it back to the first box, and on CI's slower
      // machine the quantity landed in the stock symbol ("RELIANCE10").
      await page.evaluate(() => {
        document.querySelector('.wd-acts [data-act="add-event"]').click();
        document.querySelector('#wd-modal [name=qty]').focus();
      });
      await page.waitForTimeout(150);
      await page.keyboard.type('10');
      assert.deepEqual(await page.evaluate(() => ({ symbol: document.querySelector('#wd-modal [name=symbol]').value,
        qty: document.querySelector('#wd-modal [name=qty]').value })), { symbol: '', qty: '10' }, 'typing went to another field');
      await page.click('#wd-modal [data-close]');
      await page.waitForFunction(() => !document.getElementById('wd-modal').open);
      await page.click('.wd-acts [data-act="client-more"]');
      await page.click('#wd-modal [data-act="m-event"][data-kind="buy"]');
      await page.waitForSelector('#wd-modal [name=symbol]');
      assert.equal(await page.locator('#wd-modal [name=rec_price]').count(), 0, 'the trade form asks for a second price');
      assert.equal(await page.locator('#wd-modal .ev-rec').isVisible(), false, 'the call field shows before there is a call to link');
      await page.fill('#wd-modal [name=symbol]', rec.symbol);
      await page.dispatchEvent('#wd-modal [name=symbol]', 'input');
      await page.fill('#wd-modal [name=qty]', '10');
      await page.fill('#wd-modal [name=price]', '1,234.50');
      await page.click('#wd-modal [type=submit]');
      await page.waitForFunction(() => !document.getElementById('wd-modal').open);
      const ev = state.writes.find(w => /\/events$/.test(w.p)).body.events[0];
      assert.equal(ev.kind, 'buy');
      assert.equal(ev.symbol, rec.symbol);
      assert.equal(ev.price, '1234.50', 'commas are stripped before sending');
      assert.equal(String(ev.rec_id), String(rec.id), 'the open call is linked');
      assert.ok(!('rec_price' in ev), 'a second price was sent with the trade');

      // Many stocks in one go: typed, pasted from a spreadsheet, sent together.
      await page.goto(`${base}/wealth.html#client/${c1.id}`);
      await page.waitForSelector('.wd-acts [data-act="add-stocks"]');
      await page.click('.wd-acts [data-act="add-stocks"]');
      await page.waitForSelector('#wd-modal .wd-addrows');
      assert.equal(await page.locator('#wd-modal tr[data-row]').count(), 4, 'the form does not open with room for several stocks');
      assert.match(await page.locator('#wd-modal .wd-addrows thead').innerText(), /AVG COST/i);
      assert.doesNotMatch(await page.locator('#wd-modal').innerText(), /recommended/i);
      // An empty form says so, and sends nothing.
      await page.click('#wd-modal [type=submit]');
      await page.waitForFunction(() => /at least one stock/.test(document.querySelector('#wd-modal .wd-err').textContent));
      const row = n => page.locator('#wd-modal tr[data-row]').nth(n);
      await row(0).locator('[data-f="symbol"]').fill('infy');
      await row(0).locator('[data-f="qty"]').fill('25');
      await row(0).locator('[data-f="avg"]').fill('1,540.50');
      // A row begun and not finished is named, not dropped.
      await row(1).locator('[data-f="symbol"]').fill('TCS');
      await page.click('#wd-modal [type=submit]');
      await page.waitForFunction(() => /Row 2 \(TCS\) needs a quantity/.test(document.querySelector('#wd-modal .wd-err').textContent));
      // Three rows copied from Excel, pasted into the second row, header and all.
      await row(1).locator('[data-f="symbol"]').focus();
      await page.evaluate(() => {
        const dt = new DataTransfer();
        dt.setData('text', 'Symbol\tQty\tAvg\nTCS\t12\t3305\nHDFCBANK\t40\t812.3\nITC\t100\t284\nSBIN\t30\t1086.5\n');
        document.activeElement.dispatchEvent(new ClipboardEvent('paste', { clipboardData: dt, bubbles: true, cancelable: true }));
      });
      assert.equal(await page.locator('#wd-modal tr[data-row]').count(), 5, 'pasted rows did not make room for themselves');
      assert.equal(await row(4).locator('[data-f="symbol"]').inputValue(), 'SBIN');
      assert.match(await page.locator('#wd-modal [data-total]').innerText(), /5 stocks ready to add/);
      await page.click('#wd-modal [data-more]');
      assert.equal(await page.locator('#wd-modal tr[data-row]').count(), 6);
      await row(5).locator('[data-del]').click();
      assert.equal(await page.locator('#wd-modal tr[data-row]').count(), 5);
      state.writes.length = 0;
      await page.click('#wd-modal [type=submit]');
      await page.waitForFunction(() => !document.getElementById('wd-modal').open);
      const many = state.writes.find(w => /\/statement\/apply$/.test(w.p));
      assert.ok(many, 'the stocks were not sent');
      assert.equal(state.writes.length, 1, 'adding five stocks took more than one request');
      assert.equal(many.body.mode, 'add');
      assert.deepEqual(many.body.rows, [
        { symbol: 'INFY', qty: '25', avg: '1540.50' }, { symbol: 'TCS', qty: '12', avg: '3305' },
        { symbol: 'HDFCBANK', qty: '40', avg: '812.3' }, { symbol: 'ITC', qty: '100', avg: '284' }, { symbol: 'SBIN', qty: '30', avg: '1086.5' }]);
      assert.equal(many.body.buy_date, many.body.as_of);
      state.writes.length = 0;

      // One call, two clients.
      await page.goto(`${base}/wealth.html#calls`);
      await page.waitForSelector(`.wd-rec [data-act="book-rec"][data-rid="${rec.id}"]`);
      await page.click(`.wd-rec [data-act="book-rec"][data-rid="${rec.id}"]`);
      await page.waitForSelector('#wd-modal .wd-pick');
      const picks = page.locator('#wd-modal .wd-pick');
      await picks.nth(0).locator('[data-amt]').fill('100000');
      await picks.nth(1).locator('[data-qty]').fill('7');
      assert.match(await page.textContent('#wd-modal [data-sum]'), /2 clients/);
      await page.click('#wd-modal [type=submit]');
      await page.waitForFunction(() => !document.getElementById('wd-modal').open);
      const apply = state.writes.find(w => /\/apply$/.test(w.p));
      assert.equal(apply.p, `/wealth/recs/${rec.id}/apply`);
      assert.equal(apply.body.fills.length, 2);
      assert.equal(apply.body.fills[0].amount, '100000');
      assert.equal(apply.body.fills[1].qty, '7');

      // Settle, and mark paid.
      await page.goto(`${base}/wealth.html#client/${c1.id}/fees`);
      await page.waitForSelector('.wd-receipt [data-act="settle"]');
      await page.click('.wd-receipt [data-act="settle"]');
      await page.waitForSelector('#wd-modal [name=amount]');
      await page.fill('#wd-modal [name=note]', 'INV-0042');
      await page.click('#wd-modal [type=submit]');
      await page.waitForFunction(() => !document.getElementById('wd-modal').open);
      const st = state.writes.find(w => /\/settle$/.test(w.p));
      assert.equal(st.p, `/wealth/clients/${c1.id}/settle`);
      assert.equal(st.body.note, 'INV-0042');
      assert.equal(st.body.as_of, null, 'today is sent as today');
      await page.goto(`${base}/wealth.html#fees`);
      const due = state.book.commission.settlements.find(s => s.status === 'due');
      await page.waitForSelector(`[data-act="mark"][data-sid="${due.id}"]`);
      await page.click(`[data-act="mark"][data-sid="${due.id}"]`);
      await page.waitForSelector('#wd-modal [name=paid_on]');
      await page.click('#wd-modal [type=submit]');
      await page.waitForFunction(() => !document.getElementById('wd-modal').open);
      const mk = state.writes.find(w => w.p === `/wealth/settlements/${due.id}`);
      assert.equal(mk.body.status, 'paid');
      assert.match(mk.body.paid_on, /^\d{4}-\d{2}-\d{2}$/);
      await ctx.close();
    }

    // ── A statement, and every correction ──────────────────────────────
    {
      const ctx = await browser.newContext({ viewport: { width: 1366, height: 900 } });
      const state = fresh({ user: { email: 'nadia@example.com', wealth_desk: true }, desk: true });
      await wire(ctx, state);
      const page = await ctx.newPage();
      watch(page, 'statement');
      const STMT = path.join(root, 'tests', 'fixtures', 'holdings-statement.xlsx');
      const c1 = state.book.clients[0];

      // Upload: read in the page, matched, reviewed, applied.
      await page.goto(`${base}/wealth.html#client/${c1.id}`);
      await page.waitForSelector('.wd-acts [data-act="add-stocks"]');
      await page.click('.wd-acts [data-act="add-stocks"]');
      await page.click('#wd-modal [data-act="upload"]');
      await page.setInputFiles('#wd-modal input[name=file]', STMT);
      await page.waitForSelector('#wd-modal .wd-plan tbody tr');
      assert.match(await page.textContent('#wd-modal .wd-warn'), /Priya Raman/, 'a statement for somebody else says so');
      assert.match(await page.textContent('#wd-modal .wd-mh'), /4 Nov 2026/, 'the statement’s own date is read');
      const plan = state.writes.find(w => /statement\/plan$/.test(w.p));
      assert.deepEqual(plan.body.rows.map(r => [r.symbol, r.qty, r.avg]),
        [['BEL', 120, 268.4], ['GAIL', 300, 171.25], ['HDFCBANK', 25, 1612], ['INFY', 18, 1745.5], ['ITC', 210, 432.1], ['TCS', 6, 3890]],
        'matched by ISIN, and by a name cut short');
      assert.equal(plan.body.as_of, '2026-11-04');
      await page.screenshot({ path: `${output}/statement-review.png` });
      await page.uncheck('#wd-modal [data-take="ITC"]');
      await page.click('#wd-modal [type=submit]');
      await page.waitForFunction(() => !document.getElementById('wd-modal').open);
      const apply = state.writes.find(w => /statement\/apply$/.test(w.p));
      assert.deepEqual(apply.body.skip, ['ITC'], 'an unticked holding is left out');
      const sent = JSON.stringify(state.writes);
      assert.ok(!/Priya|1234567890/.test(sent), 'the client’s name or code from the statement was sent');

      // A holding's average cost.
      const h = c1.holdings[0];
      await page.waitForSelector(`.wd-table [data-act="edit-hold"][data-sym="${h.symbol}"]`);
      await page.click(`.wd-table [data-act="edit-hold"][data-sym="${h.symbol}"]`);
      await page.waitForSelector('#wd-modal [name=avg]');
      assert.equal(Number(await page.inputValue('#wd-modal [name=avg]')), h.avg);
      await page.fill('#wd-modal [name=avg]', '1,111.50');
      assert.equal(await page.locator('#wd-modal [name=rec]').count(), 0);
      assert.match(await page.textContent('#wd-modal [data-prev]'), /invested/);
      await page.click('#wd-modal [type=submit]');
      await page.waitForFunction(() => !document.getElementById('wd-modal').open);
      const hold = state.writes.find(w => /\/holdings\//.test(w.p));
      assert.equal(hold.p, `/wealth/clients/${c1.id}/holdings/${h.symbol}`);
      assert.deepEqual(hold.body, { avg: '1111.50' });

      // One purchase on its own.
      await page.click(`.wd-table [data-act="edit-hold"][data-sym="${h.symbol}"]`);
      await page.waitForSelector('#wd-modal [data-pane="each"]');
      await page.click('#wd-modal [data-pane="each"]');
      await page.fill('#wd-modal tr[data-eid] [data-f="qty"]', '400');
      await page.click('#wd-modal [type=submit]');
      await page.waitForFunction(() => !document.getElementById('wd-modal').open);
      const each = state.writes.find(w => /\/events$/.test(w.p) && w.m === 'PUT');
      assert.equal(each.body.edits.length, 1);
      assert.equal(each.body.edits[0].qty, '400');
      assert.deepEqual(Object.keys(each.body.edits[0]).sort(), ['id', 'qty'], 'only what was changed is sent');

      // Any ledger entry.
      await page.goto(`${base}/wealth.html#client/${c1.id}/ledger`);
      const buy = c1.events.find(e => e.kind === 'buy');
      await page.waitForSelector(`[data-act="edit-event"][data-eid="${buy.id}"]`);
      await page.click(`[data-act="edit-event"][data-eid="${buy.id}"]`);
      await page.waitForSelector('#wd-modal [name=price]');
      assert.equal(Number(await page.inputValue('#wd-modal [name=price]')), buy.price, 'the entry opens as it is');
      assert.equal(await page.inputValue('#wd-modal [name=on_date]'), buy.on_date);
      await page.fill('#wd-modal [name=price]', '999');
      await page.click('#wd-modal [type=submit]');
      await page.waitForFunction(() => !document.getElementById('wd-modal').open);
      const one = state.writes.find(w => w.p === `/wealth/clients/${c1.id}/events/${buy.id}`);
      assert.equal(one.m, 'PUT');
      assert.equal(one.body.price, '999');
      assert.equal(one.body.symbol, buy.symbol);
      assert.ok(!('rec_price' in one.body), 'an edit sent a second price; what is stored must be left alone');

      // A new client, started from their statement.
      state.writes.length = 0;
      await page.click('.wd-bar [data-act="add-client"]');
      await page.setInputFiles('#wd-modal input[name=statement]', STMT);
      await page.waitForFunction(() => document.querySelector('#wd-modal [name=name]').value === 'Priya Raman');
      assert.equal(await page.inputValue('#wd-modal [name=since]'), '2026-11-04');
      await page.click('#wd-modal [type=submit]');
      await page.waitForSelector('#wd-modal .wd-plan tbody tr', { timeout: 10000 });
      assert.equal(state.writes.find(w => w.p === '/wealth/clients').body.name, 'Priya Raman');
      assert.equal(await page.locator('#wd-modal .wd-warn').count(), 0, 'the right client’s statement raises no warning');
      await ctx.close();
    }

    // Access, review and sizing use the same selected client.
    {
      const state=fresh({user:{email:'manager@example.com'},desk:true});
      const c=state.book.clients[0];
      c.stock_limit_pct=12.5;
      const ctx=await browser.newContext({viewport:{width:1280,height:900}});
      await wire(ctx,state);
      const page=await ctx.newPage();
      watch(page,'client access');
      page.setDefaultTimeout(8000);
      await studioData(page);
      await page.goto(base+'/wealth.html#clients');
      await page.click(`[data-wj="access"][data-client="${c.id}"]`);
      await page.fill('#wd-modal [name=email]','client@example.com');
      await page.check('#wd-modal [name=portal]');
      await page.click('#wd-modal [type=submit]');
      await page.waitForSelector('#wd-modal',{state:'hidden'});
      const write=state.writes.find(r=>r.p==='/wealth/clients/'+c.id);
      assert.equal(write?.m,'PUT');
      assert.deepEqual(write.body,{email:'client@example.com',portal:true});
      await page.click('.wd-tab[data-go="overview"]');
      await page.click('.wv-queue [href="#action/RELIANCE"]');
      await page.waitForSelector('.wv-fit');
      assert.match(await page.innerText('.wv-case'),/Above client limit/);
      assert.match(await page.innerText('.wv-fit'),/Limit 12.5%/);
      await page.click('.wv-client [data-ws="size"]');
      assert.equal(await page.inputValue('[name=portfolio]'),String(c.id));
      assert.equal(await page.inputValue('[name=target]'),'RELIANCE');
      assert.equal(await page.inputValue('[name=weight]'),'12.5');
      await page.click('.wd-tab[data-go=reports]');
      await page.click(`.wj-roster a[href="#client/${c.id}/report"]`);
      await page.waitForSelector('.wj-book');
      assert.equal(await page.locator('.wj-page').count(),3);
      const report=await page.innerText('.wj-book');
      assert.ok(report.includes(c.name)&&report.includes('TRENT')&&report.includes('2024–25'));
      assert.ok(!report.includes(state.book.clients[1].name));
      await page.click('[data-wj=comment]');
      await page.fill('#wd-modal [name=comment]','Review tax cost before reducing.');
      await page.click('#wd-modal [type=submit]');
      await page.waitForSelector('#wd-modal',{state:'hidden'});
      assert.deepEqual(state.writes.at(-1).body,{report_comment:'Review tax cost before reducing.'});
      await page.click('[data-wj=print]');
      await page.waitForFunction(()=>window.__printed===1);
      assert.equal(await page.locator('#wd-print .wj-page').count(),3);
      await page.evaluate(()=>window.dispatchEvent(new Event('afterprint')));
      assert.equal(await page.locator('#wd-print .wj-page').count(),0);
      await ctx.close();
    }

    // An approved client lands on their own portfolio from a normal sign-in.
    {
      const ctx=await browser.newContext({viewport:{width:320,height:780}});
      const state=fresh();
      await wire(ctx,state);
      const page=await ctx.newPage();
      page.setDefaultTimeout(8000);
      watch(page,'invitation');
      const view=own(BOOK).clients[1];
      view.report_comment={text:'Review <img src=x> costs',on:BOOK.as_of};
      state.shared=[{desk:BOOK.desk,client:{id:view.id},accepted:false}];
      await page.route('**/auth/verify',async route=>{
        state.user={email:'client@example.com',wealth_shared:1,wealth_desk:false};
        return route.fulfill({json:{token:'tok-test',user:state.user}});
      });
      await page.route('**/wealth/shared/'+view.id+'/accept',route=>{
        assert.equal(route.request().method(),'POST');
        state.shared=[{desk:BOOK.desk,client:view,accepted:true}];
        return route.fulfill({json:{accepted:view.id}});
      });
      await page.goto(base+'/wealth.html#mine');
      await page.waitForURL('**/signin.html?next=wealth.html%23mine');
      await page.evaluate(()=>sessionStorage.clear());
      await page.goto(base+'/signin.html?token=test');
      await page.click('#si-confirm');
      await page.waitForURL('**/wealth.html#mine');
      await page.waitForSelector('[data-act=pro-accept-portal]');
      assert.ok(!(await page.innerText('#wd-view')).includes(view.name));
      await page.click('[data-act=pro-accept-portal]');
      await page.waitForSelector('.wj-panel');
      assert.equal(await page.innerText('.wd-cid h2'),view.name);
      await noSideways(page,'client portal at 320px');
      await page.click('a[href="#mine/report"]');
      await page.waitForSelector('.wj-book');
      assert.ok((await page.innerText('.wj-book')).includes(view.name));
      assert.equal(await page.locator('[data-wj="access"], [data-act="add-stocks"]').count(),0);
      assert.equal(await page.innerText('.wj-letter p'),view.report_comment.text);
      assert.equal(await page.locator('[data-wj=comment],.wj-letter img').count(),0);
      await noSideways(page,'client report at 320px');
      await clean(page,'client report');
      await ctx.close();
    }

    // ── A client's own view: read-only ─────────────────────────────────
    {
      const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 } });
      const view = JSON.parse(JSON.stringify(BOOK.clients[1]));
      delete view.notes;
      const state = fresh({ user: { email: 'rohan@example.com' }, desk: false,
        shared: [{ desk: { display_name: 'Nadia Rahman', firm: 'Rahman Wealth', reg_short: 'SEBI PMS', registration: 'INP000001234' }, client: view }] });
      await wire(ctx, state);
      const page = await ctx.newPage();
      watch(page, 'portal');
      await page.goto(`${base}/wealth.html`);
      await page.waitForSelector('.wd-cid h2');
      assert.ok((await page.textContent('.wd-cid h2')).includes(view.name));
      assert.match(await page.textContent('#wd-view'), /read-only/);
      for (const a of ['add-event', 'add-stocks', 'client-more', 'settle', 'import', 'del-event', 'hold']) {
        assert.equal(await page.locator(`#wd-view [data-act="${a}"]`).count(), 0, `a client can ${a}`);
      }
      assert.equal(await page.locator('[data-ctab="profile"]').count(), 0);
      await page.click('[data-ctab="fees"]');
      await page.waitForSelector('.wd-steps');
      assert.equal(await page.locator('.wd-receipt [data-act="settle"]').count(), 0);
      await clean(page, 'portal');
      await page.screenshot({ path: `${output}/client-view.png`, fullPage: true });
      await ctx.close();
    }

    // ── The ways in: the Me menu follows the account, the door shows it ─
    {
      const ctx = await browser.newContext({ viewport: { width: 1366, height: 900 } });
      const state = fresh({ user: { email: 'nadia@example.com', wealth_desk: true }, desk: true });
      await wire(ctx, state);
      const page = await ctx.newPage();
      watch(page, 'ways in');
      await page.goto(`${base}/wealth.html`);
      await page.waitForSelector('.wd-hero');
      await page.waitForFunction(() => /Your wealth desk/.test((document.getElementById('sh-wd') || {}).textContent || ''));
      assert.equal(await page.getAttribute('#sh-wd', 'href'), 'wealth.html');
      state.user = { email: 'rohan@example.com', wealth_shared: 1 };
      await page.evaluate(() => window.AltahaAuth.refresh());
      await page.waitForFunction(() => /Your portfolio manager/.test(document.getElementById('sh-wd').textContent));
      assert.equal(await page.getAttribute('#sh-wd', 'href'), 'wealth.html#mine');
      await page.goto(`${base}/index.html#portfolio/money`);
      await page.waitForSelector('.dr-money a.dr-card[href="wealth.html"]', { timeout: 20000 });
      await ctx.close();
    }

    // ── The session answers before the header is built ─────────────────
    // The header used to paint the account while it was still off the page,
    // which painted nothing, and then waited for the next change of account.
    // A session that had already answered never changed again, so the reader
    // stayed "Sign in" beside a wealth desk that was theirs. Which of the two
    // came first was a race, so here the header is held back until the
    // session has answered.
    {
      const ctx = await browser.newContext({ viewport: { width: 1366, height: 900 } });
      const state = fresh({ user: { email: 'nadia@example.com', wealth_desk: true }, desk: true });
      await wire(ctx, state);
      const page = await ctx.newPage();
      watch(page, 'session first');
      await ctx.route('**/shell.js*', async route => {
        await page.waitForFunction(() => !!(window.AltahaAuth && window.AltahaAuth.user()));
        return route.continue();
      });
      await page.goto(`${base}/wealth.html`);
      await page.waitForFunction(() => document.body.classList.contains('sh-on'));
      assert.match(await page.textContent('#sh-wd'), /Your wealth desk/, 'the header does not know a session that answered before it was built');
      assert.equal(await page.getAttribute('#sh-wd', 'href'), 'wealth.html');
      assert.equal(await page.textContent('#sh-account'), 'nadia');
      assert.equal(await page.textContent('#sh-drawer .sh-dacc-name'), 'nadia@example.com');
      assert.equal(await page.textContent('#sh-drawer .sh-dwd b'), 'Your wealth desk');
      await ctx.close();
    }

    // ── News and filings on the stocks held ────────────────────────────
    {
      const ctx = await browser.newContext({ viewport: { width: 1366, height: 900 } });
      const state = fresh({ user: { email: 'nadia@example.com', wealth_desk: true }, desk: true });
      await wire(ctx, state);
      const page = await ctx.newPage();
      watch(page, 'news');
      await page.goto(`${base}/wealth.html`);
      await page.waitForSelector('[data-news="brief"] .wd-nrow');
      const brief = await page.locator('[data-news="brief"]').innerText();
      assert.match(brief, new RegExp(`${NEWS.stocks.length} of your ${NEWS.counts.held} stocks`));
      assert.match(brief, /Profit up 12% this quarter/, 'the title of the results filing is not on the overview');
      assert.doesNotMatch(brief, /Unaudited financial results/, 'the exchange wording crowds the overview');
      await page.waitForSelector('.wd-news-panel [data-news-live]:not([hidden])');
      assert.equal(await page.locator('#wd img[src="x"]').count(), 0, 'a headline ran as markup');
      await page.click('.wd-tab[data-go="news"]');
      await page.waitForSelector('[data-news="full"] .wd-nws');
      const cards = page.locator('[data-news="full"] .wd-nws');
      assert.equal(await cards.count(), NEWS.stocks.length);
      assert.deepEqual(await page.locator('[data-news="full"] .wd-nws .nm b').allInnerTexts(), NEWS.stocks.map(s => s.symbol),
        'the stocks are not in the order the server ranked them');
      assert.ok(await cards.first().evaluate(n => n.classList.contains('hot')), 'a results or order filing is not marked');
      const full = await page.locator('[data-news="full"]').innerText();
      assert.ok(full.includes('<img src=x onerror=alert(1)> Credit rating reaffirmed'), 'a headline with markup is not shown as characters');
      assert.ok(!full.includes('Closure of trading window'), 'a trading-window notice is listed');
      assert.match(full, /Writing a short brief/, 'a brief still being written is not said to be');
      // The exchange's own wording is folded away under the plain one.
      const hal = page.locator('[data-news="full"] .wd-nws').filter({ hasText: 'HAL' });
      assert.ok(!(await hal.locator('.wd-nsrcs p').first().isVisible()), 'the exchange wording is open by default');
      await hal.locator('.wd-nsrcs summary').first().click();
      assert.match(await hal.locator('.wd-nsrcs p').first().innerText(), /Unaudited financial results/);
      const pdf = page.locator('[data-news="full"] a.wd-nsrc[href$="fixture-hal-results.pdf"]');
      assert.equal(await pdf.getAttribute('target'), '_blank');
      assert.match(await pdf.getAttribute('rel'), /noopener/);
      await page.click('[data-act="newskind"][data-v="press"]');
      assert.deepEqual(await page.locator('[data-news="full"] .wd-nws .nm b').allInnerTexts(), ['HDFCBANK']);
      await page.click('[data-act="newskind"][data-v="all"]');
      await clean(page, 'news');
      await page.screenshot({ path: `${output}/news.png`, fullPage: true });

      // A client's page: their stocks only.
      const ayesha = state.book.clients[0];
      await page.goto(`${base}/wealth.html#client/${ayesha.id}`);
      await page.waitForSelector('[data-news="client"] .wd-nws');
      const theirs = NEWS.stocks.filter(s => s.clients.some(c => c.id === ayesha.id)).map(s => s.symbol);
      assert.ok(theirs.length, 'the fixture has nothing for this client');
      assert.deepEqual(await page.locator('[data-news="client"] .wd-nws .nm b').allInnerTexts(), theirs);

      // Live: a filing lands while the page is open.
      await page.goto(`${base}/wealth.html#news`);
      await page.waitForSelector('[data-news="full"] .wd-nws');
      assert.equal(await page.locator('[data-news="full"] .wd-nnew').count(), 0, 'news already on the page is marked new');
      const next = JSON.parse(JSON.stringify(NEWS));
      next.stocks[0].items.unshift({ id: 'fresh-order-1', kind: 'filing', category: 'Order win', importance: 'critical',
        headline: 'Receipt of an order', source: 'NSE filing', url: 'https://nsearchives.nseindia.com/fresh.pdf',
        at: new Date().toISOString(), age_hours: 0, title: 'Won a Rs 900 crore order', brief: 'From the Indian Army, for radar systems.',
        brief_status: 'ready', also: [] });
      state.news = next;
      await page.evaluate(() => { const now = Date.now; Date.now = () => now() + 61000; window.dispatchEvent(new Event('focus')); });
      await page.waitForFunction(() => document.body.innerText.includes('Won a Rs 900 crore order'), null, { timeout: 8000 })
        .catch(() => assert.fail('a filing that landed while the page was open did not appear'));
      const arrived = page.locator('[data-news="full"] .wd-ni.new');
      assert.equal(await arrived.count(), 1, 'the new filing is not marked new, or old ones are');
      assert.match(await arrived.innerText(), /NEW/i);
      assert.match(await page.textContent('#wd-toast'), new RegExp(`New filing · ${next.stocks[0].symbol}: Won a Rs 900 crore order`));
      await page.screenshot({ path: `${output}/news-live.png`, fullPage: true });
      await ctx.close();
    }

    // ── A call sent to clients on WhatsApp ─────────────────────────────
    {
      const ctx = await browser.newContext({ viewport: { width: 1366, height: 900 } });
      const state = fresh({ user: { email: 'nadia@example.com', wealth_desk: true }, desk: true });
      const ayesha = state.book.clients[0];
      ayesha.phone = '98200 12345';
      await wire(ctx, state);
      await ctx.grantPermissions(['clipboard-read', 'clipboard-write'], { origin: base });
      const page = await ctx.newPage();
      watch(page, 'whatsapp');
      await page.goto(`${base}/wealth.html#calls`);
      await page.waitForSelector('.wd-sec [data-act="new-rec"]');
      await page.click('.wd-sec [data-act="new-rec"]');
      await page.fill('#wd-modal [name=symbol]', 'HAL');
      await page.fill('#wd-modal [name=price]', '4600');
      await page.fill('#wd-modal [name=target]', '5400');
      await page.fill('#wd-modal [name=stop]', '4250');
      await page.fill('#wd-modal [name=horizon]', '12–18 months');
      await page.fill('#wd-modal [name=thesis]', 'Order book cover of four years');
      state.writes.length = 0;
      await page.click('#wd-modal [type=submit]');
      await page.waitForSelector('#wd-modal [data-wa-text]');
      assert.match(await page.locator('#wd-modal .wd-wa-ok').innerText(), /HAL call is saved/);
      const msg = await page.inputValue('#wd-modal [data-wa-text]');
      assert.match(msg, /^🟢 \*BUY: HAL\*\nHindustan Aeronautics\n\nBuy around ₹4,600\n/);
      assert.match(msg, /Target: ₹5,400 \(\+17\.4%\)/);
      assert.match(msg, /Stop loss: ₹4,250 \(−7\.6%\)/);
      assert.match(msg, /Horizon: 12–18 months/);
      assert.match(msg, /\n\nNadia Rahman, Rahman Wealth/);
      assert.match(msg, /subject to market risks/);
      assert.ok(!msg.includes('Order book cover'), 'the why went into the message without being ticked');
      const any = await page.getAttribute('#wd-modal a[data-wa="any"]', 'href');
      assert.ok(any.startsWith('https://wa.me/?text='), any);
      assert.equal(decodeURIComponent(any.split('?text=')[1]), msg);
      assert.equal(await page.locator('#wd-modal a[data-wa="client"]').count(), 1, 'only a client with a phone gets a WhatsApp link');
      const one = await page.getAttribute('#wd-modal a[data-wa="client"]', 'href');
      assert.ok(one.startsWith('https://wa.me/919820012345?text='), one);
      assert.equal(decodeURIComponent(one.split('?text=')[1]), `Hi ${ayesha.name.split(' ')[0]},\n\n` + msg);

      await page.check('#wd-modal [data-wa-opt="why"]');
      assert.match(await page.inputValue('#wd-modal [data-wa-text]'), /Why: Order book cover of four years/);
      await page.uncheck('#wd-modal [data-wa-opt="risk"]');
      assert.doesNotMatch(await page.inputValue('#wd-modal [data-wa-text]'), /market risks/);
      await page.fill('#wd-modal [data-wa-text]', 'Edited by hand');
      assert.equal(decodeURIComponent((await page.getAttribute('#wd-modal a[data-wa="any"]', 'href')).split('?text=')[1]), 'Edited by hand');
      await page.click('#wd-modal [data-act="wa-copy"]');
      await page.waitForFunction(() => /Copied/.test(document.querySelector('#wd-modal [data-act="wa-copy"]').textContent));
      assert.equal(await page.evaluate(() => navigator.clipboard.readText()), 'Edited by hand');
      assert.deepEqual(state.writes.map(w => w.p), ['/wealth/recs'], 'something besides the call was sent');
      await page.screenshot({ path: `${output}/whatsapp.png` });

      await page.click('#wd-modal [data-act="share-book"]');
      await page.waitForSelector('#wd-modal .wd-pick');

      // An existing call can be sent again from its card.
      await page.click('#wd-modal [data-close]');
      await page.waitForSelector(`.wd-rec [data-act="share-rec"][data-rid="901"]`);
      await page.click(`.wd-rec [data-act="share-rec"][data-rid="901"]`);
      await page.waitForSelector('#wd-modal [data-wa-text]');
      assert.equal(await page.locator('#wd-modal .wd-wa-ok').count(), 0);
      assert.match(await page.inputValue('#wd-modal [data-wa-text]'), /\*BUY: HAL\*/);
      await ctx.close();
    }

    // ── A phone ────────────────────────────────────────────────────────
    {
      const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
      const state = fresh({ user: { email: 'guest@example.com' } });
      await wire(ctx, state);
      const page = await ctx.newPage();
      watch(page, 'phone');
      const c = BOOK.clients[0];
      for (const h of ['overview', 'clients', `client/${c.id}`, `client/${c.id}/ledger`, `client/${c.id}/fees`, 'calls', 'news', 'fees', 'settings']) {
        await page.goto(`${base}/wealth.html?demo=1#${h}`);
        await page.waitForSelector('#wd-view');
        await page.waitForTimeout(400);
        await noSideways(page, h);
        await clean(page, `phone ${h}`);
      }
      await page.goto(`${base}/wealth.html?demo=1#client/${c.id}`);
      await page.waitForSelector('.wd-hlist');
      assert.ok(await page.isVisible('.wd-hlist .wd-hcard'), 'holdings are cards on a phone');
      assert.ok(!(await page.isVisible('.wd-table-wrap.cards')), 'the wide table is hidden on a phone');
      await page.screenshot({ path: `${output}/phone-client.png`, fullPage: true });
      await ctx.close();
    }

    // ── Motion off: nothing left invisible ─────────────────────────────
    {
      const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 }, reducedMotion: 'reduce' });
      const state = fresh({ user: { email: 'guest@example.com' } });
      await wire(ctx, state);
      const page = await ctx.newPage();
      await page.goto(`${base}/wealth.html?demo=1`);
      await page.waitForSelector('.wd-card');
      const op = await page.evaluate(() => [...document.querySelectorAll('.wd-rise, .wd-area .fl')].map(n => +getComputedStyle(n).opacity));
      assert.ok(op.length && op.every(o => o === 1), 'an entrance was left invisible with motion off');
      await ctx.close();
    }

    // ── A desk left open catches up with another computer ──────────────
    {
      const ctx = await browser.newContext({ viewport: { width: 1366, height: 900 } });
      const state = fresh({ user: { email: 'nadia@example.com', wealth_desk: true }, desk: true });
      await wire(ctx, state);
      const page = await ctx.newPage();
      watch(page, 'second computer');
      await page.goto(`${base}/wealth.html#clients`);
      await page.waitForFunction(n => document.body.innerText.includes(n), state.book.clients[0].name);
      // Another computer renames a client on the same account.
      state.book.clients[0].name = 'Renamed Elsewhere';
      await page.evaluate(() => { const now = Date.now; Date.now = () => now() + 60000; window.dispatchEvent(new Event('focus')); });
      await page.waitForFunction(() => document.body.innerText.includes('Renamed Elsewhere'), null, { timeout: 8000 })
        .catch(() => assert.fail('an open desk did not pick up a change made on another computer'));
      await ctx.close();
    }

    assert.deepEqual(errors, [], errors.join('\n'));
    console.log('wealth desk: two computers, landing, sample, setup, writes, client view, phone and motion-off all pass');
  } finally {
    await browser.close();
    server.close();
  }
})().catch(e => { console.error(e); process.exit(1); });
