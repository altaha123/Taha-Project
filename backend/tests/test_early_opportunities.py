"""Signal availability, source joins, execution guardrails and replay safety."""
import datetime as dt
import json

import pandas as pd
import pytest

import announcements
import deals
import early_ideas as early
import early_report
import early_sources as feeds
import morning
import news_feed
import scan
import setup_signals
import tape_ideas

NOW = dt.datetime.fromisoformat("2026-12-16T10:30:20+05:30")
DAY = "2026-12-15"


def level(**kwargs):
    return dict(dict(price=99, high=100, low5=94, turnover_20d_cr=2, asof=DAY, rvol=.8,
                     chg1d_pct=.75, sector="Packaging", name="Arrow Greentech"), **kwargs)


def quiet(**kwargs):
    return level(pre_breakout={"trigger":100, "stop":93, "bucket":"impulse_flag", "label":"Inside bar", "away_pct":1, "risk_pct":7}, **kwargs)


def frame(days, ratio=2, close=101):
    history = [dt.datetime.combine(day, dt.time(10,25)) for day in days]
    return pd.DataFrame({"Close":[90]*20+[close, 111], "Volume":[10000]*20+[10000*ratio, 9e8]},
                        index=history+[dt.datetime(2026,12,16,10,25), dt.datetime(2026,12,16,10,30)])


def test_material_filing_in_unranked_universe_press_never_activates_it():
    source = {"filings":{"rows":[dict(symbol="R", category="Inspection report", at=NOW.isoformat(),
                                       headline="USFDA EIR received", pdf="https://exchange.test/R.pdf"),
                                  dict(symbol="B", category="Patent", at="2026-12-16T11:00", headline="Patent")]},
              "news":[dict(when_iso=NOW.isoformat(), symbols=["B","R"], headline="New launch")]}
    day, rows = early.build({"early_levels":{"R":level(),"B":level(),"C":level(asof="2026-12-10")}},source,NOW)
    assert day == DAY and set(rows) == {"R"}
    assert rows["R"]["groups"] == ["catalyst"]
    assert rows["R"]["evidence"][0]["url"].endswith("R.pdf")
    assert rows["R"]["evidence"][1]["kind"] == "press"


def test_sources_use_real_shapes_and_calendar_separately():
    t = NOW.isoformat()
    data = {"orders":{"rows":[dict(symbol="A",stage="order",value_cr=50,sales_cr=500,
                                     pct_of_market_cap=.5,at=t),dict(symbol="M",stage="mou",value_cr=6,at=t)]},
            "delivery":{"as_of":DAY,"views":{"quiet":{"rows":[dict(symbol="D",deliv_pct=71,mult=1.5)]}}},
            "sectors":{"as_of":DAY,"insights":{"daily_sectors":[dict(sector="Packaging",confluence="Inflow")] }},
            "calendar":{"C":{"date":"2026-12-17"}},
            "results":[dict(symbol="R",label="Q2",revenue_yoy_pct=8,pat_yoy_pct=25,pat_cr=10,filed_at=t,surprise=1.7)]}
    payload = {"early_levels":{s:level() for s in "ADMCR"}}
    _, rows = early.build(payload, data, NOW)
    assert set(rows) == set("ADCR")
    assert "10.0% of trailing sales" in rows["A"]["evidence"][0]["text"]
    assert rows["D"]["groups"] == ["quiet"] and rows["D"]["flow"] == "Inflow"
    assert rows["C"]["evidence"] == [] and "scheduled" in rows["C"]["reasons"][0]
    assert rows["R"]["evidence"][0]["kind"] == "results"
    data["delivery"]["as_of"] = "2026-12-14"
    assert "D" not in early.build(payload, data, NOW)[1]


def test_filing_safety():
    assert announcements.classify("US FDA issues Establishment Inspection Report (EIR)")[0] == "Inspection report"
    assert announcements.classify("USFDA warning letter follows EIR")[0] == "Regulatory action"
    assert announcements.classify("Grant of patent in India")[0] == "Patent"
    assert announcements.classify("USFDA approval for ANDA")[0] == "Drug approval"


def test_unique_full_company_headline_only(monkeypatch):
    monkeypatch.setattr(news_feed, "_companies", {})
    news_feed.install_names({"A":level(), "B":dict(name="Bajaj Healthcare Limited")})
    row = {"headline":"Bajaj team and Arrow Greentech commission new facility"}
    news_feed._match(row)
    assert "A" in row["symbols"] and "B" not in row["symbols"]


