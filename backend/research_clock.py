"""The server's own pre-open clock for the two forward records.

Both records only count if saved before 09:15 IST. The scheduled GitHub job meant to start them
at 08:00 runs up to six hours late, so mornings nobody opened the page were lost. This thread
asks from 06:30 on every trading day until each record is ready, one after the other.
"""
import datetime as dt
import logging
import threading
import time

import market_calendar as market

log = logging.getLogger(__name__)
_lock = threading.Lock()
_thread = None
FROM, UNTIL = dt.time(6, 30), dt.time(9, 15)


def tick(payload=None, now=None):
    """Start or check the day's builds. Returns what is still to come."""
    now = now or market.now()
    if not (FROM <= now.time() < UNTIL and market.trading_day(now.date())):
        return None
    import quantum
    import early_sources
    if now.time() >= dt.time(8, 40):
        early_sources.warm()
    import quant_desk_feed
    # In turn, not together: the instance is small and both read price history.
    for name, start in (('quantum', lambda: quantum.feed(payload, warm=True)), ('desk', lambda: quant_desk_feed.feed(warm=True))):
        try:
            if start()['status'] == 'building':
                return name
        except Exception:
            log.exception('%s could not start before the open', name)
    return 'done'


def _loop(payload):
    while True:
        time.sleep(60)
        try:
            tick(payload())
        except Exception:
            log.exception('Research clock')


def start(payload):
    """Once per process. Called again from /cron/tick, so a dead thread is replaced."""
    global _thread
    with _lock:
        if not (_thread and _thread.is_alive()):
            _thread = threading.Thread(target=_loop, args=(payload,), daemon=True, name='research-clock')
            _thread.start()
