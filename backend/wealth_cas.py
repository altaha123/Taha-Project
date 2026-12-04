"""
wealth_cas.py — 1-Click CDSL / NSDL / MFCentral Consolidated Account Statement (CAS) PDF parser.

Zero new dependencies: uses `pypdf` (already in requirements.txt) + Python stdlib.

PRIVACY & SECURITY GUARANTEES
  1. The uploaded PDF and its optional password (usually PAN / DOB) are processed
     strictly in memory (`io.BytesIO`). Neither the file nor the password is ever
     saved to disk, logged, or stored in SQLite.
  2. Strict size and page bounds (8 MB max, 150 pages max), and the PDF is
     opened in a separate short-lived process with a hard memory ceiling and
     a time limit, so a crafted file cannot exhaust the server (a 72 KB PDF
     whose page streams inflate to hundreds of MB once did).
  3. Only public security holdings (ISIN -> NSE equity symbol or AMFI `MF:<code>`,
     quantity/units, average cost if present, latest price/NAV, market value) and
     statement date/holder name are returned — matching the exact shape `statement_plan`
     and `statement_apply` expect, so every import is previewed before touching a ledger.
"""
from __future__ import annotations

import base64
import datetime as dt
import io
import json
import os
import re
import subprocess
import sys

MAX_PDF_BYTES = 8 * 1024 * 1024
MAX_PAGES = 150
MAX_HOLDINGS = 400
# Lines read under one mutual fund's ISIN to reach its closing balance: a
# statement with transactions lists them all first, years of SIPs included.
MF_BLOCK_LINES = 250
# Limits on the process that opens the PDF. A real 150-page CAS needs a small
# fraction of each; a decompression bomb hits the ceiling and is refused.
# The whole instance has 512 MB and the web process holds ~250-300 of it, so
# the child's ceiling leaves room for both (a 150-page, 8 MB statement peaks
# near 75 MB resident, the interpreter's own ~35 MB included).
READ_MAX_MB = int(os.environ.get("WEALTH_CAS_MAX_MB", "160") or 160)
READ_TIMEOUT = float(os.environ.get("WEALTH_CAS_TIMEOUT_SECONDS", "20") or 20)
MAX_TEXT_CHARS = 2_000_000
# ISIN occurrences looked at in one statement: each costs a search over its
# numbers, so a file of nothing but ISINs is cut off rather than worked through.
MAX_ISIN_HITS = 4000
_TOO_BIG = "This PDF is too large or too complex to read safely. Upload the monthly holdings summary CAS PDF."

_ISIN_RE = re.compile(r"\b(IN[EF][A-Z0-9]{8}\d)\b")
# Which account a row sits in, so that one holding printed twice (a summary
# page, then its detail) is told apart from the same security in two accounts.
_FOLIO_RE = re.compile(r"\bFolio\s*(?:No\.?|Number|#)?\s*[:\-]?\s*([A-Z0-9]*\d[A-Z0-9]*(?:\s*/\s*[A-Z0-9]+)?)", re.I)
_DEMAT_RE = re.compile(r"\b(?:DP\s*ID|Client\s*ID|BO\s*ID|Demat\s+(?:A/c|Account)(?:\s+No\.?)?)\s*[:\-]?\s*([A-Z0-9]*\d[A-Z0-9]*)", re.I)
_TXN_LINE_RE = re.compile(r"^\s*\d{1,2}[\-/ ](?:\d{1,2}|[A-Za-z]{3,9})[\-/ ]\d{2,4}\b")
_NUM_RE = re.compile(r"(?<![A-Za-z0-9])(\d{1,3}(?:,\d{2,3})+(?:\.\d{1,4})?|\d+\.\d{1,4}|\d+)(?![A-Za-z0-9%])")

_MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12,
}

