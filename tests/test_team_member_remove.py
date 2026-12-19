"""Permanent removal of a team member (owner only, after deactivation, with a fresh confirmation)."""
import time

from conftest import Session, step_up_headers

MEMBER_PW = "Member@Pass12345"


def _add_member(owner, role="agent"):
    email = f"remove-{role}-{int(time.time() * 1000)}@example.in"
    status, made, _ = owner.call("POST", "/api/v1/tenant/users",
                                 {"name": "Remove target", "email": email,
                                  "role": role, "password": MEMBER_PW})
    assert status == 200, made
    return made["user"]["id"], email


def test_active_member_cannot_be_removed_until_deactivated(owner):
    uid, _ = _add_member(owner)
    status, body, _ = owner.call("DELETE", f"/api/v1/tenant/users/{uid}",
                                 headers=step_up_headers(owner, "user_remove", uid))
    assert status == 409 and body["error"]["code"] == "DEACTIVATE_FIRST", body


def test_owner_removes_a_deactivated_member_and_their_sessions_end(owner):
    uid, email = _add_member(owner)
    member = Session()
    member.login(email, MEMBER_PW)
    assert member.call("GET", "/api/v1/auth/me")[0] == 200
    status, body, _ = owner.call("PATCH", f"/api/v1/tenant/users/{uid}", {"active": False},
                                 headers=step_up_headers(owner, "user_delete", uid))
    assert status == 200, body

    # Without a fresh confirmation the removal is refused.
    status, body, _ = owner.call("DELETE", f"/api/v1/tenant/users/{uid}")
    assert status == 423 and body["error"]["code"] == "STEP_UP_REQUIRED", body

    status, body, _ = owner.call("DELETE", f"/api/v1/tenant/users/{uid}",
                                 headers=step_up_headers(owner, "user_remove", uid))
    assert status == 200 and body["removed"] == uid, body
    assert member.call("GET", "/api/v1/auth/me")[0] == 401
    listed = owner.call("GET", "/api/v1/tenant/users")[1]["users"]
    assert uid not in {u["id"] for u in listed}


def test_manager_cannot_remove_anyone(owner):
    uid, _ = _add_member(owner)
    owner.call("PATCH", f"/api/v1/tenant/users/{uid}", {"active": False},
               headers=step_up_headers(owner, "user_delete", uid))
    manager_uid, manager_email = _add_member(owner, role="manager")
    manager = Session()
    manager.login(manager_email, MEMBER_PW)
    status, body, _ = manager.call("DELETE", f"/api/v1/tenant/users/{uid}")
    assert status == 403, body


def test_owner_cannot_remove_themselves(owner):
    me = owner.call("GET", "/api/v1/auth/me")[1]["user"]["id"]
    status, body, _ = owner.call("DELETE", f"/api/v1/tenant/users/{me}",
                                 headers=step_up_headers(owner, "user_remove", me))
    assert status in (403, 422), body


def test_unknown_member_is_404(owner):
    status, body, _ = owner.call("DELETE", "/api/v1/tenant/users/usr_does_not_exist",
                                 headers=step_up_headers(owner, "user_remove", "usr_does_not_exist"))
    assert status == 404, body
