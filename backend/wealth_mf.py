"""
wealth_mf.py — Live Indian Mutual Fund NAVs from AMFI India, with zero extra dependencies.

Every mutual fund in a client's Wealth Desk ledger carries the canonical symbol
`MF:<scheme_code>` (for example `MF:122639` for Parag Parikh Flexi Cap Direct Growth).
This module:
  1. Fetches and parses AMFI India's official daily NAVAll.txt feed in the background
     and caches it atomically to disk (12-hour TTL, never blocking a page request).
  2. Resolves `MF:<code>` symbols into quote dicts matching watchlist_quotes' shape
     (ltp, prev_close, change_pct, name, amc, sector, nav_date, source).
  3. Searches across 14,000+ Indian mutual fund schemes by name, AMC, scheme code,
     or ISIN, ranking Direct Growth plans first.
  4. Maps Mutual Fund ISINs (`INF...`) to `MF:<code>` for CDSL/NSDL/MFCentral CAS
     PDF imports and broker holdings statements.

Nothing is written to any client's ledger here; it is purely read-only market data.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import threading
import time

AMFI_URL = "https://www.amfiindia.com/spages/NAVAll.txt"
CACHE_TTL = int(os.environ.get("AMFI_NAV_TTL_SECONDS", str(12 * 3600)) or (12 * 3600))
RETRY_COOLDOWN = 600
TIMEOUT = 25

_HERE = os.path.dirname(os.path.abspath(__file__))
_DATA_DIR = os.environ.get("DATA_DIR", "").strip() or _HERE
CACHE_FILE = os.path.join(_DATA_DIR, "amfi_nav.json")

_ISIN_RE = re.compile(r"^INF[A-Z0-9]{8}\d$")
_CODE_RE = re.compile(r"^\d{5,7}$")

# Built-in fallback seed for popular Indian Direct Growth mutual funds so the
# demo desk, offline environments, and cold starts always resolve cleanly before
# AMFI's first download completes. Every code here was checked against AMFI's
# feed by scheme name and by ISIN: five of them once pointed at other funds
# (a "Quant Small Cap" code that was Quant ELSS, and so on).
_SEED_SCHEMES = {
    "122639": {
        "code": "122639", "symbol": "MF:122639",
        "name": "Parag Parikh Flexi Cap Fund - Direct Plan - Growth",
        "amc": "PPFAS Mutual Fund", "category": "Flexi Cap MF",
        "isin": "INF879O01027", "isin_reinv": "", "nav": 84.50, "prev_nav": 84.12,
        "nav_date": "02-Dec-2026",
    },
    "118989": {
        "code": "118989", "symbol": "MF:118989",
        "name": "HDFC Mid-Cap Opportunities Fund - Direct Plan - Growth",
        "amc": "HDFC Mutual Fund", "category": "Mid Cap MF",
        "isin": "INF179K01XQ0", "isin_reinv": "", "nav": 196.40, "prev_nav": 195.25,
        "nav_date": "02-Dec-2026",
    },
    "120716": {
        "code": "120716", "symbol": "MF:120716",
        "name": "UTI Nifty 50 Index Fund - Direct Plan - Growth",
        "amc": "UTI Mutual Fund", "category": "Index / ETF MF",
        "isin": "INF789F01XA0", "isin_reinv": "", "nav": 172.85, "prev_nav": 172.10,
        "nav_date": "02-Dec-2026",
    },
    "120503": {
        "code": "120503", "symbol": "MF:120503",
        "name": "Axis ELSS Tax Saver Fund - Direct Plan - Growth",
        "amc": "Axis Mutual Fund", "category": "ELSS Tax Saver",
        "isin": "INF846K01EW2", "isin_reinv": "", "nav": 98.40, "prev_nav": 97.95,
        "nav_date": "02-Dec-2026",
    },
    "125497": {
        "code": "125497", "symbol": "MF:125497",
        "name": "SBI Small Cap Fund - Direct Plan - Growth",
        "amc": "SBI Mutual Fund", "category": "Small Cap MF",
        "isin": "INF200K01T51", "isin_reinv": "", "nav": 188.60, "prev_nav": 187.40,
        "nav_date": "02-Dec-2026",
    },
    "118778": {
        "code": "118778", "symbol": "MF:118778",
        "name": "Nippon India Small Cap Fund - Direct Plan - Growth",
        "amc": "Nippon India Mutual Fund", "category": "Small Cap MF",
        "isin": "INF204K01K15", "isin_reinv": "", "nav": 176.20, "prev_nav": 175.30,
        "nav_date": "02-Dec-2026",
    },
    "120586": {
        "code": "120586", "symbol": "MF:120586",
        "name": "ICICI Prudential Bluechip Fund - Direct Plan - Growth",
        "amc": "ICICI Prudential Mutual Fund", "category": "Large Cap MF",
        "isin": "INF109K016L0", "isin_reinv": "", "nav": 112.90, "prev_nav": 112.35,
        "nav_date": "02-Dec-2026",
    },
    "118825": {
        "code": "118825", "symbol": "MF:118825",
        "name": "Mirae Asset Large Cap Fund - Direct Plan - Growth",
        "amc": "Mirae Asset Mutual Fund", "category": "Large Cap MF",
        "isin": "INF769K01AX2", "isin_reinv": "", "nav": 118.45, "prev_nav": 117.90,
        "nav_date": "02-Dec-2026",
    },
    "118968": {
        "code": "118968", "symbol": "MF:118968",
        "name": "HDFC Balanced Advantage Fund - Direct Plan - Growth",
        "amc": "HDFC Mutual Fund", "category": "Hybrid MF",
        "isin": "INF179K01WA6", "isin_reinv": "", "nav": 534.10, "prev_nav": 532.40,
        "nav_date": "02-Dec-2026",
    },
    "119568": {
        "code": "119568", "symbol": "MF:119568",
        "name": "Aditya Birla Sun Life Liquid Fund - Direct Plan - Growth",
        "amc": "Aditya Birla Sun Life Mutual Fund", "category": "Debt / Liquid MF",
        "isin": "INF209K01VA3", "isin_reinv": "", "nav": 412.65, "prev_nav": 412.57,
        "nav_date": "02-Dec-2026",
    },
    "120828": {
        "code": "120828", "symbol": "MF:120828",
        "name": "Quant Small Cap Fund - Direct Plan - Growth",
        "amc": "quant Mutual Fund", "category": "Small Cap MF",
        "isin": "INF966L01689", "isin_reinv": "", "nav": 268.30, "prev_nav": 266.85,
        "nav_date": "02-Dec-2026",
    },
    "125354": {
        "code": "125354", "symbol": "MF:125354",
        "name": "Axis Small Cap Fund - Direct Plan - Growth",
        "amc": "Axis Mutual Fund", "category": "Small Cap MF",
        "isin": "INF846K01K35", "isin_reinv": "", "nav": 109.75, "prev_nav": 109.10,
        "nav_date": "02-Dec-2026",
    },
    "122640": {
        "code": "122640", "symbol": "MF:122640",
        "name": "Parag Parikh Flexi Cap Fund - Regular Plan - Growth",
        "amc": "PPFAS Mutual Fund", "category": "Flexi Cap MF",
        "isin": "INF879O01019", "isin_reinv": "", "nav": 78.90, "prev_nav": 78.55,
        "nav_date": "02-Dec-2026",
    },
    "105758": {
        "code": "105758", "symbol": "MF:105758",
        "name": "HDFC Mid-Cap Opportunities Fund - Regular Plan - Growth",
        "amc": "HDFC Mutual Fund", "category": "Mid Cap MF",
        "isin": "INF179K01CR2", "isin_reinv": "", "nav": 179.80, "prev_nav": 178.90,
        "nav_date": "02-Dec-2026",
    },
}

_lock = threading.Lock()
_state = {
    "loaded": False,
    "schemes": {},
    "by_isin": {},
    "updated_at": 0.0,
    "refreshing": False,
    "last_error": None,
    "last_fail_at": 0.0,
    "source": "seed",
}


def is_mf_symbol(sym: str) -> bool:
    s = str(sym or "").strip().upper()
    return s.startswith("MF:") and len(s) > 3


def scheme_code(sym: str) -> str:
    s = str(sym or "").strip().upper()
    if s.startswith("MF:"):
        return s[3:].strip()
    return s


def classify_category(raw_cat: str, name: str = "") -> str:
    """Turn AMFI's verbose scheme heading into a crisp Indian MF category label."""
    blob = f"{raw_cat or ''} {name or ''}".lower()
    if "flexi cap" in blob or "flexicap" in blob:
        return "Flexi Cap MF"
    if "multi cap" in blob or "multicap" in blob:
        return "Multi Cap MF"
    if "elss" in blob or "tax saver" in blob or "tax saving" in blob:
        return "ELSS Tax Saver"
    if "small cap" in blob or "smallcap" in blob:
        return "Small Cap MF"
    # Before "mid cap": "Large & Mid Cap" contains those words too, and was
    # being filed under Mid Cap.
    if "large & mid" in blob or "large and mid" in blob:
        return "Large & Mid Cap MF"
    if "mid cap" in blob or "midcap" in blob or "mid-cap" in blob:
        return "Mid Cap MF"
    if "large cap" in blob or "largecap" in blob or "bluechip" in blob:
        return "Large Cap MF"
    if "index" in blob or "nifty" in blob or "sensex" in blob or "etf" in blob:
        return "Index / ETF MF"
    if "liquid" in blob or "overnight" in blob or "money market" in blob:
        return "Debt / Liquid MF"
    if "debt" in blob or "gilt" in blob or "corporate bond" in blob or "short duration" in blob or "banking & psu" in blob:
        return "Debt / Liquid MF"
    if "hybrid" in blob or "balanced" in blob or "arbitrage" in blob or "multi asset" in blob:
        return "Hybrid MF"
    if "gold" in blob or "silver" in blob:
        return "Commodity MF"
    if "sectoral" in blob or "thematic" in blob or "pharma" in blob or "banking" in blob or "infra" in blob or "tech" in blob:
        return "Thematic MF"
    if "equity" in blob or "focused" in blob or "value" in blob or "contra" in blob or "dividend yield" in blob:
        return "Equity MF"
    return "Mutual Fund"


