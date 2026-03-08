"""Property 6: SHAP Feature Importances Structure.

For any valid prediction, feature_importances contains exactly 10 entries
sorted by descending absolute SHAP value.

Validates: Requirement 2.4
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import numpy as np
import pandas as pd
import pytest
from hypothesis import given, settings, HealthCheck
from hypothesis import strategies as st

from src.modules.bioprocess.models.titer_predictor import TiterPredictor

FEATURE_NAMES = [
    f"{param}_{stat}_day{day}"
    for param in ["pH", "DO", "temperature", "glucose", "lactate", "VCD", "titer", "viability"]
    for stat in ["mean", "std", "slope", "auc", "cv", "range", "delta"]
    for day in range(1, 8)
]

# Strategy: random seeds to vary SHAP values across runs
seed_st = st.integers(min_value=0, max_value=2**31 - 1)


def _make_mock_model(raw_value: float = 5.0) -> MagicMock:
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


@settings(max_examples=30, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(seed=seed_st)
def test_shap_importances_has_10_entries_sorted_descending(seed: int):
    """feature_importances must have exactly 10 entries sorted by descending abs SHAP."""
    mock_model = _make_mock_model()
    features = _make_features_df()

    predictor = TiterPredictor.__new__(TiterPredictor)
    predictor._model = mock_model
    predictor._model_version = "1.0.0"
    predictor._model_uri = "models:/TiterPredictor/Production"

    rng = np.random.default_rng(seed)
    shap_vals = rng.normal(size=(1, len(FEATURE_NAMES)))

    with patch("src.modules.bioprocess.models.titer_predictor.shap") as mock_shap:
        explainer = MagicMock()
        explainer.shap_values.return_value = shap_vals
        mock_shap.TreeExplainer.return_value = explainer

        result = predictor.predict(features, return_confidence=False)

    importances = result["feature_importances"]

    # Exactly 10 entries
    assert len(importances) == 10, (
        f"Expected 10 feature importances, got {len(importances)}"
    )

    # Values should be sorted in descending order
    values = list(importances.values())
    for i in range(len(values) - 1):
        assert values[i] >= values[i + 1], (
            f"Feature importances not sorted descending at index {i}: "
            f"{values[i]} < {values[i + 1]}"
        )
