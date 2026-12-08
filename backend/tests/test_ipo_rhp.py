"""
Reading a Red Herring Prospectus (ipo_rhp.py).

The prospectus here is made up: a small weaver's SME issue, set out the way a
real one is — a contents page with printed page numbers, the risk factors
two pages further into the file than the contents says, statements in lakh,
a numbered list inside a risk, a table inside another. No PDF and no network.
"""
import pytest

import ipo_rhp as R


def book():
    pages = [""] * 60
    pages[0] = ("RED HERRING PROSPECTUS\nDated December 1, 2026\nSAMPLE LOOMS LIMITED\n"
                "Corporate Identity Number: U17110GJ2011PLC064321\n"
                "OUR PROMOTERS: ASHA MEHTA, ROHAN MEHTA AND MEHTA FAMILY TRUST\n"
                "DETAILS OF THE ISSUE\nInitial public issue of up to 60,00,000 Equity Shares\n")
    pages[22] = "\n".join([
        "THE ISSUE",
        "Issue of Equity Shares Up to 60,00,000 Equity Shares",
        "Equity Shares outstanding prior to the Issue 1,20,00,000 Equity Shares",
        "20",
    ])
    pages[1] = "\n".join([
        "TABLE OF CONTENTS",
        "SECTION I - GENERAL ...................................................... 1",
        "DEFINITIONS AND ABBREVIATIONS ............................................ 1",
        "SECTION II - RISK FACTORS ................................................ 10",
        "SECTION III - INTRODUCTION ............................................... 20",
        "THE ISSUE ................................................................ 20",
        "SUMMARY OF FINANCIAL INFORMATION ......................................... 22",
        "CAPITAL STRUCTURE ........................................................ 26",
        "OBJECTS OF THE ISSUE ..................................................... 30",
        "BASIS FOR ISSUE PRICE .................................................... 34",
        "OUR BUSINESS ............................................................. 40",
        "OUR MANAGEMENT ........................................................... 46",
        "FINANCIAL INFORMATION .................................................... 50",
    ])
    # Printed page 10 is the 13th page of the file: an offset of 2.
    pages[12] = "\n".join([
        "SECTION II - RISK FACTORS",
        "An investment in the Equity Shares involves a high degree of risk. You should carefully consider all the",
        "information in this Red Herring Prospectus before making an investment.",
        "INTERNAL RISK FACTORS",
        "1. We incurred a restated loss in Fiscal 2024 and we may not be able to sustain profitability in the future.",
        "We reported a loss after tax of ₹ 41.20 lakh in Fiscal 2024. The reasons were:",
        "1. higher yarn prices during the year; and",
        "2. a fire at our Surat unit.",
        "2. Our top five customers contributed 71.40% of our revenue from operations in Fiscal 2026 and the loss of any of them could adversely affect our business.",
        "We do not have long term contracts with these customers.",
        "10",
    ])
    pages[13] = "\n".join([
        "3. Our Company, Promoters and Directors are parties to certain legal proceedings and any adverse outcome may affect our reputation and financial condition.",
        "A summary of the outstanding litigation is set out below.",
        "Sr. Particulars Number of cases Amount",
        "1. Tax proceedings 3 12.40",
        "2. Civil proceedings 1 4.00",
        "4.We have experienced negative cash flows from operating activities in the past and may continue to do so.",
        "5. Our manufacturing unit is located in the state of Gujarat, which exposes us to regional risks that could affect our operations.",
        "6. We require certain approvals and licences in the ordinary course of business and the failure to obtain them may adversely affect us.",
        "11",
    ])
    pages[14] = "\n".join([
        "7. We have certain contingent liabilities which, if they materialise, could adversely affect our financial condition.",
        "EXTERNAL RISK FACTORS",
        "8. Changes in the taxation laws of India could adversely affect our business, prospects and results of operations.",
        "9. A slowdown in economic growth in India could cause our business to suffer and may reduce demand for our products.",
        "12",
    ])
    head = "Particulars As at June 30, 2026 As at March 31, 2026 As at March 31, 2025 As at March 31, 2024"
    pages[24] = "\n".join([
        "SUMMARY OF FINANCIAL INFORMATION",
        "RESTATED STATEMENT OF ASSETS AND LIABILITIES",
        "(₹ in lakhs)",
        head,
        "EQUITY AND LIABILITIES",
        "Share capital 1,200.00 1,200.00 400.00 400.00",
        "Reserves and surplus 2,310.50 2,105.25 1,480.75 1,120.30",
        "Total equity 3,510.50 3,305.25 1,880.75 1,520.30",
        "Long-term borrowings 640.00 700.00 820.00 910.00",
        "Short-term borrowings 410.25 380.50 450.00 505.75",
        "Trade payables 905.10 870.40 760.20 640.80",
        "Total equity and liabilities 6,120.85 5,910.15 4,480.95 4,010.85",
        "ASSETS",
        "Property, plant and equipment 2,240.60 2,180.30 1,960.40 1,810.25",
        "Inventories 1,405.20 1,360.75 1,050.10 980.60",
        "Trade receivables 1,720.05 1,650.10 1,120.45 940.00",
        "Cash and cash equivalents 755.00 719.00 350.00 280.00",
        "Total assets 6,120.85 5,910.15 4,480.95 4,010.85",
        "22",
    ])
    head2 = ("Particulars For the three months ended June 30, 2026 For the year ended March 31, 2026 "
             "For the year ended March 31, 2025 For the year ended March 31, 2024")
    pages[25] = "\n".join([
        "RESTATED STATEMENT OF PROFIT AND LOSS",
        "(₹ in lakhs)",
        head2,
        "Revenue from operations 2,480.40 9,120.60 7,015.80 5,640.25",
        "Other income 20.10 64.30 41.20 38.75",
        "Total income 2,500.50 9,184.90 7,057.00 5,679.00",
        "Cost of materials consumed 1,610.20 5,980.40 4,720.10 3,990.60",
        "Employee benefits expense 240.30 880.25 760.40 690.10",
        "Finance costs 28.40 118.60 132.50 140.20",
        "Total expenses 2,215.10 8,310.75 6,720.40 5,731.90",
        "Profit before tax 285.40 874.15 336.60 (52.90)",
        "Tax expense 80.15 249.65 96.15 (11.70)",
        "Profit/(loss) for the period/year 205.25 624.50 240.45 (41.20)",
        "Earnings per equity share (basic) 1.71 5.20 2.00 (0.34)",
        "Earnings per equity share (diluted) 1.71 5.20 2.00 (0.34)",
        "23",
    ])
    pages[26] = "\n".join([
        "RESTATED STATEMENT OF CASH FLOWS",
        "(₹ in lakhs)",
        head2,
        "Net cash generated from/(used in) operating activities 96.40 512.30 (84.60) 210.75",
        "Net cash used in investing activities (60.20) (310.40) (240.10) (180.30)",
        "Net cash generated from/(used in) financing activities (0.20) 167.10 394.70 (20.45)",
        "24",
    ])
    pages[28] = "\n".join([
        "CAPITAL STRUCTURE",
        "Particulars Aggregate nominal value Aggregate value at Issue Price",
        "ISSUED, SUBSCRIBED AND PAID-UP SHARE CAPITAL BEFORE THE ISSUE",
        "1,20,00,000 Equity Shares of face value of ₹10 each 1,200.00 -",
        "26",
    ])
    pages[32] = "\n".join([
        "OBJECTS OF THE ISSUE",
        "Utilisation of the Net Proceeds",
        "The Net Proceeds are proposed to be used as set out below:",
        "(₹ in lakhs)",
        "Sr. No. Particulars Estimated amount",
        "1. Funding capital expenditure for 48 new looms at our Surat unit 1,850.00",
        "2. Repayment of certain borrowings availed by our Company 600.00",
        "3. General corporate purposes [●]",
        "30",
    ])
    pages[36] = "\n".join([
        "BASIS FOR ISSUE PRICE",
        "Industry Peer Group P/E ratio",
        "Particulars P/E ratio",
        "Highest 31.40",
        "Lowest 14.20",
        "Average 22.80",
        "34",
    ])
    pages[42] = "\n".join([
        "OUR BUSINESS",
        "OVERVIEW",
        "We are a manufacturer of woven technical fabrics used in conveyor belts, filtration and protective "
        "clothing. We operate one manufacturing unit at Surat with 112 looms and sell to 140 customers across "
        "nine states of India. Our products are made to order and we supply both domestic belt makers and exporters.",
        "40",
    ])
    return pages


