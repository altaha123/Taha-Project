"""
Altaha Screener — Alert delivery  (v25)

WHAT CHANGED FROM v23 AND WHY
-----------------------------
1. THE MESSAGES WERE UNREADABLE ON A PHONE.
   v23 sent numbers in Telegram's proportional body font, so nothing lined
   up: "Entry 1,044" and "Stop 1,028" sat at different x-positions and the
   eye had to re-parse every line. Every figure now goes inside a <code>
   block, which Telegram renders monospaced, and the labels are padded to a
   fixed width. Same information, one glance instead of five seconds.

2. THE MESSAGES HAD NO FIXED SKELETON.
   Optional fields (vwap, regime, filing) were appended in whatever order
   they happened to exist, so no two messages had the same shape and you
   could not learn where to look. Every alert now has exactly four zones in
   exactly this order:  identity -> what happened -> the numbers -> context.
   Absent context is omitted, never reordered.

3. NEW vs REPEAT WAS INVISIBLE.
   A symbol re-firing after its 90-minute cooldown looked identical to a
   first sighting. Alerts now carry a sequence number for the day and are
   marked AGAIN when that symbol has already fired.

4. ONE RETRY, AND ONLY TO STRIP HTML.
   A 429 or a 502 from Telegram dropped the alert silently. Now: up to three
   attempts, honouring Retry-After on 429 and backing off on 5xx and network
   errors, with the HTML-stripped retry kept as the last resort.

5. SILENT FAILURE WAS INVISIBLE.
   Delivery outcome is recorded per send. health() exposes it so the Live
   view can show "Telegram verified 09:14" instead of making you press
   "Test alert" to find out.

6. DUPLICATE DIGESTS.
   If a pass produced a byte-identical digest to the previous one — which
   happens when the scanner restarts and re-detects the same setup — it is
   dropped rather than buzzing twice.

TWO LANES (v25)
---------------
The breakout engine now runs two lanes side by side: Classic (today's
calls, unchanged) and ★ Select (fewer, stricter calls). A Classic card is
byte-for-byte what it was; a Select card carries one extra line under the
title. When both lanes flag one break the owner gets ONE full card, and if
Select confirms a break Classic already called, a short "Select confirms"
line instead of a second card (intraday.py decides which; this file only
words them). Follow-ups after a call (half-book reached, target, stop loss)
are short one-liners, private only, and off unless ALERT_UPDATES_TG asks.

Environment (unchanged):
    TELEGRAM_BOT_TOKEN        from @BotFather
    TELEGRAM_CHAT_ID          your own chat
    TELEGRAM_PUBLIC_CHAT_ID   optional group or channel
    TELEGRAM_PUBLIC_STYLE     full (default): the group gets the owner's cards
                              facts: the older facts-only card
"""

import collections
import datetime as dt
import hashlib
import html
import os
import re
import threading
import time

import requests

TG_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
TG_CHAT = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
TG_PUBLIC = os.environ.get("TELEGRAM_PUBLIC_CHAT_ID", "").strip()
# The link visitors press to join the public channel. Optional: when the
# public chat id is a channel username (@name) the link is built from it.
# Set this for a private channel's invite link (https://t.me/+...).
TG_JOIN = os.environ.get("TELEGRAM_CHANNEL_URL", "").strip()
# What the group gets for a breakout call:
#   full   the very card the owner's chat gets: buy, stop loss, target (default)
#   facts  the older facts-only card: what broke, on what volume, the price
# Publishing entry, stop and target to a public audience is research advice
# in SEBI's eyes; "facts" is the setting for a group that is not registered.
TG_PUBLIC_STYLE = (os.environ.get("TELEGRAM_PUBLIC_STYLE", "").strip().lower() or "full")

WA_TOKEN = os.environ.get("WHATSAPP_TOKEN", "").strip()
WA_PHONE_ID = os.environ.get("WHATSAPP_PHONE_ID", "").strip()
WA_TO = os.environ.get("WHATSAPP_TO", "").strip()
WA_TEMPLATE = os.environ.get("WHATSAPP_TEMPLATE", "").strip()
# Easiest personal WhatsApp setup (2 minutes, free): CallMeBot
WA_CALLMEBOT_PHONE = os.environ.get("WHATSAPP_CALLMEBOT_PHONE", "").strip()
WA_CALLMEBOT_KEY = os.environ.get("WHATSAPP_CALLMEBOT_KEY", "").strip()
# Twilio WhatsApp sandbox / Business number
TWILIO_SID = os.environ.get("TWILIO_ACCOUNT_SID", "").strip()
TWILIO_TOKEN = os.environ.get("TWILIO_AUTH_TOKEN", "").strip()
TWILIO_WA_FROM = os.environ.get("TWILIO_WHATSAPP_FROM", "whatsapp:+14155238886").strip()

_WA_LAST = {"ok": None, "at": None, "detail": "not sent yet", "sent_today": 0, "day": None, "ideas_hash": None}

TIMEOUT = 12
MAX_ATTEMPTS = 3

KIND_LABEL = {
    "RVOL": "Volume spike",
    "RVOL_DOWN": "Heavy selling",
    "ORB": "Opening range break",
    "ORB_DOWN": "Opening range breakdown",
    "LEVEL": "Level break",
    # Intraday breakouts (breakouts.py), up and down.
    "BO_BASE": "Base breakout", "BO_HIGH52": "52-week high breakout",
    "BO_HIGH20": "20-day high breakout", "BO_PDH": "Yesterday's high broken",
    "BO_ORB": "Opening range breakout", "BO_RANGE": "Intraday range breakout",
    "BO_BASE_DN": "Base breakdown", "BO_LOW52": "52-week low breakdown",
    "BO_LOW20": "20-day low breakdown", "BO_PDL": "Yesterday's low broken",
    "BO_ORB_DN": "Opening range breakdown", "BO_RANGE_DN": "Intraday range breakdown",
    # Setups the day itself makes (the Select lane's two new ones).
    "BO_HOD": "Fresh day-high breakout", "BO_LOD": "Fresh day-low breakdown",
    "BO_VWAP": "VWAP pullback reclaim", "BO_VWAP_DN": "VWAP pullback breakdown",
}

# The one line a ★ Select or 📈 Swing call carries under its title.
# No number in it: it says which lane, not how good on a scale.
SELECT_LINE = "★ <b>Select</b> · one of today's strongest setups"
SWING_LINE = "📈 <b>Swing · 5–15 days</b> · positional breakout"
SWING_PUBLIC_LINE = "📈 <b>Swing watch</b> · multi-day breakout"

# Delivery memory, read by health() and by the Live view.
_LAST = {"ok": None, "at": None, "detail": "no send attempted yet",
         "sent_today": 0, "failed_today": 0, "day": None, "last_hash": None}


def join_url():
    """The public channel's t.me link, or None. Only t.me links are ever
    returned: whatever is in the environment ends up behind a button on
    the public site."""
    import re as _re
    if _re.fullmatch(r"https://(t|telegram)\.me/[A-Za-z0-9_+\-]{5,64}", TG_JOIN):
        return TG_JOIN
    for v in (TG_JOIN, TG_PUBLIC):
        if v.startswith("@") and _re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{4,31}", v[1:]):
            return "https://t.me/" + v[1:]
    return None


