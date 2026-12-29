"""
Six faults found on the live site on 29 December 2026, each of which put a
wrong stock or a wrong number in front of a reader without anything failing.
"""
import datetime as dt

import pandas as pd
import pytest

import breakouts as bo
import ideas
import leaders
import scan_clock
from test_anti_downtrend_fixes import _load_real_dhan_source
from test_breakouts import STEP, _arm_many, _lv, at, brk, frame, quiet_tape, sideways

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


# 1. Swing stops never reached the record: 45 days of bars were refused whole.

class _Reply:
    status_code = 200

    def __init__(self, body):
        self.body = body

    def json(self):
        days = pd.bdate_range(self.body["fromDate"], self.body["toDate"], inclusive="left", tz="Asia/Kolkata")
        n = len(days)
        return {"open": [100.0] * n, "high": [101.0] * n, "low": [80.0] * n, "close": [85.0] * n,
                "volume": [1000] * n, "timestamp": [int(d.timestamp()) for d in days]}


@pytest.fixture
def history(monkeypatch, tmp_path):
    dhan_source = _load_real_dhan_source(tmp_path)
    for name, fake in {"configured": lambda: True, "security_id": lambda s: "1", "_segment": lambda s: "NSE_EQ",
                       "_throttle_hist": lambda: None, "_headers": lambda: {}}.items():
        monkeypatch.setattr(dhan_source, name, fake)
    monkeypatch.setattr(dhan_source.requests, "post", lambda url, json=None, **k: _Reply(json))
    return dhan_source


@pytest.mark.parametrize("days", [15, 45, 400])
def test_a_short_window_of_daily_bars_is_served(history, days):
    df = history.daily_ohlcv("X", days=days, with_today=False)
    assert df is not None and len(df) >= days // 3


def test_a_young_listing_is_still_refused_for_a_long_window(history, monkeypatch):
    monkeypatch.setattr(history.requests, "post", lambda url, json=None, **k: _Reply(
        dict(json, fromDate=str(dt.date.fromisoformat(json["toDate"]) - dt.timedelta(days=40)))))
    assert history.daily_ohlcv("X", days=400, with_today=False) is None


def test_a_swing_call_that_closed_under_its_stop_is_marked_through_the_real_fetch(history, monkeypatch):
    import intraday
    today = intraday.now_ist().date()
    entered = (today - dt.timedelta(days=10)).isoformat()
    a = {"symbol": "X", "date": entered, "time": "10:30", "engine": "swing", "call": "SWING", "horizon": "swing",
         "hold_days": 15, "direction": "UP", "entry": 100.0, "stop": 96.0, "target": 110.0, "outcome": None}
    monkeypatch.setitem(intraday._state, "alerts", [a])
    monkeypatch.setattr(intraday, "_save_log", lambda *x, **k: None)
    monkeypatch.setattr(history, "_append_today", lambda s, df, **k: df)
    monkeypatch.setattr(intraday, "dhan", history)
    assert intraday.mark_outcomes() == 1
    assert a["outcome"] == "STOP" and a["pnl_pct"] == -15.0


# 2. A morning rebuild dropped the leader ranks, and the floor was skipped.

def test_a_rebuild_keeps_the_leader_rank_and_the_loss_flag(monkeypatch):
    monkeypatch.setattr(bo, "MIN_SCAN", 1)
    f = frame(sideways(80) + [109.5])
    bo.ingest({"NEAR": bo.read_daily(f)}, meta={"NEAR": {"sector": "Power", "leader": 71.0, "loss": "loss-making"}},
              now=at(17, 0), send=False)
    lv = bo.rebuild(["NEAR"], lambda s: f, now=at(8, 45))["levels"]["NEAR"]
    assert lv["leader"] == 71.0 and lv["loss"] == "loss-making" and lv["sector"] == "Power"


@pytest.mark.parametrize("held,code", [({"leader": None}, "leader"), ({"leader": 80, "loss": "loss-making"}, "loss")])
def test_swing_refuses_an_unknown_leader_rank_and_a_loss(monkeypatch, held, code):
    monkeypatch.setattr(bo, "LANES", ("swing",))
    _arm_many({"NEAR": _lv(atr=3.0, trend="strong_up", rsi14=62.0, coil=0.75, **held)})
    t, vol = quiet_tape(at(10, 20), 5, vol0=500_000, per_pass=1_000)
    assert bo.check_live(brk(111.3, vol + 50_000), now=t) == []
    assert bo.status(now=t)["waiting"][0]["code"] == code


# 3. A growth rate is only defined between two profits, so a loss had none and passed.

