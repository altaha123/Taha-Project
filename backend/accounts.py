"""
Accounts, sessions and saved portfolios.

WHY SQLITE AND NOT A HOSTED DATABASE
Because it works today. A hosted Postgres means an account somewhere, keys
handed over, and a bill — and none of that makes the first user's watchlist
survive their next phone any better than the disk this service already mounts.
tracker.py and pit_store.py have kept the two datasets that cannot be rebuilt
on that disk for months. Every statement here is plain SQL through one module,
so moving to Postgres later is a change to this file and nothing else.

WHY BEARER TOKENS AND NOT COOKIES
The site is altahascreener.in and the API is on onrender.com. Those are
different origins, so a session cookie would have to be SameSite=None, which
means Secure, credentialed CORS, an explicit origin allowlist in place of the
"*" this API uses today, and a CSRF story. An opaque bearer token in the
Authorization header sidesteps all of it and cannot be attached to a request
by somebody else's page.

WHY MAGIC LINKS AND NOT PASSWORDS
A password means a reset flow, a hashing choice, a breach to worry about, and
one more thing for a person to reuse from another site. A link to the address
they typed proves they own the address — which is exactly what a product that
emails you a daily digest needs to establish anyway.

WHAT IS STORED, AND WHAT IS NOT
An email address, what somebody holds, what they are following, and when they
were last emailed. No
passwords, ever. Tokens are stored as SHA-256 digests, so a copy of this
database does not let the holder log in as anybody: a stolen digest cannot be
turned back into the link that was mailed.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import os
import re
import secrets
import sqlite3
import threading

_HERE = os.path.dirname(os.path.abspath(__file__))
_DATA_DIR = os.environ.get("DATA_DIR", "").strip() or _HERE
try:
    os.makedirs(_DATA_DIR, exist_ok=True)
except Exception:                                             # pragma: no cover
    _DATA_DIR = _HERE

DB_PATH = os.environ.get("ALTAHA_ACCOUNTS_DB", "").strip() or \
    os.path.join(_DATA_DIR, "altaha_accounts.db")

# A login link is short-lived on purpose: it sits in an inbox, and inboxes are
# forwarded, synced and occasionally shared. Fifteen minutes is enough to walk
# to a laptop and not much else.
LOGIN_TTL_MINUTES = 15
SESSION_TTL_DAYS = 90

# Anyone can type anyone's address into a login box, so the throttle protects
# the person who owns the address from being mailed repeatedly by a stranger,
# not just the sender's reputation.
MAX_LINKS_PER_EMAIL_PER_HOUR = 5

# A six-digit code is one of 900,000, which a script gets through in minutes if
# it is allowed to keep guessing. The expiry is not the protection — this is.
# Five wrong tries and the code is spent, exactly as if it had been used.
MAX_CODE_ATTEMPTS = 5
MAX_HOLDINGS = 100
# The watchlist the UI already enforces on this browser. Same number here
# so a list that was legal offline does not get truncated on sign-in.
MAX_WATCHLIST = 100
# Named lists on top of the main one, and how long a list's name may be.
MAX_LISTS = 20
MAX_LIST_NAME = 40

_local = threading.local()
_state = {"path": DB_PATH, "fell_back": False, "last_error": None}

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s.]+\.[^@\s]{2,}$")


def valid_email(raw) -> str:
    """Normalised address, or "". Lowercased because People@X and people@x are
    the same inbox, and two accounts for one person is a support problem."""
    s = str(raw or "").strip().lower()
    return s if len(s) <= 254 and EMAIL_RE.match(s) else ""


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _iso(t: dt.datetime) -> str:
    return t.replace(microsecond=0).isoformat()


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
  id            INTEGER PRIMARY KEY AUTOINCREMENT,
  email         TEXT NOT NULL UNIQUE,
  created_at    TEXT NOT NULL,
  last_login_at TEXT,
  digest_opt_in INTEGER NOT NULL DEFAULT 1,
  unsub_token   TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS login_tokens (
  token_hash TEXT PRIMARY KEY,
  email      TEXT NOT NULL,
  created_at TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  used_at    TEXT,
  -- The same sign-in, offered two ways. The link carries token_hash; the code
  -- typed into the page carries this. One row, so spending either spends both
  -- and a mail scanner following the link cannot leave a live code behind.
  code_hash  TEXT,
  attempts   INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_login_email ON login_tokens(email, created_at);
CREATE TABLE IF NOT EXISTS sessions (
  token_hash TEXT PRIMARY KEY,
  user_id    INTEGER NOT NULL,
  created_at TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  last_seen  TEXT
);
CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);
CREATE TABLE IF NOT EXISTS holdings (
  user_id    INTEGER NOT NULL,
  symbol     TEXT NOT NULL,
  qty        REAL NOT NULL,
  avg_price  REAL,
  updated_at TEXT NOT NULL,
  PRIMARY KEY (user_id, symbol)
);
-- The watchlist: what somebody is following, as opposed to what they own.
-- An explicit position, because the order a reader built the list in is the
-- order they expect to read it back in, and sorting by a timestamp does not
-- give it: a whole list saved in one request shares one second, and the
-- tie-break silently reshuffles it into alphabetical order.
-- added_at is kept for "following since", not for sorting.
CREATE TABLE IF NOT EXISTS watchlist (
  user_id  INTEGER NOT NULL,
  symbol   TEXT NOT NULL,
  position INTEGER NOT NULL,
  added_at TEXT NOT NULL,
  PRIMARY KEY (user_id, symbol)
);
CREATE INDEX IF NOT EXISTS idx_watchlist_user ON watchlist(user_id, position);
-- Risk profiles, kept as a history rather than a current value.
--
-- An adviser has to be able to say what was recommended, to whom, on what
-- basis, and when — and "on what basis" is the answers as they stood that day,
-- not as they stand now. An UPDATE here would destroy exactly the record the
-- regulations exist to preserve, so nothing updates: every assessment is a new
-- row and the latest one is simply the newest.
CREATE TABLE IF NOT EXISTS risk_profiles (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id     INTEGER NOT NULL,
  answers     TEXT NOT NULL,        -- JSON, exactly as submitted
  capacity    REAL NOT NULL,
  tolerance   REAL NOT NULL,
  score       REAL NOT NULL,
  band        TEXT NOT NULL,
  assessed_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_risk_user ON risk_profiles(user_id, id);
-- The Pro waitlist: who said they would pay, and from where. Keyed on the
-- address so joining twice is one row, and so a person who joins signed out
-- and later signs in is still one person. `plan` is the price they were shown
-- when they joined ("yearly" ₹15,000 / "quarterly" ₹5,000; earlier
-- "annual" ₹1,999 / "monthly" ₹249), which is the whole experiment.
CREATE TABLE IF NOT EXISTS pro_waitlist (
  email      TEXT PRIMARY KEY,
  user_id    INTEGER,
  source     TEXT,
  plan       TEXT,
  created_at TEXT NOT NULL
);
-- Paid Pro (pro_billing.py). One row per account: the plan last bought and
-- the day it runs to. A renewal moves `current_period_end` on; nothing is
-- deleted when it lapses, so a returning member's history is still here.
CREATE TABLE IF NOT EXISTS pro_subscriptions (
  user_id            INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
  plan               TEXT NOT NULL,
  status             TEXT NOT NULL DEFAULT 'active',
  started_at         TEXT NOT NULL,
  current_period_end TEXT NOT NULL,
  order_id           TEXT,
  payment_id         TEXT,
  amount_inr         REAL,
  source             TEXT NOT NULL DEFAULT 'razorpay',
  updated_at         TEXT NOT NULL
);
-- What was ordered, written down by the server at checkout. A payment is
-- matched to this row, so the plan and the account it activates are the ones
-- that were priced: never whatever a browser or a webhook's notes say.
CREATE TABLE IF NOT EXISTS pro_orders (
  order_id     TEXT PRIMARY KEY,
  user_id      INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  plan         TEXT NOT NULL,
  amount_paise INTEGER NOT NULL,
  status       TEXT NOT NULL DEFAULT 'created',
  payment_id   TEXT,
  created_at   TEXT NOT NULL,
  paid_at      TEXT
);
CREATE INDEX IF NOT EXISTS idx_pro_orders_user ON pro_orders(user_id);
-- Saved query-screener screens, per account. A name is unique per person so
-- saving "Cheap compounders" again updates it rather than adding a second.
CREATE TABLE IF NOT EXISTS saved_screens (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id    INTEGER NOT NULL,
  name       TEXT NOT NULL,
  query      TEXT NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  UNIQUE (user_id, name)
);
CREATE INDEX IF NOT EXISTS idx_screens_user ON saved_screens(user_id, updated_at);
-- The named watchlists beyond the main one ("EV bets", "Results week"), plus
-- the main list's own name, emoji and colour. One JSON document per person,
-- replaced whole: lists are edited as a set — renamed, recoloured, emptied —
-- and a row per field would need a migration every time a list grows one.
-- The main list's SYMBOLS stay in `watchlist` above, where the digest reads them.
CREATE TABLE IF NOT EXISTS watchlist_sets (
  user_id    INTEGER PRIMARY KEY,
  doc        TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
-- What was sent, so a retry after a crash cannot mail the same person the
-- same day twice. The digest job is not transactional; this table is what
-- makes it safe to run again.
CREATE TABLE IF NOT EXISTS send_log (
  user_id  INTEGER NOT NULL,
  kind     TEXT NOT NULL,
  ref_date TEXT NOT NULL,
  sent_at  TEXT NOT NULL,
  ok       INTEGER NOT NULL,
  detail   TEXT,
  PRIMARY KEY (user_id, kind, ref_date)
);
"""


