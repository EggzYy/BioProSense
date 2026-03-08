"""MLflow model loading helper with exponential backoff retry and in-memory caching.

Requirement: 9.1, 9.2
"""

from __future__ import annotations

import logging
import time
from typing import Any

import mlflow.pyfunc

logger = logging.getLogger(__name__)

# In-memory model cache: model_uri -> (model, version)
_model_cache: dict[str, tuple[Any, str | None]] = {}

# Default retry configuration: 3 attempts at 1s, 2s, 4s
DEFAULT_BACKOFF_DELAYS = [1.0, 2.0, 4.0]


def load_model(
    model_uri: str,
    backoff_delays: list[float] | None = None,
) -> Any:
    """Load an MLflow model with retry and in-memory caching.

    On success the model is cached so subsequent calls return instantly.
    On failure after all retries, falls back to the cached version if one
    exists; otherwise raises the last exception.

    Args:
        model_uri: MLflow model URI (e.g. ``models:/TiterPredictor/Production``).
        backoff_delays: Sleep durations between retries (default [1, 2, 4]).

    Returns:
        Loaded MLflow model object.

    Raises:
        Exception: If loading fails and no cached version is available.
    """
    delays = backoff_delays or DEFAULT_BACKOFF_DELAYS
    max_attempts = len(delays) + 1
    last_exc: Exception | None = None

    for attempt in range(1, max_attempts + 1):
        try:
            model = mlflow.pyfunc.load_model(model_uri)
            # Update cache on success
            version = getattr(model, "metadata", None)
            version_str = (
                getattr(version, "model_version", None) if version else None
            )
            _model_cache[model_uri] = (model, version_str)
            logger.info("Loaded model %s (attempt %d)", model_uri, attempt)
            return model
        except Exception as exc:
            last_exc = exc
            if attempt < max_attempts:
                delay = delays[attempt - 1]
                logger.warning(
                    "MLflow load failed (attempt %d/%d), retrying in %.1fs: %s",
                    attempt,
                    max_attempts,
                    delay,
                    exc,
                )
                time.sleep(delay)
            else:
                logger.error(
                    "MLflow load failed after %d attempts: %s",
                    max_attempts,
                    exc,
                )

    # Fall back to cached version
    if model_uri in _model_cache:
        cached_model, cached_version = _model_cache[model_uri]
        logger.warning(
            "Falling back to cached model %s (version %s)",
            model_uri,
            cached_version,
        )
        return cached_model

    raise last_exc  # type: ignore[misc]


def get_cached_model(model_uri: str) -> Any | None:
    """Return the cached model for a URI, or None if not cached."""
    entry = _model_cache.get(model_uri)
    return entry[0] if entry else None


def clear_cache() -> None:
    """Clear the in-memory model cache (useful for testing)."""
    _model_cache.clear()
