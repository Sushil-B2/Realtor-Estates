"""0036: voice-agent presets. Vapi, ElevenLabs and Bolna each check their own credential rule, and a
custom voice agent maps its own fields. Every provider lands in the same call record, and only final
call events are stored. Each test goes through the real receive route, so the tests see the same
401/200/422 answers a provider would.
"""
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

VAPI_TOKEN = "vapi_credential_token_0123456789"
ELEVEN_SECRET = "whsec_elevenlabs_test_secret_0123456789"
CUSTOM_SECRET = "custom_agent_shared_secret_0123"
CUSTOMER = "+919822001150"
SECRET_WORDS = "PRIVATE TRANSCRIPT WORDS"


@pytest.fixture(scope="module")
def owner(tmp_path_factory):
    # One login for the module: the login limiter counts every login to the same account.
    store = Store(str(tmp_path_factory.mktemp("voice") / "store.json"))
    _, login_doc, _ = api.handle(
        store, "POST", "/api/v1/auth/login", {},
        {"email": "owner@realtorestates.app", "password": "Demo@12345!"},
        {}, "127.0.0.1", None,
    )
    return store, {"authorization": f"Bearer {login_doc['token']}"}


def _hook(store, hdr, body):
    st, made, _ = api.handle(store, "POST", "/api/v1/connectors/inbound-hooks", {}, body, hdr, "127.0.0.1", None)
    assert st == 200, made
    hid = made["inbound_hook"]["id"]
    tid = next(t["id"] for t in store.db["tenants"] if any(h["id"] == hid for h in conn_mod.list_inbound_hooks(t)))
    return hid, tid, made


def _post(store, hid, body, headers=None, query=None):
    raw = json.dumps(body).encode()
    return api.handle(store, "POST", f"/api/v1/webhooks/custom/{hid}", query or {}, body, headers or {},
                      "127.0.0.1", None, raw)


def _calls(store, tid, call_id):
    return [a for a in store.all("activities", tid) if a.get("provider_call_id") == call_id and a.get("type") == "call"]


def _vapi_report(call_id, *, kind="inboundPhoneCall", reason="customer-ended-call", phone=CUSTOMER):
    return {"message": {
        "type": "end-of-call-report",
        "endedReason": reason,
        "startedAt": "2026-12-24T10:00:00.000Z",
        "endedAt": "2026-12-24T10:01:30.000Z",
        "call": {"id": call_id, "type": kind},
        "customer": {"number": phone},
        "artifact": {"transcript": f"Hello. {SECRET_WORDS}."},
        "analysis": {"summary": "Asked about a 2BHK near the station."},
    }}


def test_vapi_accepts_the_bearer_or_legacy_header_token_and_refuses_the_rest(owner):
    store, hdr = owner
    hid, tid, made = _hook(store, hdr, {"name": "Vapi Assistant", "voice_provider": "vapi", "signing_secret": VAPI_TOKEN})
    assert made["inbound_hook"]["voice_provider"] == "vapi"
    assert made["inbound_hook"]["auth_mode"] == "vapi_secret"
    assert made["inbound_hook"]["target_action"] == "call.log"
    assert "secret_enc" not in made["inbound_hook"] and VAPI_TOKEN not in json.dumps(made)

    body = _vapi_report("vapi_call_1")
    st, doc, _ = _post(store, hid, body, {"authorization": f"Bearer {VAPI_TOKEN}"})
    assert st == 200, doc
    act = _calls(store, tid, "vapi_call_1")[0]
    assert act["direction"] == "in" and act["outcome"] == "answered" and act["duration_sec"] == 90
    assert act["actor"].startswith("vapi:")
    assert act["note"].startswith("Asked about a 2BHK")
    assert SECRET_WORDS not in json.dumps(act), "the transcript must not sit in plain text"
    assert act["voice_events"][0]["provider"] == "vapi" and act["voice_events"][0]["event"] == "end-of-call-report"

    st, _, _ = _post(store, hid, _vapi_report("vapi_call_2"), {"x-vapi-secret": VAPI_TOKEN})
    assert st == 200, "the legacy X-Vapi-Secret header is accepted too"

    st, doc, _ = _post(store, hid, _vapi_report("vapi_call_3"), {"authorization": "Bearer not-the-token"})
    assert st == 401 and doc["error"]["code"] == "INVALID_WEBHOOK_SIGNATURE"
    st, doc, _ = _post(store, hid, _vapi_report("vapi_call_4"), {})
    assert st == 401
    assert _calls(store, tid, "vapi_call_3") == [] and _calls(store, tid, "vapi_call_4") == []


