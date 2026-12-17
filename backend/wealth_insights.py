"""
Wealth desk: what the book means, worked out from what it holds.

wealth.py answers "what is held, what is it worth, what is owed". This module
answers the questions a manager asks next, from the same ledger and the same
quotes, with no new data and nothing stored:

  health        one score out of 100 for a portfolio, built from six parts a
                manager would check by hand: how many names really carry it,
                how big the biggest is, how the Altaha Scores of what is held
                average out, how much sits in one sector, how much is idle in
                cash, and how far it fell from its peak. Every part goes to
                the page with its number and a sentence, like every score on
                this site.

  risk          volatility, the deepest fall and the worst day of TODAY'S
                holdings over the sessions the quotes carry (about thirty).
                It is the portfolio as it stands, walked back: deposits and
                trades in the window do not show up as returns.

  risk fit      each client has a risk profile. Their portfolio's measured
                risk is put beside it, so a conservative client carrying an
                aggressive book is seen before they call about it.

  tax           India's capital gains on listed shares, by FIFO lot: what has
                been booked this financial year as short-term and long-term,
                an estimate of the tax, losses that could be harvested, lots
                about to turn long-term, and how much of the yearly exemption
                is left. An estimate for planning, never a tax computation.

  goal          a target corpus and a date: how far along, what it needs a
                year from here, and what a monthly top-up would have to be.

  the book      where the growth came from (new money or the market), who
                the revenue depends on, what moved the book today, what is
                coming up, and a morning brief in plain sentences.

Everything here is pure: rows in, a payload out.
"""
from __future__ import annotations

import datetime as dt
import math

import wealth as W

# Capital gains on listed equity shares, as they stand from 23 July 2024.
STCG_RATE = 20.0          # % on gains from shares held twelve months or less
LTCG_RATE = 12.5          # % on long-term gains above the exemption
LTCG_EXEMPT = 125000.0    # rupees a financial year, per taxpayer
LT_DAYS = 365             # held for MORE than this many days is long-term
TAX_NOTE = ("An estimate for planning. Listed shares on FIFO lots, at the rates in force from 23 July 2024: "
            "20% short-term, 12.5% long-term above ₹1,25,000 a year, before surcharge and cess. "
            "Charges, grandfathering before 2018 and the client's other income are not in it. "
            "Their chartered accountant has the last word.")

ASSUMED_RETURN = 12.0     # % a year, for projecting a goal; said on the page
PROFILE_LEVEL = {"conservative": 1, "moderate": 2, "aggressive": 3}
LEVEL_WORD = {1: "low", 2: "medium", 3: "high"}

_r = W._r


def _closes(quote: dict) -> dict:
    return {d: float(c) for d, c in zip(quote.get("spark_dates") or [], quote.get("spark") or [])
            if W._num(c)}


def series_now(holdings: list, cash: float, quotes: dict, manual: dict, dates: list) -> list:
    """What TODAY'S holdings were worth on each of the last sessions. A name
    with no close that day carries its last one; a hand-priced name, or one
    with no history, stands still."""
    if not dates or not holdings:
        return []
    cols = []
    for h in holdings:
        q = float(h.get("qty") or 0)
        flat = h.get("ltp") if h.get("ltp") is not None else h.get("avg")
        closes = {} if h["symbol"] in (manual or {}) else _closes((quotes or {}).get(h["symbol"]) or {})
        last, col = None, []
        for d in dates:
            if d in closes:
                last = closes[d]
            col.append(q * (last if last is not None else (flat or 0)))
        if closes:
            # Before a name's first close, hold it at that first close.
            start = min(closes)
            col = [q * closes[start] if d < start else v for d, v in zip(dates, col)]
        cols.append(col)
    return [round(sum(c[i] for c in cols) + float(cash or 0), 2) for i in range(len(dates))]


def risk_of(series: list, dates: list) -> dict | None:
    """Annualised volatility, the deepest fall from a peak, and the best and
    worst single sessions of a value series."""
    pts = [(d, v) for d, v in zip(dates, series) if v and v > 0]
    if len(pts) < 8:
        return None
    rets = [(pts[i][0], pts[i][1] / pts[i - 1][1] - 1) for i in range(1, len(pts))]
    mean = sum(r for _, r in rets) / len(rets)
    var = sum((r - mean) ** 2 for _, r in rets) / max(1, len(rets) - 1)
    peak, dd, dd_on = pts[0][1], 0.0, None
    for d, v in pts:
        peak = max(peak, v)
        fall = v / peak - 1
        if fall < dd:
            dd, dd_on = fall, d
    worst = min(rets, key=lambda x: x[1])
    best = max(rets, key=lambda x: x[1])
    now = pts[-1][1]
    return {"sessions": len(pts), "vol_pct": _r(100 * math.sqrt(var) * math.sqrt(252)),
            "max_dd_pct": _r(100 * dd), "max_dd_on": dd_on,
            "worst": {"date": worst[0], "pct": _r(100 * worst[1]), "amount": _r(now * worst[1])},
            "best": {"date": best[0], "pct": _r(100 * best[1]), "amount": _r(now * best[1])},
            "window_pct": _r(100 * (pts[-1][1] / pts[0][1] - 1)),
            "up_days": sum(1 for _, r in rets if r > 0), "days": len(rets)}