def _columns(n: int, header: list = None) -> dict:
    """Where each field sits in a row of `n` fields.

    AMFI's NAVAll.txt had six columns (code; ISIN; ISIN; name; NAV; date) and
    now has eight, with Plan and Option between the name and the NAV. The
    header line says which, when there is one and the row is as long as it.
    Otherwise the two layouts share this much: the code and ISINs come first,
    the name is the fourth field, and the NAV and its date are the last two."""
    cols = {"name": 3, "plan": 4 if n >= 8 else None, "option": 5 if n >= 8 else None,
            "nav": n - 2, "date": n - 1}
    if header and len(header) == n:
        for key, title in (("name", "scheme name"), ("plan", "plan"), ("option", "option"),
                           ("nav", "net asset value"), ("date", "date")):
            if title in header:
                cols[key] = header.index(title)
            elif key in ("plan", "option"):
                cols[key] = None
    return cols


def _plan_word(text: str) -> str:
    low = str(text or "").lower()
    return "Direct" if "direct" in low else ("Regular" if "regular" in low else "")


def _option_word(text: str) -> str:
    low = str(text or "").lower()
    if "growth" in low:
        return "Growth"
    if "idcw" in low or "dividend" in low or "income distribution" in low or "payout" in low or "reinvest" in low:
        return "IDCW"
    return "Bonus" if "bonus" in low else ""


