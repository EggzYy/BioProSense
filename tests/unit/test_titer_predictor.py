"""Unit tests for TiterPredictor.

Tests prediction schema, clipping, input validation, feature schema
mismatch, and model loading retry/fallback behaviour.

Requirements: 2.1, 2.2, 2.5, 2.6, 2.8, 9.1, 9.3
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import numpy as np
import pandas as pd
import pytest

from src.modules.bioprocess.models.titer_predictor import TiterPredictor

# Shared feature names (8 params × 7 stats × 7 days = 392 features)
FEATURE_NAMES = [
    f"{param}_{stat}_day{day}"
    for param in ["pH", "DO", "temperature", "glucose", "lactate", "VCD", "titer", "viability"]
    for stat in ["mean", "std", "slope", "auc", "cv", "range", "delta"]
    for day in range(1, 8)
]


def _mock_model(raw_value: float = 5.0) -> MagicMock:
    """Create a mock MLflow pyfunc model returning *raw_value*."""
    model = MagicMock()
    model.predict.return_value = np.array([raw_value])
    model.feature_names_in_ = FEATURE_NAMES
    model.metadata = MagicMock()
    model.metadata.model_version = "2.1.0"
    model._model_impl = None
    return model


def _features_df(**overrides: float) -> pd.DataFrame:
    """Single-row DataFrame with valid feature values."""
    rng = np.random.default_rng(42)
    data = {name: rng.normal(5.0, 1.0) for name in FEATURE_NAMES}
    data.update(overrides)
    return pd.DataFrame([data])


def _predictor_with_model(model: MagicMock) -> TiterPredictor:
    """Return a TiterPredictor pre-loaded with *model* (skip MLflow)."""
    p = TiterPredictor.__new__(TiterPredictor)
    p._model = model
    p._model_version = getattr(model.metadata, "model_version", "0.0.0")
    p._model_uri = "models:/TiterPredictor/Production"
    return p


# ---------------------------------------------------------------------------
# Helpers to patch SHAP globally for all tests in this module
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def _patch_shap():
    """Patch SHAP for all tests so we don't need a real tree model."""
    with patch("src.modules.bioprocess.models.titer_predictor.shap") as mock_shap:
        explainer = MagicMock()
        explainer.shap_values.return_value = np.random.default_rng(0).normal(
            size=(1, len(FEATURE_NAMES))
        )
        mock_shap.TreeExplainer.return_value = explainer
        yield mock_shap


# ---------------------------------------------------------------------------
# Test: valid prediction returns expected schema (Req 2.1)
# ---------------------------------------------------------------------------

class TestPredictionSchema:
    def test_returns_expected_keys(self):
        model = _mock_model(5.5)
        predictor = _predictor_with_model(model)
        result = predictor.predict(_features_df(), return_confidence=True)

        assert "predicted_titer_g_l" in result
        assert "confidence_interval_90" in result
        assert "model_version" in result
        assert "feature_importances" in result

    def test_model_version_from_metadata(self):
        model = _mock_model(5.5)
        predictor = _predictor_with_model(model)
        result = predictor.predict(_features_df())
        assert result["model_version"] == "2.1.0"

    def test_no_confidence_when_not_requested(self):
        model = _mock_model(5.5)
        predictor = _predictor_with_model(model)
        result = predictor.predict(_features_df(), return_confidence=False)
        assert result["confidence_interval_90"] is None

    def test_feature_importances_is_dict(self):
        model = _mock_model(5.5)
        predictor = _predictor_with_model(model)
        result = predictor.predict(_features_df())
        assert isinstance(result["feature_importances"], dict)


# ---------------------------------------------------------------------------
# Test: prediction clipping (Req 2.2, 9.3)
# ---------------------------------------------------------------------------

class TestPredictionClipping:
    def test_clips_above_max(self):
        model = _mock_model(25.0)
        predictor = _predictor_with_model(model)
        result = predictor.predict(_features_df())

        assert result["predicted_titer_g_l"] == 20.0
        assert result.get("metadata", {}).get("clipped") is True

    def test_clips_below_min(self):
        model = _mock_model(-3.0)
        predictor = _predictor_with_model(model)
        result = predictor.predict(_features_df())

        assert result["predicted_titer_g_l"] == 0.0
        assert result.get("metadata", {}).get("clipped") is True

    def test_no_clip_within_range(self):
        model = _mock_model(10.0)
        predictor = _predictor_with_model(model)
        result = predictor.predict(_features_df())

        assert result["predicted_titer_g_l"] == 10.0
        assert "metadata" not in result

    def test_boundary_zero_not_clipped(self):
        model = _mock_model(0.0)
        predictor = _predictor_with_model(model)
        result = predictor.predict(_features_df())
        assert result["predicted_titer_g_l"] == 0.0
        assert "metadata" not in result

    def test_boundary_twenty_not_clipped(self):
        model = _mock_model(20.0)
        predictor = _predictor_with_model(model)
        result = predictor.predict(_features_df())
        assert result["predicted_titer_g_l"] == 20.0
        assert "metadata" not in result


