"""
Price action setups (price_action.py).

What matters is that a row on the page means what it says:

  * a setup is only found at a key zone, in a trend that allows it;
  * a trigger candle is read by the rule as written (a hammer closes in the
    top quarter with a long lower wick), and a setup without one is
    "watching", not "forming";
  * a breakout is listed only after a buildup or higher lows, never out of
    nowhere, and not once it has already run;
  * the stop sits an ATR beyond the level, and a stop too far away means no
    row at all;
  * a falling-price setup is the rising one upside down, nothing more;
  * today's unfinished candle is "forming", a closed one is "confirmed", and
    a half-formed candle is never filed as a closed bar.
"""
import datetime as dt

import numpy as np
import pandas as pd
import pytest

import price_action as pa

IST = pa.IST
DAY = dt.date(2026, 11, 17)          # a Tuesday


def at(h, m, day=DAY):
    return dt.datetime(day.year, day.month, day.day, h, m, tzinfo=IST)


def bars(closes, wick=0.4):
    """[o, h, l, c] rows: each bar opens on the close before it."""
    out, prev = [], closes[0]
    for c in closes:
        out.append([prev, max(prev, c) + wick, min(prev, c) - wick, c])
        prev = c
    return out


def zone(lo, hi, touches=3, strength=80, key=True):
    return {"lo": lo, "hi": hi, "strength": strength, "touches": touches, "key": key}


def ctx(prior, zones, trend="up", atr=2.0):
    return {"bars": prior, "zones": zones, "trend": trend, "atr": atr,
            "trend_note": "Uptrend." if trend == "up" else "Not up.", "close": prior[-1][3]}


# An uptrend that crossed 121 long ago, went sideways under 132, and has
# pulled back to 122: support at 119-121 below, resistance at 134-136 above.
UP = bars(list(np.linspace(100, 130, 24)) + [128, 131, 127, 131.5, 128, 131, 127.5, 131, 128.5,
                                              131.2, 129, 131, 128, 130] + [128, 126.5, 125, 124, 123, 122])
SUPPORT, CEILING = zone(119, 121), zone(134, 136)
HAMMER = [122.2, 122.9, 119.5, 122.7]
RED = [122.0, 122.3, 120.6, 120.9]


@pytest.fixture(autouse=True)
def fresh(monkeypatch, tmp_path):
    monkeypatch.setattr(pa, "FEED_FILE", str(tmp_path / "pa_feed.json"))
    monkeypatch.setattr(pa, "_mem", {"feed": None})
    monkeypatch.setattr(pa, "_live", {"snap": None, "at": 0.0, "day": None})
    monkeypatch.setattr(pa, "_cache", {"at": 0.0, "key": None, "board": None})


def one(rows, side="bullish"):
    hit = [r for r in rows if r["side"] == side]
    assert hit, f"no {side} setup in {[(r['side'], r['setup']) for r in rows]}"
    return hit[0]


# ---------------------------------------------------------------------------
# Pullback
# ---------------------------------------------------------------------------

def test_hammer_at_support_in_an_uptrend_has_all_four():
    r = one(pa.setups("X", ctx(UP, [SUPPORT, CEILING]), live=HAMMER, forming=True))
    assert r["setup"] == "pullback" and r["title"] == "Pullback to support"
    assert r["status"] == "forming" and r["trigger"] == "hammer"
    assert r["ticks"] == {"m": True, "a": True, "e": True, "x": True} and r["score"] == 4
    # one ATR under the lower of the candle's low and the zone's floor
    assert r["stop"] == pytest.approx(119 - 2.0)
    assert r["target"] == pytest.approx(134)             # just before the ceiling
    assert r["rr"] == pytest.approx((134 - 122.7) / (122.7 - 117), abs=0.05)


def test_the_same_candle_closed_is_confirmed():
    r = one(pa.setups("X", ctx(UP + [HAMMER], [SUPPORT, CEILING])))
    assert r["status"] == "confirmed"
    # the day's move is measured from the bar before the hammer
    assert r["change_pct"] == pytest.approx((122.7 - 122) / 122 * 100, abs=0.01)


