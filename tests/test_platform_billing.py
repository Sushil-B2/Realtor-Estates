"""Super Admin billing for workspaces (version 1.42.1, docs/01-PRD.md section 11.2).

Part A (pure): plans, provider calls through a fake transport, webhook messages, and how a verified
renewal moves a workspace's paid-until date. No network, no real provider.
Part B (live server): who may save plans and start a workspace's billing, and what comes back.
"""
from __future__ import annotations

import json

import pytest

import app.platform_billing as pb
import app.payment_gateways as pg
import app.subaccount_control as sc
from test_subaccount_control import _provision

DAY = 86400
NOW = 1_800_000_000


# ============================================================ Part A: pure

class FakeTransport:
    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls = []

    def __call__(self, method, url, headers, data):
        self.calls.append((method, url, headers, data))
        return self.replies.pop(0)


class FakeStore:
    def __init__(self):
        self.db = {
            "tenants": [
                {"id": "root", "tenant_id": "root", "name": "Root", "billing_plans": [],
                 "payment_gateway": {"provider": "razorpay"}},
                {"id": "w1", "tenant_id": "w1", "name": "Workspace one", "parent_agency_tenant_id": "root",
                 "billing_paid_until": NOW + 10 * DAY,
                 "subscription": {"mode": "mandate", "plan_id": "pro-monthly", "status": "active",
                                  "provider_subscription_id": "sub_1"}},
            ],
            "payment_requests": [],
        }
        self.audits = []
        self._n = 0
        self.db["tenants"][0]["billing_plans"] = [{
            "id": "pro-monthly", "name": "Pro", "cycle": "monthly", "currency": "INR",
            "amount_minor": 99900, "months": 1, "provider_plan_ids": {}}]

    def all(self, coll, tenant_id):
        return [r for r in self.db[coll] if r.get("tenant_id", tenant_id) == tenant_id]

    def insert(self, coll, tenant_id, doc, prefix=None):
        self._n += 1
        rec = {"id": f"{prefix or 'r'}{self._n}", "tenant_id": tenant_id, **doc}
        self.db[coll].append(rec)
        return rec

    def update(self, coll, tid, rid, patch):
        row = next((r for r in self.db[coll] if r["id"] == rid), None)
        if row is None or (row.get("tenant_id") and row.get("tenant_id") != tid):
            return None
        row.update(patch)
        return row

    def audit(self, tenant_id, actor, action, target="", meta=None):
        self.audits.append((action, target))


RZ_CFG = {"key_id": "rzp_test_abc", "key_secret": "secret", "webhook_secret": "whsec"}
ST_CFG = {"secret_key": "sk_test_1", "webhook_secret": "whsec_1", "thanks_url": "https://example.com/thanks"}


def _plan(cycle="monthly", amount=99900, currency="INR", **extra):
    return {"id": f"pro-{cycle}", "name": "Pro", "cycle": cycle, "currency": currency,
            "amount_minor": amount, "months": 1 if cycle == "monthly" else 12, **extra}


def test_plans_are_checked_in_plain_words():
    plans, problems = pb.validate_plans([{"name": "Pro", "cycle": "monthly", "currency": "INR", "amount": "999"}])
    assert problems == [] and plans[0]["amount_minor"] == 99900 and plans[0]["months"] == 1
    _, problems = pb.validate_plans([{"name": "Pro", "cycle": "weekly", "currency": "INR", "amount": "9"}])
    assert problems == ["Pro: choose monthly or annual."]
    _, problems = pb.validate_plans([{"name": "Pro", "cycle": "monthly", "currency": "XYZ", "amount": "9"}])
    assert "choose a currency" in problems[0]
    _, problems = pb.validate_plans([])
    assert problems == ["Add at least one plan."]
    plans, problems = pb.validate_plans([
        {"name": "Pro", "cycle": "monthly", "amount": "9"}, {"name": "Pro", "cycle": "monthly", "amount": "9"}])
    assert len(plans) == 1 and "same name and cycle" in problems[0]


