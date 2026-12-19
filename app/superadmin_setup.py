"""One-time setup of the Super Admin (docs/01-PRD.md section 11.1).

The platform has exactly one Super Admin. `platform_admin.bootstrap()` records it, and
nothing else can. This module is the web entry point for that one call:

  * It exists only while the operator has set `RE_SUPERADMIN_SETUP_CODE`. Without it the
    route answers 404 and does nothing.
  * The setup code is compared in constant time (SHA-256 of both sides, then
    `hmac.compare_digest`). It is never written to the store, the audit log or a response.
  * It works once. As soon as a Super Admin exists, every later call is refused with 409.
  * Failed attempts are rate-limited by the `auth` bucket on the route.

The operator removes `RE_SUPERADMIN_SETUP_CODE` from the hosting settings after the first
successful setup, so the page stops answering even before the code is checked.
"""
from __future__ import annotations

import hashlib
import hmac
import re
from typing import Any

from . import platform_admin as pa
from . import security as sec
from .store import nid, now

MIN_PASSWORD = sec.NEW_PASSWORD_MIN


class SetupRefused(Exception):
    """A refusal with an HTTP status, a stable code and a plain-language message."""

    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


def _same_code(given: str, expected: str) -> bool:
    # Hash both sides first so the comparison takes the same time whatever the lengths are.
    a = hashlib.sha256(given.encode("utf-8")).digest()
    b = hashlib.sha256(expected.encode("utf-8")).digest()
    return hmac.compare_digest(a, b)


def setup(store: Any, body: dict, configured_code: str) -> dict[str, Any]:
    """Create the root tenant and its owner, then record that owner as the Super Admin."""
    if not configured_code:
        raise SetupRefused(404, "NOT_FOUND", "Not found.")
    if pa.super_admin_tenant(store) is not None:
        raise SetupRefused(409, "SUPER_ADMIN_ALREADY_SET", "The Super Admin is already set up.")
    if not _same_code(str(body.get("setup_code", "")), configured_code):
        raise SetupRefused(403, "SETUP_CODE_INVALID", "The setup code is not correct.")

    org = str(body.get("org_name", "")).strip()[:80]
    name = str(body.get("name", "")).strip()[:80]
    email = str(body.get("email", "")).strip().lower()[:254]
    password = str(body.get("password", ""))
    if not org or not name:
        raise SetupRefused(400, "VALIDATION_FAILED", "Enter your business name and your name.")
    if not sec.valid_email(email):
        raise SetupRefused(400, "VALIDATION_FAILED", "Enter a valid work email.")
    problems = sec.password_problems(password, email)
    if problems:
        raise SetupRefused(422, "WEAK_PASSWORD", sec.password_message(problems))
    if any(u.get("email") == email for u in store.db["users"]):
        raise SetupRefused(409, "DUPLICATE_ACCOUNT", "That email already has an account.")

    tid = nid("tnt")
    slug = re.sub(r"[^a-z0-9]+", "-", org.lower()).strip("-")[:40] or "tenant"
    store.insert(
        "tenants",
        tid,
        {
            "id": tid,
            "tenant_id": tid,
            "name": org,
            "slug": slug,
            "plan": "trial",
            "region": "ap-south-1",
            "currency": "INR",
            "created_at": now(),
            "settings": {
                "timezone": "Asia/Kolkata",
                "quiet_hours": ["21:00", "09:00"],
                "ai_disclosure": True,
                "data_region": "India",
                "cross_border_ok": False,
            },
            "kill_switch": False,
        },
    )
    user = store.insert(
        "users",
        tid,
        {
            "name": name,
            "email": email,
            "role": "owner",
            "password_hash": sec.hash_password(password),
            "active": True,
            "mfa_enabled": False,
            "failed_attempts": 0,
            "last_login": now(),
        },
    )
    pa.bootstrap(store, tid, user["id"])
    store.audit(tid, email, "platform.super_admin.setup", user["id"], {})
    return {
        "ok": True,
        "message": "The Super Admin is set up. Sign in with this email and password. "
                   "Now remove the setup code from the hosting settings.",
        "user": {"email": email, "name": name},
    }