# ---------------------------------------------------------------------------
# Test: rejection of non-finite input features (Req 2.6)
# ---------------------------------------------------------------------------

class TestNonFiniteRejection:
    def test_rejects_nan(self):
        model = _mock_model()
        predictor = _predictor_with_model(model)
        df = _features_df(**{FEATURE_NAMES[0]: float("nan")})

        with pytest.raises(ValueError, match="non-finite|NaN"):
            predictor.predict(df)

    def test_rejects_positive_inf(self):
        model = _mock_model()
        predictor = _predictor_with_model(model)
        df = _features_df(**{FEATURE_NAMES[0]: float("inf")})

        with pytest.raises(ValueError, match="non-finite|NaN"):
            predictor.predict(df)

    def test_rejects_negative_inf(self):
        model = _mock_model()
        predictor = _predictor_with_model(model)
        df = _features_df(**{FEATURE_NAMES[0]: float("-inf")})

        with pytest.raises(ValueError, match="non-finite|NaN"):
            predictor.predict(df)

    def test_rejects_empty_dataframe(self):
        model = _mock_model()
        predictor = _predictor_with_model(model)
        df = pd.DataFrame()

        with pytest.raises(ValueError, match="empty"):
            predictor.predict(df)


# ---------------------------------------------------------------------------
# Test: feature schema mismatch (Req 2.5)
# ---------------------------------------------------------------------------

class TestFeatureSchemaMismatch:
    def test_missing_columns_raises(self):
        model = _mock_model()
        predictor = _predictor_with_model(model)
        # DataFrame with only a subset of expected columns
        df = pd.DataFrame([{FEATURE_NAMES[0]: 1.0, FEATURE_NAMES[1]: 2.0}])

        with pytest.raises(ValueError, match="schema mismatch|missing"):
            predictor.predict(df)

    def test_extra_columns_accepted(self):
        """Extra columns beyond the training schema should not cause errors."""
        model = _mock_model(5.0)
        predictor = _predictor_with_model(model)
        df = _features_df()
        df["extra_column"] = 99.0

        # Should not raise — extra columns are simply ignored during reorder
        result = predictor.predict(df)
        assert 0.0 <= result["predicted_titer_g_l"] <= 20.0


# ---------------------------------------------------------------------------
# Test: model loading retry and fallback (Req 2.8, 9.1)
# ---------------------------------------------------------------------------

class TestModelLoadingRetryFallback:
    @patch("src.modules.bioprocess.models.titer_predictor.load_model")
    def test_loads_model_on_first_predict(self, mock_load, _patch_shap):
        model = _mock_model(5.0)
        mock_load.return_value = model

        predictor = TiterPredictor(model_uri="models:/TiterPredictor/Production")
        result = predictor.predict(_features_df())

        mock_load.assert_called_once_with("models:/TiterPredictor/Production")
        assert 0.0 <= result["predicted_titer_g_l"] <= 20.0

    @patch("src.modules.bioprocess.models.titer_predictor.load_model")
    def test_caches_model_after_first_load(self, mock_load, _patch_shap):
        model = _mock_model(5.0)
        mock_load.return_value = model

        predictor = TiterPredictor()
        predictor.predict(_features_df())
        predictor.predict(_features_df())

        # load_model should only be called once
        mock_load.assert_called_once()

    @patch("src.modules.bioprocess.models.titer_predictor.load_model")
    def test_reload_model_clears_cache(self, mock_load, _patch_shap):
        model = _mock_model(5.0)
        mock_load.return_value = model

        predictor = TiterPredictor()
        predictor.predict(_features_df())
        predictor.reload_model()

        assert mock_load.call_count == 2

    @patch("src.modules.bioprocess.models.titer_predictor.load_model")
    def test_raises_when_load_fails_and_no_cache(self, mock_load, _patch_shap):
        mock_load.side_effect = RuntimeError("MLflow unavailable")

        predictor = TiterPredictor()
        with pytest.raises(RuntimeError, match="MLflow unavailable"):
            predictor.predict(_features_df())
