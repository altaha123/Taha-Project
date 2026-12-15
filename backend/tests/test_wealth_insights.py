"""
Wealth desk insights: tax, goals, health, risk and the book's own totals.

Each of these is a number a manager would repeat to a client. A long-term
sale taxed as short-term, an exemption counted twice, a short-term loss that
is not set off, a goal that reads "on track" when it is not: none of them
crash, and every one is advice that costs somebody money.
"""
import datetime as dt

import pytest

import wealth as W
import wealth_insights as WI


def ago(n, ref=None):
    return ((ref or W.today()) - dt.timedelta(days=n)).isoformat()


def ev(kind, on, **kw):
    return dict({"kind": kind, "on_date": on}, **kw)


def in_fy(n_days_into_fy=30):
    """A date safely inside the current financial year, and 'today' a little later."""
    start, _ = W.fy_of(W.today())
    return start + dt.timedelta(days=n_days_into_fy)


# ── Tax ──────────────────────────────────────────────────────────────────

def test_a_sale_is_split_lot_by_lot_into_short_and_long_term():
    on = in_fy(200)
    sold = (on - dt.timedelta(days=10)).isoformat()
    events = [ev("buy", (on - dt.timedelta(days=500)).isoformat(), symbol="AAA", qty=100, price=100, id=1),
              ev("buy", (on - dt.timedelta(days=100)).isoformat(), symbol="AAA", qty=100, price=150, id=2),
              ev("sell", sold, symbol="AAA", qty=150, price=200, id=3)]
    st = W.replay(events)
    rows = WI.gains_rows(st)
    # FIFO: the 100 bought 500 days ago, then 50 of the later lot.
    assert [(r["qty"], r["term"], r["gain"]) for r in rows] == [(100, "long", 10000.0), (50, "short", 2500.0)]
    assert sum(r["gain"] for r in rows) == pytest.approx(st.realised["AAA"])
    t = WI.tax_of(st, {"AAA": 200}, on.isoformat())
    assert (t["short"], t["long"]) == (2500.0, 10000.0)
    assert t["tax_short"] == pytest.approx(500.0)            # 20% of 2,500
    assert t["tax_long"] == 0.0                              # under the 1.25 lakh exemption
    assert t["exempt_left"] == pytest.approx(115000.0)


def test_exactly_twelve_months_is_still_short_term():
    on = in_fy(200)
    buy = on - dt.timedelta(days=365)
    st = W.replay([ev("buy", buy.isoformat(), symbol="AAA", qty=10, price=100, id=1),
                   ev("sell", on.isoformat(), symbol="AAA", qty=10, price=200, id=2)])
    assert WI.gains_rows(st)[0]["term"] == "short"
    st = W.replay([ev("buy", (buy - dt.timedelta(days=1)).isoformat(), symbol="AAA", qty=10, price=100, id=1),
                   ev("sell", on.isoformat(), symbol="AAA", qty=10, price=200, id=2)])
    assert WI.gains_rows(st)[0]["term"] == "long"


def test_long_term_gains_are_taxed_only_above_the_exemption_and_a_short_loss_is_set_off():
    on = in_fy(200)
    old = (on - dt.timedelta(days=800)).isoformat()
    new = (on - dt.timedelta(days=60)).isoformat()
    sold = (on - dt.timedelta(days=5)).isoformat()
    events = [ev("buy", old, symbol="LNG", qty=1000, price=100, id=1),
              ev("buy", new, symbol="SHT", qty=100, price=500, id=2),
              ev("sell", sold, symbol="LNG", qty=1000, price=400, id=3),      # +3,00,000 long
              ev("sell", sold, symbol="SHT", qty=100, price=300, id=4)]       # −20,000 short
    t = WI.tax_of(W.replay(events), {}, on.isoformat())
    assert (t["short"], t["long"]) == (-20000.0, 300000.0)
    assert t["net_short"] == 0.0 and t["net_long"] == pytest.approx(280000.0)
    assert t["est_tax"] == pytest.approx(0.125 * (280000 - 125000))
    assert t["exempt_left"] == 0.0


