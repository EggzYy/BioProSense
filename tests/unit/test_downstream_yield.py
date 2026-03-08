"""Unit tests for DownstreamYieldModel.

Tests prediction with valid features, risk classification at boundary
values, confidence interval ordering, and audit log entry creation.

Requirements: 5.1, 5.2, 5.3, 5.4
"""

from __future__ import annotations

import logging
from unittest.mock import MagicMock, patch

import numpy as np
import pandas as pd
import pytest

from src.modules.bioprocess.models.downstream_yield import DownstreamYieldModel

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


def _model_with_yield(
    yield_value: float = 80.0,
    audit_logger: MagicMock | None = None,
) -> DownstreamYieldModel:
    """Return a DownstreamYieldModel pre-loaded with a mock model."""
    m = DownstreamYieldModel.__new__(DownstreamYieldModel)
    m._model = _mock_model(yield_value)
    m._model_uri = "models:/DownstreamYield/Production"
    m._model_version = "1.0.0"
    m._audit_logger = audit_logger
    return m


# ---------------------------------------------------------------------------
# Test: prediction with valid features (Req 5.1)
# ---------------------------------------------------------------------------

class TestValidPrediction:
    def test_returns_expected_keys(self):
        m = _model_with_yield(80.0)
        result = m.predict_yield(_features_df())

        assert "predicted_yield_pct" in result
        assert "confidence_interval_90" in result
        assert "risk_level" in result
        assert "model_version" in result

    def test_predicted_yield_value(self):
        m = _model_with_yield(82.5)
        result = m.predict_yield(_features_df())
        assert result["predicted_yield_pct"] == 82.5

    def test_model_version_from_metadata(self):
        m = _model_with_yield(80.0)
        result = m.predict_yield(_features_df())
        assert result["model_version"] == "1.0.0"

    def test_high_yield_prediction(self):
        m = _model_with_yield(95.0)
        result = m.predict_yield(_features_df())
        assert result["predicted_yield_pct"] == 95.0

    def test_low_yield_prediction(self):
        m = _model_with_yield(50.0)
        result = m.predict_yield(_features_df())
        assert result["predicted_yield_pct"] == 50.0


# ---------------------------------------------------------------------------
# Test: risk classification at boundary values (Req 5.3)
# ---------------------------------------------------------------------------

class TestRiskClassification:
    def test_low_risk_above_85(self):
        m = _model_with_yield(90.0)
        result = m.predict_yield(_features_df())
        assert result["risk_level"] == "low"

    def test_low_risk_just_above_85(self):
        m = _model_with_yield(85.01)
        result = m.predict_yield(_features_df())
        assert result["risk_level"] == "low"

    def test_medium_risk_at_85(self):
        """yield=85 is NOT > 85, so should be medium."""
        m = _model_with_yield(85.0)
        result = m.predict_yield(_features_df())
        assert result["risk_level"] == "medium"

    def test_medium_risk_at_70(self):
        """yield=70 is >= 70, so should be medium."""
        m = _model_with_yield(70.0)
        result = m.predict_yield(_features_df())
        assert result["risk_level"] == "medium"

    def test_medium_risk_between_70_and_85(self):
        m = _model_with_yield(77.5)
        result = m.predict_yield(_features_df())
        assert result["risk_level"] == "medium"

    def test_high_risk_below_70(self):
        m = _model_with_yield(60.0)
        result = m.predict_yield(_features_df())
        assert result["risk_level"] == "high"

    def test_high_risk_just_below_70(self):
        m = _model_with_yield(69.99)
        result = m.predict_yield(_features_df())
        assert result["risk_level"] == "high"

    def test_high_risk_zero(self):
        m = _model_with_yield(0.0)
        result = m.predict_yield(_features_df())
        assert result["risk_level"] == "high"


# ---------------------------------------------------------------------------
# Test: confidence interval ordering (Req 5.2)
# ---------------------------------------------------------------------------

class TestConfidenceInterval:
    def test_lower_less_than_upper(self):
        m = _model_with_yield(80.0)
        result = m.predict_yield(_features_df())
        lower, upper = result["confidence_interval_90"]
        assert lower < upper

    def test_ci_for_high_yield(self):
        m = _model_with_yield(95.0)
        result = m.predict_yield(_features_df())
        lower, upper = result["confidence_interval_90"]
        assert lower < upper

    def test_ci_for_low_yield(self):
        m = _model_with_yield(10.0)
        result = m.predict_yield(_features_df())
        lower, upper = result["confidence_interval_90"]
        assert lower < upper

    def test_ci_for_zero_yield(self):
        m = _model_with_yield(0.0)
        result = m.predict_yield(_features_df())
        lower, upper = result["confidence_interval_90"]
        assert lower < upper


# ---------------------------------------------------------------------------
# Test: audit log entry creation (Req 5.4)
# ---------------------------------------------------------------------------

class TestAuditLog:
    def test_audit_logger_called(self):
        audit_logger = MagicMock()
        m = _model_with_yield(80.0, audit_logger=audit_logger)

        m.predict_yield(_features_df())

        audit_logger.log.assert_called_once()
        log_entry = audit_logger.log.call_args[0][0]
        assert "batch_id" in log_entry
        assert "predicted_yield_pct" in log_entry
        assert "risk_level" in log_entry
        assert "confidence_interval_90" in log_entry
        assert "model_version" in log_entry
        assert "timestamp" in log_entry

    def test_audit_log_contains_correct_values(self):
        audit_logger = MagicMock()
        m = _model_with_yield(82.0, audit_logger=audit_logger)

        m.predict_yield(_features_df())

        log_entry = audit_logger.log.call_args[0][0]
        assert log_entry["predicted_yield_pct"] == 82.0
        assert log_entry["risk_level"] == "medium"
        assert log_entry["model_version"] == "1.0.0"

    def test_falls_back_to_standard_logging(self, caplog):
        m = _model_with_yield(80.0)

        with caplog.at_level(logging.INFO):
            m.predict_yield(_features_df())

        assert any(
            "Downstream yield prediction audit" in record.message
            for record in caplog.records
        )


# ---------------------------------------------------------------------------
# Test: input validation
# ---------------------------------------------------------------------------

class TestInputValidation:
    def test_rejects_empty_dataframe(self):
        m = _model_with_yield()
        with pytest.raises(ValueError, match="empty"):
            m.predict_yield(pd.DataFrame())

    def test_rejects_nan_features(self):
        m = _model_with_yield()
        df = _features_df()
        df.iloc[0, 0] = float("nan")
        with pytest.raises(ValueError, match="NaN"):
            m.predict_yield(df)

    def test_rejects_inf_features(self):
        m = _model_with_yield()
        df = _features_df()
        df.iloc[0, 0] = float("inf")
        with pytest.raises(ValueError, match="non-finite"):
            m.predict_yield(df)


# ---------------------------------------------------------------------------
# Test: model loading
# ---------------------------------------------------------------------------

class TestModelLoading:
    @patch("src.modules.bioprocess.models.downstream_yield.load_model")
    def test_loads_model_on_first_call(self, mock_load):
        mock_load.return_value = _mock_model(80.0)

        m = DownstreamYieldModel()
        m.predict_yield(_features_df())

        mock_load.assert_called_once()

    @patch("src.modules.bioprocess.models.downstream_yield.load_model")
    def test_caches_model_after_first_load(self, mock_load):
        mock_load.return_value = _mock_model(80.0)

        m = DownstreamYieldModel()
        m.predict_yield(_features_df())
        m.predict_yield(_features_df())

        # Should only load once
        mock_load.assert_called_once()