_DATE_PATTERNS = [
    # 30-Nov-2026 / 30 Nov 2026 / 30-November-2026
    re.compile(r"\b(\d{1,2})[\s\-/](Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*[\s\-/,]+(20\d{2})\b", re.I),
    # 30/11/2026 or 30-11-2026
    re.compile(r"\b(\d{1,2})[\-/](\d{1,2})[\-/](20\d{2})\b"),
    # 2026-11-30
    re.compile(r"\b(20\d{2})-(\d{2})-(\d{2})\b"),
]


def _parse_date_match(text: str) -> str | None:
    if not text:
        return None
    for idx, pat in enumerate(_DATE_PATTERNS):
        m = pat.search(text)
        if not m:
            continue
        try:
            if idx == 0:
                d, mon, y = int(m.group(1)), _MONTHS[m.group(2).lower()[:3]], int(m.group(3))
            elif idx == 1:
                d, mon, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
            else:
                y, mon, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
            return dt.date(y, mon, d).isoformat()
        except ValueError:
            continue
    return None


def _extract_as_of(text: str) -> str | None:
    # Prefer dates near "as on", "valuation", "statement period ... to", "summary as on"
    for pat in (
        re.compile(r"(?:as\s+on|valuation\s+as\s+on|holdings?\s+as\s+on|period[^\n]{0,40}to)\s*:?\s*([^\n]{6,32})", re.I),
        re.compile(r"(?:date|generated\s+on)\s*:?\s*([^\n]{6,28})", re.I),
    ):
        for m in pat.finditer(text[:6000]):
            d = _parse_date_match(m.group(1))
            if d:
                return d
    return _parse_date_match(text[:2500])


def _extract_holder_name(text: str) -> str:
    head = text[:3000]
    for pat in (
        re.compile(r"(?:account\s+holder|investor\s+name|holder\s+name|sole\s*/\s*first\s+holder|name\s+of\s+the\s+holder)\s*:?\s*([A-Za-z][A-Za-z .&]{2,60})", re.I),
        re.compile(r"(?:^|\n)\s*Name\s*:\s*([A-Za-z][A-Za-z .&]{2,60})", re.I),
    ):
        m = pat.search(head)
        if m:
            nm = re.sub(r"\s+", " ", m.group(1)).strip(" :-,.")
            if nm and not any(w in nm.lower() for w in ("statement", "depository", "consolidated", "mutual fund")):
                return nm[:60]
    return ""


def _to_float(tok: str) -> float | None:
    try:
        v = float(tok.replace(",", ""))
        return v if v >= 0 else None
    except ValueError:
        return None


def _clean_numbers(segment: str) -> list[float]:
    # Strip dates, ISINs, folio numbers (containing `/`), and percentages before scanning numbers.
    s = _ISIN_RE.sub(" ", segment)
    s = re.sub(r"\b\d{1,2}[\-/](?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*[\-/]\d{2,4}\b", " ", s, flags=re.I)
    s = re.sub(r"\b\d{1,2}[\-/]\d{1,2}[\-/]\d{2,4}\b", " ", s)
    s = re.sub(r"\b\d+/\d+(?:/\d+)?\b", " ", s)
    s = re.sub(r"\b(?:PAN|Folio|DP\s*ID|Client\s*ID)\s*:?\s*[A-Z0-9\-/]+\b", " ", s, flags=re.I)
    out = []
    for m in _NUM_RE.finditer(s):
        v = _to_float(m.group(1))
        if v is not None and v > 0:
            # Skip obvious years like 2024..2030 when standalone integers
            raw = m.group(1)
            if raw.isdigit() and len(raw) == 4 and 2000 <= int(raw) <= 2035:
                continue
            out.append(v)
    return out


