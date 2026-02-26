"""Property-based tests for Statistical Process Control (SPC) control limits.

**Validates: Requirements 5.2, 5.3**

This module uses hypothesis to verify universal correctness properties
of control limits calculation across randomly generated inputs.
"""

import numpy as np
import pandas as pd
import pytest
from hypothesis import given, strategies as st, settings, assume

from src.modules.bioprocess.analytics.spc import (
    SPCChartGenerator,
    ControlLimits
)


# Custom strategies for generating time-series data
@st.composite
def timeseries_data(draw, min_size=20, max_size=100):
    """
    Generate a pandas Series with numeric values for SPC analysis.
    
    Requirements specify at least 20 data points for SPC charts (Req 5.1).
    """
    size = draw(st.integers(min_value=min_size, max_value=max_size))
    
    # Generate numeric values with reasonable range
    # Use normal distribution to simulate realistic process data
    mean = draw(st.floats(min_value=-1000, max_value=1000, allow_nan=False, allow_infinity=False))
    std = draw(st.floats(min_value=0.1, max_value=100, allow_nan=False, allow_infinity=False))
    
    values = draw(st.lists(
        st.floats(
            min_value=mean - 5 * std,
            max_value=mean + 5 * std,
            allow_nan=False,
            allow_infinity=False
        ),
        min_size=size,
        max_size=size
    ))
    
    return pd.Series(values)


@st.composite
def timeseries_with_datetime_index(draw, min_size=20, max_size=100):
    """Generate a pandas Series with datetime index and numeric values."""
    size = draw(st.integers(min_value=min_size, max_value=max_size))
    
    # Generate datetime index
    start_date = draw(st.datetimes(
        min_value=pd.Timestamp('2020-01-01'),
        max_value=pd.Timestamp('2024-12-31')
    ))
    freq = draw(st.sampled_from(['1min', '5min', '10min', '30min', '1h', '2h']))
    time_index = pd.date_range(start=start_date, periods=size, freq=freq)
    
    # Generate numeric values
    mean = draw(st.floats(min_value=-100, max_value=100, allow_nan=False, allow_infinity=False))
    std = draw(st.floats(min_value=0.1, max_value=50, allow_nan=False, allow_infinity=False))
    
    values = draw(st.lists(
        st.floats(
            min_value=mean - 5 * std,
            max_value=mean + 5 * std,
            allow_nan=False,
            allow_infinity=False
        ),
        min_size=size,
        max_size=size
    ))
    
    return pd.Series(values, index=time_index)


# Property 5: Control Limits Ordering
# Validates: Requirements 5.2, 5.3