def public_full() -> bool:
    """True when the group gets the same call cards as the owner's chat."""
    return bool(TG_PUBLIC) and TG_PUBLIC_STYLE != "facts"


def send_group(text: str, background: bool = False) -> bool:
    """One message to the group, as it is. False when no group is set.
    background=True hands it to the sender thread (see _send)."""
    if not TG_PUBLIC or not text:
        return False
    ok, _detail = _send(TG_PUBLIC, text, background=background)
    return ok


def whatsapp_provider() -> str:
    """Active WhatsApp transport: callmebot, twilio, meta, or none."""
    if WA_CALLMEBOT_PHONE and WA_CALLMEBOT_KEY:
        return "callmebot"
    if TWILIO_SID and TWILIO_TOKEN and WA_TO:
        return "twilio"
    if WA_TOKEN and WA_PHONE_ID and WA_TO:
        return "meta"
    return "none"


def whatsapp_configured() -> bool:
    return whatsapp_provider() != "none"


def configured() -> bool:
    return bool(TG_TOKEN and TG_CHAT) or whatsapp_configured()


def _e(s):
    return html.escape(str(s), quote=False)


def _money(v):
    """1042.3 -> '1,042.30'. Indian grouping is not used here on purpose:
    lakh/crore separators make two prices of different magnitude harder to
    compare at a glance, which is the whole job of this column."""
    try:
        return f"{float(v):,.2f}"
    except (TypeError, ValueError):
        return str(v)


# ---------------------------------------------------------------------------
# Formatting
#
# Four zones, always in this order, never reordered:
#   1  identity     direction, sequence, symbol, score
#   2  event        one line: what happened, on what volume, where in the range
#   3  numbers      monospaced block, labels padded to a fixed width
#   4  context      filing / index / vwap — omitted when absent
# ---------------------------------------------------------------------------

def _headline_line(a):
    """Zone 2. One line, always the same grammar: event — volume, position."""
    kind = KIND_LABEL.get(a["kind"], a["kind"])
    bits = [kind]
    if a.get("rvol"):
        bits.append(f"{a['rvol']}× normal volume")
    rp = a.get("range_pos")
    if rp is not None:
        pct = int(float(rp) * 100)
        where = "up the day's range" if a.get("direction", "UP") == "UP" else "down the day's range"
        bits.append(f"{pct}% {where}")
    return " · ".join(bits)


def _numbers_block(a):
    """Zone 3. Monospaced so the decimals line up. Telegram renders <code>
    in its mono face on every client, which <b> and plain text do not."""
    if a.get("level") is not None:
        # A breakout: the level it broke, then the trade. "Half" is one risk
        # from the entry — where to book half and move the stop to cost.
        rows = [
            ("Level", _money(a.get("level")), ""),
            ("Entry", _money(a.get("entry")), ""),
            ("Stop", _money(a.get("stop")),
             f"-{a['risk_pct']}%" if a.get("risk_pct") is not None else ""),
        ]
        if a.get("t1") is not None:
            rows.append(("Half", _money(a["t1"]), "1:1"))
        rows.append(("Target", _money(a.get("target")),
                     f"1:{a['rr']}" if a.get("rr") is not None else ""))
    else:
        rows = [
            ("Now", _money(a.get("price")), ""),
            ("Entry", _money(a.get("entry")), ""),
            ("Stop", _money(a.get("stop")),
             f"-{a['risk_pct']}%" if a.get("risk_pct") is not None else ""),
            ("Target", _money(a.get("target")),
             f"1:{a['rr']}" if a.get("rr") is not None else ""),
        ]
    width = max(len(_money(r[1])) for r in rows)
    out = []
    for label, value, tail in rows:
        line = f"{label:<7}{value:>{width}}"
        if tail:
            line += f"  {tail}"
        out.append(line)
    return "<code>" + _e("\n".join(out)) + "</code>"


def _context_lines(a):
    """Zone 4. Only what exists, in a fixed order."""
    out = []
    f = a.get("filing")
    if f:
        out.append("\U0001F4CE " + _e(f"{f.get('line', '')} · {f.get('category', '')}"))
    # NOTE: index regime is deliberately not repeated per alert — the digest
    # header carries it once. Repeating it made every card look different
    # depending on which optional fields happened to be present.
    tail = []
    if a.get("vwap"):
        tail.append(f"VWAP {_money(a['vwap'])}")
    if a.get("day_rvol"):
        tail.append(f"{a['day_rvol']}× on the day")
    if tail:
        out.append(_e(" · ".join(tail)))
    return out


def format_alert(a, seq=None, repeat=False):
    """Full private version — includes the trade plan."""
    arrow = "▲" if a.get("direction", "UP") == "UP" else "▼"
    head = f"{arrow} "
    if seq:
        head += f"{seq} · "
    head += f"<b>{_e(a['symbol'])}</b>"
    if a.get("level") is not None:
        head += " · " + ("BUY" if a.get("direction", "UP") == "UP" else "SELL")
    if a.get("score") is not None:
        head += f" · score {a['score']}"
    if repeat:
        head += "  <i>(again)</i>"

    parts = [head, _e(_headline_line(a)), _numbers_block(a)]
    parts += _context_lines(a)
    if a.get("why"):
        parts.append("<i>" + _e(str(a["why"])[:260]) + "</i>")
    return "\n".join(parts)


CALL_LABEL = {"INTRADAY": "Intraday call", "CONSOLIDATION": "Consolidation breakout",
              "SWING": "Swing breakout"}
# The badge each kind of call wears, up and down.
CALL_ICON = {("CONSOLIDATION", True): "🚀", ("CONSOLIDATION", False): "💥",
             ("INTRADAY", True): "⚡", ("INTRADAY", False): "⚡",
             ("SWING", True): "📈", ("SWING", False): "📉"}
RULE = "━━━━━━━━━━━━━━━"


def _rupee(v):
    m = _money(v)
    return "₹" + m if m and m[0].isdigit() else m


def _clock(hhmm):
    """'10:42' -> '10:42 am', '14:05' -> '2:05 pm'."""
    try:
        h, m = (int(x) for x in str(hhmm).split(":")[:2])
        return f"{(h - 1) % 12 + 1}:{m:02d} {'am' if h < 12 else 'pm'}"
    except (ValueError, TypeError):
        return ""


def _hashtag(sym):
    """Telegram hashtags stop at the first character that is not a letter,
    digit or underscore: M&M would tag as #M. Those characters are dropped."""
    import re as _re
    tag = _re.sub(r"[^A-Za-z0-9_]", "", str(sym))
    return "#" + tag if tag else ""


def _level_name(a):
    """What the level is, e.g. 'The top of a 64-day consolidation'. Older
    logged calls carry it only inside the headline, after the price."""
    name = a.get("level_name")
    if not name:
        head = str(a.get("headline") or "")
        name = head.split(", ", 1)[1] if ", " in head else ""
    # A card is read on a phone by someone who may not trade: the one desk
    # word a day-made level could bring with it is put in plain words. No
    # Classic level is named this way, so a Classic card is unchanged.
    name = str(name).replace("VWAP", "the day's average price")
    return name[:1].upper() + name[1:]


def _is_select(a):
    """Old logged rows carry no engine: they are Classic."""
    return (a.get("engine") or "classic") == "select"


def _is_swing(a):
    """Multi-day positional breakout call."""
    return (a.get("engine") == "swing" or a.get("horizon") == "swing"
            or a.get("call") == "SWING")


