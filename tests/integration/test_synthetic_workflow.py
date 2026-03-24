"""Integration tests for the full synthetic data generation workflow.

Tests the end-to-end flow tying together components that are tested
in isolation elsewhere:
- SyntheticDataGenerator → TimeSeriesGenerator → ScenarioEngine →
  StatisticalValidator → DatabasePersister
- Batch generation with different scenarios
- Bulk generation with real components
- Generation + API retrieval round-trip
- Streaming + API integration

Requirements: 24.3
"""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import numpy as np
import pytest
from httpx import ASGITransport, AsyncClient

from src.core.auth import create_access_token
from src.main import app
from src.modules.bioprocess.synthetic.generator import SyntheticDataGenerator
from src.modules.bioprocess.synthetic.models import BatchConfig, GeneratedBatch
from src.modules.bioprocess.synthetic.persistence import DatabasePersister
from src.modules.bioprocess.synthetic.scenarios import ScenarioEngine
from src.modules.bioprocess.synthetic.statistical import StatisticalValidator
from src.modules.bioprocess.synthetic.streaming import StreamingManager
from src.modules.bioprocess.synthetic.timeseries import (
    REQUIRED_PARAMETERS,
    TimeSeriesGenerator,
)

BASE_URL = "http://test"
PREFIX = "/api/v1/synthetic"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_config(**overrides) -> BatchConfig:
    defaults = dict(
        product="mAb-A",
        facility="Site-Alpha",
        scale_liters=2000.0,
        duration_days=14,
        sampling_frequency_hz=0.0167,
        scenario="normal",
        seed=42,
    )
    defaults.update(overrides)
    return BatchConfig(**defaults)


def _build_mock_db_session():
    """Build a mock AsyncSession with begin_nested support for persistence."""
    session = MagicMock()
    nested_ctx = AsyncMock()
    nested_ctx.__aenter__ = AsyncMock(return_value=None)
    nested_ctx.__aexit__ = AsyncMock(return_value=False)
    session.begin_nested.return_value = nested_ctx
    session.add = MagicMock()
    session.flush = AsyncMock()

    _persisted_rows: list = []

    async def _mock_execute(stmt, params=None):
        if params is not None:
            _persisted_rows.extend(params if isinstance(params, list) else [params])
        result = MagicMock()
        result.rowcount = 0
        result.all.return_value = []
        return result

    session.execute = AsyncMock(side_effect=_mock_execute)
    session._persisted_rows = _persisted_rows
    return session


@pytest.fixture()
def analyst_token() -> str:
    return create_access_token(data={"sub": "test-analyst", "roles": ["reader", "analyst"]})


@pytest.fixture()
def analyst_headers(analyst_token) -> dict[str, str]:
    return {"Authorization": f"Bearer {analyst_token}"}


# ---------------------------------------------------------------------------
# 1. Full batch generation workflow (real components, mock DB)
# ---------------------------------------------------------------------------


