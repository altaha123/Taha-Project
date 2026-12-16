"""Daily chart features. Each calculation sees bars only through the signal close."""
import datetime as dt
import math
import statistics

RECIPE = "tape-v3"
NEAR = 3.0
EXTENDED = 6.0
EXTENDED_DAY = 7.5
EXTENDED_DIP = 5.0


def number(x):
    try:
        x = float(x)
        return x if math.isfinite(x) else None
    except (TypeError, ValueError):
        return None


def delivery_record(dates, quantities, percentages, prices, filed=None):
    """NSE publishes the delivered share to two decimals. Recover approximate shares."""
    if len(dates) < 21:
        return None
    rows = {}
    for i, (day, q, p, c) in enumerate(zip(dates, quantities, percentages, prices)):
        q, p, c = map(number, (q, p, c))
        if q and q > 0 and p is not None and 0 <= p <= 100 and c and c > 0:
            exact = number(filed[i]) if filed is not None else None
            if exact is not None and 0 <= exact <= q:
                rows[day] = (round(exact), p, c, True)
            else:
                rows[day] = (round(q * p / 100), p, c, False)
    if not all(d in rows for d in dates[-21:]):
        return None
    recent = [rows[d] for d in dates[-21:]]
    base = statistics.median(r[0] for r in recent[:-1])
    if base <= 0 or any(abs(b[2] / a[2] - 1) > .35 for a, b in zip(recent, recent[1:])):
        return None
    qty, pct, _, exact = recent[-1]
    return dict(asof=dates[-1], qty=qty, filed=exact, derived_days=[d for d, r in rows.items() if not r[3]], pct=round(pct, 2), median20=base,
                mult=round(qty/base, 2), history={d: r[0] for d, r in rows.items()})


def panel_delivery(panel, symbols, day=None):
    if not panel or any(panel.get(k) is None for k in ("deliv", "qty", "close")):
        return {}
    index = panel["deliv"].index
    if day:
        index = index[index <= day]
    index = index[-60:]
    dates = [str(ts.date()) for ts in index]
    if not dates or (day and dates[-1] != day):
        return {}
    out = {}
    cols = sorted(set(symbols).intersection(*(panel[k].columns for k in ("qty", "deliv", "close"))))
    frames = [panel[k].reindex(index=index, columns=cols).to_numpy().T for k in ("qty", "deliv", "close")]
    exact = panel.get("filed_qty")
    exact = exact.reindex(index=index, columns=cols).to_numpy().T if exact is not None else [None]*len(cols)
    vwap = panel.get("vwap")
    vwaps = vwap.reindex(index=index, columns=cols).to_numpy().T if vwap is not None else [None]*len(cols)
    for symbol, qty, pct, price, filed, avg in zip(cols, *frames, exact, vwaps):
        rec = delivery_record(dates, qty, pct, price, filed)
        if rec:
            if avg is not None:
                # Preserve the date of an impulse. Never combine a price move
                # on one day with a delivery spike on a different day.
                values = [rec["history"].get(d, 0) * (number(v) or 0) for d, v in zip(dates, avg)]
                impulses = []
                for i in range(max(20, len(values)-11), len(values)):
                    window = values[i-20:i]
                    if min(window) <= 0 or values[i] <= 0:
                        continue
                    ratio = values[i] / statistics.median(window)
                    if i == len(values)-1:
                        rec.update(value_x=round(ratio, 2), value_cr=round(values[i]/1e7, 2))
                    elif ratio >= 2 and price[i-1] > 0 and 1.04 <= price[i]/price[i-1] < 1.30:
                        impulses.append(dict(day=dates[i], multiple=round(ratio, 2)))
                if impulses:
                    rec["prior_impulse"] = impulses[-1]
            out[symbol] = rec
    return out


