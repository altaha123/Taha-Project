"""Unit and contract tests for Alpha 20 (Demat Elasticity & Recoil).
No exchange network calls or offline fitting libraries are required.
"""
import datetime as dt
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import alpha20
import alpha20_feed as feed


BAR = alpha20.FullBar(
    open=100.0, high=104.0, low=98.0, close=101.0, vwap=100.5,
    volume=1_000_000.0, val_cr=15.0, trades=5000.0,
    deliv_qty=500_000.0, deliv_pct=50.0,
)


def make_history(n=alpha20.WINDOW, symbols=("STOCKA", "BRAVO", "CHARLIE", "DELTA")):
    return [{s: BAR for s in symbols} for _ in range(n)]


def test_window_and_eligibility_guards():
    h = make_history()
    with pytest.raises(ValueError):
        alpha20.features(h[1:])

    # Missing bar in lookback -> excluded
    h[10].pop("STOCKA")
    # Discontinuous >= 21% overnight open gap -> excluded
    h[25]["BRAVO"] = BAR._replace(open=130.0, high=132.0, low=128.0, close=130.0)
    # Pinned to upper circuit (>= 4.8% move with close == high) -> excluded
    h[-1]["CHARLIE"] = BAR._replace(high=107.0, close=107.0)
    # Non-INE / ETF symbol -> excluded
    h_etf = [dict(day, NIFTYBEES=BAR, BADETF=BAR) for day in h]

    syms, f = alpha20.features(h_etf, bad_symbols={"DELTA_INF"})
    assert syms == ["DELTA"]
    assert len(f["atr20"]) == 1


def test_prior_turnover_median_ignores_signal_day_spike():
    h = make_history(symbols=("LOW", "OK"))
    for d in h[:-1]:
        d["LOW"] = BAR._replace(val_cr=3.5)
    # Massive spike on signal day must not rescue a stock whose prior 20d median < Rs 4 Cr
    h[-1]["LOW"] = BAR._replace(val_cr=80.0, volume=10_000_000.0)
    h[-1]["OK"] = BAR._replace(val_cr=60.0, volume=4_000_000.0)

    syms, f = alpha20.features(h)
    assert syms == ["OK"]
    assert f["turnover_cr"].tolist() == pytest.approx([15.0])
    assert f["vol_x"].tolist() == pytest.approx([4.0])


def test_regime_phases_and_uncorrelated_selection():
    assert alpha20.regime_phase(0.16, 0.16, -2.0, -3.0, 0.40) == "recoil"
    assert alpha20.regime_phase(0.28, 0.19, -1.0, -2.5, 0.56) == "recoil"
    assert alpha20.regime_phase(0.27, 0.25, -1.6, -2.0, 0.44) == "dead_zone"
    assert alpha20.regime_phase(0.64, 0.58, 1.2, 2.5, 0.58) == "thrust"
    assert alpha20.regime_phase(0.84, 0.76, 2.0, 4.0, 0.65) == "euphoric"
    assert alpha20.regime_phase(0.65, 0.60, 4.1, 5.0, 0.70) == "euphoric"

    t = np.arange(20, dtype=float)
    traces = np.array([
        np.sin(t),
        2.0 * np.sin(t),       # corr = 1.0 with idx 0 -> skipped!
        np.cos(t),             # orthogonal -> kept!
        (-1.0) ** t,           # orthogonal -> kept!
        np.linspace(0, 1, 20), # 4th candidate -> capped by limit=3
    ])
    scores = np.array([4.0, 3.8, 3.2, 2.9, 2.5])
    mask = np.array([True, True, True, True, True])
    assert alpha20.select_uncorrelated(mask, scores, traces, limit=3, max_corr=0.72) == [0, 2, 3]


