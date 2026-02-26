"""
Unit tests for custom exception classes.

Tests verify that all custom exceptions provide appropriate context
and error messages for debugging and user feedback.
"""

import pytest
from src.modules.bioprocess.analytics.exceptions import (
    BatchNotFoundError,
    InsufficientDataError,
    DataIntegrityError,
    AlignmentError,
    InvalidParameterError,
)


class TestBatchNotFoundError:
    """Tests for BatchNotFoundError exception."""

    def test_batch_not_found_error_message(self):
        """Test BatchNotFoundError provides batch_id in message."""
        batch_id = "BIO-2024-001"
        error = BatchNotFoundError(batch_id)
        
        assert error.batch_id == batch_id
        assert batch_id in str(error)
        assert "not found" in str(error).lower()

    def test_batch_not_found_error_attributes(self):
        """Test BatchNotFoundError stores batch_id attribute."""
        batch_id = "BIO-2024-999"
        error = BatchNotFoundError(batch_id)
        
        assert hasattr(error, "batch_id")
        assert error.batch_id == batch_id


class TestInsufficientDataError:
    """Tests for InsufficientDataError exception."""

    def test_insufficient_data_error_message(self):
        """Test InsufficientDataError provides operation and counts."""
        operation = "SPC Chart Generation"
        required = 20
        available = 15
        error = InsufficientDataError(operation, required, available)
        
        assert operation in str(error)
        assert str(required) in str(error)
        assert str(available) in str(error)

    def test_insufficient_data_error_attributes(self):
        """Test InsufficientDataError stores all attributes."""
        operation = "Correlation Analysis"
        required = 30
        available = 25
        error = InsufficientDataError(operation, required, available)
        
        assert error.operation == operation
        assert error.required == required
        assert error.available == available


class TestDataIntegrityError:
    """Tests for DataIntegrityError exception."""

    def test_data_integrity_error_message(self):
        """Test DataIntegrityError provides batch, parameter, and timestamp."""
        batch_id = "BIO-2024-001"
        parameter_name = "pH"
        timestamp = "2024-01-15T10:30:00Z"
        error = DataIntegrityError(batch_id, parameter_name, timestamp)
        
        assert batch_id in str(error)
        assert parameter_name in str(error)
        assert timestamp in str(error)
        assert "integrity" in str(error).lower()

    def test_data_integrity_error_attributes(self):
        """Test DataIntegrityError stores all attributes."""
        batch_id = "BIO-2024-002"
        parameter_name = "DO"
        timestamp = "2024-01-15T11:00:00Z"
        error = DataIntegrityError(batch_id, parameter_name, timestamp)
        
        assert error.batch_id == batch_id
        assert error.parameter_name == parameter_name
        assert error.timestamp == timestamp


class TestAlignmentError:
    """Tests for AlignmentError exception."""

    def test_alignment_error_message(self):
        """Test AlignmentError provides batch_ids and reason."""
        batch_ids = ["BIO-2024-001", "BIO-2024-002"]
        reason = "No overlapping time ranges"
        error = AlignmentError(batch_ids, reason)
        
        assert reason in str(error)
        assert "BIO-2024-001" in str(error)
        assert "BIO-2024-002" in str(error)

    def test_alignment_error_attributes(self):
        """Test AlignmentError stores batch_ids and reason."""
        batch_ids = ["BIO-2024-003", "BIO-2024-004", "BIO-2024-005"]
        reason = "Incompatible sampling frequencies"
        error = AlignmentError(batch_ids, reason)
        
        assert error.batch_ids == batch_ids
        assert error.reason == reason


class TestInvalidParameterError:
    """Tests for InvalidParameterError exception."""

    def test_invalid_parameter_error_message(self):
        """Test InvalidParameterError provides parameter and valid options."""
        parameter = "invalid_param"
        valid_parameters = ["pH", "DO", "temperature", "glucose"]
        error = InvalidParameterError(parameter, valid_parameters)
        
        assert parameter in str(error)
        assert "pH" in str(error)
        assert "DO" in str(error)
        assert "temperature" in str(error)
        assert "glucose" in str(error)

    def test_invalid_parameter_error_attributes(self):
        """Test InvalidParameterError stores all attributes."""
        parameter = "bad_param"
        valid_parameters = ["pH", "DO", "temperature"]
        error = InvalidParameterError(parameter, valid_parameters)
        
        assert error.parameter == parameter
        assert error.valid_parameters == valid_parameters

    def test_invalid_parameter_error_with_many_valid_params(self):
        """Test InvalidParameterError handles long list of valid parameters."""
        parameter = "xyz"
        valid_parameters = [
            "pH", "DO", "temperature", "glucose", "lactate",
            "VCD", "titer", "viability", "osmolality"
        ]
        error = InvalidParameterError(parameter, valid_parameters)
        
        error_str = str(error)
        assert parameter in error_str
        # Check that at least some valid parameters are in the message
        assert any(param in error_str for param in valid_parameters)
