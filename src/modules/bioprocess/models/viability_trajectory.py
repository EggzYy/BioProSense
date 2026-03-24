"""ViabilityTrajectoryModel: LSTM-based viability trajectory forecasting.

Forecasts cell viability trajectory for the next 24-48 hours using a
PyTorch LSTM model loaded from MLflow Registry.  Includes alert logic
for early warning of viability decline below 80%.

Requirements: 4.1, 4.2, 4.3, 4.4, 4.5, 4.6, 4.7
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta
from typing import Any, Optional

import numpy as np
import torch
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.bioprocess import Batch, ProcessData
from src.schemas.predictive_models import InsufficientDataError

from .utils.model_utils import async_load_model

logger = logging.getLogger(__name__)

# Default MLflow model URI
_DEFAULT_MODEL_URI = "models:/ViabilityTrajectory/Production"

# Input parameters for the LSTM — Req 4.1
_INPUT_PARAMETERS = ["VCD", "glucose", "lactate", "viability"]
_NUM_FEATURES = len(_INPUT_PARAMETERS)

# Lookback window in hours — Req 4.1, 4.7
_LOOKBACK_HOURS = 24

# Viability range — Req 4.3
_VIABILITY_MIN = 0.0
_VIABILITY_MAX = 100.0

# Alert threshold — Req 4.4
_ALERT_THRESHOLD = 80.0

# Viability is the 4th feature (index 3)
_VIABILITY_INDEX = 3

# DB retry config (same as FeatureEngineer)
_DB_RETRY_DELAYS = [1.0, 2.0, 4.0]


class ViabilityTrajectoryModel:
    """Forecasts viability trajectory using a PyTorch LSTM model.

    The model is loaded from MLflow Registry on first use and cached
    in memory.  A stored scaler artifact is loaded alongside the model
    for input normalisation and output denormalisation.

    Args:
        model_uri: MLflow model URI.  Defaults to
            ``models:/ViabilityTrajectory/Production``.
        db_session: Async SQLAlchemy session for querying historical data.
    """

    def __init__(
        self,
        db_session: AsyncSession,
        model_uri: str = _DEFAULT_MODEL_URI,
    ) -> None:
        self._model_uri = model_uri
        self._db = db_session
        self._model: Any | None = None
        self._scaler: Any | None = None
        self._model_version: str = "0.0.0"


    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def forecast(
        self,
        batch_id: str,
        current_day: int,
        forecast_hours: int = 48,
    ) -> dict[str, Any]:
        """Forecast viability trajectory for the next *forecast_hours* hours.

        Args:
            batch_id: Batch identifier.
            current_day: Current culture day (1-14).
            forecast_hours: Number of hours to forecast (1-48).

        Returns:
            Dict with keys ``forecast``, ``alert_triggered``,
            ``alert_time``, ``model_version``, and
            ``forecast_horizon_hours``.

        Raises:
            InsufficientDataError: If fewer than 24 hours of historical
                data exist for any required parameter.
        """
        await self._ensure_model()

        # --- Query historical data (Req 4.1) ---
        batch = await self._query_batch(batch_id)
        start_time = batch.start_date
        current_time = start_time + timedelta(days=current_day)
        lookback_time = current_time - timedelta(hours=_LOOKBACK_HOURS)

        historical = await self._query_historical_data(
            batch_id, lookback_time, current_time,
        )

        # --- Resample to hourly intervals ---
        hourly_array = self._resample_to_hourly(
            historical, lookback_time, current_time,
        )

        # --- Normalise input (Req 4.6) ---
        normalised = self._normalise(hourly_array)

        # --- LSTM inference with sliding window (Req 4.1) ---
        forecast_normalised = self._generate_forecast(normalised, forecast_hours)

        # --- Denormalise outputs (Req 4.6) ---
        forecast_denorm = self._denormalise(forecast_normalised)

        # --- Extract viability and clip to [0, 100] (Req 4.3) ---
        viability_values = np.clip(
            forecast_denorm[:, _VIABILITY_INDEX], _VIABILITY_MIN, _VIABILITY_MAX,
        )

        # --- Build forecast list (Req 4.2) ---
        forecast_list: list[dict[str, Any]] = []
        for hour_idx in range(forecast_hours):
            forecast_list.append({
                "hour": hour_idx + 1,
                "timestamp": (
                    current_time + timedelta(hours=hour_idx + 1)
                ).isoformat(),
                "viability_pct": float(viability_values[hour_idx]),
            })

        # --- Alert logic (Req 4.4, 4.5) ---
        alert_triggered = False
        alert_time: Optional[str] = None

        for entry in forecast_list:
            if entry["viability_pct"] < _ALERT_THRESHOLD:
                alert_triggered = True
                alert_time = entry["timestamp"]
                break

        return {
            "forecast": forecast_list,
            "alert_triggered": alert_triggered,
            "alert_time": alert_time,
            "model_version": self._model_version,
            "forecast_horizon_hours": forecast_hours,
        }

    # ------------------------------------------------------------------
    # Model loading
    # ------------------------------------------------------------------

    async def _ensure_model(self) -> None:
        """Load LSTM model and scaler on first call; cache thereafter."""
        if self._model is not None:
            return

        loaded = await async_load_model(self._model_uri)

        # The MLflow artifact may wrap the PyTorch model.  Try to
        # extract the raw torch module and scaler.
        self._model = self._unwrap_torch_model(loaded)
        self._scaler = self._extract_scaler(loaded)

        metadata = getattr(loaded, "metadata", None)
        self._model_version = (
            getattr(metadata, "model_version", None) if metadata else None
        ) or "0.0.0"

        # Ensure model is in eval mode for inference
        if hasattr(self._model, "eval"):
            self._model.eval()

    @staticmethod
    def _unwrap_torch_model(loaded: Any) -> Any:
        """Extract the raw PyTorch module from an MLflow wrapper."""
        # MLflow pyfunc wrapper
        impl = getattr(loaded, "_model_impl", None)
        if impl is not None:
            for attr in ("pytorch_model", "model", "torch_model"):
                inner = getattr(impl, attr, None)
                if inner is not None:
                    return inner

        # Already a torch module
        if isinstance(loaded, torch.nn.Module):
            return loaded

        return loaded

    @staticmethod
    def _extract_scaler(loaded: Any) -> Any | None:
        """Try to extract the scaler artifact from the MLflow model."""
        # Check common locations where the scaler might be stored
        impl = getattr(loaded, "_model_impl", None)
        if impl is not None:
            scaler = getattr(impl, "scaler", None)
            if scaler is not None:
                return scaler

        scaler = getattr(loaded, "scaler", None)
        if scaler is not None:
            return scaler

        # Check metadata/artifacts
        metadata = getattr(loaded, "metadata", None)
        if metadata is not None:
            scaler = getattr(metadata, "scaler", None)
            if scaler is not None:
                return scaler

        return None


    # ------------------------------------------------------------------
    # Normalisation / Denormalisation (Req 4.6)
    # ------------------------------------------------------------------

    def _normalise(self, data: np.ndarray) -> np.ndarray:
        """Normalise input array using the stored scaler.

        Args:
            data: Array of shape ``(sequence_length, num_features)``.

        Returns:
            Normalised array of the same shape.
        """
        if self._scaler is not None and hasattr(self._scaler, "transform"):
            return self._scaler.transform(data)

        # Fallback: simple min-max normalisation per column
        mins = data.min(axis=0)
        maxs = data.max(axis=0)
        ranges = maxs - mins
        ranges[ranges == 0] = 1.0  # avoid division by zero
        return (data - mins) / ranges

    def _denormalise(self, data: np.ndarray) -> np.ndarray:
        """Denormalise predictions using the stored scaler.

        Args:
            data: Array of shape ``(forecast_hours, num_features)``.

        Returns:
            Denormalised array of the same shape.
        """
        if self._scaler is not None and hasattr(self._scaler, "inverse_transform"):
            return self._scaler.inverse_transform(data)

        # Fallback: return as-is (already in original scale)
        return data

    # ------------------------------------------------------------------
    # LSTM inference
    # ------------------------------------------------------------------

    def _generate_forecast(
        self,
        normalised_input: np.ndarray,
        forecast_hours: int,
    ) -> np.ndarray:
        """Generate hourly predictions using sliding window LSTM inference.

        Args:
            normalised_input: Array of shape ``(lookback, num_features)``.
            forecast_hours: Number of hours to forecast.

        Returns:
            Array of shape ``(forecast_hours, num_features)`` with
            normalised predictions.
        """
        # Shape: (1, sequence_length, num_features)
        sequence = torch.tensor(
            normalised_input, dtype=torch.float32,
        ).unsqueeze(0)

        predictions: list[np.ndarray] = []

        with torch.no_grad():
            for _ in range(forecast_hours):
                output = self._model_forward(sequence)

                # output should be shape (1, 1, num_features) or (1, num_features)
                if output.dim() == 3:
                    pred = output[:, -1:, :]  # last time step
                else:
                    pred = output.unsqueeze(1)

                predictions.append(pred.squeeze(0).squeeze(0).cpu().numpy())

                # Sliding window: drop oldest, append prediction
                sequence = torch.cat(
                    [sequence[:, 1:, :], pred], dim=1,
                )

        return np.array(predictions)

    def _model_forward(self, sequence: torch.Tensor) -> torch.Tensor:
        """Run a forward pass through the model.

        Handles both raw ``torch.nn.Module`` and MLflow pyfunc wrappers.
        """
        model = self._model

        # Raw PyTorch module
        if isinstance(model, torch.nn.Module):
            return model(sequence)

        # MLflow pyfunc — convert to DataFrame / numpy for predict()
        try:
            import pandas as pd

            np_input = sequence.squeeze(0).numpy()
            df = pd.DataFrame(np_input)
            result = model.predict(df)
            return torch.tensor(np.array(result), dtype=torch.float32)
        except Exception:
            # Last resort: try calling directly
            return model(sequence)

    # ------------------------------------------------------------------
    # Data querying
    # ------------------------------------------------------------------

    async def _query_with_retry(self, coro_factory: Any) -> Any:
        """Execute an async DB operation with exponential backoff."""
        last_exc: Exception | None = None
        delays = _DB_RETRY_DELAYS
        max_attempts = len(delays) + 1

        for attempt in range(1, max_attempts + 1):
            try:
                return await coro_factory()
            except Exception as exc:
                last_exc = exc
                if attempt < max_attempts:
                    delay = delays[attempt - 1]
                    logger.warning(
                        "DB query failed (attempt %d/%d), retrying in %.1fs: %s",
                        attempt, max_attempts, delay, exc,
                    )
                    await asyncio.sleep(delay)
                else:
                    logger.error(
                        "DB query failed after %d attempts: %s",
                        max_attempts, exc,
                    )

        raise Exception(
            f"Database unavailable after {max_attempts} attempts: {last_exc}"
        )

    async def _query_batch(self, batch_id: str) -> Batch:
        """Fetch the Batch record for *batch_id*."""
        result = await self._query_with_retry(
            lambda: self._db.execute(
                select(Batch).where(Batch.batch_id == batch_id)
            )
        )
        batch = result.scalars().first()
        if batch is None:
            raise ValueError(f"Batch '{batch_id}' not found")
        return batch

    async def _query_historical_data(
        self,
        batch_id: str,
        lookback_time: datetime,
        current_time: datetime,
    ) -> dict[str, list[tuple[datetime, float]]]:
        """Query last 24h of VCD, glucose, lactate, viability data.

        Returns:
            Dict mapping parameter name to sorted list of
            ``(timestamp, value)`` tuples.

        Raises:
            InsufficientDataError: If fewer than 24 data points for any
                parameter (Req 4.7).
        """
        raw: dict[str, list[tuple[datetime, float]]] = {}

        for param in _INPUT_PARAMETERS:
            stmt = (
                select(ProcessData.time, ProcessData.parameter_value)
                .where(
                    ProcessData.batch_id == batch_id,
                    ProcessData.parameter_name == param,
                    ProcessData.time >= lookback_time,
                    ProcessData.time <= current_time,
                )
                .order_by(ProcessData.time)
            )
            result = await self._query_with_retry(
                lambda s=stmt: self._db.execute(s)
            )
            rows = result.all()

            if len(rows) < _LOOKBACK_HOURS:
                raise InsufficientDataError(
                    parameter=param,
                    required=_LOOKBACK_HOURS,
                    available=len(rows),
                )

            raw[param] = [(r[0], float(r[1])) for r in rows]

        return raw

    # ------------------------------------------------------------------
    # Resampling
    # ------------------------------------------------------------------

    @staticmethod
    def _resample_to_hourly(
        historical: dict[str, list[tuple[datetime, float]]],
        lookback_time: datetime,
        current_time: datetime,
    ) -> np.ndarray:
        """Resample irregular time-series to hourly intervals.

        Uses linear interpolation to fill hourly slots.  Returns an
        array of shape ``(lookback_hours, num_features)``.
        """
        hourly_timestamps = [
            lookback_time + timedelta(hours=h)
            for h in range(_LOOKBACK_HOURS)
        ]

        result = np.zeros((_LOOKBACK_HOURS, _NUM_FEATURES), dtype=np.float64)

        for feat_idx, param in enumerate(_INPUT_PARAMETERS):
            series = historical[param]
            times = np.array([t.timestamp() for t, _ in series])
            values = np.array([v for _, v in series])

            for hour_idx, target_ts in enumerate(hourly_timestamps):
                target_epoch = target_ts.timestamp()
                # Use numpy interpolation
                result[hour_idx, feat_idx] = float(
                    np.interp(target_epoch, times, values)
                )

        return result
