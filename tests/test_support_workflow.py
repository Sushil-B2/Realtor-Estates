"""0032: the Super Admin moves a support ticket on, and the owner sees each step on the ticket.

Live server. Rules under test:
- steps: working, waiting for the owner, to the developer team, resolved
- waiting for the owner and resolved need a note of at least 10 characters
- the developer team needs a priority: P1 (8 hours), P2 (72 hours) or P3 (next planned release)
- each step is written to the ticket's events, which the owner reads
- a closed ticket takes no more steps
- only the Super Admin can move a ticket or read the developer queue
"""
from __future__ import annotations

import time

from conftest import Session
from test_super_admin_workspaces import PW, _signup
from test_support_sessions import _ticket


def _setup(prefix: str):
    tid, _, email = _signup(prefix)
    member = Session()
    member.login(email, PW)
    tk = _ticket(member, subject="Lead form fails on save, please check")
    return tid, member, tk


def _stage(owner: Session, tid: str, tk: str, stage: str, note: str = "", priority: str = ""):
    return owner.call("POST", f"/api/v1/platform/workspaces/{tid}/tickets/{tk}/stage",
                      {"stage": stage, "note": note, "priority": priority})


def _owner_view(member: Session, tk: str) -> dict:
    return next(t for t in member.call("GET", "/api/v1/support/tickets")[1]["tickets"] if t["id"] == tk)


def test_waiting_for_the_owner_needs_a_note_and_the_owner_reads_it(owner):
    tid, member, tk = _setup("flow-wait ")
    status, body, _ = _stage(owner, tid, tk, "waiting_owner", note="short")
    assert status == 422 and body["error"]["code"] == "NOTE_REQUIRED", body
    status, body, _ = _stage(owner, tid, tk, "waiting_owner", note="Please send a screenshot of the form.")
    assert status == 200, body
    seen = _owner_view(member, tk)
    assert seen["stage"] == "waiting_owner"
    assert any(e["text"] == "Waiting for you: Please send a screenshot of the form." for e in seen["events"])
    assert seen["first_reply_due"] == 0  # the first reply has been made


def test_the_developer_team_needs_a_priority_and_gets_a_due_time(owner):
    tid, member, tk = _setup("flow-dev ")
    status, body, _ = _stage(owner, tid, tk, "developer")
    assert status == 422 and body["error"]["code"] == "VALIDATION_FAILED", body
    before = int(time.time())
    status, body, _ = _stage(owner, tid, tk, "developer", priority="P1")
    assert status == 200, body
    assert body["ticket"]["dev_priority"] == "P1"
    assert before + 8 * 3600 - 5 <= body["ticket"]["dev_due_at"] <= before + 8 * 3600 + 60
    queue = owner.call("GET", "/api/v1/platform/developer-queue")[1]["tickets"]
    assert tk in {t["ticket_id"] for t in queue}
    assert _owner_view(member, tk)["events"][-1]["text"].startswith("Passed to the developer team (P1).")


def test_p3_has_no_due_date(owner):
    tid, member, tk = _setup("flow-p3 ")
    status, body, _ = _stage(owner, tid, tk, "developer", priority="P3")
    assert status == 200 and body["ticket"]["dev_due_at"] == 0, body


def test_resolved_needs_a_note_and_a_closed_ticket_takes_no_more_steps(owner):
    tid, member, tk = _setup("flow-close ")
    status, body, _ = _stage(owner, tid, tk, "resolved", note="")
    assert status == 422 and body["error"]["code"] == "NOTE_REQUIRED", body
    status, body, _ = _stage(owner, tid, tk, "resolved", note="The form now saves. Please check and close.")
    assert status == 200, body
    assert member.call("POST", f"/api/v1/support/tickets/{tk}/close", {})[0] == 200
    status, body, _ = _stage(owner, tid, tk, "working")
    assert status == 409 and body["error"]["code"] == "ALREADY_CLOSED", body


def test_only_the_super_admin_moves_tickets_or_reads_the_developer_queue(owner):
    tid, member, tk = _setup("flow-deny ")
    status, body, _ = _stage(member, tid, tk, "working")
    assert status == 403, body
    assert member.call("GET", "/api/v1/platform/developer-queue")[0] == 403