def test_no_trigger_candle_is_watching_not_forming():
    r = one(pa.setups("X", ctx(UP, [SUPPORT, CEILING]), live=RED, forming=True))
    assert r["status"] == "watching" and r["trigger"] is None
    assert r["ticks"]["e"] is False and r["score"] == 3
    assert any("No trigger candle yet" in w for w in r["why"])


def test_a_small_candle_is_not_a_hammer():
    tiny = [121.0, 121.2, 120.5, 121.15]                 # hammer-shaped, a third of an ATR tall
    r = one(pa.setups("X", ctx(UP, [SUPPORT, CEILING]), live=tiny, forming=True))
    assert r["trigger"] is None


def test_engulfing_candle_is_a_trigger():
    prior = UP + [[122.0, 122.4, 120.4, 120.8]]          # a red bar into the zone
    green = [120.7, 123.0, 120.3, 122.8]                 # opens under its close, closes over its open
    r = one(pa.setups("X", ctx(prior, [SUPPORT, CEILING]), live=green, forming=True))
    assert r["trigger"] == "bullish engulfing" and r["status"] == "forming"


def test_no_pullback_is_bought_in_a_downtrend():
    rows = pa.setups("X", ctx(UP, [SUPPORT, CEILING], trend="down"), live=HAMMER, forming=True)
    assert not [r for r in rows if r["side"] == "bullish"]


def test_sideways_market_calls_it_the_bottom_of_the_range():
    r = one(pa.setups("X", ctx(UP, [SUPPORT, CEILING], trend="side"), live=HAMMER, forming=True))
    assert r["setup"] == "range_low" and r["title"] == "At the bottom of its range"


def test_a_zone_that_is_not_key_builds_nothing():
    rows = pa.setups("X", ctx(UP, [dict(SUPPORT, key=False), CEILING]), live=HAMMER, forming=True)
    assert not [r for r in rows if r["side"] == "bullish"]


def test_a_stop_too_far_away_is_not_listed():
    # the same chart with an ATR of 9: the stop is more than 8% under the entry
    rows = pa.setups("X", ctx(UP, [SUPPORT, CEILING], atr=9.0),
                     live=[122.5, 128.0, 112.0, 127.5], forming=True)
    assert not [r for r in rows if r["side"] == "bullish"]


def test_a_near_ceiling_loses_the_exit_tick():
    near = zone(125, 127)
    r = one(pa.setups("X", ctx(UP, [SUPPORT, near]), live=HAMMER, forming=True))
    assert r["ticks"]["x"] is False and r["rr"] < 1
    assert any("reward is only" in w for w in r["warn"])


def test_break_and_retest_is_named():
    # 16 closes under 121, a close through it, a run to 128, and back onto it
    prior = bars([118, 119, 120, 119, 118.5, 119.5, 120, 119, 118, 119, 120, 119.5, 119, 120,
                  119, 120, 119.5, 120, 119, 120, 119.5, 120.5, 120, 119, 120, 119.5, 120,
                  119, 120, 120.5, 123.5, 125, 127, 128, 126, 124.5, 123, 122])
    r = one(pa.setups("X", ctx(prior, [SUPPORT, CEILING]), live=HAMMER, forming=True))
    assert r["setup"] == "retest" and r["title"] == "Break and retest"
    assert any("closed through" in w for w in r["why"])


# ---------------------------------------------------------------------------
# Breakout
# ---------------------------------------------------------------------------

LID = zone(119.5, 120.5)
BUILDUP = bars(list(np.linspace(100, 118, 28)) + [118.6, 119.4, 118.2, 119.5, 118.4, 119.6,
                                                   118.5, 119.4, 118.7, 119.5], wick=0.2)
STRAIGHT = bars(list(np.linspace(80, 119, 38)), wick=0.2)


