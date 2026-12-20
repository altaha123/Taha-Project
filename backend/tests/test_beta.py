"""No exchange, browser, or offline fitting dependencies are needed here."""
import datetime as dt
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import beta
import beta_feed as feed
import morning
from research import beta_study as lab, beta_upside as upside


BAR = morning.Bar("INEA", "First Co", 100, 103, 98, 100, 2_000_000, 2e8)


def history():
    return [{s: BAR._replace(isin="INE" + s) for s in "DCBA"} for _ in range(21)]


def test_eligibility_and_no_padding():
    h = history()
    h[7].pop("A")
    h[1]["B"] = BAR
    h[-1]["C"] = BAR._replace(isin="INEC", high=105, close=105)
    assert beta.features(h)[0] == ["D"]
    h[6]["D"] = BAR._replace(isin="INED", open=50, low=49)
    assert beta.rank(h) == {"eligible": 0, "rows": []}
    with pytest.raises(ValueError):
        beta.features(h[1:])


def test_liquidity_uses_only_previous_turnover_and_volume():
    h = history()
    for d in h[:-1]:
        d["A"] = BAR._replace(value=99_999_999)
    for s in h[-1]:
        h[-1][s] = h[-1][s]._replace(volume=8e6, value=8e8)
    syms, f = beta.features(h)
    assert syms == list("BCD")
    assert f["volume_x"].tolist() == [4, 4, 4]
    assert f["turnover_cr"].tolist() == [20, 20, 20]
    assert f["atr_pct"].tolist() == pytest.approx([5] * 3)
    assert f["breadth"].tolist() == [0, 0, 0]


def test_rank_ties_threshold_and_market_condition():
    fitted = dict(keys=["atr_pct"], intercept=[0., 0., 0.], trees=[])
    assert [r["symbol"] for r in beta.rank(history(), fitted)["rows"]] == list("ABC")
    falling = history()
    for key, bar in falling[-1].items():
        falling[-1][key] = bar._replace(close=96, low=95)
    assert beta.rank(falling, fitted)["decline"] is True
    assert beta.rank(history(), fitted)["decline"] is False
    fitted["intercept"][1] = -.5
    assert beta.rank(history(), fitted)["rows"] == []


def test_upside_gate_range_order_and_diversification():
    x = np.arange(20)
    traces = np.array([x, 2*x, -x, x%3, x%4])
    atr = np.array([7., 8., 6., 9., 10.])
    p = np.array([.30, .21, .20, .1999, np.nan])
    assert beta.select_upside(p, traces, atr) == [1, 2]
    p[0] = .2999
    assert beta.select_upside(p, traces, atr) == []
    assert beta.select_upside(np.array([]), traces[:0], atr[:0]) == []


def test_tree_threshold_and_incomplete_data():
    tree = [[0, 5, 1, 2, 0], [0, 0, 1, 1, 0], [0, 0, 2, 2, 1]]
    fitted = dict(keys=["x"], intercept=[0, 0, 0], trees=[tree], depth=4)
    p = beta.probabilities({"x": [5, 5.01]}, fitted)
    np.testing.assert_allclose(p.sum(axis=1), 1)
    assert p[0, 0] == pytest.approx(1/3) and p[1, 0] > p[0, 0]
    with pytest.raises(ValueError):
        beta.probabilities({"x": [np.nan]}, fitted)


def test_upside_report_matches_runtime():
    proof = beta.record()
    report = json.loads((Path(__file__).parents[2] / "research" / "beta-upside.json").read_text())
    assert report["proof"] == proof and report["recipe"] == beta.RACE
    assert beta.upside_model()["trained_through"] < str(report["year"])
    assert all(key in beta.features(history(), extended=True)[1] for key in beta.upside_model()["keys"])
    assert proof["signals"] == sum(proof[key] for key in ("target", "stop", "time", "unknown"))
    assert proof["matched_prior"]["signals"] == proof["matched_atr"]["signals"] == proof["signals"]
    assert proof["first_pct"] == round(100*proof["target"]/proof["signals"], 2)
    assert proof["dates"] < proof["sessions"]
    assert proof["first_pct"] <= proof["touch_pct"]


def test_race_handles_gaps_ties_missing_and_timeouts():
    frame = pd.DataFrame({f"{k}{i}": [v]*6 for i in range(1, 6)
                          for k, v in zip("ohlc", [100., 102., 98., 101.])})
    frame.loc[0, ["h1", "l1"]] = [110., 95.]
    frame.loc[1, ["o2", "h2", "l2"]] = [92., 112., 90.]
    frame.loc[2, ["o2", "h2", "l2"]] = [111., 112., 90.]
    frame.loc[3, "h5"] = 110.
    frame.loc[4] = np.nan
    result = upside.race(frame)
    assert result.event.tolist() == ["stop", "stop", "target", "target", "missing", "time"]
    assert result.ambiguous.tolist() == [True, False, False, False, False, False]
    assert result.gap.sum() == 1
    assert np.isnan(result.net[4])
    assert result.net.dropna().tolist() == pytest.approx([-5.49, -8.49, 9.51, 9.51, .51])


