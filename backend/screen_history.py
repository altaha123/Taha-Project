"""Two completed market sessions for the query screener.

Only public company figures go on disk. A saved query is run unchanged on
both sessions, including on first use, without a per-account history job.
Store each field as a compressed vector to avoid loading two entire copies
of the fundamentals cache for every click.
"""
import datetime as dt
import json
import os
import sqlite3
import zlib
from contextlib import closing


def _path():
    return os.path.join(os.environ.get("DATA_DIR", "").strip() or os.path.dirname(__file__),
                        "screen_history.db")


def record(day, built, rows, fields):
    if not rows or not day or dt.date.fromisoformat(day).isoformat() != day:
        return
    with closing(sqlite3.connect(_path())) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS scans (day TEXT PRIMARY KEY, built TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS figures (day TEXT, field TEXT, data BLOB, "
                   "PRIMARY KEY(day, field))")
        db.execute("BEGIN IMMEDIATE")
        last = db.execute("SELECT day, built FROM scans ORDER BY day DESC LIMIT 1").fetchone()
        if last and (day, built) <= last:
            return
        db.execute("INSERT OR REPLACE INTO scans VALUES (?, ?)", (day, built))
        db.execute("DELETE FROM scans WHERE day NOT IN "
                   "(SELECT day FROM scans ORDER BY day DESC LIMIT 2)")
        db.execute("DELETE FROM figures WHERE day = ? OR day NOT IN (SELECT day FROM scans)", (day,))
        for field in set(fields) | {"symbol", "fy", "quarter", "tech_date", "price_date"}:
            data = json.dumps([r.get(field) for r in rows], separators=(",", ":"),
                              allow_nan=False).encode()
            db.execute("INSERT INTO figures VALUES (?, ?, ?)", (day, field, zlib.compress(data, 1)))


def pair(fields):
    """Read an atomic pair. Repeated scans on one market date occupy one slot."""
    if not os.path.isfile(_path()):
        return None
    with closing(sqlite3.connect(_path())) as db:
        db.execute("BEGIN")
        dates = db.execute("SELECT day, built FROM scans ORDER BY day DESC LIMIT 2").fetchall()
        if len(dates) < 2:
            return None
        keys = sorted(set(fields) | {"symbol", "tech_date", "price_date"})
        sql = "SELECT field, data FROM figures WHERE day=? AND field IN (%s)" % ",".join("?" * len(keys))

        def read(day):
            vectors = {k: json.loads(zlib.decompress(raw)) for k, raw in db.execute(sql, [day, *keys])}
            return [dict(zip(vectors, vals)) for vals in zip(*vectors.values(), strict=True)]

        (day, built), (prior, _) = dates
        return day, prior, built, read(day), read(prior)
