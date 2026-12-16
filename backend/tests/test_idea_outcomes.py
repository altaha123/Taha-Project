"""Forward Ideas tests use explicit trading days and no external quotes."""
import csv
import datetime as dt
import io
import json

import pytest

import call_log as log
import idea_outcomes as book
import tape_ideas


FRI = dt.datetime(2026, 12, 4, 17, tzinfo=log.IST)
MON = FRI + 3 * book.DAY
TUE = MON + book.DAY
D1, D2 = "2026-12-07", "2026-12-08"
SCAN = {"scanned_at_ist": FRI.isoformat(), "idea_dates": {"ABC": "2026-12-04"}}
ROW = {"symbol": "ABC", "price_asof": "2026-12-04", "tape_engine": True,
       "plan": {"entry": 90, "stop": 85.5, "risk_pct": 5, "aim_pct": 10, "style": "hold"}}
NORMAL = (100, 103, 97, 101, "ISIN")
DUAL = (100, 111, 93, 99, "ISIN")


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(log, "DB_PATH", str(tmp_path / "calls.db"))
    monkeypatch.setattr(book.market, "trading_day", lambda d: d.weekday() < 5)
    monkeypatch.setattr(book.market, "now", lambda: FRI)


def publish(**kwargs):
    book.publish("quick", "tape-v1", [ROW], dict(SCAN, **kwargs), now=FRI)


def test_publication_guards_and_original_plan_survives_reranking():
    publish(partial=True)
    publish(stopped_reason="short scan")
    publish(scanned_at_ist=(FRI - book.DAY).isoformat())
    assert book.report()["total"] == 0
    publish()
    publish()
    for i, rows in enumerate(([], [dict(ROW, plan=dict(ROW["plan"], risk_pct=8))]), 1):
        stamp = FRI + dt.timedelta(minutes=i)
        book.publish("quick", "tape-v1", rows, dict(SCAN, scanned_at_ist=stamp.isoformat()), now=stamp)
    result, = book.report()["rows"]
    assert result["state"] == "pending" and result["risk"] == 5
    assert result["called"]["time"] == "17:00 IST"
    assert book.attach("quick", "different", [dict(ROW)], SCAN["scanned_at_ist"]) is None
    assert log.listing()["total"] == 0


def test_first_tradable_open_and_exchange_holiday(monkeypatch):
    monkeypatch.setattr(book.market, "trading_day", lambda d: d.weekday() < 5 and d != MON.date())
    assert list(book.sessions(FRI.isoformat(), 5, TUE.date())) == [D2]
    pre = TUE.replace(hour=9, minute=14)
    assert list(book.sessions(pre.isoformat(), 1, TUE.date())) == [D2]
    assert not list(book.sessions(pre.replace(minute=15).isoformat(), 1, TUE.date()))
    assert book.latest(pre) == FRI.date()


def test_missing_then_gap_through_stop_rebases_entry_and_freezes_exit():
    publish()
    book.refresh(TUE, fetch=lambda d, s: {}, minutes=lambda *_: [])
    assert book.report()["rows"][0]["state"] == "unresolved"
    gap = (91, 112, 89, 101, "ISIN")
    book.refresh(TUE, fetch=lambda d, s: {"ABC": NORMAL if d == D1 else gap, book.BENCH: NORMAL})
    book.refresh(TUE, fetch=lambda *_: pytest.fail("closed trade replayed"))
    r, = book.report()["rows"]
    assert (r["entry"], r["stop"], r["target"]) == (100, 95, 110)
    assert r["mark"] == 91 and r["held"] == 2 and r["outcome"] == "stop"
    assert r["move_pct"] == -9 and r["net_pct"] == -9.49 and r["excess_pct"] == -10
    assert r["high_pct"] == 3 and r["low_pct"] == -9
    group, = book.report()["windows"]["30"]["groups"]
    assert group["stops"] == 1 and group["win_pct"] == 0
    assert not book.report(now=TUE + 40 * book.DAY)["windows"]["30"]["groups"]
    out, = csv.DictReader(io.StringIO(log.export_csv()))
    assert json.loads(out["snapshot"]) == ROW and out["record"] == "forward"


def test_ambiguous_outcomes_retry_without_assuming_a_win():
    publish()
    for bars in ([], [(0, DUAL)], [(1, (100, 111, 99, 110))]):
        book.refresh(MON, fetch=lambda *_: {"ABC": DUAL}, minutes=lambda *_: bars)
        group, = book.report()["windows"]["0"]["groups"]
        assert group["unresolved"] == 1 and group["win_pct"] is None
    book.refresh(MON, fetch=lambda *_: {}, minutes=lambda *_: [(0, NORMAL), (1, (101, 111, 99, 110))])
    r, = book.report()["rows"]
    assert r["outcome"] == "target" and r["minute"] == "09:16" and r["mark"] == 110


@pytest.mark.parametrize("close,expected", [(100, "expiry_flat"), (101, "expiry_gain"),
                                            (97, "expiry_loss"), (93, "stop")])