def test_vapi_stores_only_end_of_call_reports_for_phone_calls(owner):
    store, hdr = owner
    hid, tid, _ = _hook(store, hdr, {"name": "Vapi Filter", "voice_provider": "vapi", "signing_secret": VAPI_TOKEN})
    auth = {"authorization": f"Bearer {VAPI_TOKEN}"}
    status = {"message": {"type": "status-update", "status": "in-progress", "call": {"id": "vapi_status_1"}}}
    st, doc, _ = _post(store, hid, status, auth)
    assert st == 200 and doc.get("stored") is False
    web = _vapi_report("vapi_web_1", kind="webCall", phone="")
    st, doc, _ = _post(store, hid, web, auth)
    assert st == 200 and doc.get("stored") is False
    assert _calls(store, tid, "vapi_status_1") == [] and _calls(store, tid, "vapi_web_1") == []


def test_vapi_generated_token_is_shown_once_and_never_listed(owner):
    store, hdr = owner
    _, _, made = _hook(store, hdr, {"name": "Vapi Generated", "voice_provider": "vapi"})
    token = made["signing_secret_once"]
    assert len(token) > 20
    _, listed, _ = api.handle(store, "GET", "/api/v1/connectors", {}, {}, hdr, "127.0.0.1", None)
    assert token not in json.dumps(listed)


def _eleven_header(raw: bytes, secret: str, t: int | None = None, extra_v0: tuple[str, ...] = ()) -> str:
    t = str(t if t is not None else int(time.time()))
    v0 = hmac.new(secret.encode(), t.encode() + b"." + raw, hashlib.sha256).hexdigest()
    return ",".join([f"t={t}", f"v0={v0}", *[f"v0={x}" for x in extra_v0]])


def _eleven_body(call_id="conv_eleven_1", *, kind="post_call_transcription"):
    return {
        "type": kind,
        "event_timestamp": int(time.time()),
        "data": {
            "agent_id": "agent_eleven", "conversation_id": call_id, "status": "done",
            "transcript": [{"role": "user", "message": SECRET_WORDS}],
            "metadata": {"call_duration_secs": 42, "phone_call": {"direction": "outbound", "external_number": CUSTOMER}},
            "analysis": {"transcript_summary": "Booked a site visit for Saturday."},
        },
    }


def test_elevenlabs_checks_the_hmac_header_and_stores_the_transcription(owner):
    store, hdr = owner
    hid, tid, made = _hook(store, hdr, {"name": "ElevenLabs Agent", "voice_provider": "elevenlabs", "signing_secret": ELEVEN_SECRET})
    assert made["inbound_hook"]["auth_mode"] == "elevenlabs_signature"
    assert made["signing_secret_once"] == "", "the ElevenLabs secret is never echoed back"

    body = _eleven_body("conv_eleven_1")
    raw = json.dumps(body).encode()
    st, doc, _ = _post(store, hid, body, {"elevenlabs-signature": _eleven_header(raw, ELEVEN_SECRET)})
    assert st == 200, doc
    act = _calls(store, tid, "conv_eleven_1")[0]
    assert act["direction"] == "out" and act["outcome"] == "answered" and act["duration_sec"] == 42
    assert act["note"] == "Booked a site visit for Saturday."
    assert SECRET_WORDS not in json.dumps(act)
    assert act["actor"].startswith("elevenlabs:")

    # any one of several v0 values may match
    body2 = _eleven_body("conv_eleven_2")
    raw2 = json.dumps(body2).encode()
    st, _, _ = _post(store, hid, body2, {"elevenlabs-signature": _eleven_header(raw2, ELEVEN_SECRET, extra_v0=("00" * 32,))})
    assert st == 200


