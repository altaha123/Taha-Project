"""Alpha 20 — Demat Elasticity & Recoil 20-session (+10% net target) engine.

Point-in-time pure-NumPy feature and ranking code using NSE full delivery & VWAP
archives (sec_bhavdata_full) plus corporate-equity ISIN checks.
Zero future prices, zero external ML runtime libraries.
"""
from functools import lru_cache
import json
from pathlib import Path
from typing import NamedTuple

import numpy as np

WINDOW = 46          # 41-session stock tensor + 5 prior sessions for breadth trajectory
STOCK_WINDOW = 41    # continuous sessions required per stock at each cross-section
HOLD = 20
TARGET_GROSS = 10.5  # +10.50% gross from next open = +10.01% net after 0.49% costs
TARGET_NET = 10.01
CLOSE_STOP = 7.0     # daily close <= -7.0% from entry open -> exit at next session open
CAT_STOP = 12.0      # hard intraday catastrophe floor (-12.0%)
COST = 0.49
LIMIT = 3
MAX_CORR = 0.72
VERSION = 1

MODEL = Path(__file__).with_name("alpha20_model.json")

ETF_SUFFIXES = (
    "ETF", "BEES", "IETF", "LIQUID", "GOLD", "SILVER",
    "NIFTY", "SENSEX", "NV20", "MOM50", "ALPHA",
)

RECIPE = dict(
    version=VERSION,
    window=WINDOW,
    hold=HOLD,
    target_gross=TARGET_GROSS,
    close_stop=CLOSE_STOP,
    cat_stop=CAT_STOP,
    cost=COST,
    limit=LIMIT,
    correlation=MAX_CORR,
    recoil_p_floor=0.42,
    recoil_edge_floor=1.50,
    thrust_p_floor=0.48,
    thrust_edge_floor=2.50,
)

FEAT_KEYS = (
    "mkt_dvwap_breadth", "mkt_dvwap40_breadth", "mkt_breadth_chg5", "mkt_breadth_min5",
    "mkt_ret5", "mkt_ret10", "mkt_breadth1",
    "atr20", "coil_ratio", "dvwap20_dist", "dvwap40_dist", "dvwap_slope",
    "ticket_x", "ticket_skew20", "deliv_pct", "deliv_val_x", "signed_deliv20",
    "deliv_ratio_up_dn", "vwap_dom1", "close_loc", "ret_asym", "elasticity_asym",
    "ret5", "ret20", "rel20", "rel40", "dd40_pct",
)


class FullBar(NamedTuple):
    open: float
    high: float
    low: float
    close: float
    vwap: float
    volume: float
    val_cr: float
    trades: float
    deliv_qty: float
    deliv_pct: float


def _rolling_median_prior20(mat):
    """mat: shape (41, N). For each row t in 20..40, median of mat[t-20:t]."""
    out = np.full_like(mat, np.nan, dtype=np.float64)
    for t in range(20, mat.shape[0]):
        out[t] = np.median(mat[t - 20:t], axis=0)
    return out


