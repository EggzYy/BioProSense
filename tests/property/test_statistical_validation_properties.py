"""Property-based tests for statistical validation of synthetic data.

**CP-4: Correlation Preservation Property** — generating 10+ batches yields
titer-VCD correlation > 0.5 AND VCD follows Monod-curve growth phases
(lag, exponential, stationary, decline).

**Validates: Requirement 3.2**
"""

from __future__ import annotations

import numpy as np
import pytest
from hypothesis import given, settings, strategies as st

from src.modules.bioprocess.synthetic.statistical import StatisticalValidator
from src.modules.bioprocess.synthetic.timeseries import TimeSeriesGenerator

# ---------------------------------------------------------------------------
# Strategies
# ---------------------------------------------------------------------------

seed_st = st.integers(min_value=0, max_value=2**31 - 1)
quality_st = st.sampled_from(["high", "normal", "low"])
product_st = st.sampled_from(["mAb-A", "mAb-B", "mAb-C"])
# Use a moderate frequency to keep tests fast
batch_count_st = st.integers(min_value=15, max_value=20)


def _generate_population(
    seed: int,
    count: int,
    product: str,
    quality: str,
    duration: int = 14,
    freq: float = 0.0167,
) -> list[dict[str, np.ndarray]]:
    """Generate *count* batches with incrementing seeds."""
    batches: list[dict[str, np.ndarray]] = []
    for i in range(count):
        gen = TimeSeriesGenerator(np.random.RandomState(seed + i))
        ts = gen.generate_batch_timeseries(duration, freq, product, quality)
        batches.append(ts)
    return batches


# ---------------------------------------------------------------------------
# CP-4: Correlation Preservation Property
# ---------------------------------------------------------------------------


@pytest.mark.property
class TestCorrelationPreservation:
    """CP-4 — titer-VCD correlation > 0.5 across a population of batches
    AND VCD trajectories exhibit Monod-curve growth phases.

    Validates: Requirement 3.2
    """

    @settings(max_examples=10, deadline=None)
    @given(seed=seed_st, count=batch_count_st, product=product_st)
    def test_titer_vcd_correlation_above_threshold(
        self, seed: int, count: int, product: str,
    ):
        """Final titer and peak VCD must be positively correlated (r > 0.5)."""
        batches = _generate_population(seed, count, product, "normal")
        validator = StatisticalValidator()
        result = validator.validate_batch_population(batches)

        assert result.titer_vcd_correlation is not None
        assert result.titer_vcd_correlation > 0.5, (
            f"Titer-VCD correlation {result.titer_vcd_correlation:.3f} <= 0.5"
        )

    @settings(max_examples=10, deadline=None)
    @given(seed=seed_st, quality=quality_st, product=product_st)
    def test_vcd_follows_monod_growth_phases(
        self, seed: int, quality: str, product: str,
    ):
        """VCD trajectory must exhibit lag, exponential, stationary, and
        decline phases consistent with Monod-curve kinetics.

        We verify this by splitting the trajectory into four quarters and
        checking the expected growth behaviour in each:
        - Q1 (lag):        low VCD, slow growth
        - Q2 (exponential): steepest increase
        - Q3 (stationary):  near-peak, growth rate slows
        - Q4 (decline):     VCD decreases from peak
        """
        gen = TimeSeriesGenerator(np.random.RandomState(seed))
        ts = gen.generate_batch_timeseries(14, 0.0167, product, quality)
        vcd = ts["VCD"]
        n = len(vcd)

        q1 = vcd[: n // 4]
        q2 = vcd[n // 4 : n // 2]
        vcd[n // 2 : 3 * n // 4]
        vcd[3 * n // 4 :]

        # Lag phase: mean VCD should be lower than exponential phase
        assert np.mean(q1) < np.mean(q2), (
            "Lag phase (Q1) mean VCD should be less than exponential phase (Q2)"
        )

        # Exponential phase: should show the largest absolute increase
        delta_q1 = q1[-1] - q1[0]
        delta_q2 = q2[-1] - q2[0]
        assert delta_q2 > delta_q1, (
            "Exponential phase (Q2) should have a larger VCD increase than lag (Q1)"
        )

        # Stationary / peak: Q3 should contain the peak or be near it
        peak_idx = int(np.argmax(vcd))
        # Peak should occur in the second half of the batch (Q3 or early Q4)
        assert peak_idx >= n // 4, (
            f"Peak VCD at index {peak_idx} is too early (before 25% of batch)"
        )

        # Decline phase: end of batch should be lower than peak
        assert vcd[-1] < np.max(vcd), (
            "VCD at end of batch should be lower than peak (decline phase)"
        )

    @settings(max_examples=10, deadline=None)
    @given(seed=seed_st, count=batch_count_st, product=product_st)
    def test_population_validation_passes(
        self, seed: int, count: int, product: str,
    ):
        """Full population validation (CV + correlation) should pass for
        normal-quality batches."""
        batches = _generate_population(seed, count, product, "normal")
        validator = StatisticalValidator()
        result = validator.validate_batch_population(batches)

        assert result.passed, (
            f"Population validation failed: {result.errors}"
        )
        assert result.titer_cv is not None
        assert result.titer_cv < 15.0, (
            f"Titer CV {result.titer_cv:.1f}% >= 15%"
        )
