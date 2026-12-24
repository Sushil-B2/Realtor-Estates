"""Phase 2 (docs/53 §7), second half: LLM keys are owner-only, failed leads and
webhook deliveries say why they failed, and each webhook address keeps its last 20 attempts.
"""
from __future__ import annotations

import hashlib
import hmac
import json
from types import SimpleNamespace

import pytest

from app import api
from app.store import Store


@pytest.fixture()
def owner(tmp_path):
    store = Store(str(tmp_path / "store.json"))
    _, login_doc, _ = api.handle(
        store, "POST", "/api/v1/auth/login", {},
        {"email": "owner@realtorestates.app", "password": "Demo@12345!"},
        {}, "127.0.0.1", None,
    )
    return store, {"authorization": f"Bearer {login_doc['token']}"}


def test_ai_key_changes_are_owner_only():
    api_error = api.ApiError
    manager = SimpleNamespace(role="manager")
    owner_ctx = SimpleNamespace(role="owner")
    with pytest.raises(api_error) as exc:
        api._require_owner_for_ai(manager, "ai")
    assert exc.value.status == 403
    api._require_owner_for_ai(owner_ctx, "ai")  # owner passes
    api._require_owner_for_ai(manager, "voice")  # other categories are unchanged


def test_failed_lead_is_recorded_and_cleared_by_the_next_good_one(owner):
    store, hdr = owner
    _, made, _ = api.handle(store, "POST", "/api/v1/tenant/ingest-keys", {},
                            {"label": "Zapier", "source": "website"}, hdr, "127.0.0.1", None)
    token, key_id = made["token"], made["key"]["id"]

    st, doc, _ = api.handle(store, "POST", "/api/v1/ingest/website", {}, {"name": "No phone"},
                            {"x-ingest-key": token}, "127.0.0.1", None)
    assert st == 422, doc
    _, listed, _ = api.handle(store, "GET", "/api/v1/tenant/ingest-keys", {}, {}, hdr, "127.0.0.1", None)
    row = next(k for k in listed["keys"] if k["id"] == key_id)
    assert row["last_error"], "the rejected lead must leave a plain reason on the key"
    assert row["last_error_at"]

    good = {"name": "Good Lead", "phone": "+919822003344", "city": "Nanded"}
    st, _, _ = api.handle(store, "POST", "/api/v1/ingest/website", {}, good,
                          {"x-ingest-key": token}, "127.0.0.1", None)
    assert st == 200
    _, listed, _ = api.handle(store, "GET", "/api/v1/tenant/ingest-keys", {}, {}, hdr, "127.0.0.1", None)
    row = next(k for k in listed["keys"] if k["id"] == key_id)
    assert row["last_error"] == "" and row["last_used_at"]


def test_webhook_deliveries_show_ok_and_refused_with_plain_reasons(owner):
    store, hdr = owner
    st, made, _ = api.handle(store, "POST", "/api/v1/connectors/inbound-hooks", {},
                             {"name": "Make scenario"}, hdr, "127.0.0.1", None)
    assert st == 200, made
    hid, secret = made["inbound_hook"]["id"], made["signing_secret_once"]
    path = f"/api/v1/webhooks/custom/{hid}"

    body = {"name": "Signed Lead", "phone": "+919822005566", "city": "Nanded", "message": "Hi"}
    raw = json.dumps(body).encode()
    good_sig = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    st_ok, ok_doc, _ = api.handle(store, "POST", path, {}, body,
                                  {"x-webhook-signature": good_sig}, "127.0.0.1", None, raw)
    assert st_ok == 200, ok_doc

    bad_body = {"name": "Forged", "phone": "+919822007788"}
    bad_raw = json.dumps(bad_body).encode()
    st_bad, _, _ = api.handle(store, "POST", path, {}, bad_body,
                              {"x-webhook-signature": "0" * 64}, "127.0.0.1", None, bad_raw)
    assert st_bad == 401

    st_list, listed, _ = api.handle(store, "GET", f"/api/v1/connectors/inbound-hooks/{hid}/deliveries",
                                    {}, {}, hdr, "127.0.0.1", None)
    assert st_list == 200, listed
    rows = listed["deliveries"]
    assert len(rows) == 2
    assert rows[0]["ok"] is False and "signing secret" in rows[0]["reason"]  # newest first
    assert rows[1]["ok"] is True
    assert "+9198" not in json.dumps(listed), "the log must not contain payload data"


def test_delivery_log_keeps_only_the_last_20_per_hook(owner):
    store, _ = owner
    tid = store.db["tenants"][0]["id"]
    ctx = SimpleNamespace(store=store, _inbound_tid=tid)
    for i in range(25):
        api._log_inbound_delivery(ctx, "ihk_test", True, "ACCEPTED", f"attempt {i}")
    api._log_inbound_delivery(ctx, "ihk_other", False, "INVALID_WEBHOOK_SIGNATURE", "other hook")
    mine = [r for r in store.all("deliveries", tid) if r.get("hook_id") == "ihk_test"]
    assert len(mine) == 20
    assert mine[-1]["reason"] == "attempt 24"
    assert any(r.get("hook_id") == "ihk_other" for r in store.all("deliveries", tid))
