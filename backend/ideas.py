"""
Altaha Screener — Idea Selection

WHAT THIS LAYER IS FOR
----------------------
The scanner answers "which stocks score well". That is not the same question as
"which stocks are worth putting on a list today", and the gap between the two is
where every complaint about this tab came from. A stock can be a textbook
momentum breakout and still be a bad idea this week because the index is under
its 50-day average, its sector is the worst-performing on the exchange, and it
filed a USFDA import alert on Tuesday. The engine could see none of that.

So this module is a selection and evidence layer over the scan payload. It adds
no new scanning cost — it reads feeds the rest of the app already maintains —
and it turns a fit ranking into an auditable case:

  1. SETUP FIT          how well the chart and the filings match the archetype
  2. ENGINE COMPOSITE   the underlying 0-100 score
  3. SECTOR OUTLOOK     where the stock's industry sits against the Nifty 50,
                        from real sector-index relative strength (sectors.py)
  4. MARKET REGIME      the index against its own 50- and 200-day averages
  5. CATALYST           exchange filings and press coverage inside the horizon,
                        with adverse filings marked adverse rather than counted
                        as "news"
  6. LIQUIDITY          what you would actually face getting in and out
  7. TRACK RECORD       what this archetype has actually delivered, measured by
                        the tracker, and only once enough ideas have closed

Every one of those becomes a line in the row's evidence ledger — inputs, weight,
points — in the same style as the screener's audit trail. Nothing is asserted
without the number behind it, and any layer whose feed is unavailable scores
neutral and says so instead of silently pretending it agreed.

WHAT IS DELIBERATELY DIFFERENT PER HORIZON
------------------------------------------
Short and medium term are not the same question with a different holding period,
so they are not scored with the same weights.

  · SHORT  weights regime and fresh catalysts heavily, because a breakout
           depends on the tape and decays in days. News older than about three
           days is not a catalyst for it.
  · MEDIUM weights the business, the sector trend and the archetype's measured
           record, and deliberately ignores two-day news noise. Its catalysts
           are results, orders and capacity — things that change the earnings
           base, not the week's sentiment.

WHAT IT STILL WILL NOT DO
-------------------------
Pad the list. Fewer rows than the limit is the honest answer when fewer names
qualify, and a conviction floor means a bad week returns a short list rather
than a full one built from the least-bad names available.
"""

import datetime as dt
import re
import math
import time
import os
import threading
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeout

try:
    import dhan_source as dhan
except Exception:
    dhan = None

try:
    import tracker
except Exception:
    tracker = None

try:
    import announcements as ann
except Exception:
    ann = None

try:
    import sectors as sector_mom
except Exception:
    sector_mom = None

try:
    import market_news
except Exception:
    market_news = None

try:
    import news_feed
except Exception:
    news_feed = None

try:
    import archetypes as A
except Exception:
    A = None

try:
    import wow_orders
except Exception:
    wow_orders = None

try:
    import concalls
except Exception:
    concalls = None

try:
    from data_source import resolve as _resolve
except Exception:
    _resolve = None

try:
    import leaders
except Exception:
    leaders = None

# Money Flow (money_flow.py): each sector's FPI flow, rotation and breadth as
# one score. Read here for two things and nothing else. It is printed beside a
# pick as its sector's tailwind, and, only when IDEAS_MONEYFLOW_CAPS=on, it
# decides how many names a list may take from one sector. It moves no rank and
# no conviction: every weight in this file is what it was.
try:
    import money_flow
except Exception:
    money_flow = None

try:
    import policy_brief
except Exception:
    policy_brief = None

try:
    import results_calendar
except Exception:
    results_calendar = None

try:
    import deals
except Exception:
    deals = None

try:
    import tape_ideas
except Exception:
    tape_ideas = None

try:
    import forensic_trap
except Exception:
    forensic_trap = None

try:
    import watchlist_quotes
except Exception:
    watchlist_quotes = None

BENCHMARK = os.environ.get("INDEX_PROXY", "NIFTYBEES").strip().upper()

SECTOR_CAP = int(os.environ.get("IDEAS_SECTOR_CAP", "3") or 3)
STALE_DAYS = int(os.environ.get("IDEAS_STALE_DAYS", "3") or 3)

# An adverse filing at this importance or above removes the name from the list
# outright rather than costing it points. A live USFDA import alert or a SEBI
# adjudication order is not a breakout with a caveat — it is a different
# situation, and ranking it third with a red box under it still puts it on a
# list headed "ideas".
HARD_EXCLUDE_ADVERSE = {"critical", "high"}

# Rows scoring below this are not shown. The point of a conviction score is
# that it can say no; without a floor it only ever reorders the same list.
MIN_CONVICTION = float(os.environ.get("IDEAS_MIN_CONVICTION", "45") or 45)

HORIZONS = {
    "short": {
        "keys": ["momentum_breakout", "institutional_accumulation"],
        "label": "Short-term setups",
        "note": ("Setups whose premise plays out in weeks to a few months: strong trends with "
                 "volume behind them, and accumulation footprints that haven't fully moved yet. "
                 "These decay fastest, so re-scan often."),
        # Weights sum to 100. Regime and fresh catalysts matter most here.
        "weights": {"fit": 32, "composite": 10, "sector": 14, "regime": 12,
                    "catalyst": 17, "liquidity": 8, "record": 7},
        "news_hours": 72,            # older than this is not a short-term catalyst
        "stale_penalty_per_day": 3.0,
        "max_stale_penalty": 18.0,
        "catalyst_categories": None,  # everything counts
        "horizon_note": ("Scored for the next few weeks: the market regime and any filing in the "
                         "last three days carry real weight, because a breakout that has to fight "
                         "the index usually loses."),
    },
    "medium": {
        "keys": ["quality_at_discount", "turnaround"],
        "label": "Medium-term setups",
        "note": ("Setups whose premise needs quarters, not weeks: quality businesses in a "
                 "drawdown, and companies whose fundamentals are inflecting. Judged mainly on "
                 "filings, so re-check after each results season."),
        # The business and its industry matter; this week's tape does not.
        "weights": {"fit": 30, "composite": 18, "sector": 16, "regime": 4,
                    "catalyst": 12, "liquidity": 8, "record": 12},
        "news_hours": 24 * 21,       # a quarter's worth of structural news
        "stale_penalty_per_day": 0.6,
        "max_stale_penalty": 6.0,
        # Only filings that change the earnings base count over quarters.
        "catalyst_categories": {"Results", "Order win", "M&A", "Capacity / capex",
                                "Credit rating", "Buyback", "Fundraise",
                                "Regulatory action", "Pledge"},
        "horizon_note": ("Scored for the next few quarters: what the business earns and where its "
                         "industry is heading dominate, and a quiet news week counts against "
                         "nothing. Re-check after each results season."),
    },
}

# Archetypes that depend on trend continuation. These are the ones that fail
# disproportionately when the index itself is under its 50-day average.
TREND_DEPENDENT = {"momentum_breakout", "institutional_accumulation"}

# A filing is not automatically good news. Counting a penalty order as a
# "catalyst" was the single most misleading thing this tab could do.
FILING_DIRECTION = {
    "Order win": "supportive",
    "Buyback": "supportive",
    "Capacity / capex": "supportive",
    "Bonus / Split": "supportive",
    "Dividend": "supportive",
    "Regulatory action": "adverse",
    "Pledge": "adverse",
    # Genuinely ambiguous without reading the document. Flagged as an event,
    # never scored as support.
    "Results": "event",
    "M&A": "event",
    "Fundraise": "event",
    "Credit rating": "event",
    "Management change": "event",
    "Board meeting": "event",
}

_regime_cache = {"day": None, "value": None}
_sector_cache = {"at": None, "value": None}

# ---------------------------------------------------------------------------
# Feed deadlines
#
# Every overlay this module reads is optional by design — the `layers` block at
# the bottom of select() already scores a missing feed as neutral and says so
# in the notes. But "missing" was only ever tested by exception. A feed that
# raises was handled; a feed that HANGS was not, and it holds the whole request
# open behind it.
#
# That is what /ideas was doing. sector_outlook() bulk-downloads twelve index
# symbols and market_regime() pulls a year of index history; both are cached,
# but a process that has just been deployed has neither, and on half a CPU the
# first request after a restart pays for all of it in series. From the browser
# that is indistinguishable from an engine that is down — which is exactly what
# the page reported.
#
# So the deadline is explicit. A feed that answers in time is used; a feed that
# does not is treated as unavailable AND LEFT RUNNING, so the work it has
# already started fills the cache for the request a few seconds behind this
# one. Nothing is wasted and nothing is waited on twice.
IDEAS_FEED_DEADLINE = float(os.environ.get("IDEAS_FEED_DEADLINE", "6") or 6)

_feed_pool = ThreadPoolExecutor(max_workers=3, thread_name_prefix="altaha-ideas-feed")
_feed_inflight = {}
_feed_lock = threading.Lock()


def _soft(label, fn, default, seconds=None):
    """
    fn(), or `default` if it has not answered within the deadline.

    Returns (value, ok). ok=False means the caller should treat the feed as
    unavailable — the same state an exception would have produced, which the
    scoring already knows how to handle.

    A call that overruns is not cancelled and not repeated: the next request
    for the same label joins the future already in flight rather than starting
    a second copy of a slow download.
    """
    with _feed_lock:
        fut = _feed_inflight.get(label)
        if fut is None or fut.done():
            fut = _feed_pool.submit(fn)
            _feed_inflight[label] = fut
    try:
        return fut.result(timeout=IDEAS_FEED_DEADLINE if seconds is None else seconds), True
    except FuturesTimeout:
        return default, False
    except Exception:
        return default, False


# ---------------------------------------------------------------------------
# Liquidity tiers — label, never delete
# ---------------------------------------------------------------------------

def liquidity_tier(turnover_cr):
    """
    Turnover in crores -> (tier, one-line consequence).

    The old pipeline deleted anything under ~2 crore. Deleting hides the
    engine's reach; labelling shows it and still warns. The warning matters:
    names trading under a crore a day are where operator-driven moves live, and
    surfacing them without a flag is how a credibility tool becomes a liability.
    """
    if turnover_cr is None:
        return "unknown", "Turnover unknown. Treat position size with caution."
    try:
        t = float(turnover_cr)
    except (TypeError, ValueError):
        return "unknown", "Turnover unknown. Treat position size with caution."
    if t >= 10:
        return "liquid", "Trades freely, so entry and exit costs are small."
    if t >= 2:
        return "moderate", "Reasonable depth, but large orders will move the price."
    if t >= 0.5:
        return "thin", "Thin. Expect slippage; a full exit may take several days."
    return "untradeable", ("Barely trades. Wide spreads and a real chance you cannot exit "
                           "at anything near the screen price.")


TIER_RANK = {"liquid": 0, "moderate": 1, "thin": 2, "untradeable": 3, "unknown": 2}
TIER_QUALITY = {"liquid": 1.0, "moderate": 0.72, "thin": 0.3,
                "untradeable": 0.05, "unknown": 0.4}


# ---------------------------------------------------------------------------
# Market regime
# ---------------------------------------------------------------------------

def _index_frame(days=420):
    """
    Daily bars for the index proxy, from whichever feed answers.

    420 calendar days (~285 NSE trading sessions) ensures the 200-day moving
    average is always computable when Dhan serves the bars (260 calendar days
    was only ~175 sessions, leaving `ma200` permanently None).
    """
    try:
        if dhan is not None and dhan.configured():
            df = dhan.daily_ohlcv(BENCHMARK, days=days)
            if df is not None and len(df) > 60:
                return df, "Dhan"
    except Exception:
        pass
    if _resolve is None:
        return None, None
    for sym in (BENCHMARK, "^NSEI"):
        try:
            _s, _t, hist = _resolve(sym)
            if hist is not None and len(hist) > 60:
                return hist, "daily feed"
        except Exception:
            continue
    return None, None


def market_regime():
    """
    {'ok', 'pct_vs_50dma', 'pct_vs_200dma', 'change_5d_pct', 'label', 'stance'}
    or None when neither feed can answer. One fetch a day, cached.
    """
    today = dt.date.today().isoformat()
    if _regime_cache["day"] == today and _regime_cache["value"] is not None:
        return _regime_cache["value"]
    out = None
    try:
        df, src = _index_frame()
        if df is not None:
            close = df["Close"].dropna()
            if len(close) > 60:
                last = float(close.iloc[-1])
                ma50 = float(close.rolling(50).mean().iloc[-1])
                pct = (last - ma50) / ma50 * 100 if ma50 else 0.0
                ma200 = None
                if len(close) >= 200:
                    m = float(close.rolling(200).mean().iloc[-1])
                    ma200 = (last - m) / m * 100 if m else None
                chg5 = None
                if len(close) > 6:
                    prev = float(close.iloc[-6])
                    chg5 = (last - prev) / prev * 100 if prev else None

                if pct >= 2:
                    stance = "Tailwind"
                    label = ("Index comfortably above its 50-day average: trend setups have "
                             "tailwind.")
                elif pct >= 0:
                    stance = "Mixed"
                    label = "Index just above its 50-day average: mixed, not yet hostile."
                elif pct >= -3:
                    stance = "Headwind"
                    label = ("Index below its 50-day average. Trend setups fail more often here, "
                             "so momentum ideas are shown with a warning.")
                else:
                    stance = "Hostile"
                    label = ("Index well below its 50-day average. Breakouts fail at a much higher "
                             "rate in this regime; short-term ideas are suppressed.")
                if pct >= 0 and (ma200 is None or ma200 >= 0):
                    t_light = "green"
                    t_label = "Risk-On · Full Conviction"
                    t_note = ("Nifty is above its 50- and 200-day averages — normal position sizing."
                              if ma200 is not None else
                              "Nifty is above its 50-day average — normal position sizing.")
                elif (ma200 is not None and ma200 < 0) or pct < -3:
                    t_light = "red"
                    t_label = "Defensive · Capital Preservation"
                    t_note = "Nifty is below its 200-day average or extended down — keep size small and stay selective."
                else:
                    t_light = "amber"
                    t_label = "Selective · Half Size"
                    t_note = "Nifty is below its 50-day average while holding the 200-day — prefer high-conviction setups at reduced size."
                out = {
                    "ok": pct >= 0,
                    "stance": stance,
                    "traffic_light": t_light,
                    "traffic_label": t_label,
                    "sizing_note": t_note,
                    "pct_vs_50dma": round(pct, 2),
                    "pct_vs_200dma": round(ma200, 2) if ma200 is not None else None,
                    "change_5d_pct": round(chg5, 2) if chg5 is not None else None,
                    "index20": {str(close.index[i])[:10]: round((float(close.iloc[i])/float(close.iloc[i-20])-1)*100, 2)
                                for i in (-2, -1) if float(close.iloc[i-20]) > 0},
                    "label": label,
                    "benchmark": BENCHMARK,
                    "source": src,
                }
    except Exception:
        out = None
    _regime_cache["day"] = today
    _regime_cache["value"] = out
    return out


def _regime_quality(regime, setup_key):
    """0..1 for the regime component, plus the sentence explaining it."""
    if not regime:
        return 0.6, "Index trend unavailable, so this factor scored neutral rather than assumed."
    pct = regime.get("pct_vs_50dma")
    if setup_key not in TREND_DEPENDENT:
        # A quality business in a drawdown does not need the index's permission,
        # but a falling market still drags valuations, so it is not ignored.
        q = 0.75 if (pct or 0) >= 0 else 0.55
        return q, (f"Index {pct:+.1f}% vs its 50-day average. This setup's premise is the "
                   "business, not the tape, so the regime is weighted lightly.")
    if pct is None:
        return 0.6, "Index trend unavailable."
    if pct >= 2:
        return 1.0, f"Index {pct:+.1f}% above its 50-day average: trend continuation has tailwind."
    if pct >= 0:
        return 0.78, f"Index {pct:+.1f}% above its 50-day average: workable, not strong."
    if pct >= -3:
        return 0.42, f"Index {pct:+.1f}% below its 50-day average. Breakouts fail more often here."
    return 0.15, (f"Index {pct:+.1f}% below its 50-day average, the worst regime for this setup, "
                  "and scored as such.")


# ---------------------------------------------------------------------------
# Sector outlook
# ---------------------------------------------------------------------------

# How much a sector state is worth, per horizon. A sector that is behind the
# index but closing the gap is a better medium-term home than a short-term one.
SECTOR_QUALITY = {
    "short":  {"Leading": 1.0, "Weakening": 0.55, "Improving": 0.68, "Lagging": 0.25},
    "medium": {"Leading": 0.92, "Weakening": 0.5, "Improving": 0.85, "Lagging": 0.3},
}


def sector_tailwind(symbol):
    """The stock's sector on Money Flow, or None. Never raises: a feed that
    is missing is a row without the line, not a list that fails."""
    if money_flow is None:
        return None
    try:
        return money_flow.tailwind(symbol)
    except Exception:
        return None


def sector_cap_for(symbol, default):
    """How many names a list may take from this stock's sector: `default`,
    unless the money-flow caps are switched on (money_flow.sector_cap)."""
    if money_flow is None:
        return default
    try:
        return int(money_flow.sector_cap(symbol, default))
    except Exception:
        return default


def money_flow_caps():
    """What the payload says about those caps, so the page can state them."""
    if money_flow is None:
        return {"on": False}
    try:
        return money_flow.caps_note()
    except Exception:
        return {"on": False}


def sector_outlook():
    """
    {canonical sector name: momentum row} from sectors.py, or {} when the
    sector indices cannot be reached. Cached inside sectors.py for six hours.
    """
    if sector_mom is None:
        return {}
    now = dt.datetime.now()
    if (_sector_cache["at"] and _sector_cache["value"] is not None
            and (now - _sector_cache["at"]).total_seconds() < 1800):
        return _sector_cache["value"]
    try:
        data = sector_mom.by_sector()
    except Exception:
        data = {}
    _sector_cache["at"] = now
    _sector_cache["value"] = data or {}
    return _sector_cache["value"]


def _sector_row(outlook, sector_name):
    """Match a yfinance sector label onto the sector-index table."""
    if not outlook or not sector_name:
        return None
    if sector_name in outlook:
        return outlook[sector_name]
    if sector_mom is not None:
        try:
            canon = sector_mom.normalise(sector_name)
            if canon and canon in outlook:
                return outlook[canon]
        except Exception:
            pass
    low = str(sector_name).strip().lower()
    for k, v in outlook.items():
        if k.strip().lower() == low:
            return v
    return None


def _sector_quality(row, horizon):
    if not row:
        return 0.55, "No sector index maps to this name. Scored neutral, not assumed."
    state = row.get("state") or "Unrated"
    q = SECTOR_QUALITY.get(horizon, SECTOR_QUALITY["short"]).get(state, 0.55)
    rel3 = (row.get("relative") or {}).get("3M")
    above = row.get("above_200dma_pct")
    bits = [f"{row.get('index_name') or 'Sector index'} is {state.lower()}"]
    if rel3 is not None:
        bits.append(f"{rel3:+.1f}% vs the Nifty 50 over 3 months")
    if above is not None:
        bits.append(f"{above:+.1f}% vs its own 200-day average")
    return q, "; ".join(bits) + "."


# ---------------------------------------------------------------------------
# News and filings
# ---------------------------------------------------------------------------

def _news_index(hours):
    """
    Build {SYMBOL: [story, ...]} once per request instead of once per row.

    market_news.feed() clusters the whole store on every call, so asking it
    fifteen times — once per idea — did fifteen times the work to answer the
    same question. One pass, indexed.
    """
    idx, headlines = {}, []
    if market_news is not None:
        try:
            data = market_news.feed(limit=200, sort="latest")
            for c in data.get("clusters") or []:
                lead = c.get("lead") or {}
                story = {
                    "title": lead.get("title"),
                    "source": lead.get("source"),
                    "url": lead.get("url"),
                    "when": lead.get("when_iso") or c.get("newest_iso"),
                    "outlets": c.get("corroboration"),
                    "themes": c.get("themes") or lead.get("themes") or [],
                    "speculative": bool(lead.get("speculative")),
                    "kind": "press",
                }
                for sym in (c.get("symbols") or lead.get("symbols") or []):
                    idx.setdefault(sym.upper(), []).append(story)
                if not (c.get("symbols") or lead.get("symbols")):
                    headlines.append(story)      # market-wide, not company news
        except Exception:
            pass
    if news_feed is not None:
        try:
            for r in news_feed.feed(limit=200, max_age_hours=max(24, hours)) or []:
                title = (r.get("title") or r.get("headline") or "").strip() or None
                story = {
                    "title": title, "source": r.get("source"),
                    "url": r.get("url"),
                    "when": r.get("published") or r.get("when_iso"),
                    "age_minutes": r.get("age_minutes"),
                    "outlets": 1, "themes": [], "kind": "press",
                }
                for sym in (r.get("symbols") or []):
                    idx.setdefault(sym.upper(), []).append(story)
        except Exception:
            pass
    return idx, headlines[:8]


def _filing_for(symbol, hours, allowed_categories):
    if ann is None or not symbol:
        return None
    try:
        t = ann.tag(symbol, minutes=int(hours * 60))
    except Exception:
        return None
    if not t:
        return None
    cat = t.get("category")
    if allowed_categories and cat not in allowed_categories:
        return None
    t["direction"] = FILING_DIRECTION.get(cat, "event")
    return t


# Filing importance -> how much support it is worth, when the filing is one
# whose direction is actually favourable.
_FILING_SUPPORT = {"critical": 1.0, "high": 0.85, "medium": 0.6, "low": 0.35, "routine": 0.1}


