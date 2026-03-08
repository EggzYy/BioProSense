"""Model monitoring metrics — PSI calculation helper.

Requirement: 6.2, 6.3
"""

from __future__ import annotations

import numpy as np
from numpy.typing import ArrayLike


def calculate_psi(
    expected: ArrayLike,
    actual: ArrayLike,
    bins: int = 10,
) -> float:
    """Compute the Population Stability Index (PSI) between two distributions.

    PSI = Σ (actual_pct - expected_pct) * ln(actual_pct / expected_pct)

    A small epsilon is added to empty bins to avoid division by zero.

    Args:
        expected: 1-D array of values from the training (reference) distribution.
        actual: 1-D array of values from the production distribution.
        bins: Number of histogram bins (default 10).

    Returns:
        Non-negative PSI score.
        - PSI < 0.1  → no significant drift
        - 0.1 ≤ PSI < 0.2 → moderate drift
        - PSI ≥ 0.2 → significant drift (trigger retraining)
    """
    expected_arr = np.asarray(expected, dtype=np.float64)
    actual_arr = np.asarray(actual, dtype=np.float64)

    if expected_arr.size == 0 or actual_arr.size == 0:
        return 0.0

    # Use expected distribution to define bin edges
    bin_edges = np.histogram_bin_edges(expected_arr, bins=bins)

    expected_counts = np.histogram(expected_arr, bins=bin_edges)[0].astype(np.float64)
    actual_counts = np.histogram(actual_arr, bins=bin_edges)[0].astype(np.float64)

    # Convert to proportions — guard against all-zero counts
    expected_total = expected_counts.sum()
    actual_total = actual_counts.sum()

    if expected_total == 0 or actual_total == 0:
        return 0.0

    expected_pct = expected_counts / expected_total
    actual_pct = actual_counts / actual_total

    # Replace zeros with small epsilon to avoid log(0) and division by zero
    eps = 1e-6
    expected_pct = np.where(expected_pct == 0, eps, expected_pct)
    actual_pct = np.where(actual_pct == 0, eps, actual_pct)

    psi = float(np.sum((actual_pct - expected_pct) * np.log(actual_pct / expected_pct)))
    return max(psi, 0.0)
