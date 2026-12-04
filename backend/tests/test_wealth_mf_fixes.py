"""
test_wealth_mf_fixes.py — AMFI's NAV feed as it is served today.

NAVAll.txt grew from six columns to eight (Plan and Option got their own) and
the parser, which read the NAV from the fifth field, took in no scheme at all.
fixtures/amfi_navall_2026-12-03.txt is a slice of the real feed of that day,
rows copied byte for byte, CRLF line ends and all.
"""
import os
import tempfile

import pytest

import wealth_mf as WMF

FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "amfi_navall_2026-12-03.txt")


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    with tempfile.TemporaryDirectory() as d:
        WMF.reset_for_tests(os.path.join(d, "amfi.json"))
        monkeypatch.setenv("AMFI_NAV_OFFLINE", "1")
        yield
        WMF.reset_for_tests(os.path.join(d, "amfi.json"))


def _feed():
    with open(FIXTURE, encoding="utf-8", newline="") as f:
        return f.read()


def test_every_row_of_the_eight_column_feed_is_read():
    schemes, by_isin = WMF.parse_nav_text(_feed())
    assert len(schemes) == 24
    r = schemes["118989"]
    assert r["nav"] == pytest.approx(231.181) and r["nav_date"] == "03-Dec-2026"
    assert r["amc"] == "HDFC Mutual Fund" and r["category"] == "Mid Cap MF"
    assert r["isin"] == "INF179K01XQ0" and by_isin["INF179K01XQ0"] == "118989"
    # An ISIN that sits only in the reinvestment column is still found.
    assert schemes["153964"]["isin"] == "" and by_isin["INF879O01308"] == "153964"


def test_the_plan_and_option_go_back_on_the_name_and_stand_alone_too():
    schemes, _ = WMF.parse_nav_text(_feed())
    assert schemes["122639"]["name"] == "Parag Parikh Flexi Cap Fund - Direct Plan - Growth"
    assert schemes["105758"]["name"] == "HDFC Mid Cap Fund - Regular Plan - Growth Option"
    assert schemes["122639"]["scheme"] == "Parag Parikh Flexi Cap Fund"
    assert (schemes["122639"]["plan"], schemes["122639"]["option"]) == ("Direct", "Growth")
    assert (schemes["153965"]["plan"], schemes["153965"]["option"]) == ("Regular", "IDCW")
    # An option column that repeats the plan does not put it on the name twice.
    assert schemes["133839"]["name"] == "PGIM India Flexi Cap Fund - Direct Plan - Growth"
    assert schemes["150181"]["name"] == "Baroda BNP Paribas Dynamic Term Fund - Direct Plan - Half Yearly IDCW Option"
    # A row AMFI gives no plan for is left as it is, and its plan is not guessed.
    assert schemes["151130"]["name"] == "HSBC Small Cap Fund"
    assert schemes["151130"]["plan"] == "" and schemes["151130"]["option"] == ""


def test_rows_parse_without_a_header_line_by_counting_from_the_end():
    body = "\n".join(_feed().splitlines()[1:])
    schemes, _ = WMF.parse_nav_text(body)
    assert len(schemes) == 24 and schemes["119568"]["nav"] == pytest.approx(465.4146)
    assert schemes["119568"]["name"] == "Aditya Birla Sun Life Liquid Fund - Direct Plan - GROWTH"

    six = "122639;INF879O01027;-;Parag Parikh Flexi Cap Fund - Direct Plan - Growth;85.1234;02-Dec-2026"
    schemes, _ = WMF.parse_nav_text(six)
    assert schemes["122639"]["nav"] == pytest.approx(85.1234) and schemes["122639"]["plan"] == "Direct"


def test_large_and_mid_cap_is_not_filed_under_mid_cap():
    schemes, _ = WMF.parse_nav_text(_feed())
    assert schemes["118834"]["category"] == "Large & Mid Cap MF"
    assert schemes["112932"]["category"] == "Large & Mid Cap MF"
    assert schemes["118989"]["category"] == "Mid Cap MF"
    assert schemes["118825"]["category"] == "Large Cap MF"
    assert WMF.classify_category("Open Ended Schemes(Equity Scheme - Large and Mid Cap Fund)") == "Large & Mid Cap MF"


