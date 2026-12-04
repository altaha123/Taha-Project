"""
The feeds behind the scanner: caches, token refresh, exchange calls.

Each test pins a bug found in review:
  * two threads trimming the price cache at once could raise KeyError out of
    a price lookup;
  * two threads meeting an expired Dhan token both logged in, Dhan allows
    one login in two minutes, and the loser's caller got no bars;
  * one call to the exchange could hold a request thread for minutes;
  * the scan's time stamp carried no zone.
"""
import datetime as dt
import importlib.util
import os
import sys
import threading
import time
import types

import pytest

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


# ---------------------------------------------------------------------------
# 7. Trimming the price cache while another thread trims it
# ---------------------------------------------------------------------------

class _Entry(tuple):
    """A cache entry that, when its age is read, lets "another thread" in to
    evict a different key: exactly the interleaving that used to raise."""
    cache = None
    victim = None

    def __getitem__(self, i):
        if i == 0 and self.cache is not None:
            self.cache.pop(self.victim, None)
        return tuple.__getitem__(self, i)


def test_the_price_cache_can_be_trimmed_while_another_thread_trims_it(monkeypatch):
    import data_source
    cache = {}
    monkeypatch.setattr(data_source, "_CACHE", cache)
    monkeypatch.setattr(data_source, "MAX_CACHE", 12)
    first = _Entry((1.0, "v", 60))
    first.cache, first.victim = cache, "k11"
    cache["k0"] = first
    for i in range(1, 12):
        cache[f"k{i}"] = (float(i + 1), "v", 60)
    data_source._cput("new", "fresh")                   # used to raise KeyError('k11')
    assert cache["new"][1] == "fresh"
    assert len(cache) <= 12
    assert "k0" not in cache and "k10" in cache, "the oldest go, the newest stay"


def test_many_threads_filling_the_price_cache_never_raise(monkeypatch):
    import data_source
    monkeypatch.setattr(data_source, "_CACHE", {})
    monkeypatch.setattr(data_source, "MAX_CACHE", 9)
    errors = []

    def fill(n):
        try:
            for i in range(400):
                data_source._cput(f"t{n}-{i}", i)
        except Exception as e:                          # pragma: no cover - the bug
            errors.append(repr(e))
    threads = [threading.Thread(target=fill, args=(n,)) for n in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(20)
    assert errors == []
    assert len(data_source._CACHE) <= 9 + 6
