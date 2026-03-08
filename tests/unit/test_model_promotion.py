"""Unit tests for electronic signature model promotion.

Validates that promote_model_to_production() enforces user_id and reason,
calls MLflow to transition the model stage, and logs the promotion event
to the predictive audit log.

Requirements: 10.3
"""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.modules.bioprocess.models.utils.model_promotion import (
    promote_model_to_production,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def mock_mlflow_client():
    client = MagicMock()
    client.transition_model_version_stage = MagicMock()
    return client


@pytest.fixture
def mock_db_session():
    session = AsyncMock()
    session.add = MagicMock()
    session.flush = AsyncMock()
    return session


# ---------------------------------------------------------------------------
# Validation — user_id required (Req 10.3)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
class TestPromotionValidation:
    @pytest.mark.parametrize("bad_user_id", ["", "   ", None])
    async def test_empty_user_id_raises_value_error(
        self, bad_user_id, mock_mlflow_client, mock_db_session
    ):
        with pytest.raises(ValueError, match="user_id"):
            await promote_model_to_production(
                user_id=bad_user_id or "",
                reason="Validated by QA",
                model_name="TiterPredictor",
                model_version="3",
                mlflow_client=mock_mlflow_client,
                db_session=mock_db_session,
            )

    @pytest.mark.parametrize("bad_reason", ["", "   ", None])
    async def test_empty_reason_raises_value_error(
        self, bad_reason, mock_mlflow_client, mock_db_session
    ):
        with pytest.raises(ValueError, match="reason"):
            await promote_model_to_production(
                user_id="analyst-42",
                reason=bad_reason or "",
                model_name="TiterPredictor",
                model_version="3",
                mlflow_client=mock_mlflow_client,
                db_session=mock_db_session,
            )

    async def test_none_user_id_raises_value_error(
        self, mock_mlflow_client, mock_db_session
    ):
        """Explicitly pass None coerced to empty string."""
        with pytest.raises(ValueError, match="user_id"):
            await promote_model_to_production(
                user_id="",
                reason="Good reason",
                model_name="TiterPredictor",
                model_version="3",
                mlflow_client=mock_mlflow_client,
                db_session=mock_db_session,
            )


# ---------------------------------------------------------------------------
# Successful promotion (Req 10.3)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
class TestPromotionSuccess:
    async def test_calls_mlflow_transition(
        self, mock_mlflow_client, mock_db_session
    ):
        await promote_model_to_production(
            user_id="analyst-42",
            reason="Passed validation suite",
            model_name="TiterPredictor",
            model_version="5",
            mlflow_client=mock_mlflow_client,
            db_session=mock_db_session,
        )

        mock_mlflow_client.transition_model_version_stage.assert_called_once_with(
            name="TiterPredictor",
            version="5",
            stage="Production",
        )

    async def test_logs_promotion_to_audit_log(
        self, mock_mlflow_client, mock_db_session
    ):
        entry = await promote_model_to_production(
            user_id="analyst-42",
            reason="Passed validation suite",
            model_name="TiterPredictor",
            model_version="5",
            mlflow_client=mock_mlflow_client,
            db_session=mock_db_session,
        )

        # The entry should have been added to the session
        mock_db_session.add.assert_called_once()
        added_obj = mock_db_session.add.call_args[0][0]
        assert added_obj.user_id == "analyst-42"
        assert added_obj.model_name == "TiterPredictor"
        assert added_obj.model_version == "5"
        assert added_obj.event_type == "model_promotion"
        assert added_obj.reason == "Passed validation suite"

    async def test_returns_audit_log_entry(
        self, mock_mlflow_client, mock_db_session
    ):
        entry = await promote_model_to_production(
            user_id="analyst-42",
            reason="Passed validation suite",
            model_name="TiterPredictor",
            model_version="5",
            mlflow_client=mock_mlflow_client,
            db_session=mock_db_session,
        )

        assert entry is not None
        assert entry.event_type == "model_promotion"

    async def test_ip_address_forwarded(
        self, mock_mlflow_client, mock_db_session
    ):
        entry = await promote_model_to_production(
            user_id="analyst-42",
            reason="Approved",
            model_name="TiterPredictor",
            model_version="5",
            mlflow_client=mock_mlflow_client,
            db_session=mock_db_session,
            ip_address="10.0.0.1",
        )

        added_obj = mock_db_session.add.call_args[0][0]
        assert added_obj.ip_address == "10.0.0.1"

    async def test_promotion_details_in_prediction_result(
        self, mock_mlflow_client, mock_db_session
    ):
        entry = await promote_model_to_production(
            user_id="analyst-42",
            reason="Approved",
            model_name="TiterPredictor",
            model_version="5",
            mlflow_client=mock_mlflow_client,
            db_session=mock_db_session,
        )

        added_obj = mock_db_session.add.call_args[0][0]
        assert added_obj.prediction_result["action"] == "promote_to_production"
        assert added_obj.prediction_result["stage"] == "Production"
