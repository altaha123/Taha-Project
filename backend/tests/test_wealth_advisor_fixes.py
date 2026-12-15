"""
test_wealth_advisor_fixes.py — the advisor desk's tax clock and plan labels.

  1. Long-term means held for MORE than twelve months: the first anniversary
     of a purchase is still short-term, and the day after is the first
     long-term day. The radar and the rebalancer both used `>= 365 days`.
  2. The 20% / 12.5% clock is for shares and equity funds. A liquid or debt
     fund was told "hold 20 days for LTCG".
  3. A fund whose name is not known is not a "clean Direct plan".
"""
import datetime as dt
import os
import tempfile

import pytest

import accounts
import wealth as W
import wealth_advisor as WA
import wealth_billing as WB
import wealth_mf as WMF


@pytest.fixture(autouse=True)
def fresh_db(monkeypatch):
    with tempfile.TemporaryDirectory() as d:
        accounts.reset_for_tests(os.path.join(d, "accounts.db"))
        WMF.reset_for_tests(os.path.join(d, "amfi.json"))
        monkeypatch.setenv("AMFI_NAV_OFFLINE", "1")
        monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
        yield d
        accounts.reset_for_tests(os.path.join(d, "accounts.db"))


_n = [0]


def _desk():
    _n[0] += 1
    tok = accounts.start_login(f"adv{_n[0]}@example.com")["token"]
    u = accounts.user_for_session(accounts.complete_login(tok)["session"])
    W.save_desk(u["id"], {"display_name": "Riya", "reg_kind": "none"})
    return u


# ── 1. The day a lot turns long-term ────────────────────────────────────────

def test_long_term_starts_the_day_after_the_first_anniversary():
    assert WA.long_term_from("2025-12-04") == dt.date(2026, 12, 5)
    assert WA.long_term_from(dt.date(2025, 1, 1)) == dt.date(2026, 1, 2)
    buy = dt.date(2025, 12, 4)
    assert (dt.date(2026, 12, 4) - buy).days == 365
    assert WA.is_long_term(buy, dt.date(2026, 12, 4)) is False       # 365 days: the anniversary
    assert WA.is_long_term(buy, dt.date(2026, 12, 5)) is True        # 366 days
    assert WA.is_long_term("2025-12-04", "2026-12-05") is True


def test_long_term_across_a_leap_day():
    # Twelve months from 1 March 2023 end on 1 March 2024, 366 days on.
    assert WA.long_term_from("2023-03-01") == dt.date(2024, 3, 2)
    assert WA.is_long_term("2023-03-01", "2024-03-01") is False
    assert WA.is_long_term("2023-03-01", "2024-03-02") is True
    # Bought on the leap day itself: twelve months are up on 28 February.
    assert WA.long_term_from("2024-02-29") == dt.date(2025, 3, 1)
    assert WA.is_long_term("2024-02-29", "2025-02-28") is False
    assert WA.is_long_term("2024-02-29", "2025-03-01") is True
    assert WA.long_term_from("2023-02-28") == dt.date(2024, 2, 29)


def _radar_for(buy_date, as_of, symbol="TCS", quote=None, price=3000, ltp=4000, qty=100):
    u = _desk()
    c = W.create_client(u["id"], {"name": "Dev Patel", "since": "2024-01-01"})
    W.add_events(u["id"], c["id"], [
        {"kind": "deposit", "amount": 2000000, "on_date": "2024-01-01"},
        {"kind": "buy", "symbol": symbol, "qty": qty, "price": price, "on_date": buy_date},
    ])
    q = dict({"symbol": symbol, "ltp": ltp, "prev_close": ltp, "name": symbol, "sector": "IT"}, **(quote or {}))
    # Valued at today's quote; `as_of` is the day the holding periods are
    # counted to, which is all the radar and the rebalancer read it for.
    book = W.compute_book(W.load(u["id"]), {symbol: q})
    book["as_of"] = as_of
    radar = WA.build_radar(book, scan_rows=[], fundamentals={}, mf_ownership={}, on=as_of)
    return u, book, radar


def test_a_lot_held_exactly_365_days_is_still_short_term_on_the_radar():
    _, _, radar = _radar_for("2025-06-10", "2026-06-10")
    d = radar["dossiers"][0]
    assert d["holders"][0]["all_long"] is False
    assert len(radar["tax_clocks"]) == 1
    clk = radar["tax_clocks"][0]
    assert clk["days_left"] == 1 and clk["unlock_date"] == "2026-06-11"
    assert d["verdict"] == "TAX_WAIT"


def test_a_lot_held_366_days_is_long_term_on_the_radar():
    _, _, radar = _radar_for("2025-06-10", "2026-06-11")
    assert radar["tax_clocks"] == []
    assert radar["dossiers"][0]["holders"][0]["all_long"] is True


