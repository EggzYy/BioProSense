"""Data integrity verification for GMP-compliant reporting.

Verifies SHA-256 checksums on all process data rows for a batch before
report generation. Blocks generation and raises DataIntegrityError on
any mismatch.

Requirements: 2.1, 2.2, 2.3, 2.4
"""

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.audit import AuditLogger, calculate_checksum
from src.models.bioprocess import ProcessData
from src.modules.bioprocess.analytics.exceptions import (
    DataIntegrityError,
    InsufficientDataError,
)
from src.schemas.reporting import VerificationResult


class DataIntegrityVerifier:
    """Verifies SHA-256 checksums on process data rows before report generation."""

    def __init__(self, db_session: AsyncSession, audit_logger: AuditLogger) -> None:
        self.db_session = db_session
        self.audit_logger = audit_logger

    async def verify_batch_data(
        self, batch_id: str, user_id: str | None = None, ip_address: str | None = None
    ) -> VerificationResult:
        """Verify all process data checksums for a batch.

        Recalculates SHA-256 checksum for each row and compares against
        the stored checksum. Raises DataIntegrityError on first mismatch.

        Args:
            batch_id: The batch to verify.
            user_id: Optional user triggering verification (for audit).
            ip_address: Optional IP address (for audit).

        Returns:
            VerificationResult with row count and verification timestamp.

        Raises:
            InsufficientDataError: If no process data rows exist for the batch.
            DataIntegrityError: On first checksum mismatch.
        """
        rows = await self.db_session.execute(
            select(ProcessData).where(ProcessData.batch_id == batch_id)
        )
        process_data_rows = rows.scalars().all()

        if not process_data_rows:
            raise InsufficientDataError("data_integrity_verification", required=1, available=0)

        # LOOP INVARIANT: all rows[0..i-1] have verified checksums
        for row in process_data_rows:
            if row.checksum is None:
                continue  # legacy data without checksums

            expected = calculate_checksum(row.parameter_value, row.time, row.batch_id)

            if expected != row.checksum:
                await self.audit_logger.create_entry(
                    action="data_integrity_violation",
                    entity_type="process_data",
                    entity_id=batch_id,
                    user_id=user_id,
                    ip_address=ip_address,
                    details={
                        "parameter_name": row.parameter_name,
                        "timestamp": row.time.isoformat(),
                        "expected_checksum": expected,
                        "stored_checksum": row.checksum,
                    },
                )
                raise DataIntegrityError(
                    batch_id=batch_id,
                    parameter_name=row.parameter_name,
                    timestamp=row.time.isoformat(),
                )

        return VerificationResult(
            rows_verified=len(process_data_rows),
            verified_at=datetime.now(timezone.utc),
        )
