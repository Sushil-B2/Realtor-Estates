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
    # 1.42.4: agents edit by default; undo is off until the Owner turns it on for agents
    assert agent["records.edit"] and not agent["records.undo"] and not agent["records.delete"]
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


def test_an_agent_may_edit_but_not_undo_or_delete_by_default(workspace):
    tid, name, s = workspace
    cid = _contact(s, "Ravi")
    _new_member(s, "agent.ops@team.example", "agent")
    agent = Session()
    agent.login("agent.ops@team.example", PW)
    status, res, _ = agent.call("PATCH", f"/api/v1/contacts/{cid}", {"name": "Ravi P"})
    assert status == 200
    status, res, _ = agent.call("POST", f"/api/v1/contacts/{cid}/undo", {})
    assert status == 403 and res["error"]["code"] == "FORBIDDEN_SCOPE"
    status, res, _ = agent.call("DELETE", f"/api/v1/contacts/{cid}", {"confirm": "DELETE"})
    assert status == 403 and res["error"]["code"] == "FORBIDDEN_SCOPE"


def test_the_owner_can_give_agents_undo(workspace):
    tid, name, s = workspace
    cid = _contact(s, "Meera")
    _new_member(s, "agent.two@team.example", "agent")
    agent = Session()
    agent.login("agent.two@team.example", PW)
    s.call("PATCH", f"/api/v1/contacts/{cid}", {"name": "Meera R"})
    assert agent.call("POST", f"/api/v1/contacts/{cid}/undo", {})[0] == 403
    status, _, _ = s.call("PUT", "/api/v1/tenant/permissions", {"table": {"agent": {"records.undo": True}}},
                          headers=step_up_headers(s, "role_change", "permissions", password="Child@Pass12345"))
    assert status == 200
    status, res, _ = agent.call("POST", f"/api/v1/contacts/{cid}/undo", {})
    assert status == 200 and res["contact"]["name"] == "Meera"


def test_erasure_clears_the_undo_history(workspace):
    """Undo history holds earlier personal values, so erasure must remove it (DPDP section 8(5))."""
    tid, name, s = workspace
    cid = _contact(s, "Kiran")
    assert s.call("PATCH", f"/api/v1/contacts/{cid}", {"name": "Kiran M"})[0] == 200
    status, body, _ = s.call("POST", f"/api/v1/contacts/{cid}/erase", {"reason": "Data principal asked for erasure"})
    assert status == 200, body
    # 1.42.4: after erasure the answer is exactly ERASED, because the erased check comes before the history check
    status, body, _ = s.call("POST", f"/api/v1/contacts/{cid}/undo", {})
    assert status == 409 and body["error"]["code"] == "ERASED"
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


# ============================================================ 1.42.4 review fixes

def test_a_manager_cannot_change_an_admins_department_or_their_own(workspace):
    """H1: the Owner alone changes a department, on every path, not only through the permissions field."""
    tid, name, s = workspace
    _, adm = _new_member(s, "adm.dept@team.example", "admin")
    admin_id = adm["user"]["id"]
    _, mgr = _new_member(s, "mgr.dept@team.example", "manager")
    mgr_id = mgr["user"]["id"]
    manager = Session()
    manager.login("mgr.dept@team.example", PW)
    status, body, _ = manager.call("PATCH", f"/api/v1/tenant/users/{admin_id}/access", {"department": "sales"})
    assert status == 403 and body["error"]["code"] == "FORBIDDEN_SCOPE"
    status, body, _ = manager.call("PATCH", f"/api/v1/tenant/users/{mgr_id}/access", {"department": "hr"})
    assert status == 403
    # the Owner may, and the change is kept
    status, body, _ = s.call("PATCH", f"/api/v1/tenant/users/{admin_id}/access", {"department": "hr"})
    assert status == 200 and body["user"]["department"] == "hr"


def test_only_the_owner_changes_a_role(workspace):
    """H1: rank is the Owner's to set. An Admin cannot move a peer, a manager or a team member."""
    tid, name, s = workspace
    _, adm = _new_member(s, "adm.role@team.example", "admin")
    _, peer = _new_member(s, "peer.role@team.example", "admin")
    _, agt = _new_member(s, "agt.role@team.example", "agent")
    admin = Session()
    admin.login("adm.role@team.example", PW)
    headers = step_up_headers(admin, "role_change", peer["user"]["id"], password=PW)
    status, body, _ = admin.call("PATCH", f"/api/v1/tenant/users/{peer['user']['id']}", {"role": "viewer"},
                                 headers=headers)
    assert status == 403 and "Only the Owner" in body["error"]["message"]
    # refused before any confirmation is asked for
    status, body, _ = admin.call("PATCH", f"/api/v1/tenant/users/{agt['user']['id']}", {"role": "manager"})
    assert status == 403
    # the same value sent back is not a change, so it is not refused
    headers = step_up_headers(admin, "role_change", agt["user"]["id"], password=PW)
    status, body, _ = admin.call("PATCH", f"/api/v1/tenant/users/{agt['user']['id']}", {"role": "agent"}, headers=headers)
    assert status == 200, body
    # the Owner may change a role
    headers = step_up_headers(s, "role_change", agt["user"]["id"], password="Child@Pass12345")
    status, body, _ = s.call("PATCH", f"/api/v1/tenant/users/{agt['user']['id']}", {"role": "viewer"}, headers=headers)
    assert status == 200 and body["user"]["role"] == "viewer"


