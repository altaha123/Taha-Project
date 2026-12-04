"""
The delivery store is never left half-written.

The bug: the panels were pickled straight onto the real cache file. A write
truncates the file the moment it opens, so a restart or an out-of-memory kill
part-way through left a file that would not load. The load swallowed the
error without a word, and the whole store (400 sessions, many minutes of
archive requests) was quietly rebuilt from nothing.
"""
import os

import pandas as pd
import pytest

import special
from test_special_cache import _Archive, _install


@pytest.fixture
def cache(monkeypatch, tmp_path):
    monkeypatch.setattr(special, "CACHE", str(tmp_path / "panels.pkl"))
    monkeypatch.setattr(special, "BLANKS", str(tmp_path / "blanks.json"))
    monkeypatch.setattr(special, "_state",
                        {"panel": None, "built_at": None, "days": 0, "error": None})
    monkeypatch.setattr(special, "MIN_TURNOVER_CR", 0.0)
    yield tmp_path


def _dies_midway(*args, **_kw):
    """A write that gets a few bytes out and is then killed."""
    target = args[1]
    if hasattr(target, "write"):
        target.write(b"half" if "b" in getattr(target, "mode", "wb") else "half")
        target.flush()
    else:
        with open(target, "wb") as fh:
            fh.write(b"half")
    raise OSError("killed part-way through the write")


def test_a_cache_write_that_dies_midway_leaves_the_old_cache(cache, monkeypatch):
    _install(monkeypatch, _Archive())
    special.refresh(days_back=6, max_days=1)          # a good store on disk
    with open(special.CACHE, "rb") as fh:
        good = fh.read()
    assert len(good) > 1000

    monkeypatch.setattr(special.pd, "to_pickle", _dies_midway)
    out = special.refresh(days_back=6)                # fetches the rest, the write dies
    assert out["fetched"] >= 1
    with open(special.CACHE, "rb") as fh:
        assert fh.read() == good, "the real cache file was written in place and is now half a file"
    assert sorted(os.listdir(cache)) == ["blanks.json", "panels.pkl"], "a temporary file was left behind"


def test_the_holiday_list_is_not_left_half_written(cache, monkeypatch):
    special._save_blanks({"2026-01-26"})
    assert special._load_blanks() == {"2026-01-26"}
    with monkeypatch.context() as m:
        m.setattr(special.json, "dump", _dies_midway)
        special._save_blanks({"2026-01-26", "2026-08-15"})   # never raises
    assert special._load_blanks() == {"2026-01-26"}
    assert os.listdir(cache) == ["blanks.json"]


def test_a_cache_that_will_not_load_is_reported_once(cache, capsys):
    with open(special.CACHE, "wb") as fh:
        fh.write(b"not a pickle at all")
    assert special._load_cache() is None
    said = capsys.readouterr().out
    assert said.count("[special] delivery cache could not be read") == 1
    # status() and every page that reads the store ask again on each request:
    # the same broken file is not reported again and again.
    assert special._load_cache() is None
    assert "[special]" not in capsys.readouterr().out


def test_a_cache_written_through_the_new_path_reads_back(cache, monkeypatch):
    _install(monkeypatch, _Archive())
    out = special.refresh(days_back=6)
    special._state["panel"] = None                    # as after a restart
    P = special._load_cache()
    assert isinstance(P, dict) and len(P["close"]) == out["fetched"]
    assert isinstance(P["close"], pd.DataFrame)