def _infer_qty_price_val(nums: list[float], hint_nav: float = None) -> tuple[float | None, float | None, float | None, float | None]:
    """Given candidate numbers from a CAS row, find (qty, avg, close, value) using
    algebraic consistency `qty * price ≈ value`."""
    if not nums:
        return None, None, None, None
    # Try triples (a, b, c) where a * b ≈ c (tolerance 3% for rounding/stamp duty).
    best = None
    n = min(len(nums), 10)
    tail = nums[-n:]
    for i in range(len(tail)):
        for j in range(len(tail)):
            if i == j:
                continue
            for k in range(len(tail)):
                if k in (i, j):
                    continue
                q, p, v = tail[i], tail[j], tail[k]
                if q <= 0 or p <= 0 or v <= 0:
                    continue
                prod = q * p
                err = abs(prod - v) / max(v, 1e-6)
                if err <= 0.03:
                    # Prefer when index order matches typical CAS columns (qty < price < value or qty before value)
                    score = err
                    if i < k and j < k:
                        score -= 0.01
                    if hint_nav and abs(p - hint_nav) / max(hint_nav, 1e-6) < 0.25:
                        score -= 0.02
                    if best is None or score < best[0]:
                        best = (score, q, p, v, i, j, k)
    if best:
        _, q, p, v, i, j, k = best
        # No cost comes out of here. The numbers left over on a row are not
        # labelled, and guessing one of them to be the cost once turned a
        # face value or a share count into the buying price. Cost is read
        # only where the statement names it (_extract_mf_labelled_block).
        return round(q, 4), None, round(p, 4), round(v, 2)
    # Fallback: if we know live AMFI NAV and have 2 numbers where one * hint_nav ≈ other
    if hint_nav and hint_nav > 0 and len(tail) >= 2:
        for i in range(len(tail)):
            for j in range(len(tail)):
                if i == j:
                    continue
                if abs(tail[i] * hint_nav - tail[j]) / max(tail[j], 1e-6) <= 0.12:
                    return round(tail[i], 4), None, round(tail[j] / tail[i], 4), round(tail[j], 2)
    return None, None, None, None


def _extract_mf_labelled_block(block: str) -> tuple[float | None, float | None, float | None, float | None]:
    """Parse CAMS / KFintech / MFCentral labelled summary lines around an INF ISIN:
    e.g. 'Closing Unit Balance: 1,234.567', 'NAV on 30-Nov-2026: INR 84.51',
    'Total Cost Value: 85,000.00', 'Market Value on 30-Nov-2026: INR 1,04,333.26'."""
    def grab(pat):
        m = re.search(pat, block, re.I)
        if not m:
            return None
        return _to_float(m.group(1))

    # The holding is the CLOSING balance. A statement with transactions prints
    # "Opening Unit Balance" first, and that line used to be taken instead.
    num = r"\s*[:\-]?\s*(?:INR|Rs\.?)?\s*([\d,]+\.\d+|[\d,]+)"
    cost_pat = r"(?:total\s+cost\s+value|cost\s+value|invested\s+value)" + num
    whole = block
    closing = re.search(r"closing\s+(?:unit\s+)?balance(?:\s+units)?" + num, block, re.I)
    if closing:
        qty = _to_float(closing.group(1))
        if not qty:
            return 0.0, None, None, None                     # redeemed in full: nothing is held
        # The NAV and value that belong to it are printed with it, on its
        # line or the next few; anything above is a transaction, and a line
        # that names a folio or an ISIN starts the next holding.
        tail = block[block.rfind("\n", 0, closing.start()) + 1:].split("\n")[:4]
        for n in range(1, len(tail)):
            if _ISIN_RE.search(tail[n]) or _FOLIO_RE.search(tail[n]):
                tail = tail[:n]
                break
        block = "\n".join(tail)
    else:
        # No closing balance: a looser label is trusted only close to the ISIN.
        block = "\n".join(block.split("\n")[:10])
        block = re.sub(r"opening\s+(?:unit\s+)?balance(?:\s+units)?" + num, " ", block, flags=re.I)
        qty = grab(r"(?:unit\s+balance|units|balance\s+units)[ \t]*[:\-]?[ \t]*(?:INR|Rs\.?)?[ \t]*([\d,]+\.\d+|[\d,]+)")
    nav = grab(r"(?:NAV(?:\s+on\s+[^:\n]{3,20})?)\s*[:\-]?\s*(?:INR|Rs\.?)?\s*([\d,]+\.\d+|[\d,]+)")
    cost = grab(cost_pat)
    if cost is None and closing:
        m = re.search(cost_pat, whole[:closing.start()], re.I)   # printed above the balance, not under the next folio
        cost = _to_float(m.group(1)) if m else None
    val = grab(r"(?:market\s+value|valuation|current\s+value)(?:\s+on\s+[^:\n]{3,20})?\s*[:\-]?\s*(?:INR|Rs\.?)?\s*([\d,]+\.\d+|[\d,]+)")
    if qty and qty > 0:
        avg = round(cost / qty, 4) if (cost and cost > 0) else None
        if not val and nav:
            val = round(qty * nav, 2)
        if not nav and val:
            nav = round(val / qty, 4)
        return round(qty, 4), avg, (round(nav, 4) if nav else None), (round(val, 2) if val else None)
    return None, None, None, None


