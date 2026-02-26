"""Property-based tests for batch comparison determinism.

**Validates: Requirements 1.5, 1.7**

This module uses hypothesis to verify that batch comparison produces
deterministic results - identical inputs always produce identical outputs.
"""

import pytest
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock
from hypothesis import given, strategies as st, settings, assume

from src.modules.bioprocess.analytics.batch_analyzer import (
    BatchAnalyzer,
    ComparisonResult,
)
from src.models.bioprocess import Batch, ProcessData


# ---------------------------------------------------------------------------
# Hypothesis strategies for generating realistic bioprocess batch data
# ---------------------------------------------------------------------------

METRICS = ["pH", "DO", "temperature"]

# Realistic value ranges per parameter
PARAM_RANGES = {
    "pH": (6.5, 7.5),
    "DO": (20.0, 80.0),
    "temperature": (35.0, 38.0),
}


@st.composite
def batch_timeseries_values(draw, metric: str, n_points: int):
    """Generate realistic time-series values for a given bioprocess metric."""
    lo, hi = PARAM_RANGES[metric]
    mid = (lo + hi) / 2.0
    half_range = (hi - lo) / 2.0

    # Base value near the midpoint
    base = draw(st.floats(
        min_value=lo + 0.1 * (hi - lo),
        max_value=hi - 0.1 * (hi - lo),
        allow_nan=False,
        allow_infinity=False,
    ))

    # Small noise scale (at most 5% of the range)
    noise_scale = draw(st.floats(
        min_value=0.001,
        max_value=0.05 * (hi - lo),
        allow_nan=False,
        allow_infinity=False,
    ))

    values = draw(st.lists(
        st.floats(
            min_value=max(lo, base - 3 * noise_scale),
            max_value=min(hi, base + 3 * noise_scale),
            allow_nan=False,
            allow_infinity=False,
        ),
        min_size=n_points,
        max_size=n_points,
    ))
    return values


@st.composite
def batch_config(draw):
    """
    Generate a random but realistic batch comparison configuration.

    Returns:
        dict with keys:
          - batch_ids: list of 2-5 batch id strings
          - metrics: list of 1-3 metric names
          - n_points: number of time-series data points per batch/metric
          - alignment_method: 'interpolation' or 'dtw'
          - raw_values: dict[(batch_id, metric)] -> list[float]
    """
    n_batches = draw(st.integers(min_value=2, max_value=5))
    batch_ids = [f"BIO-2024-{i:03d}" for i in range(1, n_batches + 1)]

    n_metrics = draw(st.integers(min_value=1, max_value=len(METRICS)))
    metrics = draw(st.lists(
        st.sampled_from(METRICS),
        min_size=n_metrics,
        max_size=n_metrics,
        unique=True,
    ))

    n_points = draw(st.integers(min_value=10, max_value=50))

    alignment_method = draw(st.sampled_from(["interpolation", "dtw"]))

    # Generate raw values for each (batch_id, metric) combination
    raw_values = {}
    for batch_id in batch_ids:
        for metric in metrics:
            raw_values[(batch_id, metric)] = draw(
                batch_timeseries_values(metric, n_points)
            )

    return {
        "batch_ids": batch_ids,
        "metrics": metrics,
        "n_points": n_points,
        "alignment_method": alignment_method,
        "raw_values": raw_values,
    }


# ---------------------------------------------------------------------------
# Mock helpers
# ---------------------------------------------------------------------------

def _make_mock_batch(batch_id: str) -> MagicMock:
    """Create a mock Batch ORM object."""
    batch = MagicMock(spec=Batch)
    batch.batch_id = batch_id
    batch.product = "mAb-001"
    batch.facility = "Site-A"
    batch.bioreactor_id = "BR-01"
    batch.scale_liters = 2000.0
    batch.final_titer_g_l = 5.0
    batch.final_viability_pct = 95.0
    batch.quality_status = "released"
    batch.start_date = datetime(2024, 1, 1)
    batch.end_date = datetime(2024, 1, 15)
    return batch


def _make_process_data_points(
    batch_id: str,
    metric: str,
    values: list,
    base_time: datetime,
) -> list:
    """Create a list of mock ProcessData ORM objects."""
    points = []
    for i, val in enumerate(values):
        dp = MagicMock(spec=ProcessData)
        dp.time = base_time + timedelta(hours=i)
        dp.batch_id = batch_id
        dp.parameter_name = metric
        dp.parameter_value = float(val)
        dp.unit = "unit"
        points.append(dp)
    return points


