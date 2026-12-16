"""
Altaha Screener — Live Corporate Announcements

Where news actually starts. By the time a headline appears on a news site the
filing has been public for minutes; the exchange feed is the primary source and
it is free.

DESIGN DECISIONS WORTH KNOWING

  · BSE, not NSE. NSE's announcements endpoint needs a browser-like cookie
    handshake that fails often from a datacenter IP. BSE serves plain JSON.

  · Matched on ISIN, not company name. BSE keys announcements by its own scrip
    code; NSE keys everything by symbol. Fuzzy-matching "RELIANCE INDUSTRIES
    LTD" against "Reliance Industries Limited" is a bug generator. Both
    exchanges publish ISIN, so the join is exact.

  · Rule-based categories, not an LLM. Two reasons. It costs nothing, and an
    incorrect AI summary of a regulatory filing is worse than no summary — it
    invents confidence. This module reports the exchange's own headline and
    category, and adds a transparent keyword classification that can be read
    and argued with. It never paraphrases the filing.

  · Importance is a heuristic, and says so. It ranks what usually moves price:
    results, orders, fundraising, ratings, resignations. It is not a
    prediction, and the UI labels it as a sorting aid.

The high-value use is not the feed on its own — it is the JOIN. A stock trading
at four times normal volume with a filing eleven minutes old is a different
object from the same volume with no filing, and no retail tool in India puts
those two facts side by side.
"""

import csv
import datetime as dt
import io
import os
import re
import threading
import time

import requests

BSE_ANN = "https://api.bseindia.com/BseIndiaAPI/api/AnnSubCategoryGetData/w"
BSE_SCRIPS = ("https://api.bseindia.com/BseIndiaAPI/api/ListofScripData/w"
              "?Group=&Scripcode=&industry=&segment=Equity&status=Active")
BSE_PDF = "https://www.bseindia.com/xml-data/corpfiling/AttachLive/"
NSE_LIST = "https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv"

# BSE rejects requests without a browser-shaped Referer and Origin.
HEAD = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/122.0 Safari/537.36"),
    "Accept": "application/json, text/plain, */*",
    "Referer": "https://www.bseindia.com/",
    "Origin": "https://www.bseindia.com",
}

# BSE's API sits behind a WAF that hands out cookies on the public site and
# then expects them on api.bseindia.com. The scrip-master endpoint tolerates a
# cold request; the announcements endpoint returns an empty JSON object — 200,
# no error, no data — which is precisely the symptom seen in production.
# Every request now goes through a session warmed on the public pages first.
_warm = {"at": 0.0}

# BSE and NSE sit behind firewalls that refuse cloud data-centre addresses,
# above all ones outside India: from Render both answer HTTP 403 to every
# request, warmed session or not, because the block is on the IP. The fix is
# to leave from an Indian address. EXCHANGE_PROXY takes a proxy URL such as
#     http://user:password@in.proxy.example:8000
# and routes this module's exchange requests through it, and nothing else:
# HTTPS_PROXY would also work but would send every outbound call the app makes
# (the AI APIs, R2 backups, press feeds) through a paid proxy too.
# Unset = direct, as before. The URL carries a password, so it is never echoed
# back: see _proxy_label and _scrub.
EXCHANGE_PROXY = (os.environ.get("EXCHANGE_PROXY") or "").strip()


def _proxy_problem(url):
    """Why a proxy URL cannot be used, or '' when it can. A value copied from
    an example ("http://username:password@host:port") must be ignored with a
    plain note, not handed to requests: that turned every exchange request
    into "InvalidURL", including the NSE route that needs no proxy at all."""
    if not url:
        return ""
    try:
        from urllib.parse import urlsplit
        u = urlsplit(url)
        if u.scheme not in ("http", "https", "socks5", "socks5h"):
            return "it must start with http://"
        if not u.hostname or "." not in u.hostname:
            return "it has no proxy host"
        if u.port is None:
            return "it has no port number"
    except ValueError:
        return "its port is not a number"
    except Exception:
        return "it could not be read"
    return ""


PROXY_PROBLEM = _proxy_problem(EXCHANGE_PROXY)
if PROXY_PROBLEM:
    PROXY_PROBLEM = "EXCHANGE_PROXY is set but ignored: " + PROXY_PROBLEM + "."
PROXIES = ({"http": EXCHANGE_PROXY, "https": EXCHANGE_PROXY}
           if EXCHANGE_PROXY and not PROXY_PROBLEM else {})


class _ExchangeSession(requests.Session):
    """A Session that sends every request through EXCHANGE_PROXY when set.
    Setting Session.proxies is not enough: requests lets an HTTPS_PROXY
    environment variable override it, so the proxy goes on each request."""

    def request(self, method, url, **kw):
        if PROXIES and not kw.get("proxies"):
            kw["proxies"] = PROXIES
        return super().request(method, url, **kw)


_session = _ExchangeSession()


def _proxy_label() -> str:
    """Host and port of the proxy, never the credentials. '' when direct."""
    if not PROXIES:
        return ""
    try:
        from urllib.parse import urlsplit
        u = urlsplit(EXCHANGE_PROXY if "://" in EXCHANGE_PROXY else "http://" + EXCHANGE_PROXY)
        return f"{u.hostname}:{u.port}" if u.port else (u.hostname or "set")
    except Exception:
        return "set"


