"""
pit_store.py — Altaha Point-In-Time Data Store
================================================

WHAT THIS DOES (plain English):
Every time your screener scans the market, this file writes down exactly what
Altaha knew about every stock on that date — and never changes it afterwards.

Think of it like a set of signed, dated audit working papers. You can go back to
any date and ask "what did Altaha actually know on 3rd March?" and get the honest
answer, not today's revised figures.

WHY IT MATTERS:
Without this, every backtest you run is contaminated. You'd be scoring a stock in
March 2024 using financials published in June 2024 — results look brilliant, live
performance doesn't match. This file is what makes your numbers trustworthy.

DESIGN RULES (deliberate, do not "fix" these):
  1. Writes are INSERT OR IGNORE. The FIRST value written for a
     (date, symbol, factor) wins. Re-running a scan cannot rewrite history.
  2. Nothing is ever UPDATEd or DELETEd. This is an append-only ledger.
  3. WAL mode is on, so reads never block writes.

NO EXTERNAL DEPENDENCIES. Standard library only.
"""

import json
import math
import os
import sqlite3
import threading
from contextlib import contextmanager
from datetime import date, datetime, timezone, timedelta

# Where the point-in-time database lives.
#
# BUGFIX: this was a bare relative filename, so the database landed in
# whatever directory the process happened to start in — next to the code on
# Render, which replaces that directory wholesale on every deploy. Every
# universe scan writes factor snapshots here, and every deploy destroyed
# them, so the one dataset in this project that can only be built by waiting
# was being reset to empty on a weekly basis.
#
# tracker.py and scan.py had already learned this: DATA_DIR points at a
# mounted disk in production and falls back to the code directory locally.
# ALTAHA_PIT_DB still overrides everything for anyone who wants it elsewhere.
_HERE = os.path.dirname(os.path.abspath(__file__))
_DATA_DIR = os.environ.get("DATA_DIR", "").strip() or _HERE
try:
    os.makedirs(_DATA_DIR, exist_ok=True)
except Exception:
    _DATA_DIR = _HERE

DB_PATH = os.environ.get("ALTAHA_PIT_DB", "").strip() or \
    os.path.join(_DATA_DIR, "altaha_pit.db")

# One-time migration: a database written by an earlier build sits in the code
# directory. Move it onto the disk rather than starting the record again.
_LEGACY_DB = os.path.join(_HERE, "altaha_pit.db")
if _LEGACY_DB != DB_PATH and os.path.exists(_LEGACY_DB) and not os.path.exists(DB_PATH):
    try:
        os.replace(_LEGACY_DB, DB_PATH)
        for _suffix in ("-wal", "-shm"):
            if os.path.exists(_LEGACY_DB + _suffix):
                os.replace(_LEGACY_DB + _suffix, DB_PATH + _suffix)
    except Exception:
        pass

_local = threading.local()

# Why the store is where it is, and whether it worked. Filled by _connect() on
# the first attempt and read by diagnostics() / coverage_report().
#
# This exists because the store failed in production with sqlite's famously
# unhelpful "unable to open database file" and there was no way to tell from
# outside whether DATA_DIR was unset, the directory was missing, the disk was
# read-only, or the path had been pointed at something that was not a
# directory at all. A store that silently records nothing is worse than one
# that is absent, because the absence is at least visible.
_state = {
    "configured_path": DB_PATH,
    "active_path": DB_PATH,
    "data_dir": _DATA_DIR,
    "data_dir_from_env": bool(os.environ.get("DATA_DIR", "").strip()),
    "fell_back": False,
    "last_error": None,
}


def _writable(path):
    """Can this process actually create a file in that directory?"""
    probe = os.path.join(path, ".altaha-write-probe")
    try:
        with open(probe, "w") as fh:
            fh.write("x")
        os.remove(probe)
        return True
    except Exception:
        return False


