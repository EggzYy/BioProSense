"""Property-based tests for data integrity verification.

**Property 10: Data Integrity Verification**
**Validates: Requirements 8.9, 8.10, 8.11, 12.1-12.4**

This module uses hypothesis to verify that:
1. All process data has valid SHA-256 checksums
2. Checksum verification correctly detects tampering
3. Checksums are deterministic and reproducible
"""

import pytest
from datetime import datetime, timezone, timedelta
from unittest.mock import AsyncMock, MagicMock
from hypothesis import given, strategies as st, settings, assume

from src.core.audit import (
    calculate_checksum,
    verify_data_integrity,
    DataIntegrityError,
    AuditLogger,
)


# ---------------------------------------------------------------------------
# Hypothesis strategies for generating process data
# ---------------------------------------------------------------------------

@st.composite
def batch_id_strategy(draw):
    """Generate valid batch IDs in format [A-Z]{3}-YYYY-NNN."""
    prefix = ''.join(draw(st.lists(
        st.sampled_from('ABCDEFGHIJKLMNOPQRSTUVWXYZ'),
        min_size=3,
        max_size=3
    )))
    year = draw(st.integers(min_value=2020, max_value=2030))
    sequence = draw(st.integers(min_value=1, max_value=999))
    return f"{prefix}-{year}-{sequence:03d}"


@st.composite
def timestamp_strategy(draw):
    """Generate valid UTC timestamps."""
    # Generate timestamps within a reasonable range (2020-2030)
    year = draw(st.integers(min_value=2020, max_value=2030))
    month = draw(st.integers(min_value=1, max_value=12))
    day = draw(st.integers(min_value=1, max_value=28))  # Safe for all months
    hour = draw(st.integers(min_value=0, max_value=23))
    minute = draw(st.integers(min_value=0, max_value=59))
    second = draw(st.integers(min_value=0, max_value=59))
    
    return datetime(year, month, day, hour, minute, second, tzinfo=timezone.utc)


@st.composite
def parameter_value_strategy(draw):
    """Generate valid parameter values for different process parameters."""
    # Generate realistic parameter values
    # pH: [6.5, 7.5], DO: [20, 80], temperature: [35, 38], etc.
    return draw(st.floats(
        min_value=0.0,
        max_value=100.0,
        allow_nan=False,
        allow_infinity=False,
    ))


@st.composite
def process_data_point(draw):
    """Generate a complete process data point."""
    return {
        "parameter_value": draw(parameter_value_strategy()),
        "timestamp": draw(timestamp_strategy()),
        "batch_id": draw(batch_id_strategy()),
    }


# ---------------------------------------------------------------------------
# Property 10: Data Integrity Verification
# Validates: Requirements 8.9, 8.10, 8.11, 12.1-12.4
# ---------------------------------------------------------------------------

@settings(max_examples=100, deadline=None)
@given(data_point=process_data_point())
def test_checksum_is_valid_sha256_hex_string(data_point):
    """
    **Property 10.1: Checksum Format**
    **Validates: Requirements 12.1, 12.2**
    
    All checksums are valid SHA-256 hex strings (64 characters).
    
    ∀ data_point:
        checksum = calculate_checksum(data_point)
        ⟹ len(checksum) == 64
        ∧ all(c in '0123456789abcdef' for c in checksum)
    """
    # Act
    checksum = calculate_checksum(
        data_point["parameter_value"],
        data_point["timestamp"],
        data_point["batch_id"]
    )
    
    # Assert - Checksum is 64-character hex string
    assert len(checksum) == 64, f"SHA-256 checksum should be 64 characters, got {len(checksum)}"
    assert all(c in '0123456789abcdef' for c in checksum), (
        f"Checksum should only contain hex characters, got: {checksum}"
    )


@settings(max_examples=100, deadline=None)
@given(data_point=process_data_point())
def test_checksum_is_deterministic(data_point):
    """
    **Property 10.2: Checksum Determinism**
    **Validates: Requirements 12.1, 12.2**
    
    Checksums are deterministic - same input always produces same output.
    
    ∀ data_point:
        checksum1 = calculate_checksum(data_point)
        checksum2 = calculate_checksum(data_point)
        ⟹ checksum1 == checksum2
    """
    # Act
    checksum1 = calculate_checksum(
        data_point["parameter_value"],
        data_point["timestamp"],
        data_point["batch_id"]
    )
    checksum2 = calculate_checksum(
        data_point["parameter_value"],
        data_point["timestamp"],
        data_point["batch_id"]
    )
    
    # Assert - Same input produces same checksum
    assert checksum1 == checksum2, (
        f"Checksum should be deterministic, got different values: {checksum1} vs {checksum2}"
    )


