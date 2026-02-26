# Design Document: Batch Analytics Engine (M1.2)

## Overview

The Batch Analytics Engine is the core analytical component of the BioproSense bioprocess data analytics platform, providing GMP-compliant batch comparison, golden batch identification, multivariate analysis, and statistical process control capabilities. This module processes time-series data from bioreactor batches stored in TimescaleDB, enabling manufacturing teams to compare batch performance, identify optimal reference batches, detect process deviations, and perform root cause analysis. The engine supports 2-20 batch comparisons with graceful handling of missing data points, implements all 8 Western Electric SPC rules, and ensures full audit trail compliance per 21 CFR Part 11 requirements.

The module builds on the completed M1.1 Data Ingestion Layer, which provides validated sensor data via OPC-UA → Kafka → TimescaleDB pipeline. All analytics operations are deterministic, JSON-serializable for API responses, and logged to the immutable audit trail.

## Architecture

The Batch Analytics Engine follows a layered architecture with clear separation between data access, analytics computation, and presentation layers:

```mermaid
graph TD
    A[FastAPI Endpoints] --> B[BatchAnalyzer]
    A --> C[SPCChartGenerator]
    B --> D[TimeSeriesUtils]
    B --> E[CorrelationAnalyzer]
    C --> D
    D --> F[TimescaleDB]
    B --> F
    C --> F
    E --> F
    B --> G[scikit-learn PCA/PLS]
    B --> H[AuditLogger]
    C --> H
    
    style B fill:#e1f5ff
    style C fill:#e1f5ff
    style D fill:#fff4e1
    style E fill:#fff4e1
    style F fill:#f0f0f0
    style G fill:#f0f0f0
    style H fill:#ffe1e1
```

## Main Algorithm/Workflow

```mermaid
sequenceDiagram
    participant API as FastAPI Endpoint
    participant BA as BatchAnalyzer
    participant TSU as TimeSeriesUtils
    participant DB as TimescaleDB
    participant PCA as scikit-learn
    participant Audit as AuditLogger
    
    API->>BA: compare_batches(batch_ids, metrics)
    BA->>DB: Query process_data for batches
    DB-->>BA: Raw time-series data
    BA->>TSU: align_timeseries(data)
    TSU-->>BA: Aligned DataFrame
    BA->>Audit: Log comparison operation
    BA-->>API: ComparisonResult
    
    API->>BA: identify_golden_batch(candidates)
    BA->>DB: Query quality metrics
    DB-->>BA: Batch quality data
    BA->>BA: Calculate composite scores
    BA->>Audit: Log golden batch selection
    BA-->>API: Golden batch_id + scores
    
    API->>BA: multivariate_analysis(batch_id)
    BA->>DB: Query multivariate data
    DB-->>BA: Parameter matrix
    BA->>PCA: fit_transform(data)
    PCA-->>BA: Scores, loadings, variance
    BA->>Audit: Log MVA operation
    BA-->>API: MVAResults
```


## Components and Interfaces

### Component 1: BatchAnalyzer

**Purpose**: Core analytics engine providing batch comparison, golden batch identification, multivariate analysis, and deviation scoring capabilities.

**Interface**:
```python
from typing import List, Dict, Optional
from dataclasses import dataclass
import pandas as pd
import numpy as np

@dataclass
class ComparisonResult:
    """Result of batch comparison operation"""
    aligned_data: pd.DataFrame  # Multi-index: (time, batch_id), columns: metrics
    reference_batch: str
    deviation_scores: Dict[str, float]  # batch_id -> deviation score
    alignment_method: str  # 'dtw' or 'interpolation'
    timestamp: str

@dataclass
class GoldenBatchResult:
    """Result of golden batch identification"""
    golden_batch_id: str
    scores: Dict[str, float]  # batch_id -> composite score
    criteria_weights: Dict[str, float]  # criterion -> weight
    individual_scores: Dict[str, Dict[str, float]]  # batch_id -> {criterion -> score}
    timestamp: str

@dataclass
class MVAResults:
    """Multivariate analysis results"""
    pca_scores: np.ndarray  # Shape: (n_samples, n_components)
    pca_loadings: np.ndarray  # Shape: (n_features, n_components)
    explained_variance: np.ndarray
    pls_coefficients: Optional[np.ndarray]
    feature_names: List[str]
    timestamp: str

class BatchAnalyzer:
    """Core batch analytics engine for bioprocess data"""
    
    def __init__(self, db_session, audit_logger):
        """
        Initialize BatchAnalyzer with database session and audit logger.
        
        Args:
            db_session: SQLAlchemy async session
            audit_logger: AuditLogger instance for GMP compliance
        """
        pass
    
    def compare_batches(
        self,
        batch_ids: List[str],
        metrics: List[str],
        reference_batch: Optional[str] = None,
        alignment_method: str = 'interpolation'
    ) -> ComparisonResult:
        """
        Compare multiple batches across specified metrics with time-series alignment.
        
        Args:
            batch_ids: List of 2-20 batch identifiers
            metrics: List of parameter names (e.g., ['pH', 'DO', 'temperature'])
            reference_batch: Optional reference batch_id (defaults to first batch)
            alignment_method: 'dtw' or 'interpolation'
        
        Returns:
            ComparisonResult with aligned time-series data and deviation scores
        
        Raises:
            ValueError: If batch_ids length not in [2, 20] or invalid metrics
            BatchNotFoundError: If any batch_id doesn't exist
        """
        pass
    
    def identify_golden_batch(
        self,
        candidate_batches: List[str],
        quality_criteria: Optional[Dict[str, float]] = None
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
        """
        pass
    
    def multivariate_analysis(
        self,
        batch_id: str,
        variables: List[str],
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
        """
        pass
    
    def calculate_deviation_score(
        self,
        batch_id: str,
        reference_batch: str,
        variables: Optional[List[str]] = None
    ) -> Dict[str, float]:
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
        pass
    
    def multivariate_batch_evolution(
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
        pass
```

**Responsibilities**:
- Query and aggregate time-series data from TimescaleDB process_data hypertable
- Align variable-length batch time-series using DTW or interpolation
- Compute composite quality scores for golden batch identification
- Perform dimensionality reduction via PCA/PLS using scikit-learn
- Calculate normalized deviation scores in multivariate space
- Log all operations to audit trail with user context and timestamps


### Component 2: SPCChartGenerator

**Purpose**: Generate Statistical Process Control charts with Western Electric rules violation detection and Plotly visualizations.

**Interface**:
```python
from typing import List, Dict, Tuple
from dataclasses import dataclass
import plotly.graph_objects as go

@dataclass
class ControlLimits:
    """Control limits for SPC chart"""
    ucl: float  # Upper control limit
    lcl: float  # Lower control limit
    center_line: float  # Process mean
    sigma: float  # Process standard deviation

@dataclass
class SPCViolation:
    """Western Electric rule violation"""
    rule_number: int  # 1-8
    rule_description: str
    violation_indices: List[int]  # Indices in data array where violation occurs
    timestamps: List[str]
    severity: str  # 'critical', 'warning', 'info'

@dataclass
class SPCChartResult:
    """Complete SPC chart with violations"""
    figure: go.Figure  # Plotly figure object
    control_limits: ControlLimits
    violations: List[SPCViolation]
    data_points: int
    parameter_name: str
    batch_id: str

class SPCChartGenerator:
    """Statistical Process Control chart generator with Western Electric rules"""
    
    def __init__(self, audit_logger):
        """
        Initialize SPC generator with audit logger.
        
        Args:
            audit_logger: AuditLogger instance
        """
        pass
    
    def generate_chart(
        self,
        batch_id: str,
        parameter_name: str,
        data: pd.Series,
        reference_limits: Optional[ControlLimits] = None
    ) -> SPCChartResult:
        """
        Generate SPC chart with Western Electric rules applied.
        
        Args:
            batch_id: Batch identifier
            parameter_name: Process parameter (e.g., 'pH', 'DO')
            data: Time-indexed series of parameter values
            reference_limits: Optional pre-computed limits (else computed from data)
        
        Returns:
            SPCChartResult with Plotly figure and detected violations
        """
        pass
    
    def calculate_control_limits(
        self,
        data: pd.Series,
        sigma_multiplier: float = 3.0
    ) -> ControlLimits:
        """
        Calculate UCL, LCL, and center line from data.
        
        Args:
            data: Time-series data
            sigma_multiplier: Number of standard deviations for limits (default 3.0)
        
        Returns:
            ControlLimits dataclass
        """
        pass
    
    def detect_violations(
        self,
        data: pd.Series,
        limits: ControlLimits
    ) -> List[SPCViolation]:
        """
        Apply all 8 Western Electric rules to detect violations.
        
        Rules:
        1. One point beyond 3σ from center line
        2. Nine consecutive points on same side of center line
        3. Six consecutive points all increasing or decreasing
        4. Fourteen consecutive points alternating up and down
        5. Two out of three consecutive points beyond 2σ (same side)
        6. Four out of five consecutive points beyond 1σ (same side)
        7. Fifteen consecutive points within 1σ of center line
        8. Eight consecutive points beyond 1σ from center line (either side)
        
        Args:
            data: Time-series data
            limits: Control limits
        
        Returns:
            List of detected violations
        """
        pass
```

**Responsibilities**:
- Compute control limits (UCL, LCL) using 3-sigma or custom multipliers
- Implement all 8 Western Electric violation detection rules
- Generate interactive Plotly charts with violation markers
- Classify violations by severity (critical/warning/info)
- Log SPC chart generation and violations to audit trail