def features(o, h, low, c, v, turnover, ema, rsi, meta, asof):
    px = c[-1]
    def width(a, b):
        return max(h[a:b]) / min(low[a:b]) - 1

    # Three complete, non-overlapping contractions before today's candle.
    widths = [width(i, i+5) for i in (-16, -11, -6)]
    vcp = widths[0] > widths[1] > widths[2] and widths[2] < .065 and (
        statistics.median(v[-6:-1]) < statistics.median(v[-16:-11]))
    top = max(h[-16:-1])
    floor = min(low[-16:-1])
    watch = vcp and .93 * top <= px <= top and px >= ema(c[-60:], 20)
    # A retest has to revisit a previously cleared level and close back above it.
    retest = None
    first = None
    for back in range(1, min(11, len(c)-20)):
        i = len(c)-1-back
        level = max(h[i-20:i])
        if c[i] <= level*1.001 or v[i] < 1.8 * statistics.median(v[i-20:i]):
            continue
        if min(c[i:]) < level*.97:
            continue
        if not first and px < c[-2] and all(c[j] >= c[j-1] for j in range(i+1, len(c)-1)):
            first = round(level, 2)
        if not retest and low[-1] <= level*1.025 and px >= level and px > o[-1]:
            retest = dict(trigger=round(level, 2), ago=back, floor=round(min(low[i-20:i]), 2))
    up = sum(ema(c[-60:], n) > ema(c[-65:-5], n) for n in (10, 20))
    if len(c) >= 55:
        up += sum(c[-50:]) > sum(c[-55:-5])
    rising = up == (3 if len(c) >= 55 else 2)
    # Breakout support, prior pivot lows and rising averages, all known before today.
    supports = [low[i] for i in range(max(2, len(c)-55), len(c)-3)
                if low[i] == min(low[i-2:i+3])]
    supports += [ema(c[-61:-1], n) for n in (10, 20)]
    if len(c) > 50:
        supports.append(statistics.mean(c[-51:-1]))
    if retest or first:
        supports.append((retest or {}).get("trigger") or first)
    support = min(supports, key=lambda x: abs(x - min(low[-2:])))
    near_support = abs(min(low[-2:])/support-1) <= .025 and px >= support*.99
    vol_base = statistics.median(v[-21:-1])
    sell = sum(c[i] < c[i-1] and v[i] >= vol_base*1.5 for i in range(-5, 0))
    # Compare the latest two distinct swing lows on price and 14-session RSI.
    pivots = [i for i in range(max(22, len(c)-28), len(c)-1)
              if low[i] < low[i-1] and low[i] <= low[i+1]]
    divergence = False
    if len(pivots) >= 2 and pivots[-1] >= len(c)-4:
        a, b = pivots[-2:]
        divergence = low[b] < low[a] and rsi(c[:b+1], 14) > rsi(c[:a+1], 14)
    body = abs(px-o[-1])
    wick = (h[-1]-max(px, o[-1]))/max(.001, h[-1]-low[-1])
    engulf = px > o[-1] and c[-2] < o[-2] and o[-1] <= c[-2] and px >= o[-2]
    hammer = body > 0 and min(px, o[-1])-low[-1] >= 2*body and wick <= .18
    candle = "Bullish engulfing" if engulf else "Hammer" if hammer else "Green recovery"
    # Count unusually active up days vs a baseline that precedes the window.
    counts = {}
    for span in (3, 5, 10):
        baseline = statistics.median(turnover[-span-20:-span])
        counts[str(span)] = sum(c[i] > c[i-1] and turnover[i] >= 1.5*baseline
                                for i in range(-span, 0))
    sustained = counts["3"] >= 2 and (counts["5"] >= 3 or counts["10"] >= 5) and sell < 2
    quiet = (abs(px/c[-6]-1) <= .03 and statistics.mean(turnover[-3:]) >=
             1.65*statistics.median(turnover[-23:-3]) and counts["3"] >= 2 and sell == 0)
    # A limit-like close is a warning only. Exact exchange bands can differ.
    locks = sum(any(abs(c[i]/c[i-1]-1-band) < .002 for band in (.02, .05, .1, .2))
                and h[i] == c[i] for i in range(-5, 0))
    long_top = max(h[-121:-1])
    long_base = len(c) >= 61 and width(-61, -1) <= .35 and px > long_top and v[-1] >= 1.8*vol_base
    listing = meta.get("listed")
    debut = meta.get("listing_open")
    if len(c) < 260 and listing and meta.get("first_day") == listing:
        debut = o[0]
    return dict(vcp=vcp, watch=watch, top=round(top, 2), floor=round(floor, 2),
                widths=[round(w*100, 1) for w in widths], retest=retest, first_pullback=first,
                rising=rising, higher_lows=min(low[-3:]) > min(low[-6:-3]),
                dry=v[-1] < v[-2] < v[-3], sell=sell, divergence=divergence,
                support=round(support, 2), near_support=near_support, wick=round(wick, 2),
                candle=candle, counts=counts, sustained=sustained, silent=quiet,
                locks=locks, long_base=long_base, long_top=round(long_top, 2),
                listing_open=number(debut), rsi14=round(rsi(c, 14), 1),
                resistance=round(min((x for x in h[:-1] if x > px), default=0), 2) or None,
                previous_high=round(h[-2], 2), previous_mid=round((h[-2]+low[-2])/2, 2),
                recent_low=round(min(low[-3:]), 2), thin=statistics.median(turnover[-5:]) < 1.5)


