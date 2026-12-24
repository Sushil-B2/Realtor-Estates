"""Several payment providers per business, and the menu a customer sees (1.42.2, docs/53 section 23).

Part A (in-process): which providers are connected, one link per provider, a provider that fails is
listed as skipped, and a customer's payment is recorded without moving any workspace's paid-until date.
A fake transport stands in for every provider.
Part B (live server): the setup routes for a second provider, the refusals, and a provider's own
webhook address.
"""
from __future__ import annotations

import json
import types

import pytest

import app.api as api
import app.payment_gateways as pg
import app.platform_billing as pb
from conftest import Session, step_up_headers
from test_platform_billing import FakeStore, NOW
from test_subaccount_control import _provision

TID = "tenant_menu"
CHILD_PW = "Child@Pass12345"


class Routes:
    """A fake transport that answers by URL. Each entry maps a URL fragment to (status, body)."""

    def __init__(self, routes):
        self.routes = routes
        self.calls = []

    def __call__(self, method, url, headers, data):
        self.calls.append((method, url))
        for fragment, reply in self.routes:
            if fragment in url:
                if isinstance(reply, Exception):
                    raise reply
                return reply
        raise AssertionError(f"unexpected call to {url}")


def _gw(provider, values, secrets):
    sealed = {k: api.sec.seal(v, aad=api._gw_aad(TID, k)) for k, v in secrets.items()}
    return {"provider": provider, "values": values, "secrets": sealed, "updated_at": 1, "updated_by": "t"}


RZ = _gw("razorpay", {"key_id": "rzp_test_abc"}, {"key_secret": "rz-secret", "webhook_secret": "rz-hook"})
CU = _gw("custom", {"payment_link": "https://pay.example.com/menu", "thanks_url": "https://example.com/thanks"},
         {"webhook_secret": "cu-hook"})


def test_the_main_provider_comes_first_and_a_duplicate_is_not_listed_twice():
    tenant = {"payment_gateway": RZ, "payment_methods": [CU, {**RZ}]}
    got = api._connected_methods(tenant)
    assert [(p, primary) for p, _, primary in got] == [("razorpay", True), ("custom", False)]
    assert api._connected_methods({}) == []


def test_each_provider_gets_its_own_link_and_its_own_message_address(monkeypatch):
    t = Routes([
        ("api.razorpay.com/v1/payment_links", (200, b'{"short_url":"https://rzp.io/l/1","id":"plink_1"}')),
    ])
    monkeypatch.setattr(pb, "TRANSPORT", t)
    options, skipped = api._pay_options(TID, api._connected_methods({"payment_gateway": RZ, "payment_methods": [CU]}),
                                        reference="rq0123456789ab", amount_minor=99900, currency="INR",
                                        description="Pro plan", base_url="https://app.example/api/v1/webhooks/payment-gateway/" + TID)
    assert skipped == []
    assert [o["provider"] for o in options] == ["razorpay", "custom"]
    assert options[0]["label"] == "Razorpay"
    assert options[1]["url"] == "https://pay.example.com/menu?reference=rq0123456789ab"


def test_a_provider_that_fails_is_listed_as_skipped_and_the_rest_still_work(monkeypatch):
    t = Routes([
        ("api.razorpay.com/v1/payment_links", (500, b'{"error":{"description":"Try later"}}')),
    ])
    monkeypatch.setattr(pb, "TRANSPORT", t)
    options, skipped = api._pay_options(TID, api._connected_methods({"payment_gateway": RZ, "payment_methods": [CU]}),
                                        reference="rq0123456789ab", amount_minor=100, currency="INR",
                                        description="x", base_url="https://app.example/h/" + TID)
    assert [o["provider"] for o in options] == ["custom"]
    assert skipped and skipped[0]["provider"] == "razorpay" and "Try later" in skipped[0]["reason"]


def test_when_every_provider_fails_the_customer_gets_a_plain_error(monkeypatch):
    monkeypatch.setattr(pb, "TRANSPORT", Routes([("api.razorpay.com", (500, b'{"error":{"description":"Down"}}'))]))
    with pytest.raises(api.ApiError) as exc:
        api._pay_options(TID, api._connected_methods({"payment_gateway": RZ}), reference="rq0123456789ab",
                         amount_minor=100, currency="INR", description="x", base_url="https://app.example/h/" + TID)
    assert exc.value.code == "PAYMENT_PROVIDER_ERROR" and "Down" in exc.value.message


def test_a_customer_payment_is_recorded_once_and_moves_no_paid_until_date():
    st = FakeStore()
    st.db["payment_requests"].append({"id": "prq1", "tenant_id": "root", "reference": "rq0123456789ab",
                                      "kind": "customer_payment", "subaccount_id": "", "status": "pending",
                                      "amount_minor": 99900, "currency": "INR", "months": 0})
    ctx = types.SimpleNamespace(store=st)
    ev = {"event_id": "pay_1", "reference": "rq0123456789ab", "paid": True, "amount_minor": 99900, "currency": "INR"}
    assert api._apply_gateway_payment(ctx, "root", ev)["outcome"] == "applied"
    row = st.db["payment_requests"][0]
    assert row["status"] == "paid" and row["paid_until"] == 0
    assert api._apply_gateway_payment(ctx, "root", ev)["outcome"] == "duplicate"