def _brief_context_lines(a):
    """Plain-English strength clues from the daily chart, delivery, and sector.
    Emits nothing when those fields are absent, keeping legacy cards identical.
    Zero jargon: no score, VWAP, index, RSI, 1:2, or R."""
    up = a.get("direction", "UP") == "UP"
    out = []
    bits1 = []
    tr = a.get("daily_trend")
    if up:
        if tr == "strong_up":
            bits1.append("Strong daily uptrend")
        elif tr == "up":
            bits1.append("Daily uptrend")
    else:
        if tr == "strong_down":
            bits1.append("Strong daily downtrend")
        elif tr == "down":
            bits1.append("Daily downtrend")
    coil = a.get("coil_ratio")
    try:
        if coil is not None and float(coil) <= 0.78:
            bits1.append("tight coil before break" if bits1 else "Tight coil before break")
    except (TypeError, ValueError):
        pass
    if bits1:
        out.append("📊 " + _e(" · ".join(bits1)))

    bits2 = []
    lead = a.get("leader_score")
    try:
        if up and lead is not None and float(lead) >= 70:
            bits2.append("Market leader")
    except (TypeError, ValueError):
        pass
    dp, dm = a.get("deliv_pct"), a.get("deliv_mult")
    try:
        if up and dp is not None and dm is not None and float(dm) >= 1.5 and float(dp) >= 45:
            lbl = f"high delivery ({int(round(float(dp)))}%)"
            bits2.append(lbl if bits2 else lbl[:1].upper() + lbl[1:])
    except (TypeError, ValueError):
        pass
    sp, sec = a.get("sector_pct"), a.get("sector_short")
    try:
        if sec and sp is not None and ((up and float(sp) >= 0.4) or (not up and float(sp) <= -0.4)):
            sign = "+" if float(sp) >= 0 else "−"
            bits2.append(f"{sec} sector with it ({sign}{abs(float(sp)):.1f}%)")
    except (TypeError, ValueError):
        pass
    if bits2:
        out.append("🏅 " + _e(" · ".join(bits2)))
    return out


def _event_lines(a):
    """The lines both cards share: what was crossed, what it is, on what
    volume, and how the stock stands on the day."""
    up = a.get("direction", "UP") == "UP"
    lines = [("📈 Crossed above " if up else "📉 Fell below ") + f"<b>{_e(_rupee(a.get('level')))}</b>"]
    name = _level_name(a)
    if name:
        lines.append(("🧱 " if a.get("call") in ("CONSOLIDATION", "SWING") else "📍 ") + _e(name))
    if a.get("rvol"):
        lines.append(f"🔊 Volume <b>{a['rvol']}×</b> normal")
    return lines


def _head(a, label_side):
    up = a.get("direction", "UP") == "UP"
    call = "SWING" if _is_swing(a) else (a.get("call") or "INTRADAY")
    icon = CALL_ICON.get((call, up), "⚡")
    side = ("🟢 BUY " if up else "🔴 SELL ") if label_side else ""
    mv = a.get("move_pct")
    move = ""
    if not label_side:
        move = "  🟢 ▲" if up else "  🔴 ▼"
        if mv is not None:
            move += f" {'+' if mv >= 0 else '−'}{abs(mv):.1f}%"
    return (f"{side}<b>{_e(a['symbol'])}</b>" + move,
            f"{icon} <b>{_e(CALL_LABEL.get(call, 'Intraday call'))}</b>"
            + (f"  ·  {_e(_clock(a.get('time')))}" if _clock(a.get("time")) else ""))


def format_call(a):
    """
    The full call, for the owner's private chat: what to do, in which stock,
    at what price, where to get out, and why — laid out to be read in one
    glance on a phone lock screen.
    """
    up = a.get("direction", "UP") == "UP"
    swing = _is_swing(a)
    ctx = _brief_context_lines(a)
    title, kind = _head(a, label_side=True)
    banner = [SWING_LINE] if swing else ([SELECT_LINE] if _is_select(a) else [])
    nums = [f"{'💰 Buy at' if up else '💰 Sell at'}  <b>{_e(_rupee(a.get('entry')))}</b>",
            f"🛑 Stop loss  <b>{_e(_rupee(a.get('stop')))}</b>"]
    if a.get("t1") is not None and (swing or (_is_select(a) and ctx)):
        nums.append(f"✅ Half-book  <b>{_e(_rupee(a.get('t1')))}</b> (move stop to cost)")
    nums.append(f"🎯 Target  <b>{_e(_rupee(a.get('target')))}</b>")
    parts = [title] + banner + [kind, RULE] + nums + [RULE]
    parts += _event_lines(a)
    parts += ctx
    if swing:
        hold = int(a.get("hold_days") or 15)
        parts.append(f"📅 Hold 5–{hold} days · exit on daily close {'below' if up else 'above'} stop")
    else:
        parts.append("⏰ Exit by 3:15 pm")
    f = a.get("filing")
    if f:
        prefix = "⚠️ Caution: " if f.get("caution") else "📎 "
        parts.append(prefix + _e(f"{f.get('line', '')}"))
    tag = _hashtag(a["symbol"])
    if tag:
        parts += ["", _e(tag)]
    return "\n".join(parts)


def format_confirm(a):
    """
    The short private line sent when ★ Select confirms a break the Classic
    lane already called. The owner holds that card already; a second full
    card for the same break would read as a second trade. So: a nod, and
    Select's own numbers on one line, for whoever wants its tighter plan.
    """
    up = a.get("direction", "UP") == "UP"
    when = _clock(a.get("pair_time"))
    head = (f"★ <b>{_e(a['symbol'])}</b> · Select confirms the "
            + (f"{_e(when)} call" if when else "earlier call"))
    nums = (f"{'💰 Buy at' if up else '💰 Sell at'} <b>{_e(_rupee(a.get('entry')))}</b>"
            f" · 🛑 Stop loss <b>{_e(_rupee(a.get('stop')))}</b>"
            f" · 🎯 Target <b>{_e(_rupee(a.get('target')))}</b>")
    return head + "\n" + nums


def _move(a, price):
    """'+1.0%' / '−0.7%': the trade's profit or loss at `price`, signed by
    its direction, with a real minus sign so it reads at a glance."""
    try:
        entry = float(a["entry"])
        sign = 1 if a.get("direction", "UP") == "UP" else -1
        p = sign * (float(price) - entry) / entry * 100
    except (TypeError, ValueError, KeyError, ZeroDivisionError):
        return ""
    return f"{'+' if p >= 0 else '−'}{abs(p):.1f}%"


