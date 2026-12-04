"""
The action plan must not argue with the rule breaches printed beside it.

Both are worked out from the same holdings and the same limits the reader
set, and they are shown on one page. "Average down, buy more" next to
"past the mark you set for review", or "sell 50" next to "the gap to your
ceiling is 92 shares", is the page contradicting itself about money.
"""
import action_plan as P
import portfolio
import score_bands

POLICY = {"max_stock_pct": 15.0, "min_composite": 45, "review_drawdown": 25.0}


def row(symbol="X", score=50.0, weight=8.0, pnl_pct=5.0, qty=10, price=100.0, total=None):
    total = total or (qty * price) / (weight / 100.0)
    return {"symbol": symbol, "name": symbol + " Ltd", "sector": "Technology", "composite": score,
            "weight_pct": weight, "pnl_pct": pnl_pct, "qty": qty, "price": price,
            "value": qty * price, "buy_price": price / (1 + pnl_pct / 100.0),
            "altaha_score_v4": {"position": {"final_score": score,
                                             "pillars": {"quality": 70, "momentum": 20}}}}, total


def buys(out):
    return out["action"] in ("AVERAGE", "ADD") or bool(out["move"] and out["move"]["side"] == "buy")


# ── (a) No "buy more" of a holding the reader's own rules flag ───────────────

def test_a_loss_past_the_review_mark_is_never_averaged_down_or_added_to():
    for score, weight in ((57, 6), (62, 6), (70, 3)):
        r, t = row(score=score, weight=weight, pnl_pct=-30)
        out = P.call(r, t, POLICY, sector_state="Leading", sector_rel_3m=4.0)
        assert not buys(out), out
        assert out["action"] == "HOLD" and "25% mark you set" in out["why"]
    # Short of the mark, a good company below cost is still averaged.
    r, t = row(score=62, weight=6, pnl_pct=-20)
    assert P.call(r, t, POLICY, sector_state="Improving", sector_rel_3m=2.0)["action"] == "AVERAGE"
    # And the reader's own mark is the one that counts.
    r, t = row(score=62, weight=6, pnl_pct=-20)
    assert not buys(P.call(r, t, dict(POLICY, review_drawdown=15.0), sector_state="Improving"))


def test_a_score_under_the_readers_floor_is_never_averaged_down_or_added_to():
    strict = dict(POLICY, min_composite=65)
    r, t = row(score=58, weight=6, pnl_pct=-15)
    out = P.call(r, t, strict, sector_state="Improving", sector_rel_3m=2.0)
    assert not buys(out) and out["action"] == "HOLD" and "floor of 65" in out["why"]
    r, t = row(score=62, weight=4, pnl_pct=5)
    out = P.call(r, t, strict, sector_state="Leading", sector_rel_3m=4.0)
    assert not buys(out) and out["action"] == "HOLD" and "floor of 65" in out["why"]
    # At or above the floor nothing changes.
    r, t = row(score=66, weight=4, pnl_pct=5)
    assert P.call(r, t, strict, sector_state="Leading", sector_rel_3m=4.0)["action"] == "ADD"


# ── (b) The word for a score comes from score_bands ──────────────────────────

def test_a_score_of_56_is_good_evidence_not_strong():
    r, t = row(score=56, weight=6, pnl_pct=-20)
    out = P.call(r, t, POLICY, sector_state="Improving", sector_rel_3m=2.0)
    assert out["action"] == "AVERAGE"
    assert score_bands.band(56) == "Good"
    assert out["why"].startswith("Good evidence (score 56)") and "Strong" not in out["why"]
    r, t = row(score=62, weight=6, pnl_pct=-20)
    out = P.call(r, t, POLICY, sector_state="Improving", sector_rel_3m=2.0)
    assert out["why"].startswith("Strong evidence (score 62)")


def test_an_oversized_holding_is_named_by_its_band():
    # A floor of 30 makes 35 "not weak" for the plan's rules; it is still not average.
    r, t = row(score=35, weight=30, qty=100, price=100.0)
    out = P.call(r, t, dict(POLICY, min_composite=30))
    assert out["action"] == "TRIM" and "only weak (score 35)" in out["why"]
    r, t = row(score=48, weight=30, qty=100, price=100.0)
    assert "only average (score 48)" in P.call(r, t, POLICY)["why"]


# ── (c) A weak holding over the limit is sold down to the limit ──────────────

def test_a_weak_holding_over_the_limit_sells_what_the_breach_list_says():
    total = 14533.34
    r, _ = row(score=38, weight=68.8, qty=100, price=100.0, total=total)
    breach = portfolio._shares_to_cap(r, POLICY["max_stock_pct"], total)
    assert breach["shares"] == 92
    out = P.call(r, total, POLICY)
    assert out["action"] == "TRIM" and out["move"]["shares"] == 92
    assert out["move"]["after_weight_pct"] <= 15.0
    assert "limit" in out["why"] and "half" not in out["why"].lower()
    assert out["todo"].startswith("Sell 92 of 100 shares")


def test_a_weak_holding_sells_half_when_half_is_the_larger_cut():
    # 16% against a 15% limit: down-to-limit is a couple of shares, half is 50.
    r, t = row(score=38, weight=16, qty=100, price=100.0)
    out = P.call(r, t, POLICY)
    assert out["action"] == "TRIM" and out["move"]["shares"] == 50 and "half" in out["why"]
    r, t = row(score=38, weight=8, qty=11)
    assert P.call(r, t, POLICY)["move"]["shares"] == 5


def test_the_written_rules_and_the_disclaimer_still_say_what_the_plan_does():
    assert "not registered with SEBI" in P.DISCLAIMER
    assert "past your review mark or under your own score floor" in P.METHOD
    assert "down to your per-stock limit if that is more" in P.METHOD
