"""Deleting a lead: owner and manager only, typed confirmation, 15-day bin.

Rules under test (version 1.41.3, docs/53 section 14):
  1. Owner, admin and manager may delete a lead by default (1.42.3, the PRD's table). Agents and viewers get 403.
     The Owner can narrow admin or manager in the permission table (tests/test_team_permissions.py).
  2. The request must carry the typed word DELETE, or it is refused before anything moves.
  3. The delete needs a fresh step-up confirmation for that one lead (423 without it).
  4. A lead with an open deal cannot be deleted (409) until the deal is won or lost.
  5. A deleted lead leaves the pipeline and sits in the bin (Deleted leads) for 15 days.
  6. Restore brings it back; after 15 days it is purged for good.
  8. (1.41.6) The confirmation names the lead it is for, so the screen can confirm it.
  7. Another workspace never sees it, and a DPDP erasure still works on it.
"""
from __future__ import annotations

import pytest

from conftest import BASE, Session, step_up_headers  # noqa: F401
import app.api as api

DAY = 86400


_PHONES = iter(range(1, 10_000_000))


def _new_lead(owner, name="Lead To Delete"):
    # each lead gets its own number: the workspace refuses a duplicate phone
    phone = f"+91982{next(_PHONES):07d}"
    status, body, _ = owner.call("POST", "/api/v1/contacts",
                                 {"name": name, "phone": phone, "city": "Nanded"})
    assert status in (200, 201), body
    return body["contact"]["id"]


@pytest.fixture()
def manager():
    s = Session()
    s.login("manager@realtorestates.app")
    return s


# ---------------------------------------------------------------- HTTP ---------

def test_viewer_cannot_delete_a_lead(owner, viewer):
    cid = _new_lead(owner)
    status, body, _ = viewer.call("DELETE", f"/api/v1/contacts/{cid}", {"confirm": "DELETE"})
    assert status in (403, 404), body
    assert owner.call("GET", f"/api/v1/contacts/{cid}")[0] == 200


def test_delete_needs_the_typed_word(owner):
    cid = _new_lead(owner)
    status, body, _ = owner.call("DELETE", f"/api/v1/contacts/{cid}", {"confirm": "delete"})
    assert status == 400
    assert body["error"]["code"] == "CONFIRM_REQUIRED"
    assert owner.call("GET", f"/api/v1/contacts/{cid}")[0] == 200


def test_delete_needs_a_fresh_confirmation(owner):
    cid = _new_lead(owner)
    status, body, _ = owner.call("DELETE", f"/api/v1/contacts/{cid}", {"confirm": "DELETE"})
    assert status == 423
    assert body["error"]["code"] == "STEP_UP_REQUIRED"
    assert owner.call("GET", f"/api/v1/contacts/{cid}")[0] == 200


def test_owner_deletes_then_restores(owner):
    cid = _new_lead(owner)
    status, body, _ = owner.call("DELETE", f"/api/v1/contacts/{cid}", {"confirm": "DELETE", "reason": "duplicate"},
                                 headers=step_up_headers(owner, "lead_delete", cid))
    assert status == 200, body
    assert body["deleted"] == cid
    assert body["restore_until"] > 0

    # gone from the pipeline
    assert owner.call("GET", f"/api/v1/contacts/{cid}")[0] == 404
    # listed under Deleted leads (the bin), with who and when
    status, body, _ = owner.call("GET", "/api/v1/leads/deleted")
    assert status == 200
    mine = [r for r in body["leads"] if r["id"] == cid]
    assert mine and mine[0]["delete_reason"] == "duplicate"
    assert mine[0]["restore_until"] > mine[0]["deleted_at"]
    assert body["restore_days"] == 15

    # restore
    status, body, _ = owner.call("POST", f"/api/v1/leads/deleted/{cid}/restore")
    assert status == 200, body
    assert owner.call("GET", f"/api/v1/contacts/{cid}")[0] == 200
    assert all(r["id"] != cid for r in owner.call("GET", "/api/v1/leads/deleted")[1]["leads"])


