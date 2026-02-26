"""Correlation analysis for root cause investigation in bioprocess data.

This module provides correlation matrix computation (Pearson and Spearman)
with significance threshold filtering for identifying relationships between
process parameters and quality outcomes.
"""

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Literal

import pandas as pd
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.audit import log_audit_event
from src.models.bioprocess import ProcessData
from src.modules.bioprocess.analytics.exceptions import (
    BatchNotFoundError,
    InsufficientDataError,
)


@dataclass
class CorrelationResult:
    """Correlation analysis results."""
    
    pearson_matrix: pd.DataFrame
    spearman_matrix: pd.DataFrame
    significant_correlations: list[tuple[str, str, float]]  # (param1, param2, correlation)
    quality_correlations: dict[str, float]  # parameter -> correlation with quality outcome
    timestamp: str


class CorrelationAnalyzer:
    """Correlation analysis for root cause investigation."""
    
    def __init__(self, db_session: AsyncSession, user_id: str | None = None):
        """Initialize correlation analyzer.
        
        Args:
            db_session: SQLAlchemy async session
            user_id: Optional user ID for audit logging
        """
        self.db_session = db_session
        self.user_id = user_id
    
    async def compute_correlation_matrix(
        self,
        batch_id: str,
        parameters: list[str],
        method: Literal['pearson', 'spearman', 'both'] = 'both',
        significance_threshold: float = 0.7
    ) -> CorrelationResult:
        """Compute correlation matrix between process parameters.
        
        Args:
            batch_id: Batch identifier
            parameters: List of parameter names (at least 2)
            method: Correlation method ('pearson', 'spearman', or 'both')
            significance_threshold: Threshold for highlighting (|r| > threshold)
        
        Returns:
            CorrelationResult with matrices and significant correlations
        
        Raises:
            BatchNotFoundError: If batch_id doesn't exist
            InsufficientDataError: If fewer than 30 data points available
            ValueError: If fewer than 2 parameters provided
        """
        # Validate inputs
        if len(parameters) < 2:
            raise ValueError(
                f"At least 2 parameters required for correlation analysis, got {len(parameters)}"
            )
        
        if not 0 <= significance_threshold <= 1:
            raise ValueError(
                f"Significance threshold must be in [0, 1], got {significance_threshold}"
            )
        
        # Query process data for the batch and parameters
        query = (
            select(ProcessData)
            .where(ProcessData.batch_id == batch_id)
            .where(ProcessData.parameter_name.in_(parameters))
            .order_by(ProcessData.time)
        )
        
        result = await self.db_session.execute(query)
        data_points = result.scalars().all()
        
        if not data_points:
            raise BatchNotFoundError(batch_id)
        
        # Convert to DataFrame
        data_dict = {}
        for point in data_points:
            if point.parameter_name not in data_dict:
                data_dict[point.parameter_name] = []
            data_dict[point.parameter_name].append({
                'time': point.time,
                'value': point.parameter_value
            })
        
        # Check if all parameters have data
        missing_params = set(parameters) - set(data_dict.keys())
        if missing_params:
            raise ValueError(
                f"Parameters not found in batch data: {', '.join(missing_params)}"
            )
        
        # Create aligned DataFrame (pivot format)
        # Find common timestamps across all parameters
        time_sets = [set(p['time'] for p in data_dict[param]) for param in parameters]
        common_times = sorted(set.intersection(*time_sets))
        
        if len(common_times) < 30:
            raise InsufficientDataError(
                operation="Correlation analysis",
                required=30,
                available=len(common_times)
            )
        
        # Build DataFrame with common timestamps
        df_data = {'time': common_times}
        for param in parameters:
            # Create time->value mapping
            time_value_map = {p['time']: p['value'] for p in data_dict[param]}
            df_data[param] = [time_value_map[t] for t in common_times]
        
        df = pd.DataFrame(df_data)
        df.set_index('time', inplace=True)
        
        # Compute correlation matrices
        pearson_matrix = pd.DataFrame()
        spearman_matrix = pd.DataFrame()
        
        if method in ['pearson', 'both']:
            pearson_matrix = df.corr(method='pearson')
            # Clip values to [-1, 1] to handle floating point precision issues
            pearson_matrix = pearson_matrix.clip(lower=-1.0, upper=1.0)
            # Ensure matrix properties
            self._validate_correlation_matrix(pearson_matrix)
        
        if method in ['spearman', 'both']:
            spearman_matrix = df.corr(method='spearman')
            # Clip values to [-1, 1] to handle floating point precision issues
            spearman_matrix = spearman_matrix.clip(lower=-1.0, upper=1.0)
            # Ensure matrix properties
            self._validate_correlation_matrix(spearman_matrix)
        
        # Extract significant correlations
        significant_correlations = self._extract_significant_correlations(
            pearson_matrix if method != 'spearman' else spearman_matrix,
            significance_threshold
        )
        
        # Create result
        result = CorrelationResult(
            pearson_matrix=pearson_matrix,
            spearman_matrix=spearman_matrix,
            significant_correlations=significant_correlations,
            quality_correlations={},  # Empty for now, populated by identify_quality_drivers
            timestamp=datetime.now(timezone.utc).isoformat()
        )
        
        # Audit logging
        await log_audit_event(
            self.db_session,
            action='correlation_analysis',
            user_id=self.user_id,
            entity_type='batch',
            entity_id=batch_id,
            details={
                'parameters': parameters,
                'method': method,
                'significance_threshold': significance_threshold,
                'data_points': len(common_times),
                'significant_correlations_count': len(significant_correlations)
            }
        )
        
        return result
    
    def _validate_correlation_matrix(self, matrix: pd.DataFrame) -> None:
        """Validate correlation matrix properties.
        
        Ensures:
        - Matrix is symmetric
        - Diagonal values equal 1.0
        - All values in range [-1, 1]
        
        Args:
            matrix: Correlation matrix to validate
        
        Raises:
            ValueError: If matrix doesn't meet requirements
        """
        # Check symmetry
        if not matrix.equals(matrix.T):
            # Allow small numerical errors
            if not (matrix - matrix.T).abs().max().max() < 1e-10:
                raise ValueError("Correlation matrix is not symmetric")
        
        # Check diagonal values
        diagonal = matrix.values.diagonal()
        if not all(abs(val - 1.0) < 1e-10 for val in diagonal):
            raise ValueError(f"Correlation matrix diagonal must be 1.0, got {diagonal}")
        
        # Check value range (allow small numerical errors from floating point arithmetic)
        min_val = matrix.min().min()
        max_val = matrix.max().max()
        # Use 1e-6 tolerance to handle floating point precision issues
        if min_val < -1.0 - 1e-6 or max_val > 1.0 + 1e-6:
            raise ValueError(
                f"Correlation values must be in [-1, 1], got range [{min_val}, {max_val}]"
            )
    
    def _extract_significant_correlations(
        self,
        matrix: pd.DataFrame,
        threshold: float
    ) -> list[tuple[str, str, float]]:
        """Extract correlations exceeding significance threshold.
        
        Args:
            matrix: Correlation matrix
            threshold: Significance threshold (|r| > threshold)
        
        Returns:
            List of (param1, param2, correlation) tuples
        """
        significant = []
        
        # Iterate over upper triangle (avoid duplicates and diagonal)
        for i, param1 in enumerate(matrix.columns):
            for j, param2 in enumerate(matrix.columns):
                if i < j:  # Upper triangle only
                    corr_value = matrix.iloc[i, j]
                    if abs(corr_value) > threshold:
                        significant.append((param1, param2, float(corr_value)))
        
        # Sort by absolute correlation value (descending)
        significant.sort(key=lambda x: abs(x[2]), reverse=True)
        
        return significant
    
    async def identify_quality_drivers(
        self,
        batch_ids: list[str],
        quality_metric: str = 'final_titer_g_l',
        min_correlation: float = 0.5
    ) -> dict[str, float]:
        """Identify process parameters most correlated with quality outcomes.
        
        This method correlates process parameters with quality metrics across
        multiple batches to identify key drivers of quality outcomes.
        
        Args:
            batch_ids: List of batches for analysis (at least 2)
            quality_metric: Target quality metric (e.g., 'final_titer_g_l')
            min_correlation: Minimum |r| to include in results
        
        Returns:
            Dict of {parameter: correlation_coefficient} sorted by absolute value
        
        Raises:
            ValueError: If fewer than 2 batches provided
            InsufficientDataError: If insufficient data for analysis
        """
        if len(batch_ids) < 2:
            raise ValueError(
                f"At least 2 batches required for quality driver analysis, got {len(batch_ids)}"
            )
        
        # Import Batch model here to avoid circular imports
        from src.models.bioprocess import Batch
        
        # Step 1: Query quality metrics for all batches
        batch_query = (
            select(Batch)
            .where(Batch.batch_id.in_(batch_ids))
        )
        batch_result = await self.db_session.execute(batch_query)
        batches = batch_result.scalars().all()
        
        if not batches:
            raise BatchNotFoundError(batch_ids[0])
        
        if len(batches) < len(batch_ids):
            found_ids = {b.batch_id for b in batches}
            missing_ids = set(batch_ids) - found_ids
            raise BatchNotFoundError(f"Batches not found: {', '.join(missing_ids)}")
        
        # Extract quality metric values
        quality_values = {}
        for batch in batches:
            # Get the quality metric value from the batch object
            metric_value = getattr(batch, quality_metric, None)
            if metric_value is None:
                raise ValueError(
                    f"Batch {batch.batch_id} missing quality metric '{quality_metric}'"
                )
            quality_values[batch.batch_id] = metric_value
        
        # Step 2: Query all process parameters for these batches
        # Get unique parameter names across all batches
        param_query = (
            select(ProcessData.parameter_name)
            .where(ProcessData.batch_id.in_(batch_ids))
            .distinct()
        )
        param_result = await self.db_session.execute(param_query)
        all_parameters = [row[0] for row in param_result.all()]
        
        if not all_parameters:
            raise InsufficientDataError(
                operation="Quality driver identification",
                required=1,
                available=0
            )
        
        # Step 3: For each parameter, compute average value per batch
        # Then correlate with quality metric
        parameter_correlations = {}
        
        for param_name in all_parameters:
            # Query data for this parameter across all batches
            data_query = (
                select(ProcessData)
                .where(ProcessData.batch_id.in_(batch_ids))
                .where(ProcessData.parameter_name == param_name)
            )
            data_result = await self.db_session.execute(data_query)
            data_points = data_result.scalars().all()
            
            # Calculate average value per batch
            batch_averages = {}
            for batch_id in batch_ids:
                batch_data = [p.parameter_value for p in data_points if p.batch_id == batch_id]
                if batch_data:
                    batch_averages[batch_id] = sum(batch_data) / len(batch_data)
            
            # Only compute correlation if we have data for all batches
            if len(batch_averages) == len(batch_ids):
                # Create aligned arrays for correlation
                param_values = []
                quality_vals = []
                for batch_id in batch_ids:
                    if batch_id in batch_averages:
                        param_values.append(batch_averages[batch_id])
                        quality_vals.append(quality_values[batch_id])
                
                # Compute Pearson correlation
                if len(param_values) >= 2:
                    # Use pandas for correlation calculation
                    df = pd.DataFrame({
                        'parameter': param_values,
                        'quality': quality_vals
                    })
                    correlation = df['parameter'].corr(df['quality'])
                    
                    # Filter by minimum correlation threshold
                    if not pd.isna(correlation) and abs(correlation) >= min_correlation:
                        parameter_correlations[param_name] = float(correlation)
        
        # Step 4: Sort by absolute correlation value (descending)
        sorted_correlations = dict(
            sorted(
                parameter_correlations.items(),
                key=lambda x: abs(x[1]),
                reverse=True
            )
        )
        
        # Audit logging
        await log_audit_event(
            self.db_session,
            action='quality_driver_identification',
            user_id=self.user_id,
            entity_type='batch',
            entity_id=','.join(batch_ids),
            details={
                'batch_count': len(batch_ids),
                'quality_metric': quality_metric,
                'min_correlation': min_correlation,
                'drivers_found': len(sorted_correlations),
                'parameters_analyzed': len(all_parameters)
            }
        )
        
        return sorted_correlations
