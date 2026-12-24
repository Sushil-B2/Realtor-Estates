"""POST /api/v1/agency/subaccounts/{tid}/billing (docs/01 section 11.2, docs/53 section 22).

The route itself runs for real: the Super Admin check, the plan lookup, the price after a discount, the provider
plan that is created once and stored on the plan, the subscription or the renewal link, and every refusal.
Two things are replaced, and only those two:
  * the provider network: `platform_billing.TRANSPORT` is a fake that replays canned replies and records requests;
  * the store: a small in-memory store with the same write rules as the real one (rows match on id and tenant_id).
The gateway keys are replaced by a plain dict, because sealing secrets needs the workspace key envelope.

The live server test (`tests/conftest.py`) runs in another process, so a monkeypatch cannot reach it. This file is
the in-process route test that the 1.42.4 readback asked for. It also covers the signed provider webhook for
subscriptions (`_gateway_message`), which the live suite cannot reach without changing the shared root workspace.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import threading
import time

import pytest

import app.api as api
import app.platform_billing as pb

ROOT = "tnt_root"
KID = "tnt_kid"
SUPER = {"id": "usr_super", "tenant_id": ROOT, "email": "super@example.test", "role": "owner"}
PLAN = {"id": "pln_1", "name": "Pro", "cycle": "monthly", "amount_minor": 99900, "currency": "INR",
        "months": 1, "provider_plan_ids": {}}
RZ_CFG = {"key_id": "rzp_test_key", "key_secret": "rzp_test_secret", "webhook_secret": "whsec_test"}


class FakeTransport:
    """Replays the given replies in order and records every request. Running out of replies is a failure."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls = []

    def __call__(self, method, url, headers, data):
        self.calls.append((method, url, headers, data))
        if not self.replies:
            raise AssertionError(f"unexpected provider call: {method} {url}")
        return self.replies.pop(0)


class FakeStore:
    def __init__(self, rows):
        self.db = {k: [dict(r) for r in v] for k, v in rows.items()}
        self.lock = threading.RLock()

    def get(self, coll, tid, rid):
        row = next((r for r in self.db.get(coll, []) if r.get("id") == rid and r.get("tenant_id") == tid), None)
        return dict(row) if row else None

    def update(self, coll, tid, rid, patch):
        with self.lock:
            for row in self.db.get(coll, []):
                if row.get("id") == rid and row.get("tenant_id") == tid:
                    row.update(patch)
                    return dict(row)
        return None

    def insert(self, coll, tid, doc, prefix=None):
        row = {"id": f"{prefix or 'row'}_{len(self.db.get(coll, [])) + 1}", **doc, "tenant_id": tid}
        self.db.setdefault(coll, []).append(row)
        return dict(row)

    def all(self, coll, tid):
        return [dict(r) for r in self.db.get(coll, []) if r.get("tenant_id") == tid]

    def audit(self, *args, **kwargs):
        self.db.setdefault("audit", []).append(args)


class Ctx:
    def __init__(self, store, *, user=SUPER, params=None, body=None):
        self.store = store
        self.user = user
        self.tid = ROOT
        self.params = params or {"tid": KID}
        self.body = body or {}
        self.headers = {"host": "app.example.test"}
        self.raw = b""
        self.tenant = store.get("tenants", ROOT, ROOT)
        self.audited = []

    def audit(self, action, target="", meta=None):
        self.audited.append(action)

    def can(self, action):
        return True


def _store(*, provider="razorpay", plan=None, discount=None, child_extra=None):
    root = {"id": ROOT, "tenant_id": ROOT, "name": "Root", "super_admin_user_id": SUPER["id"],
            "billing_plans": [dict(plan or PLAN)],
            "payment_gateway": {"provider": provider, "values": {}, "secrets": {}} if provider else {}}
    child = {"id": KID, "tenant_id": KID, "name": "Kid Schools", "parent_agency_tenant_id": ROOT,
             **({"billing_discount": {"percent": discount, "reason": "pilot partner"}} if discount else {}),
             **(child_extra or {})}
    return FakeStore({"tenants": [root, child], "payment_requests": []})


@pytest.fixture()
def wired(monkeypatch):
    """The gateway keys come from a plain dict, and the provider network is a fake the test sets up."""
    monkeypatch.setattr(api, "_gateway_cfg", lambda tid, gw: dict(RZ_CFG))

    def use(*replies):
        transport = FakeTransport(*replies)
        monkeypatch.setattr(pb, "TRANSPORT", transport)
        return transport
    return use


PLAN_OK = (200, b'{"id":"plan_9"}')
SUB_OK = (200, b'{"id":"sub_1","short_url":"https://rzp.io/i/abc"}')
LINK_OK = (200, b'{"short_url":"https://rzp.io/l/1","id":"plink_1"}')