def _ensure_column(conn, table: str, column: str, decl: str) -> None:
    """Add a column to a table that already exists.

    CREATE TABLE IF NOT EXISTS is a no-op against a live table, so a new column
    in SCHEMA above reaches a fresh database and never an existing one. The
    accounts database on the disk has real users in it; without this, every
    statement naming the new column fails there and only there — which is the
    kind of bug that passes every test and breaks only production.
    """
    have = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
    if column not in have:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {decl}")


def _open(path):
    conn = sqlite3.connect(path, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA busy_timeout=30000")
    conn.execute("PRAGMA cache_size=-256")
    conn.execute("PRAGMA temp_store=MEMORY")
    conn.execute("PRAGMA mmap_size=0")
    conn.executescript(SCHEMA)
    with conn:
        _ensure_column(conn, "login_tokens", "code_hash", "TEXT")
        _ensure_column(conn, "login_tokens", "attempts", "INTEGER NOT NULL DEFAULT 0")
        # The day a holding was bought: typed on one computer, it has to be
        # there on the next one.
        _ensure_column(conn, "holdings", "buy_date", "TEXT")
    return conn


def _connect():
    """One connection per thread, as pit_store does — safe under the request
    threadpool, and each connection keeps its own small page cache."""
    conn = getattr(_local, "conn", None)
    if conn is not None:
        return conn
    try:
        conn = _open(_state["path"])
    except Exception as e:
        # An accounts database that cannot be written is not something to hide
        # behind a fallback: somebody would "log in", save a portfolio, and
        # lose it on the next deploy. It is reported and it fails.
        _state["last_error"] = f"{type(e).__name__}: {e}"
        raise
    _local.conn = conn
    return conn


def reset_for_tests(path: str):                               # pragma: no cover
    # A new local, not only this thread's connection: request worker threads
    # can outlive a test (anyio 4.17 keeps them), each still on the old file.
    global _local
    _state["path"] = path
    _local = threading.local()


# ---------------------------------------------------------------------------
# Login
# ---------------------------------------------------------------------------

def start_login(email: str) -> dict:
    """Mint a sign-in. Returns {"token", "code", "email"} or {"error"}.

    The token is returned rather than emailed here: sending is the mailer's
    job, and keeping them apart means this whole flow is testable without a
    mail provider and works the same whichever provider is configured.

    TWO WAYS INTO ONE ROW
    The link exists because it is one click. The code exists because the link
    lands in whichever browser opens the mail — which on a phone is the mail
    app's own, not the one the reader uses the site in, so they sign in and
    find themselves signed out where it matters. The code is typed into the
    page that is already open, so it cannot go to the wrong browser.
    """
    addr = valid_email(email)
    if not addr:
        return {"error": "That does not look like an email address."}

    conn = _connect()
    hour_ago = _iso(_now() - dt.timedelta(hours=1))
    recent = len(_inbox_tokens(conn, addr, "created_at>=?", (hour_ago,)))
    if recent >= MAX_LINKS_PER_EMAIL_PER_HOUR:
        return {"error": "Too many login links for that address in the last hour. "
                         "Check your inbox, including spam."}

    token = secrets.token_urlsafe(32)
    # 100000-999999: uniform, and never a leading zero to be lost on the way
    # from an inbox to a keyboard.
    code = str(secrets.randbelow(900000) + 100000)
    now = _now()
    with conn:
        conn.execute(
            "INSERT INTO login_tokens(token_hash,email,created_at,expires_at,code_hash) "
            "VALUES(?,?,?,?,?)",
            (_hash(token), addr, _iso(now),
             _iso(now + dt.timedelta(minutes=LOGIN_TTL_MINUTES)), _hash(code)))
    return {"token": token, "code": code, "email": addr}


def cancel_login(token: str) -> None:
    """Remove an undelivered link so delivery failures do not exhaust the quota."""
    conn = _connect()
    with conn:
        conn.execute("DELETE FROM login_tokens WHERE token_hash=? AND used_at IS NULL",
                     (_hash(token),))


def complete_login(token: str) -> dict:
    """Spend a login token. Returns {"session", "user"} or {"error"}.

    Single use. A link that has been clicked once is dead, so a forwarded
    email, a browser prefetch or a mail scanner that follows links cannot be
    replayed into a second session.
    """
    if not token:
        return {"error": "This login link is not valid."}
    conn = _connect()
    row = conn.execute("SELECT * FROM login_tokens WHERE token_hash=?",
                       (_hash(token),)).fetchone()
    if row is None:
        return {"error": "This login link is not valid."}
    if row["used_at"]:
        return {"error": "This login link has already been used. Ask for a new one."}
    if row["expires_at"] <= _iso(_now()):
        return {"error": "This login link has expired. Ask for a new one."}

    now = _now()
    with conn:
        claimed = conn.execute(
            "UPDATE login_tokens SET used_at=? WHERE token_hash=? "
            "AND used_at IS NULL AND expires_at>?",
            (_iso(now), _hash(token), _iso(now)))
        if claimed.rowcount != 1:
            return {"error": "This login link has expired or already been used. Ask for a new one."}
        session, user = _issue_session(conn, row["email"], now)

    return {"session": session, "user": _user_dict(user)}


def gmail_key(email: str) -> str:
    """One key for every spelling of a Gmail inbox, or "" for any other address.

    Gmail delivers a.b@gmail.com, ab@gmail.com, ab+tag@gmail.com and
    ab@googlemail.com to the same person. Google sign-in reports the address
    as it was registered, dots and all; a reader typing it for a code often
    leaves the dots out. Keyed on the raw string, that was two accounts for
    one person: the desk they built signed in with Google was not there when
    they signed in by email.
    """
    local, _, domain = str(email or "").strip().lower().partition("@")
    if domain not in ("gmail.com", "googlemail.com") or not local:
        return ""
    return local.split("+", 1)[0].replace(".", "") + "@gmail.com"


def _inbox_tokens(conn, email: str, where: str, args: tuple) -> list:
    """Sign-in rows for this INBOX matching `where`, under every spelling.

    The limits on emails sent and codes guessed are counted here. Counted on
    the address as typed, each Gmail spelling (a dot, a +tag) had a quota of
    its own while all of them reached one person and one account, so the
    guesses at a six-digit code were unlimited.
    """
    key = gmail_key(email)
    if not key:
        return conn.execute(f"SELECT * FROM login_tokens WHERE email=? AND {where}",
                            (email, *args)).fetchall()
    rows = conn.execute(
        "SELECT * FROM login_tokens WHERE (email LIKE '%@gmail.com' OR "
        f"email LIKE '%@googlemail.com') AND {where}", args).fetchall()
    return [r for r in rows if gmail_key(r["email"]) == key]


def _same_inbox(conn, email: str):
    """The account this Gmail inbox already has, under whichever spelling, or
    None. Where earlier sign-ins left more than one, the one holding the
    reader's work wins (a wealth desk, then holdings, watchlist), then the
    oldest, so every spelling lands on the same account from now on."""
    key = gmail_key(email)
    if not key:
        return None
    twins = [u for u in conn.execute(
        "SELECT * FROM users WHERE email LIKE '%@gmail.com' OR email LIKE '%@googlemail.com'")
        if gmail_key(u["email"]) == key]
    if not twins:
        return None

    def weight(u):
        n = 0
        for sql, w in (("SELECT COUNT(*) FROM wm_desks WHERE user_id=?", 1000),
                       ("SELECT COUNT(*) FROM wm_clients WHERE user_id=?", 10),
                       ("SELECT COUNT(*) FROM holdings WHERE user_id=?", 1),
                       ("SELECT COUNT(*) FROM watchlist WHERE user_id=?", 1)):
            try:
                n += w * conn.execute(sql, (u["id"],)).fetchone()[0]
            except sqlite3.OperationalError:          # the wealth tables are made on first use
                pass
        return n
    return sorted(twins, key=lambda u: (-weight(u), u["id"]))[0]


def _issue_session(conn, email: str, now) -> tuple:
    """The account, and a session for it. Caller owns the transaction.

    Three ways in reach this — a link, a typed code, a provider that vouched
    for the address — and all three mean the same thing once they succeed:
    this reader owns this address. What follows must not differ between them,
    so it is written once.
    """
    user = _same_inbox(conn, email) or \
        conn.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
    if user is None:
        conn.execute(
            "INSERT INTO users(email,created_at,last_login_at,unsub_token) "
            "VALUES(?,?,?,?)",
            (email, _iso(now), _iso(now), secrets.token_urlsafe(24)))
        user = conn.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
    else:
        conn.execute("UPDATE users SET last_login_at=? WHERE id=?",
                     (_iso(now), user["id"]))

    session = secrets.token_urlsafe(32)
    conn.execute(
        "INSERT INTO sessions(token_hash,user_id,created_at,expires_at,last_seen) "
        "VALUES(?,?,?,?,?)",
        (_hash(session), user["id"], _iso(now),
         _iso(now + dt.timedelta(days=SESSION_TTL_DAYS)), _iso(now)))
    return session, user


def complete_login_code(email: str, code: str) -> dict:
    """Spend a typed code. Returns {"session", "user"} or {"error"}.

    Same row as the link, so whichever arrives first spends both.
    """
    addr = valid_email(email)
    digits = re.sub(r"\D", "", str(code or ""))
    if not addr or len(digits) != 6:
        return {"error": "Enter the six-digit code from your email."}

    conn = _connect()
    now = _now()
    # Every live code for this inbox, not the newest alone: with two sign-in
    # emails in the inbox the reader may open the first, and its code is
    # unexpired and unused. Refusing it also burned a try on the newer one.
    live = _inbox_tokens(conn, addr, "used_at IS NULL AND expires_at>? AND code_hash IS NOT NULL",
                         (_iso(now),))
    if not live:
        return {"error": "That code has expired or was already used. Ask for a new one."}

    def spend(rows):
        with conn:
            conn.executemany("UPDATE login_tokens SET used_at=? WHERE token_hash=? AND used_at IS NULL",
                             [(_iso(now), r["token_hash"]) for r in rows])

    # Count the attempt before judging it. A process that dies between the two
    # must not hand the next caller a free guess. One guess is counted against
    # every live code, so asking for more codes, or respelling the address,
    # never buys more guesses; and a code already at the limit is not judged,
    # even by a request that read it a moment before the limit was reached.
    judged = []
    with conn:
        for r in live:
            took = conn.execute(
                "UPDATE login_tokens SET attempts=attempts+1 WHERE token_hash=? "
                "AND attempts<? AND used_at IS NULL", (r["token_hash"], MAX_CODE_ATTEMPTS))
            if took.rowcount == 1:
                judged.append(r)
    if not judged:
        spend(live)
        return {"error": "Too many wrong codes. Ask for a new one."}

    want = _hash(digits)
    row = next((r for r in judged if secrets.compare_digest(str(r["code_hash"] or ""), want)), None)
    if row is None:
        spend([r for r in live if r["attempts"] + 1 >= MAX_CODE_ATTEMPTS])
        left = MAX_CODE_ATTEMPTS - (min(r["attempts"] for r in judged) + 1)
        if left <= 0:
            return {"error": "Too many wrong codes. Ask for a new one."}
        return {"error": "That code is not right. %d %s left."
                         % (left, "try" if left == 1 else "tries")}

    with conn:
        claimed = conn.execute(
            "UPDATE login_tokens SET used_at=? WHERE token_hash=? "
            "AND used_at IS NULL AND expires_at>?",
            (_iso(now), row["token_hash"], _iso(now)))
        if claimed.rowcount != 1:
            return {"error": "That code has already been used. Ask for a new one."}
        # The address the code was mailed to: that is the one proved owned.
        session, user = _issue_session(conn, row["email"], now)

    return {"session": session, "user": _user_dict(user)}


def complete_oauth_login(email: str) -> dict:
    """A session for an address a provider has just proved the reader owns.

    No token to spend: there was never one. The caller has already verified the
    provider's assertion, and this decides only that such an assertion is worth
    the same as a clicked link — which, for an address Google reports as
    verified, it is. The account is keyed on the address either way, so the
    same person signing in by code one day and by Google the next lands on one
    account rather than two.
    """
    addr = valid_email(email)
    if not addr:
        return {"error": "That sign-in did not return a usable email address."}
    conn = _connect()
    now = _now()
    with conn:
        session, user = _issue_session(conn, addr, now)
    return {"session": session, "user": _user_dict(user)}


def user_for_session(token: str):
    """The user behind a bearer token, or None."""
    if not token:
        return None
    conn = _connect()
    row = conn.execute(
        "SELECT u.* FROM sessions s JOIN users u ON u.id=s.user_id "
        "WHERE s.token_hash=? AND s.expires_at>?",
        (_hash(token), _iso(_now()))).fetchone()
    if row is None:
        return None
    try:
        with conn:
            conn.execute("UPDATE sessions SET last_seen=? WHERE token_hash=?",
                         (_iso(_now()), _hash(token)))
    except Exception:
        pass
    return _user_dict(row)


def logout(token: str) -> bool:
    if not token:
        return False
    conn = _connect()
    with conn:
        cur = conn.execute("DELETE FROM sessions WHERE token_hash=?", (_hash(token),))
    return cur.rowcount > 0


def _user_dict(row) -> dict:
    return {"id": row["id"], "email": row["email"], "created_at": row["created_at"],
            "digest_opt_in": bool(row["digest_opt_in"]),
            "unsub_token": row["unsub_token"]}


# ---------------------------------------------------------------------------
# Portfolios
# ---------------------------------------------------------------------------

def _clean_symbol(s) -> str:
    s = str(s or "").strip().upper().replace(".NS", "").replace(".BO", "")
    return s if re.match(r"^[A-Z0-9&.\-]{1,20}$", s) else ""


def save_holdings(user_id: int, rows: list) -> dict:
    """Replace the whole portfolio. Returns {"saved": n, "rejected": [...]}.

    Replace rather than merge: the UI shows a list and a Save button, and a
    merge would make a deleted row reappear — the single most alarming thing a
    portfolio screen can do.
    """
    good, rejected, priced = {}, [], {}
    for r in rows or []:
        if not isinstance(r, dict):
            continue
        sym = _clean_symbol(r.get("symbol"))
        try:
            qty = float(r.get("qty"))
        except (TypeError, ValueError):
            qty = None
        if not sym:
            rejected.append({"symbol": str(r.get("symbol"))[:20], "why": "unreadable symbol"})
            continue
        if qty is None or qty <= 0 or qty != qty:
            rejected.append({"symbol": sym, "why": "quantity must be a positive number"})
            continue
        avg = r.get("avg_price")
        try:
            avg = float(avg) if avg not in (None, "") else None
            if avg is not None and (avg <= 0 or avg != avg):
                avg = None
        except (TypeError, ValueError):
            avg = None
        day = str(r.get("buy_date") or "")[:10]
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
            day = None
        if avg is not None:
            cost = priced.setdefault(sym, [0.0, 0.0])
            cost[0] += qty * avg
            cost[1] += qty
        # The same scrip on two rows is one holding bought in two lots, so it
        # stays one line: the shares add up, the average is weighted by
        # quantity over the rows that gave one, and the earliest day stands.
        # (The later row used to replace the earlier: 10 + 5 saved as 5.)
        if sym in good:
            held, _, since = good[sym]
            qty += held
            cost = priced.get(sym)
            avg = round(cost[0] / cost[1], 4) if cost else None
            day = min(since, day) if since and day else (since or day)
        good[sym] = (qty, avg, day)
        if len(good) > MAX_HOLDINGS:
            rejected.append({"symbol": sym, "why": f"over the {MAX_HOLDINGS}-holding limit"})
            good.pop(sym)
            break

    now = _iso(_now())
    conn = _connect()
    with conn:
        conn.execute("DELETE FROM holdings WHERE user_id=?", (user_id,))
        conn.executemany(
            "INSERT INTO holdings(user_id,symbol,qty,avg_price,buy_date,updated_at) VALUES(?,?,?,?,?,?)",
            [(user_id, s, q, a, d, now) for s, (q, a, d) in good.items()])
    return {"saved": len(good), "rejected": rejected}


def get_holdings(user_id: int) -> list:
    conn = _connect()
    rows = conn.execute(
        "SELECT symbol,qty,avg_price,buy_date FROM holdings WHERE user_id=? ORDER BY symbol",
        (user_id,)).fetchall()
    return [{"symbol": r["symbol"], "qty": r["qty"], "avg_price": r["avg_price"],
             "buy_date": r["buy_date"]} for r in rows]


# ---------------------------------------------------------------------------
# The watchlist
#
# WHY IT IS NOT THE PORTFOLIO
# Holdings answer "what did my money do today". A watchlist answers "what am I
# thinking about buying" — which is most of what a screener is for, and the
# only list most readers will ever build. It lived in localStorage, so it died
# with a cleared browser and never followed anybody to their phone.
#
# WHY MERGE EXISTS ALONGSIDE REPLACE
# The portfolio replaces, because a merge would resurrect a row somebody
# deleted. The watchlist needs both. A reader saves six names signed out, then
# signs in: replacing in either direction throws away a list they built. So
# sign-in merges once, and every edit after that replaces, which is what makes
# a removal stick.
# ---------------------------------------------------------------------------

def _clean_symbols(symbols) -> tuple:
    """(kept, rejected) — deduped, order preserved, capped."""
    kept, seen, rejected = [], set(), []
    for raw in symbols or []:
        sym = _clean_symbol(raw)
        if not sym:
            rejected.append({"symbol": str(raw)[:20], "why": "unreadable symbol"})
            continue
        if sym in seen:
            continue
        if len(kept) >= MAX_WATCHLIST:
            rejected.append({"symbol": sym, "why": f"over the {MAX_WATCHLIST}-stock limit"})
            continue
        seen.add(sym)
        kept.append(sym)
    return kept, rejected


def get_watchlist(user_id: int) -> list:
    conn = _connect()
    rows = conn.execute(
        "SELECT symbol FROM watchlist WHERE user_id=? ORDER BY position",
        (user_id,)).fetchall()
    return [r["symbol"] for r in rows]


def save_watchlist(user_id: int, symbols) -> dict:
    """Replace the whole list. Returns {"saved", "rejected", "symbols"}.

    A symbol that was already there keeps its original added_at, so re-saving
    an unchanged list does not reorder it under the reader.
    """
    kept, rejected = _clean_symbols(symbols)
    conn = _connect()
    previous = {r["symbol"]: r["added_at"] for r in conn.execute(
        "SELECT symbol,added_at FROM watchlist WHERE user_id=?", (user_id,)).fetchall()}
    now = _iso(_now())
    with conn:
        conn.execute("DELETE FROM watchlist WHERE user_id=?", (user_id,))
        conn.executemany(
            "INSERT INTO watchlist(user_id,symbol,position,added_at) VALUES(?,?,?,?)",
            [(user_id, sym, i, previous.get(sym, now))
             for i, sym in enumerate(kept)])
    return {"saved": len(kept), "rejected": rejected,
            "symbols": get_watchlist(user_id)}


def merge_watchlist(user_id: int, symbols) -> dict:
    """Add these without removing anything. What sign-in calls, once.

    The account's own list comes first: it is the older one, and a reader who
    saved six names on a borrowed laptop should not see those six jump above
    the forty they have been following for months.
    """
    kept, rejected = _clean_symbols(symbols)
    existing = set(get_watchlist(user_id))
    room = MAX_WATCHLIST - len(existing)
    added, now = [], _now()
    for sym in kept:
        if sym in existing:
            continue
        if len(added) >= room:
            rejected.append({"symbol": sym, "why": f"over the {MAX_WATCHLIST}-stock limit"})
            continue
        added.append(sym)
    conn = _connect()
    with conn:
        tail = conn.execute(
            "SELECT COALESCE(MAX(position), -1) AS p FROM watchlist WHERE user_id=?",
            (user_id,)).fetchone()["p"]
        conn.executemany(
            "INSERT OR IGNORE INTO watchlist(user_id,symbol,position,added_at) VALUES(?,?,?,?)",
            [(user_id, sym, tail + 1 + i, _iso(now)) for i, sym in enumerate(added)])
    return {"added": len(added), "rejected": rejected,
            "symbols": get_watchlist(user_id)}


# ---------------------------------------------------------------------------
# Named watchlists
#
# The main list above is what the star on every stock page saves to, and what
# the daily email reads, so it keeps its own table. Everything else a reader
# builds — more lists, a name and an emoji for each, the price a stock was at
# when it went on a list — is one document per person, validated here field by
# field. Nothing in it is trusted as sent: it arrives from a browser.
# ---------------------------------------------------------------------------

LIST_COLORS = ("gold", "green", "blue", "rose", "violet", "slate")
_LIST_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,31}$")


