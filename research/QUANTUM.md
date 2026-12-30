# Quantum Research

Open **Ideas → Quantum Research** at `#ideas/quantum`. This research view never sends orders. It measures a long-only hypothesis and keeps the existing Beta strategy separate.

## Rebound · 10% test

The **10% test** tab compares two paper accounts that wait for broad selling and a discounted entry. See [Rebound](REBOUND.md) for the exact rules, continuous order counts, the unsuccessful first search and the limits of the replay.

## Daily 20-session shortlist

**Today** shows the first 5, 10 or 15 shares from one ranked list. There may be fewer. Expand a share for the evidence available at ranking time. **What it learned** tracks the new experiment. **Tools** keeps the older screens. The separate news trial is available from Today. Its 60-session results and the older price backtests do not measure this ranking.

### What counts as success

For each saved morning, the test starts at that day's NSE open. It counts touches of +10%, +15% and +20% during the next 20 trading sessions including entry day. Independently, it records the worst low and the return at the twentieth close less an estimated 0.49% round trip. A stock can hit all three targets and still finish at a loss. No stop, order or target execution is assumed. The percentage on the stock row is the existing price model's +15% estimate only. The combined ranking has no validated probability or historical profitability claim.

The lists for comparison use the same screen and filters. One drops the circuit feature and fits its own coefficients. One sorts only by the existing price forecast. Rankings share many names and dates. Hit rates use verified observations and returns are averages of individual trades, not a portfolio simulation. The design is prospective because the live feeds are incomplete historically.

### Evidence and selection

* Use the existing liquid NSE universe and the active 20-session XGBoost forecast. Check for positive momentum or evidence from a business event, disclosure, delivery, net dealing or policy. Exclude extreme prior runs, active results warnings, adverse news and negative policy links. Broader market weakness appears as a caution. This is a watchlist.
* Match delivery to the last completed session. Compare delivered value with its usual value, and count the last five sessions with delivered quantity at least 1.5 times the median of the 20 sessions before the latest close. Rising versus falling volume pressure determines direction.
* Combine recent stored and current NSE bulk and block disclosures for the last five trading days. Deduplicate, net each client's trades by day, remove identified proprietary desks and near round trips, and use up to four net buyers and four sellers per symbol per day with at least ₹1 crore each. The card shows up to eight entries. Classification as an institution is a name-based estimate. Delivery cannot identify a person or prove continuing ownership.
* A client's history uses only purchases present by the morning after the trade. Compare the +15% hit with that day's universe and shrink the average difference toward zero using 20 neutral observations. A delayed disclosure can contribute to recent flow without being retrospectively credited as an earlier forecast. Name variants can split records.
* Join dated disclosures, orders, company news, expansions, results and the daily policy brief (PIB, DGFT, RBI, SEBI). Named policy directions take precedence. Other policy links require company evidence on the same topic or a specific nuclear exposure hypothesis. NTPC, BHEL, LT and MTARTECH are initial research links for a matching recent release such as a SHANTI Act notification. The rule does not establish a contract or a financial benefit. Review the source and exposure mapping regularly. Keyword readings may misinterpret context and miss material events.
* The source panel reports gaps. A missing source supplies no positive signal and can conceal risks. A preview with only market inputs is possible. No fabricated news is inserted.

### Learning and scheduling

The existing Render research clock requests a build before the open, warms news from 08:40 IST and revisits the preview from 08:55 until 09:15. A successful build within the final window saves one immutable snapshot of the full universe, features, shortlist evidence and comparison lists. A late first build stays unrecorded. Keep the data volume and `morning_cache/research.sqlite` across deployments. The new tables are `twenty_runs` and `twenty_results`, keyed by version and session. Change VERSION in quantum_twenty.py when changing feature definitions, costs or outcome rules.