def test_manager_can_delete_too(owner, manager):
    cid = _new_lead(owner, "Manager Delete")
    status, body, _ = manager.call("DELETE", f"/api/v1/contacts/{cid}", {"confirm": "DELETE"},
                                   headers=step_up_headers(manager, "lead_delete", cid))
    assert status == 200, body
    assert owner.call("GET", f"/api/v1/contacts/{cid}")[0] == 404


def test_restore_twice_is_refused(owner):
    cid = _new_lead(owner)
    owner.call("DELETE", f"/api/v1/contacts/{cid}", {"confirm": "DELETE"},
               headers=step_up_headers(owner, "lead_delete", cid))
    assert owner.call("POST", f"/api/v1/leads/deleted/{cid}/restore")[0] == 200
    status, body, _ = owner.call("POST", f"/api/v1/leads/deleted/{cid}/restore")
    assert status == 404  # no longer in Deleted leads; restoring again is not possible


def test_another_workspace_cannot_see_or_restore_it(owner, other_tenant):
    cid = _new_lead(owner, "Private Lead")
    owner.call("DELETE", f"/api/v1/contacts/{cid}", {"confirm": "DELETE"},
               headers=step_up_headers(owner, "lead_delete", cid))
    listed = other_tenant.call("GET", "/api/v1/leads/deleted")[1]["leads"]
    assert all(r["id"] != cid for r in listed)
    assert other_tenant.call("POST", f"/api/v1/leads/deleted/{cid}/restore")[0] == 404


def test_erasure_still_works_on_a_deleted_lead(owner):
    cid = _new_lead(owner, "Erase Me")
    owner.call("DELETE", f"/api/v1/contacts/{cid}", {"confirm": "DELETE"},
               headers=step_up_headers(owner, "lead_delete", cid))
    status, body, _ = owner.call("POST", f"/api/v1/contacts/{cid}/erase", {"reason": "DPDP request"})
    assert status == 200, body
    assert body["erased"] is True
    assert all(r["id"] != cid for r in owner.call("GET", "/api/v1/leads/deleted")[1]["leads"])


# ------------------------------------------------------- rules (no server) -----

class _Store:
    def __init__(self, db):
        self.db = {k: list(v) for k, v in db.items()}

    def get(self, coll, tid, rid):
        return next((dict(r) for r in self.db.get(coll, [])
                     if r.get("id") == rid and r.get("tenant_id") == tid), None)

    def all(self, coll, tid):
        return [dict(r) for r in self.db.get(coll, []) if r.get("tenant_id") == tid]

    def insert(self, coll, tid, doc):
        self.db.setdefault(coll, []).append({**doc, "tenant_id": tid})
        return doc

    def remove(self, coll, tid, rid):
        before = len(self.db.get(coll, []))
        self.db[coll] = [r for r in self.db.get(coll, []) if not (r.get("id") == rid and r.get("tenant_id") == tid)]
        return len(self.db[coll]) != before


class _Ctx:
    def __init__(self, store, body=None, params=None, role="manager"):
        self.store, self.tid = store, "tnt_t"
        self.user = {"email": f"{role}@example.test", "role": role}
        self.body = body or {}
        self.params = params or {}
        self.audited = []
        self._role = role

    def require(self, action):
        if action == "delete_lead" and self._role not in ("owner", "manager"):
            raise api.ApiError(403, "FORBIDDEN_SCOPE", "no")

    def require_step_up(self, action, target=""):
        return {}

    def body_str(self, key, max_len=2000, required=False):
        return str(self.body.get(key, ""))[:max_len]

    def audit(self, action, target="", meta=None):
        self.audited.append(action)


def _lead(cid="cnt_x", **over):
    doc = {"id": cid, "tenant_id": "tnt_t", "name": "A", "created_at": 1, "updated_at": 1}
    doc.update(over)
    return doc


