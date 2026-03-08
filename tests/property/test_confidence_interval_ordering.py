"""Property 5: Confidence Interval Ordering.

For any prediction with confidence interval, lower bound is strictly less
than upper bound.

Validates: Requirements 2.3, 5.2, 7.5
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import numpy as np
import pandas as pd
import pytest
from hypothesis import given, settings, HealthCheck
from hypothesis import strategies as st

from src.modules.bioprocess.models.titer_predictor import TiterPredictor

# Strategy: generate raw model predictions across a wide range
raw_prediction_st = st.floats(min_value=-50.0, max_value=100.0, allow_nan=False, allow_infinity=False)

FEATURE_NAMES = [
    f"{param}_{stat}_day{day}"
    for param in ["pH", "DO", "temperature", "glucose", "lactate", "VCD", "titer", "viability"]
    for stat in ["mean", "std", "slope", "auc", "cv", "range", "delta"]
    for day in range(1, 8)
]


def _make_mock_model(raw_value: float) -> MagicMock:
    model = MagicMock()
    model.predict.return_value = np.array([raw_value])
    model.feature_names_in_ = FEATURE_NAMES
    model.metadata = MagicMock()
    model.metadata.model_version = "1.0.0"
    model._model_impl = None
    return model


def _make_features_df() -> pd.DataFrame:
    rng = np.random.default_rng(42)
    data = {name: rng.normal(5.0, 1.0) for name in FEATURE_NAMES}
    return pd.DataFrame([data])


@settings(max_examples=50, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(raw_pred=raw_prediction_st)
def test_confidence_interval_lower_less_than_upper(raw_pred: float):
    """When confidence interval is requested, lower < upper must always hold."""
    mock_model = _make_mock_model(raw_pred)
    features = _make_features_df()

    predictor = TiterPredictor.__new__(TiterPredictor)
    predictor._model = mock_model
    predictor._model_version = "1.0.0"
    predictor._model_uri = "models:/TiterPredictor/Production"

    with patch("src.modules.bioprocess.models.titer_predictor.shap") as mock_shap:
        explainer = MagicMock()
        explainer.shap_values.return_value = np.random.default_rng(0).normal(
            size=(1, len(FEATURE_NAMES))
        )
        mock_shap.TreeExplainer.return_value = explainer

        result = predictor.predict(features, return_confidence=True)

    ci = result["confidence_interval_90"]
    assert ci is not None, "Confidence interval should be present when requested"
    lower, upper = ci
    assert lower < upper, (
        f"Confidence interval ordering violated: lower={lower} >= upper={upper} "
        f"(raw prediction={raw_pred})"
    )