def _scrub(text) -> str:
    """Remove the proxy URL and its password from anything shown to a user.
    requests puts the proxy in some error messages."""
    t = str(text or "")
    if EXCHANGE_PROXY:
        t = t.replace(EXCHANGE_PROXY, "[proxy]")
        try:
            from urllib.parse import urlsplit
            u = urlsplit(EXCHANGE_PROXY if "://" in EXCHANGE_PROXY else "http://" + EXCHANGE_PROXY)
            for secret in (u.password, u.username):
                if secret and len(secret) >= 3:
                    t = t.replace(secret, "***")
        except Exception:
            pass
    return t


def _warm_session(force=False):
    if not force and time.time() - _warm["at"] < 1800:
        return
    for url in ("https://www.bseindia.com/",
                "https://www.bseindia.com/corporates/ann.html"):
        try:
            _session.get(url, headers={"User-Agent": HEAD["User-Agent"],
                                       "Accept": "text/html,application/xhtml+xml"},
                         timeout=20)
        except Exception:
            pass
    _warm["at"] = time.time()


POLL_SECONDS = int(os.environ.get("ANN_POLL_SECONDS", "300") or 300)
MAX_STORED = int(os.environ.get("ANN_MAX_STORED", "1200") or 1200)
LOOKBACK_DAYS = int(os.environ.get("ANN_LOOKBACK_DAYS", "3") or 3)

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))

_lock = threading.Lock()
_state = {
    "items": [],            # newest first
    # Order wins kept apart from the general feed. A week of NSE filings is
    # ~5,000 rows, most of them trading-window notices, so the MAX_STORED cap
    # on "items" would push a Monday order out before Friday. The WOW view
    # reads from here.
    "orders": [],
    "by_symbol": {},        # SYMBOL -> [item, ...]
    "isin_to_symbol": {},
    "scrip_to_isin": {},
    "maps_built": None,
    "last_poll": None,
    "error": None,
    "polls": 0,
    "fetched": 0,
    "variant": None,
    "attempts": [],
}


# ---------------------------------------------------------------------------
# Classification — transparent keyword rules, no model
# ---------------------------------------------------------------------------

RULES = [
    # Order matters: the first match wins, so narrow and high-consequence rules
    # come before broad ones. "SEBI order" and "court order" would otherwise be
    # classified as an order WIN, which is close to the opposite of the truth.
    ("Regulatory action", 5, r"\b(penalt\w*|show cause|SEBI order|adjudicat\w*|prosecution|"
                             r"warning letter|USFDA|US ?FDA|import alert|Form 483|"
                             r"insolvency|NCLT|NCLAT|CIRP|freez\w* of|suspension of trading|"
                             r"search and seizure|income tax (raid|survey|search))\b"),
    ("Results", 5, r"\b(financial results?|quarterly results?|un-?audited results?|"
                   r"audited results?|earnings release|standalone and consolidated results?)\b"),
    ("M&A", 5, r"\b(acquisition|acquir\w*|merger|amalgamation|scheme of arrangement|"
               r"divest\w*|stake sale|slump sale|open offer)\b"),
    ("Buyback", 5, r"\bbuy-?back\b"),
    ("Order win", 5, r"\b(letter of (award|intent)|LoA|work order|purchase order|"
                     r"order (win|received|bagged)|receipt of order|bagged|"
                     r"awarded (a |the )?(contract|project|order)|new contract)\b"),
    ("Fundraise", 4, r"\b(fund ?rais\w*|preferential (issue|allotment)|QIP|rights issue|"
                     r"NCD|debenture|warrants|FCCB|raising of (funds|capital))\b"),
    ("Bonus / Split", 4, r"\b(bonus issue|stock split|sub-?division of (equity )?shares?)\b"),
    ("Credit rating", 4, r"\b(credit rating|rating (action|revision|upgrade|downgrade)|"
                         r"CRISIL|ICRA|CARE Ratings|India Ratings|Brickwork)\b"),
    ("Management change", 4, r"\b(resign\w*|cessation|appointment of|appointed as|"
                             r"managing director|chief (executive|financial|operating) officer|"
                             r"CFO|CEO|MD & CEO|company secretary|"
                             r"re-?designation|demise of)\b"),
    ("Pledge", 4, r"\b(pledge\w*|encumbrance|invocation|release of pledge)\b"),
    ("Dividend", 3, r"\bdividend\b"),
    ("Capacity / capex", 3, r"\b(commercial production|capacity expansion|new (plant|facility)|"
                            r"commission(ed|ing)|capex|greenfield|brownfield)\b"),
    ("Board meeting", 2, r"\bboard meeting\b"),
    ("Investor meet", 1, r"\b(investor (meet|conference|presentation|day)|analyst meet|"
                         r"earnings call|con-?call|schedule of analyst)\b"),
    ("Trading window", 0, r"\b(trading window|closure of trading window)\b"),
    ("Compliance", 0, r"\b(regulation 74|reconciliation of share capital|"
                      r"certificate under regulation|newspaper (publication|advertisement)|"
                      r"shareholding pattern|corporate governance report|"
                      r"related party transaction disclosure|loss of share certificate|"
                      r"duplicate share certificate|voting results|scrutinizer)\b"),
]

IMPORTANCE = {5: "critical", 4: "high", 3: "medium", 2: "low", 1: "low", 0: "routine"}