@settings(max_examples=100, deadline=None)
@given(
    data_point1=process_data_point(),
    data_point2=process_data_point(),
)
def test_different_data_produces_different_checksums(data_point1, data_point2):
    """
    **Property 10.3: Checksum Uniqueness**
    **Validates: Requirements 12.1, 12.2**
    
    Different data points produce different checksums (with high probability).
    
    ∀ data_point1, data_point2 where data_point1 ≠ data_point2:
        checksum1 = calculate_checksum(data_point1)
        checksum2 = calculate_checksum(data_point2)
        ⟹ checksum1 ≠ checksum2 (with high probability)
    """
    # Assume data points are different
    assume(
        data_point1["parameter_value"] != data_point2["parameter_value"]
        or data_point1["timestamp"] != data_point2["timestamp"]
        or data_point1["batch_id"] != data_point2["batch_id"]
    )
    
    # Act
    checksum1 = calculate_checksum(
        data_point1["parameter_value"],
        data_point1["timestamp"],
        data_point1["batch_id"]
    )
    checksum2 = calculate_checksum(
        data_point2["parameter_value"],
        data_point2["timestamp"],
        data_point2["batch_id"]
    )
    
    # Assert - Different data produces different checksums
    assert checksum1 != checksum2, (
        f"Different data points should produce different checksums. "
        f"Data1: {data_point1}, Data2: {data_point2}"
    )


@settings(max_examples=50, deadline=None)
@given(data_point=process_data_point())
@pytest.mark.asyncio
async def test_valid_checksum_verification_passes(data_point):
    """
    **Property 10.4: Valid Checksum Verification**
    **Validates: Requirements 8.9, 12.3**
    
    Data with valid checksums passes verification.
    
    ∀ data_point:
        checksum = calculate_checksum(data_point)
        ⟹ verify_data_integrity(data_point, checksum) == True
    """
    # Arrange
    mock_session = AsyncMock()
    
    # Calculate valid checksum
    valid_checksum = calculate_checksum(
        data_point["parameter_value"],
        data_point["timestamp"],
        data_point["batch_id"]
    )
    
    # Act
    result = await verify_data_integrity(
        mock_session,
        parameter_value=data_point["parameter_value"],
        timestamp=data_point["timestamp"],
        batch_id=data_point["batch_id"],
        stored_checksum=valid_checksum,
    )
    
    # Assert - Verification passes
    assert result is True, "Valid checksum should pass verification"


@settings(max_examples=50, deadline=None)
@given(
    data_point=process_data_point(),
    tampered_value=parameter_value_strategy(),
)
@pytest.mark.asyncio
async def test_tampered_parameter_value_fails_verification(data_point, tampered_value):
    """
    **Property 10.5: Tampered Data Detection - Parameter Value**
    **Validates: Requirements 8.10, 8.11, 12.4**
    
    Tampering with parameter value is detected by checksum verification.
    
    ∀ data_point, tampered_value where tampered_value ≠ data_point.parameter_value:
        checksum = calculate_checksum(data_point)
        data_point.parameter_value = tampered_value
        ⟹ verify_data_integrity(data_point, checksum) raises DataIntegrityError
    """
    # Assume tampered value is different
    assume(tampered_value != data_point["parameter_value"])
    
    # Arrange
    mock_session = AsyncMock()
    mock_audit_logger = MagicMock(spec=AuditLogger)
    mock_audit_logger.create_entry = AsyncMock()
    
    # Calculate checksum with original value
    original_checksum = calculate_checksum(
        data_point["parameter_value"],
        data_point["timestamp"],
        data_point["batch_id"]
    )
    
    # Act & Assert - Verification with tampered value should raise error
    with pytest.raises(DataIntegrityError) as exc_info:
        await verify_data_integrity(
            mock_session,
            parameter_value=tampered_value,  # Tampered!
            timestamp=data_point["timestamp"],
            batch_id=data_point["batch_id"],
            stored_checksum=original_checksum,
            audit_logger=mock_audit_logger,
        )
    
    # Assert - Error message contains relevant information
    assert "Checksum verification failed" in str(exc_info.value)
    assert data_point["batch_id"] in str(exc_info.value)
    
    # Assert - Audit log entry was created for security event
    mock_audit_logger.create_entry.assert_called_once()
    call_kwargs = mock_audit_logger.create_entry.call_args.kwargs
    assert call_kwargs["action"] == "data_integrity_violation"
    assert call_kwargs["entity_type"] == "process_data"
    assert call_kwargs["details"]["severity"] == "critical"


