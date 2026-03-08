"""Integration tests for prediction and monitoring endpoints.

Tests the full request → response pipeline for each prediction endpoint
with mocked ML models and database dependencies.

Requirements: 2.1, 3.1, 4.1, 5.1, 6.2, 9.5, 10.1
"""

from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import status
from httpx import ASGITransport, AsyncClient

from src.core.auth import create_access_token
from src.main import app
from src.schemas.predictive_models import FeatureVector

BASE_URL = "http://test"

# ---------------------------------------------------------------------------
# Shared mock return values
# ---------------------------------------------------------------------------

_FEATURE_VECTOR = FeatureVector(
    batch_id="BIO-2024-001",
    prediction_day=7,
    features={"pH_mean_day1": 7.0, "pH_std_day1": 0.1, "DO_mean_day1": 40.0},
    feature_names=["pH_mean_day1", "pH_std_day1", "DO_mean_day1"],
    timestamp=datetime.now(timezone.utc),
)

_TITER_RESULT = {
    "predicted_titer_g_l": 4.5,
    "confidence_interval_90": (3.8, 5.2),
    "model_version": "1.0.0",
    "feature_importances": {"pH_mean_day1": 0.3, "DO_mean_day1": 0.2},
}

_IMPURITY_RESULT = {
    "classification": "accept",
    "confidence": 0.85,
    "impurity_predictions": {
        "HCP_ppm": 50.0,
        "aggregates_pct": 2.0,
        "charge_variants_pct": 5.0,
    },
    "model_version": "1.0.0",
}

_VIABILITY_RESULT = {
    "forecast": [
        {"hour": 1, "timestamp": "2024-01-08T01:00:00", "viability_pct": 92.0},
    ],
    "alert_triggered": False,
    "alert_time": None,
    "model_version": "1.0.0",
    "forecast_horizon_hours": 24,
}

_DOWNSTREAM_RESULT = {
    "predicted_yield_pct": 88.5,
    "confidence_interval_90": (82.0, 95.0),
    "risk_level": "low",
    "model_version": "1.0.0",
}

_ROUTER = "src.modules.bioprocess.models.router"


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture()
def analyst_headers() -> dict[str, str]:
    token = create_access_token(
        data={"sub": "int-analyst", "roles": ["reader", "analyst"]}
    )
    return {"Authorization": f"Bearer {token}"}


def _mock_audit_logger() -> AsyncMock:
    logger = AsyncMock()
    logger.log_prediction = AsyncMock()
    logger.log = MagicMock()
    return logger


def _mock_security_logger() -> AsyncMock:
    logger = AsyncMock()
    logger.log_request = AsyncMock()
    return logger


# ---------------------------------------------------------------------------
# 1. Titer prediction pipeline  (Req 2.1)
# ---------------------------------------------------------------------------


class TestTiterPredictionEndpoint:
    @pytest.mark.asyncio
    async def test_full_titer_pipeline(self, analyst_headers):
        audit = _mock_audit_logger()
        sec = _mock_security_logger()

        with (
            patch(f"{_ROUTER}.FeatureEngineer") as fe_cls,
            patch(f"{_ROUTER}.TiterPredictor") as tp_cls,
            patch(f"{_ROUTER}.InputValidator") as iv_cls,
            patch(f"{_ROUTER}.PredictiveAuditLogger", return_value=audit),
            patch(f"{_ROUTER}.SecurityLogger", return_value=sec),
            patch(f"{_ROUTER}.ModelMonitor"),
        ):
            fe_inst = AsyncMock()
            fe_inst.engineer_features.return_value = _FEATURE_VECTOR
            fe_cls.return_value = fe_inst

            tp_inst = MagicMock()
            tp_inst.predict.return_value = _TITER_RESULT
            tp_cls.return_value = tp_inst

            iv_inst = MagicMock()
            iv_inst.validate_dict = MagicMock()
            iv_cls.return_value = iv_inst

            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url=BASE_URL) as client:
                resp = await client.post(
                    "/api/v1/predict/titer",
                    json={"batch_id": "BIO-2024-001", "prediction_day": 7},
                    headers=analyst_headers,
                )

            assert resp.status_code == status.HTTP_200_OK
            body = resp.json()
            assert body["success"] is True
            assert body["data"]["prediction"] == 4.5
            assert body["data"]["model_name"] == "TiterPredictor"
            assert body["data"]["model_version"] == "1.0.0"
            assert body["data"]["confidence_interval"]["lower"] == 3.8
            assert body["data"]["confidence_interval"]["upper"] == 5.2


