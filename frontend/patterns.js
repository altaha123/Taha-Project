/* ============================================================================
   Altaha — Chart patterns panel

   Two things, both about what is on the chart.

   The moment a chart opens it is marked the way a person would mark it by
   hand: resistance and support, trendlines, triangles and bases, tight
   ranges, the candle that broke out, each swing as a higher high or a higher
   low. chart-story.js measures those from the candles already in the page;
   the overlay below draws them, and the same reading is printed in sentences
   under the chart. The Patterns chip in the chart's footer turns it off.

   Beneath that, /patterns from the server: the textbook shapes found on the
   current symbol and timeframe, what confirms or kills each one, and how often
   the same shape resolved in this stock's own history.

   The panel is built around one editorial rule. A pattern name on its own is
   an assertion, and assertions are what this project exists not to make. So
   nothing is shown without the number behind it — every shape ships its
   checks, its trigger, its invalidation, and either a base rate or an explicit
   statement that the sample is too small to quote one. Where the forward
   indicators disagree with the shape, that disagreement is printed as
   prominently as the shape itself.
   ========================================================================== */

(function () {
  "use strict";
  if (window.__ALTAHA_PATTERNS__) return;
  window.__ALTAHA_PATTERNS__ = 1;

  var API = (typeof API_BASE !== "undefined" && API_BASE) ? API_BASE
          : (window.API_BASE || "https://taha-project.onrender.com");

  function esc(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  }
  function rupee(v) {
    return v == null ? "—" : "₹" + Number(v).toLocaleString("en-IN",
      { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }
  function pct(v, dp) {
    if (v == null) return "—";
    return (v > 0 ? "+" : "") + Number(v).toFixed(dp == null ? 2 : dp) + "%";
  }

  /* A coloured figure carries an arrow, and the arrow follows the sign. */
  function arrow(v) { return v > 0 ? "▲ " : v < 0 ? "▼ " : ""; }

  var state = { sym: null, range: "1D", busy: false, data: null };

  /* ---- the panel ------------------------------------------------------- */

  function host() {
    var view = document.getElementById("view-charts");
    if (!view) return null;
    var el = document.getElementById("patpanel");
    if (el) return el;
    el = document.createElement("div");
    el.id = "patpanel";
    el.className = "patpanel";
    view.appendChild(el);
    return el;
  }

  /* The workspace is height:calc(100vh - 168px), so anything appended after it
     starts a full screen below the fold — findable only by someone who already
     knew to scroll. This strip goes ABOVE the chart, names what was found in
     one line, and scrolls to the detail. */
  function summary(d) {
    var view = document.getElementById("view-charts");
    if (!view) return;
    var bar = document.getElementById("patbar");
    if (!bar) {
      bar = document.createElement("div");
      bar.id = "patbar";
      bar.className = "patbar";
      var cw = document.getElementById("cw");
      if (cw && cw.parentNode === view) view.insertBefore(bar, cw);
      else view.insertBefore(bar, view.firstChild);
      bar.addEventListener("click", function () {
        var p = document.getElementById("patstory") || document.getElementById("patpanel");
        if (p) p.scrollIntoView({ behavior: "smooth", block: "start" });
      });
    }
    var R = story.current();
    var told = !!(R && R.ok && R.notes && R.notes.length);
    var shapes = !!(d && d.available);
    if (!told && !shapes) { bar.innerHTML = ""; bar.hidden = true; return; }
    bar.hidden = false;
    bar.className = "patbar" + (!told && shapes && !d.count ? " quiet" : "");
    var html = "";
    /* The newest thing marked on the chart, in a sentence: the one line a
       reader who looks at nothing else should leave with. */
    if (told) html += "<b>On this chart</b><p>" + esc(R.notes[0].text) + "</p>";
    if (shapes && d.count) {
      html += d.patterns.slice(0, told ? 2 : 3).map(function (p) {
        return '<i class="' + esc(p.direction) + '">' + esc(p.name) +
               " <em>" + esc(p.status) + "</em></i>";
      }).join("");
    } else if (shapes && !told) {
      html += "<b>No textbook pattern</b><span>on the " + esc(d.timeframe) +
              " chart right now. Read why below</span>";
      bar.innerHTML = html;
      return;
    }
    bar.innerHTML = html + "<span>tap for the full reading &darr;</span>";
  }

  /* ---- the story, in words ---------------------------------------------
     Everything drawn on the chart, said once in a sentence, newest first. A
     label on a canvas cannot be copied, read by a screen reader or argued
     with; a sentence with a date and a volume figure can. */
  function storyHost() {
    var panel = host();
    if (!panel) return null;
    var el = document.getElementById("patstory");
    if (el) return el;
    el = document.createElement("div");
    el.id = "patstory";
    el.className = "patpanel patstory";
    panel.parentNode.insertBefore(el, panel);
    return el;
  }

  function renderStory(R) {
    var el = storyHost();
    if (!el) return;
    if (!R || !R.ok || !R.notes.length) { el.innerHTML = ""; el.hidden = true; return; }
    el.hidden = false;
    el.innerHTML =
      '<div class="pathdr"><h3>Marked on the chart</h3>' +
      "<span>read from the " + R.bars + " newest candles on screen · newest first</span></div>" +
      '<ul class="patnotes">' + R.notes.slice(0, 10).map(function (n) {
        return '<li class="' + (n.open ? "open" : "") + '"><b>' + esc(n.at) + "</b><span>" +
               esc(n.text) + "</span></li>";
      }).join("") + "</ul>" +
      '<p class="patdisc">' + esc(R.disclaimer) + "</p>";
  }

  function checksHTML(checks) {
    return '<ul class="patchecks">' + (checks || []).map(function (c) {
      return '<li class="' + (c.ok ? "ok" : "no") + '"><b>' + (c.ok ? "✓" : "✕") +
             "</b> " + esc(c.check) + " <span>" + esc(c.detail) + "</span></li>";
    }).join("") + "</ul>";
  }

  function baseRateHTML(br) {
    if (!br) return "";
    if (!br.reliable) {
      return '<div class="patrate thin">' + esc(br.note) + "</div>";
    }
    var rows = Object.keys(br.horizons).sort(function (a, b) { return a - b; })
      .map(function (k) {
        var h = br.horizons[k];
        return "<tr><td>" + h.sessions + " sessions</td>" +
               "<td><b>" + h.resolved_in_direction_pct + "%</b></td>" +
               '<td class="' + (h.median_return_pct > 0 ? "pos" : h.median_return_pct < 0 ? "neg" : "") +
                 '">' + arrow(h.median_return_pct) + pct(h.median_return_pct) + "</td>" +
               '<td class="neg">' + arrow(h.worst_pct) + pct(h.worst_pct) + "</td>" +
               "<td>" + h.n + "</td></tr>";
      }).join("");
    return '<div class="patrate"><h5>What happened the last ' + br.instances +
      " times this shape appeared here</h5>" +
      '<table class="pattable"><thead><tr><th>after</th><th>resolved in direction</th>' +
      "<th>median</th><th>worst</th><th>n</th></tr></thead><tbody>" + rows + "</tbody></table>" +
      '<p class="patnote">' + esc(br.note) + "</p></div>";
  }

  function confluenceHTML(cf) {
    if (!cf) return "";
    var cls = /argue/i.test(cf.verdict) ? "no" : /line up/i.test(cf.verdict) ? "ok" : "mix";
    var bits = [];
    if (cf.agrees && cf.agrees.length) bits.push("For: " + cf.agrees.map(esc).join("; "));
    if (cf.argues && cf.argues.length) bits.push("Against: " + cf.argues.map(esc).join("; "));
    return '<div class="patconf ' + cls + '"><b>' + esc(cf.verdict) + "</b>" +
           (bits.length ? "<span>" + bits.join(" · ") + "</span>" : "") + "</div>";
  }

  function patternHTML(p) {
    return '<div class="patcard ' + esc(p.direction) + '">' +
      '<div class="pathead"><span class="patname">' + esc(p.name) +
        '<i class="patstatus ' + esc(p.status) + '">' + esc(p.status) + "</i></span>" +
        '<span class="patconf-n">' + p.confidence + '<small>shape match</small></span></div>' +

      '<div class="patlevels">' +
        '<div><b>Confirms above</b><span>' + rupee(p.trigger) +
          (p.distance_to_trigger_pct != null
            ? ' <i>' + pct(p.distance_to_trigger_pct, 1) + " away</i>" : "") + "</span></div>" +
        '<div><b>Invalidated at</b><span>' + rupee(p.invalidation) + "</span></div>" +
        '<div><b>Measured move</b><span>' + rupee(p.target) + "</span></div>" +
      "</div>" +

      '<p class="patwhy">' + esc(p.note) + "</p>" +
      confluenceHTML(p.confluence) +
      checksHTML(p.checks) +
      baseRateHTML(p.base_rate) +
      '<div class="patpoints">' + (p.points || []).map(function (pt) {
        return "<span>" + esc(pt.label) + " · " + esc(pt.date) + " · " + rupee(pt.price) + "</span>";
      }).join("") + "</div>" +
      shareRow(p) +
    "</div>";
  }

  /* Every pattern the panel prints can be published as the chart it was found
     on. The card carries the shape and the candles; the trigger, the
     invalidation and the measured move printed above stay here, beside the
     base rate and the disclaimer that qualify them. */
  function shareAttr(o) {
    return 'data-share="' + JSON.stringify(o)
      .replace(/&/g, "&amp;").replace(/"/g, "&quot;")
      .replace(/</g, "&lt;").replace(/>/g, "&gt;") + '"';
  }

  function shareRow(p) {
    var sym = state.sym || currentSymbol();
    if (!sym) return "";
    return '<div class="patshare"><button class="shbtn" type="button" ' +
      shareAttr({ kind: "chart", ticker: sym, range: state.range,
                  pattern: { name: p.name, status: p.status, confidence: p.confidence } }) +
      ">Share this chart</button></div>";
  }

  function forwardHTML(f) {
    if (!f || !f.available) return "";
    var rows = [];
    if (f.rsi && f.rsi.prices) {
      var ps = Object.keys(f.rsi.prices).sort(function (a, b) { return a - b; })
        .map(function (k) { return "RSI " + k + " at " + rupee(f.rsi.prices[k]); });
      rows.push(["RSI now " + (f.rsi.current == null ? "—" : f.rsi.current.toFixed(1)),
                 ps.join(" · ")]);
    }
    if (f.supertrend) {
      /* The rule without the number is useless: "a close above the band flips
         it" is only actionable once you know what the band is. */
      rows.push(["Supertrend " + esc(f.supertrend.direction),
                 esc(f.supertrend.note) + (f.supertrend.flip_price != null
                   ? "  The band is at " + rupee(f.supertrend.flip_price) + "." : "")]);
    }
    if (f.ema_cross_20_50) rows.push(["20 / 50 EMA", esc(f.ema_cross_20_50.note)]);
    if (f.ema_cross_50_200) rows.push(["50 / 200 EMA", esc(f.ema_cross_50_200.note)]);
    if (f.macd) rows.push(["MACD", esc(f.macd.note)]);
    if (f.bollinger) rows.push(["Bollinger " + esc(f.bollinger.state), esc(f.bollinger.note)]);
    if (f.expected_range && f.expected_range.bands) {
      var b = f.expected_range.bands["5"] || f.expected_range.bands[5];
      if (b) rows.push(["Typical 5-session range",
                        rupee(b.low) + " to " + rupee(b.high) + " (±" + b.pct + "%)"]);
    }
    return '<div class="patfwd"><h4>What has to happen next</h4>' +
      '<p class="patnote">' + esc(f.method) + "</p>" +
      rows.map(function (r) {
        return '<div class="patfwdrow"><b>' + r[0] + "</b><span>" + r[1] + "</span></div>";
      }).join("") + "</div>";
  }

  /* ======================================================================
     The story — what is marked on the chart the moment it opens

     chart-story.js reads the candles and says what a person with a pencil
     would mark: a resistance and the candle that closed through it, a
     trendline, a triangle, a tight range, each swing as a higher high or a
     higher low. This draws that, on the overlay canvas below, from the same
     two public methods the pattern shape uses.

     It needs nothing from the server. The candles are already in the page, so
     the marks are there on the first frame, on every timeframe and every
     symbol, including when the engine is asleep.

     LABELS DO NOT OVERLAP. Every label claims the rectangle it is drawn in and
     a later one that would land on it is dropped. They are drawn in order of
     importance, so what is dropped is the least important thing in that spot.
     ====================================================================== */

  var story = (function () {
    var cache = { key: "", out: null }, listeners = [];

    function read(T) {
      var S = window.AltahaChartStory, rows = T && T.rows;
      if (!S || !rows || !rows.length) return null;
      var a = rows[0], z = rows[rows.length - 1];
      /* Volume is in the key because the same candles arrive twice: once from
         the series (prices only) and once from the workspace (with volume).
         Without it the first, poorer copy would be the one remembered. */
      var key = [rows.length, a && a.time, z && z.time, z && z.close, z && z.high, z && z.low,
                 z && z.volume].join(":");
      if (key !== cache.key) {
        cache.key = key;
        try { cache.out = S.read(rows); } catch (e) { cache.out = null; }
        listeners.forEach(function (fn) { try { fn(cache.out); } catch (e) {} });
      }
      return cache.out;
    }

    function paint(c, T, box, tok, alpha, face) {
      var R = read(T);
      if (!R || !R.ok || !R.items.length) return false;
      var ts = T.chart.timeScale(), psw = 0, axis = 26;
      try { psw = T.chart.priceScale("right").width() || 0; } catch (e) {}
      try { axis = ts.height() || 26; } catch (e) {}
      var W = box.clientWidth - psw, H = box.clientHeight - axis;
      if (W < 60 || H < 60) return false;
      var X = function (i) { return ts.logicalToCoordinate(i); };
      var Y = function (p) { return T.series.priceToCoordinate(p); };
      var x0 = X(0), x1 = X(1);
      if (x0 == null || x1 == null) return false;
      var step = x1 - x0, n = T.rows.length, small = W < 560;
      var size = face.size + (small ? 0 : 1);

      var ink = tok("--text-primary"), mark = tok("--highlight-text") || ink,
          paper = tok("--surface"), up = tok("--gain"), down = tok("--loss"),
          info = tok("--info") || mark;

      /* The chart's own legend sits over the top-left of this canvas. A label
         drawn under it is a label nobody sees, so its box is taken from the
         start. */
      var taken = [], legendFoot = 0;
      try {
        var leg = document.getElementById("cw-legend");
        if (leg && leg.offsetWidth) {
          var lb = leg.getBoundingClientRect(), bb = box.getBoundingClientRect();
          taken.push([lb.left - bb.left, lb.top - bb.top, lb.width, lb.height]);
          legendFoot = lb.bottom - bb.top;
        }
      } catch (e) {}
      function free(r) {
        if (r[0] < 2 || r[1] < 2 || r[0] + r[2] > W - 2 || r[1] + r[3] > H - 2) return false;
        for (var k = 0; k < taken.length; k++) {
          var t = taken[k];
          if (r[0] < t[0] + t[2] && t[0] < r[0] + r[2] && r[1] < t[1] + t[3] && t[1] < r[1] + r[3]) return false;
        }
        return true;
      }
      /* Words on a chart sit on candles and gridlines, so each is drawn over a
         halo of the surface colour: legible in both themes without a box. */
      function words(text, x, y, colour, o) {
        o = o || {};
        c.save();
        c.font = (o.weight || 600) + " " + (o.size || size) + "px " + face.sans;
        var w = c.measureText(text).width, h = (o.size || size) + 4;
        var left = o.align === "right" ? x - w : o.align === "center" ? x - w / 2 : x;
        var rect = [left - 3, y - h + 2, w + 6, h + 2];
        if (o.angle) {
          /* Turned text claims the upright rectangle that contains it. */
          var cs = Math.abs(Math.cos(o.angle)), sn = Math.abs(Math.sin(o.angle));
          var bw = (w + 6) * cs + (h + 2) * sn, bh = (w + 6) * sn + (h + 2) * cs;
          rect = [x - bw / 2, y - h / 2 - bh / 2, bw, bh];
        }
        if (!free(rect)) { c.restore(); return false; }
        if (o.angle) { c.translate(x, y); c.rotate(o.angle); left = -w / 2; y = 0; }
        if (o.boxed) {
          c.fillStyle = paper;
          c.strokeStyle = colour;
          c.lineWidth = 1;
          c.fillRect(left - 5, y - h + 1, w + 10, h + 4);
          c.strokeRect(left - 4.5, y - h + 1.5, w + 9, h + 3);
        } else {
          c.lineJoin = "round";
          c.strokeStyle = paper;
          c.lineWidth = 4;
          c.strokeText(text, left, y);
        }
        c.fillStyle = colour;
        c.fillText(text, left, y);
        c.restore();
        taken.push(o.boxed ? [rect[0] - 3, rect[1] - 2, rect[2] + 6, rect[3] + 4] : rect);
        return true;
      }
      function stroke(pts, colour, width, dashed) {
        c.save();
        c.strokeStyle = colour;
        c.lineWidth = width;
        c.lineJoin = "round";
        c.lineCap = "round";
        if (dashed) c.setLineDash(dashed);
        c.beginPath();
        c.moveTo(pts[0][0], pts[0][1]);
        for (var k = 1; k < pts.length; k++) c.lineTo(pts[k][0], pts[k][1]);
        c.stroke();
        c.restore();
      }
      function arrow(from, to, colour) {
        var a = Math.atan2(to[1] - from[1], to[0] - from[0]), s = 7;
        stroke([from, to], colour, 1.6);
        c.save();
        c.fillStyle = colour;
        c.beginPath();
        c.moveTo(to[0], to[1]);
        c.lineTo(to[0] - s * Math.cos(a - 0.45), to[1] - s * Math.sin(a - 0.45));
        c.lineTo(to[0] - s * Math.cos(a + 0.45), to[1] - s * Math.sin(a + 0.45));
        c.closePath();
        c.fill();
        c.restore();
      }
      function pt(q) {
        var x = X(q.i), y = Y(q.p);
        return (x == null || y == null) ? null : [x, y];
      }
      function onScreen(a, b) { return Math.max(a[0], b[0]) > 0 && Math.min(a[0], b[0]) < W; }

      c.save();
      c.beginPath();
      c.rect(0, 0, W, H);
      c.clip();

      var by = { box: [], arc: [], line: [], caption: [], "break": [], swing: [], volume: [] };
      R.items.forEach(function (it) { if (by[it.type]) by[it.type].push(it); });

      /* 1. Ranges go underneath everything, as a wash. */
      var boxLabels = [];
      by.box.forEach(function (it) {
        var a = pt(it.a), b = pt(it.b);
        if (!a || !b || !onScreen(a, b)) return;
        var l = a[0] - step / 2, r = b[0] + step / 2;
        c.save();
        c.fillStyle = alpha(info, 0.13);
        c.strokeStyle = alpha(info, 0.7);
        c.lineWidth = 1;
        c.fillRect(l, a[1], r - l, b[1] - a[1]);
        c.strokeRect(Math.round(l) + 0.5, Math.round(a[1]) + 0.5, Math.round(r - l), Math.round(b[1] - a[1]));
        c.restore();
        boxLabels.push([it.label, (l + r) / 2, b[1] + size + 8, r - l]);
      });

      /* 2. The lines themselves. */
      var lineLabels = [];
      by.line.forEach(function (it) {
        var a = pt(it.a), b = pt(it.b);
        if (!a || !b || !onScreen(a, b)) return;
        var far = it.role === "far";
        stroke([a, b], ink, far ? 1.3 : 1.8);
        if (it.open) {
          /* Still unbroken: carried forward dashed, because where the line
             will be next week is an extrapolation, not a measurement. */
          var m = (b[1] - a[1]) / Math.max(1, b[0] - a[0]);
          var x2 = Math.min(W, b[0] + Math.max(60, 14 * step));
          stroke([b, [x2, b[1] + m * (x2 - b[0])]], ink, far ? 1.1 : 1.5, [6, 5]);
        }
        if (it.label && Math.abs(b[0] - a[0]) > 70) lineLabels.push([it, a, b]);
      });

      /* 3. A rounded base: two quarter curves meeting at the low, drawn a
         little under the candles so it cups them rather than crossing them. */
      var arcLabels = [];
      by.arc.forEach(function (it) {
        var p = it.pts.map(pt);
        if (!p[0] || !p[1] || !p[2] || !onScreen(p[0], p[2])) return;
        var under = it.side > 0 ? 10 : -10, path = [], k, u;
        var ya = p[0][1] + under * 2, ym = p[1][1] + under, yb = p[2][1] + under * 2;
        for (k = 0; k <= 24; k++) {
          u = k / 24;
          path.push([p[0][0] + (p[1][0] - p[0][0]) * u, ya + (ym - ya) * Math.sin(u * Math.PI / 2)]);
        }
        for (k = 1; k <= 24; k++) {
          u = k / 24;
          path.push([p[1][0] + (p[2][0] - p[1][0]) * u, ym + (yb - ym) * (1 - Math.cos(u * Math.PI / 2))]);
        }
        stroke(path, mark, 1.6, [5, 5]);
        arcLabels.push([it.label, p[1][0], ym + (it.side > 0 ? size + 12 : -10)]);
      });

      /* 4. Words, most important first. The newest breakout is the reason
         most people opened the chart. */
      by["break"].filter(function (it) { return it.recent; }).forEach(function (it) {
        var p = pt(it.at);
        if (!p) return;
        var upw = it.side > 0, colour = upw ? up : down;
        var text = it.text + (it.vol && it.vol >= 1.5 ? " · " + it.vol.toFixed(1) + "× vol" : "");
        c.save();
        c.font = "600 " + size + "px " + face.sans;
        var w = c.measureText(text).width;
        c.restore();
        /* Up and to the left: the newest candle is at the right edge, and
           the price scale is all there is to its right. */
        var tx = Math.max(8, Math.min(p[0] - 30 - w, W - w - 10));
        var far = T.rows[it.at.i] ? Y(upw ? T.rows[it.at.i].low : T.rows[it.at.i].high) : null;
        /* Beyond the candle's tip first. A new high is at the top of the pane
           with nothing above it, so next the label sits level with the tip,
           and last on the candle's other end, clear of the legend. */
        var tries = [
          [upw ? p[1] - 30 : p[1] + 30 + size, [p[0] - 4, p[1] + (upw ? -6 : 6)]],
          [p[1] + (upw ? size : 0), [p[0] - step / 2 - 3, p[1] + (upw ? size / 2 + 2 : -size / 2 + 2)]]
        ];
        if (far != null) tries.push([far + (upw ? 30 + size : -30), [p[0] - 4, far + (upw ? 6 : -6)]]);
        /* On a phone the legend covers the top third of the pane, candle and
           all. The label then goes just under it, pointing up. */
        if (legendFoot) tries.push([legendFoot + size + 10, [p[0] - 4, Math.max(p[1], legendFoot) + 4]]);
        tries.some(function (q) {
          if (!words(text, tx, q[0], colour)) return false;
          arrow([tx + w + 5, q[0] - size / 2 + 2], q[1], colour);
          return true;
        });
      });

      lineLabels.forEach(function (q) {
        var it = q[0], a = q[1], b = q[2];
        var l = Math.max(a[0], 0), r = Math.min(b[0], W);
        if (r - l < 60) return;
        var m = (b[1] - a[1]) / (b[0] - a[0]), mx = l + (r - l) * 0.5, my = a[1] + m * (mx - a[0]);
        var above = it.side > 0, flat = Math.abs(m) < 0.02;
        if (flat) {
          /* Outside the base first (above a ceiling, under a floor), at the
             middle, then nearer each end, then on the inside. */
          var out = my + (above ? -7 : size + 6), ins = my + (above ? size + 6 : -7);
          [[0.5, out], [0.25, out], [0.75, out], [0.5, ins], [0.25, ins]].some(function (q) {
            return words(it.label, l + (r - l) * q[0], q[1], mark, { align: "center" });
          });
        } else {
          var ang = Math.atan(m), off = above ? -9 : size + 5;
          words(it.label, mx - Math.sin(ang) * off, my + Math.cos(ang) * off, mark, { angle: ang });
        }
      });

      by.caption.forEach(function (it) {
        var p = pt(it.at);
        if (!p) return;
        var y = p[1] + (it.side > 0 ? size + 16 : -14);
        words(it.text, p[0], y, mark, { align: "center", boxed: true }) ||
          words(it.text, p[0], y + (it.side > 0 ? 22 : -22), mark, { align: "center", boxed: true });
      });
      arcLabels.forEach(function (q) { words(q[0], q[1], q[2], mark, { align: "center", boxed: true }); });
      boxLabels.forEach(function (q) {
        if (q[3] < 26) return;
        words(q[0], q[1], q[2], mark, { align: "center", boxed: true });
      });

      /* The small marks last, and only when the bars are wide enough for
         them to point at one candle rather than at a smear of ten. */
      if (step >= 2.2) {
        by["break"].filter(function (it) { return !it.recent; }).forEach(function (it) {
          var p = pt(it.at);
          if (!p || p[0] < 0 || p[0] > W) return;
          var upw = it.side > 0;
          /* Heavy volume is the one thing about an old breakout worth the
             extra characters. */
          var t = it.text + (it.vol && it.vol >= 2 ? " " + Math.round(it.vol) + "×" : "");
          words(t, p[0], upw ? p[1] - 9 : p[1] + size + 7, upw ? up : down,
                { align: "center", size: size - 1 });
        });
        by.swing.forEach(function (it) {
          var p = pt(it.at);
          if (!p || p[0] < 0 || p[0] > W) return;
          words("(" + it.text + ")", p[0], it.hi ? p[1] - 9 : p[1] + size + 7, mark,
                { align: "center", size: size - 1 });
        });
      }

      /* Volume sits in the bottom 18% of the price pane when it is on. */
      var hasVol = false;
      try { hasVol = window.AltahaCharts.state().studies.indexOf("vol") >= 0; } catch (e) {}
      if (hasVol) {
        by.volume.forEach(function (it) {
          var xr = X(it.b.i);
          if (xr == null || xr < 0 || xr > W) return;
          c.save();
          c.font = "600 " + size + "px " + face.sans;
          var w = c.measureText(it.text).width;
          c.restore();
          /* The histogram is scaled to the tallest bar on screen, so the top
             of the newest bar can be worked out without asking the chart. */
          var vis = null, top = 0, k;
          try { vis = ts.getVisibleLogicalRange(); } catch (e) {}
          var from = Math.max(0, Math.floor(vis ? vis.from : 0)), to = Math.min(n - 1, Math.ceil(vis ? vis.to : n - 1));
          for (k = from; k <= to; k++) top = Math.max(top, (T.rows[k] && T.rows[k].volume) || 0);
          var mine = (T.rows[it.b.i] && T.rows[it.b.i].volume) || 0;
          var yv = H - (top > 0 ? mine / top : 0.5) * 0.18 * H;
          var tx = Math.max(8, xr - w - 40), ty = Math.min(H - 12, Math.max(H * 0.82 - 16, yv - 30));
          if (words(it.text, tx, ty, mark, { boxed: true })) {
            arrow([tx + w + 8, ty - 2], [xr - 3, yv - 4], mark);
          }
        });
      }

      c.restore();
      return true;
    }

    /* Read on every new set of candles, drawn or not: the sentences under
       the chart are worth having with the marks switched off. */
    (function wait(k) {
      var tap = window.AltahaChartTap;
      if (tap && tap.watch) { tap.watch(function (T) { if (T && T.rows && T.rows.length) read(T); }); return; }
      if (k < 60) setTimeout(function () { wait(k + 1); }, 400);
    })(0);

    return {
      paint: paint,
      current: function () { return cache.out; },
      refresh: function (T) { return read(T); },
      onChange: function (fn) { listeners.push(fn); }
    };
  })();

  /* ======================================================================
     The overlay — the shape drawn ON the chart

     The panel below the chart has always described the pattern in words and
     numbers. It was never drawn where a reader looks, which made it easy to
     miss entirely: "cup and handle, confirmed" means very little until you can
     see the cup.

     Nothing here reaches into the charting bundle. charts.js publishes the
     chart handle and the candlestick series through window.AltahaChartTap, and
     everything below is computed from those two public methods —
     priceToCoordinate for the y axis, logicalToCoordinate for the x. The
     bundle does not know this exists and does not have to.

     WHY logicalToCoordinate AND NOT timeToCoordinate
     timeToCoordinate answers null for any timestamp that is not exactly a
     point on the scale. Pattern pivots and chart candles come from the same
     history so they should always match — but "should always match" is how
     every seam in this project has broken so far. Matching the pivot to its
     nearest candle and asking for that candle's logical coordinate is right
     when the timestamps agree and still right, to within one bar, when a
     timezone or a resample has moved them.

     The overlay is on until the reader turns it off with the Patterns chip,
     and remembers that. What it draws is kept sparse on purpose: a chart
     covered in every line that could be drawn is worse than a plain one.
     ====================================================================== */

  story.onChange(function (R) { renderStory(R); summary(state.data); });

  var overlay = (function () {
    var KEY = "altaha.patterns.overlay";
    var cv = null, ctx = null, chip = null, timer = null, raf = null, sig = "";
    var on = (function () {
      try { return localStorage.getItem(KEY) !== "0"; } catch (e) { return true; }
    })();

    /* Colours and the label face are tokens, asked for at draw time so the
       overlay follows the theme. */
    function tok(name) {
      if (window.AltahaTheme) return window.AltahaTheme.color(name);
      try {
        return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
      } catch (e) { return ""; }
    }
    function labelFont() {
      var T = window.AltahaTheme ? window.AltahaTheme.chart() : null;
      return T ? "600 " + T.axisSize + "px " + T.fontSans : "";
    }

    function tap() {
      var T = window.AltahaChartTap;
      return (T && T.ready()) ? T.get() : null;
    }

    /* The candle nearest a pivot's timestamp, as a logical index. */
    function indexAt(times, t) {
      if (!times.length || t == null) return null;
      var lo = 0, hi = times.length - 1;
      if (t <= times[0]) return 0;
      if (t >= times[hi]) return hi;
      while (hi - lo > 1) {
        var mid = (lo + hi) >> 1;
        if (times[mid] <= t) lo = mid; else hi = mid;
      }
      return (t - times[lo] <= times[hi] - t) ? lo : hi;
    }

    function host() { return document.getElementById("cw-price"); }

    function ensure() {
      var box = host();
      if (!box) return false;
      if (!cv || cv.parentNode !== box) {
        cv = document.createElement("canvas");
        cv.id = "cw-pat-ov";
        cv.className = "cw-patov";
        /* Below the drawing canvas (z-index 6) so a user's own trendline is
           always on top of ours, and click-through in every case. */
        cv.style.cssText = "position:absolute;inset:0;z-index:5;pointer-events:none";
        box.appendChild(cv);
        ctx = cv.getContext("2d");
      }
      return !!ctx;
    }

    function size() {
      var box = host();
      if (!box || !cv) return false;
      var dpr = window.devicePixelRatio || 1;
      var w = box.clientWidth, h = box.clientHeight;
      if (!w || !h) return false;
      if (cv.width !== Math.round(w * dpr) || cv.height !== Math.round(h * dpr)) {
        cv.width = Math.round(w * dpr);
        cv.height = Math.round(h * dpr);
        cv.style.width = w + "px";
        cv.style.height = h + "px";
      }
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, w, h);
      return true;
    }

    /* A joined polyline reads as the shape for the shapes that ARE a line —
       a cup, a double bottom, shoulders. A triangle's pivots alternate between
       two trendlines, and joining them in time order draws a zigzag that looks
       nothing like a triangle. Those get their two fitted lines instead. */
    function isPolyline(name) {
      var n = String(name || "").toLowerCase();
      return !/triangle|rectangle|channel|wedge|flag/.test(n);
    }

    function fit(pts) {
      var n = pts.length;
      if (n < 2) return null;
      var mx = 0, my = 0, i;
      for (i = 0; i < n; i++) { mx += pts[i][0]; my += pts[i][1]; }
      mx /= n; my /= n;
      var num = 0, den = 0;
      for (i = 0; i < n; i++) {
        num += (pts[i][0] - mx) * (pts[i][1] - my);
        den += (pts[i][0] - mx) * (pts[i][0] - mx);
      }
      if (!den) return null;
      var m = num / den;
      return [m, my - m * mx];
    }

    function colourFor(direction) {
      if (direction === "bullish") return tok("--gain");
      if (direction === "bearish") return tok("--loss");
      return tok("--text-secondary");
    }

    function dash(c, a, b, colour, width) {
      c.save();
      c.setLineDash([7, 6]);
      c.strokeStyle = colour;
      c.lineWidth = width || 1.5;
      c.beginPath();
      c.moveTo(a[0], a[1]);
      c.lineTo(b[0], b[1]);
      c.stroke();
      c.restore();
    }

    /* A raised box with primary ink in both themes. The shape's own line
       carries the direction colour; the words do not need to. */
    function label(c, text, x, y, colour, right) {
      c.save();
      var face = labelFont();
      if (face) c.font = face;
      var w = c.measureText(text).width;
      if (right) x -= w;
      c.fillStyle = tok("--surface-raised");
      c.fillRect(x - 4, y - 12, w + 8, 16);
      c.strokeStyle = tok("--border");
      c.lineWidth = 1;
      c.strokeRect(x - 3.5, y - 11.5, w + 7, 15);
      c.fillStyle = tok("--text-primary");
      c.fillText(text, x, y);
      c.restore();
    }

    function paint() {
      if (!on) { if (cv && ctx) size(); return; }
      if (!ensure() || !size()) return;
      var d = state.data;
      var T = tap();
      if (!T) return;
      var box = host();

      /* The story first. When it has something to say, the server's single
         shape is not drawn over it: two readings of one chart on one canvas
         is the scribble this overlay was always meant to avoid, and the
         server's reading is in full in the panel underneath. */
      var Th = window.AltahaTheme ? window.AltahaTheme.chart() : null;
      var told = false;
      try {
        told = story.paint(ctx, T, box, tok,
          function (colour, a) { return window.AltahaTheme ? window.AltahaTheme.alpha(colour, a) : colour; },
          { size: Th ? Th.axisSize : 11, sans: Th ? Th.fontSans : "sans-serif" });
      } catch (e) { told = false; }
      if (told) return;

      if (!d || !d.available || !d.patterns || !d.patterns.length) return;

      var ts = T.chart.timeScale();
      var wide = box.clientWidth;

      /* Only the two strongest shapes. Every detected pattern at once turns
         the chart into a scribble, and the panel below has the rest. */
      d.patterns.slice(0, 2).forEach(function (p, k) {
        var colour = colourFor(p.direction);
        var pts = [];
        (p.points || []).forEach(function (pt) {
          if (pt.price == null) return;
          var i = pt.t != null ? indexAt(T.times, pt.t) : null;
          if (i == null) return;
          var x = ts.logicalToCoordinate(i);
          var y = T.series.priceToCoordinate(pt.price);
          if (x == null || y == null) return;
          pts.push([x, y, pt.label || "", i]);
        });
        if (!pts.length) return;

        ctx.save();
        ctx.lineJoin = "round";
        ctx.lineCap = "round";
        ctx.globalAlpha = k ? 0.55 : 1;

        if (isPolyline(p.name)) {
          if (pts.length > 1) {
            ctx.strokeStyle = colour;
            ctx.lineWidth = 2.2;
            ctx.beginPath();
            ctx.moveTo(pts[0][0], pts[0][1]);
            for (var i = 1; i < pts.length; i++) ctx.lineTo(pts[i][0], pts[i][1]);
            ctx.stroke();
          }
        } else {
          var mid = pts.reduce(function (a, q) { return a + q[1]; }, 0) / pts.length;
          /* y grows downward, so "above the midline" is the SMALLER y. */
          [pts.filter(function (q) { return q[1] <= mid; }),
           pts.filter(function (q) { return q[1] > mid; })].forEach(function (group) {
            if (group.length < 2) return;
            var f = fit(group.map(function (q) { return [q[0], q[1]]; }));
            if (!f) return;
            var xs = group.map(function (q) { return q[0]; });
            var x0 = Math.min.apply(null, xs), x1 = Math.max.apply(null, xs);
            /* Extended a little to the right, dashed, because a trendline
               projected forward is an extrapolation and should not be drawn
               as though it were data. */
            var x2 = Math.min(wide - 4, x1 + (x1 - x0) * 0.35);
            ctx.strokeStyle = colour;
            ctx.lineWidth = 2;
            ctx.beginPath();
            ctx.moveTo(x0, f[0] * x0 + f[1]);
            ctx.lineTo(x1, f[0] * x1 + f[1]);
            ctx.stroke();
            dash(ctx, [x1, f[0] * x1 + f[1]], [x2, f[0] * x2 + f[1]], colour, 2);
          });
        }

        pts.forEach(function (q) {
          ctx.beginPath();
          ctx.arc(q[0], q[1], 4.5, 0, Math.PI * 2);
          ctx.fillStyle = tok("--surface");
          ctx.fill();
          ctx.lineWidth = 2.4;
          ctx.strokeStyle = colour;
          ctx.stroke();
          if (q[2] && !k) label(ctx, q[2], q[0] + 7, q[1] - 7, colour);
        });

        /* The trigger and the invalidation, as levels. These are on the site,
           beside the base rate and the disclaimer that qualify them — unlike
           the share card, which carries neither and so carries no levels. */
        if (!k) {
          [[p.trigger, "confirms " + (p.direction === "bearish" ? "below" : "above")],
           [p.invalidation, "invalid at"]].forEach(function (lv) {
            if (lv[0] == null) return;
            var y = T.series.priceToCoordinate(lv[0]);
            if (y == null) return;
            dash(ctx, [0, y], [wide, y], colour, 1.4);
            /* Right-aligned. The workspace's own OHLC legend sits at the top
               left, and a level near the top of the range put its label
               underneath that legend — drawn, invisible, indistinguishable
               from not drawn at all. */
            label(ctx, lv[1] + " " + Number(lv[0]).toFixed(2), wide - 10, y - 5,
                  colour, true);
          });
        }
        ctx.restore();
      });

      /* Whose shape this is, so a screenshot is self-describing. Lifted clear
         of the time axis: the axis is part of the chart's own canvas and
         drawing the caption over it made both unreadable. */
      var axis = 26;
      try { axis = ts.height() || 26; } catch (e) {}
      var top = d.patterns[0];
      label(ctx, top.name + " · " + top.status + " · " + top.confidence + " shape match",
            10, box.clientHeight - axis - 10, colourFor(top.direction));
    }

    function draw() {
      if (raf) return;
      raf = requestAnimationFrame(function () { raf = null; try { paint(); } catch (e) {} });
    }

    /* A vertical drag on the price scale fires no event the chart exposes, so
       a cheap signature poll catches it — the same trick the charting bundle
       uses on itself for exactly the same reason. */
    function signature() {
      var T = tap();
      var box = host();
      if (!T || !box) return "";
      var r = null;
      try { r = T.chart.timeScale().getVisibleLogicalRange(); } catch (e) {}
      var y = null;
      try {
        var last = T.rows[T.rows.length - 1];
        if (last) y = T.series.priceToCoordinate(last.close);
      } catch (e) {}
      return (r ? r.from.toFixed(2) + "," + r.to.toFixed(2) : "") + "|" + y +
             "|" + box.clientWidth + "x" + box.clientHeight + "|" + (state.data ? 1 : 0);
    }

    function tick() {
      var view = document.getElementById("view-charts");
      if (!view || getComputedStyle(view).display === "none") return;
      if (!on) return;
      var sg = signature();
      if (sg === sig) return;
      sig = sg;
      draw();
    }

    function set(next) {
      on = !!next;
      try { localStorage.setItem(KEY, on ? "1" : "0"); } catch (e) {}
      if (chip) {
        chip.classList.toggle("on", on);
        chip.setAttribute("aria-pressed", on ? "true" : "false");
      }
      sig = "";
      if (!on && ctx) { ensure(); size(); }
      else draw();
    }

    /* The toggle, and the share button beside it. Both are appended to the
       workspace's own footer so they sit with the indicator chips rather than
       in a second bar of their own. The bundle's footer handler filters on
       button[data-i], so neither of these reaches it. */
    function mount() {
      var foot = document.querySelector("#view-charts .cw-foot");
      if (!foot) return;
      if (!chip || chip.parentNode !== foot) {
        chip = document.createElement("button");
        chip.type = "button";
        chip.className = "cw-chip" + (on ? " on" : "");
        chip.setAttribute("data-pat", "1");
        chip.setAttribute("aria-pressed", on ? "true" : "false");
        chip.title = "Mark trendlines, levels, ranges and breakouts on the chart";
        chip.textContent = "Patterns";
        chip.addEventListener("click", function (ev) {
          ev.stopPropagation();
          set(!on);
        });
        var note = document.getElementById("cw-note");
        foot.insertBefore(chip, note || null);
      }
      if (!document.getElementById("cw-share")) {
        var sh = document.createElement("button");
        sh.type = "button";
        sh.id = "cw-share";
        sh.className = "cw-chip";
        sh.setAttribute("data-share-chart", "1");
        sh.textContent = "Share chart";
        sh.title = "Post this chart, with the shape drawn on it";
        sh.addEventListener("click", function (ev) {
          ev.stopPropagation();
          if (!window.AltahaShare) return;
          var d = state.data;
          var top = (d && d.patterns && d.patterns[0]) || null;
          window.AltahaShare.open({
            kind: "chart",
            ticker: currentSymbol() || state.sym,
            range: currentRange(),
            pattern: top ? { name: top.name, status: top.status, confidence: top.confidence } : null
          });
        });
        var note2 = document.getElementById("cw-note");
        foot.insertBefore(sh, note2 || null);
      }
    }

    function boot() {
      mount();
      if (!timer) timer = setInterval(tick, 140);
      if (window.AltahaChartTap && window.AltahaChartTap.watch) {
        window.AltahaChartTap.watch(function () { sig = ""; draw(); });
      }
      window.addEventListener("resize", function () { sig = ""; draw(); });
      window.addEventListener("altaha:theme", function () { sig = ""; draw(); });
    }

    /* The workspace mounts asynchronously, and on a slow connection so does
       the charting library. Retry until the footer exists rather than
       assuming a timing that holds on a fast machine. */
    (function wait(n) {
      if (document.querySelector("#view-charts .cw-foot")) { boot(); return; }
      if (n > 60) return;
      setTimeout(function () { wait(n + 1); }, 400);
    })(0);

    return { draw: draw, set: set, isOn: function () { return on; } };
  })();

  /* ---- load ------------------------------------------------------------ */

  /* A symbol or timeframe switched while a read was still out used to be
     dropped: the poll below had already noted it as seen, so the panel stayed
     on the previous stock. The newest request is kept and run when the one in
     flight returns, and an answer for anything else is not painted. */
  var wanted = null;

  async function load(sym, range) {
    var el = host();
    if (!el || !sym) return;
    if (state.busy) {
      wanted = (sym === state.sym && (range || state.range) === state.range)
        ? null : { sym: sym, range: range };
      return;
    }
    state.busy = true;
    wanted = null;
    state.sym = sym;
    state.range = range || state.range;

    el.innerHTML = '<div class="patload">Reading the chart for ' + esc(sym) +
                   " on the " + esc(state.range) + " timeframe…</div>";
    try {
      var url = API + "/patterns?ticker=" + encodeURIComponent(sym) +
                "&range=" + encodeURIComponent(state.range);
      var r = await fetch(url);
      var d = await r.json();
      if (wanted) return;                 // the finally below runs the newer one
      var shown = currentSymbol();
      if (shown && shown !== sym) return; // the chart has moved on; the poll follows it
      if (!r.ok) {
        el.innerHTML = '<div class="patload">' + esc(d.detail || "Couldn't read patterns.") + "</div>";
        return;
      }
      if (!d.available) {
        summary(null);
        state.data = null;
        overlay.draw();
        el.innerHTML = '<div class="patload">' + esc(d.message || "Not enough history.") + "</div>";
        return;
      }
      summary(d);
      state.data = d;
      overlay.draw();
      el.innerHTML =
        '<div class="pathdr"><h3>Patterns on the ' + esc(d.timeframe) + " chart</h3>" +
        "<span>" + esc(d.symbol) + " · " + esc(d.as_of) + " · last " + rupee(d.last_close) +
        " · ATR " + rupee(d.atr) + "</span></div>" +
        (d.count
          ? d.patterns.map(patternHTML).join("")
          : '<div class="patload">No textbook pattern on this timeframe right now. That is the ' +
            "usual answer: most stocks, most days, are not in one, and a detector that " +
            "always finds something has stopped detecting.</div>") +
        forwardHTML(d.forward) +
        '<p class="patdisc">' + esc(d.disclaimer) + "</p>";
    } catch (e) {
      if (!wanted) el.innerHTML = '<div class="patload">Engine unreachable. It may be waking up.</div>';
    } finally {
      state.busy = false;
      if (wanted) { var next = wanted; wanted = null; load(next.sym, next.range); }
    }
  }

  /* ---- wiring ----------------------------------------------------------
     The chart workspace owns the symbol box and the timeframe bar, and it is
     built by an eval'd bundle this file must not reach into. Listening to the
     controls is enough, and it keeps the two independent. */

  /* BUGFIX: these selectors were written for the full-window chart page
     (?chart=SYMBOL), whose controls are #fcinput / #fctfbar. The Charts TAB
     builds a different workspace whose ids are all cw-* — #cw-in for the
     symbol, #cw-go for Load, #cw-tfs for the timeframes, with the active one
     carrying .on rather than .active.

     So on the tab itself currentSymbol() returned null, refresh() did nothing,
     and the panel was never populated. It only ever worked when the URL
     happened to carry ?charts=SYMBOL, which is exactly how it was tested. */
  function currentSymbol() {
    /* The workspace says which symbol its chart is showing. Its box is only
       what is being typed, and reading that asked for patterns on "IN" and
       "INF" on the way to INFY. */
    var ws = window.AltahaCharts, box = document.getElementById("cw-in");
    var loaded = box && ws && typeof ws.sym === "function" ? ws.sym() : null;
    if (loaded) return String(loaded).trim().toUpperCase();
    var i = box || document.getElementById("fcinput");
    if (box && ws && typeof ws.sym === "function") i = null;
    if (i && i.value && i.value.trim()) return i.value.trim().toUpperCase();
    try {
      var q = new URLSearchParams(location.search);
      return (q.get("charts") || q.get("chart") || "").toUpperCase() || null;
    } catch (e) { return null; }
  }

  function currentRange() {
    var on = document.querySelector("#cw-tfs button.on, #fctfbar .tf.active");
    /* data-api is the candle size the backend knows; the workspace also has
       sizes it builds itself (3m, 30m, 2H, 1M) that /chart/patterns would
       refuse. */
    return (on && on.dataset && (on.dataset.api || on.dataset.r)) || "1D";
  }

  /* Rather than guessing every control that might change the symbol, watch
     what the controls produce. One cheap comparison a second is immune to the
     workspace being rebuilt, renamed, or driven from code we do not own —
     which is precisely how the selector bug above went unnoticed. */
  var lastKey = null;
  function poll() {
    var view = document.getElementById("view-charts");
    if (!view || getComputedStyle(view).display === "none") return;
    var s = currentSymbol();
    if (!s) return;
    var key = s + "|" + currentRange();
    if (key === lastKey) return;
    lastKey = key;
    load(s, currentRange());
  }

  function refresh() { lastKey = null; poll(); }
  setInterval(poll, 1000);

  /* First paint once the workspace has mounted and loaded its own data. */
  function boot(tries) {
    if (!document.getElementById("view-charts")) {
      if ((tries || 0) < 30) return setTimeout(function () { boot((tries || 0) + 1); }, 400);
      return;
    }
    refresh();
  }
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", function () { setTimeout(boot, 1200); });
  } else {
    setTimeout(boot, 1200);
  }
  window.AltahaPatterns = {
    refresh: refresh, load: load,
    data: function () { return state.data; },
    /* What is marked on the chart now: chart-story.js's reading of the
       candles on screen. For tests and for anyone driving the chart. */
    story: function () { return story.current(); },
    overlay: overlay
  };
})();
