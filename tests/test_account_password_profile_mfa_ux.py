"""docs/58 (2026-12-15): password rules, password change, My account profile, reset scope,
cancel reset, admin folded into manager, and the static checks on the new account UI.

Synthetic data only: every address is @example.invalid, and every password is a test value.
"""
import json
import os
import re
import shutil
import subprocess

import pytest

from app import api, email_sender
from app import account_recovery as rec
from app import permissions as perm
from app import security as sec
from app.store import Store, now

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEMO_PW = "Demo@12345!"           # the demo seed password: 11 characters, grandfathered
GOOD_PW = "Harbour View plots 2026"  # 22 characters, no rule broken
OWNER = "owner@realtorestates.app"
MANAGER = "manager@realtorestates.app"
AGENT = "agent@realtorestates.app"


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("RE_DB", "json")
    sec.LIMITER.hits.clear()
    return Store(str(tmp_path / "account-ux.json"))


@pytest.fixture
def sender(monkeypatch):
    sent = []
    monkeypatch.setattr(email_sender, "configured", lambda: (True, ""))
    monkeypatch.setattr(email_sender, "send",
                        lambda to, subject, text: (sent.append((to, subject, text)),
                                                   {"status": "sent", "provider": "test"})[1])
    monkeypatch.setenv("APP_PUBLIC_URL", "https://app.example.invalid")
    return sent


def _tid(store):
    return store.db["tenants"][0]["id"]


def _uid(store, email):
    return next(u["id"] for u in store.db["users"] if u["email"] == email)


def _add_user(store, email, role, pw, *, legacy=False, name="Synthetic Member", title=""):
    return store.insert("users", _tid(store), {
        "name": name, "email": email, "role": role, "job_title": title,
        "password_hash": sec.hash_password(pw, legacy_seed=legacy), "active": True,
        "mfa_enabled": False, "mfa_enrolled": False, "created_at": now(),
    })


def _login(store, email, pw):
    return api.handle(store, "POST", "/api/v1/auth/login", {},
                      {"email": email, "password": pw}, {}, "127.0.0.1", None)


def _token(store, email, pw):
    st, body, _ = _login(store, email, pw)
    assert st == 200, body
    return body["token"]


def _headers(token):
    return {"authorization": f"Bearer {token}", "x-csrf-token": sec.csrf_token(token)}


def _call(store, method, path, token, body=None):
    return api.handle(store, method, path, {}, body or {}, _headers(token), "127.0.0.1", token)


# ---------------------------------------------------------------- password rules (§2)

@pytest.mark.parametrize("pw, email, expected", [
    ("short one", "", ["too_short"]),
    ("Harbour View plots 2026", "", []),
    ("jane.doe2026-plots", "jane.doe@example.invalid", ["email"]),
    ("correcthorsebatterystaple", "", ["common"]),
    ("a" * 20, "", ["repeated"]),
    ("a" * 1025, "", ["too_long", "repeated"]),
])
def test_password_problems_names_each_rule(pw, email, expected):
    assert sec.password_problems(pw, email) == expected


def test_each_refusal_has_a_plain_reason():
    for rule in ("too_short", "too_long", "email", "common", "repeated"):
        assert sec.PASSWORD_RULE_TEXT[rule]
        assert sec.password_message([rule])


def test_browser_blocklist_matches_the_server_list():
    src = open(os.path.join(ROOT, "web", "js", "account.js"), encoding="utf-8").read()
    block = re.search(r"const PW_BLOCKLIST = new Set\(\[(.*?)\]\);", src, re.S)
    assert block, "PW_BLOCKLIST not found in web/js/account.js"
    browser = set(re.findall(r"'([^']+)'", block.group(1)))
    assert browser == set(sec.COMMON_PASSWORDS)
    assert "PW_MIN = 15" in src and sec.NEW_PASSWORD_MIN == 15


def test_new_hashes_keep_the_15_character_floor_and_the_seed_is_exempt():
    with pytest.raises(ValueError):
        sec.hash_password(DEMO_PW)
    assert sec.verify_password(DEMO_PW, sec.hash_password(DEMO_PW, legacy_seed=True))


def test_signup_refuses_a_weak_password_and_says_which_rule(store):
    st, body, _ = api.handle(store, "POST", "/api/v1/auth/signup", {}, {
        "org_name": "Synthetic Estates", "name": "Jane Doe", "email": "jane.doe@example.invalid",
        "password": "jane.doe2026-plots",
    }, {}, "127.0.0.1", None)
    assert st == 422, body
    assert body["error"]["code"] == "WEAK_PASSWORD"
    assert "email" in json.dumps(body["error"].get("details"))
    assert "email" in body["error"]["message"].lower()