def _open(path):
    conn = sqlite3.connect(path, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA busy_timeout=30000")
    # One connection per THREAD lives in the threading.local() below, and each
    # carries its own page cache. SQLite's default is about 2 MB; across a
    # request threadpool that is tens of megabytes of duplicated cache for a
    # database only a few MB in size. 2000 KiB -> 256 KiB.
    conn.execute("PRAGMA cache_size=-256")
    conn.execute("PRAGMA temp_store=MEMORY")
    conn.execute("PRAGMA mmap_size=0")      # no per-thread mmap windows
    return conn


def _connect():
    """
    One connection per thread. Safe under ThreadPoolExecutor.

    Falls back to the code directory if the configured path cannot be opened.
    An ephemeral store that records today's scan is worth more than no store
    at all, and the fallback is reported loudly rather than hidden — every
    caller that surfaces coverage also surfaces the fact that persistence was
    lost, so this cannot quietly become the permanent arrangement.
    """
    conn = getattr(_local, "conn", None)
    if conn is not None:
        return conn

    path = _state["active_path"]
    try:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        conn = _open(path)
    except Exception as e:
        _state["last_error"] = f"{type(e).__name__}: {e}"
        fallback = os.path.join(_HERE, "altaha_pit.db")
        if path == fallback:
            raise
        _state["fell_back"] = True
        _state["active_path"] = fallback
        conn = _open(fallback)

    _local.conn = conn
    return conn


def diagnostics():
    """
    Everything needed to explain a store that is not recording, without
    shelling into the box. Never raises.
    """
    out = dict(_state)
    d = os.path.dirname(_state["active_path"]) or "."
    out["dir_exists"] = os.path.isdir(d)
    out["dir_writable"] = _writable(d) if out["dir_exists"] else False
    out["db_exists"] = os.path.exists(_state["active_path"])
    try:
        out["db_size_mb"] = round(os.path.getsize(_state["active_path"]) / 1e6, 3) \
            if out["db_exists"] else 0.0
    except Exception:
        out["db_size_mb"] = None
    out["persistent"] = bool(out["data_dir_from_env"]) and not out["fell_back"]
    if not out["persistent"]:
        out["warning"] = (
            "The point-in-time store is NOT on a persistent disk, so everything "
            "it records is lost on the next deploy. Mount a Render disk and set "
            "DATA_DIR to its mount path."
        )
    return out


@contextmanager
def _tx():
    conn = _connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise


# --------------------------------------------------------------------------
# Schema
# --------------------------------------------------------------------------

SCHEMA = """
-- One row per scan run. Lets you tie snapshots back to a run and its regime.
CREATE TABLE IF NOT EXISTS scan_runs (
    run_id        INTEGER PRIMARY KEY AUTOINCREMENT,
    as_of_date    TEXT NOT NULL,
    started_utc   TEXT NOT NULL,
    universe_size INTEGER,
    regime        TEXT,
    notes         TEXT
);

-- The core ledger. Long format: one row per stock per factor per date.
-- Long format is deliberate — you can add new factors forever without ever
-- having to alter this table or migrate old data.
CREATE TABLE IF NOT EXISTS factor_snapshots (
    as_of_date  TEXT    NOT NULL,
    symbol      TEXT    NOT NULL,
    factor      TEXT    NOT NULL,
    value       REAL,
    text_value  TEXT,
    run_id      INTEGER,
    written_utc TEXT    NOT NULL,
    PRIMARY KEY (as_of_date, symbol, factor)
) WITHOUT ROWID;

CREATE INDEX IF NOT EXISTS ix_snap_symbol_factor
    ON factor_snapshots (symbol, factor, as_of_date);
CREATE INDEX IF NOT EXISTS ix_snap_date
    ON factor_snapshots (as_of_date);

-- TIER 1: the filing-date table. This is the point-in-time anchor.
-- It records WHEN the market actually learned each number.
CREATE TABLE IF NOT EXISTS filings (
    symbol       TEXT NOT NULL,
    period       TEXT NOT NULL,      -- e.g. 'FY2025', 'Q1FY2026'
    filing_date  TEXT NOT NULL,      -- ISO date the filing hit the exchange
    filing_type  TEXT,               -- 'RESULTS', 'ANNUAL_REPORT', 'SHP', ...
    headline     TEXT,
    url          TEXT,
    source       TEXT,               -- 'BSE', 'NSE', 'MANUAL'
    ingested_utc TEXT NOT NULL,
    PRIMARY KEY (symbol, period, filing_type)
) WITHOUT ROWID;

CREATE INDEX IF NOT EXISTS ix_filings_date
    ON filings (filing_date);

-- Forward returns, filled in later by the backtest harness.
CREATE TABLE IF NOT EXISTS forward_returns (
    as_of_date   TEXT NOT NULL,
    symbol       TEXT NOT NULL,
    horizon_days INTEGER NOT NULL,
    ret_pct      REAL,
    bench_ret_pct REAL,
    excess_pct   REAL,
    computed_utc TEXT NOT NULL,
    PRIMARY KEY (as_of_date, symbol, horizon_days)
) WITHOUT ROWID;
"""


def init_db():
    """Create tables if they don't exist. Safe to call on every app start."""
    with _tx() as conn:
        conn.executescript(SCHEMA)


# --------------------------------------------------------------------------
# Writing snapshots
# --------------------------------------------------------------------------

def start_run(as_of=None, universe_size=None, regime=None, notes=None):
    """Call once at the beginning of a scan. Returns run_id."""
    as_of = _as_date(as_of)
    with _tx() as conn:
        cur = conn.execute(
            "INSERT INTO scan_runs (as_of_date, started_utc, universe_size, regime, notes)"
            " VALUES (?,?,?,?,?)",
            (as_of, _utcnow(), universe_size, regime, notes),
        )
        return cur.lastrowid


def snapshot(symbol, factors, as_of=None, run_id=None):
    """
    Record everything Altaha knows about ONE stock on ONE date.

    factors: a plain dict, e.g.
        {"composite": 88.4, "roce": 24.1, "rs_63d": 12.7,
         "archetype": "Momentum Breakout", "sector": "Auto"}

    Numbers go in `value`, strings go in `text_value`. Anything else is
    JSON-encoded into text_value. Nones are skipped.

    Calling this twice for the same (date, symbol, factor) does NOT overwrite —
    the first write stands. That is the whole point.
    """
    as_of = _as_date(as_of)
    now = _utcnow()
    rows = []
    for name, raw in factors.items():
        num, txt = _split_value(raw)
        if num is None and txt is None:
            continue
        rows.append((as_of, symbol, name, num, txt, run_id, now))

    if not rows:
        return 0

    with _tx() as conn:
        conn.executemany(
            "INSERT OR IGNORE INTO factor_snapshots"
            " (as_of_date, symbol, factor, value, text_value, run_id, written_utc)"
            " VALUES (?,?,?,?,?,?,?)",
            rows,
        )
    return len(rows)


def snapshot_many(records, as_of=None, run_id=None):
    """
    Bulk version. `records` is a dict of {symbol: factors_dict} or a list of
    (symbol, factors_dict) pairs. Much faster than looping snapshot().
    """
    if isinstance(records, dict):
        records = records.items()

    as_of = _as_date(as_of)
    now = _utcnow()
    rows = []
    for symbol, factors in records:
        if not factors:
            continue
        for name, raw in factors.items():
            num, txt = _split_value(raw)
            if num is None and txt is None:
                continue
            rows.append((as_of, symbol, name, num, txt, run_id, now))

    if not rows:
        return 0

    with _tx() as conn:
        conn.executemany(
            "INSERT OR IGNORE INTO factor_snapshots"
            " (as_of_date, symbol, factor, value, text_value, run_id, written_utc)"
            " VALUES (?,?,?,?,?,?,?)",
            rows,
        )
    return len(rows)


# --------------------------------------------------------------------------
# TIER 1: filing dates
# --------------------------------------------------------------------------

def record_filing(symbol, period, filing_date, filing_type="RESULTS",
                  headline=None, url=None, source="BSE"):
    """
    Record that `symbol` filed results for `period` on `filing_date`.
    This is the table that makes point-in-time backtesting honest.
    """
    with _tx() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO filings"
            " (symbol, period, filing_date, filing_type, headline, url, source, ingested_utc)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (symbol, period, _as_date(filing_date), filing_type,
             headline, url, source, _utcnow()),
        )