@pytest.fixture(scope="module")
def pages():
    return R.from_list(book())


@pytest.fixture(scope="module")
def reading(pages):
    return R.read(pages)


# ── finding the parts ──────────────────────────────────────────────────────

def test_contents_page_is_read_in_order(pages):
    entries = R.toc(pages)
    titles = [t for t, _p in entries]
    assert ("OBJECTS OF THE ISSUE", 30) in entries
    assert any("RISK FACTORS" in t for t in titles)
    assert [p for _t, p in entries] == sorted(p for _t, p in entries)


def test_contents_without_leader_dots():
    lines = ["CONTENTS", "GENERAL 1", "DEFINITIONS AND ABBREVIATIONS 2", "RISK FACTORS 24", "THE ISSUE 50",
             "SUMMARY OF FINANCIAL INFORMATION 52", "CAPITAL STRUCTURE 60", "OBJECTS OF THE ISSUE 78",
             "BASIS FOR ISSUE PRICE 90", "OUR BUSINESS 110", "OUR MANAGEMENT 140"]
    entries = R.toc(R.from_list(["cover", "\n".join(lines)]))
    assert ("RISK FACTORS", 24) in entries and ("OUR BUSINESS", 110) in entries


def test_printed_page_numbers_are_matched_to_the_file(pages):
    where = R.locate(pages)
    assert where["offset"] == 2
    assert where["risks"] == (12, 22)
    assert where["financials"][0] == 24
    assert where["objects"][0] == 32
    assert where["basis"][0] == 36
    assert where["business"][0] == 42


