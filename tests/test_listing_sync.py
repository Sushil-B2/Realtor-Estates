"""Website listing sync (round 2): read the owner's master feed, apply the owner's rules, never overwrite CRM edits.

Runs in-process against a fresh JSON store. The feed is a small sample built in the same schema as
the website's `/listings.json` (realtor-estates-nagpur-listings-v1). `fetch_catalog` is replaced, so
no network is used. Rule under test: a plot the website shows as sold becomes Sold with the website note. A plot the
website shows as sold, is Sold with the note "Sold on website". A plot that leaves the feed is Withdrawn with the note "Sold or removed on website".
"""
import copy
import json

import pytest

from app import api
from app import listing_sync as lsync
from app import security as sec
from app.store import Store

OWNER = "owner@realtorestates.app"
DEMO_PW = "Demo@12345!"
BASE = "https://realtor-estates-property-ngp.vercel.app/projects/"
PHASE3 = "samruddhi-estate-phase-3"
ANANTA = "ananta-akasha"

# slug -> plotNo -> status. Ananta uses codes (A-01, K-01), not plain numbers.
PLOTS = {
    PHASE3: {"10": "sold", "11": "sold", "12": "available", "34": "available"},
    ANANTA: {"A-01": "sold", "K-01": "available"},
}
NAMES = {PHASE3: "Samruddhi Estate Phase 3", ANANTA: "Ananta & Akasha"}


def master_text(plots=None, prices=None, summary=None, drop_projects=()):
    """The feed as the website serves it. `plots` overrides PLOTS; `prices` maps (slug, plotNo) -> price."""
    plots = PLOTS if plots is None else plots
    prices = prices or {}
    projects, listings = [], []
    for slug, rows in plots.items():
        if slug in drop_projects:
            continue
        projects.append({"slug": slug, "name": NAMES.get(slug, slug), "url": BASE + slug,
                         "location": "Mouza Test, Tah. Hingna, Dist. Nagpur"})
        for no, status in rows.items():
            listings.append({
                "projectSlug": slug, "projectName": NAMES.get(slug, slug), "plotNo": no, "displayNo": no,
                "status": status, "areaSqFt": 1615, "facing": "West-Facing", "road": "9.00 m Wide Road",
                "category": "Residential", "ratePerSqFt": 1700,
                "indicativeBasePriceInr": prices.get((slug, no), 2745500),
            })
    counts = {"available": 0, "sold": 0, "reserved": 0}
    for row in listings:
        counts[row["status"]] = counts.get(row["status"], 0) + 1
    summ = summary or {"totalPlots": len(listings), "availablePlots": counts["available"],
                       "soldPlots": counts["sold"], "reservedPlots": counts["reserved"]}
    return json.dumps({"ok": True, "schema": lsync.SCHEMA, "projects": projects, "listings": listings,
                       "summary": summ})


@pytest.fixture
def source(monkeypatch):
    """The fake website: change `state` to simulate the website changing. `raw` replaces the feed text."""
    state = {"plots": copy.deepcopy(PLOTS), "prices": {}, "drop": (), "summary": None, "raw": None}

    def fake(url=None):
        assert url == lsync.LISTINGS_URL
        if state["raw"] is not None:
            return state["raw"]
        return master_text(state["plots"], state["prices"], state["summary"], state["drop"])

    monkeypatch.setattr(lsync, "fetch_catalog", fake)
    return state


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("RE_DB", "json")
    sec.LIMITER.hits.clear()
    return Store(str(tmp_path / "listing-sync.json"))


def _token(store):
    st, body, _ = api.handle(store, "POST", "/api/v1/auth/login", {}, {"email": OWNER, "password": DEMO_PW}, {},
                             "127.0.0.1", None)
    assert st == 200, body
    return body["token"]


def _call(store, token, method, path, body=None):
    headers = {"authorization": f"Bearer {token}", "x-csrf-token": sec.csrf_token(token)}
    return api.handle(store, method, path, {}, body or {}, headers, "127.0.0.1", token)


def _tid(store):
    return store.db["tenants"][0]["id"]


