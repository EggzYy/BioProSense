"""Security audit logging for prediction requests.

Logs user_id, IP address, timestamp, and a SHA-256 feature hash for
every prediction request.  The feature hash enables replay attack
detection by identifying duplicate request payloads.

Requirement: 12.5
"""

from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import BigInteger, Column, DateTime, Index, String, text
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import Base

logger = logging.getLogger(__name__)


# ------------------------------------------------------------------
# ORM model
# ------------------------------------------------------------------

class PredictionSecurityLog(Base):
    """Append-only security audit record for prediction requests."""

    __tablename__ = "prediction_security_log"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    user_id = Column(String(100), nullable=False)
    ip_address = Column(String(45), nullable=False)
    timestamp = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("NOW()"),
    )
    endpoint = Column(String(200), nullable=False)
    feature_hash = Column(String(64), nullable=False)  # SHA-256 hex digest
    model_name = Column(String(100), nullable=True)
    batch_id = Column(String(50), nullable=True)

    __table_args__ = (
        Index("ix_sec_log_user_id", "user_id"),
        Index("ix_sec_log_timestamp", "timestamp"),
        Index("ix_sec_log_feature_hash", "feature_hash"),
    )


# ------------------------------------------------------------------
# Logger utility
# ------------------------------------------------------------------

class SecurityLogger:
    """Logs prediction requests for security auditing and replay detection.

    Usage::

        sec_logger = SecurityLogger(db_session)
        await sec_logger.log_request(
            user_id="analyst-42",
            ip_address="10.0.0.1",
            endpoint="/api/v1/predict/titer",
            features={"pH_mean_day1": 7.2, ...},
            model_name="TiterPredictor",
            batch_id="BIO-2024-001",
        )
    """

    def __init__(self, db_session: AsyncSession) -> None:
        self._db = db_session

    async def log_request(
        self,
        *,
        user_id: str,
        ip_address: str,
        endpoint: str,
        features: dict[str, Any],
        model_name: str | None = None,
        batch_id: str | None = None,
    ) -> PredictionSecurityLog:
        """Record a prediction request in the security log.

        Args:
            user_id: Authenticated user identifier.
            ip_address: Client IP address.
            endpoint: API endpoint path.
            features: Raw input features (used to compute hash).
            model_name: Name of the prediction model (optional).
            batch_id: Batch identifier (optional).

        Returns:
            The created :class:`PredictionSecurityLog` row.
        """
        fhash = compute_feature_hash(features)

        entry = PredictionSecurityLog(
            user_id=user_id,
            ip_address=ip_address,
            timestamp=datetime.now(timezone.utc),
            endpoint=endpoint,
            feature_hash=fhash,
            model_name=model_name,
            batch_id=batch_id,
        )
        self._db.add(entry)
        await self._db.flush()

        logger.info(
            "SecurityLog: user=%s ip=%s endpoint=%s hash=%s",
            user_id,
            ip_address,
            endpoint,
            fhash[:16],
        )
        return entry

    async def check_replay(
        self,
        feature_hash: str,
        window_seconds: int = 60,
    ) -> bool:
        """Check whether a request with the same feature hash was seen recently.

        Args:
            feature_hash: SHA-256 hex digest of the feature payload.
            window_seconds: Lookback window in seconds.

        Returns:
            ``True`` if a duplicate hash exists within the window.
        """
        from sqlalchemy import select, func

        cutoff = datetime.now(timezone.utc)
        from datetime import timedelta

        cutoff = cutoff - timedelta(seconds=window_seconds)

        stmt = (
            select(func.count())
            .select_from(PredictionSecurityLog)
            .where(
                PredictionSecurityLog.feature_hash == feature_hash,
                PredictionSecurityLog.timestamp >= cutoff,
            )
        )
        result = await self._db.execute(stmt)
        count = result.scalar_one()
        return count > 0


# ------------------------------------------------------------------
# Hashing helper
# ------------------------------------------------------------------

def compute_feature_hash(features: dict[str, Any]) -> str:
    """Compute a deterministic SHA-256 hash of a feature dictionary.

    Keys are sorted to ensure identical payloads always produce the
    same hash regardless of insertion order.

    Args:
        features: Feature name → value mapping.

    Returns:
        64-character lowercase hex digest.
    """
    canonical = json.dumps(features, sort_keys=True, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
