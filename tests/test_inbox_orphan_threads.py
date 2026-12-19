"""Messages must never list a thread that cannot be opened.

Bug seen on production (Dec 2026): Messages showed "Contact not found" because the
first conversation in the list pointed at a contact that no longer existed. The
list now skips such conversations, so every listed thread opens.
"""
from __future__ import annotations

import pytest

from app import api
from app.store import Store


@pytest.fixture()
def owner_store(tmp_path):
    store = Store(str(tmp_path / "store.json"))
    tid = store.db["tenants"][0]["id"]
    _, login_doc, _ = api.handle(
        store, "POST", "/api/v1/auth/login", {},
        {"email": "owner@realtorestates.app", "password": "Demo@12345!"},
        {}, "127.0.0.1", None,
    )
    return store, tid, login_doc["token"]


def test_orphan_conversation_is_not_listed_and_real_threads_open(owner_store):
    store, tid, token = owner_store
    hdr = {"authorization": f"Bearer {token}"}

    _, c_doc, _ = api.handle(
        store, "POST", "/api/v1/contacts", {},
        {"name": "Asha Patil", "phone": "+919811000111", "consent": {"status": "granted"}},
        hdr, "127.0.0.1", None,
    )
    assert "contact" in c_doc, c_doc
    real_id = c_doc["contact"]["id"]
    store.insert("conversations", tid, {
        "contact_id": real_id, "channel": "whatsapp", "unread": 0,
        "messages": [{"dir": "in", "text": "Hi, is plot 4 free?", "at": 1}], "last_at": 1,
    }, prefix="cnv")
    # An orphan: its contact does not exist in this workspace.
    store.insert("conversations", tid, {
        "contact_id": "cnt_deleted_0000", "channel": "sms", "unread": 1,
        "messages": [{"dir": "in", "text": "old thread", "at": 2}], "last_at": 2,
    }, prefix="cnv")

    st, inbox_doc, _ = api.handle(store, "GET", "/api/v1/inbox", {}, {}, hdr, "127.0.0.1", None)
    assert st == 200
    listed = [t["contact_id"] for t in inbox_doc["threads"]]
    assert "cnt_deleted_0000" not in listed
    assert real_id in listed

    # Every thread the list returns must open without an error.
    for cid in listed:
        st_t, thread_doc, _ = api.handle(store, "GET", f"/api/v1/inbox/{cid}", {}, {}, hdr, "127.0.0.1", None)
        assert st_t == 200, thread_doc
