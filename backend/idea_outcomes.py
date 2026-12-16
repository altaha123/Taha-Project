"""Forward paper record of the default Ideas lists. All exchange dates are IST."""
import datetime as dt
import json
import logging
import statistics
import threading
import time
from collections import defaultdict

import call_log as log
import market_calendar as market

# open-v1 recorded the five picks the page shows; the replay printed beside
# each list measured all fifteen. open-v2 records the fifteen, so the live
# record and the tested one describe the same list. A v1 plan is kept on disk
# and no longer counted.
RULES = "open-v2"
LIST_SIZE = 15  # leaders.LIST_SIZE
TAPE = {"breakout", "technical", "quick", "flow", "emerging"}
TAPE_SESSIONS = {**dict.fromkeys(TAPE, 10), "quick": 5}
SESSIONS = {
    "breakout": 63, "technical": 63, "quick": 21, "flow": 63, "emerging": 90,
    "month": 21, "results": 21, "long": 252,
}
COST = 0.49  # percentage points, assumed round trip
BENCH = "NIFTYBEES"
DAY = dt.timedelta(days=1)
logger = logging.getLogger(__name__)


def latest(at):
    local = at.astimezone(log.IST)
    day = local.date() if local.time() >= dt.time(15, 30) else local.date() - DAY
    while not market.trading_day(day):
        day -= DAY
    return day


def sessions(published, count, through):
    local = log._parse(published).astimezone(log.IST)
    day = local.date() + (DAY if local.time() >= dt.time(9, 15) else dt.timedelta())
    while day <= through and count:
        if market.trading_day(day):
            yield day.isoformat()
            count -= 1
        day += DAY


def eligible(payload):
    return (payload and not payload.get("partial") and not payload.get("stopped_reason")
            and payload.get("scanned_at_ist") and "idea_dates" in payload
            and not str(payload.get("universe_source", "")).startswith("Provided list"))


def recorded(key, scan):
    return bool(log._connect().execute(
        "SELECT 1 FROM idea_runs WHERE horizon=? AND scan=?", (key, scan)).fetchone())