def _units(store):
    """Plots that came from the website sync only (the demo workspace has its own plots)."""
    tid = _tid(store)
    site_props = {p["id"] for p in store.all("properties", tid) if p.get("source") == "website"}
    return {u["unit_no"]: u for u in store.all("units", tid)
            if u.get("property_id") in site_props and u.get("source") == "website"}


# ---------------------------------------------------------------- reading the feed
def test_parse_reads_every_plot_with_its_details_and_code():
    projects = lsync.parse_master(master_text())
    assert [p["key"] for p in projects] == [PHASE3, ANANTA]
    phase3 = {p["unit_no"]: p for p in projects[0]["plots"]}
    assert phase3["12"]["status"] == "available"
    assert phase3["12"]["details"] == {"area_sqft": 1615, "facing": "West", "road_m": 9.0,
                                       "category": "Residential", "rate_sqft": 1700, "price": 2745500}
    assert phase3["10"]["status"] == "sold"  # sold plots keep their details too
    ananta = {p["unit_no"]: p for p in projects[1]["plots"]}
    assert set(ananta) == {"A-01", "K-01"}  # Ananta codes are the join key, not the plain plot number


def test_the_feeds_own_summary_must_agree_with_its_rows():
    bad = {"totalPlots": 6, "availablePlots": 4, "soldPlots": 2, "reservedPlots": 0}  # rows say 3 and 3
    with pytest.raises(lsync.SyncError) as exc:
        lsync.parse_master(master_text(summary=bad))
    assert exc.value.code == "CATALOG_FORMAT"


def test_an_empty_or_broken_feed_is_refused():
    with pytest.raises(lsync.SyncError) as exc:
        lsync.parse_master(json.dumps({"ok": True, "schema": lsync.SCHEMA, "projects": [], "listings": []}))
    assert exc.value.code == "SOURCE_EMPTY"
    with pytest.raises(lsync.SyncError) as exc:
        lsync.parse_master("<html>not json</html>")
    assert exc.value.code == "CATALOG_FORMAT"
    with pytest.raises(lsync.SyncError) as exc:
        lsync.parse_master(json.dumps({"ok": True, "schema": "something-else", "projects": [{}], "listings": [{}]}))
    assert exc.value.code == "CATALOG_FORMAT"


def test_fetch_allows_only_the_owner_website_host():
    ok, _ = sec.ssrf_check(lsync.LISTINGS_URL, extra_hosts=(lsync.SOURCE_HOST,), resolve_dns=False)
    assert ok is True
    with pytest.raises(lsync.SyncError) as exc:
        lsync.fetch_catalog("https://evil.example.com/listings.json")
    assert exc.value.code == "SOURCE_BLOCKED"


def test_a_plot_the_website_holds_as_reserved_is_held_not_changed():
    plots = copy.deepcopy(PLOTS)
    plots[PHASE3]["10"] = "reserved"
    projects = lsync.parse_master(master_text(plots, summary={"totalPlots": 6, "availablePlots": 3,
                                                              "soldPlots": 2, "reservedPlots": 1}))
    p = lsync.plan(projects, [], [], now=1)
    assert [h["unit_no"] for h in p["held_unknown"]] == ["10"]
    assert p["units_create"] and all(u["unit_no"] != "10" for u in p["units_create"])


# ---------------------------------------------------------------- planning
def test_plan_on_an_empty_crm_creates_every_plot_with_the_website_status():
    p = lsync.plan(lsync.parse_master(master_text()), [], [], now=1)
    assert len(p["props_create"]) == 2
    assert len(p["units_create"]) == 6
    assert {u["status"] for u in p["units_create"]} == {"available", "sold"}
    assert sum(1 for u in p["units_create"] if u["status"] == "sold") == 3  # sold on site, now Sold
    assert not p["units_withdraw"] and not p["props_archive"]


# ---------------------------------------------------------------- endpoints
@pytest.fixture
def synced(store, source):
    """Owner's workspace with the sample feed applied once."""
    token = _token(store)
    st, body, _ = _call(store, token, "POST", "/api/v1/listing-sync/apply", {"confirm": True})
    assert st == 200, body
    return store, token, source


