"""Initial schema: batches, process_data hypertable, audit_log

Revision ID: 0001
Revises: None
Create Date: 2026-02-25
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Enable TimescaleDB extension
    op.execute("CREATE EXTENSION IF NOT EXISTS timescaledb;")

    # --- batches ---
    op.create_table(
        "batches",
        sa.Column("batch_id", sa.String(50), primary_key=True),
        sa.Column("product", sa.String(100), nullable=False),
        sa.Column("start_date", sa.DateTime(timezone=True), nullable=False),
        sa.Column("end_date", sa.DateTime(timezone=True), nullable=True),
        sa.Column("facility", sa.String(50), nullable=False),
        sa.Column("bioreactor_id", sa.String(50), nullable=False),
        sa.Column("scale_liters", sa.Float, nullable=False),
        sa.Column("final_titer_g_l", sa.Float, nullable=True),
        sa.Column("final_viability_pct", sa.Float, nullable=True),
        sa.Column("quality_status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("NOW()"), nullable=False),
    )

    # --- process_data (will be converted to hypertable) ---
    op.create_table(
        "process_data",
        sa.Column("time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("batch_id", sa.String(50), sa.ForeignKey("batches.batch_id"), nullable=False),
        sa.Column("parameter_name", sa.String(50), nullable=False),
        sa.Column("parameter_value", sa.Float, nullable=False),
        sa.Column("unit", sa.String(20), nullable=True),
        sa.Column("data_source", sa.String(50), nullable=True),
        sa.Column("checksum", sa.String(64), nullable=True),
        sa.PrimaryKeyConstraint("time", "batch_id", "parameter_name"),
    )

    # Convert process_data to TimescaleDB hypertable
    op.execute("SELECT create_hypertable('process_data', 'time', if_not_exists => TRUE);")

    # Performance indexes
    op.create_index("idx_pd_batch", "process_data", ["batch_id", sa.text("time DESC")])
    op.create_index("idx_pd_param", "process_data", ["parameter_name", sa.text("time DESC")])

    # --- audit_log (immutable, append-only) ---
    op.create_table(
        "audit_log",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("event_time", sa.DateTime(timezone=True), server_default=sa.text("NOW()"), nullable=False),
        sa.Column("user_id", sa.String(100), nullable=True),
        sa.Column("action", sa.String(100), nullable=False),
        sa.Column("entity_type", sa.String(50), nullable=True),
        sa.Column("entity_id", sa.String(100), nullable=True),
        sa.Column("details", JSONB, nullable=True),
        sa.Column("ip_address", sa.String(45), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("audit_log")
    op.drop_index("idx_pd_param", table_name="process_data")
    op.drop_index("idx_pd_batch", table_name="process_data")
    op.drop_table("process_data")
    op.drop_table("batches")