def test_a_long_term_loss_does_not_reduce_short_term_tax():
    on = in_fy(200)
    sold = (on - dt.timedelta(days=5)).isoformat()
    events = [ev("buy", (on - dt.timedelta(days=800)).isoformat(), symbol="LNG", qty=100, price=500, id=1),
              ev("buy", (on - dt.timedelta(days=60)).isoformat(), symbol="SHT", qty=100, price=100, id=2),
              ev("sell", sold, symbol="LNG", qty=100, price=300, id=3),       # −20,000 long
              ev("sell", sold, symbol="SHT", qty=100, price=200, id=4)]       # +10,000 short
    t = WI.tax_of(W.replay(events), {}, on.isoformat())
    assert t["est_tax"] == pytest.approx(2000.0)


def test_last_years_sales_are_not_in_this_years_tax():
    on = in_fy(20)
    start, _ = W.fy_of(on)
    before = (start - dt.timedelta(days=3)).isoformat()
    events = [ev("buy", (start - dt.timedelta(days=100)).isoformat(), symbol="AAA", qty=10, price=100, id=1),
              ev("sell", before, symbol="AAA", qty=10, price=900, id=2)]
    t = WI.tax_of(W.replay(events), {}, on.isoformat())
    assert t["sales"] == 0 and t["est_tax"] == 0.0


def test_losses_to_harvest_and_lots_about_to_turn_long_term():
    on = in_fy(200)
    events = [ev("buy", (on - dt.timedelta(days=340)).isoformat(), symbol="WIN", qty=100, price=100, id=1),
              ev("buy", (on - dt.timedelta(days=50)).isoformat(), symbol="LOS", qty=100, price=100, id=2),
              ev("buy", (on - dt.timedelta(days=700)).isoformat(), symbol="OLD", qty=100, price=100, id=3)]
    t = WI.tax_of(W.replay(events), {"WIN": 200, "LOS": 70, "OLD": 150}, on.isoformat())
    assert [(h["symbol"], h["loss"], h["short"]) for h in t["harvest"]] == [("LOS", 3000.0, 3000.0)]
    turn = t["turning"][0]
    assert (turn["symbol"], turn["gain"], turn["days"]) == ("WIN", 10000.0, 26)
    assert turn["saving"] == pytest.approx(10000 * 0.075)     # 20% − 12.5%
    assert turn["on"] == (on + dt.timedelta(days=26)).isoformat()
    assert t["unrealised_long"] == pytest.approx(5000.0)      # OLD only
    assert t["tax_free_room"] == pytest.approx(5000.0)        # all of it fits inside the exemption


def test_a_split_keeps_the_lots_cost_and_its_holding_period():
    on = in_fy(200)
    events = [ev("buy", (on - dt.timedelta(days=500)).isoformat(), symbol="AAA", qty=10, price=1000, id=1),
              ev("split", (on - dt.timedelta(days=100)).isoformat(), symbol="AAA", qty=2, id=2),
              ev("sell", (on - dt.timedelta(days=5)).isoformat(), symbol="AAA", qty=20, price=600, id=3)]
    r = WI.gains_rows(W.replay(events))[0]
    assert (r["qty"], r["cost"], r["gain"], r["term"]) == (20, 10000.0, 2000.0, "long")


# ── Goals ────────────────────────────────────────────────────────────────

def test_a_goal_says_how_far_and_what_it_takes():
    on = "2026-04-01"
    g = WI.goal_of({"name": "Retire", "amount": 2000000, "by": "2031-04-01"}, 1000000, on)
    assert g["progress_pct"] == 50.0 and g["gap"] == 1000000.0
    assert g["need_pct"] == pytest.approx(14.9, abs=0.1)      # doubling in five years
    assert g["status"] == "behind"                            # 12% a year gets to 17.6 lakh
    assert g["projected"] == pytest.approx(1000000 * 1.12 ** 5, rel=1e-3)
    # The monthly top-up, compounded at the same 12%, closes exactly the gap.
    rm, n = 1.12 ** (1 / 12) - 1, 60
    assert g["monthly"] * ((1 + rm) ** n - 1) / rm == pytest.approx(2000000 - g["projected"], rel=1e-3)


