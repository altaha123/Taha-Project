"""
ipo_rhp.py — reading a Red Herring Prospectus

WHY THIS EXISTS
An IPO page that shows a price band and a subscription figure answers "how
popular is it". The questions a person actually needs answered before they
block money in an application are in the prospectus: what does the company
do, has it grown, does it make money, how much does it owe, and what did the
company itself say could go wrong. A prospectus is five to eight hundred
pages, so almost nobody reads it. This module reads the four parts that
answer those questions and hands back plain data.

WHAT IS READ, AND FROM WHERE IN THE DOCUMENT
  Table of contents      where every section starts (the printed page number)
  Cover page             the promoters, the year the company was formed
  Risk Factors           every numbered risk, in the company's own order.
                         SEBI requires the risks to be listed by materiality,
                         so the first few are the ones the company and its
                         bankers judged the most serious.
  Summary of Financial   revenue, profit, equity, borrowings and operating
  Information            cash flow for the last three years and the stub
                         period, with the unit the table is stated in
  Basis for Offer Price  the price-to-earnings range of the listed peers
  Our Business           the first paragraph of the overview
  Objects of the Offer   what the money raised is for

NOTHING HERE IS A MODEL
Every figure is a number printed in the document, found by its row label,
and every risk is a sentence the company wrote. The page says which printed
page each came from so a reader can check it. A part that cannot be found is
left out and said to be missing; it is never guessed. A prospectus whose
tables this cannot follow gives `None` for that part, not a wrong number.

THE TEXT IS DATA
It is written by the issuer. Nothing in it is treated as an instruction, and
everything that leaves this module as a string has been through
`filings_text.sanitise` when that module is present.

TWO PDF LIBRARIES
pypdfium2 is used when it is installed: it reads an 800-page prospectus in
two seconds and does not trip on the fonts some SME prospectuses embed
(pypdf raised on 180 of 200 pages of one). pypdf is the fallback, and with
it only the pages that are needed are read: about 120 of them.

BOUNDS, BECAUSE THIS RUNS ON A SMALL INSTANCE
  · the archive is streamed to a temporary file, at most RHP_MAX_MB
  · at most RHP_MAX_PAGES pages are ever turned into text
  · one prospectus is read at a time (the caller holds the lock)
  · the result, a few kilobytes of JSON, is what is kept, not the PDF
"""

import io
import os
import re
import tempfile
import zipfile

try:
    import filings_text as _ft
except Exception:                                   # pragma: no cover
    _ft = None

VERSION = 4                 # bump to make every cached reading stale

MAX_BYTES = int(os.environ.get("RHP_MAX_MB", "48")) * 1024 * 1024
MAX_PAGES = int(os.environ.get("RHP_MAX_PAGES", "420"))
TIMEOUT = int(os.environ.get("RHP_TIMEOUT", "90"))

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/122.0 Safari/537.36")
NSE_REFERER = "https://www.nseindia.com/"

# Only the exchange's own archive is ever fetched. The link comes from an
# exchange response, but a response is still input.
ALLOWED_HOSTS = ("nsearchives.nseindia.com", "archives.nseindia.com",
                 "www.nseindia.com", "www.bseindia.com")


# ───────────────────────────── the pages ──────────────────────────────────

class Pages:
    """The text of each page, read when it is first asked for and kept.

    `budget` is how many pages may be turned into text in all: a reader that
    lost its way in a document must not read eight hundred pages with the
    slow library to find that out."""

    def __init__(self, count, getter, budget=MAX_PAGES):
        self._n = int(count)
        self._get = getter
        self._memo = {}
        self._budget = int(budget)

    def __len__(self):
        return self._n

    def __getitem__(self, i):
        if i < 0 or i >= self._n:
            return ""
        if i in self._memo:
            return self._memo[i]
        if self._budget <= 0:
            return ""
        self._budget -= 1
        try:
            text = self._get(i) or ""
        except Exception:
            text = ""
        text = (text.replace("\r\n", "\n").replace("\r", "\n").replace("\u00a0", " ")
                .replace("\ufffe", "-").replace("\u00ad", "-").replace("\x02", "-"))
        self._memo[i] = text
        return text

    def read_count(self):
        return len(self._memo)


def from_list(texts):
    """Pages over text already extracted (tests, fixtures)."""
    texts = list(texts)
    return Pages(len(texts), lambda i: texts[i], budget=len(texts) + 1)


def _open_pdfium(path):
    try:
        import pypdfium2 as pdfium
    except Exception:
        return None
    try:
        doc = pdfium.PdfDocument(path)
    except Exception:
        return None

    def get(i):
        page = doc[i]
        try:
            tp = page.get_textpage()
            try:
                return tp.get_text_range()
            finally:
                tp.close()
        finally:
            page.close()

    pages = Pages(len(doc), get)
    pages.close = doc.close
    pages.engine = "pdfium"
    return pages


def _open_pypdf(path):
    try:
        from pypdf import PdfReader
    except Exception:
        return None
    try:
        reader = PdfReader(path)
        n = len(reader.pages)
    except Exception:
        return None
    # The slow library: read what is needed and no more.
    pages = Pages(n, lambda i: reader.pages[i].extract_text(), budget=min(MAX_PAGES, 180))
    pages.close = lambda: None
    pages.engine = "pypdf"
    return pages


def open_pdf(path):
    """Pages for a PDF on disk, or None when no library can open it."""
    return _open_pdfium(path) or _open_pypdf(path)


def available() -> bool:
    try:
        import pypdfium2  # noqa: F401
        return True
    except Exception:
        pass
    try:
        import pypdf  # noqa: F401
        return True
    except Exception:
        return False


# ───────────────────────────── fetching ───────────────────────────────────

def allowed(url) -> bool:
    m = re.match(r"^https://([^/:?#]+)(?:[/?#]|$)", str(url or ""))
    return bool(m) and m.group(1).lower() in ALLOWED_HOSTS


