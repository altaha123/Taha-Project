"""Dated Beta snapshots. The browser never waits for an NSE download."""
import datetime as dt
import logging
import threading
import time

import beta
import market_calendar as market
import morning

log = logging.getLogger(__name__)
_lock = threading.Lock()
_running = False
_snapshot = None
_retry_at = 0


def reference_session(now):
    """At the close, retire the previous list even if the new file isn't out."""
    day = now.date()
    if now.time() >= dt.time(15, 30):
        day += morning.DAY
    while not market.trading_day(day):
        day += morning.DAY
    return day


def _worker(dates):
    global _running, _snapshot, _retry_at
    try:
        result = beta.rank(morning.load_history(dates))
        with _lock:
            _snapshot = dates, result
            _retry_at = 0
    except Exception:
        log.exception("Could not rank Beta for %s", dates[-1])
        with _lock:
            _retry_at = time.monotonic() + 90
    finally:
        with _lock:
            _running = False


def feed():
    global _running
    now = market.now()
    session = reference_session(now)
    dates = morning.sessions(session)
    info = dict(asof=str(dates[-1]), session=str(session),
                opened=session == now.date() and now.time() >= dt.time(9, 15),
                proof=beta.record())
    with _lock:
        if _snapshot and _snapshot[0] == dates:
            return dict(info, status="ready", **_snapshot[1])
        if time.monotonic() < _retry_at:
            return dict(info, status="unavailable", rows=[])
        if not _running:
            _running = True
            try:
                threading.Thread(target=_worker, args=(dates,), name="beta-ideas", daemon=True).start()
            except Exception:
                _running = False
                raise
    return dict(info, status="building", rows=[])