def test_fundamental_exit_at_close_only(close, expected):
    p = dict(symbol="ABC", risk=5, reward=None, sessions=2)
    prices = {(D1, "ABC"): DUAL, (D2, "ABC"): (100, 112, 90, close, "ISIN")}
    r = book.evaluate(p, [D1, D2], prices, None)
    assert r["held"] == 2 and r["outcome"] == expected and r["mark"] == close
    assert r["target"] is None and r["high_pct"] == 12


def test_recovery_requires_same_day_completed_close_and_never_overwrites():
    with log._tx() as db:
        for hour, price in [(17, None), (10, None), (16, 88)]:
            db.execute("""INSERT INTO calls(symbol,horizon,called_at,status,closed_at,closed_price)
                VALUES('ABC','short',?,'closed',?,?)""",
                       (log._iso(FRI), log._iso(MON.replace(hour=hour)), price))
    book.refresh(TUE, fetch=lambda *_: {"ABC": NORMAL})
    assert [r[0] for r in log._connect().execute("SELECT closed_price FROM calls ORDER BY id")] == [101, None, 88]
    assert log._connect().execute("SELECT day FROM recovered_closes").fetchone()[0] == D1
    assert book.report()["total"] == 0


def test_volume_history_and_live_entry_are_not_invented():
    data = {"bars": [[99, 101, 98, 100]] * 45, "last_vol": 900000, "avg_vol": 100000}
    assert tape_ideas.from_price_action_feed({"asof": D1, "stocks": {"ABC": data}}) == {}
    alert = dict(symbol="ABC", entry=100, live_price=104, stop=95, target=110)
    row = tape_ideas._live_alert_row("breakout", alert)
    assert row["price"] == 104 and row["plan"]["risk_pct"] == 5 and row["plan"]["aim_pct"] == 10
    assert not tape_ideas._live_alert_row("breakout", dict(alert, live_price=110))
    assert not tape_ideas._live_alert_row("breakout", dict(alert, live_outcome="STOP"))


def test_canonical_scan_reaches_track_record_and_attaches_plan(monkeypatch):
    import main
    import leaders

    class Inline:
        def __init__(self, target, **kwargs):
            self.start = target

    monkeypatch.setattr(main.threading, "Thread", Inline)
    payload = dict(SCAN, scanned_at="04 Dec 2026, 11:30", factor_universe=[
        {"symbol": "ABC", "leader": {"recipe": leaders.RECIPE, "lists": {"quick": {}}}}])
    monkeypatch.setitem(main._state, "payload", payload)
    monkeypatch.setattr(main, "_index_closes", lambda: [])
    monkeypatch.setattr(main, "intraday", None)

    def select(p, horizon, limit, **kwargs):
        return {"recipe": main._forward_recipe(horizon), "list": horizon,
                "rows": [dict(ROW)] if horizon == "quick" else []}

    monkeypatch.setattr(main.ideas_engine, "select", select)
    main._log_scan_calls(payload)
    assert main.calls()["forward"]["total"] == 1
    book.refresh(MON, fetch=lambda *_: {"ABC": NORMAL})
    item, = main.ideas("quick")["rows"]
    assert item["plan"]["entry"] == 100 and item["plan"]["stop"] == 95
    assert item["plan"]["aim"] == 110 and item["call"]["move_pct"] == 1


def test_watch_and_extended_signals_do_not_open_paper_positions():
    rows = [dict(ROW, symbol=state, timing={"state": state})
            for state in ("near_trigger", "developing", "extended", "invalidated", "confirmed")]
    book.publish("quick", "tape-v2", rows, SCAN, now=FRI)
    assert [r["symbol"] for r in book.records("quick")] == ["CONFIRMED"]


def test_proven_non_tape_charts_lists_record_with_closing_exit_and_no_target_cap():
    row = {"symbol": "LEADER1", "price_asof": "2026-12-04",
           "plan": {"entry": 200.0, "stop": 170.0, "risk_pct": 15.0, "aim": None, "aim_pct": None, "style": "hold"}}
    book.publish("flow", "2026-12 fundamental lists v4", [row], SCAN, now=FRI)
    rec, = book.records("flow")
    assert rec["symbol"] == "LEADER1" and rec["sessions"] == 63
    assert rec["reward"] is None and rec["risk"] == 15.0


def test_the_forward_record_follows_all_fifteen_picks_the_replay_measured():
    """The replay printed beside a list measured all fifteen of its picks;
    a record of the five shown would describe a different list."""
    rows = [{"symbol": f"S{i:02d}", "price_asof": "2026-12-04",
             "plan": {"entry": 100, "risk_pct": 12, "style": "hold"}} for i in range(20)]
    book.publish("month", "lists-v4", rows, SCAN, now=FRI)
    got = log._connect().execute(
        "SELECT rank, rules FROM idea_plans WHERE horizon='month' ORDER BY rank").fetchall()
    assert [r[0] for r in got] == list(range(1, book.LIST_SIZE + 1))
    assert {r[1] for r in got} == {book.RULES}
    import leaders
    assert book.LIST_SIZE == leaders.LIST_SIZE
