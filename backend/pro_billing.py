"""
pro_billing.py — paid Altaha Pro for readers (Razorpay), and the check that
says whether an account has it.

WHAT IS SOLD
  Two prepaid passes, priced as pro.html shows them: a quarter for ₹5,000 and
  a year for ₹15,000. Each is one payment for one period. Nothing renews by
  itself: a member pays again when the period ends, and a payment made early
  is added to the end of the time already bought, never on top of it.

HOW A PAYMENT BECOMES A PLAN
  The same three steps as the Wealth Desk (wealth_billing.py):
    1. /pro/checkout creates a Razorpay order and writes the order, the
       account and the price into `pro_orders`.
    2. The browser pays and posts back order|payment|signature. The signature
       proves Razorpay took a payment for that order and nothing more, so the
       plan and the account are read from the stored row.
    3. The webhook settles the same order if the browser never comes back
       (a closed tab, a UPI app that did not return). An order activates once.

THE SWITCH
  `PRO_BILLING_ENFORCE` decides whether the Pro features ask for a paid plan.
  Unset or off, every feature stays open exactly as during the founding beta,
  and people can still pay. Turning it on is the launch.

ZERO NEW DEPENDENCIES: stdlib + `requests`, as wealth_billing.py.
"""
from __future__ import annotations

import contextlib
import datetime as dt
import hashlib
import hmac
import os

import accounts

PLANS = {
    "quarterly": {"id": "quarterly", "name": "Pro · Quarterly", "amount_inr": 5000, "days": 92,
                  "blurb": "₹5,000 a quarter"},
    "yearly": {"id": "yearly", "name": "Pro · Yearly", "amount_inr": 15000, "days": 366,
               "blurb": "₹15,000 a year"},
}
PLAN_ORDER = ("quarterly", "yearly")
# Longest a comped grant may run, so a typo in an admin call cannot hand out
# a plan that never ends.
MAX_GRANT_DAYS = 3660


def enforced() -> bool:
    return os.environ.get("PRO_BILLING_ENFORCE", "").strip().lower() in ("1", "true", "on", "yes")


def razorpay_configured() -> bool:
    return bool(os.environ.get("RAZORPAY_KEY_ID", "").strip()
                and os.environ.get("RAZORPAY_KEY_SECRET", "").strip())


def _conn():
    return accounts._connect()


@contextlib.contextmanager
def _tx(conn):
    """Take SQLite's write lock up front, so a double-click or the browser and
    the webhook arriving together cannot both find the order unpaid."""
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


def _now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def _today() -> dt.date:
    return dt.datetime.now(dt.timezone.utc).date()


def list_plans() -> dict:
    return {
        "plans": [PLANS[k] for k in PLAN_ORDER],
        "checkout_live": razorpay_configured(),
        "enforced": enforced(),
        "currency": "INR",
    }


def status(user_id: int) -> dict:
    """The account's Pro standing: whether it is paid up, and until when."""
    row = _conn().execute("SELECT * FROM pro_subscriptions WHERE user_id=?", (user_id,)).fetchone()
    if not row:
        return {"active": False, "plan": None, "current_period_end": None, "expired": False}
    end = str(row["current_period_end"] or "")
    live = row["status"] == "active" and end >= _today().isoformat()
    return {
        "active": bool(live),
        "plan": row["plan"],
        "plan_name": PLANS.get(row["plan"], {}).get("name") or "Pro",
        "current_period_end": end or None,
        "expired": not live,
        "started_at": row["started_at"],
    }


def is_pro(user_id: int) -> bool:
    return bool(status(user_id)["active"])