def test_an_admin_cannot_create_an_admin_with_or_without_settings(workspace):
    """M3: only the Owner creates an Admin. The refusal is the same with or without settings."""
    tid, name, s = workspace
    _new_member(s, "adm.maker@team.example", "admin")
    admin = Session()
    admin.login("adm.maker@team.example", PW)
    status, body = _new_member(admin, "adm.new1@team.example", "admin")
    assert status == 403 and body["error"]["code"] == "FORBIDDEN_SCOPE"
    status, body = _new_member(admin, "adm.new2@team.example", "admin", permissions={"records.edit": False})
    assert status == 403 and body["error"]["code"] == "FORBIDDEN_SCOPE"
    # the Owner creates one
    status, body = _new_member(s, "adm.new3@team.example", "admin")
    assert status == 200, body


def test_a_save_changes_only_the_keys_it_sends(workspace):
    """H2: one save does not remove another narrowing."""
    tid, name, s = workspace
    _, body = _new_member(s, "h2.agent@team.example", "agent")
    uid = body["user"]["id"]
    assert s.call("PATCH", f"/api/v1/tenant/users/{uid}/access", {"permissions": {"records.edit": False}},
                  headers=step_up_headers(s, "role_change", uid, password="Child@Pass12345"))[0] == 200
    status, res, _ = s.call("PATCH", f"/api/v1/tenant/users/{uid}/access", {"permissions": {"records.undo": False}},
                            headers=step_up_headers(s, "role_change", uid, password="Child@Pass12345"))
    assert status == 200, res
    assert res["user"]["permissions"] == {"records.edit": False, "records.undo": False}
    assert res["user"]["effective"]["records.edit"] is False


def test_a_manager_cannot_lift_a_narrowing_they_do_not_hold(workspace):
    """H2: lifting a narrowing widens access, so it is a grant and needs the permission itself."""
    tid, name, s = workspace
    _, mgr = _new_member(s, "h2.mgr@team.example", "manager")
    _, agt = _new_member(s, "h2.agt@team.example", "agent")
    uid = agt["user"]["id"]
    # the Owner narrows the agent's edit permission
    assert s.call("PATCH", f"/api/v1/tenant/users/{uid}/access", {"permissions": {"records.edit": False}},
                  headers=step_up_headers(s, "role_change", uid, password="Child@Pass12345"))[0] == 200
    # the Owner's table takes records.edit away from managers
    status, _, _ = s.call("PUT", "/api/v1/tenant/permissions", {"table": {"manager": {"records.edit": False}}},
                          headers=step_up_headers(s, "role_change", "permissions", password="Child@Pass12345"))
    assert status == 200
    manager = Session()
    manager.login("h2.mgr@team.example", PW)
    # lifting the narrowing needs records.edit, which this manager no longer holds: refused
    status, res, _ = manager.call("PATCH", f"/api/v1/tenant/users/{uid}/access", {"permissions": {"records.edit": True}},
                                  headers=step_up_headers(manager, "role_change", uid, password=PW))
    assert status == 403 and "do not have it yourself" in res["error"]["message"]
    # a narrowing the manager may give is still allowed, and it leaves the edit narrowing in place
    status, res, _ = manager.call("PATCH", f"/api/v1/tenant/users/{uid}/access", {"permissions": {"records.undo": False}},
                                  headers=step_up_headers(manager, "role_change", uid, password=PW))
    assert status == 200, res
    assert res["user"]["permissions"] == {"records.edit": False, "records.undo": False}
    assert res["user"]["effective"]["records.edit"] is False


def test_an_empty_save_adds_no_undo_entry(workspace):
    """L1: a save that changes nothing does not push a real change out of the five kept."""
    tid, name, s = workspace
    cid = _contact(s, "Anil")
    assert s.call("PATCH", f"/api/v1/contacts/{cid}", {"name": "Anil K"})[0] == 200
    for _ in range(6):
        assert s.call("PATCH", f"/api/v1/contacts/{cid}", {})[0] == 200
    status, body, _ = s.call("POST", f"/api/v1/contacts/{cid}/undo", {})
    assert status == 200 and body["contact"]["name"] == "Anil"


def test_the_undo_limit_is_five_changes(workspace):
    """Undo depth: the sixth change drops the first from history."""
    tid, name, s = workspace
    cid = _contact(s, "Gita")
    for i in range(6):
        assert s.call("PATCH", f"/api/v1/contacts/{cid}", {"name": f"Gita {i}"})[0] == 200
    for _ in range(5):
        assert s.call("POST", f"/api/v1/contacts/{cid}/undo", {})[0] == 200
    status, body, _ = s.call("POST", f"/api/v1/contacts/{cid}/undo", {})
    assert status == 409 and body["error"]["code"] == "NOTHING_TO_UNDO"
    assert s.call("GET", f"/api/v1/contacts/{cid}")[1]["contact"]["name"] == "Gita 0"


def test_a_workspace_owner_cannot_reach_a_user_outside_the_workspace(owner, workspace):
    """The Super Admin is a separate account in the root workspace. A workspace's own owner cannot
    change it or any other workspace's user, whatever the id."""
    tid, name, s = workspace
    other = owner.call("GET", "/api/v1/auth/me")[1]["user"]["id"]
    status, body, _ = s.call("PATCH", f"/api/v1/tenant/users/{other}", {"active": False},
                             headers=step_up_headers(s, "user_delete", other, password="Child@Pass12345"))
    assert status == 404, body
    status, body, _ = s.call("PATCH", f"/api/v1/tenant/users/{other}/access", {"department": "sales"})
    assert status == 404, body
