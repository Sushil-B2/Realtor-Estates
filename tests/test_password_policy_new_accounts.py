"""NIST SP 800-63B-4: 15-character minimum for new accounts (user decision, 2026-11-17).

Synthetic data only. Demo seed accounts keep their existing passwords (demo login stays).
"""
import pytest

from app import api, security, superadmin_setup
from app.store import Store


def _signup(store, password):
    ctx = api.Ctx(
        store, "POST", "/api/v1/auth/signup", {},
        {"org_name": "Synthetic Workspace", "name": "Test Owner",
         "email": f"owner-{len(password)}@example.invalid", "password": password},
        {}, "127.0.0.1",
    )
    return api.auth_signup(ctx)


def test_minimum_is_fifteen():
    assert security.NEW_PASSWORD_MIN == 15
    assert superadmin_setup.MIN_PASSWORD == 15


def test_signup_rejects_fourteen_characters(tmp_path):
    store = Store(str(tmp_path / "s.json"))
    with pytest.raises(api.ApiError) as exc:
        _signup(store, "Abcdefgh1234!a")  # 14 characters
    assert exc.value.status == 422
    assert "at least 15 characters" in str(exc.value.message) or "at least 15 characters" in repr(exc.value)


def test_signup_accepts_fifteen_characters(tmp_path):
    store = Store(str(tmp_path / "s.json"))
    result = _signup(store, "Abcdefgh1234!ab")  # 15 characters
    assert result["user"]["email"].endswith("@example.invalid")


def test_demo_seed_hash_still_accepts_existing_demo_password():
    # Demo accounts are seeded with "Demo@12345!" (11 characters). The seed passes
    # legacy_seed=True; a new account with the same password is refused (docs/58 §2).
    stored = security.hash_password("Demo@12345!", legacy_seed=True)
    assert security.verify_password("Demo@12345!", stored)
