"""
The screener's price side (technicals.py), on charts built to a known shape.

What is pinned here is what a market-wide list depends on and one stock's
page does not: that a split is not read as a crash, that a breakout is the
bar that broke and no bar after it, that a week still trading is not a weekly
candle, and that a company the scan never read is unknown to a chart query
and not a failure of it.
"""
import datetime as dt
import json

import numpy as np
import pandas as pd
import pytest

from conftest import ohlcv, ramp, arc

import fundamentals_query as Q
import technicals as T


def _seeded(closes, seed=7, volume=None):
    rng = np.random.default_rng(seed)
    closes = np.asarray(closes, dtype=float)
    n = len(closes)
    if volume is None:
        volume = rng.integers(800_000, 1_200_000, n).astype(float)
    return ohlcv(closes * (1 + rng.normal(0, 0.004, n)), volume=volume)


CUP = ramp(80, 100, 60) + arc(100, 74, 70) + ramp(100, 92, 12) + ramp(92, 96, 4)


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(T, "STORE", str(tmp_path / "technicals.json"))
    T._mem.update(mtime=None, data=None)
    return T


# --- splits and bonuses ------------------------------------------------------

def _with_action(ratio, at=150, n=300):
    """A flat ₹200 stock that has a split or bonus of `ratio` at bar `at`."""
    close = np.full(n, 200.0)
    close[at:] *= ratio
    df = ohlcv(close)
    df.iloc[at, df.columns.get_loc("Open")] = 200.0 * ratio      # it OPENS at the new price
    df.loc[df.index[at:], "Volume"] = 1_000_000.0 / ratio
    return df


@pytest.mark.parametrize("ratio", [0.5, 0.2, 2 / 3, 0.1])
def test_a_split_or_bonus_is_taken_out_and_the_series_is_in_todays_shares(ratio):
    adj, events = T.adjust(_with_action(ratio))
    assert [round(f, 3) for _d, f in events] == [round(ratio, 3)]
    assert adj["Close"].min() == pytest.approx(200 * ratio)
    assert adj["Close"].max() == pytest.approx(200 * ratio)          # no step left in it
    assert adj["Volume"].iloc[0] == pytest.approx(1_000_000.0 / ratio)


def test_a_gap_no_ratio_explains_is_left_as_the_move_it_was():
    df = _with_action(1.31)                 # opened 31% up: not a split, not a bonus
    adj, events = T.adjust(df)
    assert events == []
    assert adj["Close"].iloc[0] == 200.0 and adj["Close"].iloc[-1] == pytest.approx(262.0)


def test_an_ordinary_bad_day_is_not_an_action():
    close = np.full(300, 200.0)
    close[150:] *= 0.86                     # 14% down at the open: inside the band
    df = ohlcv(close)
    df.iloc[150, df.columns.get_loc("Open")] = 172.0
    assert T.adjust(df)[1] == []


def test_an_unadjusted_bonus_would_otherwise_be_a_52_week_low():
    """The reason adjust() exists: the same bars, read raw and read adjusted."""
    close = np.asarray(ramp(180, 200, 300))                 # a quiet climb, then a 1:1 bonus
    close[298:] *= 0.5
    df = ohlcv(close)
    df.iloc[298, df.columns.get_loc("Open")] = close[298]
    raw = T._clean(df)
    assert [e["key"] for e in T.plain_breakouts(raw, 298)] == ["low_52w"]
    adj, _ = T.adjust(df)
    assert T.plain_breakouts(adj, 298) == []
    assert 0 < T.read(df)["f"]["ret_1m"] < 3


# --- the figures -------------------------------------------------------------

def test_the_figures_of_a_steady_climb():
    f = T.read(ohlcv(ramp(100, 200, 300)))["f"]
    assert f["ret_1y"] == pytest.approx((200 / ohlcv(ramp(100, 200, 300))["Close"].iloc[-251] - 1) * 100, abs=0.01)
    assert f["price_vs_dma_50"] > 0 and f["price_vs_dma_200"] > f["price_vs_dma_50"]
    assert f["dma_50"] > f["dma_200"]
    assert f["from_52w_high"] == pytest.approx(1.96, abs=0.01)      # the bar's own 2% wick
    assert f["rsi"] == 100.0
    assert f["volume_ratio"] == 1.0


