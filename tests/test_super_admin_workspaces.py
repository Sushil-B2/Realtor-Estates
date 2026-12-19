"""1.45.5: the Super Admin sees and controls every workspace (docs/01 section 11.2). Live server.

A workspace that signs up itself is 'Awaiting approval' until the Super Admin approves it. Approve
puts it on a plan. Suspend, restore, end and restore-subscription lock or open everyone inside it.
Each dangerous action needs a fresh confirmation (423 without it). Nothing here reads leads or contacts.
"""
from __future__ import annotations

import uuid

from conftest import Session, step_up_headers
from test_subaccount_control import _provision

PW = "Child@Pass12345"


def _my_tid(session: Session) -> str:
    return session.call("GET", "/api/v1/auth/me")[1]["tenant"]["id"]


def _signup(org_tag: str = "") -> tuple[str, str, str]:
    """A workspace that signed up itself (no Super Admin involvement). Returns (tenant_id, name, email)."""
    tag = uuid.uuid4().hex[:8]
    name = f"Signup Realty {org_tag}{tag}"
    email = f"owner.{tag}@signup.example"
    s = Session()
    status, body, _ = s.call("POST", "/api/v1/auth/signup",
                             {"org_name": name, "email": email, "password": PW}, csrf=False)
    assert status in (200, 201), body
    member = Session()
    member.login(email, PW)
    return _my_tid(member), name, email


def _plan_id(owner: Session) -> str:
    status, body, _ = owner.call("PUT", "/api/v1/platform/billing/plans", {"plans": [
        {"name": "Growth", "cycle": "monthly", "currency": "INR", "amount": 2999}]})
    assert status == 200, body
    return body["plans"][0]["id"]


def _approve(owner: Session, tid: str, plan_id: str) -> dict:
    status, body, _ = owner.call("POST", f"/api/v1/platform/workspaces/{tid}/approve",
                                 {"plan_id": plan_id, "months": 1},
                                 headers=step_up_headers(owner, "workspace_approve", tid))
    assert status == 200, body
    return body["workspace"]


def test_the_list_is_super_admin_only_and_holds_every_workspace(owner, viewer, other_tenant):
    status, _, _ = viewer.call("GET", "/api/v1/platform/workspaces")
    assert status == 403                                    # a viewer fails the role check first
    status, body, _ = other_tenant.call("GET", "/api/v1/platform/workspaces")
    assert status == 403 and body["error"]["code"] == "SUPER_ADMIN_REQUIRED"   # an owner who is not the Super Admin
    sold, _, _ = _provision(owner)
    signed, _, _ = _signup("list ")
    status, body, _ = owner.call("GET", "/api/v1/platform/workspaces")
    assert status == 200, body
    ids = [w["tenant_id"] for w in body["workspaces"]]
    assert sold in ids and signed in ids
    assert _my_tid(owner) not in ids                       # the Super Admin's own root is not a workspace
    row = next(w for w in body["workspaces"] if w["tenant_id"] == signed)
    assert row["status"] == "awaiting_approval" and row["managed"] is False
    for private in ("users", "leads", "contacts", "email", "password_hash", "token", "keys"):
        assert private not in row


def test_a_signed_up_workspace_is_approved_once_and_put_on_a_plan(owner):
    plan = _plan_id(owner)
    tid, _, _ = _signup("approve ")
    ws = _approve(owner, tid, plan)
    assert ws["managed"] is True and ws["status"] == "active" and ws["plan_id"] == plan
    assert ws["billing_paid_until"] > 0
    status, body, _ = owner.call("POST", f"/api/v1/platform/workspaces/{tid}/approve",
                                 {"plan_id": plan, "months": 1})
    assert status == 409 and body["error"]["code"] == "ALREADY_APPROVED"


def test_approve_refuses_a_bad_period_and_the_root_tenant(owner):
    plan = _plan_id(owner)
    tid, _, _ = _signup("period ")
    status, body, _ = owner.call("POST", f"/api/v1/platform/workspaces/{tid}/approve", {"plan_id": plan, "months": 5})
    assert status == 422, body
    status, body, _ = owner.call("POST", f"/api/v1/platform/workspaces/{_my_tid(owner)}/approve",
                                 {"plan_id": plan, "months": 1})
    assert status == 404, body                              # the Super Admin's own root is never a workspace


def test_suspending_a_workspace_locks_everyone_in_it_including_its_owner(owner):
    plan = _plan_id(owner)
    tid, name, email = _signup("suspend ")
    _approve(owner, tid, plan)
    member = Session()
    member.login(email, PW)
    assert member.call("GET", "/api/v1/tenant")[0] == 200
    status, body, _ = owner.call("POST", f"/api/v1/agency/subaccounts/{tid}/suspend",
                                 {"reason": "Payment not received for two months", "typed_name": name},
                                 headers=step_up_headers(owner, "subaccount_suspend", tid))
    assert status == 200, body
    status, body, _ = member.call("GET", "/api/v1/tenant")
    assert status == 403 and body["error"]["code"] == "BUSINESS_SUSPENDED"
    assert owner.call("POST", f"/api/v1/agency/subaccounts/{tid}/unsuspend", {},
                      headers=step_up_headers(owner, "subaccount_unsuspend", tid))[0] == 200
    assert member.call("GET", "/api/v1/tenant")[0] == 200


def test_ending_a_subscription_locks_it_and_restore_works_inside_the_period(owner):
    plan = _plan_id(owner)
    tid, name, email = _signup("end ")
    _approve(owner, tid, plan)
    member = Session()
    member.login(email, PW)
    payload = {"reason": "Customer asked to close the account", "typed_name": name}
    status, body, _ = owner.call("POST", f"/api/v1/platform/workspaces/{tid}/end", payload)
    assert status == 423, body                              # needs a fresh confirmation first
    status, body, _ = owner.call("POST", f"/api/v1/platform/workspaces/{tid}/end", payload,
                                 headers=step_up_headers(owner, "subscription_end", tid))
    assert status == 200, body
    assert body["workspace"]["status"] == "ended" and body["workspace"]["retain_until"] > 0
    status, body, _ = member.call("GET", "/api/v1/tenant")
    assert status == 403 and body["error"]["code"] == "SUBSCRIPTION_ENDED"
    status, body, _ = owner.call("POST", f"/api/v1/platform/workspaces/{tid}/end", payload,
                                 headers=step_up_headers(owner, "subscription_end", tid))
    assert status == 409 and body["error"]["code"] == "ALREADY_ENDED"
    assert owner.call("POST", f"/api/v1/platform/workspaces/{tid}/restore-subscription", {},
                      headers=step_up_headers(owner, "subscription_restore", tid))[0] == 200
    assert member.call("GET", "/api/v1/tenant")[0] == 200


def test_a_plan_change_needs_an_approved_workspace_and_a_different_plan(owner):
    plan = _plan_id(owner)
    tid, _, _ = _signup("plan ")
    status, body, _ = owner.call("POST", f"/api/v1/platform/workspaces/{tid}/plan", {"plan_id": plan})
    assert status == 409 and body["error"]["code"] == "NOT_APPROVED"
    _approve(owner, tid, plan)
    status, body, _ = owner.call("POST", f"/api/v1/platform/workspaces/{tid}/plan", {"plan_id": plan})
    assert status == 409 and body["error"]["code"] == "SAME_PLAN"
