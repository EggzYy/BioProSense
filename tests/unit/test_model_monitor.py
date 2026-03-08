"""Unit tests for ModelMonitor.

Tests PSI calculation, prediction logging, drift-triggered retraining,
InsufficientDataError, and MLflow metric logging.

Requirements: 6.1, 6.2, 6.3, 6.4, 6.6
"""

from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, call

import numpy as np
import pytest

from src.modules.bioprocess.models.model_monitor import (
    ModelMonitor,
    _MIN_PREDICTIONS_FOR_PSI,
    _PSI_DRIFT_THRESHOLD,
)
from src.schemas.predictive_models import InsufficientDataError

# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

FEATURE_NAMES = [f"feat_{i}" for i in range(5)]


def _training_artifacts(
    shift: float = 0.0,
    n_samples: int = 500,
) -> tuple[dict[str, list[float]], dict[str, float]]:
    """Generate training distribution and feature importances."""
    rng = np.random.default_rng(42)
    training_dist = {
        feat: (rng.normal(shift, 1.0, n_samples)).tolist()
        for feat in FEATURE_NAMES
    }
    importances = {feat: 1.0 for feat in FEATURE_NAMES}
    return training_dist, importances


def _mock_mlflow(
    training_dist: dict[str, list[float]],
    importances: dict[str, float],
) -> MagicMock:
    """Build mock MLflow client serving artifacts from temp files."""
    client = MagicMock()

    version = MagicMock()
    version.run_id = "run-123"
    client.get_latest_versions.return_value = [version]

    tmpdir = tempfile.mkdtemp()
    dist_path = os.path.join(tmpdir, "feature_distribution.json")
    with open(dist_path, "w") as f:
        json.dump(training_dist, f)

    imp_path = os.path.join(tmpdir, "feature_importances.json")
    with open(imp_path, "w") as f:
        json.dump(importances, f)

    def _download(run_id: str, name: str) -> str:
        return dist_path if "distribution" in name else imp_path

    client.download_artifacts.side_effect = _download
    client.log_metric = MagicMock()
    return client


def _mock_session_with_features(
    features_list: list[dict[str, float]],
) -> AsyncMock:
    """Mock DB session returning production feature rows."""
    session = AsyncMock()
    result = MagicMock()
    result.all.return_value = [(json.dumps(row),) for row in features_list]
    session.execute = AsyncMock(return_value=result)
    session.commit = AsyncMock()
    return session


def _production_features(
    n: int,
    shift: float = 0.0,
    seed: int = 99,
) -> list[dict[str, float]]:
    """Generate n production feature rows."""
    rng = np.random.default_rng(seed)
    return [
        {feat: float(rng.normal(shift, 1.0)) for feat in FEATURE_NAMES}
        for _ in range(n)
    ]


import pandas as pd


# ---------------------------------------------------------------------------
# Test: PSI = 0 for identical distributions (Req 6.3)
# ---------------------------------------------------------------------------

class TestPSIIdenticalDistributions:
    @pytest.mark.asyncio
    async def test_psi_near_zero_for_same_distribution(self):
        """When production matches training, PSI should be very small."""
        training_dist, importances = _training_artifacts()
        # Use the same seed/distribution for production
        prod = _production_features(150, shift=0.0, seed=42)

        mlflow = _mock_mlflow(training_dist, importances)
        session = _mock_session_with_features(prod)

        monitor = ModelMonitor(db_session=session, mlflow_client=mlflow)
        psi = await monitor.calculate_psi("TestModel", window_days=30)

        assert psi >= 0.0
        assert psi < 0.2, f"PSI for identical distributions should be < 0.2, got {psi}"


# ---------------------------------------------------------------------------
# Test: PSI > 0.2 for shifted distributions triggers retraining (Req 6.4)
# ---------------------------------------------------------------------------

class TestPSIDriftTriggersRetraining:
    @pytest.mark.asyncio
    async def test_significant_drift_triggers_celery_task(self):
        """PSI >= 0.2 should trigger a Celery retraining task."""
        training_dist, importances = _training_artifacts(shift=0.0)
        # Moderate shift to guarantee PSI > 0.2 while keeping values in bin range
        prod = _production_features(200, shift=3.0)

        mlflow = _mock_mlflow(training_dist, importances)
        session = _mock_session_with_features(prod)
        celery = MagicMock()

        monitor = ModelMonitor(
            db_session=session, mlflow_client=mlflow, celery_app=celery,
        )
        psi = await monitor.calculate_psi("TiterPredictor", window_days=30)

        assert psi >= _PSI_DRIFT_THRESHOLD
        celery.send_task.assert_called_once()
        task_kwargs = celery.send_task.call_args[1]["kwargs"]
        assert task_kwargs["model_name"] == "TiterPredictor"
        assert task_kwargs["reason"] == "PSI drift detected"

    @pytest.mark.asyncio
    async def test_no_retraining_when_psi_below_threshold(self):
        """PSI < 0.2 should NOT trigger retraining."""
        training_dist, importances = _training_artifacts()
        prod = _production_features(150, shift=0.0, seed=42)

        mlflow = _mock_mlflow(training_dist, importances)
        session = _mock_session_with_features(prod)
        celery = MagicMock()

        monitor = ModelMonitor(
            db_session=session, mlflow_client=mlflow, celery_app=celery,
        )
        psi = await monitor.calculate_psi("TestModel", window_days=30)

        assert psi < _PSI_DRIFT_THRESHOLD
        celery.send_task.assert_not_called()


