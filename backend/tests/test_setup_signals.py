"""Regression checks for the daily Ideas setup rules and supporting data."""
import json

import pandas as pd
import pytest

import ideas
import idea_outcomes as book
import setup_signals as signals
import tape_ideas as tape


def series():
    return [[100, 101, 99, 100, 400000] for _ in range(60)]


def read(bars, **meta):
    return tape.read_daily(bars, symbol="NAME", today="2026-06-10", meta=meta)


def pick(key, snap, **kw):
    rows = tape.rank_list(key, {"NAME": snap}, **kw)
    json.dumps(rows, allow_nan=False)
    return rows[0]


def test_contracting_range_waits_then_breaks_and_retests():
    bars = series()
    for width, volume in [(6, 500000), (4, 350000), (2, 200000)]:
        bars += [[100, 100+width, 100-width, 100, volume] for _ in range(5)]
    watch = pick("breakout", read(bars + [[100, 104, 99, 103, 200000]]))
    assert watch["pattern"] == "VCP forming"
    assert watch["timing"]["state"] == "near_trigger" and watch["plan"]["style"] == "watch"
    assert watch["timing"]["trigger"] == 106
    bars += [[101, 108, 100, 107, 2000000]]
    snap = read(bars)
    assert snap["signals"]["vcp"]
    assert pick("breakout", snap)["timing"]["state"] == "confirmed"
    rt = read(bars + [[106, 108, 105, 106.5, 390000]])
    assert pick("breakout", rt)["pattern"] == "Breakout retest"
    assert pick("emerging", rt)["pattern"] == "First post-breakout pullback"


def test_delivery_qualified_without_price_shock_and_date_checked():
    idx = pd.bdate_range(end="2026-06-10", periods=22)
    panel = {k: pd.DataFrame({"NAME": vals}, index=idx) for k, vals in
             dict(qty=[400000]*22, deliv=[25]*21+[50], close=[100]*22).items()}
    d = signals.panel_delivery(panel, ["NAME"], "2026-06-10")["NAME"]
    assert d["mult"] == 2 and d["qty"] == 200000 and d["median20"] == 100000
    assert not signals.panel_delivery(panel, ["NAME"], "2026-06-11")
    bars = series() + [[100, 102, 99, 101.5, 400000]]
    assert read(bars, delivery=dict(d, asof="2026-06-09")) is None
    snap = read(bars, delivery=d)
    assert pick("flow", snap)["delivery"] == d
    panel["qty"].iloc[-2, 0] = float("nan")
    assert not signals.panel_delivery(panel, ["NAME"])


def test_silent_and_sustained_are_distinct():
    bars = series() + [[100+i*.5, 101+i*.5, 99+i*.5, 100.5+i*.5, 820000] for i in range(3)]
    row = pick("flow", read(bars))
    assert row["pattern"] == "Silent accumulation" and row["plan"]["style"] == "watch"
    active = pick("flow", read(bars+[[102, 106, 101, 105, 850000]]))
    assert active["pattern"] == "Sustained accumulation"
    assert active["signals"]["counts"] == {"3": 3, "5": 4, "10": 4}


def test_same_primary_across_lists_and_explicit_extension():
    snap = read(series()+[[100, 116, 99, 115, 3000000]])
    rows = [pick(k, snap) for k in ("breakout", "flow", "emerging")]
    assert len({r["primary_setup"] for r in rows}) == 1
    assert all(r["timing"]["state"] == "extended" for r in rows)
    assert all(set(r["matches"]) == {"breakout", "flow", "emerging"} for r in rows)


def test_flag_setup_is_a_watch_before_confirmation():
    bars = series() + [[100, 111, 99, 110, 3000000], [110, 111, 106, 108, 950000],
                       [108, 109, 105, 106, 450000]]
    r = pick("technical", read(bars))
    assert r["timing"]["trigger"] == 109 and r["timing"]["state"] == "near_trigger"
    assert r["dry_ratio"] == .15 and r["plan"]["style"] == "watch"


