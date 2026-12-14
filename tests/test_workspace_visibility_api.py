"""API-level cross-workspace probe (2026-12-14).

Workspace A creates a contact, page, funnel, property and ingest key. Workspace B,
signed in with its own account, must not see any of them in a list, and must get
404 when it opens A's record by id. Synthetic data only.
"""
from __future__ import annotations

import pytest

from app import api
from app.store import Store

PASSWORD = "Visibility-Test-Pass-2026"


def _signup(store, org, email):
    st, doc, _ = api.handle(store, "POST", "/api/v1/auth/signup", {},
                            {"org_name": org, "email": email, "password": PASSWORD},
                            {}, "127.0.0.1", None)
    assert st in (200, 201), doc
    st, login, _ = api.handle(store, "POST", "/api/v1/auth/login", {},
                              {"email": email, "password": PASSWORD}, {}, "127.0.0.1", None)
    assert st == 200, login
    return {"authorization": f"Bearer {login['token']}"}


def _call(store, method, path, hdr, body=None):
    return api.handle(store, method, path, {}, body or {}, hdr, "127.0.0.1", None)


@pytest.fixture()
def two(tmp_path):
    store = Store(str(tmp_path / "store.json"))
    return store, _signup(store, "Alpha Estates", "alpha@example.test"), _signup(store, "Beta Homes", "beta@example.test")


def test_workspace_b_cannot_see_or_open_workspace_a_records(two):
    store, a, b = two
    created = {}
    st, doc, _ = _call(store, "POST", "/api/v1/contacts", a,
                       {"name": "Alpha Buyer", "phone": "+919800000001", "consent": True})
    assert st in (200, 201), doc
    created["contacts"] = doc.get("contact", doc).get("id")
    # Pages have no POST route; seeded pages are written straight to the store.
    tid_a = next(u["tenant_id"] for u in store.db["users"] if u["email"] == "alpha@example.test")
    store.insert("pages", tid_a, {"title": "Alpha page", "body": "A", "published": True}, prefix="pg")
    st, doc, _ = _call(store, "POST", "/api/v1/properties", a, {
        "title": "Alpha plot", "category": "land", "type": "residential_plot", "locality": "L", "city": "C",
        "area": {"value": 1000, "unit": "sqft"}, "attributes": {"land_use": "Residential Plot"}, "price": 2500000, "status": "available", "rera": "R-1"})
    assert st in (200, 201), doc
    st, doc, _ = _call(store, "POST", "/api/v1/funnels", a, {
        "name": "Alpha funnel", "slug": "alpha-visibility-funnel", "published": True,
        "headline": "h", "sub": "", "cta": "Book"})
    assert st in (200, 201), doc
    st, doc, _ = _call(store, "POST", "/api/v1/tenant/ingest-keys", a, {"label": "Alpha form", "source": "website"})
    assert st in (200, 201), doc
    assert created["contacts"], created

    # Beta lists each collection: no Alpha names or ids may appear.
    for path in ("/api/v1/contacts", "/api/v1/pages", "/api/v1/funnels", "/api/v1/properties",
                 "/api/v1/tenant/ingest-keys", "/api/v1/site-visits"):
        st, listed, _ = _call(store, "GET", path, b)
        assert st == 200, (path, listed)
        text = repr(listed)
        assert "Alpha" not in text and "alpha" not in text, path
        assert created["contacts"] not in text, path

    # Beta opens Alpha's record by id: must be not found, never the record.
    st, _, _ = _call(store, "GET", f"/api/v1/contacts/{created['contacts']}", b)
    assert st == 404
