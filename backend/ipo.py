"""
ipo.py — the IPO desk: what is coming, what is open, and what to weigh

THE QUESTION THIS ANSWERS
"Should I apply?" Nobody can answer that for someone else, and this module
does not try. It lays out, for every public issue, the things a careful
person would want in front of them before blocking money in an application:

  Which company is it   name, board, what it does in its own words, who the
                        promoters are, what the money is for
  The offer             dates, price band, lot, the least it costs to apply,
                        how much goes to the company and how much to sellers
  Demand                the exchange's own subscription figures, by category,
                        as the bids come in
  The grey market       the unofficial premium, where one has been recorded
  Growth and quality    revenue, profit, return on equity, debt and cash flow
                        for three years, read from the prospectus
  Price                 the price-to-earnings the band implies, beside the
                        listed peers the prospectus names
  Risks                 what the company itself lists under Risk Factors

and then scores how much of that evidence leans one way or the other. The
score is arithmetic on published facts. It is not a recommendation.

WHERE EACH THING COMES FROM
  Issue lists, dates, bands,     NSE (ipo-current-issue, all-upcoming-issues,
  subscription, documents        public-past-issues, ipo-detail)
  Growth, quality, risks         the Red Herring Prospectus on NSE's archive,
                                 read by ipo_rhp.py
  Grey-market premium            NOT an exchange figure and not regulated.
                                 Nobody publishes it officially. It is stored
                                 here when the owner records a quote
                                 (POST /ipo/gmp) or when IPO_GMP_FEED_URL
                                 points at a sheet or feed the owner is
                                 entitled to use. This module does not scrape
                                 other websites for it.

GREY-MARKET PREMIUM, HONESTLY
It is what unlisted shares change hands for informally before listing. It
moves on rumour, it can be made to move, and trades are not enforceable. It
is shown because people ask for it and because, late in an issue, it is a
fair reading of listing-day sentiment. It is always labelled unofficial, and
it counts for less in the score than the documents do.

NOTHING HERE RAISES
A feed that cannot be read gives the last good answer, or an empty list with
a reason. A prospectus that cannot be read leaves its checks "not read". A
missing figure is missing on the page; it is never estimated.
"""

import csv
import datetime as dt
import io
import json
import math
import os
import re
import sqlite3
import threading
import time

try:
    import nse_http
except Exception:                                   # pragma: no cover
    nse_http = None
try:
    import ipo_rhp
except Exception:                                   # pragma: no cover
    ipo_rhp = None
try:
    import market_calendar
except Exception:                                   # pragma: no cover
    market_calendar = None

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))

HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get("DATA_DIR", "").strip() or HERE
RHP_DIR = os.path.join(DATA_DIR, "ipo-rhp")
DB_PATH = os.environ.get("ALTAHA_IPO_DB", "").strip() or os.path.join(DATA_DIR, "ipo.db")

NSE = "https://www.nseindia.com"
REFERER = NSE + "/market-data/all-upcoming-issues-ipo"
URL_OPEN = NSE + "/api/ipo-current-issue"
URL_UPCOMING = NSE + "/api/all-upcoming-issues?category=ipo"
URL_PAST = NSE + "/api/public-past-issues"
URL_DETAIL = NSE + "/api/ipo-detail"

# How long an answer is good for, in seconds.
TTL_LIVE = int(os.environ.get("IPO_TTL_LIVE", "90"))        # while bids are coming in
TTL_QUIET = int(os.environ.get("IPO_TTL_QUIET", "900"))     # otherwise
TTL_PAST = int(os.environ.get("IPO_TTL_PAST", "3600"))
PAST_DAYS = int(os.environ.get("IPO_PAST_DAYS", "45"))      # how far back "recently listed" goes
PAST_MAX = 24

BID_OPEN_MIN = 10 * 60          # 10:00, when bidding opens each day
BID_CLOSE_MIN = 17 * 60         # 17:00, when it shuts

DISCLAIMER = ("This page sets out published facts about a public issue and an arithmetic reading of "
              "them. It is not a recommendation to apply or not to apply. The grey-market premium is "
              "unofficial and unregulated. Read the Red Herring Prospectus before you invest. Altaha "
              "is not registered with SEBI as an investment adviser or a research analyst.")

GMP_NOTE = ("The grey-market premium is what unlisted shares are quoted at informally before "
            "listing. No exchange publishes it, nobody regulates it and it can change by the hour.")

_lock = threading.Lock()


def now_ist():
    return dt.datetime.now(IST)


# ═══════════════════════════ reading NSE's fields ══════════════════════════

def num(value):
    """A number out of NSE's strings: '1.3044572E7', ' 172', '-', None."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value) if math.isfinite(float(value)) else None
    s = str(value).strip().replace(",", "")
    if not s or s in ("-", "–", "NA", "null"):
        return None
    try:
        v = float(s)
    except ValueError:
        return None
    return v if math.isfinite(v) else None


_MON = {m: i + 1 for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}


def parse_day(text):
    """'04-Dec-2026', '08-DEC-2026' or '2026-12-04 00:00:00' as an ISO date."""
    s = str(text or "").strip()
    m = re.match(r"^(\d{1,2})[-\s]([A-Za-z]{3})[A-Za-z]*[-\s](\d{4})", s)
    if m and m.group(2).lower() in _MON:
        try:
            return dt.date(int(m.group(3)), _MON[m.group(2).lower()], int(m.group(1))).isoformat()
        except ValueError:
            return None
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        try:
            return dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat()
        except ValueError:
            return None
    return None


def parse_band(text):
    """'Rs 450 to Rs.473' -> (450.0, 473.0); 'Rs.114' -> (114.0, 114.0)."""
    vals = [num(v) for v in re.findall(r"\d[\d,]*(?:\.\d+)?", str(text or ""))]
    vals = [v for v in vals if v is not None and v > 0]
    if not vals:
        return None, None
    if len(vals) == 1:
        return vals[0], vals[0]
    low, high = vals[0], vals[1]
    if high < low:
        low, high = high, low
    return low, high


def board_of(series):
    """'main' or 'sme', from NSE's series or security type."""
    s = str(series or "").strip().upper()
    return "sme" if s in ("SME", "SM", "ST") else "main"


def is_equity(row):
    kind = str(row.get("securityType") or row.get("series") or "").strip().upper()
    return kind in ("EQUITY", "EQ", "SME", "SM", "ST", "")


def clean_text(value, limit=400):
    """A field from the exchange as plain text: no tags, no wrapping quotes."""
    s = re.sub(r"<[^>]{0,300}>", " ", str(value or ""))
    s = re.sub(r"\s+", " ", s).strip().strip('"').strip()
    return s[:limit]


def _first_int(text):
    m = re.search(r"\d[\d,]*", str(text or ""))
    return int(num(m.group(0))) if m and num(m.group(0)) is not None else None


_UNIT = {"million": 0.1, "millions": 0.1, "mn": 0.1, "crore": 1.0, "crores": 1.0, "cr": 1.0,
         "lakh": 0.01, "lakhs": 0.01, "lacs": 0.01, "lac": 0.01, "billion": 100.0}


def _rupees_cr(text):
    """'Rs. 6,000 million' -> 600.0 (crore)."""
    m = re.search(r"(?:Rs\.?|₹|INR)\s*([\d,]+(?:\.\d+)?)\s*(million|millions|mn|crores?|cr|lakhs?|lacs?|billion)\b",
                  text, re.I)
    if not m:
        return None
    v = num(m.group(1))
    return None if v is None else round(v * _UNIT[m.group(2).lower()], 2)