def test_a_52_week_figure_needs_52_weeks():
    f = T.read(ohlcv(ramp(100, 150, 200)))["f"]
    assert f["high_52w"] is None and f["from_52w_high"] is None and f["ret_1y"] is None
    assert f["dma_200"] is not None and f["ret_6m"] is not None


def test_too_little_history_says_nothing():
    assert T.read(ohlcv(ramp(100, 120, T.MIN_BARS - 1))) is None
    assert T.read(None) is None


def test_todays_half_made_bar_is_dropped_when_asked():
    df = ohlcv(ramp(100, 200, 300))
    today = pd.Timestamp(df.index[-1]).date().isoformat()
    assert T.read(df, drop_partial=True, today=today)["asof"] == pd.Timestamp(df.index[-2]).date().isoformat()
    assert T.read(df, drop_partial=False, today=today)["asof"] == today


# --- a breakout is the bar that broke ---------------------------------------

def test_a_pattern_breaks_out_on_one_bar_and_on_no_bar_after():
    df = _seeded(CUP + [97, 98, 104, 105, 106])
    n, first = len(df), len(CUP)
    hits = {b: T.breakout_at(df, b, T.DETECT_DAILY) for b in range(first - 3, n)}
    on = [b for b, evs in hits.items() if any(e["key"] == "cup_and_handle" for e in evs)]
    assert on == [first + 2]                                # the 104 bar, and only that one
    ev = [e for e in hits[first + 2] if e["key"] == "cup_and_handle"][0]
    assert ev["side"] == "up" and ev["stop"] < ev["trigger"] < ev["target"]
    assert df["Close"].iloc[first + 1] <= ev["trigger"] < df["Close"].iloc[first + 2]


def test_the_trigger_was_drawn_before_the_bar_that_broke_it():
    """Nothing about the level may be learned from the breakout bar: the same
    event comes out when every later bar is cut away."""
    df = _seeded(CUP + [97, 98, 104, 105, 106])
    b = len(CUP) + 2
    whole = [e for e in T.breakout_at(df, b, T.DETECT_DAILY) if e["key"] == "cup_and_handle"][0]
    cut = [e for e in T.breakout_at(df.iloc[:b + 1], b, T.DETECT_DAILY) if e["key"] == "cup_and_handle"][0]
    assert whole == cut


def test_a_fresh_breakout_is_listed_with_its_age_and_an_old_one_is_not():
    fresh = T.recent_breakouts(_seeded(CUP + [97, 98, 104, 105, 106]), "1D", T.DETECT_DAILY)
    cup = [e for e in fresh if e["key"] == "cup_and_handle"]
    assert len(cup) == 1 and cup[0]["age"] == 2 and cup[0]["tf"] == "1D"
    old = T.recent_breakouts(_seeded(CUP + [97, 98, 104] + ramp(105, 112, 8)), "1D", T.DETECT_DAILY)
    assert not [e for e in old if e["key"] == "cup_and_handle"]


def test_a_breakout_that_fell_back_is_not_listed():
    df = _seeded(CUP + [97, 98, 104, 99, 98])
    assert not [e for e in T.recent_breakouts(df, "1D", T.DETECT_DAILY) if e["key"] == "cup_and_handle"]


def test_a_forming_pattern_says_how_far_its_trigger_is_and_a_distant_one_is_left_out():
    near = T.forming_now(_seeded(CUP + [97, 98, 100]), T.DETECT_DAILY)
    cup = [p for p in near if p["key"] == "cup_and_handle"]
    assert cup and cup[0]["lean"] == "bullish" and 0 < cup[0]["gap_pct"] < 6
    far = T.forming_now(_seeded(CUP), T.DETECT_DAILY)          # 96 against a trigger near 102
    for p in far:
        last = 96.0
        assert abs(p["trigger"] - last) / last * 100 < 12


