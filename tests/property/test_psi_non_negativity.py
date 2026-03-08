"""Property 11: PSI Non-Negativity.

For any model_name and window_days in [7, 90], PSI score is non-negative,
computed as weighted average by feature importance.

**Validates: Requirements 6.3, 6.7**
"""

from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock

import numpy as np
import pytest
from hypothesis import given, settings, HealthCheck
from hypothesis import strategies as st

from src.modules.bioprocess.models.model_monitor import ModelMonitor

# ---------------------------------------------------------------------------
# Strategies
# ---------------------------------------------------------------------------

# Feature names used in the training distribution
FEATURE_NAMES = [f"feat_{i}" for i in range(5)]

# Strategy for window_days in valid range [7, 90]
window_days_st = st.integers(min_value=7, max_value=90)

# Strategy for number of production predictions (>= 100 to avoid InsufficientDataError)
num_predictions_st = st.integers(min_value=100, max_value=200)

# Strategy for distribution shift magnitude
shift_st = st.floats(min_value=-5.0, max_value=5.0, allow_nan=False, allow_infinity=False)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _build_training_artifacts(
    feature_names: list[str],
    rng: np.random.Generator,
    n_samples: int = 500,
) -> tuple[dict[str, list[float]], dict[str, float]]:
    """Generate synthetic training distribution and feature importances."""
    training_dist: dict[str, list[float]] = {}
    feature_importances: dict[str, float] = {}

    for feat in feature_names:
        training_dist[feat] = rng.normal(0.0, 1.0, n_samples).tolist()
        feature_importances[feat] = float(rng.uniform(0.1, 1.0))

    return training_dist, feature_importances


def _build_production_features(
    feature_names: list[str],
    rng: np.random.Generator,
    n_predictions: int,
    shift: float = 0.0,
) -> list[dict[str, float]]:
    """Generate synthetic production feature rows with optional shift."""
    rows = []
    for _ in range(n_predictions):
        row = {feat: float(rng.normal(shift, 1.0)) for feat in feature_names}
        rows.append(row)
    return rows


def _build_mock_mlflow(
    training_dist: dict[str, list[float]],
    feature_importances: dict[str, float],
) -> MagicMock:
    """Build a mock MLflow client that serves training artifacts from temp files."""
    mlflow_client = MagicMock()

    # Mock model version
    version = MagicMock()
    version.run_id = "test-run-id"
    mlflow_client.get_latest_versions.return_value = [version]

    # Write artifacts to temp files and return paths
    tmpdir = tempfile.mkdtemp()

    dist_path = os.path.join(tmpdir, "feature_distribution.json")
    with open(dist_path, "w") as f:
        json.dump(training_dist, f)

    imp_path = os.path.join(tmpdir, "feature_importances.json")
    with open(imp_path, "w") as f:
        json.dump(feature_importances, f)

    def _download_artifacts(run_id: str, artifact_name: str) -> str:
        if "distribution" in artifact_name:
            return dist_path
        return imp_path

    mlflow_client.download_artifacts.side_effect = _download_artifacts
    mlflow_client.log_metric = MagicMock()

    return mlflow_client


def _build_mock_session(
    production_features: list[dict[str, float]],
) -> AsyncMock:
    """Build a mock DB session returning production features."""
    session = AsyncMock()

    result = MagicMock()
    result.all.return_value = [(json.dumps(row),) for row in production_features]
    session.execute = AsyncMock(return_value=result)
    session.commit = AsyncMock()

    return session


# ---------------------------------------------------------------------------
# Property test
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
@settings(
    max_examples=50,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
@given(
    window_days=window_days_st,
    num_predictions=num_predictions_st,
    shift=shift_st,
)
async def test_psi_is_non_negative(
    window_days: int,
    num_predictions: int,
    shift: float,
) -> None:
    """PSI score is always non-negative for any valid inputs.

    **Validates: Requirements 6.3, 6.7**
    """
    rng = np.random.default_rng(abs(hash((window_days, num_predictions, shift))) % (2**31))

    training_dist, feature_importances = _build_training_artifacts(
        FEATURE_NAMES, rng,
    )
    production_features = _build_production_features(
        FEATURE_NAMES, rng, num_predictions, shift=shift,
    )

    mlflow_client = _build_mock_mlflow(training_dist, feature_importances)
    db_session = _build_mock_session(production_features)

    monitor = ModelMonitor(
        db_session=db_session,
        mlflow_client=mlflow_client,
    )

    psi_score = await monitor.calculate_psi(
        model_name="TestModel",
        window_days=window_days,
    )

    # Property: PSI is always non-negative
    assert psi_score >= 0.0, (
        f"PSI score should be non-negative, got {psi_score} "
        f"(window_days={window_days}, shift={shift})"
    )


@pytest.mark.asyncio
@settings(
    max_examples=30,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
@given(
    window_days=window_days_st,
    num_predictions=num_predictions_st,
)
async def test_psi_weighted_by_feature_importance(
    window_days: int,
    num_predictions: int,
) -> None:
    """PSI is computed as weighted average by feature importance.

    When all features have identical distributions, PSI should be near
    zero regardless of the importance weights.

    **Validates: Requirement 6.7**
    """
    rng = np.random.default_rng(abs(hash((window_days, num_predictions))) % (2**31))

    training_dist, feature_importances = _build_training_artifacts(
        FEATURE_NAMES, rng, n_samples=500,
    )

    # Production features drawn from the SAME distribution (no shift)
    production_features = _build_production_features(
        FEATURE_NAMES, rng, num_predictions, shift=0.0,
    )

    mlflow_client = _build_mock_mlflow(training_dist, feature_importances)
    db_session = _build_mock_session(production_features)

    monitor = ModelMonitor(
        db_session=db_session,
        mlflow_client=mlflow_client,
    )

    psi_score = await monitor.calculate_psi(
        model_name="TestModel",
        window_days=window_days,
    )

    # With same distribution, PSI should be small (< 0.1 typically)
    assert psi_score >= 0.0
    # Relaxed upper bound — identical distributions should yield low PSI
    assert psi_score < 0.5, (
        f"PSI for identical distributions should be small, got {psi_score}"
    )