def parse_issue_size(text, upper=None):
    """What is being sold, from the exchange's sentence about the issue.

    "Fresh issue aggregating up to Rs. 6,000 million and Offer for Sale of up
    to 1,08,37,266 Equity Shares" gives the new money in crore and the
    sellers' shares; at the top of the band both can be put in rupees."""
    s = clean_text(text, 900)
    out = {"text": s, "fresh_cr": None, "fresh_shares": None, "ofs_cr": None, "ofs_shares": None}
    parts = re.split(r"\b(?:and|&)\s+(?:an?\s+)?(?=offer for sale)", s, maxsplit=1, flags=re.I)
    fresh_part = parts[0] if re.search(r"fresh", parts[0], re.I) else ""
    ofs_part = parts[1] if len(parts) > 1 else (s if re.search(r"offer for sale", s, re.I) and not fresh_part else "")
    if not fresh_part and not ofs_part and re.search(r"fresh", s, re.I):
        fresh_part = s
    for part, key in ((fresh_part, "fresh"), (ofs_part, "ofs")):
        if not part:
            continue
        out[key + "_cr"] = _rupees_cr(part)
        m = re.search(r"(?:up to|upto|of)\s+([\d,]{4,})\s*Equity Shares", part, re.I)
        if m:
            out[key + "_shares"] = int(num(m.group(1)))
    if upper:
        for key in ("fresh", "ofs"):
            if out[key + "_cr"] is None and out[key + "_shares"]:
                out[key + "_cr"] = round(out[key + "_shares"] * upper / 1e7, 2)
            if out[key + "_shares"] is None and out[key + "_cr"]:
                out[key + "_shares"] = int(out[key + "_cr"] * 1e7 / upper)
    fresh, ofs = out["fresh_cr"] or 0.0, out["ofs_cr"] or 0.0
    out["total_cr"] = round(fresh + ofs, 2) if (fresh or ofs) else None
    out["ofs_pct"] = round(100.0 * ofs / (fresh + ofs), 1) if (fresh + ofs) > 0 else None
    return out


_LINK = re.compile(r"https://[^\s\"'<>]+", re.I)


def parse_info(detail):
    """The facts of the issue, from ipo-detail's title and value list."""
    rows = ((detail or {}).get("issueInfo") or {}).get("dataList") or []
    by = {}
    name = None
    for k, row in enumerate(rows):
        title = clean_text(row.get("title"), 160)
        value = row.get("value")
        if k == 0 and title and not clean_text(value):
            name = title
            continue
        if title:
            by[title.lower()] = value

    def get(*keys):
        for key in keys:
            for title, value in by.items():
                if title.startswith(key):
                    return value
        return None

    def link(*keys):
        m = _LINK.search(str(get(*keys) or ""))
        return m.group(0) if m else None

    low, high = parse_band(clean_text(get("price range", "issue price", "price")))
    lot = _first_int(get("bid lot", "lot size", "market lot", "minimum order quantity"))
    period = clean_text(get("issue period"))
    days = re.findall(r"\d{1,2}-[A-Za-z]{3}-\d{4}", period)
    managers = clean_text(get("book running lead manager", "lead manager"), 600)
    managers = [m.strip() for m in re.split(r",| and ", managers) if len(m.strip()) > 3][:10]
    out = {
        "name": name,
        "open": parse_day(days[0]) if days else None,
        "close": parse_day(days[1]) if len(days) > 1 else None,
        "band_low": low, "band_high": high,
        "face_value": (parse_band(clean_text(get("face value")))[0]),
        "lot": lot,
        "method": clean_text(get("issue type"), 60) or None,
        "discount": (clean_text(get("discount"), 160) or None),
        "retail_max": _first_int(get("maximum subscription amount for retail")),
        "managers": managers,
        "registrar": clean_text(get("name of the registrar"), 120) or None,
        "size": parse_issue_size(get("issue size") or "", high),
        "links": {
            "rhp": link("red herring prospectus"),
            "ratios": link("ratios"),
            "anchor": link("anchor allocation"),
        },
    }
    if out["discount"] and out["discount"].upper() in ("NA", "N.A.", "NIL", "-"):
        out["discount"] = None
    return out


# Who bids in an issue, in the order the page shows them.
_CATS = [
    ("qib", "Institutions", "Qualified institutional buyers: mutual funds, insurers, foreign funds",
     r"^qualified institutional"),
    ("nii", "Wealthy investors", "Non-institutional investors: bids above ₹2 lakh",
     r"^non[- ]?institutional (investors|bidders)?\s*$"),
    ("bnii", "Above ₹10 lakh", "The larger non-institutional bids",
     r"^non[- ]?institutional.*(more than|above) (ten|10) lakh"),
    ("snii", "₹2 lakh to ₹10 lakh", "The smaller non-institutional bids",
     r"^non[- ]?institutional.*(two|2) lakh"),
    ("retail", "Retail", "Individuals applying for up to ₹2 lakh",
     r"^retail individual|^individual (investors|bidders)"),
    ("employee", "Employees", "The portion reserved for employees", r"^employee"),
    ("shareholder", "Shareholders", "The portion reserved for shareholders of the parent", r"^shareholder"),
    ("total", "Whole issue", "Every category together", r"^total"),
]
_CAT_RX = [(k, label, hint, re.compile(rx, re.I)) for k, label, hint, rx in _CATS]


def parse_bids(detail):
    """Subscription by category.

    `activeCat` is the consolidated book (NSE and BSE together) and carries
    the time it was taken; `bidDetails` is NSE's own book. The first is used
    when it has figures."""
    detail = detail or {}
    active = (detail.get("activeCat") or {})
    rows = [r for r in (active.get("dataList") or []) if str(r.get("srNo") or "") != "Sr.No."]
    asof = None
    m = re.search(r"(\d{1,2}-[A-Za-z]{3}-\d{4})\s+(\d{1,2}:\d{2})", str(active.get("updateTime") or ""))
    if m:
        asof = "%sT%s:00+05:30" % (parse_day(m.group(1)), m.group(2).zfill(5))
    use_active = any((num(r.get("noOfSharesBid")) or 0) > 0 for r in rows)
    if not use_active:
        rows = detail.get("bidDetails") or []
        asof = None
    cats, seen = [], set()
    for r in rows:
        label = clean_text(r.get("category"), 200)
        sr = str(r.get("srNo") or "").strip()
        if re.search(r"[a-z]\)$", sr):          # 1(a), 2.1(b): a breakdown line
            continue
        for key, name, hint, rx in _CAT_RX:
            if key in seen or not rx.search(label):
                continue
            offered = num(r.get("noOfShareOffered") if use_active else r.get("noOfSharesOffered"))
            bid = num(r.get("noOfSharesBid") if use_active else r.get("noOfsharesBid"))
            times = num(r.get("noOfTotalMeant") if use_active else r.get("noOfTime"))
            if times is None and offered and bid is not None:
                times = bid / offered
            if not offered and not bid:
                break
            seen.add(key)
            cats.append({"key": key, "label": name, "hint": hint,
                         "offered": offered, "bid": bid,
                         "times": None if times is None else round(times, 2)})
            break
    total = next((c for c in cats if c["key"] == "total"), None)
    if not cats or not total or not (total.get("bid") or 0) > 0:
        return None
    return {"asof": asof, "book": "NSE and BSE together" if use_active else "NSE",
            "total": total["times"], "cats": cats}


def parse_demand(detail):
    """Bids at each price in the band, and how many came at the cut-off.

    A bid "at cut-off" accepts whatever price is fixed. A book crowded at the
    top of the band and at cut-off is a book that expects the top price."""
    g = (detail or {}).get("demandGraphALL") or (detail or {}).get("demandGraph") or {}
    raw = g.get("plotData")
    if isinstance(raw, str):
        try:
            raw = json.loads(raw.replace("'", '"'))
        except Exception:
            raw = None
    if not isinstance(raw, dict):
        return None
    points, cutoff = [], None
    for price, qty in raw.items():
        q = num(qty)
        if q is None:
            continue
        if str(price).lower().startswith("cut"):
            cutoff = q
            continue
        p = num(price)
        if p is not None:
            points.append({"price": p, "qty": q})
    if len(points) < 2:
        return None
    points.sort(key=lambda x: x["price"])
    total = num(g.get("TOTAL_BIDS")) or points[0]["qty"]
    return {"points": points, "cutoff": cutoff, "total": total,
            "at_top_pct": round(100.0 * points[-1]["qty"] / total, 1) if total else None,
            "cutoff_pct": round(100.0 * cutoff / total, 1) if (total and cutoff is not None) else None,
            "asof": clean_text(g.get("timestamp"), 60) or None}


# ═══════════════════════════ dates and stages ══════════════════════════════

def _is_working(day):
    if day.weekday() >= 5:
        return False
    if market_calendar is not None:
        try:
            return bool(market_calendar.trading_day(day))
        except Exception:
            return True
    return True


