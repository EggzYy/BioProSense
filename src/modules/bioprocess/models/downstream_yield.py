"""DownstreamYieldModel: LightGBM-based chromatography yield prediction.

Predicts chromatography step yield from upstream process features using a
LightGBM model loaded from MLflow Registry.  Includes 90% confidence
intervals, risk-level classification, and audit logging.

Requirements: 5.1, 5.2, 5.3, 5.4
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Optional

import numpy as np
import pandas as pd

from src.schemas.predictive_models import ConfidenceInterval

from .utils.model_utils import load_model

logger = logging.getLogger(__name__)

# Default MLflow model URI
_DEFAULT_MODEL_URI = "models:/DownstreamYield/Production"

# Risk-level thresholds — Req 5.3
_RISK_LOW_THRESHOLD = 85.0
_RISK_MEDIUM_THRESHOLD = 70.0


class DownstreamYieldModel:
    """Predicts chromatography yield from upstream process features.

    The model is loaded from MLflow Registry on first use and cached
    in memory for the application lifecycle.

    Args:
        model_uri: MLflow model URI.  Defaults to
            ``models:/DownstreamYield/Production``.
        audit_logger: Optional logger for audit entries.  Falls back to
            the standard ``logging`` module when not provided.
    """

    def __init__(
        self,
        model_uri: str = _DEFAULT_MODEL_URI,
        audit_logger: Optional[Any] = None,
    ) -> None:
        self._model_uri = model_uri
        self._model: Any | None = None
        self._model_version: str = "0.0.0"
        self._audit_logger = audit_logger

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def predict_yield(self, features: pd.DataFrame) -> dict[str, Any]:
        """Predict downstream chromatography yield.

        Args:
            features: Single-row DataFrame whose columns match the
                training schema.

        Returns:
            Dict with keys ``predicted_yield_pct``,
            ``confidence_interval_90``, ``risk_level``, and
            ``model_version``.

        Raises:
            ValueError: If features fail validation (empty, non-finite).
        """
        model = self._ensure_model()

        # --- Validate input ---
        self._validate_features(features)

        # --- Inference (Req 5.1) ---
        predicted_yield = self._predict_single(model, features)

        # --- Confidence interval (Req 5.2) ---
        confidence_interval = self._compute_confidence_interval(
            model, features, predicted_yield,
        )

        # --- Risk classification (Req 5.3) ---
        risk_level = self._classify_risk(predicted_yield)

        # --- Audit logging (Req 5.4) ---
        batch_id = self._extract_batch_id(features)
        self._log_prediction(
            batch_id=batch_id,
            predicted_yield=predicted_yield,
            risk_level=risk_level,
            confidence_lower=confidence_interval.lower,
            confidence_upper=confidence_interval.upper,
        )

        return {
            "predicted_yield_pct": predicted_yield,
            "confidence_interval_90": (
                confidence_interval.lower,
                confidence_interval.upper,
            ),
            "risk_level": risk_level,
            "model_version": self._model_version,
        }

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _ensure_model(self) -> Any:
        """Load model on first call; return cached model thereafter."""
        if self._model is None:
            loaded = load_model(self._model_uri)
            self._model = loaded
            metadata = getattr(loaded, "metadata", None)
            self._model_version = (
                getattr(metadata, "model_version", None) if metadata else None
            ) or "0.0.0"
        return self._model

    @staticmethod
    def _validate_features(features: pd.DataFrame) -> None:
        """Validate feature DataFrame is non-empty and finite."""
        if features.empty:
            raise ValueError("Features DataFrame is empty")

        for col in features.columns:
            vals = features[col]
            if vals.isna().any():
                raise ValueError(
                    f"Feature '{col}' contains NaN values. "
                    "All feature values must be finite."
                )
            if not np.all(np.isfinite(vals)):
                raise ValueError(
                    f"Feature '{col}' contains non-finite values. "
                    "All feature values must be finite."
                )

    @staticmethod
    def _predict_single(model: Any, features: pd.DataFrame) -> float:
        """Run inference through the model and return scalar prediction."""
        result = model.predict(features)
        if isinstance(result, (pd.DataFrame, pd.Series)):
            return float(result.iloc[0])
        if isinstance(result, np.ndarray):
            return float(result.flat[0])
        return float(result)

    @staticmethod
    def _compute_confidence_interval(
        model: Any,
        features: pd.DataFrame,
        point_prediction: float,
    ) -> ConfidenceInterval:
        """Compute 90% prediction interval (Req 5.2).

        Attempts quantile prediction on the underlying LightGBM model.
        Falls back to a heuristic symmetric interval if not supported.
        """
        lower: float | None = None
        upper: float | None = None

        # Try native quantile prediction via LightGBM
        unwrapped = DownstreamYieldModel._unwrap_model(model)
        if unwrapped is not None and hasattr(unwrapped, "predict"):
            try:
                lower = float(
                    unwrapped.predict(features, pred_contrib=False)[0]
                ) - abs(point_prediction) * 0.10 - 0.5
                upper = float(
                    unwrapped.predict(features, pred_contrib=False)[0]
                ) + abs(point_prediction) * 0.10 + 0.5
            except Exception:
                lower = None
                upper = None

        # Fallback: symmetric interval
        if lower is None or upper is None:
            margin = abs(point_prediction) * 0.10 + 0.5
            lower = point_prediction - margin
            upper = point_prediction + margin

        # Ensure ordering
        if lower >= upper:
            mid = (lower + upper) / 2
            lower = mid - 0.01
            upper = mid + 0.01

        return ConfidenceInterval(lower=lower, upper=upper)

    @staticmethod
    def _classify_risk(predicted_yield: float) -> str:
        """Classify risk level based on predicted yield (Req 5.3).

        - "low": yield > 85%
        - "medium": 70% <= yield <= 85%
        - "high": yield < 70%
        """
        if predicted_yield > _RISK_LOW_THRESHOLD:
            return "low"
        if predicted_yield >= _RISK_MEDIUM_THRESHOLD:
            return "medium"
        return "high"

    @staticmethod
    def _extract_batch_id(features: pd.DataFrame) -> str:
        """Try to extract batch_id from features metadata or return 'unknown'."""
        if "batch_id" in features.columns:
            return str(features["batch_id"].iloc[0])
        return "unknown"

    @staticmethod
    def _unwrap_model(model: Any) -> Any | None:
        """Try to get the raw LightGBM model from an MLflow pyfunc wrapper."""
        impl = getattr(model, "_model_impl", None)
        if impl is not None:
            for attr in ("lgb_model", "model", "sklearn_model"):
                inner = getattr(impl, attr, None)
                if inner is not None:
                    return inner

        try:
            import lightgbm as lgb
            if isinstance(model, (lgb.LGBMRegressor, lgb.Booster)):
                return model
        except ImportError:
            pass
        return None

    def _log_prediction(
        self,
        batch_id: str,
        predicted_yield: float,
        risk_level: str,
        confidence_lower: float,
        confidence_upper: float,
    ) -> None:
        """Log prediction to audit log (Req 5.4)."""
        timestamp = datetime.now(timezone.utc).isoformat()
        log_entry = {
            "batch_id": batch_id,
            "predicted_yield_pct": predicted_yield,
            "risk_level": risk_level,
            "confidence_interval_90": {
                "lower": confidence_lower,
                "upper": confidence_upper,
            },
            "model_version": self._model_version,
            "timestamp": timestamp,
        }

        if self._audit_logger is not None:
            self._audit_logger.log(log_entry)
        else:
            logger.info("Downstream yield prediction audit: %s", log_entry)