def _full_name(name: str, plan: str, option: str) -> str:
    """The scheme's name with its plan and option back on the end, as the
    six-column feed wrote it: "X Fund - Direct Plan - Growth". The search, the
    Direct-twin match and the Regular-plan check all tell one plan of a scheme
    from another by those words in the name."""
    out = name
    kind = _plan_word(plan)
    if kind and kind.lower() not in name.lower():
        out += f" - {kind} Plan"
    # Some AMCs repeat the plan in the option column ("Direct Growth").
    opt = re.sub(r"^(direct|regular)(\s+plan)?[\s\-]*", "", option, flags=re.I).strip() if kind else option
    if opt and opt.lower() not in name.lower():
        out += f" - {opt}"
    return out


def parse_nav_text(text: str, prev_schemes: dict = None) -> tuple[dict, dict]:
    """Parse AMFI NAVAll.txt content into (schemes_by_code, code_by_isin). Pure."""
    prev_schemes = prev_schemes or {}
    schemes = {}
    by_isin = {}
    cur_cat = ""
    cur_amc = ""
    header = None
    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if ";" not in line:
            low = line.lower()
            if "scheme" in low and ("(" in line or "ended" in low):
                cur_cat = line
            elif "mutual fund" in low or "amc" in low or "asset management" in low or "fund" in low:
                cur_amc = line
            continue
        parts = [p.strip() for p in line.split(";")]
        if parts[0].lower() == "scheme code":
            header = [p.lower() for p in parts]
            continue
        if len(parts) < 6:
            continue
        code = parts[0]
        if not _CODE_RE.match(code):
            continue
        cols = _columns(len(parts), header)
        isin1 = parts[1].upper() if _ISIN_RE.match(parts[1].upper()) else ""
        isin2 = parts[2].upper() if _ISIN_RE.match(parts[2].upper()) else ""
        scheme = parts[cols["name"]]
        plan_raw = parts[cols["plan"]] if cols["plan"] is not None else ""
        option_raw = parts[cols["option"]] if cols["option"] is not None else ""
        name = _full_name(scheme, plan_raw, option_raw)
        try:
            nav = float(parts[cols["nav"]].replace(",", ""))
        except (TypeError, ValueError):
            continue
        if nav <= 0:
            continue
        nav_date = parts[cols["date"]]
        old = prev_schemes.get(code)
        prev_nav = None
        if old:
            if old.get("nav_date") and old.get("nav_date") != nav_date and old.get("nav"):
                prev_nav = old["nav"]
            elif old.get("prev_nav"):
                prev_nav = old["prev_nav"]
        rec = {
            "code": code,
            "symbol": f"MF:{code}",
            "name": name,
            "scheme": scheme,
            # "" when AMFI names no plan for the row (ETFs, closed-end funds).
            "plan": _plan_word(plan_raw) or _plan_word(scheme),
            "option": _option_word(option_raw) or _option_word(scheme),
            "amc": cur_amc or "Mutual Fund",
            "category": classify_category(cur_cat, name),
            "amfi_category": cur_cat,
            "isin": isin1,
            "isin_reinv": isin2,
            "nav": round(nav, 4),
            "prev_nav": round(prev_nav, 4) if prev_nav else None,
            "nav_date": nav_date,
        }
        schemes[code] = rec
        if isin1:
            by_isin[isin1] = code
        if isin2:
            by_isin[isin2] = code
    return schemes, by_isin