def latest_known_period(symbol, as_of, filing_type="RESULTS"):
    """
    THE KEY FUNCTION for avoiding look-ahead bias.

    Answers: "As of this date, what was the most recent financial period the
    market had actually seen for this stock?"

    Returns a dict with period / filing_date, or None if nothing was filed yet.
    Use this to decide which financials you are ALLOWED to score with.
    """
    conn = _connect()
    row = conn.execute(
        "SELECT period, filing_date, headline, url FROM filings"
        " WHERE symbol = ? AND filing_type = ? AND filing_date <= ?"
        " ORDER BY filing_date DESC LIMIT 1",
        (symbol, filing_type, _as_date(as_of)),
    ).fetchone()
    return dict(row) if row else None


def lagged_period_cutoff(as_of, lag_days=90):
    """
    Fallback for stocks with no filing history yet: assume any period ending
    more than `lag_days` before `as_of` was public, and nothing more recent was.

    Crude and conservative — it will UNDERSTATE your edge rather than inflate it.
    That is the correct direction to be wrong in.
    """
    from datetime import timedelta
    d = datetime.strptime(_as_date(as_of), "%Y-%m-%d").date()
    return (d - timedelta(days=lag_days)).isoformat()


# --------------------------------------------------------------------------
# Reading it back
# --------------------------------------------------------------------------

