"""Listings: a layout whose plots are all taken shows a red "Sold out" badge (1.45.7).

Rule (app/inventory.py is_sold_out): at least one plot, none Available or On hold, and at
least one Sold or Booked. Withdrawn plots do not count. Nothing is stored: the flag is
computed on each read of GET /api/v1/properties, so other Properties tabs are unchanged.
"""
import time

import pytest

from app import api
from app import inventory as ivt
from app import security as sec
from app.store import Store

OWNER = "owner@realtorestates.app"
DEMO_PW = "Demo@12345!"


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("RE_DB", "json")
    sec.LIMITER.hits.clear()
    return Store(str(tmp_path / "sold-out.json"))


def _login(store):
    st, body, _ = api.handle(store, "POST", "/api/v1/auth/login", {}, {"email": OWNER, "password": DEMO_PW}, {},
                             "127.0.0.1", None)
    assert st == 200, body
    return body["token"]


def _get(store, token, path):
    headers = {"authorization": f"Bearer {token}", "x-csrf-token": sec.csrf_token(token)}
    return api.handle(store, "GET", path, {}, {}, headers, "127.0.0.1", token)


def _layout(store, title, statuses):
    tid = store.db["tenants"][0]["id"]
    prop = store.insert("properties", tid, {"title": title, "city": "Nagpur", "status": "available",
                                            "type": "residential_plot", "source": "manual"}, prefix="prp")
    for i, status in enumerate(statuses):
        extra = {}
        if status == "blocked":
            extra = {"block": {"until": int(time.time()) + 3600}}
        store.insert("units", tid, {"property_id": prop["id"], "unit_no": f"P-{i + 1}", "status": status,
                                    "price": 1000000, "source": "manual", "crm_edited": False,
                                    "history": [], **extra}, prefix="unt")
    return prop["id"]


def _flags(store):
    token = _login(store)
    st, body, _ = _get(store, token, "/api/v1/properties")
    assert st == 200, body
    return {p["title"]: p["sold_out"] for p in body["properties"]}


# --- the rule itself -------------------------------------------------------------------------

def test_all_sold_is_sold_out():
    assert ivt.is_sold_out([{"status": "sold"}, {"status": "sold"}]) is True


def test_sold_and_booked_mix_is_sold_out():
    assert ivt.is_sold_out([{"status": "sold"}, {"status": "booked"}]) is True


def test_sold_and_withdrawn_is_sold_out():
    assert ivt.is_sold_out([{"status": "sold"}, {"status": "withdrawn"}]) is True


def test_any_available_plot_means_not_sold_out():
    assert ivt.is_sold_out([{"status": "sold"}, {"status": "available"}]) is False


def test_a_plot_on_hold_means_not_sold_out():
    future = int(time.time()) + 3600
    assert ivt.is_sold_out([{"status": "sold"}, {"status": "blocked", "block": {"until": future}}]) is False


def test_an_expired_hold_reads_as_available_so_not_sold_out():
    past = int(time.time()) - 3600
    assert ivt.is_sold_out([{"status": "sold"}, {"status": "blocked", "block": {"until": past}}]) is False


def test_a_layout_with_no_plots_is_not_sold_out():
    assert ivt.is_sold_out([]) is False


def test_all_withdrawn_is_not_sold_out():
    assert ivt.is_sold_out([{"status": "withdrawn"}, {"status": "withdrawn"}]) is False


# --- the route ---------------------------------------------------------------------------------

def test_the_listings_route_flags_only_the_sold_out_layouts(store):
    _layout(store, "Samruddhi Estate 1", ["sold", "sold", "booked"])
    _layout(store, "Samruddhi Estate 2", ["sold", "sold"])
    _layout(store, "Open Layout", ["sold", "available"])
    flags = _flags(store)
    assert flags["Samruddhi Estate 1"] is True
    assert flags["Samruddhi Estate 2"] is True
    assert flags["Open Layout"] is False


def test_the_flag_is_not_stored_on_the_property(store):
    pid = _layout(store, "Samruddhi Estate 1", ["sold"])
    _flags(store)
    tid = store.db["tenants"][0]["id"]
    assert "sold_out" not in store.get("properties", tid, pid)


def test_the_flag_follows_the_plot_statuses_when_they_change(store):
    pid = _layout(store, "Samruddhi Estate 2", ["sold", "available"])
    assert _flags(store)["Samruddhi Estate 2"] is False
    tid = store.db["tenants"][0]["id"]
    unit = [u for u in store.all("units", tid) if u["property_id"] == pid and u["status"] == "available"][0]
    store.update("units", tid, unit["id"], {"status": "sold"})
    assert _flags(store)["Samruddhi Estate 2"] is True


def test_the_properties_route_still_returns_the_same_fields(store):
    _layout(store, "Samruddhi Estate 1", ["sold"])
    token = _login(store)
    st, body, _ = _get(store, token, "/api/v1/properties")
    assert st == 200
    row = next(p for p in body["properties"] if p["title"] == "Samruddhi Estate 1")
    assert row["city"] == "Nagpur" and row["type"] == "residential_plot" and row["sold_out"] is True
    assert body["count"] == len(body["properties"])