def add_working_days(iso, n):
    """The date `n` working days after `iso`."""
    try:
        day = dt.date.fromisoformat(iso)
    except (TypeError, ValueError):
        return None
    left = int(n)
    guard = 0
    while left > 0 and guard < 40:
        day += dt.timedelta(days=1)
        guard += 1
        if _is_working(day):
            left -= 1
    return day.isoformat()


def stage_of(open_day, close_day, listing_day, now=None):
    """'upcoming', 'open', 'closed' (bids shut, not yet listed) or 'listed'."""
    now = now or now_ist()
    today = now.date().isoformat()
    if listing_day and listing_day <= today:
        return "listed"
    if open_day and today < open_day:
        return "upcoming"
    if close_day and today > close_day:
        return "closed"
    if close_day and today == close_day and now.hour * 60 + now.minute >= BID_CLOSE_MIN:
        return "closed"
    if open_day and today == open_day and now.hour * 60 + now.minute < BID_OPEN_MIN:
        return "upcoming"
    if open_day:
        return "open"
    return "upcoming"


def timeline(open_day, close_day, listing_day=None, now=None):
    """The five dates of an issue. SEBI's timetable is listing on the third
    working day after bids close (T+3), with allotment on T+1 and refunds and
    the share credit on T+2. The exchange does not publish those dates ahead
    of time, so the ones not yet reached are marked as expected."""
    now = now or now_ist()
    today = now.date().isoformat()
    allot = add_working_days(close_day, 1) if close_day else None
    credit = add_working_days(close_day, 2) if close_day else None
    listing = listing_day or (add_working_days(close_day, 3) if close_day else None)
    steps = [
        ("open", "Bidding opens", open_day, False),
        ("close", "Bidding closes", close_day, False),
        ("allot", "Allotment", allot, True),
        ("credit", "Refunds and shares credited", credit, True),
        ("list", "Listing", listing, not listing_day),
    ]
    out = []
    for key, label, day, expected in steps:
        out.append({"key": key, "label": label, "date": day,
                    "expected": bool(expected and day),
                    "done": bool(day and day < today) or bool(day and day == today and key in ("open",)),
                    "today": bool(day and day == today)})
    return out


def bidding_now(now=None):
    now = now or now_ist()
    minute = now.hour * 60 + now.minute
    return _is_working(now.date()) and BID_OPEN_MIN <= minute < BID_CLOSE_MIN + 30


# ═══════════════════════════ the grey-market store ═════════════════════════

_db_ready = False


def _db():
    global _db_ready
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    if not _db_ready:
        conn.execute("""CREATE TABLE IF NOT EXISTS gmp (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            symbol TEXT NOT NULL,
            at TEXT NOT NULL,
            gmp REAL NOT NULL,
            source TEXT NOT NULL DEFAULT '',
            note TEXT NOT NULL DEFAULT '',
            via TEXT NOT NULL DEFAULT 'desk')""")
        conn.execute("CREATE INDEX IF NOT EXISTS gmp_symbol_at ON gmp(symbol, at)")
        conn.commit()
        _db_ready = True
    return conn


def clean_symbol(symbol):
    s = re.sub(r"[^A-Z0-9&\-]", "", str(symbol or "").upper())[:20]
    return s or None


def gmp_add(symbol, gmp, source="", note="", via="desk", at=None):
    """Record one quote. Returns the stored row, or None if it was refused."""
    sym = clean_symbol(symbol)
    value = num(gmp)
    if sym is None or value is None or abs(value) > 100000:
        return None
    at = at or now_ist().replace(microsecond=0).isoformat()
    source = clean_text(source, 80)
    note = clean_text(note, 200)
    try:
        with _lock:
            conn = _db()
            try:
                cur = conn.execute("INSERT INTO gmp(symbol, at, gmp, source, note, via) VALUES (?,?,?,?,?,?)",
                                   (sym, at, float(value), source, note, via))
                conn.commit()
                return {"id": cur.lastrowid, "symbol": sym, "at": at, "gmp": float(value),
                        "source": source, "note": note, "via": via}
            finally:
                conn.close()
    except sqlite3.Error:
        return None


def gmp_delete(row_id):
    try:
        with _lock:
            conn = _db()
            try:
                cur = conn.execute("DELETE FROM gmp WHERE id = ?", (int(row_id),))
                conn.commit()
                return cur.rowcount > 0
            finally:
                conn.close()
    except (sqlite3.Error, TypeError, ValueError):
        return False


def gmp_history(symbol, limit=60):
    sym = clean_symbol(symbol)
    if sym is None:
        return []
    try:
        with _lock:
            conn = _db()
            try:
                rows = conn.execute("SELECT id, symbol, at, gmp, source, note, via FROM gmp "
                                    "WHERE symbol = ? ORDER BY at DESC, id DESC LIMIT ?",
                                    (sym, int(limit))).fetchall()
            finally:
                conn.close()
    except sqlite3.Error:
        return []
    return [dict(r) for r in reversed(rows)]


def gmp_latest_many(symbols):
    """{symbol: [oldest … newest]} for many symbols, in one read."""
    syms = [s for s in (clean_symbol(x) for x in symbols) if s]
    if not syms:
        return {}
    out = {}
    try:
        with _lock:
            conn = _db()
            try:
                marks = ",".join("?" * len(syms))
                rows = conn.execute("SELECT id, symbol, at, gmp, source, note, via FROM gmp "
                                    "WHERE symbol IN (%s) ORDER BY at ASC, id ASC" % marks, syms).fetchall()
            finally:
                conn.close()
    except sqlite3.Error:
        return {}
    for r in rows:
        out.setdefault(r["symbol"], []).append(dict(r))
    return {k: v[-60:] for k, v in out.items()}


def gmp_view(history, upper=None, lot=None, now=None):
    """What the page shows for a grey-market premium: the latest quote, what
    it implies at the top of the band, and which way it has been going."""
    if not history:
        return None
    last = history[-1]
    value = last["gmp"]
    prev = next((h["gmp"] for h in reversed(history[:-1]) if h["gmp"] != value), None)
    first = history[0]["gmp"]
    if prev is None:
        trend = "flat"
    else:
        trend = "up" if value > prev else "down"
    now = now or now_ist()
    age_h = None
    try:
        at = dt.datetime.fromisoformat(last["at"])
        if at.tzinfo is None:
            at = at.replace(tzinfo=IST)
        age_h = round((now - at).total_seconds() / 3600.0, 1)
    except (TypeError, ValueError):
        pass
    out = {"value": value, "at": last["at"], "source": last.get("source") or "", "note": last.get("note") or "",
           "trend": trend, "change": None if prev is None else round(value - prev, 2),
           "since_first": round(value - first, 2), "quotes": len(history), "age_hours": age_h,
           "stale": bool(age_h is not None and age_h > 36),
           "points": [{"at": h["at"], "gmp": h["gmp"]} for h in history[-40:]],
           "pct": None, "implied": None, "lot_gain": None}
    if upper:
        out["pct"] = round(100.0 * value / upper, 1)
        out["implied"] = round(upper + value, 2)
    if lot:
        out["lot_gain"] = round(value * lot, 2)
    return out


# The owner's own feed: a published sheet (CSV) or a JSON endpoint they are
# entitled to use. Columns or keys: symbol, gmp, and optionally asof, source,
# note. Read at most every FEED_MINUTES.
FEED_URL = os.environ.get("IPO_GMP_FEED_URL", "").strip()
FEED_MINUTES = max(2, int(os.environ.get("IPO_GMP_FEED_MINUTES", "10") or 10))
FEED_MAX_BYTES = 512 * 1024
_feed = {"at": 0.0, "ok": None, "rows": 0, "error": None, "running": False}


