"""Property-based tests for golden batch selection consistency.

**Validates: Requirements 2.4, 2.5, 2.6, 2.7**

This module uses hypothesis to verify that identify_golden_batch() always
selects a batch from the candidate set, selects the highest-scoring batch,
and produces scores in the range [0, 100].
"""

import pytest
from datetime import datetime
from unittest.mock import AsyncMock, MagicMock
from hypothesis import given, strategies as st, settings, assume

from src.modules.bioprocess.analytics.batch_analyzer import (
    BatchAnalyzer,
    GoldenBatchResult,
)
from src.models.bioprocess import Batch


# ---------------------------------------------------------------------------
# Hypothesis strategies for generating realistic bioprocess batch data
# ---------------------------------------------------------------------------


@st.composite
def golden_batch_config(draw):
    """
    Generate a random but realistic golden batch candidate configuration.

    Returns:
        dict with keys:
          - n_batches: int (2-6)
          - batch_ids: list of batch id strings
          - titers: dict[batch_id] -> float (1.0-10.0)
          - viabilities: dict[batch_id] -> float (70.0-99.0)
    """
    n_batches = draw(st.integers(min_value=2, max_value=6))
    batch_ids = [f"BIO-2024-{i:03d}" for i in range(1, n_batches + 1)]

    titers = {}
    viabilities = {}
    for batch_id in batch_ids:
        titers[batch_id] = draw(
            st.floats(min_value=1.0, max_value=10.0, allow_nan=False, allow_infinity=False)
        )
        viabilities[batch_id] = draw(
            st.floats(min_value=70.0, max_value=99.0, allow_nan=False, allow_infinity=False)
        )

    return {
        "n_batches": n_batches,
        "batch_ids": batch_ids,
        "titers": titers,
        "viabilities": viabilities,
    }


# ---------------------------------------------------------------------------
# Mock helpers
# ---------------------------------------------------------------------------


def _make_mock_batch(batch_id: str, titer: float, viability: float) -> MagicMock:
    """Create a mock Batch ORM object with the given quality metrics."""
    batch = MagicMock(spec=Batch)
    batch.batch_id = batch_id
    batch.product = "mAb-001"
    batch.facility = "Site-A"
    batch.bioreactor_id = "BR-01"
    batch.scale_liters = 2000.0
    batch.final_titer_g_l = titer
    batch.final_viability_pct = viability
    batch.quality_status = "released"
    batch.start_date = datetime(2024, 1, 1)
    batch.end_date = datetime(2024, 1, 15)
    batch.total_impurities_pct = None  # No impurity data → default score 75.0
    return batch


def _build_mock_db_session(config: dict) -> AsyncMock:
    """
    Build a mock AsyncSession for identify_golden_batch().

    Call sequence:
      - db_session.get(Batch, batch_id) is called once per candidate batch
        in the order they appear in candidate_batches.
      - db_session.execute() is called once per released batch inside
        _calculate_process_stability(). We return empty results so that
        process_stability defaults to 50.0 for all batches.
    """
    batch_ids = config["batch_ids"]
    titers = config["titers"]
    viabilities = config["viabilities"]

    # Build ordered side-effects for db_session.get()
    get_side_effects = [
        _make_mock_batch(bid, titers[bid], viabilities[bid])
        for bid in batch_ids
    ]

    # Empty execute result → _calculate_process_stability returns 50.0
    empty_scalars = MagicMock()
    empty_scalars.scalars = MagicMock(
        return_value=MagicMock(all=MagicMock(return_value=[]))
    )

    session = AsyncMock()
    session.get = AsyncMock(side_effect=get_side_effects)
    # All execute() calls return the same empty result (one per released batch)
    session.execute = AsyncMock(return_value=empty_scalars)
    return session


# ---------------------------------------------------------------------------
# Property 3: Golden Batch Selection Consistency
# Validates: Requirements 2.4, 2.5, 2.6, 2.7
# ---------------------------------------------------------------------------


@settings(max_examples=50, deadline=None)
@given(config=golden_batch_config())
@pytest.mark.asyncio
async def test_golden_batch_in_candidate_set(config):
    """
    **Property 3: Golden Batch Selection Consistency**
    **Validates: Requirements 2.4, 2.5, 2.6, 2.7**

    The selected golden_batch_id must always be a member of the candidate set.

    ∀ candidate_batches, quality_metrics:
        result = identify_golden_batch(candidate_batches)
        ⟹ result.golden_batch_id ∈ candidate_batches
    """
    db = _build_mock_db_session(config)
    analyzer = BatchAnalyzer(db, audit_logger=None)

    result = await analyzer.identify_golden_batch(
        candidate_batches=config["batch_ids"]
    )

    assert isinstance(result, GoldenBatchResult)
    assert result.golden_batch_id in config["batch_ids"], (
        f"golden_batch_id {result.golden_batch_id!r} is not in candidate set "
        f"{config['batch_ids']}"
    )


