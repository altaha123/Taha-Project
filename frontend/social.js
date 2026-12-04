/* ===========================================================================
   cards.js — Instagram card renderer.

   Pure Canvas 2D. No html2canvas, no SVG-to-image, no server rendering.

   Why not SVG. The obvious approach is to build an <svg>, load it into an
   <img>, and drawImage it. It silently loses every custom font: an SVG loaded
   through an img tag cannot reach the page's fonts, so the display face comes
   out as Times and the whole identity evaporates. There is no error. You just
   get an ugly card.

   Why not server-side. Rendering PNGs on the 512 MB Render instance means
   Pillow plus font files plus memory per request, on a box already running a
   scanner and two pollers. The browser has the fonts loaded and an idle GPU.

   So: draw directly on a canvas at 1080 wide, export with toBlob. The only
   real cost is that everything — word wrap, fitting, alignment — is manual.
   That is what most of this file is.

   Exposes window.AltahaCards = { render, download, FORMATS }.
   =========================================================================== */
(function (global) {
  'use strict';

  var FORMATS = {
    portrait: { w: 1080, h: 1350, label: 'Feed 4:5' },
    square:   { w: 1080, h: 1080, label: 'Square' },
    story:    { w: 1080, h: 1920, label: 'Story' }
  };

  /* The card's palette is the brand's, read from tokens.css when the card is
     drawn. A card has its own Light / Dark switch, so it asks for the tokens
     of the theme it was told to use, whichever theme the site is in: an
     exported PNG must not flip because the person exporting it reads at night. */
  var ROLES = { paper: '--bg', ink: '--text-primary', mute: '--text-muted',
                gold: '--highlight-text', goldLine: '--highlight', rule: '--border' };
  function themeTokens(theme) {
    var out = {};
    try {
      [].forEach.call(document.styleSheets, function (sheet) {
        var rules;
        try { rules = sheet.cssRules; } catch (e) { return; }
        [].forEach.call(rules || [], function (rule) {
          var sel = String(rule.selectorText || '').replace(/['"\s]/g, '');
          if (sel !== ':root' && !(theme === 'dark' && sel === ':root[data-theme=dark]')) return;
          for (var i = 0; i < rule.style.length; i++) {
            var name = rule.style[i];
            if (name.indexOf('--') === 0) out[name] = rule.style.getPropertyValue(name).trim();
          }
        });
      });
    } catch (e) {}
    return out;
  }
  function palette(theme) {
    var tokens = themeTokens(theme === 'dark' ? 'dark' : 'light');
    var site = global.AltahaTheme, P = {};
    Object.keys(ROLES).forEach(function (role) {
      P[role] = tokens[ROLES[role]] || (site ? site.color(ROLES[role]) : '');
    });
    return P;
  }

  /* Fraunces for the headline and the figures, Inter for everything else,
     both named by their tokens. */
  var DISPLAY = 'serif', SANS = 'sans-serif';
  function faces() {
    var site = global.AltahaTheme;
    if (!site) return;
    DISPLAY = site.font('--font-display');
    SANS = site.font('--font-sans');
  }

  /* Sizes below are pixels of the exported image, 1080 across. */
  function font(size, family, weight) {
    return (weight ? weight + ' ' : '') + Math.round(size) + 'px ' + family; // theme-ok: canvas pixels of a fixed-size export
  }

  /* ---- text measurement and wrapping ---------------------------------- */

  function wrap(ctx, text, maxWidth) {
    var words = String(text || '').split(/\s+/).filter(Boolean);
    var lines = [], line = '';
    for (var i = 0; i < words.length; i++) {
      var probe = line ? line + ' ' + words[i] : words[i];
      if (ctx.measureText(probe).width > maxWidth && line) {
        lines.push(line);
        line = words[i];
      } else {
        line = probe;
      }
    }
    if (line) lines.push(line);
    return lines;
  }

  /* Shrink until the block fits the space it has been given. A filing
     restatement can be one clause or four; a fixed size would either clip the
     long ones or make the short ones look lost. */
  function fitText(ctx, text, opts) {
    var size = opts.max;
    while (size >= opts.min) {
      ctx.font = font(size, opts.family, opts.weight);
      var lines = wrap(ctx, text, opts.width);
      var lh = size * (opts.lineHeight || 1.28);
      if (lines.length * lh <= opts.height) {
        return { size: size, lines: lines, lineHeight: lh, height: lines.length * lh };
      }
      size -= 2;
    }
    ctx.font = font(opts.min, opts.family, opts.weight);
    var l = wrap(ctx, text, opts.width);
    var lhm = opts.min * (opts.lineHeight || 1.28);
    var maxLines = Math.max(1, Math.floor(opts.height / lhm));
    if (l.length > maxLines) {
      l = l.slice(0, maxLines);
      l[maxLines - 1] = l[maxLines - 1].replace(/[\s,.;:]+$/, '') + '…';
    }
    return { size: opts.min, lines: l, lineHeight: lhm, height: l.length * lhm };
  }

  function drawLines(ctx, block, x, y, color) {
    ctx.fillStyle = color;
    ctx.font = font(block.size, block._family, block._weight);
    for (var i = 0; i < block.lines.length; i++) {
      ctx.fillText(block.lines[i], x, y + block.lineHeight * (i + 0.78));
    }
    return y + block.height;
  }

  function measured(ctx, text, opts) {
    var b = fitText(ctx, text, opts);
    b._family = opts.family; b._weight = opts.weight;
    return b;
  }

  /* ---- chrome --------------------------------------------------------- */

  function drawEyebrow(ctx, parts, x, y, P, size) {
    ctx.font = font(size, SANS, '500');
    ctx.textBaseline = 'alphabetic';
    var cx = x;
    for (var i = 0; i < parts.length; i++) {
      var p = parts[i];
      if (!p || !p.text) continue;
      ctx.fillStyle = p.gold ? P.gold : P.mute;
      var t = String(p.text).toUpperCase();
      ctx.fillText(t, cx, y);
      var w = ctx.measureText(t).width;
      if (p.gold) {
        ctx.fillStyle = P.goldLine;
        ctx.fillRect(cx, y + size * 0.34, w, 2);
      }
      cx += w;
      if (i < parts.length - 1) {
        ctx.fillStyle = P.mute;
        ctx.fillText('  ·  ', cx, y);
        cx += ctx.measureText('  ·  ').width;
      }
    }
  }

  function drawRule(ctx, x, y, w, P) {
    ctx.fillStyle = P.rule;
    ctx.fillRect(x, y, w, 1);
  }

  /* The one deliberate flourish: a cognac arc in the corner, drawn in
     --highlight. Strokes and arcs only, never text. */
  function drawMark(ctx, W, H, P, pad) {
    ctx.save();
    ctx.strokeStyle = P.goldLine;
    ctx.lineWidth = 2;
    ctx.globalAlpha = 0.42;
    ctx.beginPath();
    ctx.arc(W + 40, -40, 250, Math.PI * 0.5, Math.PI * 1.0);
    ctx.stroke();
    ctx.globalAlpha = 0.18;
    ctx.beginPath();
    ctx.arc(W + 40, -40, 320, Math.PI * 0.5, Math.PI * 1.0);
    ctx.stroke();
    ctx.restore();
  }

  function drawFooter(ctx, W, H, P, pad, handle) {
    var fy = H - pad;
    drawRule(ctx, pad, fy - 74, W - pad * 2, P);
    ctx.font = font(25, SANS, '500');
    ctx.fillStyle = P.mute;
    ctx.textAlign = 'left';
    ctx.fillText(handle || '@altaha.screener', pad, fy - 26);
    ctx.textAlign = 'right';
    ctx.font = font(22, SANS, '400');
    ctx.fillText('NOT INVESTMENT ADVICE', W - pad, fy - 26);
    ctx.textAlign = 'left';
  }

  /* ---- filing card ---------------------------------------------------- */

  function renderFiling(ctx, item, F, P, opts) {
    var W = F.w, H = F.h, pad = 88;
    var inner = W - pad * 2;
    var r = item.restated || {};

    ctx.fillStyle = P.paper;
    ctx.fillRect(0, 0, W, H);
    drawMark(ctx, W, H, P, pad);

    var y = pad + 34;
    drawEyebrow(ctx, [
      { text: item.category_label || 'Filing', gold: true },
      { text: item.exchange || 'BSE' },
      { text: item.time_ist || '' }
    ], pad, y, P, 24);

    y += 62;

    // Ticker, the largest thing on the card. It is what someone scrolling sees.
    var ticker = item.symbol || '';
    if (ticker) {
      ctx.font = font(104, DISPLAY, '400');
      ctx.fillStyle = P.ink;
      ctx.fillText(ticker, pad, y + 82);
      y += 110;
    }

    // Company name, quiet, under the ticker.
    var nameBlock = measured(ctx, item.company || '', {
      family: SANS, weight: '400', min: 26, max: 32,
      width: inner, height: 84, lineHeight: 1.3
    });
    y = drawLines(ctx, nameBlock, pad, y, P.mute) + 40;

    drawRule(ctx, pad, y, inner, P);
    y += 54;

    // The restatement, optically centred between the rule and the source line.
    var regionTop = y;
    var regionBottom = H - pad - 150;
    var figs = (r.figures || '').trim();
    var figsHeight = figs ? 96 : 0;
    var regionHeight = regionBottom - regionTop - figsHeight;

    var body = measured(ctx, r.body || item.headline || '', {
      family: DISPLAY, weight: '400', min: 38, max: 78,
      width: inner, height: regionHeight, lineHeight: 1.22
    });

    var contentHeight = body.height + figsHeight;
    y = regionTop + Math.max(0, (regionBottom - regionTop - contentHeight) / 2);
    y = drawLines(ctx, body, pad, y, P.ink);

    if (figs) {
      y += 58;
      ctx.font = font(34, SANS, '500');
      ctx.fillStyle = P.goldLine;
      ctx.fillRect(pad, y - 34, 3, 46);
      ctx.fillStyle = P.gold;
      ctx.fillText(figs, pad + 24, y);
    }

    // Source line sits on the footer rule, not floating after the body.
    ctx.font = font(23, SANS, '400');
    ctx.fillStyle = P.mute;
    var src = 'SOURCE: ' + (item.exchange || 'BSE') + ' FILING' +
              (item.pdf ? ' · PDF LINKED IN BIO' : '');
    ctx.fillText(src, pad, H - pad - 108);

    drawFooter(ctx, W, H, P, pad, opts.handle);
  }

  /* ---- news card ------------------------------------------------------ */

  function renderNews(ctx, c, F, P, opts) {
    var W = F.w, H = F.h, pad = 88;
    var inner = W - pad * 2;
    var lead = c.lead || {};

    ctx.fillStyle = P.paper;
    ctx.fillRect(0, 0, W, H);
    drawMark(ctx, W, H, P, pad);

    var y = pad + 34;
    drawEyebrow(ctx, [
      { text: (c.themes && c.themes[0]) || 'Markets', gold: true },
      { text: lead.when_ist || '' }
    ], pad, y, P, 24);

    y += 74;

    /* The corroboration count, given real estate. It is the only thing on this
       card that is mine rather than the publication's, so it gets the number
       treatment: big figure, small label. */
    var n = c.corroboration || 1;
    ctx.font = font(150, DISPLAY, '400');
    ctx.fillStyle = n >= 3 ? P.gold : P.mute;
    ctx.fillText(String(n), pad, y + 118);
    var nw = ctx.measureText(String(n)).width;
    ctx.font = font(30, SANS, '500');
    ctx.fillStyle = P.mute;
    ctx.fillText(n === 1 ? 'OUTLET' : 'OUTLETS', pad + nw + 28, y + 76);
    ctx.font = font(24, SANS, '400');
    ctx.fillText(n >= 3 ? 'CARRYING THIS' : (c.speculative ? 'UNCONFIRMED' : 'SO FAR'),
                 pad + nw + 28, y + 112);
    y += 170;

    drawRule(ctx, pad, y, inner, P);
    y += 58;

    // Centre the whole block — headline, attribution and the "also carried by"
    // line together. Centring only the headline reserved the trailing space
    // twice and left a third of the card empty.
    var sourceTop = H - pad - 170;
    var alsoText = (c.publications && c.publications.length > 1)
      ? 'Also carried by ' + c.publications.slice(1).join(', ') + '.' : '';

    var head = measured(ctx, '\u201C' + (lead.title || '') + '\u201D', {
      family: DISPLAY, weight: '400', min: 40, max: 76,
      width: inner, height: sourceTop - y - 120, lineHeight: 1.2
    });

    var alsoBlock = null;
    if (alsoText) {
      alsoBlock = measured(ctx, alsoText, {
        family: SANS, weight: '400', min: 20, max: 24,
        width: inner, height: 80, lineHeight: 1.35
      });
    }

    var attribGap = 52, attribH = 30;
    var total = head.height + attribGap + attribH + (alsoBlock ? 16 + alsoBlock.height : 0);
    y = y + Math.max(0, (sourceTop - y - total) / 2);

    y = drawLines(ctx, head, pad, y, P.ink);

    y += attribGap;
    ctx.font = font(28, SANS, '400');
    ctx.fillStyle = P.mute;
    ctx.fillText(lead.publication || '', pad, y);

    if (alsoBlock) {
      y += 16;
      drawLines(ctx, alsoBlock, pad, y, P.mute);
    }

    ctx.font = font(23, SANS, '400');
    ctx.fillStyle = P.mute;
    ctx.fillText('HEADLINE AS PUBLISHED · LINK IN BIO', pad, H - pad - 108);

    drawFooter(ctx, W, H, P, pad, opts.handle);
  }

  /* ---- daily wrap ----------------------------------------------------- */

  function renderWrap(ctx, data, F, P, opts) {
    var W = F.w, H = F.h, pad = 88;
    var inner = W - pad * 2;

    ctx.fillStyle = P.paper;
    ctx.fillRect(0, 0, W, H);
    drawMark(ctx, W, H, P, pad);

    var y = pad + 34;
    drawEyebrow(ctx, [{ text: 'Daily wrap', gold: true }, { text: data.date || '' }], pad, y, P, 24);

    y += 84;
    ctx.font = font(88, DISPLAY, '400');
    ctx.fillStyle = P.ink;
    ctx.fillText('Today’s filings', pad, y + 68);
    y += 128;

    drawRule(ctx, pad, y, inner, P);
    y += 30;

    var rows = data.rows || [];
    for (var i = 0; i < rows.length && i < 7; i++) {
      var rowY = y + 92;
      ctx.font = font(58, DISPLAY, '400');
      ctx.fillStyle = P.gold;
      var num = String(rows[i].count);
      ctx.fillText(num, pad, rowY);
      ctx.font = font(31, SANS, '400');
      ctx.fillStyle = P.ink;
      ctx.fillText(rows[i].label, pad + Math.max(ctx.measureText(num).width, 78) + 34, rowY - 4);
      y += 104;
      drawRule(ctx, pad, y, inner, P);
    }

    if (data.note) {
      var noteBlock = measured(ctx, data.note, {
        family: SANS, weight: '400', min: 24, max: 30,
        width: inner, height: 120, lineHeight: 1.4
      });
      drawLines(ctx, noteBlock, pad, H - pad - 250, P.mute);
    }

    drawFooter(ctx, W, H, P, pad, opts.handle);
  }


  /* ═══ REEL ═══════════════════════════════════════════════════════════
     A 1080x1920 vertical video, drawn frame by frame on a canvas and
     recorded off canvas.captureStream() with MediaRecorder. No server, no
     ffmpeg, no upload of your data anywhere.

     Format: Chrome and Safari can now record MP4 (avc1), which Instagram
     accepts directly. Where they cannot, this falls back to WebM and says
     so — WebM will not upload to Instagram, so you would need to convert
     it. The button reports which one you got rather than leaving you to
     discover it at the upload screen.

     Nine seconds: a beat to read the ticker, the sentence revealing a word
     at a time, the figure landing, then the source card.                */

  function reelFrames(ctx, W, H, P, data, t) {
    var pad = 96;
    var ease = function (x) { return 1 - Math.pow(1 - Math.min(Math.max(x, 0), 1), 3); };

    ctx.fillStyle = P.paper; ctx.fillRect(0, 0, W, H);

    // a cognac rule sweeping across behind everything
    var sweep = ease(t / 1.1);
    ctx.save(); ctx.globalAlpha = 0.35;
    ctx.strokeStyle = P.goldLine; ctx.lineWidth = 3;
    ctx.beginPath(); ctx.moveTo(0, 300); ctx.lineTo(W * sweep, 300); ctx.stroke();
    ctx.restore();

    // mark
    var mk = ease((t - 0.15) / 0.7);
    if (mk > 0) {
      ctx.save(); ctx.globalAlpha = mk;
      var mx = W / 2 - 46, my = 150, sz = 92;
      ctx.fillStyle = P.ink;
      if (ctx.roundRect) { ctx.beginPath(); ctx.roundRect(mx, my, sz, sz, 20); ctx.fill(); }
      else ctx.fillRect(mx, my, sz, sz);
      ctx.strokeStyle = P.paper; ctx.lineWidth = 7; ctx.lineJoin = 'miter';
      ctx.beginPath(); ctx.moveTo(mx + 28, my + 67); ctx.lineTo(mx + 46, my + 25);
      ctx.lineTo(mx + 64, my + 67); ctx.stroke();
      ctx.strokeStyle = P.goldLine;
      ctx.beginPath(); ctx.moveTo(mx + 34, my + 52); ctx.lineTo(mx + 58, my + 52); ctx.stroke();
      ctx.restore();
    }

    // ticker + tag
    var tk = ease((t - 0.5) / 0.7);
    if (tk > 0) {
      ctx.save(); ctx.globalAlpha = tk;
      ctx.textAlign = 'center';
      ctx.font = '600 30px ' + SANS; ctx.fillStyle = P.gold; // theme-ok: canvas pixels of a fixed-size export
      ctx.fillText((data.category_label || 'Filing').toUpperCase(), W / 2, 380);
      ctx.font = '400 128px ' + DISPLAY; ctx.fillStyle = P.ink; // theme-ok: canvas pixels of a fixed-size export
      ctx.fillText(data.symbol || '', W / 2, 510);
      ctx.font = '400 30px ' + SANS; ctx.fillStyle = P.mute; // theme-ok: canvas pixels of a fixed-size export
      ctx.fillText(data.company || '', W / 2, 562);
      ctx.restore();
    }

    // the sentence, a word at a time
    var r = data.restated || {};
    var words = String(r.body || '').split(/\s+/).filter(Boolean);
    var shown = Math.floor(Math.max(0, (t - 1.25)) / 0.13);
    if (shown > 0) {
      ctx.textAlign = 'left';
      ctx.font = '400 62px ' + DISPLAY; // theme-ok: canvas pixels of a fixed-size export
      var lines = wrap(ctx, words.slice(0, shown).join(' '), W - pad * 2);
      var all = wrap(ctx, words.join(' '), W - pad * 2);
      var blockH = all.length * 78;
      var y0 = 700 + Math.max(0, (380 - blockH) / 2);
      ctx.fillStyle = P.ink;
      for (var i = 0; i < lines.length; i++) ctx.fillText(lines[i], pad, y0 + i * 78);
    }

    // the figure
    var fg = (r.figures || '').trim();
    if (fg) {
      var f = ease((t - Math.min(1.45 + words.length * 0.13, 5.0)) / 0.55);
      if (f > 0) {
        ctx.save(); ctx.globalAlpha = f;
        ctx.translate(0, (1 - f) * 22);
        ctx.fillStyle = P.goldLine; ctx.fillRect(pad, 1210, 4, 66);
        ctx.font = '500 50px ' + SANS; ctx.fillStyle = P.gold; // theme-ok: canvas pixels of a fixed-size export
        ctx.textAlign = 'left'; ctx.fillText(fg, pad + 30, 1260);
        ctx.restore();
      }
    }

    // A reel that stops moving looks frozen. The bar runs the whole
    // duration so there is always something alive on screen.
    ctx.fillStyle = P.rule;
    ctx.fillRect(pad, H - 96, W - pad * 2, 3);
    ctx.fillStyle = P.goldLine;
    ctx.fillRect(pad, H - 96, (W - pad * 2) * Math.min(t / 8.0, 1), 3);

    // source card
    var sc = ease((t - 5.5) / 0.7);
    if (sc > 0) {
      ctx.save(); ctx.globalAlpha = sc;
      ctx.strokeStyle = P.rule; ctx.lineWidth = 1;
      ctx.beginPath(); ctx.moveTo(pad, 1560); ctx.lineTo(W - pad, 1560); ctx.stroke();
      ctx.textAlign = 'left'; ctx.font = '400 30px ' + SANS; ctx.fillStyle = P.mute; // theme-ok: canvas pixels of a fixed-size export
      ctx.fillText('SOURCE: ' + (data.exchange || 'BSE') + ' FILING'
        + (data.time_ist ? ' \u00B7 ' + data.time_ist.toUpperCase() : ''), pad, 1622);
      ctx.font = '500 34px ' + SANS; ctx.fillStyle = P.ink; // theme-ok: canvas pixels of a fixed-size export
      ctx.fillText(data.handle || '@altaha.screener', pad, 1760);
      ctx.textAlign = 'right'; ctx.font = '400 28px ' + SANS; ctx.fillStyle = P.mute; // theme-ok: canvas pixels of a fixed-size export
      ctx.fillText('NOT INVESTMENT ADVICE', W - pad, 1760);
      ctx.restore();
    }
  }

  /* Instagram wants H.264 in MP4. Chrome will happily hand you an MP4
     container with VP9 inside it if you ask for plain "video/mp4" — the
     file extension looks right and the upload is rejected. Only an explicit
     avc1 request counts as Instagram-ready; everything else is reported
     honestly as needing conversion. */
  function pickMime() {
    var avc = ['video/mp4;codecs=avc1.42E01E', 'video/mp4;codecs=h264', 'video/mp4;codecs=avc1'];
    var fallback = ['video/webm;codecs=vp9', 'video/webm;codecs=vp8', 'video/webm', 'video/mp4'];
    if (!window.MediaRecorder) return { mime: '', ready: false };
    for (var i = 0; i < avc.length; i++) {
      if (MediaRecorder.isTypeSupported(avc[i])) return { mime: avc[i], ready: true };
    }
    for (var j = 0; j < fallback.length; j++) {
      if (MediaRecorder.isTypeSupported(fallback[j])) return { mime: fallback[j], ready: false };
    }
    return { mime: '', ready: false };
  }

  function recordReel(data, opts, onProgress) {
    return new Promise(function (resolve, reject) {
      if (!window.MediaRecorder) { reject(new Error('This browser cannot record video')); return; }
      var pick = pickMime();
      if (!pick.mime) { reject(new Error('No supported video format')); return; }
      var mime = pick.mime;

      var W = 1080, H = 1920, DUR = 8.0, FPS = 30;
      var cv = document.createElement('canvas');
      cv.width = W; cv.height = H;
      var ctx = cv.getContext('2d');
      faces(); var P = palette(opts.theme);
      var stream = cv.captureStream(FPS);
      var chunks = [];
      var rec = new MediaRecorder(stream, { mimeType: mime, videoBitsPerSecond: 8000000 });
      rec.ondataavailable = function (e) { if (e.data && e.data.size) chunks.push(e.data); };
      rec.onstop = function () {
        resolve({ blob: new Blob(chunks, { type: mime }), mime: mime, instagramReady: pick.ready });
      };
      rec.onerror = function (e) { reject(e.error || new Error('recording failed')); };

      var t0 = null;
      rec.start();
      function step(ts) {
        if (t0 === null) t0 = ts;
        var t = (ts - t0) / 1000;
        reelFrames(ctx, W, H, P, data, t);
        if (onProgress) onProgress(Math.min(t / DUR, 1));
        if (t < DUR) requestAnimationFrame(step);
        else setTimeout(function () { try { rec.stop(); } catch (e) {} }, 120);
      }
      requestAnimationFrame(step);
    });
  }

  /* ---- public --------------------------------------------------------- */

  function render(canvas, kind, data, options) {
    var opts = options || {};
    var F = FORMATS[opts.format || 'portrait'] || FORMATS.portrait;
    faces(); var P = palette(opts.theme);

    canvas.width = F.w;
    canvas.height = F.h;
    var ctx = canvas.getContext('2d');
    ctx.textBaseline = 'alphabetic';
    ctx.textAlign = 'left';

    if (kind === 'news') renderNews(ctx, data, F, P, opts);
    else if (kind === 'wrap') renderWrap(ctx, data, F, P, opts);
    else renderFiling(ctx, data, F, P, opts);

    return canvas;
  }

  function download(canvas, filename) {
    return new Promise(function (resolve, reject) {
      if (!canvas.toBlob) { reject(new Error('canvas export unsupported')); return; }
      canvas.toBlob(function (blob) {
        if (!blob) { reject(new Error('export failed')); return; }
        var url = URL.createObjectURL(blob);
        var a = document.createElement('a');
        a.href = url;
        a.download = filename || 'altaha.png';
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        setTimeout(function () { URL.revokeObjectURL(url); }, 4000);
        resolve(blob);
      }, 'image/png');
    });
  }

  global.AltahaCards = { render: render, download: download, FORMATS: FORMATS,
                         recordReel: recordReel, pickMime: pickMime,
                         _wrap: wrap, _fitText: fitText };

})(typeof window !== 'undefined' ? window : globalThis);


/* ===========================================================================
   social.js — the Social surface for Altaha Screener
   ---------------------------------------------------------------------------
   Same pattern as nav.js and scoring.js: a wrapper layer. It does not rewrite
   index.html, it does not touch the analysis page, and it injects its own CSS
   built entirely from the tokens in tokens.css.

   v2 adds the News tab. This file REPLACES the v1 from Update 5 — it is not a
   layer on top of it. The design audit already flagged five script layers
   patching one page as the reason F-03 regressed on its own; a sixth would be
   worse. One <script> line in index.html and this file is the whole feature.

   Everything here is read-and-copy by default. Approving or posting needs the
   admin key, which is typed once and kept in this browser only.
   =========================================================================== */
(function () {
  'use strict';
  if (window.__altahaSocial) return;
  window.__altahaSocial = true;

  /* ---------- where the backend lives -------------------------------- */
  function apiBase() {
    var cands = [window.API_BASE, window.API, window.BASE, window.BACKEND, window.API_URL];
    for (var i = 0; i < cands.length; i++) {
      if (typeof cands[i] === 'string' && /^https?:\/\//.test(cands[i])) {
        return cands[i].replace(/\/+$/, '');
      }
    }
    if (/localhost|127\.0\.0\.1/.test(location.host)) return 'http://127.0.0.1:8000';
    return 'https://taha-project.onrender.com';
  }
  var API = apiBase();

  var KEY_STORE = 'altaha-admin-key';
  var FILTER_STORE = 'altaha-social-filter';
  function adminKey() { try { return localStorage.getItem(KEY_STORE) || ''; } catch (e) { return ''; } }
  function setAdminKey(v) { try { localStorage.setItem(KEY_STORE, v || ''); } catch (e) {} }

  /* ---------- styles, all from tokens.css ------------------------------ */
  var CSS = `
  #altaha-social-panel{position:fixed;inset:0;z-index:9800;display:none;
    background:var(--bg);overflow-y:auto;-webkit-overflow-scrolling:touch}
  #altaha-social-panel.open{display:block}
  .as-wrap{max-width:940px;margin:0 auto;padding:var(--sp-8) 0 120px;min-height:100vh}
  .as-pad{padding:0 40px}
  @media(max-width:620px){.as-pad{padding:0 18px}}
  .as-top{display:flex;align-items:baseline;gap:12px;flex-wrap:wrap;
    border-bottom:1px solid var(--border-strong);padding-bottom:12px;margin-bottom:6px}
  .as-title{font:500 var(--fs-h1)/var(--lh-h1) var(--font-display);letter-spacing:var(--ls-heading);
    color:var(--text-primary);margin:0}
  .as-sub{font-family:var(--font-sans);font-size:var(--fs-label);
    letter-spacing:var(--ls-label);text-transform:uppercase;color:var(--text-muted)}
  .as-close{margin-left:auto;background:none;border:1px solid var(--border-strong);
    color:var(--text-secondary);border-radius:var(--r-pill);width:40px;height:40px;font-size:var(--fs-h3);
    cursor:pointer;line-height:var(--lh-none);transition:background var(--t-fast,150ms) var(--ease,ease)}
  .as-close:hover{background:var(--wash)}
  .as-close:focus-visible{outline:2px solid var(--focus-ring);outline-offset:2px}

  .as-note{font-size:var(--fs-small);line-height:var(--lh-body);color:var(--text-muted);
    margin:12px 0 16px;padding:10px 12px;border-left:2px solid var(--border-strong)}

  .as-tabs{display:flex;gap:var(--sp-6);margin:14px 0 4px;border-bottom:1px solid var(--border)}
  .as-tab{font:500 var(--fs-body)/var(--lh-none) var(--font-sans);
    min-height:var(--control-h);padding:0 2px;background:none;border:none;border-radius:0;cursor:pointer;
    color:var(--text-secondary);border-bottom:2px solid transparent;margin-bottom:-1px;
    transition:color var(--t-fast,150ms) var(--ease,ease)}
  .as-tab:hover{color:var(--text-primary)}
  .as-tab[aria-selected="true"]{color:var(--highlight-text);border-bottom-color:var(--highlight)}
  .as-tab:focus-visible{outline:2px solid var(--focus-ring);outline-offset:-2px}

  .as-corro{font-family:var(--font-sans);font-size:var(--fs-label);
    letter-spacing:var(--ls-label);padding:2px 8px;border-radius:var(--r-pill);
    border:1px solid var(--border-strong);color:var(--text-primary)}
  .as-corro.solo{border-color:var(--border);color:var(--text-muted)}
  .as-spec{font-family:var(--font-sans);font-size:var(--fs-label);
    letter-spacing:var(--ls-label);color:var(--highlight-text);text-transform:uppercase}
  .as-also{font-size:var(--fs-small);color:var(--text-muted);line-height:var(--lh-small);margin:6px 0 2px}
  .as-also a{color:var(--text-muted)}
  .as-headline{font-size:var(--fs-h3);line-height:var(--lh-label);color:var(--text-primary);margin:0 0 6px}
  .as-headline a{color:inherit;text-decoration:none;border-bottom:1px solid var(--border)}
  .as-headline a:hover{border-bottom-color:var(--highlight)}

  .as-bar{display:flex;gap:12px;align-items:center;padding:14px 0 4px}
  .as-chips{display:flex;gap:7px;overflow-x:auto;flex:1 1 auto;padding-bottom:6px;scrollbar-width:none;-ms-overflow-style:none}
  .as-chips::-webkit-scrollbar{display:none}
  .as-fetch{flex:0 0 auto}
  .as-chip{font-family:var(--font-sans);font-size:var(--fs-label);font-weight:500;
    letter-spacing:var(--ls-label);text-transform:uppercase;white-space:nowrap;flex:0 0 auto;padding:6px 12px;border-radius:var(--r-pill);cursor:pointer;
    border:1px solid var(--border-strong);background:transparent;color:var(--text-secondary);
    transition:color var(--t-fast,150ms) var(--ease,ease),border-color var(--t-fast,150ms) var(--ease,ease),background var(--t-fast,150ms) var(--ease,ease)}
  .as-chip:hover{color:var(--text-primary)}
  .as-chip[aria-pressed="true"]{background:var(--highlight-subtle);color:var(--highlight-text);
    border-color:transparent}
  .as-chip:focus-visible{outline:2px solid var(--focus-ring);outline-offset:2px}

  .as-row{border-bottom:1px solid var(--border);padding:24px 0;
    opacity:0;transform:translateY(8px);
    animation:asArrive var(--t-slow,460ms) var(--ease-soft,cubic-bezier(.16,1,.3,1)) forwards}
  @keyframes asArrive{to{opacity:1;transform:none}}
  @media (prefers-reduced-motion:reduce){.as-row{animation:none;opacity:1;transform:none}}

  .as-eyebrow{display:flex;gap:10px;align-items:center;flex-wrap:wrap;
    font-family:var(--font-sans);font-size:var(--fs-label);
    letter-spacing:var(--ls-label);text-transform:uppercase;color:var(--text-muted);margin-bottom:7px}
  .as-tag{color:var(--text-primary);border-bottom:1px solid var(--border-strong);padding-bottom:1px}
  .as-dot{width:4px;height:4px;border-radius:50%;background:var(--highlight);flex:0 0 auto}
  .as-pill{border:1px solid var(--border);border-radius:var(--r-pill);padding:2px 8px}
  .as-head{display:flex;align-items:baseline;gap:12px;flex-wrap:wrap;margin-bottom:10px}
  .as-tick{font:500 var(--fs-h1)/var(--lh-none) var(--font-display);letter-spacing:var(--ls-heading);color:var(--text-primary)}
  .as-co{font-size:var(--fs-small);color:var(--text-muted)}
  .as-hold{display:inline-block;font-family:var(--font-sans);font-size:var(--fs-label);color:var(--warning);background:var(--warning-bg);border-radius:var(--r-control);padding:4px 10px;margin-bottom:12px}
  .as-edit{margin-top:12px}
  .as-edit[hidden]{display:none}
  .as-acts .as-btn.quiet{background:transparent;border-color:transparent;color:var(--text-muted);padding:0 var(--sp-2)}
  .as-body{font-size:var(--fs-h3);font-weight:400;line-height:var(--lh-small);color:var(--text-primary);margin:0 0 8px}
  .as-figs{display:inline-block;font-family:var(--font-sans);font-size:var(--fs-small);
    color:var(--highlight-text);background:var(--highlight-subtle);border-radius:var(--r-pill);
    padding:4px 11px;margin-bottom:12px}

  .as-post{width:100%;box-sizing:border-box;min-height:112px;resize:vertical;
    font-family:var(--font-sans);font-size:var(--fs-small);line-height:var(--lh-body);
    color:var(--text-primary);background:var(--surface-raised);
    border:1px solid var(--border);border-radius:var(--r-control);padding:10px 11px}
  .as-post:focus{outline:none;border-color:var(--focus-ring);box-shadow:var(--ring)}

  .as-acts{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-top:8px}
  /* Every row carries the same actions, so none of them is the screen's one
     accent: they are secondary buttons, and the ghost kind is words only. */
  .as-btn{display:inline-flex;align-items:center;text-decoration:none;font:500 var(--fs-small)/var(--lh-none) var(--font-sans);
    min-height:var(--control-h);padding:0 var(--sp-4);border-radius:var(--r-control);cursor:pointer;
    border:1px solid var(--border-strong);background:transparent;color:var(--text-primary);
    transition:color var(--t-fast,150ms) var(--ease,ease),border-color var(--t-fast,150ms) var(--ease,ease)}
  .as-btn.ghost{border-color:transparent;color:var(--text-secondary);padding:0 var(--sp-2)}
  .as-btn:hover{color:var(--highlight-text);border-color:var(--highlight)}
  .as-btn.ghost:hover{border-color:transparent}
  .as-btn:focus-visible{outline:2px solid var(--focus-ring);outline-offset:2px}
  .as-count{font-family:var(--font-sans);font-size:var(--fs-label);
    color:var(--text-muted);margin-left:auto}
  .as-count.over{color:var(--loss)}
  .as-src{font-size:var(--fs-small);color:var(--text-muted);margin-top:7px}
  .as-src a{color:var(--highlight-text)}

  .as-shot{margin-top:12px;border:1px solid var(--border);border-radius:var(--r-card);
    padding:var(--sp-4);background:var(--surface)}
  .as-shot[hidden]{display:none}
  .as-shot-opts{display:flex;gap:6px;flex-wrap:wrap;align-items:center;margin-bottom:10px}
  .as-opt{font-family:var(--font-sans);font-size:var(--fs-label);font-weight:500;letter-spacing:var(--ls-label);
    text-transform:uppercase;padding:4px 10px;border-radius:var(--r-pill);cursor:pointer;
    border:1px solid var(--border-strong);background:transparent;color:var(--text-secondary)}
  .as-opt[aria-pressed="true"]{background:var(--highlight-subtle);color:var(--highlight-text);
    border-color:transparent}
  .as-opt:focus-visible{outline:2px solid var(--focus-ring);outline-offset:2px}
  .as-canvas{display:block;width:100%;max-width:270px;height:auto;margin:0 auto 10px;
    border:1px solid var(--border);border-radius:var(--r-xs)}
  .as-cap{width:100%;box-sizing:border-box;min-height:130px;resize:vertical;
    font-family:var(--font-sans);font-size:var(--fs-small);line-height:var(--lh-small);
    color:var(--text-primary);background:var(--surface-raised);border:1px solid var(--border);
    border-radius:var(--r-control);padding:9px 10px;margin-bottom:8px}
  .as-cap:focus{outline:none;border-color:var(--focus-ring);box-shadow:var(--ring)}
  .as-writelbl{display:block;font-size:var(--fs-label);line-height:var(--lh-small);color:var(--text-muted);margin-bottom:7px}
  .as-writeacts[hidden]{display:none}
  .as-btn[disabled]{opacity:.5;cursor:progress}

  .as-skel{height:74px;border-radius:var(--r-control);margin:14px 0;
    background:var(--wash);animation:asSkel 1.8s ease-in-out infinite}
  @keyframes asSkel{50%{opacity:.5}}
  @media (prefers-reduced-motion:reduce){.as-skel{animation:none}}
  .as-empty{padding:56px 0 40px;max-width:52ch;color:var(--text-muted);font-size:var(--fs-body);line-height:var(--lh-body)}
  .as-toast{position:fixed;left:50%;bottom:26px;transform:translateX(-50%);z-index:9900;
    background:var(--surface-raised);color:var(--text-primary);border:1px solid var(--border-strong);
    box-shadow:var(--shadow-raised);padding:9px 16px;border-radius:var(--r-card);
    font-family:var(--font-sans);font-size:var(--fs-small);
    opacity:0;transition:opacity var(--t,280ms) var(--ease,ease);pointer-events:none}
  .as-toast.show{opacity:1}
  #altaha-social-open{font:inherit}
  @media(max-width:560px){.as-wrap{padding:16px 14px 90px}}
  `;

  function injectCSS() {
    if (document.getElementById('altaha-social-css')) return;
    var s = document.createElement('style');
    s.id = 'altaha-social-css';
    s.textContent = CSS;
    document.head.appendChild(s);
  }

  /* ---------- toast ---------------------------------------------------- */
  var toastEl;
  function toast(msg) {
    if (!toastEl) {
      toastEl = document.createElement('div');
      toastEl.className = 'as-toast';
      document.body.appendChild(toastEl);
    }
    toastEl.textContent = msg;
    toastEl.classList.add('show');
    clearTimeout(toastEl._t);
    toastEl._t = setTimeout(function () { toastEl.classList.remove('show'); }, 2000);
  }

  /* ---------- panel ---------------------------------------------------- */
  var panel, listEl, statusEl, activeFilter = 'all';
  try { activeFilter = localStorage.getItem(FILTER_STORE) || 'all'; } catch (e) {}

  function buildPanel() {
    panel = document.createElement('div');
    panel.id = 'altaha-social-panel';
    panel.setAttribute('role', 'dialog');
    panel.setAttribute('aria-label', 'Social: announcement feed');
    panel.innerHTML = ''
      + '<div class="as-wrap"><div class="as-pad">'
      + '  <div class="as-top">'
      + '    <h2 class="as-title">Social</h2>'
      + '    <span class="as-sub" id="as-status">loading</span>'
      + '    <button class="as-close" id="as-close" aria-label="Close Social">&times;</button>'
      + '  </div>'
      + '  <p class="as-note">Plain restatements of what companies filed with BSE and NSE today. '
      + '  No view, no target, no recommendation. That stays out until the RA registration is in hand. '
      + '  Read the filing before you post anything.</p>'
      + '  <div class="as-tabs" role="tablist">'
      + '    <button class="as-tab" id="as-tab-filings" role="tab">Filings</button>'
      + '    <button class="as-tab" id="as-tab-news" role="tab">News</button>'
      + '  </div>'
      + '  <div class="as-bar"><div class="as-chips" id="as-filters"></div>'
      + '    <button class="as-chip as-fetch" id="as-sort" type="button" hidden></button>'
      + '    <button class="as-chip as-fetch" id="as-fetch" type="button">\u21BB Fetch now</button></div>'
      + '  <div id="as-list"><div class="as-skel"></div><div class="as-skel"></div><div class="as-skel"></div></div>'
      + '</div></div>';
    document.body.appendChild(panel);
    listEl = panel.querySelector('#as-list');
    statusEl = panel.querySelector('#as-status');
    panel.querySelector('#as-close').addEventListener('click', close);
    panel.querySelector('#as-fetch').addEventListener('click', refreshNow);
    panel.querySelector('#as-sort').addEventListener('click', function () {
      newsSort = newsSort === 'latest' ? 'coverage' : 'latest';
      try { localStorage.setItem(SORT_STORE, newsSort); } catch (e) {}
      syncSort();
      load();
    });
    panel.querySelector('#as-tab-filings').addEventListener('click', function () { setTab('filings'); });
    panel.querySelector('#as-tab-news').addEventListener('click', function () { setTab('news'); });
    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape' && panel.classList.contains('open')) close();
    });
  }

  var TAB_STORE = 'altaha-social-tab';
  var activeTab = 'filings';
  try { activeTab = localStorage.getItem(TAB_STORE) || 'filings'; } catch (e) {}

  function setTab(tab) {
    activeTab = tab;
    try { localStorage.setItem(TAB_STORE, tab); } catch (e) {}
    panel.querySelector('#as-tab-filings').setAttribute('aria-selected', String(tab === 'filings'));
    panel.querySelector('#as-tab-news').setAttribute('aria-selected', String(tab === 'news'));
    activeFilter = 'all';
    renderFilters();
    load();
  }

  var SORT_STORE = 'altaha-news-sort';
  var newsSort = 'latest';
  try { newsSort = localStorage.getItem(SORT_STORE) || 'latest'; } catch (e) {}

  var NEWS_FILTERS = [
    ['all', 'All'], ['Policy', 'Policy'], ['Macro', 'Macro'], ['Flows', 'Flows'],
    ['Currency & commodities', 'FX & commodities'], ['Global', 'Global'],
    ['Sector policy', 'Sector policy'], ['Primary market', 'IPO'], ['Corporate', 'Corporate'],
  ];

  var FILTERS = [
    ['all', 'All'], ['order_win', 'Orders'], ['ma', 'M&A'], ['fundraise', 'Fundraise'],
    ['credit_rating', 'Ratings'], ['pledge', 'Pledge'], ['board_change', 'Leadership'],
    ['capex', 'Capex'], ['regulatory', 'Regulatory'], ['results', 'Results'],
  ];

  function syncSort() {
    var b = panel.querySelector('#as-sort');
    if (!b) return;
    b.hidden = activeTab !== 'news';
    b.textContent = newsSort === 'latest' ? '\u2193 Latest first' : '\u2691 Most covered';
    b.setAttribute('aria-pressed', 'true');
  }

  function renderFilters() {
    syncSort();
    var bar = panel.querySelector('#as-filters');
    bar.innerHTML = '';
    (activeTab === 'news' ? NEWS_FILTERS : FILTERS).forEach(function (f) {
      var b = document.createElement('button');
      b.className = 'as-chip';
      b.type = 'button';
      b.textContent = f[1];
      b.setAttribute('aria-pressed', String(activeFilter === f[0]));
      b.addEventListener('click', function () {
        activeFilter = f[0];
        try { localStorage.setItem(FILTER_STORE, activeFilter); } catch (e) {}
        renderFilters();
        load();
      });
      bar.appendChild(b);
    });
    var refresh = document.createElement('button');
    refresh.className = 'as-chip';
    refresh.type = 'button';
    refresh.textContent = '↻ Fetch now';
    refresh.style.marginLeft = 'auto';
    refresh.addEventListener('click', refreshNow);
    bar.appendChild(refresh);
  }

  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  /* An address somebody else wrote (a news feed, the exchange, a fund house)
     is followed only over http or https, or as a path on this site. Escaping
     it does not stop "javascript:" from being an address; anything else
     becomes "#". */
  function webHref(u) {
    u = String(u == null ? '' : u).trim();
    return /^https?:\/\//i.test(u) || /^\/(?![\/\\])/.test(u) ? u : '#';
  }

  function rowFor(item, idx) {
    var row = document.createElement('article');
    row.className = 'as-row';
    row.style.animationDelay = Math.min(idx * 40, 400) + 'ms';

    var r = item.restated || {};
    var held = item.evidence_ok === false;

    var eyebrow = '<div class="as-eyebrow">'
      + '<span class="as-tag">' + esc(item.category_label || 'Filing') + '</span>'
      + (item.tier === 'A' && !held ? '<span class="as-dot"></span>' : '')
      + '<span>' + esc(item.exchange || 'BSE') + '</span>'
      + '<span>' + esc(item.time_ist || '') + '</span>'
      + (item.status && item.status !== 'pending' && !held
          ? '<span class="as-pill">' + esc(item.status) + '</span>' : '')
      + '</div>';

    var head = '<div class="as-head">'
      + (item.symbol ? '<span class="as-tick">' + esc(item.symbol) + '</span>' : '')
      + '<span class="as-co">' + esc(item.company || '') + '</span></div>';

    var badge = held
      ? '<div class="as-hold">Headline does not carry the facts. Read the PDF before posting</div>'
      : (r.figures ? '<div class="as-figs">' + esc(r.figures) + '</div>' : '');

    /* A held row used to offer only "Open filing" and "Dismiss" — a dead end.
       The parser being unsure about a Regulation 30 headline does not mean the
       filing is unpostable; it means a human has to read the PDF and write the
       sentence. So: read it, write it, and every output unlocks from there. */
    var acts = held
      ? '<div class="as-acts">'
        + (item.pdf ? '<a class="as-btn" href="' + esc(webHref(item.pdf)) + '" target="_blank" rel="noopener">Read the PDF</a>' : '')
        + '<button class="as-btn ghost" data-act="write">Write it myself</button>'
        + '<button class="as-btn quiet" data-act="skip">Dismiss</button></div>'
      : '<div class="as-acts">'
        + '<button class="as-btn" data-act="copy">Copy for X</button>'
        + '<button class="as-btn ghost" data-act="image">Instagram</button>'
        + '<button class="as-btn ghost" data-act="reel">Reel</button>'
        + '<button class="as-btn quiet" data-act="edit">Edit post</button>'
        + '<button class="as-btn quiet" data-act="approve">Posted</button>'
        + '<button class="as-btn quiet" data-act="skip">Skip</button>'
        + '<span class="as-count"></span></div>';

    var edit = held
      ? '<div class="as-edit" hidden>'
        + '<label class="as-writelbl">Restate the filing in one sentence. '
        + 'Facts only: what the company said, not what you think of it.</label>'
        + '<textarea class="as-post" spellcheck="false" aria-label="Your restatement" '
        + 'placeholder="e.g. IDFC First Bank\u2019s long term rating was reaffirmed at CRISIL AA+/Stable."></textarea>'
        + '<div class="as-acts as-writeacts" hidden>'
        + '<button class="as-btn" data-act="copy">Copy for X</button>'
        + '<button class="as-btn ghost" data-act="image">Instagram post</button>'
        + '<button class="as-btn ghost" data-act="reel">Instagram reel</button>'
        + '<span class="as-count"></span></div></div>'
      : '<div class="as-edit" hidden>'
        + '<textarea class="as-post" spellcheck="false" aria-label="Post text">'
        + esc(item.x_post || '') + '</textarea></div>';

    var src = (item.pdf && !held)
      ? '<div class="as-src"><a href="' + esc(webHref(item.pdf)) + '" target="_blank" rel="noopener">Open the filing</a></div>' : '';

    row.innerHTML = eyebrow + head
      + '<p class="as-body">' + esc(r.body || item.headline || '') + '</p>'
      + badge + acts + edit + src;

    var composer = null;
    var ta = row.querySelector('.as-post');
    var counter = row.querySelector('.as-count');

    /* For a held row the card and caption are built from what you typed,
       not from the parser's guess. */
    function liveItem() {
      if (!held) return item;
      var txt = (ta && ta.value.trim()) || item.headline || '';
      var copy = JSON.parse(JSON.stringify(item));
      copy.restated = { headline: item.company, body: txt, figures: '' };
      copy.x_post = '#' + (item.symbol || '') + ' \u00B7 ' + (item.category_label || 'Filing')
                  + '\n\n' + txt + '\n\nSource: ' + (item.exchange || 'BSE') + ' filing'
                  + (item.time_ist ? ', ' + item.time_ist : '');
      copy.ig_caption = txt + '\n\nFiled with ' + (item.exchange || 'BSE')
                  + (item.time_ist ? ' on ' + item.time_ist : '')
                  + '. The full PDF is linked in our bio.\n\n'
                  + 'A plain-English restatement of the company\u2019s own filing. '
                  + 'Descriptive only, not a recommendation and not advice.\n\n'
                  + '#' + (item.symbol || 'Markets') + ' #StockMarketIndia #NSE #BSE #CorporateFilings';
      return copy;
    }

    function tick() {
      if (!ta || !counter) return;
      var n = ta.value.length;
      counter.textContent = n + '/280';
      counter.classList.toggle('over', n > 280);
      var wa = row.querySelector('.as-writeacts');
      if (wa) wa.hidden = !ta.value.trim();
      if (composer && held) composer.update(liveItem());
    }
    if (ta) { ta.addEventListener('input', tick); tick(); }

    row.addEventListener('click', function (e) {
      var btn = e.target.closest('[data-act]');
      if (!btn) return;
      var act = btn.getAttribute('data-act');
      if (act === 'write') {
        var wbox = row.querySelector('.as-edit');
        wbox.hidden = !wbox.hidden;
        btn.textContent = wbox.hidden ? 'Write it myself' : 'Hide';
        if (!wbox.hidden) ta.focus();
      } else if (act === 'reel') {
        var txt = ta ? ta.value.trim() : '';
        if (held && !txt) { toast('Write the sentence first'); return; }
        if (!composer) { composer = attachComposer(row, 'filing', liveItem(), item.symbol || item.company); }
        composer.box.hidden = false;
        composer.refresh();
        composer.recordReel();
      } else if (act === 'copy') {
        copyText(ta ? ta.value : (item.x_post || ''));
      } else if (act === 'edit') {
        var box = row.querySelector('.as-edit');
        box.hidden = !box.hidden;
        btn.textContent = box.hidden ? 'Edit post' : 'Hide post';
      } else if (act === 'image') {
        if (held && !(ta && ta.value.trim())) { toast('Write the sentence first'); return; }
        if (!composer) { composer = attachComposer(row, 'filing', liveItem(), item.symbol || item.company); }
        else composer.update(liveItem());
        composer.box.hidden = !composer.box.hidden;
        btn.textContent = composer.box.hidden ? 'Instagram' : 'Hide image';
        if (!composer.box.hidden) composer.refresh();
      } else if (act === 'approve') {
        send('/social/approve', { id: item.id, x_post: ta ? ta.value : item.x_post }, 'Marked posted');
        row.style.opacity = '.45';
      } else if (act === 'skip') {
        send('/social/skip', { id: item.id }, 'Skipped');
        row.style.opacity = '.35';
      }
    });
    return row;
  }

  function newsRowFor(c, idx) {
    var lead = c.lead || {};
    var row = document.createElement('article');
    row.className = 'as-row';
    row.style.animationDelay = Math.min(idx * 45, 420) + 'ms';

    var corroClass = c.corroboration >= 3 ? 'as-corro' : 'as-corro solo';
    var corroText = c.corroboration === 1 ? '1 outlet' : c.corroboration + ' outlets';

    var eyebrow = '<div class="as-eyebrow">'
      + '<span class="as-tag">' + esc((c.themes && c.themes[0]) || 'Markets') + '</span>'
      + '<span>' + esc(lead.publication || '') + '</span>'
      + '<span>' + esc(lead.when_ist || '') + '</span>'
      + '<span class="' + corroClass + '">' + corroText + '</span>'
      + (c.speculative ? '<span class="as-spec">unconfirmed</span>' : '')
      + '</div>';

    var headline = lead.link
      ? '<p class="as-headline"><a href="' + esc(webHref(lead.link)) + '" target="_blank" rel="noopener">'
        + esc(lead.title || '') + '</a></p>'
      : '<p class="as-headline">' + esc(lead.title || '') + '</p>';

    var also = '';
    if (c.members && c.members.length > 1) {
      also = '<div class="as-also">Also carried by ' + esc(
        c.publications.slice(1).join(', ')) + '.</div>';
    }
    var syms = (c.symbols || []).length
      ? '<div class="as-figs">' + esc(c.symbols.join(' · ')) + '</div>' : '';

    row.innerHTML = eyebrow + headline + also + syms
      + '<div class="as-acts">'
      + '  <button class="as-btn" data-act="copy">Copy for X</button>'
      + '  <button class="as-btn ghost" data-act="image">Instagram</button>'
      + '  <button class="as-btn quiet" data-act="edit">Edit post</button>'
      + '  <button class="as-btn quiet" data-act="skip">Skip</button>'
      + '  <span class="as-count"></span>'
      + '</div>'
      + '<div class="as-edit" hidden><textarea class="as-post" spellcheck="false" '
      + 'aria-label="Post text">' + esc(c.x_post || '') + '</textarea></div>';

    var composer = null;
    var ta = row.querySelector('.as-post');
    var counter = row.querySelector('.as-count');
    function tick() {
      // X counts every link as 23 characters however long it really is.
      var n = ta.value.length;
      if (lead.link && ta.value.indexOf(lead.link) !== -1) n -= (lead.link.length - 23);
      counter.textContent = n + '/280';
      counter.classList.toggle('over', n > 280);
    }
    ta.addEventListener('input', tick);
    tick();

    row.addEventListener('click', function (e) {
      var btn = e.target.closest('[data-act]');
      if (!btn) return;
      var act = btn.getAttribute('data-act');
      if (act === 'copy') {
        copyText(ta.value);
      } else if (act === 'edit') {
        var box = row.querySelector('.as-edit');
        box.hidden = !box.hidden;
        btn.textContent = box.hidden ? 'Edit post' : 'Hide post';
      } else if (act === 'image') {
        if (!composer) { composer = attachComposer(row, 'news', c, (c.symbols || [])[0] || 'news'); }
        composer.box.hidden = !composer.box.hidden;
        btn.textContent = composer.box.hidden ? 'Instagram' : 'Hide image';
        if (!composer.box.hidden) composer.refresh();
      } else {
        send('/social/news/skip', { id: c.id }, 'Skipped');
        row.style.opacity = '.35';
      }
    });
    return row;
  }

  /* ---- Instagram composer ------------------------------------------- */
  var IG_PREFS = 'altaha-ig-prefs';
  function igPrefs() {
    try { return JSON.parse(localStorage.getItem(IG_PREFS)) || {}; } catch (e) { return {}; }
  }
  function saveIgPrefs(p) {
    try { localStorage.setItem(IG_PREFS, JSON.stringify(p)); } catch (e) {}
  }

  /* Instrument Serif and IBM Plex Mono must be loaded before the first draw.
     Canvas silently falls back to a default serif if they are not, and the
     card comes out looking like nothing — no error, just a wrong-looking PNG.
     document.fonts.ready is the only reliable gate. */
  var fontsReady = (document.fonts && document.fonts.ready)
    ? document.fonts.ready.catch(function () { return null; })
    : Promise.resolve(null);

  function attachComposer(row, kind, data, nameHint) {
    var box = document.createElement('div');
    box.className = 'as-shot';
    box.hidden = true;

    var prefs = igPrefs();
    var state = { format: prefs.format || 'portrait', theme: prefs.theme || 'light' };

    var opts = document.createElement('div');
    opts.className = 'as-shot-opts';
    [['portrait', 'Feed 4:5'], ['square', 'Square'], ['story', 'Story']].forEach(function (f) {
      var b = document.createElement('button');
      b.type = 'button'; b.className = 'as-opt'; b.textContent = f[1];
      b.setAttribute('aria-pressed', String(state.format === f[0]));
      b.addEventListener('click', function () {
        state.format = f[0]; saveIgPrefs(state); refresh();
      });
      opts.appendChild(b);
    });
    var themeBtn = document.createElement('button');
    themeBtn.type = 'button'; themeBtn.className = 'as-opt';
    themeBtn.style.marginLeft = 'auto';
    opts.appendChild(themeBtn);
    themeBtn.addEventListener('click', function () {
      state.theme = state.theme === 'dark' ? 'light' : 'dark'; saveIgPrefs(state); refresh();
    });

    var canvas = document.createElement('canvas');
    canvas.className = 'as-canvas';

    var cap = document.createElement('textarea');
    cap.className = 'as-cap';
    cap.spellcheck = false;
    cap.setAttribute('aria-label', 'Instagram caption');
    cap.value = data.ig_caption || '';

    var acts = document.createElement('div');
    acts.className = 'as-acts';
    acts.innerHTML = '<button class="as-btn" data-ig="png">Download image</button>'
      + '<button class="as-btn ghost" data-ig="reel">Record reel</button>'
      + '<button class="as-btn ghost" data-ig="caption">Copy caption</button>'
      + '<span class="as-count" id="as-reelnote"></span>';

    box.appendChild(opts); box.appendChild(canvas); box.appendChild(cap); box.appendChild(acts);

    function update(next) { data = next; cap.value = data.ig_caption || cap.value; refresh(); }

    function refresh() {
      [].forEach.call(opts.querySelectorAll('.as-opt'), function (b, i) {
        if (i < 3) b.setAttribute('aria-pressed',
          String(['portrait', 'square', 'story'][i] === state.format));
      });
      themeBtn.textContent = state.theme === 'dark' ? 'Dark' : 'Light';
      fontsReady.then(function () {
        try {
          window.AltahaCards.render(canvas, kind, data,
            { format: state.format, theme: state.theme, handle: prefs.handle });
        } catch (e) { toast('Could not draw the card'); }
      });
    }

    var note = null;
    function doReel(btn) {
      note = note || box.querySelector('#as-reelnote');
      var label = btn ? btn.textContent : '';
      if (btn) { btn.disabled = true; btn.textContent = 'Recording…'; }
      fontsReady.then(function () {
        return window.AltahaCards.recordReel(
          Object.assign({ handle: prefs.handle }, data),
          { theme: state.theme },
          function (p) { if (note) note.textContent = Math.round(p * 100) + '%'; });
      }).then(function (res) {
        var mp4 = res.mime.indexOf('mp4') !== -1;
        var name = 'altaha-' + (nameHint || 'reel').toLowerCase().replace(/[^a-z0-9]+/g, '-')
                 + '-reel.' + (mp4 ? 'mp4' : 'webm');
        var url = URL.createObjectURL(res.blob);
        var a = document.createElement('a');
        a.href = url; a.download = name;
        document.body.appendChild(a); a.click(); document.body.removeChild(a);
        setTimeout(function () { URL.revokeObjectURL(url); }, 6000);
        if (note) note.textContent = mp4 ? 'MP4 saved' : 'WebM: convert before uploading';
        toast(mp4 ? 'Reel saved, ready for Instagram'
                  : 'Reel saved as WebM. Instagram needs MP4, so convert it first.');
      }).catch(function (err) {
        if (note) note.textContent = '';
        toast('Could not record: ' + (err && err.message ? err.message : 'unsupported browser'));
      }).then(function () {
        if (btn) { btn.disabled = false; btn.textContent = label || 'Record reel'; }
      });
    }

    acts.addEventListener('click', function (e) {
      var b = e.target.closest('[data-ig]');
      if (!b) return;
      if (b.getAttribute('data-ig') === 'caption') { copyText(cap.value); return; }
      if (b.getAttribute('data-ig') === 'reel') { doReel(b); return; }
      var name = 'altaha-' + (nameHint || 'card').toLowerCase().replace(/[^a-z0-9]+/g, '-')
        + '-' + state.format + '.png';
      window.AltahaCards.download(canvas, name).then(function () {
        toast('Saved. Post it from your phone');
      }, function () { toast('Download failed'); });
    });

    row.appendChild(box);
    return { box: box, refresh: refresh, update: update,
             recordReel: function () { doReel(box.querySelector('[data-ig="reel"]')); } };
  }

  function copyText(text) {
    function fallback() {
      var t = document.createElement('textarea');
      t.value = text;
      t.style.position = 'fixed';
      t.style.opacity = '0';
      document.body.appendChild(t);
      t.select();
      try { document.execCommand('copy'); toast('Copied. Paste into X'); }
      catch (e) { toast('Select the text and copy manually'); }
      document.body.removeChild(t);
    }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(function () {
        toast('Copied. Paste into X');
      }, fallback);
    } else { fallback(); }
  }

  function needKey() {
    var k = adminKey();
    if (k) return k;
    k = window.prompt('Admin key (stored in this browser only):') || '';
    if (k) setAdminKey(k);
    return k;
  }

  function send(path, body, okMsg) {
    var k = needKey();
    if (!k) { toast('Admin key needed for that'); return; }
    fetch(API + path, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Admin-Key': k },
      body: JSON.stringify(body),
    }).then(function (r) {
      if (r.status === 401) { setAdminKey(''); toast('Admin key rejected'); return; }
      if (!r.ok) { toast('Server said ' + r.status); return; }
      toast(okMsg);
    }).catch(function () { toast('Could not reach the server'); });
  }

  function refreshNow() {
    var k = needKey();
    if (!k) { toast('Admin key needed to fetch'); return; }
    statusEl.textContent = 'fetching';
    var path = activeTab === 'news' ? '/social/news/refresh' : '/social/refresh';
    fetch(API + path, { method: 'POST', headers: { 'X-Admin-Key': k } })
      .then(function (r) { return r.json(); })
      .then(function (d) { toast((d.added || 0) + ' new'); load(); })
      .catch(function () { statusEl.textContent = 'fetch failed'; });
  }

  function load() {
    if (activeTab === 'news') return loadNews();
    return loadFilings();
  }

  function loadFilings() {
    listEl.innerHTML = '<div class="as-skel"></div><div class="as-skel"></div><div class="as-skel"></div>';
    var q = '?limit=60' + (activeFilter !== 'all' ? '&category=' + encodeURIComponent(activeFilter) : '');
    fetch(API + '/social/feed' + q)
      .then(function (r) { return r.json(); })
      .then(function (d) {
        var items = (d && d.items) || [];
        listEl.innerHTML = '';
        statusEl.textContent = items.length + ' filings · ' + (d.posting_mode || 'draft') + ' mode';
        if (!items.length) {
          listEl.innerHTML = '<div class="as-empty">Nothing has cleared the filter yet. '
            + 'Press <strong>Fetch now</strong> to pull the latest filings from BSE and NSE. '
            + 'On a quiet afternoon an empty list is the correct answer.</div>';
          return;
        }
        items.forEach(function (it, i) { listEl.appendChild(rowFor(it, i)); });
      })
      .catch(offline);
  }

  function loadNews() {
    listEl.innerHTML = '<div class="as-skel"></div><div class="as-skel"></div><div class="as-skel"></div>';
    var q = '?limit=150&sort=' + newsSort
          + (activeFilter !== 'all' ? '&theme=' + encodeURIComponent(activeFilter) : '');
    fetch(API + '/social/news/feed' + q)
      .then(function (r) { return r.json(); })
      .then(function (d) {
        var cs = (d && d.clusters) || [];
        listEl.innerHTML = '';
        statusEl.textContent = cs.length + ' of ' + (d.total_clusters || cs.length)
          + ' stories · from ' + (d.total_stories || '?') + ' headlines';
        if (!cs.length) {
          listEl.innerHTML = '<div class="as-empty">No stories have cleared the relevance filter yet. '
            + 'Press <strong>Fetch now</strong> to pull the feeds.</div>';
          return;
        }
        cs.forEach(function (c, i) { listEl.appendChild(newsRowFor(c, i)); });
      })
      .catch(offline);
  }

  function offline() {
    listEl.innerHTML = '<div class="as-empty">Could not reach the service. '
      + 'If the backend has been idle it may still be starting. Give it about thirty seconds and try again.</div>';
    statusEl.textContent = 'offline';
  }

  function open() {
    injectCSS();
    if (!panel) { buildPanel(); }
    panel.querySelector('#as-tab-filings').setAttribute('aria-selected', String(activeTab === 'filings'));
    panel.querySelector('#as-tab-news').setAttribute('aria-selected', String(activeTab === 'news'));
    renderFilters();
    panel.classList.add('open');
    document.body.style.overflow = 'hidden';
    load();
  }
  function close() {
    panel.classList.remove('open');
    document.body.style.overflow = '';
  }

  /* ---------- nav entry ------------------------------------------------ */
  function addNavEntry() {
    var host = document.querySelector('nav') || document.querySelector('[class*="nav"]');
    var sibling = host && host.querySelector('a, button');
    if (sibling) {
      var el = sibling.cloneNode(true);
      el.classList.remove('on');           // clone inherited the active state
      var icon = el.querySelector('svg');  // keep the icon, replace only the label
      el.textContent = '';
      if (icon) el.appendChild(icon);
      el.appendChild(document.createTextNode('Social'));
      el.removeAttribute('href');
      el.id = 'altaha-social-open';
      el.setAttribute('role', 'button');
      el.setAttribute('tabindex', '0');
      el.style.cursor = 'pointer';
      el.addEventListener('click', function (e) { e.preventDefault(); open(); });
      el.addEventListener('keydown', function (e) {
        if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); open(); }
      });
      sibling.parentNode.appendChild(el);
      /* .navmain is a fixed four-column grid. Appending a fifth child pushed
         Social onto its own row at full column width, underline and all —
         it looked like the page had broken. Re-count the columns. The CSS
         in altaha-polish.css does this too; this is here so the nav is
         still right if that stylesheet ever goes missing again. */
      try {
        var host2 = sibling.parentNode;
        if (getComputedStyle(host2).display === 'grid') {
          host2.style.gridTemplateColumns = 'repeat(' + host2.children.length + ', 1fr)';
        }
      } catch (e) {}
      return true;
    }
    return false;
  }

  function addFallbackButton() {
    var b = document.createElement('button');
    b.id = 'altaha-social-open';
    b.type = 'button';
    b.textContent = 'Social';
    b.style.cssText = 'position:fixed;right:16px;bottom:76px;z-index:9700;'
      + 'font-family:var(--font-sans);font-size:var(--fs-label);letter-spacing:var(--ls-label);'
      + 'text-transform:uppercase;padding:9px 15px;border-radius:var(--r-pill);cursor:pointer;'
      + 'border:1px solid var(--border-strong);background:var(--bg);'
      + 'color:var(--text-primary);box-shadow:none';
    b.addEventListener('click', open);
    document.body.appendChild(b);
  }

  function boot() {
    injectCSS();
    /* With the site's navigation on the page, the desk is Me > Post drafts,
       which calls AltahaSocial.open(), and nav.js removed the button this
       used to clone into its bar. That removal ran on a timer and relied on
       this file running first; on the homepage it now arrives after the
       header is built, and its button would land in the header and stay. */
    if (!window.AltahaNav && !addNavEntry()) addFallbackButton();
    if (location.hash === '#social') open();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot);
  } else {
    boot();
  }

  window.AltahaSocial = { open: open, close: close, reload: load, tab: setTab };
})();