def parse_feed(text):
    """[{symbol, gmp, source, note}] from a CSV or JSON body."""
    text = str(text or "").strip()
    rows = []
    if text[:1] in "[{":
        try:
            body = json.loads(text)
        except ValueError:
            return []
        if isinstance(body, dict):
            body = body.get("rows") or body.get("data") or body.get("gmp") or []
        rows = [r for r in body if isinstance(r, dict)] if isinstance(body, list) else []
    else:
        try:
            rows = list(csv.DictReader(io.StringIO(text)))
        except csv.Error:
            return []
    out = []
    for r in rows[:500]:
        low = {str(k or "").strip().lower(): v for k, v in r.items()}
        sym = clean_symbol(low.get("symbol") or low.get("ticker") or low.get("scrip"))
        value = num(low.get("gmp") if low.get("gmp") is not None else low.get("premium"))
        if sym is None or value is None:
            continue
        out.append({"symbol": sym, "gmp": value,
                    "source": clean_text(low.get("source") or "", 80),
                    "note": clean_text(low.get("note") or low.get("remarks") or "", 200)})
    return out


def feed_apply(rows, known=None):
    """Store the feed's quotes that are new: a changed figure, or the same
    figure six hours on (so the line on the chart has a point for the day)."""
    known = set(known or [])
    stored = 0
    latest = gmp_latest_many([r["symbol"] for r in rows])
    now = now_ist()
    for r in rows:
        if known and r["symbol"] not in known:
            continue
        hist = latest.get(r["symbol"]) or []
        if hist:
            last = hist[-1]
            try:
                age = (now - dt.datetime.fromisoformat(last["at"])).total_seconds()
            except (TypeError, ValueError):
                age = 10 ** 9
            if abs(last["gmp"] - r["gmp"]) < 0.005 and age < 6 * 3600:
                continue
        if gmp_add(r["symbol"], r["gmp"], r["source"] or "feed", r["note"], via="feed"):
            stored += 1
    return stored


def _feed_fetch():
    try:
        import requests
    except Exception:
        return None
    if not FEED_URL.lower().startswith("https://"):
        return None
    try:
        with requests.get(FEED_URL, timeout=20, stream=True,
                          headers={"User-Agent": "altaha-ipo-desk/1.0", "Accept": "text/csv, application/json"}) as r:
            if r.status_code != 200:
                return None
            body = r.raw.read(FEED_MAX_BYTES + 1, decode_content=True)
            if len(body) > FEED_MAX_BYTES:
                return None
            return body.decode("utf-8", "replace")
    except Exception:
        return None


def feed_poll(known=None, force=False):
    """Read the owner's feed if it is due. Runs in the background; returns
    whether a read was started."""
    if not FEED_URL:
        return False
    if _feed["running"] or (not force and time.time() - _feed["at"] < FEED_MINUTES * 60):
        return False
    _feed["running"] = True
    _feed["at"] = time.time()

    def work():
        try:
            text = _feed_fetch()
            if text is None:
                _feed.update(ok=False, error="The feed could not be read.")
                return
            rows = parse_feed(text)
            stored = feed_apply(rows, known)
            _feed.update(ok=True, rows=len(rows), error=None, stored=stored)
        except Exception as e:                       # never let a feed take the desk down
            _feed.update(ok=False, error=str(e)[:160])
        finally:
            _feed["running"] = False

    threading.Thread(target=work, daemon=True, name="altaha-ipo-gmp-feed").start()
    return True


def feed_status():
    return {"configured": bool(FEED_URL), "ok": _feed["ok"], "rows": _feed["rows"],
            "error": _feed["error"], "every_minutes": FEED_MINUTES,
            "read_at": (dt.datetime.fromtimestamp(_feed["at"], IST).replace(microsecond=0).isoformat()
                        if _feed["at"] else None)}


# ═══════════════════════════ the prospectus ════════════════════════════════

_rhp_mem = {}                 # symbol -> reading
_rhp_jobs = {"queue": [], "running": False, "now": None}
RHP_RETRY = 6 * 3600          # after a prospectus could not be read


def _rhp_path(symbol):
    return os.path.join(RHP_DIR, "%s.json" % clean_symbol(symbol))


def rhp_cached(symbol, url=None):
    """The stored reading of a prospectus, or None."""
    sym = clean_symbol(symbol)
    if sym is None:
        return None
    hit = _rhp_mem.get(sym)
    if hit is None:
        try:
            with open(_rhp_path(sym), encoding="utf-8") as fh:
                hit = json.load(fh)
        except (OSError, ValueError):
            hit = None
        if hit is not None:
            _rhp_mem[sym] = hit
    if not hit:
        return None
    if ipo_rhp is not None and hit.get("version") != ipo_rhp.VERSION:
        return None
    if url and hit.get("url") and hit["url"] != url:
        return None
    if not hit.get("ok") and time.time() - float(hit.get("read_at_ts") or 0) > RHP_RETRY:
        return None
    return hit


def _rhp_store(symbol, reading):
    sym = clean_symbol(symbol)
    _rhp_mem[sym] = reading
    try:
        os.makedirs(RHP_DIR, exist_ok=True)
        tmp = _rhp_path(sym) + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(reading, fh)
        os.replace(tmp, _rhp_path(sym))
    except OSError:
        pass


def rhp_read_now(symbol, url):
    """Fetch and read one prospectus. Slow; called from the worker."""
    reading = {"ok": False, "url": url, "version": getattr(ipo_rhp, "VERSION", 0),
               "read_at": now_ist().replace(microsecond=0).isoformat(), "read_at_ts": time.time()}
    if ipo_rhp is None or not ipo_rhp.available():
        reading["error"] = "No PDF reader is installed on this server."
        return reading
    pages, done = ipo_rhp.fetch_pages(url)
    try:
        if pages is None:
            reading["error"] = "The prospectus could not be downloaded or opened."
        else:
            reading.update(ipo_rhp.read(pages))
            reading["url"] = url
            if not reading.get("ok"):
                reading["error"] = "The prospectus was opened but its sections could not be followed."
    except Exception as e:
        reading["error"] = "Reading stopped: %s" % str(e)[:120]
    finally:
        try:
            done()
        except Exception:
            pass
    return reading


def _rhp_worker():
    try:
        while True:
            with _lock:
                if not _rhp_jobs["queue"]:
                    _rhp_jobs["running"] = False
                    _rhp_jobs["now"] = None
                    return
                symbol, url = _rhp_jobs["queue"].pop(0)
                _rhp_jobs["now"] = symbol
            try:
                _rhp_store(symbol, rhp_read_now(symbol, url))
            except Exception:
                pass
            # The card on the board was drawn while this was still being
            # read. Work the issue out again now that it has been, so the
            # card gets its score without waiting for the next warm-up.
            try:
                detail(symbol)
            except Exception:
                pass
    finally:
        _rhp_jobs["running"] = False
        _rhp_jobs["now"] = None


def rhp_request(symbol, url):
    """The reading if there is one; otherwise queue it and say so."""
    sym = clean_symbol(symbol)
    if not url or ipo_rhp is None or not ipo_rhp.allowed(url):
        return {"state": "none"}
    hit = rhp_cached(sym, url)
    if hit is not None:
        out = dict(hit)
        out["state"] = "ok" if hit.get("ok") else "unreadable"
        return out
    with _lock:
        queued = any(s == sym for s, _u in _rhp_jobs["queue"]) or _rhp_jobs["now"] == sym
        if not queued and len(_rhp_jobs["queue"]) < 40:
            _rhp_jobs["queue"].append((sym, url))
        start = not _rhp_jobs["running"]
        if start:
            _rhp_jobs["running"] = True
    if start:
        threading.Thread(target=_rhp_worker, daemon=True, name="altaha-ipo-rhp").start()
    return {"state": "reading"}


# ═══════════════════════════ the arithmetic ════════════════════════════════

def _pct(a, b):
    """a over b as a percentage change, or None."""
    if a is None or b is None or b <= 0:
        return None
    return round(100.0 * (a / b - 1.0), 1)


_LENDER = re.compile(r"\b(financ\w*|bank|capital|housing|credit|lending|nbfc|micro ?financ\w*|fincorp|finserv|"
                     r"leasing|investments?)\b", re.I)