def _clean_text(v, limit: int) -> str:
    # Control characters out, whitespace collapsed, then cut to length.
    text = "".join(ch for ch in str(v or "") if ch >= " " and ch != "\x7f")
    return " ".join(text.split())[:limit]


def _clean_added(raw, symbols) -> dict:
    """{SYMBOL: {"at": "2026-10-29", "px": 1234.5}} for symbols still listed."""
    out = {}
    if not isinstance(raw, dict):
        return out
    keep = set(symbols)
    for k, v in raw.items():
        sym = _clean_symbol(k)
        if sym not in keep or not isinstance(v, dict):
            continue
        at = str(v.get("at") or "")[:10]
        if not re.match(r"^\d{4}-\d{2}-\d{2}$", at):
            continue
        try:
            px = float(v.get("px"))
        except (TypeError, ValueError):
            px = None
        out[sym] = {"at": at, "px": round(px, 2) if px and 0 < px < 1e9 else None}
    return out


def _clean_meta(raw, default_name: str) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    color = raw.get("color") if raw.get("color") in LIST_COLORS else LIST_COLORS[0]
    return {"name": _clean_text(raw.get("name"), MAX_LIST_NAME) or default_name,
            "emoji": _clean_text(raw.get("emoji"), 8),
            "color": color}


