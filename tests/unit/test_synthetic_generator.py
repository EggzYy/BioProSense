"""Unit tests for SyntheticDataGenerator orchestrator.

Tests cover:
- Single batch generation workflow
- Quality outcome computation
- Seed handling (provided vs auto-generated)
- Error handling and rollback
- Bulk generation with progress tracking
"""

from __future__ import annotations

from unittest.mock import AsyncMock

import numpy as np
import pytest

from src.modules.bioprocess.synthetic.exceptions import (
    PersistenceError,
    ValidationError,
)
from src.modules.bioprocess.synthetic.generator import (
    SyntheticDataGenerator,
    _generate_batch_id,
    _generate_single_batch_sync,
    _resolve_seed,
    compute_quality_outcomes,
)
from src.modules.bioprocess.synthetic.models import BatchConfig, GeneratedBatch
from src.modules.bioprocess.synthetic.persistence import DatabasePersister
from src.modules.bioprocess.synthetic.timeseries import TimeSeriesGenerator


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
def mock_persister() -> AsyncMock:
    persister = AsyncMock(spec=DatabasePersister)
    persister.persist_batch = AsyncMock(return_value=1000)
    return persister


@pytest.fixture()
def generator(mock_persister: AsyncMock) -> SyntheticDataGenerator:
    return SyntheticDataGenerator(db_persister=mock_persister)


# ---------------------------------------------------------------------------
# Helper tests
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestHelpers:
    def test_resolve_seed_with_value(self) -> None:
        assert _resolve_seed(123) == 123

    def test_resolve_seed_none_returns_int(self) -> None:
        seed = _resolve_seed(None)
        assert isinstance(seed, int)
        assert 0 <= seed < 2**31

    def test_resolve_seed_none_is_nondeterministic(self) -> None:
        seeds = {_resolve_seed(None) for _ in range(10)}
        # Very unlikely all 10 are the same
        assert len(seeds) > 1

    def test_generate_batch_id_format(self) -> None:
        bid = _generate_batch_id("Site-Alpha", 42)
        assert bid.startswith("SYN-Site-Alpha-")
        assert bid.endswith("-00042")

    def test_generate_batch_id_seed_modulo(self) -> None:
        bid = _generate_batch_id("FAC", 123456)
        assert bid.endswith("-23456")


# ---------------------------------------------------------------------------
# Quality outcome computation
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestQualityOutcomes:
    def test_returns_all_keys(self) -> None:
        rng = np.random.RandomState(42)
        ts = TimeSeriesGenerator(rng)
        data = ts.generate_batch_timeseries(14, 0.0167, "mAb-A", "normal")
        result = compute_quality_outcomes(data, rng)

        expected_keys = {
            "final_titer",
            "final_viability",
            "hcp_ppm",
            "aggregates_pct",
            "charge_variants_pct",
            "downstream_yield_pct",
        }
        assert set(result.keys()) == expected_keys

    def test_values_in_realistic_ranges(self) -> None:
        rng = np.random.RandomState(42)
        ts = TimeSeriesGenerator(rng)
        data = ts.generate_batch_timeseries(14, 0.0167, "mAb-A", "normal")
        q = compute_quality_outcomes(data, rng)

        assert 0.0 <= q["final_titer"] <= 8.0
        assert 30.0 <= q["final_viability"] <= 99.0
        assert 10.0 <= q["hcp_ppm"] <= 500.0
        assert 0.1 <= q["aggregates_pct"] <= 10.0
        assert 5.0 <= q["charge_variants_pct"] <= 40.0
        assert 30.0 <= q["downstream_yield_pct"] <= 95.0

    def test_high_quality_yields_higher_titer(self) -> None:
        rng_h = np.random.RandomState(42)
        ts_h = TimeSeriesGenerator(rng_h)
        data_h = ts_h.generate_batch_timeseries(14, 0.0167, "mAb-A", "high")
        q_h = compute_quality_outcomes(data_h, np.random.RandomState(42))

        rng_l = np.random.RandomState(42)
        ts_l = TimeSeriesGenerator(rng_l)
        data_l = ts_l.generate_batch_timeseries(14, 0.0167, "mAb-A", "low")
        q_l = compute_quality_outcomes(data_l, np.random.RandomState(42))

        assert q_h["final_titer"] > q_l["final_titer"]

    def test_deterministic_with_same_seed(self) -> None:
        rng1 = np.random.RandomState(99)
        ts1 = TimeSeriesGenerator(rng1)
        data1 = ts1.generate_batch_timeseries(14, 0.0167, "mAb-A", "normal")
        q1 = compute_quality_outcomes(data1, np.random.RandomState(99))

        rng2 = np.random.RandomState(99)
        ts2 = TimeSeriesGenerator(rng2)
        data2 = ts2.generate_batch_timeseries(14, 0.0167, "mAb-A", "normal")
        q2 = compute_quality_outcomes(data2, np.random.RandomState(99))

        for key in q1:
            assert q1[key] == pytest.approx(q2[key])