### Component 3: TimeSeriesUtils

**Purpose**: Utility functions for time-series alignment, normalization, and preprocessing.

**Interface**:
```python
from typing import List, Tuple, Literal
import pandas as pd
import numpy as np

class TimeSeriesUtils:
    """Time-series alignment and normalization utilities"""
    
    @staticmethod
    def align_timeseries_dtw(
        reference: pd.Series,
        target: pd.Series,
        window_size: Optional[int] = None
    ) -> Tuple[pd.Series, float]:
        """
        Align target time-series to reference using Dynamic Time Warping.
        
        Args:
            reference: Reference time-series (indexed by time)
            target: Target time-series to align
            window_size: Optional Sakoe-Chiba band constraint
        
        Returns:
            Tuple of (aligned_target_series, dtw_distance)
        """
        pass
    
    @staticmethod
    def align_timeseries_interpolation(
        dataframes: List[pd.DataFrame],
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
        """
        pass
    
    @staticmethod
    def normalize_minmax(
        data: pd.DataFrame,
        feature_range: Tuple[float, float] = (0, 1)
    ) -> pd.DataFrame:
        """
        Min-max normalization to specified range.
        
        Args:
            data: DataFrame to normalize
            feature_range: Target range (default [0, 1])
        
        Returns:
            Normalized DataFrame
        """
        pass
    
    @staticmethod
    def normalize_zscore(
        data: pd.DataFrame,
        reference_stats: Optional[Dict[str, Tuple[float, float]]] = None
    ) -> pd.DataFrame:
        """
        Z-score normalization (standardization).
        
        Args:
            data: DataFrame to normalize
            reference_stats: Optional dict of {column: (mean, std)} for reference-based normalization
        
        Returns:
            Standardized DataFrame
        """
        pass
    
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
        """
        pass
```

**Responsibilities**:
- Implement DTW-based time-series alignment for variable-length batches
- Provide interpolation-based alignment to common time grid
- Offer multiple normalization strategies (min-max, z-score)
- Handle missing data points gracefully with configurable strategies
- Ensure all operations are deterministic and reproducible


### Component 4: CorrelationAnalyzer

**Purpose**: Compute correlation matrices and identify relationships between process parameters for root cause analysis.

**Interface**:
```python
from typing import List, Dict, Tuple
import pandas as pd

@dataclass
class CorrelationResult:
    """Correlation analysis results"""
    pearson_matrix: pd.DataFrame
    spearman_matrix: pd.DataFrame
    significant_correlations: List[Tuple[str, str, float]]  # (param1, param2, correlation)
    quality_correlations: Dict[str, float]  # parameter -> correlation with quality outcome
    timestamp: str

class CorrelationAnalyzer:
    """Correlation analysis for root cause investigation"""
    
    def __init__(self, audit_logger):
        """
        Initialize correlation analyzer.
        
        Args:
            audit_logger: AuditLogger instance
        """
        pass
    
    def compute_correlation_matrix(
        self,
        batch_id: str,
        parameters: List[str],
        method: Literal['pearson', 'spearman', 'both'] = 'both',
        significance_threshold: float = 0.7
    ) -> CorrelationResult:
        """
        Compute correlation matrix between process parameters.
        
        Args:
            batch_id: Batch identifier
            parameters: List of parameter names
            method: Correlation method
            significance_threshold: Threshold for highlighting (|r| > threshold)
        
        Returns:
            CorrelationResult with matrices and significant correlations
        """
        pass
    
    def identify_quality_drivers(
        self,
        batch_ids: List[str],
        quality_metric: str = 'final_titer_g_l',
        min_correlation: float = 0.5
    ) -> Dict[str, float]:
        """
        Identify process parameters most correlated with quality outcomes.
        
        Args:
            batch_ids: List of batches for analysis
            quality_metric: Target quality metric
            min_correlation: Minimum |r| to include in results
        
        Returns:
            Dict of {parameter: correlation_coefficient} sorted by absolute value
        """
        pass
```

**Responsibilities**:
- Calculate Pearson and Spearman correlation matrices
- Identify statistically significant correlations (|r| > threshold)
- Correlate process parameters with quality outcomes for root cause analysis
- Support multi-batch correlation analysis
- Log all correlation analyses to audit trail


## Data Models

### Model 1: BatchRecord

```python
from sqlalchemy import Column, String, Float, DateTime, Enum
from sqlalchemy.ext.declarative import declarative_base
from datetime import datetime
import enum

Base = declarative_base()

class QualityStatus(enum.Enum):
    PENDING = "pending"
    RELEASED = "released"
    REJECTED = "rejected"

class BatchRecord(Base):
    """SQLAlchemy model for batches table"""
    __tablename__ = 'batches'
    
    batch_id = Column(String(50), primary_key=True)
    product = Column(String(100), nullable=False)
    start_date = Column(DateTime, nullable=False)
    end_date = Column(DateTime, nullable=True)
    facility = Column(String(50), nullable=False)
    bioreactor_id = Column(String(50), nullable=False)
    scale_liters = Column(Float, nullable=False)
    final_titer_g_l = Column(Float, nullable=True)
    final_viability_pct = Column(Float, nullable=True)
    quality_status = Column(Enum(QualityStatus), default=QualityStatus.PENDING)
    created_at = Column(DateTime, default=datetime.utcnow)
```

**Validation Rules**:
- batch_id: Must match pattern `[A-Z]{3}-\d{4}-\d{3}` (e.g., "BIO-2024-001")
- scale_liters: Must be in [50, 500, 2000, 10000] (standard bioreactor sizes)
- final_titer_g_l: If present, must be > 0 and < 20 (typical mAb range)
- final_viability_pct: If present, must be in [0, 100]
- start_date: Must be before end_date if end_date is set

### Model 2: ProcessDataPoint

```python
from sqlalchemy import Column, String, Float, DateTime, ForeignKey, Index
from datetime import datetime

class ProcessDataPoint(Base):
    """SQLAlchemy model for process_data hypertable"""
    __tablename__ = 'process_data'
    
    time = Column(DateTime, primary_key=True, nullable=False)
    batch_id = Column(String(50), ForeignKey('batches.batch_id'), primary_key=True)
    parameter_name = Column(String(50), primary_key=True, nullable=False)
    parameter_value = Column(Float, nullable=False)
    unit = Column(String(20), nullable=False)
    data_source = Column(String(50), nullable=False)
    checksum = Column(String(64), nullable=False)  # SHA-256 for data integrity
    
    __table_args__ = (
        Index('idx_pd_batch', 'batch_id', 'time'),
        Index('idx_pd_param', 'parameter_name', 'time'),
    )
```

**Validation Rules**:
- parameter_name: Must be in allowed vocabulary (pH, DO, temperature, glucose, lactate, VCD, titer, etc.)
- parameter_value: Range validation per parameter:
  - pH: [6.5, 7.5]
  - DO: [20, 80] (percent)
  - temperature: [35, 38] (Celsius)
  - glucose: [0, 20] (g/L)
  - lactate: [0, 5] (g/L)
  - VCD: [0, 30] (million cells/mL)
- checksum: Must be valid SHA-256 hex string (64 characters)
- time: Must be within batch start_date and end_date range

### Model 3: AuditLogEntry

```python
from sqlalchemy import Column, BigInteger, String, DateTime, JSON
from sqlalchemy.dialects.postgresql import JSONB
from datetime import datetime

class AuditLogEntry(Base):
    """Immutable audit trail for GMP compliance"""
    __tablename__ = 'audit_log'
    
    id = Column(BigInteger, primary_key=True, autoincrement=True)
    event_time = Column(DateTime, default=datetime.utcnow, nullable=False)
    user_id = Column(String(100), nullable=False)
    action = Column(String(100), nullable=False)
    entity_type = Column(String(50), nullable=False)
    entity_id = Column(String(100), nullable=False)
    details = Column(JSONB, nullable=False)
    ip_address = Column(String(45), nullable=True)
```

**Validation Rules**:
- action: Must be in allowed vocabulary (batch_comparison, golden_batch_identification, multivariate_analysis, spc_chart_generation, etc.)
- entity_type: Must be in ['batch', 'analysis', 'report', 'model_prediction']
- details: Must be valid JSON with required keys per action type
- Immutability: No UPDATE or DELETE operations allowed (enforced at DB level)


## Algorithmic Pseudocode

### Main Processing Algorithm: Batch Comparison

