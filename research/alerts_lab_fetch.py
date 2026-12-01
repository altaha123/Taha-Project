"""
The bars the alerts lab replays (research/alerts_lab.py).

    python research/alerts_lab_fetch.py

Public chart data, cached as it comes under research/.cache/alerts-lab/ (not
checked in). Three passes:

  daily   two years of daily bars for every company in the NSE industry list
          and the index proxy, to build each morning's levels the way
          breakouts.read_daily() does after the close;
  1m      the last 30 days of 1-minute bars (all the source keeps) for every
          stock that was in the alert universe on any of those days;
  5m      60 days of 5-minute bars for the same stocks, for the volume
          profiles the Select lane uses.

Nothing here is used by the app. A file already on disk is not fetched again.
"""

import csv
import gzip
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import requests

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.environ.get("ALERTS_LAB_CACHE", "").strip() or os.path.join(HERE, ".cache", "alerts-lab")
SECTORS_CSV = os.path.join(HERE, "..", "backend", "nse_industries.csv")
INDEX = "NIFTYBEES"
URL = "https://query1.finance.yahoo.com/v8/finance/chart/{sym}.NS"
UA = {"User-Agent": "Mozilla/5.0"}
DAY = 86400

_local = threading.local()


def session():
    if not hasattr(_local, "s"):
        _local.s = requests.Session()
        _local.s.headers.update(UA)
    return _local.s


def symbols():
    with open(SECTORS_CSV, encoding="utf-8") as fh:
        return sorted({(r.get("Symbol") or "").strip().upper() for r in csv.DictReader(fh)} - {""})


def path(kind, sym, tag=""):
    d = os.path.join(CACHE, kind)
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, f"{sym}{tag}.json.gz")


def get(sym, params, out):
    if os.path.exists(out):
        return "cached"
    for attempt in range(5):
        try:
            r = session().get(URL.format(sym=sym.replace("&", "%26")), params=params, timeout=30)
        except requests.RequestException:
            time.sleep(1.5 * (attempt + 1))
            continue
        if r.status_code == 200:
            with gzip.open(out + ".tmp", "wt") as fh:
                fh.write(r.text)
            os.replace(out + ".tmp", out)
            return "ok"
        if r.status_code in (404, 400, 422):
            with gzip.open(out, "wt") as fh:
                fh.write(json.dumps({"chart": {"result": None, "status": r.status_code}}))
            return f"none({r.status_code})"
        time.sleep(2.0 * (attempt + 1))
    return "failed"


def run(jobs, workers=6):
    tally = {}
    with ThreadPoolExecutor(workers) as pool:
        for n, res in enumerate(pool.map(lambda j: get(*j), jobs), 1):
            tally[res] = tally.get(res, 0) + 1
            if n % 200 == 0:
                print(f"  {n}/{len(jobs)} {tally}", flush=True)
    print("  done", tally, flush=True)
    return tally


def load(file):
    """{t, open, high, low, close, volume} lists from one cached reply, or None."""
    try:
        with gzip.open(file, "rt") as fh:
            res = (json.load(fh).get("chart") or {}).get("result")
        r = res[0]
        q = r["indicators"]["quote"][0]
        return {"t": r["timestamp"], "open": q["open"], "high": q["high"], "low": q["low"],
                "close": q["close"], "volume": q["volume"]}
    except Exception:
        return None


def liquid(top=460, days=24):
    """Stocks among the `top` by 60-day turnover on any of the last `days`
    sessions: a superset of every morning's alert universe in the window."""
    import numpy as np
    rows = {}
    for sym in symbols():
        d = load(path("daily", sym))
        if not d or len(d["t"]) < 80:
            continue
        c = np.array([x if x is not None else np.nan for x in d["close"]], dtype=float)
        v = np.array([x if x is not None else 0 for x in d["volume"]], dtype=float)
        to = c * v / 1e7
        rows[sym] = [float(np.nanmean(to[max(0, len(to) - k - 60):len(to) - k])) for k in range(days)]
    keep = set()
    for k in range(days):
        ranked = sorted(rows, key=lambda s: -rows[s][k])[:top]
        keep.update(ranked)
    return sorted(keep)


def main():
    syms = symbols()
    print(f"daily bars: {len(syms)} symbols", flush=True)
    run([(s, {"interval": "1d", "range": "2y"}, path("daily", s)) for s in syms + [INDEX]])

    pool = liquid()
    print(f"intraday: {len(pool)} symbols", flush=True)
    now = int(time.time())
    stamp = time.strftime("%Y%m%d", time.gmtime(now))
    jobs = []
    for s in pool + [INDEX]:
        # 1-minute bars: 30 days back, at most 8 days a request.
        for k in range(4):
            p2 = now - k * 7 * DAY
            p1 = max(p2 - 7 * DAY, now - 29 * DAY)
            if p1 >= p2:
                continue
            jobs.append((s, {"interval": "1m", "period1": p1, "period2": p2},
                         path("m1", s, f"_{stamp}_{k}")))
        jobs.append((s, {"interval": "5m", "range": "60d"}, path("m5", s, f"_{stamp}")))
    run(jobs)


if __name__ == "__main__":
    sys.exit(main())