Every build settles outstanding observations from the shared bars. Missing session files wait. Missing symbols, identifier changes, large gaps or an untradeable opening session remain unverified. The first verified close can adjust the next list. The full learning target gives 20% weight to each milestone, 30% to net return scaled by 15%, and 10% to the lowest move scaled by 10%. Return and downside inputs are bounded to ±1. The auxiliary one-day target uses the net close scaled by 5%. Ridge regression centres observations within each cohort and accumulates sufficient statistics once per horizon. It adds small one-day and larger 20-day corrections to explicit starting weights. Those initial weights are design choices. Better performance must be demonstrated on new mornings.

### Quantum calculation

For every stock, encode trend, delivery, disclosed flow and event strength in four qubits with Y rotations, a ring of controlled-Z gates and data-dependent Y rotations. The difference in squared overlaps with two reference states contributes to rank and is also a learned input. It is a similarity measure. The server simulates all 16 amplitudes exactly on CPU with NumPy. No quantum advantage is assumed.

For an independent check, save the public JSON response from `/ideas/quantum` as `snapshot.json` after it reports ready. In a separate research environment with Qiskit, run `python research/quantum_hardware.py snapshot.json`. The default uses Qiskit's exact statevector. With qiskit-ibm-runtime, an IBM account and explicit `--ibm-backend NAME`, the command submits two overlap circuits per finalist at 4,096 shots each, which can incur charges. Only circuit parameters are needed. This produces a separate hardware ranking of the finalists and never overwrites the paper record.

## Earlier price screen under Tools

**Price screen** shows up to three candidates. **Price screen backtest** and **Price screen paper trades** follow those specific rules. The original all-share target experiment has its own backtesting and validation screens.

### What the new models predict

The path experiment uses the existing panel, annual splits and 27 inputs. For each test year it fits five binary boosted-tree models and three return regressions. The two shorter classifiers estimate whether the price reaches 10% above the next open before the stop within five or ten sessions. Initial stop distance is 1.7 times the preceding 20-session mean true range in percentage terms, clipped to 4–10%. The open is observed first. A gap through the floor fills at the open, a gap over the target fills at the target, and if both levels are touched after the open the stop wins.

For 60 sessions, three classifiers estimate two consecutive closes at least 20%, 35% or 50% above the next open before the stop. The initial stop uses 2.5 average ranges bounded to 7–15%. From the session after the first close at +20% or higher, the floor rises to the higher of entry or the highest completed close discounted by 70% of the original percentage distance. Gains can continue beyond +50%. At the end of each strategy window remaining holdings exit at the close.

Each classifier uses isotonic calibration on 20 groups of raw scores during the preceding two years. Higher milestones cannot have higher reported probabilities. The return model for each window learns its realised exit return after a 0.49% round trip, clipping training labels to −25% through +80%. Each decile of its calibration scores supplies a mean and variance of **unclipped** net outcomes. The next year uses these frozen estimates. The new scores do not change the original Beta or target-touch models.

The market must have a nonnegative median five-session return and at least 45% of eligible shares advancing. A qualifying share must meet the 75th percentile of calibrated probabilities for the primary goal and have a positive estimated growth contribution. Position weights use half the mean divided by variance in fractional return units, capped at 12% of capital, 0.75% of capital at the initial stop including costs and 0.1% of typical traded value for the reference account. Weights round down to basis points. Qualifying shares are ordered by target probability, raw return forecast and then risk-adjusted growth. This is an individual approximation. Correlated losses, gap risk and uncertain inputs can exceed those limits.

### Historical evidence and forward testing

| Sessions | Dates from 1 Jan 2024 through | Trades | CAGR | Max drawdown | Median CAGR across start dates | CAGR with 0.99% costs |
|---:|---|---:|---:|---:|---:|---:|
| 5 | 18 Dec 2026 | 68 | +0.46% | −3.80% | −0.23% | −0.62% |
| 10 | 18 Dec 2026 | 64 | −2.49% | −9.52% | −2.38% | −3.38% |
| 60 | 4 Dec 2026 | 15 | +1.20% | −4.10% | −0.43% | +1.02% |

