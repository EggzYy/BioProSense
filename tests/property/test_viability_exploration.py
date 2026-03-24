"""PBT-exploration: Viability parameter presence in synthetic time-series output.

Generates random batch parameters and asserts that ``"viability"`` is present
in ``TimeSeriesGenerator.generate_batch_timeseries()`` output with correct
length and values in [0.0, 100.0].  Also verifies that
``compute_quality_outcomes`` produces Final Titer, Peak VCD, and Viability
metadata (the fields shown in the Batches section of the app).

Run on UNFIXED code to confirm failure.

**Validates: Property 1 — Bug Condition (viability parameter present in
synthetic output)**
"""

from __future__ import annotations

import numpy as np
import pytest
from hypothesis import given, settings, strategies as st

from src.modules.bioprocess.synthetic.timeseries import (
    PARAMETER_SPECS,
    TimeSeriesGenerator,
)
from src.modules.bioprocess.synthetic.generator import compute_quality_outcomes

# ---------------------------------------------------------------------------
# Strategies
# ---------------------------------------------------------------------------

duration_st = st.integers(min_value=1, max_value=30)
frequency_st = st.sampled_from([0.0167, 0.05, 0.1])
quality_st = st.sampled_from(["high", "normal", "low"])
seed_st = st.integers(min_value=0, max_value=2**31 - 1)
product_st = st.sampled_from(["mAb-A", "mAb-B", "mAb-C"])


def _generate(seed: int, duration: int, freq: float, quality: str, product: str = "mAb-A"):
    gen = TimeSeriesGenerator(np.random.RandomState(seed))
    return gen.generate_batch_timeseries(duration, freq, product, quality)


# ---------------------------------------------------------------------------
# Exploration: Viability key present in timeseries output
# ---------------------------------------------------------------------------


@pytest.mark.property
class TestViabilityPresenceExploration:
    """Exploration test — confirms the bug on unfixed code.

    On unfixed code ``"viability"`` is absent from the output dict, so these
    assertions will fail, surfacing a counterexample that proves the bug.
    """

    @settings(max_examples=50, deadline=None)
    @given(
        seed=seed_st,
        duration=duration_st,
        freq=frequency_st,
        quality=quality_st,
        product=product_st,
    )
    def test_viability_key_exists(self, seed, duration, freq, quality, product):
        """``generate_batch_timeseries()`` must include a ``viability`` key."""
        result = _generate(seed, duration, freq, quality, product)
        assert "viability" in result, (
            "Missing 'viability' key in timeseries output — "
            f"keys present: {sorted(result.keys())}"
        )

    @settings(max_examples=50, deadline=None)
    @given(
        seed=seed_st,
        duration=duration_st,
        freq=frequency_st,
        quality=quality_st,
        product=product_st,
    )
    def test_viability_correct_length(self, seed, duration, freq, quality, product):
        """Viability array length must match other parameter arrays."""
        result = _generate(seed, duration, freq, quality, product)
        assert "viability" in result, "viability key missing"
        expected_len = len(result["timestamps"])
        actual_len = len(result["viability"])
        assert actual_len == expected_len, (
            f"viability length {actual_len} != timestamps length {expected_len}"
        )

    @settings(max_examples=50, deadline=None)
    @given(
        seed=seed_st,
        duration=duration_st,
        freq=frequency_st,
        quality=quality_st,
        product=product_st,
    )
    def test_viability_values_in_range(self, seed, duration, freq, quality, product):
        """All viability values must be in [0.0, 100.0]."""
        result = _generate(seed, duration, freq, quality, product)
        assert "viability" in result, "viability key missing"
        arr = result["viability"]
        assert arr.min() >= 0.0, f"viability min {arr.min():.4f} < 0.0"
        assert arr.max() <= 100.0, f"viability max {arr.max():.4f} > 100.0"

    @settings(max_examples=50, deadline=None)
    @given(
        seed=seed_st,
        duration=duration_st,
        freq=frequency_st,
        quality=quality_st,
        product=product_st,
    )
    def test_viability_no_nan(self, seed, duration, freq, quality, product):
        """Viability array must contain no NaN values."""
        result = _generate(seed, duration, freq, quality, product)
        assert "viability" in result, "viability key missing"
        assert not np.any(np.isnan(result["viability"])), "viability contains NaN"

    @settings(max_examples=50, deadline=None)
    @given(
        seed=seed_st,
        duration=duration_st,
        freq=frequency_st,
        quality=quality_st,
        product=product_st,
    )
    def test_viability_in_parameter_specs(self, seed, duration, freq, quality, product):
        """``PARAMETER_SPECS`` must include a viability entry for noise/clamping."""
        assert "viability" in PARAMETER_SPECS, (
            "viability missing from PARAMETER_SPECS — noise and clamping will not apply"
        )
        spec = PARAMETER_SPECS["viability"]
        assert spec.min_value == 0.0
        assert spec.max_value == 100.0


# ---------------------------------------------------------------------------
# Exploration: Quality-outcome metadata includes Viability, Titer, Peak VCD
# ---------------------------------------------------------------------------


@pytest.mark.property
class TestQualityOutcomeMetadataExploration:
    """Verify ``compute_quality_outcomes`` produces the metadata fields shown
    in the Batches section of the app: Final Titer, Peak VCD (via VCD array),
    and Viability (``final_viability``).
    """

    @settings(max_examples=50, deadline=None)
    @given(
        seed=seed_st,
        duration=duration_st,
        freq=frequency_st,
        quality=quality_st,
        product=product_st,
    )
    def test_quality_outcomes_contain_required_metadata(
        self, seed, duration, freq, quality, product,
    ):
        """Quality outcomes must include final_titer and final_viability."""
        rng = np.random.RandomState(seed)
        gen = TimeSeriesGenerator(rng)
        ts = gen.generate_batch_timeseries(duration, freq, product, quality)

        outcomes = compute_quality_outcomes(ts, rng)

        assert "final_titer" in outcomes, "Missing final_titer in quality outcomes"
        assert "final_viability" in outcomes, "Missing final_viability in quality outcomes"

        # Final titer should be non-negative
        assert outcomes["final_titer"] >= 0.0, (
            f"final_titer {outcomes['final_titer']} is negative"
        )
        # Final viability should be in a plausible range
        assert 0.0 <= outcomes["final_viability"] <= 100.0, (
            f"final_viability {outcomes['final_viability']} out of [0, 100]"
        )

    @settings(max_examples=50, deadline=None)
    @given(
        seed=seed_st,
        duration=duration_st,
        freq=frequency_st,
        quality=quality_st,
        product=product_st,
    )
    def test_peak_vcd_derivable_from_timeseries(
        self, seed, duration, freq, quality, product,
    ):
        """VCD array must be present so Peak VCD can be derived for the UI."""
        result = _generate(seed, duration, freq, quality, product)
        assert "VCD" in result, "VCD key missing — cannot derive Peak VCD"
        peak_vcd = float(np.nanmax(result["VCD"]))
        assert peak_vcd > 0.0, f"Peak VCD {peak_vcd} should be positive"