def clean_watchlist_sets(doc) -> dict:
    """The whole document, validated. Returns {"main", "lists", "rejected"}."""
    doc = doc if isinstance(doc, dict) else {}
    rejected = []
    main_raw = doc.get("main") if isinstance(doc.get("main"), dict) else {}
    main = _clean_meta(main_raw, "My watchlist")
    main["added"] = _clean_added(main_raw.get("added"), [
        _clean_symbol(k) for k in (main_raw.get("added") or {})])
    lists, ids = [], set()
    for raw in doc.get("lists") if isinstance(doc.get("lists"), list) else []:
        if not isinstance(raw, dict):
            continue
        lid = str(raw.get("id") or "").strip().lower()
        if not _LIST_ID.match(lid) or lid in ids or lid == "main":
            rejected.append({"list": _clean_text(raw.get("name"), 40), "why": "unreadable id"})
            continue
        if len(lists) >= MAX_LISTS:
            rejected.append({"list": _clean_text(raw.get("name"), 40),
                             "why": f"over the {MAX_LISTS}-list limit"})
            continue
        kept, bad = _clean_symbols(raw.get("symbols"))
        rejected.extend(bad)
        meta = _clean_meta(raw, "Untitled list")
        created = str(raw.get("created") or "")[:10]
        lists.append({"id": lid, **meta, "symbols": kept,
                      "added": _clean_added(raw.get("added"), kept),
                      "created": created if re.match(r"^\d{4}-\d{2}-\d{2}$", created) else None})
        ids.add(lid)
    return {"main": main, "lists": lists, "rejected": rejected}


