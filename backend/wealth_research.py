"""Private, append-only analyst revisions. Public market feeds never see a desk id."""
from datetime import date, datetime
import json
import os
import re
import sqlite3
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

import wealth as W


class _Fields(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, str_strip_whitespace=True)


class Valuation(_Fields):
    flow: float = Field(gt=0, le=1e7)
    price: float = Field(gt=0, le=1e8)
    bear: float = Field(ge=-95, le=200)
    base: float = Field(ge=-95, le=200)
    bull: float = Field(ge=-95, le=200)
    rate: float = Field(gt=0, le=60)
    terminal: float = Field(ge=-10, le=15)
    rationale: str = Field(max_length=1000)
    as_of: date

    @model_validator(mode="after")
    def coherent(self):
        if self.rate <= self.terminal or not self.bear <= self.base <= self.bull:
            raise ValueError("Check discount rate and scenario order.")
        return self


class Commitment(_Fields):
    quote: str = Field(min_length=1, max_length=1000)
    source: str = Field(max_length=1500, pattern=r"^https?://[^\s]+$")
    given: date
    period: date
    basis: Literal["standalone", "consolidated"]
    metric: Literal["revenue", "pat", "growth", "opm", "margin"]
    op: Literal["gte", "lte"]
    target: float = Field(ge=-1e9, le=1e9)
    actual: float | None = None
    filing: str = Field(default="", max_length=1500)

    @model_validator(mode="after")
    def chronological(self):
        if self.given >= self.period or self.period.strftime("%m-%d") not in ("03-31", "06-30", "09-30", "12-31"):
            raise ValueError("Choose a reporting quarter ending after the statement.")
        return self


class Evidence(_Fields):
    name: str = Field(max_length=300)
    price: str = Field(max_length=80)
    as_of: str = Field(max_length=80)
    period: date | None = None
    basis: str = Field(max_length=80)
    filed: str = Field(max_length=80)
    source: str = Field(max_length=1500)
    metrics: dict[str, str] = Field(max_length=16)
    changes: list[str] = Field(max_length=12)
    flags: list[str] = Field(max_length=12)


class Projection(_Fields):
    sales: float = Field(gt=0, le=1e10)
    debt: float = Field(ge=0, le=1e10)
    cash: float = Field(ge=0, le=1e10)
    equity: float = Field(ge=-1e10, le=1e10)
    growth: float = Field(gt=-100, le=200)
    margin: float = Field(ge=-100, le=100)
    tax: float = Field(ge=0, le=100)
    capex: float = Field(ge=0, le=100)
    depreciation: float = Field(ge=0, le=100)
    working: float = Field(ge=0, le=100)
    interest: float = Field(ge=0, le=100)
    payout: float = Field(ge=0, le=100)
    anchor: str = Field(max_length=120)
    notes: str = Field(default="", max_length=1000)


class Segment(_Fields):
    name: str = Field(min_length=1, max_length=80)
    prior: float = Field(ge=0, le=1e10)
    sales: float = Field(ge=0, le=1e10)
    profit: float = Field(ge=-1e10, le=1e10)


class SegmentTable(_Fields):
    period: str = Field(min_length=1, max_length=80)
    source: str = Field(max_length=1500, pattern=r"^https?://[^\s]+$")
    rows: list[Segment] = Field(min_length=1, max_length=20)


class Revision(_Fields):
    segments: SegmentTable | None = None
    projection: Projection | None = None
    conviction: Literal["Unrated", "Low", "Medium", "High"] = "Unrated"
    catalyst: str = Field(default="", max_length=1000)
    watch: bool = False
    thesis: str = Field(default="", max_length=1500)
    risks: str = Field(default="", max_length=1500)
    next: str = Field(default="", max_length=1500)
    status: Literal["Researching", "Intact", "Under review", "Broken"] = "Researching"
    decision: Literal["Observe", "Buy", "Hold", "Reduce", "Exit", "Pass"] = "Observe"
    review: date | None = None
    growth: float | None = Field(default=None, ge=-100, le=10000)
    margin: float | None = Field(default=None, ge=-10000, le=100)
    model: Valuation | None = None
    guidance: list[Commitment] = Field(default_factory=list, max_length=60)
    evidence: Evidence


