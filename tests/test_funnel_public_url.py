"""Public funnel URLs are /f/<workspace>/<funnel> (decision 2026-12-14, plan §8o).

Same funnel slug in two workspaces must resolve to the right workspace. An old
/f/<funnel> link must never guess. Synthetic data only.
"""
import pytest

from app import api, security as sec, server
from app.store import Store


def _ws(store, tid, ws_slug, name, funnel_slug, headline, published=True):
    store.insert("tenants", tid, {"id": tid, "name": name, "slug": ws_slug}, prefix="tnt")
    store.db["tenants"][-1]["id"] = tid
    if funnel_slug:
        store.insert("funnels", tid, {"name": f"{name} visit", "slug": funnel_slug, "published": published,
                                      "headline": headline, "sub": "sub", "cta": "Book"}, prefix="fnl")


@pytest.fixture
def store(tmp_path):
    s = Store(str(tmp_path / "s.json"))
    _ws(s, "tntAAAA1111", "alpha-estates", "Alpha Estates", "visit", "Alpha visit headline")
    _ws(s, "tntBBBB2222", "beta-homes", "Beta Homes", "visit", "Beta visit headline")
    _ws(s, "tntCCCC3333", "gamma", "Gamma", "gamma-only", "Gamma headline")
    return s


def _tenant(store, tid):
    return store.get("tenants", tid, tid)


def test_same_funnel_slug_serves_its_own_workspace(store):
    status, html = api.public_funnel_page(store, "visit", ws_slug="alpha-estates")
    assert status == 200 and "Alpha visit headline" in html and "Beta visit headline" not in html
    status, html = api.public_funnel_page(store, "visit", ws_slug="beta-homes")
    assert status == 200 and "Beta visit headline" in html and "Alpha visit headline" not in html


def test_ambiguous_legacy_slug_is_not_found_and_never_guesses(store):
    status, html = api.public_funnel_page(store, "visit")
    assert status == 404
    assert "Alpha visit headline" not in html and "Beta visit headline" not in html
    assert api.resolve_public_funnel(store, "visit") is None
    assert api.public_funnel_legacy_target(store, "visit") is None


def test_unique_legacy_slug_redirects_to_canonical_path(store):
    assert api.public_funnel_legacy_target(store, "gamma-only") == "/f/gamma/gamma-only"
    status, html = api.public_funnel_page(store, "gamma-only")
    assert status == 200 and "Gamma headline" in html


def test_unknown_or_wrong_workspace_is_not_found(store):
    assert api.public_funnel_page(store, "visit", ws_slug="nope")[0] == 404
    assert api.public_funnel_page(store, "gamma-only", ws_slug="alpha-estates")[0] == 404


def test_unpublished_funnel_is_not_public(store):
    _ws(store, "tntDDDD4444", "delta", "Delta", "draft-x", "Delta draft", published=False)
    status, html = api.public_funnel_page(store, "draft-x", ws_slug="delta")
    assert status == 404 and "not published" in html
    assert api.public_funnel_legacy_target(store, "draft-x") is None


def test_page_has_breadcrumb_canonical_jsonld_and_scoped_form(store):
    _, html = api.public_funnel_page(store, "visit", ws_slug="alpha-estates")
    assert 'aria-label="Breadcrumb"' in html
    assert 'rel="canonical" href="/f/alpha-estates/visit"' in html
    assert '"@type": "BreadcrumbList"' in html
    assert 'action="/api/v1/public/funnel/alpha-estates/visit/submit"' in html
    # The JSON must not be able to close its own script tag.
    block = html.split('<script type="application/ld+json">', 1)[1].split("</script>", 1)[0]
    assert "</" not in block


def test_form_token_is_bound_to_its_workspace(store):
    _, html = api.public_funnel_page(store, "visit", ws_slug="alpha-estates")
    token = html.split('name="_ftok" value="', 1)[1].split('"', 1)[0]
    assert sec.verify_funnel_token("alpha-estates/visit", token)[0] is True
    assert sec.verify_funnel_token("beta-homes/visit", token)[0] is False


def test_site_links_use_canonical_path(store):
    html = server.render_public_site(store, _tenant(store, "tntAAAA1111"))
    assert 'href="/f/alpha-estates/visit"' in html
    assert 'href="/f/visit"' not in html


def test_duplicate_workspace_slug_gets_no_scoped_path(store):
    # Older data can hold two workspaces with the same slug. Never send users to a scoped
    # link that would not resolve.
    _ws(store, "tntEEEE5555", "alpha-estates", "Alpha Copy", None, "")
    path = api.public_funnel_path(store, _tenant(store, "tntAAAA1111"), "visit")
    assert not path.startswith("/f/alpha-estates/")
    assert api.public_funnel_legacy_target(store, "gamma-only") == "/f/gamma/gamma-only"
