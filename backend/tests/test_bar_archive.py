"""
Each session's 1-minute bars for the alert universe, kept in R2 (bar_archive.py).

The bars are only kept by the source for thirty days, so a day this archive
gets wrong is a day lost for good. The ways it could go wrong quietly: a
session stored with most of its stocks missing because Dhan was refusing; a
refusal written off as a holiday, so the day is never asked for again; today
stored at noon as if it were the whole day; a slice that runs out of time and
starts the four hundred requests over, for ever. Each is tested here against a
fake Dhan and a fake bucket. Nothing here touches the network.
"""
import datetime as dt
import gzip
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import bar_archive as A  # noqa: E402

IST = A.IST
MON = dt.date(2026, 12, 7)             # a Monday
EVENING = dt.datetime(2026, 12, 7, 17, 40, tzinfo=IST)
UNIVERSE = ["RELIANCE", "TCS", "INFY", "HDFCBANK", "ITC", "SBIN", "LT", "M&M"]


def stamp(day, minute):
    """Epoch seconds of the bar that starts `minute` after 09:15 IST on `day`."""
    return (day - A.EPOCH).days * 86400 + (A.OPEN_MIN + minute) * 60 - A.IST_OFFSET


def reply(days, upto=A.BARS, price=100.0):
    """A Dhan reply holding every minute of each of `days`, to `upto`."""
    d = {k: [] for k in ("timestamp", "open", "high", "low", "close", "volume")}
    for day in days:
        for m in range(upto):
            p = price + m * 0.05
            d["timestamp"].append(stamp(day, m))
            d["open"].append(p)
            d["high"].append(p + 0.5)
            d["low"].append(p - 0.5)
            d["close"].append(p + 0.1)
            d["volume"].append(1000 + m)
    return d


class FakeDhan:
    """
    Weekdays trade unless listed in `holidays`. `refuse` maps a symbol to how
    many times it is refused before it is served ("*" for every symbol);
    `nothing` lists symbols Dhan has no bars for; `upto` cuts today short.
    """
    def __init__(self, holidays=(), refuse=None, nothing=(), upto=None, today=MON):
        self.holidays, self.refuse = set(holidays), dict(refuse or {})
        self.nothing, self.upto, self.today = set(nothing), upto, today
        self.calls = []

    def __call__(self, symbol, first, last):
        self.calls.append((symbol, first, last))
        for who in (symbol, "*"):
            if self.refuse.get(who, 0) > 0:
                self.refuse[who] -= 1
                return "refused", "HTTP 429 slow down"
        if symbol in self.nothing:
            return "empty", "HTTP 400 DH-907 no data present"
        days, day = [], first
        while day <= last:
            if day.weekday() < 5 and day not in self.holidays and day <= self.today:
                days.append(day)
            day += dt.timedelta(days=1)
        if not days:
            return "empty", "no candles in the range"
        d = reply(days)
        if self.upto is not None and self.today in days:
            d = reply([x for x in days if x != self.today])
            for k, v in reply([self.today], upto=self.upto).items():
                d[k] += v
        return "ok", d

    def asked(self, symbol):
        return [c for c in self.calls if c[0] == symbol]


class FakeBucket:
    def __init__(self, fail=()):
        self.objects, self.fail = {}, set(fail)

    def put_bytes(self, key, body, content_type=None):
        if key in self.fail:
            raise RuntimeError("R2 PUT %s: HTTP 503" % key)
        self.objects[key] = body

    def get(self, key):
        return self.objects.get(key)

    def list_objects(self, prefix):
        return [(k, len(v)) for k, v in self.objects.items() if k.startswith(prefix)]

    def manifest(self):
        return json.loads(self.objects[A.MANIFEST_KEY])


@pytest.fixture(autouse=True)
def fresh():
    """The pass in progress and the days set aside are the module's own
    memory between slices: each test starts with none."""
    A._job["v"] = None
    A._skip.update({"day": None, "waiting": set(), "failed": set()})
    yield
    A._job["v"] = None


def run(bucket, dhan, now=EVENING, **kw):
    kw.setdefault("universe", UNIVERSE)
    kw.setdefault("is_session", lambda d: d.weekday() < 5)
    return A.run(client=bucket, fetch=dhan, now=now, sleep=lambda s: None, **kw)


