"""The Super Admin: one account above every workspace (version 1.42.0, docs/01-PRD.md section 11).

Part A (pure): the bootstrap rules, using an in-memory stand-in for the store.
Part B (live server): who can sell, suspend, bill and list workspaces, what the sign-in response
says, and that a workspace owner cannot make themselves Super Admin through a settings route.
"""
from __future__ import annotations

import uuid

import pytest

import app.platform_admin as pa
from conftest import Session
from test_subaccount_control import _provision


# ============================================================ Part A: pure

class FakeStore:
    def __init__(self):
        self.db = {
            "tenants": [
                {"id": "root", "tenant_id": "root", "name": "Root"},
                {"id": "w1", "tenant_id": "w1", "name": "Workspace one", "parent_agency_tenant_id": "root"},
                {"id": "other", "tenant_id": "other", "name": "Other business"},
            ],
            "users": [
                {"id": "u_owner", "tenant_id": "root", "role": "owner"},
                {"id": "u_mgr", "tenant_id": "root", "role": "manager"},
                {"id": "u_other_owner", "tenant_id": "other", "role": "owner"},
            ],
        }
        self.audits = []

    def update(self, coll, tid, rid, patch):
        row = next(r for r in self.db[coll] if r["id"] == rid and r.get("tenant_id") == tid)
        row.update(patch)
        return row

    def audit(self, tenant_id, actor, action, target="", meta=None):
        self.audits.append((tenant_id, action, target))


def test_bootstrap_sets_exactly_one_super_admin_and_only_once():
    st = FakeStore()
    assert pa.super_admin_tenant(st) is None
    pa.bootstrap(st, "root", "u_owner")
    root = pa.super_admin_tenant(st)
    assert root["id"] == "root" and root["super_admin_user_id"] == "u_owner"
    with pytest.raises(ValueError, match="already set"):
        pa.bootstrap(st, "other", "u_other_owner")
    assert pa.is_super_admin(st, {"id": "u_owner", "tenant_id": "root"})
    assert not pa.is_super_admin(st, {"id": "u_other_owner", "tenant_id": "other"})


def test_bootstrap_refuses_a_non_owner_and_a_workspace_as_root():
    st = FakeStore()
    with pytest.raises(ValueError, match="owner of the root tenant"):
        pa.bootstrap(st, "root", "u_mgr")
    with pytest.raises(ValueError, match="cannot be a workspace"):
        pa.bootstrap(st, "w1", "u_owner")
    assert pa.super_admin_tenant(st) is None


def test_a_user_with_the_same_id_in_another_tenant_is_not_the_super_admin():
    st = FakeStore()
    pa.bootstrap(st, "root", "u_owner")
    assert not pa.is_super_admin(st, {"id": "u_owner", "tenant_id": "other"})
    assert not pa.is_super_admin(st, {})
    assert not pa.is_super_admin(st, None)


def test_workspaces_lists_every_tenant_except_the_root():
    # 1.45.5: a workspace that signed up itself is a workspace too, so the Super Admin can approve it
    st = FakeStore()
    assert [t["id"] for t in pa.workspaces(st, "root")] == ["w1", "other"]
    assert "root" not in [t["id"] for t in pa.workspaces(st, "root")]


def test_status_colours_and_words_for_each_state():
    at = 1_000_000
    trial = {"id": "t", "plan": "trial"}
    assert pa.workspace_status(trial, at, "not_set") == {"key": "awaiting_approval", "label": "Awaiting approval", "tone": "blue"}
    approved = {"id": "t", "plan": "growth", "platform_managed": True}
    assert pa.workspace_status(approved, at, "paid")["key"] == "active"
    assert pa.workspace_status(approved, at, "overdue")["tone"] == "red"
    assert pa.workspace_status({**approved, "suspended": True}, at, "paid")["label"] == "Suspended"
    assert pa.workspace_status({**approved, "subscription_ended_at": 5}, at, "paid")["tone"] == "grey"


def test_a_restore_is_allowed_only_inside_the_90_day_period():
    day = pa.DAY
    ended = {"subscription_ended_at": 100, "retain_until": 100 + 90 * day}
    assert pa.can_restore(ended, 100 + 89 * day) == (True, "")
    assert pa.can_restore(ended, 100 + 91 * day) == (False, "RETENTION_PASSED")
    assert pa.can_restore({}, 100) == (False, "NOT_ENDED")


# ============================================================ Part B: live server

def _is_super(session: Session) -> bool:
    status, body, _ = session.call("GET", "/api/v1/auth/me")
    assert status == 200, body
    return bool(body.get("super_admin"))


def test_the_demo_owner_is_the_super_admin_and_the_others_are_not(owner, viewer, other_tenant):
    assert _is_super(owner) is True
    assert _is_super(viewer) is False
    assert _is_super(other_tenant) is False
    manager = Session()
    manager.login("manager@realtorestates.app")
    assert _is_super(manager) is False


def test_a_business_owner_who_is_not_the_super_admin_cannot_sell_or_list_workspaces(other_tenant):
    status, body, _ = other_tenant.call("GET", "/api/v1/agency/subaccounts")
    assert status == 403 and body["error"]["code"] == "SUPER_ADMIN_REQUIRED"
    status, body, _ = other_tenant.call("POST", "/api/v1/agency/subaccounts",
                                        {"name": "Nope", "admin_email": "x@x.example",
                                         "admin_password": "Child@Pass12345", "admin_name": "X"})
    assert status == 403 and body["error"]["code"] == "SUPER_ADMIN_REQUIRED"
    status, body, _ = other_tenant.call("GET", "/api/v1/payment-requests")
    assert status == 403 and body["error"]["code"] == "SUPER_ADMIN_REQUIRED"
    status, body, _ = other_tenant.call("GET", "/api/v1/agency/rebilling")
    assert status == 403 and body["error"]["code"] == "SUPER_ADMIN_REQUIRED"


def test_the_super_admin_sells_a_workspace_and_sees_only_control_fields(owner):
    tid, name, _ = _provision(owner)
    rows = owner.call("GET", "/api/v1/agency/subaccounts")[1]["subaccounts"]
    mine = next(r for r in rows if r["tenant_id"] == tid)
    assert mine["name"] == name
    # the Super Admin's list carries control data only, never the workspace's leads, contacts or team
    for private in ("leads", "contacts", "users", "deals", "messages", "activities"):
        assert private not in mine


def test_a_workspace_owner_keeps_full_control_of_its_own_business_but_not_the_list(owner):
    tid, _, email = _provision(owner)
    child = Session()
    child.login(email, "Child@Pass12345")
    assert _is_super(child) is False
    status, body, _ = child.call("GET", "/api/v1/agency/subaccounts")
    assert status == 403 and body["error"]["code"] == "SUPER_ADMIN_REQUIRED"
    # its own business settings still work
    status, body, _ = child.call("GET", "/api/v1/tenant")
    assert status == 200


def test_a_business_owner_cannot_make_itself_super_admin_through_settings(other_tenant):
    me = other_tenant.call("GET", "/api/v1/auth/me")[1]["user"]
    other_tenant.call("PATCH", "/api/v1/tenant", {"settings": {"super_admin_user_id": me["id"]}})
    other_tenant.call("PATCH", "/api/v1/tenant", {"super_admin_user_id": me["id"]})
    assert _is_super(other_tenant) is False


def test_a_suspension_by_the_super_admin_names_the_provider_not_the_owner(owner):
    from app import subaccount_control as sc
    assert "Contact your provider" in sc.block_message("BUSINESS_SUSPENDED")
    assert "Ask the owner" not in sc.block_message("BUSINESS_SUSPENDED")
