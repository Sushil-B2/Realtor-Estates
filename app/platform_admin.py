"""The Super Admin: one account above every workspace (version 1.42.0, docs/01-PRD.md section 11).

Who this is for: the one person or company that sells the PWA CRM to other businesses (workspaces).
The Super Admin approves, suspends and restores each workspace and collects its subscription.

Rules (docs/01 section 11):
  * Exactly one Super Admin account on the whole platform.
  * It is recorded on the root tenant as `super_admin_user_id`. Nothing in the API can set it:
    the tenant PATCH route accepts only a whitelist of settings, and the only writer is
    `bootstrap()`, which refuses when a Super Admin already exists.
  * A workspace is every tenant except the root (1.45.5). A workspace that the Super Admin sold
    has `parent_agency_tenant_id` set; one that signed up itself is "not approved" until the Super
    Admin approves it, which sets `platform_managed`. Its owner keeps full control of its own
    workspace; the Super Admin never reads a workspace's leads, contacts or team data. The Super
    Admin works only with control fields (status, plan, billing).
  * An ended subscription keeps its data for RETAIN_DAYS (90). The Super Admin can restore it in
    that time. After that the restore is refused (`can_restore`). Automatic deletion is not built.
  * Impersonation of a workspace is not part of this module (docs/01 section 11.5).
"""
from __future__ import annotations

from typing import Any


def _tenant_of(store, tenant_id: str) -> dict | None:
    return next((t for t in store.db["tenants"] if t.get("id") == tenant_id), None)


def super_admin_tenant(store) -> dict | None:
    """The root tenant whose owner is the Super Admin, or None before bootstrap."""
    return next((t for t in store.db["tenants"] if t.get("super_admin_user_id")), None)


def is_super_admin(store, user: dict | None) -> bool:
    """True only for the one recorded Super Admin user, inside the root tenant."""
    if not user or not user.get("id"):
        return False
    root = super_admin_tenant(store)
    return bool(root) and root.get("super_admin_user_id") == user["id"] and user.get("tenant_id") == root["id"]


DAY = 86400
RETAIN_DAYS = 90
# 0026: a support session (docs/01 section 11.5) lasts 30 minutes and cannot be extended.
IMPERSONATION_TTL = 30 * 60


def workspaces(store, root_tid: str) -> list[dict[str, Any]]:
    """Every workspace on the platform (every tenant except the root). Tenant rows only, never their data."""
    # 0032: a deleted workspace is not on the platform at all (not even as Ended).
    return [t for t in store.db["tenants"] if t.get("id") != root_tid and not t.get("deleted_at")]


def is_managed(t: dict[str, Any]) -> bool:
    """True once the Super Admin has sold or approved the workspace: it then follows the platform's billing."""
    return bool(t.get("parent_agency_tenant_id") or t.get("platform_managed"))


def workspace_status(t: dict[str, Any], at: int, billing_state: str) -> dict[str, str]:
    """The one status shown for a workspace. Text and colour; colours match the plot colours (docs/design 2026-12-18)."""
    if int(t.get("subscription_ended_at") or 0):
        return {"key": "ended", "label": "Ended", "tone": "grey"}
    if t.get("suspended"):
        return {"key": "suspended", "label": "Suspended", "tone": "red"}
    if not is_managed(t):
        return {"key": "awaiting_approval", "label": "Awaiting approval", "tone": "blue"}
    if billing_state == "overdue":
        return {"key": "overdue", "label": "Locked: payment over 7 days late", "tone": "red"}
    return {"key": "active", "label": "Active", "tone": "green"}


def can_restore(t: dict[str, Any], at: int) -> tuple[bool, str]:
    """Whether an ended subscription can still be restored, and the reason if not."""
    ended = int(t.get("subscription_ended_at") or 0)
    if not ended:
        return False, "NOT_ENDED"
    if at > int(t.get("retain_until") or 0):
        return False, "RETENTION_PASSED"
    return True, ""


def bootstrap(store, tenant_id: str, user_id: str) -> dict[str, Any]:
    """Record the one Super Admin. Raises ValueError if the platform already has one, or if the
    user is not an owner of that tenant. Called once, by the operator, never by an API route."""
    if super_admin_tenant(store) is not None:
        raise ValueError("A Super Admin is already set. There is exactly one.")
    tenant = _tenant_of(store, tenant_id)
    if tenant is None:
        raise ValueError("Tenant not found.")
    if tenant.get("parent_agency_tenant_id"):
        raise ValueError("The root tenant cannot be a workspace.")
    user = next((u for u in store.db["users"] if u.get("id") == user_id and u.get("tenant_id") == tenant_id), None)
    if user is None or user.get("role") != "owner":
        raise ValueError("The Super Admin must be an owner of the root tenant.")
    store.update("tenants", tenant_id, tenant_id, {"super_admin_user_id": user_id})
    store.audit(tenant_id, "platform", "platform.super_admin.set", user_id, {})
    return {"tenant_id": tenant_id, "user_id": user_id}