def _ramp(x, full, zero) -> float:
    """1 at `full`, 0 at `zero`, straight between. Either may be the larger."""
    if x is None:
        return 0.5
    if full == zero:
        return 1.0
    return max(0.0, min(1.0, (x - zero) / (full - zero)))


def concentration(rows: list, cash: float = 0.0) -> dict:
    """How the money is spread. `rows` are {symbol, value, sector}. The
    effective number of holdings is 1 / Σ w², the count of equal positions
    that would be as concentrated: ten names with one at 70% carry like two."""
    vals = sorted((float(r.get("value") or 0) for r in rows if (r.get("value") or 0) > 0), reverse=True)
    total = sum(vals) + max(float(cash or 0), 0.0)
    if total <= 0 or not vals:
        return {"names": 0, "top1_pct": None, "top5_pct": None, "hhi": None, "effective": None,
                "top_sector": None, "top_sector_pct": None, "cash_pct": None}
    invested = sum(vals)
    hhi = sum((v / invested) ** 2 for v in vals)
    sectors = {}
    for r in rows:
        if (r.get("value") or 0) > 0:
            k = r.get("sector") or "Other"
            sectors[k] = sectors.get(k, 0.0) + float(r["value"])
    top_sec = max(sectors.items(), key=lambda kv: kv[1])
    return {"names": len(vals), "top1_pct": _r(100 * vals[0] / total), "top5_pct": _r(100 * sum(vals[:5]) / total),
            "hhi": _r(hhi, 4), "effective": _r(1 / hhi, 1) if hhi else None,
            "top_sector": top_sec[0], "top_sector_pct": _r(100 * top_sec[1] / total),
            "cash_pct": _r(100 * max(float(cash or 0), 0.0) / total)}


def quality(rows: list) -> dict:
    """The value-weighted Altaha Score of what is held, over the part of the
    portfolio that has a score."""
    total = sum(float(r.get("value") or 0) for r in rows)
    scored = [(float(r["value"]), float(r["score"])) for r in rows
              if W._num(r.get("score")) is not None and (r.get("value") or 0) > 0]
    cov = sum(v for v, _ in scored)
    if not scored or cov <= 0:
        return {"score": None, "covered_pct": 0.0}
    return {"score": _r(sum(v * s for v, s in scored) / cov, 1),
            "covered_pct": _r(100 * cov / total) if total > 0 else 0.0}


def health_of(rows: list, cash: float, risk: dict | None) -> dict | None:
    """One number out of 100, and the six parts it is made of."""
    conc = concentration(rows, cash)
    if not conc["names"]:
        return None
    q = quality(rows)
    eff, top1, sec, cashp = conc["effective"], conc["top1_pct"], conc["top_sector_pct"], conc["cash_pct"]
    dd = abs(risk["max_dd_pct"]) if risk else None
    parts = [
        {"key": "spread", "label": "Spread", "max": 25, "got": 25 * _ramp(eff, 10, 1),
         "value": f"{eff:g} effective holdings" if eff else "",
         "note": (f"{conc['names']} names that carry like {eff:g} equal ones. "
                  + ("Well spread." if eff >= 8 else "A few names do most of the work." if eff >= 4
                     else "It rides on very few names."))},
        {"key": "largest", "label": "Largest holding", "max": 20, "got": 20 * _ramp(top1, 15, 40),
         "value": f"{top1:g}% in one stock",
         "note": ("No single stock dominates." if top1 <= 15 else
                  "One stock is a large part of it." if top1 <= 30 else
                  "One stock can make or break this portfolio.")},
        {"key": "quality", "label": "Quality held", "max": 20,
         "got": 20 * (q["score"] / 100 if q["score"] is not None else 0.5),
         "value": f"Altaha Score {q['score']:g}" if q["score"] is not None else "Not scored",
         "note": (f"What is held averages {q['score']:g} out of 100 on the Altaha Score, weighted by value"
                  + ("." if q["covered_pct"] >= 99.5 else f"; {q['covered_pct']:g}% of it has a score.")
                  if q["score"] is not None else
                  "None of what is held has an Altaha Score yet, so this counts as average.")},
        {"key": "sector", "label": "Sector tilt", "max": 15, "got": 15 * _ramp(sec, 30, 60),
         "value": f"{sec:g}% in {conc['top_sector']}",
         "note": ("No one sector decides the result." if sec <= 30 else
                  f"A bad year for {conc['top_sector']} is a bad year here.")},
        {"key": "cash", "label": "Money at work", "max": 10, "got": 10 * _ramp(cashp, 10, 35),
         "value": f"{cashp:g}% in cash",
         "note": ("Nearly all of it is invested." if cashp <= 10 else "A good part of it is sitting idle.")},
        {"key": "drawdown", "label": "Recent fall", "max": 10, "got": 10 * _ramp(dd, 4, 18),
         "value": (f"{dd:g}% from its peak" if dd is not None else "Not enough history"),
         "note": ("Today's holdings barely dipped over the last sessions." if dd is not None and dd <= 4 else
                  "Today's holdings fell this far from their best level in the last sessions." if dd is not None
                  else "Needs a few more sessions of prices.")},
    ]
    score = round(sum(p["got"] for p in parts))
    for p in parts:
        p["got"] = _r(p["got"], 1)
    grade = "Strong" if score >= 80 else "Good" if score >= 65 else "Fair" if score >= 50 else "Needs work"
    weakest = min(parts, key=lambda p: p["got"] / p["max"])
    return {"score": score, "grade": grade, "parts": parts,
            "weakest": {"key": weakest["key"], "label": weakest["label"], "note": weakest["note"]}}


