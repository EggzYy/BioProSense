"""Time-series alignment and normalization utilities for batch analytics.

This module provides functions for:
- Time-series alignment using DTW or interpolation
- Missing value handling
- Normalization (min-max, z-score)
"""

from typing import Literal

import numpy as np
import pandas as pd
from scipy.spatial.distance import euclidean
from scipy.interpolate import interp1d


class TimeSeriesUtils:
    """Time-series alignment and normalization utilities."""
    
    @staticmethod
    def align_timeseries_interpolation(
        dataframes: list[pd.DataFrame],
        time_column: str = 'time',
        method: str = 'linear'
    ) -> pd.DataFrame:
        """
        Align multiple time-series using interpolation to common time grid.
        
        Args:
            dataframes: List of DataFrames with time column
            time_column: Name of time column
            method: Interpolation method ('linear', 'cubic', 'nearest')
        
        Returns:
            Single DataFrame with aligned time-series
        
        Raises:
            ValueError: If dataframes is empty or method is invalid
        """
        if not dataframes:
            raise ValueError("dataframes list cannot be empty")
        
        if method not in ['linear', 'cubic', 'nearest']:
            raise ValueError(f"Invalid interpolation method: {method}")
        
        # Find union of all time ranges
        all_times = []
        for df in dataframes:
            if time_column not in df.columns:
                raise ValueError(f"Column '{time_column}' not found in DataFrame")
            all_times.extend(df[time_column].tolist())
        
        # Create common time grid
        all_times = sorted(set(all_times))
        common_index = pd.DatetimeIndex(all_times)
        
        # Interpolate each dataframe to common grid
        aligned_dfs = []
        for i, df in enumerate(dataframes):
            df_copy = df.set_index(time_column).copy()
            
            # Reindex to common grid
            df_reindexed = df_copy.reindex(common_index)
            
            # Interpolate missing values
            if method == 'linear':
                df_interpolated = df_reindexed.interpolate(method='time', limit_area='inside')
            elif method == 'cubic':
                df_interpolated = df_reindexed.interpolate(method='cubic', limit_area='inside')
            else:  # nearest
                df_interpolated = df_reindexed.interpolate(method='nearest', limit_area='inside')
            
            # Add batch identifier if multiple dataframes
            if len(dataframes) > 1:
                df_interpolated.columns = [f"{col}_batch{i}" for col in df_interpolated.columns]
            
            aligned_dfs.append(df_interpolated)
        
        # Combine all aligned dataframes
        result = pd.concat(aligned_dfs, axis=1)
        result.index.name = time_column
        
        return result.reset_index()
    
    @staticmethod
    def align_timeseries_dtw(
        reference: pd.Series,
        target: pd.Series,
        window_size: int | None = None
    ) -> tuple[pd.Series, float]:
        """
        Align target time-series to reference using Dynamic Time Warping.
        
        Args:
            reference: Reference time-series (indexed by time)
            target: Target time-series to align
            window_size: Optional Sakoe-Chiba band constraint
        
        Returns:
            Tuple of (aligned_target_series, dtw_distance)
        
        Raises:
            ValueError: If series are empty or have incompatible lengths
        """
        if len(reference) == 0 or len(target) == 0:
            raise ValueError("Input series cannot be empty")
        
        # Convert to numpy arrays
        ref_values = reference.values
        tgt_values = target.values
        
        n, m = len(ref_values), len(tgt_values)
        
        # Initialize DTW matrix
        dtw_matrix = np.full((n + 1, m + 1), np.inf)
        dtw_matrix[0, 0] = 0
        
        # Apply Sakoe-Chiba band if specified
        if window_size is None:
            window_size = max(n, m)
        
        # Fill DTW matrix
        for i in range(1, n + 1):
            for j in range(max(1, i - window_size), min(m + 1, i + window_size + 1)):
                cost = abs(ref_values[i - 1] - tgt_values[j - 1])
                dtw_matrix[i, j] = cost + min(
                    dtw_matrix[i - 1, j],      # insertion
                    dtw_matrix[i, j - 1],      # deletion
                    dtw_matrix[i - 1, j - 1]   # match
                )
        
        dtw_distance = dtw_matrix[n, m]
        
        # Backtrack to find alignment path
        i, j = n, m
        path = []
        while i > 0 and j > 0:
            path.append((i - 1, j - 1))
            
            # Find minimum of three predecessors
            candidates = [
                (dtw_matrix[i - 1, j], i - 1, j),
                (dtw_matrix[i, j - 1], i, j - 1),
                (dtw_matrix[i - 1, j - 1], i - 1, j - 1)
            ]
            _, i, j = min(candidates, key=lambda x: x[0])
        
        path.reverse()
        
        # Create aligned target series with same length as reference
        # Map each reference index to the corresponding target value
        aligned_values = np.full(n, np.nan)
        for ref_idx, tgt_idx in path:
            aligned_values[ref_idx] = tgt_values[tgt_idx]
        
        # Forward fill any remaining NaN values from the path
        aligned_series = pd.Series(aligned_values, index=reference.index, name=target.name)
        aligned_series = aligned_series.ffill().bfill()  # Fill any gaps
        
        return aligned_series, dtw_distance
    
    @staticmethod
    def handle_missing_values(
        data: pd.DataFrame,
        strategy: Literal['forward_fill', 'interpolate', 'drop'] = 'interpolate',
        max_gap_minutes: int = 30
    ) -> pd.DataFrame:
        """
        Handle missing values in time-series data.
        
        Args:
            data: DataFrame with potential missing values
            strategy: Imputation strategy
            max_gap_minutes: Maximum gap to interpolate (larger gaps remain NaN)
        
        Returns:
            DataFrame with missing values handled
        
        Raises:
            ValueError: If strategy is invalid
        """
        if strategy not in ['forward_fill', 'interpolate', 'drop']:
            raise ValueError(f"Invalid strategy: {strategy}")
        
        result = data.copy()
        
        if strategy == 'forward_fill':
            result = result.ffill()
        
        elif strategy == 'interpolate':
            # Only interpolate gaps smaller than max_gap_minutes
            if 'time' in result.columns:
                # Set time as index for interpolation
                result_indexed = result.set_index('time')
                
                # Interpolate numeric columns
                result_indexed = result_indexed.interpolate(method='time', limit_area='inside')
                
                # Calculate time gaps from the index (which is now datetime)
                time_diff = result_indexed.index.to_series().diff()
                large_gaps = time_diff > pd.Timedelta(minutes=max_gap_minutes)
                
                # Set values to NaN where gap exceeds max_gap_minutes
                for col in result_indexed.columns:
                    result_indexed.loc[large_gaps, col] = np.nan
                
                result = result_indexed.reset_index()
                
            elif isinstance(result.index, pd.DatetimeIndex):
                # Interpolate with time-based index
                result = result.interpolate(method='time', limit_area='inside')
                
                # Calculate time gaps
                time_diff = result.index.to_series().diff()
                large_gaps = time_diff > pd.Timedelta(minutes=max_gap_minutes)
                
                for col in result.columns:
                    result.loc[large_gaps, col] = np.nan
            else:
                result = result.interpolate(method='linear', limit_area='inside')
        
        elif strategy == 'drop':
            result = result.dropna()
        
        return result
    
    @staticmethod
    def normalize_minmax(
        data: pd.DataFrame,
        feature_range: tuple[float, float] = (0, 1)
    ) -> pd.DataFrame:
        """
        Min-max normalization to specified range.
        
        Args:
            data: DataFrame to normalize
            feature_range: Target range (default [0, 1])
        
        Returns:
            Normalized DataFrame
        """
        result = data.copy()
        min_val, max_val = feature_range
        
        for col in result.select_dtypes(include=[np.number]).columns:
            col_min = result[col].min()
            col_max = result[col].max()
            
            if col_max - col_min > 0:
                result[col] = min_val + (result[col] - col_min) * (max_val - min_val) / (col_max - col_min)
            else:
                # Constant column - set to middle of range
                result[col] = (min_val + max_val) / 2
        
        return result
    
    @staticmethod
    def normalize_zscore(
        data: pd.DataFrame,
        reference_stats: dict[str, tuple[float, float]] | None = None
    ) -> pd.DataFrame:
        """
        Z-score normalization (standardization).
        
        Args:
            data: DataFrame to normalize
            reference_stats: Optional dict of {column: (mean, std)} for reference-based normalization
        
        Returns:
            Standardized DataFrame
        """
        result = data.copy()
        
        for col in result.select_dtypes(include=[np.number]).columns:
            if reference_stats and col in reference_stats:
                mean, std = reference_stats[col]
            else:
                mean = result[col].mean()
                std = result[col].std()
            
            if std > 0:
                result[col] = (result[col] - mean) / std
            else:
                # Constant column - set to 0
                result[col] = 0
        
        return result
