# Early Opportunities

Open **Stock ideas → Early Opportunities**. Eight setups appear first. Search by company or ticker, choose a setup or open **Alerts** to review confirmed moves. Expand a stock to see its evidence, liquidity, price history, invalidation level and confirmation time. The panel keeps its own filters when you change Ideas tabs.

**Enable alerts** requests browser permission only on a click. Keep the site open. Background throttling, a sleeping device or an unavailable broker may delay or prevent a notification. Signed-out visitors see daily setups. The site uses the same client-side sign-in convention as the existing Ideas desk for public market data. No new orders, chat messages or external subscription channels are created.

## How stocks get onto the watchlist

The daily scan preserves levels before the chart shortlist is trimmed. It uses completed bars, validates the trading date, and keeps the main-board NSE universe separate. A candidate can belong to several groups. The daily close must be at least ₹20 and the trigger must lie between that close and 15% above it.

| Group | Selection |
| --- | --- |
| Silent Accumulation | A tight base, an IPO coil, a contraction or a stealth accumulation setup qualifies. A daily change within ±2.5% also qualifies with at least 1.6× delivered value, three sessions of delivery strength or an exchange delivery trend flagged as quiet. |
| Impulse & Consolidation | Uses the impulse flag or quiet EMA pullback rules. A prior rise of at least 4% on at least twice usual volume or delivered value in the past ten sessions adds priority to a setup when current volume is at or below normal. |
| Business Catalysts | Adds dated exchange filings, firm orders, positive results, net disclosed buying of at least ₹1 crore or a results date within three calendar days. A scheduled result is shown as event risk. Press reports add context and links without triggering a signal. |
| First Volume Breakout | The last close rose at least 2%, finished in the upper 40% of the day and had at least 2× volume after a day below 1.5×. The additional Morning filters take up to five qualifying names each by daily volume and delivered value from outside the original top five. A quieter stock within 3% of its 20-session high can enter directly on a confirmed live break when median turnover is at least ₹2 crore. |
| Emerging Reversals | Adds 60-session turnarounds and a wider 20–35% range near the high. The wider pattern needs a close above the 50-session average, a firm 20-session EMA and a prior ten-session range no wider than 12%. This is separate from Emerging's listing-age screen. |

The original four Fundamentals lists, six Technicals & Charts lists and Swing & Radar remain in place. Emerging uses actual listed sessions and flags unverified age when price history cannot establish it. The separate Morning Watchlist checks a larger pool before applying the requested display limit. The standard Morning list still ranks by sustained volume. Breakouts can reveal all returned bases.

Priority combines the existing price setup, evidence of a prior impulse, the number of overlapping groups, delivery, sector strength, catalysts, liquidity and distance. This score is a sorting device. It has no probability or expected-return interpretation.

## Live confirmation

The server freezes each observed trigger for the session. It checks quotes on the existing intraday loop, then a separate worker checks the most recent completed five-minute candle for stocks above the level. Confirmation needs all of the following.

- The most recent completed daily snapshot must match the previous NSE session. The watch must have existed before the candle closed.
- The completed candle and the current quote must be above the trigger. Five-minute volume must reach 2× the median for the identical time slot in all 20 previous trading sessions. Missing history suppresses confirmation.
- Twenty-session median turnover must reach ₹1 crore and the candle's close times volume must reach ₹10 lakh. Where top-of-book quotes are available, spread must be at most 0.6%. Aggregate-only quotes instead require at least ₹1 lakh of displayed quantity valued at the last price on each side. The alert records which test ran.
- A gap of at least 2.5% above the trigger, a move at least 6% above it, an invalidated setup, an adverse filing or a stale quote prevents confirmation. If the broker supplies a last-trade timestamp it must be within 90 seconds. Otherwise quote freshness uses receipt time.
- One confirmation is recorded per symbol per trading session. The panel refreshes about every 20 seconds during market hours. Browser notifications skip the initial history and confirmations older than 90 seconds.

Delivery uses filed quantity where available, otherwise an estimate from traded quantity and delivery percentage. Delivered value uses exchange average price. Order size uses market capitalisation and trailing four-quarter revenue when available. EPS surprise is relative to the company's own history. Deals are deduplicated by trading date, client, symbol, side, quantity, price and type. Matched clients and proprietary desks are excluded from directional flow. The observation time of an exchange file can be later than a trade. It cannot establish an earlier entry.

## Operations and measurement

Use the existing single scanner process, persistent DATA_DIR, Dhan credentials with data access and the existing scheduled scans. The next completed universe scan creates the new levels. Previous scan formats can show a narrower tape-only list until then. The morning workflow checks generation times and warns on missing or stale levels. Check the live data indicator and the source timestamps under **How alerts work & data freshness**. A source check time is distinct from the trading date or publication time.

GET /ideas/early returns the dated screen. The compact query returns summary counts and confirmed rows. The expanded default list requests shown=true. Its timestamp records the server serving the first eight to an open panel. It cannot establish that a person read a row. A stock revealed only by a custom filter may lack that timestamp.

The scanner retains daily JSON observations in DATA_DIR/early for 120 calendar days. Run a review using the **same date's** completed NSE cash-market ZIP and an explicit round-trip cost assumption. This example uses 20 basis points.

    python backend/early_report.py /data/early/2026-12-16.json /data/morning_cache/2026-12-16.zip --costs-bps 20 --out review.csv

The report compares Morning's original five with alerts below +2% among stocks reaching +4% from the open. It reports minutes to the first observed +4% quote, sampled adverse and favourable excursions after alert, gaps, spread when known, turnover and an estimated return to the close after costs. An intraday spike between polls can be missed. The alert price is an observed quote and does not establish an executable fill. Record forward sessions before drawing performance conclusions.

## Replay checks

These levels were reconstructed from price and delivery history through the dates shown. They were selected for investigation after the moves and are unsuitable for estimating a hit rate.

| Stock | Completed session in 2026 | Watch level | Group |
| --- | --- | ---: | --- |
| Arrow Greentech | 15 Dec | ₹686.85 | Impulse & Consolidation |
| Rubicon Research | 14 Dec | ₹2,034.50 | Impulse & Consolidation |
| Ratnaveer | 11 Dec | ₹484.70 | Impulse & Consolidation |
| HFCL | 8 Apr | ₹76.40 | Impulse & Consolidation and Emerging Reversals |
| Bajaj Healthcare | 11 Dec | ₹350.60 | Impulse & Consolidation |

Only three intraday sessions per example were available locally. Confirmation requires 20 prior sessions, so the historical replay establishes watch levels only. The live path was exercised with simulated quotes and five-minute histories.
