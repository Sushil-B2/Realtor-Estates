"""Team roles and the permission table (version 1.42.3, docs/01-PRD.md sections 11.1 and 11.3).

Part A (pure): the defaults, the Owner's ceiling, a member's own narrowing, the rules for who may change
whom, the table check, and the erasure clearing undo history.
Part B (live server): sign-ins created and customised, undo and restore enforced, and the Owner-only table.
All live changes are made in a freshly created workspace, so the shared demo workspace is never changed.
"""
from __future__ import annotations

import pytest

import app.permissions as perm
from conftest import Session, step_up_headers
from test_subaccount_control import _provision

OWNER_T = {"id": "t1", "permission_table": {}}


def _u(role, uid="u", **extra):
    return {"id": uid, "role": role, **extra}


# ============================================================ Part A: pure

def test_the_defaults_match_the_prd_for_each_role():
    assert all(perm.effective(OWNER_T, _u("owner")).values())
    for role in ("admin", "manager"):
        eff = perm.effective(OWNER_T, _u(role))
        assert eff["records.edit"] and eff["records.delete"] and eff["records.restore"] and eff["records.undo"]
        assert eff["team.create"] and eff["team.customise"]
    agent = perm.effective(OWNER_T, _u("agent"))
    assert agent["records.edit"] and agent["records.undo"] and not agent["records.delete"]
    assert not any(perm.effective(OWNER_T, _u("viewer")).values())
    assert not any(perm.effective(OWNER_T, _u("channel_partner")).values())


def test_the_owners_table_lowers_a_role_and_the_owner_is_never_restricted():
    tenant = {"id": "t1", "permission_table": {"admin": {"records.delete": False}, "owner": {"records.edit": False}}}
    assert perm.effective(tenant, _u("admin"))["records.delete"] is False
    assert perm.effective(tenant, _u("owner"))["records.edit"] is True
    table, problems = perm.clean_table({"owner": {"records.edit": False}})
    assert problems and "'owner' is not a role" in problems[0]  # the owner's table cannot be written


def test_a_member_can_be_narrowed_but_never_widened_past_the_role():
    viewer = _u("viewer", permissions={"records.edit": True})
    assert perm.effective(OWNER_T, viewer)["records.edit"] is False  # a viewer cannot be given edit
    manager = _u("manager", permissions={"records.delete": False})
    eff = perm.effective(OWNER_T, manager)
    assert eff["records.delete"] is False and eff["records.edit"] is True


def test_the_table_check_names_each_problem_in_plain_words():
    table, problems = perm.clean_table({"admin": {"records.nope": True, "records.edit": "yes"},
                                        "wizard": {"records.edit": True}})
    assert table == {"admin": {}}
    assert any("records.nope" in p for p in problems)
    assert any("must be on or off" in p for p in problems)
    assert any("'wizard' is not a role" in p for p in problems)


def test_a_member_setting_checks_names_and_values():
    clean, problems = perm.clean_member({"records.edit": False, "bogus": True, "records.delete": "no"})
    assert clean == {"records.edit": False}
    assert len(problems) == 2


def test_the_owner_may_change_anyone():
    assert perm.may_customise(OWNER_T, _u("owner", "o"), _u("admin", "a"), {"records.delete": True}) is None


def test_a_manager_may_change_an_agent_within_what_the_manager_holds():
    actor = _u("manager", "m")
    target = _u("agent", "g")
    assert perm.may_customise(OWNER_T, actor, target, {"records.edit": False, "records.delete": True}) is None
    tenant = {"id": "t1", "permission_table": {"manager": {"records.delete": False}}}
    why = perm.may_customise(tenant, actor, target, {"records.delete": True})
    assert why and "do not have it yourself" in why


def test_nobody_changes_their_own_settings_except_the_owner():
    me = _u("manager", "m")
    why = perm.may_customise(OWNER_T, me, _u("manager", "m"), {"records.edit": False})
    assert why and "own permissions" in why


def test_a_peer_or_a_superior_cannot_be_changed():
    why = perm.may_customise(OWNER_T, _u("admin", "a1"), _u("admin", "a2"), {"records.edit": False})
    assert why and "lower role" in why
    why = perm.may_customise(OWNER_T, _u("manager", "m"), _u("admin", "a"), {"records.edit": False})
    assert why and "lower role" in why


def test_a_viewer_cannot_change_anyone():
    why = perm.may_customise(OWNER_T, _u("viewer", "v"), _u("agent", "g"), {"records.edit": False})
    assert why and "do not have permission" in why


def test_departments_are_a_fixed_list():
    assert perm.DEPARTMENTS == ("sales", "marketing", "hr", "other")


# ============================================================ Part B: live server

PW = "Team@Pass12345"