def risk_fit(profile: str, risk: dict | None, conc: dict) -> dict:
    """The client's stated risk profile beside what their portfolio measures."""
    want = PROFILE_LEVEL.get(profile, 2)
    if not risk or not conc.get("names"):
        return {"profile": profile, "measured": None, "fit": None,
                "note": "Not enough price history yet to measure this portfolio."}
    vol, top1 = risk["vol_pct"] or 0, conc["top1_pct"] or 0
    level = 1 if vol < 12 else 2 if vol < 20 else 3
    why = [f"{vol:g}% yearly swings"]
    if top1 > 35 and level < 3:
        level += 1
        why.append(f"{top1:g}% in one stock")
    fit = "above" if level > want else "below" if level < want else "match"
    word = LEVEL_WORD[level]
    a = "an" if profile[:1] in "aeiou" else "a"
    note = {"above": f"Carries {word} risk ({', '.join(why)}), more than {a} {profile} profile asks for.",
            "below": f"Carries {word} risk ({', '.join(why)}), calmer than {a} {profile} profile allows.",
            "match": f"Carries {word} risk ({', '.join(why)}), in line with {a} {profile} profile."}[fit]
    return {"profile": profile, "measured": word, "level": level, "want": want, "fit": fit, "note": note,
            "vol_pct": vol, "top1_pct": top1}


# ---------------------------------------------------------------------------
# Tax
# ---------------------------------------------------------------------------

def _term(buy: str, sell: str) -> str:
    return "long" if (W._d(sell) - W._d(buy)).days > LT_DAYS else "short"


def gains_rows(st: W.State, start: str = None, end: str = None) -> list:
    """Every sale, lot by lot: what was bought when, sold when, for how much."""
    out = []
    for sym, sold, bought, qty, cost, proceeds, _eid in st.chunks:
        if (start and sold < start) or (end and sold > end):
            continue
        out.append({"symbol": sym, "buy_date": bought, "sell_date": sold, "qty": _r(qty, 4),
                    "cost": _r(cost), "proceeds": _r(proceeds), "gain": _r(proceeds - cost),
                    "days": (W._d(sold) - W._d(bought)).days, "term": _term(bought, sold)})
    return out