```python
ALGORITHM compare_batches(batch_ids, metrics, reference_batch, alignment_method)
INPUT: 
  - batch_ids: List[str] of length 2-20
  - metrics: List[str] of parameter names
  - reference_batch: Optional[str]
  - alignment_method: str in {'dtw', 'interpolation'}
OUTPUT: 
  - ComparisonResult with aligned data and deviation scores

PRECONDITIONS:
  - 2 <= len(batch_ids) <= 20
  - All batch_ids exist in batches table
  - All metrics exist in parameter vocabulary
  - reference_batch is None or in batch_ids

POSTCONDITIONS:
  - Returns ComparisonResult with aligned_data having consistent time index
  - All deviation_scores are non-negative floats
  - Operation logged to audit_log table
  - No mutations to input data

BEGIN
  // Step 1: Validate inputs
  ASSERT 2 <= len(batch_ids) <= 20
  ASSERT all(batch_exists(bid) for bid in batch_ids)
  ASSERT all(metric_valid(m) for m in metrics)
  
  IF reference_batch IS None THEN
    reference_batch ← batch_ids[0]
  END IF
  
  // Step 2: Query time-series data from TimescaleDB
  raw_data ← {}
  FOR each batch_id IN batch_ids DO
    FOR each metric IN metrics DO
      query ← SELECT time, parameter_value 
              FROM process_data 
              WHERE batch_id = batch_id AND parameter_name = metric
              ORDER BY time
      raw_data[(batch_id, metric)] ← execute_query(query)
    END FOR
  END FOR
  
  // Step 3: Handle missing values
  FOR each (batch_id, metric) IN raw_data.keys() DO
    raw_data[(batch_id, metric)] ← handle_missing_values(
      raw_data[(batch_id, metric)],
      strategy='interpolate',
      max_gap_minutes=30
    )
  END FOR
  
  // Step 4: Align time-series
  IF alignment_method = 'dtw' THEN
    aligned_data ← align_using_dtw(raw_data, reference_batch)
  ELSE IF alignment_method = 'interpolation' THEN
    aligned_data ← align_using_interpolation(raw_data)
  ELSE
    RAISE ValueError("Invalid alignment_method")
  END IF
  
  // Step 5: Calculate deviation scores
  deviation_scores ← {}
  FOR each batch_id IN batch_ids DO
    IF batch_id ≠ reference_batch THEN
      deviation_scores[batch_id] ← calculate_euclidean_distance(
        aligned_data[batch_id],
        aligned_data[reference_batch]
      )
    ELSE
      deviation_scores[batch_id] ← 0.0
    END IF
  END FOR
  
  // Step 6: Create result object
  result ← ComparisonResult(
    aligned_data=aligned_data,
    reference_batch=reference_batch,
    deviation_scores=deviation_scores,
    alignment_method=alignment_method,
    timestamp=current_timestamp()
  )
  
  // Step 7: Audit logging
  audit_log.create_entry(
    action='batch_comparison',
    entity_type='batch',
    entity_id=','.join(batch_ids),
    details={
      'metrics': metrics,
      'reference_batch': reference_batch,
      'alignment_method': alignment_method,
      'deviation_scores': deviation_scores
    }
  )
  
  ASSERT result.aligned_data IS NOT None
  ASSERT all(score >= 0 for score in result.deviation_scores.values())
  
  RETURN result
END
```

**Preconditions**:
- batch_ids list contains 2-20 valid batch identifiers
- All batches exist in database with process_data entries
- metrics list contains valid parameter names from vocabulary
- reference_batch is either None or present in batch_ids list

**Postconditions**:
- Returns ComparisonResult with non-null aligned_data DataFrame
- aligned_data has consistent time index across all batches
- deviation_scores contains non-negative values for all batches
- Audit log entry created with all operation details
- No side effects on database or input parameters

**Loop Invariants**:
- In data query loop: All previously queried (batch_id, metric) pairs have valid time-series data
- In missing value handling loop: All previously processed series have no gaps > max_gap_minutes
- In deviation calculation loop: All previously calculated scores are non-negative


### Golden Batch Identification Algorithm

```python
ALGORITHM identify_golden_batch(candidate_batches, quality_criteria)
INPUT:
  - candidate_batches: List[str] of batch identifiers
  - quality_criteria: Optional[Dict[str, float]] with criterion weights
OUTPUT:
  - GoldenBatchResult with golden_batch_id and scores

PRECONDITIONS:
  - len(candidate_batches) >= 2
  - All candidate_batches exist and have quality_status = 'released'
  - If quality_criteria provided, sum of weights = 1.0
  - All batches have final_titer_g_l and final_viability_pct values

POSTCONDITIONS:
  - Returns GoldenBatchResult with valid golden_batch_id
  - golden_batch_id is in candidate_batches
  - All scores are in range [0, 100]
  - Highest scoring batch is selected as golden batch
  - Operation logged to audit_log

BEGIN
  // Step 1: Set default criteria weights if not provided
  IF quality_criteria IS None THEN
    quality_criteria ← {
      'final_titer_g_l': 0.35,
      'final_viability_pct': 0.25,
      'process_stability': 0.20,
      'impurity_score': 0.20
    }
  END IF
  
  ASSERT abs(sum(quality_criteria.values()) - 1.0) < 0.001
  
  // Step 2: Query batch quality data
  batch_data ← {}
  FOR each batch_id IN candidate_batches DO
    query ← SELECT final_titer_g_l, final_viability_pct, quality_status
            FROM batches WHERE batch_id = batch_id
    batch_data[batch_id] ← execute_query(query)
    ASSERT batch_data[batch_id].quality_status = 'released'
  END FOR
  
  // Step 3: Calculate individual criterion scores (normalized 0-100)
  individual_scores ← {}
  
  FOR each batch_id IN candidate_batches DO
    scores ← {}
    
    // Titer score (higher is better)
    max_titer ← max(b.final_titer_g_l for b in batch_data.values())
    scores['final_titer_g_l'] ← (batch_data[batch_id].final_titer_g_l / max_titer) * 100
    
    // Viability score (higher is better)
    scores['final_viability_pct'] ← batch_data[batch_id].final_viability_pct
    
    // Process stability score (lower CV is better)
    cv ← calculate_process_variability(batch_id)
    scores['process_stability'] ← max(0, 100 - cv * 10)
    
    // Impurity score (lower impurities is better)
    impurity_total ← calculate_total_impurities(batch_id)
    max_impurity ← max(calculate_total_impurities(bid) for bid in candidate_batches)
    scores['impurity_score'] ← (1 - impurity_total / max_impurity) * 100
    
    individual_scores[batch_id] ← scores
  END FOR
  
  // Step 4: Calculate composite scores
  composite_scores ← {}
  FOR each batch_id IN candidate_batches DO
    score ← 0.0
    FOR each criterion, weight IN quality_criteria.items() DO
      score ← score + individual_scores[batch_id][criterion] * weight
    END FOR
    composite_scores[batch_id] ← score
  END FOR
  
  // Step 5: Identify golden batch (highest score)
  golden_batch_id ← argmax(composite_scores)
  
  // Step 6: Create result
  result ← GoldenBatchResult(
    golden_batch_id=golden_batch_id,
    scores=composite_scores,
    criteria_weights=quality_criteria,
    individual_scores=individual_scores,
    timestamp=current_timestamp()
  )
  
  // Step 7: Audit logging
  audit_log.create_entry(
    action='golden_batch_identification',
    entity_type='batch',
    entity_id=golden_batch_id,
    details={
      'candidate_batches': candidate_batches,
      'criteria_weights': quality_criteria,
      'composite_scores': composite_scores
    }
  )
  
  ASSERT result.golden_batch_id IN candidate_batches
  ASSERT all(0 <= score <= 100 for score in composite_scores.values())
  
  RETURN result
END
```

**Preconditions**:
- candidate_batches contains at least 2 batch identifiers
- All batches have quality_status = 'released' (passed QC)
- All batches have non-null final_titer_g_l and final_viability_pct
- If quality_criteria provided, weights sum to 1.0 (±0.001 tolerance)

**Postconditions**:
- Returns GoldenBatchResult with golden_batch_id from candidate_batches
- All composite scores are in range [0, 100]
- golden_batch_id has the highest composite score
- Audit log entry created with selection rationale
- Deterministic: same inputs always produce same golden_batch_id

**Loop Invariants**:
- In batch data query loop: All previously queried batches have valid quality data
- In individual score calculation loop: All previously calculated scores are in [0, 100]
- In composite score calculation loop: All previously calculated composite scores are weighted sums


### Western Electric Rules Detection Algorithm