def _root_plan(store):
    return store.get("tenants", ROOT, ROOT)["billing_plans"][0]


def test_mandate_creates_the_provider_plan_once_and_starts_the_subscription(wired):
    store = _store()
    transport = wired(PLAN_OK, SUB_OK)
    out = api.agency_billing_start(Ctx(store, body={"mode": "mandate", "plan_id": "pln_1"}))
    assert out == {"ok": True, "mode": "mandate", "url": "https://rzp.io/i/abc"}
    assert [c[1] for c in transport.calls] == ["https://api.razorpay.com/v1/plans",
                                               "https://api.razorpay.com/v1/subscriptions"]
    plan_body = json.loads(transport.calls[0][3])
    assert plan_body["item"]["amount"] == 99900 and plan_body["item"]["currency"] == "INR"
    # the provider plan id is stored under its own price key, so a later price change gets a new one
    assert _root_plan(store)["provider_plan_ids"] == {"razorpay:99900": "plan_9"}
    sub = store.get("tenants", KID, KID)["subscription"]
    assert sub["mode"] == "mandate" and sub["status"] == "awaiting_approval"
    assert sub["provider_subscription_id"] == "sub_1" and sub["plan_id"] == "pln_1"
    assert json.loads(transport.calls[1][3])["notes"]["workspace"] == KID
    assert json.loads(transport.calls[1][3])["plan_id"] == "plan_9"   # the subscription uses the stored provider plan


def test_a_second_start_reuses_the_stored_provider_plan(wired):
    store = _store()
    root = store.get("tenants", ROOT, ROOT)
    root["billing_plans"][0]["provider_plan_ids"] = {"razorpay:99900": "plan_9"}
    store.update("tenants", ROOT, ROOT, {"billing_plans": root["billing_plans"]})
    transport = wired(SUB_OK)
    api.agency_billing_start(Ctx(store, body={"mode": "mandate", "plan_id": "pln_1"}))
    assert [c[1] for c in transport.calls] == ["https://api.razorpay.com/v1/subscriptions"]
    assert json.loads(transport.calls[0][3])["plan_id"] == "plan_9"


def test_a_discount_changes_the_price_and_the_plan_key(wired):
    store = _store(discount=10)
    transport = wired(PLAN_OK, SUB_OK)
    api.agency_billing_start(Ctx(store, body={"mode": "mandate", "plan_id": "pln_1"}))
    assert json.loads(transport.calls[0][3])["item"]["amount"] == 89910   # 999 less 10 %, half up
    assert _root_plan(store)["provider_plan_ids"] == {"razorpay:89910": "plan_9"}


def test_a_provider_failure_is_reported_and_stores_no_plan_id(wired):
    store = _store()
    wired((500, b'{"error":{"description":"Down for maintenance"}}'))
    with pytest.raises(api.ApiError) as err:
        api.agency_billing_start(Ctx(store, body={"mode": "mandate", "plan_id": "pln_1"}))
    assert err.value.status >= 400
    assert _root_plan(store)["provider_plan_ids"] == {}
    assert "subscription" not in store.get("tenants", KID, KID)


def test_link_mode_records_one_pending_payment_request(wired):
    store = _store()
    wired(LINK_OK)
    out = api.agency_billing_start(Ctx(store, body={"mode": "link", "plan_id": "pln_1"}))
    assert out["ok"] and out["mode"] == "link" and out["url"] == "https://rzp.io/l/1"
    [req] = store.all("payment_requests", ROOT)
    assert req["status"] == "pending" and req["amount_minor"] == 99900 and req["subaccount_id"] == KID
    assert req["provider"] == "razorpay" and req["months"] == 1
    assert store.get("tenants", KID, KID)["subscription"]["mode"] == "link"


@pytest.mark.parametrize("case", ["bad_mode", "unknown_plan", "no_gateway", "phonepe_mandate",
                                  "not_super_admin", "not_a_sub_account"])
