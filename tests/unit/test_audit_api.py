"""Unit tests for the audit API endpoints.

Tests POST /api/v1/audit/events, GET /api/v1/audit/events, and
GET /api/v1/audit/events/{event_id} with auth and validation checks.
"""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from src.core.auth import create_access_token
from src.core.csrf import CSRF_COOKIE_NAME, CSRF_HEADER_NAME


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _get_csrf_token(client: TestClient) -> str:
    """Make a GET request to obtain the CSRF cookie value."""
    resp = client.get("/health")
    return resp.cookies.get(CSRF_COOKIE_NAME, "")


def _csrf_post(client: TestClient, url: str, *, json: dict, headers: dict | None = None):
    """POST with CSRF double-submit cookie + header included."""
    token = _get_csrf_token(client)
    merged = {**(headers or {}), CSRF_HEADER_NAME: token}
    return client.post(url, json=json, headers=merged, cookies={CSRF_COOKIE_NAME: token})


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture()
def reader_headers() -> dict[str, str]:
    """JWT headers for a reader-role user (no export permission on backend)."""
    token = create_access_token(
        data={"sub": "test-reader", "roles": ["reader"]},
    )
    return {"Authorization": f"Bearer {token}"}


# ---------------------------------------------------------------------------
# POST /api/v1/audit/events
# ---------------------------------------------------------------------------

class TestCreateAuditEvent:
    """Tests for POST /api/v1/audit/events."""

    @patch("src.api.v1.audit.log_audit_event", new_callable=AsyncMock)
    def test_create_event_authenticated(self, mock_log, client: TestClient, auth_headers: dict):
        """Authenticated user can create an audit event with a valid action."""
        mock_entry = MagicMock()
        mock_entry.id = 1
        mock_entry.event_time = "2024-01-01T00:00:00+00:00"
        mock_entry.user_id = "test-analyst"
        mock_entry.action = "export_csv"
        mock_entry.entity_type = "batch_list"
        mock_entry.entity_id = None
        mock_entry.details = {"batch_count": 10}
        mock_entry.ip_address = "127.0.0.1"
        mock_log.return_value = mock_entry

        resp = _csrf_post(
            client,
            "/api/v1/audit/events",
            json={
                "action": "export_csv",
                "entity_type": "batch_list",
                "details": {"batch_count": 10},
            },
            headers=auth_headers,
        )

        assert resp.status_code == 201
        body = resp.json()
        assert body["success"] is True
        assert body["data"]["action"] == "export_csv"
        assert body["data"]["entity_type"] == "batch_list"
        mock_log.assert_called_once()

    def test_create_event_unauthenticated(self, client: TestClient):
        """Unauthenticated requests are rejected with 401."""
        resp = _csrf_post(
            client,
            "/api/v1/audit/events",
            json={"action": "export_csv", "entity_type": "batch_list"},
        )
        assert resp.status_code == 401

    @patch("src.api.v1.audit.log_audit_event", new_callable=AsyncMock)
    def test_create_event_invalid_action(self, mock_log, client: TestClient, auth_headers: dict):
        """Actions not in the allowed set are rejected with 422."""
        resp = _csrf_post(
            client,
            "/api/v1/audit/events",
            json={"action": "delete_everything", "entity_type": "batch_list"},
            headers=auth_headers,
        )
        assert resp.status_code == 422
        mock_log.assert_not_called()

    @patch("src.api.v1.audit.log_audit_event", new_callable=AsyncMock)
    def test_create_event_export_excel(self, mock_log, client: TestClient, auth_headers: dict):
        """export_excel is an allowed action."""
        mock_entry = MagicMock()
        mock_entry.id = 2
        mock_entry.event_time = "2024-01-01T00:00:00+00:00"
        mock_entry.user_id = "test-analyst"
        mock_entry.action = "export_excel"
        mock_entry.entity_type = "batch_comparison"
        mock_entry.entity_id = None
        mock_entry.details = None
        mock_entry.ip_address = "127.0.0.1"
        mock_log.return_value = mock_entry

        resp = _csrf_post(
            client,
            "/api/v1/audit/events",
            json={"action": "export_excel", "entity_type": "batch_comparison"},
            headers=auth_headers,
        )
        assert resp.status_code == 201

    @patch("src.api.v1.audit.log_audit_event", new_callable=AsyncMock)
    def test_create_event_print_view(self, mock_log, client: TestClient, auth_headers: dict):
        """print_view is an allowed action."""
        mock_entry = MagicMock()
        mock_entry.id = 3
        mock_entry.event_time = "2024-01-01T00:00:00+00:00"
        mock_entry.user_id = "test-analyst"
        mock_entry.action = "print_view"
        mock_entry.entity_type = "batch_detail"
        mock_entry.entity_id = "BATCH-001"
        mock_entry.details = None
        mock_entry.ip_address = "127.0.0.1"
        mock_log.return_value = mock_entry

        resp = _csrf_post(
            client,
            "/api/v1/audit/events",
            json={
                "action": "print_view",
                "entity_type": "batch_detail",
                "entity_id": "BATCH-001",
            },
            headers=auth_headers,
        )
        assert resp.status_code == 201
        assert resp.json()["data"]["entity_id"] == "BATCH-001"


