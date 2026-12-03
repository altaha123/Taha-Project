# Live alerts: three lanes

The live alerts run as **three lanes on the same 20-second bulk quote**, costing zero extra Dhan API requests. Nothing you already had was taken away.

| | **Classic** | **★ Select (Intraday)** | **📈 Swing (Positional)** |
|---|---|---|---|
| What it is | The intraday breakout alerts you had | Fewer, high-conviction intraday calls aligned with strict daily trend, leading sector flow & live Nifty | Structural multi-day tight-coil breakouts (5–15 session hold) |
| How many | Up to 15 a day | Up to 6 a day (throttled to 3 on flat Nifty days ≤ 0.20%) | Up to 3 a day (max 1 per sector) |
| When | 9:30 am to 3:00 pm | 9:30 am to 1:30 pm | 10:15 am to 3:10 pm |
| Fires | Once the break has held 60 seconds | Held 60 seconds + strict daily trend + no Lagging sector + Leader ≥ 50 + no climax >6.5× RVOL + Nifty VWAP + no 50/200-DMA wall + no 20-day high / VWAP reclaim / late cross-lane chases | Tight-coil (≤0.90) Base / 52W / 20D high in uptrend (RSI 50–78, Leader ≥ 60, no Lagging sector, RVOL ≤ 10×), held 2 minutes |
| Stop & Target | 0.4%–1.5% (0.4× ATR floor), 1:2 | 0.4%–1.5% (0.4× ATR floor), 1:1.5 · 0.8R half-book & auto-trail stop to cost | 2.5%–6.5% (1.0× daily ATR), 1:2.5 · daily-close stop |
| Settings | `BO_*` | `BOS_*` | `BOSW_*` |

Both lanes read the same quote request every 20 seconds, so the second lane costs
no extra Dhan calls. Each lane keeps its own record, so after a few weeks the
numbers show which one makes more money.

## What you will see

**Telegram (your private chat)**
- A Classic call arrives exactly as before.
- If ★ Select confirms the same break a few seconds later, you get a short extra
  line: "★ Select confirms the 10:02 am call". That means both systems agree,
  and it is one of the day's strongest setups.
- A ★ Select call on its own (for example a midday setup Classic does not have)
  arrives as a full card with a ★ Select line.
- Optional follow-ups when a call reaches half-book (move the stop loss to cost),
  hits its target or hits its stop loss. Off by default: set `ALERT_UPDATES_TG`.

**Telegram (public channel)**: facts only, as before. No buy or sell, no
entry, stop or target. A break both lanes called is posted once, not twice.

**The Alerts page**
- Each call card shows its score, its setup ("Base breakout", "Fresh day high",
  "VWAP reclaim"…), volume, sector and lane, the half-book level, and a live
  status: `LIVE · ₹418.40 (+1.0%)`, `T1 HIT · Move SL to cost`, `TARGET HIT ✓`
  or `STOPPED OUT ✕`.
- A day timeline shows when each call fired, so you can see the calls spread out.
- "Testing a level right now" lists stocks at a breakout level this minute and
  what they still need ("confirming 1/2", "volume 1.9x, needs 2.5x").
- Filters: All · ★ Select · Classic · Active · BUY · SELL · Score 75+.
- The record compares Classic and ★ Select side by side.

## How ★ Select decides

On top of everything Classic checks:

1. **The break must hold.** A wick through the level at 9:31 that falls back
   20 seconds later is not a call.
2. **Volume against the stock's own habits.** "3x normal volume" is measured
   against what *this* stock trades at this time of day over its last five
   sessions, not one curve for every stock. Open-heavy stocks stop looking
   exciting every morning, and afternoon volume is judged fairly.
3. **Quality checks.**
   - It sits near the top of the day's range (the bottom, for a sell).
   - It is not stretched more than about 1.6% past VWAP.
   - It is not buying into a wall of sell orders.
   - Its sector is not falling against it.
   - Yesterday's high on its own needs extra volume.
4. **Sector and money flow count in the score.** A sector moving with the call,
   and money flowing into it, add points.
