"""0026: Super Admin support sessions (docs/01 section 11.5). Live server, plus a pure check of the expiry.

A workspace raises a ticket. The Super Admin opens a read-only session on an open ticket, with a reason
and a fresh confirmation. The session lasts 30 minutes, shows a banner, refuses every change, is in the
workspace's audit log, and is told to the Owner on the ticket. Closing the ticket ends it.
"""
from __future__ import annotations

import json

from conftest import Session, step_up_headers
from test_super_admin_workspaces import PW, _approve, _plan_id, _signup


def _ticket(member: Session, subject: str = "The lead form fails on save") -> str:
    status, body, _ = member.call("POST", "/api/v1/support/tickets",
                                  {"subject": subject, "detail": "It fails every time."})
    assert status == 200, body
    return body["ticket"]["id"]


def _start(owner: Session, tid: str, ticket_id: str, reason: str = "Customer reports the lead form fails"):
    return owner.call("POST", f"/api/v1/platform/workspaces/{tid}/impersonate",
                      {"ticket_id": ticket_id, "reason": reason},
                      headers=step_up_headers(owner, "impersonate_start", tid))


def test_a_workspace_without_a_ticket_gets_no_session(owner):
    tid, _, _ = _signup("noticket ")
    status, body, _ = owner.call("POST", f"/api/v1/platform/workspaces/{tid}/impersonate",
                                 {"ticket_id": "", "reason": "Looking into a problem"},
                                 headers=step_up_headers(owner, "impersonate_start", tid))
    assert status == 422 and body["error"]["code"] == "TICKET_REQUIRED"


def test_only_the_super_admin_can_open_a_support_session(owner, viewer, other_tenant):
    tid, _, email = _signup("notsuper ")
    member = Session()
    member.login(email, PW)
    tk = _ticket(member)
    status, body, _ = other_tenant.call("POST", f"/api/v1/platform/workspaces/{tid}/impersonate",
                                        {"ticket_id": tk, "reason": "Trying this out"})
    assert status == 403 and body["error"]["code"] == "SUPER_ADMIN_REQUIRED"
    status, _, _ = viewer.call("POST", f"/api/v1/platform/workspaces/{tid}/impersonate",
                               {"ticket_id": tk, "reason": "Trying this out"})
    assert status == 403


def test_a_session_needs_a_reason_and_a_fresh_confirmation(owner):
    tid, _, email = _signup("reason ")
    member = Session()
    member.login(email, PW)
    tk = _ticket(member)
    status, body, _ = owner.call("POST", f"/api/v1/platform/workspaces/{tid}/impersonate",
                                 {"ticket_id": tk, "reason": "short"},
                                 headers=step_up_headers(owner, "impersonate_start", tid))
    assert status == 400 and body["error"]["code"] == "REASON_REQUIRED"
    status, body, _ = owner.call("POST", f"/api/v1/platform/workspaces/{tid}/impersonate",
                                 {"ticket_id": tk, "reason": "Customer reports the lead form fails"})
    assert status == 423, body                              # no confirmation yet


def test_the_session_is_read_only_banner_backed_and_the_owner_is_told(owner):
    tid, name, email = _signup("ro ")
    member = Session()
    member.login(email, PW)
    tk = _ticket(member)
    status, body, _ = _start(owner, tid, tk)
    assert status == 200, body
    assert body["impersonation"]["workspace_id"] == tid and body["impersonation"]["ticket_id"] == tk
    me = owner.call("GET", "/api/v1/auth/me")[1]
    assert me["tenant"]["id"] == tid and me["super_admin"] is False
    assert me["user"]["role"] == "viewer"
    assert me["impersonation"]["ticket_id"] == tk and me["impersonation"]["workspace_name"] == name
    # every change is refused, before any other check
    status, body, _ = owner.call("POST", "/api/v1/support/tickets", {"subject": "A second problem here"})
    assert status == 403 and body["error"]["code"] == "IMPERSONATION_READ_ONLY"
    # the Owner sees it on the ticket
    tickets = member.call("GET", "/api/v1/support/tickets")[1]["tickets"]
    row = next(t for t in tickets if t["id"] == tk)
    assert any("read-only support session" in e["text"] for e in row["events"])
    # and it is in the workspace's record of changes
    audit_text = json.dumps(member.call("GET", "/api/v1/tenant/audit")[1])
    assert "support.impersonation.started" in audit_text
    # the Super Admin ends it; back to the Super Admin's own account
    status, body, _ = owner.call("POST", "/api/v1/platform/impersonation/stop", {})
    assert status == 200, body
    me = owner.call("GET", "/api/v1/auth/me")[1]
    assert me["super_admin"] is True and me["impersonation"] is None
    assert owner.call("POST", "/api/v1/platform/impersonation/stop", {})[0] == 409