def get_snapshot(as_of, symbol=None):
    """Everything recorded on a date. Returns {symbol: {factor: value}}."""
    conn = _connect()
    if symbol:
        rows = conn.execute(
            "SELECT symbol, factor, value, text_value FROM factor_snapshots"
            " WHERE as_of_date = ? AND symbol = ?", (_as_date(as_of), symbol)
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT symbol, factor, value, text_value FROM factor_snapshots"
            " WHERE as_of_date = ?", (_as_date(as_of),)
        ).fetchall()

    out = {}
    for r in rows:
        out.setdefault(r["symbol"], {})[r["factor"]] = (
            r["value"] if r["value"] is not None else r["text_value"]
        )
    return out


def factor_history(symbol, factor):
    """Time series of one factor for one stock. [(date, value), ...]"""
    conn = _connect()
    rows = conn.execute(
        "SELECT as_of_date, value, text_value FROM factor_snapshots"
        " WHERE symbol = ? AND factor = ? ORDER BY as_of_date",
        (symbol, factor),
    ).fetchall()
    return [(r["as_of_date"],
             r["value"] if r["value"] is not None else r["text_value"])
            for r in rows]


def score_history(symbol, factors=None, limit=400):
    """
    Every factor this project has recorded for one stock, aligned by date.

    factor_history() answers for a single factor, which is the wrong shape for
    the question a reader actually asks — "the score was 74 in March and is 42
    now, what moved?" That needs the columns side by side on the same dates.

    Returns {"rows": [{"date": ..., "composite": ..., ...}], "factors": [...]}
    with the dates ascending, so a chart can consume it directly.
    """
    wanted = list(factors or ("composite", "technical", "fundamental", "f_score",
                              "price", "setup_key", "sector", "label"))
    marks = ",".join("?" * len(wanted))
    conn = _connect()
    rows = conn.execute(
        f"SELECT as_of_date, factor, value, text_value FROM factor_snapshots"
        f" WHERE symbol = ? AND factor IN ({marks})"
        f" ORDER BY as_of_date",
        [symbol] + wanted,
    ).fetchall()

    by_date = {}
    for r in rows:
        slot = by_date.setdefault(r["as_of_date"], {"date": r["as_of_date"]})
        slot[r["factor"]] = r["value"] if r["value"] is not None else r["text_value"]

    out = [by_date[d] for d in sorted(by_date)][-limit:]
    present = sorted({k for row in out for k in row if k != "date"})
    return {"rows": out, "factors": present, "observations": len(rows)}


def previous_score(symbol, current):
    """Closest comparable scan to 30 days ago, within the last 37 days.

    Use the audit, never the legacy composite. The actual data date can differ
    from the storage date on weekends. Only return the small part the stock
    page needs, not the whole factor ledger.
    """
    if not current or current.get("methodology_version") != "v4" or not current.get("as_of"):
        return None
    end = date.fromisoformat(str(current["as_of"])[:10])
    target = end - timedelta(days=30)
    rows = _connect().execute(
        "SELECT as_of_date, text_value FROM factor_snapshots "
        "WHERE symbol=? AND factor='v4_audit' AND as_of_date BETWEEN ? AND ? "
        "ORDER BY ABS(julianday(as_of_date)-julianday(?)), as_of_date DESC",
        (symbol, (end - timedelta(days=37)).isoformat(), end.isoformat(), target.isoformat()))
    for row in rows:
        try:
            old = json.loads(row["text_value"])
            if (not isinstance(old, dict) or old.get("methodology_version") != "v4"
                    or old.get("business_model") != current.get("business_model")):
                continue
            start = date.fromisoformat(str(old.get("as_of"))[:10])
            if not 1 <= (end - start).days <= 37:
                continue
            result = {"as_of": start.isoformat()}
            for horizon in ("trade", "position", "invest"):
                prior = old.get(horizon)
                if isinstance(prior, dict) and prior.get("final_score") is not None:
                    result[horizon] = {k: prior.get(k) for k in
                                       ("final_score", "confidence", "contribution")}
            if len(result) > 1:
                # Ratios were not recorded by older scans. Never reconstruct
                # those readings using financial statements released later.
                saved = _connect().execute(
                    "SELECT text_value FROM factor_snapshots WHERE symbol=? "
                    "AND as_of_date=? AND factor='overview_ratios'",
                    (symbol, row["as_of_date"])).fetchone()
                if saved:
                    try:
                        ratios = json.loads(saved["text_value"])
                        if isinstance(ratios, dict):
                            result["ratios"] = {k: v for k, v in ratios.items()
                                                if isinstance(v, (float, int)) and math.isfinite(v)}
                    except (ValueError, TypeError):
                        pass
                return result
        except (TypeError, ValueError):
            continue
    return None


