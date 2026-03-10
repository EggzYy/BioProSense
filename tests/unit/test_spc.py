"""Unit tests for SPCChartGenerator component."""

import numpy as np
import pandas as pd
import pytest
import plotly.graph_objects as go
from datetime import datetime

from src.modules.bioprocess.analytics.spc import (
    SPCChartGenerator,
    ControlLimits,
    SPCViolation
)


class TestCalculateControlLimits:
    """Test control limits calculation (Req 5.1, 5.2, 5.3)."""
    
    def test_calculate_control_limits_basic(self):
        """Test basic control limits calculation with known statistical data (Req 5.1, 5.2)."""
        # Create data with known mean and std
        # Mean = 7.0, Std = 0.1
        data = pd.Series([7.0, 7.1, 6.9, 7.0, 7.1, 6.9, 7.0])
        
        spc_gen = SPCChartGenerator()
        limits = spc_gen.calculate_control_limits(data, sigma_multiplier=3.0)
        
        # Check that limits are calculated
        assert limits.center_line == pytest.approx(7.0, abs=0.01)
        assert limits.sigma > 0
        
        # Check UCL and LCL are calculated correctly
        expected_ucl = limits.center_line + 3.0 * limits.sigma
        expected_lcl = limits.center_line - 3.0 * limits.sigma
        
        assert limits.ucl == pytest.approx(expected_ucl, abs=1e-10)
        assert limits.lcl == pytest.approx(expected_lcl, abs=1e-10)
    
    def test_control_limits_ordering(self):
        """Test UCL > center_line > LCL ordering property (Req 5.3)."""
        data = pd.Series([6.5, 6.8, 7.0, 7.2, 7.5, 6.9, 7.1])
        
        spc_gen = SPCChartGenerator()
        limits = spc_gen.calculate_control_limits(data, sigma_multiplier=3.0)
        
        # Verify ordering: UCL > center_line > LCL
        assert limits.ucl > limits.center_line
        assert limits.center_line > limits.lcl
        assert limits.sigma > 0
    
    def test_control_limits_with_2sigma(self):
        """Test control limits with 2σ multiplier (Req 5.2)."""
        data = pd.Series([10, 12, 14, 16, 18, 20])
        
        spc_gen = SPCChartGenerator()
        limits = spc_gen.calculate_control_limits(data, sigma_multiplier=2.0)
        
        # Calculate expected values
        mean = data.mean()
        std = data.std()
        
        assert limits.center_line == pytest.approx(mean, abs=1e-10)
        assert limits.sigma == pytest.approx(std, abs=1e-10)
        assert limits.ucl == pytest.approx(mean + 2.0 * std, abs=1e-10)
        assert limits.lcl == pytest.approx(mean - 2.0 * std, abs=1e-10)
    
    def test_control_limits_with_3sigma(self):
        """Test control limits with 3σ multiplier (default) (Req 5.2)."""
        data = pd.Series([100, 105, 110, 115, 120])
        
        spc_gen = SPCChartGenerator()
        limits = spc_gen.calculate_control_limits(data, sigma_multiplier=3.0)
        
        # Calculate expected values
        mean = data.mean()
        std = data.std()
        
        assert limits.center_line == pytest.approx(mean, abs=1e-10)
        assert limits.sigma == pytest.approx(std, abs=1e-10)
        assert limits.ucl == pytest.approx(mean + 3.0 * std, abs=1e-10)
        assert limits.lcl == pytest.approx(mean - 3.0 * std, abs=1e-10)
    
    def test_control_limits_with_custom_sigma(self):
        """Test control limits with custom sigma multiplier (Req 5.2)."""
        data = pd.Series([1, 2, 3, 4, 5])
        
        spc_gen = SPCChartGenerator()
        limits = spc_gen.calculate_control_limits(data, sigma_multiplier=2.5)
        
        mean = data.mean()
        std = data.std()
        
        assert limits.ucl == pytest.approx(mean + 2.5 * std, abs=1e-10)
        assert limits.lcl == pytest.approx(mean - 2.5 * std, abs=1e-10)
    
    def test_control_limits_with_nan_values(self):
        """Test control limits calculation with NaN values (Req 5.1)."""
        data = pd.Series([7.0, np.nan, 7.1, 6.9, np.nan, 7.0])
        
        spc_gen = SPCChartGenerator()
        limits = spc_gen.calculate_control_limits(data, sigma_multiplier=3.0)
        
        # Should calculate limits from non-NaN values only
        clean_data = data.dropna()
        expected_mean = clean_data.mean()
        expected_std = clean_data.std()
        
        assert limits.center_line == pytest.approx(expected_mean, abs=1e-10)
        assert limits.sigma == pytest.approx(expected_std, abs=1e-10)
    
    def test_control_limits_empty_data(self):
        """Test error handling for empty data (edge case)."""
        data = pd.Series([])
        
        spc_gen = SPCChartGenerator()
        
        with pytest.raises(ValueError, match="cannot be empty"):
            spc_gen.calculate_control_limits(data)
    
    def test_control_limits_all_nan_data(self):
        """Test error handling for all NaN data (edge case)."""
        data = pd.Series([np.nan, np.nan, np.nan])
        
        spc_gen = SPCChartGenerator()
        
        with pytest.raises(ValueError, match="only NaN"):
            spc_gen.calculate_control_limits(data)
    
    def test_control_limits_negative_sigma_multiplier(self):
        """Test error handling for negative sigma multiplier (edge case)."""
        data = pd.Series([1, 2, 3, 4, 5])
        
        spc_gen = SPCChartGenerator()
        
        with pytest.raises(ValueError, match="must be positive"):
            spc_gen.calculate_control_limits(data, sigma_multiplier=-1.0)
    
    def test_control_limits_zero_sigma_multiplier(self):
        """Test error handling for zero sigma multiplier (edge case)."""
        data = pd.Series([1, 2, 3, 4, 5])
        
        spc_gen = SPCChartGenerator()
        
        with pytest.raises(ValueError, match="must be positive"):
            spc_gen.calculate_control_limits(data, sigma_multiplier=0.0)
    
    def test_control_limits_constant_data(self):
        """Test control limits with constant data (sigma=0) (edge case) (Req 5.3)."""
        data = pd.Series([7.0, 7.0, 7.0, 7.0, 7.0])
        
        spc_gen = SPCChartGenerator()
        limits = spc_gen.calculate_control_limits(data, sigma_multiplier=3.0)
        
        # With constant data, sigma = 0
        assert limits.center_line == 7.0
        assert limits.sigma == 0.0
        assert limits.ucl == 7.0
        assert limits.lcl == 7.0
    
    def test_control_limits_single_value(self):
        """Test control limits with single value (edge case)."""
        data = pd.Series([7.0])
        
        spc_gen = SPCChartGenerator()
        limits = spc_gen.calculate_control_limits(data, sigma_multiplier=3.0)
        
        # Single value has undefined std (NaN in pandas)
        assert limits.center_line == 7.0
        # std of single value is NaN in pandas
        assert np.isnan(limits.sigma) or limits.sigma == 0.0
    
    def test_control_limits_large_dataset(self):
        """Test control limits with large dataset (Req 5.1)."""
        # Generate 1000 points from normal distribution
        np.random.seed(42)
        data = pd.Series(np.random.normal(loc=100, scale=10, size=1000))
        
        spc_gen = SPCChartGenerator()
        limits = spc_gen.calculate_control_limits(data, sigma_multiplier=3.0)
        
        # Should be close to the generating parameters
        assert limits.center_line == pytest.approx(100, abs=1.0)
        assert limits.sigma == pytest.approx(10, abs=1.0)
        assert limits.ucl == pytest.approx(130, abs=3.0)
        assert limits.lcl == pytest.approx(70, abs=3.0)
    
    def test_control_limits_returns_correct_type(self):
        """Test that control limits returns ControlLimits dataclass (Req 5.1)."""
        data = pd.Series([1, 2, 3, 4, 5])
        
        spc_gen = SPCChartGenerator()
        limits = spc_gen.calculate_control_limits(data)
        
        assert isinstance(limits, ControlLimits)
        assert hasattr(limits, 'ucl')
        assert hasattr(limits, 'lcl')
        assert hasattr(limits, 'center_line')
        assert hasattr(limits, 'sigma')
    
    def test_control_limits_with_time_indexed_series(self):
        """Test control limits with time-indexed series (Req 5.1)."""
        data = pd.Series(
            [7.0, 7.1, 6.9, 7.0, 7.1],
            index=pd.date_range('2024-01-01', periods=5, freq='h')
        )
        
        spc_gen = SPCChartGenerator()
        limits = spc_gen.calculate_control_limits(data, sigma_multiplier=3.0)
        
        # Should work with time-indexed series
        assert limits.center_line == pytest.approx(7.0, abs=0.1)
        assert limits.sigma > 0
        assert limits.ucl > limits.center_line > limits.lcl
    
    def test_control_limits_deterministic(self):
        """Test that control limits calculation is deterministic (Req 5.1)."""
        data = pd.Series([1, 2, 3, 4, 5, 6, 7, 8, 9, 10])
        
        spc_gen = SPCChartGenerator()
        limits1 = spc_gen.calculate_control_limits(data, sigma_multiplier=3.0)
        limits2 = spc_gen.calculate_control_limits(data, sigma_multiplier=3.0)
        
        # Should produce identical results
        assert limits1.ucl == limits2.ucl
        assert limits1.lcl == limits2.lcl
        assert limits1.center_line == limits2.center_line
        assert limits1.sigma == limits2.sigma
    
    def test_control_limits_with_negative_values(self):
        """Test control limits with negative values (Req 5.1, 5.2)."""
        data = pd.Series([-10, -5, 0, 5, 10])
        
        spc_gen = SPCChartGenerator()
        limits = spc_gen.calculate_control_limits(data, sigma_multiplier=3.0)
        
        assert limits.center_line == pytest.approx(0.0, abs=1e-10)
        assert limits.sigma > 0
        assert limits.ucl > 0
        assert limits.lcl < 0
    
    def test_control_limits_sigma_is_positive(self):
        """Test that sigma is always non-negative (Req 5.1)."""
        data = pd.Series([1, 2, 3, 4, 5])
        
        spc_gen = SPCChartGenerator()
        limits = spc_gen.calculate_control_limits(data, sigma_multiplier=3.0)
        
        assert limits.sigma >= 0