def _download(url, dest):
    """Stream `url` into `dest`. True when the whole file arrived in bounds."""
    try:
        import requests
    except Exception:
        return False
    if not allowed(url):
        return False
    try:
        with requests.get(url, stream=True, timeout=TIMEOUT, allow_redirects=False,
                          headers={"User-Agent": UA, "Referer": NSE_REFERER}) as r:
            if r.status_code != 200:
                return False
            size = 0
            with open(dest, "wb") as fh:
                for chunk in r.iter_content(64 * 1024):
                    if not chunk:
                        continue
                    size += len(chunk)
                    if size > MAX_BYTES:
                        return False
                    fh.write(chunk)
            return size > 1024
    except Exception:
        return False


def pick_member(names_and_sizes):
    """Which file inside the exchange's archive is the prospectus.

    The archive carries the prospectus and, beside it, the General Information
    Document (the same for every issue) and sometimes the abridged prospectus.
    The prospectus is the one whose name says so, and failing that the
    largest PDF."""
    pdfs = [(n, s) for n, s in names_and_sizes if str(n).lower().endswith(".pdf")]
    if not pdfs:
        return None

    def rank(item):
        name = os.path.basename(str(item[0])).lower()
        other = bool(re.search(r"\bgid\b|general information|abridged|addendum|corrigendum", name))
        named = bool(re.search(r"rhp|red\s*herring|prospectus", name))
        return (not other, named, item[1])

    return max(pdfs, key=rank)[0]


def fetch_pages(url):
    """Download the archive at `url` and open the prospectus inside it.

    Returns (pages, cleanup). `pages` is None when anything failed; `cleanup`
    is always safe to call and removes the temporary files."""
    tmpdir = tempfile.mkdtemp(prefix="rhp-")

    def cleanup():
        try:
            for name in os.listdir(tmpdir):
                try:
                    os.unlink(os.path.join(tmpdir, name))
                except OSError:
                    pass
            os.rmdir(tmpdir)
        except OSError:
            pass

    raw = os.path.join(tmpdir, "archive")
    if not _download(url, raw):
        return None, cleanup
    pdf_path = raw
    try:
        if zipfile.is_zipfile(raw):
            with zipfile.ZipFile(raw) as zf:
                infos = [i for i in zf.infolist() if not i.is_dir()]
                member = pick_member([(i.filename, i.file_size) for i in infos])
                if member is None:
                    return None, cleanup
                info = zf.getinfo(member)
                if info.file_size > MAX_BYTES * 2:
                    return None, cleanup
                pdf_path = os.path.join(tmpdir, "rhp.pdf")
                with zf.open(info) as src, open(pdf_path, "wb") as out:
                    while True:
                        chunk = src.read(256 * 1024)
                        if not chunk:
                            break
                        out.write(chunk)
            try:
                os.unlink(raw)
            except OSError:
                pass
    except Exception:
        return None, cleanup
    pages = open_pdf(pdf_path)
    if pages is None:
        return None, cleanup

    def done():
        try:
            pages.close()
        except Exception:
            pass
        cleanup()

    return pages, done


# ───────────────────────────── small helpers ──────────────────────────────

def _clean(s):
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    # A soft hyphen artefact of justified text: "non -recurring", "sec tion".
    s = re.sub(r"(\w) -(\w)", r"\1-\2", s)
    if _ft is not None:
        try:
            s = _ft.sanitise(s)
        except Exception:
            pass
    return s


def _lines(text):
    return [ln.strip() for ln in str(text or "").split("\n")]


def _head(text, n=8):
    """The first few non-empty lines of a page, where its heading is."""
    out = []
    for ln in _lines(text):
        if ln:
            out.append(ln)
            if len(out) >= n:
                break
    return out


_NUM = r"\(?-?\d[\d,]*(?:\.\d+)?\)?%?[*#^]{0,2}"
_NUM_RE = re.compile(_NUM)
# A table cell: a number (a footnote mark may trail it), a dash for nil, or
# the placeholder a prospectus prints for a figure not yet fixed.
_CELL_RE = re.compile(r"(?:%s|-|–|—|\[●\]|Nil|NA|N\.A\.)" % _NUM)


def to_number(tok):
    """'(1,234.50)' -> -1234.5 ; '4.91*' -> 4.91 ; '-' -> 0.0 ; else None."""
    t = str(tok or "").strip().rstrip("*#^").rstrip("%")
    if t in ("-", "–", "—", "Nil"):
        return 0.0
    neg = t.startswith("(") and t.endswith(")")
    t = t.strip("()").replace(",", "")
    try:
        v = float(t)
    except ValueError:
        return None
    return -v if neg else v


def split_row(line):
    """Split a table line into (label, [numbers]).

    The numbers are the cells at the END of the line; a figure inside the
    label ("Basic (₹ 1 per share)", "Note 44") stays in the label."""
    toks = line.split()
    cells = []
    while toks and _CELL_RE.fullmatch(toks[-1]):
        cells.append(toks.pop())
    cells.reverse()
    nums = [to_number(c) for c in cells]
    return " ".join(toks).strip(), nums


# ───────────────────────────── table of contents ──────────────────────────

_TOC_LINE = re.compile(r"^(.{4,160}?)\s*[.·…]{3,}\s*(\d{1,4})\s*$")
# A contents page set without leader dots: "OBJECTS OF THE ISSUE 100".
_TOC_PLAIN = re.compile(r"^([A-Z][A-Z0-9 ,.&’'()/:;–-]{3,150}?)\s+(\d{1,4})$")


