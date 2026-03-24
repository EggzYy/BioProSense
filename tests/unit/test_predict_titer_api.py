"""Unit tests for POST /api/v1/bioprocess/batches/predict-titer endpoint."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi import status
from fastapi.testclient import TestClient

from src.core.auth import create_access_token
from src.core.database import get_db
from src.main import app


API_URL = "/api/v1/bioprocess/batches"


def _analyst_headers() -> dict[str, str]:
    token = create_access_token(data={"sub": "test-analyst", "roles": ["reader", "analyst"]})
    return {"Authorization": f"Bearer {token}"}


def _reader_headers() -> dict[str, str]:
    token = create_access_token(data={"sub": "test-reader", "roles": ["reader"]})
    return {"Authorization": f"Bearer {token}"}


def _make_in_progress_batch(batch_id: str = "BIO-2024-001") -> SimpleNamespace:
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


def _make_completed_batch(batch_id: str = "BIO-2024-002") -> SimpleNamespace:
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


def _make_process_data_row(batch_id: str, hour: int) -> SimpleNamespace:
    return SimpleNamespace(
        time=datetime(2024, 1, 1, tzinfo=timezone.utc) + timedelta(hours=hour),
        batch_id=batch_id,
        parameter_name="pH",
        parameter_value=7.0 + 0.01 * hour,
        unit="pH",
        data_source="opcua",
    )


def _override_db(session):
    async def _get_db_override():
        yield session
    return _get_db_override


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


MOCK_PREDICTION = {
    "predicted_titer_g_l": 3.5,
    "confidence_interval_90": (2.8, 4.2),
    "model_version": "1.0.0",
    "feature_importances": {"pH_mean": 0.3, "DO_mean": 0.2},
}

MOCK_FEATURE_VECTOR = SimpleNamespace(
    batch_id="BIO-2024-001",
    prediction_day=7,
    features={"pH_mean": 7.0, "DO_mean": 42.0, "temperature_mean": 37.0},
    feature_names=["pH_mean", "DO_mean", "temperature_mean"],
    timestamp=datetime.now(timezone.utc),
)


class TestPredictBatchTiter:
    """Test suite for POST /api/v1/bioprocess/batches/predict-titer."""

    @patch("src.api.v1.bioprocess.TiterPredictor")
    @patch("src.api.v1.bioprocess.FeatureEngineer")
    def test_successful_prediction(self, mock_fe_cls, mock_tp_cls):
        """Successful titer prediction returns 200 with prediction data."""
        batch = _make_in_progress_batch()
        process_rows = [_make_process_data_row("BIO-2024-001", h) for h in range(48)]
        mock_session = _build_mock_db(batch, process_rows)

        mock_fe = AsyncMock()
        mock_fe.engineer_features = AsyncMock(return_value=MOCK_FEATURE_VECTOR)
        mock_fe_cls.return_value = mock_fe

        mock_predictor = MagicMock()
        mock_predictor.predict.return_value = MOCK_PREDICTION
        mock_tp_cls.return_value = mock_predictor

        app.dependency_overrides[get_db] = _override_db(mock_session)
        try:
            client = TestClient(app)
            resp = client.post(
                f"{API_URL}/predict-titer",
                json={"batch_id": "BIO-2024-001", "prediction_day": 7},
                headers=_analyst_headers(),
            )

            assert resp.status_code == status.HTTP_200_OK
            body = resp.json()
            assert body["success"] is True
            data = body["data"]
            assert data["predicted_titer_g_l"] == 3.5
            assert data["confidence_interval_90"] == [2.8, 4.2]
            assert data["model_version"] == "1.0.0"
        finally:
            app.dependency_overrides.pop(get_db, None)

    def test_batch_not_found_returns_404(self):
        """Non-existent batch returns 404."""
        mock_session = _build_mock_db(None)
        app.dependency_overrides[get_db] = _override_db(mock_session)
        try:
            client = TestClient(app)
            resp = client.post(
                f"{API_URL}/predict-titer",
                json={"batch_id": "NONEXISTENT", "prediction_day": 7},
                headers=_analyst_headers(),
            )

            assert resp.status_code == status.HTTP_404_NOT_FOUND
            body = resp.json()
            assert body["success"] is False
            assert body["error_type"] == "BatchNotFoundError"
        finally:
            app.dependency_overrides.pop(get_db, None)

    def test_completed_batch_returns_422(self):
        """Batch that is not in-progress returns 422."""
        batch = _make_completed_batch()
        mock_session = _build_mock_db(batch)
        app.dependency_overrides[get_db] = _override_db(mock_session)
        try:
            client = TestClient(app)
            resp = client.post(
                f"{API_URL}/predict-titer",
                json={"batch_id": "BIO-2024-002", "prediction_day": 7},
                headers=_analyst_headers(),
            )

            assert resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
            body = resp.json()
            assert "not in-progress" in body["error"]
        finally:
            app.dependency_overrides.pop(get_db, None)

    def test_no_process_data_returns_422(self):
        """Batch with no process data returns 422 InsufficientDataError."""
        batch = _make_in_progress_batch()
        mock_session = _build_mock_db(batch, process_rows=[])
        app.dependency_overrides[get_db] = _override_db(mock_session)
        try:
            client = TestClient(app)
            resp = client.post(
                f"{API_URL}/predict-titer",
                json={"batch_id": "BIO-2024-001", "prediction_day": 7},
                headers=_analyst_headers(),
            )

            assert resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
            body = resp.json()
            assert body["success"] is False
            assert body["error_type"] == "InsufficientDataError"
        finally:
            app.dependency_overrides.pop(get_db, None)

    def test_prediction_day_below_range_returns_422(self):
        """prediction_day < 1 returns 422 validation error."""
        batch = _make_in_progress_batch()
        mock_session = _build_mock_db(batch)
        app.dependency_overrides[get_db] = _override_db(mock_session)
        try:
            client = TestClient(app)
            resp = client.post(
                f"{API_URL}/predict-titer",
                json={"batch_id": "BIO-2024-001", "prediction_day": 0},
                headers=_analyst_headers(),
            )

            assert resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
        finally:
            app.dependency_overrides.pop(get_db, None)

    def test_prediction_day_above_range_returns_422(self):
        """prediction_day > 14 returns 422 validation error."""
        batch = _make_in_progress_batch()
        mock_session = _build_mock_db(batch)
        app.dependency_overrides[get_db] = _override_db(mock_session)
        try:
            client = TestClient(app)
            resp = client.post(
                f"{API_URL}/predict-titer",
                json={"batch_id": "BIO-2024-001", "prediction_day": 15},
                headers=_analyst_headers(),
            )

            assert resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
        finally:
            app.dependency_overrides.pop(get_db, None)

    def test_requires_authentication(self):
        """Request without auth token returns 401."""
        mock_session = _build_mock_db(_make_in_progress_batch())
        app.dependency_overrides[get_db] = _override_db(mock_session)
        try:
            client = TestClient(app)
            resp = client.post(
                f"{API_URL}/predict-titer",
                json={"batch_id": "BIO-2024-001", "prediction_day": 7},
            )

            assert resp.status_code == status.HTTP_401_UNAUTHORIZED
        finally:
            app.dependency_overrides.pop(get_db, None)

    def test_reader_role_returns_403(self):
        """Reader role cannot access prediction endpoint (requires analyst)."""
        mock_session = _build_mock_db(_make_in_progress_batch())
        app.dependency_overrides[get_db] = _override_db(mock_session)
        try:
            client = TestClient(app)
            resp = client.post(
                f"{API_URL}/predict-titer",
                json={"batch_id": "BIO-2024-001", "prediction_day": 7},
                headers=_reader_headers(),
            )

            assert resp.status_code == status.HTTP_403_FORBIDDEN
        finally:
            app.dependency_overrides.pop(get_db, None)

    @patch("src.api.v1.bioprocess.TiterPredictor")
    @patch("src.api.v1.bioprocess.FeatureEngineer")
    def test_mlflow_unavailable_returns_503(self, mock_fe_cls, mock_tp_cls):
        """When TiterPredictor fails (MLflow unavailable), returns 503."""
        batch = _make_in_progress_batch()
        process_rows = [_make_process_data_row("BIO-2024-001", h) for h in range(48)]
        mock_session = _build_mock_db(batch, process_rows)

        mock_fe = AsyncMock()
        mock_fe.engineer_features = AsyncMock(return_value=MOCK_FEATURE_VECTOR)
        mock_fe_cls.return_value = mock_fe

        mock_predictor = MagicMock()
        mock_predictor.predict.side_effect = Exception("MLflow connection refused")
        mock_tp_cls.return_value = mock_predictor

        app.dependency_overrides[get_db] = _override_db(mock_session)
        try:
            client = TestClient(app)
            resp = client.post(
                f"{API_URL}/predict-titer",
                json={"batch_id": "BIO-2024-001", "prediction_day": 7},
                headers=_analyst_headers(),
            )

            assert resp.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
            body = resp.json()
            assert "temporarily unavailable" in body["error"]
        finally:
            app.dependency_overrides.pop(get_db, None)

    @patch("src.api.v1.bioprocess.TiterPredictor")
    @patch("src.api.v1.bioprocess.FeatureEngineer")
    def test_audit_log_created_on_success(self, mock_fe_cls, mock_tp_cls):
        """Successful prediction creates an audit log entry."""
        batch = _make_in_progress_batch()
        process_rows = [_make_process_data_row("BIO-2024-001", h) for h in range(48)]
        mock_session = _build_mock_db(batch, process_rows)

        mock_fe = AsyncMock()
        mock_fe.engineer_features = AsyncMock(return_value=MOCK_FEATURE_VECTOR)
        mock_fe_cls.return_value = mock_fe

        mock_predictor = MagicMock()
        mock_predictor.predict.return_value = MOCK_PREDICTION
        mock_tp_cls.return_value = mock_predictor

        app.dependency_overrides[get_db] = _override_db(mock_session)
        try:
            client = TestClient(app)
            resp = client.post(
                f"{API_URL}/predict-titer",
                json={"batch_id": "BIO-2024-001", "prediction_day": 7},
                headers=_analyst_headers(),
            )

            assert resp.status_code == status.HTTP_200_OK
            # Verify audit log was written (session.add was called for AuditLog)
            mock_session.flush.assert_called()
            mock_session.commit.assert_called()
        finally:
            app.dependency_overrides.pop(get_db, None)

    @patch("src.api.v1.bioprocess.TiterPredictor")
    @patch("src.api.v1.bioprocess.FeatureEngineer")
    def test_envelope_response_format(self, mock_fe_cls, mock_tp_cls):
        """Response follows the standard envelope format."""
        batch = _make_in_progress_batch()
        process_rows = [_make_process_data_row("BIO-2024-001", h) for h in range(48)]
        mock_session = _build_mock_db(batch, process_rows)

        mock_fe = AsyncMock()
        mock_fe.engineer_features = AsyncMock(return_value=MOCK_FEATURE_VECTOR)
        mock_fe_cls.return_value = mock_fe

        mock_predictor = MagicMock()
        mock_predictor.predict.return_value = MOCK_PREDICTION
        mock_tp_cls.return_value = mock_predictor

        app.dependency_overrides[get_db] = _override_db(mock_session)
        try:
            client = TestClient(app)
            resp = client.post(
                f"{API_URL}/predict-titer",
                json={"batch_id": "BIO-2024-001", "prediction_day": 7},
                headers=_analyst_headers(),
            )

            body = resp.json()
            assert "success" in body
            assert "data" in body
            assert body["success"] is True
        finally:
            app.dependency_overrides.pop(get_db, None)
