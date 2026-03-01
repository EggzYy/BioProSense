"""Database connection retry logic with exponential backoff.

Provides a decorator for retrying database operations that fail due to
connection issues, with configurable attempts and backoff timing.

Requirements: 9.11, 9.12
"""

import asyncio
import functools
import logging
from typing import Any, Callable, TypeVar

from sqlalchemy.exc import (
    DBAPIError,
    DisconnectionError,
    InterfaceError,
    OperationalError,
)

from src.modules.bioprocess.analytics.exceptions import DatabaseConnectionError

logger = logging.getLogger(__name__)

F = TypeVar("F", bound=Callable[..., Any])

# Default retry configuration: 3 attempts with 1s, 2s, 4s backoff
DEFAULT_MAX_ATTEMPTS = 3
DEFAULT_BACKOFF_DELAYS = [1.0, 2.0, 4.0]

# SQLAlchemy exceptions that indicate a connection problem
RETRYABLE_EXCEPTIONS = (
    OperationalError,
    DisconnectionError,
    InterfaceError,
    DBAPIError,
    ConnectionError,
    OSError,
)


def with_db_retry(
    max_attempts: int = DEFAULT_MAX_ATTEMPTS,
    backoff_delays: list[float] | None = None,
    audit_logger_attr: str | None = None,
):
    """Decorator that retries database operations with exponential backoff.

    Catches connection-related SQLAlchemy exceptions and retries the operation
    up to ``max_attempts`` times. On final failure, raises
    ``DatabaseConnectionError`` so the API layer can return 503.

    Args:
        max_attempts: Maximum number of attempts (default 3).
        backoff_delays: List of delay seconds between retries (default [1, 2, 4]).
        audit_logger_attr: Optional attribute name on ``self`` to find an
            AuditLogger for logging connection failures.
    """
    delays = backoff_delays or DEFAULT_BACKOFF_DELAYS

    def decorator(fn: F) -> F:
        @functools.wraps(fn)
        async def wrapper(*args: Any, **kwargs: Any) -> Any:
            last_exc: Exception | None = None
            for attempt in range(1, max_attempts + 1):
                try:
                    return await fn(*args, **kwargs)
                except RETRYABLE_EXCEPTIONS as exc:
                    last_exc = exc
                    if attempt < max_attempts:
                        delay = delays[attempt - 1] if attempt - 1 < len(delays) else delays[-1]
                        logger.warning(
                            "Database connection failed (attempt %d/%d), retrying in %.1fs: %s",
                            attempt,
                            max_attempts,
                            delay,
                            exc,
                        )
                        await asyncio.sleep(delay)
                    else:
                        logger.error(
                            "Database connection failed after %d attempts: %s",
                            max_attempts,
                            exc,
                        )

            # Try to log the failure to audit trail
            if audit_logger_attr and args:
                self_obj = args[0]
                audit_logger = getattr(self_obj, audit_logger_attr, None)
                if audit_logger:
                    try:
                        await audit_logger.create_entry(
                            action="database_connection_failure",
                            entity_type="system",
                            entity_id="database",
                            details={
                                "error": str(last_exc),
                                "attempts": max_attempts,
                                "operation": fn.__name__,
                            },
                        )
                    except Exception:
                        logger.warning("Failed to log connection failure to audit trail")

            raise DatabaseConnectionError(
                message=f"Database connection failed: {last_exc}",
                attempts=max_attempts,
            )

        return wrapper  # type: ignore[return-value]

    return decorator