def test_model_and_study_report_contract():
    m = alpha20.model()
    proof = alpha20.record()
    study_path = Path(__file__).parents[2] / "research" / "alpha20-study.json"
    report = json.loads(study_path.read_text(encoding="utf-8"))

    assert report["proof"] == proof
    assert report["recipe"] == alpha20.RECIPE
    assert m["trained_through"] < str(report["year"])
    assert proof["signals"] == (
        proof["target"] + proof["stop"] + proof["time"] + proof["unknown"] + proof["open_recent"]
    )
    assert proof["first_pct"] <= proof["touch_pct"]
    assert proof["dates"] < proof["sessions"]

    h = make_history()
    syms, f = alpha20.features(h)
    assert all(k in f for k in m["keys"])
    probs = alpha20.probabilities(f, m)
    assert probs.shape == (len(syms), 3)
    np.testing.assert_allclose(probs.sum(axis=1), 1.0, atol=1e-12)

    ranked = alpha20.rank(h, names={"STOCKA": "Stock A Ltd"})
    assert ranked["eligible"] == 4
    assert ranked["phase"] in ("recoil", "dead_zone", "thrust", "euphoric")
    # Ensure every value is pure native JSON-serializable without numpy scalars or NaNs
    assert json.loads(json.dumps(ranked, allow_nan=False))["eligible"] == 4


def test_parse_full_body_verifies_date_and_strips_etfs():
    day = dt.date(2026, 12, 29)
    header = (
        "SYMBOL, SERIES, DATE1, PREV_CLOSE, OPEN_PRICE, HIGH_PRICE, LOW_PRICE, "
        "LAST_PRICE, CLOSE_PRICE, AVG_PRICE, TTL_TRD_QNTY, TURNOVER_LACS, "
        "NO_OF_TRADES, DELIV_QTY, DELIV_PER\n"
    )
    rows = [
        f"STOCK{i}, EQ, 29-Dec-2026, 100, 101, 105, 99, 104, 104, 102.5, 100000, 1025.0, 2500, 60000, 60.0"
        for i in range(605)
    ]
    rows.append("NIFTYBEES, EQ, 29-Dec-2026, 250, 251, 252, 250, 251, 251, 251.2, 500000, 1256.0, 4000, 300000, 60.0")
    body = (header + "\n".join(rows)).encode("utf-8")

    parsed = feed.parse_full_body(day, body)
    assert parsed is not None
    assert len(parsed) == 605
    assert "NIFTYBEES" not in parsed
    assert parsed["STOCK0"].val_cr == pytest.approx(10.25)

    # Holiday duplicate carrying previous day's DATE1 must return None (absent), never stale bars
    wrong_day = feed.parse_full_body(dt.date(2026, 12, 30), body)
    assert wrong_day is None


def test_intraday_levels_and_slot_cache(monkeypatch):
    now = dt.datetime(2026, 12, 29, 9, 27, tzinfo=feed.market.IST)
    idx = pd.date_range("2026-12-29 09:15", periods=3, freq="5min", tz=feed.market.IST)
    frame = pd.DataFrame(dict(Open=[200.0, 202.0, 204.0], Close=[202.0, 205.0, 206.0]), index=idx)
    row = dict(symbol="XPROINDIA", close=198.0)

    res = feed.intraday_levels(frame, row, now)
    assert res == dict(
        symbol="XPROINDIA",
        opening=200.0,
        target_gross=221.0,
        close_stop=186.0,
        cat_stop=176.0,
        at="09:25",
        close=205.0,
        move_from_open_pct=2.5,
    )

    calls = []

    class DummySource:
        def intraday_ohlcv(self, sym, **kw):
            calls.append(sym)
            return frame

    monkeypatch.setattr(feed, "_checks", {})
    assert feed.confirmation([row], "OTHER", now, DummySource()) is None
    assert feed.confirmation([row], "XPROINDIA", now, DummySource())["target_gross"] == 221.0
    assert feed.confirmation([row], "XPROINDIA", now, DummySource())["target_gross"] == 221.0
    assert calls == ["XPROINDIA"]
