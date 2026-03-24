"""Pydantic models for synthetic data generation configuration and results."""

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field, field_validator


class ParameterSpec(BaseModel):
    """Specification for a single process parameter."""

    name: str = Field(min_length=1, max_length=50)
    min_value: float
    max_value: float
    typical_trajectory: str = Field(
        description="Trajectory shape: stable, growth, decline, accumulation, consumption"
    )
    noise_std: float = Field(ge=0.0)
    unit: str = Field(max_length=20)

    @field_validator("max_value")
    @classmethod
    def max_greater_than_min(cls, v: float, info) -> float:
        min_val = info.data.get("min_value")
        if min_val is not None and v <= min_val:
            raise ValueError("max_value must be greater than min_value")
        return v


class BatchConfig(BaseModel):
    """Configuration for synthetic batch generation."""

    product: str = Field(min_length=1, max_length=100)
    facility: str = Field(min_length=1, max_length=50)
    scale_liters: float = Field(gt=0, le=20000)
    duration_days: int = Field(ge=1, le=30)
    sampling_frequency_hz: float = Field(ge=0.0000116, le=0.0167)
    scenario: str = Field(default="normal")
    seed: Optional[int] = Field(default=None, ge=0)
    quality_outcome: Optional[str] = Field(default=None)
    include_lims_data: bool = Field(default=True)

    @field_validator("quality_outcome")
    @classmethod
    def validate_quality_outcome(cls, v: str | None) -> str | None:
        if v is not None and v not in ("high", "normal", "low"):
            raise ValueError("quality_outcome must be 'high', 'normal', or 'low'")
        return v


class GeneratedBatch(BaseModel):
    """Result metadata from a synthetic batch generation run."""

    batch_id: str = Field(max_length=50)
    config: BatchConfig
    seed_used: int
    generation_time_seconds: float = Field(ge=0.0)
    record_count: int = Field(ge=0)
    generation_timestamp: datetime = Field(default_factory=datetime.utcnow)
