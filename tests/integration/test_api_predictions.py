"""Integration tests for prediction endpoints on the bioprocess router.

Covers:
- POST /api/v1/bioprocess/batches/predict-titer
- POST /api/v1/bioprocess/batches/predict-viability
- POST /api/v1/bioprocess/batches/classify-impurity
- POST /api/v1/bioprocess/batches/predict-downstream-yield
- GET  /api/v1/bioprocess/monitor/psi/{model_name}
- 422 for non-in-progress batch / insufficient data
- Audit log creation verification

Requirements: 9.1, 9.2, 9.3
"""

from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import status

from src.schemas.predictive_models import FeatureVector

# ---------------------------------------------------------------------------
# URL helpers
# ---------------------------------------------------------------------------

_BIO = "/api/v1/bioprocess"


def _titer_url(batch_id: str) -> str:
    return f"{_BIO}/batches/predict-titer"


def _viability_url(batch_id: str) -> str:
    return f"{_BIO}/batches/predict-viability"


def _impurity_url(batch_id: str) -> str:
    return f"{_BIO}/batches/classify-impurity"


def _yield_url(batch_id: str) -> str:
    return f"{_BIO}/batches/predict-downstream-yield"


def _psi_url(model_name: str) -> str:
    return f"{_BIO}/monitor/psi/{model_name}"


# ---------------------------------------------------------------------------
# Shared mock data
# ---------------------------------------------------------------------------

_FEATURE_VECTOR = FeatureVector(
    batch_id="BIO-2024-001",
    prediction_day=7,
    features={"pH_mean": 7.0, "DO_mean": 40.0, "temp_mean": 37.0},
    feature_names=["pH_mean", "DO_mean", "temp_mean"],
    timestamp=datetime.now(timezone.utc),
)

_TITER_RESULT = {
    "predicted_titer_g_l": 4.2,
    "confidence_interval_90": (3.5, 4.9),
    "model_version": "1.0.0",
    "feature_importances": {"pH_mean": 0.4},
}

_VIABILITY_RESULT = {
    "forecast": [{"hour": 1, "viability_pct": 90.0}],
    "alert_triggered": False,
    "alert_time": None,
    "model_version": "1.0.0",
    "forecast_horizon_hours": 48,
}

_IMPURITY_RESULT = {
    "classification": "accept",
    "confidence": 0.92,
    "impurity_predictions": {"HCP_ppm": 45.0, "aggregates_pct": 1.5},
    "model_version": "1.0.0",
}

_YIELD_RESULT = {
    "predicted_yield_pct": 87.3,
    "confidence_interval_90": (80.0, 94.0),
    "risk_level": "low",
    "model_version": "1.0.0",
}


# ---------------------------------------------------------------------------
# Patch targets (bioprocess router)
# ---------------------------------------------------------------------------

_API = "src.api.v1.bioprocess"


def _patch_titer_deps():
    """Context manager that patches FeatureEngineer, TiterPredictor, AuditLogger."""
    fe = AsyncMock()
    fe.engineer_features.return_value = _FEATURE_VECTOR

    tp = MagicMock()
    tp.predict.return_value = _TITER_RESULT

    audit = AsyncMock()
    audit.create_entry = AsyncMock()

    return (
        patch(f"{_API}.FeatureEngineer", return_value=fe),
        patch(f"{_API}.TiterPredictor", return_value=tp),
        patch(f"{_API}.AuditLogger", return_value=audit),
        audit,
    )


def _patch_viability_deps():
    vm = AsyncMock()
    vm.forecast.return_value = _VIABILITY_RESULT
    audit = AsyncMock()
    audit.create_entry = AsyncMock()
    return (
        patch(f"{_API}.ViabilityTrajectoryModel", return_value=vm),
        patch(f"{_API}.AuditLogger", return_value=audit),
        audit,
    )


def _patch_impurity_deps():
    fe = AsyncMock()
    fe.engineer_features.return_value = _FEATURE_VECTOR
    ic = MagicMock()
    ic.classify.return_value = _IMPURITY_RESULT
    iv = MagicMock()
    iv.validate_dict = MagicMock()
    audit = AsyncMock()
    audit.create_entry = AsyncMock()
    return (
        patch(f"{_API}.FeatureEngineer", return_value=fe),
        patch(f"{_API}.ImpurityClassifier", return_value=ic),
        patch(f"{_API}.InputValidator", return_value=iv),
        patch(f"{_API}.AuditLogger", return_value=audit),
        audit,
    )


