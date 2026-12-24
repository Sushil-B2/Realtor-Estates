"""0031: the Super Admin sees open support tickets from every workspace (badge and Today list).

Live server, like tests/test_support_change_requests.py. Rules under test:
- GET /api/v1/platform/support-queue lists OPEN tickets across workspaces, with the workspace name and
  the subject only, never the detail the customer wrote
- the bootstrap payload carries support_open for the Super Admin only; other users do not get it
- a closed ticket leaves the queue at once
- a workspace owner cannot read the queue (403)
"""
from __future__ import annotations

from conftest import Session
from test_super_admin_workspaces import PW, _signup
from test_support_sessions import _ticket


def _queue_ids(owner: Session) -> set[str]:
    status, body, _ = owner.call("GET", "/api/v1/platform/support-queue")
    assert status == 200, body
    return {t["ticket_id"] for t in body["tickets"]}


def test_super_admin_sees_open_tickets_from_every_workspace(owner):
    tid, _, email = _signup("queue-open ")
    member = Session()
    member.login(email, PW)
    tk = _ticket(member, subject="Cannot save the lead form")
    status, body, _ = owner.call("GET", "/api/v1/platform/support-queue")
    assert status == 200, body
    assert body["count"] >= 1
    row = next(t for t in body["tickets"] if t["ticket_id"] == tk)
    assert row["tenant_id"] == tid
    assert row["subject"] == "Cannot save the lead form"
    assert row["workspace_name"]


def test_the_queue_never_carries_the_customer_detail(owner):
    tid, _, email = _signup("queue-detail ")
    member = Session()
    member.login(email, PW)
    tk = _ticket(member, subject="Plot prices look wrong")
    body = owner.call("GET", "/api/v1/platform/support-queue")[1]
    row = next(t for t in body["tickets"] if t["ticket_id"] == tk)
    assert "detail" not in row and "created_by" not in row and "events" not in row


def test_bootstrap_carries_the_badge_for_the_super_admin(owner):
    tid, _, email = _signup("queue-badge ")
    member = Session()
    member.login(email, PW)
    tk = _ticket(member, subject="Owner cannot see the Listings tab")
    status, boot, _ = owner.call("GET", "/api/v1/bootstrap")
    assert status == 200, boot
    support = boot["support_open"]
    assert support["count"] >= 1
    assert len(support["tickets"]) <= 5
    assert tk in {t["ticket_id"] for t in _all_open(owner)}


def test_a_closed_ticket_leaves_the_queue_at_once(owner):
    tid, _, email = _signup("queue-close ")
    member = Session()
    member.login(email, PW)
    tk = _ticket(member, subject="Closing this ticket test")
    assert tk in _queue_ids(owner)
    status, body, _ = member.call("POST", f"/api/v1/support/tickets/{tk}/close", {})
    assert status == 200, body
    assert tk not in _queue_ids(owner)


def test_a_workspace_owner_cannot_read_the_queue_or_the_badge(owner):
    _, _, email = _signup("queue-owner ")
    member = Session()
    member.login(email, PW)
    status, body, _ = member.call("GET", "/api/v1/platform/support-queue")
    assert status == 403, body
    boot = member.call("GET", "/api/v1/bootstrap")[1]
    assert "support_open" not in boot


def _all_open(owner: Session) -> list[dict]:
    return owner.call("GET", "/api/v1/platform/support-queue")[1]["tickets"]
