"""Unit tests for the Kafka producer."""

from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest

from src.modules.bioprocess.ingestion.kafka_producer import (
    SensorDataProducer,
    _json_serializer,
)
from src.schemas.bioprocess import DataSource, SensorReading


def _make_reading(**overrides: object) -> SensorReading:
    defaults = {
        "timestamp": datetime(2024, 6, 1, 12, 0, 0, tzinfo=timezone.utc),
        "batch_id": "BATCH-001",
        "parameter_name": "pH",
        "parameter_value": 7.0,
        "unit": "pH",
        "data_source": DataSource.OPCUA,
    }
    defaults.update(overrides)
    return SensorReading(**defaults)


class TestJsonSerializer:
    def test_serializes_datetime(self) -> None:
        data = {"ts": datetime(2024, 1, 1, tzinfo=timezone.utc)}
        result = _json_serializer(data)
        assert b"2024-01-01" in result

    def test_serializes_plain_dict(self) -> None:
        data = {"key": "value", "num": 42}
        result = _json_serializer(data)
        assert b'"key"' in result


@patch("src.modules.bioprocess.ingestion.kafka_producer._KafkaProducer")
class TestSensorDataProducer:
    def test_publish_sends_to_correct_topic(self, mock_kafka_cls: MagicMock) -> None:
        mock_instance = MagicMock()
        mock_kafka_cls.return_value = mock_instance
        mock_instance.send.return_value = MagicMock()

        producer = SensorDataProducer(
            bootstrap_servers="localhost:9092",
            topic="test-topic",
        )
        reading = _make_reading()
        producer.publish(reading)

        mock_instance.send.assert_called_once()
        call_kwargs = mock_instance.send.call_args
        assert call_kwargs[1]["key"] == "BATCH-001"
        assert call_kwargs[0][0] == "test-topic"

    def test_publish_payload_matches_reading(self, mock_kafka_cls: MagicMock) -> None:
        mock_instance = MagicMock()
        mock_kafka_cls.return_value = mock_instance
        mock_instance.send.return_value = MagicMock()

        producer = SensorDataProducer(
            bootstrap_servers="localhost:9092",
            topic="test-topic",
        )
        reading = _make_reading(parameter_name="DO", parameter_value=45.0)
        producer.publish(reading)

        payload = mock_instance.send.call_args[1]["value"]
        assert payload["parameter_name"] == "DO"
        assert payload["parameter_value"] == 45.0

    def test_close_flushes_and_closes(self, mock_kafka_cls: MagicMock) -> None:
        mock_instance = MagicMock()
        mock_kafka_cls.return_value = mock_instance

        producer = SensorDataProducer(
            bootstrap_servers="localhost:9092",
            topic="test-topic",
        )
        producer.close()

        mock_instance.flush.assert_called_once()
        mock_instance.close.assert_called_once()

    @pytest.mark.asyncio
    async def test_publish_async_calls_publish(self, mock_kafka_cls: MagicMock) -> None:
        mock_instance = MagicMock()
        mock_kafka_cls.return_value = mock_instance
        mock_instance.send.return_value = MagicMock()

        producer = SensorDataProducer(
            bootstrap_servers="localhost:9092",
            topic="test-topic",
        )
        reading = _make_reading()
        await producer.publish_async(reading)

        mock_instance.send.assert_called_once()
