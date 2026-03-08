"""Property 4: Titer Prediction Bounds.

For any valid FeatureVector, predicted_titer_g_l is in range [0.0, 20.0].

Validates: Requirements 2.2, 9.3
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import numpy as np
import pandas as pd
import pytest
from hypothesis import given, settings, HealthCheck
from hypothesis import strategies as st

from src.modules.bioprocess.models.titer_predictor import TiterPredictor

# Strategy: generate raw model predictions across a wide range including
# values that should be clipped.
raw_prediction_st = st.floats(min_value=-100.0, max_value=200.0, allow_nan=False, allow_infinity=False)

# Feature names matching the training schema
FEATURE_NAMES = [
    f"{param}_{stat}_day{day}"
    for param in ["pH", "DO", "temperature", "glucose", "lactate", "VCD", "titer", "viability"]
    for stat in ["mean", "std", "slope", "auc", "cv", "range", "delta"]
    for day in range(1, 8)
]


def _make_mock_model(raw_value: float) -> MagicMock:
    """Create a mock MLflow pyfunc model that returns *raw_value*."""
    model = MagicMock()
    model.predict.return_value = np.array([raw_value])
    model.feature_names_in_ = FEATURE_NAMES
    # Metadata for version
    model.metadata = MagicMock()
    model.metadata.model_version = "1.0.0"
    # No _model_impl so SHAP falls back gracefully
    model._model_impl = None
    return model


def _make_features_df() -> pd.DataFrame:
    """Create a valid single-row features DataFrame."""
    rng = np.random.default_rng(42)
    data = {name: rng.normal(5.0, 1.0) for name in FEATURE_NAMES}
    return pd.DataFrame([data])


@settings(max_examples=50, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(raw_pred=raw_prediction_st)
def test_predicted_titer_always_in_valid_range(raw_pred: float):
    """Predicted titer must always be in [0.0, 20.0] regardless of raw model output."""
    mock_model = _make_mock_model(raw_pred)
    features = _make_features_df()

    predictor = TiterPredictor.__new__(TiterPredictor)
    predictor._model = mock_model
    predictor._model_version = "1.0.0"
    predictor._model_uri = "models:/TiterPredictor/Production"

    with patch("src.modules.bioprocess.models.titer_predictor.shap") as mock_shap:
        # Mock SHAP to avoid needing a real tree model
        explainer = MagicMock()
        explainer.shap_values.return_value = np.random.default_rng(0).normal(
            size=(1, len(FEATURE_NAMES))
        )
        mock_shap.TreeExplainer.return_value = explainer

        result = predictor.predict(features, return_confidence=True)

    titer = result["predicted_titer_g_l"]
    assert 0.0 <= titer <= 20.0, (
        f"Predicted titer {titer} is outside valid range [0.0, 20.0] "
        f"(raw model output was {raw_pred})"
    )
