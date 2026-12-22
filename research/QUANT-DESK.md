# The Quant Desk study: not shipped

December 2026. The question: can a method pick NSE shares that rise 10-15% in a
month, reliably? **No method tested came close, so nothing was added to the
screener.** Code: `quant_desk_lab.py`. Every number: `quant-desk-lab.json`.

## The test

NSE daily files from June 2011 to 21 December 2026, delisted companies included.
Shares trading ₹10 crore or more a day (240,947 share-dates). A list of 10 every
five sessions, bought at the next open, sold 21 sessions later, less 0.49% for
costs. No tax or dividends. Models were refitted each January on finished windows only.

The rules were written into the script before any result was seen: compare twelve
methods on 2016-21, take the best Sharpe ratio, run that one on 2022-26, and ship
only if it passes both:

- **Ask:** the average month makes 10%, and 90% of months make a profit.
- **Edge:** it beats the average share with t > 2, and beats the Nifty 500.

Inputs: 30 readings of momentum, trend, volatility, volume, delivery, breakouts and
compression per share, plus industry strength and market conditions. Industries are
groups of shares that moved together over the past year, because today's industry
file would reveal which companies survived.

## Result

Chosen on 2016-21: *blend, uncorrelated* (momentum rule + linear model + boosted
trees, skipping shares that move together).

| 2022-26, after costs | Chosen | Average share | Nifty 500 (no costs) |
|---|---|---|---|
| Average month | +0.99% | +0.65% | +0.94% |
| A year, compounded | 10.8% | 6.5% | 11.2% |

58% of months made money, 7.9% made 10% or more, and the worst lost 15.7%. The
worst fall was 33.7%. The 95% range for the average month is −0.3% to +2.2%. The
lead over the average share has t = 0.9, which chance explains. **Ask: failed. Edge: failed.**

All twelve. The 2022-26 columns, except the chosen row, were read after the decision.

| Method | 2016-21 month | Sharpe | 2022-26 month | Months at +10% | Worst fall |
|---|---|---|---|---|---|
| Momentum rule | +2.27% | 0.88 | +1.68% | 16% | −39% |
| Linear model | +0.81% | 0.54 | +0.69% | 3% | −28% |
| Tree model | +1.27% | 0.72 | +1.01% | 10% | −31% |
| Blend | +1.49% | 0.80 | +1.03% | 6% | −33% |
| Up-move hunter | +1.75% | 0.75 | +1.39% | 12% | −44% |
| Chance of +15% only | −0.08% | −0.02 | +0.73% | 19% | −44% |
| **Blend, uncorrelated** | +1.64% | **0.89** | +0.99% | 8% | −34% |
| Blend, QUBO basket | +1.39% | 0.83 | +0.84% | 6% | −32% |
| Blend, market gate | +1.19% | 0.74 | +0.19% | 3% | −30% |
| Up-move hunter, market gate | +1.33% | 0.67 | +0.74% | 7% | −35% |
| Up-move hunter, QUBO, gate | +1.31% | 0.70 | +0.59% | 6% | −38% |
| Blend, QUBO, gate | +1.02% | 0.70 | +0.13% | 2% | −29% |

## What it teaches

- **Big up-moves can be anticipated; their direction cannot.** The hunter's picks
  touched +10% within the month 49% of the time in 2022-26, against 35% for any
  share. It finds shares that move a lot, both ways. Ranking purely on the chance of
  +15% hit most often and lost money in 2016-21.
- **The surest calls were the market, not the share.** Shares given a 70% chance or
  more of touching +10% averaged +5.3% before costs. Any share on the same dates
  averaged +5.2%. They fell on 20 of 241 dates, in five spells, mostly rebounds
  after a fall, and the worst of those dates lost 12.9%.
- **"Quantum" added nothing.** The QUBO basket (the form quantum annealers solve, run
  here on an ordinary processor) lowered swings a little and returns too.
- **Going to cash under the 200-day average hurt**, as `IDEAS-STUDY.md` also found.
- **The simple momentum rule led in both periods.** Its lead in 2022-26 (t = 1.75) is
  below the bar, it was not the one chosen, and it fell 39% on the way.

## Limits

Company filings, news and options were not inputs: there is no dated archive of all
of them to 2012. Earlier studies here had already looked at 2022-26. Full costs are
charged every month even on shares held over, which is slightly harsh; slippage in a
fast market would be worse than 0.49%. The Nifty 500 comes from Yahoo, matching NSE's
own files within 0.004% on the 892 days compared.

Run with scikit-learn 1.10 and lightgbm 4.7, neither of which is deployed.

## Second round: a self-learning engine (22 December 2026)

`quant_desk_engine.py`, numbers in `quant-desk-engine.json`. The same signals, with
better portfolio mathematics: scores that re-weight 32 signals at every list from
finished windows, 10 or 25 shares, holding a share while it stays in the top three
baskets' worth instead of replacing all, inverse-volatility weights, and cutting
exposure when the market is volatile. Eighty versions, chosen on 2016-21, bar declared first.

Here 0.49% is charged only on the part of the basket that changes and the average
share is charged nothing, so these figures do not line up with the tables above.

Chosen: *blend, 25 shares, keep while good, equal weights, fully invested*. On
2022-26 it made **17.2% a year** after costs, against 11.2% for the Nifty 500 and
13.2% for the average share. Average month +1.41%, 63% of months up, 4% at +10% or
more, worst fall 28.4%. The lead has t = 1.0 on the average share and 1.6 on the
Nifty 500. **Edge: failed the t > 2 bar.** It is the best rule chosen in advance so
far, and worth a live paper record; it is not proof.

What helped, averaged over all versions in both periods: keeping good shares and
holding 25, not 10. What did not: scores that re-weight themselves at every list
(the adaptive one was the worst of the five in both), and scaling down in volatile
markets. Inverse-volatility weights made no difference.

2022-26 has now been read many times here. Only live results are new evidence.
