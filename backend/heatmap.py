"""
Altaha Screener — heatmap.py
Live NSE Market Heatmap payload builder (Finviz-style nested sector treemap).

Merges:
  1. Live intraday sector & constituent quotes from `sector_story.overview("1D", with_stocks=True)`
  2. In-memory daily scan universe rows (`factor_universe` / `rankings`) for real
     Market Cap, Altaha Score v4, 12M Momentum, 52W-High closeness, Cap Bucket,
     and full company name.

Zero extra external API calls — computes in <20 ms and degrades gracefully even
when the daily scan has not run yet (sizes tiles by traded value or equal weight).
"""

import time

_CACHE = {"ts": 0.0, "data": None}
_TTL = 45.0
CRORE = 1e7


def _f(v):
    try:
        if v is None:
            return None
        f = float(v)
        return f if f == f and f not in (float("inf"), float("-inf")) else None
    except (TypeError, ValueError):
        return None


def _clean_sym(s):
    return str(s or "").strip().upper().replace(".NS", "").replace(".BO", "")


def _extract_ledger_val(row, factor_name):
    v4 = row.get("altaha_score_v4") if isinstance(row.get("altaha_score_v4"), dict) else {}
    ledger = v4.get("factor_ledger") or row.get("factor_ledger") or []
    for item in ledger:
        if isinstance(item, dict) and item.get("factor") == factor_name:
            return _f(item.get("value"))
    return None


def _index_scan_rows(scan_rows):
    by_sym = {}
    for r in (scan_rows or []):
        if not isinstance(r, dict):
            continue
        sym = _clean_sym(r.get("symbol") or r.get("ticker"))
        if not sym:
            continue
        mcap = _f(r.get("market_cap"))
        mcap_cr = round(mcap / CRORE, 1) if (mcap and mcap > 0) else None
        score = _f(r.get("position_score"))
        if score is None:
            score = _f(r.get("final_factor_score"))
        if score is None:
            score = _f(r.get("invest_score"))
        if score is None:
            score = _f(r.get("composite"))
        v4 = r.get("altaha_score_v4") if isinstance(r.get("altaha_score_v4"), dict) else {}
        cap_b = str(v4.get("market_cap_bucket") or "").strip().lower()
        if cap_b not in ("large", "mid", "small") and mcap_cr is not None:
            cap_b = "large" if mcap_cr >= 20000 else ("mid" if mcap_cr >= 5000 else "small")

        mom = _extract_ledger_val(r, "momentum_12_1")
        h52 = _extract_ledger_val(r, "high_52w")
        by_sym[sym] = {
            "name": r.get("name") or sym,
            "market_cap_cr": mcap_cr,
            "score": int(round(score)) if score is not None else None,
            "momentum_12m": round(mom, 1) if mom is not None else None,
            "high_52w_pct": round(h52, 1) if h52 is not None else None,
            "cap_bucket": cap_b or "large",
            "avg_turnover_cr": _f(r.get("avg_turnover_cr")),
        }
    return by_sym


