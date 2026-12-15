"""One Fundamentals screen. Replay NSE filings and completed EQ sessions in order.

Only the last 63 session dates, confirmations and outstanding filings survive a
checkpoint. The dated seed lets a new instance serve a real close immediately.
No request waits for NSE, and a refused file never advances the checkpoint.
"""
import datetime as dt
import html
import json
import math
import os
import re
import statistics
import threading
import time
from pathlib import Path

import bhav_archive
import market_calendar

WINDOW = 20
COOLDOWN = 63
RECENT = 5
SEED = Path(__file__).with_name("transformation_seed.json")
ROOT = Path(os.environ.get("DATA_DIR", "").strip() or SEED.parent) / "transformation_cache"
STATE = ROOT / "state.json"
_lock = threading.Lock()
_retry = 0
_checked = None

_EXCLUDE = re.compile(
    r"revision in|withdraw|clarification|cancell|termination|postpon|delay in|corrigendum|"
    r"rumou?r|typographic|correction|lost order|reschedul|canceled|discontinu|retraction|"
    r"extension of time|rejection of|not approved|approval (?:is )?pending")
_PROJECT = re.compile(
    r"(?:commission(?:ing|ed)|commence(?:s|d|ment)|inaugurat(?:es|ed|ion)|expansion of|"
    r"setting up|set up|expands? |capacity addition|capacity expansion|new line of business|"
    r"foray into|entry into).{0,55}(?:plant|manufacturing|production|facilit|capacity|"
    r"new business|new segment|greenfield|factory)|new line of business")
_SCHEME = re.compile(r"\becms\b|electronics component manufacturing scheme|production[ -]linked incentive|pli scheme")


def catalyst(subject, text):
    category, body = subject.casefold(), text.casefold()
    if _EXCLUDE.search(body) or category.startswith("bagging/receiving"):
        return None
    if category == "capacity addition":
        return "Capacity addition"
    if category.startswith("commencement of commercial production"):
        return "Commercial production"
    if _SCHEME.search(body) and re.search(r"approv|sanction|selected|incentive received", body):
        return "Incentive scheme approval"
    if (category in {"updates", "general updates", "press release", "outcome of board meeting",
                     "diversification/disinvestment"}
            and not re.search(r"disinvest|closure|resum|shut|cessation|sell|sale of |restart", body)
            and _PROJECT.search(body)):
        return "Business expansion"
    return None


def filing(row):
    def clean(key):
        return " ".join(html.unescape(str(row.get(key) or "")).split())
    text = clean("attchmntText")
    reason = catalyst(clean("desc"), text)
    if not reason:
        return None
    url, name, symbol = clean("attchmntFile"), clean("sm_name"), clean("symbol")
    if (not re.fullmatch(r"https://(?:nsearchives|archives|www)\.nseindia\.(?:in|com)/[^\s]+", url)
            or not symbol or not re.search("[a-zA-Z]", name)):
        return None
    try:
        stamp = dt.datetime.strptime(clean("an_dt"), "%d-%b-%Y %H:%M:%S")
    except ValueError:
        return None
    detail = re.sub(r"^.*?has informed the exchange\s*(?:about|regarding)?\s*", "", text,
                    count=1, flags=re.I).strip(" .'")
    return dict(symbol=symbol, name=name, isin=clean("sm_isin"), reason=reason, source=url,
                filed=stamp.date().isoformat(), detail=detail[:200] if len(detail) <= 200 else detail[:197] + "…")