def _cross_section_41(history_41, bad_symbols=()):
    """Compute point-in-time tensors for one 41-session slice (oldest first)."""
    if len(history_41) != STOCK_WINDOW:
        raise ValueError(f"Expected {STOCK_WINDOW} sessions")
    last = history_41[-1]
    bad = set(bad_symbols)
    symbols = sorted(
        s for s, b in last.items()
        if s not in bad
        and not s.endswith(ETF_SUFFIXES)
        and b.close >= 30.0
        and b.val_cr >= 2.0
        and b.high > b.low
        and all(s in day for day in history_41[:-1])
    )
    if not symbols:
        return [], {}, {}

    # Shape: (10, 41, N)
    raw = np.array([[day[s] for s in symbols] for day in history_41], dtype=np.float64).transpose(2, 0, 1)
    o, h, low, c, vwap, vol, val_cr, trades, dq, dp = raw
    vwap = np.where(vwap > 0, vwap, c)
    trades = np.maximum(trades, 1.0)
    dq = np.maximum(dq, 0.0)
    dp = np.clip(dp, 0.0, 100.0)

    # Discontinuity & circuit checks over all 40 transitions (1..40)
    gaps = o[1:] / np.maximum(c[:-1], 1e-6) - 1.0
    ret1_40 = c[1:] / np.maximum(c[:-1], 1e-6) - 1.0
    med_val20_all = _rolling_median_prior20(val_cr)
    turnover_cr = med_val20_all[-1]

    pinned = ((c[-1] == h[-1]) | (c[-1] == low[-1])) & (np.abs(ret1_40[-1]) >= 0.048)
    keep = (
        (turnover_cr >= 4.0)
        & (np.abs(gaps).max(axis=0) < 0.21)
        & (c > 0).all(axis=0)
        & (o > 0).all(axis=0)
        & (low > 0).all(axis=0)
        & (h >= low).all(axis=0)
        & (vol > 0).all(axis=0)
        & (val_cr > 0).all(axis=0)
        & (~pinned)
        & np.isfinite(turnover_cr)
    )
    if not keep.any():
        return [], {}, {}

    # Restrict arrays to eligible stocks for clean cross-sectional stats
    o, h, low, c, vwap = o[:, keep], h[:, keep], low[:, keep], c[:, keep], vwap[:, keep]
    vol, val_cr, trades, dq, dp = vol[:, keep], val_cr[:, keep], trades[:, keep], dq[:, keep], dp[:, keep]
    med_val20 = med_val20_all[:, keep]
    turnover_cr = turnover_cr[keep]
    kept_syms = np.asarray(symbols)[keep].tolist()

    ret1 = np.vstack([np.zeros((1, len(kept_syms))), c[1:] / c[:-1] - 1.0])
    prev_c = np.vstack([c[:1], c[:-1]])
    tr_pct = (np.maximum(h, prev_c) - np.minimum(low, prev_c)) / prev_c

    bar_range = np.maximum(h - low, 1e-6)
    close_loc = (c[-1] - low[-1]) / bar_range[-1]
    vwap_dom = np.clip((c - vwap) / bar_range, -1.5, 1.5)
    ticket_lac = (val_cr * 100.0) / trades
    deliv_val_cr = val_cr * (dp / 100.0)

    dq_safe = np.where(dq > 0, dq, vol * 0.35)
    dvwap10 = (dq_safe[-10:] * vwap[-10:]).sum(axis=0) / np.maximum(dq_safe[-10:].sum(axis=0), 1e-6)
    dvwap20 = (dq_safe[-20:] * vwap[-20:]).sum(axis=0) / np.maximum(dq_safe[-20:].sum(axis=0), 1e-6)
    dvwap40 = (dq_safe[-40:] * vwap[-40:]).sum(axis=0) / np.maximum(dq_safe[-40:].sum(axis=0), 1e-6)

    dvwap20_dist = (c[-1] / dvwap20 - 1.0) * 100.0
    dvwap40_dist = (c[-1] / dvwap40 - 1.0) * 100.0
    dvwap_slope = (dvwap10 / dvwap40 - 1.0) * 100.0

    mkt_b20 = float((dvwap20_dist > 0).mean())
    mkt_b40 = float((dvwap40_dist > 0).mean())

    med_vol20 = _rolling_median_prior20(vol)
    med_tkt20 = _rolling_median_prior20(ticket_lac)
    med_dval20 = _rolling_median_prior20(deliv_val_cr)

    # Last 20 sessions (indices 21..40) for rolling 20d microstructure ratios
    tkt_norm20 = np.nan_to_num(np.clip(ticket_lac[-20:] / np.maximum(med_tkt20[-20:], 1e-4), 0.1, 10.0), nan=1.0)
    vwap_up20 = (c[-20:] > vwap[-20:]).astype(np.float64)
    vwap_dn20 = (c[-20:] < vwap[-20:]).astype(np.float64)
    up_tkt20 = (tkt_norm20 * vwap_up20).sum(axis=0) / np.maximum(vwap_up20.sum(axis=0), 1.0)
    dn_tkt20 = (tkt_norm20 * vwap_dn20).sum(axis=0) / np.maximum(vwap_dn20.sum(axis=0), 1.0)
    ticket_skew20 = up_tkt20 / np.maximum(dn_tkt20, 0.25)

    dval_norm20 = np.nan_to_num(np.clip(deliv_val_cr[-20:] / np.maximum(med_dval20[-20:], 1e-4), 0.05, 12.0), nan=1.0)
    signed_deliv20 = (deliv_val_cr[-20:] * np.sign(c[-20:] - vwap[-20:])).sum(axis=0) / np.maximum(deliv_val_cr[-20:].sum(axis=0), 1e-4)

    ret1_10 = ret1[-10:]
    dval_norm10 = dval_norm20[-10:]
    dn_day10 = (ret1_10 < -0.002).astype(np.float64)
    up_day10 = (ret1_10 > 0.002).astype(np.float64)
    dn_dval10 = (dval_norm10 * dn_day10).sum(axis=0) / np.maximum(dn_day10.sum(axis=0), 1.0)
    up_dval10 = (dval_norm10 * up_day10).sum(axis=0) / np.maximum(up_day10.sum(axis=0), 1.0)
    deliv_ratio_up_dn = up_dval10 / np.maximum(dn_dval10, 0.2)

    ret1_20 = ret1[-20:]
    up_rms = np.sqrt(np.mean(np.where(ret1_20 > 0, ret1_20 ** 2, 0.0), axis=0)) * 100.0
    dn_rms = np.sqrt(np.mean(np.where(ret1_20 < 0, ret1_20 ** 2, 0.0), axis=0)) * 100.0
    ret_asym = up_rms / (dn_rms + 0.15)

    vol_norm20 = np.nan_to_num(np.clip(vol[-20:] / np.maximum(med_vol20[-20:], 1.0), 0.2, 10.0), nan=1.0)
    impact20 = np.abs(ret1_20 * 100.0) / np.sqrt(vol_norm20)
    up_day20 = (ret1_20 > 0.002).astype(np.float64)
    dn_day20 = (ret1_20 < -0.002).astype(np.float64)
    up_elig = (impact20 * up_day20).sum(axis=0) / np.maximum(up_day20.sum(axis=0), 1.0)
    dn_elig = (impact20 * dn_day20).sum(axis=0) / np.maximum(dn_day20.sum(axis=0), 1.0)
    elasticity_asym = up_elig / np.maximum(dn_elig, 0.25)

    atr20 = tr_pct[-20:].mean(axis=0) * 100.0
    atr5 = tr_pct[-5:].mean(axis=0) * 100.0
    coil_ratio = atr5 / np.maximum(atr20, 0.1)

    ret1_pct = ret1[-1] * 100.0
    ret5 = (c[-1] / c[-6] - 1.0) * 100.0
    ret10 = (c[-1] / c[-11] - 1.0) * 100.0
    ret20 = (c[-1] / c[-21] - 1.0) * 100.0
    ret40 = (c[-1] / c[0] - 1.0) * 100.0
    dd40_pct = (c[-1] / np.max(h[-40:], axis=0) - 1.0) * 100.0

    mkt_ret5 = float(np.median(ret5))
    mkt_ret10 = float(np.median(ret10))
    mkt_ret20 = float(np.median(ret20))
    mkt_ret40 = float(np.median(ret40))
    mkt_b1 = float((ret1_pct > 0).mean())

    n_s = len(kept_syms)
    f = dict(
        turnover_cr=turnover_cr,
        vol_x=vol[-1] / np.maximum(med_vol20[-1], 1.0),
        ret1=ret1_pct,
        mkt_dvwap_breadth=np.full(n_s, mkt_b20),
        mkt_dvwap40_breadth=np.full(n_s, mkt_b40),
        mkt_ret5=np.full(n_s, mkt_ret5),
        mkt_ret10=np.full(n_s, mkt_ret10),
        mkt_breadth1=np.full(n_s, mkt_b1),
        atr20=atr20,
        coil_ratio=coil_ratio,
        dvwap20_dist=dvwap20_dist,
        dvwap40_dist=dvwap40_dist,
        dvwap_slope=dvwap_slope,
        ticket_x=tkt_norm20[-1],
        ticket_skew20=ticket_skew20,
        deliv_pct=dp[-1],
        deliv_val_x=dval_norm20[-1],
        signed_deliv20=signed_deliv20,
        deliv_ratio_up_dn=deliv_ratio_up_dn,
        vwap_dom1=vwap_dom[-1],
        close_loc=close_loc,
        ret_asym=ret_asym,
        elasticity_asym=elasticity_asym,
        ret5=ret5,
        ret20=ret20,
        rel20=ret20 - mkt_ret20,
        rel40=ret40 - mkt_ret40,
        dd40_pct=dd40_pct,
        returns_20=ret1_20.T,  # shape (N, 20) for pairwise correlation guard
    )
    meta = dict(mkt_dvwap_breadth=mkt_b20, mkt_dvwap40_breadth=mkt_b40,
                mkt_ret5=mkt_ret5, mkt_ret10=mkt_ret10, mkt_breadth1=mkt_b1)
    return kept_syms, f, meta


