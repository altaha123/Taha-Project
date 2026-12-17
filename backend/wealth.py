"""
Wealth desk: a portfolio manager's book of clients.

WHO IT IS FOR
Somebody who looks after other people's money — a portfolio manager, an
adviser, the family member everybody hands their demat login to — and is
keeping it all in a spreadsheet. For every client they need to know what is
held, at what price it was RECOMMENDED and at what price the client actually
BOUGHT, what it is worth now, and — when the arrangement is a share of the
profits — what they have earned. This module is that spreadsheet, with the
arithmetic done properly and shown.

WHAT A DESK HOLDS
  desk         the manager: name, firm, registration, default fee terms
  clients      one row each: who, since when, risk, status, and their terms
  events       the ledger — buy, sell, deposit, withdrawal, dividend, split.
               Everything else (holdings, cash, profit, fees) is computed
               from it, so there is one record of what happened and no total
               that can drift away from it.
  recs         the manager's calls: buy/sell, the price, target, stop, why.
               A call can be booked for many clients at once; each client's
               fill keeps the recommended price beside the price they got.
  settlements  fees crystallised: the period, the profit level at the end
               of it, the amount billed and whether it has been paid. These
               are the anchors the high-water mark is measured from.
  prices       a hand-set price for anything without a live quote — an
               unlisted share, a fund, a bond.

THE PROFIT, ONE NUMBER, TWO WAYS
Cumulative profit since the client started is

    P = sale proceeds + market value of what is held − cost of every buy
        + dividends − charges

which is the same number as realised + unrealised + dividends − charges.
Deposits and withdrawals do not appear in it at all: money moving in or out
is not a gain or a loss. "Booked" profit is the same with the unrealised
part left out. A fee agreement chooses which of the two it is measured on.

CAPITAL, AND WHY CASH NEVER GOES NEGATIVE
Many managers record trades and never the money behind them. So a buy that
costs more than the cash on hand is treated as the client topping up exactly
the shortfall, that day. With deposits recorded this changes nothing; with
none, capital is simply the money the client had to put in, and returns,
the hurdle and the fixed fee all have something honest to be measured on.

THE FEE
For the period since the last settlement:

    new profit   = profit now − the high-water mark   (or − the profit at the
                   last settlement, when there is no high-water mark)
    fixed fee    = fixed % a year × capital × days invested / 365
    hurdle       = hurdle % a year × capital × days invested / 365
    above hurdle = new profit − fixed fee − hurdle     (hard hurdle)
                   new profit − fixed fee, if it clears the hurdle (soft)
    share        = share % × above hurdle, never below zero
    due          = fixed fee + share, plus GST if the desk charges it

The high-water mark is the highest profit level at any past settlement, and
never below zero — so a client who lost money pays no share of profits
until the loss is made back. That is the rule SEBI requires of registered
portfolio managers, and it is on by default.

Capital is time-weighted ("rupee-days"): a rupee invested for ten days of a
ninety-day quarter carries a ninth of the hurdle, not all of it.

WHAT IS NOT STORED
No PAN, no Aadhaar, no bank details, no demat login. A client is a name, an
optional email and phone, and their trades. The email matters only if the
manager chooses to show a client their own portfolio: that client signs in
with that address and sees it, read-only, and nobody else's.

Every statement is plain SQL against the accounts database, like advisors.py,
so the nightly backup already covers it.
"""
from __future__ import annotations

import contextlib
import csv
import datetime as dt
import json
import math
import re
import threading

import accounts

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))

# ---------------------------------------------------------------------------
# Limits and vocabulary
# ---------------------------------------------------------------------------

MAX_CLIENTS = 300
MAX_EVENTS = 3000          # per client
MAX_RECS = 500
MAX_IMPORT = 500           # rows in one paste
MAX_NOTE = 2000
MAX_TAGS = 8

COLORS = ("gold", "green", "blue", "rose", "violet", "slate")
RISKS = ("conservative", "moderate", "aggressive")
STATUSES = ("active", "paused", "closed")
PERIODS = ("monthly", "quarterly", "half-yearly", "yearly")
BASES = ("total", "realised")
HURDLES = ("hard", "soft")
EVENT_KINDS = ("buy", "sell", "deposit", "withdrawal", "dividend", "split")
SETTLE_STATUSES = ("due", "paid", "waived", "nil")

# Same-day order. Money arrives before it is spent, and leaves after the
# sale that raised it.
_ORDER = {"deposit": 0, "dividend": 1, "split": 2, "buy": 3, "sell": 3, "withdrawal": 4}

REGISTRATIONS = {
    "pms": {"label": "SEBI-registered Portfolio Manager", "short": "SEBI PMS",
            "pattern": r"^INP\d{9}$", "hint": "INP followed by nine digits"},
    "ria": {"label": "SEBI-registered Investment Adviser", "short": "SEBI RIA",
            "pattern": r"^INA\d{9}$", "hint": "INA followed by nine digits"},
    "ra": {"label": "SEBI-registered Research Analyst", "short": "SEBI RA",
           "pattern": r"^INH\d{9}$", "hint": "INH followed by nine digits"},
    "mfd": {"label": "AMFI-registered Mutual Fund Distributor", "short": "AMFI ARN",
            "pattern": r"^ARN-\d{1,7}$", "hint": "ARN- followed by its digits"},
    "none": {"label": "Not registered", "short": "", "pattern": None, "hint": ""},
}

DEFAULT_TERMS = {
    "share_pct": 20.0,       # % of profit
    "hurdle_pct": 0.0,       # % a year
    "hurdle_type": "hard",
    "hwm": True,
    "fixed_pct": 0.0,        # % a year of capital
    "fixed_amount": 0.0,     # flat ₹ fee per fixed_freq (e.g. ₹15,000 monthly)
    "fixed_freq": "monthly", # monthly | quarterly | half-yearly | yearly
    "basis": "total",        # total (booked + on paper) | realised (booked only)
    "gst_pct": 0.0,          # 18 when the manager is GST-registered
    "period": "quarterly",
}

DISCLAIMER = (
    "Your private book. Only you can see it, and a client sees only their own "
    "portfolio, and only if you switch that on. Prices are delayed daily closes from "
    "Yahoo Finance, or live from Dhan when it is connected; anything without a "
    "quote is valued at the price you set, or at cost. Fees are worked out from "
    "the terms you enter. Check them against your signed agreement before you bill."
)

FEE_NOTE = (
    "Under SEBI's rules a share of profits is a portfolio manager's fee, and it must "
    "be measured from a high-water mark. A registered investment adviser may charge "
    "only a fixed fee or a fee on assets under advice. Altaha does the arithmetic; "
    "whether an arrangement is allowed depends on your registration. Ask your "
    "compliance officer or lawyer if you are unsure."
)

SYMBOL_RE = re.compile(r"^[A-Z0-9&.\-:]{1,24}$")
_CODE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9\-_/]{0,15}$")
_PHONE_RE = re.compile(r"^[+0-9][0-9 \-]{6,18}$")
_GSTIN_RE = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")
_UPI_RE = re.compile(r"^[a-zA-Z0-9._\-]{2,64}@[a-zA-Z0-9]{2,32}$")
_CTRL = re.compile(r"[\u0000-\u001f\u007f]")

DEFAULT_BRANDING = {
    "tagline": "",
    "logo_url": "",
    "accent": "gold",
    "gstin": "",
    "state_code": "",
    "address": "",
    "sac_code": "997152",
    "invoice_prefix": "INV",
    "upi_id": "",
    "upi_name": "",
    "bank_note": "",
    "footer_note": "",
    "white_label": False,
}


def is_mf_symbol(sym: str) -> bool:
    """AMFI mutual fund holdings use MF:<scheme_code> (e.g. MF:122639)."""
    return bool(sym) and str(sym).upper().startswith("MF:")


# ---------------------------------------------------------------------------
# Storage
# ---------------------------------------------------------------------------

SCHEMA = """
CREATE TABLE IF NOT EXISTS wm_desks (
  user_id      INTEGER PRIMARY KEY,
  display_name TEXT NOT NULL,
  firm         TEXT,
  reg_kind     TEXT NOT NULL DEFAULT 'none',
  registration TEXT,
  terms        TEXT NOT NULL,          -- JSON, the defaults for a new client
  created_at   TEXT NOT NULL,
  updated_at   TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS wm_clients (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id    INTEGER NOT NULL,
  code       TEXT NOT NULL,
  name       TEXT NOT NULL,
  email      TEXT,
  phone      TEXT,
  city       TEXT,
  risk       TEXT NOT NULL DEFAULT 'moderate',
  status     TEXT NOT NULL DEFAULT 'active',
  color      TEXT NOT NULL DEFAULT 'gold',
  since      TEXT NOT NULL,
  terms      TEXT NOT NULL,            -- JSON
  tags       TEXT NOT NULL DEFAULT '[]',
  notes      TEXT,
  portal     INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  UNIQUE (user_id, code)
);
CREATE INDEX IF NOT EXISTS idx_wm_clients_user ON wm_clients(user_id);
CREATE INDEX IF NOT EXISTS idx_wm_clients_email ON wm_clients(email);
-- The ledger. qty is shares for a buy or sell and the factor for a split
-- (2 for a 1:1 bonus or a 2-for-1 split); amount is rupees for money moving.
CREATE TABLE IF NOT EXISTS wm_events (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id    INTEGER NOT NULL,
  client_id  INTEGER NOT NULL,
  kind       TEXT NOT NULL,
  symbol     TEXT,
  qty        REAL,
  price      REAL,
  amount     REAL,
  charges    REAL NOT NULL DEFAULT 0,
  rec_id     INTEGER,
  rec_price  REAL,
  on_date    TEXT NOT NULL,
  note       TEXT,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_wm_events_client ON wm_events(client_id, on_date, id);
CREATE INDEX IF NOT EXISTS idx_wm_events_user ON wm_events(user_id);
CREATE TABLE IF NOT EXISTS wm_recs (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id     INTEGER NOT NULL,
  symbol      TEXT NOT NULL,
  action      TEXT NOT NULL,            -- buy | sell
  price       REAL NOT NULL,
  target      REAL,
  stop        REAL,
  on_date     TEXT NOT NULL,
  horizon     TEXT,
  thesis      TEXT,
  status      TEXT NOT NULL DEFAULT 'open',
  closed_on   TEXT,
  close_price REAL,
  created_at  TEXT NOT NULL,
  updated_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_wm_recs_user ON wm_recs(user_id, on_date);
-- A fee crystallised. Both profit levels are kept, so a change of basis later
-- still has a high-water mark to measure from.
CREATE TABLE IF NOT EXISTS wm_settlements (
  id             INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id        INTEGER NOT NULL,
  client_id      INTEGER NOT NULL,
  period_start   TEXT NOT NULL,
  period_end     TEXT NOT NULL,
  level_total    REAL NOT NULL,
  level_realised REAL NOT NULL,
  computed       REAL NOT NULL,         -- what the terms said, GST included
  amount         REAL NOT NULL,         -- what was billed
  gst            REAL NOT NULL DEFAULT 0,
  status         TEXT NOT NULL,
  paid_on        TEXT,
  note           TEXT,
  detail         TEXT NOT NULL,         -- JSON: the working, as it stood
  created_at     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_wm_settle_client ON wm_settlements(client_id, period_end, id);
CREATE TABLE IF NOT EXISTS wm_research (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL,
  symbol TEXT NOT NULL,
  at TEXT NOT NULL,
  author TEXT NOT NULL,
  action TEXT NOT NULL,
  data TEXT NOT NULL,
  imported INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_wm_research ON wm_research(user_id,symbol,id);
CREATE TABLE IF NOT EXISTS wm_prices (
  user_id INTEGER NOT NULL,
  symbol  TEXT NOT NULL,
  price   REAL NOT NULL,
  as_of   TEXT NOT NULL,
  PRIMARY KEY (user_id, symbol)
);
"""

_local = threading.local()


@contextlib.contextmanager
def _tx_immediate(conn):
    """Acquire SQLite's write lock up front so concurrent double-clicks or
    partner edits cannot race between reading state and writing it."""
    if conn.in_transaction:
        yield
        return
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield
        conn.commit()
    except Exception:
        if conn.in_transaction:
            conn.rollback()
        raise


def _conn():
    """The accounts connection for this thread, with this module's tables.
    Applied per connection object, because accounts.reset_for_tests swaps it."""
    conn = accounts._connect()
    if getattr(_local, "ready", None) is not conn:
        conn.executescript(SCHEMA)
        # Strictly additive migrations: existing customer rows are never
        # dropped, rewritten or removed.
        for tbl, col, decl in (
            ("wm_clients", "goal", "TEXT"),
            ("wm_clients", "stock_limit_pct", "REAL"),
            ("wm_clients", "report_comment", "TEXT"),
            ("wm_clients", "gstin", "TEXT"),
            ("wm_clients", "state_code", "TEXT"),
            ("wm_clients", "portal_hidden", "INTEGER NOT NULL DEFAULT 0"),
            ("wm_clients", "portal_accepted", "INTEGER NOT NULL DEFAULT 0"),
            ("wm_desks", "branding", "TEXT"),
            # The name a browser gave one request to add entries, so the same
            # request arriving twice is written once (see add_events).
            ("wm_events", "idem_key", "TEXT"),
        ):
            try:
                with conn:
                    accounts._ensure_column(conn, tbl, col, decl)
            except Exception as e:
                if "duplicate column" not in str(e).lower():
                    raise
        _local.ready = conn
    return conn


def _now_iso() -> str:
    return accounts._iso(accounts._now())


def today() -> dt.date:
    return dt.datetime.now(IST).date()


def _date(raw, field="Date", allow_future=False, default=None) -> str:
    s = str(raw or "").strip()[:10]
    if not s:
        if default is not None:
            return default
        raise ValueError(f"{field}: give a date.")
    try:
        d = dt.date.fromisoformat(s)
    except ValueError:
        raise ValueError(f"{field}: {s!r} is not a date (use YYYY-MM-DD).")
    if d.year < 1990:
        raise ValueError(f"{field}: that is too far back.")
    if not allow_future and d > today():
        raise ValueError(f"{field}: {d.isoformat()} is in the future.")
    return d.isoformat()


def _d(s) -> dt.date:
    return dt.date.fromisoformat(str(s)[:10])


def _num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _pos(raw, field, hi, allow_none=False):
    if raw in (None, "") and allow_none:
        return None
    v = _num(str(raw).replace(",", "").replace("₹", "").strip() if isinstance(raw, str) else raw)
    if v is None or v <= 0:
        raise ValueError(f"{field}: give a number above zero.")
    if v > hi:
        raise ValueError(f"{field}: {v:,.0f} is more than this desk accepts.")
    return v


def _text(raw, limit: int, multiline: bool = False) -> str:
    s = str(raw or "")
    if multiline:
        s = s.replace("\r\n", "\n").replace("\r", "\n")
        s = re.sub(r"[\u0000-\u0009\u000b-\u001f\u007f]", " ", s)
        s = re.sub(r"\n{3,}", "\n\n", s)
        return "\n".join(re.sub(r"[ \t]+", " ", l).strip() for l in s.split("\n")).strip()[:limit]
    s = _CTRL.sub(" ", s).strip()
    return re.sub(r"[ \t]+", " ", s)[:limit]


def _r(v, n=2):
    return None if v is None else round(float(v), n)


def _jl(raw, fb):
    try:
        v = json.loads(raw) if raw else fb
    except ValueError:
        return fb
    return v if isinstance(v, type(fb)) else fb


def clean_symbol(raw) -> str:
    s = str(raw or "").strip().upper().replace(".NS", "").replace(".BO", "")
    if not SYMBOL_RE.match(s):
        raise ValueError(f"{raw!r} is not a symbol (letters, digits, & . - only).")
    return s


# ---------------------------------------------------------------------------
# Terms
# ---------------------------------------------------------------------------

def clean_terms(raw, base=None) -> dict:
    """Fee terms, field by field. Anything not given keeps the base value."""
    t = dict(base or DEFAULT_TERMS)
    raw = raw if isinstance(raw, dict) else {}

    def rng(key, lo, hi, label):
        if key not in raw:
            return
        v = _num(raw.get(key))
        if v is None or v < lo or v > hi:
            raise ValueError(f"{label} must be between {lo:g} and {hi:g}.")
        t[key] = round(v, 4)

    rng("share_pct", 0, 50, "Profit share")
    rng("hurdle_pct", 0, 30, "Hurdle")
    rng("fixed_pct", 0, 5, "Fixed fee (%)")
    rng("fixed_amount", 0, 100_000_000, "Fixed fee (₹)")
    rng("gst_pct", 0, 28, "GST")
    for key, allowed, label in (("hurdle_type", HURDLES, "Hurdle type"),
                                ("fixed_freq", PERIODS, "Fixed fee cycle"),
                                ("basis", BASES, "Basis"),
                                ("period", PERIODS, "Billing period")):
        if key in raw:
            v = str(raw.get(key) or "").strip().lower()
            if v not in allowed:
                raise ValueError(f"{label} must be one of: {', '.join(allowed)}.")
            t[key] = v
    if "hwm" in raw:
        t["hwm"] = bool(raw.get("hwm"))
    return t


def _pctx(v) -> str:
    return f"{v:g}%"


def terms_label(t: dict) -> str:
    parts = []
    if t.get("fixed_pct"):
        parts.append(f"{_pctx(t['fixed_pct'])} a year fixed")
    if t.get("fixed_amount"):
        freq = _FREQ_LABEL.get(t.get("fixed_freq") or "monthly", "month")
        parts.append(f"{_inr(t['fixed_amount'])}/{freq} fixed")
    if t.get("share_pct"):
        s = f"{_pctx(t['share_pct'])} of {'booked ' if t.get('basis') == 'realised' else ''}profit"
        if t.get("hurdle_pct"):
            s += f" over {_pctx(t['hurdle_pct'])}" + (" (soft)" if t.get("hurdle_type") == "soft" else "")
        parts.append(s)
    if not parts:
        return "No fee"
    if t.get("share_pct") and t.get("hwm"):
        parts.append("high-water mark")
    parts.append(t.get("period", "quarterly"))
    if t.get("gst_pct"):
        parts.append(f"+{_pctx(t['gst_pct'])} GST")
    return " · ".join(parts)


# ---------------------------------------------------------------------------
# The desk
# ---------------------------------------------------------------------------