def tax_of(st: W.State, prices: dict, on: str) -> dict:
    """Capital gains for the financial year `on` falls in, and what could
    still be done about them before it ends."""
    today = W._d(on)
    fy_s, fy_e = W.fy_of(today)
    rows = gains_rows(st, fy_s.isoformat(), on)
    st_gain = sum(r["gain"] for r in rows if r["term"] == "short")
    lt_gain = sum(r["gain"] for r in rows if r["term"] == "long")
    by_sym = {}
    for r in rows:
        b = by_sym.setdefault(r["symbol"], {"symbol": r["symbol"], "short": 0.0, "long": 0.0,
                                            "proceeds": 0.0, "cost": 0.0, "qty": 0.0})
        b[r["term"]] += r["gain"]
        b["proceeds"] += r["proceeds"]
        b["cost"] += r["cost"]
        b["qty"] += r["qty"]
    booked = sorted(by_sym.values(), key=lambda b: -(abs(b["short"]) + abs(b["long"])))
    for b in booked:
        for k in ("short", "long", "proceeds", "cost"):
            b[k] = _r(b[k])
        b["qty"] = _r(b["qty"], 4)

    # Set-off, the way the Act allows it: a short-term loss comes off any
    # gain; a long-term loss comes off long-term gains only.
    net_st, net_lt = st_gain, lt_gain
    if net_st < 0:
        net_lt += net_st
        net_st = 0.0
    taxable_lt = max(net_lt - LTCG_EXEMPT, 0.0)
    tax_st = STCG_RATE / 100 * max(net_st, 0.0)
    tax_lt = LTCG_RATE / 100 * taxable_lt
    exempt_left = max(LTCG_EXEMPT - max(net_lt, 0.0), 0.0)

    un_st = un_lt = 0.0
    harvest, turning, lt_gain_open = {}, [], 0.0
    for sym, lots in st.lots.items():
        p = prices.get(sym)
        if p is None:
            continue
        for lot in lots:
            q, cost, bought = lot[0], lot[1], lot[2]
            if q <= W._EPS:
                continue
            gain = q * (p - cost)
            held = (today - W._d(bought)).days
            long = held > LT_DAYS
            if long:
                un_lt += gain
                if gain > 0:
                    lt_gain_open += gain
            else:
                un_st += gain
            if gain < -0.5:
                h = harvest.setdefault(sym, {"symbol": sym, "loss": 0.0, "short": 0.0, "long": 0.0, "qty": 0.0})
                h["loss"] += -gain
                h["long" if long else "short"] += -gain
                h["qty"] += q
            elif gain > 0.5 and not long and LT_DAYS - held < 60:
                turns = W._d(bought) + dt.timedelta(days=LT_DAYS + 1)
                turning.append({"symbol": sym, "qty": _r(q, 4), "gain": _r(gain), "on": turns.isoformat(),
                                "days": (turns - today).days,
                                "saving": _r(gain * (STCG_RATE - LTCG_RATE) / 100)})
    harvest = sorted(harvest.values(), key=lambda h: -h["loss"])
    for h in harvest:
        for k in ("loss", "short", "long"):
            h[k] = _r(h[k])
        h["qty"] = _r(h["qty"], 4)
    turning.sort(key=lambda t: (t["days"], -t["gain"]))
    harvest_total = sum(h["loss"] for h in harvest)
    # Under India's Income Tax Act (Sec 70(3)): short-term losses set off
    # against short-term gains first and then long-term gains; long-term
    # losses can ONLY set off against long-term gains (never 20% STCG).
    st_loss = sum(h["short"] for h in harvest)
    lt_loss = sum(h["long"] for h in harvest)
    st_used_on_st = min(st_loss, max(net_st, 0.0))
    st_left = max(st_loss - st_used_on_st, 0.0)
    after_st = max(net_st - st_used_on_st, 0.0)
    after_lt = max(net_lt - (st_left + lt_loss), 0.0)
    tax_after = (STCG_RATE / 100 * after_st
                 + LTCG_RATE / 100 * max(after_lt - LTCG_EXEMPT, 0.0))
    harvest_saving = max(0.0, (tax_st + tax_lt) - tax_after)
    steps = [
        {"label": "Short-term gains booked", "formula": "sold within twelve months of buying", "value": _r(st_gain)},
        {"label": "Long-term gains booked", "formula": "held more than twelve months", "value": _r(lt_gain)},
    ]
    if st_gain < 0 and lt_gain > 0:
        steps.append({"label": "Short-term loss set off", "formula": "comes off the long-term gains",
                      "value": _r(max(st_gain, -lt_gain))})
    steps += [
        {"label": "Tax on short-term", "formula": f"{STCG_RATE:g}% × {W._inr(max(net_st, 0))}", "value": _r(tax_st)},
        {"label": "Tax on long-term",
         "formula": f"{LTCG_RATE:g}% × ({W._inr(max(net_lt, 0))} − {W._inr(LTCG_EXEMPT)} exempt), never below zero",
         "value": _r(tax_lt)},
        {"label": "Estimated tax so far", "formula": "before surcharge and cess", "value": _r(tax_st + tax_lt),
         "key": "total"},
    ]
    return {"fy": W.fy_label(today), "fy_end": fy_e.isoformat(), "days_left": (fy_e - today).days,
            "short": _r(st_gain), "long": _r(lt_gain), "net_short": _r(net_st), "net_long": _r(net_lt),
            "tax_short": _r(tax_st), "tax_long": _r(tax_lt), "est_tax": _r(tax_st + tax_lt),
            "exempt_left": _r(exempt_left), "tax_free_room": _r(min(exempt_left, lt_gain_open)),
            "unrealised_short": _r(un_st), "unrealised_long": _r(un_lt),
            "booked": booked[:40], "sales": len(rows),
            "harvest": harvest[:12], "harvest_total": _r(harvest_total), "harvest_saving": _r(harvest_saving),
            "turning": turning[:12], "steps": steps,
            "rates": {"short": STCG_RATE, "long": LTCG_RATE, "exempt": LTCG_EXEMPT}}


# ---------------------------------------------------------------------------
# Profit booked, sale by sale
# ---------------------------------------------------------------------------

