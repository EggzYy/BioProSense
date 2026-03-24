"""Unit tests for DatabasePersister.

Covers requirements:
- 1.1 Complete batch record creation
- 1.7 Database foreign key constraints
- 1.8 Rollback on failure
- 8.4 Batch database writes
- 21.1 Same tables as production data
- 21.7 Synthetic metadata flags
- 21.8 Cleanup operations
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock

import numpy as np
import pytest

from src.modules.bioprocess.synthetic.exceptions import PersistenceError
from src.modules.bioprocess.synthetic.models import BatchConfig
from src.modules.bioprocess.synthetic.persistence import (
    DatabasePersister,
    _PARAMETER_UNITS,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture()
def default_config() -> BatchConfig:
    return BatchConfig(
        product="mAb-A",
        facility="Site-Alpha",
        scale_liters=2000.0,
        duration_days=14,
        sampling_frequency_hz=0.0167,
        scenario="normal",
        seed=42,
        quality_outcome="normal",
        include_lims_data=False,
    )


@pytest.fixture()
def mock_session() -> AsyncMock:
    session = AsyncMock()
    session.add = MagicMock()
    session.flush = AsyncMock()
    session.execute = AsyncMock()
    # begin_nested returns an async context manager
    nested = AsyncMock()
    nested.__aenter__ = AsyncMock(return_value=None)
    nested.__aexit__ = AsyncMock(return_value=False)
    session.begin_nested = MagicMock(return_value=nested)
    return session


@pytest.fixture()
def persister(mock_session: AsyncMock) -> DatabasePersister:
    return DatabasePersister(mock_session)


@pytest.fixture()
def sample_timeseries() -> dict[str, np.ndarray]:
    """Small timeseries for testing persistence."""
    n = 5
    return {
        "timestamps": np.linspace(0.0, 14.0, n),
        "pH": np.full(n, 7.0),
        "DO": np.full(n, 50.0),
        "temperature": np.full(n, 36.5),
    }


@pytest.fixture()
def timestamps() -> np.ndarray:
    return np.linspace(0.0, 14.0, 5)


# ---------------------------------------------------------------------------
# _build_rows_for_parameter (static method)
# ---------------------------------------------------------------------------

@pytest.mark.unit
class TestBuildRows:
    def test_builds_correct_number_of_rows(self) -> None:
        values = np.array([7.0, 7.1, 7.2])
        timestamps = np.array([0.0, 1.0, 2.0])
        start = datetime(2025, 1, 1, tzinfo=timezone.utc)

        rows = DatabasePersister._build_rows_for_parameter(
            batch_id="B-001",
            param_name="pH",
            values=values,
            timestamps_days=timestamps,
            start_date=start,
            unit="pH",
        )
        assert len(rows) == 3

    def test_row_has_required_fields(self) -> None:
        values = np.array([7.0])
        timestamps = np.array([0.0])
        start = datetime(2025, 1, 1, tzinfo=timezone.utc)

        rows = DatabasePersister._build_rows_for_parameter(
            batch_id="B-001",
            param_name="pH",
            values=values,
            timestamps_days=timestamps,
            start_date=start,
            unit="pH",
        )
        row = rows[0]
        assert "time" in row
        assert "batch_id" in row
        assert "parameter_name" in row
        assert "parameter_value" in row
        assert "unit" in row
        assert "data_source" in row
        assert "checksum" in row

    def test_data_source_is_synthetic(self) -> None:
        values = np.array([50.0])
        timestamps = np.array([1.0])
        start = datetime(2025, 1, 1, tzinfo=timezone.utc)

        rows = DatabasePersister._build_rows_for_parameter(
            "B-001", "DO", values, timestamps, start, "%",
        )
        assert rows[0]["data_source"] == "synthetic"

    def test_nan_values_are_skipped(self) -> None:
        values = np.array([7.0, np.nan, 7.2])
        timestamps = np.array([0.0, 1.0, 2.0])
        start = datetime(2025, 1, 1, tzinfo=timezone.utc)

        rows = DatabasePersister._build_rows_for_parameter(
            "B-001", "pH", values, timestamps, start, "pH",
        )
        assert len(rows) == 2  # NaN row skipped

    def test_timestamps_offset_correctly(self) -> None:
        values = np.array([7.0, 7.1])
        timestamps = np.array([0.0, 1.0])  # day 0 and day 1
        start = datetime(2025, 1, 1, tzinfo=timezone.utc)

        rows = DatabasePersister._build_rows_for_parameter(
            "B-001", "pH", values, timestamps, start, "pH",
        )
        assert rows[0]["time"] == start
        assert rows[1]["time"] == start + timedelta(days=1)

    def test_checksum_is_sha256_hex(self) -> None:
        values = np.array([7.0])
        timestamps = np.array([0.0])
        start = datetime(2025, 1, 1, tzinfo=timezone.utc)

        rows = DatabasePersister._build_rows_for_parameter(
            "B-001", "pH", values, timestamps, start, "pH",
        )
        checksum = rows[0]["checksum"]
        assert len(checksum) == 64  # SHA-256 hex digest length
        assert all(c in "0123456789abcdef" for c in checksum)

    def test_deterministic_checksum(self) -> None:
        values = np.array([7.0])
        timestamps = np.array([0.0])
        start = datetime(2025, 1, 1, tzinfo=timezone.utc)

        rows1 = DatabasePersister._build_rows_for_parameter(
            "B-001", "pH", values, timestamps, start, "pH",
        )
        rows2 = DatabasePersister._build_rows_for_parameter(
            "B-001", "pH", values, timestamps, start, "pH",
        )
        assert rows1[0]["checksum"] == rows2[0]["checksum"]


# ---------------------------------------------------------------------------
# persist_batch
# ---------------------------------------------------------------------------

@pytest.mark.unit
@pytest.mark.asyncio
class TestPersistBatch:
    async def test_creates_batch_record(
        self,
        persister: DatabasePersister,
        mock_session: AsyncMock,
        default_config: BatchConfig,
        sample_timeseries: dict[str, np.ndarray],
        timestamps: np.ndarray,
    ) -> None:
        await persister.persist_batch(
            batch_id="SYN-001",
            config=default_config,
            timeseries_data=sample_timeseries,
            timestamps=timestamps,
            seed=42,
        )
        # session.add should be called with a Batch object
        mock_session.add.assert_called_once()
        batch_obj = mock_session.add.call_args[0][0]
        assert batch_obj.batch_id == "SYN-001"
        assert batch_obj.is_synthetic is True
        assert batch_obj.generation_seed == 42
        assert batch_obj.generation_scenario == "normal"

    async def test_marks_batch_as_synthetic(
        self,
        persister: DatabasePersister,
        mock_session: AsyncMock,
        default_config: BatchConfig,
        sample_timeseries: dict[str, np.ndarray],
        timestamps: np.ndarray,
    ) -> None:
        await persister.persist_batch(
            "SYN-002", default_config, sample_timeseries, timestamps, 99,
        )
        batch_obj = mock_session.add.call_args[0][0]
        assert batch_obj.is_synthetic is True
        assert batch_obj.generation_timestamp is not None

    async def test_inserts_process_data(
        self,
        persister: DatabasePersister,
        mock_session: AsyncMock,
        default_config: BatchConfig,
        sample_timeseries: dict[str, np.ndarray],
        timestamps: np.ndarray,
    ) -> None:
        record_count = await persister.persist_batch(
            "SYN-003", default_config, sample_timeseries, timestamps, 42,
        )
        # 3 parameters (pH, DO, temperature) × 5 points = 15 rows
        assert record_count == 15
        # execute should be called for bulk inserts
        assert mock_session.execute.await_count > 0

    async def test_returns_record_count(
        self,
        persister: DatabasePersister,
        default_config: BatchConfig,
        sample_timeseries: dict[str, np.ndarray],
        timestamps: np.ndarray,
    ) -> None:
        count = await persister.persist_batch(
            "SYN-004", default_config, sample_timeseries, timestamps, 42,
        )
        assert isinstance(count, int)
        assert count > 0

    async def test_skips_timestamps_key(
        self,
        persister: DatabasePersister,
        mock_session: AsyncMock,
        default_config: BatchConfig,
        timestamps: np.ndarray,
    ) -> None:
        """The 'timestamps' key should not be persisted as a parameter."""
        data = {
            "timestamps": timestamps,
            "pH": np.full(5, 7.0),
        }
        count = await persister.persist_batch(
            "SYN-005", default_config, data, timestamps, 42,
        )
        # Only pH rows, not timestamps
        assert count == 5

    async def test_db_failure_raises_persistence_error(
        self,
        mock_session: AsyncMock,
        default_config: BatchConfig,
        sample_timeseries: dict[str, np.ndarray],
        timestamps: np.ndarray,
    ) -> None:
        mock_session.flush = AsyncMock(side_effect=Exception("DB connection lost"))
        persister = DatabasePersister(mock_session)

        with pytest.raises(PersistenceError, match="Database write failed"):
            await persister.persist_batch(
                "SYN-FAIL", default_config, sample_timeseries, timestamps, 42,
            )

    async def test_persistence_error_includes_batch_id(
        self,
        mock_session: AsyncMock,
        default_config: BatchConfig,
        sample_timeseries: dict[str, np.ndarray],
        timestamps: np.ndarray,
    ) -> None:
        mock_session.flush = AsyncMock(side_effect=Exception("fail"))
        persister = DatabasePersister(mock_session)

        with pytest.raises(PersistenceError) as exc_info:
            await persister.persist_batch(
                "SYN-ERR", default_config, sample_timeseries, timestamps, 42,
            )
        assert exc_info.value.batch_id == "SYN-ERR"


# ---------------------------------------------------------------------------
# cleanup_synthetic_data
# ---------------------------------------------------------------------------

@pytest.mark.unit
@pytest.mark.asyncio
class TestCleanupSyntheticData:
    async def test_cleanup_all_synthetic(
        self,
        persister: DatabasePersister,
        mock_session: AsyncMock,
    ) -> None:
        # Mock: query returns 2 synthetic batch IDs
        mock_result = MagicMock()
        mock_result.all.return_value = [("SYN-001",), ("SYN-002",)]
        mock_session.execute = AsyncMock(return_value=mock_result)

        # Mock delete result
        delete_result = MagicMock()
        delete_result.rowcount = 2
        # First call: select, second: delete process_data, third: delete batches
        mock_session.execute = AsyncMock(
            side_effect=[mock_result, MagicMock(), delete_result],
        )

        deleted = await persister.cleanup_synthetic_data()
        assert deleted == 2

    async def test_cleanup_specific_batch_ids(
        self,
        persister: DatabasePersister,
        mock_session: AsyncMock,
    ) -> None:
        mock_result = MagicMock()
        mock_result.all.return_value = [("SYN-001",)]
        delete_result = MagicMock()
        delete_result.rowcount = 1
        mock_session.execute = AsyncMock(
            side_effect=[mock_result, MagicMock(), delete_result],
        )

        deleted = await persister.cleanup_synthetic_data(batch_ids=["SYN-001"])
        assert deleted == 1

    async def test_cleanup_no_synthetic_data_returns_zero(
        self,
        persister: DatabasePersister,
        mock_session: AsyncMock,
    ) -> None:
        mock_result = MagicMock()
        mock_result.all.return_value = []
        mock_session.execute = AsyncMock(return_value=mock_result)

        deleted = await persister.cleanup_synthetic_data()
        assert deleted == 0

    async def test_cleanup_failure_raises_persistence_error(
        self,
        mock_session: AsyncMock,
    ) -> None:
        # begin_nested raises
        nested = AsyncMock()
        nested.__aenter__ = AsyncMock(side_effect=Exception("DB error"))
        nested.__aexit__ = AsyncMock(return_value=False)
        mock_session.begin_nested = MagicMock(return_value=nested)
        persister = DatabasePersister(mock_session)

        with pytest.raises(PersistenceError, match="Cleanup failed"):
            await persister.cleanup_synthetic_data()


# ---------------------------------------------------------------------------
# Parameter units mapping
# ---------------------------------------------------------------------------

@pytest.mark.unit
class TestParameterUnits:
    def test_all_main_parameters_have_units(self) -> None:
        expected = {"pH", "DO", "temperature", "glucose", "lactate", "VCD", "titer", "DCW"}
        for param in expected:
            assert param in _PARAMETER_UNITS, f"Missing unit for {param}"

    def test_unit_values_are_strings(self) -> None:
        for param, unit in _PARAMETER_UNITS.items():
            assert isinstance(unit, str)
            assert len(unit) > 0
