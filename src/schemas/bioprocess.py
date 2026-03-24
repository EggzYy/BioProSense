"""Pydantic schemas for the Bioprocess Data Analytics Engine.

All API inputs are validated here at the boundary — no raw dict parsing inside modules.
"""

from datetime import datetime
from enum import StrEnum
from typing import Any, Literal
import re

from pydantic import BaseModel, Field, field_validator


class QualityStatus(StrEnum):
    PENDING = "pending"
    RELEASED = "released"
    REJECTED = "rejected"
    COMPLETED = "completed"


class DataSource(StrEnum):
    OPCUA = "opcua"
    LIMS = "lims"
    MANUAL = "manual"
    KAFKA = "kafka"


class LIMSResultType(StrEnum):
    HPLC = "hplc"
    MASS_SPEC = "mass_spec"
    FLOW_CYTOMETRY = "flow_cytometry"


# --- Sensor data validation ---

PARAMETER_RANGES: dict[str, tuple[float, float]] = {
    "pH": (6.5, 7.5),
    "DO": (20.0, 80.0),
    "temperature": (35.0, 38.0),
    "glucose": (0.0, 50.0),
    "lactate": (0.0, 30.0),
    "VCD": (0.0, 100.0),
    "titer": (0.0, 20.0),
    "viability": (0.0, 100.0),
}


class SensorReading(BaseModel):
    """Single sensor data point from OPC-UA or Kafka stream."""

    timestamp: datetime
    batch_id: str = Field(min_length=1, max_length=50)
    parameter_name: str = Field(min_length=1, max_length=50)
    parameter_value: float
    unit: str = Field(max_length=20)
    data_source: DataSource = DataSource.OPCUA

    @field_validator("parameter_value")
    @classmethod
    def validate_parameter_range(cls, v: float, info):  # noqa: N805
        param_name = info.data.get("parameter_name")
        if param_name and param_name in PARAMETER_RANGES:
            lo, hi = PARAMETER_RANGES[param_name]
            if not (lo <= v <= hi):
                msg = f"{param_name} value {v} outside expected range [{lo}, {hi}]"
                raise ValueError(msg)
        return v


class LIMSResult(BaseModel):
    """Analytical result from LIMS (LabWare / Thermo Fisher)."""

    sample_id: str = Field(min_length=1, max_length=100)
    batch_id: str = Field(min_length=1, max_length=50)
    result_type: LIMSResultType
    parameter_name: str = Field(min_length=1, max_length=50)
    parameter_value: float
    unit: str = Field(max_length=20)
    analysis_timestamp: datetime
    instrument_id: str | None = None


LIMS_PARAMETER_MAP: dict[str, str] = {
    "SEC_MONOMER": "titer",
    "SEC_AGGREGATE": "aggregates",
    "HCP_ELISA": "HCP",
    "PROT_A_HPLC": "titer",
    "VCD_FLOW": "VCD",
    "VIABILITY_FLOW": "viability",
    "GLUCOSE_NOVA": "glucose",
    "LACTATE_NOVA": "lactate",
    "PH_OFFLINE": "pH",
    "OSMOLALITY": "osmolality",
    "IEC_CHARGE": "charge_variants",
    "CE_SDS_PURITY": "purity",
}


# --- Batch schemas ---


class BatchBase(BaseModel):
    batch_id: str = Field(max_length=50)
    product: str = Field(max_length=100)
    facility: str = Field(max_length=50)
    bioreactor_id: str = Field(max_length=50)
    scale_liters: float = Field(gt=0)


class BatchCreate(BatchBase):
    start_date: datetime


class BatchRecord(BatchBase):
    start_date: datetime
    end_date: datetime | None = None
    final_titer_g_l: float | None = None
    final_viability_pct: float | None = None
    quality_status: QualityStatus = QualityStatus.PENDING
    created_at: datetime

    model_config = {"from_attributes": True}


class BatchSummary(BaseModel):
    batch_id: str
    product: str
    facility: str
    start_date: datetime
    end_date: datetime | None = None
    quality_status: QualityStatus
    final_titer_g_l: float | None = None

    model_config = {"from_attributes": True}