def _extend(conn, user_id: int, plan_id: str, days: int, order_id: str = "", payment_id: str = "",
            amount_inr: float = None, source: str = "razorpay") -> None:
    """Add `days` to the account's Pro time. Time still unspent is kept: a
    renewal paid a week early ends a week later, not on the same day."""
    today = _today()
    row = conn.execute("SELECT status, current_period_end FROM pro_subscriptions WHERE user_id=?",
                       (user_id,)).fetchone()
    start = today
    if row and row["status"] == "active":
        try:
            start = max(today, dt.date.fromisoformat(str(row["current_period_end"])))
        except ValueError:
            start = today
    end = (start + dt.timedelta(days=days)).isoformat()
    now = _now_iso()
    conn.execute(
        "INSERT INTO pro_subscriptions(user_id, plan, status, started_at, current_period_end, order_id, "
        "payment_id, amount_inr, source, updated_at) VALUES(?,?,'active',?,?,?,?,?,?,?) "
        "ON CONFLICT(user_id) DO UPDATE SET plan=excluded.plan, status='active', "
        "current_period_end=excluded.current_period_end, order_id=excluded.order_id, "
        "payment_id=excluded.payment_id, amount_inr=excluded.amount_inr, source=excluded.source, "
        "updated_at=excluded.updated_at",
        (user_id, plan_id, now, end, order_id or None, payment_id or None, amount_inr, source, now),
    )


def create_checkout(user_id: int, plan: str) -> dict:
    """Start a Razorpay order for a Pro pass. Without keys on the server it
    answers in preview mode and charges nothing."""
    pid = str(plan or "").strip().lower()
    if pid == "annual":
        pid = "yearly"
    if pid not in PLANS:
        raise ValueError("Choose the quarterly or the yearly plan.")
    spec = PLANS[pid]
    amount_paise = int(spec["amount_inr"]) * 100

    key_id = os.environ.get("RAZORPAY_KEY_ID", "").strip()
    key_secret = os.environ.get("RAZORPAY_KEY_SECRET", "").strip()
    if not key_id or not key_secret:
        return {"mode": "preview", "plan": pid, "plan_name": spec["name"], "amount_inr": spec["amount_inr"],
                "message": "Payments are not switched on yet. Nothing was charged."}

    import requests
    receipt = f"pro_{user_id}_{pid}_{int(dt.datetime.now(dt.timezone.utc).timestamp())}"[:40]
    try:
        resp = requests.post(
            "https://api.razorpay.com/v1/orders",
            auth=(key_id, key_secret),
            json={"amount": amount_paise, "currency": "INR", "receipt": receipt,
                  "notes": {"user_id": str(user_id), "plan": pid, "product": "altaha-pro"}},
            timeout=15,
        )
        resp.raise_for_status()
        order_id = str(resp.json()["id"]).strip()
        if not order_id:
            raise KeyError("id")
    except Exception as e:
        raise ValueError(f"Could not start the payment right now ({type(e).__name__}). "
                         "Nothing was charged. Try again in a moment.")

    conn = _conn()
    with _tx(conn):
        conn.execute(
            "INSERT OR IGNORE INTO pro_orders(order_id, user_id, plan, amount_paise, status, created_at) "
            "VALUES(?,?,?,?,'created',?)", (order_id, user_id, pid, amount_paise, _now_iso()))
    return {"mode": "razorpay", "key_id": key_id, "order_id": order_id, "amount_paise": amount_paise,
            "amount_inr": spec["amount_inr"], "currency": "INR", "plan": pid, "plan_name": spec["name"],
            "description": f"Altaha {spec['name']}"}


def settle_order(order_id: str, payment_id: str, user_id: int = None, paid_paise: int = None):
    """Mark a stored Pro order paid and add its time to the account, once.
    Returns (order row or None, outcome): "activated", "already" (paid
    before, nothing added), "short" (less was paid than the price) or
    "unknown" (no such Pro order, or it belongs to another account)."""
    conn = _conn()
    with _tx(conn):
        row = conn.execute("SELECT * FROM pro_orders WHERE order_id=?", (order_id,)).fetchone()
        if not row or row["plan"] not in PLANS:
            return None, "unknown"
        if user_id is not None and int(row["user_id"]) != int(user_id):
            return None, "unknown"
        if row["status"] != "created":
            return row, "already"
        if paid_paise is not None and paid_paise < int(row["amount_paise"]):
            return row, "short"
        conn.execute("UPDATE pro_orders SET status='paid', payment_id=?, paid_at=? WHERE order_id=?",
                     (payment_id or None, _now_iso(), order_id))
        _extend(conn, int(row["user_id"]), row["plan"], PLANS[row["plan"]]["days"], order_id=order_id,
                payment_id=payment_id, amount_inr=round(int(row["amount_paise"]) / 100.0, 2))
    return row, "activated"