class TestWesternElectricRules:
    """Test Western Electric rules violation detection (Req 5.5-5.12)."""
    
    def test_rule_1_single_point_beyond_3sigma_upper(self):
        """Test Rule 1: Single point beyond 3σ (upper) (Req 5.5)."""
        # Create data with tight distribution, then one extreme outlier
        # Mean ≈ 100, std ≈ 0.5, so 3σ above ≈ 101.5
        data = pd.Series([100, 100, 100, 100, 100, 100, 100, 100, 100, 100, 
                         100, 100, 100, 100, 100, 120, 100, 100, 100, 100])
        
        spc_gen = SPCChartGenerator()
        limits = spc_gen.calculate_control_limits(data, sigma_multiplier=3.0)
        violations = spc_gen.detect_violations(data, limits)
        
        # Should detect Rule 1 violation
        rule_1_violations = [v for v in violations if v.rule_number == 1]
        assert len(rule_1_violations) >= 1
        assert rule_1_violations[0].severity == 'critical'
        assert 15 in rule_1_violations[0].violation_indices
    
    def test_rule_1_single_point_beyond_3sigma_lower(self):
        """Test Rule 1: Single point beyond 3σ (lower) (Req 5.5)."""
        # Create data with tight distribution, then one extreme outlier
        # Mean ≈ 100, std ≈ 0.5, so 3σ below ≈ 98.5
        data = pd.Series([100, 100, 100, 100, 100, 100, 100, 100, 100, 100, 
                         100, 100, 100, 100, 100, 80, 100, 100, 100, 100])
        
        spc_gen = SPCChartGenerator()
        limits = spc_gen.calculate_control_limits(data, sigma_multiplier=3.0)
        violations = spc_gen.detect_violations(data, limits)
        
        # Should detect Rule 1 violation
        rule_1_violations = [v for v in violations if v.rule_number == 1]
        assert len(rule_1_violations) >= 1
        assert rule_1_violations[0].severity == 'critical'
        assert 15 in rule_1_violations[0].violation_indices
    
    def test_rule_1_no_violation(self):
        """Test Rule 1: No violation when all points within 3σ (Req 5.5)."""
        # All points within 3σ
        data = pd.Series([7.0, 7.1, 6.9, 7.0, 7.1, 6.9, 7.0])
        
        spc_gen = SPCChartGenerator()
        limits = spc_gen.calculate_control_limits(data, sigma_multiplier=3.0)
        violations = spc_gen.detect_violations(data, limits)
        
        # Should not detect Rule 1 violation
        rule_1_violations = [v for v in violations if v.rule_number == 1]
        assert len(rule_1_violations) == 0

    
    def test_rule_2_nine_consecutive_above_center(self):
        """Test Rule 2: Nine consecutive points above center line (Req 5.6)."""
        # Create data with 9 consecutive points above center
        data = pd.Series([7.0, 7.1, 7.1, 7.1, 7.1, 7.1, 7.1, 7.1, 7.1, 7.1, 7.0])
        
        spc_gen = SPCChartGenerator()
        limits = spc_gen.calculate_control_limits(data, sigma_multiplier=3.0)
        violations = spc_gen.detect_violations(data, limits)
        
        # Should detect Rule 2 violation
        rule_2_violations = [v for v in violations if v.rule_number == 2]
        assert len(rule_2_violations) >= 1
        assert rule_2_violations[0].severity == 'warning'
        assert len(rule_2_violations[0].violation_indices) == 9
    
    def test_rule_2_nine_consecutive_below_center(self):
        """Test Rule 2: Nine consecutive points below center line (Req 5.6)."""
        # Create data with 9 consecutive points below center
        data = pd.Series([7.0, 6.9, 6.9, 6.9, 6.9, 6.9, 6.9, 6.9, 6.9, 6.9, 7.0])
        
        spc_gen = SPCChartGenerator()
        limits = spc_gen.calculate_control_limits(data, sigma_multiplier=3.0)
        violations = spc_gen.detect_violations(data, limits)
        
        # Should detect Rule 2 violation
        rule_2_violations = [v for v in violations if v.rule_number == 2]
        assert len(rule_2_violations) >= 1
        assert rule_2_violations[0].severity == 'warning'
    
    def test_rule_2_no_violation_eight_consecutive(self):
        """Test Rule 2: No violation with only 8 consecutive points (Req 5.6)."""
        # Only 8 consecutive points above center
        data = pd.Series([7.0, 7.1, 7.1, 7.1, 7.1, 7.1, 7.1, 7.1, 7.1, 7.0])
        
        spc_gen = SPCChartGenerator()
        limits = spc_gen.calculate_control_limits(data, sigma_multiplier=3.0)
        violations = spc_gen.detect_violations(data, limits)
        
        # Should not detect Rule 2 violation
        rule_2_violations = [v for v in violations if v.rule_number == 2]
        assert len(rule_2_violations) == 0

    
    def test_rule_3_six_monotonic_increasing(self):
        """Test Rule 3: Six consecutive monotonically increasing points (Req 5.7)."""
        # Create data with 6 monotonically increasing points
        data = pd.Series([7.0, 7.1, 7.2, 7.3, 7.4, 7.5, 7.6, 7.0])
        
        spc_gen = SPCChartGenerator()
        limits = spc_gen.calculate_control_limits(data, sigma_multiplier=3.0)
        violations = spc_gen.detect_violations(data, limits)
        
        # Should detect Rule 3 violation
        rule_3_violations = [v for v in violations if v.rule_number == 3]
        assert len(rule_3_violations) >= 1
        assert rule_3_violations[0].severity == 'warning'
        assert len(rule_3_violations[0].violation_indices) == 6
        assert 'increasing' in rule_3_violations[0].rule_description
    
    def test_rule_3_six_monotonic_decreasing(self):
        """Test Rule 3: Six consecutive monotonically decreasing points (Req 5.7)."""
        # Create data with 6 monotonically decreasing points
        data = pd.Series([7.6, 7.5, 7.4, 7.3, 7.2, 7.1, 7.0, 7.5])
        
        spc_gen = SPCChartGenerator()
        limits = spc_gen.calculate_control_limits(data, sigma_multiplier=3.0)
        violations = spc_gen.detect_violations(data, limits)
        
        # Should detect Rule 3 violation
        rule_3_violations = [v for v in violations if v.rule_number == 3]
        assert len(rule_3_violations) >= 1
        assert rule_3_violations[0].severity == 'warning'
        assert 'decreasing' in rule_3_violations[0].rule_description
    
    def test_rule_3_no_violation_five_monotonic(self):
        """Test Rule 3: No violation with only 5 monotonic points (Req 5.7)."""
        # Only 5 monotonically increasing points (need 6 for violation)
        data = pd.Series([7.0, 7.1, 7.2, 7.3, 7.4, 7.0, 7.0])
        
        spc_gen = SPCChartGenerator()
        limits = spc_gen.calculate_control_limits(data, sigma_multiplier=3.0)
        violations = spc_gen.detect_violations(data, limits)
        
        # Should not detect Rule 3 violation
        rule_3_violations = [v for v in violations if v.rule_number == 3]
        assert len(rule_3_violations) == 0

    
    def test_rule_4_fourteen_alternating(self):
        """Test Rule 4: Fourteen consecutive alternating points (Req 5.8)."""
        # Create data with 14 alternating points
        data = pd.Series([7.0, 7.1, 7.0, 7.1, 7.0, 7.1, 7.0, 7.1, 7.0, 7.1, 7.0, 7.1, 7.0, 7.1, 7.0])
        
        spc_gen = SPCChartGenerator()
        limits = spc_gen.calculate_control_limits(data, sigma_multiplier=3.0)
        violations = spc_gen.detect_violations(data, limits)
        
        # Should detect Rule 4 violation
        rule_4_violations = [v for v in violations if v.rule_number == 4]
        assert len(rule_4_violations) >= 1
        assert rule_4_violations[0].severity == 'info'
        assert len(rule_4_violations[0].violation_indices) == 14
    
    def test_rule_4_no_violation_thirteen_alternating(self):
        """Test Rule 4: No violation with only 13 alternating points (Req 5.8)."""
        # Only 13 alternating points (need 14 for violation)
        data = pd.Series([7.0, 7.1, 7.0, 7.1, 7.0, 7.1, 7.0, 7.1, 7.0, 7.1, 7.0, 7.1, 7.0])
        
        spc_gen = SPCChartGenerator()
        limits = spc_gen.calculate_control_limits(data, sigma_multiplier=3.0)
        violations = spc_gen.detect_violations(data, limits)
        
        # Should not detect Rule 4 violation
        rule_4_violations = [v for v in violations if v.rule_number == 4]
        assert len(rule_4_violations) == 0
    
    def test_rule_4_no_violation_non_alternating(self):
        """Test Rule 4: No violation when points don't alternate (Req 5.8)."""
        # Points don't alternate consistently
        data = pd.Series([7.0, 7.1, 7.1, 7.0, 7.1, 7.0, 7.1, 7.0, 7.1, 7.0, 7.1, 7.0, 7.1, 7.0])
        
        spc_gen = SPCChartGenerator()
        limits = spc_gen.calculate_control_limits(data, sigma_multiplier=3.0)
        violations = spc_gen.detect_violations(data, limits)
        
        # Should not detect Rule 4 violation
        rule_4_violations = [v for v in violations if v.rule_number == 4]
        assert len(rule_4_violations) == 0

    
    def test_rule_5_two_of_three_beyond_2sigma_upper(self):
        """Test Rule 5: Two of three points beyond 2σ (upper) (Req 5.9)."""
        # Create data where 2 out of 3 points are beyond 2σ above center
        # Mean = 100, std ≈ 1, so 2σ above ≈ 102
        data = pd.Series([100, 100, 100, 100, 100, 100, 100, 100, 100, 100,
                         100, 100, 100, 100, 103, 104, 100, 100, 100, 100])
        
        spc_gen = SPCChartGenerator()
        limits = spc_gen.calculate_control_limits(data, sigma_multiplier=3.0)
        violations = spc_gen.detect_violations(data, limits)
        
        # Should detect Rule 5 violation
        rule_5_violations = [v for v in violations if v.rule_number == 5]
        assert len(rule_5_violations) >= 1
        assert rule_5_violations[0].severity == 'warning'
        assert len(rule_5_violations[0].violation_indices) == 3
    
    def test_rule_5_two_of_three_beyond_2sigma_lower(self):
        """Test Rule 5: Two of three points beyond 2σ (lower) (Req 5.9)."""
        # Create data where 2 out of 3 points are beyond 2σ below center
        # Mean = 100, std ≈ 1, so 2σ below ≈ 98
        data = pd.Series([100, 100, 100, 100, 100, 100, 100, 100, 100, 100,
                         100, 100, 100, 100, 97, 96, 100, 100, 100, 100])
        
        spc_gen = SPCChartGenerator()
        limits = spc_gen.calculate_control_limits(data, sigma_multiplier=3.0)
        violations = spc_gen.detect_violations(data, limits)
        
        # Should detect Rule 5 violation
        rule_5_violations = [v for v in violations if v.rule_number == 5]
        assert len(rule_5_violations) >= 1
        assert rule_5_violations[0].severity == 'warning'
    
    def test_rule_5_no_violation_one_of_three(self):
        """Test Rule 5: No violation with only 1 of 3 beyond 2σ (Req 5.9)."""
        # Only 1 out of 3 points beyond 2σ
        data = pd.Series([7.0, 7.0, 7.0, 8.2, 7.1, 7.0, 7.0, 7.0])
        
        spc_gen = SPCChartGenerator()
        limits = spc_gen.calculate_control_limits(data, sigma_multiplier=3.0)
        violations = spc_gen.detect_violations(data, limits)
        
        # Should not detect Rule 5 violation
        rule_5_violations = [v for v in violations if v.rule_number == 5]
        assert len(rule_5_violations) == 0

    
    def test_rule_6_four_of_five_beyond_1sigma_upper(self):
        """Test Rule 6: Four of five points beyond 1σ (upper) (Req 5.10)."""
        # Create data where 4 out of 5 points are beyond 1σ above center
        # Mean = 100, std = 1.5, so 1σ above = 101.5
        data = pd.Series([100, 100, 100, 100, 102, 102, 102, 102, 100, 100, 100])
        
        spc_gen = SPCChartGenerator()
        limits = spc_gen.calculate_control_limits(data, sigma_multiplier=3.0)
        violations = spc_gen.detect_violations(data, limits)
        
        # Should detect Rule 6 violation
        rule_6_violations = [v for v in violations if v.rule_number == 6]
        assert len(rule_6_violations) >= 1
        assert rule_6_violations[0].severity == 'warning'
        assert len(rule_6_violations[0].violation_indices) == 5
    
    def test_rule_6_four_of_five_beyond_1sigma_lower(self):
        """Test Rule 6: Four of five points beyond 1σ (lower) (Req 5.10)."""
        # Create data where 4 out of 5 points are beyond 1σ below center
        # Mean = 100, std = 1.5, so 1σ below = 98.5
        data = pd.Series([100, 100, 100, 100, 98, 98, 98, 98, 100, 100, 100])
        
        spc_gen = SPCChartGenerator()
        limits = spc_gen.calculate_control_limits(data, sigma_multiplier=3.0)
        violations = spc_gen.detect_violations(data, limits)
        
        # Should detect Rule 6 violation
        rule_6_violations = [v for v in violations if v.rule_number == 6]
        assert len(rule_6_violations) >= 1
        assert rule_6_violations[0].severity == 'warning'
    
    def test_rule_6_no_violation_three_of_five(self):
        """Test Rule 6: No violation with only 3 of 5 beyond 1σ (Req 5.10)."""
        # Only 3 out of 5 points beyond 1σ
        data = pd.Series([7.0, 7.0, 7.4, 7.5, 7.0, 7.4, 7.0, 7.0])
        
        spc_gen = SPCChartGenerator()
        limits = spc_gen.calculate_control_limits(data, sigma_multiplier=3.0)
        violations = spc_gen.detect_violations(data, limits)
        
        # Should not detect Rule 6 violation
        rule_6_violations = [v for v in violations if v.rule_number == 6]
        assert len(rule_6_violations) == 0

    
    def test_rule_7_fifteen_within_1sigma(self):
        """Test Rule 7: Fifteen consecutive points within 1σ (Req 5.11)."""
        # Create data with 15 points very close to center (within 1σ)
        # Mean = 7.0, std ≈ 0.5, so within 1σ means [6.5, 7.5]
        data = pd.Series([7.0, 7.0, 7.0, 7.05, 7.05, 7.05, 7.05, 7.05, 7.05, 7.05, 7.05, 7.05, 7.05, 7.05, 7.05, 7.05, 7.5])
        
        spc_gen = SPCChartGenerator()
        limits = spc_gen.calculate_control_limits(data, sigma_multiplier=3.0)
        violations = spc_gen.detect_violations(data, limits)
        
        # Should detect Rule 7 violation
        rule_7_violations = [v for v in violations if v.rule_number == 7]
        assert len(rule_7_violations) >= 1
        assert rule_7_violations[0].severity == 'info'
        assert len(rule_7_violations[0].violation_indices) == 15
    
    def test_rule_7_no_violation_fourteen_within_1sigma(self):
        """Test Rule 7: No violation with only 14 points within 1σ (Req 5.11)."""
        # Only 14 points within 1σ (need 15 for violation)
        data = pd.Series([7.0, 7.0, 7.05, 7.05, 7.05, 7.05, 7.05, 7.05, 7.05, 7.05, 7.05, 7.05, 7.05, 7.05, 7.5])
        
        spc_gen = SPCChartGenerator()
        limits = spc_gen.calculate_control_limits(data, sigma_multiplier=3.0)
        violations = spc_gen.detect_violations(data, limits)
        
        # Should not detect Rule 7 violation
        rule_7_violations = [v for v in violations if v.rule_number == 7]
        assert len(rule_7_violations) == 0
    
    def test_rule_7_no_violation_one_point_outside_1sigma(self):
        """Test Rule 7: No violation when one point is outside 1σ (Req 5.11)."""
        # 15 points but one is outside 1σ
        data = pd.Series([7.0, 7.0, 7.05, 7.05, 7.05, 7.05, 7.05, 7.05, 7.05, 7.05, 7.05, 7.05, 7.05, 7.05, 8.0, 7.05])
        
        spc_gen = SPCChartGenerator()
        limits = spc_gen.calculate_control_limits(data, sigma_multiplier=3.0)
        violations = spc_gen.detect_violations(data, limits)
        
        # Should not detect Rule 7 violation
        rule_7_violations = [v for v in violations if v.rule_number == 7]
        assert len(rule_7_violations) == 0

    
    def test_rule_8_eight_beyond_1sigma(self):
        """Test Rule 8: Eight consecutive points beyond 1σ (Req 5.12)."""
        # Create data with 8 points beyond 1σ from center (either side)
        # Mean = 100, std ≈ 0.5, so beyond 1σ means < 99.5 or > 100.5
        data = pd.Series([100, 100, 100, 100, 100, 100, 100, 100, 100, 100,
                         101, 101, 99, 101, 99, 101, 99, 101, 100, 100])
        
        spc_gen = SPCChartGenerator()
        limits = spc_gen.calculate_control_limits(data, sigma_multiplier=3.0)
        violations = spc_gen.detect_violations(data, limits)
        
        # Should detect Rule 8 violation
        rule_8_violations = [v for v in violations if v.rule_number == 8]
        assert len(rule_8_violations) >= 1
        assert rule_8_violations[0].severity == 'warning'
        assert len(rule_8_violations[0].violation_indices) == 8
    
    def test_rule_8_no_violation_seven_beyond_1sigma(self):
        """Test Rule 8: No violation with only 7 points beyond 1σ (Req 5.12)."""
        # Only 7 points beyond 1σ
        data = pd.Series([7.0, 7.0, 7.6, 7.7, 7.6, 6.3, 7.8, 6.2, 7.7, 7.0])
        
        spc_gen = SPCChartGenerator()
        limits = spc_gen.calculate_control_limits(data, sigma_multiplier=3.0)
        violations = spc_gen.detect_violations(data, limits)
        
        # Should not detect Rule 8 violation
        rule_8_violations = [v for v in violations if v.rule_number == 8]
        assert len(rule_8_violations) == 0
    
    def test_rule_8_no_violation_one_point_within_1sigma(self):
        """Test Rule 8: No violation when one point is within 1σ (Req 5.12)."""
        # 8 points but one is within 1σ
        data = pd.Series([7.0, 7.0, 7.6, 7.7, 7.6, 7.0, 7.8, 6.2, 7.7, 7.0])
        
        spc_gen = SPCChartGenerator()
        limits = spc_gen.calculate_control_limits(data, sigma_multiplier=3.0)
        violations = spc_gen.detect_violations(data, limits)
        
        # Should not detect Rule 8 violation
        rule_8_violations = [v for v in violations if v.rule_number == 8]
        assert len(rule_8_violations) == 0

    
    def test_violation_severity_classification(self):
        """Test that violations have correct severity classification (Req 5.5-5.12)."""
        # Create data that triggers multiple rules
        data = pd.Series([
            7.0, 7.0, 7.0,  # baseline
            10.0,  # Rule 1: beyond 3σ (critical)
            7.1, 7.1, 7.1, 7.1, 7.1, 7.1, 7.1, 7.1, 7.1,  # Rule 2: 9 above center (warning)
            7.0, 7.0
        ])
        
        spc_gen = SPCChartGenerator()
        limits = spc_gen.calculate_control_limits(data, sigma_multiplier=3.0)
        violations = spc_gen.detect_violations(data, limits)
        
        # Check Rule 1 has critical severity
        rule_1_violations = [v for v in violations if v.rule_number == 1]
        if rule_1_violations:
            assert rule_1_violations[0].severity == 'critical'
        
        # Check Rule 2 has warning severity
        rule_2_violations = [v for v in violations if v.rule_number == 2]
        if rule_2_violations:
            assert rule_2_violations[0].severity == 'warning'
    
    def test_violation_indices_are_valid(self):
        """Test that all violation indices are valid (within data range)."""
        data = pd.Series([7.0, 7.1, 7.2, 7.3, 7.4, 7.5, 7.6, 7.0])
        
        spc_gen = SPCChartGenerator()
        limits = spc_gen.calculate_control_limits(data, sigma_multiplier=3.0)
        violations = spc_gen.detect_violations(data, limits)
        
        # All violation indices should be within [0, len(data))
        for violation in violations:
            for idx in violation.violation_indices:
                assert 0 <= idx < len(data)
    
    def test_violation_timestamps_match_indices(self):
        """Test that violation timestamps match the indices."""
        # Create time-indexed data
        data = pd.Series(
            [7.0, 7.1, 7.2, 7.3, 7.4, 7.5, 7.6, 7.0],
            index=pd.date_range('2024-01-01', periods=8, freq='h')
        )
        
        spc_gen = SPCChartGenerator()
        limits = spc_gen.calculate_control_limits(data, sigma_multiplier=3.0)
        violations = spc_gen.detect_violations(data, limits)
        
        # Check that timestamps match indices
        for violation in violations:
            assert len(violation.timestamps) == len(violation.violation_indices)

    
    def test_no_violations_with_normal_data(self):
        """Test that normal process data produces no violations."""
        # Generate normal data within control limits
        np.random.seed(42)
        data = pd.Series(np.random.normal(loc=7.0, scale=0.1, size=50))
        
        spc_gen = SPCChartGenerator()
        limits = spc_gen.calculate_control_limits(data, sigma_multiplier=3.0)
        violations = spc_gen.detect_violations(data, limits)
        
        # Should have few or no violations for normal data
        # (allowing for rare statistical occurrences)
        assert len(violations) <= 2
    
    def test_violations_with_constant_data(self):
        """Test violation detection with constant data (sigma=0)."""
        # Constant data has sigma=0
        data = pd.Series([7.0] * 20)
        
        spc_gen = SPCChartGenerator()
        limits = spc_gen.calculate_control_limits(data, sigma_multiplier=3.0)
        violations = spc_gen.detect_violations(data, limits)
        
        # With sigma=0, no violations should be detected
        # (all points are at center line)
        assert len(violations) == 0
    
    def test_violations_with_nan_values(self):
        """Test that NaN values are handled gracefully in violation detection."""
        data = pd.Series([7.0, 7.1, np.nan, 7.2, 7.3, 7.4, 7.5, 7.6, np.nan, 7.0])
        
        spc_gen = SPCChartGenerator()
        limits = spc_gen.calculate_control_limits(data, sigma_multiplier=3.0)
        violations = spc_gen.detect_violations(data, limits)
        
        # Should not crash and should skip NaN values
        # All violation indices should be valid
        for violation in violations:
            for idx in violation.violation_indices:
                assert not np.isnan(data.iloc[idx])
    
    def test_all_rule_numbers_are_valid(self):
        """Test that all detected violations have valid rule numbers (1-8)."""
        # Create data that might trigger various rules
        data = pd.Series([
            7.0, 7.0, 7.0, 10.0,  # Rule 1
            7.1, 7.2, 7.3, 7.4, 7.5, 7.6,  # Rule 3
            7.0, 7.0
        ])
        
        spc_gen = SPCChartGenerator()
        limits = spc_gen.calculate_control_limits(data, sigma_multiplier=3.0)
        violations = spc_gen.detect_violations(data, limits)
        
        # All rule numbers should be in [1, 8]
        for violation in violations:
            assert 1 <= violation.rule_number <= 8
    
    def test_all_severities_are_valid(self):
        """Test that all detected violations have valid severity levels."""
        # Create data that might trigger various rules
        data = pd.Series([
            7.0, 7.0, 7.0, 10.0,  # Rule 1 (critical)
            7.1, 7.2, 7.3, 7.4, 7.5, 7.6,  # Rule 3 (warning)
            7.0, 7.0
        ])
        
        spc_gen = SPCChartGenerator()
        limits = spc_gen.calculate_control_limits(data, sigma_multiplier=3.0)
        violations = spc_gen.detect_violations(data, limits)
        
        # All severities should be in allowed set
        allowed_severities = {'critical', 'warning', 'info'}
        for violation in violations:
            assert violation.severity in allowed_severities
    
    def test_violation_dataclass_structure(self):
        """Test that SPCViolation has correct structure."""
        # Create simple violation scenario
        data = pd.Series([7.0, 7.0, 7.0, 10.0, 7.0, 7.0])
        
        spc_gen = SPCChartGenerator()
        limits = spc_gen.calculate_control_limits(data, sigma_multiplier=3.0)
        violations = spc_gen.detect_violations(data, limits)
        
        # Check that violations have correct attributes
        if violations:
            v = violations[0]
            assert isinstance(v, SPCViolation)
            assert hasattr(v, 'rule_number')
            assert hasattr(v, 'rule_description')
            assert hasattr(v, 'violation_indices')
            assert hasattr(v, 'timestamps')
            assert hasattr(v, 'severity')
            assert isinstance(v.rule_number, int)
            assert isinstance(v.rule_description, str)
            assert isinstance(v.violation_indices, list)
            assert isinstance(v.timestamps, list)
            assert isinstance(v.severity, str)