@settings(max_examples=50, deadline=None)
@given(config=golden_batch_config())
@pytest.mark.asyncio
async def test_golden_batch_has_highest_score(config):
    """
    **Property 3: Golden Batch Selection Consistency**
    **Validates: Requirements 2.5, 2.6**

    The selected golden batch must have the highest composite score among
    all candidates.

    ∀ candidate_batches:
        result = identify_golden_batch(candidate_batches)
        ⟹ ∀ batch_id ∈ result.scores:
              result.scores[result.golden_batch_id] >= result.scores[batch_id]
    """
    db = _build_mock_db_session(config)
    analyzer = BatchAnalyzer(db, audit_logger=None)

    result = await analyzer.identify_golden_batch(
        candidate_batches=config["batch_ids"]
    )

    golden_score = result.scores[result.golden_batch_id]
    for batch_id, score in result.scores.items():
        assert golden_score >= score, (
            f"Golden batch {result.golden_batch_id!r} (score={golden_score}) "
            f"does not have the highest score: {batch_id!r} has score={score}"
        )


@settings(max_examples=50, deadline=None)
@given(config=golden_batch_config())
@pytest.mark.asyncio
async def test_all_scores_in_valid_range(config):
    """
    **Property 3: Golden Batch Selection Consistency**
    **Validates: Requirements 2.4, 2.7**

    All composite scores and individual criterion scores must be in [0, 100].

    ∀ candidate_batches:
        result = identify_golden_batch(candidate_batches)
        ⟹ ∀ score ∈ result.scores.values(): 0.0 <= score <= 100.0
        ∧ ∀ batch_id, criterion: 0.0 <= result.individual_scores[batch_id][criterion] <= 100.0
    """
    db = _build_mock_db_session(config)
    analyzer = BatchAnalyzer(db, audit_logger=None)

    result = await analyzer.identify_golden_batch(
        candidate_batches=config["batch_ids"]
    )

    # Composite scores must be in [0, 100]
    for batch_id, score in result.scores.items():
        assert 0.0 <= score <= 100.0, (
            f"Composite score for {batch_id!r} is out of range [0, 100]: {score}"
        )

    # Individual criterion scores must also be in [0, 100]
    for batch_id, criteria_scores in result.individual_scores.items():
        for criterion, score in criteria_scores.items():
            assert 0.0 <= score <= 100.0, (
                f"Individual score for {batch_id!r}/{criterion!r} is out of "
                f"range [0, 100]: {score}"
            )


@settings(max_examples=50, deadline=None)
@given(config=golden_batch_config())
@pytest.mark.asyncio
async def test_golden_batch_determinism(config):
    """
    **Property 3: Golden Batch Selection Consistency**
    **Validates: Requirements 2.5, 2.6**

    Calling identify_golden_batch() twice with identical inputs must produce
    the same golden_batch_id and identical scores.

    ∀ candidate_batches:
        result1 = identify_golden_batch(candidate_batches)
        result2 = identify_golden_batch(candidate_batches)
        ⟹ result1.golden_batch_id == result2.golden_batch_id
        ∧ result1.scores == result2.scores
    """
    db1 = _build_mock_db_session(config)
    analyzer1 = BatchAnalyzer(db1, audit_logger=None)
    result1 = await analyzer1.identify_golden_batch(
        candidate_batches=config["batch_ids"]
    )

    db2 = _build_mock_db_session(config)
    analyzer2 = BatchAnalyzer(db2, audit_logger=None)
    result2 = await analyzer2.identify_golden_batch(
        candidate_batches=config["batch_ids"]
    )

    assert result1.golden_batch_id == result2.golden_batch_id, (
        f"Non-deterministic golden_batch_id: "
        f"{result1.golden_batch_id!r} vs {result2.golden_batch_id!r}"
    )

    assert set(result1.scores.keys()) == set(result2.scores.keys()), (
        "Score keys differ between calls"
    )
    for batch_id in result1.scores:
        assert abs(result1.scores[batch_id] - result2.scores[batch_id]) < 1e-9, (
            f"Non-deterministic score for {batch_id!r}: "
            f"{result1.scores[batch_id]} vs {result2.scores[batch_id]}"
        )
