"""Owner and manager mark plots Sold, Booked, Available, or Withdrawn by hand, with no deal needed.

Sales agents change listing details only, never a plot's status (rule from the owner, 2026-12-18).
A plot held by a deal is refused. Sold and Booked need a short note. Every mark goes in the history.
"""
import pytest

from app import api
from app import security as sec
from app.store import Store

OWNER = "owner@realtorestates.app"
AGENT = "agent@realtorestates.app"
DEMO_PW = "Demo@12345!"


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("RE_DB", "json")
    sec.LIMITER.hits.clear()
    return Store(str(tmp_path / "owner-marks.json"))


def _login(store, email):
    st, body, _ = api.handle(store, "POST", "/api/v1/auth/login", {}, {"email": email, "password": DEMO_PW}, {},
                             "127.0.0.1", None)
    assert st == 200, body
    return body["token"]


def _call(store, token, method, path, body=None):
    headers = {"authorization": f"Bearer {token}", "x-csrf-token": sec.csrf_token(token)}
    return api.handle(store, method, path, {}, body or {}, headers, "127.0.0.1", token)


def _plot(store, **extra):
    """A plain plot in the owner's workspace. Returns the unit id."""
    tid = store.db["tenants"][0]["id"]
    prop = store.insert("properties", tid, {"title": "Mark test layout", "city": "Nagpur", "status": "available",
                                            "type": "residential_plot", "source": "manual"}, prefix="prp")
    unit = store.insert("units", tid, {"property_id": prop["id"], "unit_no": "T-1", "status": "available",
                                       "price": 1000000, "source": "manual", "crm_edited": False,
                                       "history": [], **extra}, prefix="unt")
    return unit["id"]


def _unit(store, uid):
    return store.get("units", store.db["tenants"][0]["id"], uid)


def test_owner_marks_sold_with_a_note_and_the_mark_is_traced(store):
    uid = _plot(store)
    token = _login(store, OWNER)
    st, body, _ = _call(store, token, "PATCH", f"/api/v1/units/{uid}", {"status": "sold", "note": "Buyer ref 7"})
    assert st == 200, body
    unit = _unit(store, uid)
    assert unit["status"] == "sold"
    assert unit["sold"]["manual"] is True and unit["sold"]["deal_id"] == ""
    assert unit["sold"]["note"] == "Buyer ref 7"
    assert unit["history"][-1]["event"] == "manual:sold"
    assert unit["history"][-1]["note"] == "Buyer ref 7"


def test_owner_marks_booked_with_a_note(store):
    uid = _plot(store)
    token = _login(store, OWNER)
    st, body, _ = _call(store, token, "PATCH", f"/api/v1/units/{uid}", {"status": "booked", "note": "Token received"})
    assert st == 200, body
    unit = _unit(store, uid)
    assert unit["status"] == "booked" and unit["booking"]["manual"] is True and unit["booking"]["deal_id"] == ""


def test_sold_without_a_note_is_refused(store):
    uid = _plot(store)
    token = _login(store, OWNER)
    st, body, _ = _call(store, token, "PATCH", f"/api/v1/units/{uid}", {"status": "sold"})
    assert st == 409 and body["error"]["code"] == "NOTE_REQUIRED"
    assert _unit(store, uid)["status"] == "available"


def test_booked_with_a_too_short_note_is_refused(store):
    uid = _plot(store)
    token = _login(store, OWNER)
    st, body, _ = _call(store, token, "PATCH", f"/api/v1/units/{uid}", {"status": "booked", "note": "ok"})
    assert st == 409 and body["error"]["code"] == "NOTE_REQUIRED"


def test_owner_can_withdraw_and_reinstate_without_a_note(store):
    uid = _plot(store)
    token = _login(store, OWNER)
    st, body, _ = _call(store, token, "PATCH", f"/api/v1/units/{uid}", {"status": "withdrawn"})
    assert st == 200, body
    st, body, _ = _call(store, token, "PATCH", f"/api/v1/units/{uid}", {"status": "available"})
    assert st == 200, body
    assert _unit(store, uid)["status"] == "available"


def test_a_plot_held_by_a_deal_is_refused(store):
    uid = _plot(store, status="booked", booking={"deal_id": "deal_123", "by": "u", "at": 1})
    token = _login(store, OWNER)
    st, body, _ = _call(store, token, "PATCH", f"/api/v1/units/{uid}", {"status": "available"})
    assert st == 409 and body["error"]["code"] == "DEAL_LINKED"
    assert _unit(store, uid)["status"] == "booked"


def test_marking_a_plot_that_is_already_that_status_is_refused(store):
    uid = _plot(store, status="sold", sold={"deal_id": "", "manual": True, "by": "u", "at": 1, "note": "x"})
    token = _login(store, OWNER)
    st, body, _ = _call(store, token, "PATCH", f"/api/v1/units/{uid}", {"status": "sold", "note": "again"})
    assert st == 409 and body["error"]["code"] == "ALREADY_SET"


def test_a_sales_agent_cannot_change_any_plot_status(store):
    uid = _plot(store)
    token = _login(store, AGENT)
    for body_in in ({"status": "sold", "note": "Buyer ref 9"}, {"status": "booked", "note": "Token"},
                    {"status": "withdrawn"}, {"status": "available"}):
        st, body, _ = _call(store, token, "PATCH", f"/api/v1/units/{uid}", body_in)
        assert st == 403 and body["error"]["code"] == "FORBIDDEN_SCOPE", body_in
    assert _unit(store, uid)["status"] == "available"


def test_a_sales_agent_can_still_edit_listing_details(store):
    uid = _plot(store)
    token = _login(store, AGENT)
    st, body, _ = _call(store, token, "PATCH", f"/api/v1/units/{uid}", {"price": 1250000})
    assert st == 200, body
    unit = _unit(store, uid)
    assert unit["price"] == 1250000 and unit["crm_edited"] is True