def classify(text: str):
    """(category, importance_label, weight). First matching rule wins."""
    t = text or ""
    # An inspection report may close an inspection. Never turn an explicit
    # enforcement action into a neutral update merely because it mentions EIR.
    if not re.search(r"warning letter|import alert|form[ -]?483|official action indicated|\bOAI\b|penalt|show cause|reject|suspens|recall|withdraw|revok|injunction|prosecution|fraud", t, re.I):
        if re.search(r"\bEIR\b|establishment inspection report|voluntary action indicated|no action indicated", t, re.I):
            return "Inspection report", "medium", 3
        if re.search(r"grant(?:ed)? (?:of )?(?:a )?patent|patent (?:has been )?granted", t, re.I):
            return "Patent", "medium", 3
        if re.search(r"(?:US ?FDA|drug|ANDA).{0,50}approv(?:al|ed)|approv(?:al|ed).{0,50}(?:US ?FDA|ANDA)", t, re.I):
            return "Drug approval", "high", 4
    for name, weight, pattern in RULES:
        if re.search(pattern, t, re.I):
            return name, IMPORTANCE[weight], weight
    return "Other", "low", 1


# ---------------------------------------------------------------------------
# Symbol mapping via ISIN
# ---------------------------------------------------------------------------

def _build_maps(force=False):
    """
    ISIN -> NSE symbol, and BSE scrip code -> ISIN.

    Both files are parsed line by line rather than with pandas. The BSE scrip
    list is ~5,000 rows and the NSE list ~2,000; loading either through a
    DataFrame is unnecessary memory pressure on a 512MB instance, and this
    service already crashed once from exactly that pattern.
    """
    today = dt.date.today().isoformat()
    if not force and _state["maps_built"] == today and _state["isin_to_symbol"]:
        return True

    isin_sym, scrip_isin = {}, {}

    try:
        r = None
        try:
            import nse_http                      # the handshake NSE accepts
            if nse_http.available():
                r = nse_http.get(NSE_LIST, referer="https://www.nseindia.com/")
        except Exception:
            r = None
        if r is None or "SYMBOL" not in (r.text or "")[:200]:
            r = _session.get(NSE_LIST, headers={"User-Agent": HEAD["User-Agent"],
                                                "Referer": "https://www.nseindia.com/"},
                             timeout=25)
        if r.status_code == 200 and "SYMBOL" in r.text[:200]:
            rows_csv = list(csv.reader(io.StringIO(r.text)))
            hdr = [c.strip().upper() for c in rows_csv[0]] if rows_csv else []
            try:
                i_sym = hdr.index("SYMBOL")
                i_isin = next(i for i, c in enumerate(hdr) if "ISIN" in c)
                i_ser = hdr.index("SERIES") if "SERIES" in hdr else None
            except (ValueError, StopIteration):
                i_sym = i_isin = None
            if i_sym is not None and i_isin is not None:
                for parts in rows_csv[1:]:
                    parts = [p.strip() for p in parts]
                    if len(parts) <= max(i_sym, i_isin):
                        continue
                    if i_ser is not None and len(parts) > i_ser and parts[i_ser] != "EQ":
                        continue
                    isin, sym = parts[i_isin].upper(), parts[i_sym].upper()
                    if isin and sym:
                        isin_sym[isin] = sym
    except Exception as e:
        _state["error"] = f"NSE list: {_scrub(e)[:120]}"

    try:
        _warm_session()
        r = _session.get(BSE_SCRIPS, headers=HEAD, timeout=25)
        if r.status_code == 200:
            for row in (r.json() or []):
                if not isinstance(row, dict):
                    continue
                isin = str(row.get("ISIN_NUMBER") or row.get("ISIN") or "").strip().upper()
                code = str(row.get("SCRIP_CD") or row.get("Scrip_Code") or "").strip()
                if isin and code:
                    scrip_isin[code] = isin
                name = (row.get("Scrip_Name") or row.get("Issuer_Name") or "").strip()
                if code and name:
                    _scrip_names[code] = name
    except Exception as e:
        _state["error"] = f"BSE scrip list: {_scrub(e)[:120]}"

    if isin_sym or scrip_isin:
        with _lock:
            if isin_sym:
                _state["isin_to_symbol"] = isin_sym
            if scrip_isin:
                _state["scrip_to_isin"] = scrip_isin
            _state["maps_built"] = today
        return True
    return False


def symbol_for(scrip_code) -> str:
    isin = _state["scrip_to_isin"].get(str(scrip_code))
    if not isin:
        return ""
    return _state["isin_to_symbol"].get(isin, "")


# ---------------------------------------------------------------------------
# Fetching
# ---------------------------------------------------------------------------

def _parse_dt(s):
    for fmt in ("%Y-%m-%dT%H:%M:%S.%f", "%Y-%m-%dT%H:%M:%S", "%d %b %Y %H:%M:%S",
                "%Y-%m-%d %H:%M:%S", "%d-%b-%Y %H:%M:%S"):   # last one is NSE's an_dt
        try:
            return dt.datetime.strptime(str(s)[:26], fmt).replace(tzinfo=IST)
        except Exception:
            continue
    return None


# scrip code -> clean company name, harvested from the scrip master we already
# fetch for the ISIN join. BSE's announcement rows do not reliably carry a
# company field; the name is buried in the subject line instead.
_scrip_names = {}