def _catalyst_quality(filing, stories, hours):
    """
    0..1 for the catalyst component, plus the sentence and any adverse flag.

    Absence of news scores 0.35, not 0. A quiet name is not a bad idea — it is
    an idea with one fewer piece of evidence, and penalising silence would tilt
    the whole list towards whatever happened to be in the papers.
    """
    fresh = []
    for s in stories or []:
        age = s.get("age_minutes")
        if age is not None and age > hours * 60:
            continue
        fresh.append(s)
    fresh = fresh[:4]

    if filing and filing.get("direction") == "adverse":
        return (0.05,
                f"Adverse filing ({filing.get('category')}): {filing.get('line')}. "
                "Scored against this idea, not for it.",
                fresh, True)

    if filing and filing.get("direction") == "supportive":
        q = _FILING_SUPPORT.get(filing.get("importance"), 0.5)
        return (q, f"{filing.get('category')} filed with the exchange: {filing.get('line')}.",
                fresh, False)

    if filing:      # an "event": real, dated, but direction unknown from the tag
        q = 0.5 * _FILING_SUPPORT.get(filing.get("importance"), 0.5) + 0.25
        return (q, (f"{filing.get('category')} filed with the exchange: {filing.get('line')}. "
                    "A dated event inside the horizon; the direction is not readable from the "
                    "filing header, so it is scored as an event, not as support."),
                fresh, False)

    if fresh:
        outlets = max((s.get("outlets") or 1) for s in fresh)
        speculative = all(s.get("speculative") for s in fresh)
        q = 0.45 + min(outlets, 4) * 0.06
        if speculative:
            q -= 0.15
        note = (f"{len(fresh)} press item{'s' if len(fresh) > 1 else ''} inside the window, "
                f"carried by up to {outlets} outlet{'s' if outlets > 1 else ''}"
                + (", all of it speculative wording." if speculative else "."))
        return max(0.0, min(q, 0.8)), note, fresh, False

    return 0.35, "No filing or press inside the window: a quiet name, which is neutral.", [], False


# ---------------------------------------------------------------------------
# Track record
# ---------------------------------------------------------------------------

def _record_quality(detail, setup_key):
    d = (detail or {}).get(setup_key)
    if not d or not d.get("reliable"):
        n = (d or {}).get("ideas", 0)
        return 0.5, (f"Only {n} closed idea{'s' if n != 1 else ''} for this archetype so far. "
                     "That is not enough to say anything, so this factor scored neutral.")
    a = d["avg_alpha_pct"]
    q = max(0.0, min(1.0, (a + 5.0) / 10.0))
    return q, (f"This archetype has averaged {a:+.2f}% alpha over the index across "
               f"{d['ideas']} closed ideas.")


# ---------------------------------------------------------------------------
# Staleness
# ---------------------------------------------------------------------------

def _scan_datetime(scanned_at):
    if not scanned_at:
        return None
    head = str(scanned_at).split(" (")[0].strip()
    for fmt in ("%d %b %Y, %H:%M", "%d %b %Y"):
        try:
            return dt.datetime.strptime(head, fmt)
        except Exception:
            continue
    return None


def _staleness(scanned_at):
    """Ideas carry a date. A momentum idea nine days old is a different object
    from a fresh one, and the old UI showed them identically."""
    d = _scan_datetime(scanned_at)
    if d is None:
        return None
    age_hours = (dt.datetime.now() - d).total_seconds() / 3600.0
    age = int(age_hours // 24)
    if age <= 0:
        return {"days": 0, "hours": round(age_hours, 1), "warn": False,
                "text": f"Scanned {int(age_hours)}h ago." if age_hours >= 1 else "Scanned just now."}
    if age <= STALE_DAYS:
        return {"days": age, "hours": round(age_hours, 1), "warn": False,
                "text": f"Scanned {age} day{'s' if age > 1 else ''} ago."}
    return {"days": age, "hours": round(age_hours, 1), "warn": True,
            "text": (f"Scanned {age} days ago. Short-term setups decay in days, so "
                     "re-run the universe scan before acting on these.")}


# ---------------------------------------------------------------------------
# Selection
# ---------------------------------------------------------------------------

def _band(score):
    if score >= 70:
        return "High", "Several independent lines of evidence agree."
    if score >= 58:
        return "Moderate", "The setup is there; at least one supporting factor is missing."
    return "Speculative", "Thin evidence. Size accordingly, or wait for confirmation."


def _fit_of(row):
    """Explicit None checks. `fit or composite` silently swapped in the
    composite whenever an archetype scored a genuine zero."""
    for key in ("setup_fit", "composite"):
        v = row.get(key)
        if v is not None:
            try:
                return float(v)
            except (TypeError, ValueError):
                continue
    return 0.0


def _sector_brief(r):
    return {"sector": r.get("sector"), "index_name": r.get("index_name"),
            "state": r.get("state"), "why": r.get("state_why"),
            "rel_3m": (r.get("relative") or {}).get("3M"),
            "rel_1m": (r.get("relative") or {}).get("1M"),
            "above_200dma_pct": r.get("above_200dma_pct")}


def _leaders_laggards(outlook):
    """
    Top and bottom sectors by 3-month relative strength.

    The two lists must not overlap. Taking a fixed four from each end of a
    short list printed the same sector as both a leader and a laggard, which
    reads as a bug even when the numbers behind it are right.
    """
    rows = [r for r in (outlook or {}).values()
            if (r.get("relative") or {}).get("3M") is not None]
    rows.sort(key=lambda r: r["relative"]["3M"], reverse=True)
    n = min(4, len(rows) // 2)
    if not n:
        return ([_sector_brief(r) for r in rows], [], len(rows))
    return ([_sector_brief(r) for r in rows[:n]],
            [_sector_brief(r) for r in rows[-n:][::-1]],
            len(rows))


def market_context(horizon: str = "short"):
    """
    The state of the market the ideas are being picked in: index regime,
    which sectors lead and lag, and the market-wide headlines that are not
    about any one company. Shown at the top of the Ideas tab, and served on
    its own so the tab can render the context before the scan payload has
    even been read.
    """
    # Same deadline as select(). This endpoint exists so the tab can show the
    # backdrop before a scan is even read; an endpoint that hangs defeats the
    # whole reason it was split out.
    outlook, _ok = _soft("sector_outlook", sector_outlook, {})
    leaders, laggards, measured = _leaders_laggards(outlook)
    (_idx, headlines), _ok = _soft(
        "news", lambda: _news_index(HORIZONS.get(horizon, HORIZONS["short"])["news_hours"]),
        ({}, []))
    regime, _ok = _soft("regime", market_regime, None)
    return {
        "regime": regime,
        "leaders": leaders,
        "laggards": laggards,
        "sectors_measured": measured,
        "headlines": headlines,
        "sector_method": ("Relative strength is the sector index return minus the Nifty 50 return "
                          "over the identical window. State compares 3-month relative strength "
                          "against 6-month, so a sector can be behind and still improving."),
    }


# ---------------------------------------------------------------------------
# The tested lists: Swing / This month, After results, Long-term compounders,
# and the setup lists
#
# leaders.py ranks every liquid stock in phase 1 of the scan and each analysed
# row carries the result. This is the layer that turns those ranks into a
# list: it removes names with a serious adverse filing, caps any one sector,
# writes the evidence in plain words and attaches the plan the test supports.
# It adds nothing to the score. The order on the page is the order the recipe
# gave, because that order is the thing that was measured.
# ---------------------------------------------------------------------------

PICK_SECTOR_CAP = int(os.environ.get("IDEAS_PICK_SECTOR_CAP", "4") or 4)
# How old a scan may be before a list warns that it is stale: about a quarter
# of each list's hold, and a day for a trade held a few days.
PICK_STALE_DAYS = {"month": 5, "results": 3, "long": 14,
                   "short": 2, "breakout": 2, "technical": 3, "quick": 1, "flow": 5, "emerging": 5}
PICK_STALE_DEFAULT = 5
# Horizon names that, on a scan from before the tested lists, meant the old
# short (weeks to a few months) archetype list.
_LEGACY_SHORT_NAMES = ("week", "momentum", "trade", "position")
# The long-term list used to drop, here, a pick with a Piotroski score under 4
# or a trailing loss, read from Yahoo and never tested. Since December 2026
# the long-term list's own gates in leaders.rank read the company's filings
# (an F-score of 5 or more, no loss over four quarters) and were replayed
# point in time, so that screen is gone.

# The mixes the three fundamental lists had before December 2026. A scan
# ranked then carries no breakdown, and its ledger is rebuilt from these so it
# still adds up to the score beside it until the next scan.
_EARLIER_MIX = {"month": {"dip21": 0.5, "high": 0.5},
                "long": {"m12": 1 / 3, "high": 1 / 3, "trend": 1 / 3},
                "results": {"reaction": 1.0}}

_EVIDENCE = (
    ("m12", "momentum_12m", "12-month return for its risk"),
    ("m6", "momentum_6m", "6-month return for its risk"),
    ("high", "near_high", "Closeness to the 52-week high"),
    ("trend", "steady_trend", "How steady the climb was"),
    ("calm", "calm", "Calm: low volatility"),
    ("dip", "dip", "Dip over the last five sessions"),
    ("dip21", "dip_month", "Dip over the last month"),
    ("reaction", "reaction", "Move on the day its results were priced"),
)

# What the chart and the tape say about a pick, in the reader's words. These
# are printed as facts and move no rank: research/signals_lab.py tried each of
# them as a gate or a tilt on the lists, and breakouts as lists of their own,
# and none earned a place (research/IDEAS-STUDY.md, "What did not earn a place").
CHART_NOTE = ("Facts about the chart, not reasons for the pick. Tested over ten years, none of "
              "these improved a list, so none of them changes a rank.")
_orders_cache = {"at": 0.0, "by_symbol": {}}
ORDER_LOOKBACK_DAYS = 45


def chart_facts(tech, facts=None, pattern=None, price=None):
    """Rows of (what, what it says) for a pick's Details, or []."""
    if not tech:
        return []
    out = []

    def num(v):
        return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
    b = tech.get("breakout")
    if b:
        ago = b.get("sessions_ago")
        when = "today" if ago == 0 else ("yesterday" if ago == 1 else f"{ago} sessions ago")
        vol = f", on {b['rel_volume']:.1f} times its usual volume" if num(b.get("rel_volume")) else ""
        out.append({"k": "Breakout", "v": f"Closed at a six-month high {when}{vol}, the first in over 20 sessions."})
    elif num(tech.get("below_60d_high_pct")):
        gap = tech["below_60d_high_pct"]
        out.append({"k": "Price", "v": ("At its 60-day high." if gap < 0.5 else
                                         f"{gap:.0f}% under its 60-day high.")})
    f = facts or {}
    above = []
    if num(tech.get("above_20d_pct")):
        above.append(("20", tech["above_20d_pct"] > 0))
    if num(price) and num(f.get("sma50")):
        above.append(("50", price > f["sma50"]))
    if num(price) and num(f.get("sma200")):
        above.append(("200", price > f["sma200"]))
    if above:
        over = [n for n, ok in above if ok]
        under = [n for n, ok in above if not ok]

        def join(xs):
            return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]
        text = (f"Above its {join(over)}-day average{'s' if len(over) > 1 else ''}" if over else "")
        if under:
            text += (", under" if text else "Under") + f" its {join(under)}-day"
            text += "" if over else f" average{'s' if len(under) > 1 else ''}"
        out.append({"k": "Averages", "v": text + "."})
    gauges = []
    if num(tech.get("rsi")):
        gauges.append(f"RSI {tech['rsi']:.0f}")
    if num(tech.get("macd_hist_pct")):
        side = "above" if tech["macd_hist_pct"] > 0 else "below"
        gauges.append(f"MACD {side} its signal line{' and rising' if tech.get('macd_rising') else ''}")
    if num(tech.get("adx")):
        gauges.append(f"ADX {tech['adx']:.0f}")
    if gauges:
        out.append({"k": "Indicators", "v": " · ".join(gauges) + "."})
    vol = []
    if num(tech.get("rel_volume")):
        vol.append(f"{tech['rel_volume']:.1f} times its usual volume in the last session")
    if num(tech.get("up_down_volume")):
        r = tech["up_down_volume"]
        vol.append(f"{r:.1f} times as much volume on rising days as on falling days over 50 sessions"
                   if r >= 1 else
                   f"more volume on falling days than rising days over 50 sessions ({r:.1f} to 1)")
    if vol:
        text = "; ".join(vol)
        out.append({"k": "Volume", "v": text[0].upper() + text[1:] + "."})
    if num(tech.get("squeeze")) and tech["squeeze"] <= 0.75:
        out.append({"k": "Range", "v": (f"Tightening: the last ten sessions moved {tech['squeeze'] * 100:.0f}% "
                                         "as much as the last sixty.")})
    if pattern and pattern.get("name"):
        status = str(pattern.get("status") or "").lower()
        text = f"{pattern['name']}, {status or 'seen'}"
        if status == "forming" and num(pattern.get("trigger")):
            away = pattern.get("distance_to_trigger_pct")
            text += f". It confirms on a close through \u20b9{pattern['trigger']:,.2f}"
            if num(away):
                text += f", {abs(away):.1f}% away"
        out.append({"k": "Pattern", "v": text + "."})
    return out


# ---- Live catalysts on the setup lists (December 2026) ---------------------
# A reader pointed out that RATNAVEER's and HFCL's moves came with news: an
# order, an earnings call that raised the outlook, a story in the press. The
# site reads all three as they arrive, but keeps no history of them, so they
# cannot be tested. They are shown beside a setup pick, and they move a pick
# up its own list; they never put a stock on a list or take one off.
CATALYST_LISTS = ("breakout", "technical", "quick", "flow", "emerging")
CONCALL_DAYS = 45         # only the current quarter's fresh earnings call is a live catalyst
CATALYST_NEWS_HOURS = 168 # a story older than a week is not a catalyst
CATALYST_ORDER_PCT = 1.0  # an order worth this share of the company's value or more
CATALYST_REORDER_MIN = 0.5  # press mentions alone (0.3) never jump a pick ahead of stronger charts

# Negative / crash / governance headlines must NEVER be scored as positive
# catalysts (checked on both headline text and URL slug so missing/truncated
# RSS titles like Mint crash URLs are caught reliably).
_ADVERSE_NEWS_RE = re.compile(
    r"(?i)\b("
    r"crash(?:ed|es|ing)?|plunge[ds]?|plunging|slump[ds]?|slumping|tumble[ds]?|tank[ds]?|"
    r"free[\s-]*fall|lower[\s-]*circuit|sell[\s-]*off|rout|"
    r"fraud|scam|default(?:s|ed)?|downgrade[ds]?|ban(?:ned)?|probe[ds]?|raid(?:s|ed)?|"
    r"penalty|penali[sz]ed|show[\s-]*cause|sebi[\s-]+(?:order|notice|ban|probe)|"
    r"insolvency|nclt|cirp|wilful[\s-]*defaulter|forensic[\s-]*audit|"
    r"resign(?:s|ed|ation)?|steps?[\s-]*down|"
    r"loss[\s-]+widens|profit[\s-]+(?:falls|drops|slumps|plunges|declines)|"
    r"misses[\s-]+estimates|weak[\s-]+results|disappoint(?:s|ing)|"
    r"import[\s-]*alert|warning[\s-]*letter|recall(?:s|ed)?|pledge[\s-]*invoked"
    r")\b"
)
_CRASH_NEWS_RE = re.compile(
    r"(?i)\b("
    r"crash(?:ed|es|ing)?|lower[\s-]*circuit|free[\s-]*fall|"
    r"fraud|scam|default(?:s|ed)?|wilful[\s-]*defaulter|forensic[\s-]*audit|"
    r"sebi[\s-]+(?:order|ban|debar)|insolvency|nclt|cirp|"
    r"auditor[\s-]+resign|resignation[\s-]+of[\s-]+(?:statutory[\s-]+)?auditor|"
    r"ed[\s-]+raid|import[\s-]*alert"
    r")\b"
)
_LISTICLE_NEWS_RE = re.compile(
    r"(?i)\b(top\s+\d+\s+stocks?\s+to\s+buy|stocks?\s+to\s+(?:buy|watch)\s+(?:today|in\s+202\d))\b"
)
_TRANSCRIPT_BOILERPLATE_RE = re.compile(
    r"(?i)\b(informed\s+the\s+exchange\s+about\s+transcript|transcript\s+of\s+(?:the\s+)?(?:analyst|investor|earnings|conference)|audio[/\s]+video\s+recording)\b"
)


def _story_blob(st) -> str:
    """Combined title and URL slug words for reliable sentiment checking."""
    title = str((st or {}).get("title") or "").strip()
    url = str((st or {}).get("url") or "").replace("-", " ").replace("_", " ").replace("/", " ")
    return f"{title} {url}".strip()


def _is_adverse_story(st) -> bool:
    blob = _story_blob(st)
    return bool(blob and _ADVERSE_NEWS_RE.search(blob))


def _crash_news_reason(stories, hours=72):
    """Return a short veto reason if fresh press reports a crash, lower circuit,
    fraud, default, insolvency, auditor resignation or regulatory ban."""
    cut = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=hours)
    for st in stories or ():
        when = str((st or {}).get("when") or "")
        if when:
            try:
                t = dt.datetime.fromisoformat(when.replace("Z", "+00:00"))
                if t.tzinfo is None:
                    t = t.replace(tzinfo=dt.timezone.utc)
                if t < cut:
                    continue
            except ValueError:
                pass
        blob = _story_blob(st)
        m = _CRASH_NEWS_RE.search(blob)
        if m:
            title = (st.get("title") or "").strip()
            return f"Adverse news ({title[:80]})" if title else f"Adverse news ({m.group(0).lower()})"
    return None


def _concall_for(symbol):
    """The company's newest earnings-call transcript read in the last
    CONCALL_DAYS, as {"date", "quarter", "headline", "weight", "said",
    "guidance_count"}, or None. "said" is a commitment management made on the
    call, quoted from the transcript (the brief checks quotes word for word);
    "weight" is how much the brief thought the call mattered."""
    if concalls is None or not symbol:
        return None
    try:
        rows = concalls.filed_since(symbol=str(symbol).upper(), limit=1)
    except Exception:
        return None
    if not rows:
        return None
    r = rows[0]
    if r.get("epoch") and time.time() - float(r["epoch"]) > CONCALL_DAYS * 86400:
        return None
    try:
        brief = concalls.briefs_for([r["pdf"]]).get(r["pdf"]) or {}
    except Exception:
        brief = {}
    dg = r.get("digest") or {}
    said = ((brief.get("commitments") or [{}])[0].get("said")
            or (dg.get("guidance") or [{}])[0].get("said"))
    return {"date": (r.get("at") or "")[:10] or None, "quarter": dg.get("quarter"),
            "headline": brief.get("headline") or r.get("headline"),
            "weight": brief.get("weight"), "guidance_count": dg.get("guidance_count"),
            "said": (said[:220] + "\u2026") if said and len(said) > 220 else said}


def _recent_news(stories, hours=CATALYST_NEWS_HOURS):
    """Positive/neutral titled stories from the last `hours`; rumours, blank
    titles and negative/crash headlines are excluded from positive catalysts."""
    cut = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=hours)
    out = []
    for st in stories or []:
        if st.get("speculative"):
            continue
        title = (st.get("title") or "").strip()
        if not title or _is_adverse_story(st):
            continue
        when = str(st.get("when") or "")
        try:
            t = dt.datetime.fromisoformat(when.replace("Z", "+00:00"))
            if t.tzinfo is None:
                t = t.replace(tzinfo=dt.timezone.utc)
        except ValueError:
            continue
        if t >= cut:
            out.append(st)
    return out


def _finite_num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return False
    return f == f and f not in (float("inf"), float("-inf"))


def catalysts(symbol, stories=None, order=None):
    """
    What has happened to a company lately that the chart cannot show:
    {"order", "concall", "news", "lines", "score"}, or None when there is
    nothing. `lines` are the facts in words; `score` only orders a list's
    picks among themselves (an order worth 1% or more of the company 1 to 3,
    a call the brief rated high or medium 1 or 0.5, a week's non-adverse
    company news 0.3). Routine un-summarized transcript notices and generic
    brokerage listicles carry 0 reordering weight.
    """
    order = order if order is not None else _order_for(symbol)
    call = _concall_for(symbol)
    news = _recent_news(stories)
    lines, score = [], 0.0
    if order and _finite_num(order.get("value_cr")):
        pct = order.get("pct_of_market_cap")
        lines.append(f"Order worth \u20b9{float(order['value_cr']):,.0f} crore"
                     + (f", {float(pct):.1f}% of its market value" if _finite_num(pct) else "")
                     + (f", disclosed {order['date']}" if order.get("date") else ""))
        if _finite_num(pct) and float(pct) >= CATALYST_ORDER_PCT:
            score += min(3.0, 1.0 + float(pct) / 5.0)
    if call:
        c_head = str(call.get("headline") or "")
        lines.append("Earnings call" + (f" ({call['quarter']})" if call.get("quarter") else "")
                     + (f" on {call['date']}" if call.get("date") else "")
                     + (f": {c_head}" if c_head else ""))
        if not _ADVERSE_NEWS_RE.search(c_head) and not re.search(r"(?i)\bdown\s+\d+(?:\.\d+)?%", c_head):
            score += {"high": 1.0, "medium": 0.5}.get(call.get("weight"), 0.0)
    if news:
        lead_title = str(news[0].get("title") or "").strip()
        if lead_title:
            lines.append(f"In the news: {lead_title}"
                         + (f" ({len(news)} stories this week)" if len(news) > 1 else ""))
            if not _LISTICLE_NEWS_RE.search(lead_title):
                score += 0.3
    if not lines:
        return None
    return {"order": order, "concall": call, "news": news[:3], "lines": lines[:3], "score": round(score, 2)}


