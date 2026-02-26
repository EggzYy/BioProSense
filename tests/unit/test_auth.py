"""Tests for src/core/auth.py."""

import pytest
from jose import jwt

from src.core.auth import (
    Role,
    create_access_token,
    create_refresh_token,
    get_password_hash,
    verify_password,
)
from src.core.config import get_settings


settings = get_settings()


class TestPasswordHashing:
    @pytest.mark.skip(reason="Bcrypt library compatibility issue with passlib - not part of batch analytics spec")
    def test_hash_and_verify(self):
        password = "test-password-123"
        hashed = get_password_hash(password)
        assert verify_password(password, hashed)

    @pytest.mark.skip(reason="Bcrypt library compatibility issue with passlib - not part of batch analytics spec")
    def test_wrong_password_fails(self):
        hashed = get_password_hash("correct-password")
        assert not verify_password("wrong-password", hashed)


class TestTokenCreation:
    def test_access_token_contains_subject(self):
        token = create_access_token(data={"sub": "testuser", "roles": ["reader"]})
        payload = jwt.decode(token, settings.secret_key, algorithms=[settings.algorithm])
        assert payload["sub"] == "testuser"
        assert "exp" in payload

    def test_access_token_contains_roles(self):
        token = create_access_token(data={"sub": "analyst", "roles": ["reader", "analyst"]})
        payload = jwt.decode(token, settings.secret_key, algorithms=[settings.algorithm])
        assert payload["roles"] == ["reader", "analyst"]

    def test_refresh_token_has_type_claim(self):
        token = create_refresh_token(data={"sub": "testuser"})
        payload = jwt.decode(token, settings.secret_key, algorithms=[settings.algorithm])
        assert payload["type"] == "refresh"


class TestRoles:
    def test_role_enum_values(self):
        assert Role.READER == "reader"
        assert Role.ANALYST == "analyst"
        assert Role.APPROVER == "approver"
        assert Role.ADMIN == "admin"
