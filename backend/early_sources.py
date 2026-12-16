"""Dated, shared evidence for the Ideas watchlists. All I/O runs off the quote loop."""
import datetime as dt
import logging
import re
import threading
import time

import market_calendar as market
from setup_signals import number

log = logging.getLogger(__name__)
_cache = {}
_busy = threading.Lock()
_next = 0

# Slow sources have their own clocks. Keep the last good read through a temporary outage.
TTL = {"delivery": 900, "sectors": 600, "deals": 300, "orders": 600,
       "news": 120, "filings": 60, "results": 300, "calendar": 600}


def _load(key, now):
    if key == "sectors":
        import money_flow
        return money_flow.overview()
    if key == "delivery":
        import special
        import setup_signals
        # Leave archive backfills to the existing scheduled delivery jobs.
        trends = special.delivery_trends(min_turnover_cr=2, limit=100, build_if_stale=False)
        panel = special._load_cache()
        if not panel or not trends.get("as_of"):
            return trends
        # Delivery can be published after the price scan. Rejoin by exact session.
        records = setup_signals.panel_delivery(panel, panel["deliv"].columns, trends["as_of"])
        keys = ("asof", "value_x", "value_cr", "pct", "prior_impulse")
        return dict(trends, values={s: {k: d[k] for k in keys if k in d} for s, d in records.items()})
    if key == "deals":
        import deals
        snap = deals.today()
        if not snap:
            return None
        return dict(snap, observed_at=market.now().isoformat(timespec="seconds"))
    if key == "orders":
        import wow_orders
        raw = wow_orders.feed(days=7)
        rows = [r for r in raw["rows"] if wow_orders._shareable(r)]
        if rows:
            import fundamentals_store
            sales = fundamentals_store.trailing_year([r["symbol"] for r in rows])
            rows = [dict(r, sales_cr=sales.get(r["symbol"], {}).get("revenue_cr")) for r in rows]
        return dict(raw, rows=rows)
    if key == "news":
        import news_feed
        news = news_feed.feed(limit=250, max_age_hours=48)
        if not news and news_feed.status().get("errors"):
            raise ValueError("news unavailable")
        return news
    if key == "filings":
        import announcements
        announcements.poll_if_stale()
        return announcements.feed(limit=200)
    if key == "results":
        import fundamentals_store
        import factors
        results = fundamentals_store.recent_quarterly((now.date()-dt.timedelta(days=5)).isoformat())
        for row in results:
            quarters = fundamentals_store.scoring_quarters(row["symbol"])
            if quarters and quarters[0].get("to") == row.get("period_end"):
                row["url"] = quarters[0].get("source_url")
                row["surprise"] = factors.fundamental_factors(quarters, as_of=now.date()).get("earnings_surprise")
        return results
    import ideas
    return ideas._upcoming_results_index()


def _refresh():
    try:
        for key in ("filings", "news", "results", "calendar", "orders", "deals", "sectors", "delivery"):
            prev = _cache.get(key, {})
            if time.time() < prev.get("retry", 0):
                continue
            try:
                data = _load(key, market.now())
                if data is None or (isinstance(data, dict) and
                                    (data.get("available") is False or data.get("unavailable"))):
                    raise ValueError("feed unavailable")
                pending = isinstance(data, dict) and (data.get("first_load") or data.get("reading"))
                _cache[key] = dict(data=data, at=time.time(), retry=time.time()+(60 if pending else TTL[key]),
                                   pending=pending, error=bool(isinstance(data, dict) and data.get("error")))
            except Exception as err:
                log.warning("Ideas %s feed unavailable (%s)", key, type(err).__name__)
                _cache[key] = dict(prev, error=True, retry=time.time()+60)
    finally:
        _busy.release()


def warm():
    global _next
    if time.time() >= _next and _busy.acquire(blocking=False):
        _next = time.time()+60
        threading.Thread(target=_refresh, daemon=True, name="early-evidence").start()


def _when(value):
    try:
        parsed = dt.datetime.fromisoformat(str(value))
        return parsed.astimezone(market.IST) if parsed.tzinfo else parsed.replace(tzinfo=market.IST)
    except (TypeError, ValueError):
        return None


def read(now=None):
    now = now or market.now()
    sources, health = {}, {}
    for key, ttl in TTL.items():
        item = _cache.get(key, {})
        at = item.get("at")
        fresh = at and 0 <= now.timestamp()-at < 3*ttl+90
        data = item.get("data") if fresh else None
        if data is not None:
            sources[key] = data
        stamp = dt.datetime.fromtimestamp(at, market.IST).isoformat(timespec="seconds") if at else None
        day = (data.get("as_of") or data.get("as_on")) if isinstance(data, dict) else None
        if key in ("delivery", "sectors", "deals") and data:
            import deals
            date = deals._sort_date(day)
            if key == "deals" and date == dt.date.min:
                date = max((deals._sort_date(r.get("date")) for r in data.get("rows", [])), default=dt.date.min)
            if date != dt.date.min:
                day = str(date)
            if date > now.date() or (now.date()-date).days > 5:
                fresh = False
                sources.pop(key, None)
        health[key] = dict(read_at=stamp, asof=day, status=(
            "delayed" if item.get("error") else "waiting" if item.get("pending")
            else "ready" if fresh else "stale" if at else "waiting"))
    return sources, health


