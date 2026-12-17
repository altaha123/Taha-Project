"""Early Opportunities is the owner's alone: /ideas/early needs the admin key."""
import pytest
from fastapi import HTTPException

import main

KEY = "owner-test-key"


@pytest.fixture
def desk(monkeypatch):
    import morning
    monkeypatch.setattr(main, "ADMIN_KEY", KEY)
    monkeypatch.setattr(morning, "feed", lambda: asked.append("morning") or {"status": "ready"})
    asked = []
    monkeypatch.setattr(main.early_ideas.desk, "snapshot",
                        lambda shown=False, compact=False: asked.append((shown, compact)) or {"status": "live", "rows": []})
    return asked


@pytest.mark.parametrize("given", [None, "", "wrong-key"])
def test_without_the_key_nothing_is_read_or_served(desk, given):
    with pytest.raises(HTTPException) as e:
        main.early_opportunities(x_admin_key=given)
    assert e.value.status_code == 401 and "owner" in e.value.detail
    assert desk == [], "the desk was read for a visitor"


def test_with_the_key_in_the_header_or_the_query_it_answers(desk):
    assert main.early_opportunities(x_admin_key=KEY)["status"] == "live"
    assert main.early_opportunities(compact=True, key=KEY, x_admin_key=None)["status"] == "live"
    assert [a for a in desk if a != "morning"] == [(False, False), (False, True)]
    assert desk.count("morning") == 2, "the owner's request starts the 08:00 screen it reads"


def test_with_no_key_set_on_the_server_it_is_closed(monkeypatch):
    monkeypatch.setattr(main, "ADMIN_KEY", "")
    with pytest.raises(HTTPException) as e:
        main.early_opportunities(x_admin_key="anything")
    assert e.value.status_code == 401