```python
ALGORITHM detect_western_electric_violations(data, control_limits)
INPUT:
  - data: pd.Series of time-indexed parameter values
  - control_limits: ControlLimits with ucl, lcl, center_line, sigma
OUTPUT:
  - List[SPCViolation] of detected rule violations

PRECONDITIONS:
  - data is non-empty time-indexed series
  - control_limits has valid ucl, lcl, center_line, sigma values
  - ucl > center_line > lcl
  - sigma > 0

POSTCONDITIONS:
  - Returns list of SPCViolation objects
  - Each violation has valid rule_number (1-8), indices, and timestamps
  - No duplicate violations for same data point
  - All violation indices are valid indices in data

BEGIN
  violations ← []
  n ← len(data)
  
  // Calculate zone boundaries
  zone_1_upper ← center_line + sigma
  zone_1_lower ← center_line - sigma
  zone_2_upper ← center_line + 2 * sigma
  zone_2_lower ← center_line - 2 * sigma
  zone_3_upper ← ucl  // center_line + 3 * sigma
  zone_3_lower ← lcl  // center_line - 3 * sigma
  
  // Rule 1: One point beyond 3σ from center line
  FOR i ← 0 TO n-1 DO
    IF data[i] > zone_3_upper OR data[i] < zone_3_lower THEN
      violations.append(SPCViolation(
        rule_number=1,
        rule_description="One point beyond 3σ",
        violation_indices=[i],
        timestamps=[data.index[i]],
        severity='critical'
      ))
    END IF
  END FOR
  
  // Rule 2: Nine consecutive points on same side of center line
  FOR i ← 0 TO n-9 DO
    window ← data[i:i+9]
    IF all(x > center_line for x in window) OR all(x < center_line for x in window) THEN
      violations.append(SPCViolation(
        rule_number=2,
        rule_description="Nine consecutive points on same side",
        violation_indices=list(range(i, i+9)),
        timestamps=list(data.index[i:i+9]),
        severity='warning'
      ))
    END IF
  END FOR
  
  // Rule 3: Six consecutive points all increasing or decreasing
  FOR i ← 0 TO n-6 DO
    window ← data[i:i+6]
    IF is_monotonic_increasing(window) OR is_monotonic_decreasing(window) THEN
      violations.append(SPCViolation(
        rule_number=3,
        rule_description="Six consecutive points monotonic",
        violation_indices=list(range(i, i+6)),
        timestamps=list(data.index[i:i+6]),
        severity='warning'
      ))
    END IF
  END FOR
  
  // Rule 4: Fourteen consecutive points alternating up and down
  FOR i ← 0 TO n-14 DO
    window ← data[i:i+14]
    IF is_alternating(window) THEN
      violations.append(SPCViolation(
        rule_number=4,
        rule_description="Fourteen points alternating",
        violation_indices=list(range(i, i+14)),
        timestamps=list(data.index[i:i+14]),
        severity='info'
      ))
    END IF
  END FOR
  
  // Rule 5: Two out of three consecutive points beyond 2σ (same side)
  FOR i ← 0 TO n-3 DO
    window ← data[i:i+3]
    beyond_2sigma_upper ← sum(1 for x in window if x > zone_2_upper)
    beyond_2sigma_lower ← sum(1 for x in window if x < zone_2_lower)
    IF beyond_2sigma_upper >= 2 OR beyond_2sigma_lower >= 2 THEN
      violations.append(SPCViolation(
        rule_number=5,
        rule_description="Two of three beyond 2σ",
        violation_indices=list(range(i, i+3)),
        timestamps=list(data.index[i:i+3]),
        severity='warning'
      ))
    END IF
  END FOR
  
  // Rule 6: Four out of five consecutive points beyond 1σ (same side)
  FOR i ← 0 TO n-5 DO
    window ← data[i:i+5]
    beyond_1sigma_upper ← sum(1 for x in window if x > zone_1_upper)
    beyond_1sigma_lower ← sum(1 for x in window if x < zone_1_lower)
    IF beyond_1sigma_upper >= 4 OR beyond_1sigma_lower >= 4 THEN
      violations.append(SPCViolation(
        rule_number=6,
        rule_description="Four of five beyond 1σ",
        violation_indices=list(range(i, i+5)),
        timestamps=list(data.index[i:i+5]),
        severity='warning'
      ))
    END IF
  END FOR
  
  // Rule 7: Fifteen consecutive points within 1σ of center line
  FOR i ← 0 TO n-15 DO
    window ← data[i:i+15]
    IF all(zone_1_lower <= x <= zone_1_upper for x in window) THEN
      violations.append(SPCViolation(
        rule_number=7,
        rule_description="Fifteen points within 1σ",
        violation_indices=list(range(i, i+15)),
        timestamps=list(data.index[i:i+15]),
        severity='info'
      ))
    END IF
  END FOR
  
  // Rule 8: Eight consecutive points beyond 1σ from center line (either side)
  FOR i ← 0 TO n-8 DO
    window ← data[i:i+8]
    beyond_1sigma ← sum(1 for x in window if x > zone_1_upper OR x < zone_1_lower)
    IF beyond_1sigma = 8 THEN
      violations.append(SPCViolation(
        rule_number=8,
        rule_description="Eight points beyond 1σ",
        violation_indices=list(range(i, i+8)),
        timestamps=list(data.index[i:i+8]),
        severity='warning'
      ))
    END IF
  END FOR
  
  ASSERT all(v.rule_number IN [1,2,3,4,5,6,7,8] for v in violations)
  ASSERT all(all(0 <= idx < n for idx in v.violation_indices) for v in violations)
  
  RETURN violations
END
```

**Preconditions**:
- data is non-empty pandas Series with time index
- control_limits has valid ucl > center_line > lcl
- sigma > 0 (positive standard deviation)

**Postconditions**:
- Returns list of SPCViolation objects (may be empty)
- Each violation has rule_number in [1, 8]
- All violation_indices are valid indices in data
- Violations are ordered by first occurrence index
- No mutations to input data or control_limits

**Loop Invariants**:
- All previously detected violations have valid rule_numbers and indices
- All zone boundaries remain constant throughout execution
- Data series remains unchanged


## Key Functions with Formal Specifications

### Function 1: calculate_deviation_score()

```python
def calculate_deviation_score(
    batch_id: str,
    reference_batch: str,
    variables: Optional[List[str]] = None
) -> Dict[str, float]:
    """
    Calculate normalized Euclidean distance in multivariate space.
    
    Returns dict with 'overall_score' and per-parameter breakdown.
    """
    pass
```

**Preconditions:**
- `batch_id` and `reference_batch` exist in batches table
- Both batches have process_data entries for comparison
- If `variables` is provided, all variables exist in parameter vocabulary
- Both batches have overlapping time ranges for comparison

**Postconditions:**
- Returns dict with 'overall_score' key (float in [0, 100])
- Contains per-parameter scores for each variable
- Score = 0 if batch_id == reference_batch
- Score < 10 indicates batch within ±2σ of reference
- Score 10-30 indicates moderate deviation
- Score > 30 indicates significant deviation requiring investigation
- No side effects on database or input parameters

**Loop Invariants:** 
- For parameter distance calculation loop: All previously calculated distances are non-negative
- For normalization loop: All previously normalized scores are in [0, 100]

### Function 2: align_timeseries_interpolation()

```python
@staticmethod
def align_timeseries_interpolation(
    dataframes: List[pd.DataFrame],
    time_column: str = 'time',
    method: str = 'linear'
) -> pd.DataFrame:
    """
    Align multiple time-series to common time grid using interpolation.
    """
    pass
```

**Preconditions:**
- `dataframes` is non-empty list of DataFrames
- Each DataFrame has `time_column` with datetime values
- Each DataFrame has at least 2 time points
- `method` is in ['linear', 'cubic', 'nearest']
- All DataFrames have compatible column schemas (excluding time_column)

**Postconditions:**
- Returns single DataFrame with aligned time-series
- Output has common time index spanning union of all input time ranges
- All input dataframes' data is represented in output
- Interpolation method applied consistently across all series
- No extrapolation beyond original time ranges (NaN for out-of-range)
- Original dataframes remain unmodified

**Loop Invariants:**
- For each DataFrame being processed: All previously aligned series maintain their interpolated values
- Common time grid remains sorted in ascending order

### Function 3: compute_correlation_matrix()

```python
def compute_correlation_matrix(
    batch_id: str,
    parameters: List[str],
    method: Literal['pearson', 'spearman', 'both'] = 'both',
    significance_threshold: float = 0.7
) -> CorrelationResult:
    """
    Compute correlation matrix between process parameters.
    """
    pass
```

**Preconditions:**
- `batch_id` exists in batches table
- `parameters` list has at least 2 elements
- All parameters exist in process_data for the batch
- `method` is in ['pearson', 'spearman', 'both']
- `significance_threshold` is in [0, 1]
- Sufficient data points (n >= 30) for statistical validity

**Postconditions:**
- Returns CorrelationResult with correlation matrices
- Pearson matrix returned if method in ['pearson', 'both']
- Spearman matrix returned if method in ['spearman', 'both']
- All correlation values are in [-1, 1]
- Matrices are symmetric with diagonal = 1.0
- significant_correlations contains only |r| > significance_threshold
- Audit log entry created
- No mutations to database

**Loop Invariants:**
- For correlation calculation loop: All previously calculated correlations are in [-1, 1]
- Matrix symmetry maintained throughout construction


### Function 4: multivariate_analysis()

```python
def multivariate_analysis(
    batch_id: str,
    variables: List[str],
    n_components: int = 3,
    include_pls: bool = False,
    target_variable: Optional[str] = None
) -> MVAResults:
    """
    Perform PCA and optional PLS multivariate analysis.
    """
    pass
```

**Preconditions:**
- `batch_id` exists in batches table
- `variables` list has at least 3 elements (for meaningful PCA)
- All variables exist in process_data for the batch
- `n_components` <= len(variables)
- `n_components` >= 1
- If `include_pls` is True, `target_variable` must be provided
- If `include_pls` is True, `target_variable` must exist in batch quality data
- Sufficient data points for PCA (n_samples >= n_components)

**Postconditions:**
- Returns MVAResults with PCA scores, loadings, explained_variance
- pca_scores shape is (n_samples, n_components)
- pca_loadings shape is (n_features, n_components)
- explained_variance sums to <= 1.0
- If include_pls=True, pls_coefficients is not None
- Results are deterministic with fixed random_state
- All arrays are JSON-serializable (converted to lists in result)
- Audit log entry created
- No mutations to database

**Loop Invariants:**
- For PCA component calculation: All previously calculated components are orthogonal
- For explained variance: Cumulative variance is monotonically increasing

### Function 5: generate_chart()

```python
def generate_chart(
    batch_id: str,
    parameter_name: str,
    data: pd.Series,
    reference_limits: Optional[ControlLimits] = None
) -> SPCChartResult:
    """
    Generate SPC chart with Western Electric rules applied.
    """
    pass
```

**Preconditions:**
- `batch_id` exists in batches table
- `parameter_name` is valid parameter from vocabulary
- `data` is non-empty time-indexed Series with at least 20 points
- If `reference_limits` provided, ucl > center_line > lcl and sigma > 0
- `data` contains no NaN values (must be preprocessed)

