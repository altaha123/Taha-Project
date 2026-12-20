"""No exchange, browser, or offline fitting dependencies are needed here."""
import datetime as dt
import json
from pathlib import Path

import numpy as np
import pytest

import beta
import beta_feed as feed
import morning
from research import beta_study as lab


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


def test_rank_ties_threshold_and_downside_penalty():
    fitted = dict(terms={}, intercept=[0., 0., 0.], rule=dict(floor=.5, finish=1, dip=1))
    assert [r["symbol"] for r in beta.rank(history(), fitted)["rows"]] == list("ABC")
    falling = history()
    for key, bar in falling[-1].items():
        falling[-1][key] = bar._replace(close=96, low=95)
    assert beta.rank(falling, fitted)["decline"] is True
    assert beta.rank(history(), fitted)["decline"] is False
    fitted["rule"]["floor"] = .51
    assert beta.rank(history(), fitted)["rows"] == []
    pred = np.array([[.6, .55, .2], [.1, .1, .1], [.4, .2, .01]])
    assert beta.top(beta.scores(pred, fitted["rule"])).tolist() == [1, 0]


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
