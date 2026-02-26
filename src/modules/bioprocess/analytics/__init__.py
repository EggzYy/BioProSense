"""Batch Analytics Engine for bioprocess data analysis.

This module provides GMP-compliant analytical capabilities including:
- Correlation analysis for root cause investigation
- Time-series alignment and normalization utilities
- Statistical Process Control (SPC) chart generation with Western Electric rules
"""

from src.modules.bioprocess.analytics.correlation import (
    CorrelationAnalyzer,
    CorrelationResult,
)
from src.modules.bioprocess.analytics.exceptions import (
    AlignmentError,
    BatchNotFoundError,
    DataIntegrityError,
    InsufficientDataError,
    InvalidParameterError,
)
from src.modules.bioprocess.analytics.spc import (
    SPCChartGenerator,
    SPCChartResult,
    ControlLimits,
    SPCViolation,
)

__all__ = [
    "CorrelationAnalyzer",
    "CorrelationResult",
    "AlignmentError",
    "BatchNotFoundError",
    "DataIntegrityError",
    "InsufficientDataError",
    "InvalidParameterError",
    "SPCChartGenerator",
    "SPCChartResult",
    "ControlLimits",
    "SPCViolation",
]