def clean_branding(raw, base=None) -> dict:
    """Firm branding, GST invoice profile and UPI payment details."""
    b = dict(DEFAULT_BRANDING)
    if isinstance(base, dict):
        b.update({k: base[k] for k in DEFAULT_BRANDING if k in base})
    if not isinstance(raw, dict):
        return b
    if "tagline" in raw:
        b["tagline"] = _text(raw.get("tagline"), 120)
    if "logo_url" in raw:
        u = str(raw.get("logo_url") or "").strip()[:300]
        if u:
            if not u.lower().startswith("https://"):
                raise ValueError("Logo URL must begin with https://.")
            if any(c in u for c in ('"', "'", "<", ">", " ", "\n", "\r")):
                raise ValueError("Logo URL contains unsupported characters.")
        b["logo_url"] = u
    if "accent" in raw:
        ac = str(raw.get("accent") or "gold").strip().lower()
        if ac not in COLORS:
            raise ValueError(f"Accent must be one of: {', '.join(COLORS)}.")
        b["accent"] = ac
    if "gstin" in raw:
        g = str(raw.get("gstin") or "").strip().upper().replace(" ", "")
        if g and not _GSTIN_RE.match(g):
            raise ValueError("GSTIN: 15 characters (e.g. 27ABCDE1234F1Z5).")
        b["gstin"] = g
        if g and not raw.get("state_code"):
            b["state_code"] = g[:2]
    if "state_code" in raw:
        sc = str(raw.get("state_code") or "").strip()
        if sc and not re.match(r"^\d{2}$", sc):
            raise ValueError("State code: two digits (e.g. 27 for Maharashtra).")
        b["state_code"] = sc
    if "address" in raw:
        b["address"] = _text(raw.get("address"), 240, multiline=True)
    if "sac_code" in raw:
        sac = str(raw.get("sac_code") or "997152").strip()
        if sac and not re.match(r"^\d{6}$", sac):
            raise ValueError("SAC code: six digits (e.g. 997152 for PMS, 997159 for advisory).")
        b["sac_code"] = sac or "997152"
    if "invoice_prefix" in raw:
        pfx = re.sub(r"[^A-Za-z0-9\-/]", "", str(raw.get("invoice_prefix") or "INV").strip().upper())[:12]
        b["invoice_prefix"] = pfx or "INV"
    if "upi_id" in raw:
        upi = str(raw.get("upi_id") or "").strip()
        if upi and not _UPI_RE.match(upi):
            raise ValueError("UPI ID: should look like firmname@bank (e.g. rahmanwealth@icici).")
        b["upi_id"] = upi
    if "upi_name" in raw:
        b["upi_name"] = _text(raw.get("upi_name"), 60)
    if "bank_note" in raw:
        b["bank_note"] = _text(raw.get("bank_note"), 200)
    if "footer_note" in raw:
        b["footer_note"] = _text(raw.get("footer_note"), 240)
    if "white_label" in raw:
        b["white_label"] = bool(raw.get("white_label"))
    return b


def _desk_dict(row) -> dict:
    reg = REGISTRATIONS.get(row["reg_kind"]) or REGISTRATIONS["none"]
    terms = clean_terms(_jl(row["terms"], {}))
    branding = clean_branding(_jl(row["branding"], {}) if "branding" in row.keys() else {})
    out = {"display_name": row["display_name"], "firm": row["firm"] or "",
           "reg_kind": row["reg_kind"], "registration": row["registration"] or "",
           "reg_label": reg["label"], "reg_short": reg["short"],
           "terms": terms, "terms_label": terms_label(terms),
           "branding": branding,
           "created_at": row["created_at"], "notes": []}
    if row["reg_kind"] == "ria" and terms.get("share_pct"):
        out["notes"].append("SEBI's rules do not let a registered investment adviser charge "
                            "a share of profits. Check these default terms.")
    return out


def save_branding(user_id: int, payload: dict) -> dict:
    _require_desk(user_id)
    conn = _conn()
    cur = get_desk(user_id)
    branding = clean_branding(payload, base=(cur or {}).get("branding"))
    with conn:
        conn.execute("UPDATE wm_desks SET branding=?, updated_at=? WHERE user_id=?",
                     (json.dumps(branding), _now_iso(), user_id))
    return get_desk(user_id)


def get_desk(user_id: int):
    row = _conn().execute("SELECT * FROM wm_desks WHERE user_id=?", (user_id,)).fetchone()
    return _desk_dict(row) if row else None


def has_desk(user_id: int) -> bool:
    return _conn().execute("SELECT 1 FROM wm_desks WHERE user_id=?", (user_id,)).fetchone() is not None


def save_desk(user_id: int, payload: dict) -> dict:
    payload = payload if isinstance(payload, dict) else {}
    conn = _conn()
    row = conn.execute("SELECT * FROM wm_desks WHERE user_id=?", (user_id,)).fetchone()
    cur = _desk_dict(row) if row else None

    name = _text(payload.get("display_name", cur and cur["display_name"]), 60)
    if len(name) < 2:
        raise ValueError("Your name: at least two characters.")
    firm = _text(payload.get("firm", cur and cur["firm"]), 80)
    kind = str(payload.get("reg_kind", cur and cur["reg_kind"]) or "none").strip().lower()
    if kind not in REGISTRATIONS:
        raise ValueError("Registration: choose one of the kinds offered.")
    reg = str(payload.get("registration", cur and cur["registration"]) or "").strip().upper().replace(" ", "")
    spec = REGISTRATIONS[kind]
    if spec["pattern"]:
        if not re.match(spec["pattern"], reg):
            raise ValueError(f"Registration number: {spec['hint']}.")
    else:
        reg = ""
    terms = clean_terms(payload.get("terms"), base=(cur or {}).get("terms"))
    now = _now_iso()
    with conn:
        if row:
            conn.execute("UPDATE wm_desks SET display_name=?, firm=?, reg_kind=?, registration=?, "
                         "terms=?, updated_at=? WHERE user_id=?",
                         (name, firm, kind, reg, json.dumps(terms), now, user_id))
        else:
            conn.execute("INSERT INTO wm_desks(user_id, display_name, firm, reg_kind, registration, "
                         "terms, created_at, updated_at) VALUES(?,?,?,?,?,?,?,?)",
                         (user_id, name, firm, kind, reg, json.dumps(terms), now, now))
    return get_desk(user_id)


def delete_desk(user_id: int) -> dict:
    """Everything on this desk, gone. The client has a right to that, and so
    does the manager."""
    conn = _conn()
    counts = {}
    import wealth_share
    wealth_share._conn()
    with conn:
        for table in ("wm_events", "wm_settlements", "wm_recs", "wm_prices", "wm_research", "wm_clients", "wm_desks"):
            counts[table] = conn.execute(f"DELETE FROM {table} WHERE user_id=?", (user_id,)).rowcount
        # The desk's invoices and model portfolios go with it. wealth_billing
        # makes these tables on first use, so an older database may lack them.
        for table in ("wm_invoices", "wm_models"):
            try:
                counts[table] = conn.execute(f"DELETE FROM {table} WHERE user_id=?", (user_id,)).rowcount
            except Exception as e:
                if "no such table" not in str(e).lower():
                    raise
        wealth_share.forget_desk(conn, user_id)
    return counts


def _require_desk(user_id: int):
    if not has_desk(user_id):
        raise PermissionError("Set up your wealth desk first.")


# ---------------------------------------------------------------------------
# Clients
# ---------------------------------------------------------------------------

def _client_row(conn, user_id: int, client_id) -> dict:
    try:
        cid = int(client_id)
    except (TypeError, ValueError):
        raise LookupError("No such client.")
    row = conn.execute("SELECT * FROM wm_clients WHERE id=? AND user_id=?", (cid, user_id)).fetchone()
    if not row:
        raise LookupError("No such client.")
    return row


def _client_dict(row) -> dict:
    terms = clean_terms(_jl(row["terms"], {}))
    keys = row.keys()
    return {"id": row["id"], "code": row["code"], "name": row["name"],
            "email": row["email"] or "", "phone": row["phone"] or "", "city": row["city"] or "",
            "gstin": (row["gstin"] or "") if "gstin" in keys else "",
            "state_code": (row["state_code"] or "") if "state_code" in keys else "",
            "risk": row["risk"], "status": row["status"], "color": row["color"],
            "stock_limit_pct": row["stock_limit_pct"] if "stock_limit_pct" in keys else None,
            "report_comment": _jl(row["report_comment"], {}) if "report_comment" in keys else {},
            "since": row["since"], "terms": terms, "terms_label": terms_label(terms),
            "tags": _jl(row["tags"], []), "notes": row["notes"] or "",
            "portal": bool(row["portal"]),
            "portal_hidden": bool(row["portal_hidden"]) if "portal_hidden" in keys else False,
            "portal_accepted": bool(row["portal_accepted"]) if "portal_accepted" in keys else False,
            "goal": (_jl(row["goal"], {}) or None) if "goal" in keys else None,
            "created_at": row["created_at"]}


def _next_code(conn, user_id: int) -> str:
    n = conn.execute("SELECT COUNT(*) AS n FROM wm_clients WHERE user_id=?", (user_id,)).fetchone()["n"]
    while True:
        n += 1
        code = f"C-{n:03d}"
        if not conn.execute("SELECT 1 FROM wm_clients WHERE user_id=? AND code=?", (user_id, code)).fetchone():
            return code


def clean_goal(raw):
    """A target corpus and the date it is wanted by, or None for no goal."""
    if not isinstance(raw, dict) or raw.get("amount") in (None, "", 0, "0"):
        return None
    amount = _pos(raw.get("amount"), "Goal amount", 1e12)
    by = _date(raw.get("by"), "Goal date", allow_future=True)
    if _d(by).year > today().year + 60:
        raise ValueError("Goal date: that is too far ahead.")
    return {"name": _text(raw.get("name"), 40) or "Goal", "amount": round(amount, 2), "by": by}


def _clean_client(payload: dict, cur=None, default_terms=None) -> dict:
    payload = payload if isinstance(payload, dict) else {}
    cur = cur or {}
    out = {}
    name = _text(payload.get("name", cur.get("name")), 80)
    if len(name) < 2:
        raise ValueError("Client name: at least two characters.")
    out["name"] = name
    code = str(payload.get("code", cur.get("code")) or "").strip()
    if code and not _CODE_RE.match(code):
        raise ValueError("Client code: up to 16 letters, digits, - _ or /.")
    out["code"] = code
    email = payload.get("email", cur.get("email"))
    email = str(email or "").strip()
    if email:
        email = accounts.valid_email(email)
        if not email:
            raise ValueError("Email: that does not look like an email address.")
    out["email"] = email
    phone = str(payload.get("phone", cur.get("phone")) or "").strip()
    if phone and not _PHONE_RE.match(phone):
        raise ValueError("Phone: digits, spaces, - and a leading + only.")
    out["phone"] = phone
    out["city"] = _text(payload.get("city", cur.get("city")), 40)
    gstin = str(payload.get("gstin", cur.get("gstin")) or "").strip().upper().replace(" ", "")
    if gstin and not _GSTIN_RE.match(gstin):
        raise ValueError("Client GSTIN: 15 characters (e.g. 27ABCDE1234F1Z5).")
    out["gstin"] = gstin
    sc = str(payload.get("state_code", cur.get("state_code")) or "").strip()
    if gstin and not sc:
        sc = gstin[:2]
    if sc and not re.match(r"^\d{2}$", sc):
        raise ValueError("Client state code: two digits (e.g. 27).")
    out["state_code"] = sc
    for key, allowed, label, fb in (("risk", RISKS, "Risk profile", "moderate"),
                                    ("status", STATUSES, "Status", "active"),
                                    ("color", COLORS, "Colour", "gold")):
        v = str(payload.get(key, cur.get(key)) or fb).strip().lower()
        if v not in allowed:
            raise ValueError(f"{label} must be one of: {', '.join(allowed)}.")
        out[key] = v
    out["since"] = _date(payload.get("since", cur.get("since")), "Client since",
                         default=today().isoformat())
    tags = payload.get("tags", cur.get("tags")) or []
    if isinstance(tags, str):
        tags = [t for t in re.split(r"[,;]", tags)]
    if not isinstance(tags, list):
        raise ValueError("Tags: a list of short words.")
    clean = []
    for t in tags:
        t = _text(t, 24)
        if t and t.lower() not in [c.lower() for c in clean]:
            clean.append(t)
    out["tags"] = clean[:MAX_TAGS]
    out["notes"] = _text(payload.get("notes", cur.get("notes")), MAX_NOTE, multiline=True)
    limit = payload.get("stock_limit_pct", cur.get("stock_limit_pct"))
    out["stock_limit_pct"] = _pos(limit, "Single-stock limit", 100, allow_none=True)
    if out["stock_limit_pct"] is not None and round(out["stock_limit_pct"], 2) != out["stock_limit_pct"]:
        raise ValueError("Single-stock limit accepts up to two decimal places.")
    out["report_comment"] = cur.get("report_comment") or {}
    if "report_comment" in payload:
        comment = payload["report_comment"]
        if not isinstance(comment, str) or len(comment) > 360:
            raise ValueError("Use up to 360 characters for the client commentary.")
        text = _text(comment, 360)
        out["report_comment"] = {"text": text, "on": today().isoformat()} if text else {}
    out["portal"] = bool(payload.get("portal", cur.get("portal", False)))
    if out["portal"] and not out["email"]:
        raise ValueError("To show a client their portfolio, add the email address they sign in with.")
    base = cur.get("terms") or default_terms or DEFAULT_TERMS
    out["terms"] = clean_terms(payload.get("terms"), base=base) if "terms" in payload else clean_terms({}, base)
    out["goal"] = clean_goal(payload.get("goal")) if "goal" in payload else cur.get("goal")
    return out


def create_client(user_id: int, payload: dict) -> dict:
    _require_desk(user_id)
    conn = _conn()
    n = conn.execute("SELECT COUNT(*) AS n FROM wm_clients WHERE user_id=?", (user_id,)).fetchone()["n"]
    if n >= MAX_CLIENTS:
        raise ValueError(f"A desk holds up to {MAX_CLIENTS} clients.")
    desk = get_desk(user_id)
    c = _clean_client(payload, default_terms=desk["terms"])
    code = c["code"] or _next_code(conn, user_id)
    if conn.execute("SELECT 1 FROM wm_clients WHERE user_id=? AND code=?", (user_id, code)).fetchone():
        raise ValueError(f"Another client already has the code {code}.")
    now = _now_iso()
    with _tx_immediate(conn):
        cur = conn.execute(
            "INSERT INTO wm_clients(user_id, code, name, email, phone, city, gstin, state_code, risk, status, color, since, "
            "terms, tags, notes, portal, goal, stock_limit_pct, report_comment, created_at, updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (user_id, code, c["name"], c["email"] or None, c["phone"] or None, c["city"] or None,
             c["gstin"] or None, c["state_code"] or None,
             c["risk"], c["status"], c["color"], c["since"], json.dumps(c["terms"]),
             json.dumps(c["tags"]), c["notes"] or None, int(c["portal"]),
             json.dumps(c["goal"]) if c["goal"] else None, c["stock_limit_pct"],
             json.dumps(c["report_comment"]), now, now))
    return _client_dict(_client_row(conn, user_id, cur.lastrowid))


def update_client(user_id: int, client_id, payload: dict) -> dict:
    conn = _conn()
    with _tx_immediate(conn):
        row = _client_row(conn, user_id, client_id)
        cur = _client_dict(row)
        c = _clean_client(payload, cur=cur)
        code = c["code"] or cur["code"]
        clash = conn.execute("SELECT id FROM wm_clients WHERE user_id=? AND code=? AND id<>?",
                             (user_id, code, row["id"])).fetchone()
        if clash:
            raise ValueError(f"Another client already has the code {code}.")
        email_changed = (c["email"] or "").lower() != (cur.get("email") or "").lower()
        revoke = not c["portal"] or c["status"] == "closed"
        conn.execute(
            "UPDATE wm_clients SET code=?, name=?, email=?, phone=?, city=?, gstin=?, state_code=?, risk=?, status=?, color=?, "
            "since=?, terms=?, tags=?, notes=?, portal=?, goal=?, stock_limit_pct=?, report_comment=?, updated_at=?"
            + (", portal_accepted=0, portal_hidden=0" if email_changed else ", portal_accepted=0" if revoke else "")
            + " WHERE id=? AND user_id=?",
            (code, c["name"], c["email"] or None, c["phone"] or None, c["city"] or None,
             c["gstin"] or None, c["state_code"] or None, c["risk"],
             c["status"], c["color"], c["since"], json.dumps(c["terms"]), json.dumps(c["tags"]),
             c["notes"] or None, int(c["portal"]), json.dumps(c["goal"]) if c["goal"] else None,
             c["stock_limit_pct"], json.dumps(c["report_comment"]), _now_iso(), row["id"], user_id))
    return _client_dict(_client_row(conn, user_id, row["id"]))


def apply_terms_all(user_id: int, patch: dict) -> dict:
    """Change one or more fee terms for the desk's default and for EVERY
    client at once: the manager who charges on booked profit says so once,
    not client by client. Each client's other terms stay as they were; every
    set of terms is checked before any is written."""
    _require_desk(user_id)
    if not isinstance(patch, dict) or not patch:
        raise ValueError("Say which term to change.")
    unknown = sorted(set(patch) - set(DEFAULT_TERMS))
    if unknown:
        raise ValueError(f"{unknown[0]!r} is not a fee term.")
    conn = _conn()
    desk = get_desk(user_id)
    new_desk = clean_terms(patch, base=desk["terms"])
    rows = conn.execute("SELECT id, terms FROM wm_clients WHERE user_id=?", (user_id,)).fetchall()
    new = [(r["id"], clean_terms(patch, base=clean_terms(_jl(r["terms"], {})))) for r in rows]
    now = _now_iso()
    with conn:
        conn.execute("UPDATE wm_desks SET terms=?, updated_at=? WHERE user_id=?",
                     (json.dumps(new_desk), now, user_id))
        for cid, t in new:
            conn.execute("UPDATE wm_clients SET terms=?, updated_at=? WHERE id=? AND user_id=?",
                         (json.dumps(t), now, cid, user_id))
    return {"clients": len(new), "terms": new_desk, "terms_label": terms_label(new_desk)}


def delete_client(user_id: int, client_id) -> dict:
    conn = _conn()
    row = _client_row(conn, user_id, client_id)
    with conn:
        e = conn.execute("DELETE FROM wm_events WHERE client_id=? AND user_id=?", (row["id"], user_id)).rowcount
        s = conn.execute("DELETE FROM wm_settlements WHERE client_id=? AND user_id=?", (row["id"], user_id)).rowcount
        conn.execute("DELETE FROM wm_clients WHERE id=? AND user_id=?", (row["id"], user_id))
    return {"deleted": row["id"], "events": e, "settlements": s}


# ---------------------------------------------------------------------------
# The ledger
# ---------------------------------------------------------------------------

def _event_dict(row) -> dict:
    return {k: row[k] for k in ("id", "client_id", "kind", "symbol", "qty", "price", "amount",
                                "charges", "rec_id", "rec_price", "on_date", "note")}


def _events_for(conn, user_id: int, client_id: int) -> list:
    rows = conn.execute("SELECT * FROM wm_events WHERE user_id=? AND client_id=? ORDER BY on_date, id",
                        (user_id, client_id)).fetchall()
    return [_event_dict(r) for r in rows]


def clean_event(raw: dict) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    kind = str(raw.get("kind") or raw.get("side") or "").strip().lower()
    if kind not in EVENT_KINDS:
        raise ValueError(f"Kind must be one of: {', '.join(EVENT_KINDS)}.")
    ev = {"kind": kind, "symbol": None, "qty": None, "price": None, "amount": None,
          "charges": 0.0, "rec_id": None, "rec_price": None,
          "on_date": _date(raw.get("on_date") or raw.get("date"), "Date"),
          "note": _text(raw.get("note"), 200) or None}
    if kind in ("buy", "sell"):
        ev["symbol"] = clean_symbol(raw.get("symbol"))
        ev["qty"] = _pos(raw.get("qty"), "Quantity", 1e9)
        ev["price"] = _pos(raw.get("price"), "Price", 1e7)
        ch = _num(raw.get("charges")) if raw.get("charges") not in (None, "") else 0.0
        if ch is None or ch < 0 or ch > ev["qty"] * ev["price"]:
            raise ValueError("Charges: a number from zero up to the trade's value.")
        ev["charges"] = ch
        if raw.get("rec_price") not in (None, ""):
            ev["rec_price"] = _pos(raw.get("rec_price"), "Recommended price", 1e7)
        if raw.get("rec_id") not in (None, ""):
            try:
                ev["rec_id"] = int(raw.get("rec_id"))
            except (TypeError, ValueError):
                raise ValueError("That recommendation does not exist.")
    elif kind == "split":
        ev["symbol"] = clean_symbol(raw.get("symbol"))
        f = _pos(raw.get("qty") or raw.get("factor"), "Split factor", 1000)
        if abs(f - 1) < 1e-9:
            raise ValueError("Split factor: 1 changes nothing. A 1:1 bonus is 2, a 1-for-5 consolidation 0.2.")
        ev["qty"] = f
    else:
        ev["amount"] = _pos(raw.get("amount"), "Amount", 1e11)
    return ev


