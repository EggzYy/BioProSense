"""Add synthetic data tracking columns to batches table.

Revision ID: 0003
Revises: 0002
Create Date: 2026-03-14
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0003"
down_revision: Union[str, None] = "0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "batches",
        sa.Column("is_synthetic", sa.Boolean(), server_default=sa.text("FALSE"), nullable=False),
    )
    op.add_column(
        "batches",
        sa.Column("generation_seed", sa.Integer(), nullable=True),
    )
    op.add_column(
        "batches",
        sa.Column("generation_scenario", sa.String(50), nullable=True),
    )
    op.add_column(
        "batches",
        sa.Column("generation_timestamp", sa.DateTime(timezone=True), nullable=True),
    )

    # Index for filtering synthetic vs production batches
    op.create_index("idx_batches_is_synthetic", "batches", ["is_synthetic"])
    # Partial index on scenario for synthetic-only queries
    op.execute(
        "CREATE INDEX idx_batches_generation_scenario "
        "ON batches (generation_scenario) WHERE is_synthetic = TRUE;"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS idx_batches_generation_scenario;")
    op.drop_index("idx_batches_is_synthetic", table_name="batches")
    op.drop_column("batches", "generation_timestamp")
    op.drop_column("batches", "generation_scenario")
    op.drop_column("batches", "generation_seed")
    op.drop_column("batches", "is_synthetic")
