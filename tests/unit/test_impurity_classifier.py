"""Unit tests for ImpurityClassifier.

Tests classification in accept/reject ranges, boundary values,
and audit log entry creation.

Requirements: 3.1, 3.2, 3.3, 3.4
"""

from __future__ import annotations

import logging
from unittest.mock import MagicMock, patch

import numpy as np
import pandas as pd
import pytest

from src.modules.bioprocess.models.impurity_classifier import ImpurityClassifier

# Shared feature names (8 params × 7 stats × 7 days = 392 features)
FEATURE_NAMES = [
    f"{param}_{stat}_day{day}"
    for param in ["pH", "DO", "temperature", "glucose", "lactate", "VCD", "titer", "viability"]
    for stat in ["mean", "std", "slope", "auc", "cv", "range", "delta"]
    for day in range(1, 8)
]


def _mock_model(raw_value: float) -> MagicMock:
    """Create a mock MLflow pyfunc model returning *raw_value*."""
    model = MagicMock()
    model.predict.return_value = np.array([raw_value])
    model.metadata = MagicMock()
    model.metadata.model_version = "1.0.0"
    return model


def _features_df() -> pd.DataFrame:
    """Single-row DataFrame with valid feature values."""
    rng = np.random.default_rng(42)
    data = {name: rng.normal(5.0, 1.0) for name in FEATURE_NAMES}
    return pd.DataFrame([data])


def _classifier_with_models(
    hcp: float = 50.0,
    aggregates: float = 2.0,
    charge_variants: float = 5.0,
) -> ImpurityClassifier:
    """Return an ImpurityClassifier pre-loaded with mock models (skip MLflow)."""
    clf = ImpurityClassifier.__new__(ImpurityClassifier)
    clf._hcp_model = _mock_model(hcp)
    clf._aggregates_model = _mock_model(aggregates)
    clf._charge_variants_model = _mock_model(charge_variants)
    clf._model_version = "1.0.0"
    clf._hcp_model_uri = "models:/ImpurityClassifier_HCP/Production"
    clf._aggregates_model_uri = "models:/ImpurityClassifier_Aggregates/Production"
    clf._charge_variants_model_uri = "models:/ImpurityClassifier_ChargeVariants/Production"
    clf._audit_logger = None
    return clf


# ---------------------------------------------------------------------------
# Test: classification with values clearly in accept range (Req 3.1, 3.2)
# ---------------------------------------------------------------------------

class TestAcceptClassification:
    def test_all_below_thresholds(self):
        clf = _classifier_with_models(hcp=50.0, aggregates=2.0, charge_variants=5.0)
        result = clf.classify(_features_df())

        assert result["classification"] == "accept"
        assert result["impurity_predictions"]["HCP_ppm"] == 50.0
        assert result["impurity_predictions"]["aggregates_pct"] == 2.0
        assert result["impurity_predictions"]["charge_variants_pct"] == 5.0

    def test_very_low_values(self):
        clf = _classifier_with_models(hcp=1.0, aggregates=0.1, charge_variants=0.5)
        result = clf.classify(_features_df())
        assert result["classification"] == "accept"

    def test_returns_expected_keys(self):
        clf = _classifier_with_models()
        result = clf.classify(_features_df())

        assert "classification" in result
        assert "confidence" in result
        assert "impurity_predictions" in result
        assert "model_version" in result

    def test_model_version_from_metadata(self):
        clf = _classifier_with_models()
        result = clf.classify(_features_df())
        assert result["model_version"] == "1.0.0"

    def test_confidence_in_range(self):
        clf = _classifier_with_models()
        result = clf.classify(_features_df())
        assert 0.0 <= result["confidence"] <= 1.0


# ---------------------------------------------------------------------------
# Test: classification with values clearly in reject range (Req 3.2)
# ---------------------------------------------------------------------------

class TestRejectClassification:
    def test_hcp_above_threshold(self):
        clf = _classifier_with_models(hcp=150.0, aggregates=2.0, charge_variants=5.0)
        result = clf.classify(_features_df())
        assert result["classification"] == "reject"

    def test_aggregates_above_threshold(self):
        clf = _classifier_with_models(hcp=50.0, aggregates=8.0, charge_variants=5.0)
        result = clf.classify(_features_df())
        assert result["classification"] == "reject"

    def test_charge_variants_above_threshold(self):
        clf = _classifier_with_models(hcp=50.0, aggregates=2.0, charge_variants=15.0)
        result = clf.classify(_features_df())
        assert result["classification"] == "reject"

    def test_all_above_thresholds(self):
        clf = _classifier_with_models(hcp=200.0, aggregates=10.0, charge_variants=20.0)
        result = clf.classify(_features_df())
        assert result["classification"] == "reject"

    def test_confidence_in_range_for_reject(self):
        clf = _classifier_with_models(hcp=200.0, aggregates=10.0, charge_variants=20.0)
        result = clf.classify(_features_df())
        assert 0.0 <= result["confidence"] <= 1.0