**Postconditions:**
- Returns SPCChartResult with Plotly figure and violations
- figure is valid Plotly Figure object with control limit lines
- control_limits has valid ucl, lcl, center_line, sigma
- violations list contains all detected Western Electric rule violations
- Each violation has valid rule_number (1-8), indices, timestamps, severity
- Figure includes visual markers for all violations
- Audit log entry created with violation summary
- No mutations to input data

**Loop Invariants:**
- For violation detection: All previously detected violations have valid indices
- Control limits remain constant throughout violation detection


## Example Usage

```python
# Example 1: Basic batch comparison
from src.modules.bioprocess.analytics.batch_analyzer import BatchAnalyzer
from src.core.database import get_db_session
from src.core.audit import AuditLogger

async def compare_recent_batches():
    async with get_db_session() as session:
        audit_logger = AuditLogger(session)
        analyzer = BatchAnalyzer(session, audit_logger)
        
        batch_ids = ["BIO-2024-001", "BIO-2024-002", "BIO-2024-003"]
        metrics = ["pH", "DO", "temperature", "glucose", "VCD"]
        
        result = await analyzer.compare_batches(
            batch_ids=batch_ids,
            metrics=metrics,
            reference_batch="BIO-2024-001",
            alignment_method='interpolation'
        )
        
        print(f"Reference batch: {result.reference_batch}")
        print(f"Deviation scores: {result.deviation_scores}")
        print(f"Aligned data shape: {result.aligned_data.shape}")

# Example 2: Golden batch identification
async def find_golden_batch():
    async with get_db_session() as session:
        audit_logger = AuditLogger(session)
        analyzer = BatchAnalyzer(session, audit_logger)
        
        candidates = ["BIO-2024-001", "BIO-2024-002", "BIO-2024-003", 
                     "BIO-2024-004", "BIO-2024-005"]
        
        # Use custom quality criteria
        custom_criteria = {
            'final_titer_g_l': 0.40,
            'final_viability_pct': 0.30,
            'process_stability': 0.20,
            'impurity_score': 0.10
        }
        
        result = await analyzer.identify_golden_batch(
            candidate_batches=candidates,
            quality_criteria=custom_criteria
        )
        
        print(f"Golden batch: {result.golden_batch_id}")
        print(f"Composite scores: {result.scores}")
        print(f"Individual scores: {result.individual_scores[result.golden_batch_id]}")

# Example 3: Multivariate analysis with PCA
async def perform_mva():
    async with get_db_session() as session:
        audit_logger = AuditLogger(session)
        analyzer = BatchAnalyzer(session, audit_logger)
        
        result = await analyzer.multivariate_analysis(
            batch_id="BIO-2024-001",
            variables=["pH", "DO", "temperature", "glucose", "lactate", "VCD"],
            n_components=3,
            include_pls=True,
            target_variable="final_titer_g_l"
        )
        
        print(f"Explained variance: {result.explained_variance}")
        print(f"PCA scores shape: {result.pca_scores.shape}")
        print(f"PCA loadings shape: {result.pca_loadings.shape}")
        if result.pls_coefficients is not None:
            print(f"PLS coefficients: {result.pls_coefficients}")

# Example 4: SPC chart generation with violation detection
from src.modules.bioprocess.analytics.spc import SPCChartGenerator

async def generate_spc_chart():
    async with get_db_session() as session:
        audit_logger = AuditLogger(session)
        spc_gen = SPCChartGenerator(audit_logger)
        
        # Query data for specific parameter
        query = """
            SELECT time, parameter_value 
            FROM process_data 
            WHERE batch_id = 'BIO-2024-001' AND parameter_name = 'pH'
            ORDER BY time
        """
        data = pd.read_sql(query, session.connection(), index_col='time')
        
        result = await spc_gen.generate_chart(
            batch_id="BIO-2024-001",
            parameter_name="pH",
            data=data['parameter_value']
        )
        
        print(f"Control limits: UCL={result.control_limits.ucl}, "
              f"LCL={result.control_limits.lcl}")
        print(f"Violations detected: {len(result.violations)}")
        
        for violation in result.violations:
            print(f"Rule {violation.rule_number}: {violation.rule_description}")
            print(f"  Severity: {violation.severity}")
            print(f"  Timestamps: {violation.timestamps}")
        
        # Save figure
        result.figure.write_html("spc_chart_pH.html")

# Example 5: Deviation score calculation
async def calculate_deviation():
    async with get_db_session() as session:
        audit_logger = AuditLogger(session)
        analyzer = BatchAnalyzer(session, audit_logger)
        
        scores = await analyzer.calculate_deviation_score(
            batch_id="BIO-2024-005",
            reference_batch="BIO-2024-001",  # Golden batch
            variables=["pH", "DO", "temperature", "glucose", "lactate"]
        )
        
        print(f"Overall deviation score: {scores['overall_score']:.2f}")
        print("Per-parameter breakdown:")
        for param, score in scores.items():
            if param != 'overall_score':
                print(f"  {param}: {score:.2f}")
        
        if scores['overall_score'] < 10:
            print("Status: Within acceptable range (±2σ)")
        elif scores['overall_score'] < 30:
            print("Status: Moderate deviation - investigate")
        else:
            print("Status: Significant deviation - action required")

# Example 6: Correlation analysis for root cause investigation
from src.modules.bioprocess.analytics.correlation import CorrelationAnalyzer

async def analyze_correlations():
    async with get_db_session() as session:
        audit_logger = AuditLogger(session)
        corr_analyzer = CorrelationAnalyzer(audit_logger)
        
        result = await corr_analyzer.compute_correlation_matrix(
            batch_id="BIO-2024-001",
            parameters=["pH", "DO", "temperature", "glucose", "lactate", "VCD", "titer"],
            method='both',
            significance_threshold=0.7
        )
        
        print("Pearson correlation matrix:")
        print(result.pearson_matrix)
        
        print("\nSignificant correlations (|r| > 0.7):")
        for param1, param2, corr in result.significant_correlations:
            print(f"  {param1} <-> {param2}: {corr:.3f}")
        
        # Identify quality drivers
        quality_drivers = await corr_analyzer.identify_quality_drivers(
            batch_ids=["BIO-2024-001", "BIO-2024-002", "BIO-2024-003"],
            quality_metric='final_titer_g_l',
            min_correlation=0.5
        )
        
        print("\nProcess parameters correlated with titer:")
        for param, corr in sorted(quality_drivers.items(), 
                                  key=lambda x: abs(x[1]), 
                                  reverse=True):
            print(f"  {param}: {corr:.3f}")
```


## Correctness Properties

The following properties must hold for all operations in the Batch Analytics Engine:

### Property 1: Batch Comparison Determinism
```python
∀ batch_ids, metrics, reference_batch, alignment_method:
    result1 = compare_batches(batch_ids, metrics, reference_batch, alignment_method)
    result2 = compare_batches(batch_ids, metrics, reference_batch, alignment_method)
    ⟹ result1.deviation_scores == result2.deviation_scores
    ∧ result1.aligned_data.equals(result2.aligned_data)
```
**Meaning**: Batch comparison operations are deterministic - identical inputs always produce identical outputs.

**Validates: Requirements 1.5, 1.7**

### Property 2: Deviation Score Non-Negativity
```python
∀ batch_id, reference_batch, variables:
    scores = calculate_deviation_score(batch_id, reference_batch, variables)
    ⟹ ∀ score ∈ scores.values(): score >= 0
    ∧ (batch_id == reference_batch ⟹ scores['overall_score'] == 0)
```
**Meaning**: Deviation scores are always non-negative, and a batch compared to itself has zero deviation.

**Validates: Requirements 1.6, 4.2, 4.6, 4.7, 4.8**

### Property 3: Golden Batch Selection Consistency
```python
∀ candidate_batches, quality_criteria:
    result = identify_golden_batch(candidate_batches, quality_criteria)
    ⟹ result.golden_batch_id ∈ candidate_batches
    ∧ result.scores[result.golden_batch_id] == max(result.scores.values())
    ∧ ∀ batch_id ∈ candidate_batches: 0 <= result.scores[batch_id] <= 100
```
**Meaning**: Golden batch is always from candidate set, has highest score, and all scores are in valid range [0, 100].

**Validates: Requirements 2.4, 2.5, 2.6, 2.7**

### Property 4: PCA Explained Variance Bounds
```python
∀ batch_id, variables, n_components:
    result = multivariate_analysis(batch_id, variables, n_components)
    ⟹ 0 <= sum(result.explained_variance) <= 1.0
    ∧ len(result.explained_variance) == n_components
    ∧ result.pca_scores.shape[1] == n_components
```
**Meaning**: PCA explained variance is properly bounded and dimensionality is correct.

**Validates: Requirements 3.2, 3.3, 3.4, 3.5**

### Property 5: Control Limits Ordering
```python
∀ data, sigma_multiplier:
    limits = calculate_control_limits(data, sigma_multiplier)
    ⟹ limits.lcl < limits.center_line < limits.ucl
    ∧ limits.sigma > 0
    ∧ limits.ucl == limits.center_line + sigma_multiplier * limits.sigma
    ∧ limits.lcl == limits.center_line - sigma_multiplier * limits.sigma
```
**Meaning**: Control limits are properly ordered and calculated according to statistical formulas.

**Validates: Requirements 5.2, 5.3**

