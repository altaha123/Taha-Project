/* Progressive UI enhancements; no scoring changes or additional API polling. */
(function () {
  'use strict';
  const KEY = 'altaha-watchlist-v1';
  // Which account this browser has already handed its offline list to. Set
  // once, at the moment somebody signs in, and never read again for that
  // account — see merge() for why merging twice would undo a removal.
  const ACCOUNT_KEY = 'altaha-watchlist-account-v1';
  // An edit this browser made but never managed to send. On disk, not in a
  // variable: the reader closes the tab, comes back, and the account copy —
  // which never heard about the edit — would otherwise quietly overwrite it.
  const UNSENT_KEY = 'altaha-watchlist-unsent-v1';
  const MAX = 100;
  const normalise = value => String(value || '').trim().toUpperCase();
  const valid = value => /^[A-Z0-9][A-Z0-9.&^=_-]{0,29}$/.test(value);
  function clean(rows) {
    if (!Array.isArray(rows)) return [];
    return [...new Set(rows.filter(x => typeof x === 'string').map(normalise).filter(valid))].slice(0, MAX);
  }
  function matches(row, query, min) {
    return (row.symbol + ' ' + row.name).toLowerCase().includes(query.trim().toLowerCase()) &&
      (!min || (row.score !== '' && Number.isFinite(Number(row.score)) && Number(row.score) >= min));
  }
  // Pure validation functions are also exercised by the dependency-free unit tests.
  if (typeof module !== 'undefined' && module.exports) { module.exports = { clean, matches }; return; }
  function node(tag, cls, text) {
    const n = document.createElement(tag); n.className = cls || '';
    if (text !== undefined) n.textContent = text;
    return n;
  }
  function button(text, fn, cls) {
    const b = node('button', cls || 'ux-button', text); b.type = 'button';
    b.addEventListener('click', fn); return b;
  }
  function read() { try { return clean(JSON.parse(localStorage.getItem(KEY))); } catch (_) { return []; } }
  function write(rows) {
    try { localStorage.setItem(KEY, JSON.stringify(rows)); return true; } catch (_) { return false; }
  }
  const auth = () => (window.AltahaAuth && window.AltahaAuth.authed()) ? window.AltahaAuth : null;
  let saved = read(), toastTimer;
  const toast = node('div', 'ux-toast'); toast.setAttribute('role', 'status');
  toast.setAttribute('aria-live', 'polite'); document.body.append(toast);
  function announce(text) {
    toast.textContent = text; toast.classList.add('on'); clearTimeout(toastTimer);
    toastTimer = setTimeout(() => toast.classList.remove('on'), 3200);
  }
  function dialog(title) {
    const d = node('dialog', 'ux-dialog');
    const head = node('div', 'ux-dialog-head');
    const h = node('h2', '', title); h.id = 'ux-title-' + document.querySelectorAll('.ux-dialog').length;
    d.setAttribute('aria-labelledby', h.id);
    head.append(h, button('Close', () => d.close())); d.append(head);
    document.body.append(d);
    d.addEventListener('click', e => { if (e.target === d) {
      const r = d.getBoundingClientRect();
      if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) d.close();
    } });
    d.addEventListener('close', () => document.body.classList.toggle('ux-modal', !!document.querySelector('dialog[open]')));
    return d;
  }
  function open(d) { if (!d.open) { d.showModal(); document.body.classList.add('ux-modal'); } }
  const watch = dialog('Your watchlist');
  // Where this list actually lives is the one thing a reader cannot guess, and
  // the difference between "I will rebuild it later" and "it is safe".
  const note = node('p', 'ux-note', '');
  watch.append(note);
  function paintNote() {
    note.textContent = auth()
      ? 'Saved to your account. It follows you to any device you sign in on.'
      : 'Saved on this browser only. Sign in and it follows you everywhere and survives a cleared browser.';
  }
  paintNote();
  const list = node('div', 'ux-saved-list'); watch.append(list);
  function renderSaved() {
    list.replaceChildren();
    if (!saved.length) {
      const img = node('img', 'ux-art'); img.src = 'research-illustration.webp';
      img.alt = ''; img.width = 600; img.height = 400; img.loading = 'lazy';
      list.append(img, node('h3', '', 'Keep your next research idea close'),
        node('p', 'ux-note', 'Tap Save on a stock or shortlist card to build your watchlist.'),
        button('Find a stock', () => { watch.close(); document.getElementById('sh-q')?.focus(); }));
    }
    saved.forEach(sym => {
      const row = node('div', 'ux-saved-row'); const a = node('a', '', sym);
      a.href = 'stock.html?ticker=' + encodeURIComponent(sym);
      const remove = button('Remove', () => {
        const index = saved.indexOf(sym);
        if (toggle(sym)) {
          const controls = list.querySelectorAll('button');
          (controls[Math.min(index, controls.length - 1)] || watch.querySelector('button')).focus();
        }
      }); remove.setAttribute('aria-label', 'Remove ' + sym + ' from watchlist');
      row.append(a, remove); list.append(row);
    });
  }
  function sync() {
    document.querySelectorAll('[data-save-stock]').forEach(b => {
      const on = saved.includes(b.dataset.saveStock);
      // Star + label as separate nodes so the star can animate on its own.
      if (!b.querySelector('.sv-star')) {
        b.textContent = '';
        b.append(node('span', 'sv-star'), node('span', 'sv-lbl'));
        b.firstChild.setAttribute('aria-hidden', 'true');
      }
      b.querySelector('.sv-star').textContent = on ? '★' : '☆';
      b.querySelector('.sv-lbl').textContent = on ? 'Saved' : 'Save';
      b.classList.toggle('on', on); b.setAttribute('aria-pressed', String(on));
      b.setAttribute('aria-label', (on ? 'Remove ' : 'Save ') + b.dataset.saveStock + (on ? ' from' : ' to') + ' watchlist');
    }); renderSaved();
  }
  function toggle(sym) {
    sym = normalise(sym); if (!valid(sym)) return false;
    // Read again to avoid overwriting saves made in another tab.
    const current = read(), exists = current.includes(sym);
    if (!exists && current.length >= MAX) { announce('Your watchlist holds ' + MAX + ' stocks. Remove one to add another.'); return false; }
    const next = exists ? current.filter(x => x !== sym) : current.concat(sym);
    if (!write(next)) { announce('Could not save. Browser storage may be unavailable or full.'); return false; }
    saved = next; sync(); announce(sym + (exists ? ' removed from watchlist' : ' added to watchlist'));
    // The screen updated already. The account catches up in the background,
    // because a watchlist that waits for the network to agree feels broken.
    push();
    if (typeof window !== 'undefined' && window.AltahaTrack) {
      window.AltahaTrack('watchlist_changed',
        { ticker: sym, action: exists ? 'removed' : 'added', size: next.length });
    }
    return true;
  }
  function saveButton(sym) {
    const b = button('☆ Save', e => {
      e.stopPropagation();
      if (toggle(sym) && b.classList.contains('on')) {
        // Replay the pop only when a stock is added, not when it is removed.
        b.classList.remove('pop'); void b.offsetWidth; b.classList.add('pop');
      }
    }, 'ux-button svbtn');
    b.dataset.saveStock = normalise(sym); return b;
  }
  /* ── The account copy ───────────────────────────────────────────────────
     localStorage stays the thing the screen reads: it is instant, it works
     offline, and it is all a signed-out reader has. The account is a copy that
     follows behind, so signing in on a new phone brings the list along rather
     than starting an empty one.

     WHY THE MERGE HAPPENS ONCE PER BROWSER
     Somebody saves six names signed out, then signs in: those six have to
     survive, so the first sync merges. Every sync after that adopts the
     account's list instead — because a browser that merged on every load would
     push back a stock removed on another device, and a watchlist that refuses
     to forget a stock is worse than one that forgets everything. */
  let pushing = Promise.resolve();
  const local = key => { try { return localStorage.getItem(key) || ''; } catch (_) { return ''; } };
  function markUnsent(who) {
    try { if (who) localStorage.setItem(UNSENT_KEY, who); else localStorage.removeItem(UNSENT_KEY); } catch (_) {}
  }

  function adopt(symbols) {
    const next = clean(symbols);
    if (next.join() === saved.join()) return;
    if (write(next)) { saved = next; sync(); }
  }

  function who() {
    const a = auth(), user = a && a.user();
    return (user && user.email) || '';
  }

  function push() {
    const a = auth(); if (!a) return;
    const body = JSON.stringify({ symbols: saved });
    pushing = pushing
      .then(() => a.fetch('/me/watchlist', { method: 'PUT', body: body })
        .then(r => { if (!r.ok) throw new Error(String(r.status)); markUnsent(''); }))
      .catch(() => {
        // Not lost — it is on this browser. Said out loud because the star on
        // the button would otherwise promise something that did not happen.
        markUnsent(who());
        announce('Saved on this browser. Your account copy will catch up when the connection does.');
      });
  }

  function pull() {
    paintNote();
    const a = auth(); if (!a) return;
    const me = who();
    if (!me) return;             // /auth/me has not answered yet; its event brings us back
    if (local(ACCOUNT_KEY) !== me) {
      a.fetch('/me/watchlist/merge', { method: 'POST', body: JSON.stringify({ symbols: saved }) })
        .then(r => r.ok ? r.json() : null)
        .then(d => {
          if (!d) return;
          try { localStorage.setItem(ACCOUNT_KEY, me); } catch (_) {}
          markUnsent(''); adopt(d.symbols);
        }).catch(() => {});
      return;
    }
    // An edit this browser never managed to send outranks the account copy,
    // which is simply older than it.
    if (local(UNSENT_KEY) === me) { push(); return; }
    a.fetch('/me/watchlist').then(r => r.ok ? r.json() : null)
      .then(d => { if (d) adopt(d.symbols); }).catch(() => {});
  }

  window.addEventListener('altaha-auth', pull);
  pull();
  // Another computer may have changed the list while this tab sat open.
  let lastPull = Date.now();
  const pullIfStale = () => {
    if (document.visibilityState === 'visible' && Date.now() - lastPull > 20000) { lastPull = Date.now(); pull(); }
  };
  document.addEventListener('visibilitychange', pullIfStale);
  window.addEventListener('focus', pullIfStale);

  window.addEventListener('storage', e => { if (e.key === KEY || e.key === null) { saved = read(); sync(); } });
  function go(section) {
    // Alerts is a door on Ideas' page: the Intraday one (ideas-desk.js).
    if (section === 'alerts') {
      if (window.AltahaNav) window.AltahaNav.go('research', 'ideahub', true, 'intraday');
      else location.href = './#ideas/intraday';
      return;
    }
    if (window.AltahaNav) window.AltahaNav.go(section, null, true);
    else location.href = './#' + section;
  }
  /* The phone bar: Ideas (the home page), Alerts (Ideas with its Intraday
     door open), search in the middle where a thumb rests, Market and
     Portfolio. Me is the round button in the header, on every page. The
     watchlist lives in Me and behind Portfolio; the Watchlist button below
     stays in the Me menu on a desktop, where it always was. */
  const DOORS = [
    ['research',  'Ideas',    '<circle cx="12" cy="12" r="9"/><path d="m15.6 8.4-2.3 5-5 2.2 2.3-5Z"/>'],
    ['alerts',    'Alerts',   '<path d="M18 8a6 6 0 1 0-12 0c0 7-3 9-3 9h18s-3-2-3-9"/><path d="M13.7 21a2 2 0 0 1-3.4 0"/>'],
    ['discover',  'Market',   '<path d="M3 12h4l3-8 4 16 3-8h4"/>'],
    ['portfolio', 'Portfolio', '<circle cx="12" cy="12" r="9"/><path d="M12 3v9h9"/>']
  ];
  const icon = d => '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" ' +
    'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + d + '</svg>';
  const bar = node('nav', 'ux-bottom'); bar.setAttribute('aria-label', 'Main');
  const ind = node('span', 'ux-bottom-ind'); ind.setAttribute('aria-hidden', 'true');
  function barButton(label, svgPath, fn, cls) {
    const b = button('', fn, cls || 'ux-tab'); b.innerHTML = icon(svgPath) + '<span>' + label + '</span>';
    b.setAttribute('aria-label', label); return b;
  }
  const doorButtons = DOORS.map(([id, label, path]) => barButton(label, path, () => go(id)));
  const searchButton = barButton('Search', '<circle cx="11" cy="11" r="7"/><path d="m20 20-4.2-4.2"/>',
    () => (window.AltahaShell && window.AltahaShell.focusSearch ? window.AltahaShell.focusSearch() : document.getElementById('sh-q')?.focus()),
    'ux-tab ux-fab');
  bar.append(ind, doorButtons[0], doorButtons[1], searchButton, doorButtons[2], doorButtons[3]); document.body.append(bar);
  const desktopSave = button('Watchlist', () => open(watch), 'ux-button ux-desktop-save');
  document.querySelector('.sh-right')?.prepend(desktopSave);
  // One way in for the Me menu, the phone sheet and the Portfolio door. On the
  // main page the Watchlists tab (watchlists.js) is the destination; this
  // dialog is what pages without that tab still open.
  window.AltahaWatchlist = {
    open: () => (window.AltahaWatchlists ? window.AltahaWatchlists.show() : open(watch)),
    // watchlists.js edits this same list from its own page, then asks this
    // file to repaint the stars and send the account copy.
    reload: () => { saved = read(); sync(); push(); },
    symbols: () => saved.slice()
  };
  if (!document.getElementById('view-watchlists')) {
    const all = node('a', 'ux-note', 'Open all your watchlists ›');
    all.href = './?go=watchlists';
    watch.append(all);
  }
  const SLOT = { research: 0, alerts: 1, discover: 3, portfolio: 4 };
  /* Ideas with its Intraday door open is the Alerts button's, not Ideas'. */
  let lastSection = '', intraday = false;
  function active(section) {
    lastSection = section;
    const which = section === 'research' && intraday ? 'alerts' : section;
    doorButtons.forEach((b, i) => {
      if (which === DOORS[i][0]) b.setAttribute('aria-current', 'page');
      else b.removeAttribute('aria-current');
    });
    const slot = SLOT[which];
    ind.style.opacity = slot === undefined ? '0' : '1';
    if (slot !== undefined) ind.style.transform = 'translateX(' + (slot * 100) + '%)';
  }
  /* An old hash still says #screener or #ideas. nav.js publishes the map from
     those to the door that now owns them; reading it here beats keeping a
     second copy that can drift. */
  function product(raw) {
    if (!raw) return 'research';
    const aliases = (window.AltahaNav && window.AltahaNav.aliases) || {};
    const owner = window.AltahaNav && window.AltahaNav.ownerOf ? window.AltahaNav.ownerOf(raw) : null;
    return aliases[raw] || owner || raw;
  }
  intraday = /^#ideas\/intraday/.test(location.hash) || /^#(discover\/)?live$/.test(location.hash);
  active(/\/stock(\.html|-[^\/]+)?$/.test(location.pathname) ? '' : product(location.hash.slice(1).split('/')[0]));
  window.addEventListener('altaha:navigate', e => {
    const d = e.detail || {};
    if (d.tab !== 'ideahub') intraday = false;
    else if (d.sub) intraday = String(d.sub).split('/')[0] === 'intraday';
    active(d.section);
  });
  window.addEventListener('altaha:pillar', e => { intraday = !!(e.detail && e.detail.pillar === 'intraday'); if (lastSection === 'research') active('research'); });

  const ticker = window.AltahaPageTicker ? window.AltahaPageTicker()
    : new URLSearchParams(location.search).get('ticker');
  if (ticker && valid(normalise(ticker))) document.querySelector('.stk-id')?.append(saveButton(ticker));

  // Filter only the rows already returned by the active shortlist/horizon.
  const rows = document.getElementById('idearows');
  if (rows) {
    const controls = node('div', 'ux-filterbar');
    const filters = dialog('Filter this shortlist');
    const queryLabel = node('label', 'ux-field', 'Company or symbol');
    const query = node('input'); query.type = 'search'; query.placeholder = 'Search this shortlist'; queryLabel.append(query);
    const scoreLabel = node('label', 'ux-field', 'Minimum conviction score');
    const score = node('select');
    [0, 50, 60, 70, 80, 90].forEach(v => { const opt = node('option', '', v ? v + '+' : 'Any score'); opt.value = v; score.append(opt); });
    scoreLabel.append(score);
    const count = node('p', 'ux-note'); count.setAttribute('role', 'status');
    const chips = node('div', 'ux-chips');
    const empty = node('div', 'ux-empty'); empty.hidden = true;
    empty.append(node('h3', '', 'No stocks match these filters'), node('p', 'ux-note', 'Try a lower score or clear your search.'), button('Clear filters', reset));
    const show = button('Show results', () => filters.close());
    const foot = node('div', 'ux-dialog-foot'); foot.append(button('Clear filters', reset), show);
    filters.append(queryLabel, scoreLabel, node('p', 'ux-note', 'Filters apply to the currently loaded shortlist. CSV export includes the full shortlist.'), count, foot);
    controls.append(button('Filters', () => open(filters)), chips);
    rows.before(controls); rows.after(empty);
    function reset() { query.value = ''; score.value = '0'; apply(); }
    function apply() {
      let visible = 0; const cards = rows.querySelectorAll('.idea');
      cards.forEach(card => {
        card.hidden = !matches({ symbol: card.dataset.t || '', name: card.dataset.name || '', score: card.dataset.score ?? '' }, query.value, Number(score.value));
        if (!card.hidden) visible++;
      });
      count.textContent = visible + ' of ' + cards.length + ' stocks';
      show.textContent = 'Show ' + visible + ' results'; empty.hidden = !cards.length || visible > 0;
      chips.replaceChildren();
      if (query.value.trim()) chips.append(button('Search: ' + query.value.trim() + ' ×', () => { query.value = ''; apply(); }));
      if (Number(score.value)) chips.append(button('Score: ' + score.value + '+ ×', () => { score.value = '0'; apply(); }));
    }
    function enhance() {
      rows.querySelectorAll('.idea').forEach(card => {
        if (!card.querySelector('[data-save-stock]') && valid(normalise(card.dataset.t)))
          card.querySelector('.idearow-actions')?.prepend(saveButton(card.dataset.t));
      });
      apply(); sync();
    }
    query.addEventListener('input', apply); score.addEventListener('change', apply);
    // Observe only list replacement, not the text/controls added by this module.
    new MutationObserver(enhance).observe(rows, { childList: true }); enhance();
  }

  // A compact first-visit guide below search; never blocks research.
  const host = document.getElementById('view-screener');
  let dismissed = false; try { dismissed = localStorage.getItem('altaha-guide-dismissed') === '1'; } catch (_) {}
  if (host && !dismissed) {
    const guide = node('aside', 'ux-guide');
    const img = node('img', 'ux-art'); img.src = 'research-illustration.webp'; img.alt = ''; img.width = 600; img.height = 400; img.loading = 'lazy';
    const content = node('div'); content.append(node('h2', '', 'A clearer way to research'));
    const steps = node('ol');
    ['Search a company to open its analysis.', 'Read the score, then expand the checks behind it.', 'Save stocks to revisit in your watchlist.'].forEach(t => steps.append(node('li', '', t)));
    content.append(steps, button('Got it', () => { guide.remove(); try { localStorage.setItem('altaha-guide-dismissed', '1'); } catch (_) {} }));
    guide.append(img, content); host.querySelector('.hint')?.after(guide);
  }
  const chart = document.getElementById('s-chart');
  if (chart) {
    const expand = button('Expand chart', () => {
      const on = chart.classList.toggle('ux-chart-expanded');
      expand.textContent = on ? 'Collapse chart' : 'Expand chart'; expand.setAttribute('aria-expanded', String(on));
    }); expand.setAttribute('aria-expanded', 'false'); chart.querySelector('h2')?.after(expand);
  }
  sync();
})();
