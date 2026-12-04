"""
Wealth desk paste-import: a broker's "Type" column is usually not a side.

Holdings exports carry a Type column naming the instrument (Equity, EQ,
Stock, CNC, Delivery). Reading it as buy-or-sell either booked "Stock" as a
sale or, once that was stopped, refused the whole file. It is a side only
when at least one row under it actually says buy or sell.
"""
import pytest

import wealth as W


@pytest.mark.parametrize("word", ["Equity", "EQ", "Stock", "CNC", "Delivery", ""])
def test_a_type_column_naming_the_instrument_is_left_out_and_every_row_is_a_buy(word):
    rows = W.parse_import(f"Symbol,Type,Qty,Price\nTCS,{word},10,3500\nINFY,{word},5,1500")
    assert [(r["symbol"], r["kind"], r["qty"], r["price"]) for r in rows] == \
        [("TCS", "buy", 10, 3500), ("INFY", "buy", 5, 1500)]


def test_a_type_column_of_mixed_instrument_words_is_still_all_buys():
    rows = W.parse_import("Symbol\tType\tQty\tPrice\nTCS\tEquity\t10\t3500\nINFY\tStock\t5\t1500\nITC\tEQ\t1\t400")
    assert [r["kind"] for r in rows] == ["buy", "buy", "buy"]


def test_a_type_column_holding_buys_and_sells_is_the_side():
    rows = W.parse_import("Symbol,Type,Qty,Price\nTCS,Buy,10,3500\nTCS,Sell,4,3600\nINFY,,5,1500")
    assert [r["kind"] for r in rows] == ["buy", "sell", "buy"]


def test_a_type_column_with_a_side_in_one_row_refuses_an_unknown_word_in_another():
    with pytest.raises(ValueError, match="Row 2.*'Equity' is not buy or sell"):
        W.parse_import("Symbol,Type,Qty,Price\nTCS,Buy,10,3500\nINFY,Equity,5,1500")


@pytest.mark.parametrize("head", ["Side", "Action"])
def test_a_side_or_action_column_is_never_doubted(head):
    with pytest.raises(ValueError, match="Row 1.*'Stock' is not buy or sell"):
        W.parse_import(f"Symbol,{head},Qty,Price\nTCS,Stock,10,3500")
    with pytest.raises(ValueError, match="Row 2"):
        W.parse_import(f"Symbol,{head},Qty,Price\nTCS,buy,10,3500\nINFY,Equity,5,1500")
    assert W.parse_import(f"Symbol,{head},Qty,Price\nTCS,sold,10,3500")[0]["kind"] == "sell"
