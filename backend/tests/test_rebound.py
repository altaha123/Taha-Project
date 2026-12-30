"""Parity of offline and morning decisions, fills, reservations and path model."""
import datetime as dt
import itertools
import json

import numpy as np
import pytest

import market_calendar as market
import morning
import quantum_paper as paper
import rebound as r
import rebound_paper as forward
from research import rebound_study as lab


def test_gap_collision_deadline_and_unknown():
    flat = [100, 101, 99, 100]
    collision = [100, 111, 92, 110]
    missing = [float("nan")]*4
    bars = np.array([[flat, collision], [flat, [91, 110, 89, 100]],
                     [flat, [112, 113, 80, 90]], [flat, [101, 110, 99, 110]],
                     [collision, missing], [flat, missing], [flat, [101, 110.49, 99, 102]]])
    net, outcome, day = r.exits(bars, 6)
    assert list(outcome) == ["stop", "stop", "target", "time", "stop", "unknown", "target"]
    assert net[:5] == pytest.approx([-6.49, -9.49, 10., 9.51, -6.49])
    assert np.isnan(net[5]) and day[4] == 0 and day[3] == 1
    assert net[-1] == 10


def test_missing_bar_identifier_and_locks():
    row = dict(isin="A", close=100)
    good = ["A", 100., 105., 98., 104.]
    for invalid in (None, ["B", *good[1:]], ["A", 104, 104, 104, 104], ["A", 50, 51, 49, 50]):
        assert list(r.path(row, [good, invalid, good])) == [good[1:]]


def test_rank_grid_and_reservations():
    rng = np.random.default_rng(2)
    points = rng.integers(1, 5, size=(5, 4, 20), dtype=np.int32)
    fast = lab.all_leaders(points)
    for recipe, picked in zip(r.RANKS, fast):
        assert set(r.leaders(points, recipe)) == set(picked)
    assert np.flatnonzero(lab.batches(np.ones((23, 1), bool), 10)).tolist() == [0, 10, 20]
    assert not r.passes([3, -4, 40, 37], [15, -3, 60, 0])
    assert r.passes([15, -3, 60, 45], [15, -3, 60, 0])
    days = ["2021-12-30", "2021-12-31", "2022-01-03"]
    assert not lab.split(days, [(0, None)], 2, 2017, 2021)


def test_lattice_matches_small_exhaustive_tree():
    # Every state has five equally likely successors. Same move distribution on day one.
    moves = np.array([-.06, -.02, 0, .02, .06])
    paths = []
    for a, b in itertools.product(moves, repeat=2):
        start = 100
        bars = []
        for move in (a, b):
            close = start*(1+move)
            bars.append([start, max(close, start)+.1, min(close, start)-.1, close])
            start = close
        paths.append(bars)
    paths = np.array(paths)
    estimate = lab.lattice(paths, 5)
    net, result, _ = r.exits(paths, 5)
    assert estimate["paths"] == 25
    assert estimate["target"] == pytest.approx(100*np.mean(result == "target"))
    assert estimate["stop"] == pytest.approx(100*np.mean(result == "stop"))
    assert estimate["net"] == pytest.approx(net.mean(), abs=.01)


def test_forecasts_freeze_and_mature(tmp_path, monkeypatch):
    monkeypatch.setattr(morning, "ROOT", tmp_path)
    monkeypatch.setattr(market, "trading_day", lambda d: True)
    session = dt.date(2026, 12, 1)
    now = dt.datetime.combine(session, dt.time(8, 52), market.IST)
    monkeypatch.setattr(market, "now", lambda: now)

    def record(symbol):
        plan = dict(rows=[dict(symbol=symbol, isin="A", close=100)])
        return forward.record(dict(plans={"20": plan}, breadth=5, count=500),
                              now.date()-morning.DAY, now.date())["plans"]["20"]

    saved = record("FIRST")
    assert saved["paper"]["saved"]
    assert record("LATER") == saved
    now += morning.DAY
    assert record("NEXT")["paper"]["pending"]["elapsed"] == 1
    assert record("NEXT")["rows"] == []
    # Day one hit the target. Missing later files cannot undo a completed exit.
    with paper.connect() as db:
        db.execute("INSERT INTO bars VALUES (?,?)", (str(session), paper.pack(
            {"FIRST": ["A", 97, 111, 96, 108]})))
    db.close()
    now += 19*morning.DAY
    now = now.replace(hour=10)
    report = record("NEXT")["paper"]
    assert report["hits"] == report["trades"] == 1
    assert report["net"] == 10 and report["saved"] is None and report["pending"] is None
    json.dumps(report, allow_nan=False)


def test_limit_order_handles_price_improvement_no_fill_and_ambiguous_high():
    raw = np.array([[[99, 114, 98, 99]], [[97, 110, 94, 95]], [[100, 114, 97, 99]],
                    [[100, 114, 97, 110]], [[100, 114, 89, 110]], [[np.nan]*4]])
    net, why, _, bars = r.limit_result(raw, np.full(6, 100.))
    assert list(why) == ["unfilled", "target", "time", "target", "stop", "unknown"]
    assert bars[1, 0, 0] == 97 and bars[2, 0, 0] == 98
    assert np.isnan(net[0]) and np.isnan(net[-1])
    assert net[2] == pytest.approx(100/98 - .49)
    assert net[4] == -8.49
    assert raw[2, 0, 1] == 114


def test_published_counts_and_screen():
    for n in ("10", "20"):
        for period in ("design", "check", "test", "continuous"):
            t = r.study()["limit"][n][period]
            assert t["unfilled"] + t["unknown"] + t["trades"] == t["orders"]
            assert t["orders"] == 5*t["batches"]
            assert round(100*t["hits"]/t["trades"], 2) == t["target"]
    names = list("ABCDEFG")
    bars = [{s: morning.Bar("INE"+s, s, 100, 105, 95, 100, 1e6, 2e8) for s in names}
            for _ in range(21)]
    for change, expect in ((-1, 5), (1, 0)):
        bars[-1] = {s: b._replace(close=100+change) for s, b in bars[-1].items()}
        import beta
        symbols, f = beta.features(bars, extended=True)
        screen = r.scan(symbols, f, bars[-1])
        assert len(screen["plans"]["20"]["rows"]) == expect
        json.dumps(screen, allow_nan=False)


def test_no_entry_is_saved_once_and_ten_remains_historical(tmp_path, monkeypatch):
    monkeypatch.setattr(morning, "ROOT", tmp_path)
    session = dt.date(2026, 12, 30)
    now = dt.datetime.combine(session, dt.time(8, 30), market.IST)
    monkeypatch.setattr(market, "now", lambda: now)

    def scan(breadth, rows):
        data = dict(plans={"10": {}, "20": dict(rows=rows)}, count=668, breadth=breadth)
        return forward.record(data, session-morning.DAY, session)

    frozen = scan(38.5, [])
    assert scan(7, [{"symbol": "CHANGED"}]) == frozen
    result = frozen["plans"]["20"]["paper"]
    assert result["started"] == str(session) and result["decisions"] == 1
    assert result["batches"] == result["trades"] == 0
    assert "paper" not in frozen["plans"]["10"]
    db = paper.connect()
    try:
        assert db.execute("SELECT term,active FROM rebound_runs").fetchall() == [(20, 0)]
    finally:
        db.close()