class State:
    """The ledger walked to a date: lots, cash, capital and every running total."""

    __slots__ = ("lots", "realised", "buys", "sells", "charges", "dividends", "deposits",
                 "withdrawals", "topups", "cash", "capital", "cap_points", "flows", "errors",
                 "sold", "last_date", "topup_events", "chunks")

    def __init__(self):
        self.lots = {}              # SYMBOL -> [[qty, cost_ps, date, rec_price, rec_id, event_id], ...]
        self.realised = {}          # SYMBOL -> rupees
        self.sold = {}              # SYMBOL -> {"qty", "proceeds", "cost"}
        self.buys = self.sells = self.charges = self.dividends = 0.0
        self.deposits = self.withdrawals = self.topups = 0.0
        self.cash = 0.0
        self.capital = 0.0
        self.cap_points = []        # [(date, capital from that date)]
        self.flows = []             # [(date, rupees)] the client's money: in < 0, out > 0
        self.errors = []
        self.last_date = None
        self.topup_events = []      # [(date, rupees)] shown in the ledger as automatic
        self.chunks = []            # [(SYMBOL, sold, bought, qty, cost, proceeds, sale's entry id)] each sale, lot by lot

    def qty(self, sym) -> float:
        return sum(l[0] for l in self.lots.get(sym, []))

    def open_cost(self) -> float:
        return sum(l[0] * l[1] for lots in self.lots.values() for l in lots)

    def _cap(self, d, delta):
        self.capital += delta
        # When a profitable client withdraws more than their original principal
        # while keeping positions/cash invested, raw net capital goes negative.
        # Floor the hurdle/fixed-fee capital series at the invested cost + cash
        # still at work so fees & hurdles never collapse to ₹0.
        eff = self.capital if self.capital >= 0 else max(self.capital, self.open_cost() + max(self.cash, 0.0))
        if self.cap_points and self.cap_points[-1][0] == d:
            self.cap_points[-1] = (d, eff)
        else:
            self.cap_points.append((d, eff))


_EPS = 1e-6


def _sort_key(e):
    return (e["on_date"], _ORDER.get(e["kind"], 9), e.get("id") or 0)


def replay(events, until=None, strict=False) -> State:
    """Walk the ledger. `until` (ISO date) stops after that day. With `strict`,
    the first impossible event (selling what is not held, taking out cash that
    is not there) raises ValueError naming it; otherwise it is recorded in
    state.errors and the walk carries on, so a book never fails to open."""
    st = State()
    for e in sorted(events, key=_sort_key):
        d = e["on_date"]
        if until and d > until:
            break
        st.last_date = d
        k = e["kind"]
        sym = e.get("symbol")
        if k == "deposit":
            st.cash += e["amount"]
            st.deposits += e["amount"]
            st._cap(d, e["amount"])
            st.flows.append((d, -e["amount"]))
        elif k == "withdrawal":
            amt = e["amount"]
            if amt > st.cash + 0.005:
                msg = f"Only ₹{st.cash:,.2f} was in cash on {d}; a withdrawal of ₹{amt:,.2f} cannot come out of it."
                if strict:
                    raise ValueError(msg)
                st.errors.append(msg)
            st.cash -= amt
            st.withdrawals += amt
            st._cap(d, -amt)
            st.flows.append((d, amt))
        elif k == "dividend":
            st.cash += e["amount"]
            st.dividends += e["amount"]
        elif k == "split":
            lots = st.lots.get(sym) or []
            if not lots:
                msg = f"{sym}: nothing was held on {d} to split."
                if strict:
                    raise ValueError(msg)
                st.errors.append(msg)
            f = e["qty"]
            for l in lots:
                l[0] *= f
                l[1] /= f
                if l[3]:
                    l[3] /= f
        elif k == "buy":
            cost = e["qty"] * e["price"]
            need = cost + (e.get("charges") or 0)
            if need > st.cash + _EPS:
                top = need - st.cash
                st.topups += top
                st.cash += top
                st._cap(d, top)
                st.flows.append((d, -top))
                st.topup_events.append((d, top))
            st.cash -= need
            st.buys += cost
            st.charges += e.get("charges") or 0
            # The last slot is the ledger entry the lot came from, so a price
            # can be corrected on the purchase that set it.
            st.lots.setdefault(sym, []).append(
                [e["qty"], e["price"], d, e.get("rec_price"), e.get("rec_id"), e.get("id")])
        elif k == "sell":
            held = st.qty(sym)
            q = e["qty"]
            if q > held + _EPS:
                msg = f"{sym}: {q:g} shares sold on {d}, but only {held:g} were held."
                if strict:
                    raise ValueError(msg)
                st.errors.append(msg)
                q = held
            proceeds = q * e["price"]
            left, cost_sold = q, 0.0
            lots = st.lots.get(sym, [])
            while left > _EPS and lots:
                lot = lots[0]
                take = min(lot[0], left)
                cost_sold += take * lot[1]
                st.chunks.append((sym, d, lot[2], take, take * lot[1], take * e["price"], e.get("id")))
                lot[0] -= take
                left -= take
                if lot[0] <= _EPS:
                    lots.pop(0)
            if not lots:
                st.lots.pop(sym, None)
            st.realised[sym] = st.realised.get(sym, 0.0) + proceeds - cost_sold
            s = st.sold.setdefault(sym, {"qty": 0.0, "proceeds": 0.0, "cost": 0.0})
            s["qty"] += q
            s["proceeds"] += proceeds
            s["cost"] += cost_sold
            st.sells += proceeds
            st.charges += e.get("charges") or 0
            st.cash += proceeds - (e.get("charges") or 0)
    return st


def validate_ledger(events) -> None:
    replay(events, strict=True)


def capital_days(st: State, start: str, end: str) -> float:
    """∫ capital dt over [start, end), in rupee-days. Capital is a step that
    changes on the days money moves; it is never counted below zero."""
    s, e = _d(start), _d(end)
    if e <= s:
        return 0.0
    level, total, cursor = 0.0, 0.0, s
    for d, cap in st.cap_points:
        dd = _d(d)
        if dd <= s:
            level = cap
            continue
        if dd >= e:
            break
        total += max(level, 0.0) * (dd - cursor).days
        cursor, level = dd, cap
    total += max(level, 0.0) * (e - cursor).days
    return total


# ---------------------------------------------------------------------------
# Returns
# ---------------------------------------------------------------------------

def xirr(flows) -> float | None:
    """Annualised money-weighted return of dated flows, as a fraction.
    Money in is negative, money out (and today's value) positive."""
    fl = [(_d(d), float(a)) for d, a in flows if abs(a) > 1e-9]
    if len(fl) < 2 or not any(a < 0 for _, a in fl) or not any(a > 0 for _, a in fl):
        return None
    t0 = min(d for d, _ in fl)
    ts = [((d - t0).days / 365.0, a) for d, a in fl]

    def npv(r):
        return sum(a / (1 + r) ** t for t, a in ts)

    lo, hi = -0.9999, 10.0
    f_lo, f_hi = npv(lo), npv(hi)
    if abs(f_lo) < 1e-12:
        return lo
    if abs(f_hi) < 1e-12:
        return hi
    # Short-window multibaggers can exceed +1,000% annualised; widen upper bound.
    if f_lo * f_hi > 0:
        for cand in (25.0, 100.0, 500.0, 2000.0, 10000.0):
            try:
                fc = npv(cand)
            except OverflowError:
                break
            if abs(fc) < 1e-12:
                return cand
            if f_lo * fc < 0:
                hi, f_hi = cand, fc
                break
        else:
            return None
    for _ in range(200):
        mid = (lo + hi) / 2
        f = npv(mid)
        if abs(f) < 1e-9 or (hi - lo) < 1e-9:
            return mid
        if f_lo * f < 0:
            hi, f_hi = mid, f
        else:
            lo, f_lo = mid, f
    return (lo + hi) / 2


# ---------------------------------------------------------------------------
# Billing periods
# ---------------------------------------------------------------------------

_PERIOD_MONTHS = {"monthly": 1, "quarterly": 3, "half-yearly": 6, "yearly": 12}
_FREQ_PER_YEAR = {"monthly": 12, "quarterly": 4, "half-yearly": 2, "yearly": 1}
_FREQ_LABEL = {"monthly": "month", "quarterly": "quarter", "half-yearly": "half-year", "yearly": "year"}


def _month_end(y, m) -> dt.date:
    if m == 12:
        return dt.date(y, 12, 31)
    return dt.date(y, m + 1, 1) - dt.timedelta(days=1)


def _is_month_end(d: dt.date) -> bool:
    return d == _month_end(d.year, d.month)


def _elapsed_flat_units(start: str, on: str, freq: str) -> float:
    """Billing units elapsed between `start` and `on` for a flat ₹ fixed fee.
    Exact calendar period boundaries (month-end to month-end, 1st to month-end,
    or same day-of-month) return exact period multiples so a ₹15,000/month fee
    accrues exactly ₹15,000 per full month; partial periods pro-rate by days/365."""
    s, e = _d(start), _d(on)
    days = (e - s).days
    if days <= 0:
        return 0.0
    per_year = _FREQ_PER_YEAR.get(freq, 12)
    step_months = _PERIOD_MONTHS.get(freq, 1)
    if _is_month_end(s) and _is_month_end(e):
        months = (e.year - s.year) * 12 + (e.month - s.month)
        if months > 0:
            return months / step_months
    if s.day == 1 and _is_month_end(e):
        months = (e.year - s.year) * 12 + (e.month - s.month) + 1
        if months > 0:
            return months / step_months
    if s.day == e.day and (e.year, e.month) > (s.year, s.month):
        months = (e.year - s.year) * 12 + (e.month - s.month)
        if months > 0:
            return months / step_months
    return days * per_year / 365


def next_due(period_start: str, period: str) -> str:
    """The first billing boundary after the period began. Quarters and halves
    end where India's financial year does (30 Jun, 30 Sep, 31 Dec, 31 Mar);
    a yearly agreement ends on 31 March."""
    s = _d(period_start)
    step = _PERIOD_MONTHS.get(period, 3)
    y, m = s.year, s.month
    while True:
        end = _month_end(y, m)
        # Months counted from April, so 3-, 6- and 12-month periods line up
        # with the financial year.
        fy_index = (m - 4) % 12 + 1
        if fy_index % step == 0 and end > s:
            return end.isoformat()
        m += 1
        if m > 12:
            m, y = 1, y + 1


def fy_of(d: dt.date) -> tuple:
    start = dt.date(d.year if d.month >= 4 else d.year - 1, 4, 1)
    return start, dt.date(start.year + 1, 3, 31)


def fy_label(d: dt.date) -> str:
    s, e = fy_of(d)
    return f"FY {s.year % 100:02d}-{e.year % 100:02d}"


# ---------------------------------------------------------------------------
# Prices
# ---------------------------------------------------------------------------

def price_at(quote: dict, on: str):
    """The close on or before a date, from a quote row's thirty-session history."""
    if not quote:
        return None
    dates, closes = quote.get("spark_dates") or [], quote.get("spark") or []
    best = None
    for d, c in zip(dates, closes):
        if d <= on and _num(c):
            best = float(c)
    return best


def _ledger_splits(events) -> dict:
    """{SYMBOL: [(date, factor), ...]}: the bonuses and splits the ledger records."""
    out = {}
    for e in events:
        if e.get("kind") == "split" and e.get("symbol") and _num(e.get("qty")):
            out.setdefault(e["symbol"], []).append((e["on_date"], float(e["qty"])))
    return out


def _as_traded(quote: dict, splits, on: str) -> float:
    """What a close from the quote's history is multiplied by to give the
    price that traded on `on`.

    The history is adjusted for bonuses and splits: after a 1:1 bonus every
    earlier close is halved. The ledger walked to an earlier day holds the
    shares as they were then, so that day's value needs the price as it was
    then: the adjusted close times every factor the ledger records after it.
    A factor is used only where the closes show no step of its own size on
    its day (so they are adjusted); where that cannot be told, or the closes
    do step, the close is left as it is."""
    f = 1.0
    if not splits or not quote:
        return f
    series = [(d, float(c)) for d, c in zip(quote.get("spark_dates") or [], quote.get("spark") or [])
              if _num(c) and float(c) > 0]
    for day, factor in splits:
        if day <= on or factor <= 0:
            continue
        before = [c for d, c in series if d < day]
        after = [c for d, c in series if d >= day]
        if not before or not after:
            continue
        step = after[0] / before[-1]
        if abs(math.log(step * factor)) < abs(math.log(step)):
            continue                          # the closes are the prices that traded
        f *= factor
    return f


def _manual_prices(conn, user_id: int) -> dict:
    return {r["symbol"]: {"price": r["price"], "as_of": r["as_of"]}
            for r in conn.execute("SELECT * FROM wm_prices WHERE user_id=?", (user_id,))}


def set_price(user_id: int, symbol, price) -> dict:
    _require_desk(user_id)
    sym = clean_symbol(symbol)
    conn = _conn()
    with conn:
        if price in (None, "", 0, "0"):
            conn.execute("DELETE FROM wm_prices WHERE user_id=? AND symbol=?", (user_id, sym))
            return {"symbol": sym, "price": None}
        p = _pos(price, "Price", 1e7)
        conn.execute("INSERT INTO wm_prices(user_id, symbol, price, as_of) VALUES(?,?,?,?) "
                     "ON CONFLICT(user_id, symbol) DO UPDATE SET price=excluded.price, as_of=excluded.as_of",
                     (user_id, sym, p, today().isoformat()))
    return {"symbol": sym, "price": p}


# ---------------------------------------------------------------------------
# Writing the ledger
# ---------------------------------------------------------------------------

def _rec_row(conn, user_id, rec_id):
    if rec_id is None:
        return None
    r = conn.execute("SELECT * FROM wm_recs WHERE id=? AND user_id=?", (rec_id, user_id)).fetchone()
    if not r:
        raise ValueError("That recommendation does not exist.")
    return r


_IDEM_RE = re.compile(r"^[A-Za-z0-9._:\-]{8,64}$")


def add_events(user_id: int, client_id, raws: list, idem_key=None) -> dict:
    """Add one or many events to a client's ledger. All or nothing: the whole
    ledger is replayed with them first, so a sale of shares that were never
    bought is refused with the reason, and nothing is half-written.

    `idem_key` is the caller's name for this one request (8-64 letters,
    digits, . _ : -). A request that arrives again under a name this client's
    ledger already holds writes nothing and answers with the first one's
    entries: a retry after a dropped connection must not double a trade."""
    if not isinstance(raws, list) or not raws:
        raise ValueError("Send at least one entry.")
    if len(raws) > MAX_IMPORT:
        raise ValueError(f"At most {MAX_IMPORT} entries at a time.")
    key = str(idem_key).strip() if idem_key not in (None, "") else None
    if key is not None and not _IDEM_RE.match(key):
        raise ValueError("This request has no usable reference. Reload the page and try again.")
    conn = _conn()
    row = _client_row(conn, user_id, client_id)
    new = []
    for i, raw in enumerate(raws):
        try:
            ev = clean_event(raw)
        except ValueError as e:
            raise ValueError(f"Entry {i + 1}: {e}" if len(raws) > 1 else str(e))
        rec = _rec_row(conn, user_id, ev["rec_id"])
        if rec is not None:
            if rec["symbol"] != ev["symbol"]:
                raise ValueError(f"That recommendation is for {rec['symbol']}, not {ev['symbol']}.")
            if ev["rec_price"] is None:
                ev["rec_price"] = rec["price"]
        new.append(ev)
    now = _now_iso()
    ids = []
    # One write lock from reading the ledger to writing it. The ledger used to
    # be read and checked before the lock was taken, so two requests at once
    # could each pass against the same ledger and both be written.
    with _tx_immediate(conn):
        if key:
            seen = [r["id"] for r in conn.execute(
                "SELECT id FROM wm_events WHERE user_id=? AND client_id=? AND idem_key=? ORDER BY id",
                (user_id, row["id"], key))]
            if seen:
                return {"ids": seen, "added": 0, "warning": None, "duplicate": True}
        have = _events_for(conn, user_id, row["id"])
        if len(have) + len(new) > MAX_EVENTS:
            raise ValueError(f"A client's ledger holds up to {MAX_EVENTS} entries.")
        validate_ledger(have + [dict(ev, id=10 ** 12 + i) for i, ev in enumerate(new)])
        for ev in new:
            cur = conn.execute(
                "INSERT INTO wm_events(user_id, client_id, kind, symbol, qty, price, amount, charges, "
                "rec_id, rec_price, on_date, note, created_at, idem_key) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (user_id, row["id"], ev["kind"], ev["symbol"], ev["qty"], ev["price"], ev["amount"],
                 ev["charges"], ev["rec_id"], ev["rec_price"], ev["on_date"], ev["note"], now, key))
            ids.append(cur.lastrowid)
    settled = conn.execute("SELECT MAX(period_end) AS m FROM wm_settlements WHERE client_id=? AND user_id=?",
                           (row["id"], user_id)).fetchone()["m"]
    warn = None
    if settled and any(ev["on_date"] <= settled for ev in new):
        warn = (f"This is dated on or before {settled}, a period you have already settled. "
                "The settled amount stays as billed; the next period picks up the difference.")
    return {"ids": ids, "added": len(ids), "warning": warn}


def delete_event(user_id: int, client_id, event_id) -> dict:
    conn = _conn()
    row = _client_row(conn, user_id, client_id)
    try:
        eid = int(event_id)
    except (TypeError, ValueError):
        raise LookupError("No such entry.")
    have = _events_for(conn, user_id, row["id"])
    if not any(e["id"] == eid for e in have):
        raise LookupError("No such entry.")
    try:
        validate_ledger([e for e in have if e["id"] != eid])
    except ValueError as e:
        raise ValueError(f"Removing it would break a later entry: {e}")
    with conn:
        conn.execute("DELETE FROM wm_events WHERE id=? AND user_id=? AND client_id=?", (eid, user_id, row["id"]))
    return {"deleted": eid}


# ---------------------------------------------------------------------------
# Editing the ledger
#
# A buying price typed wrong, a quantity off by one, a recommended price never
# entered: each is corrected on the entry that holds it, and the whole ledger
# is replayed with the change before anything is written, exactly as a new
# entry is. Edits arrive together and land together, or not at all.
# ---------------------------------------------------------------------------

_EDITABLE = ("kind", "symbol", "qty", "price", "amount", "charges", "rec_id", "rec_price", "on_date", "note")
_TEMP_ID = 10 ** 12


def _clean_edit(conn, user_id, cur: dict, patch: dict) -> dict:
    """The entry `cur` with the fields in `patch` replaced, cleaned as a new
    entry would be. A recommendation linked by the edit lends its price only
    when no recommended price was given with it."""
    merged = {k: cur.get(k) for k in _EDITABLE}
    for k in _EDITABLE:
        if k in patch:
            merged[k] = patch[k]
    if merged.get("kind") == "split" and "factor" in patch:
        merged["qty"] = patch["factor"]
    ev = clean_event(merged)
    rec = _rec_row(conn, user_id, ev["rec_id"])
    if rec is not None:
        if rec["symbol"] != ev["symbol"]:
            raise ValueError(f"That recommendation is for {rec['symbol']}, not {ev['symbol']}.")
        if ev["rec_price"] is None and "rec_price" not in patch:
            ev["rec_price"] = rec["price"]
    ev["id"] = cur["id"]
    return ev