def score_change(symbol, factor="composite"):
    """
    First and latest reading of one factor, and the gap between them.

    None when there is nothing to compare — one observation is not a history,
    and reporting a change of zero would be a different claim entirely.
    """
    series = [(d, v) for d, v in factor_history(symbol, factor)
              if isinstance(v, (int, float))]
    if len(series) < 2:
        return None
    (d0, v0), (d1, v1) = series[0], series[-1]
    return {"factor": factor, "from": {"date": d0, "value": v0},
            "to": {"date": d1, "value": v1},
            "change": round(v1 - v0, 2), "observations": len(series)}


def snapshot_dates():
    """Every date on which a snapshot exists. Your backtest calendar."""
    conn = _connect()
    rows = conn.execute(
        "SELECT DISTINCT as_of_date FROM factor_snapshots ORDER BY as_of_date"
    ).fetchall()
    return [r["as_of_date"] for r in rows]


def coverage_report():
    """
    How much data have you actually banked so far?

    Never raises. A health check that throws is useless precisely when it is
    needed — this endpoint's whole job is to explain a store that is not
    working, and the previous version answered a broken store with a 503 and
    an unhelpful sqlite string.
    """
    out = {"diagnostics": diagnostics()}
    try:
        init_db()
        conn = _connect()
        q = lambda s: conn.execute(s).fetchone()[0]
        dates = snapshot_dates()
        out.update({
            "ok": True,
            "snapshot_dates": len(dates),
            "first_date": dates[0] if dates else None,
            "last_date": dates[-1] if dates else None,
            "total_observations": q("SELECT COUNT(*) FROM factor_snapshots"),
            "distinct_symbols": q("SELECT COUNT(DISTINCT symbol) FROM factor_snapshots"),
            "distinct_factors": q("SELECT COUNT(DISTINCT factor) FROM factor_snapshots"),
            "filings_recorded": q("SELECT COUNT(*) FROM filings"),
            "forward_returns": q("SELECT COUNT(*) FROM forward_returns"),
            "labelled_pairs": q(
                "SELECT COUNT(*) FROM factor_snapshots s JOIN forward_returns f"
                "  ON f.as_of_date = s.as_of_date AND f.symbol = s.symbol"),
        })
        out["db_size_mb"] = out["diagnostics"].get("db_size_mb")
    except Exception as e:
        out["ok"] = False
        out["error"] = f"{type(e).__name__}: {str(e)[:160]}"
    return out


# --------------------------------------------------------------------------
# Forward returns (filled by the backtest harness later)
# --------------------------------------------------------------------------

def record_forward_return(as_of, symbol, horizon_days, ret_pct,
                          bench_ret_pct=None):
    excess = None
    if ret_pct is not None and bench_ret_pct is not None:
        excess = ret_pct - bench_ret_pct
    with _tx() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO forward_returns"
            " (as_of_date, symbol, horizon_days, ret_pct, bench_ret_pct,"
            "  excess_pct, computed_utc) VALUES (?,?,?,?,?,?,?)",
            (_as_date(as_of), symbol, horizon_days, ret_pct,
             bench_ret_pct, excess, _utcnow()),
        )


