"""
Wealth desk: who else may open a desk, moving a desk to another email, and
a file that carries a whole desk.

THREE WAYS A DESK LEAVES ONE PAIR OF HANDS

  share     The owner lets another email in. A VIEWER reads everything and
            changes nothing; a PARTNER works the desk as the owner does
            (clients, trades, calls, settlements) but cannot share it, move
            it, restore into it or close it. They sign in with that email
            and the desk is there.

  move      The owner hands the WHOLE desk to another email: every client,
            ledger entry, call, settlement and hand-set price. It is offered,
            not pushed: the desk stays exactly where it is until the person
            who signs in with that email accepts. A mistyped address
            therefore moves nothing, and nobody can be handed a book they
            did not ask for. On acceptance every row is re-keyed to the new
            account in one transaction. Nothing is copied and nothing of
            the book is deleted.

            WHO CAN OPEN IT AFTERWARDS is the new owner's decision and
            nobody else's. The people the old owner had let in do not come
            across: a seat on a desk is the owner's word, and the owner has
            changed. The old owner can ASK to keep a seat; it is granted
            only when the person accepting says yes to it. Otherwise a
            desk handed to somebody who already runs one would let a
            stranger, chosen by the sender, into clients that were never
            the sender's.

            Where the receiving account already runs a desk, the two are
            merged: the incoming clients join it (a client code already in
            use gets a suffix), and the incoming desk's profile is kept on
            the record of the move.

  file      A backup: the desk as one JSON document. Restoring it ADDS what
            is in the file (to a new account, it also sets the desk up), and
            never changes or removes what is already there.

AN ACTIVITY TRAIL
Once two people can change a book, "who did that?" needs an answer. Every
write through the routes is noted: who, what, when.

WHAT IS NEVER DONE HERE
No row of a ledger is deleted by sharing or moving. Removing a person's
access removes one row of wm_members and nothing else.
"""
from __future__ import annotations

import json

import accounts
import wealth as W
import wealth_research as WR

ROLES = ("viewer", "partner")
ROLE_LABEL = {"owner": "Owner", "partner": "Partner", "viewer": "Viewer"}
MAX_MEMBERS = 12
MAX_ACTIVITY = 5000            # rows kept per desk; the oldest go first
BACKUP_FORMAT = "altaha-wealth-desk"
BACKUP_VERSION = 1

SCHEMA = """
CREATE TABLE IF NOT EXISTS wm_members (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id    INTEGER NOT NULL,          -- the desk: its owner's account
  email      TEXT NOT NULL,             -- who is let in, as it was typed
  email_key  TEXT NOT NULL,             -- one key for every spelling of the inbox
  role       TEXT NOT NULL,             -- viewer | partner
  note       TEXT,
  invited_by TEXT,
  created_at TEXT NOT NULL,
  last_seen  TEXT,
  UNIQUE (user_id, email_key)
);
CREATE INDEX IF NOT EXISTS idx_wm_members_key ON wm_members(email_key);
CREATE TABLE IF NOT EXISTS wm_transfers (
  id           INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id      INTEGER NOT NULL,        -- the desk being handed over
  from_email   TEXT NOT NULL,
  to_email     TEXT NOT NULL,
  to_key       TEXT NOT NULL,
  keep_role    TEXT,                    -- what the old owner keeps: '' | viewer | partner
  note         TEXT,
  status       TEXT NOT NULL,           -- pending | accepted | declined | cancelled
  created_at   TEXT NOT NULL,
  decided_at   TEXT,
  to_user_id   INTEGER,
  moved        TEXT                     -- JSON: what moved, once accepted
);
CREATE INDEX IF NOT EXISTS idx_wm_transfers_to ON wm_transfers(to_key, status);
CREATE INDEX IF NOT EXISTS idx_wm_transfers_desk ON wm_transfers(user_id, status);
CREATE TABLE IF NOT EXISTS wm_activity (
  id        INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id   INTEGER NOT NULL,
  actor     TEXT NOT NULL,
  verb      TEXT NOT NULL,
  detail    TEXT,
  client_id INTEGER,
  at        TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_wm_activity_desk ON wm_activity(user_id, id);
"""

def _conn():
    conn = W._conn()
    if getattr(W._local, "share_ready", None) is not conn:
        conn.executescript(SCHEMA)
        W._local.share_ready = conn
    return conn


def email_key(email) -> str:
    """One key per inbox: a Gmail address without its dots and +tag, any
    other address as it is. So an invitation typed "a.b@gmail.com" reaches
    the person whose account is "ab@gmail.com"."""
    addr = accounts.valid_email(email)
    if not addr:
        return ""
    return accounts.gmail_key(addr) or addr