The primary simulation starts with ₹10 lakh and reviews entries every N sessions. It compounds gains and losses using whole shares, reapplies the liquidity cap to the current account and reserves each slot until the group ends. Drawdown uses daily closes. Each sensitivity run shifts the first entry by zero through N−1 sessions using complete groups only. The start dates overlap heavily. The other comparisons each vary one rule, leaving early exits in cash. A fixed 5% initial stop outperformed the variable stop for both short horizons on the primary dates. The 60-session capped comparison earned more than the uncapped rule. The market filter reduced exposure and losses in the shorter experiments. None of these findings establishes a profitable edge.

The same calendar has been examined before. Purging labels across training and calibration boundaries protects chronological evaluation, but the historical results still carry selection bias. Only prospective observations test these rules on genuinely new sessions. The new SQLite table `forward_books` uses a separate `path-2026-1` version and one ₹10 lakh account per window. A book can start before 09:15 IST only. Its selections, weights and stops are frozen, even if the choice was cash. The next group waits for the scheduled end. A missing price, changed identifier, large discontinuity or one-price opening session makes a trade unverifiable. Its slot stays in cash. No past periods are manufactured. Paper performance appears after settlement. The original daily ledger remains accessible under Tools.

## What each original tool measures

| Tool | Inputs and interpretation |
| --- | --- |
| Opportunity ranks | Five XGBoost models rank shares by the estimated chance of reaching a high relative to the next open. The five targets are +3%, +5%, +10%, +15% and +25% over 2, 5, 10, 20 and 60 sessions respectively. No stop applies to these labels. |
| Market regime | A three-state Gaussian hidden Markov filter with fixed priors on median return and breadth, with stress, rally and volatility rules. The chart uses today's eligible cohort throughout its 20-session history. |
| Sector rotation | Median weekly return, breadth, leading stock and turnover share shift when the scan has matching sector records. |
| Accumulation | Signed volume, delivered value and reported deals. Volume cannot reveal trader identity. |
| Business events | The public feed cache supplies dated disclosures, earnings, orders, news and cautions. Coverage varies. |
| Breakout signals | Range, close location, Hurst scaling, entropy, Haar energy, Katz dimension, fixed-parameter GARCH variance, Kalman gap and skew. The short window makes these exploratory. |
| Seven strategies | Existing Beta, momentum, accumulation, earnings, breakout, turnaround and compounder screens. Only Beta has a separate target-before-stop study. Screen matches and current events have no role in the historical forecasts. |
| Exit planner | Test a hypothetical entry, high close, target, fixed stop or trailing floor. |
| Portfolio lab | Range sizing, risk parity, quarter Kelly and approximate log growth. A 30% shrinkage of off-diagonal covariance, liquidity and position caps, whole shares and a historical tail-loss budget constrain the illustrations. The estimate uses just 20 returns. |
| Backtesting | Next-open entries, non-overlapping groups, daily portfolio values, comparison to the three largest average ranges, CSV export. |
| Validation | 1,000 seeded paired moving-block resamples, cost and missing-data stress, approximate deflated Sharpe and Bonferroni adjustment for 20 horizon and exit combinations. Extra tuning and dependence limit their interpretation. |
| Model comparison | Annual walk-forward scores and a separate nine-way comparison for the 10-session target. |
| Paper trading | Versioned public signal snapshots, observed outcomes and a parallel recalibration experiment. |
| Quantum lab | Up to eight shares, three selected when possible. Exhaustive search sets the reference for simulated annealing and a CPU QAOA state vector on a 49-point angle grid. The objective sums estimated chances less a positive correlation penalty. Measurement probabilities describe baskets, not stock returns. |

## Original study and baseline results