### Property 6: Western Electric Violation Validity
```python
∀ data, control_limits:
    violations = detect_violations(data, control_limits)
    ⟹ ∀ v ∈ violations: 
        1 <= v.rule_number <= 8
        ∧ ∀ idx ∈ v.violation_indices: 0 <= idx < len(data)
        ∧ v.severity ∈ {'critical', 'warning', 'info'}
```
**Meaning**: All detected violations have valid rule numbers, indices, and severity levels.

**Validates: Requirements 5.5, 5.6, 5.7, 5.8, 5.9, 5.10, 5.11, 5.12, 5.13**

### Property 7: Time-Series Alignment Preservation
```python
∀ dataframes, time_column, method:
    aligned = align_timeseries_interpolation(dataframes, time_column, method)
    ⟹ ∀ df ∈ dataframes:
        min(df[time_column]) <= min(aligned.index)
        ∧ max(df[time_column]) >= max(aligned.index)
```
**Meaning**: Aligned time-series spans the union of all input time ranges without extrapolation.

**Validates: Requirements 7.4, 7.6, 7.10**

### Property 8: Correlation Matrix Symmetry
```python
∀ batch_id, parameters, method:
    result = compute_correlation_matrix(batch_id, parameters, method)
    ⟹ result.pearson_matrix.equals(result.pearson_matrix.T)
    ∧ ∀ i: result.pearson_matrix.iloc[i, i] == 1.0
    ∧ ∀ i, j: -1 <= result.pearson_matrix.iloc[i, j] <= 1
```
**Meaning**: Correlation matrices are symmetric, have unit diagonal, and all values in [-1, 1].

**Validates: Requirements 6.5, 6.6, 6.7**

### Property 9: Audit Trail Immutability
```python
∀ operation ∈ {compare_batches, identify_golden_batch, multivariate_analysis, ...}:
    initial_audit_count = count_audit_entries()
    result = operation(...)
    final_audit_count = count_audit_entries()
    ⟹ final_audit_count == initial_audit_count + 1
    ∧ ∀ entry ∈ audit_log: entry is immutable (no UPDATE or DELETE allowed)
```
**Meaning**: Every analytics operation creates exactly one audit log entry, and audit entries are immutable.

**Validates: Requirements 2.10, 3.10, 5.15, 6.10, 8.1, 8.2, 8.3, 8.4, 8.5, 8.6, 8.7, 8.8**

### Property 10: Data Integrity Verification
```python
∀ batch_id, parameter_name:
    data = query_process_data(batch_id, parameter_name)
    ⟹ ∀ row ∈ data:
        verify_checksum(row.parameter_value, row.checksum) == True
```
**Meaning**: All process data has valid SHA-256 checksums ensuring data integrity per 21 CFR Part 11.

**Validates: Requirements 8.9, 8.10, 8.11, 12.1, 12.2, 12.3, 12.4**


## Error Handling

### Error Scenario 1: Invalid Batch Identifier

**Condition**: User requests analysis for non-existent batch_id
**Response**: Raise `BatchNotFoundError` with descriptive message including the invalid batch_id
**Recovery**: 
- API returns 404 status with error details
- Audit log records failed attempt with user context
- Suggest valid batch_ids from same product/facility if available

```python
class BatchNotFoundError(Exception):
    """Raised when batch_id does not exist in database"""
    def __init__(self, batch_id: str):
        self.batch_id = batch_id
        super().__init__(f"Batch '{batch_id}' not found in database")
```

### Error Scenario 2: Insufficient Data for Analysis

**Condition**: Batch has fewer than minimum required data points for statistical analysis (e.g., < 20 points for SPC, < 30 for correlation)
**Response**: Raise `InsufficientDataError` with details about required vs. available data points
**Recovery**:
- API returns 422 status with specific requirements
- Log warning to audit trail
- Suggest waiting for more data collection or using alternative analysis method

```python
class InsufficientDataError(Exception):
    """Raised when insufficient data points for analysis"""
    def __init__(self, operation: str, required: int, available: int):
        self.operation = operation
        self.required = required
        self.available = available
        super().__init__(
            f"{operation} requires {required} data points, but only {available} available"
        )
```

### Error Scenario 3: Data Integrity Violation