def test_one_session_at_a_time(owner):
    tid, _, email = _signup("one ")
    member = Session()
    member.login(email, PW)
    tk = _ticket(member)
    assert _start(owner, tid, tk)[0] == 200
    try:
        # a second one is a POST, and a POST is read-only inside a live session: refused before the route
        status, body, _ = _start(owner, tid, tk)
        assert status == 403 and body["error"]["code"] == "IMPERSONATION_READ_ONLY", body
        assert owner.call("POST", "/api/v1/platform/impersonation/stop", {})[0] == 200
        assert _start(owner, tid, tk)[0] == 200             # a new one after the stop is fine
    finally:
        owner.call("POST", "/api/v1/platform/impersonation/stop", {})


def test_closing_the_ticket_ends_the_session_at_the_next_request(owner):
    tid, _, email = _signup("close ")
    member = Session()
    member.login(email, PW)
    tk = _ticket(member)
    assert _start(owner, tid, tk)[0] == 200
    status, body, _ = member.call("POST", f"/api/v1/support/tickets/{tk}/close", {})
    assert status == 200 and body["ticket"]["status"] == "closed"
    me = owner.call("GET", "/api/v1/auth/me")[1]
    assert me["super_admin"] is True and me["impersonation"] is None
    assert member.call("POST", f"/api/v1/support/tickets/{tk}/close", {})[0] == 409


def test_a_closed_ticket_cannot_open_a_session(owner):
    tid, _, email = _signup("closed ")
    member = Session()
    member.login(email, PW)
    tk = _ticket(member)
    assert member.call("POST", f"/api/v1/support/tickets/{tk}/close", {})[0] == 200
    status, body, _ = _start(owner, tid, tk)
    assert status == 409 and body["error"]["code"] == "TICKET_CLOSED"


def test_a_support_session_can_look_at_an_ended_workspace_but_not_change_it(owner):
    plan = _plan_id(owner)
    tid, name, email = _signup("endedlook ")
    _approve(owner, tid, plan)
    member = Session()
    member.login(email, PW)
    tk = _ticket(member)
    end = {"reason": "Customer asked to close the account", "typed_name": name}
    assert owner.call("POST", f"/api/v1/platform/workspaces/{tid}/end", end,
                      headers=step_up_headers(owner, "subscription_end", tid))[0] == 200
    assert member.call("GET", "/api/v1/tenant")[0] == 403        # the Owner is locked out
    assert _start(owner, tid, tk)[0] == 200
    try:
        assert owner.call("GET", "/api/v1/tenant")[0] == 200     # the support session can read it
        assert owner.call("POST", "/api/v1/support/tickets", {"subject": "Another problem here"})[0] == 403
    finally:
        owner.call("POST", "/api/v1/platform/impersonation/stop", {})


def test_expiry_and_a_closed_ticket_drop_the_session_on_the_server():
    """Pure check of the rule: after 30 minutes, or once the ticket is closed, the session is gone."""
    from app import api

    class Store:
        def __init__(self):
            self.db = {"tenants": [{"id": "t1", "name": "Realty"}],
                       "support_tickets": [{"id": "tk1", "tenant_id": "t1", "status": "open"}],
                       "sessions": []}
            self.audits = []

        def get(self, coll, tid, rid):
            return next((r for r in self.db[coll] if r["id"] == rid and r.get("tenant_id") == tid), None)

        def update(self, coll, tid, rid, patch):
            row = next(r for r in self.db[coll] if r["id"] == rid)
            row.update(patch)
            return row

        def audit(self, tenant_id, actor, action, target="", meta=None):
            self.audits.append((tenant_id, action))

    at = 1_800_000_000
    store = Store()
    session = {"id": "s1", "tenant_id": "root", "impersonation": {
        "tid": "t1", "ticket_id": "tk1", "started_at": at, "expires_at": at + 1800, "started_by": "sa@x.test"}}
    store.db["sessions"].append(session)
    orig = api.now
    try:
        api.now = lambda: at + 60
        assert api._live_impersonation(store, session)["tid"] == "t1"
        api.now = lambda: at + 1800
        assert api._live_impersonation(store, session) is None
        assert session["impersonation"] is None
        assert ("t1", "support.impersonation.ended") in store.audits
        # a closed ticket ends a live session too
        session["impersonation"] = {"tid": "t1", "ticket_id": "tk1", "started_at": at, "expires_at": at + 1800,
                                    "started_by": "sa@x.test"}
        store.db["support_tickets"][0]["status"] = "closed"
        api.now = lambda: at + 60
        assert api._live_impersonation(store, session) is None
    finally:
        api.now = orig
