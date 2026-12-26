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

## Third round: company results, stress tests and the ceiling (22 December 2026)

**Results in the model** (`quant_desk_filings.py`, `quant-desk-filings.json`). About
50,000 quarterly filings, each used from the first close after it reached the
exchange: growth, surprise, margins, debt, cash, earnings yield and the share's move
on the day. Four arms declared in advance, the second round's trading rule unchanged,
read on 2020-26. Every arm uses only shares with a filing on file; that table holds
companies listed today, so **all absolute returns here are too good** and only the
comparison is sound.

| Inputs, learning horizon | A year | Lead over the average share (17.2%), t |
|---|---|---|
| Prices, 1 month | 23.7% | 1.5 |
| Prices, 1 and 3 months | 24.0% | 1.5 |
| Prices + results, 1 month | 21.9% | 1.1 |
| Prices + results, 1 and 3 months | 22.8% | 1.1 |

Filings changed the month by −0.04% (t = −0.2). **Helps: failed. Edge: failed.**

Stress on the last arm, a year: double costs 21.2%, bought a day late 21.2%, larger
half by turnover 18.7% (average share 16.0%), ten best companies removed 20.1%. It
beat all 1,000 random baskets charged the same costs. So the lead is not one lucky
draw or a few lucky names, but it is a tilt (towards momentum) that can go cold for
years: 2020-22 showed almost none of it.

**The ceiling** (`quant_desk_ceiling.py`, `quant-desk-ceiling.json`). Imaginary models
of known skill on real 2022-26 returns, best 10 shares, after costs:

| Rank correlation with the next month | Average month | Months up |
|---|---|---|
| 0 (guessing) | +0.6% | 54% |
| 0.03 | +1.2% | 58% |
| **0.06 (this engine)** | +2.2% | 63% |
| 0.10 | +3.2% | 68% |
| 0.20 | +5.7% | 80% |
| 0.30 | +8.7% | 87% |
| 0.40 | +11.9% | 94% |

Ten per cent a month needs a skill near 0.35, about six times this engine's. The real
engine also earns less than an imaginary model of equal skill, because its errors
bunch together.

**How long proof takes.** At the lead measured here (t = 1.5 in seven years), t = 2
would take about twelve years. A paper record of 6-12 months can expose a broken
engine; it cannot prove a working one.

## Live, for the owner (22 December 2026)

**Ideas → Quantum Research → Tools → Quant Desk**, on a device that holds the admin key.
`backend/quant_desk.py` is the method, `backend/quant_desk_feed.py` the live record,
`research/quant_desk_build.py` the training and the check. The same `features()` serves
both, so what is live is what was tested. On 21 December the server's own path and the
research files ranked 668 shares alike (rank correlation 0.998, 23 of the first 25 shared).

The live engine drops delivery and the price-made industries, which the server does not
have to hand. Bar declared first: within two points a year of the fuller engine, and ahead
of the Nifty 500. **Passed:** 15.7% a year over 2022-26 against 9.9% for the Nifty 500 and
12.7% for the average share (t = 0.7 on that lead: still not proof). Worst fall 31.7%.

**The risk meter failed as machine learning and ships as a table.** Trees on 33 inputs
scored AUC 0.625 for touching +10% and 0.600 for −10%; the plain 21-session range scored
0.648 and 0.641. Read off the range alone, fitted only on earlier years, 134,149 cases in
2022-26 were given 36.0% for a rise (36.0% happened) and 30.1% for a fall (30.7% happened).

The record: ranks are saved once, only before 09:15 IST; the basket is reviewed every 20
sessions; its value is recomputed from prices each time. A held share that changes its
symbol is counted as sold and bought again at a review. Keep `morning_cache/desk.sqlite`
(about 25 MB) across deployments. Refit each January: rebuild with
`quant_desk_build.py --rows --check --export` and bump the version, which starts a new record.