def _order_for(symbol):
    """The largest order this company disclosed in the last few weeks, with
    its size against the company's market value, or None. Read from the order
    ledger (wow_orders), which reads the amount out of the filing itself."""
    if wow_orders is None or not symbol:
        return None
    now = time.time()
    if now - _orders_cache["at"] > 600:
        by = {}
        try:
            today = dt.date.today()
            for r in wow_orders.history(today - dt.timedelta(days=ORDER_LOOKBACK_DAYS), today) or []:
                sym = str(r.get("symbol") or "").upper()
                pct = r.get("pct_of_market_cap")
                if not sym or r.get("value_cr") is None:
                    continue
                cur = by.get(sym)
                if cur is None or (pct or 0) > (cur.get("pct_of_market_cap") or 0):
                    by[sym] = {"date": r.get("date"), "value_cr": r.get("value_cr"),
                               "pct_of_market_cap": pct, "headline": r.get("headline"),
                               "pdf": r.get("pdf"), "confident": bool(r.get("value_confident"))}
        except Exception:
            by = _orders_cache["by_symbol"]
        _orders_cache.update(at=now, by_symbol=by)
    return _orders_cache["by_symbol"].get(str(symbol).upper())


# ---- Policy brief, upcoming results, institutional bulk deals, story & risks ----
# All four are live facts read from modules the app already runs. None of them
# ever changes which stocks qualify on a tested list or reorders the three
# fundamental lists: they surface the real-world story and honest catches right
# beside each pick.

POLICY_LOOKBACK_DAYS = 14
UPCOMING_RESULTS_DAYS = 7
_policy_cache = {"at": 0.0, "by_symbol": {}}
_upcoming_cache = {"at": 0.0, "retry_at": 0.0, "by_symbol": {}}
_upcoming_busy = threading.Lock()
_deals_cache = {"at": 0.0, "retry_at": 0.0, "by_symbol": {}}
_deals_busy = threading.Lock()
_confluence_cache = {"key": None, "at": 0.0, "value": None}

_POLICY_IMP_RANK = {"high": 0, "medium": 1, "low": 2}


def _policy_for(symbol):
    """Most recent government/regulator circular (DGFT, RBI, SEBI, PIB) from
    the last POLICY_LOOKBACK_DAYS that directly names `symbol`, or None.
    Local JSON read only (zero network cost)."""
    if policy_brief is None or not symbol:
        return None
    now = time.time()
    if now - _policy_cache["at"] > 300:
        by = {}
        try:
            b = policy_brief.brief(days=POLICY_LOOKBACK_DAYS) or {}
            for item in b.get("items") or []:
                if item.get("impact") not in ("positive", "negative", "mixed"):
                    continue
                imp = _POLICY_IMP_RANK.get(item.get("importance"), 3)
                day = str(item.get("date") or item.get("first_seen") or "")
                for st in item.get("stocks") or []:
                    sym = str(st.get("symbol") or "").strip().upper()
                    if not sym:
                        continue
                    cand = {
                        "source": str(item.get("source") or ""),
                        "date": day[:10] or None,
                        "direction": str(st.get("direction") or "helped"),
                        "reason": str(st.get("reason") or "").strip()[:220],
                        "title": str(item.get("title") or "").strip()[:180],
                        "summary": str(item.get("summary") or "").strip()[:260],
                        "link": item.get("link"),
                        "importance": str(item.get("importance") or "low"),
                        "_sort": (imp, -(dt.date.fromisoformat(day[:10]).toordinal()
                                         if len(day) >= 10 else 0)),
                    }
                    cur = by.get(sym)
                    if cur is None or cand["_sort"] < cur["_sort"]:
                        by[sym] = cand
            cleaned = {k: {fk: fv for fk, fv in v.items() if fk != "_sort"}
                       for k, v in by.items()}
        except Exception:
            cleaned = _policy_cache["by_symbol"]
        _policy_cache.update(at=now, by_symbol=cleaned)
    return _policy_cache["by_symbol"].get(str(symbol).upper())


def _parse_upcoming_from_calendar(cal):
    """Extract {SYMBOL: upcoming_info} for meetings today..+UPCOMING_RESULTS_DAYS."""
    if not isinstance(cal, dict) or not cal.get("available"):
        return {}
    try:
        today = dt.date.fromisoformat(str(cal.get("today") or "")[:10])
    except ValueError:
        today = dt.date.today()
    out = {}
    for day_block in cal.get("days") or []:
        try:
            d = dt.date.fromisoformat(str(day_block.get("date") or "")[:10])
        except ValueError:
            continue
        gap = (d - today).days
        if gap < 0 or gap > UPCOMING_RESULTS_DAYS:
            continue
        for r in day_block.get("rows") or []:
            if r.get("status") not in ("today", "scheduled"):
                continue
            sym = str(r.get("symbol") or "").strip().upper()
            if not sym:
                continue
            cur = out.get(sym)
            if cur is None or gap < cur["days_away"]:
                out[sym] = {
                    "date": d.isoformat(),
                    "days_away": int(gap),
                    "status": str(r.get("status")),
                    "purpose": str(r.get("purpose") or "Financial Results")[:120],
                }
    return out


def _upcoming_results_index():
    """{SYMBOL: upcoming results info} from NSE's results calendar.
    Never blocks /ideas: returns cached data immediately and warms in a
    background thread when stale (skipped under pytest)."""
    if results_calendar is None:
        return {}
    now = time.time()
    if now - _upcoming_cache["at"] < 300 and _upcoming_cache["at"] > 0:
        return _upcoming_cache["by_symbol"]
    # Peek inside results_calendar's own cache if already warmed by /results/calendar.
    try:
        memo = getattr(results_calendar, "_memo", None) or {}
        if memo:
            latest = max(memo.values(), key=lambda x: x[0])
            if now - latest[0] < 600:
                parsed = _parse_upcoming_from_calendar(latest[1])
                _upcoming_cache.update(at=now, by_symbol=parsed)
                return parsed
    except Exception:
        pass
    if os.environ.get("PYTEST_CURRENT_TEST") or now < _upcoming_cache["retry_at"]:
        return _upcoming_cache["by_symbol"]
    if _upcoming_busy.acquire(blocking=False):
        def _warm():
            try:
                cal = results_calendar.calendar()
                parsed = _parse_upcoming_from_calendar(cal)
                if cal and cal.get("available"):
                    _upcoming_cache.update(at=time.time(), by_symbol=parsed, retry_at=0.0)
                else:
                    _upcoming_cache["retry_at"] = time.time() + 900
            except Exception:
                _upcoming_cache["retry_at"] = time.time() + 900
            finally:
                _upcoming_busy.release()
        threading.Thread(target=_warm, daemon=True, name="ideas-results-cal").start()
    return _upcoming_cache["by_symbol"]


def _upcoming_results_for(symbol, upcoming_idx=None, filing=None):
    """Upcoming results meeting within UPCOMING_RESULTS_DAYS, from NSE's event
    calendar or a recent BSE board-meeting filing mentioning results."""
    sym = str(symbol or "").strip().upper()
    if not sym:
        return None
    hit = (upcoming_idx or {}).get(sym)
    if hit:
        return hit
    if filing and filing.get("category") == "Board meeting":
        text = f"{filing.get('headline') or ''} {filing.get('line') or ''}".lower()
        if "result" in text or "financial" in text:
            return {"date": None, "days_away": None, "status": "scheduled",
                    "purpose": str(filing.get("headline") or "Board meeting for financial results")[:120]}
    return None


def _parse_deals_snapshot(snap):
    """Extract real non-prop netted bulk/block deals (>= ₹1 Cr net) by symbol."""
    if not isinstance(snap, dict) or not snap.get("rows") or deals is None:
        return {}
    out = {}
    try:
        for item in deals.net_by_symbol(snap["rows"], min_value_cr=1.0) or []:
            sym = str(item.get("symbol") or "").strip().upper()
            net_cr = item.get("net_cr")
            if not sym or not _finite_num(net_cr) or abs(float(net_cr)) < 1.0:
                continue
            buyers = item.get("top_buyers") or []
            sellers = item.get("top_sellers") or []
            if float(net_cr) > 0 and not buyers:
                continue
            if float(net_cr) < 0 and not sellers:
                continue
            top = buyers[0] if float(net_cr) > 0 else sellers[0]
            out[sym] = {
                "as_on": snap.get("as_on"),
                "side": "BUY" if float(net_cr) > 0 else "SELL",
                "net_cr": round(abs(float(net_cr)), 2),
                "block": bool(item.get("block")),
                "client": str(top.get("client") or "").strip()[:80] or None,
                "institutional": bool(top.get("institutional")),
                "reading": str(item.get("reading") or "")[:220],
            }
    except Exception:
        return {}
    return out


def _deals_index():
    """{SYMBOL: netted institutional bulk/block deal} from today's NSE disclosures.
    Never blocks /ideas: returns cached data and warms in the background."""
    if deals is None:
        return {}
    now = time.time()
    if now - _deals_cache["at"] < 300 and _deals_cache["at"] > 0:
        return _deals_cache["by_symbol"]
    try:
        dcache = getattr(deals, "_cache", None) or {}
        hit = dcache.get("today")
        if hit and now - hit[0] < 600 and hit[1]:
            parsed = _parse_deals_snapshot(hit[1])
            _deals_cache.update(at=now, by_symbol=parsed)
            return parsed
    except Exception:
        pass
    if os.environ.get("PYTEST_CURRENT_TEST") or now < _deals_cache["retry_at"]:
        return _deals_cache["by_symbol"]
    if _deals_busy.acquire(blocking=False):
        def _warm():
            try:
                snap = deals.today()
                if snap:
                    _deals_cache.update(at=time.time(), by_symbol=_parse_deals_snapshot(snap), retry_at=0.0)
                else:
                    _deals_cache["retry_at"] = time.time() + 900
            except Exception:
                _deals_cache["retry_at"] = time.time() + 900
            finally:
                _deals_busy.release()
        threading.Thread(target=_warm, daemon=True, name="ideas-deals").start()
    return _deals_cache["by_symbol"]


_mcap_cache = {"at": 0.0, "by_symbol": {}}
_trans_cache = {"at": 0.0, "by_symbol": {}}


def _mcap_profiles():
    """Cached {SYMBOL: issued_shares} from local merged profiles (0 network calls)."""
    if os.environ.get("PYTEST_CURRENT_TEST"):
        return _mcap_cache["by_symbol"]
    now = time.time()
    if now - _mcap_cache["at"] < 1800 and _mcap_cache["at"] > 0:
        return _mcap_cache["by_symbol"]
    by = {}
    try:
        import industry
        for sym, prof in (industry.lens_profiles() or {}).items():
            sh = (prof or {}).get("issued_shares")
            if _finite_num(sh) and float(sh) > 0:
                by[str(sym).strip().upper()] = float(sh)
    except Exception:
        by = _mcap_cache["by_symbol"]
    _mcap_cache.update(at=now, by_symbol=by)
    return by


def _mcap_cr_of(sym, row=None, fund_row=None):
    """Best-known market cap in ₹ crore for `sym`, or None."""
    for src in (row or {}, ((row or {}).get("leader") or {}).get("fundamentals") or {},
                fund_row or {}, ((fund_row or {}).get("leader") or {}).get("fundamentals") or {}):
        if not isinstance(src, dict):
            continue
        mc = src.get("market_cap_cr")
        if _finite_num(mc) and float(mc) > 0:
            return round(float(mc), 1)
        raw_mc = src.get("market_cap")
        if _finite_num(raw_mc) and float(raw_mc) > 1e7:
            return round(float(raw_mc) / 1e7, 1)
    px = (row or {}).get("price") or (fund_row or {}).get("price")
    sh = _mcap_profiles().get(str(sym or "").strip().upper())
    if _finite_num(px) and float(px) > 0 and _finite_num(sh) and float(sh) > 0:
        return round(float(px) * float(sh) / 1e7, 1)
    return None


def _is_oversized_cap(sym, row, max_mcap_cr, fund_row=None):
    """True when `max_mcap_cr` is active and `sym` exceeds the small/mid-cap
    ceiling (or is a high-turnover mega-cap with missing share-count metadata,
    or a bare numeric scrip code)."""
    if max_mcap_cr is None or not _finite_num(max_mcap_cr) or float(max_mcap_cr) <= 0:
        return False
    s = str(sym or "").strip().upper()
    if s.isdigit():
        return True
    cap_limit = float(max_mcap_cr)
    mc = _mcap_cr_of(s, row=row, fund_row=fund_row)
    if mc is not None:
        return mc > cap_limit
    # Fallback when share count is absent (e.g. MCX, POLICYBZR): >= ₹225 Cr/day
    # sustained 20-60d average turnover only occurs in large/mega-caps.
    turn = (row or {}).get("avg_turnover_cr")
    if turn is None:
        turn = (row or {}).get("turnover_20d_cr")
    if turn is None and isinstance(fund_row, dict):
        turn = fund_row.get("avg_turnover_cr")
    turn_ceiling = max(225.0, cap_limit * 0.0065)
    if _finite_num(turn) and float(turn) >= turn_ceiling:
        return True
    return False


def _transformation_for(symbol):
    """Recent capacity expansion / commercial production filing from transformation.py."""
    sym = str(symbol or "").strip().upper()
    if not sym or os.environ.get("PYTEST_CURRENT_TEST"):
        return _trans_cache["by_symbol"].get(sym)
    now = time.time()
    if now - _trans_cache["at"] > 600:
        by = {}
        try:
            import transformation
            feed = transformation.feed() or {}
            for r in (feed.get("rows") or ()):
                s = str(r.get("symbol") or "").strip().upper()
                if s:
                    by[s] = {"reason": r.get("reason") or "Expansion",
                             "detail": r.get("detail") or r.get("reason") or "",
                             "filed": r.get("filed"), "confirmed": True}
            for w in (feed.get("watch") or ()):
                s = str(w.get("symbol") or "").strip().upper()
                if s and s not in by:
                    by[s] = {"reason": w.get("reason") or "Expansion",
                             "detail": w.get("detail") or w.get("reason") or "",
                             "filed": w.get("filed"), "confirmed": False}
        except Exception:
            by = _trans_cache["by_symbol"]
        _trans_cache.update(at=now, by_symbol=by)
    return _trans_cache["by_symbol"].get(sym)


def _row_story(order=None, policy=None, deal=None, cat_bundle=None, results=None, transformation=None):
    """Single sharpest factual story hook for an Ideas Desk card, or None.
    Picks the highest-signal live catalyst so each row tells a real story."""
    if order and _finite_num(order.get("value_cr")):
        val = float(order["value_cr"])
        pct = order.get("pct_of_market_cap")
        if (_finite_num(pct) and float(pct) >= CATALYST_ORDER_PCT) or val >= 25.0:
            pct_txt = f" ({float(pct):.1f}% of MCap)" if _finite_num(pct) else ""
            return {"tag": "Order win", "text": f"₹{val:,.0f} Cr order{pct_txt}", "tone": "gain"}
    if transformation and transformation.get("confirmed"):
        return {"tag": str(transformation.get("reason") or "Expansion"),
                "text": str(transformation.get("detail") or "Volume-confirmed capacity milestone")[:110],
                "tone": "gain"}
    if policy and policy.get("direction") == "helped":
        why = policy.get("reason") or policy.get("title") or ""
        src = policy.get("source") or "Policy"
        return {"tag": f"{src} tailwind", "text": why[:110], "tone": "gain"}
    if deal and deal.get("side") == "BUY" and _finite_num(deal.get("net_cr")):
        kind = "Block inflow" if deal.get("block") else "Bulk inflow"
        who = f" · {deal['client']}" if deal.get("client") else ""
        return {"tag": kind, "text": f"₹{float(deal['net_cr']):,.1f} Cr net bought{who}"[:110], "tone": "gain"}
    if transformation and not transformation.get("confirmed"):
        return {"tag": str(transformation.get("reason") or "Expansion"),
                "text": str(transformation.get("detail") or "Recent expansion filing")[:110],
                "tone": "info"}
    call = (cat_bundle or {}).get("concall")
    if call and (call.get("said") or call.get("headline")):
        body = str(call.get("said") or call.get("headline") or "").strip()
        if body and (call.get("said") or call.get("weight") in ("high", "medium")) and not _TRANSCRIPT_BOILERPLATE_RE.search(body):
            q = f" ({call['quarter']})" if call.get("quarter") else ""
            return {"tag": f"Concall{q}", "text": body[:110], "tone": "info"}
    if results and _finite_num(results.get("move_pct")) and float(results["move_pct"]) >= 3.0:
        day = leaders._short_day(results.get("session")) if leaders else str(results.get("session") or "")
        mv = float(results["move_pct"])
        return {"tag": "Results pop", "text": f"{mv:+.1f}% on results" + (f" ({day})" if day else ""), "tone": "gain"}
    news_list = (cat_bundle or {}).get("news") or []
    for st in news_list:
        t_str = str(st.get("title") or "").strip()
        if t_str and not _LISTICLE_NEWS_RE.search(t_str) and not _TRANSCRIPT_BOILERPLATE_RE.search(t_str):
            return {"tag": "In the news", "text": t_str[:110], "tone": "info"}
    return None


def _row_cautions(key, row, block, upcoming=None, policy=None, deal=None):
    """Up to two honest risk facts beside a pick: upcoming results gap risk,
    policy headwind, bulk selling, missing filings, rich valuation, lagging
    sector, or high volatility. Never invents a warning without a number."""
    out = []
    if upcoming:
        days = upcoming.get("days_away")
        if days == 0:
            lbl = "Results today"
            det = "Board meets today for financial results — expect sharp gap risk."
        elif isinstance(days, int) and days > 0:
            lbl = f"Results in {days}d"
            det = f"Results scheduled on {upcoming.get('date')} — binary event risk."
        else:
            lbl = "Results soon"
            det = f"{upcoming.get('purpose') or 'Board meeting for results'} — event risk."
        out.append({"code": "results_soon", "label": lbl, "detail": det, "tone": "warn"})
    if policy and policy.get("direction") == "hurt":
        src = policy.get("source") or "Policy"
        out.append({"code": "policy_hurt", "label": f"{src} headwind",
                    "detail": str(policy.get("reason") or policy.get("title") or "")[:160], "tone": "warn"})
    if deal and deal.get("side") == "SELL" and _finite_num(deal.get("net_cr")) and float(deal["net_cr"]) >= 2.0:
        out.append({"code": "bulk_sell", "label": f"Bulk outflow ₹{float(deal['net_cr']):,.0f} Cr",
                    "detail": str(deal.get("reading") or "Net outflow in today's large deals.")[:160], "tone": "warn"})
    f = (block or {}).get("fundamentals") or {}
    if key == "long" and isinstance(f, dict) and f and not f.get("is_financial"):
        missing = [k for k in ("roce_pct", "cfo_to_pat", "debt_equity_x", "f_score") if f.get(k) is None]
        if len(missing) >= 2:
            out.append({"code": "incomplete_filings", "label": "Incomplete filings",
                        "detail": "Some quality checks (ROCE, cash flow, debt, or F-score) were missing and skipped.",
                        "tone": "warn"})
    if key in ("long", "month") and _finite_num(f.get("pe")) and float(f["pe"]) > 65.0:
        out.append({"code": "high_pe", "label": f"Rich P/E {float(f['pe']):.0f}×",
                    "detail": "Priced for high expectations — less cushion if growth slows.", "tone": "info"})
    fil = row.get("filing") or {}
    if fil.get("category") == "Bonus / Split":
        out.append({"code": "split_pe", "label": "Recent split/bonus",
                    "detail": "Trailing P/E can read artificially low for a few quarters after a split or bonus.",
                    "tone": "info"})
    tw = row.get("sector_tailwind") or {}
    so = row.get("sector_outlook") or {}
    # Two measures of a sector, which can disagree: the detail comes from the
    # one that raised the warning. Quoting the other printed "Sector weakening:
    # ranks 2 of 19 on money flow (a tailwind)".
    if so.get("state") in ("Lagging", "Weakening"):
        out.append({"code": "weak_sector", "label": f"Sector {so['state'].lower()}",
                    "detail": str(so.get("why") or "Its sector index is losing ground to the Nifty.")[:160],
                    "tone": "warn"})
    elif tw.get("tier") == "bottom":
        out.append({"code": "weak_sector", "label": "Weak money flow",
                    "detail": str(tw.get("line") or "Industry money flow is weak.")[:160],
                    "tone": "warn"})
    vol = ((block or {}).get("facts") or {}).get("volatility_pct")
    if _finite_num(vol) and float(vol) >= 48.0:
        out.append({"code": "high_vol", "label": f"Jumpy ({float(vol):.0f}% vol)",
                    "detail": "Moves sharply — consider a smaller position size.", "tone": "info"})
    return out[:2]


_DESK_PILLARS = (
    ("fundamentals", ("month", "results", "long")),
    ("technicals", ("breakout", "technical", "quick", "flow", "emerging")),
)
_DESK_SHORT = {
    "month": "Swing / Month", "results": "After Results", "long": "Long Term",
    "breakout": "Breakouts", "technical": "Trend Pullbacks", "quick": "Swing Dips",
    "flow": "Money Flow", "emerging": "Emerging",
}