def test_disclosed_deals_and_financials():
    snap = read(series()+[[100, 105, 100, 104, 1800000]])
    deal = dict(as_on="10-Jun-2026", side="BUY", institutional=True, net_cr=4)
    dated = ideas._dated_deals({"NAME": deal}, {"NAME": snap})
    assert dated["NAME"]["date"] == "2026-06-10"
    assert not ideas._dated_deals({"NAME": dict(deal, as_on="09-Jun-2026")}, {"NAME":snap})
    row = pick("flow", snap, deals_idx=dated)
    assert any("institutional" in w for w in row["why"])
    f = {"market_cap": 7000*1e7, "leader":{"fundamentals":dict(pledge_pct=12,
          capital_growth_pct=7, pat_yoy_pct=20, prev_pat_yoy_pct=10, revenue_yoy_pct=5)}}
    row = pick("emerging", snap, fundamental_idx={"NAME": f})
    assert row["size_band"] == "Mid"
    assert any("pledge" in w["label"] for w in row["cautions"])
    assert any("dilution" in w["label"] for w in row["cautions"])
    assert "Profit growth accelerated" in row["why"]


def test_engulfing_needs_both_body_edges():
    bars = series()+[[103,104,99,100,400000]]
    def pattern(opening):
        candles = bars + [[opening,106,98,105,1000000]]
        return read(candles)["signals"]["candle"]
    assert pattern(101) != "Bullish engulfing"
    assert pattern(99) == "Bullish engulfing"


def test_false_breakout_marks_and_net_trade_drawdown():
    s = {"list":"breakout", "timing":{"trigger":101}}
    p = dict(symbol="X", sessions=2, risk=5, reward=10, snapshot=json.dumps(s))
    prices = {("a","X"):(100,102,99,100,None), ("b","X"):(100,101,94,95,None)}
    result = book.evaluate(p, ["a","b"], prices, None)
    assert result["false_breakout"]
    stats = book.summary([dict(result, called={"date":"a"})])
    assert stats["false_breakouts"] == stats["breakouts_measured"] == 1
    assert stats["max_drawdown_pct"] == stats["avg_loss"] == pytest.approx(-5.49)


def test_filed_delivery_preferred_and_legacy_panel_is_labelled():
    days = pd.bdate_range(end="2026-06-10", periods=21)
    panel = {k: pd.DataFrame({"X": [v]*21}, index=days)
             for k, v in dict(deliv=33.33, qty=100000, close=100).items()}
    derived = signals.panel_delivery(panel, ["X"])["X"]
    assert not derived["filed"] and len(derived["derived_days"]) == 21
    panel["filed_qty"] = pd.DataFrame({"X":[33332]}, index=days[-1:])
    actual = signals.panel_delivery(panel, ["X"])["X"]
    assert actual["filed"] and actual["qty"] == 33332 and len(actual["derived_days"]) == 20


def test_market_alert_alone_is_not_flow():
    alert = dict(symbol="EX", entry=100, live_price=101, stop=95, target=110)
    assert tape.rank_list("breakout", {}, live_alerts=[alert])
    assert not tape.rank_list("flow", {}, live_alerts=[alert])


def test_matching_benchmark_and_events_do_not_mutate_scan(monkeypatch):
    import scan
    monkeypatch.setattr(ideas, "_filing_for", lambda *_: None)
    monkeypatch.setattr(scan, "tape_delivery", lambda *args: {})
    source = {"NAME": {"confirmed_dip": True, "asof":"2026-06-10", "ret20d_pct":8}}
    snaps, *_ = ideas._tape_context(source, "2026-06-10", {"index20":{"2026-06-10":3.2}},
                                    {}, {"NAME":{"days_away":2}}, [])
    assert snaps["NAME"]["relative20"] == 4.8 and snaps["NAME"]["event_risk"]
    assert "event_risk" not in source["NAME"]
