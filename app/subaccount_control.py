"""A parent business controls its sub-accounts (1.41.9, docs/53 section 19).

Who this is for: the company that provides the CRM to a builder, broker or partner
(a white-label sub-account). The sub-account pays the parent. The parent's owner
can suspend a sub-account, record a payment, and turn it back on. This module holds
the rules; app/api.py applies them at sign-in and on every request.

Rules:
  * A sub-account has a `billing_paid_until` date (unix seconds). Until that date it is paid.
  * A payment that is up to GRACE_DAYS (7) late is a warning only ("grace").
  * More than 7 days after the paid-until date the sub-account is locked for everyone in it,
    owners included, with the code BILLING_OVERDUE. Nothing is deleted. Paying unlocks it.
  * The parent's owner can suspend a sub-account at any time (BUSINESS_SUSPENDED for everyone
    in it). Only the same owner turns it back on.
  * A sub-account that has no paid-until date yet is not locked for non-payment. The parent
    sets the first date when it records the first payment.
  * A business that is not a sub-account keeps the own-business rule (1.41.5): owners keep access.
"""
from __future__ import annotations

from typing import Any

DAY = 86400
GRACE_DAYS = 7
MONTH_DAYS = 30


def complimentary_active(t: dict[str, Any], at: int) -> bool:
    """Free access granted by the Super Admin (1.42.2). `until` 0 means no end date."""
    c = t.get("complimentary") or {}
    if not c.get("granted"):
        return False
    until = int(c.get("until") or 0)
    return until == 0 or at < until


def billing_state(t: dict[str, Any], at: int) -> str:
    if complimentary_active(t, at):
        return "complimentary"
    paid = int(t.get("billing_paid_until") or 0)
    if not paid:
        return "not_set"
    if at <= paid:
        return "paid"
    if at <= paid + GRACE_DAYS * DAY:
        return "grace"
    return "overdue"


def block_reason(t: dict[str, Any], role: str, at: int) -> str | None:
    """Why this person may not use the business right now, or None."""
    # 0032: a deleted workspace is locked for everyone, owners included.
    if t.get("deleted_at"):
        return "WORKSPACE_DELETED"
    if not (t.get("parent_agency_tenant_id") or t.get("platform_managed")):
        # Own business (1.41.5): members other than owners are stopped, owners keep access.
        if t.get("suspended") and role != "owner":
            return "BUSINESS_SUSPENDED"
        return None
    # Sold or approved by the Super Admin: the provider decides, so nobody inside is exempt.
    if int(t.get("subscription_ended_at") or 0):
        return "SUBSCRIPTION_ENDED"
    if t.get("suspended"):
        return "BUSINESS_SUSPENDED"
    if billing_state(t, at) == "overdue":
        return "BILLING_OVERDUE"
    return None


def block_message(reason: str) -> str:
    if reason == "WORKSPACE_DELETED":
        return "This workspace has been deleted. Contact your provider if you need its data."
    if reason == "SUBSCRIPTION_ENDED":
        return ("This workspace's subscription has ended. Contact your provider to restore it. "
                "Its data is kept for 90 days after the end.")
    if reason == "BILLING_OVERDUE":
        return ("This account is locked because a payment is more than 7 days late. "
                "Ask your provider to record the payment.")
    return "This workspace is suspended by your provider. Contact your provider to turn it back on."


def extend_paid_until(t: dict[str, Any], months: int, at: int) -> int:
    """New paid-until date: months added to the later of today and the current date."""
    base = max(int(t.get("billing_paid_until") or 0), at)
    return base + months * MONTH_DAYS * DAY