The archive has 2,521 NSE weekday equity files from October 2016 through 18 December 2026. The 2017 onward panel has 1,024,009 eligible share dates. Each signal uses 21 completed sessions of the then-current universe. The shared Beta filters require continuity of symbol and ISIN, price at least ₹50, ₹5 crore current traded value, ₹10 crore median prior turnover and no large discontinuity, one-price session or apparent closing lock.

The 27 price, breadth and volume features exclude future data. Each year Y in 2024–26 uses training through Y−3 and isotonic calibration in Y−2 and Y−1. Labels crossing a training or calibration boundary are removed. The exported 2026 models therefore use training through 2023 and calibration in 2024–25. Raw scores determine rank, with alphabetical ties. Calibrated estimates can tie. Net close means and fifth percentiles use the same calibration bins. The separate fixed-model comparison trains through 2021, calibrates on 2022–23 and evaluates 2024 onward. It includes boosted trees, Bayesian logistic regression, an LSTM, a compact gated attention model, a correlated-peer graph, a four-qubit simulated kernel and a range baseline.

The default 10-session portfolio starts with ₹10 lakh on 1 January 2024. Each of three positions uses up to 10% of starting group equity. Entry is at the following open with a +10% target, a −5% stop and 0.49% round-trip costs on entry value. An opening gap below a stop fills at the open. A target gap fills at the target. Stops take precedence on ambiguous bars. Remaining positions exit at the last close. Unused cash earns zero. Positions never overlap groups.

Through 18 December 2026 the model ended at **₹7,36,256** across 212 trades and 7 unverifiable slots. CAGR was **−9.82%** and maximum daily drawdown **−28.37%**. The range comparison ended at **₹8,21,182** for **−6.43%** CAGR. A touch can still be followed by a loss. The 100% annual growth line illustrates an objective only.

Prices are unadjusted. Suspensions, corporate actions and missing records can bias results. The study discards outcomes with changed identifiers, gaps of 21% or more, missing sessions or a one-price entry. An unknown never causes selection of a replacement. Replay keeps those slots in cash or applies a 20% stress loss. Daily top-three hit rates treat unknowns as misses, and means omit unknowns. Daily signals overlap. No execution queue, intraday liquidity, actual tax bill or trading halt model is available. Historical comparisons are exploratory because repeated selection can overfit these dates.

## Original forward record

`GET /ideas/quantum` schedules a background build and returns a dated status. The existing pre-open cron also warms it. Data comes from the shared NSE daily cache. Optional scan and event coverage can refresh independently. When the daily company scan lacks matching records, the view can label sectors from the packaged NSE industry directory using both symbol and ISIN. Financial screens can use the local statements store, excluding undated reports and filings after the signal day. These contextual fallbacks never affect eligibility, model scores, replay or recorded ranks. The API labels each source. Turnover shifts still require a matching scan. The first successful build before 09:15 IST freezes all eligible forecasts under the entry session in `morning_cache/research.sqlite` on the data volume. A late first visit cannot create an earlier record. Preserve this file across deployments. Each horizon settles after its last session using stored daily bars, with gaps flagged as unknown.

The parallel estimate adds prior matured hits and counts within each probability decile to a prior of 20 observations at the original predicted probability. Brier errors compare the two estimates frozen before entry. No automatic model promotion occurs. Bump the paper version when changing model weights, labels or costs.

## Reproducing the artefacts

Run from the repository root in a separate offline research environment with backend dependencies. This run used NumPy 2.3.5, pandas 2.2.3, scikit-learn 1.8.0, xgboost-cpu 3.5.0, LightGBM 4.7.0, CatBoost 1.2.10 and PyTorch 2.8.0 CPU. The server uses NumPy alone for scoring. Fetching archives requires network access. Use only locally built pickle caches.

```sh
python research/beta_study.py --fetch
export OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1
python research/quantum_lab.py build train
python research/quantum_challengers.py
python research/quantum_lab.py publish
python research/quantum_paths.py build fit publish
python -m pytest backend/tests/test_quantum.py backend/tests/test_quantum_strategy.py
node frontend/quantum-math.test.js
node frontend/tests/quantum-browser.cjs
```