@pytest.fixture()
def workspace(owner):
    """A fresh workspace with its own owner, so table changes stay inside this test."""
    tid, name, email = _provision(owner)
    session = Session()
    session.login(email, "Child@Pass12345")
    return tid, name, session


def _new_member(s, email, role, **extra):
    status, body, _ = s.call("POST", "/api/v1/tenant/users",
                             {"email": email, "role": role, "name": role.title(), "password": PW, **extra})
    return status, body


def test_only_the_owner_sees_or_sets_the_table(workspace):
    tid, name, s = workspace
    status, body, _ = s.call("GET", "/api/v1/tenant/permissions")
    assert status == 200 and {c["id"] for c in body["capabilities"]} == set(perm.CAPABILITIES)
    assert body["roles"]["admin"]["records.delete"] is True
    _new_member(s, "mgr.perm@team.example", "manager")
    mgr = Session()
    mgr.login("mgr.perm@team.example", PW)
    assert mgr.call("GET", "/api/v1/tenant/permissions")[0] == 403
    status, body, _ = mgr.call("PUT", "/api/v1/tenant/permissions", {"table": {"agent": {"records.edit": False}}},
                               headers=step_up_headers(mgr, "role_change", "permissions", password=PW))
    assert status == 403


def test_the_owner_lowers_a_role_and_the_change_is_enforced(workspace):
    tid, name, s = workspace
    status, body, _ = s.call("PUT", "/api/v1/tenant/permissions",
                             {"table": {"manager": {"records.delete": False}}},
                             headers=step_up_headers(s, "role_change", "permissions", password="Child@Pass12345"))
    assert status == 200, body
    assert body["roles"]["manager"]["records.delete"] is False
    status, body, _ = s.call("PUT", "/api/v1/tenant/permissions", {"table": {"owner": {"records.edit": False}}},
                             headers=step_up_headers(s, "role_change", "permissions", password="Child@Pass12345"))
    assert status == 422


def test_a_manager_is_created_with_a_narrower_setting_and_sees_the_result(workspace):
    tid, name, s = workspace
    status, body = _new_member(s, "dept.sales@team.example", "agent", department="sales",
                               permissions={"records.undo": False})
    assert status == 200, body
    user = body["user"]
    assert user["role"] == "agent"
    directory = s.call("GET", "/api/v1/tenant/users")[1]["users"]
    row = next(u for u in directory if u["id"] == user["id"])
    assert row["department"] == "sales" and row["permissions"] == {"records.undo": False}
    assert row["effective"]["records.undo"] is False and row["effective"]["records.edit"] is True


def test_a_department_outside_the_list_is_refused(workspace):
    tid, name, s = workspace
    status, body = _new_member(s, "dept.bad@team.example", "agent", department="finance")
    assert status == 422 and "department" in body["error"]["message"].lower()


def test_a_manager_cannot_create_an_admin_or_grant_what_they_lack(workspace):
    tid, name, s = workspace
    _, mgr_body = _new_member(s, "mgr.two@team.example", "manager")
    mgr = Session()
    mgr.login("mgr.two@team.example", PW)
    status, body, _ = mgr.call("POST", "/api/v1/tenant/users", {"email": "adm.x@team.example", "role": "admin"})
    assert status == 403 and body["error"]["code"] == "FORBIDDEN_SCOPE"
    status, body, _ = mgr.call("POST", "/api/v1/tenant/users", {"email": "agt.x@team.example", "role": "agent",
                                                                  "permissions": {"records.edit": True}})
    assert status == 200  # a manager holds records.edit, so it may give it
    status, body, _ = s.call("PUT", "/api/v1/tenant/permissions", {"table": {"manager": {"team.create": True,
                                                                                         "records.delete": False}}},
                             headers=step_up_headers(s, "role_change", "permissions", password="Child@Pass12345"))
    assert status == 200
    status, body, _ = mgr.call("POST", "/api/v1/tenant/users", {"email": "agt.y@team.example", "role": "agent",
                                                                  "permissions": {"records.delete": True}})
    assert status == 403 and "do not have it yourself" in body["error"]["message"]


def test_a_manager_cannot_change_their_own_settings_and_nobody_gets_a_step_up_free_change(workspace):
    tid, name, s = workspace
    _, body = _new_member(s, "mgr.three@team.example", "manager")
    mgr_id = body["user"]["id"]
    mgr = Session()
    mgr.login("mgr.three@team.example", PW)
    me = mgr.call("GET", "/api/v1/auth/me")[1]["user"]["id"]
    status, res, _ = mgr.call("PATCH", f"/api/v1/tenant/users/{me}/access", {"permissions": {"records.edit": False}},
                              headers=step_up_headers(mgr, "role_change", me, password=PW))
    assert status == 403 and "own permissions" in res["error"]["message"]
    status, res, _ = s.call("PATCH", f"/api/v1/tenant/users/{mgr_id}/access", {"permissions": {"records.edit": False}})
    assert status == 423  # the owner must confirm the change too


