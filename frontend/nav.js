/* Altaha — Navigation

   IDEAS IS THE HOME PAGE (December 2026)
   The site opens on Ideas, drawn by ideas-desk.js: three doors of its own,
   Fundamentals, Technicals & Charts and Intraday Alerts. Alerts moved out
   of Market and into Ideas as its third door, so nobody has to hunt for
   them. The header reads Ideas · Market · Portfolio. The full Alerts page
   (the record, the radar, the owner's controls) is still a tool, now behind
   Ideas at #research/live, one link from the Intraday door.

   Addresses for the doors, which ideas-desk.js keeps current:
     #ideas/fundamentals[/month|results|long]
     #ideas/technicals[/breakout|technical|quick|flow|emerging]
     #ideas/intraday[/select|classic]
   Every address that used to open Alerts (#discover/live, #live, ?go=live,
   go('discover', 'live')) opens the Intraday door instead.

   THE STOCK PICKS PAGE IS GONE
   The lists had a page of their own (tab 'ideas', with the universe-scan
   animation). The home page shows every list now, so that page was removed.
   Its addresses still resolve: #research/ideas, #ideas, ?go=ideas and
   go(x, 'ideas') open Ideas, and one that names a list (#ideas/long,
   #research/ideas/week) opens that list, or the one that replaced it,
   behind its door (picks.js knows which).

   THREE DOORS, ONE QUESTION EACH
   The site used to show four menus, seven header buttons and two strips, and
   a phone got one list of all twenty-five destinations. Everything was on
   offer at once, so nothing stood out. Now there are three doors, each the
   answer to a question somebody actually arrives with, plus a Me menu:

     Market     What is happening today?           (section id: discover)
     Ideas      What should I look at?             (section id: research)
     Portfolio  How am I doing, and what next?     (section id: portfolio)
     Me         Account, settings and learning     (section id: me)

   Each door opens on a page of its own (today / ideahub / money, built by
   doors.js) that previews every tool behind it with one live number or one
   line, and the tool opens on a tap. Nothing was removed: every tool that
   had a tab still has one, in exactly one door.

   THE SECTION IDS DID NOT CHANGE
   Market is still `discover`, Ideas is still `research` and Portfolio is
   `portfolio`, so #discover/deals, #research/query and #portfolio keep
   working, and so does every caller of AltahaNav.go() in this codebase.
   Only the labels and the tabs inside them moved.

   THE FIRST DOOR IS CALLED MARKET
   It was "Today". Market says what is behind it; the day is in its question
   ("What is happening today?"). Its id is still `discover` and its own
   page is still `today`, so no address changed.

   THE THIRD DOOR IS CALLED PORTFOLIO
   It was "My money". Portfolio is the plainer and more familiar word for
   the place your holdings live, so it is the one a reader looks for. Its id
   was always `portfolio`, so no address changed.

   TABS ARE THE DOOR, EXTRAS ARE RARE
   `tabs` are the tools shown in the door's menu and its bar (shell.js) and
   on the door page. `extras` are routable but deliberately quiet: the old Stock
   analysis view, whose search box and market board the header search and
   the Market page now cover.

   OLD ADDRESSES STILL RESOLVE
   ALIASES maps every section id this site has ever put in a URL onto the
   door that now owns it, and a tab id always wins over the section id it
   arrived with, so AltahaNav.go('screener', 'filings') lands on Market ›
   Filings & news whether or not the caller knows the doors exist.

   shell.js renders the visible header from this map; this module owns
   routing and fallback navigation.
*/