def toc(pages, look=12):
    """[(title, printed page)] from the table of contents, in order."""
    for i in range(min(look, len(pages))):
        text = pages[i]
        if not re.search(r"\bCONTENTS\b", text[:600], re.I):
            continue
        entries, carry = [], ""
        for j in range(i, min(i + 3, len(pages))):
            body = pages[j]
            if j > i and len(_TOC_LINE.findall(body.replace("\n", "\n"))) < 3 \
                    and sum(1 for ln in _lines(body) if _TOC_PLAIN.match(ln)) < 6:
                break
            for ln in _lines(body):
                if not ln:
                    continue
                m = _TOC_LINE.match(ln) or _TOC_PLAIN.match(ln)
                if m:
                    title = (carry + " " + m.group(1)).strip()
                    carry = ""
                    title = re.sub(r"\s+", " ", title).strip(" .·…")
                    title = re.sub(r"^(SECTION\s+)?[IVX]{1,5}\s*[.:–-]\s*", "", title) if not re.match(
                        r"^SECTION\b", title) else title
                    entries.append((title, int(m.group(2))))
                elif re.match(r"^[.·…\s]+(\d{1,4})$", ln) and carry:
                    # A long title wrapped: the dots and the number are alone
                    # on the next line.
                    entries.append((carry.strip(), int(re.findall(r"\d+", ln)[-1])))
                    carry = ""
                elif len(ln) < 140 and ln.upper() == ln and not re.search(r"CONTENTS|PAGE NO", ln) \
                        and not re.match(r"^[IVX]{1,5}\.\s", ln):
                    carry = (carry + " " + ln).strip()
                else:
                    carry = ""
        # Printed page numbers only go up; a figure that does not is a stray.
        clean, last = [], 0
        for title, page in entries:
            if page >= last:
                clean.append((title, page))
                last = page
        if len(clean) >= 8:
            return clean
    return []


def _find(entries, pattern):
    """Index in `entries` of the first title matching `pattern`, or None."""
    rx = re.compile(pattern, re.I)
    for k, (title, _p) in enumerate(entries):
        if rx.search(title):
            return k
    return None


def _is_risk_start(text):
    head = " ".join(_head(text, 6))
    if re.search(r"[.·…]{6,}", head):
        return False                    # the contents page itself
    return bool(re.search(r"\bRISK\s+FACTORS\b", head)) and \
        bool(re.search(r"degree of risk|should carefully consider|risks and uncertainties", text[:3000], re.I))


def locate(pages):
    """Where the parts are, as page indices (0-based, end exclusive).

    The contents page gives printed page numbers. The difference between a
    printed number and the page's position in the file is found once, from
    the Risk Factors page, and applied to the rest."""
    entries = toc(pages)
    out = {"toc": entries, "offset": None}
    k_risk = _find(entries, r"\bRISK\s+FACTORS\b") if entries else None

    start = None
    if k_risk is not None:
        guess = entries[k_risk][1]
        for off in list(range(0, 14)) + list(range(-1, -4, -1)):
            if _is_risk_start(pages[guess + off]):
                start = guess + off
                out["offset"] = off
                break
    if start is None:
        for i in range(8, min(90, len(pages))):
            if _is_risk_start(pages[i]):
                start = i
                break
    if start is None:
        return out

    def span(pattern, default_len, after=None):
        """The pages of the section whose title matches `pattern`."""
        if not entries or out["offset"] is None:
            return None
        k = _find(entries, pattern)
        if k is None:
            return None
        if after is not None and k <= after:
            return None
        a = entries[k][1] + out["offset"]
        b = a + default_len
        for title, page in entries[k + 1:]:
            if page > entries[k][1]:
                b = page + out["offset"]
                break
        return (max(0, a), min(len(pages), max(a + 1, b)))

    if entries and out["offset"] is not None and k_risk + 1 < len(entries):
        end = entries[k_risk + 1][1] + out["offset"]
    else:
        end = start + 1
        for i in range(start + 1, min(start + 110, len(pages))):
            head = " ".join(_head(pages[i], 5))
            if re.search(r"SECTION\s+[IVX]+\s*[:–-]\s*INTRODUCTION|^\s*\d*\s*(THE (OFFER|ISSUE)|SUMMARY OF (THE )?(OFFER|ISSUE))",
                         head, re.I):
                break
            end = i + 1
    out["risks"] = (start, max(start + 1, min(end, start + 140, len(pages))))

    fin = span(r"SUMMARY.{0,40}FINANCIAL (INFORMATION|STATEMENTS?)|SUMMARY FINANCIAL", 8)
    if fin is None:
        # No contents page to go by: the summary follows the risk factors.
        a = out["risks"][1]
        for i in range(a, min(a + 12, len(pages))):
            if re.search(r"SUMMARY.{0,60}FINANCIAL|STATEMENT OF (ASSETS AND LIABILITIES|PROFIT AND LOSS)",
                         " ".join(_head(pages[i], 6)), re.I):
                fin = (i, min(i + 8, len(pages)))
                break
    if fin is not None:
        fin = (fin[0], min(fin[1], fin[0] + 12))
    out["financials"] = fin
    out["objects"] = span(r"^OBJECTS? OF THE (OFFER|ISSUE)", 6)
    out["basis"] = span(r"^BASIS (FOR|OF) (THE )?(OFFER|ISSUE) PRICE", 14)
    out["business"] = span(r"^(OUR )?BUSINESS( OVERVIEW)?$", 3)
    return out


# ───────────────────────────── risk factors ───────────────────────────────

