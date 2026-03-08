"""Property 2: Feature Finiteness.

For any valid input, verify all computed feature values are finite
(not NaN, not inf, not -inf).

Validates: Requirements 1.3, 7.3
"""

from __future__ import annotations

import math

import pytest
from hypothesis import given, settings, HealthCheck
from hypothesis import strategies as st

ALL_PARAMS = ["pH", "DO", "temperature", "glucose", "lactate", "VCD", "titer", "viability"]


@pytest.mark.asyncio
@settings(max_examples=20, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(
    up_to_day=st.integers(min_value=1, max_value=14),
    param_subset=st.lists(st.sampled_from(ALL_PARAMS), min_size=1, max_size=8, unique=True),
)
async def test_all_feature_values_are_finite(
    feature_engineer_factory,
    up_to_day: int,
    param_subset: list[str],
):
    fe, _batch, _params = feature_engineer_factory(
        up_to_day=up_to_day, params=param_subset,
    )

    fv = await fe.engineer_features("ABC-1234-001", up_to_day, param_subset)

    for name, value in fv.features.items():
        assert math.isfinite(value), (
            f"Feature '{name}' has non-finite value {value}"
        )
