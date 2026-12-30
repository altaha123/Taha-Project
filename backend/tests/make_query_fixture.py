"""
Regenerate frontend/tests/fixtures/query.json from the real endpoints.

A handful of made-up companies are put through fundamentals_query's real
arithmetic-free path (run_rows over fixed rows), and the responses the page
will ask for are saved — field list, a few queries, a sort and a bad query's
400 — so a key renamed in fundamentals_query.py or main.py fails the browser
test instead of passing against a stale JSON literal.

    python backend/tests/make_query_fixture.py
"""

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
OUT = HERE.parents[1] / "frontend" / "tests" / "fixtures" / "query.json"

ROWS = [
    {"symbol": "ACME", "name": "Acme Chemicals Ltd", "industry": "Chemicals", "fy": "FY26",
     "price": 812.5, "market_cap": 12500.0, "pe": 24.1, "roce": 28.4, "roe": 21.2,
     "sales_growth_3y": 18.5, "debt_to_equity": 0.12, "sales": 4200.0, "net_profit_ttm": 610.0},
    {"symbol": "BETA", "name": "Beta Pharma Ltd", "industry": "Pharmaceuticals", "fy": "FY26",
     "price": 1420.0, "market_cap": 38000.0, "pe": 31.0, "roce": 22.0, "roe": 17.5,
     "sales_growth_3y": 12.2, "debt_to_equity": 0.3, "sales": 9100.0, "net_profit_ttm": 1150.0},
    {"symbol": "GAMMA", "name": "Gamma & Sons Ltd", "industry": "Textiles", "fy": "FY26",
     "price": 95.2, "market_cap": 640.0, "pe": None, "roce": 9.0, "roe": -3.0,
     "sales_growth_3y": -2.0, "debt_to_equity": 1.4, "sales": 800.0, "net_profit_ttm": -14.0},
    {"symbol": "DELTA", "name": "Delta Infra Ltd", "industry": "Construction", "fy": "FY26",
     "price": None, "market_cap": None, "pe": None, "roce": 26.0, "roe": None,
     "sales_growth_3y": 30.0, "debt_to_equity": None, "sales": 1500.0},
]

# "Makes good money", as its card writes it.
GOOD = "ROE > 12\nROE < 125\nNet profit TTM > 0"
GREAT = GOOD.replace("12\n", "18\n", 1)