def _breadth_only_41(history_41, bad_symbols=()):
    """Fast Demat-Breadth scalar for the 5 preceding cross-sections."""
    _, _, meta = _cross_section_41(history_41, bad_symbols=bad_symbols)
    return meta.get("mkt_dvwap_breadth", np.nan)


def features(history, *, bad_symbols=()):
    """Compute the full 27-feature point-in-time tensor from 46 completed sessions."""
    if len(history) != WINDOW:
        raise ValueError(f"Alpha 20 requires {WINDOW} completed NSE sessions")
    prior_breadths = [
        _breadth_only_41(history[k:k + STOCK_WINDOW], bad_symbols=bad_symbols)
        for k in range(WINDOW - STOCK_WINDOW)
    ]
    syms, f, _ = _cross_section_41(history[-STOCK_WINDOW:], bad_symbols=bad_symbols)
    if not syms:
        return [], {}
    b_now = float(f["mkt_dvwap_breadth"][0])
    b_lag5 = prior_breadths[0] if np.isfinite(prior_breadths[0]) else b_now
    finite_b = [b for b in prior_breadths[1:] + [b_now] if np.isfinite(b)]
    b_min5 = float(min(finite_b)) if finite_b else b_now
    n_s = len(syms)
    f["mkt_breadth_chg5"] = np.full(n_s, b_now - b_lag5)
    f["mkt_breadth_min5"] = np.full(n_s, b_min5)
    return syms, f