# What a risk is about, read from its heading. A heading can carry several.
# The order is the order the page lists them in.
RISK_TAGS = [
    ("losses", "Has made losses",
     r"\b(incurred|history of|restated)\s+(net\s+)?loss(es)?\b|\bloss(es)? in the past\b|\bnot been profitable\b|\bnet losses\b"),
    ("cashflow", "Negative cash flows",
     r"negative (net )?cash flows?|negative operating cash"),
    ("customers", "Depends on a few customers",
     r"\btop\s+(\d+|one|five|ten|three)\s+customers?\b|significant portion of our revenue.{0,60}(few|limited|key|certain) (customers|clients)|"
     r"(few|limited number of|key|certain|major) (customers|clients)|customer concentration|largest customer"),
    ("suppliers", "Depends on a few suppliers",
     r"\btop\s+(\d+|one|five|ten|three)\s+suppliers?\b|limited number of suppliers|few suppliers|(key|certain|major) (suppliers|vendors)|"
     r"do not have long[- ]term (agreements|contracts) with.{0,30}suppliers"),
    ("geography", "Concentrated in one place",
     r"(geographic(al)?|regional) concentration|concentrated in|located in (the state of|a single)|single (facility|location|plant)|"
     r"majority of our revenue.{0,40}(state|region)|outside India"),
    ("product", "Depends on one product or segment",
     r"(limited number of|single|few|certain) products?|over[- ]reliance|significant portion of our revenue from.{0,40}(product|segment|vertical|business)|"
     r"product concentration"),
    ("litigation", "Court cases and proceedings",
     r"litigation|legal proceedings|outstanding (legal|proceedings)|criminal proceedings|proceedings involving|show cause notices?"),
    ("debt", "Borrowings and lender conditions",
     r"indebtedness|borrowings|financing (agreements|arrangements)|restrictive covenants|unsecured loans?|repayable on demand|"
     r"interest rates?|credit rating"),
    ("promoter", "Promoter pledges, guarantees or conflicts",
     r"pledge|encumb|personal guarantees?|promoters?.{0,60}(interest|conflict|control|influence)|conflicts? of interest"),
    ("related", "Deals with related parties",
     r"related[- ]party"),
    ("contingent", "Contingent liabilities",
     r"contingent liabilit"),
    ("audit", "Auditor remarks or past lapses",
     r"emphasis of matter|qualif(ied|ication)|auditors?.{0,40}(remark|observation|modif)|statutory auditors? (have )?included|"
     r"delays? in (filing|payment|making)|non[- ]compliance|inadvertent|inaccurac|discrepanc|not traceable|untraceable"),
    ("regulatory", "Licences, approvals and regulation",
     r"approvals?|licen[cs]es?|permits?|regulat(ory|ions?)|compliance with"),
    ("capacity", "Under-used or interrupted plants",
     r"capacity utili[sz]ation|under[- ]utili[sz]|shutdown|breakdown|slowdown|disruption (to|of|in) our (manufacturing|operations|facilit)"),
    ("working", "Working capital and receivables",
     r"working capital|trade receivables|receivables|inventor(y|ies)|credit (period|terms)"),
    ("forex", "Currency and import exposure",
     r"foreign (exchange|currency)|exchange rate|imports?|currency fluctuation"),
    ("ofs", "Sale by existing owners",
     r"offer for sale|selling shareholders?.{0,80}(proceeds|receive)|will not receive any proceeds"),
    ("proceeds", "Use of the money raised",
     r"(net proceeds|objects of the (offer|issue)).{0,120}(not been appraised|management estimates|discretion|variation|monitoring)|"
     r"not been appraised|deployment of (the )?net proceeds"),
    ("valuation", "Price and valuation",
     r"(offer|issue) price.{0,80}(may not be indicative|market capitali[sz]ation|price[- ]to[- ]earnings|P/E)|"
     r"price[- ]to[- ]earnings|average cost of acquisition.{0,80}(lower|less) than"),
    ("people", "Depends on key people",
     r"key managerial|senior management|key personnel|skilled (personnel|employees|workforce)|attrition|labour (unrest|disruption)|"
     r"employee misconduct"),
    ("competition", "Competition and technology",
     r"competiti(on|ve)|technolog(y|ical) (changes|advancements|obsolescence)"),
]
_TAG_RX = [(k, label, re.compile(rx, re.I)) for k, label, rx in RISK_TAGS]

# The tags that describe the company itself, as against the ones every
# prospectus carries. These are the ones the summary counts as red flags.
SERIOUS_TAGS = ("losses", "cashflow", "customers", "suppliers", "litigation",
                "promoter", "contingent", "audit", "debt")

_RISK_WORD = re.compile(
    r"\b(may|could|might|cannot|can not|would|adverse\w*|risks?|depend\w*|subject to|no assurance|assur\w+|"
    r"unable|inability|fail\w*|loss(es)?|not|non-\w+|uncertain\w*|fluctuat\w*|expos\w+|limited|delay\w*|negative|"
    r"significant\w*|substantial\w*|rel(y|ies|iance)|shortage\w*|disrupt\w*|default\w*|penalt\w+|certain|any|"
    r"we|our|us)\b", re.I)

# "14. Certain…" and, as some prospectuses set it, "14.Certain…". A decimal
# ("14.5 million") is not a heading: with no space, a letter must follow.
_RISK_HEAD = re.compile(r"^(\d{1,3})\.(?:\s+(?=\S)|(?=[A-Za-z“\"‘']))(.*)$")
_EXTERNAL = re.compile(r"^\s*(EXTERNAL RISK(S| FACTORS)?|RISKS? (RELATING|RELATED) TO (INDIA|THE (OFFER|ISSUE|EQUITY SHARES)))\b", re.I)
_PAGE_NO = re.compile(r"^(?:Page\s+)?(\d{1,4})(?:\s+of\s+\d+)?$", re.I)


def _printed_page(text):
    """The page number printed on a page: a line that is only a number, at
    its top or its foot."""
    ls = [ln for ln in _lines(text) if ln]
    for ln in ls[:2] + ls[-2:]:
        m = _PAGE_NO.match(ln)
        if m:
            return int(m.group(1))
    return None


def risk_tags(title):
    return [k for k, _label, rx in _TAG_RX if rx.search(title)]