def _email(raw, field="Email") -> str:
    addr = accounts.valid_email(raw)
    if not addr:
        raise ValueError(f"{field}: that does not look like an email address.")
    return addr


# ---------------------------------------------------------------------------
# Who may open a desk
# ---------------------------------------------------------------------------

def _member_dict(row) -> dict:
    return {"id": row["id"], "email": row["email"], "role": row["role"],
            "role_label": ROLE_LABEL.get(row["role"], row["role"]), "note": row["note"] or "",
            "invited_by": row["invited_by"] or "", "created_at": row["created_at"],
            "last_seen": row["last_seen"]}


def members(user_id: int) -> list:
    return [_member_dict(r) for r in _conn().execute(
        "SELECT * FROM wm_members WHERE user_id=? ORDER BY created_at, id", (user_id,))]


def _owner_email(conn, user_id: int) -> str:
    row = conn.execute("SELECT email FROM users WHERE id=?", (user_id,)).fetchone()
    return row["email"] if row else ""


def add_member(user_id: int, payload: dict, by: str = "") -> dict:
    """Let another email into the desk, or change the role of one already in."""
    W._require_desk(user_id)
    payload = payload if isinstance(payload, dict) else {}
    addr = _email(payload.get("email"))
    role = str(payload.get("role") or "viewer").strip().lower()
    if role not in ROLES:
        raise ValueError("Access must be viewer or partner.")
    conn = _conn()
    key = email_key(addr)
    if key == email_key(_owner_email(conn, user_id)):
        raise ValueError("That is the desk's own email. It already has every right.")
    note = W._text(payload.get("note"), 80) or None
    have = conn.execute("SELECT * FROM wm_members WHERE user_id=? AND email_key=?", (user_id, key)).fetchone()
    if not have:
        n = conn.execute("SELECT COUNT(*) AS n FROM wm_members WHERE user_id=?", (user_id,)).fetchone()["n"]
        if n >= MAX_MEMBERS:
            raise ValueError(f"A desk can be shared with up to {MAX_MEMBERS} people.")
    with conn:
        if have:
            conn.execute("UPDATE wm_members SET role=?, note=COALESCE(?, note) WHERE id=?",
                         (role, note, have["id"]))
            mid = have["id"]
        else:
            mid = conn.execute(
                "INSERT INTO wm_members(user_id, email, email_key, role, note, invited_by, created_at) "
                "VALUES(?,?,?,?,?,?,?)", (user_id, addr, key, role, note, by or None, W._now_iso())).lastrowid
    return _member_dict(conn.execute("SELECT * FROM wm_members WHERE id=?", (mid,)).fetchone())


def _member_row(conn, user_id, member_id):
    try:
        mid = int(member_id)
    except (TypeError, ValueError):
        raise LookupError("Nobody by that id has access to this desk.")
    row = conn.execute("SELECT * FROM wm_members WHERE id=? AND user_id=?", (mid, user_id)).fetchone()
    if not row:
        raise LookupError("Nobody by that id has access to this desk.")
    return row


def update_member(user_id: int, member_id, payload: dict) -> dict:
    conn = _conn()
    row = _member_row(conn, user_id, member_id)
    role = str((payload or {}).get("role") or row["role"]).strip().lower()
    if role not in ROLES:
        raise ValueError("Access must be viewer or partner.")
    with conn:
        conn.execute("UPDATE wm_members SET role=? WHERE id=?", (role, row["id"]))
    return _member_dict(conn.execute("SELECT * FROM wm_members WHERE id=?", (row["id"],)).fetchone())


def remove_member(user_id: int, member_id) -> dict:
    """Take one person's access away. Their own account, and the desk, are untouched."""
    conn = _conn()
    row = _member_row(conn, user_id, member_id)
    with conn:
        conn.execute("DELETE FROM wm_members WHERE id=?", (row["id"],))
    return {"removed": row["email"]}


def leave(owner_id: int, email: str) -> dict:
    """A member walks away from a desk shared with them."""
    conn = _conn()
    with conn:
        n = conn.execute("DELETE FROM wm_members WHERE user_id=? AND email_key=?",
                         (int(owner_id), email_key(email))).rowcount
    if not n:
        raise LookupError("That desk is not shared with you.")
    return {"left": int(owner_id)}


def role_for(owner_id, email: str):
    """viewer | partner | None: what `email` may do on the desk owner_id runs."""
    try:
        oid = int(owner_id)
    except (TypeError, ValueError):
        return None
    key = email_key(email)
    if not key:
        return None
    row = _conn().execute("SELECT role FROM wm_members WHERE user_id=? AND email_key=?", (oid, key)).fetchone()
    if not row or not W.has_desk(oid):
        return None
    return row["role"] if row["role"] in ROLES else None


