/* Altaha — Wealth desk, the second file.

   WHAT IS HERE
   Everything the desk does beyond keeping the book (wealth.js keeps the book):

   · INSIGHTS (#insights): the book's health out of 100 with its six parts,
     the risk it carries and each client's risk beside their profile, where
     the growth came from, who the revenue depends on, every stock across
     every client (the X-ray), and the tax centre.
   · A CLIENT'S HEALTH AND TAX TABS, and their goal.
   · THE MORNING BRIEF, what is coming up, and the heat map on the overview.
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

    var TAX_NOTE = 'An estimate for planning. Listed shares on FIFO lots, at the rates in force from 23 July 2024: 20% short-term, 12.5% long-term above ₹1,25,000 a year, before surcharge and cess. Their chartered accountant has the last word.';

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

    function healthBadge(c) {
      var h = c.health;
      if (!h || c.status === 'closed') return '';
      return '<span class="wd-hb ' + grade(h.score) + '" title="Portfolio health ' + h.score + ' of 100 · ' + esc(h.grade) + '">' + h.score + '</span>';
    }

    function healthChip(c) {
      var h = c.health;
      if (!h) return '';
      return '<button type="button" class="wd-chip dark wd-hchip ' + grade(h.score) + '" data-ctab="analysis" title="Open the health check">' + ic('pulse') + 'Health ' + h.score + ' · ' + esc(h.grade) + '</button>';
    }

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

    var CAL_ICON = { fee: 'bill', tax: 'clock', goal: 'flag', fy: 'cal' };

    /* A folded-away explanation: the working is one tap off, not on the page. */
    function how(text) {
      return '<details class="wd-howto"><summary>' + ic('spark') + 'How this is worked out</summary><p>' + text + '</p></details>';
    }

    function glanceTile(go, cls, label, big, sub, art) {
      return '<button type="button" class="wd-gt ' + cls + ' wd-rise" data-go="' + go + '">' + (art || '') +
        '<span class="k">' + label + '</span><b class="pv">' + big + '</b><span class="s">' + sub + '</span></button>';
    }

    function briefRow() {
      var i = ins();
      if (!i || !S.book || !live().length) return '';
      var t = S.book.totals, h = i.health, bk = i.booked || {}, mv = i.movers || {};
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
        (h ? glanceTile('insights/health', 'ring', 'Book health', h.score + '<small> / 100</small>', esc(h.grade), ring(h.score, 'sm')) : '');
      var cal = (i.calendar || []).slice(0, 3).map(function (e) {
        var p = String(e.date).split('-');
        return '<li><button type="button" class="wd-cal" data-go="' + (e.client_id ? 'client/' + e.client_id + (e.kind === 'fee' ? '/fees' : e.kind === 'tax' ? '/tax' : '/analysis') : 'insights/tax') + '">' +
          '<span class="d"><b>' + (+p[2]) + '</b><small>' + MON[+p[1] - 1] + '</small></span>' +
          '<span class="t"><span class="pv">' + esc(e.kind === 'fee' ? e.name + ': period ends' : e.kind === 'tax' ? e.name + ': a lot turns long-term' : e.kind === 'goal' ? e.name + ': goal due' : 'Financial year ends') + '</span>' +
          '<small>' + ic(CAL_ICON[e.kind] || 'cal') + (e.days === 0 ? 'Today' : e.days === 1 ? 'Tomorrow' : 'In ' + e.days + ' days') + '</small></span></button></li>';
      }).join('');
      return '<div class="wd-glance">' + tiles + '</div>' +
        (cal ? '<div class="wd-panel wd-next"><h3><span>' + ic('cal') + 'Coming up</span></h3><ul class="wd-cals">' + cal + '</ul></div>' : '');
    }

    /* Every stock on the desk, added up across clients. */
    function xrows() {
      var by = {}, aum = num(S.book && S.book.totals && S.book.totals.aum);
      live().forEach(function (c) {
        (c.holdings || []).forEach(function (h) {
          var r = by[h.symbol] || (by[h.symbol] = { symbol: h.symbol, name: h.name, sector: h.sector, score: h.score, ltp: h.ltp,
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

    /* The six parts of a health score as a web: full marks reach the rim. */
    function radar(parts) {
      var n = parts.length, cx = 160, cy = 122, R = 78;
      if (n < 3) return '';
      function pt(i, f) { var a = -Math.PI / 2 + i * 2 * Math.PI / n; return [cx + R * f * Math.cos(a), cy + R * f * Math.sin(a)]; }
      function poly(f) { return parts.map(function (_, i) { var p = pt(i, f); return p[0].toFixed(1) + ',' + p[1].toFixed(1); }).join(' '); }
      var shape = parts.map(function (p, i) { var q = pt(i, Math.max(0.06, p.max ? num(p.got) / p.max : 0)); return q[0].toFixed(1) + ',' + q[1].toFixed(1); }).join(' ');
      return '<svg class="wd-radar" viewBox="0 0 320 244" role="img" aria-label="' + esc(parts.map(function (p) { return p.label + ' ' + (Math.round(num(p.got) * 10) / 10) + ' of ' + p.max; }).join(', ')) + '">' +
        [1, 0.66, 0.33].map(function (f) { return '<polygon class="g" points="' + poly(f) + '"/>'; }).join('') +
        parts.map(function (_, i) { var p = pt(i, 1); return '<line class="g" x1="' + cx + '" y1="' + cy + '" x2="' + p[0].toFixed(1) + '" y2="' + p[1].toFixed(1) + '"/>'; }).join('') +
        '<polygon class="s" points="' + shape + '"/>' +
        parts.map(function (p, i) {
          var q = pt(i, Math.max(0.06, p.max ? num(p.got) / p.max : 0)), l = pt(i, 1.24), f = p.max ? num(p.got) / p.max : 0;
          var anchor = Math.abs(l[0] - cx) < 8 ? 'middle' : l[0] > cx ? 'start' : 'end';
          return '<circle class="d ' + (f >= 0.65 ? 'g' : f >= 0.45 ? 'f' : 'p') + '" cx="' + q[0].toFixed(1) + '" cy="' + q[1].toFixed(1) + '" r="4"><title>' + esc(p.label + ': ' + (p.note || '')) + '</title></circle>' +
            '<text class="l" x="' + l[0].toFixed(1) + '" y="' + (l[1] + 2).toFixed(1) + '" text-anchor="' + anchor + '">' + esc(p.label) + '</text>' +
            '<text class="v" x="' + l[0].toFixed(1) + '" y="' + (l[1] + 15).toFixed(1) + '" text-anchor="' + anchor + '">' + Math.round(100 * f) + '%</text>';
        }).join('') + '</svg>';
    }

    /* A half-dial: calm on the left, wild on the right, a needle for where
       this portfolio sits. `vol` is yearly swings in per cent. */
    function gauge(vol, level, cls) {
      var cx = 110, cy = 104, R = 82, has = finite(vol);
      function at(deg) { var a = Math.PI * (1 + deg / 180); return [cx + R * Math.cos(a), cy + R * Math.sin(a)]; }
      function arc(d0, d1, k) { var a = at(d0), b = at(d1); return '<path class="z ' + k + '" d="M' + a[0].toFixed(1) + ' ' + a[1].toFixed(1) + ' A' + R + ' ' + R + ' 0 0 1 ' + b[0].toFixed(1) + ' ' + b[1].toFixed(1) + '"/>'; }
      // 0-12% low, 12-20% medium, 20-32% and beyond high: 180 degrees in all.
      var deg = !has ? 0 : vol <= 12 ? vol / 12 * 66 : vol <= 20 ? 66 + (vol - 12) / 8 * 54 : 120 + Math.min(1, (vol - 20) / 12) * 60;
      var word = level === 3 ? 'High' : level === 2 ? 'Medium' : level === 1 ? 'Low' : '—';
      return '<div class="wd-gauge ' + (cls || '') + '" role="img" aria-label="' + esc(has ? word + ' risk, ' + num(vol).toFixed(1) + '% yearly swings' : 'Risk not measured yet') + '">' +
        '<svg viewBox="0 0 220 118" aria-hidden="true">' + arc(0, 64, 'g') + arc(68, 118, 'f') + arc(122, 180, 'p') +
        (has ? '<g class="n" style="--deg:' + deg.toFixed(1) + 'deg"><line x1="' + cx + '" y1="' + cy + '" x2="' + (cx - R + 16) + '" y2="' + cy + '"/></g>' : '') +
        '<circle class="hub" cx="' + cx + '" cy="' + cy + '" r="6"/></svg>' +
        '<span><b>' + word + '</b><small>' + (has ? num(vol).toFixed(1) + '% yearly swings' : 'not measured yet') + '</small></span></div>';
    }

    function partsHTML(h) {
      return '<ol class="wd-parts">' + (h.parts || []).map(function (p, n) {
        var f = p.max ? 100 * num(p.got) / p.max : 0;
        return '<li title="' + esc(p.note || '') + '"><div class="h"><b>' + esc(p.label) + '</b><span>' + esc(p.value || '') + '</span><em>' + (Math.round(num(p.got) * 10) / 10) + '<small> / ' + p.max + '</small></em></div>' +
          '<div class="wd-track ' + (f >= 65 ? 'g' : f >= 45 ? 'f' : 'p') + '"><i style="width:' + f.toFixed(1) + '%;--i:' + n + '"></i></div></li>';
      }).join('') + '</ol>';
    }

    function stat(label, value, sub, cls) {
      return '<div class="wd-stat"><small>' + esc(label) + '</small><b class="' + (cls || '') + '">' + value + '</b><span>' + sub + '</span></div>';
    }

    function riskStats(r, c) {
      if (!r) return '';
      return '<div class="wd-stats">' +
        stat('Deepest fall', esc(pct(r.max_dd_pct, 1)), r.max_dd_on ? 'by ' + esc(dshort(r.max_dd_on)) : 'from its peak', num(r.max_dd_pct) < -0.05 ? 'dn' : '') +
        stat('Worst day', esc(pct(r.worst.pct, 2)), pv(esc(signed(r.worst.amount, 0))), 'dn') +
        stat('Best day', esc(pct(r.best.pct, 2)), pv(esc(signed(r.best.amount, 0))), 'up') +
        (c ? stat('Largest stock', finite(c.top1_pct) ? num(c.top1_pct).toFixed(0) + '%' : '—', 'top five ' + (finite(c.top5_pct) ? num(c.top5_pct).toFixed(0) + '%' : '—')) : '') +
        '</div>';
    }

    var RISK_HOW = 'Risk is measured on today’s holdings, walked back over the last thirty sessions, so money added or taken out is not counted as a gain or a loss. Low is yearly swings under 12%, medium under 20%, high above that; one stock over 35% of a portfolio lifts it a notch. Thirty sessions is a short ruler: a prompt to look, not a verdict.';
    var HEALTH_HOW = 'Six things a manager would check by hand: how many names really carry the portfolio (25), the largest holding (20), the value-weighted Altaha Score of what is held (20), the largest sector (15), idle cash (10) and the recent fall from its peak (10). Hover a part for its reading. A score, not advice.';

    var FIT = { above: ['Runs hot', 'warn'], below: ['Calmer', ''], match: ['In line', 'ok'] };

    function fitChip(f) {
      if (!f || !f.fit) return '<span class="wd-muted">Not measured yet</span>';
      var w = FIT[f.fit] || ['', ''];
      return '<span class="wd-chip ' + w[1] + '">' + esc(w[0]) + '</span>';
    }

    function levelOf(r) { return !r || !finite(r.vol_pct) ? null : r.vol_pct < 12 ? 1 : r.vol_pct < 20 ? 2 : 3; }

    function healthTab(i) {
      var h = i.health, html = '';
      if (!h) {
        return '<div class="wd-empty"><h3>Nothing to measure yet</h3><p>Add what your clients hold and every portfolio is scored out of 100.</p></div>';
      }
      html += '<div class="wd-trio3"><div class="wd-panel wd-rise wd-scorecard"><h3>Book health</h3>' + ring(h.score, 'xl') +
          '<p class="wd-verdict ' + grade(h.score) + '">' + esc(h.grade) + '</p><p class="wd-lede">Weakest: <b>' + esc(h.weakest.label.toLowerCase()) + '</b></p></div>' +
        '<div class="wd-panel wd-rise" style="--i:1"><h3>What it is made of</h3>' + radar(h.parts || []) + '</div>' +
        '<div class="wd-panel wd-rise wd-scorecard" style="--i:2"><h3>Risk carried</h3>' + gauge(i.risk && i.risk.vol_pct, levelOf(i.risk), 'lg') + riskStats(i.risk, i.concentration) + '</div></div>';
      html += '<div class="wd-panel wd-rise" style="--i:3;margin-top:16px"><h3>The six parts</h3>' + partsHTML(h) + how(HEALTH_HOW) + '</div>';

      var hot = (i.suitability || []).filter(function (s) { return s.fit === 'above'; }).length;
      var cards = (i.suitability || []).map(function (s, n) {
        return '<button type="button" class="wd-fitcard c-' + esc(s.color) + ' wd-rise' + (s.fit === 'above' ? ' hot' : '') + '" style="--i:' + n + '" data-go="client/' + s.id + '/analysis">' +
          '<span class="top">' + av(s) + '<span class="n"><b class="pv">' + esc(s.name) + '</b><small><span>' + esc(s.profile || '') + '</span> profile</small></span>' + fitChip(s) + '</span>' +
          '<span class="mid">' + (finite(s.health) ? ring(s.health, 'sm') : '') + gauge(s.vol_pct, s.level, 'sm') + '</span></button>';
      }).join('');
      html += '<div class="wd-sec"><div><h2>Client by client</h2><p>' +
        (hot ? '<b>' + plural(hot, 'portfolio') + ' ' + (hot === 1 ? 'runs' : 'run') + ' hotter than the client’s profile.</b>' : 'Nobody runs hotter than their profile.') + '</p></div></div>' +
        (cards ? '<div class="wd-fitgrid">' + cards + '</div>' : '<div class="wd-empty"><p style="margin:0">No client holds anything yet.</p></div>') + how(RISK_HOW);

      var q = i.quality || {};
      if ((q.weak || []).length) {
        html += '<div class="wd-panel" style="margin-top:16px"><h3>Weakest names held <small>Altaha Score under 40</small></h3><div class="wd-bars">' + q.weak.map(function (w) {
          return '<div class="wd-barrow"><div class="nm">' + logo(w.symbol, 'sm') + '<b><a href="stock.html?ticker=' + encodeURIComponent(w.symbol) + '">' + esc(w.symbol) + '</a></b><small>' + plural(num(w.holders), 'client') + '</small></div>' +
            '<div></div><div class="v pv">' + esc(short(w.value)) + '<small>score ' + Math.round(num(w.score)) + '</small></div></div>';
        }).join('') + '</div></div>';
      }
      return html;
    }

    function flowBars(months) {
      var max = 0;
      months.forEach(function (m) { max = Math.max(max, num(m.inflow), num(m.outflow)); });
      if (max <= 0) return '<div class="wd-empty" style="padding:22px"><p style="margin:0">No money has moved in or out in the last twelve months.</p></div>';
      var outs = months.some(function (m) { return num(m.outflow) > 0.5; });
      return '<div class="wd-flows' + (outs ? '' : ' noout') + '" role="img" aria-label="Money in and out, last twelve months">' + months.map(function (m, n) {
        return '<div class="wd-flow" title="' + esc(K.monthLabel(m.month) + ': in ' + inr(m.inflow, 0) + ', out ' + inr(m.outflow, 0)) + '">' +
          '<span class="in"><i style="height:' + (100 * num(m.inflow) / max).toFixed(1) + '%;--i:' + n + '"></i></span>' +
          '<span class="out"><i style="height:' + (100 * num(m.outflow) / max).toFixed(1) + '%;--i:' + n + '"></i></span>' +
          '<small>' + K.monthLabel(m.month) + '</small></div>';
      }).join('') + '</div><div class="wd-key"><span><i style="background:var(--chart-3)"></i>Money in</span><span><i style="background:var(--chart-6)"></i>Money out</span></div>';
    }

    /* What made money pulls right, what cost money pulls left, on one scale. */
    function tug(winners, losers) {
      var rows = winners.concat(losers);
      if (!rows.length) return '<p class="wd-muted" style="margin:0">Nothing has made or lost money yet.</p>';
      var max = Math.max.apply(null, rows.map(function (x) { return Math.abs(num(x.pnl)); })) || 1;
      return '<div class="wd-tug">' + rows.map(function (x, n) {
        var w = (100 * Math.abs(num(x.pnl)) / max).toFixed(1), up = num(x.pnl) >= 0;
        return '<button type="button" class="row" data-act="xray" data-sym="' + esc(x.symbol) + '"' + (x.held === false ? ' disabled' : '') + '>' +
          '<span class="l">' + (up ? '' : '<b class="pv dn">' + esc(short(x.pnl)) + '</b><i class="d" style="width:' + w + '%;--i:' + n + '"></i>') + '</span>' +
          '<span class="m">' + esc(x.symbol) + '</span>' +
          '<span class="r">' + (up ? '<i class="u" style="width:' + w + '%;--i:' + n + '"></i><b class="pv up">' + esc(short(x.pnl)) + '</b>' : '') + '</span></button>';
      }).join('') + '</div>';
    }

    function growthTab(i) {
      var g = i.growth || {}, r = i.revenue || {}, a = i.attribution || {};
      var cap = Math.max(0, num(g.capital)), prof = num(g.profit);
      var html = '<div class="wd-grid2"><div class="wd-panel wd-rise"><h3>Where the book came from</h3>' +
        K.donut([{ label: 'Clients put in', value: cap, color: 'var(--chart-5)' }, { label: prof >= 0 ? 'It has earned' : 'It has lost', value: Math.abs(prof), color: prof >= 0 ? 'var(--gain)' : 'var(--loss)' }], short(g.aum), 'the book today') +
        '<div class="wd-bridge"><div><small>Put in</small><b class="pv">' + esc(short(g.capital)) + '</b></div>' +
          '<div><small>' + (prof >= 0 ? 'Earned' : 'Lost') + '</small><b class="pv ' + (prof >= 0 ? 'up' : 'dn') + '">' + esc(short(Math.abs(prof))) + '</b></div>' +
          '<div><small>New money, 12 months</small><b class="pv">' + esc(short(g.net_12m)) + '</b></div></div></div>' +
        '<div class="wd-panel wd-rise" style="--i:1"><h3>New money, month by month</h3>' + flowBars(g.months || []) + '</div></div>';

      html += '<div class="wd-panel wd-rise" style="--i:2"><h3>What made money, and what cost it <small>' + pv(esc(signed(num(a.made) + num(a.lost), 0))) + ' in all</small></h3>' +
        tug(a.winners || [], a.losers || []) + how('Profit on paper and booked, for every stock across every client, since each was bought. Dividends and charges are not in it. Tap a stock for who holds it.') + '</div>';

      var by = (r.by_client || []).filter(function (x) { return num(x.accrued) + num(x.billed_12m) > 0.5; });
      html += '<div class="wd-sec"><div><h2>Your revenue</h2></div><button type="button" class="wd-btn" data-go="fees">Commission ›</button></div>' +
        '<div class="wd-kpis four">' +
          kpi('Run-rate', pv(esc(short(r.run_rate))), 'a year, at this pace', 'coins', 'c-gold', 0) +
          kpi('Fee yield', finite(r.yield_pct) ? num(r.yield_pct).toFixed(2) + '%' : '—', 'of the book, a year', 'up', 'c-green', 1) +
          kpi('Per client', pv(esc(short(r.per_client))), 'average, a year', 'users', 'c-blue', 2) +
          kpi('Top three clients', finite(r.top3_pct) ? Math.round(r.top3_pct) + '%' : '—', 'of your revenue', 'alert', 'c-rose', 3) + '</div>';
      if (by.length) {
        html += '<div class="wd-panel"><h3>Who it comes from <small>billed in twelve months, plus what is accruing</small></h3>' +
          '<div class="wd-revbar" role="img" aria-label="Share of revenue by client">' + by.map(function (x, n) {
            return '<i class="c-' + esc(x.color) + '" style="flex:' + Math.max(0.5, num(x.share_pct)).toFixed(1) + ';--i:' + n + '" title="' + esc(x.name + ': ' + Math.round(num(x.share_pct)) + '%') + '"></i>';
          }).join('') + '</div><div class="wd-revlist">' + by.map(function (x) {
            return '<button type="button" class="c-' + esc(x.color) + '" data-go="client/' + x.id + '/fees"><i></i><span class="pv">' + esc(x.name) + '</span><b>' + Math.round(num(x.share_pct)) + '%</b>' +
              '<small class="pv">' + esc(short(num(x.accrued) + num(x.billed_12m))) + '</small></button>';
          }).join('') + '</div>' + how('The run-rate is this period’s accrual stretched to a year. A profit share is earned in good quarters and not in bad ones, so it is a pace, never a forecast.') + '</div>';
      }
      return html;
    }

    function xrayTable() {
      var q = S.xq.trim().toLowerCase();
      var rows = xrows().filter(function (r) {
        return !q || [r.symbol, r.name, r.sector].concat(r.holders.map(function (h) { return h.name; })).join(' ').toLowerCase().indexOf(q) >= 0;
      });
      var key = { value: function (r) { return -r.value; }, clients: function (r) { return -r.holders.length; }, pnl: function (r) { return -num(r.pnl_pct); },
                  today: function (r) { return -num(r.change_pct); }, score: function (r) { return -num(r.score); },
                  name: function (r) { return r.symbol; } }[S.xsort] || function (r) { return -r.value; };
      rows.sort(function (a, b) { var x = key(a), y = key(b); return x < y ? -1 : x > y ? 1 : 0; });
      if (!rows.length) return '<div class="wd-empty"><p style="margin:0">No stock matches that.</p></div>';
      var n = live().filter(function (c) { return (c.holdings || []).length; }).length;
      return '<div class="wd-table-wrap"><table class="wd-table wd-xray"><thead><tr><th scope="col">Stock</th><th scope="col">Held by</th><th scope="col">Shares</th><th scope="col">Avg cost</th>' +
        '<th scope="col">Price</th><th scope="col">Value</th><th scope="col">Of the book</th><th scope="col">P&amp;L</th></tr></thead><tbody>' + rows.map(function (r) {
          var who = r.holders.slice(0, 4).map(function (h) { return '<span class="wd-av sm c-' + esc(h.color) + '" title="' + esc(h.name) + '">' + esc(initials(h.name)) + '</span>'; }).join('');
          return '<tr class="wd-rowgo" data-act="xray" data-sym="' + esc(r.symbol) + '" tabindex="0" role="button" aria-label="Who holds ' + esc(r.symbol) + '">' +
            '<td class="wd-sym"><div class="wd-symrow">' + logo(r.symbol) + '<div style="min-width:0"><b>' + esc(r.symbol) + '</b>' + K.scoreChip(r.score) + '<small>' + esc(r.name || r.sector || '') + '</small></div></div></td>' +
            '<td><span class="wd-stack">' + who + '</span><small>' + r.holders.length + ' of ' + n + '</small></td>' +
            '<td>' + esc(qty(r.qty)) + '</td><td>' + esc(px(r.avg)) + '</td>' +
            '<td>' + (finite(r.ltp) ? esc(px(r.ltp)) + '<small class="' + tone(r.change_pct) + '">' + esc(pct(r.change_pct)) + '</small>' : '<span class="wd-muted">no price</span>') + '</td>' +
            '<td class="pv">' + esc(inr(r.value, 0)) + '</td>' +
            '<td><span class="wd-w" style="--w:' + Math.min(100, num(r.weight) * 3).toFixed(1) + '%"><i></i>' + (finite(r.weight) ? r.weight.toFixed(1) + '%' : '—') + '</span></td>' +
            '<td class="' + tone(r.pnl) + '"><span class="pv">' + esc(signed(r.pnl, 0)) + '</span><small class="' + tone(r.pnl) + '">' + esc(pct(r.pnl_pct, 1)) + '</small></td></tr>';
        }).join('') + '</tbody></table></div>';
    }

    function xrayTab() {
      if (!xrows().length) return '<div class="wd-empty"><h3>Nothing held yet</h3><p>Once clients hold stocks, every one of them is here, added up across the desk.</p></div>';
      return '<div class="wd-panel wd-rise"><h3><span>' + ic('grid') + 'Heat map</span><span class="wd-seg" role="group" aria-label="Colour by">' +
        [['today', 'Today'], ['since', 'Since bought']].map(function (o) {
          return '<button type="button" data-act="heat" data-v="' + o[0] + '" class="' + (S.heat === o[0] ? 'on' : '') + '" aria-pressed="' + (S.heat === o[0]) + '">' + o[1] + '</button>';
        }).join('') + '</span></h3><div id="wd-heat">' + heatHTML() + '</div></div>' +
        '<div class="wd-tools" style="margin-top:16px"><label class="wd-search">' + ic('search') + '<span class="wd-sr">Find a stock</span><input id="wd-xq" type="search" placeholder="Find a stock, a sector or a client who holds it" value="' + esc(S.xq) + '" autocomplete="off"></label>' +
        '<label><span class="wd-sr">Sort</span><select class="wd-select" id="wd-xsort">' +
        [['value', 'Largest'], ['clients', 'Most widely held'], ['pnl', 'Best since bought'], ['today', 'Today'], ['score', 'Altaha Score'], ['name', 'Name']].map(function (o) { return opt(o[0], o[1], S.xsort); }).join('') +
        '</select></label></div><div id="wd-xtable">' + xrayTable() + '</div>';
    }

    function xrayModal(sym) {
      var r = xrows().filter(function (x) { return x.symbol === sym; })[0];
      if (!r) return;
      var n = live().filter(function (c) { return (c.holdings || []).length; }).length;
      var rows = r.holders.map(function (h) {
        return '<tr><td><button type="button" class="wd-link wd-plain" data-go="client/' + h.id + '"><span class="wd-symrow">' + av(h) + '<b class="pv">' + esc(h.name) + '</b></span></button></td>' +
          '<td>' + esc(qty(h.qty)) + '</td><td>' + esc(px(h.avg)) + '</td><td class="pv">' + esc(inr(h.value, 0)) + '</td>' +
          '<td>' + (finite(h.weight) ? num(h.weight).toFixed(1) + '%' : '—') + '</td><td class="' + tone(h.pnl) + '">' + esc(pct(h.pnl_pct, 1)) + '</td></tr>';
      }).join('');
      var others = live().filter(function (c) { return (c.holdings || []).length && !r.holders.some(function (h) { return h.id === c.id; }); });
      modal({
        title: esc(sym), wide: true, cancel: 'Done', noFocus: true,
        sub: esc((r.name || '') + (r.sector ? ' · ' + r.sector : '')),
        extra: (access().can_write ? '<button type="button" class="wd-btn" data-act="xray-call" data-sym="' + esc(sym) + '">' + ic('call') + 'New call on ' + esc(sym) + '</button>' : '') +
          '<a class="wd-btn ghost" href="stock.html?ticker=' + encodeURIComponent(sym) + '">' + ic('trade') + 'Stock page</a>',
        body: '<div class="wd-stats three">' + stat('On the desk', pv(esc(short(r.value))), (finite(r.weight) ? r.weight.toFixed(1) + '% of the book' : '')) +
          stat('Held by', r.holders.length + ' of ' + n, 'clients with holdings') +
          stat('Since bought', esc(pct(r.pnl_pct, 1)), pv(esc(signed(r.pnl, 0))) + ' · avg ' + esc(px(r.avg)), tone(r.pnl) === 'dn' ? 'dn' : tone(r.pnl) === 'up' ? 'up' : '') + '</div>' +
          '<div class="wd-table-wrap" style="margin-top:14px"><table class="wd-table"><thead><tr><th scope="col">Client</th><th scope="col">Shares</th><th scope="col">Avg cost</th><th scope="col">Value</th>' +
          '<th scope="col">Of their portfolio</th><th scope="col">P&amp;L</th></tr></thead><tbody>' + rows + '</tbody></table></div>' +
          (others.length ? '<p class="wd-note">Not held by ' + others.slice(0, 6).map(function (c) { return '<span class="pv">' + esc(c.name) + '</span>'; }).join(', ') + (others.length > 6 ? ' and ' + (others.length - 6) + ' more' : '') + '.</p>' : '')
      });
    }

    function taxCentre(i) {
      var t = i.tax || {}, rows = t.clients || [];
      var html = '<div class="wd-hero c-gold wd-rise" style="grid-template-columns:minmax(0,1fr)"><div><p class="wd-hero-k">Tax centre · ' + esc(t.fy || '') + '</p>' +
        '<p class="wd-big pv">' + esc(inr(t.est_tax, 0)) + '<small>estimated tax so far · ' + plural(num(t.days_left), 'day') + ' left</small></p></div>' +
        '<div class="wd-trio"><div><small>Short-term booked</small><b class="pv">' + esc(signed(t.short, 0)) + '</b><span>taxed at 20%</span></div>' +
        '<div><small>Long-term booked</small><b class="pv">' + esc(signed(t.long, 0)) + '</b><span>12.5% above ₹1.25 L a client</span></div>' +
        '<div class="gold"><small>Losses worth booking</small><b class="pv">' + esc(inr(t.harvest_total, 0)) + '</b><span>' +
          (num(t.harvest_saving) > 0.5 ? 'would save about ' + pv(esc(short(t.harvest_saving))) + ' this year' : 'nothing to set them against yet') + '</span></div></div></div>';
      html += '<div class="wd-kpis four">' +
        kpi('Tax-free room', pv(esc(short(t.tax_free_room))), 'long-term gains that fit the exemption', 'gift', 'c-green', 0) +
        kpi('Turning long-term', num(t.turning), 'lots, in the next sixty days', 'clock', 'c-blue', 1) +
        kpi('Clients with sales', rows.filter(function (r) { return Math.abs(num(r.short)) + Math.abs(num(r.long)) > 0.5; }).length, 'this financial year', 'users', 'c-violet', 2) +
        kpi('Year ends', esc(dshort(t.fy_end)), plural(num(t.days_left), 'day') + ' left', 'cal', 'c-gold', 3) + '</div>';
      var body = rows.map(function (r) {
        return '<tr><td><button type="button" class="wd-link wd-plain" data-go="client/' + r.id + '/tax"><span class="wd-symrow">' + av(r) + '<b class="pv">' + esc(r.name) + '</b></span></button></td>' +
          '<td class="pv ' + tone(r.short) + '">' + esc(signed(r.short, 0)) + '</td><td class="pv ' + tone(r.long) + '">' + esc(signed(r.long, 0)) + '</td>' +
          '<td class="pv"><b>' + esc(inr(r.est_tax, 0)) + '</b></td><td class="pv">' + esc(inr(r.harvest_total, 0)) + (num(r.harvest_saving) > 0.5 ? '<small>saves ' + esc(short(r.harvest_saving)) + '</small>' : '') + '</td>' +
          '<td class="pv">' + esc(inr(r.tax_free_room, 0)) + '</td><td>' + (r.turning ? '<span class="wd-chip gold">' + plural(r.turning, 'lot') + '</span>' : '<span class="wd-muted">—</span>') + '</td></tr>';
      }).join('');
      html += '<div class="wd-sec"><div><h2>By client</h2></div>' +
        '<button type="button" class="wd-btn" data-act="export" data-what="gains">' + ic('download') + 'Capital gains CSV</button></div>' +
        (body ? '<div class="wd-table-wrap"><table class="wd-table"><thead><tr><th scope="col">Client</th><th scope="col">Short-term</th><th scope="col">Long-term</th><th scope="col">Est. tax</th>' +
          '<th scope="col">Losses to book</th><th scope="col">Tax-free room</th><th scope="col">Turning long-term</th></tr></thead><tbody>' + body + '</tbody></table></div>' :
          '<div class="wd-empty"><p style="margin:0">No client has sold anything this financial year, and nothing is at a loss or about to turn long-term.</p></div>') +
        how(esc(t.note || TAX_NOTE));
      return html;
    }

    var ITAB = [['health', 'Health and risk'], ['growth', 'Growth and revenue'], ['xray', 'Stock X-ray'], ['tax', 'Tax centre']];

    function insightsView() {
      var i = ins();
      if (!i) return '<div class="wd-empty"><p style="margin:0">Insights arrive with the next refresh of the book.</p></div>';
      var body = S.itab === 'growth' ? growthTab(i) : S.itab === 'xray' ? xrayTab() : S.itab === 'tax' ? taxCentre(i) : healthTab(i);
      return '<div class="wd-tools" style="margin-top:4px"><div class="wd-seg" role="tablist" aria-label="Insights">' + ITAB.map(function (t) {
          return '<button type="button" role="tab" aria-selected="' + (S.itab === t[0]) + '" data-go="insights/' + t[0] + '" class="' + (S.itab === t[0] ? 'on' : '') + '">' + t[1] + '</button>';
        }).join('') + '</div></div>' + body;
    }

    /* ── A client: health, and tax ──────────────────────────────────────── */

    function analysisTab(c) {
      var h = c.health;
      if (!h) {
        return '<div class="wd-empty"><h3>Nothing to measure yet</h3><p>Once this client holds something, the portfolio is scored out of 100.</p>' +
          '<button type="button" class="wd-btn primary" data-act="add-stocks" data-id="' + c.id + '">' + ic('plus') + 'Add stocks</button></div>' + goalPanel(c);
      }
      var f = c.risk_fit || {};
      var moved = (c.holdings || []).map(function (x) { return { symbol: x.symbol, pnl: num(x.pnl) + num(x.realised), held: true }; })
        .concat((c.closed || []).filter(function (x) { return !x.held; }).map(function (x) { return { symbol: x.symbol, pnl: num(x.pnl), held: false }; }));
      var win = moved.filter(function (x) { return x.pnl > 0.5; }).sort(function (a, b) { return b.pnl - a.pnl; }).slice(0, 5);
      var lose = moved.filter(function (x) { return x.pnl < -0.5; }).sort(function (a, b) { return a.pnl - b.pnl; }).slice(0, 4);
      return '<div class="wd-trio3"><div class="wd-panel wd-scorecard"><h3>Health</h3>' + ring(h.score, 'xl') +
          '<p class="wd-verdict ' + grade(h.score) + '">' + esc(h.grade) + '</p><p class="wd-lede">Weakest: <b>' + esc(h.weakest.label.toLowerCase()) + '</b></p></div>' +
        '<div class="wd-panel"><h3>What it is made of</h3>' + radar(h.parts || []) + '</div>' +
        '<div class="wd-panel wd-scorecard"><h3>Risk ' + fitChip(f) + '</h3>' + gauge(c.risk_now && c.risk_now.vol_pct, f.level, 'lg') +
          '<p class="wd-lede">' + (/^[aeiou]/.test(c.risk || '') ? 'An' : 'A') + ' <b>' + esc(c.risk) + '</b> client</p>' + riskStats(c.risk_now, c.concentration) + '</div></div>' +
        '<div class="wd-grid2" style="margin-top:16px"><div class="wd-panel"><h3>What made money, and what cost it</h3>' + tug(win, lose) + '</div>' + goalPanel(c) + '</div>' +
        how(HEALTH_HOW + ' ' + RISK_HOW + ' Both are your own working: a client looking at their portfolio does not see them.');
    }

    function goalPanel(c) {
      var g = c.goal_view;
      if (!g) {
        return '<div class="wd-panel"><h3>Goal</h3><p class="wd-lede" style="margin:0 0 12px">A target and a date to measure this portfolio against.</p>' +
          '<button type="button" class="wd-btn" data-act="goal" data-id="' + c.id + '">' + ic('flag') + 'Set a goal</button></div>';
      }
      return '<div class="wd-panel"><h3>Goal <small>' + esc(g.name) + '</small></h3>' + goalBar(c) +
        '<div class="wd-stats three" style="margin-top:12px">' + stat('Target', pv(esc(short(g.amount))), 'by ' + esc(day(g.by))) +
        stat('Still to go', pv(esc(short(g.gap))), g.days_left > 0 ? plural(Math.round(g.days_left / 30.4), 'month') + ' left' : 'date passed') +
        stat('Needs', finite(g.need_pct) ? num(g.need_pct).toFixed(1) + '%' : '—', 'a year, with nothing added') + '</div>' +
        (num(g.monthly) > 0.5 ? how('Or about ' + pv(esc(inr(g.monthly, 0))) + ' added each month, assuming ' + num(g.assumed_pct) + '% a year. An assumption, not a promise.') : '') + '</div>';
    }

    function taxTab(c, ro) {
      var t = c.tax;
      if (!t) return '<div class="wd-empty"><p style="margin:0">Tax figures arrive with the next refresh.</p></div>';
      var steps = (t.steps || []).map(function (s) {
        return '<li class="wd-step' + (s.key === 'total' ? ' total' : '') + (num(s.value) === 0 ? ' zero' : '') + '"><span><b>' + esc(s.label) + '</b><small>' + esc(s.formula) + '</small></span>' +
          '<span class="v pv">' + esc(s.key === 'total' ? inr(s.value) : signed(s.value)) + '</span></li>';
      }).join('');
      var receipt = '<div class="wd-receipt"><div class="wd-due"><div><small>Estimated tax · ' + esc(t.fy) + '</small><b class="pv">' + esc(inr(t.est_tax)) + '</b></div>' +
        '<div style="text-align:right"><span class="wd-chip">' + plural(num(t.days_left), 'day') + ' left in the year</span>' +
        '<div class="wd-muted" style="font-size:var(--fs-small);margin-top:6px">' + plural(num(t.sales), 'lot') + ' sold so far</div></div></div><ol class="wd-steps">' + steps + '</ol></div>';
      var side = '<div class="wd-panel"><h3>Before the year ends</h3><ul class="wd-todo">' +
        (num(t.harvest_total) > 0.5 ? '<li>' + ic('down') + '<span><b class="pv">' + esc(inr(t.harvest_total, 0)) + '</b> of losses could be booked' +
          (num(t.harvest_saving) > 0.5 ? ', taking about <b class="pv">' + esc(inr(t.harvest_saving, 0)) + '</b> off this year’s tax.' : '. There is no gain to set them against yet; a loss booked now can be carried forward for eight years.') + '</span></li>' : '') +
        (num(t.tax_free_room) > 0.5 ? '<li>' + ic('gift') + '<span><b class="pv">' + esc(inr(t.tax_free_room, 0)) + '</b> of long-term gains can be booked with no tax, inside this year’s ₹1,25,000 exemption. Unused, it is lost on ' + esc(dshort(t.fy_end)) + '.</span></li>' : '') +
        ((t.turning || []).length ? '<li>' + ic('clock') + '<span>' + plural(t.turning.length, 'lot') + ' ' + (t.turning.length === 1 ? 'turns' : 'turn') + ' long-term within sixty days. Selling after the date is taxed at 12.5%, not 20%.</span></li>' : '') +
        (num(t.harvest_total) <= 0.5 && num(t.tax_free_room) <= 0.5 && !(t.turning || []).length ? '<li>' + ic('check') + '<span>Nothing to do: no losses to book, no long-term gains open and nothing about to turn long-term.</span></li>' : '') +
        '</ul><p class="wd-note">On paper today: ' + pv(esc(signed(t.unrealised_short, 0))) + ' short-term and ' + pv(esc(signed(t.unrealised_long, 0))) + ' long-term.</p></div>';
      function list(title, sub, rows) { return '<div class="wd-panel"><h3>' + title + ' <small>' + sub + '</small></h3>' + rows + '</div>'; }
      var booked = (t.booked || []).length ? '<div class="wd-bars">' + t.booked.map(function (b) {
        return '<div class="wd-barrow"><div class="nm">' + logo(b.symbol, 'sm') + '<b>' + esc(b.symbol) + '</b><small>' + esc(qty(b.qty)) + ' sold</small></div><div></div>' +
          '<div class="v pv">' + (Math.abs(num(b.short)) > 0.5 ? '<span class="' + tone(b.short) + '">' + esc(signed(b.short, 0)) + '</span> short' : '') +
          (Math.abs(num(b.short)) > 0.5 && Math.abs(num(b.long)) > 0.5 ? ' · ' : '') +
          (Math.abs(num(b.long)) > 0.5 ? '<span class="' + tone(b.long) + '">' + esc(signed(b.long, 0)) + '</span> long' : '') + '</div></div>';
      }).join('') + '</div>' : '<p class="wd-muted" style="margin:0">Nothing sold this financial year.</p>';
      var harvest = (t.harvest || []).length ? '<div class="wd-bars">' + t.harvest.map(function (h) {
        return '<div class="wd-barrow"><div class="nm">' + logo(h.symbol, 'sm') + '<b>' + esc(h.symbol) + '</b><small>' + esc(qty(h.qty)) + ' shares below cost</small></div><div></div>' +
          '<div class="v pv dn">' + esc(inr(-h.loss, 0)) + '<small>' + (num(h.short) > 0.5 && num(h.long) > 0.5 ? 'part short, part long-term' : num(h.long) > 0.5 ? 'long-term' : 'short-term') + '</small></div></div>';
      }).join('') + '</div>' : '<p class="wd-muted" style="margin:0">Nothing held is below what was paid for it.</p>';
      var turning = (t.turning || []).length ? '<div class="wd-bars">' + t.turning.map(function (x) {
        return '<div class="wd-barrow"><div class="nm">' + logo(x.symbol, 'sm') + '<b>' + esc(x.symbol) + '</b><small>' + esc(qty(x.qty)) + ' shares · gain ' + esc(short(x.gain)) + '</small></div><div></div>' +
          '<div class="v">' + esc(day(x.on)) + '<small>in ' + plural(x.days, 'day') + ' · saves ' + pv(esc(short(x.saving))) + '</small></div></div>';
      }).join('') + '</div>' : '<p class="wd-muted" style="margin:0">No lot with a gain turns long-term in the next sixty days.</p>';
      return '<div class="wd-feegrid">' + receipt + side + '</div>' +
        '<div class="wd-grid3" style="margin-top:16px">' + list('Booked this year', esc(t.fy), booked) + list('Losses worth booking', pv(esc(inr(t.harvest_total, 0))), harvest) +
        list('Turning long-term', 'next sixty days', turning) + '</div>' +
        (ro ? '' : '<div class="wd-acts"><button type="button" class="wd-btn" data-act="export" data-what="gains">' + ic('download') + 'Capital gains CSV, every client</button></div>') +
        how(esc((ins() && ins().tax && ins().tax.note) || TAX_NOTE));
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
        '<th scope="col">Today</th><th scope="col">Health</th><th scope="col">Risk</th><th scope="col">Goal</th><th scope="col">Fee accrued</th></tr></thead><tbody>' + list.map(function (c) {
          var f = c.fee || {}, g = c.goal_view;
          return '<tr class="wd-rowgo" data-go="client/' + c.id + '" tabindex="0" role="link"><td><span class="wd-symrow">' + av(c) + '<span style="min-width:0"><b class="pv">' + esc(c.name) + '</b>' +
            '<small>' + esc(c.code) + (c.status !== 'active' ? ' · ' + esc(c.status) : '') + '</small></span></span></td>' +
            '<td class="pv">' + esc(inr(c.value, 0)) + '</td>' +
            '<td class="' + tone(c.profit) + '">' + esc(pct(c.profit_pct, 1)) + '<small class="pv">' + esc(signed(c.profit, 0)) + '</small></td>' +
            '<td>' + (c.xirr == null ? '—' : esc(pct(c.xirr, 1))) + '</td>' +
            '<td class="' + tone(c.day_change) + '">' + esc(pct(c.day_pct)) + '</td>' +
            '<td>' + (c.health ? '<span class="wd-hb ' + grade(c.health.score) + '">' + c.health.score + '</span>' : '—') + '</td>' +
            '<td>' + fitChip(c.risk_fit) + '</td>' +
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
        add('Stock', r.symbol, (r.name || '') + ' · ' + plural(r.holders.length, 'client') + ' · ' + short(r.value), 'trade', function () { xrayModal(r.symbol); }, r.sector);
      });
      [['overview', 'Overview', 'home'], ['clients', 'Clients', 'users'], ['calls', 'Recommendations', 'target'], ['news', 'News', 'news'], ['fees', 'Commission', 'coins'],
       ['insights/health', 'Insights: health and risk', 'pulse'], ['insights/growth', 'Insights: growth and revenue', 'up'], ['insights/xray', 'Insights: stock X-ray', 'grid'],
       ['insights/tax', 'Insights: tax centre', 'bill'], ['settings', 'Desk settings', 'gear']].forEach(function (t) {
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
      add('Do', 'Export capital gains (CSV)', '', 'download', function () { K.exportCsv('gains'); }, 'tax');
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
        case 'xray-call': { closeModal(); K.recModal(null); var f = document.querySelector('#wd-modal [name=symbol]'); if (f) { f.value = el.dataset.sym; f.dispatchEvent(new Event('input', { bubbles: true })); } return; }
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
      } else if (t.id === 'wd-xsort') {
        S.xsort = t.value;
        var box = $('wd-xtable');
        if (box) box.innerHTML = xrayTable();
      }
    });
    document.addEventListener('input', function (e) {
      if (e.target && e.target.id === 'wd-xq') {
        S.xq = e.target.value;
        var box = $('wd-xtable');
        if (box) box.innerHTML = xrayTable();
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
      goalBar: goalBar, analysisTab: analysisTab, taxTab: taxTab, goalFields: goalFields, readGoal: readGoal, memberSettings: memberSettings,
      sharingPanel: sharingPanel, activityPanel: activityPanel, after: after, act: act, palette: palette, xrows: xrows, squarify: squarify,
      feesTop: feesTop, bookingsPanel: bookingsPanel, celebrate: celebrate };
  };
})();
