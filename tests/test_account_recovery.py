"""Forgot-password flow (email link, single-use, 15-character floor, MFA gate).

Synthetic data only: every address is @example.invalid.
"""
import pytest

from app import api, email_sender, security
from app import account_recovery as rec
from app.store import Store, now

PW_OLD = "Original-Owner-Pass1"
PW_NEW = "A new sentence that is long"  # 25 characters


def _ctx(store, path, body):
    return api.Ctx(store, "POST", path, {}, body, {}, "127.0.0.1")


def _signup(store, email):
    api.auth_signup(_ctx(store, "/api/v1/auth/signup", {
        "org_name": "Synthetic Workspace", "name": "Test Owner",
        "email": email, "password": PW_OLD,
    }))
    return next(u for u in store.db["users"] if u["email"] == email)


@pytest.fixture
def sender(monkeypatch):
    """Pretend an email provider is connected and capture what would be sent."""
    sent = []
    monkeypatch.setattr(email_sender, "configured", lambda: (True, ""))
    monkeypatch.setattr(email_sender, "send",
                        lambda to, subject, text: (sent.append((to, subject, text)),
                                                   {"status": "sent", "provider": "test"})[1])
    monkeypatch.setenv("APP_PUBLIC_URL", "https://app.example.invalid")
    return sent


def _token_from(sent):
    text = sent[-1][2]
    return text.split("#/reset?t=", 1)[1].split()[0]


def _request(store, email):
    return api.auth_recover_request(_ctx(store, "/api/v1/auth/recover/request", {"email": email}))


def _confirm(store, token, password=PW_NEW, **extra):
    body = {"token": token, "password": password, **extra}
    return api.auth_recover_confirm(_ctx(store, "/api/v1/auth/recover/confirm", body))


def test_not_sent_when_no_provider_connected(tmp_path, monkeypatch):
    monkeypatch.delenv("EMAIL_PROVIDER", raising=False)
    monkeypatch.setenv("APP_PUBLIC_URL", "https://app.example.invalid")
    store = Store(str(tmp_path / "s.json"))
    user = _signup(store, "owner-a@example.invalid")
    out = _request(store, "owner-a@example.invalid")
    assert out["delivery"] == "not_sent"
    assert "Not sent" in out["message"]
    assert not (next(u for u in store.db["users"] if u["id"] == user["id"]).get("reset") or {}).get("h")


def test_answer_is_the_same_for_known_and_unknown_addresses(tmp_path, sender):
    store = Store(str(tmp_path / "s.json"))
    _signup(store, "owner-b@example.invalid")
    known = _request(store, "owner-b@example.invalid")
    unknown = _request(store, "nobody@example.invalid")
    assert known == unknown
    assert [to for to, _s, _t in sender] == ["owner-b@example.invalid"]


def test_link_is_single_use(tmp_path, sender):
    store = Store(str(tmp_path / "s.json"))
    _signup(store, "owner-c@example.invalid")
    _request(store, "owner-c@example.invalid")
    token = _token_from(sender)
    assert _confirm(store, token)["ok"] is True
    with pytest.raises(api.ApiError) as exc:
        _confirm(store, token)
    assert exc.value.code == "RESET_LINK_USED"


def test_new_request_replaces_older_link(tmp_path, sender):
    store = Store(str(tmp_path / "s.json"))
    _signup(store, "owner-d@example.invalid")
    _request(store, "owner-d@example.invalid")
    first = _token_from(sender)
    _request(store, "owner-d@example.invalid")
    second = _token_from(sender)
    assert first != second
    with pytest.raises(api.ApiError):
        _confirm(store, first)
    assert _confirm(store, second)["ok"] is True


def test_expired_link_is_refused(tmp_path, sender):
    store = Store(str(tmp_path / "s.json"))
    user = _signup(store, "owner-e@example.invalid")
    _request(store, "owner-e@example.invalid")
    token = _token_from(sender)
    store.update("users", user["tenant_id"], user["id"], {"reset": {**next(
        u for u in store.db["users"] if u["id"] == user["id"])["reset"], "exp": now() - 1}})
    with pytest.raises(api.ApiError) as exc:
        _confirm(store, token)
    assert exc.value.code == "RESET_LINK_EXPIRED"