def test_preview_writes_nothing_and_apply_needs_confirmation(store, source):
    token = _token(store)
    st, body, _ = _call(store, token, "POST", "/api/v1/listing-sync/preview", {})
    assert st == 200 and body["summary"]["plots_new"] == 6
    assert _units(store) == {}
    st, body, _ = _call(store, token, "POST", "/api/v1/listing-sync/apply", {})
    assert st == 400 and body["error"]["code"] == "CONFIRM_REQUIRED"


def test_apply_creates_every_plot_and_is_repeatable(synced):
    store, token, _ = synced
    units = _units(store)
    assert len(units) == 6
    assert units["12"]["status"] == "available" and units["K-01"]["status"] == "available"
    assert units["10"]["status"] == "sold" and units["10"]["sold"]["note"] == lsync.SOLD_NOTE
    assert units["10"]["sold"]["deal_id"] == "" and units["10"]["sold"]["manual"] is True  # sold by the sync, no deal
    st, body, _ = _call(store, token, "POST", "/api/v1/listing-sync/preview", {})
    assert st == 200 and body["summary"]["plots_new"] == 0 and body["summary"]["unchanged"] == 6
    assert len(_units(store)) == 6


def test_a_website_sale_marks_the_open_plot_sold_with_the_website_note(synced):
    store, token, source = synced
    source["plots"][PHASE3]["12"] = "sold"
    st, body, _ = _call(store, token, "POST", "/api/v1/listing-sync/apply", {"confirm": True})
    assert st == 200 and body["summary"]["plots_sold"] == 1 and body["summary"]["plots_withdrawn"] == 0
    unit12 = _units(store)["12"]
    assert unit12["status"] == "sold" and unit12["sold"]["note"] == lsync.SOLD_NOTE
    assert unit12["sold"]["deal_id"] == "" and unit12["sold"]["manual"] is True
    assert any(h.get("by") == lsync.MARK for h in unit12["history"])


def test_a_plot_back_on_the_website_is_reinstated_only_if_the_sync_withdrew_it(synced):
    store, token, source = synced
    del source["plots"][PHASE3]["34"]  # 34 leaves the feed: the sync withdraws it for review
    st, body, _ = _call(store, token, "POST", "/api/v1/listing-sync/apply", {"confirm": True})
    assert st == 200 and body["summary"]["plots_withdrawn"] == 1
    source["plots"][PHASE3]["34"] = "available"  # and comes back
    st, body, _ = _call(store, token, "POST", "/api/v1/listing-sync/apply", {"confirm": True})
    assert st == 200 and body["summary"]["plots_reinstated"] == 1
    unit34 = _units(store)["34"]
    assert unit34["status"] == "available" and unit34["withdrawn_reason"] == ""


def test_a_crm_edit_is_never_overwritten(synced):
    store, token, source = synced
    unit12 = _units(store)["12"]
    st, _, _ = _call(store, token, "PATCH", f"/api/v1/units/{unit12['id']}", {"price": 2500000})
    assert st == 200
    source["prices"] = {(PHASE3, "12"): 2800000}  # the website changes the price
    st, body, _ = _call(store, token, "POST", "/api/v1/listing-sync/apply", {"confirm": True})
    assert st == 200 and body["summary"]["held_for_crm_edit"] == 1
    assert _units(store)["12"]["price"] == 2500000


def test_a_plot_marked_sold_by_hand_is_not_flipped_back_by_the_website(synced):
    store, token, source = synced
    unit34 = _units(store)["34"]
    st, body, _ = _call(store, token, "PATCH", f"/api/v1/units/{unit34['id']}",
                        {"status": "sold", "note": "Sold to buyer ref 7"})
    assert st == 200, body
    st, body, _ = _call(store, token, "POST", "/api/v1/listing-sync/apply", {"confirm": True})
    assert st == 200 and body["summary"]["held_for_crm_edit"] >= 1
    assert _units(store)["34"]["status"] == "sold"


def test_a_plot_that_leaves_the_feed_is_withdrawn_with_a_note(synced):
    store, token, source = synced
    source["plots"][PHASE3].pop("34")
    st, body, _ = _call(store, token, "POST", "/api/v1/listing-sync/apply", {"confirm": True})
    assert st == 200 and body["summary"]["plots_withdrawn"] == 1
    unit34 = _units(store)["34"]
    assert unit34["status"] == "withdrawn" and unit34["withdrawn_reason"] == lsync.SYNC_NOTE


