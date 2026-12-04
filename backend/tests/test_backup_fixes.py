"""
A backup that would not restore, caught before it is trusted.

Two faults. A snapshot was uploaded without ever being opened, so a damaged
copy looked like a good night. And the copy was made in steps, which SQLite
starts again from the first page whenever another connection commits between
two of them: under a steady writer it does not finish.

Then restore_check.py, which is the other half of the same promise: someone
can take a downloaded day and find out whether it is any good.
"""
import datetime as dt
import gzip
import json
import sqlite3

import pytest

import backup
import restore_check
from test_backup import FakeBucket, disk, scratch  # noqa: F401  (fixtures)

DAY = dt.date(2026, 12, 3)


def _database(path, rows=50, wal=True):
    con = sqlite3.connect(path)
    if wal:
        con.execute("PRAGMA journal_mode=WAL")
    con.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, email TEXT)")
    con.execute("CREATE TABLE empty_one (x TEXT)")
    con.executemany("INSERT INTO users (email) VALUES (?)", [("u%d@x.in" % i,) for i in range(rows)])
    con.commit()
    return con


def _damage(path):
    """Overwrite pages in the middle of a database file, as a torn copy would."""
    size = path.stat().st_size
    with open(path, "r+b") as fh:
        fh.seek(4096)
        fh.write(b"\xde\xad\xbe\xef" * ((size - 4096) // 8))


# ---------------------------------------------------------------------------
# The snapshot is checked before it is uploaded
# ---------------------------------------------------------------------------

def test_a_sound_snapshot_is_uploaded_and_the_manifest_says_it_was_checked(disk, scratch):
    b = FakeBucket()
    out = backup.run(client=b, data_dir=str(disk), today=DAY, scratch=[str(scratch)])
    assert out["ok"]
    by = {f["name"]: f for f in out["files"]}
    assert by["altaha_accounts.db"]["integrity"] == "ok"
    assert "integrity" not in by["tracked.json"]


def test_a_damaged_snapshot_is_not_uploaded_and_says_so_loudly(disk, scratch, monkeypatch, capsys):
    real = backup._snapshot

    def torn(src, dst):
        real(src, dst)
        with open(dst, "r+b") as fh:                 # the copy, never the live file
            fh.seek(100)
            fh.write(b"\x00" * 3000)
    monkeypatch.setattr(backup, "_snapshot", torn)
    b = FakeBucket()
    b.objects["daily/2026-08-01/altaha_accounts.db.gz"] = b"the last good copy"
    out = backup.run(client=b, data_dir=str(disk), today=DAY, scratch=[str(scratch)])
    assert out["ok"] is False
    assert [e["name"] for e in out["errors"]] == ["altaha_accounts.db"]
    assert "integrity_check" in out["errors"][0]["error"]
    assert "daily/2026-12-03/altaha_accounts.db.gz" not in b.objects
    assert "daily/2026-12-03/tracked.json.gz" in b.objects          # the rest still went
    assert b.deleted == []                                          # and nothing old was pruned
    said = capsys.readouterr().out
    assert "[backup] altaha_accounts.db was NOT backed up" in said and "integrity_check" in said
    manifest = json.loads(b.objects["daily/2026-12-03/manifest.json"])
    assert manifest["errors"][0]["name"] == "altaha_accounts.db"
    assert not (scratch / backup._SCRATCH).exists()                 # no bad copy left lying about


def test_the_check_reads_the_verdict(tmp_path):
    good = tmp_path / "good.db"
    _database(good, wal=False).close()
    assert backup._integrity(str(good)) == "ok"
    bad = tmp_path / "bad.db"
    _database(bad, rows=4000, wal=False).close()
    _damage(bad)
    assert backup._integrity(str(bad)) != "ok"
    assert backup._integrity(str(tmp_path / "missing.db")) != "ok"


# ---------------------------------------------------------------------------
# One pass for a WAL database, steps for the rest
# ---------------------------------------------------------------------------

class _Spy:
    """Stands where a connection would, and notes how backup() was asked."""

    def __init__(self, con, calls):
        self._con, self._calls = con, calls

    def backup(self, target, **kw):
        self._calls.append(kw)
        return self._con.backup(target._con if isinstance(target, _Spy) else target, **kw)

    def __getattr__(self, name):
        return getattr(self._con, name)


def _spied(monkeypatch):
    calls, real = [], sqlite3.connect
    shim = type("sqlite3_shim", (), {"connect": staticmethod(lambda *a, **k: _Spy(real(*a, **k), calls)),
                                     "Error": sqlite3.Error})
    monkeypatch.setattr(backup, "sqlite3", shim)
    return calls


def test_a_wal_database_is_copied_in_one_pass(tmp_path, monkeypatch):
    live = _database(tmp_path / "live.db", wal=True)                # left open: a writer exists
    calls = _spied(monkeypatch)
    backup._snapshot(str(tmp_path / "live.db"), str(tmp_path / "snap.db"))
    assert calls == [{"pages": -1}]
    live.close()
    assert sqlite3.connect(tmp_path / "snap.db").execute("SELECT COUNT(*) FROM users").fetchone()[0] == 50


def test_a_rollback_journal_database_keeps_the_steps(tmp_path, monkeypatch):
    _database(tmp_path / "old.db", wal=False).close()
    calls = _spied(monkeypatch)
    backup._snapshot(str(tmp_path / "old.db"), str(tmp_path / "snap.db"))
    assert calls == [{"pages": 2048, "sleep": 0.01}]


def test_a_writer_committing_all_the_while_does_not_stop_the_copy_or_get_refused(tmp_path):
    import threading
    live = _database(tmp_path / "live.db", rows=20000)
    stop, refused, wrote = threading.Event(), [], [0]

    def hammer():
        w = sqlite3.connect(tmp_path / "live.db", timeout=0)
        while not stop.is_set():
            try:
                w.execute("INSERT INTO users (email) VALUES ('w')")
                w.commit()
                wrote[0] += 1
            except sqlite3.Error as e:
                refused.append(repr(e))
        w.close()
    t = threading.Thread(target=hammer)
    t.start()
    try:
        for i in range(5):
            backup._snapshot(str(tmp_path / "live.db"), str(tmp_path / ("snap%d.db" % i)))
    finally:
        stop.set()
        t.join()
        live.close()
    assert refused == []
    assert backup._integrity(str(tmp_path / "snap4.db")) == "ok"
    assert sqlite3.connect(tmp_path / "snap4.db").execute(
        "SELECT COUNT(*) FROM users").fetchone()[0] >= 20000


# ---------------------------------------------------------------------------
# restore_check.py
# ---------------------------------------------------------------------------

@pytest.fixture()
def downloaded(disk, scratch, tmp_path_factory):
    """One night's backup, as it would be after downloading the day's folder."""
    b = FakeBucket()
    assert backup.run(client=b, data_dir=str(disk), today=DAY, scratch=[str(scratch)])["ok"]
    folder = tmp_path_factory.mktemp("daily-2026-12-03")
    for key, body in b.objects.items():
        (folder / key.split("/")[-1]).write_bytes(body)
    return folder


def test_a_good_night_checks_out_with_every_table_counted(downloaded, capsys):
    assert restore_check.main([str(downloaded)]) == 0
    said = capsys.readouterr().out
    assert "OK    altaha_accounts.db.gz  sqlite" in said
    assert "users" in said and "2 rows" in said
    assert "OK    tracked.json.gz  file" in said
    assert "2 files checked, 0 with a problem." in said


def test_a_damaged_database_is_named_and_the_exit_status_says_so(downloaded, tmp_path, capsys):
    raw = tmp_path / "big.db"
    _database(raw, rows=4000, wal=False).close()
    _damage(raw)
    (downloaded / "big.db.gz").write_bytes(gzip.compress(raw.read_bytes()))
    assert restore_check.main([str(downloaded)]) == 1
    said = capsys.readouterr().out
    assert "BAD   big.db.gz" in said and "integrity_check" in said
    assert "OK    altaha_accounts.db.gz" in said                     # the sound one is still reported


def test_a_file_that_is_not_what_the_backup_recorded_is_a_problem(downloaded, capsys):
    (downloaded / "tracked.json.gz").write_bytes(gzip.compress(b'{"ideas": ["changed"]}'))
    assert restore_check.main([str(downloaded)]) == 1
    assert "sha256 differs" in capsys.readouterr().out


def test_a_truncated_download_and_a_missing_file_are_both_caught(downloaded, capsys):
    whole = (downloaded / "altaha_accounts.db.gz").read_bytes()
    (downloaded / "altaha_accounts.db.gz").write_bytes(whole[: len(whole) // 2])
    (downloaded / "tracked.json.gz").unlink()
    assert restore_check.main([str(downloaded)]) == 1
    said = capsys.readouterr().out
    assert "could not be unpacked" in said
    assert "tracked.json  is in the manifest and not in this folder" in said


def test_a_plain_database_and_an_empty_table_are_read_too(tmp_path):
    _database(tmp_path / "plain.db", rows=7, wal=False).close()
    results, missing = restore_check.check_dir(str(tmp_path))
    assert missing == [] and len(results) == 1
    assert results[0]["ok"] and results[0]["kind"] == "sqlite"
    assert results[0]["tables"] == {"empty_one": 0, "users": 7}


def test_the_wrong_arguments_print_the_usage_and_an_empty_folder_is_not_a_pass(tmp_path, capsys):
    assert restore_check.main([]) == 2
    assert restore_check.main([str(tmp_path / "nowhere")]) == 2
    assert "usage" in capsys.readouterr().out
    assert restore_check.main([str(tmp_path)]) == 1


def test_it_only_reads(downloaded):
    _database(downloaded / "plain_wal.db", rows=3, wal=True).close()   # WAL in its header
    before = {p.name: p.read_bytes() for p in downloaded.iterdir()}
    restore_check.main([str(downloaded)])
    assert {p.name: p.read_bytes() for p in downloaded.iterdir()} == before
