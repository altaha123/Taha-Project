"""
wealth_routes.py — every route for the Wealth desk, in one router.

The rules live in wealth.py; this file turns them into HTTP. Errors arrive as
exceptions and leave as status codes, the same table advisor_routes.py uses:

  ValueError       400  something typed is not acceptable, with a sentence
  PermissionError  403  signed in, but there is no desk yet
  LookupError      404  not there — or not yours, which is answered the same,
                        so one manager cannot probe for another's client ids
  sqlite3.Error    503  the accounts database cannot be reached

Routes
  GET    /wealth/desk                          my desk, or null
  PUT    /wealth/desk                          set it up, or edit it
  DELETE /wealth/desk                          everything on it, gone ({confirm: "DELETE"})
  GET    /wealth/book                          the whole book, valued at live prices
  GET    /wealth/research                      latest and original cases on this desk
  POST   /wealth/research                      append a revision against a known base id
  GET    /wealth/research/archive              search revisions, newest first
  GET    /wealth/demo                          a sample book, no sign-in, nothing stored
  POST   /wealth/clients                       add a client
  PUT    /wealth/clients/{id}                  edit a client, their terms, their status
  DELETE /wealth/clients/{id}                  remove a client and their ledger
  POST   /wealth/clients/{id}/events           add trades / money / dividends / splits
  POST   /wealth/clients/{id}/import           paste rows from a spreadsheet
  DELETE /wealth/clients/{id}/events/{eid}     remove one ledger entry
  PUT    /wealth/clients/{id}/events/{eid}     correct one ledger entry
  PUT    /wealth/clients/{id}/events           correct several at once ({edits: [...]})
  PUT    /wealth/clients/{id}/holdings/{sym}   a holding's average buying / recommended price
  POST   /wealth/isin                          ISINs to NSE symbols, for a broker's statement
  POST   /wealth/clients/{id}/statement/plan   what a holdings statement would change
  POST   /wealth/clients/{id}/statement/apply  take it in
  POST   /wealth/clients/{id}/settle           crystallise the fee for the period
  POST   /wealth/clients/{id}/past             record a settlement made before Altaha
  POST   /wealth/settlements/{sid}             mark due / paid / waived
  DELETE /wealth/settlements/{sid}             undo the latest settlement
  POST   /wealth/recs                          make a recommendation
  PUT    /wealth/recs/{id}                     edit, or close it
  DELETE /wealth/recs/{id}                     delete it (the fills stay)
  POST   /wealth/recs/{id}/apply               book it for many clients at once
  PUT    /wealth/prices                        set (or clear) a hand price
  POST   /wealth/corporate-action              a bonus or split, for every client holding it
  GET    /wealth/news                          the week's filings and press on the stocks the book holds
  GET    /wealth/demo/news                     the same, for the sample desk
  GET    /wealth/shared                        portfolios a manager shows me, read-only
  GET    /wealth/export.csv?what=              holdings | ledger | fees | gains
  GET    /wealth/share                         who has access, any move on offer (owner)
  POST   /wealth/share/members                 let an email in, as viewer or partner
  PUT    /wealth/share/members/{id}            change their access
  DELETE /wealth/share/members/{id}            take it away
  POST   /wealth/share/leave                   a member leaves a desk shared with them
  POST   /wealth/share/transfer                offer the whole desk to another email
  DELETE /wealth/share/transfer                withdraw the offer
  POST   /wealth/share/transfer/{id}/accept    the person it was offered to takes it ({merge, keep})
  POST   /wealth/share/transfer/{id}/decline   or does not
  GET    /wealth/backup.json                   the whole desk as one file (owner)
  POST   /wealth/restore                       add a backup's clients to my desk
  GET    /wealth/activity                      who changed what, newest first
  POST   /wealth/terms/apply                   one fee term, for the desk and every client (owner)
  GET    /wealth/pulse                         sectors against the news, stock ideas, losses to book by 31 March
  GET    /wealth/demo/pulse                    the same, for the sample desk

ANOTHER PERSON'S DESK
Any route can carry ?desk=<owner id>. It then acts on that desk, if its owner
has let the signed-in email in: a viewer may read, a partner may also write,
and only the owner may share, move, back up, restore or close it. A desk that
is not shared with the caller answers 404, the same as one that is not there.
"""
from __future__ import annotations

import contextvars
import csv
import io
import sqlite3
from typing import Optional

from fastapi import APIRouter, Body, Depends, Header, HTTPException, Request
from fastapi.responses import Response

import accounts
import wealth as W
import wealth_advisor as WA
import wealth_billing as WB
import wealth_cas as WC
import wealth_insights as WI
import wealth_market as WM
import wealth_mf as WMF
import wealth_news as WN
import wealth_share as WS
import wealth_research as WR

# Which desk a request is about, and whether it means to change it. Set once
# per request from the query string, so no handler has to carry it. A handler
# called directly (the tests do) finds nothing here and acts on the caller's
# own desk with every right.
_CTX = contextvars.ContextVar("wealth_desk", default=None)


async def _desk_ctx(request: Request):
    _CTX.set({"desk": (request.query_params.get("desk") or "").strip(),
              "write": request.method not in ("GET", "HEAD", "OPTIONS")})


router = APIRouter(tags=["wealth"], dependencies=[Depends(_desk_ctx)])

# main.py points this at the universe scan rows already in memory, so a quote
# carries the Altaha Score, the company's name and its sector at no cost.
SCAN_ROWS = lambda: []                                        # noqa: E731
# Tests replace this with a dict of rows; production asks watchlist_quotes.
QUOTES = None
# Tests replace this with (filings, press, status); production reads the
# filing and press caches already in memory (wealth_news.gather).
NEWS = None
# Tests replace this with (scan_rows, filings, press, momentum); production
# reads the whole market's filings and press, and the sector indices, from
# the caches the rest of the site keeps.
PULSE = None


def _bearer(authorization: Optional[str]) -> str:
    if not authorization:
        return ""
    parts = authorization.split(None, 1)
    return parts[1].strip() if len(parts) == 2 and parts[0].lower() == "bearer" else ""


def _do(fn, *a, **k):
    try:
        return fn(*a, **k)
    except PermissionError as e:
        raise HTTPException(403, str(e))
    except LookupError as e:
        raise HTTPException(404, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))
    except sqlite3.Error as e:
        print(f"[wealth] database: {type(e).__name__}: {e}", flush=True)
        raise HTTPException(503, "The wealth desk is unavailable just now. Try again in a minute.")


def _whole(v, what: str) -> int:
    """A whole number out of a request body, or a plain 400. A bare int("x")
    in a route is a 500, which tells the person who sent it nothing."""
    f = W._num(v)
    if f is None or f != int(f):
        raise HTTPException(400, f"{what} must be a whole number.")
    return int(f)


def _client_ids(v):
    """The clients a request is limited to: None for all of them."""
    if not v:
        return None
    if not isinstance(v, list):
        raise HTTPException(400, "client_ids must be a list of client numbers.")
    return [_whole(x, "Each client id") for x in v]


def _min_trade(v) -> float:
    if not v:
        return 2500.0
    f = W._num(v)
    if f is None:
        raise HTTPException(400, "The smallest trade must be a number of rupees.")
    return max(100.0, f)


