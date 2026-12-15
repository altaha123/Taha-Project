"""
wealth_billing.py — B2B SaaS subscriptions (Razorpay), Indian GST Tax Invoices
with NPCI UPI payment QR links, and Model Portfolio Multi-Client Rebalancer.

ZERO NEW DEPENDENCIES: pure Python stdlib + `requests` (already in requirements.txt).

CUSTOMER DATA SAFETY GUARANTEE
  · Strictly additive SQLite tables (`CREATE TABLE IF NOT EXISTS`) — existing
    tables (`wm_desks`, `wm_clients`, `wm_events`, `wm_settlements`, `wm_recs`,
    `wm_prices`) are never dropped, truncated, or locked.
  · Existing desks that already hold more clients than the Free Solo tier (3)
    are automatically marked `grandfathered=True` so they never lose access.
  · Creating new clients above a tier limit is only enforced when the environment
    variable `WEALTH_BILLING_ENFORCE=on` is explicitly turned on.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import json
import math
import os
import re
from urllib.parse import quote

import wealth as W
import wealth_advisor as WA
import wealth_mf as WMF

# ---------------------------------------------------------------------------
# Indian GST State Codes (CBIC official 2-digit codes)
# ---------------------------------------------------------------------------

STATE_CODES = {
    "01": "Jammu & Kashmir", "02": "Himachal Pradesh", "03": "Punjab", "04": "Chandigarh",
    "05": "Uttarakhand", "06": "Haryana", "07": "Delhi", "08": "Rajasthan",
    "09": "Uttar Pradesh", "10": "Bihar", "11": "Sikkim", "12": "Arunachal Pradesh",
    "13": "Nagaland", "14": "Manipur", "15": "Mizoram", "16": "Tripura",
    "17": "Meghalaya", "18": "Assam", "19": "West Bengal", "20": "Jharkhand",
    "21": "Odisha", "22": "Chhattisgarh", "23": "Madhya Pradesh", "24": "Gujarat",
    "26": "Dadra & Nagar Haveli and Daman & Diu", "27": "Maharashtra", "29": "Karnataka",
    "30": "Goa", "31": "Lakshadweep", "32": "Kerala", "33": "Tamil Nadu",
    "34": "Puducherry", "35": "Andaman & Nicobar Islands", "36": "Telangana",
    "37": "Andhra Pradesh", "38": "Ladakh",
}

# ---------------------------------------------------------------------------
# B2B Wealth Desk SaaS Plans (INR)
# ---------------------------------------------------------------------------

PLANS = {
    "solo": {
        "id": "solo", "name": "Solo", "tagline": "Start managing your first clients free",
        "monthly_inr": 0, "yearly_inr": 0,
        "client_limit": 3, "seat_limit": 0, "white_label": False, "rebalancer": True,
        "features": [
            "Up to 3 active clients",
            "Live NSE/BSE stocks + AMFI Mutual Fund NAVs",
            "Profit-share, HWM & hurdle fee engine",
            "1-Click Broker Excel & CAS PDF import",
            "Client read-only portal & WhatsApp briefs",
        ],
    },
    "advisor": {
        "id": "advisor", "name": "Advisor", "tagline": "For independent RIAs, MFDs & sub-brokers",
        "monthly_inr": 2499, "yearly_inr": 24999,
        "client_limit": 30, "seat_limit": 2, "white_label": False, "rebalancer": True,
        "popular": True,
        "features": [
            "Up to 30 active clients · 2 team seats",
            "GST Tax Invoice Studio + scannable UPI QR",
            "Model Portfolios & 1-click multi-client rebalancer",
            "Boardroom Mode executive client presentations",
            "AI filing briefs, Tax-Loss Harvesting & X-Ray",
        ],
    },
    "firm": {
        "id": "firm", "name": "Firm", "tagline": "Full white-label desk for wealth practices & PMS",
        "monthly_inr": 6999, "yearly_inr": 69999,
        "client_limit": 150, "seat_limit": 10, "white_label": True, "rebalancer": True,
        "features": [
            "Up to 150 active clients · 10 team seats",
            "White-Label Client Portal (your firm logo & brand)",
            "White-Label PDF statements & GST invoices",
            "Razorpay Payment Links inside client invoices",
            "Role-based access (Viewer / Partner) & audit log",
        ],
    },
    "enterprise": {
        "id": "enterprise", "name": "Enterprise", "tagline": "Multi-advisor desks & boutique PMS houses",
        "monthly_inr": 14999, "yearly_inr": 149999,
        "client_limit": 300, "seat_limit": 25, "white_label": True, "rebalancer": True,
        "features": [
            "Up to 300 active clients · 25 team seats",
            "Everything in Firm + white-glove onboarding",
            "Dedicated JSON backups & multi-desk transfers",
            "Priority support & custom billing workflows",
        ],
    },
}

PLAN_ORDER = ("solo", "advisor", "firm", "enterprise")
MAX_MODELS = 25
MAX_MODEL_TARGETS = 40

# ---------------------------------------------------------------------------
# Strictly additive SQLite tables
# ---------------------------------------------------------------------------

_SCHEMA = """
CREATE TABLE IF NOT EXISTS wm_subscriptions (
    user_id              INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    plan                 TEXT NOT NULL DEFAULT 'solo',
    billing_cycle        TEXT NOT NULL DEFAULT 'monthly',
    status               TEXT NOT NULL DEFAULT 'active',
    client_limit         INTEGER NOT NULL DEFAULT 3,
    seat_limit           INTEGER NOT NULL DEFAULT 0,
    white_label          INTEGER NOT NULL DEFAULT 0,
    razorpay_order_id    TEXT,
    razorpay_payment_id  TEXT,
    razorpay_sub_id      TEXT,
    amount_inr           REAL NOT NULL DEFAULT 0,
    started_at           TEXT,
    current_period_end   TEXT,
    updated_at           TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS wm_invoices (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id           INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    client_id         INTEGER NOT NULL,
    settlement_id     INTEGER NOT NULL UNIQUE,
    invoice_no        TEXT NOT NULL,
    issued_on         TEXT NOT NULL,
    due_on            TEXT NOT NULL,
    gstin_seller      TEXT,
    gstin_buyer       TEXT,
    state_seller      TEXT,
    state_buyer       TEXT,
    sac_code          TEXT NOT NULL DEFAULT '997152',
    subtotal          REAL NOT NULL DEFAULT 0,
    cgst              REAL NOT NULL DEFAULT 0,
    sgst              REAL NOT NULL DEFAULT 0,
    igst              REAL NOT NULL DEFAULT 0,
    total             REAL NOT NULL DEFAULT 0,
    amount_words      TEXT NOT NULL DEFAULT '',
    upi_link          TEXT,
    razorpay_link_id  TEXT,
    razorpay_link_url TEXT,
    status            TEXT NOT NULL DEFAULT 'due',
    paid_on           TEXT,
    snapshot_json     TEXT NOT NULL DEFAULT '{}',
    created_at        TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_wm_invoices_user ON wm_invoices(user_id, issued_on DESC);

CREATE TABLE IF NOT EXISTS wm_models (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name        TEXT NOT NULL,
    description TEXT,
    targets     TEXT NOT NULL DEFAULT '[]',
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_wm_models_user ON wm_models(user_id, id DESC);

CREATE TABLE IF NOT EXISTS wm_billing_orders (
    order_id      TEXT PRIMARY KEY,
    user_id       INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    plan          TEXT NOT NULL,
    billing_cycle TEXT NOT NULL,
    amount_paise  INTEGER NOT NULL,
    status        TEXT NOT NULL DEFAULT 'created',
    payment_id    TEXT,
    created_at    TEXT NOT NULL,
    paid_at       TEXT
);
"""

def _conn():
    """The accounts connection for this thread, with this module's tables.
    Applied per connection object, as wealth.py and wealth_share.py do. It
    was once remembered per accounts.DB_PATH, a constant, so the tables were
    made for the first database the process opened and never for another."""
    conn = W._conn()
    if getattr(W._local, "billing_ready", None) is not conn:
        conn.executescript(_SCHEMA)
        W._local.billing_ready = conn
    return conn


def _now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def _r(v, n=2):
    return None if v is None else round(float(v), n)


# ---------------------------------------------------------------------------
# Indian Rupee Amount in Words (Crore / Lakh / Thousand / Hundred / Paise)
# ---------------------------------------------------------------------------

_ONES = ["", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine",
         "Ten", "Eleven", "Twelve", "Thirteen", "Fourteen", "Fifteen", "Sixteen",
         "Seventeen", "Eighteen", "Nineteen"]
_TENS = ["", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"]


def _two_digits(n: int) -> str:
    if n < 20:
        return _ONES[n]
    return (_TENS[n // 10] + (" " + _ONES[n % 10] if n % 10 else "")).strip()


def _int_to_indian_words(n: int) -> str:
    if n == 0:
        return "Zero"
    parts = []
    crore, n = divmod(n, 10_000_000)
    lakh, n = divmod(n, 100_000)
    thousand, n = divmod(n, 1_000)
    hundred, rem = divmod(n, 100)
    if crore:
        parts.append((_int_to_indian_words(crore) if crore >= 100 else _two_digits(crore)) + " Crore")
    if lakh:
        parts.append(_two_digits(lakh) + " Lakh")
    if thousand:
        parts.append(_two_digits(thousand) + " Thousand")
    if hundred:
        parts.append(_ONES[hundred] + " Hundred")
    if rem:
        parts.append(_two_digits(rem))
    return " ".join(parts)


def inr_in_words(amount: float) -> str:
    """Turn a rupee figure into legal Indian GST invoice words."""
    val = abs(float(amount or 0.0))
    rupees = int(math.floor(val + 1e-9))
    paise = int(round((val - rupees) * 100))
    if paise >= 100:
        rupees += 1
        paise -= 100
    out = f"Rupees {_int_to_indian_words(rupees)}"
    if paise > 0:
        out += f" and {_two_digits(paise)} Paise"
    return out + " Only"


def build_upi_uri(upi_id: str, payee_name: str, amount: float, note: str = "") -> str:
    """Build a standard NPCI UPI intent URI (scannable by GPay, PhonePe, Paytm, BHIM)."""
    pa = str(upi_id or "").strip()
    if not pa or "@" not in pa:
        return ""
    pn = (str(payee_name or "Wealth Desk").strip() or "Wealth Desk")[:50]
    am = f"{max(0.0, float(amount or 0.0)):.2f}"
    tn = (str(note or "Advisory fee").strip() or "Advisory fee")[:60]
    parts = [f"pa={quote(pa, safe='@._-')}", f"pn={quote(pn)}", "cu=INR"]
    if float(amount or 0) > 0:
        parts.append(f"am={am}")
    parts.append(f"tn={quote(tn)}")
    return "upi://pay?" + "&".join(parts)


# ---------------------------------------------------------------------------
# B2B SaaS Subscription Plans & Razorpay Checkout
# ---------------------------------------------------------------------------

def billing_enforced() -> bool:
    return os.environ.get("WEALTH_BILLING_ENFORCE", "").strip().lower() in ("1", "true", "on", "yes")


def razorpay_configured() -> bool:
    return bool(os.environ.get("RAZORPAY_KEY_ID", "").strip()
                and os.environ.get("RAZORPAY_KEY_SECRET", "").strip())


def list_plans() -> dict:
    return {
        "plans": [PLANS[k] for k in PLAN_ORDER],
        "razorpay_live": razorpay_configured(),
        "billing_enforced": billing_enforced(),
        "currency": "INR",
        "state_codes": STATE_CODES,
    }


def plan_status(user_id: int) -> dict:
    """Return the desk's active SaaS plan, usage meter, and grandfathering status."""
    conn = _conn()
    sub = conn.execute("SELECT * FROM wm_subscriptions WHERE user_id=?", (user_id,)).fetchone()
    plan_id = (sub["plan"] if sub and sub["plan"] in PLANS else "solo")
    # If a paid period has expired, fall back softly to solo (never delete data).
    expired = False
    if sub and plan_id != "solo" and sub["current_period_end"]:
        if sub["current_period_end"][:10] < W.today().isoformat() and sub["status"] != "active_override":
            expired = True
            plan_id = "solo"
    spec = PLANS[plan_id]
    active_clients = conn.execute(
        "SELECT COUNT(*) AS n FROM wm_clients WHERE user_id=? AND status<>'closed'", (user_id,)
    ).fetchone()["n"]
    total_clients = conn.execute(
        "SELECT COUNT(*) AS n FROM wm_clients WHERE user_id=?", (user_id,)
    ).fetchone()["n"]
    seats_used = 0
    try:
        seats_used = conn.execute("SELECT COUNT(*) AS n FROM wm_members WHERE owner_id=?", (user_id,)).fetchone()["n"]
    except Exception:
        seats_used = 0

    limit = spec["client_limit"]
    grandfathered = plan_id == "solo" and active_clients > limit
    can_add_client = (not billing_enforced()) or (active_clients < limit)
    return {
        "plan": plan_id,
        "plan_name": spec["name"],
        "billing_cycle": sub["billing_cycle"] if sub else "monthly",
        "status": "expired" if expired else (sub["status"] if sub else "active"),
        "clients_used": active_clients,
        "clients_total": total_clients,
        "client_limit": limit,
        "seats_used": seats_used,
        "seat_limit": spec["seat_limit"],
        "white_label": bool(spec["white_label"]),
        "rebalancer": bool(spec["rebalancer"]),
        "grandfathered": grandfathered,
        "can_add_client": can_add_client,
        "billing_enforced": billing_enforced(),
        "razorpay_live": razorpay_configured(),
        "current_period_end": sub["current_period_end"] if sub else None,
        "amount_inr": sub["amount_inr"] if sub else 0,
    }


def check_client_quota(user_id: int, adding: int = 1) -> None:
    """Enforce plan client cap on NEW clients only when WEALTH_BILLING_ENFORCE=on.
    `adding` is how many active clients are about to arrive: one for a new or
    reopened client, several for a restored backup or a merged desk."""
    if not billing_enforced() or adding <= 0:
        return
    st = plan_status(user_id)
    if st["clients_used"] + adding > st["client_limit"]:
        raise ValueError(
            f"Your {st['plan_name']} plan includes up to {st['client_limit']} active clients. "
            "Upgrade your Wealth Desk plan in Settings to add more clients — your existing clients stay untouched."
        )


def create_checkout(user_id: int, plan: str, cycle: str = "monthly") -> dict:
    """Start a Razorpay checkout order for upgrading a desk's SaaS plan."""
    W._require_desk(user_id)
    pid = str(plan or "").strip().lower()
    if pid not in ("advisor", "firm", "enterprise"):
        raise ValueError("Choose Advisor, Firm, or Enterprise plan.")
    cyc = "yearly" if str(cycle or "").strip().lower() in ("yearly", "annual", "year") else "monthly"
    spec = PLANS[pid]
    amount_inr = spec["yearly_inr"] if cyc == "yearly" else spec["monthly_inr"]
    amount_paise = int(round(amount_inr * 100))

    key_id = os.environ.get("RAZORPAY_KEY_ID", "").strip()
    key_secret = os.environ.get("RAZORPAY_KEY_SECRET", "").strip()
    if not key_id or not key_secret:
        return {
            "mode": "preview",
            "plan": pid,
            "plan_name": spec["name"],
            "cycle": cyc,
            "amount_inr": amount_inr,
            "message": (
                f"{spec['name']} ({cyc}) is ₹{amount_inr:,}. Connect RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET "
                "on your backend server to accept live UPI, Card & NetBanking upgrades."
            ),
        }

    import requests
    receipt = f"wd_{user_id}_{pid}_{int(dt.datetime.now(dt.timezone.utc).timestamp())}"[:40]
    try:
        resp = requests.post(
            "https://api.razorpay.com/v1/orders",
            auth=(key_id, key_secret),
            json={
                "amount": amount_paise,
                "currency": "INR",
                "receipt": receipt,
                "notes": {"user_id": str(user_id), "plan": pid, "cycle": cyc, "product": "altaha-wealth-desk"},
            },
            timeout=15,
        )
        resp.raise_for_status()
        order = resp.json()
        order_id = str(order["id"]).strip()
        if not order_id:
            raise KeyError("id")
    except Exception as e:
        raise ValueError(f"Could not start Razorpay checkout right now ({type(e).__name__}). Try again in a moment.")

    # What was ordered is written down here, by the server. A payment is later
    # matched to this row, so the plan it activates is the plan that was
    # priced, for the desk that asked: never whatever the browser sends back.
    conn = _conn()
    with W._tx_immediate(conn):
        conn.execute(
            "INSERT OR IGNORE INTO wm_billing_orders(order_id, user_id, plan, billing_cycle, amount_paise, "
            "status, created_at) VALUES(?,?,?,?,?,'created',?)",
            (order_id, user_id, pid, cyc, amount_paise, _now_iso()),
        )

    return {
        "mode": "razorpay",
        "key_id": key_id,
        "order_id": order_id,
        "amount_paise": amount_paise,
        "amount_inr": amount_inr,
        "currency": "INR",
        "plan": pid,
        "plan_name": spec["name"],
        "cycle": cyc,
        "description": f"Altaha Wealth Desk · {spec['name']} ({cyc.title()})",
    }


def _activate_plan(user_id: int, plan_id: str, cycle: str, order_id: str = "", payment_id: str = "",
                   amount_inr: float = None) -> dict:
    spec = PLANS[plan_id]
    days = 366 if cycle == "yearly" else 31
    now_iso = _now_iso()
    end_d = (W.today() + dt.timedelta(days=days)).isoformat()
    amt = float(amount_inr if amount_inr is not None else (spec["yearly_inr"] if cycle == "yearly" else spec["monthly_inr"]))
    conn = _conn()
    with W._tx_immediate(conn):
        conn.execute(
            "INSERT INTO wm_subscriptions(user_id, plan, billing_cycle, status, client_limit, seat_limit, "
            "white_label, razorpay_order_id, razorpay_payment_id, amount_inr, started_at, current_period_end, updated_at) "
            "VALUES(?,?,?,'active',?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT(user_id) DO UPDATE SET plan=excluded.plan, billing_cycle=excluded.billing_cycle, "
            "status='active', client_limit=excluded.client_limit, seat_limit=excluded.seat_limit, "
            "white_label=excluded.white_label, razorpay_order_id=excluded.razorpay_order_id, "
            "razorpay_payment_id=excluded.razorpay_payment_id, amount_inr=excluded.amount_inr, "
            "started_at=COALESCE(wm_subscriptions.started_at, excluded.started_at), "
            "current_period_end=excluded.current_period_end, updated_at=excluded.updated_at",
            (user_id, plan_id, cycle, spec["client_limit"], spec["seat_limit"],
             1 if spec["white_label"] else 0, order_id or None, payment_id or None, amt, now_iso, end_d, now_iso),
        )
    return plan_status(user_id)


def _settle_order(order_id: str, payment_id: str, user_id: int = None, paid_paise: int = None):
    """Mark a stored checkout order paid and activate what it ordered, once.
    Returns (order row or None, outcome): "activated", "already" (paid before,
    nothing extended), "short" (less was paid than the order's price) or
    "unknown" (no such order, or it is another desk's)."""
    conn = _conn()
    with W._tx_immediate(conn):
        row = conn.execute("SELECT * FROM wm_billing_orders WHERE order_id=?", (order_id,)).fetchone()
        if not row or row["plan"] not in PLANS or row["plan"] == "solo":
            return None, "unknown"
        if user_id is not None and int(row["user_id"]) != int(user_id):
            return None, "unknown"
        if row["status"] != "created":
            return row, "already"
        if paid_paise is not None and paid_paise < int(row["amount_paise"]):
            return row, "short"
        conn.execute("UPDATE wm_billing_orders SET status='paid', payment_id=?, paid_at=? WHERE order_id=?",
                     (payment_id or None, _now_iso(), order_id))
        _activate_plan(int(row["user_id"]), row["plan"], row["billing_cycle"], order_id=order_id,
                       payment_id=payment_id, amount_inr=round(int(row["amount_paise"]) / 100.0, 2))
    return row, "activated"


def verify_payment(user_id: int, order_id: str, payment_id: str, signature: str,
                   plan: str = "", cycle: str = "monthly") -> dict:
    """Verify Razorpay checkout HMAC-SHA256 signature and activate the plan.

    The signature covers only order|payment, so it says nothing about which
    plan was bought or by whom. Both are read from the order this server
    stored at checkout; `plan` and `cycle` from the browser are not used.
    An order activates once: a repeat answers with the plan as it stands."""
    W._require_desk(user_id)
    key_secret = os.environ.get("RAZORPAY_KEY_SECRET", "").strip()
    if not key_secret:
        raise ValueError("Razorpay is not configured on this server.")
    oid = str(order_id or "").strip()
    pay_id = str(payment_id or "").strip()
    sig = str(signature or "").strip()
    if not oid or not pay_id or not sig:
        raise ValueError("Missing payment confirmation fields.")
    expected = hmac.new(key_secret.encode("utf-8"), f"{oid}|{pay_id}".encode("utf-8"), hashlib.sha256).hexdigest()
    if not sig.isascii() or not hmac.compare_digest(expected, sig):
        raise ValueError("Payment signature verification failed.")
    row, outcome = _settle_order(oid, pay_id, user_id=user_id)
    if row is None:
        raise ValueError("This payment does not match a checkout started from this desk. "
                         "If money left your account, write to support with the payment id.")
    st = plan_status(user_id)
    if outcome != "activated":
        st["already_processed"] = True
    return st


def handle_webhook(raw_body: bytes, signature: str) -> dict:
    """Verify and process Razorpay webhooks (plan payments & client invoice payment links)."""
    secret = os.environ.get("RAZORPAY_WEBHOOK_SECRET", "").strip()
    if not secret:
        raise ValueError("Webhook secret is not configured.")
    sig = str(signature or "").strip()
    if not sig:
        raise ValueError("Missing X-Razorpay-Signature header.")
    expected = hmac.new(secret.encode("utf-8"), raw_body or b"", hashlib.sha256).hexdigest()
    if not sig.isascii() or not hmac.compare_digest(expected, sig):
        raise ValueError("Invalid webhook signature.")
    try:
        ev = json.loads((raw_body or b"{}").decode("utf-8"))
    except Exception:
        raise ValueError("Malformed JSON payload.")
    if not isinstance(ev, dict):
        raise ValueError("Malformed JSON payload.")

    event_name = str(ev.get("event") or "")
    payload = ev.get("payload") if isinstance(ev.get("payload"), dict) else {}
    handled = "ignored"

    def _ent(key):
        box = payload.get(key)
        ent = box.get("entity") if isinstance(box, dict) else None
        return ent if isinstance(ent, dict) else {}

    if event_name in ("payment.captured", "order.paid"):
        # The `notes` on a payment are whatever the payer's browser attached,
        # and its amount can be anything. So the plan, the desk and the price
        # all come from the order stored at checkout, found by its order id,
        # and nothing is activated unless at least that price was captured.
        pay, order = _ent("payment"), _ent("order")
        oid = str(pay.get("order_id") or order.get("id") or "").strip()
        try:
            paid_paise = int(float((pay.get("amount") if pay else order.get("amount_paid")) or 0))
        except (TypeError, ValueError):
            paid_paise = 0
        currency = str((pay or order).get("currency") or "INR").upper()
        if oid and currency == "INR":
            _row, outcome = _settle_order(oid, str(pay.get("id") or "").strip(), paid_paise=paid_paise)
            if outcome == "unknown":
                # Not a Wealth Desk order: this account takes payments for
                # reader Pro passes too (pro_billing.py), on the same webhook.
                import pro_billing
                pro_outcome = pro_billing.settle_from_webhook(
                    oid, str(pay.get("id") or "").strip(), paid_paise)
                if pro_outcome == "activated":
                    handled = "pro_activated"
                elif pro_outcome != "unknown":
                    outcome = pro_outcome
            if outcome == "activated":
                handled = "subscription_activated"
            elif outcome == "already":
                handled = "already_processed"
            elif outcome == "short":
                handled = "amount_mismatch"
    elif event_name == "payment_link.paid":
        ent = _ent("payment_link")
        link_id = str(ent.get("id") or "")
        if link_id:
            conn = _conn()
            inv = conn.execute("SELECT * FROM wm_invoices WHERE razorpay_link_id=?", (link_id,)).fetchone()
            if inv:
                paid_d = W.today().isoformat()
                with W._tx_immediate(conn):
                    conn.execute("UPDATE wm_invoices SET status='paid', paid_on=? WHERE id=?", (paid_d, inv["id"]))
                    conn.execute("UPDATE wm_settlements SET status='paid', paid_on=? WHERE id=? AND user_id=?",
                                 (paid_d, inv["settlement_id"], inv["user_id"]))
                handled = "invoice_paid"
    return {"ok": True, "event": event_name, "handled": handled}


# ---------------------------------------------------------------------------
# GST Tax Invoice Studio
# ---------------------------------------------------------------------------

def _fy_short(iso_date: str) -> str:
    s, e = W.fy_of(W._d(iso_date))
    return f"{s.year}-{e.year % 100:02d}"


def _invoice_payload(inv_row, desk: dict, client: dict, settle: dict) -> dict:
    b = desk.get("branding") or W.DEFAULT_BRANDING
    snap = {}
    try:
        snap = json.loads(inv_row["snapshot_json"] or "{}")
    except Exception:
        snap = {}
    st_s = inv_row["state_seller"] or ""
    st_b = inv_row["state_buyer"] or ""
    is_igst = bool(inv_row["igst"] and inv_row["igst"] > 0)
    gst_total = round((inv_row["cgst"] or 0) + (inv_row["sgst"] or 0) + (inv_row["igst"] or 0), 2)
    # Keep status synced with the live settlement row
    status = settle.get("status") or inv_row["status"]
    paid_on = settle.get("paid_on") or inv_row["paid_on"]
    return {
        "id": inv_row["id"],
        "settlement_id": inv_row["settlement_id"],
        "invoice_no": inv_row["invoice_no"],
        "issued_on": inv_row["issued_on"],
        "due_on": inv_row["due_on"],
        "status": status,
        "paid_on": paid_on,
        "sac_code": inv_row["sac_code"],
        "tax_mode": "IGST" if is_igst else ("CGST+SGST" if gst_total > 0 else "NON_GST"),
        "seller": {
            "firm": desk.get("firm") or desk.get("display_name") or "Wealth Desk",
            "display_name": desk.get("display_name") or "",
            "registration": desk.get("registration") or "",
            "reg_short": desk.get("reg_short") or "",
            "gstin": inv_row["gstin_seller"] or "",
            "state_code": st_s,
            "state_name": STATE_CODES.get(st_s, ""),
            "address": b.get("address") or "",
            "logo_url": b.get("logo_url") or "",
            "tagline": b.get("tagline") or "",
            "footer_note": b.get("footer_note") or "",
            "upi_id": b.get("upi_id") or "",
            "upi_name": b.get("upi_name") or desk.get("firm") or desk.get("display_name") or "",
            "white_label": bool(b.get("white_label")),
        },
        "buyer": {
            "id": client["id"],
            "name": client["name"],
            "code": client.get("code") or "",
            "city": client.get("city") or "",
            "email": client.get("email") or "",
            "phone": client.get("phone") or "",
            "gstin": inv_row["gstin_buyer"] or "",
            "state_code": st_b,
            "state_name": STATE_CODES.get(st_b, ""),
        },
        "period": {
            "start": settle["period_start"],
            "end": settle["period_end"],
            "basis": (client.get("terms") or {}).get("basis", "total"),
            "terms_label": client.get("terms_label") or W.terms_label(client.get("terms") or {}),
        },
        "lines": snap.get("lines") or [
            {
                "description": f"Portfolio Advisory / Management Fee ({settle['period_start']} to {settle['period_end']})",
                "sac": inv_row["sac_code"],
                "amount": _r(inv_row["subtotal"]),
            }
        ],
        "amounts": {
            "subtotal": _r(inv_row["subtotal"]),
            "gst_pct": _r(snap.get("gst_pct") or 0, 2),
            "cgst": _r(inv_row["cgst"]),
            "sgst": _r(inv_row["sgst"]),
            "igst": _r(inv_row["igst"]),
            "gst_total": gst_total,
            "total": _r(inv_row["total"]),
            "in_words": inv_row["amount_words"],
        },
        "upi_link": inv_row["upi_link"] or "",
        "razorpay_link_url": inv_row["razorpay_link_url"] or "",
        "razorpay_live": razorpay_configured(),
        "note": settle.get("note") or "",
        "disclaimer": W.FEE_NOTE,
    }


def _compute_tax_split(total_amount: float, gst_amount: float, state_seller: str, state_buyer: str) -> dict:
    total = round(max(0.0, float(total_amount or 0.0)), 2)
    gst = round(max(0.0, min(total, float(gst_amount or 0.0))), 2)
    subtotal = round(total - gst, 2)
    if gst <= 0.005:
        return {"subtotal": total, "cgst": 0.0, "sgst": 0.0, "igst": 0.0, "total": total}
    inter_state = bool(state_seller and state_buyer and state_seller != state_buyer)
    if inter_state:
        return {"subtotal": subtotal, "cgst": 0.0, "sgst": 0.0, "igst": gst, "total": total}
    # CGST and SGST are the same rate on the same value, so they must be the
    # same amount: an odd paisa of GST cannot be split (it used to make
    # CGST 900.00 / SGST 900.01). It stays in the taxable value instead, so
    # the parts still add up to the total the client is asked to pay.
    half = (int(round(gst * 100)) // 2) / 100.0
    return {"subtotal": round(total - 2 * half, 2), "cgst": half, "sgst": half, "igst": 0.0, "total": total}


def get_or_create_invoice(user_id: int, settlement_id: int) -> dict:
    """Fetch or lazily mint a sequential Indian GST Tax Invoice for a settlement."""
    conn = _conn()
    desk = W.get_desk(user_id)
    if not desk:
        raise PermissionError("Set up your wealth desk first.")
    srow = conn.execute("SELECT * FROM wm_settlements WHERE id=? AND user_id=?",
                        (settlement_id, user_id)).fetchone()
    if not srow:
        raise LookupError("No such settlement.")
    settle = W._settle_dict(srow)
    crow = W._client_row(conn, user_id, settle["client_id"])
    client = W._client_dict(crow)
    b = desk.get("branding") or W.DEFAULT_BRANDING

    existing = conn.execute("SELECT * FROM wm_invoices WHERE settlement_id=? AND user_id=?",
                            (settlement_id, user_id)).fetchone()
    if existing:
        # Refresh dynamic UPI link / seller branding if updated since minting, without altering sequential number
        upi = build_upi_uri(b.get("upi_id"), b.get("upi_name") or desk.get("firm") or desk.get("display_name"),
                            existing["total"], f"Invoice {existing['invoice_no']}")
        if upi != (existing["upi_link"] or ""):
            with W._tx_immediate(conn):
                conn.execute("UPDATE wm_invoices SET upi_link=? WHERE id=?", (upi or None, existing["id"]))
            existing = conn.execute("SELECT * FROM wm_invoices WHERE id=?", (existing["id"],)).fetchone()
        return _invoice_payload(existing, desk, client, settle)

    issued_on = settle["period_end"] or W.today().isoformat()
    due_on = (W._d(issued_on) + dt.timedelta(days=15)).isoformat()
    fy_str = _fy_short(issued_on)
    prefix = re.sub(r"[^A-Z0-9]", "", (b.get("invoice_prefix") or "INV").upper())[:8] or "INV"

    gstin_seller = b.get("gstin") or ""
    gstin_buyer = client.get("gstin") or ""
    state_seller = b.get("state_code") or (gstin_seller[:2] if len(gstin_seller) >= 2 else "")
    state_buyer = client.get("state_code") or (gstin_buyer[:2] if len(gstin_buyer) >= 2 else "")
    sac = b.get("sac_code") or "997152"

    split = _compute_tax_split(settle["amount"], settle["gst"], state_seller, state_buyer)
    words = inr_in_words(split["total"])
    gst_pct = (client.get("terms") or {}).get("gst_pct") or (
        round(100.0 * (settle["gst"] / split["subtotal"]), 2) if (settle["gst"] and split["subtotal"] > 0) else 0.0
    )

    detail = settle.get("detail") or {}
    lines = []
    share_v = float(detail.get("share") or 0)
    fixed_v = float(detail.get("fixed") or 0)
    if share_v > 0.01 and fixed_v > 0.01 and abs((share_v + fixed_v) - split["subtotal"]) <= 2.0:
        lines.append({"description": f"Performance / Profit-Share Fee ({settle['period_start']} to {settle['period_end']})",
                      "sac": sac, "amount": _r(share_v)})
        lines.append({"description": f"Fixed Management Fee ({settle['period_start']} to {settle['period_end']})",
                      "sac": sac, "amount": _r(split["subtotal"] - share_v)})
    else:
        lines.append({"description": f"Portfolio Management & Advisory Fee ({settle['period_start']} to {settle['period_end']})",
                      "sac": sac, "amount": _r(split["subtotal"])})
    snapshot = json.dumps({"lines": lines, "gst_pct": gst_pct}, separators=(",", ":"))

    with W._tx_immediate(conn):
        # Re-check inside lock for concurrent double-open safety.
        again = conn.execute("SELECT * FROM wm_invoices WHERE settlement_id=? AND user_id=?",
                             (settlement_id, user_id)).fetchone()
        if again:
            return _invoice_payload(again, desk, client, settle)
        cnt = conn.execute(
            "SELECT COUNT(*) AS n FROM wm_invoices WHERE user_id=? AND invoice_no LIKE ?",
            (user_id, f"{prefix}/{fy_str}/%"),
        ).fetchone()["n"]
        inv_no = f"{prefix}/{fy_str}/{cnt + 1:03d}"
        upi = build_upi_uri(b.get("upi_id"), b.get("upi_name") or desk.get("firm") or desk.get("display_name"),
                            split["total"], f"Invoice {inv_no}")
        cur = conn.execute(
            "INSERT INTO wm_invoices(user_id, client_id, settlement_id, invoice_no, issued_on, due_on, "
            "gstin_seller, gstin_buyer, state_seller, state_buyer, sac_code, subtotal, cgst, sgst, igst, total, "
            "amount_words, upi_link, status, paid_on, snapshot_json, created_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (user_id, client["id"], settlement_id, inv_no, issued_on, due_on,
             gstin_seller or None, gstin_buyer or None, state_seller or None, state_buyer or None,
             sac, split["subtotal"], split["cgst"], split["sgst"], split["igst"], split["total"],
             words, upi or None, settle["status"], settle["paid_on"], snapshot, _now_iso()),
        )
        inv_row = conn.execute("SELECT * FROM wm_invoices WHERE id=?", (cur.lastrowid,)).fetchone()
    return _invoice_payload(inv_row, desk, client, settle)


def get_client_invoice(email: str, settlement_id: int) -> dict:
    """Allow a signed-in client with portal access to view/download their own GST invoice."""
    entries = W.shared_with(email)
    if not entries:
        raise LookupError("No such invoice.")
    conn = _conn()
    for en in entries:
        if not en["client"].get("portal_accepted"):
            continue
        srow = conn.execute(
            "SELECT id FROM wm_settlements WHERE id=? AND user_id=? AND client_id=?",
            (settlement_id, en["user_id"], en["client"]["id"]),
        ).fetchone()
        if srow:
            inv = get_or_create_invoice(en["user_id"], settlement_id)
            inv["note"] = ""
            return inv
    raise LookupError("No such invoice.")


def paylinks_allowed(user_id: int) -> bool:
    """May this desk make Razorpay payment links for its clients' invoices?

    The server holds ONE Razorpay key, the platform's. A link made with it
    collects the client's fee into the platform's account, not the advisor's.
    So links are off for every desk unless its owner's sign-in email is named
    in WEALTH_PAYLINK_EMAILS (comma-separated; empty or unset = no desk) —
    desks whose collections the platform has agreed to receive and pass on."""
    allowed = {e.strip().lower() for e in os.environ.get("WEALTH_PAYLINK_EMAILS", "").split(",") if e.strip()}
    if not allowed:
        return False
    row = _conn().execute("SELECT email FROM users WHERE id=?", (user_id,)).fetchone()
    return bool(row and str(row["email"] or "").strip().lower() in allowed)


def create_paylink(user_id: int, settlement_id: int) -> dict:
    """Generate a live Razorpay Payment Link for a client GST invoice."""
    inv = get_or_create_invoice(user_id, settlement_id)
    if inv["razorpay_link_url"]:
        return {"url": inv["razorpay_link_url"], "invoice_no": inv["invoice_no"], "mode": "razorpay"}
    if inv["amounts"]["total"] < 1.0:
        raise ValueError("Invoice total must be at least ₹1 to create a payment link.")
    key_id = os.environ.get("RAZORPAY_KEY_ID", "").strip()
    key_secret = os.environ.get("RAZORPAY_KEY_SECRET", "").strip()
    if not key_id or not key_secret:
        return {
            "url": "",
            "upi_link": inv["upi_link"],
            "invoice_no": inv["invoice_no"],
            "mode": "upi_only",
            "message": "Razorpay keys are not set on the server yet — clients can pay directly using the UPI QR code.",
        }
    if not paylinks_allowed(user_id):
        return {
            "url": "",
            "upi_link": inv["upi_link"],
            "invoice_no": inv["invoice_no"],
            "mode": "upi_only",
            "message": "Online payment links are not switched on for this desk — "
                       "clients can pay you directly using the UPI QR code on the invoice.",
        }
    import requests
    body = {
        "amount": int(round(inv["amounts"]["total"] * 100)),
        "currency": "INR",
        "description": f"{inv['seller']['firm']} · Invoice {inv['invoice_no']}",
        "reference_id": re.sub(r"[^A-Za-z0-9_\-]", "-", inv["invoice_no"])[:40],
        "customer": {
            "name": inv["buyer"]["name"][:50],
            **({"email": inv["buyer"]["email"]} if inv["buyer"]["email"] else {}),
            **({"contact": re.sub(r"\D", "", inv["buyer"]["phone"])[-10:]} if inv["buyer"]["phone"] else {}),
        },
        "notify": {"sms": False, "email": False},
        "notes": {"invoice_no": inv["invoice_no"], "settlement_id": str(settlement_id)},
    }
    try:
        resp = requests.post("https://api.razorpay.com/v1/payment_links",
                             auth=(key_id, key_secret), json=body, timeout=15)
        resp.raise_for_status()
        data = resp.json()
    except Exception as e:
        raise ValueError(f"Could not create Razorpay payment link ({type(e).__name__}).")
    link_id = data.get("id") or ""
    link_url = data.get("short_url") or ""
    conn = _conn()
    with W._tx_immediate(conn):
        conn.execute("UPDATE wm_invoices SET razorpay_link_id=?, razorpay_link_url=? WHERE settlement_id=? AND user_id=?",
                     (link_id, link_url, settlement_id, user_id))
    return {"url": link_url, "id": link_id, "invoice_no": inv["invoice_no"], "mode": "razorpay"}


def sample_invoice(settlement_id: int, demo_book: dict) -> dict:
    """Build a realistic, interactive GST Tax Invoice for any settlement on the sample desk."""
    desk = demo_book["desk"]
    b = desk.get("branding") or W.DEFAULT_BRANDING
    target_c = target_s = None
    for c in demo_book.get("clients") or []:
        for s in c.get("settlements") or []:
            if int(s["id"]) == int(settlement_id):
                target_c, target_s = c, s
                break
        if target_s:
            break
    if not target_s:
        raise LookupError("No such sample settlement.")
    city_state = {"Mumbai": "27", "Pune": "27", "Ahmedabad": "24", "Chennai": "33", "Hyderabad": "36"}
    st_seller = b.get("state_code") or "27"
    st_buyer = city_state.get(target_c.get("city") or "", "27")
    gst_amt = target_s.get("gst") or 0.0
    # Show an 18% GST breakdown on the sample invoice if the settlement had GST, or clean bill of supply otherwise.
    split = _compute_tax_split(target_s["amount"], gst_amt, st_seller, st_buyer)
    fy_str = _fy_short(target_s["period_end"])
    inv_no = f"{b.get('invoice_prefix') or 'RW'}/{fy_str}/{int(settlement_id):03d}"
    due_on = (W._d(target_s["period_end"]) + dt.timedelta(days=15)).isoformat()
    upi = build_upi_uri(b.get("upi_id") or "rahmanwealth@icici", b.get("upi_name") or "Rahman Wealth Advisors",
                        split["total"], f"Invoice {inv_no}")
    fake_row = {
        "id": int(settlement_id), "settlement_id": int(settlement_id), "invoice_no": inv_no,
        "issued_on": target_s["period_end"], "due_on": due_on,
        "gstin_seller": b.get("gstin") or "27AABCR1234F1Z5", "gstin_buyer": "",
        "state_seller": st_seller, "state_buyer": st_buyer, "sac_code": b.get("sac_code") or "997152",
        "subtotal": split["subtotal"], "cgst": split["cgst"], "sgst": split["sgst"], "igst": split["igst"],
        "total": split["total"], "amount_words": inr_in_words(split["total"]),
        "upi_link": upi, "razorpay_link_url": "", "status": target_s["status"], "paid_on": target_s["paid_on"],
        "snapshot_json": json.dumps({
            "gst_pct": (target_c.get("terms") or {}).get("gst_pct") or 0,
            "lines": [{"description": f"Portfolio Management & Profit-Share Fee ({target_s['period_start']} to {target_s['period_end']})",
                       "sac": b.get("sac_code") or "997152", "amount": _r(split["subtotal"])}],
        }),
    }
    inv = _invoice_payload(fake_row, desk, target_c, target_s)
    inv["demo"] = True
    return inv


# ---------------------------------------------------------------------------
# Model Portfolio & 1-Click Multi-Client Rebalancer
# ---------------------------------------------------------------------------

def _clean_model(payload: dict) -> dict:
    p = payload if isinstance(payload, dict) else {}
    name = W._text(p.get("name"), 60)
    if len(name) < 2:
        raise ValueError("Model name: at least two characters.")
    desc = W._text(p.get("description"), 200)
    raw_targets = p.get("targets")
    if not isinstance(raw_targets, list) or not raw_targets:
        raise ValueError("Add at least one stock or mutual fund target weight.")
    if len(raw_targets) > MAX_MODEL_TARGETS:
        raise ValueError(f"A model portfolio can hold up to {MAX_MODEL_TARGETS} securities.")
    seen = set()
    targets = []
    total_w = 0.0
    for i, t in enumerate(raw_targets):
        t = t if isinstance(t, dict) else {}
        sym = W.clean_symbol(t.get("symbol"))
        if sym in seen:
            raise ValueError(f"{sym} is listed twice in this model.")
        seen.add(sym)
        w = W._pos(t.get("weight"), f"{sym} target weight", 100.0)
        total_w += w
        targets.append({
            "symbol": sym,
            "weight": round(w, 2),
            "name": W._text(t.get("name"), 100) or "",
            "asset_class": "mf" if W.is_mf_symbol(sym) else "equity",
        })
    if total_w > 100.05:
        raise ValueError(f"Target weights add up to {total_w:.1f}%. Keep total ≤ 100% (remainder stays in Cash).")
    targets.sort(key=lambda x: -x["weight"])
    return {"name": name, "description": desc, "targets": targets, "cash_weight": round(max(0.0, 100.0 - total_w), 2)}


def _model_dict(row) -> dict:
    targets = json.loads(row["targets"] or "[]")
    tot = sum(float(t.get("weight") or 0) for t in targets)
    return {
        "id": row["id"],
        "name": row["name"],
        "description": row["description"] or "",
        "targets": targets,
        "invested_weight": round(tot, 2),
        "cash_weight": round(max(0.0, 100.0 - tot), 2),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def list_models(user_id: int) -> list[dict]:
    W._require_desk(user_id)
    conn = _conn()
    rows = conn.execute("SELECT * FROM wm_models WHERE user_id=? ORDER BY id DESC", (user_id,)).fetchall()
    return [_model_dict(r) for r in rows]


def save_model(user_id: int, payload: dict, model_id: int = None) -> dict:
    W._require_desk(user_id)
    m = _clean_model(payload)
    conn = _conn()
    now = _now_iso()
    with W._tx_immediate(conn):
        if model_id is None:
            cnt = conn.execute("SELECT COUNT(*) AS n FROM wm_models WHERE user_id=?", (user_id,)).fetchone()["n"]
            if cnt >= MAX_MODELS:
                raise ValueError(f"A desk holds up to {MAX_MODELS} model portfolios.")
            cur = conn.execute(
                "INSERT INTO wm_models(user_id, name, description, targets, created_at, updated_at) VALUES(?,?,?,?,?,?)",
                (user_id, m["name"], m["description"], json.dumps(m["targets"], separators=(",", ":")), now, now),
            )
            mid = cur.lastrowid
        else:
            existing = conn.execute("SELECT id FROM wm_models WHERE id=? AND user_id=?", (model_id, user_id)).fetchone()
            if not existing:
                raise LookupError("No such model portfolio.")
            conn.execute(
                "UPDATE wm_models SET name=?, description=?, targets=?, updated_at=? WHERE id=? AND user_id=?",
                (m["name"], m["description"], json.dumps(m["targets"], separators=(",", ":")), now, model_id, user_id),
            )
            mid = int(model_id)
        row = conn.execute("SELECT * FROM wm_models WHERE id=?", (mid,)).fetchone()
    return _model_dict(row)


def delete_model(user_id: int, model_id: int) -> dict:
    W._require_desk(user_id)
    conn = _conn()
    with W._tx_immediate(conn):
        cur = conn.execute("DELETE FROM wm_models WHERE id=? AND user_id=?", (model_id, user_id))
        if cur.rowcount == 0:
            raise LookupError("No such model portfolio.")
    return {"deleted": int(model_id)}


def sample_models() -> list[dict]:
    """Two ready-to-run Model Portfolios for the live demo desk (?demo=1)."""
    return [
        {
            "id": 1,
            "name": "Core India Compounders + FlexiCap",
            "description": "Balanced large-cap equity compounders anchored by 25% Direct Mutual Funds and 5% tactical cash.",
            "targets": [
                {"symbol": "MF:122639", "weight": 15.0, "name": "Parag Parikh Flexi Cap Direct Growth", "asset_class": "mf"},
                {"symbol": "MF:118989", "weight": 10.0, "name": "HDFC Mid-Cap Opportunities Direct Growth", "asset_class": "mf"},
                {"symbol": "HDFCBANK", "weight": 15.0, "name": "HDFC Bank", "asset_class": "equity"},
                {"symbol": "ICICIBANK", "weight": 12.0, "name": "ICICI Bank", "asset_class": "equity"},
                {"symbol": "RELIANCE", "weight": 12.0, "name": "Reliance Industries", "asset_class": "equity"},
                {"symbol": "HAL", "weight": 11.0, "name": "Hindustan Aeronautics", "asset_class": "equity"},
                {"symbol": "BHARTIARTL", "weight": 10.0, "name": "Bharti Airtel", "asset_class": "equity"},
                {"symbol": "LT", "weight": 10.0, "name": "Larsen & Toubro", "asset_class": "equity"},
            ],
            "invested_weight": 95.0,
            "cash_weight": 5.0,
            "demo": True,
        },
        {
            "id": 2,
            "name": "Defensive Quality & Cashflow",
            "description": "Lower-beta bluechips + core mutual funds for conservative and retirement mandates.",
            "targets": [
                {"symbol": "MF:122639", "weight": 25.0, "name": "Parag Parikh Flexi Cap Direct Growth", "asset_class": "mf"},
                {"symbol": "HDFCBANK", "weight": 18.0, "name": "HDFC Bank", "asset_class": "equity"},
                {"symbol": "ITC", "weight": 15.0, "name": "ITC", "asset_class": "equity"},
                {"symbol": "SUNPHARMA", "weight": 15.0, "name": "Sun Pharmaceutical", "asset_class": "equity"},
                {"symbol": "TCS", "weight": 15.0, "name": "Tata Consultancy Services", "asset_class": "equity"},
            ],
            "invested_weight": 88.0,
            "cash_weight": 12.0,
            "demo": True,
        },
    ]


def rebalance_book(book: dict, model: dict, quotes: dict = None, client_ids: list = None,
                   min_trade_inr: float = 2500.0) -> dict:
    """Compute exact multi-client drift, Alignment Score, buy/sell orders, and tax hints."""
    quotes = quotes or {}
    targets = {t["symbol"]: t for t in model.get("targets") or []}
    target_cash_pct = float(model.get("cash_weight") if model.get("cash_weight") is not None
                            else max(0.0, 100.0 - sum(float(t["weight"]) for t in targets.values())))
    wanted_ids = {int(x) for x in client_ids} if client_ids else None
    as_of_d = W._d(book.get("as_of") or W.today().isoformat())

    # Build fallback price map from all holdings in the book + quotes
    px_map = {}
    name_map = {}
    for s, q in quotes.items():
        if q.get("ltp"):
            px_map[s] = float(q["ltp"])
        if q.get("name"):
            name_map[s] = q["name"]
    for c in book.get("clients") or []:
        for h in c.get("holdings") or []:
            if h.get("ltp"):
                px_map.setdefault(h["symbol"], float(h["ltp"]))
            if h.get("name"):
                name_map.setdefault(h["symbol"], h["name"])

    results = []
    tot_buy = tot_sell = 0.0
    scores = []

    for c in book.get("clients") or []:
        if c.get("status") == "closed":
            continue
        if wanted_ids is not None and int(c["id"]) not in wanted_ids:
            continue
        val = float(c.get("value") or 0.0)
        if val <= 100.0:
            continue

        held = {h["symbol"]: h for h in c.get("holdings") or []}
        all_syms = sorted(set(targets.keys()) | set(held.keys()))

        trades = []
        buy_px = {}
        abs_drift_sum = 0.0
        c_buy = c_sell = 0.0

        for sym in all_syms:
            h = held.get(sym)
            tgt = targets.get(sym)
            cur_val = float(h["value"]) if h else 0.0
            cur_wt = 100.0 * cur_val / val if val > 0 else 0.0
            tgt_wt = float(tgt["weight"]) if tgt else 0.0
            tgt_val = val * tgt_wt / 100.0
            drift_pct = cur_wt - tgt_wt
            abs_drift_sum += abs(drift_pct)

            delta_val = tgt_val - cur_val
            is_mf = W.is_mf_symbol(sym)
            ltp = float(h["ltp"]) if (h and h.get("ltp")) else px_map.get(sym)

            action = "HOLD"
            order_qty = 0.0
            est_val = 0.0
            tax_hint = ""

            if not tgt and h and cur_val >= min_trade_inr:
                action = "EXIT"
                order_qty = float(h["qty"])
                est_val = cur_val
            elif abs(delta_val) >= min_trade_inr:
                action = "BUY" if delta_val > 0 else "SELL"
                if ltp and ltp > 0:
                    raw_q = abs(delta_val) / ltp
                    if action == "SELL" and h:
                        raw_q = min(raw_q, float(h["qty"]))
                    # Shares trade whole, and the count is rounded DOWN:
                    # max(1, round()) turned a Rs 3,000 gap in a Rs 1,35,000
                    # share into "BUY 1". A gap under one share is no order.
                    order_qty = round(raw_q, 3) if is_mf else float(math.floor(raw_q + 1e-9))
                    if action == "SELL" and h:
                        order_qty = min(order_qty, float(h["qty"]))
                    if order_qty <= 0:
                        action = "HOLD"
                    est_val = round(order_qty * ltp, 2)
                else:
                    est_val = round(abs(delta_val), 2)

            if action in ("SELL", "EXIT") and h:
                # Check FIFO lot holding period to flag short-term vs long-term tax!
                lots = h.get("lots") or []
                if lots:
                    pnl = float(h.get("pnl") or 0.0)
                    if pnl > 500 and is_mf and not WMF.is_equity_taxed(sym, h.get("sector"), h.get("name")):
                        # Debt, liquid, gold and overseas funds are not taxed
                        # at the share rates; no rate is named for them.
                        tax_hint = "Tax depends on fund type"
                    elif pnl > 500:
                        tax_hint = "LTCG (12.5%)" if WA.is_long_term(lots[0]["date"], as_of_d) else "STCG (20%)"
                    elif pnl < -500:
                        tax_hint = "Tax-loss offset"

            if action in ("SELL", "EXIT"):
                c_sell += est_val
            elif action == "BUY" and ltp and ltp > 0:
                buy_px[sym] = ltp

            trades.append({
                "symbol": sym,
                "name": (h.get("name") if h else None) or (tgt.get("name") if tgt else None) or name_map.get(sym) or sym,
                "asset_class": "mf" if is_mf else "equity",
                "current_wt": round(cur_wt, 1),
                "target_wt": round(tgt_wt, 1),
                "drift_pct": round(drift_pct, 1),
                "current_val": round(cur_val, 2),
                "target_val": round(tgt_val, 2),
                "delta_val": round(delta_val, 2),
                "action": action,
                "qty": order_qty,
                "ltp": round(ltp, 2) if ltp else None,
                "est_val": round(est_val, 2),
                "tax_hint": tax_hint,
            })

        # Buys are paid for with the cash in the account plus what the sells
        # raise, and no more. Largest gap first; the buy that does not fit is
        # cut to what is left, and dropped if that is under the minimum trade.
        left = max(float(c.get("cash") or 0.0), 0.0) + c_sell
        for t in sorted((t for t in trades if t["action"] == "BUY"), key=lambda t: -t["delta_val"]):
            if t["est_val"] > left + 0.005:
                px = buy_px.get(t["symbol"])
                if px:
                    t["qty"] = (math.floor(left / px * 1000) / 1000.0 if t["asset_class"] == "mf"
                                else float(math.floor(left / px + 1e-9)))
                    t["est_val"] = round(t["qty"] * px, 2)
                else:
                    t["est_val"] = round(max(left, 0.0), 2)
                if t["est_val"] < min_trade_inr or (px and t["qty"] <= 0):
                    t["action"], t["qty"], t["est_val"] = "HOLD", 0.0, 0.0
            left -= t["est_val"]
            c_buy += t["est_val"]

        cur_cash_wt = 100.0 * max(float(c.get("cash") or 0.0), 0.0) / val
        abs_drift_sum += abs(cur_cash_wt - target_cash_pct)
        alignment = round(max(0.0, min(100.0, 100.0 - 0.5 * abs_drift_sum)), 1)
        scores.append(alignment)
        tot_buy += c_buy
        tot_sell += c_sell

        # Sort actionable trades first: EXIT -> SELL -> BUY -> HOLD
        ord_rank = {"EXIT": 0, "SELL": 1, "BUY": 2, "HOLD": 3}
        trades.sort(key=lambda t: (ord_rank.get(t["action"], 9), -abs(t["delta_val"])))
        actionable = [t for t in trades if t["action"] != "HOLD"]

        # Pre-built clean WhatsApp rebalance message for this client
        first_name = (c["name"] or "there").split()[0]
        wa_lines = [f"Hi {first_name}, here is your portfolio rebalance plan ({model['name']}):"]
        if actionable:
            for t in actionable[:10]:
                q_str = f"{t['qty']:g} {'units' if t['asset_class'] == 'mf' else 'sh'}" if t["qty"] else ""
                nm_lbl = t["name"] if t["asset_class"] == "mf" else t["symbol"]
                wa_lines.append(f"• {t['action']} {nm_lbl}" + (f" ({q_str})" if q_str else "")
                                + f" — approx {W._inr(t['est_val'])} ({t['current_wt']}% → {t['target_wt']}%)")
        else:
            wa_lines.append("Your portfolio is already closely aligned with the model — no trades needed right now.")
        wa_lines.append("\nPlease confirm before placing orders in your demat account.")

        results.append({
            "client_id": c["id"],
            "name": c["name"],
            "code": c.get("code") or "",
            "color": c.get("color") or "gold",
            "phone": c.get("phone") or "",
            "value": round(val, 2),
            "cash": round(float(c.get("cash") or 0.0), 2),
            "cash_wt": round(cur_cash_wt, 1),
            "target_cash_wt": round(target_cash_pct, 1),
            "alignment": alignment,
            "buy_total": round(c_buy, 2),
            "sell_total": round(c_sell, 2),
            "net_cash_delta": round(c_sell - c_buy, 2),
            "action_count": len(actionable),
            "trades": trades,
            "whatsapp": "\n".join(wa_lines),
        })

    results.sort(key=lambda r: (r["alignment"], -r["value"]))
    avg_align = round(sum(scores) / len(scores), 1) if scores else 100.0
    return {
        "model": model,
        "as_of": book.get("as_of") or W.today().isoformat(),
        "min_trade_inr": min_trade_inr,
        "summary": {
            "clients": len(results),
            "avg_alignment": avg_align,
            "total_buy": round(tot_buy, 2),
            "total_sell": round(tot_sell, 2),
            "total_orders": sum(r["action_count"] for r in results),
        },
        "clients": results,
    }
