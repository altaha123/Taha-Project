"""A backward stress test on an earlier market, never a forward validation."""
import argparse
import datetime as dt
import json

import beta_study as lab
import beta

START, END = dt.date(2011, 10, 3), dt.date(2016, 12, 30)
CALENDAR = "0f46d048aaf693d0e0fa93c0ee756d3aeca82a0762020354cf5eeb8d93942487"


def stress():
    frame, _, sessions = lab.replay(START, END, CALENDAR)
    model = beta.model()
    picks = lab.select(frame, beta.scores(beta.predict(frame, model), model["rule"]))
    decline = picks[picks.market_pct <= beta.DECLINE]
    return dict(files=len(sessions), first=sessions[0], last=sessions[-1],
                version=beta.VERSION, rule=model["rule"], decline_pct=beta.DECLINE, overall=lab.metrics(picks),
                **lab.diagnostics(frame, picks),
                by_year={y: lab.metrics(g) for y, g in decline.groupby(decline.date.str[:4])})


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args()
    if args.fetch:
        lab.fetch(START, END)
    else:
        report = json.dumps(stress(), indent=2, allow_nan=False)
        print(report)
        (beta.MODEL.with_name("beta_stress.json")).write_text(report + "\n", encoding="utf-8")