def _user(authorization: Optional[str]) -> dict:
    user = _do(accounts.user_for_session, _bearer(authorization))
    if not user:
        raise HTTPException(401, "Sign in to use your wealth desk.")
    return user


def _other_desk(user: dict):
    """The desk id in ?desk=, when it names somebody else's desk."""
    ctx = _CTX.get() or {}
    target = ctx.get("desk")
    if not target or target == str(user["id"]):
        return None, ctx
    return target, ctx


def _manager(authorization: Optional[str], owner_only: bool = False) -> dict:
    """Who is asking, and whose desk they are acting on. The returned `id` is
    the DESK's (its owner's account), so every rule in wealth.py is applied to
    the right book; `actor` is the person, for the activity trail."""
    user = _user(authorization)
    target, ctx = _other_desk(user)
    if target is not None:
        role = _do(WS.role_for, target, user["email"])
        if not role:
            raise HTTPException(404, "That desk is not shared with you.")
        if owner_only:
            raise HTTPException(403, "Only the desk's owner can do that.")
        if ctx.get("write") and role != "partner":
            raise HTTPException(403, "You can look at this desk but not change it. "
                                     "Ask its owner for partner access.")
        return dict(user, id=int(target), actor=user["email"], actor_id=user["id"], role=role)
    if not _do(W.has_desk, user["id"]):
        raise HTTPException(403, "Set up your wealth desk first.")
    return dict(user, actor=user["email"], actor_id=user["id"], role="owner")


def _note(user: dict, verb: str, detail: str = "", client_id=None) -> None:
    WS.log(user["id"], user.get("actor") or user.get("email") or "?", verb, detail, client_id)


def _cname(user: dict, client_id) -> str:
    try:
        return W._client_row(W._conn(), user["id"], client_id)["name"]
    except Exception:
        return ""


def _quotes(symbols) -> tuple:
    """({SYMBOL: row}, pending, market_open). Routes `MF:<code>` mutual fund
    symbols to AMFI's daily NAV feed and equity symbols to watchlist_quotes."""
    if QUOTES is not None:
        rows = QUOTES() if callable(QUOTES) else QUOTES
        return {s: rows[s] for s in symbols if s in rows}, [], False
    if not symbols:
        return {}, [], False
    mf_syms = [s for s in symbols if W.is_mf_symbol(s)]
    eq_syms = [s for s in symbols if not W.is_mf_symbol(s)]
    rows, pending, mo = {}, [], False
    if mf_syms:
        try:
            mf_rows, mf_miss = WMF.nav_quotes(mf_syms)
            rows.update(mf_rows)
            pending.extend(mf_miss)
        except Exception as e:                                # pragma: no cover
            print(f"[wealth] amfi navs: {type(e).__name__}: {e}", flush=True)
            pending.extend(mf_syms)
    if not eq_syms:
        return rows, pending, mo
    try:
        import watchlist_quotes as WQ
    except Exception:                                         # pragma: no cover
        return rows, pending + list(eq_syms), False
    try:
        scan = SCAN_ROWS() or []
    except Exception:
        scan = []
    for i in range(0, len(eq_syms), WQ.MAX_SYMBOLS):
        chunk = eq_syms[i:i + WQ.MAX_SYMBOLS]
        try:
            d = WQ.quotes(chunk, scan_rows=scan)
        except Exception as e:                                # pragma: no cover
            print(f"[wealth] quotes: {type(e).__name__}: {e}", flush=True)
            pending.extend(chunk)
            continue
        mo = d.get("market_open", mo)
        for r in d.get("rows") or []:
            rows[r["symbol"]] = r
        pending.extend(d.get("pending") or [])
    return rows, pending, mo


def _book(user_id: int) -> dict:
    data = _do(W.load, user_id)
    if not data:
        raise HTTPException(403, "Set up your wealth desk first.")
    quotes, pending, mo = _quotes(W.symbols_needed(data))
    return W.compute_book(data, quotes, pending=pending, market_open=mo)


def _access(user: dict) -> dict:
    """Who the reader is on this desk, for the page to draw the right buttons."""
    owner = user.get("role", "owner") == "owner"
    return {"role": user.get("role", "owner"), "owner_id": user["id"], "me": user.get("actor") or user["email"],
            "can_write": user.get("role", "owner") in ("owner", "partner"), "owner": owner}


# ── The desk ────────────────────────────────────────────────────────────────

@router.get("/wealth/desk")
def wealth_desk(authorization: Optional[str] = Header(None)):
    user = _user(authorization)
    shared = _do(W.shared_with, user["email"])
    return {"desk": _do(W.get_desk, user["id"]), "email": user["email"], "shared": len(shared),
            "user_id": user["id"], "desks": _do(WS.desks_for, user["email"]),
            "incoming": _do(WS.incoming, user["email"]),
            "registrations": [{"id": k, "label": v["label"], "hint": v["hint"]}
                              for k, v in W.REGISTRATIONS.items()],
            "default_terms": W.DEFAULT_TERMS, "fee_note": W.FEE_NOTE, "disclaimer": W.DISCLAIMER}


@router.put("/wealth/desk")
def wealth_save_desk(payload: dict = Body(...), authorization: Optional[str] = Header(None)):
    user = _user(authorization)
    if _other_desk(user)[0] is not None:
        raise HTTPException(403, "Only the desk's owner can change its profile and default terms.")
    new = not _do(W.has_desk, user["id"])
    desk = _do(W.save_desk, user["id"], payload)
    WS.log(user["id"], user["email"], "Opened the desk" if new else "Edited the desk profile", desk["display_name"])
    return {"desk": desk}


@router.delete("/wealth/desk")
def wealth_delete_desk(payload: dict = Body(default={}), authorization: Optional[str] = Header(None)):
    user = _manager(authorization, owner_only=True)
    if str((payload or {}).get("confirm") or "") != "DELETE":
        raise HTTPException(400, 'Type DELETE to confirm. Every client, trade and settlement goes with it.')
    return {"deleted": _do(W.delete_desk, user["id"])}


@router.get("/wealth/evidence")
def company_evidence(symbol: str, terms: str = ""):
    """Public company documents, with no desk or portfolio information."""
    return _do(WR.evidence, symbol, terms)


@router.get("/wealth/research")
def wealth_research(authorization: Optional[str] = Header(None)):
    return _do(WR.latest, _manager(authorization)["id"])


@router.get("/wealth/research/archive")
def research_archive(q: str = "", symbol: str = "", before: int = 0, authorization: Optional[str] = Header(None), on: str = ""):
    return _do(WR.archive, _manager(authorization)["id"], q, symbol, before, on)


@router.post("/wealth/research")
def save_research(payload: dict, authorization: Optional[str] = Header(None)):
    user = _manager(authorization)
    if user["role"] not in ("owner", "partner"):
        raise HTTPException(403, "Only owners and partners can save research.")
    try:
        result = _do(WR.save, user["id"], user["actor"], payload)
    except WR.Conflict as exc:
        raise HTTPException(409, str(exc))
    _note(user, "research", result["symbol"] + " · " + result["action"])
    return result