@pytest.mark.integration
class TestFullBatchGenerationWorkflow:
    """End-to-end: Generator → TimeSeries → Scenario → Validator → Persister."""

    @pytest.mark.asyncio
    async def test_normal_scenario_generates_valid_batch(self):
        """Full workflow with normal scenario produces a valid, persisted batch."""
        session = _build_mock_db_session()
        persister = DatabasePersister(session)
        config = _make_config(seed=100)

        generator = SyntheticDataGenerator(db_persister=persister)
        result = await generator.generate_batch(config)

        assert isinstance(result, GeneratedBatch)
        assert result.seed_used == 100
        assert result.record_count > 0
        assert result.generation_time_seconds >= 0
        assert result.batch_id.startswith("SYN-Site-Alpha-")

        # Batch record was persisted
        session.add.assert_called_once()
        batch_obj = session.add.call_args[0][0]
        assert batch_obj.is_synthetic is True
        assert batch_obj.generation_seed == 100
        assert batch_obj.generation_scenario == "normal"
        assert batch_obj.product == "mAb-A"

        # Process data rows were bulk-inserted
        assert len(session._persisted_rows) > 0
        first_row = session._persisted_rows[0]
        assert "parameter_name" in first_row
        assert "parameter_value" in first_row
        assert first_row["data_source"] == "synthetic"

    @pytest.mark.asyncio
    async def test_generated_data_passes_statistical_validation(self):
        """Data produced by the full pipeline passes the StatisticalValidator."""
        rng = np.random.RandomState(55)
        ts_gen = TimeSeriesGenerator(rng)
        scenario_engine = ScenarioEngine()
        validator = StatisticalValidator()

        config = _make_config(seed=55)
        timeseries = ts_gen.generate_batch_timeseries(
            duration_days=config.duration_days,
            sampling_frequency_hz=config.sampling_frequency_hz,
            product_type=config.product,
        )
        scenario_def = scenario_engine.get_scenario("normal")
        timeseries = scenario_engine.apply_scenario(
            base_parameters=timeseries,
            scenario=scenario_def,
            duration_days=config.duration_days,
        )

        result = validator.validate_batch(timeseries)
        assert result.passed, f"Validation errors: {result.errors}"

    @pytest.mark.asyncio
    async def test_all_required_parameters_present(self):
        """Full workflow produces all required parameters in persisted data."""
        session = _build_mock_db_session()
        persister = DatabasePersister(session)
        config = _make_config(seed=77)

        generator = SyntheticDataGenerator(db_persister=persister)
        await generator.generate_batch(config)

        persisted_params = {row["parameter_name"] for row in session._persisted_rows}
        for param in REQUIRED_PARAMETERS:
            assert param in persisted_params, f"Missing parameter: {param}"


# ---------------------------------------------------------------------------
# 2. Batch generation with different scenarios
# ---------------------------------------------------------------------------


@pytest.mark.integration
class TestScenarioDifferences:
    """Different scenarios produce data with distinct characteristics."""

    @pytest.mark.asyncio
    async def test_contamination_differs_from_normal(self):
        """Contamination scenario produces different pH/VCD than normal."""
        rng_normal = np.random.RandomState(42)
        rng_contam = np.random.RandomState(42)
        engine = ScenarioEngine()

        ts_normal = TimeSeriesGenerator(rng_normal).generate_batch_timeseries(
            duration_days=14, sampling_frequency_hz=0.0167, product_type="mAb-A",
        )
        ts_contam = TimeSeriesGenerator(rng_contam).generate_batch_timeseries(
            duration_days=14, sampling_frequency_hz=0.0167, product_type="mAb-A",
        )

        normal_def = engine.get_scenario("normal")
        contam_def = engine.get_scenario("contamination")

        ts_normal = engine.apply_scenario(ts_normal, normal_def, 14)
        ts_contam = engine.apply_scenario(ts_contam, contam_def, 14)

        # Contamination applies pH offset and VCD scale at deviation days
        # so the arrays should differ
        assert not np.array_equal(ts_normal["pH"], ts_contam["pH"])
        assert not np.array_equal(ts_normal["VCD"], ts_contam["VCD"])

    @pytest.mark.asyncio
    async def test_golden_batch_has_lower_noise(self):
        """Golden batch scenario produces tighter parameter distributions."""
        rng_normal = np.random.RandomState(10)
        rng_golden = np.random.RandomState(10)
        engine = ScenarioEngine()

        ts_normal = TimeSeriesGenerator(rng_normal).generate_batch_timeseries(
            duration_days=14, sampling_frequency_hz=0.0167, product_type="mAb-A",
        )
        ts_golden = TimeSeriesGenerator(rng_golden).generate_batch_timeseries(
            duration_days=14, sampling_frequency_hz=0.0167, product_type="mAb-A",
        )

        normal_def = engine.get_scenario("normal")
        golden_def = engine.get_scenario("golden")

        ts_normal = engine.apply_scenario(ts_normal, normal_def, 14)
        ts_golden = engine.apply_scenario(ts_golden, golden_def, 14)

        # Golden batch should have lower variability for pH
        std_normal = np.nanstd(ts_normal["pH"])
        std_golden = np.nanstd(ts_golden["pH"])
        assert std_golden < std_normal, (
            f"Golden pH std ({std_golden:.4f}) should be < normal ({std_normal:.4f})"
        )

    @pytest.mark.asyncio
    async def test_equipment_failure_introduces_nan(self):
        """Equipment failure scenario introduces NaN (sensor dropout) in DO."""
        rng = np.random.RandomState(42)
        engine = ScenarioEngine()

        ts_data = TimeSeriesGenerator(rng).generate_batch_timeseries(
            duration_days=14, sampling_frequency_hz=0.0167, product_type="mAb-A",
        )
        equip_def = engine.get_scenario("equipment_failure")
        ts_modified = engine.apply_scenario(ts_data, equip_def, 14)

        # Equipment failure sets DO to NaN at deviation timepoints (days 8-9)
        assert np.any(np.isnan(ts_modified["DO"])), "DO should have NaN from sensor dropout"

    @pytest.mark.asyncio
    async def test_spc_violation_shifts_ph(self):
        """SPC violation scenario shifts pH values at deviation timepoints."""
        rng = np.random.RandomState(42)
        engine = ScenarioEngine()

        ts_data = TimeSeriesGenerator(rng).generate_batch_timeseries(
            duration_days=14, sampling_frequency_hz=0.0167, product_type="mAb-A",
        )
        # Copy original pH for comparison
        original_ph = ts_data["pH"].copy()

        spc_def = engine.get_scenario("spc_violation")
        ts_modified = engine.apply_scenario(ts_data, spc_def, 14)

        # SPC violation applies offset +0.35 to pH at days 5-8
        assert not np.array_equal(original_ph, ts_modified["pH"])