def signal(bars, isin):
    """Return None for ineligible, {} for watching or the evidence of a breakout.
    Bars are (open, high, close, shares, ISIN), one per actual NSE session.
    """
    if len(bars) != 50 or not all(bars):
        return None
    security = bars[-1][4]
    if (isin and security != isin) or any(b[4] != security for b in bars):
        return None
    if any(abs(b[0] / a[2] - 1) > .21 for a, b in zip(bars, bars[1:])):
        return None
    _, _, close, volume, _ = bars[-1]
    turnover = statistics.median(b[2] * b[3] for b in bars[-WINDOW:])
    if close < 20 or turnover < 20_000_000:
        return None
    prior = bars[-WINDOW-1:-1]
    high = max(b[1] for b in prior)
    avg = sum(b[3] for b in prior) / WINDOW
    if close <= high or volume < 1.5 * avg:
        return {}
    return dict(close=close, prior_high=high, volume_x=round(volume / avg, 2),
                turnover_cr=round(turnover / 1e7, 2))


def advance(state, day, events, lookup):
    """Advance exactly one session. Include the previous date to catch late disclosures.
    A weekend filing uses Friday for liquidity only and can first confirm on Monday.
    """
    dates = state["sessions"]
    previous = dates[-1]
    if day <= previous:
        raise ValueError("Sessions must advance")
    dates = (dates + [day])[-COOLDOWN:]
    confirmed = [r for r in state["confirmed"] if r["confirmed"] in dates]
    blocked = {r["symbol"] for r in confirmed}
    pending = list(state["pending"])
    known = {(r["symbol"], r["filed"], r["reason"]) for r in pending}
    for event in sorted(events, key=lambda e: (e["filed"], e["symbol"], e["source"])):
        sym, filed = event["symbol"], event["filed"]
        key = (sym, filed, event["reason"])
        if key in known or not previous <= filed <= day:
            continue
        anchor = day if filed == day else previous
        bars = lookup(sym, anchor)
        evidence = signal(bars, event["isin"])
        if evidence is None:
            continue
        known.add(key)
        event = dict(event, isin=bars[-1][4], anchor=anchor)
        if filed == previous and evidence:
            if sym not in blocked and not any(r["symbol"] == sym for r in state["confirmed"]):
                confirmed.append(dict(event, confirmed=previous, **evidence))
                blocked.add(sym)
            continue
        pending.append(event)

    watching = []
    for event in pending:
        sym = event["symbol"]
        age = len(dates) - 1 - dates.index(event["anchor"])
        if age > WINDOW:
            continue
        bars = lookup(sym, day)
        if not bars[-1] or bars[-1][4] != event["isin"]:
            continue
        evidence = signal(bars, event["isin"])
        if evidence:
            if sym not in blocked:
                confirmed.append(dict(event, confirmed=day, **evidence))
                blocked.add(sym)
        elif age < WINDOW:
            watching.append(event)
    fired = {r["symbol"] for r in confirmed if r["confirmed"] == day}
    return dict(sessions=dates, confirmed=confirmed,
                pending=[e for e in watching if e["symbol"] not in fired])


def view(state):
    dates = state["sessions"]
    rows = sorted((r for r in state["confirmed"] if r["confirmed"] in dates[-RECENT:]),
                  key=lambda r: (r["confirmed"], r["volume_x"]), reverse=True)
    seen = {r["symbol"] for r in state["confirmed"]}
    watch = []
    for e in sorted(state["pending"], key=lambda e: e["filed"], reverse=True):
        if e["symbol"] not in seen:
            seen.add(e["symbol"])
            watch.append(dict(e, remaining=WINDOW - (len(dates) - 1 - dates.index(e["anchor"]))))
    return dict(asof=dates[-1], rows=rows, watch=watch, recent_sessions=RECENT)


def prices(payload, day, symbols):
    """Keep only the symbols under review, one file in memory at a time."""
    text = bhav_archive._text("cm", payload)
    if not text or day not in text.partition("\n")[2].partition("\n")[0]:
        raise ValueError("Wrong NSE session")
    _, rows = bhav_archive._rows(text)
    out = {}
    count = 0
    for row in rows:
        if row["series"] != "EQ" or not row["isin"].startswith("INE"):
            continue
        count += 1
        sym = row["symbol"]
        if sym not in symbols:
            continue
        op, high, low, close, qty = (float(row[k]) for k in ("open", "high", "low", "close", "volume"))
        if 0 < low <= min(op, close) <= max(op, close) <= high and qty > 0 and math.isfinite(high * qty):
            out[sym] = (op, high, close, qty, row["isin"])
    if count < 800:
        raise ValueError("Incomplete NSE session")
    return out


