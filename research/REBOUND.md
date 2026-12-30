# Rebound · Altaha 10% test

Open **Ideas → Quantum Research → 10% test**. This is a separate paper experiment.
Only the 20-session rule records new observations. The 10-session view is historical.
It leaves the existing shortlists unchanged and has no broker connection.

The hypothesis is that a market-wide sell-off can briefly push previously strong
shares below a reasonable entry price. The screen waits for a second discount
and accepts missed trades. A 10% net target is a per-share exit objective.
A 5% position that earns 10% contributes 0.5% to account performance.

## Continuous NSE replay

The same dates helped choose the rule. Treat these figures as exploratory.
Outcomes on one date share market risk. Neither the hit rate nor an average
profit is an assurance about the next trade.

| Metric | 10 sessions | 20 sessions |
|---|---:|---:|
| Signal dates | 44 | 36 |
| Orders / fills / distinct dates with fills | 220 / 122 / 38 | 180 / 96 / 31 |
| Hits among fills | 56 (45.9%) | 55 (57.3%) |
| Hits among all orders | 25.5% | 30.6% |
| Losses among fills | 39 (32.0%) | 32 (33.3%) |
| Mean net per fill | +3.38% | +3.60% |
| Worst fill | −8.92% | −9.70% |
| Mean net at 0.99% cost, unchanged exits | +2.88% | +3.10% |
| Same-day liquid universe under identical orders | +2.25% | +2.70% |
| Approximate 95% interval for excess mean | +0.40 to +1.91 pp | −0.37 to +2.20 pp |
| Account total change over entire replay | +22.62% | +18.63% |
| Maximum drawdown at closes | −3.54% | −2.40% |

The longer window reached the goal more frequently but tied up capital longer.
Its advantage over the simple same-day comparison is unclear. The 10-session
rule averaged −0.80% on its 12 fills in 2026. Neither rule filled an order in
2019. The screen can stay quiet for a long time.

## Exact paper rules

1. Use the 21 completed weekday sessions supplied by Altaha. Use EQ shares
   with INE identifiers, a stable symbol and ISIN, positive prices and volume,
   close ≥ ₹50, latest value ≥ ₹5 crore and prior 20-session median value
   ≥ ₹10 crore. Exclude one-price days, absolute overnight gaps ≥ 21% and
   a latest close at a daily extreme after a move of at least 4.8%. See
   `backend/beta.py` for the shared universe.
2. If more than 10% of eligible shares rose on the last close, stay in cash.
   Otherwise add five equal cross-sectional ranks. Prefer the 20-session mean
   true range (scaled daily by prior close) nearest 4.5%, a higher compounded
   return in the first 15 of the 20 daily changes, a lower final five-session
   return, a lower ratio of three-session to 20-session average true range
   and a larger best daily gain. Resolve ties alphabetically. No substitutions.
3. Reserve five slots of 5% of initial batch equity each. Each limit is 98% of
   the signal close for the next session only. Require a low strictly below
   the limit. Model a fill at the lower of open and limit. Each unfilled slot
   stays in cash. The 10 and 20-session accounts are independent.
4. Target 110.49% of the actual fill. Stop at 92%. If the open gaps below
   the stop use that open. Cap a gap up at the target. Otherwise a bar hitting
   both levels exits at the stop. On an intraday entry ignore the high, which
   could precede the fill. Only a close at or above target verifies the win
   that day, subject to the stop. Exit any remainder at the deadline close,
   counting entry as day one. Hold slots until the deadline even after
   early exits, including when all five orders miss.
5. Subtract 0.49 percentage points per round trip. A price discontinuity,
   missing share, changed identifier or locked day before exit makes the
   outcome unverified. No replacement trade. An early exit stands even if
   later files are missing. Cash earns zero. Fractional shares are assumed.
   Account equity marks open positions at each close after half the cost,
   and unverified slots stay in cash. Taxes, dividends, tick sizes, order
   queues, partial fills, impact and some corporate actions remain outside
   the simulation. Stops cannot set a maximum realised loss.

