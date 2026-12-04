"""CAS PDF import: the limits that keep a crafted file from taking the server
down, and the rules for which number on a statement is the quantity.

No network: the ISIN lookups are replaced with fixed tables, and every PDF is
built here in memory with pypdf."""
import io
import subprocess
import time
import zlib

import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, EncodedStreamObject, NameObject

import wealth as W
import wealth_cas as WC

EQ = {"INE467B01029": "TCS", "INE002A01018": "RELIANCE"}
MF = {"INF179K01XQ0": {"symbol": "MF:118989", "name": "HDFC Mid Cap Fund - Direct Growth", "nav": 150.0},
      "INF200K01RJ1": {"symbol": "MF:119598", "name": "SBI Blue Chip Fund - Direct Growth", "nav": 80.0}}

CAS = ["Consolidated Account Statement",
       "Statement as on 30-Nov-2026",
       "Investor Name: Rohan Verma",
       "Demat Equity Holdings",
       "INE467B01029  TATA CONSULTANCY SERVICES LTD   25   3,500.00   87,500.00"]


def _page(w, stream):
    page = w.add_blank_page(width=595, height=842)
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
                             NameObject("/BaseFont"): NameObject("/Helvetica")})
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): w._add_object(font)})})
    page[NameObject("/Contents")] = w._add_object(stream)


def _text_pdf(lines, password=None, pages=1, algorithm=None):
    w = PdfWriter()
    for _ in range(pages):
        ops = ["BT /F1 9 Tf 40 800 Td 11 TL"]
        for ln in lines:
            ops.append("(%s) Tj T*" % ln.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)"))
        ops.append("ET")
        st = DecodedStreamObject()
        st.set_data("\n".join(ops).encode("latin-1"))
        _page(w, st)
    if password:
        w.encrypt(password, algorithm=algorithm) if algorithm else w.encrypt(password)
    buf = io.BytesIO()
    w.write(buf)
    return buf.getvalue()


def _bomb_pdf(mb, pages=1):
    """A small file whose page stream inflates to `mb` megabytes."""
    co = zlib.compressobj(9)
    chunk = b"BT /F1 9 Tf (A) Tj ET\n" * 50000
    out, n = [], 0
    while n < mb * 1024 * 1024:
        out.append(co.compress(chunk))
        n += len(chunk)
    out.append(co.flush())
    comp = b"".join(out)
    w = PdfWriter()
    for _ in range(pages):
        st = EncodedStreamObject()
        st[NameObject("/Filter")] = NameObject("/FlateDecode")
        st._data = comp
        _page(w, st)
    buf = io.BytesIO()
    w.write(buf)
    return buf.getvalue()


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    monkeypatch.setattr(W, "isin_symbols", lambda isins: {"map": {c: EQ[c] for c in isins if c in EQ}, "missing": []})
    import wealth_mf
    monkeypatch.setattr(wealth_mf, "isin_lookup", lambda isins: {c: MF[c] for c in isins if c in MF})


# ── 1. Reading the PDF: a hard ceiling on memory and time ───────────────────
def test_an_ordinary_cas_pdf_still_imports():
    out = WC.parse_cas_pdf(_text_pdf(CAS))
    assert out["as_of"] == "2026-11-30" and out["holder_name"] == "Rohan Verma"
    assert out["summary"]["pages"] == 1 and len(out["rows"]) == 1
    r = out["rows"][0]
    assert (r["symbol"], r["qty"], r["close"], r["value"]) == ("TCS", 25.0, 3500.0, 87500.0)


def test_a_pdf_that_inflates_to_tens_of_megabytes_is_refused_quickly():
    bomb = _bomb_pdf(60)
    assert len(bomb) < 400_000                      # well under the 8 MB upload limit
    t0 = time.time()
    with pytest.raises(ValueError) as e:
        WC.parse_cas_pdf(bomb)
    assert str(e.value) == WC._TOO_BIG
    assert time.time() - t0 < WC.READ_TIMEOUT + 5


def test_many_inflating_pages_are_refused_too():
    bomb = _bomb_pdf(20, pages=40)
    assert len(bomb) < WC.MAX_PDF_BYTES
    with pytest.raises(ValueError) as e:
        WC.parse_cas_pdf(bomb)
    assert str(e.value) == WC._TOO_BIG


def test_a_reader_that_runs_out_of_time_is_stopped(monkeypatch):
    monkeypatch.setattr(WC, "READ_TIMEOUT", 0.001)
    with pytest.raises(ValueError) as e:
        WC.parse_cas_pdf(_text_pdf(CAS))
    assert str(e.value) == WC._TOO_BIG


def test_the_pdf_is_read_in_a_child_and_the_password_is_not_on_its_command_line(monkeypatch):
    seen = {}
    real = subprocess.run

    def spy(args, **kw):
        seen["args"], seen["kw"] = list(args), kw
        return real(args, **kw)
    monkeypatch.setattr(WC.subprocess, "run", spy)
    out = WC.parse_cas_pdf(_text_pdf(CAS, password="ABCDE1234F"), "ABCDE1234F")
    assert out["rows"][0]["symbol"] == "TCS"
    assert "--extract-text" in seen["args"]
    assert not any("ABCDE1234F" in str(a) for a in seen["args"])
    assert seen["kw"].get("timeout") == WC.READ_TIMEOUT
    assert "env" not in seen["kw"] or "ABCDE1234F" not in str(seen["kw"]["env"])


@pytest.mark.parametrize("algorithm", [None, "AES-256"])
def test_password_protected_statements_keep_working(algorithm):
    pdf = _text_pdf(CAS, password="ABCDE1234F", algorithm=algorithm)
    with pytest.raises(ValueError, match="password-protected"):
        WC.parse_cas_pdf(pdf)
    with pytest.raises(ValueError, match="Wrong PDF password"):
        WC.parse_cas_pdf(pdf, "nope")
    # a PAN typed in lower case is still tried in upper case
    assert WC.parse_cas_pdf(pdf, "abcde1234f")["rows"][0]["qty"] == 25.0


def test_the_older_refusals_read_the_same():
    with pytest.raises(ValueError, match=r"has 151 pages \(limit 150\)"):
        WC.parse_cas_pdf(_text_pdf(CAS[:2], pages=151))
    with pytest.raises(ValueError, match="does not look like a PDF"):
        WC.parse_cas_pdf(b"PK\x03\x04 not a pdf at all")
    with pytest.raises(ValueError, match="larger than 8 MB"):
        WC.parse_cas_pdf(b"%PDF-1.7\n" + b"0" * (WC.MAX_PDF_BYTES + 1))
    with pytest.raises(ValueError, match="Could not open this PDF"):
        WC.parse_cas_pdf(b"%PDF-1.7\nthis is not really a pdf\n")
    with pytest.raises(ValueError, match="Could not read any text"):
        WC.parse_cas_pdf(_text_pdf([]))


def test_a_statement_of_nothing_but_isins_is_cut_off(monkeypatch):
    monkeypatch.setattr(WC, "MAX_ISIN_HITS", 50)
    calls = {"n": 0}
    real = WC._infer_qty_price_val

    def counting(nums, hint_nav=None):
        calls["n"] += 1
        return real(nums, hint_nav=hint_nav)
    monkeypatch.setattr(WC, "_infer_qty_price_val", counting)
    text = "Statement as on 30-Nov-2026\n" + "\n".join("INE467B01029 1 2 3 4 5 6 7 8 9 10" for _ in range(5000))
    WC.parse_cas_text(text, isin_eq_map={}, isin_mf_map={})
    assert calls["n"] <= 2 * 52