def test_a_customer_payment_with_the_wrong_amount_goes_to_review():
    st = FakeStore()
    st.db["payment_requests"].append({"id": "prq2", "tenant_id": "root", "reference": "rq0123456789ac",
                                      "kind": "customer_payment", "subaccount_id": "", "status": "pending",
                                      "amount_minor": 99900, "currency": "INR", "months": 0})
    ctx = types.SimpleNamespace(store=st)
    ev = {"event_id": "pay_2", "reference": "rq0123456789ac", "paid": True, "amount_minor": 100, "currency": "INR"}
    out = api._apply_gateway_payment(ctx, "root", ev)
    assert out["outcome"] == "needs_review" and st.db["payment_requests"][0]["status"] == "needs_review"


# ---- Part B: live server

@pytest.fixture()
def child(owner):
    tid, name, email = _provision(owner)
    session = Session()
    session.login(email, CHILD_PW)
    return tid, session


def test_a_second_provider_is_added_listed_and_removed(child):
    tid, s = child
    status, body, _ = s.call("PUT", "/api/v1/payment-methods/custom",
                             {"values": {"payment_link": "https://pay.example.com/t", "webhook_secret": "cu-hook-9",
                                         "thanks_url": "https://example.com/t"}},
                             headers=step_up_headers(s, "payment_gateway", "custom", password=CHILD_PW))
    assert status == 200, body
    assert body["method"]["webhook_path"].endswith(f"/api/v1/webhooks/payment-gateway/{tid}/custom")
    assert body["method"]["secrets_saved"] == {"webhook_secret": True}
    assert "cu-hook-9" not in json.dumps(body)
    status, body, _ = s.call("GET", "/api/v1/payment-methods")
    assert status == 200 and [m["provider"] for m in body["methods"]] == ["custom"]
    assert "cu-hook-9" not in json.dumps(body)
    status, body, _ = s.call("POST", "/api/v1/payment-methods/custom/disconnect", {},
                             headers=step_up_headers(s, "payment_gateway", "disconnect", password=CHILD_PW))
    assert status == 200
    status, body, _ = s.call("POST", "/api/v1/payment-methods/custom/disconnect", {},
                             headers=step_up_headers(s, "payment_gateway", "disconnect", password=CHILD_PW))
    assert status == 404


def test_the_main_provider_cannot_also_be_an_extra(child):
    tid, s = child
    status, _, _ = s.call("PUT", "/api/v1/payment-gateway", {"provider": "razorpay", "values": {
        "key_id": "rzp_test_abc", "key_secret": "rz-secret", "webhook_secret": "rz-hook"}},
        headers=step_up_headers(s, "payment_gateway", "razorpay", password=CHILD_PW))
    assert status == 200
    status, body, _ = s.call("PUT", "/api/v1/payment-methods/razorpay", {"values": {}},
                             headers=step_up_headers(s, "payment_gateway", "razorpay", password=CHILD_PW))
    assert status == 409 and body["error"]["code"] == "ALREADY_MAIN"


def test_a_provider_setup_without_a_confirmation_is_refused(child):
    tid, s = child
    status, body, _ = s.call("PUT", "/api/v1/payment-methods/custom", {"values": {
        "payment_link": "https://pay.example.com/t", "webhook_secret": "b", "thanks_url": "https://example.com/t"}})
    assert status == 423  # step-up: the confirmation is required before the keys are saved


def test_bad_provider_names_and_unsigned_messages_are_refused(child):
    tid, s = child
    status, body, _ = s.call("PUT", "/api/v1/payment-methods/bogus", {"values": {}})
    assert status == 422
    # a provider's address refuses a message that carries no valid signature
    status, body, _ = s.call("POST", f"/api/v1/webhooks/payment-gateway/{tid}/custom",
                             {"event_type": "CHECKOUT.ORDER.APPROVED"}, csrf=False)
    assert status in (401, 404) and body["error"]["code"] in ("INVALID_SIGNATURE", "NOT_FOUND")
    status, body, _ = s.call("POST", f"/api/v1/webhooks/payment-gateway/{tid}/stripe",
                             {"id": "evt"}, csrf=False)
    assert status == 404


def test_the_payment_menu_needs_a_connected_provider(child):
    tid, s = child
    status, body, _ = s.call("POST", "/api/v1/payment-menu", {"amount": "500", "currency": "INR",
                                                              "description": "Invoice 12"})
    assert status == 409 and body["error"]["code"] == "GATEWAY_NOT_SET"


def test_only_the_owner_sets_up_payment_gateways(child):
    """Decision (2026-12-07): only the workspace Owner connects a payment gateway, for every provider."""
    tid, s = child
    for role, email in (("manager", "gw.mgr@team.example"), ("agent", "gw.agent@team.example")):
        status, body, _ = s.call("POST", "/api/v1/tenant/users",
                                 {"email": email, "role": role, "name": role.title(), "password": CHILD_PW})
        assert status == 200, body
        staff = Session()
        staff.login(email, CHILD_PW)
        status, body, _ = staff.call("PUT", "/api/v1/payment-gateway", {"provider": "razorpay", "values": {
            "key_id": "rzp_test_abc", "key_secret": "rz-secret", "webhook_secret": "rz-hook"}},
            headers=step_up_headers(staff, "payment_gateway", "razorpay", password=CHILD_PW))
        assert status == 403, (role, body)
        status, body, _ = staff.call("PUT", "/api/v1/payment-methods/custom", {"values": {
            "payment_link": "https://pay.example.com/t", "webhook_secret": "b"}},
            headers=step_up_headers(staff, "payment_gateway", "custom", password=CHILD_PW))
        assert status == 403, (role, body)