def test_no_matched_or_prop_deal_boost_or_same_day_lookahead():
    first = deals._row("A","Example","  Investor One","BUY",100000,200,"15-Dec-2026","bulk")
    other = dict(first,date="15-DEC-2026",client="INVESTOR  ONE")
    rows = [first,other,dict(first,price=201,value=20100000)]
    assert len(list(deals.unique_trades(rows))) == 2
    events = feeds.events({"deals":{"rows":rows}},NOW)
    assert "4.01 Cr" in events["A"][0]["text"]
    assert not feeds.events({"deals":{"rows":[dict(first,side="SELL"),first,dict(first,client="desk",prop_desk=True)]}},NOW)
    assert not feeds.events({"deals":{"rows":[dict(first,date="16-Dec-2026")]}},NOW)


def test_value_impulse_uses_matching_day_before_quiet_session():
    dates = pd.bdate_range(end=DAY, periods=35)
    def series(values):
        return pd.DataFrame({"A":values},index=dates)
    panel = dict(qty=series([100]*35),deliv=series([10]*33+[30,10]),close=series([100]*33+[105,106]),
                 vwap=series([100]*35))
    rec = setup_signals.panel_delivery(panel,["A"],DAY)["A"]
    assert rec["prior_impulse"] == {"day":"2026-12-14","multiple":3}
    assert rec["value_x"] == 1
    panel["deliv"] = series([10]*32+[30,10,10])
    assert "prior_impulse" not in setup_signals.panel_delivery(panel,["A"],DAY)["A"]


def test_listing_age_rejects_truncated_history_and_counts_real_bars(monkeypatch):
    dates = pd.bdate_range(end=DAY, periods=410)
    df = pd.DataFrame(index=dates)
    monkeypatch.setattr(scan, "_LISTED", {"OLD":"2010-02-01","NEW":str(dates[-163].date())})
    assert scan.listing_sessions("OLD",df.tail(270),DAY) is None
    assert scan.listing_sessions("OLD",df,DAY) == 410
    assert scan.listing_sessions("NEW",df,DAY) == 163
    assert scan.listing_sessions("NONE",df,DAY) is None


def test_first_volume_reversal_and_untrimmed_setup():
    levels = {"F":level(first=True), "W":level(reversal=True,high60=101), "X":quiet(),
              "Z":level(high20=101)}
    _, rows = early.build(dict(early_levels=levels,tape_ideas={}), {}, NOW)
    assert rows["F"]["groups"] == ["volume"] and rows["W"]["groups"] == ["reversal"]
    assert rows["W"]["trigger"] == 101 and rows["X"]["groups"] == ["flag"]
    assert rows["Z"]["hidden"]


def test_early_levels_exist_even_before_a_tape_setup():
    levels = {}
    tape_ideas.read_daily([[100,101,99,100,4e5]]*61,today=DAY,symbol="E",meta={"early_levels":levels})
    assert levels["E"]["high20"] == 101
    assert len(levels["E"]["closes_20"]) == 20


def test_morning_complements_original_five():
    levels={str(i):level(delivery=dict(asof=DAY,value_x=20-i)) for i in range(14)}
    am=dict(status="ready",session="2026-12-16",asof=DAY,
            rows=[dict(symbol=s,volume_x=i+2) for i,s in enumerate(levels)])
    ranks=early.morning_ranks(am,levels,NOW,DAY)
    assert ranks["13"]["volume"] == 1 and ranks["5"]["delivery"] == 1
    assert all(r["original"]>5 for r in ranks.values())
    assert early.morning_ranks(am,levels,NOW,"2026-12-14") == {}


def test_only_closed_five_minute_slot_and_twenty_prior_sessions():
    days=early.previous(NOW.date(),20)
    seen=NOW-dt.timedelta(minutes=6)
    df=frame(days)
    assert early.candle(df,NOW,100,seen,days)["bar_volume_x"] == 2
    assert not early.candle(df.iloc[1:],NOW,100,seen,days)
    assert not early.candle(frame(days,1.999),NOW,100,seen,days)
    assert not early.candle(frame(days,close=100),NOW,100,seen,days)
    assert not early.candle(frame(days,close=106),NOW,100,seen,days)
    assert not early.candle(df,NOW,100,NOW,days)
    assert not early.candle(df,NOW+dt.timedelta(minutes=10),100,seen,days)
    assert not early.candle(df*0.01,NOW,1,seen,days)


@pytest.mark.parametrize("op,ltp,expected",[(103,104,"gap"),(99,106,"extended"),(95,92,"failed"),
                                           (98,99,"near"),(96,101,"pending"),(95,97,"watching")])
