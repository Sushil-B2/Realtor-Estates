"""0029 (Stage B): a Super Admin in a support session proposes a change; the Owner approves it (section 9.5).

Live server, like tests/test_support_sessions.py. Rules under test:
- a change needs a live session on an open ticket, a reason of at least 10 characters, and a field on the list
- passwords, keys, tokens, payment data, roles and exports are refused, with or without approval
- nothing is saved until the Owner approves, with a fresh confirmation (step-up)
- if the record changed after the request, nothing is overwritten
- rejecting saves nothing; ending the session or closing the ticket cancels the pending request
"""
from __future__ import annotations

from conftest import Session, step_up_headers
from test_super_admin_workspaces import PW, _signup
from test_support_sessions import _start, _ticket


def _workspace_with_plot(prefix: str):
    """A workspace with one layout and one plot. Returns (tid, owner_session, property_id, unit_id, ticket_id)."""
    tid, _, email = _signup(prefix)
    member = Session()
    member.login(email, PW)
    status, made, _ = member.call("POST", "/api/v1/properties", {
        "title": f"{prefix.strip()} Layout", "city": "Nagpur", "locality": "Hingna",
        "category": "residential", "type": "apartment", "deal_kind": "sale",
        "pricing": {"basis": "total", "amount": 5000000},
        "area": {"value": 900, "unit": "sqft"}, "attributes": {"bedrooms": 2, "bathrooms": 2},
    })
    assert status in (200, 201), made
    pid = made["property"]["id"]
    status, plot, _ = member.call("POST", f"/api/v1/properties/{pid}/units", {"unit_no": "A-1", "price": 1000000})
    assert status in (200, 201), plot
    unit_id = (plot.get("unit") or plot)["id"]
    return tid, member, pid, unit_id, _ticket(member)


def _plot_price(member: Session, pid: str, unit_id: str) -> int:
    rows = member.call("GET", f"/api/v1/properties/{pid}/units")[1]["units"]
    return int(next(u for u in rows if u["id"] == unit_id)["price"])


def _propose(owner: Session, pid: str, unit_id: str, changes: dict, reason: str = "Owner asked for a price fix"):
    return owner.call("POST", "/api/v1/platform/impersonation/changes",
                      {"entity": "unit", "entity_id": unit_id, "changes": changes, "reason": reason})


def _change_of(member: Session, ticket_id: str, change_id: str | None = None) -> dict:
    tickets = member.call("GET", "/api/v1/support/tickets")[1]["tickets"]
    ticket = next(t for t in tickets if t["id"] == ticket_id)
    changes = ticket.get("changes") or []
    return next(c for c in changes if change_id is None or c["id"] == change_id) if changes else {}


def test_a_change_needs_a_live_session(owner):
    tid, member, pid, unit_id, _ = _workspace_with_plot("nosession ")
    status, body, _ = _propose(owner, pid, unit_id, {"price": 900000})
    assert status == 409 and body["error"]["code"] == "NO_SUPPORT_SESSION", body


def test_a_proposal_is_only_on_the_ticket_and_the_record_is_unchanged(owner):
    tid, member, pid, unit_id, tk = _workspace_with_plot("propose ")
    assert _start(owner, tid, tk)[0] == 200
    status, body, _ = _propose(owner, pid, unit_id, {"price": 900000})
    assert status == 200, body
    assert body["change"]["status"] == "pending"
    assert body["change"]["changes"]["price"] == {"from": 1000000, "to": 900000}
    ch = _change_of(member, tk)
    assert ch["status"] == "pending" and ch["entity_label"] == "A-1"
    assert _plot_price(member, pid, unit_id) == 1000000        # nothing saved yet


def test_a_short_reason_is_refused(owner):
    tid, member, pid, unit_id, tk = _workspace_with_plot("reason ")
    _start(owner, tid, tk)
    status, body, _ = _propose(owner, pid, unit_id, {"price": 900000}, reason="short")
    assert status == 400 and body["error"]["code"] == "REASON_REQUIRED"


def test_secrets_money_roles_and_exports_are_refused_even_with_approval(owner):
    tid, member, pid, unit_id, tk = _workspace_with_plot("blocked ")
    _start(owner, tid, tk)
    for field in ("password", "mfa_secret", "api_key", "bank_account", "role", "export_all"):
        status, body, _ = _propose(owner, pid, unit_id, {field: "x"})
        assert status == 403 and body["error"]["code"] == "BLOCKED_FIELD", (field, body)
    status, body, _ = _propose(owner, pid, unit_id, {"status": "sold"})
    assert status == 422 and body["error"]["code"] == "FIELD_NOT_ALLOWED"   # plot status is never set this way
    assert _change_of(member, tk) == {}


