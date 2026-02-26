"""
Unit tests for AuditLogger class.

Tests verify GMP compliance requirements including:
- Audit entry creation with all required fields
- Immutability constraints
- JSON serialization of details
- UTC timestamp handling
- Data integrity verification
"""

import json
from datetime import datetime, timezone
from unittest.mock import AsyncMock, Mock, patch

import pytest

from src.core.audit import AuditLog, AuditLogger, compute_sha256, DataIntegrityError


class TestAuditLogModel:
    """Tests for AuditLog SQLAlchemy model."""

    def test_audit_log_model_has_required_fields(self):
        """Test AuditLog model has all required fields for GMP compliance."""
        # Verify model has all required columns
        assert hasattr(AuditLog, 'id')
        assert hasattr(AuditLog, 'event_time')
        assert hasattr(AuditLog, 'user_id')
        assert hasattr(AuditLog, 'action')
        assert hasattr(AuditLog, 'entity_type')
        assert hasattr(AuditLog, 'entity_id')
        assert hasattr(AuditLog, 'details')
        assert hasattr(AuditLog, 'ip_address')

    def test_audit_log_table_name(self):
        """Test AuditLog uses correct table name."""
        assert AuditLog.__tablename__ == 'audit_log'


class TestAuditLogger:
    """Tests for AuditLogger class."""

    @pytest.fixture
    def mock_db_session(self):
        """Create mock database session."""
        session = AsyncMock()
        session.add = Mock()
        session.flush = AsyncMock()
        return session

    @pytest.fixture
    def audit_logger(self, mock_db_session):
        """Create AuditLogger instance with mock session."""
        return AuditLogger(mock_db_session)

    @pytest.mark.asyncio
    async def test_create_entry_with_all_fields(self, audit_logger, mock_db_session):
        """Test audit entry creation with all required fields present."""
        # Arrange
        action = "batch_comparison"
        entity_type = "batch"
        entity_id = "BIO-2024-001,BIO-2024-002"
        user_id = "analyst-001"
        details = {
            "metrics": ["pH", "DO", "temperature"],
            "reference_batch": "BIO-2024-001",
            "alignment_method": "interpolation",
            "deviation_scores": {"BIO-2024-002": 15.3}
        }
        ip_address = "192.168.1.100"

        # Act
        entry = await audit_logger.create_entry(
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            user_id=user_id,
            details=details,
            ip_address=ip_address
        )

        # Assert
        assert entry is not None
        assert entry.action == action
        assert entry.entity_type == entity_type
        assert entry.entity_id == entity_id
        assert entry.user_id == user_id
        assert entry.details == details
        assert entry.ip_address == ip_address
        assert entry.event_time is not None
        assert entry.event_time.tzinfo is not None  # Ensure timezone-aware

        # Verify database operations
        mock_db_session.add.assert_called_once()
        mock_db_session.flush.assert_called_once()

    @pytest.mark.asyncio
    async def test_create_entry_minimal_fields(self, audit_logger, mock_db_session):
        """Test audit entry creation with only required fields."""
        # Arrange
        action = "spc_chart_generation"
        entity_type = "analysis"
        entity_id = "SPC-001"

        # Act
        entry = await audit_logger.create_entry(
            action=action,
            entity_type=entity_type,
            entity_id=entity_id
        )

        # Assert
        assert entry is not None
        assert entry.action == action
        assert entry.entity_type == entity_type
        assert entry.entity_id == entity_id
        assert entry.user_id is None
        assert entry.details is None
        assert entry.ip_address is None
        assert entry.event_time is not None

    @pytest.mark.asyncio
    async def test_create_entry_json_serializable_details(self, audit_logger):
        """Test that details field accepts JSON-serializable data."""
        # Arrange
        details = {
            "string": "value",
            "number": 42,
            "float": 3.14,
            "boolean": True,
            "null": None,
            "list": [1, 2, 3],
            "nested": {"key": "value"}
        }

        # Act
        entry = await audit_logger.create_entry(
            action="test_action",
            entity_type="test",
            entity_id="TEST-001",
            details=details
        )

        # Assert
        assert entry.details == details
        # Verify it's actually JSON-serializable
        json_str = json.dumps(entry.details)
        assert json.loads(json_str) == details

    @pytest.mark.asyncio
    async def test_create_entry_non_json_serializable_details_raises_error(self, audit_logger):
        """Test that non-JSON-serializable details raise TypeError."""
        # Arrange
        class NonSerializable:
            pass

        details = {"object": NonSerializable()}

        # Act & Assert
        with pytest.raises(TypeError) as exc_info:
            await audit_logger.create_entry(
                action="test_action",
                entity_type="test",
                entity_id="TEST-001",
                details=details
            )
        
        assert "JSON-serializable" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_create_entry_utc_timestamp(self, audit_logger):
        """Test that event_time is recorded in UTC."""
        # Act
        before = datetime.now(timezone.utc)
        entry = await audit_logger.create_entry(
            action="test_action",
            entity_type="test",
            entity_id="TEST-001"
        )
        after = datetime.now(timezone.utc)

        # Assert
        assert entry.event_time is not None
        assert entry.event_time.tzinfo == timezone.utc
        assert before <= entry.event_time <= after

    @pytest.mark.asyncio
    async def test_create_entry_batch_comparison_action(self, audit_logger):
        """Test audit entry for batch comparison operation."""
        # Arrange
        details = {
            "batch_ids": ["BIO-2024-001", "BIO-2024-002", "BIO-2024-003"],
            "metrics": ["pH", "DO", "temperature"],
            "reference_batch": "BIO-2024-001",
            "alignment_method": "dtw",
            "deviation_scores": {
                "BIO-2024-001": 0.0,
                "BIO-2024-002": 12.5,
                "BIO-2024-003": 25.8
            }
        }

        # Act
        entry = await audit_logger.create_entry(
            action="batch_comparison",
            entity_type="batch",
            entity_id="BIO-2024-001,BIO-2024-002,BIO-2024-003",
            user_id="engineer-001",
            details=details,
            ip_address="10.0.0.50"
        )

        # Assert
        assert entry.action == "batch_comparison"
        assert entry.entity_type == "batch"
        assert "BIO-2024-001" in entry.entity_id
        assert entry.details["alignment_method"] == "dtw"
        assert len(entry.details["deviation_scores"]) == 3

    @pytest.mark.asyncio
    async def test_create_entry_golden_batch_identification_action(self, audit_logger):
        """Test audit entry for golden batch identification operation."""
        # Arrange
        details = {
            "candidate_batches": ["BIO-2024-001", "BIO-2024-002", "BIO-2024-003"],
            "golden_batch_id": "BIO-2024-002",
            "composite_scores": {
                "BIO-2024-001": 85.3,
                "BIO-2024-002": 92.7,
                "BIO-2024-003": 78.9
            },
            "criteria_weights": {
                "final_titer_g_l": 0.35,
                "final_viability_pct": 0.25,
                "process_stability": 0.20,
                "impurity_score": 0.20
            }
        }

        # Act
        entry = await audit_logger.create_entry(
            action="golden_batch_identification",
            entity_type="batch",
            entity_id="BIO-2024-002",
            user_id="analyst-002",
            details=details
        )

        # Assert
        assert entry.action == "golden_batch_identification"
        assert entry.details["golden_batch_id"] == "BIO-2024-002"
        assert entry.details["composite_scores"]["BIO-2024-002"] == 92.7

    @pytest.mark.asyncio
    async def test_create_entry_multivariate_analysis_action(self, audit_logger):
        """Test audit entry for multivariate analysis operation."""
        # Arrange
        details = {
            "batch_id": "BIO-2024-001",
            "variables": ["pH", "DO", "temperature", "glucose", "lactate"],
            "n_components": 3,
            "explained_variance": [0.45, 0.28, 0.15],
            "include_pls": False
        }

        # Act
        entry = await audit_logger.create_entry(
            action="multivariate_analysis",
            entity_type="analysis",
            entity_id="MVA-001",
            user_id="scientist-001",
            details=details
        )

        # Assert
        assert entry.action == "multivariate_analysis"
        assert entry.entity_type == "analysis"
        assert entry.details["n_components"] == 3
        assert len(entry.details["explained_variance"]) == 3

    @pytest.mark.asyncio
    async def test_create_entry_spc_chart_generation_action(self, audit_logger):
        """Test audit entry for SPC chart generation operation."""
        # Arrange
        details = {
            "batch_id": "BIO-2024-001",
            "parameter_name": "pH",
            "data_points": 336,
            "violations": [
                {
                    "rule_number": 1,
                    "rule_description": "One point beyond 3σ",
                    "violation_indices": [45],
                    "severity": "critical"
                },
                {
                    "rule_number": 2,
                    "rule_description": "Nine consecutive points on same side",
                    "violation_indices": [100, 101, 102, 103, 104, 105, 106, 107, 108],
                    "severity": "warning"
                }
            ]
        }

        # Act
        entry = await audit_logger.create_entry(
            action="spc_chart_generation",
            entity_type="analysis",
            entity_id="SPC-001",
            user_id="analyst-003",
            details=details
        )

        # Assert
        assert entry.action == "spc_chart_generation"
        assert entry.details["parameter_name"] == "pH"
        assert len(entry.details["violations"]) == 2
        assert entry.details["violations"][0]["severity"] == "critical"

    @pytest.mark.asyncio
    async def test_create_entry_correlation_analysis_action(self, audit_logger):
        """Test audit entry for correlation analysis operation."""
        # Arrange
        details = {
            "batch_id": "BIO-2024-001",
            "parameters": ["pH", "DO", "temperature", "glucose"],
            "method": "both",
            "significance_threshold": 0.7,
            "significant_correlations": [
                ("pH", "temperature", 0.85),
                ("DO", "glucose", -0.72)
            ]
        }

        # Act
        entry = await audit_logger.create_entry(
            action="correlation_analysis",
            entity_type="analysis",
            entity_id="CORR-001",
            user_id="scientist-002",
            details=details
        )

        # Assert
        assert entry.action == "correlation_analysis"
        assert entry.details["method"] == "both"
        assert len(entry.details["significant_correlations"]) == 2

    @pytest.mark.asyncio
    async def test_create_entry_with_empty_details(self, audit_logger):
        """Test audit entry creation with empty details dict."""
        # Act
        entry = await audit_logger.create_entry(
            action="test_action",
            entity_type="test",
            entity_id="TEST-001",
            details={}
        )

        # Assert
        assert entry.details == {}

    @pytest.mark.asyncio
    async def test_create_entry_with_special_characters_in_strings(self, audit_logger):
        """Test audit entry handles special characters in string fields."""
        # Arrange
        details = {
            "message": "Test with special chars: <>&\"'",
            "unicode": "Test with unicode: 你好 🎉",
            "newlines": "Line 1\nLine 2\nLine 3"
        }

        # Act
        entry = await audit_logger.create_entry(
            action="test_action",
            entity_type="test",
            entity_id="TEST-001",
            details=details
        )

        # Assert
        assert entry.details == details
        # Verify JSON serialization works
        json_str = json.dumps(entry.details)
        assert json.loads(json_str) == details