def test_a_plan_below_one_whole_unit_is_refused_before_it_reaches_a_provider():
    plans, problems = pb.validate_plans([{"name": "Tiny", "cycle": "monthly", "currency": "INR", "amount": "0.50"}])
    assert plans == [] and problems == ["Tiny: the amount must be at least 1 INR, the smallest a payment provider accepts."]
    plans, problems = pb.validate_plans([{"name": "One", "cycle": "monthly", "currency": "INR", "amount": "1"}])
    assert problems == [] and plans[0]["amount_minor"] == 100


def test_provider_plans_are_kept_per_price_so_a_new_price_never_reuses_an_old_plan():
    old = [_plan(provider_plan_ids={pb.plan_key("razorpay", 99900): "plan_1"})]
    same, _ = pb.validate_plans([{"name": "Pro", "cycle": "monthly", "amount": "999"}])
    assert pb.keep_provider_ids(same, old)[0]["provider_plan_ids"] == {"razorpay:99900": "plan_1"}
    changed, _ = pb.validate_plans([{"name": "Pro", "cycle": "monthly", "amount": "1499"}])
    kept = pb.keep_provider_ids(changed, old)[0]["provider_plan_ids"]
    # the old id is still there under its own price, and a 1499 price has no id yet
    assert pb.plan_key("razorpay", 149900) not in kept
    # 1.42.1 stored bare provider keys; they are dropped, not carried forward, and nothing reads them
    bare = [_plan(provider_plan_ids={"razorpay": "plan_old", pb.plan_key("razorpay", 99900): "plan_1"})]
    assert pb.keep_provider_ids(same, bare)[0]["provider_plan_ids"] == {"razorpay:99900": "plan_1"}


def test_razorpay_plan_is_created_once_and_then_reused():
    t = FakeTransport((200, b'{"id":"plan_9"}'))
    plan = _plan()
    assert pb.ensure_provider_plan("razorpay", RZ_CFG, plan, 99900, transport=t) == "plan_9"
    method, url, headers, data = t.calls[0]
    body = json.loads(data)
    assert method == "POST" and url == "https://api.razorpay.com/v1/plans"
    assert body["period"] == "monthly" and body["item"]["amount"] == 99900
    assert headers["Authorization"].startswith("Basic ")
    # the caller stores the id on the plan; a second call makes no provider request
    plan["provider_plan_ids"] = {pb.plan_key("razorpay", 99900): "plan_9"}
    assert pb.ensure_provider_plan("razorpay", RZ_CFG, plan, 99900, transport=t) == "plan_9"
    assert len(t.calls) == 1


def test_a_provider_refusal_becomes_a_plain_message():
    t = FakeTransport((400, b'{"error":{"description":"Amount is too small"}}'))
    with pytest.raises(pg.GatewayError) as exc:
        pb.ensure_provider_plan("razorpay", RZ_CFG, _plan(), 99900, transport=t)
    assert exc.value.status == 502 and "Amount is too small" in exc.value.message


def test_stripe_plan_is_a_recurring_price():
    t = FakeTransport((200, b'{"id":"price_1"}'))
    assert pb.ensure_provider_plan("stripe", ST_CFG, _plan(cycle="annual", amount=999900), 999900, transport=t) == "price_1"
    form = t.calls[0][3].decode()
    assert "recurring%5Binterval%5D=year" in form and "unit_amount=999900" in form


def test_providers_without_automatic_renewal_refuse_plainly():
    with pytest.raises(pg.GatewayError) as exc:
        pb.ensure_provider_plan("phonepe", {}, _plan(), 99900, transport=FakeTransport())
    assert exc.value.code == "AUTO_RENEW_UNAVAILABLE" and "renewal link" in exc.value.message
    with pytest.raises(pg.GatewayError):
        pb.start_mandate("custom", {}, _plan(), "x", workspace_id="w1", transport=FakeTransport())


def test_razorpay_subscription_returns_its_approval_link():
    t = FakeTransport((200, b'{"id":"sub_NEW","short_url":"https://rzp.io/i/abc"}'))
    out = pb.start_mandate("razorpay", RZ_CFG, _plan(), "plan_9", workspace_id="w1", transport=t)
    assert out == {"url": "https://rzp.io/i/abc", "provider_subscription_id": "sub_NEW"}
    body = json.loads(t.calls[0][3])
    assert body["plan_id"] == "plan_9" and body["notes"]["workspace"] == "w1" and body["total_count"] == 120