def test_a_goal_reached_on_track_or_past_its_date():
    assert WI.goal_of({"amount": 100, "by": "2030-01-01"}, 150, "2026-01-01")["status"] == "reached"
    assert WI.goal_of({"amount": 1100000, "by": "2028-01-01"}, 1000000, "2026-01-01")["status"] == "on_track"
    late = WI.goal_of({"amount": 200, "by": "2025-01-01"}, 150, "2026-01-01")
    assert late["status"] == "due" and "passed" in late["line"]
    assert WI.goal_of(None, 100, "2026-01-01") is None and WI.goal_of({}, 100, "2026-01-01") is None


def test_a_goal_is_cleaned_like_everything_else_typed():
    assert W.clean_goal({"amount": "25,00,000", "by": "2035-03-31", "name": " House "}) == \
        {"name": "House", "amount": 2500000.0, "by": "2035-03-31"}
    assert W.clean_goal({"amount": ""}) is None and W.clean_goal(None) is None
    with pytest.raises(ValueError):
        W.clean_goal({"amount": 100, "by": "not a date"})
    with pytest.raises(ValueError):
        W.clean_goal({"amount": -5, "by": "2035-03-31"})


# ── Health and risk ──────────────────────────────────────────────────────

def test_concentration_counts_the_names_that_really_carry_a_portfolio():
    even = [{"symbol": f"S{i}", "value": 100, "sector": f"X{i}"} for i in range(10)]
    c = WI.concentration(even, cash=0)
    assert c["effective"] == 10.0 and c["top1_pct"] == 10.0 and c["top_sector_pct"] == 10.0
    lop = [{"symbol": "BIG", "value": 910, "sector": "A"}] + [{"symbol": f"S{i}", "value": 10, "sector": "A"} for i in range(9)]
    c = WI.concentration(lop, cash=0)
    assert c["names"] == 10 and c["effective"] < 1.3 and c["top1_pct"] == 91.0 and c["top_sector_pct"] == 100.0
    assert WI.concentration([], cash=500)["names"] == 0


def test_health_rewards_spread_and_marks_down_one_big_bet():
    spread = [{"symbol": f"S{i}", "value": 100, "sector": f"X{i % 5}", "score": 70} for i in range(12)]
    bet = [{"symbol": "BIG", "value": 900, "sector": "A", "score": 30}, {"symbol": "TINY", "value": 100, "sector": "A", "score": 30}]
    good, poor = WI.health_of(spread, 0, None), WI.health_of(bet, 0, None)
    assert good["score"] > 80 and good["grade"] == "Strong"
    assert poor["score"] < 45 and poor["grade"] == "Needs work"
    assert sum(p["max"] for p in good["parts"]) == 100
    assert all(0 <= p["got"] <= p["max"] for p in good["parts"] + poor["parts"])
    assert poor["weakest"]["key"] in ("spread", "largest", "sector")
    assert WI.health_of([], 1000, None) is None


def test_risk_is_measured_on_todays_holdings_so_a_deposit_is_not_a_return():
    dates = [f"2026-10-{d:02d}" for d in range(1, 21)]
    closes = [100 + (3 if i % 2 else -3) for i in range(20)]            # swings of about 6%
    quotes = {"AAA": {"spark": closes, "spark_dates": dates}}
    held = [{"symbol": "AAA", "qty": 10, "ltp": closes[-1], "avg": 100, "value": 10 * closes[-1]}]
    series = WI.series_now(held, 5000, quotes, {}, dates)
    assert series[0] == 10 * closes[0] + 5000 and len(series) == 20
    r = WI.risk_of(series, dates)
    assert r["sessions"] == 20 and r["vol_pct"] > 5 and r["max_dd_pct"] < 0
    assert r["worst"]["pct"] < 0 < r["best"]["pct"]
    # A hand-priced holding stands still; too little history gives no reading.
    flat = WI.series_now([{"symbol": "FUND", "qty": 1, "ltp": 500, "avg": 400, "value": 500}], 0, {}, {"FUND": {}}, dates)
    assert set(flat) == {500.0}
    assert WI.risk_of(series[:5], dates[:5]) is None


