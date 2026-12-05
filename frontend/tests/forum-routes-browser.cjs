/* The forum's addresses and slow answers, in a real Chromium. No live calls;
   the API is a small fake shaped like backend/forum_routes.py's answers.

   What this is guarding:
     · A BROKEN ADDRESS OPENS THE FRONT PAGE. A stray "%" in the hash
       (forum.html#t/%E0%A4) made decoding throw, and the page stayed on
       "Loading the forum" for good.
     · A LATE ANSWER IS NOT DRAWN OVER A NEWER PAGE. A discussion that was
       still loading when the reader went back to the front page used to be
       drawn over it when it finally arrived.
     · A READ THAT NEVER ANSWERS ENDS. With the server silent the page gives
       up after a bound, says so, and its Try again loads the page.
     · A FAILED DISCUSSION CAN BE ASKED FOR AGAIN. */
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
      : file.endsWith('.css') ? 'text/css; charset=utf-8'
      : file.endsWith('.html') ? 'text/html; charset=utf-8' : 'application/octet-stream');
    res.end(fs.readFileSync(file));
  } catch (_) { res.writeHead(404).end(); }
});

const CATS = [{ id: 'stocks', label: 'Stocks', blurb: 'One company', threads: 1 }];
const THREAD = { id: 7, title: 'TCS after the results', category: 'stocks', category_label: 'Stocks', symbol: 'TCS',
  company: 'Tata Consultancy Services', author: 'Patient Compounder', replies: 0, helpful: 0, pinned: false, locked: false,
  excerpt: 'Deal wins were strong.', created_at: '2026-11-20T09:00:00+00:00', last_post_at: '2026-11-20T09:00:00+00:00' };
const POSTS = [{ id: 70, author: 'Patient Compounder', created_at: '2026-11-20T09:00:00+00:00', status: 'visible',
  helpful: 0, voted: false, mine: false, body: 'Deal wins were strong.' }];
const LIST = { categories: CATS, rules: ['Be kind.'], disclaimer: 'Not advice.', threads: [THREAD], page: 1, has_more: false };

/* `ctl` steers the fake: `list` and `thread` are 'ok', 'fail' or 'hang', and
   `threadDelay` holds a discussion back for that many milliseconds. */
async function open(browser, hash, ctl, clock) {
  const context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
  await context.route('**/*', async route => {
    const req = route.request(), u = new URL(req.url());
    if (u.hostname === '127.0.0.1') return route.continue();
    const type = req.resourceType();
    if (['font', 'image'].includes(type)) return route.abort();
    if (type === 'script' || type === 'stylesheet') {
      return route.fulfill({ body: '', contentType: type === 'script' ? 'text/javascript' : 'text/css' });
    }
    if (u.pathname === '/auth/me' || u.pathname === '/forum/me') return route.fulfill({ status: 401, json: { detail: 'Sign in.' } });
    if (u.pathname === '/forum') {
      ctl.listAsked = (ctl.listAsked || 0) + 1;
      if (ctl.list === 'hang') return;                       // never answered
      if (ctl.list === 'fail') return route.fulfill({ status: 503, json: { detail: 'down' } });
      return route.fulfill({ json: LIST });
    }
    if (u.pathname === '/forum/threads/7') {
      ctl.threadAsked = (ctl.threadAsked || 0) + 1;
      if (ctl.threadDelay) await new Promise(r => setTimeout(r, ctl.threadDelay));
      if (ctl.thread === 'fail') return route.fulfill({ status: 503, body: 'Service Unavailable', contentType: 'text/plain' });
      return route.fulfill({ json: { thread: THREAD, posts: POSTS, disclaimer: 'Not advice.' } }).catch(() => {});
    }
    return route.fulfill({ json: { available: false, rows: [], items: [] } });
  });
  const page = await context.newPage(), errors = [];
  page.on('pageerror', e => errors.push(String(e.stack || e)));
  if (clock) await page.clock.install();
  await page.goto(server.base + '/forum.html' + (hash || ''), { waitUntil: 'load' });
  return { context, page, errors };
}

(async () => {
  await new Promise(r => server.listen(0, '127.0.0.1', r));
  server.base = `http://127.0.0.1:${server.address().port}`;
  const browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH || undefined });
  try {
    // ── A broken address opens the front page ─────────────────────────────
    {
      const t = await open(browser, '#t/%E0%A4', { list: 'ok' });
      await t.page.locator('.fm-row').first().waitFor({ timeout: 8000 }).catch(async () => {
        assert.fail('a broken address left the forum on: ' + (await t.page.locator('#fm-view').innerText()));
      });
      assert.ok(await t.page.locator('#fm-h1').isVisible(), 'the front page was not drawn');
      assert.deepEqual(t.errors, [], t.errors.join('\n'));
      await t.context.close();
    }

    // ── A late discussion is not drawn over the front page ─────────────────
    {
      const ctl = { list: 'ok', threadDelay: 1500 };
      const t = await open(browser, '#t/7', ctl);
      await t.page.locator('.fm-loading').waitFor();
      await t.page.evaluate(() => { location.hash = ''; });
      await t.page.locator('.fm-row').first().waitFor();
      await t.page.waitForTimeout(2500);                      // the discussion has answered by now
      assert.equal(ctl.threadAsked, 1);
      assert.equal(await t.page.locator('.fm-post').count(), 0, 'a late discussion was drawn over the front page');
      assert.ok(await t.page.locator('.fm-row').first().isVisible(), 'the front page was replaced');
      assert.deepEqual(t.errors, [], t.errors.join('\n'));
      await t.context.close();
    }

    // ── A failed discussion can be asked for again ─────────────────────────
    {
      const ctl = { list: 'ok', thread: 'fail' };
      const t = await open(browser, '#t/7', ctl);
      const again = t.page.locator('#fm-retry');
      await again.waitFor();
      ctl.thread = 'ok';
      await again.click();
      await t.page.locator('.fm-post').first().waitFor();
      assert.equal(ctl.threadAsked, 2);
      assert.deepEqual(t.errors, [], t.errors.join('\n'));
      await t.context.close();
    }

    // ── A read that never answers ends, and Try again loads the page ───────
    {
      const ctl = { list: 'hang' };
      const t = await open(browser, '', ctl, true);
      await t.page.locator('.fm-loading').waitFor();
      await t.page.waitForFunction(() => true);
      await t.page.clock.runFor(60000);
      const again = t.page.locator('#fm-retry');
      await again.waitFor({ timeout: 8000 }).catch(() => { assert.fail('a silent server left the forum loading for good'); });
      assert.match(await t.page.locator('.fm-empty').innerText(), /could not be reached/i);
      ctl.list = 'ok';
      await again.click();
      await t.page.locator('.fm-row').first().waitFor();
      assert.equal(ctl.listAsked, 2);
      assert.deepEqual(t.errors, [], t.errors.join('\n'));
      await t.context.close();
    }

    console.log('forum routes: ok');
  } finally {
    await browser.close();
    server.close();
  }
})().catch(e => { console.error(e); process.exit(1); });