def risks(pages, span):
    """Every numbered risk in the Risk Factors section.

    A risk is a line that starts "N." where N is the next number, followed
    by a sentence that reads like a risk. A numbered list inside a risk's own
    text restarts from 1, so it is passed over; a table row ("2. Hiten B
    Adesara 3,300") does not read like a risk and is passed over too."""
    if not span:
        return None
    a, b = span
    rows = []          # (page index, line)
    for i in range(a, b):
        text = pages[i]
        printed = _printed_page(text)
        for ln in _lines(text):
            rows.append((i, printed, ln))

    found = []
    expect = 1
    external_from = None
    k = 0
    while k < len(rows):
        idx, printed, ln = rows[k]
        if external_from is None and found and _EXTERNAL.match(ln):
            external_from = expect
        m = _RISK_HEAD.match(ln)
        if not m or int(m.group(1)) != expect:
            k += 1
            continue
        # Gather the heading: to the first line that ends a sentence, and no
        # further than a blank line once something has been read.
        parts = [m.group(2)]
        j = k + 1
        while j < len(rows) and len(" ".join(parts)) < 520:
            if re.search(r"[.!?][\"”’)]?\s*$", parts[-1]) and len(" ".join(parts)) > 40:
                break
            nxt = rows[j][2]
            if not nxt:
                if len(" ".join(parts)) > 60:
                    break
                j += 1
                continue
            # The next numbered line ends this one, whether it is the next
            # risk or this same number again: a short item of a list inside
            # the risk before ("2. a fire at our unit.") must not swallow
            # the real risk 2 that follows it.
            if _RISK_HEAD.match(nxt) and int(_RISK_HEAD.match(nxt).group(1)) in (expect, expect + 1):
                break
            parts.append(nxt)
            j += 1
        title = _clean(" ".join(parts))
        words = title.split()
        looks = (len(title) >= 45 and len(words) >= 7 and title[:1].isalnum() and not title[:1].islower()
                 and len(_RISK_WORD.findall(title)) >= 1
                 and sum(c.isdigit() for c in title) < len(title) * 0.4)
        if not looks:
            k += 1
            continue
        if len(title) > 420:
            cut = title[:420]
            stop = max(cut.rfind(". "), cut.rfind("; "))
            title = (cut[:stop + 1] if stop > 160 else cut.rstrip() + "…")
        found.append({"n": expect, "title": title, "page": printed, "pdf_page": idx + 1,
                      "tags": risk_tags(title),
                      "external": external_from is not None})
        expect += 1
        k = j
    if len(found) < 5:
        return None

    flags = []
    for key, label, _rx in _TAG_RX:
        hits = [r for r in found if key in r["tags"] and not r["external"]]
        if hits:
            flags.append({"key": key, "label": label, "count": len(hits),
                          "serious": key in SERIOUS_TAGS,
                          "first": hits[0]["n"], "risks": [r["n"] for r in hits][:12]})
    internal = [r for r in found if not r["external"]]
    return {"count": len(found), "internal": len(internal),
            "external": len(found) - len(internal),
            "top": internal[:8], "all": found, "flags": flags,
            "pages": [pages_printed(pages, a), pages_printed(pages, b - 1)]}


def pages_printed(pages, i):
    p = _printed_page(pages[i])
    return p if p is not None else i + 1


# ───────────────────────────── financials ─────────────────────────────────

_MONTHS = {m: k + 1 for k, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august",
     "september", "october", "november", "december"])}
_MONTHS.update({m[:3]: k for m, k in list(_MONTHS.items())})
_MONTHS["sept"] = 9
_MON = r"(January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sept|Sep|Oct|Nov|Dec)"
_DATE_A = re.compile(_MON + r"\.?\s+(\d{1,2})\s*,?\s+(\d{4})", re.I)             # March 31, 2026
_DATE_B = re.compile(r"(\d{1,2})(?:st|nd|rd|th)?\s+" + _MON + r"\.?\s*,?\s+(\d{4})", re.I)   # 31st March 2026
_DATE_C = re.compile(r"\b(\d{1,2})[./-](\d{1,2})[./-](\d{4}|\d{2})\b")             # 31.03.2026, 31-03-26
_MONTH_DAY = re.compile(_MON + r"\.?\s+(\d{1,2})\b(?!\s*,?\s*\d{4})", re.I)         # "March 31," with the year elsewhere
_YEARS_ROW = re.compile(r"^\s*((?:20\d{2}\s+){1,7}20\d{2})\s*$", re.M)

UNIT_TO_CRORE = {"crore": 1.0, "million": 0.1, "lakh": 0.01, "thousand": 0.0001,
                 "hundred": 0.00001, "rupee": 0.0000001}


def unit_of(text):
    """The unit a statement is stated in: 'million', 'lakh', 'crore', …"""
    m = re.search(r"(?:₹|Rs\.?|INR|Rupees|amounts?)[^\n]{0,40}?\b(in\s+)?(millions?|lakhs?|lacs?|crores?|thousands?|hundreds?)\b",
                  text, re.I)
    if not m:
        m = re.search(r"\(\s*(?:in\s+)?(?:₹|Rs\.?|INR)?\s*(millions?|lakhs?|lacs?|crores?|thousands?)\s*\)", text, re.I)
        if not m:
            return None
        word = m.group(1)
    else:
        word = m.group(2)
    word = word.lower().rstrip("s")
    return {"lac": "lakh"}.get(word, word)


def header_dates(text, want):
    """The period-end dates in a statement's header, in column order.

    Three layouts are met: the full date over each column ("March 31, 2026"),
    numeric dates ("31-03-26"), and the month and day once over a group of
    columns with the years in a row beneath ("For the period ended September
    30, For the year ended March 31," then "2026 2025 2026 2025 2024")."""
    hits = []
    for rx, kind in ((_DATE_A, "a"), (_DATE_B, "b"), (_DATE_C, "c")):
        for m in rx.finditer(text):
            try:
                if kind == "a":
                    mon, day, year = _MONTHS[m.group(1).lower()], int(m.group(2)), int(m.group(3))
                elif kind == "b":
                    day, mon, year = int(m.group(1)), _MONTHS[m.group(2).lower()], int(m.group(3))
                else:
                    day, mon, year = int(m.group(1)), int(m.group(2)), int(m.group(3))
                    if year < 100:
                        year += 2000
            except (KeyError, ValueError):
                continue
            if 1 <= mon <= 12 and 1 <= day <= 31 and 2000 <= year <= 2100:
                hits.append((m.start(), "%04d-%02d-%02d" % (year, mon, day)))
    hits.sort()
    out = []
    for _pos, iso in hits:
        out.append(iso)
        if len(out) >= want:
            break
    if len(out) >= want:
        return out

    # The years in a row of their own.
    for m in _YEARS_ROW.finditer(text):
        years = [int(y) for y in m.group(1).split()]
        if len(years) != want:
            continue
        md = []
        for mm in _MONTH_DAY.finditer(text[:m.start()][-600:]):
            pair = (_MONTHS[mm.group(1).lower()], int(mm.group(2)))
            if pair not in md:
                md.append(pair)
        if not md:
            continue
        if len(md) == 1:
            cols = [md[0]] * want
        else:
            # The stub periods come first; a repeat of the latest year marks
            # where the full years begin.
            split = next((k for k in range(1, want) if years[k] >= years[k - 1]), max(1, want - 3))
            cols = [md[0]] * split + [md[-1]] * (want - split)
        return ["%04d-%02d-%02d" % (y, c[0], c[1]) for y, c in zip(years, cols)]
    return out


