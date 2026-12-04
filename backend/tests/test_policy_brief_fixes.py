"""
The daily brief's email: what it carries, and that it carries each circular once.

The email used to be the circulars first read "today". The workflow mails on
weekday evenings only, so a circular first read on Saturday morning was in no
email at all, and neither was a day whose run slipped past midnight. Now a
circular is mailed when it has not been mailed, and the store says which were.

The other half of that is the dangerous half: nothing may go out twice, and
the day this ships must not mail a backlog. Most of these tests are about that.
"""
import datetime as dt
import json
import sys
import types

import pytest

import policy_brief as pb

FRI, SAT, SUN, MON, TUE = (dt.date(2026, 11, 13) + dt.timedelta(days=i) for i in range(5))


def _item(n, day, source="RBI press release"):
    title = "RBI reduces repo rate, circular %s" % n
    it = {"source": source, "number": "", "title": title, "summary": "a rate cut",
          "date": day.isoformat(), "link": "https://rbi.example/%s" % n, "pdf": None}
    it["id"] = pb._item_id(source, title, it["link"])
    return it


def _run(tmp_path, monkeypatch, today, items, reader=None):
    monkeypatch.setattr(pb, "STORE", str(tmp_path / "brief.json"))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    return pb.refresh(today=today, fetch=lambda: (list(items), {"RBI press release": len(items)}),
                      reader=reader)


def _send(today):
    """What main.py does for one recipient: build the brief, render both bodies."""
    b = pb.brief(days=1, today=today)
    if not b["matter"]:
        return b, None
    return b, pb.email_text(b, site="https://x") + pb.email_html(b, site="https://x")


def test_a_circular_first_read_on_saturday_is_mailed_on_monday(tmp_path, monkeypatch):
    _run(tmp_path, monkeypatch, SAT, [_item("A", FRI)])
    assert pb.brief(days=1, today=SAT)["matter"] == 1          # Saturday: nobody is mailed
    _run(tmp_path, monkeypatch, MON, [_item("A", FRI)])
    b, mail = _send(MON)
    assert b["count"] == 0 and b["matter"] == 1 and len(b["carried"]) == 1
    assert "circular A" in mail and "1 circular that matters" in mail
    assert "not been mailed" in mail


def test_what_was_mailed_is_not_mailed_again(tmp_path, monkeypatch):
    _run(tmp_path, monkeypatch, SAT, [_item("A", FRI)])
    _send(MON)
    b, mail = _send(TUE)
    assert b["matter"] == 0 and b["carried"] == [] and mail is None
    _run(tmp_path, monkeypatch, TUE, [_item("A", FRI), _item("B", TUE)])
    b, mail = _send(TUE)
    assert "circular B" in mail and "circular A" not in mail


def test_every_recipient_of_one_day_gets_the_same_email(tmp_path, monkeypatch):
    # The first render writes the circulars down as mailed. A later recipient,
    # a retry after a failed send and a second run that day must still see them.
    _run(tmp_path, monkeypatch, SAT, [_item("A", FRI)])
    _run(tmp_path, monkeypatch, MON, [_item("A", FRI), _item("B", MON)])
    b, first = _send(MON)
    assert pb.email_text(b, site="https://x") + pb.email_html(b, site="https://x") == first
    _b2, again = _send(MON)
    assert again == first and "circular A" in first and "circular B" in first


def test_todays_circulars_are_mailed_today_and_not_tomorrow(tmp_path, monkeypatch):
    _run(tmp_path, monkeypatch, MON, [_item("A", MON)])
    _b, mail = _send(MON)
    assert "circular A" in mail and "not been mailed" not in mail
    assert _send(TUE)[1] is None


def test_a_run_that_slipped_past_midnight_still_mails_the_day(tmp_path, monkeypatch):
    _run(tmp_path, monkeypatch, MON, [_item("A", MON)])
    b, mail = _send(TUE)                                       # Monday's email, sent on Tuesday
    assert b["date"] == TUE.isoformat() and "circular A" in mail
    assert _send(TUE + dt.timedelta(days=1))[1] is None