class ParameterStats(BaseModel):
    """Aggregated statistics for a single process parameter."""

    min: float
    max: float
    mean: float
    std: float
    count: int
    unit: str | None = None


class BatchDetailResponse(BaseModel):
    """Full batch detail with process parameter statistics."""

    batch_id: str
    product: str
    start_date: datetime
    end_date: datetime | None = None
    facility: str
    bioreactor_id: str
    scale_liters: float
    final_titer_g_l: float | None = None
    final_viability_pct: float | None = None
    quality_status: QualityStatus
    created_at: datetime
    parameter_summary: dict[str, ParameterStats] = Field(default_factory=dict)

    model_config = {"from_attributes": True}


class BatchComparisonResponse(BaseModel):
    """Comparison result for a single batch against references (GET endpoint)."""

    batch_id: str
    reference_batches: list[str]
    aligned_timeseries: dict = Field(default_factory=dict)
    deviation_scores: dict[str, float] = Field(default_factory=dict)
    alignment_method: str



# --- Prediction schemas ---


class TiterPredictionRequest(BaseModel):
    batch_id: str
    prediction_day: int = Field(ge=1, le=14)


class TiterPredictionResponse(BaseModel):
    predicted_titer_g_l: float
    confidence_interval_90: tuple[float, float]
    model_version: str
    feature_importances: dict[str, float] | None = None


class ViabilityForecastResponse(BaseModel):
    """Response for viability trajectory prediction."""

    forecast: list[dict[str, Any]]
    alert_triggered: bool
    alert_time: str | None = None
    forecast_horizon_hours: int
    model_name: str
    model_version: str


class ImpurityClassificationResponse(BaseModel):
    """Response for impurity classification."""

    classification: str  # "accept" or "reject"
    confidence: float = Field(ge=0.0, le=1.0)
    impurity_predictions: dict[str, Any]
    model_name: str
    model_version: str


class DownstreamYieldResponse(BaseModel):
    """Response for downstream yield prediction."""

    predicted_yield_pct: float
    confidence_interval_90: dict[str, float] | None = None  # {"lower": ..., "upper": ...}
    risk_level: str
    model_name: str
    model_version: str


class PSIDriftResponse(BaseModel):
    """Response for model drift monitoring PSI score."""

    model_name: str
    psi_score: float
    window_days: int
    drift_detected: bool
    timestamp: str



# --- API envelope ---


class PaginationMeta(BaseModel):
    total: int
    page: int
    limit: int


class ApiResponse(BaseModel):
    success: bool = True
    data: Any = None
    error: str | None = None
    error_type: str | None = None
    meta: PaginationMeta | None = None


# --- Analytics schemas ---


# Allowed parameter vocabulary for validation
ALLOWED_PARAMETERS = ['pH', 'DO', 'temperature', 'glucose', 'lactate', 'VCD', 'titer', 'viability']

# Batch ID pattern: [A-Z]{3}-\d{4}-\d{3}
BATCH_ID_PATTERN = re.compile(r'^[A-Z]{3}-\d{4}-\d{3}$')


class BatchComparisonRequest(BaseModel):
    r"""Request for batch comparison analytics with time-series alignment.
    
    Validates:
    - 2-20 batch IDs in format [A-Z]{3}-\d{4}-\d{3}
    - At least 1 metric from allowed parameter vocabulary
    - Optional reference batch (defaults to first batch)
    - Alignment method: 'dtw' or 'interpolation'
    
    Requirements: 9.1, 9.2
    """
    batch_ids: list[str] = Field(min_length=2, max_length=20)
    metrics: list[str] = Field(min_length=1)
    reference_batch: str | None = None
    alignment_method: Literal['dtw', 'interpolation'] = 'interpolation'
    
    @field_validator('batch_ids')
    @classmethod
    def validate_batch_ids(cls, v):
        r"""Validate batch_id format: [A-Z]{3}-\d{4}-\d{3}"""
        for batch_id in v:
            if not BATCH_ID_PATTERN.match(batch_id):
                raise ValueError(
                    f"Invalid batch_id format: {batch_id}. "
                    r"Expected format: ABC-2024-001 ([A-Z]{3}-\d{4}-\d{3})"
                )
        return v
    
    @field_validator('metrics')
    @classmethod
    def validate_metrics(cls, v):
        """Validate metrics are from allowed parameter vocabulary"""
        for metric in v:
            if metric not in ALLOWED_PARAMETERS:
                raise ValueError(
                    f"Invalid metric: {metric}. "
                    f"Allowed: {', '.join(ALLOWED_PARAMETERS)}"
                )
        return v
    
    @field_validator('reference_batch')
    @classmethod
    def validate_reference_batch(cls, v):
        """Validate reference_batch format if provided"""
        if v is not None and not BATCH_ID_PATTERN.match(v):
            raise ValueError(
                f"Invalid reference_batch format: {v}. "
                f"Expected format: ABC-2024-001"
            )
        return v


