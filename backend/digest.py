"""
The daily portfolio digest — what happened to the stocks somebody owns.

WHAT THIS IS FOR
A person who has told us what they hold should not have to come and look. Once
a day, after the close, this assembles the answer to "what happened to my
money today, and does anything need my attention" — and something else sends
it. Email first; the channel is deliberately not this file's business.

FACTS, NEVER VERDICTS
Nothing here says buy or sell, and nothing here should learn to. Telling the
public what to trade is investment advice, which in India needs SEBI
registration this project does not have — the README has said so from the
start. So a line reads "crossed above its 50-day average" or "closed at a
52-week high": observations a reader can check against their own chart, and
act on with their own judgement. That is also the better product. A verdict
ages badly; a fact does not.

RANKED BY RUPEES, NOT PERCENT
The movers list is ordered by what each holding CONTRIBUTED to the day in
rupees. A 9% jump in a position worth ₹4,000 is not the story when a 1% slip
in a ₹6 lakh position quietly took more away. Percent is what a screener
shows; rupees is what the holder felt.

ONE FETCH PER SYMBOL
symbol_facts_bulk() takes the whole set of symbols at once and returns a dict
keyed by symbol, so a hundred subscribers who all hold RELIANCE cost one
lookup rather than a hundred. That is the difference between a job that
finishes on a 512 MB instance and one that does not — and it is much harder to
retrofit than to build in now.
"""
from __future__ import annotations

import datetime as dt
from typing import Iterable

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))

# How far back a filing still counts as "today's news". The digest goes out
# after the close; a filing from yesterday evening is news the reader has not
# seen yet, so the window is a day and a half rather than a calendar day.
FILING_WINDOW_MINUTES = 36 * 60

# The closing price is in by 16:00 IST (data_source.SESSION_SETTLED_MIN). A
# digest built before then is a morning's prices under an evening's heading.
SETTLED_MIN = 16 * 60


