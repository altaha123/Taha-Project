"""Replay the watchlist on directories of YYYY-MM-DD.zip NSE CM files.

Supply a continuous series of regular sessions in date order. The first 21
are warm-up. Each later file scores the previous selection and only then
becomes input. The OHLC bars cannot tell us achievable returns at the high.
"""
import argparse
import csv
import datetime as dt
import sys
from collections import deque
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

import morning


def replay(files):
    past = deque(maxlen=morning.WINDOW + 1)
    for path in sorted(files):
        day = dt.date.fromisoformat(path.stem)
        current = morning.read_day(day, path.read_bytes())
        if len(past) == past.maxlen:
            for i, r in enumerate(morning.rank(list(past))[:5], 1):
                sym = r["symbol"]
                b = current.get(sym)
                if not b or b.isin != past[-1][sym].isin:
                    raise ValueError(f"Missing outcome for {sym} on {day}")
                yield (day.isoformat(), i, sym, b.open, b.high, b.low, b.close)
        past.append(current)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    writer = csv.writer(sys.stdout)
    writer.writerow(["session", "rank", "symbol", "open", "high", "low", "close"])
    writer.writerows(replay(args.folder.glob("????-??-??.zip")))