class GoldenBatchRequest(BaseModel):
    r"""Request for golden batch identification based on quality criteria.
    
    Validates:
    - At least 2 candidate batches in format [A-Z]{3}-\d{4}-\d{3}
    - Optional quality criteria weights that sum to 1.0 (±0.001 tolerance)
    - Default criteria: titer (0.35), viability (0.25), stability (0.20), impurities (0.20)
    
    Requirements: 9.1, 9.2, 9.9
    """
    candidate_batches: list[str] = Field(min_length=2)
    quality_criteria: dict[str, float] | None = None
    
    @field_validator('candidate_batches')
    @classmethod
    def validate_batch_ids(cls, v):
        r"""Validate batch_id format: [A-Z]{3}-\d{4}-\d{3}"""
        for batch_id in v:
            if not BATCH_ID_PATTERN.match(batch_id):
                raise ValueError(
                    f"Invalid batch_id format: {batch_id}. "
                    f"Expected format: ABC-2024-001"
                )
        return v
    
    @field_validator('quality_criteria')
    @classmethod
    def validate_quality_criteria(cls, v):
        """Validate quality criteria weights sum to 1.0 (±0.001 tolerance)"""
        if v is not None:
            weight_sum = sum(v.values())
            if abs(weight_sum - 1.0) > 0.001:
                raise ValueError(
                    f"Quality criteria weights must sum to 1.0 (±0.001), got {weight_sum}. "
                    f"Provided weights: {v}"
                )
        return v


class MVARequest(BaseModel):
    r"""Request for multivariate analysis (PCA/PLS).
    
    Validates:
    - At least 3 variables from allowed parameter vocabulary
    - n_components >= 1 and <= number of variables
    - If include_pls=True, target_variable must be provided
    
    Requirements: 9.1, 9.2, 9.7, 9.8
    """
    batch_id: str
    variables: list[str] = Field(min_length=3)
    n_components: int = Field(ge=1, default=3)
    include_pls: bool = False
    target_variable: str | None = None
    
    @field_validator('batch_id')
    @classmethod
    def validate_batch_id(cls, v):
        r"""Validate batch_id format: [A-Z]{3}-\d{4}-\d{3}"""
        if not BATCH_ID_PATTERN.match(v):
            raise ValueError(
                f"Invalid batch_id format: {v}. "
                f"Expected format: ABC-2024-001"
            )
        return v
    
    @field_validator('variables')
    @classmethod
    def validate_variables(cls, v):
        """Validate variables are from allowed parameter vocabulary"""
        for var in v:
            if var not in ALLOWED_PARAMETERS:
                raise ValueError(
                    f"Invalid variable: {var}. "
                    f"Allowed: {', '.join(ALLOWED_PARAMETERS)}"
                )
        return v
    
    @field_validator('n_components')
    @classmethod
    def validate_n_components(cls, v, info):
        """Validate n_components does not exceed number of variables"""
        variables = info.data.get('variables', [])
        if variables and v > len(variables):
            raise ValueError(
                f"n_components ({v}) cannot exceed number of variables ({len(variables)})"
            )
        if v < 1:
            raise ValueError("n_components must be at least 1")
        return v
    
    @field_validator('target_variable')
    @classmethod
    def validate_target_variable(cls, v, info):
        """Validate target_variable is required when include_pls=True"""
        include_pls = info.data.get('include_pls', False)
        if include_pls and v is None:
            raise ValueError("target_variable is required when include_pls=True")
        if v is not None and v not in ALLOWED_PARAMETERS:
            raise ValueError(
                f"Invalid target_variable: {v}. "
                f"Allowed: {', '.join(ALLOWED_PARAMETERS)}"
            )
        return v


