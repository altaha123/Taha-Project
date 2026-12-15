# Daily chart setups

The five Ideas lists share the same scanner. Each row has a setup score, a status, a primary setup and the other patterns it met before list caps. The primary is the highest scoring confirmed match, or the highest scoring match if none are confirmed. Scores rank patterns and do not estimate the probability of a gain. The **Primary only** filter hides secondary matches without changing the underlying list or its record.

## Reading the chart

Select **Chart** alongside a stock. The chart uses the final signal session as its right edge for daily matches. Hover or touch a candle for its OHLC and volume. Select 30, 60 or 120 sessions to change the visible window. Daily charts do not fabricate prices when the feed is missing or materially disagrees with the scan.

- **Breakouts** checks ranges, contracting bases, high-tight flags and retests. A contraction requires three successively narrower five-session ranges, the last under 6.5%, with lower median volume in the final window. The score considers relative strength, wick rejection and delivery.
- **Trend Pullbacks** distinguishes a quiet flag from a breakout or EMA recovery. Rising averages, higher lows, falling volume and reclaimed support strengthen the rank. Heavy-volume declines reduce it.
- **Swing Dips** requires a recovery candle after an oversold reading and evidence of an established trend. It checks body engulfment, hammer shape, nearby support and RSI divergence. Upcoming results and adverse headline keywords are warnings. Keyword matches can miss context.
- **Money Flow** compares share delivery to its prior 20-session median and counts high-turnover up days over three, five and ten sessions. Quiet and sustained accumulation are price and participation patterns. Only disclosures identify counterparties. The leading disclosed buyer is classified separately. Delivery quantities computed from rounded percentages carry an approximation mark. An upward intraday alert alone cannot qualify for Money Flow.
- **Emerging** distinguishes IPO bases, long ranges, the first correction after a breakout and quieter stocks gaining activity. The listing open is the first observed opening price on the verified listing date. Size uses market value when available, with a labelled filing-based estimate as fallback. The working bands are below ₹5,000 Cr, ₹5,000 Cr to below ₹20,000 Cr and ₹20,000 Cr or above. These are app conventions. Warnings for possible price limits, rising equity capital and poor liquidity are prompts to check the underlying data.

A developing setup within 3% of its level is **Near trigger**. A confirmed move over 6% above its reference is **Extended**. For a confirmed Money Flow signal the reference is the previous close. Live quotes can flag extension or invalidation but cannot confirm a developing daily pattern without its closing conditions. A full scan refreshes old snapshots after upgrade.

## Historical check

The source was the NSE full equity bhavcopy from July 1 through November 28, 2025. Two duplicate holiday reports were ignored. Of 104 distinct sessions, 60 initialized the scan and ten were reserved for exits. The 34 signal dates ran from September 25 through November 14. These periods overlap and do not provide independent estimates of long-run profitability.

| Setup | Old closed | Old avg net | New closed | New win rate | New avg win | New avg loss | New avg net |
|---|---:|---:|---:|---:|---:|---:|---:|
| Breakouts | 163 | −0.69% | 160 | 38.1% | 4.03% | −4.15% | −1.03% |
| Trend Pullbacks | 93 | −2.06% | 50 | 38.0% | 4.73% | −4.71% | −1.12% |
| Swing Dips | 167 | −2.14% | 159 | 36.5% | 3.77% | −3.92% | −1.11% |
| Money Flow | 162 | −1.21% | 154 | 32.5% | 4.49% | −4.30% | −1.45% |
| Emerging | 132 | −1.93% | 95 | 41.1% | 7.46% | −6.26% | −0.56% |

All five averages were negative. The revised rules reduced the average loss in three lists and increased it in two. A false breakout means a close or earlier exit below the trigger within the first three sessions. This occurred in 54 of 160 closed breakouts. The replay left five outcomes unresolved across the lists.

The previous rules reflect commit 9e1500d. Both runs used the same dates and daily execution model. The revised rules include only confirmed daily calls. The original engine treated developing and extended picks as eligible. Repeated calls on the same symbol in a list are skipped while a simulated position remains open. Entry is the next open. A stop or target ends the trade, otherwise the model exits after five sessions or ten for Emerging. Results deduct 0.49 percentage points per round trip. Ambiguous stop and target order remains unresolved. Maximum drawdown compounds closed returns in exit order with ties in publication order. Overlapping positions make this an artificial trade sequence, unsuitable as a portfolio drawdown estimate.

This replay uses raw EQ series prices and delivery with NIFTYBEES as the benchmark. It has incomplete ETF identification and no historical sector memberships, listing dates, announcements, intraday alerts, deals or financial statements. Discontinuous histories and price changes above 35% reset the lookback. Other corporate actions may distort results. Liquidity, slippage and fill constraints may increase actual losses. Forward records use separate recipe identifiers and the full available scan inputs.

## Reproduction

Save consecutive NSE files from `https://archives.nseindia.com/products/content/sec_bhavdata_full_DDMMYYYY.csv` as `YYYY-MM-DD.csv` in a separate directory. Supply at least 71 trading sessions. Use the project backend environment from the repository root.

```sh
python research/tape_replay.py /path/to/files > /tmp/new-replay.json
git show 9e1500d:backend/tape_ideas.py > /tmp/tape_v1.py
PYTHONPATH=/tmp:research python -c 'import json,sys,tape_replay,tape_v1
from pathlib import Path
print(json.dumps(tape_replay.replay(Path(sys.argv[1]), tape_v1, "tape-v1"), indent=2))' /path/to/files > /tmp/old-replay.json
```

The application displays the matching recipe from `backend/tape_replay.json`. The prior run is stored in `research/tape_replay_v1.json`.