def test_fourteen_characters_refused_and_link_stays_valid(tmp_path, sender):
    store = Store(str(tmp_path / "s.json"))
    _signup(store, "owner-f@example.invalid")
    _request(store, "owner-f@example.invalid")
    token = _token_from(sender)
    with pytest.raises(api.ApiError) as exc:
        _confirm(store, token, password="Abcdefgh1234!a")  # 14
    assert exc.value.code == "RESET_PASSWORD_SHORT"
    assert _confirm(store, token)["ok"] is True  # the same link still works


def test_password_is_changed_and_sessions_end(tmp_path, sender):
    store = Store(str(tmp_path / "s.json"))
    user = _signup(store, "owner-g@example.invalid")
    _request(store, "owner-g@example.invalid")
    _confirm(store, _token_from(sender))
    after = next(u for u in store.db["users"] if u["id"] == user["id"])
    assert security.verify_password(PW_NEW, after["password_hash"])
    assert not security.verify_password(PW_OLD, after["password_hash"])
    assert after["failed_attempts"] == 0 and after["locked_until"] == 0


def test_mfa_owner_must_send_a_code(tmp_path, sender):
    from app import totp as totpmod
    store = Store(str(tmp_path / "s.json"))
    user = _signup(store, "owner-h@example.invalid")
    secret = totpmod.new_secret()
    aad = f"mfa:{user['tenant_id']}:{user['id']}"
    store.update("users", user["tenant_id"], user["id"],
                 {"mfa_enrolled": True, "mfa_secret": security.seal(secret, aad=aad)})
    _request(store, "owner-h@example.invalid")
    token = _token_from(sender)
    with pytest.raises(api.ApiError) as exc:
        _confirm(store, token)
    assert exc.value.code == "RESET_CODE_REQUIRED"
    wrong = "000000" if totpmod.totp(secret) != "000000" else "111111"
    with pytest.raises(api.ApiError) as exc:
        _confirm(store, token, code=wrong)
    assert exc.value.code == "RESET_CODE_WRONG"
    assert "authenticator" in exc.value.message
    assert _confirm(store, token, code=totpmod.totp(secret))["ok"] is True


def test_neon_mode_disables_local_reset(tmp_path, monkeypatch):
    monkeypatch.setenv("RE_AUTH_MODE", "neon")
    store = Store(str(tmp_path / "s.json"))
    with pytest.raises(api.ApiError) as exc:
        _request(store, "owner-i@example.invalid")
    assert exc.value.status == 403 and exc.value.code == "LOCAL_AUTH_DISABLED"


def test_sender_says_what_is_missing_and_never_shows_secrets(monkeypatch):
    monkeypatch.setenv("EMAIL_PROVIDER", "resend")
    monkeypatch.delenv("RESEND_API_KEY", raising=False)
    monkeypatch.setenv("EMAIL_FROM", "no-reply@example.invalid")
    ready, why = email_sender.configured()
    assert ready is False and "RESEND_API_KEY" in why
    monkeypatch.setenv("EMAIL_PROVIDER", "smtp")
    monkeypatch.delenv("SMTP_HOST", raising=False)
    ready, why = email_sender.configured()
    assert ready is False and "SMTP_HOST" in why
    monkeypatch.setenv("EMAIL_PROVIDER", "")
    assert email_sender.send("a@example.invalid", "s", "t")["status"] == "not_sent"


def test_failed_send_reports_class_name_only(monkeypatch):
    monkeypatch.setenv("EMAIL_PROVIDER", "resend")
    monkeypatch.setenv("EMAIL_FROM", "no-reply@example.invalid")
    monkeypatch.setenv("RESEND_API_KEY", "re_SECRET_VALUE_DO_NOT_LEAK")

    def boom(*_a, **_k):
        raise ConnectionError("network down")
    monkeypatch.setattr(email_sender, "_send_resend", boom)
    out = email_sender.send("a@example.invalid", "s", "t")
    assert out == {"status": "failed", "provider": "resend", "reason": "ConnectionError"}
    assert "re_SECRET" not in repr(out)


def test_token_hash_is_stored_not_the_token(tmp_path, sender):
    store = Store(str(tmp_path / "s.json"))
    _signup(store, "owner-j@example.invalid")
    _request(store, "owner-j@example.invalid")
    token = _token_from(sender)
    stored = next(u for u in store.db["users"] if u["email"] == "owner-j@example.invalid")["reset"]
    assert stored["h"] == rec.token_hash(token)
    assert token not in repr(store.db["users"])
