# Beta proprietary technique

The Ideas list is long-only. Its objective is a **10% rise from the next
open before a 5% decline**, over five NSE sessions including the opening
session. A share can reach the high after the loss threshold and still
count as a miss. The screen places no orders.

## Current rule

1. Use the 21 completed sessions and the same EQ, liquidity, identifier and
   price continuity checks as [the original screen](BETA-v1.md). The market
   reference is the median five-session return across that day's eligible shares.
2. Estimate the first event from the next open. A multiclass gradient-boosted
   tree model learns three mutually exclusive outcomes, target first, stop
   first or neither by the fifth close. Only the target score qualifies a
   share. The other outcomes describe a long position. There are no short calls.
3. Skip the whole day unless at least one eligible share scores 30% or more.
   Retain candidates scoring at least 20%. Sort these by descending 20-session
   average true range relative to the previous close, breaking ties by symbol.
   A share that opens the list can rank outside the first three.
4. Take up to three shares, skipping a name whose 20 daily returns have
   Pearson correlation ≥0.85 with any earlier selection. A constant series
   supplies no evidence of positive correlation. Never pad or replace names
   because of later data. The optional broad-decline filter hides the list
   when the market median is above −3%.

The inputs extend the original 24 measurements of price, traded value,
volume, volatility, gaps, relative strength, compression and market conditions.
For 20 close-to-close fractional returns, let
`U = sqrt(mean(max(r, 0)^2))` and `D = sqrt(mean(min(r, 0)^2))`.
The three added inputs are `100 U`, `100 D` and `U / (D + 0.0001)`.
Each class score starts with its log prior and sums the leaves of 55 trees.
A softmax converts those three scores to model estimates. The percentages
can be poorly calibrated, especially at the tails. They are used to select
observations and carry no assurance about any individual share.

## Evidence

The [replay tables](beta-upside.json) use 3,751 distinct NSE weekday files
from October 2011 through 18 December 2026, including warm-up. Fit anew for
each year from 2022 through 2026 using only complete observations since 2012
whose fifth session was in an earlier year. This purges windows that span the
cutoff. The model shipped with the app is the 2026 fit on 1,047,670 rows
ending by 31 December 2025. The server only scores the exported trees.
It does not automatically refit next year.

**This is exploratory.** We compared score ordering and range ordering,
different minimum scores and several exits after inspecting history. The
2024–26 period was previously studied for the earlier Beta. These annual
walk-forward estimates include model-selection bias. New prospective evidence
is needed to measure the selected rule independently.

| Jan 2024 through 18 Dec 2026 | Signals | +10% first | Any +10% high | +10% fifth close | Mean net with stop and target |
|---|---:|---:|---:|---:|---:|
| Beta upside | 228 | 31.14% | 40.35% | 19.30% | +0.50% |
| Previous Beta, same slots | 228 | 27.63% | 34.65% | 17.11% | +0.48% |
| Highest range, same slots | 228 | 30.70% | 39.91% | 19.30% | +0.43% |
| Previous Beta, every day | 2,178 | 18.09% | 20.43% | 8.63% | −0.73% |
| Highest range, every day | 2,178 | 22.64% | 27.09% | 10.93% | −0.86% |

Beta selected on 76 of 726 dates. Of 228 signals, 71 reached the target
first, 112 reached the stop first and 36 expired. Nine were unverifiable,
counted as misses and excluded from returns. The matched benchmarks choose
the same number of stocks on each of those 76 dates. The range benchmark
had **70 hits**, just one fewer than Beta. Much of the apparent improvement
over a daily ranking comes from selecting dates. The same-date average for
all eligible stocks was 15.39%, weighted by the number of signals per date.
With the broad-decline switch, 49 of 153 signals reached the target first.

Averaging hides substantial losses. **54.34% of verified outcomes lost money**,
the median was −5.49% and the worst 5% averaged −6.74%. Resampling 3,000
circular 20-session blocks gives approximate 95% intervals of 25.64–36.84%
for the hit rate and −0.40% to +1.55% for the mean net result. The paired
difference versus range on the same dates spans 0.00 to 1.70 percentage
points. These intervals omit uncertainty from rule selection and future
regime changes. Just one extra percentage point of trading costs would
turn +0.50% into −0.50%.

An earlier check covering windows completed in 2022–23 gave 28 hits on 90
signals and a +0.65% average net result. The 18 signals dated in 2023 alone
averaged −1.82%. The report includes each year, five staggered schedules
spaced five sessions apart and a comparison of threshold choices. Signals
can overlap and repeat a company. A signal mean is not a portfolio return.

## Execution assumptions and optional checks

* The first opening price sets both thresholds. Day one includes its full
  range. On subsequent days resolve the open before the high and low.
  Cap winners at +10% even after a gap up. A gap through the stop exits at
  the worse open. Seven losses gapped past the stop. Two daily bars with
  both crossings unresolved count as stop first. Exit survivors at the
  fifth close. Deduct 0.49 percentage points once per round trip, before tax.
* Missing forward bars, changed identifiers, a one-price opening day or a
  gap of 21% or more invalidate the observation. Real price limits, halts,
  slippage and corporate actions can produce worse fills. Data use raw
  prices, exclude dividends and omit weekend special sessions.
* On the same entries, exiting half at +5% and half at +10% with a common
  −5% stop averaged +0.34% net. A 5% trailing stop ratcheted on prior closes,
  without a target, averaged +0.64%. A target alone averaged +2.01% and
  holding until the fifth close averaged +2.19%. These rules have different
  loss exposures. The comparisons do not change the primary outcome.
* The position example uses the last close for illustration. The amount
  equals the smaller of 10% of the example budget and 1% of the budget
  divided by the larger of the historical worst-5% mean loss magnitude and
  5% plus costs. Round down to whole shares. Actual losses can exceed this.
* The API joins available same-session delivery, sector and financial data
  and dated public filings, disclosed deals, earnings, orders and news after
  selection. Cached data can be incomplete. The historical files lack a
  comparable point-in-time archive for these checks, so they cannot
  influence the ranking or its measured results.
* On request, a current selection can show the 09:15 IST opening bar and
  latest completed five-minute close. Confirmation requires a close above
  the signal high by less than 6%, at least ₹10 lakh traded at the closing
  price and at least twice the median volume for the same slot on the prior
  20 sessions. The separate options check shows put/call open interest for
  the nearest eligible expiry if available. Both checks depend on the feed.
  Waiting for a confirmation would change the entry and invalidate an
  assumed next-open fill.

## Reproduction

Run from the project root with the backend requirements and offline
scikit-learn 1.8.0, NumPy 2.3.5 and pandas 2.2.3. The checked-in original
model supplies the comparison. The fetch commands share the same local
archive and skip cached days. Only load trusted local research caches.

```sh
python research/beta_stress.py --fetch
python research/beta_study.py --fetch
OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1 python research/beta_upside.py --build --train --publish
python -m pytest backend/tests/test_beta.py backend/tests/test_morning.py
```

The study validates both calendars, then saves intermediate tables under
`research/.ideas-data/upside` or `$IDEAS_DATA/upside`. Training checks the
NumPy evaluator against the fitted classifier on every replay row. Publishing
writes the [study report](beta-upside.json) and [runtime model](../backend/beta_upside.json)
locally. No exchange archives or fitting libraries are deployed.
