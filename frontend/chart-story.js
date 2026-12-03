/* ============================================================================
   Altaha Charts: the story on the chart
   ----------------------------------------------------------------------------
   What a person with a pencil would mark on a chart before saying anything
   about it, found from the candles alone:

     RESISTANCE / SUPPORT   a level a swing high (or low) set and price then
                            failed at, drawn from that swing to the candle that
                            finally closed through it
     TRENDLINE              a falling line across lower highs (or a rising one
                            under higher lows), to the close that broke it
     PATTERN                what the other side of that base was doing: a
                            triangle, a wedge, a channel, a rectangle, or a
                            rounded base under a flat ceiling
     TIGHT RANGE            a run of candles inside an unusually narrow band
     BREAKOUT CANDLE        the candle that closed out of any of the above
     HH / HL / LH / LL      each swing against the swing before it
     VOLUME                 the newest candle's volume against its usual

   patterns.js draws the result on the chart. This file only measures: no DOM,
   no chart library, no globals read, so it runs under plain node
   (chart-story.test.js, on every push), the same split as charts-math.js.

   HOW IT DECIDES
   - Every tolerance is a multiple of ATR, never a percent. "Within 2%" is
     noise on a stock that moves 6% a day and a wide gap on one that moves
     0.8%; half an ATR means the same thing on both.
   - A line is broken by a CLOSE beyond it, not by a wick. A wick through a
     level and a close back under it is a touch.
   - The bearish side is the bullish side upside down. The same code reads the
     chart mirrored (highs become lows) and the names are translated back, so
     a support line and a resistance line cannot drift apart in their rules.
   - Structures compete. Two readings of the same stretch of candles are not
     both drawn; the one with more touches and a cleaner base wins. A chart
     covered in every line that could be drawn says nothing.

   NOTHING HERE PREDICTS A PRICE. A breakout candle is a candle that closed
   beyond a line, which is a fact about the past. What happens after it is not
   something this file has an opinion on.
   ========================================================================== */