def get_watchlist_sets(user_id: int) -> dict:
    import json
    row = _connect().execute("SELECT doc, updated_at FROM watchlist_sets WHERE user_id=?",
                             (user_id,)).fetchone()
    if row is None:
        return {"main": _clean_meta({}, "My watchlist") | {"added": {}}, "lists": [],
                "updated_at": None}
    try:
        doc = json.loads(row["doc"])
    except ValueError:
        doc = {}
    clean = clean_watchlist_sets(doc)
    return {"main": clean["main"], "lists": clean["lists"], "updated_at": row["updated_at"]}


def save_watchlist_sets(user_id: int, doc) -> dict:
    """Replace the document. Returns the cleaned copy and anything refused."""
    import json
    clean = clean_watchlist_sets(doc)
    now = _iso(_now())
    body = json.dumps({"main": clean["main"], "lists": clean["lists"]},
                      ensure_ascii=False, separators=(",", ":"))
    conn = _connect()
    with conn:
        conn.execute(
            "INSERT INTO watchlist_sets(user_id,doc,updated_at) VALUES(?,?,?) "
            "ON CONFLICT(user_id) DO UPDATE SET doc=excluded.doc, updated_at=excluded.updated_at",
            (user_id, body, now))
    return {"main": clean["main"], "lists": clean["lists"],
            "rejected": clean["rejected"], "updated_at": now}