def _same_holding(a: dict, b: dict) -> bool:
    if abs(a["qty"] - b["qty"]) > 1e-6:
        return False
    return all(not a[k] or not b[k] or a[k] == b[k] for k in ("demat", "folio"))


def parse_cas_text(text: str, pages: int = 1, isin_eq_map: dict = None, isin_mf_map: dict = None) -> dict:
    """Extract equity + mutual fund holdings from CAS plain text. Pure & testable."""
    if not text or not text.strip():
        raise ValueError("Could not read any text from this PDF. Scanned image PDFs are not supported yet.")
    as_of = _extract_as_of(text) or dt.date.today().isoformat()
    holder = _extract_holder_name(text)

    # First pass: collect every unique ISIN so we can resolve equities & MFs in one batch.
    raw_lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    found_isins = []
    seen_i = set()
    for ln in raw_lines:
        for m in _ISIN_RE.finditer(ln):
            code = m.group(1).upper()
            if code not in seen_i:
                seen_i.add(code)
                found_isins.append(code)

    eq_isins = [c for c in found_isins if c.startswith("INE")]
    mf_isins = [c for c in found_isins if c.startswith("INF")]

    if isin_eq_map is None and eq_isins:
        try:
            import wealth as W
            isin_eq_map = (W.isin_symbols(eq_isins[:200]) or {}).get("map") or {}
        except Exception:
            isin_eq_map = {}
    else:
        isin_eq_map = isin_eq_map or {}

    if isin_mf_map is None and mf_isins:
        try:
            import wealth_mf as MF
            isin_mf_map = MF.isin_lookup(mf_isins) or {}
        except Exception:
            isin_mf_map = {}
    else:
        isin_mf_map = isin_mf_map or {}

    # Second pass: inspect each ISIN occurrence with surrounding context lines.
    merged = {}
    unmatched = []
    seen_unmatched = set()
    hits = 0
    demat = folio = ""

    for idx, ln in enumerate(raw_lines):
        acct = "|".join(x.upper() for x in _DEMAT_RE.findall(ln))
        if acct and acct != demat:
            demat, folio = acct, ""                           # a new demat account: the last folio is not its
        fm = _FOLIO_RE.search(ln)
        if fm:
            folio = re.sub(r"\s+", "", fm.group(1)).upper()
        matches = list(_ISIN_RE.finditer(ln))
        if not matches:
            continue
        if hits > MAX_ISIN_HITS or len(merged) >= MAX_HOLDINGS:
            break
        for m in matches:
            hits += 1
            isin = m.group(1).upper()
            is_mf = isin.startswith("INF")
            # Build a tight context window around the ISIN line (stopping at next ISIN).
            win_lines = [ln]
            for off in range(1, MF_BLOCK_LINES if is_mf else 10):
                if idx + off >= len(raw_lines):
                    break
                nxt = raw_lines[idx + off]
                if _ISIN_RE.search(nxt) and isin not in nxt:
                    break
                win_lines.append(nxt)
            block = "\n".join(win_lines)

            mf_info = isin_mf_map.get(isin) if is_mf else None
            hint_nav = mf_info.get("nav") if mf_info else None

            qty = avg = close = val = None
            if is_mf:
                qty, avg, close, val = _extract_mf_labelled_block(block)
            if qty is None and _TXN_LINE_RE.match(ln):
                continue                                      # a dated line is a trade, not a holding
            if qty is None:
                # Try the ISIN line itself first, then expanded window (up to 3 lines)
                nums_same = _clean_numbers(ln[m.end():] + " " + ln[:m.start()])
                qty, avg, close, val = _infer_qty_price_val(nums_same, hint_nav=hint_nav)
            if qty is None:
                # A fund's transaction lines each carry units, a price and an
                # amount that multiply out; none of them is the holding.
                near = [w for w in win_lines[:4] if not (is_mf and _TXN_LINE_RE.match(w))]
                nums_win = _clean_numbers(" ".join(near))
                qty, avg, close, val = _infer_qty_price_val(nums_win, hint_nav=hint_nav)
            if not qty or qty <= 0:
                continue

            # Resolve to canonical Wealth Desk symbol.
            sym = None
            name = ""
            if is_mf:
                if mf_info:
                    sym = mf_info["symbol"]
                    name = mf_info["name"]
                    if not close and mf_info.get("nav"):
                        close = mf_info["nav"]
            else:
                sym = isin_eq_map.get(isin)

            # Extract printable name fallback from text around the ISIN.
            if not name:
                tail_txt = re.sub(r"\d[\d,.\-/]*", " ", ln.replace(isin, " "))
                tail_txt = re.sub(r"[^A-Za-z0-9&() .\-]", " ", tail_txt)
                tail_txt = re.sub(r"\s+", " ", tail_txt).strip(" -.")
                name = tail_txt[:90] or isin

            if not sym:
                if isin not in seen_unmatched:
                    seen_unmatched.add(isin)
                    unmatched.append({
                        "isin": isin,
                        "name": name,
                        "asset_class": "mf" if is_mf else "equity",
                        "qty": qty,
                        "close": close,
                        "value": val or (round(qty * close, 2) if close else None),
                    })
                continue

            # If no cost basis appeared in the CAS (CDSL/NSDL demat CAS often only prints
            # closing price), fall back to closing price so the manager can review & edit it.
            if sym not in merged:
                merged[sym] = {
                    "symbol": sym,
                    "isin": isin,
                    "name": name,
                    "asset_class": "mf" if is_mf else "equity",
                    "parts": [],
                }
            # One part for each account the security is held in. The same
            # quantity met again in the same account (or where one of the two
            # prints names no account) is the same holding printed twice, and
            # is counted once: adding it up doubled the position.
            part = {"demat": demat, "folio": folio if is_mf else "", "qty": qty, "avg": avg, "close": close, "val": val}
            twin = next((x for x in merged[sym]["parts"] if _same_holding(x, part)), None)
            if twin:
                for k in ("demat", "folio", "avg", "close", "val"):
                    twin[k] = twin[k] or part[k]              # keep what the second print adds (often the cost)
            else:
                merged[sym]["parts"].append(part)

            if len(merged) >= MAX_HOLDINGS:
                break

    rows = []
    for rec in merged.values():
        rec.update(qty=0.0, cost=0.0, priced_qty=0.0, close=None, value=0.0)
        for x in rec["parts"]:
            qty, avg, close = x["qty"], x["avg"], x["close"]
            eff_avg = avg if (avg and avg > 0) else close
            eff_val = x["val"] if (x["val"] and x["val"] > 0) else (round(qty * close, 2) if close else None)
            rec["qty"] += qty
            if eff_avg and eff_avg > 0:
                rec["cost"] += qty * eff_avg
                rec["priced_qty"] += qty
            if close and close > 0:
                rec["close"] = close
            if eff_val:
                rec["value"] += eff_val
        # estimated unless the statement itself named a cost for the holding
        rec["avg_estimated"] = not any(x["avg"] for x in rec["parts"])
        q = round(rec["qty"], 4)
        a = round(rec["cost"] / rec["priced_qty"], 4) if rec["priced_qty"] > 1e-6 else rec["close"]
        v = round(rec["value"], 2) if rec["value"] > 0 else (round(q * (rec["close"] or a or 0), 2))
        rows.append({
            "symbol": rec["symbol"],
            "isin": rec["isin"],
            "name": rec["name"],
            "asset_class": rec["asset_class"],
            "qty": q,
            "avg": round(a, 2) if a else None,
            "close": round(rec["close"], 2) if rec["close"] else None,
            "value": v,
            "avg_estimated": rec["avg_estimated"],
        })
    rows.sort(key=lambda r: -(r["value"] or 0.0))

    eq_cnt = sum(1 for r in rows if r["asset_class"] == "equity")
    mf_cnt = sum(1 for r in rows if r["asset_class"] == "mf")
    tot_val = round(sum(r["value"] or 0.0 for r in rows), 2)
    return {
        "source": "cas-pdf",
        "as_of": as_of,
        "holder_name": holder,
        "rows": rows,
        "unmatched": unmatched[:100],
        "summary": {
            "equities": eq_cnt,
            "mfs": mf_cnt,
            "total_rows": len(rows),
            "unmatched": len(unmatched),
            "total_value": tot_val,
            "pages": pages,
        },
        "note": ("CDSL/NSDL demat statements often do not carry purchase prices — where cost was missing, "
                 "the statement's closing price is filled in for you to review or adjust before saving."),
    }