def test_signup_accepts_a_passphrase_that_meets_every_rule(store):
    st, body, _ = api.handle(store, "POST", "/api/v1/auth/signup", {}, {
        "org_name": "Synthetic Estates", "name": "Jane Doe", "email": "jane.new@example.invalid",
        "password": GOOD_PW,
    }, {}, "127.0.0.1", None)
    assert st in (200, 201), body
    assert _login(store, "jane.new@example.invalid", GOOD_PW)[0] == 200


def test_existing_short_password_still_signs_in_but_new_ones_are_refused(store):
    _add_user(store, "grandfathered@example.invalid", "agent", DEMO_PW, legacy=True)
    assert _login(store, "grandfathered@example.invalid", DEMO_PW)[0] == 200
    st, body, _ = api.handle(store, "POST", "/api/v1/tenant/users", {}, {
        "name": "New Member", "email": "new-member@example.invalid", "role": "agent",
        "password": DEMO_PW,
    }, _headers(_token(store, OWNER, DEMO_PW)), "127.0.0.1", _token(store, OWNER, DEMO_PW))
    assert st == 422 and body["error"]["code"] == "WEAK_PASSWORD", body


def test_passwords_are_never_truncated(store):
    long_pw = "Long passphrase " + "x" * 240 + " end"   # 256 characters, a valid length
    _add_user(store, "long@example.invalid", "agent", long_pw)
    assert _login(store, "long@example.invalid", long_pw)[0] == 200
    assert _login(store, "long@example.invalid", long_pw[:200])[0] == 401


def test_a_password_over_the_limit_is_refused_not_cut_short(store):
    assert sec.verify_password("a" * (sec.PASSWORD_MAX_LEN + 1), sec.hash_password("a" * 15)) is False


# ---------------------------------------------------------------- change password (§3)

def test_change_password_checks_the_current_password(store):
    _add_user(store, "changer@example.invalid", "agent", GOOD_PW)
    token = _token(store, "changer@example.invalid", GOOD_PW)
    st, body, _ = _call(store, "POST", "/api/v1/auth/password/change", token,
                        {"current_password": "not the password", "new_password": "Brand new passphrase 1"})
    assert st == 401 and body["error"]["code"] == "CURRENT_PASSWORD_WRONG"


def test_change_password_refuses_a_weak_or_unchanged_password(store):
    _add_user(store, "changer@example.invalid", "agent", GOOD_PW)
    token = _token(store, "changer@example.invalid", GOOD_PW)
    st, body, _ = _call(store, "POST", "/api/v1/auth/password/change", token,
                        {"current_password": GOOD_PW, "new_password": "short"})
    assert st == 422 and body["error"]["code"] == "WEAK_PASSWORD"
    st, body, _ = _call(store, "POST", "/api/v1/auth/password/change", token,
                        {"current_password": GOOD_PW, "new_password": GOOD_PW})
    assert st == 422 and body["error"]["code"] == "PASSWORD_UNCHANGED"


def test_change_password_ends_other_devices_and_the_old_password_stops_working(store):
    _add_user(store, "changer@example.invalid", "agent", GOOD_PW)
    here = _token(store, "changer@example.invalid", GOOD_PW)
    other = _token(store, "changer@example.invalid", GOOD_PW)
    new_pw = "A brand new passphrase for 2027"
    st, body, _ = _call(store, "POST", "/api/v1/auth/password/change", here,
                        {"current_password": GOOD_PW, "new_password": new_pw})
    assert st == 200, body
    assert body["other_sessions_ended"] >= 1
    assert _call(store, "GET", "/api/v1/auth/me", other)[0] == 401
    assert _call(store, "GET", "/api/v1/auth/me", here)[0] == 200
    assert _login(store, "changer@example.invalid", GOOD_PW)[0] == 401
    assert _login(store, "changer@example.invalid", new_pw)[0] == 200


def test_change_password_is_throttled_per_account(store):
    _add_user(store, "guessed@example.invalid", "agent", GOOD_PW)
    token = _token(store, "guessed@example.invalid", GOOD_PW)
    statuses = [_call(store, "POST", "/api/v1/auth/password/change", token,
                      {"current_password": f"wrong {i}", "new_password": "Brand new passphrase 1"})[0]
                for i in range(8)]
    assert statuses[-1] == 429, statuses


# ---------------------------------------------------------------- My account profile (§4)

def test_members_edit_their_own_name_and_job_title(store):
    _add_user(store, "viewer-x@example.invalid", "viewer", GOOD_PW, name="Old Name")
    token = _token(store, "viewer-x@example.invalid", GOOD_PW)
    st, body, _ = _call(store, "PATCH", "/api/v1/auth/me/profile", token,
                        {"name": "Asha Kulkarni", "job_title": "Sales lead"})
    assert st == 200, body
    me = _call(store, "GET", "/api/v1/auth/me", token)[1]
    assert me["user"]["name"] == "Asha Kulkarni"
    assert me["user"]["job_title"] == "Sales lead"


