"""Outbound email for account recovery. Provider-agnostic.

Nothing is sent until EMAIL_PROVIDER is set. Two adapters cover every common provider:

- `resend`: the Resend HTTP API (needs RESEND_API_KEY). Free tier at the time of
  writing: 3,000 emails a month, 100 a day.
- `smtp`: any SMTP relay. SendGrid, Brevo, Amazon SES, Mailgun, Postmark, or the
  business's own mail server all offer SMTP credentials. Needs SMTP_HOST and,
  usually, SMTP_USER and SMTP_PASSWORD.

The owner only supplies secrets (API key, or SMTP login) and the sender address.
Secret values are never returned, logged, or written to the audit trail.
"""
from __future__ import annotations

import json
import smtplib
import ssl
import urllib.request
from email.message import EmailMessage
from typing import Any

from . import config as cfg

TIMEOUT_SECONDS = 10
PROVIDERS = ("resend", "smtp")
RESEND_URL = "https://api.resend.com/emails"


def provider() -> str:
    return (cfg.get("EMAIL_PROVIDER", "") or "").strip().lower()


def from_address() -> str:
    return (cfg.get("EMAIL_FROM", "") or "").strip()


def configured() -> tuple[bool, str]:
    """(ready, what is missing). Says which setting is missing, never a secret value."""
    p = provider()
    if p not in PROVIDERS:
        return False, "No email provider is connected. Set EMAIL_PROVIDER to resend or smtp."
    if not from_address():
        return False, "EMAIL_FROM (the sender address) is not set."
    if p == "resend" and not cfg.get("RESEND_API_KEY", ""):
        return False, "RESEND_API_KEY is not set."
    if p == "smtp" and not cfg.get("SMTP_HOST", ""):
        return False, "SMTP_HOST is not set."
    return True, ""


def send(to: str, subject: str, text: str) -> dict[str, Any]:
    """Send one plain-text email. Never raises: returns a status the caller can audit."""
    ready, why = configured()
    if not ready:
        return {"status": "not_sent", "reason": why}
    try:
        if provider() == "resend":
            _send_resend(to, subject, text)
        else:
            _send_smtp(to, subject, text)
    except Exception as exc:  # network, auth, or the provider rejected the message
        # Only the exception class name: provider error bodies can echo secrets.
        return {"status": "failed", "provider": provider(), "reason": type(exc).__name__}
    return {"status": "sent", "provider": provider()}


def _send_resend(to: str, subject: str, text: str) -> None:
    body = json.dumps({"from": from_address(), "to": [to], "subject": subject, "text": text}).encode("utf-8")
    req = urllib.request.Request(
        RESEND_URL,
        data=body,
        method="POST",
        headers={
            "Authorization": "Bearer " + cfg.get("RESEND_API_KEY", ""),
            "Content-Type": "application/json",
            "User-Agent": "realtor-estates/1.0",
        },
    )
    with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as resp:  # raises on 4xx/5xx
        if resp.status >= 300:
            raise RuntimeError(f"http {resp.status}")


def _send_smtp(to: str, subject: str, text: str) -> None:
    msg = EmailMessage()
    msg["From"] = from_address()
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(text)
    host = cfg.get("SMTP_HOST", "")
    port = int(cfg.get("SMTP_PORT", "587") or 587)
    user = cfg.get("SMTP_USER", "")
    password = cfg.get("SMTP_PASSWORD", "")
    implicit_tls = (cfg.get("SMTP_SSL", "false") or "false").strip().lower() == "true"
    context = ssl.create_default_context()
    if implicit_tls:  # port 465
        with smtplib.SMTP_SSL(host, port, timeout=TIMEOUT_SECONDS, context=context) as s:
            if user:
                s.login(user, password)
            s.send_message(msg)
        return
    with smtplib.SMTP(host, port, timeout=TIMEOUT_SECONDS) as s:
        s.ehlo()
        if (cfg.get("SMTP_STARTTLS", "true") or "true").strip().lower() != "false":
            s.starttls(context=context)
            s.ehlo()
        if user:
            s.login(user, password)
        s.send_message(msg)