def metrics(fin, name=""):
    """Growth and quality, from the prospectus's own summary tables.

    Amounts are converted to crore when the table says what unit it is in;
    ratios do not need the unit and are worked out either way."""
    if not fin or not fin.get("rows") or not fin.get("periods"):
        return None
    rows, periods = fin["rows"], fin["periods"]
    n = len(periods)
    k = fin.get("to_crore")
    labelled = all(p.get("end") for p in periods)
    if labelled:
        annual = sorted((i for i, p in enumerate(periods) if p.get("annual")),
                        key=lambda i: periods[i]["end"], reverse=True)
        latest_col = max(range(n), key=lambda i: periods[i]["end"])
    else:
        annual = list(range(max(0, n - 3), n))      # stub first, then the years, newest first
        latest_col = 0
    if not annual:
        return None

    def val(key, i):
        r = rows.get(key)
        if not r or i >= len(r) or r[i] is None:
            return None
        return r[i]

    def money(v):
        return None if (v is None or k is None) else round(v * k, 2)

    years = []
    rev_key = "revenue" if rows.get("revenue") else "total_income"
    for i in annual[:3]:
        rev, pat = val(rev_key, i), val("pat", i)
        years.append({
            "label": periods[i]["label"], "end": periods[i].get("end"),
            "revenue": money(rev), "pat": money(pat), "revenue_raw": rev, "pat_raw": pat,
            "margin": round(100.0 * pat / rev, 1) if (rev and pat is not None and rev > 0) else None,
            "cfo": money(val("cfo", i)), "cfo_raw": val("cfo", i),
            "equity": money(val("equity", i)), "equity_raw": val("equity", i),
            "eps": val("eps_diluted", i) if val("eps_diluted", i) is not None else val("eps_basic", i),
        })
    y0 = years[0]
    y1 = years[1] if len(years) > 1 else None
    y2 = years[2] if len(years) > 2 else None

    out = {"unit": fin.get("unit"), "unit_known": k is not None, "years": years,
           "revenue_label": "Revenue" if rev_key == "revenue" else "Total income",
           "pages": fin.get("pages") or {}}
    out["revenue_growth"] = _pct(y0["revenue_raw"], y1["revenue_raw"]) if y1 else None
    if y2 and y0["revenue_raw"] and y2["revenue_raw"] and y2["revenue_raw"] > 0 and y0["revenue_raw"] > 0:
        out["revenue_cagr"] = round(100.0 * ((y0["revenue_raw"] / y2["revenue_raw"]) ** 0.5 - 1.0), 1)
    else:
        out["revenue_cagr"] = None
    out["pat_growth"] = _pct(y0["pat_raw"], y1["pat_raw"]) if (y1 and y1["pat_raw"] and y1["pat_raw"] > 0) else None
    out["margin"] = y0["margin"]
    out["loss_years"] = [y["label"] for y in years if y["pat_raw"] is not None and y["pat_raw"] < 0]
    out["pat_known"] = any(y["pat_raw"] is not None for y in years)

    eq0 = y0["equity_raw"]
    out["ronw"] = round(100.0 * y0["pat_raw"] / eq0, 1) if (y0["pat_raw"] is not None and eq0 and eq0 > 0) else None

    borrow = val("borrowings", latest_col)
    equity_latest = val("equity", latest_col)
    assets_latest = val("assets", latest_col)
    out["borrowings"] = money(borrow)
    out["equity"] = money(equity_latest)
    out["balance_label"] = periods[latest_col]["label"]
    out["debt_equity"] = round(borrow / equity_latest, 2) if (borrow is not None and equity_latest and equity_latest > 0) else None
    out["negative_equity"] = bool(equity_latest is not None and equity_latest <= 0)

    cfos = [y["cfo_raw"] for y in years if y["cfo_raw"] is not None]
    pats = [y["pat_raw"] for y in years if y["pat_raw"] is not None]
    out["cfo_latest_positive"] = None if y0["cfo_raw"] is None else bool(y0["cfo_raw"] > 0)
    out["cfo_to_pat"] = round(sum(cfos) / sum(pats), 2) if (len(cfos) == len(years) and pats and sum(pats) > 0) else None

    # A lender borrows to lend: its debt and its operating cash flow are the
    # business, not a warning. Told by its name, or by its balance sheet.
    heavy = bool(borrow and assets_latest and assets_latest > 0 and borrow / assets_latest > 0.55)
    out["lender"] = bool(_LENDER.search(name or "") and (heavy or borrow is None)) or \
        bool(heavy and cfos and all(c < 0 for c in cfos))

    # The stub period after the last full year, beside the same period a
    # year earlier when the prospectus gives it.
    out["stub"] = None
    if labelled:
        stubs = sorted((i for i, p in enumerate(periods) if not p.get("annual")),
                       key=lambda i: periods[i]["end"], reverse=True)
        if stubs and periods[stubs[0]]["end"] > periods[annual[0]]["end"]:
            i = stubs[0]
            prior = next((j for j in stubs[1:] if periods[j]["end"][5:] == periods[i]["end"][5:]), None)
            out["stub"] = {
                "label": periods[i]["label"], "revenue": money(val(rev_key, i)), "pat": money(val("pat", i)),
                "prev_label": periods[prior]["label"] if prior is not None else None,
                "revenue_growth": _pct(val(rev_key, i), val(rev_key, prior)) if prior is not None else None,
                "pat_prev": money(val("pat", prior)) if prior is not None else None,
            }
    return out


def valuation(issue, info, rhp, m):
    """What the top of the band values the company at, and what that is as a
    multiple of last year's profit."""
    upper = (issue or {}).get("band_high") or (info or {}).get("band_high")
    if not upper:
        return None
    out = {"at": upper, "market_cap": None, "pe": None, "pe_basis": None, "price_to_book": None,
           "peer_pe": (rhp or {}).get("peer_pe"), "shares_after": None}
    size = (info or {}).get("size") or {}
    before = ((rhp or {}).get("shares_before") or {}).get("shares")
    fresh_shares = size.get("fresh_shares") or 0
    if before:
        after = before + fresh_shares
        out["shares_after"] = int(after)
        out["market_cap"] = round(after * upper / 1e7, 0)
    y0 = (m or {}).get("years", [{}])[0] if m else {}
    pat = y0.get("pat")
    if out["market_cap"] and pat is not None and m and m.get("unit_known"):
        if pat > 0:
            out["pe"] = round(out["market_cap"] / pat, 1)
            out["pe_basis"] = "market value after the issue ÷ %s profit" % y0.get("label", "last year's")
        eq = m.get("equity")
        fresh = size.get("fresh_cr") or 0
        if eq is not None and (eq + fresh) > 0:
            out["price_to_book"] = round(out["market_cap"] / (eq + fresh), 1)
    if out["pe"] is None and y0.get("eps") and y0["eps"] > 0:
        out["pe"] = round(upper / y0["eps"], 1)
        out["pe_basis"] = "top of the band ÷ %s earnings per share" % y0.get("label", "last year's")
    out["loss_making"] = bool(y0.get("pat_raw") is not None and y0["pat_raw"] <= 0)
    return out


def _times(x):
    if x is None:
        return "—"
    return ("%.0f" % x if x >= 100 else "%.1f" % x if x >= 10 else "%.2f" % x) + "×"


def _cr(x):
    if x is None:
        return "—"
    if abs(x) >= 100000:
        return "₹%.2f lakh cr" % (x / 100000.0)
    return "₹{:,.0f} cr".format(x) if abs(x) >= 100 else "₹%.1f cr" % x


