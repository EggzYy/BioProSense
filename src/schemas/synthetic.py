"""Pydantic request/response schemas for the synthetic data generation API."""

from typing import Optional

from pydantic import BaseModel, Field, field_validator


class BatchGenerationRequest(BaseModel):
    """Request schema for single batch generation."""

    product: str = Field(..., min_length=1, max_length=100)
    facility: str = Field(..., min_length=1, max_length=50)
    scale_liters: float = Field(..., gt=0, le=20000)
    duration_days: int = Field(..., ge=1, le=30)
    sampling_frequency_hz: float = Field(..., ge=0.0000116, le=0.0167)
    scenario: str = Field(default="normal", max_length=50)
    seed: Optional[int] = Field(default=None, ge=0)
    quality_outcome: Optional[str] = Field(default=None)
    include_lims_data: bool = Field(default=True)

    @field_validator("quality_outcome")
    @classmethod
    def validate_quality_outcome(cls, v: str | None) -> str | None:
        if v is not None and v not in ("high", "normal", "low"):
            raise ValueError("quality_outcome must be 'high', 'normal', or 'low'")
        return v

    @field_validator("scenario")
    @classmethod
    def validate_scenario(cls, v: str) -> str:
        allowed = {
            "normal",
            "spc_violation",
            "equipment_failure",
            "contamination",
            "optimization",
            "golden",
        }
        if v not in allowed:
            raise ValueError(f"scenario must be one of {sorted(allowed)}")
        return v


class BulkGenerationRequest(BaseModel):
    """Request schema for bulk batch generation."""

    config: BatchGenerationRequest
    count: int = Field(..., ge=1, le=100)


class BatchGenerationResponse(BaseModel):
    """Response schema for a single generated batch."""

    batch_id: str
    seed_used: int
    generation_time_seconds: float
    record_count: int
    scenario: str


class BulkGenerationResponse(BaseModel):
    """Response schema for bulk batch generation."""

    batches: list[BatchGenerationResponse]
    total_generation_time_seconds: float


class ScenarioInfo(BaseModel):
    """Information about an available scenario template."""

    name: str
    description: str
    typical_use_case: str
    quality_impact: str


class StreamStartRequest(BaseModel):
    """Request to start a real-time streaming session."""

    config: BatchGenerationRequest
    batch_id: str = Field(..., min_length=1, max_length=50)


class StreamStatusResponse(BaseModel):
    """Status of an active streaming session."""

    batch_id: str
    is_active: bool
    current_day: float
    data_points_sent: int
