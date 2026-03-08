"""Unit tests for predictive model utility functions.

Tests rolling statistics, slope, AUC, CV, delta, and PSI calculations.

Requirements: 1.1, 6.2, 6.3
"""

import math

import numpy as np
import pytest

from src.modules.bioprocess.models.utils.feature_utils import (
    auc_trapezoidal,
    coefficient_of_variation,
    delta,
    rolling_statistics,
    slope,
)
from src.modules.bioprocess.models.utils.metrics import calculate_psi


# ---------------------------------------------------------------------------
# Rolling statistics (Req 1.1)
# ---------------------------------------------------------------------------

class TestRollingStatistics:
    def test_single_value(self):
        stats = rolling_statistics([5.0])
        assert stats["mean"] == 5.0
        assert stats["std"] == 0.0
        assert stats["min"] == 5.0
        assert stats["max"] == 5.0
        assert stats["range"] == 0.0

    def test_known_values(self):
        values = [2.0, 4.0, 6.0, 8.0, 10.0]
        stats = rolling_statistics(values)
        assert stats["mean"] == pytest.approx(6.0)
        assert stats["std"] == pytest.approx(np.std(values, ddof=0))
        assert stats["min"] == 2.0
        assert stats["max"] == 10.0
        assert stats["range"] == 8.0

    def test_empty_raises(self):
        with pytest.raises(ValueError, match="empty"):
            rolling_statistics([])

    def test_negative_values(self):
        stats = rolling_statistics([-3.0, -1.0, 1.0, 3.0])
        assert stats["mean"] == pytest.approx(0.0)
        assert stats["range"] == 6.0


# ---------------------------------------------------------------------------
# Slope — linear regression (Req 1.1)
# ---------------------------------------------------------------------------

class TestSlope:
    def test_perfect_linear_positive(self):
        """y = 2x → slope should be 2.0."""
        times = [0.0, 1.0, 2.0, 3.0, 4.0]
        values = [0.0, 2.0, 4.0, 6.0, 8.0]
        assert slope(times, values) == pytest.approx(2.0)

    def test_perfect_linear_negative(self):
        """y = -3x + 10 → slope should be -3.0."""
        times = [0.0, 1.0, 2.0, 3.0]
        values = [10.0, 7.0, 4.0, 1.0]
        assert slope(times, values) == pytest.approx(-3.0)

    def test_constant_values(self):
        """Flat line → slope should be 0."""
        times = [0.0, 1.0, 2.0]
        values = [5.0, 5.0, 5.0]
        assert slope(times, values) == pytest.approx(0.0)

    def test_single_point_returns_zero(self):
        assert slope([1.0], [5.0]) == 0.0

    def test_with_numpy_datetime(self):
        """Slope should work with datetime64 arrays."""
        times = np.array(
            ["2024-01-01", "2024-01-02", "2024-01-03"], dtype="datetime64"
        )
        # 1 unit per 86400 seconds
        values = [0.0, 86400.0, 172800.0]
        assert slope(times, values) == pytest.approx(1.0, rel=1e-6)


# ---------------------------------------------------------------------------
# AUC — trapezoidal integration (Req 1.1)
# ---------------------------------------------------------------------------

class TestAUCTrapezoidal:
    def test_rectangle(self):
        """Constant value 5 over interval [0, 4] → area = 20."""
        times = [0.0, 1.0, 2.0, 3.0, 4.0]
        values = [5.0, 5.0, 5.0, 5.0, 5.0]
        assert auc_trapezoidal(times, values) == pytest.approx(20.0)

    def test_triangle(self):
        """Triangle from (0,0) to (4,8) → area = 0.5 * 4 * 8 = 16."""
        times = [0.0, 4.0]
        values = [0.0, 8.0]
        assert auc_trapezoidal(times, values) == pytest.approx(16.0)

    def test_trapezoid(self):
        """Trapezoid: bases 2 and 6, height 4 → area = 0.5*(2+6)*4 = 16."""
        times = [0.0, 4.0]
        values = [2.0, 6.0]
        assert auc_trapezoidal(times, values) == pytest.approx(16.0)

    def test_single_point_returns_zero(self):
        assert auc_trapezoidal([1.0], [5.0]) == 0.0

    def test_empty_returns_zero(self):
        assert auc_trapezoidal([], []) == 0.0


# ---------------------------------------------------------------------------
# Coefficient of variation (Req 1.1)
# ---------------------------------------------------------------------------

class TestCoefficientOfVariation:
    def test_known_cv(self):
        """Values [10, 10, 10] → CV = 0%."""
        assert coefficient_of_variation([10.0, 10.0, 10.0]) == pytest.approx(0.0)

    def test_nonzero_cv(self):
        values = [10.0, 20.0, 30.0]
        expected_cv = float(np.std(values, ddof=0) / np.mean(values) * 100)
        assert coefficient_of_variation(values) == pytest.approx(expected_cv)

    def test_zero_mean_returns_zero(self):
        assert coefficient_of_variation([0.0, 0.0]) == 0.0

    def test_empty_returns_zero(self):
        assert coefficient_of_variation([]) == 0.0


# ---------------------------------------------------------------------------
# Delta (Req 1.1)
# ---------------------------------------------------------------------------

class TestDelta:
    def test_positive_delta(self):
        assert delta(10.0, 7.0) == pytest.approx(3.0)

    def test_negative_delta(self):
        assert delta(5.0, 8.0) == pytest.approx(-3.0)

    def test_zero_delta(self):
        assert delta(4.0, 4.0) == pytest.approx(0.0)


# ---------------------------------------------------------------------------
# PSI calculation (Req 6.2, 6.3)
# ---------------------------------------------------------------------------

class TestPSI:
    def test_identical_distributions_psi_zero(self):
        """Same distribution → PSI ≈ 0."""
        rng = np.random.default_rng(42)
        data = rng.normal(0, 1, 1000)
        psi = calculate_psi(data, data)
        assert psi == pytest.approx(0.0, abs=1e-4)

    def test_shifted_distribution_psi_positive(self):
        """Shifted distribution → PSI > 0."""
        rng = np.random.default_rng(42)
        expected = rng.normal(0, 1, 1000)
        actual = rng.normal(2, 1, 1000)  # shifted mean
        psi = calculate_psi(expected, actual)
        assert psi > 0.0

    def test_significantly_shifted_psi_above_threshold(self):
        """Large shift → PSI ≥ 0.2 (significant drift)."""
        rng = np.random.default_rng(42)
        expected = rng.normal(0, 1, 1000)
        actual = rng.normal(5, 1, 1000)  # large shift
        psi = calculate_psi(expected, actual)
        assert psi >= 0.2

    def test_psi_non_negative(self):
        """PSI should always be non-negative."""
        rng = np.random.default_rng(42)
        expected = rng.normal(0, 1, 500)
        actual = rng.normal(0.5, 1.5, 500)
        psi = calculate_psi(expected, actual)
        assert psi >= 0.0

    def test_empty_arrays_return_zero(self):
        assert calculate_psi([], []) == 0.0
        assert calculate_psi([1.0, 2.0], []) == 0.0
        assert calculate_psi([], [1.0, 2.0]) == 0.0