def bookings_of(client: dict, events: list, st: W.State, settles: list, on: str, limit: int = 30) -> dict:
    """Every sale as one line a manager can read to a client: what was sold,
    what it had cost, what it made, and the manager's share of that.

    The share shown for one sale is share % × its profit after that sale's
    charges, and nothing for a loss. It is that sale's part of the bill, not
    the bill: an earlier loss still to be made back, a hurdle or a fixed fee
    are settled across the period, on the Fees tab."""
    share = float(client["terms"].get("share_pct") or 0)
    charges = {e.get("id"): float(e.get("charges") or 0) for e in events if e["kind"] == "sell"}
    billed_to = settles[-1]["period_end"] if settles else ""
    rows, order = {}, []
    for n, (sym, sold, bought, qty, cost, proceeds, eid) in enumerate(st.chunks):
        key = (sym, sold, eid)
        b = rows.get(key)
        if b is None:
            b = rows[key] = {"event_id": eid, "symbol": sym, "date": sold, "qty": 0.0, "cost": 0.0,
                             "proceeds": 0.0, "bought": bought, "_days": 0.0, "_long": 0.0, "_n": n}
            order.append(key)
        held = (W._d(sold) - W._d(bought)).days
        b["qty"] += qty
        b["cost"] += cost
        b["proceeds"] += proceeds
        b["bought"] = min(b["bought"], bought)
        b["_days"] += held * qty
        if held > LT_DAYS:
            b["_long"] += qty
    today = W._d(on)
    fy_s = W.fy_of(today)[0].isoformat()
    fy = {"profit": 0.0, "commission": 0.0, "wins": 0, "losses": 0, "to_bill": 0.0}
    out = []
    for key in order:
        b = rows[key]
        ch = charges.get(b["event_id"], 0.0)
        profit = b["proceeds"] - b["cost"] - ch
        fee = share / 100 * profit if profit > 0 else 0.0
        billed = bool(billed_to) and b["date"] <= billed_to
        days = b.pop("_days") / b["qty"] if b["qty"] else 0
        long_q = b.pop("_long")
        seq = b.pop("_n")
        b.update({"price": _r(b["proceeds"] / b["qty"]) if b["qty"] else None,
                  "avg_buy": _r(b["cost"] / b["qty"]) if b["qty"] else None,
                  "charges": _r(ch), "profit": _r(profit),
                  "pct": _r(100 * profit / b["cost"], 1) if b["cost"] else None,
                  "days": int(round(days)),
                  "term": "long" if long_q >= b["qty"] - W._EPS else "short" if long_q <= W._EPS else "mixed",
                  "share_pct": share, "commission": _r(fee), "keeps": _r(profit - fee),
                  "billed": billed, "_seq": seq})
        b["qty"], b["cost"], b["proceeds"] = _r(b["qty"], 4), _r(b["cost"]), _r(b["proceeds"])
        if b["date"] >= fy_s:
            fy["profit"] += profit
            fy["commission"] += fee
            fy["wins" if profit > 0 else "losses"] += 1
        if not billed:
            fy["to_bill"] += fee
        out.append(b)
    out.sort(key=lambda b: (b["date"], b["_seq"]), reverse=True)
    for b in out:
        b.pop("_seq")
    t = client["terms"]
    unbilled_losses = sum(b["profit"] for b in out if not b["billed"] and b["profit"] < 0)
    unbilled_wins = sum(b["profit"] for b in out if not b["billed"] and b["profit"] > 0)
    net_unbilled_share = share / 100 * max(0.0, unbilled_wins + unbilled_losses)
    return {"rows": out[:limit], "count": len(out),
            # With no hurdle and no fixed fee, a sale's share IS its part of
            # the bill. With either, the bill is worked out across the period.
            "exact": not (t.get("hurdle_pct") or t.get("fixed_pct") or t.get("fixed_amount")),
            "has_unbilled_losses": unbilled_losses < -0.5,
            "net_to_bill": _r(net_unbilled_share),
            "fy": {k: (_r(v) if isinstance(v, float) else v) for k, v in fy.items()}}


# ---------------------------------------------------------------------------
# A goal
# ---------------------------------------------------------------------------

def goal_of(goal: dict | None, value: float, on: str) -> dict | None:
    """How far a portfolio is along the way to a target corpus by a date."""
    if not goal or not W._num(goal.get("amount")):
        return None
    amount, by = float(goal["amount"]), goal.get("by")
    value = max(float(value or 0), 0.0)
    out = {"name": goal.get("name") or "Goal", "amount": _r(amount), "by": by,
           "progress_pct": _r(min(100 * value / amount, 999)) if amount > 0 else None,
           "gap": _r(max(amount - value, 0.0)), "assumed_pct": ASSUMED_RETURN}
    days = (W._d(by) - W._d(on)).days if by else 0
    out["days_left"] = days
    years = days / 365.25
    if value >= amount:
        out.update({"status": "reached", "line": "Reached. The portfolio is worth more than the goal."})
        return out
    if days <= 0:
        out.update({"status": "due", "line": f"The date has passed with {W._inr(amount - value)} still to go."})
        return out
    need = ((amount / value) ** (1 / years) - 1) * 100 if value > 0 and years > 0.08 else None
    projected = value * (1 + ASSUMED_RETURN / 100) ** years
    months = max(int(round(years * 12)), 1)
    rm = (1 + ASSUMED_RETURN / 100) ** (1 / 12) - 1
    short = amount - projected
    sip = short * rm / ((1 + rm) ** months - 1) if short > 0 else 0.0
    out.update({"need_pct": _r(need, 1) if need is not None and need < 1000 else None,
                "projected": _r(projected), "monthly": _r(sip, 0),
                "status": "on_track" if projected >= amount else "behind"})
    if projected >= amount:
        out["line"] = (f"On track: at {ASSUMED_RETURN:g}% a year it reaches {W._inr(round(projected))} "
                       f"by {W._nice(by)}, with nothing added.")
    else:
        out["line"] = (f"Needs {out['need_pct']:g}% a year with nothing added, or about "
                       f"{W._inr(round(sip))} a month at {ASSUMED_RETURN:g}% a year."
                       if out["need_pct"] is not None else
                       f"About {W._inr(round(sip))} a month at {ASSUMED_RETURN:g}% a year would get there.")
    return out


# ---------------------------------------------------------------------------
# One client
# ---------------------------------------------------------------------------

