"""Unit tests for DataIntegrityVerifier.

Tests verify_batch_data() behaviour: success path, checksum mismatch,
no data, and legacy rows without checksums.

Requirements: 2.1, 2.2, 2.3, 2.4
"""

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.core.audit import AuditLogger, calculate_checksum
from src.modules.bioprocess.analytics.exceptions import (
    DataIntegrityError,
    InsufficientDataError,
)
from src.modules.bioprocess.reporting.data_integrity import DataIntegrityVerifier
from src.schemas.reporting import VerificationResult


def _make_row(batch_id: str, parameter_name: str, value: float, time: datetime, checksum: str | None = "auto"):
    """Create a mock ProcessData row."""
    row = MagicMock()
    row.batch_id = batch_id
    row.parameter_name = parameter_name
    row.parameter_value = value
    row.time = time
    if checksum == "auto":
        row.checksum = calculate_checksum(value, time, batch_id)
    else:
        row.checksum = checksum
    return row


@pytest.fixture()
def db_session():
    return AsyncMock()


@pytest.fixture()
def audit_logger(db_session):
    logger = MagicMock(spec=AuditLogger)
    logger.create_entry = AsyncMock()
    return logger


@pytest.fixture()
def verifier(db_session, audit_logger):
    return DataIntegrityVerifier(db_session, audit_logger)


# --- Success path ---

@pytest.mark.asyncio
async def test_verify_batch_data_success(verifier, db_session):
    """All rows with valid checksums returns VerificationResult."""
    t1 = datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
    t2 = datetime(2024, 1, 1, 13, 0, 0, tzinfo=timezone.utc)
    rows = [
        _make_row("B-001", "pH", 7.0, t1),
        _make_row("B-001", "DO", 40.0, t2),
    ]

    result_mock = MagicMock()
    result_mock.scalars.return_value.all.return_value = rows
    db_session.execute = AsyncMock(return_value=result_mock)

    result = await verifier.verify_batch_data("B-001")

    assert isinstance(result, VerificationResult)
    assert result.rows_verified == 2
    assert result.verified_at.tzinfo is not None


# --- Checksum mismatch ---

@pytest.mark.asyncio
async def test_verify_batch_data_mismatch_raises(verifier, db_session, audit_logger):
    """A tampered checksum raises DataIntegrityError and logs the violation."""
    t1 = datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
    bad_row = _make_row("B-001", "pH", 7.0, t1, checksum="bad" * 16)  # 48 chars, wrong

    result_mock = MagicMock()
    result_mock.scalars.return_value.all.return_value = [bad_row]
    db_session.execute = AsyncMock(return_value=result_mock)

    with pytest.raises(DataIntegrityError) as exc_info:
        await verifier.verify_batch_data("B-001", user_id="u1", ip_address="10.0.0.1")

    assert exc_info.value.batch_id == "B-001"
    assert exc_info.value.parameter_name == "pH"

    # Audit logger should have been called with violation details
    audit_logger.create_entry.assert_awaited_once()
    call_kwargs = audit_logger.create_entry.call_args.kwargs
    assert call_kwargs["action"] == "data_integrity_violation"
    assert call_kwargs["entity_type"] == "process_data"
    assert call_kwargs["entity_id"] == "B-001"
    assert call_kwargs["user_id"] == "u1"
    assert call_kwargs["ip_address"] == "10.0.0.1"
    assert call_kwargs["details"]["parameter_name"] == "pH"


# --- No data ---

@pytest.mark.asyncio
async def test_verify_batch_data_no_rows_raises(verifier, db_session):
    """Empty result set raises InsufficientDataError."""
    result_mock = MagicMock()
    result_mock.scalars.return_value.all.return_value = []
    db_session.execute = AsyncMock(return_value=result_mock)

    with pytest.raises(InsufficientDataError) as exc_info:
        await verifier.verify_batch_data("B-EMPTY")

    assert exc_info.value.required == 1
    assert exc_info.value.available == 0


# --- Legacy rows (checksum is None) ---

@pytest.mark.asyncio
async def test_verify_batch_data_skips_null_checksums(verifier, db_session):
    """Rows with checksum=None are skipped (legacy data)."""
    t1 = datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
    t2 = datetime(2024, 1, 1, 13, 0, 0, tzinfo=timezone.utc)
    rows = [
        _make_row("B-001", "pH", 7.0, t1, checksum=None),  # legacy
        _make_row("B-001", "DO", 40.0, t2),  # valid checksum
    ]

    result_mock = MagicMock()
    result_mock.scalars.return_value.all.return_value = rows
    db_session.execute = AsyncMock(return_value=result_mock)

    result = await verifier.verify_batch_data("B-001")

    assert result.rows_verified == 2  # both counted


# --- Mismatch stops at first bad row ---

@pytest.mark.asyncio
async def test_verify_stops_at_first_mismatch(verifier, db_session, audit_logger):
    """Verification raises on the first bad row; subsequent rows are not checked."""
    t1 = datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
    t2 = datetime(2024, 1, 1, 13, 0, 0, tzinfo=timezone.utc)
    rows = [
        _make_row("B-001", "pH", 7.0, t1, checksum="0" * 64),  # bad
        _make_row("B-001", "DO", 40.0, t2),  # good but never reached
    ]

    result_mock = MagicMock()
    result_mock.scalars.return_value.all.return_value = rows
    db_session.execute = AsyncMock(return_value=result_mock)

    with pytest.raises(DataIntegrityError) as exc_info:
        await verifier.verify_batch_data("B-001")

    assert exc_info.value.parameter_name == "pH"
    # Only one audit call for the first mismatch
    assert audit_logger.create_entry.await_count == 1
