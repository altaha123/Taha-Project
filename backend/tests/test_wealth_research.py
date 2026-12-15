"""Desk research is private to the team, durable and versioned."""
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import accounts
import wealth as W
import wealth_research as WR
import wealth_routes as routes
import wealth_share as WS


def person(email):
    login = accounts.complete_login(accounts.start_login(email)["token"])
    return {"Authorization": "Bearer " + login["session"]}, accounts.user_for_session(login["session"])


@pytest.fixture
def desk(tmp_path):
    accounts.reset_for_tests(str(tmp_path / "archive.db"))
    auth, user = person("owner@example.com")
    W.save_desk(user["id"], {"display_name": "Analyst"})
    yield auth, user["id"]
    accounts.reset_for_tests(str(tmp_path / "archive.db"))


def revision(base=0, text="Margin recovery"):
    return {"symbol": "xyz.NS", "base": base, "action": "Thesis",
            "data": {"thesis": text, "decision": "Observe", "watch": True, "review": "2027-01-01",
                     "model": {"flow": 80, "price": 900, "rate": 13, "terminal": 4, "bear": -5,
                               "base": 7, "bull": 16, "as_of": "2026-01-01", "rationale": "Annual report"},
                     "guidance": [{"given": "2025-12-11", "period": "2026-03-31", "basis": "consolidated",
                                   "quote": "We expect growth.", "metric": "growth", "target": 5, "op": "gte",
                                   "source": "https://example.org/transcript"}],
                     "evidence": {"name": "XYZ Ltd", "price": "₹900", "as_of": "2026-01-01", "filed": "",
                                  "basis": "consolidated", "source": "", "metrics": {"P/E": "10×"},
                                  "changes": [], "flags": []}}}


def test_partner_edits_viewer_reads_and_client_cannot_discover(desk):
    auth, uid = desk
    app = FastAPI()
    app.include_router(routes.router)
    http = TestClient(app)
    path = "/wealth/research"
    other, user = person("client@example.com")
    first = http.post(path, json=revision(), headers=auth).json()
    assert first["symbol"] == "XYZ"
    for url in (path, path + "/archive"):
        assert http.get(url, params={"desk": uid}, headers=other).status_code == 404
    WS.add_member(uid, {"email": user["email"], "role": "viewer"})
    url = path + "?desk=" + str(uid)
    assert http.get(url, headers=other).json()["items"][0]["data"]["thesis"] == "Margin recovery"
    assert http.post(url, headers=other, json=revision(first["id"])).status_code == 403
    WS.add_member(uid, {"email": user["email"], "role": "partner"})
    second = http.post(url, headers=other, json=revision(first["id"], "Revised")).json()
    assert second["author"] == user["email"]
    assert http.post(path, headers=auth, json=revision(first["id"])).status_code == 409
    current = WR.latest(uid)["items"][0]
    assert current["id"] == second["id"]
    assert current["original"]["thesis"] == "Margin recovery"
    assert WR.archive(uid, q="MARGIN RECOVERY")["items"][0]["id"] == first["id"]
    assert WR.archive(uid, q="%")["items"] == []
    assert WR.latest(user["id"])["items"] == []


def test_history_pagination_backup_transfer_and_deletion(desk):
    _, uid = desk
    base = 0
    for index in range(27):
        base = WR.save(uid, "user", revision(base, str(index)))["id"]
    page = WR.archive(uid, symbol="XYZ")
    assert page["more"] and len(page["items"]) == 25
    assert len(WR.archive(uid, before=page["items"][-1]["id"])["items"]) == 2
    backup = WS.export_desk(uid)
    _, copy = person("copy@example.com")
    WS.import_desk(copy["id"], backup)
    assert WR.latest(copy["id"])["items"][0]["imported"]
    with pytest.raises(ValueError):
        WS.import_desk(copy["id"], backup)
    assert len(WR.export(copy["id"])) == 27
    _, recipient = person("new@example.com")
    offer = WS.start_transfer(uid, {"email": recipient["email"]})
    WS.accept_transfer(offer["id"], recipient)
    assert not WR.latest(uid)["items"]
    assert WR.latest(recipient["id"])["items"][0]["id"] == base
    W.delete_desk(recipient["id"])
    assert not WR.archive(recipient["id"])["items"]


