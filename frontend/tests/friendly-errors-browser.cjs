/* What a reader is told when the server does not answer, in a real Chromium.
   No live calls: every request off this machine is answered or refused here.

   What this is guarding:
     · THE WEEKLY BRIEF, with /weekly unreachable or answering with a proxy's
       HTML error page, says the brief could not be loaded, with a Try again.
       It used to print the browser's own "Failed to fetch".
     · THE RESEARCH DECK, with the server unreachable, says it could not reach
       the server, not "Failed to fetch".
     · THE PRO WAITLIST, answered with an HTML error page, says the list could
       not be reached. It used to print the JSON parser's complaint
       ("Unexpected token '<' ..."). A refusal the server words itself is
       still shown as the server wrote it (pro-browser.cjs). */
const fs = require('node:fs'), path = require('node:path'),
      http = require('node:http'), assert = require('node:assert/strict');
const { chromium } = require('playwright');

const root = path.resolve('frontend');
const server = http.createServer((req, res) => {
  const p = decodeURIComponent(req.url.split('?')[0]);
  const file = path.join(root, p === '/' ? '/index.html' : p);
  if (!file.startsWith(root + path.sep)) { res.writeHead(403).end(); return; }
  try {
    res.setHeader('Content-Type', file.endsWith('.js') ? 'text/javascript; charset=utf-8'
      : file.endsWith('.css') ? 'text/css; charset=utf-8' : 'text/html; charset=utf-8');
    res.end(fs.readFileSync(file));
  } catch (_) { res.writeHead(404).end(); }
});

const HTML_502 = '<!doctype html><html><body><h1>502 Bad Gateway</h1></body></html>';

/* `down(pathname)` says how the API answers that path: 'abort' (no answer at
   all), 'html' (a proxy's HTML error page), or nothing (an empty 404). */
async function open(browser, file, down) {
  const context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
  await context.route('**/*', route => {
    const req = route.request(), u = new URL(req.url());
    if (u.hostname === '127.0.0.1') return route.continue();
    const type = req.resourceType();
    if (['font', 'image'].includes(type)) return route.abort();
    if (type === 'script' || type === 'stylesheet') {
      return route.fulfill({ body: '', contentType: type === 'script' ? 'text/javascript' : 'text/css' });
    }
    const how = down(u.pathname);
    if (how === 'abort') return route.abort('failed');
    if (how === 'html') return route.fulfill({ status: 502, body: HTML_502, contentType: 'text/html' });
    return route.fulfill({ status: 404, json: { detail: 'none' } });
  });
  const page = await context.newPage(), errors = [];
  page.on('pageerror', e => errors.push(String(e.stack || e)));
  await page.goto(server.base + '/' + file, { waitUntil: 'load' });
  return { context, page, errors };
}

const RAW = /Failed to fetch|Unexpected token|JSON|NetworkError|TypeError/i;

(async () => {
  await new Promise(r => server.listen(0, '127.0.0.1', r));
  server.base = `http://127.0.0.1:${server.address().port}`;
  const browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH || undefined });
  try {
    // ── The weekly brief ─────────────────────────────────────────────────────
    for (const how of ['abort', 'html']) {
      let asked = 0;
      const t = await open(browser, 'weekly.html', p => (p === '/weekly' ? (asked++, how) : null));
      const msg = t.page.locator('.wk-empty').first();
      await msg.waitFor();
      const text = await msg.innerText();
      assert.doesNotMatch(text, RAW, `weekly (${how}) showed a raw browser error: ${text}`);
      assert.match(text, /could not be loaded\. Try again in a moment/);
      // …and there is something to press.
      await t.page.locator('#wk-retry').click();
      for (let i = 0; i < 50 && asked < 2; i++) await t.page.waitForTimeout(100);
      assert.equal(asked, 2, 'Try again did not ask for the brief again');
      assert.deepEqual(t.errors, [], t.errors.join('\n'));
      await t.context.close();
    }

    // ── The research deck ────────────────────────────────────────────────────
    {
      const t = await open(browser, 'research-deck.html', p => (p.startsWith('/research') ? 'abort' : null));
      const msg = t.page.locator('.rd-empty');
      await msg.waitFor();
      const text = await msg.innerText();
      assert.doesNotMatch(text, RAW, `research deck showed a raw browser error: ${text}`);
      assert.match(text, /Couldn.t reach the server\. Please try again in a moment\./);
      assert.deepEqual(t.errors, [], t.errors.join('\n'));
      await t.context.close();
    }

    // ── The Pro waitlist ─────────────────────────────────────────────────────
    for (const how of ['html', 'abort']) {
      const t = await open(browser, 'pro.html', p => (p === '/pro/waitlist' ? how : null));
      await t.page.locator('#pro-email').fill('reader@example.com');
      await t.page.locator('#pro-go').click();
      await t.page.waitForFunction(() => document.getElementById('pro-msg').textContent.trim() !== '');
      const text = await t.page.locator('#pro-msg').innerText();
      assert.doesNotMatch(text, RAW, `pro waitlist (${how}) showed a raw error: ${text}`);
      assert.equal(text.trim(), 'The list could not be reached just now. Try again in a minute.');
      assert.equal(await t.page.locator('#pro-go').isDisabled(), false, 'the button stayed disabled after a failure');
      assert.deepEqual(t.errors, [], t.errors.join('\n'));
      await t.context.close();
    }

    console.log('friendly errors: ok');
  } finally {
    await browser.close();
    server.close();
  }
})().catch(e => { console.error(e); process.exit(1); });