def test_breakout_after_a_buildup_is_listed_with_an_open_road():
    r = one(pa.setups("X", ctx(BUILDUP, [LID], atr=1.2), live=[119.6, 121.8, 119.4, 121.5], forming=True))
    assert r["setup"] == "breakout" and r["status"] == "forming"
    assert r["target"] is None and r["rr"] is None        # nothing overhead
    assert r["ticks"]["x"] is True
    low = min(b[2] for b in BUILDUP[-8:])
    assert r["stop"] <= low - 1.0                         # under the buildup, with room
    assert any("buildup" in w for w in r["why"])


def test_under_the_lid_is_coiling_and_waits_for_the_close_above():
    r = one(pa.setups("X", ctx(BUILDUP, [LID], atr=1.2), live=[119.5, 120.4, 119.2, 119.9], forming=True))
    assert r["setup"] == "coiled" and r["status"] == "watching"
    assert r["entry"] == pytest.approx(120.5)             # the level, not the last price


def test_breakout_out_of_nowhere_is_not_listed():
    rows = pa.setups("X", ctx(STRAIGHT, [LID], atr=1.2), live=[119.6, 121.8, 119.4, 121.5], forming=True)
    assert not [r for r in rows if r["setup"] in ("breakout", "coiled")]


def test_a_breakout_that_has_already_run_is_not_chased():
    rows = pa.setups("X", ctx(BUILDUP, [LID], atr=1.2), live=[120.0, 124.2, 119.9, 124.0], forming=True)
    assert not [r for r in rows if r["setup"] == "breakout"]


def test_higher_lows_into_a_ceiling_count_as_strength():
    climb = bars([100, 104, 108, 112, 116, 119, 117, 114, 111, 109, 112, 115, 118, 119.5, 117, 114.5,
                  113, 115, 117.5, 119.6, 118, 116.5, 116, 117.5, 119, 119.7, 118.6, 118.2, 119, 119.4,
                  119.2, 119.5], wick=0.2)
    assert pa._higher_lows(np.asarray(climb, dtype=float), 119.5, 120.5, 1.2) is not None
    r = one(pa.setups("X", ctx(climb, [LID], atr=1.2), live=[119.5, 121.6, 119.3, 121.4], forming=True))
    assert r["setup"] == "breakout" and any("higher lows" in w for w in r["why"])


# ---------------------------------------------------------------------------
# False break
# ---------------------------------------------------------------------------

FLOOR, ROOF = zone(100, 101), zone(109, 110)
RANGE = bars([104, 106, 108, 109, 107, 105, 103, 101.5, 102.5, 104, 106, 108, 109, 107.5, 106, 104,
              102, 101.2, 102.4, 104, 106, 108, 108.8, 107, 105, 103.5, 102, 101.4, 102.2, 103.5,
              104, 103, 102, 101.6, 101.8])
SPRING = [101.6, 102.6, 98.6, 102.3]                      # under the floor and back above it


def test_false_break_below_support_is_a_setup_in_itself():
    r = one(pa.setups("X", ctx(RANGE, [FLOOR, ROOF], trend="side", atr=1.5), live=SPRING, forming=True))
    assert r["setup"] == "false_break" and r["ticks"]["e"] is True
    assert r["stop"] == pytest.approx(98.6 - 1.5)
    assert any("only counts if the candle still closes" in w for w in r["why"])


def test_a_floor_already_lost_is_not_a_false_break():
    lost = RANGE[:-3] + bars([101.8, 99.2, 99.0, 99.4])[1:]      # three closes under 100
    rows = pa.setups("X", ctx(lost, [FLOOR, ROOF], trend="side", atr=1.5), live=SPRING, forming=True)
    assert not [r for r in rows if r["setup"] == "false_break"]


# ---------------------------------------------------------------------------
# The mirror
# ---------------------------------------------------------------------------

def flip(rows, k=300.0):
    return [[k - o, k - low, k - h, k - c] for o, h, low, c in rows]