# ---------------------------------------------------------------------------
# 2. Impurity classification pipeline  (Req 3.1)
# ---------------------------------------------------------------------------


class TestImpurityClassificationEndpoint:
    @pytest.mark.asyncio
    async def test_full_impurity_pipeline(self, analyst_headers):
        audit = _mock_audit_logger()
        sec = _mock_security_logger()

        with (
            patch(f"{_ROUTER}.FeatureEngineer") as fe_cls,
            patch(f"{_ROUTER}.ImpurityClassifier") as ic_cls,
            patch(f"{_ROUTER}.InputValidator") as iv_cls,
            patch(f"{_ROUTER}.PredictiveAuditLogger", return_value=audit),
            patch(f"{_ROUTER}.SecurityLogger", return_value=sec),
            patch(f"{_ROUTER}.ModelMonitor"),
        ):
            fe_inst = AsyncMock()
            fe_inst.engineer_features.return_value = _FEATURE_VECTOR
            fe_cls.return_value = fe_inst

            ic_inst = MagicMock()
            ic_inst.classify.return_value = _IMPURITY_RESULT
            ic_cls.return_value = ic_inst

            iv_inst = MagicMock()
            iv_inst.validate_dict = MagicMock()
            iv_cls.return_value = iv_inst

            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url=BASE_URL) as client:
                resp = await client.post(
                    "/api/v1/predict/impurity",
                    json={"batch_id": "BIO-2024-001", "prediction_day": 7},
                    headers=analyst_headers,
                )

            assert resp.status_code == status.HTTP_200_OK
            body = resp.json()
            assert body["success"] is True
            assert body["data"]["classification"] == "accept"
            assert body["data"]["confidence"] == 0.85
            assert body["data"]["model_name"] == "ImpurityClassifier"


# ---------------------------------------------------------------------------
# 3. Viability forecast pipeline  (Req 4.1)
# ---------------------------------------------------------------------------


class TestViabilityForecastEndpoint:
    @pytest.mark.asyncio
    async def test_full_viability_pipeline(self, analyst_headers):
        audit = _mock_audit_logger()
        sec = _mock_security_logger()

        with (
            patch(f"{_ROUTER}.ViabilityTrajectoryModel") as vm_cls,
            patch(f"{_ROUTER}.PredictiveAuditLogger", return_value=audit),
            patch(f"{_ROUTER}.SecurityLogger", return_value=sec),
            patch(f"{_ROUTER}.ModelMonitor"),
        ):
            vm_inst = AsyncMock()
            vm_inst.forecast.return_value = _VIABILITY_RESULT
            vm_cls.return_value = vm_inst

            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url=BASE_URL) as client:
                resp = await client.post(
                    "/api/v1/predict/viability",
                    json={
                        "batch_id": "BIO-2024-001",
                        "current_day": 7,
                        "forecast_hours": 24,
                    },
                    headers=analyst_headers,
                )

            assert resp.status_code == status.HTTP_200_OK
            body = resp.json()
            assert body["success"] is True
            assert body["data"]["alert_triggered"] is False
            assert body["data"]["model_name"] == "ViabilityTrajectory"
            assert body["data"]["forecast_horizon_hours"] == 24


# ---------------------------------------------------------------------------
# 4. Downstream yield pipeline  (Req 5.1)
# ---------------------------------------------------------------------------


