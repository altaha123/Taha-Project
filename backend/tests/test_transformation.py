"""Business Transformation is one screen. No external services are used here."""
import datetime as dt
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import transformation as t  # noqa: E402

START = dt.date(2026, 1, 2)
BAR = (100, 102, 100, 200_000, "INE123")
BASE = [BAR] * 50
BURST = BASE[1:] + [(101, 107, 105, 300_000, "INE123")]


def day(i):
    return (START + dt.timedelta(days=i)).isoformat()


def event(i=0):
    return dict(symbol="ABC", name="Example Limited", filed=day(i), reason="Capacity addition",
                source="https://nsearchives.nseindia.in/corporate/a.pdf", isin="INE123")


def empty():
    return dict(sessions=[day(i) for i in range(-63, 0)], pending=[], confirmed=[])


def step(state, i, events=(), breakout=False):
    return t.advance(state, day(i), events, lambda sym, date: BURST if breakout else BASE)


@pytest.mark.parametrize("subject,body,result", [
    ("Capacity addition", "New unit", "Capacity addition"),
    ("Updates", "Approval received under Electronics Component Manufacturing Scheme", "Incentive scheme approval"),
    ("Press Release", "Commenced production at the new plant", "Business expansion"),
    ("Commencement of commercial production/operations", "", "Commercial production"),
    ("Capacity addition", "Cancellation of project", None),
    ("Updates", "ECMS approval pending", None),
    ("Bagging/Receiving of orders", "Setting up a plant", None),
    ("Updates", "Launch of a new product", None),
])
def test_classification(subject, body, result):
    assert t.catalyst(subject, body) == result


def test_source_and_identity():
    row = dict(an_dt="02-Jan-2026 16:00:00", desc="Capacity addition", symbol="512065",
               sm_name="Example Limited", sm_isin="INE123", attchmntFile=event()["source"])
    assert t.filing(row)["name"] == "Example Limited"
    assert t.filing(dict(row, sm_name="512065")) is None
    assert t.filing(dict(row, attchmntFile="https://nsearchives.nseindia.in.evil.test/a")) is None


def test_strict_close_inclusive_liquidity_and_volume():
    assert t.signal(BURST, "INE123") == dict(close=105, prior_high=102, volume_x=1.5, turnover_cr=2)
    assert t.signal(BASE, "INE123") == {}
    for close, volume in ((102, 400_000), (105, 299_999)):
        assert t.signal(BASE[1:] + [(100, 107, close, volume, "INE123")], "INE123") == {}
    for bad in (None, (122, 122, 100, 200_000, "INE123"), (*BAR[:-1], "INE999")):
        assert t.signal(BASE[:25] + [bad] + BURST[26:], "INE123") is None
    assert t.signal(BURST, "INE999") is None
    assert t.signal([(19, 19, 19, 3_000_000, "INE123")] * 50, "INE123") is None
    assert t.signal([(100, 102, 100, 199_999, "INE123")] * 50, "INE123") is None


def test_both_required_and_twentieth_session_is_last_chance():
    assert not step(empty(), 0, breakout=True)["confirmed"]
    state = step(empty(), 0, [event(), event()])
    assert len(state["pending"]) == 1 and not t.view(state)["rows"]
    for i in range(1, 20):
        state = step(state, i)
    assert t.view(state)["watch"][0]["remaining"] == 1
    confirmed = t.view(step(state, 20, breakout=True))
    assert confirmed["rows"][0]["confirmed"] == day(20) and not confirmed["watch"]
    expired = step(state, 20)
    assert not expired["pending"] and not step(expired, 21, breakout=True)["confirmed"]


def test_weekend_uses_previous_close_only_for_eligibility():
    friday = step(empty(), 0)
    monday = t.advance(friday, day(3), [event(1)], lambda sym, date: BURST if date == day(0) else BASE)
    assert not monday["confirmed"] and t.view(monday)["watch"][0]["remaining"] == 19
    assert step(monday, 4, breakout=True)["confirmed"][0]["confirmed"] == day(4)


def test_same_close_repeat_filing_cooldown_and_display():
    state = step(empty(), 0, [event()], True)
    for i in range(1, 63):
        state = step(state, i, [event(i)], True)
        assert len(state["confirmed"]) == 1
        assert bool(t.view(state)["rows"]) == (i < 5)
        assert not t.view(state)["watch"]
    assert step(state, 63, [event(63)], True)["confirmed"][0]["confirmed"] == day(63)


def test_missing_data_preserves_checkpoint(tmp_path, monkeypatch):
    import backup
    state = empty()
    path = tmp_path / "state.json"
    path.write_text(json.dumps(state))
    monkeypatch.setattr(t, "ROOT", tmp_path)
    monkeypatch.setattr(t, "STATE", path)
    monkeypatch.setattr(backup, "configured", lambda: False)
    monkeypatch.setattr(t.bhav_archive, "_session", lambda: None)
    monkeypatch.setattr(t, "_session", lambda *args: {"ABC": BAR})
    monkeypatch.setattr(t, "_events", lambda *args: [event()])
    t._refresh(state, START)
    saved = json.loads(path.read_text())
    assert saved["pending"][0]["name"] == "Example Limited"
    def failure(*args):
        raise ValueError("NSE refused")
    monkeypatch.setattr(t, "_events", failure)
    with pytest.raises(ValueError):
        t._refresh(saved, START + dt.timedelta(days=1))
    assert json.loads(path.read_text()) == saved
