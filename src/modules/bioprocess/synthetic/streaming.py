"""Real-time streaming data generation for synthetic bioprocess data.

Pre-generates full batch trajectories via TimeSeriesGenerator, then emits
data points one at a time at the configured frequency through a WebSocket
manager protocol.  Supports multiple concurrent streaming sessions,
dynamic scenario injection mid-stream, and incremental database persistence.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Protocol, runtime_checkable

import numpy as np

from src.models.bioprocess import Batch, ProcessData
from src.modules.bioprocess.synthetic.exceptions import (
    GenerationError,
    PersistenceError,
    ValidationError,
)
from src.modules.bioprocess.synthetic.models import BatchConfig
from src.modules.bioprocess.synthetic.scenarios import ScenarioEngine
from src.modules.bioprocess.synthetic.timeseries import TimeSeriesGenerator

logger = logging.getLogger(__name__)

# How many data points to accumulate before flushing to the database.
_PERSIST_BATCH_SIZE = 50

# Unit mapping (mirrors persistence.py)
_PARAMETER_UNITS: dict[str, str] = {
    "pH": "pH",
    "DO": "%",
    "temperature": "°C",
    "glucose": "g/L",
    "lactate": "g/L",
    "VCD": "1e6 cells/mL",
    "titer": "g/L",
    "DCW": "g/L",
}


@runtime_checkable
class WebSocketEmitter(Protocol):
    """Protocol for WebSocket data emission so the manager can be mocked."""

    async def send_json(self, data: dict[str, Any]) -> None: ...


class _StreamSession:
    """Internal bookkeeping for a single active stream."""

    __slots__ = (
        "config",
        "batch_id",
        "emitter",
        "timeseries_data",
        "param_names",
        "timestamps",
        "n_points",
        "current_index",
        "cancel_event",
        "task",
        "start_time",
        "db_session",
    )

    def __init__(
        self,
        config: BatchConfig,
        batch_id: str,
        emitter: WebSocketEmitter,
        timeseries_data: dict[str, np.ndarray],
        db_session: Any,
    ) -> None:
        self.config = config
        self.batch_id = batch_id
        self.emitter = emitter
        self.timeseries_data = timeseries_data
        self.param_names: list[str] = [
            k for k in timeseries_data if k != "timestamps"
        ]
        self.timestamps: np.ndarray = timeseries_data["timestamps"]
        self.n_points: int = len(self.timestamps)
        self.current_index: int = 0
        self.cancel_event = asyncio.Event()
        self.task: asyncio.Task[None] | None = None
        self.start_time = datetime.now(timezone.utc)
        self.db_session = db_session


class StreamingManager:
    """Manages real-time streaming data generation sessions.

    Workflow:
    1. ``start_stream`` pre-generates the full trajectory, creates a DB
       batch record, then spawns an ``asyncio.Task`` that emits one data
       point per tick at the configured frequency.
    2. ``inject_deviation`` applies a scenario modification to the
       remaining un-emitted portion of the trajectory.
    3. ``stop_stream`` signals the background task to stop, waits for
       any buffered data to be flushed to the database, and cleans up.

    Multiple concurrent sessions are tracked by *batch_id*.
    """

    def __init__(self) -> None:
        self._sessions: dict[str, _StreamSession] = {}
        self._scenario_engine = ScenarioEngine()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def start_stream(
        self,
        config: BatchConfig,
        websocket_manager: WebSocketEmitter,
        batch_id: str,
        db_session: Any | None = None,
    ) -> None:
        """Start a new streaming session.

        Parameters
        ----------
        config:
            Batch generation configuration.  ``sampling_frequency_hz``
            controls the emission rate (1 Hz → 1 point/sec, 0.0167 Hz →
            1 point/min).
        websocket_manager:
            Object implementing :class:`WebSocketEmitter` protocol.
        batch_id:
            Unique identifier for this streaming session.
        db_session:
            Optional async SQLAlchemy session for incremental persistence.

        Raises
        ------
        ValidationError
            If *batch_id* is already streaming.
        GenerationError
            If trajectory pre-generation fails.
        """
        if batch_id in self._sessions:
            raise ValidationError(
                f"Stream already active for batch {batch_id}",
                field="batch_id",
            )

        # Resolve seed and pre-generate full trajectory
        seed = config.seed if config.seed is not None else int(
            np.random.default_rng().integers(0, 2**31),
        )
        rng = np.random.RandomState(seed)
        ts_gen = TimeSeriesGenerator(rng)

        try:
            timeseries_data = ts_gen.generate_batch_timeseries(
                duration_days=config.duration_days,
                sampling_frequency_hz=config.sampling_frequency_hz,
                product_type=config.product,
                quality_outcome=config.quality_outcome,
            )
        except Exception as exc:
            raise GenerationError(
                f"Failed to pre-generate trajectory: {exc}", seed=seed,
            ) from exc

        # Apply initial scenario if not "normal"
        if config.scenario and config.scenario != "normal":
            scenario_def = self._scenario_engine.get_scenario(config.scenario)
            timeseries_data = self._scenario_engine.apply_scenario(
                base_parameters=timeseries_data,
                scenario=scenario_def,
                duration_days=config.duration_days,
            )

        session = _StreamSession(
            config=config,
            batch_id=batch_id,
            emitter=websocket_manager,
            timeseries_data=timeseries_data,
            db_session=db_session,
        )

        # Create batch record in DB if session provided
        if db_session is not None:
            await self._create_batch_record(session, seed)

        self._sessions[batch_id] = session

        # Launch background emission task
        session.task = asyncio.create_task(
            self._emit_loop(session),
            name=f"stream-{batch_id}",
        )

        logger.info(
            "Started stream %s (freq=%.4f Hz, points=%d)",
            batch_id,
            config.sampling_frequency_hz,
            session.n_points,
        )

    async def stop_stream(self, batch_id: str) -> None:
        """Gracefully stop a streaming session.

        Signals the emission loop to stop, waits for it to flush any
        buffered data, then removes the session.

        Raises
        ------
        ValidationError
            If *batch_id* is not an active stream.
        """
        session = self._sessions.get(batch_id)
        if session is None:
            raise ValidationError(
                f"No active stream for batch {batch_id}",
                field="batch_id",
            )

        # Signal cancellation
        session.cancel_event.set()

        # Wait for the task to finish (it will flush remaining buffer)
        if session.task is not None:
            try:
                await asyncio.wait_for(session.task, timeout=30.0)
            except asyncio.TimeoutError:
                session.task.cancel()
                logger.warning("Stream %s timed out during shutdown", batch_id)
            except asyncio.CancelledError:
                pass

        del self._sessions[batch_id]
        logger.info("Stopped stream %s", batch_id)

    async def inject_deviation(
        self,
        batch_id: str,
        parameter: str,
        deviation_type: str,
    ) -> None:
        """Inject a scenario deviation into an active stream.

        Modifies the remaining un-emitted portion of the pre-generated
        trajectory for *parameter* using the named *deviation_type*
        scenario.

        Parameters
        ----------
        batch_id:
            Active stream to modify.
        parameter:
            Parameter name to apply deviation to (e.g. ``"pH"``).
        deviation_type:
            Scenario name whose modifications will be applied.

        Raises
        ------
        ValidationError
            If *batch_id* is not active or *parameter* is unknown.
        """
        session = self._sessions.get(batch_id)
        if session is None:
            raise ValidationError(
                f"No active stream for batch {batch_id}",
                field="batch_id",
            )

        if parameter not in session.param_names:
            raise ValidationError(
                f"Unknown parameter '{parameter}'",
                field="parameter",
            )

        scenario_def = self._scenario_engine.get_scenario(deviation_type)

        # Build a slice of the trajectory from current_index onward
        idx = session.current_index
        remaining_ts = session.timestamps[idx:]
        remaining_vals = session.timeseries_data[parameter][idx:].copy()

        # Build a mini-dict for apply_scenario
        mini_data: dict[str, np.ndarray] = {
            "timestamps": remaining_ts,
            parameter: remaining_vals,
        }
        modified = self._scenario_engine.apply_scenario(
            base_parameters=mini_data,
            scenario=scenario_def,
            duration_days=session.config.duration_days,
        )

        # Splice modified values back into the full trajectory
        session.timeseries_data[parameter][idx:] = modified[parameter]

        logger.info(
            "Injected '%s' deviation on '%s' for stream %s at index %d",
            deviation_type,
            parameter,
            batch_id,
            idx,
        )

    @property
    def active_streams(self) -> list[str]:
        """Return batch_ids of all active streaming sessions."""
        return list(self._sessions.keys())

    def get_stream_status(self, batch_id: str) -> dict[str, Any]:
        """Return status info for an active stream."""
        session = self._sessions.get(batch_id)
        if session is None:
            raise ValidationError(
                f"No active stream for batch {batch_id}",
                field="batch_id",
            )
        return {
            "batch_id": batch_id,
            "is_active": not session.cancel_event.is_set(),
            "current_index": session.current_index,
            "total_points": session.n_points,
            "current_day": float(session.timestamps[min(session.current_index, session.n_points - 1)]),
            "data_points_sent": session.current_index,
        }

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    async def _emit_loop(self, session: _StreamSession) -> None:
        """Background coroutine that emits data points at the configured rate."""
        interval = 1.0 / session.config.sampling_frequency_hz
        persist_buffer: list[dict[str, Any]] = []

        try:
            while session.current_index < session.n_points:
                if session.cancel_event.is_set():
                    break

                # Build the data point payload
                idx = session.current_index
                ts_day = float(session.timestamps[idx])
                point_time = session.start_time + timedelta(days=ts_day)

                payload: dict[str, Any] = {
                    "batch_id": session.batch_id,
                    "timestamp": point_time.isoformat(),
                    "day": ts_day,
                    "index": idx,
                    "parameters": {},
                }

                for param in session.param_names:
                    val = float(session.timeseries_data[param][idx])
                    payload["parameters"][param] = {
                        "value": val,
                        "unit": _PARAMETER_UNITS.get(param, ""),
                    }

                    # Buffer for DB persistence
                    if session.db_session is not None:
                        raw = f"{session.batch_id}:{param}:{point_time.isoformat()}:{val}"
                        checksum = hashlib.sha256(raw.encode()).hexdigest()
                        persist_buffer.append({
                            "time": point_time,
                            "batch_id": session.batch_id,
                            "parameter_name": param,
                            "parameter_value": val,
                            "unit": _PARAMETER_UNITS.get(param, ""),
                            "data_source": "synthetic_stream",
                            "checksum": checksum,
                        })

                # Emit via WebSocket
                try:
                    await session.emitter.send_json(payload)
                except Exception:
                    logger.warning(
                        "WebSocket send failed for stream %s at index %d",
                        session.batch_id,
                        idx,
                    )

                session.current_index += 1

                # Incremental persistence
                if (
                    session.db_session is not None
                    and len(persist_buffer) >= _PERSIST_BATCH_SIZE
                ):
                    await self._flush_buffer(session, persist_buffer)
                    persist_buffer.clear()

                # Wait for next tick (unless cancelled)
                try:
                    await asyncio.wait_for(
                        session.cancel_event.wait(),
                        timeout=interval,
                    )
                    # If we get here, cancel was set
                    break
                except asyncio.TimeoutError:
                    # Normal: timeout means "time to emit next point"
                    pass

        except Exception:
            logger.exception("Stream %s emission loop failed", session.batch_id)
        finally:
            # Flush any remaining buffered data
            if persist_buffer and session.db_session is not None:
                await self._flush_buffer(session, persist_buffer)
                persist_buffer.clear()

    async def _flush_buffer(
        self,
        session: _StreamSession,
        buffer: list[dict[str, Any]],
    ) -> None:
        """Persist a buffer of data points to the database."""
        if not buffer or session.db_session is None:
            return
        try:
            await session.db_session.execute(
                ProcessData.__table__.insert(),
                list(buffer),
            )
            await session.db_session.flush()
        except Exception as exc:
            logger.warning(
                "Failed to persist %d points for stream %s: %s",
                len(buffer),
                session.batch_id,
                exc,
            )

    async def _create_batch_record(
        self,
        session: _StreamSession,
        seed: int,
    ) -> None:
        """Create the Batch row in the database for a new stream."""
        try:
            end_date = session.start_time + timedelta(
                days=session.config.duration_days,
            )
            batch = Batch(
                batch_id=session.batch_id,
                product=session.config.product,
                start_date=session.start_time,
                end_date=end_date,
                facility=session.config.facility,
                bioreactor_id=f"{session.config.facility}-BR-SYN",
                scale_liters=session.config.scale_liters,
                quality_status="in_progress",
                is_synthetic=True,
                generation_seed=seed,
                generation_scenario=session.config.scenario,
                generation_timestamp=session.start_time,
            )
            session.db_session.add(batch)
            await session.db_session.flush()
        except Exception as exc:
            raise PersistenceError(
                f"Failed to create batch record: {exc}",
                batch_id=session.batch_id,
            ) from exc
