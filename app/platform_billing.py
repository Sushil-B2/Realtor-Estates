"""Super Admin billing for workspaces (version 1.42.1, docs/01-PRD.md section 11.2, docs/53 section 22).

The Super Admin sells workspaces and collects their subscription through the Super Admin's own
payment gateway (the root tenant's `payment_gateway`). Each workspace can pay in one of two ways,
chosen by the Super Admin per workspace:

  * "mandate": automatic renewal (the e-mandate default). Razorpay subscriptions or Stripe
    subscriptions. The workspace approves once at the provider's page; the provider charges each
    cycle, and each verified charge moves the paid-until date forward.
  * "link": a manual renewal link (the fallback). Any provider, including PhonePe and custom.
    It is an ordinary one-time payment request, applied by app/api.py as before.

Grace and locking stay in app/subaccount_control.py: 7 days after the paid-until date a workspace
is locked, and a verified payment unlocks it at once.

What this module never does:
  * read a workspace's leads, contacts or team (docs/01 section 11.5);
  * store a card number, UPI ID or bank detail. The provider keeps those.

Pure functions. HTTP goes through a `transport` argument, so tests never reach a provider.
The provider request shapes follow each provider's public API. Before a live renewal is relied on,
run one with test keys and check the events arrive (see docs/53 section 22).
"""
from __future__ import annotations

import base64
import json
import re
import urllib.parse
from typing import Any

from . import payment_gateways as pg
from . import subaccount_control as sc

CYCLES = {"monthly": 1, "annual": 12}
# The HTTP function the routes use. Tests replace it; production uses the real one.
TRANSPORT = pg.default_transport
AUTO_RENEW = ("razorpay", "stripe")
MAX_PLANS = 12
# Razorpay subscriptions need a number of cycles. 120 monthly or 10 yearly is ten years.
RAZORPAY_TOTAL_COUNT = {"monthly": 120, "annual": 10}
# Razorpay: "The amount must be at least INR 1.00" for a plan (checked 2026-12-07). Used for every currency:
# a plan below one whole unit is refused here, not at the provider.
MIN_PLAN_MINOR = 100
UNAVAILABLE = ("Automatic renewal works with Razorpay or Stripe. "
               "Use a renewal link for this provider.")
RENEWAL_KIND = "subscription_renewal"


# ---------------------------------------------------------------- plans

def plan_id_for(name: str, cycle: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:32] or "plan"
    return f"{slug}-{cycle}"


def validate_plans(rows: Any) -> tuple[list[dict[str, Any]], list[str]]:
    """Clean the Super Admin's plan list. Returns (plans, problems in plain words)."""
    if not isinstance(rows, list) or not rows:
        return [], ["Add at least one plan."]
    if len(rows) > MAX_PLANS:
        return [], [f"Keep to {MAX_PLANS} plans or fewer."]
    plans: list[dict[str, Any]] = []
    problems: list[str] = []
    seen: set[str] = set()
    for i, row in enumerate(rows, start=1):
        if not isinstance(row, dict):
            problems.append(f"Plan {i} is not valid.")
            continue
        name = str(row.get("name") or "").strip()
        cycle = str(row.get("cycle") or "").strip().lower()
        currency = str(row.get("currency") or "INR").strip().upper()
        if not name or len(name) > 60:
            problems.append(f"Plan {i} needs a name of up to 60 characters.")
            continue
        if cycle not in CYCLES:
            problems.append(f"{name}: choose monthly or annual.")
            continue
        if currency not in pg.ALLOWED_CURRENCIES:
            problems.append(f"{name}: choose a currency: {', '.join(pg.ALLOWED_CURRENCIES)}.")
            continue
        try:
            amount_minor = pg.to_minor(row.get("amount"), currency)
        except pg.GatewayError as exc:
            problems.append(f"{name}: {exc.message}")
            continue
        if amount_minor < MIN_PLAN_MINOR:
            problems.append(f"{name}: the amount must be at least 1 {currency}, the smallest a payment provider accepts.")
            continue
        pid = plan_id_for(name, cycle)
        if pid in seen:
            problems.append(f"{name}: two plans have the same name and cycle.")
            continue
        seen.add(pid)
        plans.append({"id": pid, "name": name, "cycle": cycle, "currency": currency,
                      "amount_minor": amount_minor, "months": CYCLES[cycle], "provider_plan_ids": {}})
    return plans, problems