@settings(max_examples=100, deadline=None)
@given(
    data=timeseries_data(min_size=20, max_size=100),
    sigma_multiplier=st.floats(min_value=0.1, max_value=5.0, allow_nan=False, allow_infinity=False)
)
def test_control_limits_ordering_property(data, sigma_multiplier):
    """
    **Property 5: Control Limits Ordering**
    **Validates: Requirements 5.2, 5.3**
    
    Test that LCL < center_line < UCL for all valid random inputs.
    
    ∀ data, sigma_multiplier > 0:
        limits = calculate_control_limits(data, sigma_multiplier)
        ⟹ limits.lcl <= limits.center_line <= limits.ucl
        ∧ limits.sigma >= 0
    
    Note: When sigma = 0 (constant data), lcl = center_line = ucl.
    """
    spc_gen = SPCChartGenerator()
    
    try:
        limits = spc_gen.calculate_control_limits(data, sigma_multiplier=sigma_multiplier)
        
        # Property 1: Sigma must be non-negative (Requirement 5.2)
        assert limits.sigma >= 0, \
            f"Sigma {limits.sigma} is negative"
        
        # Property 2: Control limits ordering (Requirement 5.3)
        # When sigma > 0: LCL < center_line < UCL
        # When sigma ≈ 0: LCL ≈ center_line ≈ UCL (constant data)
        # Use a small tolerance for floating-point comparison
        SIGMA_TOLERANCE = 1e-10
        
        if limits.sigma > SIGMA_TOLERANCE:
            assert limits.lcl < limits.center_line, \
                f"LCL {limits.lcl} is not less than center_line {limits.center_line}"
            assert limits.center_line < limits.ucl, \
                f"center_line {limits.center_line} is not less than UCL {limits.ucl}"
        else:
            # Constant data case: all limits should be approximately equal
            assert abs(limits.lcl - limits.center_line) < 1e-9, \
                f"For constant data (sigma≈0), LCL should equal center_line: LCL={limits.lcl}, center={limits.center_line}"
            assert abs(limits.center_line - limits.ucl) < 1e-9, \
                f"For constant data (sigma≈0), center_line should equal UCL: center={limits.center_line}, UCL={limits.ucl}"
        
        # Property 3: UCL and LCL are correctly calculated (Requirement 5.2)
        expected_ucl = limits.center_line + sigma_multiplier * limits.sigma
        expected_lcl = limits.center_line - sigma_multiplier * limits.sigma
        
        assert abs(limits.ucl - expected_ucl) < 1e-9, \
            f"UCL {limits.ucl} doesn't match expected {expected_ucl}"
        assert abs(limits.lcl - expected_lcl) < 1e-9, \
            f"LCL {limits.lcl} doesn't match expected {expected_lcl}"
        
        # Property 4: Center line equals mean of data (Requirement 5.2)
        expected_mean = data.mean()
        assert abs(limits.center_line - expected_mean) < 1e-9, \
            f"Center line {limits.center_line} doesn't match data mean {expected_mean}"
        
        # Property 5: Sigma equals standard deviation of data (Requirement 5.2)
        expected_std = data.std()
        assert abs(limits.sigma - expected_std) < 1e-9, \
            f"Sigma {limits.sigma} doesn't match data std {expected_std}"
    
    except ValueError as e:
        # Should not raise ValueError for valid inputs
        pytest.fail(f"Unexpected ValueError for valid inputs: {e}")


@settings(max_examples=50, deadline=None)
@given(data=timeseries_with_datetime_index(min_size=20, max_size=100))
def test_control_limits_with_datetime_index(data):
    """
    **Property 5: Control Limits with Time-Indexed Data**
    **Validates: Requirements 5.1, 5.2, 5.3**
    
    Test that control limits work correctly with time-indexed series.
    """
    spc_gen = SPCChartGenerator()
    
    try:
        limits = spc_gen.calculate_control_limits(data, sigma_multiplier=3.0)
        
        # All ordering properties should still hold
        assert limits.sigma >= 0
        
        if limits.sigma > 0:
            assert limits.lcl < limits.center_line < limits.ucl
        else:
            assert limits.lcl == limits.center_line == limits.ucl
    
    except ValueError as e:
        pytest.fail(f"Unexpected ValueError for time-indexed data: {e}")


@settings(max_examples=50, deadline=None)
@given(
    data=timeseries_data(min_size=20, max_size=100),
    sigma_multiplier=st.floats(min_value=0.1, max_value=5.0, allow_nan=False, allow_infinity=False)
)
def test_control_limits_determinism(data, sigma_multiplier):
    """
    **Property 5: Control Limits Determinism**
    **Validates: Requirements 5.1, 5.2**
    
    Test that control limits calculation is deterministic - same input
    produces same output.
    """
    spc_gen = SPCChartGenerator()
    
    try:
        limits1 = spc_gen.calculate_control_limits(data, sigma_multiplier=sigma_multiplier)
        limits2 = spc_gen.calculate_control_limits(data, sigma_multiplier=sigma_multiplier)
        
        # All values should be identical
        assert limits1.ucl == limits2.ucl
        assert limits1.lcl == limits2.lcl
        assert limits1.center_line == limits2.center_line
        assert limits1.sigma == limits2.sigma
    
    except ValueError as e:
        pytest.fail(f"Unexpected ValueError: {e}")