@router.get("/wealth/book")
def wealth_book(authorization: Optional[str] = Header(None)):
    user = _manager(authorization)
    book = _book(user["id"])
    book["access"] = _access(user)
    book["billing"] = _do(WB.plan_status, user["id"])
    if user["role"] != "owner":
        WS.touch(user["id"], user["actor"])
    return book


@router.get("/wealth/demo")
def wealth_demo():
    """A sample desk anyone can open: five invented clients built around
    today's prices, every screen working, nothing stored."""
    quotes, pending, mo = _quotes(W.sample_symbols())
    data = W.sample_data(quotes)
    book = W.compute_book(data, quotes, pending=pending, market_open=mo, demo=True)
    book["billing"] = {
        "plan": "firm", "plan_name": "Firm", "billing_cycle": "yearly", "status": "active",
        "clients_used": 5, "clients_total": 5, "client_limit": 150,
        "seats_used": 2, "seat_limit": 10, "white_label": True, "rebalancer": True,
        "grandfathered": False, "can_add_client": True,
        "billing_enforced": WB.billing_enforced(), "razorpay_live": WB.razorpay_configured(),
        "demo": True,
    }
    return book


# ── News and filings ────────────────────────────────────────────────────────

def _news(book: dict) -> dict:
    """The week's filings and press on every stock the book holds. Read from
    memory; the briefs still to be written are queued behind the answer."""
    holdings = WN.holdings_from_book(book)
    if NEWS is not None:
        filings, press, status = NEWS() if callable(NEWS) else NEWS
    else:
        filings, press, status = WN.gather([h["symbol"] for h in holdings])
    payload = WN.build(holdings, filings, press, WN.briefs(), configured=WN.configured(), status=status)
    payload["briefs"]["pending"] = WN.queue(payload)
    payload["demo"] = bool(book.get("demo"))
    return payload


@router.get("/wealth/news")
def wealth_news(authorization: Optional[str] = Header(None)):
    user = _manager(authorization)
    return _news(_book(user["id"]))


@router.get("/wealth/demo/news")
def wealth_demo_news():
    """The sample desk's stocks. Public, like the sample desk itself: the
    stocks are a fixed list of fifteen, so the briefs it can ask for are
    bounded, and each is written once for everybody."""
    quotes, pending, mo = _quotes(W.sample_symbols())
    return _news(W.compute_book(W.sample_data(quotes), quotes, pending=pending, market_open=mo, demo=True))


@router.post("/wealth/terms/apply")
def wealth_apply_terms(payload: dict = Body(...), authorization: Optional[str] = Header(None)):
    """Change a fee term for the desk's default and every client at once,
    e.g. {"terms": {"basis": "realised"}} for a desk that charges on booked
    profit. It rewrites every client's agreement, so it is the owner's."""
    user = _manager(authorization, owner_only=True)
    out = _do(W.apply_terms_all, user["id"], (payload or {}).get("terms"))
    _note(user, "Changed the fee terms for every client", out["terms_label"])
    return out


# ── The book against the market ─────────────────────────────────────────────

_warming = {"on": False}


def _momentum():
    """Sector index returns if they are already cached; warmed behind the
    answer otherwise, so a page never waits on a download."""
    try:
        import sectors as SX
    except Exception:                                         # pragma: no cover
        return None
    data = SX._CACHE.get("data")
    if data is None and not _warming["on"]:
        import threading

        def warm():
            try:
                SX.momentum()
            except Exception:
                pass
            finally:
                _warming["on"] = False
        _warming["on"] = True
        threading.Thread(target=warm, daemon=True).start()
    return data


def _market():
    if PULSE is not None:
        return PULSE() if callable(PULSE) else PULSE
    try:
        scan = SCAN_ROWS() or []
    except Exception:
        scan = []
    filings, press = [], []
    try:
        import announcements as ann
        try:
            ann.poll_if_stale(seconds=WN.LIVE_SECONDS)
        except Exception:
            pass
        filings = (ann.feed(limit=200, min_importance="medium") or {}).get("rows") or []
    except Exception as e:                                    # pragma: no cover
        print(f"[wealth] pulse filings: {type(e).__name__}: {e}", flush=True)
    try:
        import news_feed
        press = news_feed.feed(limit=400, max_age_hours=WM.NEWS_DAYS * 24) or []
    except Exception as e:                                    # pragma: no cover
        print(f"[wealth] pulse press: {type(e).__name__}: {e}", flush=True)
    return scan, filings, press, _momentum()


def _pulse(book: dict) -> dict:
    scan, filings, press, momentum = _market()
    out = WM.pulse(book, scan, filings, press, momentum)
    out["demo"] = bool(book.get("demo"))
    return out


@router.get("/wealth/pulse")
def wealth_pulse(authorization: Optional[str] = Header(None)):
    user = _manager(authorization)
    return _pulse(_book(user["id"]))


@router.get("/wealth/demo/pulse")
def wealth_demo_pulse():
    quotes, pending, mo = _quotes(W.sample_symbols())
    return _pulse(W.compute_book(W.sample_data(quotes), quotes, pending=pending, market_open=mo, demo=True))


# ── Clients ─────────────────────────────────────────────────────────────────

_EV_WORD = {"buy": "bought", "sell": "sold", "deposit": "money in", "withdrawal": "money out",
            "dividend": "dividend", "split": "bonus or split"}


def _events_line(evs) -> str:
    """"bought 10 TCS", or "4 entries" for a batch: the trail's one line."""
    evs = evs if isinstance(evs, list) else []
    if len(evs) != 1 or not isinstance(evs[0], dict):
        return f"{len(evs)} entries"
    e = evs[0]
    k = str(e.get("kind") or e.get("side") or "").lower()
    word = _EV_WORD.get(k, "an entry")
    if k in ("buy", "sell"):
        return f"{word} {e.get('qty')} {str(e.get('symbol') or '').upper()}"
    if k == "split":
        return f"{word} on {str(e.get('symbol') or '').upper()}"
    return f"{word} {e.get('amount')}"


@router.post("/wealth/clients")
def wealth_add_client(payload: dict = Body(...), authorization: Optional[str] = Header(None)):
    user = _manager(authorization)
    _do(WB.check_client_quota, user["id"])
    c = _do(W.create_client, user["id"], payload)
    _note(user, "Added a client", c["name"], c["id"])
    return {"client": c}


@router.put("/wealth/clients/{client_id}")
def wealth_edit_client(client_id: int, payload: dict = Body(...), authorization: Optional[str] = Header(None)):
    user = _manager(authorization)
    # Reopening a closed client adds an active client, exactly as a new one
    # does, so it meets the same plan limit (only when billing is enforced).
    if WB.billing_enforced() and isinstance(payload, dict) and "status" in payload \
            and str(payload.get("status") or "").strip().lower() != "closed" \
            and _do(W._client_row, W._conn(), user["id"], client_id)["status"] == "closed":
        _do(WB.check_client_quota, user["id"])
    c = _do(W.update_client, user["id"], client_id, payload)
    _note(user, "Edited a client", c["name"], c["id"])
    return {"client": c}


@router.delete("/wealth/clients/{client_id}")
def wealth_delete_client(client_id: int, authorization: Optional[str] = Header(None)):
    user = _manager(authorization)
    name = _cname(user, client_id)
    out = _do(W.delete_client, user["id"], client_id)
    _note(user, "Removed a client", f"{name}: {out['events']} ledger entries and {out['settlements']} settlements")
    return out