class TestDownstreamYieldEndpoint:
    @pytest.mark.asyncio
    async def test_full_downstream_yield_pipeline(self, analyst_headers):
        audit = _mock_audit_logger()
        sec = _mock_security_logger()

        with (
            patch(f"{_ROUTER}.FeatureEngineer") as fe_cls,
            patch(f"{_ROUTER}.DownstreamYieldModel") as dy_cls,
            patch(f"{_ROUTER}.InputValidator") as iv_cls,
            patch(f"{_ROUTER}.PredictiveAuditLogger", return_value=audit),
            patch(f"{_ROUTER}.SecurityLogger", return_value=sec),
            patch(f"{_ROUTER}.ModelMonitor"),
        ):
            fe_inst = AsyncMock()
            fe_inst.engineer_features.return_value = _FEATURE_VECTOR
            fe_cls.return_value = fe_inst

            dy_inst = MagicMock()
            dy_inst.predict_yield.return_value = _DOWNSTREAM_RESULT
            dy_cls.return_value = dy_inst

            iv_inst = MagicMock()
            iv_inst.validate_dict = MagicMock()
            iv_cls.return_value = iv_inst

            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url=BASE_URL) as client:
                resp = await client.post(
                    "/api/v1/predict/downstream-yield",
                    json={"batch_id": "BIO-2024-001", "prediction_day": 7},
                    headers=analyst_headers,
                )

            assert resp.status_code == status.HTTP_200_OK
            body = resp.json()
            assert body["success"] is True
            assert body["data"]["prediction"] == 88.5
            assert body["data"]["risk_level"] == "low"
            assert body["data"]["confidence_interval"]["lower"] == 82.0
            assert body["data"]["confidence_interval"]["upper"] == 95.0


# ---------------------------------------------------------------------------
# 5. PSI monitoring endpoint  (Req 6.2)
# ---------------------------------------------------------------------------


class TestPSIMonitoringEndpoint:
    @pytest.mark.asyncio
    async def test_psi_monitoring(self, analyst_headers):
        audit = _mock_audit_logger()
        sec = _mock_security_logger()

        with (
            patch(f"{_ROUTER}.PredictiveAuditLogger", return_value=audit),
            patch(f"{_ROUTER}.SecurityLogger", return_value=sec),
            patch(f"{_ROUTER}.ModelMonitor") as mm_cls,
            patch("mlflow.tracking.MlflowClient"),
        ):
            mm_inst = AsyncMock()
            mm_inst.calculate_psi.return_value = 0.15
            mm_cls.return_value = mm_inst

            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url=BASE_URL) as client:
                resp = await client.get(
                    "/api/v1/monitor/psi/TiterPredictor",
                    params={"window_days": 30},
                    headers=analyst_headers,
                )

            assert resp.status_code == status.HTTP_200_OK
            body = resp.json()
            assert body["success"] is True
            assert body["data"]["psi_score"] == 0.15
            assert body["data"]["model_name"] == "TiterPredictor"
            assert body["data"]["drift_detected"] is False


# ---------------------------------------------------------------------------
# 6. Error responses  (Req 9.5)
# ---------------------------------------------------------------------------