def test_the_rebalancer_calls_a_365_day_lot_short_term_and_a_366_day_lot_long_term():
    model = {"name": "Cash", "targets": [{"symbol": "INFY", "weight": 50.0}], "cash_weight": 50.0}
    hints = {}
    for as_of in ("2026-06-10", "2026-06-11"):
        _, book, _ = _radar_for("2025-06-10", as_of)
        plan = WB.rebalance_book(book, model, quotes={"INFY": {"ltp": 1500.0}})
        tcs = next(t for t in plan["clients"][0]["trades"] if t["symbol"] == "TCS")
        assert tcs["action"] == "EXIT"
        hints[as_of] = tcs["tax_hint"]
    assert hints == {"2026-06-10": "STCG (20%)", "2026-06-11": "LTCG (12.5%)"}


# ── 2. Non-equity funds get no equity tax clock ─────────────────────────────

LIQUID = {"name": "Aditya Birla Sun Life Liquid Fund - Direct Plan - Growth",
          "amc": "Aditya Birla Sun Life Mutual Fund", "sector": "Debt / Liquid MF"}
FLEXI = {"name": "Parag Parikh Flexi Cap Fund - Direct Plan - Growth",
         "amc": "PPFAS Mutual Fund", "sector": "Flexi Cap MF"}


def test_a_liquid_fund_is_not_told_to_wait_for_ltcg():
    # 345 days held and a gain of Rs 50,000: an equity lot would get a clock.
    u, book, radar = _radar_for("2025-07-01", "2026-06-11", symbol="MF:119568", quote=LIQUID,
                                price=400.0, ltp=450.0, qty=1000)
    d = radar["dossiers"][0]
    assert radar["tax_clocks"] == [] and d["tax_clocks"] == []
    assert d["verdict"] != "TAX_WAIT" and "LTCG" not in d["action_headline"]
    assert d["holders"][0]["ltcg_soon"] is None and d["holders"][0]["equity_taxed"] is False
    assert radar["summary"]["ltcg_tax_saving"] == 0

    plan = WB.rebalance_book(book, {"name": "Out", "targets": [{"symbol": "INFY", "weight": 90.0}]},
                             quotes={"INFY": {"ltp": 1500.0}})
    t = next(t for t in plan["clients"][0]["trades"] if t["symbol"] == "MF:119568")
    assert t["action"] == "EXIT" and t["tax_hint"] == "Tax depends on fund type"


def test_an_equity_fund_still_gets_its_clock():
    _, _, radar = _radar_for("2025-07-01", "2026-06-11", symbol="MF:122639", quote=FLEXI,
                             price=60.0, ltp=80.0, qty=5000)
    assert len(radar["tax_clocks"]) == 1 and radar["tax_clocks"][0]["days_left"] == 21
    assert radar["tax_clocks"][0]["unlock_date"] == "2026-07-02"
    assert radar["dossiers"][0]["holders"][0]["equity_taxed"] is True


def test_a_regular_debt_fund_is_not_called_ltcg_eligible_when_switching():
    reg = {"name": "Aditya Birla Sun Life Liquid Fund - Regular Plan - Growth",
           "amc": "Aditya Birla Sun Life Mutual Fund", "sector": "Debt / Liquid MF"}
    _, _, radar = _radar_for("2024-06-01", "2026-06-11", symbol="MF:100047", quote=reg,
                             price=400.0, ltp=450.0, qty=5000)
    d = radar["dossiers"][0]
    assert d["verdict"] == "SWITCH_DIRECT" and d["plan_type"] == "Regular"
    assert not any("LTCG-eligible" in r for r in d["reasons"])
    assert any("not taxed like shares" in r for r in d["reasons"])


# ── 3. A fund with no known name ────────────────────────────────────────────

def test_a_fund_with_no_known_name_is_not_called_a_clean_direct_plan():
    u = _desk()
    c = W.create_client(u["id"], {"name": "Dev Patel", "since": "2024-01-01"})
    W.add_events(u["id"], c["id"], [
        {"kind": "deposit", "amount": 2000000, "on_date": "2024-01-01"},
        {"kind": "buy", "symbol": "MF:999999", "qty": 1000, "price": 100.0, "on_date": "2024-02-01"},
    ])
    book = W.compute_book(W.load(u["id"]), {})
    radar = WA.build_radar(book, scan_rows=[], fundamentals={}, mf_ownership={}, on="2026-06-11")
    d = radar["dossiers"][0]
    assert d["symbol"] == "MF:999999" and d["plan_type"] == "Unknown"
    assert "Direct" not in d["action_headline"].replace("(Direct or Regular)", "")
    assert not any(r.startswith("Direct Plan") for r in d["reasons"])
    assert d["verdict"] == "CORE_HOLD" and radar["mf_leaks"] == []
    cost = next(f["value"] for f in d["factors"] if f["label"] == "Cost Efficiency")
    assert cost == 60

    # A named Direct plan is still called one.
    _, _, radar = _radar_for("2024-02-01", "2026-06-11", symbol="MF:122639", quote=FLEXI,
                             price=60.0, ltp=80.0, qty=5000)
    d = radar["dossiers"][0]
    assert d["plan_type"] == "Direct" and d["action_headline"].startswith("Clean Direct-plan")


