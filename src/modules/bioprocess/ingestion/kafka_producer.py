"""Kafka producer for bioreactor sensor streams.

Publishes validated SensorReading messages to the ``bioprocess.sensor-data``
topic as JSON.  Designed to be called from the OPC-UA subscription handler
or from any other data source that produces sensor readings.
"""

import json
import logging
from datetime import datetime

from kafka import KafkaProducer as _KafkaProducer
from kafka.errors import KafkaError

from src.core.config import get_settings
from src.schemas.bioprocess import SensorReading

logger = logging.getLogger(__name__)


def _json_serializer(obj: object) -> bytes:
    """Serialize Python objects to JSON bytes, handling datetime."""

    def _default(o: object) -> str:
        if isinstance(o, datetime):
            return o.isoformat()
        raise TypeError(f"Object of type {type(o)} is not JSON serializable")

    return json.dumps(obj, default=_default).encode("utf-8")


class SensorDataProducer:
    """Wraps kafka-python KafkaProducer for sensor data publishing.

    Usage::

        producer = SensorDataProducer()
        producer.publish(reading)
        producer.close()
    """

    def __init__(
        self,
        bootstrap_servers: str | None = None,
        topic: str | None = None,
    ) -> None:
        settings = get_settings()
        self._topic = topic or settings.kafka_sensor_topic
        self._producer = _KafkaProducer(
            bootstrap_servers=(bootstrap_servers or settings.kafka_bootstrap_servers).split(","),
            value_serializer=_json_serializer,
            key_serializer=lambda k: k.encode("utf-8") if k else None,
            acks="all",
            retries=3,
            max_in_flight_requests_per_connection=1,
            connections_max_idle_ms=settings.kafka_max_pool_size * 60_000,
            linger_ms=5,
            batch_size=16384,
        )

    def publish(self, reading: SensorReading) -> None:
        """Publish a single sensor reading to Kafka.

        The message key is ``batch_id`` so that all readings for a batch
        land on the same partition (preserving per-batch ordering).
        """
        payload = reading.model_dump(mode="json")
        try:
            future = self._producer.send(
                self._topic,
                key=reading.batch_id,
                value=payload,
            )
            future.add_errback(self._on_send_error)
        except KafkaError:
            logger.exception("Failed to enqueue sensor reading for batch %s", reading.batch_id)
            raise

    async def publish_async(self, reading: SensorReading) -> None:
        """Async wrapper for use inside OPC-UA callback."""
        self.publish(reading)

    def flush(self, timeout: float = 5.0) -> None:
        """Flush pending messages."""
        self._producer.flush(timeout=timeout)

    def close(self) -> None:
        """Flush and close the underlying producer."""
        self._producer.flush(timeout=10.0)
        self._producer.close(timeout=10.0)

    @staticmethod
    def _on_send_error(exc: BaseException) -> None:
        logger.error("Kafka send failed: %s", exc)
