"""The payment provider the owner chooses (version 1.41.11, docs/53 section 20).

Part A (pure): each provider's checkout request and webhook signature rule, checked with a fake
transport so no network is needed. Part B (live server): the owner's settings screen, sending a
payment page to a sub-account, and the webhook that records the payment. The live part uses
"Another provider" because it needs no outside network.

Rules under test:
  - Secrets are sealed, never returned, never written to the audit log.
  - A webhook that does not verify is refused (401) and changes nothing.
  - A payment extends the sub-account only if amount and currency match the request exactly.
  - A duplicate delivery of the same payment does nothing the second time.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
import uuid
from urllib.parse import parse_qs

import pytest

from conftest import Session, step_up_headers
import app.payment_gateways as pg
from test_subaccount_control import _provision, _row

DAY = 86400


# ============================================================ Part A: pure

@pytest.fixture()
def manager():
    s = Session()
    s.login("manager@realtorestates.app")
    return s


def _fake(status: int, body: dict):
    calls = []

    def transport(method, url, headers, data):
        calls.append({"method": method, "url": url, "headers": headers, "data": data})
        return status, json.dumps(body).encode()

    return transport, calls


def test_catalogue_names_four_providers_and_never_carries_a_secret():
    cat = pg.catalogue()
    assert [p["id"] for p in cat] == ["razorpay", "stripe", "phonepe", "custom"]
    text = json.dumps(cat)
    for needle in ("sekret", "salty", "hook-pass", "owner-webhook-pass", "sk_test_1"):
        assert needle not in text


def test_every_step_is_short_enough_for_a_plain_reader():
    for p in pg.catalogue():
        assert 4 <= len(p["steps"]) <= 9, p["id"]
        for step in p["steps"]:
            assert len(step.split()) <= 25, (p["id"], step)


def test_validation_names_each_missing_box_in_plain_words():
    clean, problems = pg.validate_settings("razorpay", {})
    assert clean == {}
    assert "Type key id." in problems and "Type key secret." in problems and "Type webhook secret." in problems


def test_a_saved_secret_can_stay_blank_when_editing():
    clean, problems = pg.validate_settings("razorpay", {"key_id": "rzp_test_abc123", "webhook_secret": "w"},
                                           keep=frozenset({"key_secret"}))
    assert problems == [] and clean["key_id"] == "rzp_test_abc123"


def test_provider_specific_checks():
    _, p1 = pg.validate_settings("razorpay", {"key_id": "abc", "key_secret": "s", "webhook_secret": "w"})
    assert any("rzp_" in x for x in p1)
    _, p2 = pg.validate_settings("stripe", {"secret_key": "pk_x", "webhook_secret": "w", "thanks_url": "http://x"})
    assert any("sk_" in x for x in p2) and any("https://" in x for x in p2)
    _, p3 = pg.validate_settings("phonepe", {"merchant_id": "m", "salt_key": "k", "salt_index": "1",
                                             "environment": "prod"})
    assert any("one of" in x for x in p3)
    _, p4 = pg.validate_settings("custom", {"payment_link": "http://pay.example", "webhook_secret": "w"})
    assert any("https://" in x for x in p4)
    _, p5 = pg.validate_settings("nosuch", {})
    assert p5 == ["Choose a payment provider from the list."]


def test_amounts_become_minor_units_and_bad_amounts_are_refused():
    assert pg.to_minor("1500", "INR") == 150000
    assert pg.to_minor("10.50", "USD") == 1050
    assert pg.to_minor(0.1, "EUR") == 10
    for bad, cur in (("0", "INR"), ("-5", "INR"), ("abc", "INR"), ("100", "JPY"), ("20000000", "INR")):
        with pytest.raises(pg.GatewayError) as err:
            pg.to_minor(bad, cur)
        assert err.value.status == 422


def test_razorpay_checkout_sends_basic_auth_and_returns_the_short_link():
    transport, calls = _fake(200, {"id": "plink_1", "short_url": "https://rzp.io/i/abc"})
    out = pg.checkout("razorpay", {"key_id": "rzp_test_1", "key_secret": "sekret", "thanks_url": "https://s.example/ok"},
                      reference="rq0123456789ab", amount_minor=150000, currency="INR", description="Sub: 2 months",
                      webhook_url="https://h/x", transport=transport)
    assert out == {"url": "https://rzp.io/i/abc", "provider_ref": "plink_1"}
    c = calls[0]
    assert c["url"] == "https://api.razorpay.com/v1/payment_links"
    assert c["headers"]["Authorization"] == "Basic " + base64.b64encode(b"rzp_test_1:sekret").decode()
    body = json.loads(c["data"])
    assert body["amount"] == 150000 and body["reference_id"] == "rq0123456789ab"
    assert body["callback_url"] == "https://s.example/ok"


def test_provider_refusal_becomes_a_plain_error():
    transport, _ = _fake(400, {"error": {"description": "Authentication failed"}})
    with pytest.raises(pg.GatewayError) as err:
        pg.checkout("razorpay", {"key_id": "rzp_test_1", "key_secret": "x"}, reference="rq0123456789ab",
                    amount_minor=100, currency="INR", description="d", webhook_url="u", transport=transport)
    assert err.value.code == "PAYMENT_PROVIDER_ERROR" and "Authentication failed" in err.value.message


def test_stripe_checkout_carries_the_reference_and_the_amount():
    transport, calls = _fake(200, {"id": "cs_1", "url": "https://checkout.stripe.com/c/pay/cs_1"})
    out = pg.checkout("stripe", {"secret_key": "sk_test_1", "thanks_url": "https://s.example/ok"},
                      reference="rq0123456789ab", amount_minor=99900, currency="INR", description="d",
                      webhook_url="u", transport=transport)
    assert out["url"].startswith("https://checkout.stripe.com/")
    form = parse_qs(calls[0]["data"].decode())
    assert form["client_reference_id"] == ["rq0123456789ab"]
    assert form["line_items[0][price_data][unit_amount]"] == ["99900"]
    assert form["line_items[0][price_data][currency]"] == ["inr"]
    assert calls[0]["headers"]["Authorization"] == "Bearer sk_test_1"


def test_phonepe_checkout_signs_the_request_the_way_its_docs_describe():
    transport, calls = _fake(200, {"success": True, "data": {"instrumentResponse": {"redirectInfo": {"url": "https://mercury.phonepe.com/pay/1"}}}})
    out = pg.checkout("phonepe", {"merchant_id": "M1", "salt_key": "salty", "salt_index": "1", "environment": "test",
                                  "thanks_url": "https://s.example/ok"},
                      reference="rq0123456789ab", amount_minor=5000, currency="INR", description="d",
                      webhook_url="https://h/cb", transport=transport)
    assert out["url"] == "https://mercury.phonepe.com/pay/1"
    c = calls[0]
    assert c["url"] == "https://api-preprod.phonepe.com/apis/pg-sandbox/pg/v1/pay"
    encoded = json.loads(c["data"])["request"]
    payload = json.loads(base64.b64decode(encoded))
    assert payload["merchantTransactionId"] == "rq0123456789ab" and payload["amount"] == 5000
    expected = hashlib.sha256((encoded + "/pg/v1/pay" + "salty").encode()).hexdigest() + "###1"
    assert c["headers"]["X-VERIFY"] == expected


def test_custom_checkout_appends_the_reference_to_the_link():
    out = pg.checkout("custom", {"payment_link": "https://pay.example/abc"}, reference="rq0123456789ab",
                      amount_minor=1, currency="INR", description="d", webhook_url="u")
    assert out["url"] == "https://pay.example/abc?reference=rq0123456789ab"
    with pytest.raises(pg.GatewayError):
        pg.checkout("custom", {"payment_link": "http://insecure"}, reference="rq0123456789ab",
                    amount_minor=1, currency="INR", description="d", webhook_url="u")


def _rzp_sig(secret: str, raw: bytes) -> str:
    return hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()


def test_razorpay_webhook_needs_a_valid_signature_and_reads_paid_links():
    cfg = {"webhook_secret": "hook-pass"}
    raw = json.dumps({"event": "payment_link.paid", "payload": {"payment_link": {"entity": {
        "id": "plink_1", "reference_id": "rq0123456789ab", "amount": 150000, "amount_paid": 150000,
        "currency": "INR", "status": "paid"}}}}).encode()
    good = pg.verify_and_normalize("razorpay", cfg, {"x-razorpay-signature": _rzp_sig("hook-pass", raw),
                                                     "x-razorpay-event-id": "evt_9"}, raw)
    assert good == {"event_id": "evt_9", "reference": "rq0123456789ab", "paid": True,
                    "amount_minor": 150000, "currency": "INR", "provider_ref": "plink_1"}
    with pytest.raises(pg.GatewayError) as err:
        pg.verify_and_normalize("razorpay", cfg, {"x-razorpay-signature": "00"}, raw)
    assert err.value.status == 401


def test_stripe_webhook_checks_the_timestamp_and_the_signature():
    cfg = {"webhook_secret": "whsec_test"}
    now = int(time.time())
    raw = json.dumps({"id": "evt_s1", "type": "checkout.session.completed", "data": {"object": {
        "id": "cs_1", "client_reference_id": "rq0123456789ab", "payment_status": "paid",
        "amount_total": 99900, "currency": "inr"}}}).encode()
    sig = hmac.new(b"whsec_test", f"{now}.".encode() + raw, hashlib.sha256).hexdigest()
    ok = pg.verify_and_normalize("stripe", cfg, {"stripe-signature": f"t={now},v1={sig}"}, raw, now=now)
    assert ok["paid"] is True and ok["reference"] == "rq0123456789ab" and ok["currency"] == "INR"
    with pytest.raises(pg.GatewayError):
        pg.verify_and_normalize("stripe", cfg, {"stripe-signature": f"t={now},v1=bad"}, raw, now=now)
    old = now - 3600
    old_sig = hmac.new(b"whsec_test", f"{old}.".encode() + raw, hashlib.sha256).hexdigest()
    with pytest.raises(pg.GatewayError) as err:
        pg.verify_and_normalize("stripe", cfg, {"stripe-signature": f"t={old},v1={old_sig}"}, raw, now=now)
    assert "too old" in err.value.message


def test_phonepe_callback_checks_its_checksum_and_reads_the_result():
    cfg = {"salt_key": "salty", "salt_index": "1"}
    inner = {"success": True, "code": "PAYMENT_SUCCESS",
             "data": {"merchantTransactionId": "rq0123456789ab", "transactionId": "T99", "amount": 5000,
                      "state": "COMPLETED"}}
    encoded = base64.b64encode(json.dumps(inner).encode()).decode()
    raw = json.dumps({"response": encoded}).encode()
    verify = hashlib.sha256((encoded + "salty").encode()).hexdigest() + "###1"
    out = pg.verify_and_normalize("phonepe", cfg, {"x-verify": verify}, raw)
    assert out["paid"] is True and out["amount_minor"] == 5000 and out["event_id"] == "T99"
    with pytest.raises(pg.GatewayError):
        pg.verify_and_normalize("phonepe", cfg, {"x-verify": "nope"}, raw)
    pending = dict(inner, code="PAYMENT_PENDING", data=dict(inner["data"], state="PENDING"))
    enc2 = base64.b64encode(json.dumps(pending).encode()).decode()
    v2 = hashlib.sha256((enc2 + "salty").encode()).hexdigest() + "###1"
    assert pg.verify_and_normalize("phonepe", cfg, {"x-verify": v2},
                                   json.dumps({"response": enc2}).encode())["paid"] is False


def test_custom_webhook_uses_an_hmac_header_and_a_paid_status():
    raw = json.dumps({"event_id": "e1", "reference": "rq0123456789ab", "status": "paid",
                      "amount_minor": 100, "currency": "INR"}).encode()
    sig = hmac.new(b"agreed", raw, hashlib.sha256).hexdigest()
    out = pg.verify_and_normalize("custom", {"webhook_secret": "agreed"}, {"x-payment-signature": "sha256=" + sig}, raw)
    assert out["paid"] is True and out["reference"] == "rq0123456789ab"


def test_no_webhook_secret_means_nothing_is_accepted():
    with pytest.raises(pg.GatewayError) as err:
        pg.verify_and_normalize("custom", {}, {"x-payment-signature": "x"}, b"{}")
    assert err.value.status == 401


# ============================================================ Part B: live server

GATEWAY = {"provider": "custom", "values": {"payment_link": "https://pay.example.test/owner-page",
                                            "thanks_url": "https://site.example.test/thanks"},
           "secret": "owner-webhook-pass-123"}


@pytest.fixture()
def custom_gateway(owner):
    """Owner connects 'Another provider' for the test, and removes it afterwards."""
    s = owner.call("PUT", "/api/v1/payment-gateway",
                   {"provider": GATEWAY["provider"], "values": {
                       "payment_link": GATEWAY["values"]["payment_link"],
                       "thanks_url": GATEWAY["values"]["thanks_url"],
                       "webhook_secret": GATEWAY["secret"]}},
                   headers=step_up_headers(owner, "payment_gateway", "custom"))
    assert s[0] == 200, s[1]
    try:
        yield owner
    finally:
        owner.call("POST", "/api/v1/payment-gateway/disconnect", {},
                   headers=step_up_headers(owner, "payment_gateway", "disconnect"))


def _tid(owner) -> str:
    return owner.call("GET", "/api/v1/auth/me")[1]["tenant"]["id"]


def _signed(raw: bytes) -> dict:
    return {"x-payment-signature": hmac.new(GATEWAY["secret"].encode(), raw, hashlib.sha256).hexdigest()}


def _post_webhook(tid: str, body: dict, headers: dict):
    raw = json.dumps(body).encode()
    sess = Session()
    return sess.call("POST", f"/api/v1/webhooks/payment-gateway/{tid}", body, headers=headers, csrf=False), raw


def test_settings_screen_data_never_shows_a_secret(owner):
    status, body, _ = owner.call("GET", "/api/v1/payment-gateway")
    assert status == 200
    text = json.dumps(body)
    assert "owner-webhook-pass" not in text
    assert body["webhook_url"].endswith(f"/api/v1/webhooks/payment-gateway/{_tid(owner)}")
    assert [p["id"] for p in body["providers"]] == ["razorpay", "stripe", "phonepe", "custom"]


def test_saving_a_provider_needs_the_owner_and_a_fresh_confirmation(owner, manager):
    assert manager.call("GET", "/api/v1/payment-gateway")[0] == 403
    values = {"payment_link": "https://pay.example.test/x", "webhook_secret": "pw-12345678"}
    assert owner.call("PUT", "/api/v1/payment-gateway", {"provider": "custom", "values": values})[0] == 423
    status, body, _ = owner.call("PUT", "/api/v1/payment-gateway", {"provider": "custom", "values": values},
                                 headers=step_up_headers(owner, "payment_gateway", "custom"))
    try:
        assert status == 200, body
        assert body["current"]["secrets_saved"] == {"webhook_secret": True}
        assert "pw-12345678" not in json.dumps(body)
    finally:
        owner.call("POST", "/api/v1/payment-gateway/disconnect", {},
                   headers=step_up_headers(owner, "payment_gateway", "disconnect"))


def test_bad_settings_are_refused_in_plain_words(owner):
    status, body, _ = owner.call("PUT", "/api/v1/payment-gateway",
                                 {"provider": "custom", "values": {"payment_link": "http://no", "webhook_secret": ""}},
                                 headers=step_up_headers(owner, "payment_gateway", "custom"))
    assert status == 422 and body["error"]["code"] == "VALIDATION_FAILED"
    assert "https://" in body["error"]["message"]


def test_a_blank_secret_keeps_the_saved_one_when_editing(custom_gateway):
    owner = custom_gateway
    status, body, _ = owner.call("PUT", "/api/v1/payment-gateway",
                                 {"provider": "custom", "values": {"payment_link": "https://pay.example.test/new"}},
                                 headers=step_up_headers(owner, "payment_gateway", "custom"))
    assert status == 200, body
    assert body["current"]["secrets_saved"]["webhook_secret"] is True
    assert body["current"]["values"]["payment_link"] == "https://pay.example.test/new"


def test_sending_a_payment_page_needs_a_provider_and_a_sub_account(owner):
    tid, _, _ = _provision(owner)
    owner.call("POST", "/api/v1/payment-gateway/disconnect", {},
               headers=step_up_headers(owner, "payment_gateway", "disconnect"))
    status, body, _ = owner.call("POST", f"/api/v1/agency/subaccounts/{tid}/payment-requests",
                                 {"months": 1, "amount": "1500", "currency": "INR"})
    assert status == 409 and body["error"]["code"] == "GATEWAY_NOT_SET"


def test_the_full_path_applies_one_verified_payment_once(custom_gateway):
    owner = custom_gateway
    tid, _, _ = _provision(owner)
    status, body, _ = owner.call("POST", f"/api/v1/agency/subaccounts/{tid}/payment-requests",
                                 {"months": 2, "amount": "1500", "currency": "INR"})
    assert status == 200, body
    req = body["request"]
    assert req["status"] == "pending" and req["amount_minor"] == 150000 and req["checkout_url"].startswith("https://")
    assert _row(owner, tid)["billing_state"] == "not_set"

    event = {"event_id": "pay-evt-1", "reference": req["reference"], "status": "paid",
             "amount_minor": 150000, "currency": "INR"}
    (st, res, _), raw = _post_webhook(_tid(owner), event, _signed(json.dumps(event).encode()))
    assert st == 200 and res["outcome"] == "applied", res
    row = _row(owner, tid)
    assert row["billing_state"] == "paid"
    assert int(row["billing_paid_until"]) > int(time.time()) + 59 * DAY

    # the same message again: nothing changes
    before = row["billing_paid_until"]
    (st, res, _), _ = _post_webhook(_tid(owner), event, _signed(json.dumps(event).encode()))
    assert st == 200 and res["outcome"] == "duplicate"
    assert _row(owner, tid)["billing_paid_until"] == before

    listed = owner.call("GET", "/api/v1/payment-requests")[1]["requests"]
    mine = next(r for r in listed if r["id"] == req["id"])
    assert mine["status"] == "paid" and "checkout_url" not in mine   # the link is not shown once paid


def test_a_message_with_a_bad_signature_changes_nothing(custom_gateway):
    owner = custom_gateway
    tid, _, _ = _provision(owner)
    req = owner.call("POST", f"/api/v1/agency/subaccounts/{tid}/payment-requests",
                     {"months": 1, "amount": "200", "currency": "INR"})[1]["request"]
    event = {"event_id": "forged", "reference": req["reference"], "status": "paid",
             "amount_minor": 20000, "currency": "INR"}
    (st, res, _), _ = _post_webhook(_tid(owner), event, {"x-payment-signature": "00" * 32})
    assert st == 401 and res["error"]["code"] == "INVALID_SIGNATURE"
    assert _row(owner, tid)["billing_state"] == "not_set"


def test_an_amount_that_does_not_match_is_held_for_review_not_applied(custom_gateway):
    owner = custom_gateway
    tid, _, _ = _provision(owner)
    req = owner.call("POST", f"/api/v1/agency/subaccounts/{tid}/payment-requests",
                     {"months": 1, "amount": "200", "currency": "INR"})[1]["request"]
    event = {"event_id": "short-pay", "reference": req["reference"], "status": "paid",
             "amount_minor": 100, "currency": "INR"}
    (st, res, _), _ = _post_webhook(_tid(owner), event, _signed(json.dumps(event).encode()))
    assert st == 200 and res["outcome"] == "needs_review"
    assert _row(owner, tid)["billing_state"] == "not_set"
    listed = owner.call("GET", "/api/v1/payment-requests")[1]["requests"]
    assert next(r for r in listed if r["id"] == req["id"])["status"] == "needs_review"


def test_an_unknown_reference_is_reported_and_changes_nothing(custom_gateway):
    owner = custom_gateway
    event = {"event_id": "ghost", "reference": "rq" + uuid.uuid4().hex[:12], "status": "paid",
             "amount_minor": 1, "currency": "INR"}
    (st, res, _), _ = _post_webhook(_tid(owner), event, _signed(json.dumps(event).encode()))
    assert res["outcome"] == "unknown_reference" and res["ok"] is False


def test_only_a_pending_request_can_be_cancelled(custom_gateway):
    owner = custom_gateway
    tid, _, _ = _provision(owner)
    req = owner.call("POST", f"/api/v1/agency/subaccounts/{tid}/payment-requests",
                     {"months": 1, "amount": "100", "currency": "INR"})[1]["request"]
    assert owner.call("POST", f"/api/v1/payment-requests/{req['id']}/cancel", {})[0] == 200
    status, body, _ = owner.call("POST", f"/api/v1/payment-requests/{req['id']}/cancel", {})
    assert status == 409 and body["error"]["code"] == "NOT_PENDING"


def test_request_months_and_amount_are_checked(custom_gateway):
    owner = custom_gateway
    tid, _, _ = _provision(owner)
    url = f"/api/v1/agency/subaccounts/{tid}/payment-requests"
    assert owner.call("POST", url, {"months": 13, "amount": "100", "currency": "INR"})[0] == 422
    assert owner.call("POST", url, {"months": 1, "amount": "0", "currency": "INR"})[0] == 422
    assert owner.call("POST", url, {"months": 1, "amount": "100", "currency": "JPY"})[0] == 422


def test_a_manager_cannot_send_a_payment_page(manager, custom_gateway):
    tid = _tid(custom_gateway)  # any id: the role check comes first
    assert manager.call("POST", f"/api/v1/agency/subaccounts/{tid}/payment-requests",
                        {"months": 1, "amount": "100"})[0] == 403


def test_odd_request_bodies_never_cause_a_server_error(owner):
    """Regression: the full-suite fuzzer found a 500 for an unknown provider name (1.41.11)."""
    odd = [None, [], "text", 5, {"provider": None}, {"provider": 5}, {"provider": ["x"]}, {"provider": "nope"},
           {"provider": "razorpay", "values": "x"}, {"provider": "razorpay", "values": {"key_id": {"a": 1}}},
           {"provider": "razorpay", "values": {"key_id": "rzp_test_1", "key_secret": "s", "webhook_secret": "w" * 600}},
           {"provider": "phonepe", "values": {"environment": ["live"]}}, {"provider": "custom", "values": None}]
    for body in odd:
        status, res, _ = owner.call("PUT", "/api/v1/payment-gateway", body,
                                    headers=step_up_headers(owner, "payment_gateway", "x"))
        assert status in (400, 401, 403, 409, 422), (body, status, res)
        assert status != 500
    # nothing from those attempts was saved
    gw = owner.call("GET", "/api/v1/payment-gateway")[1]["current"]
    assert gw["provider"] in ("", None) or "w" * 600 not in json.dumps(gw)
