"""
Pure-tape 5-12% swing/momentum Ideas engine (Engine A) & multi-provider WhatsApp alerts.

Pins:
  * Real IVALUE tape (Altaha Score 36.8/100) is NEVER blocked by fundamental
    scores: caught on Dec 4 ignition (flow/emerging), Dec 7 closing breakout,
    Dec 11 2-day dry-up flag (technical, BEFORE the +13.1% surge), and Dec 14
    flag breakout — with an honest Pure Momentum warning badge and tight exit.
  * Swing Dips (quick) rejects falling knives and requires a confirmed green
    reversal candle on rising volume.
  * Strict 2-5 pick cap and max 2 per sector are enforced.
  * Live intraday UP breakouts bubble to the top of Breakouts with LIVE NOW.
  * WhatsApp delivery supports CallMeBot, Twilio, and Meta Cloud API, plus
    deduplicated daily Top Tape Setups digests.
"""
import types

import alerts
import ideas
import tape_ideas


# Exact real OHLCV history of IVALUE (Nov 2026 - 14 Dec 2026, 26 sessions)
def _ivalue_bars():
    # 15 quiet base sessions before Nov 16 + exact real Nov 16 - Dec 14 bars
    base = [
        [204.0 + i * 0.4, 208.0 + i * 0.4, 201.0 + i * 0.4, 205.0 + i * 0.4, 100000]
        for i in range(15)
    ]
    real = [
        [213.80, 230.00, 209.26, 223.55, 934749],    # 2026-11-16
        [227.00, 238.97, 224.59, 237.07, 539370],    # 2026-11-17
        [235.00, 239.67, 230.01, 233.61, 258125],    # 2026-11-18
        [233.45, 237.38, 228.69, 235.48, 92089],     # 2026-11-19
        [237.83, 237.85, 229.48, 235.52, 85058],     # 2026-11-20
        [235.80, 237.24, 223.63, 235.02, 113852],    # 2026-11-23
        [233.98, 237.38, 228.82, 233.72, 65855],     # 2026-11-25
        [233.02, 236.38, 227.10, 228.54, 71056],     # 2026-11-26
        [230.83, 235.82, 228.84, 230.11, 168585],    # 2026-11-27
        [232.96, 233.48, 223.56, 229.84, 174615],    # 2026-11-30
        [229.38, 230.00, 228.10, 229.80, 46372],     # 2026-12-01
        [230.00, 231.82, 225.01, 226.68, 21449],     # 2026-12-02
        [228.00, 230.00, 225.01, 227.49, 44920],     # 2026-12-03
        [230.00, 272.98, 228.00, 239.65, 20691325],  # 2026-12-04 (idx -7)
        [248.00, 262.95, 243.20, 257.91, 7150919],   # 2026-12-07 (idx -6)
        [257.91, 267.00, 249.50, 264.01, 2497832],   # 2026-12-08 (idx -5)
        [285.00, 316.81, 265.00, 312.10, 26443911],  # 2026-12-09 (idx -4)
        [315.00, 323.35, 286.47, 291.57, 9041766],   # 2026-12-10 (idx -3)
        [291.57, 304.28, 280.10, 286.03, 3349640],   # 2026-12-11 (idx -2)
        [305.00, 329.00, 298.00, 323.42, 16561141],  # 2026-12-14 (idx -1)
    ]
    return base + real


def _dip_bars(green_bounce=True):
    # Steady uptrend -> 4-day sharp flush -> optional green reversal candle
    bars = []
    px = 200.0
    for i in range(45):
        px *= 1.004
        bars.append([px * 0.995, px * 1.01, px * 0.99, px, 200000])
    # 4-day sharp selloff (~-7% total while holding near 50-DMA)
    for drop in (0.982, 0.980, 0.982, 0.984):
        o = px
        px *= drop
        bars.append([o, o * 1.003, px * 0.995, px, 220000])
    if green_bounce:
        prev_h = bars[-1][1]
        o = px * 0.998
        c = prev_h * 1.015
        bars.append([o, c * 1.005, o * 0.995, c, 340000])
    else:
        o = px
        c = px * 0.982
        bars.append([o, o * 1.002, c * 0.995, c, 280000])
    return bars


