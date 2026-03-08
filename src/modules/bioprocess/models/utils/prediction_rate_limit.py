"""Rate limiting middleware for prediction API endpoints.

Enforces 100 requests per minute per authenticated user on all
prediction endpoints.  Built on top of the core :mod:`src.core.rate_limit`
infrastructure.

Requirement: 12.2
"""

from __future__ import annotations

import logging

from fastapi import HTTPException, Request, status
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.responses import Response

from src.core.rate_limit import RateLimiter

logger = logging.getLogger(__name__)

# Prediction API configuration
PREDICTION_MAX_REQUESTS = 100
PREDICTION_WINDOW_SECONDS = 60
PREDICTION_PATH_PREFIX = "/api/v1/predict"


class PredictionRateLimitMiddleware(BaseHTTPMiddleware):
    """Starlette middleware that rate-limits prediction API requests.

    Only requests whose path starts with ``/api/v1/predict`` are subject
    to rate limiting.  The user identity is extracted from the ``X-User-ID``
    header (set by the auth layer) or falls back to the client IP.

    Configuration:
        - 100 requests per 60 seconds per authenticated user.
    """

    def __init__(
        self,
        app,
        *,
        max_requests: int = PREDICTION_MAX_REQUESTS,
        window_seconds: int = PREDICTION_WINDOW_SECONDS,
        path_prefix: str = PREDICTION_PATH_PREFIX,
        rate_limiter: RateLimiter | None = None,
    ) -> None:
        super().__init__(app)
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.path_prefix = path_prefix
        self._limiter = rate_limiter or RateLimiter()

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        # Only rate-limit prediction endpoints
        if not request.url.path.startswith(self.path_prefix):
            return await call_next(request)

        user_id = _extract_user_id(request)
        rate_key = f"pred_rate:{user_id}:{request.url.path}"

        try:
            is_allowed, count, retry_after = await self._limiter.check_rate_limit(
                key=rate_key,
                max_requests=self.max_requests,
                window_seconds=self.window_seconds,
            )
        except Exception:
            # If Redis is unavailable, allow the request through
            logger.warning("Rate limiter unavailable — allowing request")
            return await call_next(request)

        if not is_allowed:
            logger.info(
                "Rate limit exceeded for user=%s path=%s count=%d",
                user_id,
                request.url.path,
                count,
            )
            return Response(
                content=(
                    f'{{"detail":"Rate limit exceeded. '
                    f"Maximum {self.max_requests} requests per "
                    f'{self.window_seconds} seconds. '
                    f'Try again in {retry_after} seconds."}}'
                ),
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                media_type="application/json",
                headers={"Retry-After": str(retry_after)},
            )

        response = await call_next(request)
        response.headers["X-RateLimit-Limit"] = str(self.max_requests)
        response.headers["X-RateLimit-Remaining"] = str(
            max(0, self.max_requests - count)
        )
        return response


def _extract_user_id(request: Request) -> str:
    """Best-effort extraction of user identity from the request."""
    # Prefer explicit header set by auth middleware
    user_id = request.headers.get("X-User-ID")
    if user_id:
        return user_id

    # Fall back to client IP
    if request.client:
        return request.client.host
    return "anonymous"