def session_due(now, feed_date, not_before_min=SETTLED_MIN):
    """The session whose digest may go out at `now`, and why: (session, why).

    `feed_date` is the date of the index's last daily bar, or None when the
    index feed did not answer. `not_before_min` is the minute of the day (IST)
    the send opens at; never earlier than the close settling. The answer is a
    session only when today traded and its evening has come. Every other
    moment is (None, the reason), and the job sends nothing.

    WHY TODAY ONLY
    The job used to mail whatever session the feed ended on, whenever it was
    called. Called on time, that is today's. But the scheduler ran it seven to
    ten hours late every night of November 2026, after midnight in India, and
    at that hour the index feed ended on the session BEFORE the one that had
    closed: the job logged it four nights out of four. That older session had
    not been mailed under its own date, so it was. At 01:34 on Saturday the
    21st the feed's last session was Thursday the 19th, and Thursday's digest
    is what went out, a day and a half after that close. A late run now sends
    nothing and says so.

    The same rule covers a holiday (the feed still ends on the last session,
    so nobody is mailed the same closes twice), a weekend, and a run before
    the evening.

    With no index to ask, the calendar decides, as it always has: a weekday
    evening goes out. That keeps one refused call to the index feed from
    costing every subscriber the day's email.
    """
    now = now.astimezone(IST)
    today = now.date().isoformat()
    mins = now.hour * 60 + now.minute
    opens = max(SETTLED_MIN, int(not_before_min))
    early = "before %02d:%02d IST, when the day's digest goes out" % (opens // 60, opens % 60)
    if not feed_date:
        if now.weekday() >= 5:
            return None, "weekend, and the index feed did not answer"
        if mins < opens:
            return None, early
        return today, "by the calendar: the index feed did not answer"
    if feed_date != today:
        return None, ("the index feed ends on %s, not today: a holiday, a weekend, "
                      "a run after midnight or before the open, or a feed that is behind"
                      % feed_date)
    if mins < opens:
        return None, early
    return today, "ok"


def _num(v):
    try:
        f = float(v)
        return f if f == f and f not in (float("inf"), float("-inf")) else None
    except (TypeError, ValueError):
        return None


def _sym(s) -> str:
    return str(s or "").strip().upper().replace(".NS", "").replace(".BO", "")


# ---------------------------------------------------------------------------
# Per-symbol facts
# ---------------------------------------------------------------------------

def _observations(df) -> list:
    """Plain observations from one daily frame. Each is checkable on a chart.

    Every one of these is computed from the SAME frame that priced the
    holding, so the whole digest costs one history fetch per symbol.
    """
    out = []
    try:
        close = df["Close"].dropna()
        if len(close) < 2:
            return out
        last, prev = float(close.iloc[-1]), float(close.iloc[-2])

        # Moving-average crossings. Stated as what happened, in the order a
        # reader would check it: the line, then the side it ended on.
        for period in (50, 200):
            if len(close) < period + 1:
                continue
            ma = close.rolling(period).mean()
            ma_now, ma_prev = float(ma.iloc[-1]), float(ma.iloc[-2])
            if ma_now != ma_now or ma_prev != ma_prev:
                continue
            if prev <= ma_prev and last > ma_now:
                out.append(f"crossed above its {period}-day average")
            elif prev >= ma_prev and last < ma_now:
                out.append(f"crossed below its {period}-day average")

        # 52-week extremes, on closing basis — a close is a fact everyone can
        # agree on, an intraday spike depends on whose feed you read.
        #
        # Measured against the year BEFORE today and with a strict >, so it
        # takes exceeding the old high to earn the line. Comparing today
        # against a window that includes today makes every flat series a
        # 52-week high AND a 52-week low, which is how an alert feed teaches
        # people to ignore it.
        prior = close.tail(253).iloc[:-1]
        if len(prior) >= 60:
            if last > float(prior.max()):
                out.append("closed at a 52-week high")
            elif last < float(prior.min()):
                out.append("closed at a 52-week low")

        # Volume, against its own recent median rather than a mean: one
        # delivery-day spike would drag a mean and make every later day look
        # quiet by comparison.
        if "Volume" in df.columns:
            vol = df["Volume"].dropna()
            if len(vol) >= 21:
                typical = float(vol.tail(21).iloc[:-1].median())
                today = float(vol.iloc[-1])
                if typical > 0 and today >= 2 * typical:
                    out.append(f"traded {today / typical:.1f}× its usual volume")

        # A gap is the part of the move that happened while the market was
        # shut, which is where filings and results land.
        if "Open" in df.columns and prev:
            op = _num(df["Open"].iloc[-1])
            if op is not None:
                gap = 100 * (op - prev) / prev
                if abs(gap) >= 2:
                    out.append(f"opened {abs(gap):.1f}% {'above' if gap > 0 else 'below'} "
                               "the previous close")
    except Exception:
        return out
    return out


def symbol_facts_bulk(symbols: Iterable[str], *, resolve, filings_for=None) -> dict:
    """Price and observations for every symbol, one fetch each.

    resolve and filings_for are passed in rather than imported so this module
    stays testable without a data provider — and so main.py keeps owning the
    caching layer that resolve() already has.
    """
    out = {}
    for raw in symbols:
        sym = _sym(raw)
        if not sym or sym in out:
            continue
        entry = {"symbol": sym, "price": None, "prev_close": None,
                 "day_change_pct": None, "observations": [], "filings": [],
                 "data_date": None, "error": None}
        try:
            _s, _t, hist = resolve(sym)
            close = hist["Close"].dropna()
            if len(close) < 2:
                entry["error"] = "not enough price history"
            else:
                last, prev = float(close.iloc[-1]), float(close.iloc[-2])
                entry["price"] = round(last, 2)
                entry["prev_close"] = round(prev, 2)
                entry["day_change_pct"] = round(100 * (last - prev) / prev, 2) if prev else None
                entry["observations"] = _observations(hist)
                # The session these prices are FROM. The daily feed settles
                # after the close and lags by a day at times, and a card headed
                # with today's date over yesterday's closes is the same class
                # of mistake as a year's return labelled "today".
                try:
                    entry["data_date"] = str(close.index[-1])[:10]
                except Exception:
                    entry["data_date"] = None
        except Exception as e:
            entry["error"] = f"{type(e).__name__}"

        if filings_for is not None:
            try:
                entry["filings"] = list(filings_for(sym) or [])
            except Exception:
                entry["filings"] = []
        out[sym] = entry
    return out


# ---------------------------------------------------------------------------
# The digest
# ---------------------------------------------------------------------------

# A watched stock earns a line in the email only when something happened to
# it: a filing, one of the checkable observations above, or a move at least
# this big. A list of every starred name with a price beside it is a list
# nobody reads by the third day.
WATCH_MOVE_PCT = 3.0
WATCH_MAX = 6


def watchlist_section(symbols, facts: dict, held=()) -> list:
    """What happened today to the stocks a reader follows but does not own.

    Uses the facts the holdings were priced from, so a watched stock costs
    nothing when it is also held and one fetch when it is not. Held names are
    left out: the holdings table already covers them. Filings first, then the
    biggest moves — the same order of attention as the rest of the email.
    """
    held = {_sym(s) for s in held}
    order = {"critical": 4, "high": 3, "medium": 2, "low": 1, "routine": 0}
    out, seen = [], set()
    for raw in symbols or []:
        sym = _sym(raw)
        if not sym or sym in held or sym in seen:
            continue
        seen.add(sym)
        f = facts.get(sym) or {}
        if f.get("error") or f.get("price") is None:
            continue
        move = _num(f.get("day_change_pct"))
        filings = [x for x in (f.get("filings") or []) if isinstance(x, dict)]
        obs = list(f.get("observations") or [])
        if not filings and not obs and (move is None or abs(move) < WATCH_MOVE_PCT):
            continue
        top = max(filings, key=lambda x: order.get(x.get("importance"), 0)) if filings else None
        out.append({
            "symbol": sym, "price": f["price"], "day_change_pct": move,
            "observations": obs[:2],
            "filing": ({"category": top.get("category"), "headline": top.get("headline"),
                        "pdf": top.get("pdf")} if top else None),
            "_rank": (order.get((top or {}).get("importance"), -1) if top else -1, abs(move or 0)),
        })
    out.sort(key=lambda w: w["_rank"], reverse=True)
    for w in out:
        w.pop("_rank", None)
    return out[:WATCH_MAX]


def build_digest(holdings: list, *, resolve, filings_for=None, now=None,
                 index_pct=None, movers: int = 3, watchlist=None) -> dict:
    """One reader's day.

    holdings: [{"symbol": "INFY", "qty": 10, "avg_price": 1400.0}, ...]
    avg_price is optional — plenty of people know what they hold and not what
    they paid, and a digest that refuses to work without a cost basis is a
    digest most people never see.
    """
    now = now or dt.datetime.now(IST)
    rows, missing = [], []

    wanted = [_sym(h.get("symbol")) for h in holdings if isinstance(h, dict)]
    watched = [_sym(s) for s in (watchlist or []) if _sym(s)]
    # One fetch for the union: a stock both held and watched is read once.
    facts = symbol_facts_bulk(wanted + [s for s in watched if s not in wanted],
                              resolve=resolve, filings_for=filings_for)

    for h in holdings:
        if not isinstance(h, dict):
            continue
        sym = _sym(h.get("symbol"))
        qty = _num(h.get("qty"))
        if not sym or qty is None or qty <= 0:
            continue
        f = facts.get(sym) or {}
        if f.get("error") or f.get("price") is None:
            missing.append({"symbol": sym, "reason": f.get("error") or "no price"})
            continue

        price, prev = f["price"], f["prev_close"]
        value = round(qty * price, 2)
        avg = _num(h.get("avg_price"))
        # Bought in the session being reported: the move from the previous
        # close up to the buy price happened before this reader owned the
        # stock, so their day starts at what they paid. Counting from the
        # close would credit them with a gain they never had.
        session = f.get("data_date") or now.astimezone(IST).date().isoformat()
        bought = str(h.get("buy_date") or "")[:10]
        day_from = avg if (bought and avg and bought >= session) else prev
        day_change = round(qty * (price - day_from), 2) if day_from is not None else None
        cost = round(qty * avg, 2) if avg else None

        rows.append({
            "symbol": sym, "qty": qty, "price": price, "prev_close": prev,
            "value": value,
            "day_change": day_change,
            "day_change_pct": f.get("day_change_pct"),
            "cost": cost,
            "pnl": round(value - cost, 2) if cost else None,
            "pnl_pct": round(100 * (value - cost) / cost, 2) if cost else None,
            "observations": f.get("observations") or [],
            "filings": f.get("filings") or [],
        })

    total_value = round(sum(r["value"] for r in rows), 2)
    day_change = round(sum(r["day_change"] or 0 for r in rows), 2)
    costed = [r for r in rows if r["cost"]]
    total_cost = round(sum(r["cost"] for r in costed), 2) if costed else None
    costed_value = round(sum(r["value"] for r in costed), 2) if costed else None
    opening_value = total_value - day_change

    # Movers by rupee contribution. Ties broken by percent so the list is
    # stable rather than dependent on dict ordering.
    by_rupees = sorted([r for r in rows if r["day_change"] is not None],
                       key=lambda r: (r["day_change"], r["day_change_pct"] or 0),
                       reverse=True)
    up = [r for r in by_rupees if r["day_change"] > 0][:movers]
    down = [r for r in by_rupees if r["day_change"] < 0][-movers:][::-1]

    # Events worth a reader's attention, most important first. A filing on a
    # position worth ₹5,000 and one on a position worth ₹5,00,000 are not the
    # same news, so weight ties by what is actually at stake.
    order = {"critical": 4, "high": 3, "medium": 2, "low": 1, "routine": 0}
    events = []
    for r in rows:
        for fil in r["filings"]:
            events.append({
                "symbol": r["symbol"],
                "category": fil.get("category"),
                "importance": fil.get("importance"),
                "headline": fil.get("headline"),
                "pdf": fil.get("pdf"),
                "value": r["value"],
            })
    events.sort(key=lambda e: (order.get(e.get("importance"), 0), e.get("value") or 0),
                reverse=True)

    notes = []
    for r in rows:
        for line in r["observations"]:
            notes.append({"symbol": r["symbol"], "line": line, "value": r["value"]})
    notes.sort(key=lambda n: n["value"], reverse=True)

    # Dated by the market, not by the clock. On a holiday every frame still
    # ends on the last trading session, so the digest is stamped with that —
    # which is also what stops the daily job mailing the same closes twice.
    dates = [f.get("data_date") for f in facts.values() if f.get("data_date")]
    data_date = max(dates) if dates else None

    return {
        "date": data_date or now.date().isoformat(),
        "data_date": data_date,
        "generated_at": now.isoformat(timespec="seconds"),
        "holdings_counted": len(rows),
        "totals": {
            "value": total_value,
            "day_change": day_change,
            "day_change_pct": (round(100 * day_change / opening_value, 2)
                               if opening_value else None),
            "cost": total_cost,
            "costed_value": costed_value,
            "costed_count": len(costed),
            "pnl": round(costed_value - total_cost, 2) if total_cost else None,
            "pnl_pct": (round(100 * (costed_value - total_cost) / total_cost, 2)
                        if total_cost else None),
        },
        "index_change_pct": _num(index_pct),
        "movers": {"up": up, "down": down},
        "events": events[:8],
        "observations": notes[:8],
        "rows": sorted(rows, key=lambda r: r["value"], reverse=True),
        "missing": missing,
        "watchlist": watchlist_section(watched, facts, held=[r["symbol"] for r in rows]),
    }


def is_worth_sending(digest: dict, *, min_move_pct: float = 0.0) -> bool:
    """Whether this digest earns its place in an inbox.

    A daily email that says nothing is how a subscription becomes spam and how
    a sender's reputation goes. With min_move_pct at 0 everything sends, which
    is the right default while there is a person deciding; raise it and a flat
    day with no filings and no observations stays unsent.
    """
    if not digest or not digest.get("holdings_counted"):
        return False
    if digest.get("events") or digest.get("observations") or digest.get("watchlist"):
        return True
    move = abs(_num(digest.get("totals", {}).get("day_change_pct")) or 0)
    return move >= min_move_pct
