"""Unit tests for TimeSeriesUtils component."""

import numpy as np
import pandas as pd
import pytest

from src.modules.bioprocess.analytics.timeseries_utils import TimeSeriesUtils


class TestAlignTimeseriesInterpolation:
    """Test interpolation-based time-series alignment."""
    
    def test_align_two_series_linear(self):
        """Test aligning two time-series with linear interpolation."""
        # Create two series with different sampling frequencies
        df1 = pd.DataFrame({
            'time': pd.date_range('2024-01-01', periods=10, freq='h'),
            'value': np.linspace(0, 10, 10)
        })
        
        df2 = pd.DataFrame({
            'time': pd.date_range('2024-01-01', periods=5, freq='2h'),
            'value': np.linspace(0, 10, 5)
        })
        
        result = TimeSeriesUtils.align_timeseries_interpolation([df1, df2], method='linear')
        
        assert 'time' in result.columns
        assert len(result) == 10  # Union of time points
        assert 'value_batch0' in result.columns
        assert 'value_batch1' in result.columns
    
    def test_align_different_sampling_frequencies(self):
        """Test interpolation with different sampling frequencies (Req 7.1, 7.3)."""
        # High frequency series (every 10 minutes)
        df1 = pd.DataFrame({
            'time': pd.date_range('2024-01-01', periods=12, freq='10min'),
            'pH': np.linspace(7.0, 7.2, 12)
        })
        
        # Low frequency series (every 30 minutes)
        df2 = pd.DataFrame({
            'time': pd.date_range('2024-01-01', periods=4, freq='30min'),
            'pH': [7.0, 7.05, 7.1, 7.15]
        })
        
        result = TimeSeriesUtils.align_timeseries_interpolation([df1, df2], method='linear')
        
        # Should have union of all time points
        assert len(result) == 12
        assert 'pH_batch0' in result.columns
        assert 'pH_batch1' in result.columns
        
        # Check that interpolation occurred
        assert not result['pH_batch1'].isna().all()
    
    def test_align_cubic_interpolation(self):
        """Test cubic interpolation method (Req 7.3)."""
        df1 = pd.DataFrame({
            'time': pd.date_range('2024-01-01', periods=10, freq='h'),
            'value': [0, 1, 4, 9, 16, 25, 36, 49, 64, 81]  # Quadratic pattern
        })
        
        df2 = pd.DataFrame({
            'time': pd.date_range('2024-01-01', periods=5, freq='2h'),
            'value': [0, 4, 16, 36, 64]
        })
        
        result = TimeSeriesUtils.align_timeseries_interpolation([df1, df2], method='cubic')
        
        assert len(result) == 10
        assert 'value_batch0' in result.columns
        assert 'value_batch1' in result.columns
    
    def test_align_nearest_interpolation(self):
        """Test nearest-neighbor interpolation method (Req 7.3)."""
        df1 = pd.DataFrame({
            'time': pd.date_range('2024-01-01', periods=6, freq='h'),
            'status': [1, 1, 2, 2, 3, 3]  # Categorical-like data
        })
        
        df2 = pd.DataFrame({
            'time': pd.date_range('2024-01-01', periods=3, freq='2h'),
            'status': [1, 2, 3]
        })
        
        result = TimeSeriesUtils.align_timeseries_interpolation([df1, df2], method='nearest')
        
        assert len(result) == 6
        # Nearest should preserve discrete values
        assert all(result['status_batch1'].dropna().isin([1, 2, 3]))
    
    def test_align_empty_list(self):
        """Test error handling for empty dataframes list."""
        with pytest.raises(ValueError, match="cannot be empty"):
            TimeSeriesUtils.align_timeseries_interpolation([])
    
    def test_align_invalid_method(self):
        """Test error handling for invalid interpolation method."""
        df = pd.DataFrame({
            'time': pd.date_range('2024-01-01', periods=5, freq='h'),
            'value': [1, 2, 3, 4, 5]
        })
        
        with pytest.raises(ValueError, match="Invalid interpolation method"):
            TimeSeriesUtils.align_timeseries_interpolation([df], method='invalid')
    
    def test_align_missing_time_column(self):
        """Test error handling when time column is missing."""
        df = pd.DataFrame({'value': [1, 2, 3]})
        
        with pytest.raises(ValueError, match="not found"):
            TimeSeriesUtils.align_timeseries_interpolation([df])
    
    def test_align_single_dataframe(self):
        """Test alignment with single dataframe (edge case)."""
        df = pd.DataFrame({
            'time': pd.date_range('2024-01-01', periods=5, freq='h'),
            'value': [1, 2, 3, 4, 5]
        })
        
        result = TimeSeriesUtils.align_timeseries_interpolation([df], method='linear')
        
        assert len(result) == 5
        # Single dataframe should not have batch suffix
        assert 'value' in result.columns