_READ_ERRORS = {
    "unavailable": "PDF reader is unavailable on this server.",
    "open": "Could not open this PDF. Check that the file is not damaged.",
    "need_password": "This CAS PDF is password-protected. Enter the password (usually your PAN in UPPERCASE or DOB).",
    "bad_password": "Wrong PDF password. For CDSL/NSDL CAS, try your PAN in UPPERCASE (e.g. ABCDE1234F).",
    "no_pages": "This PDF has no pages.",
    "limits": _TOO_BIG,
}


def _read_pdf_text(pdf_bytes: bytes, password: str = "") -> dict:
    """Open the PDF with pypdf and return {"pages": n, "text": str} or
    {"error": code}. Runs in the child process (see _extract_main); nothing
    here touches the disk, the database or the log."""
    try:
        from pypdf import PdfReader
    except Exception:
        return {"error": "unavailable"}
    try:
        reader = PdfReader(io.BytesIO(pdf_bytes))
    except MemoryError:
        return {"error": "limits"}
    except Exception:
        return {"error": "open"}

    if reader.is_encrypted:
        pw = str(password or "").strip()
        if not pw:
            return {"error": "need_password"}
        # Try as given, uppercase, and lowercase for user convenience (PAN is uppercase).
        ok = 0
        for cand in dict.fromkeys([pw, pw.upper(), pw.lower()]):
            try:
                ok = reader.decrypt(cand)
                if ok:
                    break
            except Exception:
                continue
        if not ok:
            return {"error": "bad_password"}

    try:
        n_pages = len(reader.pages)
    except MemoryError:
        return {"error": "limits"}
    except Exception:
        return {"error": "open"}
    if n_pages == 0:
        return {"error": "no_pages"}
    if n_pages > MAX_PAGES:
        return {"error": "too_many_pages", "pages": n_pages}

    chunks, size = [], 0
    for p in reader.pages:
        try:
            t = p.extract_text() or ""
        except MemoryError:
            return {"error": "limits"}
        except Exception:
            continue
        chunks.append(t)
        size += len(t)
        if size > MAX_TEXT_CHARS:
            break
    return {"pages": n_pages, "text": "\n".join(chunks)[:MAX_TEXT_CHARS]}


