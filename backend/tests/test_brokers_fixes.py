"""
Broker orders: "could not look" is never read as "not there".

An order Altaha could not confirm is settled later by asking the broker for
it. If the broker is rate-limiting, or the day has turned and its book no
longer lists yesterday, the answer is "we still do not know". Reading that
as "not placed" invites the member to place it again: a second position
nobody asked for.
"""
import datetime as dt
import os
import tempfile

import pytest
from cryptography.fernet import Fernet

import accounts
import broker_dhan as D
import broker_zerodha as Z
import brokers as B

KEY = Fernet.generate_key().decode()
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
SESS = {"client_id": "1100223344", "token": "member-token"}


class FakeBroker:
    ID = "dhan"
    LABEL = "Dhan"

    def __init__(self):
        self.placed = []
        self.place_raises = None
        self.lookup_raises = None
        self.by_ref = {}
        self.book = []

    def available(self):
        return True

    def needs_allowlist(self):
        return False

    def start_login(self):
        return {"login_url": "https://broker.example/login?c=1", "ref": "c1"}

    def finish_login(self, token_id):
        return {"client_id": "1100223344", "client_name": "A MEMBER",
                "access_token": "tok", "expires_at": "2099-01-01T00:00:00+00:00"}

    def instrument(self, symbol):
        return {"TCS": "11536"}.get(symbol)

    def place(self, sess, o):
        self.placed.append(o)
        if self.place_raises:
            raise self.place_raises
        return {"broker_order_id": f"9{len(self.placed)}", "status": "open", "broker_status": "PENDING"}

    def order_by_ref(self, sess, ref):
        if self.lookup_raises:
            raise self.lookup_raises
        return self.by_ref.get(ref)          # None: the broker looked and has no such order

    def orders(self, sess):
        return list(self.book)


@pytest.fixture
def fake(monkeypatch):
    with tempfile.TemporaryDirectory() as d:
        accounts.reset_for_tests(os.path.join(d, "accounts.db"))
        f = FakeBroker()
        monkeypatch.setattr(B, "ADAPTERS", {"dhan": f})
        monkeypatch.setattr(B, "PRICE", None)
        monkeypatch.setenv("BROKER_TOKEN_KEY", KEY)
        monkeypatch.setenv("BROKER_TRADING", "on")
        for k in ("BROKER_MEMBERS", "BROKER_MAX_ORDER_VALUE", "BROKER_MAX_ORDERS_PER_DAY",
                  "BROKER_MAX_ORDERS_PER_MINUTE", "ADMIN_KEY"):
            monkeypatch.delenv(k, raising=False)
        # Noon in India, so "ten minutes ago" and "yesterday" mean the same
        # thing whenever the tests run.
        noon = dt.datetime.now(IST).replace(hour=12, minute=0, second=0, microsecond=0)
        f.noon = noon.astimezone(dt.timezone.utc)
        yield f
        accounts.reset_for_tests(os.path.join(d, "accounts.db"))


def unconfirmed(fake, monkeypatch, sent_ago: dt.timedelta, status="unknown"):
    """An order the broker never confirmed, sent `sent_ago` before noon today."""
    done = accounts.complete_login(accounts.start_login("a@example.com")["token"])
    u = accounts.user_for_session(done["session"])
    B.start_connect(u, "dhan")
    B.finish_connect(u, "dhan", "token-id-1")
    fake.place_raises = B.BrokerUnreachable("timeout")
    o = B.place_order(u, dict(symbol="TCS", side="BUY", qty=10, type="LIMIT", price=3850,
                              product="CNC", client_ref="ref-00000001", ref_price=3850))
    assert o["status"] == "unknown"
    conn = accounts._connect()
    with conn:
        conn.execute("UPDATE broker_orders SET status=?, created_at=? WHERE id=?",
                     (status, accounts._iso(fake.noon - sent_ago), o["id"]))
    monkeypatch.setattr(B, "_now", lambda: fake.noon)
    return u, o


def test_a_rate_limited_lookup_leaves_the_order_unconfirmed(fake, monkeypatch):
    u, o = unconfirmed(fake, monkeypatch, dt.timedelta(minutes=11))
    fake.lookup_raises = B.BrokerError("Dhan is limiting requests just now.", "DH-904")
    after = B.order(u["id"], o["id"])
    assert after["status"] == "unknown" and "check" in after["message"].lower()
    fake.lookup_raises = B.BrokerUnreachable("timeout")
    assert B.order(u["id"], o["id"])["status"] == "unknown"
    # The broker did have it all along.
    fake.lookup_raises = None
    fake.by_ref[fake.placed[0]["correlation_id"]] = {"broker_order_id": "777", "status": "filled",
                                                     "broker_status": "TRADED"}
    assert B.order(u["id"], o["id"])["status"] == "filled"
    assert len(fake.placed) == 1


def test_no_record_on_the_day_it_was_sent_still_means_not_placed(fake, monkeypatch):
    u, o = unconfirmed(fake, monkeypatch, dt.timedelta(minutes=11))
    after = B.order(u["id"], o["id"])
    assert after["status"] == "rejected" and "no record" in after["message"]