def test_the_owner_must_confirm_again_before_a_change_is_saved(owner):
    tid, member, pid, unit_id, tk = _workspace_with_plot("confirm ")
    _start(owner, tid, tk)
    ch = _propose(owner, pid, unit_id, {"price": 900000})[1]["change"]
    status, body, _ = member.call("POST", f"/api/v1/support/tickets/{tk}/changes/{ch['id']}/approve", {})
    assert status == 423, body                                              # no confirmation yet
    assert _plot_price(member, pid, unit_id) == 1000000


def test_the_owner_approves_and_the_exact_values_are_saved_with_history(owner):
    tid, member, pid, unit_id, tk = _workspace_with_plot("approve ")
    _start(owner, tid, tk)
    ch = _propose(owner, pid, unit_id, {"price": 900000})[1]["change"]
    status, body, _ = member.call("POST", f"/api/v1/support/tickets/{tk}/changes/{ch['id']}/approve", {},
                                  headers=step_up_headers(member, "support_change_approve", tid, password=PW))
    assert status == 200, body
    assert _plot_price(member, pid, unit_id) == 900000
    rows = member.call("GET", f"/api/v1/properties/{pid}/units")[1]["units"]
    unit = next(u for u in rows if u["id"] == unit_id)
    assert unit["history"][-1]["event"] == "support:change"
    assert _change_of(member, tk, ch["id"])["status"] == "applied"
    again, body, _ = member.call("POST", f"/api/v1/support/tickets/{tk}/changes/{ch['id']}/approve", {},
                                 headers=step_up_headers(member, "support_change_approve", tid, password=PW))
    assert again == 409 and body["error"]["code"] == "ALREADY_DECIDED"


def test_a_record_changed_after_the_request_is_not_overwritten(owner):
    tid, member, pid, unit_id, tk = _workspace_with_plot("stale ")
    _start(owner, tid, tk)
    ch = _propose(owner, pid, unit_id, {"price": 900000})[1]["change"]
    member.call("PATCH", f"/api/v1/units/{unit_id}", {"price": 950000})     # the Owner changes it first
    status, body, _ = member.call("POST", f"/api/v1/support/tickets/{tk}/changes/{ch['id']}/approve", {},
                                  headers=step_up_headers(member, "support_change_approve", tid, password=PW))
    assert status == 409 and body["error"]["code"] == "CHANGED_SINCE_REQUEST", body
    assert _plot_price(member, pid, unit_id) == 950000
    assert _change_of(member, tk, ch["id"])["status"] == "stale"


def test_rejecting_saves_nothing(owner):
    tid, member, pid, unit_id, tk = _workspace_with_plot("reject ")
    _start(owner, tid, tk)
    ch = _propose(owner, pid, unit_id, {"price": 900000})[1]["change"]
    status, body, _ = member.call("POST", f"/api/v1/support/tickets/{tk}/changes/{ch['id']}/reject", {})
    assert status == 200, body
    assert _change_of(member, tk, ch["id"])["status"] == "rejected"
    assert _plot_price(member, pid, unit_id) == 1000000


def test_ending_the_session_cancels_the_pending_request(owner):
    tid, member, pid, unit_id, tk = _workspace_with_plot("stopped ")
    _start(owner, tid, tk)
    ch = _propose(owner, pid, unit_id, {"price": 900000})[1]["change"]
    assert owner.call("POST", "/api/v1/platform/impersonation/stop", {})[0] == 200
    assert _change_of(member, tk, ch["id"])["status"] == "cancelled"
    status, body, _ = member.call("POST", f"/api/v1/support/tickets/{tk}/changes/{ch['id']}/approve", {},
                                  headers=step_up_headers(member, "support_change_approve", tid, password=PW))
    assert status == 409 and body["error"]["code"] == "ALREADY_DECIDED"
    assert _plot_price(member, pid, unit_id) == 1000000


def test_closing_the_ticket_cancels_the_pending_request(owner):
    tid, member, pid, unit_id, tk = _workspace_with_plot("closed ")
    _start(owner, tid, tk)
    ch = _propose(owner, pid, unit_id, {"price": 900000})[1]["change"]
    assert member.call("POST", f"/api/v1/support/tickets/{tk}/close", {})[0] == 200
    assert _change_of(member, tk, ch["id"])["status"] == "cancelled"
    assert _plot_price(member, pid, unit_id) == 1000000


def test_the_owner_is_told_on_the_ticket(owner):
    tid, member, pid, unit_id, tk = _workspace_with_plot("told ")
    _start(owner, tid, tk)
    _propose(owner, pid, unit_id, {"price": 900000}, reason="Owner asked for a price fix")
    tickets = member.call("GET", "/api/v1/support/tickets")[1]["tickets"]
    events = next(t for t in tickets if t["id"] == tk)["events"]
    assert any("Your approval is needed" in e["text"] for e in events)
