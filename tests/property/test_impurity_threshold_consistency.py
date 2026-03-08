"""Property 7: Impurity Classification Threshold Consistency.

For any predicted impurity values, classify as "accept" iff
HCP < 100 AND aggregates < 5% AND charge_variants < 10%,
confidence in [0.0, 1.0].

**Validates: Requirements 3.2, 3.3**
"""

from __future__ import annotations

from unittest.mock import MagicMock

import numpy as np
import pandas as pd
from hypothesis import given, settings, HealthCheck
from hypothesis import strategies as st

from src.modules.bioprocess.models.impurity_classifier import ImpurityClassifier

# Feature names matching the training schema
FEATURE_NAMES = [
    f"{param}_{stat}_day{day}"
    for param in ["pH", "DO", "temperature", "glucose", "lactate", "VCD", "titer", "viability"]
    for stat in ["mean", "std", "slope", "auc", "cv", "range", "delta"]
    for day in range(1, 8)
]

# Strategies for impurity predictions — cover accept, reject, and boundary regions
hcp_st = st.floats(min_value=0.0, max_value=500.0, allow_nan=False, allow_infinity=False)
aggregates_st = st.floats(min_value=0.0, max_value=30.0, allow_nan=False, allow_infinity=False)
charge_variants_st = st.floats(min_value=0.0, max_value=50.0, allow_nan=False, allow_infinity=False)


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


def _classifier_with_models(
    hcp_value: float,
    aggregates_value: float,
    charge_variants_value: float,
) -> ImpurityClassifier:
    """Return an ImpurityClassifier pre-loaded with mock models."""
    clf = ImpurityClassifier.__new__(ImpurityClassifier)
    clf._hcp_model = _make_mock_model(hcp_value)
    clf._aggregates_model = _make_mock_model(aggregates_value)
    clf._charge_variants_model = _make_mock_model(charge_variants_value)
    clf._model_version = "1.0.0"
    clf._hcp_model_uri = "models:/ImpurityClassifier_HCP/Production"
    clf._aggregates_model_uri = "models:/ImpurityClassifier_Aggregates/Production"
    clf._charge_variants_model_uri = "models:/ImpurityClassifier_ChargeVariants/Production"
    clf._audit_logger = None
    return clf


@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(hcp=hcp_st, aggregates=aggregates_st, charge_variants=charge_variants_st)
def test_threshold_consistency(hcp: float, aggregates: float, charge_variants: float):
    """Classification must be 'accept' iff all impurities are below thresholds."""
    clf = _classifier_with_models(hcp, aggregates, charge_variants)
    features = _make_features_df()

    result = clf.classify(features)

    expected_accept = hcp < 100.0 and aggregates < 5.0 and charge_variants < 10.0
    actual_classification = result["classification"]

    if expected_accept:
        assert actual_classification == "accept", (
            f"Expected 'accept' for HCP={hcp}, agg={aggregates}, cv={charge_variants} "
            f"but got '{actual_classification}'"
        )
    else:
        assert actual_classification == "reject", (
            f"Expected 'reject' for HCP={hcp}, agg={aggregates}, cv={charge_variants} "
            f"but got '{actual_classification}'"
        )


@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(hcp=hcp_st, aggregates=aggregates_st, charge_variants=charge_variants_st)
def test_confidence_in_valid_range(hcp: float, aggregates: float, charge_variants: float):
    """Confidence score must always be in [0.0, 1.0]."""
    clf = _classifier_with_models(hcp, aggregates, charge_variants)
    features = _make_features_df()

    result = clf.classify(features)
    confidence = result["confidence"]

    assert 0.0 <= confidence <= 1.0, (
        f"Confidence {confidence} is outside [0.0, 1.0] "
        f"for HCP={hcp}, agg={aggregates}, cv={charge_variants}"
    )