def confluence(payload: dict, live_alerts=None, limit: int = 8, max_mcap_cr: float = None) -> dict:
    """
    Stocks where multiple Ideas desks agree today (2+ lists, or an Ideas list
    confirmed by a live ★ Select / 📈 Swing alert). Purely factual overlap
    across the engine's own lists — zero extra scan cost.
    """
    if not payload or not has_picks(payload) or leaders is None:
        return {"available": False, "rows": [], "pulse": None}
    rows_all = payload.get("factor_universe") or payload.get("rankings") or []
    day = _price_day(payload)
    if day and isinstance(payload.get("idea_dates"), dict):
        rows_all = [r for r in rows_all if payload["idea_dates"].get(str(r.get("symbol")).upper()) == day]
    if max_mcap_cr is not None:
        rows_all = [r for r in rows_all if not _is_oversized_cap(r.get("symbol"), r, max_mcap_cr)]
    scanned_at = payload.get("scanned_at")
    called_on = _scan_date(scanned_at)

    # Collect live BUY alerts from Select & Swing lanes (Select only fires if
    # explicitly enabled via BO_LANES; Swing is the default positional lane).
    fund_idx = _fundamental_index(payload)
    live_by_sym = {}
    for a in live_alerts or ():
        if not isinstance(a, dict) or not a.get("symbol"):
            continue
        if str(a.get("direction") or "UP").upper() == "DOWN":
            continue
        sym = str(a["symbol"]).strip().upper()
        if _is_oversized_cap(sym, a, max_mcap_cr, fund_idx.get(sym)):
            continue
        lane = str(a.get("engine") or a.get("lane") or "").lower()
        if not lane:
            if a.get("hold_days") or str(a.get("kind") or "").startswith("SW_"):
                lane = "swing"
            elif a.get("select") or a.get("is_select"):
                lane = "select"
            else:
                lane = "classic"
        if lane not in ("select", "swing"):
            continue
        cur = live_by_sym.get(sym)
        if cur is None or (lane == "swing" and cur["lane"] != "swing"):
            live_by_sym[sym] = {
                "lane": lane,
                "label": "📈 Live Swing" if lane == "swing" else "★ Live Select",
                "setup": str(a.get("setup") or "Breakout"),
                "time": str(a.get("time") or ""),
                "price": a.get("live_price") or a.get("entry"),
                "pnl_pct": a.get("live_pnl_pct"),
            }

    cap_tag = round(float(max_mcap_cr), 0) if _finite_num(max_mcap_cr) else None
    cache_key = (scanned_at, tuple(sorted((k, v["lane"]) for k, v in live_by_sym.items())), int(limit), cap_tag)
    now = time.time()
    if _confluence_cache["key"] == cache_key and now - _confluence_cache["at"] < 60:
        return _confluence_cache["value"]

    outlook, _ok = _soft("sector_outlook", sector_outlook, {})
    (news_idx, _headlines), _ok = _soft("news", lambda: _news_index(168), ({}, []))
    cand_syms = []
    seen_cands = set()
    for r in rows_all:
        sym = str(r.get("symbol") or "").strip().upper()
        if not sym or sym in seen_cands:
            continue
        lists_map = ((r.get("leader") or {}).get("lists")) or {}
        if any((lists_map.get(k) or {}).get("rank") for _pid, ks in _DESK_PILLARS for k in ks):
            seen_cands.add(sym)
            cand_syms.append(sym)
    live_quotes = _live_prices_for(cand_syms[:80])
    forensic_map = _forensic_traps_for(cand_syms[:80])

    by_sym = {}
    lists_populated = 0
    use_tape_overlap = bool(max_mcap_cr is not None and tape_ideas is not None and tape_ideas.available_snaps(payload))
    for pid, keys in _DESK_PILLARS:
        if pid == "technicals" and use_tape_overlap:
            for key in keys:
                if key not in tape_ideas.TAPE_SPECS:
                    continue
                t_out = select_tape_picks(payload, key, limit=6, live_alerts=live_alerts, max_mcap_cr=max_mcap_cr)
                t_rows = t_out.get("rows") or []
                if t_rows:
                    lists_populated += 1
                for tr in t_rows:
                    sym = str(tr.get("symbol") or "").strip().upper()
                    if not sym:
                        continue
                    base_r = fund_idx.get(sym) or tr
                    rec = by_sym.setdefault(sym, {
                        "symbol": sym, "name": tr.get("name") or base_r.get("name") or sym,
                        "sector": tr.get("sector") or base_r.get("sector"),
                        "price": tr.get("price") or base_r.get("price"),
                        "row": base_r, "filing": tr.get("filing"),
                        "lists": [], "pillars": set(),
                    })
                    rec["lists"].append({
                        "key": key, "label": _DESK_SHORT.get(key, tape_ideas.TAPE_SPECS[key]["label"]),
                        "pillar": pid, "rank": int(tr.get("pick_rank") or 1),
                        "score": round(float(tr.get("conviction") or 0), 1),
                    })
                    rec["pillars"].add(pid)
            continue
        for key in keys:
            if key not in leaders.LISTS:
                continue
            spec = leaders.LISTS[key]
            hours = max(72, spec["hold_days"] * 24)
            exclude = set()
            other = spec.get("gives_way_to")
            if other in leaders.LISTS:
                o_hours = max(72, leaders.LISTS[other]["hold_days"] * 24)
                shown = _choose_picks(
                    rows_all, other, 5, o_hours,
                    called_on=called_on, outlook=outlook, news_idx=news_idx,
                    live_quotes=live_quotes, forensic_map=forensic_map,
                    max_mcap_cr=max_mcap_cr,
                )[0]
                exclude = {(t[0].get("symbol") or "").upper() for t in shown}
            picked = _choose_picks(
                rows_all, key, 5, hours, exclude,
                called_on=called_on, outlook=outlook, news_idx=news_idx,
                live_quotes=live_quotes, forensic_map=forensic_map,
                max_mcap_cr=max_mcap_cr,
            )[0]
            if picked:
                lists_populated += 1
            for r, entry, filing, _adverse in picked:
                sym = str(r.get("symbol") or "").strip().upper()
                if not sym:
                    continue
                rec = by_sym.setdefault(sym, {
                    "symbol": sym, "name": r.get("name") or sym, "sector": r.get("sector"),
                    "price": r.get("price"), "row": r, "filing": filing,
                    "lists": [], "pillars": set(),
                })
                rec["lists"].append({
                    "key": key, "label": _DESK_SHORT.get(key, spec["label"]),
                    "pillar": pid, "rank": int(entry["rank"]),
                    "score": round(float(entry.get("score") or 0), 1),
                })
                rec["pillars"].add(pid)

    upcoming_idx = _upcoming_results_index()
    deals_idx = _deals_index()
    matches = []
    for sym, rec in by_sym.items():
        alert = live_by_sym.get(sym)
        desk_count = len(rec["lists"]) + (1 if alert else 0)
        if desk_count < 2:
            continue
        pillars = sorted(rec["pillars"] | ({"intraday"} if alert else set()))
        cross_pillar = len(pillars) >= 2
        avg_rank = sum(x["rank"] for x in rec["lists"]) / len(rec["lists"])
        r = rec["row"]
        block = r.get("leader") or {}
        srow = _sector_row(outlook, r.get("sector"))
        so = ({"state": srow.get("state"), "index_name": srow.get("index_name"),
               "rel_3m": (srow.get("relative") or {}).get("3M"),
               "rel_1m": (srow.get("relative") or {}).get("1M"),
               "above_200dma_pct": srow.get("above_200dma_pct"),
               "why": srow.get("state_why")} if srow else None)
        order = _order_for(sym)
        policy = _policy_for(sym)
        deal = deals_idx.get(sym)
        trans = _transformation_for(sym)
        upcoming = _upcoming_results_for(sym, upcoming_idx, rec["filing"])
        cat = catalysts(sym, (news_idx.get(sym) or [])[:3], order)
        story = _row_story(order=order, policy=policy, deal=deal, cat_bundle=cat,
                           results=block.get("results"), transformation=trans)
        row_ctx = dict(r, filing=rec["filing"], sector_tailwind=sector_tailwind(sym), sector_outlook=so)
        cautions = _row_cautions(rec["lists"][0]["key"], row_ctx, block, upcoming=upcoming, policy=policy, deal=deal)
        matches.append({
            "symbol": sym,
            "name": rec["name"],
            "sector": rec["sector"],
            "price": rec["price"],
            "lists": sorted(rec["lists"], key=lambda x: (0 if x["pillar"] == "fundamentals" else 1, x["rank"])),
            "pillars": pillars,
            "cross_pillar": cross_pillar,
            "desk_count": desk_count,
            "live_alert": alert,
            "story": story,
            "cautions": cautions,
            "upcoming_results": upcoming,
            "_sort": (0 if alert else 1, 0 if cross_pillar else 1, -desk_count, avg_rank, sym),
        })

    matches.sort(key=lambda m: m["_sort"])
    clean_rows = [{k: v for k, v in m.items() if k != "_sort"} for m in matches[:max(1, min(int(limit), 20))]]
    out = {
        "available": True,
        "scanned_at": scanned_at,
        "rows": clean_rows,
        "count": len(clean_rows),
        "pulse": {
            "total_unique": len(by_sym),
            "multi_desk": len(matches),
            "cross_pillar": sum(1 for m in matches if m["cross_pillar"]),
            "live_confirmed": sum(1 for m in matches if m["live_alert"]),
            "breakout_watch": len(payload.get("breakout_watch") or []),
            "lists_populated": lists_populated,
        },
    }
    _confluence_cache.update(key=cache_key, at=now, value=out)
    return out


def market_test(key, regime):
    """
    What the test found for this list in a market like today's, in a sentence,
    or None. The old Ideas page warned that trend setups fail when the index
    is weak. Measured on these lists, picks made while the Nifty 500 was under
    its 200-day average did not do worse, so the page says what was measured
    instead of repeating the warning.
    """
    rec = tested_record(key) or {}
    split = rec.get("market") or {}
    vs200 = (regime or {}).get("pct_vs_200dma")
    if vs200 is None or not split.get("above_200d") or not split.get("below_200d"):
        return None
    under = vs200 < 0
    here, other = (split["below_200d"], split["above_200d"]) if under else (split["above_200d"], split["below_200d"])
    where = "under" if under else "above"
    return {
        "state": "below_200d" if under else "above_200d",
        "text": (f"The index is {where} its 200-day average. In the test, picks made on days like "
                 f"this averaged {here['avg_pct']:+.1f}% ({here['up_pct']:.0f} in 100 rose), against "
                 f"{other['avg_pct']:+.1f}% on the other days. The list is not held back in either."),
        "lists": here.get("list_dates"),
    }


def has_picks(payload):
    """Does this scan carry the leader ranks the tested lists are built from?"""
    rows = (payload or {}).get("factor_universe") or (payload or {}).get("rankings") or []
    return any((r.get("leader") or {}).get("lists") for r in rows)


def _stamps(rows):
    """The leaders.RECIPE stamps a scan's ranked rows carry."""
    return {(r.get("leader") or {}).get("recipe") for r in rows or () if (r.get("leader") or {}).get("lists")}


def scan_recipe(payload):
    """The recipe a scan's leader ranks were made under: the one stamp its
    ranked rows carry, or None (no ranks, or rows of more than one stamp)."""
    rows = (payload or {}).get("factor_universe") or (payload or {}).get("rankings") or []
    stamps = _stamps(rows)
    return next(iter(stamps)) if len(stamps) == 1 else None


def breakout_pattern(block):
    """The pattern of the breakout a block's breakout pick was made on:
    "VCP launchpad" or "Base turnaround", by the same order the list uses
    (the earliest launch of the last five sessions of a pattern it picks
    from), or None."""
    t = (block or {}).get("technicals") or {}
    for L in t.get("launch") or []:
        if L.get("a") and "A" in leaders.LAUNCH_PATTERNS:
            return "VCP launchpad"
        if L.get("b") and "B" in leaders.LAUNCH_PATTERNS:
            return "Base turnaround"
    return None


def _setup_evidence(key, block):
    """The ledger for a setup list: what the setup measured, line by line.
    A line that is a pass or a fail carries points 1 of 1; a plain
    measurement carries none."""
    t, facts, parts = block.get("technicals") or {}, block.get("facts") or {}, block.get("parts") or {}
    n = block.get("universe")
    out = []

    def line(factor, detail, met=None):
        out.append({"factor": factor, "detail": detail, "share_pct": None,
                    "points": None if met is None else (1 if met else 0),
                    "of": None if met is None else 1})
    lead = f"Leader score ahead of {parts.get('leader')}% of {n} liquid stocks."
    if key == "short":
        b, f, q = t.get("box") or {}, block.get("sector_flow") or {}, block.get("quarter") or {}
        res = block.get("results") or {}
        ago = b.get("sessions_ago")
        line("Consolidation", f"{leaders.BOX_SESSIONS} sessions between \u20b9{b.get('low')} and \u20b9{b.get('top')}: "
                              f"a {b.get('width_pct')}% range.", True)
        line("Breakout", ("Closed" if not ago else f"{ago} session{'s' if ago != 1 else ''} ago it closed")
             + f" at \u20b9{b.get('close')}, above the range, on {b.get('rel_volume')} times its usual volume. "
               "Still above it.", True)
        met = t.get("scorecard_met") or []
        line("Technicals", f"{t.get('scorecard')} of 9 chart conditions: " + "; ".join(met) + ".", True)
        line("Trend", f"Above its 200-day average (\u20b9{facts.get('sma200')}). " + lead, True)
        line("Industry", f"{f.get('sector')} ranks {f.get('classic_rank') or f.get('rank')} of {f.get('of')} on money flow: "
                         f"{f.get('breadth_pct')}% of its stocks are above their 50-day average and its "
                         f"median stock moved {f.get('month_pct')}% this month.", True)
        if q.get("pat_yoy_pct") is not None:
            rv = q.get("revenue_yoy_pct")
            line("Fundamentals", f"Last quarter's profit {'rose' if q['pat_yoy_pct'] >= 0 else 'fell'} "
                                 f"{abs(q['pat_yoy_pct']):.0f}% on a year ago"
                                 + (f", sales {'rose' if rv >= 0 else 'fell'} {abs(rv):.0f}%" if rv is not None else "")
                                 + ".", q["pat_yoy_pct"] >= 0)
        else:
            line("Fundamentals", "No quarterly result on file in the last five months, so this screen passed it unread.")
        if res.get("move_pct") is not None:
            line("Results", f"Priced on {leaders._short_day(res.get('session'))}: {res['move_pct']:+.1f}% that day, "
                            f"the average stock {res['market_move_pct']:+.1f}%.", res.get("reaction_pct", 0) >= -2)
    elif key == "breakout":
        launch = (t.get("launch") or [])
        f, q = block.get("sector_flow") or {}, block.get("quarter") or {}
        # The breakout the list counted: the earliest of the last five still above its base.
        L = next((x for x in launch if (x.get("a") and "A" in leaders.LAUNCH_PATTERNS)
                  or (x.get("b") and "B" in leaders.LAUNCH_PATTERNS)), None) or {}
        pattern = breakout_pattern(block) or "VCP launchpad"
        base = (L.get("a") if pattern == "VCP launchpad" else L.get("b")) or {}
        line("Pattern", pattern + (": a base that tightened before it broke." if pattern == "VCP launchpad" else
                                   ": a first 60-session high after a long sideways base."), True)
        line("The base", f"{base.get('base')} sessions between \u20b9{base.get('low')} and \u20b9{base.get('top')}: "
                         f"a {base.get('width_pct')}% range. The list needs "
                         f"{leaders.LAUNCH_A_WIDTH * 100:.0f}% or tighter.", True)
        ago = L.get("sessions_ago")
        line("The breakout", ("Closed" if not ago else f"{ago} session{'s' if ago != 1 else ''} ago it closed")
             + f" at \u20b9{L.get('close')}, above the top of the base, on {L.get('rel_volume')} times its usual "
               "volume. Still above it.", True)
        ext = t.get("ext_50d_pct")
        line("Not stretched", (f"{ext}% above its 50-day average" if ext is not None else "Near its 50-day average")
             + f" and {facts.get('return_3m_pct')}% over three months. The list buys "
               f"{leaders.CHASE_EXT50:.0f}% or less over the 50-day and {leaders.CHASE_RET3M * 100:.0f}% or less "
               "in three months.", True)
        line("Long-term trend", f"Above its 200-day average (\u20b9{facts.get('sma200')}).", True)
        if f:
            line("Industry", f"{f.get('sector')} ranks {f.get('rank')} of {f.get('of')} on money flow.", True)
            if f.get("near_high") is not None:
                line("Industry breaking out",
                     (f"Its industry index made a new 60-session high in the last 10 sessions."
                      if f.get("breakout") else
                      f"Its industry index is {f.get('from_high_pct')}% under its 60-session high.")
                     + " The list wants it within 3%.", bool(f.get("near_high")))
        line("Strength", lead, True)
        if q.get("pat_yoy_pct") is not None:
            line("Last quarter", f"Profit {'rose' if q['pat_yoy_pct'] >= 0 else 'fell'} "
                                 f"{abs(q['pat_yoy_pct']):.0f}% on a year ago.", True)
    elif key == "technical":
        f = block.get("sector_flow") or {}
        line("Uptrend", "Price and its 50-day average are above a rising 200-day average.", True)
        line("Pullback", f"Dipped to its 20-day average (\u20b9{t.get('ema20')}) in the last three sessions and "
                         f"closed up, {t.get('ext_20d_pct')}% above it. The list buys "
                         f"{leaders.PULL_EXT_MAX:.0f}% or less above it.", True)
        line("RSI", f"{t.get('rsi')}: room to run. The list wants {leaders.PULL_RSI[0]:.0f} to "
                    f"{leaders.PULL_RSI[1]:.0f}.", True)
        if f:
            line("Industry", f"{f.get('sector')} ranks {f.get('rank')} of {f.get('of')} on money flow.", True)
        line("Strength", lead + f" The list needs {leaders.PULL_LEADER * 100:.0f} or more.", True)
    elif key == "quick":
        line("The dip", f"Two-day RSI {t.get('rsi2')}, {facts.get('return_5d_pct')}% over five sessions. The "
                        f"setup is an RSI under {leaders.DIP_RSI2:.0f} or a fall of "
                        f"{abs(leaders.DIP_DROP5) * 100:.0f}% or more.", True)
        line("Support", f"Still within 3% of its 50-day average (\u20b9{facts.get('sma50')}).", True)
        line("Uptrend", "Price and its 50-day average are above the 200-day average.", True)
        line("Strength", lead + f" The list needs the top {100 - leaders.DIP_LEADER * 100:.0f}%.", True)
        line("Sell at", "After about a month (21 sessions), or on a close 10% under the price it was bought at.")
    elif key == "flow":
        f = block.get("sector_flow") or {}
        line("Sector", f"{f.get('sector')}: ranked {f.get('rank')} of {f.get('of')} sectors on rotation.", True)
        line("Sector's three months", f"Its median stock moved {f.get('month3_pct')}% over the last 63 sessions.")
        line("Breadth", f"{f.get('breadth_pct')}% of its {f.get('stocks')} liquid stocks are above their 50-day average.")
        line("Turnover share", f"{f.get('shift')} times its sixty-session share of market turnover this week.")
        line("Ahead of the market", f"{facts.get('return_1m_pct')}% this month and {facts.get('return_3m_pct')}% "
                                    "over three months, both ahead of the Nifty 500.", True)
        line("Strength", lead + f" Among the {leaders.FLOW_PER_SECTOR} strongest in its sector.", True)
    elif key == "emerging":
        line("Listed", f"{block.get('listed_sessions')} sessions ago: six to eighteen months.", True)
        line("Stage-2 advance", "Above a rising 50-day average, within 10% of its high "
                                f"({facts.get('below_high_pct')}% below it).", True)
        line("Ahead of the market", f"{facts.get('return_1m_pct')}% this month and {facts.get('return_3m_pct')}% "
                                    "over three months, both ahead of the Nifty 500.", True)
        line("Strength", lead + (" Its 6-month return stands in for the 12-month one." if block.get("young") else ""),
             True)
        line("Sell at", "After about four months (90 sessions); after the first 15, on a close under the "
                        "50-day average; at any time on a close 15% under the price it was bought at.")
    return out


def _tab_evidence(key, block):
    """
    The ledger of one of the three fundamental lists, read from the
    breakdown leaders.rank wrote beside the score: one row per part of the
    mix (pull, high, fundmom, secflow, catalyst; reaction, volume, growth;
    quality, compounding, governance, valuation, trendq), each with what it
    read, its weight and the points it adds, so the rows add up to the
    conviction printed beside them. None for a block ranked before the lists
    carried a breakdown.
    """
    entry = (((block or {}).get("lists") or {}).get(key)) or {}
    rows = entry.get("breakdown")
    if rows is None:
        return None
    out = []
    for b in rows:
        k = b.get("factor")
        detail = str(b.get("detail") or "").strip().rstrip(".")
        out.append({"factor": b.get("label") or leaders.FACTOR_LABELS.get(k, k), "key": k,
                    "points": round(leaders._finite(b.get("points")) or 0.0, 1),
                    "of": round((leaders._finite(b.get("weight")) or 0.0) * 100, 1),
                    "share_pct": b.get("value"), "detail": (detail + ".") if detail else ""})
    return out