def checks(issue, info, subs, gmp, rhp, m, val):
    """The evidence, one line each. `tone` is 'good', 'bad', 'mixed' or
    'unknown' (could not be read). `weight` is how much it counts."""
    out = []
    stage = (issue or {}).get("stage")
    board = (issue or {}).get("board")

    def add(key, group, label, tone, value, note, weight, source):
        out.append({"key": key, "group": group, "label": label, "tone": tone, "value": value,
                    "note": note, "weight": weight, "source": source})

    # ── Demand: the exchange's own book ──
    if stage in ("open", "closed", "listed") and subs and subs.get("total") is not None:
        t = subs["total"]
        final = stage != "open"
        when = "at the close" if final else "so far"
        if t >= 10:
            tone, note = "good", "Bids came for %s the shares on offer %s." % (_times(t), when)
        elif t >= 2:
            tone, note = "good", "Comfortably covered %s: %s." % (when, _times(t))
        elif t >= 1:
            tone, note = "mixed", "Just covered %s: %s." % (when, _times(t))
        elif final:
            tone, note = "bad", "The issue closed with bids for less than the shares on offer."
        else:
            tone, note = "mixed", ("Not yet covered: %s. Institutions and large investors usually "
                                   "bid on the last day." % _times(t))
        add("demand", "Demand", "Overall subscription", tone, _times(t), note, 3 if final else 2, "NSE")
        cat = {c["key"]: c for c in subs.get("cats") or []}
        q = cat.get("qib")
        if q and q.get("times") is not None:
            qt = q["times"]
            if qt >= 5:
                tone, note = "good", "Funds bid for %s their portion. They read the prospectus for a living." % _times(qt)
            elif qt >= 1:
                tone, note = "mixed", "Funds have covered their portion (%s)%s." % (
                    _times(qt), "" if final else "; most of their bids arrive on the last afternoon")
            elif final:
                tone, note = "bad", "Funds did not take up their full portion (%s)." % _times(qt)
            else:
                tone, note = "unknown", "Funds have bid for %s of their portion so far; they usually wait for the last day." % _times(qt)
            add("qib", "Demand", "Institutions", tone, _times(qt), note, 3 if final else 1, "NSE")
        r = cat.get("retail")
        if r and r.get("times") is not None:
            rt = r["times"]
            tone = "good" if rt >= 3 else "mixed" if rt >= 1 or not final else "bad"
            note = ("Individuals bid for %s their portion." % _times(rt)) if rt >= 1 else \
                "Individuals have bid for %s of their portion." % _times(rt)
            add("retail", "Demand", "Retail", tone, _times(rt), note, 1, "NSE")
    elif stage == "upcoming":
        add("demand", "Demand", "Overall subscription", "unknown", "—",
            "Bidding has not opened. The figures appear here from the first morning.", 2, "NSE")

    # ── The grey market: unofficial ──
    if gmp and gmp.get("pct") is not None and stage != "listed":
        p = gmp["pct"]
        if p >= 20:
            tone, note = "good", "Quoted %s above the top of the band." % ("%.0f%%" % p)
        elif p >= 5:
            tone, note = "good", "A modest premium: %.0f%% above the top of the band." % p
        elif p > -3:
            tone, note = "mixed", "Close to the issue price: the grey market expects a flat listing."
        else:
            tone, note = "bad", "Quoted below the issue price."
        if gmp.get("stale"):
            note += " The last quote is more than a day old."
        elif gmp.get("trend") == "down" and gmp.get("change"):
            note += " It has come down from the quote before."
        elif gmp.get("trend") == "up" and gmp.get("change"):
            note += " It has gone up from the quote before."
        add("gmp", "Grey market", "Grey-market premium", tone,
            ("+" if gmp["value"] > 0 else "") + "₹{:,.0f}".format(gmp["value"]), note, 1, "Unofficial")

    # ── Growth and quality: the prospectus ──
    if m:
        g = m.get("revenue_cagr") if m.get("revenue_cagr") is not None else m.get("revenue_growth")
        basis = "a year over two years" if m.get("revenue_cagr") is not None else "over the last year"
        if g is not None:
            tone = "good" if g >= 15 else "mixed" if g >= 5 else "bad"
            note = "%s grew %.0f%% %s." % (m["revenue_label"], g, basis) if g >= 0 else \
                "%s fell %.0f%% %s." % (m["revenue_label"], abs(g), basis)
            add("growth", "Growth", "Sales growth", tone, "%+.0f%%" % g, note, 2, "Prospectus")
        if m.get("pat_known"):
            losses = m.get("loss_years") or []
            y0 = m["years"][0]
            if losses and y0["label"] in losses:
                tone, note = "bad", "It made a loss in %s, its latest full year." % y0["label"]
            elif losses:
                tone, note = "mixed", "Profitable now, but it made a loss in %s." % " and ".join(losses)
            elif m.get("margin") is not None and m["margin"] < 3:
                tone, note = "mixed", "Profitable in every year shown, on a thin margin of %.1f%%." % m["margin"]
            else:
                tone, note = "good", "Profitable in every year shown" + (
                    ", keeping %.0f paise of each rupee of sales." % m["margin"] if m.get("margin") is not None else ".")
            add("profit", "Quality", "Profit", tone,
                ("%.1f%% margin" % m["margin"]) if m.get("margin") is not None else "—", note, 2, "Prospectus")
        if m.get("ronw") is not None and not m.get("negative_equity"):
            r = m["ronw"]
            tone = "good" if r >= 15 else "mixed" if r >= 8 else "bad"
            add("ronw", "Quality", "Return on equity", tone, "%.0f%%" % r,
                "It earned ₹%.0f on every ₹100 of shareholders' money in %s." % (r, m["years"][0]["label"]),
                2, "Prospectus")
        if m.get("lender"):
            add("debt", "Quality", "Debt", "unknown", "A lender",
                "It borrows in order to lend, so debt and operating cash flow are not judged the usual way.",
                0, "Prospectus")
        else:
            if m.get("negative_equity"):
                add("debt", "Quality", "Debt", "bad", "Negative equity",
                    "Its liabilities were larger than its assets at %s." % m["balance_label"], 2, "Prospectus")
            elif m.get("debt_equity") is not None:
                d = m["debt_equity"]
                tone = "good" if d <= 0.5 else "mixed" if d <= 1.5 else "bad"
                note = ("It owed ₹%.0f for every ₹100 of its own money at %s." % (d * 100, m["balance_label"])
                        if d > 0.005 else "It had no borrowings at %s." % m["balance_label"])
                add("debt", "Quality", "Debt", tone, "%.2f× equity" % d, note, 2, "Prospectus")
            if m.get("cfo_latest_positive") is not None:
                ratio = m.get("cfo_to_pat")
                if not m["cfo_latest_positive"]:
                    tone, note = "bad", ("Its operations used more cash than they brought in during %s. "
                                         "Profit that does not turn into cash is worth a second look." % m["years"][0]["label"])
                elif ratio is not None and ratio < 0.5:
                    tone, note = "mixed", "Over the years shown, only %.0f%% of profit turned into cash from operations." % (ratio * 100)
                else:
                    tone, note = "good", "Its operations brought in cash in %s." % m["years"][0]["label"]
                add("cash", "Quality", "Cash from operations", tone,
                    "Positive" if m["cfo_latest_positive"] else "Negative", note, 2, "Prospectus")

    # ── Price ──
    if val:
        peer = val.get("peer_pe") or {}
        if val.get("pe") is not None:
            pe = val["pe"]
            if peer.get("avg") is not None:
                if pe <= peer["avg"] * 0.9:
                    tone, note = "good", "Below the average of the listed peers the prospectus names (%.0f)." % peer["avg"]
                elif pe <= peer.get("high", peer["avg"]) * 1.0:
                    tone, note = "mixed", "Within the range of the listed peers the prospectus names (%.0f to %.0f)." % (
                        peer.get("low", 0), peer.get("high", 0))
                else:
                    tone, note = "bad", "Above every listed peer the prospectus names (highest %.0f)." % peer.get("high", 0)
            else:
                tone = "good" if pe <= 20 else "mixed" if pe <= 45 else "bad"
                note = "The top of the band is %.0f times last year's profit. The prospectus's peer range could not be read." % pe
            add("price", "Price", "Price to earnings", tone, "%.0f×" % pe, note, 2, "Prospectus")
        elif val.get("loss_making"):
            add("price", "Price", "Price to earnings", "bad", "No earnings",
                "It made no profit last year, so the price rests on what it may earn later.", 2, "Prospectus")

    # ── The issue itself ──
    size = (info or {}).get("size") or {}
    if size.get("ofs_pct") is not None:
        o = size["ofs_pct"]
        if o <= 25:
            tone, note = "good", ("All of the money raised goes to the company." if o == 0 else
                                  "Most of the money raised goes to the company.")
        elif o < 70:
            tone, note = "mixed", "%.0f%% of the money goes to existing shareholders who are selling, not to the company." % o
        else:
            tone, note = "bad", ("%.0f%% of the money goes to existing shareholders who are selling. "
                                 "The company itself receives little or none." % o)
        add("ofs", "The offer", "Where the money goes", tone,
            "%.0f%% to sellers" % o if o else "100% to company", note, 1, "NSE")
    if board == "sme":
        add("board", "The offer", "Listing board", "mixed", "NSE SME",
            "An SME issue: applications are in large lots, the shares trade thinly after listing "
            "and results come twice a year, not four times.", 1, "NSE")

    # ── What the company itself warns of ──
    # Every prospectus runs to seventy or more risk factors, and somewhere in
    # them nearly every one mentions borrowings or a court case. SEBI has the
    # company list them most material first, so the warning signs that count
    # are the ones near the top.
    risks = (rhp or {}).get("risks")
    if risks:
        near = [f for f in risks.get("flags") or [] if f.get("serious") and f.get("first", 999) <= RISK_TOP]
        labels = [f["label"].lower() for f in near]
        n = len(near)
        tone = "good" if n <= 1 else "mixed" if n <= 3 else "bad"
        if labels:
            note = "Among the first %d of its %d risk factors, the company lists: %s." % (
                min(RISK_TOP, risks["count"]), risks["count"], ", ".join(labels))
        else:
            note = ("None of the company-specific warning signs this page looks for appear among the "
                    "first %d of its %d risk factors." % (min(RISK_TOP, risks["count"]), risks["count"]))
        add("risks", "Risks", "Warning signs near the top of the risk factors", tone,
            "%d found" % n, note, 2, "Prospectus")
    return out


