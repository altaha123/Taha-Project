# Do chart patterns and breakouts lead anything?

`research/patterns_lab.py` · results in `backend/pattern_stats.json` · read by `backend/technicals.py`

Run on 2026-12-07. 685 stocks, events from 2016-01-01 to 2026-12-04.

## The short answer

1. **Relative strength works.** Rank every stock by its return over the last
   three, six and twelve months. The strongest fifth went on to beat the
   average stock, the weakest fifth went on to lag it, and that was true both
   before and after 2022.
2. **Breakouts, as this code detects them, add nothing on top of that.** A stock
   making a 52-week high or breaking out of a flag did do a little better than
   the average stock. It did not do better than other stocks that were just as
   strong and had not broken out. No kind of upward breakout passed that test,
   on daily or weekly bars.
3. **Two bullish shapes did worse than their peers** (cup and handle, ascending
   triangle, both on daily bars), and reclaiming the 200-day average was
   followed by a lag against the average stock.
4. **One breakdown was a real warning.** A close below a rectangle range on
   daily bars was followed by the stock falling behind similar stocks in both
   halves.
5. **The usual filters did not rescue it.** Heavy volume on the breakout bar,
   a close near the high, the detector's own score, being above the 200-day:
   none of them made the daily breakouts beat their peers in both halves.

So the screener keeps patterns and breakouts as a way to *find charts worth
looking at*, shows each one beside this record, and puts relative strength,
the measure that held up, in front of them.

## What was replayed

`backend/technicals.py` turns a chart into dated events: a pattern that was
still forming on one close and was closed through on the next bar, and four
plain events (a new 52-week high or low, a tight eight-week range broken
upward, the 200-day average reclaimed). The replay walks every session of
every stock, asks that module what it would have published on that close using
only the bars that existed then, and follows each event forward. It is the
same code the nightly scan runs, so these figures describe the rows the
screener shows.

* **Entry** is the next bar's open. Nobody trades the close that made the event.
* **Judged at** 20 sessions for daily bars and 12 weeks for weekly bars.
* **Lead** is the return less the average of every stock in the study over the
  same bars.
* **Edge** is the return less the average of the stocks in the same fifth of
  the market by relative strength on the day of the event. This is the column
  that matters: it asks whether the breakout told you anything you did not
  already know from the stock being strong.
* An event of the same kind in the same stock within 20 sessions (8 weeks) of a
  counted one is not counted again.
* The history is cut once at 1 January 2022. A kind is **proven** when its
  edge pointed the way the shape promises in both halves with a t of 2 or more
  on monthly averages, **contrary** when it pointed the other way in both, and
  **unproven** otherwise.

## Daily bars

### Relative strength on its own, held 20 sessions

| Fifth of the market | Lead over the average stock | Before 2022 | Since | t | Months ahead |
|---|---:|---:|---:|---:|---:|
| Strongest (rank above 80) | +0.92% | +0.84% | +1.01% | 5.4 | 73% |
| Rank 60 to 80 | +0.17% | +0.05% | +0.33% | 1.6 | 59% |
| Rank 40 to 60 | -0.19% | -0.23% | -0.15% | -3.2 | 37% |
| Rank 20 to 40 | -0.47% | -0.41% | -0.55% | -5.1 | 34% |
| Weakest (rank 20 or under) | -0.51% | -0.38% | -0.66% | -2.8 | 30% |

### Each kind of event, 20 sessions later

| Event | Times | Return | Rose | Lead | **Edge over peers** | t | Edge before 2022 | Edge since | Verdict |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| Bull flag | 9,743 | +1.82% | 51% | -0.20% | **-0.53%** | 0.1 | -0.83% | -0.26% | unproven |
| Tight range breakout | 9,211 | +1.44% | 52% | -0.43% | **-0.46%** | -1.5 | -0.35% | -0.57% | unproven |
| Bear flag (break down) | 9,076 | +1.39% | 53% | -0.02% | **+0.18%** | -0.1 | +0.16% | +0.20% | unproven |
| Double bottom | 8,200 | +2.12% | 53% | +0.08% | **+0.06%** | -0.1 | +0.10% | +0.03% | unproven |
| 52-week high | 8,180 | +2.54% | 55% | +0.40% | **-0.05%** | -1.3 | -0.22% | +0.12% | unproven |
| Double top (break down) | 6,281 | +1.04% | 52% | -0.34% | **-0.07%** | -1.8 | -0.23% | +0.06% | unproven |
| 200-day average reclaimed | 5,314 | +1.14% | 49% | -0.88% | **-0.52%** | -1.8 | -0.76% | -0.30% | unproven |
| 52-week low (break down) | 4,208 | +0.26% | 52% | -0.68% | **-0.16%** | -1.8 | -0.14% | -0.18% | unproven |
| Head and shoulders (break down) | 2,353 | +1.28% | 51% | +0.05% | **+0.35%** | 1.5 | +0.06% | +0.60% | unproven |
| Inverse head and shoulders | 2,158 | +1.44% | 51% | -0.14% | **-0.06%** | -0.8 | -0.37% | +0.22% | unproven |
| Rectangle range | 1,140 | +1.96% | 55% | +0.00% | **-0.04%** | 1.2 | +0.15% | -0.24% | unproven |
| Cup and handle | 1,032 | +1.40% | 50% | -0.78% | **-0.78%** | -2.9 | -1.41% | -0.18% | **contrary** |
| Rectangle range (break down) | 872 | -0.18% | 47% | -1.05% | **-0.66%** | -2.3 | -0.69% | -0.63% | **proven** |
| Ascending triangle | 755 | +1.61% | 53% | -0.82% | **-0.85%** | -2.2 | -0.91% | -0.77% | **contrary** |
| Rising wedge (break down) | 506 | +1.46% | 52% | -0.31% | **-0.58%** | -0.5 | +0.09% | -1.15% | unproven |
| Descending triangle (break down) | 405 | +0.83% | 50% | -0.63% | **-0.12%** | -0.8 | -0.26% | +0.00% | unproven |
| Falling wedge | 381 | +0.67% | 51% | -0.58% | **-0.32%** | 0.5 | -0.09% | -0.45% | unproven |

