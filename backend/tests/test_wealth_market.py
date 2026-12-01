"""
Wealth desk Insights: sectors against the news, stock ideas, losses to book.

What would go wrong quietly: a sector called "in the news" because of a
trading-window notice; last month's filing counted as this week's; an idea
for a stock the client already holds; two ideas out of three from one
sector; a client told to book a loss they do not have.
"""
import datetime as dt

import pytest

import wealth as W
import wealth_market as M

NOW = dt.datetime(2026, 11, 5, 10, 0, tzinfo=dt.timezone.utc)


def at(hours):
    return (NOW - dt.timedelta(hours=hours)).isoformat()


def book(holdings_by_client, aum=None, taxes=None):
    clients = []
    for i, hs in enumerate(holdings_by_client, 1):
        clients.append({"id": i, "name": f"Client {i}", "color": "gold", "status": "active", "phone": "",
                        "holdings": [dict(h, value=h["value"]) for h in hs], "tax": (taxes or {}).get(i, {})})
    total = aum or sum(h["value"] for hs in holdings_by_client for h in hs)
    by_sec = {}
    for hs in holdings_by_client:
        for h in hs:
            by_sec[h["sector"]] = by_sec.get(h["sector"], 0) + h["value"]
    return {"clients": clients, "totals": {"aum": total}, "as_of": "2026-11-05",
            "sectors": [{"sector": k, "value": v} for k, v in by_sec.items()]}


def h(sym, sector, value, score=60):
    return {"symbol": sym, "sector": sector, "value": value, "score": score, "name": sym}


SCAN = [{"symbol": s, "name": s, "sector": sec, "position_score": sc}
        for s, sec, sc in (("HDFCBANK", "Banks", 70), ("AXISBANK", "Banks", 90), ("KOTAKBANK", "Banks", 88),
                           ("ICICIBANK", "Banks", 87), ("NTPC", "Utilities", 82), ("TCS", "IT", 75),
                           ("HCLTECH", "IT", 79), ("SUNPHARMA", "Pharma", 50))]


def test_a_sector_is_in_the_news_for_filings_that_say_something_this_week():
    b = book([[h("HDFCBANK", "Banks", 600000), h("TCS", "IT", 400000)]])
    filings = [{"symbol": "NTPC", "importance": "critical", "headline": "Order win", "at": at(5)},
               {"symbol": "NTPC", "importance": "high", "headline": "Results", "at": at(30)},
               {"symbol": "HDFCBANK", "importance": "routine", "headline": "Trading window", "at": at(2)},
               {"symbol": "TCS", "importance": "high", "headline": "Old results", "at": at(24 * 9)},
               {"symbol": "NTPC", "importance": "critical", "headline": "Order win", "at": at(5)}]     # the same filing twice
    press = [{"headline": "Power demand at a record", "symbols": ["NTPC"], "when_iso": at(3), "source": "Mint"}]
    rows = {r["sector"]: r for r in M.sectors(b, SCAN, filings, press, now=NOW)}
    assert rows["Utilities"]["news"] == 3 and rows["Utilities"]["hot"] == 2
    assert rows["Utilities"]["weight"] == 0.0 and rows["Utilities"]["tag"] == "in_news_light"
    assert rows["Banks"]["news"] == 0, "a trading-window notice is not news"
    assert rows["IT"]["news"] == 0, "a filing from nine days ago is not this week's"
    assert rows["Banks"]["weight"] == 60.0 and rows["Banks"]["clients"] == 1 and rows["Banks"]["stocks"] == ["HDFCBANK"]
    assert rows["Banks"]["tag"] == "heavy_quiet"
    assert [x["symbol"] for x in rows["Utilities"]["headlines"]] == ["NTPC"], "one line per company"


def test_ideas_are_the_best_scores_not_held_with_at_most_two_from_a_sector():
    b = book([[h("HDFCBANK", "Banks", 600000), h("TCS", "IT", 400000)]])
    filings = [{"symbol": "NTPC", "importance": "critical", "headline": "Order win", "at": at(5)}]
    secs = M.sectors(b, SCAN, filings, [], now=NOW)
    out = M.ideas(b, SCAN, secs)
    picks = [x["symbol"] for x in out["buy"]]
    assert "HDFCBANK" not in picks and "TCS" not in picks, "nothing already held"
    assert sum(1 for x in out["buy"] if x["sector"] == "Banks") == 2, "at most two from one sector"
    assert picks[0] == "NTPC", "a sector in the news that the book does not hold comes first"
    assert "Utilities is in the news" in out["buy"][0]["why"]


def test_a_held_stock_with_a_low_score_is_worth_a_second_look():
    b = book([[h("SUNPHARMA", "Pharma", 100000, score=31), h("TCS", "IT", 200000, score=75)]])
    out = M.ideas(b, SCAN, M.sectors(b, SCAN, [], [], now=NOW))
    assert [x["symbol"] for x in out["review"]] == ["SUNPHARMA"]


def test_losses_to_book_are_listed_client_by_client_with_the_days_to_31_march():
    taxes = {1: {"harvest": [{"symbol": "TRENT", "loss": 29546.24, "qty": 82.0}, {"symbol": "TINY", "loss": 40.0, "qty": 1}],
                 "harvest_saving": 5322.4, "short": 10000, "long": 0},
             2: {"harvest": [], "harvest_saving": 0}}
    b = book([[h("TRENT", "Retail", 100000)], [h("TCS", "IT", 100000)]], taxes=taxes)
    out = M.harvest(b, "2026-11-05")
    assert out["fy_end"] == "2027-03-31" and out["days_left"] == 146
    assert [c["id"] for c in out["clients"]] == [1], "a client with nothing below cost is not listed"
    assert [x["symbol"] for x in out["clients"][0]["stocks"]] == ["TRENT"], "a loss of forty rupees is not worth a message"
    assert out["clients"][0]["saving"] == pytest.approx(5322.4)
    # After 31 March the next year's date is the one that counts.
    assert M.harvest(b, "2027-04-02")["fy_end"] == "2028-03-31"


def test_the_pulse_holds_together_on_the_sample_desk():
    quotes = {s: {"symbol": s, "ltp": p, "prev_close": p, "name": s, "sector": "Sample", "score": 60, "spark": [], "spark_dates": []}
              for s, p in W._SAMPLE_PRICE.items()}
    b = W.compute_book(W.sample_data(quotes), quotes, demo=True)
    p = M.pulse(b, [], [], [], None)
    assert set(p) >= {"sectors", "ideas", "harvest", "note"}
    assert p["ideas"]["buy"] == [] and isinstance(p["harvest"]["clients"], list)
    assert sum(r["weight"] for r in p["sectors"]) <= 100.5
