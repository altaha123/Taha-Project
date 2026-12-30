"""Build the Altaha rebound study from the same CM archives as beta_study.

OPENBLAS_NUM_THREADS=2 python research/rebound_study.py
"""
import argparse
import csv
import datetime as dt
import hashlib
import json
from collections import deque
from pathlib import Path

import numpy as np

if __package__:
    from . import beta_study as source
else:
    import beta_study as source
import beta
import rebound as R

FIRST = dt.date(2017, 1, 1)
CACHE = source.DATA.parent / R.VERSION
SPLITS = [("design", 2017, 2021), ("check", 2022, 2023), ("test", 2024, 2026)]


def calendar():
    files = [(d, p) for d, p in source.dates() if p.exists()]
    stamp = ",".join(d.strftime("%Y%m%d") for d, _ in files)
    if hashlib.sha256(stamp.encode()).hexdigest() != source.CALENDAR:
        raise ValueError("NSE weekday history differs from beta_study. Check missing archives.")
    return files


def assemble(files):
    """Build independent decision inputs and subsequent price paths in daily partitions."""
    CACHE.mkdir(exist_ok=True)
    days = [str(d) for d, _ in files]
    # Invalidate any partition whose 21 input or 20 outcome dates or files changed.
    stamps = [hashlib.sha256(path.read_bytes()).digest() for _, path in files]
    window = deque(maxlen=41)
    result = []
    for i, (d, _) in enumerate(files):
        if d < FIRST or i + 10 >= len(files):
            continue
        end = min(i+21, len(files))
        key = hashlib.sha256(b"".join(stamps[i-20:end])).hexdigest()[:16]
        path = CACHE / f"{d}-{key}.npz"
        if not path.exists():
            while window and window[0][0] < i-20:
                window.popleft()
            for j in range(window[-1][0]+1 if window else i-20, end):
                day, archive = files[j]
                window.append((j, source.read(day, archive.read_bytes())))
            history = [v for j, v in window if j <= i]
            future = [v for j, v in window if j > i]
            symbols, f = beta.features(history, extended=True)
            state, factors = R.inputs(f)
            bars = np.full((len(symbols), 20, 4), np.nan)
            for k, s in enumerate(symbols):
                last = history[-1][s]
                observed = (v.get(s) for v in future)
                prices = ([b.isin, *b[2:6]] if b else None for b in observed)
                for t, values in enumerate(R.path(dict(close=last.close, isin=last.isin), prices)):
                    bars[k, t] = values
            np.savez(path, symbols=symbols, state=state, factors=factors, bars=bars)
        result.append((i, path))
        if len(result) % 250 == 0:
            print("Ready through", d, flush=True)
    return days, result


def batches(mask, n):
    """Reserve the whole batch until its deadline even after individual early exits."""
    chosen = np.zeros_like(mask, dtype=bool)
    free = np.zeros(mask.shape[1], dtype=int)
    for i, row in enumerate(mask):
        chosen[i] = row & (i >= free)
        free[chosen[i]] = i + n
    return chosen


def all_leaders(points):
    # Rank all 4**5 recipes. Tiebreak by alphabetical input position before partitioning.
    ranks = np.asarray(R.RANKS)
    scores = sum(p[k] for p, k in zip(points, ranks.T))
    keys = np.arange(scores.shape[1]) - scores * scores.shape[1]
    return np.argpartition(keys, R.SIZE-1, axis=1)[:, :R.SIZE]