For a break down, a negative edge is the shape being right.

### The usual conditions, on every event of one direction

Edge over peers in the event's direction (positive is the event being right), for events that met the condition and those that did not.

**Upward events**

| Condition | Before 2022: with | without | Since: with | without | Helped in both |
|---|---:|---:|---:|---:|---|
| Volume at least 1.5 times usual | -0.64% | -0.07% | -0.05% | -0.44% | no |
| Closed within 1 ATR of the trigger | -0.37% | -0.60% | -0.25% | +0.06% | no |
| Closed in the top 40% of the bar (bottom, for a fall) | -0.43% | -0.69% | -0.21% | -0.27% | no |
| Above the 200-day (below, for a fall) | -0.35% | -0.92% | -0.09% | -0.90% | no |
| Relative strength rank 70+ (30 or under, for a fall) | -0.26% | -0.53% | -0.02% | -0.32% | no |
| Every detector check passed | -0.36% | -0.73% | -0.17% | +0.04% | no |

**Downward events**

| Condition | Before 2022: with | without | Since: with | without | Helped in both |
|---|---:|---:|---:|---:|---|
| Volume at least 1.5 times usual | -0.44% | +0.17% | -0.22% | -0.05% | no |
| Closed within 1 ATR of the trigger | +0.07% | -0.20% | -0.10% | +0.11% | no |
| Closed in the top 40% of the bar (bottom, for a fall) | +0.04% | +0.17% | -0.14% | +0.27% | no |
| Above the 200-day (below, for a fall) | -0.03% | +0.26% | -0.14% | +0.00% | no |
| Relative strength rank 70+ (30 or under, for a fall) | +0.20% | -0.11% | -0.02% | -0.15% | no |
| Every detector check passed | +0.02% | +0.06% | -0.03% | -0.52% | no |

## Weekly bars

### Relative strength on its own, held 12 weeks

| Fifth of the market | Lead over the average stock | Before 2022 | Since | t | Months ahead |
|---|---:|---:|---:|---:|---:|
| Strongest (rank above 80) | +2.76% | +2.91% | +2.56% | 8.6 | 81% |
| Rank 60 to 80 | +0.54% | +0.31% | +0.84% | 2.9 | 64% |
| Rank 40 to 60 | -0.51% | -0.74% | -0.20% | -4.0 | 35% |
| Rank 20 to 40 | -1.28% | -1.31% | -1.25% | -7.6 | 25% |
| Weakest (rank 20 or under) | -1.72% | -1.51% | -1.98% | -5.0 | 22% |

### Each kind of event, 12 weeks later

| Event | Times | Return | Rose | Lead | **Edge over peers** | t | Edge before 2022 | Edge since | Verdict |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| Bull flag | 2,880 | +8.20% | 59% | +1.28% | **-0.71%** | -1.6 | -0.71% | -0.70% | unproven |
| Double bottom | 1,839 | +6.24% | 56% | +1.02% | **+0.43%** | 0.3 | -0.32% | +1.11% | unproven |
| Bear flag (break down) | 1,650 | +5.65% | 57% | +0.26% | **+0.80%** | 1.7 | +0.64% | +0.95% | unproven |
| Double top (break down) | 1,295 | +4.04% | 54% | -1.86% | **-0.31%** | 0.6 | +0.50% | -1.05% | unproven |
| Inverse head and shoulders | 476 | +8.54% | 60% | +2.27% | **+1.65%** | 0.5 | +1.17% | +2.35% | unproven |
| Head and shoulders (break down) | 420 | +3.71% | 57% | -0.84% | **+0.48%** | -0.5 | +0.77% | +0.27% | unproven |
| Rectangle range | 234 | +4.89% | 56% | +1.10% | **+0.45%** | 0.3 | +1.15% | -0.27% | unproven |
| Cup and handle | 202 | +8.18% | 62% | +1.66% | **+1.07%** | -0.6 | -0.60% | +3.47% | unproven |
| Rectangle range (break down) | 160 | +3.83% | 57% | -2.80% | **-0.86%** | -0.4 | -1.45% | -0.08% | unproven |
| Ascending triangle | 156 | +6.28% | 64% | +0.51% | **-0.02%** | -0.6 | -0.72% | +0.95% | unproven |
| Falling wedge | 107 | +2.44% | 57% | -0.29% | **+0.49%** | 0.6 | -0.73% | +1.99% | too few |
| Rising wedge (break down) | 78 | +4.68% | 56% | -1.57% | **-0.61%** | 0.3 | +1.48% | -3.46% | too few |
| Descending triangle (break down) | 70 | -2.64% | 47% | -5.53% | **-3.42%** | -1.7 | +0.25% | -8.04% | too few |