def test_noise_breaks_out_of_very_little():
    """A random walk must not be a stream of pattern breakouts."""
    rng = np.random.default_rng(11)
    df = ohlcv(100 * np.exp(np.cumsum(rng.normal(0, 0.012, 700))))
    n = sum(len(T.breakout_at(df, b, T.DETECT_DAILY)) for b in range(300, 700))
    assert n < 40                                           # under one bar in ten


# --- the three plain events --------------------------------------------------

def test_a_52_week_high_counts_once_not_every_day_of_the_run():
    close = ramp(100, 140, 200) + ramp(140, 120, 60) + ramp(120, 139, 30) + [141, 142, 143, 144]
    df = ohlcv(close)
    first = len(close) - 4
    assert "high_52w" in [e["key"] for e in T.plain_breakouts(df, first)]
    for b in range(first + 1, len(close)):
        assert "high_52w" not in [e["key"] for e in T.plain_breakouts(df, b)]


def test_a_tight_range_broken_upward_and_a_loose_one_that_is_not_a_range():
    flat = list(100 + 2 * np.sin(np.arange(300) / 3.0))
    df = ohlcv(flat + [106.5])
    assert "range_breakout" in [e["key"] for e in T.plain_breakouts(df, len(df) - 1)]
    wild = list(100 + 25 * np.sin(np.arange(300) / 9.0))
    df = ohlcv(wild + [131])
    assert "range_breakout" not in [e["key"] for e in T.plain_breakouts(df, len(df) - 1)]


def test_the_200_day_average_reclaimed_after_a_spell_below_it():
    close = ramp(150, 100, 260) + [100] * 30 + [128]
    df = ohlcv(close)
    keys = [e["key"] for e in T.plain_breakouts(df, len(df) - 1)]
    assert "dma200_reclaim" in keys
    assert "dma200_reclaim" not in [e["key"] for e in T.plain_breakouts(df, len(df) - 2)]


# --- weeks -------------------------------------------------------------------

def test_a_week_still_trading_is_not_a_weekly_candle():
    wed = ohlcv(ramp(100, 200, 300), end=pd.Timestamp("2026-12-02"))     # a Wednesday
    fri = ohlcv(ramp(100, 200, 300), end=pd.Timestamp("2026-12-04"))     # a Friday
    assert T.weekly(wed).index[-1] == pd.Timestamp("2026-11-27")
    assert T.weekly(fri).index[-1] == pd.Timestamp("2026-12-04")
    w = T.weekly(fri)
    assert w["High"].iloc[-1] == fri["High"].iloc[-5:].max()
    assert w["Volume"].iloc[-1] == fri["Volume"].iloc[-5:].sum()


def test_weekly_events_need_eighty_weeks_and_are_marked_weekly():
    short = T.read(ohlcv(ramp(100, 200, 300)))
    assert all(p["tf"] == "1D" for p in short["forming"] + short["breakouts"])
    weeks = ramp(80, 100, 60) + arc(100, 74, 70) + ramp(100, 92, 12) + ramp(92, 96, 4) + [97, 98, 104]
    daily = np.repeat(np.asarray(weeks, dtype=float), 5)
    df = _seeded(daily)
    df.index = pd.date_range(end=pd.Timestamp("2026-12-04"), periods=len(df), freq="B")
    out = T.read(df, today="2026-12-07")
    assert any(e["tf"] == "1W" and e["key"] == "cup_and_handle" for e in out["breakouts"])


# --- the store, and the rank -------------------------------------------------

def _rows(n=60):
    rows = {}
    for i in range(n):
        r = T.read(ohlcv(ramp(100, 100 + 3 * i, 300)))
        rows["S%02d" % i] = r
    return rows


