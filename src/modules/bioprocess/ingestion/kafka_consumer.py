"""Kafka consumer that persists validated sensor data to TimescaleDB.

Reads from ``bioprocess.sensor-data``, validates each message against the
:class:`SensorReading` Pydantic schema, computes a SHA-256 checksum,
and writes to the ``process_data`` hypertable.

Malformed or out-of-range messages are routed to the dead-letter queue
(``bioprocess.sensor-data.dlq``).
"""

import asyncio
import json
import logging
from datetime import datetime, timezone

from kafka import KafkaConsumer as _KafkaConsumer, KafkaProducer as _KafkaProducer
from kafka.errors import KafkaError
from pydantic import ValidationError

from src.core.audit import compute_sha256
from src.core.config import get_settings
from src.core.database import async_session_factory
from src.models.bioprocess import ProcessData
from src.schemas.bioprocess import SensorReading

logger = logging.getLogger(__name__)


def _json_deserializer(raw: bytes) -> dict:
    return json.loads(raw.decode("utf-8"))


def _json_serializer(obj: object) -> bytes:
    def _default(o: object) -> str:
        if isinstance(o, datetime):
            return o.isoformat()
        raise TypeError(f"Object of type {type(o)} is not JSON serializable")

    return json.dumps(obj, default=_default).encode("utf-8")


class SensorDataConsumer:
    """Consumes sensor readings from Kafka and writes to TimescaleDB.

    Usage::

        consumer = SensorDataConsumer()
        await consumer.run()  # blocks; cancel the task to stop
    """

    def __init__(
        self,
        bootstrap_servers: str | None = None,
        topic: str | None = None,
        dlq_topic: str | None = None,
        group_id: str = "bioprosense-ingestion",
        batch_size: int = 50,
    ) -> None:
        settings = get_settings()
        servers = (bootstrap_servers or settings.kafka_bootstrap_servers).split(",")
        self._topic = topic or settings.kafka_sensor_topic
        self._dlq_topic = dlq_topic or settings.kafka_dlq_topic
        self._batch_size = batch_size

        self._consumer = _KafkaConsumer(
            self._topic,
            bootstrap_servers=servers,
            group_id=group_id,
            auto_offset_reset="earliest",
            enable_auto_commit=False,
            value_deserializer=_json_deserializer,
            max_poll_records=batch_size,
            connections_max_idle_ms=9 * 60_000,
            request_timeout_ms=30_000,
            fetch_max_bytes=1048576,
        )

        self._dlq_producer = _KafkaProducer(
            bootstrap_servers=servers,
            value_serializer=_json_serializer,
            acks="all",
            connections_max_idle_ms=9 * 60_000,
            linger_ms=5,
        )

        self._running = False

    async def run(self) -> None:
        """Poll Kafka in a thread and process messages asynchronously."""
        self._running = True
        logger.info("Sensor data consumer started on topic %s", self._topic)

        try:
            while self._running:
                records = await asyncio.to_thread(self._consumer.poll, 1000)
                if not records:
                    continue

                for _tp, messages in records.items():
                    valid_rows: list[ProcessData] = []

                    for msg in messages:
                        row = self._validate_and_build(msg.value)
                        if row is not None:
                            valid_rows.append(row)

                    if valid_rows:
                        await self._write_batch(valid_rows)

                await asyncio.to_thread(self._consumer.commit)
        except asyncio.CancelledError:
            logger.info("Consumer cancelled, shutting down")
        finally:
            self._consumer.close()
            self._dlq_producer.close()
            logger.info("Sensor data consumer stopped")

    def stop(self) -> None:
        """Signal the consumer loop to exit."""
        self._running = False

    def _validate_and_build(self, raw: dict) -> ProcessData | None:
        """Validate a raw message dict; return a ProcessData row or send to DLQ."""
        try:
            reading = SensorReading.model_validate(raw)
        except (ValidationError, Exception) as exc:
            logger.warning("Invalid message sent to DLQ: %s", exc)
            self._send_to_dlq(raw, str(exc))
            return None

        checksum_input = f"{reading.timestamp.isoformat()}|{reading.batch_id}|{reading.parameter_name}|{reading.parameter_value}"
        checksum = compute_sha256(checksum_input.encode("utf-8"))

        return ProcessData(
            time=reading.timestamp,
            batch_id=reading.batch_id,
            parameter_name=reading.parameter_name,
            parameter_value=reading.parameter_value,
            unit=reading.unit,
            data_source=reading.data_source.value,
            checksum=checksum,
        )

    def _send_to_dlq(self, raw: dict, reason: str) -> None:
        """Route a malformed message to the dead-letter queue topic."""
        envelope = {
            "original": raw,
            "error": reason,
            "rejected_at": datetime.now(timezone.utc).isoformat(),
        }
        try:
            self._dlq_producer.send(self._dlq_topic, value=envelope)
        except KafkaError:
            logger.exception("Failed to publish to DLQ")

    @staticmethod
    async def _write_batch(rows: list[ProcessData]) -> None:
        """Persist a batch of ProcessData rows to TimescaleDB."""
        async with async_session_factory() as session:
            try:
                session.add_all(rows)
                await session.commit()
                logger.debug("Wrote %d process_data rows", len(rows))
            except Exception:
                await session.rollback()
                logger.exception("Failed to write %d rows to TimescaleDB", len(rows))
                raise