5. **Two setups the day makes later on.** These keep the afternoon alive:
   - **Fresh day high.** The day's high has stood for 30+ minutes, the pause
     held above VWAP, and the stock now breaks out on volume.
   - **VWAP reclaim.** A stock trending with the day pulls back to VWAP, holds
     it, and breaks its 15-minute high.
6. **A budget.** The 9:30 rush can use at most 3 calls. There are 2 calls at
   most at once and 2 per sector, and within one moment only the sector's
   leader goes.

## What got more reliable (both lanes)

- **Live results.** Every call's price, profit or loss, best and worst point and
  half-book hit are tracked every 20 seconds from the live price. The 4 pm
  check against 5-minute candles still has the final word.
- **Restarts.** The session's memory is saved every 3 minutes
  (`breakout_day.npz`), so a redeploy carries on where it was. An opening range
  missed by a late start is rebuilt from 5-minute candles in the background.
- **History.** The alert log no longer drops old rows. Older days move to
  `signal_log_archive.jsonl`, and the file is written safely, so a crash
  mid-write cannot wipe it.
- **Sectors** are filled in even when the morning had to rebuild the levels.
- **Volume clock.** The older volume curve read five minutes ahead and made
  mornings look busier than they were. Fixed.

## Fewer stop losses (December 2026)

Too many calls were hitting the stop loss. The engine was replayed over 54
sessions of real intraday bars to find out why (`research/alerts_lab.py`,
results in `research/alerts-lab.json`). Three rules changed, and the record
was fixed.

1. **The stop is set by how much the stock moves** (both lanes). It used to
   sit just back inside the level, often 0.4% to 0.6% away. For a stock that
   moves 4% a day that is inside its ordinary wiggle. The stop is now never
   nearer than 0.4 of the stock's average daily range, and still never more
   than 1.5% away. The stop is further away, so the same rupee risk means
   fewer shares.
2. **Classic starts at 9:30, not 9:20.** Every level crossed in the first
   five minutes used to fire at 9:20 together: 13 of the day's 15 calls in
   one minute, into the opening swings.
3. **Classic waits a minute.** A break is a call only if it is still there a
   minute after it first showed.

Classic's first 15 calls of the day, in the replay:

| | November (17 sessions) | September to October (37 sessions) |
|---|---|---|
| As it was | 58% hit the stop loss, 37% made money | 60%, 35% |
| + the new stop | 49%, 41% | 50%, 40% |
| + from 9:30 | 42%, 47% | 51%, 40% |
| + waits a minute (now) | 38%, 49% | 48%, 41% |
| Stopped within 5 minutes | 19% before, 1% now | 12% before, 1% now |
| Average result per call | about zero before, +0.22 risks now | about zero before and now |

**What this does not show.** Fewer stop losses in both periods, yes. More
money, only in November. In the two months before, the average call still
made about nothing before costs. Those months could only be replayed in
5-minute steps, which cannot show the 9:20 rush, so they test the new stop
well and the other two rules poorly. Trade small until the live record agrees.

**The record reads the candles in order.** The 4 pm check used to look at the
day's high and low after the call as one block, stop first. A call that hit
its target at 9:40 and fell back through its stop at 2 pm was counted as a
stop loss. On the replayed calls that turned 59% stopped and 31% at target
into 65% and 25%, and a result of about zero into −0.15 risks a call. Calls
marked from now on are right. Older rows keep what they were given.

**What did not help.** Score, volume (3x instead of 2x), longs only, a
stricter index filter, the kind of level: none separated good calls from bad
in both periods. The numbers are in `research/alerts-lab.json`.

To go back: `BO_STOP_ATR=0`, `BO_START_MIN=5`, `BO_CONFIRM_PASSES=1`.

## Judging the two lanes

`/intraday/stats` now has:

- `calls_by_engine`: Classic vs ★ Select in plain counts and average % per call.
- `engines.<lane>.by_setup`, `by_window` (opening / mid-morning / afternoon) and
  `by_direction`: win rate, expectancy, and average best and worst point.
- `by_shadow`: every Classic call records which ★ Select filters it would have
  failed. This shows, from Classic's own trades, whether each filter actually
  removes losers.

Under about 30 closed calls a row is noise. After that, switch off what loses.

## Settings

Change these on Render. No redeploy needed.

**Turning lanes on and off**