def touch(owner_id: int, email: str) -> None:
    """Note that a member opened the desk. Never a reason to fail a request."""
    try:
        conn = _conn()
        with conn:
            conn.execute("UPDATE wm_members SET last_seen=? WHERE user_id=? AND email_key=?",
                         (W._now_iso(), int(owner_id), email_key(email)))
    except Exception:
        pass


def desks_for(email: str) -> list:
    """Desks other people have let this email into."""
    key = email_key(email)
    if not key:
        return []
    conn = _conn()
    out = []
    for r in conn.execute("SELECT * FROM wm_members WHERE email_key=? ORDER BY created_at, id", (key,)):
        desk = W.get_desk(r["user_id"])
        if not desk:
            continue
        n = conn.execute("SELECT COUNT(*) AS n FROM wm_clients WHERE user_id=?", (r["user_id"],)).fetchone()["n"]
        out.append({"owner_id": r["user_id"], "display_name": desk["display_name"], "firm": desk["firm"],
                    "role": r["role"], "role_label": ROLE_LABEL.get(r["role"], r["role"]),
                    "owner_email": _owner_email(conn, r["user_id"]), "clients": n})
    return out


# ---------------------------------------------------------------------------
# Moving a desk to another email
# ---------------------------------------------------------------------------

def _counts(conn, user_id: int) -> dict:
    out = {}
    for name, table in (("clients", "wm_clients"), ("entries", "wm_events"), ("calls", "wm_recs"),
                        ("settlements", "wm_settlements"), ("prices", "wm_prices")):
        out[name] = conn.execute(f"SELECT COUNT(*) AS n FROM {table} WHERE user_id=?", (user_id,)).fetchone()["n"]
    return out


def _transfer_dict(conn, row, with_desk=True) -> dict:
    out = {"id": row["id"], "from_email": row["from_email"], "to_email": row["to_email"],
           "keep_role": row["keep_role"] or "", "note": row["note"] or "", "status": row["status"],
           "created_at": row["created_at"], "decided_at": row["decided_at"],
           "moved": W._jl(row["moved"], {}) or None}
    if with_desk and row["status"] == "pending":
        desk = W.get_desk(row["user_id"]) or {}
        out["desk"] = {"display_name": desk.get("display_name", ""), "firm": desk.get("firm", "")}
        out["counts"] = _counts(conn, row["user_id"])
        # How many people the present owner has let in. Their access ends
        # with the move, and both sides are told so.
        out["seats"] = conn.execute("SELECT COUNT(*) AS n FROM wm_members WHERE user_id=?",
                                    (row["user_id"],)).fetchone()["n"]
    return out


def outgoing(user_id: int):
    """The move this desk's owner has offered and nobody has answered yet."""
    conn = _conn()
    row = conn.execute("SELECT * FROM wm_transfers WHERE user_id=? AND status='pending' ORDER BY id DESC",
                       (user_id,)).fetchone()
    return _transfer_dict(conn, row) if row else None


def incoming(email: str) -> list:
    """Desks somebody is offering to the person signed in as `email`."""
    key = email_key(email)
    if not key:
        return []
    conn = _conn()
    out = []
    for r in conn.execute("SELECT * FROM wm_transfers WHERE to_key=? AND status='pending' ORDER BY id", (key,)):
        if W.has_desk(r["user_id"]):
            out.append(_transfer_dict(conn, r))
    return out


def history(user_id: int, email: str, limit: int = 10) -> list:
    """Moves this account has been part of, newest first."""
    conn = _conn()
    key = email_key(email)
    rows = conn.execute(
        "SELECT * FROM wm_transfers WHERE status<>'pending' AND (user_id=? OR to_user_id=? OR to_key=?) "
        "ORDER BY id DESC LIMIT ?", (user_id, user_id, key, int(limit))).fetchall()
    return [_transfer_dict(conn, r, with_desk=False) for r in rows]


