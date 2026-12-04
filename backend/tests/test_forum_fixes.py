"""
The busiest discussion of the week, which goes into the Saturday email.

It was the thread with the most posts, so one account replying to itself ten
times put its own title in front of every subscriber. It is now the thread the
most members took part in, with posts only breaking a tie, and a thread only
one member wrote in is not a discussion at all.
"""
import datetime as dt
import os
import tempfile

import pytest

import accounts
import forum as F


@pytest.fixture(autouse=True)
def fresh_db(monkeypatch):
    with tempfile.TemporaryDirectory() as d:
        accounts.reset_for_tests(os.path.join(d, "accounts.db"))
        monkeypatch.delenv("ADMIN_KEY", raising=False)
        # This is about ranking, not about how fast one member may post.
        monkeypatch.setattr(F, "_rate", lambda *a, **k: None)
        yield
        accounts.reset_for_tests(os.path.join(d, "accounts.db"))


def person(email, handle):
    done = accounts.complete_login(accounts.start_login(email)["token"])
    u = accounts.user_for_session(done["session"])
    F.set_handle(u["id"], handle)
    return u


def thread(u, title, category="market"):
    return F.start_thread(u, category, title, "Margins held up better than expected this quarter.")["thread_id"]


def week():
    now = accounts._now()
    return F.activity(now - dt.timedelta(days=7), now + dt.timedelta(minutes=1))


def talk(u, thread_id, n, word="Another thought on this"):
    for i in range(n):
        F.reply(u, thread_id, "%s, number %d." % (word, i))


def test_ten_replies_to_yourself_do_not_make_the_busiest_discussion():
    a, b, c = person("a@example.com", "Asha"), person("b@example.com", "Bala"), person("c@example.com", "Chitra")
    spam = thread(a, "My own thread about my own idea")
    talk(a, spam, 10)
    real = thread(b, "What the rate cut changes")
    talk(c, real, 1)
    talk(a, real, 1)
    w = week()
    assert [t["id"] for t in w["threads"]] == [real]
    assert w["threads"][0]["members"] == 3 and w["threads"][0]["posts"] == 3
    # The week's totals still count every visible post, as they did.
    assert w["posts"] == 14 and w["members"] == 3 and w["new_threads"] == 2


def test_more_members_beats_more_posts_and_posts_break_a_tie():
    a, b, c, d = (person("%s@example.com" % n, n.title()) for n in ("asha", "bala", "chitra", "dev"))
    two_loud = thread(a, "Two people, many posts")
    talk(b, two_loud, 6)
    three_quiet = thread(a, "Three people, few posts")
    talk(b, three_quiet, 1)
    talk(c, three_quiet, 1)
    two_quiet = thread(c, "Two people, two posts")
    talk(d, two_quiet, 1)
    assert [t["id"] for t in week()["threads"]] == [three_quiet, two_loud, two_quiet]


def test_a_locked_or_hidden_thread_is_not_put_in_front_of_subscribers():
    a, b = person("a@example.com", "Asha"), person("b@example.com", "Bala")
    locked, hidden, fine = thread(a, "Went badly"), thread(a, "Taken down"), thread(a, "Still open")
    for t in (locked, hidden, fine):
        talk(b, t, 2)
    F.moderate("lock_thread", locked)
    F.moderate("hide_thread", hidden)
    assert [t["id"] for t in week()["threads"]] == [fine]


def test_a_banned_member_is_not_a_participant():
    a, sock = person("a@example.com", "Asha"), person("s@example.com", "Sock")
    t = thread(a, "Asha and her other account")
    talk(sock, t, 3)
    assert [x["id"] for x in week()["threads"]] == [t]
    F.moderate("ban_member", sock["id"], "second account")
    assert week()["threads"] == []


def test_a_removed_or_hidden_post_does_not_count_its_author_in():
    a, b = person("a@example.com", "Asha"), person("b@example.com", "Bala")
    t = thread(a, "One reply, later hidden")
    post = F.reply(b, t, "A reply that the owner then hides.")["post"]["id"]
    assert len(week()["threads"]) == 1
    F.moderate("hide_post", post)
    assert week()["threads"] == []


def test_the_shape_the_weekly_brief_reads_is_kept():
    a, b = person("a@example.com", "Asha"), person("b@example.com", "Bala")
    t = F.start_thread(a, "stocks", "Q2 results: what changed",
                       "Margins held up better than the street expected.", symbol="TCS")["thread_id"]
    talk(b, t, 2)
    w = week()
    assert set(w) == {"posts", "members", "new_threads", "threads", "stocks"}
    assert set(w["threads"][0]) >= {"id", "title", "category", "category_label", "symbol", "posts", "replies"}
    assert w["threads"][0]["posts"] == 3 and w["threads"][0]["replies"] == 2
    assert w["stocks"] == [{"symbol": "TCS", "company": None, "posts": 3, "threads": 1}]
    import weekly_brief
    lines = weekly_brief.summary({}, {}, {}, w)
    assert any("Q2 results: what changed" in line for line in lines)
