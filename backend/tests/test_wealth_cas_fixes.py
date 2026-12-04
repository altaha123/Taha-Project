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


def test_the_memory_ceiling_leaves_room_for_the_web_process(monkeypatch):
    # 512 MB instance, ~300 MB of it the web process: the child gets 160 by default
    monkeypatch.delenv("WEALTH_CAS_MAX_MB", raising=False)
    import importlib.util
    spec = importlib.util.spec_from_file_location("wealth_cas_default", WC.__file__)
    fresh = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fresh)
    assert fresh.READ_MAX_MB == 160


def test_a_long_statement_reads_under_the_ceiling():
    # 150 dense pages, every one read in full, inside the default ceiling
    lines = CAS[:3] + ["INF179K01XQ0 Folio No: 1234567/89 HDFC Mid Cap Fund Direct Growth Closing Unit Balance "
                       "%d.000 NAV 150.00 Market Value 15,000.00" % i for i in range(70)]
    pdf = _text_pdf(lines, pages=WC.MAX_PAGES)
    out = WC.parse_cas_pdf(pdf)
    assert out["summary"]["pages"] == WC.MAX_PAGES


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


# ── 2. Which number on the statement is the holding ─────────────────────────
def _mf(text):
    return WC.parse_cas_text("Statement as on 30-Nov-2026\n" + text, isin_eq_map=EQ, isin_mf_map=MF)


def _row(res, sym):
    return {r["symbol"]: r for r in res["rows"]}[sym]


def test_the_closing_unit_balance_is_the_holding_not_the_opening_one():
    res = _mf("""Folio No: 1234567 / 89
HDFC Mid Cap Fund - Direct Growth - ISIN: INF179K01XQ0
Opening Unit Balance: 1,000.000
05-Nov-2026 Purchase 15,000.00 150.00 100.000 1,100.000
Closing Unit Balance: 1,100.000 NAV on 30-Nov-2026: INR 150.00 Valuation on 30-Nov-2026: INR 1,65,000.00
""")
    r = _row(res, "MF:118989")
    assert r["qty"] == pytest.approx(1100.0)
    assert r["close"] == pytest.approx(150.0) and r["value"] == pytest.approx(165000.0)


def test_a_long_list_of_transactions_does_not_hide_the_closing_balance():
    txns = "\n".join("%02d-%s-2026 Systematic Investment 5,000.00 125.00 40.000 %.3f" % (5, mon, 40.0 * (i + 1))
                     for i, mon in enumerate(["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov"] * 3))
    res = _mf("Folio No: 1234567 / 89\nHDFC Mid Cap Fund - Direct Growth - ISIN: INF179K01XQ0\n"
              "Opening Unit Balance: 0.000\n" + txns + "\n"
              "Closing Unit Balance: 1,320.000 NAV on 30-Nov-2026: INR 150.00 Valuation on 30-Nov-2026: INR 1,98,000.00\n")
    assert _row(res, "MF:118989")["qty"] == pytest.approx(1320.0)


def test_a_fund_with_no_closing_balance_is_not_given_one_transactions_units():
    # Nothing here states the holding, so nothing is imported for it: a
    # missing row is seen and fixed, a wrong quantity is not.
    res = _mf("""HDFC Mid Cap Fund - Direct Growth - ISIN: INF179K01XQ0
05-Jan-2026 Purchase 15,000.00 150.00 100.000
05-Feb-2026 Purchase 15,000.00 150.00 100.000
""")
    assert not [r for r in res["rows"] if r["symbol"] == "MF:118989"]


def test_a_dated_trade_line_is_not_added_to_the_holding():
    res = _mf("""Holdings
INE467B01029  TATA CONSULTANCY SERVICES LTD   25   3,500.00   87,500.00
Transactions for the period
05-Nov-2026 INE467B01029 TATA CONSULTANCY SERVICES LTD Buy 10 3,400.00 34,000.00
""")
    assert _row(res, "TCS")["qty"] == pytest.approx(25.0)


def test_a_folio_redeemed_in_full_is_not_a_holding():
    res = _mf("""Folio No: 1234567 / 89
HDFC Mid Cap Fund - Direct Growth - ISIN: INF179K01XQ0
Opening Unit Balance: 100.000
05-Nov-2026 Redemption 15,000.00 150.00 100.000 0.000
Closing Unit Balance: 0.000 NAV on 30-Nov-2026: INR 150.00 Valuation on 30-Nov-2026: INR 0.00
""")
    assert res["rows"] == [] and res["unmatched"] == []


def test_the_same_holding_printed_on_two_pages_is_counted_once():
    row = "INE467B01029  TATA CONSULTANCY SERVICES LTD   25   3,500.00   87,500.00"
    res = _mf("DP ID: IN300123 Client ID: 12345678\nSummary of holdings\n" + row + "\nPage 2\nHoldings in detail\n" + row + "\n")
    r = _row(res, "TCS")
    assert r["qty"] == pytest.approx(25.0) and r["value"] == pytest.approx(87500.0)