def test_ivalue_caught_before_and_on_breakout_despite_low_score():
    bars = _ivalue_bars()
    fund_idx = {"IVALUE": {"name": "iValue Infosolutions", "sector": "Technology", "composite": 36.8}}

    # Dec 4 ignition (+5.3%, 20.7M vol, 496 Cr turnover)
    dec4 = tape_ideas.read_daily(bars[:-6], symbol="IVALUE")
    assert dec4 is not None
    flow4 = tape_ideas.rank_list("flow", {"IVALUE": dec4}, limit=5, fundamental_idx=fund_idx)
    em4 = tape_ideas.rank_list("emerging", {"IVALUE": dec4}, limit=5, fundamental_idx=fund_idx)
    assert [r["symbol"] for r in flow4] == ["IVALUE"]
    assert [r["symbol"] for r in em4] == ["IVALUE"]
    # Honest risk badge, never a block
    assert flow4[0]["quality_tag"]["tone"] == "warn"
    assert "37" in flow4[0]["quality_tag"]["label"]

    # Dec 7 follow-through (+7.6%, closing-high surge above coil)
    dec7 = tape_ideas.read_daily(bars[:-5], symbol="IVALUE")
    bo7 = tape_ideas.rank_list("breakout", {"IVALUE": dec7}, limit=5, fundamental_idx=fund_idx)
    assert [r["symbol"] for r in bo7] == ["IVALUE"]

    # Dec 11 Friday night 2-day dry-up flag (BEFORE Monday's +13.1% surge!)
    dec11 = tape_ideas.read_daily(bars[:-1], symbol="IVALUE")
    tech11 = tape_ideas.rank_list("technical", {"IVALUE": dec11}, limit=5, fundamental_idx=fund_idx)
    assert [r["symbol"] for r in tech11] == ["IVALUE"]
    assert "Dry-Up Flag" in tech11[0]["pattern"]
    assert 3.5 <= tech11[0]["plan"]["risk_pct"] <= 6.5
    assert tech11[0]["plan"]["aim"] > 310.0

    # Dec 14 flag breakout (+13.1% on 5x vol expansion)
    dec14 = tape_ideas.read_daily(bars, symbol="IVALUE")
    bo14 = tape_ideas.rank_list("breakout", {"IVALUE": dec14}, limit=5, fundamental_idx=fund_idx)
    assert [r["symbol"] for r in bo14] == ["IVALUE"]
    assert "Flag Break" in bo14[0]["pattern"]


def test_swing_dips_rejects_falling_knives_and_accepts_green_bounce():
    knife = tape_ideas.read_daily(_dip_bars(green_bounce=False), symbol="KNIFE")
    bounce = tape_ideas.read_daily(_dip_bars(green_bounce=True), symbol="BOUNCE")
    snaps = {}
    if knife:
        snaps["KNIFE"] = knife
    assert bounce is not None
    snaps["BOUNCE"] = bounce
    rows = tape_ideas.rank_list("quick", snaps, limit=5)
    assert [r["symbol"] for r in rows] == ["BOUNCE"]
    assert 3.5 <= rows[0]["plan"]["risk_pct"] <= 6.5


def test_strict_cap_five_and_two_per_sector():
    bars = _ivalue_bars()
    snaps = {}
    for i in range(12):
        sym = f"RUN{i:02d}"
        sec = "Technology" if i < 6 else f"Sector{i % 3}"
        snaps[sym] = tape_ideas.read_daily(bars, symbol=sym, meta={"sector": sec})
    rows = tape_ideas.rank_list("breakout", snaps, limit=5, sector_cap=2)
    assert len(rows) == 5
    tech_count = sum(1 for r in rows if r["sector"] == "Technology")
    assert tech_count <= 2


