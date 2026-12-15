/* Altaha — Wealth desk, the second file.

   WHAT IS HERE
   Everything the desk does beyond keeping the book (wealth.js keeps the book):

   · INSIGHTS (#insights), one page: the book's money by sector beside how
     much of the market's news is about each sector, stock ideas from the
     Altaha Score, and client by client the losses to book before 31 March.
   · COMMISSION on booked profit, and a congratulation for every profit
     booked, sent on WhatsApp.
   · A CLIENT'S GOAL, the tiles under the overview's hero, what is coming
     up, and the heat map.
   · SHARE: let another email into the desk as a viewer or a partner; MOVE the
     whole desk to another email (it is offered, and moves when they accept);
     BACKUP the desk to one file and restore it anywhere.
   · SEARCH (Ctrl or ⌘ + K): clients, stocks and actions from one box.
   · A portfolio update for a client, composed for WhatsApp.

   WHERE THE ARITHMETIC LIVES
   On the server, as ever (backend/wealth_insights.py). The one thing worked
   out here is the X-ray: the same holdings the book already carries, added
   up by stock instead of by client.

   HOW IT IS WIRED
   wealth.js calls window.AltahaWealthPlus(kit) once and uses what it returns.
   Clicks arrive through wealth.js's own [data-act] handler (act, below). */