def test_a_fund_in_the_summary_and_again_under_its_folio_is_counted_once():
    res = _mf("""Portfolio summary
INF179K01XQ0 HDFC Mid Cap Fund - Direct Growth 1,100.000 150.00 1,65,000.00
Folio No: 1234567 / 89
HDFC Mid Cap Fund - Direct Growth - ISIN: INF179K01XQ0
Closing Unit Balance: 1,100.000 NAV on 30-Nov-2026: INR 150.00 Total Cost Value: 1,32,000.00 Valuation on 30-Nov-2026: INR 1,65,000.00
""")
    r = _row(res, "MF:118989")
    assert r["qty"] == pytest.approx(1100.0) and r["value"] == pytest.approx(165000.0)
    # the second print carried the cost the first did not: it is kept
    assert r["avg"] == pytest.approx(120.0) and r["avg_estimated"] is False


def test_two_folios_and_two_demat_accounts_still_add_up():
    res = _mf("""Folio No: 1111111 / 11
HDFC Mid Cap Fund - Direct Growth - ISIN: INF179K01XQ0
Closing Unit Balance: 500.000 NAV on 30-Nov-2026: INR 150.00 Valuation on 30-Nov-2026: INR 75,000.00
Folio No: 2222222 / 22
HDFC Mid Cap Fund - Direct Growth - ISIN: INF179K01XQ0
Closing Unit Balance: 500.000 NAV on 30-Nov-2026: INR 150.00 Valuation on 30-Nov-2026: INR 75,000.00
DP ID: IN300123 Client ID: 11111111
INE467B01029  TATA CONSULTANCY SERVICES LTD   25   3,500.00   87,500.00
DP ID: IN300123 Client ID: 22222222
INE467B01029  TATA CONSULTANCY SERVICES LTD   25   3,500.00   87,500.00
INE002A01018  RELIANCE INDUSTRIES LTD   10   1,300.00   13,000.00
""")
    assert _row(res, "MF:118989")["qty"] == pytest.approx(1000.0)
    assert _row(res, "MF:118989")["value"] == pytest.approx(150000.0)
    # neither folio prints a cost, and none is borrowed from anywhere else
    assert _row(res, "MF:118989")["avg_estimated"] is True
    assert _row(res, "TCS")["qty"] == pytest.approx(50.0)
    assert _row(res, "RELIANCE")["qty"] == pytest.approx(10.0)


def test_one_folios_cost_is_not_given_to_the_folio_printed_before_it():
    res = _mf("""Folio No: 1111111 / 11
HDFC Mid Cap Fund - Direct Growth - ISIN: INF179K01XQ0
Closing Unit Balance: 500.000 NAV on 30-Nov-2026: INR 150.00 Valuation on 30-Nov-2026: INR 75,000.00
Folio No: 2222222 / 22
HDFC Mid Cap Fund - Direct Growth - ISIN: INF179K01XQ0
Closing Unit Balance: 300.000 NAV on 30-Nov-2026: INR 150.00 Total Cost Value: 30,000.00 Valuation on 30-Nov-2026: INR 45,000.00
""")
    r = _row(res, "MF:118989")
    assert r["qty"] == pytest.approx(800.0) and r["value"] == pytest.approx(120000.0)
    # 500 units with no cost stand at the closing price, 300 at their own Rs 100
    assert r["avg"] == pytest.approx((500 * 150.0 + 300 * 100.0) / 800)


def test_cost_is_never_made_up_from_a_number_that_is_not_labelled_cost():
    # 10 is the face value and 13,500 is nothing the parser can name: neither
    # may become the buying price. With no cost on the row the closing price
    # stands in, and the row says so.
    res = _mf("INE002A01018  RELIANCE INDUSTRIES LTD   10   50   1,300.00   65,000.00   13,500.00\n")
    r = _row(res, "RELIANCE")
    assert r["qty"] == pytest.approx(50.0) and r["close"] == pytest.approx(1300.0)
    assert r["avg"] == pytest.approx(1300.0) and r["avg_estimated"] is True


def test_a_labelled_cost_is_still_read():
    res = _mf("""Folio No: 1234567 / 89
SBI Blue Chip Fund - Direct Growth (ISIN: INF200K01RJ1)
Closing Unit Balance: 2,000.000   NAV on 30-Nov-2026: INR 80.00   Total Cost Value: 1,20,000.00   Market Value on 30-Nov-2026: INR 1,60,000.00
""")
    r = _row(res, "MF:119598")
    assert r["avg"] == pytest.approx(60.0) and r["avg_estimated"] is False
