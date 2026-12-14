"""Saved screens use the same parser and unknown-value semantics as ad hoc queries."""
import pytest

import fundamentals_query as q
import screen_history as history


FRIDAY = "2026-12-11"
MONDAY = "2026-12-14"
RULE = "Relative strength rank > 80\nPrice vs DMA 50 > 0\nPrice vs DMA 200 > 0"


def row(symbol, rank, day=MONDAY, **extra):
    return dict(symbol=symbol, name=symbol, rs_rank=rank, tech_date=day,
                price_vs_dma_50=2, price_vs_dma_200=6, **extra)


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setattr(q, "chart_note", lambda used: None)
    monkeypatch.setattr(q, "snapshot", lambda: ([row("LIVE", 90)], "live"))


def write(day, rows, time="16:00"):
    history.record(day, day + "T" + time, rows, q.FIELD_BY_ID)


def test_two_dates_repeated_scan_and_restart(db):
    assert history.pair([]) is None
    write(FRIDAY, [row("A", 79, FRIDAY)])
    write(FRIDAY, [row("A", 78, FRIDAY)], "17:00")
    assert history.pair([]) is None
    assert q.run(RULE, changes="new")["results"][0]["symbol"] == "LIVE"
    write(MONDAY, [row("A", 86)])
    write(MONDAY, [row("A", 20)], "15:00")
    result = q.run(RULE, changes="new")
    assert result["count"] == 1
    first = result["results"][0]["change"]
    assert first["before"]["rs_rank"] == 78
    assert first["rules"] == [{"rule": "Relative strength rank > 80", "was": False, "is": True}]
    assert "changes" not in q.run(RULE)
    write("2026-12-15", [row("A", 85, "2026-12-15")])
    assert history.pair([])[:2] == ("2026-12-15", MONDAY)
    assert q.run(RULE, changes="still")["count"] == 1


def test_missing_partial_and_stale_are_not_transitions(db):
    write(FRIDAY, [row(s, r, FRIDAY) for s, r in
                   [("A", 79), ("B", 90), ("C", 86), ("D", None), ("E", 89), ("G", 88), ("H", 82)]])
    write(MONDAY, [row("A", 86), row("B", 77), row("C", 88), row("D", 91),
                   row("E", None), row("F", 93), row("G", 72, FRIDAY)])
    out = q.run(RULE, changes="all", limit=1)
    assert out["changes"] == {"day": MONDAY, "prior": FRIDAY, "view": "all", "all": 4,
                               "still": 1, "new": 1, "dropped": 1, "unverified": 2}
    assert out["count"] == 4 and len(out["results"]) == 1
    dropped = q.run(RULE, changes="dropped")
    assert [r["symbol"] for r in dropped["results"]] == ["B"]
    assert dropped["results"][0]["change"]["rules"][0]["is"] is False
    assert q.change_counts([RULE, "Bad field > 7"])["counts"] == [1, None]
    page = q.run(RULE, changes="unverified", sort="rs_rank", order="asc", offset=1, limit=1)
    assert page["results"][0]["symbol"] == "F"
    assert page["results"][0]["change"] == {"status": "unverified"}


def test_fundamentals_compound_conditions_and_no_remaining_matches(db):
    write(FRIDAY, [row("A", 72, FRIDAY, roe=21, roce=18, sector="Auto")])
    write(MONDAY, [row("A", 72, roe=14, roce=19, sector="Auto")])
    rule = '(ROE > ROCE OR ROE > 25) AND NOT (Sector = "IT")'
    result = q.run(rule, changes="dropped")
    assert result["changes"]["all"] == 0
    assert result["results"][0]["change"]["rules"] == [
        {"rule": "ROE > ROCE", "was": True, "is": False}]
    assert q.run("ROCE > 18", changes="new")["count"] == 1
    assert q.change_counts(["ROCE > 18", rule])["counts"] == [1, 0]


def test_scan_race_and_failed_write_preserve_baseline(db, monkeypatch):
    write(FRIDAY, [row("A", 74, FRIDAY)])
    versions = iter([1, 2])
    monkeypatch.setattr(q.technicals, "version", lambda: next(versions))
    monkeypatch.setattr(q.technicals, "load", lambda: {"as_of": MONDAY})
    q.capture_scan()
    assert history.pair([]) is None
    monkeypatch.setattr(q.technicals, "version", lambda: 3)
    q.capture_scan()
    assert history.pair([])[:2] == (MONDAY, FRIDAY)
    with pytest.raises(ValueError):
        write("2026-12-15", [row("BROKEN", float("nan"))])
    assert history.pair([])[:2] == (MONDAY, FRIDAY)