# ---------------------------------------------------------------------------
# Saved screens
# ---------------------------------------------------------------------------

MAX_SCREENS = 25
MAX_SCREEN_NAME = 60
MAX_SCREEN_QUERY = 2000


def _screen_dict(row) -> dict:
    return {"id": row["id"], "name": row["name"], "query": row["query"],
            "created_at": row["created_at"], "updated_at": row["updated_at"]}


def list_screens(user_id: int) -> list:
    conn = _connect()
    return [_screen_dict(r) for r in conn.execute(
        "SELECT * FROM saved_screens WHERE user_id=? ORDER BY updated_at DESC, id DESC",
        (user_id,)).fetchall()]


def save_screen(user_id: int, name, query) -> dict:
    """Save or update a screen by name. Raises ValueError with a sentence a
    reader can act on: empty, too long, or over the per-account limit."""
    name = " ".join(str(name or "").split())
    query = str(query or "").strip()
    if not name:
        raise ValueError("Give the screen a name.")
    if len(name) > MAX_SCREEN_NAME:
        raise ValueError(f"Keep the name under {MAX_SCREEN_NAME} characters.")
    if not query:
        raise ValueError("There is no query to save.")
    if len(query) > MAX_SCREEN_QUERY:
        raise ValueError(f"The query is over {MAX_SCREEN_QUERY} characters.")
    conn = _connect()
    # Microseconds, unlike the rest of this file: the list is ordered by it,
    # and a screen saved and then updated within one second would otherwise
    # tie with its neighbours and sort by insertion instead of by use.
    now = _now().isoformat()
    existing = conn.execute("SELECT id FROM saved_screens WHERE user_id=? AND name=?",
                            (user_id, name)).fetchone()
    if existing is None:
        count = conn.execute("SELECT COUNT(*) AS n FROM saved_screens WHERE user_id=?",
                             (user_id,)).fetchone()["n"]
        if count >= MAX_SCREENS:
            raise ValueError(f"You have {MAX_SCREENS} saved screens, so delete one to save another.")
    with conn:
        conn.execute(
            "INSERT INTO saved_screens(user_id,name,query,created_at,updated_at) VALUES(?,?,?,?,?) "
            "ON CONFLICT(user_id,name) DO UPDATE SET query=excluded.query, updated_at=excluded.updated_at",
            (user_id, name, query, now, now))
    row = conn.execute("SELECT * FROM saved_screens WHERE user_id=? AND name=?",
                       (user_id, name)).fetchone()
    return _screen_dict(row)