def label_periods(dates):
    """[{end, label, annual}] for a row of period-end dates.

    The year-end is the month most of the columns end in: a prospectus shows
    three full years and at most two stub periods."""
    if not dates:
        return []
    months = [d[5:7] for d in dates]
    year_end = max(set(months), key=lambda m: (months.count(m), m == "03"))
    seen = set()
    out = []
    for d in dates:
        annual = d[5:7] == year_end and d not in seen
        seen.add(d)
        year = int(d[:4])
        if annual:
            label = "FY%02d" % (year % 100)
        else:
            mon = [k for k, v in _MONTHS.items() if v == int(d[5:7]) and len(k) == 3][0].title()
            label = "%s %d" % (mon, year)
        out.append({"end": d, "label": label, "annual": annual})
    return out


# Row labels, most specific first. The first row in a statement that matches
# is the one taken.
_ROWS = {
    "revenue": [r"^(total\s+|net\s+)?revenue from operations\b", r"^revenue from (contracts|sale)", r"^income from operations\b"],
    "total_income": [r"^total (income|incomes|revenue)\b"],
    "pat": [
        r"^(restated\s+)?(net\s+)?(profit|loss)\b.{0,24}?\bfor the\s+(period|year)",
        r"^(restated\s+)?(net\s+)?(profit|loss)\b.{0,16}?\bafter\s+tax",
        r"^(restated\s+)?(net\s+)?(profit|loss)\b.{0,16}?\bfor the",
    ],
    "equity": [r"^total equity\b(?! and)", r"^total shareholders?[’']? ?funds?\b",
               r"^equity attributable to (the )?(owners|equity holders|shareholders)", r"^net ?worth\b"],
    "assets": [r"^total assets\b"],
    "cfo": [r"^net cash (flows? )?(inflow|outflow)?\s*(generated |used |\(used\) )?.{0,40}operating activities",
            r"^net cash.{0,60}operating activities", r"^cash (flows? )?(generated )?from operating activities"],
    "eps_diluted": [r"^diluted\b", r"^earnings? per (equity )?share.{0,40}diluted"],
    "eps_basic": [r"^basic\b", r"^earnings? per (equity )?share"],
}
_ROW_RX = {k: [re.compile(p, re.I) for p in v] for k, v in _ROWS.items()}
_BORROW = re.compile(r"\bborrowings\b|^debt securities\b|^subordinated liabilit", re.I)
_NOT_PAT = re.compile(r"before|comprehensive|attributable|discontinu|associate|joint venture|per (equity )?share|minority", re.I)
_SHARE_CAPITAL = re.compile(r"^(equity\s+)?share capital\b", re.I)
_RESERVES = re.compile(r"^(reserves?\s*(and|&)\s*surplus|other equity)\b", re.I)


def table_rows(text):
    """[(label parts, [numbers])] for a statement page.

    A label can run over two or three lines with its figures on the last, or
    on a line of their own under it. The parts are the lines above the
    figures that carried none, then the label on the figures' own line; a
    reader tries the last part first and then longer joins, because the
    lines above may be a heading ("Equity", "Income") and not part of the
    label at all."""
    out, pending = [], []
    for ln in _lines(text):
        if not ln:
            continue
        label, nums = split_row(ln)
        if len(nums) >= 2:
            out.append((pending + [label], nums))
            pending = []
        elif re.match(r"^(particulars|sr\.?\s*no|note)", ln, re.I) or len(ln) > 140:
            pending = []
        else:
            pending.append(ln)
            pending = pending[-3:]
    return out


_LEAD = re.compile(
    r"^[\s\-–—•]*(?:\(?(?:[ivx]{1,5}|[IVX]{1,5}|[a-zA-Z]|\d{1,2})\)|(?:[IVX]{1,5}|[A-Z]|\d{1,2})\.)\s*")


def _strip_label(label):
    """A row label without its list marker ("IX.", "(a)", "2.", "- ") or a
    figure that the page order left in front of it."""
    s = label.strip()
    for _ in range(3):
        t = _LEAD.sub("", s, count=1)
        t = re.sub(r"^(?:%s)\s+(?=[A-Za-z])" % _NUM, "", t)
        t = re.sub(r"^[\s\-–—•]+", "", t)
        if t == s:
            break
        s = t
    return s.strip()


def label_forms(parts):
    """The readings of a row's label, shortest first.

    The lines above a row's figures are part of its label only when the
    figures' own line is a continuation: empty, or starting in lower case
    ("period/year", "operating activities (A)"). A line that starts a label
    of its own ("Interest income") does not take the heading above it
    ("Revenue from operations") as a prefix."""
    if not parts:
        return [""]
    own = _strip_label(parts[-1])
    parts = [p for p in parts[:-1] if p] + [parts[-1]]
    carries_numbers_only = not own
    forms = [own] if own else []
    if carries_numbers_only or own[:1].islower() or not own[:1].isalpha():
        for k in range(len(parts) - 2, -1, -1):
            form = _strip_label(re.sub(r"\s+", " ", " ".join(parts[k:])))
            if form and form not in forms:
                forms.append(form)
    return forms or [""]


