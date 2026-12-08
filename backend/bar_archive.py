"""
bar_archive.py — every session's 1-minute bars for the alert universe, kept in R2

WHY
The alerts lab (research/alerts_lab.py) replays the live breakout engine over
real intraday bars, and a rule is only worth believing when it holds on days
it was not chosen on. The lab had 17 sessions of 1-minute bars to work with,
because that is all its source keeps: thirty days, then they are gone. Nothing
kept them. This does: each evening the day's 1-minute bars for every stock the
alerts watch go into the private R2 bucket beside the backups, so in six
months the lab has six months.

WHAT IS KEPT, PER SESSION
  bars1m/YYYY/YYYYMMDD.csv.gz   one gzipped CSV for the session:
      symbol,time,open,high,low,close,volume
      RELIANCE,09:15,1502.00,1503.40,1500.10,1502.90,184220
      `time` is the minute the bar starts, IST, 09:15 to 15:29. A minute
      nobody traded has no row. Prices are as traded, unadjusted. About 2 MB
      a session, half a gigabyte a year.
  bars1m/manifest.json          per day: how many symbols and bars, and which
      symbols Dhan would not give; the days Dhan has no bars for; and when
      each symbol was last in the alert universe.

WHICH STOCKS
The alert universe (breakouts.universe(): the BO_UNIVERSE most-traded stocks,
400 by default), every stock that was in it in the last STICKY_DAYS days, so
one that drops out for a week keeps an unbroken record, the index ETF the lab
uses as its index (NIFTYBEES) and the Nifty 50 itself.

WHERE IT RUNS
On the API, like the backup and the bhavcopy archive: the Dhan token and the
R2 keys are already there. Nothing is written to the data disk.

HOW
POST /admin/bars/archive does a bounded slice of work and says what is left;
the workflow bars.yml calls it each evening until nothing is. A run looks back
BARS_ARCHIVE_DAYS days (7), so an evening that was missed is made up the next.

One Dhan request returns one stock's bars for every day asked, so the missing
sessions are fetched a few at a time (BATCH), one request a stock. A session's
file is written once, whole, when every stock has been asked. Between slices
the bars so far are held in memory, compressed; a restart loses them and the
next slice starts the pass again.

WHAT IT WILL NOT DO
  · Store a session with most of its stocks missing. Under MIN_COVER of the
    stocks asked for and nothing is written; the next evening tries again.
  · Call a refusal a holiday. A day is written off as having no bars only
    when Dhan answered and had none, and only once the day is SETTLE_DAYS old.
  · Store today before the close. Today is asked for from 15:45 IST, and
    kept only once its bars reach 15:00.

Data terms: the bars are Dhan's, under the account's Data API subscription.
This is the site's own record for its own research, not something to publish.
"""

import datetime as dt
import gzip
import io
import json
import math
import os
import threading
import time

import backup

try:
    import market_calendar
except Exception:                          # the calendar is a nicety here
    market_calendar = None

PREFIX = "bars1m/"
MANIFEST_KEY = PREFIX + "manifest.json"
HEADER = "symbol,time,open,high,low,close,volume\n"
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
IST_OFFSET = 19800
EPOCH = dt.date(1970, 1, 1)
OPEN_MIN = 9 * 60 + 15                    # 09:15
BARS = 375                                # 09:15 .. 15:29
READY_MIN = 15 * 60 + 45                  # today's bars are asked for from 15:45

LOOKBACK = int(os.environ.get("BARS_ARCHIVE_DAYS", "7") or 7)
MAX_LOOKBACK = 120
# Sessions fetched in one pass over the stocks. Each costs about 2 MB of
# memory while the pass runs, on an instance with 512 MB.
BATCH = max(1, int(os.environ.get("BARS_ARCHIVE_BATCH", "5") or 5))
BATCH_SPAN = 10                           # calendar days one request may cover
SETTLE_DAYS = 2
MIN_COVER = float(os.environ.get("BARS_ARCHIVE_MIN_COVER", "0.8") or 0.8)
STICKY_DAYS = 14
MAX_SYMBOLS = 700
PROBE = 3                                 # stocks asked first, to see which days have bars
TRIES = 2                                 # times a stock is asked before it is given up
REFUSED_STOP = 15                         # refusals in a row before a slice gives up
INDEX_PROXY = "NIFTYBEES"                 # the lab's stand-in for the index
# Not equities: Dhan's (securityId, exchangeSegment, instrument) for each.
REFS = {"NIFTY 50": ("13", "IDX_I", "INDEX")}