def test_stripe_subscription_needs_a_thank_you_page_and_tags_the_workspace():
    with pytest.raises(pg.GatewayError) as exc:
        pb.start_mandate("stripe", {"secret_key": "sk"}, _plan(), "price_1", workspace_id="w1",
                         transport=FakeTransport())
    assert exc.value.code == "THANKS_PAGE_NEEDED"
    t = FakeTransport((200, b'{"url":"https://checkout.stripe.com/c/pay/cs_1"}'))
    out = pb.start_mandate("stripe", ST_CFG, _plan(), "price_1", workspace_id="w1", transport=t)
    assert out["url"].startswith("https://checkout.stripe.com") and out["provider_subscription_id"] == ""
    form = t.calls[0][3].decode()
    assert "mode=subscription" in form and "subscription_data%5Bmetadata%5D%5Bworkspace%5D=w1" in form


def test_webhook_messages_are_read_as_subscription_events_only_when_they_are():
    charged = {"event": "subscription.charged",
               "payload": {"subscription": {"entity": {"id": "sub_1"}},
                           "payment": {"entity": {"id": "pay_1", "status": "captured", "amount": 99900, "currency": "INR"}}}}
    ev = pb.message_event("razorpay", charged, {"x-razorpay-event-id": "evt_9"})
    assert ev == {"kind": "renewal", "event_id": "evt_9", "sub": "sub_1", "paid": True,
                  "amount_minor": 99900, "currency": "INR"}
    assert pb.message_event("razorpay", {"event": "payment_link.paid", "payload": {}}, {}) is None
    halted = {"event": "subscription.halted", "payload": {"subscription": {"entity": {"id": "sub_1"}}}}
    assert pb.message_event("razorpay", halted, {"x-razorpay-event-id": "evt_10"})["status"] == "halted"
    # 1.42.5 review: activation and payment trouble are recorded too (Razorpay's subscription event list)
    for name in ("activated", "pending", "paused", "resumed"):
        evt = {"event": f"subscription.{name}", "payload": {"subscription": {"entity": {"id": "sub_1"}}}}
        assert pb.message_event("razorpay", evt, {"x-razorpay-event-id": f"evt_{name}"}) == {
            "kind": "status", "event_id": f"evt_{name}", "sub": "sub_1", "status": name}
    # an event the workspace does not need is still ignored
    assert pb.message_event("razorpay", {"event": "subscription.updated",
                                         "payload": {"subscription": {"entity": {"id": "sub_1"}}}}, {}) is None

    invoice = {"id": "evt_s1", "type": "invoice.paid",
               "data": {"object": {"status": "paid", "amount_paid": 99900, "currency": "inr",
                                   "parent": {"subscription_details": {"subscription": "sub_st"}}}}}
    ev = pb.message_event("stripe", invoice, {})
    assert ev["kind"] == "renewal" and ev["sub"] == "sub_st" and ev["currency"] == "INR" and ev["paid"]
    link = {"id": "evt_s2", "type": "checkout.session.completed",
            "data": {"object": {"mode": "subscription", "subscription": "sub_st", "metadata": {"workspace": "w1"}}}}
    assert pb.message_event("stripe", link, {}) == {"kind": "linked", "event_id": "evt_s2", "sub": "sub_st",
                                                    "workspace": "w1"}
    one_off = {"id": "evt_s3", "type": "checkout.session.completed",
               "data": {"object": {"mode": "payment", "client_reference_id": "rq1"}}}
    assert pb.message_event("stripe", one_off, {}) is None
    assert pb.message_event("phonepe", charged, {}) is None