class TestComputeSHA256:
    """Tests for compute_sha256 function."""

    def test_compute_sha256_returns_hex_string(self):
        """Test compute_sha256 returns 64-character hex string."""
        # Arrange
        data = b"test data"

        # Act
        checksum = compute_sha256(data)

        # Assert
        assert isinstance(checksum, str)
        assert len(checksum) == 64
        assert all(c in '0123456789abcdef' for c in checksum)

    def test_compute_sha256_deterministic(self):
        """Test compute_sha256 produces same output for same input."""
        # Arrange
        data = b"test data"

        # Act
        checksum1 = compute_sha256(data)
        checksum2 = compute_sha256(data)

        # Assert
        assert checksum1 == checksum2

    def test_compute_sha256_different_inputs_different_outputs(self):
        """Test compute_sha256 produces different outputs for different inputs."""
        # Arrange
        data1 = b"test data 1"
        data2 = b"test data 2"

        # Act
        checksum1 = compute_sha256(data1)
        checksum2 = compute_sha256(data2)

        # Assert
        assert checksum1 != checksum2

    def test_compute_sha256_empty_data(self):
        """Test compute_sha256 handles empty data."""
        # Arrange
        data = b""

        # Act
        checksum = compute_sha256(data)

        # Assert
        assert isinstance(checksum, str)
        assert len(checksum) == 64

    def test_compute_sha256_known_value(self):
        """Test compute_sha256 produces known SHA-256 hash."""
        # Arrange
        data = b"hello world"
        expected = "b94d27b9934d3e08a52e52d7da7dabfac484efe37a5380ee9088f7ace2efcde9"

        # Act
        checksum = compute_sha256(data)

        # Assert
        assert checksum == expected