@router.post("/wealth/clients/{client_id}/events")
def wealth_add_events(client_id: int, payload: dict = Body(...), authorization: Optional[str] = Header(None)):
    user = _manager(authorization)
    evs = payload.get("events")
    if evs is None and payload.get("kind"):
        evs = [payload]
    # A browser that retries a request sends the same idempotency_key, and the
    # trade is then written once (wealth.add_events). Without one, as before.
    out = _do(W.add_events, user["id"], client_id, evs, idem_key=payload.get("idempotency_key"))
    if not out.get("duplicate"):
        _note(user, "Added to the ledger", f"{_cname(user, client_id)}: {_events_line(evs)}", client_id)
    return out


@router.post("/wealth/clients/{client_id}/import")
def wealth_import(client_id: int, payload: dict = Body(...), authorization: Optional[str] = Header(None)):
    user = _manager(authorization)
    out = _do(W.import_rows, user["id"], client_id, payload.get("text"), payload.get("date"),
              idem_key=payload.get("idempotency_key"))
    if not out.get("duplicate"):
        _note(user, "Pasted rows into the ledger", _cname(user, client_id), client_id)
    return out


@router.delete("/wealth/clients/{client_id}/events/{event_id}")
def wealth_delete_event(client_id: int, event_id: int, authorization: Optional[str] = Header(None)):
    user = _manager(authorization)
    out = _do(W.delete_event, user["id"], client_id, event_id)
    _note(user, "Removed a ledger entry", _cname(user, client_id), client_id)
    return out


@router.put("/wealth/clients/{client_id}/events/{event_id}")
def wealth_edit_event(client_id: int, event_id: int, payload: dict = Body(...),
                      authorization: Optional[str] = Header(None)):
    user = _manager(authorization)
    out = _do(W.update_events, user["id"], client_id, [dict(payload or {}, id=event_id)])
    _note(user, "Corrected a ledger entry", _cname(user, client_id), client_id)
    return out


@router.put("/wealth/clients/{client_id}/events")
def wealth_edit_events(client_id: int, payload: dict = Body(...), authorization: Optional[str] = Header(None)):
    user = _manager(authorization)
    out = _do(W.update_events, user["id"], client_id, (payload or {}).get("edits"))
    _note(user, "Corrected ledger entries", _cname(user, client_id), client_id)
    return out


@router.put("/wealth/clients/{client_id}/holdings/{symbol}")
def wealth_edit_holding(client_id: int, symbol: str, payload: dict = Body(...),
                        authorization: Optional[str] = Header(None)):
    """Correct a holding's average buying price (every purchase it draws on
    is scaled by one factor) and/or the recommended price on them."""
    user = _manager(authorization)
    payload = payload or {}
    out = _do(W.set_holding, user["id"], client_id, symbol, payload.get("avg"),
              payload.get("rec_price") if "rec_price" in payload else None)
    _note(user, "Corrected a holding's price", f"{_cname(user, client_id)}: {str(symbol).upper()}", client_id)
    return out


@router.post("/wealth/isin")
def wealth_isin(payload: dict = Body(...), authorization: Optional[str] = Header(None)):
    """ISINs to NSE symbols. Only the codes are sent: the statement they came
    from, with the client's name and code on it, stays in the browser."""
    _manager(authorization)
    return _do(W.isin_symbols, (payload or {}).get("isins"))


def _held_quotes(user_id: int, client_id: int):
    data = _do(W.load, user_id)
    syms = sorted({e["symbol"] for e in data["events"].get(client_id, []) if e.get("symbol")}
                  - set(data["prices"]))
    quotes, _, _ = _quotes(syms)
    for s, p in (data["prices"] or {}).items():
        quotes[s] = {"symbol": s, "ltp": p["price"]}
    return quotes


@router.post("/wealth/clients/{client_id}/statement/plan")
def wealth_statement_plan(client_id: int, payload: dict = Body(...), authorization: Optional[str] = Header(None)):
    user = _manager(authorization)
    _do(W._client_row, W._conn(), user["id"], client_id)
    return _do(W.statement_plan, user["id"], client_id, payload, _held_quotes(user["id"], client_id))


@router.post("/wealth/clients/{client_id}/statement/apply")
def wealth_statement_apply(client_id: int, payload: dict = Body(...), authorization: Optional[str] = Header(None)):
    user = _manager(authorization)
    _do(W._client_row, W._conn(), user["id"], client_id)
    out = _do(W.statement_apply, user["id"], client_id, payload, _held_quotes(user["id"], client_id))
    _note(user, "Took in a holdings statement", _cname(user, client_id), client_id)
    return out


@router.post("/wealth/clients/{client_id}/settle")
def wealth_settle(client_id: int, payload: dict = Body(default={}), authorization: Optional[str] = Header(None)):
    user = _manager(authorization)
    data = _do(W.load, user["id"])
    syms = sorted({e["symbol"] for e in data["events"].get(client_id, []) if e.get("symbol")}
                  - set(data["prices"]))
    quotes, pending, _ = _quotes(syms)
    payload = payload or {}
    s = _do(W.settle, user["id"], client_id, quotes, payload.get("as_of"),
            payload.get("amount"), payload.get("note") or "")
    _note(user, "Settled a period", f"{_cname(user, client_id)}: {W._inr(s['amount'])} to {s['period_end']}", client_id)
    return {"settlement": s}


@router.post("/wealth/clients/{client_id}/past")
def wealth_record_past(client_id: int, payload: dict = Body(...), authorization: Optional[str] = Header(None)):
    user = _manager(authorization)
    s = _do(W.record_past, user["id"], client_id, payload)
    _note(user, "Recorded an earlier settlement", f"{_cname(user, client_id)}: to {s['period_end']}", client_id)
    return {"settlement": s}


@router.post("/wealth/settlements/{settlement_id}")
def wealth_mark(settlement_id: int, payload: dict = Body(...), authorization: Optional[str] = Header(None)):
    user = _manager(authorization)
    s = _do(W.mark_settlement, user["id"], settlement_id, payload.get("status"), payload.get("paid_on"))
    _note(user, f"Marked an invoice {s['status']}", f"{_cname(user, s['client_id'])}: {W._inr(s['amount'])}",
          s["client_id"])
    return {"settlement": s}


@router.delete("/wealth/settlements/{settlement_id}")
def wealth_undo(settlement_id: int, authorization: Optional[str] = Header(None)):
    user = _manager(authorization)
    out = _do(W.undo_settlement, user["id"], settlement_id)
    _note(user, "Undid a settlement")
    return out


# ── Recommendations ─────────────────────────────────────────────────────────

@router.post("/wealth/recs")
def wealth_add_rec(payload: dict = Body(...), authorization: Optional[str] = Header(None)):
    user = _manager(authorization)
    r = _do(W.create_rec, user["id"], payload)
    _note(user, "Made a call", f"{r['action'].title()} {r['symbol']} at {W._inr(r['price'])}")
    return {"rec": r}