def _patch_yield_deps():
    fe = AsyncMock()
    fe.engineer_features.return_value = _FEATURE_VECTOR
    dy = MagicMock()
    dy.predict_yield.return_value = _YIELD_RESULT
    iv = MagicMock()
    iv.validate_dict = MagicMock()
    audit = AsyncMock()
    audit.create_entry = AsyncMock()
    return (
        patch(f"{_API}.FeatureEngineer", return_value=fe),
        patch(f"{_API}.DownstreamYieldModel", return_value=dy),
        patch(f"{_API}.InputValidator", return_value=iv),
        patch(f"{_API}.AuditLogger", return_value=audit),
        audit,
    )


# =========================================================================
# 1. Titer Prediction
# =========================================================================


@pytest.mark.integration
class TestTiterPrediction:
    @pytest.mark.asyncio
    async def test_predict_titer_success(self, client, analyst_headers):
        """In-progress batch (INTG-005) returns valid titer prediction."""
        p1, p2, p3, audit = _patch_titer_deps()
        with p1, p2, p3:
            resp = await client.post(
                _titer_url("INTG-005"),
                json={"batch_id": "INTG-005", "prediction_day": 7},
                headers=analyst_headers,
            )
        assert resp.status_code == status.HTTP_200_OK
        body = resp.json()
        assert body["success"] is True
        assert body["data"]["predicted_titer_g_l"] == 4.2
        assert body["data"]["model_version"] == "1.0.0"

    @pytest.mark.asyncio
    async def test_predict_titer_non_in_progress_returns_422(self, client, analyst_headers):
        """Released batch (INTG-001) should be rejected with 422."""
        resp = await client.post(
            _titer_url("INTG-001"),
            json={"batch_id": "INTG-001", "prediction_day": 7},
            headers=analyst_headers,
        )
        assert resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY

    @pytest.mark.asyncio
    async def test_predict_titer_not_found(self, client, analyst_headers):
        resp = await client.post(
            _titer_url("NONEXISTENT"),
            json={"batch_id": "NONEXISTENT", "prediction_day": 7},
            headers=analyst_headers,
        )
        assert resp.status_code == status.HTTP_404_NOT_FOUND

    @pytest.mark.asyncio
    async def test_predict_titer_requires_analyst(self, client, reader_headers):
        resp = await client.post(
            _titer_url("INTG-005"),
            json={"batch_id": "INTG-005", "prediction_day": 7},
            headers=reader_headers,
        )
        assert resp.status_code == status.HTTP_403_FORBIDDEN

    @pytest.mark.asyncio
    async def test_predict_titer_audit_log(self, client, analyst_headers):
        """Successful prediction should create an audit log entry."""
        p1, p2, p3, audit = _patch_titer_deps()
        with p1, p2, p3:
            resp = await client.post(
                _titer_url("INTG-005"),
                json={"batch_id": "INTG-005", "prediction_day": 7},
                headers=analyst_headers,
            )
        assert resp.status_code == status.HTTP_200_OK
        audit.create_entry.assert_called_once()
        call_kwargs = audit.create_entry.call_args.kwargs
        assert call_kwargs["action"] == "titer_prediction"
        assert call_kwargs["entity_id"] == "INTG-005"

    @pytest.mark.asyncio
    async def test_predict_titer_invalid_day_returns_422(self, client, analyst_headers):
        resp = await client.post(
            _titer_url("INTG-005"),
            json={"batch_id": "INTG-005", "prediction_day": 20},
            headers=analyst_headers,
        )
        assert resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY


# =========================================================================
# 2. Viability Prediction
# =========================================================================


