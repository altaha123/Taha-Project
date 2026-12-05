"""
The live price relay does not reconnect in a tight loop.

The bug: a socket that connected and was closed again at once (a clean close
from Dhan: a second connection on the account, a token it no longer accepts)
counted as a success, so the supervisor reset its backoff and reconnected
with no pause at all, as fast as the handshakes would go.
"""
import asyncio
import time
import types

import livefeed


def _feed():
    feed = livefeed._Feed()
    feed.watch["ACME"] = time.time()          # somebody is watching
    return feed


def _run(feed, monkeypatch, session, stop_after_naps):
    """Run the supervisor with `session` as the socket. Returns (calls, naps)."""
    calls, naps = [], []
    real_sleep = asyncio.sleep

    async def ws():
        calls.append(1)
        if len(calls) > 50:                   # a tight loop: stop it, the test has its answer
            raise asyncio.CancelledError
        await real_sleep(0)
        session(len(calls))
        return True

    async def nap(seconds):
        naps.append(seconds)
        if len(naps) >= stop_after_naps:
            raise asyncio.CancelledError
        await real_sleep(0)

    feed._run_websocket = ws
    monkeypatch.setattr(livefeed.asyncio, "sleep", nap)
    try:
        asyncio.run(feed._pump())
    except asyncio.CancelledError:
        pass
    return calls, naps


def test_a_socket_that_drops_at_once_is_reconnected_with_a_growing_pause(monkeypatch):
    calls, naps = _run(_feed(), monkeypatch, lambda n: None, stop_after_naps=7)
    assert naps == [1.0, 2.0, 4.0, 8.0, 16.0, 30.0, 30.0], "no pause between reconnects"
    assert len(calls) == 7, "one connection per pause, not a tight loop"


def test_a_session_that_lasted_resets_the_pause(monkeypatch):
    clock = {"t": 1000.0}
    monkeypatch.setattr(livefeed, "time", types.SimpleNamespace(
        time=time.time, monotonic=lambda: clock["t"]))

    def session(n):
        if n == 3:
            clock["t"] += 600.0               # the third connection streamed for ten minutes

    calls, naps = _run(_feed(), monkeypatch, session, stop_after_naps=3)
    # Two quick drops: 1 s, 2 s. A real session: straight back in, no pause.
    # The next quick drop starts again from 1 s.
    assert naps == [1.0, 2.0, 1.0]
    assert len(calls) == 4
