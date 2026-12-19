"""0026: the approval rules the Super Admin audit asked for (docs/01 section 11.2). Live server.

Approve and change plan need a fresh confirmation. A workspace that has not been approved has no
subscription to end. Suspending an unapproved workspace does not approve it. The label is 'Awaiting approval'.
"""
from __future__ import annotations

from conftest import Session, step_up_headers
from test_super_admin_workspaces import PW, _approve, _plan_id, _signup


def test_approve_and_plan_change_need_a_fresh_confirmation(owner):
    plan = _plan_id(owner)
    tid, _, _ = _signup("confirm ")
    status, body, _ = owner.call("POST", f"/api/v1/platform/workspaces/{tid}/approve", {"plan_id": plan, "months": 1})
    assert status == 423 and body["error"]["code"] == "STEP_UP_REQUIRED"
    _approve(owner, tid, plan)                                  # with a confirmation
    status, body, _ = owner.call("PUT", "/api/v1/platform/billing/plans", {"plans": [
        {"name": "Growth", "cycle": "monthly", "currency": "INR", "amount": 2999},
        {"name": "Scale", "cycle": "monthly", "currency": "INR", "amount": 5999}]})
    assert status == 200, body
    other = next(p["id"] for p in body["plans"] if p["name"] == "Scale")
    status, body, _ = owner.call("POST", f"/api/v1/platform/workspaces/{tid}/plan", {"plan_id": other})
    assert status == 423 and body["error"]["code"] == "STEP_UP_REQUIRED"
    status, body, _ = owner.call("POST", f"/api/v1/platform/workspaces/{tid}/plan", {"plan_id": other},
                                 headers=step_up_headers(owner, "workspace_plan", tid))
    assert status == 200, body
    assert body["workspace"]["plan_id"] == other


def test_an_unapproved_workspace_cannot_be_ended(owner):
    _plan_id(owner)
    tid, name, _ = _signup("noend ")
    status, body, _ = owner.call("POST", f"/api/v1/platform/workspaces/{tid}/end",
                                 {"reason": "Customer asked to close the account", "typed_name": name},
                                 headers=step_up_headers(owner, "subscription_end", tid))
    assert status == 409 and body["error"]["code"] == "NOT_APPROVED"


def test_suspending_an_unapproved_workspace_does_not_approve_it(owner):
    tid, name, _ = _signup("susp ")
    status, body, _ = owner.call("POST", f"/api/v1/agency/subaccounts/{tid}/suspend",
                                 {"reason": "Looks like a test sign-up", "typed_name": name},
                                 headers=step_up_headers(owner, "subaccount_suspend", tid))
    assert status == 200, body
    row = next(w for w in owner.call("GET", "/api/v1/platform/workspaces")[1]["workspaces"] if w["tenant_id"] == tid)
    assert row["managed"] is False and row["status"] == "suspended"
    assert owner.call("POST", f"/api/v1/agency/subaccounts/{tid}/unsuspend", {},
                      headers=step_up_headers(owner, "subaccount_unsuspend", tid))[0] == 200
    row = next(w for w in owner.call("GET", "/api/v1/platform/workspaces")[1]["workspaces"] if w["tenant_id"] == tid)
    assert row["managed"] is False and row["status"] == "awaiting_approval" and row["status_label"] == "Awaiting approval"


def test_saving_a_workspace_setting_does_not_approve_it(owner):
    """Gap (c): only approve sets platform_managed. A suspend on an unapproved workspace must not."""
    tid, name, _ = _signup("flag ")
    owner.call("POST", f"/api/v1/agency/subaccounts/{tid}/suspend",
               {"reason": "Looks like a test sign-up", "typed_name": name},
               headers=step_up_headers(owner, "subaccount_suspend", tid))
    owner.call("POST", f"/api/v1/agency/subaccounts/{tid}/unsuspend", {},
               headers=step_up_headers(owner, "subaccount_unsuspend", tid))
    row = next(w for w in owner.call("GET", "/api/v1/platform/workspaces")[1]["workspaces"] if w["tenant_id"] == tid)
    assert row["managed"] is False