def start_transfer(user_id: int, payload: dict) -> dict:
    """Offer the whole desk to another email. Nothing moves until they accept."""
    W._require_desk(user_id)
    payload = payload if isinstance(payload, dict) else {}
    conn = _conn()
    me = _owner_email(conn, user_id)
    addr = _email(payload.get("email"), "Their email")
    if email_key(addr) == email_key(me):
        raise ValueError("That is the email this desk is already on.")
    again = _email(payload.get("confirm_email") or addr, "Their email, typed again")
    if email_key(again) != email_key(addr):
        raise ValueError("The two email addresses do not match.")
    keep = str(payload.get("keep_role") or "").strip().lower()
    if keep not in ("",) + ROLES:
        raise ValueError("Keep my access: none, viewer or partner.")
    if conn.execute("SELECT 1 FROM wm_transfers WHERE user_id=? AND status='pending'", (user_id,)).fetchone():
        raise ValueError("This desk is already waiting to be accepted by somebody. Cancel that first.")
    with conn:
        tid = conn.execute(
            "INSERT INTO wm_transfers(user_id, from_email, to_email, to_key, keep_role, note, status, created_at) "
            "VALUES(?,?,?,?,?,?,'pending',?)",
            (user_id, me, addr, email_key(addr), keep, W._text(payload.get("note"), 200) or None,
             W._now_iso())).lastrowid
    return _transfer_dict(conn, conn.execute("SELECT * FROM wm_transfers WHERE id=?", (tid,)).fetchone())


def cancel_transfer(user_id: int) -> dict:
    conn = _conn()
    with conn:
        n = conn.execute("UPDATE wm_transfers SET status='cancelled', decided_at=? "
                         "WHERE user_id=? AND status='pending'", (W._now_iso(), user_id)).rowcount
    if not n:
        raise LookupError("No move is waiting on this desk.")
    return {"cancelled": n}


def _pending_for(conn, transfer_id, email: str):
    try:
        tid = int(transfer_id)
    except (TypeError, ValueError):
        raise LookupError("No such offer.")
    row = conn.execute("SELECT * FROM wm_transfers WHERE id=? AND status='pending'", (tid,)).fetchone()
    # Not addressed to this person reads the same as not there.
    if not row or row["to_key"] != email_key(email):
        raise LookupError("No such offer.")
    return row


def incoming_active_clients(transfer_id, email: str) -> int:
    """How many clients that are not closed an offer made to this person
    would bring, for the plan's client limit when two desks are merged."""
    conn = _conn()
    row = _pending_for(conn, transfer_id, email)
    return conn.execute("SELECT COUNT(*) AS n FROM wm_clients WHERE user_id=? AND status<>'closed'",
                        (row["user_id"],)).fetchone()["n"]


def decline_transfer(transfer_id, email: str) -> dict:
    conn = _conn()
    row = _pending_for(conn, transfer_id, email)
    with conn:
        conn.execute("UPDATE wm_transfers SET status='declined', decided_at=? WHERE id=?",
                     (W._now_iso(), row["id"]))
    return {"declined": row["id"]}


def _free_code(conn, user_id: int, code: str, taken: set) -> str:
    """`code`, or `code` with the smallest suffix nobody on the desk has."""
    def used(c):
        return c in taken or conn.execute("SELECT 1 FROM wm_clients WHERE user_id=? AND code=?",
                                          (user_id, c)).fetchone() is not None
    if not used(code):
        return code
    n = 2
    while True:
        tail = f"-{n}"
        cand = code[:16 - len(tail)] + tail          # a code is at most 16 characters
        if not used(cand):
            return cand
        n += 1