def format_update(a, event):
    """
    A one-line follow-up on a call already sent, for the private chat only:
    event is 't1' (half the position can be booked and the stop moved to
    cost), 'target', 'stop' or 'close' (still open at the 3:15 pm exit).
    Returns '' when the call lacks the number the line needs, so a caller
    never sends a message with a hole in it.
    """
    up = a.get("direction", "UP") == "UP"
    side = "BUY" if up else "SELL"
    badge = "📈 " if _is_swing(a) else ("★ " if _is_select(a) else "")
    who = badge + f"<b>{_e(a.get('symbol', ''))}</b> {side}"
    if event == "t1":
        x = a.get("t1")
        if x is None or a.get("entry") is None:
            return ""
        return (f"✅ {who} reached half-book {_e(_rupee(x))} ({_move(a, x)})"
                f" · move the stop loss to cost {_e(_rupee(a.get('entry')))}")
    if event == "target":
        x = a.get("target")
        if x is None:
            return ""
        at = _clock(a.get("live_time"))
        return (f"🎯 {who} hit the target {_e(_rupee(x))} ({_move(a, x)})"
                + (f" at {_e(at)}" if at else ""))
    if event == "stop":
        x = a.get("stop")
        if x is None:
            return ""
        return f"🛑 {who} hit the stop loss {_e(_rupee(x))} ({_move(a, x)})"
    if event == "close":
        x = a.get("live_exit") if a.get("live_exit") is not None else a.get("live_price")
        if x is None:
            return ""
        return f"⏰ {who} closed at 3:15 pm · {_e(_rupee(x))} ({_move(a, x)})"
    return ""


def format_digest(rows, index_pct=None, total_today=None, clock=None):
    """
    One message per pass. Breakout calls (anything carrying a `level`) go
    out as plain call cards; the older volume alerts keep their own card.
    """
    if not rows:
        return ""
    if all(a.get("level") is not None for a in rows):
        block = [format_call(a) for a in rows]
        return "\n\n".join(block) + "\n\n<i>Not investment advice.</i>"
    n = len(rows)
    header = f"<b>ALTAHA</b> · {n} setup" + ("s" if n != 1 else "")
    if clock:
        header += f" · {_e(clock)}"
    sub = []
    if index_pct is not None:
        sub.append(f"index {index_pct:+.2f}%")
    if total_today is not None:
        sub.append(f"{total_today} today")
    block = [header]
    if sub:
        block.append("<i>" + _e(" · ".join(sub)) + "</i>")

    seen = set()
    for i, a in enumerate(rows, 1):
        repeat = a["symbol"] in seen
        seen.add(a["symbol"])
        block.append("")
        block.append(format_call(a) if a.get("level") is not None
                     else format_alert(a, seq=i if n > 1 else None, repeat=repeat))

    block += ["", "<i>Observation, not advice. Size the position before you act.</i>"]
    return "\n".join(block)


def format_public(a):
    """Facts-only version — no entry, stop or target. Publishing specific
    levels to the public is a materially different activity from publishing
    observations, and the SEBI RA regulations care about the difference."""
    arrow = "▲" if a.get("direction", "UP") == "UP" else "▼"
    if a.get("level") is not None:
        # A breakout call: what crossed what, on what volume, and the price.
        # No buy or sell, no levels to trade, no exit time.
        swing = _is_swing(a)
        title, kind = _head(a, label_side=False)
        banner = [SWING_PUBLIC_LINE] if swing else ([SELECT_LINE] if _is_select(a) else [])
        lines = [title] + banner + [kind, RULE] + _event_lines(a) + _brief_context_lines(a)
        lines.append(f"💹 Now <b>{_e(_rupee(a.get('price')))}</b>")
        f = a.get("filing")
        if f:
            lines.append("📎 " + _e(f.get("line", "")))
        lines.append(RULE)
        lane_tag = "#Swing" if swing else ("#Breakout" if a.get("call") == "CONSOLIDATION" else "#Intraday")
        tags = " ".join(t for t in (_hashtag(a["symbol"]), lane_tag, "#NSE") if t)
        lines += [_e(tags), "<i>Altaha Screener · a market observation, not a recommendation.</i>"]
        return "\n".join(lines)
    else:
        lines = [f"{arrow} <b>{_e(a['symbol'])}</b>", _e(_headline_line(a))]
    lines.append(f"<code>{_e('Now    ' + _money(a.get('price')))}</code>")
    f = a.get("filing")
    if f:
        lines.append("\U0001F4CE " + _e(f.get("line", "")))
    lines += ["", "<i>Altaha Screener · observation of unusual market activity. "
                  "Not a recommendation.</i>"]
    return "\n".join(lines)


def _clock_or(v, default):
    """A time for a sentence: '09:25' becomes '9:25 am'; words already
    written that way are kept; nothing gives the default."""
    v = str(v or "").strip()
    if not v:
        return default
    if len(v) <= 5 and ":" in v and v.replace(":", "").isdigit():
        return _clock(v) or default
    return v


def format_day_open(stocks, levels_asof, index_pct, poll_seconds=20, select=None,
                    window=None, swing=None):
    """Sent once, just after the open. Its only job is to make a dead scanner
    distinguishable from a quiet market. With the ★ Select or 📈 Swing lane on,
    extra lines say how many calls the day can bring, and when.
    `select` may be a dict {"cap_day", "from", "to"}; any truthy value uses
    the defaults. `window` is when the Classic calls come, "09:30–15:00";
    without one the sentence is what it always was."""
    frm, _sep, to = str(window or "").replace("-", "–").partition("–")
    if stocks:
        text = ("<b>ALTAHA · live</b>\n" +
                _e(f"Watching {stocks} stocks, checked every {poll_seconds} seconds. "
                   f"Calls come from {_clock_or(frm, '9:20 am')} to {_clock_or(to, '3:00 pm')}."))
    else:
        text = ("<b>ALTAHA · live</b>\n" +
                _e("Getting the watch list ready. Calls start in a few minutes."))
    if select:
        s = select if isinstance(select, dict) else {}
        cap = s.get("cap_day") or 8
        text += "\n" + _e(f"★ Select: up to {cap} high-conviction calls, "
                          f"{_clock_or(s.get('from'), '9:25 am')} to "
                          f"{_clock_or(s.get('to'), '2:45 pm')}.")
    if swing:
        sw = swing if isinstance(swing, dict) else {}
        cap = sw.get("cap_day") or 3
        hold = sw.get("hold_days") or 15
        text += "\n" + _e(f"📈 Swing: up to {cap} positional breakouts (hold 5–{hold} days), "
                          f"{_clock_or(sw.get('from'), '9:45 am')} to "
                          f"{_clock_or(sw.get('to'), '3:10 pm')}.")
    return text


def format_day_close(alerts, near):
    """Sent every trading day whether or not anything fired. Silence that is
    confirmed is information; silence that is ambiguous is a bug report."""
    n = len(alerts)
    lines = ["<b>ALTAHA · close</b>",
             f"{n} alert" + ("s" if n != 1 else "") + " today"]
    if alerts:
        best = max(alerts, key=lambda x: x.get("score") or 0)
        lines.append(f"Best: <b>{_e(best['symbol'])}</b> · score {best.get('score', '-')}")
        lines.append("")
        lines.append("<code>" + _e("\n".join(
            f"{a.get('time', '--:--'):<6}{a['symbol']:<12}{a.get('score', '-')}"
            for a in alerts[:12])) + "</code>")
    if near:
        lines += ["", "<i>" + _e("Closest non-firing: " + ", ".join(
            f"{r['symbol']} {r['rvol']}×" for r in near[:3])) + "</i>"]
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Breakout alerts (breakouts.py): the two messages around the live cards
# ---------------------------------------------------------------------------