class TestErrorResponses:
    @pytest.mark.asyncio
    async def test_insufficient_data_returns_422(self, analyst_headers):
        """InsufficientDataError from FeatureEngineer → 422."""
        from src.schemas.predictive_models import InsufficientDataError

        audit = _mock_audit_logger()
        sec = _mock_security_logger()

        with (
            patch(f"{_ROUTER}.FeatureEngineer") as fe_cls,
            patch(f"{_ROUTER}.PredictiveAuditLogger", return_value=audit),
            patch(f"{_ROUTER}.SecurityLogger", return_value=sec),
        ):
            fe_inst = AsyncMock()
            fe_inst.engineer_features.side_effect = InsufficientDataError(
                "pH", required=10, available=3
            )
            fe_cls.return_value = fe_inst

            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url=BASE_URL) as client:
                resp = await client.post(
                    "/api/v1/predict/titer",
                    json={"batch_id": "BIO-2024-001", "prediction_day": 7},
                    headers=analyst_headers,
                )

            assert resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY

    @pytest.mark.asyncio
    async def test_outlier_input_returns_422(self, analyst_headers):
        """OutlierInputError from InputValidator → 422."""
        from src.modules.bioprocess.models.utils.input_validator import (
            OutlierInputError,
        )

        audit = _mock_audit_logger()
        sec = _mock_security_logger()

        with (
            patch(f"{_ROUTER}.FeatureEngineer") as fe_cls,
            patch(f"{_ROUTER}.InputValidator") as iv_cls,
            patch(f"{_ROUTER}.PredictiveAuditLogger", return_value=audit),
            patch(f"{_ROUTER}.SecurityLogger", return_value=sec),
        ):
            fe_inst = AsyncMock()
            fe_inst.engineer_features.return_value = _FEATURE_VECTOR
            fe_cls.return_value = fe_inst

            iv_inst = MagicMock()
            iv_inst.validate_dict.side_effect = OutlierInputError(
                ["Feature 'pH_mean_day1' exceeds 5σ"]
            )
            iv_cls.return_value = iv_inst

            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url=BASE_URL) as client:
                resp = await client.post(
                    "/api/v1/predict/titer",
                    json={"batch_id": "BIO-2024-001", "prediction_day": 7},
                    headers=analyst_headers,
                )

            assert resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY

    @pytest.mark.asyncio
    async def test_database_unavailable_returns_503(self, analyst_headers):
        """DatabaseUnavailableError from FeatureEngineer → 503."""
        from src.modules.bioprocess.models.feature_engineering import (
            DatabaseUnavailableError,
        )

        audit = _mock_audit_logger()
        sec = _mock_security_logger()

        with (
            patch(f"{_ROUTER}.FeatureEngineer") as fe_cls,
            patch(f"{_ROUTER}.PredictiveAuditLogger", return_value=audit),
            patch(f"{_ROUTER}.SecurityLogger", return_value=sec),
        ):
            fe_inst = AsyncMock()
            fe_inst.engineer_features.side_effect = DatabaseUnavailableError(
                "TimescaleDB unreachable"
            )
            fe_cls.return_value = fe_inst

            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url=BASE_URL) as client:
                resp = await client.post(
                    "/api/v1/predict/titer",
                    json={"batch_id": "BIO-2024-001", "prediction_day": 7},
                    headers=analyst_headers,
                )

            assert resp.status_code == status.HTTP_503_SERVICE_UNAVAILABLE

    @pytest.mark.asyncio
    async def test_generic_exception_returns_500(self, analyst_headers):
        """Unexpected exception → 500."""
        audit = _mock_audit_logger()
        sec = _mock_security_logger()

        with (
            patch(f"{_ROUTER}.FeatureEngineer") as fe_cls,
            patch(f"{_ROUTER}.PredictiveAuditLogger", return_value=audit),
            patch(f"{_ROUTER}.SecurityLogger", return_value=sec),
        ):
            fe_inst = AsyncMock()
            fe_inst.engineer_features.side_effect = RuntimeError("boom")
            fe_cls.return_value = fe_inst

            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url=BASE_URL) as client:
                resp = await client.post(
                    "/api/v1/predict/titer",
                    json={"batch_id": "BIO-2024-001", "prediction_day": 7},
                    headers=analyst_headers,
                )

            assert resp.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR

    @pytest.mark.asyncio
    async def test_no_auth_token_returns_401(self):
        """Missing Authorization header → 401."""
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url=BASE_URL) as client:
            resp = await client.post(
                "/api/v1/predict/titer",
                json={"batch_id": "BIO-2024-001", "prediction_day": 7},
            )

        assert resp.status_code == status.HTTP_401_UNAUTHORIZED

    @pytest.mark.asyncio
    async def test_model_unavailable_returns_500(self, analyst_headers):
        """Exception from model predict → 500."""
        audit = _mock_audit_logger()
        sec = _mock_security_logger()

        with (
            patch(f"{_ROUTER}.FeatureEngineer") as fe_cls,
            patch(f"{_ROUTER}.TiterPredictor") as tp_cls,
            patch(f"{_ROUTER}.InputValidator") as iv_cls,
            patch(f"{_ROUTER}.PredictiveAuditLogger", return_value=audit),
            patch(f"{_ROUTER}.SecurityLogger", return_value=sec),
        ):
            fe_inst = AsyncMock()
            fe_inst.engineer_features.return_value = _FEATURE_VECTOR
            fe_cls.return_value = fe_inst

            iv_inst = MagicMock()
            iv_inst.validate_dict = MagicMock()
            iv_cls.return_value = iv_inst

            tp_inst = MagicMock()
            tp_inst.predict.side_effect = Exception("Model unavailable")
            tp_cls.return_value = tp_inst

            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url=BASE_URL) as client:
                resp = await client.post(
                    "/api/v1/predict/titer",
                    json={"batch_id": "BIO-2024-001", "prediction_day": 7},
                    headers=analyst_headers,
                )

            assert resp.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR


# ---------------------------------------------------------------------------
# 7. Audit log entries  (Req 10.1)
# ---------------------------------------------------------------------------


class TestAuditLogEntries:
    @pytest.mark.asyncio
    async def test_titer_prediction_creates_audit_entry(self, analyst_headers):
        """Verify PredictiveAuditLogger.log_prediction called after titer prediction."""
        audit = _mock_audit_logger()
        sec = _mock_security_logger()

        with (
            patch(f"{_ROUTER}.FeatureEngineer") as fe_cls,
            patch(f"{_ROUTER}.TiterPredictor") as tp_cls,
            patch(f"{_ROUTER}.InputValidator") as iv_cls,
            patch(f"{_ROUTER}.PredictiveAuditLogger", return_value=audit),
            patch(f"{_ROUTER}.SecurityLogger", return_value=sec),
            patch(f"{_ROUTER}.ModelMonitor"),
        ):
            fe_inst = AsyncMock()
            fe_inst.engineer_features.return_value = _FEATURE_VECTOR
            fe_cls.return_value = fe_inst

            tp_inst = MagicMock()
            tp_inst.predict.return_value = _TITER_RESULT
            tp_cls.return_value = tp_inst

            iv_inst = MagicMock()
            iv_inst.validate_dict = MagicMock()
            iv_cls.return_value = iv_inst

            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url=BASE_URL) as client:
                resp = await client.post(
                    "/api/v1/predict/titer",
                    json={"batch_id": "BIO-2024-001", "prediction_day": 7},
                    headers=analyst_headers,
                )

            assert resp.status_code == status.HTTP_200_OK
            audit.log_prediction.assert_called_once()
            call_kwargs = audit.log_prediction.call_args.kwargs
            assert call_kwargs["user_id"] == "int-analyst"
            assert call_kwargs["batch_id"] == "BIO-2024-001"
            assert call_kwargs["model_name"] == "TiterPredictor"
            assert call_kwargs["model_version"] == "1.0.0"
            assert call_kwargs["raw_input_features"] == _FEATURE_VECTOR.features

    @pytest.mark.asyncio
    async def test_impurity_prediction_creates_audit_entry(self, analyst_headers):
        """Verify audit log for impurity classification."""
        audit = _mock_audit_logger()
        sec = _mock_security_logger()

        with (
            patch(f"{_ROUTER}.FeatureEngineer") as fe_cls,
            patch(f"{_ROUTER}.ImpurityClassifier") as ic_cls,
            patch(f"{_ROUTER}.InputValidator") as iv_cls,
            patch(f"{_ROUTER}.PredictiveAuditLogger", return_value=audit),
            patch(f"{_ROUTER}.SecurityLogger", return_value=sec),
            patch(f"{_ROUTER}.ModelMonitor"),
        ):
            fe_inst = AsyncMock()
            fe_inst.engineer_features.return_value = _FEATURE_VECTOR
            fe_cls.return_value = fe_inst

            ic_inst = MagicMock()
            ic_inst.classify.return_value = _IMPURITY_RESULT
            ic_cls.return_value = ic_inst

            iv_inst = MagicMock()
            iv_inst.validate_dict = MagicMock()
            iv_cls.return_value = iv_inst

            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url=BASE_URL) as client:
                resp = await client.post(
                    "/api/v1/predict/impurity",
                    json={"batch_id": "BIO-2024-001", "prediction_day": 7},
                    headers=analyst_headers,
                )

            assert resp.status_code == status.HTTP_200_OK
            audit.log_prediction.assert_called_once()
            call_kwargs = audit.log_prediction.call_args.kwargs
            assert call_kwargs["model_name"] == "ImpurityClassifier"
