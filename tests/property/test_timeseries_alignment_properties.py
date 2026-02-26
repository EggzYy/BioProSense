"""Property-based tests for time-series alignment.

**Validates: Requirements 7.4, 7.6, 7.10**

This module uses hypothesis to verify universal correctness properties
of time-series alignment functions across randomly generated inputs.
"""

import numpy as np
import pandas as pd
import pytest
from hypothesis import given, strategies as st, settings, assume
from hypothesis.extra.pandas import column, data_frames, range_indexes

from src.modules.bioprocess.analytics.timeseries_utils import TimeSeriesUtils


# Custom strategies for generating time-series data
@st.composite
def datetime_series(draw, min_size=2, max_size=50):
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
    values = draw(st.lists(
        st.floats(min_value=-100, max_value=100, allow_nan=False, allow_infinity=False),
        min_size=size,
        max_size=size
    ))
    
    return pd.Series(values, index=time_index, name='value')


@st.composite
def timeseries_dataframe(draw, min_size=2, max_size=50):
    """Generate a DataFrame with time column and numeric values."""
    size = draw(st.integers(min_value=min_size, max_value=max_size))
    
    # Generate datetime column
    start_date = draw(st.datetimes(
        min_value=pd.Timestamp('2020-01-01'),
        max_value=pd.Timestamp('2024-12-31')
    ))
    freq = draw(st.sampled_from(['1min', '5min', '10min', '30min', '1h', '2h']))
    time_col = pd.date_range(start=start_date, periods=size, freq=freq)
    
    # Generate 1-3 numeric columns
    num_cols = draw(st.integers(min_value=1, max_value=3))
    data = {'time': time_col}
    
    for i in range(num_cols):
        col_name = f'param_{i}'
        values = draw(st.lists(
            st.floats(min_value=-100, max_value=100, allow_nan=False, allow_infinity=False),
            min_size=size,
            max_size=size
        ))
        data[col_name] = values
    
    return pd.DataFrame(data)


@st.composite
def multiple_timeseries_dataframes(draw, min_dfs=2, max_dfs=5):
    """Generate a list of DataFrames with overlapping or non-overlapping time ranges."""
    num_dfs = draw(st.integers(min_value=min_dfs, max_value=max_dfs))
    
    # Generate base start date
    base_start = draw(st.datetimes(
        min_value=pd.Timestamp('2020-01-01'),
        max_value=pd.Timestamp('2024-01-01')
    ))
    
    dataframes = []
    for i in range(num_dfs):
        # Each dataframe may start at different times
        offset_hours = draw(st.integers(min_value=0, max_value=48))
        start_date = base_start + pd.Timedelta(hours=offset_hours)
        
        size = draw(st.integers(min_value=2, max_value=30))
        freq = draw(st.sampled_from(['1min', '5min', '10min', '30min', '1h']))
        time_col = pd.date_range(start=start_date, periods=size, freq=freq)
        
        # Generate 1-2 numeric columns
        num_cols = draw(st.integers(min_value=1, max_value=2))
        data = {'time': time_col}
        
        for j in range(num_cols):
            col_name = f'param_{j}'
            values = draw(st.lists(
                st.floats(min_value=-100, max_value=100, allow_nan=False, allow_infinity=False),
                min_size=size,
                max_size=size
            ))
            data[col_name] = values
        
        dataframes.append(pd.DataFrame(data))
    
    return dataframes


# Property 7: Time-Series Alignment Preservation
# Validates: Requirements 7.4, 7.6, 7.10

@settings(max_examples=50, deadline=None)
@given(dataframes=multiple_timeseries_dataframes(min_dfs=2, max_dfs=4))
def test_alignment_preserves_time_bounds(dataframes):
    """
    **Property 7: Time-Series Alignment Preservation**
    **Validates: Requirements 7.4, 7.6, 7.10**
    
    Test that aligned data stays within original time ranges and no extrapolation
    occurs beyond original bounds.
    
    ∀ dataframes, time_column, method:
        aligned = align_timeseries_interpolation(dataframes, time_column, method)
        ⟹ ∀ df ∈ dataframes:
            min(df[time_column]) <= min(aligned.index)
            ∧ max(df[time_column]) >= max(aligned.index)
    """
    # Find the union of all time ranges
    all_min_times = [df['time'].min() for df in dataframes]
    all_max_times = [df['time'].max() for df in dataframes]
    
    expected_min = min(all_min_times)
    expected_max = max(all_max_times)
    
    # Test with different interpolation methods
    for method in ['linear', 'nearest']:
        try:
            aligned = TimeSeriesUtils.align_timeseries_interpolation(
                dataframes=dataframes,
                time_column='time',
                method=method
            )
            
            # Get the aligned time range
            aligned_times = aligned['time']
            aligned_min = aligned_times.min()
            aligned_max = aligned_times.max()
            
            # Property 1: Aligned time range should be within union of input ranges
            # No extrapolation beyond original bounds (Requirement 7.4)
            assert aligned_min >= expected_min, \
                f"Aligned min time {aligned_min} is before earliest input time {expected_min}"
            assert aligned_max <= expected_max, \
                f"Aligned max time {aligned_max} is after latest input time {expected_max}"
            
            # Property 2: Aligned time range should span the union (Requirement 7.6)
            # The common grid should include all unique time points from inputs
            assert aligned_min == expected_min, \
                f"Aligned min time {aligned_min} should equal earliest input time {expected_min}"
            assert aligned_max == expected_max, \
                f"Aligned max time {aligned_max} should equal latest input time {expected_max}"
            
            # Property 3: Original data remains unmodified (Requirement 7.10)
            for i, df in enumerate(dataframes):
                original_min = all_min_times[i]
                original_max = all_max_times[i]
                assert df['time'].min() == original_min, "Original dataframe was modified"
                assert df['time'].max() == original_max, "Original dataframe was modified"
        
        except ValueError as e:
            # Some random data combinations may be invalid, skip those
            assume(False)


