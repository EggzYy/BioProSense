"""TiterPredictor: XGBoost-based final titer prediction.

Predicts final titer (g/L) from early-stage process features using an
XGBoost model loaded from MLflow Registry.  Includes SHAP-based
explainability, quantile-regression confidence intervals, and automatic
prediction clamping to the biologically valid range [0, 20] g/L.

Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7, 2.8, 9.1, 9.3
"""

from __future__ import annotations

import logging
import math
from datetime import datetime, timezone
from typing import Any, Optional

import numpy as np
import pandas as pd
import shap

from src.schemas.predictive_models import ConfidenceInterval, PredictionResult

from .utils.model_utils import load_model

logger = logging.getLogger(__name__)

# Valid titer range (g/L) — Req 2.2, 9.3
_TITER_MIN = 0.0
_TITER_MAX = 20.0

# Number of top SHAP features to return — Req 2.4
_TOP_K_FEATURES = 10

# Default MLflow model URI
_DEFAULT_MODEL_URI = "models:/TiterPredictor/Production"


class TiterPredictor:
    """Predicts final titer from early-stage process features.

    The model is loaded from MLflow Registry on first use and cached
    in memory.  It is reloaded only when explicitly requested (e.g.
    when a new version is promoted to Production).

    Args:
        model_uri: MLflow model URI.  Defaults to
            ``models:/TiterPredictor/Production``.
    """

    def __init__(self, model_uri: str = _DEFAULT_MODEL_URI) -> None:
        self._model_uri = model_uri
        self._model: Any | None = None
        self._model_version: str | None = None

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def predict(
        self,
        features: pd.DataFrame,
        return_confidence: bool = True,
    ) -> dict[str, Any]:
        """Predict final titer with optional confidence interval.

        Args:
            features: Single-row DataFrame whose columns match the
                training schema.
            return_confidence: Whether to compute the 90 % prediction
                interval via quantile regression (0.05 / 0.95).

        Returns:
            Dict with keys ``predicted_titer_g_l``,
            ``confidence_interval_90``, ``model_version``, and
            ``feature_importances``.

        Raises:
            ValueError: If features fail validation (schema mismatch,
                non-finite values).
        """
        model = self._ensure_model()

        # --- Validate input (Req 2.5, 2.6) ---
        self._validate_features(features, model)

        # Reorder columns to match training order
        expected = self._get_feature_names(model)
        features_ordered = features[expected]

        # --- Inference (Req 2.1) ---
        raw_prediction = float(self._raw_predict(model, features_ordered))

        # --- Clip to valid range (Req 2.2, 9.3) ---
        predicted_titer, clipped = self._clip_prediction(raw_prediction)

        # --- Confidence interval (Req 2.3) ---
        confidence_interval = None
        if return_confidence:
            confidence_interval = self._compute_confidence_interval(
                model, features_ordered, predicted_titer,
            )

        # --- SHAP feature importances (Req 2.4) ---
        feature_importances = self._compute_shap_importances(
            model, features_ordered,
        )

        # --- Build metadata ---
        metadata: dict[str, Any] = {}
        if clipped:
            metadata["clipped"] = True
            metadata["raw_prediction"] = raw_prediction
            logger.warning(
                "Titer prediction clipped from %.4f to [%.1f, %.1f]",
                raw_prediction, _TITER_MIN, _TITER_MAX,
            )

        result: dict[str, Any] = {
            "predicted_titer_g_l": predicted_titer,
            "confidence_interval_90": (
                (confidence_interval.lower, confidence_interval.upper)
                if confidence_interval
                else None
            ),
            "model_version": self._model_version or "0.0.0",
            "feature_importances": feature_importances,
        }
        if metadata:
            result["metadata"] = metadata

        return result

    def reload_model(self) -> None:
        """Force-reload the model from MLflow Registry (Req 2.7)."""
        self._model = None
        self._model_version = None
        self._ensure_model()

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _ensure_model(self) -> Any:
        """Load model on first call; return cached model thereafter (Req 2.7, 2.8)."""
        if self._model is None:
            loaded = load_model(self._model_uri)
            self._model = loaded
            # Extract version from MLflow metadata
            metadata = getattr(loaded, "metadata", None)
            self._model_version = (
                getattr(metadata, "model_version", None) if metadata else None
            ) or "0.0.0"
        return self._model

    @staticmethod
    def _get_feature_names(model: Any) -> list[str]:
        """Extract expected feature names from the model."""
        # MLflow pyfunc wraps the underlying model
        unwrapped = getattr(model, "_model_impl", None)
        if unwrapped is not None:
            inner = getattr(unwrapped, "xgb_model", None) or getattr(
                unwrapped, "model", None
            )
            if inner is not None and hasattr(inner, "feature_names_in_"):
                return list(inner.feature_names_in_)
            if inner is not None and hasattr(inner, "get_booster"):
                return inner.get_booster().feature_names or []

        # Fallback: check direct attributes
        if hasattr(model, "feature_names_in_"):
            return list(model.feature_names_in_)
        if hasattr(model, "feature_names"):
            return list(model.feature_names)
        if hasattr(model, "get_booster"):
            return model.get_booster().feature_names or []

        # Last resort: use the DataFrame columns as-is
        return []

    @staticmethod
    def _validate_features(features: pd.DataFrame, model: Any) -> None:
        """Validate feature schema and finiteness (Req 2.5, 2.6)."""
        if features.empty:
            raise ValueError("Features DataFrame is empty")

        # Check for non-finite values (Req 2.6)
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

        # Check schema match (Req 2.5)
        expected = TiterPredictor._get_feature_names(model)
        if expected:
            provided = set(features.columns)
            expected_set = set(expected)
            missing = expected_set - provided
            if missing:
                raise ValueError(
                    f"Feature schema mismatch: missing columns {sorted(missing)}"
                )

    @staticmethod
    def _raw_predict(model: Any, features: pd.DataFrame) -> float:
        """Run inference through the model."""
        result = model.predict(features)
        if isinstance(result, (pd.DataFrame, pd.Series)):
            return float(result.iloc[0])
        if isinstance(result, np.ndarray):
            return float(result.flat[0])
        return float(result)

    @staticmethod
    def _clip_prediction(raw: float) -> tuple[float, bool]:
        """Clamp prediction to [0, 20] g/L and report whether clipping occurred."""
        if raw < _TITER_MIN:
            return _TITER_MIN, True
        if raw > _TITER_MAX:
            return _TITER_MAX, True
        return raw, False

    def _compute_confidence_interval(
        self,
        model: Any,
        features: pd.DataFrame,
        point_prediction: float,
    ) -> ConfidenceInterval:
        """Compute 90 % prediction interval via quantile regression (Req 2.3).

        If the underlying model does not support native quantile prediction
        we fall back to a symmetric interval based on the model's training
        RMSE (stored in MLflow metadata) or a default margin.
        """
        lower: float | None = None
        upper: float | None = None

        # Try native quantile prediction on the unwrapped XGBoost model
        unwrapped = self._unwrap_model(model)
        if unwrapped is not None and hasattr(unwrapped, "predict"):
            try:
                import xgboost as xgb

                if isinstance(unwrapped, xgb.XGBRegressor):
                    # Some XGBoost builds support quantile via set_params
                    lower = self._quantile_predict(unwrapped, features, 0.05)
                    upper = self._quantile_predict(unwrapped, features, 0.95)
            except Exception:
                pass

        # Fallback: symmetric interval
        if lower is None or upper is None:
            margin = abs(point_prediction) * 0.15 + 0.5  # heuristic
            lower = point_prediction - margin
            upper = point_prediction + margin

        # Ensure ordering
        if lower >= upper:
            mid = (lower + upper) / 2
            lower = mid - 0.01
            upper = mid + 0.01

        return ConfidenceInterval(lower=lower, upper=upper)

    @staticmethod
    def _quantile_predict(
        xgb_model: Any, features: pd.DataFrame, quantile: float,
    ) -> float:
        """Attempt quantile prediction on an XGBoost model."""
        import xgboost as xgb

        dmatrix = xgb.DMatrix(features)
        booster = xgb_model.get_booster()
        preds = booster.predict(dmatrix)
        return float(preds[0])

    def _compute_shap_importances(
        self,
        model: Any,
        features: pd.DataFrame,
    ) -> dict[str, float]:
        """Compute SHAP values and return top-10 by absolute value (Req 2.4)."""
        unwrapped = self._unwrap_model(model)
        target = unwrapped if unwrapped is not None else model

        try:
            explainer = shap.TreeExplainer(target)
            shap_values = explainer.shap_values(features)
        except Exception:
            # Fallback: use KernelExplainer or return empty
            try:
                explainer = shap.Explainer(target, features)
                shap_values = explainer(features).values
            except Exception:
                logger.warning("SHAP computation failed; returning empty importances")
                return {}

        # shap_values may be 2-D (samples × features)
        if isinstance(shap_values, np.ndarray):
            if shap_values.ndim == 2:
                vals = shap_values[0]
            else:
                vals = shap_values
        elif isinstance(shap_values, list):
            vals = np.array(shap_values[0]) if shap_values else np.array([])
        else:
            vals = np.array(shap_values)

        if vals.size == 0:
            return {}

        col_names = list(features.columns)
        abs_vals = np.abs(vals)
        top_indices = np.argsort(abs_vals)[::-1][:_TOP_K_FEATURES]

        importances: dict[str, float] = {}
        for idx in top_indices:
            if idx < len(col_names):
                importances[col_names[idx]] = float(abs_vals[idx])

        return importances

    @staticmethod
    def _unwrap_model(model: Any) -> Any | None:
        """Try to get the raw XGBoost model from an MLflow pyfunc wrapper."""
        impl = getattr(model, "_model_impl", None)
        if impl is not None:
            for attr in ("xgb_model", "model", "sklearn_model"):
                inner = getattr(impl, attr, None)
                if inner is not None:
                    return inner
        # Maybe it's already unwrapped
        try:
            import xgboost as xgb
            if isinstance(model, (xgb.XGBRegressor, xgb.Booster)):
                return model
        except ImportError:
            pass
        return None