@settings(max_examples=50, deadline=None)
@given(
    data_point=process_data_point(),
    time_delta_seconds=st.integers(min_value=1, max_value=3600),
)
@pytest.mark.asyncio
async def test_tampered_timestamp_fails_verification(data_point, time_delta_seconds):
    """
    **Property 10.6: Tampered Data Detection - Timestamp**
    **Validates: Requirements 8.10, 8.11, 12.2, 12.4**
    
    Tampering with timestamp is detected by checksum verification.
    
    ∀ data_point, time_delta where time_delta ≠ 0:
        checksum = calculate_checksum(data_point)
        data_point.timestamp += time_delta
        ⟹ verify_data_integrity(data_point, checksum) raises DataIntegrityError
    """
    # Arrange
    mock_session = AsyncMock()
    mock_audit_logger = MagicMock(spec=AuditLogger)
    mock_audit_logger.create_entry = AsyncMock()
    
    # Calculate checksum with original timestamp
    original_checksum = calculate_checksum(
        data_point["parameter_value"],
        data_point["timestamp"],
        data_point["batch_id"]
    )
    
    # Tamper with timestamp
    tampered_timestamp = data_point["timestamp"] + timedelta(seconds=time_delta_seconds)
    
    # Act & Assert - Verification with tampered timestamp should raise error
    with pytest.raises(DataIntegrityError) as exc_info:
        await verify_data_integrity(
            mock_session,
            parameter_value=data_point["parameter_value"],
            timestamp=tampered_timestamp,  # Tampered!
            batch_id=data_point["batch_id"],
            stored_checksum=original_checksum,
            audit_logger=mock_audit_logger,
        )
    
    # Assert - Error message contains relevant information
    assert "Checksum verification failed" in str(exc_info.value)
    
    # Assert - Audit log entry was created for security event
    mock_audit_logger.create_entry.assert_called_once()


@settings(max_examples=50, deadline=None)
@given(
    data_point=process_data_point(),
    tampered_batch_id=batch_id_strategy(),
)
@pytest.mark.asyncio
async def test_tampered_batch_id_fails_verification(data_point, tampered_batch_id):
    """
    **Property 10.7: Tampered Data Detection - Batch ID**
    **Validates: Requirements 8.10, 8.11, 12.2, 12.4**
    
    Tampering with batch_id is detected by checksum verification.
    
    ∀ data_point, tampered_batch_id where tampered_batch_id ≠ data_point.batch_id:
        checksum = calculate_checksum(data_point)
        data_point.batch_id = tampered_batch_id
        ⟹ verify_data_integrity(data_point, checksum) raises DataIntegrityError
    """
    # Assume tampered batch_id is different
    assume(tampered_batch_id != data_point["batch_id"])
    
    # Arrange
    mock_session = AsyncMock()
    mock_audit_logger = MagicMock(spec=AuditLogger)
    mock_audit_logger.create_entry = AsyncMock()
    
    # Calculate checksum with original batch_id
    original_checksum = calculate_checksum(
        data_point["parameter_value"],
        data_point["timestamp"],
        data_point["batch_id"]
    )
    
    # Act & Assert - Verification with tampered batch_id should raise error
    with pytest.raises(DataIntegrityError) as exc_info:
        await verify_data_integrity(
            mock_session,
            parameter_value=data_point["parameter_value"],
            timestamp=data_point["timestamp"],
            batch_id=tampered_batch_id,  # Tampered!
            stored_checksum=original_checksum,
            audit_logger=mock_audit_logger,
        )
    
    # Assert - Error message contains relevant information
    assert "Checksum verification failed" in str(exc_info.value)
    
    # Assert - Audit log entry was created for security event
    mock_audit_logger.create_entry.assert_called_once()