def _write_events(conn, user_id, client_id, final: list, before: list) -> dict:
    """Bring the stored ledger to `final`: insert the entries with a temporary
    id, update the ones that changed. The caller holds the transaction."""
    old = {e["id"]: e for e in before}
    now = _now_iso()
    ids, changed = [], 0
    for ev in final:
        if ev["id"] >= _TEMP_ID:
            cur = conn.execute(
                "INSERT INTO wm_events(user_id, client_id, kind, symbol, qty, price, amount, charges, "
                "rec_id, rec_price, on_date, note, created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (user_id, client_id, ev["kind"], ev["symbol"], ev["qty"], ev["price"], ev["amount"],
                 ev["charges"] or 0.0, ev["rec_id"], ev["rec_price"], ev["on_date"], ev["note"], now))
            ids.append(cur.lastrowid)
            continue
        was = old.get(ev["id"])
        if was is None or all(was.get(k) == ev.get(k) for k in _EDITABLE):
            continue
        conn.execute(
            "UPDATE wm_events SET kind=?, symbol=?, qty=?, price=?, amount=?, charges=?, rec_id=?, rec_price=?, "
            "on_date=?, note=? WHERE id=? AND user_id=? AND client_id=?",
            (ev["kind"], ev["symbol"], ev["qty"], ev["price"], ev["amount"], ev["charges"] or 0.0, ev["rec_id"],
             ev["rec_price"], ev["on_date"], ev["note"], ev["id"], user_id, client_id))
        changed += 1
    return {"ids": ids, "changed": changed}


def _settled_warning(conn, user_id, client_id, dates) -> str | None:
    settled = conn.execute("SELECT MAX(period_end) AS m FROM wm_settlements WHERE client_id=? AND user_id=?",
                           (client_id, user_id)).fetchone()["m"]
    if settled and any(d and d <= settled for d in dates):
        return (f"This changes {settled} or earlier, a period you have already settled. "
                "The settled amount stays as billed; the next period picks up the difference.")
    return None


def update_events(user_id: int, client_id, edits: list) -> dict:
    """Correct one or many ledger entries: [{id, field: value, ...}, ...]."""
    if not isinstance(edits, list) or not edits:
        raise ValueError("Send at least one change.")
    if len(edits) > MAX_IMPORT:
        raise ValueError(f"At most {MAX_IMPORT} changes at a time.")
    conn = _conn()
    row = _client_row(conn, user_id, client_id)
    have = _events_for(conn, user_id, row["id"])
    by_id = {e["id"]: e for e in have}
    repl = {}
    for i, ed in enumerate(edits):
        ed = ed if isinstance(ed, dict) else {}
        try:
            eid = int(ed.get("id"))
        except (TypeError, ValueError):
            raise LookupError("No such entry.")
        if eid not in by_id:
            raise LookupError("No such entry.")
        try:
            repl[eid] = _clean_edit(conn, user_id, repl.get(eid) or by_id[eid], ed)
        except ValueError as e:
            raise ValueError(f"Change {i + 1}: {e}" if len(edits) > 1 else str(e))
    final = [repl.get(e["id"], e) for e in have]
    try:
        validate_ledger(final)
    except ValueError as e:
        raise ValueError(f"That change would break the ledger: {e}")
    dates = [by_id[i]["on_date"] for i in repl] + [r["on_date"] for r in repl.values()]
    with conn:
        out = _write_events(conn, user_id, row["id"], final, have)
    return {"changed": out["changed"], "warning": _settled_warning(conn, user_id, row["id"], dates)}


def _scale_edits(events: list, symbol: str, avg=None, rec=None, rec_clear=False) -> dict:
    """{event_id: {"price"?, "rec_price"?}} that make the shares of `symbol`
    still held cost `avg` each on average, and carry `rec` as their
    recommended price — both in today's terms, after any bonus or split.

    The buying price is corrected on every purchase the holding still draws
    on, scaled by one factor, so their proportions stay as recorded. A
    purchase partly sold already is corrected too: if its price was wrong,
    so was the profit booked on the part that was sold, and that is re-measured.
    """
    st = replay(events)
    lots = st.lots.get(symbol) or []
    if not lots:
        raise LookupError(f"No {symbol} is held.")
    q = sum(l[0] for l in lots)
    cost = sum(l[0] * l[1] for l in lots)
    if q <= _EPS or cost <= 0:
        raise ValueError(f"{symbol} has no buying price to correct.")
    by_id = {e["id"]: e for e in events}
    out = {}
    k = (avg / (cost / q)) if avg is not None else None
    for l in lots:
        eid = l[5]
        ev = by_id.get(eid)
        if ev is None or ev["kind"] != "buy":
            continue
        ch = out.setdefault(eid, {})
        if k is not None:
            ch["price"] = round(ev["price"] * k, 6)
        if rec is not None or rec_clear:
            # A split since the purchase divided the lot's price; the
            # recommended price on the purchase is in its own day's terms.
            f = ev["price"] / l[1] if l[1] else 1.0
            ch["rec_price"] = None if rec_clear else round(rec * f, 6)
    return out


def _apply_scale(trial: list, edits: dict) -> None:
    for e in trial:
        ch = edits.get(e["id"])
        if ch:
            e.update(ch)


def set_holding(user_id: int, client_id, symbol, avg=None, rec_price=None) -> dict:
    """Correct a holding's average buying price and/or its recommended price."""
    sym = clean_symbol(symbol)
    a = _pos(avg, "Average buying price", 1e7, allow_none=True)
    rec_clear = rec_price == "" or rec_price == 0 or rec_price == "0"
    r = None if rec_clear else _pos(rec_price, "Recommended price", 1e7, allow_none=True)
    if a is None and r is None and not rec_clear:
        raise ValueError("Give a buying price, a recommended price, or both.")
    conn = _conn()
    row = _client_row(conn, user_id, client_id)
    have = _events_for(conn, user_id, row["id"])
    edits = _scale_edits(have, sym, a, r, rec_clear=rec_clear and rec_price is not None)
    final = [dict(e) for e in have]
    _apply_scale(final, edits)
    validate_ledger(final)
    with conn:
        out = _write_events(conn, user_id, row["id"], final, have)
    dates = [e["on_date"] for e in have if e["id"] in edits]
    return {"changed": out["changed"], "symbol": sym,
            "warning": _settled_warning(conn, user_id, row["id"], dates)}


# ---------------------------------------------------------------------------
# A broker's holdings statement
#
# The file is read in the browser (statement-import.js): a statement carries
# the client's name, client code and often a phone number, and none of that
# needs to leave the page. What arrives here is one row per holding — symbol,
# quantity, average buying price, the statement's closing price — and the
# date the statement is "as on".
#
# Two ways to take it in:
#   add   every row is a purchase. For a client being brought onto the desk.
#   sync  bring the book to match the statement, holding by holding:
#           new     held there, not here          buy it
#           more    more shares there             buy the difference, at the
#                                                 price that makes the averages
#                                                 agree
#           fewer   fewer shares there            sell the difference at the
#                                                 statement's closing price
#           price   same shares, different price  correct the buying price
#           same    nothing to do
#           gone    held here, not there          sell it at today's price
# Every proposal is shown before anything is written, any can be left out,
# and the ones taken are written in one transaction.
# ---------------------------------------------------------------------------

PRICE_TOLERANCE = 0.0025      # 0.25%: a broker rounds its average to the paisa


def _clean_rows(rows) -> list:
    if not isinstance(rows, list) or not rows:
        raise ValueError("The statement has no holdings in it.")
    if len(rows) > MAX_IMPORT:
        raise ValueError(f"At most {MAX_IMPORT} holdings at a time.")
    merged = {}
    order = []
    for i, r in enumerate(rows):
        r = r if isinstance(r, dict) else {}
        try:
            sym = clean_symbol(r.get("symbol"))
            q = _pos(r.get("qty"), "Quantity", 1e9)
            a = _pos(r.get("avg"), "Average buying price", 1e7, allow_none=True)
            c = _pos(r.get("close"), "Closing price", 1e7, allow_none=True)
            rp = _pos(r.get("rec_price"), "Recommended price", 1e7, allow_none=True)
        except ValueError as e:
            raise ValueError(f"Row {i + 1} ({r.get('symbol') or '?'}): {e}")
        if sym not in merged:
            merged[sym] = {"symbol": sym, "qty": 0.0, "cost": 0.0, "priced": 0.0, "close": c, "rec_price": rp}
            order.append(sym)
        m = merged[sym]
        # The same company listed twice (an NSE and a BSE line, two demat
        # accounts) is one holding: quantities add, averages weight.
        m["qty"] += q
        if a is not None:
            m["cost"] += q * a
            m["priced"] += q
        m["close"] = m["close"] or c
        m["rec_price"] = m["rec_price"] or rp
    out = []
    for sym in order:
        m = merged[sym]
        out.append({"symbol": sym, "qty": m["qty"],
                    "avg": (m["cost"] / m["priced"]) if m["priced"] > _EPS else None,
                    "close": m["close"], "rec_price": m["rec_price"]})
    return out


def _r2(v):
    return None if v is None else round(v, 2)


def statement_plan(user_id: int, client_id, payload: dict, quotes: dict = None) -> dict:
    """What taking this statement in would do, holding by holding. Nothing is
    written. `quotes` prices a holding the statement no longer lists."""
    payload = payload if isinstance(payload, dict) else {}
    mode = str(payload.get("mode") or "sync").lower()
    if mode not in ("sync", "add"):
        raise ValueError("Mode must be sync or add.")
    rows = _clean_rows(payload.get("rows"))
    as_of = _date(payload.get("as_of"), "Statement date", default=today().isoformat())
    buy_on = _date(payload.get("buy_date"), "Bought on", default=as_of)
    prices = payload.get("prices") if isinstance(payload.get("prices"), dict) else {}
    conn = _conn()
    row = _client_row(conn, user_id, client_id)
    have_events = _events_for(conn, user_id, row["id"])
    st = replay(have_events)
    held = {}
    for sym, lots in st.lots.items():
        q = sum(l[0] for l in lots)
        if q > _EPS:
            held[sym] = {"qty": q, "cost": sum(l[0] * l[1] for l in lots)}
    items = []

    def buy(sym, q, p, rec):
        return {"kind": "buy", "symbol": sym, "qty": round(q, 6), "price": round(p, 6), "on_date": buy_on,
                "rec_price": rec, "note": "From the holdings statement"}

    def sell(sym, q, p):
        return {"kind": "sell", "symbol": sym, "qty": round(q, 6), "price": round(p, 6), "on_date": as_of,
                "note": "Not in the holdings statement" if sym not in want_syms else "From the holdings statement"}

    def live(sym):
        given = _num(prices.get(sym)) if sym in prices else None
        if given and given > 0:
            return given, "you"
        q = (quotes or {}).get(sym) or {}
        p = _num(q.get("ltp"))
        return (p, "today’s price") if p else (None, None)

    want_syms = {r["symbol"] for r in rows}
    for w in rows:
        sym, h = w["symbol"], held.get(w["symbol"])
        item = {"symbol": sym, "want": {"qty": w["qty"], "avg": _r2(w["avg"]), "close": w["close"]},
                "have": {"qty": round(h["qty"], 6), "avg": _r2(h["cost"] / h["qty"])} if h else None,
                "ops": [], "fix_avg": None, "include": True, "note": ""}
        if mode == "add" or not h:
            if w["avg"] is None:
                item.update(status="error", include=False, note="No buying price in the statement for this row.")
            else:
                item.update(status="new" if not h else "add")
                item["ops"].append(buy(sym, w["qty"], w["avg"], w["rec_price"]))
            items.append(item)
            continue
        dq = w["qty"] - h["qty"]
        target = w["avg"] if w["avg"] is not None else h["cost"] / h["qty"]
        if dq > _EPS:
            implied = (w["qty"] * target - h["cost"]) / dq
            ok = implied > 0 and (not w["close"] or w["close"] / 5 <= implied <= w["close"] * 5)
            p = implied if ok else target
            item["ops"].append(buy(sym, dq, p, w["rec_price"]))
            item["status"] = "more"
            if not ok:
                item["fix_avg"] = target
                item["note"] = "The averages could not be matched by one purchase; the buying price is corrected after it."
        elif dq < -_EPS:
            p, src = (w["close"], "the statement’s closing price") if w["close"] else live(sym)
            if not p:
                item.update(status="fewer", include=False, needs_price=True,
                            note="No price to sell at. Enter the price the shares were sold for.")
            else:
                item["ops"].append(sell(sym, -dq, p))
                item["status"] = "fewer"
                item["sell_price_from"] = src
                # FIFO takes the oldest shares; the broker's average for what
                # is left may differ, and the statement is what the client sees.
                trial = have_events + [dict(clean_event(item["ops"][0]), id=_TEMP_ID)]
                t = replay(trial)
                lots = t.lots.get(sym) or []
                tq = sum(l[0] for l in lots)
                if tq > _EPS and w["avg"] is not None:
                    left = sum(l[0] * l[1] for l in lots) / tq
                    if abs(left - w["avg"]) / w["avg"] > PRICE_TOLERANCE:
                        item["fix_avg"] = w["avg"]
                        item["note"] = (f"After the sale the shares left average ₹{left:,.2f} here; "
                                        "the buying price is corrected to the statement’s.")
        else:
            cur = h["cost"] / h["qty"]
            if w["avg"] is not None and abs(cur - w["avg"]) / w["avg"] > PRICE_TOLERANCE:
                item["status"] = "price"
                item["fix_avg"] = w["avg"]
            else:
                item["status"] = "same"
                item["include"] = False
        items.append(item)

    if mode == "sync":
        for sym, h in held.items():
            if sym in want_syms:
                continue
            p, src = live(sym)
            item = {"symbol": sym, "want": None, "have": {"qty": round(h["qty"], 6), "avg": _r2(h["cost"] / h["qty"])},
                    "ops": [], "fix_avg": None, "status": "gone", "include": True, "note": ""}
            if not p:
                item.update(include=False, needs_price=True,
                            note="Not in the statement. Enter the price it was sold for to record the sale.")
            else:
                item["ops"].append(sell(sym, h["qty"], p))
                item["sell_price_from"] = src
            items.append(item)

    order = {"new": 0, "add": 0, "more": 1, "fewer": 2, "gone": 3, "price": 4, "error": 5, "same": 6}
    items.sort(key=lambda it: (order.get(it["status"], 9), it["symbol"]))
    counts = {}
    for it in items:
        counts[it["status"]] = counts.get(it["status"], 0) + 1
    return {"mode": mode, "as_of": as_of, "buy_date": buy_on, "items": items, "counts": counts,
            "client_id": row["id"], "held": len(held)}


def statement_apply(user_id: int, client_id, payload: dict, quotes: dict = None) -> dict:
    """Take the statement in. The plan is worked out again here from the same
    rows, so what is written is what the rules say, not what a page sent;
    the page sends only which holdings to leave out and any sale prices."""
    payload = payload if isinstance(payload, dict) else {}
    plan = statement_plan(user_id, client_id, payload, quotes)
    skip = {str(s).upper() for s in (payload.get("skip") or [])}
    take = [it for it in plan["items"] if it["include"] and it["symbol"] not in skip]
    if not take:
        raise ValueError("Nothing to change: every holding already matches, or all were left out.")
    conn = _conn()
    row = _client_row(conn, user_id, client_id)
    have = _events_for(conn, user_id, row["id"])
    if len(have) + sum(len(it["ops"]) for it in take) > MAX_EVENTS:
        raise ValueError(f"A client's ledger holds up to {MAX_EVENTS} entries.")
    trial = [dict(e) for e in have]
    n = 0
    for it in take:
        for op in it["ops"]:
            ev = clean_event(op)
            ev["id"] = _TEMP_ID + n
            n += 1
            trial.append(ev)
    for it in take:
        if it["fix_avg"]:
            _apply_scale(trial, _scale_edits(trial, it["symbol"], it["fix_avg"]))
    validate_ledger(trial)
    with conn:
        out = _write_events(conn, user_id, row["id"], trial, have)
    done = {}
    for it in take:
        done[it["status"]] = done.get(it["status"], 0) + 1
    return {"added": len(out["ids"]), "corrected": out["changed"], "holdings": len(take), "done": done,
            "warning": _settled_warning(conn, user_id, row["id"], [plan["as_of"], plan["buy_date"]])}


def isin_symbols(isins) -> dict:
    """{ISIN: NSE symbol} for the codes asked about, from NSE's own equity
    list (fund_portfolios keeps it, cached on disk). An ISIN is a public
    identifier of a security, not of a person, so it is safe to send."""
    want = []
    for raw in isins or []:
        c = str(raw or "").strip().upper()
        if re.match(r"^IN[A-Z0-9]{9}\d$", c) and c not in want:
            want.append(c)
    if not want:
        return {"map": {}, "missing": []}
    if len(want) > MAX_IMPORT:
        raise ValueError(f"At most {MAX_IMPORT} ISINs at a time.")
    try:
        import fund_portfolios
        table, meta = fund_portfolios.isin_map()
    except Exception as e:                                    # pragma: no cover
        print(f"[wealth] isin map: {type(e).__name__}: {e}", flush=True)
        table, meta = {}, {"stale": True}
    hit = {c: table[c] for c in want if c in table}
    # Also resolve Mutual Fund ISINs (INF...) via AMFI's NAV table so Excel/CSV
    # statements containing mutual funds match automatically too.
    mf_want = [c for c in want if c not in hit and c.startswith("INF")]
    if mf_want:
        try:
            import wealth_mf
            mf_hit = wealth_mf.isin_lookup(mf_want)
            for c, info in mf_hit.items():
                hit[c] = info["symbol"]
        except Exception:
            pass
    return {"map": hit, "missing": [c for c in want if c not in hit], "stale": bool(meta.get("stale"))}


_HEAD = {"symbol": "symbol", "stock": "symbol", "scrip": "symbol", "ticker": "symbol", "instrument": "symbol",
         "qty": "qty", "quantity": "qty", "shares": "qty", "units": "qty",
         "price": "price", "buy price": "price", "avg": "price", "avg price": "price", "average price": "price",
         "avg. cost": "price", "buy": "price", "cost": "price", "rate": "price",
         "date": "date", "buy date": "date", "trade date": "date",
         "rec": "rec_price", "rec price": "rec_price", "recommended": "rec_price",
         "recommended price": "rec_price", "reco": "rec_price", "reco price": "rec_price",
         "side": "kind", "type": "kind", "action": "kind", "charges": "charges", "brokerage": "charges"}
_SELL_WORDS = ("sell", "sold", "s", "sale")
_BUY_WORDS = ("buy", "bought", "b", "purchase")


