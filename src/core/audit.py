"""Immutable audit trail for GMP compliance (21 CFR Part 11).

All data transformations, predictions, and report actions are logged here.
Audit records are append-only — no updates or deletes permitted.
"""

import hashlib
import logging
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import Column, DateTime, String, BigInteger, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import Base

logger = logging.getLogger(__name__)


class AuditLog(Base):
    __tablename__ = "audit_log"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    event_time = Column(DateTime(timezone=True), server_default=text("NOW()"), nullable=False)
    user_id = Column(String(100), nullable=True)
    action = Column(String(100), nullable=False)
    entity_type = Column(String(50), nullable=True)
    entity_id = Column(String(100), nullable=True)
    details = Column(JSONB, nullable=True)
    ip_address = Column(String(45), nullable=True)


async def log_audit_event(
    db: AsyncSession,
    *,
    action: str,
    user_id: str | None = None,
    entity_type: str | None = None,
    entity_id: str | None = None,
    details: dict[str, Any] | None = None,
    ip_address: str | None = None,
) -> AuditLog:
    """Append an immutable audit record."""
    entry = AuditLog(
        event_time=datetime.now(timezone.utc),
        user_id=user_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        details=details,
        ip_address=ip_address,
    )
    db.add(entry)
    await db.flush()
    logger.info(
        "Audit: action=%s entity=%s/%s user=%s",
        action,
        entity_type,
        entity_id,
        user_id,
    )
    return entry


class AuditLogger:
    """GMP-compliant audit logger for batch analytics operations.
    
    Provides immutable audit trail per 21 CFR Part 11 requirements.
    All entries are append-only with no UPDATE or DELETE operations permitted.
    """

    def __init__(self, db_session: AsyncSession):
        """Initialize AuditLogger with database session.
        
        Args:
            db_session: SQLAlchemy async session for database operations
        """
        self.db_session = db_session

    async def create_entry(
        self,
        *,
        action: str,
        entity_type: str,
        entity_id: str,
        user_id: str | None = None,
        details: dict[str, Any] | None = None,
        ip_address: str | None = None,
    ) -> AuditLog:
        """Create an immutable audit log entry.
        
        Records all required fields for GMP compliance including event_time,
        user_id, action, entity_type, entity_id, details, and ip_address.
        
        Args:
            action: Action type (e.g., 'batch_comparison', 'golden_batch_identification')
            entity_type: Type of entity being operated on (e.g., 'batch', 'analysis')
            entity_id: Identifier of the entity
            user_id: Authenticated user identifier (optional)
            details: JSON-serializable dict with operation details (optional)
            ip_address: User's IP address (optional)
        
        Returns:
            AuditLog: Created audit log entry
        
        Raises:
            TypeError: If details is not JSON-serializable
        
        Note:
            - event_time is automatically set to current UTC time
            - All entries are immutable - no UPDATE/DELETE operations allowed
            - Details must be JSON-serializable for GMP compliance
        """
        # Validate that details is JSON-serializable if provided
        if details is not None:
            import json
            try:
                json.dumps(details)
            except (TypeError, ValueError) as e:
                raise TypeError(f"Details must be JSON-serializable: {e}")
        
        return await log_audit_event(
            self.db_session,
            action=action,
            user_id=user_id,
            entity_type=entity_type,
            entity_id=entity_id,
            details=details,
            ip_address=ip_address,
        )


def compute_sha256(data: bytes) -> str:
    """Compute SHA-256 hex digest for data integrity verification."""
    return hashlib.sha256(data).hexdigest()


def calculate_checksum(parameter_value: float, timestamp: datetime, batch_id: str) -> str:
    """Calculate SHA-256 checksum for process data integrity verification.
    
    Per Requirement 12.2, checksums include parameter_value, timestamp, and batch_id
    in the hash input to ensure data has not been tampered with.
    
    Args:
        parameter_value: The measured parameter value
        timestamp: The measurement timestamp
        batch_id: The batch identifier
    
    Returns:
        str: 64-character SHA-256 hex digest
    
    Example:
        >>> from datetime import datetime, timezone
        >>> checksum = calculate_checksum(7.2, datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc), "BIO-2024-001")
        >>> len(checksum)
        64
    """
    # Convert timestamp to ISO format string for consistent hashing
    timestamp_str = timestamp.isoformat() if timestamp.tzinfo else timestamp.replace(tzinfo=timezone.utc).isoformat()
    
    # Combine all fields into a single string for hashing
    data_string = f"{parameter_value}|{timestamp_str}|{batch_id}"
    
    # Compute SHA-256 checksum
    return compute_sha256(data_string.encode('utf-8'))


async def verify_data_integrity(
    db: AsyncSession,
    *,
    parameter_value: float,
    timestamp: datetime,
    batch_id: str,
    stored_checksum: str,
    audit_logger: AuditLogger | None = None,
    user_id: str | None = None,
    ip_address: str | None = None,
) -> bool:
    """Verify data integrity by comparing calculated and stored checksums.
    
    Per Requirements 8.9, 8.10, 8.11, 12.3, 12.4:
    - Verifies SHA-256 checksums for data integrity
    - Raises DataIntegrityError on checksum mismatch
    - Logs critical security events for integrity violations
    
    Args:
        db: Database session for audit logging
        parameter_value: The measured parameter value
        timestamp: The measurement timestamp
        batch_id: The batch identifier
        stored_checksum: The checksum stored with the data
        audit_logger: Optional AuditLogger instance for logging violations
        user_id: Optional user identifier for audit trail
        ip_address: Optional IP address for audit trail
    
    Returns:
        bool: True if checksum verification passes
    
    Raises:
        DataIntegrityError: If calculated checksum does not match stored checksum
    
    Example:
        >>> from datetime import datetime, timezone
        >>> # Calculate checksum when storing data
        >>> checksum = calculate_checksum(7.2, datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc), "BIO-2024-001")
        >>> # Later, verify data integrity
        >>> await verify_data_integrity(db, parameter_value=7.2, timestamp=datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc), 
        ...                            batch_id="BIO-2024-001", stored_checksum=checksum)
        True
    """
    # Calculate checksum from current data
    calculated_checksum = calculate_checksum(parameter_value, timestamp, batch_id)
    
    # Compare checksums
    if calculated_checksum != stored_checksum:
        # Log critical security event for integrity violation
        logger.critical(
            "DATA INTEGRITY VIOLATION: Checksum mismatch for batch=%s timestamp=%s. "
            "Expected=%s, Got=%s",
            batch_id,
            timestamp,
            stored_checksum,
            calculated_checksum
        )
        
        # Create audit log entry for security event if audit_logger provided
        if audit_logger:
            await audit_logger.create_entry(
                action="data_integrity_violation",
                entity_type="process_data",
                entity_id=batch_id,
                user_id=user_id,
                details={
                    "batch_id": batch_id,
                    "timestamp": timestamp.isoformat(),
                    "parameter_value": parameter_value,
                    "expected_checksum": stored_checksum,
                    "calculated_checksum": calculated_checksum,
                    "severity": "critical"
                },
                ip_address=ip_address
            )
        
        # Raise DataIntegrityError to block the operation
        raise DataIntegrityError(
            f"Checksum verification failed for batch {batch_id} at {timestamp}. "
            f"Expected {stored_checksum}, got {calculated_checksum}. "
            f"Data may have been tampered with."
        )
    
    return True


class DataIntegrityError(Exception):
    """Raised when a SHA-256 checksum verification fails."""