def _pick_evidence(key, block):
    """The ledger: each measurement's percentile and its share of the score."""
    spec = leaders.LISTS[key]
    if spec.get("kind") == "setup":
        return _setup_evidence(key, block)
    tab = _tab_evidence(key, block)
    if tab is not None:
        return tab
    mix = dict(_EARLIER_MIX.get(key) or spec["mix"])
    if "leader" in mix:                       # the leader score is four parts
        w = mix.pop("leader")
        for k in ("m12", "m6", "high", "trend"):
            mix[k] = mix.get(k, 0) + w / 4.0
    parts, facts, n = block.get("parts") or {}, block.get("facts") or {}, block.get("universe")
    detail = {
        "m12": ((f"Listed under a year, so its 6-month return ({facts.get('return_6m_pct')}%) stands in "
                 f"for the 12-month one, at {facts.get('volatility_pct')}% yearly volatility")
                if block.get("young") else
                f"{facts.get('return_12m_pct')}% over 12 months, at {facts.get('volatility_pct')}% yearly volatility"),
        "m6": "Return over the last six months, last month skipped, for the same volatility",
        "high": f"{facts.get('below_high_pct')}% below its 52-week high",
        "trend": f"Straightness {facts.get('trend_straightness')}/100 over 90 sessions",
        "calm": f"{facts.get('volatility_pct')}% yearly volatility",
        "dip": f"{facts.get('return_5d_pct')}% over the last five sessions",
        "dip21": f"{facts.get('return_1m_pct')}% over the last month",
    }
    res = block.get("results") or {}
    out = []
    for k, part_key, label in _EVIDENCE:
        w = mix.get(k)
        if not w:
            continue
        pct = parts.get(part_key)
        if pct is None:
            continue
        of = round(w * 100, 1)
        if k == "reaction":
            text = (f"{res.get('move_pct', 0):+.1f}% on {leaders._short_day(res.get('session'))}, the first session after its "
                    f"results reached the exchange; the average liquid stock moved "
                    f"{res.get('market_move_pct', 0):+.1f}%. Ahead of {pct}% of the "
                    f"{res.get('reported')} companies priced on results in the last ten sessions.")
        else:
            text = f"{detail[k]}. Ahead of {pct}% of {n} liquid stocks."
        out.append({"factor": label, "points": round(pct * w, 1), "of": of, "share_pct": pct,
                    "detail": text})
    return out


def _scan_date(scanned_at):
    d = _scan_datetime(scanned_at)
    return d.date() if d else dt.date.today()


def tested_record(key):
    """What the study measured for one list, or None when the file is absent."""
    if leaders is None:
        return None
    return (leaders.TESTED.get("lists") or {}).get(key)


_live_ltp_cache = {"at": 0.0, "prices": {}}
_forensic_cache = {"at": 0.0, "by_symbol": {}}

# Maximum live drawdown from scan close before an un-refreshed pick is dropped.
LIVE_DRAWDOWN_VETO_PCT = -4.5


def _live_prices_for(symbols):
    """Best-known live LTP for `symbols`: reads in-memory watchlist / intraday
    quotes first (0ms), and when Dhan is live outside pytest, refreshes up to
    40 candidate symbols once per minute in one bulk LTP call."""
    syms = [str(s or "").strip().upper() for s in (symbols or ()) if s]
    if not syms:
        return {}
    out = {}
    now = time.time()
    if watchlist_quotes is not None:
        try:
            for s in syms:
                hit = (getattr(watchlist_quotes, "_live", {}) or {}).get(s)
                if hit and now - hit[0] < 900 and _finite_num((hit[1] or {}).get("ltp")):
                    out[s] = float(hit[1]["ltp"])
                    continue
                chit = (getattr(watchlist_quotes, "_cache", {}) or {}).get(s)
                if chit and now - chit[0] < 900 and _finite_num((chit[1] or {}).get("ltp")):
                    out[s] = float(chit[1]["ltp"])
        except Exception:
            pass
    try:
        import price_action as _pa
        snap = ((getattr(_pa, "_live", {}) or {}).get("snap")) or {}
        if isinstance(snap, dict):
            for s in syms:
                if s not in out and _finite_num((snap.get(s) or {}).get("ltp")):
                    out[s] = float(snap[s]["ltp"])
    except Exception:
        pass
    if os.environ.get("PYTEST_CURRENT_TEST"):
        return out
    missing = [s for s in syms if s not in out]
    if missing and dhan is not None and dhan.configured():
        if now - _live_ltp_cache["at"] < 60:
            for s in missing:
                if s in _live_ltp_cache["prices"]:
                    out[s] = _live_ltp_cache["prices"][s]
        else:
            try:
                got = dhan.bulk_quotes(syms[:40], mode="ltp") or {}
                fresh = {k.upper(): float(v["ltp"]) for k, v in got.items()
                         if isinstance(v, dict) and _finite_num(v.get("ltp")) and float(v["ltp"]) > 0}
                if fresh:
                    _live_ltp_cache.update(at=now, prices={**_live_ltp_cache["prices"], **fresh})
                    out.update({s: fresh[s] for s in missing if s in fresh})
            except Exception:
                pass
    return out


def _forensic_traps_for(symbols):
    """Local-SQLite 10-point forensic trap check (zero network cost). Cached
    10 minutes; skipped during unit tests unless monkeypatched."""
    if forensic_trap is None or os.environ.get("PYTEST_CURRENT_TEST"):
        return {}
    syms = [str(s or "").strip().upper() for s in (symbols or ()) if s]
    if not syms:
        return {}
    now = time.time()
    if now - _forensic_cache["at"] > 600:
        _forensic_cache.update(at=now, by_symbol={})
    need = [s for s in syms if s not in _forensic_cache["by_symbol"]]
    if need:
        try:
            got = forensic_trap.analyze_batch(need[:40]) or {}
            _forensic_cache["by_symbol"].update(got)
        except Exception:
            pass
    return {s: _forensic_cache["by_symbol"][s] for s in syms if s in _forensic_cache["by_symbol"]}


def _attach_breadth_regime(regime, rows_all):
    """Overlay broad-market 50-DMA breadth from the scan cohort onto the Nifty
    regime banner so a narrow large-cap index never masks broad mid/small-cap
    distribution."""
    if not isinstance(regime, dict):
        return regime
    flags = []
    for r in rows_all or ():
        t = ((r.get("leader") or {}).get("technicals")) or {}
        if isinstance(t.get("above_50d"), bool):
            flags.append(t["above_50d"])
    if len(flags) < 40:
        return regime
    breadth = round(100.0 * sum(1 for ok in flags if ok) / len(flags), 1)
    out = dict(regime, breadth_50d_pct=breadth)
    if out.get("traffic_light") == "green":
        if breadth < 25.0:
            out.update(
                ok=False,
                traffic_light="red",
                traffic_label="Defensive · Broad Breakdown",
                sizing_note=(f"Nifty holds up, but only {breadth:.0f}% of liquid stocks are above their "
                             "50-day average — broad market distribution; preserve capital."),
            )
        elif breadth < 42.0:
            out.update(
                traffic_light="amber",
                traffic_label="Selective · Weak Breadth",
                sizing_note=(f"Nifty is above its 50-day average, but only {breadth:.0f}% of liquid stocks "
                             "hold theirs — avoid chasing extended moves and size smaller."),
            )
    return out


def _bar_staleness(stale, day, payload):
    """Flag staleness whenever the scan's actual bar date (`day`) lags the
    latest completed NSE session — even if the scan process itself finished a
    few hours ago (e.g. a post-midnight run whose feed had not settled)."""
    if not day or not (payload or {}).get("scanned_at_ist"):
        return stale
    try:
        import idea_outcomes
        latest = idea_outcomes.latest(idea_outcomes.market.now())
        bar_day = dt.date.fromisoformat(str(day)[:10])
    except Exception:
        return stale
    if bar_day >= latest:
        return stale
    missed = 0
    cur = bar_day
    while cur < latest and missed < 30:
        cur += dt.timedelta(days=1)
        try:
            if idea_outcomes.market.trading_day(cur):
                missed += 1
        except Exception:
            if cur.weekday() < 5:
                missed += 1
    if missed <= 0:
        return stale
    base = dict(stale or {"days": missed, "hours": missed * 24.0})
    base["price_asof"] = str(bar_day)
    base["sessions_behind"] = missed
    if missed >= 1:
        base["warn"] = True
        base["text"] = (f"Priced on {bar_day.strftime('%d %b %Y')} "
                        f"({missed} completed session{'s' if missed != 1 else ''} behind). "
                        "Run a fresh scan before acting on these.")
    return base


# The feed's market value over the one worked out from the filings' share
# count. In step the two agree within a fifth or so; past this, shares were
# split or a bonus issued since the filing.
SPLIT_RATIO = 1.8


def _loss_making(key, r, fund):
    """Why a row is loss-making, or None. The filings decide. The chart lists
    have no filings screen of their own, so there the feed's trailing EPS
    stands in where no year of filings is on record."""
    why = leaders.loss_text(fund)
    if why:
        return why
    if key in ("month", "results", "long"):
        return None
    eps = leaders._finite(r.get("trailing_eps"))
    if leaders._finite((fund or {}).get("pat_ttm_cr")) is None and eps is not None and eps < 0:
        return f"loss-making (EPS ₹{eps:,.1f} over the last year)"
    return None


def _split_since_filing(r, fund):
    """True when the filings' share count is out of date, so an EPS from
    before a split is being set against a price from after it: Bosch read a
    P/E of 3 and ranked as the cheapest stock on the long-term list."""
    feed, filed = leaders._finite(r.get("market_cap")), leaders._finite((fund or {}).get("market_cap_cr"))
    return bool(feed and filed and filed > 0 and feed / 1e7 / filed >= SPLIT_RATIO)


def _downtrend_or_top_veto(key, r, block, called_on=None, outlook=None,
                           stories=None, live_ltp=None, forensic=None,
                           max_mcap_cr=None):
    """
    Live anti-downtrend, anti-climax & crash-protection screen applied over a
    scan's candidates. Returns a short plain-English exclusion reason, or None.

    Catches five failure modes that historical close-only rankings miss live:
      1. Intraday / post-scan crash: live LTP breached the stop, fell >=4.5%
         below scan close, or fell back inside a breakout base.
      2. Severe adverse news (crash, lower circuit, fraud, default, SEBI ban)
         or a statutory forensic accounting TRAP verdict.
      3. Lagging sector index (fighting an industry in an active downtrend),
         or stretched stocks inside a weakening sector — without penalising
         unrelated industries mapped through a broad GICS proxy (e.g. Chemicals
         under Nifty Metal or Textiles/Packaging under Nifty Auto) when their
         own NSE industry money flow is healthy.
      4. Climax blow-off volume spikes (>=12x, or >=8x after a +10% 5-day jump)
         and prior distribution volume (down-day volume > up-day volume).
      5. Stage-3 breakdowns / unconfirmed falling knives on pullback & dip
         lists, and parabolic / incomplete-filing rows on Long Term & Money Flow.
    """
    price = leaders._finite(r.get("price"))
    t = (block or {}).get("technicals") or {}
    facts = (block or {}).get("facts") or {}
    f = (block or {}).get("fundamentals")

    # 0. A loss-making company is on no list. The long-term list also ranks on
    # valuation, so a P/E read across a split cannot be allowed to choose.
    loss = _loss_making(key, r, f)
    if loss:
        return loss
    if key == "long" and _split_since_filing(r, f):
        return "P/E unreliable: shares split or bonus issued since its last results"

    # 1. Live price breakdown since scan close
    if _finite_num(live_ltp) and price and price > 0 and float(live_ltp) > 0:
        ltp = float(live_ltp)
        move_live = (ltp / price - 1.0) * 100.0
        pl = leaders.plan(key, price, called_on)
        stop = leaders._finite((pl or {}).get("stop"))
        if stop is not None and ltp <= stop:
            return f"live price ₹{ltp:,.2f} breached exit line ₹{stop:,.2f}"
        if move_live <= LIVE_DRAWDOWN_VETO_PCT:
            return f"down {abs(move_live):.1f}% live since scan"
        if key in ("breakout", "short"):
            base_top = None
            if key == "short":
                base_top = leaders._finite((t.get("box") or {}).get("top"))
            else:
                for L in (t.get("launch") or ()):
                    b_box = L.get("a") or L.get("b") or {}
                    if b_box.get("top"):
                        base_top = leaders._finite(b_box.get("top"))
                        break
            if base_top and ltp < base_top * 0.99:
                return f"failed breakout live (₹{ltp:,.2f} back below ₹{base_top:,.2f} pivot)"

    # 2. Crash / fraud / lower-circuit news or forensic accounting TRAP
    crash_why = _crash_news_reason(stories)
    if crash_why:
        return crash_why
    if isinstance(forensic, dict) and forensic.get("available") and forensic.get("verdict") == "TRAP":
        return f"forensic red-flag trap (integrity {forensic.get('score')}/100)"

    ext50 = leaders._finite(t.get("ext_50d_pct"))
    rsi = leaders._finite(t.get("rsi"))
    up_dn = leaders._finite(t.get("up_down_volume"))
    ret5d = leaders._finite(facts.get("return_5d_pct"))
    ret1m = leaders._finite(facts.get("return_1m_pct"))
    ret3m = leaders._finite(facts.get("return_3m_pct"))
    ret12m = leaders._finite(facts.get("return_12m_pct"))
    below52 = leaders._finite(facts.get("below_high_pct"))

    # 3. Sector index downtrend guard (when live NSE sector indices are mapped).
    # Broad GICS proxies (srow["proxy_note"], e.g. Basic Materials -> Nifty Metal
    # or Consumer Cyclical -> Nifty Auto) must not veto Chemicals, Fertilizers,
    # Packaging or Textiles whose own NSE industry money flow is in the top 60%.
    srow = _sector_row(outlook, r.get("sector")) if outlook else None
    s_state = (srow or {}).get("state")
    sf = (block or {}).get("sector_flow") or {}
    sf_rank = leaders._finite(sf.get("rank"))
    sf_of = leaders._finite(sf.get("of"))
    sf_breadth = leaders._finite(sf.get("breadth_pct"))
    own_industry_healthy = bool(
        (sf_rank is not None and sf_of and sf_of > 0 and sf_rank <= sf_of * 0.60)
        or (sf_breadth is not None and sf_breadth >= 48.0)
    )
    proxy_exempt = bool((srow or {}).get("proxy_note") and (own_industry_healthy or not sf))
    if s_state == "Lagging" and not proxy_exempt:
        if key in ("breakout", "short", "flow", "technical", "quick", "month", "emerging"):
            return f"sector lagging ({srow.get('index_name') or r.get('sector')})"
        if key == "long":
            pe_val = leaders._finite((f or {}).get("pe")) if isinstance(f, dict) else None
            if (pe_val is not None and pe_val > 60.0) or (ext50 is not None and ext50 > 14.0) or (rsi is not None and rsi >= 68.0):
                return f"extended / rich valuation in lagging sector ({srow.get('index_name') or r.get('sector')})"
    if s_state == "Weakening" and not proxy_exempt and key in ("breakout", "flow"):
        if (ext50 is not None and ext50 > 15.0) or (rsi is not None and rsi >= 70.0):
            return f"extended move (+{ext50:.0f}% vs 50-DMA) in weakening sector"

    # Small & mid-cap high-upside mode: drop shrinking / low-return businesses
    # on fundamental lists so high-growth compounders lead.
    if max_mcap_cr is not None and key in ("month", "long") and isinstance(f, dict) and f:
        rev_yoy = leaders._finite(f.get("revenue_yoy_pct"))
        pat_yoy = leaders._finite(f.get("pat_yoy_pct"))
        roce_v = leaders._finite(f.get("roce_pct"))
        if rev_yoy is not None and rev_yoy < 0.0:
            return f"revenue contracting ({rev_yoy:+.1f}% YoY)"
        if pat_yoy is not None and pat_yoy < -5.0:
            return f"profit contracting ({pat_yoy:+.1f}% YoY)"
        if not f.get("is_financial") and roce_v is not None and roce_v < 8.5:
            return f"weak return on capital (ROCE {roce_v:.1f}%)"

    # 4. Breakout climax blow-off & distribution guards
    if key in ("breakout", "short"):
        if up_dn is not None and up_dn < 0.90:
            return f"distribution volume ({up_dn:.2f}× up/down volume)"
        b_vol = None
        if key == "short":
            b_vol = leaders._finite((t.get("box") or {}).get("rel_volume"))
        else:
            for L in (t.get("launch") or ()):
                if L.get("a") or L.get("b"):
                    b_vol = leaders._finite(L.get("rel_volume"))
                    break
        if b_vol is not None and (
            b_vol >= 12.0
            or (b_vol >= 8.0 and ((ret5d is not None and ret5d >= 10.0) or (rsi is not None and rsi >= 70.0)))
        ):
            return f"climax volume spike ({b_vol:.1f}× usual — blow-off risk)"
        if (rsi is not None and rsi > 74.0) or (ret5d is not None and ret5d > 14.0):
            return "overbought vertical surge before entry"

    # 5. Strategy-specific anti-exhaustion & anti-falling-knife guards
    if key == "month":
        if ext50 is not None and ext50 < -3.0:
            return f"broke {abs(ext50):.1f}% below 50-day support"
        if rsi is not None and rsi < 40.0:
            return f"momentum breakdown (RSI {rsi:.0f})"
        if ext50 is not None and ext50 < -1.5 and rsi is not None and rsi < 43.0:
            return f"below 50-day average with weak RSI ({rsi:.0f})"
        if ret3m is not None and ret3m < -4.0 and (ret1m is None or ret1m < 0):
            return "rolling over across 1M and 3M"

    elif key == "quick":
        if ret12m is not None and ret12m <= 0.0:
            return f"negative 12-month return ({ret12m:+.1f}%)"
        if ret1m is not None and ret1m < -12.0:
            return f"steep 1-month breakdown ({ret1m:+.1f}%)"
        if below52 is not None and below52 > 20.0:
            return f"{below52:.0f}% below 52-week high (deep drawdown)"
        if up_dn is not None and up_dn < 0.85:
            return f"heavy distribution volume ({up_dn:.2f}×)"

    elif key == "flow":
        if (ext50 is not None and ext50 > 18.0) or (rsi is not None and rsi > 74.0):
            return f"already stretched (+{ext50 or 0:.0f}% vs 50-DMA, RSI {rsi or 0:.0f})"
        if up_dn is not None and up_dn < 0.90:
            return f"distribution volume ({up_dn:.2f}×)"

    elif key in ("technical", "emerging"):
        if up_dn is not None and up_dn < 0.88:
            return f"distribution volume ({up_dn:.2f}×)"
        if ext50 is not None and ext50 > 22.0:
            return f"already stretched (+{ext50:.0f}% vs 50-DMA)"

    elif key == "long":
        if isinstance(f, dict) and f:
            if f.get("is_financial"):
                if f.get("roe_pct") is None:
                    return "incomplete filings (missing ROE)"
            else:
                missing = [k for k in ("roce_pct", "cfo_to_pat", "debt_equity_x", "f_score") if f.get(k) is None]
                if len(missing) >= 2:
                    return "incomplete filings (unverified quality gates)"
            pe_val = leaders._finite(f.get("pe"))
            if pe_val is not None and pe_val > 75.0 and rsi is not None and rsi > 70.0:
                return f"overheated valuation & momentum (P/E {pe_val:.0f}×, RSI {rsi:.0f})"
        if outlook and ext50 is not None and ext50 > 20.0 and rsi is not None and rsi >= 70.0:
            return f"parabolic extension (+{ext50:.0f}% vs 50-DMA, RSI {rsi:.0f})"

    return None


def _choose_picks(rows_all, key, limit, hours, exclude=(), *,
                  called_on=None, outlook=None, news_idx=None,
                  live_quotes=None, forensic_map=None, removed_risk=None,
                  max_mcap_cr=None, apply_sector_cap=True):
    """
    Which rows one list shows, in order, before anything is decorated.

    Applies adverse-filing, live-breakdown, forensic-trap, sector-lagging,
    climax-volume and Stage-3 rollover guards before `limit`, so disqualified
    names are cleanly replaced by the next valid candidate rather than leaving
    broken stocks in the top slots.
    """
    pool, excluded_adverse, gave_way = [], [], []
    universe = None
    for r in rows_all:
        block = r.get("leader") or {}
        entry = (block.get("lists") or {}).get(key) or {}
        if not entry.get("rank"):
            continue
        universe = universe or block.get("universe")
        sym = (r.get("symbol") or "").upper()
        if _is_oversized_cap(sym, r, max_mcap_cr):
            continue
        if sym in exclude:
            # Shown on the list this one gives way to. The engine already left
            # out that list's top 15; this catches the names its sector cap or
            # screens pulled up from further down.
            gave_way.append(sym)
            continue
        filing = _filing_for(sym, hours, None)
        adverse = bool(filing and filing.get("direction") == "adverse")
        if adverse and (filing or {}).get("importance") in HARD_EXCLUDE_ADVERSE:
            excluded_adverse.append({"symbol": sym, "name": r.get("name"),
                                     "category": filing.get("category"),
                                     "headline": filing.get("headline"),
                                     "line": filing.get("line"),
                                     "setup_fit": r.get("setup_fit")})
            continue
        veto = _downtrend_or_top_veto(
            key, r, block, called_on=called_on, outlook=outlook,
            stories=(news_idx or {}).get(sym),
            live_ltp=(live_quotes or {}).get(sym),
            forensic=(forensic_map or {}).get(sym),
            max_mcap_cr=max_mcap_cr,
        )
        if veto:
            if isinstance(removed_risk, list):
                removed_risk.append({"symbol": sym, "name": r.get("name"), "reason": veto})
            continue
        pool.append((r, entry, filing, adverse))

    pool.sort(key=lambda t: t[1]["rank"])
    if not apply_sector_cap:
        return pool[:limit], excluded_adverse, 0, gave_way, {}, universe, len(pool)
    chosen, per_sector, capped = [], {}, 0
    for item in pool:
        if len(chosen) >= limit:
            break
        sec = item[0].get("sector") or "Unknown"
        # The money-flow list is four stocks from each of four sectors by
        # construction; a sector cap of its own would only cut that short.
        if (key != "flow" and sec != "Unknown"
                and per_sector.get(sec, 0) >= sector_cap_for(item[0].get("symbol"), PICK_SECTOR_CAP)):
            capped += 1
            continue
        per_sector[sec] = per_sector.get(sec, 0) + 1
        chosen.append(item)
    return chosen, excluded_adverse, capped, gave_way, per_sector, universe, len(pool)


