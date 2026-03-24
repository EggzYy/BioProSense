"""Property 12: Input Validation Consistency.

For any string, FeatureEngineer accepts batch_id iff it matches
``[A-Z]{3}-\\d{4}-\\d{3}``, and accepts up_to_day iff it is an integer
in [1, 14].

Validates: Requirements 7.1, 7.2
"""

from __future__ import annotations

import re

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from src.modules.bioprocess.models.feature_engineering import FeatureEngineer

BATCH_ID_RE = re.compile(r"^[A-Z][A-Z0-9_-]{2,}(-[A-Za-z0-9_]+)+$")


# ------------------------------------------------------------------
# batch_id validation
# ------------------------------------------------------------------

@given(batch_id=st.text(min_size=0, max_size=30))
@settings(max_examples=200, deadline=None)
def test_batch_id_accepted_iff_matches_pattern(batch_id: str):
    should_accept = bool(BATCH_ID_RE.match(batch_id))

    if should_accept:
        # Should NOT raise
        FeatureEngineer._validate_inputs(batch_id, 7)
    else:
        with pytest.raises(ValueError, match="batch_id"):
            FeatureEngineer._validate_inputs(batch_id, 7)


# Generate strings that definitely match the pattern
valid_batch_id = st.from_regex(r"[A-Z]{3}-\d{4}-\d{3}", fullmatch=True)


@given(batch_id=valid_batch_id)
@settings(max_examples=50, deadline=None)
def test_valid_batch_ids_always_accepted(batch_id: str):
    FeatureEngineer._validate_inputs(batch_id, 1)  # should not raise


# ------------------------------------------------------------------
# up_to_day validation
# ------------------------------------------------------------------

@given(day=st.integers(min_value=-100, max_value=100))
@settings(max_examples=200, deadline=None)
def test_up_to_day_accepted_iff_in_range(day: int):
    should_accept = 1 <= day <= 14

    if should_accept:
        FeatureEngineer._validate_inputs("ABC-1234-001", day)
    else:
        with pytest.raises(ValueError, match="up_to_day"):
            FeatureEngineer._validate_inputs("ABC-1234-001", day)


@given(day=st.integers(min_value=1, max_value=14))
@settings(max_examples=14, deadline=None)
def test_valid_days_always_accepted(day: int):
    FeatureEngineer._validate_inputs("ABC-1234-001", day)  # should not raise


# ------------------------------------------------------------------
# Non-integer up_to_day
# ------------------------------------------------------------------

@given(day=st.floats(allow_nan=True, allow_infinity=True))
@settings(max_examples=50, deadline=None)
def test_float_up_to_day_rejected(day: float):
    with pytest.raises(ValueError, match="up_to_day"):
        FeatureEngineer._validate_inputs("ABC-1234-001", day)  # type: ignore[arg-type]