_lock = threading.Lock()
_last = {"result": None}
_job = {"v": None}                        # the pass in progress, between slices
# Days set aside until tomorrow: not out yet, or tried and too thin to store.
_skip = {"day": None, "waiting": set(), "failed": set()}


# ---------------------------------------------------------------------------
# Names
# ---------------------------------------------------------------------------

def key(day):
    return "%s%d/%s.csv.gz" % (PREFIX, day.year, day.strftime("%Y%m%d"))


def day_of(k):
    """The date a key holds, or None for anything else under the prefix."""
    parts = k[len(PREFIX):].split("/") if k.startswith(PREFIX) else []
    if len(parts) != 2 or not parts[1].endswith(".csv.gz"):
        return None
    try:
        return dt.datetime.strptime(parts[1][:8], "%Y%m%d").date()
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# One Dhan reply -> rows by session
# ---------------------------------------------------------------------------

def _num(x):
    try:
        f = float(x)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def split(payload):
    """
    {date: [(minute, open, high, low, close, volume), ...]} from one reply,
    each day's rows in order. `minute` counts from 09:15. A candle outside the
    session, or without all four prices, is dropped; a minute sent twice keeps
    the later one.
    """
    ts = payload.get("timestamp") or []
    cols = [payload.get(k) or [] for k in ("open", "high", "low", "close")]
    vol = payload.get("volume") or []
    days = {}
    for i in range(min(len(ts), *(len(c) for c in cols))):
        t = _num(ts[i])
        o, h, low, c = (_num(col[i]) for col in cols)
        if t is None or None in (o, h, low, c) or c <= 0:
            continue
        day_n, sec = divmod(int(t) + IST_OFFSET, 86400)
        minute = sec // 60 - OPEN_MIN
        if not 0 <= minute < BARS:
            continue
        v = _num(vol[i]) if i < len(vol) else None
        days.setdefault(day_n, {})[minute] = (o, h, low, c, int(v or 0))
    return {EPOCH + dt.timedelta(days=n): [(m,) + rows[m] for m in sorted(rows)]
            for n, rows in days.items()}


def _lines(symbol, rows):
    out = []
    for m, o, h, low, c, v in rows:
        hh, mm = divmod(OPEN_MIN + m, 60)
        out.append("%s,%02d:%02d,%.2f,%.2f,%.2f,%.2f,%d\n" % (symbol, hh, mm, o, h, low, c, v))
    return "".join(out).encode("utf-8")


# ---------------------------------------------------------------------------
# Reading a stored session
# ---------------------------------------------------------------------------

def frame(body):
    """One stored file as a DataFrame with the columns of HEADER, or None."""
    import pandas as pd
    try:
        df = pd.read_csv(io.BytesIO(gzip.decompress(body)), dtype={"symbol": str, "time": str})
    except Exception:
        return None
    return df if list(df.columns) == HEADER.strip().split(",") else None


def read(day, client=None):
    """One session from the archive as a DataFrame, or None if not held."""
    client = client or backup.R2()
    body = client.get(key(day))
    return None if body is None else frame(body)


def grid(body):
    """
    One stored file as {symbol: {"o","h","l","c","v": arrays of BARS}}, the
    shape research/alerts_lab.py replays: a minute nobody traded is NaN, with
    volume 0. None for something that is not a stored session.
    """
    import numpy as np
    df = frame(body)
    if df is None:
        return None
    hhmm = df["time"].str.split(":", expand=True).astype(int)
    df = df.assign(_m=hhmm[0] * 60 + hhmm[1] - OPEN_MIN)
    df = df[(df["_m"] >= 0) & (df["_m"] < BARS)]
    out = {}
    for sym, g in df.groupby("symbol", sort=False):
        j = g["_m"].to_numpy()
        one = {k: np.full(BARS, np.nan) for k in "ohlc"}
        one["v"] = np.zeros(BARS)
        for k, col in (("o", "open"), ("h", "high"), ("l", "low"), ("c", "close"), ("v", "volume")):
            one[k][j] = g[col].to_numpy(dtype=float)
        out[sym] = one
    return out


# ---------------------------------------------------------------------------
# What the archive holds, and what it wants
# ---------------------------------------------------------------------------

def _held(client):
    """{date: bytes} for every session the archive holds."""
    held = {}
    for k, size in client.list_objects(PREFIX):
        day = day_of(k)
        if day:
            held[day] = size
    return held


