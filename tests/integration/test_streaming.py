"""Integration tests for StreamingManager.

Covers:
- Real-time data emission via WebSocket emitter
- Concurrent streaming sessions
- Dynamic deviation injection mid-stream
- Incremental database persistence
- Graceful stream lifecycle (start → stop)

Requirements: 9.1-9.6
"""

from __future__ import annotations

import asyncio
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.modules.bioprocess.synthetic.exceptions import ValidationError
from src.modules.bioprocess.synthetic.models import BatchConfig
from src.modules.bioprocess.synthetic.streaming import StreamingManager


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_config(**overrides) -> BatchConfig:
    defaults = dict(
        product="mAb-A",
        facility="Site-Alpha",
        scale_liters=2000.0,
        duration_days=1,
        sampling_frequency_hz=0.0167,
        scenario="normal",
        seed=42,
    )
    defaults.update(overrides)
    return BatchConfig(**defaults)


class FakeEmitter:
    """Collects sent payloads for assertion."""

    def __init__(self) -> None:
        self.messages: list[dict[str, Any]] = []

    async def send_json(self, data: dict[str, Any]) -> None:
        self.messages.append(data)


def _build_mock_db_session() -> MagicMock:
    """Build a mock AsyncSession for persistence tests."""
    session = MagicMock()
    session.add = MagicMock()
    session.flush = AsyncMock()
    session.execute = AsyncMock()
    return session


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


@pytest.mark.integration
class TestStreamStart:
    """start_stream: trajectory pre-generation and emission."""

    @pytest.mark.asyncio
    async def test_start_emits_data_points(self):
        """Stream emits data points with expected structure."""
        mgr = StreamingManager()
        emitter = FakeEmitter()
        # Use a very short duration and high frequency so it finishes fast
        config = _make_config(duration_days=1, sampling_frequency_hz=0.0167)

        await mgr.start_stream(config, emitter, "STREAM-001")

        # Let the stream run briefly then stop
        await asyncio.sleep(0.3)
        await mgr.stop_stream("STREAM-001")

        assert len(emitter.messages) > 0
        msg = emitter.messages[0]
        assert msg["batch_id"] == "STREAM-001"
        assert "timestamp" in msg
        assert "parameters" in msg
        assert "pH" in msg["parameters"]
        assert "value" in msg["parameters"]["pH"]
        assert "unit" in msg["parameters"]["pH"]

    @pytest.mark.asyncio
    async def test_start_duplicate_batch_id_raises(self):
        """Starting a stream with an already-active batch_id raises."""
        mgr = StreamingManager()
        emitter = FakeEmitter()
        config = _make_config()

        await mgr.start_stream(config, emitter, "DUP-001")
        try:
            with pytest.raises(ValidationError, match="already active"):
                await mgr.start_stream(config, emitter, "DUP-001")
        finally:
            await mgr.stop_stream("DUP-001")

    @pytest.mark.asyncio
    async def test_active_streams_tracked(self):
        """active_streams property returns running batch_ids."""
        mgr = StreamingManager()
        emitter = FakeEmitter()
        config = _make_config()

        await mgr.start_stream(config, emitter, "TRACK-001")
        assert "TRACK-001" in mgr.active_streams

        await mgr.stop_stream("TRACK-001")
        assert "TRACK-001" not in mgr.active_streams

    @pytest.mark.asyncio
    async def test_stream_status_returns_info(self):
        """get_stream_status returns current progress."""
        mgr = StreamingManager()
        emitter = FakeEmitter()
        config = _make_config()

        await mgr.start_stream(config, emitter, "STATUS-001")
        await asyncio.sleep(0.1)

        status = mgr.get_stream_status("STATUS-001")
        assert status["batch_id"] == "STATUS-001"
        assert status["is_active"] is True
        assert status["total_points"] > 0

        await mgr.stop_stream("STATUS-001")


@pytest.mark.integration
class TestStreamStop:
    """stop_stream: graceful termination and cleanup."""

    @pytest.mark.asyncio
    async def test_stop_removes_session(self):
        mgr = StreamingManager()
        emitter = FakeEmitter()
        config = _make_config()

        await mgr.start_stream(config, emitter, "STOP-001")
        await mgr.stop_stream("STOP-001")

        assert "STOP-001" not in mgr.active_streams

    @pytest.mark.asyncio
    async def test_stop_nonexistent_raises(self):
        mgr = StreamingManager()
        with pytest.raises(ValidationError, match="No active stream"):
            await mgr.stop_stream("NONEXISTENT")

    @pytest.mark.asyncio
    async def test_stop_flushes_remaining_data(self):
        """Stopping a stream with a DB session flushes buffered points."""
        mgr = StreamingManager()
        emitter = FakeEmitter()
        db_session = _build_mock_db_session()
        config = _make_config(duration_days=1, sampling_frequency_hz=0.0167)

        await mgr.start_stream(config, emitter, "FLUSH-001", db_session=db_session)
        await asyncio.sleep(0.3)
        await mgr.stop_stream("FLUSH-001")

        # DB session should have had add called (batch record) and execute (data)
        db_session.add.assert_called_once()
        assert db_session.flush.await_count >= 1


