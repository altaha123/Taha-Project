"""Morning ideas use only sessions that finished before the watchlist date."""
import datetime as dt
import json

import pytest

import morning as m


DAY = dt.date(2026, 12, 16)
NORMAL = m.Bar("INE001", "Example", 100, 102, 99, 101, 200_000, 2e7)
BURST = NORMAL._replace(high=105, close=104, volume=500_000, value=5e7)


def history():
    return [{"SMALL": b} for b in [NORMAL] * 19 + [BURST._replace(close=103), BURST]]


def test_small_company_can_qualify_without_sector_or_long_term_score():
    h = history()
    h[-2]["SMALL"] = BURST._replace(close=103, high=104)
    [r] = m.rank(h)
    assert (r["symbol"], r["turnover_cr"], r["volume_x"]) == ("SMALL", 2, 2.5)
    assert (r["hits4"], r["hits5"]) == (2, 1)
    # A gap from yesterday's close to the open doesn't count towards either threshold.
    h[-2]["SMALL"] = h[-2]["SMALL"]._replace(open=103)
    assert m.rank(h) == []


@pytest.mark.parametrize("change", [
    {"value": 49_999_999}, {"volume": 299_999}, {"high": 115}, {"close": 102},
    {"isin": "INE002"}, {"high": 104, "low": 104, "open": 104},
])
def test_quality_screens_can_leave_an_empty_list(change):
    h = history()
    h[-1]["SMALL"] = BURST._replace(**change)
    assert not m.rank(h)


def test_requires_continuous_history_and_excludes_discontinuities():
    with pytest.raises(ValueError):
        m.rank(history()[1:])
    for replacement in ({}, {"SMALL": NORMAL._replace(close=60)},
                        {"SMALL": NORMAL._replace(isin="INE999")}):
        h = history()
        h[4] = replacement
        assert not m.rank(h)


def test_two_day_volume_beats_a_single_spike_and_ties_are_stable():
    h = history()
    for d in h:
        d["ZZZ"] = d["AAA"] = d["SMALL"]
    h[-1]["SMALL"] = BURST._replace(volume=35_000_000)
    h[-2]["SMALL"] = BURST._replace(close=103, volume=200_000)
    assert [r["symbol"] for r in m.rank(h)] == ["AAA", "ZZZ", "SMALL"]


def test_archive_checks_date_series_and_price_integrity():
    header = "TradDt,SctySrs,ISIN,TckrSymb,OpnPric,HghPric,LwPric,ClsPric,TtlTradgVol,TtlTrfVal,FinInstrmNm\n"
    lines = [f"{DAY},EQ,INE{i},S{i},100,104,97,102,500000,50000000,Company {i}\n" for i in range(800)]
    body = header + "".join(lines)
    extras = (lines[0].replace("EQ,INE0,S0", "BE,INE0,BAD") +
              lines[0].replace("INE0,S0", "INF0,FUND") +
              lines[0].replace("S0,100", "BAD2,nan"))
    found = m.read_day(DAY, (body + extras).encode())
    assert len(found) == 800 and found["S2"].open == 100
    with pytest.raises(ValueError, match="Incorrect trading date"):
        m.read_day(DAY - m.DAY, body.encode())
    with pytest.raises(ValueError, match="Incomplete"):
        m.read_day(DAY, (header + lines[0]).encode())


@pytest.fixture
def clock(monkeypatch, tmp_path):
    now = [dt.datetime(2026, 12, 16, 8, tzinfo=m.market.IST)]
    monkeypatch.setattr(m.market, "now", lambda: now[0])
    monkeypatch.setattr(m, "ROOT", tmp_path)
    monkeypatch.setattr(m, "_snapshot", None)
    monkeypatch.setattr(m, "_retry_at", 0)
    monkeypatch.setattr(m, "_running", False)
    monkeypatch.setattr(m.backup, "configured", lambda: False)
    return now


def test_closed_and_pre_cutoff_never_reuse_an_old_list(clock, monkeypatch):
    monkeypatch.setattr(m, "_snapshot", {"session": "2026-12-15", "rows": [{"symbol": "OLD"}]})
    clock[0] = clock[0].replace(hour=7, minute=59)
    assert m.feed() == {"session": str(DAY), "status": "scheduled", "rows": []}
    clock[0] = clock[0].replace(day=19, hour=8)
    assert m.feed()["status"] == "closed"
    clock[0] = clock[0].replace(day=25)
    monkeypatch.setitem(m.market._state, "days", {"2026-12-25": "Christmas"})
    assert m.feed()["message"] == "Christmas"
    assert m.sessions(dt.date(2026, 12, 28))[-1] == dt.date(2026, 12, 24)


def test_one_dated_build_shared_with_readers_and_restored_after_restart(clock, monkeypatch):
    calls, jobs = [], []

    def load(day, *_):
        calls.append(day)
        return history()[len(calls) - 1]

    monkeypatch.setattr(m, "_load", load)
    monkeypatch.setattr(m.threading.Thread, "start", lambda thread: jobs.append(thread))
    assert m.feed()["status"] == m.feed()["status"] == "building"
    assert len(jobs) == 1
    jobs.pop().run()
    d = m.feed()
    assert d["status"] == "ready" and d["rows"][0]["symbol"] == "SMALL"
    assert d["asof"] == "2026-12-15" and d["session"] == "2026-12-16"
    assert len(calls) == 21 and max(calls) < DAY
    assert m._build(DAY) == json.loads((m.ROOT / "latest.json").read_bytes())
    assert len(calls) == 21
    clock[0] = clock[0].replace(hour=16)
    assert m.feed()["ended"]
    clock[0] += m.DAY
    assert m.feed()["status"] == "building" and not m.feed()["rows"]


def test_missing_file_does_not_publish_a_shortened_or_old_list(clock, monkeypatch):
    def unavailable(*args):
        raise ValueError("no file")
    monkeypatch.setattr(m, "_load", unavailable)
    m._worker(DAY)
    assert m.feed()["status"] == "unavailable"
    assert m.feed()["rows"] == [] and not (m.ROOT / "latest.json").exists()