@pytest.mark.integration
class TestViabilityPrediction:
    @pytest.mark.asyncio
    async def test_predict_viability_success(self, client, analyst_headers):
        p1, p2, audit = _patch_viability_deps()
        with p1, p2:
            resp = await client.post(
                _viability_url("INTG-005"),
                json={"batch_id": "INTG-005", "current_day": 5, "forecast_hours": 48},
                headers=analyst_headers,
            )
        assert resp.status_code == status.HTTP_200_OK
        body = resp.json()
        assert body["success"] is True
        data = body["data"]
        assert "alert_triggered" in data
        assert isinstance(data["alert_triggered"], bool)
        assert "forecast_horizon_hours" in data
        assert "model_version" in data

    @pytest.mark.asyncio
    async def test_predict_viability_not_found(self, client, analyst_headers):
        p1, p2, _ = _patch_viability_deps()
        with p1, p2:
            resp = await client.post(
                _viability_url("NONEXISTENT"),
                json={"batch_id": "NONEXISTENT", "current_day": 5, "forecast_hours": 24},
                headers=analyst_headers,
            )
        assert resp.status_code == status.HTTP_404_NOT_FOUND

    @pytest.mark.asyncio
    async def test_predict_viability_requires_analyst(self, client, reader_headers):
        resp = await client.post(
            _viability_url("INTG-005"),
            json={"batch_id": "INTG-005", "current_day": 5, "forecast_hours": 24},
            headers=reader_headers,
        )
        assert resp.status_code == status.HTTP_403_FORBIDDEN

    @pytest.mark.asyncio
    async def test_predict_viability_audit_log(self, client, analyst_headers):
        p1, p2, audit = _patch_viability_deps()
        with p1, p2:
            resp = await client.post(
                _viability_url("INTG-005"),
                json={"batch_id": "INTG-005", "current_day": 5, "forecast_hours": 48},
                headers=analyst_headers,
            )
        assert resp.status_code == status.HTTP_200_OK
        audit.create_entry.assert_called_once()


# =========================================================================
# 3. Impurity Classification
# =========================================================================


@pytest.mark.integration
class TestImpurityClassification:
    @pytest.mark.asyncio
    async def test_classify_impurity_success(self, client, analyst_headers):
        p1, p2, p3, p4, audit = _patch_impurity_deps()
        with p1, p2, p3, p4:
            resp = await client.post(
                _impurity_url("INTG-005"),
                json={"batch_id": "INTG-005", "prediction_day": 7},
                headers=analyst_headers,
            )
        assert resp.status_code == status.HTTP_200_OK
        body = resp.json()
        data = body["data"]
        assert data["classification"] in ("accept", "reject")
        assert 0.0 <= data["confidence"] <= 1.0
        assert "impurity_predictions" in data

    @pytest.mark.asyncio
    async def test_classify_impurity_not_found(self, client, analyst_headers):
        p1, p2, p3, p4, _ = _patch_impurity_deps()
        with p1, p2, p3, p4:
            resp = await client.post(
                _impurity_url("NONEXISTENT"),
                json={"batch_id": "NONEXISTENT", "prediction_day": 7},
                headers=analyst_headers,
            )
        assert resp.status_code == status.HTTP_404_NOT_FOUND

    @pytest.mark.asyncio
    async def test_classify_impurity_requires_analyst(self, client, reader_headers):
        resp = await client.post(
            _impurity_url("INTG-005"),
            json={"batch_id": "INTG-005", "prediction_day": 7},
            headers=reader_headers,
        )
        assert resp.status_code == status.HTTP_403_FORBIDDEN

    @pytest.mark.asyncio
    async def test_classify_impurity_audit_log(self, client, analyst_headers):
        p1, p2, p3, p4, audit = _patch_impurity_deps()
        with p1, p2, p3, p4:
            resp = await client.post(
                _impurity_url("INTG-005"),
                json={"batch_id": "INTG-005", "prediction_day": 7},
                headers=analyst_headers,
            )
        assert resp.status_code == status.HTTP_200_OK
        audit.create_entry.assert_called_once()


# =========================================================================
# 4. Downstream Yield Prediction
# =========================================================================