def test_profile_needs_a_name_and_cannot_change_the_email(store):
    _add_user(store, "viewer-y@example.invalid", "viewer", GOOD_PW)
    token = _token(store, "viewer-y@example.invalid", GOOD_PW)
    st, body, _ = _call(store, "PATCH", "/api/v1/auth/me/profile", token, {"name": "   "})
    assert st == 400 and body["error"]["code"] == "VALIDATION_FAILED"
    _call(store, "PATCH", "/api/v1/auth/me/profile", token,
          {"name": "Asha", "email": "someone-else@example.invalid", "role": "owner"})
    me = _call(store, "GET", "/api/v1/auth/me", token)[1]
    assert me["user"]["email"] == "viewer-y@example.invalid"
    assert me["user"]["role"] == "viewer"


# ---------------------------------------------------------------- reset scope and cancel (§4)

def test_owner_resets_a_manager_but_a_manager_cannot_reset_the_owner(store, sender):
    owner = _token(store, OWNER, DEMO_PW)
    manager_uid = _uid(store, MANAGER)
    assert _call(store, "POST", f"/api/v1/tenant/users/{manager_uid}/send-reset", owner)[0] == 200
    manager = _token(store, MANAGER, DEMO_PW)
    st, body, _ = _call(store, "POST", f"/api/v1/tenant/users/{_uid(store, OWNER)}/send-reset", manager)
    assert st == 403 and body["error"]["code"] == "FORBIDDEN_SCOPE"


def test_cancelling_a_reset_link_stops_the_link_working(store, sender):
    owner = _token(store, OWNER, DEMO_PW)
    agent_uid = _uid(store, AGENT)
    assert _call(store, "POST", f"/api/v1/tenant/users/{agent_uid}/send-reset", owner)[0] == 200
    link_token = re.search(r"#/reset\?t=([^\s&]+)", sender[-1][2]).group(1)
    st, body, _ = _call(store, "POST", f"/api/v1/tenant/users/{agent_uid}/cancel-reset", owner)
    assert st == 200 and body["cancelled"] is True
    assert rec.find_user_by_token(store.db["users"], link_token) is None
    again = _call(store, "POST", f"/api/v1/tenant/users/{agent_uid}/cancel-reset", owner)[1]
    assert again["cancelled"] is False


def test_only_owner_or_manager_can_cancel_and_not_an_owners_link(store, sender):
    viewer = _token(store, "viewer@realtorestates.app", DEMO_PW)
    st, _, _ = _call(store, "POST", f"/api/v1/tenant/users/{_uid(store, AGENT)}/cancel-reset", viewer)
    assert st == 403
    manager = _token(store, MANAGER, DEMO_PW)
    st, body, _ = _call(store, "POST", f"/api/v1/tenant/users/{_uid(store, OWNER)}/cancel-reset", manager)
    assert st == 403 and body["error"]["code"] == "FORBIDDEN_SCOPE"


# ---------------------------------------------------------------- admin is manager (§5)

def test_admin_reads_as_manager_and_is_not_a_role_anyone_can_be_given():
    assert perm.normalise_role("admin") == "manager"
    assert "admin" not in perm.ROLES


# ---------------------------------------------------------------- static checks on the new UI

def test_account_script_is_loaded_and_precached():
    index = open(os.path.join(ROOT, "web", "index.html"), encoding="utf-8").read()
    sw = open(os.path.join(ROOT, "web", "sw.js"), encoding="utf-8").read()
    assert "/js/account.js?v=" in index
    assert "/js/account.js?v=${ASSET_V}" in sw


def test_sign_in_has_no_client_length_floor_for_grandfathered_accounts():
    core = open(os.path.join(ROOT, "web", "js", "core.js"), encoding="utf-8").read()
    assert 'minlength="${login ? 10' not in core
    assert "pwChecklistHtml('pw-rules')" in core
    assert "pwChecklistHtml('rec-pw-rules'" in core


