"""
Alert delivery: off the scan thread, in order, counted on the Indian day.

Each test pins a bug found in review:
  * a Telegram send can wait up to half a minute a try (three tries), and it
    ran inside the scanner's pass, so one slow message stalled the 20-second
    quote loop for everything behind it;
  * a message over 4,000 characters was cut wherever the count fell, through
    the middle of a tag, and Telegram refused the half-tag;
  * the sent/failed counts reset on the server's UTC date;
  * the day's result could go out twice when the scanner loop and the cron
    tick both asked for it at once.
"""
import datetime as dt
import re
import threading
import types

import pytest

import alerts
import intraday


@pytest.fixture
def tg(monkeypatch):
    """A configured bot whose every post is recorded, never sent."""
    posts = []
    monkeypatch.setattr(alerts, "TG_TOKEN", "1:x")
    monkeypatch.setattr(alerts, "TG_CHAT", "me")
    monkeypatch.setattr(alerts, "TG_PUBLIC", "@chan")
    monkeypatch.setattr(alerts, "TG_PUBLIC_STYLE", "full")
    monkeypatch.setattr(alerts, "WA_TOKEN", "")
    monkeypatch.setattr(alerts, "_LAST", {"ok": None, "at": None, "detail": "", "sent_today": 0,
                                          "failed_today": 0, "day": None, "last_hash": None})
    monkeypatch.setattr(alerts, "_post",
                        lambda chat, text, html_mode=True: posts.append((chat, text)) or (True, "sent"))
    yield posts
    assert alerts.flush(5), "a test left messages in the queue"


def call(symbol="NEAR", **kw):
    a = {"symbol": symbol, "kind": "BO_BASE", "direction": "UP", "headline": "base breakout",
         "why": "broke out", "price": 100.0, "entry": 100.0, "stop": 98.0, "target": 104.0,
         "rr": 2.0, "risk_pct": 2.0, "rvol": 3.0, "score": 70, "time": "10:00"}
    a.update(kw)
    return a


# ---------------------------------------------------------------------------
# 9. Sends leave the scan thread
# ---------------------------------------------------------------------------

def test_a_queued_send_returns_at_once_and_goes_out_in_order(tg, monkeypatch):
    gate, started = threading.Event(), threading.Event()

    def slow(chat, text, html_mode=True):          # Telegram making us wait
        started.set()
        assert gate.wait(5)
        tg.append((chat, text))
        return True, "sent"
    monkeypatch.setattr(alerts, "_post", slow)

    assert alerts.send_plain("<b>one</b>", background=True) is True
    assert started.wait(5)
    assert alerts.send_plain("<b>two</b>", background=True) is True
    assert alerts.send_group("<b>three</b>", background=True) is True
    assert alerts.send_plain("<b>four</b>", background=True) is True
    assert tg == [], "the caller was made to wait for Telegram"
    assert alerts.health()["queued"] == 3
    gate.set()
    assert alerts.flush(5)
    assert tg == [("me", "<b>one</b>"), ("me", "<b>two</b>"),
                  ("@chan", "<b>three</b>"), ("me", "<b>four</b>")]
    # The owner's three are counted, the group's line is not: as before.
    assert alerts.health()["sent_today"] == 3 and alerts.health()["queued"] == 0


def test_a_queued_failure_is_counted_as_a_failure(tg, monkeypatch):
    monkeypatch.setattr(alerts, "_post", lambda chat, text, html_mode=True: (False, "HTTP 502 after 3 attempts"))
    assert alerts.send_plain("<b>x</b>", background=True) is True     # queued, not yet known
    assert alerts.flush(5)
    h = alerts.health()
    assert h["failed_today"] == 1 and h["sent_today"] == 0
    assert h["last_ok"] is False and h["last_detail"] == "HTTP 502 after 3 attempts"


def test_a_full_queue_drops_the_oldest_and_says_so(tg, monkeypatch, capsys):
    gate, started = threading.Event(), threading.Event()

    def slow(chat, text, html_mode=True):
        started.set()
        assert gate.wait(5)
        tg.append(text)
        return True, "sent"
    monkeypatch.setattr(alerts, "_post", slow)
    monkeypatch.setattr(alerts, "OUTBOX_MAX", 3)

    alerts.send_plain("<b>m0</b>", background=True)
    assert started.wait(5)                         # m0 is with Telegram, the rest wait
    for k in range(1, 6):
        alerts.send_plain(f"<b>m{k}</b>", background=True)
    gate.set()
    assert alerts.flush(5)
    assert tg == ["<b>m0</b>", "<b>m3</b>", "<b>m4</b>", "<b>m5</b>"]
    assert capsys.readouterr().out.count("[alerts] send queue full") == 2