# ---------------------------------------------------------------------------
# Test: Prediction logging to model_predictions table (Req 6.1)
# ---------------------------------------------------------------------------

class TestPredictionLogging:
    @pytest.mark.asyncio
    async def test_log_prediction_inserts_row(self):
        """log_prediction should INSERT into model_predictions."""
        session = AsyncMock()
        session.execute = AsyncMock()
        session.commit = AsyncMock()
        mlflow = MagicMock()

        monitor = ModelMonitor(db_session=session, mlflow_client=mlflow)

        features = pd.DataFrame([{"feat_0": 1.0, "feat_1": 2.0}])
        await monitor.log_prediction(
            model_name="TiterPredictor",
            features=features,
            prediction=5.5,
            batch_id="ABC-1234-001",
        )

        session.execute.assert_called_once()
        session.commit.assert_called_once()

        # Verify the bound parameters
        call_args = session.execute.call_args
        params = call_args[0][1]
        assert params["model_name"] == "TiterPredictor"
        assert params["batch_id"] == "ABC-1234-001"
        assert json.loads(params["features"])["feat_0"] == 1.0
        assert json.loads(params["prediction"]) == 5.5

    @pytest.mark.asyncio
    async def test_log_prediction_stores_timestamp(self):
        """Logged prediction should include a UTC timestamp."""
        session = AsyncMock()
        session.execute = AsyncMock()
        session.commit = AsyncMock()
        mlflow = MagicMock()

        monitor = ModelMonitor(db_session=session, mlflow_client=mlflow)

        features = pd.DataFrame([{"feat_0": 1.0}])
        await monitor.log_prediction(
            model_name="TestModel",
            features=features,
            prediction=3.0,
            batch_id="XYZ-9999-001",
        )

        params = session.execute.call_args[0][1]
        ts = params["timestamp"]
        assert isinstance(ts, datetime)
        assert ts.tzinfo is not None  # UTC-aware


# ---------------------------------------------------------------------------
# Test: InsufficientDataError when < 100 predictions (Req 6.6)
# ---------------------------------------------------------------------------

class TestInsufficientData:
    @pytest.mark.asyncio
    async def test_raises_when_fewer_than_100_predictions(self):
        """calculate_psi should raise InsufficientDataError for < 100 rows."""
        training_dist, importances = _training_artifacts()
        # Only 50 predictions — below the 100 minimum
        prod = _production_features(50)

        mlflow = _mock_mlflow(training_dist, importances)
        session = _mock_session_with_features(prod)

        monitor = ModelMonitor(db_session=session, mlflow_client=mlflow)

        with pytest.raises(InsufficientDataError) as exc_info:
            await monitor.calculate_psi("TestModel", window_days=30)

        assert exc_info.value.required == _MIN_PREDICTIONS_FOR_PSI
        assert exc_info.value.available == 50

    @pytest.mark.asyncio
    async def test_raises_when_zero_predictions(self):
        """calculate_psi should raise InsufficientDataError for 0 rows."""
        training_dist, importances = _training_artifacts()

        mlflow = _mock_mlflow(training_dist, importances)
        session = _mock_session_with_features([])

        monitor = ModelMonitor(db_session=session, mlflow_client=mlflow)

        with pytest.raises(InsufficientDataError) as exc_info:
            await monitor.calculate_psi("TestModel", window_days=30)

        assert exc_info.value.available == 0


# ---------------------------------------------------------------------------
# Test: PSI metric logged to MLflow (Req 6.5)
# ---------------------------------------------------------------------------

class TestPSIMetricLogging:
    @pytest.mark.asyncio
    async def test_psi_logged_to_mlflow(self):
        """calculate_psi should log the PSI score as an MLflow metric."""
        training_dist, importances = _training_artifacts()
        prod = _production_features(150, shift=0.0, seed=42)

        mlflow = _mock_mlflow(training_dist, importances)
        session = _mock_session_with_features(prod)

        monitor = ModelMonitor(db_session=session, mlflow_client=mlflow)
        psi = await monitor.calculate_psi("TiterPredictor", window_days=30)

        mlflow.log_metric.assert_called_once_with(
            "run-123", "TiterPredictor_psi", psi,
        )

    @pytest.mark.asyncio
    async def test_psi_metric_key_format(self):
        """MLflow metric key should be {model_name}_psi."""
        training_dist, importances = _training_artifacts()
        prod = _production_features(150, shift=0.0, seed=42)

        mlflow = _mock_mlflow(training_dist, importances)
        session = _mock_session_with_features(prod)

        monitor = ModelMonitor(db_session=session, mlflow_client=mlflow)
        await monitor.calculate_psi("ImpurityClassifier", window_days=14)

        metric_key = mlflow.log_metric.call_args[0][1]
        assert metric_key == "ImpurityClassifier_psi"