def test_looking_at_the_brief_marks_nothing_as_mailed(tmp_path, monkeypatch):
    _run(tmp_path, monkeypatch, SAT, [_item("A", FRI)])
    for _ in range(3):
        pb.brief(days=1, today=MON)
        pb.brief(days=7, today=MON)
        pb.email_lines(pb.brief(days=1, today=MON))
        pb.email_subject(pb.brief(days=1, today=MON))
    assert "circular A" in _send(MON)[1]


def test_circulars_stored_before_this_shipped_are_never_carried(tmp_path, monkeypatch):
    # The store as the old code left it: no word on what was mailed. All of it
    # was either mailed on its day or is too old; none of it may go out now.
    monkeypatch.setattr(pb, "STORE", str(tmp_path / "brief.json"))
    old = {}
    for n, day in (("A", FRI), ("B", SAT), ("C", SUN), ("D", MON - dt.timedelta(days=9))):
        it = dict(_item(n, day), first_seen=day.isoformat(), **pb.read_by_rules(_item(n, day)))
        old[it["id"]] = it
    (tmp_path / "brief.json").write_text(json.dumps({"items": old, "runs": []}), encoding="utf-8")
    b = pb.brief(days=1, today=MON)
    assert b["matter"] == 0 and b["carried"] == []
    _run(tmp_path, monkeypatch, MON, [_item("E", MON)])
    b, mail = _send(MON)
    assert b["matter"] == 1 and "circular E" in mail
    assert not any("circular %s" % n in mail for n in "ABCD")


def test_an_unmailed_circular_older_than_four_days_is_let_go(tmp_path, monkeypatch):
    _run(tmp_path, monkeypatch, FRI, [_item("A", FRI)])
    late = FRI + dt.timedelta(days=pb.NEW_WITHIN_DAYS + 1)
    assert pb.brief(days=1, today=late)["carried"] == []
    assert len(pb.brief(days=1, today=FRI + dt.timedelta(days=pb.NEW_WITHIN_DAYS))["carried"]) == 1


def test_the_page_for_today_still_shows_only_today(tmp_path, monkeypatch):
    _run(tmp_path, monkeypatch, SAT, [_item("A", FRI)])
    _run(tmp_path, monkeypatch, MON, [_item("A", FRI), _item("B", MON)])
    b = pb.brief(days=1, today=MON)
    assert [r["title"] for r in b["items"]] == ["RBI reduces repo rate, circular B"]
    assert b["count"] == 1


def test_only_the_circulars_the_email_lists_are_marked(tmp_path, monkeypatch):
    many = [_item("%02d" % i, MON) for i in range(15)]
    _run(tmp_path, monkeypatch, MON, many)
    b, mail = _send(MON)
    assert b["matter"] == 15 and mail.count("https://rbi.example/") == 12 * 2
    b, rest = _send(TUE)                                       # the three it had no room for
    assert b["matter"] == 3 and rest.count("https://rbi.example/") == 3 * 2
    assert _send(TUE + dt.timedelta(days=1))[1] is None


def test_if_the_mailed_mark_cannot_be_saved_no_email_is_built(tmp_path, monkeypatch):
    # Sending what cannot be written down as sent is how a circular goes twice.
    _run(tmp_path, monkeypatch, MON, [_item("A", MON)])
    b = pb.brief(days=1, today=MON)

    def refuse(state):
        raise OSError("disk full")
    monkeypatch.setattr(pb, "_save", refuse)
    with pytest.raises(OSError):
        pb.email_html(b, site="https://x")


# ---------------------------------------------------------------------------
# The line that says who wrote it
# ---------------------------------------------------------------------------

AI_LINE = ("Summaries and stock mentions here were drafted by an AI model from the "
           "circular's text. They are not advice.")


def _model(item, pdf_b64=None):
    return {"read_by": "claude", "read_from": "title and summary", "summary": "Rice exports are curbed.",
            "impact": "negative", "importance": "high", "sectors": [],
            "stocks": [{"symbol": "KRBL", "direction": "hurt", "reason": "exports <rice>"}],
            "why": "w", "watch": ""}