def test_live_intraday_breakout_bubbles_to_top_with_live_now():
    bars = _ivalue_bars()
    snaps = {"IVALUE": tape_ideas.read_daily(bars, symbol="IVALUE", meta={"sector": "Technology"})}
    live = [
        {"symbol": "LIVECO", "direction": "UP", "engine": "swing", "setup": "Base breakout",
         "entry": 500.0, "live_price": 506.0, "stop": 482.0, "target": 540.0, "rvol": 4.2, "score": 88, "time": "10:15"},
        {"symbol": "BEARCO", "direction": "DOWN", "engine": "select", "setup": "Breakdown",
         "entry": 300.0, "stop": 310.0, "target": 280.0, "score": 90, "time": "10:20"},
    ]
    rows = tape_ideas.rank_list("breakout", snaps, limit=5, live_alerts=live)
    assert rows[0]["symbol"] == "LIVECO"
    assert rows[0]["live_now"] is True
    assert all(r["symbol"] != "BEARCO" for r in rows)


def test_ideas_select_routes_engine_a_and_excludes_adverse_filing(monkeypatch):
    monkeypatch.setattr(ideas, "sector_outlook", lambda: {})
    monkeypatch.setattr(ideas, "market_regime", lambda: None)
    monkeypatch.setattr(ideas, "_news_index", lambda hours: ({}, []))
    monkeypatch.setattr(ideas, "_deals_index", lambda: {})
    monkeypatch.setattr(ideas, "_upcoming_results_index", lambda: {})
    monkeypatch.setattr(ideas, "tracker", None)
    monkeypatch.setattr(ideas, "_filing_for", lambda sym, hours, cats: (
        {"category": "Regulatory action", "importance": "critical", "direction": "adverse",
         "headline": "USFDA alert", "line": "Regulatory action"} if sym == "BADCO" else None
    ))
    bars = _ivalue_bars()
    payload = {
        "scanned_at": "14 Dec 2026, 17:00",
        "factor_universe": [
            {"symbol": "IVALUE", "name": "iValue", "sector": "Technology", "composite": 36.8, "price": 323.42},
        ],
        "tape_ideas": {
            "IVALUE": tape_ideas.read_daily(bars, symbol="IVALUE", meta={"sector": "Technology"}),
            "BADCO": tape_ideas.read_daily(bars, symbol="BADCO", meta={"sector": "Pharma"}),
        },
    }
    res = ideas.select(payload, horizon="breakout", limit=5, tape=True)
    assert res["engine"] == "tape"
    assert [r["symbol"] for r in res["rows"]] == ["IVALUE"]
    assert any(e["symbol"] == "BADCO" for e in res["excluded_adverse"])
    # Without explicit tape=True, default Ideas Charts uses the tested leaders.py engine.
    import leaders
    tested_payload = dict(payload, factor_universe=[
        {"symbol": "IVALUE", "name": "iValue", "sector": "Technology", "composite": 36.8, "price": 323.42,
         "leader": {"recipe": leaders.RECIPE, "lists": {"month": {"rank": 1, "score": 80.0}}, "facts": {}}},
    ])
    default_res = ideas.select(tested_payload, horizon="breakout", limit=5)
    assert default_res.get("engine") != "tape" and default_res["method_key"] == "tested_lists"


