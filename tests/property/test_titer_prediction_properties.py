"""Property-based tests for POST /api/v1/bioprocess/batches/predict-titer endpoint.

**Property 6: Non-in-progress batch prediction rejection** — batch with status != "pending"
    or end_date not null returns 422.
**Property 7: Prediction day range validation** — prediction_day outside [1,14] returns 422.
**Property 8: Audit log creation on prediction** — successful prediction creates audit entry
    with model name, version, batch_id, user_id, IP.

**Validates: Requirements 3.3, 3.5, 3.6, 8.1**
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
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

# Statuses that are NOT in-progress (quality_status != "pending")
NON_PENDING_STATUSES = ["released", "rejected"]


def _analyst_headers() -> dict[str, str]:
    token = create_access_token(data={"sub": "test-analyst", "roles": ["reader", "analyst"]})
    return {"Authorization": f"Bearer {token}"}


def _make_batch_obj(
    batch_id: str = "BATCH-001",
    quality_status: str = "pending",
    end_date: datetime | None = None,
) -> SimpleNamespace:
    return SimpleNamespace(
        batch_id=batch_id,
        product="mAb-A",
        facility="Site-Alpha",
        start_date=datetime(2024, 1, 1, tzinfo=timezone.utc),
        end_date=end_date,
        bioreactor_id="BR-2000L-01",
        scale_liters=2000.0,
        final_titer_g_l=None if end_date is None else 3.5,
        final_viability_pct=None if end_date is None else 85.0,
        quality_status=quality_status,
        created_at=datetime(2024, 1, 1, tzinfo=timezone.utc),
    )


def _make_process_data_row(batch_id: str, hour: int) -> SimpleNamespace:
    return SimpleNamespace(
        time=datetime(2024, 1, 1, tzinfo=timezone.utc) + timedelta(hours=hour),
        batch_id=batch_id,
        parameter_name="pH",
        parameter_value=7.0 + 0.01 * hour,
        unit="pH",
        data_source="opcua",
    )


MOCK_PREDICTION = {
    "predicted_titer_g_l": 3.5,
    "confidence_interval_90": (2.8, 4.2),
    "model_version": "1.0.0",
    "feature_importances": {"pH_mean": 0.3, "DO_mean": 0.2},
}

MOCK_FEATURE_VECTOR = SimpleNamespace(
    batch_id="BATCH-001",
    prediction_day=7,
    features={"pH_mean": 7.0, "DO_mean": 42.0, "temperature_mean": 37.0},
    feature_names=["pH_mean", "DO_mean", "temperature_mean"],
    timestamp=datetime.now(timezone.utc),
)


def _build_mock_db(batch_obj, process_rows: list | None = None):
    """Build a mock async session for predict_batch_titer."""
    session = AsyncMock()
    session.get = AsyncMock(return_value=batch_obj)

    if process_rows is not None:
        scalars_mock = MagicMock()
        scalars_mock.all.return_value = process_rows
        result_mock = MagicMock()
        result_mock.scalars.return_value = scalars_mock
        session.execute = AsyncMock(return_value=result_mock)
    else:
        scalars_mock = MagicMock()
        scalars_mock.all.return_value = []
        result_mock = MagicMock()
        result_mock.scalars.return_value = scalars_mock
        session.execute = AsyncMock(return_value=result_mock)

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
# Hypothesis strategies
# ---------------------------------------------------------------------------

# Strategy for non-pending quality statuses
_non_pending_status_st = st.sampled_from(NON_PENDING_STATUSES)

# Strategy for end_date that is not None (batch completed)
_non_null_end_date_st = st.integers(min_value=1, max_value=30).map(
    lambda d: datetime(2024, 1, 1, tzinfo=timezone.utc) + timedelta(days=d)
)

# Strategy for prediction_day values outside [1, 14]
_invalid_prediction_day_st = st.one_of(
    st.integers(max_value=0),
    st.integers(min_value=15),
).filter(lambda x: -1000 <= x <= 1000)  # keep values reasonable for JSON

# Strategy for valid prediction_day values [1, 14]
_valid_prediction_day_st = st.integers(min_value=1, max_value=14)

# Batch ID strategy
_batch_id_st = st.text(
    alphabet=st.characters(whitelist_categories=("L", "N"), whitelist_characters="-_"),
    min_size=1,
    max_size=20,
)


# ---------------------------------------------------------------------------
# Property 6: Non-in-progress batch prediction rejection
# ---------------------------------------------------------------------------

@pytest.mark.property
class TestNonInProgressBatchRejection:
    """Property 6 — batch with status != 'pending' or end_date not null returns 422.

    **Validates: Requirement 3.3**
    """

    @settings(max_examples=50, deadline=None)
    @given(
        quality_status=_non_pending_status_st,
        prediction_day=_valid_prediction_day_st,
    )
    def test_non_pending_status_returns_422(
        self,
        quality_status: str,
        prediction_day: int,
    ):
        """A batch with quality_status != 'pending' is rejected with 422."""
        from fastapi.testclient import TestClient

        batch = _make_batch_obj(
            quality_status=quality_status,
            end_date=None,
        )
        mock_session = _build_mock_db(batch)
        app.dependency_overrides[get_db] = _override_db(mock_session)
        try:
            client = TestClient(app)
            resp = client.post(
                f"{API_URL}/predict-titer",
                json={"batch_id": "BATCH-001", "prediction_day": prediction_day},
                headers=_analyst_headers(),
            )
            assert resp.status_code == 422, (
                f"Expected 422 for status='{quality_status}', got {resp.status_code}"
            )
            assert "not in-progress" in resp.json().get("error", "")
        finally:
            app.dependency_overrides.pop(get_db, None)

    @settings(max_examples=50, deadline=None)
    @given(
        end_date=_non_null_end_date_st,
        prediction_day=_valid_prediction_day_st,
    )
    def test_non_null_end_date_returns_422(
        self,
        end_date: datetime,
        prediction_day: int,
    ):
        """A batch with end_date not null (even if status is 'pending') is rejected with 422."""
        from fastapi.testclient import TestClient

        batch = _make_batch_obj(
            quality_status="pending",
            end_date=end_date,
        )
        mock_session = _build_mock_db(batch)
        app.dependency_overrides[get_db] = _override_db(mock_session)
        try:
            client = TestClient(app)
            resp = client.post(
                f"{API_URL}/predict-titer",
                json={"batch_id": "BATCH-001", "prediction_day": prediction_day},
                headers=_analyst_headers(),
            )
            assert resp.status_code == 422, (
                f"Expected 422 for end_date={end_date}, got {resp.status_code}"
            )
            assert "not in-progress" in resp.json().get("error", "")
        finally:
            app.dependency_overrides.pop(get_db, None)


# ---------------------------------------------------------------------------
# Property 7: Prediction day range validation
# ---------------------------------------------------------------------------

@pytest.mark.property
class TestPredictionDayRangeValidation:
    """Property 7 — prediction_day outside [1,14] returns 422.

    **Validates: Requirement 3.6**
    """

    @settings(max_examples=50, deadline=None)
    @given(prediction_day=_invalid_prediction_day_st)
    def test_out_of_range_prediction_day_returns_422(
        self,
        prediction_day: int,
    ):
        """Any prediction_day outside [1, 14] triggers a 422 validation error."""
        from fastapi.testclient import TestClient

        # We still need a mock DB because auth runs first
        batch = _make_batch_obj()
        mock_session = _build_mock_db(batch)
        app.dependency_overrides[get_db] = _override_db(mock_session)
        try:
            client = TestClient(app)
            resp = client.post(
                f"{API_URL}/predict-titer",
                json={"batch_id": "BATCH-001", "prediction_day": prediction_day},
                headers=_analyst_headers(),
            )
            assert resp.status_code == 422, (
                f"Expected 422 for prediction_day={prediction_day}, got {resp.status_code}"
            )
        finally:
            app.dependency_overrides.pop(get_db, None)


# ---------------------------------------------------------------------------
# Property 8: Audit log creation on prediction
# ---------------------------------------------------------------------------

@pytest.mark.property
class TestAuditLogCreationOnPrediction:
    """Property 8 — successful prediction creates audit entry with model name,
    version, batch_id, user_id, IP.

    **Validates: Requirements 3.5, 8.1**
    """

    @settings(max_examples=30, deadline=None)
    @given(prediction_day=_valid_prediction_day_st)
    def test_audit_log_created_with_required_fields(
        self,
        prediction_day: int,
    ):
        """A successful titer prediction creates an audit log entry containing
        model name, model version, batch_id, user_id, and IP address."""
        from fastapi.testclient import TestClient

        batch_id = "BATCH-AUDIT"
        batch = _make_batch_obj(batch_id=batch_id)
        process_rows = [_make_process_data_row(batch_id, h) for h in range(48)]
        mock_session = _build_mock_db(batch, process_rows)
        app.dependency_overrides[get_db] = _override_db(mock_session)

        try:
            with (
                patch("src.api.v1.bioprocess.FeatureEngineer") as mock_fe_cls,
                patch("src.api.v1.bioprocess.TiterPredictor") as mock_tp_cls,
                patch("src.api.v1.bioprocess.AuditLogger") as mock_audit_cls,
            ):
                # Set up FeatureEngineer mock
                mock_fe = AsyncMock()
                mock_fe.engineer_features = AsyncMock(return_value=MOCK_FEATURE_VECTOR)
                mock_fe_cls.return_value = mock_fe

                # Set up TiterPredictor mock
                mock_predictor = MagicMock()
                mock_predictor.predict.return_value = MOCK_PREDICTION
                mock_tp_cls.return_value = mock_predictor

                # Set up AuditLogger mock
                mock_audit = AsyncMock()
                mock_audit.create_entry = AsyncMock()
                mock_audit_cls.return_value = mock_audit

                client = TestClient(app)
                resp = client.post(
                    f"{API_URL}/predict-titer",
                    json={"batch_id": batch_id, "prediction_day": prediction_day},
                    headers=_analyst_headers(),
                )

                assert resp.status_code == 200, (
                    f"Expected 200, got {resp.status_code}: {resp.text}"
                )

                # Verify audit logger was called
                mock_audit.create_entry.assert_called_once()
                audit_call = mock_audit.create_entry.call_args

                # Verify required fields in the audit entry
                assert audit_call.kwargs["action"] == "titer_prediction"
                assert audit_call.kwargs["entity_type"] == "batch"
                assert audit_call.kwargs["entity_id"] == batch_id
                assert audit_call.kwargs["user_id"] == "test-analyst"

                # Verify details contain model version and prediction info
                details = audit_call.kwargs["details"]
                assert "model_version" in details, "Audit details missing model_version"
                assert details["model_version"] == MOCK_PREDICTION["model_version"]
                assert "predicted_titer_g_l" in details, "Audit details missing predicted_titer_g_l"
                assert "prediction_day" in details, "Audit details missing prediction_day"
                assert details["prediction_day"] == prediction_day

                # Verify IP address is captured
                assert audit_call.kwargs["ip_address"] is not None, (
                    "Audit entry missing ip_address"
                )
        finally:
            app.dependency_overrides.pop(get_db, None)