def test_an_email_with_model_written_lines_says_so_in_both_bodies(tmp_path, monkeypatch):
    _run(tmp_path, monkeypatch, MON, [_item("A", MON)], reader=_model)
    b = pb.brief(days=1, today=MON)
    text, html = pb.email_text(b), pb.email_html(b)
    assert "Stocks: KRBL (hurt)" in text and AI_LINE in text
    assert "Stocks: KRBL (hurt)" in html and AI_LINE.replace("'", "&#x27;") in html
    assert text.index(AI_LINE) < text.index("Stocks: KRBL")     # before the lines it is about


def test_an_email_read_by_the_keyword_table_does_not_claim_a_model(tmp_path, monkeypatch):
    _run(tmp_path, monkeypatch, MON, [_item("A", MON)])
    b = pb.brief(days=1, today=MON)
    assert "AI model" not in pb.email_text(b) and "AI model" not in pb.email_html(b)


# ---------------------------------------------------------------------------
# The PDF, and a read that failed
# ---------------------------------------------------------------------------

class _Resp:
    def __init__(self, chunks, headers=None):
        self.ok, self.headers, self._chunks, self.served, self.closed = True, headers or {}, chunks, 0, False

    def iter_content(self, size):
        for c in self._chunks:
            self.served += len(c)
            yield c

    @property
    def content(self):
        raise AssertionError("the whole body was asked for")

    def close(self):
        self.closed = True


def _requests(monkeypatch, resp):
    calls = {}

    def get(url, **kw):
        calls.update(kw)
        return resp
    monkeypatch.setitem(sys.modules, "requests", types.SimpleNamespace(get=get))
    return calls


def test_a_pdf_is_read_in_pieces_and_dropped_once_it_is_too_big(monkeypatch):
    monkeypatch.setattr(pb, "MAX_PDF_BYTES", 1000)
    big = _Resp([b"%PDF" + b"x" * 396] + [b"y" * 400] * 50)
    calls = _requests(monkeypatch, big)
    assert pb._fetch_pdf("https://x/a.pdf") is None
    assert calls.get("stream") is True and big.served <= 1600 and big.closed


def test_a_pdf_that_announces_it_is_too_big_is_not_downloaded(monkeypatch):
    monkeypatch.setattr(pb, "MAX_PDF_BYTES", 1000)
    resp = _Resp([b"%PDF" + b"x" * 396] * 10, headers={"Content-Length": "4000"})
    _requests(monkeypatch, resp)
    assert pb._fetch_pdf("https://x/a.pdf") is None and resp.served == 0


def test_a_small_pdf_is_still_read_and_a_web_page_is_not(monkeypatch):
    import base64
    _requests(monkeypatch, _Resp([b"%PDF-1.7 ", b"body"]))
    assert base64.standard_b64decode(pb._fetch_pdf("https://x/a.pdf")) == b"%PDF-1.7 body"
    _requests(monkeypatch, _Resp([b"<html>", b"not found</html>"]))
    assert pb._fetch_pdf("https://x/a.pdf") is None


def test_a_circular_the_model_failed_on_is_read_again_and_only_so_often(tmp_path, monkeypatch):
    calls = []

    def down(item, pdf_b64=None):
        calls.append(item["title"])
        return None
    _run(tmp_path, monkeypatch, MON, [_item("A", MON)], reader=down)
    stored = list(pb.load()["items"].values())[0]
    assert stored["read_by"] == "keywords" and stored["model_tries"] == 1
    for _ in range(6):
        _run(tmp_path, monkeypatch, MON, [_item("A", MON)], reader=down)
    assert len(calls) == pb.MODEL_TRIES                        # bounded, however many runs
    assert list(pb.load()["items"].values())[0]["read_by"] == "keywords"


def test_the_second_read_replaces_the_keyword_reading_and_keeps_the_rest(tmp_path, monkeypatch):
    _run(tmp_path, monkeypatch, MON, [_item("A", MON)], reader=lambda item, pdf_b64=None: None)
    _send(MON)                                                 # mailed as the keyword reading
    run = _run(tmp_path, monkeypatch, TUE, [_item("A", MON)], reader=_model)
    stored = list(pb.load()["items"].values())[0]
    assert run["reread"] == 1 and run["new"] == 0
    assert stored["read_by"] == "claude" and stored["stocks"][0]["symbol"] == "KRBL"
    assert stored["first_seen"] == MON.isoformat() and stored["mailed_on"] == MON.isoformat()
    assert "model_tries" not in stored
    assert _send(TUE)[1] is None                               # a better reading is not a second email


