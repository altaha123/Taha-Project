"""Daily evidence and sector money-flow intelligence. No request-time model calls."""
from bisect import bisect_right
from collections import defaultdict
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
import os

import money_flow_config as C

IST = timezone(timedelta(hours=5, minutes=30))


def _fin(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _rnd(v, nd=1):
    f = _fin(v)
    return None if f is None else round(f, nd)


def _pct_ranks(values):
    got = [(i, _fin(v)) for i, v in enumerate(values)]
    live = sorted(((v, i) for i, v in got if v is not None))
    out = [None] * len(values)
    n = len(live)
    if n == 1:
        out[live[0][1]] = 0.5
        return out
    j = 0
    while j < n:
        k = j
        while k + 1 < n and live[k + 1][0] == live[j][0]:
            k += 1
        place = (j + k) / 2.0 / (n - 1)
        for m in range(j, k + 1):
            out[live[m][1]] = place
        j = k + 1
    return out


def sentiment(days, cards, scored, hot, period):
    # Map a signed net to [0, 100] using the absolute turnover of net flows.
    def pressure(key, count):
        series = [r.get(key) for r in days[-count:]]
        if len(series) != count or None in series:
            return None
        return 50 + 50 * sum(series) / (sum(map(abs, series)) or 1)

    f, d, slow = pressure('fii', 5), pressure('dii', 5), pressure('fii', 20)
    move = (50 + (f - slow) / 2) if f is not None and slow is not None else None
    flow = [(r.get('fpi') or {}).get('latest_cr') for r in cards
            if period and (r.get('fpi') or {}).get('period_end') == period]
    strength = [(r.get('rs') or {}).get('rs_1m') for r in cards]

    def share(rows):
        known = [v for v in rows if v is not None]
        return 100 * sum(v > 0 for v in known) / len(known) if known else None

    metrics = [('FII pressure', 25, f), ('DII pressure', 20, d),
               ('Sectors with inflows', 20, share(flow)), ('FII acceleration', 15, move),
               ('Beating Nifty · 1M', 10, share(strength)),
               ('Accumulation breadth', 10, 100 * hot / scored if scored else None)]
    used = sum(w for _, w, v in metrics if v is not None)
    score = None
    if used >= 70 and f is not None and d is not None:
        score = round(sum(w * v for _, w, v in metrics if v is not None) / used)
    return dict(score=score, coverage=used, parts=[
        dict(label=k, weight=w, value=round(v, 1) if v is not None else None)
        for k, w, v in metrics])


def _forward_windows(series, bench, dates, start):
    values = {}
    for n in (5, 20, 60):
        window = dates[start:start + n + 1]
        if len(window) != n + 1 or any(not series.get(t) or not bench[t] for t in window):
            continue
        peak, dd = series[window[0]], 0.0
        for day in window:
            peak = max(peak, series[day])
            dd = min(dd, series[day] / peak - 1)
        values[n] = [round(100 * (x[window[-1]] / x[window[0]] - 1), 2)
                     for x in (series, bench)] + [round(100 * dd, 2)]
    return values


def events(cash, filings, indices):
    """Use only data already stored before entry. Late imports cannot earn past returns."""
    bench = dict(indices.get(C.BENCHMARK, []))
    dates = sorted(bench)
    positions = {day: i for i, day in enumerate(dates)}
    out = []

    def record(kind, rows, series, label, date):
        stamps = [datetime.fromisoformat(r['updated_utc']).astimezone(IST).date().isoformat()
                  for r in rows if r.get('updated_utc')]
        if len(stamps) != len(rows):
            return
        known = max(date, *stamps)
        # A bulk backfill is not a new reversal. Drop stale imports rather
        # than counting many unrelated reversals at the same entry price.
        age = datetime.fromisoformat(known) - datetime.fromisoformat(date)
        if age.days > (15 if kind == 'fpi' else 3):
            return
        start = bisect_right(dates, known)
        if start >= len(dates) or not series.get(dates[start]) or dates[start] <= known:
            return
        values = _forward_windows(series, bench, dates, start)
        if values:
            out.append(dict(kind=kind, label=label, date=date, known=known,
                            entry=dates[start], results=values))

    for i in range(3, len(cash)):
        group = cash[i - 3:i + 1]
        day = cash[i]['date']
        if day not in positions or positions[day] < 3 or [r['date'] for r in group] != dates[positions[day] - 3:positions[day] + 1]:
            continue
        for side in ('fii', 'dii'):
            key = side + '_net'
            if all((r.get(key) or 0) < 0 for r in group[:-1]) and (group[-1].get(key) or 0) > 0:
                record(side, group, bench, 'Nifty 50', day)

    sectors = defaultdict(list)
    for r in filings:
        sectors[r['sector']].append(r)
    for spec in C.SECTORS:
        if spec.get('fit') != 'clean' or not indices.get(spec['index']):
            continue
        rows = sectors[spec['name']]
        series = dict(indices[spec['index']])
        for i in range(3, len(rows)):
            group = rows[i - 3:i + 1]
            if any(not b.get('period_start') or
                   (datetime.fromisoformat(b['period_start']) - datetime.fromisoformat(a['period_end'])).days != 1
                   for a, b in zip(group, group[1:])):
                continue
            if all((r['equity_net_inr_cr'] or 0) < 0 for r in group[:-1]) and (group[-1]['equity_net_inr_cr'] or 0) > 0:
                record('fpi', group, series, spec['short'], rows[i]['period_end'])
    return sorted(out, key=lambda e: e['entry'], reverse=True)


def archive_events(cash, filings, indices):
    """
    Full-history signal study using conservative publication-lag entry dates:
    T+1 session close for daily NSE provisional FII/DII flows, and +8 calendar
    days after period_end for NSDL fortnightly reports (standard release lag).
    Clearly marked archive=True so the UI discloses the lag assumption.
    """
    bench = dict(indices.get(C.BENCHMARK, []))
    dates = sorted(bench)
    positions = {day: i for i, day in enumerate(dates)}
    out = []

    def record(kind, series, label, date, lag_days):
        known = (datetime.fromisoformat(date).date() + timedelta(days=lag_days)).isoformat()
        start = bisect_right(dates, known)
        if start >= len(dates) or not series.get(dates[start]) or dates[start] <= known:
            return
        values = _forward_windows(series, bench, dates, start)
        if values:
            out.append(dict(kind=kind, label=label, date=date, known=known,
                            entry=dates[start], results=values, archive=True))

    for i in range(3, len(cash)):
        group = cash[i - 3:i + 1]
        day = cash[i]['date']
        if day not in positions or positions[day] < 3 or [r['date'] for r in group] != dates[positions[day] - 3:positions[day] + 1]:
            continue
        for side in ('fii', 'dii'):
            key = side + '_net'
            if all((r.get(key) or 0) < 0 for r in group[:-1]) and (group[-1].get(key) or 0) > 0:
                record(side, bench, 'Nifty 50', day, 0)

    sectors = defaultdict(list)
    for r in filings:
        sectors[r['sector']].append(r)
    for spec in C.SECTORS:
        if spec.get('fit') != 'clean' or not indices.get(spec['index']):
            continue
        rows = sectors[spec['name']]
        series = dict(indices[spec['index']])
        for i in range(3, len(rows)):
            group = rows[i - 3:i + 1]
            if any(not b.get('period_start') or
                   (datetime.fromisoformat(b['period_start']) - datetime.fromisoformat(a['period_end'])).days != 1
                   for a, b in zip(group, group[1:])):
                continue
            if all((r['equity_net_inr_cr'] or 0) < 0 for r in group[:-1]) and (group[-1]['equity_net_inr_cr'] or 0) > 0:
                record('fpi', series, spec['short'], rows[i]['period_end'], 8)
    return sorted(out, key=lambda e: e['entry'], reverse=True)


def _sector_deals_summary(deals_rows, members, panel_day=None):
    """Aggregate non-prop-desk bulk & block deals by sector (5D and 30D) plus top recent tape."""
    if not deals_rows:
        return {}, []
    try:
        import deals as D
        shaped = [D._row(r['symbol'], r.get('name'), r['client'], r['side'], r['qty'],
                         r['price'], r['date'], r['kind'], r.get('remarks')) for r in deals_rows]
    except Exception:
        shaped = []
    if not shaped:
        return {}, []

    # Exclude market-maker / prop-desk rows the exact way deals.py does.
    non_prop = [r for r in shaped if r and not r.get('prop')]
    if not non_prop:
        return {}, []

    latest_iso = max(r['date'] for r in non_prop)
    try:
        anchor = panel_day or datetime.fromisoformat(latest_iso).date()
    except Exception:
        anchor = datetime.fromisoformat(latest_iso).date()
    cut_5d = (anchor - timedelta(days=7)).isoformat()

    by_sec = defaultdict(lambda: {'net_30d_cr': 0.0, 'net_5d_cr': 0.0, 'buy_30d_cr': 0.0,
                                  'sell_30d_cr': 0.0, 'deals_30d': 0, 'deals_5d': 0})
    recent = []
    short_of = {s['name']: s['short'] for s in C.SECTORS}
    slug_of = {s['name']: C.slug(s['name']) for s in C.SECTORS}

    for r in non_prop:
        sym = r.get('symbol')
        sec = (members or {}).get(sym)
        val_cr = _fin(r.get('value_cr'))
        if val_cr is None:
            q, p = _fin(r.get('qty')), _fin(r.get('price'))
            val_cr = (q * p / 1e7) if (q and p) else 0.0
        if val_cr <= 0:
            continue
        signed = val_cr if r.get('side') == 'BUY' else -val_cr
        if sec:
            b = by_sec[sec]
            b['net_30d_cr'] += signed
            b['deals_30d'] += 1
            if signed > 0:
                b['buy_30d_cr'] += val_cr
            else:
                b['sell_30d_cr'] += val_cr
            if r['date'] >= cut_5d:
                b['net_5d_cr'] += signed
                b['deals_5d'] += 1
        recent.append({
            'date': r['date'],
            'symbol': sym,
            'sector': sec,
            'short': short_of.get(sec) if sec else 'Other',
            'slug': slug_of.get(sec) if sec else None,
            'client': str(r.get('client') or '').title()[:48],
            'side': r.get('side'),
            'kind': r.get('kind'),
            'value_cr': round(val_cr, 2),
        })

    sec_out = {
        sec: {
            'net_30d_cr': round(v['net_30d_cr'], 1),
            'net_5d_cr': round(v['net_5d_cr'], 1),
            'buy_30d_cr': round(v['buy_30d_cr'], 1),
            'sell_30d_cr': round(v['sell_30d_cr'], 1),
            'deals_30d': v['deals_30d'],
            'deals_5d': v['deals_5d'],
        }
        for sec, v in by_sec.items()
    }
    # Sort recent institutional tape: most recent date first, then largest ticket size.
    recent.sort(key=lambda r: (r['date'], r['value_cr']), reverse=True)
    return sec_out, recent[:28]


def daily_sector_flows(P, members, cards, table, deals_rows=None, panel_day=None):
    """
    Everyday sector money flow from full NSE bhavcopy delivery panels + index closes + deals.
    Answers where rupees are actually flowing TODAY, over 5 sessions, and over 20 sessions,
    without waiting 2-3 weeks for NSDL's fortnightly FPI release.
    """
    import numpy as np

    sec_deals, recent_deals = _sector_deals_summary(deals_rows, members, panel_day=panel_day)
    period = None
    for c in cards or []:
        pe = (c.get('fpi') or {}).get('period_end')
        if pe and (period is None or pe > period):
            period = pe

    has_panel = bool(P and P.get('close') is not None and len(P['close']) >= 2 and members)
    dates_20d = []
    sec_metrics = {}

    if has_panel:
        cols = [col for col in P['close'].columns if col in members]
        if cols:
            win = min(len(P['close']), 60)
            close = P['close'].tail(win).reindex(columns=cols).astype('float64')
            qty = P['qty'].tail(win).reindex(columns=cols).astype('float64') if P.get('qty') is not None else None
            vwap = P['vwap'].tail(win).reindex(columns=cols).astype('float64') if P.get('vwap') is not None else close
            deliv = P['deliv'].tail(win).reindex(columns=cols).astype('float64') if P.get('deliv') is not None else None

            with np.errstate(all='ignore'):
                step = close.pct_change(fill_method=None)
                ca_mask = (step <= C.CA_DROP) | (step >= C.CA_JUMP)
                step_clean = step.where(~ca_mask)
                turn_cr = (qty * vwap / 1e7) if (qty is not None and vwap is not None) else None
                if turn_cr is not None:
                    turn_cr = turn_cr.where(turn_cr > 0)
                if turn_cr is not None and deliv is not None:
                    deliv_cr = turn_cr * (deliv.clip(lower=0.0, upper=100.0) / 100.0)
                else:
                    deliv_cr = turn_cr

                up_mask = step_clean > 0.0005
                dn_mask = step_clean < -0.0005
                up_deliv = deliv_cr.where(up_mask, 0.0) if deliv_cr is not None else None
                dn_deliv = deliv_cr.where(dn_mask, 0.0) if deliv_cr is not None else None
                signed_deliv = (up_deliv - dn_deliv) if (up_deliv is not None and dn_deliv is not None) else None
                mkt_turn = turn_cr.sum(axis=1).replace(0.0, np.nan) if turn_cr is not None else None

                # Breadth 5 sessions ago (for 5D breadth thrust)
                breadth_5d_ago = None
                if len(P['close']) >= C.BREADTH_DMA + 6:
                    c_prev = P['close'].iloc[:-5].tail(C.BREADTH_DMA).reindex(columns=cols).astype('float64')
                    s_prev = c_prev.pct_change(fill_method=None)
                    corp_prev = ((s_prev <= C.CA_DROP) | (s_prev >= C.CA_JUMP)).any()
                    dma_prev = c_prev.mean()
                    cnt_prev = c_prev.count()
                    last_prev = c_prev.iloc[-1]
                    breadth_5d_ago = {}
                    for col in cols:
                        if not bool(corp_prev.get(col, False)) and _fin(cnt_prev.get(col)) and cnt_prev[col] >= C.BREADTH_MIN_OBS:
                            px_p, dm_p = _fin(last_prev.get(col)), _fin(dma_prev.get(col))
                            if px_p is not None and dm_p is not None:
                                breadth_5d_ago[col] = px_p > dm_p

            # Use sessions after first diff row
            n_sess = len(close)
            tail_n = min(20, max(1, n_sess - 1))
            dates_20d = [ts.date().isoformat() for ts in close.index[-tail_n:]]

            by_sec_cols = defaultdict(list)
            for col in cols:
                by_sec_cols[members[col]].append(col)

            for sec, sc in by_sec_cols.items():
                if not sc:
                    continue
                m = {}
                if signed_deliv is not None and deliv_cr is not None and turn_cr is not None:
                    s_turn = turn_cr[sc].sum(axis=1)
                    s_deliv = deliv_cr[sc].sum(axis=1)
                    s_up = up_deliv[sc].sum(axis=1)
                    s_dn = dn_deliv[sc].sum(axis=1)
                    s_net = signed_deliv[sc].sum(axis=1)
                    s_share = (s_turn / mkt_turn) * 100.0 if mkt_turn is not None else None

                    # Baseline: 20 sessions strictly prior to the last 5 sessions (or earlier available)
                    if n_sess >= 12:
                        base_slice = slice(max(1, n_sess - 25), max(2, n_sess - 5))
                    else:
                        base_slice = slice(1, max(2, n_sess - 1))
                    base_deliv_daily = _fin(s_deliv.iloc[base_slice].median()) or _fin(s_deliv.iloc[base_slice].mean())
                    base_share = _fin(s_share.iloc[base_slice].mean()) if s_share is not None else None

                    d1 = _fin(s_deliv.iloc[-1])
                    n1 = _fin(s_net.iloc[-1])
                    t1 = _fin(s_turn.iloc[-1])
                    u1, dn1 = _fin(s_up.iloc[-1]) or 0.0, _fin(s_dn.iloc[-1]) or 0.0
                    bp1 = (100.0 * u1 / (u1 + dn1)) if (u1 + dn1) > 0 else 50.0
                    sh1 = _fin(s_share.iloc[-1]) if s_share is not None else None

                    w5 = min(5, max(1, n_sess - 1))
                    d5 = _fin(s_deliv.iloc[-w5:].sum())
                    n5 = _fin(s_net.iloc[-w5:].sum())
                    t5 = _fin(s_turn.iloc[-w5:].sum())
                    u5, dn5 = _fin(s_up.iloc[-w5:].sum()) or 0.0, _fin(s_dn.iloc[-w5:].sum()) or 0.0
                    bp5 = (100.0 * u5 / (u5 + dn5)) if (u5 + dn5) > 0 else 50.0
                    sh5 = _fin(s_share.iloc[-w5:].mean()) if s_share is not None else None

                    w20 = min(20, max(1, n_sess - 1))
                    d20 = _fin(s_deliv.iloc[-w20:].sum())
                    n20 = _fin(s_net.iloc[-w20:].sum())
                    u20, dn20 = _fin(s_up.iloc[-w20:].sum()) or 0.0, _fin(s_dn.iloc[-w20:].sum()) or 0.0
                    bp20 = (100.0 * u20 / (u20 + dn20)) if (u20 + dn20) > 0 else 50.0

                    # Latest session advance / decline
                    last_steps = step_clean[sc].iloc[-1]
                    adv_1d = int((last_steps > 0.0005).sum())
                    dec_1d = int((last_steps < -0.0005).sum())
                    tot_1d = int(last_steps.notna().sum())

                    spark = [round(float(v), 1) if _fin(v) is not None else 0.0 for v in s_net.iloc[-tail_n:]]
                    streak = 0
                    if spark:
                        sgn = 1 if spark[-1] > 0 else (-1 if spark[-1] < 0 else 0)
                        if sgn:
                            for v in reversed(spark):
                                if (v > 0 and sgn > 0) or (v < 0 and sgn < 0):
                                    streak += sgn
                                else:
                                    break

                    m.update({
                        'turn_1d_cr': _rnd(t1, 1),
                        'deliv_1d_cr': _rnd(d1, 1),
                        'net_1d_cr': _rnd(n1, 1),
                        'buy_pressure_1d': _rnd(bp1, 1),
                        'deliv_surge_1d': _rnd(d1 / base_deliv_daily, 2) if (d1 is not None and base_deliv_daily and base_deliv_daily > 0) else None,
                        'share_1d_pct': _rnd(sh1, 2),
                        'share_shift_1d_bps': _rnd((sh1 - base_share) * 100.0, 0) if (sh1 is not None and base_share is not None) else None,
                        'turn_5d_cr': _rnd(t5, 1),
                        'deliv_5d_cr': _rnd(d5, 1),
                        'net_5d_cr': _rnd(n5, 1),
                        'buy_pressure_5d': _rnd(bp5, 1),
                        'deliv_surge_5d': _rnd((d5 / w5) / base_deliv_daily, 2) if (d5 is not None and base_deliv_daily and base_deliv_daily > 0) else None,
                        'net_5d_pct_base': _rnd(100.0 * n5 / (base_deliv_daily * w5), 2) if (n5 is not None and base_deliv_daily and base_deliv_daily > 0) else None,
                        'share_5d_pct': _rnd(sh5, 2),
                        'share_shift_5d_bps': _rnd((sh5 - base_share) * 100.0, 0) if (sh5 is not None and base_share is not None) else None,
                        'deliv_20d_cr': _rnd(d20, 1),
                        'net_20d_cr': _rnd(n20, 1),
                        'buy_pressure_20d': _rnd(bp20, 1),
                        'adv_1d': adv_1d,
                        'dec_1d': dec_1d,
                        'adv_pct_1d': _rnd(100.0 * adv_1d / tot_1d, 1) if tot_1d else None,
                        'spark_20d': spark,
                        'streak_days': streak,
                    })

                if breadth_5d_ago is not None:
                    prev_vals = [breadth_5d_ago[c] for c in sc if c in breadth_5d_ago]
                    if len(prev_vals) >= C.MIN_MEMBERS:
                        m['breadth_5d_ago_pct'] = round(100.0 * sum(prev_vals) / len(prev_vals), 1)
                sec_metrics[sec] = m

    rows = []
    for c in cards or []:
        name = c['sector']
        if c.get('members', 0) < C.MIN_MEMBERS:
            continue
        m = sec_metrics.get(name) or {}
        rs = c.get('rs') or {}
        fpi = c.get('fpi') or {}
        br = c.get('breadth') or {}
        dl = sec_deals.get(name) or {}
        br_now = _fin(br.get('pct'))
        br_prev = _fin(m.get('breadth_5d_ago_pct'))
        br_delta = _rnd(br_now - br_prev, 1) if (br_now is not None and br_prev is not None) else None
        fpi_fresh = fpi.get('latest_cr') if (period and fpi.get('period_end') == period) else None

        rows.append({
            'sector': name,
            'short': c['short'],
            'slug': c['slug'],
            'quadrant': c.get('quadrant'),
            'score': c.get('score'),
            'rank': c.get('rank'),
            'ret_1d': rs.get('ret_1d'),
            'rs_1d': rs.get('rs_1d'),
            'ret_5d': rs.get('ret_5d'),
            'rs_5d': rs.get('rs_5d'),
            'rs_1m': rs.get('rs_1m'),
            'breadth_pct': br_now,
            'breadth_delta_5d': br_delta,
            'fpi_latest_cr': fpi_fresh,
            'fpi_direction': fpi.get('direction') if fpi_fresh is not None else None,
            'deals_5d_cr': dl.get('net_5d_cr'),
            'deals_30d_cr': dl.get('net_30d_cr'),
            'deals_30d_count': dl.get('deals_30d', 0),
            'turn_1d_cr': m.get('turn_1d_cr'),
            'deliv_1d_cr': m.get('deliv_1d_cr'),
            'net_1d_cr': m.get('net_1d_cr'),
            'buy_pressure_1d': m.get('buy_pressure_1d'),
            'deliv_surge_1d': m.get('deliv_surge_1d'),
            'share_1d_pct': m.get('share_1d_pct'),
            'share_shift_1d_bps': m.get('share_shift_1d_bps'),
            'turn_5d_cr': m.get('turn_5d_cr'),
            'deliv_5d_cr': m.get('deliv_5d_cr'),
            'net_5d_cr': m.get('net_5d_cr'),
            'buy_pressure_5d': m.get('buy_pressure_5d'),
            'deliv_surge_5d': m.get('deliv_surge_5d'),
            'net_5d_pct_base': m.get('net_5d_pct_base'),
            'share_5d_pct': m.get('share_5d_pct'),
            'share_shift_5d_bps': m.get('share_shift_5d_bps'),
            'deliv_20d_cr': m.get('deliv_20d_cr'),
            'net_20d_cr': m.get('net_20d_cr'),
            'buy_pressure_20d': m.get('buy_pressure_20d'),
            'adv_1d': m.get('adv_1d'),
            'dec_1d': m.get('dec_1d'),
            'adv_pct_1d': m.get('adv_pct_1d'),
            'spark_20d': m.get('spark_20d') or [],
            'streak_days': m.get('streak_days', 0),
        })

    if rows:
        r_bp5 = _pct_ranks([r['buy_pressure_5d'] for r in rows])
        r_n5 = _pct_ranks([r['net_5d_pct_base'] for r in rows])
        r_rs5 = _pct_ranks([r['rs_5d'] for r in rows])
        r_rs1 = _pct_ranks([r['rs_1d'] for r in rows])
        r_sg5 = _pct_ranks([r['deliv_surge_5d'] for r in rows])
        r_sh5 = _pct_ranks([r['share_shift_5d_bps'] for r in rows])
        wmap = [('bp5', 0.30), ('n5', 0.25), ('rs5', 0.20), ('rs1', 0.10), ('sg5', 0.10), ('sh5', 0.05)]

        for i, r in enumerate(rows):
            vals = {'bp5': r_bp5[i], 'n5': r_n5[i], 'rs5': r_rs5[i],
                    'rs1': r_rs1[i], 'sg5': r_sg5[i], 'sh5': r_sh5[i]}
            wt = sum(w for k, w in wmap if vals[k] is not None)
            ds = round(100.0 * sum(w * vals[k] for k, w in wmap if vals[k] is not None) / wt, 1) if wt > 0 else None
            r['daily_score'] = ds

            fpi_v = _fin(r['fpi_latest_cr'])
            net5 = _fin(r['net_5d_cr'])
            rs5 = _fin(r['rs_5d'])
            daily_bull = (ds is not None and ds >= 58) and ((net5 is not None and net5 > 0) or (rs5 is not None and rs5 > 0.3))
            daily_bear = (ds is not None and ds <= 42) and ((net5 is not None and net5 < 0) or (rs5 is not None and rs5 < -0.3))

            if daily_bull and fpi_v is not None and fpi_v > 0:
                conf = 'Confirmed Inflow'
            elif daily_bull and (fpi_v is None or fpi_v <= 0):
                conf = 'Early Rotation'
            elif daily_bear and fpi_v is not None and fpi_v > 0:
                conf = 'Divergence'
            elif daily_bear and fpi_v is not None and fpi_v < 0:
                conf = 'Distribution'
            elif daily_bull:
                conf = 'Confirmed Inflow'
            elif daily_bear:
                conf = 'Distribution'
            elif net5 is not None and net5 > 0 and (ds is None or ds >= 50):
                conf = 'Improving Tape'
            elif net5 is not None and net5 < 0 and (ds is None or ds < 50):
                conf = 'Weakening Tape'
            else:
                conf = 'Balanced'
            r['confluence'] = conf

        rows.sort(key=lambda r: (r['daily_score'] is None, -(r['daily_score'] or 0.0), -(r['net_5d_cr'] or 0.0), r['sector']))
        for idx, r in enumerate(rows, 1):
            r['daily_rank'] = idx

    return rows, dates_20d, recent_deals


def build_verdict(payload, daily_sectors):
    """Synthesise an immediate 5-second answer: where is money moving right now?"""
    market = payload.get('market') or {}
    latest = market.get('latest') or {}
    fii, dii = _fin(latest.get('fii')), _fin(latest.get('dii'))
    cap_rot = payload.get('cap_rotation') or {}

    pos = [r for r in daily_sectors if (_fin(r.get('net_5d_cr')) or 0) > 0 or (_fin(r.get('daily_score')) or 0) >= 60]
    neg = [r for r in reversed(daily_sectors) if (_fin(r.get('net_5d_cr')) or 0) < 0 or (_fin(r.get('daily_score')) or 100) <= 40]
    inflow_leaders = (pos or daily_sectors)[:3]
    outflow_leaders = (neg or list(reversed(daily_sectors)))[:3]
    early = [r for r in daily_sectors if r.get('confluence') == 'Early Rotation'][:3]
    div = [r for r in daily_sectors if r.get('confluence') == 'Divergence'][:3]

    total = len(daily_sectors)
    pos_count = sum(1 for r in daily_sectors if (_fin(r.get('net_5d_cr')) or 0) > 0)
    pos_share = (pos_count / total) if total else 0.5
    if pos_share >= 0.65 and ((fii or 0) + (dii or 0) >= 0):
        tone = 'Broad Risk-On Inflow'
    elif pos_share <= 0.35:
        tone = 'Defensive / Broad Outflow'
    elif cap_rot.get('regime'):
        tone = cap_rot['regime']
    else:
        tone = 'Selective Sector Rotation'

    bits = []
    if fii is not None and dii is not None:
        if fii < 0 < dii:
            cov = round(100 * dii / abs(fii)) if abs(fii) > 0 else 0
            bits.append(f"DIIs (+₹{dii:,.0f} Cr) absorbed {cov}% of FII selling (−₹{abs(fii):,.0f} Cr)")
        elif fii > 0 and dii > 0:
            bits.append(f"Both FIIs (+₹{fii:,.0f} Cr) and DIIs (+₹{dii:,.0f} Cr) bought the cash market")
        elif fii < 0 and dii < 0:
            bits.append(f"Both FIIs (−₹{abs(fii):,.0f} Cr) and DIIs (−₹{abs(dii):,.0f} Cr) sold cash equities")
        else:
            bits.append(f"FIIs posted ₹{fii:+,.0f} Cr against DIIs at ₹{dii:+,.0f} Cr")
    if inflow_leaders and outflow_leaders:
        in_names = ', '.join(r['short'] for r in inflow_leaders)
        out_names = ', '.join(r['short'] for r in outflow_leaders[:2])
        bits.append(f"5D delivery money is concentrating in {in_names}, while draining from {out_names}")
    elif inflow_leaders:
        in_names = ', '.join(r['short'] for r in inflow_leaders)
        bits.append(f"5D delivery money is concentrating in {in_names}")
    elif outflow_leaders:
        out_names = ', '.join(r['short'] for r in outflow_leaders[:2])
        bits.append(f"5D delivery money is draining from {out_names}")

    headline = '. '.join(bits) + '.' if bits else 'Daily institutional flows and sector delivery pressure, ranked.'

    def slim(r):
        return {
            'short': r['short'], 'slug': r['slug'], 'daily_score': r.get('daily_score'),
            'net_1d_cr': r.get('net_1d_cr'), 'net_5d_cr': r.get('net_5d_cr'),
            'rs_1d': r.get('rs_1d'), 'rs_5d': r.get('rs_5d'),
            'deliv_surge_5d': r.get('deliv_surge_5d'), 'share_shift_5d_bps': r.get('share_shift_5d_bps'),
            'fpi_latest_cr': r.get('fpi_latest_cr'), 'confluence': r.get('confluence'),
            'buy_pressure_5d': r.get('buy_pressure_5d'),
        }

    return {
        'tone': tone,
        'headline': headline,
        'inflow_sectors_5d': pos_count,
        'outflow_sectors_5d': total - pos_count,
        'inflow_leaders': [slim(r) for r in inflow_leaders],
        'outflow_leaders': [slim(r) for r in outflow_leaders],
        'early_rotations': [slim(r) for r in early],
        'divergences': [slim(r) for r in div],
    }


def _stock_flow_score(row):
    """
    Calibrated daily institutional footprint score (0..100) using delivered rupee surge
    (deliv_val_ratio) alongside delivery %, up-volume days, and bulk/block deals.
    Surfaces real institutional accumulation on NSE days without altering accumulation_score().
    """
    if row.get('corporate_action') or row.get('deliv_ratio') is None:
        return None
    if (row.get('turnover_cr') or 0) < C.ACC_MIN_TURNOVER_CR:
        return None
    # 1. Delivered Rupee Surge (5D avg delivered Rs Cr vs 20D baseline): 0.9x -> 0, 2.1x -> 35
    dvr = _fin(row.get('deliv_val_ratio'))
    p_dvr = max(0.0, min(1.0, ((dvr or 0.9) - 0.9) / 1.2)) * 35.0
    # 2. Delivery % lift (5D avg deliv% vs 20D baseline): 0.9x -> 0, 1.35x -> 25
    dr = _fin(row.get('deliv_ratio'))
    p_dr = max(0.0, min(1.0, ((dr or 0.9) - 0.9) / 0.45)) * 25.0
    # 3. Price-volume participation: up_vol_days (up to 20) + positive 5D move (up to 5)
    uv = row.get('up_vol_days') or 0
    chg5 = _fin(row.get('chg_5d')) or 0.0
    p_pv = min(20.0, uv * 4.5) + (5.0 if chg5 > 0.5 else (2.5 if chg5 > 0 else 0.0))
    # 4. Bulk / block deals (+/- 15)
    net = _fin((row.get('deals') or {}).get('net_cr'))
    p_deal = (15.0 if net > 0 else -15.0) if (net is not None and abs(net) >= C.ACC_DEAL_MIN_CR) else 0.0
    return round(max(0.0, min(100.0, p_dvr + p_dr + p_pv + p_deal)), 1)


def _leader_tag(r):
    if (_fin(r.get('net')) or 0) >= 5:
        return 'Deal-backed'
    if _fin(r.get('range10')) is not None and r['range10'] <= 6 and (r.get('deliv_ratio') or 0) > 1.05:
        return 'Quiet coil'
    if (_fin(r.get('deliv_val_ratio')) or 0) >= 1.6 and (r.get('chg_5d') or 0) > 0:
        return 'Delivery surge'
    if _fin(r.get('near_high')) is not None and r['near_high'] >= -3 and (r.get('vol_ratio_5d') or 0) >= 1.2:
        return 'Breakout pressure'
    return 'Steady accum'


def commentary(payload, sectors, use_ai=False, daily_sectors=None):
    """The model edits by selecting verified sentences. It cannot invent numbers."""
    market = payload['market']
    facts = []
    for k in ('fii', 'dii'):
        v = market.get('latest', {}).get(k)
        if v is not None:
            facts.append(f"{market['latest']['date']} · {k.upper()} net cash flow was ₹{v:+,.0f} crore.")
    f, d = market.get('fii_5d'), market.get('dii_5d')
    if f is not None and d is not None and market.get('sessions_in_5d') == 5:
        facts.append(f"Over five recorded sessions, FIIs and DIIs together posted ₹{f + d:+,.0f} crore.")
        if f < 0 < d:
            facts.append(f"Domestic buying equalled {100 * d / abs(f):.0f}% of foreign selling over five recorded sessions.")

    # Everyday delivery-tape facts (the missing daily voice!)
    if daily_sectors:
        by_net5 = [r for r in daily_sectors if _fin(r.get('net_5d_cr')) is not None]
        if by_net5:
            top_in = max(by_net5, key=lambda r: r['net_5d_cr'])
            top_out = min(by_net5, key=lambda r: r['net_5d_cr'])
            if top_in['net_5d_cr'] > 0:
                sg = f" ({top_in['deliv_surge_5d']:.2f}× usual delivery)" if top_in.get('deliv_surge_5d') else ""
                facts.append(f"Daily tape (5D) · {top_in['short']} led net delivery inflow at ₹{top_in['net_5d_cr']:+,.0f} crore{sg}.")
            if top_out['net_5d_cr'] < 0:
                facts.append(f"Daily tape (5D) · {top_out['short']} saw the heaviest delivery outflow at ₹{top_out['net_5d_cr']:+,.0f} crore.")
        early = [r for r in daily_sectors if r.get('confluence') == 'Early Rotation']
        if early:
            e0 = early[0]
            facts.append(f"Early rotation · {e0['short']} posted ₹{(e0.get('net_5d_cr') or 0):+,.0f} crore 5D delivery flow before NSDL FPI confirmation.")
        by_shift = [r for r in daily_sectors if _fin(r.get('share_shift_5d_bps')) is not None]
        if by_shift:
            sh = max(by_shift, key=lambda r: r['share_shift_5d_bps'])
            if sh['share_shift_5d_bps'] >= 15:
                facts.append(f"Turnover share · {sh['short']} gained +{sh['share_shift_5d_bps']:.0f} bps of NSE cash turnover over 5 sessions vs its 20D norm.")

    period = (payload['fpi'].get('latest_period') or {}).get('end')
    ranked = sorted(((c['fpi']['latest_cr'], c['short']) for c in sectors if period and
                     (c.get('fpi') or {}).get('period_end') == period and c['fpi'].get('latest_cr') is not None))
    for v, name in ([ranked[-1]] if ranked and ranked[-1][0] > 0 else []) + ([ranked[0]] if ranked and ranked[0][0] < 0 else []):
        facts.append(f"Fortnight to {period} · {name} saw the largest reported sector {'inflow' if v > 0 else 'outflow'} at ₹{abs(v):,.0f} crore.")
    for v, name in sorted(ranked, key=lambda pair: -abs(pair[0])):
        c = next(c for c in sectors if c['short'] == name)
        rs = (c.get('rs') or {}).get('rs_1m')
        if rs is not None and rs * v < 0:
            facts.append(f"{name} posted ₹{v:+,.0f} crore in the fortnight to {period}, while its one-month performance vs Nifty was {rs:+.1f} points.")
    if use_ai and len(facts) > 3:
        try:
            import score_explain as ai
            key = 'MF-' + hashlib.sha256(json.dumps(facts).encode()).hexdigest()[:16]
            hit = ai.cached(key, 'flow')
            if hit:
                return hit
            if ai.configured() and not ai.gate():
                body = dict(model=ai.MODEL, temperature=0, max_completion_tokens=700, messages=[
                    dict(role='system', content='Edit an Indian market brief. Pick three distinct facts that best explain cash flows and sector divergences. Return only a JSON array of three zero-based indices.'),
                    dict(role='user', content=json.dumps(dict(enumerate(facts))))])
                if ai.MODEL.startswith('openai/gpt-oss'):
                    body.update(reasoning_effort='low', include_reasoning=False)
                response = ai._post(ai.GROQ_URL, {'Authorization': 'Bearer ' + os.environ['GROQ_API_KEY'],
                                                  'Content-Type': 'application/json'}, body, 10).json()
                ai._add_tokens(response.get('usage', {}).get('total_tokens') or 0)
                selected = json.loads(response['choices'][0]['message']['content'])
                if (isinstance(selected, list) and len(selected) == len(set(selected)) == 3
                        and all(type(i) is int and 0 <= i < len(facts) for i in selected)):
                    result = dict(ai=True, lines=[facts[i] for i in selected], model=ai.MODEL)
                    ai._store(key, 'flow', result)
                    return result
        except Exception:
            pass  # Missing provider, quota or invalid output leaves the factual brief available.
    return dict(ai=False, lines=facts[:6])


def fao_positioning(fao_rows, market=None):
    """
    Daily NSE Participant-wise F&O Open Interest analysis (FII, DII, Client, Pro).
    Reveals whether FIIs are genuinely risk-on, hedged, or in an extreme short-covering zone.
    """
    if not fao_rows:
        return {'available': False, 'sessions': 0}

    def stats(p):
        if not p:
            return None
        il, is_ = float(p.get('fut_idx_long') or 0), float(p.get('fut_idx_short') or 0)
        sl, ss = float(p.get('fut_stk_long') or 0), float(p.get('fut_stk_short') or 0)
        cl, cs = float(p.get('opt_idx_call_long') or 0), float(p.get('opt_idx_call_short') or 0)
        pl, ps = float(p.get('opt_idx_put_long') or 0), float(p.get('opt_idx_put_short') or 0)
        itot = il + is_
        stot = sl + ss
        return {
            'idx_long': round(il), 'idx_short': round(is_), 'idx_net': round(il - is_),
            'idx_long_pct': round(100.0 * il / itot, 1) if itot > 0 else 50.0,
            'stk_long': round(sl), 'stk_short': round(ss), 'stk_net': round(sl - ss),
            'stk_long_pct': round(100.0 * sl / stot, 1) if stot > 0 else 50.0,
            'call_net': round(cl - cs), 'put_net': round(pl - ps),
        }

    hist = []
    for row in fao_rows[-30:]:
        ps = row.get('participants') or {}
        fii_s = stats(ps.get('FII'))
        cli_s = stats(ps.get('Client'))
        if not fii_s:
            continue
        hist.append({
            'date': row['date'],
            'fii_long_pct': fii_s['idx_long_pct'],
            'fii_idx_net': fii_s['idx_net'],
            'fii_stk_net': fii_s['stk_net'],
            'client_long_pct': cli_s['idx_long_pct'] if cli_s else None,
        })
    if not hist:
        return {'available': False, 'sessions': 0}

    last_row = fao_rows[-1]
    prev_row = fao_rows[-2] if len(fao_rows) >= 2 else None
    p5_row = fao_rows[-6] if len(fao_rows) >= 6 else (fao_rows[0] if len(fao_rows) >= 2 else None)

    ps = last_row.get('participants') or {}
    fii = stats(ps.get('FII')) or {}
    client = stats(ps.get('Client')) or {}
    dii = stats(ps.get('DII')) or {}
    pro = stats(ps.get('Pro')) or {}

    prev_fii = stats((prev_row.get('participants') or {}).get('FII')) if prev_row else None
    p5_fii = stats((p5_row.get('participants') or {}).get('FII')) if p5_row else None
    if prev_fii:
        fii['idx_chg_1d'] = fii['idx_net'] - prev_fii['idx_net']
        fii['stk_chg_1d'] = fii['stk_net'] - prev_fii['stk_net']
        fii['long_pct_chg_1d'] = round(fii['idx_long_pct'] - prev_fii['idx_long_pct'], 1)
    if p5_fii:
        fii['idx_chg_5d'] = fii['idx_net'] - p5_fii['idx_net']

    lp = fii.get('idx_long_pct', 50.0)
    if lp < 22:
        zone = 'Extreme Short · Squeeze Zone'
    elif lp < 38:
        zone = 'Bearish Hedged'
    elif lp <= 60:
        zone = 'Balanced Positioning'
    elif lp <= 75:
        zone = 'Bullish Long'
    else:
        zone = 'Crowded Long · Caution'

    cash_fii = _fin(((market or {}).get('latest') or {}).get('fii'))
    chg1 = fii.get('idx_chg_1d') or 0
    stk_net = fii.get('stk_net') or 0

    if cash_fii is not None and cash_fii > 0 and (chg1 > 0 or lp >= 55):
        regime = 'High-Conviction Risk-On'
        note = 'FIIs bought cash equities alongside constructive index futures positioning.'
    elif cash_fii is not None and cash_fii < 0 and chg1 >= 2500:
        regime = 'Short-Covering Turn'
        note = 'Despite cash selling, FIIs covered index futures shorts — often an early stabilisation tell.'
    elif lp < 35 and stk_net > 0:
        regime = 'Index-Hedged Stock Accumulation'
        note = f"FIIs are short index futures ({lp:.1f}% long) while holding {stk_net:+,} net long single-stock futures."
    elif cash_fii is not None and cash_fii < 0 and chg1 < -2000:
        regime = 'Full Institutional Hedging'
        note = 'FIIs sold cash equities and added fresh index futures shorts simultaneously.'
    else:
        regime = 'Mixed Cash & Derivatives'
        note = f"FII Index Futures sit at {lp:.1f}% long ({fii.get('idx_net', 0):+,} net contracts) against Retail at {client.get('idx_long_pct', 50.0):.1f}% long."

    return {
        'available': True,
        'date': last_row['date'],
        'sessions': len(hist),
        'fii': fii,
        'client': client,
        'dii': dii,
        'pro': pro,
        'zone': zone,
        'regime': regime,
        'note': note,
        'history': hist,
    }


def mf_sector_flows(members, cards, holdings_mod=None):
    """
    Domestic Mutual Fund Sector Allocation Shifts (MoM) from stored SEBI monthly
    AMC disclosures (holdings_store.fund_holdings), matched strictly on AMCs present
    in both consecutive months so coverage changes never fabricate flows.
    """
    if not members:
        return {'available': False}
    try:
        hs = holdings_mod
        if hs is None:
            import holdings_store as hs
        conn = hs._connect()
        months = [r[0] for r in conn.execute(
            "SELECT DISTINCT as_of FROM fund_holdings ORDER BY as_of DESC LIMIT 6"
        ).fetchall()]
        if len(months) < 2:
            return {'available': False, 'months': months}

        # Pick the newest pair of months with at least 2 matched AMCs
        latest_m = prev_m = None
        matched_amcs = []
        for idx in range(len(months) - 1):
            m1, m2 = months[idx], months[idx + 1]
            a1 = {r[0] for r in conn.execute("SELECT DISTINCT amc_id FROM fund_holdings WHERE as_of=?", (m1,))}
            a2 = {r[0] for r in conn.execute("SELECT DISTINCT amc_id FROM fund_holdings WHERE as_of=?", (m2,))}
            common = sorted(a1 & a2)
            if len(common) >= 2:
                latest_m, prev_m, matched_amcs = m1, m2, common
                break
        if not latest_m:
            return {'available': False, 'months': months}

        marks = ",".join("?" * len(matched_amcs))
        sql = (
            "SELECT as_of, symbol, SUM(COALESCE(value_lakh, 0)) AS val_lakh"
            " FROM fund_holdings"
            f" WHERE as_of IN (?, ?) AND amc_id IN ({marks}) AND symbol IS NOT NULL AND symbol != ''"
            " GROUP BY as_of, symbol"
        )
        cur_by_sec = defaultdict(float)
        prev_by_sec = defaultdict(float)
        for r in conn.execute(sql, [latest_m, prev_m] + matched_amcs):
            sym = str(r['symbol']).strip().upper()
            sec = members.get(sym)
            if not sec:
                continue
            cr = float(r['val_lakh'] or 0.0) / 100.0
            if cr <= 0:
                continue
            if r['as_of'] == latest_m:
                cur_by_sec[sec] += cr
            else:
                prev_by_sec[sec] += cr
    except Exception:
        return {'available': False}

    tot_cur = sum(cur_by_sec.values())
    tot_prev = sum(prev_by_sec.values())
    if tot_cur <= 0 or tot_prev <= 0:
        return {'available': False}

    fpi_by_sec = {}
    for c in cards or []:
        fpi_by_sec[c['sector']] = {
            'short': c['short'], 'slug': c['slug'],
            'fpi_cr': (c.get('fpi') or {}).get('latest_cr'),
            'fpi_sum3_cr': (c.get('fpi') or {}).get('sum3_cr'),
        }

    rows = []
    for spec in C.SECTORS:
        sec = spec['name']
        c_cr = cur_by_sec.get(sec, 0.0)
        p_cr = prev_by_sec.get(sec, 0.0)
        if c_cr <= 0 and p_cr <= 0:
            continue
        w_cur = 100.0 * c_cr / tot_cur
        w_prev = 100.0 * p_cr / tot_prev
        w_bps = round((w_cur - w_prev) * 100.0, 0)
        d_cr = round(c_cr - p_cr, 1)
        fmeta = fpi_by_sec.get(sec) or {}
        fpi_v = _fin(fmeta.get('fpi_sum3_cr'))
        if fpi_v is None:
            fpi_v = _fin(fmeta.get('fpi_cr'))

        mf_up = w_bps >= 5 or (d_cr > 0 and w_bps >= 0)
        mf_dn = w_bps <= -5 or (d_cr < 0 and w_bps <= 0)
        if mf_up and (fpi_v is not None and fpi_v > 0):
            tug = 'Double Buying'
        elif mf_up and (fpi_v is not None and fpi_v < 0):
            tug = 'Domestic Handover'
        elif mf_dn and (fpi_v is not None and fpi_v > 0):
            tug = 'FPI-Led'
        elif mf_dn and (fpi_v is not None and fpi_v < 0):
            tug = 'Double Exit'
        else:
            tug = 'Balanced'

        rows.append({
            'sector': sec, 'short': spec['short'], 'slug': C.slug(sec),
            'mf_curr_cr': round(c_cr, 1), 'mf_prev_cr': round(p_cr, 1),
            'mf_delta_cr': d_cr, 'mf_weight_pct': round(w_cur, 2),
            'mf_shift_bps': w_bps,
            'fpi_latest_cr': fmeta.get('fpi_cr'),
            'fpi_sum3_cr': fmeta.get('fpi_sum3_cr'),
            'tug': tug,
        })

    rows.sort(key=lambda r: (-r['mf_shift_bps'], -r['mf_delta_cr']))
    return {
        'available': bool(rows),
        'latest_month': latest_m,
        'prev_month': prev_m,
        'matched_amcs': len(matched_amcs),
        'total_curr_cr': round(tot_cur, 0),
        'total_delta_cr': round(tot_cur - tot_prev, 0),
        'double_buying': [r['short'] for r in rows if r['tug'] == 'Double Buying'][:4],
        'domestic_handover': [r['short'] for r in rows if r['tug'] == 'Domestic Handover'][:4],
        'double_exit': [r['short'] for r in rows if r['tug'] == 'Double Exit'][:4],
        'rows': rows,
    }


def morning_brief(payload):
    """Crisp 4-bullet pre-market flow brief for Telegram, /moneyflow/brief, and Share Card."""
    ins = (payload or {}).get('insights') or {}
    market = (payload or {}).get('market') or {}
    latest = market.get('latest') or {}
    fao = ins.get('fao') or {}
    verdict = ins.get('verdict') or {}
    bullets = []

    fii, dii = _fin(latest.get('fii')), _fin(latest.get('dii'))
    if fii is not None and dii is not None:
        bullets.append(
            f"Cash ({latest.get('date', '')}): FII ₹{fii:+,.0f} Cr · DII ₹{dii:+,.0f} Cr · Combined ₹{fii + dii:+,.0f} Cr."
        )
    if fao.get('available') and fao.get('fii'):
        ff = fao['fii']
        chg = f" ({ff['idx_chg_1d']:+,} 1D)" if ff.get('idx_chg_1d') is not None else ""
        bullets.append(
            f"F&O Positioning ({fao.get('date', '')}): FII Index Futures {ff['idx_long_pct']:.1f}% long ({ff['idx_net']:+,}{chg}) · {fao.get('zone', '')}."
        )
    if verdict.get('inflow_leaders'):
        in_str = ', '.join(
            f"{r['short']} (₹{r['net_5d_cr']:+,.0f} Cr)" if _fin(r.get('net_5d_cr')) is not None else r['short']
            for r in verdict['inflow_leaders'][:3]
        )
        bullets.append(f"5D Daily Inflows: {in_str}.")
    early = [r['short'] for r in verdict.get('early_rotations') or []]
    divs = [r['short'] for r in verdict.get('divergences') or []]
    if early or divs:
        parts = []
        if early:
            parts.append("Early rotation (ahead of NSDL): " + ", ".join(early))
        if divs:
            parts.append("Divergence / cooling: " + ", ".join(divs))
        bullets.append(" · ".join(parts) + ".")

    as_of = (payload or {}).get('as_of') or ''
    title = f"Altaha Money Flow · Pre-Market Brief ({as_of})" if as_of else "Altaha Money Flow · Pre-Market Brief"
    text = title + "\n" + "\n".join("• " + b for b in bullets) if bullets else title
    return {'date': as_of, 'title': title, 'bullets': bullets, 'text': text}


def build(payload, table, cards, panel_day, graded, cash, filings, frames,
          P=None, members=None, deals_rows=None, fao_rows=None, holdings_mod=None):
    period = (payload['fpi'].get('latest_period') or {}).get('end')
    for r in graded:
        if 'flow_score' not in r:
            r['flow_score'] = _stock_flow_score(r)

    # Calibrated accumulation breadth: real NSE stocks rarely clear raw score 60
    # without a bulk deal, so count either classic score >= 60 or calibrated flow_score >= 60.
    hot = sum(1 for r in graded if (r.get('score') or 0) >= 60 or (r.get('flow_score') or 0) >= 60)
    score = sentiment(payload['market']['days'], cards, len(graded), hot, period)
    bench = frames.get(C.BENCHMARK, [])
    changes = {t: round((v / bench[i - 1][1] - 1) * 100, 2) for i, (t, v) in enumerate(bench)
               if i and bench[i - 1][1] and v}

    daily_sectors, daily_dates, recent_deals = daily_sector_flows(
        P, members, cards, table, deals_rows=deals_rows, panel_day=panel_day
    )
    verdict = build_verdict(payload, daily_sectors)
    fao = fao_positioning(fao_rows or [], market=payload.get('market'))
    mf = mf_sector_flows(members, cards, holdings_mod=holdings_mod)

    # Map sector slug -> daily confluence so leaders can filter by "Inflow sectors only"
    daily_conf = {r['slug']: r.get('confluence') for r in daily_sectors}

    # Qualifying accumulation leaders: keep high classic scores at top (preserving fixture order),
    # and surface genuine NSE daily accumulation names (flow_score >= 52 or score >= 38 or strong deal).
    qual = []
    for r in graded:
        sc = _fin(r.get('score')) or 0.0
        fs = _fin(r.get('flow_score')) or 0.0
        dvr = _fin(r.get('deliv_val_ratio')) or 0.0
        net = _fin((r.get('deals') or {}).get('net_cr')) or 0.0
        if sc >= 38 or fs >= 52 or (dvr >= 1.35 and (r.get('up_vol_days') or 0) >= 2) or net >= 5.0:
            item = {k: r.get(k) for k in (
                'symbol', 'name', 'price', 'score', 'flow_score', 'deliv_pct', 'deliv_5d',
                'deliv_base', 'deliv_cr_1d', 'deliv_cr_5d', 'deliv_val_ratio', 'deliv_streak',
                'vol_ratio', 'vol_ratio_5d', 'deliv_ratio', 'range10',
                'chg_1d', 'chg_5d', 'near_high', 'up_vol_days', 'above_50dma',
                'turnover_cr', 'reasons', 'closes')}
            item['slug'] = C.slug(r['sector'])
            item['net'] = (r.get('deals') or {}).get('net_cr')
            item['tag'] = _leader_tag(item)
            item['sector_confluence'] = daily_conf.get(item['slug'])
            qual.append(item)

    qual.sort(key=lambda r: (
        -max(r.get('score') or 0.0, r.get('flow_score') or 0.0),
        -(r.get('score') or 0.0),
        -(r.get('deliv_val_ratio') or 0.0),
        r['symbol'],
    ))
    leaders = qual[:80]

    # Distribution alerts: stocks showing active heavy selling on volume + delivery.
    dist = []
    for r in graded:
        chg5 = _fin(r.get('chg_5d'))
        uv = r.get('up_vol_days') or 0
        vr5 = _fin(r.get('vol_ratio_5d')) or 0.0
        dvr = _fin(r.get('deliv_val_ratio')) or 0.0
        net = _fin((r.get('deals') or {}).get('net_cr')) or 0.0
        if chg5 is not None and chg5 <= -2.0 and uv <= 1 and (vr5 >= 1.15 or dvr >= 1.15 or net <= -5.0):
            dist_intensity = round(min(100.0, abs(chg5) * 4.0 + max(0.0, vr5 - 1.0) * 20.0 + (15.0 if net <= -5.0 else 0.0)), 1)
            dist.append({
                'symbol': r['symbol'], 'name': r.get('name'), 'slug': C.slug(r['sector']),
                'price': r.get('price'), 'chg_1d': r.get('chg_1d'), 'chg_5d': chg5,
                'deliv_5d': r.get('deliv_5d'), 'deliv_val_ratio': r.get('deliv_val_ratio'),
                'vol_ratio_5d': r.get('vol_ratio_5d'), 'net': (r.get('deals') or {}).get('net_cr'),
                'dist_score': dist_intensity, 'closes': r.get('closes'),
            })
    dist.sort(key=lambda r: (-r['dist_score'], r['chg_5d']))

    verified_studies = events(cash, filings, frames)
    arch_studies = archive_events(cash, filings, frames)

    out = dict(
        sentiment=score,
        delivery_date=panel_day.isoformat() if panel_day else None,
        index_date=bench[-1][0] if bench else None,
        universe={s: [C.slug(r['sector']), r['price']] for s, r in table.items()},
        leaders=leaders,
        distribution=dist[:24],
        daily_sectors=daily_sectors,
        daily_dates=daily_dates,
        recent_deals=recent_deals,
        verdict=verdict,
        fao=fao,
        mf_flows=mf,
        calendar=[dict(date=r['date'], nifty=changes.get(r['date']),
                       **{k: r.get(k) for k in ('fii_net', 'dii_net', 'fii_buy', 'dii_buy', 'fii_sell', 'dii_sell')})
                  for r in cash],
        studies=verified_studies,
        studies_archive=arch_studies,
        brief=commentary(payload, cards, daily_sectors=daily_sectors),
    )
    out['morning_brief'] = morning_brief({'as_of': payload.get('as_of'), 'market': payload.get('market'), 'insights': out})
    return out