def parse_import(text: str, default_date: str = None) -> list:
    """Rows pasted from a spreadsheet or a broker's holdings file, into buy
    events. Comma, tab or semicolon separated; a header row is recognised by
    its words, and without one the columns are symbol, qty, price, date, rec."""
    lines = [l for l in str(text or "").replace("\r", "").split("\n") if l.strip()]
    if not lines:
        raise ValueError("Paste at least one row: symbol, quantity, buy price.")
    if len(lines) > MAX_IMPORT + 1:
        raise ValueError(f"At most {MAX_IMPORT} rows at a time.")
    sep = "\t" if "\t" in lines[0] else (";" if lines[0].count(";") > lines[0].count(",") else ",")

    def cells(l):
        # Read as a spreadsheet writes it: a quoted cell keeps its commas, so
        # "3,500.50" is one price and not a price of 3 with 500.50 left over.
        row = next(csv.reader([l], delimiter=sep, skipinitialspace=True), [])
        return [c.strip().strip('"').strip() for c in row]

    first = [c.lower() for c in cells(lines[0])]
    cols = None
    headed = any(c in _HEAD for c in first) and not any(re.match(r"^[\d.,₹]+$", c) for c in first[1:3] if c)
    if headed:
        cols = [_HEAD.get(c) for c in first]
        lines = lines[1:]
    else:
        cols = ["symbol", "qty", "price", "date", "rec_price"]
    if "symbol" not in cols or "qty" not in cols or "price" not in cols:
        raise ValueError("The header needs symbol, quantity and price columns.")
    rows = [cells(l) for l in lines]
    if headed:
        # "Type" in a broker's holdings file is usually the kind of instrument
        # (Equity, EQ, Stock, CNC), not the side of a trade. When not one row
        # under it says buy or sell, the column is left out and every row is
        # a buy, as with no such column. Side and Action are never doubted.
        for i, head in enumerate(first):
            if head == "type" and not any(
                    v[i].lower() in _SELL_WORDS + _BUY_WORDS for v in rows if i < len(v)):
                cols[i] = None
    out = []
    for n, vals in enumerate(rows, start=1):
        # More values than the header has columns means a number was cut at
        # its comma (3,500.50 without quotes). Refuse the row; never guess.
        if headed and any(v != "" for v in vals[len(cols):]):
            raise ValueError(f"Row {n}: more values than columns. Put quotes around a number "
                             f"that has a comma in it, or remove the comma.")
        rec = {}
        for c, v in zip(cols, vals):
            if c and v != "":
                rec[c] = v
        # Only the plain words for a sale make a sale. A Type column holding
        # "Stock" used to be read as one because it starts with an s.
        word = str(rec.get("kind") or "buy").strip().lower()
        if word in _SELL_WORDS:
            kind = "sell"
        elif word in _BUY_WORDS:
            kind = "buy"
        else:
            raise ValueError(f"Row {n}: {rec.get('kind')!r} is not buy or sell. "
                             f"Remove that column to bring every row in as a buy.")
        raw = {"kind": kind, "symbol": rec.get("symbol"), "qty": rec.get("qty"),
               "price": rec.get("price"), "rec_price": rec.get("rec_price"),
               "charges": rec.get("charges"),
               "on_date": _loose_date(rec.get("date")) or default_date or today().isoformat()}
        try:
            out.append(clean_event(raw))
        except ValueError as e:
            raise ValueError(f"Row {n}: {e}")
    return out


def _loose_date(raw):
    s = str(raw or "").strip()
    if not s:
        return None
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%d-%b-%Y", "%d %b %Y", "%d-%b-%y", "%d/%m/%y"):
        try:
            return dt.datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            continue
    return s


def import_rows(user_id: int, client_id, text: str, default_date=None, idem_key=None) -> dict:
    evs = parse_import(text, default_date=_date(default_date, "Date", default=today().isoformat()))
    return add_events(user_id, client_id, evs, idem_key=idem_key)


# ---------------------------------------------------------------------------
# Recommendations
# ---------------------------------------------------------------------------

def _rec_dict(row) -> dict:
    return {k: row[k] for k in ("id", "symbol", "action", "price", "target", "stop", "on_date",
                                "horizon", "thesis", "status", "closed_on", "close_price", "created_at")}


def _clean_rec(payload: dict, cur=None) -> dict:
    payload = payload if isinstance(payload, dict) else {}
    cur = cur or {}
    out = {}
    out["symbol"] = clean_symbol(payload.get("symbol", cur.get("symbol")))
    a = str(payload.get("action", cur.get("action")) or "buy").strip().lower()
    if a not in ("buy", "sell"):
        raise ValueError("Action must be buy or sell.")
    out["action"] = a
    out["price"] = _pos(payload.get("price", cur.get("price")), "Recommended price", 1e7)
    out["target"] = _pos(payload.get("target", cur.get("target")), "Target", 1e7, allow_none=True)
    out["stop"] = _pos(payload.get("stop", cur.get("stop")), "Stop", 1e7, allow_none=True)
    if a == "buy":
        if out["target"] is not None and out["target"] <= out["price"]:
            raise ValueError("A buy's target should be above the recommended price.")
        if out["stop"] is not None and out["stop"] >= out["price"]:
            raise ValueError("A buy's stop should be below the recommended price.")
    else:
        if out["target"] is not None and out["target"] >= out["price"]:
            raise ValueError("A sell's target should be below the recommended price.")
        if out["stop"] is not None and out["stop"] <= out["price"]:
            raise ValueError("A sell's stop should be above the recommended price.")
    out["on_date"] = _date(payload.get("on_date", cur.get("on_date")), "Date", default=today().isoformat())
    out["horizon"] = _text(payload.get("horizon", cur.get("horizon")), 40) or None
    out["thesis"] = _text(payload.get("thesis", cur.get("thesis")), 600) or None
    st = str(payload.get("status", cur.get("status")) or "open").strip().lower()
    if st not in ("open", "closed"):
        raise ValueError("Status must be open or closed.")
    out["status"] = st
    if st == "closed":
        out["closed_on"] = _date(payload.get("closed_on", cur.get("closed_on")), "Closed on",
                                 default=today().isoformat())
        out["close_price"] = _pos(payload.get("close_price", cur.get("close_price")), "Closing price", 1e7)
    else:
        out["closed_on"], out["close_price"] = None, None
    return out


def create_rec(user_id: int, payload: dict) -> dict:
    _require_desk(user_id)
    conn = _conn()
    n = conn.execute("SELECT COUNT(*) AS n FROM wm_recs WHERE user_id=?", (user_id,)).fetchone()["n"]
    if n >= MAX_RECS:
        raise ValueError(f"A desk keeps up to {MAX_RECS} recommendations.")
    r = _clean_rec(payload)
    now = _now_iso()
    with conn:
        cur = conn.execute(
            "INSERT INTO wm_recs(user_id, symbol, action, price, target, stop, on_date, horizon, thesis, "
            "status, closed_on, close_price, created_at, updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (user_id, r["symbol"], r["action"], r["price"], r["target"], r["stop"], r["on_date"],
             r["horizon"], r["thesis"], r["status"], r["closed_on"], r["close_price"], now, now))
    return _rec_dict(conn.execute("SELECT * FROM wm_recs WHERE id=?", (cur.lastrowid,)).fetchone())


def update_rec(user_id: int, rec_id, payload: dict) -> dict:
    conn = _conn()
    try:
        rid = int(rec_id)
    except (TypeError, ValueError):
        raise LookupError("No such recommendation.")
    row = conn.execute("SELECT * FROM wm_recs WHERE id=? AND user_id=?", (rid, user_id)).fetchone()
    if not row:
        raise LookupError("No such recommendation.")
    cur = _rec_dict(row)
    if "symbol" in (payload or {}) and clean_symbol(payload["symbol"]) != cur["symbol"]:
        used = conn.execute("SELECT 1 FROM wm_events WHERE rec_id=? AND user_id=?", (rid, user_id)).fetchone()
        if used:
            raise ValueError("Clients have been booked on this call, so its stock cannot change.")
    r = _clean_rec(payload, cur=cur)
    with conn:
        conn.execute(
            "UPDATE wm_recs SET symbol=?, action=?, price=?, target=?, stop=?, on_date=?, horizon=?, thesis=?, "
            "status=?, closed_on=?, close_price=?, updated_at=? WHERE id=? AND user_id=?",
            (r["symbol"], r["action"], r["price"], r["target"], r["stop"], r["on_date"], r["horizon"],
             r["thesis"], r["status"], r["closed_on"], r["close_price"], _now_iso(), rid, user_id))
    return _rec_dict(conn.execute("SELECT * FROM wm_recs WHERE id=?", (rid,)).fetchone())


def delete_rec(user_id: int, rec_id) -> dict:
    conn = _conn()
    try:
        rid = int(rec_id)
    except (TypeError, ValueError):
        raise LookupError("No such recommendation.")
    if not conn.execute("SELECT 1 FROM wm_recs WHERE id=? AND user_id=?", (rid, user_id)).fetchone():
        raise LookupError("No such recommendation.")
    with conn:
        # The fills stay — they happened — but no longer point at a call that
        # is gone. Their recommended price is kept on the fill itself.
        conn.execute("UPDATE wm_events SET rec_id=NULL WHERE rec_id=? AND user_id=?", (rid, user_id))
        conn.execute("DELETE FROM wm_recs WHERE id=? AND user_id=?", (rid, user_id))
    return {"deleted": rid}


def apply_rec(user_id: int, rec_id, fills: list) -> dict:
    """Book one call for many clients. Each fill: client_id and either qty,
    amount (rupees to put in at the fill price), or all=true for a sell.
    The fill price defaults to the recommended price."""
    conn = _conn()
    try:
        rid = int(rec_id)
    except (TypeError, ValueError):
        raise LookupError("No such recommendation.")
    rec = conn.execute("SELECT * FROM wm_recs WHERE id=? AND user_id=?", (rid, user_id)).fetchone()
    if not rec:
        raise LookupError("No such recommendation.")
    if not isinstance(fills, list) or not fills:
        raise ValueError("Choose at least one client.")
    plans = []
    for f in fills:
        f = f if isinstance(f, dict) else {}
        crow = _client_row(conn, user_id, f.get("client_id"))
        price = _pos(f.get("price") or rec["price"], "Fill price", 1e7)
        on = _date(f.get("on_date") or f.get("date"), "Date", default=today().isoformat())
        if f.get("all") and rec["action"] == "sell":
            st = replay(_events_for(conn, user_id, crow["id"]), until=on)
            qty = st.qty(rec["symbol"])
            if qty <= _EPS:
                raise ValueError(f"{crow['name']} holds no {rec['symbol']} to sell.")
        elif f.get("qty") not in (None, ""):
            qty = _pos(f.get("qty"), "Quantity", 1e9)
        elif f.get("amount") not in (None, ""):
            amt = _pos(f.get("amount"), "Amount", 1e11)
            qty = math.floor(amt / price)
            if qty < 1:
                raise ValueError(f"{crow['name']}: ₹{amt:,.0f} does not buy one share at ₹{price:,.2f}.")
        else:
            raise ValueError(f"{crow['name']}: give a quantity or an amount.")
        plans.append((crow["id"], {"kind": rec["action"], "symbol": rec["symbol"], "qty": qty,
                                   "price": price, "on_date": on, "rec_id": rid,
                                   "rec_price": rec["price"], "charges": f.get("charges")}))
    done = []
    # Validate every client cumulatively inside one write transaction so a
    # call is booked for all of them or none (never half-written).
    with _tx_immediate(conn):
        by_cid = {}
        for cid, ev in plans:
            by_cid.setdefault(cid, []).append(clean_event(ev))
        for cid, new_evs in by_cid.items():
            have = _events_for(conn, user_id, cid)
            if len(have) + len(new_evs) > MAX_EVENTS:
                raise ValueError(f"A client's ledger holds up to {MAX_EVENTS} entries.")
            validate_ledger(have + [dict(ev, id=10 ** 12 + i) for i, ev in enumerate(new_evs)])
        now = _now_iso()
        for cid, ev in plans:
            ce = clean_event(ev)
            cur = conn.execute(
                "INSERT INTO wm_events(user_id, client_id, kind, symbol, qty, price, amount, charges, "
                "rec_id, rec_price, on_date, note, created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (user_id, cid, ce["kind"], ce["symbol"], ce["qty"], ce["price"], ce["amount"],
                 ce["charges"], ce["rec_id"], ce["rec_price"], ce["on_date"], ce["note"], now))
            done.append({"client_id": cid, "id": cur.lastrowid, "qty": ce["qty"], "price": ce["price"]})
    return {"booked": done}


def apply_corporate_action(user_id: int, symbol, factor, on_date, note="Bonus / split") -> dict:
    """Apply a bonus or split atomically to every client holding `symbol` on
    the day before `on_date` (avoiding same-day buy crashes and partial splits)."""
    _require_desk(user_id)
    sym = clean_symbol(symbol)
    ev = clean_event({"kind": "split", "symbol": sym, "qty": factor,
                      "on_date": on_date, "note": note or "Bonus / split"})
    day_before = (_d(ev["on_date"]) - dt.timedelta(days=1)).isoformat()
    conn = _conn()
    done = []
    with _tx_immediate(conn):
        clients = [_client_dict(r) for r in conn.execute(
            "SELECT * FROM wm_clients WHERE user_id=?", (user_id,))]
        targets = []
        for c in clients:
            have = _events_for(conn, user_id, c["id"])
            st = replay(have, until=day_before)
            if st.qty(sym) > _EPS:
                if len(have) + 1 > MAX_EVENTS:
                    raise ValueError(f"{c['name']}'s ledger is full ({MAX_EVENTS} entries).")
                validate_ledger(have + [dict(ev, id=10 ** 12)])
                targets.append(c["id"])
        if not targets:
            raise ValueError(f"No client held {sym} before {ev['on_date']}.")
        now = _now_iso()
        for cid in targets:
            conn.execute(
                "INSERT INTO wm_events(user_id, client_id, kind, symbol, qty, price, amount, charges, "
                "rec_id, rec_price, on_date, note, created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (user_id, cid, ev["kind"], ev["symbol"], ev["qty"], ev["price"], ev["amount"],
                 ev["charges"], ev["rec_id"], ev["rec_price"], ev["on_date"], ev["note"], now))
            done.append(cid)
    return {"clients": done, "symbol": sym, "factor": ev["qty"]}


# ---------------------------------------------------------------------------
# Settlements
# ---------------------------------------------------------------------------

def _settle_dict(row) -> dict:
    out = {k: row[k] for k in ("id", "client_id", "period_start", "period_end", "level_total",
                               "level_realised", "computed", "amount", "gst", "status", "paid_on",
                               "note", "created_at")}
    out["detail"] = _jl(row["detail"], {})
    return out


def _settlements_for(conn, user_id, client_id) -> list:
    return [_settle_dict(r) for r in conn.execute(
        "SELECT * FROM wm_settlements WHERE user_id=? AND client_id=? ORDER BY period_end, id",
        (user_id, client_id))]


def settle(user_id: int, client_id, quotes: dict, as_of=None, amount=None, note="") -> dict:
    """Crystallise the fee for the period ending `as_of` (today by default).
    A past date is valued at that day's closes, so it must fall inside the
    thirty sessions the quotes carry. `amount` overrides what is billed —
    a waiver, a rounding, a negotiated figure — and the computed figure is
    kept beside it."""
    conn = _conn()
    row = _client_row(conn, user_id, client_id)
    client = _client_dict(row)
    on = _date(as_of, "Settle as of", default=today().isoformat())
    events = _events_for(conn, user_id, row["id"])
    settles = _settlements_for(conn, user_id, row["id"])
    if settles and on <= settles[-1]["period_end"]:
        raise ValueError(f"The last settlement ran to {settles[-1]['period_end']}. "
                         "Settle a later date, or undo that one first.")
    manual = _manual_prices(conn, user_id)
    priced = _price_map(events, quotes, manual, on, traded=True)
    if priced.get("missing_history"):
        raise ValueError(f"Prices for {on} are not available for "
                         f"{', '.join(priced['missing_history'][:4])}. Settle as of a date in the last "
                         "six weeks, or today.")
    held = replay(events, until=on)
    unpriced = sorted(s for s in held.lots if held.qty(s) > _EPS and s not in priced["prices"])
    if unpriced and client["terms"]["basis"] == "total":
        raise ValueError(f"No price yet for {', '.join(unpriced[:4])}, so the profit cannot be measured. "
                         "Wait for the quotes to load, or set a price for anything that is not listed.")
    fee = client_fee(client, events, settles, priced["prices"], on)
    computed = fee["total"]
    billed = computed if amount in (None, "") else _num(amount)
    if billed is None or billed < 0:
        raise ValueError("Amount: a number, zero or more.")
    gst = fee["gst"] if amount in (None, "") else (
        round(billed - billed / (1 + client["terms"]["gst_pct"] / 100), 2) if client["terms"]["gst_pct"] else 0.0)
    status = "due" if billed > 0.005 else "nil"
    with _tx_immediate(conn):
        # Re-check inside write lock so a double-click cannot bill the same period twice.
        latest = _settlements_for(conn, user_id, row["id"])
        if latest and on <= latest[-1]["period_end"]:
            raise ValueError(f"The last settlement ran to {latest[-1]['period_end']}. "
                             "Settle a later date, or undo that one first.")
        cur = conn.execute(
            "INSERT INTO wm_settlements(user_id, client_id, period_start, period_end, level_total, "
            "level_realised, computed, amount, gst, status, note, detail, created_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (user_id, row["id"], fee["period_start"], on, fee["level_total"], fee["level_realised"],
             computed, round(billed, 2), gst, status, _text(note, 200) or None,
             json.dumps({"steps": fee["steps"], "terms": client["terms"],
                         "fixed": fee["fixed"], "share": fee["share"]}), _now_iso()))
    return _settle_dict(conn.execute("SELECT * FROM wm_settlements WHERE id=?", (cur.lastrowid,)).fetchone())


def record_past(user_id: int, client_id, payload: dict) -> dict:
    """A settlement made before this desk existed, so a client brought over
    from a spreadsheet is not billed again for periods already paid.

    The profit level that day cannot be priced from here — the quotes reach
    back six weeks — so the manager gives the portfolio's value that day (from
    the broker's statement), and the level is that value less the capital the
    ledger says was in by then. Or the level itself, when they know it."""
    payload = payload if isinstance(payload, dict) else {}
    conn = _conn()
    row = _client_row(conn, user_id, client_id)
    client = _client_dict(row)
    on = _date(payload.get("period_end") or payload.get("on_date"), "Settled up to")
    settles = _settlements_for(conn, user_id, row["id"])
    if settles and on <= settles[-1]["period_end"]:
        raise ValueError(f"The last settlement ran to {settles[-1]['period_end']}; this has to be later.")
    events = _events_for(conn, user_id, row["id"])
    st = replay(events, until=on)
    if payload.get("level") not in (None, ""):
        lvl = _num(str(payload.get("level")).replace(",", ""))
        if lvl is None:
            raise ValueError("Profit level: a number (it may be negative).")
        how = f"profit level entered as {_inr(lvl)}"
    else:
        val = _pos(payload.get("value"), "Portfolio value that day", 1e12)
        lvl = val - st.capital
        how = f"value {_inr(val)} less capital {_inr(st.capital)} on {_nice(on)}"
    booked = sum(st.realised.values()) + st.dividends - st.charges
    if payload.get("level_realised") not in (None, ""):
        lr = _num(str(payload.get("level_realised")).replace(",", ""))
        if lr is None:
            raise ValueError("Booked profit level: a number (it may be negative).")
        booked = lr
    elif payload.get("level") not in (None, "") and client["terms"].get("basis") == "realised":
        # When migrating a booked-profit client with a stated high-water mark,
        # anchor level_realised to that mark so prior profits are never double-billed.
        booked = lvl
    amt = _num(payload.get("amount")) if payload.get("amount") not in (None, "") else 0.0
    if amt is None or amt < 0:
        raise ValueError("Amount billed: a number, zero or more.")
    status = str(payload.get("status") or ("paid" if amt > 0.005 else "nil")).lower()
    if status not in ("due", "paid", "waived", "nil"):
        raise ValueError("Status must be due, paid or waived.")
    if amt <= 0.005:
        status = "nil"
    paid_on = _date(payload.get("paid_on"), "Paid on", default=on) if status == "paid" else None
    start = period_start_for(client, events, settles)
    detail = {"steps": [{"key": "past", "label": "Settled before Altaha", "formula": how, "value": _r(lvl)}],
              "terms": client["terms"], "recorded": True}
    with conn:
        cur = conn.execute(
            "INSERT INTO wm_settlements(user_id, client_id, period_start, period_end, level_total, "
            "level_realised, computed, amount, gst, status, paid_on, note, detail, created_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (user_id, row["id"], min(start, on), on, round(lvl, 2), round(booked, 2), round(amt, 2),
             round(amt, 2), 0.0, status, paid_on, _text(payload.get("note"), 200) or "Recorded from before Altaha",
             json.dumps(detail), _now_iso()))
    return _settle_dict(conn.execute("SELECT * FROM wm_settlements WHERE id=?", (cur.lastrowid,)).fetchone())