# ---------------------------------------------------------------------------
# GET /api/v1/audit/events (list)
# ---------------------------------------------------------------------------

class TestListAuditEvents:
    """Tests for GET /api/v1/audit/events."""

    def test_list_requires_admin(self, client: TestClient, auth_headers: dict):
        """Non-admin users get 403."""
        resp = client.get("/api/v1/audit/events", headers=auth_headers)
        assert resp.status_code == 403

    @patch("src.api.v1.audit.get_db")
    def test_list_admin_allowed(self, mock_get_db, client: TestClient, admin_auth_headers: dict):
        """Admin users can list audit events."""
        mock_session = AsyncMock()
        # Mock count query result
        mock_count_result = MagicMock()
        mock_count_result.scalar.return_value = 0
        # Mock list query result
        mock_list_result = MagicMock()
        mock_list_result.scalars.return_value.all.return_value = []
        mock_session.execute = AsyncMock(side_effect=[mock_count_result, mock_list_result])

        async def fake_get_db():
            yield mock_session

        mock_get_db.return_value = fake_get_db()

        from src.main import app as test_app
        from src.core.database import get_db as real_get_db

        test_app.dependency_overrides[real_get_db] = fake_get_db
        try:
            resp = client.get("/api/v1/audit/events", headers=admin_auth_headers)
            assert resp.status_code == 200
            body = resp.json()
            assert body["success"] is True
            assert body["data"] == []
            assert body["meta"]["total"] == 0
        finally:
            test_app.dependency_overrides.pop(real_get_db, None)

    def test_list_unauthenticated(self, client: TestClient):
        """Unauthenticated requests get 401."""
        resp = client.get("/api/v1/audit/events")
        assert resp.status_code == 401


# ---------------------------------------------------------------------------
# GET /api/v1/audit/events/{event_id} (single)
# ---------------------------------------------------------------------------

class TestGetAuditEvent:
    """Tests for GET /api/v1/audit/events/{event_id}."""

    def test_get_requires_admin(self, client: TestClient, auth_headers: dict):
        """Non-admin users get 403."""
        resp = client.get("/api/v1/audit/events/1", headers=auth_headers)
        assert resp.status_code == 403

    def test_get_unauthenticated(self, client: TestClient):
        """Unauthenticated requests get 401."""
        resp = client.get("/api/v1/audit/events/1")
        assert resp.status_code == 401

    @patch("src.api.v1.audit.get_db")
    def test_get_admin_returns_404_when_not_found(self, mock_get_db, client: TestClient, admin_auth_headers: dict):
        """Admin users get 404 when event doesn't exist."""
        mock_session = AsyncMock()
        mock_result = MagicMock()
        mock_result.scalars.return_value.first.return_value = None
        mock_session.execute = AsyncMock(return_value=mock_result)

        async def fake_get_db():
            yield mock_session

        from src.main import app as test_app
        from src.core.database import get_db as real_get_db

        test_app.dependency_overrides[real_get_db] = fake_get_db
        try:
            resp = client.get("/api/v1/audit/events/999", headers=admin_auth_headers)
            assert resp.status_code == 404
        finally:
            test_app.dependency_overrides.pop(real_get_db, None)