@pytest.mark.parametrize("status", ["unknown", "sending"])
def test_no_record_on_a_later_day_is_not_proof_it_was_not_placed(fake, monkeypatch, status):
    """The broker's book lists today only. Yesterday's order missing from it
    says nothing about whether yesterday's order was placed."""
    u, o = unconfirmed(fake, monkeypatch, dt.timedelta(hours=20), status=status)
    after = B.order(u["id"], o["id"])
    assert after["status"] == "unknown"
    assert "check" in after["message"].lower() and "no record" not in after["message"]


# ── One clock on the orders list ─────────────────────────────────────────────

def test_altahas_own_rows_carry_india_time_like_the_brokers(fake, monkeypatch):
    u, o = unconfirmed(fake, monkeypatch, dt.timedelta(minutes=5))
    fake.book = [{"broker_order_id": "1", "symbol": "INFY", "status": "open",
                  "time": "2026-11-23 10:01:02"}]
    rows = B.orders(u["id"])["orders"]
    own = [r for r in rows if r["altaha_id"] == o["id"]][0]
    sent = (fake.noon - dt.timedelta(minutes=5)).astimezone(IST)
    assert own["time"] == sent.strftime("%Y-%m-%d %H:%M:%S") and own["time"][11:16] == "11:55"
    assert rows[0]["time"] == "2026-11-23 10:01:02"


# ── Dhan: what counts as "no such order" ─────────────────────────────────────

@pytest.fixture
def dhan(monkeypatch):
    answers = []

    def http(method, url, headers, json=None, timeout=None):
        return answers.pop(0)

    monkeypatch.setattr(D, "_http", http)
    return answers


def test_dhan_rate_limit_on_the_lookup_is_an_error_not_a_missing_order(dhan):
    dhan.append((429, {"errorCode": "DH-904", "errorMessage": "Rate limit"}))
    with pytest.raises(B.BrokerError):
        D.order_by_ref(SESS, "alt1xabc123")
    dhan.append((400, {"errorCode": "DH-905", "errorMessage": "Missing required fields"}))
    with pytest.raises(B.BrokerError):
        D.order_by_ref(SESS, "alt1xabc123")
    dhan.append((503, {}))
    with pytest.raises(B.BrokerUnreachable):
        D.order_by_ref(SESS, "alt1xabc123")
    # A 200 that cannot be read as an order or as an empty list is no answer.
    dhan.append((200, {}))
    with pytest.raises(B.BrokerUnreachable):
        D.order_by_ref(SESS, "alt1xabc123")


def test_dhan_saying_plainly_there_is_no_such_order_is_none(dhan):
    dhan.append((400, {"errorCode": "DH-907", "errorMessage": "No data present"}))
    assert D.order_by_ref(SESS, "alt1xabc123") is None
    dhan.append((404, {}))
    assert D.order_by_ref(SESS, "alt1xabc123") is None
    dhan.append((200, []))
    assert D.order_by_ref(SESS, "alt1xabc123") is None
    dhan.append((200, {"orderId": "55", "orderStatus": "TRADED", "correlationId": "alt1xabc123"}))
    assert D.order_by_ref(SESS, "alt1xabc123")["status"] == "filled"


# ── Zerodha: the day's book is searched, so it has to have been read ─────────

@pytest.fixture
def kite(monkeypatch):
    answers = []

    def http(method, url, headers, data=None, timeout=None):
        return answers.pop(0)

    monkeypatch.setattr(Z, "_http", http)
    monkeypatch.setenv("KITE_API_KEY", "kkey")
    return answers


def test_zerodha_lookup_fails_loudly_when_the_book_was_not_read(kite):
    kite.append((429, {"status": "error", "error_type": "NetworkException", "message": "Too many requests"}))
    with pytest.raises(B.BrokerError):
        Z.order_by_ref(SESS, "alt12x3f9a1b")
    kite.append((200, {}))                         # a 200 with no book in it
    with pytest.raises(B.BrokerUnreachable):
        Z.order_by_ref(SESS, "alt12x3f9a1b")


def test_zerodha_lookup_is_none_only_when_the_book_was_read_and_lacks_it(kite):
    book = [{"order_id": "1", "tag": "someoneelse", "status": "OPEN", "tradingsymbol": "TCS"}]
    kite.append((200, {"status": "success", "data": book}))
    assert Z.order_by_ref(SESS, "alt12x3f9a1b") is None
    kite.append((200, {"status": "success", "data": []}))
    assert Z.order_by_ref(SESS, "alt12x3f9a1b") is None
    book.append({"order_id": "2", "tag": "alt12x3f9a1b", "status": "COMPLETE", "tradingsymbol": "TCS"})
    kite.append((200, {"status": "success", "data": book}))
    assert Z.order_by_ref(SESS, "alt12x3f9a1b")["broker_order_id"] == "2"
