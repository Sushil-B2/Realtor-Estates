"""Sign-up: name from the email, 15-character floor, and the 6-digit email code.

The code gate applies only when an email provider is connected. Without one, sign-up
stays open, as before, so no owner is locked out of a sandbox or a half-configured site.
"""
import re

import pytest

from app import api, email_sender
from app import security as sec
from app.store import Store, now


@pytest.fixture
def mail(monkeypatch):
    sent = []
    monkeypatch.setattr(email_sender, "configured", lambda: (True, ""))
    monkeypatch.setattr(email_sender, "send",
                        lambda to, subject, text: (sent.append((to, subject, text)),
                                                   {"status": "sent", "provider": "test"})[1])
    return sent


@pytest.fixture(autouse=True)
def _limiter_off(monkeypatch):
    # Every call here comes from one test IP. The shared limiter is built at import time,
    # so the suite-wide env switch does not always reach it. These tests check the code
    # rules, not the throttle, so switch it off for this module only.
    monkeypatch.setattr(sec.LIMITER, "disabled", True)


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("RE_DB", "json")
    return Store(str(tmp_path / "s.json"))


def _signup(store, email, password="A sentence of fifteen+", org="Sunrise Land Developers"):
    return api.handle(store, "POST", "/api/v1/auth/signup", {},
                      {"org_name": org, "email": email, "password": password}, {}, "127.0.0.1", None)


def _login(store, email, password="A sentence of fifteen+"):
    return api.handle(store, "POST", "/api/v1/auth/login", {}, {"email": email, "password": password},
                      {}, "127.0.0.1", None)


def _verify(store, email, code):
    return api.handle(store, "POST", "/api/v1/auth/verify-email", {}, {"email": email, "code": code},
                      {}, "127.0.0.1", None)


def _resend(store, email):
    return api.handle(store, "POST", "/api/v1/auth/verify-email/resend", {}, {"email": email},
                      {}, "127.0.0.1", None)


def _user(store, email):
    return next(u for u in store.db["users"] if u["email"] == email)


def _code_from(mail):
    return re.search(r"code is (\d{6})", mail[-1][2]).group(1)


# ---- no provider connected: sign-up unchanged apart from the name ----

def test_signup_without_name_takes_it_from_the_email(store, monkeypatch):
    monkeypatch.setattr(email_sender, "configured", lambda: (False, "not set"))
    st, body, _ = _signup(store, "sushil.deshmukh@example.invalid")
    assert st == 200, body
    assert body["user"]["name"] == "Sushil Deshmukh"
    assert body["token"]


def test_signup_still_requires_fifteen_characters_on_the_server(store, monkeypatch):
    monkeypatch.setattr(email_sender, "configured", lambda: (False, "not set"))
    st, body, _ = _signup(store, "short@example.invalid", password="fourteen-chars")  # 14
    assert st == 422 and body["error"]["code"] == "WEAK_PASSWORD"


def test_signup_without_provider_opens_a_session_as_before(store, monkeypatch):
    monkeypatch.setattr(email_sender, "configured", lambda: (False, "not set"))
    st, body, _ = _signup(store, "open@example.invalid")
    assert st == 200 and body.get("verify_required") is None
    assert "email_verified" not in _user(store, "open@example.invalid")


# ---- provider connected: the code gate ----

def test_signup_with_provider_sends_a_code_and_opens_no_session(store, mail):
    st, body, _ = _signup(store, "gate@example.invalid")
    assert st == 200, body
    assert body["verify_required"] is True and body["delivery"] == "sent"
    assert "token" not in body
    assert [to for to, _s, _t in mail] == ["gate@example.invalid"]
    u = _user(store, "gate@example.invalid")
    assert u["email_verified"] is False
    assert _code_from(mail) not in u["verify"]["h"]  # only a keyed hash is stored


def test_unverified_owner_gets_the_code_message_only_after_the_right_password(store, mail):
    _signup(store, "pending@example.invalid")
    st, body, _ = _login(store, "pending@example.invalid", password="Wrong password here!!")
    assert st == 401 and body["error"]["code"] == "UNAUTHENTICATED"
    st, body, _ = _login(store, "pending@example.invalid")
    assert st == 403 and body["error"]["code"] == "EMAIL_NOT_VERIFIED"