## What failed and why this remains a trial

The first search assumed a rebound was already underway. It used four choices
for each of four market measures and five ranking components, four stops
and two deadlines. The 2,097,152 combinations reused 2,605,232 stock-date
and exit evaluations during 2017–21. Settings overlap heavily. Timing rules
needed at least 25 non-overlapping batches and two per year, leaving 589,824
combinations at each horizon. Among those there were only 79 distinct
10-session calendars and 66 distinct 20-session calendars.

The training score averaged net returns plus two extra points for a target
and deducted one standard error across batch averages. In selection an
unknown trade counted as a stop plus cost. Each dimension was chosen by
averaging over other choices. A stricter challenger had to beat the mean
target rate and mean net of the grid rule across design and check periods,
with less than half losing, positive check returns, ≥10 design batches and
≥6 check batches. Neither challenger passed. In 2024–26 the original
rules lost 0.18% and 0.76% per trade respectively. There was no attempt to
recreate previous user trades or scores involving unavailable historical feeds.

After seeing those losses, we tried 36 more combinations across all periods.
These used advancing-share ceilings of 10% and 15%, three ranking methods,
open or one-day limits 1% or 2% below the signal close, and both deadlines.
The selected candidate uses the earlier challenger's rankings under a
different market condition. The stored sensitivity table retains all
variants. At a 15% breadth ceiling the same 20-session choice averaged
−1.40% in 2022–23. Results are sensitive to the threshold.

The split runs reset at January 2022 and January 2024 and exclude windows
crossing a boundary. The continuous replay allows cross-boundary trades.
Do not add the two series together. Comparisons average the outcome of
all eligible shares with verified fills on the same dates, weighting dates by
the number of selected fills. The approximate intervals resample adjacent
pairs of qualifying batches 5,000 times, keeping stocks together. They omit
model search and market regime uncertainty.

## Stress model

For each horizon the full continuous set of verified, filled paths supplies
five representative candles, with daily close return breaks at −3%, −1%, 1%
and 3%. The entry session uses its own fill-relative candle. Later candles
use the prior close. The transition counts include one neutral observation
per cell. Median candles and log moves rounded to one basis point allow
dynamic programming to merge paths with identical price and previous state.
An exit absorbs every continuation of that path.

The model sums over 9,765,625 possible 10-session sequences and
95,367,431,640,625 possible 20-session sequences. They are hypothetical.
After increasing the weight of the worst bucket by 50% and renormalising,
the estimated 20-session hit rate moved from 49.10% to 39.64% and mean net
from +2.52% to +0.36%. No additional independent observations are created.

## Reproduce and monitor

Use the backend Python environment and the same weekday NSE archives as
`research/beta_study.py`. The default folder is `research/.ideas-data/bhav`.
Its 2,521 sessions span 3 October 2016 through 18 December 2026. The replay
checks the project's calendar digest and uses 2016 for initial history. It
omits weekend specials. Use a new cache version if changing input definitions.

```sh
python research/beta_study.py --fetch
OPENBLAS_NUM_THREADS=2 python research/rebound_study.py --trades recovery.csv --limits limits.csv
python -m pytest backend/tests/test_rebound.py -q
node frontend/tests/quantum-browser.cjs
```

The study writes `backend/rebound_study.json`. In the limits CSV, filter
`period` to `continuous` for the table above. The other rows belong to
separate calendar splits. The API returns the experiment through
`/ideas/quantum`. The existing worker records each paper decision before
09:15 IST, including a decision to stay in cash. Only the 20-session rule is active. Persist
`morning_cache/research.sqlite` for the forward observations. Missed
mornings are never reconstructed. Change `rebound.VERSION` and regenerate
the study before changing a live rule. Only new, pre-recorded sessions can
give this rule a prospective test.