def test_a_conservative_client_in_a_wild_portfolio_is_flagged_and_an_aggressive_one_is_not():
    wild = {"vol_pct": 28.0, "max_dd_pct": -15}
    calm = {"vol_pct": 9.0, "max_dd_pct": -3}
    conc = {"names": 8, "top1_pct": 18.0}
    assert WI.risk_fit("conservative", wild, conc)["fit"] == "above"
    assert WI.risk_fit("aggressive", wild, conc)["fit"] == "match"
    assert WI.risk_fit("aggressive", calm, conc)["fit"] == "below"
    assert WI.risk_fit("conservative", calm, conc)["fit"] == "match"
    # One stock at 40% lifts a calm portfolio a notch.
    assert WI.risk_fit("conservative", calm, {"names": 3, "top1_pct": 40.0})["fit"] == "above"
    assert WI.risk_fit("moderate", None, conc)["fit"] is None
    assert "an aggressive profile" in WI.risk_fit("aggressive", wild, conc)["note"]


# ── The whole book ───────────────────────────────────────────────────────

def book(on=None):
    quotes = {s: {"symbol": s, "ltp": p, "prev_close": p * 0.99, "change_pct": 1.01, "name": s, "sector": "Sample",
                  "score": 60, "spark": [], "spark_dates": []} for s, p in W._SAMPLE_PRICE.items()}
    on = on or W.today().isoformat()
    return W.compute_book(W.sample_data(quotes, on=on), quotes, on=on, demo=True)


def test_the_book_carries_its_insights_and_they_agree_with_its_totals():
    b = book()
    i, t = b["insights"], b["totals"]
    assert i["growth"]["capital"] + i["growth"]["profit"] == pytest.approx(i["growth"]["aum"], abs=1)
    assert i["growth"]["aum"] == t["aum"]
    # Every rupee of profit is in the attribution, apart from dividends and charges.
    live = [c for c in b["clients"] if c["status"] != "closed"]
    stock_pnl = sum(c["realised"] + c["unrealised"] for c in live)
    assert i["attribution"]["made"] + i["attribution"]["lost"] == pytest.approx(stock_pnl, abs=1)
    assert i["health"]["score"] == round(sum(p["got"] for p in i["health"]["parts"])) or \
        abs(i["health"]["score"] - sum(p["got"] for p in i["health"]["parts"])) < 1
    assert len(i["growth"]["months"]) == 12
    assert i["tax"]["est_tax"] == pytest.approx(sum(c["tax"]["est_tax"] for c in live), abs=0.05)
    assert i["revenue"]["by_client"] and i["brief"] and i["brief"][0]["text"].startswith("The book is worth")
    # The working lists never leave with the payload.
    assert all("_series" not in c and "_flows" not in c for c in b["clients"])
    for c in live:
        assert c["tax"]["fy"] == i["tax"]["fy"] and "health" in c and "risk_fit" in c
        assert c["risk"] in W.RISKS                     # the stated profile is still the profile
    assert [c["goal_view"]["status"] for c in b["clients"] if c["goal"]]


def test_an_empty_desk_still_opens_with_insights():
    data = {"desk": {"display_name": "N", "terms": W.clean_terms({})}, "clients": [], "events": {},
            "settlements": {}, "recs": [], "prices": {}}
    b = W.compute_book(data, {})
    assert b["insights"]["brief"] == [] and b["insights"]["health"] is None
    assert b["insights"]["tax"]["clients"] == [] and b["insights"]["calendar"] == []