@router.put("/wealth/recs/{rec_id}")
def wealth_edit_rec(rec_id: int, payload: dict = Body(...), authorization: Optional[str] = Header(None)):
    user = _manager(authorization)
    r = _do(W.update_rec, user["id"], rec_id, payload)
    _note(user, "Closed a call" if r["status"] == "closed" else "Edited a call", r["symbol"])
    return {"rec": r}


@router.delete("/wealth/recs/{rec_id}")
def wealth_delete_rec(rec_id: int, authorization: Optional[str] = Header(None)):
    user = _manager(authorization)
    out = _do(W.delete_rec, user["id"], rec_id)
    _note(user, "Deleted a call")
    return out


@router.post("/wealth/recs/{rec_id}/apply")
def wealth_apply_rec(rec_id: int, payload: dict = Body(...), authorization: Optional[str] = Header(None)):
    user = _manager(authorization)
    out = _do(W.apply_rec, user["id"], rec_id, payload.get("fills"))
    _note(user, "Booked a call for clients", f"{len(payload.get('fills') or [])} clients")
    return out


# ── Prices and corporate actions ────────────────────────────────────────────

@router.put("/wealth/prices")
def wealth_set_price(payload: dict = Body(...), authorization: Optional[str] = Header(None)):
    user = _manager(authorization)
    out = _do(W.set_price, user["id"], payload.get("symbol"), payload.get("price"))
    _note(user, "Set a price by hand" if out["price"] else "Cleared a hand-set price", out["symbol"])
    return out


@router.post("/wealth/corporate-action")
def wealth_corporate_action(payload: dict = Body(...), authorization: Optional[str] = Header(None)):
    """A bonus or split, written atomically into the ledger of every client who
    held the stock before the ex-date. Yahoo adjusts its prices for these, so
    without it a 1:1 bonus would show every holder a 50% loss."""
    user = _manager(authorization)
    out = _do(W.apply_corporate_action, user["id"], payload.get("symbol"),
              payload.get("factor"), payload.get("on_date"), payload.get("note") or "Bonus / split")
    _note(user, "Recorded a bonus or split", f"{out['symbol']} ×{out['factor']:g} for {len(out['clients'])} clients")
    return out


# ── A client's own view ─────────────────────────────────────────────────────

@router.get("/wealth/shared")
def wealth_shared(authorization: Optional[str] = Header(None)):
    """What managers have chosen to show the signed-in person: their own
    portfolio with each, read-only, and nothing about anybody else."""
    user = _user(authorization)
    entries = _do(W.shared_with, user["email"])
    if not entries:
        return {"portfolios": []}
    approved = [e for e in entries if e["client"].get("portal_accepted")]
    quotes, pending, mo = _quotes(_do(W.shared_symbols, approved)) if approved else ({}, [], False)
    return {"portfolios": [_do(W.client_view, e, quotes) for e in entries], "pending": pending,
            "market_open": mo, "disclaimer": W.DISCLAIMER}


# ── Export ──────────────────────────────────────────────────────────────────

def _cell(v):
    """Text a manager typed, made safe for a spreadsheet. A name or note that
    begins with = + - or @ is read by Excel as a formula — the old CSV
    injection — so it is quoted as text. Numbers pass through untouched."""
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + v
    return v


