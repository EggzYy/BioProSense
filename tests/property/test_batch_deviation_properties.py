"""Property-based tests for deviation score non-negativity.

**Validates: Requirements 1.6, 4.2, 4.6, 4.7, 4.8**

This module uses hypothesis to verify that deviation scores produced by
calculate_deviation_score() are always non-negative, and that self-comparison
always returns exactly zero.
"""

import pytest
import numpy as np
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock
from hypothesis import given, strategies as st, settings, assume

from src.modules.bioprocess.analytics.batch_analyzer import BatchAnalyzer
from src.models.bioprocess import Batch, ProcessData


# ---------------------------------------------------------------------------
# Hypothesis strategies for generating realistic bioprocess batch data
# ---------------------------------------------------------------------------

VARIABLES = ["pH", "DO", "temperature", "glucose", "lactate", "VCD"]

# Realistic value ranges per parameter
PARAM_RANGES = {
    "pH": (6.5, 7.5),
    "DO": (20.0, 80.0),
    "temperature": (35.0, 38.0),
    "glucose": (0.5, 18.0),
    "lactate": (0.1, 4.5),
    "VCD": (0.5, 28.0),
}


@st.composite
def param_values(draw, variable: str, n_points: int):
    """Generate realistic time-series values for a given bioprocess variable."""
    lo, hi = PARAM_RANGES[variable]
    base = draw(st.floats(
        min_value=lo + 0.05 * (hi - lo),
        max_value=hi - 0.05 * (hi - lo),
        allow_nan=False,
        allow_infinity=False,
    ))
    noise = draw(st.floats(
        min_value=0.001,
        max_value=0.04 * (hi - lo),
        allow_nan=False,
        allow_infinity=False,
    ))
    values = draw(st.lists(
        st.floats(
            min_value=max(lo, base - 3 * noise),
            max_value=min(hi, base + 3 * noise),
            allow_nan=False,
            allow_infinity=False,
        ),
        min_size=n_points,
        max_size=n_points,
    ))
    return values


@st.composite
def deviation_config(draw):
    """
    Generate a random but realistic deviation score configuration.

    Returns:
        dict with keys:
          - batch_id: str
          - reference_batch: str
          - variables: list of variable names
          - n_points: number of data points per variable
          - batch_values: dict[variable] -> list[float]
          - ref_values: dict[variable] -> list[float]
    """
    batch_id = draw(st.sampled_from(["BIO-2024-001", "BIO-2024-002", "BIO-2024-003"]))
    # Ensure reference is different from batch_id for non-self comparison
    other_ids = [b for b in ["BIO-2024-001", "BIO-2024-002", "BIO-2024-003"] if b != batch_id]
    reference_batch = draw(st.sampled_from(other_ids))

    n_vars = draw(st.integers(min_value=1, max_value=len(VARIABLES)))
    variables = draw(st.lists(
        st.sampled_from(VARIABLES),
        min_size=n_vars,
        max_size=n_vars,
        unique=True,
    ))

    n_points = draw(st.integers(min_value=5, max_value=40))

    batch_values = {}
    ref_values = {}
    for var in variables:
        batch_values[var] = draw(param_values(var, n_points))
        ref_values[var] = draw(param_values(var, n_points))

    return {
        "batch_id": batch_id,
        "reference_batch": reference_batch,
        "variables": variables,
        "n_points": n_points,
        "batch_values": batch_values,
        "ref_values": ref_values,
    }


@st.composite
def self_comparison_config(draw):
    """
    Generate a configuration where batch_id == reference_batch.

    Returns:
        dict with keys:
          - batch_id: str (same as reference_batch)
          - reference_batch: str (same as batch_id)
          - variables: list of variable names
    """
    batch_id = draw(st.sampled_from(["BIO-2024-001", "BIO-2024-002", "BIO-2024-003"]))

    n_vars = draw(st.integers(min_value=1, max_value=len(VARIABLES)))
    variables = draw(st.lists(
        st.sampled_from(VARIABLES),
        min_size=n_vars,
        max_size=n_vars,
        unique=True,
    ))

    return {
        "batch_id": batch_id,
        "reference_batch": batch_id,  # self-comparison
        "variables": variables,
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
    variable: str,
    values: list,
    base_time: datetime,
) -> list:
    """Create a list of mock ProcessData ORM objects."""
    points = []
    for i, val in enumerate(values):
        dp = MagicMock(spec=ProcessData)
        dp.time = base_time + timedelta(hours=i)
        dp.batch_id = batch_id
        dp.parameter_name = variable
        dp.parameter_value = float(val)
        dp.unit = "unit"
        points.append(dp)
    return points