def _clean_headline(text, company=""):
    """
    NEWSSUB arrives as
        "Kilburn Engineering Ltd - 522101 - Announcement under Regulation 30..."
    The company and code are shown separately in the UI, so repeating them in
    the headline just wastes the line. Strip a leading "name - code - " prefix
    when one is present, and leave anything else untouched.
    """
    t = re.sub(r"<[^>]+>", " ", text or "")
    t = re.sub(r"\s+", " ", t).strip()
    m = re.match(r"^(.{2,90}?)\s*-\s*(\d{6})\s*-\s*(.+)$", t)
    if m:
        return m.group(3).strip(), m.group(1).strip()
    return t, company


def _norm(row):
    """One BSE announcement row -> our shape. Returns None when unusable."""
    if not isinstance(row, dict):
        return None
    code = row.get("SCRIP_CD") or row.get("SCRIPCD")
    raw = (row.get("NEWSSUB") or row.get("HEADLINE") or "").strip()
    if not raw:
        return None
    company = (row.get("SLONGNAME") or row.get("SHORTNAME") or "").strip()
    head, from_subject = _clean_headline(raw, company)
    company = company or _scrip_names.get(str(code or "")) or from_subject

    when = _parse_dt(row.get("NEWS_DT") or row.get("DT_TM") or row.get("News_submission_dt"))
    cat, imp, weight = classify(head + " " + str(row.get("CATEGORYNAME") or ""))
    att = (row.get("ATTACHMENTNAME") or row.get("AttachmentName") or "").strip()
    sym = symbol_for(code)

    return {
        "symbol": sym,
        "scrip_code": str(code or ""),
        "company": company,
        "headline": head[:400],
        "exchange_category": (row.get("CATEGORYNAME") or "").strip(),
        "category": cat,
        "importance": imp,
        "weight": weight,
        "at": when.isoformat() if when else None,
        "epoch": when.timestamp() if when else 0,
        "pdf": (BSE_PDF + att) if att else None,
    }


# ---------------------------------------------------------------------------
# Fetching
#
# BSE's announcements endpoint accepts a SINGLE DAY only. Ask for a range and
# it returns HTTP 200 with the body "{}" — no error, no rows, indistinguishable
# from a quiet day. That one behaviour cost several rounds of debugging: the
# scrip master worked, the session worked, the parameters looked right, and the
# feed stayed empty. Proven by probe: strPrevDate=strToDate=20260814 returned
# 50 rows and 56KB; the same request spanning three days returned two bytes.
#
# So: loop day by day, page within each day, and stop early on a quiet one.
# ---------------------------------------------------------------------------

BSE_ANN_ALT = "https://api.bseindia.com/BseIndiaAPI/api/AnnGetData/w"
PAGE_SIZE = 50                     # BSE's own page size
MAX_PAGES_PER_DAY = int(os.environ.get("ANN_MAX_PAGES", "4") or 4)


def _rows_from(payload):
    """BSE has used Table, table and Table1 — and returns a bare JSON string
    ("No Record Found!") from the older endpoint."""
    if isinstance(payload, str):
        return []
    if isinstance(payload, list):
        return payload
    if not isinstance(payload, dict):
        return []
    for k in ("Table", "table", "Table1", "Data", "data"):
        v = payload.get(k)
        if isinstance(v, list) and v:
            return v
    return []


def _fetch_day(day, page):
    """One day, one page. Returns (rows, note)."""
    d = day.strftime("%Y%m%d")
    params = {"pageno": page, "strCat": "-1",
              "strPrevDate": d, "strToDate": d,      # same day, both ends
              "strScrip": "", "strSearch": "P", "strType": "C",
              "subcategory": "-1"}
    try:
        _warm_session()
        r = _session.get(BSE_ANN, headers=HEAD, params=params, timeout=25)
        if r.status_code != 200:
            return [], f"{d} p{page}: HTTP {r.status_code}"
        try:
            payload = r.json()
        except Exception:
            return [], f"{d} p{page}: non-JSON ({len(r.content)}B)"
        rows = _rows_from(payload)
        return rows, f"{d} p{page}: {len(rows)} rows"
    except Exception as e:
        return [], f"{d} p{page}: {type(e).__name__} {_scrub(e)[:60]}"


MAX_POLL_DAYS = 120


def poll(days: int = None) -> dict:
    """
    Pull recent announcements, one day at a time. Safe to call on a timer;
    results are merged and de-duplicated, so overlapping windows cost nothing.
    """
    _build_maps()
    # Never an unbounded walk, whoever asks. The ceiling is the longest window
    # a caller here has a reason for (the order backfill reads 120 days); the
    # public route keeps its own, much smaller one.
    days = max(1, min(int(days or LOOKBACK_DAYS), MAX_POLL_DAYS))
    today = dt.datetime.now(IST).date()
    got, notes, fetched_days = [], [], 0

    for back in range(days):
        day = today - dt.timedelta(days=back)
        if day.weekday() >= 5 and back > 0:
            continue                       # exchanges are shut at weekends
        day_rows = 0
        for page in range(1, MAX_PAGES_PER_DAY + 1):
            rows, note = _fetch_day(day, page)
            if page == 1:
                notes.append(note)
            if not rows:
                break
            day_rows += len(rows)
            for row in rows:
                item = _norm(row)
                if item:
                    got.append(item)
            if len(rows) < PAGE_SIZE:
                break                      # last page for this day
            time.sleep(0.4)
        if day_rows:
            fetched_days += 1
        time.sleep(0.3)

    if got:
        _state["error"] = None
        _state["variant"] = "BSE single-day"
        _merge(got, lambda i: (i["scrip_code"], i["headline"], i["at"]))
    else:
        nse_rows, nse_note = _nse_rows(days)
        notes.append(nse_note)
        if nse_rows:
            got = nse_rows
            _state["variant"] = "NSE fallback"
            _state["error"] = None
            _merge(got, lambda i: (i["symbol"], i["headline"], i["at"]))

    if PROXY_PROBLEM:
        notes.insert(0, PROXY_PROBLEM)
    _state["attempts"] = notes
    if not _state["items"]:
        _state["error"] = "No source returned rows. Attempts: " + " | ".join(notes[:8])

    _state["last_poll"] = dt.datetime.now(IST).isoformat()
    _state["polls"] += 1
    return {"days_with_rows": fetched_days, "new": len(got),
            "stored": len(_state["items"]), "variant": _state.get("variant"),
            "attempts": notes, "error": _state["error"]}


