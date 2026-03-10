"""Pydantic schemas and context dataclasses for the Automated Reporting module.

Request/response models for report generation, signing, and retrieval.
Context dataclasses for passing data to PDF generators.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING

from pydantic import BaseModel, Field

from src.models.reporting import ReportStatus, ReportType

if TYPE_CHECKING:
    from src.models.bioprocess import Batch
    from src.modules.bioprocess.analytics.spc import SPCChartResult
    from src.schemas.bioprocess import LIMSResult


# --- API Request schemas ---


class ReportGenerateRequest(BaseModel):
    batch_id: str = Field(min_length=1, max_length=50)


class SignReportRequest(BaseModel):
    meaning: str = Field(min_length=1, max_length=500, description="Meaning of signature per 21 CFR Part 11")


# Alias for design doc naming convention
SignatureRequest = SignReportRequest


class WeeklyTrendRequest(BaseModel):
    """Optional request body for weekly trend generation."""

    week_start: str | None = Field(None, description="ISO-8601 date for week start; defaults to previous Monday")


class MonthlyDashboardRequest(BaseModel):
    """Request body for monthly dashboard generation."""

    year: int = Field(..., ge=2020, le=2100)
    month: int = Field(..., ge=1, le=12)


# --- API Response schemas ---


class SignatureResponse(BaseModel):
    id: str
    user_id: str
    full_name: str
    role: str
    meaning: str
    ip_address: str
    signed_at: datetime

    model_config = {"from_attributes": True}



class ReportResponse(BaseModel):
    id: str
    report_type: ReportType
    batch_id: str | None
    title: str
    status: ReportStatus
    file_path: str
    file_checksum: str
    generated_by: str | None
    generated_at: datetime
    signatures: list[SignatureResponse] = []

    model_config = {"from_attributes": True}


class ReportSummaryResponse(BaseModel):
    """Report metadata returned in list responses (no signatures)."""

    id: str
    report_type: ReportType
    batch_id: str | None = None
    title: str
    status: ReportStatus
    file_checksum: str
    generated_by: str | None = None
    generated_at: datetime
    period_start: datetime | None = None
    period_end: datetime | None = None

    model_config = {"from_attributes": True}


class ReportDetailResponse(ReportSummaryResponse):
    """Report detail including electronic signatures."""

    file_path: str
    signatures: list[SignatureResponse] = []


# --- Aggregation data schemas ---


class WeeklyTrendData(BaseModel):
    week_start: datetime
    week_end: datetime
    batch_count: int
    mean_titer: float | None
    mean_viability: float | None
    spc_violation_count: int
    batches_released: int
    batches_rejected: int


class MonthlyDashboardData(BaseModel):
    year: int
    month: int
    oee_proxy: float = Field(ge=0.0, le=1.0)
    right_first_time_rate: float = Field(ge=0.0, le=1.0)
    average_titer: float | None
    target_titer: float
    batch_count: int
    batches_on_target: int


# --- Context dataclasses for PDF generators ---


@dataclass
class VerificationResult:
    """Result of data integrity verification."""

    rows_verified: int
    verified_at: datetime


@dataclass
class BatchReportContext:
    """All data needed to generate a batch PDF report."""

    batch: Batch
    process_data: dict[str, list]  # parameter_name → time-series values
    spc_results: list[SPCChartResult] = field(default_factory=list)
    lims_results: list[LIMSResult] = field(default_factory=list)
    generated_at: datetime | None = None


@dataclass
class WeeklyTrendContext:
    """All data needed to generate a weekly trend PDF."""

    week_start: datetime
    week_end: datetime
    aggregates: WeeklyTrendData
    batch_list: list[Batch] = field(default_factory=list)


@dataclass
class MonthlyDashboardContext:
    """All data needed to generate a monthly dashboard PDF."""

    year: int
    month: int
    data: MonthlyDashboardData
