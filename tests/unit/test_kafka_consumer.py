"""Unit tests for the Kafka consumer + TimescaleDB writer."""

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from pydantic import ValidationError

from src.core.audit import compute_sha256
from src.modules.bioprocess.ingestion.kafka_consumer import SensorDataConsumer
from src.schemas.bioprocess import SensorReading


def _valid_message() -> dict:
    return {
        "timestamp": "2024-06-01T12:00:00+00:00",
        "batch_id": "BATCH-001",
        "parameter_name": "pH",
        "parameter_value": 7.0,
        "unit": "pH",
        "data_source": "opcua",
    }


def _invalid_message_out_of_range() -> dict:
    return {
        "timestamp": "2024-06-01T12:00:00+00:00",
        "batch_id": "BATCH-001",
        "parameter_name": "pH",
        "parameter_value": 99.9,
        "unit": "pH",
        "data_source": "opcua",
    }


def _invalid_message_missing_field() -> dict:
    return {
        "timestamp": "2024-06-01T12:00:00+00:00",
        "parameter_name": "pH",
        "parameter_value": 7.0,
    }


@patch("src.modules.bioprocess.ingestion.kafka_consumer._KafkaProducer")
@patch("src.modules.bioprocess.ingestion.kafka_consumer._KafkaConsumer")
class TestSensorDataConsumer:
    def _make_consumer(
        self, mock_consumer_cls: MagicMock, mock_producer_cls: MagicMock
    ) -> SensorDataConsumer:
        mock_consumer_cls.return_value = MagicMock()
        mock_producer_cls.return_value = MagicMock()
        return SensorDataConsumer(
            bootstrap_servers="localhost:9092",
            topic="test-topic",
            dlq_topic="test-topic.dlq",
        )

    def test_validate_valid_message(self, mock_kc: MagicMock, mock_kp: MagicMock) -> None:
        consumer = self._make_consumer(mock_kc, mock_kp)
        row = consumer._validate_and_build(_valid_message())
        assert row is not None
        assert row.parameter_name == "pH"
        assert row.parameter_value == 7.0
        assert row.batch_id == "BATCH-001"
        assert row.data_source == "opcua"
        assert row.checksum is not None
        assert len(row.checksum) == 64

    def test_validate_computes_correct_checksum(
        self, mock_kc: MagicMock, mock_kp: MagicMock
    ) -> None:
        consumer = self._make_consumer(mock_kc, mock_kp)
        row = consumer._validate_and_build(_valid_message())
        assert row is not None

        expected_input = "2024-06-01T12:00:00+00:00|BATCH-001|pH|7.0"
        expected_checksum = compute_sha256(expected_input.encode("utf-8"))
        assert row.checksum == expected_checksum

    def test_out_of_range_value_goes_to_dlq(
        self, mock_kc: MagicMock, mock_kp: MagicMock
    ) -> None:
        consumer = self._make_consumer(mock_kc, mock_kp)
        dlq_producer = consumer._dlq_producer

        row = consumer._validate_and_build(_invalid_message_out_of_range())
        assert row is None
        dlq_producer.send.assert_called_once()
        call_args = dlq_producer.send.call_args
        assert call_args[0][0] == "test-topic.dlq"

    def test_missing_field_goes_to_dlq(
        self, mock_kc: MagicMock, mock_kp: MagicMock
    ) -> None:
        consumer = self._make_consumer(mock_kc, mock_kp)
        dlq_producer = consumer._dlq_producer

        row = consumer._validate_and_build(_invalid_message_missing_field())
        assert row is None
        dlq_producer.send.assert_called_once()

    def test_dlq_envelope_contains_error_and_original(
        self, mock_kc: MagicMock, mock_kp: MagicMock
    ) -> None:
        consumer = self._make_consumer(mock_kc, mock_kp)
        dlq_producer = consumer._dlq_producer

        consumer._validate_and_build(_invalid_message_out_of_range())

        envelope = dlq_producer.send.call_args[1]["value"]
        assert "original" in envelope
        assert "error" in envelope
        assert "rejected_at" in envelope
        assert envelope["original"]["parameter_value"] == 99.9

    def test_stop_sets_running_to_false(
        self, mock_kc: MagicMock, mock_kp: MagicMock
    ) -> None:
        consumer = self._make_consumer(mock_kc, mock_kp)
        consumer._running = True
        consumer.stop()
        assert consumer._running is False


class TestSensorReadingValidation:
    """Verify the Pydantic schema catches out-of-range values."""

    def test_valid_reading_passes(self) -> None:
        reading = SensorReading(**_valid_message())
        assert reading.parameter_value == 7.0

    def test_ph_out_of_range_raises(self) -> None:
        with pytest.raises(ValidationError, match="outside expected range"):
            SensorReading(**_invalid_message_out_of_range())

    def test_unknown_parameter_has_no_range_check(self) -> None:
        msg = _valid_message()
        msg["parameter_name"] = "custom_param"
        msg["parameter_value"] = 9999.0
        reading = SensorReading(**msg)
        assert reading.parameter_value == 9999.0