def training(days, partitions, n):
    """Once per horizon. No check or final period input is passed to the search."""
    masks, utilities, years = [], [], []
    count = 0
    for i, path in partitions:
        with np.load(path) as data:
            state, points, bars = data["state"], data["factors"], data["bars"][:, :n]
        selected = all_leaders(points)
        masks.append([R.passes(state, g) for g in R.GATES])
        years.append(int(days[i+1][:4]))
        by_stop = []
        for stop in R.STOPS:
            net, outcome, _ = R.exits(bars, stop)
            count += len(net)
            # A target is worth two extra points in the design score only.
            # Treat an unknown path as a stop in selection. No re-ranking.
            reward = np.nan_to_num(net, nan=-stop-R.COST) + 2*(outcome == "target")
            by_stop.append(reward[selected].mean(axis=1))
        utilities.append(np.concatenate(by_stop))
    dates = batches(np.array(masks), n).T
    runs = dates.sum(axis=1)
    years = np.array(years)
    represented = np.array([dates[:, years == y].sum(axis=1) for y in np.unique(years)])
    eligible = (runs >= 25) & (represented.min(axis=0) >= 2)
    # Score each combination, then choose each dimension by its marginal
    # performance. Do not ship the single best backtest from a large grid.
    u = np.array(utilities)
    weights = dates / np.maximum(runs[:, None], 1)
    mean = weights @ u
    dispersion = np.sqrt(np.maximum(0, weights @ (u*u) - mean*mean))
    scores = (mean - dispersion / np.sqrt(np.maximum(runs[:, None], 1))).reshape(
        len(R.GATES), len(R.STOPS), len(R.RANKS))
    if not eligible.any():
        raise ValueError("No timing rules have enough independent dates")
    distinct = len(np.unique(dates[eligible], axis=0))
    gate = np.where(eligible, scores.mean(axis=(1, 2)), -np.inf).argmax()
    stop = scores[eligible].mean(axis=(0, 2)).argmax()
    factor_scores = scores[eligible].mean(axis=(0, 1))
    # One vote per factor family, averaged over all the other choices.
    choices = np.array(R.RANKS)
    recipe = [int(np.argmax([factor_scores[col == j].mean() for j in range(4)]))
              for col in choices.T]
    return dict(gate=R.GATES[gate], stop=R.STOPS[stop], recipe=recipe,
                factors=[a[k] for a, k in zip(R.FACTORS, recipe)],
                variants=scores.size, eligible=int(eligible.sum()) * len(R.STOPS)*len(R.RANKS),
                stock_paths=count, distinct_calendars=distinct, trained_batches=int(runs[gate]))


def split(days, partitions, n, first, last):
    # Identify by entry day and require every exit to be in the same split.
    return [(i, p) for i, p in partitions if i+n < len(days)
            and int(days[i+1][:4]) >= first and int(days[i+n][:4]) <= last]


def lattice(raw, stop, tilt=0):
    """Price-path sensitivity only. Sum the probability of every state sequence.

    Five possible daily candles. The opening session starts at its own open.
    Thereafter each day's candle is scaled by the preceding close. After a
    barrier the remaining probability mass is absorbed, including every suffix.
    """
    raw = raw[np.isfinite(raw).all(axis=(1, 2))]
    m, n, _ = raw.shape
    base = np.column_stack([raw[:, 0, 0], raw[:, :-1, 3]])
    relatives = raw / base[:, :, None]
    bins = np.array([-.03, -.01, .01, .03])
    states = np.searchsorted(bins, relatives[:, :, 3] - 1)
    prior = np.bincount(states[:, 0], minlength=5) + 1.
    counts = np.ones((5, 5))
    np.add.at(counts, (states[:, :-1], states[:, 1:]), 1)
    # Tilt the probability of the worst bucket. Re-normalise each row.
    counts[:, 0] *= 1+tilt
    prior[0] *= 1+tilt
    transition = counts / counts.sum(axis=1, keepdims=True)
    first = prior / prior.sum()

    def candles(a, ids):
        if len(np.unique(ids)) < 5:
            raise ValueError("Not enough examples to represent all five candle types")
        return [np.median(a[ids == k], axis=0) for k in range(5)]

    initial = candles(relatives[:, 0], states[:, 0])
    later = candles(relatives[:, 1:], states[:, 1:])
    # Round each representative log move to 1 bp. Equal sums and final states
    # have identical continuations. This permits an exact finite-state recursion.
    active = {(0, -1): 1.}
    profit = hit = stopped = 0.
    floor, goal = 1-stop/100, 1+R.TARGET/100
    for t in range(n):
        following = {}
        for (level, previous), mass in active.items():
            start = np.exp(level / 10000)
            for k, (o, h, low, c) in enumerate(later if t else initial):
                p = mass*(transition[previous, k] if t else first[k])
                if start*o >= goal or (start*low > floor and start*h >= goal):
                    hit += p
                    profit += p * (R.TARGET - R.COST)
                elif start*low <= floor:
                    stopped += p
                    profit += p * (100*(min(start*o, floor)-1)-R.COST)
                else:
                    key = (level + round(np.log(c)*10000), k)
                    following[key] = following.get(key, 0.) + p
        active = following
    if abs(sum(active.values()) + hit + stopped - 1) > 1e-8:
        raise ValueError("Path mass lost")
    profit += sum(v*(100*(np.exp(x/10000)-1)-R.COST) for (x, _), v in active.items())
    return dict(paths=5**n, sample=m, target=round(100*hit, 2), stop=round(100*stopped, 2),
                net=round(profit, 3))