# ---------------------------------------------------------------------------
# Test: boundary values (Req 3.2)
# ---------------------------------------------------------------------------

class TestBoundaryValues:
    def test_hcp_exactly_at_threshold_rejects(self):
        """HCP=100 is NOT below 100, so should reject."""
        clf = _classifier_with_models(hcp=100.0, aggregates=2.0, charge_variants=5.0)
        result = clf.classify(_features_df())
        assert result["classification"] == "reject"

    def test_aggregates_exactly_at_threshold_rejects(self):
        """aggregates=5 is NOT below 5, so should reject."""
        clf = _classifier_with_models(hcp=50.0, aggregates=5.0, charge_variants=5.0)
        result = clf.classify(_features_df())
        assert result["classification"] == "reject"

    def test_charge_variants_exactly_at_threshold_rejects(self):
        """charge_variants=10 is NOT below 10, so should reject."""
        clf = _classifier_with_models(hcp=50.0, aggregates=2.0, charge_variants=10.0)
        result = clf.classify(_features_df())
        assert result["classification"] == "reject"

    def test_just_below_all_thresholds_accepts(self):
        clf = _classifier_with_models(hcp=99.99, aggregates=4.99, charge_variants=9.99)
        result = clf.classify(_features_df())
        assert result["classification"] == "accept"


# ---------------------------------------------------------------------------
# Test: audit log entry creation (Req 3.4)
# ---------------------------------------------------------------------------

class TestAuditLog:
    def test_audit_logger_called(self):
        audit_logger = MagicMock()
        clf = _classifier_with_models(hcp=50.0, aggregates=2.0, charge_variants=5.0)
        clf._audit_logger = audit_logger

        clf.classify(_features_df())

        audit_logger.log.assert_called_once()
        log_entry = audit_logger.log.call_args[0][0]
        assert "batch_id" in log_entry
        assert "HCP_ppm" in log_entry
        assert "aggregates_pct" in log_entry
        assert "charge_variants_pct" in log_entry
        assert "classification" in log_entry
        assert "confidence" in log_entry
        assert "timestamp" in log_entry

    def test_audit_log_contains_correct_values(self):
        audit_logger = MagicMock()
        clf = _classifier_with_models(hcp=50.0, aggregates=2.0, charge_variants=5.0)
        clf._audit_logger = audit_logger

        clf.classify(_features_df())

        log_entry = audit_logger.log.call_args[0][0]
        assert log_entry["HCP_ppm"] == 50.0
        assert log_entry["aggregates_pct"] == 2.0
        assert log_entry["charge_variants_pct"] == 5.0
        assert log_entry["classification"] == "accept"

    def test_falls_back_to_standard_logging(self, caplog):
        clf = _classifier_with_models(hcp=50.0, aggregates=2.0, charge_variants=5.0)
        # No audit_logger set — should use standard logging

        with caplog.at_level(logging.INFO):
            clf.classify(_features_df())

        assert any("Impurity classification audit" in record.message for record in caplog.records)


# ---------------------------------------------------------------------------
# Test: input validation
# ---------------------------------------------------------------------------

class TestInputValidation:
    def test_rejects_empty_dataframe(self):
        clf = _classifier_with_models()
        with pytest.raises(ValueError, match="empty"):
            clf.classify(pd.DataFrame())

    def test_rejects_nan_features(self):
        clf = _classifier_with_models()
        df = _features_df()
        df.iloc[0, 0] = float("nan")
        with pytest.raises(ValueError, match="NaN"):
            clf.classify(df)

    def test_rejects_inf_features(self):
        clf = _classifier_with_models()
        df = _features_df()
        df.iloc[0, 0] = float("inf")
        with pytest.raises(ValueError, match="non-finite"):
            clf.classify(df)


# ---------------------------------------------------------------------------
# Test: model loading (Req 3.5)
# ---------------------------------------------------------------------------

class TestModelLoading:
    @patch("src.modules.bioprocess.models.impurity_classifier.load_model")
    def test_loads_all_three_models(self, mock_load):
        mock_load.return_value = _mock_model(50.0)

        clf = ImpurityClassifier()
        clf.classify(_features_df())

        assert mock_load.call_count == 3

    @patch("src.modules.bioprocess.models.impurity_classifier.load_model")
    def test_caches_models_after_first_load(self, mock_load):
        mock_load.return_value = _mock_model(50.0)

        clf = ImpurityClassifier()
        clf.classify(_features_df())
        clf.classify(_features_df())

        # Should only load 3 models once, not 6
        assert mock_load.call_count == 3
