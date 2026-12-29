# The Spring study: not shipped

29 December 2026. The question: can a rule that mostly waits in cash make at least 10% in
20 sessions? **No.** It did show a smaller edge that is worth a live paper record. Code and
protocol: `spring_lab.py`, committed before any result. Numbers: `spring-lab.json`.

## The rule

When 80% or more of the liquid shares are under their own 20-day average, buy ten shares at the
next open: from the better half on momentum and trend, those with the highest beta x volatility.
Sell at the close of the 20th session. Then wait for the next signal.

It was the best of 33 rules on signals from 2017 to November 2021, then read once on 2022-26.
NSE daily files from January 2016, delisted companies included, after 0.49% costs, no tax or dividends.

| | 2017-21 (chosen on) | 2022-26 (the check) |
|---|---|---|
| Baskets | 19 | 20 |
| Average basket | +4.7% | +4.2% |
| Baskets that made money | 79% | 65% |
| Baskets at +10% or more | 26% | 30% |
| Worst basket | -40.2% | -11.2% |
| Nifty 500, same windows | +1.0% | +1.6% |

| Bar, on 2022-26 | Result |
|---|---|
| MINIMUM: 90% of baskets at +10% or more | **Failed** (30%) |
| AVERAGE: the average basket makes 10% | **Failed** (4.2%) |
| EDGE: beats the same picks on random dates, p < 0.05 | **Passed** (p = 0.037) |

## After the fact: trying to break it

- Reinvested, 2022-26 made 16.4% a year against 9.3% for holding the Nifty 500, in the market a
  third of the time, idle cash earning nothing. Worst fall between baskets 11%.
- In 2017-21 the same rule fell 49%: it bought into the March 2020 crash. There is no stop in it.
- The lead over the average share bought on the same days is 2.3 points (t = 1.6), and over the
  Nifty 500 t = 1.45. Neither reaches 2. Most of the evidence is for the timing, on 20 baskets.
- Without its two best baskets the average is 2.6%.
- A signal at 15% breadth gave 4.4%, at 25% 2.1%, at 30% nothing. Buying a day late gave 4.2%,
  1% costs 3.6%, five shares 3.9%, twenty shares 3.4%.
- Selling a share when it touches +10% lowered the average to 2.9%: 60% of shares touched it, and
  the cap gave away the large winners that pay for the losers.
- "Forecast 8%", from the second family, averaged 9.7% on 9 baskets in 2022-26 but 0.4% on 15
  baskets in 2017-21. Picking it now would be choosing by hindsight.

2022-26 has been read by earlier studies, one of which suggested this idea. Only live results are
new evidence. On 29 December 2026 breadth was 27%; the signal is 20%.

## Live, on paper

`backend/spring.py` records it from the Quant Desk's price store: Quantum Research → Tools → Spring
paper test. Breadth is saved each trading morning before 09:15 IST, and ten shares when a signal comes and no
basket is open. It never sends an order or an alert. A late morning leaves a gap and is never backdated.
Bump `VERSION` if the rule changes. A search of 3.9 billion other rules found nothing better: `BILLION.md`.