def delete_screen(user_id: int, screen_id: int) -> bool:
    conn = _connect()
    with conn:
        cur = conn.execute("DELETE FROM saved_screens WHERE user_id=? AND id=?",
                           (user_id, int(screen_id)))
    return cur.rowcount > 0


# ---------------------------------------------------------------------------
# The Pro waitlist
# ---------------------------------------------------------------------------

# The plan a person picked, by the price they were shown when they picked it.
# Until Nov 2026 the page offered "annual" (₹1,999 a year) and "monthly"
# (₹249 a month). It now offers "yearly" (₹15,000 a year) and "quarterly"
# (₹5,000 a quarter). The new prices get new ids rather than reusing the old
# ones, so the summary never adds a yes at ₹1,999 to a yes at ₹15,000: the
# whole point of the list is to learn which price people say yes to. The old
# ids are still accepted, for a page some browser has had open since.
WAITLIST_PLANS = ("yearly", "quarterly", "annual", "monthly")
PRO_PRICES = {"yearly": 15000, "quarterly": 5000, "annual": 1999, "monthly": 249}


def join_waitlist(email, source: str = "", plan: str = "", user_id=None) -> dict:
    """Add an address to the Pro waitlist. Joining twice is not an error and
    does not move anyone up or down; it returns already=True. The source and
    plan of the FIRST join are kept — that is the answer to "what made this
    person say yes", and a later click from another page does not change it."""
    addr = valid_email(email)
    if not addr:
        raise ValueError("That does not look like an email address.")
    src = "".join(ch for ch in str(source or "")[:40] if ch.isalnum() or ch in "-_") or None
    pl = plan if plan in WAITLIST_PLANS else None
    conn = _connect()
    with conn:
        cur = conn.execute(
            "INSERT OR IGNORE INTO pro_waitlist(email,user_id,source,plan,created_at) VALUES(?,?,?,?,?)",
            (addr, user_id, src, pl, _iso(_now())))
        if user_id is not None:
            conn.execute("UPDATE pro_waitlist SET user_id=? WHERE email=? AND user_id IS NULL",
                         (user_id, addr))
    return {"joined": True, "already": cur.rowcount == 0}


def on_waitlist(email) -> bool:
    addr = valid_email(email)
    if not addr:
        return False
    return _connect().execute("SELECT 1 FROM pro_waitlist WHERE email=?", (addr,)).fetchone() is not None


def waitlist_summary() -> dict:
    """For the owner: how many, from where, at which price, and who."""
    conn = _connect()
    rows = [dict(r) for r in conn.execute(
        "SELECT email, user_id, source, plan, created_at FROM pro_waitlist ORDER BY created_at")]
    for r in rows:
        r["source"] = r["source"] or "unknown"
        r["plan"] = r["plan"] or "unknown"
    by = lambda k: {v: sum(1 for r in rows if r[k] == v) for v in sorted({r[k] for r in rows})}
    return {"count": len(rows), "by_source": by("source"), "by_plan": by("plan"),
            "prices": PRO_PRICES, "people": rows}


# ---------------------------------------------------------------------------
# Risk profiles
# ---------------------------------------------------------------------------

def save_risk_profile(user_id: int, answers: dict, assessment: dict) -> dict:
    """Record an assessment. Never replaces an earlier one."""
    import json
    conn = _connect()
    with conn:
        cur = conn.execute(
            "INSERT INTO risk_profiles(user_id,answers,capacity,tolerance,score,band,assessed_at) "
            "VALUES(?,?,?,?,?,?,?)",
            (user_id, json.dumps(answers, sort_keys=True),
             float(assessment["capacity"]), float(assessment["tolerance"]),
             float(assessment["score"]), str(assessment["band"]),
             assessment["assessed_at"]))
    return {"id": cur.lastrowid}


