"""LIMS REST API client for analytical data integration.

Connects to LabWare / Thermo Fisher LIMS to pull HPLC, mass-spec,
and flow-cytometry results.  Results are mapped to the standard
``parameter_name`` vocabulary and written to TimescaleDB via the
Kafka producer (or directly).

Supports hourly scheduled sync with configurable retry on HTTP 5xx.
"""

import asyncio
import logging
from datetime import datetime, timedelta, timezone

import httpx

from src.core.audit import compute_sha256
from src.core.config import get_settings
from src.core.database import async_session_factory
from src.models.bioprocess import ProcessData
from src.schemas.bioprocess import (
    LIMS_PARAMETER_MAP,
    DataSource,
    LIMSResult,
    SensorReading,
)

logger = logging.getLogger(__name__)


class LIMSClient:
    """Async REST client for LIMS analytical data.

    Usage::

        client = LIMSClient()
        results = await client.fetch_results(batch_id="BATCH-001")
        await client.sync_to_db(results)
    """

    def __init__(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
    ) -> None:
        settings = get_settings()
        self._base_url = (base_url or settings.lims_base_url).rstrip("/")
        self._api_key = api_key or settings.lims_api_key
        self._timeout = settings.lims_request_timeout_seconds
        self._max_retries = settings.lims_max_retries

    def _headers(self) -> dict[str, str]:
        headers: dict[str, str] = {"Accept": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        return headers

    async def fetch_results(
        self,
        batch_id: str,
        since: datetime | None = None,
    ) -> list[LIMSResult]:
        """Fetch analytical results for a batch from the LIMS API.

        Retries up to ``max_retries`` times on HTTP 5xx responses.
        """
        params: dict[str, str] = {"batch_id": batch_id}
        if since is not None:
            params["since"] = since.isoformat()

        url = f"{self._base_url}/results"
        last_exc: Exception | None = None

        for attempt in range(1, self._max_retries + 1):
            try:
                async with httpx.AsyncClient(timeout=self._timeout) as client:
                    response = await client.get(url, params=params, headers=self._headers())

                if response.status_code >= 500:
                    logger.warning(
                        "LIMS returned %d on attempt %d/%d",
                        response.status_code,
                        attempt,
                        self._max_retries,
                    )
                    last_exc = httpx.HTTPStatusError(
                        f"LIMS HTTP {response.status_code}",
                        request=response.request,
                        response=response,
                    )
                    await asyncio.sleep(2 ** attempt)
                    continue

                response.raise_for_status()
                raw_results = response.json()

                results: list[LIMSResult] = []
                for item in raw_results:
                    mapped_name = LIMS_PARAMETER_MAP.get(
                        item.get("result_code", ""),
                        item.get("parameter_name", "unknown"),
                    )
                    results.append(
                        LIMSResult(
                            sample_id=item["sample_id"],
                            batch_id=item.get("batch_id", batch_id),
                            result_type=item.get("result_type", "hplc"),
                            parameter_name=mapped_name,
                            parameter_value=float(item["value"]),
                            unit=item.get("unit", ""),
                            analysis_timestamp=item["analysis_timestamp"],
                            instrument_id=item.get("instrument_id"),
                        )
                    )
                return results

            except httpx.HTTPStatusError:
                raise
            except httpx.RequestError as exc:
                logger.warning("LIMS request error on attempt %d: %s", attempt, exc)
                last_exc = exc
                await asyncio.sleep(2 ** attempt)

        logger.error("LIMS fetch failed after %d retries", self._max_retries)
        if last_exc is not None:
            raise last_exc
        return []

    @staticmethod
    def to_sensor_readings(results: list[LIMSResult]) -> list[SensorReading]:
        """Convert LIMS results to SensorReading objects for unified processing."""
        readings: list[SensorReading] = []
        for r in results:
            readings.append(
                SensorReading(
                    timestamp=r.analysis_timestamp,
                    batch_id=r.batch_id,
                    parameter_name=r.parameter_name,
                    parameter_value=r.parameter_value,
                    unit=r.unit,
                    data_source=DataSource.LIMS,
                )
            )
        return readings

    async def sync_to_db(self, results: list[LIMSResult]) -> int:
        """Write LIMS results directly to the process_data table.

        Returns the number of rows written.
        """
        if not results:
            return 0

        rows: list[ProcessData] = []
        for r in results:
            checksum_input = (
                f"{r.analysis_timestamp.isoformat()}|{r.batch_id}"
                f"|{r.parameter_name}|{r.parameter_value}"
            )
            rows.append(
                ProcessData(
                    time=r.analysis_timestamp,
                    batch_id=r.batch_id,
                    parameter_name=r.parameter_name,
                    parameter_value=r.parameter_value,
                    unit=r.unit,
                    data_source=DataSource.LIMS.value,
                    checksum=compute_sha256(checksum_input.encode("utf-8")),
                )
            )

        async with async_session_factory() as session:
            try:
                session.add_all(rows)
                await session.commit()
                logger.info("Synced %d LIMS results to process_data", len(rows))
            except Exception:
                await session.rollback()
                logger.exception("Failed to sync LIMS results")
                raise

        return len(rows)

    async def run_scheduled_sync(
        self,
        batch_ids: list[str],
        interval_seconds: int | None = None,
    ) -> None:
        """Continuously sync LIMS data at the configured interval.

        Runs until the task is cancelled.
        """
        settings = get_settings()
        interval = interval_seconds or settings.lims_sync_interval_seconds

        logger.info("LIMS scheduled sync started (interval=%ds)", interval)
        while True:
            since = datetime.now(timezone.utc) - timedelta(seconds=interval)
            for bid in batch_ids:
                try:
                    results = await self.fetch_results(batch_id=bid, since=since)
                    await self.sync_to_db(results)
                except Exception:
                    logger.exception("LIMS sync failed for batch %s", bid)
            await asyncio.sleep(interval)