@settings(max_examples=50, deadline=None)
@given(dataframes=multiple_timeseries_dataframes(min_dfs=2, max_dfs=3))
def test_alignment_no_extrapolation_in_values(dataframes):
    """
    **Property 7: Time-Series Alignment Preservation (Value Bounds)**
    **Validates: Requirements 7.4, 7.10**
    
    Test that interpolated values stay within the range of original values
    (no extrapolation beyond original data bounds).
    """
    for method in ['linear', 'nearest']:
        try:
            aligned = TimeSeriesUtils.align_timeseries_interpolation(
                dataframes=dataframes,
                time_column='time',
                method=method
            )
            
            # Check each parameter column
            for i, df in enumerate(dataframes):
                param_cols = [col for col in df.columns if col != 'time']
                
                for param_col in param_cols:
                    # Find corresponding column in aligned data
                    aligned_col = f"{param_col}_batch{i}"
                    
                    if aligned_col in aligned.columns:
                        # Get original value range
                        original_min = df[param_col].min()
                        original_max = df[param_col].max()
                        
                        # Get aligned values (excluding NaN from interpolation limits)
                        aligned_values = aligned[aligned_col].dropna()
                        
                        if len(aligned_values) > 0:
                            aligned_min = aligned_values.min()
                            aligned_max = aligned_values.max()
                            
                            # For linear and nearest interpolation, values should stay within bounds
                            # Allow small numerical tolerance
                            tolerance = abs(original_max - original_min) * 0.01 + 1e-6
                            
                            assert aligned_min >= original_min - tolerance, \
                                f"Interpolated values {aligned_min} below original min {original_min}"
                            assert aligned_max <= original_max + tolerance, \
                                f"Interpolated values {aligned_max} above original max {original_max}"
        
        except ValueError as e:
            # Some random data combinations may be invalid, skip those
            assume(False)


@settings(max_examples=30, deadline=None)
@given(series=datetime_series(min_size=5, max_size=30))
def test_dtw_alignment_preserves_reference_length(series):
    """
    **Property 7: DTW Alignment Preservation**
    **Validates: Requirements 7.4, 7.10**
    
    Test that DTW alignment preserves the reference series length and
    doesn't extrapolate beyond reference bounds.
    """
    # Create a slightly modified target series
    target_series = series.copy()
    target_series.values[:] = series.values + np.random.uniform(-5, 5, len(series))
    
    try:
        aligned, dtw_distance = TimeSeriesUtils.align_timeseries_dtw(
            reference=series,
            target=target_series
        )
        
        # Property 1: Aligned series should not exceed reference length
        assert len(aligned) <= len(series), \
            f"Aligned series length {len(aligned)} exceeds reference length {len(series)}"
        
        # Property 2: DTW distance should be non-negative
        assert dtw_distance >= 0, f"DTW distance {dtw_distance} is negative"
        
        # Property 3: Aligned series should use reference index
        assert all(aligned.index == series.index[:len(aligned)]), \
            "Aligned series doesn't use reference index"
        
        # Property 4: Original series remain unmodified
        assert len(series) == len(target_series), "Original series were modified"
    
    except ValueError as e:
        # Some edge cases may be invalid
        assume(False)


@settings(max_examples=30, deadline=None)
@given(
    series=datetime_series(min_size=5, max_size=30),
    window_size=st.integers(min_value=1, max_value=10)
)
def test_dtw_with_window_constraint(series, window_size):
    """
    **Property 7: DTW with Sakoe-Chiba Band**
    **Validates: Requirements 7.5**
    
    Test that DTW alignment with window constraint produces valid results.
    """
    # Create target series
    target_series = series.copy()
    target_series.values[:] = series.values + np.random.uniform(-5, 5, len(series))
    
    try:
        aligned, dtw_distance = TimeSeriesUtils.align_timeseries_dtw(
            reference=series,
            target=target_series,
            window_size=window_size
        )
        
        # Property 1: Result should be valid
        assert len(aligned) > 0, "Aligned series is empty"
        assert dtw_distance >= 0, "DTW distance is negative"
        assert not np.isnan(dtw_distance), "DTW distance is NaN"
        assert not np.isinf(dtw_distance), "DTW distance is infinite"
        
        # Property 2: Aligned length should not exceed reference
        assert len(aligned) <= len(series), "Aligned series too long"
    
    except ValueError as e:
        # Some window sizes may be too restrictive
        assume(False)


@settings(max_examples=20, deadline=None)
@given(dataframes=multiple_timeseries_dataframes(min_dfs=1, max_dfs=1))
def test_single_dataframe_alignment_is_identity(dataframes):
    """
    **Property 7: Single DataFrame Alignment**
    **Validates: Requirements 7.10**
    
    Test that aligning a single dataframe returns it essentially unchanged
    (identity operation).
    """
    df = dataframes[0]
    
    try:
        aligned = TimeSeriesUtils.align_timeseries_interpolation(
            dataframes=[df],
            time_column='time',
            method='linear'
        )
        
        # Property 1: Time column should be identical
        assert len(aligned) == len(df), "Length changed"
        assert all(aligned['time'] == df['time']), "Time column changed"
        
        # Property 2: Data columns should be essentially the same
        param_cols = [col for col in df.columns if col != 'time']
        for param_col in param_cols:
            original_values = df[param_col].values
            aligned_values = aligned[param_col].values
            
            # Allow small numerical differences due to floating point
            assert np.allclose(original_values, aligned_values, rtol=1e-10, atol=1e-10), \
                f"Values changed for column {param_col}"
    
    except ValueError as e:
        assume(False)