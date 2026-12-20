# Original Beta study (archived)

See [the current rule and study](BETA.md) for the upside screen.

Beta asks whether a liquid NSE equity trades at least 10% above its next
opening price within five sessions, including the opening session. A high,
a fifth close and an executable trade are three different observations.
The screen is long-only. It has no stop, order, position size or return promise.

## Research design

* Inputs come from NSE's daily cash-market bhavcopies, using the old CM layout
  and UDiFF from 8 July 2024. The calendar contains 2,521 published weekday files
  from 3 October 2016 to 18 December 2026, including the warm-up. Weekend
  special sessions are outside the test. The live calendar uses Altaha's NSE
  trading holidays and can also skip special sessions.
* A company must trade in EQ, with an INE ISIN, unchanged symbol and ISIN,
  valid OHLC, positive volume and turnover, and a nonzero range for all 21
  sessions. This uses the securities present then, including names later
  delisted. A ₹50 minimum close, ₹5 crore turnover today and ₹10 crore median
  over the prior 20 sessions screen out thin trading. Discard opening gaps of
  21% or more in either direction and closes at the high or low after an
  absolute move of at least 4.8%. Those are imperfect corporate action and
  price band checks. Raw prices exclude dividends and can still reflect smaller
  corporate actions or incorrect prints.
* At close t, use only t and the preceding 20 sessions. The 24 inputs cover
  traded value, relative and sustained volume, signed volume, returns over
  multiple horizons, gaps, close location, distance to a breakout, range,
  volatility, upside and downside excursions, extreme days, relative strength,
  market breadth and price/volume interactions. The market reference is
  the median five-session return of that date's eligible stocks.
  There are no hindsight joins to today's constituents, fundamentals, news
  or sector labels.
* Fit three separate logistic models on complete observations in 2017–2021.
  Each input contributes a learned weight for its training quantile bin.
  Cuts use the 1st, 5th, 10th through 90th by tens, 95th and 99th percentiles.
  The negative log likelihood includes 50 times the sum of squared weights,
  with no penalty on the intercept. Freeze the weights. The outcomes are
  a +10% high, a +10% fifth close, and a −7% low relative to the next open.
  The fitted values rank candidates. They are not calibrated odds for any
  individual share.
* Compare 96 rules in 2022–2023. Score = high estimate + a × close estimate
  − b × downside estimate. Test a in {0, 0.5, 1, 2}, b in {0, 0.25, 0.5, 0.75,
  1, 1.5}, and minimum high estimates of 15%, 20%, 25% and 30%. Keep at most
  three per session, breaking ties alphabetically. Require signals on at
  least 40% of validation dates. Prefer a positive mean after costs at the
  fifth close, then maximise the observed touch rate plus half the difference
  between the finish and dip rates. Break ties by sample size.
* Omit labels crossing training or validation boundaries. Evaluate once from
  January 2024. Keep all selected observations in the hit-rate denominator,
  even when the opening session is locked to one price, a forward bar or
  identifier is missing or changed, or an opening discontinuity occurs.
  Such observations contribute zero to all three event counts, so downside
  can also be understated. They have no reported return.
* Closing returns deduct 0.49 percentage points per round trip, the same
  assumption as the other Ideas studies. Fees, spreads and slippage can
  exceed this. The separate target proxy caps winners at 10% gross whenever
  touched and uses the last close otherwise. It assumes a fill and is
  optimistic about execution. There is no way to resolve intraday ordering
  or queue priority from daily prices. Neither measure includes tax.
* The eligible benchmark averages each signal date's equal-weight hit rate
  with one weight per selected name. Intervals resample paired 20-session
  blocks 3,000 times with replacement and wrap at the end. They reflect
  clustering, not a guarantee against future changes in market conditions.
  The robustness checks include one name every fifth session on five
  staggered schedules and a separate five-session cooldown per symbol.
  A signal average is not a compounding portfolio return.

## Reproduce

