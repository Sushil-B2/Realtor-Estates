"""Public website is per workspace (user decision, 2026-11-17).

A workspace's site shows only that workspace's published pages, funnels and properties.
Synthetic data only.
"""
import pytest

from app import server
from app.store import Store


def _workspace(store, tid, name, page_title, funnel_slug=None):
    store.insert("tenants", tid, {"id": tid, "name": name, "slug": f"{tid}-slug"}, prefix="tnt")
    store.db["tenants"][-1]["id"] = tid
    store.insert("pages", tid, {"title": page_title, "body": f"{page_title} body", "published": True}, prefix="pg")
    if funnel_slug:
        store.insert("funnels", tid, {"name": f"{name} funnel", "slug": funnel_slug,
                                      "published": True, "headline": "h", "sub": "", "cta": "Book"}, prefix="fnl")
    store.insert("properties", tid, {"title": f"{name} plot", "type": "plot", "locality": "L", "city": "C",
                                     "size_sqft": 1000, "price": 2500000, "status": "available", "rera": "R-1"},
                 prefix="prp")


@pytest.fixture
def two(tmp_path):
    store = Store(str(tmp_path / "s.json"))
    _workspace(store, "tntAAAA1111", "Alpha Estates", "Alpha only page", funnel_slug="alpha-funnel-1")
    _workspace(store, "tntBBBB2222", "Beta Homes", "Beta only page")  # no funnel published
    return store


def _tenant(store, tid):
    return store.get("tenants", tid, tid)


def test_site_shows_only_its_own_workspace(two):
    html = server.render_public_site(two, _tenant(two, "tntAAAA1111"))
    assert "Alpha only page" in html and "Alpha Estates plot" in html
    assert "Beta" not in html and "Beta only page" not in html


def test_other_workspace_gets_only_its_own_content(two):
    html = server.render_public_site(two, _tenant(two, "tntBBBB2222"))
    assert "Beta only page" in html
    assert "Alpha" not in html and "alpha-funnel-1" not in html


def test_no_hard_coded_funnel_from_another_workspace(two):
    html = server.render_public_site(two, _tenant(two, "tntBBBB2222"))
    assert "nanded-plots" not in html
    # Beta has no published funnel, so the book-a-visit link goes to projects, not to a funnel.
    assert 'href="/f/' not in html


def test_book_a_visit_uses_own_first_funnel(two):
    html = server.render_public_site(two, _tenant(two, "tntAAAA1111"))
    assert 'href="/f/tntAAAA1111-slug/alpha-funnel-1"' in html
    assert "nanded-plots" not in html


def test_home_link_is_the_workspace_site(two):
    html = server.render_public_site(two, _tenant(two, "tntAAAA1111"))
    assert 'href="/site/tntAAAA1111"' in html
