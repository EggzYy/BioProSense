"""Predictive model audit logger for GMP compliance (21 CFR Part 11).

Provides an append-only audit trail specifically for ML prediction events,
model promotions, and related actions. Stores prediction results and raw
input features in human-readable JSONB format per ALCOA+ requirements.

This is separate from the generic ``src/core/audit.py`` AuditLogger which
logs to the ``audit_log`` table.  The ``predictive_audit_log`` table carries
ML-specific columns (model_name, model_version, prediction_result,
raw_input_features, event_type, reason).
"""

import json
import logging
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import BigInteger, Column, DateTime, Index, String, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import Base

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# SQLAlchemy ORM model
# ---------------------------------------------------------------------------

class PredictiveAuditLog(Base):
    """Append-only audit record for predictive model events."""

    __tablename__ = "predictive_audit_log"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    user_id = Column(String(100), nullable=False)
    batch_id = Column(String(50), nullable=False)
    model_name = Column(String(100), nullable=False)
    model_version = Column(String(30), nullable=False)
    prediction_result = Column(JSONB, nullable=False)
    raw_input_features = Column(JSONB, nullable=False)
    timestamp = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("NOW()"),
    )
    ip_address = Column(String(45), nullable=True)
    event_type = Column(String(50), nullable=False)
    reason = Column(Text, nullable=True)

    __table_args__ = (
        Index("ix_pred_audit_batch_id", "batch_id"),
        Index("ix_pred_audit_model_name", "model_name"),
        Index("ix_pred_audit_timestamp", "timestamp"),
        Index("ix_pred_audit_event_type", "event_type"),
        Index("ix_pred_audit_user_id", "user_id"),
    )


# ---------------------------------------------------------------------------
# Audit logger utility
# ---------------------------------------------------------------------------

class PredictiveAuditLogger:
    """GMP-compliant audit logger for predictive model events.

    All entries are written to the ``predictive_audit_log`` table which is
    enforced as append-only (no UPDATE / DELETE) via PostgreSQL rules.

    Typical usage::

        audit = PredictiveAuditLogger(db_session)
        await audit.log_prediction(
            user_id="analyst-42",
            batch_id="BIO-2024-001",
            model_name="TiterPredictor",
            model_version="1.2.0",
            prediction_result={"predicted_titer_g_l": 4.5},
            raw_input_features={"pH_mean_day1": 7.2, ...},
            ip_address="10.0.0.1",
        )
    """

    def __init__(self, db_session: AsyncSession) -> None:
        self._db = db_session

    # -- async helpers -------------------------------------------------------

    async def log_prediction(
        self,
        *,
        user_id: str,
        batch_id: str,
        model_name: str,
        model_version: str,
        prediction_result: dict[str, Any],
        raw_input_features: dict[str, Any],
        ip_address: str | None = None,
        reason: str | None = None,
    ) -> PredictiveAuditLog:
        """Record a prediction event.

        Args:
            user_id: Authenticated user who triggered the prediction.
            batch_id: Batch identifier (e.g. ``BIO-2024-001``).
            model_name: Name of the model (e.g. ``TiterPredictor``).
            model_version: Semantic version of the model.
            prediction_result: Prediction output as a JSON-serialisable dict.
            raw_input_features: Input features as a JSON-serialisable dict.
            ip_address: Caller IP address (optional).
            reason: Free-text reason / context (optional).

        Returns:
            The created :class:`PredictiveAuditLog` row.
        """
        return await self._create_entry(
            user_id=user_id,
            batch_id=batch_id,
            model_name=model_name,
            model_version=model_version,
            prediction_result=prediction_result,
            raw_input_features=raw_input_features,
            ip_address=ip_address,
            event_type="model_prediction",
            reason=reason,
        )

    async def log_model_promotion(
        self,
        *,
        user_id: str,
        model_name: str,
        model_version: str,
        reason: str,
        batch_id: str = "",
        ip_address: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> PredictiveAuditLog:
        """Record a model promotion event (electronic signature).

        Args:
            user_id: User who approved the promotion.
            model_name: Name of the promoted model.
            model_version: New production version.
            reason: Mandatory justification (electronic signature).
            batch_id: Related batch (empty string if N/A).
            ip_address: Caller IP address (optional).
            details: Extra promotion metadata (optional).

        Returns:
            The created :class:`PredictiveAuditLog` row.
        """
        prediction_result = details or {}
        raw_input_features: dict[str, Any] = {}
        return await self._create_entry(
            user_id=user_id,
            batch_id=batch_id,
            model_name=model_name,
            model_version=model_version,
            prediction_result=prediction_result,
            raw_input_features=raw_input_features,
            ip_address=ip_address,
            event_type="model_promotion",
            reason=reason,
        )

    # -- sync convenience method for backward compatibility ------------------

    def log(self, entry: dict[str, Any]) -> None:
        """Fire-and-forget sync log compatible with existing model code.

        Existing models (ImpurityClassifier, DownstreamYieldModel) call
        ``audit_logger.log(dict)`` synchronously.  This method serialises the
        entry to the Python logger so nothing is silently dropped.  For
        database persistence, callers should use the async methods instead.
        """
        logger.info("PredictiveAudit: %s", json.dumps(entry, default=str))

    # -- internal ------------------------------------------------------------

    async def _create_entry(
        self,
        *,
        user_id: str,
        batch_id: str,
        model_name: str,
        model_version: str,
        prediction_result: dict[str, Any],
        raw_input_features: dict[str, Any],
        ip_address: str | None,
        event_type: str,
        reason: str | None,
    ) -> PredictiveAuditLog:
        """Validate and persist a single audit row."""
        # Ensure payloads are JSON-serialisable
        _assert_json_serialisable(prediction_result, "prediction_result")
        _assert_json_serialisable(raw_input_features, "raw_input_features")

        entry = PredictiveAuditLog(
            user_id=user_id,
            batch_id=batch_id,
            model_name=model_name,
            model_version=model_version,
            prediction_result=prediction_result,
            raw_input_features=raw_input_features,
            timestamp=datetime.now(timezone.utc),
            ip_address=ip_address,
            event_type=event_type,
            reason=reason,
        )
        self._db.add(entry)
        await self._db.flush()

        logger.info(
            "PredictiveAudit: event=%s model=%s/%s batch=%s user=%s",
            event_type,
            model_name,
            model_version,
            batch_id,
            user_id,
        )
        return entry


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _assert_json_serialisable(data: dict[str, Any], field_name: str) -> None:
    """Raise ``TypeError`` if *data* cannot be serialised to JSON."""
    try:
        json.dumps(data, default=str)
    except (TypeError, ValueError) as exc:
        raise TypeError(f"{field_name} must be JSON-serialisable: {exc}") from exc
