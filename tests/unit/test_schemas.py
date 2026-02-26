"""Tests for src/schemas/bioprocess.py."""

from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from src.schemas.bioprocess import (
    ApiResponse,
    BatchCreate,
    BatchRecord,
    QualityStatus,
    SensorReading,
    TiterPredictionRequest,
)


class TestSensorReading:
    def test_valid_ph_reading(self):
        r = SensorReading(
            timestamp=datetime.now(timezone.utc),
            batch_id="B-001",
            parameter_name="pH",
            parameter_value=7.0,
            unit="pH",
            data_source="opcua",
        )
        assert r.parameter_value == 7.0

    def test_ph_out_of_range_raises(self):
        with pytest.raises(ValidationError, match="outside expected range"):
            SensorReading(
                timestamp=datetime.now(timezone.utc),
                batch_id="B-001",
                parameter_name="pH",
                parameter_value=9.0,
                unit="pH",
                data_source="opcua",
            )

    def test_do_out_of_range_raises(self):
        with pytest.raises(ValidationError, match="outside expected range"):
            SensorReading(
                timestamp=datetime.now(timezone.utc),
                batch_id="B-001",
                parameter_name="DO",
                parameter_value=90.0,
                unit="%",
                data_source="opcua",
            )

    def test_temperature_in_range(self):
        r = SensorReading(
            timestamp=datetime.now(timezone.utc),
            batch_id="B-001",
            parameter_name="temperature",
            parameter_value=37.0,
            unit="°C",
            data_source="opcua",
        )
        assert r.parameter_value == 37.0

    def test_temperature_out_of_range_raises(self):
        with pytest.raises(ValidationError, match="outside expected range"):
            SensorReading(
                timestamp=datetime.now(timezone.utc),
                batch_id="B-001",
                parameter_name="temperature",
                parameter_value=40.0,
                unit="°C",
                data_source="opcua",
            )

    def test_unknown_parameter_skips_range_check(self):
        r = SensorReading(
            timestamp=datetime.now(timezone.utc),
            batch_id="B-001",
            parameter_name="custom_metric",
            parameter_value=999.0,
            unit="units",
            data_source="manual",
        )
        assert r.parameter_value == 999.0

    def test_empty_batch_id_raises(self):
        with pytest.raises(ValidationError):
            SensorReading(
                timestamp=datetime.now(timezone.utc),
                batch_id="",
                parameter_name="pH",
                parameter_value=7.0,
                unit="pH",
            )


class TestBatchSchemas:
    def test_batch_create_valid(self):
        b = BatchCreate(
            batch_id="B-001",
            product="mAb-A",
            facility="Site-Alpha",
            bioreactor_id="BR-01",
            scale_liters=2000.0,
            start_date=datetime.now(timezone.utc),
        )
        assert b.batch_id == "B-001"

    def test_batch_create_invalid_scale(self):
        with pytest.raises(ValidationError):
            BatchCreate(
                batch_id="B-001",
                product="mAb-A",
                facility="Site-Alpha",
                bioreactor_id="BR-01",
                scale_liters=-100.0,
                start_date=datetime.now(timezone.utc),
            )

    def test_batch_record_from_attributes(self):
        b = BatchRecord(
            batch_id="B-001",
            product="mAb-A",
            facility="Site-Alpha",
            bioreactor_id="BR-01",
            scale_liters=2000.0,
            start_date=datetime.now(timezone.utc),
            quality_status=QualityStatus.PENDING,
            created_at=datetime.now(timezone.utc),
        )
        assert b.quality_status == QualityStatus.PENDING


class TestTiterPredictionRequest:
    def test_valid_prediction_day(self):
        r = TiterPredictionRequest(prediction_day=7)
        assert r.prediction_day == 7

    def test_prediction_day_too_low(self):
        with pytest.raises(ValidationError):
            TiterPredictionRequest(prediction_day=0)

    def test_prediction_day_too_high(self):
        with pytest.raises(ValidationError):
            TiterPredictionRequest(prediction_day=15)


class TestApiResponse:
    def test_default_success(self):
        r = ApiResponse()
        assert r.success is True
        assert r.error is None

    def test_error_response(self):
        r = ApiResponse(success=False, error="Not found")
        assert r.success is False
        assert r.error == "Not found"