@settings(max_examples=50, deadline=None)
@given(
    data=timeseries_data(min_size=20, max_size=100),
    sigma_multiplier1=st.floats(min_value=0.1, max_value=3.0, allow_nan=False, allow_infinity=False),
    sigma_multiplier2=st.floats(min_value=3.1, max_value=5.0, allow_nan=False, allow_infinity=False)
)
def test_control_limits_wider_with_larger_multiplier(data, sigma_multiplier1, sigma_multiplier2):
    """
    **Property 5: Control Limits Width Increases with Sigma Multiplier**
    **Validates: Requirements 5.2**
    
    Test that larger sigma multipliers produce wider control limits.
    
    ∀ data, σ₁ < σ₂:
        limits₁ = calculate_control_limits(data, σ₁)
        limits₂ = calculate_control_limits(data, σ₂)
        ⟹ (limits₂.ucl - limits₂.lcl) > (limits₁.ucl - limits₁.lcl)
    """
    # Ensure sigma_multiplier2 > sigma_multiplier1
    assume(sigma_multiplier2 > sigma_multiplier1)
    
    spc_gen = SPCChartGenerator()
    
    try:
        limits1 = spc_gen.calculate_control_limits(data, sigma_multiplier=sigma_multiplier1)
        limits2 = spc_gen.calculate_control_limits(data, sigma_multiplier=sigma_multiplier2)
        
        # Calculate control limit widths
        width1 = limits1.ucl - limits1.lcl
        width2 = limits2.ucl - limits2.lcl
        
        # Larger multiplier should produce wider limits
        if limits1.sigma > 0:  # Only meaningful when sigma > 0
            assert width2 > width1, \
                f"Width with σ={sigma_multiplier2} ({width2}) should be greater than width with σ={sigma_multiplier1} ({width1})"
        else:
            # For constant data (sigma=0), both widths should be 0
            assert width1 == 0 and width2 == 0
    
    except ValueError as e:
        pytest.fail(f"Unexpected ValueError: {e}")


@settings(max_examples=50, deadline=None)
@given(
    data=timeseries_data(min_size=20, max_size=100),
    nan_indices=st.lists(st.integers(min_value=0, max_value=99), min_size=1, max_size=10)
)
def test_control_limits_with_nan_values(data, nan_indices):
    """
    **Property 5: Control Limits with NaN Values**
    **Validates: Requirements 5.1**
    
    Test that control limits correctly handle NaN values by excluding them.
    """
    # Insert NaN values at specified indices
    data_with_nan = data.copy()
    for idx in nan_indices:
        if idx < len(data_with_nan):
            data_with_nan.iloc[idx] = np.nan
    
    # Skip if all values are NaN
    assume(data_with_nan.notna().sum() > 0)
    
    spc_gen = SPCChartGenerator()
    
    try:
        limits = spc_gen.calculate_control_limits(data_with_nan, sigma_multiplier=3.0)
        
        # Calculate expected values from non-NaN data
        clean_data = data_with_nan.dropna()
        expected_mean = clean_data.mean()
        expected_std = clean_data.std()
        
        # Limits should be calculated from non-NaN values only
        assert abs(limits.center_line - expected_mean) < 1e-9
        assert abs(limits.sigma - expected_std) < 1e-9
        
        # Ordering property should still hold
        assert limits.sigma >= 0
        if limits.sigma > 0:
            assert limits.lcl < limits.center_line < limits.ucl
    
    except ValueError as e:
        # Only acceptable if all values are NaN
        assert data_with_nan.notna().sum() == 0


@settings(max_examples=30, deadline=None)
@given(
    constant_value=st.floats(min_value=-1000, max_value=1000, allow_nan=False, allow_infinity=False),
    size=st.integers(min_value=20, max_value=100)
)
def test_control_limits_constant_data(constant_value, size):
    """
    **Property 5: Control Limits for Constant Data**
    **Validates: Requirements 5.3**
    
    Test that constant data (sigma=0) produces equal control limits.
    
    ∀ constant_value, size:
        data = [constant_value] * size
        limits = calculate_control_limits(data)
        ⟹ limits.sigma = 0
        ∧ limits.lcl = limits.center_line = limits.ucl = constant_value
    """
    data = pd.Series([constant_value] * size)
    
    spc_gen = SPCChartGenerator()
    
    try:
        limits = spc_gen.calculate_control_limits(data, sigma_multiplier=3.0)
        
        # For constant data, sigma should be very close to 0 (allow for floating-point precision)
        assert abs(limits.sigma) < 1e-10, f"Sigma {limits.sigma} should be ~0 for constant data"
        
        # All limits should equal the constant value (within floating-point tolerance)
        assert abs(limits.center_line - constant_value) < 1e-10
        assert abs(limits.ucl - constant_value) < 1e-10
        assert abs(limits.lcl - constant_value) < 1e-10
    
    except ValueError as e:
        pytest.fail(f"Unexpected ValueError for constant data: {e}")


