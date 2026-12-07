"""The Super Admin: one account above every workspace (version 1.42.0, docs/01-PRD.md section 11).

Who this is for: the one person or company that sells the PWA CRM to other businesses (workspaces).
The Super Admin approves, suspends and restores each workspace and collects its subscription.

Rules (docs/01 section 11):
  * Exactly one Super Admin account on the whole platform.
  * It is recorded on the root tenant as `super_admin_user_id`. Nothing in the API can set it:
    the tenant PATCH route accepts only a whitelist of settings, and the only writer is
    `bootstrap()`, which refuses when a Super Admin already exists.
  * A workspace is a tenant whose `parent_agency_tenant_id` is the root tenant. Its owner keeps
    full control of its own workspace; the Super Admin never reads a workspace's leads, contacts
    or team data. The Super Admin works only with control fields (status, plan, billing).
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


def workspaces(store, root_tid: str) -> list[dict[str, Any]]:
    """Every workspace the root sells. Only the tenant rows are returned, never their data."""
    return [t for t in store.db["tenants"] if t.get("parent_agency_tenant_id") == root_tid]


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