def format_levels_ready(asof, stocks, near):
    """Sent once after the close, when tomorrow's watch list is built."""
    lines = [f"<b>ALTAHA · ready for tomorrow</b>",
             _e(f"{stocks} stocks will be watched live.")]
    bases = [w for w in (near or []) if w.get("kind") in ("BASE", "BASE_DN")][:8]
    if bases:
        lines += ["", "Closest to a consolidation breakout:"]
        rows = []
        for w in bases:
            arrow = "▲" if w.get("dir") == "UP" else "▼"
            rows.append(f"{arrow} {w['symbol'][:11]:<11} {_money(w['level']):>10}  {w['away_pct']:.1f}% away")
        lines.append("<code>" + _e("\n".join(rows)) + "</code>")
    return "\n".join(lines)


def _result_lines(alerts, label=""):
    """One lane's tally and its calls, profit or loss each."""
    n = len(alerts)
    tg = sum(1 for a in alerts if a.get("outcome") == "TARGET")
    st = sum(1 for a in alerts if a.get("outcome") == "STOP")
    flat = sum(1 for a in alerts if a.get("outcome") == "OPEN_AT_CLOSE")
    lines = [_e(label + f"{n} call" + ("s" if n != 1 else "") + f": {tg} hit target, "
                f"{st} hit stop loss, {flat} closed at 3:15 pm")]
    rows = []
    for a in alerts[:15]:
        side = "BUY " if a.get("direction", "UP") == "UP" else "SELL"
        pct = f"{a['pnl_pct']:+.1f}%" if a.get("pnl_pct") is not None else "  n/a"
        rows.append(f"{side} {a['symbol'][:11]:<11} {pct:>6}")
    lines.append("<code>" + _e("\n".join(rows)) + "</code>")
    return lines


def _swing_result_lines(alerts):
    """Positional Swing calls started today: most stay open across days."""
    n = len(alerts)
    lines = [_e(f"📈 Swing: {n} positional call" + ("s" if n != 1 else "") + " started today")]
    rows = []
    for a in alerts[:10]:
        side = "BUY " if a.get("direction", "UP") == "UP" else "SELL"
        val = a.get("pnl_pct") if a.get("pnl_pct") is not None else a.get("unrealized_pct")
        if val is None:
            val = a.get("live_pnl_pct")
        pct = f"{val:+.1f}%" if val is not None else "  open"
        tag = (" ✓" if a.get("outcome") == "TARGET"
               else " ✕" if a.get("outcome") == "STOP" else " (open)")
        rows.append(f"{side} {a['symbol'][:11]:<11} {pct:>6}{tag}")
    lines.append("<code>" + _e("\n".join(rows)) + "</code>")
    return lines


def format_day_result(day, alerts):
    """
    Sent once after the close, when every call has been checked against what
    the price did next. In plain terms: how many hit the target, how many hit
    the stop loss, and each call's profit or loss in percent.

    Classic calls (and old rows, which carry no lane) come first, worded
    exactly as before; ★ Select and 📈 Swing calls follow on their own lines,
    so the records are never added together.
    """
    classic = [a for a in alerts if not _is_select(a) and not _is_swing(a)]
    select = [a for a in alerts if _is_select(a)]
    swing = [a for a in alerts if _is_swing(a)]
    lines = [f"<b>ALTAHA · today's calls</b> · {_e(day)}"]
    if not classic and not select and not swing:
        lines.append("No call today. No stock broke out strongly enough.")
        return "\n".join(lines)
    if classic:
        lines += _result_lines(classic)
    if select:
        lines += _result_lines(select, label="★ Select: ")
    if swing:
        lines += _swing_result_lines(swing)
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# WOW order wins (wow_orders.py): an order big against the company that won it
# ---------------------------------------------------------------------------

def _crore(v):
    """450 -> '₹450 cr', 3712.4 -> '₹3,712 cr', 12.35 -> '₹12.35 cr'."""
    try:
        v = float(v)
    except (TypeError, ValueError):
        return ""
    return "₹" + (f"{v:,.0f}" if v >= 100 else f"{v:,.2f}".rstrip("0").rstrip(".")) + " cr"


def format_wow(r):
    """
    One WOW order for Telegram: who won it, how big it is, and how big that
    is against the company. Every figure is from the company's own filing or
    the screener's tables, as on the WOW orders page. Returns '' for a row
    missing the numbers the message is about.
    """
    sym = r.get("symbol")
    if not sym or not r.get("value_cr") or r.get("pct_of_market_cap") is None:
        return ""
    lines = [f"🏆 <b>{_e(sym)}</b> · WOW order win"]
    if r.get("company"):
        lines.append(_e(r["company"]))
    lines.append(RULE)
    val = _crore(r["value_cr"])
    if r.get("currency_converted"):
        val += " (converted from dollars)"
    lines.append(f"💼 Order  <b>{_e(val)}</b>")
    if r.get("market_cap_cr"):
        lines.append(f"🏢 Company's market value  {_e(_crore(r['market_cap_cr']))}")
    lines.append(f"📊 Order = <b>{float(r['pct_of_market_cap']):.1f}%</b> of market value")
    if r.get("months_of_sales"):
        yr = f" ({r['sales_year']})" if r.get("sales_year") else ""
        lines.append(_e(f"📅 About {r['months_of_sales']:g} months of sales{yr}"))
    lines.append(RULE)
    for icon, key, label in (("👤", "customer", "From"), ("🛠", "nature", "For"),
                             ("⏳", "period", "By")):
        if r.get(key):
            lines.append(f"{icon} {label}: " + _e(str(r[key])[:160]))
    if r.get("outsized"):
        lines.append("⚠️ " + _e("Larger than the whole company: check the filing."))
    pdf = str(r.get("pdf") or "")
    if pdf.startswith("https://"):
        lines.append(f'📄 <a href="{html.escape(pdf, quote=True)}">The filing</a>')
    tags = " ".join(t for t in (_hashtag(sym), "#OrderWin", "#WOW") if t)
    lines += ["", _e(tags),
              "<i>Altaha Screener · from the company's filing, not a recommendation.</i>"]
    return "\n".join(lines)


def send_wow(r) -> bool:
    """Post one WOW order to the group, and to the owner's chat. True when
    at least one of them received it."""
    text = format_wow(r)
    if not text:
        return False
    ok = False
    if TG_PUBLIC:
        ok = _post(TG_PUBLIC, text)[0] or ok
    if TG_CHAT:
        sent, detail = _post(TG_CHAT, text)
        _mark(sent, detail)
        ok = sent or ok
    return ok


# ---------------------------------------------------------------------------
# Transport
# ---------------------------------------------------------------------------

_mark_lock = threading.Lock()
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


def _ist_now():
    return dt.datetime.now(IST)


def _mark(ok, detail):
    # Under a lock: the sender thread and a caller's own thread both count.
    with _mark_lock:
        # "Today" is the Indian day. On the server's UTC date the counts
        # turned over at 05:30 IST, not at midnight.
        day = _ist_now().strftime("%Y-%m-%d")
        if _LAST["day"] != day:
            _LAST.update({"day": day, "sent_today": 0, "failed_today": 0})
        _LAST["ok"] = ok
        _LAST["at"] = time.strftime("%H:%M:%S")
        _LAST["detail"] = detail
        _LAST["sent_today" if ok else "failed_today"] += 1


TG_LIMIT = 4000
_TAG = re.compile(r"<(/?)([A-Za-z][A-Za-z0-9-]*)[^<>]*>")