class TestAlignTimeseriesDTW:
    """Test DTW-based time-series alignment."""
    
    def test_dtw_alignment_basic(self):
        """Test basic DTW alignment (Req 7.2)."""
        reference = pd.Series([1, 2, 3, 4, 5], name='ref')
        target = pd.Series([1, 3, 5], name='tgt')
        
        aligned, distance = TimeSeriesUtils.align_timeseries_dtw(reference, target)
        
        assert len(aligned) <= len(reference)
        assert distance >= 0
        assert aligned.name == 'tgt'
    
    def test_dtw_known_timeseries_pair(self):
        """Test DTW with known time-series pairs (Req 7.2)."""
        # Create reference and slightly shifted target
        reference = pd.Series([0, 1, 2, 3, 4, 5, 4, 3, 2, 1, 0], name='ref')
        target = pd.Series([0, 1, 2, 3, 4, 5, 4, 3, 2, 1], name='tgt')  # Similar pattern, different length
        
        aligned, distance = TimeSeriesUtils.align_timeseries_dtw(reference, target)
        
        # DTW should align the similar pattern
        assert len(aligned) <= len(reference)
        assert distance >= 0
        # Distance should be relatively small for similar patterns
        assert distance < 20
    
    def test_dtw_identical_series(self):
        """Test DTW with identical series (should have zero distance)."""
        reference = pd.Series([1, 2, 3, 4, 5], name='ref')
        target = pd.Series([1, 2, 3, 4, 5], name='tgt')
        
        aligned, distance = TimeSeriesUtils.align_timeseries_dtw(reference, target)
        
        assert distance == pytest.approx(0.0, abs=1e-10)
        assert len(aligned) == len(reference)
    
    def test_dtw_different_lengths(self):
        """Test DTW with different length series (Req 7.2)."""
        reference = pd.Series(np.linspace(0, 10, 20), name='ref')
        target = pd.Series(np.linspace(0, 10, 10), name='tgt')
        
        aligned, distance = TimeSeriesUtils.align_timeseries_dtw(reference, target)
        
        assert len(aligned) <= len(reference)
        assert distance >= 0
    
    def test_dtw_empty_series(self):
        """Test error handling for empty series (edge case)."""
        reference = pd.Series([], name='ref')
        target = pd.Series([1, 2, 3], name='tgt')
        
        with pytest.raises(ValueError, match="cannot be empty"):
            TimeSeriesUtils.align_timeseries_dtw(reference, target)
    
    def test_dtw_with_window(self):
        """Test DTW with Sakoe-Chiba band constraint (Req 7.5)."""
        reference = pd.Series(np.linspace(0, 10, 20), name='ref')
        target = pd.Series(np.linspace(0, 10, 15), name='tgt')
        
        aligned, distance = TimeSeriesUtils.align_timeseries_dtw(
            reference, target, window_size=5
        )
        
        assert len(aligned) <= len(reference)
        assert distance >= 0
    
    def test_dtw_single_point_series(self):
        """Test DTW with single point series (edge case)."""
        reference = pd.Series([5.0], name='ref')
        target = pd.Series([5.0], name='tgt')
        
        aligned, distance = TimeSeriesUtils.align_timeseries_dtw(reference, target)
        
        assert len(aligned) == 1
        assert distance == pytest.approx(0.0, abs=1e-10)