def test_a_file_that_is_not_a_prospectus_reads_as_nothing():
    d = R.read(R.from_list(["Annual report", "Chairman's letter", "Thank you"]))
    assert d["ok"] is False and d["parts"] == [] and d["risks"] is None


# ── risk factors ───────────────────────────────────────────────────────────

def test_every_numbered_risk_is_found_once(reading):
    r = reading["risks"]
    assert (r["count"], r["internal"], r["external"]) == (9, 7, 2)
    assert [x["n"] for x in r["all"]] == list(range(1, 10))


def test_a_list_inside_a_risk_is_not_the_next_risk(reading):
    two = reading["risks"]["all"][1]
    assert two["title"].startswith("Our top five customers")
    assert "fire" not in two["title"]


def test_a_table_inside_a_risk_is_not_a_risk(reading):
    titles = " ".join(x["title"] for x in reading["risks"]["all"])
    assert "Tax proceedings" not in titles and "Civil proceedings" not in titles


def test_a_heading_set_without_a_space_is_still_read(reading):
    four = reading["risks"]["all"][3]
    assert four["title"].startswith("We have experienced negative cash flows")
    assert four["tags"] == ["cashflow"]


def test_risks_carry_their_page_and_what_they_are_about(reading):
    by = {x["n"]: x for x in reading["risks"]["all"]}
    assert (by[1]["page"], by[1]["pdf_page"]) == (10, 13)
    assert by[3]["page"] == 11 and by[7]["page"] == 12
    assert by[1]["tags"] == ["losses"]
    assert by[2]["tags"] == ["customers"]
    assert by[3]["tags"] == ["litigation"]
    assert by[7]["tags"] == ["contingent"]
    assert by[8]["external"] and by[9]["external"] and not by[7]["external"]


def test_flags_count_only_the_companys_own_risks(reading):
    flags = {f["key"]: f for f in reading["risks"]["flags"]}
    assert flags["losses"]["serious"] and flags["losses"]["first"] == 1
    assert flags["customers"]["risks"] == [2]
    assert flags["geography"]["serious"] is False
    # Risk 9 is an external one: what it mentions is not a flag on the company.
    assert "capacity" not in flags
    assert reading["risks"]["top"][0]["n"] == 1 and len(reading["risks"]["top"]) == 7


def test_too_few_risks_is_not_a_risk_section():
    page = "\n".join(["RISK FACTORS", "1. We may not be able to sustain our growth and this could adversely affect us.",
                      "2. Our customers may leave us, which could adversely affect our results of operations."])
    assert R.risks(R.from_list([page]), (0, 1)) is None


def test_risk_tags_read_a_heading():
    assert R.risk_tags("Our Promoters have pledged their Equity Shares with lenders.") == ["promoter"]
    assert "debt" in R.risk_tags("Our financing agreements contain restrictive covenants.")
    assert "audit" in R.risk_tags("There have been delays in filing of certain statutory returns in the past.")
    assert R.risk_tags("The weather may change.") == []


# ── the statements ─────────────────────────────────────────────────────────

def test_statements_with_their_unit_and_periods(reading):
    f = reading["financials"]
    assert f["unit"] == "lakh" and f["to_crore"] == 0.01
    assert [p["label"] for p in f["periods"]] == ["Jun 2026", "FY26", "FY25", "FY24"]
    assert [p["annual"] for p in f["periods"]] == [False, True, True, True]
    rows = f["rows"]
    assert rows["revenue"] == [2480.4, 9120.6, 7015.8, 5640.25]
    assert rows["pat"] == [205.25, 624.5, 240.45, -41.2]          # brackets are a loss
    assert rows["equity"] == [3510.5, 3305.25, 1880.75, 1520.3]
    assert rows["cfo"] == [96.4, 512.3, -84.6, 210.75]
    assert rows["eps_diluted"] == [1.71, 5.2, 2.0, -0.34]
    # Long-term and short-term borrowings, from the balance sheet only: the
    # cash-flow statement's "borrowings" lines are movements, not what is owed.
    assert rows["borrowings"] == [1050.25, 1080.5, 1270.0, 1415.75]
    assert f["pages"]["revenue"] == 23 and f["pages"]["equity"] == 22


