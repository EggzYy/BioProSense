"""Feature engineering helper functions.

Provides pure-function utilities for computing rolling statistics, slopes,
AUC, coefficient of variation, and deltas from time-series data.

Requirement: 1.1
"""

from __future__ import annotations

import numpy as np
from numpy.typing import ArrayLike


def rolling_statistics(values: ArrayLike) -> dict[str, float]:
    """Compute mean, std, min, max, and range for a 1-D array of values.

    Args:
        values: Numeric array (must have length >= 1).

    Returns:
        Dict with keys: mean, std, min, max, range.
    """
    arr = np.asarray(values, dtype=np.float64)
    if arr.size == 0:
        raise ValueError("Cannot compute rolling statistics on empty array")
    return {
        "mean": float(np.mean(arr)),
        "std": float(np.std(arr, ddof=0)),
        "min": float(np.min(arr)),
        "max": float(np.max(arr)),
        "range": float(np.max(arr) - np.min(arr)),
    }


def slope(times: ArrayLike, values: ArrayLike) -> float:
    """Compute the slope of a simple linear regression (OLS) of values on times.

    Times are converted to float offsets (seconds from the first timestamp if
    datetime-like, otherwise used as-is).

    Args:
        times: 1-D array of time points (numeric or datetime64).
        values: 1-D array of corresponding values.

    Returns:
        Slope coefficient (float).
    """
    t = np.asarray(times)
    v = np.asarray(values, dtype=np.float64)
    if t.size < 2:
        return 0.0

    # Convert datetime-like to float seconds from first point
    if np.issubdtype(t.dtype, np.datetime64):
        t = (t - t[0]).astype("timedelta64[s]").astype(np.float64)
    else:
        t = t.astype(np.float64)
        t = t - t[0]

    # Avoid division by zero when all times are identical
    denom = float(np.sum((t - np.mean(t)) ** 2))
    if denom == 0.0:
        return 0.0

    return float(np.sum((t - np.mean(t)) * (v - np.mean(v))) / denom)


def auc_trapezoidal(times: ArrayLike, values: ArrayLike) -> float:
    """Compute area under the curve using the trapezoidal rule.

    Args:
        times: 1-D array of time points (numeric or datetime64).
        values: 1-D array of corresponding values.

    Returns:
        Area under the curve (float).
    """
    t = np.asarray(times)
    v = np.asarray(values, dtype=np.float64)
    if t.size < 2:
        return 0.0

    if np.issubdtype(t.dtype, np.datetime64):
        t = (t - t[0]).astype("timedelta64[s]").astype(np.float64)
    else:
        t = t.astype(np.float64)

    return float(np.trapezoid(v, t))


def coefficient_of_variation(values: ArrayLike) -> float:
    """Compute coefficient of variation (CV) as a percentage.

    CV = (std / mean) * 100.  Returns 0.0 when mean is zero.

    Args:
        values: 1-D numeric array.

    Returns:
        CV percentage (float).
    """
    arr = np.asarray(values, dtype=np.float64)
    if arr.size == 0:
        return 0.0
    mean_val = float(np.mean(arr))
    if mean_val == 0.0:
        return 0.0
    return float(np.std(arr, ddof=0) / abs(mean_val) * 100.0)


def delta(current_mean: float, previous_mean: float) -> float:
    """Compute the change (delta) between two consecutive day means.

    Args:
        current_mean: Mean value for the current day.
        previous_mean: Mean value for the previous day.

    Returns:
        Difference (current - previous).
    """
    return current_mean - previous_mean