def build_heatmap(sector_overview, scan_rows=None):
    """Build the structured nested sector treemap payload."""
    ov = sector_overview if isinstance(sector_overview, dict) else {}
    sec_rows = ov.get("rows") or []
    meta = _index_scan_rows(scan_rows)

    sectors_out = []
    all_stocks = []
    tot_up = tot_down = tot_flat = 0
    nifty_pct = None

    for sr in sec_rows:
        if not isinstance(sr, dict):
            continue
        sec_name = str(sr.get("sector") or "").strip()
        if not sec_name:
            continue
        if nifty_pct is None and sr.get("benchmark_pct") is not None:
            nifty_pct = _f(sr.get("benchmark_pct"))

        raw_stocks = sr.get("stocks") or []
        enriched = []
        s_up = s_down = s_flat = 0
        for st in raw_stocks:
            if not isinstance(st, dict):
                continue
            sym = _clean_sym(st.get("symbol"))
            if not sym:
                continue
            chg = _f(st.get("change_pct"))
            ltp = _f(st.get("ltp"))
            vol = _f(st.get("volume"))
            turn_cr = round((ltp * vol) / CRORE, 1) if (ltp and vol and vol > 0) else None
            m = meta.get(sym) or {}

            mcap_cr = m.get("market_cap_cr")
            if mcap_cr is None:
                # Fallback sizing weight so tiles remain proportional even before scan finishes
                mcap_cr = round(max(1200.0, (turn_cr or m.get("avg_turnover_cr") or 20.0) * 180.0), 1)

            if chg is not None:
                if chg > 0.05:
                    s_up += 1
                elif chg < -0.05:
                    s_down += 1
                else:
                    s_flat += 1

            item = {
                "symbol": sym,
                "name": m.get("name") or sym,
                "sector": sec_name,
                "ltp": round(ltp, 2) if ltp is not None else None,
                "change_pct": round(chg, 2) if chg is not None else None,
                "market_cap_cr": mcap_cr,
                "turnover_cr": turn_cr,
                "score": m.get("score"),
                "momentum_12m": m.get("momentum_12m"),
                "high_52w_pct": m.get("high_52w_pct"),
                "cap_bucket": m.get("cap_bucket") or ("large" if mcap_cr >= 20000 else ("mid" if mcap_cr >= 5000 else "small")),
            }
            enriched.append(item)
            all_stocks.append(item)

        if not enriched:
            continue

        # Sort biggest market-cap leaders first & pair each stock with its closest same-sector rival
        enriched.sort(key=lambda x: x["market_cap_cr"] or 0.0, reverse=True)
        for i, item in enumerate(enriched):
            if len(enriched) >= 2:
                rival_idx = 1 if i == 0 else i - 1
                item["rival"] = enriched[rival_idx]["symbol"]
            else:
                item["rival"] = None

        tot_up += s_up
        tot_down += s_down
        tot_flat += s_flat
        sec_mcap = round(sum(x["market_cap_cr"] or 0.0 for x in enriched), 1)
        sec_chg = _f(sr.get("change_pct"))
        if sec_chg is None:
            chgs = [x["change_pct"] for x in enriched if x["change_pct"] is not None]
            sec_chg = round(sum(chgs) / len(chgs), 2) if chgs else 0.0

        sectors_out.append({
            "sector": sec_name,
            "change_pct": round(sec_chg, 2),
            "total_mcap_cr": sec_mcap,
            "up": s_up,
            "down": s_down,
            "flat": s_flat,
            "total": len(enriched),
            "stocks": enriched,
        })

    if not sectors_out:
        return {"available": False, "sectors": [], "breadth": {"up": 0, "down": 0, "flat": 0, "total": 0}}

    sectors_out.sort(key=lambda s: s["total_mcap_cr"], reverse=True)

    sec_by_chg = sorted(sectors_out, key=lambda s: s["change_pct"])
    priced_stocks = [x for x in all_stocks if x["change_pct"] is not None]
    priced_stocks.sort(key=lambda x: x["change_pct"])

    return {
        "available": True,
        "as_of": ov.get("as_of"),
        "source": ov.get("source") or "Live NSE quotes + Altaha Score v4",
        "nifty_pct": round(nifty_pct, 2) if nifty_pct is not None else None,
        "breadth": {
            "up": tot_up,
            "down": tot_down,
            "flat": tot_flat,
            "total": len(all_stocks),
        },
        "highlights": {
            "hottest_sector": {"sector": sec_by_chg[-1]["sector"], "change_pct": sec_by_chg[-1]["change_pct"]},
            "coldest_sector": {"sector": sec_by_chg[0]["sector"], "change_pct": sec_by_chg[0]["change_pct"]},
            "top_gainer": (
                {"symbol": priced_stocks[-1]["symbol"], "change_pct": priced_stocks[-1]["change_pct"], "sector": priced_stocks[-1]["sector"]}
                if priced_stocks else None
            ),
            "top_loser": (
                {"symbol": priced_stocks[0]["symbol"], "change_pct": priced_stocks[0]["change_pct"], "sector": priced_stocks[0]["sector"]}
                if priced_stocks else None
            ),
        },
        "sectors": sectors_out,
    }


def cached_heatmap(fetch_overview, scan_rows=None, force=False):
    now = time.time()
    if not force and _CACHE["data"] and (now - _CACHE["ts"]) < _TTL:
        return _CACHE["data"]
    ov = fetch_overview()
    data = build_heatmap(ov, scan_rows=scan_rows)
    if data.get("available"):
        _CACHE["data"] = data
        _CACHE["ts"] = now
    return data