def _index_isin(schemes: dict) -> dict:
    out = {}
    for code, s in schemes.items():
        if s.get("isin"):
            out[s["isin"]] = code
        if s.get("isin_reinv"):
            out[s["isin_reinv"]] = code
    return out


def _load_cache_locked() -> None:
    if _state["loaded"]:
        return
    # Always start with built-in seed so offline/cold-start never fails.
    schemes = {k: dict(v) for k, v in _SEED_SCHEMES.items()}
    updated = 0.0
    source = "seed"
    try:
        if os.path.exists(CACHE_FILE):
            with open(CACHE_FILE, encoding="utf-8") as f:
                doc = json.load(f)
            raw_schemes = doc.get("schemes") if isinstance(doc, dict) else None
            if isinstance(raw_schemes, dict) and raw_schemes:
                schemes.update(raw_schemes)
                updated = float(doc.get("updated_at") or 0.0)
                source = "amfi"
    except Exception as e:
        print(f"[wealth-mf] cache read skipped: {type(e).__name__}: {e}", flush=True)
    _state["schemes"] = schemes
    _state["by_isin"] = _index_isin(schemes)
    _state["updated_at"] = updated
    _state["source"] = source
    _state["loaded"] = True


def _save_cache(schemes: dict, updated_at: float) -> None:
    try:
        os.makedirs(os.path.dirname(CACHE_FILE) or ".", exist_ok=True)
        tmp = CACHE_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"updated_at": updated_at, "schemes": schemes}, f, ensure_ascii=False, separators=(",", ":"))
        os.replace(tmp, CACHE_FILE)
    except Exception as e:
        print(f"[wealth-mf] cache write skipped: {type(e).__name__}: {e}", flush=True)


