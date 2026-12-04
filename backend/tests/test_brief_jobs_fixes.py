"""
The policy brief's and the weekly brief's send jobs get the daily digest's
two guards.

With no email provider configured, mailer.send only prints — and answers
"sent". Both jobs recorded that in send_log, so once a provider was set, the
people "already mailed" never got that brief. And neither job had a run lock:
a workflow retry arriving while the first run was still sending found the
same people unsent and mailed them again.

The briefs themselves are replaced here; only the sending is under test.
"""
import os
import tempfile
import types

import pytest

import accounts as A
import main

KEY = "test-admin-key"
WEEK = "2026-W47"


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    """One subscriber, a mailer that records, and both briefs ready to send."""
    import mailer
    import policy_brief
    import weekly_brief
    sent = []
    with tempfile.TemporaryDirectory() as d:
        A.reset_for_tests(os.path.join(d, "accounts.db"))
        done = A.complete_login(A.start_login("reader@example.com")["token"])
        A.save_holdings(A.user_for_session(done["session"])["id"], [{"symbol": "TCS", "qty": 1}])
        monkeypatch.setattr(mailer, "send",
                            lambda to, subject, html, text="", unsubscribe_url="":
                            (sent.append((to, subject)), (True, "test"))[1])
        monkeypatch.setattr(mailer, "provider", lambda: "test")
        monkeypatch.setattr(main, "ADMIN_KEY", KEY)

        brief = {"date": "2026-11-20", "count": 3, "matter": 1}
        monkeypatch.setattr(policy_brief, "refresh", lambda: {"read": 3})
        monkeypatch.setattr(policy_brief, "brief", lambda days=1: dict(brief))
        monkeypatch.setattr(policy_brief, "email_subject", lambda b: "Policy brief")
        monkeypatch.setattr(policy_brief, "email_html", lambda b, **k: "<p>brief</p>")
        monkeypatch.setattr(policy_brief, "email_text", lambda b, **k: "brief")

        issue = {"label": "16-22 Nov 2026", "summary": "A week.", "missing": [], "topics": []}
        monkeypatch.setattr(weekly_brief, "publish", lambda wk: dict(issue))
        monkeypatch.setattr(weekly_brief, "last_traded_week", lambda: WEEK)
        monkeypatch.setattr(weekly_brief, "has_content", lambda iss: True)
        monkeypatch.setattr(weekly_brief, "email_subject", lambda iss: "The week in brief")
        monkeypatch.setattr(weekly_brief, "email_html", lambda iss, **k: "<p>week</p>")
        monkeypatch.setattr(weekly_brief, "email_text", lambda iss, **k: "week")
        import sys
        monkeypatch.setitem(sys.modules, "market_week",
                            types.SimpleNamespace(record_latest=lambda: None))
        yield sent


JOBS = [
    ("policy", lambda **k: main.run_policy_brief(x_admin_key=KEY, send=True, **k),
     "_policy_busy", ("brief", "2026-11-20")),
    ("weekly", lambda **k: main.run_weekly_brief(x_admin_key=KEY, send=True, **k),
     "_weekly_busy", ("weekly", WEEK)),
]
IDS = [j[0] for j in JOBS]


def _reader():
    return A.digest_recipients()[0]["id"]


@pytest.mark.parametrize("name,run,lock,log", JOBS, ids=IDS)
def test_the_job_still_mails_each_subscriber_once(fresh, name, run, lock, log):
    first = run()
    assert (first["sent"], first["skipped"], first["failed"]) == (1, 0, 0)
    again = run()
    assert (again["sent"], again["skipped"]) == (0, 1)
    assert len(fresh) == 1 and "busy" not in first and "reason" not in first


@pytest.mark.parametrize("name,run,lock,log", JOBS, ids=IDS)
def test_with_no_email_provider_nothing_is_recorded_as_sent(fresh, monkeypatch, name, run, lock, log):
    import mailer
    monkeypatch.setattr(mailer, "provider", lambda: "console")
    out = run()
    assert out["sent"] == 0 and out["failed"] == 0 and "console" in out["reason"]
    assert fresh == []
    assert A.already_sent(_reader(), *log) is False, "send_log was poisoned"
    # So once a provider is set, the brief still goes out.
    monkeypatch.setattr(mailer, "provider", lambda: "resend")
    assert run()["sent"] == 1 and len(fresh) == 1


@pytest.mark.parametrize("name,run,lock,log", JOBS, ids=IDS)
def test_a_dry_run_counts_without_a_provider_and_sends_nothing(fresh, monkeypatch, name, run, lock, log):
    import mailer
    monkeypatch.setattr(mailer, "provider", lambda: "console")
    out = run(dry_run=True)
    assert out["sent"] == 1 and fresh == []
    assert A.already_sent(_reader(), *log) is False


@pytest.mark.parametrize("name,run,lock,log", JOBS, ids=IDS)
def test_two_runs_at_once_send_once(fresh, name, run, lock, log):
    """A workflow retry can arrive while the first run is still sending."""
    busy = getattr(main, lock)
    assert busy.acquire(blocking=False)
    try:
        out = run()
        assert out.get("busy") is True and out["sent"] == 0 and fresh == []
        assert "another run" in out["reason"]
    finally:
        busy.release()
    assert run()["sent"] == 1 and len(fresh) == 1


@pytest.mark.parametrize("name,run,lock,log", JOBS, ids=IDS)
def test_a_run_that_breaks_does_not_leave_the_job_locked(fresh, monkeypatch, name, run, lock, log):
    import policy_brief
    import weekly_brief

    def boom(*a, **k):
        raise RuntimeError("template broke")

    monkeypatch.setattr(policy_brief, "email_html", boom)
    monkeypatch.setattr(weekly_brief, "email_html", boom)
    with pytest.raises(RuntimeError):
        run()
    busy = getattr(main, lock)
    assert busy.acquire(blocking=False), "the lock was left held"
    busy.release()


def test_each_job_has_its_own_lock(fresh):
    """The weekly brief must not be turned away because the policy brief, or
    the daily digest, happens to be sending."""
    assert len({id(main._policy_busy), id(main._weekly_busy), id(main._digest_busy)}) == 3
    assert main._policy_busy.acquire(blocking=False)
    try:
        assert main.run_weekly_brief(x_admin_key=KEY, send=True)["sent"] == 1
    finally:
        main._policy_busy.release()