def test_bad_models_dates_and_sources_do_not_create_a_revision(desk):
    _, uid = desk
    for path, key, value in [("model", "rate", 4), ("model", "flow", float("nan")),
                             ("guidance", "source", "javascript:bad()"), ("guidance", "given", "2026-04-01")]:
        body = revision()
        section = body["data"][path]
        (section[0] if isinstance(section, list) else section)[key] = value
        with pytest.raises(ValueError):
            WR.save(uid, "author", body)
    assert not WR.latest(uid)["items"]


def test_batch_checks_leave_the_original_evidence_untouched(desk, monkeypatch):
    _, uid = desk
    record = WR.save(uid, "analyst", revision())
    quote = {"period_end": "2026-06-30", "label": "Q1 FY27", "net_margin_pct": 6}
    monkeypatch.setattr(WR, "_quarters", lambda symbols: {symbols[0]: quote})
    current = WR.latest(uid)["items"][0]
    assert current["quarter"] == quote
    assert current["original"]["evidence"] == record["data"]["evidence"]
    assert WR.archive(uid)["items"][0]["data"] == record["data"]


def test_projection_replay_validation_and_export(desk, monkeypatch):
    _, uid = desk
    monkeypatch.setattr(W, "_now_iso", lambda: "2026-07-31T22:30:00+00:00")
    row = revision()
    row["action"] = "Projection"
    with pytest.raises(ValueError):
        WR.save(uid, "Analyst", row)
    inputs = dict(sales=100, cash=2, debt=30, equity=75, growth=10, margin=20,
                  tax=25, capex=6, depreciation=4, working=10, interest=8, payout=20,
                  anchor="FY26 consolidated", notes="Annual report")
    row["data"].update(projection=inputs, conviction="Medium", catalyst="Capacity ramp")
    first = WR.save(uid, "Analyst", row)
    assert WR.archive(uid, on="2026-07-30")["items"] == []
    assert WR.archive(uid, on="2026-07-31")["items"][0]["data"]["projection"] == inputs
    assert WR.export(uid)[0]["data"]["conviction"] == "Medium"
    with pytest.raises(ValueError):
        WR.archive(uid, on="2026-02-30")
    row["base"] = first["id"]
    inputs["tax"] = 101
    with pytest.raises(ValueError):
        WR.save(uid, "Analyst", row)


def test_document_search_only_uses_local_public_sources(monkeypatch):
    import announcements
    import concalls
    import filings_text

    transcript, release = "https://example.org/transcript", "https://example.org/release"
    monkeypatch.setattr(concalls, "remembered", lambda symbol: [
        {"quarter": "Q2", "pdf": transcript, "digest": {"guidance": [{"said": "Margin recovery"}]}},
        {"pdf": "javascript:void(0)"}])

    def local(symbol, limit, ask):
        assert symbol == "XYZ" and not ask and limit <= 60
        return {"rows": [{"pdf": release, "headline": "Capital expenditure"},
                         {"pdf": transcript, "headline": "Call"}]}

    monkeypatch.setattr(announcements, "for_company", local)
    monkeypatch.setattr(filings_text, "cached", lambda url: {
        transcript: "Capital expenditure and margin recovery", release: None}[url])
    assert WR.evidence("xyz")["calls"][0]["lines"] == ["Margin recovery"]
    result = WR.evidence("xyz.NS", "What about margin and capital?")
    assert result["indexed"] == 1 and result["documents"] == 2
    assert [r["url"] for r in result["matches"]] == [transcript, release]
    assert result["matches"][0]["excerpt"] and not result["matches"][1]["excerpt"]


def test_segments_require_disclosure_and_survive_restore(desk):
    _, uid = desk
    row = revision()
    row["action"] = "Segments"
    row["data"]["segments"] = {
        "period": "FY26 consolidated", "source": "javascript:bad",
        "rows": [{"name": "Retail", "sales": 110, "prior": 100, "profit": -4}]}
    with pytest.raises(ValueError):
        WR.save(uid, "Analyst", row)
    row["data"]["segments"]["source"] = "https://example.org/notes"
    WR.save(uid, "Analyst", row)
    _, other = person("segments@example.com")
    W.save_desk(other["id"], {"display_name": "Analyst B"})
    with W._tx_immediate(W._conn()):
        WR.restore(W._conn(), other["id"], WR.export(uid))
    saved = WR.archive(other["id"])["items"][0]["data"]
    assert saved["segments"] == row["data"]["segments"]
