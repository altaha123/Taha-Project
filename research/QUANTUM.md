# Quantum Research

Open **Ideas → Quantum Research** at `#ideas/quantum`. This research view never sends orders. It measures a long-only hypothesis and keeps the existing Beta strategy separate.

## What each tool measures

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

## Study and baseline results

The archive has 2,521 NSE weekday equity files from October 2016 through 18 December 2026. The 2017 onward panel has 1,024,009 eligible share dates. Each signal uses 21 completed sessions of the then-current universe. The shared Beta filters require continuity of symbol and ISIN, price at least ₹50, ₹5 crore current traded value, ₹10 crore median prior turnover and no large discontinuity, one-price session or apparent closing lock.

The 27 price, breadth and volume features exclude future data. Each year Y in 2024–26 uses training through Y−3 and isotonic calibration in Y−2 and Y−1. Labels crossing a training or calibration boundary are removed. The exported 2026 models therefore use training through 2023 and calibration in 2024–25. Raw scores determine rank, with alphabetical ties. Calibrated estimates can tie. Net close means and fifth percentiles use the same calibration bins. The separate fixed-model comparison trains through 2021, calibrates on 2022–23 and evaluates 2024 onward. It includes boosted trees, Bayesian logistic regression, an LSTM, a compact gated attention model, a correlated-peer graph, a four-qubit simulated kernel and a range baseline.

The default 10-session portfolio starts with ₹10 lakh on 1 January 2024. Each of three positions uses up to 10% of starting group equity. Entry is at the following open with a +10% target, a −5% stop and 0.49% round-trip costs on entry value. An opening gap below a stop fills at the open. A target gap fills at the target. Stops take precedence on ambiguous bars. Remaining positions exit at the last close. Unused cash earns zero. Positions never overlap groups.

Through 18 December 2026 the model ended at **₹7,36,256** across 212 trades and 7 unverifiable slots. CAGR was **−9.82%** and maximum daily drawdown **−28.37%**. The range comparison ended at **₹8,21,182** for **−6.43%** CAGR. A touch can still be followed by a loss. The 100% annual growth line illustrates an objective only.

Prices are unadjusted. Suspensions, corporate actions and missing records can bias results. The study discards outcomes with changed identifiers, gaps of 21% or more, missing sessions or a one-price entry. An unknown never causes selection of a replacement. Replay keeps those slots in cash or applies a 20% stress loss. Daily top-three hit rates treat unknowns as misses, and means omit unknowns. Daily signals overlap. No execution queue, intraday liquidity, actual tax bill or trading halt model is available. Historical comparisons are exploratory because repeated selection can overfit these dates.

## Forward record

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
python -m pytest backend/tests/test_quantum.py
node frontend/quantum-math.test.js
node frontend/tests/quantum-browser.cjs
```

The calendar checksum in beta_study.py rejects incomplete archive sets. Export verifies each compact tree scorer against XGBoost. Review both generated files, the dated study, cache version and regression values together when advancing the date window. The browser test uses Playwright with Chromium and accepts CHROMIUM_PATH or a saved public QR_SAMPLE JSON response for integration checks.

## Review, 22 December 2026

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
- **Changed:** Opportunity ranks opens with a warning that states what the daily top three lost at the
  chosen horizon, and "Similar scores · mean net" is gone from it and from the Portfolio lab.
  Update `topThree` in `frontend/quantum.js` when the study is republished; a test compares them.
- **Added:** the Quant Desk, a separate, slower method for the owner. See `QUANT-DESK.md`.