def test_units():
    assert R.unit_of("(₹ in lakhs)") == "lakh"
    assert R.unit_of("(All amounts in ₹ million, unless otherwise stated)") == "million"
    assert R.unit_of("(Rs. in crores)") == "crore"
    assert R.unit_of("no unit here") is None


def test_numbers_in_a_statement():
    assert R.to_number("1,82,66,285") == 18266285
    assert R.to_number("(52.90)") == -52.9
    assert R.to_number("4.91*") == 4.91
    assert R.to_number("-") == 0.0                 # a dash in a statement is nil
    assert R.to_number("Total") is None
    label, nums = R.split_row("Profit before tax 285.40 874.15 336.60 (52.90)")
    assert label == "Profit before tax" and nums == [285.4, 874.15, 336.6, -52.9]


def test_column_dates_in_the_layouts_prospectuses_use():
    long = "Particulars As at June 30, 2026 As at March 31, 2026 As at March 31, 2025 As at March 31, 2024"
    assert R.header_dates(long, 4) == ["2026-06-30", "2026-03-31", "2025-03-31", "2024-03-31"]
    short = "Particulars 30-09-26 31-03-26 31-03-25 31-03-24"
    assert R.header_dates(short, 4) == ["2026-09-30", "2026-03-31", "2025-03-31", "2024-03-31"]
    labels = [p["label"] for p in R.label_periods(["2026-09-30", "2026-03-31", "2025-03-31"])]
    assert labels == ["Sep 2026", "FY26", "FY25"]


# ── the rest ───────────────────────────────────────────────────────────────

def test_who_the_company_is(reading):
    assert reading["promoters"] == ["Asha Mehta", "Rohan Mehta", "Mehta Family Trust"]
    assert reading["founded"] == 2011
    assert reading["business"]["text"].startswith("We are a manufacturer of woven technical fabrics")
    assert reading["business"]["page"] == 40


def test_shares_before_the_issue_and_peer_multiples(reading):
    assert reading["shares_before"] == {"shares": 12000000, "page": 20}
    assert reading["peer_pe"] == {"high": 31.4, "low": 14.2, "avg": 22.8, "page": 34}


def test_what_the_money_is_for(reading):
    o = reading["objects"]
    assert o["unit"] == "lakh" and o["page"] == 30
    assert [r["amount"] for r in o["rows"]] == [1850.0, 600.0, None]
    assert o["rows"][0]["what"].startswith("Funding capital expenditure")
    assert o["rows"][2]["what"] == "General corporate purposes"


def test_reading_says_which_parts_it_found(reading):
    assert reading["ok"] is True and reading["version"] == R.VERSION
    assert set(reading["parts"]) == {"promoters", "founded", "risks", "financials", "shares_before",
                                     "peer_pe", "business", "objects"}
    # It reads the sections it needs, not the whole book.
    assert reading["read_pages"] < reading["pages"]


# ── fetching ───────────────────────────────────────────────────────────────

def test_only_the_exchanges_own_archives_are_fetched():
    assert R.allowed("https://nsearchives.nseindia.com/content/ipo/RHP_X.zip")
    assert R.allowed("https://www.bseindia.com/downloads/ipo/X.pdf")
    assert not R.allowed("http://nsearchives.nseindia.com/content/ipo/RHP_X.zip")     # not https
    assert not R.allowed("https://nsearchives.nseindia.com.evil.example/RHP_X.zip")
    assert not R.allowed("https://example.com/RHP_X.zip")
    assert not R.allowed("file:///etc/passwd")
    assert not R.allowed(None)


def test_the_prospectus_is_picked_out_of_the_archive():
    members = [("GID_SAMPLE.pdf", 9_000_000), ("RHP_SAMPLE.pdf", 7_000_000), ("Abridged Prospectus.pdf", 900_000),
               ("readme.txt", 10)]
    assert R.pick_member(members) == "RHP_SAMPLE.pdf"
    assert R.pick_member([("a.pdf", 100), ("b.pdf", 5000)]) == "b.pdf"       # no names to go by: the biggest
    assert R.pick_member([("readme.txt", 10)]) is None


def test_pages_are_read_lazily_and_within_a_budget():
    calls = []

    def get(i):
        calls.append(i)
        return "page %d\r\nwith\u00a0space" % i

    p = R.Pages(5, get, budget=2)
    assert len(p) == 5 and calls == []
    assert p[1] == "page 1\nwith space"
    assert p[1] == "page 1\nwith space" and calls == [1]      # kept, not read twice
    p[2]
    assert p[3] == ""                                          # past the budget
    assert p[99] == "" and p[-1] == ""