For a break down, a negative edge is the shape being right.

### The usual conditions, on every event of one direction

Edge over peers in the event's direction (positive is the event being right), for events that met the condition and those that did not.

**Upward events**

| Condition | Before 2022: with | without | Since: with | without | Helped in both |
|---|---:|---:|---:|---:|---|
| Volume at least 1.5 times usual | -0.75% | +0.06% | +1.44% | -0.61% | no |
| Closed within 1 ATR of the trigger | -1.13% | +3.33% | +0.36% | +0.32% | no |
| Closed in the top 40% of the bar (bottom, for a fall) | -0.42% | -0.03% | +0.21% | +1.21% | no |
| Above the 200-day (below, for a fall) | -0.75% | +2.97% | +0.23% | +1.06% | no |
| Relative strength rank 70+ (30 or under, for a fall) | +0.32% | -1.32% | +0.50% | +0.12% | yes |
| Every detector check passed | -0.46% | +0.05% | +0.31% | +0.53% | no |

**Downward events**

| Condition | Before 2022: with | without | Since: with | without | Helped in both |
|---|---:|---:|---:|---:|---|
| Volume at least 1.5 times usual | -1.41% | -0.29% | +2.44% | -0.28% | no |
| Closed within 1 ATR of the trigger | -0.69% | +2.11% | +0.08% | +0.47% | no |
| Closed in the top 40% of the bar (bottom, for a fall) | -0.66% | +0.32% | +0.33% | -1.61% | no |
| Above the 200-day (below, for a fall) | +0.22% | -1.05% | +1.42% | -0.89% | yes |
| Relative strength rank 70+ (30 or under, for a fall) | -0.42% | -0.68% | -0.04% | +0.45% | no |
| Every detector check passed | -0.48% | -0.59% | +0.04% | +0.29% | no |

## How to read this, and what it cannot say

* **Small numbers.** The strongest fifth led by under one percent over 20
  sessions. A round trip costs about 0.49% here, so trading in and out of it
  monthly gives most of that back. Over 12 weeks the lead is several times the
  cost. Relative strength is a reason to prefer one stock over another, not a
  trading system.
* **Survivors only.** The stocks are today's Nifty Total Market list. A company
  that was delisted is missing, and a company that grew into the list is
  present before it qualified. That flatters every return here, and it flatters
  strong stocks most, so the true relative strength figures are somewhat lower
  than the table.
* **Many questions, one dataset.** Thirty kinds of event and twenty-four
  conditions were compared. One or two results with a t near 2 are expected by
  chance alone. The relative strength result (t of 5.4 daily, 8.6 weekly) is
  not in that category; the single "proven" breakdown and the two weekly
  conditions marked as helping could be.
* **These detectors, not every chartist's.** The finding is about the shapes as
  `backend/patterns.py` draws them. A different definition of a cup might do
  better. Any new definition should be put through this same replay before it
  is shown to anybody as a signal.
* **Prices are Yahoo's**, adjusted for splits, bonuses and dividends.

## What changed in the product because of it

* A breakout is a dated event, shown for five sessions (two weeks on weekly
  bars) and dropped if the price closes back through the level.
* Every breakout row carries its record: `(record: lagged)` for a kind that did
  worse than its peers, `(record: followed through)` for one that was proven,
  nothing for the rest.
* The results page shows the tables above under any query that uses a price or
  chart field, starting with "Strength held up. Breakouts on their own did not."
* The breakout cards say in their own text that these did no better than
  similar shares. `backend/tests/test_technicals.py` fails if a new replay
  finds an upward breakout that is proven, so that wording has to be revisited
  when the evidence changes.

## Running it again

```
python research/patterns_lab.py --fetch     # ten years of daily bars, about 6 minutes
python research/patterns_lab.py --run       # the replay, about 20 minutes on 4 cores
python research/patterns_lab.py --report    # the tables, and backend/pattern_stats.json
```

Run it after any change to `backend/patterns.py` or to the event definitions in
`backend/technicals.py`, and commit the new `pattern_stats.json` with the change.
