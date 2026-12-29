"""Freeze paper batches before the open and grade them against the shared NSE bars."""
from contextlib import closing

import numpy as np

import market_calendar as market
import quantum_paper as paper
import rebound

FORWARD_TERM = 20


def _grade(db, rows, dates):
    bars = np.full((len(rows), len(dates), 4), np.nan)
    paths = [[] for _ in rows]
    for date in dates:
        found = db.execute("SELECT prices FROM bars WHERE day=?", (date,)).fetchone()
        prices = paper.unpack(found[0]) if found else {}
        for row, values in zip(rows, paths):
            values.append(prices.get(row["symbol"]))
    for i, (row, values) in enumerate(zip(rows, paths)):
        for j, bar in enumerate(rebound.path(row, values)):
            bars[i, j] = bar
    net, why, days, _ = rebound.limit_result(bars, [row["close"] for row in rows])
    return [dict(symbol=row["symbol"], reason=str(why[i]), end=dates[days[i]],
                 net=round(float(net[i]), 3) if np.isfinite(net[i]) else None)
            for i, row in enumerate(rows)]


def _plan(db, scan, asof, session, now):
    term = FORWARD_TERM
    plan = scan["plans"][str(term)]
    key = (rebound.VERSION, term)
    closed = []
    pending = None
    for day, blob, result in db.execute(
            """SELECT day, picks, result FROM rebound_runs
               WHERE version=? AND term=? AND active=1 ORDER BY day""", key):
        if result is None:
            dates = paper._window(day, asof, term)
            if len(dates) < term:
                if day != str(session):
                    pending = dict(day=day, elapsed=len(dates), rows=paper.unpack(blob)["rows"])
                break
            pick = paper.unpack(blob)
            result = paper.pack(_grade(db, pick["rows"], dates))
            db.execute("""UPDATE rebound_runs SET result=? WHERE version=? AND term=?
                          AND day=? AND result IS NULL""", (result, *key, day))
        closed.extend(paper.unpack(result))
    saved = None
    if pending is None:
        if paper._can_freeze(session, now):
            snapshot = dict(rows=plan["rows"], asof=asof, breadth=scan["breadth"], count=scan["count"])
            db.execute("INSERT OR IGNORE INTO rebound_runs VALUES(?,?,?,?,?,?,NULL)",
                       (*key, str(session), now.isoformat(timespec="seconds"),
                        int(bool(plan["rows"])), paper.pack(snapshot)))
        found = db.execute("SELECT saved,picks FROM rebound_runs WHERE version=? AND term=? AND day=?",
                           (*key, str(session))).fetchone()
        if found:
            saved, blob = found
            frozen = paper.unpack(blob)
            plan["rows"] = frozen["rows"]
            scan["breadth"] = frozen["breadth"]
            scan["count"] = frozen["count"]
    else:
        plan["rows"] = []
    verified = [t for t in closed if t["net"] is not None]
    started, decisions, batches = db.execute(
        "SELECT MIN(day), COUNT(*), COALESCE(SUM(active),0) FROM rebound_runs WHERE version=? AND term=?",
        key).fetchone()
    plan["paper"] = dict(saved=saved, started=started, decisions=decisions, batches=batches,
                         pending=pending, trades=len(verified),
                         unknown=sum(t["reason"] == "unknown" for t in closed),
                         unfilled=sum(t["reason"] == "unfilled" for t in closed),
                         hits=sum(t["reason"] == "target" for t in verified),
                         net=round(sum(t["net"] for t in verified)/len(verified), 3) if verified else None,
                         recent=closed[-10:][::-1])


def record(scan, asof, session):
    if not scan:
        return None
    with closing(paper.connect()) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS rebound_runs(
            version TEXT, term INTEGER, day TEXT, saved TEXT, active INTEGER,
            picks BLOB NOT NULL, result BLOB, PRIMARY KEY(version,term,day))""")
        _plan(db, scan, str(asof), session, market.now())
    return scan
