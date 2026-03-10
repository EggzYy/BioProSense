"""Property-based tests for POST /api/v1/bioprocess/batches/{batch_id}/predict-viability.

**Property 16: Viability forecast response completeness** — response includes
    alert_triggered (bool), alert_time (str|null), forecast_horizon_hours (int),
    forecast array, model_name, model_version.

**Validates: Requirements 10.1, 10.4**
"""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from hypothesis import given, settings, strategies as st

from src.core.auth import create_access_token
from src.core.database import get_db
from src.main import app

# ---------------------------------------------------------------------------
# Constants & helpers
# ---------------------------------------------------------------------------

API_URL = "/api/v1/bioprocess/batches"

# Valid Hypothesis strategies for request fields
_valid_current_day_st = st.integers(min_value=1, max_value=14)
_valid_forecast_hours_st = st.integers(min_value=1, max_value=48)


def _analyst_headers() -> dict[str, str]:
    token = create_access_token(data={"sub": "test-analyst", "roles": ["reader", "analyst"]})
    return {"Authorization": f"Bearer {token}"}


def _make_batch_obj(batch_id: str = "BATCH-VIA-001") -> SimpleNamespace:
    return SimpleNamespace(
        batch_id=batch_id,
        product="mAb-A",
        facility="Site-Alpha",
        start_date=datetime(2024, 1, 1, tzinfo=timezone.utc),
        end_date=None,
        bioreactor_id="BR-2000L-01",
        scale_liters=2000.0,
        final_titer_g_l=None,
        final_viability_pct=None,
        quality_status="pending",
        created_at=datetime(2024, 1, 1, tzinfo=timezone.utc),
    )


def _build_mock_db(batch_obj):
    """Build a mock async session for predict_viability."""
    session = AsyncMock()
    session.get = AsyncMock(return_value=batch_obj)
    session.commit = AsyncMock()
    session.flush = AsyncMock()
    session.add = MagicMock()
    session.close = AsyncMock()
    return session


def _override_db(session):
    async def _get_db_override():
        yield session
    return _get_db_override


def _make_forecast_result(forecast_hours: int, alert: bool = False) -> dict:
    """Build a mock forecast result dict matching ViabilityTrajectoryModel.forecast() output."""
    return {
        "forecast": [85.0 - 0.5 * i for i in range(forecast_hours)],
        "alert_triggered": alert,
        "alert_time": "2024-01-05T12:00:00Z" if alert else None,
        "forecast_horizon_hours": forecast_hours,
        "model_version": "1.2.0",
    }


# ---------------------------------------------------------------------------
# Property 16: Viability forecast response completeness
# ---------------------------------------------------------------------------

@pytest.mark.property
class TestViabilityForecastResponseCompleteness:
    """Property 16 — response includes alert_triggered (bool), alert_time (str|null),
    forecast_horizon_hours (int), forecast array, model_name, model_version.

    **Validates: Requirements 10.1, 10.4**
    """

    @settings(max_examples=50, deadline=None)
    @given(
        current_day=_valid_current_day_st,
        forecast_hours=_valid_forecast_hours_st,
        alert_triggered=st.booleans(),
    )
    def test_response_contains_all_required_fields(
        self,
        current_day: int,
        forecast_hours: int,
        alert_triggered: bool,
    ):
        """For any valid current_day and forecast_hours, a successful viability
        prediction response contains all required fields with correct types."""
        from fastapi.testclient import TestClient

        batch_id = "BATCH-VIA-001"
        batch = _make_batch_obj(batch_id=batch_id)
        mock_session = _build_mock_db(batch)
        app.dependency_overrides[get_db] = _override_db(mock_session)

        forecast_result = _make_forecast_result(forecast_hours, alert=alert_triggered)

        try:
            with (
                patch("src.api.v1.bioprocess.ViabilityTrajectoryModel") as mock_model_cls,
                patch("src.api.v1.bioprocess.AuditLogger") as mock_audit_cls,
            ):
                # Set up ViabilityTrajectoryModel mock
                mock_model = AsyncMock()
                mock_model.forecast = AsyncMock(return_value=forecast_result)
                mock_model_cls.return_value = mock_model

                # Set up AuditLogger mock
                mock_audit = AsyncMock()
                mock_audit.create_entry = AsyncMock()
                mock_audit_cls.return_value = mock_audit

                client = TestClient(app)
                resp = client.post(
                    f"{API_URL}/{batch_id}/predict-viability",
                    json={
                        "batch_id": batch_id,
                        "current_day": current_day,
                        "forecast_hours": forecast_hours,
                    },
                    headers=_analyst_headers(),
                )

                assert resp.status_code == 200, (
                    f"Expected 200, got {resp.status_code}: {resp.text}"
                )

                body = resp.json()
                assert body["success"] is True
                data = body["data"]

                # Verify alert_triggered is a bool
                assert isinstance(data["alert_triggered"], bool), (
                    f"alert_triggered should be bool, got {type(data['alert_triggered'])}"
                )

                # Verify alert_time is a string or null
                assert data["alert_time"] is None or isinstance(data["alert_time"], str), (
                    f"alert_time should be str or None, got {type(data['alert_time'])}"
                )

                # Verify forecast_horizon_hours is an int
                assert isinstance(data["forecast_horizon_hours"], int), (
                    f"forecast_horizon_hours should be int, got {type(data['forecast_horizon_hours'])}"
                )

                # Verify forecast is a list
                assert isinstance(data["forecast"], list), (
                    f"forecast should be a list, got {type(data['forecast'])}"
                )

                # Verify model_name is a string
                assert isinstance(data["model_name"], str), (
                    f"model_name should be str, got {type(data['model_name'])}"
                )

                # Verify model_version is a string
                assert isinstance(data["model_version"], str), (
                    f"model_version should be str, got {type(data['model_version'])}"
                )

                # Verify alert_triggered matches what the model returned
                assert data["alert_triggered"] == alert_triggered

                # Verify forecast_horizon_hours matches request
                assert data["forecast_horizon_hours"] == forecast_hours

                # Verify model_name is the expected value
                assert data["model_name"] == "ViabilityTrajectoryModel"

        finally:
            app.dependency_overrides.pop(get_db, None)
