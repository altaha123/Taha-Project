"""Early Opportunities. Keep formation, observation and confirmation clocks separate."""
import datetime as dt
import json
import logging
import os
from collections import Counter
from pathlib import Path
import statistics
import threading
import time

import early_sources
import market_calendar as market
from setup_signals import number

log = logging.getLogger(__name__)
ROOT = Path(os.environ.get("DATA_DIR", "").strip() or Path(__file__).parent) / "early"
GROUPS = {"quiet": "Silent Accumulation", "flag": "Impulse & Consolidation",
          "catalyst": "Business Catalysts", "volume": "First Volume Breakout",
          "reversal": "Emerging Reversals"}


def stamp(now):
    return now.isoformat(timespec="seconds")


def previous(day, n=1):
    dates = []
    while len(dates) < n:
        day -= dt.timedelta(days=1)
        if market.trading_day(day):
            dates.append(day)
    return dates


def morning_ranks(feed, levels, now, asof):
    if (feed.get("status") != "ready" or feed.get("session") != str(now.date())
            or feed.get("asof") != asof):
        return {}
    extra = {}
    for rank, r in enumerate(feed.get("rows", []), 1):
        s = r["symbol"]
        if s not in levels or rank <= 5:
            continue
        delivery = levels[s].get("delivery") or {}
        dx = delivery.get("value_x") if delivery.get("asof") == asof else None
        extra[s] = dict(rank=rank, volume=r.get("volume_x"), delivery=dx)
    result = {}
    for key in ("volume", "delivery"):
        eligible = [s for s in extra if (extra[s][key] or 0) >= 2]
        for i, s in enumerate(sorted(eligible, key=lambda s: -extra[s][key])[:5], 1):
            result.setdefault(s, {"original": extra[s]["rank"]})[key] = i
    return result


