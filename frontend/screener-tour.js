/* Altaha Screener — Real Walkthrough Video Tour (Wealth-Desk cinema style)
   Plays screener-tour.mp4 (recorded from live altahascreener.in screens)
   with chapter-jump pills synced to video.currentTime and live deep-links. */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.AltahaDemoTour = factory();
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  var VIDEO_SRC = 'screener-tour.mp4?v=20261217-real1';
  var POSTER_SRC = 'screener-tour.jpg?v=20261217-real1';

  /* Chapter seek offsets match build_screener_tour.py (11 real screens, ~37.5s). */
  var CHAPTERS = [
    { num: '01', label: 'Stock Ideas',  t: 0.0,   cta: 'Open Stock Ideas',   action: 'ideas' },
    { num: '02', label: 'Technicals',   t: 3.46,  cta: 'Open Technicals',    action: 'technicals' },
    { num: '03', label: '0–100 Score',  t: 6.71,  cta: 'Open Scorecard',     action: 'scorecard' },
    { num: '04', label: 'Screener',     t: 10.38, cta: 'Open Screener',      action: 'query' },
    { num: '05', label: 'Money Flow',   t: 16.71, cta: 'Explore Money Flow', action: 'flows' },
    { num: '06', label: 'Heatmap',      t: 23.83, cta: 'Open Heatmap',       action: 'heatmap' },
    { num: '07', label: 'Stock Battle', t: 27.08, cta: 'Launch Battle',      action: 'battle' },
    { num: '08', label: 'IPO Hub',      t: 30.33, cta: 'Open IPO Hub',       action: 'ipo' },
    { num: '09', label: 'Watchlists',   t: 33.38, cta: 'Open Watchlists',    action: 'watchlists' },
  ];

  var _modal = null;
  var _activeIdx = 0;
  var _lastFocus = null;

  function reducedMotion() {
    try {
      return document.documentElement.dataset.motion === 'off' ||
        window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    } catch (e) { return false; }
  }

  function runAction(action) {
    close();
    if (action === 'scorecard') {
      if (window.AltahaOpenStock) window.AltahaOpenStock('RELIANCE', 'demo');
      else location.href = 'stock.html?ticker=RELIANCE';
      return;
    }
    if (action === 'technicals') {
      if (window.AltahaNav && window.AltahaNav.go) window.AltahaNav.go('research', 'ideahub');
      setTimeout(function () {
        if (window.AltahaIdeasDesk && window.AltahaIdeasDesk.open) {
          window.AltahaIdeasDesk.open('technicals');
        }
      }, 80);
      return;
    }
    var routes = {
      ideas: ['research', 'ideahub'],
      query: ['research', 'query'],
      flows: ['discover', 'flows'],
      heatmap: ['discover', 'heatmap'],
      battle: ['discover', 'battle'],
      ipo: ['discover', 'ipo'],
      watchlists: ['portfolio', 'watchlists'],
    };
    var target = routes[action];
    if (target) {
      if (window.AltahaNav && window.AltahaNav.go) window.AltahaNav.go(target[0], target[1]);
      else location.hash = '#' + target[0] + '/' + target[1];
    }
  }

  function syncChapter(sec) {
    if (!_modal) return;
    var idx = 0;
    for (var i = CHAPTERS.length - 1; i >= 0; i--) {
      if (sec + 0.15 >= CHAPTERS[i].t) { idx = i; break; }
    }
    _activeIdx = idx;
    var ch = CHAPTERS[idx];
    _modal.querySelectorAll('[data-st-jump]').forEach(function (b, j) {
      var on = j === idx;
      b.classList.toggle('is-on', on);
      b.setAttribute('aria-current', on ? 'true' : 'false');
    });
    var cta = _modal.querySelector('[data-st-cta]');
    if (cta) {
      cta.dataset.stAction = ch.action;
      cta.textContent = ch.cta + ' ↗';
    }
  }

  function ensureModal() {
    if (_modal && document.body.contains(_modal)) return _modal;
    var el = document.createElement('div');
    el.id = 'st-modal';
    el.className = 'st-modal';
    el.hidden = true;
    el.innerHTML =
      '<div class="st-scrim" data-st-close></div>' +
      '<div class="st-box" role="dialog" aria-modal="true" aria-labelledby="st-title" tabindex="-1">' +
        '<header class="st-hd">' +
          '<div class="st-hd-l">' +
            '<span class="st-hd-orb" aria-hidden="true">' +
              '<svg viewBox="0 0 24 24"><polygon points="8,5 19,12 8,19" fill="currentColor"/></svg>' +
            '</span>' +
            '<div>' +
              '<h2 id="st-title">Altaha Screener tour</h2>' +
              '<p class="st-sub">37-second walkthrough of the live screener · Ideas, 0–100 Score, Screener, Money Flow, Heatmap, Battle, IPOs &amp; Watchlists</p>' +
            '</div>' +
          '</div>' +
          '<div class="st-hd-r">' +
            '<button type="button" class="st-cta" data-st-cta data-st-action="ideas">Open Stock Ideas ↗</button>' +
            '<button type="button" class="st-x" data-st-close aria-label="Close demo">×</button>' +
          '</div>' +
        '</header>' +
        '<div class="st-stage-wrap">' +
          '<video class="st-video" playsinline muted controls preload="metadata" poster="' + POSTER_SRC + '" src="' + VIDEO_SRC + '" aria-label="37-second Altaha Screener live walkthrough with on-screen captions">' +
            '<a href="' + VIDEO_SRC + '">Download the walkthrough video</a>' +
          '</video>' +
        '</div>' +
        '<nav class="st-chapters" aria-label="Jump to feature">' +
          CHAPTERS.map(function (c, i) {
            return '<button type="button" class="st-ch' + (i === 0 ? ' is-on' : '') + '" data-st-jump="' + i + '">' +
              '<b>' + c.num + '</b> ' + c.label +
            '</button>';
          }).join('') +
        '</nav>' +
      '</div>';

    document.body.appendChild(el);
    var video = el.querySelector('video');
    video.addEventListener('timeupdate', function () { syncChapter(video.currentTime || 0); });

    el.addEventListener('click', function (e) {
      var t = e.target;
      if (t.closest && t.closest('[data-st-close]')) { close(); return; }
      var jp = t.closest && t.closest('[data-st-jump]');
      if (jp) {
        var idx = Number(jp.dataset.stJump) || 0;
        var ch = CHAPTERS[idx];
        if (ch && video) {
          try { video.currentTime = ch.t; } catch (err) {}
          video.play().catch(function () {});
          syncChapter(ch.t);
        }
        return;
      }
      var cta = t.closest && t.closest('[data-st-cta]');
      if (cta) { runAction(cta.dataset.stAction); }
    });

    document.addEventListener('keydown', function (e) {
      if (!_modal || _modal.hidden) return;
      if (e.key === 'Escape') { e.preventDefault(); close(); }
    });

    _modal = el;
    return el;
  }

  function open(startIdx) {
    var el = ensureModal();
    var video = el.querySelector('video');
    _lastFocus = document.activeElement;
    el.hidden = false;
    document.documentElement.classList.add('st-locked');
    var idx = typeof startIdx === 'number' ? Math.max(0, Math.min(CHAPTERS.length - 1, startIdx)) : 0;
    syncChapter(CHAPTERS[idx].t);
    requestAnimationFrame(function () {
      el.classList.add('is-open');
      var box = el.querySelector('.st-box');
      if (box) box.focus();
      if (video) {
        try { video.currentTime = CHAPTERS[idx].t; } catch (err) {}
        if (!reducedMotion()) video.play().catch(function () {});
      }
    });
    if (window.AltahaTrack) window.AltahaTrack('screener_demo_opened', {});
  }

  function close() {
    if (!_modal || _modal.hidden) return;
    var video = _modal.querySelector('video');
    if (video) { try { video.pause(); } catch (err) {} }
    _modal.classList.remove('is-open');
    document.documentElement.classList.remove('st-locked');
    _modal.hidden = true;
    if (_lastFocus && _lastFocus.focus && document.contains(_lastFocus)) {
      _lastFocus.focus();
    }
  }

  return {
    open: open,
    close: close,
    chapters: CHAPTERS,
  };
});