def mark_settlement(user_id: int, settlement_id, status: str, paid_on=None) -> dict:
    conn = _conn()
    try:
        sid = int(settlement_id)
    except (TypeError, ValueError):
        raise LookupError("No such settlement.")
    row = conn.execute("SELECT * FROM wm_settlements WHERE id=? AND user_id=?", (sid, user_id)).fetchone()
    if not row:
        raise LookupError("No such settlement.")
    status = str(status or "").strip().lower()
    if status not in ("due", "paid", "waived"):
        raise ValueError("Status must be due, paid or waived.")
    if row["status"] == "nil":
        raise ValueError("Nothing was billed for that period.")
    paid = _date(paid_on, "Paid on", default=today().isoformat()) if status == "paid" else None
    with conn:
        conn.execute("UPDATE wm_settlements SET status=?, paid_on=? WHERE id=?", (status, paid, sid))
    return _settle_dict(conn.execute("SELECT * FROM wm_settlements WHERE id=?", (sid,)).fetchone())


def undo_settlement(user_id: int, settlement_id) -> dict:
    """Only the latest one for that client: every later period was measured
    from it, so removing one from the middle would leave the chain lying."""
    conn = _conn()
    try:
        sid = int(settlement_id)
    except (TypeError, ValueError):
        raise LookupError("No such settlement.")
    with _tx_immediate(conn):
        row = conn.execute("SELECT * FROM wm_settlements WHERE id=? AND user_id=?", (sid, user_id)).fetchone()
        if not row:
            raise LookupError("No such settlement.")
        last = _settlements_for(conn, user_id, row["client_id"])[-1]
        if last["id"] != sid:
            raise ValueError("Only the most recent settlement can be undone; later periods were measured from it.")
        conn.execute("DELETE FROM wm_settlements WHERE id=?", (sid,))
    return {"deleted": sid}


# ---------------------------------------------------------------------------
# The fee
# ---------------------------------------------------------------------------

def _inr(v) -> str:
    v = float(v or 0)
    sign = "−" if v < -0.005 else ""
    v = abs(v)
    whole, frac = divmod(round(v, 2), 1)
    s = f"{int(whole)}"
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        head = re.sub(r"(\d)(?=(\d\d)+$)", r"\1,", head)
        s = f"{head},{tail}"
    paise = int(round(frac * 100))
    return f"{sign}₹{s}" + (f".{paise:02d}" if paise else "")


def _nice(d: str) -> str:
    x = _d(d)
    return f"{x.day} {x.strftime('%b %Y')}"


def fee_math(terms: dict, level: float, base: float, cap_days: float, days: int,
             flat_units: float = None) -> dict:
    """The fee for one period, from four numbers. Pure, so the what-if slider
    and the sensitivity table use exactly the arithmetic the bill does."""
    gain = level - base
    fixed_pct_fee = float(terms.get("fixed_pct") or 0.0) / 100 * cap_days / 365
    fixed_amt = float(terms.get("fixed_amount") or 0.0)
    if fixed_amt > 0:
        if flat_units is not None:
            units = max(0.0, float(flat_units))
        else:
            per_year = _FREQ_PER_YEAR.get(terms.get("fixed_freq") or "monthly", 12)
            units = (days * per_year / 365) if days > 0 else 0.0
        fixed_flat_fee = fixed_amt * units
    else:
        fixed_flat_fee = 0.0
    fixed = fixed_pct_fee + fixed_flat_fee
    hurdle = float(terms.get("hurdle_pct") or 0.0) / 100 * cap_days / 365
    after_fixed = gain - fixed
    if terms.get("hurdle_type") == "soft":
        excess = after_fixed if after_fixed > hurdle else 0.0
    else:
        excess = after_fixed - hurdle
    excess = max(excess, 0.0)
    share = float(terms.get("share_pct") or 0.0) / 100 * excess
    fee = fixed + share
    gst = fee * float(terms.get("gst_pct") or 0.0) / 100
    return {"gain": gain, "fixed": fixed, "fixed_pct_fee": fixed_pct_fee,
            "fixed_flat_fee": fixed_flat_fee, "hurdle": hurdle, "excess": excess,
            "share": share, "fee": fee, "gst": gst, "total": fee + gst,
            "avg_capital": (cap_days / days) if days > 0 else 0.0}


def _levels(st: State, prices: dict) -> dict:
    mv = unpriced = 0.0
    for sym, lots in st.lots.items():
        q = sum(l[0] for l in lots)
        p = prices.get(sym)
        if p is None:
            c = sum(l[0] * l[1] for l in lots)
            mv += c
            unpriced += c
        else:
            mv += q * p
    open_cost = st.open_cost()
    realised = sum(st.realised.values())
    unreal = mv - open_cost
    return {"mv": mv, "unpriced": unpriced, "open_cost": open_cost, "realised": realised,
            "unrealised": unreal,
            "total": realised + unreal + st.dividends - st.charges,
            "booked": realised + st.dividends - st.charges}


def period_start_for(client: dict, events: list, settles: list) -> str:
    if settles:
        return settles[-1]["period_end"]
    first = min([e["on_date"] for e in events] + [client["since"]]) if events else client["since"]
    return first


def client_fee(client: dict, events: list, settles: list, prices: dict, on: str,
               st: State = None) -> dict:
    """The fee accrued from the last settlement to `on`, with its working."""
    terms = client["terms"]
    st = st or replay(events, until=on)
    lv = _levels(st, prices)
    key = "level_realised" if terms["basis"] == "realised" else "level_total"
    level = lv["booked"] if terms["basis"] == "realised" else lv["total"]
    start = period_start_for(client, events, settles)
    if start > on:
        start = on
    days = (_d(on) - _d(start)).days
    if terms["hwm"]:
        base = max([0.0] + [s[key] for s in settles])
        base_label = "High-water mark"
        base_formula = ("the highest profit level at any past settlement"
                        if settles else "no settlement yet, so it starts at zero")
    else:
        base = settles[-1][key] if settles else 0.0
        base_label = "Profit at the last settlement"
        base_formula = (f"as settled on {_nice(settles[-1]['period_end'])}" if settles
                        else "no settlement yet, so it starts at zero")
    cd = capital_days(st, start, on)
    fixed_freq = terms.get("fixed_freq") or "monthly"
    flat_units = _elapsed_flat_units(start, on, fixed_freq) if terms.get("fixed_amount") else 0.0
    m = fee_math(terms, level, base, cd, days, flat_units=flat_units)
    basis_word = "Booked profit" if terms["basis"] == "realised" else "Profit"
    if terms["basis"] == "realised":
        level_formula = (f"booked {_inr(lv['realised'])} + dividends {_inr(st.dividends)} "
                         f"− charges {_inr(st.charges)}")
    else:
        level_formula = (f"booked {_inr(lv['realised'])} + on paper {_inr(lv['unrealised'])} "
                         f"+ dividends {_inr(st.dividends)} − charges {_inr(st.charges)}")
    steps = [
        {"key": "period", "label": "Period", "formula": f"{_nice(start)} → {_nice(on)}",
         "value": days, "unit": "days"},
        {"key": "level", "label": f"{basis_word} since the start", "formula": level_formula,
         "value": _r(level)},
        {"key": "base", "label": base_label, "formula": base_formula, "value": _r(base)},
        {"key": "gain", "label": "New profit this period",
         "formula": f"{_inr(level)} − {_inr(base)}", "value": _r(m["gain"])},
    ]
    if terms.get("fixed_pct"):
        steps.append({"key": "fixed", "label": "Fixed fee (%)",
                      "formula": f"{_pctx(terms['fixed_pct'])} a year × {_inr(m['avg_capital'])} average capital "
                                 f"× {days}/365", "value": _r(m["fixed_pct_fee"])})
    if terms.get("fixed_amount"):
        flbl = _FREQ_LABEL.get(fixed_freq, "month")
        if abs(flat_units - round(flat_units)) < 1e-6 and flat_units > 0:
            u = int(round(flat_units))
            u_txt = f"{u} {flbl}" + ("" if u == 1 else "s")
            ff_formula = f"{_inr(terms['fixed_amount'])}/{flbl} × {u_txt}"
        else:
            per_yr = _FREQ_PER_YEAR.get(fixed_freq, 12)
            ff_formula = f"{_inr(terms['fixed_amount'])}/{flbl} ({_inr(terms['fixed_amount'] * per_yr)}/yr) × {days}/365"
        steps.append({"key": "fixed_flat", "label": "Fixed fee (flat)",
                      "formula": ff_formula, "value": _r(m["fixed_flat_fee"])})
    if terms["share_pct"]:
        if terms["hurdle_pct"]:
            steps.append({"key": "hurdle", "label": f"Hurdle ({terms['hurdle_type']})",
                          "formula": f"{_pctx(terms['hurdle_pct'])} a year × {_inr(m['avg_capital'])} "
                                     f"average capital × {days}/365", "value": _r(m["hurdle"])})
        parts = [_inr(m["gain"])]
        if terms.get("fixed_pct") or terms.get("fixed_amount"):
            parts.append(f"− fixed {_inr(m['fixed'])}")
        if terms["hurdle_pct"] and terms["hurdle_type"] == "hard":
            parts.append(f"− hurdle {_inr(m['hurdle'])}")
        f_ex = " ".join(parts)
        if terms["hurdle_pct"] and terms["hurdle_type"] == "soft":
            f_ex += f", counted in full once it clears {_inr(m['hurdle'])}"
        f_ex += ", never below zero"
        steps.append({"key": "excess", "label": "Profit the share is taken from", "formula": f_ex,
                      "value": _r(m["excess"])})
        steps.append({"key": "share", "label": "Your share",
                      "formula": f"{_pctx(terms['share_pct'])} × {_inr(m['excess'])}", "value": _r(m["share"])})
    if terms["gst_pct"]:
        steps.append({"key": "gst", "label": "GST",
                      "formula": f"{_pctx(terms['gst_pct'])} × {_inr(m['fee'])}", "value": _r(m["gst"])})
    steps.append({"key": "total", "label": "Due for this period",
                  "formula": "fixed fee + share" + (" + GST" if terms["gst_pct"] else ""),
                  "value": _r(m["total"])})
    period = terms["period"]
    due = next_due(start, period)
    to_hwm = max(0.0, -m["gain"]) if terms["share_pct"] else 0.0
    return {"period_start": start, "period_end": on, "days": days, "basis": terms["basis"],
            "level": _r(level), "level_total": _r(lv["total"]), "level_realised": _r(lv["booked"]),
            "base": _r(base), "gain": _r(m["gain"]), "fixed": _r(m["fixed"]),
            "fixed_pct_fee": _r(m["fixed_pct_fee"]), "fixed_flat_fee": _r(m["fixed_flat_fee"]),
            "hurdle": _r(m["hurdle"]),
            "excess": _r(m["excess"]), "share": _r(m["share"]), "fee": _r(m["fee"]), "gst": _r(m["gst"]),
            "total": _r(m["total"]), "avg_capital": _r(m["avg_capital"]), "capital_days": _r(cd),
            "to_hwm": _r(to_hwm), "next_due": due, "overdue": due < on,
            "mv": _r(lv["mv"]), "steps": steps,
            "whatif": {"level": _r(level), "base": _r(base), "capital_days": _r(cd), "days": days,
                       "flat_units": round(flat_units, 6),
                       "mv": _r(lv["mv"]) if terms["basis"] == "total" else 0.0}}


# ---------------------------------------------------------------------------
# The book
# ---------------------------------------------------------------------------

def _price_map(events, quotes: dict, manual: dict, on: str, traded: bool = False) -> dict:
    """{SYMBOL: price} for valuing a ledger on a date. Today: the live quote,
    or the hand-set price. A past date: that day's close from the quote's
    history; a hand-set price stands for every date. With `traded`, a past
    close is the price that traded that day (see _as_traded), for a caller
    that values the shares held on that day and not today's."""
    syms = {e["symbol"] for e in events if e.get("symbol")}
    is_today = on >= today().isoformat()
    splits = _ledger_splits(events) if traded and not is_today else {}
    out, missing, source = {}, [], {}
    for s in syms:
        if s in manual:
            out[s] = manual[s]["price"]
            source[s] = "manual"
            continue
        q = (quotes or {}).get(s) or {}
        p = _num(q.get("ltp")) if is_today else price_at(q, on)
        if p and s in splits:
            p *= _as_traded(q, splits[s], on)
        if p:
            out[s] = p
            source[s] = (q.get("source") or "quote") if is_today else "close"
        elif not is_today:
            missing.append(s)
    if not is_today:
        # A name no longer held on that date needs no price.
        st = replay(events, until=on)
        missing = [s for s in missing if st.qty(s) > _EPS]
    return {"prices": out, "missing_history": sorted(missing) if not is_today else [], "source": source}


def symbols_needed(data: dict) -> list:
    """Every symbol a book needs a live quote for. Hand-priced ones are left
    out: asking Yahoo about a fund code on every load is a slow way to learn
    nothing."""
    manual = data.get("prices") or {}
    syms = set()
    for evs in data["events"].values():
        for e in evs:
            if e.get("symbol"):
                syms.add(e["symbol"])
    for r in data.get("recs") or []:
        syms.add(r["symbol"])
    return sorted(s for s in syms if s not in manual)


def load(user_id: int) -> dict:
    """Everything on one desk, as plain rows, for compute_book."""
    conn = _conn()
    desk = get_desk(user_id)
    if not desk:
        return None
    clients = [_client_dict(r) for r in conn.execute(
        "SELECT * FROM wm_clients WHERE user_id=? ORDER BY name COLLATE NOCASE", (user_id,))]
    events = {c["id"]: [] for c in clients}
    for r in conn.execute("SELECT * FROM wm_events WHERE user_id=? ORDER BY on_date, id", (user_id,)):
        events.setdefault(r["client_id"], []).append(_event_dict(r))
    settles = {c["id"]: [] for c in clients}
    for r in conn.execute("SELECT * FROM wm_settlements WHERE user_id=? ORDER BY period_end, id", (user_id,)):
        settles.setdefault(r["client_id"], []).append(_settle_dict(r))
    recs = [_rec_dict(r) for r in conn.execute(
        "SELECT * FROM wm_recs WHERE user_id=? ORDER BY on_date DESC, id DESC", (user_id,))]
    return {"desk": desk, "clients": clients, "events": events, "settlements": settles,
            "recs": recs, "prices": _manual_prices(conn, user_id)}


def _history(events, quotes, manual, dates) -> list:
    """Value on each of the last sessions: what was held that day at that
    day's close, plus cash. Hand-priced names count at their set price."""
    out = []
    splits = _ledger_splits(events)
    for d in dates:
        st = replay(events, until=d)
        mv = 0.0
        for sym, lots in st.lots.items():
            q = sum(l[0] for l in lots)
            if sym in manual:
                p = manual[sym]["price"]
            else:
                p = price_at((quotes or {}).get(sym), d)
                if p and sym in splits:
                    # That day's shares at the price that traded that day.
                    p *= _as_traded((quotes or {}).get(sym), splits[sym], d)
            if p is None:
                p = sum(l[0] * l[1] for l in lots) / q if q else 0
            mv += q * p
        out.append(round(mv + st.cash, 2))
    return out


def _ref_dates(quotes: dict, n: int = 30) -> list:
    ds = set()
    for q in (quotes or {}).values():
        for d in q.get("spark_dates") or []:
            ds.add(d)
    return sorted(ds)[-n:]


def _rec_live(rec: dict, quotes: dict) -> dict:
    q = (quotes or {}).get(rec["symbol"]) or {}
    ltp = _num(q.get("ltp"))
    sign = 1 if rec["action"] == "buy" else -1
    out = dict(rec)
    out.update({"name": q.get("name"), "sector": q.get("sector"), "ltp": ltp,
                "change_pct": q.get("change_pct"), "score": q.get("score"), "label": q.get("label")})
    ref = rec["close_price"] if rec["status"] == "closed" else ltp
    out["since_pct"] = _r(sign * 100 * (ref / rec["price"] - 1)) if ref else None
    out["to_target_pct"] = _r(sign * 100 * (rec["target"] / ltp - 1)) if (ltp and rec["target"]) else None
    out["to_stop_pct"] = _r(sign * 100 * (ltp / rec["stop"] - 1)) if (ltp and rec["stop"]) else None
    # Did a close since the call reach the target or the stop? Only the
    # sessions the quote carries can say; older calls are judged on the
    # current price alone.
    hit = None
    if rec["status"] == "open":
        for d, c in zip(q.get("spark_dates") or [], q.get("spark") or []):
            if d < rec["on_date"] or not _num(c):
                continue
            if rec["target"] and sign * (c - rec["target"]) >= 0:
                hit = {"kind": "target", "on": d, "price": c}
                break
            if rec["stop"] and sign * (rec["stop"] - c) >= 0:
                hit = {"kind": "stop", "on": d, "price": c}
                break
        if not hit and ltp:
            if rec["target"] and sign * (ltp - rec["target"]) >= 0:
                hit = {"kind": "target", "on": None, "price": ltp}
            elif rec["stop"] and sign * (rec["stop"] - ltp) >= 0:
                hit = {"kind": "stop", "on": None, "price": ltp}
    out["hit"] = hit
    if rec["status"] == "closed":
        out["state"] = "closed"
    elif hit:
        out["state"] = "target" if hit["kind"] == "target" else "stop"
    elif out["to_target_pct"] is not None and out["to_target_pct"] <= 3:
        out["state"] = "near"
    else:
        out["state"] = "open"
    # Where the price sits between the stop and the target, 0..1.
    lo = rec["stop"] if rec["action"] == "buy" else rec["target"]
    hi = rec["target"] if rec["action"] == "buy" else rec["stop"]
    if lo and hi and ref and hi > lo:
        out["track"] = {"lo": lo, "hi": hi, "at": max(0.0, min(1.0, (ref - lo) / (hi - lo))),
                        "rec": max(0.0, min(1.0, (rec["price"] - lo) / (hi - lo)))}
    else:
        out["track"] = None
    return out


def _journey(st, events, on, manual, quotes):
    """Cash and booked performance by Indian financial year. No reconstructed
    historical NAVs. Split-adjusted FIFO proceeds and costs come from replay."""
    years = {}

    def period(d):
        fy = int(d[:4]) - (int(d[5:7]) < 4)
        return years.setdefault(fy, dict(start=fy, added=0., withdrawn=0., realised=0.,
                                         income=0., costs=0.))

    for d, flow in st.flows:
        period(d)["added" if flow < 0 else "withdrawn"] += abs(flow)
    for _, sold, _, _, cost, proceeds, _ in st.chunks:
        period(sold)["realised"] += proceeds - cost
    for e in events:
        if e["kind"] == "dividend":
            period(e["on_date"])["income"] += e["amount"]
        if e.get("charges") and e["kind"] in ("buy", "sell"):
            period(e["on_date"])["costs"] += e["charges"]
    return {"as_of": on, "first": min((e["on_date"] for e in events), default=None),
            "years": [{k: _r(v) if k != "start" else v for k, v in years[y].items()}
                      for y in sorted(years)],
            "limited_history": any(s in manual or not (quotes.get(s) or {}).get("spark_dates")
                                   for s in st.lots),
            "check_ledger": bool(st.errors)}


