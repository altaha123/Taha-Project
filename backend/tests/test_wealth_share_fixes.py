"""Moving a desk to another account: the GST invoices already issued and the
model portfolios go with it. Left behind, an invoiced settlement could not be
opened by the new owner at all, and the models were gone."""
import os
import tempfile

import pytest

import accounts
import wealth as W
import wealth_billing as WB
import wealth_share as WS


@pytest.fixture(autouse=True)
def fresh_db():
    with tempfile.TemporaryDirectory() as d:
        accounts.reset_for_tests(os.path.join(d, "accounts.db"))
        yield
        accounts.reset_for_tests(os.path.join(d, "accounts.db"))


def person(email):
    done = accounts.complete_login(accounts.start_login(email)["token"])
    return accounts.user_for_session(done["session"])


def invoiced_desk(uid, name="Nadia Rahman"):
    """A desk with one client, one settled fee with its invoice, one model."""
    W.save_desk(uid, {"display_name": name, "firm": "Rahman Wealth", "reg_kind": "pms",
                      "registration": "INP000001234", "terms": {"share_pct": 20, "gst_pct": 18}})
    c = W.create_client(uid, {"name": "Ayesha Kapoor", "since": "2025-01-01", "state_code": "27",
                              "terms": {"share_pct": 20, "gst_pct": 18}})
    W.add_events(uid, c["id"], [{"kind": "buy", "symbol": "TCS", "qty": 100, "price": 1000, "on_date": "2025-01-05"}])
    s = W.settle(uid, c["id"], {"TCS": {"symbol": "TCS", "ltp": 1500}})
    inv = WB.get_or_create_invoice(uid, s["id"])
    model = WB.save_model(uid, {"name": "Core", "targets": [{"symbol": "TCS", "weight": 60}]})
    return s, inv, model


def test_invoices_and_models_move_with_the_desk():
    owner, other = person("nadia@example.com"), person("new@example.com")
    s, inv, model = invoiced_desk(owner["id"])
    t = WS.start_transfer(owner["id"], {"email": "new@example.com"})
    WS.accept_transfer(t["id"], other)

    # The invoice opens for the new owner, and it is the same invoice.
    again = WB.get_or_create_invoice(other["id"], s["id"])
    assert again["invoice_no"] == inv["invoice_no"] and again["amounts"] == inv["amounts"]
    assert [m["id"] for m in WB.list_models(other["id"])] == [model["id"]]
    conn = W._conn()
    for table in ("wm_invoices", "wm_models"):
        assert conn.execute(f"SELECT COUNT(*) FROM {table} WHERE user_id=?", (owner["id"],)).fetchone()[0] == 0
        assert conn.execute(f"SELECT COUNT(*) FROM {table} WHERE user_id=?", (other["id"],)).fetchone()[0] == 1


def test_a_merge_keeps_both_desks_invoices_and_models():
    owner, other = person("nadia@example.com"), person("new@example.com")
    s1, inv1, m1 = invoiced_desk(owner["id"])
    s2, inv2, m2 = invoiced_desk(other["id"], name="Their Own Desk")
    t = WS.start_transfer(owner["id"], {"email": "new@example.com"})
    WS.accept_transfer(t["id"], other, merge=True)

    assert WB.get_or_create_invoice(other["id"], s1["id"])["invoice_no"] == inv1["invoice_no"]
    assert WB.get_or_create_invoice(other["id"], s2["id"])["invoice_no"] == inv2["invoice_no"]
    assert sorted(m["id"] for m in WB.list_models(other["id"])) == sorted([m1["id"], m2["id"]])
    # No row was made or lost, and no issued invoice number was changed.
    conn = W._conn()
    assert conn.execute("SELECT COUNT(*) FROM wm_invoices").fetchone()[0] == 2
    assert conn.execute("SELECT COUNT(*) FROM wm_models").fetchone()[0] == 2


def test_a_desk_that_never_used_invoices_or_models_still_moves():
    """Those two tables are made the first time billing is used. A database
    that has neither must not stop a transfer."""
    owner, other = person("nadia@example.com"), person("new@example.com")
    W.save_desk(owner["id"], {"display_name": "Nadia Rahman"})
    W.create_client(owner["id"], {"name": "Ayesha Kapoor", "since": "2025-01-01"})
    conn = W._conn()
    conn.executescript("DROP TABLE IF EXISTS wm_invoices; DROP TABLE IF EXISTS wm_models;")
    W._local.billing_ready = None
    t = WS.start_transfer(owner["id"], {"email": "new@example.com"})
    out = WS.accept_transfer(t["id"], other)
    assert out["moved"]["clients"] == 1 and len(W.load(other["id"])["clients"]) == 1