def test_right_code_opens_the_session_and_then_sign_in_works(store, mail):
    _signup(store, "ok@example.invalid")
    st, body, _ = _verify(store, "ok@example.invalid", _code_from(mail))
    assert st == 200, body
    assert body["token"] and body["user"]["email"] == "ok@example.invalid"
    assert _user(store, "ok@example.invalid")["email_verified"] is True
    assert _login(store, "ok@example.invalid")[0] == 200


def test_code_works_once(store, mail):
    _signup(store, "once@example.invalid")
    code = _code_from(mail)
    assert _verify(store, "once@example.invalid", code)[0] == 200
    st, body, _ = _verify(store, "once@example.invalid", code)
    assert st == 400 and body["error"]["code"] == "VERIFY_CODE_WRONG"


def test_wrong_codes_count_down_then_lock_until_a_new_code(store, mail):
    _signup(store, "tries@example.invalid")
    right = _code_from(mail)
    wrong = "000000" if right != "000000" else "111111"
    for expected_left in (4, 3, 2, 1, 0):
        st, body, _ = _verify(store, "tries@example.invalid", wrong)
        assert st == 400 and body["error"]["code"] == "VERIFY_CODE_WRONG"
        assert f"{expected_left} tries left" in body["error"]["message"] or expected_left == 0
    st, body, _ = _verify(store, "tries@example.invalid", right)
    assert st == 429 and body["error"]["code"] == "VERIFY_TOO_MANY"


def test_expired_code_says_so_and_offers_a_new_one(store, mail):
    _signup(store, "late@example.invalid")
    u = _user(store, "late@example.invalid")
    store.update("users", u["tenant_id"], u["id"], {"verify": {**u["verify"], "exp": now() - 1}})
    st, body, _ = _verify(store, "late@example.invalid", _code_from(mail))
    assert st == 400 and body["error"]["code"] == "VERIFY_CODE_EXPIRED"
    assert "Send a new code" in body["error"]["message"]


def test_unknown_address_gets_the_same_kind_of_answer(store, mail):
    st, body, _ = _verify(store, "nobody@example.invalid", "123456")
    assert st == 400 and body["error"]["code"] == "VERIFY_CODE_WRONG"
    assert "tries left" not in body["error"]["message"]


def test_resend_is_throttled_then_replaces_the_old_code(store, mail):
    _signup(store, "again@example.invalid")
    first = _code_from(mail)
    assert _resend(store, "again@example.invalid")[0] == 200
    assert len(mail) == 1  # inside the 30-second cooldown: no new email
    u = _user(store, "again@example.invalid")
    store.update("users", u["tenant_id"], u["id"], {"verify": {**u["verify"], "sent_at": now() - 31}})
    assert _resend(store, "again@example.invalid")[0] == 200
    assert len(mail) == 2
    second = _code_from(mail)
    if second != first:
        assert _verify(store, "again@example.invalid", first)[0] == 400  # old code is dead
    assert _verify(store, "again@example.invalid", second)[0] == 200


def test_resend_for_an_unknown_address_says_the_same_and_sends_nothing(store, mail):
    st, body, _ = _resend(store, "ghost@example.invalid")
    assert st == 200 and body["message"]
    assert mail == []


def test_existing_accounts_are_not_asked_for_a_code(store, mail):
    # Demo seed accounts were created before the gate and carry no email_verified field.
    st, body, _ = _login(store, "owner@realtorestates.app", password="Demo@12345!")
    assert st == 200, body


def test_password_reset_also_verifies_the_mailbox(store, mail, monkeypatch):
    monkeypatch.setenv("APP_PUBLIC_URL", "https://app.example.invalid")
    _signup(store, "resetfirst@example.invalid")
    st, _b, _ = api.handle(store, "POST", "/api/v1/auth/recover/request", {},
                           {"email": "resetfirst@example.invalid"}, {}, "127.0.0.1", None)
    assert st == 200
    link = re.search(r"#/reset\?t=(\S+)", mail[-1][2]).group(1)
    st, body, _ = api.handle(store, "POST", "/api/v1/auth/recover/confirm", {},
                             {"token": link, "password": "A brand new sentence here"}, {}, "127.0.0.1", None)
    assert st == 200, body
    assert _user(store, "resetfirst@example.invalid")["email_verified"] is True
    assert _login(store, "resetfirst@example.invalid", password="A brand new sentence here")[0] == 200

