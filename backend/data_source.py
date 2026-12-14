"""
Altaha Screener — Data Layer

Wraps yfinance with an in-memory cache (30 min; 5 min while the market
trades) so repeated lookups and the leaderboard don't hammer the provider, plus ownership extraction from the
quarterly shareholding data where published.

A price history never goes back a session: the last settled sessions of every
history fetched are remembered (settled_bars.py), and put back when a later
fetch comes without them. After midnight in India the index feed does exactly
that for some hours.
"""

import datetime as dt
import threading
import time
import pandas as pd
import yfinance as yf

import listings
import market_calendar
import settled_bars

try:
    import dhan_source as dhan
except Exception:      # module optional
    dhan = None

_CACHE = {}
_TTL = 1800  # 30 minutes
# A Dhan history whose bar for today could not be built from the live quote.
# Kept briefly, so a burst of requests does not refetch it, but not for the
# half hour a complete one is: the last session's close is not today's price.
MISSING_TODAY_TTL = 60
# While the market trades, the last bar is a price that moves. Half an hour
# of it cached was a stock page opening up to thirty minutes behind the tape.
# Five minutes, from the open until the closing price has settled. The page
# itself ticks from the live feed on top of this; this is what it opens with,
# and what the score and the levels are worked out from.
SESSION_TTL = 300
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
SESSION_OPEN_MIN = 9 * 60 + 15     # 09:15
SESSION_SETTLED_MIN = 16 * 60      # 16:00: the closing price is in by then
MAX_CACHE = 120        # bounded for a 512 MB instance


def _px_ttl(now=None):
    """How long a price history fetched `now` may be served from the cache.

    Short while the session is on. Before the open on a trading day, never
    past the open: a history cached at 09:10 would otherwise open the session
    with yesterday's close for its price and yesterday's move for today's.
    A weekend or a trading holiday has no session: the usual half hour."""
    n = (now or dt.datetime.now(IST)).astimezone(IST)
    if not market_calendar.trading_day(n.date()):
        return _TTL
    mins = n.hour * 60 + n.minute
    if SESSION_OPEN_MIN <= mins < SESSION_SETTLED_MIN:
        return SESSION_TTL
    if mins < SESSION_OPEN_MIN:
        to_open = (SESSION_OPEN_MIN - mins) * 60 - n.second
        return max(1, min(_TTL, to_open))
    return _TTL


def _cget(k):
    hit = _CACHE.get(k)
    if hit and (time.time() - hit[0]) < hit[2]:
        return hit[1]
    return None


_evict_lock = threading.Lock()