def test_elevenlabs_refuses_wrong_stale_or_missing_signatures(owner):
    store, hdr = owner
    hid, tid, _ = _hook(store, hdr, {"name": "ElevenLabs Strict", "voice_provider": "elevenlabs", "signing_secret": ELEVEN_SECRET})
    body = _eleven_body("conv_eleven_bad")
    raw = json.dumps(body).encode()
    st, doc, _ = _post(store, hid, body, {"elevenlabs-signature": _eleven_header(raw, "some-other-secret-value")})
    assert st == 401 and doc["error"]["code"] == "INVALID_WEBHOOK_SIGNATURE"
    st, doc, _ = _post(store, hid, body, {"elevenlabs-signature": _eleven_header(raw, ELEVEN_SECRET, t=int(time.time()) - 3600)})
    assert st == 401 and doc["error"]["code"] == "WEBHOOK_TIMESTAMP_EXPIRED"
    st, doc, _ = _post(store, hid, body, {})
    assert st == 401
    assert _calls(store, tid, "conv_eleven_bad") == []


def test_elevenlabs_ignores_other_webhook_types(owner):
    store, hdr = owner
    hid, tid, _ = _hook(store, hdr, {"name": "ElevenLabs Types", "voice_provider": "elevenlabs", "signing_secret": ELEVEN_SECRET})
    body = {"type": "call_initiation_failure", "data": {"agent_id": "agent_eleven", "conversation_id": "conv_fail_1"}}
    raw = json.dumps(body).encode()
    st, doc, _ = _post(store, hid, body, {"elevenlabs-signature": _eleven_header(raw, ELEVEN_SECRET)})
    assert st == 200 and doc.get("stored") is False
    assert _calls(store, tid, "conv_fail_1") == []


BOLNA_TOKEN_QUERY = "token"


def test_bolna_needs_the_token_in_its_address_and_stores_only_terminal_statuses(owner):
    store, hdr = owner
    hid, tid, made = _hook(store, hdr, {"name": "Bolna Agent", "voice_provider": "bolna"})
    token = made["signing_secret_once"]
    assert made["inbound_hook"]["auth_mode"] == "url_token" and len(token) > 20

    def q(value):
        return {BOLNA_TOKEN_QUERY: [value]} if value is not None else {}

    base = {"id": "exec_bolna_1", "agent_id": "agent_bolna", "status": "in-progress", "conversation_duration": 0,
            "user_number": CUSTOMER, "telephony_data": {"call_type": "outbound", "to_number": CUSTOMER}}
    st, doc, _ = _post(store, hid, dict(base), {}, q(token))
    assert st == 200 and doc.get("stored") is False, "in-progress is not a final call event"
    assert _calls(store, tid, "exec_bolna_1") == []

    done = dict(base, id="exec_bolna_2", status="completed", conversation_duration=16,
                summary="Asked about a 3BHK. Will call back Monday.", transcript=SECRET_WORDS)
    st, doc, _ = _post(store, hid, done, {}, q("wrong-token-value"))
    assert st == 401 and doc["error"]["code"] == "INVALID_WEBHOOK_SIGNATURE"
    st, doc, _ = _post(store, hid, done, {}, q(None))
    assert st == 401

    st, doc, _ = _post(store, hid, done, {}, q(token))
    assert st == 200, doc
    act = _calls(store, tid, "exec_bolna_2")[0]
    assert act["direction"] == "out" and act["outcome"] == "answered" and act["duration_sec"] == 16
    assert act["note"].startswith("Asked about a 3BHK")
    assert SECRET_WORDS not in json.dumps(act)

    voicemail = dict(base, id="exec_bolna_3", status="completed", conversation_duration=20, answered_by_voice_mail=True,
                     telephony_data={"call_type": "outbound"})
    _post(store, hid, voicemail, {}, q(token))
    assert _calls(store, tid, "exec_bolna_3")[0]["outcome"] == "voicemail"

    noans = dict(base, id="exec_bolna_4", status="no-answer", conversation_duration=0, telephony_data={"call_type": "outbound"})
    _post(store, hid, noans, {}, q(token))
    assert _calls(store, tid, "exec_bolna_4")[0]["outcome"] == "no_answer"