# How far down the risk factors a warning sign still counts as prominent.
RISK_TOP = 15
SCORE_MIN_COVERAGE = 50       # per cent of what the page looks for

# What the page would like to have read. Used to say how complete a score is.
_WANTED = [("demand", 3), ("qib", 2), ("growth", 2), ("profit", 2), ("ronw", 2), ("debt", 2),
           ("cash", 2), ("price", 2), ("ofs", 1), ("risks", 2)]


def score(items):
    """Roll the evidence into one figure.

    Good counts in full, mixed counts half, bad counts nothing, and what
    could not be read is left out of the sum and reported as missing."""
    read = [c for c in items if c["tone"] != "unknown" and c["weight"] > 0]
    total = sum(c["weight"] for c in read)
    got = sum(c["weight"] * (1.0 if c["tone"] == "good" else 0.5 if c["tone"] == "mixed" else 0.0) for c in read)
    have = {c["key"] for c in read} | {c["key"] for c in items if c["weight"] == 0}
    wanted = sum(w for _k, w in _WANTED)
    covered = sum(w for k, w in _WANTED if k in have)
    coverage = round(100.0 * covered / wanted)
    out = {"value": None, "band": "thin", "label": "Too little could be read to score this issue",
           "good": sum(1 for c in read if c["tone"] == "good"),
           "mixed": sum(1 for c in read if c["tone"] == "mixed"),
           "bad": sum(1 for c in read if c["tone"] == "bad"),
           "read": len(read), "coverage": coverage,
           "missing": [k for k, _w in _WANTED if k not in have]}
    # A figure needs breadth as well as weight: three lines about demand add
    # up to "enough weight" on their own, and an issue is not favourable
    # because it was bid for. Half of what the page looks for must be read.
    if total >= 6 and coverage >= SCORE_MIN_COVERAGE:
        v = round(100.0 * got / total)
        out["value"] = v
        if v >= 67:
            out["band"], out["label"] = "for", "Most of the evidence is favourable"
        elif v >= 45:
            out["band"], out["label"] = "mixed", "The evidence is mixed"
        else:
            out["band"], out["label"] = "against", "Most of the evidence is unfavourable"
    return out


# ═══════════════════════════ fetching the lists ════════════════════════════

_cache = {}        # key -> {"at": ts, "value": …, "ok": bool}


def _get_json(url, params=None):
    if nse_http is None:
        return None
    try:
        return nse_http.get_json(url, params=params, referer=REFERER, deadline=nse_http.INTERACTIVE_DEADLINE)
    except Exception:
        return None


def _cached(key, ttl, fetch, keep=True):
    """`fetch()` at most every `ttl` seconds. A failed read keeps the last
    good answer for as long as there is one."""
    hit = _cache.get(key)
    now = time.time()
    if hit and now - hit["at"] < ttl:
        return hit["value"], hit["ok"], hit["at"]
    value = fetch()
    if value is not None:
        _cache[key] = {"at": now, "value": value, "ok": True}
        return value, True, now
    if hit and keep:
        # Ask again in a minute, not on every request.
        _cache[key] = {"at": now - ttl + 60, "value": hit["value"], "ok": False, "good_at": hit.get("good_at", hit["at"])}
        return hit["value"], False, hit.get("good_at", hit["at"])
    _cache[key] = {"at": now - ttl + 45, "value": None, "ok": False}
    return None, False, None


def _rows(body):
    if isinstance(body, list):
        return [r for r in body if isinstance(r, dict)]
    if nse_http is not None:
        try:
            r = nse_http.rows(body)
            return [x for x in (r or []) if isinstance(x, dict)]
        except Exception:
            return []
    return []


def issue_from_row(row, source, now=None):
    """One issue, from a row of any of the three lists."""
    symbol = clean_symbol(row.get("symbol"))
    if symbol is None or not is_equity(row):
        return None
    name = clean_text(row.get("companyName") or row.get("company"), 120) or symbol
    if source == "past":
        open_day, close_day = parse_day(row.get("ipoStartDate")), parse_day(row.get("ipoEndDate"))
        listing = parse_day(row.get("listingDate"))
        low, high = parse_band(row.get("priceRange"))
        final = num(row.get("issuePrice"))
        # The final price is inside the band. A figure that is not is some
        # other number in the wrong column, and is left out.
        if final is not None and high and not (0.5 * (low or high) <= final <= 1.01 * high):
            final = None
        series = row.get("securityType")
    else:
        open_day, close_day = parse_day(row.get("issueStartDate")), parse_day(row.get("issueEndDate"))
        listing = None
        low, high = parse_band(row.get("issuePrice"))
        final = None
        series = row.get("series")
    if not open_day or not close_day:
        return None
    shares = num(row.get("issueSize"))
    times = num(row.get("noOfTotalMeantcons"))
    if times is None:
        times = num(row.get("noOfTime"))
    out = {
        "symbol": symbol, "name": name, "board": board_of(series),
        "series": "SME" if board_of(series) == "sme" else "EQ",
        "open": open_day, "close": close_day, "listing": listing,
        "listing_expected": None if listing else add_working_days(close_day, 3),
        "band_low": low, "band_high": high, "issue_price": final,
        "kind": clean_text(row.get("issueType"), 60) or None,
        "shares": shares,
        "size_cr": round(shares * high / 1e7, 1) if (shares and high) else None,
        "times": None if times is None else round(times, 2),
        "stage": stage_of(open_day, close_day, listing, now),
    }
    return out


def _fetch_list(url, source):
    def fetch():
        body = _get_json(url)
        if body is None:
            return None
        rows = _rows(body)
        if source == "past":
            cutoff = (now_ist().date() - dt.timedelta(days=PAST_DAYS)).isoformat()
            keep = []
            for r in rows:
                end = parse_day(r.get("ipoEndDate"))
                if end and end >= cutoff and is_equity(r):
                    keep.append(r)
                if len(keep) >= 60:
                    break
            rows = keep
        return rows
    return fetch


def lists(now=None):
    """Every issue the desk knows about, newest stage first, with the health
    of each of the three reads."""
    now = now or now_ist()
    live = bidding_now(now)
    open_rows, ok_open, at_open = _cached("open", TTL_LIVE if live else TTL_QUIET, _fetch_list(URL_OPEN, "open"))
    up_rows, ok_up, _ = _cached("upcoming", TTL_QUIET, _fetch_list(URL_UPCOMING, "upcoming"))
    past_rows, ok_past, _ = _cached("past", TTL_PAST, _fetch_list(URL_PAST, "past"))
    issues = {}
    for rows, source in ((past_rows, "past"), (up_rows, "upcoming"), (open_rows, "open")):
        for row in rows or []:
            issue = issue_from_row(row, source, now)
            if issue is None:
                continue
            prior = issues.get(issue["symbol"])
            if prior:
                # A later list knows more: keep what the earlier one had and
                # the later one lacks.
                for key, value in prior.items():
                    if issue.get(key) is None and value is not None:
                        issue[key] = value
                issue["stage"] = stage_of(issue["open"], issue["close"], issue["listing"], now)
            issues[issue["symbol"]] = issue
    out = list(issues.values())
    listed = sorted([i for i in out if i["stage"] == "listed"], key=lambda i: i["listing"] or "", reverse=True)[:PAST_MAX]
    rest = [i for i in out if i["stage"] != "listed"]
    order = {"open": 0, "upcoming": 1, "closed": 2}
    rest.sort(key=lambda i: (order.get(i["stage"], 9),
                             i["close"] if i["stage"] == "open" else i["open"] if i["stage"] == "upcoming" else
                             "".join(chr(255 - ord(c)) for c in i["close"])))
    health = {"open": ok_open, "upcoming": ok_up, "past": ok_past,
              "open_read_at": (dt.datetime.fromtimestamp(at_open, IST).replace(microsecond=0).isoformat()
                               if at_open else None)}
    return rest + listed, health


