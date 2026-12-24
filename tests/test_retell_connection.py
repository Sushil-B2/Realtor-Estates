"""0035: Retell AI connection. Signed call events are stored (mapped fields plus the full payload for 30 days,
encrypted), refused when unsigned or stale, and the custom-function lookup returns the contact without the payload."""
from __future__ import annotations

import hashlib
import hmac
import json
import time

import pytest

from app import api
from app import connectors as conn_mod
from app import security as sec
from app.store import Store

RETELL_KEY = "re_webhook_key_test_0123456789"
CUSTOMER = "+919822001122"
AGENT_LINE = "+919822000001"
SECRET_WORDS = "SECRET TRANSCRIPT WORDS"


@pytest.fixture(scope="module")
def owner(tmp_path_factory):
    # One login for the whole module: the in-process login limiter counts every login to an account.
    store = Store(str(tmp_path_factory.mktemp("retell") / "store.json"))
    _, login_doc, _ = api.handle(
        store, "POST", "/api/v1/auth/login", {},
        {"email": "owner@realtorestates.app", "password": "Demo@12345!"},
        {}, "127.0.0.1", None,
    )
    return store, {"authorization": f"Bearer {login_doc['token']}"}


def _retell_hook(store, hdr, key=RETELL_KEY):
    st, made, _ = api.handle(store, "POST", "/api/v1/connectors/inbound-hooks", {},
                             {"name": "Retell Agent", "auth_mode": "retell_signature", "signing_secret": key},
                             hdr, "127.0.0.1", None)
    assert st == 200, made
    hid = made["inbound_hook"]["id"]
    tid = next(t["id"] for t in store.db["tenants"]
               if any(h["id"] == hid for h in conn_mod.list_inbound_hooks(t)))
    return hid, tid, made


def _sign(raw: bytes, key: str = RETELL_KEY, ts_ms: int | None = None) -> str:
    ts = str(ts_ms if ts_ms is not None else int(time.time() * 1000))
    digest = hmac.new(key.encode(), raw + ts.encode(), hashlib.sha256).hexdigest()
    return f"v={ts},d={digest}"


def _call(call_id="call_1", direction="inbound", phone=CUSTOMER, name="Asha Patil"):
    customer_is_callee = direction == "outbound"
    return {
        "call_id": call_id,
        "agent_id": "agent_test",
        "direction": direction,
        "from_number": AGENT_LINE if customer_is_callee else phone,
        "to_number": phone if customer_is_callee else AGENT_LINE,
        "call_status": "ended",
        "disconnection_reason": "user_hangup",
        "start_timestamp": 1_000_000,
        "end_timestamp": 1_060_000,
        "transcript": f"Hello. {SECRET_WORDS}. Goodbye.",
        "retell_llm_dynamic_variables": {"customer_name": name},
        "call_analysis": {"call_summary": "Asked about a 2BHK near the station."},
    }


def _send(store, hid, event, call, *, sign_key=RETELL_KEY, ts_ms=None, header=True):
    body = {"event": event, "call": call}
    raw = json.dumps(body).encode()
    headers = {"x-retell-signature": _sign(raw, sign_key, ts_ms)} if header else {}
    return api.handle(store, "POST", f"/api/v1/webhooks/custom/{hid}", {}, body, headers, "127.0.0.1", None, raw)


def _lookup(store, hid, phone, *, sign_key=RETELL_KEY):
    body = {"name": "lookup_contact", "call": _call(), "args": {"phone": phone}}
    raw = json.dumps(body).encode()
    headers = {"x-retell-signature": _sign(raw, sign_key)}
    return api.handle(store, "POST", f"/api/v1/webhooks/retell-lookup/{hid}", {}, body, headers, "127.0.0.1", None, raw)


def test_signed_call_ended_creates_contact_and_call_and_keeps_payload_encrypted(owner):
    store, hdr = owner
    hid, tid, _ = _retell_hook(store, hdr)
    st, doc, _ = _send(store, hid, "call_ended", _call("call_1", phone="+919822001101"))
    assert st == 200, doc

    acts = [a for a in store.all("activities", tid) if a.get("provider_call_id") == "call_1"]
    assert len(acts) == 1
    act = acts[0]
    assert act["type"] == "call" and act["direction"] == "in"
    assert act["outcome"] == "answered" and act["duration_sec"] == 60
    assert act["note"].startswith("Asked about a 2BHK")
    assert SECRET_WORDS not in json.dumps(act), "the transcript must not sit in plain text on the call record"

    ev = act["voice_events"][0]
    assert ev["event"] == "call_ended" and ev["expires_at"] > ev["at"]
    assert SECRET_WORDS not in ev["payload_enc"]
    payload = json.loads(sec.unseal(ev["payload_enc"], aad=f"retell:{tid}:call_1"))
    assert payload["call"]["transcript"].count(SECRET_WORDS) == 1, "the full payload must be kept for the 30 days"

    contact = next(c for c in store.all("contacts", tid) if c["id"] == act["contact_id"])
    assert contact["phone_hash"] == sec.blind_index("+919822001101", tenant_id=tid)


