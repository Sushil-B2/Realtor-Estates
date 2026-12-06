"""Suspend the business: owner only, reason required, reversible (1.41.5, docs/53 section 16).

Rules under test:
  1. Only the owner can suspend or turn the business back on (403 for everyone else).
  2. A reason of at least 10 characters is required (400 REASON_REQUIRED).
  3. Each change needs a fresh step-up confirmation (423 without it).
  4. While suspended, team members other than owners cannot sign in (403 BUSINESS_SUSPENDED)
     and a session that already existed stops working at once.
  5. Owners keep access, so the business can always turn itself back on.
  6. Turning it back on restores every member's access. Nothing is deleted.
  7. Suspending twice, or turning on a business that is not suspended, is refused (409).

Every test that suspends the demo workspace turns it back on in `finally`, so a failure
in one test cannot leave the shared demo workspace suspended for the next.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from conftest import Session, step_up_headers  # noqa: F401

REASON = "Suspected misuse of the shared login, checking with the owner."

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture()
def manager():
    s = Session()
    s.login("manager@realtorestates.app")
    return s


def _suspend(owner, reason=REASON):
    return owner.call("POST", "/api/v1/tenant/suspend", {"reason": reason},
                      headers=step_up_headers(owner, "suspend_business", "suspend"))


def _release(owner):
    return owner.call("POST", "/api/v1/tenant/unsuspend", {},
                      headers=step_up_headers(owner, "suspend_business", "release"))


@pytest.fixture()
def suspended(owner):
    """Owner turns the business off; always turned back on afterwards."""
    status, body, _ = _suspend(owner)
    assert status == 200, body
    try:
        yield owner
    finally:
        _release(owner)


def test_manager_cannot_suspend_the_business(manager):
    status, body, _ = manager.call("POST", "/api/v1/tenant/suspend", {"reason": REASON})
    assert status == 403, body


def test_reason_is_required(owner):
    status, body, _ = owner.call("POST", "/api/v1/tenant/suspend", {"reason": "no"})
    assert status == 400, body
    assert body["error"]["code"] == "REASON_REQUIRED"


def test_suspend_needs_a_fresh_confirmation(owner):
    status, body, _ = owner.call("POST", "/api/v1/tenant/suspend", {"reason": REASON})
    assert status == 423, body
    assert body["error"]["code"] == "STEP_UP_REQUIRED"
    assert owner.call("GET", "/api/v1/tenant")[1]["suspended"] is False


def test_suspended_business_blocks_staff_and_existing_sessions(owner, manager, suspended):
    status, body, _ = manager.call("GET", "/api/v1/auth/me")
    assert status == 403, body
    assert body["error"]["code"] == "BUSINESS_SUSPENDED"
    status, body, _ = manager.call("GET", "/api/v1/contacts")
    assert status == 403, body
    assert body["error"]["code"] == "BUSINESS_SUSPENDED"


def test_new_staff_sign_in_is_refused_while_suspended(suspended):
    s = Session()
    status, body, _ = s.call("POST", "/api/v1/auth/login",
                             {"email": "manager@realtorestates.app", "password": "Demo@12345!"}, csrf=False)
    assert status == 403, body
    assert body["error"]["code"] == "BUSINESS_SUSPENDED"


def test_owner_keeps_access_and_sees_the_reason(suspended):
    status, body, _ = suspended.call("GET", "/api/v1/tenant")
    assert status == 200, body
    assert body["suspended"] is True
    assert body["suspended_reason"] == REASON


def test_turning_it_back_on_restores_staff_access(owner, manager):
    assert _suspend(owner)[0] == 200
    assert manager.call("GET", "/api/v1/auth/me")[0] == 403
    status, body, _ = _release(owner)
    assert status == 200, body
    assert manager.call("GET", "/api/v1/auth/me")[0] == 200
    assert owner.call("GET", "/api/v1/tenant")[1]["suspended"] is False


def test_suspending_twice_is_refused(owner, suspended):
    status, body, _ = _suspend(owner)
    assert status == 409, body
    assert body["error"]["code"] == "ALREADY_SUSPENDED"


def test_turning_on_a_business_that_is_not_suspended_is_refused(owner):
    status, body, _ = _release(owner)
    assert status == 409, body
    assert body["error"]["code"] == "NOT_SUSPENDED"


def test_suspend_screen_names_the_business_and_the_people():
    """1.41.6 wording, now for sub-accounts (1.41.9). The owner's own business has no suspend
    button on this screen: the user's rule is that suspension applies to sub-accounts only.
    The screen says who gets locked out and asks for the sub-account name before anything changes."""
    js = (ROOT / "web" / "js" / "views-platform.js").read_text(encoding="utf-8")
    assert "function subaccountsCard" in js
    assert "Sub-accounts you provide the CRM to" in js
    assert "Type the sub-account name to confirm" in js
    assert "Everyone in <b>${esc(name)}</b> will be" in js
    assert "data-act=\"suspend-business-open\"" not in js     # no own-business suspend button
    assert "form:suspend-business" not in js
    assert "typed_name: payload.typed_name" in js


def test_every_targeted_step_up_names_its_target(owner):
    """1.41.6: the same gap as the lead delete. A 423 that does not name its target makes the
    screen send an empty one, and the retry is refused. Checked on the kill switch and on the
    suspend route (both pass a target to require_step_up)."""
    for path, body, target in [
        ("/api/v1/tenant/kill-switch", {"engage": True}, "engage"),
        ("/api/v1/tenant/suspend", {"reason": REASON}, "suspend"),
    ]:
        status, res, _ = owner.call("POST", path, body)
        assert status == 423, (path, res)
        assert res["error"]["details"][0]["target"] == target, (path, res)