@lru_cache(maxsize=1)
def model():
    data = json.loads(MODEL.read_text(encoding="utf-8"))
    if data.get("recipe") != RECIPE or data.get("classes") != ["stop", "target", "time"]:
        raise ValueError("Rebuild Alpha 20 model for this recipe")
    return data


def record():
    return model()["proof"]


def probabilities(inputs, fitted=None):
    """Score exported 3-class gradient-boosted trees in pure NumPy."""
    fitted = fitted or model()
    x = np.column_stack([
        np.nan_to_num(np.asarray(inputs[k], dtype=np.float32), nan=0.0, posinf=5.0, neginf=-5.0)
        for k in fitted["keys"]
    ])
    if len(x) == 0:
        return np.empty((0, 3), dtype=np.float64)
    n_rows = len(x)
    n_cls = len(fitted["classes"])
    logits = np.tile(np.asarray(fitted["intercept"], dtype=np.float64), (n_rows, 1))
    ids = np.arange(n_rows)
    for k, tree in enumerate(fitted["trees"]):
        arr = np.asarray(tree, dtype=np.float64)
        col = arr[:, 0].astype(int)
        thr = arr[:, 1]
        left = arr[:, 2].astype(int)
        right = arr[:, 3].astype(int)
        val = arr[:, 4]
        node = np.zeros(n_rows, dtype=int)
        for _ in range(fitted["depth"]):
            smaller = x[ids, col[node]] <= thr[node]
            node = np.where(smaller, left[node], right[node])
        logits[:, k % n_cls] += val[node]
    p = np.exp(logits - logits.max(axis=1, keepdims=True))
    return p / p.sum(axis=1, keepdims=True)