def publish(key, recipe, rows, payload, now=None):
    """First completed default selection wins. An open position survives list churn."""
    now = now or market.now()
    if key not in SESSIONS or not recipe or not eligible(payload):
        return
    scan = payload["scanned_at_ist"]
    day = latest(now).isoformat()
    if latest(log._parse(scan)).isoformat() != day or log._parse(scan) > now:
        return
    stamp = log._iso(now)
    with log._tx() as db:
        if not db.execute("INSERT OR IGNORE INTO idea_runs VALUES(?,?,?,?)",
                          (key, scan, recipe, stamp)).rowcount:
            return
        for rank, row in enumerate(rows[:LIST_SIZE], 1):
            symbol = str(row.get("symbol") or "").strip().upper()
            plan = row.get("plan") or {}
            risk = log._num(plan.get("risk_pct"))
            is_tape = bool(row.get("tape_engine"))
            reward = log._num(plan.get("aim_pct")) if is_tape else None
            if is_tape and (row.get("timing") or {}).get("state", "confirmed") != "confirmed":
                continue
            if (not symbol or row.get("live_now") or plan.get("style") != "hold"
                    or row.get("price_asof") != day or not risk or not 0 < risk < 100
                    or (log._num(plan.get("entry")) or 0) <= 0
                    or (is_tape and (not reward or reward <= 0))):
                continue
            if db.execute("""SELECT 1 FROM idea_plans p JOIN idea_marks m ON m.plan_id=p.id
                    WHERE p.horizon=? AND p.symbol=? AND p.recipe=? AND p.rules=?
                    AND m.state!='closed'""", (key, symbol, recipe, RULES)).fetchone():
                continue
            hold_sessions = TAPE_SESSIONS.get(key, 10) if is_tape else SESSIONS[key]
            data = json.dumps(row, default=str, ensure_ascii=False, allow_nan=False)
            pid = db.execute("""INSERT INTO idea_plans
                (horizon,symbol,recipe,rules,published,scan,asof,rank,sessions,risk,reward,snapshot)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                (key, symbol, recipe, RULES, stamp, scan, day, rank, hold_sessions, risk, reward, data)).lastrowid
            db.execute("INSERT INTO idea_marks VALUES(?, 'pending', '{}')", (pid,))


def levels(p, entry):
    return (round(entry * (1 - p["risk"] / 100), 2),
            round(entry * (1 + p["reward"] / 100), 2) if p["reward"] else None)


def touch(bar, stop, target):
    o, h, low, c = bar[:4]
    if o <= stop:
        return "stop", o
    if o >= target:
        return "target", o
    if low <= stop and h >= target:
        return "both", None
    if low <= stop:
        return "stop", stop
    if h >= target:
        return "target", target
    return None, None


def sequence(minutes, stop, target):
    """Do not infer the order within one minute or across a data gap."""
    for i, (minute, bar) in enumerate(minutes):
        if i != minute or not valid(bar):
            break
        event, fill = touch(bar, stop, target)
        if event:
            if event != "both":
                return event, fill, "%02d:%02d" % divmod(555 + i, 60)
            break
    return None, None, None


def valid(bar):
    if not bar or len(bar) < 4 or any((log._num(x) or 0) <= 0 for x in bar[:4]):
        return False
    o, h, low, c = bar[:4]
    return low <= min(o, c) <= max(o, c) <= h


def evaluate(p, dates, prices, minutes):
    """Replay from the first eligible open. Missing evidence blocks later exits."""
    result = {"state": "pending", "held": 0}
    symbol = p["symbol"]
    snapshot = json.loads(p["snapshot"]) if "snapshot" in p.keys() else {}
    trigger = (snapshot.get("timing") or {}).get("trigger") if snapshot.get("list") == "breakout" else None
    plan = snapshot.get("plan") or {}
    stop_mode = plan.get("stop_mode")
    trail_be_pct = log._num(plan.get("trail_be_pct"))
    active_stop = None
    catastrophe_stop = None
    trailed_be = False
    for n, day in enumerate(dates, 1):
        bar = prices.get((day, symbol))
        if not valid(bar):
            return dict(result, state="unresolved", reason="Missing NSE price", blocked_on=day)
        o, h, low, c, isin = bar
        if n == 1:
            entry = best = worst = o
            identity = isin
            stop, target = levels(p, entry)
            active_stop = stop
            catastrophe_stop = round(entry * (1 - min(12.0, p["risk"] * 1.5) / 100), 2)
            result.update(entry=entry, entry_date=day, stop=stop, target=target)
        elif identity and isin and identity != isin:
            return dict(result, state="unresolved", reason="ISIN changed", blocked_on=day)
        event = fill = None
        source = "NSE close"
        minute = None
        if target and stop_mode == "close":
            # Closing-basis stop with an intraday catastrophe guard: avoids
            # getting shaken out by ordinary morning wicks while capping gap risk.
            if o <= active_stop:
                event, fill, source = "stop", o, "NSE open"
            elif o >= target:
                event, fill, source = "target", o, "NSE open"
            elif low <= catastrophe_stop and h >= target:
                event, fill, minute = sequence(minutes(day, symbol), catastrophe_stop, target)
                if not event:
                    return dict(result, state="unresolved", reason="Stop and target order unknown",
                                blocked_on=day)
                source = "1-minute bars"
            elif low <= catastrophe_stop:
                event, fill, source = "stop", catastrophe_stop, "NSE range"
            elif h >= target:
                event, fill, source = "target", target, "NSE range"
            elif c <= active_stop:
                event, fill, source = "stop", c, "NSE close"
        elif target:
            event, fill = touch(bar, active_stop, target)
            source = "NSE open" if event and fill == o else "NSE range"
            if event == "both":
                event, fill, minute = sequence(minutes(day, symbol), active_stop, target)
                if not event:
                    return dict(result, state="unresolved", reason="Stop and target order unknown",
                                blocked_on=day)
                source = "1-minute bars"
        elif c < active_stop:
            event, fill = "stop", c
        # Only count prices known to precede the exit. The exit day's full
        # range may include trading after a technical stop or target.
        early = event and target and source != "NSE close"
        best = max(best, o, fill if early else h)
        worst = min(worst, o, fill if early else low)
        mark = fill if event else c
        gross = log._pct(mark, entry)
        result.update(state="active", held=n, mark=mark, mark_date=day,
                      move_pct=gross, high_pct=log._pct(best, entry), low_pct=log._pct(worst, entry))
        # Observe through the first three sessions or exit, whichever is earlier.
        if trigger and n <= 3:
            result["false_breakout"] = bool(result.get("false_breakout") or mark < trigger)
        if not event and n == p["sessions"]:
            event = "expiry_gain" if c > entry else "expiry_loss" if c < entry else "expiry_flat"
            source = "NSE close"
        if event:
            result.update(state="closed", outcome=event, source=source, minute=minute,
                          trailed_be=trailed_be, net_pct=round(gross - COST, 2))
            break
        # Breakeven trail activates for subsequent sessions once trade reaches +trail_be_pct%.
        if trail_be_pct and not trailed_be and best >= entry * (1 + trail_be_pct / 100):
            active_stop = max(active_stop, entry)
            trailed_be = True
    if result.get("mark_date"):
        a = prices.get((result["entry_date"], BENCH))
        b = prices.get((result["mark_date"], BENCH))
        if a and b:
            ref = log._pct(b[3], a[0])
            result.update(benchmark_pct=ref, excess_pct=round(result["move_pct"] - ref, 2))
    return result


def evaluate_trigger(p, dates, prices, minutes, trigger_price, window=2):
    """
    Evaluate a pre-breakout watch setup (VCP forming / Dry-Up Flag Ready) using
    trigger-stop execution: opens ONLY if price trades at or above `trigger_price`
    within the first `window` sessions (fills at max(open, trigger_price)). If it
    never triggers, returns state='untriggered' (no trade, no loss).
    """
    symbol = p["symbol"]
    trig = log._num(trigger_price)
    if not trig or trig <= 0:
        return {"state": "untriggered", "held": 0}
    start_idx = None
    entry = None
    for idx, day in enumerate(dates[:max(1, int(window))]):
        bar = prices.get((day, symbol))
        if not valid(bar):
            return {"state": "unresolved", "held": 0, "reason": "Missing NSE price", "blocked_on": day}
        o, h, low, c = bar[:4]
        if h >= trig:
            start_idx = idx
            entry = max(o, trig)
            break
    if start_idx is None:
        return {"state": "untriggered", "held": 0}
    # Rebase entry-day bar open to the trigger fill so evaluate() measures from trigger entry.
    adj = dict(prices)
    tday = dates[start_idx]
    bo, bh, blo, bc, bisin = prices[(tday, symbol)]
    adj[(tday, symbol)] = (entry, max(bh, entry), min(blo, entry), bc, bisin)
    return evaluate(p, dates[start_idx:start_idx + p["sessions"]], adj, minutes)


def daily(day, wanted):
    import bhav_archive as archive

    date = dt.date.fromisoformat(day)
    try:
        df = archive.read(date)
    except Exception:
        df = None
    if df is None:
        with archive._session() as http:
            state, body, _ = archive.fetch(http, "cm", date)
            if state != "ok":
                return {}
            df = archive.frame("cm", body)
    if df is None or df.empty:
        return {}
    rows = {}
    for r in df[df["symbol"].isin(wanted)].itertuples():
        if str(r.series).strip() != "EQ" or not (r.volume > 0):
            continue
        bar = (r.open, r.high, r.low, r.close, str(getattr(r, "isin", "") or ""))
        if valid(bar):
            rows[r.symbol] = bar
    return rows


def minute_reader():
    import bar_archive

    cached = [None, None]

    def read(day, symbol):
        try:
            if cached[0] != day:
                cached[:] = [day, bar_archive.read(dt.date.fromisoformat(day))]
            df = cached[1]
            if df is None:
                return []
            rows = []
            for r in df[df["symbol"] == symbol].itertuples():
                h, m = map(int, r.time.split(":"))
                rows.append((60 * h + m - 555, (r.open, r.high, r.low, r.close)))
            return sorted(rows)
        except Exception:
            return []
    return read


QUERY = """SELECT p.*, m.state, m.result FROM idea_plans p
           JOIN idea_marks m ON m.plan_id=p.id"""


def recoverable(db, through):
    for row in db.execute("""SELECT id, symbol, closed_at FROM calls
            WHERE status='closed' AND closed_price IS NULL AND NOT EXISTS
            (SELECT 1 FROM recovered_closes r WHERE r.call_id=calls.id)"""):
        at = log._parse(row["closed_at"])
        if at:
            local = at.astimezone(log.IST)
            # A close published later in the day cannot stand in for a missing midday quote.
            if local.time() >= dt.time(15, 30) and local.date() <= through and market.trading_day(local.date()):
                yield row["id"], local.date().isoformat(), row["symbol"]


def refresh(now=None, fetch=daily, minutes=None, budget=12):
    """Bound HTTP work. Retry absent files fairly without delaying today's evaluations."""
    now = now or market.now()
    through = latest(now)
    db = log._connect()
    plans = db.execute(QUERY + " WHERE m.state!='closed'").fetchall()
    legacy = list(recoverable(db, through))
    needed = defaultdict(set)
    timelines = {}
    for p in plans:
        dates = list(sessions(p["published"], p["sessions"], through))
        timelines[p["id"]] = dates
        for day in dates:
            needed[day].update((p["symbol"], BENCH))
    for _, day, sym in legacy:
        needed[day].add(sym)
    prices = {}
    for day in needed:
        for row in db.execute("SELECT * FROM idea_prices WHERE day=?", (day,)):
            prices[day, row["symbol"]] = tuple(row)[2:]
            needed[day].discard(row["symbol"])
    tried = dict(db.execute("SELECT day, tried FROM idea_attempts"))
    for day in sorted((d for d in needed if needed[d]),
                      key=lambda d: (d != through.isoformat(), tried.get(d, ""), d))[:budget]:
        try:
            fresh = fetch(day, needed[day])
        except Exception:
            logger.exception("Idea price download failed for %s", day)
            fresh = {}
        with log._tx() as conn:
            conn.execute("INSERT OR REPLACE INTO idea_attempts VALUES(?,?)", (day, log._iso(now)))
            for sym, bar in fresh.items():
                if sym in needed[day] and valid(bar):
                    conn.execute("INSERT OR IGNORE INTO idea_prices VALUES(?,?,?,?,?,?,?)", (day, sym, *bar))
                    prices[day, sym] = bar
    minutes = minutes or minute_reader()
    for p in plans:
        result = evaluate(p, timelines[p["id"]], prices, minutes)
        if result["state"] == "pending":
            continue
        with log._tx() as conn:
            conn.execute("""UPDATE idea_marks SET state=?, result=?
                WHERE plan_id=? AND state!='closed' AND result=?""",
                (result["state"], json.dumps(result), p["id"], p["result"]))
    with log._tx() as conn:
        for cid, day, sym in legacy:
            if (day, sym) not in prices:
                continue
            close = prices[day, sym][3]
            if conn.execute("UPDATE calls SET closed_price=? WHERE id=? AND closed_price IS NULL",
                            (close, cid)).rowcount:
                conn.execute("INSERT INTO recovered_closes VALUES(?,?,?)", (cid, day, close))
                log._event(conn, cid, log._iso(now), "recovered", price=close,
                           note=f"NSE closing mark for {day}. Original scan quote unavailable.")


_lock = threading.Lock()
_next = 0


def schedule():
    if not _lock.acquire(blocking=False):
        return
    if time.monotonic() < _next:
        _lock.release()
        return

    def run():
        global _next
        try:
            refresh()
        except Exception:
            logger.exception("Could not refresh Ideas record")
        finally:
            _next = time.monotonic() + 1800
            _lock.release()

    threading.Thread(target=run, daemon=True, name="idea-marks").start()


def average(values):
    return round(statistics.mean(values), 2) if values else None


def summary(rows):
    closed = [r for r in rows if r["state"] == "closed"]
    active = [r["move_pct"] for r in rows if r["state"] == "active"]
    gross = [r["move_pct"] for r in closed]
    net = [r["net_pct"] for r in closed]
    edge = [r["excess_pct"] for r in closed if "excess_pct" in r]
    wins = sum(x > 0 for x in net)
    # A sequential, compounded trade series. Overlapping trades are not a portfolio NAV.
    balance = peak = 1.0
    drawdown = 0.
    for trade in sorted(closed, key=lambda r: (r.get("mark_date", ""), r.get("id", 0))):
        balance *= 1 + trade["net_pct"]/100
        peak = max(peak, balance)
        drawdown = min(drawdown, balance/peak-1)
    breaks = [r["false_breakout"] for r in closed if "false_breakout" in r]
    return dict(calls=len(rows), avg_win=average([r for r in net if r > 0]),
                avg_loss=average([r for r in net if r < 0]),
                max_drawdown_pct=round(100*drawdown, 2) if closed else None,
                false_breakouts=sum(breaks), breakouts_measured=len(breaks),
                cost_pct=COST, closed=len(closed), open=len(active),
                pending=sum(r["state"] == "pending" for r in rows),
                unresolved=sum(r["state"] == "unresolved" for r in rows),
                open_up=sum(x > 0 for x in active), open_avg_pct=average(active),
                closed_up=sum(x > 0 for x in gross), closed_avg_pct=average(gross),
                wins=wins, win_pct=round(100 * wins / len(net), 1) if net else None,
                avg_net=average(net), median_net=round(statistics.median(net), 2) if net else None,
                targets=sum(r["outcome"] == "target" for r in closed),
                stops=sum(r["outcome"] == "stop" for r in closed),
                expiries=sum(r["outcome"].startswith("expiry") for r in closed),
                benchmark_count=len(edge), avg_excess=average(edge),
                since=min((r["called"]["date"] for r in rows), default=None))


def records(key="", symbol="", status="", full=False):
    where, args = [], []
    if key:
        where.append("p.horizon=?")
        args.append(key)
    if symbol:
        where.append("p.symbol=?")
        args.append(symbol.strip().upper())
    if status in ("open", "closed"):
        where.append("m.state='closed'" if status == "closed" else "m.state!='closed'")
    sql = QUERY + (" WHERE " + " AND ".join(where) if where else "")
    for p in log._connect().execute(sql + " ORDER BY p.id DESC", args):
        item = dict(p)
        snapshot = json.loads(item.pop("snapshot"))
        item.update(json.loads(item.pop("result")))
        item.update(called=log.when(p["published"]), label=log.HORIZON_LABEL.get(p["horizon"]),
                    called_price=snapshot["plan"]["entry"], setup=snapshot.get("setup"),
                    name=snapshot.get("name"), sector=snapshot.get("sector"),
                    conviction=snapshot.get("conviction"))
        if full:
            item["snapshot"] = p["snapshot"]
        yield item


def report(key="", symbol="", status="", now=None, limit=1000):
    today = (now or market.now()).astimezone(log.IST).date()
    rows = list(records(key, symbol, status))
    groups = defaultdict(list)
    for row in rows:
        groups[row["horizon"], row["recipe"], row["rules"]].append(row)
    windows = {}
    for span in (30, 90, 365, 0):
        cutoff = (today - (span - 1) * DAY).isoformat() if span else ""
        stats = []
        for (name, recipe, rules), group in groups.items():
            selected = [r for r in group if r["called"]["date"] >= cutoff]
            if selected:
                stats.append(dict(summary(selected), horizon=name, label=group[0]["label"],
                                  recipe=recipe, rules=rules, sessions=group[0]["sessions"]))
        windows[str(span)] = {"from": cutoff, "groups": stats}
    return dict(rows=rows[:max(1, min(limit, 1000))], total=len(rows), windows=windows,
                cost=COST, benchmark=BENCH)


def attach(key, recipe, rows, scan):
    """Present the original plan with levels derived from the actual model entry."""
    active = {}
    history = []
    for r in records(key):
        if r["recipe"] == recipe and r["rules"] == RULES:
            history.append(r)
            if r["state"] != "closed" or r["scan"] == scan:
                active.setdefault(r["symbol"], r)
    for row in rows:
        if row.get("live_now"):
            continue
        item = active.get(row["symbol"])
        if not item:
            continue
        entry = item.get("entry", item["called_price"])
        stop, target = levels(item, entry)
        if row.get("timing"):
            row["timing"] = dict(row["timing"], invalidation=stop)
            if item.get("outcome") == "stop" or row.get("price", entry) <= stop:
                row["timing"]["state"] = "invalidated"
        count = item["sessions"]
        row["call"] = dict(item, days=item.get("held", 0))
        note = f"Track for {count} sessions. " + ("Exit on first stop or target touch."
                if target else "Exit on a close below the stop.")
        row["plan"] = dict(row["plan"], entry=entry, stop=stop, risk_pct=item["risk"],
                           aim=target, aim_pct=item["reward"], review_on=None, note=note,
                           hold_text=f"{count} sessions")
    return summary(history) if history else None
