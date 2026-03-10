"""Add reports and electronic_signatures tables for Automated Reporting (M1.4)

Revision ID: 0002
Revises: 0001
Create Date: 2026-03-09
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0002"
down_revision: Union[str, None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # --- reports ---
    op.create_table(
        "reports",
        sa.Column("id", sa.String(50), primary_key=True),
        sa.Column("report_type", sa.String(30), nullable=False),
        sa.Column("batch_id", sa.String(50), sa.ForeignKey("batches.batch_id"), nullable=True),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("status", sa.String(30), nullable=False, server_default="generating"),
        sa.Column("file_path", sa.String(500), nullable=False),
        sa.Column("file_checksum", sa.String(64), nullable=False),
        sa.Column("generated_by", sa.String(100), nullable=True),
        sa.Column("generated_at", sa.DateTime(timezone=True), server_default=sa.text("NOW()")),
        sa.Column("period_start", sa.DateTime(timezone=True), nullable=True),
        sa.Column("period_end", sa.DateTime(timezone=True), nullable=True),
        sa.Column("metadata_json", JSONB, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("NOW()")),
    )
    op.create_index("ix_reports_batch_id", "reports", ["batch_id"])
    op.create_index("ix_reports_report_type", "reports", ["report_type"])
    op.create_index("ix_reports_status", "reports", ["status"])

    # --- electronic_signatures ---
    op.create_table(
        "electronic_signatures",
        sa.Column("id", sa.String(50), primary_key=True),
        sa.Column("report_id", sa.String(50), sa.ForeignKey("reports.id"), nullable=False),
        sa.Column("user_id", sa.String(100), nullable=False),
        sa.Column("full_name", sa.String(200), nullable=False),
        sa.Column("role", sa.String(30), nullable=False),
        sa.Column("meaning", sa.String(500), nullable=False),
        sa.Column("ip_address", sa.String(45), nullable=False),
        sa.Column("signed_at", sa.DateTime(timezone=True), server_default=sa.text("NOW()")),
    )
    op.create_index("ix_esig_report_id", "electronic_signatures", ["report_id"])
    op.create_index("ix_esig_user_id", "electronic_signatures", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_esig_user_id", table_name="electronic_signatures")
    op.drop_index("ix_esig_report_id", table_name="electronic_signatures")
    op.drop_table("electronic_signatures")
    op.drop_index("ix_reports_status", table_name="reports")
    op.drop_index("ix_reports_report_type", table_name="reports")
    op.drop_index("ix_reports_batch_id", table_name="reports")
    op.drop_table("reports")
