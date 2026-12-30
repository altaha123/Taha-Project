"""Dated Alpha 20 (Demat Elasticity & Recoil) snapshots.

Loads 46 verified NSE full-delivery sessions (sec_bhavdata_full) into compact
local .npz slices (~2 MB total disk) from R2 or NSE archives on a background
worker so HTTP requests never block on exchange downloads.
"""
import concurrent.futures
import csv
import datetime as dt
import io
import json
import logging
import math
import os
import threading
import time
from pathlib import Path

import numpy as np

import alpha20
import backup
import bhav_archive
import beta_feed
import market_calendar as market
from setup_signals import number

log = logging.getLogger(__name__)
ROOT = Path(os.environ.get("DATA_DIR", "").strip() or Path(__file__).parent) / "alpha20_cache"
ABSENT_PATH = ROOT / "absent.json"
DAY = dt.timedelta(days=1)

_lock = threading.Lock()
_io_lock = threading.Lock()
_running = False
_snapshot = None  # (asof_str, session_str, result_dict)
_retry_at = 0.0


def reference_session(now):
    """At 15:30 IST close, advance to the next trading session."""
    return beta_feed.reference_session(now)


def expected_asof(session):
    """Most recent scheduled trading day strictly before `session`."""
    d = session - DAY
    while not market.trading_day(d):
        d -= DAY
    return d


def _load_local_absent():
    if ABSENT_PATH.exists():
        try:
            return set(json.loads(ABSENT_PATH.read_text(encoding="utf-8")))
        except Exception:
            return set()
    return set()


def _save_local_absent(absent_set):
    try:
        ROOT.mkdir(parents=True, exist_ok=True)
        tmp = ABSENT_PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(sorted(absent_set)), encoding="utf-8")
        tmp.replace(ABSENT_PATH)
    except Exception:
        pass


def parse_full_body(day, body):
    """Parse NSE sec_bhavdata_full bytes for `day`.
    Returns dict[symbol, FullBar], or None if `body` is a holiday duplicate (wrong DATE1).
    """
    text = bhav_archive._text("full", body)
    if not text:
        raise ValueError(f"Unreadable full bhavcopy for {day}")
    reader = csv.reader(io.StringIO(text))
    try:
        header = [h.strip() for h in next(reader)]
    except StopIteration:
        raise ValueError(f"Empty full bhavcopy for {day}")

    required = ("SYMBOL", "SERIES", "OPEN_PRICE", "HIGH_PRICE", "LOW_PRICE",
                "CLOSE_PRICE", "AVG_PRICE", "TTL_TRD_QNTY", "TURNOVER_LACS",
                "NO_OF_TRADES", "DELIV_QTY", "DELIV_PER")
    if any(col not in header for col in required):
        raise ValueError(f"Unexpected columns in full bhavcopy for {day}")

    idx_sym = header.index("SYMBOL")
    idx_ser = header.index("SERIES")
    idx_dt = header.index("DATE1") if "DATE1" in header else -1
    idx_o = header.index("OPEN_PRICE")
    idx_h = header.index("HIGH_PRICE")
    idx_l = header.index("LOW_PRICE")
    idx_c = header.index("CLOSE_PRICE")
    idx_vwap = header.index("AVG_PRICE")
    idx_vol = header.index("TTL_TRD_QNTY")
    idx_turn = header.index("TURNOVER_LACS")
    idx_trd = header.index("NO_OF_TRADES")
    idx_dq = header.index("DELIV_QTY")
    idx_dp = header.index("DELIV_PER")

    want_dt = day.strftime("%d-%b-%Y").upper()
    checked_dt = False
    out = {}
    for r in reader:
        if len(r) < len(header) or r[idx_ser].strip() != "EQ":
            continue
        if idx_dt >= 0 and not checked_dt:
            if r[idx_dt].strip().upper() != want_dt:
                return None  # Holiday repeat of previous day's file
            checked_dt = True
        sym = r[idx_sym].strip()
        if not sym or sym.endswith(alpha20.ETF_SUFFIXES):
            continue
        try:
            o = float(r[idx_o])
            h = float(r[idx_h])
            low = float(r[idx_l])
            c = float(r[idx_c])
            vwap = float(r[idx_vwap])
            vol = float(r[idx_vol])
            val_cr = float(r[idx_turn]) / 100.0
            trd = max(float(r[idx_trd]), 1.0)
        except ValueError:
            continue
        if (not all(math.isfinite(x) for x in (o, h, low, c, vwap, vol, val_cr, trd))
                or c <= 0 or o <= 0 or low <= 0 or h < low or vol <= 0 or val_cr <= 0):
            continue
        try:
            dq = max(float(r[idx_dq]), 0.0)
            dp = min(100.0, max(0.0, float(r[idx_dp])))
        except ValueError:
            dq, dp = 0.0, 0.0
        out[sym] = alpha20.FullBar(o, h, low, c, vwap if vwap > 0 else c, vol, val_cr, trd, dq, dp)

    if len(out) < 600:
        raise ValueError(f"Incomplete NSE full delivery file for {day} ({len(out)} rows)")
    return out


