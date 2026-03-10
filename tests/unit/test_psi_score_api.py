"""Unit tests for GET /api/v1/bioprocess/monitor/psi/{model_name} endpoint."""

from unittest.mock import AsyncMock, patch

from fastapi import status
from fastapi.testclient import TestClient

from src.core.auth import create_access_token
from src.core.database import get_db
from src.main import app
from src.modules.bioprocess.analytics.exceptions import InsufficientDataError


API_URL = "/api/v1/bioprocess/monitor/psi"
_BIOPROCESS_ROUTER = "src.api.v1.bioprocess"


def _auth_headers() -> dict[str, str]:
    token = create_access_token(data={"sub": "test-reader", "roles": ["reader"]})
    return {"Authorization": f"Bearer {token}"}


def _override_db(session):
    async def _get_db_override():
        yield session
    return _get_db_override


class TestGetPsiScore:
    """Test suite for GET /api/v1/bioprocess/monitor/psi/{model_name}."""

    def test_success_no_drift(self):
        """PSI below 0.2 returns drift_detected=False."""
        mock_session = AsyncMock()
        app.dependency_overrides[get_db] = _override_db(mock_session)
        try:
            with patch(f"{_BIOPROCESS_ROUTER}.ModelMonitor") as mm_cls, \
                 patch("mlflow.tracking.MlflowClient"):
                mm_inst = AsyncMock()
                mm_inst.calculate_psi.return_value = 0.05
                mm_cls.return_value = mm_inst

                client = TestClient(app)
                resp = client.get(f"{API_URL}/TiterPredictor", headers=_auth_headers())

            assert resp.status_code == status.HTTP_200_OK
            body = resp.json()
            assert body["success"] is True
            data = body["data"]
            assert data["model_name"] == "TiterPredictor"
            assert data["psi_score"] == 0.05
            assert data["drift_detected"] is False
            assert data["window_days"] == 30
            assert "timestamp" in data
        finally:
            app.dependency_overrides.pop(get_db, None)

    def test_success_drift_detected(self):
        """PSI >= 0.2 returns drift_detected=True."""
        mock_session = AsyncMock()
        app.dependency_overrides[get_db] = _override_db(mock_session)
        try:
            with patch(f"{_BIOPROCESS_ROUTER}.ModelMonitor") as mm_cls, \
                 patch("mlflow.tracking.MlflowClient"):
                mm_inst = AsyncMock()
                mm_inst.calculate_psi.return_value = 0.35
                mm_cls.return_value = mm_inst

                client = TestClient(app)
                resp = client.get(f"{API_URL}/TiterPredictor", headers=_auth_headers())

            assert resp.status_code == status.HTTP_200_OK
            body = resp.json()
            assert body["data"]["drift_detected"] is True
            assert body["data"]["psi_score"] == 0.35
        finally:
            app.dependency_overrides.pop(get_db, None)

    def test_drift_threshold_boundary(self):
        """PSI exactly 0.2 returns drift_detected=True."""
        mock_session = AsyncMock()
        app.dependency_overrides[get_db] = _override_db(mock_session)
        try:
            with patch(f"{_BIOPROCESS_ROUTER}.ModelMonitor") as mm_cls, \
                 patch("mlflow.tracking.MlflowClient"):
                mm_inst = AsyncMock()
                mm_inst.calculate_psi.return_value = 0.2
                mm_cls.return_value = mm_inst

                client = TestClient(app)
                resp = client.get(f"{API_URL}/TiterPredictor", headers=_auth_headers())

            assert resp.status_code == status.HTTP_200_OK
            body = resp.json()
            assert body["data"]["drift_detected"] is True
        finally:
            app.dependency_overrides.pop(get_db, None)

    def test_custom_window_days(self):
        """Custom window_days query param is forwarded to ModelMonitor."""
        mock_session = AsyncMock()
        app.dependency_overrides[get_db] = _override_db(mock_session)
        try:
            with patch(f"{_BIOPROCESS_ROUTER}.ModelMonitor") as mm_cls, \
                 patch("mlflow.tracking.MlflowClient"):
                mm_inst = AsyncMock()
                mm_inst.calculate_psi.return_value = 0.1
                mm_cls.return_value = mm_inst

                client = TestClient(app)
                resp = client.get(
                    f"{API_URL}/TiterPredictor",
                    params={"window_days": 14},
                    headers=_auth_headers(),
                )

            assert resp.status_code == status.HTTP_200_OK
            body = resp.json()
            assert body["data"]["window_days"] == 14
            mm_inst.calculate_psi.assert_called_once_with(
                model_name="TiterPredictor", window_days=14,
            )
        finally:
            app.dependency_overrides.pop(get_db, None)

    def test_unrecognized_model_returns_422(self):
        """ValueError from ModelMonitor (unrecognized model) returns 422."""
        mock_session = AsyncMock()
        app.dependency_overrides[get_db] = _override_db(mock_session)
        try:
            with patch(f"{_BIOPROCESS_ROUTER}.ModelMonitor") as mm_cls, \
                 patch("mlflow.tracking.MlflowClient"):
                mm_inst = AsyncMock()
                mm_inst.calculate_psi.side_effect = ValueError(
                    "No Production version found for model 'UnknownModel'"
                )
                mm_cls.return_value = mm_inst

                client = TestClient(app)
                resp = client.get(f"{API_URL}/UnknownModel", headers=_auth_headers())

            assert resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
        finally:
            app.dependency_overrides.pop(get_db, None)

    def test_insufficient_data_returns_422(self):
        """InsufficientDataError from ModelMonitor returns 422."""
        mock_session = AsyncMock()
        app.dependency_overrides[get_db] = _override_db(mock_session)
        try:
            with patch(f"{_BIOPROCESS_ROUTER}.ModelMonitor") as mm_cls, \
                 patch("mlflow.tracking.MlflowClient"):
                mm_inst = AsyncMock()
                mm_inst.calculate_psi.side_effect = InsufficientDataError(
                    operation="psi_calculation", required=100, available=5,
                )
                mm_cls.return_value = mm_inst

                client = TestClient(app)
                resp = client.get(f"{API_URL}/TiterPredictor", headers=_auth_headers())

            assert resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
        finally:
            app.dependency_overrides.pop(get_db, None)

    def test_requires_authentication(self):
        """Request without auth token returns 401."""
        mock_session = AsyncMock()
        app.dependency_overrides[get_db] = _override_db(mock_session)
        try:
            client = TestClient(app)
            resp = client.get(f"{API_URL}/TiterPredictor")
            assert resp.status_code == status.HTTP_401_UNAUTHORIZED
        finally:
            app.dependency_overrides.pop(get_db, None)

    def test_envelope_response_format(self):
        """Response follows the standard envelope format."""
        mock_session = AsyncMock()
        app.dependency_overrides[get_db] = _override_db(mock_session)
        try:
            with patch(f"{_BIOPROCESS_ROUTER}.ModelMonitor") as mm_cls, \
                 patch("mlflow.tracking.MlflowClient"):
                mm_inst = AsyncMock()
                mm_inst.calculate_psi.return_value = 0.0
                mm_cls.return_value = mm_inst

                client = TestClient(app)
                resp = client.get(f"{API_URL}/TiterPredictor", headers=_auth_headers())

            body = resp.json()
            assert "success" in body
            assert "data" in body
            assert body["success"] is True
        finally:
            app.dependency_overrides.pop(get_db, None)