def stored_days(bucket):
    return sorted(A.day_of(k) for k in bucket.objects if A.day_of(k))


# --- Names --------------------------------------------------------------------

def test_a_key_names_the_day_and_reads_back():
    assert A.key(MON) == "bars1m/2026/20261207.csv.gz"
    assert A.day_of(A.key(MON)) == MON
    assert A.day_of(A.MANIFEST_KEY) is None
    assert A.day_of("daily/2026-12-07/x.gz") is None


# --- One reply ----------------------------------------------------------------

def test_a_reply_is_sorted_into_sessions_by_the_exchange_clock():
    fri = MON - dt.timedelta(days=3)
    rows = A.split(reply([fri, MON]))
    assert set(rows) == {fri, MON}
    assert len(rows[MON]) == 375
    assert rows[MON][0][0] == 0 and rows[MON][-1][0] == 374      # 09:15 .. 15:29


def test_candles_outside_the_session_or_without_a_price_are_dropped():
    d = reply([MON], upto=3)
    d["timestamp"] += [stamp(MON, -15), stamp(MON, 375), stamp(MON, 10), stamp(MON, 11)]
    d["open"] += [1.0, 1.0, None, 5.0]
    d["high"] += [1.0, 1.0, 2.0, 5.0]
    d["low"] += [1.0, 1.0, 2.0, 5.0]
    d["close"] += [1.0, 1.0, 2.0, float("nan")]
    d["volume"] += [1, 1, 1, 1]
    assert [r[0] for r in A.split(d)[MON]] == [0, 1, 2]


def test_a_minute_sent_twice_keeps_the_later_candle():
    d = reply([MON], upto=2)
    for k, v in (("timestamp", stamp(MON, 1)), ("open", 7.0), ("high", 8.0), ("low", 6.0),
                 ("close", 7.5), ("volume", 42)):
        d[k].append(v)
    assert A.split(d)[MON][1] == (1, 7.0, 8.0, 6.0, 7.5, 42)


# --- An evening's run ---------------------------------------------------------

def test_an_evening_stores_the_day_for_every_stock_the_alerts_watch():
    b, dhan = FakeBucket(), FakeDhan()
    b.objects[A.key(MON - dt.timedelta(days=3))] = b"held"       # Friday is in already
    for back in (4, 5, 6, 7):
        b.objects[A.key(MON - dt.timedelta(days=back))] = b"held"
    out = run(b, dhan)
    assert out["ok"] and out["stored"] == ["2026-12-07"] and out["remaining"] == 0
    df = A.frame(b.objects[A.key(MON)])
    assert list(df.columns) == ["symbol", "time", "open", "high", "low", "close", "volume"]
    assert set(df["symbol"]) == set(UNIVERSE) | {"NIFTYBEES", "NIFTY 50"}
    assert (df.groupby("symbol").size() == 375).all()
    first = df[df["symbol"] == "M&M"].iloc[0]
    assert (first["time"], first["open"], first["volume"]) == ("09:15", 100.0, 1000)
    assert df[df["symbol"] == "M&M"].iloc[-1]["time"] == "15:29"


def test_the_file_is_one_plain_gzip_csv_with_one_header():
    b = FakeBucket()
    run(b, FakeDhan(), days=1)
    text = gzip.decompress(b.objects[A.key(MON)]).decode()
    assert text.startswith(A.HEADER) and text.count("symbol,time") == 1
    assert text.splitlines()[1].startswith("NIFTYBEES,09:15,")    # the order they were asked in


def test_the_index_is_asked_for_as_an_index_and_stocks_as_stocks():
    assert A.REFS["NIFTY 50"] == ("13", "IDX_I", "INDEX")
    assert "RELIANCE" not in A.REFS and A.INDEX_PROXY not in A.REFS


def test_one_request_a_stock_brings_every_missing_day():
    """A week that was missed is made up with the same four hundred requests
    as one evening, not four hundred a day."""
    b, dhan = FakeBucket(), FakeDhan()
    out = run(b, dhan)
    assert len(dhan.asked("RELIANCE")) == 1 and len(out["stored"]) == A.BATCH
    sym, first, last = dhan.asked("RELIANCE")[0]
    assert (first, last) == (min(stored_days(b)), MON)