Run from the project root with the backend requirements installed and SciPy
for the offline optimiser. The fitted models use only NumPy on the server.

```sh
python research/beta_study.py --fetch
OPENBLAS_NUM_THREADS=1 python research/beta_study.py --publish
python -m pytest backend/tests/test_beta.py backend/tests/test_morning.py
```

`IDEAS_DATA` overrides `research/.ideas-data`. The study checks the session
calendar before replaying and writes the complete holdout rows to
`beta-holdout.csv` in that directory. The private raw files stay out of git.
The original screen used the exported weights and record from `backend/beta_model.json`.
The [research tables](beta-study.json) include every validation trial.

## What the test found

The selected rule was **high + 0.5 × close − dip**, with a 15% minimum high
estimate. The fit used 328,515 complete observations. On the validation
period it returned +0.40% per signal on average after costs, with 20.66%
reaching the high threshold. The held-out period was less favourable.

| January 2024 to 18 December 2026 | Touched +10% | Closed ≥ +10% | Touched −7% | Mean net close |
|---|---:|---:|---:|---:|
| Beta | 20.43% | 8.63% | 31.50% | −0.49% |
| Highest 20-day average true range | 27.09% | 10.93% | 41.78% | −0.66% |
| Highest five-session momentum | 22.18% | 9.87% | 37.24% | −0.59% |
| Relative volume | 16.44% | 6.38% | 33.56% | −1.40% |
| Breakout distance | 19.51% | 8.26% | 31.13% | −0.61% |
| Five-session reversal | 16.48% | 7.48% | 27.92% | −0.66% |
| Model with no downside or close term | 24.43% | 10.28% | 40.73% | −0.82% |

Beta had 445 hits from 2,178 signals over 726 dates, including 19 unverifiable
signals in the denominator. The 95% block interval was 17.86–23.00%. The
same-date eligible benchmark was 9.93%. The estimated difference was
10.50 percentage points with a 95% interval of 8.41–12.59. Ranking by
volatility alone gave more touches in both directions. No method in the
table earned a positive average at the fifth close after costs.

Of the verified Beta outcomes, 58.31% lost money and the median net close
was −1.38%. The worst 5% returned −11.30% or less. The most adverse low
was −36.93%. Twenty-six signals reached +10% and closed below the opening
price. Even the assumed target fill averaged −0.45% net. Without overlapping
observations of the same company, 19.23% touched +10% and the mean net
close was −0.47%. The first name on each daily list touched +10% 21.63%
of the time. Following one name every five sessions gave 15.86–27.59%
depending on the starting date.

## Exploratory broad-decline filter

After seeing the primary test, we examined market declines, recovering
breadth after a decline, higher individual range and a rising market.
The optional filter keeps only dates when the eligible market's median
five-session return was −3% or worse. The ranking and fitted weights stay
unchanged. This is **post hoc research**. Future signals are needed before
drawing conclusions about profit.

* In 2022–2023, 48 of 156 signals reached the threshold across 52 dates.
* In 2024–2026, 84 of 273 reached it across 91 dates (30.77%). A −7%
  low occurred in 30.40% of signals and can occur within the same week. The mean fifth close net of costs was +1.93%. On those
  dates the highest-range benchmark touched +10% in 37.73% of cases and
  −7% in 41.39%, with a +1.37% mean net close.


### Separate 2012–2016 stress test

With the model and decline threshold frozen, we checked 1,291 earlier
weekday files including warm-up. The 2012–2016 signals had not entered
training, selection or the initial test. This is a backward stress test
because the weights were estimated on later observations.

Of the 456 signals on 152 decline dates, 135 (29.61%) touched +10%, 15.35%
finished there, and 45.18% touched −7%. The mean net close was **−0.23%**.
The frequency of large upward moves persisted, but the positive average
return did not. [Stress tables](../backend/beta_stress.json)

Run `python research/beta_stress.py --fetch` followed by
`python research/beta_stress.py` after building the primary model.