def refresh_now() -> bool:
    """Download fresh AMFI NAVAll.txt and update in-memory + disk caches."""
    try:
        import requests
    except Exception:
        return False
    with _lock:
        _load_cache_locked()
        prev = dict(_state["schemes"])
    try:
        resp = requests.get(AMFI_URL, timeout=TIMEOUT, headers={"User-Agent": "AltahaWealthDesk/2.0"})
        resp.raise_for_status()
        parsed, by_isin = parse_nav_text(resp.text, prev_schemes=prev)
        if len(parsed) < 50:
            raise ValueError(f"AMFI response unexpectedly small ({len(parsed)} schemes)")
        # Preserve seed entries if somehow missing
        for k, v in _SEED_SCHEMES.items():
            if k not in parsed:
                parsed[k] = dict(v)
                if v.get("isin"):
                    by_isin.setdefault(v["isin"], k)
        now = time.time()
        with _lock:
            _state["schemes"] = parsed
            _state["by_isin"] = by_isin
            _state["updated_at"] = now
            _state["last_error"] = None
            _state["source"] = "amfi"
            _state["loaded"] = True
        _save_cache(parsed, now)
        return True
    except Exception as e:
        with _lock:
            _state["last_error"] = f"{type(e).__name__}: {e}"
            _state["last_fail_at"] = time.time()
        return False


def _refresh_bg() -> None:
    try:
        refresh_now()
    finally:
        with _lock:
            _state["refreshing"] = False


def ensure_loaded(allow_bg: bool = True) -> None:
    """Load disk/seed cache immediately and trigger a non-blocking refresh if stale."""
    now = time.time()
    start_bg = False
    with _lock:
        _load_cache_locked()
        age = now - (_state["updated_at"] or 0.0)
        if (allow_bg and not _state["refreshing"]
                and (age > CACHE_TTL or _state["source"] == "seed")
                and (now - _state["last_fail_at"]) > RETRY_COOLDOWN
                and os.environ.get("AMFI_NAV_OFFLINE", "").lower() not in ("1", "true", "yes")):
            _state["refreshing"] = True
            start_bg = True
    if start_bg:
        threading.Thread(target=_refresh_bg, daemon=True, name="altaha-amfi-nav").start()


def get_scheme(sym_or_code: str) -> dict | None:
    ensure_loaded()
    code = scheme_code(sym_or_code)
    with _lock:
        s = _state["schemes"].get(code)
        return dict(s) if s else None


def nav_quotes(symbols: list[str]) -> tuple[dict, list[str]]:
    """Resolve `MF:<code>` symbols to quote dicts matching watchlist_quotes."""
    ensure_loaded()
    rows = {}
    missing = []
    with _lock:
        schemes = _state["schemes"]
        for raw in symbols or []:
            sym = str(raw or "").strip().upper()
            if not is_mf_symbol(sym):
                continue
            code = scheme_code(sym)
            rec = schemes.get(code)
            if not rec or not rec.get("nav"):
                missing.append(sym)
                continue
            nav = float(rec["nav"])
            prev = float(rec["prev_nav"]) if rec.get("prev_nav") else None
            chg = round(100.0 * (nav / prev - 1.0), 2) if (prev and prev > 0) else None
            rows[sym] = {
                "symbol": sym,
                "ltp": nav,
                "prev_close": prev,
                "change_pct": chg,
                "name": rec["name"],
                "amc": rec.get("amc") or "Mutual Fund",
                "sector": rec.get("category") or "Mutual Fund",
                "nav_date": rec.get("nav_date"),
                "isin": rec.get("isin") or "",
                "source": "AMFI India (daily NAV)",
                "spark": [],
                "spark_dates": [],
            }
    return rows, missing


def isin_lookup(isins: list[str]) -> dict:
    """Resolve Mutual Fund ISINs (`INF...`) to `{isin: {symbol, code, name, amc, nav, nav_date, category}}`."""
    ensure_loaded()
    out = {}
    with _lock:
        schemes = _state["schemes"]
        by_isin = _state["by_isin"]
        for raw in isins or []:
            code_isin = str(raw or "").strip().upper()
            sc = by_isin.get(code_isin)
            if sc and sc in schemes:
                r = schemes[sc]
                out[code_isin] = {
                    "symbol": r["symbol"],
                    "code": r["code"],
                    "name": r["name"],
                    "amc": r["amc"],
                    "category": r["category"],
                    "nav": r["nav"],
                    "nav_date": r["nav_date"],
                }
    return out