def test_a_keyword_reading_made_without_a_model_is_not_reread(tmp_path, monkeypatch):
    _run(tmp_path, monkeypatch, MON, [_item("A", MON)])        # no key: keywords by design
    calls = []
    _run(tmp_path, monkeypatch, MON, [_item("A", MON)],
         reader=lambda item, pdf_b64=None: calls.append(1) or _model(item))
    assert calls == []


# ---------------------------------------------------------------------------
# The job itself, as main.py runs it, over a weekend
# ---------------------------------------------------------------------------

@pytest.fixture
def job(tmp_path, monkeypatch):
    """main.py's own handler, two subscribers, a mailer that records, and a
    calendar the test turns by hand."""
    import re

    import accounts as A
    import mailer
    import main

    sent, before_this = [], A._state["path"]
    A.reset_for_tests(str(tmp_path / "accounts.db"))
    monkeypatch.setattr(mailer, "send",
                        lambda to, subject, html, text="", unsubscribe_url="":
                        (sent.append({"to": to, "subject": subject, "body": text + html}), (True, "test"))[1])
    monkeypatch.setattr(mailer, "provider", lambda: "test")
    monkeypatch.setattr(main, "ADMIN_KEY", "test-key")  # the job is closed without one
    for who in ("one@example.com", "two@example.com"):
        main.auth_request_link({"email": who})
        token = re.search(r"token=([A-Za-z0-9_\-]+)", sent[-1]["body"]).group(1)
        session = main.auth_verify({"token": token})["token"]
        main.save_my_portfolio({"holdings": [{"symbol": "AAA", "qty": 10}]},
                               authorization="Bearer " + session)
    sent.clear()

    monkeypatch.setattr(pb, "STORE", str(tmp_path / "brief.json"))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    now = {"day": None, "feed": []}
    refresh, brief = pb.refresh, pb.brief
    monkeypatch.setattr(pb, "refresh", lambda: refresh(
        today=now["day"], fetch=lambda: (list(now["feed"]), {"RBI press release": len(now["feed"])})))
    monkeypatch.setattr(pb, "brief", lambda days=1: brief(days=days, today=now["day"]))

    def run(day, feed, send=True):
        now.update(day=day, feed=feed)
        before = len(sent)
        out = main.run_policy_brief(x_admin_key="test-key", key="", send=send, dry_run=False)
        return out, sent[before:]
    yield run
    A.reset_for_tests(before_this)


def test_over_a_weekend_every_circular_reaches_every_subscriber_exactly_once(job):
    a, b, c = _item("A", FRI), _item("B", FRI), _item("C", MON)
    out, mails = job(FRI, [a])
    assert out["sent"] == 2 and all("circular A" in m["body"] for m in mails)

    out, mails = job(SAT, [a, b], send=False)                  # Saturday reads, and mails nobody
    assert out["sent"] == 0 and mails == []

    out, mails = job(MON, [a, b, c])
    assert out["sent"] == 2 and out["matter"] == 2 and len(mails) == 2
    for m in mails:
        assert "circular B" in m["body"] and "circular C" in m["body"]
        assert "circular A" not in m["body"]                   # Friday's went out on Friday

    out, mails = job(MON, [a, b, c])                           # the scheduler fires twice
    assert out["sent"] == 0 and out["skipped"] == 2 and mails == []

    out, mails = job(TUE, [a, b, c])                           # nothing new: nothing mailed
    assert out["sent"] == 0 and out["matter"] == 0 and mails == []


def test_a_weekend_circular_is_mailed_on_a_monday_with_nothing_new(job):
    job(SAT, [_item("B", FRI)], send=False)
    out, mails = job(MON, [_item("B", FRI)])
    assert out["sent"] == 2 and all("circular B" in m["body"] for m in mails)
    assert job(TUE, [_item("B", FRI)])[1] == []
