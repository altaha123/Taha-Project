"""
restore_check.py — will last night's backup actually restore?

WHY
backup.py uploads a copy of every database each night. A copy nobody has ever
opened is a hope, not a backup. This opens them: download one day's folder
from the bucket (daily/YYYY-MM-DD/), point this at it, and for every file it
says whether SQLite calls the database sound and how many rows each table
holds, so an empty or half-written table is seen now and not on the day the
copy is needed.

    python restore_check.py /path/to/daily/2026-12-03

WHAT IT CHECKS
  · each .gz is unpacked to a temporary file (never into memory whole)
  · against manifest.json, when it is there: the size and the sha256 the
    backup recorded for the file before it was compressed
  · a SQLite database: PRAGMA integrity_check, then COUNT(*) of every table
  · anything else: that it unpacked, and its size

It only reads. Standard library only, so it runs anywhere Python does. The
exit status is 0 when every file is sound and 1 when any is not.
"""

import gzip
import hashlib
import json
import os
import sqlite3
import sys
import tempfile

_CHUNK = 1024 * 1024
_SQLITE = b"SQLite format 3\x00"


def _unpack(path, scratch):
    """The file as it was before gzip, on disk, with its size and sha256.
    A file that is not gzipped is read where it is."""
    sha, size = hashlib.sha256(), 0
    gz = path.endswith(".gz")
    out = os.path.join(scratch, os.path.basename(path)[:-3]) if gz else path
    src = gzip.open(path, "rb") if gz else open(path, "rb")
    dst = open(out, "wb") if gz else None
    try:
        while True:
            b = src.read(_CHUNK)
            if not b:
                break
            sha.update(b)
            size += len(b)
            if dst:
                dst.write(b)
    finally:
        src.close()
        if dst:
            dst.close()
    return out, size, sha.hexdigest()


def _tables(path):
    """("ok" or what is wrong, {table: rows}) for one SQLite file."""
    # immutable: a snapshot of a WAL database says WAL in its header, and any
    # other way of opening it writes -shm and -wal files beside it.
    con = sqlite3.connect("file:%s?mode=ro&immutable=1" % path, uri=True)
    try:
        found = "; ".join(str(r[0]) for r in con.execute("PRAGMA integrity_check(10)").fetchall())
        verdict = "ok" if found.strip().lower() == "ok" else (found or "no answer")
        counts = {}
        names = [r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' "
            "ORDER BY name").fetchall()]
        for name in names:
            try:
                counts[name] = con.execute(
                    'SELECT COUNT(*) FROM "%s"' % name.replace('"', '""')).fetchone()[0]
            except sqlite3.Error as e:
                counts[name] = "unreadable (%s)" % e
                verdict = verdict if verdict != "ok" else "table %s cannot be read" % name
        return verdict, counts
    finally:
        con.close()


def check_file(path, expect=None):
    """One downloaded file: {"name", "kind", "ok", "problems", "bytes", "tables"}.
    `expect` is the file's entry in the backup's manifest, when there is one."""
    name = os.path.basename(path)
    out = {"name": name, "kind": "file", "ok": True, "problems": [], "bytes": 0, "tables": {}}
    with tempfile.TemporaryDirectory(prefix="restore-check-") as scratch:
        try:
            plain, size, digest = _unpack(path, scratch)
        except (OSError, EOFError, gzip.BadGzipFile) as e:
            out.update(ok=False, problems=["could not be unpacked: %s" % e])
            return out
        out["bytes"] = size
        if expect:
            if expect.get("bytes") not in (None, size):
                out["problems"].append("is %d bytes, the backup recorded %d" % (size, expect["bytes"]))
            if expect.get("sha256") and expect["sha256"] != digest:
                out["problems"].append("sha256 differs from the one the backup recorded")
        with open(plain, "rb") as fh:
            is_db = fh.read(16) == _SQLITE
        if is_db:
            out["kind"] = "sqlite"
            try:
                verdict, out["tables"] = _tables(plain)
            except sqlite3.Error as e:
                verdict = "could not be opened: %s" % e
            if verdict != "ok":
                out["problems"].append("integrity_check: %s" % verdict)
        elif expect and expect.get("kind") == "sqlite":
            out["problems"].append("the backup recorded a database, and this is not one")
    out["ok"] = not out["problems"]
    return out


def check_dir(folder):
    """Every file of one downloaded backup day, and what the manifest lists
    that is not there. Returns (results, missing names)."""
    manifest = {}
    try:
        with open(os.path.join(folder, "manifest.json"), encoding="utf-8") as fh:
            manifest = {f["name"]: f for f in json.load(fh).get("files") or []}
    except (OSError, ValueError, TypeError, KeyError):
        manifest = {}
    results, seen = [], set()
    for entry in sorted(os.listdir(folder)):
        path = os.path.join(folder, entry)
        if not os.path.isfile(path) or entry == "manifest.json":
            continue
        base = entry[:-3] if entry.endswith(".gz") else entry
        seen.add(base)
        results.append(check_file(path, manifest.get(base)))
    return results, sorted(set(manifest) - seen)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1 or not os.path.isdir(argv[0]):
        print("usage: python restore_check.py <folder of one downloaded backup day>")
        return 2
    results, missing = check_dir(argv[0])
    for r in results:
        print("%s  %s  %s  %d bytes" % ("OK  " if r["ok"] else "BAD ", r["name"], r["kind"], r["bytes"]))
        for p in r["problems"]:
            print("      PROBLEM: %s" % p)
        for table, rows in r["tables"].items():
            print("      %-40s %s rows" % (table, rows))
    for name in missing:
        print("BAD   %s  is in the manifest and not in this folder" % name)
    bad = sum(1 for r in results if not r["ok"]) + len(missing)
    if not results:
        print("BAD   no files in %s" % argv[0])
        bad += 1
    print("%d file%s checked, %d with a problem." % (len(results), "" if len(results) == 1 else "s", bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