def expected_edge(probs):
    """Expected net % return from 3-class probabilities [stop, target, time]."""
    return 10.01 * probs[:, 1] - 8.20 * probs[:, 0] + 0.50 * probs[:, 2]


def recoil_regime(b20, b_min5, m5, m10, b1):
    """True when market-wide Demat Profit Breadth is washed out or turning upward from a trough."""
    return bool(
        (b20 <= 0.20)
        or (m5 <= -3.8)
        or (m10 <= -5.5)
        or ((b_min5 <= 0.22) and (b20 <= 0.35) and (b1 >= 0.52))
    )


def regime_phase(b20, b_min5, m5, m10, b1):
    if recoil_regime(b20, b_min5, m5, m10, b1):
        return "recoil"
    if b20 > 0.80 or m5 > 3.5:
        return "euphoric"
    if b20 >= 0.55 and m5 >= 0.0:
        return "thrust"
    return "dead_zone"


def select_uncorrelated(mask, order_score, returns_20, limit=LIMIT, max_corr=MAX_CORR):
    """Select up to `limit` qualifying indices in descending score order with pairwise corr < max_corr."""
    valid = np.flatnonzero(mask & np.isfinite(order_score))
    if not len(valid):
        return []
    ranked = valid[np.argsort(-order_score[valid], kind="stable")]
    selected, traces = [], []
    for i in ranked:
        r = returns_20[i]
        if not np.isfinite(r).all():
            continue
        tr = r - np.mean(r)
        norm = np.linalg.norm(tr)
        if norm > 1e-8:
            tr = tr / norm
        if any(float(np.dot(prev, tr)) >= max_corr for prev in traces):
            continue
        selected.append(int(i))
        traces.append(tr)
        if len(selected) >= limit:
            break
    return selected


def _format_row(i, symbols, last_bars, names, f, probs, edge, mode_tag):
    sym = symbols[i]
    bar = last_bars[sym]
    close = float(bar.close)
    return dict(
        symbol=sym,
        name=names.get(sym, sym),
        mode=mode_tag,
        close=round(close, 2),
        prior_high=round(float(bar.high), 2),
        indicative_target=round(close * (1.0 + TARGET_GROSS / 100.0), 2),
        indicative_close_stop=round(close * (1.0 - CLOSE_STOP / 100.0), 2),
        indicative_cat_stop=round(close * (1.0 - CAT_STOP / 100.0), 2),
        target_prob_pct=round(float(probs[i, 1]) * 100.0, 1),
        stop_prob_pct=round(float(probs[i, 0]) * 100.0, 1),
        time_prob_pct=round(float(probs[i, 2]) * 100.0, 1),
        expected_net_pct=round(float(edge[i]), 2),
        turnover_cr=round(float(f["turnover_cr"][i]), 1),
        atr_pct=round(float(f["atr20"][i]), 2),
        change_pct=round(float(f["ret1"][i]), 2),
        week_pct=round(float(f["ret5"][i]), 2),
        rel40_pct=round(float(f["rel40"][i]), 1),
        dvwap20_pct=round(float(f["dvwap20_dist"][i]), 2),
        dvwap40_pct=round(float(f["dvwap40_dist"][i]), 2),
        ticket_x=round(float(f["ticket_x"][i]), 2),
        ticket_skew=round(float(f["ticket_skew20"][i]), 2),
        deliv_pct=round(float(f["deliv_pct"][i]), 1),
        deliv_val_x=round(float(f["deliv_val_x"][i]), 2),
        ret_asym=round(float(f["ret_asym"][i]), 2),
        vwap_dom=round(float(f["vwap_dom1"][i]), 2),
    )


