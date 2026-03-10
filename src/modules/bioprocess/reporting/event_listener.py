"""Kafka consumer that listens for batch completion events and triggers report generation.

Consumes from the ``bioprocess.batch-events`` topic, filters for
``batch_completed`` event types, and delegates to
:class:`ReportOrchestrator.generate_batch_report`.
"""

import asyncio
import json
import logging

from kafka import KafkaConsumer as _KafkaConsumer
from kafka.errors import KafkaError

from src.core.config import get_settings
from src.modules.bioprocess.reporting.orchestrator import ReportOrchestrator

logger = logging.getLogger(__name__)


def _json_deserializer(raw: bytes) -> dict:
    return json.loads(raw.decode("utf-8"))


class BatchEventListener:
    """Consumes batch completion events from Kafka and triggers report generation.

    Usage::

        listener = BatchEventListener(orchestrator)
        await listener.start()   # runs until stop() is called
        await listener.stop()
    """

    def __init__(
        self,
        orchestrator: ReportOrchestrator,
        bootstrap_servers: str | None = None,
        topic: str = "bioprocess.batch-events",
        group_id: str = "bioprosense-reporting",
    ) -> None:
        settings = get_settings()
        self._servers = (bootstrap_servers or settings.kafka_bootstrap_servers).split(",")
        self._topic = topic
        self._group_id = group_id
        self._orchestrator = orchestrator
        self._consumer: _KafkaConsumer | None = None
        self._running = False

    async def start(self) -> None:
        """Connect to Kafka and poll for batch completion events."""
        self._consumer = _KafkaConsumer(
            self._topic,
            bootstrap_servers=self._servers,
            group_id=self._group_id,
            auto_offset_reset="earliest",
            enable_auto_commit=False,
            value_deserializer=_json_deserializer,
        )
        self._running = True
        logger.info("BatchEventListener started on topic %s", self._topic)

        try:
            while self._running:
                records = await asyncio.to_thread(self._consumer.poll, 1000)
                if not records:
                    continue

                for _tp, messages in records.items():
                    for msg in messages:
                        await self._process_message(msg.value)

                await asyncio.to_thread(self._consumer.commit)
        except asyncio.CancelledError:
            logger.info("BatchEventListener cancelled, shutting down")
        except KafkaError:
            logger.exception("Kafka consumer error in BatchEventListener")
        finally:
            if self._consumer:
                self._consumer.close()
            logger.info("BatchEventListener stopped")

    async def stop(self) -> None:
        """Signal the consumer loop to exit."""
        self._running = False

    async def _process_message(self, event: dict) -> None:
        """Filter for batch_completed events and trigger report generation."""
        event_type = event.get("event_type")
        if event_type != "batch_completed":
            logger.debug("Ignoring event type: %s", event_type)
            return

        batch_id = event.get("batch_id")
        if not batch_id:
            logger.warning("batch_completed event missing batch_id, skipping")
            return

        await self.handle_event(batch_id)

    async def handle_event(self, batch_id: str) -> None:
        """Trigger batch report generation for a completed batch."""
        logger.info("Batch completed event received for %s, triggering report generation", batch_id)
        try:
            report = await self._orchestrator.generate_batch_report(
                batch_id=batch_id,
                user_id="system",
                ip_address="kafka-consumer",
            )
            logger.info("Batch report generated: %s (status=%s)", report.id, report.status)
        except Exception:
            logger.exception("Failed to generate batch report for %s", batch_id)