def test_a_long_backfill_goes_a_few_sessions_at_a_time_newest_first():
    b, dhan = FakeBucket(), FakeDhan()
    out = run(b, dhan, days=20)
    assert out["remaining"] > 0 and max(stored_days(b)) == MON
    newest = set(stored_days(b))
    while out["remaining"]:
        out = run(b, dhan, days=20)
        assert out["progress"] > 0
    assert min(stored_days(b)) == MON - dt.timedelta(days=20)
    assert max(set(stored_days(b)) - newest) < min(newest)


def test_weekends_and_listed_holidays_are_not_asked_for():
    b, dhan = FakeBucket(), FakeDhan(holidays={MON - dt.timedelta(days=3)})
    hol = MON - dt.timedelta(days=3)
    out = run(b, dhan, is_session=lambda d: d.weekday() < 5 and d != hol)
    assert all(d.weekday() < 5 and d != hol for d in stored_days(b))
    assert out["no_bars"] == []


# --- Today --------------------------------------------------------------------

def test_today_is_not_asked_for_before_the_close():
    b, dhan = FakeBucket(), FakeDhan()
    noon = dt.datetime(2026, 12, 7, 12, 0, tzinfo=IST)
    out = run(b, dhan, now=noon, days=1)
    assert out["stored"] == [] and out["waiting"] == 1 and dhan.calls == []
    out = run(b, dhan, now=dt.datetime(2026, 12, 7, 15, 45, tzinfo=IST), days=1)
    assert out["stored"] == ["2026-12-07"]


def test_today_half_filled_by_the_feed_is_not_stored_as_the_day():
    b, dhan = FakeBucket(), FakeDhan(upto=200)                   # bars to 12:34 only
    out = run(b, dhan, days=1)
    assert out["stored"] == [] and out["waiting"] == 1 and out["ok"]
    assert A.key(MON) not in b.objects and "none" not in b.objects.get(A.MANIFEST_KEY, b"").decode()


def test_today_missing_from_the_feed_waits_and_is_stored_the_next_evening():
    b, dhan = FakeBucket(), FakeDhan(today=MON - dt.timedelta(days=3))   # nothing since Friday
    out = run(b, dhan, days=1)
    assert out["stored"] == [] and out["waiting"] == 1 and out["remaining"] == 0
    again = run(b, dhan, days=1)                                 # the workflow's next call
    assert again["progress"] == 0                                # is not four hundred requests
    dhan.today = MON + dt.timedelta(days=1)
    out = run(b, dhan, now=EVENING + dt.timedelta(days=1), days=1)
    assert out["stored"] == ["2026-12-07", "2026-12-08"]


# --- A day with no bars -------------------------------------------------------

def test_a_holiday_the_calendar_did_not_list_is_written_off_once():
    hol = MON - dt.timedelta(days=4)                             # Thursday
    b, dhan = FakeBucket(), FakeDhan(holidays={hol})
    out = run(b, dhan)
    assert out["no_bars"] == [hol.isoformat()] and hol not in stored_days(b)
    assert b.manifest()["none"] == [hol.isoformat()]
    while out["remaining"]:
        out = run(b, dhan)
    n = len(dhan.calls)
    out = run(b, dhan)
    assert out["progress"] == 0 and len(dhan.calls) == n         # never asked for again
    assert hol not in stored_days(b) and len(stored_days(b)) == 5


def test_a_refusal_is_never_written_off_as_a_holiday():
    b, dhan = FakeBucket(), FakeDhan(refuse={"*": 3})
    out = run(b, dhan)
    assert not out["ok"] and out["stopped"] == "refused" and out["progress"] == 0
    assert b.objects == {}                                       # nothing stored, nothing written off
    out = run(b, dhan)
    assert out["ok"] and len(out["stored"]) == A.BATCH


# --- Refusals during the pass -------------------------------------------------

def test_a_stock_refused_once_is_asked_again_and_lands():
    b, dhan = FakeBucket(), FakeDhan(refuse={"ITC": 1})
    out = run(b, dhan, days=1)
    assert out["ok"] and out["refused"] == 1 and len(dhan.asked("ITC")) == 2
    assert "ITC" in set(A.frame(b.objects[A.key(MON)])["symbol"])
    assert b.manifest()["days"]["2026-12-07"]["missing"] == []