_REPLAYED = (" The record beside the list is this rule replayed on NSE prices from 2017 to 2026: "
             "the list as it stood every fifth session, bought at the next open.")
SETUP_METHOD = {
    "short": ("A stock is here when it spent 40 sessions inside a range 18% wide or tighter and then closed "
              "above it on at least twice its usual volume in the last five sessions, and is still above it. "
              "It must also pass five screens: above its 200-day average and in the stronger half of liquid "
              "stocks; six or more of nine chart conditions; its industry in the top half on money flow; no "
              "fall in profit last quarter; and results, if just out, not sold by the market. A serious "
              "adverse filing removes it. Picks are ordered on strength, chart, industry and profit growth "
              "together." + _REPLAYED),
    "breakout": ("A stock is here when it closed above the top of a 40- or 60-session base in the last five "
                 "sessions and is still above it. The base must be 28% wide or less and either 20% or tighter "
                 "or tightening before the break (a calmer last fortnight, or volume drying up): a VCP "
                 "launchpad. The breakout needs 1.6 times the usual volume and a close in the top 45% of the "
                 "day's range. The stock must be above its 200-day average, with a leader score of 45 or "
                 "more, its industry in the top 60% on money flow and its industry's own index within 3% of "
                 "its 60-session high, and a month better than the Nifty 500's. "
                 "It is left out if it is already more than 16% above its 50-day average or up 55% in three "
                 "months, if its last quarter's profit fell more than 10%, or if the market sold its results. "
                 "Newest breakouts first, then the heaviest volume. Held about three months." + _REPLAYED),
    "technical": ("A stock is here when it is in a confirmed uptrend (price and the 50-day average above a "
                  "rising 200-day average, leader score 55 or more), dipped to within 1.5% of its 20-day "
                  "average in the last three sessions, and closed up and back above it, no more than 6% over "
                  "it. Its RSI must be 48 to 68, its industry in the top half on money flow, and its last "
                  "quarter's profit not down more than 10%. Ordered on strength, industry and how much more "
                  "volume trades on up days. Held about three months." + _REPLAYED),
    "quick": ("A stock is here when it is in an uptrend, in the top 35% of liquid stocks on the leader score, "
              "and was sold off hard (a two-day RSI under 10, or 4% or more down in five sessions) while "
              "still within 3% of its 50-day average. A fall on its own results is left out. The most "
              "oversold come first. Held about a month: the old exit at the 5-day average lost money after "
              "costs in the test." + _REPLAYED),
    "flow": ("Every NSE sector with eight or more liquid stocks is ranked on rotation: 45% its median "
             "stock's move over three months, 35% how many of its stocks are above their 50-day average, 20% "
             "its share of market turnover this week against its share over sixty sessions. The list is the "
             "five strongest stocks in each of the top three sectors that are in an uptrend, within 15% of "
             "their high and ahead of the Nifty 500 over one month and three. Held about three months."
             + _REPLAYED),
    "emerging": ("Companies listed six to eighteen months, trading \u20b92 crore a day or more, above a "
                 "rising 50-day average and within 10% of their high, with a leader score of 60 or more, "
                 "ahead of the Nifty 500 over one month and three, and no more than 18% above the 50-day "
                 "average. A loss or a fall in sales in the last quarter, where one is on file, rules a "
                 "company out. Held about four months; after the first 15 sessions it is sold on a close "
                 "under its 50-day average." + _REPLAYED),
}
SETUP_EMPTY = {
    "short": ("No stock passes every screen today. A breakout from a tight base, in a strong industry, with "
              "profit not falling, is uncommon: in the test about one list in four was empty. An empty list "
              "is the answer, not a fault."),
    "breakout": ("No stock has broken out of a tightening base on heavy volume in the last five sessions "
                 "without already being stretched. The bases closest to breaking are listed below."),
    "technical": ("No stock in a rising trend has pulled back to its 20-day average and turned up in this "
                  "scan. That is common in a market falling hard and in one running hard."),
    "quick": ("No market leader is this oversold today. The setup needs a sharp fall in a stock that is in "
              "an uptrend and still holding its 50-day average; most days have a few, some have none."),
    "flow": "No sector could be ranked on money flow in this scan.",
    "emerging": "No company listed six to eighteen months passes the tests in this scan.",
}
SETUP_NOTE = {
    "short": ("Stocks on the verge of a breakout are shown under the list, to watch. In the test, buying "
              "before the breakout did no better than chance, so the list waits for it."),
    "quick": ("Held about a month. In the test about half the picks rose, but the average one made money "
              "after the cost of buying and selling, which the old few-day exit did not."),
    "breakout": ("Held about three months with no target: much of the average comes from the one pick in ten "
                 "that made 25% or more. Expect about half to fall."),
    "emerging": ("Listed six to eighteen months, so each has less history to judge by. Much of the average "
                 "comes from a few large winners; more than half the picks fell in the test."),
}


# What each weighted part of the results and long lists is ordered on, in
# words, in the order the page reads them. A part the recipe gives no weight
# is not named (_tab_method).
_ORDERED_ON = {
    "results": (("reaction", "how its stock moved that session against the average stock"),
                ("volume", "the volume behind the move"), ("growth", "the growth itself")),
    "long": (("quality", "returns and cash"), ("compounding", "three-year growth"),
             ("governance", "pledges and holdings"), ("valuation", "its valuation against its own industry"),
             ("trendq", "its year-long trend")),
}


def _ordered_on(key):
    """The weighted parts of a list's mix as a phrase: "a, b and c"."""
    mix = leaders.recipe_of(key).get("mix") or {}
    words = [w for part, w in _ORDERED_ON[key] if (mix.get(part) or 0) > 0]
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]


def _tab_method(key):
    """
    How one of the three fundamental lists is made, in words, from the recipe
    the engine is running now (leaders.MONTH, RESULTS, LONG), so the page
    never describes a threshold the engine does not use. None for any other
    list.
    """
    cfg = leaders.recipe_of(key)
    if cfg is None:
        return None
    if key == "month":
        floor = cfg["leader_floor"]
        pull = cfg.get("pull_mix") or {}
        pulled = (" and the week" if pull.get("dip") else "") if pull.get("dip21") else (
            " over the week" if pull.get("dip") else "")
        top = cfg.get("sector_top", 0.5)
        return (f"A stock is here when it is a market leader (a leader score of {floor * 100:.0f} or more out "
                "of 100), in an uptrend and outside the most volatile "
                "fifth" + ((", in an industry in the top half on money flow" if top == 0.5 else
                            f", in an industry in the top {top * 100:.0f}% on money flow")
                           if cfg["sector_gate"] else "")
                + (", with no loss and no fall in profit in its last quarter" if cfg["profit_guard"] else "")
                + (f", no results the market sold (more than {abs(cfg['bad_reaction']) * 100:.0f}% under the "
                   f"average stock that day) in the last {cfg['result_lookback']} sessions"
                   if cfg["result_guard"] else "")
                + f", and promoters pledging {cfg['pledge_max']:g}% of the company or less. It is ordered "
                + (f"on its pullback over the month{pulled}" if pull.get("dip21") else f"on its pullback{pulled}")
                + ", its closeness to the 52-week high, its last "
                "quarter's sales and margin growth (sales alone for a bank or lender), its industry's money flow and a live catalyst (heavy "
                "deliveries on a falling week, or a large order), with at most "
                f"{cfg['sector_cap']} stocks from one industry. A figure a company has not filed counts as "
                "the middle of the field.")
    if key == "results":
        floor = {"sma200_85": (f", nor more than {(1 - leaders.RESULTS_SMA200_FLOOR) * 100:.0f}% under its "
                               "200-day average"),
                 "sma50": ", nor under its 50-day average"}.get(cfg["floor"], "")
        return (f"Every liquid NSE company whose quarterly results were first priced in the last "
                f"{leaders.RESULTS_WINDOW} sessions is ranked against the others that reported, on "
                + _ordered_on("results")
                + ("" if any((cfg["mix"].get(k) or 0) > 0 for k in ("volume", "growth")) else " alone")
                + ((f". Only results that were real growth are listed: sales up {cfg['rev_min']:g}% or more on "
                    "a year ago, profit up and operating profit up with one-off items left out, other income "
                    f"no more than {cfg['other_income_max']:g}% of profit before tax, no exceptional gain over "
                    f"{cfg['exceptional_max'] * 100:.0f}% of it and cash from operations positive in the last "
                    "full year (for a bank or lender: sales, profit and the exceptional test only)")
                   if cfg["quality_gate"] else "")
                + f", and a stock not already up more than {cfg['chase_max'] * 100:.0f}% that day{floor}. With fewer "
                f"than {cfg['min_qualified']} such companies there is no list, and at most "
                f"{cfg['sector_cap']} come from one industry.")
    return ("A company is here when it is above its 200-day average and outside the most volatile fifth, made "
            f"money over the last four quarters, scores {cfg['f_score_min']} or more of 9 on Piotroski's "
            f"F-score and has promoters pledging {cfg['pledge_max']:g}% of it or less"
            + ((f"; it earns {cfg['roce_min']:g}% or more on its capital, with cash from operations at least "
                f"{cfg['cfo_to_pat_min']:g} times its profit and debt no more than {cfg['de_max']:g} times its "
                f"equity (a bank or lender: {cfg['roe_min_fin']:g}% or more on its equity), and its "
                "shareholders' equity is positive")
               if cfg["floors"] else "")
            + ((f"; and it is priced at a P/E of {cfg['pe_max']:g} or under, unless its PEG is "
                f"{cfg['peg_escape']:g} or under on profit growing {cfg['cagr_escape']:g}% a year")
               if cfg["valuation_ceiling"] else "")
            + ". It is ordered on " + _ordered_on("long") + ", with at most "
            f"{cfg['sector_cap']} stocks from one industry. A figure a company has not filed "
            + ("counts as the middle of the field."
               if any((cfg["mix"].get(k) or 0) > 0 for k in ("quality", "compounding", "governance", "valuation"))
               else "skips only the check that needs it."))


def _study_current(key):
    """
    Is the record in the study file the record of the recipe running now?
    The setup lists' records are the engine's own replay and always are. The
    three fundamental lists were rebuilt in December 2026: their record is the
    one research/fundamental_ideas_lab.py stamps with leaders.RECIPE, and until
    the study file carries that stamp the page shows none rather than the
    replaced lists' record beside the new ones.
    """
    if leaders.recipe_of(key) is None:
        return True
    return (leaders.TESTED or {}).get("recipe") == leaders.RECIPE


def _results_empty_text(reported, qualified, day):
    """Why the After results list is empty, and when it fills in: during a
    results season as more results are priced, else from the next one."""
    start, running = leaders.next_results_season(day)
    season = ("Companies are reporting now; the list fills in as more results are priced and pass its tests."
              if running else
              f"Companies report again from about {start.day} {start.strftime('%B')}; this list fills in then.")
    window, pool = leaders.RESULTS_WINDOW, leaders.RESULTS_MIN_POOL
    if not reported:
        return f"No liquid company's results were priced in the last {window} sessions. {season}"
    if reported < pool:
        return (f"Only {reported} liquid compan{'y has' if reported == 1 else 'ies have'} had results priced in "
                f"the last {window} sessions, and the list needs {pool} to rank. {season}")
    need = leaders.RESULTS["min_qualified"]
    if qualified >= need:
        return "Nothing passed every test in this scan."
    return (f"{reported} liquid companies had results priced in the last {window} sessions and {qualified} "
            f"passed every test; the list needs {need}. {season}")


def _watch_with_catalysts(rows, news_idx, max_mcap_cr=None, fund_idx=None):
    """The breakout watch list with each base's live catalyst, if any: a
    base with a fresh order or earnings call behind it is the one to watch."""
    out = []
    for r in rows:
        sym = str(r.get("symbol") or "").upper()
        if _is_oversized_cap(sym, r, max_mcap_cr, (fund_idx or {}).get(sym)):
            continue
        r = dict(r)
        c = catalysts(sym, (news_idx or {}).get(sym))
        tr = _transformation_for(sym)
        r["catalyst"] = (c["lines"][0] if c else
                         (f"{tr['reason']}: {tr['detail'][:70]}" if tr else None))
        out.append(r)
    return out


def _price_day(payload):
    """
    The session a scan priced its picks on: rows priced on any other day
    (a suspended stock, a feed that lagged) are left off its lists.

    Anchored to when the scan ran, not to the clock now. Anchoring to now
    emptied every list at 15:30 IST each trading day: the morning's scan,
    priced on the previous session, matched nothing once today's close made
    today the latest session, and the page said "Nothing passed every test"
    until an evening scan finished an hour or more later. The paper record
    (idea_outcomes.publish) keeps its own guard, so an old scan shown here is
    still never recorded as today's call; the staleness line says its age.
    """
    dates = (payload or {}).get("idea_dates")
    if dates is None:
        return None
    import idea_outcomes
    now = idea_outcomes.market.now()
    at = idea_outcomes.log._parse(payload.get("scanned_at_ist"))
    day = idea_outcomes.latest(min(at, now) if at else now).isoformat()
    seen = [d for d in dates.values() if d]
    if day in seen or not seen:
        return day
    # No row carries that session (the price feed had not settled when the
    # scan read it): the session most rows were priced on, not an empty page.
    return max(set(seen), key=lambda d: (seen.count(d), d))


