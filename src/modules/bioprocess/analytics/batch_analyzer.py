"""Core batch analytics engine for bioprocess data.

This module provides:
- Batch comparison with time-series alignment
- Golden batch identification based on quality criteria
- Multivariate analysis (PCA/PLS)
- Deviation score calculation
- Batch evolution tracking
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Optional

import numpy as np
import pandas as pd
from sklearn.decomposition import PCA, IncrementalPCA
from sklearn.cross_decomposition import PLSRegression
from sklearn.preprocessing import StandardScaler
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.audit import log_audit_event
from src.models.bioprocess import Batch, ProcessData
from src.modules.bioprocess.analytics.exceptions import (
    BatchNotFoundError,
    InsufficientDataError,
    AlignmentError,
)
from src.modules.bioprocess.analytics.timeseries_utils import TimeSeriesUtils


@dataclass
class ComparisonResult:
    """Result of batch comparison operation."""
    aligned_data: pd.DataFrame  # Multi-index: (time, batch_id), columns: metrics
    reference_batch: str
    deviation_scores: dict[str, float]  # batch_id -> deviation score
    alignment_method: str  # 'dtw' or 'interpolation'
    timestamp: str


@dataclass
class GoldenBatchResult:
    """Result of golden batch identification."""
    golden_batch_id: str
    scores: dict[str, float]  # batch_id -> composite score
    criteria_weights: dict[str, float]  # criterion -> weight
    individual_scores: dict[str, dict[str, float]]  # batch_id -> {criterion -> score}
    timestamp: str


@dataclass
class MVAResults:
    """Multivariate analysis results."""
    pca_scores: list[list[float]]  # Shape: (n_samples, n_components) - JSON serializable
    pca_loadings: list[list[float]]  # Shape: (n_features, n_components)
    explained_variance: list[float]
    pls_coefficients: Optional[list[float]]
    feature_names: list[str]
    timestamp: str


class BatchAnalyzer:
    """Core batch analytics engine for bioprocess data."""
    
    def __init__(self, db_session: AsyncSession, audit_logger=None):
        """
        Initialize BatchAnalyzer with database session and audit logger.
        
        Args:
            db_session: SQLAlchemy async session
            audit_logger: AuditLogger instance for GMP compliance
        """
        self.db_session = db_session
        self.audit_logger = audit_logger
        self.ts_utils = TimeSeriesUtils()
    
    @staticmethod
    def _classify_deviation(score: float) -> str:
        """Classify a deviation score into a human-readable level.

        Thresholds:
            0–10  → 'acceptable'
            10–30 → 'moderate'
            30+   → 'significant'
        """
        if score < 10.0:
            return 'acceptable'
        if score < 30.0:
            return 'moderate'
        return 'significant'

    async def compare_batches(
        self,
        batch_ids: list[str],
        metrics: list[str],
        reference_batch: Optional[str] = None,
        alignment_method: str = 'interpolation',
        user_id: Optional[str] = None,
        ip_address: Optional[str] = None,
    ) -> ComparisonResult:
        """
        Compare multiple batches across specified metrics with time-series alignment.
        
        Args:
            batch_ids: List of 2-20 batch identifiers
            metrics: List of parameter names (e.g., ['pH', 'DO', 'temperature'])
            reference_batch: Optional reference batch_id (defaults to first batch)
            alignment_method: 'dtw' or 'interpolation'
            user_id: Authenticated user identifier for audit logging (optional)
            ip_address: User's IP address for audit logging (optional)
        
        Returns:
            ComparisonResult with aligned time-series data and deviation scores
        
        Raises:
            ValueError: If batch_ids length not in [2, 20] or invalid metrics
            BatchNotFoundError: If any batch_id doesn't exist
            AlignmentError: If time-series alignment fails
        """
        # Step 1: Validate inputs
        if not (2 <= len(batch_ids) <= 20):
            raise ValueError(
                f"batch_ids must contain 2-20 batches, got {len(batch_ids)}"
            )
        
        if alignment_method not in ['dtw', 'interpolation']:
            raise ValueError(
                f"alignment_method must be 'dtw' or 'interpolation', got {alignment_method}"
            )
        
        if reference_batch is None:
            reference_batch = batch_ids[0]
        elif reference_batch not in batch_ids:
            raise ValueError(
                f"reference_batch '{reference_batch}' not in batch_ids"
            )
        
        # Step 2: Verify all batches exist
        for batch_id in batch_ids:
            batch = await self.db_session.get(Batch, batch_id)
            if batch is None:
                raise BatchNotFoundError(batch_id)
        
        # Step 3: Query time-series data from TimescaleDB
        raw_data = {}
        for batch_id in batch_ids:
            for metric in metrics:
                query = select(ProcessData).where(
                    ProcessData.batch_id == batch_id,
                    ProcessData.parameter_name == metric
                ).order_by(ProcessData.time)
                
                result = await self.db_session.execute(query)
                data_points = result.scalars().all()
                
                if not data_points:
                    raise InsufficientDataError(
                        operation=f"batch comparison for {batch_id}/{metric}",
                        required=1,
                        available=0
                    )
                
                # Convert to DataFrame
                df = pd.DataFrame([
                    {'time': dp.time, metric: dp.parameter_value}
                    for dp in data_points
                ])
                
                raw_data[(batch_id, metric)] = df
        
        # Step 4: Handle missing values (only if there are actually missing values)
        for key in raw_data:
            if raw_data[key].isna().any().any():
                raw_data[key] = self.ts_utils.handle_missing_values(
                    raw_data[key],
                    strategy='interpolate',
                    max_gap_minutes=30
                )
        
        # Step 5: Align time-series
        if alignment_method == 'interpolation':
            aligned_data = self._align_using_interpolation(raw_data, batch_ids, metrics)
        else:  # dtw
            aligned_data = self._align_using_dtw(raw_data, batch_ids, metrics, reference_batch)
        
        # Step 6: Calculate deviation scores
        deviation_scores = {}
        for batch_id in batch_ids:
            if batch_id != reference_batch:
                deviation_scores[batch_id] = self._calculate_euclidean_distance(
                    aligned_data, batch_id, reference_batch, metrics
                )
            else:
                deviation_scores[batch_id] = 0.0
        
        # Step 7: Create result object
        result = ComparisonResult(
            aligned_data=aligned_data,
            reference_batch=reference_batch,
            deviation_scores=deviation_scores,
            alignment_method=alignment_method,
            timestamp=datetime.utcnow().isoformat()
        )
        
        # Step 8: Audit logging
        if self.audit_logger:
            await self.audit_logger.create_entry(
                action='batch_comparison',
                entity_type='batch',
                entity_id=','.join(batch_ids),
                user_id=user_id,
                ip_address=ip_address,
                details={
                    'metrics': metrics,
                    'reference_batch': reference_batch,
                    'alignment_method': alignment_method,
                    'deviation_scores': deviation_scores
                }
            )
        
        return result
    
    def _align_using_interpolation(
        self,
        raw_data: dict,
        batch_ids: list[str],
        metrics: list[str]
    ) -> pd.DataFrame:
        """Align time-series using interpolation to common time grid."""
        # Collect all dataframes for alignment
        all_dfs = []
        batch_id_map = {}  # Map index to batch_id for later renaming
        
        for idx, batch_id in enumerate(batch_ids):
            batch_dfs = []
            for metric in metrics:
                df = raw_data[(batch_id, metric)].copy()
                # Keep original metric name for now
                batch_dfs.append(df)
            
            # Merge metrics for this batch
            if batch_dfs:
                batch_df = batch_dfs[0]
                for df in batch_dfs[1:]:
                    batch_df = pd.merge(batch_df, df, on='time', how='outer')
                
                # Remove duplicate time entries by keeping first occurrence
                batch_df = batch_df.drop_duplicates(subset=['time'], keep='first')
                all_dfs.append(batch_df)
                batch_id_map[idx] = batch_id
        
        # Align all batches to common time grid
        if all_dfs:
            aligned = self.ts_utils.align_timeseries_interpolation(
                all_dfs,
                time_column='time',
                method='linear'
            )
            
            # Rename columns from _batch{i} to _{batch_id}
            new_columns = {}
            for col in aligned.columns:
                # Column format is like "pH_batch0", "DO_batch1", etc.
                for idx, batch_id in batch_id_map.items():
                    if col.endswith(f'_batch{idx}'):
                        metric_name = col.replace(f'_batch{idx}', '')
                        new_columns[col] = f"{metric_name}_{batch_id}"
                        break
            
            aligned = aligned.rename(columns=new_columns)
            return aligned
        
        raise AlignmentError(batch_ids, "No data available for alignment")
    
    def _align_using_dtw(
        self,
        raw_data: dict,
        batch_ids: list[str],
        metrics: list[str],
        reference_batch: str
    ) -> pd.DataFrame:
        """Align time-series using Dynamic Time Warping."""
        all_series = {}
        
        for metric in metrics:
            # Get reference series
            ref_df = raw_data[(reference_batch, metric)]
            
            # Check if ref_df has the metric column
            if metric not in ref_df.columns:
                raise AlignmentError(
                    batch_ids, 
                    f"Metric '{metric}' not found in reference batch data. Available columns: {ref_df.columns.tolist()}"
                )
            
            ref_series = pd.Series(
                ref_df[metric].values,
                index=ref_df['time'].values,  # Use .values to get numpy array
                name=f"{metric}_{reference_batch}"
            )
            
            # Store reference series
            all_series[f"{metric}_{reference_batch}"] = ref_series
            
            # Align other batches to reference
            for batch_id in batch_ids:
                if batch_id != reference_batch:
                    target_df = raw_data[(batch_id, metric)]
                    
                    # Check if target_df has the metric column
                    if metric not in target_df.columns:
                        raise AlignmentError(
                            batch_ids,
                            f"Metric '{metric}' not found in batch {batch_id} data. Available columns: {target_df.columns.tolist()}"
                        )
                    
                    target_series = pd.Series(
                        target_df[metric].values,
                        index=target_df['time'].values,  # Use .values to get numpy array
                        name=f"{metric}_{batch_id}"
                    )
                    
                    aligned_series, _ = self.ts_utils.align_timeseries_dtw(
                        ref_series,
                        target_series
                    )
                    aligned_series.name = f"{metric}_{batch_id}"
                    all_series[f"{metric}_{batch_id}"] = aligned_series
        
        # Combine all aligned series into a single DataFrame
        if all_series:
            # All series should have the same index (reference batch's time index)
            result = pd.DataFrame(all_series)
            
            # Verify we have data
            if result.empty or result.isna().all().all():
                raise AlignmentError(batch_ids, "DTW alignment produced empty or all-NaN result")
            
            return result
        
        raise AlignmentError(batch_ids, "DTW alignment failed")
    
    def _calculate_euclidean_distance(
        self,
        aligned_data: pd.DataFrame,
        batch_id: str,
        reference_batch: str,
        metrics: list[str]
    ) -> float:
        """Calculate normalized Euclidean distance between batches."""
        # Extract data for both batches
        batch_cols = [f"{m}_{batch_id}" for m in metrics]
        ref_cols = [f"{m}_{reference_batch}" for m in metrics]
        
        # Check if columns exist
        missing_batch_cols = [col for col in batch_cols if col not in aligned_data.columns]
        missing_ref_cols = [col for col in ref_cols if col not in aligned_data.columns]
        
        if missing_batch_cols or missing_ref_cols:
            raise AlignmentError(
                [batch_id, reference_batch],
                f"Missing columns in aligned data. Batch: {missing_batch_cols}, Ref: {missing_ref_cols}"
            )
        
        # Get data for both batches
        batch_data = aligned_data[batch_cols]
        ref_data = aligned_data[ref_cols]
        
        # Drop rows where either batch or reference has NaN
        combined = pd.concat([batch_data, ref_data], axis=1)
        combined_clean = combined.dropna()
        
        if len(combined_clean) == 0:
            # For DTW alignment, the series should already be aligned and filled
            # If we still have all NaN, it means the alignment didn't work properly
            # Let's try without dropping NaN for DTW case
            if len(batch_data) > 0 and len(ref_data) > 0:
                # Check if data has any non-NaN values
                batch_has_data = batch_data.notna().any().any()
                ref_has_data = ref_data.notna().any().any()
                
                if batch_has_data and ref_has_data:
                    # Use fillna with ffill/bfill for any remaining NaN
                    batch_values = batch_data.ffill().bfill().values
                    ref_values = ref_data.ffill().bfill().values
                    
                    # Calculate Euclidean distance for each time point
                    distances = np.sqrt(np.sum((batch_values - ref_values) ** 2, axis=1))
                    
                    # Normalize to 0-100 scale
                    mean_distance = np.mean(distances)
                    ref_std = np.std(ref_values)
                    
                    if ref_std > 0:
                        normalized_score = (mean_distance / ref_std) * 10
                        normalized_score = min(normalized_score, 100.0)
                    else:
                        normalized_score = 0.0
                    
                    return float(normalized_score)
            
            raise AlignmentError(
                [batch_id, reference_batch],
                "No overlapping time ranges for comparison after removing NaN values"
            )
        
        # Extract clean values
        batch_values = combined_clean[batch_cols].values
        ref_values = combined_clean[ref_cols].values
        
        # Calculate Euclidean distance for each time point
        distances = np.sqrt(np.sum((batch_values - ref_values) ** 2, axis=1))
        
        # Normalize to 0-100 scale
        # Use mean distance normalized by reference standard deviation
        mean_distance = np.mean(distances)
        ref_std = np.std(ref_values)
        
        if ref_std > 0:
            normalized_score = (mean_distance / ref_std) * 10  # Scale to ~0-100
            normalized_score = min(normalized_score, 100.0)  # Cap at 100
        else:
            normalized_score = 0.0
        
        return float(normalized_score)
    
    async def calculate_deviation_score(
        self,
        batch_id: str,
        reference_batch: str,
        variables: Optional[list[str]] = None
    ) -> dict[str, float]:
        """
        Calculate Euclidean distance in multivariate space vs reference batch.
        
        Normalized to 0-100 scale where:
        - 0-10: Within ±2σ of reference (acceptable)
        - 10-30: Moderate deviation (investigate)
        - 30+: Significant deviation (action required)
        
        Args:
            batch_id: Batch to evaluate
            reference_batch: Reference batch_id
            variables: Optional list of parameters (defaults to all critical params)
        
        Returns:
            Dict with 'overall_score' and per-parameter breakdown
        """
        # Default to critical parameters if not specified
        if variables is None:
            variables = ['pH', 'DO', 'temperature', 'glucose', 'lactate', 'VCD']
        
        # Verify batches exist
        batch = await self.db_session.get(Batch, batch_id)
        if batch is None:
            raise BatchNotFoundError(batch_id)
        
        ref_batch = await self.db_session.get(Batch, reference_batch)
        if ref_batch is None:
            raise BatchNotFoundError(reference_batch)
        
        # If comparing to self, return zero
        if batch_id == reference_batch:
            result: dict = {'overall_score': 0.0, 'deviation_level': 'acceptable'}
            for var in variables:
                result[var] = 0.0
                result[f'{var}_level'] = 'acceptable'
            return result
        
        # Query data for both batches
        per_param_scores = {}
        all_distances = []
        
        for variable in variables:
            # Query batch data
            query_batch = select(ProcessData).where(
                ProcessData.batch_id == batch_id,
                ProcessData.parameter_name == variable
            ).order_by(ProcessData.time)
            result_batch = await self.db_session.execute(query_batch)
            batch_data = result_batch.scalars().all()
            
            # Query reference data
            query_ref = select(ProcessData).where(
                ProcessData.batch_id == reference_batch,
                ProcessData.parameter_name == variable
            ).order_by(ProcessData.time)
            result_ref = await self.db_session.execute(query_ref)
            ref_data = result_ref.scalars().all()
            
            if not batch_data or not ref_data:
                per_param_scores[variable] = 0.0
                continue
            
            # Convert to arrays
            batch_values = np.array([dp.parameter_value for dp in batch_data])
            ref_values = np.array([dp.parameter_value for dp in ref_data])
            
            # Calculate distance
            # Use mean absolute difference normalized by reference std
            ref_mean = np.mean(ref_values)
            ref_std = np.std(ref_values)
            batch_mean = np.mean(batch_values)
            
            if ref_std > 0:
                param_distance = abs(batch_mean - ref_mean) / ref_std
                param_score = param_distance * 10  # Scale to ~0-100
                param_score = min(param_score, 100.0)
            else:
                param_score = 0.0
            
            per_param_scores[variable] = float(param_score)
            all_distances.append(param_score)
        
        # Calculate overall score as mean of parameter scores
        if all_distances:
            overall_score = float(np.mean(all_distances))
        else:
            overall_score = 0.0
        
        result: dict = {
            'overall_score': overall_score,
            'deviation_level': self._classify_deviation(overall_score),
        }
        for var, score in per_param_scores.items():
            result[var] = score
            result[f'{var}_level'] = self._classify_deviation(score)

        # Audit logging
        if self.audit_logger:
            await self.audit_logger.log(
                action='deviation_score_calculation',
                entity_type='batch',
                entity_id=batch_id,
                details={
                    'reference_batch': reference_batch,
                    'variables': variables,
                    'overall_score': overall_score,
                    'per_parameter_scores': per_param_scores
                }
            )
        
        return result

    async def _calculate_process_stability(self, batch_id: str) -> float:
        """
        Calculate process stability score from ProcessData.

        Queries pH, DO, and temperature data for the batch, calculates the
        coefficient of variation (CV = std/mean * 100) for each parameter,
        averages the CVs, and converts to a stability score:
            stability_score = max(0, 100 - avg_cv * 10)

        Returns 50.0 if no process data is available.
        """
        try:
            stmt = select(ProcessData).where(
                ProcessData.batch_id == batch_id,
                ProcessData.parameter_name.in_(['pH', 'DO', 'temperature'])
            )
            result = await self.db_session.execute(stmt)
            data_points = result.scalars().all()

            if not data_points:
                return 50.0

            # Group values by parameter
            param_values: dict[str, list[float]] = {}
            for dp in data_points:
                param_values.setdefault(dp.parameter_name, []).append(dp.parameter_value)

            # Calculate CV for each parameter that has enough data
            cvs = []
            for values in param_values.values():
                if len(values) < 2:
                    continue
                arr = np.array(values, dtype=float)
                mean = arr.mean()
                if mean == 0:
                    continue
                cv = (arr.std() / mean) * 100.0
                cvs.append(cv)

            if not cvs:
                return 50.0

            avg_cv = np.mean(cvs)
            return float(max(0.0, 100.0 - avg_cv * 10.0))

        except Exception:
            return 50.0

    async def identify_golden_batch(
        self,
        candidate_batches: list[str],
        quality_criteria: Optional[dict[str, float]] = None
    ) -> GoldenBatchResult:
        """
        Score and rank batches to identify the optimal golden batch.
        
        Default criteria weights:
        - final_titer_g_l: 0.35
        - final_viability_pct: 0.25
        - process_stability: 0.20 (CV of critical parameters)
        - impurity_score: 0.20 (inverse of total impurities)
        
        Args:
            candidate_batches: List of batch_ids to evaluate
            quality_criteria: Optional custom weights dict
        
        Returns:
            GoldenBatchResult with ranked batches and composite scores
        
        Raises:
            ValueError: If fewer than 2 candidates or invalid criteria
            BatchNotFoundError: If any batch doesn't exist
        """
        # Validate inputs
        if len(candidate_batches) < 2:
            raise ValueError(
                f"At least 2 candidate batches required, got {len(candidate_batches)}"
            )
        
        # Set default criteria if not provided
        if quality_criteria is None:
            quality_criteria = {
                'final_titer_g_l': 0.35,
                'final_viability_pct': 0.25,
                'process_stability': 0.20,
                'impurity_score': 0.20
            }
        
        # Validate criteria weights sum to 1.0
        weight_sum = sum(quality_criteria.values())
        if abs(weight_sum - 1.0) > 0.001:
            raise ValueError(
                f"Quality criteria weights must sum to 1.0 (±0.001), got {weight_sum}"
            )
        
        # Query batch data
        batch_data = {}
        for batch_id in candidate_batches:
            batch = await self.db_session.get(Batch, batch_id)
            if batch is None:
                raise BatchNotFoundError(batch_id)
            
            # Only consider released batches
            if batch.quality_status != 'released':
                continue
            
            # Check for required quality metrics
            if batch.final_titer_g_l is None or batch.final_viability_pct is None:
                continue
            
            batch_data[batch_id] = batch
        
        if len(batch_data) < 2:
            raise ValueError(
                f"At least 2 released batches with quality metrics required, "
                f"got {len(batch_data)}"
            )
        
        # Calculate individual criterion scores
        individual_scores = {}
        
        for batch_id, batch in batch_data.items():
            scores = {}
            
            # Titer score (higher is better) - normalized to 0-100
            max_titer = max(b.final_titer_g_l for b in batch_data.values())
            if max_titer > 0:
                scores['final_titer_g_l'] = (batch.final_titer_g_l / max_titer) * 100
            else:
                scores['final_titer_g_l'] = 0.0
            
            # Viability score (already in 0-100 range)
            scores['final_viability_pct'] = batch.final_viability_pct
            
            # Process stability score (lower CV is better)
            # Query ProcessData for critical parameters and calculate CV
            scores['process_stability'] = await self._calculate_process_stability(batch_id)
            
            # Impurity score (lower impurities is better)
            impurity_pct = getattr(batch, 'total_impurities_pct', None)
            if impurity_pct is not None:
                scores['impurity_score'] = max(0.0, 100.0 - impurity_pct * 10.0)
            else:
                scores['impurity_score'] = 75.0  # Default when no impurity data
            
            individual_scores[batch_id] = scores
        
        # Calculate composite scores
        composite_scores = {}
        for batch_id, scores in individual_scores.items():
            composite_score = 0.0
            for criterion, weight in quality_criteria.items():
                if criterion in scores:
                    composite_score += scores[criterion] * weight
            composite_scores[batch_id] = composite_score
        
        # Identify golden batch (highest score)
        golden_batch_id = max(composite_scores, key=composite_scores.get)
        
        # Create result
        result = GoldenBatchResult(
            golden_batch_id=golden_batch_id,
            scores=composite_scores,
            criteria_weights=quality_criteria,
            individual_scores=individual_scores,
            timestamp=datetime.utcnow().isoformat()
        )
        
        # Audit logging
        if self.audit_logger:
            await self.audit_logger.log(
                action='golden_batch_identification',
                entity_type='batch',
                entity_id=golden_batch_id,
                details={
                    'candidate_batches': candidate_batches,
                    'criteria_weights': quality_criteria,
                    'composite_scores': composite_scores
                }
            )
        
        return result
    
    async def multivariate_analysis(
        self,
        batch_id: str,
        variables: list[str],
        n_components: int = 3,
        include_pls: bool = False,
        target_variable: Optional[str] = None
    ) -> MVAResults:
        """
        Perform PCA and optional PLS multivariate analysis.
        
        Args:
            batch_id: Batch identifier
            variables: List of process parameters for analysis
            n_components: Number of principal components (default 3)
            include_pls: Whether to perform PLS regression
            target_variable: Required if include_pls=True (e.g., 'final_titer_g_l')
        
        Returns:
            MVAResults with PCA scores, loadings, explained variance, and optional PLS
        
        Raises:
            ValueError: If invalid parameters
            BatchNotFoundError: If batch doesn't exist
            InsufficientDataError: If not enough data points
        """
        # Validate inputs
        if len(variables) < 3:
            raise ValueError(
                f"At least 3 variables required for PCA, got {len(variables)}"
            )
        
        if n_components > len(variables):
            raise ValueError(
                f"n_components ({n_components}) cannot exceed number of variables ({len(variables)})"
            )
        
        if include_pls and target_variable is None:
            raise ValueError("target_variable is required when include_pls=True")
        
        # Verify batch exists
        batch = await self.db_session.get(Batch, batch_id)
        if batch is None:
            raise BatchNotFoundError(batch_id)
        
        # Query data for all variables
        data_dict = {}
        for variable in variables:
            query = select(ProcessData).where(
                ProcessData.batch_id == batch_id,
                ProcessData.parameter_name == variable
            ).order_by(ProcessData.time)
            
            result = await self.db_session.execute(query)
            data_points = result.scalars().all()
            
            if not data_points:
                raise InsufficientDataError(
                    operation=f"multivariate analysis for {variable}",
                    required=1,
                    available=0
                )
            
            data_dict[variable] = [dp.parameter_value for dp in data_points]
        
        # Create DataFrame
        # Ensure all variables have same length by truncating to minimum
        min_length = min(len(v) for v in data_dict.values())
        for var in data_dict:
            data_dict[var] = data_dict[var][:min_length]
        
        df = pd.DataFrame(data_dict)
        
        if len(df) < n_components:
            raise InsufficientDataError(
                operation="PCA",
                required=n_components,
                available=len(df)
            )
        
        # Standardize data before PCA (zero mean, unit variance)
        scaler = StandardScaler()
        df_scaled = scaler.fit_transform(df)

        # Perform PCA
        pca = PCA(n_components=n_components, random_state=42)
        pca_scores = pca.fit_transform(df_scaled)
        pca_loadings = pca.components_.T
        explained_variance = pca.explained_variance_ratio_
        
        # Perform PLS if requested
        pls_coefficients = None
        if include_pls and target_variable:
            # Get target variable data
            if target_variable == 'final_titer_g_l':
                y = np.array([batch.final_titer_g_l] * len(df))
            elif target_variable == 'final_viability_pct':
                y = np.array([batch.final_viability_pct] * len(df))
            else:
                # Query from process_data
                query = select(ProcessData).where(
                    ProcessData.batch_id == batch_id,
                    ProcessData.parameter_name == target_variable
                ).order_by(ProcessData.time)
                
                result = await self.db_session.execute(query)
                target_data = result.scalars().all()
                
                if target_data:
                    y = np.array([dp.parameter_value for dp in target_data[:min_length]])
                else:
                    y = np.zeros(len(df))
            
            # Fit PLS
            pls_n_components = min(n_components, len(variables), len(df))
            pls = PLSRegression(n_components=pls_n_components)
            import warnings
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                try:
                    pls.fit(df, y)
                    pls_coefficients = pls.coef_.flatten().tolist()
                except StopIteration:
                    # y is constant — PLS is degenerate; return zero coefficients
                    pls_coefficients = [0.0] * len(variables)
        
        # Create result (convert numpy arrays to lists for JSON serialization)
        result = MVAResults(
            pca_scores=pca_scores.tolist(),
            pca_loadings=pca_loadings.tolist(),
            explained_variance=explained_variance.tolist(),
            pls_coefficients=pls_coefficients,
            feature_names=variables,
            timestamp=datetime.utcnow().isoformat()
        )
        
        # Audit logging
        if self.audit_logger:
            await self.audit_logger.log(
                action='multivariate_analysis',
                entity_type='batch',
                entity_id=batch_id,
                details={
                    'variables': variables,
                    'n_components': n_components,
                    'include_pls': include_pls,
                    'target_variable': target_variable,
                    'explained_variance': explained_variance.tolist()
                }
            )
        
        return result
    
    async def multivariate_batch_evolution(
        self,
        batch_id: str,
        window_hours: int = 24
    ) -> pd.DataFrame:
        """
        Track PCA scores over time through batch lifecycle.
        
        Args:
            batch_id: Batch identifier
            window_hours: Rolling window for PCA calculation
        
        Returns:
            DataFrame with columns: time, PC1, PC2, PC3, deviation_from_golden
        """
        # Verify batch exists
        batch = await self.db_session.get(Batch, batch_id)
        if batch is None:
            raise BatchNotFoundError(batch_id)
        
        # Query all process data for batch
        query = select(ProcessData).where(
            ProcessData.batch_id == batch_id
        ).order_by(ProcessData.time)
        
        result = await self.db_session.execute(query)
        data_points = result.scalars().all()
        
        if not data_points:
            raise InsufficientDataError(
                operation="batch evolution tracking",
                required=1,
                available=0
            )
        
        # Convert to DataFrame
        df = pd.DataFrame([
            {
                'time': dp.time,
                'parameter_name': dp.parameter_name,
                'parameter_value': dp.parameter_value
            }
            for dp in data_points
        ])
        
        # Pivot to wide format
        df_pivot = df.pivot(index='time', columns='parameter_name', values='parameter_value')
        
        # Drop all-NaN columns and fill remaining NaN
        df_pivot = df_pivot.dropna(axis=1, how='all')
        df_pivot = df_pivot.ffill().bfill()

        n_features = df_pivot.shape[1]
        if n_features < 3:
            return pd.DataFrame(columns=['time', 'PC1', 'PC2', 'PC3', 'deviation_from_golden'])

        window_size = window_hours  # Assuming hourly data
        n_components = min(3, n_features, window_size - 1)

        evolution_data = []
        for i in range(len(df_pivot)):
            time_point = df_pivot.index[i]
            if i < window_size:
                evolution_data.append({
                    'time': time_point,
                    'PC1': 0.0,
                    'PC2': 0.0,
                    'PC3': 0.0,
                    'deviation_from_golden': 0.0
                })
            else:
                window = df_pivot.iloc[i - window_size:i]
                scaler = StandardScaler()
                window_scaled = scaler.fit_transform(window)

                pca = PCA(n_components=n_components, random_state=42)
                pca_scores = pca.fit_transform(window_scaled)

                last_scores = pca_scores[-1]
                pc1 = float(last_scores[0]) if len(last_scores) > 0 else 0.0
                pc2 = float(last_scores[1]) if len(last_scores) > 1 else 0.0
                pc3 = float(last_scores[2]) if len(last_scores) > 2 else 0.0

                deviation = float(np.sqrt(pc1 ** 2 + pc2 ** 2 + pc3 ** 2))

                evolution_data.append({
                    'time': time_point,
                    'PC1': pc1,
                    'PC2': pc2,
                    'PC3': pc3,
                    'deviation_from_golden': deviation
                })
        
        result_df = pd.DataFrame(evolution_data)
        
        # Audit logging
        if self.audit_logger:
            await self.audit_logger.log(
                action='batch_evolution_tracking',
                entity_type='batch',
                entity_id=batch_id,
                details={
                    'window_hours': window_hours,
                    'data_points': len(result_df)
                }
            )
        
        return result_df

    async def multivariate_analysis_incremental(
        self,
        batch_id: str,
        variables: list[str],
        n_components: int = 3,
        batch_size: int = 1_000,
    ) -> MVAResults:
        """PCA using IncrementalPCA for large datasets.

        Suitable when the number of rows exceeds the configurable threshold
        (default 10 000).  Data is fed to ``IncrementalPCA.partial_fit`` in
        chunks of ``batch_size`` rows, keeping memory usage bounded.

        Args:
            batch_id: Batch identifier.
            variables: Process parameters for analysis.
            n_components: Number of principal components (default 3).
            batch_size: Rows per ``partial_fit`` call (default 1 000).

        Returns:
            MVAResults with PCA scores, loadings, explained variance.
        """
        if len(variables) < 3:
            raise ValueError(
                f"At least 3 variables required for PCA, got {len(variables)}"
            )
        if n_components > len(variables):
            raise ValueError(
                f"n_components ({n_components}) cannot exceed number of variables ({len(variables)})"
            )

        # Verify batch exists
        batch = await self.db_session.get(Batch, batch_id)
        if batch is None:
            raise BatchNotFoundError(batch_id)

        # Query data for all variables
        data_dict: dict[str, list[float]] = {}
        for variable in variables:
            query = select(ProcessData).where(
                ProcessData.batch_id == batch_id,
                ProcessData.parameter_name == variable,
            ).order_by(ProcessData.time)

            result = await self.db_session.execute(query)
            data_points = result.scalars().all()

            if not data_points:
                raise InsufficientDataError(
                    operation=f"incremental PCA for {variable}",
                    required=1,
                    available=0,
                )
            data_dict[variable] = [dp.parameter_value for dp in data_points]

        # Align lengths
        min_length = min(len(v) for v in data_dict.values())
        for var in data_dict:
            data_dict[var] = data_dict[var][:min_length]

        df = pd.DataFrame(data_dict)

        if len(df) < n_components:
            raise InsufficientDataError(
                operation="IncrementalPCA",
                required=n_components,
                available=len(df),
            )

        # Standardise
        scaler = StandardScaler()
        df_scaled = scaler.fit_transform(df)

        # Fit IncrementalPCA in chunks
        ipca = IncrementalPCA(n_components=n_components)
        for start in range(0, len(df_scaled), batch_size):
            chunk = df_scaled[start : start + batch_size]
            if len(chunk) >= n_components:
                ipca.partial_fit(chunk)

        pca_scores = ipca.transform(df_scaled)
        pca_loadings = ipca.components_.T
        explained_variance = ipca.explained_variance_ratio_

        result = MVAResults(
            pca_scores=pca_scores.tolist(),
            pca_loadings=pca_loadings.tolist(),
            explained_variance=explained_variance.tolist(),
            pls_coefficients=None,
            feature_names=variables,
            timestamp=datetime.utcnow().isoformat(),
        )

        if self.audit_logger:
            await self.audit_logger.log(
                action="multivariate_analysis_incremental",
                entity_type="batch",
                entity_id=batch_id,
                details={
                    "variables": variables,
                    "n_components": n_components,
                    "batch_size": batch_size,
                    "data_rows": len(df),
                    "explained_variance": explained_variance.tolist(),
                },
            )

        return result


    async def multivariate_analysis_incremental(
        self,
        batch_id: str,
        variables: list[str],
        n_components: int = 3,
        batch_size: int = 1_000,
    ) -> MVAResults:
        """PCA using IncrementalPCA for large datasets.

        Suitable when the number of rows exceeds the configurable threshold
        (default 10 000).  Data is fed to ``IncrementalPCA.partial_fit`` in
        chunks of ``batch_size`` rows, keeping memory usage bounded.

        Args:
            batch_id: Batch identifier.
            variables: Process parameters for analysis.
            n_components: Number of principal components (default 3).
            batch_size: Rows per ``partial_fit`` call (default 1 000).

        Returns:
            MVAResults with PCA scores, loadings, explained variance.
        """
        if len(variables) < 3:
            raise ValueError(
                f"At least 3 variables required for PCA, got {len(variables)}"
            )
        if n_components > len(variables):
            raise ValueError(
                f"n_components ({n_components}) cannot exceed number of variables ({len(variables)})"
            )

        # Verify batch exists
        batch = await self.db_session.get(Batch, batch_id)
        if batch is None:
            raise BatchNotFoundError(batch_id)

        # Query data for all variables
        data_dict: dict[str, list[float]] = {}
        for variable in variables:
            query = select(ProcessData).where(
                ProcessData.batch_id == batch_id,
                ProcessData.parameter_name == variable,
            ).order_by(ProcessData.time)

            result = await self.db_session.execute(query)
            data_points = result.scalars().all()

            if not data_points:
                raise InsufficientDataError(
                    operation=f"incremental PCA for {variable}",
                    required=1,
                    available=0,
                )
            data_dict[variable] = [dp.parameter_value for dp in data_points]

        # Align lengths
        min_length = min(len(v) for v in data_dict.values())
        for var in data_dict:
            data_dict[var] = data_dict[var][:min_length]

        df = pd.DataFrame(data_dict)

        if len(df) < n_components:
            raise InsufficientDataError(
                operation="IncrementalPCA",
                required=n_components,
                available=len(df),
            )

        # Standardise
        scaler = StandardScaler()
        df_scaled = scaler.fit_transform(df)

        # Fit IncrementalPCA in chunks
        ipca = IncrementalPCA(n_components=n_components)
        for start in range(0, len(df_scaled), batch_size):
            chunk = df_scaled[start : start + batch_size]
            if len(chunk) >= n_components:
                ipca.partial_fit(chunk)

        pca_scores = ipca.transform(df_scaled)
        pca_loadings = ipca.components_.T
        explained_variance = ipca.explained_variance_ratio_

        result = MVAResults(
            pca_scores=pca_scores.tolist(),
            pca_loadings=pca_loadings.tolist(),
            explained_variance=explained_variance.tolist(),
            pls_coefficients=None,
            feature_names=variables,
            timestamp=datetime.utcnow().isoformat(),
        )

        if self.audit_logger:
            await self.audit_logger.log(
                action="multivariate_analysis_incremental",
                entity_type="batch",
                entity_id=batch_id,
                details={
                    "variables": variables,
                    "n_components": n_components,
                    "batch_size": batch_size,
                    "data_rows": len(df),
                    "explained_variance": explained_variance.tolist(),
                },
            )

        return result