def rank(history, *, names=None, bad_symbols=(), fitted=None):
    """Rank today's cross-section from 46 completed NSE full-delivery sessions."""
    names = names or {}
    syms, f = features(history, bad_symbols=bad_symbols)
    if not syms:
        return dict(eligible=0, agile_eligible=0, rows=[], thrust_rows=[], watch_rows=[])

    fitted = fitted or model()
    probs = probabilities(f, fitted)
    edge = expected_edge(probs)

    agile = (
        (f["turnover_cr"] >= 5.0)
        & (f["turnover_cr"] <= 250.0)
        & (f["atr20"] >= 2.8)
        & (f["atr20"] <= 8.0)
    )
    b20 = float(f["mkt_dvwap_breadth"][0])
    b40 = float(f["mkt_dvwap40_breadth"][0])
    b_min5 = float(f["mkt_breadth_min5"][0])
    b_chg5 = float(f["mkt_breadth_chg5"][0])
    m5 = float(f["mkt_ret5"][0])
    m10 = float(f["mkt_ret10"][0])
    b1 = float(f["mkt_breadth1"][0])

    is_recoil = recoil_regime(b20, b_min5, m5, m10, b1)
    phase = regime_phase(b20, b_min5, m5, m10, b1)
    not_euphoric = (b20 <= 0.80) and (m5 <= 3.5)

    recoil_mask = (
        agile
        & is_recoil
        & (probs[:, 1] >= RECIPE["recoil_p_floor"])
        & (edge >= RECIPE["recoil_edge_floor"])
    )
    thrust_mask = (
        agile
        & not_euphoric
        & (probs[:, 1] >= RECIPE["thrust_p_floor"])
        & (edge >= RECIPE["thrust_edge_floor"])
    )
    combined_mask = recoil_mask | thrust_mask

    last_bars = history[-1]
    ret20_mat = f["returns_20"]

    recoil_ids = select_uncorrelated(recoil_mask, edge, ret20_mat, limit=LIMIT)
    combined_ids = select_uncorrelated(combined_mask, edge, ret20_mat, limit=LIMIT)

    # Resilient on-deck radar when standing aside: agile leaders with positive 40d Demat cushion & institutional skew
    watch_mask = agile & (f["dvwap40_dist"] > 0.0) & (f["ret_asym"] >= 1.10) & (f["ticket_skew20"] >= 1.0)
    watch_ids = select_uncorrelated(watch_mask & (~recoil_mask), edge, ret20_mat, limit=5)

    rows = [_format_row(i, syms, last_bars, names, f, probs, edge, "recoil") for i in recoil_ids]
    thrust_rows = [
        _format_row(i, syms, last_bars, names, f, probs, edge, "recoil" if recoil_mask[i] else "thrust")
        for i in combined_ids
    ]
    watch_rows = [_format_row(i, syms, last_bars, names, f, probs, edge, "watch") for i in watch_ids]

    agile_idx = np.flatnonzero(agile)
    best_p = int(float(probs[agile_idx, 1].max()) * 10000) / 100.0 if len(agile_idx) else 0.0
    best_stop_p = round(float(probs[agile_idx[np.argmax(edge[agile_idx])], 0]) * 100.0, 1) if len(agile_idx) else 0.0
    best_edge = round(float(edge[agile_idx].max()), 2) if len(agile_idx) else 0.0

    return dict(
        eligible=len(syms),
        agile_eligible=int(agile.sum()),
        phase=phase,
        recoil_active=is_recoil,
        demat_breadth_pct=round(b20 * 100.0, 1),
        demat_breadth40_pct=round(b40 * 100.0, 1),
        demat_breadth_min5_pct=round(b_min5 * 100.0, 1),
        demat_breadth_chg5_pp=round(b_chg5 * 100.0, 1),
        market_5d_pct=round(m5, 2),
        market_10d_pct=round(m10, 2),
        advancers_pct=round(b1 * 100.0, 1),
        best_target_prob_pct=best_p,
        best_leader_stop_prob_pct=best_stop_p,
        best_expected_net_pct=best_edge,
        rows=rows,
        thrust_rows=thrust_rows,
        watch_rows=watch_rows,
    )