def _profile_dict(row) -> dict:
    import json
    try:
        answers = json.loads(row["answers"])
    except Exception:                                         # pragma: no cover
        answers = {}
    return {"id": row["id"], "answers": answers, "capacity": row["capacity"],
            "tolerance": row["tolerance"], "score": row["score"],
            "band": row["band"], "assessed_at": row["assessed_at"]}


def latest_risk_profile(user_id: int):
    conn = _connect()
    row = conn.execute(
        "SELECT * FROM risk_profiles WHERE user_id=? ORDER BY id DESC LIMIT 1",
        (user_id,)).fetchone()
    return _profile_dict(row) if row else None


def risk_profile_history(user_id: int, limit: int = 20) -> list:
    """Newest first. What somebody answered a year ago is the record of why
    they were advised what they were advised a year ago."""
    conn = _connect()
    rows = conn.execute(
        "SELECT * FROM risk_profiles WHERE user_id=? ORDER BY id DESC LIMIT ?",
        (user_id, max(1, min(int(limit or 20), 100)))).fetchall()
    return [_profile_dict(r) for r in rows]


# ---------------------------------------------------------------------------
# The daily send
# ---------------------------------------------------------------------------

def set_digest_opt_in(user_id: int, on: bool) -> None:
    conn = _connect()
    with conn:
        conn.execute("UPDATE users SET digest_opt_in=? WHERE id=?",
                     (1 if on else 0, user_id))


def unsubscribe_by_token(token: str) -> bool:
    """One click, no login. Anything else and people press the spam button
    instead, which costs the sender's reputation rather than one subscriber."""
    if not token:
        return False
    conn = _connect()
    with conn:
        cur = conn.execute(
            "UPDATE users SET digest_opt_in=0 WHERE unsub_token=?", (token,))
    return cur.rowcount > 0


def digest_recipients(unsent_kind: str = None, unsent_date: str = None, limit: int = None,
                      pro_only: bool = False) -> list:
    """Everyone who has opted in AND actually holds something.

    `pro_only` keeps only accounts with a paid Pro period that has not run
    out (pro_billing.py). It is applied in SQL, before `limit`, for the same
    reason the unsent filter is.

    When `unsent_kind` and `unsent_date` are given, people already recorded as
    sent in `send_log` are filtered out in SQL *before* `limit`, so batch runs
    never starve subscribers past row `limit`.
    """
    conn = _connect()
    sql = (
        "SELECT u.id,u.email,u.unsub_token FROM users u "
        "WHERE u.digest_opt_in=1 AND EXISTS "
        "(SELECT 1 FROM holdings h WHERE h.user_id=u.id)"
    )
    args = []
    if unsent_kind and unsent_date:
        sql += (
            " AND NOT EXISTS (SELECT 1 FROM send_log s "
            "WHERE s.user_id=u.id AND s.kind=? AND s.ref_date=? AND s.ok=1)"
        )
        args.extend([unsent_kind, unsent_date])
    if pro_only:
        sql += (
            " AND EXISTS (SELECT 1 FROM pro_subscriptions p WHERE p.user_id=u.id "
            "AND p.status='active' AND p.current_period_end>=?)"
        )
        args.append(_now().date().isoformat())
    sql += " ORDER BY u.id"
    if limit is not None:
        sql += " LIMIT ?"
        args.append(max(1, int(limit)))
    rows = conn.execute(sql, args).fetchall()
    return [{"id": r["id"], "email": r["email"], "unsub_token": r["unsub_token"]}
            for r in rows]


def already_sent(user_id: int, kind: str, ref_date: str) -> bool:
    conn = _connect()
    row = conn.execute(
        "SELECT ok FROM send_log WHERE user_id=? AND kind=? AND ref_date=?",
        (user_id, kind, ref_date)).fetchone()
    return bool(row and row["ok"])


def record_send(user_id: int, kind: str, ref_date: str, ok: bool, detail: str = "") -> None:
    conn = _connect()
    with conn:
        conn.execute(
            "INSERT OR REPLACE INTO send_log(user_id,kind,ref_date,sent_at,ok,detail) "
            "VALUES(?,?,?,?,?,?)",
            (user_id, kind, ref_date, _iso(_now()), 1 if ok else 0, detail[:200]))


def stats() -> dict:
    """For /health and for answering "is anybody using this yet"."""
    try:
        conn = _connect()
        one = lambda q: conn.execute(q).fetchone()[0]              # noqa: E731
        return {
            "ok": True,
            "path": _state["path"],
            "users": one("SELECT COUNT(*) FROM users"),
            "with_holdings": one("SELECT COUNT(DISTINCT user_id) FROM holdings"),
            "with_watchlist": one("SELECT COUNT(DISTINCT user_id) FROM watchlist"),
            "risk_profiled": one("SELECT COUNT(DISTINCT user_id) FROM risk_profiles"),
            "opted_in": one("SELECT COUNT(*) FROM users WHERE digest_opt_in=1"),
            "sessions": one("SELECT COUNT(*) FROM sessions WHERE expires_at>'%s'"
                            % _iso(_now())),
        }
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}",
                "path": _state["path"]}


def purge_expired() -> dict:
    """Housekeeping. Dead sessions and spent login tokens are not evidence of
    anything and keeping them is a liability rather than an asset.

    Safe to run as often as wanted. A spent or expired sign-in from the last
    hour is kept, because start_login counts the hour's rows to limit how
    often one inbox is mailed: deleting them here would reopen that quota
    every time this ran."""
    conn = _connect()
    now = _iso(_now())
    hour_ago = _iso(_now() - dt.timedelta(hours=1))
    with conn:
        s = conn.execute("DELETE FROM sessions WHERE expires_at<=?", (now,)).rowcount
        t = conn.execute(
            "DELETE FROM login_tokens WHERE (expires_at<=? OR used_at IS NOT NULL) "
            "AND created_at<?", (now, hour_ago)).rowcount
    return {"sessions_removed": s, "login_tokens_removed": t}
