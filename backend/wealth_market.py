"""
Wealth desk: the book against the market.

Three plain answers for the Insights page, from data the server already
keeps in memory. Nothing is fetched on the request and nothing is stored.

  sectors   where the book's money is, sector by sector, beside how much of
            the whole market's news this week is about that sector (every
            exchange filing that matters and every press story, across all
            listed companies, not only the ones held) and how the sector has
            moved over the month.

  ideas     stocks worth a look: the best Altaha Scores the book does not
            hold, leaning towards sectors that are in the news or that the
            book is light in, at most two from any one sector; and the names
            the book does hold whose score has fallen low.

  harvest   for each client, holdings below what was paid for them that
            could be sold before 31 March to cut this year's tax, and roughly
            how much it would save. Every client is in India, so the year
            always ends on 31 March.

Ideas are a ranking from the site's own score, said to be so on the page;
they are not advice.
"""
from __future__ import annotations

import datetime as dt

import wealth as W

NEWS_DAYS = 7
# Filings that say something: a results date, an order, a deal, a rating.
# The routine ones (trading windows, compliance certificates) are not news.
FILING_TIERS = {"medium", "high", "critical"}
HOT_TIERS = {"high", "critical"}
MAX_IDEAS = 6
PER_SECTOR = 2
WEAK_SCORE = 40.0

_r = W._r


def _when(raw):
    try:
        t = dt.datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


def _num(v):
    return W._num(v)


def sector_map(scan_rows, book) -> dict:
    """SYMBOL -> sector, from the scan, filled in from what the book holds."""
    out = {}
    for r in scan_rows or []:
        s, sec = r.get("symbol"), r.get("sector")
        if s and sec:
            out[str(s).upper()] = sec
    for c in book.get("clients") or []:
        for h in c.get("holdings") or []:
            if h.get("sector") and h["symbol"] not in out:
                out[h["symbol"]] = h["sector"]
    return out


def sectors(book, scan_rows, filings, press, momentum=None, now=None) -> list:
    """Every sector the book holds or the market is talking about."""
    now = now or dt.datetime.now(dt.timezone.utc)
    since = now - dt.timedelta(days=NEWS_DAYS)
    smap = sector_map(scan_rows, book)
    live = [c for c in book.get("clients") or [] if c.get("status") != "closed"]
    held = {}
    for c in live:
        for h in c.get("holdings") or []:
            held.setdefault(h["symbol"], set()).add(c["id"])
    aum = _num((book.get("totals") or {}).get("aum")) or 0.0

    rows = {}

    def row(sec):
        return rows.setdefault(sec, {"sector": sec, "value": 0.0, "weight": 0.0, "clients": set(),
                                     "stocks": set(), "news": 0, "hot": 0, "headlines": []})

    for s in book.get("sectors") or []:
        if s["sector"] == "Cash":
            continue
        r = row(s["sector"])
        r["value"] += _num(s.get("value")) or 0.0
    for sym, who in held.items():
        sec = smap.get(sym)
        if sec:
            r = row(sec)
            r["clients"] |= who
            r["stocks"].add(sym)

    seen = set()
    for f in filings or []:
        sym = str(f.get("symbol") or "").upper()
        sec = smap.get(sym)
        t = _when(f.get("at"))
        if not sec or f.get("importance") not in FILING_TIERS or (t and t < since):
            continue
        key = (sym, (f.get("headline") or "")[:80])
        if key in seen:
            continue
        seen.add(key)
        r = row(sec)
        r["news"] += 1
        hot = f.get("importance") in HOT_TIERS
        r["hot"] += 1 if hot else 0
        r["headlines"].append({"symbol": sym, "text": f.get("headline") or "", "kind": f.get("category") or "Filing",
                               "at": f.get("at"), "url": f.get("pdf"), "held": sym in held, "hot": hot})
    for p in press or []:
        t = _when(p.get("when_iso"))
        if t and t < since:
            continue
        secs = {smap.get(str(s).upper()) for s in p.get("symbols") or []} - {None}
        for sec in secs:
            r = row(sec)
            r["news"] += 1
            sym = next((str(s).upper() for s in p.get("symbols") or [] if smap.get(str(s).upper()) == sec), "")
            r["headlines"].append({"symbol": sym, "text": p.get("headline") or "", "kind": p.get("source") or "Press",
                                   "at": p.get("when_iso"), "url": p.get("url"), "held": sym in held, "hot": False})

    mom = {}
    for m in (momentum or {}).get("sectors") or []:
        mom[m.get("sector")] = m
    out = []
    for r in rows.values():
        r["weight"] = _r(100 * r["value"] / aum, 1) if aum > 0 else 0.0
        r["value"] = _r(r["value"])
        r["clients"] = len(r["clients"])
        r["stocks"] = sorted(r["stocks"])
        r["headlines"].sort(key=lambda h: (not h["hot"], not h["held"], -(_when(h["at"]) or now).timestamp()))
        one, picked = set(), []
        for h in r["headlines"]:                 # one line per company: its loudest
            if h["symbol"] not in one:
                one.add(h["symbol"])
                picked.append(h)
        r["headlines"] = picked[:3]
        m = mom.get(r["sector"]) or {}
        r["month_pct"] = (m.get("returns") or {}).get("1M")
        r["vs_nifty"] = (m.get("relative") or {}).get("1M")
        out.append(r)
    loudest = sorted((r["news"] for r in out), reverse=True)
    top = loudest[min(2, len(loudest) - 1)] if loudest else 0
    for r in out:
        loud = r["news"] > 0 and r["news"] >= top
        r["tag"] = ("in_news_light" if loud and r["weight"] < 5 else
                    "in_news" if loud else
                    "heavy_quiet" if r["weight"] >= 20 and r["news"] == 0 else "")
    out.sort(key=lambda r: (-(r["weight"] + 2 * r["news"]), r["sector"]))
    return out