def _load_manifest(client):
    try:
        body = client.get(MANIFEST_KEY)
        d = json.loads(body) if body else {}
    except Exception:
        d = {}
    d = d if isinstance(d, dict) else {}
    return {"days": dict(d.get("days") or {}), "none": list(d.get("none") or []),
            "seen": dict(d.get("seen") or {})}


def _save_manifest(client, man):
    client.put_bytes(MANIFEST_KEY, json.dumps(
        {"days": man["days"], "none": sorted(set(man["none"])), "seen": man["seen"]},
        separators=(",", ":"), sort_keys=True).encode("utf-8"))


def _now():
    return market_calendar.now() if market_calendar is not None else dt.datetime.now(IST)


def _is_session(day):
    if market_calendar is not None:
        return market_calendar.trading_day(day)
    return day.weekday() < 5


def _skipped(today):
    if _skip["day"] != today:
        _skip.update({"day": today, "waiting": set(), "failed": set()})
    return _skip


def wanted(held, man, now, lookback=None, is_session=None):
    """
    (sessions to fetch, newest first; sessions waiting; sessions that failed
    today) within the lookback. Today waits until READY_MIN; so does a day
    Dhan had no bars for that is too young to be written off.
    """
    is_session = is_session or _is_session
    lookback = max(1, min(int(lookback or LOOKBACK), MAX_LOOKBACK))
    today = now.date()
    skip = _skipped(today)
    none = set(man["none"])
    want, waiting, failed = [], [], []
    for back in range(lookback + 1):
        day = today - dt.timedelta(days=back)
        if day in held or day.isoformat() in none or not is_session(day):
            continue
        if day == today and now.hour * 60 + now.minute < READY_MIN:
            waiting.append(day)
        elif day in skip["waiting"]:
            waiting.append(day)
        elif day in skip["failed"]:
            failed.append(day)
        else:
            want.append(day)
    return want, waiting, failed


def _universe():
    try:
        import breakouts
        return [str(s).upper() for s in breakouts.universe()]
    except Exception:
        return []


def symbols_for(man, today, universe=None):
    """
    (every symbol to ask for, in order; the alert universe among them). The
    index stand-in first, so the probe sees a symbol that trades every
    session; then the universe, most traded first; then the stocks that left
    it within STICKY_DAYS; then the index.
    """
    uni = list(dict.fromkeys(universe if universe is not None else _universe()))
    cutoff = (today - dt.timedelta(days=STICKY_DAYS)).isoformat()
    sticky = sorted((s for s, seen in man["seen"].items() if str(seen) >= cutoff),
                    key=lambda s: (man["seen"][s], s), reverse=True)
    out = list(dict.fromkeys([INDEX_PROXY] + uni + sticky))[:MAX_SYMBOLS]
    return out + [s for s in REFS if s not in out], uni


def _dhan_fetch(symbol, first, last):
    import dhan_source
    return dhan_source.intraday_range(symbol, first, last, interval="1", ref=REFS.get(symbol))


# ---------------------------------------------------------------------------
# The pass
# ---------------------------------------------------------------------------

def _batch(want):
    """The newest wanted session and the others near enough to share its
    requests: at most BATCH, within BATCH_SPAN calendar days."""
    newest = want[0]
    return [d for d in want if (newest - d).days <= BATCH_SPAN][:BATCH]


def _whole(day, rows, today):
    """Whether a stock's bars stand for the session: any at all on a past
    day; today, only bars that reach 15:00, so a feed still filling in the
    afternoon is not taken for the whole day."""
    return bool(rows) and (day != today or rows[-1][0] >= BARS - 30)


def _take(job, symbol, rows_by_day):
    """Keep one stock's bars for the days this pass is fetching."""
    got = False
    for day in job["days"]:
        rows = rows_by_day.get(day)
        if not rows:
            continue
        job["chunks"][day].append((symbol, gzip.compress(_lines(symbol, rows), 1)))
        job["bars"][day] += len(rows)
        got = True
    if not got:
        job["empty"].append(symbol)


def _file(job, day):
    """The session's file: the header and every stock's rows, in the order
    the stocks were asked for, as one gzip stream."""
    order = {s: i for i, s in enumerate(job["symbols"])}
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", compresslevel=6, mtime=0) as z:
        z.write(HEADER.encode("utf-8"))
        for _sym, chunk in sorted(job["chunks"][day], key=lambda x: order.get(x[0], 1 << 30)):
            z.write(gzip.decompress(chunk))
    return buf.getvalue()


