"""Electronic signature enforcement for MLflow model promotion.

Wraps MLflow model stage transitions to enforce 21 CFR Part 11 electronic
signature requirements: every promotion to Production must include a
``user_id`` (who approved) and a ``reason`` (justification).  The promotion
event is recorded in the ``predictive_audit_log`` table via
:class:`PredictiveAuditLogger`.

Requirement 10.3: WHEN a model is promoted to Production stage in
MLflow_Registry, THE system SHALL require an electronic signature (user_id
and reason) and log the promotion event to the Audit_Log.
"""

import logging
from typing import Any

from mlflow.tracking import MlflowClient
from sqlalchemy.ext.asyncio import AsyncSession

from .audit_logger import PredictiveAuditLog, PredictiveAuditLogger

logger = logging.getLogger(__name__)


async def promote_model_to_production(
    *,
    user_id: str,
    reason: str,
    model_name: str,
    model_version: str,
    mlflow_client: MlflowClient,
    db_session: AsyncSession,
    ip_address: str | None = None,
) -> PredictiveAuditLog:
    """Promote an MLflow model version to *Production* with an electronic signature.

    This function enforces the electronic-signature requirement mandated by
    21 CFR Part 11 / GMP compliance.  Both ``user_id`` and ``reason`` are
    validated as non-empty before the promotion proceeds.

    Args:
        user_id: Authenticated user who approved the promotion.
        reason: Justification for the promotion (electronic signature).
        model_name: Registered model name in MLflow Registry.
        model_version: Version string to promote (e.g. ``"3"``).
        mlflow_client: Configured :class:`MlflowClient` instance.
        db_session: Async SQLAlchemy session for audit persistence.
        ip_address: Caller IP address (optional).

    Returns:
        The :class:`PredictiveAuditLog` entry created for this promotion.

    Raises:
        ValueError: If ``user_id`` or ``reason`` is empty / whitespace-only.
    """
    # --- Validate electronic signature fields ---
    if not user_id or not user_id.strip():
        raise ValueError("user_id is required for model promotion (electronic signature)")

    if not reason or not reason.strip():
        raise ValueError("reason is required for model promotion (electronic signature)")

    # --- Transition model stage in MLflow Registry ---
    mlflow_client.transition_model_version_stage(
        name=model_name,
        version=model_version,
        stage="Production",
    )

    logger.info(
        "Model %s version %s promoted to Production by user %s",
        model_name,
        model_version,
        user_id,
    )

    # --- Log promotion event to audit trail ---
    audit_logger = PredictiveAuditLogger(db_session)
    audit_entry = await audit_logger.log_model_promotion(
        user_id=user_id,
        model_name=model_name,
        model_version=model_version,
        reason=reason,
        ip_address=ip_address,
        details={
            "action": "promote_to_production",
            "stage": "Production",
        },
    )

    return audit_entry