(function (root, factory) {
  var S = factory();
  if (typeof module !== "undefined" && module.exports) module.exports = S;
  else root.AltahaChartStory = S;
})(typeof window !== "undefined" ? window : this, function () {
  "use strict";

  var CFG = {
    bars: 520,          // the newest bars read; older history is not annotated
    minBars: 60,        // below this there is not enough chart to read
    atr: 14,
    atrSlow: 50,
    kMajor: 6,          // bars either side for a swing that can set a level
    kMinor: 4,          // ... for one that can anchor a trendline
    kTouch: 3,          // ... for one that counts as the far side of a base
    swingK: 3,          // a swing for the HH / HL labels reverses this many ATRs
    baseMin: 15,        // a level has to hold this many bars to be a level
    baseMax: 260,
    lineMin: 20,        // a trendline has to run this many bars
    pairMax: 160,       // the two anchoring swings are at most this far apart
    steep: 0.15,        // ... and the line falls at most this many ATRs a bar
    tightK: 2.4,        // a tight range is at most this many slow ATRs tall
    tightMin: 9,        // ... and at least this many bars long
    tightLook: 60,      // ... and sits at the edge of this many bars before it
    recent: 3           // a breakout this many bars old is still "the" candle
  };

  /* ── arithmetic ────────────────────────────────────────────────────────── */

  /* Wilder's ATR. The first n bars carry a running mean rather than null, so a
     tolerance exists from the first bar on. */
  function atrSeries(h, l, c, n) {
    var out = new Array(h.length), s = 0;
    for (var i = 0; i < h.length; i++) {
      var tr = i ? Math.max(h[i] - l[i], Math.abs(h[i] - c[i - 1]), Math.abs(l[i] - c[i - 1])) : h[i] - l[i];
      if (i < n) { s += tr; out[i] = s / (i + 1); }
      else out[i] = (out[i - 1] * (n - 1) + tr) / n;
      if (!(out[i] > 0)) out[i] = Math.max(Math.abs(c[i]) * 0.001, 1e-9);
    }
    return out;
  }

  /* Swing highs: nothing in the k bars either side traded higher. The left
     side is strict so two equal highs give one swing, the first. The last k
     bars can never qualify: their right-hand side does not exist yet. */
  function swingHighs(h, k) {
    var out = [];
    for (var i = k; i < h.length - k; i++) {
      var ok = true;
      for (var j = 1; j <= k; j++) {
        if (h[i - j] >= h[i] || h[i + j] > h[i]) { ok = false; break; }
      }
      if (ok) out.push(i);
    }
    return out;
  }

  /* One view of the chart. `sign` is +1 the right way up and -1 mirrored, in
     which every price is negated: a low becomes a high, a support becomes a
     resistance, and the detectors below never need to know which they have. */
  function view(D, sign) {
    var n = D.n, H = new Array(n), L = new Array(n), C = new Array(n), i;
    for (i = 0; i < n; i++) {
      if (sign > 0) { H[i] = D.h[i]; L[i] = D.l[i]; C[i] = D.c[i]; }
      else { H[i] = -D.l[i]; L[i] = -D.h[i]; C[i] = -D.c[i]; }
    }
    var negL = L.map(function (x) { return -x; });
    return { n: n, sign: sign, H: H, L: L, C: C, A: D.atr, V: D.v, VA: D.volAvg,
             majorHi: swingHighs(H, CFG.kMajor), minorHi: swingHighs(H, CFG.kMinor),
             touchLo: swingHighs(negL, CFG.kTouch) };
  }

  function argMinLow(V, from, to) {
    var best = from;
    for (var x = from; x <= to; x++) if (V.L[x] < V.L[best]) best = x;
    return best;
  }

  /* ── the far side of a base ────────────────────────────────────────────── */

  /* The best line under the lows between s and e: through two swing lows, with
     no close under it anywhere in the base, touched as often as possible.
     "Anywhere" matters. A line that only has to hold from its first anchor
     onward can start after the base's deepest low and float above it, which
     is a line under some of the lows and not the floor of the base. Returns
     null when the lows do not sit on any line, which is the usual answer. */
  function lowerLine(V, s, e) {
    var lows = V.touchLo.filter(function (i) { return i > s && i < e; });
    var best = null;
    for (var a = 0; a < lows.length; a++) {
      for (var b = a + 1; b < lows.length; b++) {
        var ic = lows[a], id = lows[b];
        /* The two anchors have to span a third of the base. Two lows a week
           apart at the end of a three-month base are its last dip, not its
           floor. */
        if (id - ic < 6 || id - ic < 0.33 * (e - s)) continue;
        var slope = (V.L[id] - V.L[ic]) / (id - ic);
        var bad = false, touches = 0, last = -99, lifted = true;
        for (var x = s + 1; x < e; x++) {
          var y = V.L[ic] + slope * (x - ic), t = V.A[x];
          if (V.C[x] < y - 0.15 * t || V.L[x] < y - 0.5 * t) { bad = true; break; }
          if (x >= ic && V.L[x] <= y + 0.35 * t && lifted && x - last >= 4) { touches++; last = x; lifted = false; }
          if (V.L[x] > y + 1.0 * t) lifted = true;
        }
        if (bad || touches < 2) continue;
        var score = touches * 10 + (id - ic) / Math.max(1, e - s) * 5;
        if (!best || score > best.score) {
          best = { i0: ic, p0: V.L[ic], slope: slope, touches: touches, score: score };
        }
      }
    }
    return best;
  }

  /* What the two sides make together. `su` is the upper line's slope, zero for
     a flat ceiling. Names are for the chart the right way up; a mirrored view
     has them translated by MIRROR below. */
  function classify(V, up, lo, e) {
    if (!lo) return null;
    var x0 = Math.max(up.i0, lo.i0), span = e - x0;
    if (span < 10) return null;
    var uAt = function (x) { return up.p0 + up.slope * (x - up.i0); };
    var lAt = function (x) { return lo.p0 + lo.slope * (x - lo.i0); };
    var wS = uAt(x0) - lAt(x0), wE = uAt(e) - lAt(e), a = V.A[e];
    if (wS <= 0 || wE < -0.25 * a) return null;         // the lines crossed before the end
    var dropU = up.slope * span, dropL = lo.slope * span;
    var flatL = Math.abs(dropL) <= Math.max(1.0 * a, 0.22 * Math.abs(dropU));
    var conv = wE < 0.72 * wS;
    var touches = up.touches + lo.touches;
    if (up.slope === 0) {
      if (lo.slope > 0 && !flatL && conv && touches >= 5) return "Ascending triangle";
      if (flatL && up.touches >= 2 && lo.touches >= 2 && wS >= 2.5 * a) return "Rectangle";
      return null;
    }
    if (touches < 5) return null;
    if (flatL) return "Descending triangle";
    if (lo.slope > 0 && conv) return "Symmetrical triangle";
    if (lo.slope < 0 && conv) return "Falling wedge";
    if (lo.slope < 0 && wE <= 1.3 * wS) return "Falling channel";
    return null;
  }

  var MIRROR = {
    "Ascending triangle": "Descending triangle", "Descending triangle": "Ascending triangle",
    "Symmetrical triangle": "Symmetrical triangle", "Rectangle": "Rectangle",
    "Falling wedge": "Rising wedge", "Falling channel": "Rising channel",
    "Basing pattern": "Rounding top"
  };

  /* ── a flat ceiling ────────────────────────────────────────────────────── */

  /* Every swing high that was the top of its last twenty bars, followed
     forward to the close that beat it. It is a resistance if it held long
     enough, price fell away from it far enough to make the return mean
     something, and, when it is still unbroken, price is near enough for it to
     matter today. */
  function horizontals(V) {
    var out = [], n = V.n;
    V.majorHi.forEach(function (i) {
      var R = V.H[i], a = V.A[i], x;
      for (x = Math.max(0, i - 20); x < i; x++) if (V.H[x] > R) return;
      var brk = -1, touches = 1, last = i, dipped = false;
      for (x = i + 1; x < n; x++) {
        if (V.C[x] > R + 0.1 * a) { brk = x; break; }
        if (V.H[x] > R + 1.0 * a) return;               // a higher high made the level stale
        if (V.L[x] < R - 1.5 * a) dipped = true;
        if (dipped && V.H[x] >= R - 0.4 * a && x - last >= 4) { touches++; last = x; dipped = false; }
      }
      var end = brk < 0 ? n - 1 : brk, len = end - i;
      if (len < CFG.baseMin || len > CFG.baseMax) return;
      if (failed(V, brk, function () { return R; }, 1.5)) return;
      var lo = argMinLow(V, i + 1, end), depth = R - V.L[lo];
      if (depth < 3 * a) return;
      if (brk < 0 && V.C[n - 1] < R - 5 * V.A[n - 1]) return;

      var up = { i0: i, p0: R, slope: 0, touches: touches };
      var low = lowerLine(V, i, end);
      var name = classify(V, up, low, end);
      if (!name) low = null;

      /* A rounded base: deep, long, its low somewhere in the middle, and price
         back up near the ceiling. Not claimed when the lows already made a
         triangle, which is the better description of the same candles. */
      var arc = null, pos = (lo - i) / len;
      var back = brk >= 0 || V.C[n - 1] >= R - 0.3 * depth;
      if (!name && len >= 25 && depth >= 4.5 * a && pos >= 0.2 && pos <= 0.8 && back) {
        arc = [{ i: i, p: R }, { i: lo, p: V.L[lo] }, { i: end, p: R }];
        name = "Basing pattern";
      }

      /* One touch is a swing high, not a level. It becomes one when price
         comes back to it, or when the base under it is a shape of its own. */
      if (!name && touches < 2) return;

      var score = 1.5 + Math.min(len, 60) / 30 + 1.2 * (touches - 1) + (brk >= 0 ? 1.5 : 0) +
                  (name ? 2 : 0) + Math.min(depth / a, 12) / 12;
      out.push({ kind: "level", i0: i, end: end, brk: brk, name: name, score: score,
                 gap: (R - V.C[n - 1]) / V.A[n - 1],
                 upper: { i0: i, p0: R, i1: end, p1: R, touches: touches },
                 lower: low ? seg(low, end) : null, arc: arc, depth: depth });
    });
    return out;
  }

  /* A break that did not hold. If price closes back through the line within
     ten bars, by `by` ATRs, the line a reader would draw today is a different
     one: through the false break, not ending at it. Dropping the candidate
     lets that other line be found. The newest bars cannot fail yet, which is
     exactly as much as anyone knows about them. */
  function failed(V, brk, lineAt, by) {
    if (brk < 0) return false;
    for (var z = brk + 1; z <= Math.min(V.n - 1, brk + 10); z++) {
      if (V.C[z] < lineAt(z) - by * V.A[z]) return true;
    }
    return false;
  }

  function seg(line, end) {
    return { i0: line.i0, p0: line.p0, i1: end, p1: line.p0 + line.slope * (end - line.i0),
             touches: line.touches };
  }

  /* ── a falling line across the highs ───────────────────────────────────── */

  /* Every pair of swing highs, the second lower than the first, with nothing
     closing above the line between them. The line is then followed to the
     right until a close breaks it, counting each separate return to it as a
     touch. Two points make a line through anything, so a line on its own
     needs a third touch; with fewer it only survives as one side of a named
     pattern, where the other side supplies the evidence. */
  function trendlines(V) {
    var out = [], n = V.n, hi = V.minorHi;
    for (var ai = 0; ai < hi.length; ai++) {
      var ia = hi[ai], pa = V.H[ia], x, top = true;
      for (x = Math.max(0, ia - 10); x < ia; x++) if (V.H[x] > pa) { top = false; break; }
      if (!top) continue;
      for (var bi = ai + 1; bi < hi.length; bi++) {
        var ib = hi[bi], span0 = ib - ia;
        if (span0 < 8) continue;
        if (span0 > CFG.pairMax) break;
        var pb = V.H[ib];
        if (pb > pa - 1.0 * V.A[ib]) continue;          // not falling: that is a level
        var slope = (pb - pa) / span0, bad = false, y, t;
        /* Steeper than a seventh of an ATR a bar is a sell-off with a ruler
           laid on it, not a ceiling price was pressing against. */
        if (-slope > CFG.steep * V.A[ib]) continue;
        for (x = ia + 1; x < ib; x++) {
          y = pa + slope * (x - ia); t = V.A[x];
          if (V.C[x] > y + 0.15 * t || V.H[x] > y + 0.5 * t) { bad = true; break; }
        }
        if (bad) continue;

        var brk = -1, touches = 1, last = ia, dipped = false, stale = false;
        var at = (function (pa, slope, ia) { return function (z) { return pa + slope * (z - ia); }; })(pa, slope, ia);
        for (x = ia + 1; x < n; x++) {
          y = pa + slope * (x - ia); t = V.A[x];
          if (V.sign > 0 && y <= 0) { stale = true; break; }
          if (x > ib && V.C[x] > y + 0.2 * t) { brk = x; break; }
          if (V.L[x] < y - 1.2 * t) dipped = true;
          if (dipped && V.H[x] >= y - 0.35 * t && x - last >= 4) { touches++; last = x; dipped = false; }
          /* A line nobody has tested for this long has stopped being the
             line price is working against; the break of it, when it comes,
             is not the event a reader would have been waiting for. */
          if (x > ib && x - Math.max(last, ib) > Math.max(30, 0.8 * span0)) { stale = true; break; }
        }
        if (stale) continue;
        var end = brk < 0 ? n - 1 : brk, total = end - ia;
        if (total < CFG.lineMin) continue;
        if (failed(V, brk, at, 0.5)) continue;
        var yEnd = pa + slope * (end - ia);
        if (brk < 0 && V.C[n - 1] < yEnd - 4 * V.A[n - 1]) continue;

        var up = { i0: ia, p0: pa, slope: slope, touches: touches };
        var low = lowerLine(V, ia, end);
        var name = classify(V, up, low, end);
        if (!name) low = null;
        if (!name && touches < 3) continue;

        /* `quiet` is how long the line went untested before it ended. Of two
           lines over the same highs, the one price kept coming back to is the
           one a reader was watching, and its break is the first break. */
        var quiet = Math.max(0, end - Math.max(last, ib) - 5);
        var score = 2 * (touches - 2) + Math.min(total, 60) / 30 + (brk >= 0 ? 1.5 : 0) +
                    (name ? 2 + Math.min(low.touches, 3) : 0) - quiet / 20;
        out.push({ kind: "trend", i0: ia, end: end, brk: brk, name: name, score: score,
                   gap: (yEnd - V.C[n - 1]) / V.A[n - 1],
                   upper: { i0: ia, p0: pa, i1: end, p1: yEnd, touches: touches },
                   lower: low ? seg(low, end) : null, arc: null });
      }
    }
    return out;
  }

  /* ── choosing ──────────────────────────────────────────────────────────── */

  function overlap(a, b) {
    var o = Math.min(a.end, b.end) - Math.max(a.i0, b.i0);
    return o <= 0 ? 0 : o / Math.max(1, Math.min(a.end - a.i0, b.end - b.i0));
  }

  /* One reading per stretch of candles. Within a side, best first: a
     structure that shares more than a quarter of its span with a better one
     is dropped. Between sides, the ceilings are chosen first and the floors
     fill the stretches left over. That order is a choice, not a law: the
     marks most readers make on a chart are the base and the breakout from it,
     and a rising trendline drawn through the same candles as three bases is
     one line too many on all of them. The exception is the live edge, where
     an unbroken line above and an unbroken line below are both worth seeing:
     together they are the range price is in today. */
  function choose(pool, n) {
    /* The live edge outranks history. A reader opens a chart to see where it
       is today: a break on the newest candles, or a line price is pressing
       on right now (within an ATR and a half), then a line still holding
       further off, then whatever resolved in the last few weeks. Without the
       second of those a resistance would only appear on the day it broke,
       which is the one day nobody needs it pointed out. */
    pool.forEach(function (s) {
      if (s.brk >= n - 1 - CFG.recent) s.score += 4;
      else if (s.brk < 0) s.score += s.gap <= 1.5 ? 4 : 2;
      else if (s.end >= n - 30) s.score += 1;
    });
    pool.sort(function (a, b) {
      return (b.side - a.side) || (b.score - a.score) || ((a.end - a.i0) - (b.end - b.i0));
    });
    var kept = [];
    pool.forEach(function (s) {
      for (var k = 0; k < kept.length; k++) {
        var t = kept[k];
        var pair = s.side !== t.side && s.brk < 0 && t.brk < 0 && !s.far && !t.far && !s.arc && !t.arc;
        if (!pair && overlap(s, t) > 0.25) return;
      }
      kept.push(s);
    });
    kept.sort(function (a, b) { return a.i0 - b.i0; });
    return kept;
  }

  /* Turn a structure found in a view back into chart prices. */
  function unview(s, sign) {
    function line(l) {
      return l ? { i0: l.i0, p0: sign * l.p0, i1: l.i1, p1: sign * l.p1, touches: l.touches } : null;
    }
    var name = s.name;
    if (sign < 0 && name) name = MIRROR[name] || name;
    return { kind: s.kind, side: sign, name: name, i0: s.i0, end: s.end, brk: s.brk, score: s.score,
             gap: s.gap,
             /* `edge` is the side that was followed to its break; `far` is the
                other side of the base, when the base has one. */
             edge: line(s.upper), far: line(s.lower),
             arc: s.arc ? s.arc.map(function (q) { return { i: q.i, p: sign * q.p }; }) : null };
  }

  /* ── tight ranges ──────────────────────────────────────────────────────── */

  /* For every bar, the longest run ending there whose whole high-to-low span
     fits inside tightK slow ATRs. The longest runs are kept, none overlapping
     another. The slow ATR is the yardstick on purpose: the fast one shrinks
     inside the very range being measured, and would call nothing tight. */
  function tightRanges(D) {
    var n = D.n, runs = [];
    for (var e = CFG.tightMin; e < n; e++) {
      var cap = CFG.tightK * D.atrSlow[e], hi = D.h[e], lo = D.l[e], s = e;
      while (s > 0) {
        var nh = Math.max(hi, D.h[s - 1]), nl = Math.min(lo, D.l[s - 1]);
        if (nh - nl > cap) break;
        hi = nh; lo = nl; s--;
      }
      if (e - s + 1 >= CFG.tightMin) runs.push({ i0: s, i1: e, top: hi, bot: lo });
    }
    runs.sort(function (a, b) { return (b.i1 - b.i0) - (a.i1 - a.i0) || b.i1 - a.i1; });
    var kept = [];
    runs.forEach(function (r) {
      for (var k = 0; k < kept.length; k++) if (r.i0 <= kept[k].i1 && kept[k].i0 <= r.i1) return;
      kept.push(r);
    });
    kept.forEach(function (r) {
      r.brk = -1; r.side = 0;
      for (var x = r.i1 + 1; x < Math.min(n, r.i1 + 4); x++) {
        if (D.c[x] > r.top) { r.brk = x; r.side = 1; break; }
        if (D.c[x] < r.bot) { r.brk = x; r.side = -1; break; }
      }
      r.open = r.i1 >= n - 1;
    });
    kept.sort(function (a, b) { return a.i0 - b.i0; });
    /* Worth drawing when it sits at the edge of what came before it (a pause
       at the highs, or at the lows) and is either still running or ended in
       a close out of it on that same side. A quiet fortnight in the middle of
       nowhere is not a setup, and most stocks have one every month. */
    return kept.filter(function (r) {
      var from = Math.max(0, r.i0 - CFG.tightLook), hi = -Infinity, lo = Infinity, x;
      if (r.i0 - from < 15) return false;
      for (x = from; x < r.i0; x++) { if (D.h[x] > hi) hi = D.h[x]; if (D.l[x] < lo) lo = D.l[x]; }
      var room = 1.5 * D.atrSlow[r.i0];
      var atHighs = r.top >= hi - room, atLows = r.bot <= lo + room;
      if (atHighs && (r.open || r.side > 0)) { r.lean = 1; return true; }
      if (atLows && (r.open || r.side < 0)) { r.lean = -1; return true; }
      return false;
    });
  }

  /* ── swings, labelled ──────────────────────────────────────────────────── */

  /* A swing is confirmed when price has come back swingK ATRs from it. That
     is coarser than the fractal swings the lines are fitted through, on
     purpose: these are the turns a reader sees from across the room, and a
     chart labelled at every wiggle is labelled at none. The extreme still
     being made at the right edge is not a swing yet and gets no label. */
  function swingLabels(D) {
    var n = D.n, piv = [], dir = 0, hi = D.h[0], hiI = 0, lo = D.l[0], loI = 0;
    for (var i = 1; i < n; i++) {
      var th = CFG.swingK * D.atr[i];
      if (dir >= 0 && D.h[i] > hi) { hi = D.h[i]; hiI = i; }
      if (dir <= 0 && D.l[i] < lo) { lo = D.l[i]; loI = i; }
      if (dir >= 0 && hi - D.l[i] >= th && hiI !== i) {
        piv.push({ i: hiI, p: hi, hi: true }); dir = -1; lo = D.l[i]; loI = i;
      } else if (dir <= 0 && D.h[i] - lo >= th && loI !== i) {
        piv.push({ i: loI, p: lo, hi: false }); dir = 1; hi = D.h[i]; hiI = i;
      }
    }
    var out = [], prevH = null, prevL = null;
    piv.forEach(function (p) {
      var tag = null;
      if (p.hi) { if (prevH != null) tag = p.p > prevH ? "HH" : "LH"; prevH = p.p; }
      else { if (prevL != null) tag = p.p > prevL ? "HL" : "LL"; prevL = p.p; }
      if (tag) out.push({ i: p.i, p: p.p, hi: p.hi, tag: tag });
    });
    return out;
  }

  /* ── words ─────────────────────────────────────────────────────────────── */

  var MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  function p2(x) { return (x < 10 ? "0" : "") + x; }
  function when(D, i) {
    var d = new Date(D.t[i] * 1000);
    var s = p2(d.getUTCDate()) + " " + MONTHS[d.getUTCMonth()] + " " + p2(d.getUTCFullYear() % 100);
    return D.intraday ? s + " " + p2(d.getUTCHours()) + ":" + p2(d.getUTCMinutes()) : s;
  }
  function money(x) {
    var a = Math.abs(x);
    return a >= 1000 ? x.toFixed(0) : a >= 100 ? x.toFixed(1) : x.toFixed(2);
  }
  function volTimes(D, i) {
    var base = D.volAvg[i];
    return base > 0 && D.v[i] > 0 ? D.v[i] / base : null;
  }
  function volWords(r) {
    if (r == null) return "";
    if (r >= 1.5) return " on " + r.toFixed(1) + " times its usual volume";
    if (r < 0.8) return " on lighter volume than usual";
    return " on ordinary volume";
  }

  /* ── the whole reading ─────────────────────────────────────────────────── */

  /* rows: [{ time, open, high, low, close, volume }], oldest first, time in
     seconds. Returns { ok, items, notes, ... }. `items` is what to draw, each
     anchored to a bar index into `rows` (and its time) and a price; `notes`
     is the same reading in sentences, newest first. */
  function read(rows, opts) {
    opts = opts || {};
    var all = Array.isArray(rows) ? rows : [];
    var off = Math.max(0, all.length - (opts.bars || CFG.bars));
    var D = { n: 0, off: off, t: [], o: [], h: [], l: [], c: [], v: [] };
    for (var i = off; i < all.length; i++) {
      var r = all[i];
      if (!r || !(r.high >= r.low) || r.close == null || !isFinite(r.close)) continue;
      D.t.push(+r.time); D.o.push(+r.open); D.h.push(+r.high); D.l.push(+r.low); D.c.push(+r.close);
      D.v.push(+r.volume || 0); D.n++;
    }
    /* A filtered-out row would shift every index after it; refuse rather than
       draw a line on the wrong candles. */
    if (D.n !== all.length - off || D.n < CFG.minBars) {
      return { ok: false, items: [], notes: [], structures: [], bars: D.n,
               why: D.n < CFG.minBars ? "Not enough candles to read yet." : "Some candles are incomplete." };
    }
    var n = D.n;
    D.atr = atrSeries(D.h, D.l, D.c, CFG.atr);
    D.atrSlow = atrSeries(D.h, D.l, D.c, CFG.atrSlow);
    D.intraday = n > 2 && (D.t[n - 1] - D.t[n - 2]) < 80000;
    /* Usual volume: the mean of the twenty bars BEFORE each bar, so a
       breakout candle is never measured against itself. */
    D.volAvg = new Array(n);
    var run = 0;
    for (i = 0; i < n; i++) {
      D.volAvg[i] = i ? run / Math.min(i, 20) : 0;
      run += D.v[i];
      if (i >= 20) run -= D.v[i - 20];
    }

    var pool = [];
    [1, -1].forEach(function (sign) {
      var V = view(D, sign);
      horizontals(V).concat(trendlines(V)).forEach(function (s) { pool.push(unview(s, sign)); });
    });
    var structures = choose(pool, n);
    var boxes = tightRanges(D).filter(function (b) {
      /* A tight range inside a triangle is the triangle's own apex, and one
         inside a base is the base's right-hand side. */
      for (var k = 0; k < structures.length; k++) {
        var s = structures[k];
        if (!s.far && !s.arc) continue;
        var o = Math.min(s.end, b.i1) - Math.max(s.i0, b.i0);
        if (o > 0.5 * (b.i1 - b.i0)) return false;
      }
      return true;
    });

    var items = [], notes = [];
    function at(i, p) { return { i: i + off, t: D.t[i], p: p }; }

    structures.forEach(function (s) {
      var up = s.side > 0, e = s.edge, open = s.brk < 0;
      var role = s.kind === "level" ? (up ? "resistance" : "support") : "trendline";
      var label = s.kind === "level" ? (up ? "Resistance" : "Support") : "Trendline";
      items.push({ type: "line", role: role, label: label, side: s.side, open: open,
                   a: at(e.i0, e.p0), b: at(e.i1, e.p1) });
      if (s.far) {
        items.push({ type: "line", role: "far", label: "", side: -s.side, open: open,
                     a: at(s.far.i0, s.far.p0), b: at(s.far.i1, s.far.p1) });
      }
      if (s.arc) {
        items.push({ type: "arc", side: s.side, label: s.name,
                     pts: s.arc.map(function (q) { return at(q.i, q.p); }) });
      } else if (s.name) {
        /* The name sits on the far side of the base, at its middle. */
        var mid = Math.round((s.i0 + s.end) / 2), far = s.far;
        var py = far ? far.p0 + (far.p1 - far.p0) * (mid - far.i0) / Math.max(1, far.i1 - far.i0) : e.p0;
        items.push({ type: "caption", side: s.side, text: s.name, at: at(mid, py) });
      }

      var level = (up ? "resistance" : "support") + " at " + money(e.p0);
      var what = s.name && !s.arc ? s.name + (s.kind === "level" ? (up ? " under " : " over ") + level : "")
               : s.kind === "level" ? level.charAt(0).toUpperCase() + level.slice(1)
               : (up ? "Falling" : "Rising") + " trendline";
      if (s.arc) what += ", with a " + s.name.toLowerCase() + " under it";
      var held = (s.end - s.i0) + " bars from " + when(D, s.i0);
      var note;
      if (open) {
        note = what + ", " + held + ", not yet broken. The line is at " + money(e.p1) +
               "; the last close is " + money(D.c[n - 1]) + ".";
      } else {
        var vr = volTimes(D, s.brk);
        note = what + ", " + held + ". " + (up ? "Broken upward" : "Broken downward") + " by the close of " +
               when(D, s.brk) + volWords(vr) + ".";
        items.push({ type: "break", side: s.side, at: at(s.brk, up ? D.h[s.brk] : D.l[s.brk]),
                     vol: vr, recent: s.brk >= n - CFG.recent, from: role });
      }
      notes.push({ i: open ? n - 1 : s.brk, text: note, open: open, side: s.side });
    });

    boxes.forEach(function (b) {
      items.push({ type: "box", label: "Tight range", open: b.open,
                   a: at(b.i0, b.top), b: at(b.i1, b.bot) });
      var len = b.i1 - b.i0 + 1, note = "Tight range: " + len + " bars between " + money(b.bot) + " and " +
                money(b.top) + " from " + when(D, b.i0);
      if (b.brk >= 0) {
        var vr = volTimes(D, b.brk), up = b.side > 0;
        note += ". " + (up ? "Broken upward" : "Broken downward") + " by the close of " + when(D, b.brk) +
                volWords(vr) + ".";
        /* One candle can close out of a range and through a line together;
           it is one breakout and gets one mark. */
        var dup = items.some(function (it) { return it.type === "break" && it.at.i === b.brk + off; });
        if (!dup) {
          items.push({ type: "break", side: b.side, at: at(b.brk, up ? D.h[b.brk] : D.l[b.brk]),
                       vol: vr, recent: b.brk >= n - CFG.recent, from: "range" });
        }
      } else note += ", still running.";
      notes.push({ i: b.brk >= 0 ? b.brk : b.i1, text: note, open: b.open, side: b.side });
    });

    /* Only the newest breakout carries the long label; a chart with six
       "BO candle" arrows has stopped pointing at anything. */
    var breaks = items.filter(function (it) { return it.type === "break"; });
    var newest = null;
    breaks.forEach(function (it) { if (!newest || it.at.i > newest.at.i) newest = it; });
    breaks.forEach(function (it) {
      it.recent = it === newest && it.recent;
      it.text = it.recent ? (it.side > 0 ? "BO candle" : "Breakdown candle") : (it.side > 0 ? "BO" : "BD");
    });

    swingLabels(D).slice(-8).forEach(function (s) {
      /* Inside a tight range every wiggle is a swing; the box already says so. */
      for (var k = 0; k < boxes.length; k++) if (s.i >= boxes[k].i0 && s.i <= boxes[k].i1) return;
      items.push({ type: "swing", text: s.tag, hi: s.hi, at: at(s.i, s.p) });
    });

    /* Volume on the newest candle against the twenty before it. "Buildup" is
       a candle well above that average and above the one before it; three
       times the average is a spike and is called one. */
    var vr = volTimes(D, n - 1);
    if (n > 30 && vr != null && (vr >= 3 || (vr >= 1.4 && D.v[n - 1] > D.v[n - 2]))) {
      items.push({ type: "volume", text: vr >= 3 ? "Volume spike" : "Volume buildup", ratio: vr,
                   a: at(n - 1, 0), b: at(n - 1, 0) });
      notes.push({ i: n - 1, open: true, side: 0,
                   text: "Volume on the newest bar is " + vr.toFixed(1) +
                         " times the average of the twenty before it." });
    }

    notes.sort(function (a, b) { return b.i - a.i; });
    return {
      ok: true, bars: n, offset: off, atr: D.atr[n - 1],
      items: items, structures: structures, boxes: boxes,
      notes: notes.map(function (x) { return { text: x.text, open: x.open, side: x.side, at: when(D, x.i) }; }),
      disclaimer: "Lines and labels are measured from past candles by fixed rules. A breakout " +
                  "candle is one that closed beyond a line; nothing here says what price does next, " +
                  "and none of it is a recommendation to buy or sell."
    };
  }

  return { read: read, CFG: CFG,
           _: { atrSeries: atrSeries, swingHighs: swingHighs } };
});