(function () {
  'use strict';

  var SECTIONS = [
    {
      id: 'research', label: 'Ideas',
      question: 'What should I look at?',
      blurb: 'What should I look at? Fundamentals, chart setups and today\'s intraday alerts, then every other way to find a stock',
      icon: '<circle cx="12" cy="12" r="9"/><path d="m15.6 8.4-2.3 5-5 2.2 2.3-5Z"/>',
      tabs: [
        { id: 'ideahub',     label: 'Overview',        hint: 'Fundamentals, Technicals & Charts and Intraday Alerts, in three doors' },
        { id: 'quantum',     label: 'Quantum Research', hint: 'Long-only forecasts, portfolio research and paper results' },
        { id: 'calls',       label: 'Track record',    hint: 'Every idea, the day it was made, and its return since' },
        { id: 'query',       label: 'Screener',        hint: 'Pick what you want in a company, or write your own query' },
        { id: 'lenses',      label: 'Investor styles', hint: 'Stocks picked the way great investors pick them, and the ones several styles agree on' },
        { id: 'investors',   label: 'Who owns what',   hint: 'What well-known investors disclosed holding' },
        { id: 'funds',       label: 'Fund houses',     hint: 'What the mutual funds disclosed holding' },
        { id: 'charts',      label: 'Charts',          hint: 'Price charts, drawings, levels and indicators' },
        { id: 'concalls',    label: 'Concalls',        hint: 'Earnings calls summarised, key calls first' }
      ],
      /* There is no Stock picks page any more: Ideas' own page shows every
         list, and its "See all" opens the whole list in place. Whatever
         still asks for the old page ('ideas') gets Ideas' page (see go()). */
      extras: [
        /* The full Alerts page: the record, the stocks testing a level and
           Telegram. The calls themselves are the Intraday door on Ideas'
           own page; this is where its "full alerts desk" link goes. */
        { id: 'live',        label: 'Alerts desk',     hint: 'Every intraday call, the record and the stocks testing a level' },
        /* Price Action now lives inside Ideas, Portfolio Review & Wealth Desk
           as Entry/Stop/Target timing pills & candlestick charts (Option 2).
           Keep the standalone view routable for old bookmarks. */
        { id: 'priceaction', label: 'Price action',    hint: 'Stocks at support or resistance right now, and what the candle there says' }
      ]
    },
    {
      id: 'discover', label: 'Market',
      question: 'What is happening today?',
      blurb: 'What is happening today? Prices, sectors, flows, and everything that happened today',
      icon: '<path d="M3 12h4l3-8 4 16 3-8h4"/>',
      tabs: [
        { id: 'today',    label: 'Overview',          hint: 'The market at a glance, live' },
        { id: 'ipo',      label: 'IPOs',              hint: 'Open and upcoming issues: bidding, grey market and what the prospectus warns about' },
        { id: 'deals',    label: 'Big trades',        hint: 'Bulk and block deals, and who made them' },
        { id: 'wow',      label: 'Order wins',        hint: 'New orders measured against company size' },
        { id: 'flows',    label: 'Money flow',        hint: 'Where FPI, FII and DII money is moving, sector by sector' },
        { id: 'heatmap',  label: 'Market Heatmap',    hint: 'Live Finviz-style NSE sector treemap — see the whole market in 3 seconds' },
        { id: 'battle',   label: 'Stock Battle',      hint: '1v1 head-to-head showdown between any two NSE stocks' },
        { id: 'special',  label: 'Delivery trends',   hint: 'Where delivery is running above normal' },
        { id: 'results',  label: 'Results calendar',  hint: 'Who reports yesterday, today and this week' },
        { id: 'filings',  label: 'Filings & news',    hint: 'Company announcements as they are filed' },
        { id: 'options',  label: 'Options',           hint: 'Option prices and open interest' }
      ],
      extras: [
        { id: 'screener', label: 'Market board',      hint: 'The market board and a stock search box' }
      ]
    },
    {
      id: 'portfolio', label: 'Portfolio',
      question: 'How am I doing, and what next?',
      blurb: 'How am I doing, and what next? Your holdings, your plan and the next rupee',
      icon: '<circle cx="12" cy="12" r="9"/><path d="M12 3v9h9"/>',
      tabs: [
        { id: 'money',     label: 'Overview',          hint: 'Your portfolio, watchlist and plans' },
        { id: 'portfolio', label: 'Portfolio review',  hint: 'A clear call on every holding' },
        { id: 'watchlists', label: 'Watchlists',       hint: 'Live lists you can make, rename, share and play' },
        { id: 'allocate',  label: 'Allocation plan',   hint: 'Where your next rupee should go' },
        { id: 'planner',   label: 'Money planner',     hint: 'The month work becomes optional, and what moves it', brand: 'planner' }
      ],
      extras: []
    },
    {
      id: 'me', label: 'Me',
      question: 'Account, settings and learning',
      blurb: 'How Altaha works, the glossary, and your account',
      icon: '<circle cx="12" cy="8" r="4"/><path d="M4 21c1.5-4 4.5-6 8-6s6.5 2 8 6"/>',
      tabs: [
        { id: 'score',  label: 'How the score works', hint: 'Every pillar and weight, in plain words' },
        { id: 'vocab',  label: 'Glossary',            hint: 'Market terms in plain language' },
        { id: 'social', label: 'Post drafts',         hint: 'Prepare posts for X and Telegram' }
      ],
      extras: []
    }
  ];

  /* The three doors the header and the phone bar show. Me is reached from
     its own button, not as a fourth door. */
  var DOORS = ['research', 'discover', 'portfolio'];

  /* Ideas' own three doors (ideas-desk.js), by the names their addresses use. */
  var PILLARS = ['fundamentals', 'technicals', 'intraday'];

  /* A tool that became part of another tool's page. Convergence (the stocks
     several investor styles agree on) is a section of the Investor styles
     page now: they were two entries for one idea. Its old addresses,
     #research/convergence and go('research', 'convergence'), open that page
     at that section; `sub` in the navigate event says which.

     The Tracker went the same way. "Call log" and "Track record" were two
     entries for one question — what did the ideas do — and are one page now,
     under the id the dated record always had. #research/tracker,
     #portfolio/tracker, ?go=tracker and go(null, 'tracker') all open it. */
  var MOVED = { convergence: 'lenses', tracker: 'calls' };

  /* Every section id this site has ever put in a URL, pointed at the door
     that now owns it. A hash is a promise; breaking one silently is how a
     shared link turns into a bounce. */
  var ALIASES = {
    today:    'discover',
    screener: 'discover',
    stocks:   'research',
    ideas:    'research',
    social:   'me',
    news:     'discover',
    planner:  'portfolio',
    allocate: 'portfolio',
    money:    'portfolio',
    learn:    'me',
    /* Factors was a tool behind Ideas and was removed. #factors and
       ?go=factors open Ideas rather than nothing; #research/factors already
       does, because an unknown tool falls back to its door's first page. */
    factors:  'research',
    /* The Strategy lab was a tool behind Ideas and was removed in December
       2026. #strategies and ?go=strategies open Ideas, like #factors. */
    strategies: 'research'
  };

  var reduced = false;
  try {
    reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  } catch (e) {}

  function $(sel, root) { return (root || document).querySelector(sel); }
  function $id(id) { return document.getElementById(id); }
  function el(tag, cls, txt) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (txt !== undefined) n.textContent = txt;
    return n;
  }

  /* The first screen is Ideas: what to look at, in three doors, with the
     first list's picks already showing. The market itself is one tap away
     (Market in the header, and "Full Market" on the ticker). */
  var HOME = { section: 'research', tab: 'ideahub' };
  var current = { section: HOME.section, tab: HOME.tab };
  var booting = true;
  var HOME_TITLE = document.title;

  /* Every tool on this one page used to share the home page's title, so a
     tab strip, a bookmark and the history list all read the same. A tool
     gets its own name ("Screener · Altaha Screener"; a door's Overview goes
     by the door's name), and the home page keeps the title it was served
     with. The full-window chart (?chart=) names itself. */
  function retitle(section, tabId) {
    if (document.body.classList.contains('fullchart')) return;
    if (section.id === HOME.section && (tabId || HOME.tab) === HOME.tab) { document.title = HOME_TITLE; return; }
    var t = tabId ? tabById(section, tabId) : null;
    var name = t && t.label !== 'Overview' ? t.label : section.label;
    if (name) document.title = name + ' \u00b7 Altaha Screener';
  }

  function allTabs(s) {
    return s.tabs.concat(s.extras || []);
  }

  function rawSection(id) {
    for (var i = 0; i < SECTIONS.length; i++) {
      if (SECTIONS[i].id === id) return SECTIONS[i];
    }
    return null;
  }

  function sectionById(id) {
    return rawSection(id) || rawSection(ALIASES[id]) || SECTIONS[0];
  }

  function ownerOf(tabId) {
    for (var i = 0; i < SECTIONS.length; i++) {
      var t = allTabs(SECTIONS[i]);
      for (var j = 0; j < t.length; j++) {
        if (t[j].id === tabId) return SECTIONS[i];
      }
    }
    return null;
  }

  function tabById(section, tabId) {
    var t = allTabs(section);
    for (var i = 0; i < t.length; i++) {
      if (t[i].id === tabId) return t[i];
    }
    return null;
  }

  function queryGo() {
    try {
      return (new URLSearchParams(location.search).get('go') || '').trim().toLowerCase().replace(/[^a-z]/g, '');
    } catch (e) {
      return '';
    }
  }

  function queryChartsSymbol() {
    try {
      var q = new URLSearchParams(location.search).get('charts');
      return q;
    } catch (e) {
      return null;
    }
  }

  function clickLegacy(tabId, tries) {
    var btn = $id('tab-' + tabId);
    if (btn) {
      btn.click();
      return;
    }
    if ((tries || 0) >= 25) return;
    setTimeout(function () { clickLegacy(tabId, (tries || 0) + 1); }, 200);
  }

  function build() {
    var oldNav = $('.tabnav');
    if (!oldNav) return false;

    oldNav.setAttribute('aria-hidden', 'true');
    oldNav.classList.add('legacy-nav');

    var wrap = el('div', 'navwrap');

    var primary = el('nav', 'navmain');
    primary.setAttribute('role', 'tablist');
    primary.setAttribute('aria-label', 'Products');

    SECTIONS.forEach(function (s) {
      var b = el('button', 'navmain-btn');
      b.type = 'button';
      b.dataset.section = s.id;
      b.setAttribute('role', 'tab');
      b.title = s.question;
      b.innerHTML =
        '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" ' +
        'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + s.icon + '</svg>' +
        '<span class="navmain-lbl">' + s.label + '</span>';
      b.addEventListener('click', function () { go(s.id, null, true); });
      primary.appendChild(b);
    });

    var sub = el('div', 'navsub');
    var subInner = el('nav', 'navsub-inner');
    subInner.setAttribute('role', 'tablist');
    subInner.setAttribute('aria-label', 'Views');
    sub.appendChild(subInner);

    var learn = el('button', 'navlearn');
    learn.type = 'button';
    learn.innerHTML = '<span>Glossary</span>';
    learn.addEventListener('click', function () {
      go('me', 'vocab', true);
    });
    sub.appendChild(learn);

    var blurb = el('p', 'navblurb');

    wrap.appendChild(primary);
    wrap.appendChild(sub);
    wrap.appendChild(blurb);
    oldNav.parentNode.insertBefore(wrap, oldNav);

    return true;
  }

  function markLearn(on) {
    var l = $('.navlearn');
    if (l) l.classList.toggle('on', !!on);
    if (on) {
      document.querySelectorAll('.navmain-btn').forEach(function (b) {
        b.classList.remove('on');
        b.setAttribute('aria-selected', 'false');
      });
      var sub = $('.navsub-inner');
      if (sub) sub.innerHTML = '';
      var blurb = $('.navblurb');
      if (blurb) blurb.textContent = 'Plain-English definitions for every term the scores use.';
      syncMobile('vocab');
    }
  }

  /* Alerts are the Intraday door on Ideas' page. Whatever still asks for
     them the old way (go('discover', 'live'), a lone 'live') lands there; only
     an explicit ('research', 'live') opens the full Alerts page. */
  function isOldAlerts(sectionId, tabId) {
    return (tabId === 'live' && sectionId !== 'research') || (!tabId && sectionId === 'live');
  }

  /* A list's place on Ideas' page, as "door/list" ("fundamentals/long"), from
     a name an old address used; null when it names no list. */
  function listDoor(name) {
    var P = window.AltahaPicks;
    var door = name && P && P.pillarOf ? P.pillarOf(name) : null;
    return door ? door + '/' + P.resolve(name) : null;
  }

  function go(sectionId, tabId, userInitiated, pillar) {
    if (isOldAlerts(sectionId, tabId)) { sectionId = 'research'; tabId = 'ideahub'; pillar = pillar || 'intraday'; }
    // The removed Stock picks page: Ideas' own page stands in for it.
    if (tabId === 'ideas') { sectionId = 'research'; tabId = 'ideahub'; }
    if (pillar && (tabId !== 'ideahub' || PILLARS.indexOf(String(pillar).split('/')[0]) < 0)) pillar = null;
    /* A tab id is more specific than the section id it arrived with, so it
       wins. Old links carry pairs like ('screener', 'funds') that no longer
       agree with each other; the destination is the thing to honour.

       And a lone id that names a tab rather than a product is that tab:
       go('planner') and go('ideas') both predate this structure and both have
       to keep landing where they always did. */
    var s, sub = null, askedSection = sectionId, askedTab = tabId;
    if (!tabId && MOVED[sectionId]) tabId = sectionId;
    if (tabId && MOVED[tabId]) { sub = tabId; tabId = MOVED[tabId]; }
    if (tabId) {
      s = ownerOf(tabId) || sectionById(sectionId);
    } else {
      var asTab = rawSection(sectionId) ? null : ownerOf(sectionId);
      if (asTab) { s = asTab; tabId = sectionId; }
      else s = sectionById(sectionId);
    }
    var target = tabId;
    if (!target || !tabById(s, target)) {
      target = s.tabs.length ? s.tabs[0].id : null;
    }
    var def = target ? tabById(s, target) : null;

    /* The homepage shows Market before the files for every other tool have
       arrived (index.html, WHAT LOADS FIRST). Asked for one of those tools
       in that interval, wait for its files and then go: a view opened ahead
       of the script that fills it would stay empty. */
    var boot = window.AltahaBoot;
    if (boot && boot.ready === false && typeof boot.then === 'function' && target !== HOME.tab && target !== 'today') {
      boot.then(function () { go(askedSection, askedTab, userInitiated, pillar); });
      return;
    }

    markLearn(false);

    // Only deliberate navigation. Restoring a section from the hash on load
    // would otherwise count as a visit to a page nobody chose to open.
    if (userInitiated && window.AltahaTrack) {
      window.AltahaTrack('view_opened', { section: s && s.id, tab: tabId || null });
    }

    /* News & post drafts is a panel over the page rather than a view, so it
       opens rather than switching a tab. */
    if (target === 'social') {
      if (window.AltahaSocial && typeof window.AltahaSocial.open === 'function') {
        window.AltahaSocial.open();
      } else {
        var so = $id('altaha-social-open');
        if (so) so.click();
      }
      current = { section: s.id, tab: target };
      paint(s, target);
      if (userInitiated) { setHash(s.id, target); }
      return;
    }

    /* The planner is the other brand on this page, not a tab in the screener's
       strip, so it is reached through the brand switch. */
    if (def && def.brand === 'planner') {
      var pb = $id('bsw-planner');
      if (pb) pb.click();
      current = { section: s.id, tab: target };
      paint(s, target);
      if (userInitiated) { setHash(s.id, target); scrollToContent(); }
      return;
    }

    var sb = $id('bsw-screener');
    if (sb && !sb.classList.contains('active')) sb.click();

    if (target) clickLegacy(target, 0);

    current = { section: s.id, tab: target };
    paint(s, target, sub || pillar);
    if (userInitiated) {
      if (pillar) setHash('ideas', pillar);
      else setHash(s.id, sub ? target + '/' + sub : target);
      if (!sub) scrollToContent();
    }
  }

  function paint(section, tabId, sub) {
    document.body.dataset.tab = tabId || "";
    // The landing banner belongs to the landing page. Asked for a product —
    // by a link (?go=), an address (#portfolio) or a click — the reader gets
    // the product, not 600px of welcome above it.
    document.body.classList.toggle('at-home', !location.hash && !/[?&]go=/.test(location.search));
    document.querySelectorAll('.navmain-btn').forEach(function (b) {
      var on = b.dataset.section === section.id;
      b.classList.toggle('on', on);
      b.setAttribute('aria-selected', on ? 'true' : 'false');
    });

    var host = $('.navsub-inner');
    if (host) {
      host.innerHTML = '';
      /* An extra that is currently open is shown in the row so the reader can
         see where they are — but only while they are there. */
      var row = section.tabs.slice();
      if (tabId && !row.some(function (t) { return t.id === tabId; })) {
        var extra = tabById(section, tabId);
        if (extra) row.push(extra);
      }
      if (row.length > 1) {
        row.forEach(function (t) {
          var b = el('button', 'navsub-btn' + (t.id === tabId ? ' on' : ''));
          b.type = 'button';
          b.setAttribute('role', 'tab');
          b.setAttribute('aria-selected', t.id === tabId ? 'true' : 'false');
          b.innerHTML = '<span class="navsub-lbl">' + t.label + '</span>' +
                        '<span class="navsub-hint">' + t.hint + '</span>';
          b.addEventListener('click', function () { go(section.id, t.id, true); });
          host.appendChild(b);
        });
      }
      host.parentNode.classList.toggle('empty', row.length <= 1);
    }

    var blurb = $('.navblurb');
    if (blurb) blurb.textContent = section.blurb || '';

    syncMobile(section.id);
    retitle(section, tabId);
    window.dispatchEvent(new CustomEvent('altaha:navigate', { detail: { section: section.id, tab: tabId, sub: sub || null } }));
  }

  function scrollToContent() {
    if (booting) return;
    // A tool behind the sign-in gate (gate.js) is hidden; its card stands in.
    var view = $id('view-' + current.tab);
    if (view && !view.getClientRects().length && $id('altaha-gate')) view = $id('altaha-gate');
    var anchor = document.body.classList.contains('sh-on')
      ? (view || $('main')) : $('.navwrap');
    if (!anchor) return;
    var top = anchor.getBoundingClientRect().top + window.scrollY - (document.querySelector('.sh-chrome')?.offsetHeight || 0) - 12;
    window.scrollTo({ top: Math.max(0, top), behavior: reduced ? 'auto' : 'smooth' });
  }

  var lastWritten = null;

  function hashFor(sectionId, tabId) {
    if (tabId === 'quantum') return '#ideas/quantum';
    return '#' + sectionId + (tabId && tabId !== sectionId ? '/' + tabId : '');
  }

  function setHash(sectionId, tabId) {
    var h = hashFor(sectionId, tabId);
    lastWritten = h;
    if (location.hash !== h) history.pushState(null, '', h);
    document.body.classList.remove('at-home');
  }

  function readHash() {
    var raw = (location.hash || '').replace(/^#/, '').split('/');
    var sectionId = raw[0] || '';
    var tabId = raw[1] || null;
    if (!sectionId) return { section: HOME.section, tab: HOME.tab };

    /* One of Ideas' own doors: #ideas/intraday/select and the like. */
    if (sectionId === 'ideas' && PILLARS.indexOf(tabId) >= 0) {
      return { section: 'research', tab: 'ideahub', sub: raw.slice(1).join('/') };
    }
    /* Where Alerts used to be. */
    if (isOldAlerts(sectionId, tabId)) return { section: 'research', tab: 'ideahub', sub: 'intraday' };

    /* #funds and #screener/funds both mean the same destination. An explicit
       tab slot is the most specific thing in the address, so it is read first
       — the section beside it may be a name this site stopped using. Failing
       that, a bare tab id sitting in the section slot resolves to its owner. */
    /* #ideas/<list> and #research/ideas/<list> named a list on the removed
       Stock picks page: the list opens on Ideas' page, behind its door.
       (Read before the tools: "results" is both the After results list and
       the Results calendar.) */
    if (sectionId === 'ideas' && tabId === 'quantum') return { section: 'research', tab: 'quantum' };
    if (sectionId === 'ideas' && tabId) return { section: 'research', tab: 'ideahub', sub: listDoor(tabId) };
    if (tabId === 'ideas') return { section: 'research', tab: 'ideahub', sub: listDoor(raw[2]) };
    if (tabId) {
      var tabOwner = ownerOf(tabId) || ownerOf(MOVED[tabId]);
      if (tabOwner) return { section: tabOwner.id, tab: tabId };
    }
    if (MOVED[sectionId]) return { section: ownerOf(MOVED[sectionId]).id, tab: sectionId };
    var owner = ownerOf(sectionId);
    if (owner && !rawSection(sectionId)) return { section: owner.id, tab: sectionId };

    /* A bare door id that is also one of its own tools is that tool, which is
       what it meant before the doors had pages of their own: #portfolio has
       always been the holdings review (sign-in, Pro and Advisors link it).
       A door's own page is #portfolio/money, #discover/today,
       #research/ideahub.

       #discover used to be such a tool too: the Setups hub, "Opportunities
       now". That page was removed — Today's own overview shows everything it
       did — so #discover, #discover/discover and ?go=discover all fall
       through to Today's first page rather than to nothing. */
    var self = rawSection(sectionId);
    if (self && tabById(self, sectionId)) return { section: self.id, tab: sectionId };

    var known = rawSection(sectionId) || ALIASES[sectionId];
    return known ? { section: sectionById(sectionId).id, tab: tabId } : null;
  }

  window.addEventListener('hashchange', function () {
    if (location.hash === lastWritten) return;
    var r = readHash();
    if (r) {
      lastWritten = location.hash;
      go(r.section, r.tab, false, r.sub);
    }
  });

  function buildMobile() {
    document.querySelectorAll('.mobnav, .navmob').forEach(function (n) {
      if (n.parentNode) n.parentNode.removeChild(n);
    });

    var bar = el('nav', 'navmob');
    bar.setAttribute('aria-label', 'Products');
    var inner = el('div', 'navmob-inner');
    inner.style.gridTemplateColumns = 'repeat(' + SECTIONS.length + ', 1fr)';

    SECTIONS.forEach(function (s) {
      var b = el('button', 'navmob-btn');
      b.type = 'button';
      b.dataset.section = s.id;
      b.innerHTML =
        '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" ' +
        'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + s.icon + '</svg>' +
        '<span>' + s.label + '</span>';
      b.addEventListener('click', function () { go(s.id, null, true); });
      inner.appendChild(b);
    });

    bar.appendChild(inner);
    document.body.appendChild(bar);
  }

  function syncMobile(activeId) {
    document.querySelectorAll('.navmob-btn').forEach(function (b) {
      b.classList.toggle('on', b.dataset.section === activeId);
    });
  }

  function start() {
    if (!build()) return;

    buildMobile();
    setTimeout(buildMobile, 400);
    setTimeout(buildMobile, 1200);

    var qCharts = queryChartsSymbol();
    var r = readHash();
    var qGo = queryGo();
    /* ?go=portfolio and friends. index.html also clicks the named tab, but
       on its own timer; now that the landing view is routed rather than
       merely painted, whichever ran second used to win, and a shared link
       could open on Market instead of the tool it named. Honouring it here
       makes the answer the same every time. A tab id wins, as everywhere,
       and an explicit #hash wins over both (readHash answers HOME when
       there is no hash at all, so it is asked only when there is one). */
    var hasHash = !!(location.hash || '').replace(/^#/, '');
    if (qCharts != null) go('research', 'charts', false);
    else if (hasHash && r) go(r.section, r.tab, false, r.sub);
    else if (qGo === 'live') go(null, 'live', false);
    else if (qGo && ownerOf(qGo)) go(ownerOf(qGo).id, qGo, false);
    else if (qGo && MOVED[qGo]) go(null, qGo, false);
    else if (qGo && (rawSection(qGo) || ALIASES[qGo])) go(qGo, null, false);
    else if (r) go(r.section, r.tab, false);
    else go(HOME.section, HOME.tab, false);

    var legacy = $('.legacy-nav');
    if (legacy) {
      var WATCH = [];
      SECTIONS.forEach(function (s) {
        allTabs(s).forEach(function (t) { WATCH.push(t.id); });
      });
      new MutationObserver(function () {
        /* The planner is shown by the brand switch, which lives inside this
           same strip and never clears the tab that was lit before it. So the
           moment the planner opens, this observer fires, finds that stale
           tab still marked active, and repaints the bar to it: the planner
           on screen with "Overview" lit above it. While the planner is the
           open view, the strip's tabs say nothing about where the reader is. */
        var pb = $id('bsw-planner');
        if (pb && pb.classList.contains('active')) return;
        var active = null;
        WATCH.forEach(function (t) {
          var b = $id('tab-' + t);
          if (b && b.classList.contains('active')) active = t;
        });
        if (!active || active === current.tab) return;
        var owner = ownerOf(active);
        if (owner) {
          current = { section: owner.id, tab: active };
          paint(owner, active);
        }
      }).observe(legacy, { subtree: true, attributes: true, attributeFilter: ['class'] });
    }

    /* Any button anywhere on the page can name a destination with
       data-goto="tab" or data-goto="section/tab". One delegated handler beats
       a dozen files each reaching for AltahaNav and each getting the
       section-vs-tab question subtly wrong. */
    document.addEventListener('click', function (ev) {
      var b = ev.target && ev.target.closest && ev.target.closest('[data-goto]');
      if (!b) return;
      ev.preventDefault();
      var raw = String(b.dataset.goto || '').split('/');
      var tab = raw.length > 1 ? raw[1] : raw[0];
      var owner = ownerOf(tab);
      go(raw.length > 1 ? raw[0] : (owner ? owner.id : 'research'), tab, true);
    });

    setTimeout(function () { booting = false; }, 600);

    function dropClonedSocial() {
      document.querySelectorAll('.navmain #altaha-social-open').forEach(function (el) {
        if (el.parentNode) el.parentNode.removeChild(el);
      });
      var host = $('.navmain');
      if (host) host.style.gridTemplateColumns = '';
    }
    dropClonedSocial();
    setTimeout(dropClonedSocial, 500);
    setTimeout(dropClonedSocial, 1600);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', start);
  } else {
    start();
  }

  window.AltahaNav = {
    go: go, sections: SECTIONS, aliases: ALIASES, doors: DOORS, pillars: PILLARS, home: HOME,
    current: function () { return { section: current.section, tab: current.tab }; },
    ownerOf: function (tabId) { var o = ownerOf(tabId); return o ? o.id : null; }
  };
})();
