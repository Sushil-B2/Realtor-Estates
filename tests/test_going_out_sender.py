"""Going out (outbound webhooks) really sends: each endpoint gets its own signing secret (shown once),
every delivery is signed, a refused delivery is not retried, a server error gets one more try,
redirects are never followed, the egress allowlist is checked on every send, and the payload carries
no phone number. Deliveries run on a background thread, so the tests wait for the log to fill in.

One login per module: the login limiter (about 10 per account per process) is the constraint here.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import time

import pytest

from app import api
from app.store import Store


TEST_HOSTS = {
    "hooks.example-crm.test", "refuse.example-crm.test",
    "flaky.example-crm.test", "removeme.example-crm.test",
}


@pytest.fixture(autouse=True)
def _allow_only_test_hosts(monkeypatch):
    """The egress allowlist is real and stays real: only the test receivers are added, nothing else."""
    monkeypatch.setattr(api.sec, "tenant_egress_hosts", lambda tenant: set(TEST_HOSTS))


@pytest.fixture(scope="module")
def owner(tmp_path_factory):
    store = Store(str(tmp_path_factory.mktemp("going-out") / "store.json"))
    _, login_doc, _ = api.handle(
        store, "POST", "/api/v1/auth/login", {},
        {"email": "owner@realtorestates.app", "password": "Demo@12345!"},
        {}, "127.0.0.1", None,
    )
    tid = next(u["tenant_id"] for u in store.db["users"] if u["email"] == "owner@realtorestates.app")
    return store, {"authorization": f"Bearer {login_doc['token']}"}, tid


def _create(store, hdr, url="https://hooks.example-crm.test/in", events=None):
    body = {"url": url}
    if events is not None:
        body["events"] = events
    st, doc, _ = api.handle(store, "POST", "/api/v1/webhooks", {}, body, hdr, "127.0.0.1", None)
    assert st == 200, doc
    return doc


def _wait_for(predicate, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        value = predicate()
        if value:
            return value
        time.sleep(0.02)
    raise AssertionError("timed out waiting for the Going out sender")


def _outbound_rows(store, tid):
    return [d for d in store.all("deliveries", tid) if d.get("kind") == "outbound"]


def test_create_returns_secret_once_and_never_lists_it(owner):
    store, hdr, tid = owner
    doc = _create(store, hdr)
    secret = doc["signing_secret_once"]
    assert secret.startswith("whsec_") and len(secret) == len("whsec_") + 48
    assert "secret_enc" not in doc["webhook"]
    assert secret not in json.dumps(doc["webhook"])
    _, listed, _ = api.handle(store, "GET", "/api/v1/webhooks", {}, {}, hdr, "127.0.0.1", None)
    blob = json.dumps(listed)
    assert secret not in blob and "secret_enc" not in blob
    stored = next(w for w in listed["webhooks"] if w["id"] == doc["webhook"]["id"])
    assert stored["secret_hint"].endswith(secret[-4:])


def test_unknown_event_names_are_refused(owner):
    store, hdr, tid = owner
    st, doc, _ = api.handle(store, "POST", "/api/v1/webhooks", {},
                            {"url": "https://hooks.example-crm.test/in", "events": ["contact.deleted"]},
                            hdr, "127.0.0.1", None)
    assert st == 422 and "contact.deleted" in doc["error"]["message"]


def test_contact_created_is_signed_and_carries_no_phone(owner, monkeypatch):
    store, hdr, tid = owner
    sent = []

    def fake_post(url, body, headers, timeout):
        sent.append((url, body, dict(headers), timeout))
        return 200

    monkeypatch.setattr(api, "_outbound_post", fake_post)
    created = _create(store, hdr, events=["contact.created"])
    secret = created["signing_secret_once"]

    st, _, _ = api.handle(store, "POST", "/api/v1/contacts", {},
                          {"name": "Sender Test", "phone": "+919822001122"}, hdr, "127.0.0.1", None)
    assert st == 200

    # Earlier tests left endpoints on the same event, so one contact fans out to several
    # receivers. The delivery meant for THIS endpoint is the one that verifies with ITS secret.
    def _mine():
        for url, body, headers, timeout in sent:
            ts = headers.get("X-Webhook-Timestamp", "")
            want = hmac.new(secret.encode(), ts.encode() + b"." + body, hashlib.sha256).hexdigest()
            if headers.get("X-Webhook-Signature") == f"v1={want}":
                return url, body, headers, timeout
        return None

    url, body, headers, timeout = _wait_for(_mine)
    assert url == "https://hooks.example-crm.test/in"
    assert timeout == 4.0
    assert b"+919822001122" not in body and b"Sender Test" not in body
    event = json.loads(body)
    assert event["event"] == "contact.created" and event["id"].startswith("evt")
    assert event["data"]["contact_id"].startswith("cnt")
    assert headers["X-Webhook-Id"] == event["id"]
    assert all(b"+919822001122" not in body for _, body, _, _ in sent), "no delivery may carry the phone"

    wid = created["webhook"]["id"]
    row = _wait_for(lambda: next((d for d in _outbound_rows(store, tid)
                                  if d["event"] == "contact.created" and d["webhook_id"] == wid), None))
    assert row["status"] == "delivered" and row["code"] == 200 and row["attempts"] == 1


def test_refused_delivery_is_not_retried(owner, monkeypatch):
    store, hdr, tid = owner
    calls = []
    monkeypatch.setattr(api, "_outbound_post", lambda *a, **k: calls.append(1) or 410)
    created = _create(store, hdr, url="https://refuse.example-crm.test/in", events=["appointment.confirmed"])
    wid = created["webhook"]["id"]
    api._send_outbound(store, tid, {}, store.get("webhooks", tid, wid), "appointment.confirmed", {"visit_id": "vis1"})
    row = _outbound_rows(store, tid)[-1]
    assert len(calls) == 1 and row["attempts"] == 1
    assert row["status"] == "failed" and row["code"] == 410


def test_server_error_gets_one_more_attempt_then_is_logged(owner, monkeypatch):
    store, hdr, tid = owner
    calls = []
    monkeypatch.setattr(api, "_outbound_post", lambda *a, **k: calls.append(1) or 503)
    created = _create(store, hdr, url="https://flaky.example-crm.test/in", events=["deal.stage_changed"])
    api._send_outbound(store, tid, {}, store.get("webhooks", tid, created["webhook"]["id"]),
                       "deal.stage_changed", {"deal_id": "dl1"})
    row = _outbound_rows(store, tid)[-1]
    assert len(calls) == 2 and row["attempts"] == 2 and row["status"] == "failed"


def test_redirects_are_not_followed():
    handler = api._NoRedirect()
    assert handler.redirect_request(None, None, 302, "Found", {}, "https://elsewhere.example/") is None


def test_egress_is_checked_on_every_send(owner, monkeypatch):
    store, hdr, tid = owner
    monkeypatch.setattr(api, "_outbound_post", lambda *a, **k: pytest.fail("must not send to a blocked host"))
    created = _create(store, hdr, url="https://hooks.example-crm.test/in", events=["contact.created"])
    w = dict(store.get("webhooks", tid, created["webhook"]["id"]))
    w["url"] = "https://169.254.169.254/latest/meta-data"
    api._send_outbound(store, tid, {}, w, "contact.created", {"contact_id": "cnt1"})
    row = _outbound_rows(store, tid)[-1]
    assert row["status"] == "failed" and row["attempts"] == 0
    assert "egress" in row["reason"].lower()


def test_endpoint_can_be_removed(owner):
    store, hdr, tid = owner
    created = _create(store, hdr, url="https://removeme.example-crm.test/in")
    wid = created["webhook"]["id"]
    st, _, _ = api.handle(store, "DELETE", f"/api/v1/webhooks/{wid}", {}, {}, hdr, "127.0.0.1", None)
    assert st == 200
    _, listed, _ = api.handle(store, "GET", "/api/v1/webhooks", {}, {}, hdr, "127.0.0.1", None)
    assert all(w["id"] != wid for w in listed["webhooks"])


def _row_for(store, tid, wid, event):
    return _wait_for(lambda: next((d for d in _outbound_rows(store, tid)
                                   if d["event"] == event and d["webhook_id"] == wid), None))


def test_deal_stage_change_is_sent_with_stage_names_only(owner, monkeypatch):
    store, hdr, tid = owner
    sent = []
    monkeypatch.setattr(api, "_outbound_post", lambda url, body, headers, timeout: sent.append(body) or 200)
    created = _create(store, hdr, events=["deal.stage_changed"])
    wid = created["webhook"]["id"]
    deal = store.insert("deals", tid, {"title": "Flat 4B", "stage": "negotiation", "contact_id": "cnt_test", "value": 5000000})
    st, doc, _ = api.handle(store, "POST", f"/api/v1/deals/{deal['id']}/advance", {},
                            {"stage": "lost", "force": True}, hdr, "127.0.0.1", None)
    assert st == 200, doc
    row = _row_for(store, tid, wid, "deal.stage_changed")
    assert row["status"] == "delivered"
    body = json.loads(next(b for b in sent if b"deal.stage_changed" in b))
    assert body["data"] == {"deal_id": deal["id"], "contact_id": "cnt_test", "from": "negotiation", "to": "lost"}
    assert b"5000000" not in next(b for b in sent if b"deal.stage_changed" in b), "deal value is not sent"


def test_confirmed_visit_is_sent(owner, monkeypatch):
    store, hdr, tid = owner
    monkeypatch.setattr(api, "_outbound_post", lambda *a, **k: 204)
    created = _create(store, hdr, events=["appointment.confirmed"])
    wid = created["webhook"]["id"]
    visit = store.insert("site_visits", tid, {"contact_id": "cnt_vis", "property_id": "prp_vis",
                                              "status": "scheduled", "scheduled_at": 1900000000, "duration_min": 45})
    st, doc, _ = api.handle(store, "PATCH", f"/api/v1/site-visits/{visit['id']}", {},
                            {"status": "confirmed"}, hdr, "127.0.0.1", None)
    assert st == 200, doc
    row = _row_for(store, tid, wid, "appointment.confirmed")
    assert row["status"] == "delivered" and row["code"] == 204
