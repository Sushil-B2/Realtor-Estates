"""A providing business controls its sub-accounts (version 1.41.9, docs/53 section 19).

Rules under test:
  1. Only the owner of the providing business can act on a sub-account. A manager gets 403.
     A sub-account that belongs to another business, or the business itself, gets 404.
  2. Suspending needs a reason of 10+ characters, the sub-account's exact name typed, and a
     fresh confirmation for that sub-account (423 without it). Everyone inside is then refused
     at sign-in (403 BUSINESS_SUSPENDED), and a session that is already open stops on its next call.
  3. Turning it back on needs a fresh confirmation too; access comes back.
  4. Recording a payment extends the paid-until date by whole months (1 to 12). It does not lift a
     suspension by itself.
  5. The 7-day grace rule and the lock after it are checked on the rules module (unit tests below),
     because a live test would need to wait 7 days.
"""
from __future__ import annotations

import time
import uuid

import pytest

from conftest import Session, step_up_headers  # noqa: F401
import app.subaccount_control as sc

DAY = 86400


@pytest.fixture()
def manager():
    s = Session()
    s.login("manager@realtorestates.app")
    return s


def _provision(owner):
    tag = uuid.uuid4().hex[:8]
    name = f"Test Builder {tag}"
    email = f"admin.{tag}@subaccount.example"
    status, body, _ = owner.call("POST", "/api/v1/agency/subaccounts",
                                 {"name": name, "admin_email": email,
                                  "admin_password": "Child@Pass12345", "admin_name": "Child Admin"})
    assert status == 200, body
    return body["subaccount"]["tenant_id"], name, email


def _row(owner, tid):
    status, body, _ = owner.call("GET", "/api/v1/agency/subaccounts")
    assert status == 200, body
    return next(r for r in body["subaccounts"] if r["tenant_id"] == tid)


def test_a_manager_cannot_manage_sub_accounts(owner, manager):
    tid, _, _ = _provision(owner)
    assert manager.call("POST", f"/api/v1/agency/subaccounts/{tid}/payments", {"months": 1})[0] == 403
    assert manager.call("POST", f"/api/v1/agency/subaccounts/{tid}/suspend", {"reason": "x" * 12})[0] == 403


def test_a_sub_account_outside_this_business_is_not_found(owner):
    status, body, _ = owner.call("POST", "/api/v1/agency/subaccounts/tnt_doesnotexist/payments", {"months": 1})
    assert status == 404, body
    own = owner.call("GET", "/api/v1/tenant")[1]["id"]
    status, body, _ = owner.call("POST", f"/api/v1/agency/subaccounts/{own}/suspend",
                                 {"reason": "x" * 12, "typed_name": "anything"})
    assert status == 404, body


def test_a_new_sub_account_is_not_locked_until_a_payment_date_is_set(owner):
    tid, name, email = _provision(owner)
    row = _row(owner, tid)
    assert row["billing_state"] == "not_set"
    assert row["suspended"] is False and row["block_reason"] is None
    child = Session()
    child.login(email, "Child@Pass12345")          # the child's owner can sign in
    assert child.call("GET", "/api/v1/auth/me")[0] == 200


def test_recording_a_payment_sets_the_paid_until_date(owner):
    tid, _, _ = _provision(owner)
    before = int(time.time())
    status, body, _ = owner.call("POST", f"/api/v1/agency/subaccounts/{tid}/payments", {"months": 2})
    assert status == 200, body
    assert body["billing_state"] == "paid"
    assert before + 59 * DAY < body["billing_paid_until"] < before + 61 * DAY
    assert _row(owner, tid)["billing_state"] == "paid"


def test_payment_months_must_be_one_to_twelve(owner):
    tid, _, _ = _provision(owner)
    for bad in (0, 13, "x", None):
        status, body, _ = owner.call("POST", f"/api/v1/agency/subaccounts/{tid}/payments", {"months": bad})
        assert status == 422, (bad, body)


def test_suspend_checks_reason_name_and_confirmation(owner):
    tid, name, _ = _provision(owner)
    assert owner.call("POST", f"/api/v1/agency/subaccounts/{tid}/suspend",
                      {"reason": "short", "typed_name": name})[0] == 400
    status, body, _ = owner.call("POST", f"/api/v1/agency/subaccounts/{tid}/suspend",
                                 {"reason": "Unpaid for two months.", "typed_name": "wrong name"})
    assert status == 422 and body["error"]["code"] == "TYPED_NAME_MISMATCH", body
    status, body, _ = owner.call("POST", f"/api/v1/agency/subaccounts/{tid}/suspend",
                                 {"reason": "Unpaid for two months.", "typed_name": name.upper()})
    assert status == 423, body                       # the name matches, but no confirmation yet