@settings(max_examples=50, deadline=None)
@given(data_point=process_data_point())
def test_checksum_includes_all_required_fields(data_point):
    """
    **Property 10.8: Checksum Field Inclusion**
    **Validates: Requirements 12.2**
    
    Checksums include all required fields: parameter_value, timestamp, batch_id.
    Changing any field produces a different checksum.
    
    ∀ data_point:
        checksum_original = calculate_checksum(data_point)
        ∧ (change parameter_value ⟹ checksum changes)
        ∧ (change timestamp ⟹ checksum changes)
        ∧ (change batch_id ⟹ checksum changes)
    """
    # Calculate original checksum
    checksum_original = calculate_checksum(
        data_point["parameter_value"],
        data_point["timestamp"],
        data_point["batch_id"]
    )
    
    # Change parameter_value
    checksum_diff_value = calculate_checksum(
        data_point["parameter_value"] + 1.0,  # Different value
        data_point["timestamp"],
        data_point["batch_id"]
    )
    
    # Change timestamp
    checksum_diff_time = calculate_checksum(
        data_point["parameter_value"],
        data_point["timestamp"] + timedelta(seconds=1),  # Different timestamp
        data_point["batch_id"]
    )
    
    # Change batch_id
    checksum_diff_batch = calculate_checksum(
        data_point["parameter_value"],
        data_point["timestamp"],
        "XXX-9999-999"  # Different batch_id
    )
    
    # Assert - All checksums are different from original
    assert checksum_original != checksum_diff_value, (
        "Changing parameter_value should change checksum"
    )
    assert checksum_original != checksum_diff_time, (
        "Changing timestamp should change checksum"
    )
    assert checksum_original != checksum_diff_batch, (
        "Changing batch_id should change checksum"
    )


@settings(max_examples=30, deadline=None)
@given(
    data_points=st.lists(
        process_data_point(),
        min_size=1,
        max_size=10,
    )
)
def test_batch_checksum_calculation_is_consistent(data_points):
    """
    **Property 10.9: Batch Checksum Consistency**
    **Validates: Requirements 12.1, 12.2**
    
    Calculating checksums for multiple data points is consistent.
    Each data point gets a unique checksum based on its fields.
    
    ∀ data_points:
        checksums = [calculate_checksum(dp) for dp in data_points]
        ⟹ len(checksums) == len(data_points)
        ∧ all checksums are valid SHA-256 hex strings
    """
    # Act - Calculate checksums for all data points
    checksums = [
        calculate_checksum(
            dp["parameter_value"],
            dp["timestamp"],
            dp["batch_id"]
        )
        for dp in data_points
    ]
    
    # Assert - Correct number of checksums
    assert len(checksums) == len(data_points), (
        f"Should have {len(data_points)} checksums, got {len(checksums)}"
    )
    
    # Assert - All checksums are valid SHA-256 hex strings
    for i, checksum in enumerate(checksums):
        assert len(checksum) == 64, (
            f"Checksum {i} should be 64 characters, got {len(checksum)}"
        )
        assert all(c in '0123456789abcdef' for c in checksum), (
            f"Checksum {i} should only contain hex characters"
        )


@settings(max_examples=30, deadline=None)
@given(data_point=process_data_point())
def test_checksum_handles_timezone_aware_timestamps(data_point):
    """
    **Property 10.10: Timezone Handling**
    **Validates: Requirements 8.2, 12.2**
    
    Checksums handle timezone-aware timestamps correctly.
    UTC timestamps are used consistently.
    
    ∀ data_point with timezone-aware timestamp:
        checksum = calculate_checksum(data_point)
        ⟹ checksum is valid
        ∧ checksum is deterministic
    """
    # Ensure timestamp is timezone-aware (UTC)
    timestamp_utc = data_point["timestamp"]
    assert timestamp_utc.tzinfo == timezone.utc, "Test data should have UTC timezone"
    
    # Act
    checksum = calculate_checksum(
        data_point["parameter_value"],
        timestamp_utc,
        data_point["batch_id"]
    )
    
    # Assert - Checksum is valid
    assert len(checksum) == 64
    assert all(c in '0123456789abcdef' for c in checksum)
    
    # Assert - Checksum is deterministic
    checksum2 = calculate_checksum(
        data_point["parameter_value"],
        timestamp_utc,
        data_point["batch_id"]
    )
    assert checksum == checksum2, "Checksum should be deterministic for timezone-aware timestamps"