def _build_mock_db_session(config: dict) -> AsyncMock:
    """
    Build a mock AsyncSession that returns the generated raw_values
    when execute() is called.

    The mock tracks call count to return the correct data for each
    (batch_id, metric) query in the order compare_batches issues them.
    """
    batch_ids = config["batch_ids"]
    metrics = config["metrics"]
    raw_values = config["raw_values"]
    base_time = datetime(2024, 1, 1)

    # Pre-build the ordered list of mock results that will be returned.
    # compare_batches iterates: for batch_id in batch_ids: for metric in metrics
    ordered_results = []
    for batch_id in batch_ids:
        for metric in metrics:
            points = _make_process_data_points(
                batch_id, metric, raw_values[(batch_id, metric)], base_time
            )
            mock_result = MagicMock()
            mock_result.scalars = MagicMock(
                return_value=MagicMock(all=MagicMock(return_value=points))
            )
            ordered_results.append(mock_result)

    session = AsyncMock()

    # db_session.get() returns a valid Batch for any batch_id
    async def _get_side_effect(model, batch_id):
        return _make_mock_batch(batch_id)

    session.get = AsyncMock(side_effect=_get_side_effect)

    # db_session.execute() returns successive mock results
    session.execute = AsyncMock(side_effect=ordered_results)
    return session


# ---------------------------------------------------------------------------
# Property 1: Batch Comparison Determinism
# Validates: Requirements 1.5, 1.7
# ---------------------------------------------------------------------------

@settings(max_examples=50, deadline=None)
@given(config=batch_config())
@pytest.mark.asyncio
async def test_batch_comparison_determinism(config):
    """
    **Property 1: Batch Comparison Determinism**
    **Validates: Requirements 1.5, 1.7**

    Calling compare_batches twice with identical inputs must produce
    identical deviation_scores.

    ∀ batch_ids, metrics, alignment_method, data:
        result1 = compare_batches(batch_ids, metrics, alignment_method)
        result2 = compare_batches(batch_ids, metrics, alignment_method)
        ⟹ result1.deviation_scores == result2.deviation_scores
        ∧ result1.reference_batch == result2.reference_batch
        ∧ result1.alignment_method == result2.alignment_method
    """
    batch_ids = config["batch_ids"]
    metrics = config["metrics"]
    alignment_method = config["alignment_method"]

    # --- First call ---
    db1 = _build_mock_db_session(config)
    analyzer1 = BatchAnalyzer(db1, audit_logger=None)
    result1 = await analyzer1.compare_batches(
        batch_ids=batch_ids,
        metrics=metrics,
        alignment_method=alignment_method,
    )

    # --- Second call (fresh session with identical data) ---
    db2 = _build_mock_db_session(config)
    analyzer2 = BatchAnalyzer(db2, audit_logger=None)
    result2 = await analyzer2.compare_batches(
        batch_ids=batch_ids,
        metrics=metrics,
        alignment_method=alignment_method,
    )

    # Property: structural fields are identical
    assert result1.reference_batch == result2.reference_batch, (
        f"reference_batch differs: {result1.reference_batch!r} vs {result2.reference_batch!r}"
    )
    assert result1.alignment_method == result2.alignment_method, (
        f"alignment_method differs: {result1.alignment_method!r} vs {result2.alignment_method!r}"
    )

    # Property: deviation_scores are deterministic
    assert set(result1.deviation_scores.keys()) == set(result2.deviation_scores.keys()), (
        "deviation_scores keys differ between calls"
    )
    for batch_id in result1.deviation_scores:
        score1 = result1.deviation_scores[batch_id]
        score2 = result2.deviation_scores[batch_id]
        assert abs(score1 - score2) < 1e-9, (
            f"Non-deterministic deviation score for {batch_id!r}: "
            f"{score1} vs {score2}"
        )

    # Property: reference batch always has deviation score of 0.0 (Req 1.6)
    assert result1.deviation_scores[result1.reference_batch] == 0.0, (
        f"Reference batch deviation score should be 0.0, "
        f"got {result1.deviation_scores[result1.reference_batch]}"
    )

    # Property: all deviation scores are non-negative (Req 1.5)
    for batch_id, score in result1.deviation_scores.items():
        assert score >= 0.0, (
            f"Deviation score for {batch_id!r} is negative: {score}"
        )
