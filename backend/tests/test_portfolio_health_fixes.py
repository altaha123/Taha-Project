"""
The portfolio's health word is cut on the same scale as every other score word.

score_bands puts Strong at 60 because v4 scores are peer percentiles shrunk
toward 50: the median is about 51 and the top tenth starts near 62. The
health label still waited for 80 to say "Strong" and called anything under
50 "Needs Attention", so the best book could never be Strong and an
ordinary one was told it needed attention.
"""
import datetime as dt
from datetime import datetime, timezone

import portfolio
import portfolio_intelligence as pi
import portfolio_pulse
import score_bands

NOW = datetime(2026, 9, 10, 12, tzinfo=timezone.utc)
SCAN = {'scanned_at': '2026-09-10T09:00:00+00:00'}
SECTORS = ['Energy', 'Technology', 'Healthcare', 'Financial Services', 'Consumer Defensive',
           'Industrials', 'Basic Materials', 'Utilities', 'Communication Services', 'Real Estate']


def book(score):
    """Ten equal holdings in ten sectors, every one scoring `score`: no rule is hit."""
    rows = [dict(symbol=f'S{i}', name=f'S{i}', qty=10, price=10.0, value=100, cost=80, buy_price=8.0,
                 composite=score, sector=SECTORS[i], technical=65, fundamental=70,
                 price_as_of=NOW.isoformat(), price_source='Test fixture',
                 altaha_score_v4={'position': {'confidence': .8, 'pillars': {'quality': score}},
                                  'factor_ledger': []})
            for i in range(10)]
    return portfolio.build_report(rows, SCAN, now=NOW)


def test_the_health_word_follows_the_score_bands():
    for score, word in ((75, 'Strong'), (score_bands.STRONG, 'Strong'), (59, 'Healthy'),
                        (score_bands.GOOD, 'Healthy'), (51, 'Mixed'), (score_bands.WEAK, 'Mixed'),
                        (38, 'Needs Attention')):
        r = book(score)
        assert not any(x['triggered'] for x in r['risk']['rules'] if x['name'] != 'Below-score-floor exposure'), score
        assert r['health']['label'] == word, (score, r['health'])


def test_an_ordinary_book_is_not_told_it_needs_attention():
    # The median company scores about 51: a book of them is ordinary, not a problem.
    assert book(51)['health']['label'] == 'Mixed'
    assert book(47)['health']['label'] == 'Mixed'


def test_a_strong_holding_is_a_strength_leader_at_the_strong_line():
    def leaders(score):
        return [x['symbol'] for x in book(score)['groups']['strength']]
    assert len(leaders(62)) == 5
    assert leaders(58) == []


def test_the_pulse_counts_a_score_as_strong_or_weak_where_the_bands_do():
    assert (portfolio_pulse.SCORE_STRONG, portfolio_pulse.SCORE_WEAK) == (score_bands.STRONG, score_bands.WEAK)
    now = dt.datetime(2026, 10, 29, 12, 0, tzinfo=dt.timezone.utc)

    def kinds(score):
        row = {"symbol": "ABB", "name": "Abb", "weight_pct": 10.0, "pnl_pct": 1.0, "pnl": 100.0,
               "day_change_pct": 0.1, "composite": score, "price": 100.0, "buy_price": 90.0}
        return [(x["kind"], x["sign"]) for x in portfolio_pulse.build([row], [], now)["holdings"]["ABB"]["reasons"]]
    assert kinds(63) == [("score", 1)]
    assert kinds(50) == []
    assert kinds(38) == [("score", -1)]
    assert "at or above 60 or below 40" in portfolio_pulse.METHOD