def _merge(got, key):
    """
    Fold freshly fetched items into storage. De-duplicates against storage AND
    within the batch — pages overlap when a filing lands mid-poll.
    """
    with _lock:
        seen = {key(i) for i in _state["items"]}
        fresh = []
        for i in got:
            k = key(i)
            if k not in seen:
                seen.add(k)
                fresh.append(i)
        merged = fresh + _state["items"]
        merged.sort(key=lambda i: i["epoch"], reverse=True)
        _state["items"] = merged[:MAX_STORED]

        idx = {}
        for i in _state["items"]:
            if i["symbol"]:
                idx.setdefault(i["symbol"], []).append(i)
        _state["by_symbol"] = idx
        _state["fetched"] = len(_state["items"])

        seen_o = {key(i) for i in _state["orders"]}
        new_o = []
        for i in got:
            if i.get("category") != "Order win":
                continue
            k = key(i)
            if k not in seen_o:
                seen_o.add(k)
                new_o.append(i)
        orders = new_o + _state["orders"]
        orders.sort(key=lambda i: i["epoch"], reverse=True)
        _state["orders"] = orders[:MAX_ORDERS]


def orders(days: int = 7):
    """Order wins filed in the last `days` days, newest first."""
    cutoff = time.time() - days * 86400
    return [i for i in _state["orders"] if i["epoch"] and i["epoch"] >= cutoff]


MAX_ORDERS = int(os.environ.get("ANN_MAX_ORDERS", "600") or 600)

NSE_ANN = "https://www.nseindia.com/api/corporate-announcements?index=equities"

# NSE files every Reg 30 disclosure under a fixed subject. For orders the
# subject is the whole signal: the free text is often just "has informed the
# Exchange about Bagging/Receiving of orders/contracts", which the keyword
# rules would read as nothing. "Awarding" is NSE's label for the same event
# seen from the side of the company that was awarded the work.
NSE_ORDER_SUBJECTS = re.compile(
    r"^(bagging/receiving of orders/contracts|awarding of order\(s\)/contract\(s\))",
    re.I)
_nse_warm = {"at": 0.0}


def _nse_rows(days: int = None):
    """
    Fallback source, and the one production runs on whenever BSE refuses the
    data-centre IP (from Render it refuses every request with 403).

    NSE keys announcements by symbol directly, so no ISIN join is needed here.
    """
    # Without a date range NSE returns only its latest few dozen filings,
    # which on a busy evening is thirty minutes of AGM voting results.
    today = dt.datetime.now(IST).date()
    start = today - dt.timedelta(days=max(1, days or LOOKBACK_DAYS) - 1)
    params = {"index": "equities", "from_date": start.strftime("%d-%m-%Y"),
              "to_date": today.strftime("%d-%m-%Y")}

    # First the browser-shaped handshake (nse_http, curl_cffi). NSE refuses a
    # plain `requests` call from a data-centre IP on its TLS fingerprint alone,
    # whatever the headers: from Render this route answered while the one
    # below answered 403. The stock page's own filings section has always used
    # it; this feed was the one NSE reader still going the plain way.
    first = ""
    try:
        import nse_http
    except Exception:
        nse_http = None
    if nse_http is not None and nse_http.available():
        try:
            r = nse_http.get(NSE_ANN.split("?")[0], params=params, referer=NSE_ANN_PAGE,
                             timeout=NSE_FEED_TIMEOUT)
            if r is not None:
                data = r.json()
                rows = data if isinstance(data, list) else _rows_from(data)
                if rows:
                    out = [i for i in (_nse_item(row) for row in rows) if i]
                    return out, f"NSE: {len(out)} rows"
                first = "NSE: 200 but no rows"
            else:
                first = "NSE: refused"
        except Exception as e:
            first = f"NSE: {type(e).__name__} {_scrub(e)[:60]}"

    # Then the plain session, which is the one EXCHANGE_PROXY routes.
    plain = _nse_rows_plain(start, today)
    if plain[0] or not first:
        return plain
    return [], first + " | plain " + plain[1]


NSE_FEED_TIMEOUT = int(os.environ.get("ANN_NSE_TIMEOUT", "45") or 45)


