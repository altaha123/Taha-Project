"""One-session Ideas watchlist. Only completed NSE cash-market files are inputs."""
import csv
import datetime as dt
import io
import json
import logging
import math
import os
import statistics
import threading
import time
from pathlib import Path
from typing import NamedTuple

import backup
import bhav_archive
import market_calendar as market

ROOT = Path(os.environ.get("DATA_DIR", "").strip() or Path(__file__).parent) / "morning_cache"
WINDOW = 20
DAY = dt.timedelta(days=1)
START = dt.time(8)
_lock = threading.Lock()
_history_lock = threading.Lock()
_running = False
_retry_at = 0
_snapshot = None
log = logging.getLogger(__name__)


class Bar(NamedTuple):
    isin: str
    name: str
    open: float
    high: float
    low: float
    close: float
    volume: float
    value: float


def read_day(day, body):
    """Reject wrong-date, partial or malformed files before caching them."""
    text = bhav_archive._text("cm", body)
    out = {}
    for r in csv.DictReader(io.StringIO(text or "")):
        if r["TradDt"] != day.isoformat():
            raise ValueError(f"Incorrect trading date for {day}")
        if r["SctySrs"].strip() != "EQ" or not r["ISIN"].startswith("INE"):
            continue
        symbol = r["TckrSymb"].strip()
        try:
            values = [float(r[k]) for k in ("OpnPric", "HghPric", "LwPric", "ClsPric",
                                            "TtlTradgVol", "TtlTrfVal")]
        except (TypeError, ValueError):
            continue
        o, h, low, c, _, _ = values
        if (symbol and all(math.isfinite(v) and v > 0 for v in values)
                and low <= min(o, c) <= max(o, c) <= h):
            out[symbol] = Bar(r["ISIN"], r["FinInstrmNm"].strip(), *values)
    if len(out) < 800:
        raise ValueError(f"Incomplete NSE equity file for {day}")
    return out


def rank(history):
    """Oldest first. The calendar and the caller supply only sessions before the open."""
    if len(history) != WINDOW + 1:
        raise ValueError("Need 21 completed sessions")
    rows = []
    for sym, last in history[-1].items():
        bars = [session.get(sym) for session in history]
        if not all(b and b.isin == last.isin for b in bars):
            continue
        previous = bars[-2]
        if (last.close < 20 or last.value < 5e7 or last.close <= previous.close
                or last.high == last.low
                or last.close - last.low < .65 * (last.high - last.low)
                or last.close < .97 * max(b.high for b in bars[1:])):
            continue
        usual = statistics.median(b.volume for b in bars[:-1])
        turnover = statistics.median(b.value for b in bars[:-1]) / 1e7
        if turnover < 2 or last.volume < 1.5 * usual:
            continue
        # The files are unadjusted. Do not count a discontinuity as momentum.
        if any(abs(b.close / a.close - 1) >= .30 for a, b in zip(bars, bars[1:])):
            continue
        # Open to high excludes overnight gaps. These are observed excursions,
        # not closing returns, trade fills or a forecast of the next session.
        hits4 = sum(b.high * 100 >= b.open * 104 for b in bars[1:])
        hits5 = sum(b.high * 100 >= b.open * 105 for b in bars[1:])
        if hits4 < 2:
            continue
        # Rank by the weaker of two days of volume relative to the same base.
        # A one-day spike cannot outrank sustained attention by size alone.
        rows.append(dict(symbol=sym, name=last.name, close=last.close,
                         high=last.high, low=last.low, day_pct=round(100 * (last.close / previous.close - 1), 2),
                         turnover_cr=round(turnover, 2), volume_x=round(last.volume / usual, 2),
                         sustained_x=round(min(last.volume, previous.volume) / usual, 2),
                         hits4=hits4, hits5=hits5))
    return sorted(rows, key=lambda r: (-r["sustained_x"], -r["hits4"], -r["hits5"], r["symbol"]))


def sessions(day):
    dates = []
    while len(dates) < WINDOW + 1:
        day -= DAY
        if market.trading_day(day):
            dates.append(day)
    return dates[::-1]


def _write(path, body):
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(body)
    tmp.replace(path)


def _load(day, client, http):
    path = ROOT / f"{day}.zip"
    if path.exists():
        try:
            return read_day(day, path.read_bytes())
        except (OSError, ValueError, KeyError):
            log.warning("Replacing unreadable morning data for %s", day)
    body = None
    if client:
        try:
            body = client.get(bhav_archive.key("cm", day))
        except Exception:
            log.warning("Could not read archived session %s, checking NSE", day)
    if not body:
        status, body, _ = bhav_archive.fetch(http, "cm", day)
        if status != "ok":
            raise ValueError(f"NSE file unavailable for {day}")
    result = read_day(day, body)
    _write(path, body)
    return result


def load_history(dates):
    """Morning and Beta share checked daily files, including the first cold load."""
    with _history_lock:
        ROOT.mkdir(parents=True, exist_ok=True)
        client = backup.R2() if backup.configured() else None
        http = bhav_archive._session()
        try:
            return [_load(d, client, http) for d in dates]
        finally:
            http.close()


def _build(day):
    ROOT.mkdir(parents=True, exist_ok=True)
    dates = sessions(day)
    path = ROOT / "latest.json"
    if path.exists():
        try:
            saved = json.loads(path.read_bytes())
            if (isinstance(saved, dict) and saved.get("session") == str(day)
                    and saved.get("asof") == str(dates[-1]) and saved.get("status") == "ready"
                    and isinstance(saved.get("rows"), list) and saved.get("generated_at")):
                return saved
        except (ValueError, KeyError, OSError):
            log.warning("Rebuilding unreadable morning snapshot")
    history = load_history(dates)
    rows = rank(history)
    result = dict(session=str(day), asof=str(dates[-1]), status="ready",
                  generated_at=market.now().isoformat(timespec="seconds"),
                  universe=len(history[-1]), rows=rows)
    _write(path, json.dumps(result, allow_nan=False).encode())
    for file in ROOT.glob("????-??-??.zip"):
        if file.stem < str(dates[0]):
            file.unlink(missing_ok=True)
    return result


def _worker(day):
    global _running, _retry_at, _snapshot
    try:
        result = _build(day)
        with _lock:
            _snapshot = result
            _retry_at = 0
    except Exception:
        log.exception("Could not build morning watchlist for %s", day)
        with _lock:
            _retry_at = time.monotonic() + 60
    finally:
        with _lock:
            _running = False


def feed():
    """One build shared by the scheduler and all readers. Never serve yesterday's picks."""
    global _running
    now = market.now()
    day = now.date()
    empty = dict(session=str(day), rows=[])
    if not market.trading_day(day):
        return dict(empty, status="closed", message=market.holiday(day) or "Weekend")
    if now.time() < START:
        return dict(empty, status="scheduled")
    with _lock:
        if _snapshot and _snapshot["session"] == str(day):
            return dict(_snapshot, ended=now.time() >= dt.time(15, 30))
        if time.monotonic() < _retry_at:
            return dict(empty, status="unavailable")
        if not _running:
            worker = threading.Thread(target=_worker, args=(day,), name="morning-ideas", daemon=True)
            worker.start()
            _running = True
    return dict(empty, status="building")