def build(payload, data, now, morning=None):
    """Only read the most common completed scan date. Never join across daily snapshots."""
    tape = payload.get("tape_ideas") or {}
    levels = payload.get("early_levels") or tape
    today = str(now.date())
    dates = Counter(x.get("asof") for x in levels.values() if x.get("asof")
                    and (x["asof"] < today or (x["asof"] == today and now.time() >= dt.time(15, 30))))
    if not dates:
        return None, {}
    day = dates.most_common(1)[0][0]
    levels = {s: l for s, l in levels.items() if l.get("asof") == day}
    delivery = data.get("delivery") or {}
    if delivery.get("as_of") == day:
        for sym, values in (delivery.get("values") or {}).items():
            if sym in levels and values.get("asof") == day:
                levels[sym] = dict(levels[sym], delivery=values)
    ranks = morning_ranks(morning or {}, levels, now, day)
    evidence = early_sources.events(data, now)
    bases = {x["symbol"]: x for x in payload.get("breakout_watch", []) if x.get("symbol")}
    special = early_sources.delivery_map(delivery) if delivery.get("as_of") == day else {}
    flow = data.get("sectors") or {}
    insights = flow.get("insights") or {} if flow.get("as_of") == day else {}
    leaders = {x["symbol"]: x for x in insights.get("leaders", []) if x.get("symbol")}
    sectors = {str(x.get(k)).lower(): x for x in insights.get("daily_sectors", [])
               for k in ("slug", "sector", "short") if x.get(k)}
    rows = {}
    for sym, l in levels.items():
        px = number(l.get("price"))
        if not px or px < 20:
            continue
        snap = tape.get(sym) or {}
        pre = l.get("pre_breakout") or (snap.get("pre_breakout") if snap.get("asof") == day else None)
        base = bases.get(sym, {})
        if not pre and base.get("top"):
            pre = dict(trigger=base["top"], stop=base.get("low"), detail=base.get("pattern"))
        d = l.get("delivery") or {}
        if d.get("asof") != day:
            d = {}
        sp = special.get(sym, {})
        dx = number(d.get("value_x"))
        vol = number(l.get("rvol"))
        chg = number(l.get("chg1d_pct"))
        money = number(l.get("turnover_20d_cr")) or 0
        ev = evidence.get(sym, [])
        calendar = (data.get("calendar") or {}).get(sym, {})
        due = calendar.get("date") or ""
        if not today <= due <= str(now.date()+dt.timedelta(days=3)):
            due = ""
        lead = leaders.get(sym) or {}
        sf = sectors.get(str(lead.get("slug") or l.get("sector") or "").lower(), {})
        streak = int(number(lead.get("deliv_streak")) or 0)
        groups, reasons = [], []
        strong = bool((d.get("prior_impulse") or l.get("impulse")) and vol and vol <= 1 and pre)
        if pre:
            flag = pre.get("bucket") in ("impulse_flag", "ema_pullback") or strong
            groups.append("flag" if flag else "quiet")
            reasons.append(pre.get("detail") or pre.get("label") or "Tight range")
        if strong:
            reasons.append("Earlier ≥4% rise on ≥2× volume or delivered value, now quiet")
        if (chg is not None and abs(chg) <= 2.5 and
                ((dx or 0) >= 1.6 or sp.get("view") == "quiet" or streak >= 3)):
            if "quiet" not in groups:
                groups.append("quiet")
            reasons.append("Delivery building while price holds its range")
        if any(e["score"] >= 6 for e in ev) or due:
            groups.append("catalyst")
            if due:
                reasons.append(f"Results scheduled {due} · event risk")
        if l.get("first") or sym in ranks:
            groups.append("volume")
            reasons.append("Strong close on the first volume surge" if l.get("first")
                           else "Morning activity outside the top five")
        if l.get("reversal") or "turnaround" in str(base.get("pattern")).lower():
            groups.append("reversal")
            reasons.append("Near a 60-session high after a 20–35% range and a tighter finish")
        # Quiet stocks just beneath resistance also enter the live volume check.
        # Keep these off the public list until a five-minute breakout confirms.
        high = number(l.get("high20"))
        hidden = not groups
        if hidden:
            if not (high and high*.97 <= px <= high and money >= 2 and vol and vol < 1.5):
                continue
            groups.append("volume")
            reasons.append("First intraday volume breakout above the 20-session high")
        level = number((pre or {}).get("trigger")) or (l.get("high60") if l.get("reversal") else None)
        level = level or (high if hidden else l.get("high"))
        if not level or level < px or level > px*1.15:
            continue
        stop = number((pre or {}).get("stop")) or number(l.get("low5"))
        caution = any(e["kind"] == "caution" for e in ev)
        score = (20 if pre else 0) + (14 if strong else 0) + 6*len(groups)
        score += min(12, 3*(dx or 0)) + min(9, 3*streak) + min(15, sum(e["score"] for e in ev))
        score += min(10, (number(sf.get("daily_score")) or 0)/10) + (7 if sym in ranks else 0)
        score -= 100*(level/px-1) + (8 if money < 2 else 0)
        rows[sym] = dict(symbol=sym, isin=l.get("isin"), name=l.get("name") or sym, sector=l.get("sector"),
                         flow=sf.get("confluence"), groups=groups, reasons=reasons, evidence=ev,
                         score=round(score, 1), close=px, trigger=level, stop=stop if stop and stop < px else None,
                         turnover=money, volume_x=vol, day_pct=chg, delivery_x=dx, delivery_pct=d.get("pct"),
                         delivered_cr=d.get("value_cr"), delivery_streak=streak, morning=ranks.get(sym),
                         hidden=hidden, caution=caution, closes=l.get("closes_20", [])[-20:])
    return day, rows


