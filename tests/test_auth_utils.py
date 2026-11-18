"""
Unit tests for auth_utils.py.
Requires a Flask app context for JWT operations.
"""
import time

import pytest


# CSRF token tests

class TestCsrfToken:

    def test_generate_csrf_token_returns_string(self):
        from core.auth_utils import generate_csrf_token
        token = generate_csrf_token()
        assert isinstance(token, str)
        assert len(token) > 20

    def test_generate_csrf_token_unique(self):
        from core.auth_utils import generate_csrf_token
        tokens = {generate_csrf_token() for _ in range(50)}
        assert len(tokens) == 50  # All generated tokens must be unique

    def test_generate_csrf_token_urlsafe(self):
        """Token must be URL-safe and contain only A-Za-z0-9-_ characters."""
        from core.auth_utils import generate_csrf_token
        token = generate_csrf_token()
        allowed = set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_")
        assert set(token).issubset(allowed)


# Token creation tests (requires app context)

class TestTokenCreation:

    def test_create_tokens_returns_all_keys(self, app):
        from core.auth_utils import create_tokens_for_user
        with app.app_context():
            result = create_tokens_for_user(user_id=1, role="candidate")

        assert "access_token" in result
        assert "refresh_token" in result
        assert "csrf_token" in result
        assert "expires_in" in result

    def test_access_token_is_string(self, app):
        from core.auth_utils import create_tokens_for_user
        with app.app_context():
            result = create_tokens_for_user(user_id=1, role="candidate")
        assert isinstance(result["access_token"], str)
        assert result["access_token"].count(".") == 2  # Standard JWT has 3 parts

    def test_refresh_token_is_string(self, app):
        from core.auth_utils import create_tokens_for_user
        with app.app_context():
            result = create_tokens_for_user(user_id=1, role="candidate")
        assert isinstance(result["refresh_token"], str)
        assert result["refresh_token"].count(".") == 2

    def test_expires_in_is_seconds(self, app):
        """expires_in = JWT_ACCESS_TOKEN_EXPIRES_MINUTES * 60"""
        from core.auth_utils import create_tokens_for_user
        from core.config import settings
        with app.app_context():
            result = create_tokens_for_user(user_id=1, role="candidate")
        expected = settings.JWT_ACCESS_TOKEN_EXPIRES_MINUTES * 60
        assert result["expires_in"] == expected

    def test_tokens_unique_per_call(self, app):
        """Calling twice produces distinct tokens due to unique JTI claims."""
        from core.auth_utils import create_tokens_for_user
        with app.app_context():
            r1 = create_tokens_for_user(user_id=1, role="candidate")
            time.sleep(1.1)  # Wait for iat timestamp to change
            r2 = create_tokens_for_user(user_id=1, role="candidate")
        assert r1["access_token"] != r2["access_token"]
        assert r1["refresh_token"] != r2["refresh_token"]


# Token decode tests

class TestTokenDecode:

    def test_decode_valid_token(self, app):
        from core.auth_utils import create_tokens_for_user, decode_token_payload
        with app.app_context():
            tokens = create_tokens_for_user(user_id=42, role="employer")
            payload = decode_token_payload(tokens["access_token"])

        assert payload is not None
        assert payload["sub"] == "42"
        assert payload["role"] == "employer"
        assert payload["type"] == "access"

    def test_decode_refresh_token(self, app):
        from core.auth_utils import create_tokens_for_user, decode_token_payload, is_token_type_refresh
        with app.app_context():
            tokens = create_tokens_for_user(user_id=1, role="candidate")
            payload = decode_token_payload(tokens["refresh_token"])

        assert payload is not None
        assert payload["type"] == "refresh"
        assert is_token_type_refresh(payload) is True

    def test_decode_invalid_token(self):
        from core.auth_utils import decode_token_payload
        assert decode_token_payload("invalid.token.here") is None

    def test_decode_empty_token(self):
        from core.auth_utils import decode_token_payload
        assert decode_token_payload("") is None


# Token inspection helper tests

class TestTokenHelpers:

    def test_get_ttl_seconds_returns_positive(self, app):
        from core.auth_utils import create_tokens_for_user, get_token_ttl_seconds
        with app.app_context():
            tokens = create_tokens_for_user(user_id=1, role="candidate")
            ttl = get_token_ttl_seconds(tokens["access_token"])

        # Access token expires in 15 minutes, so TTL should be between 800 and 900 seconds
        assert 800 < ttl <= 900

    def test_get_ttl_seconds_refresh_token(self, app):
        from core.auth_utils import create_tokens_for_user, get_token_ttl_seconds
        with app.app_context():
            tokens = create_tokens_for_user(user_id=1, role="candidate")
            ttl = get_token_ttl_seconds(tokens["refresh_token"])

        # Refresh token expires in 7 days (604800 seconds)
        assert 604700 < ttl <= 604800

    def test_get_ttl_seconds_invalid_token(self):
        from core.auth_utils import get_token_ttl_seconds
        assert get_token_ttl_seconds("invalid") == 0

    def test_get_user_id_from_payload(self, app):
        from core.auth_utils import create_tokens_for_user, decode_token_payload, get_user_id_from_payload
        with app.app_context():
            tokens = create_tokens_for_user(user_id=99, role="candidate")
            payload = decode_token_payload(tokens["access_token"])
        assert get_user_id_from_payload(payload) == 99

    def test_get_user_id_invalid_sub(self):
        from core.auth_utils import get_user_id_from_payload
        assert get_user_id_from_payload({"sub": "not_a_number"}) is None
        assert get_user_id_from_payload({}) is None

    def test_get_role_from_payload(self):
        from core.auth_utils import get_role_from_payload
        assert get_role_from_payload({"role": "employer"}) == "employer"
        assert get_role_from_payload({}) is None

    def test_get_jti_from_payload(self):
        from core.auth_utils import get_jti_from_payload
        assert get_jti_from_payload({"jti": "abc-123"}) == "abc-123"
        assert get_jti_from_payload({}) is None

    def test_is_token_type_refresh_false_for_access(self, app):
        from core.auth_utils import create_tokens_for_user, decode_token_payload, is_token_type_refresh
        with app.app_context():
            tokens = create_tokens_for_user(user_id=1, role="candidate")
            payload = decode_token_payload(tokens["access_token"])
        assert is_token_type_refresh(payload) is False


class TestTtlEdgeCases:

    def test_get_ttl_invalid_token(self):
        """Invalid token returns 0."""
        from core.auth_utils import get_token_ttl_seconds
        assert get_token_ttl_seconds("not.a.token") == 0
        assert get_token_ttl_seconds("") == 0

    def test_get_ttl_missing_exp(self):
        """Valid token without an exp claim returns 0."""
        from unittest.mock import patch
        from core.auth_utils import get_token_ttl_seconds

        with patch("core.auth_utils.decode_token_payload", return_value={"sub": "1"}):
            assert get_token_ttl_seconds("fake") == 0