def search(query: str, limit: int = 20, direct_only: bool = False) -> list[dict]:
    """Search AMFI mutual fund schemes by name, AMC, scheme code, or ISIN."""
    ensure_loaded()
    q = str(query or "").strip()
    limit = max(1, min(int(limit or 20), 50))
    with _lock:
        schemes = _state["schemes"]
        if not q:
            # Show popular Direct Growth schemes when search box is empty.
            popular = [schemes[c] for c in _SEED_SCHEMES if c in schemes]
            return [_search_row(r) for r in popular[:limit]]
        qu = q.upper()
        # Exact scheme code or ISIN match first.
        if qu in schemes:
            return [_search_row(schemes[qu])]
        if qu.startswith("MF:") and qu[3:] in schemes:
            return [_search_row(schemes[qu[3:]])]
        if qu in _state["by_isin"]:
            sc = _state["by_isin"][qu]
            if sc in schemes:
                return [_search_row(schemes[sc])]

        tokens = [t for t in re.split(r"[\s\-_/]+", q.lower()) if t]
        scored = []
        for r in schemes.values():
            nm_low = r["name"].lower()
            amc_low = (r.get("amc") or "").lower()
            cat_low = (r.get("category") or "").lower()
            if direct_only and "direct" not in nm_low:
                continue
            hay = f"{r['code']} {nm_low} {amc_low} {cat_low} {(r.get('isin') or '').lower()}"
            if not all(t in hay for t in tokens):
                continue
            # Rank: Direct Growth plans first, then prefix matches, then shorter names.
            score = 0
            if "direct" in nm_low:
                score += 40
            if "growth" in nm_low:
                score += 30
            if "idcw" in nm_low or "dividend" in nm_low or "payout" in nm_low:
                score -= 15
            if nm_low.startswith(tokens[0]):
                score += 20
            if amc_low.startswith(tokens[0]):
                score += 10
            if r["code"] in _SEED_SCHEMES:
                score += 12
            scored.append((-score, len(r["name"]), r["name"], r))
        scored.sort(key=lambda x: (x[0], x[1], x[2]))
        return [_search_row(x[3]) for x in scored[:limit]]


def _search_row(r: dict) -> dict:
    return {
        "symbol": r["symbol"],
        "code": r["code"],
        "name": r["name"],
        "amc": r.get("amc") or "Mutual Fund",
        "category": r.get("category") or "Mutual Fund",
        "isin": r.get("isin") or "",
        "nav": r["nav"],
        "nav_date": r.get("nav_date") or "",
        "plan": _plan_of(r) or "Unspecified",
        "option": "Growth" if "growth" in r["name"].lower() else ("IDCW" if ("idcw" in r["name"].lower() or "dividend" in r["name"].lower()) else "Other"),
    }


def _plan_of(rec: dict) -> str:
    """"Direct", "Regular", or "" when neither AMFI's Plan column nor the
    scheme's name says. A record from the six-column feed, or from the seed,
    has no `plan` of its own and is read from its name."""
    if rec.get("plan") in ("Direct", "Regular"):
        return rec["plan"]
    return _plan_word(rec.get("name"))


def plan_kind(sym_or_code: str = "", name: str = "") -> str:
    """A holding's plan: "Direct", "Regular", or "" for not known. Not known
    is its own answer: a fund whose name could not be read is neither a
    commission-paying Regular plan nor a clean Direct one."""
    rec = get_scheme(sym_or_code) if sym_or_code else None
    return (_plan_of(rec) if rec else "") or _plan_word(name)


# Hybrid categories that hold enough equity (with arbitrage) to be taxed like
# shares. Balanced Advantage / Dynamic Asset Allocation is left out on purpose:
# some of those funds are equity-taxed and some are not.
_EQUITY_HYBRIDS = ("arbitrage", "equity savings", "aggressive hybrid", "equity hybrid")
# Words in a fund's name that mean it is not a fund of Indian shares.
_NOT_EQUITY_WORDS = ("gold", "silver", "commodit", "gilt", "g-sec", "gsec", "sdl", "bond", "debt",
                     "liquid", "overnight", "money market", "treasury", "crisil", "target maturity",
                     "fund of fund", "fof", "feeder", "overseas", "global", "international", "world",
                     "nasdaq", "nyse", "fang", "s&p", "hang seng", "msci", "u.s.", " us ", "america",
                     "europe", "japan", "china", "taiwan", "asean", "emerging market")
_EQUITY_LABELS = ("Flexi Cap MF", "Multi Cap MF", "ELSS Tax Saver", "Small Cap MF", "Mid Cap MF",
                  "Large & Mid Cap MF", "Large Cap MF", "Thematic MF", "Equity MF", "Index / ETF MF")


