"""
Order values, against the ways an amount is actually written.

What the readers did before these tests: "Rs. 3.75 Crs" had no value at all,
"Rs 2.5 lakh crore" was read as 0.03 crore and called confident, "Rs 45 Crore
50 Lakh" lost its lakhs, an order in euros, pounds or dirhams was listed as
"value not disclosed", and a dollar order was one figure on the Order wins
page (93.5 to the dollar) and another in the post drafted for it (87).
"""
import pytest

import social_posts as S
import wow_orders as W


# ---------------------------------------------------------------------------
# Rupees, in every unit a filing uses
# ---------------------------------------------------------------------------

RUPEES = [
    ("Order worth Rs. 3.75 Crs received from the customer", 3.75),
    ("Order worth Rs 3.75 Cr. received from the customer", 3.75),
    ("Order worth Rs.3.75 crs", 3.75),
    ("Order worth INR 12 Crs.", 12.0),
    ("Order worth ₹ 450 crore", 450.0),
    ("Order worth Rs 1,250 crores", 1250.0),
    ("Order worth Rs 45 Crore 50 Lakh", 45.5),
    ("Order worth Rs. 45 Crores and 50 Lakhs", 45.5),
    ("Order worth Rs 12 crore 35 lacs", 12.35),
    ("Order worth Rs 75 thousand crore", 75000.0),
    ("Order worth Rs 80 lakh", 0.8),
    ("Order worth Rs. 95.5 Lakhs", 0.955),
    ("Order worth Rs 2,500 million", 250.0),
    ("Order worth INR 1.2 billion", 120.0),
]


@pytest.mark.parametrize("text,want", RUPEES)
def test_the_post_reader_reads_the_rupee_amount(text, want):
    assert S.extract_money_cr(text) == pytest.approx(want)


@pytest.mark.parametrize("text,want", RUPEES)
def test_the_order_reader_reads_the_same_rupee_amount(text, want):
    out = W.order_value_cr(text)
    assert out is not None, text
    assert out["value_cr"] == pytest.approx(want, abs=0.006)
    assert out["currency_converted"] is False


def test_a_lakh_crore_is_a_hundred_thousand_crore_not_a_lakh():
    assert S.extract_money_cr("an outlay of Rs 2.5 lakh crore") == pytest.approx(250000.0)
    assert S.extract_money_cr("an outlay of 2.5 lakh crore") == pytest.approx(250000.0)
    assert S.extract_money_cr("an outlay of Rs 3 lakhs crores") == pytest.approx(300000.0)


def test_a_lakh_crore_figure_is_never_read_as_the_value_of_one_order():
    # It used to be read as 0.03 crore and called confident. It is the size of
    # a scheme or a market: the order reader leaves it alone.
    assert W.order_value_cr("Order worth Rs 2.5 lakh crore") is None
    out = W.order_value_cr("has received an order worth Rs 450 crore under the "
                           "Government's Rs 3 lakh crore distribution scheme.")
    assert out["value_cr"] == pytest.approx(450.0)


def test_lakhs_of_shares_are_not_added_to_the_crores():
    assert S.extract_money_cr("Rs 45 crore and 50 lakh equity shares") == pytest.approx(45.0)
    assert S.extract_money_cr("Rs 45 crore, 50 lakh shares") == pytest.approx(45.0)


# ---------------------------------------------------------------------------
# Other currencies, at one table of assumed rates
# ---------------------------------------------------------------------------

USD, EUR, GBP, AED = (W.FX_INR[c] for c in ("USD", "EUR", "GBP", "AED"))