# ── 4. The research memo: current model, a daily cap, and a same-day cache ──
DOSSIER = {"symbol": "TCS", "name": "Tata Consultancy Services", "verdict_label": "Core Hold", "conviction": 72,
           "action_headline": "Hold", "reasons": ["Quality compounder", "Fair value"], "whatsapp": "Hi",
           "asset_class": "Equity", "sector": "IT", "ltp": 4000.0, "pnl_pct": 12.0, "total_value": 400000.0}


@pytest.fixture
def fake_claude(monkeypatch):
    import sys
    import types
    calls = []

    class Msgs:
        def create(self, **kw):
            calls.append(kw)
            txt = '{"headline": "TCS steady", "bullets": ["a", "b", "c", "d"], "whatsapp": "Dear client"}'
            return types.SimpleNamespace(content=[types.SimpleNamespace(type="text", text=txt)])

    class Client:
        def __init__(self, **kw):
            self.messages = Msgs()
    monkeypatch.setitem(sys.modules, "anthropic", types.SimpleNamespace(Anthropic=Client))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    monkeypatch.delenv("WEALTH_AI_MODEL", raising=False)
    monkeypatch.setattr(WA, "_memo_day", {"date": None, "used": {}, "cache": {}})
    return calls


def test_the_memo_without_a_key_is_the_quantitative_one():
    memo = WA.ai_research_memo(dict(DOSSIER), desk={"firm": "Desk"}, desk_id=1)
    assert memo["source"] == "quantitative" and WA.AI_NOTE not in memo["bullets"]
    assert "ai_drafted" not in memo


def test_an_ai_memo_uses_the_current_model_and_says_it_was_drafted_by_ai(fake_claude):
    memo = WA.ai_research_memo(dict(DOSSIER), desk={"firm": "Desk"}, desk_id=1)
    assert fake_claude[0]["model"] == "claude-sonnet-5-5"
    assert memo["source"] == "claude" and memo["bullets"] == ["a", "b", "c", "d", WA.AI_NOTE]
    assert memo["ai_drafted"] is True and memo["whatsapp"] == "Dear client"


def test_the_same_holding_the_same_day_is_not_drafted_twice(fake_claude, monkeypatch):
    a = WA.ai_research_memo(dict(DOSSIER), desk_id=1)
    a["bullets"].append("changed by the caller")
    b = WA.ai_research_memo(dict(DOSSIER), desk_id=1)
    assert len(fake_claude) == 1 and b["bullets"][-1] == WA.AI_NOTE
    monkeypatch.setattr(W, "today", lambda: dt.date(2099, 1, 2))
    WA.ai_research_memo(dict(DOSSIER), desk_id=1)
    assert len(fake_claude) == 2                       # a new day drafts afresh


def test_a_desk_past_its_daily_cap_gets_the_quantitative_memo(fake_claude, monkeypatch):
    monkeypatch.setattr(WA, "MEMO_DAILY", 2)
    for sym in ("A", "B"):
        assert WA.ai_research_memo(dict(DOSSIER, symbol=sym), desk_id=1)["source"] == "claude"
    over = WA.ai_research_memo(dict(DOSSIER, symbol="C"), desk_id=1)
    assert over["source"] == "quantitative" and len(fake_claude) == 2
    assert WA.ai_research_memo(dict(DOSSIER, symbol="A"), desk_id=1)["source"] == "claude"   # cached
    assert WA.ai_research_memo(dict(DOSSIER, symbol="C"), desk_id=2)["source"] == "claude"   # another desk
    assert len(fake_claude) == 3

def test_radar_distinguishes_current_breaches_from_prior_stop_crossings():
    _, book, _ = _radar_for("2024-06-10", "2026-06-10")
    client = book["clients"][0]
    client["stock_limit_pct"] = 30
    rec = {"symbol": "TCS", "status": "open", "action": "buy", "state": "stop",
           "stop": 3500, "target": 4500}
    book["recs"] = [rec]

    def result():
        return WA.build_radar(book, scan_rows=[], fundamentals={}, mf_ownership={},
                              on=book["as_of"])["dossiers"][0]

    assert result()["verdict"] != "EXIT_REVIEW"
    rec["stop"] = 4100
    assert result()["verdict"] == "EXIT_REVIEW"
    rec["stop"] = 3500
    client["stock_limit_pct"] = 10
    review = result()
    assert review["verdict"] == "TRIM_BOOK"
    assert "client limit 10%" in " ".join(review["reasons"])