def accept_transfer(transfer_id, user: dict, merge: bool = False, keep=None) -> dict:
    """The person the desk was offered to takes it. Every row is re-keyed to
    their account in one transaction: all of it moves, or none of it does.

    `keep` is the new owner's answer to the old owner's request for a seat:
    True grants it, False refuses it. Left unsaid, it is granted on a plain
    move (the desk was theirs, and the offer said so) and refused on a merge,
    where it would open clients the old owner never had."""
    conn = _conn()
    row = _pending_for(conn, transfer_id, user["email"])
    old, new = row["user_id"], user["id"]
    if old == new:
        raise ValueError("This desk is already on this account.")
    src = W.get_desk(old)
    if not src:
        raise LookupError("That desk is no longer there.")
    mine = W.has_desk(new)
    if mine and not merge:
        raise ValueError("You already run a desk on this account. Accept with merge to add "
                         "the incoming clients to it; nothing on either desk is removed.")
    counts = _counts(conn, old)
    if mine:
        have = conn.execute("SELECT COUNT(*) AS n FROM wm_clients WHERE user_id=?", (new,)).fetchone()["n"]
        if have + counts["clients"] > W.MAX_CLIENTS:
            raise ValueError(f"Together the two desks would hold {have + counts['clients']} clients; "
                             f"a desk holds up to {W.MAX_CLIENTS}.")
    grant = row["keep_role"] in ROLES and (bool(keep) if keep is not None else not mine)
    now = W._now_iso()
    renamed = {}
    with conn:
        # Claim the offer before anything moves. An offer withdrawn a moment
        # ago, or accepted twice at once, changes no row here and stops.
        if not conn.execute("UPDATE wm_transfers SET status='accepted', decided_at=?, to_user_id=? "
                            "WHERE id=? AND status='pending'", (now, new, row["id"])).rowcount:
            raise LookupError("No such offer.")
        taken = set()
        for c in conn.execute("SELECT id, code FROM wm_clients WHERE user_id=? ORDER BY id", (old,)).fetchall():
            code = _free_code(conn, new, c["code"], taken)
            taken.add(code)
            if code != c["code"]:
                renamed[c["code"]] = code
            conn.execute("UPDATE wm_clients SET user_id=?, code=?, updated_at=? WHERE id=?",
                         (new, code, now, c["id"]))
        for table in ("wm_events", "wm_settlements", "wm_recs", "wm_activity", "wm_research"):
            conn.execute(f"UPDATE {table} SET user_id=? WHERE user_id=?", (new, old))
        # The GST invoices already issued and the model portfolios belong to
        # the desk and go with it. Left behind, an invoiced settlement could
        # not be opened again (its number was taken) and the models were gone.
        # wealth_billing makes these tables on first use, so they may not exist.
        made = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' "
                                                "AND name IN ('wm_invoices', 'wm_models')")}
        for table in ("wm_invoices", "wm_models"):
            if table in made:
                conn.execute(f"UPDATE {table} SET user_id=? WHERE user_id=?", (new, old))
        # A hand-set price the receiving desk already has stands; the rest come over.
        conn.execute("INSERT OR IGNORE INTO wm_prices(user_id, symbol, price, as_of) "
                     "SELECT ?, symbol, price, as_of FROM wm_prices WHERE user_id=?", (new, old))
        conn.execute("DELETE FROM wm_prices WHERE user_id=?", (old,))
        # The seats the old owner gave out end with their ownership. Who may
        # open this desk now is for its new owner to say.
        dropped = [m["email"] for m in conn.execute("SELECT email FROM wm_members WHERE user_id=?", (old,))]
        conn.execute("DELETE FROM wm_members WHERE user_id=?", (old,))
        if mine:
            # Two desks become one. The incoming profile is kept on the record.
            conn.execute("DELETE FROM wm_desks WHERE user_id=?", (old,))
        else:
            conn.execute("UPDATE wm_desks SET user_id=?, updated_at=? WHERE user_id=?", (new, now, old))
        if grant:
            key = email_key(row["from_email"])
            conn.execute("DELETE FROM wm_members WHERE user_id=? AND email_key=?", (new, key))
            conn.execute("INSERT INTO wm_members(user_id, email, email_key, role, note, invited_by, created_at) "
                         "VALUES(?,?,?,?,?,?,?)", (new, row["from_email"], key, row["keep_role"],
                                                   "Ran this desk before", user["email"], now))
        moved = dict(counts, merged=bool(mine), renamed=renamed, kept=row["keep_role"] if grant else "",
                     access_ended=dropped,
                     profile={k: src[k] for k in ("display_name", "firm", "reg_kind", "registration", "terms")})
        conn.execute("UPDATE wm_transfers SET moved=? WHERE id=?", (json.dumps(moved), row["id"]))
        # Any other offer on the old desk has nothing left to offer.
        conn.execute("UPDATE wm_transfers SET status='cancelled', decided_at=? WHERE user_id=? AND status='pending'",
                     (now, old))
    log(new, user["email"], "Took over the desk", f"from {row['from_email']}: "
        f"{counts['clients']} clients, {counts['entries']} ledger entries")
    return {"accepted": row["id"], "moved": moved, "desk": W.get_desk(new)}


# ---------------------------------------------------------------------------
# The activity trail
# ---------------------------------------------------------------------------

def log(user_id: int, actor: str, verb: str, detail: str = "", client_id=None) -> None:
    """Note one change. Never a reason for the change itself to fail."""
    try:
        conn = _conn()
        with conn:
            cur = conn.execute(
                "INSERT INTO wm_activity(user_id, actor, verb, detail, client_id, at) VALUES(?,?,?,?,?,?)",
                (int(user_id), W._text(actor, 254) or "?", W._text(verb, 60), W._text(detail, 240) or None,
                 client_id if isinstance(client_id, int) else None, W._now_iso()))
            if cur.lastrowid % 200 == 0:
                conn.execute("DELETE FROM wm_activity WHERE user_id=? AND id NOT IN "
                             "(SELECT id FROM wm_activity WHERE user_id=? ORDER BY id DESC LIMIT ?)",
                             (int(user_id), int(user_id), MAX_ACTIVITY))
    except Exception as e:                                    # pragma: no cover
        print(f"[wealth] activity: {type(e).__name__}: {e}", flush=True)


