"""Payment gateways the owner chooses (version 1.41.11, docs/53 section 20).

The owner picks one provider for their business and enters its keys in the app. Nothing here is
tied to one provider: each provider is a small adapter with the same three jobs.

  1. `checkout`        create a payment page for one request and return its address
  2. `verify_webhook`  check the provider's signature over the exact bytes it sent
  3. `normalize`       turn that message into one shape: reference, paid?, amount, currency, event id

Card, UPI, net banking and wallet payments happen on the provider's own payment page, the same
way they do on a shop website. Card numbers never reach this CRM.

Providers in this build: Razorpay, Stripe, PhonePe (UPI and cards through its payment page), and
"Another provider", which takes any payment link plus a signed webhook. PayU needs a
browser page that the CRM does not serve yet; they are the next step (docs/53 section 20).

Pure functions. HTTP goes through a `transport` argument so tests run without a network.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Callable

GRACE_SECONDS = 300          # Stripe's own tolerance for old signatures
HTTP_TIMEOUT = 15
ALLOWED_CURRENCIES = ("INR", "USD", "EUR", "GBP")
REFERENCE_RE = re.compile(r"^rq[0-9a-f]{12}$")


class GatewayError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


def _field(key: str, label: str, *, secret: bool = False, hint: str = "", required: bool = True,
           choices: tuple[str, ...] = ()) -> dict[str, Any]:
    return {"key": key, "label": label, "secret": secret, "hint": hint, "required": required,
            "choices": list(choices)}


# Plain-language catalogue. Steps are written for a reader at about the 8th-grade level.
PROVIDERS: dict[str, dict[str, Any]] = {
    "razorpay": {
        "label": "Razorpay",
        "pays": "Visa, Mastercard, American Express, RuPay cards, UPI, net banking and wallets",
        "country": "India",
        "fields": [
            _field("key_id", "Key ID", hint="Starts with rzp_test_ or rzp_live_."),
            _field("key_secret", "Key secret", secret=True, hint="Shown only once, when the key is made."),
            _field("webhook_secret", "Webhook secret", secret=True,
                   hint="A password you make up. Use the same one in Razorpay."),
        ],
        "steps": [
            "Sign in to the Razorpay dashboard.",
            "Open Account & Settings, then API Keys.",
            "Press Generate Key. Copy the Key ID and the Key secret into this page. The secret is shown only once.",
            "Open Webhooks, then Add New Webhook.",
            "Paste the Webhook address from this page into the Webhook URL box.",
            "Type a secret: any password you choose. Type the same password in the Webhook secret box here.",
            "Tick the event payment_link.paid, then save in Razorpay.",
            "Press Save on this page.",
        ],
    },
    "stripe": {
        "label": "Stripe",
        "pays": "Visa, Mastercard, American Express and other cards, plus wallets where Stripe offers them",
        "country": "Worldwide",
        "fields": [
            _field("secret_key", "Secret key", secret=True, hint="Starts with sk_test_ or sk_live_."),
            _field("webhook_secret", "Webhook signing secret", secret=True, hint="Starts with whsec_."),
            _field("thanks_url", "Page to show after payment", hint="A web address on your site. Required for Stripe."),
        ],
        "steps": [
            "Sign in to the Stripe dashboard.",
            "Open Developers, then API keys.",
            "Copy the Secret key (it starts with sk_). Paste it into Secret key here. Use a test key first.",
            "Open Developers, then Webhooks, then Add endpoint.",
            "Paste the Webhook address from this page into Endpoint URL.",
            "Choose the event checkout.session.completed, then add the endpoint.",
            "Open the endpoint, press Reveal next to Signing secret, and paste it into Webhook signing secret here.",
            "Type a page address on your website for after payment, then press Save on this page.",
        ],
    },
    "phonepe": {
        "label": "PhonePe",
        "pays": "UPI (any UPI app), and cards on PhonePe's payment page",
        "country": "India",
        "fields": [
            _field("merchant_id", "Merchant ID", hint="From your PhonePe Business account."),
            _field("salt_key", "Salt key", secret=True, hint="The secret key from your PhonePe Business account."),
            _field("salt_index", "Salt index", hint="A number, usually 1."),
            _field("environment", "Test or live", choices=("test", "live"), hint="Use test first."),
        ],
        "steps": [
            "Sign in to your PhonePe Business account.",
            "Find the section with your API keys. It may be called Developer or Integration.",
            "Copy the Merchant ID, the Salt key and the Salt index into this page.",
            "Choose test first. Switch to live when a test payment works.",
            "Paste the Webhook address from this page as the callback address in PhonePe.",
            "Press Save on this page.",
        ],
    },
    "custom": {
        "label": "Another provider",
        "pays": "Whatever your provider offers on its payment link",
        "country": "Any",
        "fields": [
            _field("payment_link", "Payment link", hint="The web address your provider gives you for paying."),
            _field("webhook_secret", "Webhook secret", secret=True,
                   hint="A password you agree with your provider. It signs each message."),
            _field("thanks_url", "Page to show after payment", required=False,
                   hint="Optional. A web address on your site."),
        ],
        "steps": [
            "Ask your payment provider how to send a notice when a payment is paid.",
            "Give them the Webhook address from this page.",
            "Agree a secret password with them. Type it in the Webhook secret box here.",
            "Ask them to sign each notice with that password, in a header named X-Payment-Signature.",
            "Paste your payment link into Payment link here, then press Save.",
        ],
    },
}


def catalogue() -> list[dict[str, Any]]:
    """What the settings screen shows. No secret values, ever."""
    out = []
    for pid, meta in PROVIDERS.items():
        out.append({"id": pid, "label": meta["label"], "pays": meta["pays"], "country": meta["country"],
                    "fields": meta["fields"], "steps": meta["steps"]})
    return out


def secret_keys(provider: str) -> list[str]:
    meta = PROVIDERS.get(provider)
    return [f["key"] for f in meta["fields"] if f["secret"]] if meta else []


def validate_settings(provider: str, values: dict[str, Any],
                      keep: frozenset[str] = frozenset()) -> tuple[dict[str, str], list[str]]:
    """Clean the form values. Returns (clean values, list of problems in plain words).

    `keep` names secret fields that already have a saved value; a blank box for them is fine.
    """
    if provider not in PROVIDERS:
        return {}, ["Choose a payment provider from the list."]
    clean: dict[str, str] = {}
    problems: list[str] = []
    for f in PROVIDERS[provider]["fields"]:
        raw = str(values.get(f["key"]) or "").strip()
        if len(raw) > 500:
            problems.append(f"{f['label']} is too long.")
            continue
        if not raw:
            if f["required"] and f["key"] not in keep:
                problems.append(f"Type {f['label'].lower()}.")
            continue
        if f["choices"] and raw not in f["choices"]:
            problems.append(f"{f['label']} must be one of: {', '.join(f['choices'])}.")
            continue
        clean[f["key"]] = raw
    if provider == "stripe":
        url = clean.get("thanks_url", "")
        if not url.startswith("https://"):
            problems.append("The page after payment must start with https://")
    if provider == "custom" and clean.get("payment_link") and not clean["payment_link"].startswith("https://"):
        problems.append("The payment link must start with https://")
    if provider == "custom" and clean.get("thanks_url") and not clean["thanks_url"].startswith("https://"):
        problems.append("The page after payment must start with https://")
    if provider == "razorpay" and clean.get("key_id") and not clean["key_id"].startswith("rzp_"):
        problems.append("The Key ID should start with rzp_. Check that you copied it from Razorpay.")
    if provider == "stripe" and clean.get("secret_key") and not clean["secret_key"].startswith("sk_"):
        problems.append("The Secret key should start with sk_. Check that you copied it from Stripe.")
    return clean, problems


def to_minor(amount: str | int | float, currency: str) -> int:
    """Major units (for example 1500.50 rupees) to minor units (paise, cents)."""
    if currency not in ALLOWED_CURRENCIES:
        raise GatewayError(422, "VALIDATION_FAILED", "Choose a currency: INR, USD, EUR or GBP.")
    try:
        value = Decimal(str(amount).strip())
    except Exception:
        raise GatewayError(422, "VALIDATION_FAILED", "Type the amount as a number, for example 1500.")
    if value <= 0 or value > Decimal("10000000"):
        raise GatewayError(422, "VALIDATION_FAILED", "The amount must be more than 0 and no more than 10,000,000.")
    return int((value * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def new_reference() -> str:
    """Alphanumeric, short, unique enough for one business. Providers accept it in their fields."""
    import secrets
    return "rq" + secrets.token_hex(6)


# ---------------------------------------------------------------- HTTP

Transport = Callable[[str, str, dict[str, str], bytes], tuple[int, bytes]]


def default_transport(method: str, url: str, headers: dict[str, str], data: bytes) -> tuple[int, bytes]:
    req = urllib.request.Request(url, data=data or None, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()
    except Exception as exc:  # network down, DNS, timeout
        raise GatewayError(502, "PAYMENT_PROVIDER_UNREACHABLE",
                           f"The payment provider could not be reached ({type(exc).__name__}).")


def _json_or_fail(status: int, body: bytes, what: str) -> dict[str, Any]:
    try:
        parsed = json.loads(body or b"{}")
    except Exception:
        parsed = {}
    if status >= 400 or not isinstance(parsed, dict):
        detail = ""
        if isinstance(parsed, dict):
            err = parsed.get("error")
            detail = (err.get("description") or err.get("message") or "") if isinstance(err, dict) else str(err or "")
        raise GatewayError(502, "PAYMENT_PROVIDER_ERROR",
                           f"{what} said no (HTTP {status}). {detail[:160]}".strip())
    return parsed


# ---------------------------------------------------------------- checkout

def checkout(provider: str, cfg: dict[str, str], *, reference: str, amount_minor: int, currency: str,
             description: str, webhook_url: str, transport: Transport = default_transport) -> dict[str, str]:
    """Create one payment page. Returns {"url": ..., "provider_ref": ...}."""
    if not REFERENCE_RE.match(reference):
        raise GatewayError(500, "INTERNAL", "Bad payment reference.")
    desc = (description or "Subscription payment")[:200]
    thanks = cfg.get("thanks_url", "")
    if provider == "razorpay":
        auth = base64.b64encode(f"{cfg['key_id']}:{cfg['key_secret']}".encode()).decode()
        body: dict[str, Any] = {
            "amount": amount_minor, "currency": currency, "description": desc,
            "reference_id": reference, "notes": {"reference": reference},
            "accept_partial": False, "reminder_enable": False,
        }
        if thanks:
            body.update({"callback_url": thanks, "callback_method": "get"})
        status, raw = transport("POST", "https://api.razorpay.com/v1/payment_links",
                                {"Authorization": f"Basic {auth}", "Content-Type": "application/json"},
                                json.dumps(body).encode())
        out = _json_or_fail(status, raw, "Razorpay")
        if not out.get("short_url"):
            raise GatewayError(502, "PAYMENT_PROVIDER_ERROR", "Razorpay did not return a payment address.")
        return {"url": str(out["short_url"]), "provider_ref": str(out.get("id") or "")}

    if provider == "stripe":
        form = [
            ("mode", "payment"), ("success_url", thanks), ("cancel_url", thanks),
            ("client_reference_id", reference), ("metadata[reference]", reference),
            ("line_items[0][quantity]", "1"),
            ("line_items[0][price_data][currency]", currency.lower()),
            ("line_items[0][price_data][unit_amount]", str(amount_minor)),
            ("line_items[0][price_data][product_data][name]", desc),
        ]
        status, raw = transport("POST", "https://api.stripe.com/v1/checkout/sessions",
                                {"Authorization": f"Bearer {cfg['secret_key']}",
                                 "Content-Type": "application/x-www-form-urlencoded"},
                                urllib.parse.urlencode(form).encode())
        out = _json_or_fail(status, raw, "Stripe")
        if not out.get("url"):
            raise GatewayError(502, "PAYMENT_PROVIDER_ERROR", "Stripe did not return a payment address.")
        return {"url": str(out["url"]), "provider_ref": str(out.get("id") or "")}

    if provider == "phonepe":
        base = ("https://api.phonepe.com/apis/hermes" if cfg.get("environment") == "live"
                else "https://api-preprod.phonepe.com/apis/pg-sandbox")
        payload = {
            "merchantId": cfg["merchant_id"], "merchantTransactionId": reference,
            "merchantUserId": "MU" + reference[2:14], "amount": amount_minor,
            "redirectUrl": thanks or webhook_url, "redirectMode": "REDIRECT",
            "callbackUrl": webhook_url, "paymentInstrument": {"type": "PAY_PAGE"},
        }
        encoded = base64.b64encode(json.dumps(payload, separators=(",", ":")).encode()).decode()
        verify = hashlib.sha256((encoded + "/pg/v1/pay" + cfg["salt_key"]).encode()).hexdigest()
        verify = f"{verify}###{cfg['salt_index']}"
        status, raw = transport("POST", base + "/pg/v1/pay",
                                {"Content-Type": "application/json", "accept": "application/json",
                                 "X-VERIFY": verify},
                                json.dumps({"request": encoded}).encode())
        out = _json_or_fail(status, raw, "PhonePe")
        url = (((out.get("data") or {}).get("instrumentResponse") or {}).get("redirectInfo") or {}).get("url")
        if not out.get("success") or not url:
            raise GatewayError(502, "PAYMENT_PROVIDER_ERROR", "PhonePe did not return a payment address.")
        return {"url": str(url), "provider_ref": reference}

    if provider == "custom":
        link = cfg.get("payment_link", "")
        if not link.startswith("https://"):
            raise GatewayError(409, "GATEWAY_NOT_SET", "The payment link in Payment setup is missing or wrong.")
        sep = "&" if "?" in link else "?"
        return {"url": link + sep + urllib.parse.urlencode({"reference": reference}), "provider_ref": reference}

    raise GatewayError(409, "GATEWAY_NOT_SET", "Choose a payment provider first.")


# ---------------------------------------------------------------- webhooks

def _hmac_hex(secret: str, data: bytes) -> str:
    return hmac.new(secret.encode(), data, hashlib.sha256).hexdigest()


def _bad_signature() -> GatewayError:
    return GatewayError(401, "INVALID_SIGNATURE", "The signature does not match. The message was not accepted.")


def verify_and_normalize(provider: str, cfg: dict[str, str], headers: dict[str, str], raw: bytes,
                         *, now: int | None = None, transport: Transport = default_transport) -> dict[str, Any]:
    """Check the signature, then return {event_id, reference, paid, amount_minor, currency, provider_ref}.

    `paid` is False for messages that are not a completed payment (they are acknowledged and ignored).
    Raises GatewayError(401) when the signature does not verify.
    """
    now = int(time.time()) if now is None else now
    if not raw:
        raise GatewayError(400, "EMPTY_BODY", "The message body is empty.")
    # PhonePe signs with its salt key; every other provider signs with the webhook secret.
    secret = cfg.get("salt_key" if provider == "phonepe" else "webhook_secret", "")
    if not secret:
        raise GatewayError(401, "INVALID_SIGNATURE", "Payment webhooks are not set up for this business.")

    if provider == "razorpay":
        sig = (headers.get("x-razorpay-signature") or "").strip()
        if not hmac.compare_digest(_hmac_hex(secret, raw), sig):
            raise _bad_signature()
        body = _parse(raw)
        event = str(body.get("event") or "")
        if event != "payment_link.paid":
            return _ignored(str(headers.get("x-razorpay-event-id") or body.get("event_id") or ""))
        link = ((body.get("payload") or {}).get("payment_link") or {}).get("entity") or {}
        return {"event_id": str(headers.get("x-razorpay-event-id") or f"{event}:{link.get('id', '')}"),
                "reference": str(link.get("reference_id") or ""),
                "paid": link.get("status") == "paid",
                "amount_minor": int(link.get("amount_paid") or link.get("amount") or 0),
                "currency": str(link.get("currency") or ""), "provider_ref": str(link.get("id") or "")}

    if provider == "stripe":
        header = headers.get("stripe-signature") or ""
        parts = dict(p.split("=", 1) for p in header.split(",") if "=" in p)
        stamp = parts.get("t", "")
        signatures = [v for k, v in (p.split("=", 1) for p in header.split(",") if "=" in p) if k == "v1"]
        if not stamp.isdigit() or not signatures:
            raise _bad_signature()
        expected = _hmac_hex(secret, stamp.encode() + b"." + raw)
        if not any(hmac.compare_digest(expected, s) for s in signatures):
            raise _bad_signature()
        if abs(now - int(stamp)) > GRACE_SECONDS:
            raise GatewayError(401, "INVALID_SIGNATURE", "The message is too old. Check the clock or send it again.")
        body = _parse(raw)
        event = str(body.get("type") or "")
        obj = (body.get("data") or {}).get("object") or {}
        if event not in ("checkout.session.completed", "checkout.session.async_payment_succeeded"):
            return _ignored(str(body.get("id") or ""))
        return {"event_id": str(body.get("id") or ""),
                "reference": str(obj.get("client_reference_id") or (obj.get("metadata") or {}).get("reference") or ""),
                "paid": obj.get("payment_status") == "paid",
                "amount_minor": int(obj.get("amount_total") or 0),
                "currency": str(obj.get("currency") or "").upper(), "provider_ref": str(obj.get("id") or "")}

    if provider == "phonepe":
        body = _parse(raw)
        encoded = str(body.get("response") or "")
        if not encoded:
            raise _bad_signature()
        salt_index = str(cfg.get("salt_index") or "")
        expected = hashlib.sha256((encoded + cfg.get("salt_key", "")).encode()).hexdigest() + "###" + salt_index
        if not hmac.compare_digest(expected, str(headers.get("x-verify") or "")):
            raise _bad_signature()
        try:
            inner = json.loads(base64.b64decode(encoded))
        except Exception:
            raise GatewayError(400, "MALFORMED_JSON", "The message content could not be read.")
        data = inner.get("data") or {}
        done = bool(inner.get("success")) and inner.get("code") == "PAYMENT_SUCCESS" and data.get("state") == "COMPLETED"
        return {"event_id": str(data.get("transactionId") or data.get("merchantTransactionId") or ""),
                "reference": str(data.get("merchantTransactionId") or ""), "paid": done,
                "amount_minor": int(data.get("amount") or 0), "currency": "INR",
                "provider_ref": str(data.get("transactionId") or "")}

    if provider == "custom":
        sig = (headers.get("x-payment-signature") or "").strip().lower().replace("sha256=", "")
        if not hmac.compare_digest(_hmac_hex(secret, raw), sig):
            raise _bad_signature()
        body = _parse(raw)
        return {"event_id": str(body.get("event_id") or ""), "reference": str(body.get("reference") or ""),
                "paid": str(body.get("status") or "").lower() == "paid",
                "amount_minor": int(body.get("amount_minor") or 0),
                "currency": str(body.get("currency") or "").upper(), "provider_ref": str(body.get("provider_ref") or "")}

    raise GatewayError(409, "GATEWAY_NOT_SET", "No payment provider is set up.")


def _parse(raw: bytes) -> dict[str, Any]:
    try:
        body = json.loads(raw)
    except Exception:
        raise GatewayError(400, "MALFORMED_JSON", "The message is not valid JSON.")
    if not isinstance(body, dict):
        raise GatewayError(400, "VALIDATION_FAILED", "The message must be a JSON object.")
    return body


def _ignored(event_id: str) -> dict[str, Any]:
    return {"event_id": event_id, "reference": "", "paid": False, "amount_minor": 0,
            "currency": "", "provider_ref": ""}
