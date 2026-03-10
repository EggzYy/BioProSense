"""SQLAlchemy ORM models for the Automated Reporting module.

Tables: reports, electronic_signatures.
Supports GMP-compliant report lifecycle and 21 CFR Part 11 electronic signatures.
"""

from enum import StrEnum

from sqlalchemy import Column, DateTime, ForeignKey, Index, String, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from src.core.database import Base


class ReportType(StrEnum):
    BATCH = "batch"
    WEEKLY_TREND = "weekly_trend"
    MONTHLY_DASHBOARD = "monthly_dashboard"


class ReportStatus(StrEnum):
    GENERATING = "generating"
    GENERATED = "generated"
    ANALYST_SIGNED = "analyst_signed"
    APPROVED = "approved"
    FAILED = "failed"


class SignatureRole(StrEnum):
    ANALYST = "analyst"
    APPROVER = "approver"


class ReportRecord(Base):
    """Report metadata including type, status, file path, checksum, and generation timestamp."""

    __tablename__ = "reports"

    id = Column(String(50), primary_key=True)  # UUID4
    report_type = Column(String(30), nullable=False)
    batch_id = Column(String(50), ForeignKey("batches.batch_id"), nullable=True)
    title = Column(String(200), nullable=False)
    status = Column(String(30), nullable=False, default=ReportStatus.GENERATING)
    file_path = Column(String(500), nullable=False)
    file_checksum = Column(String(64), nullable=False)  # SHA-256 hex digest
    generated_by = Column(String(100), nullable=True)  # user_id or "system"
    generated_at = Column(DateTime(timezone=True), server_default=text("NOW()"))
    period_start = Column(DateTime(timezone=True), nullable=True)
    period_end = Column(DateTime(timezone=True), nullable=True)
    metadata_json = Column(JSONB, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=text("NOW()"))

    signatures = relationship("ElectronicSignature", back_populates="report", lazy="selectin")

    __table_args__ = (
        Index("ix_reports_batch_id", "batch_id"),
        Index("ix_reports_report_type", "report_type"),
        Index("ix_reports_status", "status"),
    )


class ElectronicSignature(Base):
    """21 CFR Part 11 electronic signature record for a report."""

    __tablename__ = "electronic_signatures"

    id = Column(String(50), primary_key=True)  # UUID4
    report_id = Column(String(50), ForeignKey("reports.id"), nullable=False)
    user_id = Column(String(100), nullable=False)
    full_name = Column(String(200), nullable=False)
    role = Column(String(30), nullable=False)  # analyst | approver
    meaning = Column(String(500), nullable=False)  # e.g. "Reviewed and verified"
    ip_address = Column(String(45), nullable=False)
    signed_at = Column(DateTime(timezone=True), server_default=text("NOW()"))

    report = relationship("ReportRecord", back_populates="signatures")

    __table_args__ = (
        Index("ix_esig_report_id", "report_id"),
        Index("ix_esig_user_id", "user_id"),
    )