def activity(user_id: int, limit: int = 60) -> list:
    limit = max(1, min(int(limit or 60), 300))
    return [{"id": r["id"], "actor": r["actor"], "verb": r["verb"], "detail": r["detail"] or "",
             "client_id": r["client_id"], "at": r["at"]}
            for r in _conn().execute("SELECT * FROM wm_activity WHERE user_id=? ORDER BY id DESC LIMIT ?",
                                     (user_id, limit))]


def sharing(user_id: int) -> dict:
    """Everything the Share window shows the owner."""
    conn = _conn()
    me = _owner_email(conn, user_id)
    return {"owner_email": me, "members": members(user_id), "outgoing": outgoing(user_id),
            "history": history(user_id, me), "counts": _counts(conn, user_id),
            "limits": {"members": MAX_MEMBERS}, "roles": [
                {"id": "viewer", "label": "Viewer", "hint": "Sees everything, changes nothing."},
                {"id": "partner", "label": "Partner",
                 "hint": "Works the desk with you: clients, trades, calls and settlements. "
                         "Cannot share, move or close it."}]}


def forget_desk(conn, user_id: int) -> None:
    """Called inside delete_desk's transaction: a closed desk has no members,
    no offer outstanding and no trail."""
    for table in ("wm_members", "wm_activity"):
        conn.execute(f"DELETE FROM {table} WHERE user_id=?", (user_id,))
    conn.execute("UPDATE wm_transfers SET status='cancelled', decided_at=? WHERE user_id=? AND status='pending'",
                 (W._now_iso(), user_id))
    # Deleting a desk is real: the record of a move that brought it here
    # keeps the dates and nothing about the desk.
    conn.execute("UPDATE wm_transfers SET moved=NULL WHERE to_user_id=? AND status='accepted'", (user_id,))


# ---------------------------------------------------------------------------
# A desk as one file
# ---------------------------------------------------------------------------

def export_desk(user_id: int) -> dict:
    """The whole desk as one document: enough to rebuild it on any account."""
    data = W.load(user_id)
    if not data:
        raise PermissionError("Set up your wealth desk first.")
    desk = data["desk"]
    clients = []
    for c in data["clients"]:
        clients.append({
            "ref": c["id"], "code": c["code"], "name": c["name"], "email": c["email"], "phone": c["phone"],
            "city": c["city"], "risk": c["risk"], "status": c["status"], "color": c["color"],
            "since": c["since"], "terms": c["terms"], "tags": c["tags"], "notes": c["notes"],
            "portal": c["portal"], "goal": c.get("goal"), "stock_limit_pct": c.get("stock_limit_pct"),
            "report_comment": c.get("report_comment") or {},
            "events": [{k: e[k] for k in ("kind", "symbol", "qty", "price", "amount", "charges", "rec_id",
                                          "rec_price", "on_date", "note")}
                       for e in data["events"].get(c["id"], [])],
            "settlements": [{k: s[k] for k in ("period_start", "period_end", "level_total", "level_realised",
                                               "computed", "amount", "gst", "status", "paid_on", "note",
                                               "detail")}
                            for s in data["settlements"].get(c["id"], [])]})
    return {"format": BACKUP_FORMAT, "version": BACKUP_VERSION, "exported_at": W._now_iso(),
            "desk": {k: desk[k] for k in ("display_name", "firm", "reg_kind", "registration", "terms")},
            "clients": clients, "research": WR.export(user_id),
            "recs": [{"ref": r["id"], **{k: r[k] for k in ("symbol", "action", "price", "target", "stop", "on_date",
                                                           "horizon", "thesis", "status", "closed_on",
                                                           "close_price")}} for r in data["recs"]],
            "prices": [{"symbol": s, "price": v["price"], "as_of": v["as_of"]}
                       for s, v in sorted((data["prices"] or {}).items())],
            "counts": _counts(_conn(), user_id)}


MAX_SETTLEMENTS = 600          # per client in a backup: fifty years of monthly bills
MAX_DETAIL = 20000             # characters of a settlement's stored working