| Variable | Default | What it does |
|---|---|---|
| `BO_LANES` | `classic,select,swing` | Pick any combination: e.g. `select,swing` for only the two highest-conviction lanes |
| `TELEGRAM_PUBLIC_LANES` | `classic,select,swing` | Which lanes the public channel posts. `select,swing` posts only ★ Select & 📈 Swing |
| `ALERT_UPDATES_TG` | `t1` | Follow-ups in your private chat: `t1` (half-book, breakeven trail exit & target — default), `target`, `all` (also stops), or `off` |
| `MAX_ALERTS_DAY` | `15` | Classic's daily cap, as before |

**★ Select** (each `BOS_*` falls back to the Classic value where noted)

| Variable | Default | |
|---|---|---|
| `BOS_MAX_DAY` / `BOS_FLAT_MAX_DAY` | 6 / 3 | Calls a day (capped at 3 on flat Nifty days within ±0.20%) |
| `BOS_SLOT_OPEN` / `BOS_SLOT_MID` / `BOS_SLOT_PM` | 2 / 2 / 2 | Calls per session window |
| `BOS_MAX_PER_PASS` | 2 | Calls at the same moment |
| `BOS_MAX_PER_SECTOR` / `BOS_MAX_PER_SECTOR_PASS` | 2 / 1 | Per sector a day, and at the same moment |
| `BOS_START_MIN` / `BOS_END_MIN` | 15 / 255 | Minutes after 9:15: 9:30 am to 1:30 pm |
| `BOS_CONFIRM_PASSES` / `BOS_CONFIRM_MIN_GAP_SEC` | 2 / 60 | The break must still hold 60 seconds later |
| `BOS_SURGE` / `BOS_MAX_SURGE` | 2.5 / 6.5 | Last-5-minute volume vs the stock's usual (min / climax upper cap) |
| `BOS_RR` / `BOS_T1_R` / `BOS_TRAIL_BE` | 1.5 / 0.8 / on | 1.5R intraday target, 0.8R half-book, and automatic stop-to-cost trail after T1 |
| `BOS_MIN_SCORE` | 68 | Score needed, 0–100 |
| `BOS_REGIME` | 0.35 | Index % move against the call that blocks it |
| `BOS_DAILY_TREND` / `BOS_MA_WALL` / `BOS_INDEX_VWAP` | strict / on / on | Strict daily 20/50-DMA trend alignment (blocks mixed trends), 50/200-DMA overhead wall guard, and Nifty live VWAP guard |
| `BOS_BLOCK_LAGGING_MF` / `BOS_MIN_LEADER` | on / 50 | Block Lagging money-flow sectors on BUYs (Leading on SELLs) and enforce Market Leader floor |
| `BOS_BLOCKED_KINDS` / `BOS_NO_CHASE_ALERTED` | HIGH20,LOW20 / on | Keep 20-day highs in Swing only; block late cross-lane chases ≥10 min after Classic/Swing alerted |
| `BOS_WICK_MAX` / `BOS_MOM5_MIN` / `BOS_MIN_BURST_CR` | 0.45 / 0.05 / 0.4 | Max pullback from 15m extreme (%), min 5m directional expansion (%), min 5m rupee burst (₹ cr) |
| `BOS_UNIVERSE` | 250 | The most-traded stocks it watches |
| `BOS_MIN_RPOS` | 0.72 | Share of the day's range below the price |
| `BOS_MAX_VWAP_EXT` | 1.6 | Most % past VWAP |
| `BOS_MAX_BOOK_AGAINST` / `BOS_BOOK_REJECT` | 3.0 / 6.0 | Sell orders vs buy orders: points off, then refused |
| `BOS_SECTOR_AGAINST` | 0.5 | Sector % against the call that holds it |
| `BOS_PDH_SURGE` / `BOS_PDH_PACE` | 3.0 / 1.1 | Extra volume for a plain yesterday's-high break |
| `BOS_HOD` / `BOS_VWAP` | on / off | Fresh day high on; VWAP reclaim off by default |
| `BOS_MONEY_FLOW` | on | ±5 for the sector's money-flow quadrant |
| `BOS_REENTRY` | on | A second call later in the day, only on a new day-made setup |