def test_quote_states(op,ltp,expected):
    r=early.quote_state({"trigger":100,"stop":93},dict(open=op,ltp=ltp,volume=2),{})
    assert r["state"]==expected


def test_depth_and_staleness():
    r=dict(caution=False,turnover=1.31)
    q=dict(open=98,ltp=101,bid=100.95,ask=101.05)
    assert early.liquid(r,q,NOW)
    assert not early.liquid(r,dict(q,ask=102),NOW)
    assert not early.liquid(r,dict(q,last_trade_time='16/12/2026 10:00:00'),NOW)
    assert not early.liquid(dict(r,caution=True),q,NOW)
    assert not early.liquid(r,dict(q,bid=None,ask=None),NOW)
    assert early.liquid(r,dict(q,bid=None,ask=None,buy_qty=2000,sell_qty=2000),NOW)


def test_confirm_once_restore_frozen_level_and_no_stale_quotes(monkeypatch,tmp_path):
    import dhan_source
    monkeypatch.setattr(early,"ROOT",tmp_path)
    monkeypatch.setattr(feeds,"warm",lambda:None)
    monkeypatch.setattr(feeds,"_cache",{})
    monkeypatch.setattr(morning,"_snapshot",None)
    monkeypatch.setattr(news_feed,"_companies",{})
    clock = [NOW-dt.timedelta(minutes=7)]
    monkeypatch.setattr(early.market,"now",lambda:clock[0])
    desk = early.Desk()
    desk.install({"early_levels":{"A":quiet()}})
    assert desk.symbols() == ["A"]
    calls=[]
    def hist(sym,interval,days):
        calls.append(sym)
        return frame(desk.days)
    monkeypatch.setattr(dhan_source,"intraday_ohlcv",hist)
    clock[0]=NOW
    quotes={"A":dict(ltp=101,open=98,volume=5e5,buy_qty=2e4,sell_qty=2e4)}
    desk.quotes(quotes)
    assert desk.busy.acquire(timeout=3)
    desk.busy.release()
    saved=desk.snapshot(shown=True)
    assert saved["status"]=="live" and saved["rows"][0]["state"]=="triggered"
    assert saved["rows"][0]["alert"]["price"]==101
    changed=quiet()
    changed["pre_breakout"]["trigger"]=102
    desk=early.Desk()
    desk.install({"early_levels":{"A":changed}})
    desk.symbols()
    desk.quotes(quotes)
    assert calls==["A"] and desk.snapshot()["rows"][0]["trigger"]==100
    desk.quotes({"A":dict(quotes["A"],ltp=98)})
    assert desk.snapshot()["rows"][0]["state"]=="failed"
    log=json.loads((tmp_path/"2026-12-16.json").read_bytes())
    assert log["A"]["shown_rank"]==1 and log["A"]["low"]==98
    clock[0] += dt.timedelta(minutes=3)
    assert desk.snapshot()["status"]=="delayed" and not desk.snapshot()["rows"][0]["quote_at"]
    clock[0] += dt.timedelta(days=1)
    assert desk.symbols()==[] and desk.snapshot()["status"]=="stale"
    assert desk.snapshot()["rows"][0]["alert"] is None


def test_paper_metrics_exclude_pre_alert_high():
    rec={"open":100,"alert":{"price":101,"at":NOW.isoformat()},"high":103,"low":99}
    bar=morning.Bar("INE","A",100,115,92,102,4e5,4e7)
    result=early_report.review({"A":rec},DAY,{"A":bar},20)[0]
    assert result["mover_4pct"] and result["alerted_below_2pct"]
    assert result["sampled_upside_pct"]==1.98 and result["net_to_close_pct"]==.79


def test_reclassify_cached_exchange_filings_and_reject_late_patent():
    data = {"filings":{"rows":[
        dict(symbol="RUBICON",category="Regulatory action",at="2026-12-11T20:57:42+05:30",
             headline="Receipt of EIR report from USFDA for the manufacturing facility at Satara"),
        dict(symbol="ARROWGREEN",category="Other",at="2026-12-16T14:53:14+05:30",headline="Grant of Patent")
    ]}}
    events=feeds.events(data,NOW)
    assert events["RUBICON"][0]["kind"]=="filing"
    assert "ARROWGREEN" not in events
    assert feeds.events(data,NOW.replace(hour=15))["ARROWGREEN"][0]["kind"]=="filing"


def test_empty_scanner_does_not_start_background_feeds(monkeypatch, tmp_path):
    monkeypatch.setattr(early, "ROOT", tmp_path)
    monkeypatch.setattr(feeds, "warm", lambda: pytest.fail("no levels to enrich"))
    desk = early.Desk()
    desk.refresh(NOW)
    assert not desk.rows