def _build_mock_db_for_deviation(config: dict) -> AsyncMock:
    """
    Build a mock AsyncSession for calculate_deviation_score().

    The method queries for each variable:
      1. execute(query_batch)  -> batch data
      2. execute(query_ref)    -> reference data

    So for N variables, there are 2*N execute() calls in that order.
    """
    batch_id = config["batch_id"]
    reference_batch = config["reference_batch"]
    variables = config["variables"]
    batch_values = config["batch_values"]
    ref_values = config["ref_values"]
    base_time = datetime(2024, 1, 1)

    ordered_results = []
    for var in variables:
        # batch data result
        batch_points = _make_process_data_points(
            batch_id, var, batch_values[var], base_time
        )
        mock_batch_result = MagicMock()
        mock_batch_result.scalars = MagicMock(
            return_value=MagicMock(all=MagicMock(return_value=batch_points))
        )
        ordered_results.append(mock_batch_result)

        # reference data result
        ref_points = _make_process_data_points(
            reference_batch, var, ref_values[var], base_time
        )
        mock_ref_result = MagicMock()
        mock_ref_result.scalars = MagicMock(
            return_value=MagicMock(all=MagicMock(return_value=ref_points))
        )
        ordered_results.append(mock_ref_result)

    session = AsyncMock()

    async def _get_side_effect(model, bid):
        return _make_mock_batch(bid)

    session.get = AsyncMock(side_effect=_get_side_effect)
    session.execute = AsyncMock(side_effect=ordered_results)
    return session


def _build_mock_db_for_self_comparison(config: dict) -> AsyncMock:
    """
    Build a mock AsyncSession for self-comparison.

    When batch_id == reference_batch, calculate_deviation_score() returns
    early after the db.get() calls without any execute() calls.
    """
    session = AsyncMock()

    async def _get_side_effect(model, bid):
        return _make_mock_batch(bid)

    session.get = AsyncMock(side_effect=_get_side_effect)
    # No execute() calls expected for self-comparison
    session.execute = AsyncMock(return_value=MagicMock())
    return session


# ---------------------------------------------------------------------------
# Property 2: Deviation Score Non-Negativity
# Validates: Requirements 1.6, 4.2, 4.6, 4.7, 4.8
# ---------------------------------------------------------------------------

@settings(max_examples=50, deadline=None)
@given(config=deviation_config())
@pytest.mark.asyncio
async def test_deviation_scores_non_negative(config):
    """
    **Property 2: Deviation Score Non-Negativity**
    **Validates: Requirements 1.6, 4.2, 4.6, 4.7, 4.8**

    For any batch_id, reference_batch, and variables, all deviation scores
    returned by calculate_deviation_score() must be non-negative.

    ∀ batch_id, reference_batch, variables:
        scores = calculate_deviation_score(batch_id, reference_batch, variables)
        ⟹ ∀ score ∈ scores.values(): score >= 0.0
    """
    db = _build_mock_db_for_deviation(config)
    analyzer = BatchAnalyzer(db, audit_logger=None)

    scores = await analyzer.calculate_deviation_score(
        batch_id=config["batch_id"],
        reference_batch=config["reference_batch"],
        variables=config["variables"],
    )

    # Property: every numeric score in the result dict must be non-negative
    for key, value in scores.items():
        if key.endswith('_level'):
            # Classification strings – skip numeric comparison
            assert value in ('acceptable', 'moderate', 'significant'), (
                f"Unexpected deviation_level value for '{key}': {value!r}"
            )
            continue
        assert value >= 0.0, (
            f"Deviation score for '{key}' is negative: {value} "
            f"(batch={config['batch_id']!r}, ref={config['reference_batch']!r})"
        )

    # Property: overall_score must be present and non-negative
    assert "overall_score" in scores, "Result must contain 'overall_score'"
    assert scores["overall_score"] >= 0.0, (
        f"overall_score is negative: {scores['overall_score']}"
    )

    # Property: overall_score must be bounded at 100
    assert scores["overall_score"] <= 100.0, (
        f"overall_score exceeds 100: {scores['overall_score']}"
    )

    # Property: per-parameter scores must also be bounded at 100
    for key, value in scores.items():
        if key not in ('overall_score', 'deviation_level') and not key.endswith('_level'):
            assert value <= 100.0, (
                f"Per-parameter score for '{key}' exceeds 100: {value}"
            )


@settings(max_examples=50, deadline=None)
@given(config=self_comparison_config())
@pytest.mark.asyncio
async def test_self_comparison_returns_zero(config):
    """
    **Property 2: Deviation Score Non-Negativity (self-comparison sub-property)**
    **Validates: Requirements 1.6, 4.8**

    When batch_id == reference_batch, calculate_deviation_score() must return
    exactly zero for overall_score and all per-parameter scores.

    ∀ batch_id, variables:
        scores = calculate_deviation_score(batch_id, batch_id, variables)
        ⟹ scores['overall_score'] == 0.0
        ∧ ∀ var ∈ variables: scores[var] == 0.0
    """
    db = _build_mock_db_for_self_comparison(config)
    analyzer = BatchAnalyzer(db, audit_logger=None)

    scores = await analyzer.calculate_deviation_score(
        batch_id=config["batch_id"],
        reference_batch=config["reference_batch"],  # same as batch_id
        variables=config["variables"],
    )

    # Property: overall_score must be exactly 0.0 for self-comparison
    assert scores["overall_score"] == 0.0, (
        f"Self-comparison overall_score should be 0.0, got {scores['overall_score']} "
        f"(batch={config['batch_id']!r})"
    )

    # Property: all per-parameter scores must be exactly 0.0
    for var in config["variables"]:
        assert var in scores, (
            f"Variable '{var}' missing from self-comparison result"
        )
        assert scores[var] == 0.0, (
            f"Self-comparison score for '{var}' should be 0.0, got {scores[var]} "
            f"(batch={config['batch_id']!r})"
        )