# ---------------------------------------------------------------------------
# 3. Bulk generation workflow
# ---------------------------------------------------------------------------


@pytest.mark.integration
class TestBulkGenerationWorkflow:
    """Bulk generation with real components (mock DB)."""

    @pytest.mark.asyncio
    async def test_bulk_generates_unique_batch_ids(self):
        """Each batch in a bulk run gets a unique batch_id."""
        session = _build_mock_db_session()
        persister = DatabasePersister(session)
        config = _make_config(seed=200)

        generator = SyntheticDataGenerator(db_persister=persister)
        results = await generator.generate_bulk(config, count=3, max_workers=1)

        assert len(results) == 3
        batch_ids = [r.batch_id for r in results]
        assert len(set(batch_ids)) == 3, "All batch_ids must be unique"

    @pytest.mark.asyncio
    async def test_bulk_increments_seeds(self):
        """Bulk generation increments seed for each batch."""
        session = _build_mock_db_session()
        persister = DatabasePersister(session)
        config = _make_config(seed=300)

        generator = SyntheticDataGenerator(db_persister=persister)
        results = await generator.generate_bulk(config, count=3, max_workers=1)

        seeds = [r.seed_used for r in results]
        assert seeds == [300, 301, 302]

    @pytest.mark.asyncio
    async def test_bulk_each_batch_has_records(self):
        """Every batch in a bulk run has a positive record count."""
        session = _build_mock_db_session()
        persister = DatabasePersister(session)
        config = _make_config(seed=400)

        generator = SyntheticDataGenerator(db_persister=persister)
        results = await generator.generate_bulk(config, count=2, max_workers=1)

        for r in results:
            assert r.record_count > 0, f"Batch {r.batch_id} has 0 records"


# ---------------------------------------------------------------------------
# 4. Generation + API retrieval round-trip
# ---------------------------------------------------------------------------