def financials(pages, span):
    """Revenue, profit, equity, borrowings and operating cash flow by period."""
    if not span:
        return None
    a, b = span
    texts = [(i, pages[i]) for i in range(a, b)]
    blob = "\n".join(t for _i, t in texts)
    unit = unit_of(blob)

    rows = []
    for i, text in texts:
        for parts, nums in table_rows(text):
            rows.append((i, label_forms(parts), nums))
    if not rows:
        return None

    # How many columns the statements have: the count most rows carry.
    counts = {}
    for _i, _label, nums in rows:
        if 2 <= len(nums) <= 7:
            counts[len(nums)] = counts.get(len(nums), 0) + 1
    if not counts:
        return None
    ncol = max(counts, key=lambda c: (counts[c], c))
    if counts[ncol] < 6:
        return None

    def matching(rx, reject=None):
        for i, forms, nums in rows:
            if len(nums) != ncol or any(n is None for n in nums):
                continue
            for form in forms:
                if rx.search(form) and not (reject is not None and reject.search(form)):
                    yield i, form, nums
                    break

    def pick(key, reject=None):
        for rx in _ROW_RX[key]:
            for hit in matching(rx, reject):
                return hit
        return None

    picked = {}
    for key in ("revenue", "total_income", "equity", "assets", "cfo", "eps_diluted", "eps_basic"):
        picked[key] = pick(key)
    picked["pat"] = pick("pat", reject=_NOT_PAT)

    if not picked["equity"]:
        # A balance sheet with no "total equity" line: share capital plus
        # reserves is the same figure.
        cap = next(matching(_SHARE_CAPITAL), None)
        res = next(matching(_RESERVES), None)
        if cap and res and cap[0] == res[0]:
            picked["equity"] = (cap[0], "Share capital + reserves", [x + y for x, y in zip(cap[2], res[2])])

    # Borrowings are read from the balance sheet only: the cash flow
    # statement has rows with the same word that are movements, not balances.
    sheet = set()
    for key in ("equity", "assets"):
        if picked.get(key):
            sheet.update((picked[key][0], picked[key][0] + 1, picked[key][0] - 1))
    flow_from = min([picked[k][0] for k in ("pat", "revenue", "total_income") if picked.get(k)] or [10 ** 9])
    if picked.get("equity") and picked["equity"][0] < flow_from:
        sheet = {i for i in sheet if i < flow_from}
    borrow = [0.0] * ncol
    borrow_rows = 0
    for hit in matching(_BORROW, reject=re.compile(r"proceeds|repayment|interest|cost|current maturit|increase|decrease", re.I)):
        if hit[0] not in sheet:
            continue
        if re.match(r"^total borrowings", hit[1], re.I):
            borrow, borrow_rows = list(hit[2]), 1
            break
        borrow = [x + y for x, y in zip(borrow, hit[2])]
        borrow_rows += 1
        if borrow_rows >= 4:
            break

    if not picked["pat"] and not picked["revenue"] and not picked["total_income"]:
        return None

    # The periods: dates printed above the profit and loss figures.
    anchor = picked["pat"] or picked["revenue"] or picked["total_income"]
    dates = header_dates(pages[anchor[0]], ncol)
    if len(dates) < ncol:
        for i, text in texts:
            dates = header_dates(text, ncol)
            if len(dates) >= ncol:
                break
    periods = label_periods(dates) if len(dates) == ncol else \
        [{"end": None, "label": "Period %d" % (k + 1), "annual": None} for k in range(ncol)]

    out = {"unit": unit, "to_crore": UNIT_TO_CRORE.get(unit), "periods": periods, "rows": {}, "pages": {}}
    for key, hit in picked.items():
        if hit:
            out["rows"][key] = hit[2]
            out["pages"][key] = pages_printed(pages, hit[0])
    if borrow_rows:
        out["rows"]["borrowings"] = borrow
    return out


# ───────────────────────────── the rest ───────────────────────────────────

def promoters(pages):
    """The promoters, from the cover page."""
    stop = (r"(?:DETAILS OF|TYPE\b|THE (?:OFFER|ISSUE)\b|INITIAL PUBLIC|PUBLIC (?:OFFER|ISSUE)|RISKS? IN RELATION|"
            r"OUR COMPANY|For (?:further )?details)")
    for i in range(min(3, len(pages))):
        text = re.sub(r"\s+", " ", pages[i])
        m = re.search(r"(?i:(?:the\s+)?promoters?\s+of\s+(?:our|the)\s+company)\s*(?i:are|is)?\s*:?\s*(.{3,400}?)\s*" + stop, text)
        if not m:
            m = re.search(r"(?i:our\s+promoters?)\s*:\s*(.{3,400}?)\s*" + stop, text)
        if m:
            raw = m.group(1).strip(" .:")
            names = [n.strip(" .,") for n in re.split(r",|\bAND\b|\band\b|;", raw) if n.strip(" .,")]
            names = [_clean(n).title() if n.isupper() else _clean(n) for n in names if 2 < len(n) < 90]
            if names:
                return names[:8]
    return None


def founded(pages):
    """The year the company was incorporated, from its Corporate Identity
    Number (the four digits after the state code)."""
    for i in range(min(3, len(pages))):
        m = re.search(r"\b[UL]\d{5}[A-Z]{2}(\d{4})(?:PLC|PTC|FLC|GOI|ULL|OPC|NPL)\d{6}\b", pages[i])
        if m:
            y = int(m.group(1))
            if 1850 <= y <= 2100:
                return y
    return None


def shares_before(pages, start, end):
    """Equity shares outstanding before the offer, from "The Offer" table."""
    for i in range(max(0, start), min(len(pages), end)):
        text = re.sub(r"\s+", " ", pages[i])
        m = re.search(r"Equity Shares outstanding (?:prior to|before) the (?:Offer|Issue)[^0-9\[]{0,160}?(\d[\d,]{5,})\s*(?:\*|\^|#)?\s*Equity Shares",
                      text, re.I)
        if m:
            v = to_number(m.group(1))
            if v and v > 10000:
                return {"shares": int(v), "page": pages_printed(pages, i)}
    return None