def _nse_rows_plain(start, today):
    try:
        # NSE's cookies expire without notice and the API answers 403 until
        # the session is re-warmed, so one re-warm and one retry.
        for attempt in range(2):
            if attempt or time.time() - _nse_warm["at"] > 900:
                _session.get("https://www.nseindia.com/companies-listing/corporate-filings-announcements",
                             headers={"User-Agent": HEAD["User-Agent"],
                                      "Accept": "text/html,application/xhtml+xml",
                                      "Referer": "https://www.nseindia.com/"}, timeout=20)
                _nse_warm["at"] = time.time()
            r = _session.get(NSE_ANN, params={"from_date": start.strftime("%d-%m-%Y"),
                                              "to_date": today.strftime("%d-%m-%Y")},
                             headers={"User-Agent": HEAD["User-Agent"],
                                      "Accept": "application/json",
                                      "Referer": "https://www.nseindia.com/companies-listing/"
                                                 "corporate-filings-announcements"},
                             timeout=45)
            if r.status_code == 200:
                break
        if r.status_code != 200:
            return [], f"NSE: HTTP {r.status_code}"
        data = r.json()
        rows = data if isinstance(data, list) else _rows_from(data)
        if not rows:
            return [], "NSE: 200 but no rows"
        out = [i for i in (_nse_item(row) for row in rows) if i]
        return out, f"NSE: {len(out)} rows"
    except Exception as e:
        return [], f"NSE: {type(e).__name__} {_scrub(e)[:80]}"


def _nse_item(row):
    """One NSE announcement row -> our shape, or None when it says nothing."""
    if not isinstance(row, dict):
        return None
    subject = re.sub(r"\s+", " ", (row.get("desc") or "")).strip()
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ",
                                      row.get("attchmntText") or "")).strip()
    sym = (row.get("symbol") or "").strip().upper()
    # The subject is a category ("General Updates"); the text is what
    # the company actually said. Show the text when there is one.
    head = text or subject
    if not head or not sym:
        return None
    when = (_parse_dt(row.get("an_dt")) or _parse_dt(row.get("sort_date"))
            or _parse_dt(row.get("exchdisstime")))
    if NSE_ORDER_SUBJECTS.match(subject):
        cat, imp, weight = "Order win", IMPORTANCE[5], 5
    else:
        cat, imp, weight = classify(subject + " " + text)
    return {
        "symbol": sym, "scrip_code": "",
        "company": (row.get("sm_name") or sym).strip(),
        "headline": head[:400],
        "exchange_category": subject[:80],
        "category": cat, "importance": imp, "weight": weight,
        "at": when.isoformat() if when else None,
        "epoch": when.timestamp() if when else 0,
        "pdf": row.get("attchmntFile") or None,
    }


# ---------------------------------------------------------------------------
# One company's filings
#
# The feed above is the whole market for the last few days, which is what a
# filings tab wants and not what a company's own page wants: most companies
# file nothing in any given week, so their page showed an empty list while the
# exchange held a year of their disclosures. NSE answers for one symbol over a
# date range in a single call, so the stock page asks for exactly that.
# ---------------------------------------------------------------------------

NSE_ANN_PAGE = "https://www.nseindia.com/companies-listing/corporate-filings-announcements"
COMPANY_DAYS = int(os.environ.get("ANN_COMPANY_DAYS", "365") or 365)
COMPANY_TTL = int(os.environ.get("ANN_COMPANY_TTL", "900") or 900)
COMPANY_MEMO_MAX = 200
COMPANY_TIMEOUT = int(os.environ.get("ANN_COMPANY_TIMEOUT", "12") or 12)
# After NSE refuses one company's read, nobody's is attempted for this long.
# Each refusal costs a request thread a retry cycle, the instance has eight of
# them, and when the exchange is refusing it refuses every symbol alike.
COMPANY_PAUSE = int(os.environ.get("ANN_COMPANY_PAUSE", "120") or 120)
_company_memo = {}                 # SYMBOL -> (fetched_at, rows or None)
_company_lock = threading.Lock()
_company_trip = {"until": 0.0}


def _nse_company_rows(symbol, days):
    """NSE's announcements for one symbol, or None when it would not answer."""
    try:
        import nse_http
    except Exception:
        return None
    today = dt.datetime.now(IST).date()
    start = today - dt.timedelta(days=max(1, days))
    asks = [{"index": "equities", "symbol": symbol,
             "from_date": start.strftime("%d-%m-%Y"), "to_date": today.strftime("%d-%m-%Y")},
            # Asked again without the dates only when the first answer is
            # empty: NSE has dropped the range on this endpoint before, and a
            # company with a year of filings does not have none.
            {"index": "equities", "symbol": symbol}]
    if time.time() < _company_trip["until"]:
        return None
    for params in asks:
        try:
            r = nse_http.get("https://www.nseindia.com/api/corporate-announcements",
                             params=params, referer=NSE_ANN_PAGE, timeout=COMPANY_TIMEOUT)
            data = r.json() if r is not None else None
        except Exception:
            data = None
        if data is None:
            # Refused, not empty: do not ask a second way, and give the
            # exchange a rest before anybody asks again.
            _company_trip["until"] = time.time() + COMPANY_PAUSE
            return None
        rows = data if isinstance(data, list) else _rows_from(data)
        out = [i for i in (_nse_item(row) for row in rows or []) if i and i["symbol"] == symbol]
        if out:
            return out
    return []