def test_bolna_call_disconnected_is_not_final(owner):
    store, hdr = owner
    hid, tid, made = _hook(store, hdr, {"name": "Bolna Early", "voice_provider": "bolna"})
    body = {"id": "exec_bolna_5", "status": "call-disconnected", "conversation_duration": 0, "user_number": CUSTOMER}
    st, doc, _ = _post(store, hid, body, {}, {BOLNA_TOKEN_QUERY: [made["signing_secret_once"]]})
    assert st == 200 and doc.get("stored") is False
    assert _calls(store, tid, "exec_bolna_5") == []


def test_custom_voice_agent_maps_its_own_fields_and_uses_hmac(owner):
    store, hdr = owner
    field_map = {"event": "type", "call_id": "session.id", "phone": "caller.number", "direction": "dir",
                 "duration_sec": "result.seconds", "summary": "result.summary"}
    hid, tid, made = _hook(store, hdr, {
        "name": "In-house Agent", "voice_provider": "custom", "auth_mode": "hmac_sha256",
        "signing_secret": CUSTOM_SECRET, "field_map": field_map,
    })
    assert made["inbound_hook"]["voice_provider"] == "custom" and made["inbound_hook"]["auth_mode"] == "hmac_sha256"
    body = {"type": "call.finished", "session": {"id": "sess_77"}, "caller": {"number": CUSTOMER},
            "dir": "inbound", "result": {"seconds": 75, "summary": "Asked for a 3BHK."}}
    raw = json.dumps(body).encode()
    sig = hmac.new(CUSTOM_SECRET.encode(), raw, hashlib.sha256).hexdigest()
    st, doc, _ = _post(store, hid, body, {"x-webhook-signature": sig})
    assert st == 200, doc
    act = _calls(store, tid, "sess_77")[0]
    assert act["direction"] == "in" and act["outcome"] == "answered" and act["duration_sec"] == 75
    assert act["note"] == "Asked for a 3BHK."
    assert act["actor"].startswith("custom:")


def test_custom_voice_agent_without_a_call_id_mapping_is_refused(owner):
    store, hdr = owner
    hid, tid, made = _hook(store, hdr, {
        "name": "No Map", "voice_provider": "custom", "auth_mode": "hmac_sha256",
        "signing_secret": CUSTOM_SECRET, "field_map": {"phone": "caller.number"},
    })
    body = {"caller": {"number": CUSTOMER}}
    raw = json.dumps(body).encode()
    sig = hmac.new(CUSTOM_SECRET.encode(), raw, hashlib.sha256).hexdigest()
    st, doc, _ = _post(store, hid, body, {"x-webhook-signature": sig})
    assert st == 422 and "call id" in doc["error"]["message"]


def test_voice_hook_creation_rules(owner):
    store, hdr = owner
    st, doc, _ = api.handle(store, "POST", "/api/v1/connectors/inbound-hooks", {},
                            {"name": "No key", "voice_provider": "retell"}, hdr, "127.0.0.1", None)
    assert st == 422 and "Retell" in doc["error"]["message"]
    st, doc, _ = api.handle(store, "POST", "/api/v1/connectors/inbound-hooks", {},
                            {"name": "No key", "voice_provider": "elevenlabs"}, hdr, "127.0.0.1", None)
    assert st == 422 and "ElevenLabs" in doc["error"]["message"]
    st, doc, _ = api.handle(store, "POST", "/api/v1/connectors/inbound-hooks", {},
                            {"name": "Bad", "voice_provider": "sipgate"}, hdr, "127.0.0.1", None)
    assert st == 422
    st, doc, _ = api.handle(store, "POST", "/api/v1/connectors/inbound-hooks", {},
                            {"name": "Custom retell", "voice_provider": "custom", "auth_mode": "retell_signature"},
                            hdr, "127.0.0.1", None)
    assert st == 422


def test_voice_presets_are_in_the_catalogue_and_their_hosts_are_allowed():
    for key in ("vapi", "elevenlabs", "bolna"):
        assert conn_mod.PROVIDER_PRESETS[key]["category"] == "voice"
    assert conn_mod.PROVIDER_PRESETS["vapi"]["auth_scheme"] == "bearer"
    assert conn_mod.PROVIDER_PRESETS["elevenlabs"]["auth_header"] == "xi-api-key"
    for url in ("https://api.vapi.ai/call", "https://api.elevenlabs.io/v1/convai/twilio/outbound-call", "https://api.bolna.ai/call"):
        ok, reason = sec.ssrf_check(url)
        assert ok, reason
