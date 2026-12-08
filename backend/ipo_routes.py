"""
ipo_routes.py — routes for the IPO desk (ipo.py)

  GET  /ipo                 every issue: open, upcoming, closed and recently
                            listed, with what a card needs
  GET  /ipo/{symbol}        one issue in full: the offer, subscription by
                            category, the grey-market premium, the reading of
                            its prospectus and the evidence score
  POST /ipo/gmp             record a grey-market quote (ADMIN_KEY)
  POST /ipo/gmp/delete      remove one recorded quote (ADMIN_KEY)
  POST /ipo/refresh         read the lists, the feed or a prospectus again
                            (ADMIN_KEY)

The two GETs are public and cheap: they answer from memory and never wait on
a prospectus, which is read in the background and appears when it is done.
"""

from __future__ import annotations

import hmac
import os
from typing import Optional

from fastapi import APIRouter, Body, Header, HTTPException

import ipo

router = APIRouter(prefix="/ipo", tags=["ipo"])


def _check_admin(key: Optional[str]) -> None:
    # Closed when ADMIN_KEY is unset, and compared in constant time. The same
    # guard as news_routes.py.
    expected = (os.getenv("ADMIN_KEY") or "").strip()
    if not expected:
        raise HTTPException(status_code=401, detail="ADMIN_KEY is not set on the server")
    given = key if isinstance(key, str) else ""
    if not hmac.compare_digest(given.encode("utf-8"), expected.encode("utf-8")):
        raise HTTPException(status_code=401, detail="admin key required")


def _native(obj):
    """Plain JSON types only: no NaN, no infinity."""
    if isinstance(obj, float):
        return obj if obj == obj and obj not in (float("inf"), float("-inf")) else None
    if isinstance(obj, dict):
        return {str(k): _native(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_native(v) for v in obj]
    return obj


@router.get("")
def ipo_board():
    """The IPO desk."""
    try:
        return _native(ipo.board())
    except Exception:
        # The page shows this as "could not be read", never as an empty desk.
        return {"available": False, "issues": [], "counts": {},
                "message": "The IPO desk could not be put together just now.",
                "disclaimer": ipo.DISCLAIMER}


@router.get("/{symbol}")
def ipo_detail(symbol: str):
    """One issue in full."""
    if ipo.clean_symbol(symbol) is None:
        raise HTTPException(404, "No such issue.")
    try:
        out = ipo.detail(symbol)
    except Exception:
        raise HTTPException(503, "This issue could not be read just now.")
    if out is None:
        raise HTTPException(404, "This issue is not on the desk. It may have listed more than %d days ago."
                            % ipo.PAST_DAYS)
    return _native(out)


@router.post("/gmp")
def ipo_gmp_add(payload: dict = Body(...),
                x_admin_key: Optional[str] = Header(None, alias="X-Admin-Key")):
    """Record a grey-market quote: {symbol, gmp, source?, note?}. The figure
    is rupees a share over the top of the band; a discount is negative."""
    _check_admin(x_admin_key)
    payload = payload if isinstance(payload, dict) else {}
    symbol = ipo.clean_symbol(payload.get("symbol"))
    if symbol is None or ipo.num(payload.get("gmp")) is None:
        raise HTTPException(400, "Send a symbol and a number for gmp.")
    issue = ipo.find_issue(symbol)
    if issue is None:
        raise HTTPException(404, "That symbol is not an issue on the desk.")
    value = ipo.num(payload.get("gmp"))
    upper = issue.get("band_high") or 0
    if upper and not (-upper <= value <= 10 * upper):
        raise HTTPException(400, "That premium is outside anything plausible for a band topping at %s." % upper)
    row = ipo.gmp_add(symbol, value, payload.get("source") or "Desk", payload.get("note") or "")
    if row is None:
        raise HTTPException(500, "The quote could not be stored.")
    return {"ok": True, "quote": row}


@router.post("/gmp/delete")
def ipo_gmp_delete(payload: dict = Body(...),
                   x_admin_key: Optional[str] = Header(None, alias="X-Admin-Key")):
    """Remove one recorded quote: {id}."""
    _check_admin(x_admin_key)
    row_id = (payload or {}).get("id") if isinstance(payload, dict) else None
    if not isinstance(row_id, int) or isinstance(row_id, bool):
        raise HTTPException(400, "Send the quote's id.")
    return {"ok": ipo.gmp_delete(row_id)}


@router.post("/refresh")
def ipo_refresh(payload: dict = Body(default={}),
                x_admin_key: Optional[str] = Header(None, alias="X-Admin-Key")):
    """Read again: the lists, the grey-market feed, and with {symbol} that
    issue's prospectus."""
    _check_admin(x_admin_key)
    payload = payload if isinstance(payload, dict) else {}
    ipo._cache.clear()
    ipo._warm["at"] = 0.0
    started = ipo.feed_poll(force=True)
    out = {"ok": True, "feed_started": bool(started), "feed": ipo.feed_status()}
    symbol = ipo.clean_symbol(payload.get("symbol"))
    if symbol:
        ipo._rhp_mem.pop(symbol, None)
        try:
            os.unlink(ipo._rhp_path(symbol))
        except OSError:
            pass
        out["symbol"] = symbol
    return out