def _save_npz(day, bars):
    ROOT.mkdir(parents=True, exist_ok=True)
    syms = np.array(sorted(bars), dtype="U20")
    vals = np.array([bars[s] for s in syms], dtype=np.float32)
    tmp = ROOT / f"{day.isoformat()}.tmp.npz"
    target = ROOT / f"{day.isoformat()}.npz"
    np.savez_compressed(tmp, syms=syms, vals=vals)
    tmp.replace(target)


def _read_npz(path):
    with np.load(path, allow_pickle=False) as z:
        syms = z["syms"].tolist()
        vals = z["vals"]
    return {s: alpha20.FullBar(*map(float, row)) for s, row in zip(syms, vals)}


def _fetch_one_day(day, client):
    """Return ('ok', bars) | ('absent', None) | ('blocked', None)."""
    npz_path = ROOT / f"{day.isoformat()}.npz"
    if npz_path.exists():
        try:
            bars = _read_npz(npz_path)
            if len(bars) >= 600:
                return "ok", bars
        except Exception:
            log.warning("Rebuilding unreadable Alpha 20 cache for %s", day)

    body = None
    if client:
        try:
            body = client.get(bhav_archive.key("full", day))
        except Exception:
            body = None
    if body:
        bars = parse_full_body(day, body)
        if bars is None:
            return "absent", None
        _save_npz(day, bars)
        return "ok", bars

    with bhav_archive._session() as http:
        st, body, _ = bhav_archive.fetch(http, "full", day)
    if st == "absent":
        return "absent", None
    if st != "ok" or not body:
        return "blocked", None
    bars = parse_full_body(day, body)
    if bars is None:
        return "absent", None
    _save_npz(day, bars)
    return "ok", bars


def _cm_isin_and_names(day, client):
    """Read corporate INE vs ETF non-INE symbols and display names from CM bhavcopy."""
    names, bad = {}, set()
    body = None
    morning_zip = Path(os.environ.get("DATA_DIR", "").strip() or Path(__file__).parent) / "morning_cache" / f"{day}.zip"
    if morning_zip.exists():
        try:
            body = morning_zip.read_bytes()
        except OSError:
            body = None
    if not body and client:
        try:
            body = client.get(bhav_archive.key("cm", day))
        except Exception:
            body = None
    if not body:
        try:
            with bhav_archive._session() as http:
                st, b, _ = bhav_archive.fetch(http, "cm", day)
                if st == "ok":
                    body = b
        except Exception:
            body = None
    if not body:
        return names, bad
    text = bhav_archive._text("cm", body) or ""
    for r in csv.DictReader(io.StringIO(text)):
        ser = (r.get("SctySrs") or r.get("SERIES") or "").strip()
        if ser != "EQ":
            continue
        sym = (r.get("TckrSymb") or r.get("SYMBOL") or "").strip()
        isin = (r.get("ISIN") or "").strip()
        nm = (r.get("FinInstrmNm") or sym).strip()
        if not sym or not isin:
            continue
        if isin.startswith("INE"):
            if nm:
                names[sym] = nm
        else:
            bad.add(sym)
    return names, bad


def load_window(session):
    """Load 46 verified completed NSE sessions strictly before `session`.
    Requires `expected_asof(session)` to be available so yesterday's stale list is never served.
    """
    with _io_lock:
        ROOT.mkdir(parents=True, exist_ok=True)
        client = backup.R2() if backup.configured() else None
        absent = _load_local_absent()
        asof = expected_asof(session)

        # First verify the mandatory latest completed session is published
        st_latest, bars_latest = _fetch_one_day(asof, client)
        if st_latest != "ok" or not bars_latest:
            raise ValueError(f"Latest NSE full delivery file not yet available for {asof}")

        collected = {asof: bars_latest}
        cursor = asof - DAY
        absent_changed = False

        while len(collected) < alpha20.WINDOW:
            batch = []
            while len(batch) < (alpha20.WINDOW - len(collected) + 4):
                if cursor.weekday() < 5 and not market.holiday(cursor) and cursor.isoformat() not in absent:
                    batch.append(cursor)
                cursor -= DAY
                if (asof - cursor).days > 140:
                    raise ValueError("Could not assemble 46 NSE delivery sessions within 140 calendar days")

            with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
                futures = {d: pool.submit(_fetch_one_day, d, client) for d in batch}
                for d in batch:
                    st, bars = futures[d].result()
                    if st == "ok" and bars:
                        collected[d] = bars
                    elif st == "absent" and (asof - d).days >= 2:
                        absent.add(d.isoformat())
                        absent_changed = True
                    elif st == "blocked":
                        raise ValueError(f"NSE archive temporarily blocked while fetching {d}")

        if absent_changed:
            _save_local_absent(absent)

        ordered_dates = sorted(collected)[-alpha20.WINDOW:]
        # Prune old cached .npz files older than our 46-session window
        cutoff = ordered_dates[0].isoformat()
        for old_file in ROOT.glob("????-??-??.npz"):
            if old_file.stem < cutoff:
                old_file.unlink(missing_ok=True)

        names, bad = _cm_isin_and_names(ordered_dates[-1], client)
        history = [collected[d] for d in ordered_dates]
        return ordered_dates, history, names, bad