def test_a_stock_refused_twice_is_named_as_missing_and_the_day_is_kept():
    b, dhan = FakeBucket(), FakeDhan(refuse={"ITC": 5})
    out = run(b, dhan, days=1)
    assert out["stored"] == ["2026-12-07"] and len(dhan.asked("ITC")) == A.TRIES
    day = b.manifest()["days"]["2026-12-07"]
    assert day["missing"] == ["ITC"] and day["symbols"] == len(UNIVERSE) + 2 - 1
    assert day["bars"] == day["symbols"] * 375


def test_a_stock_dhan_has_no_bars_for_is_not_a_refusal():
    b, dhan = FakeBucket(), FakeDhan(nothing={"LT"})
    out = run(b, dhan, days=1)
    assert out["ok"] and out["refused"] == 0 and len(dhan.asked("LT")) == 1
    assert b.manifest()["days"]["2026-12-07"]["missing"] == []


def test_a_day_with_most_stocks_refused_is_not_stored():
    refuse = {s: 9 for s in UNIVERSE[2:]}
    b, dhan = FakeBucket(), FakeDhan(refuse=refuse)
    out = run(b, dhan, days=1)
    assert not out["ok"] and out["stored"] == [] and A.key(MON) not in b.objects
    assert "only 4 of 10 stocks" in out["errors"][0]["error"]
    assert out["failed_today"] == 1 and out["remaining"] == 0
    n = len(dhan.calls)
    again = run(b, dhan, days=1)                                 # the workflow's next call
    assert again["progress"] == 0 and len(dhan.calls) == n       # does not start over
    dhan.refuse = {}
    assert run(b, dhan, days=1, retry=True)["stored"] == ["2026-12-07"]


def test_a_slice_gives_up_after_refusals_in_a_row_and_keeps_its_place(monkeypatch):
    monkeypatch.setattr(A, "REFUSED_STOP", 3)
    b, dhan = FakeBucket(), FakeDhan(refuse={"INFY": 1, "HDFCBANK": 1, "ITC": 1})
    out = run(b, dhan, days=1)
    assert out["stopped"] == "refused" and out["stored"] == [] and out["left_in_pass"] > 0
    out = run(b, dhan, days=1)
    assert out["stored"] == ["2026-12-07"] and len(dhan.asked("RELIANCE")) == 1


# --- Slices -------------------------------------------------------------------

def test_a_slice_out_of_time_is_carried_on_not_started_over():
    b, dhan = FakeBucket(), FakeDhan()
    ticks = iter(range(0, 10000, 10))                            # ten seconds a look
    out = run(b, dhan, days=1, budget_s=35, clock=lambda: next(ticks))
    assert out["stopped"] == "time" and out["stored"] == [] and out["left_in_pass"] > 0
    assert out["remaining"] == 1 and out["progress"] > 0
    assert A.status(client=b, now=EVENING, days=1,
                    is_session=lambda d: d.weekday() < 5)["pass"]["left"] == out["left_in_pass"]
    out = run(b, dhan, days=1)
    assert out["stored"] == ["2026-12-07"] and out["left_in_pass"] == 0
    assert all(len(dhan.asked(s)) == 1 for s in UNIVERSE)        # nobody asked twice


def test_a_pass_left_over_from_yesterday_is_dropped():
    b, dhan = FakeBucket(), FakeDhan()
    ticks = iter(range(0, 10000, 10))
    run(b, dhan, days=1, budget_s=35, clock=lambda: next(ticks))
    dhan.today = MON + dt.timedelta(days=1)
    out = run(b, dhan, now=EVENING + dt.timedelta(days=1), days=1)
    assert out["stored"] == ["2026-12-07", "2026-12-08"]
    assert (A.frame(b.objects[A.key(MON)]).groupby("symbol").size() == 375).all()


def test_only_one_run_at_a_time():
    assert A._lock.acquire(blocking=False)
    try:
        assert run(FakeBucket(), FakeDhan())["error"] == "an archive run is already going"
    finally:
        A._lock.release()


# --- Storing ------------------------------------------------------------------