def test_suspend_stops_the_team_and_turning_it_back_on_restores_access(owner):
    tid, name, email = _provision(owner)
    child = Session()
    child.login(email, "Child@Pass12345")
    assert child.call("GET", "/api/v1/auth/me")[0] == 200

    reason = "Two months unpaid, agreed to pause."
    status, body, _ = owner.call("POST", f"/api/v1/agency/subaccounts/{tid}/suspend",
                                 {"reason": reason, "typed_name": name},
                                 headers=step_up_headers(owner, "subaccount_suspend", tid))
    assert status == 200, body
    row = _row(owner, tid)
    assert row["suspended"] is True and row["block_reason"] == "BUSINESS_SUSPENDED"
    assert row["suspended_reason"] == reason

    # an open session stops at its next request; a new sign-in is refused
    status, body, _ = child.call("GET", "/api/v1/auth/me")
    assert status == 403 and body["error"]["code"] == "BUSINESS_SUSPENDED", body
    fresh = Session()
    status, body, _ = fresh.call("POST", "/api/v1/auth/login",
                                 {"email": email, "password": "Child@Pass12345"}, csrf=False)
    assert status == 403 and body["error"]["code"] == "BUSINESS_SUSPENDED", body

    # a second suspend is refused, and turning back on needs its own confirmation
    assert owner.call("POST", f"/api/v1/agency/subaccounts/{tid}/suspend",
                      {"reason": reason, "typed_name": name},
                      headers=step_up_headers(owner, "subaccount_suspend", tid))[0] == 409
    assert owner.call("POST", f"/api/v1/agency/subaccounts/{tid}/unsuspend", {})[0] == 423
    status, body, _ = owner.call("POST", f"/api/v1/agency/subaccounts/{tid}/unsuspend", {},
                                 headers=step_up_headers(owner, "subaccount_unsuspend", tid))
    assert status == 200, body
    back = Session()
    back.login(email, "Child@Pass12345")
    assert back.call("GET", "/api/v1/auth/me")[0] == 200


def test_a_suspend_confirmation_cannot_be_used_to_turn_back_on(owner):
    tid, name, _ = _provision(owner)
    assert owner.call("POST", f"/api/v1/agency/subaccounts/{tid}/suspend",
                      {"reason": "Unpaid, pausing for now.", "typed_name": name},
                      headers=step_up_headers(owner, "subaccount_suspend", tid))[0] == 200
    status, body, _ = owner.call("POST", f"/api/v1/agency/subaccounts/{tid}/unsuspend", {},
                                 headers=step_up_headers(owner, "subaccount_suspend", tid))
    assert status in (403, 423), body               # the confirmation is for a different action
    assert _row(owner, tid)["suspended"] is True
    owner.call("POST", f"/api/v1/agency/subaccounts/{tid}/unsuspend", {},
               headers=step_up_headers(owner, "subaccount_unsuspend", tid))


def test_payment_does_not_lift_a_suspension(owner):
    tid, name, _ = _provision(owner)
    owner.call("POST", f"/api/v1/agency/subaccounts/{tid}/suspend",
               {"reason": "Unpaid, pausing for now.", "typed_name": name},
               headers=step_up_headers(owner, "subaccount_suspend", tid))
    owner.call("POST", f"/api/v1/agency/subaccounts/{tid}/payments", {"months": 1})
    assert _row(owner, tid)["suspended"] is True
    owner.call("POST", f"/api/v1/agency/subaccounts/{tid}/unsuspend", {},
               headers=step_up_headers(owner, "subaccount_unsuspend", tid))


# ---- the rules module, checked directly (the 7-day lock cannot be waited for in a test) ----

NOW = 1_800_000_000


def test_billing_states_follow_the_seven_day_grace():
    assert sc.billing_state({}, NOW) == "not_set"
    assert sc.billing_state({"billing_paid_until": NOW + DAY}, NOW) == "paid"
    assert sc.billing_state({"billing_paid_until": NOW}, NOW) == "paid"              # paid through the day
    assert sc.billing_state({"billing_paid_until": NOW - DAY}, NOW) == "grace"
    assert sc.billing_state({"billing_paid_until": NOW - 7 * DAY}, NOW) == "grace"  # 7 days is still grace
    assert sc.billing_state({"billing_paid_until": NOW - 8 * DAY}, NOW) == "overdue"


def test_an_overdue_sub_account_locks_everyone_inside_including_its_owner():
    child = {"parent_agency_tenant_id": "tnt_parent", "billing_paid_until": NOW - 8 * DAY}
    assert sc.block_reason(child, "owner", NOW) == "BILLING_OVERDUE"
    assert sc.block_reason(child, "agent", NOW) == "BILLING_OVERDUE"


def test_grace_does_not_lock_anyone():
    child = {"parent_agency_tenant_id": "tnt_parent", "billing_paid_until": NOW - 3 * DAY}
    assert sc.block_reason(child, "owner", NOW) is None
    assert sc.block_reason(child, "agent", NOW) is None


def test_a_suspended_sub_account_locks_everyone_inside():
    child = {"parent_agency_tenant_id": "tnt_parent", "suspended": True}
    assert sc.block_reason(child, "owner", NOW) == "BUSINESS_SUSPENDED"
    assert sc.block_reason(child, "viewer", NOW) == "BUSINESS_SUSPENDED"


def test_an_own_business_keeps_the_owner_rule():
    own = {"suspended": True}
    assert sc.block_reason(own, "owner", NOW) is None          # 1.41.5: owners keep access
    assert sc.block_reason(own, "agent", NOW) == "BUSINESS_SUSPENDED"


def test_extending_a_payment_starts_from_the_later_of_today_and_the_current_date():
    late = {"billing_paid_until": NOW - 20 * DAY}
    assert sc.extend_paid_until(late, 1, NOW) == NOW + 30 * DAY
    ahead = {"billing_paid_until": NOW + 10 * DAY}
    assert sc.extend_paid_until(ahead, 2, NOW) == NOW + 70 * DAY