def keep_provider_ids(new_plans: list[dict[str, Any]], old_plans: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Keep each plan's provider plan ids. They are keyed by provider and price (see plan_key), so a
    price change does not reuse an old provider plan: it simply gets a new key. Keys without a price
    (the 1.42.1 form, e.g. "razorpay") are dropped: ensure_provider_plan never reads them, and reusing
    such a plan could bill at a price nobody checked. The cost of dropping is one new provider plan."""
    old = {p["id"]: p for p in old_plans or []}
    out = []
    for p in new_plans:
        ids = (old.get(p["id"]) or {}).get("provider_plan_ids") or {}
        out.append({**p, "provider_plan_ids": {k: v for k, v in ids.items() if ":" in k}})
    return out


def price_for(plan: dict[str, Any], discount_percent: int = 0) -> int:
    """The price in minor units after an indefinite discount (1.42.2). Rounded half up."""
    pct = max(0, min(99, int(discount_percent or 0)))
    return (int(plan["amount_minor"]) * (100 - pct) + 50) // 100


def plan_key(provider: str, price_minor: int) -> str:
    return f"{provider}:{int(price_minor)}"


# ---------------------------------------------------------------- provider calls

def _basic(cfg: dict[str, str]) -> str:
    return base64.b64encode(f"{cfg['key_id']}:{cfg['key_secret']}".encode()).decode()


def ensure_provider_plan(provider: str, cfg: dict[str, str], plan: dict[str, Any], price_minor: int,
                         transport: pg.Transport = pg.default_transport) -> str:
    """Return the provider's plan id for this price, creating it once. The caller stores it on the plan
    under plan_key(provider, price_minor)."""
    if provider not in AUTO_RENEW:
        raise pg.GatewayError(409, "AUTO_RENEW_UNAVAILABLE", UNAVAILABLE)
    existing = (plan.get("provider_plan_ids") or {}).get(plan_key(provider, price_minor))
    if existing:
        return str(existing)
    if provider == "razorpay":
        body = {"period": "monthly" if plan["cycle"] == "monthly" else "yearly", "interval": 1,
                "item": {"name": plan["name"][:60], "amount": int(price_minor),
                         "currency": plan["currency"], "description": plan["name"][:200]},
                "notes": {"plan": plan["id"]}}
        status, raw = transport("POST", "https://api.razorpay.com/v1/plans",
                                {"Authorization": f"Basic {_basic(cfg)}", "Content-Type": "application/json"},
                                json.dumps(body).encode())
        out = pg._json_or_fail(status, raw, "Razorpay")
        if not out.get("id"):
            raise pg.GatewayError(502, "PAYMENT_PROVIDER_ERROR", "Razorpay did not return a plan id.")
        return str(out["id"])
    form = [("unit_amount", str(int(price_minor))), ("currency", plan["currency"].lower()),
            ("recurring[interval]", "month" if plan["cycle"] == "monthly" else "year"),
            ("product_data[name]", plan["name"][:250])]
    status, raw = transport("POST", "https://api.stripe.com/v1/prices",
                            {"Authorization": f"Bearer {cfg.get('secret_key', '')}",
                             "Content-Type": "application/x-www-form-urlencoded"},
                            urllib.parse.urlencode(form).encode())
    out = pg._json_or_fail(status, raw, "Stripe")
    if not out.get("id"):
        raise pg.GatewayError(502, "PAYMENT_PROVIDER_ERROR", "Stripe did not return a price id.")
    return str(out["id"])


def start_mandate(provider: str, cfg: dict[str, str], plan: dict[str, Any], provider_plan_id: str, *,
                  workspace_id: str, transport: pg.Transport = pg.default_transport) -> dict[str, str]:
    """Begin automatic renewal for one workspace. Returns {"url", "provider_subscription_id"}.
    Razorpay gives the subscription id now. Stripe gives it only after checkout, on a webhook."""
    if provider == "razorpay":
        body = {"plan_id": provider_plan_id, "total_count": RAZORPAY_TOTAL_COUNT[plan["cycle"]],
                "customer_notify": 1, "notes": {"workspace": workspace_id, "plan": plan["id"]}}
        status, raw = transport("POST", "https://api.razorpay.com/v1/subscriptions",
                                {"Authorization": f"Basic {_basic(cfg)}", "Content-Type": "application/json"},
                                json.dumps(body).encode())
        out = pg._json_or_fail(status, raw, "Razorpay")
        if not out.get("id") or not out.get("short_url"):
            raise pg.GatewayError(502, "PAYMENT_PROVIDER_ERROR", "Razorpay did not return a subscription link.")
        return {"url": str(out["short_url"]), "provider_subscription_id": str(out["id"])}
    if provider == "stripe":
        thanks = str(cfg.get("thanks_url") or "")
        if not thanks:
            raise pg.GatewayError(409, "THANKS_PAGE_NEEDED",
                                  "Add a thank-you page address in Payment setup before automatic renewal with Stripe.")
        form = [("mode", "subscription"), ("success_url", thanks), ("cancel_url", thanks),
                ("line_items[0][price]", provider_plan_id), ("line_items[0][quantity]", "1"),
                ("metadata[workspace]", workspace_id), ("subscription_data[metadata][workspace]", workspace_id)]
        status, raw = transport("POST", "https://api.stripe.com/v1/checkout/sessions",
                                {"Authorization": f"Bearer {cfg.get('secret_key', '')}",
                                 "Content-Type": "application/x-www-form-urlencoded"},
                                urllib.parse.urlencode(form).encode())
        out = pg._json_or_fail(status, raw, "Stripe")
        if not out.get("url"):
            raise pg.GatewayError(502, "PAYMENT_PROVIDER_ERROR", "Stripe did not return a subscription link.")
        return {"url": str(out["url"]), "provider_subscription_id": ""}
    raise pg.GatewayError(409, "AUTO_RENEW_UNAVAILABLE", UNAVAILABLE)


# ---------------------------------------------------------------- webhook messages

RAZORPAY_STATUS_EVENTS = (
    "subscription.activated", "subscription.pending", "subscription.halted", "subscription.paused",
    "subscription.resumed", "subscription.cancelled", "subscription.completed",
)


def message_event(provider: str, body: dict[str, Any], headers: dict[str, str]) -> dict[str, Any] | None:
    """Turn a message (already signature-checked by payment_gateways) into a subscription event.
    Returns None when the message is not about a subscription, so the one-time payment path handles it.

    kinds: "renewal" (a charge), "linked" (checkout gave us the subscription id), "status" (activated,
    pending, halted, paused, resumed, cancelled, completed, deleted, payment failed).

    A status event only records the provider's state on the workspace. Access is never granted by a
    status event: the workspace's paid-until date moves only on a paid renewal (apply_event). Event names
    are from Razorpay's subscription webhook list (checked 2026-12-07).
    """
    if provider == "razorpay":
        event = str(body.get("event") or "")
        sub = ((body.get("payload") or {}).get("subscription") or {}).get("entity") or {}
        sub_id = str(sub.get("id") or "")
        if not sub_id:
            return None
        if event == "subscription.charged":
            pay = ((body.get("payload") or {}).get("payment") or {}).get("entity") or {}
            event_id = str(headers.get("x-razorpay-event-id") or f"charged:{sub_id}:{pay.get('id', '')}")
            return {"kind": "renewal", "event_id": event_id, "sub": sub_id,
                    "paid": pay.get("status") == "captured",
                    "amount_minor": int(pay.get("amount") or 0), "currency": str(pay.get("currency") or "").upper()}
        if event in RAZORPAY_STATUS_EVENTS:
            event_id = str(headers.get("x-razorpay-event-id") or f"{event}:{sub_id}")
            return {"kind": "status", "event_id": event_id, "sub": sub_id, "status": event.split(".", 1)[1]}
        return None
    if provider == "stripe":
        event = str(body.get("type") or "")
        obj = (body.get("data") or {}).get("object") or {}
        event_id = str(body.get("id") or "")
        if event == "checkout.session.completed" and obj.get("mode") == "subscription" and obj.get("subscription"):
            return {"kind": "linked", "event_id": event_id, "sub": str(obj["subscription"]),
                    "workspace": str((obj.get("metadata") or {}).get("workspace") or "")}
        if event == "invoice.paid":
            sub_id = _stripe_invoice_subscription(obj)
            if not sub_id:
                return None
            return {"kind": "renewal", "event_id": event_id, "sub": sub_id, "paid": obj.get("status") == "paid",
                    "amount_minor": int(obj.get("amount_paid") or 0), "currency": str(obj.get("currency") or "").upper()}
        if event == "customer.subscription.deleted" and obj.get("id"):
            return {"kind": "status", "event_id": event_id, "sub": str(obj["id"]), "status": "deleted"}
        if event == "invoice.payment_failed":
            sub_id = _stripe_invoice_subscription(obj)
            if sub_id:
                return {"kind": "status", "event_id": event_id, "sub": sub_id, "status": "payment_failed"}
        return None
    return None


def _stripe_invoice_subscription(obj: dict[str, Any]) -> str:
    """The subscription id on an invoice. Newer Stripe versions nest it under parent."""
    direct = obj.get("subscription")
    if direct:
        return str(direct)
    details = ((obj.get("parent") or {}).get("subscription_details") or {})
    return str(details.get("subscription") or "")


# ---------------------------------------------------------------- applying events

def _tenant(store, tid: str) -> dict[str, Any] | None:
    return next((t for t in store.db["tenants"] if t.get("id") == tid), None)


def find_child(store, root_tid: str, provider_sub: str) -> dict[str, Any] | None:
    if not provider_sub:
        return None
    return next((t for t in store.db["tenants"]
                 if t.get("parent_agency_tenant_id") == root_tid
                 and (t.get("subscription") or {}).get("provider_subscription_id") == provider_sub), None)


def _save_workspace(store, ws: dict[str, Any], patch: dict[str, Any]) -> None:
    """Write to a workspace's own tenant record. Heals the tenant_id field first (see api._save_subaccount)."""
    wid = ws["id"]
    if ws.get("tenant_id") != wid:
        ws["tenant_id"] = wid
    if store.update("tenants", wid, wid, {**patch, "tenant_id": wid}) is None:
        raise RuntimeError("SAVE_FAILED")


def _record(store, root_tid: str, ws: dict[str, Any], ev: dict[str, Any], months: int, status: str, note: str) -> None:
    store.insert("payment_requests", root_tid, {
        "kind": RENEWAL_KIND, "reference": f"sub-{ev['event_id']}"[:80], "subaccount_id": ws["id"],
        "subaccount_name": ws.get("name", ""), "months": months, "amount_minor": int(ev.get("amount_minor") or 0),
        "currency": str(ev.get("currency") or ""), "provider_event_id": ev["event_id"],
        "paid_amount_minor": int(ev.get("amount_minor") or 0), "paid_currency": str(ev.get("currency") or ""),
        "status": status, "review_note": note[:200], "created_by": "provider",
    }, prefix="prq")


def apply_event(store, root_tid: str, ev: dict[str, Any], now: int) -> dict[str, Any]:
    """Apply one verified subscription event to the workspace it belongs to. Duplicates change nothing."""
    if ev["kind"] == "linked":
        ws = next((t for t in store.db["tenants"] if t.get("id") == ev.get("workspace")
                   and t.get("parent_agency_tenant_id") == root_tid), None)
        if ws is None:
            return {"ok": True, "outcome": "unknown_workspace"}
        sub = dict(ws.get("subscription") or {})
        sub.update({"provider_subscription_id": ev["sub"], "status": "linked"})
        _save_workspace(store, ws, {"subscription": sub})
        store.audit(root_tid, "platform", "platform.subscription.linked", ws["id"], {})
        return {"ok": True, "outcome": "linked"}

    ws = find_child(store, root_tid, ev.get("sub", ""))
    if ws is None:
        return {"ok": False, "outcome": "unknown_subscription"}
    sub = dict(ws.get("subscription") or {})

    if ev["kind"] == "status":
        sub["status"] = ev["status"]
        _save_workspace(store, ws, {"subscription": sub})
        store.audit(root_tid, "platform", "platform.subscription.status", ws["id"], {"status": ev["status"]})
        return {"ok": True, "outcome": "status", "status": ev["status"]}

    if ev["kind"] != "renewal":
        return {"ok": True, "outcome": "ignored"}
    if not ev.get("paid"):
        return {"ok": True, "outcome": "ignored"}
    dup = any(r.get("provider_event_id") == ev["event_id"] and r.get("kind") == RENEWAL_KIND
              for r in store.all("payment_requests", root_tid))
    if dup:
        return {"ok": True, "outcome": "duplicate"}

    root = _tenant(store, root_tid) or {}
    plan = next((p for p in root.get("billing_plans") or [] if p.get("id") == sub.get("plan_id")), None)
    if plan is None:
        _record(store, root_tid, ws, ev, 0, "needs_review", "The plan for this workspace no longer exists.")
        return {"ok": True, "outcome": "needs_review", "reason": "plan_missing"}
    expected = price_for(plan, (ws.get("billing_discount") or {}).get("percent", 0))
    if int(ev.get("amount_minor") or 0) != expected or ev.get("currency") != plan["currency"]:
        note = "The amount paid does not match the plan. Check the payment in your provider."
        _record(store, root_tid, ws, ev, plan["months"], "needs_review", note)
        return {"ok": True, "outcome": "needs_review", "reason": note}

    months = int(plan["months"])
    until = sc.extend_paid_until(ws, months, now)
    sub.update({"status": "active", "last_renewed_at": now})
    _save_workspace(store, ws, {"subscription": sub, "billing_paid_until": until,
                                "billing_last_payment_at": now, "billing_last_payment_months": months})
    _record(store, root_tid, ws, ev, months, "paid", "")
    store.audit(root_tid, "platform", "platform.subscription.renewed", ws["id"],
                {"months": months, "paid_until": until})
    return {"ok": True, "outcome": "applied", "paid_until": until}