def verify_payment(user_id: int, order_id: str, payment_id: str, signature: str) -> dict:
    """Check Razorpay's checkout signature (HMAC-SHA256 of order|payment) and
    activate the plan the stored order names. A repeat answers with the
    account as it stands and adds nothing."""
    key_secret = os.environ.get("RAZORPAY_KEY_SECRET", "").strip()
    if not key_secret:
        raise ValueError("Payments are not configured on this server.")
    oid = str(order_id or "").strip()
    pay_id = str(payment_id or "").strip()
    sig = str(signature or "").strip()
    if not oid or not pay_id or not sig:
        raise ValueError("Missing payment confirmation fields.")
    expected = hmac.new(key_secret.encode("utf-8"), f"{oid}|{pay_id}".encode("utf-8"), hashlib.sha256).hexdigest()
    if not sig.isascii() or not hmac.compare_digest(expected, sig):
        raise ValueError("Payment signature verification failed.")
    row, outcome = settle_order(oid, pay_id, user_id=user_id)
    if row is None:
        raise ValueError("This payment does not match a checkout started from this account. "
                         "If money left your account, write to support with the payment id.")
    st = status(user_id)
    if outcome != "activated":
        st["already_processed"] = True
    return st


def settle_from_webhook(order_id: str, payment_id: str, paid_paise: int) -> str:
    """Called by the shared Razorpay webhook (wealth_billing.handle_webhook)
    for an order that is not a Wealth Desk one. The signature was checked
    there. Returns the outcome, "unknown" when it is not a Pro order either."""
    _row, outcome = settle_order(order_id, payment_id, paid_paise=paid_paise)
    return outcome


def grant(email: str, days: int, plan: str = "yearly") -> dict:
    """Give an account Pro time without a payment: a founding member, or the
    fix for a payment that was taken and never activated. Admin only."""
    addr = accounts.valid_email(email)
    if not addr:
        raise ValueError("That is not an email address.")
    try:
        n = int(days)
    except (TypeError, ValueError):
        raise ValueError("Give the number of days as a whole number.")
    if not 1 <= n <= MAX_GRANT_DAYS:
        raise ValueError(f"Days must be between 1 and {MAX_GRANT_DAYS}.")
    pid = plan if plan in PLANS else "yearly"
    conn = _conn()
    user = conn.execute("SELECT id FROM users WHERE email=?", (addr,)).fetchone()
    if not user:
        raise LookupError("No account has that address. They need to sign in once first.")
    with _tx(conn):
        _extend(conn, int(user["id"]), pid, n, amount_inr=0.0, source="grant")
    return {"email": addr, **status(int(user["id"]))}


def summary() -> dict:
    """Counts for the owner: who is paid up, and what has been collected."""
    conn = _conn()
    today = _today().isoformat()
    active = conn.execute(
        "SELECT plan, COUNT(*) n FROM pro_subscriptions WHERE status='active' AND current_period_end>=? "
        "GROUP BY plan", (today,)).fetchall()
    paid = conn.execute(
        "SELECT COUNT(*) n, COALESCE(SUM(amount_paise),0) p FROM pro_orders WHERE status='paid'").fetchone()
    return {
        "active": sum(r["n"] for r in active),
        "active_by_plan": {r["plan"]: r["n"] for r in active},
        "paid_orders": paid["n"],
        "collected_inr": round(paid["p"] / 100.0, 2),
        "checkout_live": razorpay_configured(),
        "enforced": enforced(),
    }