def test_evidence_is_session_matched_and_does_not_change_picks():
    now = dt.datetime(2026, 12, 18, 9, 30, tzinfo=feed.market.IST)
    asof = "2026-12-17"
    rows = [dict(symbol="A"), dict(symbol="B")]
    payload = dict(tape_ideas={"A": dict(asof=asof, sector="Test"), "B": dict(asof="2026-12-16", sector="Old")})
    data = dict(delivery=dict(as_of=asof, values={"A": dict(asof=asof, pct=45),
                                                "B": dict(asof="2026-12-16", pct=55)}),
                orders=dict(rows=[dict(symbol="A", at="2026-12-17", stage="order", value_cr=5),
                                  dict(symbol="B", at="2026-12-19", stage="order", value_cr=5)]))
    a, b = feed.evidence(rows, asof, payload, data, now)
    assert a["context"]["delivery_pct"] == 45 and a["context"]["sector"] == "Test"
    assert a["context"]["events"][0]["kind"] == "order"
    assert b["context"]["delivery_pct"] is None and not b["context"]["events"]
    assert b["context"]["sector"] is None
    assert rows == [dict(symbol="A"), dict(symbol="B")]


def test_intraday_requires_session_open_and_completed_slot(monkeypatch):
    now = dt.datetime(2026, 12, 18, 9, 27, tzinfo=feed.market.IST)
    days = [now.date()-dt.timedelta(days=n) for n in range(20, 0, -1)]
    idx = [dt.datetime.combine(d, dt.time(9, 20)) for d in days]
    idx += list(pd.date_range("2026-12-18 09:15", periods=3, freq="5min"))
    frame = pd.DataFrame(dict(Open=100, Close=[101]*21+[103, 150], Volume=[10000]*21+[30000, 99999]),
                         index=idx)
    row = dict(symbol="A", close=99, prior_high=102)
    assert feed.intraday(frame, row, now, days) == dict(symbol="A", opening=100, target=110,
        at="09:25", close=103, above_high=True, volume_x=3)
    assert feed.intraday(frame.drop(idx[-3]), row, now, days) is None
    assert feed.intraday(frame.drop(idx[-2]), row, now, days) is None
    calls = []
    class Source:
        def intraday_ohlcv(self, sym, **kw):
            calls.append(sym)
            return frame
    monkeypatch.setattr(feed, "_checks", {})
    assert feed.confirmation([row], "B", now, days, Source()) is None
    for _ in range(2):
        assert feed.confirmation([row], "A", now, days, Source())["opening"] == 100
    assert calls == ["A"]


def test_next_open_includes_first_and_last_sessions_and_distinguishes_close():
    day1 = BAR._replace(open=110, high=120, close=110, low=102)
    normal = day1._replace(low=105)
    last = day1._replace(high=121)
    rows = [day1, normal, normal, normal, last]
    # A 10% opening gap cannot qualify. 121 is exactly 10% above 110.
    assert lab.outcome(BAR, rows)[:3] == (True, False, True)
    rows[-1] = normal
    assert lab.outcome(BAR, rows)[:3] == (False, False, True)
    rows[0] = last
    assert lab.outcome(BAR, rows)[:2] == (True, False)
    rows[-1] = last._replace(close=121)
    assert lab.outcome(BAR, rows)[:2] == (True, True)


@pytest.mark.parametrize("bar", [None, BAR._replace(isin="INEB"), BAR._replace(high=100, low=100),
                                  BAR._replace(open=50, low=50)])
def test_unverifiable_outcome(bar):
    assert lab.outcome(BAR, [bar] + [BAR]*4) is None


def test_study_matches_api_and_published_selector():
    data = beta.model()
    report = json.loads((Path(__file__).parents[2] / "research" / "beta-study.json").read_text())
    assert report["holdout"] == data["proof"]
    assert len(report["trials"]) == 96
    assert set(data["terms"]) == set(beta.features(history())[1])
    assert report["validation_choice"]["rule"] == data["rule"]
    p = data["proof"]
    assert round(100*p["hits"]/p["signals"], 2) == p["touch_pct"]
    assert p["finish_pct"] <= p["touch_pct"]
    assert p["decline"]["threshold"] == beta.DECLINE
    assert p["atr"] == report["comparisons"]["atr"]
    assert p["start"] >= "2024-01-01"
    json.dumps(beta.rank(history()), allow_nan=False)


def test_feed_rolls_at_close_and_refuses_stale_rows(monkeypatch):
    now = [dt.datetime(2026, 12, 18, 9, 14, tzinfo=feed.market.IST)]
    jobs = []
    monkeypatch.setattr(feed.market, "now", lambda: now[0])
    monkeypatch.setattr(feed, "_snapshot", None)
    monkeypatch.setattr(feed, "_running", False)
    monkeypatch.setattr(feed, "_retry_at", 0)
    monkeypatch.setattr(feed.threading.Thread, "start", lambda t: jobs.append(t))
    monkeypatch.setattr(morning, "load_history", lambda dates: history())
    monkeypatch.setattr(beta, "rank", lambda bars: dict(eligible=4, rows=[dict(symbol="A")]))
    assert feed.feed()["status"] == feed.feed()["status"] == "building"
    assert len(jobs) == 1
    jobs.pop().run()
    d = feed.feed()
    assert d["asof"] == "2026-12-17" and not d["opened"] and d["rows"]
    now[0] = now[0].replace(minute=15)
    assert feed.feed()["opened"]
    now[0] = now[0].replace(hour=15, minute=30)
    assert feed.feed()["session"] == "2026-12-21"
    assert not feed.feed()["rows"]
    monkeypatch.setattr(morning, "load_history", lambda dates: 1/0)
    jobs.pop().run()
    assert feed.feed()["status"] == "unavailable" and not feed.feed()["rows"]
    monkeypatch.setitem(feed.market._state["days"], "2026-12-21", "Closed")
    assert feed.reference_session(now[0]) == dt.date(2026, 12, 22)
