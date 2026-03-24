"""Database persistence for synthetic batch data.

Handles atomic writes of batch records and bulk time-series inserts,
with full rollback on failure to maintain database consistency.
Includes caching for batch metadata to reduce repeated DB lookups.
"""

from __future__ import annotations

import hashlib
import logging
from datetime import datetime, timedelta, timezone
from typing import Optional

import numpy as np
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.bioprocess import Batch, ProcessData
from src.modules.bioprocess.synthetic.exceptions import PersistenceError
from src.modules.bioprocess.synthetic.models import BatchConfig

logger = logging.getLogger(__name__)

# Maximum rows per bulk INSERT to keep memory and transaction size reasonable.
_BULK_INSERT_CHUNK_SIZE = 10_000

# Unit mapping for each parameter stored in process_data
_PARAMETER_UNITS: dict[str, str] = {
    "pH": "pH",
    "DO": "%",
    "temperature": "°C",
    "glucose": "g/L",
    "lactate": "g/L",
    "VCD": "1e6 cells/mL",
    "titer": "g/L",
    "DCW": "g/L",
    "viability": "%",
}


# ---------------------------------------------------------------------------
# In-memory cache for batch metadata (avoids repeated DB lookups)
# ---------------------------------------------------------------------------

class _BatchMetadataCache:
    """Simple in-memory LRU cache for synthetic batch metadata."""

    def __init__(self, maxsize: int = 256) -> None:
        self._cache: dict[str, dict] = {}
        self._maxsize = maxsize

    def get(self, batch_id: str) -> dict | None:
        return self._cache.get(batch_id)

    def put(self, batch_id: str, metadata: dict) -> None:
        if len(self._cache) >= self._maxsize:
            # Evict oldest entry
            oldest = next(iter(self._cache))
            del self._cache[oldest]
        self._cache[batch_id] = metadata

    def invalidate(self, batch_id: str) -> None:
        self._cache.pop(batch_id, None)

    def clear(self) -> None:
        self._cache.clear()


# Module-level singleton
batch_metadata_cache = _BatchMetadataCache()