def test_a_client_looking_at_their_own_portfolio_does_not_see_the_managers_reading_of_them(tmp_path):
    import accounts
    accounts.reset_for_tests(str(tmp_path / "accounts.db"))
    done = accounts.complete_login(accounts.start_login("m@example.com")["token"])
    uid = accounts.user_for_session(done["session"])["id"]
    W.save_desk(uid, {"display_name": "Nadia Rahman"})
    c = W.create_client(uid, {"name": "Ayesha", "email": "a@example.com", "portal": True, "since": ago(400),
                              "goal": {"amount": 5000000, "by": "2040-01-01"}})
    W.add_events(uid, c["id"], [ev("buy", ago(30), symbol="TCS", qty=10, price=3000)])
    W.accept_shared("a@example.com", c["id"])
    view = W.client_view(W.shared_with("a@example.com")[0], {})["client"]
    for k in ("health", "risk_fit", "notes", "alerts", "_series", "_flows"):
        assert k not in view
    assert view["tax"]["fy"] and view["goal_view"]["amount"] == 5000000
    accounts.reset_for_tests(str(tmp_path / "accounts.db"))


# ── Profit booked, sale by sale ──────────────────────────────────────────

def a_client(**terms):
    return {"terms": W.clean_terms(terms), "since": "2020-01-01"}


def test_each_sale_is_one_booking_with_its_profit_and_the_managers_share():
    on = in_fy(200)
    sold = (on - dt.timedelta(days=10)).isoformat()
    events = [ev("buy", (on - dt.timedelta(days=500)).isoformat(), symbol="AAA", qty=100, price=100, id=1),
              ev("buy", (on - dt.timedelta(days=100)).isoformat(), symbol="AAA", qty=100, price=150, id=2),
              ev("sell", sold, symbol="AAA", qty=150, price=200, charges=500, id=3),     # two lots, one sale
              ev("sell", sold, symbol="AAA", qty=50, price=120, id=4)]                   # the rest, at a loss
    st = W.replay(events)
    b = WI.bookings_of(a_client(share_pct=20), events, st, [], on.isoformat())
    assert b["count"] == 2 and b["exact"]
    loss, win = b["rows"]                                    # newest first; the later entry of the same day leads
    assert (win["event_id"], win["qty"], win["cost"], win["proceeds"]) == (3, 150, 17500.0, 30000.0)
    assert win["profit"] == 12000.0                          # 30,000 − 17,500 − 500 charges
    assert win["commission"] == 2400.0 and win["keeps"] == 9600.0
    assert win["avg_buy"] == pytest.approx(116.67, abs=0.01) and win["price"] == 200.0
    assert win["term"] == "mixed" and win["bought"] == (on - dt.timedelta(days=500)).isoformat()
    assert loss["profit"] == -1500.0 and loss["commission"] == 0.0     # no share of a loss
    assert b["fy"] == {"profit": 10500.0, "commission": 2400.0, "wins": 1, "losses": 1, "to_bill": 2400.0}
    # Every sale's profit adds up to what the ledger says was booked, after charges.
    assert sum(r["profit"] for r in b["rows"]) == pytest.approx(sum(st.realised.values()) - st.charges)


def test_a_sale_before_the_last_bill_is_billed_and_one_after_it_is_not():
    on = in_fy(200)
    early, late = (on - dt.timedelta(days=60)).isoformat(), (on - dt.timedelta(days=5)).isoformat()
    events = [ev("buy", (on - dt.timedelta(days=300)).isoformat(), symbol="AAA", qty=100, price=100, id=1),
              ev("sell", early, symbol="AAA", qty=40, price=150, id=2),
              ev("sell", late, symbol="AAA", qty=40, price=160, id=3)]
    settles = [{"period_end": (on - dt.timedelta(days=30)).isoformat()}]
    b = WI.bookings_of(a_client(share_pct=10), events, W.replay(events), settles, on.isoformat())
    assert [(r["date"], r["billed"]) for r in b["rows"]] == [(late, False), (early, True)]
    assert b["fy"]["to_bill"] == pytest.approx(0.10 * 40 * 60)


