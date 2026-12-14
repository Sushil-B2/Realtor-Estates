"""Forgot-password flow: one-time email reset links for local accounts.

Pure helpers. The HTTP routes live in api.py (they need Ctx and ApiError).

Rules (decisions recorded in UX-ROUND-2-DECISIONS-AND-PLAN.md §8f to §8h):
- Email link only. No lookup by name, phone, or any other detail.
- A link is single-use, expires after 30 minutes, and a new request replaces the old link.
- Only a SHA-256 hash of the token is stored; the raw token exists only in the email.
- An owner with two-factor sign-in must also enter a current authenticator code
  or a recovery code.
- Responses never reveal whether an email address has an account.
- Plain words, and each message says what to do next.
"""
from __future__ import annotations

import hmac
import secrets
from typing import Any, Iterable

from . import security as sec

TOKEN_TTL_SECONDS = 30 * 60
LINK_PATH = "/#/reset?t="

MSG = {
    "sent": ("If an account uses that email, a reset link is on its way. "
             "It expires in 30 minutes. Check your spam folder if it does not arrive."),
    "not_sent": ("Not sent: no email provider is connected yet. "
                 "Ask the Super Admin to connect one, then request the link again."),
    "bad_email": "Type the email you use to sign in, for example you@yourcompany.in.",
    "expired": "This reset link has expired. Request a new one from the sign-in help page.",
    "invalid": ("This reset link is not valid. It may have been used, replaced by a newer link, "
                "or cut short when it was copied. Open the newest email, or request a new reset "
                "link from the sign-in help page."),
    "short": "Use at least 15 characters. A sentence you can remember works well.",
    "code_needed": "Enter the 6-digit code from your authenticator app, or a recovery code.",
    "code_wrong": "That authenticator code is not right. Check the code in your app and try again.",
    "code_reused": "That code was already used. Wait for the next code in your app.",
    "recovery_wrong": "That recovery code is not valid, or it has already been used.",
    "done": "Password changed. Sign in with your new password.",
    "neon": "Password reset is handled by Neon Auth while RE_AUTH_MODE=neon.",
}

EMAIL_SUBJECT = "Reset your Realtor Estates password"


def new_token() -> str:
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    return sec.sha256_hex(token)


def link_for(base_url: str, token: str) -> str:
    return base_url.rstrip("/") + LINK_PATH + token


def email_text(link: str) -> str:
    return (
        "Someone asked to reset the password for your Realtor Estates account.\n\n"
        f"Reset it here (the link works once and expires in 30 minutes):\n{link}\n\n"
        "If you did not ask for this, ignore this email. Your password stays the same.\n"
    )


def find_user_by_token(users: Iterable[dict[str, Any]], token: str) -> dict[str, Any] | None:
    """The user whose live reset link matches this token, or None."""
    if not token:
        return None
    want = token_hash(token)
    for u in users:
        stored = (u.get("reset") or {}).get("h") or ""
        if stored and hmac.compare_digest(stored, want):
            return u
    return None