def ideas(book, scan_rows, sector_rows) -> dict:
    """Stocks worth a look, and held ones worth a second look."""
    live = [c for c in book.get("clients") or [] if c.get("status") != "closed"]
    held = {}
    for c in live:
        for h in c.get("holdings") or []:
            e = held.setdefault(h["symbol"], {"value": 0.0, "clients": 0, "score": h.get("score"),
                                               "name": h.get("name"), "sector": h.get("sector")})
            e["value"] += _num(h.get("value")) or 0.0
            e["clients"] += 1
    by_sec = {r["sector"]: r for r in sector_rows}
    loud = {r["sector"] for r in sector_rows if r["tag"] in ("in_news", "in_news_light")}
    picks = []
    for r in scan_rows or []:
        sym = str(r.get("symbol") or "").upper()
        score = _num(r.get("position_score"))
        if not sym or score is None or sym in held or r.get("rankable") is False:
            continue
        if r.get("sme") or str(r.get("board") or "").upper().endswith("SME"):
            continue
        sec = r.get("sector") or "Other"
        s = by_sec.get(sec) or {}
        weight = s.get("weight") or 0.0
        why = []
        if sec in loud:
            why.append(f"{sec} is in the news")
        if weight < 5:
            why.append(f"{weight:g}% of your book in {sec}" if weight else f"none of your book in {sec}")
        rank = score + (6 if sec in loud else 0) + (4 if weight < 5 else 0)
        picks.append({"symbol": sym, "name": r.get("name") or sym, "sector": sec, "score": _r(score, 1),
                      "label": r.get("label"), "price": _num(r.get("price") or r.get("ltp") or r.get("close")),
                      "change_pct": _num(r.get("change_pct")), "why": why, "_rank": rank})
    picks.sort(key=lambda p: (-p["_rank"], p["symbol"]))
    chosen, count = [], {}
    for p in picks:
        if count.get(p["sector"], 0) >= PER_SECTOR:
            continue
        count[p["sector"]] = count.get(p["sector"], 0) + 1
        p.pop("_rank")
        chosen.append(p)
        if len(chosen) >= MAX_IDEAS:
            break
    review = sorted(({"symbol": s, "name": e["name"], "sector": e["sector"], "score": _r(e["score"], 1),
                      "value": _r(e["value"]), "clients": e["clients"]}
                     for s, e in held.items() if _num(e["score"]) is not None and e["score"] < WEAK_SCORE),
                    key=lambda x: -x["value"])[:5]
    return {"buy": chosen, "review": review}


def harvest(book, on) -> dict:
    """Client by client: losses that could be booked before 31 March."""
    today = W._d(on)
    fy_end = W.fy_of(today)[1]
    rows = []
    for c in book.get("clients") or []:
        if c.get("status") == "closed":
            continue
        t = c.get("tax") or {}
        items = [h for h in t.get("harvest") or [] if (h.get("loss") or 0) >= 100]
        if not items:
            continue
        gains = max(_num(t.get("short")) or 0, 0) + max(_num(t.get("long")) or 0, 0)
        rows.append({"id": c["id"], "name": c["name"], "color": c.get("color", "gold"), "phone": c.get("phone") or "",
                     "loss": _r(sum(h["loss"] for h in items)), "saving": _r(t.get("harvest_saving") or 0),
                     "gains": _r(gains), "stocks": [{"symbol": h["symbol"], "loss": _r(h["loss"]), "qty": h["qty"]}
                                                     for h in items[:6]]})
    rows.sort(key=lambda r: (-r["saving"], -r["loss"]))
    return {"fy_end": fy_end.isoformat(), "days_left": (fy_end - today).days,
            "loss": _r(sum(r["loss"] for r in rows)), "saving": _r(sum(r["saving"] for r in rows)),
            "clients": rows}


def pulse(book, scan_rows, filings, press, momentum=None, now=None) -> dict:
    """The Insights page, whole."""
    secs = sectors(book, scan_rows, filings, press, momentum, now)
    return {"sectors": secs, "ideas": ideas(book, scan_rows, secs), "harvest": harvest(book, book["as_of"]),
            "momentum": bool((momentum or {}).get("sectors")), "news_days": NEWS_DAYS,
            "note": "Ideas rank the Altaha Score, nudged towards sectors in the news or light in your book. "
                    "A starting point for your own research, not advice. Tax savings are estimates at "
                    "20% short-term and 12.5% long-term."}
