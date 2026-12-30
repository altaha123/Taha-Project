/* ═══════════════════════════════════════════════════════════════════════════
   Altaha — the Ideas desk (the home page)

   WHAT THIS IS
   Fundamentals and Technicals share a strategy selector, an illustrated
   example and the ranked results. Intraday shows today's tape and alerts.
   The example is independent of quotes, market data and the signal chart.

   It always opens on Fundamentals with the first list's picks already
   showing. It does not change door with the time of day: a page that moves
   on its own is a page nobody learns.

   THE WHOLE LIST, IN PLACE
   A list shows its top five. "See all" opens the rest right there, under
   the same heading; there is no second page for the lists. (There was one,
   Stock picks, with the universe-scan animation above it. It went in
   December 2026, and every address it had opens the same list here.)

   WHERE THE NUMBERS COME FROM
   The picks are picks.js's requests (/ideas?horizon=…). A tested
   record is printed only where the server sends one; a list being measured
   says so. The price and the day's move beside a pick are /watchlist/quotes,
   the feed Market's watchlist already reads. The calls are /intraday/status
   and /breakouts/status, read and judged with alerts-logic.js, the same
   decisions the full Alerts page makes. Nothing is invented, and a figure
   that cannot be read is a dash, never a zero.

   SIGNED OUT
   Alerts are for members (gate.js). Signed out, the Intraday door is not a
   locked box: it shows the day's counts, the tape's marks without names, one
   call that has already finished (yesterday's news by the time anyone reads
   it), two blurred stand-ins drawn from nothing, and a way to sign in. A call
   still in play is never written into the page for a signed-out reader.

   ADDRESSES (nav.js reads them; this file keeps them current)
     #ideas/fundamentals[/month|results|long|transformation]
     #ideas/technicals[/alpha20|breakout|technical|quick|flow|emerging|beta]
     #ideas/intraday[/select|classic]
   and the old ones: #discover/live, #live and ?go=live open Intraday;
   #research/ideas/long, #ideas/long and #ideas/week (the Stock picks page's)
   open that list, or the one that replaced it, behind its door.

   RUNNING THINGS (the owner)
   Every reader sees when the lists were last ranked. A browser holding the
   admin key (localStorage 'altaha-admin-key', the one the Alerts page and
   the Stock picks page already use; "Owner" at the foot of the page sets
   it) also gets the buttons that run things: a fresh universe scan on the
   Fundamentals and Technicals doors (/scan/start, which ranks every list),
   and the live scanner's Start and Scan once on the Intraday door. A
   refusal (a scan already cached, too little memory) is said in words with
   the one override it allows, as the Stock picks page does.

   TELEGRAM
   The Intraday door carries the join button for the public channel, from
   the server's own link (/breakouts/status telegram.join_url), and only
   ever a t.me address.

   NOTHING HERE IS A RECOMMENDATION
   Lists and calls are measurements. Every word describes; none advises.
   ═══════════════════════════════════════════════════════════════════════════ */