def _clip(text, limit=None):
    """
    The message as Telegram will take it: whole when it fits, otherwise cut
    at a place that still parses.

    This used to be text[:4000], wherever that fell. A cut through the middle
    of "<b>" or "&amp;", or one that left a tag open, is refused by Telegram
    as malformed, and the retry then sent the card as raw markup. The cut now
    backs off to before a half tag or half entity and closes what is open.
    """
    limit = limit or TG_LIMIT
    if len(text) <= limit:
        return text
    room, cut, tail = limit, "", ""
    for _ in range(4):
        cut = text[:room]
        lt = cut.rfind("<")
        if lt > cut.rfind(">") and len(cut) - lt < 512:         # half a tag
            cut = cut[:lt]
        amp = cut.rfind("&")
        if amp != -1 and len(cut) - amp <= 10 and ";" not in cut[amp:]:
            cut = cut[:amp]                                     # half an entity
        opened = []
        for m in _TAG.finditer(cut):
            name = m.group(2).lower()
            if not m.group(1):
                opened.append(name)
            elif name in opened:
                while opened.pop() != name:
                    pass
        tail = "".join(f"</{t}>" for t in reversed(opened))
        if len(cut) + len(tail) <= limit:
            break
        room = limit - len(tail)                                # room for the closing tags
    return cut + tail


def _post(chat_id: str, text: str, html_mode: bool = True):
    """
    Up to three attempts. 429 is honoured rather than retried blindly —
    Telegram tells you how long to wait and ignoring it extends the ban.
    Returns (ok, detail).
    """
    if not TG_TOKEN:
        return False, "TELEGRAM_BOT_TOKEN not set on the server"
    if not chat_id:
        return False, "chat id not set on the server"

    url = f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage"
    base = {"chat_id": chat_id, "text": _clip(text), "disable_web_page_preview": True}

    for attempt in range(1, MAX_ATTEMPTS + 1):
        payload = dict(base, parse_mode="HTML") if html_mode else base
        try:
            r = requests.post(url, json=payload, timeout=TIMEOUT)
        except Exception as e:
            if attempt == MAX_ATTEMPTS:
                return False, f"network error after {attempt} attempts: {str(e)[:120]}"
            time.sleep(2 ** attempt)
            continue

        if r.status_code == 200:
            return True, "sent" if html_mode else "sent (plain text)"

        if r.status_code == 429:
            wait = 3
            try:
                wait = int(r.json().get("parameters", {}).get("retry_after", 3))
            except Exception:
                pass
            if attempt == MAX_ATTEMPTS:
                return False, f"rate limited, gave up after {attempt} attempts"
            time.sleep(min(wait + 1, 30))
            continue

        if 500 <= r.status_code < 600:
            if attempt == MAX_ATTEMPTS:
                return False, f"HTTP {r.status_code} after {attempt} attempts"
            time.sleep(2 ** attempt)
            continue

        # 4xx that is not 429 — almost always malformed HTML or a bad chat id.
        # Retrying the same body will not help; drop the formatting once.
        if html_mode:
            return _post(chat_id, text, html_mode=False)
        try:
            d = r.json()
            return False, f"HTTP {r.status_code}: {d.get('description') or r.text[:140]}"
        except Exception:
            return False, f"HTTP {r.status_code}: {r.text[:140]}"

    return False, "exhausted attempts"


# ---------------------------------------------------------------------------
# Sending off the caller's thread
#
# One send can wait on Telegram for up to half a minute a try, three tries.
# The intraday scanner used to make that wait inside its pass, so one slow
# message held up the 20-second quote loop and every call behind it. A caller
# that passes background=True hands the message to ONE sender thread instead
# and gets its own thread back at once. One thread and one queue, so messages
# still reach Telegram in the order they were handed over. Without the flag
# a send is made before the call returns, as it always was.
# ---------------------------------------------------------------------------

OUTBOX_MAX = 200                    # waiting messages; beyond it the oldest goes
_outbox = collections.deque()
_outbox_cv = threading.Condition()
_sender = {"thread": None, "busy": False}


def _send_loop():
    while True:
        with _outbox_cv:
            while not _outbox:
                _sender["busy"] = False
                _outbox_cv.notify_all()             # whoever is waiting in flush()
                _outbox_cv.wait()
            fn, args = _outbox.popleft()
            _sender["busy"] = True
        try:
            fn(*args)
        except Exception as e:                      # one bad message must not end the thread
            print(f"[alerts] background send failed: {type(e).__name__}: {str(e)[:160]}",
                  flush=True)


def _queue(fn, *args) -> bool:
    """Hand one send to the sender thread. False when it could not be (no
    thread to be had): the caller then sends it itself."""
    dropped = []
    with _outbox_cv:
        while len(_outbox) >= max(1, OUTBOX_MAX):
            dropped.append(_outbox.popleft())
            print("[alerts] send queue full: the oldest waiting message was dropped",
                  flush=True)
        _outbox.append((fn, args))
        t = _sender["thread"]
        if t is None or not t.is_alive():
            try:
                t = threading.Thread(target=_send_loop, daemon=True, name="altaha-telegram")
                t.start()
                _sender["thread"] = t
            except Exception:
                _outbox.pop()
                return False
        _outbox_cv.notify_all()
    for old_fn, old_args in dropped:
        if old_fn is _send and old_args[2]:         # a counted message: it did not arrive
            _mark(False, "dropped: the send queue was full")
    return True


def flush(timeout: float = 10.0) -> bool:
    """Wait until the sender thread has nothing left to send. True when it
    has emptied the queue, False when `timeout` seconds were not enough."""
    end = time.monotonic() + timeout
    with _outbox_cv:
        while _outbox or _sender["busy"]:
            left = end - time.monotonic()
            if left <= 0:
                return False
            _outbox_cv.wait(left)
    return True


def _send(chat_id, text, mark=False, background=False):
    """
    One Telegram message, now or through the sender thread. `mark` records
    the outcome in the delivery counts. Returns (ok, detail); a queued
    message answers (True, "queued") and its real outcome is recorded when
    the sender thread has it. With no token or chat there is nothing to wait
    for, so the refusal is returned at once either way.
    """
    if background and TG_TOKEN and chat_id and _queue(_send, chat_id, text, mark):
        return True, "queued"
    ok, detail = _post(chat_id, text)
    if mark:
        _mark(ok, detail)
    return ok, detail


def send_telegram(text: str):
    ok, detail = _post(TG_CHAT, text)
    _mark(ok, detail)
    return ok, detail


def send_plain(text: str, background: bool = False) -> bool:
    """Heartbeats and summaries. Accepts pre-formatted HTML from the
    format_day_* helpers, or bare text, which is escaped. background=True
    hands it to the sender thread (see _send) and returns True for queued."""
    body = text if "<" in text and ">" in text else _e(text)
    ok, _detail = _send(TG_CHAT, body, mark=True, background=background)
    return ok


