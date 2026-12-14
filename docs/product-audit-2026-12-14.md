# Altaha product review · 14 December 2026

**Help a visitor understand one company in a minute, then show what changed when they return.** The first release should make the evidence behind a number as easy to find as the number itself.

This review covers the public homepage at 390 × 844 and 1440 × 900, the path from stored results to stock valuation, the historical investment calculator, and selected research and portfolio modules on main at `a5612d4`. The proposed stock cards were exercised in Chromium with simulated data. Signed-in journeys, broker transactions, legal status, data licences, production analytics and investment performance were outside this review. The recommendations below are experiments. No conversion lift has been measured.

## Corrections in this change

| What could go wrong | Consequence | New behaviour |
| --- | --- | --- |
| Four quarter ends spanning up to 400 days were accepted in `backend/valuation.py`. | A gap could change P/E and even replace a valid feed multiple. | Require four consecutive quarters ending at the latest reported period. Keep the provider fallback when available. |
| Growth used offsets in a list of rolling totals. | A missing period could turn a two-year change into apparent annual growth. | Compare the same month one, two or three years earlier. |
| Historical closes used period ends, a 95-day lookahead and today's multiple for the final point. | The chart could show results investors could not have known. Its median also influences the default exit multiple. | Each point uses a complete set of filings available before that session. Keep the actual close and disclose dates and source. |
| The browser replaced a zero payout with 20%. | The model could disagree with the API while still saying 0% on screen. | Preserve zero. Show the assumptions as they change and distinguish the model from the historical range. |
| A stock with 20 closes could receive a year of returns and twelve simulated purchases. | The displayed horizon and deposit comparison could be misleading. | Use calendar anniversaries and the next available close within seven days. Use the actual same dates for both cash flows. Show session count and omit the simulation on insufficient coverage. |

Historical P/E still estimates shares from current market cap and price. Dilution and buybacks can change the true historical multiple. The store keeps revisions, so earlier values can be unavailable. Same-day filings are excluded because release times may fall after the close. Four usable historical observations are required. The 7% comparison is illustrative, compounded on actual days divided by 365. The SIP percentage is gain on total contributions, not an annualized return.

## Next releases in priority order

1. **Explain a score in context.** In the stock header show the holding horizon, score band, peer group, coverage and latest reporting period together. Use the existing bands in [score_bands.py](../backend/score_bands.py). A 60 can be strong in this system. A score of 50 can reflect thin evidence. Let readers open the two biggest contributors and one missing input. Test comprehension by asking five new readers what the number means and which inputs they would check.
2. **Shorten the first mobile visit.** At 390 × 844 the first screen showed the market regime, one overlapping idea, three desk buttons and the first strategy selector. The first ranked row was below the fold. Test one compact market line, one ranked company with its reason and as-of date, then expandable desk details. Keep search visible. Compare time to first successful stock view and the share of visits that reach a second research action. Retain the current layout as a control.
3. **Make the record inspectable.** [The tracker](../backend/tracker.py) already records ideas and corresponding index returns. Reconcile the daily [scan job](../.github/workflows/ideas.yml) against recorded picks. For each strategy show pending, closed and unpriced counts, dates, a matching benchmark and drawdown. Label live results and simulations separately. Start a new cohort when methodology changes. A reader should be able to reproduce one result from dated entry and exit prices.
4. **Make returning useful.** Start with a watchlist change report. For each company, distinguish a new filing from a price move, a peer reranking or missing data. Link to the old and new inputs. [Forensic checks](../backend/forensic_trap.py) already exist. Show which checks ran and which lacked evidence before presenting any clean result.
5. **Test conversational screening with a small group.** [Ask AI](../backend/query_assistant.py) already validates queries through the real parser and is admin-only. Preserve that boundary. Build a separate metered member experience with editable conditions, a result count, and sources. Measure correct filters on a fixed set of representative questions before broadening access.

## Decisions and measurement

- Before expanding paid personal recommendations, get Indian securities counsel to review the exact holding-level quantities, alternatives and distribution channels in [action_plan.py](../backend/action_plan.py). The repository describes an unregistered service. Verify current status independently. Review commercial data redistribution rights separately.
- Reconcile filing freshness before using a stored result to override live ratios. [The analysis route](../backend/main.py) permits stale data. The new period label helps identify age, but cannot detect a newer filing missing from the store.
- Start with [existing events](../ANALYTICS.md). Measure the fraction of visits with a successful stock view within 60 seconds, then a section open or watchlist addition. Track failed views and seven-day return visits separately. Verify event delivery and coverage before interpreting the numbers. Collect no holding amounts or broker credentials for this experiment.
- Hold pricing constant during navigation tests. Decide on a lower entry tier only after measuring repeat use, trial conversion and per-user data and inference costs.
