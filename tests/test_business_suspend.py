"""Own business: there is no way to suspend it (1.41.10, docs/53 sections 16 and 19).

The 1.41.5 route `POST /api/v1/tenant/suspend` was removed in 1.41.10. The user's rule: suspension
applies to sub-accounts only, never to the owner's own account. What stays:

  1. The suspend route no longer exists, for anyone, even an owner with a valid confirmation.
     Nothing changes when it is called.
  2. Turning a business back on still works for a business suspended before 1.41.10, so existing
     records can always be reversed. Owner only; a business that is not suspended gets 409.
  3. The screen no longer shows an own-business suspend button.

The rule that a suspended own business blocks members but not owners is checked as a unit in
tests/test_subaccount_control.py (block_reason). A live test cannot set the flag any more: the
only route that set it is gone.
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


def test_the_own_business_suspend_route_is_gone(owner):
    status, body, _ = owner.call("POST", "/api/v1/tenant/suspend", {"reason": REASON},
                                 headers=step_up_headers(owner, "suspend_business", "suspend"))
    assert status == 404, body
    assert owner.call("GET", "/api/v1/tenant")[1]["suspended"] is False


def test_the_own_business_suspend_route_is_gone_for_managers_too(manager):
    status, body, _ = manager.call("POST", "/api/v1/tenant/suspend", {"reason": REASON})
    assert status == 404, body


def test_turning_on_a_business_that_is_not_suspended_is_refused(owner):
    status, body, _ = owner.call("POST", "/api/v1/tenant/unsuspend", {},
                                 headers=step_up_headers(owner, "suspend_business", "release"))
    assert status == 409, body
    assert body["error"]["code"] == "NOT_SUSPENDED"


def test_turning_on_needs_the_owner(manager):
    status, body, _ = manager.call("POST", "/api/v1/tenant/unsuspend", {})
    assert status == 403, body


def test_the_screen_has_no_own_business_suspend_button():
    js = (ROOT / "web" / "js" / "views-platform.js").read_text(encoding="utf-8")
    assert "data-act=\"suspend-business-open\"" not in js
    assert "form:suspend-business" not in js
    assert "unsuspend-business" not in js
    assert "function workspacesCard" in js  # 1.45.5: the sub-account card is the Super Admin workspace table


def test_every_targeted_step_up_names_its_target(owner):
    """1.41.6: a 423 must name its target, or the retry is refused. Checked on the kill switch
    (the own-business suspend route is gone in 1.41.10)."""
    status, res, _ = owner.call("POST", "/api/v1/tenant/kill-switch", {"engage": True})
    assert status == 423, res
    assert res["error"]["details"][0]["target"] == "engage", res