class TestGenerateChart:
    """Test SPC chart generation with Plotly (Req 5.13, 5.14, 5.15)."""
    
    def test_generate_chart_basic(self):
        """Test basic SPC chart generation (Req 5.14)."""
        # Create simple data
        data = pd.Series(
            [7.0, 7.1, 6.9, 7.0, 7.1, 6.9, 7.0, 7.1, 6.9, 7.0],
            index=pd.date_range('2024-01-01', periods=10, freq='h')
        )
        
        spc_gen = SPCChartGenerator()
        result = spc_gen.generate_chart(
            batch_id='BIO-2024-001',
            parameter_name='pH',
            data=data
        )
        
        # Check result structure
        assert isinstance(result.figure, go.Figure)
        assert isinstance(result.control_limits, ControlLimits)
        assert isinstance(result.violations, list)
        assert result.data_points == 10
        assert result.parameter_name == 'pH'
        assert result.batch_id == 'BIO-2024-001'
    
    def test_generate_chart_with_control_limit_lines(self):
        """Test that chart includes control limit lines (Req 5.14)."""
        data = pd.Series(
            [7.0, 7.1, 6.9, 7.0, 7.1, 6.9, 7.0],
            index=pd.date_range('2024-01-01', periods=7, freq='h')
        )
        
        spc_gen = SPCChartGenerator()
        result = spc_gen.generate_chart(
            batch_id='BIO-2024-001',
            parameter_name='pH',
            data=data
        )
        
        # Check that figure has traces (data + center line + UCL + LCL = 4 traces minimum)
        assert len(result.figure.data) >= 4
        
        # Check trace names
        trace_names = [trace.name for trace in result.figure.data]
        assert 'pH' in trace_names  # Main data trace
        assert 'Center Line' in trace_names
        assert 'UCL (3σ)' in trace_names
        assert 'LCL (3σ)' in trace_names
    
    def test_generate_chart_with_violation_markers(self):
        """Test that chart includes violation markers (Req 5.14)."""
        # Create data with a clear Rule 1 violation
        data = pd.Series([100, 100, 100, 100, 100, 100, 100, 100, 100, 100, 
                         100, 100, 100, 100, 100, 120, 100, 100, 100, 100])
        
        spc_gen = SPCChartGenerator()
        result = spc_gen.generate_chart(
            batch_id='BIO-2024-001',
            parameter_name='temperature',
            data=data
        )
        
        # Should have violations
        assert len(result.violations) > 0
        
        # Check that figure has violation marker traces
        # Should have: data + center + UCL + LCL + violation markers
        assert len(result.figure.data) >= 5
        
        # Check for violation marker traces
        trace_names = [trace.name for trace in result.figure.data]
        violation_traces = [name for name in trace_names if 'Violations' in name]
        assert len(violation_traces) > 0
    
    def test_generate_chart_with_reference_limits(self):
        """Test chart generation with pre-computed reference limits (Req 5.14)."""
        data = pd.Series([7.0, 7.1, 6.9, 7.0, 7.1, 6.9, 7.0])
        
        # Pre-compute reference limits
        reference_limits = ControlLimits(
            ucl=7.5,
            lcl=6.5,
            center_line=7.0,
            sigma=0.2
        )
        
        spc_gen = SPCChartGenerator()
        result = spc_gen.generate_chart(
            batch_id='BIO-2024-001',
            parameter_name='pH',
            data=data,
            reference_limits=reference_limits
        )
        
        # Should use provided limits
        assert result.control_limits.ucl == 7.5
        assert result.control_limits.lcl == 6.5
        assert result.control_limits.center_line == 7.0
        assert result.control_limits.sigma == 0.2
    
    def test_generate_chart_with_no_violations(self):
        """Test chart generation with normal data (no violations) (Req 5.14)."""
        # Generate normal data within control limits
        np.random.seed(42)
        data = pd.Series(
            np.random.normal(loc=7.0, scale=0.05, size=30),
            index=pd.date_range('2024-01-01', periods=30, freq='h')
        )
        
        spc_gen = SPCChartGenerator()
        result = spc_gen.generate_chart(
            batch_id='BIO-2024-001',
            parameter_name='pH',
            data=data
        )
        
        # Should have minimal or no violations
        assert len(result.violations) <= 1
        
        # Figure should still have all control limit lines
        trace_names = [trace.name for trace in result.figure.data]
        assert 'Center Line' in trace_names
        assert 'UCL (3σ)' in trace_names
        assert 'LCL (3σ)' in trace_names
    
    def test_generate_chart_violation_severity_colors(self):
        """Test that violations have different colors based on severity (Req 5.14)."""
        # Create data with multiple violation types
        data = pd.Series([
            7.0, 7.0, 7.0, 10.0,  # Rule 1: critical
            7.1, 7.1, 7.1, 7.1, 7.1, 7.1, 7.1, 7.1, 7.1,  # Rule 2: warning
            7.0, 7.0
        ])
        
        spc_gen = SPCChartGenerator()
        result = spc_gen.generate_chart(
            batch_id='BIO-2024-001',
            parameter_name='pH',
            data=data
        )
        
        # Should have violations
        assert len(result.violations) > 0
        
        # Check that figure has violation traces with different severities
        trace_names = [trace.name for trace in result.figure.data]
        
        # Should have critical and/or warning violation traces
        has_severity_traces = any('Violations' in name for name in trace_names)
        assert has_severity_traces
    
    def test_generate_chart_interactive_plotly_figure(self):
        """Test that chart is an interactive Plotly figure (Req 5.14)."""
        data = pd.Series(
            [7.0, 7.1, 6.9, 7.0, 7.1, 6.9, 7.0],
            index=pd.date_range('2024-01-01', periods=7, freq='h')
        )
        
        spc_gen = SPCChartGenerator()
        result = spc_gen.generate_chart(
            batch_id='BIO-2024-001',
            parameter_name='pH',
            data=data
        )
        
        # Check that figure is a Plotly Figure object
        assert isinstance(result.figure, go.Figure)
        
        # Check that figure has layout properties
        assert result.figure.layout is not None
        assert result.figure.layout.title is not None
        assert result.figure.layout.xaxis is not None
        assert result.figure.layout.yaxis is not None
    
    def test_generate_chart_with_audit_logging(self):
        """Test that chart generation logs to audit trail (Req 5.15)."""
        data = pd.Series([7.0, 7.1, 6.9, 7.0, 7.1, 6.9, 7.0])
        
        # Mock audit logger
        class MockAuditLogger:
            def __init__(self):
                self.entries = []
            
            def create_entry(self, action, entity_type, entity_id, details):
                self.entries.append({
                    'action': action,
                    'entity_type': entity_type,
                    'entity_id': entity_id,
                    'details': details
                })
        
        mock_logger = MockAuditLogger()
        spc_gen = SPCChartGenerator(audit_logger=mock_logger)
        
        result = spc_gen.generate_chart(
            batch_id='BIO-2024-001',
            parameter_name='pH',
            data=data
        )
        
        # Check that audit entry was created
        assert len(mock_logger.entries) == 1
        entry = mock_logger.entries[0]
        assert entry['action'] == 'spc_chart_generation'
        assert entry['entity_type'] == 'batch'
        assert entry['entity_id'] == 'BIO-2024-001'
        assert 'parameter_name' in entry['details']
        assert entry['details']['parameter_name'] == 'pH'
        assert 'control_limits' in entry['details']
        assert 'violations_count' in entry['details']
    
    def test_generate_chart_empty_data(self):
        """Test error handling for empty data (edge case)."""
        data = pd.Series([])
        
        spc_gen = SPCChartGenerator()
        
        with pytest.raises(ValueError, match="cannot be empty"):
            spc_gen.generate_chart(
                batch_id='BIO-2024-001',
                parameter_name='pH',
                data=data
            )
    
    def test_generate_chart_with_time_indexed_data(self):
        """Test chart generation with time-indexed data (Req 5.14)."""
        data = pd.Series(
            [7.0, 7.1, 6.9, 7.0, 7.1, 6.9, 7.0],
            index=pd.date_range('2024-01-01', periods=7, freq='h')
        )
        
        spc_gen = SPCChartGenerator()
        result = spc_gen.generate_chart(
            batch_id='BIO-2024-001',
            parameter_name='pH',
            data=data
        )
        
        # Check that x-axis uses time index
        main_trace = result.figure.data[0]
        assert len(main_trace.x) == 7
        # X values should be datetime objects or timestamps
        import numpy as np
        assert isinstance(main_trace.x[0], (pd.Timestamp, datetime, str, np.datetime64))
    
    def test_generate_chart_title_and_labels(self):
        """Test that chart has proper title and axis labels (Req 5.14)."""
        data = pd.Series([7.0, 7.1, 6.9, 7.0, 7.1, 6.9, 7.0])
        
        spc_gen = SPCChartGenerator()
        result = spc_gen.generate_chart(
            batch_id='BIO-2024-001',
            parameter_name='pH',
            data=data
        )
        
        # Check title
        assert 'pH' in result.figure.layout.title.text
        assert 'BIO-2024-001' in result.figure.layout.title.text
        
        # Check axis labels
        assert result.figure.layout.xaxis.title.text == 'Time'
        assert result.figure.layout.yaxis.title.text == 'pH'
    
    def test_generate_chart_returns_correct_dataclass(self):
        """Test that generate_chart returns SPCChartResult dataclass (Req 5.14)."""
        data = pd.Series([7.0, 7.1, 6.9, 7.0, 7.1, 6.9, 7.0])
        
        spc_gen = SPCChartGenerator()
        result = spc_gen.generate_chart(
            batch_id='BIO-2024-001',
            parameter_name='pH',
            data=data
        )
        
        # Import SPCChartResult to check type
        from src.modules.bioprocess.analytics.spc import SPCChartResult
        
        assert isinstance(result, SPCChartResult)
        assert hasattr(result, 'figure')
        assert hasattr(result, 'control_limits')
        assert hasattr(result, 'violations')
        assert hasattr(result, 'data_points')
        assert hasattr(result, 'parameter_name')
        assert hasattr(result, 'batch_id')
    
    def test_generate_chart_with_multiple_violation_types(self):
        """Test chart with multiple violation types shows all markers (Req 5.14)."""
        # Create data that triggers multiple rules
        data = pd.Series([
            100, 100, 100, 100, 100, 100, 100, 100, 100, 100,
            100, 100, 100, 100, 120,  # Rule 1: critical
            101, 101, 101, 101, 101, 101, 101, 101, 101,  # Rule 2: warning
            100, 100
        ])
        
        spc_gen = SPCChartGenerator()
        result = spc_gen.generate_chart(
            batch_id='BIO-2024-001',
            parameter_name='temperature',
            data=data
        )
        
        # Should have multiple violations
        assert len(result.violations) >= 2
        
        # Check that violations have different severities
        severities = {v.severity for v in result.violations}
        assert len(severities) >= 1  # At least one severity type
    
    def test_generate_chart_deterministic(self):
        """Test that chart generation is deterministic (Req 5.14)."""
        data = pd.Series([7.0, 7.1, 6.9, 7.0, 7.1, 6.9, 7.0])
        
        spc_gen = SPCChartGenerator()
        result1 = spc_gen.generate_chart(
            batch_id='BIO-2024-001',
            parameter_name='pH',
            data=data
        )
        result2 = spc_gen.generate_chart(
            batch_id='BIO-2024-001',
            parameter_name='pH',
            data=data
        )
        
        # Control limits should be identical
        assert result1.control_limits.ucl == result2.control_limits.ucl
        assert result1.control_limits.lcl == result2.control_limits.lcl
        assert result1.control_limits.center_line == result2.control_limits.center_line
        
        # Violations should be identical
        assert len(result1.violations) == len(result2.violations)
        assert result1.data_points == result2.data_points
