"""Replay daily technical lists from NSE full bhavcopies saved as YYYY-MM-DD.csv.

Usage: python research/tape_replay.py /path/to/files > report.json
Supply consecutive sessions. This is a price/volume and delivery sensitivity
check, not the live record. No use of current fundamentals or future listings.
"""
import csv
import datetime as dt
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
import idea_outcomes as book
import setup_signals as signals
import tape_ideas as tape


def read(folder):
    prices, reports = {}, {}
    for file in sorted(folder.glob("????-??-??.csv")):
        day = file.stem
        expected = dt.date.fromisoformat(day)
        # Some NSE holiday URLs repeat the preceding file byte for byte.
        if reports and (folder / (next(reversed(reports)) + ".csv")).read_bytes() == file.read_bytes():
            continue
        with file.open(encoding="utf-8-sig") as src:
            for row in csv.DictReader(src, skipinitialspace=True):
                if row["SERIES"].strip() != "EQ":
                    continue
                if dt.datetime.strptime(row["DATE1"].strip(), "%d-%b-%Y").date() != expected:
                    raise ValueError(f"Wrong date in {file}")
                sym = row["SYMBOL"].strip()
                # Exclude known exchange-traded funds, retaining the index proxy for comparison.
                if sym != book.BENCH and sym.endswith(("ETF", "BEES")):
                    continue
                bar = tuple(signals.number(row[k]) for k in
                            ("OPEN_PRICE", "HIGH_PRICE", "LOW_PRICE", "CLOSE_PRICE", "TTL_TRD_QNTY"))
                if not book.valid(bar) or not bar[-1]:
                    continue
                prices[day, sym] = (*bar[:4], None)
                reports.setdefault(day, {})[sym] = (bar, signals.number(row["DELIV_PER"]), signals.number(row["DELIV_QTY"]))
    return prices, reports


def replay(folder, engine=tape, recipe=signals.RECIPE):
    prices, reports = read(folder)
    days = sorted(reports)
    if len(days) < 71:
        raise ValueError("Provide at least 71 NSE sessions, including warm-up and outcome windows")
    results = {k: [] for k in tape.TAPE_LISTS}
    trigger_results = {k: [] for k in tape.TAPE_LISTS}
    history = defaultdict(list)
    used_through = {}
    states = {k: defaultdict(int) for k in tape.TAPE_LISTS}
    bench_closes = []
    for i, day in enumerate(days[:-10]):
        snaps = {}
        bench = prices.get((day, book.BENCH))
        if bench:
            bench_closes.append(bench[3])
        old = prices.get((days[i-20], book.BENCH)) if i >= 20 else None
        regime_weak = len(bench_closes) >= 50 and bench_closes[-1] < (sum(bench_closes[-50:]) / 50.0) * 0.985
        for sym, (bar, pct, filed) in reports[day].items():
            if sym == book.BENCH:
                continue
            hist = history[sym]
            if hist and (hist[-1][0] != days[i-1] or abs(bar[3]/hist[-1][1][3]-1) > .35):
                hist.clear()
            hist.append((day, bar, pct, filed))
            if i < 60 or len(hist) < 25 or bar[3] < 15:
                continue
            window = hist[-21:]
            delivery = signals.delivery_record([r[0] for r in window], [r[1][4] for r in window],
                                               [r[2] for r in window], [r[1][3] for r in window],
                                               [r[3] for r in window])
            snap = engine.read_daily([r[1] for r in hist[-260:]], symbol=sym, today=day, meta={"delivery": delivery})
            if snap:
                if bench and old:
                    snap.update(relative20=snap["ret20d_pct"] - 100*(bench[3]/old[3]-1), benchmark=book.BENCH)
                snaps[sym] = snap
        if i < 60:
            continue
        snaps = engine._trim_feed(snaps)
        for key in tape.TAPE_LISTS:
            for row in engine.rank_list(key, snaps, called_on=day, regime_weak=regime_weak):
                sym, state = row["symbol"], row.get("timing", {}).get("state", "confirmed")
                states[key][state] += 1
                if used_through.get((key, sym), "") > day:
                    continue
                sessions = book.TAPE_SESSIONS.get(key, 10)
                plan = dict(symbol=sym, risk=row["plan"]["risk_pct"], reward=row["plan"]["aim_pct"],
                            sessions=sessions, snapshot=json.dumps(row))
                dates = days[i+1:i+1+sessions+2]
                if state == "confirmed":
                    event = book.evaluate(plan, dates[:sessions], prices, lambda *_: [])
                    used_through[key, sym] = event["mark_date"] if event["state"] == "closed" else dates[min(len(dates)-1, sessions-1)]
                    results[key].append(dict(event, id=len(results[key]), called={"date": day}))
                elif state == "near_trigger":
                    trig = (row.get("timing") or {}).get("trigger")
                    ev = book.evaluate_trigger(plan, dates, prices, lambda *_: [], trig, window=2)
                    if ev["state"] != "untriggered":
                        used_through[key, sym] = ev["mark_date"] if ev["state"] == "closed" else dates[-1]
                        trigger_results[key].append(dict(ev, id=len(trigger_results[key]), called={"date": day}))
    return dict(recipe=recipe, source="NSE full bhavcopy EQ", sessions=len(days),
                start=days[60], end=days[-11], scans=len(days)-70, cost_pct=book.COST,
                limitations=["Incomplete ETF screening, no sector caps for unknown sectors",
                             "Unadjusted prices, interrupted histories reset after gaps or >35% moves",
                             "No listing dates, intraday alerts, announcements, deals or financials",
                             "Ambiguous same-day exits unresolved. Overlapping trades are not portfolio returns."],
                counts=states, outcomes={k: book.summary(rows) for k, rows in results.items()},
                trigger_outcomes={k: book.summary(rows) for k, rows in trigger_results.items()})


if __name__ == "__main__":
    print(json.dumps(replay(Path(sys.argv[1])), indent=2, allow_nan=False))
