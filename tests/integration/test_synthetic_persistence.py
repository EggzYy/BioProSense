"""Integration tests for DatabasePersister.

Covers:
- Full batch generation → persist → retrieve workflow
- Rollback on failure (atomicity)
- Cleanup of synthetic data (selective and full)
- Production data safety during cleanup

Requirements: 1.7, 1.8, 21.1, 21.8
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import numpy as np
import pytest

from src.modules.bioprocess.synthetic.exceptions import PersistenceError
from src.modules.bioprocess.synthetic.models import BatchConfig
from src.modules.bioprocess.synthetic.persistence import DatabasePersister


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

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


def _make_timeseries(n_points: int = 10) -> tuple[dict[str, np.ndarray], np.ndarray]:
    """Return minimal timeseries dict + timestamps array."""
    timestamps = np.linspace(0.0, 2.0, n_points)
    data = {
        "pH": np.full(n_points, 7.0),
        "DO": np.full(n_points, 50.0),
        "timestamps": timestamps,
    }
    return data, timestamps


def _build_mock_session(
    *,
    flush_side_effect=None,
    execute_side_effect=None,
) -> MagicMock:
    """Build a mock AsyncSession with begin_nested context manager support.

    SQLAlchemy 2.x's ``AsyncSession.begin_nested()`` is a *sync* method
    that returns an async context manager.  We replicate that here so
    ``async with self.db.begin_nested():`` works correctly.
    """
    session = MagicMock()

    # begin_nested is sync, returns an async context manager
    nested_ctx = AsyncMock()
    nested_ctx.__aenter__ = AsyncMock(return_value=None)
    nested_ctx.__aexit__ = AsyncMock(return_value=False)
    session.begin_nested.return_value = nested_ctx

    session.add = MagicMock()
    session.flush = AsyncMock(side_effect=flush_side_effect)

    # Track execute calls for assertions
    _execute_calls: list = []

    async def _mock_execute(stmt, params=None):
        _execute_calls.append((stmt, params))
        if execute_side_effect:
            raise execute_side_effect
        result = MagicMock()
        result.rowcount = 0
        result.all.return_value = []
        return result

    session.execute = AsyncMock(side_effect=_mock_execute)
    session._execute_calls = _execute_calls
    return session


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


@pytest.mark.integration
class TestPersistBatch:
    """persist_batch: full workflow, record counts, metadata flags."""

    @pytest.mark.asyncio
    async def test_persist_creates_batch_and_process_data(self):
        session = _build_mock_session()
        persister = DatabasePersister(session)
        config = _make_config()
        data, ts = _make_timeseries(n_points=5)

        count = await persister.persist_batch("SYN-001", config, data, ts, seed=42)

        # 2 parameters × 5 points = 10 rows
        assert count == 10
        # Batch was added via session.add
        session.add.assert_called_once()
        batch_obj = session.add.call_args[0][0]
        assert batch_obj.batch_id == "SYN-001"
        assert batch_obj.is_synthetic is True
        assert batch_obj.generation_seed == 42
        assert batch_obj.generation_scenario == "normal"
        assert batch_obj.product == "mAb-A"

    @pytest.mark.asyncio
    async def test_persist_ignores_timestamps_key(self):
        """The 'timestamps' key in timeseries_data should not be persisted."""
        session = _build_mock_session()
        persister = DatabasePersister(session)
        config = _make_config()
        data, ts = _make_timeseries(n_points=3)

        count = await persister.persist_batch("SYN-002", config, data, ts, seed=1)

        # Only pH and DO (not timestamps) → 2 × 3 = 6
        assert count == 6

    @pytest.mark.asyncio
    async def test_persist_sets_synthetic_metadata(self):
        session = _build_mock_session()
        persister = DatabasePersister(session)
        config = _make_config(scenario="contamination")
        data, ts = _make_timeseries(n_points=2)

        await persister.persist_batch("SYN-003", config, data, ts, seed=99)

        batch_obj = session.add.call_args[0][0]
        assert batch_obj.generation_scenario == "contamination"
        assert batch_obj.generation_timestamp is not None

    @pytest.mark.asyncio
    async def test_persist_rollback_on_flush_failure(self):
        """If flush raises, PersistenceError is raised and savepoint rolls back."""
        session = _build_mock_session(flush_side_effect=RuntimeError("DB down"))
        # Make begin_nested __aexit__ propagate the exception
        session.begin_nested.return_value.__aexit__ = AsyncMock(return_value=False)
        persister = DatabasePersister(session)
        config = _make_config()
        data, ts = _make_timeseries(n_points=2)

        with pytest.raises(PersistenceError, match="DB down"):
            await persister.persist_batch("SYN-FAIL", config, data, ts, seed=0)

    @pytest.mark.asyncio
    async def test_persist_rollback_on_execute_failure(self):
        """If bulk insert raises, PersistenceError wraps the original error."""
        session = _build_mock_session(execute_side_effect=RuntimeError("insert boom"))
        session.begin_nested.return_value.__aexit__ = AsyncMock(return_value=False)
        persister = DatabasePersister(session)
        config = _make_config()
        data, ts = _make_timeseries(n_points=2)

        with pytest.raises(PersistenceError, match="insert boom"):
            await persister.persist_batch("SYN-FAIL2", config, data, ts, seed=0)

    @pytest.mark.asyncio
    async def test_persist_bioreactor_id_format(self):
        session = _build_mock_session()
        persister = DatabasePersister(session)
        config = _make_config(facility="Site-Beta")
        data, ts = _make_timeseries(n_points=2)

        await persister.persist_batch("SYN-004", config, data, ts, seed=1)

        batch_obj = session.add.call_args[0][0]
        assert batch_obj.bioreactor_id == "Site-Beta-BR-SYN"


@pytest.mark.integration
class TestCleanupSyntheticData:
    """cleanup_synthetic_data: selective, full, and safety checks."""

    @pytest.mark.asyncio
    async def test_cleanup_returns_zero_when_nothing_to_delete(self):
        session = _build_mock_session()
        persister = DatabasePersister(session)

        deleted = await persister.cleanup_synthetic_data(batch_ids=["NONEXISTENT"])
        assert deleted == 0

    @pytest.mark.asyncio
    async def test_cleanup_selective_by_batch_ids(self):
        """Selective cleanup queries only the requested IDs."""
        session = MagicMock()
        nested_ctx = AsyncMock()
        nested_ctx.__aenter__ = AsyncMock(return_value=None)
        nested_ctx.__aexit__ = AsyncMock(return_value=False)
        session.begin_nested.return_value = nested_ctx

        call_count = 0

        async def _mock_execute(stmt, params=None):
            nonlocal call_count
            call_count += 1
            result = MagicMock()
            if call_count == 1:
                # First call: SELECT synthetic batch_ids
                result.all.return_value = [("SYN-A",)]
            else:
                # DELETE calls
                result.rowcount = 1
            return result

        session.execute = AsyncMock(side_effect=_mock_execute)
        persister = DatabasePersister(session)

        deleted = await persister.cleanup_synthetic_data(batch_ids=["SYN-A", "PROD-1"])
        assert deleted == 1

    @pytest.mark.asyncio
    async def test_cleanup_all_synthetic(self):
        """When batch_ids is None, all synthetic batches are removed."""
        session = MagicMock()
        nested_ctx = AsyncMock()
        nested_ctx.__aenter__ = AsyncMock(return_value=None)
        nested_ctx.__aexit__ = AsyncMock(return_value=False)
        session.begin_nested.return_value = nested_ctx

        call_count = 0

        async def _mock_execute(stmt, params=None):
            nonlocal call_count
            call_count += 1
            result = MagicMock()
            if call_count == 1:
                result.all.return_value = [("SYN-X",), ("SYN-Y",)]
            else:
                result.rowcount = 2
            return result

        session.execute = AsyncMock(side_effect=_mock_execute)
        persister = DatabasePersister(session)

        deleted = await persister.cleanup_synthetic_data()
        assert deleted == 2

    @pytest.mark.asyncio
    async def test_cleanup_raises_persistence_error_on_failure(self):
        session = MagicMock()
        nested_ctx = AsyncMock()
        nested_ctx.__aenter__ = AsyncMock(return_value=None)
        nested_ctx.__aexit__ = AsyncMock(return_value=False)
        session.begin_nested.return_value = nested_ctx
        session.execute = AsyncMock(side_effect=RuntimeError("connection lost"))

        persister = DatabasePersister(session)

        with pytest.raises(PersistenceError, match="connection lost"):
            await persister.cleanup_synthetic_data()
