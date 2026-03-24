"""Property-based tests for synthetic time-series generation.

**CP-1: Parameter Range Invariant** — all generated values fall within valid ranges.
**CP-2: Temporal Consistency** — timestamps are monotonically increasing with no duplicates.
**CP-3: Completeness** — all required parameters are present in generated data.

**Validates: Requirements 2.1-2.8, 2.10, 2.11**
"""

from __future__ import annotations

import numpy as np
import pytest
from hypothesis import given, settings, strategies as st

from src.modules.bioprocess.synthetic.timeseries import (
    PARAMETER_SPECS,
    REQUIRED_PARAMETERS,
    TimeSeriesGenerator,
)

# ---------------------------------------------------------------------------
# Strategies
# ---------------------------------------------------------------------------

duration_st = st.integers(min_value=1, max_value=30)
# Keep frequency low enough that tests finish quickly (max ~8640 pts/day)
frequency_st = st.sampled_from([0.0167, 0.05, 0.1])
product_st = st.sampled_from(["mAb-A", "mAb-B", "mAb-C"])
quality_st = st.sampled_from(["high", "normal", "low"])
seed_st = st.integers(min_value=0, max_value=2**31 - 1)


def _generate(seed: int, duration: int, freq: float, product: str, quality: str):
    gen = TimeSeriesGenerator(np.random.RandomState(seed))
    return gen.generate_batch_timeseries(duration, freq, product, quality)


# ---------------------------------------------------------------------------
# CP-1: Parameter Range Invariant
# ---------------------------------------------------------------------------


@pytest.mark.property
class TestParameterRangeInvariant:
    """CP-1 — every generated value falls within the declared valid range.

    Validates: Requirements 2.2-2.8
    """

    @settings(max_examples=30, deadline=None)
    @given(
        seed=seed_st,
        duration=duration_st,
        freq=frequency_st,
        product=product_st,
        quality=quality_st,
    )
    def test_all_values_within_spec_ranges(
        self, seed, duration, freq, product, quality,
    ):
        result = _generate(seed, duration, freq, product, quality)

        for param_name, spec in PARAMETER_SPECS.items():
            arr = result[param_name]
            assert arr.min() >= spec.min_value, (
                f"{param_name} min {arr.min():.4f} < {spec.min_value}"
            )
            assert arr.max() <= spec.max_value, (
                f"{param_name} max {arr.max():.4f} > {spec.max_value}"
            )


# ---------------------------------------------------------------------------
# CP-2: Temporal Consistency Property
# ---------------------------------------------------------------------------


@pytest.mark.property
class TestTemporalConsistency:
    """CP-2 — timestamps are monotonically increasing with no duplicates.

    Validates: Requirement 2.10
    """

    @settings(max_examples=30, deadline=None)
    @given(
        seed=seed_st,
        duration=duration_st,
        freq=frequency_st,
        product=product_st,
        quality=quality_st,
    )
    def test_timestamps_monotonically_increasing(
        self, seed, duration, freq, product, quality,
    ):
        result = _generate(seed, duration, freq, product, quality)
        ts = result["timestamps"]

        diffs = np.diff(ts)
        assert np.all(diffs > 0), "Timestamps must be strictly increasing"

    @settings(max_examples=30, deadline=None)
    @given(
        seed=seed_st,
        duration=duration_st,
        freq=frequency_st,
        product=product_st,
        quality=quality_st,
    )
    def test_no_duplicate_timestamps(
        self, seed, duration, freq, product, quality,
    ):
        result = _generate(seed, duration, freq, product, quality)
        ts = result["timestamps"]

        assert len(ts) == len(np.unique(ts)), "Timestamps must have no duplicates"


# ---------------------------------------------------------------------------
# CP-3: Completeness Property
# ---------------------------------------------------------------------------


@pytest.mark.property
class TestCompleteness:
    """CP-3 — all required parameters are present with correct length.

    Validates: Requirements 2.1, 2.11
    """

    @settings(max_examples=30, deadline=None)
    @given(
        seed=seed_st,
        duration=duration_st,
        freq=frequency_st,
        product=product_st,
        quality=quality_st,
    )
    def test_all_required_parameters_present(
        self, seed, duration, freq, product, quality,
    ):
        result = _generate(seed, duration, freq, product, quality)

        for param in REQUIRED_PARAMETERS:
            assert param in result, f"Missing required parameter: {param}"

    @settings(max_examples=30, deadline=None)
    @given(
        seed=seed_st,
        duration=duration_st,
        freq=frequency_st,
        product=product_st,
        quality=quality_st,
    )
    def test_all_arrays_same_length_as_timestamps(
        self, seed, duration, freq, product, quality,
    ):
        result = _generate(seed, duration, freq, product, quality)
        n = len(result["timestamps"])

        for param in REQUIRED_PARAMETERS:
            assert len(result[param]) == n, (
                f"{param} length {len(result[param])} != timestamps length {n}"
            )

    @settings(max_examples=30, deadline=None)
    @given(
        seed=seed_st,
        duration=duration_st,
        freq=frequency_st,
        product=product_st,
        quality=quality_st,
    )
    def test_no_nan_values(
        self, seed, duration, freq, product, quality,
    ):
        result = _generate(seed, duration, freq, product, quality)

        for param in REQUIRED_PARAMETERS:
            assert not np.any(np.isnan(result[param])), (
                f"{param} contains NaN values"
            )