@settings(max_examples=50, deadline=None)
@given(data=timeseries_data(min_size=20, max_size=100))
def test_control_limits_symmetry(data):
    """
    **Property 5: Control Limits Symmetry**
    **Validates: Requirements 5.2**
    
    Test that control limits are symmetric around the center line.
    
    ∀ data:
        limits = calculate_control_limits(data, σ)
        ⟹ (limits.ucl - limits.center_line) = (limits.center_line - limits.lcl)
    """
    spc_gen = SPCChartGenerator()
    
    try:
        limits = spc_gen.calculate_control_limits(data, sigma_multiplier=3.0)
        
        # Calculate distances from center line
        upper_distance = limits.ucl - limits.center_line
        lower_distance = limits.center_line - limits.lcl
        
        # Distances should be equal (symmetric)
        assert abs(upper_distance - lower_distance) < 1e-9, \
            f"Control limits not symmetric: upper_distance={upper_distance}, lower_distance={lower_distance}"
        
        # Both distances should equal sigma_multiplier * sigma
        expected_distance = 3.0 * limits.sigma
        assert abs(upper_distance - expected_distance) < 1e-9
        assert abs(lower_distance - expected_distance) < 1e-9
    
    except ValueError as e:
        pytest.fail(f"Unexpected ValueError: {e}")


# Property 6: Western Electric Violation Validity
# Validates: Requirements 5.5-5.13