def test_relative_strength_is_a_rank_from_1_to_99_across_what_was_read(store):
    rows = _rows()
    assert store.bank(rows) == 60
    got = store.load()
    ranks = [got["rows"]["S%02d" % i]["f"]["rs_rank"] for i in range(60)]
    assert ranks == sorted(ranks) and ranks[0] == 1 and ranks[-1] == 99
    assert got["count"] == 60 and got["as_of"] == rows["S00"]["asof"]


def test_too_few_stocks_to_rank_is_no_rank(store):
    store.bank(_rows(5))
    assert all(r["f"]["rs_rank"] is None for r in store.load()["rows"].values())


def test_a_pass_that_stopped_early_adds_to_the_last_one(store):
    store.bank(_rows(40))
    part = {k: v for k, v in _rows(40).items() if k < "S10"}
    part["NEW"] = T.read(ohlcv(ramp(100, 150, 300)))
    store.bank(part, merge=True)
    assert store.load()["count"] == 41
    store.bank(part)                         # a full pass replaces
    assert store.load()["count"] == 11


def test_nothing_stored_yet_is_empty_not_an_error(store):
    assert store.load() == {"as_of": None, "built_utc": None, "count": 0, "rows": {}}
    assert store.version() is None
    assert store.bank({"A": None}) == 0


def test_a_stored_file_is_plain_json(store):
    store.bank(_rows(25))
    with open(store.STORE, encoding="utf-8") as fh:
        blob = json.load(fh)
    assert set(blob) == {"as_of", "built_utc", "count", "rows"}


# --- the screener reads it ---------------------------------------------------

def _company(symbol, **k):
    return dict({"symbol": symbol, "name": symbol, "industry": "Test", "roe": 20.0,
                 "market_cap": 5000.0, "price": 100.0}, **k)


def test_a_chart_query_and_an_accounts_query_are_one_query():
    cup = T.read(_seeded(CUP + [97, 98, 104, 105, 106]))
    flat = T.read(ohlcv([100.0] * 300))
    rows = Q.add_technicals([_company("CUP"), _company("FLAT"), _company("UNSCANNED", roe=30.0)],
                            {"CUP": cup, "FLAT": flat})
    out = Q.run_rows(rows, 'ROE > 15 AND Breakout contains "cup"')
    assert [r["symbol"] for r in out["results"]] == ["CUP"]
    assert out["results"][0]["tech_date"] == cup["asof"]
    assert "broke up 2 sessions ago" in rows[0]["breakout"]
    assert rows[0]["breakout_age"] == 2


def test_a_stock_that_was_read_and_has_no_breakout_is_a_no_not_a_gap():
    flat = T.read(ohlcv([100.0] * 300))
    rows = Q.add_technicals([_company("FLAT"), _company("UNSCANNED")], {"FLAT": flat})
    out = Q.run_rows(rows, 'Breakout contains "broke up"')
    assert out["count"] == 0 and out["unknown"] == 1          # only the one the scan never read
    out = Q.run_rows(rows, 'NOT Breakout contains "broke up"')
    assert [r["symbol"] for r in out["results"]] == ["FLAT"]


def test_a_company_the_scan_never_read_is_unknown_not_a_failure():
    rows = Q.add_technicals([_company("A"), _company("B")], {"A": T.read(ohlcv(ramp(100, 200, 300)))})
    out = Q.run_rows(rows, "Price vs DMA 200 > 0")
    assert [r["symbol"] for r in out["results"]] == ["A"]
    assert out["unknown"] == 1                              # B was not screened out; it could not be read
    out = Q.run_rows(rows, "NOT Price vs DMA 200 > 0")
    assert out["count"] == 0 and out["unknown"] == 1


def test_a_chart_only_query_opens_on_chart_columns():
    rows = Q.add_technicals([_company("A")], {"A": T.read(ohlcv(ramp(100, 200, 300)))})
    chart = [c["id"] for c in Q.run_rows(rows, "RSI > 50")["columns"]]
    assert chart[0] == "rsi" and "rs_rank" in chart and "roce" not in chart
    mixed = [c["id"] for c in Q.run_rows(rows, "RSI > 50 AND ROE > 10")["columns"]]
    assert "roce" in mixed and "rs_rank" not in mixed