def test_a_renewal_moves_the_paid_until_date_and_unlocks_a_locked_workspace():
    st = FakeStore()
    st.db["tenants"][1]["billing_paid_until"] = NOW - 9 * DAY  # locked: more than 7 days late
    assert sc.block_reason(st.db["tenants"][1], "owner", NOW) == "BILLING_OVERDUE"
    ev = {"kind": "renewal", "event_id": "evt_1", "sub": "sub_1", "paid": True,
          "amount_minor": 99900, "currency": "INR"}
    out = pb.apply_event(st, "root", ev, NOW)
    assert out["outcome"] == "applied"
    ws = st.db["tenants"][1]
    assert ws["billing_paid_until"] == NOW + 30 * DAY and ws["billing_last_payment_months"] == 1
    assert sc.block_reason(ws, "owner", NOW) is None
    rec = st.db["payment_requests"][-1]
    assert rec["status"] == "paid" and rec["kind"] == pb.RENEWAL_KIND and rec["provider_event_id"] == "evt_1"


def test_a_duplicate_charge_changes_nothing_the_second_time():
    st = FakeStore()
    ev = {"kind": "renewal", "event_id": "evt_dup", "sub": "sub_1", "paid": True,
          "amount_minor": 99900, "currency": "INR"}
    pb.apply_event(st, "root", ev, NOW)
    until = st.db["tenants"][1]["billing_paid_until"]
    assert pb.apply_event(st, "root", ev, NOW)["outcome"] == "duplicate"
    assert st.db["tenants"][1]["billing_paid_until"] == until


def test_a_charge_with_the_wrong_amount_is_held_for_review_not_applied():
    st = FakeStore()
    before = st.db["tenants"][1]["billing_paid_until"]
    ev = {"kind": "renewal", "event_id": "evt_bad", "sub": "sub_1", "paid": True,
          "amount_minor": 1000, "currency": "INR"}
    out = pb.apply_event(st, "root", ev, NOW)
    assert out["outcome"] == "needs_review"
    assert st.db["tenants"][1]["billing_paid_until"] == before
    assert st.db["payment_requests"][-1]["status"] == "needs_review"


def test_an_unpaid_or_unknown_subscription_is_not_applied():
    st = FakeStore()
    assert pb.apply_event(st, "root", {"kind": "renewal", "event_id": "e", "sub": "sub_1", "paid": False,
                                       "amount_minor": 0, "currency": ""}, NOW)["outcome"] == "ignored"
    out = pb.apply_event(st, "root", {"kind": "renewal", "event_id": "e2", "sub": "sub_nope", "paid": True,
                                      "amount_minor": 1, "currency": "INR"}, NOW)
    assert out == {"ok": False, "outcome": "unknown_subscription"}


def test_a_link_from_checkout_attaches_the_subscription_to_the_right_workspace_only():
    st = FakeStore()
    st.db["tenants"][1]["subscription"] = {"mode": "mandate", "plan_id": "pro-monthly", "status": "awaiting_approval"}
    out = pb.apply_event(st, "root", {"kind": "linked", "event_id": "evt_l", "sub": "sub_st", "workspace": "w1"}, NOW)
    assert out["outcome"] == "linked"
    assert st.db["tenants"][1]["subscription"]["provider_subscription_id"] == "sub_st"
    other = pb.apply_event(st, "root", {"kind": "linked", "event_id": "evt_x", "sub": "sub_x", "workspace": "nope"}, NOW)
    assert other["outcome"] == "unknown_workspace"


def test_a_halted_subscription_is_recorded_on_the_workspace():
    st = FakeStore()
    pb.apply_event(st, "root", {"kind": "status", "event_id": "evt_h", "sub": "sub_1", "status": "halted"}, NOW)
    assert st.db["tenants"][1]["subscription"]["status"] == "halted"


def test_activation_is_recorded_but_grants_no_access_without_a_paid_renewal():
    st = FakeStore()
    before = st.db["tenants"][1].get("billing_paid_until")
    out = pb.apply_event(st, "root", {"kind": "status", "event_id": "evt_a", "sub": "sub_1",
                                      "status": "activated"}, NOW)
    assert out == {"ok": True, "outcome": "status", "status": "activated"}
    child = st.db["tenants"][1]
    assert child["subscription"]["status"] == "activated"
    assert child.get("billing_paid_until") == before   # no paid renewal, so the paid-until date does not move


# ============================================================ Part B: live server

@pytest.fixture()
def plan_saved(owner):
    status, body, _ = owner.call("PUT", "/api/v1/platform/billing/plans", {"plans": [
        {"name": "Pro monthly", "cycle": "monthly", "currency": "INR", "amount": "999"}]})
    assert status == 200, body
    return body["plans"][0]["id"]


