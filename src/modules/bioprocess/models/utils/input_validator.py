"""Shared input validation layer for predictive model features.

Rejects feature values that are NaN, infinity, or exceed 5 standard
deviations from the training distribution.  Training distribution
statistics (mean, std per feature) are loaded from MLflow artifacts.

Requirement: 12.1
"""

from __future__ import annotations

import json
import logging
import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)


class OutlierInputError(Exception):
    """Raised when input features contain outlier or non-finite values."""

    def __init__(self, violations: list[str]) -> None:
        self.violations = violations
        summary = "; ".join(violations[:5])
        if len(violations) > 5:
            summary += f" ... and {len(violations) - 5} more"
        super().__init__(f"Input validation failed: {summary}")


@dataclass
class TrainingDistributionStats:
    """Per-feature mean and std from the training distribution."""

    means: dict[str, float] = field(default_factory=dict)
    stds: dict[str, float] = field(default_factory=dict)

    def has_stats_for(self, feature_name: str) -> bool:
        return feature_name in self.means and feature_name in self.stds


class InputValidator:
    """Validates prediction input features against training distribution.

    Rejects:
    - NaN values
    - Infinity / negative infinity values
    - Values exceeding 5 standard deviations from training mean

    Usage::

        stats = load_training_stats_from_mlflow(run_id)
        validator = InputValidator(training_stats=stats)
        validator.validate(features_df)  # raises OutlierInputError on failure
    """

    SIGMA_THRESHOLD = 5.0

    def __init__(
        self,
        training_stats: TrainingDistributionStats | None = None,
        sigma_threshold: float = SIGMA_THRESHOLD,
    ) -> None:
        self._stats = training_stats
        self._sigma_threshold = sigma_threshold

    @property
    def training_stats(self) -> TrainingDistributionStats | None:
        return self._stats

    @training_stats.setter
    def training_stats(self, stats: TrainingDistributionStats | None) -> None:
        self._stats = stats

    def validate(self, features: pd.DataFrame) -> None:
        """Validate all feature values in *features*.

        Args:
            features: Single-row (or multi-row) DataFrame of feature values.

        Raises:
            OutlierInputError: If any value is NaN, inf, or beyond 5σ.
        """
        violations: list[str] = []

        for col in features.columns:
            for idx in features.index:
                val = features.at[idx, col]
                violation = self._check_value(col, val)
                if violation:
                    violations.append(violation)

        if violations:
            logger.warning(
                "Input validation rejected %d feature value(s)", len(violations)
            )
            raise OutlierInputError(violations)

    def validate_dict(self, features: dict[str, float]) -> None:
        """Validate a plain feature dict (e.g. from FeatureVector.features).

        Raises:
            OutlierInputError: If any value is NaN, inf, or beyond 5σ.
        """
        violations: list[str] = []
        for name, val in features.items():
            violation = self._check_value(name, val)
            if violation:
                violations.append(violation)

        if violations:
            logger.warning(
                "Input validation rejected %d feature value(s)", len(violations)
            )
            raise OutlierInputError(violations)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _check_value(self, feature_name: str, value: Any) -> str | None:
        """Return a violation message or ``None`` if the value is acceptable."""
        # Convert numpy types to Python float for consistent checking
        try:
            fval = float(value)
        except (TypeError, ValueError):
            return f"Feature '{feature_name}' has non-numeric value: {value!r}"

        if math.isnan(fval):
            return f"Feature '{feature_name}' is NaN"

        if math.isinf(fval):
            return f"Feature '{feature_name}' is {'positive' if fval > 0 else 'negative'} infinity"

        # Outlier check against training distribution
        if self._stats and self._stats.has_stats_for(feature_name):
            mean = self._stats.means[feature_name]
            std = self._stats.stds[feature_name]
            if std > 0:
                z_score = abs(fval - mean) / std
                if z_score > self._sigma_threshold:
                    return (
                        f"Feature '{feature_name}' value {fval} exceeds "
                        f"{self._sigma_threshold}σ from training mean "
                        f"(mean={mean:.4f}, std={std:.4f}, z={z_score:.2f})"
                    )

        return None


# ------------------------------------------------------------------
# MLflow artifact loading helper
# ------------------------------------------------------------------

def load_training_stats_from_mlflow(
    mlflow_client: Any,
    run_id: str,
    artifact_name: str = "training_distribution_stats.json",
) -> TrainingDistributionStats:
    """Load per-feature mean/std from an MLflow run artifact.

    The artifact is expected to be a JSON file with structure::

        {
            "feature_name": {"mean": float, "std": float},
            ...
        }

    Args:
        mlflow_client: An ``mlflow.tracking.MlflowClient`` instance.
        run_id: The MLflow run ID that produced the training stats.
        artifact_name: Name of the JSON artifact file.

    Returns:
        Populated :class:`TrainingDistributionStats`.
    """
    import tempfile, os

    local_path = mlflow_client.download_artifacts(run_id, artifact_name)
    with open(local_path, "r") as f:
        raw: dict[str, dict[str, float]] = json.load(f)

    means: dict[str, float] = {}
    stds: dict[str, float] = {}
    for feature_name, stats in raw.items():
        means[feature_name] = float(stats["mean"])
        stds[feature_name] = float(stats["std"])

    logger.info(
        "Loaded training distribution stats for %d features from run %s",
        len(means),
        run_id,
    )
    return TrainingDistributionStats(means=means, stds=stds)