FOREIGN = [
    ("Contract value of USD 2,500,000 for the supply", 0.25 * USD, "USD"),
    ("Contract value of US$ 2,500,000.00 for the supply", 0.25 * USD, "USD"),
    ("Contract value of $2.5 million for the supply", 0.25 * USD, "USD"),
    ("Contract value of $2.5 billion for the supply", 250.0 * USD, "USD"),
    ("Contract value of USD 25 mn for the supply", 2.5 * USD, "USD"),
    ("Contract value of US Dollars 25 million for the supply", 2.5 * USD, "USD"),
    ("Contract value of 25 million USD for the supply", 2.5 * USD, "USD"),
    ("Contract value of EUR 12 million for the supply", 1.2 * EUR, "EUR"),
    ("Contract value of Euro 12.5 Mn for the supply", 1.25 * EUR, "EUR"),
    ("Contract value of € 4,750,000 for the supply", 0.475 * EUR, "EUR"),
    ("Contract value of 12 million euros for the supply", 1.2 * EUR, "EUR"),
    ("Contract value of GBP 3.2 million for the supply", 0.32 * GBP, "GBP"),
    ("Contract value of £3.2 million for the supply", 0.32 * GBP, "GBP"),
    ("Contract value of AED 45 million for the supply", 4.5 * AED, "AED"),
    ("Contract value of AED 18,360,000 for the supply", 1.836 * AED, "AED"),
]


@pytest.mark.parametrize("text,want,cur", FOREIGN)
def test_the_post_reader_converts_at_the_shared_rate(text, want, cur):
    assert S.extract_money_cr(text) == pytest.approx(want)


@pytest.mark.parametrize("text,want,cur", FOREIGN)
def test_the_order_reader_converts_at_the_same_rate_and_says_so(text, want, cur):
    out = W.order_value_cr(text)
    assert out is not None, text
    assert out["value_cr"] == pytest.approx(want, abs=0.006)
    assert out["currency_converted"] is True
    assert out["fx_rate"] == W.FX_INR[cur]
    assert out["fx_currency"] == cur


def test_one_dollar_order_is_one_value_in_both_readers():
    text = "The total value of the Letter of Award is USD 3.7 million exclusive of GST."
    assert S.extract_money_cr(text) == pytest.approx(W.order_value_cr(text)["value_cr"], abs=0.006)
    assert S.FX_INR is W.FX_INR and W.USD_INR == W.FX_INR["USD"]


def test_a_rupee_order_names_no_currency():
    out = W.order_value_cr("Order worth Rs 450 crore")
    assert out["fx_rate"] is None and out["fx_currency"] is None


@pytest.mark.parametrize("text", [
    "Contract value of S$ 5 million for the supply",       # Singapore dollars
    "Contract value of A$5 million for the supply",        # Australian dollars
    "Contract value of HK$ 40 million for the supply",
    "a fee of USD 2,500 per day",                          # a rate, not an order
    "an amateur 5 million strong audience",                # not "eur 5 million"
])
def test_what_is_not_a_known_currency_amount_is_not_converted(text):
    assert S.extract_money_cr(text) is None
    assert W.order_value_cr(text) is None


def test_a_rate_set_in_the_environment_is_used_and_a_bad_one_is_not(monkeypatch):
    monkeypatch.setenv("ALTAHA_USDINR", "95.25")
    assert W._rate(("ALTAHA_USDINR", "WOW_USD_INR"), 93.5) == 95.25
    monkeypatch.setenv("ALTAHA_USDINR", "ninety")
    monkeypatch.setenv("WOW_USD_INR", "94")
    assert W._rate(("ALTAHA_USDINR", "WOW_USD_INR"), 93.5) == 94.0
    monkeypatch.setenv("WOW_USD_INR", "-1")
    assert W._rate(("ALTAHA_USDINR", "WOW_USD_INR"), 93.5) == 93.5


def test_the_currency_travels_with_the_row_and_into_the_ledger_detail():
    row = W.read_filing({"symbol": "ABC", "company": "ABC Ltd", "headline": "Order",
                         "at": "2026-12-01T10:00:00+05:30", "pdf": None},
                        "The contract value is EUR 12 million, to be executed in 12 months.")
    assert row["currency_converted"] is True and row["fx_currency"] == "EUR"
    assert '"fx_currency":"EUR"' in W._detail(row)
    plain = W.read_filing({"symbol": "ABC", "company": "ABC Ltd", "headline": "Order",
                           "at": "2026-12-01T10:00:00+05:30", "pdf": None},
                          "The contract value is Rs 12 crore.")
    assert plain["fx_currency"] is None