def send_batch(rows: list, index_pct=None, total_today=None, clock=None,
               public_rows=None, background: bool = False) -> bool:
    """
    One digest to the private feed; facts-only lines to the public channel.

    `public_rows`, when given, is what the public channel gets instead of
    `rows`: the caller routes by lane, so one break is posted once even
    when both lanes called it, or when the private chat got only a short
    "Select confirms" line. It may hold rows the digest does not. Returns
    whether a private digest went out.

    background=True words every message here and now, then hands them to
    the sender thread in this same order (see _send); it then returns
    whether a private digest was queued.
    """
    rows = list(rows or [])
    public = rows if public_rows is None else list(public_rows)
    if not rows and not public:
        return False

    ok = False
    if rows:
        text = format_digest(rows, index_pct=index_pct,
                             total_today=total_today, clock=clock)

        # A restart that re-detects the same setups must not buzz twice.
        h = hashlib.sha1(text.encode("utf-8")).hexdigest()
        if h == _LAST.get("last_hash"):
            _mark(True, "suppressed: identical to the previous digest")
            return True
        _LAST["last_hash"] = h

        ok, _detail = _send(TG_CHAT, text, mark=True, background=background)

    if TG_PUBLIC and public:
        if public_full():
            # The group reads exactly what the owner's chat reads: the same
            # digest, built by the same function, one message per pass.
            _send(TG_PUBLIC, format_digest(public, index_pct=index_pct,
                                           total_today=total_today, clock=clock),
                  background=background)
        else:
            for a in public[:5]:
                _send(TG_PUBLIC, format_public(a), background=background)
    if whatsapp_configured():
        for a in rows[:3]:
            if not (background and _queue(send_whatsapp, a)):
                send_whatsapp(a)
    return ok


def send_alert(a: dict) -> bool:
    """Kept for compatibility with anything still calling the single-alert path."""
    return send_batch([a])


def health() -> dict:
    """What the Live view's delivery tile reads. No test message sent."""
    wa_prov = whatsapp_provider()
    return {
        "configured": configured(),
        "channel": "telegram" if (TG_TOKEN and TG_CHAT) else
                   ("whatsapp" if wa_prov != "none" else "none"),
        "whatsapp_configured": wa_prov != "none",
        "whatsapp_provider": wa_prov,
        "whatsapp_last_ok": _WA_LAST["ok"],
        "whatsapp_last_at": _WA_LAST["at"],
        "whatsapp_last_detail": _WA_LAST["detail"],
        "public_channel": bool(TG_PUBLIC),
        "public_style": "full" if public_full() else "facts",
        "join_url": join_url(),
        "last_ok": _LAST["ok"],
        "last_at": _LAST["at"],
        "last_detail": _LAST["detail"],
        "sent_today": _LAST["sent_today"],
        "failed_today": _LAST["failed_today"],
        "queued": len(_outbox),         # handed over, not yet with Telegram
    }


def _mark_wa(ok: bool, detail: str):
    with _mark_lock:
        day = _ist_now().strftime("%Y-%m-%d")
        if _WA_LAST["day"] != day:
            _WA_LAST.update({"day": day, "sent_today": 0})
        _WA_LAST["ok"] = ok
        _WA_LAST["at"] = _ist_now().strftime("%H:%M:%S")
        _WA_LAST["detail"] = detail
        if ok:
            _WA_LAST["sent_today"] += 1


def format_whatsapp_alert(a: dict) -> str:
    """Mobile-friendly plain WhatsApp card for one live breakout / swing trigger."""
    sym = str(a.get("symbol") or "").strip().upper()
    lane = str(a.get("engine") or a.get("lane") or "").lower()
    tag = "📈 SWING" if (lane == "swing" or a.get("hold_days")) else (
          "★ SELECT" if (lane == "select" or a.get("select")) else "⚡ BREAKOUT")
    side = "DOWN" if str(a.get("direction") or "UP").upper() == "DOWN" else "UP"
    setup = a.get("setup") or a.get("headline") or KIND_LABEL.get(a.get("kind"), "Breakout")
    entry = _money(a.get("entry") or a.get("price"))
    stop = _money(a.get("stop"))
    target = _money(a.get("target"))
    rvol = a.get("rvol") or a.get("day_rvol")
    risk = a.get("risk_pct")
    lines = [
        f"*{tag} · {sym}* ({side})",
        f"{setup}" + (f" · {float(rvol):.1f}× vol" if rvol else ""),
        f"Trigger: ₹{entry} | Exit: ₹{stop}" + (f" (−{float(risk):.1f}%)" if risk else ""),
        f"Target: ₹{target}" + (f" · {a.get('time')}" if a.get("time") else ""),
        "Altaha Screener · https://altahascreener.in/#ideas/technicals",
    ]
    return "\n".join(lines)


def format_ideas_whatsapp(lists_map: dict, scanned_at: str = "") -> str:
    """
    Concise daily WhatsApp alert of top pure-tape 5–12% swing setups across
    Breakouts, Trend Pullbacks (High-Tight Flags), Money Flow, Swing Dips & Emerging.
    """
    order = (
        ("breakout", "🚀 Breakouts (Coil / Flag Launch)"),
        ("technical", "🏁 Trend Pullbacks (Dry-Up Flags)"),
        ("flow", "💸 Money Flow"),
        ("quick", "🔄 Swing Dips (Confirmed Bounce)"),
        ("emerging", "⚡ Emerging"),
    )
    sections = []
    total = 0
    for key, title in order:
        rows = (lists_map or {}).get(key) or []
        if not rows:
            continue
        block = [f"*{title}*"]
        for r in rows[:3]:
            sym = str(r.get("symbol") or "").upper()
            px = _money(r.get("price"))
            plan = r.get("plan") or {}
            stop = _money(plan.get("stop")) if plan.get("stop") else "—"
            aim = _money(plan.get("aim")) if plan.get("aim") else "—"
            rvol = r.get("rvol")
            pat = r.get("pattern") or r.get("setup") or ""
            qtag = " ⚠️PureMom" if (r.get("quality_tag") or {}).get("tone") == "warn" else ""
            vol_s = f" {float(rvol):.1f}×vol" if rvol else ""
            timing = r.get("timing") or {}
            status = timing.get("state", "confirmed")
            detail = (f"Exit ₹{stop} | Zone ₹{aim}" if status == "confirmed"
                      else f"{status.replace('_', ' ').title()} · Level ₹{_money(timing.get('trigger'))}")
            block.append(f"• *{sym}* ₹{px}{vol_s} ({pat}){qtag}\n  {detail}")
            total += 1
        sections.append("\n".join(block))
    if not sections:
        return ""
    head = "*ALTAHA · Chart Setups*"
    if scanned_at:
        head += f"\n_{scanned_at}_"
    foot = "\nOpen full cards: https://altahascreener.in/#ideas/technicals\n_Data-driven setups, not advice._"
    return head + "\n\n" + "\n\n".join(sections) + foot