**Condition**: SHA-256 checksum verification fails for process_data entry
**Response**: Raise `DataIntegrityError` and block all operations using compromised data
**Recovery**:
- Immediately log critical security event to audit trail
- Return 500 status with generic error (don't expose checksum details)
- Alert system administrators
- Quarantine affected batch data
- Require manual investigation before allowing further operations

```python
class DataIntegrityError(Exception):
    """Raised when data checksum verification fails (GMP compliance)"""
    def __init__(self, batch_id: str, parameter_name: str, timestamp: str):
        self.batch_id = batch_id
        self.parameter_name = parameter_name
        self.timestamp = timestamp
        super().__init__(
            f"Data integrity violation detected for batch {batch_id}, "
            f"parameter {parameter_name} at {timestamp}"
        )
```

### Error Scenario 4: Invalid Quality Criteria Weights

**Condition**: User provides quality_criteria dict with weights not summing to 1.0
**Response**: Raise `ValueError` with details about weight sum
**Recovery**:
- API returns 422 status with validation error
- Provide corrected weights suggestion (normalize to sum=1.0)
- Log validation failure to audit trail

```python
def validate_quality_criteria(criteria: Dict[str, float]) -> None:
    """Validate quality criteria weights sum to 1.0"""
    weight_sum = sum(criteria.values())
    if abs(weight_sum - 1.0) > 0.001:
        raise ValueError(
            f"Quality criteria weights must sum to 1.0, got {weight_sum}. "
            f"Provided weights: {criteria}"
        )
```

### Error Scenario 5: Time-Series Alignment Failure

**Condition**: Batches have no overlapping time ranges or incompatible sampling frequencies
**Response**: Raise `AlignmentError` with details about time range mismatch
**Recovery**:
- API returns 422 status with time range details for each batch
- Suggest alternative alignment method (DTW vs interpolation)
- Log alignment failure to audit trail
- Provide batch time range summary to help user understand issue

```python
class AlignmentError(Exception):
    """Raised when time-series alignment fails"""
    def __init__(self, batch_ids: List[str], reason: str):
        self.batch_ids = batch_ids
        self.reason = reason
        super().__init__(
            f"Cannot align batches {batch_ids}: {reason}"
        )
```

### Error Scenario 6: Database Connection Failure

**Condition**: TimescaleDB connection lost during operation
**Response**: Raise `DatabaseConnectionError` and implement retry logic
**Recovery**:
- Retry operation up to 3 times with exponential backoff (1s, 2s, 4s)
- If all retries fail, return 503 status
- Log connection failure to audit trail (if possible)
- Preserve operation state for potential replay
- Alert monitoring system

```python
from tenacity import retry, stop_after_attempt, wait_exponential

@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=1, max=4)
)
async def execute_with_retry(operation, *args, **kwargs):
    """Execute database operation with retry logic"""
    try:
        return await operation(*args, **kwargs)
    except DatabaseConnectionError as e:
        logger.error(f"Database connection failed: {e}")
        raise
```

### Error Scenario 7: Invalid Parameter Name

**Condition**: User requests analysis for parameter not in allowed vocabulary
**Response**: Raise `InvalidParameterError` with list of valid parameters
**Recovery**:
- API returns 422 status with validation error
- Provide complete list of valid parameter names
- Suggest closest match using fuzzy string matching
- Log validation failure to audit trail

```python
class InvalidParameterError(Exception):
    """Raised when parameter name not in vocabulary"""
    def __init__(self, parameter: str, valid_parameters: List[str]):
        self.parameter = parameter
        self.valid_parameters = valid_parameters
        super().__init__(
            f"Invalid parameter '{parameter}'. "
            f"Valid parameters: {', '.join(valid_parameters)}"
        )
```


## Testing Strategy

### Unit Testing Approach

Unit tests focus on individual functions and methods in isolation with mocked dependencies. Target coverage: 80%+ per module.

**Key Test Cases**:

1. **BatchAnalyzer Tests** (`tests/unit/test_batch_analyzer.py`)
   - Test `compare_batches()` with 2, 5, and 20 batches
   - Test alignment methods (DTW vs interpolation) produce consistent results
   - Test deviation score calculation with known reference data
   - Test golden batch identification with various quality criteria
   - Test multivariate analysis PCA component extraction
   - Test error handling for invalid batch_ids
   - Mock database queries with synthetic batch data

2. **SPCChartGenerator Tests** (`tests/unit/test_spc.py`)
   - Test control limit calculation with known statistical data
   - Test each Western Electric rule independently with crafted violation data
   - Test Rule 1: Single point beyond 3σ
   - Test Rule 2: Nine consecutive points on same side
   - Test Rule 3: Six monotonic points
   - Test Rule 4: Fourteen alternating points
   - Test Rule 5: Two of three beyond 2σ
   - Test Rule 6: Four of five beyond 1σ
   - Test Rule 7: Fifteen within 1σ
   - Test Rule 8: Eight beyond 1σ
   - Test violation severity classification
   - Test Plotly figure generation

3. **TimeSeriesUtils Tests** (`tests/unit/test_timeseries_utils.py`)
   - Test DTW alignment with known time-series pairs
   - Test interpolation alignment with various sampling frequencies
   - Test min-max normalization bounds [0, 1]
   - Test z-score normalization (mean=0, std=1)
   - Test missing value handling strategies
   - Test edge cases: empty series, single point, all NaN

4. **CorrelationAnalyzer Tests** (`tests/unit/test_correlation.py`)
   - Test Pearson correlation with known correlated data
   - Test Spearman correlation with monotonic relationships
   - Test correlation matrix symmetry property
   - Test quality driver identification
   - Test significance threshold filtering

**Test Fixtures** (`tests/conftest.py`):
```python
@pytest.fixture
def synthetic_batch_data():
    """Generate synthetic batch data for testing"""
    return {
        'batch_id': 'TEST-2024-001',
        'pH': generate_timeseries(mean=7.0, std=0.1, n=100),
        'DO': generate_timeseries(mean=50, std=5, n=100),
        'temperature': generate_timeseries(mean=37, std=0.5, n=100),
        'VCD': generate_timeseries(mean=10, std=2, n=100, trend='increasing')
    }

@pytest.fixture
def mock_db_session():
    """Mock SQLAlchemy async session"""
    session = AsyncMock()
    session.execute = AsyncMock()
    return session

@pytest.fixture
def mock_audit_logger():
    """Mock audit logger"""
    logger = Mock()
    logger.create_entry = Mock()
    return logger
```

### Property-Based Testing Approach

Property-based tests use hypothesis library to generate random inputs and verify correctness properties hold universally.

**Property Test Library**: hypothesis (Python)

**Key Properties to Test**:

1. **Deviation Score Properties** (`tests/property/test_deviation_properties.py`)
   ```python
   from hypothesis import given, strategies as st
   
   @given(
       batch_data=st.lists(st.floats(min_value=0, max_value=100), min_size=10),
       reference_data=st.lists(st.floats(min_value=0, max_value=100), min_size=10)
   )
   def test_deviation_score_non_negative(batch_data, reference_data):
       """Deviation scores are always non-negative"""
       score = calculate_deviation_score_impl(batch_data, reference_data)
       assert score >= 0
   
   @given(batch_data=st.lists(st.floats(min_value=0, max_value=100), min_size=10))
   def test_self_deviation_is_zero(batch_data):
       """Batch compared to itself has zero deviation"""
       score = calculate_deviation_score_impl(batch_data, batch_data)
       assert abs(score) < 1e-6
   ```

2. **Correlation Matrix Properties** (`tests/property/test_correlation_properties.py`)
   ```python
   @given(
       data=st.lists(
           st.lists(st.floats(min_value=-100, max_value=100), min_size=5, max_size=5),
           min_size=30
       )
   )
   def test_correlation_matrix_symmetry(data):
       """Correlation matrix is symmetric"""
       df = pd.DataFrame(data)
       corr = df.corr()
       assert np.allclose(corr, corr.T)
   
   @given(
       data=st.lists(
           st.lists(st.floats(min_value=-100, max_value=100), min_size=5, max_size=5),
           min_size=30
       )
   )
   def test_correlation_diagonal_is_one(data):
       """Correlation matrix diagonal is all 1.0"""
       df = pd.DataFrame(data)
       corr = df.corr()
       assert np.allclose(np.diag(corr), 1.0)
   ```

3. **Time-Series Alignment Properties** (`tests/property/test_alignment_properties.py`)
   ```python
   @given(
       series1=st.lists(st.floats(min_value=0, max_value=100), min_size=10, max_size=50),
       series2=st.lists(st.floats(min_value=0, max_value=100), min_size=10, max_size=50)
   )
   def test_alignment_preserves_data_range(series1, series2):
       """Aligned data stays within original value ranges"""
       aligned = align_timeseries_interpolation([series1, series2])
       assert aligned.min() >= min(min(series1), min(series2))
       assert aligned.max() <= max(max(series1), max(series2))
   ```

### Integration Testing Approach

Integration tests verify end-to-end workflows with real database (test instance) and actual dependencies.

**Test Environment**: Docker Compose with test TimescaleDB instance

**Key Integration Tests** (`tests/integration/test_analytics_pipeline.py`):

1. **Complete Batch Comparison Workflow**
   - Seed test database with 5 batches of synthetic data
   - Execute compare_batches() via API endpoint
   - Verify aligned data returned correctly
   - Verify audit log entry created
   - Verify deviation scores calculated

2. **Golden Batch Identification Workflow**
   - Seed database with batches having known quality metrics
   - Execute identify_golden_batch()
   - Verify highest-scoring batch selected
   - Verify all scores in [0, 100] range
   - Verify audit trail completeness

3. **SPC Chart Generation Workflow**
   - Seed database with batch containing known violations
   - Generate SPC chart via API
   - Verify all 8 Western Electric rules applied
   - Verify Plotly figure generated successfully
   - Verify violations logged to audit trail

4. **Database Connection Resilience**
   - Start operation
   - Simulate database disconnect mid-operation
   - Verify retry logic executes
   - Verify operation completes or fails gracefully
   - Verify audit log captures failure

**Coverage Goals**:
- Unit tests: 80%+ per module
- Integration tests: All critical user workflows
- Property tests: All mathematical invariants
- Overall project coverage: 80%+ enforced in CI


## Performance Considerations

### Query Optimization

**Challenge**: TimescaleDB process_data hypertable can contain millions of rows per batch. Inefficient queries can cause timeouts.

**Strategy**:
- Use time-based partitioning (automatic with hypertables)
- Create composite indexes on (batch_id, time) and (parameter_name, time)
- Limit query time ranges to batch start_date and end_date
- Use continuous aggregates for frequently accessed metrics
- Implement query result caching with Redis (TTL: 5 minutes)

**Example Optimized Query**:
```sql
-- Efficient: Uses index and time bounds
SELECT time, parameter_value 
FROM process_data 
WHERE batch_id = 'BIO-2024-001' 
  AND parameter_name = 'pH'
  AND time BETWEEN '2024-01-01' AND '2024-01-15'
ORDER BY time;

-- Create continuous aggregate for hourly averages
CREATE MATERIALIZED VIEW process_data_hourly
WITH (timescaledb.continuous) AS
SELECT 
  time_bucket('1 hour', time) AS hour,
  batch_id,
  parameter_name,
  AVG(parameter_value) AS avg_value,
  STDDEV(parameter_value) AS std_value
FROM process_data
GROUP BY hour, batch_id, parameter_name;
```

### Memory Management

**Challenge**: Loading 20 batches × 10 parameters × 10,000 time points = 2M data points into memory can cause OOM errors.

**Strategy**:
- Stream data in chunks using pandas `chunksize` parameter
- Use Polars for large dataset operations (faster than pandas)
- Implement lazy evaluation where possible
- Clear intermediate DataFrames after use
- Set maximum batch comparison limit to 20 batches
- Use numpy arrays instead of pandas for numerical computations

**Example**:
```python
# Stream large query results in chunks
async def query_batch_data_chunked(batch_id: str, chunksize: int = 10000):
    query = f"SELECT * FROM process_data WHERE batch_id = '{batch_id}'"
    async for chunk in pd.read_sql(query, engine, chunksize=chunksize):
        yield chunk

# Use Polars for large operations
import polars as pl
df = pl.read_database(query, connection)  # Faster than pandas
result = df.group_by('parameter_name').agg(pl.mean('parameter_value'))
```

### Computation Optimization

**Challenge**: PCA on high-dimensional data (100+ parameters) can be slow.

**Strategy**:
- Use scikit-learn's `IncrementalPCA` for large datasets
- Implement parallel processing for independent batch comparisons
- Cache PCA models for frequently analyzed batches
- Use sparse matrices where applicable
- Limit n_components to 10 maximum (diminishing returns beyond)

**Example**:
```python
from sklearn.decomposition import IncrementalPCA
from concurrent.futures import ThreadPoolExecutor

# Incremental PCA for large datasets
ipca = IncrementalPCA(n_components=3)
for chunk in data_chunks:
    ipca.partial_fit(chunk)

# Parallel batch deviation calculations
with ThreadPoolExecutor(max_workers=4) as executor:
    futures = [
        executor.submit(calculate_deviation_score, batch_id, reference)
        for batch_id in batch_ids
    ]
    results = [f.result() for f in futures]
```

### API Response Time Targets

| Operation | Target Response Time | Optimization Strategy |
|-----------|---------------------|----------------------|
| compare_batches (2-5 batches) | < 2 seconds | Query optimization, caching |
| compare_batches (10-20 batches) | < 5 seconds | Parallel processing, chunking |
| identify_golden_batch | < 3 seconds | Pre-computed quality metrics |
| multivariate_analysis | < 4 seconds | Incremental PCA, caching |
| calculate_deviation_score | < 1 second | Cached reference statistics |
| generate_spc_chart | < 2 seconds | Continuous aggregates |

### Caching Strategy

**Redis Cache Keys**:
- `batch:{batch_id}:data:{parameter}` - Raw time-series data (TTL: 5 min)
- `batch:{batch_id}:quality_metrics` - Quality scores (TTL: 1 hour)
- `batch:{batch_id}:pca_model` - Fitted PCA model (TTL: 1 hour)
- `golden_batch:{product}` - Current golden batch ID (TTL: 24 hours)

**Cache Invalidation**:
- Invalidate on new data ingestion for batch
- Invalidate on batch status change
- Invalidate on manual cache clear via admin API


## Security Considerations

### Authentication and Authorization

**Requirement**: All analytics operations must be authenticated and authorized per user role.

**Implementation**:
- OAuth2 + JWT tokens for API authentication
- Role-based access control (RBAC) with three roles:
  - `reader`: Can view batch data and comparisons (GET only)
  - `analyst`: Can perform all analytics operations (GET + POST)
  - `approver`: Can approve golden batch selections and reports (all operations)
- Token expiration: 8 hours (work shift duration)
- Refresh token rotation for extended sessions

**Authorization Matrix**:
| Operation | reader | analyst | approver |
|-----------|--------|---------|----------|
| compare_batches | ✓ | ✓ | ✓ |
| identify_golden_batch | ✗ | ✓ | ✓ |
| multivariate_analysis | ✓ | ✓ | ✓ |
| calculate_deviation_score | ✓ | ✓ | ✓ |
| generate_spc_chart | ✓ | ✓ | ✓ |
| approve_golden_batch | ✗ | ✗ | ✓ |

### Data Integrity (21 CFR Part 11)

**Requirement**: All process data must have cryptographic integrity verification.

**Implementation**:
- SHA-256 checksums stored in `process_data.checksum` column
- Checksum verification before any analytics operation
- Immutable audit trail with user identity, timestamp, IP address
- Electronic signatures for golden batch approval
- Version control for all analysis scripts (Git SHA in audit log)

**Checksum Calculation**:
```python
import hashlib

def calculate_checksum(value: float, timestamp: str, batch_id: str) -> str:
    """Calculate SHA-256 checksum for data integrity"""
    data = f"{value}|{timestamp}|{batch_id}".encode('utf-8')
    return hashlib.sha256(data).hexdigest()

def verify_data_integrity(batch_id: str, parameter_name: str) -> bool:
    """Verify all checksums for batch parameter data"""
    query = """
        SELECT parameter_value, time, checksum 
        FROM process_data 
        WHERE batch_id = %s AND parameter_name = %s
    """
    rows = execute_query(query, (batch_id, parameter_name))
    
    for row in rows:
        expected = calculate_checksum(row.parameter_value, row.time, batch_id)
        if row.checksum != expected:
            raise DataIntegrityError(batch_id, parameter_name, row.time)
    
    return True
```

### Input Validation

**Requirement**: Prevent SQL injection, XSS, and other injection attacks.

**Implementation**:
- Pydantic models for all API inputs with strict validation
- Parameterized SQL queries (no string concatenation)
- Whitelist validation for parameter names
- Batch ID format validation (regex: `[A-Z]{3}-\d{4}-\d{3}`)
- Numeric range validation per parameter type

**Example Pydantic Validation**:
```python
from pydantic import BaseModel, Field, validator
import re

class BatchComparisonRequest(BaseModel):
    batch_ids: List[str] = Field(..., min_items=2, max_items=20)
    metrics: List[str] = Field(..., min_items=1)
    reference_batch: Optional[str] = None
    alignment_method: Literal['dtw', 'interpolation'] = 'interpolation'
    
    @validator('batch_ids', each_item=True)
    def validate_batch_id_format(cls, v):
        if not re.match(r'^[A-Z]{3}-\d{4}-\d{3}$', v):
            raise ValueError(f"Invalid batch_id format: {v}")
        return v
    
    @validator('metrics', each_item=True)
    def validate_metric_name(cls, v):
        allowed = ['pH', 'DO', 'temperature', 'glucose', 'lactate', 'VCD', 'titer']
        if v not in allowed:
            raise ValueError(f"Invalid metric: {v}")
        return v
```

### Rate Limiting

**Requirement**: Prevent abuse and ensure fair resource allocation.

**Implementation**:
- Rate limiting per user: 100 requests/minute for analytics operations
- Rate limiting per IP: 500 requests/minute (prevents DDoS)
- Exponential backoff for repeated failures
- Priority queue for `approver` role requests

**Example with FastAPI**:
```python
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address

limiter = Limiter(key_func=get_remote_address)

@app.post("/api/v1/bioprocess/batches/compare")
@limiter.limit("100/minute")
async def compare_batches_endpoint(request: Request, ...):
    # Implementation
    pass
```

### Sensitive Data Protection

**Requirement**: Protect proprietary manufacturing data.

**Implementation**:
- TLS 1.3 for all API communications
- Database connection encryption (SSL mode: require)
- Secrets management via environment variables (no hardcoded credentials)
- Audit log redaction for sensitive fields (e.g., user passwords never logged)
- Data retention policy: Raw process_data retained for 7 years (GMP requirement)

### Audit Trail Security

**Requirement**: Audit log must be tamper-proof.

**Implementation**:
- Database-level constraints: No UPDATE or DELETE on audit_log table
- Append-only writes with sequential ID
- Optional blockchain anchoring for critical events (SHA-256 hash of audit entry)
- Regular audit log backups to immutable storage (S3 with versioning)
- Audit log integrity verification via Merkle tree

```sql
-- Prevent modifications to audit log
CREATE TRIGGER prevent_audit_log_modification
BEFORE UPDATE OR DELETE ON audit_log
FOR EACH ROW
EXECUTE FUNCTION raise_exception('Audit log is immutable');
```


## Dependencies

### Core Python Dependencies

| Package | Version | Purpose |
|---------|---------|---------|
| Python | 3.11+ | Base language |
| FastAPI | 0.104+ | REST API framework |
| SQLAlchemy | 2.0+ | ORM and database abstraction |
| asyncpg | 0.29+ | Async PostgreSQL driver |
| Pydantic | 2.0+ | Data validation and serialization |
| pandas | 2.1+ | Data manipulation and analysis |
| numpy | 1.24+ | Numerical computations |
| scikit-learn | 1.3+ | PCA, PLS, statistical methods |
| scipy | 1.11+ | Statistical functions, DTW |
| plotly | 5.18+ | Interactive SPC chart visualization |

### Analytics and ML Dependencies

| Package | Version | Purpose |
|---------|---------|---------|
| dtaidistance | 2.3+ | Dynamic Time Warping implementation |
| statsmodels | 0.14+ | Statistical modeling and tests |
| polars | 0.19+ | High-performance DataFrame operations |

### Testing Dependencies

| Package | Version | Purpose |
|---------|---------|---------|
| pytest | 7.4+ | Test framework |
| pytest-asyncio | 0.21+ | Async test support |
| pytest-cov | 4.1+ | Coverage reporting |
| hypothesis | 6.92+ | Property-based testing |
| pytest-mock | 3.12+ | Mocking utilities |
| faker | 20.1+ | Synthetic data generation |

### Infrastructure Dependencies

| Service | Version | Purpose |
|---------|---------|---------|
| PostgreSQL | 15+ | Relational database |
| TimescaleDB | 2.13+ | Time-series extension for PostgreSQL |
| Redis | 7.2+ | Caching layer |
| Docker | 24.0+ | Containerization |
| Docker Compose | 2.23+ | Multi-container orchestration |

### Development Dependencies

| Package | Version | Purpose |
|---------|---------|---------|
| ruff | 0.1+ | Linting and formatting |
| mypy | 1.7+ | Static type checking |
| black | 23.12+ | Code formatting |
| isort | 5.13+ | Import sorting |
| pre-commit | 3.6+ | Git hooks for code quality |

### External Service Dependencies

| Service | Purpose | Availability Requirement |
|---------|---------|-------------------------|
| TimescaleDB | Primary data store | 99.9% uptime required |
| Redis | Caching (optional) | Degraded performance if unavailable |
| MLflow | Model tracking (M1.3) | Not required for M1.2 |
| Kafka | Real-time ingestion (M1.1) | Not required for M1.2 analytics |

### Dependency Installation

```toml
# pyproject.toml
[tool.poetry.dependencies]
python = "^3.11"
fastapi = "^0.104.0"
sqlalchemy = "^2.0.0"
asyncpg = "^0.29.0"
pydantic = "^2.0.0"
pandas = "^2.1.0"
numpy = "^1.24.0"
scikit-learn = "^1.3.0"
scipy = "^1.11.0"
plotly = "^5.18.0"
dtaidistance = "^2.3.0"
statsmodels = "^0.14.0"
polars = "^0.19.0"
redis = "^5.0.0"
tenacity = "^8.2.0"

[tool.poetry.group.dev.dependencies]
pytest = "^7.4.0"
pytest-asyncio = "^0.21.0"
pytest-cov = "^4.1.0"
hypothesis = "^6.92.0"
pytest-mock = "^3.12.0"
faker = "^20.1.0"
ruff = "^0.1.0"
mypy = "^1.7.0"
black = "^23.12.0"
isort = "^5.13.0"
pre-commit = "^3.6.0"
```

### Version Compatibility Matrix

| Python | pandas | scikit-learn | SQLAlchemy | FastAPI |
|--------|--------|--------------|------------|---------|
| 3.11 | 2.1+ | 1.3+ | 2.0+ | 0.104+ |
| 3.12 | 2.1+ | 1.3+ | 2.0+ | 0.104+ |

### Breaking Changes and Migration Notes

**SQLAlchemy 2.0 Migration**:
- Use `select()` instead of `Query` API
- Async sessions require `async with` context managers
- Relationship loading requires explicit `selectinload()` or `joinedload()`

**Pydantic v2 Migration**:
- `@validator` replaced with `@field_validator`
- `Config` class replaced with `model_config` dict
- `parse_obj()` replaced with `model_validate()`

**pandas 2.0 Migration**:
- `append()` deprecated, use `concat()`
- `infer_objects()` required after operations that change dtypes
- Copy-on-write enabled by default (use `.copy()` explicitly)

