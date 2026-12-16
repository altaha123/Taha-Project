"""Forward paper review. Join a recorded session to that day's completed NSE cash file."""
import argparse
import csv
import datetime as dt
import json
from pathlib import Path


def review(history, day, bars, costs_bps):
    if not 0 <= costs_bps < 10000:
        raise ValueError("Specify round-trip costs in basis points")
    results = []
    for symbol, bar in bars.items():
        if not bar.open or not bar.high or bar.high < bar.open:
            continue
        rec = history.get(symbol, {})
        if rec.get("isin") and rec["isin"] != bar.isin:
            rec = {}
        alert = rec.get("alert") or {}
        price = alert.get("price")
        move = rec.get("move_at")
        # The first observed quote at +4% is an upper bound on crossing time.
        lead = None
        if move and price:
            lead = round((dt.datetime.fromisoformat(move)-dt.datetime.fromisoformat(alert["at"])).total_seconds()/60, 2)
        mover = bar.high >= bar.open*1.04
        before = bool(price and price < bar.open*1.02 and (not move or lead > 0))
        results.append(dict(
            session=day, symbol=symbol, mover_4pct=mover, alerted_below_2pct=before,
            morning_rank=rec.get("morning_rank"), first_seen=rec.get("seen"), first_rank=rec.get("first_rank"),
            displayed_at=rec.get("shown"), first_quote=rec.get("first"), alert_at=alert.get("at"),
            alert_price=price, minutes_to_observed_4pct=lead, gap=rec.get("gap"),
            turnover_cr=rec.get("turnover"), spread_bps=rec.get("spread_bps"),
            sampled_upside_pct=round((rec["high"]/price-1)*100, 2) if price else None,
            sampled_adverse_pct=round((rec["low"]/price-1)*100, 2) if price else None,
            net_to_close_pct=round((bar.close/price-1)*100-costs_bps/100, 2) if price else None,
            rejections=", ".join(rec.get("rejected", {}))))
    return results


def main():
    import morning
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("session_log", type=Path)
    parser.add_argument("nse_cash_zip", type=Path)
    parser.add_argument("--costs-bps", required=True, type=float)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    day = dt.date.fromisoformat(args.session_log.stem)
    bars = morning.read_day(day, args.nse_cash_zip.read_bytes())
    history = json.loads(args.session_log.read_bytes())
    results = review(history, day, bars, args.costs_bps)
    with args.out.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(results[0]))
        writer.writeheader()
        writer.writerows(results)
    movers = [r for r in results if r["mover_4pct"]]
    print(f"{len(movers)} stocks moved 4% from the open. "
          f"{sum(r['alerted_below_2pct'] for r in movers)} alerted below +2%. "
          f"{sum((r['morning_rank'] or 9999) <= 5 for r in movers)} were in Morning's top five.")


if __name__ == "__main__":
    main()