def send_whatsapp_text(text: str):
    """
    Send one WhatsApp text message through whichever provider is configured:
      1. CallMeBot  (WHATSAPP_CALLMEBOT_PHONE + WHATSAPP_CALLMEBOT_KEY)
      2. Twilio     (TWILIO_ACCOUNT_SID + TWILIO_AUTH_TOKEN + WHATSAPP_TO)
      3. Meta Cloud (WHATSAPP_TOKEN + WHATSAPP_PHONE_ID + WHATSAPP_TO)
    Returns (ok, detail).
    """
    if not text:
        return False, "empty message"
    prov = whatsapp_provider()
    if prov == "none":
        return False, "WhatsApp not configured on server"
    body_txt = text[:1500]
    try:
        if prov == "callmebot":
            r = requests.get(
                "https://api.callmebot.com/whatsapp.php",
                params={"phone": WA_CALLMEBOT_PHONE, "text": body_txt, "apikey": WA_CALLMEBOT_KEY},
                timeout=TIMEOUT,
            )
            ok = r.status_code in (200, 201) and "error" not in (r.text or "").lower()
            detail = "sent via CallMeBot" if ok else f"CallMeBot HTTP {r.status_code}: {(r.text or '')[:120]}"
            _mark_wa(ok, detail)
            return ok, detail
        if prov == "twilio":
            to_num = WA_TO if WA_TO.startswith("whatsapp:") else f"whatsapp:{WA_TO}"
            frm = TWILIO_WA_FROM if TWILIO_WA_FROM.startswith("whatsapp:") else f"whatsapp:{TWILIO_WA_FROM}"
            r = requests.post(
                f"https://api.twilio.com/2010-04-01/Accounts/{TWILIO_SID}/Messages.json",
                auth=(TWILIO_SID, TWILIO_TOKEN),
                data={"From": frm, "To": to_num, "Body": body_txt},
                timeout=TIMEOUT,
            )
            ok = r.status_code in (200, 201)
            detail = "sent via Twilio" if ok else f"Twilio HTTP {r.status_code}: {(r.text or '')[:120]}"
            _mark_wa(ok, detail)
            return ok, detail
        # Meta WhatsApp Cloud API (free-form text inside 24h window)
        r = requests.post(
            f"https://graph.facebook.com/v20.0/{WA_PHONE_ID}/messages",
            json={"messaging_product": "whatsapp", "to": WA_TO, "type": "text", "text": {"body": body_txt}},
            headers={"Authorization": f"Bearer {WA_TOKEN}"},
            timeout=TIMEOUT,
        )
        ok = r.status_code in (200, 201)
        detail = "sent via Meta" if ok else f"Meta HTTP {r.status_code}: {(r.text or '')[:120]}"
        _mark_wa(ok, detail)
        return ok, detail
    except Exception as e:
        detail = f"{prov} error: {str(e)[:120]}"
        _mark_wa(False, detail)
        return False, detail


def send_whatsapp(a: dict) -> bool:
    """
    Deliver one live breakout/swing alert to WhatsApp. Uses Meta template when
    WHATSAPP_TEMPLATE is explicitly set on Meta Cloud; otherwise sends a clean
    formatted WhatsApp text message via CallMeBot, Twilio, or Meta Cloud.
    """
    prov = whatsapp_provider()
    if prov == "none":
        return False
    if prov == "meta" and WA_TEMPLATE:
        body = {
            "messaging_product": "whatsapp", "to": WA_TO, "type": "template",
            "template": {"name": WA_TEMPLATE, "language": {"code": "en"},
                         "components": [{"type": "body", "parameters": [
                             {"type": "text", "text": str(a.get("symbol") or "")},
                             {"type": "text", "text": str(a.get("headline") or a.get("setup") or "Breakout")},
                             {"type": "text", "text": str(a.get("entry") or a.get("price") or "")},
                             {"type": "text", "text": str(a.get("stop") or "")},
                             {"type": "text", "text": str(a.get("target") or "")}]}]},
        }
        try:
            r = requests.post(f"https://graph.facebook.com/v20.0/{WA_PHONE_ID}/messages",
                              json=body, headers={"Authorization": f"Bearer {WA_TOKEN}"},
                              timeout=TIMEOUT)
            ok = r.status_code in (200, 201)
            _mark_wa(ok, "sent via Meta template" if ok else f"Meta HTTP {r.status_code}")
            return ok
        except Exception as e:
            _mark_wa(False, f"Meta error: {str(e)[:120]}")
            return False
    ok, _detail = send_whatsapp_text(format_whatsapp_alert(a))
    return ok


def send_ideas_digest(lists_map: dict, scanned_at: str = "", force: bool = False) -> dict:
    """
    Deliver the daily Chart Setups alert to WhatsApp (and
    owner Telegram when configured). Deduplicates identical payloads unless force=True.
    """
    text = format_ideas_whatsapp(lists_map, scanned_at=scanned_at)
    if not text:
        return {"sent": False, "reason": "no_setups", "whatsapp_provider": whatsapp_provider()}
    h = hashlib.sha1(text.encode("utf-8")).hexdigest()
    if not force and h == _WA_LAST.get("ideas_hash"):
        return {"sent": False, "reason": "duplicate", "whatsapp_provider": whatsapp_provider()}
    wa_ok, wa_detail = (False, "not configured")
    if whatsapp_configured():
        wa_ok, wa_detail = send_whatsapp_text(text)
    tg_ok, tg_detail = (False, "not configured")
    if TG_TOKEN and TG_CHAT:
        tg_body = _e(text)
        tg_ok, tg_detail = _send(TG_CHAT, tg_body, mark=True)
    if wa_ok or tg_ok:
        _WA_LAST["ideas_hash"] = h
    return {
        "sent": bool(wa_ok or tg_ok),
        "whatsapp_provider": whatsapp_provider(),
        "whatsapp_sent": wa_ok,
        "whatsapp_detail": wa_detail,
        "telegram_sent": tg_ok,
        "telegram_detail": tg_detail,
        "preview": text,
    }


def test(sample: dict = None) -> dict:
    """Fire a test so setup can be verified without waiting for a signal.
    Pass a sample alert to send that; without one the old volume card goes."""
    if sample is None:
        sample = {"symbol": "TESTMSG", "kind": "RVOL", "direction": "UP",
                  "headline": "alert delivery test",
                  "why": "This is a test alert from Altaha Screener.",
                  "price": 1042.30, "entry": 1044.0, "stop": 1028.0, "target": 1076.0,
                  "rr": 2.0, "risk_pct": 1.5, "rvol": 3.2, "day_rvol": 1.8,
                  "range_pos": 0.88, "vwap": 1036.4, "regime": 0.42, "score": 74}
    ok, detail = send_telegram("<i>Test message, not a real alert.</i>\n\n" +
                               format_digest([sample], index_pct=0.42,
                                             total_today=1, clock="09:28"))
    public = ("<i>Test message, not a real alert.</i>\n\n" +
              format_digest([sample], index_pct=0.42, total_today=1, clock="09:28")
              if public_full() else format_public(sample))
    pub_ok, pub_detail = (None, "not configured")
    if TG_PUBLIC:
        pub_ok, pub_detail = _post(TG_PUBLIC, public)
    wa_ok, wa_detail = (None, "not configured")
    if whatsapp_configured():
        wa_ok, wa_detail = send_whatsapp_text("Test alert from Altaha Screener\n\n" + format_whatsapp_alert(sample))
    return {"telegram_configured": bool(TG_TOKEN and TG_CHAT),
            "public_channel_configured": bool(TG_PUBLIC),
            "public_style": "full" if public_full() else "facts",
            "whatsapp_configured": whatsapp_configured(),
            "whatsapp_provider": whatsapp_provider(),
            "whatsapp_sent": wa_ok,
            "whatsapp_detail": wa_detail,
            "token_shape": (f"{TG_TOKEN.split(':')[0]}:***" if ":" in TG_TOKEN
                            else ("MALFORMED: no colon in token" if TG_TOKEN else "missing")),
            "chat_id": TG_CHAT or "missing",
            "sent": ok, "detail": detail,
            "public_sent": pub_ok, "public_detail": pub_detail}