def _cput(k, v, ttl=_TTL):
    if len(_CACHE) >= MAX_CACHE:
        # drop the oldest third rather than growing without bound.
        # One thread at a time, and from a snapshot: the sort used to look
        # each key up again in the live cache, so a second thread evicting
        # at the same moment raised KeyError out of a price lookup.
        with _evict_lock:
            if len(_CACHE) >= MAX_CACHE:
                aged = sorted(list(_CACHE.items()), key=lambda kv: kv[1][0])
                for old, _hit in aged[: MAX_CACHE // 3]:
                    _CACHE.pop(old, None)
    _CACHE[k] = (time.time(), v, ttl)


class NotFound(Exception):
    pass


# The engine's scores need this many sessions of prices: moving averages,
# a year's range and the levels all read back that far.
MIN_SESSIONS = 60


class NewListing(NotFound):
    """
    The company is listed but has traded fewer than MIN_SESSIONS sessions, so
    there is not yet enough history to score. `hist` is what there is (it can
    be empty when the provider has no prices for it yet).

    A NotFound on purpose: every caller that already handles NotFound (the
    scan, portfolios, share cards) keeps treating it as "cannot score". Only
    the stock page looks closer, so a company listed last month is not
    reported as a spelling mistake.
    """

    def __init__(self, sym, ticker=None, hist=None):
        super().__init__(sym)
        self.sym, self.ticker, self.hist = sym, ticker, hist


def _yahoo_name(sym):
    """Yahoo's name for a candidate ticker. Only a BSE-only company's differs
    (534708.BO is SHANTIGURU.BO there); anything else, a bare US ticker
    included, is asked for exactly as written."""
    return listings.yahoo_ticker(sym) if listings.is_bse_code(sym) else sym


def resolve(raw: str):
    """
    Resolve a symbol to (sym, yfinance_ticker, price_history).

    Price history comes from Dhan when a valid token is configured (faster,
    live, no datacenter throttling); otherwise from Yahoo. The yfinance
    Ticker object is always returned because fundamentals, shareholding and
    quarterly results still come from Yahoo — Dhan does not publish them.
    """
    raw = raw.strip().upper()
    # Indian listings are tried BEFORE the bare symbol.
    #
    # The bare symbol used to come first, so any NSE ticker that collides with
    # a US one silently resolved to the American company. AGI is the case that
    # exposed it: bare AGI is Alamos Gold on the NYSE at USD 36.45, while
    # AGI.NS is AGI Greenpac on the NSE at INR 796.15. A tracked AGI Greenpac
    # position added at INR 774.80 was therefore marked at Alamos Gold's price
    # and reported as -95.3% — and that figure is not merely displayed, it
    # becomes the row's alpha, which feeds the archetype record that weights
    # every conviction score.
    #
    # This is an NSE screener: every other part of it assumes INR, so an
    # Indian listing must win a collision. The bare symbol is kept as a last
    # resort rather than dropped, so a genuinely foreign ticker still
    # resolves. Explicit suffixes and ^INDEX symbols are used exactly as given.
    #
    # A six-digit number is a BSE scrip code: the key of a company listed on
    # BSE alone (listings.py). It is only ever a .BO ticker; no NSE symbol
    # and no US ticker is all digits.
    if "." in raw or raw.startswith("^"):
        candidates = [raw]
    elif listings.is_bse_code(raw):
        candidates = [listings.ticker_key(raw)]
    else:
        candidates = [f"{raw}.NS", f"{raw}.BO", raw]

    # The best short history seen on the way, for NewListing. Never cached
    # under px:: : every other caller reads that cache as "long enough".
    short = None

    # Dhan first, for Indian equities only
    if dhan is not None and dhan.configured() and (
            "." not in raw or raw.endswith((".NS", ".BO"))):
        base = raw.replace(".NS", "").replace(".BO", "")
        if not raw.startswith("^"):
            # A dual-listed company asked for by its BSE ticker is still read
            # from its NSE listing, as it always was; only a scrip code is BSE.
            tk = listings.ticker_key(base)
            key = f"px::{tk}"
            cached = _cget(key)
            if cached is not None:
                return tk, yf.Ticker(listings.yahoo_ticker(tk)), cached
            try:
                df = dhan.daily_ohlcv(base)
            except Exception:
                df = None
            if df is not None and 0 < len(df) < MIN_SESSIONS:
                df.attrs.update(price_source="Dhan", adjustment="unverified")
                short = (tk, yf.Ticker(listings.yahoo_ticker(tk)), df)
            if df is not None and len(df) >= MIN_SESSIONS:
                df.attrs.update(price_source="Dhan", adjustment="unverified")
                # A refetch can add a session or correct one. It can never
                # take the newest one away: settled_bars.py has the night
                # this was found on.
                df = settled_bars.keep(tk, df)
                _cput(key, df, MISSING_TODAY_TTL if df.attrs.get("today_missing") else _px_ttl())
                return tk, yf.Ticker(listings.yahoo_ticker(tk)), df

    for sym in candidates:
        cached = _cget(f"px::{sym}")
        if cached is not None:
            return sym, yf.Ticker(_yahoo_name(sym)), cached
        try:
            # `sym` is the site's name for the listing and what is returned;
            # Yahoo is asked by its own name, which differs for a BSE-only
            # company (534708.BO here, SHANTIGURU.BO there).
            t = yf.Ticker(_yahoo_name(sym))
            h = t.history(period="1y", auto_adjust=True)
            if (short is None and h is not None and 0 < len(h) < MIN_SESSIONS
                    and sym.endswith((".NS", ".BO"))):
                h2 = h.dropna(subset=["Close"])
                if len(h2):
                    h2.attrs.update(price_source="Yahoo Finance", adjustment="adjusted")
                    short = (sym, t, h2)
            if h is not None and len(h) >= MIN_SESSIONS:
                h = h.dropna(subset=["Close"])
                h.attrs.update(price_source="Yahoo Finance", adjustment="adjusted")
                h = settled_bars.keep(sym, h)
                _cput(f"px::{sym}", h, _px_ttl())
                return sym, t, h
        except Exception:
            continue
    if short is not None:
        raise NewListing(*short)
    raise NotFound(raw)


def with_stored_profile(symbol, info, price=None):
    """
    `info` with its identity fields filled from the stored Yahoo profile where
    the live read left them empty. Never overrides a live value. Never raises.

    Yahoo's live `info` call is the one most often refused from a datacenter
    address, and when it fails the scan banked the company with no sector, no
    industry and its ticker for a name — the Universe Scan then printed
    "Sector unavailable" on every row, and the v4 ranker lost the sector and
    business-model peer pools for those names. The fundamentals crawl already
    stores the same Yahoo fields for almost every NSE company, so a refusal
    no longer costs the classification.

    Same source, same taxonomy: yf_profile holds Yahoo's own sector and
    industry, so a filled row is grouped with its live-read peers, never
    beside them under a different name for the same industry.
    """
    out = dict(info or {})
    raw = (symbol or "").strip().upper()
    if raw.startswith("^") or (("." in raw) and not raw.endswith((".NS", ".BO"))):
        return out
    base = raw.replace(".NS", "").replace(".BO", "")
    if all(out.get(k) for k in ("sector", "industry", "longName", "marketCap")):
        return out
    try:
        import fundamentals_store
        p = fundamentals_store.yf_profile(base)
    except Exception:
        p = None
    if not p:
        return out
    if not out.get("sector") and p.get("sector"):
        out["sector"] = p["sector"]
    if not out.get("industry") and p.get("industry"):
        out["industry"] = p["industry"]
    if not (out.get("longName") or out.get("shortName")) and p.get("company"):
        out["longName"] = p["company"]
    if not out.get("marketCap"):
        # Issued shares do not move with the market; the price does. Today's
        # price times the stored share count is today's size, where the stored
        # market cap is the size on the day the profile was read.
        try:
            shares, px = float(p.get("shares") or 0), float(price or 0)
        except (TypeError, ValueError):
            shares = px = 0
        if shares > 0 and px > 0:
            out["marketCap"] = shares * px
        elif p.get("market_cap"):
            out["marketCap"] = p["market_cap"]
    out.setdefault("profile_source", "stored Yahoo profile")
    return out


def dividend_yield_pct(info, price=None):
    """
    Dividend yield as a PERCENTAGE (0.49 means 0.49%), or None.

    Computed as the annual dividend per share over the price wherever both are
    known, because that division has no unit convention to get wrong. Yahoo's
    own `dividendYield` does: it is a percentage today (RELIANCE 0.49, TCS
    3.12) and used to be a fraction. Code that told the two apart by magnitude
    — "anything at or below 1 must be a fraction" — multiplied every yield
    under 1% by a hundred and printed Reliance's 0.49% as 49%. No threshold
    can separate 0.49% from 49%, so none is used: the reported field is the
    fallback, read as the percentage the provider now sends.

    `trailingAnnualDividendYield` is not used: it is a fraction, and it reads
    0.0 for companies that plainly pay a dividend.
    """
    info = info or {}

    def pos(v):
        try:
            f = float(v)
        except (TypeError, ValueError):
            return None
        return f if f == f and 0 < f < float("inf") else None

    px = pos(price) or pos(info.get("currentPrice")) or pos(info.get("regularMarketPrice"))
    rate = pos(info.get("dividendRate")) or pos(info.get("trailingAnnualDividendRate"))
    if px and rate:
        return round(rate / px * 100, 2)
    try:
        dy = float(info.get("dividendYield"))
    except (TypeError, ValueError):
        return None
    if dy != dy or dy < 0 or dy == float("inf"):
        return None
    return round(dy, 2)


def overview_history(symbol, ticker, history, info, price):
    """Recover distributions on Dhan-backed stock pages only.

    The Dhan candles have no corporate actions. Use the same Yahoo ticker that
    resolve() selected. Keep price, volume and score inputs on the original
    feed. Cache a miss too, and never issue this request in the bulk scanner.
    """
    if (ticker is None or not isinstance(history, pd.DataFrame) or history.empty
            or history.attrs.get("price_source") != "Dhan" or "Dividends" in history
            or dividend_yield_pct(info, price) is not None):
        return history
    try:
        end = pd.Timestamp(history.index[-1]).date()
        key = f"distributions::{symbol}::{end}"
        events = _cget(key)
        if events is None:
            try:
                daily = ticker.history(period="2y", interval="1d", auto_adjust=False,
                                       actions=True, timeout=3)
                # Require the same final session. A missing or later close
                # could cross a split or distribution boundary.
                if (daily is None or daily.empty or pd.Timestamp(daily.index[-1]).date() != end
                        or not .95 <= float(daily["Close"].iloc[-1]) / float(price) <= 1.05):
                    raise ValueError("Unmatched daily close")
                events = daily[["Dividends", "Stock Splits"]].copy()
                _cput(key, events, ttl=6 * 3600)
            except Exception:
                _cput(key, False, ttl=300)
                return history
        return history if events is False else events
    except (TypeError, ValueError, IndexError, AttributeError):
        return history


def overview_inputs(info, bs, history, price):
    """Fill only absent header fields, without changing scoring inputs or cached frames.

    Use common equity and ordinary shares from ONE statement. Reject stale,
    split-affected and currency-mismatched inputs. A missing distribution is
    not proof of a zero dividend. No extra network requests on the scan path.
    """
    import math

    def number(value):
        try:
            n = float(value)
            return n if math.isfinite(n) else None
        except (ValueError, TypeError, OverflowError):
            return None

    data = dict(info or {})
    sources = {}
    px = number(price)
    try:
        end = pd.Timestamp(history.index[-1]).date()
        sources["price_date"] = end.isoformat()
    except (AttributeError, IndexError, TypeError, ValueError):
        return data, sources

    book = number(data.get("bookValue"))
    same_currency = not (data.get("currency") and data.get("financialCurrency")
                         and data["currency"] != data["financialCurrency"])
    if book is None and same_currency and isinstance(bs, pd.DataFrame) and not bs.empty:
        try:
            col = max(bs.columns)
            date = pd.Timestamp(col).date()
            equity = number(bs.at["Common Stock Equity", col])
            shares = number(bs.at["Ordinary Shares Number", col])
            live = number(data.get("sharesOutstanding"))
            split = False
            if "Stock Splits" in history:
                events = history["Stock Splits"]
                split = events[events.index.date > date].fillna(0).ne(0).any()
            if (0 <= (end - date).days <= STORED_ANNUAL_FRESH_DAYS
                    and equity is not None and shares and shares > 0 and not split
                    and (live is None or abs(live / shares - 1) <= .05)):
                book = data["bookValue"] = equity / shares
                sources["book_value"] = date.isoformat()
        except (KeyError, TypeError, ValueError, AttributeError):
            pass
    if not px or px <= 0:
        return data, sources
    if book and book > 0 and (number(data.get("priceToBook")) is None or "book_value" in sources):
        data["priceToBook"] = px / book
        sources["price_to_book"] = sources.get("book_value", "profile")
    if dividend_yield_pct(data, px) is None and "Dividends" in history:
        try:
            start = pd.Timestamp(end) - pd.DateOffset(years=1)
            dividends = history["Dividends"].copy()
            dividends.index = dividends.index.tz_localize(None).normalize()
            annual = dividends[dividends.index > start]
            gaps = annual.index.to_series().diff().dt.days
            if (len(annual) >= 220 and annual.index.is_monotonic_increasing
                    and annual.index.is_unique and gaps.max() <= 10
                    and (annual.index[0] - start).days <= 7 and annual.ge(0).all()
                    and number(annual.sum()) and annual.sum() > 0):
                data["trailingAnnualDividendRate"] = float(annual.sum())
                sources["dividend_yield"] = end.isoformat()
        except (AttributeError, TypeError, ValueError):
            pass
    return data, sources


def _pct(val):
    """Normalise a holding figure to a 0-1 fraction, or None."""
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    if f != f:                       # NaN
        return None
    if f > 1.0:                      # given as a percentage, not a fraction
        f = f / 100.0
    return f if 0 <= f <= 1 else None


def ownership(t) -> dict:
    """
    Extract institutional (FII+DII) and promoter/insider holding.
    Indian coverage is patchy — returns {} rather than guessing.
    """
    out = {}

    # Preferred: major_holders breakdown
    try:
        mh = t.major_holders
        if mh is not None and not mh.empty:
            if "Value" in mh.columns:                       # newer yfinance: labelled index
                for label, val in mh["Value"].items():
                    key = str(label).lower()
                    if "institutionspercentheld" in key.replace(" ", ""):
                        out["institutions_pct"] = _pct(val)
                    elif "insiderspercentheld" in key.replace(" ", ""):
                        out["insiders_pct"] = _pct(val)
            elif mh.shape[1] >= 2:                          # older: 2 unnamed columns
                for _, row in mh.iterrows():
                    desc = str(row.iloc[1]).lower()
                    if "institution" in desc:
                        out["institutions_pct"] = _pct(str(row.iloc[0]).replace("%", ""))
                    elif "insider" in desc:
                        out["insiders_pct"] = _pct(str(row.iloc[0]).replace("%", ""))
    except Exception:
        pass

    # Fallback: info fields
    if "institutions_pct" not in out or out.get("institutions_pct") is None:
        try:
            info = t.info or {}
            out["institutions_pct"] = _pct(info.get("heldPercentInstitutions"))
            out["insiders_pct"] = out.get("insiders_pct") or _pct(info.get("heldPercentInsiders"))
        except Exception:
            pass

    return {k: v for k, v in out.items() if v is not None}


def shareholding(t) -> dict:
    """
    Build the fullest shareholding picture the provider publishes.

    Indian shareholding patterns are quarterly filings under LODR Reg 31.
    Coverage via this provider is partial — anything missing is reported as
    unpublished rather than estimated.
    """
    own = ownership(t)
    out = {
        "promoter_pct": own.get("insiders_pct"),
        "institutions_pct": own.get("institutions_pct"),
        "public_pct": None,
        "institutions_float_pct": None,
        "institutions_count": None,
        "as_of": None,
        "top_holders": [],
        "mf_holders": [],
    }

    # Extra figures from major_holders
    try:
        mh = t.major_holders
        if mh is not None and not mh.empty and "Value" in mh.columns:
            for label, val in mh["Value"].items():
                key = str(label).lower().replace(" ", "")
                if "institutionsfloatpercentheld" in key:
                    out["institutions_float_pct"] = _pct(val)
                elif "institutionscount" in key:
                    try:
                        out["institutions_count"] = int(float(val))
                    except (TypeError, ValueError):
                        pass
    except Exception:
        pass

    # Derived residual — only when both known and arithmetic is sane
    p, i = out["promoter_pct"], out["institutions_pct"]
    if p is not None and i is not None:
        rest = 1.0 - p - i
        out["public_pct"] = round(rest, 4) if -0.005 <= rest <= 1.0 else None
        if out["public_pct"] is not None and out["public_pct"] < 0:
            out["public_pct"] = 0.0

    def _holders(frame, cap=6):
        rows = []
        if frame is None or getattr(frame, "empty", True):
            return rows
        cols = {str(c).lower().strip(): c for c in frame.columns}

        def pick(*names):
            for n in names:
                if n in cols:
                    return cols[n]
            return None

        c_name = pick("holder", "name")
        c_pct = pick("pctheld", "% out", "pctout", "percentheld")
        c_sh = pick("shares")
        c_val = pick("value")
        c_dt = pick("date reported", "datereported", "date")

        for _, r in frame.head(cap).iterrows():
            item = {"name": str(r[c_name]) if c_name else None,
                    "pct": _pct(r[c_pct]) if c_pct else None,
                    "shares": None, "value": None, "date": None}
            if c_sh:
                try:
                    item["shares"] = int(float(r[c_sh]))
                except (TypeError, ValueError):
                    pass
            if c_val:
                try:
                    item["value"] = float(r[c_val])
                except (TypeError, ValueError):
                    pass
            if c_dt:
                try:
                    item["date"] = str(r[c_dt])[:10]
                except Exception:
                    pass
            if item["name"]:
                rows.append(item)
        return rows

    try:
        out["top_holders"] = _holders(t.institutional_holders)
    except Exception:
        pass
    try:
        out["mf_holders"] = _holders(t.mutualfund_holders, cap=5)
    except Exception:
        pass

    dates = [h["date"] for h in out["top_holders"] + out["mf_holders"] if h.get("date")]
    if dates:
        out["as_of"] = max(dates)

    out["published"] = any(out[k] is not None for k in
                           ("promoter_pct", "institutions_pct")) or bool(out["top_holders"])
    return out


# An annual statement is refreshed once a year; one whose newest year ended
# longer ago than this has missed an annual report and is read live instead.
STORED_ANNUAL_FRESH_DAYS = 365 + 150


def stored_statements(sym: str, today=None):
    """
    (financials, balance_sheet, cashflow) as yfinance shapes them — line items
    down the index, period-end Timestamps across the columns, newest first —
    from the Yahoo statements the fundamentals crawl already stored, or None.

    None whenever any of the three is missing or the income statement's newest
    year looks overdue, so the caller reads Yahoo live instead. Never raises.
    """
    # Only an NSE listing, or a BSE-only company by its scrip code: the store
    # is keyed by the bare NSE symbol or the code, and a bare ticker here is a
    # US one — AGI is Alamos Gold, not AGI Greenpac.
    raw = (sym or "").strip().upper()
    if not (raw.endswith(".NS") or (raw.endswith(".BO") and listings.is_bse_code(raw))):
        return None
    base = raw[:-3]
    try:
        import fundamentals_store
        frames = []
        for statement in ("income", "balance", "cashflow"):
            grid = fundamentals_store.yf_statement(base, statement, "annual")
            if not grid["periods"] or not grid["rows"]:
                return None
            cols = [pd.Timestamp(p) for p in grid["periods"]]
            data = {pd.Timestamp(p): [r.get(p) for r in grid["rows"]]
                    for p in grid["periods"]}
            frames.append(pd.DataFrame(data, index=[r["item"] for r in grid["rows"]],
                                       columns=cols, dtype=float))
    except Exception:
        return None
    newest = frames[0].columns[0].date()
    today = today or pd.Timestamp.today().date()
    if (today - newest).days > STORED_ANNUAL_FRESH_DAYS:
        return None
    return tuple(frames)


def fundamentals(sym: str, t):
    """Return (financials, balance_sheet, cashflow, info_dict). Never raises.

    The three statements come from the stored Yahoo tables where the crawl
    holds them, which saves three provider calls on every cold stock page and
    portfolio row; `info` (valuation, sector, ownership) is still read live.
    """
    cached = _cget(f"fn::{sym}")
    if cached is not None:
        return cached

    fin = bs = cf = pd.DataFrame()
    info = {}
    held = stored_statements(sym)
    if held is not None:
        fin, bs, cf = held
    for attr, target in (() if held is not None else
                         (("financials", "fin"), ("balance_sheet", "bs"), ("cashflow", "cf"))):
        try:
            val = getattr(t, attr)
            if target == "fin":
                fin = val
            elif target == "bs":
                bs = val
            else:
                cf = val
        except Exception:
            pass
    try:
        info = dict(t.info or {})
    except Exception:
        info = {}
    info = with_stored_profile(sym, info)

    info.update(ownership(t))
    out = (fin, bs, cf, info)
    _cput(f"fn::{sym}", out)
    return out