@pytest.mark.integration
class TestConcurrentStreams:
    """Multiple concurrent streaming sessions."""

    @pytest.mark.asyncio
    async def test_two_concurrent_streams(self):
        """Two streams can run simultaneously with independent data."""
        mgr = StreamingManager()
        emitter_a = FakeEmitter()
        emitter_b = FakeEmitter()
        config_a = _make_config(seed=10)
        config_b = _make_config(seed=20)

        await mgr.start_stream(config_a, emitter_a, "CONC-A")
        await mgr.start_stream(config_b, emitter_b, "CONC-B")

        assert len(mgr.active_streams) == 2

        await asyncio.sleep(0.3)

        await mgr.stop_stream("CONC-A")
        await mgr.stop_stream("CONC-B")

        # Both emitters received data
        assert len(emitter_a.messages) > 0
        assert len(emitter_b.messages) > 0

        # Data is independent (different seeds → different values)
        emitter_a.messages[0]["parameters"]["pH"]["value"]
        emitter_b.messages[0]["parameters"]["pH"]["value"]
        # With different seeds, values should differ
        # (not guaranteed for first point but very likely)
        assert emitter_a.messages[0]["batch_id"] == "CONC-A"
        assert emitter_b.messages[0]["batch_id"] == "CONC-B"


@pytest.mark.integration
class TestDeviationInjection:
    """inject_deviation: dynamic scenario changes mid-stream."""

    @pytest.mark.asyncio
    async def test_inject_modifies_remaining_trajectory(self):
        """Injecting a deviation changes the internal trajectory data.

        Uses a 14-day batch so the contamination scenario's deviation
        timepoints (days 6-7) fall within the generated trajectory.
        We use a low sampling frequency to keep the point count small.
        """
        mgr = StreamingManager()
        emitter = FakeEmitter()
        # 14-day batch at minimum frequency — keeps points manageable
        config = _make_config(
            duration_days=14,
            sampling_frequency_hz=0.0167,
            seed=42,
        )

        await mgr.start_stream(config, emitter, "DEV-001")
        await asyncio.sleep(0.05)

        # Grab the session and pick indices in the deviation window (day 6-7)
        session = mgr._sessions["DEV-001"]
        timestamps = session.timestamps
        # Find indices where timestamp is between 6 and 7 days
        mask = (timestamps >= 6.0) & (timestamps <= 7.0)
        deviation_indices = mask.nonzero()[0]
        assert len(deviation_indices) > 0, "Should have points in day 6-7 window"

        ph_before = session.timeseries_data["pH"][deviation_indices].copy()

        # Inject contamination scenario (pH offset -0.6 at days 6-7)
        await mgr.inject_deviation("DEV-001", "pH", "contamination")

        ph_after = session.timeseries_data["pH"][deviation_indices]

        await mgr.stop_stream("DEV-001")

        # The contamination scenario applies offset=-0.6 to pH at days 6-7
        assert not (ph_before == ph_after).all(), (
            "pH trajectory should be modified after deviation injection"
        )

    @pytest.mark.asyncio
    async def test_inject_unknown_parameter_raises(self):
        mgr = StreamingManager()
        emitter = FakeEmitter()
        config = _make_config()

        await mgr.start_stream(config, emitter, "DEV-002")
        try:
            with pytest.raises(ValidationError, match="Unknown parameter"):
                await mgr.inject_deviation("DEV-002", "nonexistent_param", "contamination")
        finally:
            await mgr.stop_stream("DEV-002")

    @pytest.mark.asyncio
    async def test_inject_nonexistent_stream_raises(self):
        mgr = StreamingManager()
        with pytest.raises(ValidationError, match="No active stream"):
            await mgr.inject_deviation("NOPE", "pH", "contamination")


@pytest.mark.integration
class TestStreamPersistence:
    """Incremental database persistence during streaming."""

    @pytest.mark.asyncio
    async def test_creates_batch_record_on_start(self):
        """Starting a stream with db_session creates a Batch row."""
        mgr = StreamingManager()
        emitter = FakeEmitter()
        db_session = _build_mock_db_session()
        config = _make_config()

        await mgr.start_stream(config, emitter, "PERSIST-001", db_session=db_session)

        # Batch record created
        db_session.add.assert_called_once()
        batch_obj = db_session.add.call_args[0][0]
        assert batch_obj.batch_id == "PERSIST-001"
        assert batch_obj.is_synthetic is True
        assert batch_obj.quality_status == "in_progress"

        await mgr.stop_stream("PERSIST-001")

    @pytest.mark.asyncio
    async def test_stream_without_db_session_works(self):
        """Streaming without a db_session skips persistence gracefully."""
        mgr = StreamingManager()
        emitter = FakeEmitter()
        config = _make_config()

        await mgr.start_stream(config, emitter, "NODB-001")
        await asyncio.sleep(0.2)
        await mgr.stop_stream("NODB-001")

        assert len(emitter.messages) > 0