class TestDataIntegrityError:
    """Tests for DataIntegrityError exception."""

    def test_data_integrity_error_is_exception(self):
        """Test DataIntegrityError is an Exception subclass."""
        error = DataIntegrityError("Test error")
        assert isinstance(error, Exception)

    def test_data_integrity_error_message(self):
        """Test DataIntegrityError stores error message."""
        message = "Checksum verification failed"
        error = DataIntegrityError(message)
        assert str(error) == message


class TestCalculateChecksum:
    """Tests for calculate_checksum function."""

    def test_calculate_checksum_returns_hex_string(self):
        """Test calculate_checksum returns 64-character hex string."""
        # Arrange
        from src.core.audit import calculate_checksum
        parameter_value = 7.2
        timestamp = datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
        batch_id = "BIO-2024-001"

        # Act
        checksum = calculate_checksum(parameter_value, timestamp, batch_id)

        # Assert
        assert isinstance(checksum, str)
        assert len(checksum) == 64
        assert all(c in '0123456789abcdef' for c in checksum)

    def test_calculate_checksum_deterministic(self):
        """Test calculate_checksum produces same output for same input."""
        # Arrange
        from src.core.audit import calculate_checksum
        parameter_value = 7.2
        timestamp = datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
        batch_id = "BIO-2024-001"

        # Act
        checksum1 = calculate_checksum(parameter_value, timestamp, batch_id)
        checksum2 = calculate_checksum(parameter_value, timestamp, batch_id)

        # Assert
        assert checksum1 == checksum2

    def test_calculate_checksum_different_values_different_checksums(self):
        """Test calculate_checksum produces different outputs for different parameter values."""
        # Arrange
        from src.core.audit import calculate_checksum
        timestamp = datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
        batch_id = "BIO-2024-001"

        # Act
        checksum1 = calculate_checksum(7.2, timestamp, batch_id)
        checksum2 = calculate_checksum(7.3, timestamp, batch_id)

        # Assert
        assert checksum1 != checksum2

    def test_calculate_checksum_different_timestamps_different_checksums(self):
        """Test calculate_checksum produces different outputs for different timestamps."""
        # Arrange
        from src.core.audit import calculate_checksum
        parameter_value = 7.2
        batch_id = "BIO-2024-001"

        # Act
        checksum1 = calculate_checksum(parameter_value, datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc), batch_id)
        checksum2 = calculate_checksum(parameter_value, datetime(2024, 1, 1, 13, 0, 0, tzinfo=timezone.utc), batch_id)

        # Assert
        assert checksum1 != checksum2

    def test_calculate_checksum_different_batch_ids_different_checksums(self):
        """Test calculate_checksum produces different outputs for different batch IDs."""
        # Arrange
        from src.core.audit import calculate_checksum
        parameter_value = 7.2
        timestamp = datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc)

        # Act
        checksum1 = calculate_checksum(parameter_value, timestamp, "BIO-2024-001")
        checksum2 = calculate_checksum(parameter_value, timestamp, "BIO-2024-002")

        # Assert
        assert checksum1 != checksum2

    def test_calculate_checksum_includes_all_fields(self):
        """Test calculate_checksum includes parameter_value, timestamp, and batch_id per Requirement 12.2."""
        # Arrange
        from src.core.audit import calculate_checksum
        parameter_value = 7.2
        timestamp = datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
        batch_id = "BIO-2024-001"

        # Act
        checksum = calculate_checksum(parameter_value, timestamp, batch_id)

        # Assert - changing any field should change the checksum
        checksum_diff_value = calculate_checksum(7.3, timestamp, batch_id)
        checksum_diff_time = calculate_checksum(parameter_value, datetime(2024, 1, 2, 12, 0, 0, tzinfo=timezone.utc), batch_id)
        checksum_diff_batch = calculate_checksum(parameter_value, timestamp, "BIO-2024-002")

        assert checksum != checksum_diff_value
        assert checksum != checksum_diff_time
        assert checksum != checksum_diff_batch

    def test_calculate_checksum_handles_timezone_aware_timestamps(self):
        """Test calculate_checksum handles timezone-aware timestamps correctly."""
        # Arrange
        from src.core.audit import calculate_checksum
        parameter_value = 7.2
        batch_id = "BIO-2024-001"
        timestamp_utc = datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc)

        # Act
        checksum = calculate_checksum(parameter_value, timestamp_utc, batch_id)

        # Assert
        assert isinstance(checksum, str)
        assert len(checksum) == 64

    def test_calculate_checksum_handles_naive_timestamps(self):
        """Test calculate_checksum handles naive timestamps by treating them as UTC."""
        # Arrange
        from src.core.audit import calculate_checksum
        parameter_value = 7.2
        batch_id = "BIO-2024-001"
        timestamp_naive = datetime(2024, 1, 1, 12, 0, 0)

        # Act
        checksum = calculate_checksum(parameter_value, timestamp_naive, batch_id)

        # Assert
        assert isinstance(checksum, str)
        assert len(checksum) == 64