def client_extras(client: dict, st: W.State, holdings: list, cash: float, value: float,
                  quotes: dict, manual: dict, prices: dict, on: str, dates: list,
                  events: list = None, settles: list = None) -> dict:
    """What compute_client adds for one client. `_series` and `_flows` are for
    the book's own totals and are taken off before the payload leaves."""
    series = series_now(holdings, cash, quotes, manual, dates)
    risk = risk_of(series, dates) if series else None
    conc = concentration(holdings, cash)
    # "risk" is the client's stated profile; the measured figures are risk_now.
    return {"risk_now": risk, "concentration": conc, "health": health_of(holdings, cash, risk),
            "risk_fit": risk_fit(client.get("risk") or "moderate", risk, conc),
            "tax": tax_of(st, prices, on), "goal_view": goal_of(client.get("goal"), value, on),
            "bookings": bookings_of(client, events or [], st, settles or [], on),
            "_series": series, "_flows": list(st.flows)}


# ---------------------------------------------------------------------------
# The whole book
# ---------------------------------------------------------------------------

def _months_back(today: dt.date, n: int = 12) -> list:
    out, y, m = [], today.year, today.month
    for _ in range(n):
        out.append(f"{y:04d}-{m:02d}")
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    return list(reversed(out))


def _short(v) -> str:
    v = float(v or 0)
    a, sign = abs(v), "−" if v < -0.5 else ""
    if a >= 1e7:
        return f"{sign}₹{a / 1e7:.2f} Cr"
    if a >= 1e5:
        return f"{sign}₹{a / 1e5:.2f} L"
    return sign + W._inr(round(a)).replace("−", "")


def _pct(v, dp=1) -> str:
    return f"{'+' if v > 0 else '−' if v < 0 else ''}{abs(v):.{dp}f}%"