def _result(started, clock, **kw):
    out = {"ok": True, "stored": [], "stored_bytes": 0, "no_bars": [], "symbols": 0,
           "fetched": 0, "left_in_pass": 0, "refused": 0, "remaining": 0, "waiting": 0,
           "failed_today": 0, "stopped": "finished", "errors": [], "notes": []}
    out.update(kw)
    out["ok"] = not out["errors"]
    out["progress"] = out["fetched"] + len(out["stored"]) + len(out["no_bars"])
    out["seconds"] = round(clock() - started, 1)
    _last["result"] = out
    return out


def run(client=None, fetch=None, now=None, days=None, budget_s=240, universe=None,
        is_session=None, retry=False, sleep=time.sleep, clock=time.time):
    """
    One slice: carry on the pass in progress, or start one for the newest
    missing sessions, for up to `budget_s` seconds. `days` is how far back to
    look (BARS_ARCHIVE_DAYS when not given). `retry` asks again for days set
    aside earlier today. Returns what was stored and what is left; a caller
    repeats it while `remaining` is above 0 and `progress` is too.
    """
    if not _lock.acquire(blocking=False):
        return {"ok": False, "error": "an archive run is already going"}
    try:
        return _run(client or backup.R2(), fetch or _dhan_fetch, now or _now(), days,
                    budget_s, universe, is_session, retry, sleep, clock)
    finally:
        _lock.release()