def compute_client(client: dict, events: list, settles: list, quotes: dict, manual: dict,
                   recs_by_id: dict, on: str, dates: list) -> dict:
    st = replay(events)
    pm = _price_map(events, quotes, manual, on)
    prices = pm["prices"]
    lv = _levels(st, prices)
    value = lv["mv"] + st.cash
    holdings = []
    day = 0.0
    for sym, lots in st.lots.items():
        q = sum(l[0] for l in lots)
        if q <= _EPS:
            continue
        cost = sum(l[0] * l[1] for l in lots)
        rec_lots = [l for l in lots if l[3]]
        rq = sum(l[0] for l in rec_lots)
        rec_avg = (sum(l[0] * l[3] for l in rec_lots) / rq) if rq > _EPS else None
        qt = (quotes or {}).get(sym) or {}
        p = prices.get(sym)
        val = q * p if p is not None else cost
        avg = cost / q
        prev = _num(qt.get("prev_close")) if pm["source"].get(sym) != "manual" else None
        # A lot bought today never saw yesterday's close: the move from there
        # to the buy price happened before it was owned, so its day starts at
        # what was paid, as the portfolio page (dayOpenPrice) counts it.
        dch = sum(l[0] * (p - (l[1] if l[2] >= on else prev)) for l in lots) if (p is not None and prev) else 0.0
        day += dch
        rec_ids = [l[4] for l in lots if l[4]]
        rec = recs_by_id.get(rec_ids[-1]) if rec_ids else None
        is_mf = is_mf_symbol(sym)
        mf_meta = _SAMPLE_MF_META.get(sym) if is_mf else None
        holdings.append({
            "symbol": sym, "name": qt.get("name") or (mf_meta["name"] if mf_meta else None),
            "asset_class": "mf" if is_mf else "equity",
            "sector": qt.get("sector") or (mf_meta["sector"] if mf_meta else ("Mutual Fund" if is_mf else ("Hand-priced" if sym in manual else None))),
            "amc": (qt.get("amc") or (mf_meta["amc"] if mf_meta else None)) if is_mf else None,
            "nav_date": qt.get("nav_date") if is_mf else None,
            "score": qt.get("score"), "label": qt.get("label"), "tone": qt.get("tone"),
            "qty": _r(q, 4), "avg": _r(avg), "cost": _r(cost), "rec_price": _r(rec_avg),
            "edge_pct": _r(100 * (rec_avg - avg) / rec_avg) if rec_avg else None,
            "ltp": _r(p), "prev_close": _r(prev), "change_pct": qt.get("change_pct") if prev else None,
            "value": _r(val), "pnl": _r(val - cost) if p is not None else None,
            "pnl_pct": _r(100 * (val / cost - 1)) if (p is not None and cost) else None,
            "day_change": _r(dch), "since_rec_pct": _r(100 * (p / rec_avg - 1)) if (p and rec_avg) else None,
            "rec_id": rec["id"] if rec else None, "target": rec["target"] if rec else None,
            "stop": rec["stop"] if rec else None, "first_date": lots[0][2],
            "priced": p is not None, "price_source": pm["source"].get(sym, "cost"),
            "spark": (qt.get("spark") or [])[-30:] if sym not in manual else [],
            "realised": _r(st.realised.get(sym, 0.0)),
            # The purchases the holding still draws on, for correcting one.
            "lots": [{"id": l[5], "qty": _r(l[0], 4), "price": _r(l[1]), "date": l[2], "rec_price": _r(l[3])}
                     for l in lots],
        })
    for h in holdings:
        h["weight"] = _r(100 * h["value"] / value) if value > 0 else None
    holdings.sort(key=lambda h: -(h["value"] or 0))
    closed = [{"symbol": s, "qty": _r(v["qty"], 4), "proceeds": _r(v["proceeds"]), "cost": _r(v["cost"]),
               "pnl": _r(v["proceeds"] - v["cost"]),
               "pnl_pct": _r(100 * (v["proceeds"] / v["cost"] - 1)) if v["cost"] else None,
               "held": st.qty(s) > _EPS}
              for s, v in st.sold.items()]
    closed.sort(key=lambda r: -(r["pnl"] or 0))
    sectors = {}
    for h in holdings:
        k = h["sector"] or "Other"
        sectors[k] = sectors.get(k, 0.0) + (h["value"] or 0)
    if st.cash > 0.5:
        sectors["Cash"] = st.cash
    sec = [{"sector": k, "value": _r(v), "weight": _r(100 * v / value) if value > 0 else None}
           for k, v in sorted(sectors.items(), key=lambda kv: -kv[1])]

    start = min([e["on_date"] for e in events] + [client["since"]]) if events else client["since"]
    days_all = max((_d(on) - _d(start)).days, 0)
    cd_all = capital_days(st, start, on)
    avg_cap = cd_all / days_all if days_all > 0 else st.capital
    profit = lv["total"]
    xr = xirr(st.flows + [(on, value)]) if st.flows and days_all >= 90 else None

    fee = client_fee(client, events, settles, prices, on, st=replay(events, until=on))
    alerts = []
    nm = client["name"]
    if client["status"] != "closed":
        if fee["overdue"] and fee["total"] and fee["total"] > 0.5:
            alerts.append({"kind": "overdue", "tone": "gold", "client_id": client["id"], "rank": 1,
                           "text": f"{nm}'s {client['terms']['period']} period ended {_nice(fee['next_due'])}. "
                                   f"{_inr(fee['total'])} to settle."})
        if (client["terms"]["share_pct"] and events and fee["to_hwm"]
                and fee["to_hwm"] > max(500.0, 0.002 * max(st.capital, 0.0))):
            alerts.append({"kind": "below_hwm", "tone": "rose", "client_id": client["id"], "rank": 4,
                           "text": f"{nm} is {_inr(fee['to_hwm'])} below the "
                                   f"{'high-water mark' if client['terms']['hwm'] else 'last settlement'}, "
                                   "so no profit share until it is made back."})
        for h in holdings:
            cap = client.get("stock_limit_pct") if h.get("asset_class") != "mf" else None
            if h["weight"] and h["weight"] > (cap or 30) and (cap or len(holdings) > 1):
                alerts.append({"kind": "concentration", "tone": "violet", "client_id": client["id"], "rank": 5,
                               "text": f"{h['symbol']} is {h['weight']:.0f}% of {nm}'s portfolio."})
        unp = [h["symbol"] for h in holdings if not h["priced"]]
        if unp:
            alerts.append({"kind": "unpriced", "tone": "slate", "client_id": client["id"], "rank": 6,
                           "text": f"No price for {', '.join(unp[:3])} in {nm}'s book, so valued at cost. "
                                   "Set a price if it is not listed."})
        if value > 0 and st.cash / value > 0.25 and st.cash > 10000:
            alerts.append({"kind": "cash", "tone": "blue", "client_id": client["id"], "rank": 7,
                           "text": f"{_inr(st.cash)} of {nm}'s money is idle in cash ({100 * st.cash / value:.0f}%)."})
    for s in settles:
        if s["status"] == "due" and s["amount"] > 0.5 and (_d(on) - _d(s["period_end"])).days > 15:
            alerts.append({"kind": "unpaid", "tone": "rose", "client_id": client["id"], "rank": 2,
                           "text": f"{_inr(s['amount'])} billed to {nm} for the period to "
                                   f"{_nice(s['period_end'])} is still unpaid.", "settlement_id": s["id"]})
    hist = _history(events, quotes, manual, dates) if dates and events else []
    ledger = [dict(e) for e in sorted(events, key=_sort_key, reverse=True)]
    for d, amt in st.topup_events:
        ledger.append({"id": None, "kind": "topup", "amount": _r(amt), "on_date": d, "auto": True,
                       "note": "Added automatically: the buy cost more than the cash on hand"})
    ledger.sort(key=lambda e: (e["on_date"], 0 if e.get("auto") else 1, e.get("id") or 0), reverse=True)
    for e in ledger:
        if e.get("rec_id") and e["rec_id"] in recs_by_id:
            e["rec_action"] = recs_by_id[e["rec_id"]]["action"]
    import wealth_insights
    out = dict(client)
    out.update(wealth_insights.client_extras(client, st, holdings, st.cash, value, quotes, manual, prices,
                                             on, dates, events=events, settles=settles))
    eq_val = sum((h["value"] or 0.0) for h in holdings if h.get("asset_class") != "mf")
    mf_val = sum((h["value"] or 0.0) for h in holdings if h.get("asset_class") == "mf")
    cash_val = max(st.cash, 0.0)
    asset_mix = {
        "equity": _r(eq_val), "mf": _r(mf_val), "cash": _r(cash_val),
        "equity_pct": _r(100 * eq_val / value, 1) if value > 0 else 0.0,
        "mf_pct": _r(100 * mf_val / value, 1) if value > 0 else 0.0,
        "cash_pct": _r(100 * cash_val / value, 1) if value > 0 else 0.0,
    }
    out.update({
        "mode": "capital" if st.deposits > 0 else "holdings",
        "value": _r(value), "mv": _r(lv["mv"]), "cash": _r(st.cash), "capital": _r(st.capital),
        "asset_mix": asset_mix,
        "deposits": _r(st.deposits), "withdrawals": _r(st.withdrawals), "topups": _r(st.topups),
        "profit": _r(profit), "booked": _r(lv["booked"]), "realised": _r(lv["realised"]),
        "unrealised": _r(lv["unrealised"]), "dividends": _r(st.dividends), "charges": _r(st.charges),
        "avg_capital": _r(avg_cap),
        "profit_pct": _r(100 * profit / avg_cap) if avg_cap and avg_cap > 1 else None,
        "xirr": _r(100 * xr) if xr is not None else None, "days": days_all,
        "day_change": _r(day), "day_pct": _r(100 * day / (value - day)) if value - day > 1 else None,
        "holdings": holdings, "closed": closed, "sectors": sec, "events": ledger,
        "settlements": list(reversed(settles)), "fee": fee, "alerts": alerts,
        "journey": _journey(st, events, on, manual, quotes or {}),
        "spark": {"dates": dates if hist else [], "values": hist},
        "errors": st.errors, "unpriced": _r(lv["unpriced"]),
    })
    return out


def compute_book(data: dict, quotes: dict, pending=None, on: str = None, market_open=False,
                 demo: bool = False) -> dict:
    """The whole desk, valued. Pure: rows and quotes in, a payload out."""
    on = on or today().isoformat()
    manual = data.get("prices") or {}
    recs_by_id = {r["id"]: r for r in data.get("recs") or []}
    dates = _ref_dates(quotes)
    clients = []
    for c in data["clients"]:
        clients.append(compute_client(c, data["events"].get(c["id"], []), data["settlements"].get(c["id"], []),
                                      quotes, manual, recs_by_id, on, dates))
    live = [c for c in clients if c["status"] != "closed"]

    def tot(k):
        return sum((c.get(k) or 0) for c in live)

    aum, day = tot("value"), tot("day_change")
    avg_cap = tot("avg_capital")
    eq_tot = sum((c.get("asset_mix") or {}).get("equity") or 0.0 for c in live)
    mf_tot = sum((c.get("asset_mix") or {}).get("mf") or 0.0 for c in live)
    cash_tot = max(tot("cash"), 0.0)
    totals = {"aum": _r(aum), "capital": _r(tot("capital")), "profit": _r(tot("profit")),
              "booked": _r(tot("booked")), "unrealised": _r(tot("unrealised")), "cash": _r(tot("cash")),
              "asset_mix": {
                  "equity": _r(eq_tot), "mf": _r(mf_tot), "cash": _r(cash_tot),
                  "equity_pct": _r(100 * eq_tot / aum, 1) if aum > 0 else 0.0,
                  "mf_pct": _r(100 * mf_tot / aum, 1) if aum > 0 else 0.0,
                  "cash_pct": _r(100 * cash_tot / aum, 1) if aum > 0 else 0.0,
              },
              "day_change": _r(day), "day_pct": _r(100 * day / (aum - day)) if aum - day > 1 else None,
              "profit_pct": _r(100 * tot("profit") / avg_cap) if avg_cap > 1 else None,
              "clients": len(clients), "active": sum(1 for c in clients if c["status"] == "active"),
              "paused": sum(1 for c in clients if c["status"] == "paused"),
              "closed": sum(1 for c in clients if c["status"] == "closed"),
              "accrued": _r(sum(c["fee"]["total"] or 0 for c in live)),
              "accrued_share": _r(sum(c["fee"]["share"] or 0 for c in live)),
              "accrued_fixed": _r(sum(c["fee"]["fixed"] or 0 for c in live)),
              "in_profit": sum(1 for c in live if (c["profit"] or 0) > 0),
              # What the commission is measured on, across the clients who pay one.
              "basis": (lambda b: "realised" if b == {"realised"} else "total" if b == {"total"} else
                        "mixed" if b else data["desk"]["terms"].get("basis", "total"))(
                  {c["terms"]["basis"] for c in live if c["terms"]["share_pct"]}),
              "below_hwm": sum(1 for c in live if (c["fee"]["to_hwm"] or 0) > 0.5)}
    # The book's own thirty sessions.
    if dates:
        vals = []
        for i in range(len(dates)):
            s = 0.0
            for c in live:
                v = c["spark"]["values"]
                if v and i < len(v) and v[i] is not None:
                    s += v[i]
            vals.append(round(s, 2))
        spark = {"dates": dates, "values": vals}
    else:
        spark = {"dates": [], "values": []}

    # What the book holds, across clients.
    exp = {}
    for c in live:
        for h in c["holdings"]:
            e = exp.setdefault(h["symbol"], {"symbol": h["symbol"], "name": h["name"], "sector": h["sector"],
                                             "value": 0.0, "qty": 0.0, "clients": [], "change_pct": h["change_pct"],
                                             "score": h["score"], "pnl": 0.0, "cost": 0.0})
            e["value"] += h["value"] or 0
            e["qty"] += h["qty"] or 0
            e["cost"] += h["cost"] or 0
            e["pnl"] += h["pnl"] or 0
            e["clients"].append({"id": c["id"], "name": c["name"], "color": c["color"]})
    exposures = sorted(exp.values(), key=lambda e: -e["value"])
    for e in exposures:
        e["weight"] = _r(100 * e["value"] / aum) if aum > 0 else None
        e["value"], e["qty"], e["pnl"], e["cost"] = _r(e["value"]), _r(e["qty"], 4), _r(e["pnl"]), _r(e["cost"])
        e["pnl_pct"] = _r(100 * e["pnl"] / e["cost"]) if e["cost"] else None
    sectors = {}
    for c in live:
        for s in c["sectors"]:
            sectors[s["sector"]] = sectors.get(s["sector"], 0.0) + (s["value"] or 0)
    sec = [{"sector": k, "value": _r(v), "weight": _r(100 * v / aum) if aum > 0 else None}
           for k, v in sorted(sectors.items(), key=lambda kv: -kv[1])]

    # Commission.
    today_d = _d(on)
    fy_s, fy_e = fy_of(today_d)
    all_settles = []
    names = {c["id"]: c for c in clients}
    for cid, ss in data["settlements"].items():
        for s in ss:
            row = dict(s)
            row.pop("detail", None)
            row["client_name"] = names.get(cid, {}).get("name", "")
            row["client_color"] = names.get(cid, {}).get("color", "gold")
            all_settles.append(row)
    all_settles.sort(key=lambda s: (s["period_end"], s["id"]), reverse=True)
    billed_fy = sum(s["amount"] for s in all_settles if s["status"] in ("due", "paid")
                    and fy_s <= _d(s["period_end"]) <= fy_e)
    paid_fy = sum(s["amount"] for s in all_settles if s["status"] == "paid" and s["paid_on"]
                  and fy_s <= _d(s["paid_on"]) <= fy_e)
    due = sum(s["amount"] for s in all_settles if s["status"] == "due")
    months = []
    y, m = today_d.year, today_d.month
    for _ in range(12):
        months.append(f"{y:04d}-{m:02d}")
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    months.reverse()
    mrows = []
    for mk in months:
        mrows.append({"month": mk,
                      "billed": _r(sum(s["amount"] for s in all_settles if s["status"] in ("due", "paid")
                                       and s["period_end"][:7] == mk)),
                      "received": _r(sum(s["amount"] for s in all_settles if s["status"] == "paid"
                                         and (s["paid_on"] or "")[:7] == mk))})
    # If every price moved by m: the accrued fee across the book.
    sens = []
    for mv_pct in (-20, -10, -5, 0, 5, 10, 20):
        total = 0.0
        for c in live:
            w = c["fee"]["whatif"]
            mm = fee_math(c["terms"], w["level"] + w["mv"] * mv_pct / 100, w["base"],
                          w["capital_days"], w["days"], flat_units=w.get("flat_units"))
            total += mm["total"]
        sens.append({"move": mv_pct, "fee": _r(total)})
    totals.update({"due": _r(due), "billed_fy": _r(billed_fy), "collected_fy": _r(paid_fy),
                   "fy_label": fy_label(today_d)})

    # Recommendations, live, with who acted on each.
    recs = []
    fills = {}
    for c in clients:
        for e in data["events"].get(c["id"], []):
            if e.get("rec_id"):
                fills.setdefault(e["rec_id"], []).append({
                    "client_id": c["id"], "name": c["name"], "color": c["color"], "kind": e["kind"],
                    "qty": e["qty"], "price": e["price"], "on_date": e["on_date"], "event_id": e["id"],
                    "slip_pct": _r(100 * (e["price"] / e["rec_price"] - 1)) if e.get("rec_price") else None})
    for r in data.get("recs") or []:
        lr = _rec_live(r, quotes)
        fl = fills.get(r["id"], [])
        lr["fills"] = fl
        q = sum(f["qty"] for f in fl if f["kind"] == r["action"])
        lr["filled_qty"] = _r(q, 4)
        lr["filled_value"] = _r(sum(f["qty"] * f["price"] for f in fl if f["kind"] == r["action"]))
        lr["avg_fill"] = _r(lr["filled_value"] / q) if q else None
        lr["holders"] = [{"id": c["id"], "name": c["name"], "color": c["color"]} for c in live
                         if any(h["symbol"] == r["symbol"] for h in c["holdings"])]
        recs.append(lr)
    judged = [r for r in recs if r["since_pct"] is not None]
    rec_stats = {"open": sum(1 for r in recs if r["status"] == "open"),
                 "closed": sum(1 for r in recs if r["status"] == "closed"),
                 "judged": len(judged),
                 "working": sum(1 for r in judged if r["since_pct"] > 0),
                 "targets": sum(1 for r in recs if r["state"] == "target"),
                 "stops": sum(1 for r in recs if r["state"] == "stop"),
                 "avg_pct": _r(sum(r["since_pct"] for r in judged) / len(judged)) if judged else None,
                 "best": max(judged, key=lambda r: r["since_pct"])["symbol"] if judged else None,
                 "worst": min(judged, key=lambda r: r["since_pct"])["symbol"] if judged else None}
    alerts = []
    for r in recs:
        if r["state"] in ("target", "stop") and r["status"] == "open":
            n = len(r["holders"])
            word = "target" if r["state"] == "target" else "stop"
            lvl = r["target"] if word == "target" else r["stop"]
            alerts.append({"kind": word, "tone": "green" if word == "target" else "rose", "rec_id": r["id"],
                           "rank": 0 if word == "stop" else 3,
                           "text": f"{r['symbol']} {'reached your target' if word == 'target' else 'hit your stop'} "
                                   f"of {_inr(lvl)}" + ((". 1 client holds it." if n == 1 else f". {n} clients hold it.")
                                                        if n else ".")})
    for c in clients:
        alerts.extend(c["alerts"])
    alerts.sort(key=lambda a: a.get("rank", 9))

    import wealth_insights
    book = {"clients": clients, "totals": totals, "spark": spark}
    insights = wealth_insights.build(book, on)
    for c in clients:
        c.pop("_series", None)
        c.pop("_flows", None)

    return {
        "insights": insights,
        "desk": data["desk"], "as_of": on, "market_open": bool(market_open), "pending": list(pending or []),
        "demo": demo, "totals": totals, "spark": spark, "clients": clients,
        "exposures": exposures[:40], "sectors": sec,
        "commission": {"months": mrows, "sensitivity": sens, "settlements": all_settles[:200]},
        "recs": recs, "rec_stats": rec_stats, "alerts": alerts[:40],
        "prices": [{"symbol": s, "price": v["price"], "as_of": v["as_of"]} for s, v in sorted(manual.items())],
        "limits": {"clients": MAX_CLIENTS, "events": MAX_EVENTS, "recs": MAX_RECS, "import": MAX_IMPORT},
        "vocab": {"colors": list(COLORS), "risks": list(RISKS), "statuses": list(STATUSES),
                  "periods": list(PERIODS), "registrations": [{"id": k, "label": v["label"], "hint": v["hint"]}
                                                             for k, v in REGISTRATIONS.items()]},
        "disclaimer": DISCLAIMER, "fee_note": FEE_NOTE,
    }


