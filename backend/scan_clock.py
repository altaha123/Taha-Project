"""The server's own after-close clock for the universe scan.

The scan was started only by a scheduled GitHub job, and GitHub runs that job hours late: the
16:50 IST run of 28 December 2026 began at 03:04 the next morning, and the lists stayed priced on
the 24th for two sessions. This thread asks after every close until the lists carry that session.
"""
import datetime as dt
import logging
import threading
import time

import market_calendar as market

log = logging.getLogger(__name__)
_lock = threading.Lock()
_thread = None
# 16:50: daily bars, delivery and bulk deals have settled by then.
FROM, UNTIL = dt.time(16, 50), dt.time(23, 30)
MAX_TRIES = 3                      # a day: a feed that is down must not mean scanning all night
GAP = dt.timedelta(minutes=75)     # longer than a scan takes, so a retry follows a failure
_tries = {"day": None, "count": 0, "last": None}


def tick(current, start, now=None):
    """Start the day's scan if it is owed. `current()` says whether the lists already carry the
    latest session; `start()` starts a scan. Returns start()'s answer, or None when nothing is due."""
    now = now or market.now()
    if not (FROM <= now.time() < UNTIL and market.trading_day(now.date())):
        return None
    if _tries["day"] != now.date():
        _tries.update(day=now.date(), count=0, last=None)
    if _tries["count"] >= MAX_TRIES or (_tries["last"] and now - _tries["last"] < GAP) or current():
        return None
    _tries.update(count=_tries["count"] + 1, last=now)
    return start()


def _loop(current, start):
    while True:
        time.sleep(60)
        try:
            out = tick(current, start)
            if out is not None:
                log.info("After-close scan: %s", out.get("reason") or "started")
        except Exception:
            log.exception("Scan clock")


def start(current, begin):
    """Once per process. Called again from /cron/tick, so a dead thread is replaced."""
    global _thread
    with _lock:
        if not (_thread and _thread.is_alive()):
            _thread = threading.Thread(target=_loop, args=(current, begin), daemon=True, name="scan-clock")
            _thread.start()
