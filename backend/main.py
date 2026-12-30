"""
Altaha Screener — API  (v2.1 — on-demand scanning)
Start command on Render:  uvicorn main:app --host 0.0.0.0 --port $PORT
"""

import datetime as _dt_mod
from statistics import median
import hmac
import json
import os
import threading
import time

from fastapi import FastAPI, HTTPException, Body, Response, Header, Request
from typing import Optional
from fastapi.responses import (JSONResponse, StreamingResponse,
                               HTMLResponse, PlainTextResponse)
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
import numpy as np
import pandas as pd

# Before any module that pulls prices is imported. yf.download(threads=True)
# starts one OS thread per ticker rather than using a pool, and multitasking
# never releases them; that is what was killing the universe scan on a 512 MB
# box. ythreads.py has the full reading of yfinance/multi.py.
import ythreads
ythreads.serial_downloads()

from engine import technical_score, fundamental_score, composite
from data_source import resolve, fundamentals, shareholding, NotFound, NewListing, MIN_SESSIONS, dividend_yield_pct
import market_calendar
# Start reading NSE's holiday list now, so the first reader after a deploy is
# not answered by the clock alone. It is read on its own thread; nothing waits.
market_calendar.holidays()
try:
    import dhan_source as dhan
except Exception:
    dhan = None
import io
import csv
import scan as scanner
import early_ideas
import listings
from scan_preview import ScanPreview
import announcements as ann
import ideas as ideas_engine
import og as og_cards
try:
    import pit_store
    pit_store.init_db()
except Exception:
    pit_store = None
# The measurement stack. Each is optional: the site works without any of them,
# it just stops being able to answer whether it works.
try:
    import forward_returns as fwd_labels
except Exception:
    fwd_labels = None
try:
    import factor_lab
except Exception:
    factor_lab = None
try:
    import factors as factor_lib
except Exception:
    factor_lib = None
try:
    import multifactor
except Exception:
    multifactor = None
try:
    import score_on_request
    _on_request = score_on_request.OnRequestScorer()
except Exception:
    score_on_request = _on_request = None
try:
    import attention as attention_mod
except Exception:
    attention_mod = None
try:
    import forensic_trap as forensic_mod
except Exception:
    forensic_mod = None
try:
    import deals as deals_source
except Exception:
    deals_source = None
try:
    import xbrl as xbrl_source
except Exception:
    xbrl_source = None
try:
    # Who reports when: board meetings to approve results, and the filings
    # as they reach NSE, for the Results page's Today / Tomorrow submenu.
    import results_calendar
except Exception:
    results_calendar = None
try:
    # Named for the filing, not for the concept: `shareholding` is already a
    # function on data_source (the provider's thin two-line version). This is
    # the company's own Reg 31 document, and the two must not be confused.
    import shareholding_filings
except Exception:
    shareholding_filings = None
try:
    import fundamentals as fundamentals_source
except Exception:
    fundamentals_source = None
try:
    # Every company's quarterly P&L as one table, and the crawler that fills
    # it. The store is stdlib-only, so it can serve what is held even where
    # the crawler cannot reach NSE.
    import fundamentals_store
except Exception:
    fundamentals_store = None
try:
    import fundamentals_crawl
except Exception:
    fundamentals_crawl = None
try:
    # Quarterly questions asked of every company at once, from the tables.
    import fundamentals_screens
except Exception:
    fundamentals_screens = None
try:
    import fundamentals_query
except Exception:
    fundamentals_query = None
try:
    # One address per company, with its figures in the HTML: what a search
    # engine reads. Stdlib only; the routes are near the share pages.
    import company_pages
except Exception:
    company_pages = None
try:
    # A daily copy of the data disk in Cloudflare R2. Stdlib plus requests;
    # inert until the R2_* variables are set.
    import backup as backup_job
except Exception:
    backup_job = None
try:
    # Five years of NSE's daily bhavcopy files, kept in the same R2 bucket.
    # Inert until the R2_* variables are set, like the backup.
    import bhav_archive
except Exception:
    bhav_archive = None
try:
    # Each session's 1-minute bars for the alert universe, kept in the same
    # R2 bucket for the alerts lab. Inert until the R2_* variables are set.
    import bar_archive
except Exception:
    bar_archive = None
try:
    # Lenses: named investing philosophies applied as rules to the
    # fundamentals tables. The engine and store are stdlib-only; the crawl
    # that fills industry and ownership needs NSE, like the others.
    import lens_engine
    import lens_store
    import lens_job
except Exception:
    lens_engine = lens_store = lens_job = None
try:
    import lens_data_crawl
except Exception:
    lens_data_crawl = None
try:
    import lens_runner
except Exception:
    lens_runner = None
try:
    # The holdings ledger and the curated investor table. Three modules, each
    # importable on its own: the store is stdlib-only, so a box without
    # curl_cffi can still SERVE what has already been collected even though it
    # cannot collect any more.
    import holdings_store
    import investors as investors_source
except Exception:
    holdings_store = None
    investors_source = None
try:
    import holdings_crawl
except Exception:
    holdings_crawl = None
try:
    # The background sweep, so filling the ledger is a button rather than a
    # request nobody can hold open for an hour.
    import holdings_job
except Exception:
    holdings_job = None
try:
    # Fund-house holdings, from the monthly portfolio disclosures. A separate
    # pipeline from the shareholding filings: monthly rather than quarterly,
    # complete rather than truncated at 1%, and joined to a company by ISIN
    # rather than by name.
    import fund_portfolios
except Exception:
    fund_portfolios = None
try:
    import wow_orders
except Exception:
    wow_orders = None
try:
    import concalls as concall_source
except Exception:
    concall_source = None
try:
    import score_explain
except Exception:
    score_explain = None
# Money Flow: institutional flows by sector. Optional like the rest: the site
# runs without it and the tab says it is off.
try:
    import money_flow
except Exception:
    money_flow = None
try:
    import special as special_engine
except Exception:
    special_engine = None
# The stock page's own endpoints: named peers, and the press for one company.
# Optional for the reason everything else here is: a page section that cannot
# load must cost that section, never the page.
try:
    import stock_page
except Exception:
    stock_page = None
try:
    import stock_news
except Exception:
    stock_news = None
try:
    import score_bands
except Exception:
    score_bands = None
import patterns as pattern_engine
import forward as forward_engine
import tracker
# The dated record of every Ideas call. Optional: a log that cannot open its
# database must cost the Call log tab, never the Ideas tab it describes.
try:
    import call_log
    import idea_outcomes
except Exception:
    call_log = idea_outcomes = None
from results import quarterly_results, filed_results
from levels import compute_levels
from tradeplan import build_plan

# Live price relay. Optional: if livefeed.py is absent the chart falls back
# to its existing 3-second polling and nothing else changes.
try:
    import livefeed
except Exception:
    livefeed = None
from portfolio import (build_report, clean_policy, DEFAULT_POLICY,
                       MAX_HOLDINGS, WORKERS as PF_WORKERS)
import sectors
from concurrent.futures import ThreadPoolExecutor, as_completed
import uuid
import archetypes as A
import profiles as PR
import sector_story as SS
import news_feed as press
import intraday
import alerts as notify
import breakouts
# Guarded: a fault in the newest page must not take the alerts down with it.
try:
    import price_action
except Exception as _e:
    price_action = None
    print(f"price_action not loaded: {_e}")
from plain import highlights, plain_verdict

# MEMORY, PART ONE: THREADS.
#
# Every one of the 74 routes below is a plain `def`, which means Starlette runs
# each request in a worker thread. Its default pool is FORTY threads, and this
# process was sitting at nineteen with 285 MB resident on a 512 MB box.
#
# Each thread costs more than its stack. pit_store.py keeps ONE SQLITE
# CONNECTION PER THREAD in a threading.local(), and every SQLite connection
# carries its own page cache — so the thread count silently multiplies the
# database memory too.
#
# stack_size() has to be set BEFORE any thread is created, which is why it sits
# here at import rather than in a startup hook. 512 KB is ample: nothing in
# this app recurses deeply.
_THREADS = int(os.environ.get("ALTAHA_MAX_THREADS", "8") or 8)
try:
    threading.stack_size(512 * 1024)
except (ValueError, RuntimeError):
    pass

# ---------------------------------------------------------------------------
# Crash reporting
#
# Until now a 500 in here left a traceback in Render's log stream and nothing
# else. Nobody reads a log stream on a Tuesday; the way bugs in this project
# have actually been found is by somebody noticing a wrong number on a screen.
#
# Everything about this is optional and silent. With SENTRY_DSN unset — which
# is how it ships — nothing is imported, nothing is sent, and startup is
# byte-for-byte what it was. If the package is missing on the deployed image
# the failure is printed once and the app carries on, because a monitoring
# tool that can take the API down is worse than no monitoring tool.
#
# Tracing and profiling are explicitly off. They are sampled per request and
# this runs on a 512 MB box with one worker; error reporting is what was
# asked for and error reporting is all that is paid for.
# ---------------------------------------------------------------------------
SENTRY_DSN = os.environ.get("SENTRY_DSN", "").strip()


def _start_sentry() -> bool:
    if not SENTRY_DSN:
        return False
    try:
        import sentry_sdk
        sentry_sdk.init(
            dsn=SENTRY_DSN,
            traces_sample_rate=0.0,
            profiles_sample_rate=0.0,
            # No cookies, no headers, no request bodies. A ticker in a query
            # string is the most personal thing this API ever receives.
            send_default_pii=False,
            environment=os.environ.get("SENTRY_ENV", "production"),
            max_breadcrumbs=20,
        )
        return True
    except Exception as e:                                    # pragma: no cover
        print(f"[sentry] not started: {type(e).__name__}: {e}", flush=True)
        return False


SENTRY_ON = _start_sentry()

app = FastAPI(title="Altaha Screener API", version="2.1")


_threadcap = {"applied": None, "error": None}


def _apply_thread_cap():
    """Hold the request pool to `_THREADS` instead of Starlette's default 40.

    Every route here is a plain `def`, so Starlette hands each request to a
    worker thread and keeps those threads alive for reuse. The pool therefore
    RATCHETS UP and never comes back down: measured on the live instance,
    19 threads / 285 MB at 13:47 and 30 threads / 365 MB five minutes later.
    Each thread also brings its own pit_store SQLite connection with it. Left
    alone it reaches 40, crosses 512 MB and the instance is killed — which is
    exactly the shape of the memory emails.

    With WEB_CONCURRENCY=1 and this traffic eight concurrent slow requests is
    generous; past that they queue. Queuing is slower. Being killed is slower.
    """
    try:
        import anyio.to_thread
        lim = anyio.to_thread.current_default_thread_limiter()
        lim.total_tokens = _THREADS
        _threadcap["applied"] = lim.total_tokens
        _threadcap["error"] = None
    except Exception as e:
        _threadcap["error"] = f"{type(e).__name__}: {e}"
    return _threadcap


@app.on_event("startup")
async def _cap_request_threadpool():
    _apply_thread_cap()


@app.middleware("http")
async def _ensure_thread_cap(request, call_next):
    """Belt and braces.

    on_event("startup") is deprecated and can be skipped when a lifespan is
    installed by something else, and a cap that silently fails to apply is the
    same as no cap. This re-applies it on the first request and then costs one
    comparison per request afterwards. The person running this cannot debug a
    silent failure, so it must not be possible to have one."""
    if _threadcap["applied"] != _THREADS:
        _apply_thread_cap()
    return await call_next(request)

# Everything imported above is permanent. Moving it out of the generational
# collector's reach means every later gc pass walks only real working data,
# which on a 512 MB box is both faster and less fragmenting.
try:
    import gc as _gc
    _gc.collect()
    _gc.freeze()
except Exception:
    pass

# ---------------------------------------------------------------------------
# Social surface — Updates 5 and 6
#
# social_routes  -> /social/*        filing drafts + review queue + X posting
# news_routes    -> /social/news/*   market news, clustered across outlets
#
# social_posts.py reads from announcements.py rather than fetching anything
# itself, so there is still exactly one BSE session in this process.
# news_feed.py is untouched and still owns /news/press.
#
# The news poller is NOT started here. Starting a thread at import time means
# one poller per uvicorn worker, and on a 512 MB instance already running the
# intraday scanner, the alerts loop and the announcements poller, that extra
# memory is what pushes it over and gets the process restarted — which takes
# /announcements down with it. It now starts on the first request to the news
# feed instead, so a user who never opens the Social tab never pays for it.
# ---------------------------------------------------------------------------
import social_routes
import news_routes

app.include_router(social_routes.router)
app.include_router(news_routes.router)

# Advisors: registered advisers and educators, and chats with them. Stdlib
# plus the accounts database; guarded anyway, because a feature that fails to
# import must not take the screener down with it.
try:
    import advisor_routes
    app.include_router(advisor_routes.router)
except Exception as _e:                                      # pragma: no cover
    print(f"[advisors] not loaded: {type(_e).__name__}: {_e}", flush=True)

# Wealth desk: a portfolio manager's book of clients, their trades, the price
# each call was recommended at and the price each client got, and the fees a
# profit-sharing agreement earns. Same database, same guard as Advisors.
try:
    import wealth_routes
    wealth_routes.SCAN_ROWS = lambda: ((_state.get("payload") or {}).get("factor_universe")
                                       or (_state.get("payload") or {}).get("rankings") or [])
    app.include_router(wealth_routes.router)
except Exception as _e:                                      # pragma: no cover
    print(f"[wealth] not loaded: {type(_e).__name__}: {_e}", flush=True)

# The forum: members discussing the market and one stock at a time. Same
# database, same guard. A stock discussion can only be opened for a company
# the server knows; the lambda reads _known_company when it is called, since
# that is defined further down this file.
try:
    import forum_routes
    forum_routes.KNOWN_COMPANY = lambda sym: _known_company(sym)
    app.include_router(forum_routes.router)
except Exception as _e:                                      # pragma: no cover
    print(f"[forum] not loaded: {type(_e).__name__}: {_e}", flush=True)

# The Research Deck: articles and photos only the owner publishes, each with a
# share page and a card X unfurls (research_deck.py). Its own database file at
# the top of DATA_DIR, so the nightly backup carries the photos too.
try:
    import research_routes
    app.include_router(research_routes.router)
except Exception as _e:                                      # pragma: no cover
    print(f"[research] not loaded: {type(_e).__name__}: {_e}", flush=True)

# Ask AI on the query screener: Claude writes and checks queries in the
# screener's syntax. Admin key only, closed when ADMIN_KEY is unset, and off
# until ANTHROPIC_API_KEY is set. Same guard as the two above.
try:
    import query_ai_routes
    app.include_router(query_ai_routes.router)
except Exception as _e:                                      # pragma: no cover
    print(f"[query-ai] not loaded: {type(_e).__name__}: {_e}", flush=True)

# The IPO desk: upcoming, open and recently listed issues, subscription as
# the bids come in, the grey-market premium and a reading of each prospectus
# (ipo.py, ipo_rhp.py). Nothing starts at import: the exchange is asked on
# the first request and a prospectus is read in the background, one at a time.
try:
    import ipo_routes
    app.include_router(ipo_routes.router)
except Exception as _e:                                      # pragma: no cover
    print(f"[ipo] not loaded: {type(_e).__name__}: {_e}", flush=True)


# Connect your broker: members link their own Dhan account and, once
# BROKER_TRADING=on, place orders from the stock page (BROKER.md). A market
# order's value is judged by the live price here, not the one the page sent.
def _broker_price(sym):
    if dhan is None or not dhan.configured():
        return None
    return (dhan.bulk_quotes([sym], mode="ltp").get(sym) or {}).get("ltp")


try:
    import brokers
    import broker_routes
    brokers.PRICE = _broker_price
    app.include_router(broker_routes.router)
except Exception as _e:                                      # pragma: no cover
    print(f"[broker] not loaded: {type(_e).__name__}: {_e}", flush=True)

# Every method this API actually serves.
#
# This read ["GET", "POST"] while /me/portfolio and /me/watchlist were PUT. An
# Authorization header makes those requests non-simple, so the browser sends a
# preflight first, the preflight answered "GET, POST", and the browser refused
# to send the PUT at all. Nothing reached the server, nothing was logged, and
# the only sign was a save that quietly did not save — for the portfolio and
# for every watchlist edit alike.
#
# test_cors.py derives this from the app's own routing table, so adding a route
# with a new method fails there rather than in somebody's browser. (It did,
# for DELETE /me/screens/{id}, before a browser ever saw it.)
ALLOWED_METHODS = ["GET", "POST", "PUT", "DELETE", "OPTIONS"]

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=ALLOWED_METHODS,
    allow_headers=["*"],
)

# ---------------------------------------------------------------------------
# How large a request may be
#
# Nothing limited a request's body, and FastAPI reads the whole of it into
# memory before a route (or its login check) runs. One 300 MB POST to any
# public route was enough to take a 512 MB instance down.
#
# A request that declares more than its route's limit is refused with 413
# before a byte of it is read; one that does not declare a length is counted
# as it arrives. Plain ASGI on purpose: BaseHTTPMiddleware would have to hold
# the body to count it. Added after CORS, so it sits outside it, and the
# refusal therefore carries its own Access-Control-Allow-Origin.
# ---------------------------------------------------------------------------
def _mb_env(name: str, default: float) -> int:
    try:
        mb = float(os.environ.get(name, "") or default)
    except ValueError:
        mb = default
    return int((mb if mb > 0 else default) * 1024 * 1024)


MAX_BODY_BYTES = _mb_env("MAX_BODY_MB", 2)

# The routes that take a file, each set comfortably above its own cap:
# a research photo is 15 MB before base64 (research_deck.MAX_UPLOAD_BYTES),
# a CAS PDF 8 MB before base64 (wealth_cas.MAX_PDF_BYTES), and the wealth
# desk's page accepts a backup file of up to 25 MB.
BODY_LIMITS = (
    ("/admin/research/media", 24 * 1024 * 1024),
    ("/wealth/cas/parse", 16 * 1024 * 1024),
    ("/wealth/restore", 32 * 1024 * 1024),
)


def _body_limit(path: str) -> int:
    for prefix, limit in BODY_LIMITS:
        if path.startswith(prefix):
            return max(limit, MAX_BODY_BYTES)
    return MAX_BODY_BYTES


def _too_large(limit: int) -> str:
    return ("That request is too large: this endpoint takes at most "
            f"{limit / (1024 * 1024):g} MB.")


class BodyLimitMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        limit = _body_limit(scope.get("path") or "")
        declared = None
        for name, value in scope.get("headers") or ():
            if name == b"content-length":
                try:
                    declared = int(value)
                except ValueError:
                    declared = None
        if declared is not None and declared > limit:
            return await self._refuse(send, limit)

        state = {"seen": 0, "over": False, "started": False, "refused": False}

        async def counted_receive():
            message = await receive()
            if message["type"] != "http.request":
                return message
            if state["over"]:
                # Already refused: whatever else arrives is dropped, not kept.
                return {"type": "http.request", "body": b"",
                        "more_body": message.get("more_body", False)}
            state["seen"] += len(message.get("body") or b"")
            if state["seen"] > limit:
                state["over"] = True
                # Answered from here, because what the app makes of the error
                # below depends on what sits between (a 400 as often as not).
                if not state["started"]:
                    state["refused"] = True
                    await self._refuse(send, limit)
                raise HTTPException(413, _too_large(limit))
            return message

        async def watched_send(message):
            if state["refused"]:
                return                     # the 413 above is the answer
            if message["type"] == "http.response.start":
                state["started"] = True
            await send(message)

        try:
            await self.app(scope, counted_receive, watched_send)
        except Exception:
            if not state["refused"]:
                raise

    @staticmethod
    async def _refuse(send, limit: int):
        body = json.dumps({"detail": _too_large(limit), "limit_bytes": limit}).encode("utf-8")
        await send({"type": "http.response.start", "status": 413, "headers": [
            (b"content-type", b"application/json"),
            (b"content-length", str(len(body)).encode("ascii")),
            (b"access-control-allow-origin", b"*"),
            (b"connection", b"close"),
        ]})
        await send({"type": "http.response.body", "body": body})


app.add_middleware(BodyLimitMiddleware)

# ---------------------------------------------------------------------------
# Unhandled errors, and why the browser could not see them
#
# An exception inside a route returns 500 from Starlette's ServerErrorMiddleware,
# which sits OUTSIDE the CORS middleware. That response therefore carries no
# Access-Control-Allow-Origin header, so a browser on altahascreener.in refuses
# to hand it to the page's JavaScript and fetch() rejects instead. From inside
# the app the failure is a 500 with a traceback in the logs; from inside the
# page it is indistinguishable from an engine that is down.
#
# That is the whole reason a crash in /ideas read as "Engine unreachable — it
# may be waking from sleep" for nine days while the ticker strip on the same
# page kept updating. The message was not wrong about what the browser saw. It
# was wrong about why, and it sent everyone hunting for a sleeping server.
#
# Registering a handler for Exception moves nothing on its own — Starlette puts
# 500/Exception handlers on the outermost middleware, still outside CORS — so
# the header is set explicitly here. allow_origins is "*" above; this matches it.
@app.exception_handler(Exception)
async def _unhandled_error(request, exc):
    import traceback
    tb = traceback.format_exc()
    # Render captures stdout. This is the only copy of the traceback, so it is
    # printed whole rather than summarised.
    print(f"[unhandled] {request.method} {request.url.path}\n{tb}", flush=True)

    # This handler swallows the exception — Starlette calls it INSTEAD of
    # re-raising — so nothing downstream, Sentry's middleware included, ever
    # sees it. Reporting it here is what makes the difference between a
    # traceback nobody reads and an alert that names the endpoint.
    if SENTRY_ON:
        try:
            import sentry_sdk
            sentry_sdk.capture_exception(exc)
        except Exception:
            pass
    return JSONResponse(
        status_code=500,
        content={"error": type(exc).__name__,
                 "detail": str(exc)[:400],
                 "path": request.url.path,
                 "note": "The engine reached this endpoint and failed inside it. "
                         "This is a bug in the app, not a connectivity problem."},
        headers={"Access-Control-Allow-Origin": "*"},
    )


DISCLAIMER = (
    "Altaha Screener is an educational analysis tool. Scores are objective "
    "computations from public data using disclosed formulas. Nothing here is "
    "investment advice or a recommendation to buy or sell any security. "
    "Rankings reflect scores on the stated date and change as prices and "
    "filings change. Markets carry risk of loss. Do your own research or "
    "consult a SEBI-registered adviser."
)

# The line above is right for a tool nobody has signed. Where a registered
# adviser stands behind the page, telling the reader to go and find one reads
# as a disclaimer of the very responsibility the registration accepts.
DISCLAIMER_REGISTERED = (
    "Scores are objective computations from public data using disclosed "
    "formulas, and change as prices and filings change. Investments in "
    "securities are subject to market risk; read all related documents "
    "carefully. Past performance is not indicative of future returns, and "
    "nothing here guarantees any return."
)


def disclaimer() -> str:
    return DISCLAIMER_REGISTERED if adviser_configured() else DISCLAIMER

# Indian Standard Time. Fixed at UTC+5:30 — India observes no daylight saving,
# so an offset is the whole story and no tz database is needed for it.
IST = _dt_mod.timezone(_dt_mod.timedelta(hours=5, minutes=30))

LEADERBOARD_FILE = scanner.OUT_FILE
RESULT_TTL = 12 * 3600          # a ranking older than this is stale

# ---------------------------------------------------------------------------
# Scan job state — one scan at a time, shared by everyone
# ---------------------------------------------------------------------------

_lock = threading.Lock()
_state = {
    "status": "idle",           # idle | running | done | error
    "done": 0, "total": 0, "scored": 0,
    "started_at": None, "finished_at": None,
    "error": None,
    "payload": None,
    "preview": {"discoveries": [], "planet_batches": []},
}



# ---------------------------------------------------------------------------
# Admin guard
#
# Every control endpoint below was previously open to anyone who found the
# Render URL: they could stop the scanner, spam the Telegram alerts, or kick
# off a universe scan that burns the Dhan rate limit. Set ADMIN_KEY in the
# environment and send it as the X-Admin-Key header (or ?key=...) to use them.
#
# CLOSED when ADMIN_KEY is unset. The guard used to stay open then, so a
# deploy that lost the variable handed every control endpoint to the public
# without anything looking wrong. A local run sets ADMIN_KEY to use them.
# ---------------------------------------------------------------------------

ADMIN_KEY = os.environ.get("ADMIN_KEY", "").strip()

_ADMIN_UNSET = "ADMIN_KEY is not set on the server, so this endpoint is closed."


def _admin_key_ok(given) -> bool:
    """True only when ADMIN_KEY is set and `given` is it. Compared in constant
    time, so the answer's timing does not give the key away a letter at a time."""
    if not ADMIN_KEY or not isinstance(given, str):
        return False
    return hmac.compare_digest(given.encode("utf-8"), ADMIN_KEY.encode("utf-8"))


def _require_admin(key: str = "", status: int = 401,
                   message: str = "This control endpoint needs the admin key (?key=...)."):
    if not _admin_key_ok(key):
        raise HTTPException(status, message if ADMIN_KEY else _ADMIN_UNSET)


def _autotrack(payload, source: str = "auto", force: bool = False):
    """
    Record every idea a scan produces, for hit-rate statistics only.

    Gated on AUTOTRACK, which is OFF by default. Rows land under
    source="auto" and do not appear in the Tracker tab, which lists your
    manual picks. The statistical argument for recording everything still
    holds — a tracker of only the ideas you liked flatters itself — but that
    record belongs in its own list, not in yours.

    Called from three places, because a scan payload can arrive three ways:
    a fresh scan finishing, a cached payload being read off disk at boot, or
    the user pressing Record on the Tracker tab. Only the first was wired
    originally, which meant anyone whose results came from cache saw an
    empty tracker forever and had no way to tell why. add() de-duplicates,
    so calling this repeatedly is safe.

    force=True bypasses the AUTOTRACK gate. That is what the Record current
    ideas button needs: pressing a button IS the explicit instruction the gate
    exists to require, and without the bypass the button reported "Recorded 0"
    on every press for anyone running the default configuration.
    """
    try:
        rows = []
        for horizon in ("short", "medium"):
            sel = ideas_engine.select(payload, horizon=horizon, limit=25,
                                      include_thin=True,
                                      # The statistical record wants everything the
                                      # setup matched, not only what cleared the
                                      # display floor — filtering it here would make
                                      # the measured hit rate a highlight reel again.
                                      min_conviction=0)
            rows.extend(sel.get("rows") or [])
        if rows:
            return tracker.add_many(rows, source=source, force=force)
    except Exception as e:
        return {"added": 0, "skipped": 0, "error": str(e)[:160]}
    return {"added": 0, "skipped": 0, "reason": "no qualifying ideas in this payload"}


def _load_from_disk():
    if os.path.exists(LEADERBOARD_FILE):
        try:
            with open(LEADERBOARD_FILE) as f:
                _state["payload"] = json.load(f)
                early_ideas.desk.install(_state["payload"])
                _state["status"] = "done"
                _state["finished_at"] = os.path.getmtime(LEADERBOARD_FILE)
            # A cached payload is still a set of live ideas. Record it — but on
            # a background thread. This runs at import time, and _autotrack
            # reaches for the index quote and the filings feed, so doing it
            # inline delays the port binding and can make Render mark the
            # deploy as failed. A 502 on a fresh deploy usually traces back to
            # something slow happening before the server starts listening.
            threading.Thread(target=_autotrack, args=(_state["payload"],),
                             daemon=True, name="altaha-autotrack").start()
        except Exception:
            pass


_load_from_disk()


def _autostart_intraday():
    """
    Render restarts the process on deploy, on idle wake-up, and sometimes for
    no visible reason. A scanner that only starts when a human presses a button
    silently stops alerting after the first restart, which is the worst kind of
    failure: quiet. So it re-arms itself on boot.
    """
    # Defaults to ON. Previously this defaulted to OFF, so a deploy that never
    # set INTRADAY_AUTOSTART left the scanner permanently unarmed while every
    # status endpoint still returned HTTP 200. Set INTRADAY_AUTOSTART=0 to
    # disable deliberately.
    if os.environ.get("INTRADAY_AUTOSTART", "1").strip().lower() in ("0", "false", "no", "off"):
        return
    try:
        limit = int(os.environ.get("INTRADAY_WATCHLIST", "200"))
    except ValueError:
        limit = 200
    try:
        if dhan is not None and dhan.configured():
            intraday.start(_default_watchlist(limit))
    except Exception:
        pass


def _worker():
    preview = ScanPreview()
    def progress(done, total, scored):
        _state["done"], _state["total"], _state["scored"] = done, total, scored

    def checkpoint(partial_payload):
        # Partial rankings become visible immediately and survive a process
        # restart (they're also written to disk by the scanner), so the Ideas
        # tab is never left empty after minutes of scanning.
        _state["preview"] = preview.checkpoint(partial_payload)
        _state["payload"] = partial_payload

    try:
        payload = scanner.run_scan(progress=progress, checkpoint=checkpoint)
        _state["preview"] = preview.checkpoint(payload)
        _state["payload"] = payload
        early_ideas.desk.install(payload)
        _state["status"] = "done"
        _state["finished_at"] = time.time()
        _state["error"] = None
        # Only records if AUTOTRACK is explicitly switched on. Off by
        # default since 28 Aug 2026 — see the note in tracker.py.
        if tracker.AUTOTRACK:
            _autotrack(payload)
        # The call log, by contrast, always records: it describes what the
        # Ideas tab told everyone, not a personal list.
        _log_scan_calls(payload)
        if idea_outcomes is not None:
            idea_outcomes.schedule()
        # Send the daily Top Tape Setups (5-12% Swing) WhatsApp/Telegram alert
        # once the fresh universe scan completes.
        threading.Thread(target=_notify_ideas_digest, args=(payload,),
                         daemon=True, name="ideas-notify").start()
    except MemoryError:
        _state["status"] = "done" if _state["payload"] else "error"
        _state["finished_at"] = time.time()
        _state["error"] = "ran out of memory, partial results kept" \
            if _state["payload"] else "out of memory before any results"
    except Exception as e:
        if _state["payload"]:
            _state["status"] = "done"
            _state["finished_at"] = time.time()
            _state["error"] = "scan interrupted, partial results kept: " + str(e)[:120]
        else:
            _state["status"] = "error"
            _state["error"] = str(e)[:200]


def to_native(obj):
    """
    Plain Python, all the way down.

    FastAPI serialises a response with jsonable_encoder, which does not know
    what a numpy scalar is: it tries dict(obj), then vars(obj), and raises
    ValueError when both fail. That happens AFTER the route function has
    returned, so no try/except inside a route can catch it — the endpoint
    succeeds and the response still 500s. Anything that touches pandas or
    numpy must therefore be converted here, at the boundary, and every
    endpoint that does so passes through this function.

    Sets and numpy's own scalar types are handled explicitly. A set is not
    JSON at all, and np.str_ / np.datetime64 satisfy none of the branches
    below while still failing to encode — .item() is numpy's own answer for
    "give me the Python equivalent", so it is asked rather than guessed at.
    """
    if isinstance(obj, dict):
        return {k: to_native(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [to_native(v) for v in obj]
    if isinstance(obj, (set, frozenset)):
        return [to_native(v) for v in obj]
    if isinstance(obj, np.bool_):
        return bool(obj)
    if isinstance(obj, np.integer):
        return int(obj)
    if isinstance(obj, (np.floating, float)):
        v = float(obj)
        return None if (v != v or v in (float("inf"), float("-inf"))) else v
    if isinstance(obj, np.generic):
        try:
            return to_native(obj.item())
        except Exception:
            return str(obj)
    if isinstance(obj, np.ndarray):
        return [to_native(v) for v in obj.tolist()]
    return obj


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@app.get("/")
def root():
    return {"app": "Altaha Screener", "tagline": "Where Logic Meets Validations",
            "endpoints": ["/analyze?ticker=RELIANCE", "/universe", "/leaderboard",
                          "/scan/start", "/scan/status", "/health"]}


INDICES = [("^NSEI", "NIFTY 50"), ("^BSESN", "SENSEX"),
            ("^NSEBANK", "BANK NIFTY"), ("^INDIAVIX", "INDIA VIX")]


@app.get("/market")
def market():
    """Index levels for the ticker strip. Cached by the data layer."""
    out = []
    for sym, label in INDICES:
        try:
            _, t, hist = resolve(sym)
            c = hist["Close"].dropna()
            if len(c) < 2:
                continue
            last, prev = float(c.iloc[-1]), float(c.iloc[-2])
            out.append({"label": label, "level": round(last, 2),
                        "change": round(last - prev, 2),
                        "change_pct": round(100 * (last - prev) / prev, 2)})
        except Exception:
            continue

    # An IST-aware clock, not naive UTC plus five and a half hours.
    #
    # datetime.utcnow() is deprecated and scheduled for removal — it is already
    # printing a DeprecationWarning on every /market request under the Python
    # 3.14 this runs on, and when it goes this endpoint goes with it, taking
    # the ticker strip and the open/closed badge down.
    #
    # The old line was also lying about what it held: a NAIVE datetime carrying
    # IST wall-clock numbers, which reads as UTC to anything that inspects it.
    # A real timezone makes .hour, .minute and .weekday() mean what the market
    # session checks already assume they mean.
    now = market_calendar.now()

    # The session by the clock AND the exchange's holiday list. The clock
    # alone said "open" all through Tuesday 24 November 2026, a trading
    # holiday. Dhan was asked for the market's status here and was to overrule
    # the clock, but it has no such call (the address answered 404 every
    # time), so nothing ever did. market_calendar.py has the list.
    status, holiday = market_calendar.session(now)

    return to_native({"indices": out, "status": status, "holiday": holiday,
                      "ist": now.strftime("%d %b %Y, %H:%M IST")})


@app.get("/market/week")
def market_week_route():
    """The last five sessions: index closes, FII/DII flows and a synopsis.
    Feeds the weekday planets on the Universe Scan page."""
    import market_week
    return to_native(market_week.week())


@app.get("/datasource")
def datasource():
    """Which price feed is live right now, and why. `calendar` is the
    exchange's holiday list as held: how many days, and when it was read."""
    calendar = market_calendar.status()
    if dhan is None or not dhan.configured():
        return {"price_source": "yahoo", "dhan_configured": False,
                "detail": "Set DHAN_CLIENT_ID and DHAN_ACCESS_TOKEN in Render to enable Dhan.",
                "calendar": calendar}
    st = dhan.is_live()
    scrip = dhan.load_scrip()
    return {"price_source": "dhan" if st["ok"] else "yahoo (dhan unavailable)",
            "dhan_configured": True, "dhan_ok": st["ok"], "detail": st["detail"],
            "instruments_mapped": len(scrip or {}),
            "scrip_error": getattr(dhan, "_scrip", {}).get("error"),
            "token": dhan.token_info(), "calendar": calendar}


# Bumped whenever the shape or coverage of /universe changes; the pages ask at
# /universe?v=N and save only a list with v >= N. 4: NSE SME and BSE-only rows.
UNIVERSE_VERSION = 4


@app.get("/universe")
def universe_list():
    """
    Symbol and company name for every company the site covers, for the
    search typeahead: NSE main board and SME, and the companies listed on BSE
    alone (keyed by scrip code, with their BSE symbol as `t`). `x` is the
    board, one of listings.BOARDS.

    Roughly 5,200 rows / ~300 KB. The client caches it in localStorage for a
    day, so this is fetched once per user per day rather than once per
    keystroke. Cache-Control lets any CDN in front of this do the same.

    Returns an empty list rather than an error when the NSE list is
    unreachable: the frontend has its own fallback, and a 500 here would make
    the whole search box look broken over what is only a degraded feature.
    """
    try:
        rows = scanner.universe_with_names()
    except Exception:
        rows = []
    # An hour, not a day. A day was how a browser that asked before the SME
    # and BSE boards were deployed kept the NSE-only list until midnight: the
    # page asks again, the browser answers from its own copy. The pages also
    # ask at a versioned address (/universe?v=N), which no old copy can answer.
    return JSONResponse(
        # `v` is the list's version. The pages save a list only when it is at
        # least the version they were built for, so a page deployed before
        # this server cannot keep an older list for the day.
        {"rows": rows, "count": len(rows), "v": UNIVERSE_VERSION},
        headers={"Cache-Control": "public, max-age=3600"},
    )


@app.get("/universe/status")
def universe_status():
    """What each list behind the universe holds: NSE SME rows, the BSE master
    and how old it is, and which BSE groups the scan skips."""
    try:
        return listings.status()
    except Exception as e:
        return {"error": str(e)[:160]}


def _listing_of(sym):
    """listings.describe() for an Indian ticker (.NS, .BO or a BSE scrip
    code), None for anything else: a bare US ticker is not an NSE listing."""
    raw = str(sym or "").strip().upper()
    if not (raw.endswith((".NS", ".BO")) or listings.is_bse_code(raw)):
        return None
    try:
        return listings.describe(raw)
    except Exception:
        return None


def _rss_mb():
    """Resident memory in MB, or None off Linux. No dependency: psutil is 8 MB
    and this is four lines."""
    try:
        with open("/proc/self/status") as fh:
            for line in fh:
                if line.startswith("VmRSS:"):
                    return round(int(line.split()[1]) / 1024, 1)
    except Exception:
        pass
    return None


# Refuse to start a universe scan without this much room left. The scan is the
# only thing here that needs hundreds of MB — it walks ~2,000 symbols pulling a
# year of history each — and on a 512 MB box it is what turns a healthy process
# into a killed one. Better a clear refusal than an OOM restart that takes the
# whole site down with it.
#
# This used to be an ABSOLUTE ceiling of 330 MB, which was the bug: the process
# boots at ~367 MB and idles around 467 MB, so the ceiling sat below the floor
# and every single press of "Generate from universe" was refused, for eight
# days, with the button silently resetting itself. A ceiling you can never be
# under is not a safety valve, it is an outage.
#
# Headroom is the honest question — "is there room for a scan", not "is the
# process small". SCAN_RSS_CEILING_MB is still read so an existing Render
# setting keeps working; it is converted to the equivalent headroom.
import memlimit
MEM_LIMIT_MB = memlimit.LIMIT_MB          # the container's own limit, not a remembered plan
_legacy_ceiling = os.environ.get("SCAN_RSS_CEILING_MB", "").strip()
SCAN_HEADROOM_MB = int(os.environ.get("SCAN_HEADROOM_MB", "0") or 0) or (
    max(MEM_LIMIT_MB - int(_legacy_ceiling), 60) if _legacy_ceiling.isdigit() else 90)


def _reclaim():
    """
    Give back what is droppable, then measure again.

    Called before every scan, because a refusal is only honest if the process
    has first let go of what it does not need, and because the scan is the one
    job here that needs the room. Everything dropped is either a cache with a
    file behind it or a cache that refills on demand — nothing is lost, the
    next request that wants it pays to rebuild it. Returns (before, after).
    """
    before = _rss_mb()
    try:
        import data_source as _ds
        _ds._CACHE.clear()
    except Exception:
        pass
    # The Special panel is tens of MB of float32 price history held resident,
    # with a pickle of exactly the same thing sitting on disk beside it. Of
    # everything this process holds at idle it is the largest single item that
    # costs nothing to drop — _load_cache() reads it straight back.
    try:
        if special_engine is not None:
            special_engine._state["panel"] = None
    except Exception:
        pass
    ythreads.reap()
    try:
        import gc
        gc.collect()
    except Exception:
        pass
    try:                      # hand freed arenas back to the OS
        import ctypes
        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except Exception:
        pass
    return before, _rss_mb()


@app.get("/health/memory")
def health_memory(detail: int = 0):
    """
    What this process is actually holding, and where.

    Exists because "exceeded memory limit" arrives as an email with no detail,
    and this instance has 512 MB against a library floor of roughly 99 MB
    (numpy, pandas, yfinance) before a line of app code runs. Reading it from
    /proc keeps this dependency-free — psutil is not worth 8 MB here.
    """
    out = {"limit_mb": MEM_LIMIT_MB, "limit_source": memlimit.SOURCE}
    try:
        with open("/proc/self/status") as fh:
            for line in fh:
                if line.startswith("VmRSS:"):
                    out["rss_mb"] = round(int(line.split()[1]) / 1024, 1)
                elif line.startswith("VmHWM:"):        # high-water mark
                    out["peak_mb"] = round(int(line.split()[1]) / 1024, 1)
                elif line.startswith("Threads:"):
                    out["threads"] = int(line.split()[1])
    except Exception:
        pass
    out["malloc_arena_max"] = os.environ.get("MALLOC_ARENA_MAX") or \
        "UNSET (glibc may open up to 8 arenas per CPU for a threaded process)"
    out["web_concurrency"] = os.environ.get("WEB_CONCURRENCY") or "unset (1)"
    out["data_dir_persistent"] = bool(os.environ.get("DATA_DIR", "").strip())
    # DATA_DIR being SET is not the same as the scan cache being written; the
    # env var was true throughout the incident where nine days of scans never
    # reached the disk. Report the write itself.
    try:
        out["scan_persistence"] = scanner.persistence_health()
    except Exception:
        pass

    # The big resident consumers, so a spike can be attributed.
    holders = {}
    try:
        p = _state.get("payload") or {}
        holders["scan_payload_rows"] = len(p.get("rankings") or [])
    except Exception:
        pass
    try:
        if special_engine is not None:
            st = special_engine.status()
            holders["special_panels_mb"] = st.get("resident_mb")
            holders["special_sessions"] = st.get("cached_sessions")
            holders["special_symbols"] = st.get("symbols")
    except Exception:
        pass
    # Name the threads. "19 threads" is not actionable; "12 of them are
    # request workers" is.
    try:
        names = {}
        for t in threading.enumerate():
            key = "request-worker" if t.name.startswith(("ThreadPoolExecutor",
                  "AnyIO", "asyncio_")) else t.name
            names[key] = names.get(key, 0) + 1
        out["thread_names"] = names
        out["yfinance_threads"] = ythreads.status()
        out["thread_cap_requested"] = _THREADS
        out["thread_cap_applied"] = _threadcap["applied"]
        if _threadcap["error"]:
            out["thread_cap_error"] = _threadcap["error"]
        if _threadcap["applied"] != _THREADS:
            out["warning"] = ("The request-thread cap did NOT apply. The pool "
                              "will grow to 40 and the instance will be killed.")
    except Exception:
        pass
    # A real breakdown, on request. /health/memory stays cheap; ?detail=1 walks
    # the module-level stores and reports what each is actually holding, so the
    # next spike is attributed instead of guessed at. I guessed twice and was
    # wrong both times — thread stacks cost almost nothing, and malloc_trim
    # returned 0.2 MB. Measure, do not theorise.
    if detail:
        import sys as _sys

        def deep(obj, cap=400000):
            """Rough recursive size. Capped so this cannot itself be the spike."""
            seen, stack, total, n = set(), [obj], 0, 0
            while stack and n < cap:
                o = stack.pop()
                i = id(o)
                if i in seen:
                    continue
                seen.add(i); n += 1
                try:
                    total += _sys.getsizeof(o)
                except Exception:
                    continue
                if isinstance(o, dict):
                    stack.extend(o.keys()); stack.extend(o.values())
                elif isinstance(o, (list, tuple, set, frozenset)):
                    stack.extend(o)
            return round(total / 1e6, 2)

        det = {}
        for label, getter in (
            ("scan_payload", lambda: _state.get("payload")),
            ("announcements", lambda: getattr(ann, "_state", None)),
            ("market_news", lambda: getattr(__import__("market_news"), "_state", None)),
            ("intraday", lambda: getattr(intraday, "_state", None)),
            ("tracker_cache", lambda: getattr(tracker, "_cache", None)),
            ("scan_names_cache", lambda: getattr(scanner, "_names_cache", None)),
        ):
            try:
                obj = getter()
                if obj is not None:
                    det[label + "_mb"] = deep(obj)
            except Exception:
                pass
        try:
            det["pit_db_mb"] = round(os.path.getsize(
                pit_store.DB_PATH) / 1e6, 2) if pit_store else None
        except Exception:
            pass
        out["detail"] = det
        out["detail_note"] = ("Deep sizes of the module-level stores. These are "
                              "Python object graphs; numpy/pandas buffers and "
                              "allocator overhead sit outside them, so the parts "
                              "will not add up to rss_mb. The gap IS the answer "
                              "when it is large.")
    out["holders"] = holders
    if out.get("rss_mb") and out["rss_mb"] > 420:
        out["warning"] = ("Within 90 MB of the limit. The usual causes are a "
                          "universe scan in flight, MALLOC_ARENA_MAX unset, or "
                          "more than one uvicorn worker.")
    return out


@app.get("/health")
def health():
    # Whether the pieces that are invisible from outside are actually on: is
    # crash reporting live, can email be delivered, is the accounts database
    # writable. Each has failed silently on this project before.
    extras = {"sentry": SENTRY_ON}
    try:
        import mailer
        extras["email"] = mailer.status()
    except Exception as e:
        extras["email"] = {"error": type(e).__name__}
    try:
        import accounts
        # Everything the store reports except where its file is: this page is
        # public, and a path on the server's disk is nobody else's business.
        extras["accounts"] = {k: v for k, v in accounts.stats().items() if k != "path"}
    except Exception as e:
        extras["accounts"] = {"ok": False, "error": type(e).__name__}
    try:
        extras["digest"] = _digest_clock_status()
    except Exception as e:
        extras["digest"] = {"error": type(e).__name__}

    try:
        sym, t, h = resolve("AAPL")
        return {"data_layer": "ok", "rows": len(h),
                "last_close": round(float(h["Close"].iloc[-1]), 2), **extras}
    except Exception as e:
        return {"data_layer": "unreachable", "detail": str(e)[:200], **extras}


@app.post("/scan/start")
@app.get("/scan/start")
def scan_start(force: bool = False, key: str = "",
               ignore_memory: bool = False, force_memory: bool = False,
               x_admin_key: Optional[str] = Header(None, alias="X-Admin-Key")):
    """
    Kick off a background scan. Returns immediately.

    Two separate overrides, which used to be one and should never have been:

      force          ignore the cached result and scan again. This is what the
                     Refresh button sends on every press.
      ignore_memory  ignore the memory guard as well. Nothing sends this by
                     default; it has to be asked for.

    Conflating them is what made "Refresh universe scan" fail identically every
    time. Refresh needs force to get past the 12-hour cache, and force also
    switched off the headroom check — so the one button a user actually presses
    was the one press the safety valve could never see. On an instance idling
    near its limit the scan then started, the instance was killed part-way
    through, and every request after that failed until Render brought it back.
    The browser has no way to tell that apart from a sleeping server, so it
    said "Engine unreachable — it may be waking from sleep", and the obvious
    response to that message is to press the button again.

    force now means only "ignore the cache". A refresh with no room left is
    refused, in words, with the numbers behind the refusal.
    """
    # The header as well as ?key=, so the scheduled scan (ideas.yml) does not
    # have to put the key in a URL.
    _require_admin(x_admin_key or key)
    return _start_scan(force=force, ignore_memory=bool(ignore_memory or force_memory))


def _scan_current():
    """Whether the lists carry the latest completed session, from a whole scan.
    The clock time of a scan does not say: one run at 3 am on 29 December 2026
    was priced on the 24th, and every later request was told it was fresh."""
    if idea_outcomes is None:
        return True
    p = _state["payload"] or {}
    return (bool(idea_outcomes.eligible(p)) and bool(p.get("idea_dates"))
            and ideas_engine._price_day(p) == idea_outcomes.latest(market_calendar.now()).isoformat())


def _start_scan(force=False, ignore_memory=False):
    """/scan/start past its key, for the server's own clock (scan_clock.py)."""
    # Reclaim first, always. This runs before the heaviest job in the process,
    # and the caches it drops are rebuilt on demand — measuring headroom
    # without doing it first refuses scans over memory nobody still needs.
    _, rss = _reclaim()
    headroom = None if rss is None else round(MEM_LIMIT_MB - rss, 1)
    if headroom is not None and headroom < SCAN_HEADROOM_MB and not ignore_memory:
        return {**scan_status(),
                "started": False, "reason": "low_memory",
                "rss_mb": rss, "headroom_mb": headroom,
                "needs_headroom_mb": SCAN_HEADROOM_MB, "limit_mb": MEM_LIMIT_MB,
                "message": (f"Holding {rss:.0f} MB of {MEM_LIMIT_MB} MB, so only "
                            f"{headroom:.0f} MB is free and a scan needs about "
                            f"{SCAN_HEADROOM_MB} MB. Starting one now would get the "
                            "instance killed part-way through, taking the whole "
                            "site down with it for a minute or two. That is what "
                            "an unreachable engine right after pressing Generate "
                            "actually was. Restart the service to clear it, or pass "
                            "ignore_memory=true if you accept the risk.")}
    with _lock:
        if _state["status"] == "running":
            return {"started": False, "reason": "already_running", **scan_status()}

        fresh = (_state["payload"] is not None
                 and _state["payload"].get("early_version") == scanner.EARLY_VERSION
                 and _state["finished_at"]
                 and (time.time() - _state["finished_at"]) < RESULT_TTL
                 and _scan_current())
        if fresh and not force:
            return {"started": False, "reason": "cached", **scan_status()}

        _state.update({"status": "running", "done": 0, "scored": 0,
                       "total": len(scanner.universe()),
                       "started_at": time.time(), "error": None,
                       "preview": {"discoveries": [], "planet_batches": []}})
        threading.Thread(target=_worker, daemon=True).start()
        return {"started": True, **scan_status()}


@app.get("/scan/status")
def scan_status():
    elapsed = int(time.time() - _state["started_at"]) if _state["started_at"] else 0
    out = {
        "status": _state["status"],
        "done": _state["done"], "total": _state["total"], "scored": _state["scored"],
        "elapsed_seconds": elapsed if _state["status"] == "running" else None,
        "error": _state["error"],
        "run_id": _state["started_at"],
        **_state["preview"],
    }
    if _state["payload"]:
        p = _state["payload"]
        out["scanned_at"] = p.get("scanned_at")
        # A scan that stopped itself to stay alive is not the same event as one
        # that finished, and the difference is the whole explanation for a
        # short list. Carried through so the browser can say which happened.
        if p.get("stopped_early"):
            out["stopped_early"] = True
            out["stopped_reason"] = p.get("stopped_reason")
    out["rss_mb"] = _rss_mb()
    out["limit_mb"] = MEM_LIMIT_MB
    # A scan that cannot reach disk is a scan that will be lost on the next
    # restart, and the browser is the only place anyone is looking while it
    # runs. Reported only when it is actually broken, so the normal response
    # is unchanged.
    try:
        ph = scanner.persistence_health()
        # Two different faults, both of which end with a stale scan on screen:
        # the write failed, or the process died before a write was reached.
        # The second is what a deploy during a scan causes, and without this
        # the restarted process reports a clean "done" with a date days old.
        if not ph.get("healthy"):
            out["persistence"] = ph
        if ph.get("interrupted_scan") and _state["status"] != "running":
            out["interrupted_scan"] = ph["interrupted_scan"]
            out["last_attempt"] = ph.get("last_attempt")
    except Exception:
        pass
    return out


HORIZONS = ideas_engine.HORIZONS


def _idea_names(data, *keys):
    """Add display names to response rows, preserving the keys used for prices and links."""
    if not isinstance(data, dict):
        return data
    return {**data, **{k: scanner.named_ideas(data[k]) for k in keys if isinstance(data.get(k), list)}}


@app.get("/ideas/beta")
def beta_ideas(confirm: str = ""):
    """Long-only Beta snapshot, with optional intraday evidence for a listed name."""
    import beta_feed
    return beta_feed.feed(_state.get("payload"), confirm, dhan)


@app.get("/ideas/alpha20")
def alpha20_ideas(confirm: str = ""):
    """Long-only 20-session (+10% net target) Demat Elasticity & Recoil snapshot."""
    import alpha20_feed
    return alpha20_feed.feed(_state.get("payload"), confirm, dhan)


@app.get("/ideas/quantum")
def quantum_research():
    """Daily long-only signals with versioned, forward-only observations."""
    import quantum
    return quantum.feed(_state.get("payload"))


@app.get("/ideas/quantum/desk")
def quant_desk_ranks(x_admin_key: Optional[str] = Header(None, alias="X-Admin-Key")):
    """The Quant Desk: slow ranks, two-sided odds and a paper basket. The owner's alone
    until its live record earns a wider audience."""
    _require_admin(x_admin_key, message="The Quant Desk is for the owner: it needs the admin key.")
    import quant_desk_feed
    return quant_desk_feed.feed()


@app.get("/ideas/transformation")
def transformation_ideas():
    """Business Transformation with volume confirmation, separate from the ranked lists."""
    import transformation
    return transformation.feed()


@app.get("/ideas")
def ideas(horizon: str = "short", limit: int = 5,
          min_tier: str = "moderate", include_thin: bool = False,
          min_conviction: Optional[float] = None,
          mode: str = "tested",
          max_mcap_cr: Optional[float] = None):
    """
    Ideas — 10-year NSE-tested selection (leaders.py):
      · Fundamentals (month, results, long): liquid quality & earnings leaders
      · Technicals & Charts (breakout, technical, quick, flow, emerging):
        proven multi-week / 3-month positional setups with ₹2 Cr+ liquidity,
        wide end-of-day exit lines (10%–15%), and no fixed profit caps so
        winners can run. Pass mode=tape for the pure-tape coil/flag engine,
        and max_mcap_cr (e.g. 35000) to focus on small & mid-caps.
    """
    p = _state["payload"]
    if not p:
        return to_native({"available": False, "status": _state["status"],
                           "message": "No scan yet. Generate the ranking first.",
                           "market_context": _safe_context(horizon)})
    try:
        use_tape = str(mode or "").strip().lower() == "tape"
        cap_cr = float(max_mcap_cr) if (max_mcap_cr is not None and float(max_mcap_cr) > 0) else None
        live = []
        if use_tape:
            try:
                st = intraday.status() if intraday is not None else None
                if isinstance(st, dict) and st.get("market_open"):
                    live = list(st.get("open_swing") or [])
            except Exception:
                live = []
        result = ideas_engine.select(p, horizon=horizon,
                                     limit=max(1, min(limit, 25)),
                                     min_tier=min_tier,
                                     include_thin=bool(include_thin),
                                     min_conviction=min_conviction,
                                     tape=use_tape,
                                     live_alerts=live,
                                     max_mcap_cr=cap_cr)
        result = _idea_names(result, "rows", "watch")
        log_as = result.get("list") or horizon
        if p.get("scanned_at_ist") and log_as in getattr(call_log, "PICK_HORIZONS", ()):
            result["live"] = None
            recipe = result.get("recipe")
            rows = result.get("rows") or []
            if not idea_outcomes.eligible(p):
                result["staleness"] = {"warn": True, "text": "Preview only. Waiting for a complete scan."}
            elif recipe == _forward_recipe(log_as):
                try:
                    # Requests with different limits, filters or live alerts must
                    # never decide which names enter the daily record.
                    _log_scan_calls(p)
                    result["live"] = idea_outcomes.attach(log_as, recipe, rows, p["scanned_at_ist"])
                    if not rows and idea_outcomes.latest(call_log._parse(p["scanned_at_ist"])) < idea_outcomes.latest(market_calendar.now()):
                        result["empty_text"] = "Waiting for a scan with the latest completed session."
                except Exception:
                    import traceback
                    traceback.print_exc()
        else:
            if (limit in (5, 15) and min_tier == "moderate" and not include_thin
                    and min_conviction is None and cap_cr is None):
                _log_calls(log_as, result.get("rows") or [], p, result.get("recipe"))
            _attach_calls(log_as, result.get("rows") or [], p)
            result["live"] = _live_record(log_as)
        return to_native({**result, "disclaimer": DISCLAIMER})
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception as e:
        # A bug in scoring must not present as a dead engine. The 500 this used
        # to raise reached the browser without CORS headers, so the tab could
        # only report that it could not reach anything — which is how a crash
        # in here went nine days looking like a sleeping server.
        import traceback
        print(f"[ideas] select() failed for horizon={horizon}\n{traceback.format_exc()}",
              flush=True)
        return to_native({
                "available": False,
                "status": _state["status"],
                "error": f"{type(e).__name__}: {str(e)[:300]}",
                "message": ("The scan is on the server but the ideas engine failed while "
                            "scoring it. The ranking is intact. This is a bug in the "
                            "scoring layer, not a lost scan."),
                "scanned_at": p.get("scanned_at"),
                "market_context": _safe_context(horizon)})


# ---------------------------------------------------------------------------
# The track record — when each idea was generated, and what it has returned
#
# The Ideas list is recomputed from the current scan on every load, so it has
# no memory: it cannot say a name has been there since Monday, or that a call
# was dropped. call_log.py is that memory. It records once per scan per
# horizon — on the first /ideas read of a new scan, or in the background when
# the scan finishes or the Track record tab is opened, whichever comes first.
#
# It is the one record. The page called Track record used to read a second
# ledger, tracker.py, which held only the ideas somebody pressed Track on; the
# two answered the same question, and the page, its share card and its CSV
# now all read this one.
# ---------------------------------------------------------------------------

_call_log_busy = threading.Lock()

# The index's daily closes, for "the index over the same days". One feed read
# a day, off the request thread: the record must open at once whether or not
# the feed answers, and without the closes it simply shows no index figures.
_index_cache = {"day": None, "closes": None, "retry_at": 0.0}
_index_busy = threading.Lock()


def _index_closes():
    # The day in India, not the server's. The server keeps UTC, so its
    # "today" turned over at 05:30 IST rather than at midnight, and until
    # then the record kept the read made the Indian day before.
    today = intraday.now_ist().date()
    if _index_cache["day"] == today or time.time() < _index_cache["retry_at"]:
        return _index_cache["closes"]
    if not _index_busy.acquire(blocking=False):
        return _index_cache["closes"]

    def run():
        try:
            frame = tracker._benchmark_frame()
            days = tracker._dated_index(frame)
            closes = []
            if days is not None:
                for day, close in zip(days, frame["Close"]):
                    if close == close and close:
                        closes.append((day.date().isoformat(), float(close)))
            if closes:
                _index_cache["closes"], _index_cache["day"] = closes, today
            else:
                _index_cache["retry_at"] = time.time() + 1800
        except Exception:
            _index_cache["retry_at"] = time.time() + 1800
        finally:
            _index_busy.release()

    threading.Thread(target=run, daemon=True, name="record-index").start()
    return _index_cache["closes"]


def _record_summary():
    """The headline figures of the track record, for its share card."""
    if call_log is None:
        return {}
    out = call_log.listing(limit=1, prices=_scan_prices(_state["payload"]),
                           index=_index_closes(), index_name=tracker.BENCHMARK)
    return dict(out.get("summary") or {}, index_name=out.get("index_name"))


def _scan_prices(p):
    """{SYMBOL: price} across the whole scored universe of one scan."""
    rows = (p or {}).get("factor_universe") or (p or {}).get("rankings") or []
    return {str(r.get("symbol") or "").upper(): r.get("price") for r in rows if r.get("symbol")}


def _call_horizons(p):
    """The lists a scan produces: the four tested ones once it carries leader
    ranks, the old pair before that."""
    if call_log is None:
        return ()
    return call_log.PICK_HORIZONS if ideas_engine.has_picks(p) else call_log.LEGACY_HORIZONS


def _running_recipe():
    """leaders.RECIPE as the ideas engine loaded it, or None."""
    return getattr(getattr(ideas_engine, "leaders", None), "RECIPE", None)


def _live_record(horizon):
    """How this list's own calls have done since the recipe running now went
    live. The month and long-term lists kept their names through the December
    2026 rebuild, so the calls the old recipes made are in the log under the
    same keys; they are not this recipe's record and are not counted. Counts
    only; None when the log cannot be read or this recipe has logged nothing
    yet, so the page says nothing, not zero."""
    if call_log is None or horizon not in getattr(call_log, "PICK_HORIZONS", ()):
        return None
    try:
        since = call_log.recipe_since(horizon, _running_recipe())
        if since is None:
            return None
        rows = (call_log.listing(horizon=horizon, since=since, limit=1000,
                                 prices=_scan_prices(_state["payload"])) or {}).get("rows") or []
    except Exception:
        return None
    priced = [r for r in rows if r.get("move_pct") is not None]
    closed = [r for r in priced if r.get("status") == "closed"]
    opened = [r for r in priced if r.get("status") != "closed"]
    best = max(opened, key=lambda r: r["move_pct"]) if opened else None
    return {
        "calls": len(rows),
        "closed": len(closed),
        "closed_up": sum(1 for r in closed if r["move_pct"] > 0),
        "closed_avg_pct": round(sum(r["move_pct"] for r in closed) / len(closed), 2) if closed else None,
        "open": len(opened),
        "open_up": sum(1 for r in opened if r["move_pct"] > 0),
        "open_avg_pct": round(sum(r["move_pct"] for r in opened) / len(opened), 2) if opened else None,
        "best_open": ({"symbol": best["symbol"], "move_pct": best["move_pct"], "days": best.get("days")}
                      if best and best.get("move_pct", 0) > 0 else None),
        "since": min((r["called"]["date"] for r in rows if r.get("called")), default=None),
    }


def _log_calls(horizon, rows, p, recipe=None):
    if call_log is None or not p or p.get("partial"):
        return None
    # A scan ranked under an earlier recipe is not this list's record: its
    # picks were made by the list this one replaced. Nothing is logged from it,
    # and nothing retired, until the first scan ranked under the running one.
    if horizon in getattr(call_log, "PICK_HORIZONS", ()) and (not recipe or recipe != _running_recipe()):
        return None
    try:
        if horizon in call_log.PICK_HORIZONS:
            # The first scan with the tested lists closes what is still open
            # on the lists they replaced (short and medium, then this week and
            # momentum). Nothing would ever drop those.
            call_log.retire(call_log.LEGACY_HORIZONS, p.get("scanned_at"), _scan_prices(p))
            call_log.retire_replaced(p.get("scanned_at"), _scan_prices(p))
        return call_log.record(horizon, rows, p.get("scanned_at"), _scan_prices(p), recipe=recipe)
    except Exception:
        import traceback
        print(f"[call_log] record failed for horizon={horizon}\n{traceback.format_exc()}", flush=True)
        return None


def _attach_calls(horizon, rows, p):
    """Give each Ideas row the date it was first called, if it is in the log."""
    if call_log is None or not rows:
        return
    try:
        index = call_log.open_index(horizon, _scan_prices(p))
    except Exception:
        return
    for r in rows:
        r["call"] = index.get((str(r.get("symbol") or "").upper(), r.get("setup_key") or ""))
        # A tested pick shows the exit line it was called with, not one
        # recomputed from today's price.
        c, plan = r["call"], r.get("plan")
        if c and plan and plan.get("style") == "hold" and c.get("stop") is not None:
            plan = dict(plan, entry=c.get("entry") or plan.get("entry"), stop=c["stop"])
            when_called = ((c.get("called") or {}).get("date"))
            try:
                import leaders as _leaders
                spec = _leaders.LISTS.get(r.get("list") or "")
                if spec and when_called:
                    day = _dt_mod.date.fromisoformat(when_called)
                    plan["review_on"] = (day + _dt_mod.timedelta(days=spec["hold_days"])).isoformat()
                    plan["note"] = (f"Hold {spec['hold_text']}. Leave if it closes below "
                                    f"\u20b9{c['stop']:,.2f}, {spec['exit_pct']:.0f}% under the call price.")
            except Exception:
                pass
            r["plan"] = plan


def _forward_recipe(key):
    return _running_recipe()


def _log_scan_calls(p):
    """Record both horizons of a scan nobody has opened yet, off the request
    thread: select() reaches the news, sector and regime feeds."""
    if call_log is None or not p or p.get("partial"):
        return False
    # Ranked before the running recipe: nothing of it is logged (_log_calls),
    # so there is nothing to start a thread for.
    if ideas_engine.has_picks(p) and ideas_engine.scan_recipe(p) != _running_recipe():
        return False
    forward = bool(p.get("scanned_at_ist"))
    if forward and (not idea_outcomes.eligible(p) or not ideas_engine.has_picks(p)
                    or idea_outcomes.latest(call_log._parse(p["scanned_at_ist"])) != idea_outcomes.latest(market_calendar.now())):
        return False

    def recorded(h):
        if forward:
            return idea_outcomes.recorded(h, p["scanned_at_ist"])
        return call_log.recorded(h, p.get("scanned_at"))

    try:
        if all(recorded(h) for h in _call_horizons(p)):
            return False
    except Exception:
        return False
    if not _call_log_busy.acquire(blocking=False):
        return True

    def run():
        try:
            for h in _call_horizons(p):
                try:
                    if recorded(h):
                        continue
                    # The forward record follows the whole list the replay
                    # measured (every pick of it), not only the five shown.
                    size = idea_outcomes.LIST_SIZE if forward else 5
                    sel = _idea_names(ideas_engine.select(p, horizon=h, limit=size, tape=False), "rows")
                    if forward:
                        if sel.get("recipe") == _forward_recipe(h):
                            idea_outcomes.publish(h, sel["recipe"], to_native(sel.get("rows") or []), p)
                    else:
                        _log_calls(h, sel.get("rows") or [], p, sel.get("recipe"))
                except Exception:
                    import traceback
                    traceback.print_exc()
        finally:
            _call_log_busy.release()

    threading.Thread(target=run, daemon=True, name="call-log").start()
    return True


@app.get("/calls")
def calls(horizon: str = "", status: str = "", symbol: str = "", limit: int = 300):
    """The track record. Every idea, newest first: the day, date and time it
    was generated, the price and plan it carried, its return since, every
    change in between, and how the list closed it."""
    if call_log is None:
        raise HTTPException(503, "The track record is unavailable on this server.")
    p = _state["payload"]
    recording = _log_scan_calls(p)
    try:
        out = call_log.listing(horizon=horizon, status=status, symbol=symbol,
                               limit=limit, prices=_scan_prices(p),
                               index=_index_closes(), index_name=tracker.BENCHMARK)
        out = _idea_names(out, "rows")
        out["forward"] = _idea_names(idea_outcomes.report(horizon, symbol, status, limit=limit), "rows")
    except Exception as e:
        raise HTTPException(503, f"The track record could not be read: {str(e)[:120]}")
    out["latest_scan"] = (p or {}).get("scanned_at")
    out["recording"] = bool(recording)
    out["disclaimer"] = DISCLAIMER
    return to_native(out)


@app.get("/calls/export.csv")
def calls_export():
    if call_log is None:
        raise HTTPException(503, "The track record is unavailable on this server.")
    return Response(content=call_log.export_csv(prices=_scan_prices(_state["payload"]),
                                                index=_index_closes()),
                    media_type="text/csv",
                    headers={"Content-Disposition": "attachment; filename=altaha-track-record.csv"})


def _safe_context(horizon: str):
    """The market context never blocks the tab: a feed that is down returns
    nothing here rather than failing the whole request."""
    try:
        return ideas_engine.market_context(horizon)
    except Exception:
        return None


@app.get("/ideas/context")
def ideas_context(horizon: str = "short"):
    """
    Index regime, sector leaders and laggards, and the market-wide headlines —
    the backdrop the ideas are being picked against. Served separately so the
    Ideas tab can show the state of the market even before a scan exists, and
    so a slow news feed never delays the list itself.
    """
    ctx = _safe_context(horizon)
    if ctx is None:
        return {"available": False,
                "message": "Market context feeds are unavailable right now."}
    return to_native({"available": True, **ctx})


def _collect_tape_ideas_map(p, live_alerts=None):
    """Gather the top 3–5 tested positional setups across the five Charts lists."""
    out = {}
    for k in ("flow", "breakout", "quick", "technical", "emerging"):
        try:
            sel = ideas_engine.select(p, horizon=k, limit=5, tape=False, live_alerts=live_alerts)
            out[k] = sel.get("rows") or []
        except Exception:
            out[k] = []
    return out


def _notify_ideas_digest(p, force: bool = False, dry_run: bool = False):
    """Build and deliver the daily tested Ideas WhatsApp/Telegram digest."""
    if not p or p.get("partial"):
        return {"sent": False, "reason": "no_complete_scan"}
    live = []
    try:
        st = intraday.status() if intraday is not None else None
        if isinstance(st, dict) and st.get("market_open"):
            live = list(st.get("open_swing") or [])
    except Exception:
        live = []
    lists_map = _collect_tape_ideas_map(p, live_alerts=live)
    if dry_run:
        return {
            "sent": False, "dry_run": True,
            "whatsapp_configured": notify.whatsapp_configured(),
            "whatsapp_provider": notify.whatsapp_provider(),
            "counts": {k: len(v) for k, v in lists_map.items()},
            "preview": notify.format_ideas_whatsapp(lists_map, scanned_at=p.get("scanned_at") or ""),
        }
    return notify.send_ideas_digest(lists_map, scanned_at=p.get("scanned_at") or "", force=force)


@app.post("/ideas/notify")
def ideas_notify(force: bool = False, dry_run: bool = False, key: str = "",
                 x_admin_key: Optional[str] = Header(None, alias="X-Admin-Key")):
    """Send (or preview with dry_run=true) the Top Tape Setups WhatsApp & Telegram digest."""
    _require_admin(x_admin_key or key)
    p = _state["payload"]
    if not p:
        return to_native({"sent": False, "reason": "no_scan"})
    return to_native(_notify_ideas_digest(p, force=bool(force), dry_run=bool(dry_run)))


def _start_morning_screen():
    """Start the day's 08:00 one-session screen (morning.py) if it is not built.

    It is no longer a page of its own: Early Opportunities reads its ranks.
    The /ideas/morning route that used to start it is gone, so the pre-market
    tick and the owner's Early Opportunities request start it instead. Cheap
    once built; before 08:00 and on closed days it does nothing."""
    try:
        import morning
        return morning.feed().get("status")
    except Exception as exc:
        print(f"[early] morning screen did not start ({type(exc).__name__})", flush=True)
        return None


@app.get("/ideas/early")
def early_opportunities(shown: bool = False, compact: bool = False, key: str = "",
                        x_admin_key: Optional[str] = Header(None, alias="X-Admin-Key")):
    """Daily watch levels plus time-stamped, confirmed intraday observations.
    The owner's alone: it needs the admin key (X-Admin-Key, or ?key=), and
    the Ideas page builds the card only on a device that holds one."""
    _require_admin(x_admin_key or key, message="Early Opportunities is for the owner: it needs the admin key.")
    _start_morning_screen()
    return to_native(early_ideas.desk.snapshot(shown=shown and not compact, compact=compact))


@app.get("/ideas/confluence")
def ideas_confluence(limit: int = 8, max_mcap_cr: Optional[float] = None):
    """
    Stocks where two or more Ideas desks agree today (e.g., Long Term + Money
    Flow, or a pick list confirmed by a live Select / Swing alert), plus a
    compact daily pulse across all eight lists. Never 500s.
    """
    p = _state["payload"]
    if not p:
        return to_native({"available": False, "rows": [], "pulse": None})
    try:
        cap_cr = float(max_mcap_cr) if (max_mcap_cr is not None and float(max_mcap_cr) > 0) else None
        live = []
        try:
            st = intraday.status() if intraday is not None else None
            if isinstance(st, dict):
                live = list(st.get("alerts_today") or []) + list(st.get("open_swing") or [])
        except Exception:
            live = []
        out = ideas_engine.confluence(p, live_alerts=live, limit=max(1, min(int(limit), 20)), max_mcap_cr=cap_cr)
        out = _idea_names(out, "rows")
        return to_native({**out, "disclaimer": DISCLAIMER})
    except Exception as e:
        return to_native({"available": False, "rows": [], "pulse": None,
                          "error": f"{type(e).__name__}: {str(e)[:200]}"})


# ---------------------------------------------------------------------------
# Idea tracker
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# Corporate announcements
# ---------------------------------------------------------------------------

@app.get("/announcements")
def announcements_feed(limit: int = 60, min_importance: str = "low",
                       symbol: str = "", category: str = ""):
    """
    Live BSE filing feed. Polls at most once every ANN_POLL_SECONDS, so this is
    safe to hit on every page load.
    """
    # Non-blocking: returns whatever is in memory now and refreshes behind it.
    try:
        ann.poll_if_stale()
    except Exception:
        pass
    return ann.feed(limit=limit, min_importance=min_importance,
                    symbol=symbol, category=category)


# Both of these make the server fetch from the exchanges for whoever asks,
# and `days` set how much: ?days=100000 was a request that never ended. No
# page calls either, so they need the admin key, and a week is the most one
# call may ask for.
ANN_ROUTE_MAX_DAYS = 7


@app.get("/announcements/refresh")
def announcements_refresh(days: int = 3, wait: bool = True, key: str = "",
                          x_admin_key: Optional[str] = Header(None, alias="X-Admin-Key")):
    """Force a poll. wait=true blocks until it finishes (useful for checking by
    hand); wait=false returns immediately and refreshes in the background."""
    _require_admin(x_admin_key or key)
    if wait:
        return ann.poll(days=max(1, min(int(days), ANN_ROUTE_MAX_DAYS)))
    return ann.poll_if_stale(seconds=0, background=True)


@app.get("/announcements/probe")
def announcements_probe(days: int = 2, key: str = "",
                        x_admin_key: Optional[str] = Header(None, alias="X-Admin-Key")):
    """Raw evidence for why the feed is empty: status, bytes, content type and
    the first slice of each response body. Read raw_head."""
    _require_admin(x_admin_key or key)
    return ann.probe(days=max(1, min(int(days), ANN_ROUTE_MAX_DAYS)))


@app.get("/announcements/diag")
def announcements_diag():
    return ann.diagnose()


@app.get("/tracker/list")
def tracker_list(status: str = "", limit: int = 400, source: str = "manual"):
    """source="manual" (default) is your tracker — only what you pressed Add on.
    source="auto" is the scanner's statistical record. source="" is both."""
    return tracker.listing(status=status, limit=max(1, min(limit, 1000)), source=source)


@app.post("/tracker/backfill")
def tracker_backfill(source: str = "auto", key: str = "",
                     x_admin_key: Optional[str] = Header(None, alias="X-Admin-Key")):
    """
    Record the ideas from the CURRENT scan, right now.

    Without this, a user whose scan results came from cache had to wait for a
    fresh multi-minute scan before a single idea was ever recorded, and the
    Tracker tab gave no clue that was the reason it looked empty.

    BUGFIX: this went through the AUTOTRACK gate, which has been off by default
    since 28 Aug 2026, so it recorded nothing and said so only as "added: 0".
    A deliberate press bypasses the gate. source=auto (the default) files them
    under the statistical record; source=manual files them as your own picks.

    Admin key only, like add, remove and update below: there is one ledger
    and it is the published track record, and no page calls these any more —
    left open, anybody could add, delete or re-mark the rows behind it.
    """
    _require_admin(x_admin_key or key)
    p = _state["payload"]
    if not p:
        raise HTTPException(404, "No scan available to record. Run a universe scan first.")
    source = "manual" if source == "manual" else "auto"
    res = _autotrack(p, source=source, force=True)
    return {**(res or {}), "scanned_at": p.get("scanned_at"), "recorded_as": source,
            "total_tracked": tracker.listing(source="")["count"]}


@app.get("/tracker/stats")
def tracker_stats(source: str = ""):
    """source="" is the whole ledger; "manual" is your own picks. The Tracker
    tab passes whichever list it is showing, so the headline numbers describe
    the rows underneath them instead of a different population."""
    return tracker.stats(source=source)


@app.post("/tracker/add")
def tracker_add(payload: dict = Body(...), key: str = "",
                x_admin_key: Optional[str] = Header(None, alias="X-Admin-Key")):
    """Add one idea by hand. The scan records everything automatically anyway;
    this is for names spotted outside the Ideas list."""
    _require_admin(x_admin_key or key)
    return tracker.add(payload, source="manual")


@app.post("/tracker/purge-auto")
def tracker_purge_auto(key: str = "",
                       x_admin_key: Optional[str] = Header(None, alias="X-Admin-Key")):
    """Delete every row the scanner recorded on its own.

    Needed once after 28 Aug 2026: automatic recording ran from the start, so
    an existing tracker already holds rows nobody asked for. Manual rows and
    anything promoted by a click are untouched."""
    _require_admin(x_admin_key or key, message="admin key required")
    return tracker.purge(source="auto")


@app.post("/tracker/remove")
def tracker_remove(id: str = "", key: str = "",
                   x_admin_key: Optional[str] = Header(None, alias="X-Admin-Key")):
    _require_admin(x_admin_key or key)
    if not id:
        raise HTTPException(400, "id is required")
    return tracker.remove(id)


# Marking reads price feeds, so it must not be possible to run two passes at
# once or to ask for a hundred symbols in one request and have the browser give
# up halfway. One at a time, small batches.
_marking = threading.Lock()


@app.post("/tracker/update")
def tracker_update(key: str = "", limit: int = 25, force: bool = False,
                   x_admin_key: Optional[str] = Header(None, alias="X-Admin-Key")):
    """
    Mark tracked ideas with their current prices.

    · Admin key again. It was dropped for a Refresh prices button that no
      page has any more; what was left was a public POST that re-marks the
      shared ledger and pulls price feeds for whoever asks. The daily marking
      is /cron/tick's job and needs no key. Still one pass at a time, in
      small batches.

    · force=true re-marks rows already marked today, which is the whole point
      of a manual refresh. Without it a call after the daily cron run
      returned "updated: 0" and looked like a no-op.
    """
    _require_admin(x_admin_key or key)
    if not _marking.acquire(blocking=False):
        raise HTTPException(409, "A marking pass is already running. Let it finish.")
    try:
        return tracker.update_all(limit=max(1, min(int(limit), 25)), force=bool(force))
    finally:
        _marking.release()


@app.get("/tracker/export.csv")
def tracker_export():
    return Response(content=tracker.export_csv(), media_type="text/csv",
                    headers={"Content-Disposition":
                             "attachment; filename=altaha-tracked-ideas.csv"})


def _horizon_slug(sel, horizon):
    """The file name's list: the list that answered (an old name resolves to
    the list that replaced it), else the name asked for, letters only."""
    name = str((sel or {}).get("list") or horizon or "ideas").lower()
    return "".join(ch for ch in name if ch.isalnum() or ch in "-_")[:20] or "ideas"


@app.get("/ideas/export.csv")
def ideas_export(horizon: str = "short", limit: int = 25,
                 min_tier: str = "moderate", include_thin: bool = False,
                 authorization: Optional[str] = Header(None)):
    _require_pro(authorization, "Exporting ideas")
    p = _state["payload"]
    if not p:
        raise HTTPException(404, "No scan yet.")
    try:
        # An old list's name (week, momentum, trade, position) resolves to the
        # list that replaced it; a name no list ever had is the caller's error.
        sel = ideas_engine.select(p, horizon=horizon, limit=max(1, min(limit, 25)),
                                  min_tier=min_tier, include_thin=bool(include_thin))
    except ValueError as e:
        raise HTTPException(400, str(e))
    cols = ["symbol", "name", "sector", "setup", "conviction", "conviction_band",
            "setup_fit", "composite", "technical", "fundamental", "f_score",
            "price", "horizon", "liquidity_tier", "avg_turnover_cr",
            "sector_state", "catalyst_category", "adverse_filing"]
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore")
    w.writeheader()
    # The 0..100 columns come from the v4 engine, which works in peer
    # percentiles and keeps full precision on purpose so ranking can separate
    # near-identical rows. A spreadsheet is not ranking anything, and a cell
    # reading 71.63358681820048 is unreadable, so the published copy is
    # rounded to the precision the number actually carries.
    def _cell(v):
        return round(v, 1) if isinstance(v, float) else v

    for r in sel["rows"]:
        # Flatten the two nested objects the CSV wants a column for; a
        # DictWriter would otherwise print the whole dict into one cell.
        row = {**r,
               "sector_state": (r.get("sector_outlook") or {}).get("state"),
               "catalyst_category": (r.get("catalyst") or {}).get("category")}
        w.writerow({k: _cell(row.get(k)) for k in cols})
    return Response(content=buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition":
                             f"attachment; filename=altaha-ideas-{_horizon_slug(sel, horizon)}.csv"})


@app.get("/patterns")
def chart_patterns(ticker: str, range: str = "1D", base_rates: bool = True):
    """
    Classical chart patterns for one symbol, with the geometry that defines
    each one, the price that confirms or kills it, and how often the same
    shape resolved in this stock's own history.

    Also returns the forward indicator mechanics: the close that would put RSI
    at 30/50/70, the price that flips Supertrend, how many sessions until a
    moving-average cross at an unchanged price. Those are solved from the
    indicator formulas with history held fixed — arithmetic, not forecasts.

    Patterns want daily bars. An intraday range is accepted but the shapes are
    correspondingly less meaningful, and the payload says which timeframe it
    measured so nobody has to guess.
    """
    key, cfg = _pick_range(range or "1D")
    if not cfg:
        raise HTTPException(400, f"range must be one of {', '.join(RANGES)}")

    base = ticker.strip().upper().replace(".NS", "").replace(".BO", "")
    if cfg["mode"] == "intraday":
        if dhan is None or not dhan.configured():
            raise HTTPException(503, "Intraday patterns need the Dhan data feed. "
                                     "Daily and weekly work without it.")
        try:
            df = dhan.intraday_ohlcv(base, interval=cfg["interval"], days=cfg["days"])
        except Exception:
            df = None
        if df is None or len(df) < 80:
            raise HTTPException(404, f"Not enough intraday history for {base} to read a pattern.")
    else:
        try:
            _sym, _t, hist = resolve(base)
        except NotFound:
            raise HTTPException(404, f"Couldn't find '{base}'.")
        except Exception:
            raise HTTPException(503, "The data provider is busy. Try again in a minute.")
        df = hist.tail(cfg["sessions"])
        if cfg.get("resample_w") and isinstance(df.index, pd.DatetimeIndex):
            df = _resample_weeks(df)

    try:
        out = pattern_engine.analyse(df, symbol=base,
                                     with_base_rates=bool(base_rates),
                                     timeframe=key)
    except Exception as e:
        raise HTTPException(500, f"Pattern analysis failed: {str(e)[:120]}")
    return to_native({**out, "range": key, "disclaimer_global": DISCLAIMER})


# ---------------------------------------------------------------------------
# Share cards
#
# No social crawler runs JavaScript. Twitterbot, facebookexternalhit and
# WhatsApp fetch the URL, read the <meta> tags out of the raw HTML and leave —
# so a single-page app served as one static index.html can only ever advertise
# one image, however cleverly the page rewrites its own head afterwards.
#
# /share/SYMBOL is the answer: a small server-rendered document carrying the
# tags for that one stock, which forwards a human straight on to the app. That
# is the link to paste into a post.
# ---------------------------------------------------------------------------

# The deep-link parameters the FRONTEND actually parses, not ones invented
# here. index.html reads ?q=SYMBOL to fill the search box and run the
# analysis, and ?go=TAB to open a tab on arrival. Sending ?ticker= instead —
# which is what this shipped with — produced a share link whose card previewed
# correctly and whose click-through landed on an empty homepage: the crawler
# was happy and the human was not.
SHARE_QUERY_PARAM = "q"
SHARE_TAB_PARAM = "go"

SITE_URL = os.environ.get("SITE_URL", "https://altahascreener.in").rstrip("/")
API_URL = os.environ.get("API_URL", "https://taha-project.onrender.com").rstrip("/")

# The host a shared link is allowed to show.
#
# The API runs on Render, and until now every card URL and every share link
# handed out read https://taha-project.onrender.com/... A link is the first
# thing anybody sees of this product, and a free-tier PaaS hostname in it says
# "someone's weekend project" before the card has finished loading. It is also
# an operational lock-in: every link ever posted breaks the day the API moves.
#
# vercel.json now proxies /share/* and /og/* from the site's own domain
# straight through to the API, so the same documents are reachable at
# SHARE_ORIGIN and that is the only host that appears in public. Set
# SHARE_ORIGIN explicitly once a custom domain is in place; nothing else has
# to change.
SHARE_ORIGIN = os.environ.get("SHARE_ORIGIN", SITE_URL).rstrip("/")

_PNG_HEADERS = {"Cache-Control": "public, max-age=3600, s-maxage=86400"}


@app.get("/og/stock.png")
def og_stock(ticker: str):
    """The share card for one stock: scores and the archetype.

    Deliberately carries no entry, stop or target. Those are on the site next
    to their own ledger; on a public image they would be a recommendation."""
    if not ticker or len(ticker) > 20:
        raise HTTPException(400, "Provide a valid ticker symbol.")
    sym = ticker.strip().upper()
    try:
        png = og_cards.cached(f"stock:{sym}", lambda: og_cards.stock_card(analyze(sym)))
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(500, f"Could not render the card: {str(e)[:100]}")
    return Response(content=png, media_type="image/png", headers=_PNG_HEADERS)


@app.get("/og/record.png")
def og_record():
    """The track-record card — the one claim here nobody else publishes."""
    try:
        png = og_cards.cached("record", lambda: og_cards.record_card(_record_summary()))
    except Exception as e:
        raise HTTPException(500, f"Could not render the card: {str(e)[:100]}")
    return Response(content=png, media_type="image/png", headers=_PNG_HEADERS)


@app.get("/share/record")
def share_record():
    try:
        st = _record_summary()
    except Exception:
        st = {}
    desc = (f"{st.get('calls') or 0} ideas, each recorded the day it was generated, "
            "winners and losers.")
    if st.get("up_since_pct") is not None:
        desc += (f" {st['up_since_pct']:g}% are above the price they were called at, "
                 f"average return {st['avg_since_pct']:+.2f}% with nothing done after.")
    if st.get("avg_vs_index_pct") is not None:
        desc += f" That is {st['avg_vs_index_pct']:+.2f}% against the index over the same days."
    return Response(content=og_cards.share_page(
        "Does the Altaha engine work?", desc,
        f"{SHARE_ORIGIN}/og/record.png", f"{SITE_URL}/?go=calls"),
        media_type="text/html")


# ---------------------------------------------------------------------------
# The rest of the cards
#
# Every card the site shows can be published, because a screener that only
# publishes its good days is advertising rather than analysis. A chart, an
# idea with its ledger, a tracked position marked to market — winners and
# losers render identically and neither is easier to post than the other.
# ---------------------------------------------------------------------------


def _og_frame(base: str, raw: str):
    """
    Candles for a card, at the requested timeframe.

    Differs from /chart in one way that matters: a card must never fail. An
    intraday range with no Dhan feed behind it silently becomes the daily
    chart rather than a 503, because the alternative is a broken image in
    somebody's timeline — and a daily chart is a truthful answer to "show me
    this stock", just not the one that was asked for.
    """
    key, cfg = _pick_range(raw or "1D", fallback="1D")

    if cfg["mode"] == "intraday" and dhan is not None and dhan.configured():
        try:
            df = dhan.intraday_ohlcv(base, interval=cfg["interval"], days=cfg["days"])
        except Exception:
            df = None
        if df is not None and len(df) >= 40:
            if cfg.get("resample") and isinstance(df.index, pd.DatetimeIndex):
                df = _resample_hours(df, cfg["resample"])
            return key, cfg["label"], df

    if cfg["mode"] == "intraday":
        key, cfg = "1D", RANGES["1D"]

    try:
        _sym, _t, hist = resolve(base)
    except NotFound:
        raise HTTPException(404, f"Couldn't find '{base}'.")
    except Exception:
        raise HTTPException(503, "The data provider is busy. Try again in a minute.")
    df = hist.tail(cfg["sessions"])
    if cfg.get("resample_w") and isinstance(df.index, pd.DatetimeIndex):
        df = _resample_weeks(df)
    return key, cfg["label"], df


def _chart_card_payload(base: str, raw_range: str):
    from engine import ema

    key, label, df = _og_frame(base, raw_range)
    if df is None or len(df) < 20:
        raise HTTPException(404, f"Not enough price history for {base}.")

    close = df["Close"]
    e20, e50 = ema(close, 20), ema(close, 50)
    candles, ema20, ema50 = [], [], []
    for i in df.index:
        try:
            candles.append([
                int(pd.Timestamp(i).timestamp()) if isinstance(df.index, pd.DatetimeIndex) else None,
                float(df.at[i, "Open"]), float(df.at[i, "High"]),
                float(df.at[i, "Low"]), float(df.at[i, "Close"]),
                float(df.at[i, "Volume"]) if "Volume" in df.columns
                and not pd.isna(df.at[i, "Volume"]) else 0.0,
            ])
        except Exception:
            continue
        v20, v50 = e20.get(i), e50.get(i)
        ema20.append(None if pd.isna(v20) else float(v20))
        ema50.append(None if pd.isna(v50) else float(v50))

    if not candles:
        raise HTTPException(404, f"Chart data could not be assembled for {base}.")

    # The strongest shape on this timeframe, if there is one. A card with no
    # pattern on it is published as readily as one with a pattern, and says so.
    shape = None
    try:
        out = pattern_engine.analyse(df, symbol=base, with_base_rates=False, timeframe=key)
        rows = (out or {}).get("patterns") or []
        if rows:
            top = rows[0]
            shape = {"name": top.get("name"), "status": top.get("status"),
                     "direction": top.get("direction"), "confidence": top.get("confidence"),
                     "points": top.get("points") or []}
    except Exception:
        shape = None

    # The company name, from the same NSE list the scan uses (cached for a
    # day). A card headed "RELIANCE" instead of "Reliance Industries Limited"
    # is not wrong, only worse, so this never raises.
    name = base
    try:
        for r in scanner.universe_with_names() or []:
            if str(r.get("s") or "").upper() == base:
                name = r.get("n") or base
                break
    except Exception:
        pass

    first, last = candles[0][4], candles[-1][4]
    return {
        "symbol": base, "name": name, "timeframe": label,
        "candles": candles, "ema20": ema20, "ema50": ema50,
        "last": round(last, 2),
        "change_pct": round(100 * (last - first) / first, 2) if first else None,
        "shape": shape,
        "range_key": key,
    }


@app.get("/og/chart.png")
def og_chart(ticker: str, range: str = "1D"):
    """The price chart with the detected shape drawn on it.

    Carries the candles and the geometry — never the trigger or the measured
    move, which are forecasts and stay on the site beside their base rate."""
    if not ticker or len(ticker) > 20:
        raise HTTPException(400, "Provide a valid ticker symbol.")
    sym = ticker.strip().upper().replace(".NS", "").replace(".BO", "")
    rng = (range or "1D").strip()[:4]
    try:
        png = og_cards.cached(f"chart:{sym}:{rng}",
                              lambda: og_cards.chart_card(_chart_card_payload(sym, rng)))
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(500, f"Could not render the card: {str(e)[:100]}")
    return Response(content=png, media_type="image/png", headers=_PNG_HEADERS)


def _idea_row(sym: str, horizon: str):
    """The idea row for one symbol, or None if it is not on the current list."""
    p = _state["payload"]
    if not p:
        return None
    try:
        out = ideas_engine.select(p, horizon=horizon, limit=25, include_thin=True)
    except Exception:
        return None
    for row in (out or {}).get("rows") or []:
        if str(row.get("symbol") or "").upper() == sym:
            return row
    return None


@app.get("/og/idea.png")
def og_idea(ticker: str, horizon: str = "short"):
    """An idea with the seven weighted inputs that add up to its conviction."""
    if not ticker or len(ticker) > 20:
        raise HTTPException(400, "Provide a valid ticker symbol.")
    sym = ticker.strip().upper().replace(".NS", "").replace(".BO", "")
    h = (horizon or "short").strip().lower()[:10]

    def build():
        row = _idea_row(sym, h)
        # Not on today's list — the stock still has a scorecard, and a card
        # that renders the wrong thing beats a link that previews as a grey box.
        return og_cards.idea_card(row) if row else og_cards.stock_card(analyze(sym))

    try:
        png = og_cards.cached(f"idea:{sym}:{h}", build)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(500, f"Could not render the card: {str(e)[:100]}")
    return Response(content=png, media_type="image/png", headers=_PNG_HEADERS)


def _tracked_row(sym: str):
    for row in (tracker.listing(source="", limit=800) or {}).get("rows") or []:
        if str(row.get("symbol") or "").upper() == sym:
            return row
    return None


@app.get("/og/holding.png")
def og_holding(ticker: str):
    """A tracked idea marked to market — return, alpha, days held."""
    if not ticker or len(ticker) > 20:
        raise HTTPException(400, "Provide a valid ticker symbol.")
    sym = ticker.strip().upper().replace(".NS", "").replace(".BO", "")

    def build():
        row = _tracked_row(sym)
        if not row:
            raise HTTPException(404, f"{sym} is not in the tracker.")
        return og_cards.holding_card(row)

    try:
        png = og_cards.cached(f"holding:{sym}", build)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(500, f"Could not render the card: {str(e)[:100]}")
    return Response(content=png, media_type="image/png", headers=_PNG_HEADERS)


@app.get("/share/chart/{ticker}")
def share_chart(ticker: str, range: str = "1D"):
    if not ticker or len(ticker) > 20:
        raise HTTPException(400, "Provide a valid ticker symbol.")
    sym = ticker.strip().upper().replace(".NS", "").replace(".BO", "")
    rng = (range or "1D").strip()[:4]
    shape, label, name = None, "1 day", sym
    try:
        payload = _chart_card_payload(sym, rng)
        shape, label, name = payload["shape"], payload["timeframe"], payload["name"]
    except Exception:
        pass
    if shape:
        desc = (f"{name} on the {label} chart: {shape['name']}, {shape['status']}, "
                f"{shape['confidence']} shape match. Every check behind that reading, "
                "and how the same shape resolved here before, opens on the site.")
    else:
        desc = (f"{name} on the {label} chart. No textbook pattern right now, which is "
                "the usual answer. A detector that always finds one has stopped "
                "detecting.")
    return Response(content=og_cards.share_page(
        f"{name} ({sym}) | {label} chart", desc,
        f"{SHARE_ORIGIN}/og/chart.png?ticker={sym}&range={rng}",
        f"{SITE_URL}/?q={sym}&go=charts&range={rng}"),
        media_type="text/html")


def _list_label(horizon):
    """What the page calls the list a horizon opens. An old list's name opens
    the list that replaced it, so a week link reads "Swing / This month"."""
    try:
        import leaders as _leaders
        key = _leaders.resolve(horizon)
        if key:
            return _leaders.LISTS[key]["label"]
    except Exception:
        pass
    return f"{horizon}-term"


@app.get("/share/idea/{ticker}")
def share_idea(ticker: str, horizon: str = "short"):
    if not ticker or len(ticker) > 20:
        raise HTTPException(400, "Provide a valid ticker symbol.")
    sym = ticker.strip().upper().replace(".NS", "").replace(".BO", "")
    h = (horizon or "short").strip().lower()[:10]
    row = _idea_row(sym, h)
    label = _list_label(h)
    if row:
        name = row.get("name") or sym
        desc = (f"{name} scores {row.get('conviction')}/100 conviction on the "
                f"{label} list: {row.get('setup') or 'no archetype'}, typical hold "
                f"{row.get('horizon') or '—'}. The weighted inputs that add up "
                "to that number are published beside it.")
    else:
        name, desc = sym, (f"{sym} is not on the current {label} list. The scorecard "
                           "and the arithmetic behind it are on the site.")
    return Response(content=og_cards.share_page(
        f"{name} ({sym}) | conviction {row.get('conviction') if row else '—'}/100",
        desc,
        f"{SHARE_ORIGIN}/og/idea.png?ticker={sym}&horizon={h}",
        # The Ideas home page. (It was ?go=ideas, the Stock picks page, which
        # was removed; links already shared with that still open Ideas.)
        f"{SITE_URL}/?q={sym}&go=ideahub"),
        media_type="text/html")


@app.get("/share/holding/{ticker}")
def share_holding(ticker: str):
    if not ticker or len(ticker) > 20:
        raise HTTPException(400, "Provide a valid ticker symbol.")
    sym = ticker.strip().upper().replace(".NS", "").replace(".BO", "")
    row = _tracked_row(sym)
    if not row:
        raise HTTPException(404, f"{sym} is not in the tracker.")
    name = row.get("name") or sym

    def pct(v):
        return "—" if v is None else f"{float(v):+.2f}%".replace("+-", "-")

    desc = (f"{name}, recorded on {row.get('added_on')} and marked to market since: "
            f"{pct(row.get('return_pct'))} against {pct(row.get('bench_return_pct'))} "
            f"for the index, {pct(row.get('alpha_pct'))} alpha over "
            f"{row.get('days_held') or 0} days. Logged in advance, winners and losers "
            "alike.")
    return Response(content=og_cards.share_page(
        f"{name} ({sym}) | {pct(row.get('return_pct'))} since the idea was recorded",
        desc,
        f"{SHARE_ORIGIN}/og/holding.png?ticker={sym}",
        f"{SITE_URL}/?go=calls"),
        media_type="text/html")


def _results_for_card(ticker):
    """The /results payload for a card, or a 404 when there is nothing to draw."""
    if not ticker or len(ticker) > 20:
        raise HTTPException(400, "Provide a valid ticker symbol.")
    r = results(ticker)
    if not r or not r.get("available"):
        raise HTTPException(404, (r or {}).get("message") or "No results for this stock.")
    return r


@app.get("/og/results.png")
def og_results(ticker: str, period: str = ""):
    """
    One quarter's results as a picture: profit, revenue, margin and the same
    quarter a year earlier, as filed.

    `period` is not read. The page puts the quarter in the URL so that a new
    quarter is a new address: X and the CDN in front of /og/ both cache an
    image by its URL, and without it the card shared the evening results land
    would be the one rendered that morning.
    """
    r = _results_for_card(ticker)
    key = "results:%s:%s:%s:%s:%s" % (r.get("symbol"), r.get("quarter"), r.get("pat_cr"),
                                     r.get("revenue_cr"), r.get("filed_at"))
    try:
        png = og_cards.cached(key, lambda: og_cards.results_card(r))
    except Exception as e:
        raise HTTPException(500, f"Could not render the card: {str(e)[:100]}")
    return Response(content=png, media_type="image/png", headers=_PNG_HEADERS)


@app.get("/share/results/{ticker}")
def share_results(ticker: str, period: str = ""):
    r = _results_for_card(ticker)
    sym = str(r.get("symbol") or ticker).upper().replace(".NS", "").replace(".BO", "")
    name = r.get("name") or sym
    quarter = r.get("quarter") or "Latest"

    def cr(v):
        return "—" if v is None else f"₹{float(v):,.2f} Cr"

    def pct(v):
        return "" if v is None else f" ({float(v):+.1f}% YoY)".replace("+-", "-")

    pat = r.get("pat_cr")
    desc = (f"{'Net loss' if pat is not None and pat < 0 else 'Profit after tax'} "
            f"{cr(abs(pat) if pat is not None else None)}{pct(r.get('pat_yoy_pct'))}. "
            f"Revenue {cr(r.get('revenue_cr'))}{pct(r.get('revenue_yoy_pct'))}.")
    if r.get("filed_at"):
        desc += f" As filed with NSE on {str(r['filed_at'])[:11]}."
    tag = str(quarter).replace(" ", "-")
    return Response(content=og_cards.share_page(
        f"{name} ({sym}) | {quarter} results", desc,
        f"{SHARE_ORIGIN}/og/results.png?ticker={sym}&period={tag}",
        f"{SITE_URL}/?go=results&q={sym}"),
        media_type="text/html")


def _concall_for_card(ticker, period=""):
    """The call a concall card draws, or a 404 when no brief has been written."""
    if not ticker or len(ticker) > 20:
        raise HTTPException(400, "Provide a valid ticker symbol.")
    sym = ticker.strip().upper().replace(".NS", "").replace(".BO", "")
    call = None
    if concall_source is not None:
        try:
            call = concall_source.for_card(sym, (period or "")[:12])
        except Exception:
            call = None
    if not call:
        raise HTTPException(404, f"No written summary of an earnings call is on file for {sym}.")
    return call


@app.get("/og/concall.png")
def og_concall(ticker: str, period: str = ""):
    """
    One earnings call as a picture: the company, the quarter, the brief's
    headline and as much of its summary as fits.

    Drawn from the ledger only. A card is fetched by crawlers, and a crawler
    never starts a transcript read or a model call: a call with no brief on
    file is a 404, and the page offers no share button for one.

    `period` picks the quarter, and is in the address for the reason it is on
    a results card: a new quarter's call is a new URL, so the picture X and
    the CDN cached for the last one is never shown for this one.
    """
    call = _concall_for_card(ticker, period)
    brief = call.get("brief") or {}
    key = "concall:%s:%s" % (call.get("pdf"), brief.get("written_at"))
    try:
        png = og_cards.cached(key, lambda: og_cards.concall_card(call))
    except Exception as e:
        raise HTTPException(500, f"Could not render the card: {str(e)[:100]}")
    return Response(content=png, media_type="image/png", headers=_PNG_HEADERS)


@app.get("/share/concall/{ticker}")
def share_concall(ticker: str, period: str = ""):
    call = _concall_for_card(ticker, period)
    sym, brief = call["symbol"], call.get("brief") or {}
    name = call.get("company") or sym
    quarter = call.get("quarter") or ""
    title = f"{name} | {quarter + ' ' if quarter else ''}earnings call"
    if brief.get("headline"):
        title += f": {brief['headline']}"
    desc = (brief.get("summary") or "").strip()
    if len(desc) > 300:
        desc = desc[:297].rsplit(" ", 1)[0].rstrip(" ,;:") + "…"
    # A symbol can carry an ampersand (M&M), which would end the parameter.
    from urllib.parse import quote as _q
    tag = concall_source.quarter_slug(quarter)
    return Response(content=og_cards.share_page(
        title, desc,
        f"{SHARE_ORIGIN}/og/concall.png?ticker={_q(sym, safe='')}"
        + (f"&period={tag}" if tag else ""),
        f"{SITE_URL}/?go=concalls&q={_q(sym, safe='')}"),
        media_type="text/html")


def _order_for_card(ticker, id=""):
    """The order a WOW card draws, or a 404 when there is none it may draw."""
    if not ticker or len(ticker) > 20:
        raise HTTPException(400, "Provide a valid ticker symbol.")
    sym = ticker.strip().upper().replace(".NS", "").replace(".BO", "")
    row = None
    if wow_orders is not None:
        try:
            row = wow_orders.for_card(sym, (id or "")[:24])
        except Exception:
            row = None
    if not row:
        raise HTTPException(404, f"No order with a disclosed value is on file for {sym}.")
    return row


@app.get("/og/wow.png")
def og_wow(ticker: str, id: str = ""):
    """
    One order win as a picture: its size against the company's market cap,
    the order as a sentence from the filing, and the figures behind the
    percentage.

    Drawn from the list in memory and the ledger only, so a crawler never
    sends this service to the exchange. Only a firm order with a value the
    filing labels as the order's is drawn: a lowest bid, a memorandum and an
    unlabelled figure are a 404, and the page offers no share button for them.
    `id` names the order, so two orders of one company are two addresses.
    """
    row = _order_for_card(ticker, id)
    key = "wow:%s:%s:%s:%s" % (row.get("key"), row.get("value_cr"),
                               row.get("pct_of_market_cap"), row.get("customer"))
    try:
        png = og_cards.cached(key, lambda: og_cards.wow_card(
            row, wow_orders.WOW_MIN_PCT))
    except Exception as e:
        raise HTTPException(500, f"Could not render the card: {str(e)[:100]}")
    return Response(content=png, media_type="image/png", headers=_PNG_HEADERS)


@app.get("/share/wow/{ticker}")
def share_wow(ticker: str, id: str = ""):
    from urllib.parse import quote as _q
    row = _order_for_card(ticker, id)
    sym, name = row["symbol"], row.get("company") or row["symbol"]
    pct = og_cards._pct_of(row["pct_of_market_cap"])
    title = f"{name}: {og_cards.order_sentence(row)}"
    desc = (f"That is {pct} of the company's market cap of "
            f"{og_cards._rupee_cr(row.get('market_cap_cr'))}")
    if row.get("months_of_sales") is not None:
        desc += (f", and {og_cards._sales_span(row['months_of_sales'])} of "
                 f"{(str(row.get('sales_year')) + ' ') if row.get('sales_year') else 'a year of '}sales")
    desc += ". Read from the filing the company made with the exchange."
    key = row.get("key") or ""
    tail = f"&id={key}" if key else ""
    return Response(content=og_cards.share_page(
        title, desc,
        f"{SHARE_ORIGIN}/og/wow.png?ticker={_q(sym, safe='')}{tail}",
        f"{SITE_URL}/?go=wow&q={_q(sym, safe='')}{tail}"),
        media_type="text/html")


@app.get("/wow-order")
def wow_order_one(ticker: str, id: str = ""):
    """
    One order by name, for a shared link that is older than the week the page
    lists. The same row /wow-orders gives, from the ledger; nothing is fetched.
    """
    try:
        return to_native({"available": True, "row": _order_for_card(ticker, id),
                          "threshold_pct": wow_orders.WOW_MIN_PCT})
    except HTTPException as e:
        if e.status_code == 404:
            return {"available": False, "message": e.detail}
        raise


# ---------------------------------------------------------------------------
# A Stock Battle, shared
#
# Market › Stock Battle puts two NSE stocks head to head; this is that
# showdown as a card and as a link. The rounds are decided in og.py by the
# same rules the page uses in the browser (og.battle_rounds says why there are
# two copies and what keeps them the same), from the same /analyze payloads.
#
# The order of the two symbols is part of the address: corner A is on the
# left of the page and of the card. The click-through opens the battle itself
# with both corners filled (battle.js reads ?a= and ?b=).
# ---------------------------------------------------------------------------

def _battle_pair(a: str, b: str):
    """The two symbols of a battle, cleaned, or a 400."""
    import re as _re

    def one(raw):
        s = _re.sub(r"\.(NS|BO)$", "", str(raw or "").strip().upper())
        if not s or len(s) > 20 or _re.search(r"[^A-Z0-9&_-]", s):
            raise HTTPException(400, "Provide two valid NSE symbols.")
        return s

    sa, sb = one(a), one(b)
    if sa == sb:
        raise HTTPException(400, f"{sa} cannot battle itself. Pick two different stocks.")
    return sa, sb


def _battle_payloads(sa: str, sb: str):
    # '.NS', as the page asks for them: the arena scores the NSE listing.
    return analyze(sa + ".NS"), analyze(sb + ".NS")


@app.get("/og/battle.png")
def og_battle(a: str, b: str):
    """Two stocks, round by round: each one's Altaha Score, the tally, and
    every round with both figures. Scores and reported ratios only."""
    sa, sb = _battle_pair(a, b)
    site = SITE_URL.split("://", 1)[-1]

    def build():
        pa, pb = _battle_payloads(sa, sb)
        return og_cards.battle_card(pa, pb, sa, sb, site)

    try:
        png = og_cards.cached(f"battle:{sa}:{sb}", build)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(500, f"Could not render the card: {str(e)[:100]}")
    return Response(content=png, media_type="image/png", headers=_PNG_HEADERS)


@app.get("/share/battle/{a}/{b}")
def share_battle(a: str, b: str):
    from urllib.parse import quote as _q
    sa, sb = _battle_pair(a, b)
    try:
        pa, pb = _battle_payloads(sa, sb)
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(404, f"Couldn't analyse {sa} and {sb}.")
    A, B = og_cards.battle_read(pa, sa), og_cards.battle_read(pb, sb)
    res = og_cards.battle_rounds(A, B)
    if res["champ"] == "tie":
        head = f"level at {res['winsA']}–{res['winsB']}"
    else:
        won = A if res["champ"] == "a" else B
        head = (f"{won['sym']} wins {max(res['winsA'], res['winsB'])}–"
                f"{min(res['winsA'], res['winsB'])}")
    figures = "; ".join(f"{r['label']} {r['aTxt']} vs {r['bTxt']}"
                        for r in res["rounds"] if not r["info"])
    desc = og_cards.battle_verdict(A, B, res)
    if figures:
        desc += f" {sa} vs {sb}: {figures}."
    if len(desc) > 300:
        desc = desc[:299].rsplit(" ", 1)[0].rstrip(" ,;:") + "…"
    qa, qb = _q(sa, safe=""), _q(sb, safe="")
    return Response(content=og_cards.share_page(
        f"{sa} vs {sb}: {head} | Altaha Stock Battle", desc,
        f"{SHARE_ORIGIN}/og/battle.png?a={qa}&b={qb}",
        f"{SITE_URL}/?go=battle&a={qa}&b={qb}"),
        media_type="text/html")


@app.get("/share/{ticker}")
def share_stock(ticker: str):
    if not ticker or len(ticker) > 20:
        raise HTTPException(400, "Provide a valid ticker symbol.")
    sym = ticker.strip().upper().replace(".NS", "").replace(".BO", "")
    try:
        payload = analyze(sym)
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(404, f"Couldn't analyse '{sym}'.")
    _s, name, comp, label, tech, fund, _f, setup = og_cards._read(payload)
    score = "—" if comp is None else str(int(round(comp)))
    desc = (f"{name} scores {score}/100"
            + (f" ({label.lower()})" if label else "")
            + (f". Technical {int(tech)}, fundamental {int(fund)}."
               if tech is not None and fund is not None else ".")
            + (f" Setup: {setup}." if setup else "")
            + " Every number opens into the arithmetic behind it.")
    return Response(content=og_cards.share_page(
        f"{name} ({sym}) | Altaha Screener", desc,
        f"{SHARE_ORIGIN}/og/stock.png?ticker={sym}", f"{SITE_URL}/?q={sym}"),
        media_type="text/html")


# ---------------------------------------------------------------------------
# Company pages: one address per company, for someone arriving from a search
#
# /stock-RELIANCE, /sector-technology, /stocks and /sitemap.xml on the site's
# own domain are proxied here by frontend/vercel.json. company_pages.py has the whole
# argument; three things matter at this end.
#
# Nothing below leaves the machine for data. The rows are the query
# screener's snapshot and the stored quarterly results, so a crawler asking
# for every company costs lookups, not trips to an exchange.
#
# An empty snapshot is a 503, never a 404. "We have no such company" and "the
# tables are not loaded yet" look the same from here, and telling a search
# engine the first when the second is true removes every page it had indexed.
#
# The page without its template is sent no-store. It is a stopgap for the
# minute stock.html cannot be read, and a cached stopgap outlives the minute.
# ---------------------------------------------------------------------------

_PAGE_HEADERS = {"Cache-Control": "public, max-age=300, s-maxage=3600, "
                                  "stale-while-revalidate=86400"}
_PAGE_MISS_HEADERS = {"Cache-Control": "public, max-age=60, s-maxage=300",
                      "X-Robots-Tag": "noindex"}
_PAGE_WAIT_HEADERS = {"Cache-Control": "no-store", "Retry-After": "300"}
# HEAD as well as GET. FastAPI's @app.get answers HEAD with 405, and for a
# public page that is what link checkers and some crawlers ask first.
_PAGE_METHODS = ["GET", "HEAD"]


def _company_rows():
    """The screener's snapshot rows, or [] when they cannot be read."""
    if fundamentals_query is None:
        return []
    try:
        rows, _built = fundamentals_query.snapshot()
        return rows or []
    except Exception:
        return []


def _company_quarters(sym):
    if fundamentals_store is None:
        return []
    try:
        return fundamentals_store.rows("income", symbol=sym, freq="quarterly", limit=48)
    except Exception:
        return []


def _company_score(sym):
    """The scan's own score for a company in its cohort; None for the rest.
    Never scored on request here: a crawler must not start two thousand."""
    try:
        s = ((_cached_v4(sym) or {}).get("position") or {}).get("final_score")
        return float(s) if s is not None else None
    except Exception:
        return None


def _company_filed():
    """{symbol: the day its newest results were filed}, for the sitemap's
    <lastmod>. Empty when the store cannot be read: no date, never a made-up one."""
    if fundamentals_store is None:
        return {}
    try:
        return fundamentals_store.latest_filed()
    except Exception:
        return {}


def _pages_off():
    return Response(content="Company pages are unavailable.", status_code=503,
                    media_type="text/plain", headers=_PAGE_WAIT_HEADERS)


@app.api_route("/pages/company/{symbol}", methods=_PAGE_METHODS)
def company_page(symbol: str):
    """One company, as a page a search engine can read. See company_pages.py."""
    if company_pages is None:
        return _pages_off()
    rows = _company_rows()
    if not rows:
        return _pages_off()
    sym = company_pages.clean_symbol(symbol)
    row = company_pages.index(rows).get(sym) if sym else None
    if not row:
        return Response(content=company_pages.render_missing(symbol, SITE_URL, API_URL),
                        status_code=404, media_type="text/html", headers=_PAGE_MISS_HEADERS)
    quarters, score = _company_quarters(sym), _company_score(sym)
    template = company_pages.template(SITE_URL)
    if not template:
        return Response(content=company_pages.render_plain(row, rows, SITE_URL, API_URL,
                                                           quarters, score),
                        media_type="text/html", headers={"Cache-Control": "no-store"})
    return Response(content=company_pages.render_company(template, row, rows, SITE_URL,
                                                         quarters, score),
                    media_type="text/html", headers=_PAGE_HEADERS)


@app.api_route("/pages/stocks", methods=_PAGE_METHODS)
def company_directory():
    """Every company, A to Z, each linked to its page."""
    if company_pages is None:
        return _pages_off()
    rows = _company_rows()
    return Response(content=company_pages.render_directory(rows, SITE_URL, API_URL),
                    media_type="text/html",
                    headers=_PAGE_HEADERS if rows else {"Cache-Control": "no-store"})


@app.api_route("/pages/sector/{slug}", methods=_PAGE_METHODS)
def sector_page(slug: str):
    """One sector's companies, largest first, each linked to its page. The
    same rule as a company: no rows is a 503, and only a sector that is not
    one is a 404."""
    if company_pages is None:
        return _pages_off()
    rows = _company_rows()
    if not rows:
        return _pages_off()
    page = company_pages.render_sector(rows, slug, SITE_URL, API_URL)
    if page is None:
        return Response(content=company_pages.render_no_sector(SITE_URL, API_URL),
                        status_code=404, media_type="text/html", headers=_PAGE_MISS_HEADERS)
    return Response(content=page, media_type="text/html", headers=_PAGE_HEADERS)


@app.api_route("/sitemap.xml", methods=_PAGE_METHODS)
def sitemap_xml():
    """The site's pages, the sectors and one line per company. An empty
    snapshot is a 503: a sitemap that suddenly lists seven addresses reads as
    two thousand pages having been taken down."""
    if company_pages is None:
        return _pages_off()
    rows = _company_rows()
    if not rows:
        return _pages_off()
    return Response(content=company_pages.sitemap(rows, SITE_URL, _company_filed()),
                    media_type="application/xml",
                    headers={"Cache-Control": "public, max-age=3600, s-maxage=21600"})


@app.get("/score-history")
def score_history(ticker: str, limit: int = 400):
    """
    How this stock's own score has moved.

    Every universe scan banks a point-in-time snapshot of what the engine
    believed that day. Financial history is everywhere; a screener's own score
    history is not, and it is the natural extension of showing the working —
    it lets a reader see not just what the engine thinks but when it changed
    its mind.

    The record only goes back as far as the scans do, so a fresh deployment
    answers honestly with an empty series rather than inventing one.
    """
    if pit_store is None:
        return {"available": False, "message": "The point-in-time store is not available."}
    if not ticker or len(ticker) > 20:
        raise HTTPException(400, "Provide a valid ticker symbol.")
    sym = ticker.strip().upper().replace(".NS", "").replace(".BO", "")
    try:
        hist = pit_store.score_history(sym, limit=max(2, min(limit, 2000)))
        change = pit_store.score_change(sym, "composite")
    except Exception as e:
        raise HTTPException(503, f"Point-in-time store unavailable: {str(e)[:100]}")

    rows = hist.get("rows") or []
    if not rows:
        return {"available": False, "symbol": sym, "rows": [],
                "message": ("No scan has recorded this symbol yet. The history builds "
                            "one universe scan at a time. It cannot be backfilled, "
                            "because a score computed today is not what the engine "
                            "believed in March.")}
    return {"available": True, "symbol": sym, **hist, "change": change,
            "note": ("Each row is what the engine believed on that date, written at "
                     "the time and never rewritten. A gap in the dates is a day no "
                     "universe scan ran.")}


@app.get("/pit/coverage")
def pit_coverage():
    """
    How much point-in-time data has actually been banked, and if none, why.

    Answers 200 even when the store is broken. This endpoint exists to explain
    a failure; returning 503 with a bare sqlite string ("unable to open
    database file") told nobody whether DATA_DIR was unset, the directory was
    missing, or the disk was read-only — which is exactly the question being
    asked.
    """
    if pit_store is None:
        return {"available": False,
                "reason": "pit_store failed to import, so the store records nothing."}
    return {"available": True, **pit_store.coverage_report()}


# ---------------------------------------------------------------------------
# The measurement stack
#
# A scoring engine that has never been scored is the one place this project's
# claim to show its working did not hold. These endpoints close that: what was
# believed, what happened next, and what the difference says about each factor.
# ---------------------------------------------------------------------------


@app.get("/pit/label")
def pit_label(limit_symbols: int = 0):
    """
    Attach forward returns to everything banked whose horizon has elapsed.

    Idempotent and safe to call repeatedly — it fills what is missing and
    leaves the rest. Normally driven by /cron/tick; exposed so it can be run
    by hand after a backfill.
    """
    if fwd_labels is None:
        raise HTTPException(503, "The labelling job is unavailable.")
    return fwd_labels.run(limit_symbols=limit_symbols or None)


@app.get("/pit/ic")
def pit_ic(horizon: int = 21, factor: Optional[str] = None,
           min_cross_section: int = 25):
    """
    The information coefficient: does a factor predict anything?

    On each date, rank every stock by the factor and by what it then did
    relative to the index, and correlate the two. A real, professionally
    traded equity factor runs 0.03 to 0.05 — right about 52% of the time. That
    is not a weak result, it is what this looks like when it works; the money
    comes from breadth, not from being right about any one name.

    Returns nothing rather than a number when the sample is too thin. An
    average built from three overlapping fortnights would be quoted forever
    and caveated once.
    """
    if factor_lab is None or pit_store is None:
        raise HTTPException(503, "The Factor Lab is unavailable.")
    h = max(1, min(int(horizon), 500))
    m = max(5, min(int(min_cross_section), 500))
    if factor:
        return factor_lab.evaluate(factor.strip()[:60], h, m)
    return factor_lab.sweep(h, min_cross_section=m)


@app.get("/pit/correlations")
def pit_correlations():
    if factor_lab is None:
        raise HTTPException(503, "The Factor Lab is unavailable.")
    return factor_lab.correlations()


@app.get("/pit/suggested-weights")
def pit_suggested_weights(horizon: int = 63):
    if factor_lab is None:
        raise HTTPException(503, "The Factor Lab is unavailable.")
    if horizon not in (5, 10, 21, 63, 126):
        raise HTTPException(400, "Use a supported session horizon.")
    return factor_lab.suggested_weights(horizon)


@app.get("/factors")
def factors_for(ticker: str, horizon: str = "short"):
    """
    The orthogonal factor block for one stock: momentum with the last month
    skipped, one-week reversal, trend quality, realised volatility, turnover
    shock, and — from the company's own XBRL filing — growth, margin
    direction, return on assets and earnings yield.

    Every fundamental factor respects the filing date, not the period end. A
    December quarter was not knowable in December.
    """
    if factor_lib is None:
        raise HTTPException(503, "The factor library is unavailable.")
    base = ticker.strip().upper().replace(".NS", "").replace(".BO", "")
    try:
        _sym, _t, hist = resolve(base)
    except NotFound:
        raise HTTPException(404, f"Couldn't find '{base}'.")
    except Exception:
        raise HTTPException(503, "The data provider is busy. Try again in a minute.")

    quarters = []
    if xbrl_source is not None:
        try:
            quarters = xbrl_source.scoring_statements(base)
        except Exception:
            quarters = []

    price = float(hist["Close"].dropna().iloc[-1]) if hist is not None and len(hist) else None
    values = factor_lib.compute(hist, quarters=quarters, price=price)

    # Whether the fundamental half was withheld, and why. NSE's XBRL results
    # index is frozen at the December 2024 quarter, so for most symbols it
    # currently is — and a caller must be able to tell "this company has no
    # value factor" from "we refused to compute one from a dead source".
    fundamentals = {
        "withheld": bool(values.get("_fundamentals_stale")),
        "reason": values.get("_fundamentals_note"),
        "quarters_available": len(quarters),
    }
    if xbrl_source is not None and quarters:
        try:
            fundamentals["freshness"] = xbrl_source.freshness(quarters, base)
        except Exception:
            pass

    return to_native({
        "symbol": base, "price": price, "horizon": horizon,
        "factors": values,
        "altaha_score_v4": _cached_v4(base),
        "fundamentals": fundamentals,
        "families": {n: {"family": factor_lib.REGISTRY[n][0],
                         "label": factor_lib.REGISTRY[n][1],
                         "value": values.get(n)} for n in factor_lib.REGISTRY},
        "note": ("Higher is better for every factor. Volatility and reversal are "
                 "negated at source, so nothing downstream has to remember which "
                 "way each one points."),
        "disclaimer": DISCLAIMER,
    })


@app.get("/factors/rank")
def factors_rank(horizon: str = "short", limit: int = 50):
    """
    The whole scanned universe ranked against itself.

    Percentiles, not absolute scores: an absolute 0-100 scale saturates once
    everything that survives a scan already sits in the high eighties, which
    is why a live list could score eight names inside 3.4 points with a tie in
    it. And factors are averaged within their family before the families are
    weighted, so two measurements of the same thing sharpen one estimate
    instead of casting two votes.
    """
    if multifactor is None:
        raise HTTPException(503, "The ranking layer is unavailable.")
    p = _state["payload"]
    rows = (p or {}).get("rankings") or []
    if not rows:
        return {"available": False,
                "message": "No scan yet. Generate the ranking first."}
    h = horizon if horizon in multifactor.WEIGHTS else "short"
    rows = (p or {}).get("factor_universe") or rows
    if rows and all(r.get("altaha_score_v4", {}).get("position") for r in rows):
        hz = {"short": "trade", "medium": "position"}.get(h, h)
        projected = []
        for original in rows:
            r = dict(original)
            v4 = r["altaha_score_v4"]
            score = v4[hz]
            r.update(factor_score=score["final_score"], final_factor_score=score["final_score"],
                     raw_factor_score=score["raw_score"], confidence_score=score["confidence"],
                     family_coverage_pct=score["family_coverage_pct"], families=score["pillars"])
            projected.append(r)
        projected.sort(key=lambda r: (-r["factor_score"], r["symbol"]))
        previous, rank_no = None, 0
        for i, r in enumerate(projected):
            if r["factor_score"] != previous: rank_no = i + 1
            r["factor_rank"] = rank_no
            previous = r["factor_score"]
        out = {"available": True, "horizon": h, "rows": projected,
               "universe": len(rows), "ranked": len(rows), "methodology_version": "v4",
               "families": factor_lib.FAMILIES, "weights": PR.V4_WEIGHTS[hz],
               "caveat": "Fixed prior weights; cached scan-date scores, not probabilities."}
    else:
        out = multifactor.rank(rows, horizon=h)
        out["input_status"] = "Unversioned legacy scan; preview only. Rescan to bank canonical v4 scores."
    if not out.get("available"):
        return out
    ranked = [r for r in out["rows"] if r.get("factor_score") is not None]
    ranked.sort(key=lambda r: -r["factor_score"])
    out["rows"] = ranked[:max(1, min(int(limit), 200))]
    out["scanned_at"] = (p or {}).get("scanned_at")
    out["disclaimer"] = DISCLAIMER
    return to_native(out)


# ---------------------------------------------------------------------------
# Bulk, block and short deals
#
# Exchange disclosures of who traded size, published through the day and
# complete after the close. Not a live trade feed — there is no such thing as
# a real-time bulk deal, because a bulk deal is a report about a trade rather
# than the trade itself.
# ---------------------------------------------------------------------------


@app.get("/deals")
def deals_board(min_value_cr: float = 1.0, limit: int = 40):
    """
    Today's disclosures, netted per stock and ranked by what was actually
    accumulated.

    The netting is the point. A stock with a large buy and an equally large
    sell saw its shares change hands, not demand arrive; and a substantial
    share of bulk-deal rows in small caps are proprietary desks providing
    liquidity, whose presence carries no view about the company. Both are
    separated out here rather than left for the reader to fall for.
    """
    if deals_source is None:
        raise HTTPException(503, "The deals feed is unavailable.")
    try:
        return to_native(deals_source.board(
            min_value_cr=max(0.0, float(min_value_cr)),
            limit=max(1, min(int(limit), 200))))
    except Exception as e:
        raise HTTPException(503, f"Deals feed unavailable: {str(e)[:120]}")


@app.get("/deals/{ticker}")
def deals_for(ticker: str, days: int = 90):
    """Every bulk and block disclosure for one stock, newest first."""
    if deals_source is None:
        raise HTTPException(503, "The deals feed is unavailable.")
    if not ticker or len(ticker) > 20:
        raise HTTPException(400, "Provide a valid ticker symbol.")
    try:
        out = deals_source.for_symbol(ticker, days=max(1, min(int(days), 365)))
    except Exception as e:
        raise HTTPException(503, f"Deals feed unavailable: {str(e)[:120]}")
    out["disclaimer"] = DISCLAIMER
    return to_native(out)


@app.get("/attention")
def attention_for(ticker: str):
    """
    Unusual retail attention, as a RISK flag and never as a buy signal.

    For Indian small and mid caps a mention spike is far more often a pump in
    progress than a discovery. This never touches a score; it sits beside one.
    """
    if attention_mod is None:
        raise HTTPException(503, "The attention module is unavailable.")
    base = ticker.strip().upper().replace(".NS", "").replace(".BO", "")
    hist = None
    try:
        _sym, _t, hist = resolve(base)
    except Exception:
        hist = None

    filings, stories = [], []
    try:
        filings = (ann.feed(limit=40, symbol=base) or {}).get("rows") or []
    except Exception:
        filings = []
    try:
        stories = (ideas_engine._news_index(168)[0] or {}).get(base) or []
    except Exception:
        stories = []

    # Thin liquidity is what turns attention from interesting into dangerous,
    # so the tier is looked up when the scan knows it.
    tier = None
    try:
        for r in ((_state["payload"] or {}).get("rankings") or []):
            if str(r.get("symbol") or "").upper() == base:
                tier = ideas_engine.liquidity_tier(r.get("avg_turnover_cr"))[0]
                break
    except Exception:
        tier = None

    # A disclosed bulk or block deal is the hardest attention signal available
    # and it is free — the exchange publishes it. Failure is silent by design:
    # the flag is weaker without it, never absent.
    deal = None
    if deals_source is not None:
        try:
            deal = (deals_source.for_symbol(base, days=30) or {}).get("net")
        except Exception:
            deal = None

    return to_native(attention_mod.assess(base, df=hist, filings=filings,
                                          stories=stories, liquidity_tier=tier,
                                          deals=deal))


@app.get("/forensic/{symbol}")
def forensic_for(symbol: str):
    """10-point Forensic Red-Flag & Trap Detector using NSE XBRL filings,
    Reg 31 shareholding/pledges, and live exchange governance announcements."""
    if forensic_mod is None:
        raise HTTPException(503, "Forensic module unavailable.")
    base = symbol.strip().upper().replace(".NS", "").replace(".BO", "")
    if not base or len(base) > 30:
        raise HTTPException(400, "Invalid NSE symbol.")
    filings = []
    try:
        filings = (ann.feed(limit=30, min_importance="routine", symbol=base) or {}).get("rows") or []
    except Exception:
        filings = []
    sec = ind = ""
    try:
        for r in ((_state["payload"] or {}).get("rankings") or []):
            if str(r.get("symbol") or "").upper() == base:
                sec = r.get("sector") or ""
                ind = r.get("industry") or ""
                break
    except Exception:
        pass
    out = forensic_mod.analyze(base, filings=filings, sector=sec, industry=ind)
    out["disclaimer"] = DISCLAIMER
    return to_native(out)


@app.post("/forensic/batch")
def forensic_batch(payload: dict = Body(...)):
    """Batch Forensic Trap check for up to 60 NSE symbols (zero network calls)."""
    if forensic_mod is None:
        raise HTTPException(503, "Forensic module unavailable.")
    syms = payload.get("symbols") if isinstance(payload, dict) else None
    if not isinstance(syms, list):
        raise HTTPException(400, "symbols must be a list.")
    clean = [str(s).strip().upper() for s in syms[:60] if str(s or "").strip()]
    return to_native({"results": forensic_mod.analyze_batch(clean), "count": len(clean)})


@app.get("/fundamentals/xbrl")
def fundamentals_xbrl(ticker: str, limit: int = 8, consolidated: Optional[bool] = None):
    """
    Quarterly results read from the company's own XBRL filing with the
    exchange, under LODR Regulation 33.

    This is the primary source rather than a scrape: the numbers are the ones
    the company filed, and the payload carries the URL of the filing each row
    came from so any figure can be checked against the document.

    It covers the income statement in full plus total assets and liabilities
    from the segment reconciliation. The rest of the balance sheet and the cash
    flow statement are not in a quarterly filing, and the response says so
    rather than leaving a reader to assume otherwise.
    """
    if xbrl_source is None:
        return {"available": False, "message": "The XBRL reader is not available."}
    if not ticker or len(ticker) > 20:
        raise HTTPException(400, "Provide a valid ticker symbol.")
    sym = ticker.strip().upper().replace(".NS", "").replace(".BO", "")
    try:
        return to_native(xbrl_source.summary(sym, limit=max(1, min(limit, 24)),
                                             consolidated=consolidated))
    except Exception as e:
        raise HTTPException(503, f"Could not read the filings: {str(e)[:110]}")


@app.get("/shareholding")
def shareholding_pattern(ticker: str, quarters: int = 8, names: int = 12):
    """
    Who owns this company, read from its own filing with the exchange.

    Every listed Indian company files its shareholding pattern quarterly under
    LODR Regulation 31, in XBRL. This is that document — the split between
    promoters, foreign institutions, domestic institutions and the rest of the
    public, how many shareholders sit behind each line, and the names of the
    promoter entities and every public holder above one per cent.

    The response separates two things most screeners blur. `split` is the
    non-overlapping decomposition and sums to 100. `public_total_pct` is the
    exchange's own Table III figure, which CONTAINS the foreign, domestic and
    non-institutional lines — drawing the two together double-counts about
    half the company.

    Every row carries the URL of the filing it was read from.
    """
    if shareholding_filings is None:
        return {"available": False,
                "message": "The shareholding reader is not available."}
    if not ticker or len(ticker) > 20:
        raise HTTPException(400, "Provide a valid ticker symbol.")
    sym = ticker.strip().upper().replace(".NS", "").replace(".BO", "")
    try:
        return to_native(shareholding_filings.summary(
            sym, quarters=max(2, min(quarters, 12)), names_limit=max(1, min(names, 40))))
    except Exception as e:
        raise HTTPException(503, f"Could not read the filings: {str(e)[:110]}")


@app.get("/shareholding/peers")
def ownership_peers(ticker: str):
    import re
    import sectors
    from ownership_insights import peer_candidates
    if not re.fullmatch(r"[A-Za-z0-9&.\-]{1,20}", ticker):
        raise HTTPException(400, "Provide a valid ticker symbol.")
    payload = _state.get("payload") or {}
    return peer_candidates(ticker, payload.get("factor_universe") or payload.get("rankings") or [],
                           sectors.SYMBOL_SECTOR)


@app.get("/shareholding/compare")
def ownership_compare(ticker: str, period: str):
    import re
    from ownership_insights import comparison_at
    if not re.fullmatch(r"[A-Za-z0-9&.\-]{1,20}", ticker):
        raise HTTPException(400, "Provide a valid ticker symbol.")
    if shareholding_filings is None:
        return {"available": False, "message": "The shareholding reader is not available."}
    try:
        _dt_mod.date.fromisoformat(period)
        if not shareholding_filings.is_quarter_end(period):
            raise ValueError()
    except ValueError:
        raise HTTPException(400, "Provide a quarter-end date in YYYY-MM-DD format.")
    sym = re.sub(r"\.(NS|BO)$", "", ticker.upper())
    try:
        return to_native(comparison_at(sym, period, shareholding_filings))
    except Exception:
        raise HTTPException(503, "Could not read the matching ownership filing. Try again.")


@app.get("/fundamentals")
def fundamentals_series(ticker: str, quarters: int = 8, basis: str = None):
    """
    The quarterly P&L as filed, with ratios and how each line moved.

    Read from the company's own Regulation 33 filing. Every figure is the one
    it filed; the ratios are computed here so the arithmetic is the same in
    every quarter and can be checked.

    ONE ACCOUNTING BASIS, ALWAYS. Almost every Indian company files twice,
    standalone and consolidated, and for a group the two differ by more than a
    factor of two. The response names the basis it used and never mixes them.

    A percentage change appears only where the earlier figure was positive: a
    company that lost money and then made money has not grown by a percentage.
    """
    if fundamentals_source is None:
        return {"available": False, "message": "The fundamentals reader is not available."}
    if not ticker or len(ticker) > 20:
        raise HTTPException(400, "Provide a valid ticker symbol.")
    want = basis if basis in ("consolidated", "standalone") else None
    n = max(2, min(quarters, 16))
    # The market-wide crawl already holds these filings in
    # altaha_fundamentals.db, so a crawled company is answered from the disk
    # in milliseconds rather than an index call plus a document per quarter
    # against a throttled exchange. The exchange is read only for a company
    # the crawl has not reached, the basis it does not keep, or a series that
    # may be missing a quarter — one has ended since its newest row.
    try:
        held = fundamentals_source.series_from_store(ticker, quarters=n, basis=want)
    except Exception:
        held = None
    if held and held.get("available"):
        return to_native(held)
    try:
        out = _filed_series(ticker, n, want)
    except Exception as e:
        out = {"available": False, "message": f"Could not read the filings: {str(e)[:110]}"}
    if not out.get("available"):
        # The exchange refused or is down: an older stored series, labelled
        # as such, beats an empty pane.
        try:
            held = fundamentals_source.series_from_store(
                ticker, quarters=n, basis=want, allow_stale=True)
        except Exception:
            held = None
        if held and held.get("available"):
            return to_native(held)
        if "Could not read the filings" in (out.get("message") or ""):
            raise HTTPException(503, out["message"])
    return to_native(out)


def _fund_symbol(ticker):
    if not ticker or len(ticker) > 20:
        raise HTTPException(400, "Provide a valid ticker symbol.")
    return ticker.strip().upper().replace(".NS", "").replace(".BO", "")


@app.get("/fundamentals/position")
def fundamentals_position(ticker: str, periods: int = 6):
    """
    The balance sheet at each March and September, and the cash flow for each
    full year, as filed and held by the market-wide crawl. Read from the disk
    only: these come from the same Reg 33 filings, and the crawl has already
    read them, so there is nothing to fetch.
    """
    if fundamentals_source is None:
        return {"available": False, "message": "The fundamentals reader is not available."}
    return to_native(fundamentals_source.position_from_store(
        _fund_symbol(ticker), periods=max(1, min(periods, 12))))


def _industry_members(sym):
    """(classifier, industry, members): one classifier for the whole market,
    NSE's where it is held for most companies and Yahoo's otherwise — see
    industry.py for why the two are never mixed."""
    try:
        import industry
        return industry.members(sym)
    except Exception:
        return None, None, []


@app.get("/fundamentals/peers")
def fundamentals_peers(ticker: str):
    """
    The company's latest margins, growth, return on equity and leverage
    against the median of its NSE industry, with how many peers it is ahead
    of. Every figure is from the stored filings; a measure is shown only when
    enough of the industry has recent results held to make a median mean
    something, and the share of the industry read is stated.
    """
    if fundamentals_source is None:
        return {"available": False, "message": "The fundamentals reader is not available."}
    sym = _fund_symbol(ticker)
    source, ind, members = _industry_members(sym)
    return to_native(fundamentals_source.peers_from_store(
        sym, ind, members, classifier=source or "NSE"))


# ---------------------------------------------------------------------------
# The stock page: named peers, the press, and the company's own filings
# ---------------------------------------------------------------------------

@app.get("/stock/peers")
def stock_peers(ticker: str):
    """
    The company beside the named companies of its industry: market value,
    P/E, P/B, return on equity, margin, growth, leverage and Altaha Score,
    every figure worked out the same way for each row from the stored filings
    and prices. /fundamentals/peers gives the medians; this gives the names.
    """
    if stock_page is None:
        return {"available": False, "message": "The peer table is not available."}
    sym = _fund_symbol(ticker)
    source, ind, members = _industry_members(sym)
    rows = (_state.get("payload") or {}).get("factor_universe") or []
    scores = {r["symbol"]: r["position_score"] for r in rows
              if r.get("symbol") and r.get("position_score") is not None}
    panel = (special_engine._state.get("panel")
             if special_engine is not None else None)
    closes = stock_page.closes_from_panel(panel, set(members or []) | {sym})
    return to_native(stock_page.peer_table(
        sym, ind, members, classifier=source or "NSE", scores=scores, closes=closes))


def _known_company(sym):
    """
    {"name", "sector", "industry"} from the server's own records for a
    symbol: the last scan, the stored profile, the exchange's equity list.
    None for a symbol none of them holds.

    The stock page's press and filings endpoints go out to a search engine
    and to the exchange, and the address bar can name any string. Neither is
    asked about a company the server has never heard of, and the words that
    become a search are these, never a request's.
    """
    out = {"name": None, "sector": None, "industry": None}
    row = next((r for r in ((_state.get("payload") or {}).get("factor_universe") or [])
                if r.get("symbol") == sym), None)
    if row:
        out.update(name=row.get("name"), sector=row.get("sector"), industry=row.get("industry"))
    if fundamentals_store is not None and not (out["name"] and out["industry"]):
        try:
            p = fundamentals_store.yf_profile(sym) or {}
        except Exception:
            p = {}
        out["name"] = out["name"] or p.get("company")
        out["sector"] = out["sector"] or p.get("sector")
        out["industry"] = out["industry"] or p.get("industry")
    if not out["name"]:
        try:
            out["name"] = next((r["n"] for r in scanner.universe_with_names()
                                if r.get("s") == sym), None)
        except Exception:
            pass
    # A scan row for a company whose profile read was refused carries its
    # ticker for a name; that is not a name to search the press for.
    if out["name"] and out["name"].strip().upper() == sym:
        out["name"] = None
    return out if (out["name"] or row) else None


@app.get("/stock/news")
def stock_news_view(ticker: str, sector: str = "", industry: str = ""):
    """
    The press for one company's page, in two lists that are never merged:
    headlines that name the company, and headlines about what moves its
    industry, each tagged with the driver it mentions. Press, not filings;
    nothing here reaches a score.

    The company's name comes from the server's own records and from nowhere
    else. `sector` and `industry` are the ones /analyze gave the page, used
    only where the server holds none of its own, and only to choose among
    the industry searches written in stock_news.py.
    """
    sym = _fund_symbol(ticker)
    empty = {"symbol": sym, "kind": "press",
             "company": {"rows": [], "searched": False},
             "industry": {"label": None, "rows": [], "searched": False, "drivers": []}}
    if stock_news is None:
        return empty
    known = _known_company(sym)
    if known is None:
        return empty
    own = bool(known["sector"] or known["industry"])
    try:
        return to_native(stock_news.for_stock(
            sym, name=known["name"],
            sector=(known["sector"] if own else sector[:60]),
            industry=(known["industry"] if own else industry[:80]),
            free_industry=own))
    except Exception as e:
        raise HTTPException(503, f"Press search unavailable: {str(e)[:100]}")


@app.get("/stock/filings")
def stock_filings(ticker: str, limit: int = 60, held: bool = False):
    """
    One company's exchange filings over the last year, newest first, with a
    count per category. The primary source; /stock/news is the press.

    `held=1` answers from what is already in memory and asks the exchange
    nothing. The stock page uses it for the few filings on its first screen:
    opening a company's page must not be a call to NSE, both because nothing
    slow belongs on that screen and because the exchange throttles bursts, and
    the Ownership and Financials sections need its goodwill more.
    """
    sym = _fund_symbol(ticker)
    try:
        ann.poll_if_stale()
    except Exception:
        pass
    try:
        return to_native(ann.for_company(
            sym, limit=max(1, min(limit, 200)),
            ask=(not held) and _known_company(sym) is not None))
    except Exception as e:
        raise HTTPException(503, f"Filings unavailable: {str(e)[:100]}")


@app.get("/fundamentals/screens")
def fundamentals_screens_index():
    """Every quarterly screen over the whole store, with how many meet it."""
    if fundamentals_screens is None:
        return {"available": False, "message": "The screens are not available."}
    try:
        return to_native(fundamentals_screens.index())
    except Exception as e:
        raise HTTPException(503, f"Could not read the tables: {str(e)[:110]}")


@app.get("/fundamentals/screens/{screen_id}")
def fundamentals_screen(screen_id: str, limit: int = 200):
    """One screen: its rule and every company meeting it, with the figures."""
    if fundamentals_screens is None:
        return {"available": False, "message": "The screens are not available."}
    try:
        out = fundamentals_screens.detail(screen_id, limit=limit)
    except Exception as e:
        raise HTTPException(503, f"Could not read the tables: {str(e)[:110]}")
    if out is None:
        raise HTTPException(404, "No screen with that id.")
    return to_native(out)


@app.get("/fundamentals/query/fields")
def fundamentals_query_fields():
    """The fields a query can name, grouped, with aliases and examples."""
    if fundamentals_query is None:
        return {"available": False, "message": "The query screener is not available."}
    return to_native(fundamentals_query.meta())


@app.post("/fundamentals/query/changes")
def screener_change_counts(body: dict = Body(...)):
    queries = body.get("queries")
    if (not isinstance(queries, list) or len(queries) > 25 or
            any(not isinstance(q, str) or len(q) > 2000 for q in queries)):
        raise HTTPException(400, "Provide up to 25 queries of at most 2000 characters.")
    if not queries or fundamentals_query is None:
        return {"counts": []}
    return fundamentals_query.change_counts(queries)


@app.get("/fundamentals/query")
def fundamentals_query_run(q: str = "", sort: str = "", order: str = "desc",
                           limit: int = 50, offset: int = 0, columns: str = "", changes: str = ""):
    """
    Every company whose stored figures meet a typed condition, for example
    `ROE > 15 AND Debt to equity < 0.5`. A query that cannot be read comes
    back as a 400 with the reason, where it went wrong and any field names
    it probably meant.
    """
    if fundamentals_query is None:
        return {"available": False, "message": "The query screener is not available."}
    cols = [c for c in (columns or "").split(",") if c.strip()]
    try:
        out = fundamentals_query.run(q, sort=sort or None, order=order, limit=limit,
                                     offset=offset, columns=cols or None, changes=changes)
    except fundamentals_query.QueryError as e:
        return JSONResponse(status_code=400, content={"error": e.as_dict()})
    except Exception as e:
        raise HTTPException(503, f"Could not read the tables: {str(e)[:110]}")
    return to_native(out)


@app.get("/fundamentals/table")
def fundamentals_table(table: str = "income", symbol: str = "", period_end: str = "",
                       freq: str = "", format: str = "json", limit: int = 0):
    """
    The statements of every company read so far, as a table.

    `table` is `income` (income_statement: each quarter and each financial
    year), `balance` (balance_sheet: every March and September) or `cashflow`
    (cash_flow: each half-year and full year). `symbol` narrows it to one
    company, `period_end` (YYYY-MM-DD) to one period across the market, and
    `freq` (quarterly or annual) the income table. `format=csv` downloads it
    for a spreadsheet. Money columns end in _cr and are ₹ crore.

    What is held is exactly what /fundamentals/coverage says — a company the
    crawl has not reached yet is absent, not zero.
    """
    if fundamentals_store is None:
        raise HTTPException(503, "The fundamentals tables are not available.")
    if table not in fundamentals_store.TABLES:
        raise HTTPException(400, "table must be income, balance or cashflow.")
    sym = symbol.strip().upper().replace(".NS", "").replace(".BO", "")
    if len(sym) > 20 or (period_end and len(period_end) != 10) or \
            freq not in ("", "quarterly", "annual"):
        raise HTTPException(400, "Provide a valid symbol, period_end (YYYY-MM-DD) "
                                 "or freq (quarterly | annual).")
    recs = fundamentals_store.rows(table, symbol=sym or None,
                                   period_end=period_end or None, freq=freq or None,
                                   limit=max(0, int(limit)) or None)
    if format == "csv":
        name = "%s-%s.csv" % (fundamentals_store.TABLES[table]["name"],
                              sym or period_end or "all")
        return Response(content=fundamentals_store.to_csv(table, recs),
                        media_type="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="{name}"'})
    return to_native({"table": fundamentals_store.TABLES[table]["name"],
                      "count": len(recs),
                      "columns": fundamentals_store.TABLES[table]["columns"],
                      "rows": recs})


@app.get("/fundamentals/statements")
def fundamentals_statements(symbol: str, statement: str = "income",
                            freq: str = "annual", format: str = "json",
                            crore: bool = True):
    """
    One company's full statement from Yahoo Finance, as it is read: a row per
    line item, a column per period, newest first.

    `statement` is income, balance or cashflow; `freq` annual or quarterly.
    Money is in ₹ crore unless `crore=false`; share counts, rates and
    per-share items stay as reported. Yahoo is a secondary source — for the
    statements the company filed itself, see /fundamentals/table.
    """
    if fundamentals_store is None:
        raise HTTPException(503, "The fundamentals table is not available.")
    sym = symbol.strip().upper().replace(".NS", "").replace(".BO", "")
    if not sym or len(sym) > 20:
        raise HTTPException(400, "Provide a valid symbol.")
    if statement not in fundamentals_store.STATEMENTS or freq not in fundamentals_store.FREQS:
        raise HTTPException(400, "statement must be income, balance or cashflow; "
                                 "freq annual or quarterly.")
    table = fundamentals_store.yf_statement(sym, statement, freq, crore=crore)
    if format == "csv":
        name = "%s-%s-%s.csv" % (sym, statement, freq)
        return Response(content=fundamentals_store.yf_statement_csv(table),
                        media_type="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="{name}"'})
    return to_native(table)


@app.get("/fundamentals/coverage")
def fundamentals_coverage():
    """How much of the NSE list the fundamentals table holds, and where."""
    if fundamentals_store is None:
        return {"available": False, "message": "The fundamentals table is not available."}
    out = {"available": True, "store": fundamentals_store.stats()}
    try:
        out["universe"] = len(fundamentals_crawl.universe()) if fundamentals_crawl else None
    except Exception:
        out["universe"] = None
    return to_native(out)


@app.post("/admin/backup")
def admin_backup(key: str = "",
                 x_admin_key: Optional[str] = Header(None, alias="X-Admin-Key")):
    """
    Copy every database and data file on the disk to Cloudflare R2, under
    daily/<date>/, and remove days older than thirty. Driven by the backup
    workflow. Takes a minute or two; one at a time.
    """
    _require_admin(x_admin_key or key)
    if backup_job is None:
        raise HTTPException(503, "The backup module is not available.")
    cfg = backup_job.config()
    if cfg["missing"]:
        raise HTTPException(503, "Backups are off: set %s on Render."
                            % ", ".join(cfg["missing"]))
    try:
        return to_native(backup_job.run())
    except Exception as e:
        raise HTTPException(503, f"The backup failed: {str(e)[:200]}")


@app.get("/admin/backup")
def admin_backup_status(key: str = "",
                        x_admin_key: Optional[str] = Header(None, alias="X-Admin-Key")):
    """Whether backups are configured, which days R2 holds, and the last run."""
    _require_admin(x_admin_key or key)
    if backup_job is None:
        raise HTTPException(503, "The backup module is not available.")
    cfg = backup_job.config()
    out = {"configured": not cfg["missing"], "missing": cfg["missing"],
           "bucket": cfg["R2_BUCKET"] or None, "keep_days": backup_job.KEEP_DAYS,
           "last_run": backup_job.last_result()}
    if not cfg["missing"]:
        try:
            out["days"] = backup_job.days()
        except Exception as e:
            out["error"] = str(e)[:200]
    return to_native(out)


@app.post("/admin/bhavcopy/archive")
def admin_bhavcopy_archive(key: str = "", limit: int = 40, recheck: bool = False,
                           x_admin_key: Optional[str] = Header(None, alias="X-Admin-Key")):
    """
    Fetch the next missing NSE bhavcopy days (newest first, up to `limit`) and
    keep them in R2 under bhavcopy/. Driven by the bhavcopy workflow, which
    calls this until `remaining` is 0. `recheck` asks again for days earlier
    written off as having no file.
    """
    _require_admin(x_admin_key or key)
    if bhav_archive is None or backup_job is None:
        raise HTTPException(503, "The bhavcopy archive module is not available.")
    cfg = backup_job.config()
    if cfg["missing"]:
        raise HTTPException(503, "The archive is off: set %s on Render."
                            % ", ".join(cfg["missing"]))
    try:
        result = bhav_archive.run(limit=max(1, min(int(limit), 200)), recheck=bool(recheck))
        # The evening archive run also warms the next Fundamentals snapshot.
        try:
            transformation_ideas()
        except Exception as exc:
            print(f"[transformation] refresh unavailable ({type(exc).__name__})", flush=True)
        return to_native(result)
    except Exception as e:
        raise HTTPException(503, f"The archive run failed: {str(e)[:200]}")


@app.get("/admin/bhavcopy")
def admin_bhavcopy_status(key: str = "",
                          x_admin_key: Optional[str] = Header(None, alias="X-Admin-Key")):
    """How many sessions the archive holds, from when to when, its size, and
    how many days are still to fetch."""
    _require_admin(x_admin_key or key)
    if bhav_archive is None or backup_job is None:
        raise HTTPException(503, "The bhavcopy archive module is not available.")
    cfg = backup_job.config()
    if cfg["missing"]:
        raise HTTPException(503, "The archive is off: set %s on Render."
                            % ", ".join(cfg["missing"]))
    try:
        return to_native(bhav_archive.status())
    except Exception as e:
        raise HTTPException(503, f"The archive could not be read: {str(e)[:200]}")


@app.get("/admin/bhavcopy/file")
def admin_bhavcopy_file(day: str = "", key: str = "",
                        x_admin_key: Optional[str] = Header(None, alias="X-Admin-Key")):
    """One archived NSE daily file, for the nightly learning job (quantum-learn.yml)."""
    _require_admin(x_admin_key or key)
    try:
        wanted = _dt_mod.date.fromisoformat(day)
    except ValueError:
        raise HTTPException(400, "day must be YYYY-MM-DD.")
    if bhav_archive is None or backup_job is None or not backup_job.configured():
        raise HTTPException(503, "The bhavcopy archive is off.")
    try:
        body = backup_job.R2().get(bhav_archive.key("cm", wanted))
    except Exception as e:
        raise HTTPException(503, f"The archive could not be read ({type(e).__name__}).")
    if body is None:
        if wanted.isoformat() in bhav_archive.known_absent():
            raise HTTPException(404, "NSE has no file for that day.")
        raise HTTPException(409, "That day is not in the archive yet.")
    return Response(content=body, media_type="application/zip")


@app.post("/admin/quantum/model")
async def admin_quantum_model(request: Request, key: str = "",
                              x_admin_key: Optional[str] = Header(None, alias="X-Admin-Key")):
    """Tonight's refitted Quantum Research models, checked before they are used."""
    _require_admin(x_admin_key or key)
    import quantum_learn
    body = await request.body()
    if len(body) > quantum_learn.LIMIT:
        raise HTTPException(413, "The model is too large.")
    try:
        pack = json.loads(body)
        return await run_in_threadpool(quantum_learn.accept, pack)
    except (ValueError, KeyError, TypeError, IndexError, AttributeError) as e:
        raise HTTPException(422, f"The model was refused: {str(e)[:200]}")


def _bars_ready():
    """The bar archive's module and settings, or the 503 that says what is missing."""
    if bar_archive is None or backup_job is None:
        raise HTTPException(503, "The bar archive module is not available.")
    cfg = backup_job.config()
    if cfg["missing"]:
        raise HTTPException(503, "The archive is off: set %s on Render."
                            % ", ".join(cfg["missing"]))


@app.post("/admin/bars/archive")
def admin_bars_archive(key: str = "", days: int = 0, retry: bool = False,
                       x_admin_key: Optional[str] = Header(None, alias="X-Admin-Key")):
    """
    Fetch the 1-minute bars of the newest sessions the archive does not hold,
    for every stock the alerts watch, and keep them in R2 under bars1m/.
    Driven by the bars workflow, which calls this until `remaining` is 0.
    `days` is how far back to look (0: the setting, a week). `retry` asks
    again for days set aside earlier today.
    """
    _require_admin(x_admin_key or key)
    _bars_ready()
    if dhan is None or not dhan.configured():
        raise HTTPException(503, "The bar archive reads its bars from Dhan, which is not set up.")
    try:
        return to_native(bar_archive.run(days=max(0, min(int(days), bar_archive.MAX_LOOKBACK)) or None,
                                         retry=bool(retry)))
    except Exception as e:
        raise HTTPException(503, f"The archive run failed: {str(e)[:200]}")


@app.get("/admin/bars")
def admin_bars_status(key: str = "", days: int = 0,
                      x_admin_key: Optional[str] = Header(None, alias="X-Admin-Key")):
    """How many sessions of 1-minute bars the archive holds, from when to
    when, their size, the newest days in detail and what is still to fetch."""
    _require_admin(x_admin_key or key)
    _bars_ready()
    try:
        return to_native(bar_archive.status(days=max(0, min(int(days), bar_archive.MAX_LOOKBACK)) or None))
    except Exception as e:
        raise HTTPException(503, f"The archive could not be read: {str(e)[:200]}")


@app.post("/admin/fundamentals/crawl")
def admin_fundamentals_crawl(key: str = "", limit: int = 8,
                             symbols: str = "", source: str = "nse",
                             x_admin_key: Optional[str] = Header(None, alias="X-Admin-Key")):
    """
    Read the next slice of companies into the fundamentals table.

    Driven by the scheduled workflow, like the holdings crawl and for the same
    reasons. Bounded per call: the first sweep is about thirty-four documents
    for each of two thousand companies, and it is meant to take many nights.

    `source=yfinance` reads Yahoo's statements into their own table instead;
    `source=yfinance-profile` reads only Yahoo's profile (sector, industry,
    shares, price) for companies that have none yet — the industry backfill.
    """
    _require_admin(x_admin_key or key)
    if fundamentals_crawl is None:
        raise HTTPException(503, "The fundamentals crawler is not available.")
    if source not in ("nse", "yfinance", "yfinance-profile"):
        raise HTTPException(400, "source must be nse, yfinance or yfinance-profile.")
    syms = [s.strip().upper() for s in (symbols or "").split(",") if s.strip()]
    try:
        return to_native(fundamentals_crawl.run(
            limit=max(1, min(int(limit), 200)),
            symbols=syms or None, source=source))
    except Exception as e:
        raise HTTPException(503, f"The crawl failed: {str(e)[:150]}")


# ---------------------------------------------------------------------------
# Lenses
#
# Every endpoint reads the nightly run cached in altaha_lenses.db; nothing is
# recomputed inside a request. The copy is factual by construction: a stock
# "meets" a lens or "passes N of M rules", and every page carries the notice
# below.
# ---------------------------------------------------------------------------

LENS_NOTICE = ("Lenses are rules-based filters applied to historical financial data. "
               "They are not investment advice or recommendations.")
_lens_lock = threading.Lock()


def _lens_ready():
    if lens_engine is None or lens_store is None:
        raise HTTPException(503, "Lenses are not available on this instance.")
    try:
        return lens_engine.load_config()
    except Exception as e:
        raise HTTPException(503, f"The lens configuration could not be read: {str(e)[:150]}")


def _lens_run():
    run = lens_store.latest_run()
    return run, (run or {}).get("run_id")


def _lens_row(r):
    return {"symbol": r["symbol"], "company": r.get("company"), "industry": r.get("industry"),
            "status": r["status"], "passed": r["passed"], "failed": r["failed"],
            "na": r["na"], "total": r["total"], "coverage": r["coverage"],
            "rules": r["rules"]}


@app.get("/api/lenses")
def lenses_index():
    """Every lens, with how many companies meet it in the latest run."""
    cfg = _lens_ready()
    run, run_id = _lens_run()
    counts = lens_store.status_counts(run_id) if run_id else {}
    out = []
    for lens in cfg["lenses"]:
        pub = lens_engine.public_lens(lens, cfg)
        c = counts.get(lens["id"], {})
        pub["counts"] = {k: c.get(k, 0) for k in lens_engine.STATUSES}
        out.append(pub)
    return to_native({"available": True, "market": cfg.get("market", "IN"), "run": run,
                      "lenses": out, "notice": LENS_NOTICE})


@app.get("/api/lenses/coverage")
def lenses_coverage():
    """What the Lens inputs hold, so a sparse page can say why it is sparse."""
    _lens_ready()
    return to_native({"store": lens_store.stats(), "notice": LENS_NOTICE})


@app.get("/api/lenses/run")
def lenses_run_status():
    """Progress of the job the Run button starts. Public: it holds no data."""
    if lens_runner is None:
        return {"available": False}
    return to_native({"available": True, **lens_runner.status()})


@app.post("/admin/lenses/run")
def admin_lenses_run(key: str = "", read_inputs: bool = True, max_slices: int = 0,
                     x_admin_key: Optional[str] = Header(None, alias="X-Admin-Key")):
    """
    The Run button: compute now, then read industry and ownership for the
    companies not yet read, recomputing as it goes. Starts a background job
    and returns at once; GET /api/lenses/run reports progress.
    """
    _require_admin(x_admin_key or key)
    _lens_ready()
    if lens_runner is None:
        raise HTTPException(503, "The lens runner is not available.")
    return to_native(lens_runner.start(read_inputs=bool(read_inputs),
                                       max_slices=(int(max_slices) or None)))


@app.post("/admin/lenses/run/stop")
def admin_lenses_run_stop(key: str = "",
                          x_admin_key: Optional[str] = Header(None, alias="X-Admin-Key")):
    """Ask a running job to stop after its current slice."""
    _require_admin(x_admin_key or key)
    if lens_runner is None:
        raise HTTPException(503, "The lens runner is not available.")
    return to_native(lens_runner.stop())


@app.get("/api/lenses/convergence")
def lenses_convergence(min_lenses: int = 3):
    """Companies that meet several lenses at once, most first."""
    cfg = _lens_ready()
    run, run_id = _lens_run()
    names = {l["id"]: l["name"] for l in cfg["lenses"]}
    rows = lens_store.convergence(run_id, max(1, min(int(min_lenses), 10))) if run_id else []
    for r in rows:
        r["lenses"] = [{"id": i, "name": names.get(i, i)} for i in r["lenses"]]
    live = sum(1 for l in cfg["lenses"] if l.get("status", "live") == "live")
    return to_native({"run": run, "min_lenses": min_lenses, "live_lenses": live,
                      "stocks": rows, "notice": LENS_NOTICE})


@app.get("/api/lenses/stock/{symbol}")
def lenses_for_stock(symbol: str):
    """How one company fares under every lens, rule by rule."""
    cfg = _lens_ready()
    sym = (symbol or "").strip().upper().replace(".NS", "").replace(".BO", "")
    if not sym or len(sym) > 20:
        raise HTTPException(400, "A symbol is required.")
    run, run_id = _lens_run()
    got = {r["lens_id"]: r for r in lens_store.results(run_id, symbol=sym)} if run_id else {}
    lenses, meets, live = [], 0, 0
    for lens in cfg["lenses"]:
        pub = lens_engine.public_lens(lens, cfg)
        r = got.get(lens["id"])
        if pub["status"] == "live":
            live += 1
        pub["result"] = _lens_row(r) if r else None
        if r and r["status"] == "pass":
            meets += 1
        lenses.append(pub)
    return to_native({"symbol": sym, "run": run, "covered": bool(got), "meets": meets,
                      "live_lenses": live, "lenses": lenses, "notice": LENS_NOTICE})


@app.get("/api/lenses/{lens_id}")
def lens_detail(lens_id: str, limit: int = 500):
    """One lens: its rules, the companies that meet it, and the near misses."""
    cfg = _lens_ready()
    lens = next((l for l in cfg["lenses"] if l["id"] == lens_id), None)
    if lens is None:
        raise HTTPException(404, "No lens with that id.")
    pub = lens_engine.public_lens(lens, cfg)
    run, run_id = _lens_run()
    out = {"lens": pub, "run": run, "passing": [], "near_misses": [], "counts": {},
           "notice": LENS_NOTICE}
    if pub["status"] != "live" or not run_id:
        return to_native(out)
    cap = max(1, min(int(limit), 2000))
    rows = lens_store.results(run_id, lens_id=lens_id, statuses=["pass", "near_miss"])
    # Most rules passed first, then the most rules actually judged.
    rows.sort(key=lambda r: (-r["passed"], -r["coverage"], r["symbol"]))
    out["passing"] = [_lens_row(r) for r in rows if r["status"] == "pass"][:cap]
    out["near_misses"] = [_lens_row(r) for r in rows if r["status"] == "near_miss"][:cap]
    c = lens_store.status_counts(run_id).get(lens_id, {})
    out["counts"] = {k: c.get(k, 0) for k in lens_engine.STATUSES}
    return to_native(out)


@app.post("/admin/lenses/compute")
def admin_lenses_compute(key: str = "",
                         x_admin_key: Optional[str] = Header(None, alias="X-Admin-Key")):
    """Run every live lens over every company in the fundamentals tables."""
    _require_admin(x_admin_key or key)
    _lens_ready()
    if not _lens_lock.acquire(blocking=False):
        raise HTTPException(409, "A lens compute is already running.")
    try:
        return to_native(lens_job.compute())
    except Exception as e:
        raise HTTPException(503, f"The lens compute failed: {str(e)[:200]}")
    finally:
        _lens_lock.release()


@app.post("/admin/lenses/crawl")
def admin_lenses_crawl(key: str = "", limit: int = 25, symbols: str = "",
                       x_admin_key: Optional[str] = Header(None, alias="X-Admin-Key")):
    """Read industry, share count, price and shareholding for the next slice."""
    _require_admin(x_admin_key or key)
    if lens_data_crawl is None:
        raise HTTPException(503, "The lens data crawler is not available.")
    syms = [s.strip().upper() for s in (symbols or "").split(",") if s.strip()]
    try:
        return to_native(lens_data_crawl.run(limit=max(1, min(int(limit), 100)),
                                             symbols=syms or None))
    except Exception as e:
        raise HTTPException(503, f"The crawl failed: {str(e)[:150]}")


@app.get("/investors")
def investors_list():
    """
    Everyone the screener tracks a portfolio for.

    A curated list, deliberately. Matching filed shareholder names to people is
    the whole difficulty of this feature, and a wrong match publishes a false
    statement about a named private individual — so every association was made
    by a person rather than by a similarity score.
    """
    if investors_source is None:
        return {"available": False, "investors": [],
                "message": "The investor table is not available."}
    out = {"available": True, "investors": investors_source.listing()}
    if holdings_store is not None:
        try:
            st = holdings_store.stats()
            out["ledger"] = {
                "companies_read": st["companies"],
                "latest_period": st["latest_period"],
                "rows": st["rows"],
                "persistent": st["persistent"],
                # The denominator, so "340 companies" reads as the fraction of
                # the exchange it is rather than as a number with no scale.
                "universe": (len(holdings_crawl.universe())
                             if holdings_crawl else None),
                # Companies the crawler has ATTEMPTED. Zero read with zero
                # attempted means the collector has never run at all, which is
                # a different thing from a sweep in progress and needs saying:
                # "0 of 2309 read so far" reads like patience is the answer
                # when in fact nobody has started it.
                "attempted": st["tried"],
            }
        except Exception:
            pass
    return out


@app.get("/investor")
def investor_portfolio(id: str, period: str = None):
    """
    One investor's disclosed positions, and how they moved since the quarter
    before.

    WHAT THIS IS NOT. It is not a portfolio. A company names a public
    shareholder only above 1% of its equity, so a position below that — which
    can be hundreds of crore in a large company — does not appear at all. And
    the filing is quarterly, landing up to 21 days after the quarter ends, so
    what is here can be four months old. It is a floor on what was disclosed,
    not a statement of what is held today, and the payload says so in every
    response rather than only in the ones where it matters.
    """
    if investors_source is None:
        raise HTTPException(503, "The investor table is not available.")
    if not id or len(id) > 60:
        raise HTTPException(400, "Provide an investor id.")
    try:
        return to_native(investors_source.portfolio(id, period_end=period))
    except Exception as e:
        raise HTTPException(503, f"Could not read the holdings ledger: {str(e)[:110]}")


@app.get("/holders")
def company_holders(ticker: str, period: str = None):
    """
    The named holders of one company, served from the ledger.

    The same filing the Ownership pane reads, but already collected — so the
    stock page can say "Vijay Kedia holds 18.20% of this" without a network
    call, and link through to his other positions.
    """
    if holdings_store is None:
        return {"available": False, "holders": [],
                "message": "The holdings ledger is not available."}
    sym = (ticker or "").strip().upper()
    if not sym or len(sym) > 20:
        raise HTTPException(400, "Provide a valid ticker symbol.")
    try:
        rows = holdings_store.holders_of(sym, period_end=period)
    except Exception as e:
        raise HTTPException(503, f"Could not read the holdings ledger: {str(e)[:110]}")
    if not rows:
        return {"available": False, "symbol": sym, "holders": [],
                "message": ("No shareholding filing has been read for %s yet. "
                            "The ledger is built one company at a time." % sym)}
    # Which tracked investors appear on this register, so the page can link out.
    tracked = {}
    if investors_source is not None:
        for inv in investors_source.INVESTORS:
            if inv.get("kind") == "redirect":
                continue
            for k in investors_source.keys_for(inv):
                tracked[k] = {"id": inv["id"], "name": inv["name"]}
    for r in rows:
        who = tracked.get(r.get("holder_key")) or tracked.get(r.get("holder_base") or "")
        r["investor"] = who
    try:
        funds = holdings_store.funds_holding(sym)
    except Exception:
        funds = []
    return to_native({
        "available": True, "symbol": sym,
        "period_end": rows[0]["period_end"],
        "holders": rows,
        # The mutual-fund side of the same question, from a different source:
        # monthly rather than quarterly, and with no 1% floor.
        "funds": funds,
        # One entry per investor, not per matching row: Vijay Kedia appears on
        # Atul Auto's register twice, personally and through Kedia Securities.
        "tracked": list({h["investor"]["id"]: h["investor"]
                         for h in rows if h.get("investor")}.values()),
        "note": ("Only holders above 1% of the company are named in the filing, "
                 "so this is the disclosed part of the register, not all of it."),
    })


@app.post("/admin/holdings/repair")
def admin_holdings_repair(key: str = "",
                          x_admin_key: Optional[str] = Header(None, alias="X-Admin-Key")):
    """
    Remove rows an earlier build filed under a date that is not a quarter end.

    The crawler and the store both refuse those now, but a ledger collected
    before that fix still carries them — and one of them is enough to make
    every "current quarter" question return a period a single company filed
    for. Repeated calls are no-ops.
    """
    _require_admin(x_admin_key or key)
    if holdings_store is None:
        raise HTTPException(503, "The holdings ledger is not available.")
    removed = holdings_store.purge_non_quarter_rows()
    return to_native({"removed": removed,
                      "latest_period": holdings_store.latest_period(),
                      "note": ("Rows filed under a non-quarter date have been "
                               "removed." if removed else
                               "Nothing to repair.")})


@app.post("/admin/holdings/start")
def admin_holdings_start(key: str = "", quarters: int = 2,
                         x_admin_key: Optional[str] = Header(None, alias="X-Admin-Key")):
    """
    Start the sweep in the background and return at once.

    Filling the ledger is two thousand documents and well over an hour — far
    longer than any proxy between a browser and this instance will hold a
    request open, and longer than anybody can be expected to leave a tab open
    on a phone. So the work happens in a thread here and the page polls it.
    One at a time: a second sweep would double the request rate at NSE and the
    memory on a 512 MB box, and neither would finish sooner.
    """
    _require_admin(x_admin_key or key)
    if holdings_job is None:
        raise HTTPException(503, "The holdings crawler is not available.")
    return to_native(holdings_job.start(quarters=max(1, min(int(quarters), 8))))


@app.post("/admin/holdings/stop")
def admin_holdings_stop(key: str = "",
                        x_admin_key: Optional[str] = Header(None, alias="X-Admin-Key")):
    """Ask a running sweep to finish its current slice and stop."""
    _require_admin(x_admin_key or key)
    if holdings_job is None:
        raise HTTPException(503, "The holdings crawler is not available.")
    return to_native(holdings_job.stop())


@app.get("/admin/holdings/progress")
def admin_holdings_progress(key: str = "",
                            x_admin_key: Optional[str] = Header(None, alias="X-Admin-Key")):
    """
    How the sweep is getting on.

    Behind the admin key like the controls it reports on, even though the
    coverage it duplicates is public: it also carries whether a job failed and
    why, which is operational detail rather than a caveat a reader needs.
    """
    _require_admin(x_admin_key or key)
    if holdings_job is None:
        raise HTTPException(503, "The holdings crawler is not available.")
    return to_native(holdings_job.state())


@app.get("/investors/coverage")
def investors_coverage():
    """
    How much of the universe the ledger actually holds.

    Published rather than kept in the admin area because it is the honest
    caveat on everything above: a portfolio assembled from 300 companies read
    out of 2,000 is a sample, and a reader is entitled to know which.
    """
    if holdings_store is None:
        return {"available": False, "message": "The holdings ledger is not available."}
    out = {"available": True, "store": holdings_store.stats()}
    if investors_source is not None:
        try:
            out["aliases"] = investors_source.verify()
        except Exception:
            pass
    try:
        out["universe"] = len(holdings_crawl.universe()) if holdings_crawl else None
    except Exception:
        out["universe"] = None
    return to_native(out)


@app.post("/admin/holdings/crawl")
def admin_holdings_crawl(key: str = "", limit: int = 40, quarters: int = 4,
                         symbols: str = "",
                         x_admin_key: Optional[str] = Header(None, alias="X-Admin-Key")):
    """
    Read the next slice of companies into the holdings ledger.

    Driven by a scheduled workflow rather than a timer — see holdings_crawl for
    why. Bounded per call: a full sweep is two thousand documents from an
    exchange that throttles bursts, and it is meant to take many runs.

    The key may come in the X-Admin-Key header instead of the query string,
    and the header is what the workflow uses: a query parameter ends up in
    access logs, proxy logs and error reports, which is a poor place for the
    credential that can start a crawl.
    """
    _require_admin(x_admin_key or key)
    if holdings_crawl is None:
        raise HTTPException(503, "The holdings crawler is not available.")
    syms = [s.strip().upper() for s in (symbols or "").split(",") if s.strip()]
    try:
        return to_native(holdings_crawl.run(
            limit=max(1, min(int(limit), 300)),
            quarters=max(1, min(int(quarters), 12)),
            symbols=syms or None))
    except Exception as e:
        raise HTTPException(503, f"The crawl failed: {str(e)[:150]}")


@app.get("/admin/holdings/unclaimed")
def admin_holdings_unclaimed(key: str = "", min_pct: float = 1.0, limit: int = 60,
                             x_admin_key: Optional[str] = Header(None, alias="X-Admin-Key")):
    """
    Large named holders that no tracked investor claims.

    How the curated table grows without guesswork: rather than inventing alias
    spellings, look at what companies have actually filed. It is also how a
    misspelling in the table surfaces — the correct spelling shows up here,
    unclaimed, next to the name that should have matched it.
    """
    _require_admin(x_admin_key or key)
    if investors_source is None:
        raise HTTPException(503, "The investor table is not available.")
    return to_native({
        "unclaimed": investors_source.unknown_big_holders(
            min_pct=min_pct, limit=max(1, min(int(limit), 300))),
        "aliases": investors_source.verify(),
    })


@app.get("/funds")
def funds_list(month: str = None):
    """
    The fund houses whose monthly portfolio disclosure has been read.

    COVERAGE IS PART OF THE ANSWER. SEBI requires all 53 asset managers to
    publish, and AMFI lists them — but it aggregates nothing, so each pack has
    to be fetched from that AMC's own website and a good many build their
    download list in JavaScript. This returns what was actually read, and the
    count, rather than presenting a fraction of the industry as the whole of
    it.
    """
    if holdings_store is None:
        return {"available": False, "funds": [],
                "message": "The holdings ledger is not available."}
    try:
        packs = holdings_store.fund_packs(as_of=month)
        st = holdings_store.stats().get("funds", {})
    except Exception as e:
        raise HTTPException(503, f"Could not read the holdings ledger: {str(e)[:110]}")
    listed = 53
    return to_native({
        "available": bool(packs),
        "month": month or st.get("latest_month"),
        "months": st.get("months", []),
        "funds": packs,
        "read": len(packs),
        "listed_with_amfi": listed,
    })


@app.get("/fund")
def fund_portfolio(amc: str, month: str = None, min_pct: float = 0.0):
    """
    One fund house's listed-equity positions, across every scheme it runs.

    Only listed equity. A monthly pack carries the whole book — debentures,
    government securities, InvIT units, treasury bills — and the filter here is
    NSE's own equity list rather than a guess about the instrument. Rows whose
    ISIN is not in that list are counted as `unmapped` so the weights can be
    reconciled against the fund's real portfolio rather than quietly adding up
    to less than it holds.
    """
    if holdings_store is None:
        raise HTTPException(503, "The holdings ledger is not available.")
    if not amc or len(amc) > 40:
        raise HTTPException(400, "Provide a fund house id.")
    try:
        rows = holdings_store.fund_positions(amc, as_of=month, min_pct=min_pct)
        packs = [p for p in holdings_store.fund_packs(as_of=month)
                 if p["amc_id"] == amc]
    except Exception as e:
        raise HTTPException(503, f"Could not read the holdings ledger: {str(e)[:110]}")
    if not rows:
        return {"available": False, "amc_id": amc,
                "message": ("No monthly portfolio has been read for this fund "
                            "house yet.")}
    pack = packs[0] if packs else {}
    # One line per company, summed across the schemes that hold it — which is
    # what "the house owns" means — with the schemes kept underneath.
    by_symbol = {}
    for r in rows:
        key = r["symbol"] or r["isin"]
        a = by_symbol.setdefault(key, {
            "symbol": r["symbol"], "isin": r["isin"], "name": r["name"],
            "industry": r.get("industry"), "value_lakh": 0.0, "quantity": 0.0,
            # A row whose ISIN is not in NSE's equity list: another fund's
            # units, an unlisted holding, something listed only on BSE. Kept
            # and flagged rather than dropped, so the weights reconcile.
            "listed": bool(r["symbol"]),
            "schemes": []})
        a["value_lakh"] += float(r.get("value_lakh") or 0)
        a["quantity"] += float(r.get("quantity") or 0)
        a["schemes"].append({"scheme": r["scheme"], "pct_nav": r.get("pct_nav"),
                             "value_lakh": r.get("value_lakh")})
    positions = sorted([p for p in by_symbol.values() if p["listed"]],
                       key=lambda x: -x["value_lakh"])
    unlisted = sorted([p for p in by_symbol.values() if not p["listed"]],
                      key=lambda x: -x["value_lakh"])
    for p in positions + unlisted:
        p["value_lakh"] = round(p["value_lakh"], 2)
        p["value_cr"] = round(p["value_lakh"] / 100.0, 2)
        p["schemes"].sort(key=lambda s: -(s["value_lakh"] or 0))
        p["scheme_count"] = len(p["schemes"])
    return to_native({
        "available": True,
        "amc_id": amc,
        "name": pack.get("amc_name"),
        "month": pack.get("as_of") or month,
        "source": pack.get("source_url"),
        "positions": positions,
        "count": len(positions),
        "not_on_nse": unlisted,
        "schemes": pack.get("schemes"),
        "unmapped": pack.get("unmapped"),
        "notes": [
            "Listed equity only. Each percentage is that scheme's own "
            "weight; they are not added together.",
        ],
    })


@app.post("/admin/funds/ingest")
def admin_funds_ingest(key: str = "", limit: int = 4, amc: str = "",
                       url: str = "", force: bool = False,
                       x_admin_key: Optional[str] = Header(None, alias="X-Admin-Key")):
    """
    Read the next few fund houses' monthly packs.

    Bounded hard: each pack is a fifteen-megabyte download and a few seconds of
    parsing, and this may be running on a 512 MB instance. Each call continues
    the last — houses already read for the month, or tried within the day, are
    skipped — and `attempted: 0` means the sweep has caught up. `force` ignores
    that and takes the directory from the top.

    `amc` alone reads that one fund house (by AMFI id) now. `url` reads one
    workbook or zip directly, filed under `amc`, for a house whose download
    list cannot be discovered at all.
    """
    _require_admin(x_admin_key or key)
    if fund_portfolios is None:
        raise HTTPException(503, "The fund portfolio reader is not available.")
    try:
        if url:
            mapping, meta = fund_portfolios.isin_map()
            out = fund_portfolios.ingest_url(amc or "manual", None, url,
                                             mapping=mapping)
            out["isin_map"] = meta
            return to_native(out)
        if amc:
            found = [a for a in fund_portfolios.amc_directory()
                     if a["amc_id"] == amc.strip()]
            if not found:
                raise HTTPException(404, "AMFI lists no fund house with id %s." % amc[:12])
            mapping, meta = fund_portfolios.isin_map()
            out = fund_portfolios.ingest_amc(found[0], mapping=mapping)
            if holdings_store is not None:
                holdings_store.record_fund_try(found[0]["amc_id"], found[0]["name"],
                                               out["ok"], out.get("as_of"), out.get("note"))
            out["isin_map"] = meta
            return to_native(out)
        return to_native(fund_portfolios.run(limit=max(1, min(int(limit), 20)),
                                             due_only=not force))
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(503, f"The ingest failed: {str(e)[:150]}")


@app.get("/admin/funds/directory")
def admin_funds_directory(key: str = "",
                          x_admin_key: Optional[str] = Header(None, alias="X-Admin-Key")):
    """
    Every AMC AMFI lists, with what happened the last time the sweep tried it
    and the newest month read — the per-house coverage the nightly job's
    single line of totals cannot show.
    """
    _require_admin(x_admin_key or key)
    if fund_portfolios is None:
        raise HTTPException(503, "The fund portfolio reader is not available.")
    amcs = fund_portfolios.amc_directory()
    tries, latest = {}, {}
    if holdings_store is not None:
        try:
            tries = holdings_store.fund_tries()
            latest = holdings_store.fund_latest_by_amc()
        except Exception:
            pass
    for a in amcs:
        t = tries.get(a["amc_id"]) or {}
        a["latest_month"] = latest.get(a["amc_id"])
        a["last_try_utc"] = t.get("last_try_utc")
        a["last_ok"] = bool(t.get("ok")) if t else None
        a["last_note"] = t.get("note")
        a["per_amc_source"] = bool((fund_portfolios.source_for(a) or {}).get("fetch"))
    return to_native({"amcs": amcs, "want_month": fund_portfolios.expected_month(),
                      "read": sum(1 for a in amcs if a["latest_month"])})


@app.get("/wow-orders")
def wow_orders_feed(days: int = 7, refresh: bool = False):
    """
    Order wins, sized against the company that won them.

    "Rs 450 crore order" is a headline. "Rs 450 crore against a market value of
    Rs 3,700 crore" is a fact about the company, and that is what this returns.
    The order value is read out of the filed PDF, because the exchange headline
    almost never carries it.

    Orders whose value the company did not disclose are listed and clearly
    marked, never ranked, and never given an assumed number. The quarter block
    compares disclosed order inflow this fiscal quarter with the previous one,
    and says so when one of the two started before this service was recording.

    Answers at once with what has been read. Fetching and reading the filings
    happens on a thread started beside the answer; `reading` says it is
    working and `poll_seconds` tells an open page when to ask again.
    """
    if wow_orders is None:
        return {"available": False, "message": "The orders reader is not available."}
    try:
        payload = wow_orders.feed(days=max(1, min(days, 30)), refresh=bool(refresh))
        payload["quarter"] = wow_orders.quarter_comparison()
        return to_native(payload)
    except Exception as e:
        raise HTTPException(503, f"Could not read the orders: {str(e)[:110]}")


@app.get("/wow-orders/history")
def wow_orders_history(start: str = "", end: str = "", days: int = 30):
    """
    Order wins from the ledger for a date range, for the Order wins page's
    date filter when it reaches past the week the live feed holds. Either
    `start` and `end` (YYYY-MM-DD, at most a year apart) or the last `days`.
    Only what has already been read; nothing is fetched.
    """
    if wow_orders is None:
        return {"available": False, "message": "The orders reader is not available."}
    D, TD = _dt_mod.date, _dt_mod.timedelta
    today = _dt_mod.datetime.now(IST).date()
    try:
        hi = D.fromisoformat(end[:10]) if end else today
        lo = D.fromisoformat(start[:10]) if start else hi - TD(days=max(1, min(int(days), 366)) - 1)
    except ValueError:
        raise HTTPException(400, "Dates must be YYYY-MM-DD.")
    if lo > hi:
        lo, hi = hi, lo
    if (hi - lo).days > 366:
        lo = hi - TD(days=366)
    rows = wow_orders.history_rows(lo, hi)
    return to_native({"available": True, "threshold_pct": wow_orders.WOW_MIN_PCT,
                      "start": lo.isoformat(), "end": hi.isoformat(),
                      "recording_since": wow_orders.recording_since(),
                      "rows": rows})


@app.post("/jobs/wow-backfill")
def wow_backfill(days: int = 45, key: str = ""):
    """
    Walk the exchange archive and record order events this instance never saw.

    Admin-gated and bounded: a few hundred requests, so it belongs on a
    schedule or a one-off call, never in a page load.
    """
    _require_admin(key)
    if wow_orders is None:
        raise HTTPException(503, "The orders reader is not available.")
    return to_native(wow_orders.backfill(days=max(1, min(days, 120))))


@app.get("/concalls")
def concalls_recent(days: int = 14, limit: int = 40):
    """
    Earnings call transcripts filed recently: a written brief of each, the key
    calls first, and the counts taken from the transcript itself.

    Answers from the ledger at once. Finding transcripts, reading their PDFs
    and writing briefs all happen on a background thread started beside this
    answer, never inside it; `status.reading` says that thread is working and
    `poll_seconds` tells an open page when to ask again.

    A brief is written by a model and appears only when one is configured;
    when it is not, the response says so rather than passing the extraction
    off as a summary. Quotes in a brief are checked against the transcript.
    """
    if concall_source is None:
        return {"available": False, "message": "The transcript reader is not available."}
    try:
        concall_source.refresh_if_stale()
    except Exception:
        pass
    try:
        return to_native(concall_source.recent(days=max(1, min(days, 45)),
                                               limit=max(1, min(limit, 80))))
    except Exception as e:
        raise HTTPException(503, f"Could not read the transcripts: {str(e)[:110]}")


@app.post("/jobs/concalls")
def concalls_job(key: str = ""):
    """
    Start a pass of the transcript reader now, whatever its age. Admin-gated,
    for a schedule: without it a pass starts only when somebody opens the
    page. Returns at once; the pass runs behind it within the usual caps.
    """
    _require_admin(key)
    if concall_source is None:
        raise HTTPException(503, "The transcript reader is not available.")
    running = concall_source.refresh_if_stale(force=True)
    return to_native({"started": running, "status": concall_source.status()})


@app.get("/concall")
def concall_for_company(ticker: str, summary: bool = False):
    """
    One company's latest earnings call, and how it differed from the last one.

    `brief` carries the written brief when one is on file. `summary=true` asks
    for one to be written now if it is not: it is produced only when a model is
    configured and the hourly and daily limits allow, and it is kept, so asking
    again does not write it again.
    """
    if concall_source is None:
        return {"available": False, "message": "The transcript reader is not available."}
    if not ticker or len(ticker) > 20:
        raise HTTPException(400, "Provide a valid ticker symbol.")
    sym = ticker.strip().upper().replace(".NS", "").replace(".BO", "")
    try:
        try:
            concall_source.refresh_if_stale()
        except Exception:
            pass
        payload = concall_source.for_symbol(sym)
        if summary and payload.get("available"):
            text = None
            if payload.get("pdf"):
                try:
                    import filings_text
                    text = filings_text.cached(payload["pdf"])
                except Exception:
                    text = None
            payload["summary"] = concall_source.summarise(
                text or "", company=payload.get("company") or sym,
                quarter=payload.get("quarter") or "", pdf=payload.get("pdf") or "")
            if payload["summary"].get("available"):
                payload["brief"] = payload["summary"]["brief"]
        return to_native(payload)
    except Exception as e:
        raise HTTPException(503, f"Could not read the transcript: {str(e)[:110]}")


@app.get("/special")
def altaha_special(limit: int = 20):
    """
    Altaha Special — delivery-weighted momentum.

    Ranks on how much of a stock's advance happened on days when volume was
    actually DELIVERED rather than churned intraday. The delivery share is
    published by NSE per stock per day and does not exist in any OHLCV feed,
    which is the whole point: it is a signal the rest of the market's tooling
    cannot see.
    """
    if special_engine is None:
        raise HTTPException(503, "The Special engine is not loaded on this instance.")
    try:
        return to_native(special_engine.rank_universe(limit=max(5, min(int(limit), 50))))
    except Exception as e:
        raise HTTPException(503, f"Delivery data unavailable: {type(e).__name__}")


@app.get("/delivery")
def delivery_daily(ticker: str, days: int = 60):
    """
    One company's delivery record, session by session.

    The share of each day's traded volume that was actually DELIVERED into
    somebody's demat account rather than bought and sold again before the
    close. NSE publishes it per stock per day in the full bhavcopy; no OHLCV
    feed carries it.

    Read from the same panel /special ranks on, so the stock page and the book
    can never quote different delivery figures for the same session.

    NSE equity series only. A US ticker, a non-EQ series or a stock too thin
    to be retained comes back available:false with which of those it is, not
    an error — a reader who searched a small cap has not done anything wrong.
    """
    if special_engine is None:
        raise HTTPException(503, "The delivery engine is not loaded on this instance.")
    sym = ticker.strip().upper().replace(".NS", "").replace(".BO", "")
    try:
        return to_native(special_engine.daily_delivery(sym, days=days))
    except Exception as e:
        raise HTTPException(503, f"Delivery data unavailable: {type(e).__name__}")


@app.get("/delivery/trends")
def delivery_trends(min_turnover_cr: float = 10.0, limit: int = 40):
    """
    Where delivery is running above a stock's own normal — in the latest
    session, across the week, and quietly over a month — with the market's own
    delivered share and the industries the rupees are going to.

    The reading /special cannot give: that book looks back a year and skips
    the most recent month on purpose, so nothing that happened this week can
    appear in it. This compares each stock only with itself, on the same panel
    /delivery and /special read, so the three never disagree about a session.
    """
    if special_engine is None:
        raise HTTPException(503, "The delivery engine is not loaded on this instance.")
    try:
        return to_native(special_engine.delivery_trends(
            min_turnover_cr=min_turnover_cr, limit=limit))
    except Exception as e:
        raise HTTPException(503, f"Delivery data unavailable: {type(e).__name__}")


# ---------------------------------------------------------------------------
# Money Flow
#
# Where institutional money is moving: NSDL's fortnightly FPI flow by sector,
# NSE's daily FII/DII figures, sector rotation against the Nifty 50 and
# stock-level accumulation. Every endpoint is a read of what the evening job
# stored (money_flow.py); nothing here fetches from NSDL or NSE in a request.
# ---------------------------------------------------------------------------

@app.get("/moneyflow")
def moneyflow_overview():
    """
    The Money Flow page in one payload: the FII/DII chart, the FPI heatmap,
    the rotation chart and every sector's card with its score and the three
    parts it is made of.
    """
    if money_flow is None:
        raise HTTPException(503, "Money Flow is not loaded on this instance.")
    try:
        data = money_flow.overview()
        # Overlay in-memory Altaha Score v4 onto accumulation & distribution stocks (0 extra I/O).
        ins = (data or {}).get("insights") if isinstance(data, dict) else None
        if ins:
            scan_rows = ((_state.get("payload") or {}).get("factor_universe")
                         or (_state.get("payload") or {}).get("rankings") or [])
            if scan_rows:
                smap = {}
                for r in scan_rows:
                    sym = str(r.get("symbol") or "").strip().upper().replace(".NS", "").replace(".BO", "")
                    sc = r.get("position_score")
                    if sc is None:
                        sc = r.get("final_factor_score")
                    if sc is None:
                        sc = r.get("invest_score")
                    if sym and sc is not None:
                        smap[sym] = int(round(float(sc)))
                if smap:
                    for bucket in ("leaders", "distribution"):
                        for row in ins.get(bucket) or []:
                            if row.get("symbol") in smap:
                                row["altaha_score"] = smap[row["symbol"]]
        return to_native(data)
    except Exception as e:
        raise HTTPException(503, f"Money Flow unavailable: {type(e).__name__}")


@app.get("/moneyflow/live")
def moneyflow_live(force: bool = False):
    """Live intraday sector flow pulse (Dhan), cross-asset macro cues & F&O OI positioning."""
    if money_flow is None:
        raise HTTPException(503, "Money Flow is not loaded on this instance.")
    try:
        return to_native(money_flow.live_pulse(
            sector_overview_fn=lambda: SS.overview("1D", with_stocks=True),
            force=bool(force),
        ))
    except Exception as e:
        raise HTTPException(503, f"Money Flow live pulse unavailable: {type(e).__name__}")


@app.get("/moneyflow/brief")
def moneyflow_brief():
    """Four figures for the Market page's card. The page itself is /moneyflow."""
    if money_flow is None:
        return {"available": False, "message": "Money Flow is not loaded on this instance."}
    try:
        return to_native(money_flow.brief())
    except Exception as e:
        raise HTTPException(503, f"Money Flow unavailable: {type(e).__name__}")


@app.get("/moneyflow/status")
def moneyflow_status():
    """What the store holds, the last runs of each job and what they said."""
    if money_flow is None:
        return {"available": False, "error": "Money Flow is not loaded on this instance."}
    try:
        return to_native(money_flow.status())
    except Exception as e:
        raise HTTPException(503, f"Money Flow status unavailable: {type(e).__name__}")


@app.get("/moneyflow/sector/{slug}")
def moneyflow_sector(slug: str):
    """One sector: its card, two years of FPI fortnights, and the stocks
    inside it showing the most accumulation."""
    if money_flow is None:
        raise HTTPException(503, "Money Flow is not loaded on this instance.")
    if not slug or len(slug) > 80:
        raise HTTPException(400, "Provide a sector.")
    try:
        out = money_flow.sector_detail(slug)
    except Exception as e:
        raise HTTPException(503, f"Money Flow unavailable: {type(e).__name__}")
    if out is None:
        raise HTTPException(404, "No such sector.")
    return to_native(out)


@app.post("/admin/moneyflow/run")
def admin_moneyflow_run(job: str = "daily", key: str = "", limit: int = 40, months: int = 0,
                        x_admin_key: Optional[str] = Header(None, alias="X-Admin-Key")):
    """
    Run one Money Flow job and return what each step did.

      daily      index closes, FII/DII, deals, any new NSDL report, the scores
      backfill   one bounded slice of history; call until `remaining` is 0
      recompute  the scores only, from what is stored

    Driven by the money-flow workflow. Idempotent: a second call the same
    evening writes nothing it has already written.
    """
    _require_admin(x_admin_key or key)
    if money_flow is None:
        raise HTTPException(503, "Money Flow is not loaded on this instance.")
    job = (job or "daily").strip().lower()
    if job not in ("daily", "backfill", "recompute"):
        raise HTTPException(400, "job is daily, backfill or recompute.")
    try:
        if job == "backfill":
            out = money_flow.run_backfill(months=(months or None), limit=max(1, min(int(limit), 200)))
        elif job == "recompute":
            out = money_flow.run_recompute()
        else:
            out = money_flow.run_daily()
    except Exception as e:
        raise HTTPException(503, f"The Money Flow job failed: {str(e)[:200]}")
    return to_native(out)


@app.get("/special/status")
def altaha_special_status():
    """Whether the delivery cache is deep enough to rank anything, and why not."""
    if special_engine is None:
        return {"ready": False, "error": "engine not loaded"}
    return to_native(special_engine.status())


@app.post("/special/refresh")
def altaha_special_refresh(days_back: int = 420, key: str = "",
                           x_admin_key: Optional[str] = Header(None, alias="X-Admin-Key")):
    """
    Extend the delivery cache. Incremental — it fetches only the sessions it is
    missing, so the first call is slow and every later one is quick.

    Behind the admin key because it walks a few hundred NSE files and a public
    button that does that is a public button that gets the instance blocked.
    """
    _require_admin(x_admin_key or key, message="admin key required")
    if special_engine is None:
        raise HTTPException(503, "The Special engine is not loaded on this instance.")
    return to_native(special_engine.refresh(days_back=max(30, min(int(days_back), 1100))))


@app.get("/leaderboard")
def leaderboard(limit: int = 5, board: str = "main"):
    """The scan's top names. board=main (the default) is NSE and BSE main
    board; board=sme is the NSE SME and BSE SME list, ranked apart."""
    p = _state["payload"]
    if not p:
        return {"available": False, "status": _state["status"],
                "message": "No ranking generated yet."}
    sme = str(board or "").lower() == "sme"
    return {
        "board": "sme" if sme else "main",
        "scored_by_board": p.get("scored_by_board"),
        "available": True,
        "status": _state["status"],
        "scanned_at": p.get("scanned_at"),
        "universe_size": p.get("universe_size"),
        "scored": p.get("scored"),
        "methodology": p.get("methodology"),
        "rankings": (p.get("sme_rankings") if sme else p.get("rankings", []) or [])[: max(1, min(limit, 25))],
        "disclaimer": DISCLAIMER,
    }


# Portfolio jobs share bounded executors across requests on the 512 MB service.
# Slow providers may finish after a deadline, but cannot grow a new pool per job.
import portfolio_intelligence as PI
from datetime import datetime, timezone
from concurrent.futures import wait

_pf_workers = ThreadPoolExecutor(max_workers=PF_WORKERS, thread_name_prefix="portfolio")
_pf_enrichment = ThreadPoolExecutor(max_workers=2, thread_name_prefix="portfolio-enrichment")
_pf_jobs = {}
_pf_lock = threading.Lock()
PF_JOB_TTL = 900
PF_ANALYSIS_TIMEOUT = 100
PF_SCORE_GRACE = 45      # most extra seconds spent waiting for on-request scores
PF_MAX_ACTIVE = 2
PF_MAX_JOBS = 20


def _pf_inputs(payload, limit=MAX_HOLDINGS):
    holdings = payload.get("holdings")
    if not isinstance(holdings, list) or not holdings or len(holdings) > limit:
        raise HTTPException(400, f"Provide 1 to {limit} holdings.")
    if payload.get("policy") is not None and not isinstance(payload["policy"], dict):
        raise HTTPException(400, "Policy must be an object.")
    # Coalesce tax lots for concentration, preserving partial cost coverage by
    # withholding average cost if any lot is missing it.
    merged = {}
    import re
    for item in holdings:
        if not isinstance(item, dict):
            raise HTTPException(400, "Each holding must be an object.")
        symbol = str(item.get("symbol") or "").strip().upper()
        symbol = re.sub(r"\.NS$", "", symbol)
        if not re.fullmatch(r"[A-Z0-9][A-Z0-9&-]{0,24}", symbol):
            raise HTTPException(400, "Use an NSE symbol without a foreign exchange suffix.")
        qty = PI.number(item.get("qty"))
        raw_buy = item.get("buy_price")
        buy = PI.number(raw_buy)
        if qty is None or not 0 < qty <= 1e12:
            raise HTTPException(400, f"{symbol}: quantity must be positive and finite.")
        if raw_buy not in (None, "") and (buy is None or not 0 < buy <= 1e12):
            raise HTTPException(400, f"{symbol}: purchase price must be positive or omitted.")
        raw_date = str(item.get("buy_date") or "").strip()[:10]
        bdate = raw_date if re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw_date) else None
        row = merged.setdefault(symbol, {"symbol":symbol, "qty":0., "_cost":0., "_complete":True, "buy_date":None})
        row["qty"] += qty
        row["_cost"] += qty*buy if buy is not None else 0.
        row["_complete"] = row["_complete"] and buy is not None
        if bdate and (row["buy_date"] is None or bdate < row["buy_date"]):
            row["buy_date"] = bdate
    return [{"symbol":r["symbol"], "qty":r["qty"],
             "buy_price":r["_cost"]/r["qty"] if r["_complete"] else None,
             "buy_date":r["buy_date"]} for r in merged.values()]


def _pf_industries():
    """{symbol: industry} from the one market-wide classifier (industry.py),
    so a holding and a switch idea are named by the same scheme. Empty when
    the stores are unavailable: the plan then offers fewer switches, never a
    wrong one."""
    try:
        import industry
        return industry.classification()[1] or {}
    except Exception:
        return {}


def _pf_disclaimer():
    """The portfolio review makes calls (action_plan.py), so the site-wide
    "never a recommendation" sentence would be false on it. Its own disclaimer
    says what the calls are and that Altaha is not SEBI-registered."""
    try:
        import action_plan
        return action_plan.DISCLAIMER
    except Exception:                                       # pragma: no cover
        return DISCLAIMER


def _pf_cached_on_request(symbol):
    """A score already ranked on request against today's cohort, or None.
    Cache only: never starts a computation."""
    if _on_request is None or score_on_request is None:
        return None
    try:
        cohort = score_on_request.cohort_of(_state.get("payload"))
        v4 = _on_request.cached(symbol, cohort[1]) if cohort else None
    except Exception:
        return None
    return v4 if v4 and "position" in v4 else None


def _pf_collect_scores(rows, deadline):
    """Wait, within the review's own deadline, for the holdings whose score
    was still being computed when their research finished.

    A holding outside the scan's cohort is ranked on request, two at a time,
    and each one only waited four seconds — so in a portfolio of mostly
    smaller companies most of them came back unscored, and the plan told the
    reader to "check back after the next scan" for a number that was ready a
    few seconds later. The request is single-flight, so asking again joins
    the computation already running instead of starting another."""
    for row in rows:
        if row.get("composite") is not None or not row.pop("score_pending", False):
            continue
        left = deadline - time.monotonic()
        if left <= 0.5:
            row["score_pending"] = True
            continue
        try:
            v4 = _on_request.join(row["symbol"], _state.get("payload"), wait=left) if _on_request else None
        except Exception:
            v4 = None
        if v4 and "position" in v4:
            row.update(composite=PI.number(v4["position"].get("final_score")), altaha_score_v4=v4,
                       score_source="ranked on request against the scan cohort")
        elif time.monotonic() >= deadline - 0.5:
            row["score_pending"] = True         # still running: say so, not "next scan"
    return rows


def _pf_row(item, scan_row=None, quote=None, checked_at=None):
    scan_row, quote = scan_row or {}, quote or {}
    qprice = PI.number(quote.get("ltp"))
    price = qprice if qprice is not None and qprice > 0 else PI.number(scan_row.get("price"))
    v4 = scan_row.get("altaha_score_v4") or {}
    if "position" not in v4:
        v4 = _pf_cached_on_request(item["symbol"]) or v4
    score = PI.number(v4.get("position", {}).get("final_score"))
    sec, src = sectors.resolve_sector(item["symbol"], scan_row)
    buy, qty = item.get("buy_price"), item["qty"]
    return {"symbol":item["symbol"], "name":scan_row.get("name") or item["symbol"],
            "qty":qty, "buy_price":buy, "buy_date":item.get("buy_date"), "price":price,
            "value":round(price*qty, 2) if price is not None and price > 0 else None,
            "cost":round(buy*qty, 2) if buy is not None else None,
            "sector":sec, "sector_source":src, "composite":score,
            "altaha_score_v4":v4, "technical":scan_row.get("technical"),
            "fundamental":scan_row.get("fundamental"), "setup":scan_row.get("setup"),
            "price_source":"Dhan quote (exchange time unavailable)" if qprice is not None and qprice > 0 else "Universe scan",
            "price_as_of":None if qprice is not None and qprice > 0 else checked_at,
            "price_checked_at":datetime.now(timezone.utc).isoformat(),
            "score_as_of":checked_at,
            "market_cap_bucket":None,
            "market_cap_note":"Official size classification unavailable; scan-relative size buckets are not SEBI classifications.",
            "error":None if price is not None and price > 0 else "Price unavailable", "warnings":[]}


def _analyse_holding(item, cached=None):
    # The initial quote/scan valuation survives a history or scoring failure.
    row = dict(cached or _pf_row(item))
    try:
        import listings as _listings      # a BSE-only company is CODE.BO
        sym, t, hist = resolve(_listings.ticker_key(item["symbol"]))
        if not sym.endswith((".NS", ".BO")):
            raise ValueError("Only INR NSE and BSE listings are supported")
        price = PI.number(hist["Close"].iloc[-1])
        if price is not None and price > 0 and row.get("price_source") != "Dhan quote (exchange time unavailable)":
            row.update(price=price, value=round(item["qty"]*price,2), error=None,
                       price_source=hist.attrs.get("price_source", "Historical close (source unavailable)"),
                       price_as_of=str(hist.index[-1]) if hasattr(hist.index[-1], "date") else None)
        row["_history"] = hist
    except Exception:
        row["warnings"] = ["History unavailable; retained available quote or dated scan valuation."]
        return row
    try:
        tech = technical_score(hist)
        row.update(technical=tech.get("score"), technical_extras=tech.get("extras") or {},
                   technical_checks=tech.get("checks") or [])
        closes = hist['Close'].dropna()
        row['moving_averages'] = {str(n):round(100*(float(closes.iloc[-1])/float(closes.tail(n).mean())-1),2)
                                  for n in (20,50,200) if len(closes) >= n and closes.tail(n).mean() > 0}
        # Today's move, for the winners-and-losers board: the last close
        # against the one before it, from the same history the price came from.
        if len(closes) >= 2 and float(closes.iloc[-2]) > 0:
            row['day_change_pct'] = round(100*(float(closes.iloc[-1])/float(closes.iloc[-2])-1), 2)
        row['trend'] = 'Above 200-day average' if row['moving_averages'].get('200',0) > 0 else 'Below 200-day average' if '200' in row['moving_averages'] else 'Insufficient history'
    except Exception:
        row['warnings'] = row.get('warnings', []) + ['Technical scoring unavailable; position valuation retained.']
    try:
        fin, bs, cf, info = fundamentals(sym, t)
        fund = fundamental_score(fin, bs, cf, info)
        sec, source = sectors.resolve_sector(item['symbol'], info)
        row.update(name=info.get('longName') or info.get('shortName') or row['name'],
                   sector=sec, sector_source=source, industry=info.get('industry'), fundamental=fund.get('score'),
                   fundamental_extras=fund.get('extras') or {}, fundamental_checks=fund.get('checks') or [],
                   fundamental_source='Provider annual statements; Altaha v4 factors use the dated universe scan / XBRL',
                   valuation={'pe':PI.number(info.get('trailingPE')), 'pb':PI.number(info.get('priceToBook')),
                              'market_cap':PI.number(info.get('marketCap'))})
    except Exception:
        row['warnings'] = row.get('warnings', []) + ['Fundamental enrichment unavailable.']
        info = {}
    # A holding outside the scan's cohort is scored on request against it —
    # the same number it would have had inside the scan (score_on_request.py).
    # Without a score a holding cannot get a call in the action plan. A short
    # wait: a portfolio of fifty must not spend its deadline here, and a score
    # still being computed lands in the cache for the next run.
    if row.get('composite') is None:
        try:
            v4 = _v4_for(sym, t, hist, info if isinstance(info, dict) else {}, wait=4)
            if 'position' in v4:
                row.update(composite=PI.number(v4['position'].get('final_score')), altaha_score_v4=v4,
                           score_source='ranked on request against the scan cohort')
            elif v4.get('pending'):
                row['score_pending'] = True     # collected before the final report
        except Exception:
            pass
    return row


def _pf_news(holdings):
    items, status = [], {}
    try:
        # In-memory indexed joins, no per-holding network request. Do not cap
        # the global filing list before matching, which loses small holdings.
        for h in holdings:
            feed = ann.feed(limit=30, min_importance='low', symbol=h['symbol'])
            for raw in feed.get('rows') or []:
                item = dict(raw)
                url = item.get('pdf') or ''
                item['source'] = 'NSE filing' if 'nseindia' in url else 'BSE filing' if 'bseindia' in url else 'Exchange filing'
                items.append(item)
            status['filings'] = {'last_poll':feed.get('last_poll'), 'error':feed.get('error'), 'first_load':feed.get('first_load')}
    except Exception:
        status['filings'] = {'error':'Filing cache unavailable'}
    try:
        # One bulk cache read. Freshness is recalculated from published dates.
        items.extend(press.feed(limit=500, max_age_hours=168))
        status['press'] = press.status()
    except Exception:
        status['press'] = {'error':'Press cache unavailable'}
    return items, status


def _pf_sweep():
    now = time.time()
    with _pf_lock:
        for jid in [k for k,v in _pf_jobs.items() if v['status'] != 'running' and now-v.get('touched',now) > PF_JOB_TTL]:
            _pf_jobs.pop(jid, None)


def _pf_run(job_id, holdings, policy):
    scan = _state.get('payload') or {}
    scan_map = {r['symbol']:r for r in scan.get('factor_universe') or scan.get('rankings') or []}
    rows = [_pf_row(h, scan_map.get(h['symbol']), checked_at=scan.get('scanned_at')) for h in holdings]
    def publish(stage, report, done, final=False):
        report['stage'] = stage
        report['disclaimer'] = _pf_disclaimer()
        with _pf_lock:
            job = _pf_jobs.get(job_id)
            if job is not None:
                job.update(status='done' if final else 'running', report=to_native(report),
                           stage=stage, done=done, revision=job.get('revision',0)+1, touched=time.time())
    try:
        inds = _pf_industries()
        publish('Cached valuation', build_report(rows, scan, policy, industries=inds), 0)
        # Quotes are batched; their timeout cannot consume the report deadline.
        def quotes():
            import dhan_source
            return dhan_source.bulk_quotes([h['symbol'] for h in holdings]) if dhan_source.configured() else {}
        quote_task = _pf_enrichment.submit(quotes)
        ready, _ = wait([quote_task], timeout=8)
        try:
            quote_data = quote_task.result() if ready else {}
        except Exception:
            quote_data = {}
        rows = [_pf_row(h, scan_map.get(h['symbol']), quote_data.get(h['symbol']), scan.get('scanned_at')) for h in holdings]
        publish('Prices & scores', build_report(rows, scan, policy, industries=inds), 0)
        pending = {_pf_workers.submit(_analyse_holding, h, r):i for i,(h,r) in enumerate(zip(holdings, rows))}
        sector_task = _pf_enrichment.submit(sectors.momentum)
        deadline = time.monotonic()+PF_ANALYSIS_TIMEOUT
        histories, done = {}, 0
        while pending and time.monotonic() < deadline:
            ready, _ = wait(pending, timeout=min(1, max(0,deadline-time.monotonic())))
            for future in ready:
                i = pending.pop(future)
                try:
                    row = future.result()
                    history = row.pop('_history', None)
                    if history is not None: histories[row['symbol']] = history
                    rows[i] = row
                except Exception:
                    rows[i]['warnings'].append('Holding enrichment failed; available valuation retained.')
                done += 1
            with _pf_lock:
                if job_id in _pf_jobs: _pf_jobs[job_id].update(done=done, stage='Holding research', touched=time.time())
        for future,i in pending.items():
            future.cancel()
            rows[i]['warnings'].append('Enrichment deadline reached; available valuation retained. Retry to refresh.')
        if any(r.get('score_pending') for r in rows):
            with _pf_lock:
                if job_id in _pf_jobs: _pf_jobs[job_id].update(stage='Scoring holdings outside the scan', touched=time.time())
            _pf_collect_scores(rows, time.monotonic() + min(12, PF_SCORE_GRACE))
        try:
            sector_data = sector_task.result(timeout=0) if sector_task.done() else {'available':False, 'message':'Sector index enrichment timed out; allocation proxy remains available.'}
        except Exception:
            sector_data = {'available':False, 'message':'Sector index data unavailable.'}
        items, status = _pf_news(holdings)
        # The Nifty 50 series the sector overlay already downloaded. Handed in
        # rather than fetched inside the report so the analytics stay pure and
        # a failed index download costs only beta and capture.
        try:
            benchmark_history = sectors.benchmark_closes()
        except Exception:
            benchmark_history = None
        report = build_report(rows, scan, policy, sector_data, histories=histories, news_items=items,
                              news_status=status, benchmark_history=benchmark_history, industries=inds)
        report['enrichment_incomplete'] = bool(pending)
        publish('Complete' if not pending else 'Complete with unavailable enrichment', report, done, True)
    except Exception:
        # A final enrichment error must never discard the earlier basic report.
        with _pf_lock:
            job = _pf_jobs.get(job_id)
            if job:
                if job.get('report'):
                    job['report']['enrichment_incomplete'] = True
                    job['report'].setdefault('data_quality',{}).setdefault('warnings',[]).append('Enrichment failed. Earlier valuation retained; retry for a fresh review.')
                    job.update(status='done', revision=job.get('revision',0)+1, touched=time.time())
                else:
                    job.update(status='error', error='Portfolio analysis unavailable. Please retry.', touched=time.time())


@app.post('/portfolio/cas/parse')
def portfolio_cas_parse(payload: dict = Body(...)):
    """Decrypt & parse a CDSL / NSDL / MFCentral CAS PDF strictly in memory
    for Retail Portfolio Review. Neither the file nor password is ever stored."""
    import wealth_cas as WC
    p = payload if isinstance(payload, dict) else {}
    try:
        res = WC.parse_cas_base64(p.get('pdf_base64') or '', p.get('password') or '')
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception:
        raise HTTPException(400, 'Could not read that CAS PDF. Check the password (usually your PAN in UPPERCASE).')
    return to_native(res)


@app.post('/portfolio/start')
def portfolio_start(payload: dict = Body(...), authorization: Optional[str] = Header(None)):
    _require_pro(authorization, "The portfolio action plan")
    holdings = _pf_inputs(payload)
    policy = clean_policy(payload.get('policy'))
    _pf_sweep()
    with _pf_lock:
        if sum(j['status'] == 'running' for j in _pf_jobs.values()) >= PF_MAX_ACTIVE:
            raise HTTPException(429, 'Portfolio analysis is busy. Please retry shortly.')
        if len(_pf_jobs) >= PF_MAX_JOBS:
            finished = [k for k,v in _pf_jobs.items() if v['status'] != 'running']
            if finished: _pf_jobs.pop(min(finished,key=lambda k:_pf_jobs[k]['touched']))
        job_id = uuid.uuid4().hex
        _pf_jobs[job_id] = {'status':'running', 'done':0, 'total':len(holdings), 'report':None,
                            'error':None, 'stage':'Starting', 'revision':0, 'touched':time.time()}
    threading.Thread(target=_pf_run,args=(job_id,holdings,policy),daemon=True).start()
    return {'job_id':job_id, 'total':len(holdings), 'policy':policy}


@app.get('/portfolio/status')
def portfolio_status(job: str):
    with _pf_lock:
        state = _pf_jobs.get(job)
        if state is None: raise HTTPException(404, 'That analysis expired. Run it again.')
        state['touched'] = time.time()
        return dict(state)


@app.post('/portfolio')
def portfolio(payload: dict = Body(...), authorization: Optional[str] = Header(None)):
    _require_pro(authorization, "The portfolio action plan")
    # Backward-compatible synchronous result with the same arithmetic / contract.
    holdings = _pf_inputs(payload,20)
    scan = _state.get('payload') or {}
    scan_map = {r['symbol']:r for r in scan.get('factor_universe') or scan.get('rankings') or []}
    cached = [_pf_row(h,scan_map.get(h['symbol']),checked_at=scan.get('scanned_at')) for h in holdings]
    tasks = [_pf_workers.submit(_analyse_holding,h,r) for h,r in zip(holdings,cached)]
    ready,_ = wait(tasks,timeout=PF_ANALYSIS_TIMEOUT)
    rows,histories = [],{}
    for future,fallback in zip(tasks,cached):
        try: row = future.result() if future in ready else fallback
        except Exception: row = fallback
        if future not in ready: future.cancel()
        history = row.pop('_history',None)
        if history is not None: histories[row['symbol']] = history
        rows.append(row)
    items,status = _pf_news(holdings)
    try:
        benchmark_history = sectors.benchmark_closes()
    except Exception:
        benchmark_history = None
    report = build_report(rows,scan,payload.get('policy'),histories=histories,news_items=items,
                          news_status=status,benchmark_history=benchmark_history,industries=_pf_industries())
    report['disclaimer'] = _pf_disclaimer()
    return to_native(report)


@app.get("/news/press")
def news_press(limit: int = 30, sector: str = "", symbol: str = ""):
    """
    Financial-press headlines, matched to sectors and symbols.

    Kept deliberately separate from /announcements, which is the exchange feed.
    A journalist's rewrite of a filing is not the filing, and nothing in this
    feed influences a score or an alert threshold.
    """
    try:
        syms = [symbol] if symbol else None
        return {"rows": press.feed(limit=limit, symbols=syms, sector=sector),
                "kind": "press",
                "disclaimer": ("Reporting about events, not the events themselves. "
                               "For the primary source see /announcements.")}
    except Exception as e:
        raise HTTPException(503, f"Press feed unavailable: {str(e)[:120]}")


@app.get("/news/status")
def news_status():
    """Which press sources are answering, and how stale the cache is."""
    try:
        return press.status()
    except Exception as e:
        raise HTTPException(503, f"Press status unavailable: {str(e)[:120]}")


@app.get("/index/catalog")
def index_catalog():
    import index_explorer as explorer
    return explorer.catalog()


@app.get("/index/composition")
def index_composition(index: str, level: str = "sector"):
    import index_explorer as explorer
    try:
        return explorer.composition(index, level)
    except ValueError as e:
        raise HTTPException(422, str(e))


@app.get("/index/performance")
def index_performance(index: str, window: str = "1D"):
    import index_explorer as explorer
    try:
        return explorer.performance(index, window)
    except ValueError as e:
        raise HTTPException(422, str(e))


@app.get("/sector/benchmarks")
def sector_benchmarks(window: str = "1D"):
    """Published NSE index returns for the homepage benchmark snapshot."""
    import sector_benchmarks as benchmarks
    try:
        return benchmarks.overview(window)
    except Exception:
        raise HTTPException(503, "NSE benchmark data is temporarily unavailable.")


@app.get("/sector/overview")
def sector_overview(window: str = "1D", stocks: bool = False):
    """
    Every sector ranked by strength relative to the Nifty 50.

    `stocks=1` also returns the constituents behind each sector, sorted best to
    worst. They come from the same bulk quote the aggregate was computed from,
    so asking for them costs one extra field rather than one extra request —
    and it is always the next thing a reader wants: not "materials is up 1.4%"
    but "which names in materials are doing that".
    """
    try:
        return SS.overview(window, with_stocks=bool(stocks))
    except Exception as e:
        raise HTTPException(503, f"Sector data unavailable: {str(e)[:120]}")


@app.get("/sector/story")
def sector_story(sector: str, window: str = "1D"):
    """Why one sector moved: contributors, breadth, and the filings behind it."""
    try:
        return SS.story(sector, window)
    except Exception as e:
        raise HTTPException(503, f"Sector story unavailable: {str(e)[:120]}")


@app.get("/market/heatmap")
def market_heatmap(force: bool = False):
    """Live Finviz-style NSE Market Heatmap: 11 sectors & flagship stocks sized by
    market cap and enriched with live 1D move, Altaha Score v4, and 12M trend."""
    try:
        import heatmap as HM
        p = _state.get("payload") or {}
        scan_rows = p.get("factor_universe") or p.get("rankings") or []
        return to_native(HM.cached_heatmap(
            lambda: SS.overview("1D", with_stocks=True),
            scan_rows=scan_rows,
            force=bool(force),
        ))
    except Exception as e:
        raise HTTPException(503, f"Heatmap unavailable: {str(e)[:120]}")


@app.get("/sectors")
def sector_momentum(force: bool = False):
    """
    Sector index returns and relative strength versus the Nifty 50.

    Standalone so the Sector view can render before any holdings are entered,
    and so the six-hour cache gets warmed by the first visitor rather than by
    the first person to run a portfolio.
    """
    try:
        return to_native(sectors.momentum(force=force))
    except Exception:
        raise HTTPException(503, "Sector indices are unavailable right now.")


# ---------------------------------------------------------------------------
# The daily digest
#
# Content first, delivery later. This renders exactly what a subscriber would
# receive so it can be read, argued with and fixed BEFORE there is a mailing
# list, a scheduler or a per-message bill attached to it. An email nobody
# would open is cheaper to discover here than after it has been sent to five
# hundred inboxes.
#
# Holdings arrive in the query string — SYMBOL:QTY:AVG, comma separated —
# because there is nowhere to save them yet. When accounts exist this endpoint
# reads the same digest from a user's stored portfolio and nothing else about
# it changes.
# ---------------------------------------------------------------------------

def _parse_holdings(spec: str) -> list:
    """"INFY:10:1400,TCS:5" -> rows. Quantity required, average price optional."""
    out = []
    for chunk in (spec or "").split(","):
        bits = [b.strip() for b in chunk.split(":") if b.strip() != ""]
        if not bits:
            continue
        row = {"symbol": bits[0]}
        if len(bits) > 1:
            try:
                row["qty"] = float(bits[1])
            except ValueError:
                continue
        else:
            row["qty"] = 1
        if len(bits) > 2:
            try:
                row["avg_price"] = float(bits[2])
            except ValueError:
                pass
        out.append(row)
    return out


# ---------------------------------------------------------------------------
# Accounts
#
# Bearer tokens rather than cookies: the site is altahascreener.in and this API
# is on onrender.com, so a session cookie would need SameSite=None, credentialed
# CORS with an explicit origin allowlist in place of the "*" above, and a CSRF
# story. A token in an Authorization header sidesteps all of it, and no other
# site's page can attach it to a request.
# ---------------------------------------------------------------------------

def _bearer(authorization: Optional[str]) -> str:
    if not authorization:
        return ""
    parts = authorization.split(None, 1)
    return parts[1].strip() if len(parts) == 2 and parts[0].lower() == "bearer" else ""


def _require_user(authorization: Optional[str]):
    import accounts
    user = accounts.user_for_session(_bearer(authorization))
    if not user:
        raise HTTPException(401, "Sign in to use this.")
    return user


def _require_pro(authorization: Optional[str], what: str = "This"):
    """The paid-plan check for a Pro feature (pro_billing.py).

    While PRO_BILLING_ENFORCE is off this asks for nothing and returns None,
    so the feature is as open as it was during the founding beta. Switched
    on, it wants a session (401) with a Pro period that has not run out (402).
    This is the check itself, on the server: what the page hides or shows is
    only presentation."""
    import pro_billing
    if not pro_billing.enforced():
        return None
    user = _require_user(authorization)
    try:
        paid = pro_billing.is_pro(user["id"])
    except Exception as e:
        raise HTTPException(503, f"Your plan could not be checked just now ({type(e).__name__}). Try again in a minute.")
    if not paid:
        raise HTTPException(402, f"{what} is part of Altaha Pro. See the plans at {_site()}/pro.html")
    return user


def _pro_only() -> bool:
    """Whether the Pro emails go to paid members only."""
    try:
        import pro_billing
        return pro_billing.enforced()
    except Exception:
        return False


def _site() -> str:
    return os.environ.get("SITE_URL", "https://altahascreener.in").rstrip("/")


def _client_ip(request, default="unknown"):
    """The visitor's address, for the rate limits.

    The first X-Forwarded-For entry is whatever the caller typed: a proxy adds
    its own entry after it. A limit keyed on that alone is a limit anybody can
    step round by sending a different header each time. The address the edge
    itself reports is used when there is one; without it, nothing changes."""
    if request is None:
        return default
    headers = request.headers
    for name in ("cf-connecting-ip", "true-client-ip"):
        seen = (headers.get(name) or "").strip()
        if seen:
            return seen
    fwd = headers.get("x-forwarded-for") or ""
    return fwd.split(",")[0].strip() or (request.client.host if request.client else default)


# Signing in had no limit per visitor: one machine could ask for sign-in
# emails to any number of addresses, or guess at six-digit codes, as fast as
# it could post. The ceilings are generous on purpose. Indian mobile carriers
# put thousands of people behind one address, and a limit tight enough to
# stop one person would lock out a neighbourhood.
AUTH_LINKS_PER_HOUR = 60
AUTH_CODES_PER_HOUR = 120
_auth_hits = {}
_auth_lock = threading.Lock()


def _auth_throttle(kind: str, request, per_hour: int) -> bool:
    """True when this visitor has done `kind` too often in the last hour.
    A call with no request (the server's own, a test's) is never counted."""
    if request is None:
        return False
    now = time.time()
    who = (kind, _client_ip(request))
    with _auth_lock:
        hits = [t for t in _auth_hits.get(who, []) if now - t < 3600]
        if len(hits) >= per_hour:
            _auth_hits[who] = hits
            return True
        hits.append(now)
        _auth_hits[who] = hits
        if len(_auth_hits) > 5000:               # bounded, like every cache here
            for k in list(_auth_hits)[:1000]:
                _auth_hits.pop(k, None)
    return False


@app.post("/auth/request-link")
def auth_request_link(payload: dict = Body(...), request: Request = None):
    """Email a one-time sign-in link.

    The response is deliberately the same whether or not the address has an
    account: this endpoint is public, and a different answer for a known
    address turns it into a way to test who has signed up.
    """
    import accounts
    import mailer

    if _auth_throttle("link", request, AUTH_LINKS_PER_HOUR):
        raise HTTPException(429, "Too many sign-in emails have been requested from "
                                 "this network in the last hour. Please try again later.")
    debug = (mailer.provider() == "console"
             and _admin_key_ok(str(payload.get("key") or "")))
    if not accounts.valid_email(payload.get("email")):
        raise HTTPException(400, "That does not look like an email address.")
    if not debug and (mailer.provider() == "console" or not mailer.configured()):
        raise HTTPException(503, "Email sign-in is temporarily unavailable. Please try again later.")

    started = accounts.start_login(str(payload.get("email") or ""))
    if started.get("error"):
        raise HTTPException(400, started["error"])

    link = f"{_site()}/signin.html?token={started['token']}"
    subject, html, text = mailer.login_email(link, started.get("code", ""),
                                             minutes=accounts.LOGIN_TTL_MINUTES)
    ok, detail = mailer.send(started["email"], subject, html, text)
    if not ok:
        accounts.cancel_login(started["token"])
        print("[auth] sign-in email delivery failed", flush=True)
        raise HTTPException(503, "We could not send your sign-in email. Please try again shortly.")

    out = {"sent": True,
           "message": "If that address can receive mail, a sign-in link is on its way."}
    # With no provider configured the link is printed to the log and would
    # otherwise be unusable. Handing it back on an ADMIN_KEY'd request is what
    # makes the flow testable on a fresh deploy without pasting a token out of
    # Render's log stream.
    if debug:
        out["debug_link"] = link
        out["debug_code"] = started.get("code", "")
    return out


def _wealth_access(user):
    """Navigation hints after authentication. All portfolio reads check access separately."""
    out = {}
    # Whether this account runs a wealth desk, and how many managers show it a
    # portfolio — so the header can offer the way in. Never a reason to fail.
    try:
        import wealth
        out["wealth_desk"] = wealth.has_desk(user["id"])
        out["wealth_shared"] = len(wealth.shared_with(user["email"]))
        if not out["wealth_desk"]:
            # A seat on somebody else's desk is a desk to open, too.
            import wealth_share
            out["wealth_desk"] = bool(wealth_share.desks_for(user["email"]))
    except Exception:
        out["wealth_desk"], out["wealth_shared"] = False, 0
    return out


def _signed_in(done, *, minimal=False):
    user = done["user"]
    profile = {k: user[k] for k in ("email", "digest_opt_in")} if minimal else dict(user)
    profile.update(_wealth_access(user))
    return {"token": done["session"], "user": profile}


@app.post("/auth/verify")
def auth_verify(payload: dict = Body(...)):
    """Spend the link, receive a session token to keep."""
    import accounts
    done = accounts.complete_login(str(payload.get("token") or ""))
    if done.get("error"):
        raise HTTPException(400, done["error"])
    return _signed_in(done, minimal=True)


@app.post("/auth/verify-code")
def auth_verify_code(payload: dict = Body(...), request: Request = None):
    """Spend a typed six-digit code, receive a session token to keep.

    The answer is deliberately vague about which of the address and the code
    was wrong: this endpoint is public, and separating the two would turn it
    into a way to test which addresses have signed up.
    """
    import accounts
    if _auth_throttle("code", request, AUTH_CODES_PER_HOUR):
        raise HTTPException(429, "Too many sign-in codes have been tried from this "
                                 "network in the last hour. Please try again later.")
    done = accounts.complete_login_code(str(payload.get("email") or ""),
                                        str(payload.get("code") or ""))
    if done.get("error"):
        raise HTTPException(400, done["error"])
    return _signed_in(done)


# ---------------------------------------------------------------------------
# Signing in with Google
#
# The browser does the Google half and hands over an ID token — a JWT Google
# signed. Verifying it here is the whole point: a client that says "this is
# taha@gmail.com" is a claim, and a signature Google will vouch for is proof.
#
# Verification is Google's own tokeninfo endpoint rather than a local JWT
# library, which would mean a new dependency, a JWKS cache and a key-rotation
# story for a site signing in a few hundred people a day. One HTTPS call on a
# sign-in, and no crypto written here to get wrong.
# ---------------------------------------------------------------------------

GOOGLE_CLIENT_ID = os.environ.get("GOOGLE_CLIENT_ID", "").strip()
_GOOGLE_ISSUERS = ("accounts.google.com", "https://accounts.google.com")


@app.get("/auth/config")
def auth_config():
    """What sign-in methods this deployment actually has, so the page offers
    only the ones that work. A Google button that cannot work is worse than no
    Google button."""
    import mailer
    return {
        "google_client_id": GOOGLE_CLIENT_ID,
        "email": mailer.provider() != "console" and mailer.configured(),
    }


@app.post("/auth/google")
def auth_google(payload: dict = Body(...)):
    import accounts
    import requests as _rq

    if not GOOGLE_CLIENT_ID:
        raise HTTPException(503, "Google sign-in is not configured on this server.")
    credential = str(payload.get("credential") or "").strip()
    if not credential:
        raise HTTPException(400, "That Google sign-in did not complete. Please try again.")

    try:
        r = _rq.get("https://oauth2.googleapis.com/tokeninfo",
                    params={"id_token": credential}, timeout=10)
    except Exception:
        raise HTTPException(503, "Could not reach Google to check that sign-in. Please try again.")
    if r.status_code != 200:
        raise HTTPException(401, "That Google sign-in could not be verified. Please try again.")

    try:
        claims = r.json()
    except ValueError:
        raise HTTPException(401, "That Google sign-in could not be verified. Please try again.")

    # Every one of these matters. Without the audience check a token minted for
    # any other site that uses Google sign-in would be accepted here.
    if claims.get("aud") != GOOGLE_CLIENT_ID:
        raise HTTPException(401, "That sign-in was issued for a different site.")
    if str(claims.get("iss") or "") not in _GOOGLE_ISSUERS:
        raise HTTPException(401, "That sign-in did not come from Google.")
    if str(claims.get("email_verified", "")).lower() not in ("true", "1"):
        raise HTTPException(401, "That Google account has no verified email address.")
    try:
        if int(claims.get("exp", 0)) <= int(time.time()):
            raise HTTPException(401, "That Google sign-in has expired. Please try again.")
    except (TypeError, ValueError):
        raise HTTPException(401, "That Google sign-in could not be verified. Please try again.")

    done = accounts.complete_oauth_login(str(claims.get("email") or ""))
    if done.get("error"):
        raise HTTPException(400, done["error"])
    return _signed_in(done)


@app.get("/auth/me")
def auth_me(authorization: Optional[str] = Header(None)):
    user = _require_user(authorization)
    import accounts
    out = {"email": user["email"], "digest_opt_in": user["digest_opt_in"],
           "created_at": user["created_at"],
           "holdings": len(accounts.get_holdings(user["id"])),
           "watchlist": len(accounts.get_watchlist(user["id"]))}
    out.update(_wealth_access(user))
    # Whether this account has paid Pro, and whether Pro is being asked for
    # at all yet, so a page can offer the plans instead of a feature that
    # would be refused. Never a reason to fail.
    try:
        import pro_billing
        out["pro"] = pro_billing.is_pro(user["id"])
        out["pro_enforced"] = pro_billing.enforced()
    except Exception:
        out["pro"], out["pro_enforced"] = False, False
    return out


@app.post("/auth/logout")
def auth_logout(authorization: Optional[str] = Header(None)):
    import accounts
    return {"ok": accounts.logout(_bearer(authorization))}


# ---------------------------------------------------------------------------
# The saved portfolio
# ---------------------------------------------------------------------------

@app.get("/me/portfolio")
def my_portfolio(authorization: Optional[str] = Header(None)):
    import accounts
    user = _require_user(authorization)
    return {"holdings": accounts.get_holdings(user["id"])}


@app.put("/me/portfolio")
def save_my_portfolio(payload: dict = Body(...),
                      authorization: Optional[str] = Header(None)):
    """Replace the saved portfolio.

    Replace, not merge: the screen shows a list and a Save button, and a merge
    would make a row somebody deleted come back — the most alarming thing a
    portfolio page can do.
    """
    import accounts
    user = _require_user(authorization)
    rows = payload.get("holdings")
    if not isinstance(rows, list):
        raise HTTPException(400, "Send holdings: [{symbol, qty, avg_price}].")
    result = accounts.save_holdings(user["id"], rows)
    return {"saved": result["saved"], "rejected": result["rejected"],
            "holdings": accounts.get_holdings(user["id"])}


# ---------------------------------------------------------------------------
# The adviser, and the risk profile
#
# WHY THE DISCLOSURE IS CONFIGURATION AND NOT A STRING IN A TEMPLATE
# A registration number that only exists in one page's markup gets out of date
# in exactly one place and stays right everywhere else, which is the worst
# possible failure for a number a reader is entitled to verify. It is set once
# in the environment, read here, and rendered wherever it is needed.
#
# Unset, adviser_configured() is False. The recommendation layer must refuse to
# issue advice in that state — advice published without the adviser's identity
# and registration beside it is the thing the disclosure rules exist to
# prevent. Risk PROFILING is not advice and stays available either way: it
# describes a person's situation back to them and recommends nothing.
# ---------------------------------------------------------------------------

ADVISER = {
    "name": os.environ.get("RIA_NAME", "").strip(),
    "registration": os.environ.get("RIA_REG_NUMBER", "").strip(),
    "type": os.environ.get("RIA_TYPE", "Investment Adviser").strip(),
    "address": os.environ.get("RIA_ADDRESS", "").strip(),
    "contact": os.environ.get("RIA_CONTACT", "").strip(),
    "validity": os.environ.get("RIA_VALIDITY", "").strip(),
    "grievance": os.environ.get("RIA_GRIEVANCE", "").strip(),
}


def adviser_configured() -> bool:
    return bool(ADVISER["name"] and ADVISER["registration"])


@app.get("/adviser")
def adviser_details():
    """Who is advising, under what registration. Public, and deliberately so."""
    out = dict(ADVISER)
    out["configured"] = adviser_configured()
    out["disclaimer"] = DISCLAIMER
    return out


@app.get("/planner/questions")
def planner_questions():
    """The risk questionnaire, served rather than hard-coded into the page.

    One source of truth for what was asked, so an answer recorded today still
    resolves to the same question five years from now.
    """
    import risk_profile
    return {"questions": risk_profile.QUESTIONS, "bands": [
        {"from": low, "to": high, "band": name, "note": note}
        for low, high, name, note in risk_profile.BANDS]}


@app.post("/me/risk-profile")
def save_my_risk_profile(payload: dict = Body(...),
                         authorization: Optional[str] = Header(None)):
    """Assess, record, and hand back the working.

    Recorded rather than merely computed: the basis for advice has to be
    retrievable long after the advice was given, and the basis is the answers
    as they stood that day.
    """
    import accounts
    import risk_profile
    user = _require_user(authorization)
    answers = payload.get("answers")
    if not isinstance(answers, dict):
        raise HTTPException(400, "Send answers: {question_id: value}.")

    out = risk_profile.assess(answers)
    if out.get("error"):
        raise HTTPException(400, out["error"] + " Missing: " +
                            ", ".join(out.get("missing", [])))

    saved = accounts.save_risk_profile(user["id"], answers, out)
    return {"profile": {**out, "id": saved["id"]}, "adviser": adviser_details()}


@app.get("/me/risk-profile")
def my_risk_profile(history: bool = False,
                    authorization: Optional[str] = Header(None)):
    import accounts
    user = _require_user(authorization)
    latest = accounts.latest_risk_profile(user["id"])
    out = {"profile": latest}
    if history:
        out["history"] = accounts.risk_profile_history(user["id"])
    return out


# ---------------------------------------------------------------------------
# The saved watchlist
# ---------------------------------------------------------------------------

@app.get("/me/watchlist")
def my_watchlist(authorization: Optional[str] = Header(None)):
    import accounts
    user = _require_user(authorization)
    return {"symbols": accounts.get_watchlist(user["id"])}


@app.put("/me/watchlist")
def save_my_watchlist(payload: dict = Body(...),
                      authorization: Optional[str] = Header(None)):
    """Replace the saved watchlist.

    Replace, because this is what a removal calls. The one case where replacing
    would lose something — a list built signed out meeting a list built on the
    account — is the merge below, and nothing else.
    """
    import accounts
    user = _require_user(authorization)
    symbols = payload.get("symbols")
    if not isinstance(symbols, list):
        raise HTTPException(400, "Send symbols: [\"RELIANCE\", ...].")
    return accounts.save_watchlist(user["id"], symbols)


@app.post("/me/watchlist/merge")
def merge_my_watchlist(payload: dict = Body(...),
                       authorization: Optional[str] = Header(None)):
    """Add without removing. Sign-in calls this once, with whatever the browser
    had saved, so a reader who built a list before signing in keeps it."""
    import accounts
    user = _require_user(authorization)
    symbols = payload.get("symbols")
    if not isinstance(symbols, list):
        raise HTTPException(400, "Send symbols: [\"RELIANCE\", ...].")
    return accounts.merge_watchlist(user["id"], symbols)


@app.get("/me/watchlists")
def my_watchlists(authorization: Optional[str] = Header(None)):
    """The named lists beyond the main watchlist, and the main list's name."""
    import accounts
    user = _require_user(authorization)
    return accounts.get_watchlist_sets(user["id"])


@app.put("/me/watchlists")
def save_my_watchlists(payload: dict = Body(...),
                       authorization: Optional[str] = Header(None)):
    """Replace the named lists. The main list's symbols are not in here —
    PUT /me/watchlist still owns them, so the star and the email agree."""
    import accounts
    user = _require_user(authorization)
    if not isinstance(payload.get("lists", []), list):
        raise HTTPException(400, "Send lists: [{id, name, symbols}, ...].")
    return accounts.save_watchlist_sets(user["id"], payload)


# ---------------------------------------------------------------------------
# Watchlist quotes and the lists everyone can see (watchlist_quotes.py)
# ---------------------------------------------------------------------------

@app.get("/watchlist/quotes")
def watchlist_quotes(symbols: str = ""):
    """Price, today's move, week, month and a sparkline for up to 100 names.
    Names not fetched yet come back in `pending`; ask again for them."""
    import watchlist_quotes as WQ
    syms = [s for s in (symbols or "").split(",") if s.strip()]
    if not syms:
        raise HTTPException(400, "Send symbols=RELIANCE,TCS,...")
    p = _state["payload"] or {}
    result = WQ.quotes(syms, scan_rows=p.get("factor_universe") or p.get("rankings"))
    # Optional context only from local stores. Never fan out to per-stock APIs.
    try:
        cash = fundamentals_store.latest_cashflows([r["symbol"] for r in result["rows"]])
    except Exception:
        cash = {}
    for row in result["rows"]:
        row["cashflow"] = cash.get(row["symbol"])
        try:
            filings = ann.recent_for(row["symbol"], minutes=7 * 24 * 60)
            row["filings"] = [{"at": f["at"], "headline": f["headline"]}
                              for f in filings if f.get("at") and f.get("headline")][:12]
        except Exception:
            row["filings"] = []
    return to_native(result)


@app.get("/watchlist/featured")
def watchlist_featured():
    """Watchlists anyone can open and copy: the open calls, the top of the
    scan, and the market's giants."""
    import watchlist_quotes as WQ
    open_calls = []
    if call_log is not None:
        try:
            if (_state.get("payload") or {}).get("idea_dates"):
                rows = [r for r in idea_outcomes.records(status="open")
                        if r["state"] in ("pending", "active")]
            else:
                rows = call_log.listing(status="open", limit=200)["rows"]
            open_calls = sorted(rows, key=lambda r: -(r.get("conviction") or 0))
        except Exception:
            open_calls = []
    return to_native(WQ.featured(_state["payload"], open_calls))


# ---------------------------------------------------------------------------
# Saved screens (the query screener)
# ---------------------------------------------------------------------------

@app.get("/me/screens")
def my_screens(authorization: Optional[str] = Header(None)):
    import accounts
    user = _require_user(authorization)
    return {"screens": accounts.list_screens(user["id"]), "limit": accounts.MAX_SCREENS}


@app.put("/me/screens")
def save_my_screen(payload: dict = Body(...), authorization: Optional[str] = Header(None)):
    """Save a screen by name; saving the same name again updates it."""
    import accounts
    user = _require_user(authorization)
    _require_pro(authorization, "Saving screens")
    try:
        screen = accounts.save_screen(user["id"], payload.get("name"), payload.get("query"))
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"screen": screen, "screens": accounts.list_screens(user["id"])}


@app.delete("/me/screens/{screen_id}")
def delete_my_screen(screen_id: int, authorization: Optional[str] = Header(None)):
    import accounts
    user = _require_user(authorization)
    if not accounts.delete_screen(user["id"], screen_id):
        raise HTTPException(404, "No such saved screen.")
    return {"screens": accounts.list_screens(user["id"])}


# ---------------------------------------------------------------------------
# The Pro waitlist
#
# A fake door, on purpose: the price is shown, the button is real, and what it
# collects is an address and where it came from — the cheapest honest measure
# of whether anybody would pay before anything is built to take the money.
# No payment is taken and none is implied; the page says so.
# ---------------------------------------------------------------------------

_waitlist_hits = {}
_waitlist_lock = threading.Lock()
WAITLIST_PER_HOUR = 5


def _waitlist_throttle(visitor: str) -> bool:
    """True when this visitor has joined too often in the last hour. A public
    form that writes a row per request needs a ceiling, or it is a way to fill
    the disk."""
    now = time.time()
    with _waitlist_lock:
        hits = [t for t in _waitlist_hits.get(visitor, []) if now - t < 3600]
        if len(hits) >= WAITLIST_PER_HOUR:
            _waitlist_hits[visitor] = hits
            return True
        hits.append(now)
        _waitlist_hits[visitor] = hits
        if len(_waitlist_hits) > 5000:           # bounded, like every cache here
            for k in list(_waitlist_hits)[:1000]:
                _waitlist_hits.pop(k, None)
    return False


@app.post("/pro/waitlist")
def join_pro_waitlist(request: Request, payload: dict = Body(...),
                      authorization: Optional[str] = Header(None)):
    """Join the Pro waitlist. Signed in, the account's address is used and
    none need be typed."""
    import accounts
    user = None
    if authorization:
        try:
            user = accounts.user_for_session(_bearer(authorization))
        except Exception:
            user = None
    email = (user or {}).get("email") or payload.get("email")
    visitor = _client_ip(request)
    if _waitlist_throttle(visitor):
        raise HTTPException(429, "That is a lot of sign-ups from one place. Try again in an hour.")
    try:
        out = accounts.join_waitlist(email, source=payload.get("source") or "",
                                     plan=payload.get("plan") or "",
                                     user_id=(user or {}).get("id"))
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {**out, "signed_in": bool(user)}


@app.get("/pro/waitlist/me")
def my_waitlist_status(authorization: Optional[str] = Header(None)):
    import accounts
    user = _require_user(authorization)
    return {"on_waitlist": accounts.on_waitlist(user["email"])}


@app.get("/admin/pro-waitlist")
def admin_pro_waitlist(key: str = "", x_admin_key: Optional[str] = Header(None, alias="X-Admin-Key")):
    """Everyone who joined, for the owner. Addresses are personal data, so
    unlike the control endpoints this one is CLOSED when ADMIN_KEY is unset."""
    import accounts
    if not _admin_key_ok(x_admin_key or key):
        raise HTTPException(401, "This needs the admin key (X-Admin-Key, or ?key=).")
    try:
        return accounts.waitlist_summary()
    except Exception as e:
        raise HTTPException(503, f"The accounts database is unavailable: {type(e).__name__}")


# ---------------------------------------------------------------------------
# Paid Pro (pro_billing.py): plans, checkout, and the account's standing
# ---------------------------------------------------------------------------

def _pro_do(fn, *a, **k):
    import sqlite3
    try:
        return fn(*a, **k)
    except LookupError as e:
        raise HTTPException(404, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))
    except sqlite3.Error as e:
        print(f"[pro] database: {type(e).__name__}: {e}", flush=True)
        raise HTTPException(503, "Pro billing is unavailable just now. Try again in a minute.")


@app.get("/pro/status")
def pro_status(authorization: Optional[str] = Header(None)):
    """The plans and whether payments are live, for anyone; and, signed in,
    whether this account has Pro and until when."""
    import accounts, pro_billing
    out = pro_billing.list_plans()
    user = None
    if authorization:
        try:
            user = accounts.user_for_session(_bearer(authorization))
        except Exception:
            user = None
    out["signed_in"] = bool(user)
    out["pro"] = _pro_do(pro_billing.status, user["id"]) if user else None
    return out


@app.post("/pro/checkout")
def pro_checkout(payload: dict = Body(...), authorization: Optional[str] = Header(None)):
    import pro_billing
    user = _require_user(authorization)
    p = payload if isinstance(payload, dict) else {}
    return _pro_do(pro_billing.create_checkout, user["id"], p.get("plan"))


@app.post("/pro/verify")
def pro_verify(payload: dict = Body(...), authorization: Optional[str] = Header(None)):
    import pro_billing
    user = _require_user(authorization)
    p = payload if isinstance(payload, dict) else {}
    return {"pro": _pro_do(pro_billing.verify_payment, user["id"], p.get("order_id"),
                           p.get("payment_id"), p.get("signature"))}


@app.get("/admin/pro")
def admin_pro(key: str = "", x_admin_key: Optional[str] = Header(None, alias="X-Admin-Key")):
    """Paid members and money collected, for the owner. Closed without ADMIN_KEY."""
    import pro_billing
    if not _admin_key_ok(x_admin_key or key):
        raise HTTPException(401, "This needs the admin key (X-Admin-Key, or ?key=).")
    return _pro_do(pro_billing.summary)


@app.post("/admin/pro/grant")
def admin_pro_grant(payload: Optional[dict] = Body(None), key: str = "",
                    x_admin_key: Optional[str] = Header(None, alias="X-Admin-Key")):
    """Give an account Pro time without a payment: {"email", "days", "plan"}."""
    import pro_billing
    if not _admin_key_ok(x_admin_key or key):
        raise HTTPException(401, "This needs the admin key (X-Admin-Key, or ?key=).")
    p = payload if isinstance(payload, dict) else {}
    return _pro_do(pro_billing.grant, p.get("email"), p.get("days"), p.get("plan") or "yearly")


@app.post("/me/digest/settings")
def my_digest_settings(payload: dict = Body(...),
                       authorization: Optional[str] = Header(None)):
    import accounts
    user = _require_user(authorization)
    # Turning the email off is always allowed; turning it on is the Pro part.
    if payload.get("opt_in"):
        _require_pro(authorization, "The daily email")
    accounts.set_digest_opt_in(user["id"], bool(payload.get("opt_in")))
    return {"digest_opt_in": bool(payload.get("opt_in"))}


_UNSUB_DONE = ("<p>You will not receive any more daily emails. "
               "Your account and portfolio are untouched.</p>")
_UNSUB_BAD = ("<p>That unsubscribe link is not valid. Sign in and turn the daily "
              "email off from your account instead.</p>")


def _unsub_page(body: str) -> HTMLResponse:
    import html
    return HTMLResponse(
        "<!doctype html><meta charset='utf-8'><title>Altaha Screener</title>"
        "<body style=\"font:400 15px/1.6 Arial,sans-serif;color:#1a1a1a;"
        "background:#faf9f7;padding:60px 20px;text-align:center\">" + body +
        f"<p><a href='{html.escape(_site(), quote=True)}' style='color:#6b6b6b'>"
        "Back to Altaha Screener</a></p>",
        headers={"Cache-Control": "no-store"})


def _unsub_token_known(token: str) -> bool:
    """Whether the link names somebody, WITHOUT changing anything."""
    import accounts
    if not token:
        return False
    try:
        return accounts._connect().execute(
            "SELECT 1 FROM users WHERE unsub_token=?", (token,)).fetchone() is not None
    except Exception:
        return True          # cannot tell: offer the button, the POST answers


@app.get("/unsubscribe")
def unsubscribe(token: str = ""):
    """One click, no login. Anything harder and people press the spam button
    instead — which costs the sending domain rather than one subscriber.

    Opening the link changes NOTHING. Mail scanners and link previews open
    every link in an email, and a GET that unsubscribed meant they switched
    people off who never asked. The page carries one button that POSTs."""
    import html
    from urllib.parse import quote
    if not _unsub_token_known(token):
        return _unsub_page(_UNSUB_BAD)
    action = html.escape("?token=" + quote(str(token), safe="") + "&page=1", quote=True)
    return _unsub_page(
        "<p>Stop the daily emails to this address? "
        "Your account and portfolio are untouched.</p>"
        f"<form method='post' action='{action}'>"
        "<button type='submit' style=\"font:600 15px/1 Arial,sans-serif;"
        "padding:12px 24px;border:0;border-radius:6px;background:#1a1a1a;"
        "color:#faf9f7;cursor:pointer\">Stop these emails</button></form>")


@app.post("/unsubscribe")
def unsubscribe_post(token: str = "", page: str = ""):
    """List-Unsubscribe-Post — the one-click header Gmail and Yahoo look for
    sends a POST, not a GET. The button on the page above posts here too,
    with page=1, and is answered in words rather than JSON."""
    import accounts
    ok = accounts.unsubscribe_by_token(token)
    if page:
        return _unsub_page(_UNSUB_DONE if ok else _UNSUB_BAD)
    return {"ok": ok}


# ---------------------------------------------------------------------------
# The daily send
# ---------------------------------------------------------------------------

def _build_one_digest(holdings: list, index_day=None, watchlist=None):
    """One reader's digest. `index_day` is _index_day(): the index's last
    session and its move on it.

    The move is printed only beside holdings priced on that same session. An
    index figure from one day next to a portfolio's move on another reads as
    a comparison and is not one, so when the two dates differ the email
    carries no index figure at all."""
    import digest as digest_mod
    ann_window = digest_mod.FILING_WINDOW_MINUTES

    def _filings(sym):
        try:
            return ann.recent_for(sym, minutes=ann_window)
        except Exception:
            return []

    index_date, index_pct = index_day if index_day else (None, None)
    d = digest_mod.build_digest(holdings, resolve=resolve,
                                filings_for=_filings, index_pct=index_pct,
                                watchlist=watchlist)
    if d.get("index_change_pct") is not None and d.get("data_date") != index_date:
        d["index_change_pct"] = None
    return d


def _index_day():
    """The index's last session and its move on it: (YYYY-MM-DD, percent).
    Either is None when the feed cannot say.

    The date is what the daily send is keyed on rather than the calendar: on a
    market holiday the feed still ends on the last session, so the job knows
    there is nothing new to mail (digest.session_due). One read of the feed
    answers both, so the date and the move are always from the same bar."""
    try:
        _s, _t, idx = resolve("^NSEI")
        closes = idx["Close"].dropna()
        day = str(closes.index[-1])[:10]
    except Exception:
        return None, None
    pct = None
    try:
        if len(closes) >= 2:
            prev = float(closes.iloc[-2])
            pct = round(100 * (float(closes.iloc[-1]) - prev) / prev, 2) if prev else None
    except Exception:
        pct = None
    return day, pct


def _digest_now():
    """The clock the daily send reads, in IST. A function so a test can set
    the time of day, which is most of what the send depends on."""
    import digest as digest_mod
    return _dt_mod.datetime.now(digest_mod.IST)


@app.post("/me/digest/send-test")
def send_my_digest_now(authorization: Optional[str] = Header(None)):
    """Send today's digest to yourself. The only honest way to check what a
    subscriber actually receives — a preview in a browser is not an inbox."""
    import accounts
    import email_render
    import mailer

    user = _require_user(authorization)
    _require_pro(authorization, "The daily email")
    holdings = accounts.get_holdings(user["id"])
    if not holdings:
        raise HTTPException(400, "Save a portfolio first.")

    d = _build_one_digest(holdings, _index_day(),
                          watchlist=accounts.get_watchlist(user["id"]))
    unsub = f"{_site()}/unsubscribe?token={user['unsub_token']}"
    ok, detail = mailer.send(
        user["email"], email_render.subject(d),
        email_render.render_html(d, site=_site(), unsubscribe_url=unsub),
        email_render.render_text(d, site=_site(), unsubscribe_url=unsub),
        unsubscribe_url=unsub)
    return {"sent": ok, "detail": detail, "provider": mailer.provider(),
            "subject": email_render.subject(d)}


@app.post("/jobs/daily-digest")
def run_daily_digest(x_admin_key: Optional[str] = Header(None, alias="X-Admin-Key"),
                     key: str = "", dry_run: bool = False, limit: int = 500):
    """Send every subscriber their digest, if today's is due.

    Guarded by ADMIN_KEY. The server's own clock calls the same code at 17:45
    IST (the daily send, on time, below); the scheduled workflow calls this as
    the fallback. Whoever arrives second finds everybody already marked.
    """
    _require_admin(x_admin_key or key, status=403, message="Set X-Admin-Key.")
    return _send_daily_digests(dry_run=dry_run, limit=limit, by="request")


_digest_busy = threading.Lock()


def _send_daily_digests(dry_run: bool = False, limit: int = 500, by: str = "request"):
    """Today's digest to everybody who has not had it. Returns the counts.

    Sends only for a session that traded today, from DIGEST_AT_IST on
    (digest.session_due): any other moment answers with `session: None` and
    the reason, and mails nobody. Idempotent through accounts.send_log, so a
    retry after a crash re-sends to the people who were missed and to nobody
    else. The market data is fetched ONCE for the union of everybody's
    symbols, which is what keeps this affordable on a 512 MB instance.

    A dry run builds every digest whatever the hour, and sends none.
    """
    import accounts
    import digest as digest_mod
    import email_render
    import mailer

    now = _digest_now()
    index_day = _index_day()
    session, why = digest_mod.session_due(now, index_day[0], _digest_at_min())
    out = {"date": session, "session": session, "due": session is not None,
           "reason": why, "feed_date": index_day[0],
           "recipients": 0, "sent": 0, "skipped": 0, "failed": 0,
           "dry_run": dry_run, "provider": mailer.provider(),
           "by": by, "at": now.isoformat(timespec="seconds")}
    if session is None and not dry_run:
        _digest_clock["last_ask"] = out
        return out
    # What each send is filed under. A dry run outside the hours is filed
    # nowhere; it is dated by the feed so the answer says what it was built on.
    today = session or index_day[0] or now.date().isoformat()
    out["date"] = out["session"] = today

    if not dry_run and mailer.provider() == "console":
        out.update(reason="EMAIL_PROVIDER is console; refusing batch send so send_log is not poisoned")
        return out

    # One run at a time: the clock and the workflow can arrive together, and
    # both would find the same people unsent.
    if not _digest_busy.acquire(blocking=False):
        out.update(busy=True, reason="another run is sending now")
        return out
    try:
        people = accounts.digest_recipients(
            unsent_kind="daily", unsent_date=today, limit=max(1, limit), pro_only=_pro_only())
        sent, skipped, failed = 0, 0, 0
        for person in people:
            if accounts.already_sent(person["id"], "daily", today):
                skipped += 1
                continue
            holdings = accounts.get_holdings(person["id"])
            if not holdings:
                skipped += 1
                continue
            try:
                d = _build_one_digest(holdings, index_day,
                                      watchlist=accounts.get_watchlist(person["id"]))
            except Exception as e:
                failed += 1
                accounts.record_send(person["id"], "daily", today, False,
                                     f"build failed: {type(e).__name__}")
                continue
            if not digest_mod.is_worth_sending(d):
                skipped += 1
                continue
            if dry_run:
                sent += 1
                continue

            unsub = f"{_site()}/unsubscribe?token={person['unsub_token']}"
            ok, detail = mailer.send(
                person["email"], email_render.subject(d),
                email_render.render_html(d, site=_site(), unsubscribe_url=unsub),
                email_render.render_text(d, site=_site(), unsubscribe_url=unsub),
                unsubscribe_url=unsub)
            accounts.record_send(person["id"], "daily", today, ok, detail)
            sent += 1 if ok else 0
            failed += 0 if ok else 1
        out.update(recipients=len(people), sent=sent, skipped=skipped, failed=failed)
    finally:
        _digest_busy.release()
    if not dry_run:
        _digest_clock["last_ask"] = _digest_clock["last_due"] = out
    return out


# ---------------------------------------------------------------------------
# The daily send, on time
#
# The digest is an after-the-close email, and for its first two months the
# only thing that started it was a scheduled GitHub workflow. GitHub runs a
# schedule when it has room: across November 2026 the 17:45 IST run started
# between 01:00 and 03:30 the next morning, every night. The email arrived in
# the small hours, and at that hour the index feed ended on the session before
# the one that had closed, so that older session is what it described.
#
# So the server keeps the time itself. Once a day, from DIGEST_AT_IST (17:45),
# a thread calls the same code the endpoint does. It is safe to be wrong
# about, in both directions:
#
#   - Restarts. The process restarts on every deploy and sometimes for no
#     visible reason, which is why an in-process timer was first ruled out.
#     This is not a timer that is lost with the process: every start looks at
#     the clock, and one that comes up after 17:45 sends then. People already
#     mailed are skipped, so a restart mid-send finishes the list.
#   - Silence. The workflow still calls /jobs/daily-digest, as the fallback.
#     If the clock here has died, the workflow's run is the one that sends,
#     and its log says so in a warning, so a dead clock is a visible thing.
#
# A run that cannot send (a holiday, the feed behind, a failed delivery) is
# tried again after 10, 30 and 60 minutes, then left for the day.
#
# Off with DIGEST_CLOCK=off, and off by itself when no email provider is
# configured. GET /health reports it under "digest".
# ---------------------------------------------------------------------------

_DIGEST_RETRY_AFTER = (600, 1800, 3600)        # seconds; then no more that day
# last_ask is the answer to the latest call, due or not; last_due the latest
# one that was due, which is the one to read after a quiet evening.
_digest_clock = {"thread": None, "day": None, "tries": 0, "next_try": None,
                 "done": False, "last_ask": None, "last_due": None}
_digest_clock_lock = threading.Lock()


def _digest_at_min():
    """Minutes after midnight IST at which the day's send is first tried."""
    try:
        h, m = os.environ.get("DIGEST_AT_IST", "17:45").strip().split(":")
        v = int(h) * 60 + int(m)
        if 0 <= v < 24 * 60:
            return v
    except Exception:
        pass
    return 17 * 60 + 45


def _digest_clock_on():
    if os.environ.get("DIGEST_CLOCK", "1").strip().lower() in ("0", "false", "no", "off"):
        return False
    try:
        import mailer
        return mailer.provider() != "console"
    except Exception:
        return False


def _digest_clock_tick():
    """One look at the clock. Sends when the day's digest is due and has not
    gone; returns what the run answered, or None when there was nothing to do."""
    now = _digest_now()
    c = _digest_clock
    day = now.date().isoformat()
    if c["day"] != day:
        c.update(day=day, tries=0, next_try=None, done=False)
    if c["done"] or c["tries"] > len(_DIGEST_RETRY_AFTER):
        return None
    if now.hour * 60 + now.minute < _digest_at_min():
        return None
    if c["next_try"] is not None and now < c["next_try"]:
        return None
    out = _send_daily_digests(by="clock")
    if out.get("busy"):
        # Somebody else is sending. Look again in a minute; not a try of ours.
        c["next_try"] = now + _dt_mod.timedelta(seconds=60)
        return out
    if out.get("session") == day and not out.get("failed"):
        c["done"] = True
        return out
    if c["tries"] < len(_DIGEST_RETRY_AFTER):
        c["next_try"] = now + _dt_mod.timedelta(seconds=_DIGEST_RETRY_AFTER[c["tries"]])
    c["tries"] += 1
    return out


def _digest_clock_loop():
    # Not in the first minute: the thread is started while the app is still
    # being imported, and the port should be answering before this does work.
    time.sleep(60)
    while True:
        try:
            _digest_clock_tick()
        except Exception as e:
            print(f"[digest-clock] {type(e).__name__}: {e}", flush=True)
        time.sleep(30)


def _start_digest_clock():
    """Start the clock unless it is running or switched off. Called on boot
    and from /cron/tick, so a thread that died is put back."""
    if not _digest_clock_on():
        return False
    with _digest_clock_lock:
        t = _digest_clock["thread"]
        if t is not None and t.is_alive():
            return True
        t = threading.Thread(target=_digest_clock_loop, daemon=True,
                             name="altaha-digest-clock")
        _digest_clock["thread"] = t
        t.start()
    return True


def _start_research_clock():
    """The clock that saves each morning's research forecasts before the open.
    Only on the deployed server, so a test run or a laptop never fetches NSE files."""
    if not os.environ.get("RENDER"):
        return False
    import research_clock
    research_clock.start(lambda: _state.get("payload"))
    return True


def _start_scan_clock():
    """The clock that scans the market after each close (scan_clock.py). Only
    on the deployed server, for the same reason as the research clock."""
    if not os.environ.get("RENDER"):
        return False
    import scan_clock
    scan_clock.start(_scan_current, lambda: _start_scan(force=True))
    return True


def _digest_clock_status():
    t = _digest_clock["thread"]
    at = _digest_at_min()
    return {"clock": "on" if _digest_clock_on() else "off",
            "running": bool(t is not None and t.is_alive()),
            "at_ist": "%02d:%02d" % (at // 60, at % 60),
            "done_today": bool(_digest_clock["done"]),
            "tries_today": _digest_clock["tries"],
            "last_ask": _digest_clock["last_ask"],
            "last_due": _digest_clock["last_due"]}


@app.get("/brief")
def policy_brief_today(days: int = 1):
    """The daily brief: each new DGFT, RBI, SEBI and PIB circular, with what
    it changes and which sectors and stocks it touches. days=1 is today's;
    up to 30 are kept."""
    import policy_brief
    return policy_brief.brief(days=max(1, min(int(days), policy_brief.KEEP_DAYS)))


_policy_busy = threading.Lock()
_weekly_busy = threading.Lock()


@app.post("/jobs/policy-brief")
def run_policy_brief(x_admin_key: Optional[str] = Header(None, alias="X-Admin-Key"),
                     key: str = "", send: bool = False, dry_run: bool = False):
    """Read what is new from every source, once. With send=true, also mail
    the brief to everyone who takes the daily digest, on days when at least
    one circular matters. Guarded by ADMIN_KEY; a second run on the same day
    reads only what appeared since and mails nobody twice."""
    import policy_brief

    _require_admin(x_admin_key or key, status=403, message="Set X-Admin-Key.")
    run = policy_brief.refresh()
    b = policy_brief.brief(days=1)
    out = {"run": run, "date": b["date"], "read": b["count"], "matter": b["matter"],
           "sent": 0, "skipped": 0, "failed": 0}
    if not send or not b["matter"]:
        return out
    import accounts
    import mailer
    # The daily digest's two guards (see _send_daily_digests). With no email
    # provider every "send" only prints, yet was recorded as delivered, so
    # nobody got that brief once a provider was set. And two runs arriving
    # together both found the same people unsent and mailed them twice.
    if not dry_run and mailer.provider() == "console":
        out.update(reason="EMAIL_PROVIDER is console; refusing batch send so send_log is not poisoned")
        return out
    if not _policy_busy.acquire(blocking=False):
        out.update(busy=True, reason="another run is sending now")
        return out
    try:
        for person in accounts.digest_recipients():
            if accounts.already_sent(person["id"], "brief", b["date"]):
                out["skipped"] += 1
                continue
            if dry_run:
                out["sent"] += 1
                continue
            unsub = f"{_site()}/unsubscribe?token={person['unsub_token']}"
            ok, detail = mailer.send(person["email"], policy_brief.email_subject(b),
                                     policy_brief.email_html(b, site=_site(), unsubscribe_url=unsub),
                                     policy_brief.email_text(b, site=_site(), unsubscribe_url=unsub),
                                     unsubscribe_url=unsub)
            accounts.record_send(person["id"], "brief", b["date"], ok, detail)
            out["sent" if ok else "failed"] += 1
    finally:
        _policy_busy.release()
    return out


# ---------------------------------------------------------------------------
# The weekly brief (weekly_brief.py): the week's market, money flow, new
# rules, forum and the owner's own topics, in one page and one Saturday
# email. The scheduled job is .github/workflows/weekly-brief.yml.
# ---------------------------------------------------------------------------

@app.get("/weekly")
def weekly_brief_issue(week: str = ""):
    """One week's brief. No week: this week so far, as a draft."""
    import weekly_brief
    try:
        return to_native(weekly_brief.issue(week.strip()))
    except ValueError as e:
        raise HTTPException(400, str(e))
    except LookupError as e:
        raise HTTPException(404, str(e))


@app.get("/weekly/issues")
def weekly_brief_issues():
    """Every published issue, newest first, and this week's id."""
    import weekly_brief
    return {"issues": weekly_brief.issues(),
            "current": weekly_brief.week_id(weekly_brief.today_ist())}


@app.post("/jobs/weekly-brief")
def run_weekly_brief(x_admin_key: Optional[str] = Header(None, alias="X-Admin-Key"),
                     key: str = "", week: str = "", send: bool = False, dry_run: bool = False):
    """Build and keep a week's issue (by default the week that has just
    traded) and, with send=true, mail it to everyone who takes the daily
    digest. Guarded as the policy brief's job is; a second run the same week
    rebuilds the issue and mails nobody twice."""
    import weekly_brief

    _require_admin(x_admin_key or key, status=403, message="Set X-Admin-Key.")
    try:
        import market_week
        market_week.record_latest()          # Friday's flows, if nobody has asked since
    except Exception:
        pass
    wk = week.strip() or weekly_brief.last_traded_week()
    try:
        iss = weekly_brief.publish(wk)
    except ValueError as e:
        raise HTTPException(400, str(e))
    out = {"week": wk, "label": iss["label"], "summary": iss["summary"], "missing": iss["missing"],
           "topics": len(iss["topics"]), "sent": 0, "skipped": 0, "failed": 0}
    if not send or not weekly_brief.has_content(iss):
        return out
    import accounts
    import mailer
    # The same two guards as the policy brief's job above.
    if not dry_run and mailer.provider() == "console":
        out.update(reason="EMAIL_PROVIDER is console; refusing batch send so send_log is not poisoned")
        return out
    if not _weekly_busy.acquire(blocking=False):
        out.update(busy=True, reason="another run is sending now")
        return out
    try:
        for person in accounts.digest_recipients(pro_only=_pro_only()):
            if accounts.already_sent(person["id"], "weekly", wk):
                out["skipped"] += 1
                continue
            if dry_run:
                out["sent"] += 1
                continue
            unsub = f"{_site()}/unsubscribe?token={person['unsub_token']}"
            ok, detail = mailer.send(person["email"], weekly_brief.email_subject(iss),
                                     weekly_brief.email_html(iss, site=_site(), unsubscribe_url=unsub),
                                     weekly_brief.email_text(iss, site=_site(), unsubscribe_url=unsub),
                                     unsubscribe_url=unsub)
            accounts.record_send(person["id"], "weekly", wk, ok, detail)
            out["sent" if ok else "failed"] += 1
    finally:
        _weekly_busy.release()
    return out


@app.post("/admin/weekly/topics")
def admin_weekly_topics(payload: Optional[dict] = Body(None), key: str = "",
                        x_admin_key: Optional[str] = Header(None, alias="X-Admin-Key")):
    """Add a topic to a week's brief, on any subject, or remove one.
    {"action": "add", "week"?, "title", "body", "symbols"?} or
    {"action": "delete", "week", "id"}. The week defaults to this one.
    Closed when ADMIN_KEY is unset: this writes what every subscriber reads."""
    import forum
    import weekly_brief
    if not _admin_key_ok(x_admin_key or key):
        raise HTTPException(401, "This needs the admin key (X-Admin-Key, or ?key=).")
    p = payload or {}
    wk = str(p.get("week") or "").strip() or weekly_brief.week_id(weekly_brief.today_ist())
    try:
        if p.get("action") == "delete":
            weekly_brief.delete_topic(wk, str(p.get("id") or ""))
        elif p.get("action") == "add":
            weekly_brief.add_topic(wk, p.get("title"), p.get("body"), p.get("symbols"))
        else:
            raise ValueError("action is add or delete.")
    except forum.PostRefused as e:
        raise HTTPException(422, {"message": str(e), "sentence": e.sentence, "rule": e.rule})
    except LookupError as e:
        raise HTTPException(404, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"week": wk, "topics": weekly_brief.load()["topics"].get(wk, [])}


@app.get("/digest/preview")
def digest_preview(holdings: str = "", format: str = "html", name: str = ""):
    """The daily portfolio email, rendered. format=html | text | json."""
    import digest as digest_mod
    import email_render

    rows = _parse_holdings(holdings)
    if not rows:
        raise HTTPException(400, "Pass holdings=SYMBOL:QTY:AVG,SYMBOL:QTY "
                                 "(average price optional).")
    if len(rows) > 40:
        raise HTTPException(400, "Forty holdings is the limit for a preview.")

    # The index line, for the comparison every holder makes anyway: was that
    # my stocks, or was that the market?
    index_pct = None
    try:
        _s, _t, idx = resolve("^NSEI")
        closes = idx["Close"].dropna()
        if len(closes) >= 2:
            index_pct = round(100 * (float(closes.iloc[-1]) - float(closes.iloc[-2]))
                              / float(closes.iloc[-2]), 2)
    except Exception:
        index_pct = None

    def _filings(sym):
        try:
            return ann.recent_for(sym, minutes=digest_mod.FILING_WINDOW_MINUTES)
        except Exception:
            return []

    try:
        d = digest_mod.build_digest(rows, resolve=resolve, filings_for=_filings,
                                    index_pct=index_pct)
    except Exception as e:
        raise HTTPException(503, f"Could not build the digest: {type(e).__name__}")

    site = os.environ.get("SITE_URL", "https://altahascreener.in")
    if format == "json":
        return to_native({"subject": email_render.subject(d),
                          "worth_sending": digest_mod.is_worth_sending(d),
                          "digest": d})
    if format == "text":
        return PlainTextResponse(email_render.render_text(d, site=site))
    return HTMLResponse(email_render.render_html(d, site=site, name=name))


@app.get("/portfolio/policy")
def portfolio_policy():
    """The default rulebook, so the UI can render it without hardcoding."""
    return {"defaults": DEFAULT_POLICY}


@app.get("/results/calendar")
def results_calendar_view():
    """
    Yesterday to the end of next week: every company whose board meets to
    approve results, and every results filing as it reaches NSE.

    Declared means the filing itself is on the exchange, with the time it
    arrived. A company whose board has met but whose filing has not arrived
    is "awaited", never "declared" on the strength of the meeting alone.
    """
    if results_calendar is None:
        return {"available": False, "message": "The results calendar is not available."}
    try:
        return to_native(results_calendar.calendar())
    except Exception as e:
        raise HTTPException(503, f"Could not read the results calendar: {str(e)[:100]}")


# A filing read from the exchange, held briefly. Results are read when they
# are asked for so that one filed this afternoon is on the page this
# afternoon; the memo only stops a popular stock from sending NSE the same
# index calls on every view, and holds nothing longer than this.
FILED_TTL = int(os.environ.get("FILED_RESULTS_TTL", "300") or 300)
_filed_memo = {}
_filed_lock = threading.Lock()


def _filed_series(ticker, quarters, basis=None):
    """fundamentals.series(), memoised for FILED_TTL. Only complete reads are
    kept: a refusal, a short history, or a newest quarter the index lists but
    NSE would not hand over is read again on the next view, not remembered."""
    sym = ticker.strip().upper().replace(".NS", "").replace(".BO", "")
    key = (sym, quarters, basis)
    with _filed_lock:
        hit = _filed_memo.get(key)
        if hit and time.time() - hit[0] < FILED_TTL:
            return hit[1]
    out = fundamentals_source.series(sym, quarters=quarters, basis=basis)
    newest = ((out.get("rows") or [{}])[0] or {}).get("period_end") or ""
    if (out.get("available") and not out.get("partial")
            and (out.get("filed_latest") or "") <= newest):
        with _filed_lock:
            if len(_filed_memo) >= 256:
                oldest = min(_filed_memo, key=lambda k: _filed_memo[k][0])
                _filed_memo.pop(oldest, None)
            _filed_memo[key] = (time.time(), out)
    return out


@app.get("/results")
def results(ticker: str):
    """
    The latest quarter, read from the company's own filing on NSE.

    This used to read Yahoo's quarterly statements, which arrive days after
    the exchange filing: TARIL filed its September 2026 quarter on 13 October
    and the card still showed June the next day. The filing is now read when
    the card is asked for. Yahoo answers only what the exchange cannot — a US
    ticker, an explicit non-NSE suffix, or NSE refusing the call.
    """
    if not ticker or len(ticker) > 20:
        raise HTTPException(400, "Provide a valid ticker symbol.")
    raw = ticker.strip().upper()
    # Bare symbols and .NS only, matching resolve(): an Indian listing wins a
    # collision with a US ticker, and an explicit other suffix means what it
    # says.
    nse_symbol = (fundamentals_source is not None and not raw.startswith("^")
                  and ("." not in raw or raw.endswith(".NS")))
    if nse_symbol:
        try:
            out = filed_results(_filed_series(raw, 5),
                                sym=raw.replace(".NS", ""))
        except Exception:
            out = None
        if out and out.get("available"):
            out["disclaimer"] = DISCLAIMER
            return to_native(out)
    try:
        sym, t, hist = resolve(ticker)
    except NotFound:
        raise HTTPException(404, f"Couldn't find '{ticker.upper()}'. Check the spelling.")
    except Exception:
        raise HTTPException(503, "The data provider is busy. Try again in a minute.")
    try:
        qfin = t.quarterly_financials
        info = {}
        try:
            info = t.info or {}
        except Exception:
            pass
        name = info.get("longName") or info.get("shortName") or sym.replace(".NS","").replace(".BO","")
        out = quarterly_results(qfin, name, sym)
    except Exception:
        out = {"available": False,
               "message": "Quarterly statements could not be retrieved for this stock."}
    out["disclaimer"] = DISCLAIMER
    return to_native(out)


# Two different questions arrive on the same `range=` parameter.
#
# The first seven keys are CANDLE SIZES — how much time one bar covers. That
# is what the charting workspace asks for, and "1D" there means daily bars
# (four hundred sessions of them), not today.
#
# The last five are WINDOWS — how much history to draw, at daily resolution.
# A stock page's range control asks this question: someone pressing "6M"
# wants six months of the stock, and has no opinion about bar size. Those
# keys did not exist, so the stock page's chart asked for a window and got a
# 400 back; 6M is its default range, which is why that chart never drew at
# all. Windows are daily-mode so they need no live feed to answer.
RANGES = {
    "1m":  {"mode": "intraday", "interval": "1",  "days": 4,   "label": "1 minute"},
    "5m":  {"mode": "intraday", "interval": "5",  "days": 10,  "label": "5 minute"},
    "15m": {"mode": "intraday", "interval": "15", "days": 25,  "label": "15 minute"},
    "1H":  {"mode": "intraday", "interval": "60", "days": 90,  "label": "1 hour"},
    "4H":  {"mode": "intraday", "interval": "60", "days": 240, "label": "4 hour",
            "resample": 4},
    "1D":  {"mode": "daily",    "sessions": 400,              "label": "1 day"},
    "1W":  {"mode": "daily",    "sessions": 1200, "resample_w": True, "label": "1 week"},

    "1M":  {"mode": "daily",    "sessions": 22,   "label": "1 month"},
    "3M":  {"mode": "daily",    "sessions": 63,   "label": "3 months"},
    "6M":  {"mode": "daily",    "sessions": 126,  "label": "6 months"},
    "1Y":  {"mode": "daily",    "sessions": 252,  "label": "1 year"},
    "5Y":  {"mode": "daily",    "sessions": 1260, "label": "5 years"},

    # Windows shorter than a month are drawn from intraday bars, so they need
    # the live feed. Their keys are spelled out because "1D" is taken by the
    # candle size above. `keep` trims to the last N trading sessions; `days`
    # is only the calendar lookback that guarantees N sessions exist across a
    # weekend or a holiday.
    "1DAY": {"mode": "intraday", "interval": "5",  "days": 7,  "keep": 1, "label": "1 day"},
    "5DAY": {"mode": "intraday", "interval": "15", "days": 12, "keep": 5, "label": "5 days"},
}


def _pick_range(raw: str, fallback: str = None):
    """Resolve a `range=` value to (key, cfg), or (None, None).

    Case carries meaning for exactly one pair: "1m" is one-minute candles and
    "1M" is a one-month window. The old lookup was case-insensitive and took
    the first key that matched, so a request for a month of history quietly
    returned minute bars — or a 503, since minute bars need the live feed.
    An exact match therefore wins outright.

    The case-insensitive pass is kept for everything else, because callers do
    send "1d" and "1w" and always have, but it is only accepted when exactly
    one key matches: silently guessing between two meanings is the bug above.
    """
    raw = (raw or "").strip()
    if raw in RANGES:
        return raw, RANGES[raw]
    hits = [k for k in RANGES if k.lower() == raw.lower()]
    if len(hits) == 1:
        return hits[0], RANGES[hits[0]]
    if fallback:
        return fallback, RANGES[fallback]
    return None, None


def _resample_hours(df, factor: int):
    """Combine N consecutive candles into one (for 4H from 60m)."""
    out = df.resample(f"{factor}h", origin="start", label="left", closed="left").agg(
        {"Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"})
    return out.dropna(subset=["Close"])


def _resample_weeks(df):
    out = df.resample("W-FRI", label="left", closed="left").agg(
        {"Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"})
    return out.dropna(subset=["Close"])


def _day_move(base: str):
    """Today's move: the last close against the one before it.

    Deliberately NOT the return across the range being charted. "1D" in
    RANGES names a candle size — daily bars, four hundred sessions of them —
    not the day, so /chart's `change_pct` for range=1D is a year and a half
    of return. Printed under the price as "today" it read +26.37% on a day
    CAPLIPOINT moved +0.92%.

    Computed from the daily series alone, whatever range the caller asked
    for, because the day's move is a property of the stock and not of the
    timeframe someone is browsing. The daily series is also what sets the
    price the number sits under, so the two always agree: a live tick over a
    daily close would print a percentage that doesn't reconcile with the
    rupees above it.
    """
    try:
        _, _, hist = resolve(base)
        close = hist["Close"].dropna()
        if len(close) < 2:
            return None
        last, prev = float(close.iloc[-1]), float(close.iloc[-2])
    except Exception:
        return None
    if not prev:
        return None
    return {"last": round(last, 2), "prev_close": round(prev, 2),
            "change": round(last - prev, 2),
            "change_pct": round(100 * (last - prev) / prev, 2)}


@app.get("/chart")
def chart(ticker: str, range: str = "1D"):
    """Candles for one symbol at a chosen timeframe, with overlays."""
    from engine import ema, bollinger
    key, cfg = _pick_range(range or "1D")
    if not cfg:
        raise HTTPException(400, f"range must be one of {', '.join(RANGES)}")

    base = ticker.strip().upper().replace(".NS", "").replace(".BO", "")
    df, live, kept = None, False, []

    if cfg["mode"] == "intraday":
        if dhan is None or not dhan.configured():
            raise HTTPException(503, "Intraday charts need the Dhan data feed. "
                                     "Longer timeframes are available without it.")
        try:
            df = dhan.intraday_ohlcv(base, interval=cfg["interval"], days=cfg["days"])
        except Exception:
            df = None
        if df is not None and cfg.get("keep") and isinstance(df.index, pd.DatetimeIndex) and len(df):
            sessions = sorted(set(df.index.normalize()))
            df = df[df.index.normalize() >= sessions[-min(cfg["keep"], len(sessions))]]
        if df is None or len(df) < (2 if cfg.get("keep") else 5):
            raise HTTPException(404, f"No intraday data available for {base}. "
                                     "It may be a holiday, or the symbol may be unlisted.")
        live = True
        if cfg.get("resample") and isinstance(df.index, pd.DatetimeIndex):
            df = _resample_hours(df, cfg["resample"])
    else:
        try:
            sym, t, hist = resolve(base)
        except NotFound:
            raise HTTPException(404, f"Couldn't find '{base}'.")
        except Exception:
            raise HTTPException(503, "The data provider is busy. Try again in a minute.")
        # Sessions the feed came back without and that were put back from
        # the last fetch that had them (settled_bars.py). Empty on most calls.
        kept = list(hist.attrs.get("kept_sessions") or [])
        df = hist.tail(cfg["sessions"])
        if cfg.get("resample_w") and isinstance(df.index, pd.DatetimeIndex):
            df = _resample_weeks(df)

    close = df["Close"]
    e20, e50 = ema(close, 20), ema(close, 50)
    _, bup, blo, _, _ = bollinger(close)

    rows = []
    for i in df.index:
        try:
            ts = int(pd.Timestamp(i).timestamp()) if isinstance(df.index, pd.DatetimeIndex) else None
            rows.append([
                ts,
                round(float(df.at[i, "Open"]), 2), round(float(df.at[i, "High"]), 2),
                round(float(df.at[i, "Low"]), 2), round(float(df.at[i, "Close"]), 2),
                None if pd.isna(e20.get(i)) else round(float(e20.get(i)), 2),
                None if pd.isna(e50.get(i)) else round(float(e50.get(i)), 2),
                None if pd.isna(bup.get(i)) else round(float(bup.get(i)), 2),
                None if pd.isna(blo.get(i)) else round(float(blo.get(i)), 2),
                int(df.at[i, "Volume"]) if "Volume" in df.columns and not pd.isna(df.at[i, "Volume"]) else 0,
            ])
        except Exception:
            continue

    if not rows:
        raise HTTPException(500, "Chart data could not be assembled for this symbol.")

    first, last = float(close.iloc[0]), float(close.iloc[-1])

    # Support and resistance zones.
    #
    # compute_levels() was already being called by /analyse, but /chart — the
    # endpoint the charting workspace actually uses — never returned it. The
    # levels existed and were simply never sent to the chart that wanted them.
    #
    # Always computed from DAILY history, never from the displayed timeframe.
    # A support zone is a property of the stock, not of the candle size you
    # happen to be looking at: levels derived from 5-minute bars would move
    # every time you switched timeframe, which is exactly what makes a level
    # untrustworthy.
    lv = None
    try:
        _, _, daily = resolve(base)
        if daily is not None and len(daily) >= 60:
            lv = compute_levels(daily)
    except Exception:
        lv = None

    # For the intraday windows the move is measured the way a quote screen
    # measures it: from the last close BEFORE the window, not from the first
    # five-minute bar. "1 day" starting at 09:15's price would miss the gap.
    base_close = _close_before(base, df.index[0]) if cfg.get("keep") else None
    if base_close:
        first = base_close

    # `change_pct` is the move ACROSS THE RANGE DRAWN — a year of return on
    # range=1D, which is four hundred daily candles. `day_change_pct` is the
    # move today. They are different questions and now have different names;
    # the headline under the price wants the second one.
    day = _day_move(base)

    return to_native({
        "ticker": base, "range": key, "label": cfg["label"],
        "live": live, "source": "dhan" if live else "daily feed",
        "candles": rows,
        "last": round(last, 2),
        "change": round(last - first, 2),
        "change_pct": round(100 * (last - first) / first, 2) if first else None,
        "prev_close": (day or {}).get("prev_close"),
        "day_change": (day or {}).get("change"),
        "day_change_pct": (day or {}).get("change_pct"),
        "as_of": str(df.index[-1])[:19] if len(df) else None,
        "base_close": round(base_close, 2) if base_close else None,
        "levels": lv,
        "kept_sessions": kept,
    })


def _close_before(base: str, start):
    """The last daily close strictly before `start`'s session, or None.

    Intraday stamps are naive exchange time; daily ones may carry a zone, so
    both are compared as naive exchange-local dates."""
    try:
        _, _, hist = resolve(base)
        close = hist["Close"].dropna()
        idx = close.index
        if getattr(idx, "tz", None) is not None:
            idx = idx.tz_convert("Asia/Kolkata").tz_localize(None)
        day = pd.Timestamp(start).normalize()
        prior = close[idx.normalize() < day]
        return float(prior.iloc[-1]) if len(prior) else None
    except Exception:
        return None


@app.get("/quote")
def quote(ticker: str):
    """Single live quote — used by the chart's live tick mode."""
    if dhan is None or not dhan.configured():
        raise HTTPException(503, "Live quotes need the Dhan feed.")
    base = ticker.strip().upper().replace(".NS", "").replace(".BO", "")
    try:
        q = dhan.bulk_quotes([base], mode="ltp")
    except Exception:
        raise HTTPException(503, "Quote feed busy.")
    row = q.get(base)
    if not row or not row.get("ltp"):
        raise HTTPException(404, f"No live quote for {base}.")
    return to_native({"ticker": base, "ltp": row["ltp"], "ts": int(time.time())})


@app.get("/options/expiries")
def options_expiries(ticker: str):
    if dhan is None or not dhan.configured():
        raise HTTPException(503, "Options data needs the Dhan feed.")
    ex = dhan.expiry_list(ticker)
    if not ex:
        # An empty list also comes back when Dhan rejects the call outright
        # (expired token, lapsed Data API plan, rate limit). Say that, rather
        # than telling the user NIFTY or TCS has no options.
        err = dhan.last_oc_error()
        if err:
            raise HTTPException(503, "The Dhan options feed is rejecting requests right "
                                     f"now ({err}). This is a data-feed problem, not "
                                     f"the symbol. {ticker.upper()} will load once "
                                     "the feed is back.")
        raise HTTPException(404, f"No option expiries found for {ticker.upper()}. "
                                 "Indices (NIFTY, BANKNIFTY, FINNIFTY, SENSEX) and "
                                 "F&O-listed stocks are supported. Non-F&O stocks "
                                 "have no options to show.")
    return {"ticker": ticker.upper(), "expiries": ex[:12]}


@app.get("/options/chain")
def options_chain(ticker: str, expiry: str):
    if dhan is None or not dhan.configured():
        raise HTTPException(503, "Options data needs the Dhan feed.")
    raw = dhan.option_chain(ticker, expiry)
    data = (raw or {}).get("data") or {}
    oc = data.get("oc") or {}
    if not oc:
        raise HTTPException(404, "No option chain returned for that expiry. Dhan "
                                 "allows one chain request every 3 seconds, so wait a "
                                 "moment and pick the expiry again.")

    spot = data.get("last_price")
    rows, ce_oi, pe_oi, ce_vol, pe_vol = [], 0, 0, 0, 0
    for strike, legs in sorted(oc.items(), key=lambda kv: float(kv[0])):
        ce = (legs or {}).get("ce") or {}
        pe = (legs or {}).get("pe") or {}
        g_ce = ce.get("greeks") or {}
        g_pe = pe.get("greeks") or {}
        ce_oi += ce.get("oi") or 0
        pe_oi += pe.get("oi") or 0
        ce_vol += ce.get("volume") or 0
        pe_vol += pe.get("volume") or 0
        rows.append({
            "strike": round(float(strike), 2),
            "ce_ltp": ce.get("last_price"), "pe_ltp": pe.get("last_price"),
            "ce_oi": ce.get("oi"), "pe_oi": pe.get("oi"),
            "ce_vol": ce.get("volume"), "pe_vol": pe.get("volume"),
            "ce_iv": ce.get("implied_volatility"), "pe_iv": pe.get("implied_volatility"),
            "ce_delta": g_ce.get("delta"), "pe_delta": g_pe.get("delta"),
        })

    # Max pain: strike where combined option-writer loss is smallest
    max_pain, best = None, None
    for r in rows:
        k = r["strike"]
        pain = sum(max(0, k - x["strike"]) * (x["ce_oi"] or 0) +
                   max(0, x["strike"] - k) * (x["pe_oi"] or 0) for x in rows)
        if best is None or pain < best:
            best, max_pain = pain, k

    if spot:
        rows = sorted(rows, key=lambda r: abs(r["strike"] - float(spot)))[:21]
        rows.sort(key=lambda r: r["strike"])

    return to_native({
        "ticker": ticker.upper(), "expiry": expiry, "spot": spot,
        "pcr_oi": round(pe_oi / ce_oi, 3) if ce_oi else None,
        "pcr_volume": round(pe_vol / ce_vol, 3) if ce_vol else None,
        "total_ce_oi": ce_oi, "total_pe_oi": pe_oi,
        "max_pain": max_pain,
        "rows": rows,
        "note": ("Put-call ratio above ~1 means more puts are open than calls, often read as "
                 "hedging or bearish positioning; below ~0.7 leans bullish. Max pain is the "
                 "strike where option writers lose least. Both are sentiment gauges, not "
                 "forecasts."),
        "disclaimer": DISCLAIMER,
    })


def _cached_v4(symbol):
    payload = _state.get("payload") or {}
    rows = payload.get("factor_universe") or payload.get("rankings") or []
    row = next((r for r in rows if r.get("symbol") == symbol), {})
    result = row.get("altaha_score_v4")
    if result:
        # Where the peer group came from, on a copy: the cached row is shared
        # with the ideas list, the tracker and every other reader of the scan.
        cohort = score_on_request.cohort_of(payload) if score_on_request else None
        if cohort is not None:
            return score_on_request.with_cohort(result, cohort[1], len(cohort[0]), on_request=False)
        return result
    return {"available": False, "methodology_version": "v4",
            "message": "No v4 universe score for this stock yet; run a new universe scan."}


def _v4_for(sym, t, hist, info, wait=None):
    """
    The v4 score for any stock page: the scan's own score for a cohort member,
    and for everything else the score it would have had inside the scan —
    ranked against the same cohort, on the same date, by the same ranker.
    See score_on_request.py for why that is the same number and not a guess.
    """
    base = sym.replace(".NS", "").replace(".BO", "")
    v4 = _cached_v4(base)
    if "position" in v4 or _on_request is None or factor_lib is None or multifactor is None:
        return v4

    def fetch():
        # The scan reads two years (or Dhan's 400 days); the stock page's
        # resolve() reads one from Yahoo. One year is too short to measure
        # 12-1 momentum, and a company scored without it would be scored
        # without a pillar its cohort peers all had.
        h = hist
        if (h is None or len(h) < score_on_request.MIN_HISTORY_ROWS) and t is not None:
            try:
                longer = t.history(period="2y", auto_adjust=True)
                if longer is not None and len(longer.dropna(subset=["Close"])) > len(h if h is not None else []):
                    h = longer.dropna(subset=["Close"])
            except Exception:
                pass
        quarters = []
        if xbrl_source is not None:
            try:
                quarters = xbrl_source.scoring_statements(base)
            except Exception:
                quarters = []
        return h, quarters, info

    return _on_request.score(sym, _state.get("payload"), fetch, wait=wait)


# How each header figure is read against its peers. `higher` says which
# direction is the better end of the distribution, and it is the whole reason
# this cannot be a single shared function: a P/E in the 90th percentile of its
# sector is the EXPENSIVE end, and a debt/equity in the 90th is the indebted
# one. Reporting "90th percentile" on both without saying which way it runs
# would be worse than reporting nothing.
_PEER_METRICS = {
    "roce":           {"higher": True,  "above": "higher than", "below": "lower than"},
    "roe":            {"higher": True,  "above": "higher than", "below": "lower than"},
    "price_to_book":  {"higher": False, "above": "cheaper than", "below": "dearer than"},
    "book_value":     None,   # a rupee amount, not comparable across companies
    "dividend_yield": {"higher": True,  "above": "higher than", "below": "lower than"},
    "pe":             {"higher": False, "above": "cheaper than", "below": "dearer than"},
    "debt_to_equity": {"higher": False, "above": "less debt than", "below": "more debt than"},
}

# Below this many peers a percentile is arithmetic, not evidence. Same floor
# the v4 engine uses for its own peer percentiles, and for the same reason.
_PEER_FLOOR = multifactor.MIN_PEERS


def _peer_context(sym, sector, ratios):
    """Where each header figure sits among the names in the last universe scan.

    This is the part of the page that no data vendor's summary table can carry,
    because it needs a scored universe rather than one company. It is also the
    part that turns "ROCE 11.3%" into something a reader can act on their own
    judgement about: 11.3% is strong for a utility and weak for software.

    Peers are the same sector where the scan has enough of them, and the whole
    scanned cohort otherwise — the group is named in the return value either
    way, because "68th percentile" means different things against 40 chemicals
    companies and against everything that cleared the liquidity floor.
    """
    payload = _state.get("payload") or {}
    rows = payload.get("factor_universe") or payload.get("rankings") or []
    if not rows:
        return {}

    base = sym.replace(".NS", "").replace(".BO", "")
    same_sector = [r for r in rows if sector and r.get("sector") == sector]
    if len(same_sector) >= _PEER_FLOOR:
        # The caption reads "... of 47 Specialty Chemicals peers"; against the
        # whole cohort it reads "... of 1,240 scanned names". The noun is part
        # of the group so the sentence is built in one place.
        pool, group = same_sector, f"{sector} peers"
    else:
        pool, group = rows, "scanned names"

    out = {}
    for key, rule in _PEER_METRICS.items():
        if rule is None:
            continue
        mine = ratios.get(key)
        if mine is None:
            continue
        # The scan banks debt/equity as `de`; the header grid names it in full.
        field = "de" if key == "debt_to_equity" else key
        vals = []
        for r in pool:
            if r.get("symbol") == base:
                continue
            v = (r.get("grid_ratios") or {}).get(field)
            try:
                f = float(v)
            except (TypeError, ValueError):
                continue
            if f == f and abs(f) != float("inf"):
                vals.append(f)
        if len(vals) < _PEER_FLOOR:
            continue

        # Percentile of the peers this figure beats, in the direction that is
        # the good end for this particular metric.
        beaten = (sum(1 for v in vals if v < mine) if rule["higher"]
                  else sum(1 for v in vals if v > mine))
        pct = round(100 * beaten / len(vals))
        out[key] = {
            "percentile": pct,
            "median": median(vals),
            "peers": len(vals),
            "group": group,
            # Written here rather than in the browser so the sentence and the
            # number can never disagree about which direction was measured.
            "phrase": f"{rule['above'] if pct >= 50 else rule['below']} {pct if pct >= 50 else 100 - pct}%",
        }
    return out


def _header_ratios(info, tech, fund):
    """The nine figures that belong above the fold, in one shape.

    Every screener opens with the same handful of numbers, and a reader checks
    them before they read anything else: what is it worth, what does it cost,
    what does it earn, what does it owe. They were all being computed already —
    the engine has ROCE and debt/equity, the provider has book value and the
    dividend — and none of them reached the page.

    A figure that is genuinely unavailable comes back None and the grid shows a
    dash. It never comes back zero: for a dividend yield or a P/E, zero is a
    statement about the company, and "we could not get this" is not.
    """
    info = info or {}
    tx = (tech or {}).get("extras") or {}
    fx = (fund or {}).get("extras") or {}

    def num(v, nd=2):
        try:
            f = float(v)
        except (TypeError, ValueError):
            return None
        if f != f or f in (float("inf"), float("-inf")):
            return None
        return round(f, nd)

    # Per share over price — see dividend_yield_pct for why the provider's own
    # yield field cannot be told apart from a fraction by its size.
    dy = dividend_yield_pct(info, (tech or {}).get("price"))

    # The engine's ROE is computed from the filed statements; the provider's
    # summary figure is the fallback, not the other way round, because the
    # provider omits it for most non-large-caps.
    roe_engine = num(fx.get("roe"), 1)
    roe_frac = num(info.get("returnOnEquity"), 4)

    return {
        "market_cap":     num(info.get("marketCap"), 0),
        "price":          num((tech or {}).get("price")),
        "high_52w":       num(tx.get("high_52w")),
        "low_52w":        num(tx.get("low_52w")),
        "pe":             num(fx.get("pe") or info.get("trailingPE"), 1),
        "book_value":     num(info.get("bookValue")),
        "dividend_yield": dy,
        "roce":           num(fx.get("roce"), 1),
        # Kept as its own step: `num(x * 100) or None` would turn a real 0%
        # return on equity into "unavailable", which is a different claim.
        "roe":            (roe_engine if roe_engine is not None
                           else (None if roe_frac is None else round(roe_frac * 100, 1))),
        "debt_to_equity": num(fx.get("de")),
        "price_to_book":  num(info.get("priceToBook")),
    }


# ---------------------------------------------------------------------------
# Newly listed companies
#
# The engine needs MIN_SESSIONS sessions of prices before it can score, and
# /analyze used to answer anything shorter with "Couldn't find X. Check the
# spelling" — about a hundred real companies at any time, every IPO of the
# last three months. /analyze still answers 404 for them (nothing that calls
# it can score one either), but the body now says what the company is, when it
# listed and what it has traded so far, and the stock page shows that.
# ---------------------------------------------------------------------------

_main_board = {"text_id": None, "map": {}}


def _main_board_listing(base):
    """{"n": name, "d": ISO listing date} for an NSE main-board symbol, read
    from the equity list the scan and the search box already downloaded, or
    None. Never downloads: a typo's 404 must not wait on NSE."""
    text = (getattr(scanner, "_list_cache", None) or {}).get("text")
    if not text:
        return None
    if _main_board["text_id"] != id(text):
        m = {}
        try:
            for raw in csv.DictReader(io.StringIO(text)):
                row = {str(k or "").strip().upper(): str(v or "").strip() for k, v in raw.items()}
                sym = row.get("SYMBOL", "").upper()
                if sym:
                    m[sym] = {"n": row.get("NAME OF COMPANY") or sym,
                              "d": listings.listing_date(row.get("DATE OF LISTING"))}
        except Exception:
            m = {}
        _main_board.update({"text_id": id(text), "map": m})
    return _main_board["map"].get(base)


def _listing_facts(raw):
    """Name and listing date for an Indian symbol the exchanges list, from the
    SME list or the main-board list. None when neither knows it."""
    base = listings.clean(raw)
    if not base or "." in base or base.startswith("^"):
        return None
    try:
        row = listings.info(base)
    except Exception:
        row = None
    if row:
        return {"name": row.get("n") or base, "listed_on": row.get("d")}
    hit = _main_board_listing(base)
    if hit:
        return {"name": hit["n"], "listed_on": hit["d"]}
    return None


def _new_listing_detail(ticker, err=None):
    """The 404 body for a company too new to score, or None when the symbol is
    not a known listing at all (a real "couldn't find")."""
    raw = ticker.strip().upper()
    hist = getattr(err, "hist", None)
    facts = _listing_facts(raw) or {}
    if err is None and not facts:
        return None
    sym = getattr(err, "sym", None) or listings.ticker_key(raw)
    base = listings.clean(sym)
    sessions = int(len(hist)) if hist is not None else 0
    out = {
        "reason": "new_listing",
        "ticker": sym,
        "symbol": base,
        "name": facts.get("name") or base,
        "listing": _listing_of(sym),
        "listed_on": facts.get("listed_on"),
        "sessions": sessions,
        "min_sessions": MIN_SESSIONS,
        "has_prices": sessions > 0,
        "currency": "INR",
    }
    if sessions:
        try:
            closes = hist["Close"].astype(float)
            last, first = float(closes.iloc[-1]), float(closes.iloc[0])
            prev = float(closes.iloc[-2]) if sessions > 1 else None
            out.update({
                "first_session": str(hist.index[0].date()),
                "last_session": str(hist.index[-1].date()),
                "price": round(last, 2),
                "change_pct": round((last / prev - 1) * 100, 2) if prev else None,
                "since_first_pct": round((last / first - 1) * 100, 2) if first else None,
                "high": round(float(hist["High"].astype(float).max()), 2),
                "low": round(float(hist["Low"].astype(float).min()), 2),
                "closes": [round(float(c), 2) for c in closes.tolist()],
                "price_source": hist.attrs.get("price_source"),
            })
        except Exception:
            out["has_prices"] = False
    left = max(0, MIN_SESSIONS - sessions)
    out["message"] = (
        f"{out['name']} is newly listed"
        + (f" (listed {out['listed_on']})" if out.get("listed_on") else "")
        + (f" and has traded {sessions} session{'s' if sessions != 1 else ''}. "
           if sessions else ". Its prices are not available from our data provider yet. ")
        + f"Scores start after {MIN_SESSIONS} sessions"
        + (f", about {left} more." if sessions else ".")
    )
    return out


@app.get("/analyze")
def analyze(ticker: str, horizon: str = "position"):
    if not ticker or len(ticker) > 20:
        raise HTTPException(400, "Provide a valid ticker symbol.")

    try:
        sym, t, hist = resolve(ticker)
    except NotFound as e:
        # A company listed too recently to score is not a spelling mistake.
        # Still a 404, so every other caller of analyze() is unchanged; the
        # body carries what the stock page needs to say so.
        try:
            detail = _new_listing_detail(ticker, e if isinstance(e, NewListing) else None)
        except Exception:
            detail = None
        if detail:
            raise HTTPException(404, detail)
        raise HTTPException(
            404,
            f"Couldn't find '{ticker.upper()}'. Check the spelling, or "
            "try RELIANCE, TCS, INFY, NVDA or AAPL.",
        )
    except Exception:
        raise HTTPException(503, "The data provider is busy. Try again in a minute.")

    try:
        tech = technical_score(hist)
    except Exception:
        raise HTTPException(500, "Scoring failed for this ticker's price data.")

    fin = bs = cf = None
    try:
        fin, bs, cf, info = fundamentals(sym, t)
        fund = fundamental_score(fin, bs, cf, info)
    except Exception:
        info, fund = {}, {"score": None, "f_score": None, "checks": []}

    try:
        holding = shareholding(t)
    except Exception:
        holding = {"published": False}

    try:
        lv = compute_levels(hist)
    except Exception:
        lv = None
    try:
        plan = build_plan(hist, lv, tech)
    except Exception:
        plan = None
    verdict = composite(tech, fund)

    base = sym.replace(".NS", "").replace(".BO", "")
    v4 = _v4_for(sym, t, hist, info)

    # Percentile vs the scanned universe — makes the score mean something. A
    # company ranked on request is placed in the same distribution its score
    # was measured against; it is not one of the names it is compared with.
    # Worked out for every horizon, because the page switches between them
    # without asking again and a rank that stayed put while the score moved
    # would be the rank of a different number.
    previous = None
    if pit_store is not None and sym.endswith((".NS", ".BO")):
        try:
            previous = pit_store.previous_score(base, v4)
        except Exception:
            # Optional history must never block today's analysis.
            previous = None
    sector_ranks = {}
    pct, ranks, cohort_size = None, {}, None
    try:
        rows = (_state.get("payload") or {}).get("factor_universe") or []
        hz = horizon if horizon in PR.HORIZONS else "position"
        for h in PR.HORIZONS:
            field = h + "_score"
            mine = next((r.get(field) for r in rows if r.get("symbol") == base), None)
            if mine is None and h in v4:
                mine = v4[h]["final_score"]
            if mine is not None and len(rows) >= multifactor.MIN_PEERS:
                comps = [r[field] for r in rows if r.get(field) is not None]
                ranks[h] = round(sum(1 for c in comps if c < mine) / len(comps) * 100)
                cohort_size = len(comps)
                sector = info.get("sector")
                peers = [r[field] for r in rows if sector and r.get("sector") == sector
                         and r.get("symbol") != base and r.get(field) is not None]
                if len(peers) >= multifactor.MIN_PEERS and sym.endswith((".NS", ".BO")):
                    sector_ranks[h] = {"rank": 1 + sum(c > mine for c in peers),
                                       "total": len(peers) + 1, "sector": sector}
        pct = ranks.get(hz)
    except Exception:
        pct, ranks, cohort_size = None, {}, None

    try:
        legacy_scoring = PR.score(tech, fund, info, fin, bs, cf, horizon=horizon)
    except Exception:
        legacy_scoring = None
    if "position" in v4:
        scoring = multifactor.presentation(v4, horizon)
        horizons = {h: multifactor.presentation(v4, h) for h in PR.HORIZONS}
        note = (v4.get("cohort") or {}).get("note")
        if note:
            scoring["cohort_note"] = note
            if (v4.get("cohort") or {}).get("basis") == "on_request":
                # The headline's provenance travels with it, in the one line
                # both front ends already print under the number.
                for s in (scoring, *horizons.values()):
                    s["basis"] += " · ranked on request against the scan cohort"
                    s["cohort_note"] = note
    else:
        label = "SCORING" if v4.get("pending") else "NOT RANKED" if v4.get("reason") == "no_cohort_for_market" else "AWAITING SCAN"
        scoring = {"score": None, "methodology_version": "v4", "label": label,
                   "basis": "Altaha Score v4 unavailable", "summary": v4["message"],
                   "confidence": 0, "pending": bool(v4.get("pending"))}
        horizons = None

    try:
        setup = A.evaluate(tech, fund)
    except Exception:
        setup = None
    try:
        plain = {"verdict": plain_verdict(tech, fund, verdict, setup),
                 **highlights(tech, fund)}
    except Exception:
        plain = None
    currency = info.get("currency") or ("INR" if sym.endswith((".NS", ".BO")) else "USD")
    from data_source import overview_history, overview_inputs
    actions = overview_history(sym, t, hist, info, tech.get("price"))
    grid_info, ratio_sources = overview_inputs(info, bs, actions, tech.get("price"))
    header_ratios = _header_ratios(grid_info, tech, fund)
    # Which kind of business this is, stated once for the whole page: a bank
    # has no meaningful ROCE or debt/equity, and the header should not print
    # either beside a peer percentile as though it had.
    try:
        model = PR.classify(info)
        business = {"key": model["key"], "name": model["name"]}
    except Exception:
        business = None
    try:
        import company_story as _cs
        business_story = _cs.build_story(
            sym,
            name=info.get("longName") or info.get("shortName") or sym.replace(".NS", "").replace(".BO", ""),
            sector=info.get("sector"),
            industry=info.get("industry"),
            description=info.get("longBusinessSummary"),
        )
    except Exception:
        business_story = None
    try:
        import valuation as _val
        _xbrl_rows = None
        if fundamentals_source is not None:
            try:
                _held = fundamentals_source.series_from_store(sym, quarters=16, allow_stale=True)
                if _held and _held.get("available"):
                    _xbrl_rows = _held.get("rows")
            except Exception:
                _xbrl_rows = None
        valuation = _val.build_valuation(
            sym,
            price=header_ratios.get("price"),
            market_cap=header_ratios.get("market_cap"),
            pe=header_ratios.get("pe"),
            pb=header_ratios.get("price_to_book"),
            dividend_yield=header_ratios.get("dividend_yield"),
            currency=currency,
            business_model=business,
            fund_extras=(fund or {}).get("extras") or {},
            hist=hist,
            xbrl_rows=_xbrl_rows,
        )
        if (valuation and valuation.get("status") == "ok"
                and valuation.get("pe_now") is not None
                and (header_ratios.get("pe") is None or valuation.get("pe_source") == "xbrl_ttm")):
            header_ratios["pe"] = valuation["pe_now"]
    except Exception:
        valuation = None

    return to_native({
        "ticker": sym,
        "name": info.get("longName") or info.get("shortName") or sym.replace(".NS", "").replace(".BO", ""),
        "exchange": "NSE" if sym.endswith(".NS") else ("BSE" if sym.endswith(".BO") else info.get("exchange", "US")),
        # The board, and for an SME company the lot it trades in: the page
        # labels the listing and says a quantity must be a multiple of the lot.
        "listing": _listing_of(sym),
        "currency": currency,
        "price": tech["price"],
        "atr_pct": tech["atr_pct"],
        "volume_series": tech["volume_series"],
        "price_series": tech.get("price_series"),
        "shareholding": holding,
        "levels": lv,
        "plan": plan,
        "percentile": pct,
        "percentiles": ranks,
        "cohort_size": cohort_size,
        "setup": setup,
        "plain": plain,
        "verdict": verdict,
        # Canonical v4 — weighted for the business model and chosen horizon.
        # `verdict` above is the old flat 50/50 and is kept only so nothing
        # reading the old field breaks; `scoring` is the number to show.
        "scoring": scoring,
        "altaha_score_v4": v4,
        "previous_score": previous,
        "sector_ranks": sector_ranks,
        "legacy_scoring": legacy_scoring,
        "horizons": horizons,
        # What the business actually does. The score answers "is this good";
        # it does not answer "what is this", and a reader who cannot answer the
        # second question has no business acting on the first. The source line
        # is not decoration: this text is written by the data provider, not by
        # us, and a tool built on traceable numbers should say where its words
        # came from too.
        "profile": {
            "description": ((info.get("longBusinessSummary") or "").strip()[:1400] or None),
            "sector": info.get("sector"),
            "industry": info.get("industry"),
            "employees": info.get("fullTimeEmployees"),
            "website": info.get("website"),
            "market_cap": info.get("marketCap"),
            "source": "Business description as published by the data provider",
        },
        "business_story": business_story,
        "valuation": valuation,
        "business_model": business,
        # The domain the page asks for the company's mark. Its own website
        # where the provider publishes one; nothing is fetched here.
        "logo": {"domain": (stock_page.domain_for(sym, info.get("website"))
                            if stock_page is not None else None)},
        # The cuts that turn a score into a word, sent so the page never
        # hard-codes its own (score_bands.py says why there is one scale).
        "score_bands": score_bands.as_payload() if score_bands is not None else None,
        # `extras` is where the engine puts every measured number that is not
        # itself a scored check — RSI, ADX, the return series, the 52-week band,
        # ROCE, debt/equity, the earnings multiple. This endpoint used to drop
        # both dictionaries on the floor while the stock page read
        # `technical.extras` for its entire numbers grid, so all twelve of those
        # cells rendered "—" on every stock, on every load, in production.
        "technical": {"score": tech["score"], "checks": tech["checks"],
                      "extras": tech.get("extras") or {}},
        "fundamental": {"score": fund["score"], "f_score": fund["f_score"],
                        "g_score": fund.get("g_score"), "checks": fund["checks"],
                        "extras": fund.get("extras") or {}},
        # The header grid: the nine figures a reader checks before anything
        # else. Assembled here rather than in the browser so there is one
        # definition of "book value" and the page cannot invent a tenth.
        "ratios": header_ratios,
        "ratio_sources": ratio_sources,
        # Where each of those figures sits against its sector. Empty until a
        # universe scan has run, and the page renders the figures plainly when
        # it is — the context is an addition, never a dependency.
        "peers": _peer_context(sym, info.get("sector"), header_ratios),
        # The company's sector as Money Flow reads it: FPI flow, rotation and
        # breadth. Context beside the score, never an input to it. None for a
        # company outside NSE's classification or before the first job.
        "sector_tailwind": _sector_tailwind(sym),
        "disclaimer": DISCLAIMER,
    })


def _sector_tailwind(sym):
    if money_flow is None:
        return None
    try:
        return money_flow.tailwind(sym)
    except Exception:
        return None


@app.get("/explain")
def explain_score(ticker: str, request: Request, horizon: str = "position",
                  authorization: Optional[str] = Header(None)):
    """The Altaha Score in plain English, written by an open model on Groq.

    Off unless GROQ_API_KEY is set, and says so. A stock's explanation is
    written once a day per horizon and stored, so the page reads the stored
    copy for every visitor after the first — which is what keeps this inside
    the provider's free allowance. The /analyze call below only happens on a
    miss.
    """
    if not ticker or len(ticker) > 20:
        raise HTTPException(400, "Provide a valid ticker symbol.")
    _require_pro(authorization, "The plain-English explanation")
    if score_explain is None:
        return {"available": False, "reason": "not_configured",
                "message": "Plain-English explanations are not available on this instance."}
    horizon = horizon if horizon in PR.HORIZONS else "position"
    key = ticker.strip().upper()
    for suffix in (".NS", ".BO"):
        if key.endswith(suffix):
            key = key[:-len(suffix)]
    if not score_explain.configured():
        return score_explain.explain(key, horizon, {})
    hit = score_explain.cached(key, horizon)
    if hit:
        return hit
    # Render sits behind a proxy, so the visitor is the address the edge
    # reports (else the first forwarded one), not the socket's peer.
    visitor = _client_ip(request, default=None)
    blocked = score_explain.gate(visitor)
    if blocked:
        return blocked
    return score_explain.explain(key, horizon, analyze(ticker, horizon), visitor=visitor)


# ---------------------------------------------------------------------------
# Live intraday scanner
# ---------------------------------------------------------------------------

def _default_watchlist(limit=200):
    """Liquid names: prefer the scanned leaderboard, else the curated core."""
    rows = (_state.get("payload") or {}).get("rankings") or []
    syms = [r["symbol"] for r in rows if r.get("symbol")][:limit]
    if len(syms) < 40:
        syms = sorted({s for s in scanner.FALLBACK.split() if s})[:limit]
    return syms


@app.post("/intraday/start")
def intraday_start(limit: int = 200, key: str = ""):
    _require_admin(key)
    if dhan is None or not dhan.configured():
        raise HTTPException(503, "Dhan is not configured. The live scanner needs it for quotes.")
    wl = _default_watchlist(limit)
    intraday.start(wl)
    return {"started": True, "watchlist_size": len(wl),
            "alerts_configured": notify.configured(),
            "note": ("Scans every few seconds while the market is open. Alerts go to Telegram when "
                     "TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID are set.")}


@app.post("/intraday/stop")
def intraday_stop(key: str = ""):
    _require_admin(key)
    intraday.stop()
    return {"stopped": True}


@app.get("/intraday/status")
def intraday_status():
    return _idea_names(intraday.status(), "alerts_today", "open_swing")


@app.post("/intraday/scan")
def intraday_scan_now(key: str = ""):
    _require_admin(key)
    """Force one pass — useful for testing outside market hours."""
    if not intraday._state["watch"]:
        intraday.start(_default_watchlist())
    fired = intraday.scan_once()
    return {"fired": fired, "count": len(fired), "status": intraday.status()}


@app.get("/intraday/stats")
def intraday_stats():
    return intraday.stats()


@app.get("/intraday/diag")
def intraday_diag():
    """
    Why is nothing firing? Open this in a browser during market hours and it
    answers in one screen: is the thread alive, are quotes arriving, are the
    volume profiles built, is the regime filter suppressing longs, and which
    names came closest to the threshold without clearing it. Built because
    "no alerts" has at least eight distinct causes and guessing between them
    from the outside is miserable.
    """
    return intraday.diagnose()


@app.post("/intraday/mark")
def intraday_mark(key: str = ""):
    _require_admin(key)
    return {"marked": intraday.mark_outcomes(), "stats": intraday.stats()}


@app.get("/alerts/test")
def alerts_test(key: str = "", kind: str = "volume",
                x_admin_key: Optional[str] = Header(None, alias="X-Admin-Key")):
    """Send a test alert to Telegram and WhatsApp. kind=volume|breakout|ideas."""
    _require_admin(x_admin_key or key)
    if kind == "ideas":
        p = _state["payload"]
        if p:
            return to_native(_notify_ideas_digest(p, force=True))
    if kind == "breakout":
        return notify.test(breakouts.sample())
    return notify.test()


@app.get("/breakouts/status")
def breakouts_status():
    """
    The breakout alerts as the Alerts page shows them: today's live alerts,
    the last close's confirmed breakouts, the stocks nearest their level, the
    rules, and whether Telegram is reachable. Public: it holds nothing the
    pick lists do not already show.
    """
    return to_native(_idea_names(breakouts.status(), "near", "waiting"))


# ---------------------------------------------------------------------------
# Price action: setups read from the live bars (price_action.py)
# ---------------------------------------------------------------------------

_PA_BUILD = {"at": 0.0, "running": False}


def _price_action_catch_up():
    """
    The daily bars normally arrive with the after-close scan. If there are
    none at all (the first day after a deploy), or they are a session behind
    on a trading morning, read them straight from Dhan, once, in the
    background: about two minutes for 400 stocks. Returns True while that is
    under way.
    """
    if price_action is None:
        return False
    if _PA_BUILD["running"]:
        return True
    try:
        if dhan is None or not dhan.configured():
            return False
        now = price_action.now_ist()
        mins = now.hour * 60 + now.minute
        empty = not price_action.universe()
        morning = now.weekday() < 5 and 510 <= mins <= 900          # 08:30 to 15:00
        if not (empty or (morning and price_action.behind(now))):
            return False
        if time.time() - _PA_BUILD["at"] < 1800:
            return False
        syms = breakouts.universe() or _default_watchlist(400)
        if not syms:
            return False
    except Exception:
        return False
    _PA_BUILD.update(at=time.time(), running=True)

    def work():
        try:
            price_action.rebuild(syms, lambda s: dhan.daily_ohlcv(s, with_today=False))
        except Exception:
            pass
        finally:
            _PA_BUILD["running"] = False

    threading.Thread(target=work, daemon=True, name="altaha-price-action").start()
    return True


@app.get("/price-action")
def price_action_board():
    """
    The Price action page: which liquid stocks show a price-action setup on
    the latest candle, and what each one has of the four things the method
    asks for (trend, area of value, entry trigger, exit). During the session
    the latest candle is today's, read from the live quotes, and a setup on
    it is "forming" until the close. Public, and cached for a few seconds.
    """
    if price_action is None:
        raise HTTPException(503, "Price action is not available on this server.")
    building = _price_action_catch_up()
    out = dict(price_action.board())
    out["building"] = bool(building)
    return to_native(out)


_track_day = {"on": None}
_purge_day = {"on": None}


def _purge_accounts_daily():
    """Clear expired sessions and spent sign-in tokens, at most once a day.
    Nothing ever called accounts.purge_expired(), so both piled up for good.
    Never raises: housekeeping must not cost the tick its answer."""
    try:
        today = intraday.now_ist().date()
        if _purge_day["on"] == today:
            return None
        _purge_day["on"] = today
        import accounts
        return accounts.purge_expired()
    except Exception:
        return None


@app.get("/cron/tick")
def cron_tick():
    """
    Keep-alive + self-heal endpoint. Point an external cron (cron-job.org,
    UptimeRobot) at this every 5 minutes: it stops Render's free tier from
    sleeping AND restarts the scanner thread if a restart killed it.
    """
    try:
        ann.poll_if_stale()
    except Exception:
        pass
    _purge_accounts_daily()
    # Prepare dated watches before the bell, without triggering a universe scan.
    now_early = market_calendar.now()
    if now_early.hour == 8 and market_calendar.session(now_early)[0] == "pre":
        try:
            _start_morning_screen()
            early_ideas.desk.refresh(now_early)
        except Exception as exc:
            print(f"[early] pre-market refresh failed ({type(exc).__name__})", flush=True)
    # The two forward records keep their own pre-open time (research_clock.py).
    _start_research_clock()
    _start_scan_clock()
    if idea_outcomes is not None:
        idea_outcomes.schedule()
        if (_state.get("payload") or {}).get("idea_dates"):
            _log_scan_calls(_state["payload"])

    # Attach forward returns to anything whose horizon has now elapsed. This
    # has to be unattended: a label can only be written days or months after
    # the snapshot it belongs to, so a job that needs a human to remember it
    # is a job that silently never runs.
    labelled = None
    if fwd_labels is not None:
        try:
            labelled = fwd_labels.run().get("written")
        except Exception:
            labelled = None

    revived = False
    if not intraday._state["running"]:
        _autostart_intraday()
        revived = intraday._state["running"]
    try:
        _start_digest_clock()
    except Exception:
        pass
    # WOW orders are read when the page is opened; on a day nobody opens it
    # a new order would never reach Telegram. So the tick reads them too,
    # on weekdays while companies file (feed() reads at most every 10
    # minutes, behind the answer, and posts each new WOW order once).
    wow_reading = False
    if wow_orders is not None and getattr(wow_orders, "WOW_TELEGRAM", "off") != "off":
        try:
            t = intraday.now_ist()
            if t.weekday() < 5 and 8 <= t.hour < 22:
                wow_reading = bool(wow_orders.feed(days=7).get("reading"))
        except Exception:
            pass
    fired, marked = [], 0
    if intraday.market_open() and intraday._state["running"]:
        try:
            fired = intraday.scan_once()
        except Exception:
            pass
    else:
        # Outcome marking previously ran ONLY inside the scanner loop. If the
        # process restarted after the close, or the scanner was stopped, that
        # day's alerts stayed permanently unmarked and never reached the hit
        # rate. The cron tick now closes that gap; mark_outcomes is idempotent.
        try:
            if intraday.now_ist().hour >= 16:
                marked = intraday.day_result()
        except Exception:
            pass
        # Mark tracked ideas once after the close. Capped per tick so a single
        # cron call can never burn the Dhan daily quota.
        #
        # One pass at a time, and the day is claimed BEFORE the pass rather
        # than after it. The pass takes minutes; with the day set only at the
        # end, every tick that arrived meanwhile (the 5-minute cron, the
        # scheduled workflow, a manual call) started the same pass again, each
        # holding a request thread. A pass that fails gives the day back.
        try:
            today = intraday.now_ist().date()
            if (intraday.now_ist().hour >= 16 and _track_day["on"] != today
                    and _marking.acquire(blocking=False)):
                try:
                    if _track_day["on"] != today:
                        _track_day["on"] = today
                        try:
                            tracker.update_all(limit=150)
                        except Exception:
                            _track_day["on"] = None
                            raise
                finally:
                    _marking.release()
        except Exception:
            pass
    return {"awake": True, "scanner_running": intraday._state["running"],
            "revived": revived, "market_open": intraday.market_open(),
            "fired_now": len(fired), "outcomes_marked": marked,
            "forward_returns_labelled": labelled, "wow_reading": wow_reading}


_autostart_intraday()

# The daily send keeps its own time (see "The daily send, on time"). A no-op
# when no email provider is configured, so a test run or a laptop never mails.
try:
    _start_digest_clock()
except Exception as _e:                                      # pragma: no cover
    print(f"[digest-clock] not started: {type(_e).__name__}: {_e}", flush=True)
try:
    _start_research_clock()
except Exception as _e:                                      # pragma: no cover
    print(f"[research-clock] not started: {type(_e).__name__}: {_e}", flush=True)
try:
    _start_scan_clock()
except Exception as _e:                                      # pragma: no cover
    print(f"[scan-clock] not started: {type(_e).__name__}: {_e}", flush=True)


# ---------------------------------------------------------------------------
# Live price stream
# ---------------------------------------------------------------------------
# charts.js already opens EventSource("/stream/quotes?tickers=SYM") and falls
# back to polling when it 404s. This is the endpoint it was always looking for.
#
# The browser never receives a Dhan token — it talks only to this server, and
# this server holds one shared WebSocket to Dhan on behalf of every visitor.

@app.get("/stream/quotes")
def stream_quotes(tickers: str = ""):
    """Server-Sent Events price stream. One shared Dhan connection behind it."""
    if livefeed is None:
        raise HTTPException(503, "Live feed module not available")
    return StreamingResponse(
        livefeed.sse_quotes(tickers),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",   # stops proxies buffering the stream
        },
    )


@app.get("/stream/status")
def stream_status():
    """Diagnostics: is the feed on the WebSocket, on REST, or idle?"""
    if livefeed is None:
        return {"mode": "unavailable", "detail": "livefeed module not loaded"}
    return livefeed.FEED.status()
