# The Billion study: search everything, and see what searching is worth

29 December 2026. The question: if billions of combinations are tried, is there one that makes
10% in 20 sessions? **Many did in the past. The best of them did not go on doing it.** Nothing here
is shipped. Code and protocol: `billion_lab.py`, committed before any result. Numbers: `billion-lab.json`.

## The search

3,863,823,750 rules: every set of one to three conditions on the share (15 readings, 6 cuts each)
with every set of up to three on the market (8 readings, 8 cuts each). 436,953,698 had enough past
cases to measure. NSE daily files, delisted shares included, 20 sessions held, 0.49% costs.

| | Average basket |
|---|---|
| The winner on 2017-20, used to search | +10.95% |
| The same rule on 2021-23, used to confirm | +11.71% |
| **The same rule on 2024-26, read once** | **+2.0%** |

It passed two periods in a row and then failed: six baskets, three made money, two reached +10%,
the worst lost 11.8%. All three bars failed (against random dates p = 0.18). The rule was fallen
shares far under their 200-day average with widening ranges, after the market had lost 8.7% in 63
sessions. The first two averages count overlapping lists; one basket at a time they rest on 11 and 6.

## Why more scenarios do not help

| Rules tried | Best found, 2017-20 | The same rule, 2021-23 |
|---|---|---|
| 1 thousand | +6.2% | +1.7% |
| 100 thousand | +11.9% | +1.1% |
| 10 million | +13.7% | +3.8% |
| 3.9 billion | +15.3% | +1.2% |

A bigger search finds a better past, not a better future. The later column rests on 2 to 41 lists
a row, so read it as noise around the any-share average of +1.3%.

**The luck control.** The same search was run five times on scrambled data, where no rule can work.
Its best rules still averaged +10.0% to +11.3% in the search period, and its winners +7% to +8% in both
periods. So a rule that "made 10% on past data" is what luck alone produces at this scale. The real
data did beat the scrambled data (15.3% against 11.3%), so there is some signal, but the best 1,000
real rules went on to make +2.9%, inside the +1.5% to +4.2% of the scrambled ones.

There are about 45 separate 20-session windows in four years. A trillion rules would still be judged
on the same 45, so the search was stopped at the size where the answer was already plain.

## What was built instead

`backend/spring.py`: the one simple rule that kept a smaller edge (`SPRING.md`), as a paper record.
On the 20 signals of 2022-26 the server's own code reads the same breadth as the study and picks 9.1
of the same 10 shares on average.