def timing(s, key, pattern, stop):
    """A watch price is never an executed entry. Direction is relative to the trigger."""
    x = s.get("signals") or {}
    flag = s.get("htf") or {}
    px = s["price"]
    wait = False
    if key == "breakout":
        if pattern == "Breakout retest":
            trigger = x["retest"]["trigger"]
        elif pattern == "VCP forming":
            trigger, wait = x["top"], True
        elif flag.get("label") == pattern:
            trigger = flag.get("trigger")
        else:
            trigger = (s.get("coil_break") or {}).get("trigger")
    elif key == "technical":
        trigger = (flag or s.get("ema_pullback") or {}).get("trigger")
        wait = flag.get("state") == "ready" or bool(trigger and px <= trigger)
    elif key == "quick":
        trigger = x.get("previous_high" if s["confirmed_dip"].get("reclaimed_high") else "previous_mid")
    elif key == "emerging":
        trigger = x.get("first_pullback") or (x.get("long_top") if x.get("long_base") else s.get("high20"))
        wait = bool(trigger and px <= trigger) or bool(x.get("first_pullback"))
        if x.get("first_pullback"):
            trigger = s.get("high")
    else:
        wait = pattern == "Silent accumulation"
        trigger = s.get("high") if wait else s.get("prev_close")
    trigger = trigger or px
    gap = 100*(trigger/px-1)
    chg1d = number(s.get("chg1d_pct")) or 0.0
    day_cap = EXTENDED_DIP if key == "quick" else EXTENDED_DAY
    is_extended = (px > trigger*(1+EXTENDED/100)) or (chg1d > day_cap)
    state = ("invalidated" if px <= stop else ("near_trigger" if gap <= NEAR else "developing")
             if wait else "extended" if is_extended else "confirmed")
    return dict(state=state, trigger=trigger, distance_pct=round(gap, 2), invalidation=stop)