def test_a_settings_change_cannot_mix_with_other_changes(workspace):
    tid, name, s = workspace
    _, body = _new_member(s, "mix.one@team.example", "agent")
    uid = body["user"]["id"]
    status, res, _ = s.call("PATCH", f"/api/v1/tenant/users/{uid}/access",
                            {"permissions": {"records.edit": False}, "name": "Renamed"})
    assert status == 422
    # and the role route refuses the settings keys outright, pointing at the new route
    status, res, _ = s.call("PATCH", f"/api/v1/tenant/users/{uid}", {"permissions": {"records.edit": False}})
    assert status == 422 and "/access" in res["error"]["message"]


def _contact(s, name="Asha"):
    status, body, _ = s.call("POST", "/api/v1/contacts", {"name": name, "phone": "+919876543210"})
    assert status in (200, 201), body
    return body["contact"]["id"]


def test_undo_puts_back_the_last_change_and_only_once(workspace):
    tid, name, s = workspace
    cid = _contact(s)
    status, body, _ = s.call("PATCH", f"/api/v1/contacts/{cid}", {"name": "Asha K"})
    assert status == 200 and body["contact"]["name"] == "Asha K"
    status, body, _ = s.call("POST", f"/api/v1/contacts/{cid}/undo", {})
    assert status == 200 and body["contact"]["name"] == "Asha"
    status, body, _ = s.call("POST", f"/api/v1/contacts/{cid}/undo", {})
    assert status == 409 and body["error"]["code"] == "NOTHING_TO_UNDO"


def test_an_agent_may_edit_and_undo_but_not_delete(workspace):
    tid, name, s = workspace
    cid = _contact(s, "Ravi")
    _, body = _new_member(s, "agent.ops@team.example", "agent")
    agent = Session()
    agent.login("agent.ops@team.example", PW)
    status, res, _ = agent.call("PATCH", f"/api/v1/contacts/{cid}", {"name": "Ravi P"})
    assert status == 200
    status, res, _ = agent.call("POST", f"/api/v1/contacts/{cid}/undo", {})
    assert status == 200 and res["contact"]["name"] == "Ravi"
    status, res, _ = agent.call("DELETE", f"/api/v1/contacts/{cid}", {"confirm": "DELETE"})
    assert status == 403 and res["error"]["code"] == "FORBIDDEN_SCOPE"


def test_the_owner_can_take_undo_away_from_agents(workspace):
    tid, name, s = workspace
    cid = _contact(s, "Meera")
    _new_member(s, "agent.two@team.example", "agent")
    agent = Session()
    agent.login("agent.two@team.example", PW)
    s.call("PATCH", f"/api/v1/contacts/{cid}", {"name": "Meera R"})
    status, _, _ = s.call("PUT", "/api/v1/tenant/permissions", {"table": {"agent": {"records.undo": False}}},
                          headers=step_up_headers(s, "role_change", "permissions", password="Child@Pass12345"))
    assert status == 200
    status, res, _ = agent.call("POST", f"/api/v1/contacts/{cid}/undo", {})
    assert status == 403


def test_erasure_clears_the_undo_history(workspace):
    """Undo history holds earlier personal values, so erasure must remove it (DPDP section 8(5))."""
    tid, name, s = workspace
    cid = _contact(s, "Kiran")
    assert s.call("PATCH", f"/api/v1/contacts/{cid}", {"name": "Kiran M"})[0] == 200
    status, body, _ = s.call("POST", f"/api/v1/contacts/{cid}/erase", {"reason": "Data principal asked for erasure"})
    assert status == 200, body
    status, body, _ = s.call("POST", f"/api/v1/contacts/{cid}/undo", {})
    assert status == 409 and body["error"]["code"] in ("ERASED", "NOTHING_TO_UNDO")
    assert "Kiran" not in str(body)


def test_an_admin_may_delete_and_restore_a_lead(workspace):
    """PRD section 11.1: Owner, Admin and Manager delete and restore leads. Admin is not excluded."""
    tid, name, s = workspace
    cid = _contact(s, "Sunita")
    status, body = _new_member(s, "admin.team@team.example", "admin")
    assert status == 200, body
    admin = Session()
    admin.login("admin.team@team.example", PW)
    status, body, _ = admin.call("DELETE", f"/api/v1/contacts/{cid}", {"confirm": "DELETE", "reason": "duplicate"},
                                 headers=step_up_headers(admin, "lead_delete", cid, password=PW))
    assert status == 200, body
    status, body, _ = admin.call("POST", f"/api/v1/leads/deleted/{cid}/restore")
    assert status == 200, body
    assert admin.call("GET", f"/api/v1/contacts/{cid}")[0] == 200
