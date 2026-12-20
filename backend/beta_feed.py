"""Dated Beta snapshots. The browser never waits for an NSE download."""
import datetime as dt
import logging
import threading
import time

import beta
import market_calendar as market
import morning
from setup_signals import number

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


def evidence(rows, asof, payload, data, now):
    """Attach public, date-checked context after ranking. Never mutate the snapshot."""
    import early_sources

    reports = early_sources.events(data, now)
    delivery = data.get("delivery") or {}
    readings = delivery.get("values", {}) if delivery.get("as_of") == asof else {}
    result = []
    for row in rows:
        sym = row["symbol"]
        scan = (payload.get("tape_ideas") or {}).get(sym) or {}
        if scan.get("asof") != asof:
            scan = {}
        figures = scan.get("financials") or {}
        level = (payload.get("early_levels") or {}).get(sym) or {}
        if level.get("asof") != asof:
            level = {}
        reading = readings.get(sym) or level.get("delivery") or {}
        if reading.get("asof") != asof:
            reading = {}
        due = ((data.get("calendar") or {}).get(sym) or {}).get("date")
        if not due or not str(now.date()) <= due <= str(now.date()+dt.timedelta(days=7)):
            due = None
        result.append(dict(row, context=dict(
            sector=scan.get("sector") or level.get("sector"),
            sector_shift=number(scan.get("sector_shift")),
            delivery_pct=number(reading.get("pct")), delivery_x=number(reading.get("value_x")),
            revenue_yoy=number(figures.get("revenue_yoy_pct")),
            profit_yoy=number(figures.get("pat_yoy_pct")), results_due=due,
            events=[{k: item[k] for k in ("kind", "at", "text")} for item in reports.get(sym, [])])))
    return result


def intraday(frame, row, now, dates):
    """Optional session check using only completed five-minute IST bars."""
    import early_ideas

    if frame is None or frame.empty or not hasattr(frame.index, "tz"):
        return None
    if frame.index.tz:
        frame = frame.tz_convert(market.IST).tz_localize(None)
    start = now.replace(hour=9, minute=15, second=0, microsecond=0, tzinfo=None)
    end = now.replace(minute=now.minute//5*5, second=0, microsecond=0, tzinfo=None)
    slot = end-dt.timedelta(minutes=5)
    if (slot < start or end.time() > dt.time(15, 30) or not frame.index.is_unique
            or start not in frame.index or slot not in frame.index):
        return None
    opening = number(frame.at[start, "Open"])
    close = number(frame.at[slot, "Close"])
    if not opening or opening <= 0 or not close or close <= 0 or abs(opening/row["close"]-1) >= .21:
        return None
    check = early_ideas.candle(frame, now, row["prior_high"], start.replace(tzinfo=market.IST), dates[-20:])
    return dict(symbol=row["symbol"], opening=opening, target=round(opening*1.10, 2),
                at=end.strftime("%H:%M"), close=close, above_high=close > row["prior_high"],
                volume_x=check["bar_volume_x"] if check else None)


_check_lock = threading.Lock()
_checks = {}


def confirmation(rows, symbol, now, dates, source):
    row = next((r for r in rows if r["symbol"] == symbol), None)
    if row is None or source is None or now.time() < dt.time(9, 20):
        return None
    slot = now.replace(minute=now.minute//5*5, second=0, microsecond=0)
    with _check_lock:
        if slot not in _checks:
            _checks.clear()
            _checks[slot] = {}
        cache = _checks[slot]
        if symbol in cache:
            return cache[symbol]
        cache[symbol] = None
    # Do not hold the process-wide lock during a slow vendor request.
    try:
        frame = source.intraday_ohlcv(symbol, interval="5", days=45)
        check = intraday(frame, row, now, dates)
    except Exception:
        log.exception("Could not check Beta bar for %s", symbol)
        return None
    with _check_lock:
        cache[symbol] = check
    return check


def feed(payload=None, confirm="", source=None):
    global _running
    now = market.now()
    session = reference_session(now)
    dates = morning.sessions(session)
    info = dict(asof=str(dates[-1]), session=str(session),
                opened=session == now.date() and now.time() >= dt.time(9, 15),
                proof=beta.record())
    result = None
    with _lock:
        if _snapshot and _snapshot[0] == dates:
            result = dict(info, status="ready", **_snapshot[1])
        elif time.monotonic() < _retry_at:
            return dict(info, status="unavailable", rows=[])
        elif not _running:
            _running = True
            try:
                threading.Thread(target=_worker, args=(dates,), name="beta-ideas", daemon=True).start()
            except Exception:
                _running = False
                raise
    if result is None:
        return dict(info, status="building", rows=[])
    if confirm:
        check = confirmation(result["rows"], confirm, now, dates, source) if info["opened"] else None
        return dict(session=info["session"], confirmation=check)
    if result["rows"] and payload is not None:
        try:
            import early_sources
            data, _ = early_sources.read(now)
            result["rows"] = evidence(result["rows"], info["asof"], payload, data, now)
        except Exception:
            log.exception("Beta context unavailable")
    return result