def test_a_failed_upload_leaves_the_day_to_do():
    b, dhan = FakeBucket(fail={A.key(MON)}), FakeDhan()
    out = run(b, dhan, days=1)
    assert not out["ok"] and out["stored"] == [] and "HTTP 503" in out["errors"][0]["error"]
    b.fail.clear()
    assert run(b, dhan, days=1, retry=True)["stored"] == ["2026-12-07"]


def test_no_universe_means_nothing_is_fetched_and_it_says_why():
    b, dhan = FakeBucket(), FakeDhan()
    out = run(b, dhan, universe=[])
    assert not out["ok"] and out["stopped"] == "no universe" and dhan.calls == []
    assert "no universe" in out["errors"][0]["error"]


# --- Which stocks -------------------------------------------------------------

def test_a_stock_that_left_the_universe_is_kept_for_two_weeks():
    b, dhan = FakeBucket(), FakeDhan(today=MON + dt.timedelta(days=30))
    run(b, dhan, days=1)
    later = [s for s in UNIVERSE if s != "ITC"] + ["ZOMATO"]
    tue = EVENING + dt.timedelta(days=1)
    run(b, dhan, now=tue, days=1, universe=later)
    syms = set(A.frame(b.objects[A.key(tue.date())])["symbol"])
    assert {"ITC", "ZOMATO"} <= syms
    gone = EVENING + dt.timedelta(days=A.STICKY_DAYS + 2)
    run(b, dhan, now=gone, days=1, universe=later)
    assert "ITC" not in set(A.frame(b.objects[A.key(gone.date())])["symbol"])


def test_the_index_stand_in_is_asked_first():
    syms, uni = A.symbols_for({"seen": {}}, MON, UNIVERSE)
    assert syms[0] == "NIFTYBEES" and syms[1:9] == UNIVERSE and syms[-1] == "NIFTY 50"
    assert uni == UNIVERSE


# --- Reading back -------------------------------------------------------------

def test_read_returns_a_stored_day_and_none_for_a_missing_one():
    b = FakeBucket()
    run(b, FakeDhan(), days=1)
    assert len(A.read(MON, client=b)) == (len(UNIVERSE) + 2) * 375
    assert A.read(MON - dt.timedelta(days=1), client=b) is None
    assert A.frame(b"not a gzip file") is None


def test_the_grid_is_the_shape_the_lab_replays():
    import numpy as np
    b = FakeBucket()
    run(b, FakeDhan(upto=None), days=1)
    g = A.grid(b.objects[A.key(MON)])
    assert set(g["TCS"]) == {"o", "h", "l", "c", "v"} and len(g["TCS"]["c"]) == 375
    assert g["TCS"]["o"][0] == 100.0 and g["TCS"]["v"][374] == 1374
    # A minute nobody traded: no row in the file, NaN and volume 0 on the grid.
    text = gzip.decompress(b.objects[A.key(MON)]).decode()
    thin = "".join(l + "\n" for l in text.splitlines() if not l.startswith("TCS,10:00,"))
    g = A.grid(gzip.compress(thin.encode()))
    assert np.isnan(g["TCS"]["c"][45]) and g["TCS"]["v"][45] == 0 and g["TCS"]["c"][46] > 0


def test_status_reports_span_size_and_what_is_left():
    b, dhan = FakeBucket(), FakeDhan()
    session = lambda d: d.weekday() < 5                          # noqa: E731
    st = A.status(client=b, now=EVENING, days=10, is_session=session)
    assert st["days"] == 0 and st["remaining"] == 7 and not st["complete"]
    out = run(b, dhan, days=10)
    while out["remaining"]:
        out = run(b, dhan, days=10)
    st = A.status(client=b, now=EVENING, days=10, is_session=session)
    assert st["days"] == 7 and st["complete"] and st["remaining"] == 0
    assert (st["first"], st["last"]) == ("2026-11-27", "2026-12-07")
    assert st["bytes"] == sum(len(v) for k, v in b.objects.items() if A.day_of(k))
    assert st["recent"][-1]["day"] == "2026-12-07" and st["recent"][-1]["symbols"] == 10
    assert st["last_run"]["stopped"] == "finished"


# --- Asking Dhan --------------------------------------------------------------

class Resp:
    def __init__(self, code, body):
        self.status_code = code
        self.text = body if isinstance(body, str) else json.dumps(body)
        self._body = body

    def json(self):
        if isinstance(self._body, str):
            raise ValueError("not JSON")
        return self._body


