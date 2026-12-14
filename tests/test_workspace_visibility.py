"""Cross-workspace visibility: a workspace's contacts, pages, funnels, properties
and its public website must never show up in another workspace.

Synthetic data only. Runs against the store and renderers directly.
"""
import pytest

from app import server
from app.store import Store

COLLECTIONS = ("contacts", "pages", "funnels", "properties")


def _seed(store, tid, name):
    store.insert("tenants", tid, {"id": tid, "name": name, "slug": f"{tid}-slug"}, prefix="tnt")
    store.db["tenants"][-1]["id"] = tid
    store.insert("contacts", tid, {"name": f"{name} buyer", "phone": "+910000000000", "consent": True}, prefix="ctc")
    store.insert("pages", tid, {"title": f"{name} page", "body": "b", "published": True}, prefix="pg")
    store.insert("funnels", tid, {"name": f"{name} funnel", "slug": f"{tid.lower()}-funnel", "published": True,
                                  "headline": "h", "sub": "", "cta": "Book"}, prefix="fnl")
    store.insert("properties", tid, {"title": f"{name} plot", "type": "plot", "locality": "L", "city": "C",
                                     "size_sqft": 1000, "price": 2500000, "status": "available", "rera": "R-1"},
                 prefix="prp")


@pytest.fixture
def two(tmp_path):
    store = Store(str(tmp_path / "s.json"))
    _seed(store, "tntAAAA3333", "Alpha Estates")
    _seed(store, "tntBBBB4444", "Beta Homes")
    return store


@pytest.mark.parametrize("coll", COLLECTIONS)
def test_collection_rows_belong_to_one_workspace(two, coll):
    alpha = two.all(coll, "tntAAAA3333")
    beta = two.all(coll, "tntBBBB4444")
    assert alpha and beta
    assert all(r.get("tenant_id") == "tntAAAA3333" for r in alpha)
    assert all(r.get("tenant_id") == "tntBBBB4444" for r in beta)
    assert not {r["id"] for r in alpha} & {r["id"] for r in beta}


@pytest.mark.parametrize("coll", COLLECTIONS)
def test_one_workspace_never_reads_the_other_workspaces_rows(two, coll):
    beta_ids = {r["id"] for r in two.all(coll, "tntBBBB4444")}
    alpha_view = {r["id"] for r in two.all(coll, "tntAAAA3333")}
    assert beta_ids.isdisjoint(alpha_view)


def test_public_site_of_each_workspace_shows_only_its_own_data(two):
    alpha_site = server.render_public_site(two, two.get("tenants", "tntAAAA3333", "tntAAAA3333"))
    beta_site = server.render_public_site(two, two.get("tenants", "tntBBBB4444", "tntBBBB4444"))
    assert "Alpha Estates page" in alpha_site and "Alpha Estates plot" in alpha_site
    assert "Beta" not in alpha_site and "tntbbbb4444-funnel" not in alpha_site
    assert "Beta Homes page" in beta_site and "Alpha" not in beta_site
