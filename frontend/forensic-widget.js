/* ═══════════════════════════════════════════════════════════════════════════
   Altaha — Shared Forensic Trap Detector Widget (forensic-widget.js)
   Renders CLEAN / CAUTION / TRAP verdicts, 10-point Indian XBRL + Governance
   audit checklists, and 1-tap Shareable Trap Checks across Stock Page,
   Portfolio Review, and Wealth Desk.
   ═══════════════════════════════════════════════════════════════════════════ */
(function (root) {
  'use strict';
  if (root.AltahaForensic) return;

  function esc(s) {
    return String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;')
      .replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }

  function toneOf(f) {
    if (!f) return 't-neutral';
    var v = String(f.verdict || '').toUpperCase();
    if (v === 'TRAP') return 't-bad';
    if (v === 'CAUTION') return 't-warn';
    if (v === 'CLEAN') return 't-good';
    return 't-neutral';
  }

  function shieldSvg(verdict) {
    var v = String(verdict || '').toUpperCase();
    if (v === 'TRAP') {
      return '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 2 4 5v6c0 5.5 3.4 10.6 8 12 4.6-1.4 8-6.5 8-12V5l-8-3Z"/><path d="M12 8v5"/><circle cx="12" cy="16.5" r="0.9" fill="currentColor"/></svg>';
    }
    if (v === 'CAUTION') {
      return '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 2 4 5v6c0 5.5 3.4 10.6 8 12 4.6-1.4 8-6.5 8-12V5l-8-3Z"/><path d="M12 8.5v4.5"/><circle cx="12" cy="16.2" r="0.9" fill="currentColor"/></svg>';
    }
    if (v === 'CLEAN') {
      return '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 2 4 5v6c0 5.5 3.4 10.6 8 12 4.6-1.4 8-6.5 8-12V5l-8-3Z"/><path d="m8.8 12.2 2.2 2.3 4.5-4.8"/></svg>';
    }
    return '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 2 4 5v6c0 5.5 3.4 10.6 8 12 4.6-1.4 8-6.5 8-12V5l-8-3Z"/><path d="M9.5 12h5"/></svg>';
  }

  /* ── 1. Compact Inline Forensic Verdict Pill ──────────────────────────── */
  function pill(f, opts) {
    if (!f) return '';
    opts = opts || {};
    var v = String(f.verdict || 'UNRATED').toUpperCase();
    if (v === 'UNRATED' && opts.hideUnrated) return '';
    var cls = toneOf(f);
    var issues = (f.critical_count || 0) + (f.warn_count || 0);
    var detail = '';
    if (v === 'TRAP') detail = issues + (issues === 1 ? ' red flag' : ' red flags');
    else if (v === 'CAUTION') detail = issues + (issues === 1 ? ' flag' : ' flags');
    else if (v === 'CLEAN' && f.score != null) detail = f.score + '/100';
    else detail = 'Limited filings';

    return '<span class="af-pill ' + cls + '" title="' + esc(f.headline || '') + '">' +
      shieldSvg(v) +
      '<b>' + esc(v) + '</b>' +
      (detail ? '<span>· ' + esc(detail) + '</span>' : '') +
    '</span>';
  }

  /* ── 2. Full Forensic Trap Shield Card (Stock Page, Portfolio, Wealth) ── */
  function flagRowHTML(fl) {
    var cls = fl.severity === 'critical' ? 'is-crit' : fl.severity === 'warn' ? 'is-warn' : 'is-pass';
    var badge = fl.severity === 'critical' ? 'CRITICAL' : fl.severity === 'warn' ? 'CAUTION' : 'PASSED';
    return '<div class="af-flag ' + cls + '">' +
      '<div class="af-flag-top">' +
        '<div class="af-flag-left">' +
          '<span class="af-sev">' + badge + '</span>' +
          '<span class="af-cat">' + esc(fl.category || '') + '</span>' +
          '<b>' + esc(fl.title || '') + '</b>' +
        '</div>' +
        '<span class="af-metric">' + esc(fl.metric || '') + '</span>' +
      '</div>' +
      '<p class="af-detail">' + esc(fl.detail || '') + ' <small>(' + esc(fl.source || 'Statutory Filing') + ')</small></p>' +
    '</div>';
  }

  function card(f, opts) {
    if (!f) return '';
    opts = opts || {};
    var v = String(f.verdict || 'UNRATED').toUpperCase();
    var cls = toneOf(f);
    var flags = f.flags || [];
    var badFlags = flags.filter(function (x) { return x.severity !== 'pass'; });
    var passFlags = flags.filter(function (x) { return x.severity === 'pass'; });
    var sc = f.score != null ? Number(f.score) : null;
    var heading = opts.heading || 'Altaha Forensic Trap Check';
    var waHref = 'https://wa.me/?text=' + encodeURIComponent(f.share_text || (f.symbol + ' Forensic Check: ' + v));

    var meterHtml = sc != null
      ? '<div class="af-score ' + cls + '">' +
          '<b>' + Math.round(sc) + '</b>' +
          '<small>INTEGRITY</small>' +
        '</div>'
      : '<div class="af-score t-neutral"><b>—</b><small>UNRATED</small></div>';

    var issuesHtml = badFlags.length
      ? '<div class="af-flags">' + badFlags.map(flagRowHTML).join('') + '</div>'
      : (v === 'CLEAN'
          ? '<div class="af-clean-banner">' + shieldSvg('CLEAN') +
            '<span><b>Zero accounting or governance traps detected</b> across ' + (f.checks_run || 0) + ' statutory XBRL, shareholding &amp; exchange checks.</span></div>'
          : '');

    var passHtml = passFlags.length
      ? '<details class="af-pass-fold"' + (opts.expandPassed ? ' open' : '') + '>' +
          '<summary><span>Verified clean checks (' + passFlags.length + ' of ' + (f.checks_run || passFlags.length) + ' passed)</span><i>▾</i></summary>' +
          '<div class="af-flags">' + passFlags.map(flagRowHTML).join('') + '</div>' +
        '</details>'
      : '';

    var actionsHtml = opts.share !== false
      ? '<div class="af-acts">' +
          '<button type="button" class="af-btn" data-af-copy="' + esc(f.share_text || '') + '">Copy Trap Check</button>' +
          '<a class="af-btn is-wa" href="' + esc(waHref) + '" target="_blank" rel="noopener noreferrer">Share on WhatsApp</a>' +
          '<span class="af-basis">' +
            (f.is_financial ? 'Financial-sector checks · ' : '') +
            esc((f.basis && f.basis !== 'none' ? (f.basis.charAt(0).toUpperCase() + f.basis.slice(1) + ' XBRL') : 'Statutory filings')) +
            ' · ' + (f.checks_run || 0) + '/' + (f.checks_total || 10) + ' checks read' +
          '</span>' +
        '</div>'
      : '';

    return '<div class="af-card ' + cls + (opts.compact ? ' is-compact' : '') + '">' +
      '<div class="af-head">' +
        '<div class="af-head-l">' +
          '<span class="af-kicker">' + esc(heading) + '</span>' +
          '<div class="af-verdict-row">' +
            '<span class="af-stamp ' + cls + '">' + shieldSvg(v) + esc(v) + '</span>' +
            (f.critical_count ? '<span class="af-cnt is-crit">' + f.critical_count + ' Critical</span>' : '') +
            (f.warn_count ? '<span class="af-cnt is-warn">' + f.warn_count + ' Warning</span>' : '') +
            (f.pass_count ? '<span class="af-cnt is-pass">' + f.pass_count + ' Clean</span>' : '') +
          '</div>' +
          '<p class="af-headline">' + esc(f.headline || '') + '</p>' +
        '</div>' +
        meterHtml +
      '</div>' +
      issuesHtml +
      passHtml +
      actionsHtml +
    '</div>';
  }

  /* ── 3. Delegated Copy Handler ────────────────────────────────────────── */
  function wire(container) {
    if (!container || container.__afWired) return;
    container.__afWired = true;
    container.addEventListener('click', function (ev) {
      var btn = ev.target.closest && ev.target.closest('[data-af-copy]');
      if (!btn || !container.contains(btn)) return;
      var txt = btn.getAttribute('data-af-copy') || '';
      if (!txt) return;
      var done = function () {
        var prev = btn.textContent;
        btn.textContent = 'Copied ✓';
        setTimeout(function () { btn.textContent = prev; }, 1800);
      };
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(txt).then(done).catch(done);
      } else {
        done();
      }
    });
  }

  root.AltahaForensic = {
    pill: pill,
    card: card,
    wire: wire
  };
  if (typeof module !== 'undefined') module.exports = root.AltahaForensic;
})(typeof window !== 'undefined' ? window : globalThis);