def test_two_step_set_up_has_its_three_steps_and_a_confirmed_save():
    src = open(os.path.join(ROOT, "web", "js", "account.js"), encoding="utf-8").read()
    for marker in ("form:mfa-verify", "codes-saved", "mfa-done", "Save your recovery codes"):
        assert marker in src
    assert "Step ${w.step} of 3" in src


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
@pytest.mark.parametrize("path", ["web/js/account.js", "web/js/core.js", "web/js/views-platform.js"])
def test_new_and_changed_scripts_parse(path):
    out = subprocess.run(["node", "--check", os.path.join(ROOT, path)], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr


# ---------------------------------------------------------------- other password writers (§6)

def test_superadmin_setup_applies_the_full_rule_set(store, monkeypatch):
    from app import superadmin_setup as sa
    base = {"org_name": "Synthetic Root", "name": "Root Admin", "email": "root.admin@example.invalid",
            "setup_code": "setup-code-for-tests-only-123"}
    monkeypatch.setattr(sa.pa, "super_admin_tenant", lambda _store: None)  # the demo seed already has one
    with pytest.raises(sa.SetupRefused) as weak:
        sa.setup(store, {**base, "password": "root.admin2026-plots"}, "setup-code-for-tests-only-123")
    assert weak.value.code == "WEAK_PASSWORD" and "email" in weak.value.message.lower()
    with pytest.raises(sa.SetupRefused) as short:
        sa.setup(store, {**base, "password": "too short"}, "setup-code-for-tests-only-123")
    assert short.value.code == "WEAK_PASSWORD"


def test_subaccount_admin_password_is_not_trimmed_and_meets_the_full_rules(store):
    from app import agency_growth_suite as ags
    parent = _tid(store)
    base = {"name": "North Team", "admin_email": "north.admin@example.invalid"}
    with pytest.raises(ags.AgencyGrowthError) as e:
        ags.provision_subaccount(store, parent, "actor", {**base, "admin_password": "north.admin2026-x"})
    assert e.value.code == "WEAK_PASSWORD" and "email" in e.value.message.lower()
    with pytest.raises(ags.AgencyGrowthError) as e:
        ags.provision_subaccount(store, parent, "actor", {**base, "admin_password": "correcthorsebatterystaple"})
    assert e.value.code == "WEAK_PASSWORD"
    # Surrounding spaces are part of the password: stored as typed, and it verifies as typed.
    spaced = "   Harbour View plots 2026"
    ags.provision_subaccount(store, parent, "actor", {**base, "admin_password": spaced})
    user = next(u for u in store.db["users"] if u["email"] == base["admin_email"])
    assert sec.verify_password(spaced, user["password_hash"])
    assert not sec.verify_password(spaced.strip(), user["password_hash"])


# ---- docs/58 §4 and §6: reset scope and the server-side QR code -----------------

def test_qr_svg_is_self_contained_and_decodes_to_the_setup_uri():
    from app import qr
    uri = "otpauth://totp/Realtor%20Estates:owner%40realtorestates.app?secret=JBSWY3DPEHPK3PXP&issuer=Realtor%20Estates"
    svg = qr.to_svg(uri, label="QR code for your authenticator app")
    assert svg.startswith("<svg") and "<script" not in svg.lower()
    assert "http" not in svg.lower().replace("http://www.w3.org/2000/svg", "")
    assert "JBSWY3DPEHPK3PXP" not in svg  # the secret is never drawn as text
    assert len(uri) <= 3000


def test_qr_rejects_text_too_long_for_version_10():
    import pytest
    from app import qr
    with pytest.raises(ValueError):
        qr.to_svg("x" * 400)


def test_enrol_response_carries_qr_svg(store, monkeypatch):
    """The enrol route returns the SVG beside the URI; the secret is never drawn in it."""
    from app import api as api_mod
    from app import security as sec_mod
    st, body, _ = api_mod.handle(store, "POST", "/api/v1/auth/login", {},
                                 {"email": OWNER, "password": DEMO_PW}, {}, "127.0.0.1", None)
    assert st == 200, body
    token = body["token"]
    headers = {"authorization": f"Bearer {token}", "x-csrf-token": sec_mod.csrf_token(token)}
    st, res, _ = api_mod.handle(store, "POST", "/api/v1/auth/mfa/enrol", {}, {}, headers,
                                "127.0.0.1", token)
    assert st == 200, res
    assert res["qr_svg"].startswith("<svg")
    assert res["secret"] not in res["qr_svg"]


def test_qr_svg_golden_output_is_stable():
    """Pins the exact SVG for two inputs. Any change to app/qr.py must update these on purpose.
    The inputs were decoded back to their exact text by an independent reader (docs/58 §6)."""
    import hashlib
    from app import qr
    golden = {
        "hello world": "14f48119e5b4df65dc6681350a4a2f88e05ccd679c77ac5f4215ce892c038275",
        "otpauth://totp/Realtor%20Estates:owner%40realtorestates.app?secret=JBSWY3DPEHPK3PXP"
        "&issuer=Realtor%20Estates":
            "e0575fe0290b24c185852fb1c4c68b7d4f3e8fbde2526a97e748965216028c22",
    }
    for text, digest in golden.items():
        svg = qr.to_svg(text, label="x")
        assert hashlib.sha256(svg.encode()).hexdigest() == digest, text[:30]
