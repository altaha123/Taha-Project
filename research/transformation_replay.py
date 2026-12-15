"""Rebuild the Fundamentals checkpoint from local NSE files, in session order.

python research/transformation_replay.py path/to/daily_zips path/to/announcements > backend/transformation_seed.json
Use YYYYMMDD.zip UDiFF bhavcopies and YYYYMM.json NSE corporate announcements.
Only include sessions with full filing coverage in the input directory.
"""
import datetime as dt
import json
import sys
from collections import defaultdict, deque
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
import transformation as screen  # noqa: E402


def replay(folder, filings):
    events = defaultdict(list)
    for path in sorted(filings.glob("??????.json")):
        if path.stem < "202407":
            continue
        for row in json.loads(path.read_bytes()):
            e = screen.filing(row)
            if e:
                events[e["filed"]].append(e)
    symbols = {e["symbol"] for group in events.values() for e in group}
    state = dict(sessions=[], confirmed=[], pending=[])
    history = deque(maxlen=51)
    for path in sorted(folder.glob("????????.zip")):
        if path.stem < "20240708":
            continue
        day = dt.datetime.strptime(path.stem, "%Y%m%d").date().isoformat()
        history.append(screen.prices(path.read_bytes(), day, symbols))
        if len(state["sessions"]) < 50:
            state["sessions"].append(day)
            continue
        previous = state["sessions"][-1]
        batch = [e for date in events if previous <= date <= day for e in events[date]]
        def lookup(sym, anchor):
            values = [p.get(sym) for p in history]
            return values[:-1] if anchor == previous else values[1:]
        state = screen.advance(state, day, batch, lookup)
        yield state


if __name__ == "__main__":
    for result in replay(Path(sys.argv[1]), Path(sys.argv[2])):
        for r in result["confirmed"]:
            if r["confirmed"] == result["sessions"][-1]:
                print(r["symbol"], r["filed"], r["confirmed"], r["close"], r["prior_high"],
                      r["volume_x"], file=sys.stderr)
    print(json.dumps(result, ensure_ascii=False, indent=2))