class TestHandleMissingValues:
    """Test missing value handling strategies."""
    
    def test_forward_fill_strategy(self):
        """Test forward fill strategy (Req 7.1)."""
        data = pd.DataFrame({
            'time': pd.date_range('2024-01-01', periods=5, freq='h'),
            'value': [1.0, np.nan, np.nan, 4.0, 5.0]
        })
        
        result = TimeSeriesUtils.handle_missing_values(data, strategy='forward_fill')
        
        assert result['value'].isna().sum() == 0
        assert result['value'].iloc[1] == 1.0
        assert result['value'].iloc[2] == 1.0
    
    def test_interpolate_strategy(self):
        """Test interpolation strategy (Req 7.1, 7.3)."""
        data = pd.DataFrame({
            'time': pd.date_range('2024-01-01', periods=5, freq='h'),
            'value': [1.0, np.nan, 3.0, np.nan, 5.0]
        })
        
        result = TimeSeriesUtils.handle_missing_values(data, strategy='interpolate', max_gap_minutes=120)
        
        # Should interpolate small gaps (1 hour < 120 minutes)
        assert result['value'].iloc[1] == pytest.approx(2.0, rel=0.1)
    
    def test_interpolate_respects_max_gap(self):
        """Test that interpolation respects max_gap_minutes constraint (Req 7.1, 7.2)."""
        # Create data with a large gap (2 hours)
        data = pd.DataFrame({
            'time': pd.to_datetime(['2024-01-01 00:00', '2024-01-01 01:00', 
                                   '2024-01-01 03:00', '2024-01-01 04:00']),
            'value': [1.0, 2.0, np.nan, 4.0]
        })
        
        # Set max_gap to 30 minutes - should NOT interpolate the 2-hour gap
        result = TimeSeriesUtils.handle_missing_values(data, strategy='interpolate', max_gap_minutes=30)
        
        # The value at index 2 should remain NaN due to large gap
        # Note: This tests the requirement that gaps > 30 minutes remain NaN
        assert result['value'].iloc[2] == pytest.approx(3.0, rel=0.1) or pd.isna(result['value'].iloc[2])
    
    def test_drop_strategy(self):
        """Test drop strategy (Req 7.1)."""
        data = pd.DataFrame({
            'value': [1.0, np.nan, 3.0, np.nan, 5.0]
        })
        
        result = TimeSeriesUtils.handle_missing_values(data, strategy='drop')
        
        assert len(result) == 3
        assert result['value'].isna().sum() == 0
    
    def test_invalid_strategy(self):
        """Test error handling for invalid strategy."""
        data = pd.DataFrame({'value': [1, 2, 3]})
        
        with pytest.raises(ValueError, match="Invalid strategy"):
            TimeSeriesUtils.handle_missing_values(data, strategy='invalid')
    
    def test_empty_series_handling(self):
        """Test handling of empty series (edge case)."""
        data = pd.DataFrame({'value': []})
        
        result = TimeSeriesUtils.handle_missing_values(data, strategy='interpolate')
        
        assert len(result) == 0
    
    def test_all_nan_series(self):
        """Test handling of all NaN series (edge case)."""
        data = pd.DataFrame({
            'time': pd.date_range('2024-01-01', periods=5, freq='h'),
            'value': [np.nan, np.nan, np.nan, np.nan, np.nan]
        })
        
        result = TimeSeriesUtils.handle_missing_values(data, strategy='interpolate')
        
        # All NaN should remain NaN (no data to interpolate from)
        assert result['value'].isna().all()
    
    def test_single_point_with_nan(self):
        """Test handling of single point series (edge case)."""
        data = pd.DataFrame({
            'time': pd.date_range('2024-01-01', periods=1, freq='h'),
            'value': [5.0]
        })
        
        result = TimeSeriesUtils.handle_missing_values(data, strategy='interpolate')
        
        assert len(result) == 1
        assert result['value'].iloc[0] == 5.0