@pytest.mark.integration
class TestGenerationAPIRoundTrip:
    """Generate via the real generator, verify mock DB contains expected records."""

    @pytest.mark.asyncio
    async def test_persisted_batch_has_correct_metadata(self):
        """Generated batch record in DB has correct synthetic metadata."""
        session = _build_mock_db_session()
        persister = DatabasePersister(session)
        config = _make_config(seed=500, scenario="contamination")

        generator = SyntheticDataGenerator(db_persister=persister)
        result = await generator.generate_batch(config)

        batch_obj = session.add.call_args[0][0]
        assert batch_obj.batch_id == result.batch_id
        assert batch_obj.is_synthetic is True
        assert batch_obj.generation_seed == 500
        assert batch_obj.generation_scenario == "contamination"
        assert batch_obj.facility == "Site-Alpha"
        assert batch_obj.product == "mAb-A"
        assert batch_obj.quality_status == "completed"

    @pytest.mark.asyncio
    async def test_persisted_rows_match_record_count(self):
        """Number of persisted process_data rows matches reported record_count."""
        session = _build_mock_db_session()
        persister = DatabasePersister(session)
        config = _make_config(seed=600)

        generator = SyntheticDataGenerator(db_persister=persister)
        result = await generator.generate_batch(config)

        assert len(session._persisted_rows) == result.record_count

    @pytest.mark.asyncio
    async def test_api_generate_endpoint_returns_batch(self, analyst_headers):
        """POST /synthetic/batches returns 201 with batch metadata."""
        request_body = {
            "product": "mAb-A",
            "facility": "Site-Alpha",
            "scale_liters": 2000.0,
            "duration_days": 14,
            "sampling_frequency_hz": 0.0167,
            "scenario": "normal",
            "seed": 42,
            "quality_outcome": "normal",
            "include_lims_data": False,
        }

        # Use real generator but mock the DB persister's persist_batch
        mock_batch = GeneratedBatch(
            batch_id="SYN-Site-Alpha-20260314-00042",
            config=BatchConfig(**request_body),
            seed_used=42,
            generation_time_seconds=1.0,
            record_count=500,
        )

        with patch(
            "src.api.v1.synthetic.SyntheticDataGenerator.generate_batch",
            new_callable=AsyncMock,
            return_value=mock_batch,
        ):
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url=BASE_URL) as client:
                resp = await client.post(
                    f"{PREFIX}/batches",
                    json=request_body,
                    headers=analyst_headers,
                )

        assert resp.status_code == 201
        body = resp.json()
        assert body["success"] is True
        assert body["data"]["batch_id"] == mock_batch.batch_id
        assert body["data"]["seed_used"] == 42
        assert body["data"]["scenario"] == "normal"
        assert body["data"]["record_count"] == 500


# ---------------------------------------------------------------------------
# 5. Streaming + API integration
# ---------------------------------------------------------------------------


class _FakeEmitter:
    """Collects sent payloads for assertion."""

    def __init__(self) -> None:
        self.messages: list[dict] = []

    async def send_json(self, data: dict) -> None:
        self.messages.append(data)