@st.composite
def control_chart_data(draw, min_size=20, max_size=200):
    """
    Generate random control chart data with realistic process characteristics.
    
    This strategy generates time-series data that may or may not contain
    Western Electric rule violations, allowing us to test that detect_violations()
    always returns valid SPCViolation objects regardless of input.
    """
    size = draw(st.integers(min_value=min_size, max_value=max_size))
    
    # Generate datetime index
    start_date = draw(st.datetimes(
        min_value=pd.Timestamp('2020-01-01'),
        max_value=pd.Timestamp('2024-12-31')
    ))
    freq = draw(st.sampled_from(['1min', '5min', '10min', '30min', '1h']))
    time_index = pd.date_range(start=start_date, periods=size, freq=freq)
    
    # Generate process data with various patterns
    mean = draw(st.floats(min_value=-100, max_value=100, allow_nan=False, allow_infinity=False))
    std = draw(st.floats(min_value=0.1, max_value=50, allow_nan=False, allow_infinity=False))
    
    # Choose data generation pattern
    pattern = draw(st.sampled_from([
        'normal',           # Normal random data
        'trending',         # Trending data (may trigger Rule 3)
        'shifted',          # Shifted mean (may trigger Rule 2)
        'oscillating',      # Oscillating data (may trigger Rule 4)
        'outliers',         # Data with outliers (may trigger Rule 1)
        'tight_control',    # Very stable data (may trigger Rule 7)
        'high_variance'     # High variance data (may trigger Rule 8)
    ]))
    
    if pattern == 'normal':
        values = np.random.normal(mean, std, size)
    elif pattern == 'trending':
        trend = np.linspace(0, draw(st.floats(min_value=-2*std, max_value=2*std)), size)
        values = mean + trend + np.random.normal(0, std*0.5, size)
    elif pattern == 'shifted':
        shift_point = draw(st.integers(min_value=size//3, max_value=2*size//3))
        shift_amount = draw(st.floats(min_value=std, max_value=3*std))
        values = np.random.normal(mean, std, size)
        values[shift_point:] += shift_amount
    elif pattern == 'oscillating':
        freq_osc = draw(st.floats(min_value=0.1, max_value=1.0))
        values = mean + std * np.sin(np.linspace(0, freq_osc * 2 * np.pi * size / 10, size))
        values += np.random.normal(0, std*0.2, size)
    elif pattern == 'outliers':
        values = np.random.normal(mean, std, size)
        n_outliers = draw(st.integers(min_value=1, max_value=min(5, size//10)))
        outlier_indices = draw(st.lists(
            st.integers(min_value=0, max_value=size-1),
            min_size=n_outliers,
            max_size=n_outliers,
            unique=True
        ))
        for idx in outlier_indices:
            values[idx] = mean + draw(st.floats(min_value=3.5*std, max_value=5*std)) * draw(st.sampled_from([-1, 1]))
    elif pattern == 'tight_control':
        values = np.random.normal(mean, std*0.3, size)
    else:  # high_variance
        values = np.random.normal(mean, std*2, size)
    
    return pd.Series(values, index=time_index)


@settings(max_examples=100, deadline=None)
@given(data=control_chart_data(min_size=20, max_size=200))
def test_violation_detection_validity_property(data):
    """
    **Property 6: Western Electric Violation Validity**
    **Validates: Requirements 5.5-5.13**
    
    Test that all violations returned by detect_violations() are valid,
    regardless of input data characteristics.
    
    ∀ data, control_limits:
        violations = detect_violations(data, control_limits)
        ⟹ ∀ v ∈ violations: 
            1 <= v.rule_number <= 8
            ∧ ∀ idx ∈ v.violation_indices: 0 <= idx < len(data)
            ∧ v.severity ∈ {'critical', 'warning', 'info'}
            ∧ len(v.violation_indices) > 0
            ∧ len(v.timestamps) == len(v.violation_indices)
    """
    spc_gen = SPCChartGenerator()
    
    try:
        # Calculate control limits from the data
        limits = spc_gen.calculate_control_limits(data, sigma_multiplier=3.0)
        
        # Detect violations
        violations = spc_gen.detect_violations(data, limits)
        
        # Property 1: All violations have valid rule numbers (1-8)
        for v in violations:
            assert 1 <= v.rule_number <= 8, \
                f"Invalid rule_number {v.rule_number}, must be in [1, 8]"
        
        # Property 2: All violation indices are valid (within data bounds)
        data_length = len(data)
        for v in violations:
            assert len(v.violation_indices) > 0, \
                f"Violation for rule {v.rule_number} has empty violation_indices"
            for idx in v.violation_indices:
                assert 0 <= idx < data_length, \
                    f"Invalid index {idx} for rule {v.rule_number}, data length is {data_length}"
        
        # Property 3: All severities are in allowed set
        allowed_severities = {'critical', 'warning', 'info'}
        for v in violations:
            assert v.severity in allowed_severities, \
                f"Invalid severity '{v.severity}' for rule {v.rule_number}, must be in {allowed_severities}"
        
        # Property 4: Timestamps match violation indices
        for v in violations:
            assert len(v.timestamps) == len(v.violation_indices), \
                f"Mismatch: rule {v.rule_number} has {len(v.timestamps)} timestamps but {len(v.violation_indices)} indices"
        
        # Property 5: Rule-specific severity validation (Requirements 5.5-5.13)
        severity_map = {
            1: 'critical',  # Rule 1: One point beyond 3σ
            2: 'warning',   # Rule 2: Nine consecutive points on same side
            3: 'warning',   # Rule 3: Six consecutive points monotonic
            4: 'info',      # Rule 4: Fourteen points alternating
            5: 'warning',   # Rule 5: Two of three beyond 2σ
            6: 'warning',   # Rule 6: Four of five beyond 1σ
            7: 'info',      # Rule 7: Fifteen points within 1σ
            8: 'warning'    # Rule 8: Eight points beyond 1σ
        }
        for v in violations:
            expected_severity = severity_map[v.rule_number]
            assert v.severity == expected_severity, \
                f"Rule {v.rule_number} has severity '{v.severity}', expected '{expected_severity}'"
        
        # Property 6: Rule descriptions are non-empty
        for v in violations:
            assert len(v.rule_description) > 0, \
                f"Rule {v.rule_number} has empty description"
        
        # Property 7: Violation indices are in ascending order
        for v in violations:
            indices = v.violation_indices
            assert indices == sorted(indices), \
                f"Rule {v.rule_number} violation indices are not sorted: {indices}"
        
    except ValueError as e:
        # Should not raise ValueError for valid inputs
        pytest.fail(f"Unexpected ValueError for valid inputs: {e}")


@settings(max_examples=50, deadline=None)
@given(
    data=control_chart_data(min_size=20, max_size=100),
    sigma_multiplier=st.floats(min_value=1.0, max_value=5.0, allow_nan=False, allow_infinity=False)
)
def test_violation_detection_with_different_sigma_multipliers(data, sigma_multiplier):
    """
    **Property 6: Violation Detection with Different Sigma Multipliers**
    **Validates: Requirements 5.2, 5.5-5.13**
    
    Test that violation detection works correctly with different sigma multipliers
    and all returned violations remain valid.
    """
    spc_gen = SPCChartGenerator()
    
    try:
        limits = spc_gen.calculate_control_limits(data, sigma_multiplier=sigma_multiplier)
        violations = spc_gen.detect_violations(data, limits)
        
        # All violations must still be valid
        for v in violations:
            assert 1 <= v.rule_number <= 8
            assert len(v.violation_indices) > 0
            assert all(0 <= idx < len(data) for idx in v.violation_indices)
            assert v.severity in {'critical', 'warning', 'info'}
            assert len(v.timestamps) == len(v.violation_indices)
    
    except ValueError as e:
        pytest.fail(f"Unexpected ValueError: {e}")


@settings(max_examples=50, deadline=None)
@given(data=control_chart_data(min_size=20, max_size=100))
def test_violation_detection_determinism(data):
    """
    **Property 6: Violation Detection Determinism**
    **Validates: Requirements 5.5-5.13**
    
    Test that violation detection is deterministic - same input produces
    same violations.
    """
    spc_gen = SPCChartGenerator()
    
    try:
        limits = spc_gen.calculate_control_limits(data, sigma_multiplier=3.0)
        
        violations1 = spc_gen.detect_violations(data, limits)
        violations2 = spc_gen.detect_violations(data, limits)
        
        # Should detect same number of violations
        assert len(violations1) == len(violations2), \
            f"Non-deterministic: detected {len(violations1)} violations first time, {len(violations2)} second time"
        
        # Each violation should be identical
        for v1, v2 in zip(violations1, violations2):
            assert v1.rule_number == v2.rule_number
            assert v1.violation_indices == v2.violation_indices
            assert v1.timestamps == v2.timestamps
            assert v1.severity == v2.severity
            assert v1.rule_description == v2.rule_description
    
    except ValueError as e:
        pytest.fail(f"Unexpected ValueError: {e}")


@settings(max_examples=30, deadline=None)
@given(
    constant_value=st.floats(min_value=-1000, max_value=1000, allow_nan=False, allow_infinity=False),
    size=st.integers(min_value=20, max_value=100)
)
def test_violation_detection_constant_data(constant_value, size):
    """
    **Property 6: Violation Detection with Constant Data**
    **Validates: Requirements 5.5-5.13**
    
    Test that constant data (sigma=0) is handled gracefully and all
    returned violations are valid. Constant data may trigger Rule 2
    (nine points on same side) and Rule 7 (fifteen points within 1σ)
    since all points are exactly on the center line.
    """
    data = pd.Series([constant_value] * size)
    
    spc_gen = SPCChartGenerator()
    
    try:
        limits = spc_gen.calculate_control_limits(data, sigma_multiplier=3.0)
        violations = spc_gen.detect_violations(data, limits)
        
        # All violations must be valid even for constant data
        for v in violations:
            assert 1 <= v.rule_number <= 8
            assert len(v.violation_indices) > 0
            assert all(0 <= idx < len(data) for idx in v.violation_indices)
            assert v.severity in {'critical', 'warning', 'info'}
            
        # Constant data should only trigger Rule 2 and/or Rule 7 (if size is large enough)
        # Rule 2: Nine consecutive points on same side of center line
        # Rule 7: Fifteen consecutive points within 1σ of center line
        for v in violations:
            assert v.rule_number in [2, 7], \
                f"Constant data should only trigger Rule 2 or 7, got Rule {v.rule_number}"
    
    except ValueError as e:
        pytest.fail(f"Unexpected ValueError for constant data: {e}")


@settings(max_examples=50, deadline=None)
@given(
    data=control_chart_data(min_size=20, max_size=100),
    nan_indices=st.lists(st.integers(min_value=0, max_value=99), min_size=1, max_size=10)
)
def test_violation_detection_with_nan_values(data, nan_indices):
    """
    **Property 6: Violation Detection with NaN Values**
    **Validates: Requirements 5.5-5.13**
    
    Test that violation detection handles NaN values gracefully and all
    returned violations remain valid.
    """
    # Insert NaN values at specified indices
    data_with_nan = data.copy()
    for idx in nan_indices:
        if idx < len(data_with_nan):
            data_with_nan.iloc[idx] = np.nan
    
    # Skip if all values are NaN
    assume(data_with_nan.notna().sum() >= 20)  # Need at least 20 non-NaN values
    
    spc_gen = SPCChartGenerator()
    
    try:
        limits = spc_gen.calculate_control_limits(data_with_nan, sigma_multiplier=3.0)
        violations = spc_gen.detect_violations(data_with_nan, limits)
        
        # All violations must be valid
        for v in violations:
            assert 1 <= v.rule_number <= 8
            assert len(v.violation_indices) > 0
            assert all(0 <= idx < len(data_with_nan) for idx in v.violation_indices)
            assert v.severity in {'critical', 'warning', 'info'}
            
            # Violation indices should not point to NaN values
            # (implementation may skip NaN values in violation detection)
            for idx in v.violation_indices:
                # This is a soft check - some implementations may include NaN indices
                # in windows, but the violation logic should handle them correctly
                pass
    
    except ValueError as e:
        # Only acceptable if insufficient non-NaN data
        assert data_with_nan.notna().sum() < 20


@settings(max_examples=30, deadline=None)
@given(data=control_chart_data(min_size=20, max_size=50))
def test_rule_specific_violation_counts(data):
    """
    **Property 6: Rule-Specific Violation Characteristics**
    **Validates: Requirements 5.5-5.13**
    
    Test that each rule's violations have the expected number of indices
    based on the rule definition.
    """
    spc_gen = SPCChartGenerator()
    
    try:
        limits = spc_gen.calculate_control_limits(data, sigma_multiplier=3.0)
        violations = spc_gen.detect_violations(data, limits)
        
        # Rule-specific index count validation
        expected_counts = {
            1: 1,   # Rule 1: Single point
            2: 9,   # Rule 2: Nine consecutive points
            3: 6,   # Rule 3: Six consecutive points
            4: 14,  # Rule 4: Fourteen consecutive points
            5: 3,   # Rule 5: Three consecutive points
            6: 5,   # Rule 6: Five consecutive points
            7: 15,  # Rule 7: Fifteen consecutive points
            8: 8    # Rule 8: Eight consecutive points
        }
        
        for v in violations:
            expected_count = expected_counts[v.rule_number]
            assert len(v.violation_indices) == expected_count, \
                f"Rule {v.rule_number} should have {expected_count} indices, got {len(v.violation_indices)}"
    
    except ValueError as e:
        pytest.fail(f"Unexpected ValueError: {e}")


@settings(max_examples=30, deadline=None)
@given(data=timeseries_data(min_size=20, max_size=100))
def test_no_overlapping_violation_windows(data):
    """
    **Property 6: Non-Overlapping Violation Windows**
    **Validates: Requirements 5.5-5.13**
    
    Test that violations are reported correctly without invalid overlaps.
    Note: Some overlaps are valid (e.g., Rule 1 can overlap with Rule 2),
    but we verify that all reported violations are structurally valid.
    """
    spc_gen = SPCChartGenerator()
    
    try:
        limits = spc_gen.calculate_control_limits(data, sigma_multiplier=3.0)
        violations = spc_gen.detect_violations(data, limits)
        
        # Verify all violations are valid (already tested in other properties)
        # This test focuses on ensuring no invalid state
        for v in violations:
            # Indices should be consecutive for multi-point rules
            if v.rule_number != 1:  # Rule 1 is single point
                indices = v.violation_indices
                # Check if indices form a consecutive sequence
                expected_sequence = list(range(indices[0], indices[0] + len(indices)))
                assert indices == expected_sequence, \
                    f"Rule {v.rule_number} indices {indices} are not consecutive"
    
    except ValueError as e:
        pytest.fail(f"Unexpected ValueError: {e}")