# ---------------------------------------------------------------------------
# A client's own view
# ---------------------------------------------------------------------------

# The manager's own working: notes, and their reading of a client's risk.
_PRIVATE = ("notes", "tags", "portal", "portal_hidden", "alerts", "errors", "health", "risk_fit", "concentration",
            "_series", "_flows")


def shared_with(email: str) -> list:
    """Portfolios a manager has chosen to show the person signed in as `email`."""
    addr = accounts.valid_email(email)
    if not addr:
        return []
    conn = _conn()
    # Match exact address and Gmail canonical equivalents (dots / +tags),
    # skipping any unsolicited desk the client chose to hide, capped at 50.
    gkey = accounts.gmail_key(addr) if hasattr(accounts, "gmail_key") else None
    # The address is matched in the query. It used to be matched after the
    # first 500 portal clients were taken, so everyone past them saw nothing.
    # A Gmail reader is compared with every Gmail client, spelling by spelling.
    who = "LOWER(TRIM(email))=?"
    if gkey:
        who = f"({who} OR LOWER(TRIM(email)) LIKE '%@gmail.com' OR LOWER(TRIM(email)) LIKE '%@googlemail.com')"
    rows = conn.execute(
        "SELECT * FROM wm_clients WHERE portal=1 AND status<>'closed' "
        f"AND COALESCE(portal_hidden, 0)=0 AND email IS NOT NULL AND {who} ORDER BY id", (addr,)
    ).fetchall()
    matched = []
    for r in rows:
        re_addr = accounts.valid_email(r["email"])
        if not re_addr:
            continue
        if re_addr == addr or (gkey and hasattr(accounts, "gmail_key") and accounts.gmail_key(re_addr) == gkey):
            matched.append(r)
            if len(matched) >= 50:
                break
    out = []
    for r in matched:
        desk = get_desk(r["user_id"])
        if desk:
            out.append({"user_id": r["user_id"], "client": _client_dict(r), "desk": desk})
    return out


def _shared_row_for_email(conn, email: str, client_id):
    addr = accounts.valid_email(email)
    if not addr:
        raise LookupError("No such shared portfolio.")
    try:
        cid = int(client_id)
    except (TypeError, ValueError):
        raise LookupError("No such shared portfolio.")
    row = conn.execute("SELECT * FROM wm_clients WHERE id=? AND portal=1 AND status<>'closed'", (cid,)).fetchone()
    if not row or not row["email"]:
        raise LookupError("No such shared portfolio.")
    re_addr = accounts.valid_email(row["email"])
    gkey = accounts.gmail_key(addr) if hasattr(accounts, "gmail_key") else None
    same = re_addr == addr or (gkey and hasattr(accounts, "gmail_key") and accounts.gmail_key(re_addr) == gkey)
    if not same:
        raise LookupError("No such shared portfolio.")
    return cid


def accept_shared(email: str, client_id: int) -> dict:
    """Explicit client consent: accept a manager's shared portfolio invite."""
    conn = _conn()
    with _tx_immediate(conn):
        cid = _shared_row_for_email(conn, email, client_id)
        conn.execute("UPDATE wm_clients SET portal_accepted=1, portal_hidden=0 WHERE id=?", (cid,))
    return {"accepted": cid}


def dismiss_shared(email: str, client_id: int) -> dict:
    """Let a signed-in client hide an unsolicited shared portfolio from their view
    without deleting any of the manager's data."""
    conn = _conn()
    with _tx_immediate(conn):
        cid = _shared_row_for_email(conn, email, client_id)
        conn.execute("UPDATE wm_clients SET portal_hidden=1, portal_accepted=0 WHERE id=?", (cid,))
    return {"hidden": cid}


def client_view(entry: dict, quotes: dict, on: str = None) -> dict:
    """One shared portfolio, valued, without the manager's private notes."""
    on = on or today().isoformat()
    conn = _conn()
    uid, c = entry["user_id"], entry["client"]
    if not c.get("portal_accepted"):
        keys = ("display_name", "firm", "reg_short", "registration")
        return {"accepted": False, "client": {"id": c["id"]},
                "desk": {k: entry["desk"].get(k) for k in keys}}
    events = _events_for(conn, uid, c["id"])
    settles = _settlements_for(conn, uid, c["id"])
    manual = _manual_prices(conn, uid)
    recs = {r["id"]: _rec_dict(r) for r in conn.execute("SELECT * FROM wm_recs WHERE user_id=?", (uid,))}
    view = compute_client(c, events, settles, quotes, manual, recs, on, _ref_dates(quotes))
    for k in _PRIVATE:
        view.pop(k, None)
    for s in view["settlements"]:
        s.pop("note", None)
    # A note on a trade is the manager's own working, not the client's statement.
    for e in view["events"]:
        if not e.get("auto"):
            e.pop("note", None)
    d = entry["desk"]
    desk_pub = {k: d[k] for k in ("display_name", "firm", "reg_label", "reg_short", "registration")}
    b = d.get("branding") or DEFAULT_BRANDING
    desk_pub["branding"] = {
        "tagline": b.get("tagline") or "",
        "logo_url": b.get("logo_url") or "",
        "accent": b.get("accent") or "gold",
        "gstin": b.get("gstin") or "",
        "address": b.get("address") or "",
        "upi_id": b.get("upi_id") or "",
        "upi_name": b.get("upi_name") or "",
        "footer_note": b.get("footer_note") or "",
        "white_label": bool(b.get("white_label")),
    }
    return {"desk": desk_pub, "client": view, "accepted": True}


def shared_symbols(entries: list) -> list:
    conn = _conn()
    syms = set()
    for en in entries:
        manual = _manual_prices(conn, en["user_id"])
        for e in _events_for(conn, en["user_id"], en["client"]["id"]):
            if e.get("symbol") and e["symbol"] not in manual:
                syms.add(e["symbol"])
    return sorted(syms)


# ---------------------------------------------------------------------------
# The sample desk
# ---------------------------------------------------------------------------

# Rough levels, used only when a live quote is not to hand, so the sample
# book never opens on a wall of dashes.
_SAMPLE_PRICE = {"RELIANCE": 1450, "HDFCBANK": 1950, "ICICIBANK": 1400, "TCS": 3300, "INFY": 1550,
                 "LT": 3700, "BHARTIARTL": 1950, "ITC": 420, "TITAN": 3500, "BAJFINANCE": 950,
                 "SUNPHARMA": 1700, "POLYCAB": 7000, "TRENT": 5000, "HAL": 4600, "SBIN": 850,
                 "MF:122639": 84.50, "MF:118989": 196.40}

_SAMPLE_MF_META = {
    "MF:122639": {"name": "Parag Parikh Flexi Cap Fund - Direct Plan - Growth",
                  "amc": "PPFAS Mutual Fund", "sector": "Flexi Cap MF"},
    "MF:118989": {"name": "HDFC Mid-Cap Opportunities Fund - Direct Plan - Growth",
                  "amc": "HDFC Mutual Fund", "sector": "Mid Cap MF"},
}

_SAMPLE_CLIENTS = [
    # name, code, city, risk, colour, months ago, terms, capital, tags
    ("Ayesha Kapoor", "AK-01", "Mumbai", "aggressive", "rose", 20,
     {"share_pct": 20, "hurdle_pct": 8, "hurdle_type": "hard", "hwm": True, "period": "quarterly"},
     2500000, ["HNI", "Growth"]),
    ("Rohan & Meera Shah", "RS-02", "Ahmedabad", "moderate", "blue", 14,
     {"share_pct": 15, "fixed_pct": 1.0, "hurdle_pct": 0, "hwm": True, "period": "half-yearly", "gst_pct": 18},
     1800000, ["Family"]),
    ("Dr. Vikram Iyer", "VI-03", "Chennai", "conservative", "green", 9,
     {"share_pct": 10, "hurdle_pct": 6, "hurdle_type": "soft", "hwm": True, "period": "quarterly"},
     1200000, ["Retirement"]),
    ("Sana Qureshi", "SQ-04", "Hyderabad", "aggressive", "violet", 5,
     {"share_pct": 25, "hurdle_pct": 0, "hwm": True, "basis": "realised", "period": "quarterly"},
     600000, ["New"]),
    ("Arjun Mehta", "AM-05", "Pune", "moderate", "gold", 11,
     {"share_pct": 20, "hurdle_pct": 10, "hurdle_type": "hard", "hwm": True, "period": "yearly"},
     900000, ["Salaried"]),
]

# client index, symbol, months ago, share of capital, buy at x·ltp, rec at x·ltp
_SAMPLE_BUYS = [
    (0, "RELIANCE", 19, .20, .86, .88), (0, "HAL", 16, .18, .70, .72), (0, "TRENT", 12, .16, 1.08, 1.05),
    (0, "BHARTIARTL", 10, .18, .80, .82), (0, "POLYCAB", 6, .14, .90, .92), (0, "MF:122639", 15, .10, .82, .82),
    (1, "HDFCBANK", 13, .22, .88, .90), (1, "ITC", 12, .15, 1.02, 1.00), (1, "TCS", 9, .20, 1.10, 1.08),
    (1, "LT", 7, .20, .90, .91), (1, "MF:122639", 11, .16, .84, .84),
    (2, "ICICIBANK", 8, .25, .92, .93), (2, "SUNPHARMA", 7, .22, .95, .95), (2, "ITC", 6, .18, 1.00, 1.01),
    (2, "HDFCBANK", 5, .15, .97, .97), (2, "MF:118989", 8, .15, .86, .86),
    (3, "TRENT", 4, .30, 1.15, 1.12), (3, "BAJFINANCE", 3, .30, .93, .94), (3, "HAL", 2, .28, .96, .95),
    (4, "INFY", 10, .22, 1.06, 1.05), (4, "TITAN", 9, .22, .90, .92), (4, "SBIN", 8, .22, .88, .90),
    (4, "MF:118989", 9, .18, .85, .85),
]


def _months_ago(n: int, ref: dt.date) -> str:
    y, m = ref.year, ref.month - n
    while m <= 0:
        m += 12
        y -= 1
    day = min(ref.day, 28)
    d = dt.date(y, m, day)
    while d.weekday() >= 5:
        d -= dt.timedelta(days=1)
    return d.isoformat()


# client index -> (name, target as a multiple of capital, years from now)
_SAMPLE_GOALS = {0: ("Retire at 50", 3.2, 8), 1: ("Children's education", 2.0, 5), 2: ("Retirement income", 1.25, 2)}


def _sample_goal(i: int, cap: float, ref: dt.date):
    g = _SAMPLE_GOALS.get(i)
    if not g:
        return None
    return {"name": g[0], "amount": float(round(cap * g[1], -5)), "by": dt.date(ref.year + g[2], 3, 31).isoformat()}


def sample_symbols() -> list:
    return sorted({b[1] for b in _SAMPLE_BUYS})


def sample_data(quotes: dict, on: str = None) -> dict:
    """An invented desk with five clients, built around today's prices so its
    gains and losses look like a real book's. Nothing here is stored."""
    ref = _d(on) if on else today()

    def px(sym):
        q = (quotes or {}).get(sym) or {}
        return _num(q.get("ltp")) or _SAMPLE_PRICE.get(sym, 1000)

    desk = {"display_name": "Nadia Rahman", "firm": "Rahman Wealth (sample desk)", "reg_kind": "pms",
            "registration": "INP000000000", "reg_label": REGISTRATIONS["pms"]["label"],
            "reg_short": "SEBI PMS", "terms": clean_terms({}), "terms_label": terms_label(clean_terms({})),
            "branding": clean_branding({
                "tagline": "Long-term Indian equity & mutual fund wealth management",
                "gstin": "27AABCR1234F1Z5", "state_code": "27",
                "address": "Suite 1402, One BKC, Bandra Kurla Complex, Mumbai 400051",
                "sac_code": "997152", "invoice_prefix": "RW",
                "upi_id": "rahmanwealth@icici", "upi_name": "Rahman Wealth Advisors",
                "white_label": True,
            }),
            "created_at": ref.isoformat(), "notes": []}
    clients, events, settles = [], {}, {}
    eid = 1
    for i, (name, code, city, risk, color, ago, terms, cap, tags) in enumerate(_SAMPLE_CLIENTS):
        cid = i + 1
        t = clean_terms(terms)
        since = _months_ago(ago, ref)
        clients.append({"id": cid, "code": code, "name": name, "email": "", "phone": "", "city": city,
                        "risk": risk, "status": "active", "color": color, "since": since, "terms": t,
                        "terms_label": terms_label(t), "tags": tags, "portal": False,
                        "notes": "Sample client. Sign in and set up your desk to add your own.",
                        "report_comment": {"text": "Before adding to Reliance, "
                                           "we will review its portfolio weight and compare the tax cost of trimming "
                                           "with the benefit of keeping cash available for your retirement goal.",
                                           "on": ref.isoformat()} if i == 0 else {},
                        "goal": _sample_goal(i, cap, ref), "created_at": since})
        events[cid] = [{"id": eid, "client_id": cid, "kind": "deposit", "symbol": None, "qty": None,
                        "price": None, "amount": float(cap), "charges": 0.0, "rec_id": None,
                        "rec_price": None, "on_date": since, "note": "Opening capital"}]
        eid += 1
        settles[cid] = []
    recs = []
    rid = 1
    rec_for = {}
    for ci, sym, ago, frac, buy_x, rec_x in _SAMPLE_BUYS:
        p = px(sym)
        on_d = _months_ago(ago, ref)
        if sym not in rec_for:
            rp = round(p * rec_x, 1)
            recs.append({"id": rid, "symbol": sym, "action": "buy", "price": rp,
                         "target": round(rp * 1.28, 1), "stop": round(rp * 0.88, 1), "on_date": on_d,
                         "horizon": "12 to 18 months", "thesis": "Sample call.", "status": "open",
                         "closed_on": None, "close_price": None, "created_at": on_d})
            rec_for[sym] = recs[-1]
            rid += 1
        rec = rec_for[sym]
        bp = round(rec["price"] * buy_x / rec_x, 2)
        cap = _SAMPLE_CLIENTS[ci][7]
        qty = max(1, math.floor(cap * frac / bp))
        events[ci + 1].append({"id": eid, "client_id": ci + 1, "kind": "buy", "symbol": sym, "qty": float(qty),
                               "price": bp, "amount": None, "charges": round(qty * bp * 0.0012, 2),
                               "rec_id": rec["id"], "rec_price": rec["price"], "on_date": on_d, "note": None})
        eid += 1
    # A booked profit and a dividend, so the ledger shows every kind of line.
    ev0 = [e for e in events[1] if e.get("symbol") == "HAL"][0]
    events[1].append({"id": eid, "client_id": 1, "kind": "sell", "symbol": "HAL", "qty": math.floor(ev0["qty"] / 3),
                      "price": round(px("HAL") * 0.97, 2), "amount": None, "charges": 180.0, "rec_id": None,
                      "rec_price": None, "on_date": _months_ago(2, ref), "note": "Booked a third"})
    eid += 1
    # Three more sales in the last fortnight, not yet billed, so the sample
    # desk has profit freshly booked to congratulate a client on.
    for cid, sym, part, x, ago in ((1, "BHARTIARTL", 4, 0.99, 6), (2, "HDFCBANK", 5, 1.0, 9), (5, "TITAN", 4, 0.98, 3)):
        held = [e for e in events[cid] if e.get("symbol") == sym and e["kind"] == "buy"][0]
        d = ref - dt.timedelta(days=ago)
        while d.weekday() >= 5:
            d -= dt.timedelta(days=1)
        events[cid].append({"id": eid, "client_id": cid, "kind": "sell", "symbol": sym,
                            "qty": float(max(1, math.floor(held["qty"] / part))), "price": round(px(sym) * x, 2),
                            "amount": None, "charges": 120.0, "rec_id": None, "rec_price": None,
                            "on_date": d.isoformat(), "note": "Booked part"})
        eid += 1
    events[2].append({"id": eid, "client_id": 2, "kind": "dividend", "symbol": None, "qty": None, "price": None,
                      "amount": 4250.0, "charges": 0.0, "rec_id": None, "rec_price": None,
                      "on_date": _months_ago(3, ref), "note": "ITC final dividend"})
    eid += 1
    # Two periods already settled for most clients, each measured from the one
    # before it, at profit levels below today's — so the high-water mark, the
    # invoices and this quarter's accrual all have something to show.
    data = {"desk": desk, "clients": clients, "events": events, "settlements": settles, "recs": recs, "prices": {}}
    first = compute_book(data, quotes, on=ref.isoformat(), demo=True)
    sid = 1
    plan = {1: (0.52, 0.80), 2: (0.70,), 3: (0.45, 0.76), 5: (0.66,)}
    for c in first["clients"]:
        fracs = plan.get(c["id"])
        if not fracs or not c["profit"] or c["profit"] <= 0:
            continue
        period = c["terms"]["period"]
        # The boundaries before today, oldest first.
        ends, d = [], _d(c["since"])
        while True:
            e = next_due(d.isoformat(), period)
            if e >= ref.isoformat():
                break
            ends.append(e)
            d = _d(e)
        ends = ends[-len(fracs):]
        start, hwm = c["since"], 0.0
        for k, (end, frac) in enumerate(zip(ends, fracs)):
            lvl = round(c["profit"] * frac, 2)
            st = replay(events[c["id"]], until=end)
            m = fee_math(c["terms"], lvl, hwm, capital_days(st, start, end), (_d(end) - _d(start)).days)
            fee = round(m["total"], 2)
            last = k == len(ends) - 1
            unpaid = last and c["id"] == 3
            settles[c["id"]].append({
                "id": sid, "client_id": c["id"], "period_start": start, "period_end": end,
                "level_total": lvl, "level_realised": round(c["booked"] or 0, 2), "computed": fee,
                "amount": fee, "gst": round(m["gst"], 2),
                "status": "nil" if fee < 0.5 else ("due" if unpaid else "paid"),
                "paid_on": None if (fee < 0.5 or unpaid) else (_d(end) + dt.timedelta(days=9 + k)).isoformat(),
                "note": None, "detail": {}, "created_at": end})
            sid += 1
            hwm, start = max(hwm, lvl), end
    return data