def test_call_analyzed_appends_to_the_same_call_record(owner):
    store, hdr = owner
    hid, tid, _ = _retell_hook(store, hdr)
    assert _send(store, hid, "call_ended", _call("call_2", phone="+919822001102"))[0] == 200
    assert _send(store, hid, "call_analyzed", _call("call_2", phone="+919822001102"))[0] == 200
    acts = [a for a in store.all("activities", tid) if a.get("provider_call_id") == "call_2"]
    assert len(acts) == 1, "one call, one record"
    assert [e["event"] for e in acts[0]["voice_events"]] == ["call_ended", "call_analyzed"]


def test_unsigned_wrong_or_stale_voice_events_are_refused(owner):
    store, hdr = owner
    hid, tid, _ = _retell_hook(store, hdr)
    st_no, _, _ = _send(store, hid, "call_ended", _call("call_3", phone="+919822001103"), header=False)
    assert st_no == 401
    st_bad, _, _ = _send(store, hid, "call_ended", _call("call_3", phone="+919822001103"), sign_key="re_some_other_key_99999")
    assert st_bad == 401
    stale = int(time.time() * 1000) - 10 * 60 * 1000
    st_old, old_doc, _ = _send(store, hid, "call_ended", _call("call_3", phone="+919822001103"), ts_ms=stale)
    assert st_old == 401, old_doc
    assert not [a for a in store.all("activities", tid) if a.get("provider_call_id") == "call_3"]


def test_outbound_call_uses_the_called_number_as_the_customer(owner):
    store, hdr = owner
    hid, tid, _ = _retell_hook(store, hdr)
    st, doc, _ = _send(store, hid, "call_ended", _call("call_out", direction="outbound", phone="+919822001104"))
    assert st == 200, doc
    act = next(a for a in store.all("activities", tid) if a.get("provider_call_id") == "call_out")
    assert act["direction"] == "out"
    contact = next(c for c in store.all("contacts", tid) if c["id"] == act["contact_id"])
    assert contact["phone_hash"] == sec.blind_index("+919822001104", tenant_id=tid)


def test_lookup_returns_the_contact_and_call_summaries_but_not_the_payload(owner):
    store, hdr = owner
    hid, tid, _ = _retell_hook(store, hdr)
    assert _send(store, hid, "call_ended", _call("call_4", phone="+919822001105"))[0] == 200

    st, out, _ = _lookup(store, hid, "+919822001105")
    assert st == 200, out
    assert out["found"] is True and out["contact"]["name"] == "Asha Patil"
    assert len(out["recent_calls"]) == 1 and out["recent_calls"][0]["summary"].startswith("Asked about")
    flat = json.dumps(out)
    assert SECRET_WORDS not in flat and "+919822001105" not in flat, "the agent gets what it needs, not the raw record"

    st_nf, nf, _ = _lookup(store, hid, "+919822009999")
    assert st_nf == 200 and nf == {"found": False, "message": "No contact has this phone number."}

    st_bad, _, _ = _lookup(store, hid, "+919822001105", sign_key="re_some_other_key_99999")
    assert st_bad == 401


def test_expired_payloads_are_removed_on_the_next_event(owner):
    store, hdr = owner
    hid, tid, _ = _retell_hook(store, hdr)
    assert _send(store, hid, "call_ended", _call("call_old", phone="+919822001106"))[0] == 200
    old = next(a for a in store.all("activities", tid) if a.get("provider_call_id") == "call_old")
    expired = [dict(e, expires_at=1) for e in old["voice_events"]]
    store.update("activities", tid, old["id"], {"voice_events": expired})

    assert _send(store, hid, "call_ended", _call("call_new", phone="+919822001107"))[0] == 200
    old_after = next(a for a in store.all("activities", tid) if a.get("provider_call_id") == "call_old")
    assert old_after["voice_events"] == [], "payloads past 30 days must be deleted"
    assert old_after["outcome"] == "answered", "the call record itself stays"


def test_retell_hook_needs_the_key_never_returns_it_and_fixes_the_header(owner):
    store, hdr = owner
    st, doc, _ = api.handle(store, "POST", "/api/v1/connectors/inbound-hooks", {},
                            {"name": "No key", "auth_mode": "retell_signature"}, hdr, "127.0.0.1", None)
    assert st == 422, doc

    hid, _, made = _retell_hook(store, hdr)
    assert made["signing_secret_once"] == "", "the Retell key must never be shown back"
    assert made["inbound_hook"]["signature_header"] == "x-retell-signature"
    assert made["inbound_hook"]["lookup_path"] == f"/api/v1/webhooks/retell-lookup/{hid}"
    assert RETELL_KEY not in json.dumps(made)
