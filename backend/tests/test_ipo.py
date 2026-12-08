"""
The IPO desk (ipo.py, ipo_routes.py).

Nothing here reaches the exchange. The one fixture is NSE's own ipo-detail
answer for a mainboard issue on its last day of bidding, trimmed of the parts
the page does not read.
"""
import datetime as dt
import json
import os

import pytest

import ipo

HERE = os.path.dirname(os.path.abspath(__file__))
IST = ipo.IST


def at(day, hour=12, minute=0):
    y, m, d = (int(x) for x in day.split("-"))
    return dt.datetime(y, m, d, hour, minute, tzinfo=IST)


@pytest.fixture()
def detail():
    with open(os.path.join(HERE, "fixtures", "ipo_detail_integris.json"), encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture()
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(ipo, "DB_PATH", str(tmp_path / "ipo.db"))
    monkeypatch.setattr(ipo, "_db_ready", False)
    return ipo


# ── reading what the exchange writes ───────────────────────────────────────

def test_numbers_as_the_exchange_writes_them():
    assert ipo.num("1,82,66,285") == 18266285
    assert ipo.num("1.3044572E7") == 13044572
    assert ipo.num("-") is None
    assert ipo.num("") is None
    assert ipo.num(None) is None
    assert ipo.num(float("nan")) is None


def test_dates_in_both_cases():
    assert ipo.parse_day("04-Dec-2026") == "2026-12-04"
    assert ipo.parse_day("07-DEC-2026") == "2026-12-07"
    assert ipo.parse_day("-") is None
    assert ipo.parse_day("31-Feb-2026") is None


def test_price_band():
    assert ipo.parse_band("Rs 450 to Rs.473") == (450.0, 473.0)
    assert ipo.parse_band("Rs. 450 to Rs. 473 per Equity Share") == (450.0, 473.0)
    assert ipo.parse_band("Rs.81") == (81.0, 81.0)
    assert ipo.parse_band("-") == (None, None)


def test_board_and_equity_filter():
    assert ipo.board_of("SME") == "sme"
    assert ipo.board_of("EQ") == "main"
    assert ipo.is_equity({"series": "EQ", "symbol": "X"})
    assert not ipo.is_equity({"securityType": "Debt", "symbol": "X"})


def test_issue_size_splits_fresh_money_from_shares_being_sold():
    text = ("Initial Public offer comprising of Fresh issue aggregating up to Rs. 6,000 million and "
            "Offer for Sale of up to 1,08,37,266 Equity Shares")
    size = ipo.parse_issue_size(text, 473.0)
    assert size["fresh_cr"] == 600.0
    assert size["ofs_shares"] == 10837266
    assert size["ofs_cr"] == pytest.approx(512.6, abs=0.1)
    assert size["total_cr"] == pytest.approx(1112.6, abs=0.1)
    assert size["ofs_pct"] == pytest.approx(46.1, abs=0.1)


def test_issue_size_that_cannot_be_read_says_nothing():
    size = ipo.parse_issue_size("", 100.0)
    assert size["total_cr"] is None and size["ofs_pct"] is None


def test_info_from_the_detail_page(detail):
    info = ipo.parse_info(detail)
    assert info["name"] == "Integris Medtech Limited"
    assert (info["open"], info["close"]) == ("2026-12-04", "2026-12-08")
    assert (info["band_low"], info["band_high"]) == (450.0, 473.0)
    assert info["lot"] == 31
    assert info["face_value"] == 1.0
    assert info["retail_max"] == 200000
    assert info["discount"] is None
    assert info["registrar"] == "KFin Technologies Limited"
    assert "Axis Capital Limited" in info["managers"]
    assert info["links"]["rhp"].endswith("RHP_INTEGRIS.zip")
    assert info["size"]["ofs_pct"] == pytest.approx(46.1, abs=0.1)


def test_info_from_an_empty_answer_is_all_blanks():
    info = ipo.parse_info({})
    assert info["name"] is None and info["lot"] is None and info["links"]["rhp"] is None


def test_bids_by_category_use_both_exchanges(detail):
    subs = ipo.parse_bids(detail)
    by = {c["key"]: c for c in subs["cats"]}
    assert subs["book"] == "NSE and BSE together"
    assert subs["asof"].startswith("2026-12-08T16:09")
    assert by["qib"]["times"] == pytest.approx(1.53, abs=0.01)
    assert by["qib"]["offered"] == 7001924
    assert {"qib", "nii", "retail", "total"} <= set(by)
    assert subs["total"] == by["total"]["times"]
    # The sub-rows (foreign funds, mutual funds …) are not categories of their own.
    assert len(subs["cats"]) <= 8


def test_bids_when_nothing_has_been_published():
    assert ipo.parse_bids({}) is None


def test_demand_at_each_price(detail):
    d = ipo.parse_demand(detail)
    prices = [p["price"] for p in d["points"]]
    assert prices == sorted(prices) and prices[0] == 450 and prices[-1] == 473
    assert d["total"] == 24565485
    assert d["cutoff"] == 3656109
    # Nearly every bid is at the top of the band, as it is in most issues.
    assert d["at_top_pct"] > 99
    assert 0 < d["cutoff_pct"] < 100


def test_demand_absent():
    assert ipo.parse_demand({}) is None


# ── where an issue stands ──────────────────────────────────────────────────

def test_stage_through_an_issues_life():
    o, c = "2026-12-04", "2026-12-08"
    assert ipo.stage_of(o, c, None, at("2026-12-03")) == "upcoming"
    assert ipo.stage_of(o, c, None, at("2026-12-04", 9, 30)) == "upcoming"
    assert ipo.stage_of(o, c, None, at("2026-12-04", 10, 0)) == "open"
    assert ipo.stage_of(o, c, None, at("2026-12-08", 16, 59)) == "open"
    assert ipo.stage_of(o, c, None, at("2026-12-08", 17, 0)) == "closed"
    assert ipo.stage_of(o, c, None, at("2026-12-09")) == "closed"
    assert ipo.stage_of(o, c, "2026-12-11", at("2026-12-10")) == "closed"
    assert ipo.stage_of(o, c, "2026-12-11", at("2026-12-11", 9, 0)) == "listed"


def test_working_days_skip_the_weekend():
    # 2026-12-11 is a Friday.
    assert ipo.add_working_days("2026-12-11", 1) == "2026-12-14"
    assert ipo.add_working_days("2026-12-08", 3) == "2026-12-11"
    assert ipo.add_working_days("not a day", 1) is None


def test_timeline_marks_what_is_only_expected():
    steps = ipo.timeline("2026-12-04", "2026-12-08", None, at("2026-12-08"))
    by = {s["key"]: s for s in steps}
    assert [s["key"] for s in steps] == ["open", "close", "allot", "credit", "list"]
    assert by["open"]["done"] and not by["open"]["expected"]
    assert by["close"]["today"] and not by["close"]["done"]
    assert by["allot"]["date"] == "2026-12-09" and by["allot"]["expected"]
    assert by["list"]["date"] == "2026-12-11" and by["list"]["expected"]


def test_timeline_uses_the_real_listing_day_once_known():
    steps = ipo.timeline("2026-12-01", "2026-12-03", "2026-12-08", at("2026-12-09"))
    last = steps[-1]
    assert last["date"] == "2026-12-08" and not last["expected"] and last["done"]


def test_bidding_hours():
    assert ipo.bidding_now(at("2026-12-08", 11, 0))
    assert not ipo.bidding_now(at("2026-12-08", 9, 0))
    assert not ipo.bidding_now(at("2026-12-12", 11, 0))      # a Saturday


# ── the grey-market store ──────────────────────────────────────────────────

def test_a_quote_is_stored_and_read_back(store):
    row = store.gmp_add("integris", 42, source="Desk", note="morning", at="2026-12-07T10:00:00+05:30")
    assert row["symbol"] == "INTEGRIS" and row["gmp"] == 42.0
    store.gmp_add("INTEGRIS", 55, at="2026-12-08T10:00:00+05:30")
    hist = store.gmp_history("INTEGRIS")
    assert [h["gmp"] for h in hist] == [42.0, 55.0]
    assert store.gmp_latest_many(["INTEGRIS", "NOBODY"]) == {"INTEGRIS": hist}


def test_a_quote_that_is_not_a_number_is_refused(store):
    assert store.gmp_add("INTEGRIS", "lots") is None
    assert store.gmp_add("", 10) is None
    assert store.gmp_add("INTEGRIS", 10 ** 9) is None
    assert store.gmp_history("INTEGRIS") == []


def test_a_quote_can_be_removed(store):
    row = store.gmp_add("ACOL", 12)
    assert store.gmp_delete(row["id"]) is True
    assert store.gmp_delete(row["id"]) is False
    assert store.gmp_delete("x") is False
    assert store.gmp_history("ACOL") == []


def test_gmp_view_works_out_what_the_quote_implies():
    hist = [{"at": "2026-12-06T10:00:00+05:30", "gmp": 30.0, "source": "a", "note": ""},
            {"at": "2026-12-07T10:00:00+05:30", "gmp": 45.0, "source": "a", "note": ""},
            {"at": "2026-12-08T10:00:00+05:30", "gmp": 40.0, "source": "b", "note": "soft"}]
    v = ipo.gmp_view(hist, upper=400.0, lot=30, now=at("2026-12-08", 12))
    assert v["value"] == 40.0 and v["trend"] == "down" and v["change"] == -5.0
    assert v["since_first"] == 10.0
    assert v["pct"] == 10.0 and v["implied"] == 440.0 and v["lot_gain"] == 1200.0
    assert v["age_hours"] == 2.0 and v["stale"] is False
    assert len(v["points"]) == 3


def test_gmp_view_flags_an_old_quote_and_handles_none():
    hist = [{"at": "2026-12-01T10:00:00+05:30", "gmp": -8.0}]
    v = ipo.gmp_view(hist, upper=100.0, lot=10, now=at("2026-12-08"))
    assert v["stale"] is True and v["trend"] == "flat" and v["change"] is None
    assert v["implied"] == 92.0 and v["lot_gain"] == -80.0
    assert ipo.gmp_view([], 100.0, 10) is None


def test_feed_as_csv_and_as_json():
    rows = ipo.parse_feed("Symbol,GMP,Source\nINTEGRIS,42,Sheet\nacol, 7.5 ,\n,3,\nBAD,abc,\n")
    assert [(r["symbol"], r["gmp"]) for r in rows] == [("INTEGRIS", 42.0), ("ACOL", 7.5)]
    rows = ipo.parse_feed(json.dumps([{"symbol": "TMCINDIA", "gmp": "-4", "note": "weak"}]))
    assert rows[0]["symbol"] == "TMCINDIA" and rows[0]["gmp"] == -4.0 and rows[0]["note"] == "weak"
    assert ipo.parse_feed("<html>not a feed</html>") == []
    assert ipo.parse_feed("") == []


def test_feed_only_records_a_change(store):
    rows = [{"symbol": "INTEGRIS", "gmp": 42.0, "source": "Sheet", "note": ""}]
    assert store.feed_apply(rows) == 1
    assert store.feed_apply(rows) == 0                       # the same figure again
    assert store.feed_apply([{"symbol": "INTEGRIS", "gmp": 44.0, "source": "Sheet", "note": ""}]) == 1
    assert [h["gmp"] for h in store.gmp_history("INTEGRIS")] == [42.0, 44.0]


def test_feed_ignores_symbols_that_are_not_on_the_desk(store):
    rows = ipo.parse_feed("symbol,gmp\nINTEGRIS,42\nRELIANCE,9\n")
    assert store.feed_apply(rows, known={"INTEGRIS"}) == 1
    assert store.gmp_history("RELIANCE") == []


# ── the arithmetic ─────────────────────────────────────────────────────────

FIN = {
    "unit": "million", "to_crore": 0.1,
    "periods": [{"end": "2026-06-30", "label": "Jun 2026", "annual": False},
                {"end": "2025-06-30", "label": "Jun 2025", "annual": False},
                {"end": "2026-03-31", "label": "FY26", "annual": True},
                {"end": "2025-03-31", "label": "FY25", "annual": True},
                {"end": "2024-03-31", "label": "FY24", "annual": True}],
    "rows": {
        "revenue": [7342.31, 4853.0, 25786.0, 19024.66, 15533.82],
        "pat": [438.98, 2675.7, 2916.48, 706.84, -48.84],
        "equity": [23405.34, 15900.0, 23084.58, 13213.24, 15721.38],
        "cfo": [734.08, 500.0, 2324.53, 1555.43, 972.55],
        "eps_diluted": [3.81, 2.2, 27.03, 5.73, -1.38],
        "borrowings": [8311.38, None, 8100.0, 9000.0, 9500.0],
    },
    "pages": {"revenue": 87},
}


def test_metrics_from_three_years_of_restated_figures():
    m = ipo.metrics(FIN, "Integris Medtech Limited")
    assert [y["label"] for y in m["years"]] == ["FY26", "FY25", "FY24"]
    assert m["years"][0]["revenue"] == pytest.approx(2578.6)
    assert m["revenue_growth"] == pytest.approx(35.5, abs=0.1)
    assert m["revenue_cagr"] == pytest.approx(28.8, abs=0.1)
    assert m["margin"] == pytest.approx(11.3, abs=0.1)
    assert m["loss_years"] == ["FY24"]
    assert m["debt_equity"] == pytest.approx(0.36, abs=0.01)
    assert m["cfo_latest_positive"] is True
    assert m["lender"] is False
    assert m["stub"]["label"] == "Jun 2026"
    assert m["stub"]["revenue_growth"] == pytest.approx(51.3, abs=0.1)


def test_metrics_know_a_lender_by_its_name_and_its_borrowing():
    # A lender borrows to lend, so its debt is not read as a weakness. The
    # name alone is not enough: a "Capital Goods" maker with little debt is
    # an ordinary company.
    heavy = dict(FIN, rows=dict(FIN["rows"], borrowings=[90000.0, None, 85000.0, 70000.0, 60000.0],
                               assets=[120000.0, None, 110000.0, 90000.0, 80000.0]))
    assert ipo.metrics(heavy, "Veritas Finance Limited")["lender"] is True
    assert ipo.metrics(FIN, "Veritas Finance Limited")["lender"] is False
    assert ipo.metrics(heavy, "Integris Medtech Limited")["lender"] is False


def test_metrics_without_financials():
    assert ipo.metrics(None, "X") is None
    assert ipo.metrics({"rows": {}, "periods": []}, "X") is None


def _rhp(**over):
    base = {"ok": True, "state": "ok", "financials": FIN,
            "shares_before": {"shares": 108338049, "page": 82},
            "peer_pe": {"high": 51.55, "low": 36.06, "avg": 43.81, "page": 166},
            "risks": {"count": 99, "internal": 76, "external": 23, "top": [], "all": [],
                      "flags": [{"key": "losses", "label": "Has made losses", "count": 3,
                                 "serious": True, "first": 1, "risks": [1, 24, 62]},
                                {"key": "customers", "label": "Depends on a few customers", "count": 1,
                                 "serious": True, "first": 21, "risks": [21]}]}}
    base.update(over)
    return base


def _issue(**over):
    base = {"symbol": "INTEGRIS", "name": "Integris Medtech Limited", "board": "main",
            "band_low": 450.0, "band_high": 473.0, "issue_price": None, "stage": "open", "times": 1.92}
    base.update(over)
    return base


def test_valuation_counts_the_new_shares(detail):
    info = ipo.parse_info(detail)
    m = ipo.metrics(FIN, "Integris Medtech Limited")
    val = ipo.valuation(_issue(), info, _rhp(), m)
    assert val["at"] == 473.0
    assert val["shares_after"] == 108338049 + 12684989
    assert val["market_cap"] == pytest.approx(5724, abs=2)
    assert val["pe"] == pytest.approx(19.6, abs=0.1)
    assert val["peer_pe"]["avg"] == 43.81
    assert val["loss_making"] is False


def test_checks_and_score_for_a_read_prospectus(detail):
    info = ipo.parse_info(detail)
    subs = ipo.parse_bids(detail)
    m = ipo.metrics(FIN, "Integris Medtech Limited")
    val = ipo.valuation(_issue(), info, _rhp(), m)
    items = ipo.checks(_issue(), info, subs, None, _rhp(), m, val)
    by = {c["key"]: c for c in items}
    assert by["growth"]["tone"] == "good"
    assert by["debt"]["tone"] == "good"
    assert by["price"]["tone"] == "good"
    assert by["ofs"]["tone"] == "mixed"
    assert by["profit"]["tone"] == "mixed"               # profitable, with a loss year behind it
    # Only what is near the top of the risk factors counts as a warning sign.
    assert by["risks"]["value"] == "1 found"
    assert "gmp" not in by
    for c in items:
        assert c["tone"] in ("good", "mixed", "bad", "unknown")
        assert c["note"] and c["label"] and c["group"]
    s = ipo.score(items)
    assert s["band"] in ("for", "mixed")
    assert 0 <= s["value"] <= 100
    assert s["good"] + s["mixed"] + s["bad"] == s["read"]
    assert s["coverage"] == 100 and s["missing"] == []


def test_a_grey_market_quote_adds_a_check_but_never_carries_the_score():
    gmp = ipo.gmp_view([{"at": "2026-12-08T10:00:00+05:30", "gmp": 90.0}], 473.0, 31, at("2026-12-08"))
    m = ipo.metrics(FIN, "Integris Medtech Limited")
    items = ipo.checks(_issue(), {"size": {}}, None, gmp, _rhp(), m, {})
    g = next(c for c in items if c["key"] == "gmp")
    assert g["tone"] == "good"
    assert g["weight"] <= 1
    assert g["source"] != "NSE"


def test_score_is_thin_when_little_was_read():
    items = ipo.checks(_issue(times=None), {"size": {}}, None, None,
                       {"state": "none"}, None, {})
    s = ipo.score(items)
    assert s["band"] == "thin" and s["value"] is None
    assert "growth" in s["missing"] and s["coverage"] < 50


def test_demand_alone_is_not_a_score():
    # An issue bid for 140 times over is still unread until its prospectus is.
    def c(key, tone, weight):
        return {"key": key, "tone": tone, "weight": weight}
    s = ipo.score([c("demand", "good", 3), c("qib", "good", 2), c("retail", "good", 1)])
    assert s["value"] is None and s["band"] == "thin"
    assert s["good"] == 3 and s["coverage"] < 50


def test_score_weights():
    def c(key, tone, weight):
        return {"key": key, "tone": tone, "weight": weight}
    s = ipo.score([c("demand", "good", 3), c("growth", "bad", 2), c("debt", "mixed", 2), c("x", "unknown", 2),
                   c("profit", "unknown", 0), c("cash", "unknown", 0)])
    assert s["value"] == round(100 * (3 + 1) / 7)
    assert (s["good"], s["mixed"], s["bad"], s["read"]) == (1, 1, 1, 3)
    bad = [c(k, "bad", 2) for k in ("demand", "growth", "debt", "profit", "cash", "price")]
    assert ipo.score(bad)["band"] == "against"


def test_no_check_tells_the_reader_what_to_do(detail):
    # The page weighs evidence. It does not say apply, subscribe, avoid or buy.
    info = ipo.parse_info(detail)
    m = ipo.metrics(FIN, "Integris Medtech Limited")
    val = ipo.valuation(_issue(), info, _rhp(), m)
    items = ipo.checks(_issue(), info, ipo.parse_bids(detail), None, _rhp(), m, val)
    text = " ".join(c["note"] + " " + c["label"] + " " + c["value"] for c in items).lower()
    text += " " + " ".join(ipo.score(items)["label"].lower() for _ in [0])
    for word in ("should apply", "subscribe", "avoid", "buy ", "must apply", "recommend"):
        assert word not in text


# ── the lists ──────────────────────────────────────────────────────────────

def test_a_row_from_each_list_becomes_the_same_shape():
    now = at("2026-12-08")
    cur = ipo.issue_from_row({"companyName": "Integris Medtech Limited", "issueEndDate": "08-Dec-2026",
                              "issuePrice": "Rs 450 to Rs.473", "issueSize": "13044572",
                              "issueStartDate": "04-Dec-2026", "issueType": "Offer for Sale + Fresh Issue",
                              "series": "EQ", "status": "Active", "symbol": "INTEGRIS",
                              "noOfTime": "1.40", "noOfTotalMeantcons": "1.8821003862756096"}, "open", now)
    assert cur["stage"] == "open" and cur["times"] == 1.88 and cur["board"] == "main"
    assert cur["size_cr"] == pytest.approx(617, abs=1)
    assert cur["listing_expected"] == "2026-12-11"
    past = ipo.issue_from_row({"company": "Matangi Limited", "ipoEndDate": "03-DEC-2026",
                               "ipoStartDate": "01-DEC-2026", "issuePrice": "172", "listingDate": "08-DEC-2026",
                               "priceRange": "Rs 163 to Rs.172", "securityType": "Equity",
                               "symbol": "MATANGI"}, "past", now)
    assert past["stage"] == "listed" and past["issue_price"] == 172.0 and past["listing"] == "2026-12-08"
    assert past["name"] == "Matangi Limited"
    assert set(cur) == set(past)


def test_a_row_without_a_symbol_is_dropped():
    assert ipo.issue_from_row({"companyName": "Nobody"}, "open", at("2026-12-08")) is None


# ── the routes ─────────────────────────────────────────────────────────────

@pytest.fixture()
def client(store, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    import ipo_routes

    issues = [_issue(open="2026-12-04", close="2026-12-08", listing=None, series="EQ")]

    def fake_board(warm=True):
        return {"available": True, "issues": issues, "counts": {"open": 1}, "nan": float("nan")}

    def fake_detail(symbol, _issues=None):
        if ipo.clean_symbol(symbol) != "INTEGRIS":
            return None
        return {"symbol": "INTEGRIS", "issue": issues[0], "score": {"value": 66}}

    monkeypatch.setattr(ipo, "board", fake_board)
    monkeypatch.setattr(ipo, "detail", fake_detail)
    monkeypatch.setattr(ipo, "lists", lambda now=None: (issues, {"open": True}))
    monkeypatch.setenv("ADMIN_KEY", "s3cret")
    app = FastAPI()
    app.include_router(ipo_routes.router)
    return TestClient(app)


def test_board_route_answers_plain_json(client):
    body = client.get("/ipo").json()
    assert body["available"] is True and body["issues"][0]["symbol"] == "INTEGRIS"
    assert body["nan"] is None


def test_detail_route_and_unknown_symbol(client):
    assert client.get("/ipo/integris").json()["symbol"] == "INTEGRIS"
    assert client.get("/ipo/NOSUCH").status_code == 404


def test_recording_a_quote_needs_the_admin_key(client):
    body = {"symbol": "INTEGRIS", "gmp": 42, "source": "Desk"}
    assert client.post("/ipo/gmp", json=body).status_code == 401
    assert client.post("/ipo/gmp", json=body, headers={"X-Admin-Key": "wrong"}).status_code == 401
    r = client.post("/ipo/gmp", json=body, headers={"X-Admin-Key": "s3cret"})
    assert r.status_code == 200
    saved = r.json()
    assert saved["ok"] is True
    assert [h["gmp"] for h in ipo.gmp_history("INTEGRIS")] == [42.0]


def test_a_quote_far_outside_the_band_is_refused(client):
    h = {"X-Admin-Key": "s3cret"}
    assert client.post("/ipo/gmp", json={"symbol": "INTEGRIS", "gmp": 99999}, headers=h).status_code == 400
    assert client.post("/ipo/gmp", json={"symbol": "INTEGRIS", "gmp": -900}, headers=h).status_code == 400
    assert client.post("/ipo/gmp", json={"symbol": "NOSUCH", "gmp": 5}, headers=h).status_code == 404
    assert client.post("/ipo/gmp", json={"symbol": "INTEGRIS"}, headers=h).status_code == 400
    assert ipo.gmp_history("INTEGRIS") == []


def test_removing_a_quote_needs_the_admin_key(client):
    row = ipo.gmp_add("INTEGRIS", 42)
    assert client.post("/ipo/gmp/delete", json={"id": row["id"]}).status_code == 401
    r = client.post("/ipo/gmp/delete", json={"id": row["id"]}, headers={"X-Admin-Key": "s3cret"})
    assert r.status_code == 200 and r.json()["ok"] is True
    assert ipo.gmp_history("INTEGRIS") == []


def test_admin_routes_are_shut_when_no_key_is_configured(client, monkeypatch):
    monkeypatch.delenv("ADMIN_KEY")
    r = client.post("/ipo/gmp", json={"symbol": "INTEGRIS", "gmp": 1}, headers={"X-Admin-Key": ""})
    assert r.status_code == 401
    assert client.post("/ipo/refresh", json={}, headers={"X-Admin-Key": ""}).status_code == 401