(function () {
  'use strict';
  if (window.AltahaIdeasDesk) return;

  var API = (typeof API_BASE !== 'undefined' && API_BASE) ? API_BASE
    : (window.API_BASE || 'https://taha-project.onrender.com');

  /* ── The three doors and what is behind them ──────────────────────────── */

  var PILLARS = [
    { id: 'fundamentals', name: 'Fundamentals', short: 'Fundamentals', lists: ['month', 'results', 'long', 'transformation'], unit: 'active picks' },
    { id: 'technicals', name: 'Technicals & Charts', short: 'Charts', lists: ['alpha20', 'breakout', 'technical', 'quick', 'flow', 'emerging', 'beta'], unit: 'active setups' },
    { id: 'intraday', name: 'Swing & Radar', short: 'Alerts', lists: [], unit: '' }
  ];
  var IDS = PILLARS.map(function (p) { return p.id; });
  /* The removed Stock picks page's addresses: #ideas, #ideas/<list>, #research/ideas[/<list>]. */
  var OLD_PICKS = /^#(?:research\/ideas(?:\/|$)|ideas(?:$|\/(?!fundamentals|technicals|intraday)))/;
  var LANES = ['swing', 'select', 'classic'];

  /* One line each, in plain words, faithful to the server's own description
     of the list (leaders.LISTS). The hold is the one each list was tested on.
     "Technicals" shows as Trend Pullbacks, so a door called Technicals never
     has a list called Technicals inside it; its key is unchanged. */
  var STRATS = {
    alpha20: { label: 'Alpha 20 · Demat Recoil', hold: '20 sessions', line: 'Long only. Waits for market-wide demat profit breadth to wash out or turn, then selects up to three uncorrelated agile NSE shares (₹5–250 Cr turnover) targeting +10% net in 20 sessions.' },
    beta: { label: 'Beta proprietary technique', hold: '5 sessions', line: 'Long only. Over five sessions, which NSE shares could rise 10% before falling 5% from the next open?' },
    transformation: { label: 'Business Transformation', hold: 'Volume breakout', line: 'A company reports expansion, production or an incentive approval, then breaks out on high volume within 20 sessions.' },
    month:     { label: 'Swing / This Month', hold: '~ 1 month', line: 'Growing small & mid-cap leaders in sectors attracting money, ranked higher after a pullback.' },
    results:   { label: 'After Results', hold: '~ 1 month', line: 'Companies whose results showed real growth, ranked on how the market took them.' },
    long:      { label: 'Long Term', hold: '~ 1 year', line: 'High-return compounders backed by cash, growth and modest debt, in a rising trend.' },
    breakout:  { label: 'Breakouts', hold: '1–2 weeks', line: '5–15 session tight coils, high-tight flags and breakout retests igniting on volume shock.' },
    technical: { label: 'Trend Pullbacks', hold: '1–2 weeks', line: 'Power surges pausing in low-volume dry-up flags or bouncing green off rising EMAs.' },
    quick:     { label: 'Swing Dips', hold: '2–5 days', line: 'Uptrend stocks printing an early green reversal candle off support after a short flush.' },
    flow:      { label: 'Money Flow', hold: '1–2 weeks', line: 'Silent range accumulation, high-delivery surges and multi-day institutional participation.' },
    emerging:  { label: 'Emerging', hold: '1–2 weeks', line: 'Recent listings, IPO/long bases, awakening mid/small-caps and first post-breakout pullbacks.' }
  };

  /* A small sketch of each chart setup (Technicals & Charts — 6 setups). Drawn
     in token-coloured classes (.k-gain, .k-loss, .k-hl, .k-mute) so both
     Ivory & Navy and Midnight & Cognac read cleanly. */
  var SKETCH = {
    alpha20:
      '<path class="k-mute k-dash" d="M4 10h56"/>' +
      '<path class="k-loss" d="M5 16l10 14 7 5"/>' +
      '<path class="k-gain" d="M22 35l9-9 7 2L56 8"/><circle class="k-dot" cx="22" cy="35" r="2.6"/><circle class="k-dot" cx="56" cy="8" r="2.6"/>',
    beta:
      '<path class="k-mute k-dash" d="M5 9H59"/><path class="k-gain" d="M5 32l12-8 9 4L43 6l7 12 9-3"/>' +
      '<circle class="k-dot" cx="43" cy="6" r="2.6"/>',
    breakout:
      '<rect class="k-box" x="5" y="17" width="31" height="15" rx="2"/>' +
      '<path class="k-mute" d="M7 28l5-7 5 6 5-7 5 6 5-6 3 3"/>' +
      '<path class="k-gain" d="M35 24l8-11 5 3 10-11"/><path class="k-gain" d="M52 5h6v6"/>',
    technical:
      '<path class="k-hl k-dash" d="M4 35C18 33 32 26 60 9"/>' +
      '<path class="k-gain" d="M4 31l8-9 6 4 8-10 6 6 7 4 6-9 7-7 8-6"/>' +
      '<circle class="k-dot" cx="39" cy="26" r="2.6"/>',
    quick:
      '<path class="k-hl k-dash" d="M4 30h56"/>' +
      '<path class="k-mute" d="M4 11l9-3 8 4"/><path class="k-loss" d="M21 12l9 16"/>' +
      '<path class="k-gain" d="M30 28l9-11 7 3 12-11"/><circle class="k-dot" cx="30" cy="28" r="2.6"/>',
    flow:
      '<rect class="k-bar0" x="6" y="27" width="7" height="8" rx="1.5"/>' +
      '<rect class="k-bar0" x="17" y="23" width="7" height="12" rx="1.5"/>' +
      '<rect class="k-bar1" x="28" y="18" width="7" height="17" rx="1.5"/>' +
      '<rect class="k-bar2" x="39" y="12" width="7" height="23" rx="1.5"/>' +
      '<rect class="k-bar2" x="50" y="5" width="7" height="30" rx="1.5"/>',
    emerging:
      '<path class="k-mute k-dash" d="M4 8h56"/>' +
      '<path class="k-gain" d="M4 35c10 0 16-2 23-8s12-12 20-15 9-2 11-2"/>' +
      '<circle class="k-dot" cx="58" cy="10" r="2.6"/>'
  };

  /* Matching mini-pictures for the 4 Fundamentals lists (uses .idk-fsketch so
     every strategy tile across both desks carries a systematic visual cue). */
  var FSKETCH = {
    transformation:
      '<path class="k-mute k-dash" d="M4 17h56"/>' +
      '<path class="k-hl" d="M5 27l10-7 8 5 9-4 8 2L55 6"/>' +
      '<rect class="k-bar2" x="51" y="20" width="7" height="15" rx="1.5"/>',
    month:
      '<path class="k-mute k-dash" d="M4 29h56"/>' +
      '<path class="k-hl" d="M5 26Q18 10 31 20T58 9"/>' +
      '<circle class="k-dot" cx="58" cy="9" r="2.6"/>',
    results:
      '<rect class="k-bar0" x="7" y="25" width="9" height="10" rx="1.5"/>' +
      '<rect class="k-bar0" x="20" y="21" width="9" height="14" rx="1.5"/>' +
      '<rect class="k-bar1" x="33" y="16" width="9" height="19" rx="1.5"/>' +
      '<rect class="k-bar2" x="46" y="6" width="9" height="29" rx="1.5"/>',
    long:
      '<path class="k-mute k-dash" d="M4 34C22 33 40 28 60 18"/>' +
      '<path class="k-gain" d="M5 33C20 31 36 22 58 7"/>' +
      '<circle class="k-dot" cx="58" cy="7" r="2.6"/>'
  };

  /* Pattern illustrations, deliberately independent of quotes and daily
     candles. The small drawings in the menu stay visible in both themes. */
  var PATTERNS = {
    // Heights in the illustration, never used for prices or ranking.
    month: { caption: 'Pullback', mark: 13,
      line: [14,22,18,32,28,35,46,42,51,63,56,51,42,38,53,51,64,69,65,77,82] },
    results: { caption: 'Results', mark: 11,
      line: [14,23,18,20,31,26,27,33,28,35,32,62,57,54,65,70,67,73,68,77,83] },
    long: { caption: 'Growth', mark: 14,
      line: [7,11,10,14,19,15,22,25,21,32,36,29,38,44,41,52,50,62,70,67,85] },
    transformation: { caption: '20-day high', level: 48, mark: 15,
      line: [19,25,20,29,38,29,24,31,40,28,26,34,38,33,40,62,68,64,71,80,83] },
    breakout: { caption: 'Resistance', level: 52, mark: 15,
      line: [13,23,31,46,32,24,34,45,32,38,46,39,44,40,45,68,62,72,76,68,84] },
    technical: { caption: 'Support', level: 38, mark: 14,
      line: [6,13,16,27,23,35,48,42,56,68,62,53,50,43,44,53,60,58,70,78,81] },
    quick: { caption: 'Reversal', mark: 13,
      line: [33,42,39,46,51,50,63,65,56,44,28,17,11,34,48,54,51,62,69,66,77] },
    flow: { caption: 'Volume', mark: 13,
      line: [18,24,20,31,22,28,37,34,29,38,37,45,39,49,55,53,57,64,67,75,72] },
    emerging: { caption: 'Base', level: 37, mark: 14,
      line: [53,35,28,18,24,19,27,21,15,24,28,21,25,28,43,61,55,49,57,73,82] }
  };

  function exampleHTML(key) {
    var model = PATTERNS[key], values = model.line, x = function (i) { return 10 + 15 * i; };
    var candles = !!SKETCH[key] || key === 'transformation';
    var coords = values.map(function (v, i) { return x(i) + ',' + (98 - v); });
    var mark = model.mark, guide = model.level ? 98 - model.level : 98 - values[mark];
    var path = 'M' + coords.join(' L');
    var plot = values.map(function (v, i) {
      var prior = i ? values[i - 1] : v - 5;
      var top = 98 - Math.max(prior, v), h = Math.max(2, Math.abs(prior - v));
      var height = i === mark ? 28 : 3 + (i * 7 % 9) + (i > mark ? 6 : 0);
      if (key === 'flow') height = 3 + i + (i * 3 % 7);
      if (key === 'long' || key === 'results') height = 3 + Math.round(v / 4);
      var wick = 3 + (i % 3);
      return '<g class="idk-print' + (v < prior ? ' down' : '') + '" style="--at:' + (i * 65) + 'ms">' +
        '<rect class="idk-volume" x="' + (x(i)-4) + '" y="' + (133-height) + '" width="8" height="' + height + '" rx="1"/>' +
        (candles ? '<path stroke="currentColor" stroke-width="1.4" d="M' + x(i) + ' ' + (top-wick) + 'v' + (h+2*wick) + '"/>' +
          '<rect x="' + (x(i)-4) + '" y="' + top + '" width="8" height="' + h + '" rx="1"/>' : '') +
        '</g>';
    }).join('');
    var labelY = model.level && key !== 'emerging' ? guide - 9 : 18;
    var guidePath = model.level ? 'M3 ' + guide + ' H317' : 'M' + x(mark) + ' 14V133';
    return '<div class="idk-example">' +
      '<svg viewBox="0 0 322 140" role="img" aria-label="' + esc(STRATS[key].label) + ' illustration with volume bars. Example only.">' +
        '<defs><pattern id="idk-grid" width="30" height="24" patternUnits="userSpaceOnUse">' +
          '<path d="M30 0H0V24" fill="none" stroke="var(--flow-line)" stroke-width=".75"/></pattern>' +
          '<linearGradient id="idk-fill" x2="0" y2="1"><stop stop-color="var(--flow-positive)" stop-opacity=".35"/>' +
          '<stop offset="1" stop-color="var(--flow-positive)" stop-opacity="0"/></linearGradient></defs>' +
        '<rect width="322" height="134" fill="url(#idk-grid)"/>' +
        '<path class="idk-guide" d="' + guidePath + '"/>' +
        '<text x="' + (model.level ? 6 : x(mark)-8) + '" y="' + labelY + '" text-anchor="' + (model.level ? 'start' : 'end') + '">' + model.caption + '</text>' +
        (candles ? '' : '<path d="' + path + 'V103H10Z" fill="url(#idk-fill)"/>' +
          '<path class="idk-trace" d="' + path + '" pathLength="1"/>') +
        plot + '<circle class="idk-ripple" cx="' + x(mark) + '" cy="' + guide + '" r="10"/>' +
        '<circle cx="' + x(mark) + '" cy="' + guide + '" r="4" fill="var(--flow-gold)" stroke="var(--flow-depth)" stroke-width="1.5"/>' +
      '</svg><div class="idk-caption">Illustration' +
      '<button type="button" data-replay aria-label="Replay ' + esc(STRATS[key].label) + ' animation">' +
      '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 12a9 9 0 1 1 3 6.7M3 5v7h7"/></svg>Replay</button></div></div>';
  }

  function betaDate(date) {
    return new Date(date + 'T00:00:00Z').toLocaleDateString('en-IN',
      { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' });
  }

  function betaChart(d) {
    var p = d && d.proof;
    if (!p) return '';
    function bar(label, value, colour) {
      if (!finite(value)) return '';
      var pct = Number(value);
      return '<div><span>' + label + '</span><i aria-hidden="true"><i style="width:' +
        Math.min(100, Math.max(0, pct)) + '%;background:var(--flow-' + colour + ')"></i></i>' +
        '<b>' + pct.toFixed(1) + '%</b></div>';
    }
    return '<div class="idk-beta-chart"><strong>+10% first · ' + Number(p.signals).toLocaleString('en-IN') + ' signals</strong>' +
      bar('Beta upside', p.first_pct, 'positive') +
      bar('Previous Beta', p.matched_prior.first_pct, 'secondary') +
      bar('Range alone', p.matched_atr.first_pct, 'gold') +
      bar('All eligible', p.matched_pct, 'secondary') +
      '<small>Same dates · before a 5% fall · exploratory replay</small></div>';
  }

  function betaContext(r) {
    var c = r.context || {}, facts = [];
    if (c.sector) facts.push(esc(c.sector));
    if (finite(c.sector_shift)) facts.push('Sector turnover share ' + esc(c.sector_shift) + '× its 60-day norm');
    if (finite(c.delivery_pct)) facts.push('Delivery ' + esc(c.delivery_pct) + '%');
    if (finite(c.delivery_x)) facts.push('Delivered value ' + esc(c.delivery_x) + '×');
    if (finite(c.revenue_yoy)) facts.push('Sales ' + signed(c.revenue_yoy) + ' YoY');
    if (finite(c.profit_yoy)) facts.push('Profit ' + signed(c.profit_yoy) + ' YoY');
    if (c.results_due) facts.push('Results due ' + betaDate(c.results_due));
    return (facts.length ? '<p>' + facts.join(' · ') + '</p>' : '') +
      (c.events || []).map(function (item) {
        return '<p><b>' + esc(item.kind) + '</b> · ' + betaDate(item.at.slice(0, 10)) + ' · ' + esc(item.text) + '</p>';
      }).join('');
  }

  function betaCheck(button) {
    var d = S.lists.beta, symbol = button.dataset.symbol, key = button.dataset.betaCheck;
    var output = button.nextElementSibling;
    button.disabled = true;
    output.textContent = 'Checking…';
    var ticker = encodeURIComponent(symbol);
    var read = key === 'bar' ? getJSON('/ideas/beta?confirm=' + ticker, 25000).then(function (result) {
      var c = result && result.session === d.session && result.confirmation;
      if (!c || c.symbol !== symbol) return 'No completed session bar available. Check again after 09:20 IST.';
      return 'Open ' + px(c.opening) + ' · +10% level ' + px(c.target) + ' · ' + c.at + ' IST close ' +
        px(c.close) + (c.above_high ? ' above' : ' at or below') + ' the prior high. ' +
        (c.volume_x ? 'Breakout confirmed at ' + c.volume_x + '× typical volume for this slot.'
          : 'Breakout unconfirmed. Requires a close above the prior high by less than 6%, at least ₹10 lakh traded and 2× the usual volume for this slot.');
    }) : getJSON('/options/expiries?ticker=' + ticker).then(function (exp) {
      var expiry = exp && exp.ticker === symbol && (exp.expiries || []).find(function (x) { return x >= d.session; });
      if (!expiry) return null;
      return getJSON('/options/chain?ticker=' + ticker + '&expiry=' + encodeURIComponent(expiry)).then(function (chain) {
        if (!chain || chain.ticker !== symbol || chain.expiry !== expiry || !finite(chain.pcr_oi)) return null;
        return betaDate(expiry) + ' expiry · Put/call open interest ' + chain.pcr_oi +
          ' · Contracts can include hedges. This ratio alone does not establish direction.';
      });
    });
    read.then(function (value) {
      output.textContent = value || 'Options unavailable for this share or feed.';
    }).catch(function () { output.textContent = 'Check unavailable.'; })
      .finally(function () { button.disabled = false; });
  }

  function betaRow(r, i, d) {
    var symbol = esc(r.symbol), context = betaContext(r);
    function check(key, label) {
      return '<div class="idk-beta-filter"><button type="button" class="idk-peek-btn" data-symbol="' + symbol +
        '" data-beta-check="' + key + '">' + label + '</button><span role="status"></span></div>';
    }
    return '<li class="idk-beta-row"><b class="idk-rank">' + (i + 1) + '</b><div>' +
      '<a class="idk-peek-open" href="stock.html?ticker=' + encodeURIComponent(r.symbol) + '" data-t="' +
      symbol + '">' + symbol + ARROW + '</a> <span>' + esc(r.name) + '</span>' +
      '<div class="idk-peek-stats"><span>Avg. range ' + esc(r.atr_pct) + '%</span>' +
      '<span>Upside score ' + esc(r.target_first_pct) + '%</span><span>5 days ' + signed(r.week_pct) +
      '</span><span>Volume ' + esc(r.volume_x) + '×</span></div></div>' +
      '<div class="idk-beta-close">' + px(r.close) + '<small class="' + tone(r.change_pct) + '">' +
      signed(r.change_pct) + '</small></div>' +
      '<details class="idk-history idk-beta-detail" data-beta-stock="' + symbol + '"><summary>Setup &amp; live checks</summary>' +
      '<p>Prior high ' + px(r.prior_high) + ' · 5-day return vs market median ' + signed(r.relative_pct) +
      ' · 3-day vs 20-day range ' + esc(r.range_ratio) + '× · Up/down return volatility ' + esc(r.asymmetry) +
      '× · Median turnover ₹' + esc(r.turnover_cr) + ' cr</p>' +
      '<p><b>Current context</b> · Separate from the ranking and historical test. Coverage varies.</p>' +
      (context || '<p>No dated company updates available.</p>') +
      (d.opened ? check('bar', 'Check 5-minute breakout') : '<p>Opening price and breakout checks start after 09:20 IST on ' + betaDate(d.session) + '.</p>') +
      check('oi', 'Check options interest') +
      safeBoxHTML(r.close, Math.max(5 + d.proof.cost_pct, -d.proof.worst_five_mean_pct), 'historical stress estimate using the last close') +
      '</details></li>';
  }

  function betaStudy(p) {
    var decline = p.decline, exits = p.exits;
    return '<details class="idk-history idk-beta-study"><summary>How Beta was tested</summary>' +
      '<p><b>Selection</b> · At least one eligible share must score 30% or more. Among shares scoring at least 20%, ' +
      'Beta takes up to three with the widest 20-day average true range as a percentage of price. It skips a share if its ' +
      '20 daily returns have a correlation of 0.85 or more with a higher pick. Scores are model estimates and can be miscalibrated.</p>' +
      '<p>Beta uses 21 continuous NSE EQ sessions, a ₹50 minimum close, ₹5 crore traded today and ₹10 crore median turnover ' +
      'in the previous 20 sessions. It checks momentum, breakouts, range compression, up and down volatility, trading volume and breadth.</p>' +
      '<p><b>Walk-forward replay</b> · Annual fits used completed outcomes since 2012 through the prior year. From ' +
      betaDate(p.start) + ' through ' + betaDate(p.through) + ', ' + Number(p.target) + ' of ' + Number(p.signals) +
      ' signals reached +10% first. ' + Number(p.stop) + ' reached −5% first and ' + Number(p.time) +
      ' expired at the fifth close. ' + Number(p.unknown) + ' unverified signals count as misses and have no simulated return.</p>' +
      '<p>Ignoring the stop, ' + esc(p.touch_pct) + '% touched +10% and ' + esc(p.finish_pct) +
      '% closed there or higher on session five. On the same dates, ranking by range alone had ' + Number(p.matched_atr.target) +
      ' target-first hits. The earlier Beta had ' + Number(p.matched_prior.target) + '.</p>' +
      '<p>When the market median fell at least 3% in five sessions, ' + Number(decline.target) + ' of ' +
      Number(decline.signals) + ' signals reached +10% first across ' + Number(decline.dates) +
      ' dates. This optional filter only hides the list outside those conditions.</p>' +
      '<p><b>Exit assumptions</b> · Entry at the next open. The simulation caps gains at +10%. Opening gaps can exceed the stop, ' +
      'as happened ' + Number(p.gap_stops) + ' times. The stop takes priority on ' + Number(p.ambiguous) +
      ' daily bars with uncertain order. The worst 5% of simulated results averaged ' + signed(p.worst_five_mean_pct, 2) + '.</p>' +
      (exits ? '<p>Average net return for the same entries with different exits · Half at +5% and half at +10% with a −5% stop ' +
        signed(exits.half_at_five, 2) + ' · 5% trailing stop without a target ' + signed(exits.trailing_five, 2) +
        ' · +10% target without a stop ' + signed(exits.target_only, 2) + ' · Hold to fifth close ' + signed(p.hold_net_pct, 2) + '.</p>' : '') +
      (p.first_ci && p.net_ci ? '<p>Approximate 95% ranges from resampling 20-session blocks · Hit rate ' +
        esc(p.first_ci[0]) + '% to ' + esc(p.first_ci[1]) + '% · Mean net return ' + signed(p.net_ci[0], 2) +
        ' to ' + signed(p.net_ci[1], 2) + '.</p>' : '') +
      '<p>Thresholds were compared on this history, so these estimates need forward testing. Signals can overlap. Gaps, price limits, ' +
      'corporate actions, taxes and actual fills can change results. No return is guaranteed.</p></details>';
  }

  function betaHTML(d) {
    var retry = '<button type="button" class="idk-retry" data-retry="beta">Try again</button>';
    var p = d && d.proof, filtered = d && S.betaDecline && !d.decline;
    var body = '<p class="idk-quiet">Checking 21 completed NSE sessions…</p>';
    if (d === false || (d && d.status === 'unavailable')) {
      body = '<p class="idk-quiet">The latest NSE history is unavailable. ' + retry + '</p>';
    } else if (d && d.status === 'building') {
      body = '<p class="idk-quiet">Checking the daily files through ' + betaDate(d.asof) + '… ' + retry + '</p>';
    } else if (d) {
      body = '<header class="idk-picks-h"><div><h3>Upside watchlist</h3><span class="idk-picks-meta">NSE close · ' +
        betaDate(d.asof) + ' · ' + Number(d.eligible).toLocaleString('en-IN') + ' eligible stocks</span></div></header>' +
        '<p class="idk-note">Reference open · ' + betaDate(d.session) + (d.opened ? ' · Session already started.' : ' · Upcoming session.') +
        ' The +10% level is 1.10 × that opening price.</p>' +
        (finite(d.market_pct) ? '<div class="idk-beta-filter"><button type="button" class="idk-peek-btn' +
          (S.betaDecline ? ' on' : '') + '" data-beta-decline aria-pressed="' + !!S.betaDecline +
          '">Only after a broad decline</button><span>5-day median ' + signed(d.market_pct, 2) +
          ' · ' + esc(d.breadth_pct) + '% advanced on the signal day</span></div>' : '') +
        (filtered ? '<p class="idk-quiet">No broad decline this session. Turn off the filter to see the full screen.</p>'
        : d.rows.length ? '<p class="idk-note">Highest score in the market ' + esc(d.best_score_pct) +
          '% · 30% required to open the list. Shares scoring at least 20% are ranked by average range.</p>' +
          '<ol class="idk-rows">' + d.rows.map(function (r, i) { return betaRow(r, i, d); }).join('') + '</ol>' + safeBarHTML()
        : '<p class="idk-quiet">No share cleared the session threshold. ' + (finite(d.best_score_pct) ?
          'Highest upside score ' + esc(d.best_score_pct) + '% · 30% required.' : 'No eligible shares.') + '</p>');
    }
    if (p) {
      body += '<p class="idk-note"><strong>Historical replay</strong> · Picks on ' + Number(p.dates) + ' of ' +
        Number(p.sessions) + ' sessions. Simulated exits averaged ' + signed(p.net_pct, 2) + ' per verified signal after ' +
        esc(p.cost_pct) + '% costs. ' + esc(p.loss_pct) + '% lost money. Median result ' + signed(p.median_pct, 2) + '.</p>' +
        betaStudy(p);
    }
    return '<section class="idk-picks" aria-labelledby="idk-picks-t">' + body + '</section>';
  }

  function alpha20Chart(d) {
    var p = d && d.proof;
    if (!p) return '';
    function bar(label, value, colour) {
      if (!finite(value)) return '';
      var pct = Number(value);
      return '<div><span>' + label + '</span><i aria-hidden="true"><i style="width:' +
        Math.min(100, Math.max(0, pct)) + '%;background:var(--flow-' + colour + ')"></i></i>' +
        '<b>' + pct.toFixed(1) + '%</b></div>';
    }
    return '<div class="idk-beta-chart idk-alpha20-chart"><strong>20-session +10% study · ' + Number(p.signals).toLocaleString('en-IN') + ' signals</strong>' +
      bar('Touched +10%', p.touch_pct, 'positive') +
      bar('+10% net first', p.first_pct, 'positive') +
      bar('Range alone', p.matched_atr.first_pct, 'gold') +
      bar('20D breakout', p.matched_breakout.first_pct, 'secondary') +
      '<small>2024–26 walk-forward · same dates · after ' + esc(p.cost_pct) + '% costs</small></div>';
  }

  function alpha20Check(button) {
    var d = S.lists.alpha20, symbol = button.dataset.symbol;
    var output = button.nextElementSibling;
    button.disabled = true;
    output.textContent = 'Checking…';
    getJSON('/ideas/alpha20?confirm=' + encodeURIComponent(symbol), 25000).then(function (result) {
      var c = result && result.session === d.session && result.confirmation;
      if (!c || c.symbol !== symbol) {
        output.textContent = 'No completed 5-minute session bar yet. Check again after 09:20 IST.';
        return;
      }
      output.textContent = 'Open ' + px(c.opening) + ' · +10% net target ' + px(c.target_gross) +
        ' (+10.5% gross) · EOD close stop ' + px(c.close_stop) + ' · Catastrophe floor ' + px(c.cat_stop) +
        ' · ' + c.at + ' IST ' + px(c.close) + ' (' + signed(c.move_from_open_pct, 2) + ' from open).';
    }).catch(function () { output.textContent = 'Check unavailable.'; })
      .finally(function () { button.disabled = false; });
  }

  function alpha20Row(r, i, d, isWatch) {
    var symbol = esc(r.symbol), context = betaContext(r), p = d.proof || {};
    var checkBtn = '<div class="idk-beta-filter"><button type="button" class="idk-peek-btn" data-symbol="' + symbol +
      '" data-alpha20-check="bar">Check live open &amp; +10% net target</button><span role="status"></span></div>';
    var modeTag = isWatch ? ' · Watch only (not triggered)'
      : (r.mode === 'thrust' ? ' · Demat Thrust' : ' · Demat Recoil');
    return '<li class="idk-beta-row"><b class="idk-rank">' + (i + 1) + '</b><div>' +
      '<a class="idk-peek-open" href="stock.html?ticker=' + encodeURIComponent(r.symbol) + '" data-t="' +
      symbol + '">' + symbol + ARROW + '</a> <span>' + esc(r.name) + esc(modeTag) + '</span>' +
      '<div class="idk-peek-stats">' +
        '<span>P(+10% net) ' + esc(r.target_prob_pct) + '%</span>' +
        '<span>Stop risk ' + esc(r.stop_prob_pct) + '%</span>' +
        '<span>Expected net ' + signed(r.expected_net_pct, 2) + '</span>' +
        '<span>40d demat cushion ' + signed(r.dvwap40_pct, 1) + '</span>' +
        '<span>Ticket skew ' + esc(r.ticket_skew) + '×</span>' +
      '</div></div>' +
      '<div class="idk-beta-close">' + px(r.close) + '<small class="' + tone(r.change_pct) + '">' +
      signed(r.change_pct) + '</small></div>' +
      '<details class="idk-history idk-beta-detail" data-alpha20-stock="' + symbol + '"><summary>20-session plan &amp; microstructure</summary>' +
      '<p><b>Indicative levels from ' + px(r.close) + ' close</b> (exact levels anchor to the ' + betaDate(d.session) + ' open) · ' +
        '+10% net target ' + px(r.indicative_target) + ' (+10.5% gross, nets +10.01% after 0.49% costs) · ' +
        'End-of-day close stop ' + px(r.indicative_close_stop) + ' (−7.0% close, exited next open) · ' +
        'Intraday catastrophe floor ' + px(r.indicative_cat_stop) + ' (−12.0%) · Max hold 20 sessions.</p>' +
      '<p>20d average range ' + esc(r.atr_pct) + '% · 40d relative return ' + signed(r.rel40_pct, 1) +
        ' · 20d demat distance ' + signed(r.dvwap20_pct, 1) + ' · Up/down return asymmetry ' + esc(r.ret_asym) +
        '× · Delivery ' + esc(r.deliv_pct) + '% (' + esc(r.deliv_val_x) + '× usual value) · Median turnover ₹' + esc(r.turnover_cr) + ' cr</p>' +
      '<p><b>Current context</b> · Separate from the ranking and historical test. Coverage varies.</p>' +
      (context || '<p>No dated company updates available.</p>') +
      (d.opened ? checkBtn : '<p>Exact opening-price target and stop checks start after 09:20 IST on ' + betaDate(d.session) + '.</p>') +
      safeBoxHTML(r.close, Math.max(7 + (p.cost_pct || 0.49), -(p.worst_five_mean_pct || -12.89)), 'historical worst-5% stress loss from last close') +
      '</details></li>';
  }

  function alpha20Study(p) {
    var y = p.yearly || {}, ex = p.exits || {}, rec = p.recent_verified || [];
    return '<details class="idk-history idk-beta-study idk-alpha20-study"><summary>How Alpha 20 was created &amp; tested out-of-sample</summary>' +
      '<p><b>Why standard 20-day breakouts failed</b> · Across 737 NSE sessions from ' + betaDate(p.start) + ' through ' + betaDate(p.through) +
      ', buying agile shares breaking a 20-day high on 2× volume reached +10% net first only ' + esc(p.breakout_all.first_pct) +
      '% of the time and averaged ' + signed(p.breakout_all.net_pct, 2) + ' net. Sorting by raw 20-day ATR% averaged ' +
      signed(p.atr_all.net_pct, 2) + ' net (' + esc(p.atr_all.loss_pct) + '% lost money).</p>' +
      '<p><b>Demat Profit-Breadth Recoil &amp; Ticket Elasticity</b> · Alpha 20 reads 46 completed NSE full-delivery sessions (VWAP, trade counts and demat-settled quantity). ' +
      'It computes each share’s 20- and 40-session Delivery-Weighted VWAP (the volume-weighted cost basis of actual demat buyers) and Market-Wide Demat Profit Breadth ' +
      '(the share of liquid NSE companies trading above their 20-day demat cost basis). When Demat Profit Breadth sits in the 20%–54% slow-bleed Dead Zone or above 80% euphoria, ' +
      'Alpha 20 stands aside. When breadth washes out (≤ 20%, 5-day market ≤ −3.8%, 10-day ≤ −5.5%) or turns upward from a ≤ 22% 5-day trough with ≥ 52% advancers, ' +
      'it selects up to three uncorrelated (corr &lt; 0.72) agile shares (₹5–250 Cr turnover, 2.8%–8.0% ATR20) with P(+10% net) ≥ 42% and expected net edge ≥ +1.50%.</p>' +
      '<p><b>Purged annual walk-forward proof (2024–2026)</b> · Models for 2024, 2025 and 2026 were trained strictly on 20-session outcomes completed before Jan 1 of each test year. ' +
      'Of ' + Number(p.signals) + ' signals across ' + Number(p.dates) + ' sessions (' + Number(p.verified) + ' verified, ' + Number(p.unknown) + ' unverified counted as misses), ' +
      '<b>' + Number(p.target) + ' (' + esc(p.first_pct) + '%) reached +10.5% gross (+10.01% net after ' + esc(p.cost_pct) + '% costs) before stop</b>, ' +
      '<b>' + esc(p.touch_pct) + '% touched +10%</b> within 20 sessions, and <b>' + esc(p.win_pct) + '% closed positive after costs</b> ' +
      '(mean net ' + signed(p.net_pct, 2) + ', median net ' + signed(p.median_pct, 2) + ', 20-session hold net ' + signed(p.hold_net_pct, 2) +
      ', average hold ' + esc(p.avg_days) + ' sessions). On the exact same ' + Number(p.dates) + ' dates, 20-day breakouts hit target first ' +
      esc(p.matched_breakout.first_pct) + '% (' + signed(p.matched_breakout.net_pct, 2) + ' net) and raw ATR20 averaged ' + signed(p.matched_atr.net_pct, 2) + ' net.</p>' +
      (y['2024'] && y['2025'] && y['2026'] ? '<p><b>Year by year out-of-sample</b> · ' +
        '2024: ' + esc(y['2024'].first_pct) + '% +10% net first (' + esc(y['2024'].touch_pct) + '% touched +10%, ' + signed(y['2024'].net_pct, 2) + ' mean, ' + signed(y['2024'].median_pct, 2) + ' median across ' + y['2024'].signals + ' signals) · ' +
        '2025 small/mid-cap bear drawdown: ' + esc(y['2025'].first_pct) + '% +10% net first (' + esc(y['2025'].touch_pct) + '% touched +10%, ' + signed(y['2025'].net_pct, 2) + ' mean, ' + signed(y['2025'].median_pct, 2) + ' median across ' + y['2025'].signals + ' signals) · ' +
        '2026: ' + esc(y['2026'].first_pct) + '% +10% net first (' + esc(y['2026'].touch_pct) + '% touched +10%, ' + signed(y['2026'].net_pct, 2) + ' mean, ' + signed(y['2026'].median_pct, 2) + ' median, ' + signed(y['2026'].hold_net_pct, 2) + ' 20d hold across ' + y['2026'].signals + ' signals).</p>' : '') +
      '<p><b>Alternative exits on identical entries</b> · Strict intraday −8% wick stop (+10% target): ' + esc(ex.intraday_eight_first_pct) + '% target-first (' + signed(ex.intraday_eight, 2) + ' net) · ' +
      'Ratcheted trailing floor above +11.5%: ' + signed(ex.ratchet_trail, 2) + ' net · Hold to 20th close: ' + signed(ex.hold_twenty_close, 2) + ' net · ' +
      '20-session block-bootstrap 95% intervals: hit rate ' + esc(p.first_ci[0]) + '% to ' + esc(p.first_ci[1]) + '%, mean net ' + signed(p.net_ci[0], 2) + ' to ' + signed(p.net_ci[1], 2) + '.</p>' +
      (rec.length ? '<p><b>Most recent 12 verified out-of-sample signals (2026)</b> · ' + rec.map(function (x) {
        return esc(x.symbol) + ' (' + betaDate(x.date) + ', breadth ' + esc(x.demat_breadth_pct) + '% → ' +
          (x.event === 'target' ? '+10.01% net in ' + x.days_held + 'd, 20d peak ' + signed(x.peak20_pct, 1)
            : signed(x.net_pct, 2) + ' net in ' + x.days_held + 'd') + ')';
      }).join(' · ') + '.</p>' : '') +
      '<p><b>Important risk disclosure</b> · No market technique can guarantee +10% in 20 days on every pick. Across 2024–2026 out-of-sample signals, ' +
      esc(p.loss_pct) + '% lost money after costs and the worst 5% averaged ' + signed(p.worst_five_mean_pct, 2) +
      ' (next-open gaps after an adverse close or catastrophe stop can exceed −7%). Signals inside a washout cluster overlap in calendar time. Size conservatively and never risk capital you cannot afford to lose.</p>' +
    '</details>';
  }

  function alpha20HTML(d) {
    var retry = '<button type="button" class="idk-retry" data-retry="alpha20">Try again</button>';
    var p = d && d.proof;
    var body = '<p class="idk-quiet">Checking 46 completed NSE full-delivery sessions…</p>';
    if (d === false || (d && d.status === 'unavailable')) {
      body = '<p class="idk-quiet">The latest NSE full-delivery history is unavailable right now. ' + retry + '</p>';
    } else if (d && d.status === 'building') {
      body = '<p class="idk-quiet">Building 46-session demat &amp; VWAP tensor through ' + betaDate(d.asof) + '… ' + retry + '</p>';
    } else if (d) {
      var activeRows = S.alpha20Thrust ? (d.thrust_rows || []) : (d.rows || []);
      var watchRows = d.watch_rows || [];
      var phaseLabel = d.phase === 'recoil' ? 'Recoil Zone Active · Washout / Turn Triggered'
        : d.phase === 'thrust' ? 'Healthy Demat Thrust · Recoil Waiting'
        : d.phase === 'euphoric' ? 'Overheated Climax (>80% breadth) · New Entries Blocked'
        : 'Dead Zone (20%–54% breadth) · Capital Protection Active';
      body = '<header class="idk-picks-h"><div><h3>20-session +10% net engine</h3><span class="idk-picks-meta">NSE close · ' +
        betaDate(d.asof) + ' · ' + Number(d.agile_eligible || 0).toLocaleString('en-IN') + ' agile shares (₹5–250 Cr turnover)</span></div></header>' +
        '<p class="idk-note"><b>' + esc(phaseLabel) + '</b> · 20-day Demat Profit Breadth <b>' + esc(d.demat_breadth_pct) + '%</b>' +
        ' (5-day low ' + esc(d.demat_breadth_min5_pct) + '%, 5-day shift ' + signed(d.demat_breadth_chg5_pp, 1).replace('%', ' pp') + ')' +
        ' · 5-day market median ' + signed(d.market_5d_pct, 2) + ' · ' + esc(d.advancers_pct) + '% advanced on signal day.</p>' +
        '<p class="idk-note">Reference open · ' + betaDate(d.session) + (d.opened ? ' · Session started.' : ' · Upcoming session.') +
        ' Target is <b>1.105 × Open</b> (+10.01% net after 0.49% costs) within 20 sessions; exit next open on a daily close ≤ 0.93 × Open (−7%) or intraday 0.88 × Open (−12%).</p>' +
        '<div class="idk-beta-filter"><button type="button" class="idk-peek-btn' +
          (!S.alpha20Thrust ? ' on' : '') + '" data-alpha20-thrust aria-pressed="' + (!S.alpha20Thrust) + '">' +
          (!S.alpha20Thrust ? 'Strict Demat Recoil only (48.3% +10% net first)' : 'Showing Recoil + Thrust setups (tap for Strict Recoil)') +
        '</button><span>Best agile P(+10% net) today: ' + esc(d.best_target_prob_pct) + '% vs ' + esc(d.best_leader_stop_prob_pct) + '% stop risk (expected net ' + signed(d.best_expected_net_pct, 2) + ')</span></div>' +
        (activeRows.length
          ? '<ol class="idk-rows">' + activeRows.map(function (r, i) { return alpha20Row(r, i, d, false); }).join('') + '</ol>' + safeBarHTML()
          : '<p class="idk-quiet">No share cleared the 20-session +10% net threshold for ' + betaDate(d.session) + '. ' +
            (d.phase === 'dead_zone'
              ? 'The market is in the 20%–54% Demat-Breadth Dead Zone where stop probability currently exceeds +10% probability across agile shares — standing aside prevents buying into slow-bleed downtrends.'
              : d.phase === 'euphoric'
              ? 'Market demat breadth is overheated — chasing extended breakouts here averaged negative 20-day returns in replay.'
              : 'Requires P(+10% net) ≥ ' + (S.alpha20Thrust ? '48%' : '42% during a Demat Recoil') + '.') + '</p>') +
        (!activeRows.length && watchRows.length
          ? '<details class="idk-change-watch"><summary>On-deck radar · ' + plural(watchRows.length, 'resilient share', 'resilient shares') +
            ' holding 40-day demat cost-basis support (watch only — not triggered)</summary>' +
            '<ol class="idk-rows">' + watchRows.map(function (r, i) { return alpha20Row(r, i, d, true); }).join('') + '</ol></details>'
          : '');
    }
    if (p) {
      var stats = S.alpha20Thrust && p.with_thrust ? p.with_thrust : p;
      body += '<p class="idk-note"><strong>Walk-forward out-of-sample record (2024–2026)</strong> · ' +
        Number(stats.signals) + ' signals across ' + Number(stats.dates) + ' of ' + Number(p.sessions) + ' sessions · ' +
        '<b>' + esc(stats.first_pct) + '% hit +10.01% net before stop</b> · <b>' + esc(stats.touch_pct) + '% touched +10%</b> · ' +
        esc(stats.win_pct) + '% positive after ' + esc(p.cost_pct) + '% costs · Mean net ' + signed(stats.net_pct, 2) +
        ' · Median net ' + signed(stats.median_pct, 2) + ' (' + esc(stats.loss_pct) + '% lost money; no return is guaranteed).</p>' +
        alpha20Study(p);
    }
    return '<section class="idk-picks" aria-labelledby="idk-picks-t">' + body + '</section>';
  }

  function featureHTML(key) {
    var s = STRATS[key];
    var visual = key === 'alpha20' ? alpha20Chart(S.lists.alpha20) : key === 'beta' ? betaChart(S.lists.beta) : exampleHTML(key);
    return '<div class="idk-copy"><span class="idk-period">' + esc(s.hold.replace(/^~ /, 'About ')) + '</span>' +
      '<h2 class="idk-picks-title" id="idk-picks-t">' + esc(s.label) + '</h2>' +
      '<p class="idk-picks-idea">' + esc(s.line) + '</p></div>' + visual;
  }

  var TAB_ICONS = {
    fundamentals: '<path d="M3 9l9-5 9 5H3zm3 3v6m6-6v6m6-6v6M3 21h18"/>',
    technicals: '<path d="M5 4v3m0 8v4m7-12v4m0 7v3m7-18v2m0 8v4"/><rect x="3" y="7" width="4" height="8" rx="1"/><rect x="10" y="11" width="4" height="7" rx="1"/><rect x="17" y="5" width="4" height="8" rx="1"/>',
    intraday: '<path d="M5 10a7 7 0 1 1 14 0q0 5 2 7H3q2-2 2-7m4 10q3 3 6 0"/>'
  };

  var TOOLS = [
    ['query', 'Screener', '<path d="M3.5 5h17l-6.6 7.8V19l-3.8 1.6v-7.8z"/>'],
    ['lenses', 'Investor styles', '<circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="4"/><path d="M12 4v4M12 16v4M4 12h4M16 12h4"/>'],
    ['investors', 'Who owns what', '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10Z"/><path d="m9 12 2 2 4-4"/>'],
    ['calls', 'Track record', '<circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="3.6"/><circle cx="12" cy="12" r="1"/>'],
    ['funds', 'Fund houses', '<path d="m12 2 9 5-9 5-9-5 9-5Z"/><path d="m3 12 9 5 9-5"/><path d="m3 17 9 5 9-5"/>'],
    ['charts', 'Charts', '<path d="M7 4v3M7 17v3M17 4v3M17 17v3"/><rect x="4.5" y="7" width="5" height="10" rx="1"/><rect x="14.5" y="7" width="5" height="10" rx="1"/>'],
    ['concalls', 'Concalls', '<path d="M21 12a8 8 0 0 1-11.6 7.1L4 20.5l1.4-5A8 8 0 1 1 21 12Z"/><path d="M8.5 11h7M8.5 14h4"/>'],
    ['forum.html', 'Forum', '<circle cx="9" cy="8.5" r="3.2"/><path d="M3 20c.6-3.4 3-5.2 6-5.2s5.4 1.8 6 5.2"/><path d="M16 5.6a3.2 3.2 0 0 1 0 5.8M17.6 15.2c1.8.6 3 2.2 3.4 4.8"/>']
  ];

  var TG = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M21.9 4.3 18.7 19.4c-.2 1.1-.9 1.3-1.8.8l-4.9-3.6-2.4 2.3c-.3.3-.5.5-1 .5l.4-5 9-8.2c.4-.4-.1-.6-.6-.2L6.3 13.2 1.5 11.7c-1-.3-1.1-1 .2-1.5L20.6 3c.9-.3 1.6.2 1.3 1.3Z"/></svg>';
  var KEY_STORE = 'altaha-admin-key';
  var STAR = '<svg class="idk-star" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 2.8l2.8 5.9 6.5.8-4.8 4.5 1.2 6.4L12 17.3l-5.7 3.1 1.2-6.4-4.8-4.5 6.5-.8z"/></svg>';
  var SWING_IC = '<svg class="idk-swg-ic" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 17l5.5-5.5 4 4L20 9"/><path d="M15 9h5v5"/></svg>';
  var RUN = '<svg class="idk-run" viewBox="0 0 24 24" aria-hidden="true"><path d="M7 4.5v15l12.5-7.5z"/></svg>';
  var CHEV = '<svg viewBox="0 0 24 24"><path d="M6 9l6 6 6-6"/></svg>';
  var ARROW = '<svg class="idk-arrow" viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6"/></svg>';

  /* ── Small helpers ────────────────────────────────────────────────────── */

  function $(id) { return document.getElementById(id); }
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function finite(v) { return v != null && v !== '' && isFinite(Number(v)); }
  function px(v) {
    if (!finite(v)) return '—';
    var n = Number(v), dp = n >= 1000 ? 0 : 2;
    return '₹' + n.toLocaleString('en-IN', { minimumFractionDigits: dp, maximumFractionDigits: dp });
  }
  function rounded(v, dp) {
    if (!finite(v)) return null;
    var d = dp == null ? 1 : dp, f = Math.pow(10, d);
    var r = Math.round(Number(v) * f) / f;
    return r === 0 ? 0 : r;
  }
  function signed(v, dp) {
    var r = rounded(v, dp);
    if (r === null) return '—';
    return (r > 0 ? '+' : r < 0 ? '−' : '') + Math.abs(r).toFixed(dp == null ? 1 : dp) + '%';
  }
  function tone(v, dp) {
    var r = rounded(v, dp);
    return r === null ? '' : r > 0 ? 'up' : r < 0 ? 'dn' : '';
  }
  function arrowed(v, dp) {
    var r = rounded(v, dp);
    if (r === null) return '—';
    return (r > 0 ? '▲ ' : r < 0 ? '▼ ' : '') + signed(r, dp);
  }
  function plural(n, one, many) { return n + ' ' + (n === 1 ? one : many); }
  function pillar(id) { for (var i = 0; i < PILLARS.length; i++) if (PILLARS[i].id === id) return PILLARS[i]; return PILLARS[0]; }
  function picks() { return window.AltahaPicks || null; }
  function logic() { return window.AltahaAlertsLogic || null; }
  function signedOut() { return document.documentElement.classList.contains('gate-out'); }
  function calm() {
    try { if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return true; } catch (e) {}
    return document.documentElement.getAttribute('data-motion') === 'off';
  }
  function getJSON(path, ms) {
    var ctl = null, timer = null;
    try { ctl = new AbortController(); } catch (e) {}
    if (ctl) timer = setTimeout(function () { try { ctl.abort(); } catch (e) {} }, ms || 20000);
    return fetch(API + path, ctl ? { signal: ctl.signal } : {})
      .then(function (r) { if (timer) clearTimeout(timer); return r.ok ? r.json() : null; })
      .catch(function () { if (timer) clearTimeout(timer); return null; });
  }

  /* ── State ────────────────────────────────────────────────────────────── */

  var S = {
    host: null,
    pillar: 'fundamentals',
    chosen: { fundamentals: 'month', technicals: 'alpha20' },
    alpha20Thrust: false,
    lane: 'swing',
    budget: 100000,
    expanded: {},       // key → the whole list is open, not just the top five
    lists: {},          // key → /ideas answer, or false once it failed
    asked: {},          // key → a request is out
    quotes: {},         // symbol → /watchlist/quotes row
    quoteAsked: {},     // symbol → asked at (ms)
    confluence: null,   // /ideas/confluence answer
    confluenceAsked: false,
    peek: null,         // symbol currently expanded in-place on the chosen list
    timingOnly: false,  // filter active list to picks with actionable entry timing right now
    includeLarge: false,// default off: focus on high-upside small & mid-caps (< ₹35,000 Cr)
    alerts: null,       // { d, b, at } from the last good read
    alertsTried: false, // a read has finished, good or not
    alertsBusy: false,
    skew: 0,            // the server's clock minus this one
    timer: null,
    on: false,          // Ideas is the page on screen
    scan: { status: 'idle', done: 0, total: 0, note: '', offer: '', timer: null },
    ownerMsg: '',       // the last owner action's answer, kept until the next
    ownerBusy: ''       // the owner button waiting on the server
  };

  /* Saved portfolio symbols from localStorage (portfolio.js), for an instant
     "Owned" badge without adding any network call. */
  function portfolioSet() {
    var owned = {};
    try {
      var saved = JSON.parse(localStorage.getItem('altaha-portfolios') || '{}');
      Object.keys(saved || {}).forEach(function (k) {
        var rows = (saved[k] && (saved[k].holdings || saved[k].rows)) || (Array.isArray(saved[k]) ? saved[k] : []);
        rows.forEach(function (h) {
          var s = String((h && (h.symbol || h.ticker)) || '').trim().toUpperCase().replace(/\.(NS|BO)$/, '');
          if (s) owned[s] = true;
        });
      });
      var draft = JSON.parse(localStorage.getItem('altaha-portfolio-draft-v1') || 'null');
      var drows = (draft && (draft.holdings || draft.rows)) || (Array.isArray(draft) ? draft : []);
      drows.forEach(function (h) {
        var s = String((h && (h.symbol || h.ticker)) || '').trim().toUpperCase().replace(/\.(NS|BO)$/, '');
        if (s) owned[s] = true;
      });
    } catch (e) {}
    return owned;
  }

  /* ── Addresses ────────────────────────────────────────────────────────── */

  /* What an address asks this page for: a door, and in it a list or a lane.
     Null when the address says nothing about this page. */
  function parse(hash, search) {
    var p = String(hash || '').replace(/^#/, '').split('/');
    if (p[0] === 'ideas' && IDS.indexOf(p[1]) >= 0) return { pillar: p[1], sub: p[2] || null };
    /* The Stock picks page's addresses: #ideas/<list> and #research/ideas/<list>. */
    var old = p[0] === 'ideas' ? p[1] : (p[1] === 'ideas' ? p[2] : null);
    var P = picks(), door = old && P && P.pillarOf ? P.pillarOf(old) : null;
    if (door) return { pillar: door, sub: P.resolve(old) };
    if ((p[0] === 'live' && !p[1]) || (p[1] === 'live' && p[0] !== 'research')) return { pillar: 'intraday', sub: null };
    var go = '';
    try { go = (new URLSearchParams(search || '').get('go') || '').toLowerCase(); } catch (e) {}
    if (!p[0] && go === 'live') return { pillar: 'intraday', sub: null };
    return null;
  }
  function fromSub(sub) {
    if (!sub) return null;
    var p = String(sub).split('/');
    return IDS.indexOf(p[0]) >= 0 ? { pillar: p[0], sub: p[1] || null } : null;
  }
  function addressFor() {
    var a = '#ideas/' + S.pillar;
    if (S.pillar === 'intraday') return a + (S.lane && S.lane !== 'swing' ? '/' + S.lane : '');
    var first = pillar(S.pillar).lists[0];
    return a + (S.chosen[S.pillar] !== first ? '/' + S.chosen[S.pillar] : '');
  }
  /* Written in place (no new history entry per tap), and only while Ideas is
     the page on screen, so a choice made here never rewrites another page's
     address. nav.js reads the same shapes back. */
  function writeAddress() {
    if (!S.on) return;
    var h = addressFor();
    if (location.hash !== h) {
      try { history.replaceState(history.state, '', h); } catch (e) {}
    }
    document.body.classList.remove('at-home');
  }
  function apply(want) {
    if (!want) return;
    S.pillar = want.pillar;
    if (want.pillar === 'intraday') {
      if (LANES.indexOf(want.sub) >= 0) S.lane = want.sub;
    } else if (want.sub) {
      var key = want.sub !== 'transformation' && want.sub !== 'beta' && want.sub !== 'alpha20' && picks() && picks().resolve ? picks().resolve(want.sub) : want.sub;
      if (pillar(want.pillar).lists.indexOf(key) >= 0) S.chosen[want.pillar] = key;
    }
  }

  /* ── The owner ────────────────────────────────────────────────────────── */

  function ownerKey() { try { return localStorage.getItem(KEY_STORE) || ''; } catch (e) { return ''; } }
  function isOwner() { return !!ownerKey(); }
  /* One call that needs the key. A key the server refuses is forgotten, and
     the page says so rather than prompting again in a loop. */
  /* The key goes in the X-Admin-Key header, which keeps it out of addresses,
     server logs and error reports. The two live-scanner routes read it from
     the query string only, so they still get it there until the server reads
     the header on them too. */
  var KEY_IN_QUERY = /^\/intraday\/(start|scan)(\?|$)/;
  /* getJSON for a route that needs the key: the body, or null. */
  function ownerJSON(path) {
    return ownerCall(path).then(function (r) { return r.ok ? r.body : null; });
  }
  function ownerCall(path, method) {
    var k = ownerKey();
    if (!k) return Promise.resolve({ ok: false, status: 401, body: {} });
    var url = API + path, opts = { method: method || 'GET' };
    if (KEY_IN_QUERY.test(path)) url += (path.indexOf('?') >= 0 ? '&' : '?') + 'key=' + encodeURIComponent(k);
    else opts.headers = { 'X-Admin-Key': k };
    return fetch(url, opts)
      .then(function (res) {
        return res.json().catch(function () { return {}; }).then(function (body) {
          if (res.status === 401) { try { localStorage.removeItem(KEY_STORE); } catch (e) {} }
          return { ok: res.ok, status: res.status, body: body || {} };
        });
      })
      .catch(function () { return { ok: false, status: 0, body: {} }; });
  }
  var KEY_REFUSED = 'That admin key was not accepted. Press Owner at the foot of the page to enter it again.';

  /* Owner controls for running a new scan. */
  function scanBarHTML(p) {
    var sc = S.scan, run = sc.status === 'running';
    var pct = run && sc.total ? Math.round(sc.done / sc.total * 100) : 0;
    return '<div class="idk-scanbar" id="idk-scanbar" aria-live="polite">' +
      (isOwner() ? '<div class="idk-owner-tools">' +
        (run
          ? '<span class="idk-scan-prog" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="' + pct + '"><i style="width:' + pct + '%"></i></span>' +
            '<span class="idk-owner-msg">' + (sc.done && sc.total
              ? 'Scanning ' + sc.done.toLocaleString('en-IN') + ' of ' + sc.total.toLocaleString('en-IN') + '…'
              // Nothing counted yet: the universe list and the day's quotes
              // are being read, which takes about a minute.
              : 'Starting the scan: reading the stock list and today’s quotes…') + '</span>'
          : '<button type="button" class="idk-ownbtn" data-own="scan">' + RUN + 'Run a fresh scan</button>' +
            (p.id === 'technicals' ? '<button type="button" class="idk-ownbtn is-quiet" data-own="wa-digest">Send WhatsApp digest</button>' : '')) +
        (sc.note ? '<span class="idk-owner-msg">' + esc(sc.note) + '</span>' : '') +
        (sc.offer === 'force' ? '<button type="button" class="idk-ownbtn is-quiet" data-own="scan-force">Scan again anyway</button>' : '') +
        (sc.offer === 'anyway' ? '<button type="button" class="idk-ownbtn is-quiet" data-own="scan-anyway">Scan anyway (may restart the site)</button>' : '') +
      '</div>' : '') +
    '</div>';
  }
  function paintScan() {
    var bar = $('idk-scanbar');
    if (bar && S.pillar !== 'intraday') bar.outerHTML = scanBarHTML(pillar(S.pillar));
  }

  /* A fresh universe scan: every list is ranked again. */
  function startScan(mode) {
    var sc = S.scan;
    sc.note = ''; sc.offer = ''; sc.status = 'running'; sc.done = 0; sc.total = 0;
    paintScan();
    var qs = mode === 'anyway' ? '?force=true&ignore_memory=true' : mode === 'force' ? '?force=true' : '';
    ownerCall('/scan/start' + qs).then(function (r) {
      var b = r.body || {};
      if (r.ok && (b.started || b.reason === 'already_running')) {
        sc.done = b.done || 0; sc.total = b.total || 0;
        pollScan();
        return;
      }
      sc.status = 'idle';
      if (r.status === 401) sc.note = KEY_REFUSED;
      else if (b.reason === 'cached') { sc.note = 'Today’s scan is already in, so the lists are current.'; sc.offer = 'force'; }
      else if (b.reason === 'low_memory') {
        sc.note = 'Too little memory free to scan safely' + (finite(b.headroom_mb) ? ' (' + Math.round(b.headroom_mb) + ' MB free, a scan needs about ' + Math.round(b.needs_headroom_mb) + ' MB)' : '') + '.';
        sc.offer = 'anyway';
      }
      else sc.note = b.message || b.detail || (r.status ? 'The engine refused to start a scan (HTTP ' + r.status + ').' : 'The engine could not be reached. It may be waking up; try again in a minute.');
      paintScan();
    });
  }
  function pollScan() {
    clearTimeout(S.scan.timer);
    S.scan.timer = setTimeout(function () {
      getJSON('/scan/status', 15000).then(function (st) {
        var sc = S.scan;
        if (st && st.status === 'running') {
          sc.done = st.done || 0; sc.total = st.total || 0;
          paintScan(); pollScan();
          return;
        }
        sc.status = 'idle';
        if (!st) { sc.note = 'Lost touch with the scan. It may still be running; the lists refresh after it ends.'; paintScan(); return; }
        sc.note = st.error ? 'The scan stopped: ' + st.error
          : st.stopped_early ? (st.stopped_reason || 'The scan stopped before the end.') : 'Scan finished. The lists are fresh.';
        // Every list is ranked by the scan: ask for each again, past the cache.
        PILLARS.forEach(function (p) { p.lists.forEach(function (k) { loadList(k, true, true); }); });
        loadConfluence(true);
        paintScan();
      });
    }, 3000);
  }

  /* The live scanner, on the Intraday door. */
  function ownerLive(action) {
    S.ownerBusy = action; S.ownerMsg = '';
    paintPanel(false);
    ownerCall(action === 'live-start' ? '/intraday/start' : '/intraday/scan', 'POST').then(function (r) {
      var b = r.body || {};
      S.ownerBusy = '';
      S.ownerMsg = r.status === 401 ? KEY_REFUSED
        : !r.ok ? (b.detail || (r.status ? 'The scanner refused (HTTP ' + r.status + ').' : 'The scanner could not be reached.'))
        : action === 'live-start' ? 'Scanner started, watching ' + (b.watchlist_size || 0) + ' stocks.'
        : b.count ? b.count + (b.count === 1 ? ' call' : ' calls') + ' fired on that pass.' : 'One pass made. No call fired.';
      loadAlerts().then(schedule);
    });
  }
  function ownerLiveHTML() {
    if (!isOwner()) return '';
    var a = S.alerts, running = !!(a && a.d && a.d.running);
    return '<div class="idk-owner" aria-live="polite"><span class="idk-owner-tag">Owner</span>' +
      '<span class="idk-owner-state"><i class="idk-pulse' + (running ? '' : ' is-off') + '" aria-hidden="true"></i>Scanner ' + (running ? 'running' : 'stopped') + '</span>' +
      '<button type="button" class="idk-ownbtn" data-own="live-start"' + (S.ownerBusy ? ' disabled' : '') + '>' + RUN +
        (S.ownerBusy === 'live-start' ? 'Starting…' : running ? 'Restart live scanner' : 'Start live scanner') + '</button>' +
      '<button type="button" class="idk-ownbtn is-quiet" data-own="live-scan"' + (S.ownerBusy ? ' disabled' : '') + '>' +
        (S.ownerBusy === 'live-scan' ? 'Scanning…' : 'Scan once now') + '</button>' +
      (S.ownerMsg ? '<span class="idk-owner-msg">' + esc(S.ownerMsg) + '</span>' : '') +
    '</div>';
  }

  /* The join button for the public Telegram channel: the server's link, and
     only a t.me one. */
  function tgURL() {
    var tg = (S.alerts && S.alerts.b && S.alerts.b.telegram) || {};
    return /^https:\/\/(t|telegram)\.me\/[A-Za-z0-9_+\-]{5,64}$/.test(tg.join_url || '') ? tg.join_url : '';
  }
  function telegramHTML() {
    var url = tgURL();
    if (!url) {
      return isOwner() ? '<p class="idk-owner-msg idk-tg-missing">No Telegram join button yet: set TELEGRAM_PUBLIC_CHAT_ID to the channel’s @name on Render.</p>' : '';
    }
    return '<a class="idk-tg" href="' + esc(url) + '" target="_blank" rel="noopener">' +
      '<span class="idk-tg-ic">' + TG + '</span>' +
      '<span class="idk-tg-t"><b>Get every call on Telegram</b><small>Free. ★ Select, 📈 Swing and Classic calls the moment they fire. Opens Telegram, then tap Join.</small></span>' +
      '<span class="idk-tg-go">Join channel ' + ARROW + '</span>' +
    '</a>';
  }

  /* ── The page ─────────────────────────────────────────────────────────── */

  function shell() {
    return '<div class="idk">' +
      '<header class="idk-hero">' +
        '<h1 class="idk-title">Stock ideas</h1>' +
        '<div id="idk-regime"></div>' +
        '<div class="idk-hero-acts">' +
          '<button type="button" class="idk-screen" data-goto="research/query">' +
            '<svg viewBox="0 0 24 24" aria-hidden="true">' + TOOLS[0][2] + '</svg>Screener</button>' +
        '</div>' +
      '</header>' +
      // Early Opportunities is the owner's alone: no admin key, no card (and
      // the server refuses /ideas/early without the key in any case).
      (window.AltahaEarly && isOwner() ? '<div class="eo" id="idk-early"></div>' : '') +
      '<div class="idk-doors" role="tablist" aria-label="Ideas desks" id="idk-doors"></div>' +
      '<section class="idk-panel" role="tabpanel" id="idk-panel" tabindex="-1"></section>' +
      '<div id="idk-spot"></div>' +
      toolsHTML() +
      '<p class="idk-disc">Lists and alerts are measurements, not recommendations. The past does not promise the future. ' +
        '<button type="button" class="idk-ownerlink" data-own="owner">Owner</button></p>' +
    '</div>';
  }

  /* ── Top Agreement Spotlight (multiple desks agreeing today) ──────────── */

  function spotHTML() {
    var c = S.confluence;
    if (!c || !c.available || !(c.rows || []).length) return '';
    var guest = signedOut();
    var owned = portfolioSet();
    /* Signed-out readers never see active live intraday alerts; keep only
       stocks that already agree across two or more public Ideas lists. */
    var rows = (c.rows || []).filter(function (r) {
      var listN = (r.lists || []).length;
      return guest ? listN >= 2 : (listN + (r.live_alert ? 1 : 0)) >= 2;
    }).slice(0, 4);
    if (!rows.length) return '';
    var p = c.pulse || {};
    var meta = [];
    if (finite(p.multi_desk) && p.multi_desk > 0) meta.push(plural(p.multi_desk, 'stock', 'stocks') + ' on 2+ desks');
    if (finite(p.breakout_watch) && p.breakout_watch > 0) meta.push(p.breakout_watch + ' bases near breakout');
    return '<section class="idk-spot" aria-labelledby="idk-spot-t">' +
      '<header class="idk-spot-h">' +
        '<div><p class="idk-kicker">Top agreement today</p>' +
        '<h2 class="idk-spot-title" id="idk-spot-t">Where multiple desks agree</h2></div>' +
        (meta.length ? '<p class="idk-spot-meta">' + esc(meta.join(' · ')) + '</p>' : '') +
      '</header>' +
      '<div class="idk-spot-grid">' + rows.map(function (r) {
        var sym = String(r.symbol || '').toUpperCase();
        var q = S.quotes[sym] || null;
        var price = q && finite(q.ltp) ? q.ltp : r.price;
        var chg = q && finite(q.change_pct) ? q.change_pct : null;
        var label = window.AltahaStockLabel(r, q);
        var tags = (r.lists || []).slice(0, 3).map(function (l) {
          return '<span class="idk-spot-tag' + (l.pillar === 'fundamentals' ? ' is-fund' : '') + '">' +
            esc(l.label) + ' <i>#' + l.rank + '</i></span>';
        });
        if (!guest && r.live_alert) {
          tags.push('<span class="idk-spot-tag is-live">' + esc(r.live_alert.label || '★ Live Alert') + '</span>');
        }
        var hook = r.story
          ? '<p class="idk-spot-story is-' + esc(r.story.tone || 'info') + '"><b>' + esc(r.story.tag) + '</b> ' + esc(r.story.text) + '</p>'
          : '';
        var warn = (r.cautions && r.cautions[0])
          ? '<p class="idk-spot-warn" title="' + esc(r.cautions[0].detail || '') + '">⚠ ' + esc(r.cautions[0].label) + '</p>'
          : '';
        return '<a class="idk-spot-card" href="stock.html?ticker=' + encodeURIComponent(r.symbol) + '" data-t="' + esc(r.symbol) + '">' +
          '<div class="idk-spot-top">' +
            '<span class="idk-spot-id"><span class="idk-spot-sym">' + esc(label.title) + '</span>' +
              (owned[sym] ? '<span class="idk-own-pill">Owned</span>' : '') +
              (label.subtitle ? '<span class="idk-spot-name">' + esc(label.subtitle) + '</span>' : '') + '</span>' +
            '<span class="idk-spot-px"><b>' + px(price) + '</b>' +
              (chg !== null ? '<small class="' + tone(chg) + '">' + arrowed(chg) + '</small>' : '') + '</span>' +
          '</div>' +
          '<div class="idk-spot-tags">' + tags.join('') + '</div>' +
          hook + warn +
        '</a>';
      }).join('') + '</div></section>';
  }

  function paintSpot() {
    var box = $('idk-spot');
    if (box) box.innerHTML = spotHTML();
  }

  /* ── Market Regime Traffic Light Banner ───────────────────────────────── */
  function regimeHTML(r) {
    if (!r || (!finite(r.pct_vs_50dma) && !r.traffic_light)) return '';
    var p50 = finite(r.pct_vs_50dma) ? Number(r.pct_vs_50dma) : null;
    var p200 = finite(r.pct_vs_200dma) ? Number(r.pct_vs_200dma) : null;
    var light = r.traffic_light;
    if (!light) {
      if (p50 !== null && p50 >= 0 && (p200 === null || p200 >= 0)) light = 'green';
      else if ((p200 !== null && p200 < 0) || (p50 !== null && p50 < -3)) light = 'red';
      else light = 'amber';
    }
    var lbl = r.traffic_label || (light === 'green' ? 'Risk-On · Full Conviction'
      : (light === 'red' ? 'Defensive · Capital Preservation' : 'Selective · Half Size'));
    var brief = lbl.split(' · ')[0];
    var note = r.sizing_note || r.label || '';
    var pills = [];
    if (p50 !== null) pills.push('Nifty ' + signed(p50, 1) + ' vs 50-DMA');
    if (p200 !== null) pills.push(signed(p200, 1) + ' vs 200-DMA');
    if (finite(r.breadth_50d_pct)) pills.push('Breadth ' + Math.round(Number(r.breadth_50d_pct)) + '% > 50-DMA');
    if (finite(r.change_5d_pct)) pills.push('5d ' + signed(Number(r.change_5d_pct), 1));
    return '<details class="idk-regime is-' + esc(light) + '">' +
      '<summary><span class="idk-reg-k">Market</span><b>' + esc(brief) +
        '<span class="idk-reg-detail">' + esc(lbl.slice(brief.length)) + '</span></b>' + CHEV + '</summary>' +
      '<div class="idk-reg-copy"><strong>' + esc(lbl) + '</strong>' + (note ? '<p>' + esc(note) + '</p>' : '') +
      pills.map(function (t) { return '<span>' + esc(t) + '</span>'; }).join('') + '</div></details>';
  }
  function paintRegime(r) {
    if (r) S.regime = r;
    var box = $('idk-regime');
    if (!box || !S.regime) return;
    var html = regimeHTML(S.regime);
    if (html === box._html) return;
    var open = box.querySelector('details[open]');
    box.innerHTML = box._html = html;
    if (open && box.firstChild) box.firstChild.open = true;
  }

  function toolsHTML() {
    return '<nav class="idk-tools" aria-labelledby="idk-tools-h">' +
      '<h2 class="idk-tools-h" id="idk-tools-h">More research tools</h2>' +
      '<div class="idk-toolrow">' + TOOLS.map(function (t) {
        var ic = '<svg viewBox="0 0 24 24" aria-hidden="true">' + t[2] + '</svg>';
        return /\.html$/.test(t[0])
          ? '<a class="idk-tool" href="' + t[0] + '">' + ic + '<span>' + esc(t[1]) + '</span></a>'
          : '<button type="button" class="idk-tool" data-goto="research/' + t[0] + '">' + ic + '<span>' + esc(t[1]) + '</span></button>';
      }).join('') + '</div></nav>';
  }

  /* ── The three doors ──────────────────────────────────────────────────── */

  function listTotal(p) {
    var n = 0, known = 0;
    p.lists.forEach(function (k) {
      var d = S.lists[k];
      if (d && d.available !== false && (!d.status || d.status === 'ready')) {
        var rows = k === 'alpha20' && S.alpha20Thrust ? d.thrust_rows : d.rows;
        n += (rows || []).length;
        known++;
      }
    });
    return known ? n : null;
  }

  function allAlertRows(d) {
    var L = logic(), today = (d && d.alerts_today) || [];
    var extra = (d && d.open_swing) || [];
    if (!L || !extra.length) return today;
    var seen = {};
    today.forEach(function (r) { if (r && r.symbol) seen[L.keyOf(r)] = true; });
    return today.concat(extra.filter(function (r) { return r && r.symbol && !seen[L.keyOf(r)]; }));
  }

  function alertCounts() {
    var L = logic(), a = S.alerts;
    if (!L || !a || !a.d) return null;
    var rows = a.d.alerts_today || [];
    var all = allAlertRows(a.d);
    var isSw = function (r) { return !!(L.isSwing && L.isSwing(r)); };
    return {
      fired: L.countCalls(rows),
      select: rows.filter(L.isSelect).length,
      swing: all.filter(isSw).length,
      classic: rows.filter(function (r) { return r && r.symbol && !L.isSelect(r) && !isSw(r); }).length,
      open: !!a.d.market_open,
      live: !!(a.d.market_open && a.d.running !== false)
    };
  }

  function doorInner(p) {
    var c = p.id === 'intraday' ? alertCounts() : null;
    var n = p.lists.length ? listTotal(p) : c && c.fired;
    return '<svg class="idk-tab-icon" viewBox="0 0 24 24" aria-hidden="true">' + TAB_ICONS[p.id] + '</svg>' +
      '<span class="idk-long">' + esc(p.name) + '</span><span class="idk-short">' + esc(p.short) + '</span>' +
      (c && c.live ? '<i class="idk-pulse" aria-label="Live"></i>' : '') +
      (n == null ? '' : '<span class="idk-total" title="' + esc(p.unit || 'Calls today') + '">' + n + '</span>');
  }

  /* The three buttons are made once and then kept: a count that arrives, or
     a door that opens, changes what is inside them and how they are marked,
     never the buttons themselves. A press that lands while a figure is
     arriving still lands on the door it was aimed at. */
  function paintDoors() {
    var box = $('idk-doors');
    if (!box) return;
    if (box.children.length !== PILLARS.length) {
      box.innerHTML = PILLARS.map(function (p) {
        return '<button type="button" role="tab" class="idk-door" id="idk-tab-' + p.id + '" data-pillar="' + p.id + '" aria-controls="idk-panel"></button>';
      }).join('');
    }
    PILLARS.forEach(function (p, i) {
      var b = box.children[i], on = p.id === S.pillar, inner = doorInner(p);
      b.classList.toggle('on', on);
      b.setAttribute('aria-selected', String(on));
      b.setAttribute('tabindex', on ? '0' : '-1');
      if (b._idk !== inner) { b.innerHTML = inner; b._idk = inner; }
    });
  }

  /* ── Fundamentals and Technicals: the strategy cards ──────────────────── */

  /* The tested record, as one line: only where the server sends one. */
  function proofHTML(d) {
    var P = picks();
    if (d === false) return '<span class="idk-proof is-quiet">Could not load</span>';
    if (!d) return '<span class="idk-proof is-quiet"><i class="idk-wait" aria-hidden="true"></i> Loading the record</span>';
    if (d.available === false) return '<span class="idk-proof is-quiet">No scan yet</span>';
    if (P && P.isTested && !P.isTested(d)) return '<span class="idk-proof is-quiet">Ranked the old way</span>';
    if (d.engine === 'tape') {
      var signals = (d.rows || []).filter(function (r) { return r.timing; });
      if (!signals.length) return '';
      var confirmed = signals.filter(function (r) { return stateOf(r) === 'confirmed'; }).length;
      return '<span class="idk-proof is-tape"><b>' + confirmed + ' confirmed</b></span>';
    }
    var t = d.tested;
    /* Withheld, and why: a scan ranked before a recipe changed carries the
       old recipe's ranks; a list rebuilt since the study ran is still being
       replayed. Neither is given a record that belongs to another list. */
    if (d.recipe_current === false) return '<span class="idk-proof is-quiet">Ranked with the previous recipe</span>';
    if (!t || !finite(t.up_pct) || d.study_current === false) {
      return '<span class="idk-proof is-quiet">Tested record being measured</span>';
    }
    return '<span class="idk-proof" title="When tested on NSE prices: of every 100 picks, how many went up, and the average result per pick">' +
      '<b>' + Math.round(t.up_pct) + '/100</b> up · <b class="' + tone(t.avg_pct) + '">' + signed(t.avg_pct) + '</b> avg</span>';
  }

  /* A list as a compact tile: its name and how long it is held on one line,
     its count and its record on the next. What the list is, in a sentence,
     is under the picks heading, and the picks themselves are just below, so
     the tile does not repeat either. */
  function stratHTML(key, i, pid) {
    var s = STRATS[key], d = S.lists[key], on = S.chosen[pid] === key;
    var rows = d && d.rows ? d.rows : [];
    var count = d === undefined || d === null ? '<i class="idk-wait" aria-hidden="true"></i> picks'
      : d === false ? '— picks' : plural(rows.length, 'pick', 'picks');
    return '<button type="button" class="idk-strat' + (on ? ' on' : '') + '" data-list="' + key + '" aria-pressed="' + on + '" style="--i:' + i + '"' +
      ' title="' + esc(s.line) + '">' + stratInner(key, count) + '</button>';
  }
  function stratInner(key, count) {
    var s = STRATS[key], d = S.lists[key];
    if (count === undefined) {
      var rows = d && d.rows ? d.rows : [];
      count = d === undefined || d === null ? '<i class="idk-wait" aria-hidden="true"></i> picks'
        : d === false ? '— picks' : plural(rows.length, 'pick', 'picks');
    }
    if (key === 'transformation') {
      count = d ? d.rows.length + ' confirmed · ' + d.watch.length + ' watching' : d === false ? 'Unavailable' : 'Checking filings…';
    }
    if (key === 'alpha20') {
      var aRows = d && (S.alpha20Thrust ? d.thrust_rows : d.rows) || [];
      count = d && d.status === 'ready'
        ? (aRows.length ? plural(aRows.length, 'signal', 'signals') + ' · +10% net'
          : 'Standing aside · ' + Number(d.demat_breadth_pct || 0).toFixed(0) + '% breadth')
        : d === false || (d && d.status === 'unavailable') ? 'Unavailable' : 'Checking NSE…';
    }
    if (key === 'beta') {
      count = d && d.status === 'ready' ? plural(d.rows.length, 'match', 'matches') + ' · +10% study' :
        d === false || (d && d.status === 'unavailable') ? 'Unavailable' : 'Checking NSE…';
    }
    var art = SKETCH[key] ? '<svg class="idk-sketch" viewBox="0 0 64 40" aria-hidden="true">' + SKETCH[key] + '</svg>'
      : FSKETCH[key] ? '<svg class="idk-fsketch" viewBox="0 0 64 40" aria-hidden="true">' + FSKETCH[key] + '</svg>' : '';
    return art +
      '<span class="idk-strat-main">' +
        '<span class="idk-strat-row"><span class="idk-strat-name">' + esc(s.label) + '</span><span class="idk-hold">' + esc(s.hold) + '</span></span>' +
        '<span class="idk-strat-meta"><span class="idk-count">' + count + '</span>' + (key === 'transformation' || key === 'beta' || key === 'alpha20' ? '' : proofHTML(d)) + '</span>' +
      '</span>';
  }

  /* ── The ranked picks under the cards ─────────────────────────────────── */

  function scoreRingHTML(score) {
    if (score === null) return '<span class="idk-row-score" title="Altaha Score on this list, out of 100"><span class="idk-score-num">—</span><small>Score</small></span>';
    var cl = Math.max(0, Math.min(100, score));
    var circ = 100.53;
    var off = (circ * (1 - cl / 100)).toFixed(1);
    return '<span class="idk-row-score' + (cl >= 80 ? ' is-hi' : '') + '" title="Altaha Score ' + cl + ' out of 100">' +
      '<svg class="idk-score-svg" viewBox="0 0 40 40" aria-hidden="true">' +
        '<circle class="idk-score-track" cx="20" cy="20" r="16"/>' +
        '<circle class="idk-score-arc" cx="20" cy="20" r="16" stroke-dasharray="' + circ + '" stroke-dashoffset="' + off + '"/>' +
      '</svg>' +
      '<span class="idk-score-num">' + cl + '</span><small>Score</small></span>';
  }

  /* Freshness & live progress since the scan first listed this stock. */
  function callAgeHTML(r) {
    var c = r && r.call;
    if (!c) return '';
    if (c.state === 'pending' || c.state === 'unresolved' || c.state === 'closed') {
      return '<span class="idk-fresh">' + (c.state === 'pending' ? 'Awaiting open data' : c.state === 'closed' ? 'Closed' : 'Unresolved') + '</span>';
    }
    if (c.is_new || c.scans_seen === 1 || c.days === 0) {
      return '<span class="idk-fresh is-new" title="First appeared in this scan">NEW</span>';
    }
    var parts = [];
    if (finite(c.days)) parts.push('Day ' + Math.max(1, Number(c.days)));
    if (finite(c.move_pct)) parts.push(signed(c.move_pct));
    if (!parts.length) return '';
    var cls = finite(c.move_pct) ? (Number(c.move_pct) > 0 ? ' is-up' : Number(c.move_pct) < 0 ? ' is-dn' : '') : '';
    var tip = c.called && c.called.date ? 'First listed ' + c.called.date + (finite(c.called_price) ? ' at ' + px(c.called_price) : '') : '';
    return '<span class="idk-fresh' + cls + '"' + (tip ? ' title="' + esc(tip) + '"' : '') + '>' + esc(parts.join(' · ')) + '</span>';
  }

  /* ── Safe Amount to Invest helper ─────────────────────────────────────── */

  var BUDGET_KEY = 'altaha_safe_budget';
  var BUDGET_PRESETS = [50000, 100000, 200000, 500000];

  function readBudget() {
    var L = logic();
    try {
      if (L && L.loadBudget) return L.loadBudget(window.localStorage);
      var raw = Number(String(localStorage.getItem(BUDGET_KEY) || '').replace(/[,₹\s]/g, ''));
      if (isFinite(raw) && raw >= 5000) return Math.round(Math.min(raw, 100000000));
    } catch (e) {}
    return 100000;
  }

  function writeBudget(val) {
    var L = logic();
    try {
      if (L && L.saveBudget) { S.budget = L.saveBudget(window.localStorage, val); return S.budget; }
    } catch (e) {}
    var n = Number(String(val == null ? '' : val).replace(/[,₹\s]/g, ''));
    S.budget = isFinite(n) && n >= 5000 ? Math.round(Math.min(n, 100000000)) : 100000;
    try { localStorage.setItem(BUDGET_KEY, String(S.budget)); } catch (e) {}
    return S.budget;
  }

  function calcSafe(price, riskPct) {
    var L = logic();
    if (L && L.safeSize) return L.safeSize(S.budget, price, riskPct);
    var p = Number(price), r = Number(riskPct), b = S.budget || 100000;
    if (!isFinite(p) || p <= 0 || !isFinite(r) || r <= 0) return null;
    var rf = r / 100;
    var maxAmt = Math.min((b * 0.01) / rf, b * 0.10);
    var qty = Math.floor(maxAmt / p);
    var amt = Math.round(qty * p);
    var maxLoss = Math.round(amt * rf);
    return {
      budget: b, price: p, riskPct: r, qty: qty, amount: amt,
      maxAmount: Math.round(maxAmt), maxLoss: maxLoss,
      lossPct: Math.round((maxLoss / b) * 1000) / 10, skip: qty < 1
    };
  }

  function inr(n) {
    return '₹' + Math.round(Number(n) || 0).toLocaleString('en-IN');
  }

  function safeBarHTML() {
    var cur = S.budget || 100000;
    return '<details class="idk-budget-toggle"><summary>Example position size · ' + inr(cur) + ' budget</summary>' +
      '<div class="idk-sizer">' +
      '<div class="idk-sizer-top">' +
        '<label class="idk-sizer-lbl" for="idk-budget">Total budget</label>' +
        '<div class="idk-sizer-ctl">' +
          '<span class="idk-sizer-rs" aria-hidden="true">₹</span>' +
          '<input id="idk-budget" class="idk-sizer-in" type="number" min="5000" max="100000000" step="5000" value="' + cur + '" inputmode="numeric" aria-label="Total investing budget in rupees">' +
          '<div class="idk-sizer-pre">' + BUDGET_PRESETS.map(function (v) {
            var lbl = v >= 100000 ? '₹' + (v / 100000) + 'L' : '₹' + (v / 1000) + 'k';
            return '<button type="button" class="idk-sizer-b' + (cur === v ? ' on' : '') + '" data-budget="' + v + '">' + lbl + '</button>';
          }).join('') + '</div>' +
        '</div>' +
      '</div>' +
      '<p class="idk-sizer-sub">Example risk at the exit line is up to <b>1% of budget (' + inr(cur * 0.01) + ')</b> per stock. Gaps can cause larger losses.</p>' +
    '</div></details>';
  }

  function safeBoxHTML(price, riskPct, exitLabel) {
    var sz = calcSafe(price, riskPct);
    if (!sz) return '';
    if (sz.skip) {
      return '<div class="idk-safe-box is-skip"><b>Example for a ' + inr(sz.budget) + ' budget</b> ' +
        '1 share (' + px(sz.price) + ') exceeds the position limit of ' + inr(sz.maxAmount) + '.</div>';
    }
    return '<div class="idk-safe-box">' +
      '<b>Example for a ' + inr(sz.budget) + ' budget</b> · <b>' + sz.qty + ' ' + (sz.qty === 1 ? 'share' : 'shares') + ' (' + inr(sz.amount) + ')</b>. ' +
      'At the ' + esc(exitLabel || 'end-of-day exit line') + ' (−' + Number(sz.riskPct).toFixed(1) + '%), the estimated loss is <b>' + inr(sz.maxLoss) + ' (' + sz.lossPct + '% of budget)</b>. Actual losses can be larger.' +
    '</div>';
  }

  /* Visual Exit → Called → Current → Target rail inside the Quick-Peek drawer. */
  function pickRailHTML(r, price) {
    var p = r && r.plan;
    if (!p || p.style !== 'hold' || !finite(p.stop) || !finite(p.aim)) return '';
    var sl = Number(p.stop), tg = Number(p.aim);
    var entry = finite(p.entry) ? Number(p.entry) : (r.call && finite(r.call.called_price) ? Number(r.call.called_price) : Number(r.price));
    if (!finite(entry) || tg <= sl) return '';
    var at = function (v) { return Math.round(Math.max(0, Math.min(1, (v - sl) / (tg - sl))) * 1000) / 10; };
    var ePos = at(entry), nowPos = finite(price) ? at(Number(price)) : ePos;
    var up = Number(price || entry) >= entry;
    var fill = '<span class="idk-rail-fill ' + (up ? 'up' : 'dn') + '" style="left:' + Math.min(ePos, nowPos) + '%;width:' + Math.abs(nowPos - ePos).toFixed(1) + '%"></span>';
    return '<div class="idk-peek-rail">' +
      '<div class="idk-rail" role="img" aria-label="Exit ' + esc(px(sl)) + ', called ' + esc(px(entry)) + ', now ' + esc(px(price)) + ', target ' + esc(px(tg)) + '">' +
        '<span class="idk-rail-track"></span>' + fill +
        '<span class="idk-rail-tick is-sl" style="left:0%"></span>' +
        '<span class="idk-rail-tick" style="left:' + ePos + '%"></span>' +
        '<span class="idk-rail-tick is-tg" style="left:100%"></span>' +
        '<span class="idk-rail-now ' + (up ? 'up' : 'dn') + '" style="left:' + nowPos + '%"></span>' +
      '</div>' +
      '<div class="idk-rail-l" aria-hidden="true">' +
        '<span style="left:0%"><b>Exit</b>' + px(sl) + '</span>' +
        '<span style="left:' + ePos + '%"><b>' + (r.call && r.call.entry_date ? 'Entry' : 'Reference') + '</b>' + px(entry) + '</span>' +
        '<span style="left:100%"><b>Target</b>' + px(tg) + '</span>' +
      '</div>' +
    '</div>';
  }

  /* Inline Quick-Peek drawer: story, reasons, score drivers, and honest risks
     without jumping away from the Ideas desk. */
  var STATES = { developing: 'Developing', near_trigger: 'Near trigger', confirmed: 'Confirmed',
    extended: 'Extended', invalidated: 'Invalidated' };
  function stateOf(r) {
    var t = r.timing, q = S.quotes[r.symbol], price = q && q.ltp;
    if (!t) return null;
    if (finite(price) && price > 0) {
      if (price <= t.invalidation) return 'invalidated';
      if (price > t.trigger * 1.06 && t.state === 'confirmed') return 'extended';
    }
    return t.state;
  }
  function signalDetails(r, price) {
    var t = r.timing, x = r.signals || {}, bits = [];
    if (!t) return '';
    var gap = price > t.trigger ? (1-price/t.trigger)*100 : (t.trigger/price - 1)*100;
    bits.push(STATES[stateOf(r)], (r.list === 'flow' ? 'Reference ' : 'Trigger ') + px(t.trigger),
      (gap >= 0 ? 'Distance ' : 'Above level ') + Math.abs(gap).toFixed(2)+'%',
      'Invalidation ' + px(t.invalidation));
    if (r.list === 'technical' || r.list === 'quick') {
      if (x.support) bits.push('Support ' + px(x.support));
      if (r.ema10) bits.push('EMA 10 ' + px(r.ema10), 'EMA 20 ' + px(r.ema20));
      if (finite(r.prior_drop_pct)) bits.push('Five-session move ' + signed(r.prior_drop_pct));
      if (r.list === 'quick' && finite(x.rsi14)) bits.push('RSI 14 · ' + x.rsi14);
      if (r.dry_ratio != null) bits.push('Volume contraction ' + Math.round(100*(1-r.dry_ratio)) + '%');
    }
    if (r.list === 'emerging') {
      bits.push(x.listing_open ? 'Listing open ' + px(x.listing_open) : 'Listing open unavailable',
        r.size_band ? r.size_band + ' cap' : 'Market cap unavailable');
      if (r.high) bits.push('High in available history ' + px(r.high));
      if (x.resistance) bits.push('Next prior high ' + px(x.resistance));
    }
    if (r.list === 'flow' || r.list === 'breakout') {
      bits.push(r.delivery ? ('Delivery ' + (r.delivery.filed ? '' : '≈ ')) + r.delivery.qty.toLocaleString('en-IN') + ' · ' +
        r.delivery.pct + '% · ' + r.delivery.mult + '× median' : 'Delivery unavailable for this session');
    }
    if (r.deal) bits.push('◆ Disclosed deal');
    if (finite(r.conviction)) bits.push('Setup score ' + Number(r.conviction).toFixed(1) + ' / 100');
    if (r.list === 'emerging' && x.first_pullback) bits.push('Prior breakout ' + px(x.first_pullback));
    var matches = (r.matches || []).filter(function(k){return k !== r.primary_setup && STRATS[k];});
    var legend = (r.list === 'quick' || r.list === 'technical' ? 'Gold EMA 10 · Ink EMA 20 · Green support zone' :
      r.list === 'flow' ? 'Turnover estimated from close × volume' : 'Shaded range marks the base or flag');
    return '<div class="idk-peek-stats">'+bits.map(function(v){return '<span>'+esc(v)+'</span>';}).join('')+'</div>' +
      (matches.length ? '<p class="idk-note">Primary · '+esc(STRATS[r.primary_setup].label)+' &nbsp; Also matches · '+
        esc(matches.map(function(k){return STRATS[k].label;}).join(' · '))+' · Signals can overlap.</p>' : '') +
      '<div class="idk-chart">Loading daily candles…</div><div class="idk-note">' + (r.live_now ? 'Live level over daily history' : legend) +
      ' · Last candle highlighted' + (r.delivery ? ' · Ink bars show delivery. ≈ marks estimated quantities.' : '') + '</div>';
  }
  function drawSignal(host) {
    var chart = host.querySelector('.idk-chart');
    if (!chart || !S.peek) return;
    var list = S.lists[S.chosen[S.pillar]];
    var row = list && list.rows && list.rows.find(function(r){return String(r.symbol).toUpperCase() === S.peek;});
    if (row && window.AltahaIdeaChart) window.AltahaIdeaChart(chart, row, getJSON);
    else chart.textContent = 'Chart unavailable.';
  }
  function peekHTML(r, price) {
    var whys = (r.why || []).filter(function (w) { return !(r.pattern && w === r.pattern); });
    var evs = (r.evidence || []).slice(0, 4).map(function (e) {
      var lbl = e.factor || e.key || '';
      var pts = finite(e.points) && finite(e.of) && Number(e.of) > 1
        ? ' <b>' + Number(e.points).toFixed(0) + '/' + Number(e.of).toFixed(0) + '</b>' : '';
      return '<li><span>' + esc(lbl) + pts + '</span>' + (e.detail ? '<small>' + esc(e.detail) + '</small>' : '') + '</li>';
    }).join('');
    var stories = [];
    if (r.order && finite(r.order.value_cr)) {
      stories.push('<p class="idk-peek-fact"><b>Order win</b> ₹' + Number(r.order.value_cr).toLocaleString('en-IN', { maximumFractionDigits: 0 }) +
        ' Cr' + (finite(r.order.pct_of_market_cap) ? ' (' + Number(r.order.pct_of_market_cap).toFixed(1) + '% of market value)' : '') +
        (r.order.date ? ' · ' + esc(r.order.date) : '') + '</p>');
    }
    var cc = r.catalysts && r.catalysts.concall;
    if (cc && (cc.headline || cc.said)) {
      stories.push('<p class="idk-peek-fact"><b>Earnings call' + (cc.quarter ? ' (' + esc(cc.quarter) + ')' : '') + '</b> ' +
        esc(cc.headline || '') + (cc.said ? ' — “' + esc(cc.said) + '”' : '') + '</p>');
    }
    if (r.policy && (r.policy.reason || r.policy.title)) {
      var pdir = r.policy.direction === 'hurt' ? 'Policy headwind' : 'Policy tailwind';
      stories.push('<p class="idk-peek-fact"><b>' + esc(pdir + (r.policy.source ? ' · ' + r.policy.source : '')) + '</b> ' +
        esc(r.policy.reason || r.policy.title) +
        (r.policy.link ? ' <a href="' + esc(r.policy.link) + '" target="_blank" rel="noopener">Circular ↗</a>' : '') + '</p>');
    }
    if (r.deal && finite(r.deal.net_cr)) {
      var dkind = (r.deal.block ? 'Block ' : 'Bulk ') + (r.deal.side === 'SELL' ? 'outflow' : 'inflow');
      stories.push('<p class="idk-peek-fact"><b>' + esc(dkind) + '</b> ₹' + Number(r.deal.net_cr).toFixed(1) + ' Cr net' +
        (r.deal.client ? ' · ' + esc(r.deal.client) : '') + '</p>');
    }
    if (r.results && finite(r.results.move_pct)) {
      stories.push('<p class="idk-peek-fact"><b>Latest results</b> ' + signed(r.results.move_pct) + ' on results day' +
        (finite(r.results.pat_yoy_pct) && Math.abs(r.results.pat_yoy_pct) < 1000
          ? ' · profit ' + signed(r.results.pat_yoy_pct, 0) + ' YoY' : '') + '</p>');
    }
    var cautions = (r.cautions || []).map(function (c) {
      return '<p class="idk-peek-warn is-' + esc(c.tone || 'warn') + '"><b>⚠ ' + esc(c.label) + '</b> ' + esc(c.detail || '') + '</p>';
    }).join('');
    var f = r.leader && r.leader.fundamentals;
    var stats = [];
    if (f) {
      if (finite(f.roce_pct) && !f.is_financial) stats.push('ROCE ' + Number(f.roce_pct).toFixed(0) + '%');
      if (finite(f.roe_pct) && f.is_financial) stats.push('ROE ' + Number(f.roe_pct).toFixed(0) + '%');
      if (finite(f.revenue_yoy_pct) && Math.abs(f.revenue_yoy_pct) < 1000) stats.push('Sales ' + signed(f.revenue_yoy_pct, 0) + ' YoY');
      if (finite(f.pe) && Number(f.pe) > 0) stats.push('P/E ' + Number(f.pe).toFixed(0));
      if (finite(f.f_score)) stats.push('F-score ' + Number(f.f_score).toFixed(0) + '/9');
    }
    var tracked = r.call && r.call.rules;
    var paTicket = (!r.timing && !tracked && r.price_action && window.AltahaTiming)
      ? window.AltahaTiming.ticket(r.price_action, { heading: 'Price Action · Entry, Stop-Loss & Target Timing' })
      : '';
    var p = r.plan || {};
    var riskPct = finite(p.risk_pct) ? Number(p.risk_pct) : null;
    var safeBox = (p.style === 'hold' && finite(price) && riskPct)
      ? safeBoxHTML(price, riskPct, 'end-of-day exit line') : '';
    return '<div class="idk-peek">' +
      safeBox +
      (tracked ? '<p class="idk-note">' + esc(r.call.entry_date
        ? 'Model entry ' + px(r.call.entry) + ' on ' + r.call.entry_date + '. '
        : 'Indicative levels until the next NSE open is confirmed. ') +
        esc(r.plan.note) + (r.call.reason ? ' ' + esc(r.call.reason) + '.' : '') + '</p>' : '') +
      (r.price_asof ? '<p class="idk-note">Signal prices through ' + esc(r.price_asof) + '</p>' : '') +
      signalDetails(r, price) + paTicket +
      (paTicket || (r.timing && stateOf(r) !== 'confirmed') ? '' : pickRailHTML(r, price)) +
      (stats.length ? '<div class="idk-peek-stats">' + stats.map(function (st) { return '<span>' + esc(st) + '</span>'; }).join('') + '</div>' : '') +
      '<div class="idk-peek-cols">' +
        '<div><p class="idk-peek-h">Why it is on this list</p>' +
          (whys.length ? '<div class="idk-peek-chips">' + whys.map(function (w) { return '<span>' + esc(w) + '</span>'; }).join('') + '</div>' : '') +
          (evs ? '<ul class="idk-peek-ev">' + evs + '</ul>' : '') +
        '</div>' +
        '<div><p class="idk-peek-h">Story &amp; what to watch</p>' +
          (stories.length ? stories.join('') : '<p class="idk-peek-quiet">No fresh order, concall, policy circular, or large deal in the window.</p>') +
          cautions +
        '</div>' +
      '</div>' +
      '<footer class="idk-peek-f">' +
        '<a class="idk-peek-open" href="stock.html?ticker=' + encodeURIComponent(r.symbol) + '" data-t="' + esc(r.symbol) + '">Open full stock analysis ' + ARROW + '</a>' +
        (r.call && r.call.called && r.call.called.date ? '<span class="idk-note">First listed ' + esc(r.call.called.date) + (finite(r.call.called_price) ? ' at ' + px(r.call.called_price) : '') + '</span>' : '') +
      '</footer>' +
    '</div>';
  }

  function rowHTML(r, i, owned) {
    var sym = String(r.symbol || '').toUpperCase();
    var q = S.quotes[sym] || null;
    var label = window.AltahaStockLabel(r, q);
    var plan = r.plan || {}, held = plan.style === 'hold';
    var price = q && finite(q.ltp) ? q.ltp : r.price;
    var chg = q && finite(q.change_pct) ? q.change_pct : null;
    var why = (r.why || []).filter(function (w) { return !(r.pattern && w === r.pattern); })[0] || '';
    // Tape summaries often include the pattern, volume and live status verbatim.
    var pattern = String(r.pattern || '').replace(/^LIVE NOW · /, '');
    if (r.live_now) why = String(why).replace(/^📈 LIVE SWING · /, '');
    if (pattern && why.indexOf(pattern) === 0) pattern = '';
    var score = finite(r.conviction) ? Math.round(r.conviction) : null;
    var isOpen = S.peek === sym;
    var story = r.story
      ? '<span class="idk-story is-' + esc(r.story.tone || 'info') + '" title="' + esc(r.story.tag + ': ' + r.story.text) + '"><b>' + esc(r.story.tag) + '</b> ' + esc(r.story.text) + '</span>'
      : '';
    var caution = (r.cautions && r.cautions[0])
      ? '<span class="idk-caution is-' + esc(r.cautions[0].tone || 'warn') + '" title="' + esc(r.cautions[0].detail || '') + '">⚠ ' + esc(r.cautions[0].label) + '</span>'
      : '';
    var livePill = r.live_now
      ? '<span class="idk-live-pill" title="Firing live in the current session"><i class="idk-pulse" aria-hidden="true"></i>LIVE NOW</span>'
      : '';
    var volPill = (r.tape_engine && !/× vol/i.test(why) && finite(r.rvol) && Number(r.rvol) >= 1.8)
      ? '<span class="idk-vol-pill" title="Volume multiple vs normal baseline">' + Number(r.rvol).toFixed(1) + '× vol</span>'
      : '';
    var qTag = (r.quality_tag && r.quality_tag.tone === 'gain')
      ? '<span class="idk-qtag is-gain" title="' + esc(r.quality_tag.detail || '') + '">' + esc(r.quality_tag.label) + '</span>'
      : '';
    var paPill = (!r.timing && r.price_action && window.AltahaTiming)
      ? window.AltahaTiming.pill(r.price_action, { compact: true })
      : '';
    var pa = r.price_action;
    var state = stateOf(r);
    if (state && state !== 'confirmed') held = false;
    var badge = state ? '<span class="idk-state is-'+esc(state)+'">'+esc(STATES[state])+'</span>' : '';
    if (r.matches && r.matches.length > 1) badge += '<span class="idk-note">'+r.matches.length+
      ' matches · Primary '+esc(STRATS[r.primary_setup].label)+'</span>';
    var showPaPlan = !r.timing && !held && pa && pa.available && pa.side !== 'bearish' && finite(pa.stop);
    return '<li class="idk-item' + (isOpen ? ' is-open' : '') + (r.live_now ? ' is-live-row' : '') + '" style="--r:' + Math.min(i, 8) + '">' +
      '<div class="idk-row-wrap">' +
        '<a class="idk-row" href="stock.html?ticker=' + encodeURIComponent(r.symbol) + '" data-t="' + esc(r.symbol) + '">' +
          '<span class="idk-rank" aria-hidden="true">' + (i + 1) + '</span>' +
          '<span class="idk-row-id">' +
            '<span class="idk-row-top"><span class="idk-row-sym">' + esc(label.title) + '</span>' + livePill + badge + callAgeHTML(r) +
              (owned && owned[sym] ? '<span class="idk-own-pill">Owned</span>' : '') + '</span>' +
            (label.subtitle || r.sector ? '<span class="idk-industry">' +
              (label.subtitle ? '<span class="idk-row-name">' + esc(label.subtitle) + '</span>' : '') +
              (r.sector ? '<span class="idk-sector">' + esc(r.sector) + '</span>' : '') + '</span>' : '') +
          '</span>' +
          '<span class="idk-row-why">' +
            (pattern ? '<span class="idk-pattern">' + esc(pattern) + '</span>' : '') +
            volPill + qTag + paPill +
            (why ? '<span class="idk-thesis">' + esc(why) + '</span>' : '') +
            story + caution +
          '</span>' +
          '<span class="idk-row-px"><b>' + px(price) + '</b>' +
            '<small class="' + tone(chg) + '">' + (chg === null ? (q ? '—' : 'at the scan') : arrowed(chg) + ' today') + '</small></span>' +
          scoreRingHTML(score) +
          '<span class="idk-row-plan">' +
            (state && !held ? '<span class="idk-note">'+(state === 'invalidated' ? 'Invalidation '+px(r.timing.invalidation) : 'Level '+px(r.timing.trigger))+'</span>' : '') +
            (held && finite(plan.stop) ? '<span class="idk-badge is-exit">Exit ' + px(plan.stop) + (finite(plan.risk_pct) ? ' <i>−' + Number(plan.risk_pct).toFixed(1) + '%</i>' : '') + '</span>' : '') +
            (held && finite(plan.aim) ? '<span class="idk-badge is-aim">' + (r.tape_engine ? 'Target ' : 'Reference ') + px(plan.aim) + (finite(plan.aim_pct) ? ' <i>+' + Number(plan.aim_pct).toFixed(1) + '%</i>' : '') + '</span>' : '') +
            (function () {
              var sz = (held && finite(price) && finite(plan.risk_pct)) ? calcSafe(price, plan.risk_pct) : null;
              if (!sz) return '';
              return sz.skip
                ? '<span class="idk-badge is-safe" title="1 share exceeds the example position limit">1 share &gt; size limit</span>'
                : '<span class="idk-badge is-safe" title="Risks ~' + inr(sz.maxLoss) + ' (' + sz.lossPct + '% of your ' + inr(sz.budget) + ' budget)">Example size · ' + sz.qty + ' sh · ' + inr(sz.amount) + '</span>';
            })() +
            (showPaPlan && finite(pa.target) ? '<span class="idk-badge is-aim">Target ' + px(pa.target) + '</span>' : '') +
            (showPaPlan ? '<span class="idk-badge is-exit">Stop ' + px(pa.stop) + (finite(pa.risk_pct) ? ' <i>−' + Number(pa.risk_pct).toFixed(1) + '%</i>' : '') + '</span>' : '') +
          '</span>' +
        '</a>' +
        '<button type="button" class="idk-peek-btn' + (isOpen ? ' on' : '') + '" data-peek="' + esc(sym) + '" aria-expanded="' + isOpen + '" title="Quick peek at chart levels, Entry/Stop/Target, Position Sizer &amp; risks">' +
          (isOpen ? 'Hide' : r.timing ? 'Chart' : 'Peek') + '<i>▾</i></button>' +
      '</div>' +
      (isOpen ? peekHTML(r, price) : '') +
    '</li>';
  }

  /* Live scoreboard printed under the rows once this recipe has logged calls. */
  function replayHTML(h) {
    if (!h || !h.closed) return '';
    var metrics = ['Avg win '+signed(h.avg_win, 2), 'Avg loss '+signed(h.avg_loss, 2),
      'Closed-trade drawdown '+signed(h.max_drawdown_pct, 2), h.unresolved+' unresolved'];
    if (h.breakouts_measured) metrics.push(h.false_breakouts+'/'+h.breakouts_measured+' false breaks');
    return '<details class="idk-history"><summary>Historical replay · '+esc(h.closed)+' closed · '+
      esc(h.win_pct)+'% positive · '+signed(h.avg_net, 2)+' avg net</summary>' +
      '<p>'+esc(h.start)+' to '+esc(h.end)+' · '+esc(h.scans)+' daily scans · '+esc(h.cost_pct)+'% assumed round trip</p>' +
      '<p>'+esc(metrics.join(' · '))+'</p><p>Short NSE sample using price, volume and delivery. Excludes live alerts, '+
      'listing dates, sector caps, filings and deals. Drawdown compounds individual exits in sequence. Positions can overlap, so this is not portfolio performance.'+
      (h.breakouts_measured ? ' A false break fell below its trigger at a close or exit within three sessions.' : '') +
      '</p></details>';
  }
  function liveStripHTML(d) {
    var l = d && d.live;
    if (!l || d.study_current === false || d.recipe_current === false || !finite(l.calls) || Number(l.calls) < 1) return '';
    var bits = [];
    if (l.pending) bits.push(l.pending + ' pending');
    if (l.unresolved) bits.push(l.unresolved + ' unresolved');
    if (finite(l.open) && Number(l.open) > 0) {
      bits.push(l.open_up + '/' + l.open + ' active picks up' + (finite(l.open_avg_pct) ? ' (' + signed(l.open_avg_pct) + ' avg)' : ''));
    }
    if (l.closed && finite(l.win_pct)) {
      bits.push(l.wins + '/' + l.closed + ' closed positive after costs (' + signed(l.avg_net) + ' avg net)');
    } else if (finite(l.closed) && Number(l.closed) > 0) {
      bits.push(l.closed_up + '/' + l.closed + ' closed up' + (finite(l.closed_avg_pct) ? ' (' + signed(l.closed_avg_pct) + ' avg)' : ''));
    }
    if (d.engine === 'tape' && l.closed) {
      if (finite(l.win_pct)) bits.push(l.win_pct+'% positive');
      if (finite(l.avg_win)) bits.push('Avg win ' + signed(l.avg_win));
      if (finite(l.avg_loss)) bits.push('Avg loss ' + signed(l.avg_loss));
      if (finite(l.max_drawdown_pct)) bits.push('Closed-trade drawdown ' + signed(l.max_drawdown_pct));
      if (l.breakouts_measured) bits.push(l.false_breakouts+'/'+l.breakouts_measured+' false breaks');
      if (finite(l.cost_pct)) bits.push(l.cost_pct+'% assumed round trip');
    }
    if (l.best_open && l.best_open.symbol && finite(l.best_open.move_pct)) {
      bits.push('top active: ' + window.AltahaStockLabel(l.best_open).title + ' ' + signed(l.best_open.move_pct));
    }
    if (!bits.length) return '';
    return '<p class="idk-live-strip"><span class="idk-live-tag">'+(d.engine === 'tape' ? 'Forward paper record' : 'Live record')+'</span>' +
      (l.since ? 'Since ' + esc(l.since) + ' · ' : '') + esc(bits.join(' · ')) + '</p>';
  }

  /* Under Breakouts: tight bases sitting just below their breakout level. */
  function watchStripHTML(key, d) {
    if (key !== 'breakout') return '';
    var rows = (d && d.watch) || [];
    if (!rows.length) return '';
    return '<div class="idk-watch">' +
      '<div class="idk-watch-h"><p class="idk-kicker">Watch closely · almost there</p>' +
      '<span class="idk-note">' + plural(rows.length, 'tight base', 'tight bases') + ' within 3% of breaking out</span></div>' +
      '<div class="idk-watch-grid">' + rows.slice(0, 6).map(chip).join('') + '</div>' +
      (rows.length > 6 ? '<details><summary class="idk-seeall">Show ' + (rows.length - 6) +
        ' more bases</summary><div class="idk-watch-grid">' + rows.slice(6).map(chip).join('') + '</div></details>' : '') + '</div>';
    function chip(w) {
        return '<a class="idk-watch-chip" href="stock.html?ticker=' + encodeURIComponent(w.symbol) + '" data-t="' + esc(w.symbol) + '">' +
          '<span class="idk-watch-top"><b>' + esc(window.AltahaStockLabel(w).title) + '</b>' +
            (finite(w.to_top_pct) ? '<span class="idk-watch-away">' + Number(w.to_top_pct).toFixed(1) + '% away</span>' : '') + '</span>' +
          '<span class="idk-watch-sub">' + (w.pattern ? esc(w.pattern) + ' · ' : '') + 'Top ' + px(w.top) +
            (finite(w.width_pct) ? ' · ' + Number(w.width_pct).toFixed(0) + '% box' : '') + '</span>' +
          (w.catalyst ? '<span class="idk-watch-cat">' + esc(w.catalyst) + '</span>' : '') +
        '</a>';
    }
  }

  function transformationHTML(d) {
    function when(day) {
      return new Date(day + 'T00:00:00Z').toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' });
    }
    function amount(x) {
      return '₹' + Number(x).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    }
    function item(r) {
      var filing = /^https:\/\/(?:nsearchives|archives|www)\.nseindia\.(?:in|com)\//.test(r.source)
        ? '<a href="' + esc(r.source) + '" target="_blank" rel="noopener noreferrer">NSE filing</a>' : 'NSE filing';
      var status = r.confirmed
        ? '<strong>Confirmed ' + when(r.confirmed) + '</strong> · ' + esc(r.volume_x) + '× volume' +
          '<div>Closed at ' + amount(r.close) + ' above the prior high of ' + amount(r.prior_high) + '</div>'
        : 'Watching · ' + plural(Number(r.remaining), 'session', 'sessions') + ' left';
      return '<li class="idk-change">' +
        '<a class="idk-peek-open" href="stock.html?ticker=' + encodeURIComponent(r.symbol) + '" data-t="' + esc(r.symbol) + '">' +
          esc(r.name) + ARROW + '</a>' +
        '<div><span title="' + esc(r.detail || r.reason) + '">' + esc(r.reason) + '</span> · ' + filing + ' · ' + when(r.filed) + '</div>' +
        '<div class="idk-change-state">' + status + '</div></li>';
    }
    var body = '<p class="idk-quiet">Checking filings and closing prices…</p>';
    var retry = '<button type="button" class="idk-retry" data-retry="transformation">Try again</button>';
    if (d === false) body = '<p class="idk-quiet">The latest screen is unavailable. ' + retry + '</p>';
    if (d) {
      body = '<p class="idk-picks-meta">NSE close · ' + when(d.asof) + ' · Last ' + Number(d.recent_sessions) + ' sessions</p>' +
        (d.stale ? '<p class="idk-stale">Showing an older close. Newer data is pending. ' + retry + '</p>' : '') +
        (d.rows.length ? '<ul class="idk-rows">' + d.rows.map(item).join('') + '</ul>'
          : '<p class="idk-quiet">No new volume breakouts met both conditions.</p>') +
        (d.watch.length ? '<details class="idk-change-watch"><summary>Watching ' + plural(d.watch.length, 'company', 'companies') +
          ' · awaiting a breakout</summary><ul class="idk-rows">' + d.watch.map(item).join('') + '</ul></details>' : '') +
        '<p class="idk-note">A close above the previous 20 sessions’ high needs at least 1.5× their average volume. ' +
        'Minimum close ₹20 and median daily turnover ₹2 crore. Each company can confirm once in 63 sessions.</p>';
    }
    return '<section class="idk-picks" aria-labelledby="idk-picks-t">' + body + '</section>';
  }

  function picksHTML(key, animate) {
    if (key === 'alpha20') return alpha20HTML(S.lists[key]);
    if (key === 'beta') return betaHTML(S.lists[key]);
    if (key === 'transformation') return transformationHTML(S.lists[key]);
    var d = S.lists[key], P = picks(), owned = portfolioSet();
    var allRows = (d && d.rows) || [];
    var isTape = d && d.engine === 'tape';
    var readyRows = allRows.filter(function (r) {
      var st = r && r.price_action && r.price_action.state;
      if (isTape) return stateOf(r) === 'confirmed';
      return st === 'enter_now' || st === 'watch_trigger' || st === 'near_support';
    });
    var primaryRows = allRows.filter(function(r){return !r.primary_setup || r.primary_setup === key;});
    var readyBtn = readyRows.length || S.timingOnly || (isTape && allRows.length)
      ? '<button type="button" class="idk-peek-btn' + (S.timingOnly ? ' on' : '') + '" data-timing-only="1" aria-pressed="' + (!!S.timingOnly) + '">' +
          (isTape ? 'Confirmed (' : 'Entry ready (') + readyRows.length + ')</button>'
      : '';
    if (isTape && primaryRows.length !== allRows.length) {
      readyBtn += '<button type="button" class="idk-peek-btn'+(S.primaryOnly?' on':'')+
        '" data-primary-only aria-pressed="'+!!S.primaryOnly+'">Primary only ('+primaryRows.length+')</button>';
    }
    var capBtn = '<button type="button" class="idk-peek-btn' + (S.includeLarge ? ' on' : '') +
      '" data-include-large="1" aria-pressed="' + (!!S.includeLarge) +
      '" title="Default hides heavyweights above ₹35,000 Cr so agile small &amp; mid-caps with room to run lead">' +
      (S.includeLarge ? 'Large caps included' : 'Small &amp; mid-caps (&lt; ₹35k Cr)') + '</button>';
    var filterBtns = capBtn + readyBtn;
    var head = '<header class="idk-picks-h"><div><h3>' + (isTape ? 'Chart signals' : 'Ranked picks') + '</h3>' +
      (d && P && P.updatedText ? '<span class="idk-picks-meta">' + esc(P.updatedText(d)) + '</span>' : '') +
      '</div><div class="idk-filters">' + filterBtns + '</div></header>';
    var body, shownRows = [];
    if (d === undefined || d === null) {
      body = '<ol class="idk-rows is-skel" aria-hidden="true">' + [0, 1, 2, 3, 4].map(function () { return '<li><span class="idk-skel"></span></li>'; }).join('') + '</ol>';
    } else if (d === false) {
      body = '<p class="idk-quiet">The picks could not be loaded. If the site has been idle it takes about thirty seconds to wake. ' +
        '<button type="button" class="idk-retry" data-retry="' + key + '">Try again</button></p>';
    } else if (d.available === false) {
      body = '<p class="idk-quiet">No scan has run yet, so there are no picks to show.</p>';
    } else if (!allRows.length) {
      body = '<p class="idk-quiet">' + esc(d.empty_text || 'Nothing passed every test in this scan.') + '</p>';
    } else {
      var pool = S.timingOnly ? readyRows : allRows;
      if (S.primaryOnly) pool = pool.filter(function(r){return primaryRows.indexOf(r) >= 0;});
      shownRows = S.expanded[key] ? pool : pool.slice(0, 5);
      body = (d.staleness && d.staleness.warn ? '<p class="idk-stale">' + esc(d.staleness.text || 'This list is old.') + '</p>' : '') +
        '<ol class="idk-rows' + (animate && !calm() ? ' is-fresh' : '') + '">' + shownRows.map(function (r, i) { return rowHTML(r, i, owned); }).join('') + '</ol>' +
        (!pool.length ? '<p class="idk-quiet">No matches for these filters.</p>' : '');
    }
    var n = d && d.rows ? d.rows.length : 0, open = !!S.expanded[key];
    var hasAim = shownRows.some(function (r) { return r && r.plan && r.plan.style === 'hold' && finite(r.plan.aim); });
    var note = shownRows.some(function (r) { return r.price_asof; })
      ? 'Daily picks use the next open. Levels are indicative until confirmed. Tap Peek for the plan.'
      : (hasAim ? 'Tap Peek for levels, story &amp; risks.' : 'Tap Peek for the exit plan and risks.');
    if (isTape) note = 'Near trigger · within 3% of the level. Extended · over 6% above it. Only daily confirmations enter the paper record at the next open.';
    body += liveStripHTML(d);
    if (isTape && d.historical) body += replayHTML(d.historical);
    return '<section class="idk-picks" aria-labelledby="idk-picks-t">' + head + (allRows.length ? safeBarHTML() : '') + body + watchStripHTML(key, d) +
      (n ? '<footer class="idk-picks-f">' +
        (n > 5 ? '<button type="button" class="idk-seeall" data-see="' + key + '" aria-expanded="' + open + '">' +
          (open ? 'Show the top 5' : 'See all ' + n + ' picks') + ' <span class="idk-chev' + (open ? ' up' : '') + '" aria-hidden="true">' + CHEV + '</span></button>'
          : '<span class="idk-note">All ' + plural(n, 'pick', 'picks') + ' on this list.</span>') +
        '<span class="idk-note">' + note + '</span></footer>' : '') +
    '</section>';
  }

  function listPanel(p) {
    var key = S.chosen[p.id];
    return scanBarHTML(p) +
      '<div class="idk-workspace">' +
        '<div class="idk-selector">' +
          '<button type="button" id="idk-switch" aria-controls="idk-options" aria-expanded="false">Change strategy ' + CHEV + '</button>' +
          '<div id="idk-options" class="idk-strats" role="group" aria-label="' + esc(p.name) + ' strategies">' +
            '<h2>Strategies</h2>' +
            p.lists.map(function (k, i) { return stratHTML(k, i, p.id); }).join('') +
          '</div>' +
        '</div>' +
        '<div class="idk-feature">' + featureHTML(key) + '</div>' +
        '<div id="idk-picks">' + picksHTML(key, true) + '</div>' +
      '</div>';
  }

  function showOptions(open, restoreFocus) {
    var button = $('idk-switch');
    button.setAttribute('aria-expanded', String(open));
    if (!open && restoreFocus !== false && button.offsetWidth) button.focus({ preventScroll: true });
  }

  /* ── Intraday ─────────────────────────────────────────────────────────── */

  function nowMs() { return Date.now() + S.skew; }

  /* The status of a call, as one short badge. */
  function badge(st) {
    var m = {
      live: ['ACTIVE', 'is-info'], none: ['ACTIVE', 'is-info'], last: ['NO FRESH PRICE', 'is-quiet'],
      t1: ['T1 HIT', 'is-gain is-win'], target: ['TARGET HIT', 'is-gain is-win'], stop: ['STOPPED', 'is-loss'],
      closed: ['CLOSED 3:15', st.tone === 'won' ? 'is-gain' : st.tone === 'lost' ? 'is-loss' : 'is-quiet']
    }[st.key];
    if (st.key === 'final') {
      m = st.outcome === 'TARGET' ? ['TARGET HIT', 'is-gain is-win'] : st.outcome === 'STOP' ? ['STOPPED', 'is-loss']
        : ['CLOSED 3:15', st.tone === 'won' ? 'is-gain' : st.tone === 'lost' ? 'is-loss' : 'is-quiet'];
    }
    m = m || ['ACTIVE', 'is-info'];
    return '<span class="idk-badge ' + m[1] + '">' + m[0] + '</span>';
  }

  /* Stop → trigger → half-book → target, on one line, with where the price
     is now. Positions are in risk units (the stop is −1R, the trigger 0, the
     half-book +1R, the target +RR), the same scale as the Alerts page. */
  function railHTML(a, st) {
    var L = logic(), rr = (L && L.num(a.rr)) || 2;
    var at = function (x) { return Math.round(Math.max(0, Math.min(1, (x + 1) / (rr + 1))) * 1000) / 10; };
    var rl = st.key === 'final' ? null : (L ? L.rail(a) : null);
    var e = at(0), t1 = at(1);
    var nowPos = rl ? rl.now : null;
    var fill = nowPos === null ? '' : '<span class="idk-rail-fill ' + (nowPos >= e ? 'up' : 'dn') + '" style="left:' + Math.min(e, nowPos) + '%;width:' + Math.abs(nowPos - e).toFixed(1) + '%"></span>';
    var words = 'Stop ' + px(a.stop) + ', trigger ' + px(a.entry) + ', half-book ' + px(a.t1) + ', target ' + px(a.target) +
      (nowPos === null ? '' : ', now ' + (rl.r >= 0 ? rl.r.toFixed(1) + 'R in its favour' : Math.abs(rl.r).toFixed(1) + 'R against it'));
    return '<div class="idk-rail" role="img" aria-label="' + esc(words) + '">' +
      '<span class="idk-rail-track"></span>' + fill +
      '<span class="idk-rail-tick is-sl" style="left:0%"></span>' +
      '<span class="idk-rail-tick" style="left:' + e + '%"></span>' +
      '<span class="idk-rail-tick is-t1' + (a.t1_hit ? ' hit' : '') + '" style="left:' + t1 + '%"></span>' +
      '<span class="idk-rail-tick is-tg" style="left:100%"></span>' +
      (nowPos === null ? '' : '<span class="idk-rail-now ' + (rl.r >= 0 ? 'up' : 'dn') + '" style="left:' + nowPos + '%"></span>') +
    '</div>' +
    '<div class="idk-rail-l" aria-hidden="true">' +
      '<span style="left:0%"><b>SL</b>' + px(a.stop) + '</span>' +
      '<span style="left:' + e + '%"><b>Trig</b>' + px(a.entry) + '</span>' +
      '<span style="left:' + t1 + '%"><b>T1</b>' + px(a.t1) + '</span>' +
      '<span style="left:100%"><b>Tgt</b>' + px(a.target) + '</span>' +
    '</div>';
  }

  function callHTML(it, sample, idx) {
    var L = logic(), a = it.rec, sel = L.isSelect(a), swg = !!(L.isSwing && L.isSwing(a)), sell = a.direction === 'DOWN';
    var st = L.liveState(a, nowMs());
    var pnl = st.pnl, ltp = st.price || (finite(a.live_price) ? a.live_price : null);
    var pn = L.partnerNote(it);
    var clues = [];
    var trMap = { strong_up: 'Strong uptrend', up: 'Daily uptrend', strong_down: 'Strong downtrend', down: 'Daily downtrend' };
    if (a.daily_trend && trMap[a.daily_trend]) clues.push(trMap[a.daily_trend]);
    if (finite(a.coil_ratio) && Number(a.coil_ratio) <= 0.78) clues.push('Tight coil');
    if (finite(a.rsi14)) clues.push('RSI ' + Math.round(Number(a.rsi14)));
    if (!sell && finite(a.leader_score) && Number(a.leader_score) >= 70) clues.push('Leader ' + Math.round(Number(a.leader_score)));
    if (!sell && finite(a.deliv_pct) && finite(a.deliv_mult) && Number(a.deliv_mult) >= 1.5 && Number(a.deliv_pct) >= 45) {
      clues.push('Delivery ' + Math.round(Number(a.deliv_pct)) + '%');
    }
    if (a.filing && a.filing.caution) clues.push('News caution');
    var laneTag = swg ? '<span class="idk-lane is-select">' + SWING_IC + ' Swing · 5–' + (L.num(a.hold_days) || 15) + 'd</span>'
      : sel ? '<span class="idk-lane is-select">' + STAR + ' Select</span>'
      : '<span class="idk-lane">Classic</span>';
    var stStyle = typeof idx === 'number' ? ' style="--i:' + Math.min(idx, 6) + '"' : '';
    return '<article class="idk-call' + (sel || swg ? ' is-select' : '') + (L.isStopped(a) ? ' is-stopped' : '') + '"' + stStyle + '>' +
      '<header class="idk-call-h">' +
        '<a class="idk-call-sym" href="stock.html?ticker=' + encodeURIComponent(a.symbol) + '">' + esc(window.AltahaStockLabel(a).title) + '</a>' +
        '<span class="idk-side ' + (sell ? 'is-sell' : 'is-buy') + '">' + (sell ? 'SELL' : 'BUY') + '</span>' +
        laneTag +
        badge(st) +
      '</header>' +
      '<div class="idk-call-m">' +
        '<span class="idk-call-pnl ' + tone(pnl) + '">' + (finite(pnl) ? arrowed(pnl) : '—') + '</span>' +
        '<span class="idk-call-ltp">' + (ltp ? 'LTP ' + px(ltp) : '') + '</span>' +
        '<span class="idk-call-when">' + esc(a.setup || (sell ? 'Breakdown' : 'Breakout')) + ' · ' + esc(L.clock12(a.time) || a.time || '') +
          (finite(a.score) ? ' · Score ' + Math.round(a.score) : '') + '</span>' +
      '</div>' +
      railHTML(a, st) +
      (swg && finite(a.entry) && finite(a.risk_pct) ? safeBoxHTML(a.entry, a.risk_pct, 'daily-close stop') : '') +
      (clues.length ? '<p class="idk-call-pair">' + esc(clues.join(' · ')) + '</p>' : '') +
      (pn ? '<p class="idk-call-pair">' + (pn.lane === 'select' ? STAR + ' ' : '') + esc(pn.text) + '</p>' : '') +
      (sample ? '<p class="idk-call-pair">A call that has finished, shown as a sample.</p>' : '') +
    '</article>';
  }

  /* The day from 9:15 to 3:30 on two tracks: ★ Select above, Classic below.
     Nothing is drawn past now. A signed-out reader gets the marks without
     names. */
  function tapeHTML(rows, guest) {
    var L = logic(), now = nowMs();
    var nowPos = L.tlNow(now);
    var a = S.alerts, pace = a && a.d && (a.d.pacing || (a.b && a.b.pacing)) || null;
    var off = L.selectOff(pace, a && a.b && a.b.lanes);
    var bands = off ? [] : L.tlBands(pace, rows);
    var dots = L.tlDots(rows, { now: now, gap: 3.6 }).filter(function (d) { return nowPos === null || d.left <= nowPos + 0.05; });
    function track(lane) {
      var mine = dots.filter(function (d) { return d.lane === lane; });
      var lbl = lane === 'select' ? STAR + ' Select' : lane === 'swing' ? SWING_IC + ' Swing' : 'Classic';
      return '<div class="idk-tl-track is-' + (lane === 'swing' ? 'select' : lane) + '">' +
        '<span class="idk-tl-lbl">' + lbl + '</span>' +
        '<span class="idk-tl-line">' +
          (lane === 'select' ? bands.map(function (b) {
            return '<span class="idk-tl-band' + (b.current ? ' is-now' : '') + '" style="left:' + b.left + '%;width:' + b.width + '%" title="' +
              esc(b.label + ': ' + b.used + ' of ' + b.cap + ' Select slots used') + '"></span>';
          }).join('') : '') +
          mine.map(function (d) {
            var mark = lane === 'select' || lane === 'swing' ? STAR : '<i></i>';
            var lift = d.stack ? ' style="left:' + d.left + '%;--lift:' + d.stack + '"' : ' style="left:' + d.left + '%"';
            return guest
              ? '<span class="idk-tl-dot is-' + d.tone + '"' + lift + ' aria-hidden="true">' + mark + '</span>'
              : '<span class="idk-tl-dot is-' + d.tone + '"' + lift + ' title="' + esc(d.label) + '" role="img" aria-label="' + esc(d.label) + '">' + mark + '</span>';
          }).join('') +
          (nowPos !== null ? '<span class="idk-tl-now" style="left:' + nowPos + '%"></span>' : '') +
        '</span></div>';
    }
    var hasSwing = dots.some(function (d) { return d.lane === 'swing'; });
    var hours = L.tlHours().map(function (h) {
      // Every other hour is dropped on a phone (ideas-desk.css), where they would touch.
      var odd = !h.edge && ['10:00', '12:00', '14:00', '15:00'].indexOf(h.t) >= 0;
      return '<span class="' + (h.edge ? 'is-' + h.edge : '') + (odd ? ' is-minor' : '') + '" style="left:' + h.left + '%">' + h.label + '</span>';
    }).join('');
    return '<div class="idk-tl">' + track('select') + (hasSwing ? track('swing') : '') + track('classic') +
      '<div class="idk-tl-hours" aria-hidden="true"><span class="idk-tl-lbl"></span><span class="idk-tl-line">' + hours + '</span></div></div>';
  }

  function tapeHead(c, rows) {
    var L = logic(), a = S.alerts;
    var stocks = a && a.b && a.b.usable ? L.num(a.b.stocks) : null;
    var pace = a && a.d && (a.d.pacing || (a.b && a.b.pacing)) || null;
    var bands = L.selectOff(pace, a && a.b && a.b.lanes) ? [] : L.tlBands(pace, rows);
    var cur = null;
    bands.forEach(function (b, i) { if (b.current) cur = { i: i, b: b }; });
    var slot = cur ? ' (session ' + (cur.i + 1) + ' of ' + bands.length + ', ' + cur.b.used + '/' + cur.b.cap + ' slots)' : '';
    var status = c.live ? 'Live now' : c.open ? 'Paused' : 'Market closed';
    return '<header class="idk-tape-h">' +
      '<p class="idk-tape-t"><i class="idk-pulse' + (c.live ? '' : ' is-off') + '" aria-hidden="true"></i>' +
        '<b>Today’s Live Tape</b><span>' + esc(status) + (stocks ? ' · Watching ' + stocks.toLocaleString('en-IN') + ' stocks' : '') + '</span></p>' +
      '<p class="idk-tape-c"><span class="idk-st-mini">★</span> Select: <b>' + c.select + '</b> fired' + esc(slot) +
        (c.swing ? ' · Swing: <b>' + c.swing + '</b> open' : '') +
        ' · Classic: <b>' + c.classic + '</b> fired</p>' +
    '</header>';
  }

  function laneSwitch(c) {
    var b = S.alerts && S.alerts.b, ln = (b && b.lanes) || {};
    var offNote = function (k) { return ln[k] && ln[k].enabled === false; };
    var cap = S.lane === 'swing'
      ? 'Multi-week positional breakouts (1–3/day) · liquid leaders · end-of-day exit line · 10:15 am to 3:10 pm'
      : S.lane === 'select'
        ? (offNote('select') ? 'Intraday Select tips are switched off by default to avoid noisy whipsaws. Use Swing or Live Watch Radar below.' : 'Curated intraday setups aligned with daily trend & Nifty · 9:30 am to 2:00 pm')
        : (offNote('classic') ? 'Classic 15/day intraday tips are switched off by default to stop daily whipsaw losses. Use Swing or Live Watch Radar below.' : 'Every live breakout and intraday call as it fires');
    return '<div class="idk-lanes">' +
      '<div class="idk-seg" role="tablist" aria-label="Alert lane">' +
        LANES.map(function (l) {
          var on = S.lane === l, n = l === 'select' ? c.select : l === 'swing' ? c.swing : c.classic;
          var label = l === 'select' ? STAR + ' Select' : l === 'swing' ? SWING_IC + ' Swing' : 'Classic';
          var suffix = offNote(l) ? ' · off' : ' (' + n + ')';
          return '<button type="button" role="tab" class="idk-seg-b' + (on ? ' on' : '') + '" id="idk-lane-' + l + '" data-lane="' + l + '"' +
            ' aria-selected="' + on + '" aria-controls="idk-calls" tabindex="' + (on ? '0' : '-1') + '">' +
            label + ' <span class="idk-seg-n">' + suffix + '</span></button>';
        }).join('') +
      '</div><p class="idk-lane-cap">' + esc(cap) + '</p></div>';
  }

  /* Neutral Live Watch Radar (watch only — no Buy/Sell/SL/Target cards), plus
     stocks testing a Swing breakout level right now or sitting close to a base. */
  function radarStripHTML(b, c, guest) {
    if (guest || !b) return '';
    var L = logic(), out = '';
    var movers = Array.isArray(b.radar) ? b.radar : [];
    if (movers.length) {
      out += '<section class="idk-watch idk-radar">' +
        '<div class="idk-watch-h"><p class="idk-kicker">Live Watch Radar · watch only</p>' +
        '<span class="idk-note">Fast intraday movers on heavy volume — informational only, not Buy/Sell tips</span></div>' +
        '<div class="idk-watch-grid">' + movers.slice(0, 6).map(function (w) {
          var dn = w.dir === 'DOWN';
          return '<a class="idk-watch-chip" href="stock.html?ticker=' + encodeURIComponent(w.symbol) + '" data-t="' + esc(w.symbol) + '">' +
            '<span class="idk-watch-top"><b>' + esc(window.AltahaStockLabel(w).title) + '</b>' +
              '<span class="idk-watch-away ' + (dn ? 'dn' : 'up') + '">' + (dn ? '▼ ' : '▲ ') + signed(w.change_pct, 1) + '</span></span>' +
            '<span class="idk-watch-sub">' + px(w.price) + (finite(w.rvol) ? ' · ' + Number(w.rvol).toFixed(1) + '× vol' : '') + '</span>' +
            (w.setup ? '<span class="idk-watch-cat">' + esc(w.setup) + (finite(w.level) ? ' · ' + px(w.level) : '') + '</span>' : '') +
          '</a>';
        }).join('') + '</div></section>';
    }
    var waiting = (L && L.radarSort ? L.radarSort(b.waiting || []) : (b.waiting || []));
    if (waiting.length) {
      out += '<section class="idk-watch idk-radar">' +
        '<div class="idk-watch-h"><p class="idk-kicker">Testing a Swing level right now</p>' +
        '<span class="idk-note">' + plural(waiting.length, 'stock', 'stocks') + ' knocking on a breakout level</span></div>' +
        '<div class="idk-watch-grid">' + waiting.slice(0, 6).map(function (w) {
          var dn = w.dir === 'DOWN';
          return '<a class="idk-watch-chip" href="stock.html?ticker=' + encodeURIComponent(w.symbol) + '" data-t="' + esc(w.symbol) + '">' +
            '<span class="idk-watch-top"><b>' + esc(window.AltahaStockLabel(w).title) + '</b>' +
              '<span class="idk-watch-away ' + (dn ? 'dn' : 'up') + '">' + (dn ? '▼ ' : '▲ ') + px(w.price) + '</span></span>' +
            '<span class="idk-watch-sub">' + esc(w.setup || 'Level') + ' ' + px(w.level) + '</span>' +
            (w.why ? '<span class="idk-watch-cat">' + esc(w.why) + '</span>' : '') +
          '</a>';
        }).join('') + '</div></section>';
    }
    var near = b.near || [];
    if (!c.open && near.length) {
      out += '<section class="idk-watch idk-radar">' +
        '<div class="idk-watch-h"><p class="idk-kicker">Closest to a Swing breakout · next session</p>' +
        '<span class="idk-note">' + plural(near.length, 'stock', 'stocks') + ' sitting within 3% of a base top</span></div>' +
        '<div class="idk-watch-grid">' + near.slice(0, 6).map(function (w) {
          var dn = w.dir === 'DOWN';
          return '<a class="idk-watch-chip" href="stock.html?ticker=' + encodeURIComponent(w.symbol) + '" data-t="' + esc(w.symbol) + '">' +
            '<span class="idk-watch-top"><b>' + esc(window.AltahaStockLabel(w).title) + '</b>' +
              (finite(w.away_pct) ? '<span class="idk-watch-away">' + Number(w.away_pct).toFixed(1) + '% away</span>' : '') + '</span>' +
            '<span class="idk-watch-sub">' + (dn ? '▼ ' : '▲ ') + esc(w.label || w.kind || 'Level') + ' ' + px(w.level) + '</span>' +
          '</a>';
        }).join('') + '</div></section>';
    }
    return out;
  }

  function intradayPanel() {
    var L = logic(), a = S.alerts;
    if (!L || !a) {
      return ownerLiveHTML() + '<div class="idk-tape is-wait"><p class="idk-quiet">' + (S.alertsTried
        ? 'The alerts could not be reached just now. This tries again every minute. ' +
          '<button type="button" class="idk-retry" data-retry="alerts">Try again</button>'
        : '<i class="idk-wait" aria-hidden="true"></i> Connecting to the scanner…') + '</p></div>';
    }
    var rows = (a.d && a.d.alerts_today) || [];
    var pool = S.lane === 'swing' ? allAlertRows(a.d) : rows;
    var c = alertCounts();
    var guest = signedOut();
    var out = ownerLiveHTML() + '<div class="idk-tape">' + tapeHead(c, rows) + tapeHTML(rows, guest) + '</div>' + telegramHTML() + laneSwitch(c) + (S.lane === 'swing' && !guest ? safeBarHTML() : '');
    var items = L.items(pool, S.lane);
    var lanes = (a.b && a.b.lanes) || {};
    var isOff = lanes[S.lane] && lanes[S.lane].enabled === false;
    var first = L.firstCall && L.firstCall(lanes) || '10:15 am';
    var laneName = S.lane === 'select' ? '★ Select' : S.lane === 'swing' ? 'Swing' : 'Classic';
    out += '<div class="idk-calls" id="idk-calls" role="tabpanel" aria-labelledby="idk-lane-' + S.lane + '">';
    if (guest) {
      out += guestHTML(pool, c);
    } else if (!items.length) {
      out += '<p class="idk-quiet idk-calls-empty">' + (isOff
        ? laneName + ' intraday Buy/Sell tips are switched off to prevent noisy intraday losses. Switch to Swing for multi-week breakouts or watch the Live Radar below.'
        : (c.open
          ? 'No ' + laneName + ' breakout yet today. High-conviction Swing breakouts fire from ' + esc(first) + ' once a clean leader holds above its base.'
          : 'No ' + laneName + ' breakout today. The next session opens at 9:15 am; Swing alerts watch from ' + esc(first) + '.')) + '</p>';
    } else {
      out += '<div class="idk-call-grid">' + items.map(function (it, idx) { return callHTML(it, false, idx); }).join('') + '</div>';
    }
    out += '</div>';
    out += radarStripHTML(a.b, c, guest);
    out += '<p class="idk-full"><button type="button" class="idk-seeall" data-goto="research/live">Open the full alerts desk ' + ARROW + '</button>' +
      '<span class="idk-note">Multi-week Swing calls, Live Watch Radar, and Telegram alerts.</span></p>';
    return out;
  }

  /* Signed out: the counts and the tape are above; here, one finished call
     spanning row 1 and two balanced blurred stand-ins below (no empty slot). */
  function guestHTML(rows, c) {
    var L = logic();
    var done = L.items(rows, S.lane).filter(function (it) {
      var r = it.rec;
      return r && (r.outcome || r.live_outcome);
    });
    var sample = done.length ? done[done.length - 1] : null;
    var fake = '<article class="idk-call is-blur" aria-hidden="true"><header class="idk-call-h"><span class="idk-fake w1"></span><span class="idk-fake w2"></span><span class="idk-fake w3"></span></header>' +
      '<div class="idk-call-m"><span class="idk-fake w2"></span><span class="idk-fake w3"></span></div><div class="idk-rail"><span class="idk-rail-track"></span></div>' +
      '<div class="idk-fake-rows"><span class="idk-fake w1"></span><span class="idk-fake w1"></span><span class="idk-fake w1"></span></div></article>';
    return '<div class="idk-call-grid is-guest">' +
        (sample ? callHTML(sample, true, 0) : '<p class="idk-quiet">A finished call appears here as a sample once today’s first call has closed.</p>') +
        fake + fake +
      '</div>' +
      '<div class="idk-unlock" role="region" aria-labelledby="idk-unlock-t">' +
        '<div><p class="idk-unlock-t" id="idk-unlock-t">Sign in to unlock live ★ Select, 📈 Swing &amp; Classic calls, stop/target rails &amp; Telegram alerts</p>' +
        '<p class="idk-note">' + c.select + ' Select, ' + c.swing + ' Swing and ' + c.classic + ' Classic calls today. No password: we email you a six-digit code. It is free.</p></div>' +
        '<a class="idk-signin" href="' + esc(signinHref()) + '">Sign in</a>' +
      '</div>';
  }

  function signinHref() {
    var file = (location.pathname.split('/').pop() || 'index.html');
    if (!/^[a-z][a-z0-9-]*\.html$/.test(file)) file = 'index.html';
    return 'signin.html?next=' + encodeURIComponent(file + '#ideas/intraday' + (S.lane && S.lane !== 'swing' ? '/' + S.lane : ''));
  }

  /* ── Drawing the workspace ────────────────────────────────────────────── */

  function paintPanel(animate) {
    var panel = $('idk-panel');
    if (!panel) return;
    var p = pillar(S.pillar);
    var focus = document.activeElement && panel.contains(document.activeElement)
      ? (document.activeElement.dataset.list ? '[data-list="' + document.activeElement.dataset.list + '"]'
        : document.activeElement.dataset.lane ? '[data-lane="' + document.activeElement.dataset.lane + '"]' : null) : null;
    panel.setAttribute('aria-labelledby', 'idk-tab-' + p.id);
    panel.className = 'idk-panel is-' + p.id + (animate && !calm() ? ' is-enter' : '');
    panel.innerHTML = p.id === 'intraday' ? intradayPanel() : listPanel(p);
    drawSignal(panel);
    if (focus) { var f = panel.querySelector(focus); if (f) f.focus(); }
    /* An entrance starts at opacity 0. If something pauses animations (an
       extension, a browser setting the media query misses), that start
       would be the end; so once every entrance has played, they go. */
    clearTimeout(panel._idkEnter);
    if (/is-enter/.test(panel.className)) panel._idkEnter = setTimeout(function () { panel.classList.remove('is-enter'); }, 1200);
    var fresh = panel.querySelector('.idk-rows.is-fresh');
    if (fresh) setTimeout(function () { fresh.classList.remove('is-fresh'); }, 950);
  }

  /* Only the picks under the cards, when the chosen list or its quotes change. */
  function paintPicks(animate) {
    var host = $('idk-picks');
    if (!host || S.pillar === 'intraday') return;
    var active = document.activeElement;
    var focus = host.contains(active) && active.closest('[data-timing-only], [data-primary-only], [data-include-large], [data-peek]');
    var budgetOpen = host.querySelector('.idk-budget-toggle[open]');
    var watchOpen = host.querySelector('.idk-change-watch[open]');
    var studyOpen = host.querySelector('.idk-beta-study[open]');
    var expandedStocks = Array.from(host.querySelectorAll('[data-beta-stock][open], [data-alpha20-stock][open]'));
    var stockFocus = host.contains(active) && active.closest('[data-beta-stock], [data-alpha20-stock]');
    var betaFocus = host.contains(active) && active.closest('[data-beta-decline], [data-alpha20-thrust], .idk-beta-study summary');
    host.innerHTML = picksHTML(S.chosen[S.pillar], !!animate);
    drawSignal(host);
    if (focus) {
      var button = focus.hasAttribute('data-peek')
        ? Array.from(host.querySelectorAll('[data-peek]')).find(function (b) { return b.dataset.peek === focus.dataset.peek; })
        : host.querySelector(focus.hasAttribute('data-include-large') ? '[data-include-large]' : (focus.hasAttribute('data-primary-only') ? '[data-primary-only]' : '[data-timing-only]'));
      if (button) button.focus({ preventScroll: true });
    }
    if (budgetOpen && host.querySelector('.idk-budget-toggle')) host.querySelector('.idk-budget-toggle').open = true;
    if (studyOpen && host.querySelector('.idk-beta-study')) host.querySelector('.idk-beta-study').open = true;
    if (expandedStocks.length) host.querySelectorAll('[data-beta-stock], [data-alpha20-stock]').forEach(function (el) {
      var keyAttr = el.dataset.betaStock ? 'betaStock' : 'alpha20Stock';
      var previous = expandedStocks.find(function (old) { return old.dataset[keyAttr] === el.dataset[keyAttr]; });
      if (!previous) return;
      el.open = true;
      if (previous === stockFocus) {
        var control = active.dataset.betaCheck
          ? el.querySelector('[data-beta-check="' + active.dataset.betaCheck + '"]')
          : active.dataset.alpha20Check
          ? el.querySelector('[data-alpha20-check="' + active.dataset.alpha20Check + '"]')
          : el.querySelector('summary');
        if (control) control.focus({ preventScroll: true });
      }
    });
    if (betaFocus) {
      var sel = betaFocus.tagName === 'SUMMARY' ? '.idk-beta-study summary'
        : betaFocus.hasAttribute('data-alpha20-thrust') ? '[data-alpha20-thrust]' : '[data-beta-decline]';
      var replacement = host.querySelector(sel);
      if (replacement) replacement.focus({ preventScroll: true });
    }
    if (watchOpen && host.querySelector('.idk-change-watch')) host.querySelector('.idk-change-watch').open = true;
    var fresh = host.querySelector('.idk-rows.is-fresh');
    clearTimeout(host._idkFresh);
    if (fresh) host._idkFresh = setTimeout(function () { fresh.classList.remove('is-fresh'); }, 950);
  }

  function paintAll(animate) { paintSpot(); paintDoors(); paintPanel(animate); }

  /* ── Data ─────────────────────────────────────────────────────────────── */

  function loadConfluence(force) {
    if (S.confluenceAsked && !force) return;
    S.confluenceAsked = true;
    var qs = '/ideas/confluence?limit=6' + (S.includeLarge ? '' : '&max_mcap_cr=35000');
    getJSON(qs, 25000).then(function (d) {
      if (!d) { S.confluenceAsked = false; return; }
      S.confluence = d;
      paintSpot();
      var syms = (d.rows || []).slice(0, 4).map(function (r) { return String(r.symbol || '').toUpperCase(); }).filter(Boolean);
      loadQuotesList(syms);
    });
  }

  // Quotes can invalidate a setup or move it beyond its trigger. Keep
  // the selector counts in step with the filters without replacing buttons.
  function updateSignals() {
    if (S.pillar !== 'technicals') return;
    S.host.querySelectorAll('.idk-strat').forEach(function (card) {
      var key = card.dataset.list, list = S.lists[key];
      if (list && list.engine === 'tape') {
        var meta = card.querySelector('.idk-strat-meta');
        var old = meta.querySelector('.idk-proof');
        if (old) old.outerHTML = proofHTML(list);
      }
    });
  }

  function loadQuotesList(syms) {
    var now = Date.now();
    var want = (syms || []).filter(function (s) { return s && !(S.quoteAsked[s] && now - S.quoteAsked[s] < 60000); });
    if (!want.length) return;
    want.forEach(function (s) { S.quoteAsked[s] = now; });
    getJSON('/watchlist/quotes?symbols=' + encodeURIComponent(want.join(',')), 30000).then(function (q) {
      ((q && q.rows) || []).forEach(function (r) { if (r && r.symbol) S.quotes[String(r.symbol).toUpperCase()] = r; });
      paintSpot();
      updateSignals();
      paintPicks();
    });
  }

  function loadList(key, force, fresh) {
    var P = picks();
    if (!P || !P.load || (S.asked[key] && !force)) return;
    S.asked[key] = true;
    var request = key === 'alpha20'
      ? getJSON('/ideas/alpha20').then(function (d) {
          if (!d || !d.asof || !d.session || !d.proof || d.proof.version !== 1 || !Array.isArray(d.rows) ||
              ['building', 'unavailable', 'ready'].indexOf(d.status) < 0) return null;
          return d;
        })
      : key === 'beta'
      ? getJSON('/ideas/beta').then(function (d) {
          if (!d || !d.asof || !d.session || !d.proof || d.proof.version !== 2 || !Array.isArray(d.rows) ||
              ['building', 'unavailable', 'ready'].indexOf(d.status) < 0) return null;
          return d;
        })
      : key === 'transformation'
      ? getJSON('/ideas/transformation').then(function (d) {
          return d && d.asof && Array.isArray(d.rows) && Array.isArray(d.watch) ? d : null;
        })
      : P.load(key, !!fresh, { includeLarge: S.includeLarge });
    request.then(function (d) {
      S.lists[key] = d || false;
      if (!d) S.asked[key] = false;
      if (key === 'beta' || key === 'alpha20') {
        var tKey = key === 'alpha20' ? 'alpha20Timer' : 'betaTimer';
        clearTimeout(S[tKey]);
        S[tKey] = setTimeout(function () {
          S.asked[key] = false;
          if (S.on && !document.hidden && S.pillar === 'technicals' && S.chosen.technicals === key) loadList(key);
        }, d && d.status === 'building' ? 4000 : 90000);
      }
      if (d && d.regime) paintRegime(d.regime);
      paintDoors();
      var p = pillar(S.pillar);
      if (p.lists.indexOf(key) >= 0) {
        var card = S.host && S.host.querySelector('.idk-strat[data-list="' + key + '"]');
        // The tile stays; what it says is filled in (a press on it still lands).
        if (card) card.innerHTML = stratInner(key);
        if (S.chosen[p.id] === key) {
          if (key === 'beta' || key === 'alpha20') S.host.querySelector('.idk-feature').innerHTML = featureHTML(key);
          paintPicks(); loadQuotes(key);
        }
        paintScan();
      }
    });
  }

  function loadPillar(id) {
    pillar(id).lists.forEach(function (k) { loadList(k); });
  }

  /* The day's price beside the picks on show: one request for them. */
  function loadQuotes(key) {
    if (key === 'transformation' || key === 'beta' || key === 'alpha20') return;
    var d = S.lists[key];
    if (!d || !d.rows || !d.rows.length) return;
    var now = Date.now();
    var want = (S.expanded[key] ? d.rows : d.rows.slice(0, 5)).map(function (r) { return String(r.symbol || '').toUpperCase(); })
      .filter(function (s) { return s && !(S.quoteAsked[s] && now - S.quoteAsked[s] < 60000); });
    if (!want.length) return;
    want.forEach(function (s) { S.quoteAsked[s] = now; });
    getJSON('/watchlist/quotes?symbols=' + encodeURIComponent(want.join(',')), 30000).then(function (q) {
      ((q && q.rows) || []).forEach(function (r) { if (r && r.symbol) S.quotes[String(r.symbol).toUpperCase()] = r; });
      updateSignals();
      if (S.chosen[S.pillar] === key) paintPicks();
    });
  }

  function loadAlerts() {
    if (S.alertsBusy) return Promise.resolve();
    S.alertsBusy = true;
    return Promise.all([getJSON('/intraday/status'), getJSON('/breakouts/status')]).then(function (res) {
      S.alertsBusy = false;
      S.alertsTried = true;
      var d = res[0], b = res[1];
      if (d) {
        var told = Date.parse(d.now || '');
        if (isFinite(told)) S.skew = told - Date.now();
        S.alerts = { d: d, b: b, at: Date.now() };
      }
      paintDoors();
      if (S.pillar === 'intraday') paintPanel(false);
    });
  }

  /* While Ideas is on screen: every 15 seconds with the Intraday door open
     during the session, every minute otherwise (the door's count), and not
     at all while the tab is hidden or another page is on screen. */
  function schedule() {
    clearTimeout(S.timer);
    S.timer = null;
    if (!S.on) return;
    var open = S.alerts && S.alerts.d && S.alerts.d.market_open;
    var L = logic();
    var ms = S.pillar === 'intraday' && open ? (L ? L.pollDelay(true, true) : 15000) : 60000;
    S.timer = setTimeout(tick, ms);
  }
  function tick() {
    if (!S.on) return;
    if (document.hidden) { schedule(); return; }
    if (S.pillar === 'technicals' && (S.chosen.technicals === 'beta' || S.chosen.technicals === 'alpha20')) loadList(S.chosen.technicals);
    if (!logic()) { schedule(); return; }
    loadAlerts().then(schedule);
  }

  /* ── Choosing ─────────────────────────────────────────────────────────── */

  // A sticky tab or strategy can be reached far below the selected example.
  // Reveal the new panel only if its start is already behind the navigation.
  function revealPanel() {
    var panel = $('idk-panel'), doors = $('idk-doors');
    var top = panel.getBoundingClientRect().top;
    if (top < doors.getBoundingClientRect().bottom || top < 0) {
      panel.scrollIntoView({ block: 'start', behavior: 'instant' });
    }
  }

  function choosePillar(id, focusTab) {
    if (IDS.indexOf(id) < 0) return;
    var changed = id !== S.pillar;
    S.pillar = id;
    if (changed) { S.peek = null; S.primaryOnly = S.timingOnly = false; }
    paintAll(changed);
    revealPanel();
    if (focusTab) { var t = $('idk-tab-' + id); if (t) t.focus(); }
    if (id === 'intraday') { if (!S.alerts || Date.now() - S.alerts.at > 15000) loadAlerts().then(schedule); else schedule(); }
    else { loadPillar(id); loadQuotes(S.chosen[id]); }
    writeAddress();
    announce();
    if (window.AltahaTrack && changed) window.AltahaTrack('ideas_pillar', { pillar: id });
  }

  function chooseList(key) {
    var p = pillar(S.pillar);
    if (p.lists.indexOf(key) < 0) return;
    S.chosen[p.id] = key;
    S.host.querySelector('.idk-feature').innerHTML = featureHTML(key);
    showOptions(false);
    S.primaryOnly = S.timingOnly = false;
    S.peek = null;
    S.host.querySelectorAll('.idk-strat').forEach(function (b) {
      var on = b.dataset.list === key;
      b.classList.toggle('on', on);
      b.setAttribute('aria-pressed', String(on));
    });
    paintPicks(true);
    revealPanel();
    paintScan();
    loadList(key);
    loadQuotes(key);
    writeAddress();
  }

  function chooseLane(lane) {
    if (LANES.indexOf(lane) < 0) return;
    var changed = lane !== S.lane;
    S.lane = lane;
    paintPanel(changed);
    writeAddress();
    announce();
  }

  /* Tells the rest of the page which door and list are open. */
  function announce() {
    try { window.dispatchEvent(new CustomEvent('altaha:pillar', { detail: { pillar: S.pillar, lane: S.lane } })); } catch (e) {}
  }

  /* ── Wiring ───────────────────────────────────────────────────────────── */

  function wire(host) {
    if (window.AltahaTiming) window.AltahaTiming.wire(host);
    function dismiss(e) {
      var market = host.querySelector('.idk-regime[open]');
      if (market && !market.contains(e.target)) market.open = false;
      if (e.target.closest && !e.target.closest('.idk-selector') && host.querySelector('#idk-switch[aria-expanded=true]')) {
        showOptions(false, false);
      }
    }
    document.addEventListener('click', dismiss);
    document.addEventListener('focusin', dismiss);
    host.addEventListener('click', function (e) {
      var t = e.target.closest ? e.target : null;
      if (!t) return;
      var aCheck = t.closest('[data-alpha20-check]');
      if (aCheck) { alpha20Check(aCheck); return; }
      if (t.closest('[data-alpha20-thrust]')) {
        S.alpha20Thrust = !S.alpha20Thrust;
        var aCard = host.querySelector('.idk-strat[data-list="alpha20"]');
        if (aCard) aCard.innerHTML = stratInner('alpha20');
        paintDoors();
        paintPicks();
        return;
      }
      var check = t.closest('[data-beta-check]');
      if (check) { betaCheck(check); return; }
      if (t.closest('[data-beta-decline]')) {
        S.betaDecline = !S.betaDecline;
        paintPicks();
        return;
      }
      if (t.closest('[data-include-large]')) {
        S.includeLarge = !S.includeLarge;
        try { localStorage.setItem('altaha_include_large', S.includeLarge ? '1' : '0'); } catch (err) {}
        S.peek = null;
        Object.keys(S.lists).forEach(function (k) {
          if (k !== 'beta' && k !== 'alpha20' && k !== 'transformation') { delete S.lists[k]; delete S.asked[k]; }
        });
        S.confluenceAsked = false;
        paintAll(false);
        loadConfluence(true);
        PILLARS.forEach(function (p) { if (p.lists.length) loadPillar(p.id); });
        return;
      }
      if (t.closest('[data-primary-only]')) {
        S.primaryOnly = !S.primaryOnly;
        S.peek = null;
        paintPicks();
        return;
      }
      if (t.closest('[data-timing-only]')) {
        S.timingOnly = !S.timingOnly;
        S.peek = null;
        paintPicks();
        return;
      }
      if (t.closest('#idk-switch')) {
        showOptions($('idk-switch').getAttribute('aria-expanded') !== 'true');
        return;
      }
      if (t.closest('[data-replay]')) {
        var illustration = t.closest('.idk-example').querySelector('svg');
        if (illustration.getAnimations) illustration.getAnimations({ subtree: true }).forEach(function (a) { a.currentTime = 0; a.play(); });
        return;
      }
      var bbtn = t.closest('[data-budget]');
      if (bbtn) {
        writeBudget(bbtn.dataset.budget);
        if (S.pillar === 'intraday') paintPanel(false);
        else paintPicks();
        return;
      }
      var door = t.closest('.idk-door');
      if (door) { choosePillar(door.dataset.pillar, false); return; }
      var strat = t.closest('.idk-strat');
      if (strat) { chooseList(strat.dataset.list); return; }
      var lane = t.closest('.idk-seg-b');
      if (lane) { chooseLane(lane.dataset.lane); return; }
      var own = t.closest('[data-own]');
      if (own) { ownerAction(own.dataset.own); return; }
      var retry = t.closest('[data-retry]');
      if (retry) {
        var k = retry.dataset.retry;
        if (k === 'alerts') { S.alertsTried = false; paintPanel(false); loadAlerts().then(schedule); }
        else { S.lists[k] = null; paintPicks(); loadList(k, true); }
        return;
      }
      var peek = t.closest('[data-peek]');
      if (peek) {
        var sym = String(peek.dataset.peek || '').toUpperCase();
        S.peek = S.peek === sym ? null : sym;
        paintPicks();
        return;
      }
      var see = t.closest('[data-see]');
      if (see) {
        var sk = see.dataset.see;
        S.expanded[sk] = !S.expanded[sk];
        paintPicks();
        loadQuotes(sk);
        var again = S.host.querySelector('[data-see="' + sk + '"]');
        if (again) again.focus();
        // Closing a long list should not leave the reader below where it ended.
        if (!S.expanded[sk]) { var top = $('idk-picks'); if (top && top.getBoundingClientRect().top < 0) top.scrollIntoView({ block: 'start' }); }
        return;
      }
      var row = t.closest('.idk-row, .idk-spot-card, .idk-watch-chip, .idk-peek-open');
      if (row && window.AltahaOpenStock && !e.metaKey && !e.ctrlKey && !e.shiftKey) {
        e.preventDefault();
        window.AltahaOpenStock(row.dataset.t, 'ideas-desk');
      }
    });

    host.addEventListener('change', function (e) {
      if (e.target && e.target.id === 'idk-budget') {
        writeBudget(e.target.value);
        if (S.pillar === 'intraday') paintPanel(false);
        else paintPicks();
      }
    });

    /* A tablist moves with the arrow keys, Home and End, and the tab it
       lands on opens (automatic activation: each panel is quick to draw). */
    host.addEventListener('keydown', function (e) {
      if (e.key === 'Escape' && e.target.closest('.idk-regime')) {
        e.target.closest('.idk-regime').open = false;
        return;
      }
      if (e.key === 'Escape' && e.target.closest('.idk-selector')) { showOptions(false); return; }
      var tab = e.target.closest && e.target.closest('[role="tab"]');
      if (!tab || !host.contains(tab)) return;
      var list = tab.closest('[role="tablist"]');
      var tabs = [].slice.call(list.querySelectorAll('[role="tab"]'));
      var i = tabs.indexOf(tab), n = tabs.length, next = -1;
      if (e.key === 'ArrowRight' || e.key === 'ArrowDown') next = (i + 1) % n;
      else if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') next = (i - 1 + n) % n;
      else if (e.key === 'Home') next = 0;
      else if (e.key === 'End') next = n - 1;
      if (next < 0) return;
      e.preventDefault();
      var to = tabs[next];
      if (to.dataset.pillar) choosePillar(to.dataset.pillar, true);
      else if (to.dataset.lane) { chooseLane(to.dataset.lane); var b = $('idk-lane-' + to.dataset.lane); if (b) b.focus(); }
    });
  }

  function sendWhatsAppDigest() {
    S.scan.note = 'Sending WhatsApp digest…';
    paintScan();
    ownerCall('/ideas/notify?force=true', 'POST').then(function (r) {
      var b = r.body || {};
      if (r.status === 401) S.scan.note = KEY_REFUSED;
      else if (b.whatsapp_sent) S.scan.note = 'WhatsApp digest sent via ' + (b.whatsapp_provider || 'WhatsApp') + '.';
      else if (b.telegram_sent) S.scan.note = 'Telegram digest sent (WhatsApp: ' + (b.whatsapp_detail || 'not configured') + ').';
      else S.scan.note = b.whatsapp_detail || b.reason || 'Could not send digest.';
      paintScan();
    });
  }

  function ownerAction(what) {
    if (what === 'scan') startScan('');
    else if (what === 'scan-force') startScan('force');
    else if (what === 'scan-anyway') startScan('anyway');
    else if (what === 'wa-digest') sendWhatsAppDigest();
    else if (what === 'live-start' || what === 'live-scan') ownerLive(what);
    else if (what === 'owner') {
      if (isOwner()) {
        if (window.confirm('Sign out of owner mode on this browser?')) { try { localStorage.removeItem(KEY_STORE); } catch (e) {} }
      } else {
        var k = window.prompt('Admin key (the ADMIN_KEY set on Render):') || '';
        if (k) { try { localStorage.setItem(KEY_STORE, k.trim()); } catch (e) {} }
      }
      S.ownerMsg = ''; S.scan.note = ''; S.scan.offer = '';
      paintAll(false);
    }
  }

  /* Ideas came on screen, or went off it. */
  function onNavigate(e) {
    var d = (e && e.detail) || {};
    var here = d.tab === 'ideahub';
    if (!here) { S.on = false; clearTimeout(S.timer); return; }
    var want = fromSub(d.sub) || parse(location.hash, location.search);
    var wasOn = S.on;
    S.on = true;
    if (!S.host) return;
    if (want && (want.pillar !== S.pillar || want.sub)) {
      apply(want);
      paintAll(wasOn);
      if (S.pillar !== 'intraday') { loadPillar(S.pillar); loadQuotes(S.chosen[S.pillar]); }
      announce();
    }
    if ((d.sub && want) || OLD_PICKS.test(location.hash)) writeAddress();
    if (!wasOn) tick();
  }

  function mount(host) {
    if (!host) return;
    if (S.host === host && host.querySelector('.idk')) return;
    S.host = host;
    S.budget = readBudget();
    try { S.includeLarge = localStorage.getItem('altaha_include_large') === '1'; } catch (err) {}
    var asked = parse(location.hash, location.search);
    apply(asked);
    S.on = host.style.display !== 'none';
    // An old address (#discover/live, #research/ideas/long) is shown as the one it opened.
    if (location.hash && (asked || OLD_PICKS.test(location.hash)) && location.hash !== addressFor()) writeAddress();
    host.innerHTML = shell();
    if (window.AltahaEarly && isOwner() && $('idk-early')) window.AltahaEarly.mount($('idk-early'), ownerJSON);
    wire(host);
    paintAll(false);
    S.on = host.style.display !== 'none';
    // The door opened first fills first; the others follow, so every door's
    // count is there by the time a reader looks across.
    loadConfluence();
    loadPillar(S.pillar);
    loadQuotes(S.chosen[S.pillar]);
    // Idle prefetch must not retry a failed active list under a reader’s cursor.
    var firstPillar = S.pillar;
    var later = function () { PILLARS.forEach(function (p) { if (p.id !== firstPillar && p.lists.length) loadPillar(p.id); }); };
    if ('requestIdleCallback' in window) window.requestIdleCallback(later, { timeout: 2500 }); else setTimeout(later, 1500);
    loadAlerts().then(schedule);
    announce();
    // A scan somebody already started: the owner sees its progress here.
    if (isOwner()) getJSON('/scan/status', 15000).then(function (st) {
      if (!st || st.status !== 'running' || S.scan.status === 'running') return;
      S.scan.status = 'running'; S.scan.done = st.done || 0; S.scan.total = st.total || 0;
      paintScan(); pollScan();
    });
  }

  window.addEventListener('altaha:navigate', onNavigate);
  window.addEventListener('altaha-auth', function () { if (S.host) { paintSpot(); if (S.pillar === 'intraday') paintPanel(false); } });
  document.addEventListener('visibilitychange', function () { if (S.on && !document.hidden) tick(); });

  window.AltahaIdeasDesk = {
    mount: mount, parse: parse, PILLARS: PILLARS, STRATS: STRATS,
    state: function () { return { pillar: S.pillar, lane: S.lane, chosen: { fundamentals: S.chosen.fundamentals, technicals: S.chosen.technicals } }; },
    open: function (id, sub) { apply({ pillar: id, sub: sub || null }); if (S.host) choosePillar(S.pillar, false); }
  };
})();