def test_whatsapp_callmebot_twilio_and_ideas_digest(monkeypatch):
    sent_calls = []
    monkeypatch.setattr(alerts, "TG_TOKEN", "")
    monkeypatch.setattr(alerts, "TG_CHAT", "")
    monkeypatch.setattr(alerts, "WA_TOKEN", "")
    monkeypatch.setattr(alerts, "WA_PHONE_ID", "")
    monkeypatch.setattr(alerts, "WA_TO", "")
    monkeypatch.setattr(alerts, "TWILIO_SID", "")
    monkeypatch.setattr(alerts, "TWILIO_TOKEN", "")
    monkeypatch.setattr(alerts, "WA_CALLMEBOT_PHONE", "919999999999")
    monkeypatch.setattr(alerts, "WA_CALLMEBOT_KEY", "abc123")
    monkeypatch.setattr(alerts, "_WA_LAST", {"ok": None, "at": None, "detail": "", "sent_today": 0, "day": None, "ideas_hash": None})
    monkeypatch.setattr(alerts.requests, "get", lambda url, params=None, timeout=None:
                        sent_calls.append(("get", url, params)) or types.SimpleNamespace(status_code=200, text="Message queued"))

    assert alerts.whatsapp_provider() == "callmebot"
    assert alerts.whatsapp_configured() is True

    sample_rows = {
        "breakout": [{"symbol": "IVALUE", "price": 323.42, "rvol": 4.9, "pattern": "2D High-Tight Flag Break",
                      "plan": {"stop": 302.4, "aim": 365.46}, "quality_tag": {"tone": "warn"}}],
    }
    first = alerts.send_ideas_digest(sample_rows, scanned_at="14 Dec 2026, 17:00")
    assert first["whatsapp_sent"] is True
    assert "IVALUE" in sent_calls[0][2]["text"]
    # Duplicate digest is suppressed unless force=True
    dup = alerts.send_ideas_digest(sample_rows, scanned_at="14 Dec 2026, 17:00")
    assert dup["sent"] is False and dup["reason"] == "duplicate"
    forced = alerts.send_ideas_digest(sample_rows, scanned_at="14 Dec 2026, 17:00", force=True)
    assert forced["whatsapp_sent"] is True

    # Twilio transport path
    monkeypatch.setattr(alerts, "WA_CALLMEBOT_PHONE", "")
    monkeypatch.setattr(alerts, "WA_CALLMEBOT_KEY", "")
    monkeypatch.setattr(alerts, "TWILIO_SID", "AC123")
    monkeypatch.setattr(alerts, "TWILIO_TOKEN", "tok456")
    monkeypatch.setattr(alerts, "WA_TO", "+919999999999")
    monkeypatch.setattr(alerts.requests, "post", lambda url, auth=None, data=None, json=None, headers=None, timeout=None:
                        sent_calls.append(("post", url, data or json)) or types.SimpleNamespace(status_code=201, text="{}"))
    assert alerts.whatsapp_provider() == "twilio"
    assert alerts.send_whatsapp({"symbol": "IVALUE", "entry": 305.0, "stop": 292.0, "target": 335.0,
                                 "rvol": 4.9, "risk_pct": 4.3, "setup": "Flag Break", "engine": "swing"}) is True
    assert sent_calls[-1][0] == "post" and "api.twilio.com" in sent_calls[-1][1]


def test_truncated_fallback_never_mislabels_young_listing_and_blocks_dead_vol_pullback():
    # A 45-bar truncated price_action fallback must never tag a stock as Young Listing.
    bars = []
    px = 500.0
    for _ in range(44):
        px *= 1.003
        bars.append([px * 0.995, px * 1.006, px * 0.992, px, 500000])
    # Final bar dips slightly to EMA and bounces green on dead 0.15x volume
    px *= 1.012
    bars.append([px * 0.99, px * 1.005, px * 0.985, px, 75000])
    snap = tape_ideas.read_daily(bars, symbol="OLDCO", meta={"truncated_history": True})
    if snap:
        assert not (snap.get("emerging_rocket") and not snap["emerging_rocket"].get("awakening"))
        assert snap.get("ema_pullback") is None