def test_a_plot_a_deal_holds_is_left_alone(synced):
    store, token, source = synced
    unit12 = _units(store)["12"]
    store.update("units", _tid(store), unit12["id"],
                 {"status": "booked", "booking": {"deal_id": "deal_x", "by": "u", "at": 1}})
    source["plots"][PHASE3]["12"] = "sold"
    st, body, _ = _call(store, token, "POST", "/api/v1/listing-sync/apply", {"confirm": True})
    assert st == 200 and body["summary"]["held_for_deal"] == 1
    assert _units(store)["12"]["status"] == "booked"


def test_a_project_that_leaves_the_website_is_archived_not_deleted(synced):
    store, token, source = synced
    source["drop"] = (ANANTA,)
    st, body, _ = _call(store, token, "POST", "/api/v1/listing-sync/apply", {"confirm": True})
    assert st == 200 and body["summary"]["projects_archived"] == 1
    props = {p.get("source_key"): p for p in store.all("properties", _tid(store)) if p.get("source") == "website"}
    assert props[ANANTA]["status"] == "archived"
    assert props[PHASE3]["status"] != "archived"


def test_ananta_codes_do_not_collide_with_plain_plot_numbers(synced):
    store, _, _ = synced
    units = _units(store)
    assert "A-01" in units and "K-01" in units and "1" not in units


def test_an_empty_feed_writes_nothing(synced):
    store, token, source = synced
    before = {k: v["status"] for k, v in _units(store).items()}
    source["raw"] = json.dumps({"ok": True, "schema": lsync.SCHEMA, "projects": [], "listings": []})
    st, body, _ = _call(store, token, "POST", "/api/v1/listing-sync/apply", {"confirm": True})
    assert st == 502 and body["error"]["code"] == "SOURCE_EMPTY"
    assert {k: v["status"] for k, v in _units(store).items()} == before


# ---------------------------------------------------------------- scheduled run (GitHub Actions timer)
SCHED_TOKEN = "t" * 40


def _scheduled(store, token=None):
    headers = {"authorization": f"Bearer {token}"} if token is not None else {}
    return api.handle(store, "POST", "/api/v1/listing-sync/scheduled", {}, {}, headers, "127.0.0.1", None)


def test_the_scheduled_run_is_off_until_it_is_configured(store, source, monkeypatch):
    monkeypatch.delenv("LISTING_SYNC_TOKEN", raising=False)
    monkeypatch.delenv("LISTING_SYNC_TENANT_ID", raising=False)
    st, body, _ = _scheduled(store, SCHED_TOKEN)
    assert st == 404 and _units(store) == {}


def test_the_scheduled_run_refuses_a_wrong_token_and_writes_nothing(store, source, monkeypatch):
    monkeypatch.setenv("LISTING_SYNC_TOKEN", SCHED_TOKEN)
    monkeypatch.setenv("LISTING_SYNC_TENANT_ID", _tid(store))
    st, body, _ = _scheduled(store, "x" * 40)
    assert st == 401 and body["error"]["code"] == "UNAUTHORIZED"
    st, body, _ = _scheduled(store, None)
    assert st == 401
    assert _units(store) == {}


def test_the_scheduled_run_applies_the_sync_for_the_configured_workspace(store, source, monkeypatch):
    monkeypatch.setenv("LISTING_SYNC_TOKEN", SCHED_TOKEN)
    monkeypatch.setenv("LISTING_SYNC_TENANT_ID", _tid(store))
    st, body, _ = _scheduled(store, SCHED_TOKEN)
    assert st == 200, body
    assert body["summary"]["plots_new"] == 6
    units = _units(store)
    assert units["12"]["status"] == "available" and units["10"]["status"] == "sold"
    assert any(e.get("action") == "listing.synced" for e in store.db.get("audit", []) or [])


def test_the_scheduled_run_refuses_an_unknown_workspace(store, source, monkeypatch):
    monkeypatch.setenv("LISTING_SYNC_TOKEN", SCHED_TOKEN)
    monkeypatch.setenv("LISTING_SYNC_TENANT_ID", "tnt_does_not_exist")
    st, body, _ = _scheduled(store, SCHED_TOKEN)
    assert st == 404 and _units(store) == {}
