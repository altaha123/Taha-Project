"""
One stock's deals: the same disclosure once, and two disclosures twice.

The day's snapshot and the history overlap on the current day, so the page
drops repeats. The key it dropped them by left out the price, so a client who
bought the same quantity twice at two prices (two blocks of the same size is
the usual case) was shown as having bought once.
"""
import deals as D


def _r(client, side, qty, price, kind="block", date="01-Sep-2026"):
    return D._row("ACME", "Acme Ltd", client, side, qty, price, date, kind)


def _page(monkeypatch, snapshot, history):
    monkeypatch.setattr(D, "today", lambda *a, **k: {"rows": snapshot})
    monkeypatch.setattr(D, "history", lambda kind="bulk", days=30, symbol=None:
                        [r for r in history if r["kind"] == kind])
    return D.for_symbol("ACME")


def test_the_same_quantity_at_two_prices_is_two_deals(monkeypatch):
    first, second = _r("BIG FUND", "BUY", 500000, 100.0), _r("BIG FUND", "BUY", 500000, 102.0)
    out = _page(monkeypatch, [first, second], [])
    assert out["count"] == 2
    assert sorted(r["price"] for r in out["rows"]) == [100.0, 102.0]
    assert out["net"]["net_cr"] == 10.1                         # both counted: 5.0 + 5.1 crore


def test_a_deal_in_both_the_snapshot_and_the_history_is_still_shown_once(monkeypatch):
    live = _r("BIG FUND", "BUY", 500000, "1,234.50")
    filed = _r("big  fund", "B", "5,00,000", 1234.5)            # the history's spelling of it
    other = _r("BIG FUND", "BUY", 500000, 1240.0)
    out = _page(monkeypatch, [live, other], [filed, other])
    assert out["count"] == 2


def test_a_price_that_differs_only_past_the_paisa_is_the_same_deal(monkeypatch):
    out = _page(monkeypatch, [_r("BIG FUND", "BUY", 500000, 100.1234)],
                [_r("BIG FUND", "BUY", 500000, 100.12)])
    assert out["count"] == 1


def test_a_row_with_no_price_does_not_break_the_page(monkeypatch):
    out = _page(monkeypatch, [_r("BIG FUND", "BUY", 500000, None)],
                [_r("BIG FUND", "BUY", 500000, None)])
    assert out["count"] == 1