def assess(s, key, pattern, fund, delivery, deal):
    """Small transparent adjustments shared by the live lists and historical replay."""
    x = s.get("signals") or {}
    facts = {**(s.get("financials") or {}), **((fund.get("leader") or {}).get("fundamentals") or {})}
    points, reasons, warnings = 0, [], []
    cap = number(fund.get("market_cap"))
    cap_cr = cap/1e7 if cap and cap > 0 else number(facts.get("market_cap_cr"))
    size = None
    if cap_cr and cap_cr > 0:
        size = "Small" if cap_cr < 5000 else "Mid" if cap_cr < 20000 else "Large"
    if x.get("sell"):
        warnings.append(f"{x['sell']} heavy-volume down day(s) in five sessions")
        points -= min(12, x["sell"]*4)
    if x.get("thin"):
        warnings.append("Thin exit liquidity · five-day median below ₹1.5 Cr")
        points -= 6
    if x.get("locks", 0) >= 2:
        warnings.append("Repeated possible upper circuits · exit risk")
        points -= 10
    if x.get("wick", 0) > .35:
        warnings.append("Long upper wick · selling near the high")
        points -= 8
    if key == "breakout":
        if x.get("vcp"):
            reasons.append("Three contracting ranges · " + " → ".join(f"{w}%" for w in x["widths"]))
            points += 5
        if pattern == "Breakout retest":
            reasons.append("Retest held prior breakout level")
            points += 5
        if x.get("rising"):
            reasons.append("Rising moving averages")
            points += 4
        sma50 = number(s.get("sma50"))
        if sma50 and s.get("price") and s["price"] < sma50:
            warnings.append("Below 50-day average · counter-trend breakout")
            points -= 12
        chg1d = number(s.get("chg1d_pct")) or 0.0
        if 2.0 <= chg1d <= 5.5 and pattern != "VCP forming":
            reasons.append("Clean breakout bar without chasing")
            points += 4
        if delivery and delivery["mult"] >= 1.5:
            reasons.append(f"Delivered shares {delivery['mult']:.1f}× prior 20-day median")
            points += 5
        if s.get("relative20") is not None:
            rs = s["relative20"]
            reasons.append(f"20-session lead over {s.get('benchmark') or 'NIFTY'} · {rs:+.1f} pp")
            points += max(-8, min(6, rs/2))
    if key in ("technical", "quick"):
        for flag, label, weight in (("rising", "Rising moving averages", 4),
                                    ("higher_lows", "Higher three-day lows", 2),
                                    ("near_support", "Testing support", 3)):
            if x.get(flag):
                reasons.append(label)
                points += weight
        if x and not x.get("rising"):
            points -= 5
        sma50 = number(s.get("sma50"))
        if key == "technical" and sma50 and s.get("price") and s["price"] < sma50:
            warnings.append("Below 50-day average")
            points -= 10
        if key == "technical" and x.get("dry"):
            points += 5
            reasons.append("Three consecutive sessions of falling volume")
        if x.get("retest"):
            reasons.append("Prior resistance held as support")
            points += 3
        if key == "quick":
            chg1d = number(s.get("chg1d_pct")) or 0.0
            rvol = number(s.get("rvol"))
            if 1.0 <= chg1d <= 4.0:
                reasons.append("Early green turn-up before move is spent")
                points += 4
            if rvol is not None and rvol < 0.95:
                warnings.append("Below-average bounce volume")
                points -= 8
            if x.get("divergence"):
                reasons.append("Bullish 14-day RSI divergence")
                points += 5
            if pattern in ("Bullish engulfing", "Hammer"):
                points += 3
            if s.get("event_risk"):
                warnings.append(s["event_risk"])
                points -= 8
    if key == "flow":
        if x.get("silent"):
            reasons.append("Quiet accumulation in a tight range")
            points += 8
        elif x.get("sustained"):
            reasons.append("Multi-day active up-day participation")
            points += 6
        elif not delivery and not (deal and deal.get("side") == "BUY"):
            points -= 4
        if x.get("counts"):
            reasons.append("Active up days · " + " · ".join(f"{k}/{n}" for n, k in x["counts"].items()))
        if delivery:
            dpct = number(delivery.get("pct"))
            dmult = number(delivery.get("mult")) or 0.0
            if dpct is not None and dpct >= 40 and dmult >= 1.5:
                reasons.append(f"High-delivery accumulation · {dpct:.0f}% ({dmult:.1f}× median)")
                points += 8
            elif dpct is not None and dpct < 30:
                warnings.append(f"Low delivery ({dpct:.0f}%) · mostly intraday churn")
                points -= 12
        shift = number(s.get("sector_shift"))
        if shift is not None:
            reasons.append(f"Sector turnover share · {shift:.2f}× 60-day baseline")
            points += max(-3, min(3, (shift-1)*10))
        if deal and deal.get("side") == "SELL":
            warnings.append("Net disclosed selling")
            points -= 8
        if deal and deal.get("side") == "BUY":
            reasons.append("Top disclosed buyer · " + ("institutional" if deal.get("institutional") else "other or unclassified"))
            points += 4 if deal.get("institutional") else 0
    if key == "emerging":
        if size:
            reasons.append(f"{size} cap · ₹{cap_cr:,.0f} Cr" + (" (estimated)" if not cap else ""))
        if pattern in ("IPO base breakout", "Long base breakout", "First post-breakout pullback"):
            points += 6
        if (number(s.get("price")) or 0) < 40:
            warnings.append("Low-priced stock (<₹40) · higher volatility")
            points -= 10
        if x.get("locks", 0) >= 1:
            warnings.append("Possible price-band lock · exit risk")
            points -= 10
        if x.get("sustained"):
            reasons.append("Repeated above-normal up-day participation")
            points += 5
        elif x:
            points -= 4
        if (number(facts.get("pledge_pct")) or 0) > 0:
            warnings.append(f"Promoter pledge · {facts['pledge_pct']}%")
        if (number(facts.get("capital_growth_pct")) or 0) > 1:
            warnings.append("Equity capital increased · check dilution and bonus issues")
        if facts.get("earnings_quality_ok") is False or (number(facts.get("debt_equity_x")) or 0) > 2 and not facts.get("is_financial"):
            warnings.append("Review earnings quality and leverage")
        pat, prev = number(facts.get("pat_yoy_pct")), number(facts.get("prev_pat_yoy_pct"))
        if pat and prev is not None and pat > max(0, prev):
            points += 3
            reasons.append("Profit growth accelerated")
        if (number(facts.get("revenue_yoy_pct")) or 0) > 0:
            points += 2
            reasons.append("Sales grew year over year")
    return points, reasons, warnings, size
