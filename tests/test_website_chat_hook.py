"""2026-12-18: a website lead webhook is labelled "Website chat or lead sync", not WhatsApp.

The owner can change what a webhook does without changing its address or signing secret.
"""
import hashlib
import hmac
import json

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
    return Store(str(tmp_path / "website-chat.json"))


def _login(store, email):
    st, body, _ = api.handle(store, "POST", "/api/v1/auth/login", {}, {"email": email, "password": DEMO_PW}, {}, "127.0.0.1", None)
    assert st == 200, body
    return body["token"]


def _call(store, token, method, path, body=None, raw=None, extra=None):
    headers = {"authorization": f"Bearer {token}", "x-csrf-token": sec.csrf_token(token)}
    headers.update(extra or {})
    return api.handle(store, method, path, {}, body or {}, headers, "127.0.0.1", token, raw)


def _tid(store):
    return store.db["tenants"][0]["id"]


def _make_hook(store, token, action="lead.capture"):
    st, body, _ = _call(store, token, "POST", "/api/v1/connectors/inbound-hooks",
                        {"name": "Website enquiry form", "target_action": action,
                         "field_map": {"name": "u.n", "phone": "u.p", "text": "u.m"}})
    assert st == 200, body
    return body["inbound_hook"]["id"], body["signing_secret_once"]


def _send(store, hid, secret, text="Interested in a corner plot"):
    body = {"u": {"n": "Test Buyer", "p": "+919855667788", "m": text}}
    raw = json.dumps(body).encode("utf-8")
    sig = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    return api.handle(store, "POST", f"/api/v1/webhooks/custom/{hid}", {}, body,
                      {"x-webhook-signature": sig}, "127.0.0.1", None, raw)


def test_a_website_lead_is_labelled_website_chat_not_whatsapp(store):
    token = _login(store, OWNER)
    hid, secret = _make_hook(store, token)
    st, body, _ = _send(store, hid, secret)
    assert st == 200, body
    tid = _tid(store)
    contact = next(c for c in store.all("contacts", tid) if c["id"] == body["contact_id"])
    assert contact["source"] == "Website chat or lead sync"
    conv = next(c for c in store.all("conversations", tid) if c["contact_id"] == body["contact_id"])
    assert conv["channel"] == "webchat"
    assert all(m["channel"] == "webchat" for m in conv["messages"])


def test_the_owner_can_change_what_a_webhook_does_and_the_address_stays(store):
    token = _login(store, OWNER)
    hid, secret = _make_hook(store, token, action="whatsapp.inbound")
    st, body, _ = _call(store, token, "PATCH", f"/api/v1/connectors/inbound-hooks/{hid}", {"target_action": "lead.capture"})
    assert st == 200, body
    assert body["inbound_hook"]["target_action"] == "lead.capture"
    assert body["inbound_hook"]["endpoint_path"] == f"/api/v1/webhooks/custom/{hid}"
    # The same secret still signs correctly, and the new behaviour applies at once.
    st, sent, _ = _send(store, hid, secret)
    assert st == 200, sent
    tid = _tid(store)
    conv = next(c for c in store.all("conversations", tid) if c["contact_id"] == sent["contact_id"])
    assert conv["channel"] == "webchat"


def test_an_agent_cannot_change_a_webhook(store):
    owner = _login(store, OWNER)
    hid, _ = _make_hook(store, owner)
    agent = _login(store, AGENT)
    st, body, _ = _call(store, agent, "PATCH", f"/api/v1/connectors/inbound-hooks/{hid}", {"target_action": "call.log"})
    assert st == 403, body


def test_an_unknown_type_is_refused(store):
    token = _login(store, OWNER)
    hid, _ = _make_hook(store, token)
    st, body, _ = _call(store, token, "PATCH", f"/api/v1/connectors/inbound-hooks/{hid}", {"target_action": "delete.everything"})
    assert st == 422, body