The calendar checksum in beta_study.py rejects incomplete archive sets. Export verifies each compact tree scorer against XGBoost. The additional path study publishes backend/quantum_strategy.json and frontend/quantum-paths.json. Review all generated files, the dated study, cache version and regression values together when advancing the date window. The browser test uses Playwright with Chromium and accepts CHROMIUM_PATH or a saved public QR_SAMPLE JSON response for integration checks.


## Review, 22 December 2026

This covers the original ranking and its tools, not the target-before-stop screen in Tools.
Recomputed from `frontend/quantum-study.json` with the page's own calculator.

- **17 of the 20 horizon and exit combinations lost money** from 2024 to 18 December 2026 at the
  default settings. The best, +15% in 20 sessions with a target only, made 4.4% a year on
  100 trades, with a deflated Sharpe probability of 19%: the size of luck when twenty are tried.
- **The rank finds movement, not direction.** At ten sessions its AUC is 0.682; sorting by average
  range alone gives 0.679. The daily top three touched +10% 34 to 37% of the time and still lost
  0.2 to 0.6% on average each year.
- **"Similar scores · mean net" is too kind to the leaders.** It pools days, and the highest scores
  cluster on market rebounds. On 22 December the first share at ten sessions was shown +0.81%,
  while the daily top three averaged a loss in every tested year.
- **The highest chances are overstated:** at ten sessions 61% was said and 49% happened, at twenty
  57% and 39%. The middle of the range is well calibrated.
- **The quantum kernel had the lowest AUC of the nine models** (0.658). The Quantum lab's exhaustive
  search over eight shares is already exact, so the simulation cannot improve on it.
- **Fixed:** the deflated Sharpe probability was multiplied by 100 twice on the Validation page.
- **Changed:** All share forecasts opens with a warning that states what the daily top three lost at the
  chosen horizon, and "Similar scores · mean net" is gone from it and from the Portfolio lab.
  Update `topThree` in `frontend/quantum.js` when the study is republished; a test compares them.
- **Added:** the Quant Desk, a separate, slower method for the owner. See `QUANT-DESK.md`.

## Learning every night, 26 December 2026

`research/quantum_daily.py` rebuilt the study (the same 1,024,009 rows) and asked whether learning
from each day's outcomes helps. Rules were declared first; settings were chosen on 2020-23 and
2024-26 was read once per method. Change in Brier error against the fixed yearly model, 2024-26
(plus is better), with Newey-West t:

| Method | 2 | 5 | 10 | 20 | 60 sessions | Within-day AUC, t | Result |
|---|---:|---:|---:|---:|---:|---:|---|
| Counting every share (the page's first experiment) | −0.5% | −0.8% | −0.9% | −1.0% | −3.6% | same ranks | Failed |
| Careful daily correction | −0.1% | −0.3% | −0.4% | −1.0% | −3.3% | same ranks | Failed |
| Daily factor learner | −0.1% | −0.3% | −0.4% | −1.0% | −3.6% | −0.8 | Failed |
| Refit on all results so far | +0.1% | +0.1% | +0.5% | +0.8% | +2.6% | +2.1 | **Passed** |
| Refit on the last five years only | +0.1% | −0.1% | +0.1% | +0.5% | +1.5% | +0.9 | Failed |

The last two were added after the first three failed, so allow for five looks. The refit also
passed on 2020-23. Its gain is small, and the daily first three still made −1.25%, −0.54%, +0.04%,
+0.15% and −3.19% a trade at the five horizons. The test refitted quarterly; the site refits
nightly, which is the same method with fresher data but was not itself tested.

**How it runs.** `quantum-learn.yml` follows the bhavcopy job each evening. `quantum_nightly.py`
fetches the archive's files through the API, refits, and posts the models to
`/admin/quantum/model`. `backend/quantum_learn.py` refuses a malformed, older or far-off model.
The job will not train unless its sessions match the study's calendar. The archive now also
collects bhavcopies back to October 2016, so the first evenings only fill it in.

**The referee.** Both models' forecasts are frozen together before 09:15 and graded on the same
shares. After 60 graded mornings, a horizon where learning is worse with t < −2 returns to the
original by itself. The Learned tab shows all of it, including missed mornings.

**Missed mornings.** 24 December was not saved: GitHub starts the 08:00 IST job about six hours
late. `backend/research_clock.py` now starts both forward records from the server at 06:30.

## Reading the news, 27 December 2026

`research/quantum_events_lab.py` read every NSE filing since January 2017: 1.3 million, which made
180,496 events in shares that could be traded. The rules were written before the first result. Five
methods at three holding periods competed on 2019-22. The winner was read once on 2023-26.

| Method, five a day, after costs | 2019-22 lead (t) | 2023-26 lead (t) |
|---|---:|---:|
| **Learned daily from kind and reaction, 60 sessions (chosen)** | +1.30% (2.8) | **−0.04% (−0.1)** |
| The same without reading the news, 60 | +0.61% (0.8) | +0.39% (0.5) |
| Fixed points like the old Catalysts tab, 5 | −0.77% (−5.4) | −0.84% (−7.7) |
| Fixed points, 20 | −0.82% (−3.2) | −0.62% (−2.4) |
| Biggest first-day move, 5 | −0.84% (−5.5) | −0.75% (−6.9) |

Lead is over the average share bought at the same open. **No way of buying on news passed.** Reading
the news did not beat the same method without it (−0.43%, t −0.8).

**What held up.** Shares that lagged the market by 0.75 of their usual daily range on their results or
board news went on trailing the average share, before costs:

| Next | 2019-22 (t) | 2023-26 (t) | Same fall, nothing filed, 2023-26 |
|---|---:|---:|---:|
| 5 sessions | −1.06% (−5.7) | −0.87% (−5.1) | +0.01% |
| 20 sessions | −0.92% (−2.2) | −1.05% (−3.8) | 0.00% |
| 60 sessions | −1.99% (−2.9) | −1.07% (−2.8) | −0.29% |

This was found by looking at the averages after the main test failed, so its live record is the real
test. It is a reason to wait. It cannot be bought.

**How it runs.** `backend/quantum_news.py` works inside the daily build. It fetches the session's
filings, saves *every* event, and when 5, 20 or 60 sessions are up adds the results to the sums the
ranking is solved from. That is one small matrix, so the server learns each day without a training
job. `backend/quantum_events.py` is shared by the study and the site, so both see the same inputs.
`backend/quantum_events.json` holds the starting sums. Before 09:15 it freezes up to five shares and
the warnings. A failed read is never saved as a quiet day.

**The gate.** The five are shown as "on trial". The page calls them proven only after 240 graded
mornings with t > 2 against the average share after costs, about 15 months. The site also leaves
warned shares out of the five, which the study did not do.

**The page.** Today, What it learned and Tools. The price screen, its backtest and paper trades, the
price model lessons and the old Catalysts tab are all under Tools.

**Fixed.**
- An evening build was reused the next morning, so on those days no forecast was frozen: the evening
  may not record one, and the morning saw the same dates and did nothing. It now builds again.
- A sector-wide circular no longer scores a company. One about two railway lines in Odisha had lifted
  23 of the 40 shares shown. Two filings about one project count once.
- AI notes counted their daily limit against the wrong date, and failed without a word in the log.

**Known limits.** NSE only. It reads the subject and first lines of a filing, not the figures inside.
An overnight fall of more than 21% is treated as a split or demerger. Social posts are not read.

```sh
export IDEAS_DATA=research/.ideas-data
python research/quantum_events_lab.py fetch       # about an hour
python research/quantum_events_lab.py build test publish
```
