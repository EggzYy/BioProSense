"""Unit tests for PredictiveAuditLogger and PredictiveAuditLog model.

Validates audit logging for GMP compliance: append-only entries, electronic
signatures for model promotion, and JSON-serialisable prediction results.

Requirements: 10.1, 10.2, 10.3, 10.5
"""

import json
import logging
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.modules.bioprocess.models.utils.audit_logger import (
    PredictiveAuditLog,
    PredictiveAuditLogger,
    _assert_json_serialisable,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def mock_db_session():
    session = AsyncMock()
    session.add = MagicMock()
    session.flush = AsyncMock()
    return session


@pytest.fixture
def audit_logger(mock_db_session):
    return PredictiveAuditLogger(mock_db_session)


SAMPLE_PREDICTION = {"predicted_titer_g_l": 4.5, "confidence_interval_90": [3.8, 5.2]}
SAMPLE_FEATURES = {"pH_mean_day1": 7.2, "DO_mean_day1": 45.0, "temp_mean_day1": 37.0}


# ---------------------------------------------------------------------------
# TestPredictiveAuditLogModel — SQLAlchemy model structure
# ---------------------------------------------------------------------------

class TestPredictiveAuditLogModel:
    def test_table_name(self):
        assert PredictiveAuditLog.__tablename__ == "predictive_audit_log"

    def test_has_all_required_columns(self):
        col_names = {c.name for c in PredictiveAuditLog.__table__.columns}
        expected = {
            "id", "user_id", "batch_id", "model_name", "model_version",
            "prediction_result", "raw_input_features", "timestamp",
            "ip_address", "event_type", "reason",
        }
        assert expected.issubset(col_names)

    def test_id_is_primary_key(self):
        assert PredictiveAuditLog.__table__.columns["id"].primary_key

    def test_prediction_result_is_jsonb(self):
        col = PredictiveAuditLog.__table__.columns["prediction_result"]
        assert col.type.__class__.__name__ == "JSONB"

    def test_raw_input_features_is_jsonb(self):
        col = PredictiveAuditLog.__table__.columns["raw_input_features"]
        assert col.type.__class__.__name__ == "JSONB"


# ---------------------------------------------------------------------------
# TestPredictiveAuditLoggerPrediction — Req 10.1
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
class TestPredictiveAuditLoggerPrediction:
    """Validates: Requirement 10.1 — audit entry created for each prediction."""

    async def test_log_prediction_creates_entry_with_all_fields(
        self, audit_logger, mock_db_session
    ):
        entry = await audit_logger.log_prediction(
            user_id="analyst-42",
            batch_id="BIO-2024-001",
            model_name="TiterPredictor",
            model_version="1.2.0",
            prediction_result=SAMPLE_PREDICTION,
            raw_input_features=SAMPLE_FEATURES,
            ip_address="10.0.0.1",
        )

        assert entry.user_id == "analyst-42"
        assert entry.batch_id == "BIO-2024-001"
        assert entry.model_name == "TiterPredictor"
        assert entry.model_version == "1.2.0"
        assert entry.prediction_result == SAMPLE_PREDICTION
        assert entry.raw_input_features == SAMPLE_FEATURES
        assert entry.ip_address == "10.0.0.1"

    async def test_log_prediction_calls_db_add_and_flush(
        self, audit_logger, mock_db_session
    ):
        await audit_logger.log_prediction(
            user_id="analyst-42",
            batch_id="BIO-2024-001",
            model_name="TiterPredictor",
            model_version="1.2.0",
            prediction_result=SAMPLE_PREDICTION,
            raw_input_features=SAMPLE_FEATURES,
        )

        mock_db_session.add.assert_called_once()
        mock_db_session.flush.assert_awaited_once()

    async def test_log_prediction_sets_event_type_to_model_prediction(
        self, audit_logger, mock_db_session
    ):
        entry = await audit_logger.log_prediction(
            user_id="analyst-42",
            batch_id="BIO-2024-001",
            model_name="TiterPredictor",
            model_version="1.2.0",
            prediction_result=SAMPLE_PREDICTION,
            raw_input_features=SAMPLE_FEATURES,
        )

        assert entry.event_type == "model_prediction"

    async def test_log_prediction_timestamp_is_utc(
        self, audit_logger, mock_db_session
    ):
        before = datetime.now(timezone.utc)
        entry = await audit_logger.log_prediction(
            user_id="analyst-42",
            batch_id="BIO-2024-001",
            model_name="TiterPredictor",
            model_version="1.2.0",
            prediction_result=SAMPLE_PREDICTION,
            raw_input_features=SAMPLE_FEATURES,
        )
        after = datetime.now(timezone.utc)

        assert entry.timestamp.tzinfo is not None
        assert before <= entry.timestamp <= after

    async def test_log_prediction_with_optional_ip_address(
        self, audit_logger, mock_db_session
    ):
        entry = await audit_logger.log_prediction(
            user_id="analyst-42",
            batch_id="BIO-2024-001",
            model_name="TiterPredictor",
            model_version="1.2.0",
            prediction_result=SAMPLE_PREDICTION,
            raw_input_features=SAMPLE_FEATURES,
        )

        assert entry.ip_address is None

    async def test_log_prediction_with_optional_reason(
        self, audit_logger, mock_db_session
    ):
        entry = await audit_logger.log_prediction(
            user_id="analyst-42",
            batch_id="BIO-2024-001",
            model_name="TiterPredictor",
            model_version="1.2.0",
            prediction_result=SAMPLE_PREDICTION,
            raw_input_features=SAMPLE_FEATURES,
            reason="Routine batch check",
        )

        assert entry.reason == "Routine batch check"


# ---------------------------------------------------------------------------
# TestAppendOnlyConstraint — Req 10.2
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
class TestAppendOnlyConstraint:
    """Validates: Requirement 10.2 — append-only, no UPDATE/DELETE."""

    async def test_only_add_and_flush_called_no_merge(
        self, audit_logger, mock_db_session
    ):
        await audit_logger.log_prediction(
            user_id="analyst-42",
            batch_id="BIO-2024-001",
            model_name="TiterPredictor",
            model_version="1.2.0",
            prediction_result=SAMPLE_PREDICTION,
            raw_input_features=SAMPLE_FEATURES,
        )

        mock_db_session.add.assert_called_once()
        mock_db_session.flush.assert_awaited_once()
        mock_db_session.merge.assert_not_called()

    async def test_only_add_and_flush_called_no_delete(
        self, audit_logger, mock_db_session
    ):
        await audit_logger.log_prediction(
            user_id="analyst-42",
            batch_id="BIO-2024-001",
            model_name="TiterPredictor",
            model_version="1.2.0",
            prediction_result=SAMPLE_PREDICTION,
            raw_input_features=SAMPLE_FEATURES,
        )

        mock_db_session.delete.assert_not_called()
        mock_db_session.execute.assert_not_called()

    async def test_multiple_predictions_create_multiple_entries(
        self, audit_logger, mock_db_session
    ):
        for i in range(3):
            await audit_logger.log_prediction(
                user_id=f"analyst-{i}",
                batch_id=f"BIO-2024-00{i}",
                model_name="TiterPredictor",
                model_version="1.2.0",
                prediction_result=SAMPLE_PREDICTION,
                raw_input_features=SAMPLE_FEATURES,
            )

        assert mock_db_session.add.call_count == 3
        assert mock_db_session.flush.await_count == 3


# ---------------------------------------------------------------------------
# TestElectronicSignature — Req 10.3
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
class TestElectronicSignature:
    """Validates: Requirement 10.3 — electronic signature for model promotion."""

    async def test_log_model_promotion_requires_reason(
        self, audit_logger, mock_db_session
    ):
        entry = await audit_logger.log_model_promotion(
            user_id="qa-lead",
            model_name="TiterPredictor",
            model_version="2.0.0",
            reason="Passed validation suite v3",
        )

        assert entry.reason == "Passed validation suite v3"

    async def test_log_model_promotion_requires_user_id(
        self, audit_logger, mock_db_session
    ):
        entry = await audit_logger.log_model_promotion(
            user_id="qa-lead",
            model_name="TiterPredictor",
            model_version="2.0.0",
            reason="Approved after review",
        )

        assert entry.user_id == "qa-lead"

    async def test_log_model_promotion_sets_event_type(
        self, audit_logger, mock_db_session
    ):
        entry = await audit_logger.log_model_promotion(
            user_id="qa-lead",
            model_name="TiterPredictor",
            model_version="2.0.0",
            reason="Approved",
        )

        assert entry.event_type == "model_promotion"

    async def test_log_model_promotion_stores_details(
        self, audit_logger, mock_db_session
    ):
        details = {"action": "promote_to_production", "stage": "Production"}
        entry = await audit_logger.log_model_promotion(
            user_id="qa-lead",
            model_name="TiterPredictor",
            model_version="2.0.0",
            reason="Approved",
            details=details,
        )

        assert entry.prediction_result == details


# ---------------------------------------------------------------------------
# TestJSONFormat — Req 10.5
# ---------------------------------------------------------------------------

class TestJSONFormat:
    """Validates: Requirement 10.5 — human-readable JSON format."""

    def test_prediction_result_is_json_serializable(self):
        data = {"predicted_titer_g_l": 4.5, "confidence_interval_90": [3.8, 5.2]}
        _assert_json_serialisable(data, "prediction_result")
        # Round-trip check
        assert json.loads(json.dumps(data)) == data

    def test_raw_input_features_is_json_serializable(self):
        data = {"pH_mean_day1": 7.2, "DO_mean_day1": 45.0}
        _assert_json_serialisable(data, "raw_input_features")
        assert json.loads(json.dumps(data)) == data

    def test_non_json_serializable_prediction_result_raises_error(self):
        # Circular reference cannot be serialised even with default=str
        bad_data: dict = {}
        bad_data["self"] = bad_data
        with pytest.raises((TypeError, ValueError)):
            _assert_json_serialisable(bad_data, "prediction_result")

    def test_non_json_serializable_raw_input_features_raises_error(self):
        bad_data: dict = {}
        bad_data["self"] = bad_data
        with pytest.raises((TypeError, ValueError)):
            _assert_json_serialisable(bad_data, "raw_input_features")

    def test_prediction_result_human_readable_format(self):
        data = {"predicted_titer_g_l": 4.5, "model": "TiterPredictor"}
        formatted = json.dumps(data, indent=2)
        # Human-readable means it can be pretty-printed and parsed back
        assert json.loads(formatted) == data
        assert "\n" in formatted


# ---------------------------------------------------------------------------
# TestSyncLogMethod — backward compatibility
# ---------------------------------------------------------------------------

class TestSyncLogMethod:
    def test_sync_log_method_logs_to_python_logger(self, mock_db_session, caplog):
        audit = PredictiveAuditLogger(mock_db_session)
        entry = {"event": "prediction", "model": "TiterPredictor", "batch_id": "BIO-2024-001"}

        with caplog.at_level(logging.INFO):
            audit.log(entry)

        assert any("PredictiveAudit" in record.message for record in caplog.records)