@pytest.fixture()
def dhan(monkeypatch):
    # conftest.py puts a stub in dhan_source's place for the whole suite; the
    # real module is loaded here under a name of its own.
    import importlib.util
    import types
    spec = importlib.util.spec_from_file_location(
        "dhan_source_bars", str(Path(__file__).resolve().parents[1] / "dhan_source.py"))
    D = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(D)
    sent = []
    http = types.SimpleNamespace(answers=[], post=None)

    def post(url, json=None, headers=None, timeout=None):
        sent.append(json)
        return http.answers.pop(0) if http.answers else Resp(200, reply([MON], upto=2))
    http.post = post
    monkeypatch.setattr(D, "requests", http)
    monkeypatch.setattr(D, "configured", lambda: True)
    monkeypatch.setattr(D, "can_auto_refresh", lambda: False)
    monkeypatch.setattr(D, "security_id", lambda s: {"RELIANCE": "2885"}.get(s))
    monkeypatch.setattr(D, "_headers", lambda: {})
    monkeypatch.setattr(D, "_throttle_hist", lambda: None)
    monkeypatch.setattr(D, "_india_today", lambda: MON)
    monkeypatch.setitem(D._range_to, "future_ok", True)
    return D, http, sent


def test_a_range_is_asked_for_to_the_day_after_the_last_one_wanted(dhan):
    D, http, sent = dhan
    fri = MON - dt.timedelta(days=3)
    state, d = D.intraday_range("RELIANCE", fri - dt.timedelta(days=2), fri)
    assert state == "ok" and len(d["close"]) == 2
    assert sent[0] == {"securityId": "2885", "exchangeSegment": "NSE_EQ", "instrument": "EQUITY",
                       "interval": "1", "fromDate": "2026-12-02", "toDate": "2026-12-05"}


def test_an_index_is_asked_for_by_its_own_reference(dhan):
    D, http, sent = dhan
    D.intraday_range("NIFTY 50", MON, MON, ref=("13", "IDX_I", "INDEX"))
    assert (sent[0]["securityId"], sent[0]["exchangeSegment"], sent[0]["instrument"]) \
        == ("13", "IDX_I", "INDEX")


def test_tomorrows_date_refused_is_asked_again_dated_today_and_remembered(dhan):
    D, http, sent = dhan
    http.answers = [Resp(400, {"errorCode": "DH-905", "errorMessage": "bad date"})]
    state, _d = D.intraday_range("RELIANCE", MON, MON)
    assert state == "ok"
    assert [s["toDate"] for s in sent] == ["2026-12-08", "2026-12-07"]
    assert sent[1]["fromDate"] == "2026-12-06"                   # never from == to
    D.intraday_range("RELIANCE", MON, MON)
    assert sent[2]["toDate"] == "2026-12-07"                     # tomorrow is not tried again


def test_what_dhan_says_is_sorted_into_no_bars_and_no_answer(dhan):
    D, http, sent = dhan
    fri = MON - dt.timedelta(days=3)
    for answer, state in ((Resp(200, {"open": [], "close": [], "timestamp": []}), "empty"),
                          (Resp(400, {"errorCode": "DH-907", "errorMessage": "no data"}), "empty"),
                          (Resp(429, {"errorCode": "DH-904"}), "refused"),
                          (Resp(400, {"errorCode": "DH-904"}), "refused"),
                          (Resp(401, {"errorCode": "DH-901"}), "refused"),
                          (Resp(502, "<html>bad gateway</html>"), "refused"),
                          (Resp(200, "<html>maintenance</html>"), "refused")):
        http.answers = [answer]
        assert D.intraday_range("RELIANCE", fri, fri)[0] == state, answer.text
    assert D.intraday_range("NOSUCH", fri, fri)[0] == "unknown"


def test_a_timeout_or_no_token_is_no_answer(dhan, monkeypatch):
    D, http, sent = dhan

    def boom(*a, **k):
        raise TimeoutError("timed out")
    monkeypatch.setattr(http, "post", boom)
    assert D.intraday_range("RELIANCE", MON, MON)[0] == "refused"
    monkeypatch.setattr(D, "configured", lambda: False)
    assert D.intraday_range("RELIANCE", MON, MON) == ("refused", "Dhan is not configured")
