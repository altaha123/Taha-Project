# The Volatility study: which shares make a 10% up-move in 20 sessions

30 December 2026. **Volatility tells you which shares can move 10%. It does not tell you which way.** The new law
did not beat plain volatility. Nothing is shipped. Code and protocol: `volatility_lab.py`, committed before any
result. Numbers: `volatility-lab.json`.

A hit is a high of +10% or more over the opening price paid, at any time in 20 sessions. Money is the share sold at
+10% when it got there, otherwise at the 20th close, after 0.49%.

## Plain volatility, 2022-26

| Fifth of shares | Usual daily range | Rose 10% | Fell 10% | Average money |
|---|---|---|---|---|
| Calmest | 2.2% | 20% | 15% | +0.1% |
| 2 | 2.9% | 30% | 24% | +0.2% |
| 3 | 3.4% | 36% | 30% | +0.3% |
| 4 | 4.1% | 41% | 35% | +0.3% |
| Wildest | 5.3% | 48% | 44% | +0.4% |

## The Escape law

Upward energy over four clocks, bent by five disagreements between a share's volatilities. 243 versions; the one
chosen on 2017-21 divides by TILT and NIGHT: large up days, but no larger than its down days, made while
the market is open and not overnight.

| Ten shares, 2022-26 | Hit +10% | Hit before falling 10% | Average money |
|---|---|---|---|
| Escape law | 46.5% | 41.2% | +0.03% |
| Plain daily range | 48.7% | 42.5% | -0.73% |
| Any share | 35.0% | 33.1% | +0.33% |

All four bars failed: SURE (90% hit), HALF (50%), BETTER than plain volatility (t = -0.8), MONEY. Shares that hit
took 7 sessions, the median. The 54% that did not lost 8.2% on average, which cancels the gains.

## What raised the chance

At market washouts (`SPRING.md`) the law's hits rose to 63% in 2017-21 and 55% in 2022-26. Spring's own
choice, volatile shares among the stronger half, did better: 66% and 60%, and averaged +4.7% and +4.2% held for
20 sessions. Selling at +10% cut that to 2.0% and 2.9%. So the best answer found here is three things together: a
volatile share, a strong one, and a market that has just sold off.

## Where it is shown

Quantum Research, the "10% Upmove" tab: `backend/spring.py` and `upmovePage` in `frontend/quantum.js`. It shows how
close the washout is, the ten shares that fit today, these odds, and a paper record of every basket. The rule is
Spring's, unchanged. Loss-making shares are marked and not removed, because the study did not remove them.