def test_each_refusal_is_clear_and_moves_nothing(wired, case):
    store = _store(provider=None if case == "no_gateway" else
                   ("phonepe" if case == "phonepe_mandate" else "razorpay"))
    transport = wired()   # no replies: any provider call would fail the test
    body = {"mode": "mandate", "plan_id": "pln_1"}
    kwargs = {}
    if case == "bad_mode":
        body = {"mode": "cash", "plan_id": "pln_1"}
    elif case == "unknown_plan":
        body = {"mode": "mandate", "plan_id": "pln_nope"}
    elif case == "not_super_admin":
        kwargs["user"] = {"id": "usr_owner", "tenant_id": ROOT, "email": "owner@example.test", "role": "owner"}
    elif case == "not_a_sub_account":
        kwargs["params"] = {"tid": "tnt_other"}
    expected = {"bad_mode": (422, "VALIDATION_FAILED"), "unknown_plan": (422, "VALIDATION_FAILED"),
                "no_gateway": (409, "GATEWAY_NOT_SET"), "phonepe_mandate": (409, "AUTO_RENEW_UNAVAILABLE"),
                "not_super_admin": (403, "SUPER_ADMIN_REQUIRED"), "not_a_sub_account": (404, "NOT_FOUND")}[case]
    with pytest.raises(api.ApiError) as err:
        api.agency_billing_start(Ctx(store, body=body, **kwargs))
    assert (err.value.status, err.value.code) == expected
    assert transport.calls == []
    assert store.all("payment_requests", ROOT) == []
    assert "subscription" not in store.get("tenants", KID, KID)


# ============================================================ signed provider webhook (subscriptions)

def _signed(body: dict, event_id: str, secret: str = RZ_CFG["webhook_secret"]):
    raw = json.dumps(body).encode()
    sig = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    return raw, {"x-razorpay-signature": sig, "x-razorpay-event-id": event_id}


def _charge(sub="sub_1", amount=99900, currency="INR", status="captured"):
    return {"event": "subscription.charged",
            "payload": {"subscription": {"entity": {"id": sub}},
                        "payment": {"entity": {"id": "pay_1", "status": status, "amount": amount, "currency": currency}}}}


def _linked_store():
    store = _store()
    child = store.db["tenants"][1]
    child["subscription"] = {"mode": "mandate", "plan_id": "pln_1", "status": "awaiting_approval",
                             "provider_subscription_id": "sub_1"}
    return store


def _deliver(store, body, event_id, *, secret=RZ_CFG["webhook_secret"]):
    raw, headers = _signed(body, event_id, secret)
    ctx = Ctx(store, user=None)
    ctx.raw, ctx.headers, ctx.tid = raw, headers, ROOT
    root = store.get("tenants", ROOT, ROOT)
    return api._gateway_message(ctx, ROOT, root["payment_gateway"])


@pytest.fixture()
def webhook(monkeypatch):
    monkeypatch.setattr(api, "_gateway_cfg", lambda tid, gw: dict(RZ_CFG))
    monkeypatch.setattr(pb, "TRANSPORT", FakeTransport())   # a webhook makes no provider call


def test_a_signed_renewal_extends_the_paid_period_once(webhook):
    store = _linked_store()
    out = _deliver(store, _charge(), "evt_1")
    assert out["outcome"] == "applied"
    child = store.db["tenants"][1]
    assert child["billing_paid_until"] > int(time.time())
    assert child["subscription"]["status"] == "active"
    paid = child["billing_paid_until"]
    again = _deliver(store, _charge(), "evt_1")                  # the provider retries the same event
    assert again["outcome"] == "duplicate"
    assert store.db["tenants"][1]["billing_paid_until"] == paid


def test_a_message_with_a_bad_signature_is_refused_and_changes_nothing(webhook):
    store = _linked_store()
    before = dict(store.db["tenants"][1])
    with pytest.raises(api.ApiError) as err:
        _deliver(store, _charge(), "evt_bad", secret="not-the-secret")
    assert err.value.status == 401 and err.value.code == "INVALID_SIGNATURE"
    assert store.db["tenants"][1].get("billing_paid_until") == before.get("billing_paid_until")


def test_a_charge_at_the_wrong_amount_goes_to_review_and_adds_no_time(webhook):
    store = _linked_store()
    out = _deliver(store, _charge(amount=100), "evt_low")
    assert out["outcome"] == "needs_review"
    assert "billing_paid_until" not in store.db["tenants"][1]


def test_a_halt_for_a_subscription_nobody_linked_asks_for_a_retry(webhook):
    store = _linked_store()
    halted = {"event": "subscription.halted", "payload": {"subscription": {"entity": {"id": "sub_unknown"}}}}
    with pytest.raises(api.ApiError) as err:
        _deliver(store, halted, "evt_h")
    assert err.value.status == 409 and err.value.code == "SUBSCRIPTION_NOT_LINKED_YET"


def test_an_activation_is_recorded_and_moves_no_paid_date(webhook):
    store = _linked_store()
    activated = {"event": "subscription.activated", "payload": {"subscription": {"entity": {"id": "sub_1"}}}}
    out = _deliver(store, activated, "evt_act")
    assert out == {"ok": True, "outcome": "status", "status": "activated"}
    child = store.db["tenants"][1]
    assert child["subscription"]["status"] == "activated"
    assert "billing_paid_until" not in child
