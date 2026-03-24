"""Feature engineering: transforms raw process_data time-series into ML-ready features.

Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 1.8, 7.1, 7.2, 9.2
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
import re
from datetime import datetime, timedelta, timezone
from typing import Optional

import numpy as np
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.bioprocess import Batch, ProcessData
from src.schemas.predictive_models import FeatureVector, InsufficientDataError

from .utils.feature_utils import (
    auc_trapezoidal,
    coefficient_of_variation,
    delta,
    rolling_statistics,
    slope,
)

logger = logging.getLogger(__name__)

BATCH_ID_RE = re.compile(r"^[A-Z][A-Z0-9_-]{2,}(-[A-Za-z0-9_]+)+$")

DEFAULT_PARAMETERS = [
    "pH", "DO", "temperature", "glucose", "lactate", "VCD", "titer", "viability",
]

# 7 feature types per parameter per day
STAT_NAMES = ("mean", "std", "slope", "auc", "cv", "range", "delta")

_CACHE_TTL = 3600  # 1 hour

# DB retry config (Req 9.2)
_DB_RETRY_DELAYS = [1.0, 2.0, 4.0]


class DatabaseUnavailableError(Exception):
    """Raised when TimescaleDB is unreachable after all retries (maps to HTTP 503)."""


class FeatureEngineer:
    """Transforms raw process_data time-series into ML-ready tabular features.

    Constructor takes an ``AsyncSession`` and an optional Redis cache client.
    """

    def __init__(self, db_session: AsyncSession, cache: Optional[object] = None):
        self._db = db_session
        self._cache = cache  # redis.asyncio.Redis or compatible

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def engineer_features(
        self,
        batch_id: str,
        up_to_day: int,
        parameters: Optional[list[str]] = None,
    ) -> FeatureVector:
        """Compute engineered features for *batch_id* up to *up_to_day*.

        Args:
            batch_id: Batch identifier (must match ``[A-Z]{3}-\\d{4}-\\d{3}``).
            up_to_day: Last culture day to include (1-14).
            parameters: Parameter names to include (defaults to all 8 critical params).

        Returns:
            ``FeatureVector`` with ``len(parameters) × 7 × up_to_day`` features.

        Raises:
            ValueError: If *batch_id* or *up_to_day* fail validation.
            InsufficientDataError: If fewer than 10 data points for any parameter.
            DatabaseUnavailableError: If TimescaleDB is unreachable after retries.
        """
        # --- Input validation (Req 7.1, 7.2) ---
        self._validate_inputs(batch_id, up_to_day)

        params = parameters or DEFAULT_PARAMETERS

        # --- Cache check (Req 1.4, 1.5) ---
        cache_key = f"features:{batch_id}:{up_to_day}"
        cached = await self._cache_get(cache_key)
        if cached is not None:
            return cached

        # --- Query raw data with retry (Req 9.2) ---
        batch = await self._query_batch(batch_id)
        raw_data = await self._query_process_data(batch, up_to_day, params)

        # --- Compute features (Req 1.1, 1.2) ---
        features = self._compute_features(raw_data, batch.start_date, up_to_day, params)

        # --- Validate finiteness (Req 1.3) ---
        self._validate_finite(features)

        # --- Build FeatureVector ---
        fv = FeatureVector(
            batch_id=batch_id,
            prediction_day=up_to_day,
            features=features,
            feature_names=list(features.keys()),
            timestamp=datetime.now(timezone.utc),
        )

        # --- Cache result (Req 1.4) ---
        await self._cache_set(cache_key, fv)

        return fv

    # ------------------------------------------------------------------
    # Validation helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _validate_inputs(batch_id: str, up_to_day: int) -> None:
        if not BATCH_ID_RE.match(batch_id):
            raise ValueError(
                f"Invalid batch_id '{batch_id}'. "
                "Expected format: uppercase start with dash-separated segments "
                "(e.g. 'BIO-2024-001' or 'SYN-FAC-001-20260315-12345')"
            )
        if not isinstance(up_to_day, int) or not (1 <= up_to_day <= 14):
            raise ValueError(
                f"up_to_day must be an integer in [1, 14], got {up_to_day!r}"
            )

    @staticmethod
    def _validate_finite(features: dict[str, float]) -> None:
        for name, value in features.items():
            if not math.isfinite(value):
                raise ValueError(f"Feature '{name}' has non-finite value: {value}")

    # ------------------------------------------------------------------
    # Database helpers (with retry — Req 9.2)
    # ------------------------------------------------------------------

    async def _query_with_retry(self, coro_factory):
        """Execute an async DB operation with exponential backoff.

        *coro_factory* is a zero-arg callable that returns a new awaitable
        each time (we cannot re-await the same coroutine on retry).
        """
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
                    logger.error("DB query failed after %d attempts: %s", max_attempts, exc)

        raise DatabaseUnavailableError(
            f"TimescaleDB unavailable after {max_attempts} attempts: {last_exc}"
        )

    async def _query_batch(self, batch_id: str) -> Batch:
        result = await self._query_with_retry(
            lambda: self._db.execute(
                select(Batch).where(Batch.batch_id == batch_id)
            )
        )
        batch = result.scalars().first()
        if batch is None:
            raise ValueError(f"Batch '{batch_id}' not found")
        return batch

    async def _query_process_data(
        self,
        batch: Batch,
        up_to_day: int,
        params: list[str],
    ) -> dict[str, list[tuple[datetime, float]]]:
        """Return ``{param: [(time, value), ...]}`` sorted by time."""
        start_time = batch.start_date
        end_time = start_time + timedelta(days=up_to_day)

        raw: dict[str, list[tuple[datetime, float]]] = {}
        for param in params:
            stmt = (
                select(ProcessData.time, ProcessData.parameter_value)
                .where(
                    ProcessData.batch_id == batch.batch_id,
                    ProcessData.parameter_name == param,
                    ProcessData.time >= start_time,
                    ProcessData.time <= end_time,
                )
                .order_by(ProcessData.time)
            )
            result = await self._query_with_retry(lambda s=stmt: self._db.execute(s))
            rows = result.all()

            if len(rows) < 10:
                raise InsufficientDataError(
                    parameter=param, required=10, available=len(rows),
                )

            raw[param] = [(r[0], float(r[1])) for r in rows]

        return raw

    # ------------------------------------------------------------------
    # Feature computation (Req 1.1, 1.2, 1.6)
    # ------------------------------------------------------------------

    @staticmethod
    def _compute_features(
        raw_data: dict[str, list[tuple[datetime, float]]],
        start_date: datetime,
        up_to_day: int,
        params: list[str],
    ) -> dict[str, float]:
        features: dict[str, float] = {}

        for day in range(1, up_to_day + 1):
            day_start = start_date + timedelta(days=day - 1)
            day_end = start_date + timedelta(days=day)

            for param in params:
                series = raw_data[param]

                # Filter data points for current day
                day_values = [v for t, v in series if day_start <= t < day_end]

                # Forward-fill if no data for this day (Req 1.6)
                if not day_values:
                    last_val = FeatureEngineer._forward_fill(series, day_start)
                    day_values = [last_val]

                # Rolling statistics (mean, std, min, max, range)
                stats = rolling_statistics(day_values)
                features[f"{param}_mean_day{day}"] = stats["mean"]
                features[f"{param}_std_day{day}"] = stats["std"]
                features[f"{param}_range_day{day}"] = stats["range"]

                # CV
                features[f"{param}_cv_day{day}"] = coefficient_of_variation(day_values)

                # Slope over days 0 → current day
                cumulative = [(t, v) for t, v in series if t <= day_end]
                times_arr = np.array([t.timestamp() for t, _ in cumulative])
                vals_arr = np.array([v for _, v in cumulative])
                features[f"{param}_slope_day{day}"] = slope(times_arr, vals_arr)

                # AUC (trapezoidal) over days 0 → current day
                features[f"{param}_auc_day{day}"] = auc_trapezoidal(times_arr, vals_arr)

                # Delta from previous day (Req 1.1)
                if day > 1:
                    prev_mean = features[f"{param}_mean_day{day - 1}"]
                    features[f"{param}_delta_day{day}"] = delta(stats["mean"], prev_mean)
                else:
                    features[f"{param}_delta_day{day}"] = 0.0

        return features

    @staticmethod
    def _forward_fill(
        series: list[tuple[datetime, float]], before: datetime,
    ) -> float:
        """Return the most recent value strictly before *before*."""
        last = None
        for t, v in series:
            if t < before:
                last = v
            else:
                break
        if last is None:
            # Fallback: use the first available value
            return series[0][1] if series else 0.0
        return last

    # ------------------------------------------------------------------
    # Cache helpers (Req 1.4, 1.5, 1.8)
    # ------------------------------------------------------------------

    async def _cache_get(self, key: str) -> FeatureVector | None:
        if self._cache is None:
            return None
        try:
            raw = await self._cache.get(key)
            if raw is None:
                return None
            data = json.loads(raw)
            return FeatureVector(**data)
        except Exception:
            logger.debug("Cache miss or deserialization error for key %s", key)
            return None

    async def _cache_set(self, key: str, fv: FeatureVector) -> None:
        if self._cache is None:
            return
        try:
            payload = fv.model_dump_json()
            await self._cache.set(key, payload, ex=_CACHE_TTL)
        except Exception:
            logger.warning("Failed to cache feature vector for key %s", key)
