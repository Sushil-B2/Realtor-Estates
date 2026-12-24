"""0032: the Super Admin deletes a workspace (any workspace, never the root).

Live server. Rules under test:
- a reason of at least 10 characters, the exact workspace name typed, and a fresh confirmation (step-up)
- a deleted workspace leaves the Super Admin list at once, including the Ended state
- everyone inside is locked out, owners included, at login and on every request
- deleting it again, or a workspace that does not exist, is 404
- its open tickets leave the Super Admin's support queue
"""
from __future__ import annotations

from conftest import Session, step_up_headers
from test_super_admin_workspaces import PW, _signup
from test_support_sessions import _ticket

REASON = "Customer asked for this test business to be removed"


def _delete(owner: Session, tid: str, name: str, reason: str = REASON, typed: str | None = None, headers=None):
    body = {"reason": reason, "typed_name": name if typed is None else typed}
    return owner.call("POST", f"/api/v1/platform/workspaces/{tid}/delete", body, headers=headers)


def test_delete_needs_a_reason_the_typed_name_and_a_fresh_confirmation(owner):
    tid, name, _ = _signup("del-checks ")
    status, body, _ = _delete(owner, tid, name, reason="too short", headers=step_up_headers(owner, "workspace_delete", tid))
    assert status == 400 and body["error"]["code"] == "REASON_REQUIRED", body
    status, body, _ = _delete(owner, tid, name, typed="not the name", headers=step_up_headers(owner, "workspace_delete", tid))
    assert status == 422 and body["error"]["code"] == "TYPED_NAME_MISMATCH", body
    status, body, _ = _delete(owner, tid, name, headers=None)
    assert status == 423, body  # no fresh confirmation yet


def test_a_deleted_workspace_leaves_the_list_and_everyone_inside_is_locked(owner):
    tid, name, email = _signup("del-gone ")
    member = Session()
    member.login(email, PW)
    status, body, _ = _delete(owner, tid, name, headers=step_up_headers(owner, "workspace_delete", tid))
    assert status == 200, body
    ids = {w["tenant_id"] for w in owner.call("GET", "/api/v1/platform/workspaces")[1]["workspaces"]}
    assert tid not in ids
    status, body, _ = member.call("GET", "/api/v1/auth/me")
    assert status == 403 and body["error"]["code"] == "WORKSPACE_DELETED", body
    fresh = Session()
    status, body, _ = fresh.call("POST", "/api/v1/auth/login", {"email": email, "password": PW}, csrf=False)
    assert status == 403 and body["error"]["code"] == "WORKSPACE_DELETED", body


def test_a_deleted_workspace_cannot_be_deleted_or_managed_again(owner):
    tid, name, _ = _signup("del-twice ")
    assert _delete(owner, tid, name, headers=step_up_headers(owner, "workspace_delete", tid))[0] == 200
    status, body, _ = _delete(owner, tid, name, headers=step_up_headers(owner, "workspace_delete", tid))
    assert status == 404, body
    status, body, _ = owner.call("POST", f"/api/v1/platform/workspaces/{tid}/end", {"reason": REASON, "typed_name": name})
    assert status == 404, body


def test_an_unknown_workspace_is_not_found(owner):
    status, body, _ = _delete(owner, "tnt_doesnotexist", "Nobody", headers=None)
    assert status == 404, body


def test_the_tickets_of_a_deleted_workspace_leave_the_support_queue(owner):
    tid, name, email = _signup("del-queue ")
    member = Session()
    member.login(email, PW)
    tk = _ticket(member, subject="Ticket that dies with the workspace")
    assert tk in {t["ticket_id"] for t in owner.call("GET", "/api/v1/platform/support-queue")[1]["tickets"]}
    assert _delete(owner, tid, name, headers=step_up_headers(owner, "workspace_delete", tid))[0] == 200
    assert tk not in {t["ticket_id"] for t in owner.call("GET", "/api/v1/platform/support-queue")[1]["tickets"]}