def main():
    import conftest  # noqa: F401  (offline stubs for the modules main imports)
    from fastapi.testclient import TestClient
    import fundamentals_query as Q
    import main as app_main

    Q.snapshot = lambda: (ROWS, "2026-09-27T06:00:00+00:00")
    c = TestClient(app_main.app)
    out = {"fields": c.get("/fundamentals/query/fields").json(), "queries": {}}
    asks = [
        {"q": "ROCE > 20\nDebt to equity < 0.5\nMarket cap > 1000"},
        {"q": "ROCE > 20"},
        {"q": "ROCE > 20", "sort": "roe", "order": "desc"},
        {"q": "ROCE > 20", "sort": "roe", "order": "asc"},
        {"q": "ROEE > 15"},
        {"q": "ROE > 100"},
        # What the finder's cards write (frontend/query.js, WISHES), alone and
        # together, and each step on the way, which the bars ask for.
        {"q": "ROE > 12"},
        {"q": GOOD},
        {"q": GREAT},
        {"q": GREAT + "\nDebt to equity < 0.5"},
        {"q": GOOD + "\nDebt to equity < 0.5"},
        {"q": "Debt to equity < 0.5"},
        {"q": "Debt to equity < 0.1"},
        {"q": "Debt to equity < 0.1\n" + GREAT},
    ]
    for a in asks:
        params = {"q": a["q"], "limit": "50", "offset": "0"}
        if a.get("sort"):
            params.update(sort=a["sort"], order=a["order"])
        r = c.get("/fundamentals/query", params=params)
        key = "%s|%s|%s" % (a["q"], a.get("sort", ""), a.get("order", ""))
        out["queries"][key] = {"status": r.status_code, "body": r.json()}
    out["ai"] = ai_fixture(c)
    OUT.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print("wrote", OUT)
    chart = chart_fixture(c, out["fields"])
    CHART_OUT.write_text(json.dumps(chart, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print("wrote", CHART_OUT)


CHART_OUT = OUT.with_name("query-chart.json")
SCAN_DAY = "2026-12-04"          # a Friday, so the week is complete


def chart_fixture(c, fields):
    """
    The price side of the screener (technicals.py), for
    frontend/tests/query-chart-browser.cjs. Four charts built to a known
    shape are read by the real technicals.read, banked among thirty others so
    the relative strength rank is a real rank, merged onto the companies by
    the real add_technicals and asked for through the real endpoint. The
    record under the results is the committed backend/pattern_stats.json.

      ACME   a cup and handle that closed through its trigger two sessions ago
      BETA   a steady climb: above its averages, nothing breaking
      GAMMA  a new 52-week high two sessions ago
      DELTA  not read by the scan at all
    """
    import tempfile
    import numpy as np
    import pandas as pd
    from conftest import ohlcv, ramp, arc
    import fundamentals_query as Q
    import technicals as T

    end = pd.Timestamp(SCAN_DAY)

    def seeded(closes, seed=7):
        rng = np.random.default_rng(seed)
        closes = np.asarray(closes, dtype=float)
        return ohlcv(closes * (1 + rng.normal(0, 0.004, len(closes))), end=end,
                     volume=rng.integers(800_000, 1_200_000, len(closes)).astype(float))

    cup = ramp(80, 100, 60) + arc(100, 74, 70) + ramp(100, 92, 12) + ramp(92, 96, 4)
    read = lambda df: T.read(df, today="2026-12-07")
    tech = {"ACME": read(seeded(cup + [97, 98, 104, 105, 106])),
            "BETA": read(ohlcv(ramp(100, 200, 300), end=end)),
            "GAMMA": read(ohlcv(ramp(100, 140, 200) + ramp(140, 120, 60) + ramp(120, 139, 37)
                                + [141, 142, 143], end=end))}
    for i in range(30):
        tech["FILL%02d" % i] = read(ohlcv(ramp(100, 70 + 4 * i, 300), end=end))
    T.STORE = str(Path(tempfile.mkdtemp()) / "technicals.json")
    T._mem.update(mtime=None, data=None)
    T.bank(tech)
    rows = Q.add_technicals([dict(r) for r in ROWS])
    Q.snapshot = lambda: (rows, "2026-12-04T13:00:00+00:00")

    out = {"fields": fields, "queries": {}}
    asks = [
        'Breakout contains "52-week high"',
        'Breakout contains "broke up"',
        "Price vs DMA 200 > 0",
        'Price vs DMA 200 > 0\nBreakout contains "52-week high"',
        "Relative strength rank > 80\nPrice vs DMA 200 > 0\nPrice vs DMA 50 > 0\nDMA 50 > DMA 200",
        "Relative strength rank > 80",
        'Chart pattern contains "from trigger"\nDistance to trigger < 5',
        'Chart pattern contains "from trigger"',
        GOOD,
    ]
    for q in asks:
        r = c.get("/fundamentals/query", params={"q": q, "limit": "50", "offset": "0"})
        out["queries"]["%s||" % q] = {"status": r.status_code, "body": r.json()}
    return out


AI_KEY = "fixture-admin-key"


def ai_fixture(c):
    """
    Ask AI's answers, from the real routes and the real ask(), with only the
    model scripted. The counts and the "does not run" verdict on each card are
    therefore the screener's own, exactly as the page will receive them.
    """
    import os
    from types import SimpleNamespace
    import query_assistant as A

    os.environ["ADMIN_KEY"] = AI_KEY
    os.environ["ANTHROPIC_API_KEY"] = "sk-fixture-never-sent"
    A._rows = lambda: (ROWS, "2026-09-27T06:00:00+00:00")
    usage = SimpleNamespace(input_tokens=1, output_tokens=1,
                            cache_read_input_tokens=0, cache_creation_input_tokens=0)

    def turn(blocks, stop):
        return SimpleNamespace(content=blocks, stop_reason=stop, model=A.MODEL, usage=usage)

    def final(obj):
        return turn([SimpleNamespace(type="text", text=json.dumps(obj))], "end_turn")

    script = [
        turn([SimpleNamespace(type="tool_use", id="tu_1", name="check_query",
                              input={"query": "ROCE > 20"})], "tool_use"),
        final({
            "reply": ("Three companies earn more than 20% on the capital they use.\n\n"
                      "- `ROCE` is operating profit over capital employed\n"
                      "- **Debt to equity** under 0.5 keeps borrowing light\n\n"
                      "Markup stays text: <img src=x onerror=alert(1)>"),
            "queries": [
                {"title": "High return on capital", "query": "ROCE > 20",
                 "explanation": "Every company earning more than 20% on capital employed."},
                {"title": "A typo, to show the check", "query": "ROEE > 15",
                 "explanation": "Written with a misspelt field."},
            ],
            "follow_ups": ["Make it stricter on debt"],
        }),
        final({"reply": "Add `Debt to equity < 0.3` as a second line.",
               "queries": [], "follow_ups": []}),
    ]

    class Scripted:
        beta = SimpleNamespace(messages=SimpleNamespace(create=lambda **kw: script.pop(0)))

    A._client = lambda: Scripted()
    A._asked.clear()
    h = {"X-Admin-Key": AI_KEY}
    first = [{"role": "user", "content": "Companies with a high return on capital"}]
    one = c.post("/admin/query/ai", headers=h, json={"messages": first, "query": "", "error": ""})
    second = first + [{"role": "assistant", "content": "..."},
                      {"role": "user", "content": "Make it stricter on debt"}]
    two = c.post("/admin/query/ai", headers=h, json={"messages": second, "query": "", "error": ""})
    return {
        "key": AI_KEY,
        "status": c.get("/admin/query/ai", headers=h).json(),
        "answers": [one.json(), two.json()],
        "refused": c.get("/admin/query/ai", headers={"X-Admin-Key": "wrong"}).json(),
    }


if __name__ == "__main__":
    main()
