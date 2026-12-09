"""
Altaha Screener — alerts_pruner.py
Weekly expectancy & negative-window diagnostics for intraday/swing alerts.

Reads DATA_DIR/signal_log.jsonl and DATA_DIR/signal_log_archive.jsonl (and pairs
cleanly with the R2 1-minute bar archive) to measure realized R-expectancy by
(engine, setup, hour_ist) so losing setup/time-of-day buckets can be pruned.
"""

import json
import os
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get("DATA_DIR", "").strip() or HERE


def _read_jsonl(path):
    rows = []
    if not path or not os.path.exists(path):
        return rows
    try:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    rows.append(json.loads(line))
                except Exception:
                    continue
    except Exception:
        pass
    return rows


def load_alerts(data_dir=None):
    base = data_dir or DATA_DIR
    return (_read_jsonl(os.path.join(base, "signal_log_archive.jsonl"))
            + _read_jsonl(os.path.join(base, "signal_log.jsonl")))


def _realized_r(a):
    """Realized R multiple for a closed alert, respecting T1 breakeven trail."""
    out = a.get("outcome") or a.get("live_outcome")
    if out is None:
        return None
    if a.get("live_r") is not None and a.get("outcome") is None:
        return float(a["live_r"])
    entry, stop = a.get("entry"), a.get("stop")
    closed = a.get("closed_at") or a.get("live_exit")
    if entry and stop and closed:
        risk = abs(float(entry) - float(stop))
        if risk > 0:
            sign = 1 if a.get("direction", "UP") == "UP" else -1
            if out == "STOP" and a.get("trailed_be") and a.get("t1_hit"):
                return 0.0
            return round(sign * (float(closed) - float(entry)) / risk, 3)
    if out == "TARGET":
        return float(a.get("rr") or 1.5)
    if out == "STOP":
        return 0.0 if (a.get("trailed_be") and a.get("t1_hit")) else -1.0
    return 0.0


def expectancy_report(rows=None, min_samples=8):
    """
    Group closed alerts by (engine, setup, hour_ist) and return win-rate,
    average R, and buckets flagged for pruning (expectancy < 0 with >= min_samples).
    """
    rows = load_alerts() if rows is None else rows
    buckets = defaultdict(list)
    for a in rows:
        r = _realized_r(a)
        if r is None:
            continue
        eng = str(a.get("engine") or "classic")
        setup = str(a.get("setup") or a.get("kind") or "unknown")
        hh = str(a.get("time") or "00:00")[:2]
        buckets[(eng, setup, hh)].append(r)

    summary, prune = [], []
    for (eng, setup, hh), rs in sorted(buckets.items()):
        n = len(rs)
        wins = sum(1 for x in rs if x > 0)
        avg_r = round(sum(rs) / n, 3)
        rec = {
            "engine": eng, "setup": setup, "hour_ist": hh,
            "count": n, "win_rate_pct": round(wins / n * 100.0, 1),
            "avg_r": avg_r, "total_r": round(sum(rs), 2),
        }
        summary.append(rec)
        if n >= min_samples and avg_r < 0:
            prune.append(rec)

    prune.sort(key=lambda x: x["avg_r"])
    return {"total_closed": sum(len(v) for v in buckets.values()),
            "buckets": summary, "prune_candidates": prune}
