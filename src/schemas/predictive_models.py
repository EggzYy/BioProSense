"""Pydantic schemas for the Predictive Models module (M1.3).

Defines FeatureVector, PredictionResult, ModelConfig, and the
InsufficientDataError exception used across all prediction components.

Requirements: 7.1, 7.2, 7.3, 7.4, 7.5, 7.6
"""

import math
import re
from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

BATCH_ID_RE = re.compile(r"^[A-Z][A-Z0-9_-]{2,}(-[A-Za-z0-9_]+)+$")
SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+$")


class InsufficientDataError(Exception):
    """Raised when there are not enough data points for a prediction operation."""

    def __init__(self, parameter: str, required: int, available: int):
        self.parameter = parameter
        self.required = required
        self.available = available
        super().__init__(
            f"Insufficient data for '{parameter}': "
            f"requires {required} data points, but only {available} available"
        )


class FeatureVector(BaseModel):
    """Engineered features for a single batch at a specific prediction day.

    Validation rules (Req 7.1, 7.2, 7.3):
    - batch_id must start with an uppercase letter followed by alphanumeric/dash segments
    - prediction_day must be in [1, 14]
    - All feature values must be finite (no NaN, inf, -inf)
    """

    batch_id: str
    prediction_day: int = Field(ge=1, le=14)
    features: dict[str, float]
    feature_names: list[str]
    timestamp: datetime

    @field_validator("batch_id")
    @classmethod
    def validate_batch_id(cls, v: str) -> str:
        if not BATCH_ID_RE.match(v):
            raise ValueError(
                f"Invalid batch_id '{v}'. Expected format: uppercase start with "
                "dash-separated segments (e.g. 'BIO-2024-001' or 'SYN-FAC-001-20260315-12345')"
            )
        return v

    @field_validator("features")
    @classmethod
    def validate_features_finite(cls, v: dict[str, float]) -> dict[str, float]:
        for name, value in v.items():
            if not math.isfinite(value):
                raise ValueError(
                    f"Feature '{name}' has non-finite value: {value}. "
                    "All feature values must be finite."
                )
        return v


class ConfidenceInterval(BaseModel):
    """90% prediction interval with lower < upper constraint (Req 7.5)."""

    lower: float
    upper: float

    @model_validator(mode="after")
    def lower_less_than_upper(self) -> "ConfidenceInterval":
        if self.lower >= self.upper:
            raise ValueError(
                f"Confidence interval lower ({self.lower}) must be "
                f"strictly less than upper ({self.upper})"
            )
        return self


class PredictionResult(BaseModel):
    """Standardized result from any prediction model.

    Validation rules (Req 7.4, 7.5):
    - model_version must follow semver (e.g. '1.2.3')
    - confidence_interval lower < upper when provided
    """

    model_name: str
    model_version: str
    batch_id: str
    prediction_day: int
    prediction: float | dict[str, Any] | list[Any]
    confidence_interval: Optional[ConfidenceInterval] = None
    feature_importances: Optional[dict[str, float]] = None
    timestamp: datetime

    @field_validator("model_version")
    @classmethod
    def validate_semver(cls, v: str) -> str:
        if not SEMVER_RE.match(v):
            raise ValueError(
                f"Invalid model_version '{v}'. Expected semantic versioning "
                "format: MAJOR.MINOR.PATCH (e.g. '1.2.3')"
            )
        return v


class ModelConfig(BaseModel):
    """Configuration for a trained model stored alongside MLflow artifacts."""

    model_name: str
    model_type: str
    hyperparameters: dict[str, Any]
    feature_names: list[str]
    training_date: datetime
    performance_metrics: dict[str, float]
    mlflow_run_id: str
    mlflow_model_uri: str


# --- API Request schemas for prediction endpoints ---


class PredictBatchTiterRequest(BaseModel):
    """Request body for titer prediction endpoint."""

    prediction_day: int = Field(ge=1, le=14)


class ViabilityForecastRequest(BaseModel):
    """Request body for viability trajectory prediction endpoint."""

    batch_id: str
    current_day: int = Field(ge=1, le=14)
    forecast_hours: int = Field(default=48, ge=1, le=48)


class ImpurityClassificationRequest(BaseModel):
    """Request body for impurity classification endpoint."""

    batch_id: str
    prediction_day: int = Field(ge=1, le=14)


class DownstreamYieldRequest(BaseModel):
    """Request body for downstream yield prediction endpoint."""

    batch_id: str
    prediction_day: int = Field(ge=1, le=14)