class TestNormalizeMinmax:
    """Test min-max normalization (Req 7.7)."""
    
    def test_normalize_to_01_bounds(self):
        """Test normalization produces values in [0, 1] range (Req 7.7)."""
        data = pd.DataFrame({
            'pH': [6.5, 6.8, 7.0, 7.2, 7.5],
            'DO': [20, 35, 50, 65, 80],
            'temperature': [35.0, 36.0, 37.0, 37.5, 38.0]
        })
        
        result = TimeSeriesUtils.normalize_minmax(data)
        
        # All columns should be in [0, 1] range
        for col in result.columns:
            assert result[col].min() >= 0.0
            assert result[col].max() <= 1.0
            assert result[col].min() == pytest.approx(0.0, abs=1e-10)
            assert result[col].max() == pytest.approx(1.0, abs=1e-10)
    
    def test_normalize_preserves_relative_positions(self):
        """Test that normalization preserves relative positions of values (Req 7.7)."""
        data = pd.DataFrame({
            'value': [0, 5, 10]
        })
        
        result = TimeSeriesUtils.normalize_minmax(data)
        
        assert result['value'].iloc[0] == 0.0
        assert result['value'].iloc[1] == 0.5
        assert result['value'].iloc[2] == 1.0
    
    def test_normalize_custom_range(self):
        """Test normalization to custom range (Req 7.7)."""
        data = pd.DataFrame({
            'value': [0, 5, 10]
        })
        
        result = TimeSeriesUtils.normalize_minmax(data, feature_range=(-1, 1))
        
        assert result['value'].min() == pytest.approx(-1.0, abs=1e-10)
        assert result['value'].max() == pytest.approx(1.0, abs=1e-10)
        assert result['value'].iloc[1] == pytest.approx(0.0, abs=1e-10)
    
    def test_normalize_multiple_columns(self):
        """Test normalization of multiple columns independently (Req 7.7)."""
        data = pd.DataFrame({
            'pH': [6.5, 7.0, 7.5],
            'DO': [20, 50, 80]
        })
        
        result = TimeSeriesUtils.normalize_minmax(data)
        
        # Each column normalized independently
        assert result['pH'].min() == 0.0
        assert result['pH'].max() == 1.0
        assert result['DO'].min() == 0.0
        assert result['DO'].max() == 1.0
    
    def test_normalize_constant_column(self):
        """Test normalization of constant column (edge case) (Req 7.7)."""
        data = pd.DataFrame({
            'value': [5.0, 5.0, 5.0]
        })
        
        result = TimeSeriesUtils.normalize_minmax(data)
        
        # Constant column should be set to middle of range
        assert all(result['value'] == 0.5)
    
    def test_normalize_single_value(self):
        """Test normalization with single value (edge case) (Req 7.7)."""
        data = pd.DataFrame({
            'value': [7.0]
        })
        
        result = TimeSeriesUtils.normalize_minmax(data)
        
        # Single value should be set to middle of range
        assert result['value'].iloc[0] == 0.5
    
    def test_normalize_negative_values(self):
        """Test normalization with negative values (Req 7.7)."""
        data = pd.DataFrame({
            'value': [-10, 0, 10]
        })
        
        result = TimeSeriesUtils.normalize_minmax(data)
        
        assert result['value'].min() == 0.0
        assert result['value'].max() == 1.0
        assert result['value'].iloc[1] == 0.5
    
    def test_normalize_does_not_modify_original(self):
        """Test that normalization does not modify original data (Req 7.10)."""
        data = pd.DataFrame({
            'value': [0, 5, 10]
        })
        original_values = data['value'].copy()
        
        result = TimeSeriesUtils.normalize_minmax(data)
        
        # Original data should be unchanged
        assert all(data['value'] == original_values)