class DatabasePersister:
    """Persists synthetic batch records and time-series data atomically."""

    def __init__(self, db_session: AsyncSession) -> None:
        self.db = db_session

    @staticmethod
    def _build_rows_for_parameter(
        batch_id: str,
        param_name: str,
        values: np.ndarray,
        timestamps_days: np.ndarray,
        start_date: datetime,
        unit: str | None,
    ) -> list[dict]:
        """Build insert dicts for one parameter using vectorised ops.

        Checksums are computed from a pre-built byte string per row using
        a single ``hashlib.sha256`` call each, but the expensive
        ``timedelta`` construction is done via a pre-computed seconds
        array instead of per-element Python arithmetic.
        """
        # Pre-compute all datetime offsets at once (seconds from start)
        offsets_seconds = (timestamps_days * 86_400.0).astype(np.float64)
        float_values = values.astype(np.float64)

        rows: list[dict] = []
        for i in range(len(values)):
            # Skip NaN values (e.g. sensor dropout scenarios)
            if np.isnan(float_values[i]):
                continue
            ts = start_date + timedelta(seconds=float(offsets_seconds[i]))
            # Lightweight checksum: use repr of float instead of isoformat
            raw = f"{batch_id}:{param_name}:{offsets_seconds[i]:.6f}:{float_values[i]}"
            checksum = hashlib.sha256(raw.encode()).hexdigest()
            rows.append(
                {
                    "time": ts,
                    "batch_id": batch_id,
                    "parameter_name": param_name,
                    "parameter_value": float(float_values[i]),
                    "unit": unit,
                    "data_source": "synthetic",
                    "checksum": checksum,
                }
            )
        return rows

    async def persist_batch(
        self,
        batch_id: str,
        config: BatchConfig,
        timeseries_data: dict[str, np.ndarray],
        timestamps: np.ndarray,
        seed: int,
    ) -> int:
        """Persist a synthetic batch and its time-series data atomically.

        All database writes happen inside a single SAVEPOINT so that a
        failure rolls back only this batch without affecting the outer
        session transaction.

        Parameters
        ----------
        batch_id:
            Unique identifier for the batch.
        config:
            Generation configuration used to produce this batch.
        timeseries_data:
            Dict mapping parameter name → value array.  The special key
            ``"timestamps"`` is ignored (use *timestamps* arg instead).
        timestamps:
            Array of fractional-day timestamps aligned with value arrays.
        seed:
            Random seed that was used for generation.

        Returns
        -------
        Number of process_data rows inserted.

        Raises
        ------
        PersistenceError
            On any database failure (the SAVEPOINT is rolled back).
        """
        now = datetime.now(timezone.utc)
        try:
            async with self.db.begin_nested():
                # 1. Create batch record
                start_date = now
                end_date = start_date + timedelta(
                    seconds=float(config.duration_days) * 86_400,
                )

                batch = Batch(
                    batch_id=batch_id,
                    product=config.product,
                    start_date=start_date,
                    end_date=end_date,
                    facility=config.facility,
                    bioreactor_id=f"{config.facility}-BR-SYN",
                    scale_liters=config.scale_liters,
                    quality_status="completed",
                    is_synthetic=True,
                    generation_seed=seed,
                    generation_scenario=config.scenario,
                    generation_timestamp=now,
                )
                self.db.add(batch)
                await self.db.flush()

                # 2. Bulk-insert time-series rows per parameter
                param_names = [k for k in timeseries_data if k != "timestamps"]
                record_count = 0

                for param_name in param_names:
                    rows = self._build_rows_for_parameter(
                        batch_id=batch_id,
                        param_name=param_name,
                        values=timeseries_data[param_name],
                        timestamps_days=timestamps,
                        start_date=start_date,
                        unit=_PARAMETER_UNITS.get(param_name),
                    )
                    # Insert in chunks
                    for offset in range(0, len(rows), _BULK_INSERT_CHUNK_SIZE):
                        chunk = rows[offset : offset + _BULK_INSERT_CHUNK_SIZE]
                        await self.db.execute(
                            ProcessData.__table__.insert(), chunk,
                        )
                        record_count += len(chunk)

                logger.info(
                    "Persisted synthetic batch %s: %d process_data rows",
                    batch_id,
                    record_count,
                )

                # Cache batch metadata for fast subsequent lookups
                batch_metadata_cache.put(batch_id, {
                    "batch_id": batch_id,
                    "product": config.product,
                    "facility": config.facility,
                    "scenario": config.scenario,
                    "seed": seed,
                    "record_count": record_count,
                    "is_synthetic": True,
                })

                return record_count

        except PersistenceError:
            raise
        except Exception as exc:
            logger.exception("Failed to persist synthetic batch %s", batch_id)
            raise PersistenceError(
                f"Database write failed: {exc}", batch_id=batch_id,
            ) from exc

    async def cleanup_synthetic_data(
        self,
        batch_ids: Optional[list[str]] = None,
    ) -> int:
        """Remove synthetic batches and their process data.

        Parameters
        ----------
        batch_ids:
            Specific synthetic batch IDs to delete.  If ``None``, **all**
            synthetic batches are removed.

        Returns
        -------
        Number of batch records deleted.

        Raises
        ------
        PersistenceError
            On any database failure.
        """
        try:
            async with self.db.begin_nested():
                # Determine which batch IDs to delete
                if batch_ids is not None:
                    # Verify all requested IDs are actually synthetic
                    result = await self.db.execute(
                        select(Batch.batch_id).where(
                            Batch.batch_id.in_(batch_ids),
                            Batch.is_synthetic.is_(True),
                        )
                    )
                    ids_to_delete = [row[0] for row in result.all()]
                else:
                    result = await self.db.execute(
                        select(Batch.batch_id).where(Batch.is_synthetic.is_(True))
                    )
                    ids_to_delete = [row[0] for row in result.all()]

                if not ids_to_delete:
                    return 0

                # Delete process_data first (FK dependency)
                await self.db.execute(
                    delete(ProcessData).where(
                        ProcessData.batch_id.in_(ids_to_delete),
                    )
                )

                # Delete batch records
                result = await self.db.execute(
                    delete(Batch).where(
                        Batch.batch_id.in_(ids_to_delete),
                        Batch.is_synthetic.is_(True),  # safety guard
                    )
                )
                deleted = result.rowcount  # type: ignore[union-attr]

                logger.info("Cleaned up %d synthetic batches", deleted)

                # Invalidate cached metadata for deleted batches
                for bid in ids_to_delete:
                    batch_metadata_cache.invalidate(bid)

                return deleted

        except PersistenceError:
            raise
        except Exception as exc:
            logger.exception("Failed to clean up synthetic data")
            raise PersistenceError(
                f"Cleanup failed: {exc}",
            ) from exc