def _run(client, fetch, now, days, budget_s, universe, is_session, retry, sleep, clock):
    started = clock()
    today = now.date()
    settle = today - dt.timedelta(days=SETTLE_DAYS)
    skip = _skipped(today)
    if retry:
        skip["waiting"].clear()
        skip["failed"].clear()
    held = _held(client)
    man = _load_manifest(client)
    want, waiting, failed = wanted(held, man, now, days, is_session)
    errors, notes, no_bars, refused, fetched = [], [], [], 0, 0

    def left():
        w, wait, bad = wanted(held, man, now, days, is_session)
        return {"remaining": len(w), "waiting": len(wait), "failed_today": len(bad)}

    job = _job["v"]
    if job and (job["today"] != today or not set(job["days"]) <= set(want)):
        job = _job["v"] = None            # another day, or its sessions are no longer wanted
    if job is None:
        if not want:
            return _result(started, clock, **left())
        symbols, uni = symbols_for(man, today, universe)
        if len(symbols) <= 1 + len(REFS):
            return _result(started, clock, stopped="no universe", **left(), errors=[
                {"error": "the alerts have no universe yet: no levels have been built, "
                          "so there is no list of stocks to keep bars for"}])
        batch = _batch(want)
        job = {"today": today, "days": sorted(batch), "symbols": symbols, "universe": uni,
               "queue": list(symbols), "tries": {}, "missing": [], "empty": [],
               "chunks": {d: [] for d in batch}, "bars": {d: 0 for d in batch}}
        first, last = job["days"][0], job["days"][-1]

        # Which of these days have bars at all? Ask the first few stocks. A
        # day none of them traded has no session (or is not out yet), and is
        # not worth four hundred requests to find that out.
        have, answered = set(), 0
        for sym in symbols[:PROBE]:
            state, payload = fetch(sym, first, last)
            fetched += 1
            if state == "ok":
                answered += 1
                rows = split(payload)
                have.update(d for d in batch if _whole(d, rows.get(d), today))
                _take(job, sym, rows)
                job["queue"].remove(sym)
            elif state in ("empty", "unknown"):
                answered += 1 if state == "empty" else 0
                job["empty"].append(sym)
                job["queue"].remove(sym)
                notes.append("%s: %s" % (sym, str(payload)[:120]))
            else:
                refused += 1
                notes.append("%s: %s" % (sym, str(payload)[:120]))
        if not answered:
            return _result(started, clock, stopped="refused", symbols=len(symbols),
                           fetched=0, refused=refused, notes=notes[:5], **left(),
                           errors=[{"error": "Dhan gave no answer for the first %d stocks, "
                                             "so nothing was fetched or written off" % PROBE}])
        for day in batch:
            if day in have:
                continue
            if day <= settle:
                man["none"].append(day.isoformat())
                no_bars.append(day.isoformat())
            else:
                skip["waiting"].add(day)      # perhaps not out yet: ask tomorrow
        if no_bars:
            _save_manifest(client, man)
        job["days"] = sorted(have)
        if not job["days"]:
            return _result(started, clock, stopped="no bars", symbols=len(symbols),
                           fetched=fetched, no_bars=no_bars, notes=notes[:5], **left())
        job["chunks"] = {d: job["chunks"][d] for d in job["days"]}
        job["bars"] = {d: job["bars"][d] for d in job["days"]}
        _job["v"] = job

    first, last = job["days"][0], job["days"][-1]
    in_a_row, stopped = 0, "finished"
    while job["queue"]:
        if clock() - started > budget_s:
            stopped = "time"
            break
        if in_a_row >= REFUSED_STOP:
            stopped = "refused"
            break
        sym = job["queue"].pop(0)
        state, payload = fetch(sym, first, last)
        fetched += 1
        if state == "ok":
            in_a_row = 0
            _take(job, sym, split(payload))
        elif state in ("empty", "unknown"):
            in_a_row = 0
            job["empty"].append(sym)
        else:
            refused += 1
            in_a_row += 1
            job["tries"][sym] = job["tries"].get(sym, 0) + 1
            if job["tries"][sym] < TRIES:
                job["queue"].append(sym)      # once more, after everything else
            else:
                job["missing"].append(sym)
            if len(notes) < 5:
                notes.append("%s: %s" % (sym, str(payload)[:120]))
            sleep(1.0)

    stored, stored_bytes = [], 0
    if not job["queue"]:
        asked = len(job["symbols"])
        need = max(1, int(math.ceil(MIN_COVER * asked)))
        for day in job["days"]:
            got = len(job["chunks"][day])
            if got < need:
                skip["failed"].add(day)
                errors.append({"day": day.isoformat(),
                               "error": "only %d of %d stocks had bars (%d refused); not "
                                        "stored, tomorrow's run tries again"
                                        % (got, asked, len(job["missing"]))})
                continue
            body = _file(job, day)
            try:
                try:
                    client.put_bytes(key(day), body, content_type="application/gzip")
                except Exception:
                    client.put_bytes(key(day), body, content_type="application/gzip")
            except Exception as e:
                skip["failed"].add(day)
                errors.append({"day": day.isoformat(),
                               "error": ("%s: %s" % (type(e).__name__, e))[:200]})
                continue
            held[day] = len(body)
            stored.append(day.isoformat())
            stored_bytes += len(body)
            man["days"][day.isoformat()] = {"symbols": got, "bars": job["bars"][day],
                                            "bytes": len(body),
                                            "missing": sorted(job["missing"])[:200]}
        cutoff = (today - dt.timedelta(days=STICKY_DAYS)).isoformat()
        seen = {s: d for s, d in man["seen"].items() if str(d) >= cutoff}
        seen.update({s: today.isoformat() for s in job["universe"]})
        man["seen"] = seen
        try:
            _save_manifest(client, man)
        except Exception as e:
            errors.append({"error": ("the manifest was not saved. %s: %s"
                                     % (type(e).__name__, e))[:200]})
        _job["v"] = None

    return _result(started, clock, stored=stored, stored_bytes=stored_bytes, no_bars=no_bars,
                   symbols=len(job["symbols"]), fetched=fetched,
                   left_in_pass=len(job["queue"]), refused=refused, stopped=stopped,
                   errors=errors, notes=notes[:5], **left())


def status(client=None, now=None, days=None, is_session=None):
    """What the archive holds: sessions, span, size, the newest days in
    detail, the pass in progress and what is still to fetch."""
    client = client or backup.R2()
    now = now or _now()
    held = _held(client)
    man = _load_manifest(client)
    want, waiting, failed = wanted(held, man, now, days, is_session)
    have = sorted(held)
    job = _job["v"]
    return {"days": len(have),
            "first": have[0].isoformat() if have else None,
            "last": have[-1].isoformat() if have else None,
            "bytes": sum(held.values()),
            "recent": [dict(man["days"].get(d.isoformat()) or {}, day=d.isoformat(),
                            bytes=held[d]) for d in have[-5:]],
            "no_bars": len(man["none"]),
            "lookback_days": max(1, min(int(days or LOOKBACK), MAX_LOOKBACK)),
            "remaining": len(want),
            "waiting": [d.isoformat() for d in waiting],
            "failed_today": [d.isoformat() for d in failed],
            "complete": not want and not failed,
            "pass": ({"days": [d.isoformat() for d in job["days"]],
                      "symbols": len(job["symbols"]), "left": len(job["queue"])}
                     if job else None),
            "last_run": _last["result"]}
