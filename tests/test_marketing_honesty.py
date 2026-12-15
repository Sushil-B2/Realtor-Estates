"""docs/56 honesty contract (H1-H4). Synthetic data only; no provider is contacted."""
from __future__ import annotations

from pathlib import Path

import pytest

from app import api, security as sec
from app.store import Store

PASSWORD = "Harbour-View-Test-Pass-2026"


@pytest.fixture(autouse=True)
def _no_ip_throttle(monkeypatch):
    # Signups here come from 127.0.0.1; the shared per-IP limiter is covered by its own tests.
    monkeypatch.setattr(sec.LIMITER, "check", lambda bucket, ip: (True, 99, 0))


def _signup(store, org, email):
    st, doc, _ = api.handle(store, "POST", "/api/v1/auth/signup", {},
                            {"org_name": org, "email": email, "password": PASSWORD}, {}, "127.0.0.1", None)
    assert st in (200, 201), doc
    st, login, _ = api.handle(store, "POST", "/api/v1/auth/login", {},
                              {"email": email, "password": PASSWORD}, {}, "127.0.0.1", None)
    assert st == 200, login
    return {"authorization": f"Bearer {login['token']}"}


def _call(store, method, path, hdr, body=None):
    return api.handle(store, method, path, {}, body or {}, hdr, "127.0.0.1", None)


@pytest.fixture()
def ws(tmp_path):
    store = Store(str(tmp_path / "store.json"))
    hdr = _signup(store, "Honesty Estates", "honesty@example.test")
    tid = next(u["tenant_id"] for u in store.db["users"] if u["email"] == "honesty@example.test")
    return store, hdr, tid


def _integration(store, tid, slug="whatsapp-cloud"):
    # Signup tenants have no seeded integrations; add one record to act on.
    return store.insert("integrations", tid, {"slug": slug, "name": "WhatsApp Cloud", "category": "whatsapp",
                                              "status": "available", "health": "n/a", "scopes": []}, prefix="int")


def test_h1_connect_never_marks_a_provider_connection_live(ws):
    store, hdr, tid = ws
    slug = _integration(store, tid)["slug"]
    st, doc, _ = _call(store, "POST", f"/api/v1/integrations/{slug}/connect", hdr)
    assert st == 409, doc
    assert "NOT_CONFIGURED" in repr(doc)
    after = next(i for i in store.all("integrations", tid) if i["slug"] == slug)
    assert after["status"] == "available"
    assert "connected_at" not in after


def test_h1_disconnect_still_works(ws):
    store, hdr, tid = ws
    slug = _integration(store, tid, "sms-gateway")["slug"]
    st, doc, _ = _call(store, "POST", f"/api/v1/integrations/{slug}/disconnect", hdr)
    assert st == 200, doc


def test_h2_every_campaign_reports_platform_sync(ws):
    store, hdr, tid = ws
    store.insert("campaigns", tid, {"name": "Test search", "platform": "google_ads", "status": "active",
                                    "budget_daily": 1000, "objective": "leads"}, prefix="cmp")
    st, doc, _ = _call(store, "GET", "/api/v1/campaigns", hdr)
    assert st == 200, doc
    assert doc["campaigns"], doc
    assert all(c.get("platform_sync") == "not_connected" for c in doc["campaigns"])
    cid = doc["campaigns"][0]["id"]
    st, doc, _ = _call(store, "PATCH", f"/api/v1/campaigns/{cid}", hdr, {"status": "paused"})
    assert st == 200, doc
    assert doc["campaign"]["platform_sync"] == "not_connected"


def test_h3_social_patch_cannot_set_published(ws):
    store, hdr, tid = ws
    post = store.insert("social", tid, {"text": "Plot update for the Nanded belt.", "channel": "instagram",
                                        "status": "draft"}, prefix="soc")
    st, doc, _ = _call(store, "PATCH", f"/api/v1/social/{post['id']}", hdr, {"status": "published"})
    assert st == 422, doc
    assert "USE_PUBLISH_ROUTE" in repr(doc)
    assert store.get("social", tid, post["id"])["status"] == "draft"


def test_h3_publish_route_reports_local_twin_when_no_channel(ws):
    store, hdr, tid = ws
    post = store.insert("social", tid, {"text": "Plot update for the Nanded belt.", "channel": "instagram",
                                        "status": "draft"}, prefix="soc")
    st, doc, _ = _call(store, "POST", f"/api/v1/social/{post['id']}/publish", hdr, {})
    assert st == 200, doc
    assert doc["delivery_mode"] == "local_twin"
    assert doc["post"]["delivery_mode"] == "local_twin"


def test_h3_publish_route_still_applies_rera_gate(ws):
    store, hdr, tid = ws
    post = store.insert("social", tid, {"text": "Guaranteed returns of 40% on every plot, risk free!",
                                        "channel": "instagram", "status": "draft"}, prefix="soc")
    st, doc, _ = _call(store, "POST", f"/api/v1/social/{post['id']}/publish", hdr, {})
    assert st == 422, doc
    assert store.get("social", tid, post["id"])["status"] == "draft"


def test_h4_notices_are_present_in_the_views():
    root = Path(__file__).resolve().parents[1] / "web" / "js"
    growth = (root / "views-growth.js").read_text(encoding="utf-8")
    platform = (root / "views-platform.js").read_text(encoding="utf-8")
    assert "Not connected to Google or Meta." in growth
    assert "Pause (CRM only)" in growth
    assert "Mark as posted" in growth
    assert "Nothing was posted: no channel is connected." in growth
    assert "Needs platform app setup" in platform
    assert "only appears when a real connection exists" in platform