class TestVerifyDataIntegrity:
    """Tests for verify_data_integrity function."""

    @pytest.fixture
    def mock_db_session(self):
        """Create mock database session."""
        session = AsyncMock()
        session.add = Mock()
        session.flush = AsyncMock()
        return session

    @pytest.fixture
    def audit_logger(self, mock_db_session):
        """Create AuditLogger instance with mock session."""
        return AuditLogger(mock_db_session)

    @pytest.mark.asyncio
    async def test_verify_data_integrity_valid_checksum(self, mock_db_session):
        """Test verify_data_integrity returns True for valid checksum."""
        # Arrange
        from src.core.audit import calculate_checksum, verify_data_integrity
        parameter_value = 7.2
        timestamp = datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
        batch_id = "BIO-2024-001"
        stored_checksum = calculate_checksum(parameter_value, timestamp, batch_id)

        # Act
        result = await verify_data_integrity(
            mock_db_session,
            parameter_value=parameter_value,
            timestamp=timestamp,
            batch_id=batch_id,
            stored_checksum=stored_checksum
        )

        # Assert
        assert result is True

    @pytest.mark.asyncio
    async def test_verify_data_integrity_invalid_checksum_raises_error(self, mock_db_session):
        """Test verify_data_integrity raises DataIntegrityError on checksum mismatch."""
        # Arrange
        from src.core.audit import verify_data_integrity
        parameter_value = 7.2
        timestamp = datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
        batch_id = "BIO-2024-001"
        invalid_checksum = "0" * 64  # Invalid checksum

        # Act & Assert
        with pytest.raises(DataIntegrityError) as exc_info:
            await verify_data_integrity(
                mock_db_session,
                parameter_value=parameter_value,
                timestamp=timestamp,
                batch_id=batch_id,
                stored_checksum=invalid_checksum
            )
        
        # Verify error message contains useful information
        error_message = str(exc_info.value)
        assert "Checksum verification failed" in error_message
        assert batch_id in error_message
        assert "tampered" in error_message.lower()

    @pytest.mark.asyncio
    async def test_verify_data_integrity_tampered_value_raises_error(self, mock_db_session):
        """Test verify_data_integrity detects tampered parameter value."""
        # Arrange
        from src.core.audit import calculate_checksum, verify_data_integrity
        parameter_value = 7.2
        timestamp = datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
        batch_id = "BIO-2024-001"
        stored_checksum = calculate_checksum(parameter_value, timestamp, batch_id)
        
        # Tamper with the value
        tampered_value = 7.3

        # Act & Assert
        with pytest.raises(DataIntegrityError):
            await verify_data_integrity(
                mock_db_session,
                parameter_value=tampered_value,
                timestamp=timestamp,
                batch_id=batch_id,
                stored_checksum=stored_checksum
            )

    @pytest.mark.asyncio
    async def test_verify_data_integrity_tampered_timestamp_raises_error(self, mock_db_session):
        """Test verify_data_integrity detects tampered timestamp."""
        # Arrange
        from src.core.audit import calculate_checksum, verify_data_integrity
        parameter_value = 7.2
        timestamp = datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
        batch_id = "BIO-2024-001"
        stored_checksum = calculate_checksum(parameter_value, timestamp, batch_id)
        
        # Tamper with the timestamp
        tampered_timestamp = datetime(2024, 1, 1, 13, 0, 0, tzinfo=timezone.utc)

        # Act & Assert
        with pytest.raises(DataIntegrityError):
            await verify_data_integrity(
                mock_db_session,
                parameter_value=parameter_value,
                timestamp=tampered_timestamp,
                batch_id=batch_id,
                stored_checksum=stored_checksum
            )

    @pytest.mark.asyncio
    async def test_verify_data_integrity_tampered_batch_id_raises_error(self, mock_db_session):
        """Test verify_data_integrity detects tampered batch_id."""
        # Arrange
        from src.core.audit import calculate_checksum, verify_data_integrity
        parameter_value = 7.2
        timestamp = datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
        batch_id = "BIO-2024-001"
        stored_checksum = calculate_checksum(parameter_value, timestamp, batch_id)
        
        # Tamper with the batch_id
        tampered_batch_id = "BIO-2024-002"

        # Act & Assert
        with pytest.raises(DataIntegrityError):
            await verify_data_integrity(
                mock_db_session,
                parameter_value=parameter_value,
                timestamp=timestamp,
                batch_id=tampered_batch_id,
                stored_checksum=stored_checksum
            )

    @pytest.mark.asyncio
    async def test_verify_data_integrity_logs_security_event(self, mock_db_session, audit_logger):
        """Test verify_data_integrity logs critical security event on integrity violation."""
        # Arrange
        from src.core.audit import calculate_checksum, verify_data_integrity
        parameter_value = 7.2
        timestamp = datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
        batch_id = "BIO-2024-001"
        stored_checksum = calculate_checksum(parameter_value, timestamp, batch_id)
        tampered_value = 7.3
        user_id = "analyst-001"
        ip_address = "192.168.1.100"

        # Act & Assert
        with pytest.raises(DataIntegrityError):
            await verify_data_integrity(
                mock_db_session,
                parameter_value=tampered_value,
                timestamp=timestamp,
                batch_id=batch_id,
                stored_checksum=stored_checksum,
                audit_logger=audit_logger,
                user_id=user_id,
                ip_address=ip_address
            )
        
        # Verify audit log entry was created
        mock_db_session.add.assert_called()
        mock_db_session.flush.assert_called()

    @pytest.mark.asyncio
    async def test_verify_data_integrity_audit_log_contains_details(self, mock_db_session, audit_logger):
        """Test verify_data_integrity audit log contains all required details."""
        # Arrange
        from src.core.audit import calculate_checksum, verify_data_integrity
        parameter_value = 7.2
        timestamp = datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
        batch_id = "BIO-2024-001"
        stored_checksum = calculate_checksum(parameter_value, timestamp, batch_id)
        tampered_value = 7.3

        # Act & Assert
        with pytest.raises(DataIntegrityError):
            await verify_data_integrity(
                mock_db_session,
                parameter_value=tampered_value,
                timestamp=timestamp,
                batch_id=batch_id,
                stored_checksum=stored_checksum,
                audit_logger=audit_logger,
                user_id="analyst-001",
                ip_address="192.168.1.100"
            )
        
        # Get the audit log entry that was created
        call_args = mock_db_session.add.call_args
        audit_entry = call_args[0][0]
        
        # Verify audit entry details
        assert audit_entry.action == "data_integrity_violation"
        assert audit_entry.entity_type == "process_data"
        assert audit_entry.entity_id == batch_id
        assert audit_entry.details["batch_id"] == batch_id
        assert audit_entry.details["parameter_value"] == tampered_value
        assert audit_entry.details["expected_checksum"] == stored_checksum
        assert audit_entry.details["severity"] == "critical"

    @pytest.mark.asyncio
    async def test_verify_data_integrity_without_audit_logger(self, mock_db_session):
        """Test verify_data_integrity works without audit_logger (no audit logging)."""
        # Arrange
        from src.core.audit import calculate_checksum, verify_data_integrity
        parameter_value = 7.2
        timestamp = datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
        batch_id = "BIO-2024-001"
        stored_checksum = calculate_checksum(parameter_value, timestamp, batch_id)

        # Act
        result = await verify_data_integrity(
            mock_db_session,
            parameter_value=parameter_value,
            timestamp=timestamp,
            batch_id=batch_id,
            stored_checksum=stored_checksum,
            audit_logger=None
        )

        # Assert
        assert result is True
        # Verify no database operations were performed (no audit logging)
        mock_db_session.add.assert_not_called()

    @pytest.mark.asyncio
    async def test_verify_data_integrity_logs_critical_to_logger(self, mock_db_session, caplog):
        """Test verify_data_integrity logs critical message to Python logger."""
        # Arrange
        from src.core.audit import calculate_checksum, verify_data_integrity
        import logging
        
        parameter_value = 7.2
        timestamp = datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
        batch_id = "BIO-2024-001"
        stored_checksum = calculate_checksum(parameter_value, timestamp, batch_id)
        tampered_value = 7.3

        # Act & Assert
        with caplog.at_level(logging.CRITICAL):
            with pytest.raises(DataIntegrityError):
                await verify_data_integrity(
                    mock_db_session,
                    parameter_value=tampered_value,
                    timestamp=timestamp,
                    batch_id=batch_id,
                    stored_checksum=stored_checksum
                )
        
        # Verify critical log message was created
        assert any("DATA INTEGRITY VIOLATION" in record.message for record in caplog.records)
        assert any(batch_id in record.message for record in caplog.records)