def stats(net, reasons):
    good = np.isfinite(net)
    ok = net[good]
    hits = int((reasons == "target").sum())
    return dict(trades=len(ok), unknown=int((~good).sum()), hits=hits, target=round(hits*100/len(ok), 2),
                stopped=round(100*np.mean(reasons[good] == "stop"), 2),
                loss=round(100*np.mean(ok < 0), 2), net=round(float(ok.mean()), 3),
                median=round(float(np.median(ok)), 3), worst=round(float(ok.min()), 3))


def interval(a):
    """Resample adjacent batches in pairs, keeping all five stocks together."""
    rng = np.random.default_rng(1107)
    start = rng.integers(len(a), size=(5000, (len(a)+1)//2))
    idx = np.stack([start, (start+1) % len(a)], axis=2).reshape(len(start), -1)[:, :len(a)]
    return np.percentile(np.nanmean(a[idx], axis=(1, 2)), [2.5, 97.5]).round(3).tolist()


def account(raw, exits, net):
    """Fractional shares, weights fixed at each batch start, unallocated cash earns zero."""
    equity = [1.]
    for bars, when, returns in zip(raw, exits, net):
        marks = 100*(bars[:, :, 3]/bars[:, :1, 0]-1) - R.COST/2
        marks = np.where(np.arange(marks.shape[1]) >= when[:, None], returns[:, None], marks)
        # Unknown slots are reported separately and held as cash in the illustration.
        marks[~np.isfinite(returns)] = 0
        equity.extend(equity[-1]*(1 + R.WEIGHT * marks.sum(axis=0)/100))
    curve = np.array(equity)
    return dict(gain=round(100*(curve[-1]-1), 2),
                drawdown=round(100*(curve/np.maximum.accumulate(curve)-1).min(), 2))


def evaluate(days, partitions, rule, n, name, log):
    stop = rule["stop"]
    picked, matched, control, baseline, tags = [], [], [], [], []
    free = 0
    opportunities = 0
    for i, path in partitions:
        with np.load(path) as data:
            bars = data["bars"][:, :n]
            universe, results, _ = R.exits(bars, stop)
            baseline.append([np.nanmean(universe), np.mean(results[np.isfinite(universe)] == "target")])
            if i < free or not R.passes(data["state"], rule["gate"]):
                continue
            free = i + n
            ids = R.leaders(data["factors"], rule["recipe"])
            picked.append(bars[ids])
            control.append(bars[np.argsort(-data["factors"][0, 3], kind="stable")[:R.SIZE]])
            matched.append(baseline[-1])
            tags.append((i, data["symbols"][ids]))
            opportunities += len(bars)
    raw = np.stack(picked)
    net, why, off = R.exits(raw.reshape(-1, n, 4), stop)
    net, why, off = [x.reshape(-1, R.SIZE) for x in (net, why, off)]
    report = stats(net, why)
    for j, (i, syms) in enumerate(tags):
        for k, sym in enumerate(syms):
            r = net[j, k]
            log.append([name, n, days[i], days[i+1], sym, raw[j, k, 0, 0] if np.isfinite(r) else "",
                        stop, days[i+1+off[j, k]], why[j, k], round(r, 4) if np.isfinite(r) else ""])
    dated = np.array(matched)
    group = np.array([int(days[i+1][:4]) for i, _ in tags])
    peak = np.where(np.isfinite(net), (why == "target").astype(float), np.nan)
    liquid = np.array(baseline)
    report.update(batches=len(tags), first=days[tags[0][0]+1], last=days[tags[-1][0]+n],
                  net_interval=interval(net), hit_interval=interval(100*peak),
                  edge_interval=interval(net-dated[:, :1]), account=account(raw, off, net),
                  stress_net=round(float(np.nanmean(net))-.5, 3),
                  missing_stress=round(float(np.nan_to_num(net, nan=-20.).mean()), 3),
                  dates=len(baseline), matched_stocks=opportunities,
                  matched_net=round(dated[:, 0].mean(), 3), matched_hit=round(100*dated[:, 1].mean(), 2),
                  daily_net=round(liquid[:, 0].mean(), 3), daily_hit=round(100*liquid[:, 1].mean(), 2),
                  volatility=stats(*R.exits(np.stack(control).reshape(-1, n, 4), stop)[:2]),
                  years={str(y): stats(net[group == y], why[group == y]) for y in np.unique(group)})
    if name == "design":
        report["model"] = lattice(raw.reshape(-1, n, 4), stop)
        report["shock"] = lattice(raw.reshape(-1, n, 4), stop, .5)
    return report


def challenger():
    # A stricter washout and recovery with former winners that have just pulled back.
    recipe = [1, 0, 0, 3, 2]
    return dict(gate=[15, -3, 60, 0], recipe=recipe, stop=8,
                factors=[a[k] for a, k in zip(R.FACTORS, recipe)])


def choose(grid, strict):
    # Never inspect the final period to decide which rule is displayed.
    if strict["design"]["batches"] < 10 or strict["check"]["batches"] < 6:
        return False
    def mean(r, k):
        return (r["design"][k] + r["check"][k])/2
    return (mean(strict, "target") > mean(grid, "target") and mean(strict, "net") > mean(grid, "net")
            and mean(strict, "loss") < 50 and strict["check"]["net"] > 0)


def limit_data(files, data):
    """Only dates used by the exploratory sweep. Read closes from the signal file."""
    events = []
    for i, path in data:
        with np.load(path) as f:
            breadth = f["state"][2]
            if breadth > 15:
                continue
            date, archive = files[i]
            daily = source.read(date, archive.read_bytes())
            symbols = f["symbols"]
            closes = np.array([daily[s].close for s in symbols])
            events.append((i, breadth, f["bars"], f["factors"], symbols, closes))
    return events


def limit_test(days, events, n, period, log=None, threshold=R.DECLINE_BREADTH,
               recipe=R.LIMIT_RANK, discount=R.DISCOUNT):
    name, first, last = period
    free = 0
    outcomes, reasons, paths, offsets, peers, dates = [], [], [], [], [], []
    for i, breadth, raw, points, symbols, closes in events:
        if (i < free or breadth > threshold or i+n >= len(days)
                or not first <= int(days[i+1][:4]) <= int(days[i+n][:4]) <= last):
            continue
        free = i+n
        ids = R.leaders(points, recipe)
        net, why, when, bars = R.limit_result(raw[ids, :n], closes[ids], discount)
        outcomes.append(net)
        reasons.append(why)
        offsets.append(when)
        paths.append(bars)
        dates.append(i)
        if log is None:
            continue
        # Compare the same orders across the whole eligible cross-section on each event.
        all_net, all_why, _, _ = R.limit_result(raw[:, :n], closes, discount)
        peers.append([np.nanmean(all_net), np.mean(all_why[np.isfinite(all_net)] == "target")])
        for j, k in enumerate(ids):
            ok = np.isfinite(net[j])
            log.append([name, n, days[i], days[i+1], symbols[k], round(breadth, 4), closes[k],
                        round(closes[k]*(1-discount/100), 4), round(bars[j, 0, 0], 4) if ok else "",
                        days[i+1+when[j]], why[j], round(net[j], 6) if ok else ""])
    net, why = np.array(outcomes), np.array(reasons)
    verified = np.isfinite(net)
    entries = verified.sum(axis=1)
    filled = int((entries > 0).sum())
    report = stats(net, why)
    report.update(orders=net.size, unfilled=int((why == "unfilled").sum()),
                  unknown=int((why == "unknown").sum()), batches=len(dates), filled_batches=filled)
    if log is None:
        return report
    ref = np.asarray(peers)
    annual = np.array([int(days[i+1][:4]) for i in dates])
    active = entries > 0
    # Keep full event batches, including cash slots, when measuring the account.
    # For mean returns per trade bootstrap only dates with at least one fill.
    success = np.where(verified, (why == "target").astype(float), np.nan)
    report.update(
        first=days[dates[0]+1], last=days[dates[-1]+n], net_interval=interval(net[active]),
        hit_interval=interval(100*success[active]),
        edge_interval=interval((net - ref[:, :1])[active]),
        account=account(paths, offsets, outcomes),
        stress_net=round(float(np.nanmean(net))-.5, 3),
        missing_stress=round(float(np.nanmean(np.where(why == "unknown", -20., net))), 3),
        matched_net=round(np.average(ref[:, 0], weights=entries), 3),
        matched_hit=round(100*np.average(ref[:, 1], weights=entries), 2),
        years={str(y): stats(net[verified & (annual[:, None] == y)], why[verified & (annual[:, None] == y)])
               for y in np.unique(annual[active])})
    if name == "continuous":
        raw = np.concatenate(paths)
        report["model"] = lattice(raw, R.LIMIT_STOP)
        report["shock"] = lattice(raw, R.LIMIT_STOP, .5)
    return report


def add_limits(report, files, data, destination):
    days, log = [str(d) for d, _ in files], []
    events = limit_data(files, data)
    report["limit"] = {}
    recipes = [R.LIMIT_RANK, (1, 1, 0, 3, 1), (3, 0, 0, 0, 2)]
    for n in R.TERMS:
        result = {part[0]: limit_test(days, events, n, part, log) for part in SPLITS}
        result["continuous"] = limit_test(days, events, n, ("continuous", 2017, 2026), log)
        result["sensitivity"] = []
        for breadth in (10, 15):
            for recipe in recipes:
                for discount in (0, 1, 2):
                    trials = [limit_test(days, events, n, period, None, breadth, recipe, discount)
                              for period in SPLITS]
                    result["sensitivity"].append(dict(breadth=breadth, recipe=recipe, discount=discount,
                        net=[t["net"] for t in trials], target=[t["target"] for t in trials],
                        loss=[t["loss"] for t in trials], verified=[t["trades"] for t in trials]))
        report["limit"][str(n)] = result
    with destination.open("w", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["period", "sessions", "signal", "order_date", "symbol", "advancers_pct",
                         "signal_close", "limit", "fill", "result_date", "outcome", "net_pct"])
        writer.writerows(log)


def build(files, limits):
    # Allow an outcome buffer for the final December decisions. Neither rule
    # search nor candidate selection receives a bar from 2024 in its labels.
    days, data = assemble([(day, p) for day, p in files if day < dt.date(2024, 3, 1)])
    plans, log = {}, []
    for n in R.TERMS:
        periods = {name: split(days, data, n, first, last) for name, first, last in SPLITS[:2]}
        rule = training(days, periods["design"], n)
        print(n, rule, flush=True)
        grid, strict = dict(rule=rule), dict(rule=challenger())
        logs = [[], []]
        for j, candidate in enumerate((grid, strict)):
            for name in ("design", "check"):
                res = evaluate(days, periods[name], candidate["rule"], n, name, logs[j])
                candidate[name] = res
                print(j, name, res["batches"], res["target"], res["net"], res["loss"], flush=True)
        prefer = choose(grid, strict)
        winner, other = (strict, grid) if prefer else (grid, strict)
        winner["method"] = "strict" if prefer else "grid"
        log.extend(logs[int(prefer)])
        print("Frozen", n, winner["method"], flush=True)
        plans[str(n)] = dict(**winner, alternative=other)
    days, data = assemble(files)
    for term, report in plans.items():
        n = int(term)
        part = split(days, data, n, 2024, 2026)
        report["test"] = evaluate(days, part, report["rule"], n, "test", log)
        print(n, "test", report["test"], flush=True)
    grid_rules = [(r["alternative"] if r["method"] == "strict" else r)["rule"] for r in plans.values()]
    history = dict(start=days[0], through=days[-1], sessions=len(days),
                   variants=sum(r["variants"] for r in grid_rules),
                   stock_paths=sum(r["stock_paths"] for r in grid_rules))
    summary = dict(version=R.VERSION, history=history, plans=plans)
    add_limits(summary, files, data, limits)
    return summary, log


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trades", type=Path, default=CACHE / "trades.csv")
    parser.add_argument("--limits", type=Path, default=CACHE / "limit-orders.csv")
    args = parser.parse_args()
    report, trades = build(calendar(), args.limits)
    R.STUDY.write_text(json.dumps(report, indent=2, allow_nan=False)+"\n")
    with args.trades.open("w", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["period", "sessions", "signal", "entry_date", "symbol", "open",
                         "stop_pct", "exit_date", "outcome", "net_pct"])
        writer.writerows(trades)