class SPCChartRequest(BaseModel):
    r"""Request for SPC chart generation with Western Electric rules.
    
    Validates:
    - parameter_name from allowed parameter vocabulary
    - Optional reference_limits with ucl, lcl, center_line, sigma
    
    Requirements: 9.1, 9.2, 9.7, 9.8
    """
    parameter_name: str
    reference_limits: dict[str, float] | None = None
    
    @field_validator('parameter_name')
    @classmethod
    def validate_parameter(cls, v):
        """Validate parameter_name is from allowed vocabulary"""
        if v not in ALLOWED_PARAMETERS:
            raise ValueError(
                f"Invalid parameter: {v}. "
                f"Allowed: {', '.join(ALLOWED_PARAMETERS)}"
            )
        return v
    
    @field_validator('reference_limits')
    @classmethod
    def validate_reference_limits(cls, v):
        """Validate reference_limits structure if provided"""
        if v is not None:
            required_keys = {'ucl', 'lcl', 'center_line', 'sigma'}
            provided_keys = set(v.keys())
            if not required_keys.issubset(provided_keys):
                missing = required_keys - provided_keys
                raise ValueError(
                    f"reference_limits missing required keys: {missing}. "
                    f"Required: {required_keys}"
                )
            # Validate ordering: lcl < center_line < ucl
            if not (v['lcl'] < v['center_line'] < v['ucl']):
                raise ValueError(
                    f"Invalid control limits ordering. "
                    f"Expected: lcl < center_line < ucl, "
                    f"got: {v['lcl']} < {v['center_line']} < {v['ucl']}"
                )
            # Validate sigma > 0
            if v['sigma'] <= 0:
                raise ValueError(f"sigma must be positive, got {v['sigma']}")
        return v


class CorrelationRequest(BaseModel):
    r"""Request for correlation analysis between process parameters.
    
    Validates:
    - At least 2 parameters from allowed vocabulary
    - method: 'pearson', 'spearman', or 'both'
    - significance_threshold in [0, 1]
    
    Requirements: 9.1, 9.2, 9.7, 9.8
    """
    parameters: list[str] = Field(min_length=2)
    method: Literal['pearson', 'spearman', 'both'] = 'both'
    significance_threshold: float = Field(ge=0.0, le=1.0, default=0.7)
    
    @field_validator('parameters')
    @classmethod
    def validate_parameters(cls, v):
        """Validate parameters are from allowed vocabulary"""
        for param in v:
            if param not in ALLOWED_PARAMETERS:
                raise ValueError(
                    f"Invalid parameter: {param}. "
                    f"Allowed: {', '.join(ALLOWED_PARAMETERS)}"
                )
        return v


class DeviationScoreRequest(BaseModel):
    r"""Request for deviation score calculation against a reference batch.
    
    Validates:
    - reference_batch in format [A-Z]{3}-\d{4}-\d{3}
    - Optional variables list from allowed parameter vocabulary
    - Defaults to critical parameters: pH, DO, temperature, glucose, lactate, VCD
    
    Requirements: 9.1, 9.2, 9.7, 9.8
    """
    reference_batch: str
    variables: list[str] | None = None
    
    @field_validator('reference_batch')
    @classmethod
    def validate_reference_batch(cls, v):
        r"""Validate reference_batch format: [A-Z]{3}-\d{4}-\d{3}"""
        if not BATCH_ID_PATTERN.match(v):
            raise ValueError(
                f"Invalid reference_batch format: {v}. "
                f"Expected format: ABC-2024-001"
            )
        return v
    
    @field_validator('variables')
    @classmethod
    def validate_variables(cls, v):
        """Validate variables are from allowed parameter vocabulary"""
        if v is not None:
            for var in v:
                if var not in ALLOWED_PARAMETERS:
                    raise ValueError(
                        f"Invalid variable: {var}. "
                        f"Allowed: {', '.join(ALLOWED_PARAMETERS)}"
                    )
        return v
