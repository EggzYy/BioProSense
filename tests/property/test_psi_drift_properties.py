"""Property-based tests for GET /api/v1/bioprocess/monitor/psi/{model_name}.

**Property 19: PSI drift detection threshold** — drift_detected is true iff psi_score >= 0.2.

**Validates: Requirement 13.2**
"""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest
from hypothesis import given, settings, strategies as st

from src.core.auth import create_access_token
from src.core.database import get_db
from src.main import app

# ---------------------------------------------------------------------------
# Constants & helpers
# ---------------------------------------------------------------------------

API_URL = "/api/v1/bioprocess/monitor/psi"
_BIOPROCESS_ROUTER = "src.api.v1.bioprocess"

# Hypothesis strategies
_psi_score_st = st.floats(min_value=0.0, max_value=2.0, allow_nan=False, allow_infinity=False)
_psi_near_boundary_st = st.floats(min_value=0.15, max_value=0.25, allow_nan=False, allow_infinity=False)
_model_name_st = st.sampled_from([
    "TiterPredictor", "ViabilityTrajectoryModel", "ImpurityClassifier",
    "DownstreamYieldModel", "CustomModel",
])
_window_days_st = st.integers(min_value=7, max_value=90)


def _reader_headers() -> dict[str, str]:
    token = create_access_token(data={"sub": "test-reader", "roles": ["reader"]})
    return {"Authorization": f"Bearer {token}"}


def _override_db(session):
    async def _get_db_override():
        yield session
    return _get_db_override


# ---------------------------------------------------------------------------
# Property 19: PSI drift detection threshold
# ---------------------------------------------------------------------------

@pytest.mark.property
class TestPsiDriftDetectionThreshold:
    """Property 19 — drift_detected is true iff psi_score >= 0.2.

    For any PSI score returned by the model monitoring endpoint,
    drift_detected must be True if and only if psi_score >= 0.2.

    **Validates: Requirement 13.2**
    """

    @settings(max_examples=50, deadline=None)
    @given(
        psi_score=_psi_score_st,
        model_name=_model_name_st,
        window_days=_window_days_st,
    )
    def test_drift_detected_iff_psi_gte_threshold(
        self,
        psi_score: float,
        model_name: str,
        window_days: int,
    ):
        """For any psi_score, drift_detected == (psi_score >= 0.2)."""
        from fastapi.testclient import TestClient

        mock_session = AsyncMock()
        app.dependency_overrides[get_db] = _override_db(mock_session)

        try:
            with (
                patch(f"{_BIOPROCESS_ROUTER}.ModelMonitor") as mm_cls,
                patch("mlflow.tracking.MlflowClient"),
            ):
                mm_inst = AsyncMock()
                mm_inst.calculate_psi.return_value = psi_score
                mm_cls.return_value = mm_inst

                client = TestClient(app)
                resp = client.get(
                    f"{API_URL}/{model_name}",
                    params={"window_days": window_days},
                    headers=_reader_headers(),
                )

            assert resp.status_code == 200, (
                f"Expected 200, got {resp.status_code}: {resp.text}"
            )

            body = resp.json()
            assert body["success"] is True
            data = body["data"]

            expected_drift = psi_score >= 0.2
            assert data["drift_detected"] is expected_drift, (
                f"psi_score={psi_score}: expected drift_detected={expected_drift}, "
                f"got {data['drift_detected']}"
            )
            assert data["psi_score"] == pytest.approx(psi_score), (
                f"Expected psi_score={psi_score}, got {data['psi_score']}"
            )
            assert data["model_name"] == model_name
            assert data["window_days"] == window_days
            assert "timestamp" in data
        finally:
            app.dependency_overrides.pop(get_db, None)

    @settings(max_examples=30, deadline=None)
    @given(psi_score=_psi_near_boundary_st)
    def test_drift_boundary_precision(self, psi_score: float):
        """Near the 0.2 boundary, the biconditional still holds exactly."""
        from fastapi.testclient import TestClient

        mock_session = AsyncMock()
        app.dependency_overrides[get_db] = _override_db(mock_session)

        try:
            with (
                patch(f"{_BIOPROCESS_ROUTER}.ModelMonitor") as mm_cls,
                patch("mlflow.tracking.MlflowClient"),
            ):
                mm_inst = AsyncMock()
                mm_inst.calculate_psi.return_value = psi_score
                mm_cls.return_value = mm_inst

                client = TestClient(app)
                resp = client.get(
                    f"{API_URL}/TiterPredictor",
                    headers=_reader_headers(),
                )

            assert resp.status_code == 200
            data = resp.json()["data"]

            expected_drift = psi_score >= 0.2
            assert data["drift_detected"] is expected_drift, (
                f"Boundary test: psi_score={psi_score}, "
                f"expected drift_detected={expected_drift}, got {data['drift_detected']}"
            )
        finally:
            app.dependency_overrides.pop(get_db, None)