def _events(first, last):
    import announcements
    import nse_http
    rows = nse_http.rows(nse_http.get_json(
        announcements.NSE_ANN.split("?")[0],
        params={"index": "equities", "from_date": first.strftime("%d-%m-%Y"),
                "to_date": last.strftime("%d-%m-%Y")},
        referer=announcements.NSE_ANN_PAGE))
    # Both endpoints of this range are trading days. An empty or truncated
    # feed is not evidence that no company disclosed a project.
    covered = {str(r.get("an_dt", ""))[:11].lower() for r in rows}
    if any(d.strftime("%d-%b-%Y").lower() not in covered for d in (first, last)):
        raise ValueError("Incomplete NSE announcement range")
    return [e for r in rows if (e := filing(r))]


def _write(path, payload):
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(payload)
    tmp.replace(path)


def _session(day, client, http, symbols):
    path = ROOT / (day.isoformat() + ".zip")
    if path.exists():
        return prices(path.read_bytes(), day.isoformat(), symbols)
    body = client.get(bhav_archive.key("cm", day)) if client else None
    if not body:
        status, body, _ = bhav_archive.fetch(http, "cm", day)
        if status == "absent" and not market_calendar.trading_day(day):
            return None
        if status != "ok":
            raise ValueError(f"NSE close unavailable for {day}")
    result = prices(body, day.isoformat(), symbols)
    _write(path, body)
    return result


def _refresh(state, through):
    import backup
    ROOT.mkdir(exist_ok=True)
    client = backup.R2() if backup.configured() else None
    http = bhav_archive._session()
    previous = dt.date.fromisoformat(state["sessions"][-1])
    day = previous
    while day < through:
        day += dt.timedelta(days=1)
        # Probe even on weekends for special NSE trading sessions.
        if _session(day, client, http, set()) is None:
            continue
        events = _events(previous, day)
        symbols = {e["symbol"] for e in events + state["pending"]}
        dates = state["sessions"][-50:] + [day.isoformat()]
        panels = [_session(dt.date.fromisoformat(d), client, http, symbols) for d in dates]
        if any(p is None for p in panels):
            raise ValueError("Missing historical session")

        def lookup(symbol, anchor):
            history = panels[-50:] if anchor == day.isoformat() else panels[:-1]
            return [p.get(symbol) for p in history]

        state = advance(state, day.isoformat(), events, lookup)
        _write(STATE, json.dumps(state).encode())
        previous = day
        for file in ROOT.glob("????-??-??.zip"):
            if file.stem < dates[0]:
                file.unlink()


def feed():
    """Serve a dated snapshot while a single background worker catches up."""
    global _retry
    state = json.loads((STATE if STATE.exists() else SEED).read_bytes())
    now = market_calendar.now()
    through = now.date() - dt.timedelta(days=int(now.hour < 18))
    asof = dt.date.fromisoformat(state["sessions"][-1])
    stale = any(market_calendar.trading_day(asof + dt.timedelta(days=i))
                for i in range(1, (through - asof).days + 1))

    def worker():
        global _checked
        try:
            _refresh(state, through)
            _checked = through
        except Exception as exc:
            print(f"[transformation] keeping last completed close ({type(exc).__name__})", flush=True)
        finally:
            _lock.release()

    if through > asof and through != _checked and time.monotonic() >= _retry and _lock.acquire(False):
        _retry = time.monotonic() + 900
        threading.Thread(target=worker, daemon=True, name="transformation").start()
    return dict(view(state), stale=stale)