def select_picks(payload: dict, key: str, limit: int = 15, max_mcap_cr: float = None) -> dict:
    """One of the tested lists, from a scan that carries leader ranks."""
    spec = leaders.LISTS[key]
    rows_all = payload.get("factor_universe") or payload.get("rankings") or []
    day = _price_day(payload)
    if day:
        rows_all = [r for r in rows_all if payload["idea_dates"].get(str(r.get("symbol")).upper()) == day]
    regime, _ok = _soft("regime", market_regime, None)
    regime = _attach_breadth_regime(regime, rows_all)
    outlook, _ok = _soft("sector_outlook", sector_outlook, {})
    hours = max(72, spec["hold_days"] * 24)
    (news_idx, headlines), _ok = _soft("news", lambda: _news_index(hours), ({}, []))
    try:
        tracked = tracker.tracked_symbols(source="manual") if tracker else set()
    except Exception:
        tracked = set()
    _leaders = _leaders_laggards(outlook)
    stale = _staleness(payload.get("scanned_at"))
    if stale and stale.get("days") is not None:
        limit_days = PICK_STALE_DAYS.get(key, PICK_STALE_DEFAULT)
        stale = dict(stale, warn=stale["days"] > limit_days)
        if stale["warn"]:
            stale["text"] = (f"This list is {stale['days']} days old. "
                             "Run a new scan before using it.")
    stale = _bar_staleness(stale, day, payload)
    called_on = _scan_date(payload.get("scanned_at"))

    cand_syms = [
        str(r.get("symbol") or "").upper()
        for r in rows_all
        if (((r.get("leader") or {}).get("lists") or {}).get(key) or {}).get("rank")
        and not _is_oversized_cap(r.get("symbol"), r, max_mcap_cr)
    ]
    live_quotes = _live_prices_for(cand_syms[:50])
    forensic_map = _forensic_traps_for(cand_syms[:50])

    exclude = set()
    other = spec.get("gives_way_to")
    if other in leaders.LISTS:
        o_hours = max(72, leaders.LISTS[other]["hold_days"] * 24)
        shown = _choose_picks(rows_all, other, limit, o_hours,
                              called_on=called_on, outlook=outlook, news_idx=news_idx,
                              live_quotes=live_quotes, forensic_map=forensic_map,
                              max_mcap_cr=max_mcap_cr)[0]
        exclude = {(t[0].get("symbol") or "").upper() for t in shown}

    # Evaluate catalysts & small/mid-cap growth upside across the wider qualified
    # pool BEFORE slicing to `limit` so an order-backed small/mid-cap (#6..#25)
    # is never dropped when the home page requests `limit=5`.
    wide_pool = bool(key in CATALYST_LISTS or max_mcap_cr is not None)
    pool_limit = max(int(limit), 25) if wide_pool else int(limit)
    removed_risk = []
    (picked, excluded_adverse, capped, gave_way, per_sector,
     universe, considered) = _choose_picks(
         rows_all, key, pool_limit, hours, exclude,
         called_on=called_on, outlook=outlook, news_idx=news_idx,
         live_quotes=live_quotes, forensic_map=forensic_map,
         removed_risk=removed_risk, max_mcap_cr=max_mcap_cr,
         apply_sector_cap=not wide_pool,
    )
    # A scan ranked under an earlier recipe (made before the last deploy) still
    # answers, but the tested record printed beside it would be another list's.
    stamps = _stamps(rows_all)
    recipe_current = stamps == {leaders.RECIPE}
    # And the study file must have measured the recipe this scan ran.
    study_current = _study_current(key)
    show_record = recipe_current and study_current
    upcoming_idx = _upcoming_results_index()
    deals_idx = _deals_index()
    chosen = []
    for r, entry, filing, adverse in picked:
        sym = (r.get("symbol") or "").upper()
        block = r.get("leader") or {}
        row = dict(r)
        if _split_since_filing(r, block.get("fundamentals")):
            block = dict(block, fundamentals=dict(block["fundamentals"], pe=None, peg=None, market_cap_cr=None))
            row["leader"] = block
        mcap_cr = _mcap_cr_of(sym, row=row)
        if mcap_cr is not None:
            row["market_cap_cr"] = mcap_cr
        tier, warn = liquidity_tier(row.get("avg_turnover_cr"))
        srow = _sector_row(outlook, row.get("sector"))
        order = _order_for(sym)
        trans = _transformation_for(sym)
        news_rows = (news_idx.get(sym) or [])[:3]
        cat_bundle = catalysts(sym, news_rows, order)
        policy = _policy_for(sym)
        deal = deals_idx.get(sym)
        upcoming = _upcoming_results_for(sym, upcoming_idx, filing)
        tw = sector_tailwind(sym)
        so = ({"state": srow.get("state"), "index_name": srow.get("index_name"),
               "rel_3m": (srow.get("relative") or {}).get("3M"),
               "rel_1m": (srow.get("relative") or {}).get("1M"),
               "above_200dma_pct": srow.get("above_200dma_pct"),
               "why": srow.get("state_why")} if srow else None)
        row.update({
            "list": key,
            "chart_setup": row.get("setup"), "chart_setup_key": row.get("setup_key"),
            "setup": spec["setup"], "setup_key": spec["setup_key"],
            "horizon": spec["hold_text"],
            "liquidity_tier": tier, "liquidity_note": warn,
            "tracked": sym in tracked,
            "pick_rank": entry["rank"],
            "young": bool(block.get("young")),
            "conviction": entry["score"], "rank_score": entry["score"],
            "why": entry.get("why") or [],
            # The breakout pattern, for the badge on a breakout pick.
            "pattern": breakout_pattern(block) if key == "breakout" else None,
            "evidence": _pick_evidence(key, block),
            "plan": leaders.plan(key, row.get("price"), called_on),
            "price_asof": day,
            "catalyst": filing, "filing": filing, "adverse_filing": adverse,
            # The result this stock was last priced on (ranked on, for the
            # results list; a dated fact on every other).
            "results": block.get("results"),
            # An order it disclosed lately, with its size against the
            # company's market value. A fact beside the pick; not ranked.
            "order": order,
            "transformation": trans,
            # The chart and the tape, as facts (see CHART_NOTE).
            "technicals": block.get("technicals"),
            "chart": chart_facts(block.get("technicals"), block.get("facts"),
                                 row.get("chart_pattern"), row.get("price")),
            "news": news_rows,
            "sector_outlook": so,
            # Its sector on Money Flow. A fact beside the pick; not ranked.
            "sector_tailwind": tw,
            # Live story & risk facts: shown on every list; only setup lists
            # (CATALYST_LISTS) reorder on catalyst score.
            "catalysts": cat_bundle,
            "policy": policy,
            "deal": deal,
            "upcoming_results": upcoming,
            "story": _row_story(order=order, policy=policy, deal=deal,
                                cat_bundle=cat_bundle, results=block.get("results"),
                                transformation=trans),
        })
        row["cautions"] = _row_cautions(key, row, block, upcoming=upcoming, policy=policy, deal=deal)
        if sym in live_quotes and _finite_num(row.get("price")) and float(row["price"]) > 0:
            row["live_price"] = round(float(live_quotes[sym]), 2)
            row["live_move_from_scan_pct"] = round((float(live_quotes[sym]) / float(row["price"]) - 1.0) * 100.0, 2)
        if any(_is_adverse_story(st) for st in (news_idx.get(sym) or ())[:3]):
            if len(row["cautions"]) < 2 and not any(c.get("code") == "adverse_press" for c in row["cautions"]):
                row["cautions"] = [{"code": "adverse_press", "label": "Negative press",
                                    "detail": "Recent press headline carries negative or cautionary wording.",
                                    "tone": "warn"}] + list(row["cautions"])[:1]
        band = "High" if entry["score"] >= 85 else ("Moderate" if entry["score"] >= 70 else "Speculative")
        row["conviction_band"] = band
        row["conviction_why"] = f"Ranked {entry['rank']} of the stocks that passed every gate."
        row["thesis"] = spec["idea"]
        chosen.append(row)

    def _cat_boost(r):
        sc = float(((r.get("catalysts") or {}).get("score")) or 0.0)
        base = sc if sc >= CATALYST_REORDER_MIN else 0.0
        tr = r.get("transformation") or {}
        if tr.get("confirmed"):
            base += 1.2
        elif tr:
            base += 0.5
        return round(base, 2)

    def _smid_upside_boost(r):
        if max_mcap_cr is None:
            return 0.0
        boost = _cat_boost(r)
        f = ((r.get("leader") or {}).get("fundamentals")) or {}
        rev = leaders._finite(f.get("revenue_yoy_pct"))
        pat = leaders._finite(f.get("pat_yoy_pct"))
        roce = leaders._finite(f.get("roce_pct"))
        mc = r.get("market_cap_cr")
        if rev is not None and rev >= 25.0:
            boost += 0.6 if rev < 50.0 else 1.0
        if pat is not None and pat >= 30.0:
            boost += 0.6 if pat < 70.0 else 1.0
        if roce is not None and roce >= 20.0:
            boost += 0.4
        if _finite_num(mc) and float(mc) <= 15000.0 and ((rev or 0) >= 20.0 or (pat or 0) >= 25.0):
            boost += 0.5
        return round(boost, 2)

    cat_reordered = False
    if max_mcap_cr is not None and chosen:
        if any(_smid_upside_boost(r) > 0 for r in chosen):
            chosen.sort(key=lambda r: (-_smid_upside_boost(r), r["pick_rank"]))
            cat_reordered = any(_cat_boost(r) > 0 for r in chosen[:int(limit)])
    elif key in CATALYST_LISTS and any(_cat_boost(r) > 0 for r in chosen):
        # Picks with a verified material catalyst (order >=1% MCap, confirmed
        # expansion, or positive rated concall brief) come first; lone press
        # mentions never jump rank.
        chosen.sort(key=lambda r: (-_cat_boost(r), r["pick_rank"]))
        cat_reordered = True

    if wide_pool:
        trimmed, per_sector, capped = [], {}, 0
        for r in chosen:
            if len(trimmed) >= int(limit):
                break
            sec = r.get("sector") or "Unknown"
            if (key != "flow" and sec != "Unknown"
                    and per_sector.get(sec, 0) >= sector_cap_for(r.get("symbol"), PICK_SECTOR_CAP)):
                capped += 1
                continue
            per_sector[sec] = per_sector.get(sec, 0) + 1
            trimmed.append(r)
        chosen = trimmed

    # Attach live Price Action Entry / Stop / Target timing + 18-bar mini-chart
    # directly onto each Ideas pick (zero network calls — reads in-memory feed).
    try:
        import price_action as _pa
        pa_map = _pa.timing_for([r.get("symbol") for r in chosen])
        for r in chosen:
            pa_t = pa_map.get(str(r.get("symbol") or "").upper())
            if pa_t:
                r["price_action"] = pa_t
    except Exception:
        pass

    notes = []
    if max_mcap_cr is not None:
        notes.append(f"Small & mid-cap focus active (≤ ₹{int(max_mcap_cr):,} Cr market cap), "
                     "prioritising agile high-growth & catalyst-backed businesses with room to run.")
    if cat_reordered:
        notes.append("Picks with a fresh catalyst (an order worth 1% or more of the company, a capacity milestone "
                     "or a high-conviction earnings call) are shown first. Catalysts were not part of the test: "
                     "there is no history of them to test on, so they reorder the list and never choose it.")
    if excluded_adverse:
        notes.append("Removed for a serious adverse filing: "
                     + ", ".join(f"{e['symbol']} ({e['category']})" for e in excluded_adverse[:4]) + ".")
    if removed_risk:
        notes.append("Filtered out by the risk checks: "
                     + ", ".join(f"{e['symbol']} ({e['reason']})" for e in removed_risk[:4]) + ".")
    caps = money_flow_caps()
    if capped:
        notes.append(f"{capped} more qualified but would have put more than "
                     f"{PICK_SECTOR_CAP} names in one sector."
                     if not caps.get("on") else
                     f"{capped} more qualified but would have put too many names in one sector "
                     f"(the cap is {caps.get('top')} for a sector in the top quarter on money "
                     f"flow, {caps.get('bottom')} for the bottom quarter, {PICK_SECTOR_CAP} otherwise).")
    if other in leaders.LISTS:
        notes.append(f"Stocks on the {leaders.LISTS[other]['label'].lower()} list are left off "
                     "this one, so the two lists show different stocks.")
    if not recipe_current:
        # Only the three lists by holding time were rebuilt: a setup list's
        # picks are chosen as they were, and only its record is held back.
        notes.append("This scan was ranked with an earlier recipe: these picks were chosen the earlier "
                     "way, not as described above, and its tested record is not shown. The next scan "
                     "ranks it the current way." if leaders.recipe_of(key) is not None else
                     "This scan was ranked with an earlier recipe, so its tested record is not shown. "
                     "The next scan ranks it the current way.")
    elif not study_current:
        notes.append("This list was rebuilt on company filings in December 2026 and the replay of the new "
                     "recipe is not in the study file yet, so no tested record is shown beside it.")
    event = spec.get("event") == "results"
    held = [((r.get("leader") or {}).get("results") or {}) for r in rows_all]
    reported = max([h.get("reported") or 0 for h in held] or [0])
    qualified = max([h.get("qualified") or 0 for h in held] or [0])
    empty_text = "Nothing passed every test in this scan."
    # An earlier recipe counted no results against the tests above, so its
    # counts would say none passed them.
    if event and not chosen and recipe_current:
        empty_text = _results_empty_text(reported, qualified, called_on)
    setup = spec.get("kind") == "setup"
    if setup and not chosen:
        empty_text = SETUP_EMPTY.get(key, empty_text)
    if setup and chosen and SETUP_NOTE.get(key):
        notes.append(SETUP_NOTE[key])
    young_shown = [r.get("symbol") for r in chosen if (r.get("leader") or {}).get("young")]
    if young_shown and not setup:
        notes.append("Listed under a year, ranked on six months of prices in place of twelve: "
                     + ", ".join(young_shown[:6]) + ". In the test such companies led the average "
                     "stock on this list in both halves.")
    if event and chosen and recipe_current:
        notes.append(f"{reported} liquid companies had results priced in the last "
                     f"{leaders.RESULTS_WINDOW} sessions and {qualified} passed every test of real growth; "
                     "these are ranked on the day's move against the average stock, the volume behind it "
                     "and the growth itself.")
    if not chosen:
        notes.append(empty_text)

    return {
        "available": True,
        "degraded": [],
        "method_key": "tested_lists",
        "list": key,
        "horizon": key,
        "label": spec["label"],
        "idea": spec["idea"],
        "hold_text": spec["hold_text"],
        "exit_pct": spec["exit_pct"],
        "note": spec["idea"],
        "horizon_note": ((f"{spec['idea']} Sell at the first close above the 5-day average or after "
                          f"{spec['hold_sessions']} sessions; leave on a close {spec['exit_pct']:.0f}% under the call price.")
                         if spec.get("sell_rule") == "sma5" else
                         (f"{spec['idea']} Hold {spec['hold_text']}; after the first "
                          f"{spec.get('trail_after', 15)} sessions sell on a close under the 50-day average; "
                          f"leave at any time on a close {spec['exit_pct']:.0f}% under the call price.")
                         if spec.get("sell_rule") == "sma50" else
                         (f"{spec['idea']} Hold {spec['hold_text']}; leave on a close "
                          f"{spec['exit_pct']:.0f}% under the call price.")),
        "tested": tested_record(key) if show_record else None,
        # Each pick carries a mark above its price (plan.aim). This is what the
        # study found on selling there, for the lists it tested that way.
        "target_test": leaders.target_tested(key) if show_record else None,
        "recipe_current": recipe_current,
        # The stamp the rows were ranked under, so the call log can date a
        # rebuilt list from its first scan (call_log.recipe_since).
        "recipe": next(iter(stamps)) if len(stamps) == 1 else None,
        "study_current": study_current,
        # The study's header only. Its tables are in research/ideas-study.json;
        # sending them with every list would triple the response for nobody.
        "study": {k: (leaders.TESTED or {}).get(k) for k in
                  ("generated", "source", "from", "to", "sessions", "companies",
                   "universe", "universe_median", "rules")},
        "lists": [{"key": k, "label": leaders.LISTS[k]["label"],
                   "hold_text": leaders.LISTS[k]["hold_text"],
                   "group": "setup" if k in leaders.SETUPS else "horizon"} for k in leaders.ALL],
        "kind": spec.get("kind") or "horizon",
        "sell_rule": spec.get("sell_rule"),
        # Every sector ranked on money flow, for the money-flow list's table.
        "sector_flow": (payload.get("sector_flow") or []) if key == "flow" else None,
        "flow_sectors": leaders.FLOW_SECTORS if key == "flow" else None,
        # Tight bases not yet broken, nearest their top first: the breakout
        # list's waiting room. Watched, not picked.
        "watch": (_watch_with_catalysts(payload.get("breakout_watch") or [], news_idx,
                                        max_mcap_cr=max_mcap_cr, fund_idx=_fundamental_index(payload))
                  if key == "breakout" else
                  # A scan from before December 2026 has no short_watch; its
                  # breakout_watch was the short list's own.
                  (payload.get("short_watch") if "short_watch" in payload else payload.get("breakout_watch") or [])
                  if key == "short" else None),
        "primary": [{"key": k, "label": leaders.LISTS[k]["label"]} for k in leaders.PRIMARY],
        "scanned_at": payload.get("scanned_at"),
        "staleness": stale,
        "partial": bool(payload.get("partial")),
        "scored": payload.get("scored"),
        "universe_source": payload.get("universe_source"),
        "universe": universe,
        "regime": regime,
        # What the test found for this list in a market like today's. The page
        # shows this where it used to show a warning the test did not bear out.
        "market_test": market_test(key, regime) if show_record else None,
        # On a setup list the chart IS the reason, so the disclaimer is dropped.
        "chart_note": None if spec.get("kind") == "setup" else CHART_NOTE,
        "empty_text": None if chosen else empty_text,
        "event": spec.get("event"),
        "market_context": {"regime": regime, "leaders": _leaders[0], "laggards": _leaders[1],
                           "sectors_measured": _leaders[2], "headlines": headlines},
        "weights": leaders.mix_of(key),
        "conviction_floor": 0,
        "layers": {"sector_outlook": bool(outlook), "market_regime": bool(regime),
                   "news": bool(news_idx or headlines), "filings": ann is not None,
                   "track_record": False},
        "sector_mix": sorted(per_sector.items(), key=lambda kv: -kv[1]),
        "sector_cap": PICK_SECTOR_CAP,
        "money_flow_caps": caps,
        "expectancy_applied": False,
        "selection_notes": notes,
        "excluded_adverse": excluded_adverse,
        "rows": chosen,
        "count": len(chosen),
        "considered": considered,
        "gives_way_to": other if other in leaders.LISTS else None,
        "gave_way": gave_way,
        "method": (SETUP_METHOD[key] if key in SETUP_METHOD else
                   _tab_method(key) or
                   ("Every liquid NSE stock is ranked on the measurements in the ledger. "
                    "The list is the top of that ranking after its gates.")),
    }


def _fundamental_index(payload):
    """Map SYMBOL -> scan row (composite, name, sector, leader, forensic) for honest badges."""
    out = {}
    for src in ((payload or {}).get("factor_universe") or [], (payload or {}).get("rankings") or []):
        for r in src:
            if not isinstance(r, dict):
                continue
            sym = str(r.get("symbol") or "").strip().upper()
            if sym and sym not in out:
                out[sym] = r
    return out


def _tape_context(snaps, day, regime, news_idx, upcoming_idx, live_alerts):
    """Use the same dated evidence and exclusions for the lists and the overlap panel."""
    hours = 72
    # Avoid mutating the shared scan while attaching late data.
    snaps = {sym: dict(r) for sym, r in snaps.items()}
    for sym, r in snaps.items():
        benchmark = ((regime or {}).get("index20") or {}).get(r.get("asof"))
        if benchmark is not None and r.get("ret20d_pct") is not None:
            r.update(relative20=round(r["ret20d_pct"]-benchmark, 2), benchmark=BENCHMARK)
        if r.get("confirmed_dip"):
            result = upcoming_idx.get(sym) or {}
            if result.get("days_away") is not None and result["days_away"] <= 5:
                r["event_risk"] = "Results within five days"
            if any(re.search(r"\b(fraud|default|downgrade|ban|probe|penalty|resignation|loss|recall)\b",
                             story.get("title") or "", re.I) for story in _recent_news(news_idx.get(sym), hours)):
                r["event_risk"] = "Review recent negative headlines"
    # Delivery may be published after the closing price pass.
    delivery_idx = {}
    if day and snaps:
        import scan
        delivery_idx = scan.tape_delivery(snaps, day)

    # Serious adverse regulatory filings, crash/fraud headlines, forensic TRAPs
    # and live post-scan price breakdowns still exclude.
    excluded_adverse = []
    adverse_syms = set()
    all_syms = sorted(
        set(snaps) | {str(a.get("symbol")).upper() for a in (live_alerts or []) if isinstance(a, dict) and a.get("symbol")}
    )
    live_quotes = _live_prices_for(all_syms[:80])
    forensic_map = _forensic_traps_for(all_syms[:80])
    for sym in all_syms:
        filing = _filing_for(sym, hours, None)
        if filing and filing.get("direction") == "adverse" and filing.get("importance") in HARD_EXCLUDE_ADVERSE:
            adverse_syms.add(sym)
            excluded_adverse.append({
                "symbol": sym, "name": (snaps.get(sym) or {}).get("name") or sym,
                "category": filing.get("category"), "headline": filing.get("headline"),
                "line": filing.get("line"),
            })
            continue
        crash_why = _crash_news_reason((news_idx or {}).get(sym), hours=hours)
        if crash_why:
            adverse_syms.add(sym)
            excluded_adverse.append({
                "symbol": sym, "name": (snaps.get(sym) or {}).get("name") or sym,
                "category": "Adverse news", "headline": crash_why, "line": crash_why,
            })
            continue
        ft = forensic_map.get(sym)
        if isinstance(ft, dict) and ft.get("available") and ft.get("verdict") == "TRAP":
            adverse_syms.add(sym)
            excluded_adverse.append({
                "symbol": sym, "name": (snaps.get(sym) or {}).get("name") or sym,
                "category": "Forensic trap", "headline": f"Forensic score {ft.get('score')}/100",
                "line": "Statutory filing forensic TRAP",
            })
            continue
        snap = snaps.get(sym) or {}
        snap_px = snap.get("price")
        ltp = live_quotes.get(sym)
        if _finite_num(snap_px) and float(snap_px) > 0 and _finite_num(ltp) and float(ltp) > 0:
            move_live = (float(ltp) / float(snap_px) - 1.0) * 100.0
            low5 = snap.get("low5")
            if move_live <= LIVE_DRAWDOWN_VETO_PCT or (_finite_num(low5) and float(ltp) <= float(low5) * 0.99):
                adverse_syms.add(sym)
                excluded_adverse.append({
                    "symbol": sym, "name": snap.get("name") or sym,
                    "category": "Live breakdown",
                    "headline": f"Down {abs(move_live):.1f}% live since scan",
                    "line": f"Live ₹{float(ltp):,.2f} vs scan ₹{float(snap_px):,.2f}",
                })
                continue
        # Reject failed shooting-star / distribution climax blow-off candles on tape lists
        # (using 20D rvol so dormant small-caps waking up with high rvol_quiet and strong
        # high-of-day closes like IVALUE Flag Break are preserved).
        rvol_20d = float(snap.get("rvol") or 0.0) if snap else 0.0
        chg1d = float(snap.get("chg1d_pct") or 0.0) if snap else 0.0
        wick = float(((snap.get("signals") or {}).get("wick")) or 0.0) if snap else 0.0
        if rvol_20d >= 15.0 and (wick >= 0.48 or chg1d <= -1.0):
            adverse_syms.add(sym)
            excluded_adverse.append({
                "symbol": sym, "name": snap.get("name") or sym,
                "category": "Climax rejection",
                "headline": f"{rvol_20d:.1f}× volume rejection candle ({chg1d:+.1f}%)",
                "line": "Heavy-volume upper-wick / red rejection — skipped",
            })

    return snaps, delivery_idx, adverse_syms, excluded_adverse, live_quotes


def _dated_deals(deals_by_name, snaps):
    out = {}
    for sym, deal in deals_by_name.items():
        raw = str(deal.get("as_on") or "").strip().split(" ")[0]
        for fmt in ("%Y-%m-%d", "%d-%b-%Y", "%d-%m-%Y", "%d/%m/%Y"):
            try:
                date = dt.datetime.strptime(raw[:11], fmt).date().isoformat()
            except ValueError:
                continue
            if date == (snaps.get(sym) or {}).get("asof"):
                out[sym] = dict(deal, date=date)
            break
    return out


