"""CSRF protection middleware using the double-submit cookie pattern.

Since the app uses JWT tokens in Authorization headers (not cookies),
CSRF risk is already mitigated. This middleware adds defense-in-depth
by requiring a matching CSRF token cookie + header on state-changing
requests (POST, PUT, DELETE, PATCH).

Pattern:
  1. On safe requests (GET, HEAD, OPTIONS) the middleware sets a
     ``csrf_token`` cookie with a random value.
  2. On state-changing requests the middleware checks that the
     ``X-CSRF-Token`` header matches the ``csrf_token`` cookie.
"""

import secrets

from fastapi import Request, status
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

# Methods that mutate state and therefore require CSRF validation.
_STATE_CHANGING_METHODS = {"POST", "PUT", "DELETE", "PATCH"}

# Paths exempt from CSRF checks (no token available yet, or docs).
_EXEMPT_PATHS: set[str] = {
    "/token",
    "/docs",
    "/redoc",
    "/openapi.json",
    "/health",
}

# Prefixes exempt from CSRF checks.
_EXEMPT_PREFIXES: tuple[str, ...] = (
    "/docs",
    "/redoc",
    "/api/v1/",
)

CSRF_COOKIE_NAME = "csrf_token"
CSRF_HEADER_NAME = "x-csrf-token"
CSRF_TOKEN_LENGTH = 32  # bytes → 64 hex chars


def _is_exempt(path: str) -> bool:
    """Return True if *path* is exempt from CSRF validation."""
    if path in _EXEMPT_PATHS:
        return True
    return path.startswith(_EXEMPT_PREFIXES)


class CSRFMiddleware(BaseHTTPMiddleware):
    """Double-submit cookie CSRF protection."""

    async def dispatch(self, request: Request, call_next):  # type: ignore[override]
        method = request.method.upper()

        if method in _STATE_CHANGING_METHODS and not _is_exempt(request.url.path):
            cookie_token = request.cookies.get(CSRF_COOKIE_NAME)
            header_token = request.headers.get(CSRF_HEADER_NAME)

            if not cookie_token or not header_token or not secrets.compare_digest(cookie_token, header_token):
                return JSONResponse(
                    status_code=status.HTTP_403_FORBIDDEN,
                    content={
                        "success": False,
                        "data": None,
                        "error": "CSRF token missing or invalid",
                        "error_type": "CSRFError",
                    },
                )

        response = await call_next(request)

        # Always ensure a CSRF cookie is present so the client can read it.
        if CSRF_COOKIE_NAME not in request.cookies:
            token = secrets.token_hex(CSRF_TOKEN_LENGTH)
            response.set_cookie(
                key=CSRF_COOKIE_NAME,
                value=token,
                httponly=False,  # JS must be able to read it
                samesite="lax",
                secure=request.url.scheme == "https",
                path="/",
            )

        return response