def candle(frame, now, level, seen, days):
    """Dhan uses IST start times. A current or missing slot cannot replace a closed one."""
    if frame is None or frame.empty or not hasattr(frame.index, "tz"):
        return None
    end = now.replace(second=0, microsecond=0, minute=now.minute//5*5)
    if end.time() <= dt.time(9, 15) or end <= seen or end.time() > dt.time(15, 30):
        return None
    start = (end-dt.timedelta(minutes=5)).replace(tzinfo=None)
    idx = frame.index
    if idx.tz:
        idx = idx.tz_convert(market.IST).tz_localize(None)
    f = frame.copy(deep=False)
    f.index = idx
    if start not in idx or not idx.is_unique:
        return None
    close, volume = map(number, (f.at[start, "Close"], f.at[start, "Volume"]))
    if not close or close <= level or close >= level*1.06 or not volume or close*volume < 1e6:
        return None
    slots = [dt.datetime.combine(day, start.time()) for day in days]
    volumes = [number(v) for v in f["Volume"].reindex(slots)]
    if len(volumes) != 20 or not all(v and v > 0 for v in volumes):
        return None
    multiple = volume/statistics.median(volumes)
    if multiple < 2:
        return None
    return dict(bar_at=stamp(end), bar_price=close, bar_volume_x=round(multiple, 2))


def quote_state(row, q, prior):
    px = number(q.get("ltp"))
    if not px or px <= 0 or not (number(q.get("volume")) or 0) > 0:
        return None
    level = row["trigger"]
    op = number(q.get("open"))
    gap = bool(op and op >= level*1.025)
    failed = bool((row["stop"] and px <= row["stop"]) or
                  (prior.get("alert") and px < level*.99) or prior.get("failed"))
    state = ("failed" if failed else "extended" if px >= level*1.06 else
             "gap" if gap else "triggered" if prior.get("alert") else
             "pending" if px > level else "near" if px >= level*.988 else "watching")
    return dict(ltp=px, state=state, failed=failed, gap=gap)


def recent(q, now):
    trade = q.get("last_trade_time")
    if trade:
        try:
            when = dt.datetime.strptime(str(trade), "%d/%m/%Y %H:%M:%S").replace(tzinfo=market.IST)
        except ValueError:
            when = early_sources._when(trade)
        if not when or not 0 <= (now-when).total_seconds() <= 90:
            return False
    return True


def liquid(row, q, now):
    if row["caution"] or row["turnover"] < 1 or (number(q.get("open")) or 0) <= 0:
        return False
    if not recent(q, now) or (number(q.get("ltp")) or 0) <= 0:
        return False
    bid, ask = number(q.get("bid")), number(q.get("ask"))
    if bid is not None or ask is not None:
        return bool(bid and ask and 0 < bid <= ask <= bid*1.006)
    # The quote endpoint may supply aggregate depth only. Never infer a spread.
    return min(number(q.get(k)) or 0 for k in ("buy_qty", "sell_qty"))*number(q["ltp"]) >= 100000


class Desk:
    """One scanner per process. Save the first observation and alert, even after a restart."""
    def __init__(self):
        self.lock = threading.RLock()
        self.busy = threading.Lock()
        self.payload = {}
        self.session = self.day = None
        self.rows, self.history, self.live = {}, {}, {}
        self.next_build = 0
        self.checked = {}
        self.persisted = True
        self.dirty = False
        self.days = []

    def install(self, payload):
        with self.lock:
            if payload.get("partial") or payload.get("stopped_early"):
                return
            import news_feed
            self.payload = {k: payload.get(k) or {} for k in ("early_levels", "tape_ideas")}
            self.payload["breakout_watch"] = payload.get("breakout_watch") or []
            news_feed.install_names(self.payload["early_levels"])
            self.next_build = 0

    def _save(self):
        if not self.dirty:
            return
        try:
            ROOT.mkdir(parents=True, exist_ok=True)
            path = ROOT / (self.session+".json")
            temp = path.with_suffix(f".{os.getpid()}.tmp")
            temp.write_text(json.dumps(self.history, allow_nan=False))
            temp.replace(path)
            self.persisted, self.dirty = True, False
        except (OSError, ValueError, TypeError):
            self.persisted = False
            log.warning("Early Opportunities could not save observations")

    def refresh(self, now):
        import morning
        session = str(now.date())
        with self.lock:
            if self.payload.get("early_levels") or self.payload.get("tape_ideas"):
                early_sources.warm()
            if self.session == session and self.next_build > time.monotonic():
                return
            am = morning._snapshot or {}
            if not am and (morning.ROOT / "latest.json").exists():
                try:
                    am = json.loads((morning.ROOT / "latest.json").read_bytes())
                except (ValueError, OSError):
                    am = {}
            day, rows = build(self.payload, early_sources.read(now)[0], now, am)
            if self.session != session:
                self._save()
                self.session = session
                self.history = {}
                path = ROOT / (session+".json")
                if path.exists():
                    try:
                        self.history = json.loads(path.read_bytes())
                    except (OSError, ValueError):
                        log.warning("Could not restore Early Opportunities history")
                self.live, self.checked = {}, {}
                if ROOT.exists():
                    for old in ROOT.glob("????-??-??.json"):
                        if old.stem < str(now.date()-dt.timedelta(days=120)):
                            old.unlink(missing_ok=True)
            # A late holiday-calendar refresh can change the previous session.
            self.days = previous(now.date(), 20)
            if self.day != day:
                self.checked, self.live = {}, {}
            self.day = day
            if day and day == str(self.days[0]):
                # Preserve a confirmed stock through an intraday feed outage.
                for sym, rec in self.history.items():
                    if rec.get("alert") and sym not in rows and rec.get("snapshot"):
                        rows[sym] = rec["snapshot"]
            self.rows = rows
            self.next_build = time.monotonic()+45
            if not day or day != str(self.days[0]):
                return
            if am.get("asof") == day and am.get("session") == session:
                for rank, mr in enumerate(am.get("rows", []), 1):
                    member = self.history.setdefault(mr["symbol"], {})
                    if "morning_rank" not in member:
                        member.update(morning_rank=rank, morning_generated=am.get("generated_at"))
                        self.dirty = True
            for s, r in rows.items():
                if "seen" not in self.history.get(s, {}):
                    self.history[s] = dict(self.history.get(s, {}), seen=stamp(now), trigger=r["trigger"], stop=r["stop"],
                                           version=1, market_date=day, isin=r["isin"], turnover=r["turnover"],
                                           hidden=r["hidden"], close=r["close"],
                                           groups=r["groups"], reasons=r["reasons"], evidence=r["evidence"])
                    self.dirty = True
                else:
                    # A rescan, new catalyst or changed rank must not move an observed line.
                    r.update(trigger=self.history[s]["trigger"], stop=self.history[s]["stop"])
            self._save()

    def current(self, now):
        return (self.session == str(now.date()) and self.days and self.day == str(self.days[0])
                and market.session(now)[0] == "open")

    def symbols(self):
        now = market.now()
        self.refresh(now)
        with self.lock:
            return list(self.rows) if self.current(now) else []

    def quotes(self, snap, now=None):
        now = now or market.now()
        with self.lock:
            if not self.current(now):
                return
            pending = []
            slot = (now.hour, now.minute//5)
            for s, row in self.rows.items():
                q = snap.get(s) or {}
                rec = self.history[s]
                live = quote_state(row, q, rec)
                if not live:
                    continue
                px = live["ltp"]
                if not recent(q, now) or (rec.get("open") and abs(px/rec["open"] - 1) > .35):
                    self.live.pop(s, None)
                    continue
                self.live[s] = dict(live, at=stamp(now), eligible=liquid(row, q, now))
                if "first" not in rec:
                    rec.update(first=px, first_at=stamp(now), open=number(q.get("open")), gap=live["gap"])
                    self.dirty = True
                if rec.get("open") and px >= rec["open"]*1.04 and not rec.get("move_at"):
                    rec["move_at"] = stamp(now)
                    self.dirty = True
                if live["state"] in ("gap", "extended", "failed") and not rec.get(live["state"]+"_at"):
                    rec[live["state"]+"_at"] = stamp(now)
                    self.dirty = True
                if live["failed"] and not rec.get("failed"):
                    rec.update(failed=stamp(now))
                    self.dirty = True
                if rec.get("alert"):
                    rec.update(high=max(px, rec["high"]), low=min(px, rec["low"]), last=px, last_at=stamp(now))
                    self.dirty = True
                if (live["state"] == "pending" and self.checked.get(s) != slot
                        and self.live[s]["eligible"] and now.time() >= dt.time(9, 20)):
                    pending.append((s, q))
                elif live["state"] == "pending" and not self.live[s]["eligible"]:
                    reason = ("adverse filing" if row["caution"] else "low turnover" if row["turnover"] < 1
                              else "quote age, spread or depth")
                    if reason not in rec.setdefault("rejected", {}):
                        rec["rejected"][reason] = stamp(now)
                        self.dirty = True
            self._save()
            if pending and self.busy.acquire(blocking=False):
                pending.sort(key=lambda entry: -self.rows[entry[0]]["score"])
                threading.Thread(target=self._confirm, args=(pending, now), daemon=True,
                                 name="early-candles").start()

    def _confirm(self, pending, observed):
        try:
            import dhan_source
            for s, q in pending:
                with self.lock:
                    if (market.now()-observed).total_seconds() > 60 or s not in self.rows:
                        break
                    r, rec, days = self.rows[s], self.history[s], self.days
                try:
                    bars = dhan_source.intraday_ohlcv(s, interval="5", days=40)
                    bar = candle(bars, observed, r["trigger"], early_sources._when(rec["seen"]), days)
                except Exception:
                    log.exception("Cannot check five-minute bar for %s", s)
                    continue
                with self.lock:
                    now = market.now()
                    live = self.live.get(s, {})
                    if (not self.current(now) or s not in self.rows or rec is not self.history.get(s)
                            or (now-observed).total_seconds() > 75):
                        break
                    if bars is not None and not bars.empty and hasattr(bars.index, "tz"):
                        end = observed.replace(minute=observed.minute//5*5, second=0, microsecond=0)
                        if bars.index[-1].replace(tzinfo=None) >= (end-dt.timedelta(minutes=5)).replace(tzinfo=None):
                            self.checked[s] = (observed.hour, observed.minute//5)
                    if not bar:
                        reason = "no bar history" if bars is None else "five-minute check"
                        if reason not in rec.setdefault("rejected", {}):
                            rec["rejected"][reason] = stamp(now)
                            self.dirty = True
                    if (not bar or not live.get("eligible") or live.get("state") != "pending" or rec.get("alert")
                            or self.rows[s]["caution"] or rec.get("failed")):
                        continue
                    px = live["ltp"]
                    rec["alert"] = dict(bar, id=f"{self.session}-{s}", at=stamp(now), price=px,
                                        depth="spread" if q.get("bid") else "aggregate")
                    bid, ask = number(q.get("bid")), number(q.get("ask"))
                    rec.update(high=px, low=px, last=px, last_at=stamp(now), snapshot=self.rows[s],
                               spread_bps=round((ask/bid-1)*10000, 1) if ask and bid else None,
                               alert_evidence=self.rows[s]["evidence"])
                    live["state"] = "triggered"
                    self.dirty = True
                    self._save()
        finally:
            self.busy.release()

    def snapshot(self, shown=False, compact=False):
        now = market.now()
        self.refresh(now)
        phase = market.session(now)[0]
        with self.lock:
            active = self.current(now)
            rows, fresh = [], 0
            for s, row in self.rows.items():
                rec = self.history.get(s, {}) if self.day == str(self.days[0]) else {}
                live = self.live.get(s, {})
                if not active or not live or (now-early_sources._when(live["at"])).total_seconds() > 90:
                    live = {}
                if live:
                    fresh += 1
                if row["hidden"] and not rec.get("alert"):
                    continue
                px = live.get("ltp") or row["close"]
                state = live.get("state") or ("near" if px >= row["trigger"]*.988 else "watching")
                first = rec.get("first")
                rows.append(dict(row, state=state, price=px, quote_at=live.get("at"), first=first,
                                 first_at=rec.get("first_at"), alert=rec.get("alert"),
                                 since_pct=round(100*(px/first-1), 2) if first and live else None,
                                 distance=round((row["trigger"]/px-1)*100, 2)))
            order = ["triggered", "pending", "near", "watching", "gap", "extended", "failed"]
            rows.sort(key=lambda x: (order.index(x["state"]),
                                     -early_sources._when(x["alert"]["at"]).timestamp() if x.get("alert") else 0,
                                     -x["score"], x["symbol"]))
            if self.day == str(self.days[0]):
                for rank, row in enumerate(rows, 1):
                    rec = self.history[row["symbol"]]
                    if "first_rank" not in rec:
                        rec.update(first_rank=rank, first_served=stamp(now))
                        self.dirty = True
                    if shown and rank <= 8 and "shown" not in rec:
                        rec.update(shown=stamp(now), shown_rank=rank)
                        self.dirty = True
                self._save()
            fresh_day = self.day == str(self.days[0]) or (self.day == self.session and phase == "closed")
            status = ("waiting" if not self.day else "stale" if not fresh_day else phase
                      if not active else "live" if fresh else "delayed")
            near = sum(r["state"] == "near" for r in rows)
            near_close = sum(not r["hidden"] and r["close"] >= r["trigger"]*.988 for r in rows)
            if compact:
                rows = [{k:r[k] for k in ("symbol", "state", "alert", "quote_at", "caution", "trigger",
                                          "close", "hidden", "score")} for r in rows if r["alert"]]
            return dict(version=1, asof=self.day, at=stamp(now), status=status, rows=rows, groups=GROUPS,
                        near=near, near_close=near_close, sources=early_sources.read(now)[1],
                        coverage=fresh, universe=len(self.rows),
                        persisted=self.persisted)


desk = Desk()