def peer_pe(pages, span):
    """Highest, lowest and average price-to-earnings of the listed peers,
    from "Basis for Offer Price"."""
    if not span:
        return None
    a, b = span
    text = "\n".join(pages[i] for i in range(a, min(b, a + 6)))
    m = re.search(r"(?:Industry|Peer)[^\n]{0,60}P\s*/\s*E[^\n]{0,60}\n(.{0,700})", text, re.I | re.S)
    block = m.group(1) if m else text
    out = {}
    for key, rx in (("high", r"\bHighest\b[^\d\n]{0,40}(\d[\d,]*\.?\d*)"),
                    ("low", r"\bLowest\b[^\d\n]{0,40}(\d[\d,]*\.?\d*)"),
                    ("avg", r"\b(?:Average|Industry Composite|Industry Average)\b[^\d\n]{0,40}(\d[\d,]*\.?\d*)")):
        mm = re.search(rx, block, re.I)
        if mm:
            v = to_number(mm.group(1))
            if v is not None and 0 < v < 2000:
                out[key] = v
    if "high" in out and "low" in out and out["high"] >= out["low"]:
        out["page"] = pages_printed(pages, a)
        return out
    return None


def business(pages, span):
    """The opening of "Our Business": what the company does, in its words."""
    if not span:
        return None
    a, b = span
    text = "\n".join(pages[i] for i in range(a, min(b, a + 3)))
    m = re.search(r"\n\s*(?:BUSINESS\s+)?OVERVIEW\s*\n", text, re.I)
    body = text[m.end():] if m else text
    body = re.sub(r"\n\s*\d{1,4}\s*\n", "\n", body)
    paras = re.split(r"\n\s*\n|(?<=[.])\s*\n(?=[A-Z])", body)
    picked = ""
    for para in paras:
        p = _clean(para)
        if len(p) < 120:
            continue
        if re.search(r"unless (otherwise|the context)|forward[- ]looking|should read this section|"
                     r"industry (and market )?data|commissioned|has been (derived|extracted) from|fiscal year ends", p, re.I):
            continue
        if not re.search(r"\b(We|Our Company|Our|The Company)\b (are|is|operate|were|was|have|offer|provide|manufacture|"
                         r"design|develop|specialise|specialize|engage|own)", p[:260]):
            continue
        picked = p
        break
    if not picked:
        return None
    # A sub-heading the page ran into the paragraph: "Who we are We operate…".
    lead = re.search(r"\b(We|Our Company|Our)\b", picked[:70])
    if lead and lead.start() > 0 and "." not in picked[:lead.start()]:
        picked = picked[lead.start():]
    sentences = re.split(r"(?<=[.])\s+(?=[A-Z])", picked)
    out = ""
    for s in sentences:
        if len(out) + len(s) > 520 and out:
            break
        out = (out + " " + s).strip()
    if len(out) > 640:
        out = out[:640].rsplit(" ", 1)[0] + "…"
    return {"text": out, "page": pages_printed(pages, a)}


def objects(pages, span):
    """What the money raised is for: the rows of the utilisation table."""
    if not span:
        return None
    a, b = span
    for i in range(a, min(b, a + 4)):
        text = pages[i]
        best = None
        for m in re.finditer(r"utili[sz]ation of (the )?net proceeds|requirement of funds", text, re.I):
            head = re.search(r"\n\s*(?:S(?:r|l)?\.?\s*No\.?\s+)?Particulars\b[^\n]*\n", text[m.end():m.end() + 500])
            if head:
                best = m.end() + head.end()
                unit = unit_of(text[m.start():best + 200])
                break
        if best is None:
            continue
        rows, label = [], []
        for ln in _lines(text[best:best + 2600]):
            if not ln or re.match(r"^\(?\s*(?:in\s+)?(?:₹|Rs)", ln) or re.match(r"^\(?(estimated )?amount", ln, re.I):
                continue
            if re.match(r"^\(\d\)|^\*|^#|^note", ln, re.I) and not label:
                break
            lab, nums = split_row(ln)
            cell = bool(nums) or bool(re.search(r"\[●\]\s*$", ln))
            if lab:
                label.append(lab)
            if not cell:
                if len(" ".join(label)) > 420:
                    break
                continue
            what = re.sub(r"\s+", " ", " ".join(label))
            if not rows and re.search(r"\b1\.\s+[A-Z]", what):
                # Column headings that ran into the first row.
                what = what[re.search(r"\b1\.\s+[A-Z]", what).start():]
            what = re.sub(r"^(?:(?:%s|\[●\]|-)\s+)+" % _NUM, "", what)
            what = _strip_label(what)
            what = re.sub(r"\s*\(\d\)|\*+|#|\^|\s*\[●\]", "", what).strip(" :-")
            label = []
            if re.match(r"^(total|net proceeds|gross proceeds)", what, re.I):
                break
            if len(what.split()) < 2:
                continue
            amount = next((n for n in reversed(nums) if n is not None and n > 0), None)
            if len(what) > 200:
                what = what[:200].rsplit(" ", 1)[0] + "…"
            rows.append({"what": _clean(what), "amount": amount})
            if len(rows) >= 8:
                break
        if rows:
            return {"rows": rows, "unit": unit, "to_crore": UNIT_TO_CRORE.get(unit),
                    "page": pages_printed(pages, i)}
    return None


def read(pages):
    """Everything this module can read from a prospectus. Never raises."""
    out = {"version": VERSION, "pages": len(pages), "parts": []}
    try:
        where = locate(pages)
    except Exception:
        where = {}
    for key, fn, args in (
        ("promoters", promoters, ()),
        ("founded", founded, ()),
        ("risks", risks, (where.get("risks"),)),
        ("financials", financials, (where.get("financials"),)),
        ("shares_before", shares_before, ((where.get("risks") or (0, 0))[1],
                                          (where.get("financials") or (0, 0))[0] + 1)),
        ("peer_pe", peer_pe, (where.get("basis"),)),
        ("business", business, (where.get("business"),)),
        ("objects", objects, (where.get("objects"),)),
    ):
        try:
            value = fn(pages, *args)
        except Exception:
            value = None
        out[key] = value
        if value:
            out["parts"].append(key)
    out["engine"] = getattr(pages, "engine", None)
    out["read_pages"] = pages.read_count()
    out["ok"] = bool(out.get("risks") or out.get("financials"))
    return out
