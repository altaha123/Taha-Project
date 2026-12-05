"""
The folder of filing texts has a size.

Every text was kept for ever, on a 1 GB disk that also holds every database.
Past a cap the oldest go; one that is wanted again is fetched again.
"""
import os

import pytest

import filings_text as ft

NOW = 2_000_000_000.0
DAY = 86400.0


@pytest.fixture()
def cache(tmp_path, monkeypatch):
    monkeypatch.setattr(ft, "CACHE_DIR", str(tmp_path))
    monkeypatch.setattr(ft, "_sweep", {"left": 0})
    return tmp_path


def _text(cache, name, size, age_days, cut=False):
    p = cache / (name + ".txt")
    p.write_bytes(b"x" * size)
    os.utime(p, (NOW - age_days * DAY, NOW - age_days * DAY))
    if cut:
        c = cache / (name + ".cut")
        c.write_bytes(b"")
        os.utime(c, (NOW - age_days * DAY, NOW - age_days * DAY))
    return p


def _names(cache):
    return sorted(p.name for p in cache.iterdir())


def test_under_the_cap_nothing_is_touched(cache):
    _text(cache, "a", 400, 300)
    _text(cache, "b", 400, 1)
    assert ft.evict(max_bytes=1000, now=NOW) == 0
    assert _names(cache) == ["a.txt", "b.txt"]


def test_over_the_cap_the_oldest_go_first_and_only_as_many_as_needed(cache):
    for i, age in enumerate([50, 40, 30, 20, 10]):
        _text(cache, "t%d" % i, 300, age)                 # 1500 bytes held
    assert ft.evict(max_bytes=1000, now=NOW) == 2         # down to 900: nine tenths of the cap
    assert _names(cache) == ["t2.txt", "t3.txt", "t4.txt"]
    assert ft.evict(max_bytes=1000, now=NOW) == 0         # and it stays there


def test_the_mark_that_a_text_was_cut_goes_with_its_text(cache):
    _text(cache, "old", 800, 60, cut=True)
    _text(cache, "new", 800, 2, cut=True)
    assert ft.evict(max_bytes=1000, now=NOW) == 1
    assert _names(cache) == ["new.cut", "new.txt"]


def test_a_text_just_written_is_never_removed(cache):
    _text(cache, "a", 900, 0.01)                          # a quarter of an hour old
    _text(cache, "b", 900, 0.02)
    assert ft.evict(max_bytes=1000, now=NOW) == 0
    assert _names(cache) == ["a.txt", "b.txt"]


def test_the_note_that_a_filing_has_no_text_is_kept(cache):
    """An empty file means "a scan, do not download it again". It weighs
    nothing, and removing it buys only the megabyte download it prevents."""
    _text(cache, "scan", 0, 400)
    _text(cache, "old", 800, 60)
    _text(cache, "new", 800, 2)
    ft.evict(max_bytes=1000, now=NOW)
    assert _names(cache) == ["new.txt", "scan.txt"]


def test_only_this_modules_own_files_are_ever_removed(cache):
    (cache / "notes.json").write_bytes(b"y" * 5000)
    (cache / "inner").mkdir()
    (cache / "inner" / "deep.txt").write_bytes(b"y" * 5000)
    _text(cache, "old", 800, 60)
    _text(cache, "new", 800, 2)
    ft.evict(max_bytes=1000, now=NOW)
    assert _names(cache) == ["inner", "new.txt", "notes.json"]
    assert (cache / "inner" / "deep.txt").exists()


def test_a_cap_of_zero_means_no_limit_and_a_missing_folder_is_not_an_error(cache, monkeypatch):
    _text(cache, "old", 5000, 60)
    assert ft.evict(max_bytes=0, now=NOW) == 0
    assert _names(cache) == ["old.txt"]
    monkeypatch.setattr(ft, "CACHE_DIR", str(cache / "gone"))
    assert ft.evict(max_bytes=10, now=NOW) == 0
    monkeypatch.setattr(ft, "CACHE_DIR", None)
    assert ft.evict(max_bytes=10, now=NOW) == 0


def test_storing_a_text_looks_at_the_folder_once_and_then_not_for_a_while(cache, monkeypatch):
    looks = []
    monkeypatch.setattr(ft, "evict", lambda *a, **k: looks.append(1) or 0)
    for i in range(ft.SWEEP_EVERY + 1):
        ft._store("https://example.test/%d.pdf" % i, "text")
    assert len(looks) == 2                                # the first store, and the 201st
    assert ft.cached("https://example.test/0.pdf") == "text"


def test_reading_never_looks_at_the_folder(cache, monkeypatch):
    ft._store("https://example.test/a.pdf", "text")
    monkeypatch.setattr(ft, "evict", lambda *a, **k: pytest.fail("a read swept the folder"))
    for _ in range(500):
        assert ft.cached("https://example.test/a.pdf") == "text"
        assert ft.truncated("https://example.test/a.pdf") is False


def test_a_sweep_that_fails_does_not_lose_the_text_being_stored(cache, monkeypatch):
    def broken(*a, **k):
        raise OSError("the disk said no")
    monkeypatch.setattr(ft, "evict", broken)
    ft._store("https://example.test/a.pdf", "text")
    assert ft.cached("https://example.test/a.pdf") == "text"


def test_the_whole_path_an_old_text_goes_when_a_new_one_is_stored(cache, monkeypatch):
    import time
    monkeypatch.setattr(ft, "CACHE_MAX_BYTES", 1000)
    old = _text(cache, "old", 900, 60)
    os.utime(old, (time.time() - 60 * DAY,) * 2)
    ft._store("https://example.test/new.pdf", "n" * 500)
    assert not old.exists()
    assert ft.cached("https://example.test/new.pdf") == "n" * 500


def test_the_cap_is_read_from_the_environment(monkeypatch):
    import importlib
    monkeypatch.setenv("FILING_TEXT_MAX_MB", "40")
    try:
        assert importlib.reload(ft).CACHE_MAX_BYTES == 40 * 1024 * 1024
    finally:
        monkeypatch.delenv("FILING_TEXT_MAX_MB")
        assert importlib.reload(ft).CACHE_MAX_BYTES == 150 * 1024 * 1024