def for_company(symbol: str, days: int = None, limit: int = 60, fetch=None,
                ask: bool = True) -> dict:
    """
    One company's filings over the last year, newest first, with a count per
    category so the page can offer them as filters.

    Read from NSE for that symbol and joined with whatever the market feed
    already holds for it, so a filing made ten minutes ago is here even while
    the per-company read is still inside its quarter-hour memo. `available`
    is False only when neither source had anything to say; a company that
    filed nothing reads as an empty list, which is a different fact.

    `ask=False` reads only what is already held. The caller passes it for a
    symbol it does not recognise: the address bar can name any string, and
    the exchange is not asked about one the server has never heard of.
    """
    sym = re.sub(r"\.(NS|BO)$", "", (symbol or "").strip().upper())
    days = days or COMPANY_DAYS
    now = time.time()
    with _company_lock:
        hit = _company_memo.get(sym)
    if not ask:
        read = hit[1] if hit else None
    elif hit and now - hit[0] < COMPANY_TTL:
        read = hit[1]
    else:
        read = (fetch or _nse_company_rows)(sym, days)
        # A refusal is remembered for a minute, not a quarter of an hour.
        stamp = now if read is not None else now - COMPANY_TTL + 60
        with _company_lock:
            _company_memo[sym] = (stamp, read)
            if len(_company_memo) > COMPANY_MEMO_MAX:
                for k in sorted(_company_memo, key=lambda k: _company_memo[k][0])[:20]:
                    _company_memo.pop(k, None)

    held = list(_state["by_symbol"].get(sym, []))
    seen, rows = set(), []
    for i in sorted((read or []) + held, key=lambda i: i.get("epoch") or 0, reverse=True):
        key = ((i.get("at") or "")[:16], re.sub(r"[^a-z0-9]+", "", (i.get("headline") or "").lower())[:60])
        if key in seen:
            continue
        seen.add(key)
        rows.append(i)
    cutoff = now - days * 86400
    rows = [i for i in rows if not i.get("epoch") or i["epoch"] >= cutoff]

    counts = {}
    for i in rows:
        counts[i["category"]] = counts.get(i["category"], 0) + 1
    out = {
        "symbol": sym,
        "available": read is not None or bool(held),
        "rows": rows[:max(1, min(limit, 200))],
        "count": len(rows),
        "days": days,
        "categories": [{"name": k, "count": v}
                       for k, v in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))],
        "source": "NSE corporate announcements" if read is not None
                  else "BSE corporate announcements (recent days only)",
        "note": ("Categories are keyword rules applied to the exchange's own "
                 "headline. Open the document for what the company said."),
    }
    if not out["available"]:
        out["message"] = "The exchange could not be read just now."
    return out


_polling = {"on": False}


def _poll_worker(days):
    try:
        poll(days=days)
    finally:
        _polling["on"] = False


def poll_if_stale(seconds: int = None, background: bool = True):
    """
    Kick off a refresh if the data is stale.

    Runs on a thread by default. A full pass builds the ISIN maps (a 1.7MB
    scrip master), then walks several days a page at a time with polite pauses
    between requests — comfortably half a minute on a cold start. Doing that
    inside the /announcements handler meant the browser sat on skeleton rows
    until the whole thing finished, which is exactly how it looked: permanently
    loading. The endpoint now answers instantly from memory and the refresh
    catches up behind it.
    """
    seconds = seconds or POLL_SECONDS
    last = _state["last_poll"]
    if last:
        try:
            age = (dt.datetime.now(IST) - dt.datetime.fromisoformat(last)).total_seconds()
            if age < seconds:
                return None
        except Exception:
            pass
    if not background:
        return poll()
    if _polling["on"]:
        return {"started": False, "reason": "a refresh is already running"}
    _polling["on"] = True
    threading.Thread(target=_poll_worker, args=(LOOKBACK_DAYS,),
                     daemon=True, name="altaha-filings").start()
    return {"started": True}


# ---------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------

def _unavailable() -> bool:
    """True when a poll has run and every source failed, so there is nothing
    stored at all. The page must then say the feed is down, not that the week
    was quiet: an empty list from a refused request looks identical to an
    empty list from a quiet day."""
    return bool(_state["last_poll"] and not _state["items"] and _state["error"])


def feed(limit: int = 60, min_importance: str = "low", symbol: str = "",
         category: str = "") -> dict:
    order = ["routine", "low", "medium", "high", "critical"]
    floor = order.index(min_importance) if min_importance in order else 1

    rows = _state["by_symbol"].get(symbol.upper(), []) if symbol else _state["items"]
    out = [i for i in rows if order.index(i["importance"]) >= floor]
    if category:
        out = [i for i in out if i["category"].lower() == category.lower()]

    return {
        "rows": out[:max(1, min(limit, 200))],
        "count": len(out),
        "stored": len(_state["items"]),
        "mapped_to_nse": sum(1 for i in _state["items"] if i["symbol"]),
        "last_poll": _state["last_poll"],
        "refreshing": _polling["on"],
        "first_load": _state["last_poll"] is None,
        "error": _state["error"],
        "unavailable": _unavailable(),
        "via_proxy": bool(PROXIES),
        "source": "BSE corporate announcements (primary exchange filing feed)",
        "note": ("Categories and importance are keyword rules applied to the exchange's own "
                 "headline. They are transparent, and wrong sometimes. Nothing here is a summary of "
                 "the filing; open the PDF for what the company actually said."),
    }


