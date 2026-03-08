"""ImpurityClassifier: Random Forest-based impurity classification.

Classifies batches as accept/reject based on predicted impurity levels
(HCP, aggregates, charge variants) using three separate Random Forest
models loaded from MLflow Registry.

Requirements: 3.1, 3.2, 3.3, 3.4, 3.5
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Optional

import numpy as np
import pandas as pd

from .utils.model_utils import load_model

logger = logging.getLogger(__name__)

# Acceptance thresholds — Req 3.2
_HCP_THRESHOLD_PPM = 100.0
_AGGREGATES_THRESHOLD_PCT = 5.0
_CHARGE_VARIANTS_THRESHOLD_PCT = 10.0

# Default MLflow model URIs for the three impurity models
_DEFAULT_HCP_URI = "models:/ImpurityClassifier_HCP/Production"
_DEFAULT_AGGREGATES_URI = "models:/ImpurityClassifier_Aggregates/Production"
_DEFAULT_CHARGE_VARIANTS_URI = "models:/ImpurityClassifier_ChargeVariants/Production"


class ImpurityClassifier:
    """Classifies batches as accept/reject based on predicted impurity levels.

    Uses three separate Random Forest models (HCP, aggregates, charge
    variants) loaded from MLflow Registry.  Models are cached in memory
    for the application lifecycle.

    Args:
        hcp_model_uri: MLflow URI for the HCP model.
        aggregates_model_uri: MLflow URI for the aggregates model.
        charge_variants_model_uri: MLflow URI for the charge variants model.
        audit_logger: Optional logger for audit entries.  Falls back to
            the standard ``logging`` module when not provided.
    """

    def __init__(
        self,
        hcp_model_uri: str = _DEFAULT_HCP_URI,
        aggregates_model_uri: str = _DEFAULT_AGGREGATES_URI,
        charge_variants_model_uri: str = _DEFAULT_CHARGE_VARIANTS_URI,
        audit_logger: Optional[Any] = None,
    ) -> None:
        self._hcp_model_uri = hcp_model_uri
        self._aggregates_model_uri = aggregates_model_uri
        self._charge_variants_model_uri = charge_variants_model_uri

        self._hcp_model: Any | None = None
        self._aggregates_model: Any | None = None
        self._charge_variants_model: Any | None = None
        self._model_version: str = "0.0.0"

        self._audit_logger = audit_logger

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def classify(self, features: pd.DataFrame) -> dict[str, Any]:
        """Classify batch quality based on predicted impurity levels.

        Args:
            features: Single-row DataFrame whose columns match the
                training schema.

        Returns:
            Dict with keys ``classification``, ``confidence``,
            ``impurity_predictions``, and ``model_version``.

        Raises:
            ValueError: If features fail validation (empty, non-finite).
        """
        self._ensure_models()

        # --- Validate input (Req 3.1) ---
        self._validate_features(features)

        # --- Predict impurity levels (Req 3.1) ---
        hcp_ppm = self._predict_single(self._hcp_model, features)
        aggregates_pct = self._predict_single(self._aggregates_model, features)
        charge_variants_pct = self._predict_single(self._charge_variants_model, features)

        # --- Apply acceptance thresholds (Req 3.2) ---
        classification = self._apply_thresholds(hcp_ppm, aggregates_pct, charge_variants_pct)

        # --- Compute confidence score (Req 3.3) ---
        confidence = self._compute_confidence(
            hcp_ppm, aggregates_pct, charge_variants_pct,
        )

        # --- Log to audit (Req 3.4) ---
        batch_id = self._extract_batch_id(features)
        self._log_classification(
            batch_id=batch_id,
            hcp_ppm=hcp_ppm,
            aggregates_pct=aggregates_pct,
            charge_variants_pct=charge_variants_pct,
            classification=classification,
            confidence=confidence,
        )

        return {
            "classification": classification,
            "confidence": confidence,
            "impurity_predictions": {
                "HCP_ppm": hcp_ppm,
                "aggregates_pct": aggregates_pct,
                "charge_variants_pct": charge_variants_pct,
            },
            "model_version": self._model_version,
        }

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _ensure_models(self) -> None:
        """Load all three models on first use; cache thereafter (Req 3.5)."""
        if self._hcp_model is None:
            self._hcp_model = load_model(self._hcp_model_uri)
            metadata = getattr(self._hcp_model, "metadata", None)
            self._model_version = (
                getattr(metadata, "model_version", None) if metadata else None
            ) or "0.0.0"
        if self._aggregates_model is None:
            self._aggregates_model = load_model(self._aggregates_model_uri)
        if self._charge_variants_model is None:
            self._charge_variants_model = load_model(self._charge_variants_model_uri)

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
        """Run inference through a single model and return scalar prediction."""
        result = model.predict(features)
        if isinstance(result, (pd.DataFrame, pd.Series)):
            return float(result.iloc[0])
        if isinstance(result, np.ndarray):
            return float(result.flat[0])
        return float(result)

    @staticmethod
    def _apply_thresholds(
        hcp_ppm: float,
        aggregates_pct: float,
        charge_variants_pct: float,
    ) -> str:
        """Classify as 'accept' iff all impurities are below thresholds (Req 3.2)."""
        if (
            hcp_ppm < _HCP_THRESHOLD_PPM
            and aggregates_pct < _AGGREGATES_THRESHOLD_PCT
            and charge_variants_pct < _CHARGE_VARIANTS_THRESHOLD_PCT
        ):
            return "accept"
        return "reject"

    @staticmethod
    def _compute_confidence(
        hcp_ppm: float,
        aggregates_pct: float,
        charge_variants_pct: float,
    ) -> float:
        """Compute a confidence score in [0.0, 1.0] for the classification.

        The confidence is based on how far each impurity value is from its
        threshold.  Values well within or well outside the thresholds yield
        higher confidence; values near the boundary yield lower confidence.
        """
        # Normalised distance from threshold (positive = below threshold)
        hcp_margin = (_HCP_THRESHOLD_PPM - hcp_ppm) / _HCP_THRESHOLD_PPM
        agg_margin = (_AGGREGATES_THRESHOLD_PCT - aggregates_pct) / _AGGREGATES_THRESHOLD_PCT
        cv_margin = (_CHARGE_VARIANTS_THRESHOLD_PCT - charge_variants_pct) / _CHARGE_VARIANTS_THRESHOLD_PCT

        # Average absolute margin — the further from the boundary, the more confident
        avg_abs_margin = (abs(hcp_margin) + abs(agg_margin) + abs(cv_margin)) / 3.0

        # Map to [0, 1] using a sigmoid-like transform
        confidence = 1.0 / (1.0 + np.exp(-5.0 * avg_abs_margin))

        # Clamp to [0.0, 1.0]
        return float(np.clip(confidence, 0.0, 1.0))

    @staticmethod
    def _extract_batch_id(features: pd.DataFrame) -> str:
        """Try to extract batch_id from features metadata or return 'unknown'."""
        if "batch_id" in features.columns:
            return str(features["batch_id"].iloc[0])
        return "unknown"

    def _log_classification(
        self,
        batch_id: str,
        hcp_ppm: float,
        aggregates_pct: float,
        charge_variants_pct: float,
        classification: str,
        confidence: float,
    ) -> None:
        """Log classification decision to audit log (Req 3.4)."""
        timestamp = datetime.now(timezone.utc).isoformat()
        log_entry = {
            "batch_id": batch_id,
            "HCP_ppm": hcp_ppm,
            "aggregates_pct": aggregates_pct,
            "charge_variants_pct": charge_variants_pct,
            "classification": classification,
            "confidence": confidence,
            "timestamp": timestamp,
        }

        if self._audit_logger is not None:
            self._audit_logger.log(log_entry)
        else:
            logger.info("Impurity classification audit: %s", log_entry)