def delivery_map(data):
    out = {}
    for view in ("today", "week", "quiet"):
        for row in (data.get("views", {}).get(view) or {}).get("rows", []):
            out.setdefault(row["symbol"], dict(row, asof=data.get("as_of"), view=view,
                                               delivery_pct=row.get("deliv_pct")))
    return out


_MATERIAL = re.compile(r"patent|commissioning|capacity (?:addition|expansion)|new (?:customer|product|plant)"
                       r"|commercial production|import substitution|product launch|commerciali[sz]ation"
                       r"|(?:FDA|drug|ANDA).{0,45}approv|purchase order|contract award|incentive scheme", re.I)
_RISK = re.compile(r"withdraw|terminat|cancell|rejection|denied|penalty|clarification|rumou?r|"
                   r"not approved|warning letter|import alert|form[ -]?483|official action indicated|show cause|fraud|recall|reject|revok|suspension", re.I)


def events(data, now):
    """A press item is context only. Net each disclosed client within a single session."""
    out = {}

    def add(sym, kind, text, when, score, url=None, days=5):
        ts = _when(when)
        if not sym or not ts or not dt.timedelta() <= now-ts < dt.timedelta(days=days):
            return
        row = dict(kind=kind, text=str(text)[:215], at=ts.isoformat(timespec="seconds"),
                   score=score, url=url if str(url).startswith("https://") else None)
        out.setdefault(str(sym).strip().upper(), []).append(row)

    for r in (data.get("orders") or {}).get("rows", []):
        value = number(r.get("value_cr"))
        if r.get("stage") != "order" or not value or value <= 0:
            continue
        pct = number(r.get("pct_of_market_cap"))
        label = f"Order ₹{value:,.1f} Cr" + (f" · {pct:g}% of market cap" if pct else "")
        sales = number(r.get("sales_cr"))
        share = 100*value/sales if sales and sales > 0 else 0
        if share:
            label += f" · {share:.1f}% of trailing sales"
        add(r.get("symbol"), "order", label, r.get("at"),
            12 if (pct and pct >= 1) or share >= 5 else 6, r.get("pdf"), 7)

    import deals
    by_day = {}
    for r in (data.get("deals") or {}).get("rows", []):
        d = deals._sort_date(r.get("date") or data["deals"].get("as_on"))
        if 0 <= (now.date()-d).days <= 4:
            by_day.setdefault(d, []).append(r)
    for day, rows in by_day.items():
        for r in deals.net_by_symbol(rows, min_value_cr=1):
            net = r["directional_net_cr"]
            names = r["top_buyers" if net > 0 else "top_sellers"]
            if not names or abs(net) < 1:
                continue
            label = f"Disclosed net {'inflow' if net > 0 else 'outflow'} ₹{abs(net):,.2f} Cr · {names[0]['client']}"
            # The public file carries a trading date, not an intraday disclosure time.
            # Never backdate a live signal to that date or use this for event replay.
            observed = data["deals"].get("observed_at")
            if observed or day < now.date():
                add(r["symbol"], "deal", label + f" · traded {day}", observed or day.isoformat(),
                    9 if net > 0 else -8)

    for r in (data.get("filings") or {}).get("rows", []):
        cat, title = r.get("category"), r.get("headline") or ""
        # Old caches still contain the former broad USFDA classification.
        if cat == "Regulatory action" and re.search(r"\bEIR\b|inspection report|approv", title, re.I):
            import announcements
            cat = announcements.classify(title)[0]
        if cat in ("Regulatory action", "Pledge") or _RISK.search(title):
            add(r.get("symbol"), "caution", title, r.get("at"), -12, r.get("pdf"))
        elif cat in ("Order win", "Capacity / capex", "Patent", "Drug approval",
                     "Inspection report", "Results", "M&A") or _MATERIAL.search(title):
            add(r.get("symbol"), "filing", title, r.get("at"), 7, r.get("pdf"))
    for r in data.get("results") or []:
        sales, profit = number(r.get("revenue_yoy_pct")), number(r.get("pat_yoy_pct"))
        if sales is not None and profit is not None:
            growth = sales >= 8 and profit > 0 and (number(r.get("pat_cr")) or 0) > 0
            text = f"{r.get('label') or 'Quarter'} · sales {sales:+.1f}% · profit {profit:+.1f}% YoY"
            surprise = number(r.get("surprise"))
            if surprise is not None:
                text += f" · historical EPS surprise {surprise:+.1f}σ"
            score = 12 if growth and (surprise or 0) >= 1 else 9 if growth else 0
            add(r.get("symbol"), "results", text, r.get("filed_at"), score, r.get("url"))
    for r in data.get("news") or []:
        title = r.get("headline") or ""
        for s in r.get("symbols") or []:
            add(s, "press", title, r.get("when_iso"), 0, r.get("url"), 2)
    for s, items in out.items():
        items.sort(key=lambda x: (x["at"], abs(x["score"])), reverse=True)
        # Preserve warnings even in a busy press cycle. One headline per source.
        latest = {}
        for item in items:
            latest.setdefault(item["kind"], item)
        out[s] = sorted(latest.values(), key=lambda x: -abs(x["score"]))
    return out