def select_tape_picks(payload: dict, key: str, limit: int = 5, live_alerts=None,
                      max_mcap_cr: float = None) -> dict:
    """
    Daily technical momentum and swing picks for the five Technicals
    & Charts lists (breakout, technical, quick, flow, emerging).

    Zero fundamental/score vetoes: low-score runners like IVALUE are never
    blocked — instead they carry an honest Pure Momentum · Tight Exit tag so
    the trader knows to manage them with strict stop discipline.
    """
    spec = tape_ideas.TAPE_SPECS[key]
    snaps = tape_ideas.available_snaps(payload)
    day = _price_day(payload)
    if day:
        snaps = {s: r for s, r in snaps.items() if r.get("asof") == day}
    fund_idx = _fundamental_index(payload)
    if max_mcap_cr is not None:
        snaps = {s: r for s, r in snaps.items()
                 if not _is_oversized_cap(s, r, max_mcap_cr, fund_idx.get(s))}
        if live_alerts:
            live_alerts = [a for a in live_alerts if not (
                isinstance(a, dict) and _is_oversized_cap(a.get("symbol"), a, max_mcap_cr, fund_idx.get(str(a.get("symbol") or "").upper()))
            )]
    # A persisted pre-upgrade feed lacks the new confirmation rules. Do not
    # put those observations in the new paper record during rollout.
    previous_feed = any(not r.get("signals") for r in snaps.values())
    if not snaps and not (live_alerts and key in ("breakout", "flow")):
        return {
            "recipe": tape_ideas.signals.RECIPE, "historical": tape_ideas.HISTORICAL.get(key),
            "available": True, "degraded": [], "method_key": "tested_lists", "engine": "tape",
            "list": key, "horizon": key, "label": spec["label"], "idea": spec["idea"],
            "hold_text": spec["hold_text"], "exit_pct": spec["exit_pct"], "rows": [], "count": 0,
            "empty_text": ("No eligible setups with complete prices and volume for " + day + "."
                           if day else spec["empty"]), "method": spec["method"],
        }

    regime, _ok = _soft("regime", market_regime, None)
    regime = _attach_breadth_regime(
        regime, (payload or {}).get("factor_universe") or (payload or {}).get("rankings") or []
    )
    outlook, _ok = _soft("sector_outlook", sector_outlook, {})
    hours = 72
    (news_idx, headlines), _ok = _soft("news", lambda: _news_index(hours), ({}, []))
    try:
        tracked = tracker.tracked_symbols(source="manual") if tracker else set()
    except Exception:
        tracked = set()
    _leaders = _leaders_laggards(outlook)
    stale = _staleness((payload or {}).get("scanned_at"))
    if stale and stale.get("days") is not None:
        limit_days = PICK_STALE_DAYS.get(key, PICK_STALE_DEFAULT)
        stale = dict(stale, warn=stale["days"] > limit_days)
        if stale["warn"]:
            stale["text"] = f"This list is {stale['days']} days old. Run a new scan before using it."
    stale = _bar_staleness(stale, day, payload)
    called_on = _scan_date((payload or {}).get("scanned_at"))

    deals_idx = _dated_deals(_deals_index(), snaps)
    upcoming_idx = _upcoming_results_index()
    snaps, delivery_idx, adverse_syms, excluded_adverse, live_quotes = _tape_context(
        snaps, day, regime, news_idx, upcoming_idx, live_alerts)

    lim = max(1, min(int(limit or tape_ideas.DEFAULT_LIMIT), 10))
    pool_lim = max(lim, 12) if max_mcap_cr is not None else lim
    regime_weak = bool(
        regime and (
            regime.get("traffic_light") == "red"
            or (regime.get("pct_vs_50dma") is not None and regime["pct_vs_50dma"] < -1.5)
        )
    )
    chosen = tape_ideas.rank_list(
        key, snaps, limit=pool_lim, sector_cap=tape_ideas.DEFAULT_SECTOR_CAP,
        deals_idx=deals_idx, delivery_idx=delivery_idx, live_alerts=live_alerts,
        fundamental_idx=fund_idx, exclude_adverse=adverse_syms,
        called_on=called_on, regime_weak=regime_weak,
    )

    if previous_feed:
        stale = {"warn": True, "text": "Previous scan preview. Updated rules apply after the next full scan."}

    filtered_chosen = []
    for row in chosen:
        sym = row["symbol"]
        ltp = live_quotes.get(sym)
        stop_lvl = ((row.get("plan") or {}).get("stop")) or ((row.get("timing") or {}).get("invalidation"))
        if _finite_num(ltp) and float(ltp) > 0 and _finite_num(stop_lvl) and float(ltp) <= float(stop_lvl):
            excluded_adverse.append({
                "symbol": sym, "name": row.get("name") or sym,
                "category": "Live stop breach",
                "headline": f"Live ₹{float(ltp):,.2f} breached stop ₹{float(stop_lvl):,.2f}",
                "line": "Invalidated live",
            })
            continue
        mcap_cr = _mcap_cr_of(sym, row=row, fund_row=fund_idx.get(sym))
        if mcap_cr is not None:
            row["market_cap_cr"] = mcap_cr
        tier, warn = liquidity_tier(row.get("avg_turnover_cr"))
        srow = _sector_row(outlook, row.get("sector"))
        order = _order_for(sym)
        trans = _transformation_for(sym)
        news_rows = (news_idx.get(sym) or [])[:3]
        cat_bundle = catalysts(sym, news_rows, order)
        policy = _policy_for(sym)
        deal = deals_idx.get(sym)
        filing = _filing_for(sym, hours, None)
        upcoming = _upcoming_results_for(sym, upcoming_idx, filing)
        tw = sector_tailwind(sym)
        so = ({"state": srow.get("state"), "index_name": srow.get("index_name"),
               "rel_3m": (srow.get("relative") or {}).get("3M"),
               "rel_1m": (srow.get("relative") or {}).get("1M"),
               "above_200dma_pct": srow.get("above_200dma_pct"),
               "why": srow.get("state_why")} if srow else None)
        row.update({
            "liquidity_tier": tier, "liquidity_note": warn,
            "tracked": sym in tracked,
            "catalyst": filing, "filing": filing,
            "adverse_filing": bool(filing and filing.get("direction") == "adverse"),
            "order": order, "transformation": trans, "news": news_rows,
            "sector_outlook": so, "sector_tailwind": tw,
            "catalysts": cat_bundle, "policy": policy,
            "deal": deal, "upcoming_results": upcoming,
            "story": _row_story(order=order, policy=policy, deal=deal,
                                cat_bundle=cat_bundle, transformation=trans),
        })
        if _finite_num(ltp) and _finite_num(row.get("price")) and float(row["price"]) > 0:
            row["live_price"] = round(float(ltp), 2)
            row["live_move_from_scan_pct"] = round((float(ltp) / float(row["price"]) - 1.0) * 100.0, 2)
        cautions = list(row.get("cautions") or [])
        if upcoming and upcoming.get("days_away") is not None and upcoming["days_away"] <= 5:
            cautions.append({
                "code": "results_soon", "tone": "warn",
                "label": f"Results in {upcoming['days_away']}d",
                "detail": f"Results scheduled {upcoming.get('date')}: event gap risk.",
            })
        row["cautions"] = cautions[:2]
        filtered_chosen.append(row)

    def _tape_cat_prio(r):
        sc = float(((r.get("catalysts") or {}).get("score")) or 0.0)
        boost = sc if sc >= CATALYST_REORDER_MIN else 0.0
        tr = r.get("transformation") or {}
        if tr.get("confirmed"):
            boost += 1.5
        elif tr:
            boost += 0.6
        return boost

    if any(_tape_cat_prio(r) > 0 for r in filtered_chosen):
        def _t_key(r):
            if r.get("live_now"):
                return (0, 0.0, r.get("pick_rank") or 1)
            st = (r.get("timing") or {}).get("state")
            grp = 1 if st in ("confirmed", "near_trigger") else (2 if st == "developing" else 3)
            return (grp, -_tape_cat_prio(r), r.get("pick_rank") or 1)
        filtered_chosen.sort(key=_t_key)

    chosen = filtered_chosen[:lim]
    per_sector = {}
    for idx, row in enumerate(chosen, 1):
        row["pick_rank"] = idx
        sec = row.get("sector") or "Unknown"
        if sec != "Unknown":
            per_sector[sec] = per_sector.get(sec, 0) + 1

    try:
        import price_action as _pa
        pa_map = _pa.timing_for([r.get("symbol") for r in chosen])
        for r in chosen:
            pa_t = pa_map.get(str(r.get("symbol") or "").upper())
            if pa_t:
                r["price_action"] = pa_t
    except Exception:
        pass

    notes = [
        f"Up to {lim} matches per setup, at most two per known sector. "
        "Confirmed signals, developing patterns and extended moves are labelled separately."
    ]
    if max_mcap_cr is not None:
        notes.insert(0, f"Small & mid-cap focus active (≤ ₹{int(max_mcap_cr):,} Cr market cap), "
                        "highlighting agile coils, flags and catalyst-backed breakouts.")
    if regime_weak:
        notes.append("Weak market throttle active: capped at up to 2 relative-strength leaders while Nifty sits below its 50-day average.")
    if any(r.get("live_now") for r in chosen):
        notes.append("Live session breakouts firing right now are highlighted at the top with a LIVE NOW badge.")
    if excluded_adverse:
        notes.append("Removed for a serious adverse filing: "
                     + ", ".join(f"{e['symbol']} ({e['category']})" for e in excluded_adverse[:4]) + ".")
    if not chosen:
        notes.append(spec["empty"])

    return {
        "available": True,
        "degraded": [],
        "method_key": "tested_lists",
        "engine": "tape",
        "list": key,
        "horizon": key,
        "label": spec["label"],
        "idea": spec["idea"],
        "hold_text": spec["hold_text"],
        "exit_pct": spec["exit_pct"],
        "note": spec["idea"],
        "horizon_note": f"{spec['idea']} Typical horizon {spec['hold_text']}. See individual risk levels.",
        "tested": None,
        "target_test": None,
        "recipe_current": not previous_feed,
        "recipe": "tape-preview" if previous_feed else tape_ideas.signals.RECIPE,
        "historical": tape_ideas.HISTORICAL.get(key),
        "study_current": True,
        "lists": [{"key": k, "label": leaders.LISTS[k]["label"],
                   "hold_text": (tape_ideas.TAPE_SPECS[k]["hold_text"] if k in tape_ideas.TAPE_SPECS else leaders.LISTS[k]["hold_text"]),
                   "group": "setup" if k in leaders.SETUPS else "horizon"} for k in leaders.ALL],
        "kind": "setup",
        "sector_flow": ((payload or {}).get("sector_flow") or []) if key == "flow" else None,
        "watch": (_watch_with_catalysts((payload or {}).get("breakout_watch") or [], news_idx,
                                        max_mcap_cr=max_mcap_cr, fund_idx=fund_idx)
                  if key == "breakout" else None),
        "scanned_at": (payload or {}).get("scanned_at"),
        "staleness": stale,
        "partial": bool((payload or {}).get("partial")),
        "scored": (payload or {}).get("scored"),
        "universe_source": (payload or {}).get("universe_source"),
        "universe": len(snaps),
        "regime": regime,
        "market_context": {"regime": regime, "leaders": _leaders[0], "laggards": _leaders[1],
                           "sectors_measured": _leaders[2], "headlines": headlines},
        "layers": {"sector_outlook": bool(outlook), "market_regime": bool(regime),
                   "news": bool(news_idx or headlines), "filings": ann is not None,
                   "track_record": False},
        "sector_mix": sorted(per_sector.items(), key=lambda kv: -kv[1]),
        "sector_cap": tape_ideas.DEFAULT_SECTOR_CAP,
        "selection_notes": notes,
        "excluded_adverse": excluded_adverse,
        "empty_text": None if chosen else spec["empty"],
        "rows": chosen,
        "count": len(chosen),
        "considered": len(snaps),
        "method": spec["method"],
    }


def select(payload: dict, horizon: str = "short", limit: int = 15,
           min_tier: str = "moderate", include_thin: bool = False,
           min_conviction: float = None, tape: bool = None,
           live_alerts=None, max_mcap_cr: float = None) -> dict:
    """
    Build the Ideas list from an existing scan payload.

    Returns fewer rows than `limit` when fewer genuinely qualify. That is the
    point: an empty week is information, and padding destroys it.
    """
    # A scan that carries leader ranks serves the tested lists. A scan
    # from before they existed still answers with the old short and medium
    # lists, so a deploy never blanks the page while the next scan runs.
    key = leaders.resolve(horizon) if leaders is not None else None
    if (key and tape_ideas is not None and key in tape_ideas.TAPE_LISTS
            and tape is True):
        return select_tape_picks(payload, key, limit=min(int(limit or 5), 10),
                                 live_alerts=live_alerts, max_mcap_cr=max_mcap_cr)
    if key and has_picks(payload):
        return select_picks(payload, key, limit=limit, max_mcap_cr=max_mcap_cr)
    if key and horizon not in HORIZONS:
        # The old short list held what the weeks-to-months names meant when
        # that scan was made; week and momentum now resolve to month and
        # long, so they are read by the name they were asked for.
        asked = str(horizon or "").strip().lower()
        horizon = "short" if (key in ("month", "short") or asked in _LEGACY_SHORT_NAMES) else "medium"
    h = HORIZONS.get(horizon)
    if not h:
        raise ValueError("horizon must be one of " + ", ".join(leaders.ALL if leaders is not None else HORIZONS))

    floor = MIN_CONVICTION if min_conviction is None else float(min_conviction)
    weights = h["weights"]
    rankings = payload.get("rankings") or []

    # Each of these reaches a feed. None of them may hold the request open —
    # see the deadline note above. A feed that misses its deadline scores
    # neutral and is named in the notes, exactly as a feed that raises does.
    regime, regime_ok = _soft("regime", market_regime, None)
    outlook, outlook_ok = _soft("sector_outlook", sector_outlook, {})
    (news_idx, headlines), news_ok = _soft(
        "news", lambda: _news_index(h["news_hours"]), ({}, []))
    slow = [name for name, ok in (("market regime", regime_ok),
                                  ("sector outlook", outlook_ok),
                                  ("news", news_ok)) if not ok]
    # Local reads — the ledger is on disk, so these are not on a deadline. They
    # ARE guarded, which they were not: these two were the only calls in this
    # function that could take the whole endpoint down, because every other
    # feed here already fails soft. A ledger that will not parse should cost
    # the track-record factor and the Tracking labels, not the Ideas tab.
    try:
        record = tracker.expectancy_detail() if tracker else {}
    except Exception:
        record = {}
    # "manual" on purpose: the Add button must reflect YOUR tracker. Counting
    # the scanner's automatic rows marked names as tracked that the user had
    # never added and could not see in their own list.
    try:
        tracked = tracker.tracked_symbols(source="manual") if tracker else set()
    except Exception:
        tracked = set()
    stale = _staleness(payload.get("scanned_at"))
    _leaders = _leaders_laggards(outlook)

    stale_penalty = 0.0
    if stale and stale.get("days"):
        stale_penalty = min(h["max_stale_penalty"],
                            max(0, stale["days"] - STALE_DAYS) * h["stale_penalty_per_day"])

    max_rank = TIER_RANK.get(min_tier, 1)
    if include_thin:
        max_rank = 3

    pool, dropped_thin, dropped_unknown = [], 0, 0
    excluded_adverse = []
    for r in rankings:
        if r.get("setup_key") not in h["keys"]:
            continue
        tier, warn = liquidity_tier(r.get("avg_turnover_cr"))
        if TIER_RANK[tier] > max_rank:
            if tier == "unknown":
                dropped_unknown += 1
            else:
                dropped_thin += 1
            continue

        row = dict(r)
        sym = (row.get("symbol") or "").upper()
        key = row.get("setup_key")
        row["liquidity_tier"] = tier
        row["liquidity_note"] = warn
        row["tracked"] = sym in tracked

        # ---- the seven factors, each 0..1 with its own sentence -------------
        fit = _fit_of(row)
        fit_q = max(0.0, min(1.0, fit / 100.0))
        comp = row.get("composite")
        comp_q = max(0.0, min(1.0, (float(comp) if comp is not None else 0) / 100.0))

        srow = _sector_row(outlook, row.get("sector"))
        sec_q, sec_why = _sector_quality(srow, horizon)

        reg_q, reg_why = _regime_quality(regime, key)

        filing = _filing_for(sym, h["news_hours"], h["catalyst_categories"])
        stories = news_idx.get(sym) or []
        cat_q, cat_why, cat_stories, adverse = _catalyst_quality(filing, stories, h["news_hours"])

        if adverse and (filing or {}).get("importance") in HARD_EXCLUDE_ADVERSE:
            excluded_adverse.append({
                "symbol": sym, "name": row.get("name"),
                "category": filing.get("category"),
                "headline": filing.get("headline"),
                "line": filing.get("line"),
                "setup_fit": row.get("setup_fit"),
            })
            continue

        liq_q = TIER_QUALITY.get(tier, 0.4)
        rec_q, rec_why = _record_quality(record, key)

        factors = [
            ("Setup fit", "fit", fit_q, f"Fit {round(fit)}/100 against the {row.get('setup') or 'archetype'} template."),
            ("Engine composite", "composite", comp_q,
             f"Composite {comp if comp is not None else '—'}/100 from the technical and fundamental engines."),
            ("Sector outlook", "sector", sec_q, sec_why),
            ("Market regime", "regime", reg_q, reg_why),
            ("Catalyst", "catalyst", cat_q, cat_why),
            ("Liquidity", "liquidity", liq_q, warn),
            ("Archetype record", "record", rec_q, rec_why),
        ]

        evidence, total = [], 0.0
        for label, wkey, q, why in factors:
            w = weights[wkey]
            pts = round(q * w, 1)
            total += pts
            evidence.append({"factor": label, "points": pts, "of": w,
                             "share_pct": round(q * 100), "detail": why})

        # Never take off more than the row scored: clipping the total at zero
        # afterwards would leave the ledger adding up to something other than
        # the number printed beside it, which is exactly the kind of quiet
        # inconsistency an audit trail exists to prevent.
        applied = min(stale_penalty, total)
        conviction = round(total - applied, 1)
        if applied:
            evidence.append({"factor": "Scan freshness", "points": -round(applied, 1),
                             "of": 0, "share_pct": None,
                             "detail": (stale or {}).get("text", "")})

        v4 = row.get("altaha_score_v4")
        if v4:
            row["legacy_conviction"] = conviction
            hz = "trade" if horizon == "short" else "position"
            # v4 already rounds its published score; round again here so this
            # branch can never reintroduce the precision the legacy branch
            # above deliberately drops with round(total - applied, 1).
            conviction = round(v4[hz]["final_score"], 1)
            evidence = [{"factor": "Altaha Score v4", "points": conviction, "of": 100,
                         "share_pct": round(conviction),
                         "detail": f"{hz} score; confidence {v4[hz]['confidence']:.1%}; peer-relative as of {v4.get('as_of')}"}]
        band, band_why = _band(conviction)
        row["conviction"] = conviction
        row["conviction_band"] = band
        row["conviction_why"] = band_why
        row["evidence"] = evidence
        row["sector_outlook"] = ({"state": srow.get("state"),
                                  "index_name": srow.get("index_name"),
                                  "rel_3m": (srow.get("relative") or {}).get("3M"),
                                  "rel_1m": (srow.get("relative") or {}).get("1M"),
                                  "above_200dma_pct": srow.get("above_200dma_pct"),
                                  "why": srow.get("state_why")} if srow else None)
        row["catalyst"] = filing
        # Kept under its original name too: the row template and anything else
        # reading the old payload still looks for `filing`.
        row["filing"] = filing
        row["news"] = cat_stories
        row["adverse_filing"] = bool(adverse)
        if A is not None and key in getattr(A, "ARCHETYPES", {}):
            arch = A.ARCHETYPES[key]
            row["watch_for"] = arch["invalidation"][:3]
            row["thesis"] = arch["thesis"]
            row["risks"] = arch["risks"]

        # Kept for anything still reading the old field names.
        row["expectancy_alpha_pct"] = (record.get(key) or {}).get("avg_alpha_pct") \
            if (record.get(key) or {}).get("reliable") else None
        row["rank_score"] = conviction
        pool.append(row)

    below_floor = sum(1 for r in pool if r["conviction"] < floor)
    qualified = [r for r in pool if r["conviction"] >= floor]
    qualified.sort(key=lambda r: (r["conviction"], _fit_of(r), r.get("composite") or 0),
                   reverse=True)

    # Sector cap. Fifteen ideas that are really one sector bet is the failure
    # mode the Portfolio tab already warns users about; the Ideas tab should not
    # be exempt from its own rule.
    chosen, per_sector, capped = [], {}, 0
    for r in qualified:
        if len(chosen) >= limit:
            break
        sec = r.get("sector") or "Unknown"
        if per_sector.get(sec, 0) >= sector_cap_for(r.get("symbol"), SECTOR_CAP):
            capped += 1
            continue
        per_sector[sec] = per_sector.get(sec, 0) + 1
        r["sector_tailwind"] = sector_tailwind(r.get("symbol"))
        chosen.append(r)

    try:
        import price_action as _pa
        pa_map = _pa.timing_for([r.get("symbol") for r in chosen])
        for r in chosen:
            pa_t = pa_map.get(str(r.get("symbol") or "").upper())
            if pa_t:
                r["price_action"] = pa_t
    except Exception:
        pass

    # Regime warning on trend-dependent setups, applied per row so the reader
    # sees it where the decision is made rather than in a banner they scroll past.
    if regime and not regime["ok"]:
        for r in chosen:
            if r.get("setup_key") in TREND_DEPENDENT:
                r["regime_warning"] = (
                    f"Index is {abs(regime['pct_vs_50dma']):.1f}% below its 50-day average. "
                    "Breakout setups fail more often in this regime.")

    notes = []
    if excluded_adverse:
        n = len(excluded_adverse)
        notes.append(f"{n} name{'s' if n > 1 else ''} matching the setup {'were' if n > 1 else 'was'} "
                     "removed for a serious adverse filing in the window: "
                     + ", ".join(f"{e['symbol']} ({e['category']})" for e in excluded_adverse[:4])
                     + ". These are listed under 'removed for filings' rather than shown with a "
                       "warning, because a live regulatory action is not a setup with a caveat.")
    if below_floor:
        notes.append(f"{below_floor} name{'s' if below_floor > 1 else ''} matched the setup but "
                     f"scored under the {floor:.0f}-point conviction floor once sector, regime, "
                     "liquidity and news were taken into account.")
    if capped:
        notes.append(f"{capped} further name{'s' if capped > 1 else ''} met the setup but were "
                     f"held back by the {SECTOR_CAP}-per-sector cap.")
    if dropped_thin:
        notes.append(f"{dropped_thin} qualifying name{'s' if dropped_thin > 1 else ''} "
                     "excluded for thin liquidity. Switch on 'include thin' to see them.")
    if dropped_unknown:
        notes.append(f"{dropped_unknown} name{'s' if dropped_unknown > 1 else ''} excluded because "
                     "turnover could not be measured at all.")
    if len(chosen) < 5:
        notes.append("Few clean setups exist right now. The list is short because it is honest, "
                     "not because the scan failed.")

    layers = {
        "sector_outlook": bool(outlook),
        "market_regime": bool(regime),
        "news": bool(news_idx or headlines),
        "filings": ann is not None,
        "track_record": any(v.get("reliable") for v in record.values()) if record else False,
    }
    missing = [k.replace("_", " ") for k, v in layers.items() if not v]
    if missing:
        notes.append("Scored without " + ", ".join(missing) +
                     ". That feed was unavailable, so those factors scored neutral rather "
                     "than being guessed at.")
    if slow:
        notes.append("The " + ", ".join(slow) + " feed did not answer within "
                     f"{IDEAS_FEED_DEADLINE:.0f} seconds and is still loading. It is being "
                     "fetched now, so reload in a moment for the full picture rather than a "
                     "list that was scored without it.")

    return {
        "available": True,
        # Which feeds missed their deadline on THIS request. Empty is the
        # normal case; non-empty means the list is complete but under-informed,
        # and the caller can say so instead of presenting it as final.
        "degraded": slow,
        "horizon": horizon,
        "label": h["label"],
        "note": h["note"],
        "horizon_note": h["horizon_note"],
        "scanned_at": payload.get("scanned_at"),
        "staleness": stale,
        "partial": bool(payload.get("partial")),
        "scored": payload.get("scored"),
        "universe_source": payload.get("universe_source"),
        "regime": regime,
        "market_context": {
            "regime": regime,
            "leaders": _leaders[0],
            "laggards": _leaders[1],
            "sectors_measured": _leaders[2],
            "headlines": headlines,
        },
        "weights": weights,
        "conviction_floor": floor,
        "layers": layers,
        "sector_mix": sorted(per_sector.items(), key=lambda kv: -kv[1]),
        "sector_cap": SECTOR_CAP,
        "money_flow_caps": money_flow_caps(),
        "expectancy_applied": bool(record),
        "selection_notes": notes,
        "excluded_adverse": excluded_adverse,
        "rows": chosen,
        "count": len(chosen),
        "considered": len(pool),
        "method": ("Every row is scored out of 100 across seven factors weighted for this "
                   "horizon: setup fit, engine composite, sector outlook, market regime, "
                   "catalyst, liquidity and the archetype's measured record. Open a row to see "
                   "the points each factor contributed. A factor whose feed is unavailable "
                   "scores neutral and says so."),
    }