def is_equity_taxed(sym_or_code: str = "", category: str = "", name: str = "") -> bool:
    """True only when a fund is plainly taxed like listed shares: 20% on a
    gain within twelve months, 12.5% after. Debt, liquid, gold, overseas and
    most hybrid funds are taxed by other rules, so the twelve-month clock and
    the STCG / LTCG labels must not be put on them. In doubt, the answer is
    False: saying nothing is better than naming the wrong tax."""
    rec = get_scheme(sym_or_code) if sym_or_code else None
    nm = f" {(rec or {}).get('name') or name or ''} ".lower()
    heading = str((rec or {}).get("amfi_category") or "").lower()
    label = str((rec or {}).get("category") or category or "")
    if any(w in nm for w in _NOT_EQUITY_WORDS) or "overseas" in heading:
        return False
    if heading:
        if "hybrid" in heading:
            return any(w in heading for w in _EQUITY_HYBRIDS)
        if "equity" in heading:
            return True
        if not ("index" in heading or "etf" in heading):
            return False
    if label == "Hybrid MF":
        return any(w in nm for w in _EQUITY_HYBRIDS)
    return label in _EQUITY_LABELS


def is_regular_plan(name: str) -> bool:
    """True when an AMFI scheme name is a Regular (commission-paying) plan."""
    low = str(name or "").lower()
    if "direct" in low:
        return False
    return "regular" in low or bool(low and ("growth" in low or "idcw" in low or "dividend" in low or "fund" in low))


def _base_scheme_key(name: str) -> str:
    """Strip plan/option words so a Regular scheme matches its Direct twin."""
    s = str(name or "").lower()
    for pat in (
        r"\bdirect\b", r"\bregular\b", r"\bplan\b", r"\bgrowth\b", r"\boption\b",
        r"\bidcw\b", r"\bdividend\b", r"\bpayout\b", r"\breinvestment\b",
        r"\bfund\b", r"[^a-z0-9]+",
    ):
        s = re.sub(pat, " ", s)
    return re.sub(r"\s+", " ", s).strip()


def find_direct_counterpart(sym_or_code: str, name_hint: str = "") -> dict | None:
    """Given a Regular mutual fund scheme, find its exact AMFI Direct Growth twin."""
    ensure_loaded()
    rec = get_scheme(sym_or_code)
    nm = (rec.get("name") if rec else "") or name_hint
    if not nm or "direct" in nm.lower():
        return None
    target_key = _base_scheme_key(nm)
    if not target_key:
        return None
    want_tokens = set(target_key.split())
    best = None
    with _lock:
        for cand in _state["schemes"].values():
            cnm = cand["name"].lower()
            if "direct" not in cnm:
                continue
            ckey = _base_scheme_key(cnm)
            if ckey == target_key:
                score = 100 + (20 if "growth" in cnm else 0)
            else:
                ctok = set(ckey.split())
                if not ctok:
                    continue
                overlap = len(want_tokens & ctok) / max(len(want_tokens | ctok), 1)
                if overlap < 0.72:
                    continue
                score = int(overlap * 90) + (15 if "growth" in cnm else 0)
            if best is None or score > best[0]:
                best = (score, cand)
    return _search_row(best[1]) if best else None


def status() -> dict:
    ensure_loaded()
    with _lock:
        upd = _state["updated_at"]
        return {
            "schemes": len(_state["schemes"]),
            "source": _state["source"],
            "updated_at": dt.datetime.fromtimestamp(upd, tz=dt.timezone.utc).isoformat() if upd else None,
            "stale": (time.time() - upd) > CACHE_TTL if upd else True,
            "refreshing": bool(_state["refreshing"]),
            "error": _state["last_error"],
        }


def reset_for_tests(cache_file: str = None, schemes: dict = None) -> None:
    """Isolated state for tests."""
    global CACHE_FILE
    with _lock:
        if cache_file:
            CACHE_FILE = cache_file
        _state.update(loaded=False, schemes={}, by_isin={}, updated_at=0.0,
                      refreshing=False, last_error=None, last_fail_at=0.0, source="seed")
        if schemes is not None:
            _state["schemes"] = {k: dict(v) for k, v in schemes.items()}
            _state["by_isin"] = _index_isin(_state["schemes"])
            _state["updated_at"] = time.time()
            _state["source"] = "test"
            _state["loaded"] = True
