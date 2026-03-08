"""Property 14: Outlier Input Rejection.

For any feature value that is NaN, infinity, or exceeds 5σ from the
training distribution, the system rejects the input before inference.

Validates: Requirement 12.1
"""

from __future__ import annotations

import math

import pandas as pd
import pytest
from hypothesis import given, settings, assume
from hypothesis import strategies as st

from src.modules.bioprocess.models.utils.input_validator import (
    InputValidator,
    OutlierInputError,
    TrainingDistributionStats,
)


# ------------------------------------------------------------------
# Shared fixtures
# ------------------------------------------------------------------

FEATURE_NAMES = ["pH_mean_day1", "DO_mean_day1", "temperature_mean_day1"]

# Training distribution: mean=10, std=2 for all features
TRAINING_STATS = TrainingDistributionStats(
    means={f: 10.0 for f in FEATURE_NAMES},
    stds={f: 2.0 for f in FEATURE_NAMES},
)


def _make_validator(stats: TrainingDistributionStats | None = TRAINING_STATS) -> InputValidator:
    return InputValidator(training_stats=stats)


# ------------------------------------------------------------------
# Property: NaN values are always rejected
# ------------------------------------------------------------------

@given(
    feature_name=st.sampled_from(FEATURE_NAMES),
    other_val=st.floats(min_value=-100, max_value=100, allow_nan=False, allow_infinity=False),
)
@settings(max_examples=100, deadline=None)
def test_nan_always_rejected(feature_name: str, other_val: float):
    """Any feature dict containing a NaN value must be rejected."""
    validator = _make_validator()
    features = {f: other_val for f in FEATURE_NAMES}
    features[feature_name] = float("nan")

    with pytest.raises(OutlierInputError) as exc_info:
        validator.validate_dict(features)

    assert any("NaN" in v for v in exc_info.value.violations)


# ------------------------------------------------------------------
# Property: Infinity values are always rejected
# ------------------------------------------------------------------

@given(
    feature_name=st.sampled_from(FEATURE_NAMES),
    inf_sign=st.sampled_from([float("inf"), float("-inf")]),
    other_val=st.floats(min_value=-100, max_value=100, allow_nan=False, allow_infinity=False),
)
@settings(max_examples=100, deadline=None)
def test_infinity_always_rejected(feature_name: str, inf_sign: float, other_val: float):
    """Any feature dict containing ±inf must be rejected."""
    validator = _make_validator()
    features = {f: other_val for f in FEATURE_NAMES}
    features[feature_name] = inf_sign

    with pytest.raises(OutlierInputError) as exc_info:
        validator.validate_dict(features)

    assert any("infinity" in v for v in exc_info.value.violations)


# ------------------------------------------------------------------
# Property: Values beyond 5σ are rejected
# ------------------------------------------------------------------

@given(
    feature_name=st.sampled_from(FEATURE_NAMES),
    # Generate z-scores strictly above 5 (the threshold)
    z_score=st.floats(min_value=5.01, max_value=100.0, allow_nan=False, allow_infinity=False),
    sign=st.sampled_from([1.0, -1.0]),
)
@settings(max_examples=200, deadline=None)
def test_beyond_5_sigma_rejected(feature_name: str, z_score: float, sign: float):
    """Values exceeding 5σ from training mean must be rejected."""
    validator = _make_validator()
    mean = TRAINING_STATS.means[feature_name]
    std = TRAINING_STATS.stds[feature_name]
    outlier_value = mean + sign * z_score * std

    features = {f: mean for f in FEATURE_NAMES}  # all normal
    features[feature_name] = outlier_value

    with pytest.raises(OutlierInputError) as exc_info:
        validator.validate_dict(features)

    assert any("5" in v and "σ" in v or "5.0" in v for v in exc_info.value.violations)


# ------------------------------------------------------------------
# Property: Values within 5σ are accepted
# ------------------------------------------------------------------

@given(
    values=st.fixed_dictionaries(
        {f: st.floats(min_value=-9.99, max_value=29.99, allow_nan=False, allow_infinity=False)
         for f in FEATURE_NAMES}
    ),
)
@settings(max_examples=200, deadline=None)
def test_within_5_sigma_accepted(values: dict[str, float]):
    """Values within 5σ of training mean must be accepted."""
    validator = _make_validator()

    # Ensure all values are within 5σ
    for f in FEATURE_NAMES:
        mean = TRAINING_STATS.means[f]
        std = TRAINING_STATS.stds[f]
        z = abs(values[f] - mean) / std if std > 0 else 0
        assume(z <= 5.0)

    # Should not raise
    validator.validate_dict(values)


# ------------------------------------------------------------------
# Property: DataFrame validation matches dict validation
# ------------------------------------------------------------------

@given(
    feature_name=st.sampled_from(FEATURE_NAMES),
    bad_value=st.sampled_from([float("nan"), float("inf"), float("-inf")]),
)
@settings(max_examples=50, deadline=None)
def test_dataframe_validation_rejects_same_as_dict(feature_name: str, bad_value: float):
    """DataFrame-based validate() rejects the same bad values as validate_dict()."""
    validator = _make_validator()
    features = {f: 10.0 for f in FEATURE_NAMES}
    features[feature_name] = bad_value

    df = pd.DataFrame([features])

    with pytest.raises(OutlierInputError):
        validator.validate(df)

    with pytest.raises(OutlierInputError):
        validator.validate_dict(features)


# ------------------------------------------------------------------
# Property: Without training stats, only NaN/inf are rejected
# ------------------------------------------------------------------

@given(
    value=st.floats(min_value=-1e10, max_value=1e10, allow_nan=False, allow_infinity=False),
)
@settings(max_examples=100, deadline=None)
def test_no_stats_accepts_any_finite_value(value: float):
    """Without training stats, any finite value should be accepted."""
    validator = _make_validator(stats=None)
    features = {f: value for f in FEATURE_NAMES}

    # Should not raise
    validator.validate_dict(features)