def test_every_seed_code_is_the_fund_its_name_says():
    """Five seed codes pointed at other funds. Each seed in the slice must carry
    the ISIN AMFI lists for that code, and be the same scheme by name."""
    schemes, _ = WMF.parse_nav_text(_feed())
    checked = 0
    for code, seed in WMF._SEED_SCHEMES.items():
        live = schemes.get(code)
        if not live:
            continue
        checked += 1
        assert live["isin"] == seed["isin"], code
        assert WMF._plan_of(live) == WMF._plan_of(seed), code
        assert live["scheme"].split()[0].lower() == seed["name"].split()[0].lower(), code
    assert checked >= 9
    # The code once labelled "Mirae Asset Large Cap" is the Large & Midcap fund.
    assert "118834" not in WMF._SEED_SCHEMES and schemes["118834"]["scheme"] == "Mirae Asset Large & Midcap Fund"
    for wrong in ("119062", "119551", "120847", "118991"):
        assert wrong not in WMF._SEED_SCHEMES


def test_search_and_the_direct_twin_work_on_the_new_names():
    schemes, _ = WMF.parse_nav_text(_feed())
    WMF.reset_for_tests(schemes=schemes)
    hits = WMF.search("hdfc mid cap", direct_only=True)
    assert [h["symbol"] for h in hits] == ["MF:118989", "MF:118988"]
    assert hits[0]["plan"] == "Direct" and hits[0]["option"] == "Growth"
    assert WMF.search("INF179K01CR2")[0]["plan"] == "Regular"
    assert WMF.search("151130")[0]["plan"] == "Unspecified"

    twin = WMF.find_direct_counterpart("MF:105758")
    assert twin["symbol"] == "MF:118989"
    assert WMF.find_direct_counterpart("MF:100177")["symbol"] == "MF:120828"
    assert WMF.find_direct_counterpart("MF:118989") is None


def test_a_fund_with_no_known_plan_is_not_called_direct_or_regular():
    schemes, _ = WMF.parse_nav_text(_feed())
    WMF.reset_for_tests(schemes=schemes)
    assert WMF.plan_kind("MF:122639") == "Direct"
    assert WMF.plan_kind("MF:105758") == "Regular"
    assert WMF.plan_kind("MF:151130") == ""            # AMFI names no plan
    assert WMF.plan_kind("MF:999999") == ""            # not in the feed at all
    assert WMF.plan_kind("MF:999999", "Some Fund - Regular Plan - Growth") == "Regular"


def test_only_funds_plainly_taxed_like_shares_are_called_equity_taxed():
    schemes, _ = WMF.parse_nav_text(_feed())
    WMF.reset_for_tests(schemes=schemes)
    for code in ("122639", "118989", "118834", "120828", "151130", "120716"):
        assert WMF.is_equity_taxed(f"MF:{code}") is True, schemes[code]["name"]
    for code in ("119568", "100047", "129008", "150181", "153357", "118968"):
        assert WMF.is_equity_taxed(f"MF:{code}") is False, schemes[code]["name"]
    # A holding the feed does not know is judged by the label and name it carries.
    assert WMF.is_equity_taxed("MF:999999", "Flexi Cap MF", "X Flexi Cap Fund - Direct Plan - Growth") is True
    assert WMF.is_equity_taxed("MF:999999", "Debt / Liquid MF", "X Liquid Fund") is False
    assert WMF.is_equity_taxed("MF:999999", "Index / ETF MF", "X Gold ETF") is False
    assert WMF.is_equity_taxed("MF:999999", "Hybrid MF", "X Arbitrage Fund") is True
    assert WMF.is_equity_taxed("MF:999999", "Hybrid MF", "X Conservative Hybrid Fund") is False
    assert WMF.is_equity_taxed("MF:999999", "Mutual Fund", "") is False
