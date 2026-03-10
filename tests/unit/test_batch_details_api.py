"""Unit tests for GET /api/v1/bioprocess/batches/{batch_id} endpoint."""

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import status
from fastapi.testclient import TestClient

from src.core.auth import create_access_token
from src.core.database import get_db
from src.main import app


API_URL = "/api/v1/bioprocess/batches"


def _auth_headers() -> dict[str, str]:
    token = create_access_token(data={"sub": "test-analyst", "roles": ["reader", "analyst"]})
    return {"Authorization": f"Bearer {token}"}


def _make_batch_obj(batch_id: str = "BATCH-001") -> SimpleNamespace:
    return SimpleNamespace(
        batch_id=batch_id,
        product="mAb-A",
        facility="Site-Alpha",
        start_date=datetime(2024, 1, 1, tzinfo=timezone.utc),
        end_date=datetime(2024, 1, 15, tzinfo=timezone.utc),
        bioreactor_id="BR-2000L-01",
        scale_liters=2000.0,
        final_titer_g_l=3.5,
        final_viability_pct=85.0,
        quality_status="released",
        created_at=datetime(2024, 1, 1, tzinfo=timezone.utc),
    )


def _make_stats_row(param_name: str, min_v: float, max_v: float, mean_v: float,
                    std_v: float | None, count_v: int, unit: str | None) -> SimpleNamespace:
    return SimpleNamespace(
        parameter_name=param_name,
        min=min_v,
        max=max_v,
        mean=mean_v,
        std=std_v,
        count=count_v,
        unit=unit,
    )


def _build_mock_db(batch_obj, stats_rows: list):
    """Build a mock async session for get_batch_details."""
    session = AsyncMock()
    session.get = AsyncMock(return_value=batch_obj)

    stats_result = MagicMock()
    stats_result.all.return_value = stats_rows

    session.execute = AsyncMock(return_value=stats_result)
    session.commit = AsyncMock()
    session.close = AsyncMock()
    return session


def _override_db(session):
    async def _get_db_override():
        yield session
    return _get_db_override


class TestGetBatchDetails:
    """Test suite for GET /api/v1/bioprocess/batches/{batch_id}."""

    def test_success_with_parameter_summary(self):
        """Returns batch detail with aggregated parameter stats."""
        batch = _make_batch_obj("BATCH-001")
        stats = [
            _make_stats_row("pH", 6.8, 7.2, 7.0, 0.1, 336, "pH"),
            _make_stats_row("DO", 30.0, 55.0, 42.5, 5.0, 336, "%"),
            _make_stats_row("temperature", 36.0, 37.5, 36.8, 0.3, 336, "°C"),
        ]
        mock_session = _build_mock_db(batch, stats)
        app.dependency_overrides[get_db] = _override_db(mock_session)
        try:
            client = TestClient(app)
            resp = client.get(f"{API_URL}/BATCH-001", headers=_auth_headers())

            assert resp.status_code == status.HTTP_200_OK
            body = resp.json()
            assert body["success"] is True

            data = body["data"]
            assert data["batch_id"] == "BATCH-001"
            assert data["product"] == "mAb-A"
            assert data["facility"] == "Site-Alpha"

            ps = data["parameter_summary"]
            assert len(ps) == 3
            assert "pH" in ps
            assert ps["pH"]["min"] == 6.8
            assert ps["pH"]["max"] == 7.2
            assert ps["pH"]["mean"] == 7.0
            assert ps["pH"]["std"] == 0.1
            assert ps["pH"]["count"] == 336
            assert ps["pH"]["unit"] == "pH"
        finally:
            app.dependency_overrides.pop(get_db, None)

    def test_stddev_none_becomes_zero(self):
        """When stddev returns None (single data point), std is set to 0.0."""
        batch = _make_batch_obj("BATCH-002")
        stats = [
            _make_stats_row("pH", 7.0, 7.0, 7.0, None, 1, "pH"),
        ]
        mock_session = _build_mock_db(batch, stats)
        app.dependency_overrides[get_db] = _override_db(mock_session)
        try:
            client = TestClient(app)
            resp = client.get(f"{API_URL}/BATCH-002", headers=_auth_headers())

            assert resp.status_code == status.HTTP_200_OK
            body = resp.json()
            ps = body["data"]["parameter_summary"]
            assert ps["pH"]["std"] == 0.0
            assert ps["pH"]["count"] == 1
        finally:
            app.dependency_overrides.pop(get_db, None)

    def test_batch_not_found_returns_404(self):
        """Non-existent batch_id returns 404 via BatchNotFoundError."""
        mock_session = _build_mock_db(None, [])
        app.dependency_overrides[get_db] = _override_db(mock_session)
        try:
            client = TestClient(app)
            resp = client.get(f"{API_URL}/NONEXISTENT", headers=_auth_headers())

            assert resp.status_code == status.HTTP_404_NOT_FOUND
            body = resp.json()
            assert body["success"] is False
            assert "NONEXISTENT" in body.get("error", "")
        finally:
            app.dependency_overrides.pop(get_db, None)

    def test_empty_parameter_summary(self):
        """Batch with no process data returns empty parameter_summary."""
        batch = _make_batch_obj("BATCH-003")
        mock_session = _build_mock_db(batch, [])
        app.dependency_overrides[get_db] = _override_db(mock_session)
        try:
            client = TestClient(app)
            resp = client.get(f"{API_URL}/BATCH-003", headers=_auth_headers())

            assert resp.status_code == status.HTTP_200_OK
            body = resp.json()
            assert body["data"]["parameter_summary"] == {}
        finally:
            app.dependency_overrides.pop(get_db, None)

    def test_requires_authentication(self):
        """Request without auth token returns 401."""
        mock_session = _build_mock_db(_make_batch_obj(), [])
        app.dependency_overrides[get_db] = _override_db(mock_session)
        try:
            client = TestClient(app)
            resp = client.get(f"{API_URL}/BATCH-001")

            assert resp.status_code == status.HTTP_401_UNAUTHORIZED
        finally:
            app.dependency_overrides.pop(get_db, None)

    def test_envelope_response_format(self):
        """Response follows the standard envelope format."""
        batch = _make_batch_obj("BATCH-004")
        stats = [_make_stats_row("DO", 35.0, 50.0, 42.0, 3.5, 100, "%")]
        mock_session = _build_mock_db(batch, stats)
        app.dependency_overrides[get_db] = _override_db(mock_session)
        try:
            client = TestClient(app)
            resp = client.get(f"{API_URL}/BATCH-004", headers=_auth_headers())

            body = resp.json()
            assert "success" in body
            assert "data" in body
            assert body["success"] is True
        finally:
            app.dependency_overrides.pop(get_db, None)