def fetch_detail(symbol, series):
    key = "detail:%s" % symbol
    ttl = TTL_LIVE if bidding_now() else TTL_QUIET

    def fetch():
        body = _get_json(URL_DETAIL, params={"symbol": symbol, "series": series})
        if not isinstance(body, dict) or not body.get("issueInfo"):
            return None
        return body
    value, ok, _at = _cached(key, ttl, fetch)
    return value, ok


# ═══════════════════════════ what the routes return ════════════════════════

_enriched = {}        # symbol -> the few figures a card shows from the detail
_warm = {"at": 0.0, "running": False}
WARM_EVERY = 600


def _card_extras(symbol):
    return dict(_enriched.get(symbol) or {})


def _remember(symbol, d):
    sc = d.get("score") or {}
    info = d.get("info") or {}
    rhp = d.get("rhp") or {}
    _enriched[symbol] = {
        "lot": info.get("lot"),
        "min_amount": d.get("min_amount"),
        "score": sc.get("value"), "band": sc.get("band"), "verdict": sc.get("label"),
        "coverage": sc.get("coverage"),
        "good": sc.get("good"), "mixed": sc.get("mixed"), "bad": sc.get("bad"),
        "rhp": rhp.get("state"),
        "about": ((rhp.get("business") or {}).get("text") or "")[:220] or None,
        "ofs_pct": (info.get("size") or {}).get("ofs_pct"),
        "total_cr": (info.get("size") or {}).get("total_cr"),
        "times_detail": (d.get("subscription") or {}).get("total"),
        "founded": rhp.get("founded"),
        "qib": next((c["times"] for c in ((d.get("subscription") or {}).get("cats") or []) if c["key"] == "qib"), None),
        "retail": next((c["times"] for c in ((d.get("subscription") or {}).get("cats") or []) if c["key"] == "retail"), None),
    }


def _warm_start(issues):
    """Fill in the cards in the background: one exchange call per issue, a
    second apart, and each prospectus queued behind the last."""
    if _warm["running"] or time.time() - _warm["at"] < WARM_EVERY:
        return False
    todo = [i for i in issues if i["stage"] != "listed"][:30]
    if not todo:
        return False
    _warm["running"] = True
    _warm["at"] = time.time()

    def work():
        try:
            for issue in todo:
                try:
                    detail(issue["symbol"], _issues=issues)
                except Exception:
                    pass
                time.sleep(1.0)
        finally:
            _warm["running"] = False

    threading.Thread(target=work, daemon=True, name="altaha-ipo-warm").start()
    return True


def board(warm=True):
    """The desk: every issue with what a card needs."""
    now = now_ist()
    issues, health = lists(now)
    symbols = [i["symbol"] for i in issues]
    if FEED_URL:
        feed_poll(known=symbols)
    quotes = gmp_latest_many(symbols)
    for issue in issues:
        extra = _card_extras(issue["symbol"])
        issue.update({k: v for k, v in extra.items() if v is not None or k not in issue})
        if issue.get("times") is None and issue["stage"] != "upcoming":
            issue["times"] = issue.get("times_detail")
        issue.pop("times_detail", None)
        upper = issue.get("band_high")
        issue["gmp"] = gmp_view(quotes.get(issue["symbol"]), upper, issue.get("lot"), now) \
            if issue["stage"] != "listed" else None
        if issue.get("lot") and upper and not issue.get("min_amount"):
            issue["min_amount"] = round(issue["lot"] * upper * (2 if issue["board"] == "sme" else 1), 2)
    if warm:
        _warm_start(issues)
    counts = {}
    for i in issues:
        counts[i["stage"]] = counts.get(i["stage"], 0) + 1
    any_ok = any(health[k] for k in ("open", "upcoming", "past"))
    return {
        "available": bool(issues) or any_ok,
        "message": None if (issues or any_ok) else "NSE's IPO lists could not be read just now.",
        "asof": now.replace(microsecond=0).isoformat(),
        "bidding_now": bidding_now(now),
        "issues": issues, "counts": counts, "health": health,
        "gmp": {"note": GMP_NOTE, "feed": feed_status(),
                "quoted": sum(1 for i in issues if i.get("gmp"))},
        # Cards are still filling in while the details are being fetched or
        # a prospectus is still being read; the page asks again sooner.
        "warming": bool(_warm["running"] or _rhp_jobs["running"]),
        "disclaimer": DISCLAIMER,
    }


def find_issue(symbol, issues=None):
    sym = clean_symbol(symbol)
    if sym is None:
        return None
    if issues is None:
        issues, _health = lists()
    return next((i for i in issues if i["symbol"] == sym), None)


def detail(symbol, _issues=None):
    """Everything about one issue. None when the desk does not know it."""
    sym = clean_symbol(symbol)
    issue = find_issue(sym, _issues)
    if issue is None:
        return None
    issue = dict(issue)
    now = now_ist()
    raw, ok = fetch_detail(sym, issue["series"])
    info = parse_info(raw) if raw else None
    subs = parse_bids(raw) if raw else None
    demand = parse_demand(raw) if raw else None
    if info:
        for key in ("band_low", "band_high"):
            if issue.get(key) is None and info.get(key) is not None:
                issue[key] = info[key]
        if info.get("name") and (not issue.get("name") or issue["name"] == sym):
            issue["name"] = info["name"]
    if subs is None and issue.get("times") is not None and issue["stage"] != "upcoming":
        subs = {"asof": None, "book": "NSE", "total": issue["times"],
                "cats": [{"key": "total", "label": "Whole issue", "hint": "Every category together",
                          "offered": issue.get("shares"), "bid": None, "times": issue["times"]}]}
    upper = issue.get("band_high")
    lot = (info or {}).get("lot")
    # An SME application is for at least two lots (above ₹2 lakh).
    min_lots = 2 if issue["board"] == "sme" else 1
    min_amount = round(lot * upper * min_lots, 2) if (lot and upper) else None

    rhp_url = ((info or {}).get("links") or {}).get("rhp")
    rhp = rhp_request(sym, rhp_url) if rhp_url else {"state": "none"}
    reading = rhp if rhp.get("state") == "ok" else None
    m = metrics((reading or {}).get("financials"), issue.get("name") or "")
    val = valuation(issue, info, reading, m)
    history = gmp_history(sym) if issue["stage"] != "listed" else []
    gmp = gmp_view(history, upper, lot, now)
    items = checks(issue, info, subs, gmp, reading, m, val)
    sc = score(items)

    out = {
        "symbol": sym, "issue": issue, "info": info, "info_ok": bool(ok and info),
        "subscription": subs, "demand": demand,
        "timeline": timeline(issue["open"], issue["close"], issue.get("listing"), now),
        "min_lots": min_lots, "min_amount": min_amount,
        "gmp": gmp, "gmp_history": history[-40:], "gmp_note": GMP_NOTE,
        "rhp": rhp, "metrics": m, "valuation": val,
        "checks": items, "score": sc,
        "links": dict((info or {}).get("links") or {},
                      nse="%s/market-data/issue-information?symbol=%s&series=%s&type=Active" % (NSE, sym, issue["series"])),
        "bidding_now": bidding_now(now) and issue["stage"] == "open",
        "asof": now.replace(microsecond=0).isoformat(),
        "disclaimer": DISCLAIMER,
    }
    _remember(sym, out)
    return out