class Entry(_Fields):
    symbol: str = Field(min_length=1, max_length=32)
    action: Literal["Watch", "Unwatch", "Thesis", "Valuation", "Guidance", "Projection", "Segments"]
    data: Revision


class Write(Entry):
    base: int = Field(ge=0, strict=True)


class Imported(Entry):
    at: datetime
    author: str = Field(min_length=1, max_length=320)


class Conflict(Exception):
    pass


def _row(r):
    return {**dict(r), "data": json.loads(r["data"])}


def _quarters(symbols):
    """One batch against the local statements store. No crawl or quote requests."""
    if not symbols:
        return {}
    try:
        import fundamentals_store as statements
        if not os.path.isfile(statements.DB_PATH):
            return {}
        return {symbol: data["quarter"] for symbol, data in statements.latest_for(symbols).items()
                if data.get("quarter")}
    except (OSError, sqlite3.Error, ImportError):
        # An unavailable public store should never block access to private notes.
        return {}


def latest(uid):
    rows = W._conn().execute(
        "SELECT id,symbol,author,at,action,data,imported FROM wm_research WHERE id IN "
        "(SELECT max(id) FROM wm_research WHERE user_id=? GROUP BY symbol) ORDER BY id DESC", (uid,))
    items = [_row(r) for r in rows]
    first = W._conn().execute(
        "SELECT symbol,at,data FROM wm_research WHERE id IN "
        "(SELECT min(id) FROM wm_research WHERE user_id=? AND action='Thesis' GROUP BY symbol)", (uid,))
    originals = {}
    for row in first:
        data = json.loads(row["data"])
        originals[row["symbol"]] = {"at": row["at"], "thesis": data["thesis"],
                                    "decision": data["decision"], "evidence": data["evidence"]}
    quarters = _quarters([r["symbol"] for r in items if not r["symbol"].startswith("MF:")])
    for item in items:
        item["quarter"] = quarters.get(item["symbol"])
        item["original"] = originals.get(item["symbol"])
    return {"items": items}


def archive(uid, q="", symbol="", before=0, on=""):
    filters, params = ["user_id=?"], [uid]
    if symbol:
        filters.append("symbol=?")
        params.append(W.clean_symbol(symbol))
    if on:
        # UTC dates throughout the revision log. Backfilled imports keep their own date.
        filters.append("substr(at,1,10)<=?")
        params.append(date.fromisoformat(on).isoformat())
    if before < 0 or before > 2**63 - 1:
        raise ValueError("Invalid archive cursor.")
    if before:
        filters.append("id<?")
        params.append(before)
    if q.strip():
        filters.append("instr(lower(symbol||' '||at||' '||author||' '||action||' '||data),lower(?))>0")
        params.append(q.strip()[:150])
    rows = W._conn().execute("SELECT id,symbol,author,at,action,data,imported FROM wm_research WHERE "
                             + " AND ".join(filters) + " ORDER BY id DESC LIMIT 26", params).fetchall()
    return {"items": [_row(r) for r in rows[:25]], "more": len(rows) > 25}


def _parse(cls, payload):
    try:
        entry = cls.model_validate(payload)
    except ValidationError as exc:
        raise ValueError("Check the research fields. " + exc.errors()[0]["msg"]) from None
    entry.symbol = W.clean_symbol(entry.symbol)
    if entry.action == "Thesis" and not entry.data.thesis:
        raise ValueError("Add a thesis before saving.")
    if entry.action == "Segments" and not entry.data.segments:
        raise ValueError("Missing reported segments.")
    if entry.action == "Projection" and not entry.data.projection:
        raise ValueError("Missing forecast assumptions.")
    if entry.action == "Valuation" and not entry.data.model:
        raise ValueError("Missing valuation assumptions.")
    if entry.action == "Guidance" and not entry.data.guidance:
        raise ValueError("Missing management target.")
    if len(entry.data.model_dump_json()) > 100000:
        raise ValueError("Shorten the research entry.")
    return entry


