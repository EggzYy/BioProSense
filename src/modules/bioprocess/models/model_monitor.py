"""ModelMonitor: Drift detection via Population Stability Index (PSI).

Tracks prediction distributions and detects model drift by comparing
production feature distributions against training baselines stored in
MLflow.  Triggers retraining when PSI >= 0.2.

Requirements: 6.1, 6.2, 6.3, 6.4, 6.5, 6.6, 6.7
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Any

import numpy as np
import pandas as pd
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from src.schemas.predictive_models import InsufficientDataError

from .utils.metrics import calculate_psi

logger = logging.getLogger(__name__)

# PSI threshold for triggering retraining — Req 6.4
_PSI_DRIFT_THRESHOLD = 0.2

# Minimum production predictions required for reliable PSI — Req 6.6
_MIN_PREDICTIONS_FOR_PSI = 100


class ModelMonitor:
    """Monitors model drift via PSI and logs predictions for tracking.

    Args:
        db_session: Async SQLAlchemy session connected to TimescaleDB.
        mlflow_client: MLflow tracking client for loading artifacts and
            logging metrics.
        celery_app: Optional Celery application for queuing retraining
            tasks.  When *None*, retraining is logged but not dispatched.
    """

    def __init__(
        self,
        db_session: AsyncSession,
        mlflow_client: Any,
        celery_app: Any | None = None,
    ) -> None:
        self._db = db_session
        self._mlflow = mlflow_client
        self._celery = celery_app

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def log_prediction(
        self,
        model_name: str,
        features: pd.DataFrame,
        prediction: Any,
        batch_id: str,
    ) -> None:
        """Log a prediction event to the model_predictions table.

        Stores the feature values, prediction result, batch identifier,
        and a UTC timestamp for later drift analysis.

        Args:
            model_name: Registered model name (e.g. ``"TiterPredictor"``).
            features: Single-row DataFrame of input features.
            prediction: Model output (scalar or dict).
            batch_id: Batch identifier for traceability.

        Requirement: 6.1
        """
        timestamp = datetime.now(timezone.utc)

        # Serialise features and prediction to JSON-safe dicts
        features_json = features.iloc[0].to_dict() if not features.empty else {}
        prediction_json = (
            prediction if isinstance(prediction, (int, float, str)) else str(prediction)
        )

        stmt = text(
            "INSERT INTO model_predictions "
            "(model_name, features, prediction, batch_id, timestamp) "
            "VALUES (:model_name, :features, :prediction, :batch_id, :timestamp)"
        )
        await self._db.execute(
            stmt,
            {
                "model_name": model_name,
                "features": json.dumps(features_json, default=str),
                "prediction": json.dumps(prediction_json, default=str),
                "batch_id": batch_id,
                "timestamp": timestamp,
            },
        )
        await self._db.commit()

        logger.info(
            "Logged prediction for model=%s batch=%s at %s",
            model_name,
            batch_id,
            timestamp.isoformat(),
        )

    async def calculate_psi(
        self,
        model_name: str,
        window_days: int = 30,
    ) -> float:
        """Calculate Population Stability Index for *model_name*.

        Compares the training feature distribution (stored as an MLflow
        artifact) with the production feature distribution collected over
        the last *window_days* days.  Per-feature PSI values are
        aggregated as a weighted average using feature importance scores.

        Args:
            model_name: Registered model name.
            window_days: Number of days of production data to consider
                (must be in [7, 90]).

        Returns:
            Non-negative PSI score.

        Raises:
            InsufficientDataError: If fewer than 100 production
                predictions exist in the window.

        Requirements: 6.2, 6.3, 6.4, 6.5, 6.6, 6.7
        """
        # --- Step 1: Load training distribution from MLflow ---
        training_dist, feature_importances = self._load_training_artifacts(
            model_name,
        )

        # --- Step 2: Query production predictions ---
        cutoff = datetime.now(timezone.utc) - timedelta(days=window_days)
        production_features = await self._query_production_features(
            model_name, cutoff,
        )

        if len(production_features) < _MIN_PREDICTIONS_FOR_PSI:
            raise InsufficientDataError(
                parameter="production_predictions",
                required=_MIN_PREDICTIONS_FOR_PSI,
                available=len(production_features),
            )

        # --- Step 3: Compute per-feature PSI ---
        psi_per_feature: dict[str, float] = {}
        feature_names = list(training_dist.keys())

        for feat in feature_names:
            expected = np.array(training_dist[feat], dtype=np.float64)
            actual = np.array(
                [row.get(feat, 0.0) for row in production_features],
                dtype=np.float64,
            )
            psi_per_feature[feat] = calculate_psi(expected, actual, bins=10)

        # --- Step 4: Weighted average by feature importance (Req 6.7) ---
        total_psi = 0.0
        total_weight = 0.0
        for feat, psi_val in psi_per_feature.items():
            weight = feature_importances.get(feat, 1.0)
            total_psi += psi_val * weight
            total_weight += weight

        psi_score = total_psi / total_weight if total_weight > 0 else 0.0
        psi_score = max(psi_score, 0.0)  # Guarantee non-negative

        # --- Step 5: Log PSI to MLflow (Req 6.5) ---
        self._log_psi_metric(model_name, psi_score)

        # --- Step 6: Trigger retraining if needed (Req 6.4) ---
        if psi_score >= _PSI_DRIFT_THRESHOLD:
            self._trigger_retraining(model_name, psi_score)

        return psi_score

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _load_training_artifacts(
        self,
        model_name: str,
    ) -> tuple[dict[str, list[float]], dict[str, float]]:
        """Load training distribution and feature importances from MLflow.

        Returns:
            Tuple of (training_distribution, feature_importances) dicts.
        """
        # Get the latest Production run for this model
        model_versions = self._mlflow.get_latest_versions(
            model_name, stages=["Production"],
        )
        if not model_versions:
            raise ValueError(
                f"No Production version found for model '{model_name}'"
            )
        run_id = model_versions[0].run_id

        # Download artifacts
        artifacts_dir = self._mlflow.download_artifacts(
            run_id, "feature_distribution.json",
        )
        with open(artifacts_dir) as f:
            training_dist: dict[str, list[float]] = json.load(f)

        importances_dir = self._mlflow.download_artifacts(
            run_id, "feature_importances.json",
        )
        with open(importances_dir) as f:
            feature_importances: dict[str, float] = json.load(f)

        return training_dist, feature_importances

    async def _query_production_features(
        self,
        model_name: str,
        cutoff: datetime,
    ) -> list[dict[str, float]]:
        """Query production prediction features from the DB.

        Returns:
            List of feature dicts (one per prediction row).
        """
        stmt = text(
            "SELECT features FROM model_predictions "
            "WHERE model_name = :model_name AND timestamp >= :cutoff "
            "ORDER BY timestamp"
        )
        result = await self._db.execute(
            stmt, {"model_name": model_name, "cutoff": cutoff},
        )
        rows = result.all()
        return [json.loads(row[0]) if isinstance(row[0], str) else row[0] for row in rows]

    def _log_psi_metric(self, model_name: str, psi_score: float) -> None:
        """Log PSI score to MLflow as a metric (Req 6.5)."""
        try:
            model_versions = self._mlflow.get_latest_versions(
                model_name, stages=["Production"],
            )
            if model_versions:
                run_id = model_versions[0].run_id
                self._mlflow.log_metric(run_id, f"{model_name}_psi", psi_score)
                logger.info(
                    "Logged PSI=%.4f for model=%s to MLflow run=%s",
                    psi_score, model_name, run_id,
                )
        except Exception:
            logger.warning(
                "Failed to log PSI metric to MLflow for model=%s",
                model_name,
                exc_info=True,
            )

    def _trigger_retraining(self, model_name: str, psi_score: float) -> None:
        """Trigger a Celery retraining task and log the event (Req 6.4)."""
        logger.warning(
            "Drift detected for model=%s (PSI=%.4f >= %.2f). "
            "Triggering retraining.",
            model_name,
            psi_score,
            _PSI_DRIFT_THRESHOLD,
        )

        if self._celery is not None:
            try:
                self._celery.send_task(
                    "retrain_model",
                    kwargs={
                        "model_name": model_name,
                        "reason": "PSI drift detected",
                        "psi_score": psi_score,
                    },
                )
                logger.info(
                    "Queued Celery retraining task for model=%s", model_name,
                )
            except Exception:
                logger.error(
                    "Failed to queue retraining task for model=%s",
                    model_name,
                    exc_info=True,
                )
        else:
            logger.info(
                "No Celery app configured; retraining for model=%s "
                "logged but not dispatched.",
                model_name,
            )
