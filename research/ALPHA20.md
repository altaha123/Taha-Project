# Alpha 20 — Demat Elasticity & Recoil (20-Session +10% Net Study)

`backend/alpha20.py` · `backend/alpha20_feed.py` · `backend/alpha20_model.json` · `research/alpha20-study.json`

## Why standard 20-day breakouts and range screens failed

Across 1,476 NSE cash-market (`sec_bhavdata_full`) sessions from January 2021 through 29 December 2026 (2,576,123 corporate equity stock-days, `INE` ISINs only, excluding 504 non-`INE` ETFs and resetting segments across `>= 21%` overnight corporate-action gaps):

1. **Always-on 20-day volume breakouts lost money in every out-of-sample year (2024–2026).** Buying agile NSE shares (`₹5–250 Cr` 20-day median turnover) closing above a 20-session high on `>= 2x` volume at the next open reached a `+10.5%` gross target (`+10.01%` net after `0.49%` round-trip costs) before stop only `32.61%` of the time (`41.15%` touched `+10%`), averaging `-0.93%` net (`-4.15%` median).
2. **Sorting by 20-day ATR% picked symmetric gamblers.** Top-3 `ATR20` picks touched `+10%` `48.96%` of the time over 20 sessions, but hit their stop `54.48%` of the time (`59.59%` lost money), averaging `-1.46%` net (`-7.02%` median).
3. **Single-stock pullbacks in calm markets suffered adverse selection.** Buying an individual leader dipping below its 20-day cost basis while broad market breadth remained calm (`22%–72%`) averaged `-2.44%` net in 2021–2023 and `-0.30%` in 2024: isolated drops more often reflected company-specific selling than mispricing.

## What was created: Demat Profit-Breadth Recoil & Ticket Elasticity

NSE's full daily delivery report (`sec_bhavdata_full`) exposes four exchange-level microstructure quantities absent from standard OHLCV feeds: daily VWAP (`AVG_PRICE`), executed trade count (`NO_OF_TRADES`), delivered shares settled into demat accounts (`DELIV_QTY`), and delivery share (`DELIV_PER`).

From 46 completed sessions (a 41-session stock tensor plus 5 prior sessions for breadth trajectory), `alpha20.py` derives:

1. **Delivery-Weighted Cost Basis ($\text{DVWAP}_{20}$, $\text{DVWAP}_{40}$):**
   $$\text{DVWAP}_{W, t} = \frac{\sum_{k=0}^{W-1} \text{DelivQty}_{t-k} \cdot \text{VWAP}_{t-k}}{\sum_{k=0}^{W-1} \text{DelivQty}_{t-k}}$$
   Unlike simple moving averages or intraday-churned VWAP, $\text{DVWAP}_W$ estimates the volume-weighted cost basis of shares actually settled into demat accounts over $W$ sessions.
2. **Market-Wide Demat Profit Breadth ($B_{20, t}$):**
   The fraction of all eligible liquid NSE corporate equities trading above their own $\text{DVWAP}_{20}$. On the 2021–2023 training split, 20-session forward returns followed a sharp U-shaped phase curve across $B_{20}$:
   - **Recoil Zone ($B_{20} < 20\%$ or turning up off a 5-day trough $\le 22\%$ with $\ge 52\%$ advancers):** `38.9%–40.8%` base-rate `+10%`-first (`45.0%–50.2%` touched `+10%`; `+2.65%` to `+3.41%` 20-day net hold across the agile universe before stock selection). Macro/margin liquidation pushes `80%+` of recent demat buyers underwater simultaneously without company-specific adverse selection.
   - **Dead Zone ($20\% \le B_{20} < 45\%$ slow bleed):** Base-rate `+10%`-first drops to `27.2%–31.1%` (`-0.40%` to `-1.14%` net). Always-on screeners bleed capital here.
   - **Euphoric Climax ($B_{20} > 80\%$ or 5-day market median $> +3.5\%$):** Base-rate 20-day hold drops to `-1.78%` net as breakouts mean-revert.
3. **Institutional Ticket-Size Skew & Elasticity Asymmetry:**
   - Normalized rupee order fill size $\tilde{\tau}_t = (\text{Value}_t / \text{Trades}_t) / \text{median}_{20}(\text{Ticket})$ and 20-session VWAP-winning vs VWAP-losing ticket skew.
   - Upward vs downward RMS return asymmetry (`ret_asym`), Amihud price-impact elasticity per $\sqrt{\text{relative volume}}$, 10-day up-day vs down-day delivered value ratio, and 20-day VWAP-signed demat accumulation.

## Execution plan and purged annual walk-forward test (2024–2026)