def test_a_batch_in_the_background_keeps_its_order_and_its_duplicate_guard(tg):
    rows = [call("AAA"), call("BBB")]
    assert alerts.send_batch(rows, clock="10:00", background=True) is True
    assert alerts.send_batch(rows, clock="10:00", background=True) is True   # identical: suppressed
    assert alerts.flush(5)
    # One digest to the owner and one copy to the group; the repeat sent nothing.
    assert [chat for chat, _t in tg] == ["me", "@chan"]
    assert tg[0][1] == alerts.format_digest(rows, clock="10:00")
    assert alerts.health()["sent_today"] == 2       # the send, and the suppressed repeat: as before


def test_without_the_flag_a_send_is_still_made_before_it_returns(tg):
    assert alerts.send_plain("<b>now</b>") is True
    assert tg == [("me", "<b>now</b>")]
    assert alerts.send_batch([call("CCC")], clock="10:01") is True
    assert len(tg) == 3                             # the digest, then the group's copy
    assert alerts.health()["sent_today"] == 2


def test_an_unconfigured_bot_answers_false_at_once_even_in_the_background(tg, monkeypatch):
    monkeypatch.setattr(alerts, "TG_TOKEN", "")
    monkeypatch.setattr(alerts, "_post", lambda chat, text, html_mode=True: (False, "TELEGRAM_BOT_TOKEN not set on the server"))
    assert alerts.send_plain("<b>x</b>", background=True) is False
    assert alerts.health()["failed_today"] == 1


def test_the_scanner_asks_for_the_background_when_the_sender_offers_it(monkeypatch):
    seen = []
    monkeypatch.setattr(intraday, "notify", types.SimpleNamespace(
        format_update=lambda a, ev: f"{a['symbol']} {ev}",
        format_confirm=lambda a: f"confirm {a['symbol']}",
        public_full=lambda: True,
        send_plain=lambda text, background=False: seen.append(("plain", text, background)) or True,
        send_group=lambda text, background=False: seen.append(("group", text, background)) or True,
        send_batch=lambda rows, index_pct=None, total_today=None, clock=None, public_rows=None,
        background=False: seen.append(("batch", len(rows), background)) or True))
    monkeypatch.setattr(intraday, "_alerts_today", lambda: [])
    assert intraday._send_update({"symbol": "NEAR", "tg_public": True}, "t1") is True
    intraday._deliver([call("AAA")], [dict(call("BBB"), tg_confirm_public=True)], [])
    assert seen == [("plain", "NEAR t1", True), ("group", "NEAR t1", True),
                    ("batch", 1, True), ("plain", "confirm BBB", True),
                    ("group", "confirm BBB", True)]


def test_the_real_sender_is_not_waited_for_by_a_pass(tg, monkeypatch):
    """The scanner's own send, through the real alerts module: the call
    comes back while Telegram is still holding the message."""
    gate, started = threading.Event(), threading.Event()

    def slow(chat, text, html_mode=True):
        started.set()
        assert gate.wait(5)
        tg.append((chat, text))
        return True, "sent"
    monkeypatch.setattr(alerts, "_post", slow)
    monkeypatch.setattr(intraday, "notify", alerts)
    a = call("NEAR", t1=102.0, t1_at="10:20", tg_public=False)
    assert intraday._send_update(a, "t1") is True
    assert started.wait(5) and tg == []             # back already; Telegram has not answered
    gate.set()
    assert alerts.flush(5) and len(tg) == 1 and tg[0][0] == "me"


# ---------------------------------------------------------------------------
# 9. (the same finding) A long message is cut where Telegram can still read it
# ---------------------------------------------------------------------------

def _balanced(text):
    stack = []
    for close, name in re.findall(r"<(/?)([a-z]+)[^<>]*>", text):
        if close:
            assert stack and stack.pop() == name, "a closing tag with nothing open"
        else:
            stack.append(name)
    return not stack


def test_a_short_message_is_not_touched():
    text = "<b>ALTAHA</b> &amp; <code>1,044</code>"
    assert alerts._clip(text) is text