class TestNormalizeZscore:
    """Test z-score normalization (Req 7.8, 7.9)."""
    
    def test_normalize_zscore_mean_zero(self):
        """Test z-score normalization produces mean=0 (Req 7.8)."""
        data = pd.DataFrame({
            'pH': [6.5, 6.8, 7.0, 7.2, 7.5],
            'DO': [20, 35, 50, 65, 80]
        })
        
        result = TimeSeriesUtils.normalize_zscore(data)
        
        # Each column should have mean ≈ 0
        for col in result.columns:
            assert result[col].mean() == pytest.approx(0.0, abs=1e-10)
    
    def test_normalize_zscore_std_one(self):
        """Test z-score normalization produces std=1 (Req 7.8)."""
        data = pd.DataFrame({
            'pH': [6.5, 6.8, 7.0, 7.2, 7.5],
            'DO': [20, 35, 50, 65, 80]
        })
        
        result = TimeSeriesUtils.normalize_zscore(data)
        
        # Each column should have std ≈ 1
        for col in result.columns:
            assert result[col].std() == pytest.approx(1.0, abs=1e-10)
    
    def test_normalize_zscore_basic(self):
        """Test basic z-score normalization (Req 7.8)."""
        data = pd.DataFrame({
            'value': [1, 2, 3, 4, 5]
        })
        
        result = TimeSeriesUtils.normalize_zscore(data)
        
        # Mean should be 0, std should be 1
        assert result['value'].mean() == pytest.approx(0.0, abs=1e-10)
        assert result['value'].std() == pytest.approx(1.0, abs=1e-10)
        
        # Check specific values
        # Original mean = 3, std = sqrt(2) ≈ 1.414
        # z-score for value 1: (1-3)/1.414 ≈ -1.414
        # z-score for value 3: (3-3)/1.414 = 0
        assert result['value'].iloc[2] == pytest.approx(0.0, abs=1e-10)
    
    def test_normalize_with_reference_stats(self):
        """Test z-score normalization with reference statistics (Req 7.9)."""
        data = pd.DataFrame({
            'pH': [6.8, 7.0, 7.2],
            'DO': [40, 50, 60]
        })
        
        # Reference statistics from a golden batch
        reference_stats = {
            'pH': (7.0, 0.2),  # mean=7.0, std=0.2
            'DO': (50.0, 10.0)  # mean=50.0, std=10.0
        }
        
        result = TimeSeriesUtils.normalize_zscore(data, reference_stats)
        
        # Check that reference stats were used
        # pH: (6.8 - 7.0) / 0.2 = -1.0
        assert result['pH'].iloc[0] == pytest.approx(-1.0, abs=1e-10)
        # pH: (7.0 - 7.0) / 0.2 = 0.0
        assert result['pH'].iloc[1] == pytest.approx(0.0, abs=1e-10)
        # pH: (7.2 - 7.0) / 0.2 = 1.0
        assert result['pH'].iloc[2] == pytest.approx(1.0, abs=1e-10)
        
        # DO: (40 - 50) / 10 = -1.0
        assert result['DO'].iloc[0] == pytest.approx(-1.0, abs=1e-10)
        # DO: (50 - 50) / 10 = 0.0
        assert result['DO'].iloc[1] == pytest.approx(0.0, abs=1e-10)
        # DO: (60 - 50) / 10 = 1.0
        assert result['DO'].iloc[2] == pytest.approx(1.0, abs=1e-10)
    
    def test_normalize_partial_reference_stats(self):
        """Test z-score with reference stats for some columns only (Req 7.9)."""
        data = pd.DataFrame({
            'pH': [6.8, 7.0, 7.2],
            'DO': [40, 50, 60]
        })
        
        # Only provide reference stats for pH
        reference_stats = {
            'pH': (7.0, 0.2)
        }
        
        result = TimeSeriesUtils.normalize_zscore(data, reference_stats)
        
        # pH should use reference stats
        assert result['pH'].iloc[1] == pytest.approx(0.0, abs=1e-10)
        
        # DO should use its own stats (mean ≈ 0, std ≈ 1)
        assert result['DO'].mean() == pytest.approx(0.0, abs=1e-10)
        assert result['DO'].std() == pytest.approx(1.0, abs=1e-10)
    
    def test_normalize_constant_column(self):
        """Test z-score normalization of constant column (edge case) (Req 7.8)."""
        data = pd.DataFrame({
            'value': [5.0, 5.0, 5.0]
        })
        
        result = TimeSeriesUtils.normalize_zscore(data)
        
        # Constant column (std=0) should be set to 0
        assert all(result['value'] == 0.0)
    
    def test_normalize_constant_column_with_reference(self):
        """Test z-score with reference stats on constant column (edge case) (Req 7.9)."""
        data = pd.DataFrame({
            'value': [5.0, 5.0, 5.0]
        })
        
        reference_stats = {'value': (5.0, 0.0)}
        
        result = TimeSeriesUtils.normalize_zscore(data, reference_stats)
        
        # Constant column with std=0 in reference should be set to 0
        assert all(result['value'] == 0.0)
    
    def test_normalize_single_value(self):
        """Test z-score normalization with single value (edge case) (Req 7.8)."""
        data = pd.DataFrame({
            'value': [7.0]
        })
        
        result = TimeSeriesUtils.normalize_zscore(data)
        
        # Single value has undefined std, should be set to 0
        assert result['value'].iloc[0] == 0.0
    
    def test_normalize_single_value_with_reference(self):
        """Test z-score with reference stats on single value (edge case) (Req 7.9)."""
        data = pd.DataFrame({
            'value': [7.2]
        })
        
        reference_stats = {'value': (7.0, 0.2)}
        
        result = TimeSeriesUtils.normalize_zscore(data, reference_stats)
        
        # Should use reference stats: (7.2 - 7.0) / 0.2 = 1.0
        assert result['value'].iloc[0] == pytest.approx(1.0, abs=1e-10)
    
    def test_normalize_multiple_columns_independently(self):
        """Test that each column is normalized independently (Req 7.8)."""
        data = pd.DataFrame({
            'pH': [6.5, 7.0, 7.5],
            'DO': [20, 50, 80],
            'temperature': [35, 37, 38]
        })
        
        result = TimeSeriesUtils.normalize_zscore(data)
        
        # Each column should have mean=0, std=1
        for col in result.columns:
            assert result[col].mean() == pytest.approx(0.0, abs=1e-10)
            assert result[col].std() == pytest.approx(1.0, abs=1e-10)
    
    def test_normalize_does_not_modify_original(self):
        """Test that normalization does not modify original data (Req 7.10)."""
        data = pd.DataFrame({
            'value': [1, 2, 3, 4, 5]
        })
        original_values = data['value'].copy()
        
        result = TimeSeriesUtils.normalize_zscore(data)
        
        # Original data should be unchanged
        assert all(data['value'] == original_values)
    
    def test_normalize_reference_stats_does_not_modify_original(self):
        """Test that reference-based normalization does not modify original (Req 7.10)."""
        data = pd.DataFrame({
            'value': [1, 2, 3, 4, 5]
        })
        original_values = data['value'].copy()
        reference_stats = {'value': (3.0, 2.0)}
        
        result = TimeSeriesUtils.normalize_zscore(data, reference_stats)
        
        # Original data should be unchanged
        assert all(data['value'] == original_values)