def test_a_bearish_setup_is_the_bullish_one_upside_down():
    up = one(pa.setups("X", ctx(UP, [SUPPORT, CEILING]), live=HAMMER, forming=True))
    zones = [zone(300 - 121, 300 - 119), zone(300 - 136, 300 - 134)]
    star = flip([HAMMER])[0]
    dn = one(pa.setups("X", ctx(flip(UP), zones, trend="down"), live=star, forming=True), "bearish")
    assert dn["title"] == "Rally into resistance" and dn["trigger"] == "shooting star"
    assert dn["ticks"] == up["ticks"] and dn["status"] == up["status"]
    assert dn["stop"] == pytest.approx(300 - up["stop"]) and dn["stop"] > dn["entry"]
    assert dn["target"] == pytest.approx(300 - up["target"]) and dn["target"] < dn["entry"]
    assert dn["rr"] == pytest.approx(up["rr"], abs=0.05)
    assert dn["zone"] == [300 - 121, 300 - 119]


# ---------------------------------------------------------------------------
# Reading the daily bars
# ---------------------------------------------------------------------------

def frame(n=260, end="2026-11-16", volume=5_000_000.0):
    t = np.arange(n)
    c = 200 + 0.25 * t + 12 * np.sin(2 * np.pi * t / 40)         # a rising channel with swings
    idx = pd.date_range(end=pd.Timestamp(end), periods=n, freq="B")
    return pd.DataFrame({"Open": c - 0.5, "High": c + 2, "Low": c - 2, "Close": c,
                         "Volume": np.full(n, volume)}, index=idx)


def test_read_daily_keeps_the_tail_the_zones_and_the_trend():
    r = pa.read_daily(frame(), drop_partial=False)
    assert r is not None and r["asof"] == "2026-11-16"
    assert r["bars"].shape == (pa.TAIL, 4)
    assert r["trend"] == "up" and r["atr"] > 0
    assert any(z["key"] for z in r["zones"])
    for side in (lambda z: z["hi"] < r["close"], lambda z: z["lo"] > r["close"]):
        assert sum(1 for z in r["zones"] if z["key"] and side(z)) <= pa.KEY_ZONES


def test_a_half_formed_candle_is_never_filed_as_a_close():
    df = frame(end="2026-11-17")                                # last bar dated "today"
    live = pa.read_daily(df, drop_partial=True, today="2026-11-17")
    done = pa.read_daily(df, drop_partial=False, today="2026-11-17")
    assert live["asof"] == "2026-11-16" and done["asof"] == "2026-11-17"


def test_thin_or_short_histories_are_not_read():
    assert pa.read_daily(frame(volume=1000.0), drop_partial=False) is None      # turnover floor
    assert pa.read_daily(frame(n=80), drop_partial=False) is None               # too few sessions


# ---------------------------------------------------------------------------
# The board
# ---------------------------------------------------------------------------

def stored(prior, zones, trend="up", atr=2.0, asof="2026-11-16"):
    return {"asof": asof, "close": prior[-1][3], "atr": atr, "sma50": 120.0, "trend": trend,
            "trend_note": "Uptrend.", "zones": zones, "bars": np.asarray(prior, dtype=np.float32),
            "turnover_cr": 100.0}


def quote(bar):
    o, h, low, c = bar
    return {"open": o, "high": h, "low": low, "ltp": c, "close": 122.0, "volume": 1_000_000}


def test_board_is_empty_until_the_bars_are_read():
    b = pa.board(now=at(10, 0))
    assert b["state"] == "empty" and b["setups"] == [] and b["disclaimer"]


def test_board_reads_the_last_closed_bar_when_there_are_no_quotes():
    pa.ingest({"AAA": stored(UP + [HAMMER], [SUPPORT, CEILING])}, force=True)
    b = pa.board(now=at(20, 0))
    assert b["state"] == "ok" and b["live"] is False
    assert [(r["symbol"], r["status"]) for r in b["setups"]] == [("AAA", "confirmed")]