# ---------------------------------------------------------------------------
# Sync single-batch generation (used by bulk)
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestGenerateSingleBatchSync:
    def test_returns_valid_tuple(self, default_config: BatchConfig) -> None:
        meta, ts_data, quality = _generate_single_batch_sync(default_config, 42)

        assert isinstance(meta, GeneratedBatch)
        assert meta.seed_used == 42
        assert meta.record_count > 0
        assert meta.generation_time_seconds >= 0
        assert "timestamps" in ts_data
        assert "final_titer" in quality

    def test_different_seeds_produce_different_batches(
        self, default_config: BatchConfig,
    ) -> None:
        meta1, ts1, _ = _generate_single_batch_sync(default_config, 1)
        meta2, ts2, _ = _generate_single_batch_sync(default_config, 2)

        assert meta1.batch_id != meta2.batch_id
        # Titer trajectories should differ
        assert not np.array_equal(ts1["titer"], ts2["titer"])

    def test_same_seed_produces_identical_data(
        self, default_config: BatchConfig,
    ) -> None:
        _, ts1, q1 = _generate_single_batch_sync(default_config, 42)
        _, ts2, q2 = _generate_single_batch_sync(default_config, 42)

        for param in ("pH", "DO", "temperature", "glucose", "VCD", "titer"):
            np.testing.assert_array_equal(ts1[param], ts2[param])
        for key in q1:
            assert q1[key] == pytest.approx(q2[key])

    def test_invalid_scenario_raises(self, default_config: BatchConfig) -> None:
        bad_config = default_config.model_copy(update={"scenario": "nonexistent"})
        with pytest.raises(Exception):
            _generate_single_batch_sync(bad_config, 42)


# ---------------------------------------------------------------------------
# Async generate_batch
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
class TestGenerateBatch:
    async def test_generates_and_persists(
        self,
        generator: SyntheticDataGenerator,
        mock_persister: AsyncMock,
        default_config: BatchConfig,
    ) -> None:
        result = await generator.generate_batch(default_config)

        assert isinstance(result, GeneratedBatch)
        assert result.seed_used == 42
        assert result.batch_id.startswith("SYN-Site-Alpha-")
        mock_persister.persist_batch.assert_awaited_once()

    async def test_auto_seed_when_none(
        self,
        generator: SyntheticDataGenerator,
        mock_persister: AsyncMock,
    ) -> None:
        config = BatchConfig(
            product="mAb-A",
            facility="Site-Alpha",
            scale_liters=2000.0,
            duration_days=14,
            sampling_frequency_hz=0.0167,
            scenario="normal",
            seed=None,
            include_lims_data=False,
        )
        result = await generator.generate_batch(config)
        assert isinstance(result.seed_used, int)
        assert result.seed_used >= 0

    async def test_persistence_failure_raises(
        self,
        mock_persister: AsyncMock,
        default_config: BatchConfig,
    ) -> None:
        mock_persister.persist_batch = AsyncMock(
            side_effect=PersistenceError("DB down", batch_id="x"),
        )
        gen = SyntheticDataGenerator(db_persister=mock_persister)

        with pytest.raises(PersistenceError):
            await gen.generate_batch(default_config)

    async def test_records_generation_time(
        self,
        generator: SyntheticDataGenerator,
        default_config: BatchConfig,
    ) -> None:
        result = await generator.generate_batch(default_config)
        assert result.generation_time_seconds >= 0.0

    async def test_record_count_from_persister(
        self,
        mock_persister: AsyncMock,
        default_config: BatchConfig,
    ) -> None:
        mock_persister.persist_batch = AsyncMock(return_value=5555)
        gen = SyntheticDataGenerator(db_persister=mock_persister)
        result = await gen.generate_batch(default_config)
        assert result.record_count == 5555


# ---------------------------------------------------------------------------
# Async generate_bulk
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.asyncio
class TestGenerateBulk:
    async def test_generates_correct_count(
        self,
        generator: SyntheticDataGenerator,
        mock_persister: AsyncMock,
        default_config: BatchConfig,
    ) -> None:
        results = await generator.generate_bulk(default_config, count=3, max_workers=1)
        assert len(results) == 3
        assert mock_persister.persist_batch.await_count == 3

    async def test_seeds_are_incremented(
        self,
        generator: SyntheticDataGenerator,
        default_config: BatchConfig,
    ) -> None:
        results = await generator.generate_bulk(default_config, count=3, max_workers=1)
        seeds = [r.seed_used for r in results]
        assert seeds == [42, 43, 44]

    async def test_progress_callback_invoked(
        self,
        generator: SyntheticDataGenerator,
        default_config: BatchConfig,
    ) -> None:
        calls: list[tuple[int, int]] = []
        await generator.generate_bulk(
            default_config,
            count=3,
            progress_callback=lambda done, total: calls.append((done, total)),
            max_workers=1,
        )
        assert calls == [(1, 3), (2, 3), (3, 3)]

    async def test_count_zero_raises(
        self,
        generator: SyntheticDataGenerator,
        default_config: BatchConfig,
    ) -> None:
        with pytest.raises(ValidationError, match="1–100"):
            await generator.generate_bulk(default_config, count=0)

    async def test_count_over_100_raises(
        self,
        generator: SyntheticDataGenerator,
        default_config: BatchConfig,
    ) -> None:
        with pytest.raises(ValidationError, match="1–100"):
            await generator.generate_bulk(default_config, count=101)

    async def test_persistence_failure_in_bulk_raises(
        self,
        mock_persister: AsyncMock,
        default_config: BatchConfig,
    ) -> None:
        # Fail on the second persist call
        mock_persister.persist_batch = AsyncMock(
            side_effect=[1000, PersistenceError("fail", batch_id="x")],
        )
        gen = SyntheticDataGenerator(db_persister=mock_persister)

        with pytest.raises(PersistenceError):
            await gen.generate_bulk(default_config, count=2, max_workers=1)

    async def test_unique_batch_ids(
        self,
        generator: SyntheticDataGenerator,
        default_config: BatchConfig,
    ) -> None:
        results = await generator.generate_bulk(default_config, count=5, max_workers=1)
        ids = [r.batch_id for r in results]
        assert len(set(ids)) == 5