def _insert(conn, uid, entry, at, author, imported=False):
    cur = conn.execute(
        "INSERT INTO wm_research(user_id,symbol,author,at,action,data,imported) VALUES (?,?,?,?,?,?,?)",
        (uid, entry.symbol, author, at, entry.action, entry.data.model_dump_json(), int(imported)))
    return cur.lastrowid


def save(uid, actor, payload):
    entry = _parse(Write, payload)
    conn = W._conn()
    with W._tx_immediate(conn):
        W._require_desk(uid)
        current = conn.execute("SELECT max(id) FROM wm_research WHERE user_id=? AND symbol=?",
                               (uid, entry.symbol)).fetchone()[0] or 0
        if entry.base != current:
            raise Conflict("Another edit was saved. Copy any unsaved work and reload before saving again.")
        at = W._now_iso()
        ident = _insert(conn, uid, entry, at, actor)
    return {**entry.model_dump(mode="json", exclude={"base"}), "id": ident, "at": at, "author": actor}


def export(uid):
    return [_row(r) for r in W._conn().execute(
        "SELECT symbol,author,at,action,data FROM wm_research WHERE user_id=? ORDER BY id", (uid,))]


def restore(conn, uid, rows):
    if not isinstance(rows, list):
        raise ValueError("Invalid research archive.")
    existing = {r[0] for r in conn.execute("SELECT DISTINCT symbol FROM wm_research WHERE user_id=?", (uid,))}
    for raw in rows:
        entry = _parse(Imported, raw)
        if entry.symbol in existing:
            raise ValueError(f"Research for {entry.symbol} already exists. Restore to an empty desk to keep both histories.")
        _insert(conn, uid, entry, entry.at.isoformat(), entry.author, imported=True)


def evidence(symbol, terms=""):
    """Return extracts from locally held public documents. No user-supplied URLs."""
    import announcements
    import concalls
    import filings_text

    symbol = W.clean_symbol(symbol)
    calls = []
    documents = {}
    for call in concalls.remembered(symbol)[:20]:
        url = call.get("pdf") or ""
        if not url.startswith(("https://", "http://")):
            continue
        lines = [str(g["said"])[:520] for g in ((call.get("digest") or {}).get("guidance") or [])[:8]
                 if isinstance(g, dict) and g.get("said")]
        calls.append({"quarter": call.get("quarter"), "at": call.get("at"), "url": url, "lines": lines})
        documents[url] = ("Earnings call " + str(call.get("quarter")), " ".join(lines))
    for filing in announcements.for_company(symbol, limit=60, ask=False).get("rows", []):
        url = filing.get("pdf") or ""
        if url.startswith(("https://", "http://")) and url not in documents:
            documents[url] = (filing.get("category") or "Filing", filing.get("headline") or "")
    words = set(re.findall(r"[a-z0-9]{3,}", terms.lower()[:160])) - {
        "the", "and", "does", "what", "how", "are", "for", "was", "company", "about", "this", "has", "from"}
    matches = []
    count = 0
    budget = 2_000_000
    if words:
        for url, (title, fallback) in documents.items():
            text = filings_text.cached(url) if budget else None
            if text:
                text = text[:min(budget, 150000)]
                budget -= len(text)
                count += 1
            body = re.sub(r"\s+", " ", (text or fallback)[:150000])
            best = 0
            snippet = ""
            for start in range(0, len(body), 320):
                excerpt = body[start:start+430].strip()
                score = len(words.intersection(re.findall(r"[a-z0-9]{3,}", excerpt.lower())))
                if score > best:
                    best, snippet = score, excerpt
            if best:
                matches.append({"url": url, "title": title, "text": snippet,
                                "score": best, "excerpt": bool(text)})
    matches.sort(key=lambda m: -m["score"])
    return {"calls": calls, "matches": matches[:8], "documents": len(documents), "indexed": count}