def unlabelled(horizon_days, before_date=None):
    """
    Snapshot (date, symbol) pairs that have no forward return yet at this
    horizon. The work list for the labeller.

    `before_date` excludes dates whose horizon has not elapsed — asking for a
    63-day return on a snapshot taken yesterday produces a number that is not
    wrong so much as meaningless, and once written it would never be revisited.
    """
    conn = _connect()
    sql = ("SELECT DISTINCT s.as_of_date AS d, s.symbol AS sym"
           " FROM factor_snapshots s"
           " LEFT JOIN forward_returns f"
           "   ON f.as_of_date = s.as_of_date AND f.symbol = s.symbol"
           "  AND f.horizon_days = ?"
           " WHERE f.symbol IS NULL")
    args = [horizon_days]
    if before_date:
        sql += " AND s.as_of_date <= ?"
        args.append(_as_date(before_date))
    sql += " ORDER BY s.as_of_date"
    return [(r["d"], r["sym"]) for r in conn.execute(sql, args).fetchall()]


def label_counts():
    """How many forward returns exist per horizon."""
    conn = _connect()
    rows = conn.execute(
        "SELECT horizon_days AS h, COUNT(*) AS n FROM forward_returns"
        " GROUP BY horizon_days ORDER BY horizon_days").fetchall()
    return {int(r["h"]): int(r["n"]) for r in rows}


def factor_names():
    conn = _connect()
    return [r[0] for r in conn.execute(
        "SELECT DISTINCT factor FROM factor_snapshots ORDER BY factor").fetchall()]


def training_set(factor, horizon_days=63):
    """
    Joins a factor to its forward return. This is the raw material for the
    Factor Lab: does this factor actually predict anything?

    Returns [(as_of_date, symbol, factor_value, excess_pct), ...]
    """
    conn = _connect()
    rows = conn.execute(
        "SELECT s.as_of_date, s.symbol, s.value AS x, f.excess_pct AS y"
        " FROM factor_snapshots s"
        " JOIN forward_returns f"
        "   ON f.as_of_date = s.as_of_date AND f.symbol = s.symbol"
        " WHERE s.factor = ? AND f.horizon_days = ?"
        "   AND s.value IS NOT NULL AND f.excess_pct IS NOT NULL"
        " ORDER BY s.as_of_date",
        (factor, horizon_days),
    ).fetchall()
    return [(r["as_of_date"], r["symbol"], r["x"], r["y"]) for r in rows]


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------

def _utcnow():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _as_date(d=None):
    if d is None:
        return date.today().isoformat()
    if isinstance(d, str):
        return d[:10]
    if isinstance(d, datetime):
        return d.date().isoformat()
    if isinstance(d, date):
        return d.isoformat()
    raise ValueError(f"Cannot interpret date: {d!r}")


def _split_value(raw):
    """Returns (numeric_value, text_value). Exactly one will be non-None."""
    if raw is None:
        return None, None
    if isinstance(raw, bool):
        return (1.0 if raw else 0.0), None
    if isinstance(raw, (int, float)):
        try:
            f = float(raw)
        except (TypeError, ValueError):
            return None, str(raw)
        if f != f or f in (float("inf"), float("-inf")):   # NaN / inf
            return None, None
        return f, None
    if isinstance(raw, str):
        return None, raw
    try:
        return None, json.dumps(raw, default=str)
    except Exception:
        return None, str(raw)


# --------------------------------------------------------------------------

if __name__ == "__main__":
    init_db()
    print("Altaha PIT store ready at:", os.path.abspath(DB_PATH))
    for k, v in coverage_report().items():
        print(f"  {k:24} {v}")


def record_quarter_versions(symbol, quarters):
    """Append immutable filing payloads, including revisions, without changing old tables."""
    with _tx() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS quarter_versions (
            symbol TEXT NOT NULL, source_url TEXT NOT NULL, filed_at TEXT NOT NULL,
            consolidated INTEGER NOT NULL, payload TEXT NOT NULL,
            PRIMARY KEY(symbol, source_url, filed_at, consolidated)) WITHOUT ROWID""")
        conn.executemany("INSERT OR IGNORE INTO quarter_versions VALUES (?,?,?,?,?)", [
            (symbol, q["source_url"], q["filed_at"], int(bool(q.get("consolidated"))),
             json.dumps(q, allow_nan=False)) for q in quarters
            if q.get("source_url") and q.get("filed_at")])


def quarter_versions(symbol):
    conn = _connect()
    exists = conn.execute("SELECT 1 FROM sqlite_master WHERE name='quarter_versions'").fetchone()
    if not exists:
        return []
    return [json.loads(r[0]) for r in conn.execute(
        "SELECT payload FROM quarter_versions WHERE symbol=?", (symbol,))]
