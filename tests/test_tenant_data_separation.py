"""Regression: proof-workspace teardown must only remove proof workspaces owned by the caller.

The HTTP route (DELETE /api/v1/demo/proof-tenants/{ptid}) passes the caller's workspace id.
A proof workspace with no recorded parent must not be deletable by another workspace.
"""
import pytest

import app.phase4_platform as p4


class FakeStore:
    def __init__(self, tenants):
        self.db = {"tenants": list(tenants), "audit": []}

    def all(self, coll, tid):
        return [r for r in self.db.get(coll, []) if r.get("tenant_id") == tid]

    def remove(self, coll, tid, rid):
        self.db[coll] = [r for r in self.db.get(coll, []) if r.get("id") != rid]
        return True


def _proof(tid, parent):
    row = {"id": tid, "is_proof_tenant": True}
    if parent is not None:
        row["parent_tenant_id"] = parent
    return row


def test_owner_can_remove_its_own_proof_workspace():
    store = FakeStore([_proof("tnt_proof_a", "tnt_owner")])
    res = p4.destroy_disposable_proof_tenant(store, "tnt_proof_a", caller_tid="tnt_owner")
    assert res["destroyed_tenant_id"] == "tnt_proof_a"


def test_another_workspace_cannot_remove_a_proof_workspace_it_does_not_own():
    store = FakeStore([_proof("tnt_proof_b", "tnt_someone_else")])
    with pytest.raises(PermissionError):
        p4.destroy_disposable_proof_tenant(store, "tnt_proof_b", caller_tid="tnt_owner")


def test_a_proof_workspace_with_no_recorded_parent_is_not_removable_by_a_caller():
    store = FakeStore([_proof("tnt_proof_c", None)])
    with pytest.raises(PermissionError):
        p4.destroy_disposable_proof_tenant(store, "tnt_proof_c", caller_tid="tnt_owner")


def test_a_real_workspace_is_never_removed():
    store = FakeStore([{"id": "tnt_real", "parent_tenant_id": "tnt_owner"}])
    with pytest.raises(PermissionError):
        p4.destroy_disposable_proof_tenant(store, "tnt_real", caller_tid="tnt_owner")