def _clean_settlement(raw: dict) -> dict:
    """One settlement from a backup, held to what settling on the desk itself
    could have produced: a period that has ended, amounts that are amounts."""
    if not isinstance(raw, dict):
        raise ValueError("A settlement in the file is not readable.")
    status = str(raw.get("status") or "").strip().lower()
    if status not in W.SETTLE_STATUSES:
        raise ValueError("A settlement in the file has a status this desk does not know.")
    out = {"period_start": W._date(raw.get("period_start"), "Settlement start"),
           "period_end": W._date(raw.get("period_end"), "Settlement end"),
           "status": status,
           "paid_on": W._date(raw.get("paid_on"), "Paid on") if raw.get("paid_on") else None,
           "note": W._text(raw.get("note"), 200) or None}
    if out["period_start"] > out["period_end"]:
        raise ValueError("A settlement in the file ends before it starts.")
    detail = raw.get("detail") if isinstance(raw.get("detail"), dict) else {}
    out["detail"] = detail if len(json.dumps(detail)) <= MAX_DETAIL else {}
    for k, signed in (("level_total", True), ("level_realised", True), ("computed", False),
                      ("amount", False), ("gst", False)):
        v = W._num(raw.get(k))
        if v is None or abs(v) > 1e12 or (v < 0 and not signed):
            raise ValueError("A settlement in the file has an amount this desk cannot accept.")
        out[k] = v
    return out


def import_desk(user_id: int, doc: dict) -> dict:
    """Add everything in a backup to this account's desk. A new account gets
    the desk from the file too. What is already here is never changed: every
    client in the file arrives as a new client, with a new code where the old
    one is taken. Checked whole before anything is written."""
    if not isinstance(doc, dict) or doc.get("format") != BACKUP_FORMAT:
        raise ValueError("That is not a wealth desk backup. Use the file from Share → Backup.")
    version = doc.get("version")
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        raise ValueError("That is not a wealth desk backup. Use the file from Share → Backup.")
    if version > BACKUP_VERSION:
        raise ValueError("That backup was made by a newer version of the desk than this one can read.")
    rows = doc.get("clients")
    if not isinstance(rows, list):
        raise ValueError("The backup has no clients list.")
    conn = _conn()
    created_desk = False
    if not W.has_desk(user_id):
        if not isinstance(doc.get("desk"), dict):
            raise ValueError("Set up your desk first: this backup carries no desk profile.")
        W.save_desk(user_id, doc["desk"])
        created_desk = True
    try:
        desk = W.get_desk(user_id)
        have = conn.execute("SELECT COUNT(*) AS n FROM wm_clients WHERE user_id=?", (user_id,)).fetchone()["n"]
        if have + len(rows) > W.MAX_CLIENTS:
            raise ValueError(f"The backup has {len(rows)} clients and this desk {have}; "
                             f"a desk holds up to {W.MAX_CLIENTS}.")
        raw_recs = doc.get("recs") if isinstance(doc.get("recs"), list) else []
        n_recs = conn.execute("SELECT COUNT(*) AS n FROM wm_recs WHERE user_id=?", (user_id,)).fetchone()["n"]
        if n_recs + len(raw_recs) > W.MAX_RECS:
            raise ValueError(f"Together there would be {n_recs + len(raw_recs)} calls; "
                             f"a desk keeps up to {W.MAX_RECS}.")
        recs = [(r.get("ref") if isinstance(r, dict) else None, W._clean_rec(r)) for r in raw_recs]
        clients = []
        for raw in rows:
            if not isinstance(raw, dict):
                raise ValueError("A client in the backup is not readable.")
            comment = raw.get("report_comment") or {}
            c = W._clean_client({k: v for k, v in raw.items() if k != "report_comment"}, default_terms=desk["terms"])
            if isinstance(comment, dict) and comment.get("text"):
                c["report_comment"] = {"text": W._text(comment["text"], 360),
                                       "on": W._date(comment.get("on"), "Comment date")}
            evs = raw.get("events") if isinstance(raw.get("events"), list) else []
            if len(evs) > W.MAX_EVENTS:
                raise ValueError(f"{c['name']} has {len(evs)} ledger entries; a client keeps up to {W.MAX_EVENTS}.")
            events = []
            for e in evs:
                ce = W.clean_event(e)
                ce["rec_ref"] = e.get("rec_id") if isinstance(e, dict) else None
                events.append(ce)
            # The ledger is walked whole, as it is when a trade is typed in: a
            # file that sells shares never bought is refused, not stored.
            try:
                W.validate_ledger(events)
            except ValueError as err:
                raise ValueError(f"{c['name']}: {err}")
            raw_stl = raw.get("settlements") or []
            if not isinstance(raw_stl, list):
                raise ValueError(f"{c['name']}: the settlements in the file are not a list.")
            if len(raw_stl) > MAX_SETTLEMENTS:
                raise ValueError(f"{c['name']} has {len(raw_stl)} settlements in the file; "
                                 f"at most {MAX_SETTLEMENTS} are taken.")
            stl = [_clean_settlement(s) for s in raw_stl]
            clients.append((c, events, stl))
        prices = []
        raw_prices = doc.get("prices") if isinstance(doc.get("prices"), list) else []
        if len(raw_prices) > 1000:
            raise ValueError("A backup can carry at most 1,000 hand-set prices.")
        for p in raw_prices:
            if not isinstance(p, dict):
                raise ValueError("A hand-set price in the file is not readable.")
            prices.append((W.clean_symbol(p.get("symbol")), W._pos(p.get("price"), "Price", 1e7),
                           W._date(p.get("as_of"), "Price date", default=W.today().isoformat())))
    except Exception:
        if created_desk:
            with conn:
                conn.execute("DELETE FROM wm_desks WHERE user_id=?", (user_id,))
        raise
    now = W._now_iso()
    out = {"clients": 0, "entries": 0, "calls": 0, "settlements": 0, "prices": 0, "desk_created": created_desk}
    try:
        _write_backup(conn, user_id, recs, clients, prices, now, out, doc.get("research", []))
    except Exception:
        # Everything above rolled back together; a desk made only to receive
        # this file goes with it.
        if created_desk:
            with conn:
                conn.execute("DELETE FROM wm_desks WHERE user_id=?", (user_id,))
        raise
    return out


