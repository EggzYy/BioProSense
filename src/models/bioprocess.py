"""SQLAlchemy ORM models for the Bioprocess Data Analytics Engine.

Tables: batches, process_data (TimescaleDB hypertable), audit_log.
"""

from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, Index, Integer, String, text
from sqlalchemy.orm import relationship

from src.core.audit import AuditLog  # noqa: F401 — re-exported for convenience
from src.core.database import Base


class Batch(Base):
    __tablename__ = "batches"

    batch_id = Column(String(50), primary_key=True)
    product = Column(String(100), nullable=False)
    start_date = Column(DateTime(timezone=True), nullable=False)
    end_date = Column(DateTime(timezone=True), nullable=True)
    facility = Column(String(50), nullable=False)
    bioreactor_id = Column(String(50), nullable=False)
    scale_liters = Column(Float, nullable=False)
    final_titer_g_l = Column(Float, nullable=True)
    final_viability_pct = Column(Float, nullable=True)
    quality_status = Column(String(20), nullable=False, server_default="pending")
    created_at = Column(DateTime(timezone=True), server_default=text("NOW()"), nullable=False)

    # Synthetic data metadata
    is_synthetic = Column(Boolean, nullable=False, server_default=text("FALSE"))
    generation_seed = Column(Integer, nullable=True)
    generation_scenario = Column(String(50), nullable=True)
    generation_timestamp = Column(DateTime(timezone=True), nullable=True)

    process_data = relationship("ProcessData", back_populates="batch", lazy="noload")


class ProcessData(Base):
    __tablename__ = "process_data"

    time = Column(DateTime(timezone=True), primary_key=True, nullable=False)
    batch_id = Column(
        String(50),
        ForeignKey("batches.batch_id"),
        primary_key=True,
        nullable=False,
    )
    parameter_name = Column(String(50), primary_key=True, nullable=False)
    parameter_value = Column(Float, nullable=False)
    unit = Column(String(20), nullable=True)
    data_source = Column(String(50), nullable=True)
    checksum = Column(String(64), nullable=True)

    batch = relationship("Batch", back_populates="process_data")

    __table_args__ = (
        Index("idx_pd_batch_time", "batch_id", "time"),
        Index("idx_pd_param_time", "parameter_name", "time"),
        Index("idx_pd_batch_param_time", "batch_id", "parameter_name", "time"),
    )
