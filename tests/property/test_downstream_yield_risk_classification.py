"""Property 10: Downstream Yield Risk Classification.

For any predicted yield, risk_level is "low" when yield > 85%,
"medium" when 70% <= yield <= 85%, "high" when yield < 70%.

**Validates: Requirement 5.3**
"""

from __future__ import annotations

from unittest.mock import MagicMock

import numpy as np
import pandas as pd
from hypothesis import given, settings, HealthCheck
from hypothesis import strategies as st

from src.modules.bioprocess.models.downstream_yield import DownstreamYieldModel

# Feature names matching the training schema
FEATURE_NAMES = [
    f"{param}_{stat}_day{day}"
    for param in ["pH", "DO", "temperature", "glucose", "lactate", "VCD", "titer", "viability"]
    for stat in ["mean", "std", "slope", "auc", "cv", "range", "delta"]
    for day in range(1, 8)
]

# Strategy for yield values covering all risk regions and boundaries
yield_st = st.floats(min_value=0.0, max_value=100.0, allow_nan=False, allow_infinity=False)


def _make_mock_model(return_value: float) -> MagicMock:
    """Create a mock MLflow pyfunc model returning a fixed scalar."""
    model = MagicMock()
    model.predict.return_value = np.array([return_value])
    model.metadata = MagicMock()
    model.metadata.model_version = "1.0.0"
    return model


def _make_features_df() -> pd.DataFrame:
    """Create a valid single-row features DataFrame."""
    rng = np.random.default_rng(42)
    data = {name: rng.normal(5.0, 1.0) for name in FEATURE_NAMES}
    return pd.DataFrame([data])


def _model_with_yield(yield_value: float) -> DownstreamYieldModel:
    """Return a DownstreamYieldModel pre-loaded with a mock model."""
    m = DownstreamYieldModel.__new__(DownstreamYieldModel)
    m._model = _make_mock_model(yield_value)
    m._model_uri = "models:/DownstreamYield/Production"
    m._model_version = "1.0.0"
    m._audit_logger = None
    return m


@settings(max_examples=200, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(predicted_yield=yield_st)
def test_risk_classification_consistency(predicted_yield: float):
    """Risk level must match the threshold rules for any yield value."""
    model = _model_with_yield(predicted_yield)
    features = _make_features_df()

    result = model.predict_yield(features)
    risk = result["risk_level"]

    if predicted_yield > 85.0:
        assert risk == "low", (
            f"Expected 'low' for yield={predicted_yield} but got '{risk}'"
        )
    elif predicted_yield >= 70.0:
        assert risk == "medium", (
            f"Expected 'medium' for yield={predicted_yield} but got '{risk}'"
        )
    else:
        assert risk == "high", (
            f"Expected 'high' for yield={predicted_yield} but got '{risk}'"
        )


@settings(max_examples=200, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(predicted_yield=yield_st)
def test_confidence_interval_ordering(predicted_yield: float):
    """Confidence interval lower bound must be strictly less than upper bound."""
    model = _model_with_yield(predicted_yield)
    features = _make_features_df()

    result = model.predict_yield(features)
    lower, upper = result["confidence_interval_90"]

    assert lower < upper, (
        f"CI ordering violated: lower={lower} >= upper={upper} "
        f"for yield={predicted_yield}"
    )