def test_every_chart_field_can_be_typed_by_its_label_and_none_starts_with_a_digit():
    for fid in Q.TECH_FIELDS:
        f = Q.FIELD_BY_ID[fid]
        assert not f["label"][0].isdigit(), f["label"]
        op = 'contains "x"' if f["unit"] == "text" else "> 0"
        tree, used = Q.parse("%s %s" % (f["label"], op))
        assert used == [fid]


def test_no_two_fields_answer_to_the_same_name():
    seen = {}
    for fid, label, _u, _g, _d, aliases in Q.FIELDS:
        for name in [fid, label] + list(aliases):
            assert seen.setdefault(Q._norm(name), fid) == fid, name


def test_the_words_a_row_is_searched_in():
    evs = [{"key": "cup_and_handle", "detector": "cup_and_handle", "name": "Cup and handle",
            "side": "up", "age": 0, "tf": "1D", "grade": "unproven"},
           {"key": "high_52w", "detector": "high_52w", "name": "52-week high", "side": "up",
            "age": 3, "tf": "1D"},
           {"key": "double_bottom", "detector": "double_bottom", "name": "Double bottom",
            "side": "up", "age": 1, "tf": "1W"}]
    assert T.breakout_text(evs, "1D") == ("Cup and handle, broke up today · "
                                          "52-week high, 3 sessions ago")
    assert T.breakout_text(evs, "1W") == "Double bottom, broke up 1 week ago"
    assert T.breakout_text([], "1D") is None
    ps = [{"name": "Rectangle range", "gap_pct": 3.2, "tf": "1D"},
          {"name": "Ascending triangle", "gap_pct": 1.8, "tf": "1D"}]
    assert T.forming_text(ps, "1D") == ("Ascending triangle, 1.8% from trigger · "
                                        "Rectangle range, 3.2% from trigger")


# --- the grade, and what a chart query is told about its own evidence --------

STATS = {"built": "2026-12-07",
         "method": {"from": "2016-01-04", "to": "2026-12-04", "stocks": 685, "split": "2022-01-01",
                    "cost_pct_round_trip": 0.49},
         "relative_strength": {"1D": {"horizon_bars": 20, "fifths": [
             {"fifth": k, "lead": v, "h1": v, "h2": v, "t": 3.0, "months_ahead_pct": 50.0}
             for k, v in ((1, -0.5), (2, -0.4), (3, -0.2), (4, 0.2), (5, 0.9))]}},
         "events": {"1D": {
             "high_52w:up": {"name": "52-week high", "side": "up", "horizon_bars": 20, "n": 9000,
                             "ret": 2.5, "lead": 0.4, "edge": -0.05, "rose_pct": 55.0,
                             "verdict": "unproven", "enough": True},
             "rectangle_range:down": {"name": "Rectangle range", "side": "down", "horizon_bars": 20,
                                      "n": 870, "ret": -0.2, "lead": -1.05, "edge": -0.66,
                                      "rose_pct": 47.0, "verdict": "proven", "enough": True},
             "cup_and_handle:up": {"name": "Cup and handle", "side": "up", "horizon_bars": 20,
                                   "n": 1030, "ret": 1.4, "lead": -0.78, "edge": -0.78,
                                   "rose_pct": 49.9, "verdict": "contrary", "enough": True}}}}


def test_a_grade_is_the_replays_verdict_and_nothing_kinder(monkeypatch):
    monkeypatch.setattr(T, "_stats", lambda: STATS)
    assert T.grade({"key": "rectangle_range", "side": "down", "tf": "1D"}) == "proven"
    assert T.grade({"key": "cup_and_handle", "side": "up", "tf": "1D"}) == "contrary"
    assert T.grade({"key": "high_52w", "side": "up", "tf": "1D"}) == "unproven"
    # The other direction, the other timeframe and a kind never measured are not proven by association.
    assert T.grade({"key": "rectangle_range", "side": "up", "tf": "1D"}) == "unproven"
    assert T.grade({"key": "rectangle_range", "side": "down", "tf": "1W"}) == "unproven"
    assert T.grade({"key": "never_measured", "side": "up", "tf": "1D"}) == "unproven"
    monkeypatch.setattr(T, "_stats", lambda: {})
    assert T.grade({"key": "rectangle_range", "side": "down", "tf": "1D"}) == "unproven"