@pytest.mark.parametrize("fund,losing", [
    ({"pat_ttm_cr": -4100.0, "pat_cr": -900.0}, True),
    ({"pat_ttm_cr": 300.0, "pat_cr": -5.0}, True),
    ({"pat_ttm_cr": 300.0, "pat_cr": 80.0}, False),
    ({}, False), (None, False)])
def test_loss_text(fund, losing):
    assert bool(leaders.loss_text(fund)) is losing


@pytest.mark.parametrize("key", list(leaders.LISTS))
def test_a_loss_making_company_is_on_no_list(key):
    filed = {"symbol": "INDIGO", "price": 5300.0}
    block = {"fundamentals": {"pat_ttm_cr": -4100.0, "pat_cr": -900.0}}
    assert "loss-making" in ideas._downtrend_or_top_veto(key, filed, block)
    # With no filings on record the feed's EPS decides, on the chart lists only.
    by_feed = ideas._downtrend_or_top_veto(key, dict(filed, trailing_eps=-106.15), {})
    assert by_feed is None if key in ("month", "results", "long") else "loss-making" in by_feed


# 4. Bosch: four quarters of EPS from before a split against a price from after it.

BOSCH = {"symbol": "BOSCHLTD", "price": 2900.0, "market_cap": 1631134285824}
FILED = {"market_cap_cr": 8553.4, "pe": 3.2, "peg": 0.13, "pat_ttm_cr": 2750.0, "pat_cr": 700.0,
         "roce_pct": 24.7, "cfo_to_pat": 0.8, "debt_equity_x": 0.0, "f_score": 6}


def test_a_pe_read_across_a_split_does_not_choose_a_long_term_pick():
    assert "split" in ideas._downtrend_or_top_veto("long", BOSCH, {"fundamentals": FILED})
    in_step = dict(FILED, market_cap_cr=BOSCH["market_cap"] / 1e7 * 1.2)
    assert ideas._downtrend_or_top_veto("long", BOSCH, {"fundamentals": in_step}) is None


# 5. "Sector weakening: ranks 2 of 19 on money flow (a tailwind)".

def test_a_sector_warning_quotes_the_measure_that_raised_it():
    row = {"sector_tailwind": {"tier": "top", "line": "ranks 2 of 19 on money flow (a tailwind)"},
           "sector_outlook": {"state": "Weakening", "why": "The gap is closing."}}
    assert [c["detail"] for c in ideas._row_cautions("month", row, {})] == ["The gap is closing."]
    row = {"sector_tailwind": {"tier": "bottom", "line": "ranks 18 of 19"}, "sector_outlook": {"state": "Leading"}}
    (c,) = ideas._row_cautions("month", row, {})
    assert (c["label"], c["detail"]) == ("Weak money flow", "ranks 18 of 19")


# 6. The after-close scan waited for GitHub, and a stale scan counted as fresh.

@pytest.fixture
def clock(monkeypatch):
    monkeypatch.setattr(scan_clock, "_tries", {"day": None, "count": 0, "last": None})
    monkeypatch.setattr(scan_clock.market, "trading_day", lambda d: d.weekday() < 5)
    return lambda h, m, day=29: dt.datetime(2026, 12, day, h, m, tzinfo=IST)


def test_the_clock_scans_after_the_close_and_gives_up_after_three(clock):
    begun = []
    ask = lambda now, current=False: scan_clock.tick(lambda: current, lambda: begun.append(now) or {"started": True}, now)
    assert ask(clock(15, 45)) is None and ask(clock(17, 0, day=27)) is None      # too early; a Sunday
    assert ask(clock(17, 0), current=True) is None
    assert ask(clock(17, 0)) and ask(clock(17, 30)) is None                      # one at a time
    assert ask(clock(18, 20)) and ask(clock(19, 40)) and ask(clock(21, 0)) is None
    assert len(begun) == 3
    assert ask(clock(17, 0, day=30))                                            # a new day


def test_a_recent_scan_priced_on_an_old_session_is_not_current(monkeypatch):
    main = pytest.importorskip("main")
    monkeypatch.setattr(main.market_calendar, "now", lambda: dt.datetime(2026, 12, 29, 15, 27, tzinfo=IST))
    monkeypatch.setattr(main.market_calendar, "trading_day", lambda d: d.weekday() < 5)
    scan = {"scanned_at_ist": "2026-12-29T03:32:00+05:30", "partial": False, "idea_dates": {"A": "2026-12-24"}}
    monkeypatch.setitem(main._state, "payload", scan)
    assert main._scan_current() is False
    monkeypatch.setitem(main._state, "payload", dict(scan, idea_dates={"A": "2026-12-28"}))
    assert main._scan_current() is True
    monkeypatch.setitem(main._state, "payload", None)
    assert main._scan_current() is False