@pytest.mark.integration
class TestDownstreamYieldPrediction:
    @pytest.mark.asyncio
    async def test_predict_yield_success(self, client, analyst_headers):
        p1, p2, p3, p4, audit = _patch_yield_deps()
        with p1, p2, p3, p4:
            resp = await client.post(
                _yield_url("INTG-005"),
                json={"batch_id": "INTG-005", "prediction_day": 10},
                headers=analyst_headers,
            )
        assert resp.status_code == status.HTTP_200_OK
        body = resp.json()
        data = body["data"]
        assert isinstance(data["predicted_yield_pct"], float)
        assert data["risk_level"] in ("low", "medium", "high")

    @pytest.mark.asyncio
    async def test_predict_yield_not_found(self, client, analyst_headers):
        p1, p2, p3, p4, _ = _patch_yield_deps()
        with p1, p2, p3, p4:
            resp = await client.post(
                _yield_url("NONEXISTENT"),
                json={"batch_id": "NONEXISTENT", "prediction_day": 7},
                headers=analyst_headers,
            )
        assert resp.status_code == status.HTTP_404_NOT_FOUND

    @pytest.mark.asyncio
    async def test_predict_yield_requires_analyst(self, client, reader_headers):
        resp = await client.post(
            _yield_url("INTG-005"),
            json={"batch_id": "INTG-005", "prediction_day": 7},
            headers=reader_headers,
        )
        assert resp.status_code == status.HTTP_403_FORBIDDEN

    @pytest.mark.asyncio
    async def test_predict_yield_audit_log(self, client, analyst_headers):
        p1, p2, p3, p4, audit = _patch_yield_deps()
        with p1, p2, p3, p4:
            resp = await client.post(
                _yield_url("INTG-005"),
                json={"batch_id": "INTG-005", "prediction_day": 10},
                headers=analyst_headers,
            )
        assert resp.status_code == status.HTTP_200_OK
        audit.create_entry.assert_called_once()


# =========================================================================
# 5. PSI Drift Monitoring
# =========================================================================


@pytest.mark.integration
class TestPSIDriftMonitoring:
    @pytest.mark.asyncio
    async def test_psi_score_no_drift(self, client, analyst_headers):
        with patch(f"{_API}.ModelMonitor") as mm_cls, patch("mlflow.tracking.MlflowClient"):
            mm = AsyncMock()
            mm.calculate_psi.return_value = 0.1
            mm_cls.return_value = mm

            resp = await client.get(
                _psi_url("TiterPredictor"),
                params={"window_days": 30},
                headers=analyst_headers,
            )

        assert resp.status_code == status.HTTP_200_OK
        data = resp.json()["data"]
        assert data["psi_score"] == 0.1
        assert data["drift_detected"] is False
        assert data["model_name"] == "TiterPredictor"
        assert data["window_days"] == 30

    @pytest.mark.asyncio
    async def test_psi_score_drift_detected(self, client, analyst_headers):
        with patch(f"{_API}.ModelMonitor") as mm_cls, patch("mlflow.tracking.MlflowClient"):
            mm = AsyncMock()
            mm.calculate_psi.return_value = 0.35
            mm_cls.return_value = mm

            resp = await client.get(
                _psi_url("TiterPredictor"),
                params={"window_days": 30},
                headers=analyst_headers,
            )

        assert resp.status_code == status.HTTP_200_OK
        assert resp.json()["data"]["drift_detected"] is True

    @pytest.mark.asyncio
    async def test_psi_reader_allowed(self, client, reader_headers):
        with patch(f"{_API}.ModelMonitor") as mm_cls, patch("mlflow.tracking.MlflowClient"):
            mm = AsyncMock()
            mm.calculate_psi.return_value = 0.05
            mm_cls.return_value = mm

            resp = await client.get(_psi_url("TiterPredictor"), headers=reader_headers)

        assert resp.status_code == status.HTTP_200_OK

    @pytest.mark.asyncio
    async def test_psi_unrecognized_model_returns_422(self, client, analyst_headers):
        with patch(f"{_API}.ModelMonitor") as mm_cls, patch("mlflow.tracking.MlflowClient"):
            mm = AsyncMock()
            mm.calculate_psi.side_effect = ValueError("Unrecognized model: FakeModel")
            mm_cls.return_value = mm

            resp = await client.get(_psi_url("FakeModel"), headers=analyst_headers)

        assert resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