@router.get("/wealth/export.csv")
def wealth_export(what: str = "holdings", authorization: Optional[str] = Header(None)):
    user = _manager(authorization)
    book = _book(user["id"])
    buf = io.StringIO()
    raw = csv.writer(buf)

    class _Safe:
        def writerow(self, row):
            raw.writerow([_cell(v) for v in row])

    w = _Safe()
    what = (what or "holdings").lower()
    if what == "ledger":
        w.writerow(["client_code", "client", "date", "kind", "symbol", "qty", "price", "amount", "charges",
                    "recommended_price", "note"])
        for c in book["clients"]:
            for e in reversed(c["events"]):
                w.writerow([c["code"], c["name"], e["on_date"], e["kind"], e.get("symbol") or "",
                            e.get("qty") or "", e.get("price") or "", e.get("amount") or "",
                            e.get("charges") or "", e.get("rec_price") or "", e.get("note") or ""])
    elif what == "fees":
        w.writerow(["client_code", "client", "period_start", "period_end", "profit_level", "computed",
                    "billed", "gst", "status", "paid_on"])
        for c in book["clients"]:
            for s in reversed(c["settlements"]):
                lvl = s["level_realised"] if c["terms"]["basis"] == "realised" else s["level_total"]
                w.writerow([c["code"], c["name"], s["period_start"], s["period_end"], lvl, s["computed"],
                            s["amount"], s["gst"], s["status"], s["paid_on"] or ""])
            f = c["fee"]
            w.writerow([c["code"], c["name"], f["period_start"], f["period_end"], f["level"], f["total"],
                        "", f["gst"], "accrued", ""])
    elif what == "gains":
        # Every sale, lot by lot, for the client's tax return: what the
        # accountant asks for each July.
        w.writerow(["client_code", "client", "symbol", "bought_on", "sold_on", "days_held", "term", "qty",
                    "cost", "proceeds", "gain", "financial_year"])
        data = _do(W.load, user["id"])
        for c in data["clients"]:
            st = W.replay(data["events"].get(c["id"], []))
            for g in WI.gains_rows(st):
                w.writerow([c["code"], c["name"], g["symbol"], g["buy_date"], g["sell_date"], g["days"],
                            g["term"] + "-term", g["qty"], g["cost"], g["proceeds"], g["gain"],
                            W.fy_label(W._d(g["sell_date"]))])
    else:
        what = "holdings"
        w.writerow(["client_code", "client", "symbol", "qty", "avg_buy", "recommended", "ltp", "value",
                    "pnl", "pnl_pct", "weight_pct"])
        for c in book["clients"]:
            for h in c["holdings"]:
                w.writerow([c["code"], c["name"], h["symbol"], h["qty"], h["avg"], h["rec_price"] or "",
                            h["ltp"] or "", h["value"], h["pnl"] if h["pnl"] is not None else "",
                            h["pnl_pct"] if h["pnl_pct"] is not None else "", h["weight"] or ""])
    return Response(buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="wealth-{what}-{book["as_of"]}.csv"'})


# ── Sharing, moving and backing up a desk ───────────────────────────────────

@router.get("/wealth/share")
def wealth_sharing(authorization: Optional[str] = Header(None)):
    """Who has access, and any move on offer. The owner's view only."""
    user = _manager(authorization, owner_only=True)
    return _do(WS.sharing, user["id"])


@router.post("/wealth/share/members")
def wealth_add_member(payload: dict = Body(...), authorization: Optional[str] = Header(None)):
    user = _manager(authorization, owner_only=True)
    m = _do(WS.add_member, user["id"], payload, user["email"])
    _note(user, "Shared the desk", f"{m['email']} as {m['role']}")
    return {"member": m}


@router.put("/wealth/share/members/{member_id}")
def wealth_edit_member(member_id: int, payload: dict = Body(...), authorization: Optional[str] = Header(None)):
    user = _manager(authorization, owner_only=True)
    m = _do(WS.update_member, user["id"], member_id, payload)
    _note(user, "Changed somebody's access", f"{m['email']} is now a {m['role']}")
    return {"member": m}


@router.delete("/wealth/share/members/{member_id}")
def wealth_remove_member(member_id: int, authorization: Optional[str] = Header(None)):
    user = _manager(authorization, owner_only=True)
    out = _do(WS.remove_member, user["id"], member_id)
    _note(user, "Took away access", out["removed"])
    return out


@router.post("/wealth/share/leave")
def wealth_leave(payload: dict = Body(...), authorization: Optional[str] = Header(None)):
    """A member walks away from a desk somebody shared with them."""
    user = _user(authorization)
    owner = (payload or {}).get("owner_id")
    try:
        owner = int(owner)
    except (TypeError, ValueError):
        raise HTTPException(404, "That desk is not shared with you.")
    out = _do(WS.leave, owner, user["email"])
    WS.log(owner, user["email"], "Left the desk", "")
    return out


@router.post("/wealth/share/transfer")
def wealth_start_transfer(payload: dict = Body(...), authorization: Optional[str] = Header(None)):
    """Offer the whole desk to another email. It stays put until they accept."""
    user = _manager(authorization, owner_only=True)
    t = _do(WS.start_transfer, user["id"], payload)
    _note(user, "Offered to move the desk", f"to {t['to_email']}")
    return {"transfer": t}


@router.delete("/wealth/share/transfer")
def wealth_cancel_transfer(authorization: Optional[str] = Header(None)):
    user = _manager(authorization, owner_only=True)
    out = _do(WS.cancel_transfer, user["id"])
    _note(user, "Withdrew the offer to move the desk")
    return out


@router.post("/wealth/share/transfer/{transfer_id}/accept")
def wealth_accept_transfer(transfer_id: int, payload: dict = Body(default={}),
                           authorization: Optional[str] = Header(None)):
    user = _user(authorization)
    payload = payload or {}
    keep = payload.get("keep")
    # Merging brings the offered desk's clients onto this one: the plan's
    # client limit counts them (only when billing is enforced).
    if WB.billing_enforced() and payload.get("merge") and _do(W.has_desk, user["id"]):
        _do(WB.check_client_quota, user["id"], _do(WS.incoming_active_clients, transfer_id, user["email"]))
    return _do(WS.accept_transfer, transfer_id, user, bool(payload.get("merge")),
               bool(keep) if keep is not None else None)


@router.post("/wealth/share/transfer/{transfer_id}/decline")
def wealth_decline_transfer(transfer_id: int, authorization: Optional[str] = Header(None)):
    user = _user(authorization)
    return _do(WS.decline_transfer, transfer_id, user["email"])


@router.get("/wealth/backup.json")
def wealth_backup(authorization: Optional[str] = Header(None)):
    """The whole desk as one file. It carries clients' names and trades, so
    only the owner can take it."""
    user = _manager(authorization, owner_only=True)
    doc = _do(WS.export_desk, user["id"])
    _note(user, "Downloaded a backup", f"{doc['counts']['clients']} clients")
    return doc


@router.post("/wealth/restore")
def wealth_restore(payload: dict = Body(...), authorization: Optional[str] = Header(None)):
    """Add a backup's clients, ledgers, calls and settlements to the caller's
    own desk. On an account with no desk, the file sets the desk up too."""
    user = _user(authorization)
    if _other_desk(user)[0] is not None:
        raise HTTPException(403, "A backup is restored into your own desk. Switch to it first.")
    if WB.billing_enforced():
        # Every client in the file that is not closed arrives as an active
        # client, so a restore meets the plan limit like any other way in.
        doc = (payload or {}).get("backup")
        rows = doc.get("clients") if isinstance(doc, dict) else None
        _do(WB.check_client_quota, user["id"], sum(
            1 for c in (rows if isinstance(rows, list) else [])
            if isinstance(c, dict) and str(c.get("status") or "active").strip().lower() != "closed"))
    out = _do(WS.import_desk, user["id"], (payload or {}).get("backup"))
    WS.log(user["id"], user["email"], "Restored a backup",
           f"{out['clients']} clients, {out['entries']} ledger entries")
    return out


@router.get("/wealth/activity")
def wealth_activity(limit: int = 60, authorization: Optional[str] = Header(None)):
    user = _manager(authorization)
    return {"activity": _do(WS.activity, user["id"], limit)}


# ── White-Label Branding & Client Portal Dismissal ──────────────────────────

@router.put("/wealth/branding")
def wealth_save_branding(payload: dict = Body(...), authorization: Optional[str] = Header(None)):
    """Save firm white-label branding, GSTIN, address, SAC code and UPI VPA (owner only)."""
    user = _manager(authorization, owner_only=True)
    # White-label is a Firm and Enterprise feature. Held to that only when
    # billing is enforced; otherwise every desk may switch it on, as before.
    if WB.billing_enforced() and isinstance(payload, dict) and payload.get("white_label") \
            and not _do(WB.plan_status, user["id"])["white_label"]:
        raise HTTPException(400, "White-label branding is part of the Firm and Enterprise plans. "
                                 "Untick it to save the rest, or upgrade your plan in Settings.")
    desk = _do(W.save_branding, user["id"], payload)
    _note(user, "Updated firm branding & GST profile")
    return {"desk": desk, "branding": desk["branding"]}


@router.post("/wealth/shared/{client_id}/accept")
def wealth_accept_shared(client_id: int, authorization: Optional[str] = Header(None)):
    """Explicit client approval to view a manager's shared read-only portfolio."""
    user = _user(authorization)
    return _do(W.accept_shared, user["email"], client_id)


@router.post("/wealth/shared/{client_id}/dismiss")
def wealth_dismiss_shared(client_id: int, authorization: Optional[str] = Header(None)):
    """Let a signed-in client hide an unsolicited shared portfolio from their portal
    without touching any of the manager's data."""
    user = _user(authorization)
    return _do(W.dismiss_shared, user["email"], client_id)


# ── AMFI Live Mutual Funds & 1-Click CAS PDF Importer ───────────────────────

@router.get("/wealth/mf/search")
def wealth_mf_search(q: str = "", limit: int = 20, direct: bool = False):
    """Search 14,000+ Indian AMFI mutual fund schemes by name, AMC, scheme code or ISIN."""
    return {"rows": _do(WMF.search, q, limit, direct), "status": _do(WMF.status)}


@router.get("/wealth/mf/status")
def wealth_mf_status():
    return _do(WMF.status)


@router.post("/wealth/cas/parse")
def wealth_cas_parse(payload: dict = Body(...), authorization: Optional[str] = Header(None)):
    """Decrypt & parse a CDSL / NSDL / MFCentral CAS PDF strictly in memory.
    Neither the file nor the password is ever stored or logged."""
    _manager(authorization)
    p = payload if isinstance(payload, dict) else {}
    return _do(WC.parse_cas_base64, p.get("pdf_base64") or "", p.get("password") or "")


# ── B2B SaaS Billing (Plans, Razorpay Checkout & Webhooks) ──────────────────

@router.get("/wealth/billing/plans")
def wealth_billing_plans():
    """Public SaaS plans, pricing (INR), state codes and live payment status."""
    return WB.list_plans()


@router.get("/wealth/billing/status")
def wealth_billing_status(authorization: Optional[str] = Header(None)):
    user = _manager(authorization)
    return {"billing": _do(WB.plan_status, user["id"]), "plans": WB.list_plans()["plans"]}


@router.post("/wealth/billing/checkout")
def wealth_billing_checkout(payload: dict = Body(...), authorization: Optional[str] = Header(None)):
    user = _manager(authorization, owner_only=True)
    p = payload if isinstance(payload, dict) else {}
    return _do(WB.create_checkout, user["id"], p.get("plan"), p.get("cycle") or "monthly")


@router.post("/wealth/billing/verify")
def wealth_billing_verify(payload: dict = Body(...), authorization: Optional[str] = Header(None)):
    user = _manager(authorization, owner_only=True)
    p = payload if isinstance(payload, dict) else {}
    st = _do(WB.verify_payment, user["id"], p.get("order_id"), p.get("payment_id"),
             p.get("signature"), p.get("plan"), p.get("cycle") or "monthly")
    if not st.get("already_processed"):
        _note(user, "Upgraded Wealth Desk plan", f"{st['plan_name']} ({st['billing_cycle']})")
    return {"billing": st}


@router.post("/wealth/billing/webhook")
async def wealth_billing_webhook(request: Request, x_razorpay_signature: Optional[str] = Header(None)):
    """Razorpay server-to-server webhook verified with HMAC-SHA256."""
    raw = await request.body()
    return _do(WB.handle_webhook, raw, x_razorpay_signature or "")


# ── GST Tax Invoice Studio & Payment Links ──────────────────────────────────

@router.get("/wealth/invoices/{settlement_id}")
def wealth_invoice(settlement_id: int, authorization: Optional[str] = Header(None)):
    """Fetch or mint the sequential GST Tax Invoice for a settlement.
    Accessible to the desk's manager/team AND to the client via their portal."""
    user = _user(authorization)
    target, _ = _other_desk(user)
    if target is not None:
        mgr = _manager(authorization)
        return {"invoice": _do(WB.get_or_create_invoice, mgr["id"], settlement_id)}
    if _do(W.has_desk, user["id"]):
        try:
            return {"invoice": _do(WB.get_or_create_invoice, user["id"], settlement_id)}
        except HTTPException as e:
            if e.status_code != 404:
                raise
    return {"invoice": _do(WB.get_client_invoice, user["email"], settlement_id)}


@router.post("/wealth/invoices/{settlement_id}/paylink")
def wealth_invoice_paylink(settlement_id: int, authorization: Optional[str] = Header(None)):
    user = _manager(authorization)
    out = _do(WB.create_paylink, user["id"], settlement_id)
    if out.get("url"):
        _note(user, "Created Razorpay payment link", out.get("invoice_no") or "")
    return out


@router.get("/wealth/demo/invoice/{settlement_id}")
def wealth_demo_invoice(settlement_id: int):
    """Public GST Tax Invoice + UPI QR preview for any settlement on the sample desk."""
    quotes, pending, mo = _quotes(W.sample_symbols())
    book = W.compute_book(W.sample_data(quotes), quotes, pending=pending, market_open=mo, demo=True)
    return {"invoice": _do(WB.sample_invoice, settlement_id, book)}


# ── Model Portfolios & 1-Click Multi-Client Rebalancer ──────────────────────

@router.get("/wealth/models")
def wealth_models(authorization: Optional[str] = Header(None)):
    user = _manager(authorization)
    return {"models": _do(WB.list_models, user["id"])}


@router.post("/wealth/models")
def wealth_create_model(payload: dict = Body(...), authorization: Optional[str] = Header(None)):
    user = _manager(authorization)
    m = _do(WB.save_model, user["id"], payload)
    _note(user, "Created a model portfolio", m["name"])
    return {"model": m}


@router.put("/wealth/models/{model_id}")
def wealth_update_model(model_id: int, payload: dict = Body(...), authorization: Optional[str] = Header(None)):
    user = _manager(authorization)
    m = _do(WB.save_model, user["id"], payload, model_id=model_id)
    _note(user, "Updated a model portfolio", m["name"])
    return {"model": m}


@router.delete("/wealth/models/{model_id}")
def wealth_delete_model(model_id: int, authorization: Optional[str] = Header(None)):
    user = _manager(authorization)
    out = _do(WB.delete_model, user["id"], model_id)
    _note(user, "Deleted a model portfolio")
    return out


@router.post("/wealth/models/{model_id}/rebalance")
def wealth_rebalance(model_id: int, payload: dict = Body(default={}), authorization: Optional[str] = Header(None)):
    user = _manager(authorization)
    models = _do(WB.list_models, user["id"])
    model = next((m for m in models if m["id"] == model_id), None)
    if not model:
        raise HTTPException(404, "No such model portfolio.")
    book = _book(user["id"])
    need_syms = sorted({t["symbol"] for t in model["targets"]})
    quotes, _, _ = _quotes(need_syms)
    p = payload if isinstance(payload, dict) else {}
    return _do(WB.rebalance_book, book, model, quotes, _client_ids(p.get("client_ids")),
               _min_trade(p.get("min_trade_inr")))


@router.get("/wealth/demo/models")
def wealth_demo_models():
    return {"models": WB.sample_models()}


@router.post("/wealth/demo/rebalance")
def wealth_demo_rebalance(payload: dict = Body(default={})):
    p = payload if isinstance(payload, dict) else {}
    models = WB.sample_models()
    mid = _whole(p.get("model_id") or 1, "model_id")
    ids, min_trade = _client_ids(p.get("client_ids")), _min_trade(p.get("min_trade_inr"))
    model = next((m for m in models if m["id"] == mid), models[0])
    all_syms = sorted(set(W.sample_symbols()) | {t["symbol"] for t in model["targets"]})
    quotes, pending, mo = _quotes(all_syms)
    book = W.compute_book(W.sample_data(quotes), quotes, pending=pending, market_open=mo, demo=True)
    return _do(WB.rebalance_book, book, model, quotes, ids, min_trade)


# ── Advisor Decision Engine, Stress Test Lab & Portfolio MRI ────────────────

def _radar(book: dict) -> dict:
    scan, filings, press, momentum = _market()
    out = WA.build_radar(book, scan_rows=scan, filings=filings, press=press, momentum=momentum)
    out["demo"] = bool(book.get("demo"))
    return out


def _demo_book() -> dict:
    quotes, pending, mo = _quotes(W.sample_symbols())
    return W.compute_book(W.sample_data(quotes), quotes, pending=pending, market_open=mo, demo=True)


@router.get("/wealth/advisor/radar")
def wealth_advisor_radar(authorization: Optional[str] = Header(None)):
    """Actionable Stock & MF Decision Radar, India 365-Day LTCG Tax Clocks & Regular MF Leaks."""
    user = _manager(authorization)
    return _radar(_book(user["id"]))


@router.post("/wealth/advisor/stress")
def wealth_advisor_stress(payload: dict = Body(default={}), authorization: Optional[str] = Header(None)):
    """Run Crash / Rally / Custom Sector Stress Test across the manager's book."""
    user = _manager(authorization)
    p = payload if isinstance(payload, dict) else {}
    cid = _whole(p["client_id"], "client_id") if p.get("client_id") else None
    return _do(WA.stress_test, _book(user["id"]), str(p.get("preset") or "crash_20"),
               p.get("custom_shocks"), cid)


@router.get("/wealth/advisor/mri/{client_id}")
def wealth_advisor_mri(client_id: int, authorization: Optional[str] = Header(None)):
    """Client-Winning Portfolio MRI Audit Report (A+ to D grade & exact ₹ value unlocked)."""
    user = _manager(authorization)
    book = _book(user["id"])
    c = next((x for x in book["clients"] if int(x["id"]) == int(client_id)), None)
    if not c:
        raise HTTPException(404, "No such client.")
    radar = _radar(book)
    return WA.client_mri(c, radar, desk=book.get("desk"))


@router.post("/wealth/advisor/memo")
def wealth_advisor_memo(payload: dict = Body(...), authorization: Optional[str] = Header(None)):
    """Draft a SEBI-safe 4-bullet Client Research Memo for any held stock or mutual fund."""
    user = _manager(authorization)
    p = payload if isinstance(payload, dict) else {}
    if not p.get("symbol") or not isinstance(p.get("symbol"), str):
        raise HTTPException(400, "Choose a stock or fund to write the memo for.")
    sym = _do(W.clean_symbol, p["symbol"][:40])
    book = _book(user["id"])
    radar = _radar(book)
    dossier = next((d for d in radar["dossiers"] if d["symbol"] == sym), None)
    if not dossier:
        raise HTTPException(404, f"No active client holds {sym}.")
    return WA.ai_research_memo(dossier, desk=book.get("desk"), desk_id=user["id"])


def _run_teardown(payload: dict, desk: dict, models: list, *, is_demo: bool = False) -> dict:
    p = payload if isinstance(payload, dict) else {}
    prospect_name = str(p.get("prospect_name") or "").strip() or "Prospective HNI Client"
    risk = str(p.get("risk") or "moderate").strip().lower()
    holdings = p.get("holdings")

    # Optional in-memory CDSL/NSDL/MFCentral CAS PDF upload (never saved to disk!)
    if p.get("pdf_base64"):
        parsed = _do(WC.parse_cas_pdf, p.get("pdf_base64"), p.get("password") or "")
        holdings = parsed.get("holdings") or []
        if parsed.get("holder_name") and prospect_name == "Prospective HNI Client":
            prospect_name = parsed["holder_name"]

    if not holdings and p.get("sample"):
        holdings = WA.sample_prospect_holdings()
        if prospect_name == "Prospective HNI Client":
            prospect_name = "Rajesh & Meera Mehta (Sample HNI Prospect)"

    if not isinstance(holdings, list) or not holdings:
        raise HTTPException(400, "Upload a prospect CAS PDF, paste holdings, or load the sample prospect.")

    # Resolve latest live quotes for equity holdings missing LTP
    need_syms = sorted({str(h.get("symbol") or "").strip().upper()
                        for h in holdings if h.get("symbol") and not W.is_mf_symbol(str(h.get("symbol"))) and not h.get("ltp") and not h.get("value")})
    if need_syms:
        qmap, _, _ = _quotes(need_syms)
        for h in holdings:
            sym = str(h.get("symbol") or "").strip().upper()
            q = qmap.get(sym)
            if q and q.get("ltp") and not h.get("ltp"):
                h["ltp"] = q["ltp"]

    mid = p.get("model_id")
    model = None
    if models:
        if mid is not None:
            model = next((m for m in models if str(m.get("id")) == str(mid)), models[0])
        else:
            model = models[0]

    scan, _, _, _ = _market()
    out = _do(WA.prospect_teardown, prospect_name, holdings, risk=risk, desk=desk, model_portfolio=model, scan_rows=scan)
    out["demo"] = is_demo
    return out


@router.post("/wealth/advisor/teardown")
def wealth_advisor_teardown(payload: dict = Body(default={}), authorization: Optional[str] = Header(None)):
    """60-Second White-Label Prospect Portfolio Teardown & Side-by-Side Model Proposal."""
    user = _manager(authorization)
    book = _book(user["id"])
    models = _do(WB.list_models, user["id"]) or WB.sample_models()
    return _run_teardown(payload, book.get("desk") or {}, models, is_demo=False)


@router.post("/wealth/advisor/rationale")
def wealth_advisor_rationale(payload: dict = Body(...), authorization: Optional[str] = Header(None)):
    """1-Click SEBI-Compliant Research Call Rationale Sheet with SHA-256 audit fingerprint."""
    user = _manager(authorization)
    p = payload if isinstance(payload, dict) else {}
    sym = _do(W.clean_symbol, str(p.get("symbol") or "")[:40])
    book = _book(user["id"])
    radar = _radar(book)
    dossier = next((d for d in radar["dossiers"] if d["symbol"] == sym), None)
    return _do(
        WA.build_sebi_rationale, sym,
        side=p.get("side") or "buy",
        entry=p.get("entry"), stop=p.get("stop"), target=p.get("target"),
        horizon=str(p.get("horizon") or "Swing / 2–6 Weeks")[:60],
        thesis=str(p.get("thesis") or "")[:600],
        dossier=dossier, desk=book.get("desk"),
    )


@router.get("/wealth/demo/radar")
def wealth_demo_radar():
    return _radar(_demo_book())


@router.post("/wealth/demo/teardown")
def wealth_demo_teardown(payload: dict = Body(default={})):
    """Sample White-Label Prospect Teardown (supports sample ₹84.5L HNI prospect or live CAS PDF)."""
    book = _demo_book()
    return _run_teardown(payload, book.get("desk") or {}, WB.sample_models(), is_demo=True)


@router.post("/wealth/demo/rationale")
def wealth_demo_rationale(payload: dict = Body(...)):
    """Sample 1-Click SEBI-Compliant Call Rationale Sheet."""
    p = payload if isinstance(payload, dict) else {}
    sym = _do(W.clean_symbol, str(p.get("symbol") or "HAL")[:40])
    book = _demo_book()
    radar = _radar(book)
    dossier = next((d for d in radar["dossiers"] if d["symbol"] == sym), None)
    out = _do(
        WA.build_sebi_rationale, sym,
        side=p.get("side") or "buy",
        entry=p.get("entry"), stop=p.get("stop"), target=p.get("target"),
        horizon=str(p.get("horizon") or "Swing / 2–6 Weeks")[:60],
        thesis=str(p.get("thesis") or "")[:600],
        dossier=dossier, desk=book.get("desk"),
    )
    out["demo"] = True
    return out


@router.post("/wealth/demo/stress")
def wealth_demo_stress(payload: dict = Body(default={})):
    p = payload if isinstance(payload, dict) else {}
    cid = _whole(p["client_id"], "client_id") if p.get("client_id") else None
    return _do(WA.stress_test, _demo_book(), str(p.get("preset") or "crash_20"),
               p.get("custom_shocks"), cid)


@router.get("/wealth/demo/mri/{client_id}")
def wealth_demo_mri(client_id: int):
    book = _demo_book()
    c = next((x for x in book["clients"] if int(x["id"]) == int(client_id)), None)
    if not c:
        raise HTTPException(404, "No such sample client.")
    radar = _radar(book)
    out = WA.client_mri(c, radar, desk=book.get("desk"))
    out["demo"] = True
    return out