@pytest.mark.parametrize("text", [
    "a" * 3998 + "<b>bold</b>",                     # the cut falls inside the opening tag
    "<b>" + "a" * 5000 + "</b>",                    # the cut falls inside an open element
    "<pre><code>" + "1,044\n" * 900 + "</code></pre>",
    "a" * 3997 + "&amp;" + "b" * 20,                # the cut falls inside an entity
    '<a href="https://example.com/' + "x" * 40 + '">' + "t" * 4000 + "</a>",
    "x" * 3990 + '<a href="https://example.com/filing.pdf">The filing</a>',
], ids=["half-tag", "open-bold", "open-pre-code", "half-entity", "open-link", "half-link"])
def test_a_long_message_is_cut_at_a_safe_place(text):
    out = alerts._clip(text)
    assert len(out) <= 4000
    assert _balanced(out), "a tag was left open"
    assert not re.search(r"<[^>]*$", out), "cut through the middle of a tag"
    assert not re.search(r"&[#a-zA-Z0-9]*$", out), "cut through the middle of an entity"
    assert out[:3900] == text[:3900], "more was cut than needed"


def test_what_is_posted_is_the_safe_cut(monkeypatch):
    sent = []
    monkeypatch.setattr(alerts, "TG_TOKEN", "1:x")
    monkeypatch.setattr(alerts.requests, "post", lambda url, json=None, timeout=None:
                        sent.append(json) or types.SimpleNamespace(status_code=200))
    text = "<b>" + "a" * 5000 + "</b>"
    assert alerts._post("me", text) == (True, "sent")
    assert sent[0]["text"] == alerts._clip(text) and sent[0]["text"].endswith("</b>")


# ---------------------------------------------------------------------------
# 10. The day's counts turn over on the Indian day
# ---------------------------------------------------------------------------

def test_the_daily_counts_reset_on_the_indian_date(monkeypatch):
    monkeypatch.setattr(alerts, "_LAST", {"ok": None, "at": None, "detail": "", "sent_today": 0,
                                          "failed_today": 0, "day": None, "last_hash": None})
    when = {"utc": dt.datetime(2026, 12, 3, 18, 0, tzinfo=dt.timezone.utc)}    # 23:30 IST, the 3rd
    monkeypatch.setattr(alerts, "_ist_now", lambda: when["utc"].astimezone(alerts.IST))
    alerts._mark(True, "sent")
    assert alerts._LAST["day"] == "2026-12-03" and alerts._LAST["sent_today"] == 1
    # 00:30 IST on the 4th: still the 3rd in UTC. A new Indian day, so a new count.
    when["utc"] = dt.datetime(2026, 12, 3, 19, 0, tzinfo=dt.timezone.utc)
    alerts._mark(True, "sent")
    assert alerts._LAST["day"] == "2026-12-04" and alerts._LAST["sent_today"] == 1
    # 09:30 IST on the 4th (04:00 UTC, a new UTC date): the same Indian day,
    # so the morning's count carries on instead of starting again at 05:30.
    when["utc"] = dt.datetime(2026, 12, 4, 4, 0, tzinfo=dt.timezone.utc)
    alerts._mark(False, "HTTP 500")
    assert alerts._LAST["sent_today"] == 1 and alerts._LAST["failed_today"] == 1


# ---------------------------------------------------------------------------
# 13. The day's result goes out once
# ---------------------------------------------------------------------------

def test_the_days_result_is_sent_once_when_two_callers_arrive_together(monkeypatch, tmp_path):
    sent = []
    both_in = threading.Barrier(2, timeout=0.5)
    real_marks = intraday._marks

    def marks():
        got = real_marks()
        try:
            both_in.wait()                          # both callers have read "not sent yet"
        except threading.BrokenBarrierError:
            pass
        return got

    monkeypatch.setattr(intraday, "MARKS_FILE", str(tmp_path / "marks.json"))
    monkeypatch.setattr(intraday, "_marks", marks)
    monkeypatch.setattr(intraday, "HEARTBEAT", True)
    monkeypatch.setattr(intraday, "mark_outcomes", lambda: 0)
    monkeypatch.setattr(intraday, "_alerts_today", lambda: [call()])
    monkeypatch.setattr(intraday, "now_ist",
                        lambda: dt.datetime(2026, 12, 4, 16, 5, tzinfo=intraday.IST))
    monkeypatch.setattr(intraday, "notify", types.SimpleNamespace(
        format_day_result=lambda day, rows: f"result {day}",
        send_plain=lambda text: sent.append(text) or True))
    threads = [threading.Thread(target=intraday.day_result) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(10)
    assert sent == ["result 2026-12-04"], "the day's result went out twice"
    intraday.day_result()
    assert len(sent) == 1
