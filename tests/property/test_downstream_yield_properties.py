"""Property-based tests for POST /api/v1/bioprocess/batches/{batch_id}/predict-downstream-yield.

**Property 18: Downstream yield response completeness** — predicted_yield_pct is float,
    confidence_interval_90 has lower < upper (when present), risk_level is string.

**Validates: Requirements 12.1, 12.4**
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

# Hypothesis strategies
_valid_prediction_day_st = st.integers(min_value=1, max_value=14)
_yield_pct_st = st.floats(min_value=0.0, max_value=100.0, allow_nan=False, allow_infinity=False)
_risk_level_st = st.sampled_from(["low", "medium", "high", "critical"])
# Strategy for confidence interval: generate lower then upper with lower < upper
_ci_lower_st = st.floats(min_value=0.0, max_value=99.0, allow_nan=False, allow_infinity=False)
_ci_spread_st = st.floats(min_value=0.01, max_value=50.0, allow_nan=False, allow_infinity=False)
_ci_present_st = st.booleans()


def _analyst_headers() -> dict[str, str]:
    token = create_access_token(data={"sub": "test-analyst", "roles": ["reader", "analyst"]})
    return {"Authorization": f"Bearer {token}"}


def _make_batch_obj(batch_id: str = "BATCH-DY-001") -> SimpleNamespace:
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


MOCK_FEATURE_VECTOR = SimpleNamespace(
    batch_id="BATCH-DY-001",
    prediction_day=7,
    features={"pH_mean": 7.0, "DO_mean": 42.0, "temperature_mean": 37.0},
    feature_names=["pH_mean", "DO_mean", "temperature_mean"],
    timestamp=datetime.now(timezone.utc),
)


def _make_yield_result(
    yield_pct: float,
    risk_level: str,
    ci_lower: float | None,
    ci_upper: float | None,
) -> dict:
    """Build a mock result dict matching DownstreamYieldModel.predict_yield() output."""
    ci = {"lower": ci_lower, "upper": ci_upper} if ci_lower is not None else None
    return {
        "predicted_yield_pct": yield_pct,
        "confidence_interval_90": ci,
        "risk_level": risk_level,
        "model_version": "1.3.0",
    }


def _build_mock_db(batch_obj):
    """Build a mock async session for predict_downstream_yield."""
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


# ---------------------------------------------------------------------------
# Property 18: Downstream yield response completeness
# ---------------------------------------------------------------------------

@pytest.mark.property
class TestDownstreamYieldResponseCompleteness:
    """Property 18 — predicted_yield_pct is float, confidence_interval_90 has
    lower < upper (when present), risk_level is string.

    **Validates: Requirements 12.1, 12.4**
    """

    @settings(max_examples=50, deadline=None)
    @given(
        prediction_day=_valid_prediction_day_st,
        yield_pct=_yield_pct_st,
        risk_level=_risk_level_st,
        ci_lower=_ci_lower_st,
        ci_spread=_ci_spread_st,
        ci_present=_ci_present_st,
    )
    def test_response_contains_all_required_fields(
        self,
        prediction_day: int,
        yield_pct: float,
        risk_level: str,
        ci_lower: float,
        ci_spread: float,
        ci_present: bool,
    ):
        """For any valid prediction_day, yield_pct, risk_level, and confidence interval
        configuration, a successful downstream yield response contains all required fields
        with correct types and ordering constraints."""
        from fastapi.testclient import TestClient

        batch_id = "BATCH-DY-001"
        batch = _make_batch_obj(batch_id=batch_id)
        mock_session = _build_mock_db(batch)
        app.dependency_overrides[get_db] = _override_db(mock_session)

        ci_upper = ci_lower + ci_spread
        mock_ci_lower = ci_lower if ci_present else None
        mock_ci_upper = ci_upper if ci_present else None
        yield_result = _make_yield_result(yield_pct, risk_level, mock_ci_lower, mock_ci_upper)

        try:
            with (
                patch("src.api.v1.bioprocess.FeatureEngineer") as mock_fe_cls,
                patch("src.api.v1.bioprocess.InputValidator") as mock_iv_cls,
                patch("src.api.v1.bioprocess.DownstreamYieldModel") as mock_dy_cls,
                patch("src.api.v1.bioprocess.AuditLogger") as mock_audit_cls,
            ):
                # FeatureEngineer mock
                mock_fe = AsyncMock()
                mock_fe.engineer_features = AsyncMock(return_value=MOCK_FEATURE_VECTOR)
                mock_fe_cls.return_value = mock_fe

                # InputValidator mock
                mock_iv = MagicMock()
                mock_iv.validate_dict = MagicMock(return_value=None)
                mock_iv_cls.return_value = mock_iv

                # DownstreamYieldModel mock
                mock_dy = MagicMock()
                mock_dy.predict_yield = MagicMock(return_value=yield_result)
                mock_dy_cls.return_value = mock_dy

                # AuditLogger mock
                mock_audit = AsyncMock()
                mock_audit.create_entry = AsyncMock()
                mock_audit_cls.return_value = mock_audit

                client = TestClient(app)
                resp = client.post(
                    f"{API_URL}/{batch_id}/predict-downstream-yield",
                    json={
                        "batch_id": batch_id,
                        "prediction_day": prediction_day,
                    },
                    headers=_analyst_headers(),
                )

                assert resp.status_code == 200, (
                    f"Expected 200, got {resp.status_code}: {resp.text}"
                )

                body = resp.json()
                assert body["success"] is True
                data = body["data"]

                # predicted_yield_pct must be a float
                assert isinstance(data["predicted_yield_pct"], (int, float)), (
                    f"predicted_yield_pct should be numeric, got {type(data['predicted_yield_pct'])}"
                )

                # confidence_interval_90: when present, lower < upper
                ci = data["confidence_interval_90"]
                if ci is not None:
                    assert "lower" in ci and "upper" in ci, (
                        f"confidence_interval_90 should have 'lower' and 'upper' keys, got {ci}"
                    )
                    assert isinstance(ci["lower"], (int, float)), (
                        f"CI lower should be numeric, got {type(ci['lower'])}"
                    )
                    assert isinstance(ci["upper"], (int, float)), (
                        f"CI upper should be numeric, got {type(ci['upper'])}"
                    )
                    assert ci["lower"] < ci["upper"], (
                        f"CI lower ({ci['lower']}) should be < upper ({ci['upper']})"
                    )

                # risk_level must be a string
                assert isinstance(data["risk_level"], str), (
                    f"risk_level should be str, got {type(data['risk_level'])}"
                )

                # model_name must be present and a string
                assert isinstance(data["model_name"], str), (
                    f"model_name should be str, got {type(data['model_name'])}"
                )
                assert data["model_name"] == "DownstreamYieldModel"

                # model_version must be present and a string
                assert isinstance(data["model_version"], str), (
                    f"model_version should be str, got {type(data['model_version'])}"
                )

                # batch_id must match
                assert data["batch_id"] == batch_id

        finally:
            app.dependency_overrides.pop(get_db, None)