def test_only_the_super_admin_can_save_plans_or_read_them(owner, other_tenant):
    status, body, _ = other_tenant.call("PUT", "/api/v1/platform/billing/plans", {"plans": [
        {"name": "Pro", "cycle": "monthly", "currency": "INR", "amount": "999"}]})
    assert status == 403 and body["error"]["code"] == "SUPER_ADMIN_REQUIRED"
    status, body, _ = other_tenant.call("GET", "/api/v1/platform/billing")
    assert status == 403 and body["error"]["code"] == "SUPER_ADMIN_REQUIRED"


def test_saving_a_bad_plan_is_refused_with_plain_words(owner):
    status, body, _ = owner.call("PUT", "/api/v1/platform/billing/plans", {"plans": [
        {"name": "Pro", "cycle": "weekly", "currency": "INR", "amount": "999"}]})
    assert status == 422 and body["error"]["code"] == "VALIDATION_FAILED"
    assert "monthly or annual" in body["error"]["message"]


def test_the_super_admin_saves_plans_and_sees_the_workspace_billing_state(owner, plan_saved):
    status, body, _ = owner.call("GET", "/api/v1/platform/billing")
    assert status == 200 and any(p["id"] == plan_saved for p in body["plans"])
    tid, _, _ = _provision(owner)
    status, body, _ = owner.call("GET", f"/api/v1/agency/subaccounts/{tid}/billing")
    assert status == 200
    assert body["billing"]["state"] == "not_set" and body["billing"]["mode"] == ""


def test_starting_billing_needs_a_plan_and_a_payment_provider(owner, plan_saved):
    tid, _, _ = _provision(owner)
    status, body, _ = owner.call("POST", f"/api/v1/agency/subaccounts/{tid}/billing",
                                 {"mode": "weekly", "plan_id": plan_saved})
    assert status == 422 and body["error"]["code"] == "VALIDATION_FAILED"
    status, body, _ = owner.call("POST", f"/api/v1/agency/subaccounts/{tid}/billing",
                                 {"mode": "link", "plan_id": "no-such-plan"})
    assert status == 422 and "Choose a plan" in body["error"]["message"]


# ============================================================ Part C: free access and discounts (1.42.2)

def test_a_discount_is_a_rounded_percentage_of_the_plan_price():
    plan = _plan(amount=99900)
    assert pb.price_for(plan, 0) == 99900
    assert pb.price_for(plan, 10) == 89910
    assert pb.price_for(plan, 99) == 999
    assert pb.price_for({"amount_minor": 1}, 50) == 1  # rounds half up: 0.5 -> 1
    assert pb.price_for(plan, 500) == 999  # capped at 99 percent off, never free


def test_a_discounted_renewal_must_match_the_discounted_price():
    st = FakeStore()
    st.db["tenants"][1]["billing_discount"] = {"percent": 10}
    full = {"kind": "renewal", "event_id": "evt_full", "sub": "sub_1", "paid": True,
            "amount_minor": 99900, "currency": "INR"}
    assert pb.apply_event(st, "root", full, NOW)["outcome"] == "needs_review"
    disc = {**full, "event_id": "evt_disc", "amount_minor": 89910}
    assert pb.apply_event(st, "root", disc, NOW)["outcome"] == "applied"


def test_complimentary_access_lifts_the_overdue_lock_and_expires_on_its_own():
    ws = {"id": "w1", "parent_agency_tenant_id": "root", "billing_paid_until": NOW - 90 * DAY}
    assert sc.block_reason(ws, "agent", NOW) == "BILLING_OVERDUE"
    ws["complimentary"] = {"granted": True, "until": 0}           # no end date
    assert sc.billing_state(ws, NOW) == "complimentary"
    assert sc.block_reason(ws, "agent", NOW + 3650 * DAY) is None
    ws["complimentary"] = {"granted": True, "until": NOW + 5 * DAY}  # ends in five days
    assert sc.block_reason(ws, "agent", NOW) is None
    assert sc.block_reason(ws, "agent", NOW + 6 * DAY) == "BILLING_OVERDUE"


