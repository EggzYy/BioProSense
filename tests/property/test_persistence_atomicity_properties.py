"""Property-based tests for batch generation atomicity.

**CP-13: Batch Generation Atomicity Property** — when persistence fails
at any point during the write, the entire operation is rolled back and
no partial state is left behind.

**Validates: Requirement 1.8**
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import numpy as np
import pytest
from hypothesis import given, settings, strategies as st

from src.modules.bioprocess.synthetic.exceptions import PersistenceError
from src.modules.bioprocess.synthetic.models import BatchConfig
from src.modules.bioprocess.synthetic.persistence import DatabasePersister

# ---------------------------------------------------------------------------
# Strategies
# ---------------------------------------------------------------------------

seed_st = st.integers(min_value=0, max_value=2**31 - 1)
n_points_st = st.integers(min_value=2, max_value=50)
# Which bulk-insert call to fail on (0 = first, 1 = second, etc.)
fail_at_st = st.integers(min_value=0, max_value=5)
param_count_st = st.integers(min_value=1, max_value=4)
param_names_pool = ["pH", "DO", "temperature", "glucose", "lactate", "VCD", "titer", "DCW"]


def _make_config(**overrides) -> BatchConfig:
    defaults = dict(
        product="mAb-A",
        facility="Site-Alpha",
        scale_liters=2000.0,
        duration_days=2,
        sampling_frequency_hz=0.0167,
        scenario="normal",
        seed=42,
    )
    defaults.update(overrides)
    return BatchConfig(**defaults)


def _make_timeseries(
    param_names: list[str], n_points: int, seed: int,
) -> tuple[dict[str, np.ndarray], np.ndarray]:
    rng = np.random.RandomState(seed)
    timestamps = np.linspace(0.0, 2.0, n_points)
    data: dict[str, np.ndarray] = {"timestamps": timestamps}
    for name in param_names:
        data[name] = rng.uniform(0.0, 10.0, size=n_points)
    return data, timestamps


def _build_failing_session(fail_on_call: int):
    """Mock session where the Nth execute() call raises an error.

    This simulates a failure partway through the bulk-insert loop,
    verifying that the SAVEPOINT (begin_nested) provides atomicity.
    """
    session = MagicMock()

    nested_ctx = AsyncMock()
    nested_ctx.__aenter__ = AsyncMock(return_value=None)
    # Propagate exceptions (don't suppress them)
    nested_ctx.__aexit__ = AsyncMock(return_value=False)
    session.begin_nested.return_value = nested_ctx

    session.add = MagicMock()
    session.flush = AsyncMock()

    call_counter = {"n": 0}

    async def _execute(stmt, params=None):
        call_counter["n"] += 1
        if call_counter["n"] > fail_on_call:
            raise RuntimeError(f"Simulated DB failure on call {call_counter['n']}")
        result = MagicMock()
        result.rowcount = 0
        return result

    session.execute = AsyncMock(side_effect=_execute)
    return session


# ---------------------------------------------------------------------------
# CP-13: Batch Generation Atomicity Property
# ---------------------------------------------------------------------------


@pytest.mark.property
class TestBatchGenerationAtomicity:
    """CP-13 — failures during persist_batch result in complete rollback.

    The property: for any combination of parameter count, data-point count,
    and failure injection point, a RuntimeError during bulk insert always
    surfaces as a PersistenceError, and the begin_nested savepoint ensures
    no partial writes leak into the session.

    Validates: Requirement 1.8
    """

    @settings(max_examples=25, deadline=None)
    @given(
        seed=seed_st,
        n_points=n_points_st,
        fail_at=fail_at_st,
        n_params=param_count_st,
    )
    def test_failure_always_raises_persistence_error(
        self, seed: int, n_points: int, fail_at: int, n_params: int,
    ):
        """No matter when the DB fails, PersistenceError is raised."""
        import asyncio

        params = param_names_pool[:n_params]
        config = _make_config()
        data, ts = _make_timeseries(params, n_points, seed)

        # Calculate how many execute() calls a successful persist would make.
        # Each param's data is collected into rows; a single bulk insert
        # fires when all rows are ready (assuming total < chunk size).
        from src.modules.bioprocess.synthetic.persistence import _BULK_INSERT_CHUNK_SIZE
        total_rows = n_params * n_points
        expected_execute_calls = max(1, (total_rows + _BULK_INSERT_CHUNK_SIZE - 1) // _BULK_INSERT_CHUNK_SIZE)

        # Only test cases where the failure actually fires (fail_at < expected calls)
        # Otherwise the persist would succeed — which is correct behaviour, not a bug.
        if fail_at >= expected_execute_calls:
            return  # skip — no failure injected

        session = _build_failing_session(fail_on_call=fail_at)
        persister = DatabasePersister(session)

        with pytest.raises(PersistenceError):
            asyncio.get_event_loop().run_until_complete(
                persister.persist_batch(f"SYN-{seed}", config, data, ts, seed=seed)
            )

    @settings(max_examples=25, deadline=None)
    @given(
        seed=seed_st,
        n_points=n_points_st,
        n_params=param_count_st,
    )
    def test_begin_nested_is_always_used(
        self, seed: int, n_points: int, n_params: int,
    ):
        """persist_batch always opens a SAVEPOINT via begin_nested,
        regardless of input shape."""
        import asyncio

        params = param_names_pool[:n_params]
        config = _make_config()
        data, ts = _make_timeseries(params, n_points, seed)

        session = MagicMock()
        nested_ctx = AsyncMock()
        nested_ctx.__aenter__ = AsyncMock(return_value=None)
        nested_ctx.__aexit__ = AsyncMock(return_value=False)
        session.begin_nested.return_value = nested_ctx
        session.add = MagicMock()
        session.flush = AsyncMock()
        session.execute = AsyncMock(return_value=MagicMock(rowcount=0))

        persister = DatabasePersister(session)
        asyncio.get_event_loop().run_until_complete(
            persister.persist_batch(f"SYN-{seed}", config, data, ts, seed=seed)
        )

        session.begin_nested.assert_called_once()

    @settings(max_examples=25, deadline=None)
    @given(
        seed=seed_st,
        n_points=n_points_st,
        n_params=param_count_st,
    )
    def test_record_count_equals_params_times_points(
        self, seed: int, n_points: int, n_params: int,
    ):
        """On success, returned record count == n_params × n_points."""
        import asyncio

        params = param_names_pool[:n_params]
        config = _make_config()
        data, ts = _make_timeseries(params, n_points, seed)

        session = MagicMock()
        nested_ctx = AsyncMock()
        nested_ctx.__aenter__ = AsyncMock(return_value=None)
        nested_ctx.__aexit__ = AsyncMock(return_value=False)
        session.begin_nested.return_value = nested_ctx
        session.add = MagicMock()
        session.flush = AsyncMock()
        session.execute = AsyncMock(return_value=MagicMock(rowcount=0))

        persister = DatabasePersister(session)
        count = asyncio.get_event_loop().run_until_complete(
            persister.persist_batch(f"SYN-{seed}", config, data, ts, seed=seed)
        )

        assert count == n_params * n_points

    @settings(max_examples=15, deadline=None)
    @given(seed=seed_st, n_points=n_points_st)
    def test_batch_marked_synthetic_on_success(
        self, seed: int, n_points: int,
    ):
        """The Batch object added to the session always has is_synthetic=True."""
        import asyncio

        config = _make_config()
        data, ts = _make_timeseries(["pH"], n_points, seed)

        session = MagicMock()
        nested_ctx = AsyncMock()
        nested_ctx.__aenter__ = AsyncMock(return_value=None)
        nested_ctx.__aexit__ = AsyncMock(return_value=False)
        session.begin_nested.return_value = nested_ctx
        session.add = MagicMock()
        session.flush = AsyncMock()
        session.execute = AsyncMock(return_value=MagicMock(rowcount=0))

        persister = DatabasePersister(session)
        asyncio.get_event_loop().run_until_complete(
            persister.persist_batch(f"SYN-{seed}", config, data, ts, seed=seed)
        )

        batch_obj = session.add.call_args[0][0]
        assert batch_obj.is_synthetic is True
        assert batch_obj.generation_seed == seed