def build(book: dict, on: str) -> dict:
    """The book's own insights, from the clients compute_book has valued."""
    today = W._d(on)
    clients = book["clients"]
    live = [c for c in clients if c["status"] != "closed"]
    t = book["totals"]
    aum = t["aum"] or 0.0
    dates = (book.get("spark") or {}).get("dates") or []

    # Every stock, across clients.
    stocks = {}
    for c in live:
        for h in c["holdings"]:
            s = stocks.setdefault(h["symbol"], {"symbol": h["symbol"], "name": h.get("name"),
                                                "sector": h.get("sector"), "score": h.get("score"),
                                                "value": 0.0, "pnl": 0.0, "day": 0.0, "holders": 0,
                                                "change_pct": h.get("change_pct")})
            s["value"] += h["value"] or 0
            s["pnl"] += (h["pnl"] or 0) + (h.get("realised") or 0)
            s["day"] += h.get("day_change") or 0
            s["holders"] += 1
        for x in c.get("closed") or []:
            if not x.get("held"):
                s = stocks.setdefault(x["symbol"], {"symbol": x["symbol"], "name": None, "sector": None,
                                                    "score": None, "value": 0.0, "pnl": 0.0, "day": 0.0,
                                                    "holders": 0, "change_pct": None})
                s["pnl"] += x["pnl"] or 0
    held = [s for s in stocks.values() if s["value"] > 0]

    series = []
    if dates:
        for i in range(len(dates)):
            series.append(sum((c.get("_series") or [0] * len(dates))[i] if c.get("_series") else (c["value"] or 0)
                              for c in live))
    risk = risk_of(series, dates) if series else None
    conc = concentration(held, t["cash"] or 0)
    health = health_of(held, t["cash"] or 0, risk)
    q = quality(held)
    weak = sorted([s for s in held if W._num(s.get("score")) is not None and s["score"] < 40],
                  key=lambda s: -s["value"])[:5]

    # Where the growth came from: new money, month by month, and the market.
    months = _months_back(today)
    flow = {m: {"month": m, "inflow": 0.0, "outflow": 0.0, "joined": 0} for m in months}
    for c in live:
        for d, amt in c.get("_flows") or []:
            m = d[:7]
            if m in flow:
                flow[m]["inflow" if amt < 0 else "outflow"] += abs(amt)
        if c["since"][:7] in flow:
            flow[c["since"][:7]]["joined"] += 1
    mrows = [{"month": m, "inflow": _r(f["inflow"]), "outflow": _r(f["outflow"]),
              "net": _r(f["inflow"] - f["outflow"]), "joined": f["joined"]} for m, f in flow.items()]
    net_12m = sum(r["net"] for r in mrows)
    growth = {"months": mrows, "net_12m": _r(net_12m), "capital": t["capital"], "profit": t["profit"],
              "aum": t["aum"], "earned_pct": _r(100 * (t["profit"] or 0) / aum) if aum > 0 else None}

    movers = sorted([s for s in held if abs(s["day"]) > 0.5], key=lambda s: -s["day"])
    ups = [{"symbol": s["symbol"], "amount": _r(s["day"]), "pct": s["change_pct"]} for s in movers[:3] if s["day"] > 0]
    downs = [{"symbol": s["symbol"], "amount": _r(s["day"]), "pct": s["change_pct"]}
             for s in reversed(movers[-3:]) if s["day"] < 0]
    ranked = sorted(stocks.values(), key=lambda s: -s["pnl"])
    made = sum(s["pnl"] for s in ranked if s["pnl"] > 0)
    lost = sum(s["pnl"] for s in ranked if s["pnl"] < 0)

    def contrib(s):
        return {"symbol": s["symbol"], "name": s["name"], "pnl": _r(s["pnl"]), "holders": s["holders"],
                "held": s["value"] > 0,
                "share_pct": _r(100 * s["pnl"] / (made if s["pnl"] > 0 else lost)) if (made if s["pnl"] > 0 else lost) else None}
    attribution = {"winners": [contrib(s) for s in ranked[:5] if s["pnl"] > 0.5],
                   "losers": [contrib(s) for s in reversed(ranked[-5:]) if s["pnl"] < -0.5],
                   "made": _r(made), "lost": _r(lost)}

    # Revenue: who it depends on, and the pace it is running at.
    year_ago = (today - dt.timedelta(days=365)).isoformat()
    rev, run_rate = [], 0.0
    for c in live:
        f = c["fee"]
        billed = sum(s["amount"] for s in c["settlements"] if s["status"] in ("due", "paid")
                     and s["period_end"] >= year_ago)
        pace = (f["total"] or 0) / f["days"] * 365 if f["days"] and f["days"] >= 14 else None
        if pace:
            run_rate += pace
        rev.append({"id": c["id"], "name": c["name"], "color": c["color"], "accrued": f["total"] or 0,
                    "billed_12m": _r(billed), "pace": _r(pace) if pace is not None else None,
                    "value": c["value"],
                    "yield_pct": _r(100 * pace / c["value"], 2) if pace and (c["value"] or 0) > 0 else None})
    rev.sort(key=lambda r: -(r["accrued"] + r["billed_12m"]))
    rev_total = sum(r["accrued"] + r["billed_12m"] for r in rev)
    for r in rev:
        r["share_pct"] = _r(100 * (r["accrued"] + r["billed_12m"]) / rev_total) if rev_total > 0 else None
    revenue = {"run_rate": _r(run_rate), "yield_pct": _r(100 * run_rate / aum, 2) if aum > 0 and run_rate else None,
               "total_12m": _r(rev_total), "by_client": rev[:12],
               "top3_pct": _r(sum((r["share_pct"] or 0) for r in rev[:3])) if rev_total > 0 else None,
               "per_client": _r(run_rate / len(live)) if live and run_rate else None}

    suit = [{"id": c["id"], "name": c["name"], "color": c["color"], **(c.get("risk_fit") or {}),
             "health": (c.get("health") or {}).get("score"), "grade": (c.get("health") or {}).get("grade"),
             "value": c["value"]} for c in live if c["holdings"]]
    suit.sort(key=lambda s: ({"above": 0, "below": 2, "match": 3}.get(s.get("fit"), 4), -(s["value"] or 0)))

    taxes = []
    for c in live:
        x = c.get("tax") or {}
        if x.get("sales") or x.get("harvest") or x.get("turning"):
            taxes.append({"id": c["id"], "name": c["name"], "color": c["color"], "short": x["short"],
                          "long": x["long"], "est_tax": x["est_tax"], "harvest_total": x["harvest_total"],
                          "harvest_saving": x["harvest_saving"], "exempt_left": x["exempt_left"],
                          "tax_free_room": x["tax_free_room"], "turning": len(x["turning"])})
    taxes.sort(key=lambda r: -(r["est_tax"] + r["harvest_total"]))
    first = next((c["tax"] for c in live if c.get("tax")), None)
    tax = {"fy": first["fy"] if first else W.fy_label(today),
           "fy_end": first["fy_end"] if first else W.fy_of(today)[1].isoformat(),
           "days_left": first["days_left"] if first else (W.fy_of(today)[1] - today).days,
           "short": _r(sum(r["short"] for r in taxes)), "long": _r(sum(r["long"] for r in taxes)),
           "est_tax": _r(sum(r["est_tax"] for r in taxes)),
           "harvest_total": _r(sum(r["harvest_total"] for r in taxes)),
           "harvest_saving": _r(sum(r["harvest_saving"] for r in taxes)),
           "tax_free_room": _r(sum(r["tax_free_room"] for r in taxes)),
           "turning": sum(r["turning"] for r in taxes), "clients": taxes[:60], "note": TAX_NOTE}

    # What is coming up, soonest first.
    cal = []
    horizon = (today + dt.timedelta(days=60)).isoformat()
    for c in live:
        f = c["fee"]
        if (c["terms"]["share_pct"] or c["terms"]["fixed_pct"] or c["terms"].get("fixed_amount")) and (c["events"] or c["terms"].get("fixed_amount")) and on <= f["next_due"] <= horizon:
            cal.append({"date": f["next_due"], "kind": "fee", "client_id": c["id"], "name": c["name"],
                        "color": c["color"],
                        "text": f"{c['name']}'s {c['terms']['period']} period ends. "
                                f"{W._inr(round(f['total'] or 0))} accrued so far."})
        for tl in (c.get("tax") or {}).get("turning") or []:
            if tl["days"] <= 45:
                cal.append({"date": tl["on"], "kind": "tax", "client_id": c["id"], "name": c["name"],
                            "color": c["color"],
                            "text": f"{c['name']}'s {tl['symbol']} turns long-term. Selling after this date "
                                    f"saves about {W._inr(round(tl['saving']))} in tax."})
        g = c.get("goal_view")
        if g and g.get("status") in ("behind", "on_track") and 0 < g["days_left"] <= 90:
            cal.append({"date": g["by"], "kind": "goal", "client_id": c["id"], "name": c["name"],
                        "color": c["color"], "text": f"{c['name']}'s goal “{g['name']}” falls due, "
                                                     f"{g['progress_pct']:g}% of the way there."})
    if 0 <= (W.fy_of(today)[1] - today).days <= 60:
        cal.append({"date": W.fy_of(today)[1].isoformat(), "kind": "fy", "client_id": None, "name": "",
                    "color": "gold", "text": "The financial year ends. Last day to book a loss or use "
                                             "this year's long-term exemption."})
    cal.sort(key=lambda e: (e["date"], e["kind"]))
    for e in cal:
        e["days"] = (W._d(e["date"]) - today).days

    # The morning brief: the book in a few plain sentences.
    brief = []
    if live and aum > 0:
        day, dp = t["day_change"] or 0, t["day_pct"]
        line = f"The book is worth {_short(aum)}"
        if abs(day) > 0.5 and dp is not None:
            line += f", {'up' if day > 0 else 'down'} {_short(abs(day))} today ({_pct(dp, 2)})"
            lead = ups if day > 0 else downs
            drag = downs if day > 0 else ups
            if lead:
                line += ". " + " and ".join(x["symbol"] for x in lead[:2]) + " did most of it"
                if drag:
                    line += f"; {drag[0]['symbol']} pulled the other way"
        brief.append({"icon": "home", "tone": "up" if day > 0.5 else "dn" if day < -0.5 else "flat",
                      "text": line + ".", "go": "overview"})
        profit = t["profit"] or 0
        brief.append({"icon": "up" if profit >= 0 else "down", "tone": "up" if profit >= 0 else "dn",
                      "text": f"Since the start it has {'made' if profit >= 0 else 'lost'} {_short(abs(profit))} "
                              f"on {_short(t['capital'])} of clients' money. {t['in_profit']} of "
                              f"{t['active'] + t['paused']} clients are in profit"
                              + (f", {t['below_hwm']} below their high-water mark." if t["below_hwm"] else "."),
                      "go": "clients"})
        ready = sum(1 for c in live if c["fee"]["overdue"] and (c["fee"]["total"] or 0) > 0.5)
        fee_line = f"{_short(t['accrued'])} of commission has accrued"
        if ready:
            fee_line += f"; {ready} period{'s have' if ready != 1 else ' has'} ended and can be settled"
        if (t.get("due") or 0) > 0.5:
            fee_line += f"; {_short(t['due'])} is billed and not yet paid"
        brief.append({"icon": "coins", "tone": "gold", "text": fee_line + ".", "go": "fees"})
        if health:
            brief.append({"icon": "shield", "tone": "flat",
                          "text": f"Book health is {health['score']} out of 100 ({health['grade'].lower()}). "
                                  f"Weakest part: {health['weakest']['label'].lower()}. {health['weakest']['note']}",
                          "go": "insights"})
        hot = [s for s in suit if s.get("fit") == "above"]
        if hot:
            names = ", ".join(s["name"] for s in hot[:2]) + (f" and {len(hot) - 2} more" if len(hot) > 2 else "")
            brief.append({"icon": "alert", "tone": "dn",
                          "text": f"{names} {'carry' if len(hot) > 1 else 'carries'} more risk than "
                                  f"{'their profiles ask' if len(hot) > 1 else 'their profile asks'} for.",
                          "go": "insights/risk"})
        if tax["harvest_total"] > 5000 and tax["harvest_saving"] > 500:
            brief.append({"icon": "bill", "tone": "flat",
                          "text": f"{_short(tax['harvest_total'])} of losses could be booked before "
                                  f"{W._nice(tax['fy_end'])} to save clients about {_short(tax['harvest_saving'])} in tax.",
                          "go": "insights/tax"})
        if cal:
            e = cal[0]
            when = "today" if e["days"] == 0 else "tomorrow" if e["days"] == 1 else f"in {e['days']} days"
            brief.append({"icon": "bell", "tone": "flat", "text": f"Next up, {when}: {e['text']}", "go": "overview"})

    booked = {"profit": 0.0, "commission": 0.0, "wins": 0, "losses": 0, "to_bill": 0.0}
    for c in live:
        for k, v in ((c.get("bookings") or {}).get("fy") or {}).items():
            booked[k] += v
    booked = {k: (_r(v) if isinstance(v, float) else v) for k, v in booked.items()}

    for s in held:
        s["value"], s["pnl"], s["day"] = _r(s["value"]), _r(s["pnl"]), _r(s["day"])
    return {"brief": brief, "booked": booked, "health": health, "risk": risk, "concentration": conc,
            "quality": dict(q, weak=[{"symbol": s["symbol"], "score": s["score"], "value": _r(s["value"]),
                                      "holders": s["holders"]} for s in weak]),
            "growth": growth, "movers": {"up": ups, "down": downs}, "attribution": attribution,
            "revenue": revenue, "suitability": suit[:80], "tax": tax, "calendar": cal[:14],
            "series": {"dates": dates if series else [], "values": [round(v, 2) for v in series]}}
