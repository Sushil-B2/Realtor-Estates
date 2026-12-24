"""docs/56 §3: workspace site pages (CRUD, validation, public route). Synthetic data only."""
from __future__ import annotations

import pytest

from app import api, security as sec, server
from app.store import Store

PASSWORD = "Pages-Test-Pass-2026"


@pytest.fixture(autouse=True)
def _no_ip_throttle(monkeypatch):
    # Every test signs up from 127.0.0.1, so the shared per-IP limiter would trip in one run.
    # Rate limiting has its own tests; this only keeps the page tests from hitting it.
    monkeypatch.setattr(sec.LIMITER, "check", lambda bucket, ip: (True, 99, 0))


def _signup(store, org, email):
    st, doc, _ = api.handle(store, "POST", "/api/v1/auth/signup", {},
                            {"org_name": org, "email": email, "password": PASSWORD}, {}, "127.0.0.1", None)
    assert st in (200, 201), doc
    st, login, _ = api.handle(store, "POST", "/api/v1/auth/login", {},
                              {"email": email, "password": PASSWORD}, {}, "127.0.0.1", None)
    assert st == 200, login
    return {"authorization": f"Bearer {login['token']}"}


def _tid(store, email):
    return next(u["tenant_id"] for u in store.db["users"] if u["email"] == email)


def _call(store, method, path, hdr, body=None):
    return api.handle(store, method, path, {}, body or {}, hdr, "127.0.0.1", None)


def _page(**over):
    base = {"title": "About our Nanded projects", "slug": "about-nanded", "body": "First paragraph.\n\nSecond paragraph.",
            "seo_title": "", "seo_description": "", "published": True}
    base.update(over)
    return base


@pytest.fixture()
def two(tmp_path):
    store = Store(str(tmp_path / "store.json"))
    a = _signup(store, "Alpha Estates", "alpha@example.test")
    b = _signup(store, "Beta Homes", "beta@example.test")
    return store, (a, _tid(store, "alpha@example.test")), (b, _tid(store, "beta@example.test"))


def test_create_list_and_slug_uniqueness_per_workspace(two):
    store, (a, ta), (b, tb) = two
    st, doc, _ = _call(store, "POST", "/api/v1/pages", a, _page())
    assert st == 200, doc
    assert doc["page"]["slug"] == "about-nanded" and doc["page"]["published"] is True
    st, doc, _ = _call(store, "POST", "/api/v1/pages", a, _page())
    assert st == 409 and "SLUG_TAKEN" in repr(doc)
    # The same address in another workspace is allowed; slugs are scoped per workspace.
    st, doc, _ = _call(store, "POST", "/api/v1/pages", b, _page())
    assert st == 200, doc


@pytest.mark.parametrize("over", [
    {"title": "ab"},
    {"slug": "Bad Slug!"},
    {"slug": "double--hyphen"},
    {"slug": "a" * 61},
    {"body": "x" * 20001},
    {"seo_title": "t" * 71},
    {"seo_description": "d" * 161},
])
def test_validation_rejects_bad_fields(two, over):
    store, (a, _), _ = two
    st, doc, _ = _call(store, "POST", "/api/v1/pages", a, _page(**over))
    assert st == 422, doc
    assert "VALIDATION_FAILED" in repr(doc)


def test_patch_slug_conflict_unknown_and_cross_workspace(two):
    store, (a, ta), (b, tb) = two
    _call(store, "POST", "/api/v1/pages", a, _page())
    st, doc, _ = _call(store, "POST", "/api/v1/pages", a, _page(title="Contact us", slug="contact"))
    contact_id = doc["page"]["id"]
    st, doc, _ = _call(store, "PATCH", f"/api/v1/pages/{contact_id}", a, {"slug": "about-nanded"})
    assert st == 409, doc
    st, doc, _ = _call(store, "PATCH", "/api/v1/pages/pag_nope", a, {"title": "Nope"})
    assert st == 404
    # Beta cannot edit or delete Alpha's page: it looks like it does not exist.
    st, _, _ = _call(store, "PATCH", f"/api/v1/pages/{contact_id}", b, {"title": "Hijack"})
    assert st == 404
    st, _, _ = _call(store, "DELETE", f"/api/v1/pages/{contact_id}", b)
    assert st == 404
    assert store.get("pages", ta, contact_id)["title"] == "Contact us"


def test_patch_and_delete_round_trip(two):
    store, (a, ta), _ = two
    st, doc, _ = _call(store, "POST", "/api/v1/pages", a, _page(published=False))
    pid = doc["page"]["id"]
    st, doc, _ = _call(store, "PATCH", f"/api/v1/pages/{pid}", a, {"published": True, "seo_title": "Nanded plots"})
    assert st == 200 and doc["page"]["published"] is True and doc["page"]["seo_title"] == "Nanded plots"
    st, doc, _ = _call(store, "DELETE", f"/api/v1/pages/{pid}", a)
    assert st == 200 and doc == {"deleted": True}
    st, _, _ = _call(store, "DELETE", f"/api/v1/pages/{pid}", a)
    assert st == 404


def test_page_limit(two):
    store, (a, ta), _ = two
    existing = len(store.all("pages", ta))
    for i in range(api.PAGE_LIMIT - existing):
        store.insert("pages", ta, {"title": f"Page {i}", "slug": f"page-{i}", "body": "", "published": False}, prefix="pag")
    st, doc, _ = _call(store, "POST", "/api/v1/pages", a, _page(slug="one-too-many"))
    assert st == 422 and "PAGE_LIMIT" in repr(doc)


def test_public_route_serves_only_published_pages_of_that_workspace(two):
    store, (a, ta), (b, tb) = two
    _call(store, "POST", "/api/v1/pages", a, _page(body="Safe <script>alert(1)</script> text\n\nSecond"))
    _call(store, "POST", "/api/v1/pages", a, _page(title="Draft only", slug="draft-only", published=False))

    status, html = server.render_public_page_route(store, ta, "about-nanded")
    assert status == 200
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;" in html
    assert "<title>About our Nanded projects</title>" in html
    assert "<p>Second</p>" in html  # blank lines split paragraphs

    assert server.render_public_page_route(store, ta, "draft-only")[0] == 404
    assert server.render_public_page_route(store, ta, "no-such-page")[0] == 404
    # Beta's workspace id with Alpha's slug: same generic 404, nothing leaks.
    assert server.render_public_page_route(store, tb, "about-nanded") == server.render_public_page_route(store, tb, "missing")
    assert server.render_public_page_route(store, "tnt_missing", "about-nanded")[0] == 404
    assert server.render_public_page_route(store, ta, "../etc") [0] == 404