def _extract_main() -> None:
    """The child process: `python wealth_cas.py --extract-text`. The password
    and the PDF arrive on stdin (never in argv, which other processes can
    read): four bytes of password length, the password, then the file. The
    answer leaves as one JSON object on stdout."""
    try:
        import resource
        # The ceiling is counted on top of what the interpreter and the PDF
        # library already map, so it measures the file and not the platform.
        base = 0
        try:
            import pypdf                                      # noqa: F401
            with open("/proc/self/statm") as fh:
                base = int(fh.read().split()[0]) * resource.getpagesize()
        except Exception:
            base = 0
        cap = base + READ_MAX_MB * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (cap, cap))
        cpu = int(READ_TIMEOUT) + 5
        resource.setrlimit(resource.RLIMIT_CPU, (cpu, cpu))
    except Exception:                                         # pragma: no cover
        pass                                                  # no rlimits here (Windows): the timeout still holds
    try:
        raw = sys.stdin.buffer.read()
        n = int.from_bytes(raw[:4], "big")
        out = _read_pdf_text(raw[4 + n:], raw[4:4 + n].decode("utf-8", "replace"))
    except MemoryError:
        out = {"error": "limits"}
    except Exception:
        out = {"error": "open"}
    sys.stdout.write(json.dumps(out))
    sys.stdout.flush()