def test_open_deal_blocks_the_delete():
    store = _Store({"contacts": [_lead()], "deals": [{"id": "d1", "tenant_id": "tnt_t",
                                                       "contact_id": "cnt_x", "stage": "negotiation"}]})
    with pytest.raises(api.ApiError) as e:
        api.contacts_delete(_Ctx(store, {"confirm": "DELETE"}, {"cid": "cnt_x"}))
    assert e.value.status == 409 and e.value.code == "LEAD_HAS_OPEN_DEAL"
    assert store.get("contacts", "tnt_t", "cnt_x") is not None


def test_closed_deal_does_not_block_the_delete():
    store = _Store({"contacts": [_lead()], "deals": [{"id": "d1", "tenant_id": "tnt_t",
                                                       "contact_id": "cnt_x", "stage": "won"}]})
    out = api.contacts_delete(_Ctx(store, {"confirm": "DELETE"}, {"cid": "cnt_x"}))
    assert out["deleted"] == "cnt_x"
    assert store.get("contacts", "tnt_t", "cnt_x") is None
    assert store.get("contacts_archive", "tnt_t", "cnt_x") is not None


def test_purge_removes_only_leads_past_the_window():
    now = api.now()
    store = _Store({"contacts_archive": [
        _lead("old", purge_after=now - 1),
        _lead("fresh", purge_after=now + 10 * DAY),
    ]})
    ctx = _Ctx(store)
    assert api._purge_expired_leads(ctx) == 1
    ids = [r["id"] for r in store.all("contacts_archive", "tnt_t")]
    assert ids == ["fresh"]
    assert "contact.purged" in ctx.audited


def test_restore_window_is_fifteen_days():
    assert api.LEAD_RESTORE_DAYS == 15


def test_the_confirmation_names_the_lead_it_is_for(owner):
    """1.41.6 regression. In the browser the confirm step answered "That confirmation was
    for a different record": the 423 did not say which lead, so the screen sent an empty
    target. The 423 now names the lead, and a ticket minted for exactly that works."""
    cid = _new_lead(owner)
    status, body, _ = owner.call("DELETE", f"/api/v1/contacts/{cid}", {"confirm": "DELETE"})
    assert status == 423, body
    named = body["error"]["details"][0]
    assert named["action"] == "lead_delete"
    assert named["target"] == cid
    # what the screen does: confirm for exactly what the 423 named, then send the delete again
    status, ticket, _ = owner.call("POST", "/api/v1/auth/step-up",
                                   {"action": named["action"], "target": named["target"],
                                    "password": "Demo@12345!"})
    assert status == 200, ticket
    status, body, _ = owner.call("DELETE", f"/api/v1/contacts/{cid}", {"confirm": "DELETE"},
                                 headers={"X-Step-Up": ticket["ticket"]})
    assert status == 200, body
    assert owner.call("GET", f"/api/v1/contacts/{cid}")[0] == 404
    assert any(r["id"] == cid for r in owner.call("GET", "/api/v1/leads/deleted")[1]["leads"])


def test_a_lead_binned_under_the_old_sixty_day_rule_follows_the_fifteen_day_bin():
    """1.41.7: a lead deleted before the change kept its 60-day purge date. The bin now
    removes it 15 days after deletion, so one binned 16 days ago goes now."""
    now = api.now()
    store = _Store({"contacts_archive": [
        _lead("old60", deleted_at=now - 16 * DAY, purge_after=now + 44 * DAY),
        _lead("recent", deleted_at=now - 2 * DAY, purge_after=now + 58 * DAY),
    ]})
    ctx = _Ctx(store)
    assert api._purge_expired_leads(ctx) == 1
    ids = [r["id"] for r in store.all("contacts_archive", "tnt_t")]
    assert ids == ["recent"]


def test_bin_date_for_an_old_entry_is_fifteen_days_after_deletion():
    now_s = api.now()
    row = {"deleted_at": now_s - 2 * DAY, "purge_after": now_s + 58 * DAY}
    assert api._bin_until(row) == now_s - 2 * DAY + 15 * DAY
    fresh = {"deleted_at": now_s, "purge_after": now_s + 15 * DAY}
    assert api._bin_until(fresh) == now_s + 15 * DAY