def test_delivery_evidence_never_starts_an_archive_backfill(monkeypatch):
    import special
    monkeypatch.setattr(special, "_load_cache", lambda: None)
    monkeypatch.setattr(special, "ensure_building", lambda: pytest.fail("unexpected archive backfill"))
    assert feeds._load("delivery", NOW)["available"] is False


def test_actual_adapter_contracts_and_late_delivery_refresh(monkeypatch):
    import money_flow, special, wow_orders, fundamentals_store
    monkeypatch.setattr(money_flow,"overview",lambda:{"available":True,"as_of":DAY,"insights":{}})
    monkeypatch.setattr(special,"delivery_trends",lambda **kw:dict(available=True,as_of=DAY,views={}))
    monkeypatch.setattr(special,"_load_cache",lambda:None)
    monkeypatch.setattr(wow_orders,"feed",lambda days:{"rows":[dict(symbol="A",stage="order",value_cr=10,
        value_confident=True,reader=wow_orders.READER,pct_of_market_cap=.5,at=NOW.isoformat())]})
    monkeypatch.setattr(fundamentals_store,"trailing_year",lambda syms: {"A":{"revenue_cr":100}})
    monkeypatch.setattr(deals,"today",lambda:dict(as_on="15-DEC-2026",rows=[]))
    monkeypatch.setattr(early.market,"now",lambda:NOW)
    data={key:feeds._load(key,NOW) for key in ("orders","sectors","delivery","deals")}
    assert data["orders"]["rows"][0]["sales_cr"]==100
    assert data["deals"]["observed_at"]==NOW.isoformat()
    data["delivery"]["values"]={"B":{"asof":DAY,"value_x":3}}
    payload={"early_levels":{"A":level(),"B":level()}}
    _, rows=early.build(payload,data,NOW)
    assert rows["B"]["delivery_x"]==3 and "delivery" not in payload["early_levels"]["B"]


def test_freshness_expiration_and_wrong_date(monkeypatch):
    monkeypatch.setattr(feeds,"_cache",dict(news=dict(data=[],at=NOW.timestamp()-1000),
        delivery=dict(data={"as_of":"2026-11-04"},at=NOW.timestamp()),
        deals=dict(data={"as_on":"15-Dec-2026"},at=NOW.timestamp())))
    data, health=feeds.read(NOW)
    assert set(data)=={"deals"} and health["delivery"]["status"]=="stale"
    assert health["news"]["status"]=="stale" and health["deals"]["asof"]==DAY


def test_morning_overlay_promotes_beyond_old_display_limit():
    import morning_watchlist as mw
    payload={"tape_ideas":{str(i):dict(quiet(),symbol=str(i)) for i in range(65)}}
    mf=mw._collect_moneyflow_context()
    kwargs=dict(payload=payload,mf_ctx=mf,special_map={},catalysts_map={},breakouts_near=[])
    full=mw.build(limit=65,**kwargs)
    last=full["rows"][-1]["symbol"]
    result=mw.build(limit=5,live_quotes={last:{"ltp":101,"open":99}},**kwargs)
    assert result["rows"][0]["symbol"]==last and result["counts"]["triggered_live"]==1


def test_early_route_compact_and_expanded(monkeypatch,tmp_path):
    import main
    desk=early.Desk()
    monkeypatch.setattr(early,"desk",desk)
    monkeypatch.setattr(early,"ROOT",tmp_path)
    monkeypatch.setattr(early.market,"now",lambda:NOW)
    monkeypatch.setattr(feeds,"warm",lambda:None)
    monkeypatch.setattr(feeds,"_cache",{})
    monkeypatch.setattr(news_feed,"_companies",{})
    monkeypatch.setattr(morning,"_snapshot",None)
    desk.install(dict(early_levels={"ARROWGREEN":quiet()}))
    monkeypatch.setattr(main,"ADMIN_KEY","owner-test")   # the owner's alone (test_early_owner_only)
    compact=main.early_opportunities(compact=True,x_admin_key="owner-test")
    assert compact["near"]==1 and not compact["rows"]
    expanded=main.early_opportunities(shown=True,x_admin_key="owner-test")
    assert expanded["status"]=="delayed" and expanded["rows"][0]["symbol"]=="ARROWGREEN"
    json.dumps(expanded,allow_nan=False)
    desk.install(dict(partial=True,early_levels={"B":quiet()}))
    assert desk.symbols()==["ARROWGREEN"]