**📈 Swing** (`BOSW_*` — multi-day positional breakouts)

| Variable | Default | |
|---|---|---|
| `BOSW_MAX_DAY` / `BOSW_MAX_PER_SECTOR` | 3 / 1 | Up to 3 positional calls a day, max 1 per sector |
| `BOSW_START_MIN` / `BOSW_END_MIN` | 60 / 355 | 10:15 am to 3:10 pm |
| `BOSW_CONFIRM_PASSES` / `BOSW_CONFIRM_MIN_GAP_SEC` | 2 / 120 | Must hold above breakout level for 2 minutes |
| `BOSW_SURGE` / `BOSW_MAX_SURGE` / `BOSW_PACE_FLOOR` | 1.8 / 10.0 / 1.3 | Last-5-min surge (with climax cap) & full-day volume pace floor |
| `BOSW_MIN_RISK` / `BOSW_MAX_RISK` / `BOSW_STOP_ATR` / `BOSW_RR` | 2.5 / 6.5 / 1.0 / 2.5 | Daily ATR stop (2.5%–6.5%), 2.5× target, exits on daily close below stop |
| `BOSW_RSI_MIN` / `BOSW_RSI_MAX` / `BOSW_MIN_LEADER` | 50 / 78 / 60 | Healthy daily RSI band & top market leader floor |
| `BOSW_MAX_COIL` / `BOSW_BLOCK_LAGGING_MF` | 0.90 / on | Tight pre-breakout coil (ATR5/ATR20 ≤ 0.90) & block Lagging sectors |
| `BOSW_HOLD_DAYS` | 15 | Tracking window in trading sessions (5–15 days) |

**Classic: the stop, the target, the start** (`BO_*`; Select follows the first three unless its `BOS_*` is set)

| Variable | Default | |
|---|---|---|
| `BO_STOP_ATR` | 0.4 | The stop is never nearer than this share of the stock's average daily range. 0 = as it was |
| `BO_MIN_RISK` / `BO_MAX_RISK` | 0.4 / 1.5 | Nearest and furthest the stop may be, percent |
| `BO_RR` | 2 | Target, in risks |
| `BO_START_MIN` | 15 | Minutes after 9:15 Classic starts: 9:30 am. 5 = 9:20, as it was |
| `BO_CONFIRM_PASSES` / `BO_CONFIRM_MIN_GAP_SEC` | 2 / 60 | The break must still hold 60 seconds after it first showed. 1 = call it at first sight, as it was |

**The two day-made setups** (whichever lane uses them)

| Variable | Default | |
|---|---|---|
| `BO_HOD_FROM_MIN` / `BO_HOD_PAUSE_MIN` | 75 / 30 | From 10:30 am; the old high must have stood 30 minutes |
| `BO_VWAP_FROM_MIN` / `BO_VWAP_TO_MIN` | 45 / 315 | 10:00 am to 2:30 pm |
| `BO_VWAP_TREND` / `BO_VWAP_TOUCH` / `BO_VWAP_HOLD` | 0.8 / 0.35 / 0.15 | Up 0.8% on the day; came within 0.35% of VWAP; never more than 0.15% through it |
| `BO_VWAP_STOP` | 0.25 | Stop this % across VWAP |

**Classic can borrow any ★ Select idea.** Every Select setting also exists for
Classic under `BO_*`. Waiting for the break to hold is on (`BO_CONFIRM_PASSES=2`,
a minute apart); the rest are off: `BO_USE_PROFILE=1` gives Classic the
per-stock volume profiles, and so on.

**Plumbing**

| Variable | Default | |
|---|---|---|
| `BO_TAPE` | 1200 | Passes of tape kept: the whole session |
| `BO_CHECKPOINT_SEC` | 180 | How often the session's memory is saved (0 = never) |
| `BO_RESTORE_GAP_MIN` | 10 | After a longer blind gap, breaks already under way are treated as old news |
| `BO_PROFILE_MAX_AGE` | 7 | Days a stock's volume profile stays usable |
| `ALERT_HOT_DAYS` | 60 | Days kept in `signal_log.json`; older days move to the archive |
| `LIVE_SAVE_SEC` | 120 | How often live prices are written to the log between events |