def test_board_reads_todays_candle_off_the_quotes_and_calls_it_forming():
    pa.ingest({"AAA": stored(UP, [SUPPORT, CEILING]), "BBB": stored(UP, [SUPPORT, CEILING])}, force=True)
    pa.note_quotes({"AAA": quote(HAMMER), "BBB": quote([126, 127, 125.5, 126.5])}, now=at(11, 0))
    b = pa.board(now=at(11, 0))
    assert b["live"] is True and b["forming"] is True and b["read"] == 2
    assert [(r["symbol"], r["status"]) for r in b["setups"]] == [("AAA", "forming")]
    assert b["counts"] == {"forming": 1, "bullish": 1}


def test_after_the_close_the_same_quotes_are_confirmed():
    pa.ingest({"AAA": stored(UP, [SUPPORT, CEILING])}, force=True)
    pa.note_quotes({"AAA": quote(HAMMER)}, now=at(15, 29))
    b = pa.board(now=at(15, 45))
    assert b["live"] is True and b["forming"] is False
    assert b["setups"][0]["status"] == "confirmed"


def test_quotes_from_the_day_the_bars_already_hold_are_not_a_new_candle():
    pa.ingest({"AAA": stored(UP + [HAMMER], [SUPPORT, CEILING], asof="2026-11-17")}, force=True)
    pa.note_quotes({"AAA": quote([126, 127, 125.5, 126.5])}, now=at(15, 29))
    b = pa.board(now=at(21, 0))
    assert b["live"] is False and b["setups"][0]["status"] == "confirmed"


def test_one_row_a_stock_and_triggered_setups_first():
    pa.ingest({"WAIT": stored(UP, [SUPPORT, CEILING]), "GO": stored(UP, [SUPPORT, CEILING])}, force=True)
    pa.note_quotes({"WAIT": quote(RED), "GO": quote(HAMMER)}, now=at(11, 0))
    b = pa.board(now=at(11, 0))
    assert [r["symbol"] for r in b["setups"]] == ["GO", "WAIT"]


def test_a_small_scan_does_not_replace_the_feed():
    assert pa.ingest({"AAA": stored(UP, [SUPPORT, CEILING])}) is None
    assert pa.universe() == []


def test_the_route_answers_without_a_feed():
    import main
    out = main.price_action_board()
    assert out["state"] == "empty" and out["building"] is False and out["method"]


def test_timing_for_returns_enter_now_exit_warn_and_stretched_levels():
    # Bullish hammer pullback with 1.8x volume -> enter_now + spark_ohlc + exact stop/target
    bull_ctx = stored(UP, [SUPPORT, CEILING])
    bull_ctx["avg_vol"] = 100000
    bull_ctx["last_vol"] = 180000
    # Stretched stock far above support (no setup firing today) -> stretched + protective stop
    far_bars = bars(list(np.linspace(110, 148, 35)))
    far_ctx = stored(far_bars, [zone(120, 122), zone(175, 178)])
    pa.ingest({"BULL": bull_ctx, "FAR": far_ctx}, force=True)
    pa.note_quotes({"BULL": dict(quote(HAMMER), volume=195000)}, now=at(15, 29))

    out = pa.timing_for(["BULL", "FAR"], now=at(16, 0))
    assert out["BULL"]["state"] == "enter_now"
    assert out["BULL"]["tone"] == "good"
    assert out["BULL"]["stop"] == pytest.approx(117.0)
    assert out["BULL"]["target"] == pytest.approx(134.0)
    assert out["BULL"]["rel_vol"] == pytest.approx(1.95)
    assert len(out["BULL"]["spark_ohlc"]) == 18

    assert out["FAR"]["state"] == "stretched"
    assert out["FAR"]["tone"] == "warn"
    assert out["FAR"]["support"] == [120.0, 122.0]
    assert out["FAR"]["stop"] == pytest.approx(118.0)
    assert len(out["FAR"]["spark_ohlc"]) == 18