def _write_backup(conn, user_id: int, recs: list, clients: list, prices: list, now: str, out: dict, research: list) -> None:
    """Everything a checked backup holds, in one transaction."""
    with W._tx_immediate(conn):
        WR.restore(conn, user_id, research)
        rec_map = {}
        for ref, r in recs:
            rid = conn.execute(
                "INSERT INTO wm_recs(user_id, symbol, action, price, target, stop, on_date, horizon, thesis, "
                "status, closed_on, close_price, created_at, updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (user_id, r["symbol"], r["action"], r["price"], r["target"], r["stop"], r["on_date"],
                 r["horizon"], r["thesis"], r["status"], r["closed_on"], r["close_price"], now, now)).lastrowid
            if ref is not None:
                rec_map[str(ref)] = rid
            out["calls"] += 1
        taken = set()
        for c, events, stl in clients:
            code = _free_code(conn, user_id, c["code"], taken) if c["code"] else None
            if not code:
                n = conn.execute("SELECT COUNT(*) AS n FROM wm_clients WHERE user_id=?", (user_id,)).fetchone()["n"]
                code = _free_code(conn, user_id, f"C-{n + 1:03d}", taken)
            taken.add(code)
            cid = conn.execute(
                "INSERT INTO wm_clients(user_id, code, name, email, phone, city, risk, status, color, since, "
                "terms, tags, notes, portal, goal, stock_limit_pct, report_comment, created_at, updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (user_id, code, c["name"], c["email"] or None, c["phone"] or None, c["city"] or None,
                 c["risk"], c["status"], c["color"], c["since"], json.dumps(c["terms"]),
                 json.dumps(c["tags"]), c["notes"] or None, int(c["portal"]),
                 json.dumps(c["goal"]) if c.get("goal") else None, c["stock_limit_pct"],
                 json.dumps(c["report_comment"]), now, now)).lastrowid
            out["clients"] += 1
            for e in events:
                conn.execute(
                    "INSERT INTO wm_events(user_id, client_id, kind, symbol, qty, price, amount, charges, rec_id, "
                    "rec_price, on_date, note, created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (user_id, cid, e["kind"], e["symbol"], e["qty"], e["price"], e["amount"], e["charges"],
                     rec_map.get(str(e["rec_ref"])) if e["rec_ref"] is not None else None,
                     e["rec_price"], e["on_date"], e["note"], now))
                out["entries"] += 1
            for s in stl:
                conn.execute(
                    "INSERT INTO wm_settlements(user_id, client_id, period_start, period_end, level_total, "
                    "level_realised, computed, amount, gst, status, paid_on, note, detail, created_at) "
                    "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (user_id, cid, s["period_start"], s["period_end"], s["level_total"], s["level_realised"],
                     s["computed"], s["amount"], s["gst"], s["status"], s["paid_on"], s["note"],
                     json.dumps(s["detail"]), now))
                out["settlements"] += 1
        for sym, price, as_of in prices:
            out["prices"] += conn.execute(
                "INSERT OR IGNORE INTO wm_prices(user_id, symbol, price, as_of) VALUES(?,?,?,?)",
                (user_id, sym, price, as_of)).rowcount