def test_the_verdict_is_written_where_a_query_can_search_for_it():
    evs = [{"key": "rectangle_range", "detector": "rectangle", "name": "Rectangle range", "side": "down",
            "age": 0, "tf": "1D", "grade": "proven"},
           {"key": "cup_and_handle", "detector": "cup_and_handle", "name": "Cup and handle", "side": "up",
            "age": 1, "tf": "1D", "grade": "contrary"},
           {"key": "high_52w", "detector": "high_52w", "name": "52-week high", "side": "up",
            "age": 2, "tf": "1D", "grade": "unproven"}]
    assert T.breakout_text(evs, "1D") == (
        "Rectangle range, broke down today (record: followed through) · "
        "Cup and handle, broke up 1 session ago (record: lagged) · "
        "52-week high, 2 sessions ago")


def test_the_record_is_the_replay_with_nothing_left_out(monkeypatch):
    monkeypatch.setattr(T, "_stats", lambda: STATS)
    rec = T.record()
    assert (rec["from"], rec["to"], rec["stocks"], rec["split"], rec["cost_pct"]) == (
        "2016-01-04", "2026-12-04", 685, "2022-01-01", 0.49)
    assert [k["key"] for k in rec["kinds"]] == ["high_52w", "cup_and_handle", "rectangle_range"]   # most seen first
    by = {k["key"]: k for k in rec["kinds"]}
    # The kinds that failed are in the list, and say so.
    assert by["high_52w"]["verdict"] == "unproven" and by["high_52w"]["edge"] == -0.05
    assert by["cup_and_handle"]["verdict"] == "contrary"
    assert [f["lead"] for f in rec["strength"][0]["fifths"]] == [-0.5, -0.4, -0.2, 0.2, 0.9]
    json.dumps(rec, allow_nan=False)


def test_no_replay_committed_is_an_empty_record(monkeypatch):
    monkeypatch.setattr(T, "_stats", lambda: {})
    assert T.record()["kinds"] == [] and T.record()["strength"] == []


def test_the_committed_replay_is_one_this_code_can_read():
    """pattern_stats.json is written by research/patterns_lab.py and read here."""
    rec = T.record()
    assert len(rec["kinds"]) >= 20 and len(rec["strength"]) == 2
    for k in rec["kinds"]:
        assert k["verdict"] in ("proven", "contrary", "unproven")
        assert k["tf"] in ("1D", "1W") and k["side"] in ("up", "down") and k["n"] >= 30
        for fig in ("ret", "lead", "edge", "rose_pct"):
            assert isinstance(k[fig], (int, float)), (k["key"], fig)
    for part in rec["strength"]:
        assert [f["fifth"] for f in part["fifths"]] == [1, 2, 3, 4, 5]
    # The finding the page's wording rests on. If a new replay changes it, the
    # cards in frontend/query.js that say so have to change with it.
    for part in rec["strength"]:
        top = part["fifths"][-1]
        assert top["h1"] > 0 and top["h2"] > 0
    assert not [k for k in rec["kinds"] if k["side"] == "up" and k["verdict"] == "proven"]


def test_a_chart_query_is_told_which_scan_answered_it(store, monkeypatch):
    monkeypatch.setattr(T, "_stats", lambda: STATS)
    store.bank(_rows(25))
    note = Q.chart_note(["roe", "rsi"])
    assert note["scanned"] == 25 and note["as_of"] and "not a recommendation" in note["notice"]
    assert note["record"]["kinds"] and note["record"]["strength"]
    assert Q.chart_note(["roe", "pe"]) is None                 # an accounts query says nothing of it