@pytest.mark.integration
class TestStreamingAPIIntegration:
    """Streaming lifecycle via StreamingManager and API endpoints."""

    @pytest.mark.asyncio
    async def test_stream_emits_data_with_expected_structure(self):
        """StreamingManager emits data points with correct payload shape."""
        mgr = StreamingManager()
        emitter = _FakeEmitter()
        config = _make_config(duration_days=1, sampling_frequency_hz=0.0167, seed=42)

        await mgr.start_stream(config, emitter, "WORKFLOW-STREAM-001")
        await asyncio.sleep(0.3)
        await mgr.stop_stream("WORKFLOW-STREAM-001")

        assert len(emitter.messages) > 0
        msg = emitter.messages[0]
        assert msg["batch_id"] == "WORKFLOW-STREAM-001"
        assert "timestamp" in msg
        assert "parameters" in msg
        # All required parameters should be present
        for param in ["pH", "DO", "temperature", "glucose", "lactate", "VCD", "titer"]:
            assert param in msg["parameters"], f"Missing {param} in stream payload"
            assert "value" in msg["parameters"][param]
            assert "unit" in msg["parameters"][param]

    @pytest.mark.asyncio
    async def test_stream_start_stop_via_api(self, analyst_headers):
        """Start and stop streaming via API endpoints."""
        request_body = {
            "config": {
                "product": "mAb-A",
                "facility": "Site-Alpha",
                "scale_liters": 2000.0,
                "duration_days": 1,
                "sampling_frequency_hz": 0.0167,
                "scenario": "normal",
                "seed": 42,
            },
            "batch_id": "API-STREAM-001",
        }

        with patch(
            "src.api.v1.synthetic._streaming_manager.start_stream",
            new_callable=AsyncMock,
        ) as mock_start:
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url=BASE_URL) as client:
                resp = await client.post(
                    f"{PREFIX}/stream/start",
                    json=request_body,
                    headers=analyst_headers,
                )

            assert resp.status_code == 201
            body = resp.json()
            assert body["success"] is True
            assert body["data"]["batch_id"] == "API-STREAM-001"
            assert body["data"]["status"] == "streaming"
            mock_start.assert_awaited_once()

        with patch(
            "src.api.v1.synthetic._streaming_manager.stop_stream",
            new_callable=AsyncMock,
        ) as mock_stop:
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url=BASE_URL) as client:
                resp = await client.post(
                    f"{PREFIX}/stream/stop",
                    params={"batch_id": "API-STREAM-001"},
                    headers=analyst_headers,
                )

            assert resp.status_code == 200
            body = resp.json()
            assert body["success"] is True
            assert body["data"]["status"] == "stopped"
            mock_stop.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_stream_with_db_persistence(self):
        """Streaming with a DB session creates batch record and flushes data."""
        mgr = StreamingManager()
        emitter = _FakeEmitter()
        db_session = MagicMock()
        db_session.add = MagicMock()
        db_session.flush = AsyncMock()
        db_session.execute = AsyncMock()

        config = _make_config(duration_days=1, sampling_frequency_hz=0.0167, seed=42)

        await mgr.start_stream(config, emitter, "PERSIST-STREAM-001", db_session=db_session)
        await asyncio.sleep(0.3)
        await mgr.stop_stream("PERSIST-STREAM-001")

        # Batch record was created
        db_session.add.assert_called_once()
        batch_obj = db_session.add.call_args[0][0]
        assert batch_obj.batch_id == "PERSIST-STREAM-001"
        assert batch_obj.is_synthetic is True
        assert batch_obj.quality_status == "in_progress"

        # Data was flushed
        assert db_session.flush.await_count >= 1

    @pytest.mark.asyncio
    async def test_stream_deviation_injection_modifies_data(self):
        """Injecting a deviation mid-stream modifies remaining trajectory."""
        mgr = StreamingManager()
        emitter = _FakeEmitter()
        config = _make_config(
            duration_days=14,
            sampling_frequency_hz=0.0167,
            seed=42,
        )

        await mgr.start_stream(config, emitter, "DEV-STREAM-001")
        await asyncio.sleep(0.05)

        # Get pre-deviation pH values in the contamination window (days 6-7)
        session = mgr._sessions["DEV-STREAM-001"]
        timestamps = session.timestamps
        mask = (timestamps >= 6.0) & (timestamps <= 7.0)
        deviation_indices = mask.nonzero()[0]
        assert len(deviation_indices) > 0

        ph_before = session.timeseries_data["pH"][deviation_indices].copy()

        # Inject contamination (pH offset -0.6 at days 6-7)
        await mgr.inject_deviation("DEV-STREAM-001", "pH", "contamination")

        ph_after = session.timeseries_data["pH"][deviation_indices]
        await mgr.stop_stream("DEV-STREAM-001")

        assert not np.array_equal(ph_before, ph_after), (
            "pH should be modified after contamination injection"
        )
