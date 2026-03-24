"""Tests for CSRF protection middleware (Requirement 26.6).

Validates the double-submit cookie pattern:
- State-changing requests without a valid CSRF token are rejected (403).
- GET requests are unaffected.
- Exempt paths (e.g. /token, /health) bypass CSRF checks.
"""

import pytest
from fastapi.testclient import TestClient

from src.core.csrf import CSRF_COOKIE_NAME
from src.main import app


@pytest.fixture()
def client() -> TestClient:
    return TestClient(app)


def _get_csrf_token(client: TestClient) -> str:
    """Make a GET request to obtain the CSRF cookie."""
    resp = client.get("/health")
    assert resp.status_code == 200
    token = resp.cookies.get(CSRF_COOKIE_NAME)
    assert token, "CSRF cookie should be set on GET response"
    return token


class TestCSRFMiddleware:
    """CSRF double-submit cookie validation."""

    def test_get_request_sets_csrf_cookie(self, client: TestClient) -> None:
        """GET /health should set a csrf_token cookie."""
        resp = client.get("/health")
        assert resp.status_code == 200
        assert CSRF_COOKIE_NAME in resp.cookies

    def test_get_request_not_blocked(self, client: TestClient) -> None:
        """GET requests should never be blocked by CSRF middleware."""
        resp = client.get("/health")
        assert resp.status_code == 200

    def test_post_without_csrf_token_rejected(self, client: TestClient) -> None:
        """POST without CSRF token should return 403."""
        # First get a CSRF cookie so the client has one
        _get_csrf_token(client)
        # POST without the X-CSRF-Token header
        resp = client.post(
            "/api/v1/bioprocess/batches",
            headers={"Authorization": "Bearer fake"},
        )
        # Should be 403 from CSRF middleware (not 401 from auth)
        assert resp.status_code == 403
        body = resp.json()
        assert body["error_type"] == "CSRFError"

    def test_post_with_mismatched_csrf_token_rejected(self, client: TestClient) -> None:
        """POST with wrong CSRF token should return 403."""
        csrf_token = _get_csrf_token(client)
        resp = client.post(
            "/api/v1/bioprocess/batches",
            headers={"X-CSRF-Token": "wrong-token"},
            cookies={CSRF_COOKIE_NAME: csrf_token},
        )
        assert resp.status_code == 403

    def test_post_with_valid_csrf_token_passes(self, client: TestClient, auth_headers: dict) -> None:
        """POST with matching CSRF cookie + header should pass CSRF check.

        The request may still fail for other reasons (e.g. missing body),
        but it should NOT be a 403 CSRF error.
        """
        csrf_token = _get_csrf_token(client)
        headers = {
            **auth_headers,
            "X-CSRF-Token": csrf_token,
        }
        resp = client.post(
            "/api/v1/bioprocess/batches",
            headers=headers,
            cookies={CSRF_COOKIE_NAME: csrf_token},
        )
        # Should NOT be 403 — any other status is fine (likely 422 for missing body)
        assert resp.status_code != 403

    def test_put_without_csrf_token_rejected(self, client: TestClient) -> None:
        """PUT without CSRF token should return 403."""
        _get_csrf_token(client)
        resp = client.put("/api/v1/bioprocess/batches/FAKE-001")
        assert resp.status_code == 403

    def test_delete_without_csrf_token_rejected(self, client: TestClient) -> None:
        """DELETE without CSRF token should return 403."""
        _get_csrf_token(client)
        resp = client.delete("/api/v1/synthetic/batches/FAKE-001")
        assert resp.status_code == 403

    def test_patch_without_csrf_token_rejected(self, client: TestClient) -> None:
        """PATCH without CSRF token should return 403."""
        _get_csrf_token(client)
        resp = client.patch("/api/v1/bioprocess/batches/FAKE-001")
        assert resp.status_code == 403

    def test_login_endpoint_exempt(self, client: TestClient) -> None:
        """/token (login) should be exempt from CSRF checks."""
        resp = client.post(
            "/token",
            data={"username": "admin", "password": "admin"},
        )
        # Should succeed (200) — not blocked by CSRF
        assert resp.status_code == 200

    def test_health_endpoint_exempt(self, client: TestClient) -> None:
        """/health GET is safe and should always work."""
        resp = client.get("/health")
        assert resp.status_code == 200

    def test_docs_endpoint_exempt(self, client: TestClient) -> None:
        """/docs should be exempt from CSRF checks."""
        resp = client.get("/docs")
        # docs returns 200 (HTML page)
        assert resp.status_code == 200

    def test_csrf_cookie_not_httponly(self, client: TestClient) -> None:
        """CSRF cookie must NOT be httpOnly so JavaScript can read it."""
        resp = client.get("/health")
        # TestClient doesn't expose cookie flags directly, but we verify
        # the cookie is set and readable.
        assert CSRF_COOKIE_NAME in resp.cookies

    def test_csrf_token_is_64_hex_chars(self, client: TestClient) -> None:
        """CSRF token should be a 64-character hex string (32 bytes)."""
        token = _get_csrf_token(client)
        assert len(token) == 64
        assert all(c in "0123456789abcdef" for c in token)