def test_v3_climax_extension_red_live_reject_and_regime_throttle():
    import idea_outcomes as book

    # 1. Red failing live alert (like WELSPUNLIV -2.16%) is NEVER shown as LIVE NOW
    red_alert = {"symbol": "WELSPUNLIV", "direction": "UP", "engine": "select", "setup": "20-day high",
                 "entry": 298.0, "live_price": 291.85, "live_pnl_pct": -2.16, "stop": 287.0, "target": 324.0}
    assert tape_ideas._live_alert_row("breakout", red_alert) is None
    green_alert = dict(red_alert, live_price=301.0, live_pnl_pct=1.01)
    assert tape_ideas._live_alert_row("breakout", green_alert) is not None

    # 2. Chased +9% single-day breakout is marked extended and ranked below clean +4% breakout
    base = [[100.0, 101.0, 99.0, 100.0, 400000] for _ in range(55)]
    clean = tape_ideas.read_daily(base + [[100.5, 104.8, 100.0, 104.2, 1600000]], symbol="CLEAN", meta={"sector": "IT"})
    chased = tape_ideas.read_daily(base + [[101.0, 110.2, 100.5, 109.5, 3200000]], symbol="CHASED", meta={"sector": "Auto"})
    rows = tape_ideas.rank_list("breakout", {"CLEAN": clean, "CHASED": chased}, limit=5)
    by = {r["symbol"]: r for r in rows}
    assert by["CLEAN"]["timing"]["state"] == "confirmed"
    assert by["CHASED"]["timing"]["state"] == "extended"
    assert rows[0]["symbol"] == "CLEAN"
    assert by["CLEAN"]["conviction"] < 97.0
    assert by["CLEAN"]["plan"]["stop_mode"] == "close"
    assert by["CLEAN"]["plan"]["trail_be_pct"] == 5.0

    # 3. Weak-market throttle caps to <= 2 and excludes negative-RS / extended names
    clean_pos = dict(clean, relative20=4.5)
    clean_neg = dict(clean, symbol="LAGGARD", relative20=-3.0)
    throttled = tape_ideas.rank_list("breakout", {"CLEAN": clean_pos, "LAGGARD": clean_neg, "CHASED": chased},
                                     limit=5, regime_weak=True)
    assert len(throttled) <= 2
    assert [r["symbol"] for r in throttled] == ["CLEAN"]

    # 4. Swing Dips uses realistic +5.5% to +7.5% mean-reversion target
    dip = tape_ideas.read_daily(_dip_bars(green_bounce=True), symbol="BOUNCE")
    dip_row = tape_ideas.rank_list("quick", {"BOUNCE": dip}, limit=5)[0]
    assert 5.5 <= dip_row["plan"]["aim_pct"] <= 7.5

    # 5. Closing-basis stop + breakeven trail + trigger entry in idea_outcomes
    p_close = {"symbol": "SWG", "risk": 5.0, "reward": 12.0, "sessions": 4,
               "snapshot": '{"list":"breakout","plan":{"stop_mode":"close","trail_be_pct":5.0}}'}
    # Day 1 dips intraday to 94.5 (below 95 stop, above 92.5 catastrophe) then closes green 102 -> survives!
    # Day 2 rallies to 106 (+6% >= +5% trail_be_pct) -> activates breakeven stop at 100 for Day 3+
    # Day 3 closes at 99.5 (<= 100 BE stop) -> closes near breakeven instead of -5% stop loss!
    px = {
        ("2026-12-01", "SWG"): (100.0, 103.0, 94.5, 102.0, "ISIN1"),
        ("2026-12-02", "SWG"): (102.0, 106.5, 101.0, 105.5, "ISIN1"),
        ("2026-12-03", "SWG"): (104.0, 104.5, 99.0, 99.5, "ISIN1"),
    }
    res = book.evaluate(p_close, ["2026-12-01", "2026-12-02", "2026-12-03"], px, lambda *_: [])
    assert res["outcome"] == "stop" and res["held"] == 3 and res["trailed_be"] is True
    assert res["mark"] == 99.5

    # Trigger entry: does not trigger if high stays below trigger; triggers cleanly when crossed
    no_trig = book.evaluate_trigger(p_close, ["2026-12-01", "2026-12-02"], px, lambda *_: [], 110.0, window=2)
    assert no_trig["state"] == "untriggered"
    yes_trig = book.evaluate_trigger(p_close, ["2026-12-01", "2026-12-02", "2026-12-03"], px, lambda *_: [], 102.5, window=2)
    assert yes_trig["entry"] == 102.5 and yes_trig["entry_date"] == "2026-12-01"


