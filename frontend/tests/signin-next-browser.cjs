/* Where sign-in sends a reader afterwards (?next=), in a real Chromium.
   Mocked API; nothing leaves this machine.

   What this is guarding:
     · A PAGE OF THIS SITE WITH A QUERY IS KEPT: next=stock.html?ticker=TCS
       used to be dropped, and the reader landed on their portfolio.
     · NOTHING OFF THE SITE IS EVER A DESTINATION: //evil.com, https:evil.com,
       /\evil.com, javascript:, a full https:// address and a query carrying
       "//" all fall back to the portfolio.
     · A STALE ONE IS FORGOTTEN: a next= left in this tab by an earlier visit
       does not steer a later, ordinary sign-in; the emailed link (?token=)
       still reads it back, once. */
const fs = require('node:fs'), path = require('node:path'), assert = require('node:assert/strict');
const { chromium } = require('playwright');

const HOME = './#portfolio';

async function context(browser, signedIn) {
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 } });
  await ctx.route('**/*', route => {
    const url = new URL(route.request().url());
    if (url.hostname === 'altaha.test') {
      const file = path.join(__dirname, '..', path.basename(url.pathname));
      if (!fs.existsSync(file)) return route.fulfill({ status: 404, body: '' });
      return route.fulfill({ body: fs.readFileSync(file), contentType:
        file.endsWith('.js') ? 'text/javascript' : file.endsWith('.css') ? 'text/css' : 'text/html' });
    }
    if (url.pathname === '/auth/me') {
      return signedIn ? route.fulfill({ json: { email: 'reader@example.com' } })
        : route.fulfill({ status: 401, json: { detail: 'Expired' } });
    }
    if (url.pathname === '/auth/verify') return route.fulfill({ json: { token: 'new-session', user: { email: 'reader@example.com' } } });
    if (url.pathname === '/auth/config') return route.fulfill({ json: { google_client_id: '', email: true } });
    return route.abort();
  });
  if (signedIn) await ctx.addInitScript(() => localStorage.setItem('altaha-session-v1', 'tok'));
  return ctx;
}

/* Signed in, signin.html offers "Carry on" to the destination it settled on. */
async function destFor(page, next) {
  await page.goto('https://altaha.test/signin.html' + (next == null ? '' : '?next=' + encodeURIComponent(next)));
  const link = page.locator('#si-state a.si-btn');
  await link.waitFor();
  return link.getAttribute('href');
}

(async () => {
  const browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH || undefined });
  try {
    {
      const ctx = await context(browser, true);
      const page = await ctx.newPage(), errors = [];
      page.on('pageerror', e => errors.push(e.message));
      for (const [next, want] of [
        ['stock.html?ticker=TCS', 'stock.html?ticker=TCS'],
        ['stock.html?ticker=M%26M#peers', 'stock.html?ticker=M%26M#peers'],
        ['forum.html#t/42', 'forum.html#t/42'],
        ['advisors.html', 'advisors.html'],
        ['//evil.com', HOME],
        ['https:evil.com', HOME],
        ['/\\evil.com', HOME],
        ['javascript:alert(1)', HOME],
        ['https://evil.com/stock.html', HOME],
        ['stock.html?next=//evil.com', HOME],
        ['stock.html?a=https:evil.com', HOME],
        ['stock.html?a=\\evil.com', HOME]
      ]) {
        assert.equal(await destFor(page, next), want, `next=${next}`);
      }
      // A stale next in this tab: an ordinary visit afterwards goes home.
      assert.equal(await destFor(page, 'forum.html#t/42'), 'forum.html#t/42');
      assert.equal(await destFor(page, null), HOME, 'a stale next= steered a later sign-in');
      assert.equal(await page.evaluate(() => sessionStorage.getItem('altaha-signin-next')), null);
      assert.deepEqual(errors, []);
      await ctx.close();
    }

    // The emailed link reopens the page with ?token= and no next: the one kept
    // in this tab is used, then forgotten.
    {
      const ctx = await context(browser, false);
      const page = await ctx.newPage(), errors = [];
      page.on('pageerror', e => errors.push(e.message));
      await page.goto('https://altaha.test/signin.html?next=' + encodeURIComponent('stock.html?ticker=TCS'));
      await page.locator('#si-email').waitFor();
      await page.goto('https://altaha.test/signin.html?token=abc');
      await page.locator('#si-confirm').click();
      const go = page.locator('#si-state a.si-back', { hasText: 'Go now' });
      await go.waitFor();
      assert.equal(await go.getAttribute('href'), 'stock.html?ticker=TCS');
      assert.equal(await page.evaluate(() => sessionStorage.getItem('altaha-signin-next')), null, 'the used next was kept');
      assert.deepEqual(errors, []);
      await ctx.close();
    }
    console.log('signin next: ok');
  } finally {
    await browser.close();
  }
})().catch(e => { console.error(e); process.exit(1); });