def recent_for(symbol: str, minutes: int = 120):
    """Filings for one symbol inside a time window. Used to tag live alerts."""
    rows = _state["by_symbol"].get((symbol or "").upper(), [])
    if not rows:
        return []
    cutoff = time.time() - minutes * 60
    return [i for i in rows if i["epoch"] and i["epoch"] >= cutoff]


def tag(symbol: str, minutes: int = 120):
    """One-line tag for a symbol, or None. The join that makes this worth having."""
    hits = recent_for(symbol, minutes)
    if not hits:
        return None
    top = max(hits, key=lambda i: i["weight"])
    mins = int((time.time() - top["epoch"]) / 60) if top["epoch"] else None
    return {
        "category": top["category"],
        "importance": top["importance"],
        "headline": top["headline"],
        "minutes_ago": mins,
        "pdf": top["pdf"],
        "count": len(hits),
        "line": (f"{top['category']} filed {mins} min ago"
                 if mins is not None and mins < 120
                 else f"{top['category']} filed recently"),
    }


def probe(days: int = 2) -> dict:
    """
    Fire a spread of candidate requests and report exactly what came back —
    status, byte count, content type and the first slice of raw text.

    Written after three rounds of guessing at parameters from the outside. A
    classifier that says "no rows" cannot distinguish a WAF challenge page from
    an empty result set; the raw bytes can. This is a diagnostic endpoint, not
    part of the polling path.
    """
    days = max(1, min(int(days or 2), 7))      # a diagnostic: a week at most
    to_d = dt.datetime.now(IST).date()
    from_d = to_d - dt.timedelta(days=days)
    f, t = from_d.strftime("%Y%m%d"), to_d.strftime("%Y%m%d")
    base = {"pageno": 1, "strCat": "-1", "strPrevDate": f, "strToDate": t,
            "strScrip": "", "strSearch": "P", "strType": "C", "subcategory": "-1"}

    attempts = [
        ("warmed session, subcat=-1", BSE_ANN, dict(base), True, HEAD),
        ("cold, no session", BSE_ANN, dict(base), False, HEAD),
        ("warmed, no Origin header", BSE_ANN, dict(base), True,
         {k: v for k, v in HEAD.items() if k != "Origin"}),
        ("warmed, single day", BSE_ANN, dict(base, strPrevDate=t), True, HEAD),
        ("warmed, subcategory omitted", BSE_ANN,
         {k: v for k, v in base.items() if k != "subcategory"}, True, HEAD),
        ("AnnGetData warmed", BSE_ANN_ALT, dict(base), True, HEAD),
        ("scrip master (known good)", BSE_SCRIPS, None, True, HEAD),
    ]

    out = []
    for name, url, params, warm, hdrs in attempts:
        row = {"attempt": name}
        try:
            if warm:
                _warm_session()
                r = _session.get(url, headers=hdrs, params=params, timeout=25)
            else:
                r = requests.get(url, headers=hdrs, params=params, timeout=25,
                                 proxies=PROXIES or None)
            body = r.text or ""
            row.update({
                "status": r.status_code,
                "content_type": r.headers.get("Content-Type", "")[:60],
                "bytes": len(r.content or b""),
                "final_url": r.url[:220],
                "raw_head": body[:280].replace("\n", " ")[:280],
            })
            try:
                row["rows_found"] = len(_rows_from(r.json()))
            except Exception:
                row["rows_found"] = "not JSON"
        except Exception as e:
            row["error"] = f"{type(e).__name__}: {_scrub(e)[:120]}"
        out.append(row)

    return {"probed_at": dt.datetime.now(IST).isoformat(),
            "date_range": f"{f} to {t}",
            "session_cookies": sorted(_session.cookies.get_dict().keys())[:12],
            "via_proxy": _proxy_label() or None,
            "attempts": out,
            "read_this": ("Look at raw_head. JSON starting with a bracket means the endpoint "
                          "works and the parameters are wrong. HTML, or a body mentioning a "
                          "challenge or access denial, means a WAF is refusing the request "
                          "and the fix is session or header related, not parameters.")}


def diagnose() -> dict:
    return {
        "isin_to_symbol_entries": len(_state["isin_to_symbol"]),
        "bse_scrip_entries": len(_state["scrip_to_isin"]),
        "maps_built_on": _state["maps_built"],
        "announcements_stored": len(_state["items"]),
        "mapped_to_nse_symbol": sum(1 for i in _state["items"] if i["symbol"]),
        "symbols_with_filings": len(_state["by_symbol"]),
        "polls_run": _state["polls"],
        "working_variant": _state.get("variant"),
        "last_attempts": _state.get("attempts"),
        "last_poll": _state["last_poll"],
        "error": _state["error"],
        "company_names_loaded": len(_scrip_names),
        "via_proxy": _proxy_label() or None,
        "proxy_problem": PROXY_PROBLEM or None,
        "unavailable": _unavailable(),
        "hint": ("If isin_to_symbol_entries is 0 the NSE list is unreachable from this "
                 "server; if bse_scrip_entries is 0 BSE is blocking the request. Filings "
                 "still show with company names but cannot be joined to your watchlist. "
                 "HTTP 403 on every attempt means the exchanges are refusing this server's "
                 "IP address: set EXCHANGE_PROXY to an Indian proxy."),
    }