def _worker(session):
    global _running, _snapshot, _retry_at
    try:
        dates, history, names, bad = load_window(session)
        ranked = alpha20.rank(history, names=names, bad_symbols=bad)
        with _lock:
            _snapshot = (str(dates[-1]), str(session), ranked)
            _retry_at = 0.0
    except Exception:
        log.exception("Could not build Alpha 20 snapshot for session %s", session)
        with _lock:
            _retry_at = time.monotonic() + 90.0
    finally:
        with _lock:
            _running = False


def intraday_levels(frame, row, now):
    """Live session opening price and exact Alpha 20 levels from completed 5-min IST bars."""
    if frame is None or frame.empty or not hasattr(frame.index, "tz"):
        return None
    if frame.index.tz:
        frame = frame.tz_convert(market.IST).tz_localize(None)
    import pandas as pd
    start = pd.Timestamp(now.replace(hour=9, minute=15, second=0, microsecond=0, tzinfo=None))
    end = now.replace(minute=now.minute // 5 * 5, second=0, microsecond=0, tzinfo=None)
    slot = pd.Timestamp(end - dt.timedelta(minutes=5))
    if (slot < start or end.time() > dt.time(15, 30) or not frame.index.is_unique
            or start not in frame.index or slot not in frame.index):
        return None
    opening = number(frame.at[start, "Open"])
    close = number(frame.at[slot, "Close"])
    if not opening or opening <= 0 or not close or close <= 0 or abs(opening / row["close"] - 1.0) >= 0.21:
        return None
    return dict(
        symbol=row["symbol"],
        opening=round(opening, 2),
        target_gross=round(opening * (1.0 + alpha20.TARGET_GROSS / 100.0), 2),
        close_stop=round(opening * (1.0 - alpha20.CLOSE_STOP / 100.0), 2),
        cat_stop=round(opening * (1.0 - alpha20.CAT_STOP / 100.0), 2),
        at=end.strftime("%H:%M"),
        close=round(close, 2),
        move_from_open_pct=round((close / opening - 1.0) * 100.0, 2),
    )


_check_lock = threading.Lock()
_checks = {}


def confirmation(all_rows, symbol, now, source):
    row = next((r for r in all_rows if r["symbol"] == symbol), None)
    if row is None or source is None or now.time() < dt.time(9, 20):
        return None
    slot = now.replace(minute=now.minute // 5 * 5, second=0, microsecond=0)
    with _check_lock:
        if slot not in _checks:
            _checks.clear()
            _checks[slot] = {}
        cache = _checks[slot]
        if symbol in cache:
            return cache[symbol]
        cache[symbol] = None
    try:
        frame = source.intraday_ohlcv(symbol, interval="5", days=15)
        check = intraday_levels(frame, row, now)
    except Exception:
        log.exception("Could not check Alpha 20 intraday bar for %s", symbol)
        return None
    with _check_lock:
        cache[symbol] = check
    return check


def feed(payload=None, confirm="", source=None):
    global _running
    now = market.now()
    session = reference_session(now)
    asof = expected_asof(session)
    info = dict(
        asof=str(asof),
        session=str(session),
        opened=session == now.date() and now.time() >= dt.time(9, 15),
        recipe=alpha20.RECIPE,
        proof=alpha20.record(),
    )
    result = None
    with _lock:
        if _snapshot and _snapshot[0] == str(asof) and _snapshot[1] == str(session):
            result = dict(info, status="ready", **_snapshot[2])
        elif time.monotonic() < _retry_at:
            return dict(info, status="unavailable", rows=[], thrust_rows=[], watch_rows=[])
        elif not _running:
            _running = True
            try:
                threading.Thread(target=_worker, args=(session,), name="alpha20-ideas", daemon=True).start()
            except Exception:
                _running = False
                raise
    if result is None:
        return dict(info, status="building", rows=[], thrust_rows=[], watch_rows=[])

    if confirm:
        pool = (result.get("rows") or []) + (result.get("thrust_rows") or []) + (result.get("watch_rows") or [])
        check = confirmation(pool, confirm.strip().upper(), now, source) if info["opened"] else None
        return dict(session=info["session"], confirmation=check)

    if payload is not None:
        try:
            import early_sources
            data, _ = early_sources.read(now)
            for key in ("rows", "thrust_rows", "watch_rows"):
                if result.get(key):
                    result[key] = beta_feed.evidence(result[key], info["asof"], payload, data, now)
        except Exception:
            log.exception("Alpha 20 context enrichment unavailable")
    return result
