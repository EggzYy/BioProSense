"""
Custom exception classes for Batch Analytics Engine.

These exceptions provide specific error handling for analytics operations
with context information for debugging and user feedback.
"""


class BatchNotFoundError(Exception):
    """Raised when batch_id does not exist in database."""
    
    def __init__(self, batch_id: str):
        self.batch_id = batch_id
        super().__init__(f"Batch '{batch_id}' not found in database")


class InsufficientDataError(Exception):
    """Raised when insufficient data points for analysis."""
    
    def __init__(self, operation: str, required: int, available: int):
        self.operation = operation
        self.required = required
        self.available = available
        super().__init__(
            f"{operation} requires {required} data points, but only {available} available"
        )


class DataIntegrityError(Exception):
    """Raised when data checksum verification fails (GMP compliance)."""
    
    def __init__(self, batch_id: str, parameter_name: str, timestamp: str):
        self.batch_id = batch_id
        self.parameter_name = parameter_name
        self.timestamp = timestamp
        super().__init__(
            f"Data integrity violation detected for batch {batch_id}, "
            f"parameter {parameter_name} at {timestamp}"
        )


class AlignmentError(Exception):
    """Raised when time-series alignment fails."""
    
    def __init__(self, batch_ids: list[str], reason: str):
        self.batch_ids = batch_ids
        self.reason = reason
        super().__init__(
            f"Cannot align batches {batch_ids}: {reason}"
        )


class InvalidParameterError(Exception):
    """Raised when parameter name not in vocabulary."""
    
    def __init__(self, parameter: str, valid_parameters: list[str]):
        self.parameter = parameter
        self.valid_parameters = valid_parameters
        super().__init__(
            f"Invalid parameter '{parameter}'. "
            f"Valid parameters: {', '.join(valid_parameters)}"
        )


class DatabaseConnectionError(Exception):
    """Raised when database connection fails after retry attempts."""

    def __init__(self, message: str = "Database connection failed", attempts: int = 0):
        self.attempts = attempts
        super().__init__(f"{message} after {attempts} attempts" if attempts else message)


class ReportNotFoundError(Exception):
    """Raised when a report_id does not exist in the reports table."""

    def __init__(self, report_id: str):
        self.report_id = report_id
        super().__init__(f"Report '{report_id}' not found")


class InvalidSignatureStateError(Exception):
    """Raised when a signature is attempted on a report in an invalid state."""

    def __init__(self, message: str):
        super().__init__(message)


class DuplicateSignatureError(Exception):
    """Raised when a user attempts to sign a report they have already signed."""

    def __init__(self, message: str):
        super().__init__(message)