def test_a_hurdle_or_a_fixed_fee_means_a_sales_share_is_not_its_bill():
    events = [ev("buy", ago(100), symbol="AAA", qty=10, price=100, id=1), ev("sell", ago(5), symbol="AAA", qty=10, price=150, id=2)]
    st = W.replay(events)
    assert WI.bookings_of(a_client(share_pct=20), events, st, [], ago(0))["exact"] is True
    assert WI.bookings_of(a_client(share_pct=20, hurdle_pct=8), events, st, [], ago(0))["exact"] is False
    assert WI.bookings_of(a_client(share_pct=20, fixed_pct=1), events, st, [], ago(0))["exact"] is False


def test_on_booked_profit_with_plain_terms_the_shares_of_the_sales_are_the_bill(tmp_path):
    """The desk this was built for: a share of booked profit, nothing else.
    What the cards say is owed and what the bill says must be one number."""
    import accounts
    accounts.reset_for_tests(str(tmp_path / "accounts.db"))
    done = accounts.complete_login(accounts.start_login("m@example.com")["token"])
    uid = accounts.user_for_session(done["session"])["id"]
    W.save_desk(uid, {"display_name": "Nadia Rahman", "terms": {"share_pct": 20, "basis": "realised"}})
    c = W.create_client(uid, {"name": "Ayesha", "since": ago(400)})
    W.add_events(uid, c["id"], [ev("buy", ago(300), symbol="TCS", qty=100, price=3000),
                                ev("buy", ago(200), symbol="INFY", qty=100, price=1500),
                                ev("sell", ago(20), symbol="TCS", qty=40, price=3500, charges=200),
                                ev("sell", ago(10), symbol="INFY", qty=50, price=1700)])
    book = W.compute_book(W.load(uid), {"TCS": {"ltp": 9000}, "INFY": {"ltp": 9000}})    # paper gains must not count
    cl = book["clients"][0]
    assert book["totals"]["basis"] == "realised"
    assert cl["bookings"]["fy"]["to_bill"] == pytest.approx(0.20 * (40 * 500 - 200 + 50 * 200))
    assert cl["fee"]["total"] == pytest.approx(cl["bookings"]["fy"]["to_bill"], abs=0.01)
    assert book["insights"]["booked"]["wins"] == 2
    accounts.reset_for_tests(str(tmp_path / "accounts.db"))


def test_one_term_is_changed_for_every_client_and_nothing_else_about_them(tmp_path):
    import accounts
    accounts.reset_for_tests(str(tmp_path / "accounts.db"))
    done = accounts.complete_login(accounts.start_login("m@example.com")["token"])
    uid = accounts.user_for_session(done["session"])["id"]
    W.save_desk(uid, {"display_name": "Nadia Rahman", "terms": {"share_pct": 20}})
    a = W.create_client(uid, {"name": "Ayesha", "terms": {"share_pct": 25, "hurdle_pct": 8}})
    b = W.create_client(uid, {"name": "Rohan", "terms": {"share_pct": 10, "period": "yearly"}})
    out = W.apply_terms_all(uid, {"basis": "realised"})
    assert out["clients"] == 2 and W.get_desk(uid)["terms"]["basis"] == "realised"
    after = {c["name"]: c["terms"] for c in W.load(uid)["clients"]}
    assert after["Ayesha"] == dict(a["terms"], basis="realised")
    assert after["Rohan"] == dict(b["terms"], basis="realised")
    for bad in ({}, None, {"basis": "whatever"}, {"not_a_term": 1}, {"share_pct": 900}):
        with pytest.raises(ValueError):
            W.apply_terms_all(uid, bad)
    assert {c["name"]: c["terms"] for c in W.load(uid)["clients"]} == after       # a refused change changed nobody
    accounts.reset_for_tests(str(tmp_path / "accounts.db"))