- **Universe:** Agile NSE corporate equities (`INE`), close `>= ₹30`, signal-day turnover `>= ₹2 Cr`, prior 20-session median turnover `₹5 Cr` to `₹250 Cr` (excluding illiquid microcaps and sluggish mega-caps), `2.8% <= ATR20 <= 8.0%`, continuous 41-session history without `>= 21%` overnight gaps, not pinned to high/low on a `>= 4.8%` move.
- **Entry & Exit Geometry:** Entry at next session's Open ($O_{t+1}$).
  - **Target:** `+10.50%` gross ($1.105 \times O_{t+1}$), netting **`+10.01%`** after `0.49%` round-trip costs.
  - **End-of-Day Close Stop:** Daily close `<= -7.0%` below $O_{t+1}$ exits at the *next* session's actual Open ($O_{k+1}$).
  - **Intraday Catastrophe Floor:** `-12.0%` below $O_{t+1}$ (opening gaps below the floor fill at the worse Open; ambiguous same-day target/catastrophe bars resolve conservatively as stops).
- **Annual Purged Walk-Forward Fits:** Shallow regularized 3-class gradient-boosted trees (`max_depth=3`, `max_leaf_nodes=7`, `min_samples_leaf=1000`, `l2_regularization=150`) predict `[P(stop), P(target), P(time)]` and Expected Net Edge $E = 10.01 P_{\text{target}} - 8.20 P_{\text{stop}} + 0.50 P_{\text{time}}$. Every annual fit (`2024`, `2025`, `2026`) purges all 20-session paths crossing Jan 1 of the test year. Production scores exported trees in pure NumPy (`1.11e-16` max parity difference).
- **Selection:** During active **Demat Recoil** sessions, shares clearing $P_{\text{target}} \ge 42\%$ and $E \ge +1.50\%$ are ranked by $E$, keeping up to `3` uncorrelated picks per session (20-day return correlation `< 0.72`, 10-session per-symbol cooldown in replay).

### Out-of-Sample Results (`2024-01-01` through `2026-12-29`, 737 NSE sessions)

| Method | Signals (Dates) | +10% Net First | Touched +10% | Positive Net | Mean Net | Median Net | Hold-20 Net |
|---|---:|---:|---:|---:|---:|---:|---:|
| **Alpha 20 · Demat Recoil** | 290 (99) | **48.28%** | **59.09%** | **57.69%** | **+1.47%** | **+5.81%** | **+3.08%** |
| Alpha 20 + Thrust Toggle | 420 (146) | 45.71% | 56.28% | 57.00% | +1.18% | +3.65% | +2.67% |
| Matched-Date Raw ATR20 | 290 (99) | 43.45% | 58.39% | 48.54% | +0.02% | -2.63% | +1.50% |
| Matched-Date 20D Breakout | 207 (89) | 31.88% | 37.75% | 46.08% | -0.58% | -2.52% | +0.69% |
| All-Dates 20D Vol Breakout | 2,081 (721) | 32.61% | 41.15% | 42.89% | -0.93% | -4.15% | -0.50% |
| All-Dates Raw ATR20 | 2,211 (737) | 35.38% | 48.96% | 40.41% | -1.46% | -7.02% | -1.11% |

### Year-by-Year Out-of-Sample Breakdown (Alpha 20 · Demat Recoil)

| Year | Market Context | Signals (Dates) | +10% Net First | Touched +10% | Positive Net | Mean Net | Median Net | Hold-20 Net |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| **2024** | Rotational bull + election shock | 63 (21) | **66.67%** | **69.84%** | **74.60%** | **+4.84%** | **+10.01%** | **+6.38%** |
| **2025** | Small/mid-cap bear drawdown | 150 (51) | **38.00%** | **50.68%** | **50.68%** | **-0.21%** | **+0.38%** | **-0.70%** |
| **2026** | Multi-wave recovery & Dead-Zone chop | 77 (27) | **53.25%** | **66.67%** | **57.33%** | **+1.94%** | **+10.01%** | **+7.76%** |

- **Strict Intraday `-8%` Wick Stop Check:** Even replacing the EOD closing stop with an immediate `-8%` intraday wick stop (`+10.0%` target), the identical 290 entries achieved `47.93%` target-first and `+1.29%` mean net return after `0.49%` costs.
- **95% Moving-Block Bootstrap Intervals (20-session circular blocks):** `+10%` net target-first `39.22%` to `61.27%`; mean net return `-0.71%` to `+4.16%`.

## Honest limitations & risk disclosure

- **Probabilistic edge, never a guarantee:** Across 2024–2026 out-of-sample signals, `42.31%` lost money after costs and the worst `5%` averaged `-12.89%` (next-open gaps after an adverse close or catastrophe stop can exceed `-7%`). In prolonged multi-week bear waterfalls (such as early 2025), early recoil clusters can stop out before the final trough forms.
- **Selective abstention by design:** Alpha 20 fired on `99` of `737` sessions (`13.4%`). On the remaining `86.6%` of sessions—especially the `20%–45%` Demat-Breadth Dead Zone—standing aside avoids negative-expectancy churn.
- **Overlapping cohorts:** Signals within a multi-day washout cluster share market exposure and are not independent portfolio returns. Always size positions using the worst-5% stress loss (`~13%`) rather than the nominal `-7%` close line.