def parse_cas_pdf(pdf_bytes: bytes, password: str = "") -> dict:
    """Decrypt (if needed) and parse a CDSL / NSDL / MFCentral CAS PDF strictly in memory."""
    if not pdf_bytes or not isinstance(pdf_bytes, (bytes, bytearray)):
        raise ValueError("Upload a valid PDF file.")
    if len(pdf_bytes) > MAX_PDF_BYTES:
        raise ValueError("PDF is larger than 8 MB. Upload the monthly summary CAS PDF.")
    if not bytes(pdf_bytes[:8]).lstrip().startswith(b"%PDF"):
        raise ValueError("That file does not look like a PDF.")

    # pypdf inflates every page stream in full and has no cap of its own, so
    # it runs in a child with an address-space ceiling and a wall-clock limit.
    # A file that hits either is refused like any other unreadable PDF.
    pw = str(password or "").encode("utf-8")
    try:
        proc = subprocess.run([sys.executable, os.path.abspath(__file__), "--extract-text"],
                              input=len(pw).to_bytes(4, "big") + pw + bytes(pdf_bytes),
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=READ_TIMEOUT)
    except subprocess.TimeoutExpired:
        raise ValueError(_TOO_BIG)
    except OSError:
        raise ValueError("Could not read this PDF just now. Try again in a moment.")
    try:
        out = json.loads(proc.stdout.decode("utf-8"))
        if not isinstance(out, dict):
            raise ValueError
    except Exception:
        # No answer: the child was killed at its memory or CPU limit.
        raise ValueError(_TOO_BIG)
    err = out.get("error")
    if err == "too_many_pages":
        raise ValueError(f"This PDF has {out.get('pages')} pages (limit {MAX_PAGES}). Upload a holdings summary CAS.")
    if err:
        raise ValueError(_READ_ERRORS.get(err, _READ_ERRORS["open"]))
    return parse_cas_text(str(out.get("text") or ""), pages=int(out.get("pages") or 1))


def parse_cas_base64(pdf_base64: str, password: str = "") -> dict:
    """Decode base64 PDF from JSON request body and parse in memory."""
    raw = str(pdf_base64 or "").strip()
    if "," in raw and raw[:40].lower().startswith("data:"):
        raw = raw.split(",", 1)[1]
    if not raw:
        raise ValueError("Choose a CAS PDF file first.")
    # Guard base64 size before decoding
    if len(raw) > int(MAX_PDF_BYTES * 1.4):
        raise ValueError("PDF is larger than 8 MB.")
    try:
        pdf_bytes = base64.b64decode(raw, validate=True)
    except Exception:
        raise ValueError("Could not decode the uploaded PDF.")
    return parse_cas_pdf(pdf_bytes, password=password)


if __name__ == "__main__" and "--extract-text" in sys.argv[1:]:
    _extract_main()
