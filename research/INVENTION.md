# The Invention study: four measures made up here

30 December 2026. The question: can mathematics invented for this market do what the old measures could
not? **Partly. It knows something new, but too little to make 10% in 20 sessions or to beat the leader score.** Nothing is
shipped. Definitions and protocol: `invention_lab.py`, committed before any result. Numbers: `invention-lab.json`.

- **Debt:** what a share is owed by the shares it usually follows, one-way influence only.
- **Loop:** the signed area drawn by price against volume: which of the two goes first.
- **Flip:** the part of the holders whose loss has just become a profit, less the reverse.
- **Road:** shares as cars placed by momentum: is the road ahead opening or jamming?

The combinations are new as far as I know. They are built from old pieces: Loop is a relative of the Levy
area, and Flip of the capital gains overhang.

Ten shares, 20 sessions, after costs. Chosen on 2017-21, read once on 2022-26: *Tension + leader*, the four
averaged, with the known leader score as the other half.

| | 2017-21 | 2022-26 |
|---|---|---|
| Tension + leader | +1.28% | **+0.97%** |
| Leader score alone, already on the site | +2.03% | +1.22% |
| Any share | +0.35% | +0.59% |

| Bar, 2022-26 | Result |
|---|---|
| MINIMUM: 90% of lists at +10% | **Failed** (8%) |
| AVERAGE: 10% | **Failed** (0.97%) |
| EDGE over the average share, t > 2 | **Failed** (1.3) |
| NEW: knows something the old measures do not, t > 2 | **Passed** (2.3) |

The new part is real by that bar, and small: rank correlation 0.012 in 2017-21 and 0.009 in 2022-26.
`QUANT-DESK.md` puts the skill needed for 10% a month near 0.35, about forty times as much.

After the fact: Loop (t 2.0 and 2.1) and Flip (2.2 and 2.6) carry it in both periods. Debt and Road do not.
Neither pays on its own: the best fifth of shares by Loop did no better than the average share. They might help
a larger model slightly. That is a new hypothesis and would need live results.