(function () {
  'use strict';

  window.AltahaWealthPlus = function (K) {
    var S = K.S, $ = K.$, esc = K.esc, finite = K.finite, num = K.num, inr = K.inr, px = K.px, signed = K.signed,
      short = K.short, pct = K.pct, qty = K.qty, tone = K.tone, day = K.day, dshort = K.dshort, MON = K.MON,
      initials = K.initials, logo = K.logo, plural = K.plural, toast = K.toast, ic = K.ic, api = K.api, go = K.go,
      pv = K.pv, kpi = K.kpi, field = K.field, opt = K.opt, modal = K.modal, closeModal = K.closeModal;


    function ins() { return (S.book && S.book.insights) || null; }
    function access() { return (S.book && S.book.access) || { role: 'owner', owner: true, can_write: true }; }
    function readOnly() { return S.view === 'mine' || S.mode === 'portal'; }
    function live() { return K.clients().filter(function (c) { return c.status !== 'closed'; }); }
    function modKey() { return /Mac|iPhone|iPad/.test(navigator.platform || '') ? '⌘' : 'Ctrl '; }
    function av(c, cls) { return '<span class="wd-av ' + (cls || 'sm') + ' c-' + esc(c.color) + '">' + esc(initials(c.name)) + '</span>'; }
    function grade(score) { return !finite(score) ? '' : score >= 65 ? 'g' : score >= 50 ? 'f' : 'p'; }

    /* ── Banners: a desk on offer, and whose desk this is ───────────────── */

    function banners() {
      if (S.mode === 'demo' || S.mode === 'landing') return '';
      var info = S.info || {}, out = '';
      (info.incoming || []).forEach(function (t) {
        var c = t.counts || {}, d = t.desk || {};
        out += '<div class="wd-offer wd-rise" role="region" aria-label="A desk offered to you"><span class="wd-offer-ic">' + ic('swap') + '</span>' +
          '<div class="wd-offer-t"><b>' + esc(d.display_name || t.from_email) + ' wants to move their wealth desk to this account</b>' +
          '<p><span class="pv">' + esc(t.from_email) + '</span>' + (d.firm ? ' · ' + esc(d.firm) : '') + ' · ' + plural(num(c.clients), 'client') + ', ' +
            plural(num(c.entries), 'ledger entry', 'ledger entries') + ', ' + plural(num(c.calls), 'call') + ' and ' + plural(num(c.settlements), 'settlement') + '. ' +
            (info.desk ? 'You already run a desk here, so these clients would be added to it. Nothing on either desk is removed.'
                       : 'Everything arrives exactly as it is, and becomes yours.') +
            ' Who can open it afterwards is yours to decide.' +
            (t.note ? ' <em>“' + esc(t.note) + '”</em>' : '') + '</p></div>' +
          '<div class="wd-offer-a"><button type="button" class="wd-btn gold" data-act="offer-accept" data-tid="' + t.id + '">' + ic('check') + 'Accept and move it here</button>' +
          '<button type="button" class="wd-btn ghost" data-act="offer-decline" data-tid="' + t.id + '">Decline</button></div></div>';
      });
      var acc = S.book && S.book.access;
      if (acc && acc.owner === false && S.mode === 'desk') {
        out += '<div class="wd-demo wd-member"><span>' + ic(acc.can_write ? 'users' : 'eye') + ' <b>' + esc((S.book.desk || {}).display_name || 'This desk') + '</b> shares this desk with you. ' +
          (acc.can_write ? 'You are a partner: you can work it as they do, but not share, move or close it.' : 'You can look at everything and change nothing.') + '</span>' +
          (info.desk ? '<button type="button" class="wd-btn" data-act="desk-mine">Back to my desk</button>' : '') + '</div>';
      }
      return out;
    }

    function deskPicker() {
      var info = S.info || {}, desks = info.desks || [];
      if (S.mode !== 'desk' || !desks.length || (!info.desk && desks.length < 2)) return '';
      return '<label class="wd-deskpick" title="Switch desk"><span class="wd-sr">Desk</span>' + ic('swap') + '<select id="wd-desk-pick">' +
        (info.desk ? '<option value="mine"' + (!S.desk ? ' selected' : '') + '>My desk</option>' : '') +
        desks.map(function (d) {
          return '<option value="' + d.owner_id + '"' + (String(S.desk) === String(d.owner_id) ? ' selected' : '') + '>' + esc(d.display_name) + ' (' + esc(d.role_label.toLowerCase()) + ')</option>';
        }).join('') + '</select></label>';
    }

    /* ── Small pieces used in several places ────────────────────────────── */

    function ring(score, cls, label) {
      var s = Math.max(0, Math.min(100, num(score)));
      return '<span class="wd-ring ' + grade(score) + (cls ? ' ' + cls : '') + '" role="img" aria-label="' + esc(label || ('Health ' + Math.round(s) + ' out of 100')) + '">' +
        '<svg viewBox="0 0 120 120" aria-hidden="true"><circle class="bg" cx="60" cy="60" r="52"/>' +
        '<circle class="fg" cx="60" cy="60" r="52" pathLength="100" style="--len:' + s.toFixed(1) + '"/></svg>' +
        '<span><b>' + Math.round(s) + '</b>' + (cls === 'sm' ? '' : '<small>of 100</small>') + '</span></span>';
    }

    function healthBadge() { return ''; }
    function healthChip() { return ''; }

    function goalLine(c) {
      var g = c.goal_view;
      if (!g || c.status === 'closed') return '';
      var p = Math.max(0, Math.min(100, num(g.progress_pct)));
      return '<span class="wd-gl" title="' + esc(g.name + ': ' + inr(g.amount, 0) + ' by ' + day(g.by)) + '"><span class="t">' + ic('flag') + esc(g.name) + '</span>' +
        '<span class="b"><i style="width:' + p.toFixed(1) + '%"></i></span><span class="n">' + Math.round(num(g.progress_pct)) + '%</span></span>';
    }

    var GOAL_WORD = { reached: 'Reached', on_track: 'On track', behind: 'Behind', due: 'Date passed' };

    function goalBar(c) {
      var g = c.goal_view, ro = readOnly();
      if (!g) return '';
      var p = Math.max(0, Math.min(100, num(g.progress_pct)));
      return '<div class="wd-goal ' + esc(g.status) + '"><div class="wd-goal-h"><span>' + ic('flag') + '<b>' + esc(g.name) + '</b> · ' + pv(esc(short(g.amount))) + ' by ' + esc(day(g.by)) + '</span>' +
        '<span class="wd-chip ' + (g.status === 'behind' || g.status === 'due' ? 'warn' : 'ok') + '">' + esc(GOAL_WORD[g.status] || '') + '</span>' +
        (ro ? '' : '<button type="button" class="wd-link" data-act="goal" data-id="' + c.id + '">Change</button>') + '</div>' +
        '<div class="wd-goal-b" role="img" aria-label="' + Math.round(p) + '% of the goal"><i style="width:' + p.toFixed(1) + '%"></i></div>' +
        '<p><b>' + Math.round(num(g.progress_pct)) + '%</b> of the way. ' + pv(esc(g.line || '')) + '</p></div>';
    }

    function goalFields(c) {
      var g = (c && c.goal) || {};
      return '<fieldset class="wd-fieldset full"><legend>Goal · optional</legend><div class="wd-form">' +
        field('What it is for', '<input name="goal_name" maxlength="40" value="' + esc(g.name || '') + '" placeholder="Retirement, a house, education">') +
        field('Target amount', '<input name="goal_amount" inputmode="decimal" value="' + esc(g.amount || '') + '" placeholder="50,00,000">', 'In rupees. Leave blank for no goal.') +
        field('By', '<input name="goal_by" type="date" value="' + esc(g.by || '') + '">') + '</div></fieldset>';
    }

    function readGoal(fd) {
      var amt = String(fd.get('goal_amount') || '').replace(/[,₹\s]/g, '');
      if (!amt) return null;
      return { name: fd.get('goal_name'), amount: amt, by: fd.get('goal_by') };
    }

    function goalModal(c) {
      var g = c.goal || {};
      modal({
        title: (c.goal ? 'Change ' : 'Set a goal for ') + esc(c.name) + (c.goal ? '’s goal' : ''), color: c.color, submit: 'Save goal',
        sub: 'A target and a date. The desk then shows how far along they are and what it takes from here.',
        extra: c.goal ? '<button type="button" class="wd-btn ghost danger" data-act="goal-clear" data-id="' + c.id + '">Remove the goal</button>' : '',
        body: '<div class="wd-form">' +
          field('What it is for', '<input name="goal_name" maxlength="40" value="' + esc(g.name || '') + '" placeholder="Retirement, a house, education">') +
          field('Target amount', '<input name="goal_amount" inputmode="decimal" required value="' + esc(g.amount || '') + '" placeholder="50,00,000">', 'In rupees. Today the portfolio is worth ' + inr(c.value, 0) + '.') +
          field('By', '<input name="goal_by" type="date" required min="' + K.today() + '" value="' + esc(g.by || '') + '">') + '</div>',
        onSubmit: function (fd) {
          var goal = readGoal(fd);
          if (!goal) throw new Error('Target amount: give a number above zero.');
          return api('/wealth/clients/' + c.id, { method: 'PUT', body: { goal: goal } }).then(function () { return 'Goal saved.'; });
        }
      });
    }

    /* ── The overview: brief, what is coming up, the heat map ───────────── */

    var CAL_ICON = { fee: 'bill', fy: 'cal' };

    function glanceTile(go, cls, label, big, sub, art) {
      return '<button type="button" class="wd-gt ' + cls + ' wd-rise" data-go="' + go + '">' + (art || '') +
        '<span class="k">' + label + '</span><b class="pv">' + big + '</b><span class="s">' + sub + '</span></button>';
    }

    function lossToBook() { return live().reduce(function (s, c) { return s + num(c.tax && c.tax.harvest_total); }, 0); }
    function harvestClients() { return live().filter(function (c) { return num(c.tax && c.tax.harvest_total) >= 100; }).length; }

    function briefRow() {
      var i = ins();
      if (!i || !S.book || !live().length) return '';
      var t = S.book.totals, bk = i.booked || {}, mv = i.movers || {};
      var chips = (mv.up || []).slice(0, 2).map(function (x) { return '<i class="u">' + esc(x.symbol) + ' ' + esc(pct(x.pct, 1)) + '</i>'; })
        .concat((mv.down || []).slice(0, 2).map(function (x) { return '<i class="d">' + esc(x.symbol) + ' ' + esc(pct(x.pct, 1)) + '</i>'; })).join('');
      var toBill = num(t.accrued), paid = num(t.collected_fy), due = num(t.due), all = Math.max(1, toBill + paid + due);
      var tiles = glanceTile('insights/xray', tone(t.day_change) === 'dn' ? 'dn' : tone(t.day_change) === 'up' ? 'up' : '', 'Today',
          esc(signed(t.day_change, 0)), '<span class="wd-gchips">' + (chips || esc(pct(t.day_pct))) + '</span>') +
        glanceTile('fees', 'win', 'Profit booked · ' + esc(t.fy_label || ''), esc(short(bk.profit)),
          plural(num(bk.wins), 'win') + (num(bk.losses) ? ' · ' + plural(num(bk.losses), 'loss', 'losses') : '') + ' this year') +
        glanceTile('fees', 'gold', 'Commission to bill', esc(short(toBill)),
          '<span class="wd-pipe" aria-hidden="true"><i class="a" style="width:' + (100 * paid / all).toFixed(1) + '%"></i><i class="b" style="width:' + (100 * due / all).toFixed(1) + '%"></i><i class="c" style="width:' + (100 * toBill / all).toFixed(1) + '%"></i></span>' +
          esc(short(paid)) + ' received this year') +
        glanceTile('insights', 'gold2', 'Losses to book · 31 Mar', esc(short(lossToBook())), plural(harvestClients(), 'client') + ' could save tax');
      var cal = (i.calendar || []).filter(function (e) { return e.kind === 'fee' || e.kind === 'fy'; }).slice(0, 3).map(function (e) {
        var p = String(e.date).split('-');
        return '<li><button type="button" class="wd-cal" data-go="' + (e.client_id ? 'client/' + e.client_id + '/fees' : 'insights') + '">' +
          '<span class="d"><b>' + (+p[2]) + '</b><small>' + MON[+p[1] - 1] + '</small></span>' +
          '<span class="t"><span class="pv">' + esc(e.kind === 'fee' ? e.name + ': period ends' : 'Financial year ends') + '</span>' +
          '<small>' + ic(CAL_ICON[e.kind] || 'cal') + (e.days === 0 ? 'Today' : e.days === 1 ? 'Tomorrow' : 'In ' + e.days + ' days') + '</small></span></button></li>';
      }).join('');
      return '<div class="wd-glance">' + tiles + '</div>' +
        (cal ? '<div class="wd-panel wd-next"><h3><span>' + ic('cal') + 'Fee and year-end dates</span></h3><ul class="wd-cals">' + cal + '</ul></div>' : '');
    }

    /* Every stock on the desk, added up across clients. */
    function xrows() {
      var by = Object.create(null), aum = num(S.book && S.book.totals && S.book.totals.aum);
      live().forEach(function (c) {
        (c.holdings || []).forEach(function (h) {
          var r = by[h.symbol] || (by[h.symbol] = { symbol: h.symbol, name: h.name, sector: h.sector, score: h.score, ltp: h.ltp, spark: h.spark, priced: h.priced, source: h.price_source, navDate: h.nav_date,
            change_pct: h.change_pct, qty: 0, cost: 0, value: 0, pnl: 0, day: 0, holders: [] });
          r.qty += num(h.qty); r.cost += num(h.cost); r.value += num(h.value); r.pnl += num(h.pnl); r.day += num(h.day_change);
          r.holders.push({ id: c.id, name: c.name, color: c.color, qty: h.qty, avg: h.avg, value: h.value, weight: h.weight, pnl: h.pnl, pnl_pct: h.pnl_pct });
        });
      });
      return Object.keys(by).map(function (k) {
        var r = by[k];
        r.avg = r.qty ? r.cost / r.qty : null;
        r.pnl_pct = r.cost ? 100 * r.pnl / r.cost : null;
        r.weight = aum > 0 ? 100 * r.value / aum : null;
        r.holders.sort(function (a, b) { return num(b.value) - num(a.value); });
        return r;
      }).sort(function (a, b) { return b.value - a.value; });
    }

    /* A squarified treemap: each stock a tile as large as its share of the
       book, laid out so the tiles stay close to square. */
    function squarify(items, W, H) {
      var total = items.reduce(function (s, x) { return s + x.v; }, 0), out = [];
      if (total <= 0) return out;
      var rest = items.map(function (x) { return { it: x, a: x.v / total * W * H }; });
      var x = 0, y = 0, w = W, h = H, row = [];
      function sum(r) { return r.reduce(function (s, q) { return s + q.a; }, 0); }
      function worst(r, side) {
        var s = sum(r), mx = 0, mn = Infinity;
        r.forEach(function (q) { mx = Math.max(mx, q.a); mn = Math.min(mn, q.a); });
        return Math.max(side * side * mx / (s * s), s * s / (side * side * mn));
      }
      function flush() {
        var s = sum(row), pos;
        if (w >= h) {
          var rw = s / h; pos = y;
          row.forEach(function (q) { var rh = q.a / rw; out.push({ it: q.it, x: x, y: pos, w: rw, h: rh }); pos += rh; });
          x += rw; w -= rw;
        } else {
          var rh2 = s / w; pos = x;
          row.forEach(function (q) { var rw2 = q.a / rh2; out.push({ it: q.it, x: pos, y: y, w: rw2, h: rh2 }); pos += rw2; });
          y += rh2; h -= rh2;
        }
        row = [];
      }
      while (rest.length) {
        var side = Math.min(w, h), next = rest[0];
        if (!row.length || worst(row.concat([next]), side) <= worst(row, side)) { row.push(next); rest.shift(); }
        else flush();
      }
      if (row.length) flush();
      return out;
    }

    function heatHTML() {
      var rows = xrows().filter(function (r) { return r.value > 0; }).slice(0, 40);
      if (!rows.length) return '<p class="wd-muted" style="margin:0">Nothing held yet.</p>';
      var W = 100, H = 42, since = S.heat === 'since';
      var tiles = squarify(rows.map(function (r) { return { v: r.value, r: r }; }), W, H);
      return '<div class="wd-heat" role="group" aria-label="Every stock on the desk, sized by value">' + tiles.map(function (t) {
        var r = t.it.r, m = since ? r.pnl_pct : r.change_pct;
        var k = finite(m) ? Math.min(46, 10 + Math.abs(m) / (since ? 30 : 3) * 36) : 0;
        var big = t.w >= 9 && t.h >= 9, mid = t.w >= 5.5 && t.h >= 6;
        return '<button type="button" class="wd-tile ' + (finite(m) ? (m > 0.004 ? 'u' : m < -0.004 ? 'd' : '') : '') + '" data-act="xray" data-sym="' + esc(r.symbol) + '" ' +
          'style="left:' + (t.x / W * 100).toFixed(3) + '%;top:' + (t.y / H * 100).toFixed(3) + '%;width:' + (t.w / W * 100).toFixed(3) + '%;height:' + (t.h / H * 100).toFixed(3) + '%;--k:' + k.toFixed(0) + '%" ' +
          'aria-label="' + esc(r.symbol + ', ' + (since ? 'since bought ' + pct(r.pnl_pct, 1) : 'today ' + pct(r.change_pct)) + ', ' + plural(r.holders.length, 'client')) + '" ' +
          'title="' + esc(r.symbol + ' · ' + short(r.value) + ' · ' + (finite(r.weight) ? r.weight.toFixed(1) + '% of the book' : '') + ' · ' + plural(r.holders.length, 'client') + ' · today ' + pct(r.change_pct) + ' · since bought ' + pct(r.pnl_pct, 1)) + '">' +
          (mid ? '<b>' + esc(r.symbol) + '</b>' : '') + (big ? '<small>' + esc(pct(m, since ? 1 : 2)) + '</small><i class="pv">' + esc(short(r.value)) + '</i>' : '') + '</button>';
      }).join('') + '</div>';
    }

    function heatPanel() {
      if (!S.book || !live().some(function (c) { return (c.holdings || []).length; })) return '';
      return '<div class="wd-panel wd-rise" style="--i:3;margin-top:16px"><h3><span>' + ic('grid') + 'Every stock you hold</span>' +
        '<span class="wd-seg" role="group" aria-label="Colour by">' +
        [['today', 'Today'], ['since', 'Since bought']].map(function (o) {
          return '<button type="button" data-act="heat" data-v="' + o[0] + '" class="' + (S.heat === o[0] ? 'on' : '') + '" aria-pressed="' + (S.heat === o[0]) + '">' + o[1] + '</button>';
        }).join('') + '</span></h3><div id="wd-heat">' + heatHTML() + '</div></div>';
    }

    /* ── Insights ────────────────────────────────────────────────────────── */

    function stat(label, value, sub, cls) {
      return '<div class="wd-stat"><small>' + esc(label) + '</small><b class="' + (cls || '') + '">' + value + '</b><span>' + sub + '</span></div>';
    }

    /* Who holds one stock, from a tile of the heat map or from search. */
    function xrayModal(sym) {
      var r = xrows().filter(function (x) { return x.symbol === sym; })[0];
      if (!r) return;
      var rows = r.holders.map(function (h) {
        return '<tr><td><button type="button" class="wd-link wd-plain" data-go="client/' + h.id + '"><span class="wd-symrow">' + av(h) + '<b class="pv">' + esc(h.name) + '</b></span></button></td>' +
          '<td>' + esc(qty(h.qty)) + '</td><td>' + esc(px(h.avg)) + '</td><td class="pv">' + esc(inr(h.value, 0)) + '</td>' +
          '<td class="' + tone(h.pnl) + '">' + esc(pct(h.pnl_pct, 1)) + '</td></tr>';
      }).join('');
      modal({
        title: esc(sym), wide: true, cancel: 'Done', noFocus: true, sub: esc((r.name || '') + (r.sector ? ' · ' + r.sector : '')),
        extra: (access().can_write ? '<button type="button" class="wd-btn" data-act="idea-call" data-sym="' + esc(sym) + '">' + ic('call') + 'New call</button>' : '') +
          '<a class="wd-btn ghost" href="stock.html?ticker=' + encodeURIComponent(sym) + '">' + ic('trade') + 'Stock page</a>',
        body: '<div class="wd-stats three">' + stat('On the desk', pv(esc(short(r.value))), finite(r.weight) ? r.weight.toFixed(1) + '% of the book' : '') +
          stat('Held by', plural(r.holders.length, 'client'), '') +
          stat('Since bought', esc(pct(r.pnl_pct, 1)), pv(esc(signed(r.pnl, 0))), tone(r.pnl) === 'dn' ? 'dn' : tone(r.pnl) === 'up' ? 'up' : '') + '</div>' +
          '<div class="wd-table-wrap" style="margin-top:14px"><table class="wd-table"><thead><tr><th scope="col">Client</th><th scope="col">Shares</th><th scope="col">Avg cost</th>' +
          '<th scope="col">Value</th><th scope="col">P&amp;L</th></tr></thead><tbody>' + rows + '</tbody></table></div>'
      });
    }

    /* ── Insights: sectors, ideas, losses to book ───────────────────────── */

    var PU = { data: null, at: 0, busy: false, err: '' };

    function loadPulse(force) {
      if (PU.busy || (!force && PU.data && Date.now() - PU.at < 120000)) return;
      PU.busy = true;
      api(S.mode === 'demo' ? '/wealth/demo/pulse' : '/wealth/pulse').then(function (d) { PU.data = d; PU.at = Date.now(); PU.err = ''; })
        .catch(function (e) { PU.err = e.message || 'Insights could not be loaded.'; })
        .then(function () {
          PU.busy = false;
          var box = $('wd-pulse');
          if (box) { box.innerHTML = pulseBody(); K.countUps && K.countUps(box); }
        });
    }

    function insightsView() {
      return '<div id="wd-pulse">' + pulseBody() + '</div>';
    }

    function pulseBody() {
      var d = PU.data;
      if (!d) {
        return PU.err ? '<div class="wd-empty"><h3>Insights did not load</h3><p>' + esc(PU.err) + '</p><button type="button" class="wd-btn" data-act="pulse-retry">Try again</button></div>'
          : '<div class="wd-skel"><i style="height:280px"></i><i style="height:220px"></i></div>';
      }
      return sectorPanel(d) + ideasPanel(d) + harvestPanel(d);
    }

    /* Your money on the left, the market's attention on the right, one row a
       sector. Open a row for what is being said. */
    function sectorPanel(d) {
      var rows = (d.sectors || []).filter(function (r) { return r.weight > 0.05 || r.news > 0; }).slice(0, 12);
      if (!rows.length) return '';
      var maxW = Math.max.apply(null, rows.map(function (r) { return num(r.weight); }).concat([1]));
      var maxN = Math.max.apply(null, rows.map(function (r) { return num(r.news); }).concat([1]));
      var TAG = { in_news_light: ['Hot, and you hold little', 'hot'], in_news: ['In the news', 'news'], heavy_quiet: ['Heavy, and quiet', 'quiet'] };
      var list = rows.map(function (r, n) {
        var t = TAG[r.tag];
        var heads = (r.headlines || []).map(function (h) {
          var safeH = h.url && /^https?:\/\//i.test(String(h.url)) ? h.url : '';
          return '<li>' + logo(h.symbol, 'sm') + '<span><b>' + esc(h.symbol) + '</b>' + (h.held ? ' <i class="wd-held">you hold it</i>' : '') +
            '<a href="' + esc(safeH || ('stock.html?ticker=' + encodeURIComponent(h.symbol))) + '" target="_blank" rel="noopener noreferrer">' + esc(h.text) + '</a>' +
            '<small>' + esc(h.kind) + (h.at ? ' · ' + esc(dshort(h.at)) : '') + '</small></span></li>';
        }).join('');
        return '<details class="wd-sx wd-rise' + (t ? ' ' + t[1] : '') + '" style="--i:' + n + '"' + (heads ? '' : ' data-empty') + '>' +
          '<summary><span class="l"><b class="pv">' + (r.weight ? num(r.weight).toFixed(1) + '%' : 'none') + '</b>' + (r.weight ? '<i style="width:' + (100 * num(r.weight) / maxW).toFixed(1) + '%"></i>' : '') + '</span>' +
          '<span class="m"><b>' + esc(r.sector) + '</b>' + (t ? '<em>' + t[0] + '</em>' : '') + '</span>' +
          '<span class="r">' + (r.news ? '<i style="width:' + (100 * num(r.news) / maxN).toFixed(1) + '%"></i><b>' + r.news + '</b>' : '<b class="q">quiet</b>') +
            (finite(r.month_pct) ? '<small class="' + tone(r.month_pct) + '">' + esc(pct(r.month_pct, 1)) + '</small>' : '') + '</span></summary>' +
          (heads ? '<ul class="wd-heads">' + heads + '</ul>' : '') + '</details>';
      }).join('');
      var hot = rows.filter(function (r) { return r.tag === 'in_news_light'; });
      return '<div class="wd-panel wd-sxp wd-rise"><h3><span>' + ic('grid') + 'Your money and the market’s attention</span><small>this week, every listed company</small></h3>' +
        (hot.length ? '<p class="wd-sxhot">' + ic('spark') + '<span><b>' + hot.map(function (r) { return esc(r.sector); }).join(', ') + '</b> ' + (hot.length === 1 ? 'is' : 'are') +
          ' in the news and you hold little of ' + (hot.length === 1 ? 'it' : 'them') + '.</span></p>' : '') +
        '<div class="wd-sxhead"><span>Your money</span><span>Sector</span><span>News' + (d.momentum ? ' · month' : '') + '</span></div>' + list + '</div>';
    }

    function ideasPanel(d) {
      var ideas = (d.ideas && d.ideas.buy) || [], review = (d.ideas && d.ideas.review) || [];
      if (!ideas.length && !review.length) return '';
      var can = access().can_write;
      var cards = ideas.map(function (x, n) {
        return '<article class="wd-idea wd-rise" style="--i:' + n + '">' +
          '<div class="h">' + logo(x.symbol) + '<div class="n"><a href="stock.html?ticker=' + encodeURIComponent(x.symbol) + '"><b>' + esc(x.symbol) + '</b></a><small>' + esc(x.name) + '</small></div>' +
            ring(x.score, 'sm', 'Altaha Score ' + Math.round(num(x.score))) + '</div>' +
          '<span class="wd-chip">' + esc(x.sector) + '</span>' +
          (x.why && x.why.length ? '<ul class="why">' + x.why.map(function (w) { return '<li>' + esc(w) + '</li>'; }).join('') + '</ul>' : '') +
          '<div class="a">' + (finite(x.price) ? '<span class="p">' + esc(px(x.price)) + (finite(x.change_pct) ? ' <small class="' + tone(x.change_pct) + '">' + esc(pct(x.change_pct)) + '</small>' : '') + '</span>' : '<span></span>') +
            (can ? '<button type="button" class="wd-btn sm" data-act="idea-call" data-sym="' + esc(x.symbol) + '">' + ic('call') + 'Make a call</button>' : '') + '</div></article>';
      }).join('');
      var rev = review.length ? '<div class="wd-review"><b>' + ic('alert') + 'Worth a second look</b>' + review.map(function (x) {
        return '<button type="button" class="wd-chip warn" data-act="xray" data-sym="' + esc(x.symbol) + '">' + esc(x.symbol) + ' · score ' + Math.round(num(x.score)) + '</button>';
      }).join('') + '</div>' : '';
      return '<div class="wd-sec"><div><h2>Stock ideas</h2><p>The best Altaha Scores you don’t hold, leaning to sectors in the news.</p></div></div>' +
        (cards ? '<div class="wd-ideas">' + cards + '</div>' : '') + rev;
    }

    function harvestPanel(d) {
      var h = d.harvest || {}, rows = h.clients || [];
      var head = '<div class="wd-sec"><div><h2>Book losses before 31 March</h2><p>Sell what is below cost to cut this year’s tax. Buy it back if you still like it.</p></div>' +
        '<div class="wd-count"><b data-count="' + num(h.days_left) + '" data-fmt="int">' + num(h.days_left) + '</b><small>days left</small></div></div>';
      if (!rows.length) return head + '<div class="wd-allclear">' + ic('check') + '<span><b>Nothing to book.</b> No client holds anything below what they paid.</span></div>';
      return head + '<div class="wd-harvest">' + rows.map(function (r, n) {
        return '<article class="wd-hv c-' + esc(r.color) + ' wd-rise" style="--i:' + n + '">' +
          '<div class="h">' + av(r) + '<b class="pv">' + esc(r.name) + '</b>' +
            (num(r.saving) > 0.5 ? '<span class="wd-chip ok">saves ~' + esc(short(r.saving)) + '</span>' : '<span class="wd-chip">carry forward</span>') + '</div>' +
          '<p class="big pv">' + esc(inr(r.loss, 0)) + '<small>of losses to book</small></p>' +
          '<div class="st">' + r.stocks.map(function (x) { return '<span class="wd-chip dark">' + esc(x.symbol) + ' <b class="pv">' + esc(short(-x.loss)) + '</b></span>'; }).join('') + '</div>' +
          '<div class="a"><button type="button" class="wd-btn sm wa" data-act="harvest-tell" data-id="' + r.id + '">' + ic('wa') + 'Tell client</button>' +
            '<button type="button" class="wd-link" data-go="client/' + r.id + '">Open ›</button></div></article>';
      }).join('') + '</div>' + '<p class="wd-note">' + esc(d.note || '') + '</p>';
    }

    function harvestText(r, d) {
      var desk = (S.book && S.book.desk) || {}, L = [], first = K.firstName(r.name), h = d.harvest || {};
      L.push('Hi' + (first ? ' ' + first : '') + ',', '');
      L.push('Before the financial year ends on 31 March, we can book a loss on:');
      r.stocks.forEach(function (x) { L.push('• ' + x.symbol + ': ' + inr(x.loss, 0) + ' below cost'); });
      L.push('');
      if (num(r.saving) > 0.5) L.push('That would cut your tax this year by about ' + inr(r.saving, 0) + '.');
      else L.push('Losses booked now can be set off against gains for the next eight years.');
      L.push('We can buy back the shares straight after if we still like them.', '', 'Shall I go ahead? ' + num(h.days_left) + ' days left.');
      var sign = [desk.display_name, desk.firm].filter(Boolean).join(', ');
      if (sign) L.push('', sign);
      return L.join('\n');
    }

    function harvestTell(id) {
      var d = PU.data, r = d && (d.harvest.clients || []).filter(function (x) { return String(x.id) === String(id); })[0];
      if (!r) return;
      var c = K.clientById(r.id), numb = K.waNumber(c ? c.phone : r.phone), text = harvestText(r, d);
      modal({
        title: 'Tell ' + esc(r.name), color: r.color, cancel: 'Done', noFocus: true,
        body: '<label class="wd-f"><span>Message <em>edit anything before you send it</em></span><textarea rows="11" data-wa-text>' + esc(text) + '</textarea></label>' +
          '<div class="wd-wa-go"><a class="wd-btn wa" data-hv-link href="' + esc(K.waLink(numb, text)) + '" target="_blank" rel="noopener noreferrer">' + ic('wa') + (numb ? 'Send on WhatsApp' : 'Open WhatsApp') + '</a>' +
          '<button type="button" class="wd-btn ghost" data-act="wa-copy">' + ic('copy') + '<span>Copy message</span></button></div>',
        wire: function (form) {
          var ta = form.querySelector('[data-wa-text]'), link = form.querySelector('[data-hv-link]');
          ta.addEventListener('input', function () { link.href = K.waLink(numb, ta.value); });
        }
      });
    }

    /* ── Clients as a table ─────────────────────────────────────────────── */

    function layoutToggle() {
      return '<div class="wd-layout" role="group" aria-label="Show clients as">' +
        [['cards', 'grid', 'Cards'], ['table', 'rows', 'Table']].map(function (o) {
          return '<button type="button" class="wd-ic' + (S.layout === o[0] ? ' on' : '') + '" data-act="layout" data-v="' + o[0] + '" aria-pressed="' + (S.layout === o[0]) + '" title="' + o[2] + '" aria-label="' + o[2] + '">' + ic(o[1]) + '</button>';
        }).join('') + '</div>';
    }

    function clientTable(list) {
      return '<div class="wd-table-wrap"><table class="wd-table"><thead><tr><th scope="col">Client</th><th scope="col">Value</th><th scope="col">Return</th><th scope="col">XIRR</th>' +
        '<th scope="col">Today</th><th scope="col">Goal</th><th scope="col">Fee accrued</th></tr></thead><tbody>' + list.map(function (c) {
          var f = c.fee || {}, g = c.goal_view;
          return '<tr class="wd-rowgo" data-go="client/' + c.id + '" tabindex="0" role="link"><td><span class="wd-symrow">' + av(c) + '<span style="min-width:0"><b class="pv">' + esc(c.name) + '</b>' +
            '<small>' + esc(c.code) + (c.status !== 'active' ? ' · ' + esc(c.status) : '') + '</small></span></span></td>' +
            '<td class="pv">' + esc(inr(c.value, 0)) + '</td>' +
            '<td class="' + tone(c.profit) + '">' + esc(pct(c.profit_pct, 1)) + '<small class="pv">' + esc(signed(c.profit, 0)) + '</small></td>' +
            '<td>' + (c.xirr == null ? '—' : esc(pct(c.xirr, 1))) + '</td>' +
            '<td class="' + tone(c.day_change) + '">' + esc(pct(c.day_pct)) + '</td>' +
            '<td>' + (g ? Math.round(num(g.progress_pct)) + '%<small>' + esc(g.name) + '</small>' : '<span class="wd-muted">—</span>') + '</td>' +
            '<td class="pv"><b>' + esc(inr(f.total, 0)) + '</b></td></tr>';
        }).join('') + '</tbody></table></div>';
    }

    /* ── Share, move, back up ───────────────────────────────────────────── */

    var SH = { tab: 'people', data: null, err: '', busy: false, file: null };
    var DEMO_SHARE = { owner_email: 'nadia@rahmanwealth.example', members: [{ id: 1, email: 'assistant@rahmanwealth.example', role: 'viewer', role_label: 'Viewer', note: '', created_at: '', last_seen: null }],
      outgoing: null, history: [], counts: { clients: 5, entries: 26, calls: 15, settlements: 6, prices: 0 }, limits: { members: 12 },
      roles: [{ id: 'viewer', label: 'Viewer', hint: 'Sees everything, changes nothing.' }, { id: 'partner', label: 'Partner', hint: 'Works the desk with you: clients, trades, calls and settlements. Cannot share, move or close it.' }] };

    function siteLink() { return location.origin + location.pathname.replace(/[^/]*$/, '') + 'wealth.html'; }

    function inviteText(kind, email) {
      var d = (S.book && S.book.desk) || {};
      return kind === 'move'
        ? 'I am moving my Altaha wealth desk to you (' + email + '). Sign in at ' + siteLink() + ' with that email and press Accept. Nothing moves until you do.\n\n' + (d.display_name || '')
        : 'I have given you access to my Altaha wealth desk. Sign in at ' + siteLink() + ' with ' + email + ' and it will be there.\n\n' + (d.display_name || '');
    }

    function sendLinks(kind, email) {
      var text = inviteText(kind, email);
      return '<span class="wd-sendrow"><a class="wd-btn sm" href="mailto:' + encodeURIComponent(email) + '?subject=' + encodeURIComponent('My wealth desk on Altaha') + '&body=' + encodeURIComponent(text) + '">' + ic('mail') + 'Email them</a>' +
        '<a class="wd-btn sm wa" href="' + esc(K.waLink('', text)) + '" target="_blank" rel="noopener noreferrer">' + ic('wa') + 'WhatsApp</a>' +
        '<button type="button" class="wd-btn sm ghost" data-act="copy-text" data-text="' + esc(text) + '">' + ic('copy') + '<span>Copy</span></button></span>';
    }

    function countsLine(c) {
      c = c || {};
      return plural(num(c.clients), 'client') + ', ' + plural(num(c.entries), 'ledger entry', 'ledger entries') + ', ' + plural(num(c.calls), 'call') + ', ' +
        plural(num(c.settlements), 'settlement') + (num(c.prices) ? ' and ' + plural(num(c.prices), 'hand-set price') : '');
    }

    function shareBody() {
      var d = SH.data, tabs = [['people', 'People', 'users'], ['move', 'Move to another email', 'swap'], ['backup', 'Backup file', 'file']];
      var head = '<div class="wd-seg wd-shtabs" role="tablist">' + tabs.map(function (t) {
        return '<button type="button" role="tab" aria-selected="' + (SH.tab === t[0]) + '" class="' + (SH.tab === t[0] ? 'on' : '') + '" data-act="share-tab" data-v="' + t[0] + '">' + ic(t[2]) + t[1] + '</button>';
      }).join('') + '</div>';
      if (!d) return head + '<div class="wd-skel"><i style="height:120px"></i></div>';
      var body = '';
      if (SH.tab === 'people') {
        var roles = d.roles || [];
        body = '<p class="wd-lede">Let somebody else open this desk. They sign in on Altaha with the email you give here, and the desk is there. Your own sign-in stays yours.</p>' +
          '<ul class="wd-people"><li><span class="wd-av sm c-gold">' + esc(initials((S.book.desk || {}).display_name || 'Me')) + '</span><span class="who"><b class="pv">' + esc(d.owner_email) + '</b><small>You</small></span><span class="wd-chip gold">Owner</span></li>' +
          (d.members || []).map(function (m) {
            return '<li><span class="wd-av sm c-slate">' + esc(String(m.email).charAt(0).toUpperCase()) + '</span><span class="who"><b class="pv">' + esc(m.email) + '</b><small>' +
              (m.last_seen ? 'Last opened ' + esc(day(m.last_seen)) : 'Has not opened it yet') + '</small></span>' +
              '<select class="wd-select sm" data-member-role="' + m.id + '" aria-label="Access for ' + esc(m.email) + '">' + roles.map(function (r) { return opt(r.id, r.label, m.role); }).join('') + '</select>' +
              '<button type="button" class="wd-rowbtn" data-act="member-remove" data-mid="' + m.id + '" aria-label="Remove ' + esc(m.email) + '" title="Take away access">' + ic('trash') + '</button>' +
              (m.last_seen ? '' : '<span class="wd-people-send">' + sendLinks('share', m.email) + '</span>') + '</li>';
          }).join('') + '</ul>' +
          '<div class="wd-addperson"><label class="wd-f"><span>Their email</span><input name="m_email" type="email" maxlength="254" placeholder="name@example.com" autocomplete="off"></label>' +
          '<label class="wd-f"><span>Access</span><select name="m_role">' + roles.map(function (r) { return opt(r.id, r.label, 'viewer'); }).join('') + '</select></label>' +
          '<button type="button" class="wd-btn primary" data-act="member-add">' + ic('plus') + 'Give access</button></div>' +
          '<dl class="wd-roles">' + roles.map(function (r) { return '<dt>' + esc(r.label) + '</dt><dd>' + esc(r.hint) + '</dd>'; }).join('') + '</dl>' +
          '<p class="wd-note">Up to ' + num((d.limits || {}).members || 12) + ' people. Access can be changed or taken away at any time, and every change they make is in the desk’s activity trail. This is the whole desk; to show one client their own portfolio, use “Show the client” on their profile.</p>';
      } else if (SH.tab === 'move') {
        var o = d.outgoing;
        if (o) {
          body = '<div class="wd-wa-ok">' + ic('clock') + '<span>Waiting for <b class="pv">' + esc(o.to_email) + '</b> to accept. Offered ' + esc(day(o.created_at)) + '. Until they do, the desk stays here and nothing has changed.</span></div>' +
            '<p class="wd-lede">Tell them it is waiting. They sign in with that email and the offer is at the top of their wealth desk page.</p>' + sendLinks('move', o.to_email) +
            '<div class="wd-acts" style="margin-top:16px"><button type="button" class="wd-btn danger" data-act="transfer-cancel">Withdraw the offer</button></div>';
        } else {
          body = '<p class="wd-lede">Hand the <b>whole desk</b> to another email: ' + esc(countsLine(d.counts)) + '. Use it when you change the email you sign in with, or pass the book to somebody else.</p>' +
            '<ol class="wd-how"><li><b>You offer it</b> to an email address.</li><li><b>They sign in</b> with that email and accept.</li><li><b>Everything moves</b> at once, exactly as it is. Nothing is copied, nothing is deleted, and until they accept nothing has changed.</li></ol>' +
            '<div class="wd-form"><label class="wd-f"><span>Their email</span><input name="t_email" type="email" maxlength="254" placeholder="new@example.com" autocomplete="off"></label>' +
            '<label class="wd-f"><span>The same email again</span><input name="t_email2" type="email" maxlength="254" placeholder="to catch a slip of the finger" autocomplete="off"></label>' +
            '<label class="wd-f"><span>After the move, ask that this account</span><select name="t_keep">' + opt('', 'has no access to the desk', '') + opt('viewer', 'can still look at it (viewer)', '') + opt('partner', 'can still work on it (partner)', '') + '</select></label>' +
            '<label class="wd-f"><span>Type MOVE to confirm</span><input name="t_confirm" autocomplete="off" autocapitalize="characters" placeholder="MOVE"></label>' +
            '<label class="wd-f full"><span>A line for them <em>optional</em></span><input name="t_note" maxlength="200" placeholder="Moving to my work email"></label></div>' +
            '<div class="wd-acts" style="margin-top:14px"><button type="button" class="wd-btn primary" data-act="transfer-start">' + ic('swap') + 'Offer the desk</button></div>' +
            '<p class="wd-note">If that account already runs a desk, your clients join it; nothing on either desk is removed. Who can open the desk afterwards is its new owner’s decision: ' +
              'the access you ask for above is theirs to grant, and ' + (((d.members || []).length) ? 'the ' + plural(d.members.length, 'person', 'people') + ' you have shared this desk with ' + (d.members.length === 1 ? 'loses' : 'lose') + ' access when it moves.' : 'anybody you share this desk with loses access when it moves.') + '</p>';
        }
        var hist = (d.history || []).slice(0, 4);
        if (hist.length) {
          body += '<h4 class="wd-wa-h">Earlier <small>moves this account has been part of</small></h4><ul class="wd-stl">' + hist.map(function (h) {
            return '<li><span><b class="pv">' + esc(h.from_email) + ' → ' + esc(h.to_email) + '</b><small>' + esc(day(h.decided_at || h.created_at)) + (h.moved ? ' · ' + plural(num(h.moved.clients), 'client') + ' moved' : '') + '</small></span>' +
              '<span class="amt"><span class="wd-pst ' + (h.status === 'accepted' ? 'paid' : 'nil') + '">' + esc(h.status) + '</span></span><span></span></li>';
          }).join('') + '</ul>';
        }
      } else {
        body = '<p class="wd-lede">The whole desk as one file: ' + esc(countsLine(d.counts)) + '. Keep it somewhere safe, or use it to carry the desk to another account.</p>' +
          '<div class="wd-acts"><button type="button" class="wd-btn primary" data-act="backup-download">' + ic('download') + 'Download backup</button></div>' +
          '<p class="wd-note">It holds your clients’ names, contact details and trades. Treat it as you would the book itself.</p>' +
          '<h4 class="wd-wa-h">Restore from a backup <small>adds to this desk; nothing here is changed</small></h4>' +
          '<label class="wd-drop sm"><input type="file" id="wd-restore-file" accept=".json,application/json" hidden><span class="wd-drop-ic">' + ic('in') + '</span>' +
          '<b data-restore-label>' + (SH.file ? esc(SH.file.label) : 'Choose a backup file (.json)') + '</b><small>Every client in the file arrives as a new client with their whole ledger. A client code already in use gets a suffix.</small></label>' +
          (SH.file ? '<div class="wd-acts" style="margin-top:12px"><button type="button" class="wd-btn primary" data-act="restore-run">' + ic('plus') + 'Add ' + plural(SH.file.clients, 'client') + ' to this desk</button></div>' : '');
      }
      return head + '<div class="wd-shbody">' + body + '</div>';
    }

    function paintShare() {
      var m = $('wd-modal'), mb = m && m.querySelector('.wd-mb'), err = m && m.querySelector('.wd-err');
      if (mb && m.dataset.kind === 'share') mb.innerHTML = shareBody();
      if (err) err.textContent = SH.err || '';
    }

    function loadShare() {
      if (S.mode === 'demo') { SH.data = JSON.parse(JSON.stringify(DEMO_SHARE)); paintShare(); return Promise.resolve(); }
      return api('/wealth/share').then(function (d) { SH.data = d; SH.err = ''; paintShare(); })
        .catch(function (e) { SH.err = e.message; paintShare(); });
    }

    function shareModal(tab) {
      SH.tab = tab || 'people'; SH.data = null; SH.err = ''; SH.file = null;
      modal({ title: 'Share, move or back up this desk', wide: true, cancel: 'Done', noFocus: true,
              sub: 'Nothing here deletes a client, a trade or a settlement.', body: shareBody() });
      var m = $('wd-modal');
      if (m) m.dataset.kind = 'share';
      loadShare();
    }

    function shareDo(job, okMsg) {
      if (SH.busy) return;
      SH.busy = true; SH.err = '';
      job().then(function () { if (okMsg) toast(okMsg); return loadShare(); }).catch(function (e) {
        if (e && e.demo) { toast(e.message); return; }
        SH.err = (e && e.message) || 'That did not work. Try again.';
        paintShare();
      }).then(function () { SH.busy = false; });
    }

    function mval(name) {
      var el = document.querySelector('#wd-modal [name="' + name + '"]');
      return el ? String(el.value || '').trim() : '';
    }

    function download(name, text, type) {
      var a = document.createElement('a');
      a.href = URL.createObjectURL(new Blob([text], { type: type || 'application/json' }));
      a.download = name;
      document.body.appendChild(a);
      a.click();
      setTimeout(function () { URL.revokeObjectURL(a.href); a.remove(); }, 500);
    }

    function backupDownload() {
      if (S.mode === 'demo') { toast('The sample desk has nothing to back up. Sign in to set up your own.'); return; }
      api('/wealth/backup.json').then(function (doc) {
        var who = String((doc.desk || {}).display_name || 'desk').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') || 'desk';
        download('altaha-wealth-desk-' + who + '-' + K.today() + '.json', JSON.stringify(doc, null, 1));
        toast('Backup downloaded: ' + countsLine(doc.counts) + '.');
      }).catch(function (e) { toast(e.message, true); });
    }

    function readBackup(file) {
      return new Promise(function (resolve, reject) {
        if (!file) return reject(new Error('Choose a file.'));
        if (file.size > 25 * 1024 * 1024) return reject(new Error('That file is too large to be a desk backup.'));
        var fr = new FileReader();
        fr.onerror = function () { reject(new Error('That file could not be read.')); };
        fr.onload = function () {
          var doc;
          try { doc = JSON.parse(String(fr.result || '')); } catch (e) { return reject(new Error('That is not a wealth desk backup. Use the file from Share → Backup file.')); }
          if (!doc || doc.format !== 'altaha-wealth-desk' || !Array.isArray(doc.clients)) return reject(new Error('That is not a wealth desk backup. Use the file from Share → Backup file.'));
          resolve(doc);
        };
        fr.readAsText(file);
      });
    }

    function restoreRun() {
      if (!SH.file) return;
      var doc = SH.file.doc;
      shareDo(function () {
        return api('/wealth/restore', { method: 'POST', body: { backup: doc }, mine: !S.desk }).then(function (out) {
          SH.file = null;
          toast('Restored: ' + plural(out.clients, 'client') + ' and ' + plural(out.entries, 'ledger entry', 'ledger entries') + ' added.');
          return K.loadBook(true);
        });
      });
    }

    /* On an account with no desk yet: the backup sets the desk up too. */
    function restoreFresh() {
      modal({
        title: 'Restore a backup file', submit: 'Restore', noFocus: true,
        sub: 'The desk in the file is set up on this account, with every client, trade, call and settlement in it.',
        body: '<label class="wd-drop sm"><input type="file" name="backup" accept=".json,application/json" hidden><span class="wd-drop-ic">' + ic('in') + '</span>' +
          '<b data-restore-label>Choose a backup file (.json)</b><small>The file you downloaded from Share → Backup file on the other account.</small></label>',
        wire: function (form) {
          form.backup.addEventListener('change', function () {
            var label = form.querySelector('[data-restore-label]');
            readBackup(form.backup.files[0]).then(function (doc) {
              form._doc = doc;
              label.textContent = ((doc.desk || {}).display_name || 'A desk') + ': ' + countsLine(doc.counts || { clients: doc.clients.length });
            }).catch(function (e) { form._doc = null; label.textContent = e.message; });
          });
        },
        onSubmit: function (fd, form) {
          if (!form._doc) throw new Error('Choose a backup file first.');
          return api('/wealth/restore', { method: 'POST', body: { backup: form._doc }, mine: true }).then(function (out) {
            toast('Restored: ' + plural(out.clients, 'client') + ' and ' + plural(out.entries, 'ledger entry', 'ledger entries') + '.');
            S.step = 1; S.desk = null;
            K.boot();
            return false;
          });
        }
      });
    }

    function offerAccept(tid) {
      var t = ((S.info && S.info.incoming) || []).filter(function (x) { return String(x.id) === String(tid); })[0];
      if (!t) return;
      var merge = !!(S.info && S.info.desk);
      /* Who can open the desk afterwards is the new owner's decision. The old
         owner can ask to keep a seat; it is a box to tick, and on a desk that
         already has clients of its own it starts unticked. */
      var ask = t.keep_role ? '<label class="wd-toggle" style="margin-top:14px"><input type="checkbox" name="keep"' + (merge ? '' : ' checked') + '><span>Let <span class="pv">' + esc(t.from_email) +
        '</span> keep ' + esc(t.keep_role) + ' access to ' + (merge ? 'your desk, including the clients already on it' : 'this desk') + '</span></label>' +
        '<p class="wd-note" style="margin-top:6px">' + (t.keep_role === 'partner' ? 'A partner can add and change clients, trades, calls and settlements.' : 'A viewer sees everything and changes nothing.') +
        ' You can change or remove it later from Share.</p>' : '';
      modal({
        title: 'Move this desk here?', submit: ic('check') + 'Accept and move it', noFocus: true,
        body: '<p style="margin:0;color:var(--text-secondary)"><b>' + esc((t.desk || {}).display_name || t.from_email) + '</b>’s desk (' + esc(countsLine(t.counts)) + ') ' +
          (merge ? 'will be <b>added to the desk you already run</b>. Nothing on either is removed; a client code you already use gets a suffix.' : 'will become yours, exactly as it is.') +
          ' It leaves <span class="pv">' + esc(t.from_email) + '</span>.' +
          (num(t.seats) ? ' ' + plural(num(t.seats), 'other person', 'other people') + ' they had let in ' + (num(t.seats) === 1 ? 'loses' : 'lose') + ' access; you choose who is let in from here.' : '') + '</p>' + ask,
        onSubmit: function (fd) {
          var body = { merge: merge };
          if (t.keep_role) body.keep = fd.get('keep') === 'on';
          return api('/wealth/share/transfer/' + t.id + '/accept', { method: 'POST', body: body, mine: true }).then(function (out) {
            toast('The desk is here: ' + plural(num(out.moved.clients), 'client') + ' moved.');
            S.desk = null; K.setLocal(K.DESK_KEY, ''); S.book = null;
            K.boot();
            return false;
          });
        }
      });
    }

    function offerDecline(tid) {
      K.confirmModal('Decline this desk?', 'It stays with the person who offered it. They can offer it again.', 'Decline', function () {
        return api('/wealth/share/transfer/' + tid + '/decline', { method: 'POST', body: {}, mine: true }).then(function () {
          toast('Declined. Nothing moved.');
          K.boot();
          return false;
        });
      });
    }

    /* ── The Desk tab: sharing, activity, and a member's own view ───────── */

    var ACT = { rows: null, desk: undefined, busy: false };

    function sharingPanel() {
      return '<div class="wd-panel" style="margin-top:16px"><h3>Share, move and back up</h3>' +
        '<p style="margin:0 0 12px;color:var(--text-secondary);font-size:var(--fs-body)">Let a partner or an assistant into this desk, move the whole desk to another email, or keep it all in one backup file. None of it deletes anything.</p>' +
        '<div class="wd-acts"><button type="button" class="wd-btn" data-act="desk-share" data-v="people">' + ic('users') + 'People with access</button>' +
        '<button type="button" class="wd-btn" data-act="desk-share" data-v="move">' + ic('swap') + 'Move to another email</button>' +
        '<button type="button" class="wd-btn" data-act="desk-share" data-v="backup">' + ic('file') + 'Backup file</button></div></div>';
    }

    function activityRows() {
      if (S.mode === 'demo') return '<p class="wd-muted" style="margin:0">On your own desk, every change is listed here: who made it, what it was and when.</p>';
      if (!ACT.rows) return '<div class="wd-skel"><i style="height:90px"></i></div>';
      if (!ACT.rows.length) return '<p class="wd-muted" style="margin:0">Nothing yet. Every change from now on is noted here.</p>';
      var last = '';
      return '<ul class="wd-activity">' + ACT.rows.map(function (a) {
        var d = String(a.at).slice(0, 10), head = d !== last ? '<li class="wd-day">' + esc(day(d)) + '</li>' : '';
        last = d;
        var t = new Date(a.at), hm = isNaN(t) ? '' : ('0' + t.getHours()).slice(-2) + ':' + ('0' + t.getMinutes()).slice(-2);
        return head + '<li><span class="wd-av sm c-slate">' + esc(String(a.actor).charAt(0).toUpperCase()) + '</span><span class="t"><b>' + esc(a.verb) + '</b>' +
          (a.detail ? ' <span class="pv">' + esc(a.detail) + '</span>' : '') + '<small><span class="pv">' + esc(a.actor) + '</span>' + (hm ? ' · ' + hm : '') + '</small></span></li>';
      }).join('') + '</ul>';
    }

    function activityPanel() {
      return '<div class="wd-panel" style="margin-top:16px"><h3>Activity <small>who changed what</small></h3><div data-activity>' + activityRows() + '</div></div>';
    }

    function loadActivity() {
      var key = S.desk || 'mine';
      if (S.mode !== 'desk' || ACT.busy) return;
      if (ACT.rows && ACT.desk === key && Date.now() - (ACT.at || 0) < 15000) return;
      ACT.busy = true;
      api('/wealth/activity?limit=80').then(function (d) { ACT.rows = d.activity || []; ACT.desk = key; ACT.at = Date.now(); })
        .catch(function () { ACT.rows = ACT.rows || []; }).then(function () {
          ACT.busy = false;
          var box = document.querySelector('[data-activity]');
          if (box) box.innerHTML = activityRows();
        });
    }

    function memberSettings() {
      var b = S.book, d = b.desk || {}, acc = access(), info = S.info || {};
      return '<div class="wd-sec" style="margin-top:4px"><div><h2>' + esc(d.display_name || 'This desk') + '</h2><p>' + esc(d.firm || '') + (d.firm ? ' · ' : '') +
        'shared with you as a ' + esc(acc.role) + '.</p></div></div>' +
        '<div class="wd-grid2"><div class="wd-panel"><h3>What you can do here</h3><p style="margin:0 0 12px;color:var(--text-secondary);font-size:var(--fs-body)">' +
        (acc.can_write ? 'Add and edit clients, record trades, make and book calls, settle fees. Sharing, moving, backing up and closing the desk stay with its owner.'
                       : 'Look at every client, holding, call and fee. Nothing you do here changes the desk.') + '</p>' +
        '<div class="wd-acts">' + (info.desk ? '<button type="button" class="wd-btn" data-act="desk-mine">' + ic('swap') + 'Back to my desk</button>'
                                             : '<button type="button" class="wd-btn" data-act="start-setup">' + ic('plus') + 'Set up a desk of my own</button>') +
        '<button type="button" class="wd-btn danger" data-act="leave-desk">Leave this desk</button></div></div>' +
        '<div class="wd-panel"><h3>Privacy</h3><label class="wd-toggle"><input type="checkbox" data-act="privacy-toggle"' + (S.priv ? ' checked' : '') + '> Hide amounts and names on this screen</label>' +
        '<p class="wd-note">For screen-sharing and working in public. Remembered on this browser.</p></div></div>' + activityPanel();
    }

    /* ── A portfolio update for one client, composed for WhatsApp ───────── */

    function updateText(c, o) {
      var d = (S.book && S.book.desk) || {}, L = [];
      L.push('*Your portfolio, ' + day(S.book.as_of) + '*', '');
      L.push('Value: ' + inr(c.value, 0));
      L.push('Money put in: ' + inr(c.capital, 0));
      L.push('Profit: ' + signed(c.profit, 0) + (finite(c.profit_pct) ? ' (' + pct(c.profit_pct, 1) + ')' : ''));
      if (c.xirr != null) L.push('Return a year (XIRR): ' + pct(c.xirr, 1));
      if (o.today && Math.abs(num(c.day_change)) > 0.5) L.push('Today: ' + signed(c.day_change, 0) + ' (' + pct(c.day_pct) + ')');
      if (o.holdings && (c.holdings || []).length) {
        L.push('', '*Largest holdings*');
        c.holdings.slice(0, 5).forEach(function (h) {
          L.push('• ' + h.symbol + ': ' + short(h.value) + (finite(h.pnl_pct) ? ' (' + pct(h.pnl_pct, 1) + ')' : ''));
        });
        if (c.holdings.length > 5) L.push('and ' + (c.holdings.length - 5) + ' more');
      }
      if (o.goal && c.goal_view) L.push('', 'Goal, ' + c.goal_view.name + ': ' + Math.round(num(c.goal_view.progress_pct)) + '% of ' + short(c.goal_view.amount));
      var sign = [d.display_name, d.firm].filter(Boolean).join(', ');
      if (sign) L.push('', sign);
      if (d.reg_short && d.registration) L.push(d.reg_short + ' · ' + d.registration);
      L.push('', 'Prices are the last close. Past returns say nothing certain about future ones.');
      return L.join('\n');
    }

    function updateModal(c) {
      var o = { today: true, holdings: true, goal: !!c.goal_view };
      var numb = K.waNumber(c.phone), hi = K.firstName(c.name) ? 'Hi ' + K.firstName(c.name) + ',\n\n' : '';
      modal({
        title: 'Send ' + esc(c.name) + ' an update', color: c.color, cancel: 'Done', noFocus: true,
        sub: 'Composed from today’s book. Edit anything; nothing is sent by this site.',
        body: '<div class="wd-wa-opts"><label><input type="checkbox" data-up="today" checked> Today’s move</label><label><input type="checkbox" data-up="holdings" checked> Largest holdings</label>' +
          (c.goal_view ? '<label><input type="checkbox" data-up="goal" checked> Goal</label>' : '') + '</div>' +
          '<label class="wd-f"><span>Message</span><textarea name="msg" rows="14" spellcheck="true" data-wa-text>' + esc(hi + updateText(c, o)) + '</textarea></label>' +
          '<div class="wd-wa-go"><button type="button" class="wd-btn primary" data-act="wa-copy">' + ic('copy') + '<span>Copy message</span></button>' +
          '<a class="wd-btn wa" data-up-link href="' + esc(K.waLink(numb, hi + updateText(c, o))) + '" target="_blank" rel="noopener noreferrer">' + ic('wa') + (numb ? 'Open their chat' : 'Open WhatsApp') + '</a></div>' +
          (numb ? '' : '<p class="wd-note">No phone number on file for this client, so WhatsApp opens for you to pick the chat.</p>'),
        wire: function (form) {
          var ta = form.querySelector('[data-wa-text]'), link = form.querySelector('[data-up-link]');
          function relink() { link.href = K.waLink(numb, ta.value); }
          form.querySelectorAll('[data-up]').forEach(function (cb) {
            cb.addEventListener('change', function () { o[cb.dataset.up] = cb.checked; ta.value = hi + updateText(c, o); relink(); });
          });
          ta.addEventListener('input', relink);
          link.addEventListener('click', function () { K.track('wealth_update_shared', { via: numb ? 'whatsapp_client' : 'whatsapp' }); });
        }
      });
    }

    /* ── Search: clients, stocks and actions from one box ───────────────── */

    var PAL = { items: [], shown: [], at: 0 };

    function palItems() {
      var out = [], acc = access();
      function add(kind, label, sub, icon, run, kw) { out.push({ kind: kind, label: label, sub: sub || '', icon: icon, run: run, key: (label + ' ' + (sub || '') + ' ' + (kw || '')).toLowerCase() }); }
      K.clients().forEach(function (c) {
        add('Client', c.name, c.code + (c.city ? ' · ' + c.city : '') + ' · ' + short(c.value), 'user', function () { go('client/' + c.id); }, (c.tags || []).join(' ') + ' ' + (c.email || ''));
      });
      xrows().forEach(function (r) {
        add('Stock', r.symbol, (r.name || '') + ' · ' + plural(r.holders.length, 'client') + ' · ' + short(r.value), 'trade', function () { go('action/' + encodeURIComponent(r.symbol)); }, r.sector);
      });
      [['overview', 'Today', 'home'], ['portfolio','Portfolio','pie'], ['clients', 'Clients', 'users'], ['action', 'Stock research', 'search'], ['reports','Reports','file'], ['calls', 'Recommendations', 'target'], ['news', 'News', 'news'], ['fees', 'Commission', 'coins'],
       ['insights', 'Insights: sectors, ideas, losses to book', 'pulse'], ['settings', 'Desk settings', 'gear']].forEach(function (t) {
        add('Go to', t[1], '', t[2], function () { go(t[0]); });
      });
      if (acc.can_write) {
        add('Do', 'Add a client', '', 'plus', function () { K.clientModal(null); }, 'new client');
        add('Do', 'Make a new call', 'a recommendation', 'call', function () { K.recModal(null); }, 'recommend buy sell');
      }
      if (acc.owner !== false) {
        add('Do', 'Share this desk', 'let another email in', 'share', function () { shareModal('people'); }, 'partner viewer access invite');
        add('Do', 'Move the desk to another email', '', 'swap', function () { shareModal('move'); }, 'migrate transfer hand over');
        add('Do', 'Download a backup', 'the whole desk as one file', 'file', function () { shareModal('backup'); }, 'export restore');
      }
      add('Do', S.priv ? 'Show amounts and names' : 'Hide amounts and names', 'for screen-sharing', S.priv ? 'eye' : 'eyeoff', function () { K.setPrivacy(!S.priv); }, 'privacy blur');
      add('Do', 'Export holdings (CSV)', '', 'download', function () { K.exportCsv('holdings'); });
      return out;
    }

    function palList(q) {
      q = String(q || '').trim().toLowerCase();
      var words = q.split(/\s+/).filter(Boolean);
      var list = PAL.items.filter(function (it) { return words.every(function (w) { return it.key.indexOf(w) >= 0; }); });
      if (!q) list = PAL.items.filter(function (it) { return it.kind === 'Go to' || it.kind === 'Do'; }).concat(PAL.items.filter(function (it) { return it.kind === 'Client'; }).slice(0, 5));
      else list.sort(function (a, b) { return (a.label.toLowerCase().indexOf(words[0]) === 0 ? 0 : 1) - (b.label.toLowerCase().indexOf(words[0]) === 0 ? 0 : 1); });
      PAL.shown = list.slice(0, 40);
      PAL.at = Math.min(PAL.at, Math.max(0, PAL.shown.length - 1));
      if (!PAL.shown.length) return '<li class="none">Nothing matches “' + esc(q) + '”.</li>';
      return PAL.shown.map(function (it, n) {
        return '<li role="option" id="wd-pal-' + n + '" aria-selected="' + (n === PAL.at) + '" class="' + (n === PAL.at ? 'on' : '') + '" data-pal="' + n + '">' +
          '<span class="ic">' + ic(it.icon) + '</span><span class="t"><b class="' + (it.kind === 'Client' ? 'pv' : '') + '">' + esc(it.label) + '</b>' + (it.sub ? '<small class="pv">' + esc(it.sub) + '</small>' : '') + '</span><em>' + esc(it.kind) + '</em></li>';
      }).join('');
    }

    function palette() {
      if (!S.book) return;
      var d = $('wd-pal');
      if (!d) {
        d = document.createElement('dialog');
        d.id = 'wd-pal';
        d.className = 'wd-pal';
        d.setAttribute('aria-label', 'Search the desk');
        document.body.appendChild(d);
        d.addEventListener('click', function (e) {
          if (e.target === d) { d.close(); return; }
          var li = e.target.closest && e.target.closest('[data-pal]');
          if (li) palRun(+li.dataset.pal);
        });
        d.addEventListener('input', function (e) {
          if (e.target.id !== 'wd-pal-q') return;
          PAL.at = 0;
          $('wd-pal-list').innerHTML = palList(e.target.value);
        });
        d.addEventListener('keydown', function (e) {
          if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
            e.preventDefault();
            PAL.at = Math.max(0, Math.min(PAL.shown.length - 1, PAL.at + (e.key === 'ArrowDown' ? 1 : -1)));
            $('wd-pal-list').innerHTML = palList($('wd-pal-q').value);
            var on = $('wd-pal-' + PAL.at);
            if (on && on.scrollIntoView) on.scrollIntoView({ block: 'nearest' });
          } else if (e.key === 'Enter') { e.preventDefault(); palRun(PAL.at); }
        });
      }
      if (d.open) { d.close(); return; }
      PAL.items = palItems(); PAL.at = 0;
      d.classList.toggle('wd-private', S.priv);
      d.innerHTML = '<div class="wd-pal-h">' + ic('search') + '<input id="wd-pal-q" type="search" placeholder="Find a client, a stock or something to do" autocomplete="off" spellcheck="false" ' +
        'role="combobox" aria-expanded="true" aria-controls="wd-pal-list" aria-label="Search the desk"><kbd>Esc</kbd></div>' +
        '<ul id="wd-pal-list" role="listbox">' + palList('') + '</ul><p class="wd-pal-f"><span><kbd>↑</kbd><kbd>↓</kbd> to move</span><span><kbd>Enter</kbd> to open</span><span>' + esc(modKey()) + 'K from anywhere on the desk</span></p>';
      try { d.showModal(); } catch (e) { d.setAttribute('open', ''); }
      var q = $('wd-pal-q');
      if (q) q.focus();
    }

    function palRun(n) {
      var it = PAL.shown[n], d = $('wd-pal');
      if (!it) return;
      if (d && d.open) d.close();
      it.run();
    }

    /* ── Profit booked: the feed, the congratulation, the commission ────── */

    function monthsHeld(days) {
      days = num(days);
      return days < 45 ? plural(Math.max(1, Math.round(days)), 'day') : days < 730 ? plural(Math.round(days / 30.4), 'month') : (days / 365).toFixed(1) + ' years';
    }

    /* Every sale on the desk, newest first, each with the client it belongs to. */
    function allBookings() {
      var out = [];
      live().forEach(function (c) {
        ((c.bookings && c.bookings.rows) || []).forEach(function (b) { out.push({ c: c, b: b }); });
      });
      return out.sort(function (x, y) { return x.b.date < y.b.date ? 1 : x.b.date > y.b.date ? -1 : 0; });
    }

    function findBooking(c, key) {
      var rows = (c && c.bookings && c.bookings.rows) || [];
      for (var i = 0; i < rows.length; i++) if (bkey(rows[i]) === key) return rows[i];
      return null;
    }
    function bkey(b) { return String(b.event_id != null ? b.event_id : b.symbol + '|' + b.date); }

    function bookingCard(c, b, n, withClient) {
      var win = num(b.profit) > 0.5, ro = readOnly(), exact = !c.bookings || c.bookings.exact !== false;
      var owed = !b.billed && win && num(b.commission) > 0.5 && c.fee && num(c.fee.total) > 0.5;
      return '<article class="wd-win ' + (win ? 'won' : 'lost') + ' c-' + esc(c.color) + ' wd-rise" style="--i:' + (n || 0) + '">' +
        '<div class="h">' + logo(b.symbol) + '<div class="n"><b>' + esc(b.symbol) + '</b><small>' + (withClient ? '<span class="pv">' + esc(c.name) + '</span> · ' : '') + esc(dshort(b.date)) + '</small></div>' +
          '<span class="wd-chip ' + (owed ? 'gold' : '') + '">' + (!win ? 'Loss' : b.billed ? 'Billed' : owed ? 'To bill' : 'Booked') + '</span></div>' +
        '<p class="big pv ' + (win ? 'up' : 'dn') + '">' + esc(signed(b.profit, 0)) + '<small>' + esc(pct(b.pct, 1)) + '</small></p>' +
        '<p class="f">' + esc(qty(b.qty)) + ' sold at ' + esc(px(b.price)) + ' · bought at ' + esc(px(b.avg_buy)) + ' · held ' + esc(monthsHeld(b.days)) + '</p>' +
        (win && num(b.share_pct) ? '<div class="split" title="Your share of this profit, and what the client keeps"><i style="flex:' + num(b.commission).toFixed(0) + '"></i><i style="flex:' + Math.max(0, num(b.keeps)).toFixed(0) + '"></i></div>' +
          '<p class="c"><span>' + (ro ? 'Fee' : 'Your') + ' ' + num(b.share_pct) + '%: <b class="pv">' + esc(inr(b.commission, 0)) + '</b>' + (exact ? '' : ' <em>before the hurdle</em>') + '</span><span>' + (ro ? 'You keep' : 'Client keeps') + ' <b class="pv">' + esc(inr(b.keeps, 0)) + '</b></span></p>' : '') +
        (ro || !win ? '' : '<div class="a"><button type="button" class="wd-btn sm wa" data-act="win" data-id="' + c.id + '" data-key="' + esc(bkey(b)) + '">' + ic('wa') + 'Congratulate</button>' +
          (owed && access().can_write ? '<button type="button" class="wd-btn sm" data-act="settle" data-id="' + c.id + '">' + ic('bill') + 'Bill commission</button>' : '') + '</div>') +
        '</article>';
    }

    /* On a client's Fees tab (and a client's own view): what has been booked. */
    function bookingsPanel(c) {
      var bk = c.bookings || {}, rows = bk.rows || [];
      if (!rows.length) return '';
      var fy = bk.fy || {};
      return '<div class="wd-sec"><div><h2>Profit booked</h2><p>' + pv(esc(signed(fy.profit, 0))) + ' this year · ' + plural(num(fy.wins), 'win') +
        (num(fy.losses) ? ', ' + plural(num(fy.losses), 'loss', 'losses') : '') + '</p></div></div>' +
        '<div class="wd-wins">' + rows.slice(0, 9).map(function (b, n) { return bookingCard(c, b, n, false); }).join('') + '</div>';
    }

    /* The top of the Commission tab: what the money is charged on, the path
       it takes from earned to received, and the profit booked behind it. */
    function feesTop() {
      var b = S.book, t = b.totals, i = ins() || {}, bk = i.booked || {}, acc = access();
      var earned = num(t.accrued), billed = num(t.due), got = num(t.collected_fy), all = Math.max(1, earned + billed + got);
      var liveC = live(), ready = liveC.filter(function (c) { return c.fee && num(c.fee.total) > 0.5; });
      var basis = t.basis || 'total';
      var seg = '<div class="wd-basis" role="group" aria-label="Commission is charged on"><span>Commission is charged on</span>' +
        [['realised', 'Booked profit'], ['total', 'All profit, booked and on paper']].map(function (o) {
          return '<button type="button" data-act="basis" data-v="' + o[0] + '" class="' + (basis === o[0] ? 'on' : '') + '" aria-pressed="' + (basis === o[0]) + '"' + (acc.owner === false ? ' disabled' : '') + '>' + o[1] + '</button>';
        }).join('') + (basis === 'mixed' ? '<em>some clients on each</em>' : '') + '</div>';
      var step = function (cls, k, v, sub, btn) {
        return '<div class="wd-step3 ' + cls + '"><small>' + k + '</small><b class="pv" data-count="' + num(v) + '">' + esc(inr(v, 0)) + '</b><span>' + sub + '</span>' + (btn || '') + '</div>';
      };
      var html = '<div class="wd-panel wd-money wd-rise">' + seg +
        '<div class="wd-path">' +
          step('a', 'Earned, not yet billed', earned, ready.length ? plural(ready.length, 'client') : 'nothing to bill',
            ready.length && acc.can_write ? '<button type="button" class="wd-btn sm gold" data-act="bill-pick">' + ic('bill') + 'Bill it</button>' : '') +
          '<i class="arrow" aria-hidden="true">' + ic('trade') + '</i>' +
          step('b', 'Billed, awaiting payment', billed, plural((b.commission.settlements || []).filter(function (x) { return x.status === 'due'; }).length, 'invoice')) +
          '<i class="arrow" aria-hidden="true">' + ic('trade') + '</i>' +
          step('c', 'Received · ' + esc(t.fy_label || ''), got, 'this financial year') +
        '</div><div class="wd-pipe lg" role="img" aria-label="Received, billed and earned as parts of this year’s commission"><i class="a" style="width:' + (100 * got / all).toFixed(1) + '%"></i><i class="b" style="width:' + (100 * billed / all).toFixed(1) + '%"></i><i class="c" style="width:' + (100 * earned / all).toFixed(1) + '%"></i></div>' +
        (basis !== 'realised' && acc.owner !== false ? '<p class="wd-tip2">' + ic('spark') + '<span>Earned includes gains that are still <b>on paper</b>. If you collect only when profit is booked, switch to <b>Booked profit</b> above: one tap, for every client.</span></p>' : '') +
        '</div>';
      var feed = allBookings().slice(0, 9);
      html += '<div class="wd-sec"><div><h2>Profit booked</h2><p>' + pv(esc(signed(bk.profit, 0))) + ' this year · ' + plural(num(bk.wins), 'win') +
        (num(bk.losses) ? ', ' + plural(num(bk.losses), 'loss', 'losses') : '') + ' · your share ' + pv(esc(inr(bk.commission, 0))) + '</p></div></div>' +
        (feed.length ? '<div class="wd-wins">' + feed.map(function (x, n) { return bookingCard(x.c, x.b, n, true); }).join('') + '</div>' :
          '<div class="wd-empty"><p style="margin:0">Nothing sold yet. When you record a sale at a profit, it shows here, ready to send to the client.</p></div>');
      return html;
    }

    function billPick() {
      var list = live().filter(function (c) { return c.fee && num(c.fee.total) > 0.5; }).sort(function (a, b2) { return num(b2.fee.total) - num(a.fee.total); });
      modal({
        title: 'Bill commission', cancel: 'Close', noFocus: true,
        sub: 'Billing turns what a client has earned you into an invoice. Mark it paid when the money arrives.',
        body: '<ul class="wd-people">' + list.map(function (c) {
          return '<li><span class="wd-av sm c-' + esc(c.color) + '">' + esc(initials(c.name)) + '</span><span class="who"><b class="pv">' + esc(c.name) + '</b><small>' + esc(c.terms.basis === 'realised' ? 'on booked profit' : 'on all profit') + ' · since ' + esc(dshort(c.fee.period_start)) + '</small></span>' +
            '<b class="pv">' + esc(inr(c.fee.total, 0)) + '</b><button type="button" class="wd-btn sm primary" data-act="m-settle" data-id="' + c.id + '">Bill</button></li>';
        }).join('') + '</ul>'
      });
    }

    function basisSwitch(to) {
      var n = live().length, word = to === 'realised' ? 'booked profit only' : 'all profit, booked and on paper';
      modal({
        title: 'Charge commission on ' + word + '?', submit: 'Yes, for every client',
        body: '<p style="margin:0;color:var(--text-secondary)">This changes what the commission is measured on for <b>' + plural(n, 'client') + '</b> and for every new client. ' +
          (to === 'realised' ? 'From now on a gain earns you nothing until it is sold; what is on paper is not counted.' : 'Gains on paper will count as well as booked ones.') +
          ' Their share, hurdle and billing period stay as they are, and invoices already raised are not touched.</p>',
        onSubmit: function () {
          return api('/wealth/terms/apply', { method: 'POST', body: { terms: { basis: to } } }).then(function (out) {
            return 'Commission is now on ' + word + ' for ' + plural(num(out.clients), 'client') + '.';
          });
        }
      });
    }

    /* The message that goes to the client. Plain words, their numbers. */
    function winText(c, b, o) {
      var d = (S.book && S.book.desk) || {}, L = [], first = K.firstName(c.name);
      L.push('🎉 *Congratulations' + (first ? ', ' + first : '') + '!*', '');
      L.push('We booked a profit in *' + b.symbol + '*.', '');
      L.push('Sold: ' + qty(b.qty) + ' shares at ' + px(b.price));
      L.push('Bought at: ' + px(b.avg_buy) + (b.bought ? ' (' + day(b.bought) + ')' : ''));
      L.push('Held for: ' + monthsHeld(b.days));
      L.push('*Profit: ' + signed(b.profit, 0) + (finite(b.pct) ? ' (' + pct(b.pct, 1) + ')' : '') + '*');
      if (o.fee && num(b.share_pct) && num(b.commission) > 0.5) {
        L.push('', 'Our fee (' + num(b.share_pct) + '% of profit): ' + inr(b.commission, 0));
        L.push('You keep: ' + inr(b.keeps, 0));
      }
      if (o.year && c.bookings && c.bookings.fy && num(c.bookings.fy.wins) > 1) {
        L.push('', 'Booked for you this year: ' + signed(c.bookings.fy.profit, 0) + ' across ' + plural(num(c.bookings.fy.wins), 'sale'));
      }
      var sign = [d.display_name, d.firm].filter(Boolean).join(', ');
      if (sign) L.push('', sign);
      if (d.reg_short && d.registration) L.push(d.reg_short + ' · ' + d.registration);
      return L.join('\n');
    }

    function tok(name) { return getComputedStyle(document.documentElement).getPropertyValue(name).trim(); }

    /* The same congratulation as a picture, for a status or a chat. Drawn
       with the page's own colours and fonts, in whichever theme is on. */
    function winCard(c, b, o) {
      var W = 1080, H = 1080, cv = document.createElement('canvas'), x = cv.getContext('2d');
      cv.width = W; cv.height = H;
      var d = (S.book && S.book.desk) || {}, serif = tok('--font-display') || 'serif', sans = tok('--font-sans') || 'sans-serif';
      var ink = tok('--text-primary'), soft = tok('--text-secondary'), line = tok('--border'), gain = tok('--gain'), gold = tok('--highlight');
      x.fillStyle = tok('--bg'); x.fillRect(0, 0, W, H);
      x.fillStyle = tok('--surface'); x.strokeStyle = line; x.lineWidth = 2;
      x.beginPath(); x.roundRect(60, 60, W - 120, H - 120, 36); x.fill(); x.stroke();
      x.fillStyle = gain; x.beginPath(); x.roundRect(60, 60, W - 120, 14, [36, 36, 0, 0]); x.fill();
      x.textBaseline = 'alphabetic';
      x.fillStyle = gold; x.font = '500 30px ' + sans;                       // theme-ok: canvas pixels of a 1080px picture
      x.fillText('PROFIT BOOKED', 120, 170);
      x.fillStyle = soft; x.textAlign = 'right'; x.fillText(day(b.date), W - 120, 170); x.textAlign = 'left';
      x.fillStyle = ink; x.font = '500 58px ' + serif;                       // theme-ok: canvas pixels of a 1080px picture
      x.fillText('Congratulations' + (K.firstName(c.name) ? ', ' + K.firstName(c.name) : '') + '!', 120, 270);
      x.fillStyle = gain; x.font = '500 150px ' + serif;                     // theme-ok: canvas pixels of a 1080px picture
      x.fillText(signed(b.profit, 0), 116, 470);
      x.fillStyle = ink; x.font = '600 52px ' + sans;                        // theme-ok: canvas pixels of a 1080px picture
      x.fillText(b.symbol, 120, 560);
      x.fillStyle = gain; x.font = '500 40px ' + sans;                       // theme-ok: canvas pixels of a 1080px picture
      x.fillText(pct(b.pct, 1) + ' in ' + monthsHeld(b.days), 120 + x.measureText('').width + Math.min(520, 36 * b.symbol.length + 30), 558);
      x.strokeStyle = line; x.beginPath(); x.moveTo(120, 610); x.lineTo(W - 120, 610); x.stroke();
      var rows = [['Sold', qty(b.qty) + ' shares at ' + px(b.price)], ['Bought at', px(b.avg_buy)]];
      if (o.fee && num(b.share_pct) && num(b.commission) > 0.5) rows.push(['Our fee (' + num(b.share_pct) + '%)', inr(b.commission, 0)], ['You keep', inr(b.keeps, 0)]);
      rows.forEach(function (r, n) {
        var y = 672 + n * 56;
        x.fillStyle = soft; x.font = '400 34px ' + sans;                     // theme-ok: canvas pixels of a 1080px picture
        x.fillText(r[0], 120, y);
        x.fillStyle = ink; x.font = '600 36px ' + sans; x.textAlign = 'right'; // theme-ok: canvas pixels of a 1080px picture
        x.fillText(r[1], W - 120, y); x.textAlign = 'left';
      });
      x.fillStyle = ink; x.font = '500 34px ' + serif;                       // theme-ok: canvas pixels of a 1080px picture
      x.fillText([d.display_name, d.firm].filter(Boolean).join(' · '), 120, H - 172, W - 240);
      x.fillStyle = soft; x.font = '400 26px ' + sans;                       // theme-ok: canvas pixels of a 1080px picture
      if (d.reg_short && d.registration) x.fillText(d.reg_short + ' ' + d.registration, 120, H - 132);
      x.font = '400 22px ' + sans;                                           // theme-ok: canvas pixels of a 1080px picture
      x.fillText('Past returns say nothing certain about future ones.', 120, H - 96);
      return cv;
    }

    function shareCard(c, b, o, text) {
      var cv;
      try { cv = winCard(c, b, o); } catch (e) { toast('The picture could not be drawn on this browser. The message still works.', true); return; }
      cv.toBlob(function (blob) {
        if (!blob) { toast('The picture could not be made.', true); return; }
        var name = 'profit-' + String(b.symbol).toLowerCase() + '-' + b.date + '.png';
        var file = null;
        try { file = new File([blob], name, { type: 'image/png' }); } catch (e) { file = null; }
        if (file && navigator.canShare && navigator.canShare({ files: [file] })) {
          navigator.share({ files: [file], text: text }).catch(function () {});
          K.track('wealth_win_shared', { via: 'picture' });
          return;
        }
        var a = document.createElement('a');
        a.href = URL.createObjectURL(blob); a.download = name;
        document.body.appendChild(a); a.click();
        setTimeout(function () { URL.revokeObjectURL(a.href); a.remove(); }, 500);
        toast('Picture saved. Attach it in WhatsApp.');
        K.track('wealth_win_shared', { via: 'picture_download' });
      }, 'image/png');
    }

    function confetti() {
      var out = '';
      for (var n = 0; n < 18; n++) out += '<i style="--x:' + (4 + (n * 53) % 92) + '%;--d:' + ((n * 37) % 900) + 'ms;--r:' + ((n * 71) % 360) + 'deg;--c:var(--chart-' + (1 + n % 6) + ')"></i>';
      return '<span class="wd-confetti" aria-hidden="true">' + out + '</span>';
    }

    function winModal(c, b, fresh) {
      var exact = !c.bookings || c.bookings.exact !== false;
      var o = { fee: exact, year: true }, numb = K.waNumber(c.phone), text = winText(c, b, o);
      var canBill = !b.billed && access().can_write && c.fee && num(c.fee.total) > 0.5;
      modal({
        title: 'Profit booked', color: c.color, cancel: 'Done', noFocus: true, wide: true,
        extra: canBill ? '<button type="button" class="wd-btn" data-act="m-settle" data-id="' + c.id + '">' + ic('bill') + 'Bill ' + esc(inr(c.fee.total, 0)) + ' commission</button>' : '',
        body: '<div class="wd-cheer">' + confetti() + '<p class="k">' + (fresh ? 'Saved. ' : '') + esc(c.name) + ' · ' + esc(b.symbol) + '</p>' +
            '<p class="big pv">' + esc(signed(b.profit, 0)) + '</p><p class="s">' + esc(pct(b.pct, 1)) + ' in ' + esc(monthsHeld(b.days)) + '</p>' +
            '<div class="wd-stats">' + stat('Sold', esc(qty(b.qty)) + ' at ' + esc(px(b.price)), esc(day(b.date))) + stat('Bought at', esc(px(b.avg_buy)), b.bought ? esc(day(b.bought)) : '') +
            (num(b.share_pct) ? stat('Your ' + num(b.share_pct) + '%', pv(esc(inr(b.commission, 0))), !exact ? 'before the hurdle' : b.billed ? 'already billed' : 'to bill') + stat('Client keeps', pv(esc(inr(b.keeps, 0))), 'of this profit') : '') + '</div></div>' +
          '<div class="wd-wa-opts"><label><input type="checkbox" data-win="fee"' + (exact ? ' checked' : '') + '> Fee and what they keep</label><label><input type="checkbox" data-win="year" checked> Booked this year</label></div>' +
          (exact ? '' : '<p class="wd-note" style="margin:0">This client’s terms have a hurdle or a fixed fee, so their bill is worked out across the period, not sale by sale. The fee line is left out unless you tick it.</p>') +
          '<label class="wd-f"><span>Message to ' + esc(K.firstName(c.name) || 'the client') + ' <em>edit anything before you send it</em></span><textarea name="msg" rows="11" spellcheck="true" data-wa-text>' + esc(text) + '</textarea></label>' +
          '<div class="wd-wa-go"><a class="wd-btn wa" data-win-link href="' + esc(K.waLink(numb, text)) + '" target="_blank" rel="noopener noreferrer">' + ic('wa') + (numb ? 'Send on WhatsApp' : 'Open WhatsApp') + '</a>' +
            '<button type="button" class="wd-btn" data-win-card>' + ic('gift') + 'Share as a picture</button>' +
            '<button type="button" class="wd-btn ghost" data-act="wa-copy">' + ic('copy') + '<span>Copy message</span></button></div>' +
          (numb ? '' : '<p class="wd-note">No phone number on file for this client, so WhatsApp opens for you to pick the chat.</p>'),
        wire: function (form) {
          var ta = form.querySelector('[data-wa-text]'), link = form.querySelector('[data-win-link]');
          function relink() { link.href = K.waLink(numb, ta.value); }
          form.querySelectorAll('[data-win]').forEach(function (cb) {
            cb.addEventListener('change', function () { o[cb.dataset.win] = cb.checked; ta.value = winText(c, b, o); relink(); });
          });
          ta.addEventListener('input', relink);
          link.addEventListener('click', function () { K.track('wealth_win_shared', { via: numb ? 'whatsapp_client' : 'whatsapp' }); });
          form.querySelector('[data-win-card]').addEventListener('click', function () { shareCard(c, b, o, ta.value); });
        }
      });
    }

    /* Called once the book has reloaded after a sale was typed in. */
    function celebrate(clientId, symbol) {
      var c = K.clientById(clientId), rows = (c && c.bookings && c.bookings.rows) || [];
      var b = rows.filter(function (r) { return r.symbol === String(symbol || '').toUpperCase(); })[0];
      if (b && num(b.profit) > 0.5) winModal(c, b, true);
    }

    /* ── After a render, and clicks ─────────────────────────────────────── */

    function after() {
      if (document.querySelector('[data-activity]')) loadActivity();
      if ($('wd-pulse')) loadPulse(false);
    }

    function copyText(btn) {
      var text = btn.dataset.text || '', label = btn.querySelector('span');
      function done(ok) {
        if (label) { var was = label.textContent; label.textContent = ok ? 'Copied ✓' : 'Could not copy'; setTimeout(function () { label.textContent = was === 'Copied ✓' ? 'Copy' : was; }, 2000); }
      }
      if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(text).then(function () { done(true); }, function () { done(false); });
      else {
        try {
          var ta = document.createElement('textarea');
          ta.value = text; ta.style.position = 'fixed'; ta.style.opacity = '0';
          (document.querySelector('#wd-modal') || document.body).appendChild(ta);
          ta.select(); done(document.execCommand('copy')); ta.remove();
        } catch (e) { done(false); }
      }
    }

    function act(el, c) {
      var a = el.dataset.act;
      switch (a) {
        case 'palette': palette(); return;
        case 'desk-share': shareModal(el.dataset.v || 'people'); return;
        case 'desk-mine': K.openDesk(null); return;
        case 'share-tab': SH.tab = el.dataset.v; SH.err = ''; paintShare(); return;
        case 'member-add':
          shareDo(function () { return api('/wealth/share/members', { method: 'POST', body: { email: mval('m_email'), role: mval('m_role') || 'viewer' } }); }, 'Access given.');
          return;
        case 'member-remove':
          shareDo(function () { return api('/wealth/share/members/' + el.dataset.mid, { method: 'DELETE' }); }, 'Access taken away.');
          return;
        case 'transfer-start':
          if (mval('t_confirm').toUpperCase() !== 'MOVE') { SH.err = 'Type MOVE to confirm.'; paintShareErr(); return; }
          shareDo(function () {
            return api('/wealth/share/transfer', { method: 'POST', body: { email: mval('t_email'), confirm_email: mval('t_email2'), keep_role: mval('t_keep'), note: mval('t_note') } });
          }, 'Offered. The desk moves when they accept.');
          return;
        case 'transfer-cancel':
          shareDo(function () { return api('/wealth/share/transfer', { method: 'DELETE' }); }, 'Offer withdrawn. Nothing moved.');
          return;
        case 'offer-accept': offerAccept(el.dataset.tid); return;
        case 'offer-decline': offerDecline(el.dataset.tid); return;
        case 'backup-download': backupDownload(); return;
        case 'restore-run': restoreRun(); return;
        case 'restore-open': restoreFresh(); return;
        case 'copy-text': copyText(el); return;
        case 'leave-desk':
          K.confirmModal('Leave this desk?', 'You will no longer be able to open it. The desk itself, and everything on it, stays as it is. Its owner can let you back in.', 'Leave', function () {
            return api('/wealth/share/leave', { method: 'POST', body: { owner_id: S.desk }, mine: true }).then(function () {
              toast('You have left the desk.');
              K.openDesk(null);
              return false;
            });
          });
          return;
        case 'heat': {
          S.heat = el.dataset.v; K.segOn(el);
          var box = $('wd-heat');
          if (box) box.innerHTML = heatHTML();
          return;
        }
        case 'layout': {
          S.layout = el.dataset.v;
          var g = $('wd-cardgrid');
          if (g) g.className = S.layout === 'table' ? 'wd-ctable' : 'wd-cards';
          document.querySelectorAll('[data-act=layout]').forEach(function (b) { var on = b.dataset.v === S.layout; b.classList.toggle('on', on); b.setAttribute('aria-pressed', on); });
          K.repaintCards();
          return;
        }
        case 'xray': xrayModal(el.dataset.sym); return;
        case 'idea-call': { closeModal(); K.recModal(null); var f = document.querySelector('#wd-modal [name=symbol]'); if (f) { f.value = el.dataset.sym; f.dispatchEvent(new Event('input', { bubbles: true })); } return; }
        case 'harvest-tell': harvestTell(el.dataset.id); return;
        case 'pulse-retry': PU.err = ''; loadPulse(true); var pb = $('wd-pulse'); if (pb) pb.innerHTML = pulseBody(); return;
        case 'client-update': closeModal(); if (c) updateModal(c); return;
        case 'win': { var wb = c && findBooking(c, el.dataset.key); if (wb) winModal(c, wb, false); return; }
        case 'bill-pick': billPick(); return;
        case 'basis': if (el.dataset.v !== ((S.book.totals || {}).basis)) basisSwitch(el.dataset.v); return;
        case 'goal': closeModal(); if (c) goalModal(c); return;
        case 'goal-clear':
          if (!c) return;
          api('/wealth/clients/' + c.id, { method: 'PUT', body: { goal: null } }).then(function () { closeModal(); return K.reload('Goal removed.'); })
            .catch(function (e) { toast(e.message, !e.demo); if (e.demo) closeModal(); });
          return;
      }
    }

    function paintShareErr() {
      var err = document.querySelector('#wd-modal .wd-err');
      if (err) err.textContent = SH.err || '';
    }

    document.addEventListener('change', function (e) {
      var t = e.target;
      if (!t || !t.closest) return;
      if (t.dataset && t.dataset.memberRole) {
        shareDo(function () { return api('/wealth/share/members/' + t.dataset.memberRole, { method: 'PUT', body: { role: t.value } }); }, 'Access changed.');
      } else if (t.id === 'wd-restore-file') {
        readBackup(t.files[0]).then(function (doc) {
          SH.file = { doc: doc, clients: doc.clients.length, label: ((doc.desk || {}).display_name || 'A desk') + ': ' + countsLine(doc.counts || { clients: doc.clients.length }) };
          SH.err = ''; paintShare();
        }).catch(function (x) { SH.file = null; SH.err = x.message; paintShare(); });
      }
    });
    /* A table row that opens something answers Enter and Space like a button. */
    document.addEventListener('keydown', function (e) {
      if ((e.key === 'Enter' || e.key === ' ') && e.target && e.target.classList && e.target.classList.contains('wd-rowgo')) {
        e.preventDefault();
        e.target.click();
      }
    });

    return { banners: banners, deskPicker: deskPicker, modKey: modKey, insightsView: insightsView, briefRow: briefRow, heatPanel: heatPanel,
      healthBadge: healthBadge, goalLine: goalLine, layoutToggle: layoutToggle, clientTable: clientTable, healthChip: healthChip,
      goalBar: goalBar, goalFields: goalFields, readGoal: readGoal, memberSettings: memberSettings,
      sharingPanel: sharingPanel, activityPanel: activityPanel, after: after, act: act, palette: palette, xrows: xrows, squarify: squarify,
      feesTop: feesTop, bookingsPanel: bookingsPanel, celebrate: celebrate };
  };
})();
