"""Phase 2 (docs/53 §7): API key list, revoke and the 3-step website setup.

The key list shows the last four characters of each key, the test lead is accepted
with a live key, and a revoked key is refused with 401.
"""
from __future__ import annotations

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


def test_key_list_shows_last_four_and_revoke_blocks_ingest(owner):
    store, hdr = owner
    st, made, _ = api.handle(store, "POST", "/api/v1/tenant/ingest-keys", {},
                             {"label": "Make", "source": "website"}, hdr, "127.0.0.1", None)
    assert st == 200, made
    token = made["token"]
    assert made["key"]["last4"] == token[-4:]
    key_id = made["key"]["id"]

    st, listed, _ = api.handle(store, "GET", "/api/v1/tenant/ingest-keys", {}, {}, hdr, "127.0.0.1", None)
    assert st == 200
    row = next(k for k in listed["keys"] if k["id"] == key_id)
    assert row["last4"] == token[-4:] and row["active"] is True
    assert token not in str(listed), "the full key must never be listed again"

    body = {"name": "TEST ONLY setup check", "phone": "+919822001122", "city": "Nanded", "message": "Setup test"}
    st_ok, ok_doc, _ = api.handle(store, "POST", "/api/v1/ingest/website", {}, body,
                                  {"x-ingest-key": token}, "127.0.0.1", None)
    assert st_ok == 200, ok_doc

    st_rev, rev_doc, _ = api.handle(store, "DELETE", f"/api/v1/tenant/ingest-keys/{key_id}", {}, {},
                                    hdr, "127.0.0.1", None)
    assert st_rev == 200 and rev_doc["key"]["active"] is False

    st_after, after_doc, _ = api.handle(store, "POST", "/api/v1/ingest/website", {}, body,
                                        {"x-ingest-key": token}, "127.0.0.1", None)
    assert st_after == 401, after_doc


def test_revoked_key_can_be_deleted_for_good(owner):
    store, hdr = owner
    st, made, _ = api.handle(store, "POST", "/api/v1/tenant/ingest-keys", {},
                             {"label": "Delete me", "source": "website"}, hdr, "127.0.0.1", None)
    assert st == 200, made
    key_id = made["key"]["id"]

    # An active key cannot be deleted: it must be revoked first.
    st_act, act_doc, _ = api.handle(store, "DELETE", f"/api/v1/tenant/ingest-keys/{key_id}/permanent", {}, {},
                                    hdr, "127.0.0.1", None)
    assert st_act == 409, act_doc

    st_rev, _, _ = api.handle(store, "DELETE", f"/api/v1/tenant/ingest-keys/{key_id}", {}, {},
                              hdr, "127.0.0.1", None)
    assert st_rev == 200

    st_del, del_doc, _ = api.handle(store, "DELETE", f"/api/v1/tenant/ingest-keys/{key_id}/permanent", {}, {},
                                    hdr, "127.0.0.1", None)
    assert st_del == 200, del_doc

    st, listed, _ = api.handle(store, "GET", "/api/v1/tenant/ingest-keys", {}, {}, hdr, "127.0.0.1", None)
    assert all(k["id"] != key_id for k in listed["keys"]), "a deleted key must leave the list"

    st_again, _, _ = api.handle(store, "DELETE", f"/api/v1/tenant/ingest-keys/{key_id}/permanent", {}, {},
                                hdr, "127.0.0.1", None)
    assert st_again == 404
