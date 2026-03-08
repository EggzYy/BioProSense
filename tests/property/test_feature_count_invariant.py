"""Property 1: Feature Count Invariant.

For any valid up_to_day in [1, 14] and parameter list, verify:
  - feature count == num_parameters × 7 × up_to_day
  - all feature names follow ``{param}_{stat}_day{N}`` pattern

Validates: Requirements 1.1, 1.2
"""

from __future__ import annotations

import re

import pytest
from hypothesis import given, settings, HealthCheck
from hypothesis import strategies as st

STAT_NAMES = {"mean", "std", "slope", "auc", "cv", "range", "delta"}
FEATURE_RE = re.compile(r"^(.+)_(mean|std|slope|auc|cv|range|delta)_day(\d+)$")

ALL_PARAMS = ["pH", "DO", "temperature", "glucose", "lactate", "VCD", "titer", "viability"]


@pytest.mark.asyncio
@settings(max_examples=20, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(
    up_to_day=st.integers(min_value=1, max_value=14),
    param_subset=st.lists(st.sampled_from(ALL_PARAMS), min_size=1, max_size=8, unique=True),
)
async def test_feature_count_equals_params_times_7_times_day(
    feature_engineer_factory,
    up_to_day: int,
    param_subset: list[str],
):
    fe, _batch, _params = feature_engineer_factory(
        up_to_day=up_to_day, params=param_subset,
    )

    fv = await fe.engineer_features("ABC-1234-001", up_to_day, param_subset)

    expected_count = len(param_subset) * 7 * up_to_day
    assert len(fv.features) == expected_count, (
        f"Expected {expected_count} features, got {len(fv.features)}"
    )
    assert len(fv.feature_names) == expected_count


@pytest.mark.asyncio
@settings(max_examples=20, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(
    up_to_day=st.integers(min_value=1, max_value=14),
    param_subset=st.lists(st.sampled_from(ALL_PARAMS), min_size=1, max_size=8, unique=True),
)
async def test_feature_names_follow_pattern(
    feature_engineer_factory,
    up_to_day: int,
    param_subset: list[str],
):
    fe, _batch, _params = feature_engineer_factory(
        up_to_day=up_to_day, params=param_subset,
    )

    fv = await fe.engineer_features("ABC-1234-001", up_to_day, param_subset)

    for name in fv.feature_names:
        m = FEATURE_RE.match(name)
        assert m is not None, f"Feature name '{name}' does not match pattern"
        param, stat, day_str = m.groups()
        assert param in param_subset, f"Unexpected param '{param}'"
        assert stat in STAT_NAMES, f"Unexpected stat '{stat}'"
        assert 1 <= int(day_str) <= up_to_day, f"Day {day_str} out of range"