def test_a_manual_suspension_still_stops_a_complimentary_workspace():
    ws = {"id": "w1", "parent_agency_tenant_id": "root", "suspended": True,
          "complimentary": {"granted": True, "until": 0}}
    assert sc.block_reason(ws, "owner", NOW) == "BUSINESS_SUSPENDED"


# ---- Part D: live routes, Super Admin only, typed confirmation

@pytest.fixture()
def child(owner):
    tid, name, _ = _provision(owner)
    return tid, name


def test_only_the_super_admin_grants_free_access_or_discounts(other_tenant, child):
    tid, name = child
    for path, body in (("complimentary", {"confirm": name, "reason": "Partner pilot, no fee"}),
                       ("discount", {"confirm": name, "percent": 10, "reason": "Partner pilot, no fee"})):
        status, res, _ = other_tenant.call("POST", f"/api/v1/agency/subaccounts/{tid}/{path}", body)
        assert status == 403 and res["error"]["code"] == "SUPER_ADMIN_REQUIRED", path


def test_free_access_needs_the_exact_workspace_name_and_a_reason(owner, child):
    tid, name = child
    status, res, _ = owner.call("POST", f"/api/v1/agency/subaccounts/{tid}/complimentary",
                                {"confirm": "wrong", "reason": "Partner pilot, no fee"})
    assert status == 400 and res["error"]["code"] == "CONFIRM_REQUIRED"
    status, res, _ = owner.call("POST", f"/api/v1/agency/subaccounts/{tid}/complimentary",
                                {"confirm": name, "reason": "short"})
    assert status == 422 and res["error"]["code"] == "VALIDATION_FAILED"


def test_free_access_for_an_undefined_period_then_ended(owner, child):
    tid, name = child
    status, res, _ = owner.call("POST", f"/api/v1/agency/subaccounts/{tid}/complimentary",
                                {"confirm": name, "reason": "Partner pilot, no fee"})
    assert status == 200 and res["complimentary"]["active"] is True and res["complimentary"]["until"] == 0
    billing = owner.call("GET", f"/api/v1/agency/subaccounts/{tid}/billing")[1]["billing"]
    assert billing["state"] == "complimentary" and billing["complimentary"]["active"] is True
    status, res, _ = owner.call("POST", f"/api/v1/agency/subaccounts/{tid}/complimentary/end", {"confirm": name})
    assert status == 200
    status, res, _ = owner.call("POST", f"/api/v1/agency/subaccounts/{tid}/complimentary/end", {"confirm": name})
    assert status == 409 and res["error"]["code"] == "NOT_COMPLIMENTARY"


def test_free_access_for_a_set_number_of_days_is_limited(owner, child):
    tid, name = child
    status, res, _ = owner.call("POST", f"/api/v1/agency/subaccounts/{tid}/complimentary",
                                {"confirm": name, "reason": "Partner pilot, no fee", "days": 30})
    assert status == 200 and res["complimentary"]["until"] > 0
    status, res, _ = owner.call("POST", f"/api/v1/agency/subaccounts/{tid}/complimentary",
                                {"confirm": name, "reason": "Partner pilot, no fee", "days": 99999})
    assert status == 422


def test_a_discount_is_one_to_ninety_nine_percent_and_can_be_ended(owner, child):
    tid, name = child
    for bad in (0, 100, "lots"):
        status, res, _ = owner.call("POST", f"/api/v1/agency/subaccounts/{tid}/discount",
                                    {"confirm": name, "reason": "Partner pilot, no fee", "percent": bad})
        assert status == 422, bad
    status, res, _ = owner.call("POST", f"/api/v1/agency/subaccounts/{tid}/discount",
                                {"confirm": name, "reason": "Partner pilot, no fee", "percent": 20})
    assert status == 200 and res["discount"]["percent"] == 20 and res["restart_needed"] is False
    billing = owner.call("GET", f"/api/v1/agency/subaccounts/{tid}/billing")[1]["billing"]
    assert billing["discount"]["percent"] == 20
    status, _, _ = owner.call("POST", f"/api/v1/agency/subaccounts/{tid}/discount/end", {"confirm": name})
    assert status == 200
