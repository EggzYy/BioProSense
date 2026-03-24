"""BioProSense Platform — FastAPI application entrypoint."""

import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from src.api.v1.audit import router as audit_router
from src.api.v1.auth import router as auth_router, token_router
from src.api.v1.bioprocess import router as bioprocess_router
from src.api.v1.reports import router as reports_router
from src.api.v1.synthetic import router as synthetic_router
from src.api.v1.training import router as training_router
from src.core.config import get_settings
from src.modules.bioprocess.models.router import monitor_router, predict_router
from src.core.csrf import CSRFMiddleware
from src.modules.bioprocess.models.utils.prediction_rate_limit import (
    PredictionRateLimitMiddleware,
)
from src.modules.bioprocess.analytics.exceptions import (
    AlignmentError,
    BatchNotFoundError,
    DatabaseConnectionError,
    DataIntegrityError,
    DuplicateSignatureError,
    InsufficientDataError,
    InvalidParameterError,
    InvalidSignatureStateError,
    ReportNotFoundError,
)
from src.modules.bioprocess.synthetic.exceptions import (
    GenerationError,
    PersistenceError,
    ScenarioNotFoundError,
    ValidationError as SyntheticValidationError,
)
from src.modules.bioprocess.models.feature_engineering import DatabaseUnavailableError
from src.modules.bioprocess.models.utils.input_validator import OutlierInputError

logger = logging.getLogger(__name__)
settings = get_settings()


# Paths that serve Swagger / ReDoc UI — need relaxed CSP so inline
# scripts and styles from the auto-generated docs pages can execute.
_DOCS_PREFIXES = ("/docs", "/redoc", "/openapi.json")


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Add security headers to all responses (Requirement 26.2).

    In production these are set by nginx; this middleware covers the
    development server where nginx is not present.
    Swagger UI / ReDoc paths get a relaxed CSP so the docs render correctly.
    """

    CSP_POLICY = (
        "default-src 'self'; "
        "script-src 'self'; "
        "style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; "
        "font-src 'self'; "
        "connect-src 'self' ws: wss:; "
        "frame-ancestors 'none'; "
        "base-uri 'self'; "
        "form-action 'self'"
    )

    # Swagger UI and ReDoc load JS/CSS from CDN and use inline scripts.
    CSP_DOCS_POLICY = (
        "default-src 'self' https://cdn.jsdelivr.net; "
        "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
        "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
        "img-src 'self' data: https://fastapi.tiangolo.com; "
        "font-src 'self' https://cdn.jsdelivr.net; "
        "connect-src 'self' ws: wss:; "
        "frame-ancestors 'none'; "
        "base-uri 'self'; "
        "form-action 'self'"
    )

    async def dispatch(self, request: Request, call_next):  # type: ignore[override]
        response = await call_next(request)

        is_docs = request.url.path.startswith(_DOCS_PREFIXES)
        csp = self.CSP_DOCS_POLICY if is_docs else self.CSP_POLICY

        response.headers["Content-Security-Policy"] = csp
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-XSS-Protection"] = "1; mode=block"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = (
            "camera=(), microphone=(), geolocation=(), payment=()"
        )
        return response


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Startup and shutdown events."""
    logger.info("BioProSense starting up (env=%s)", settings.environment)
    try:
        from src.core.mlflow_config import configure_mlflow

        configure_mlflow()
    except Exception:
        logger.warning("MLflow configuration skipped — tracking server unreachable")
    yield
    logger.info("BioProSense shutting down")


app = FastAPI(
    title=settings.app_name,
    description="Bioprocess Data Analytics Engine for biopharmaceutical manufacturing",
    version="0.1.0",
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"] if settings.environment == "development" else [],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Prediction rate limiting (100 req/min per authenticated user)
app.add_middleware(PredictionRateLimitMiddleware)

# CSRF protection — double-submit cookie pattern (Requirement 26.6)
app.add_middleware(CSRFMiddleware)

# Security headers (CSP, X-Content-Type-Options, etc.) — Requirement 26.2
app.add_middleware(SecurityHeadersMiddleware)


# --- Centralized exception handlers ---


@app.exception_handler(BatchNotFoundError)
async def batch_not_found_handler(request: Request, exc: BatchNotFoundError) -> JSONResponse:
    return JSONResponse(
        status_code=status.HTTP_404_NOT_FOUND,
        content={
            "success": False,
            "data": None,
            "error": str(exc),
            "error_type": "BatchNotFoundError",
            "context": {"batch_id": exc.batch_id},
        },
    )


@app.exception_handler(InsufficientDataError)
async def insufficient_data_handler(request: Request, exc: InsufficientDataError) -> JSONResponse:
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={
            "success": False,
            "data": None,
            "error": str(exc),
            "error_type": "InsufficientDataError",
            "context": {
                "operation": exc.operation,
                "required": exc.required,
                "available": exc.available,
            },
        },
    )


@app.exception_handler(DataIntegrityError)
async def data_integrity_handler(request: Request, exc: DataIntegrityError) -> JSONResponse:
    logger.critical("Data integrity violation: %s", exc)
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={
            "success": False,
            "data": None,
            "error": str(exc),
            "error_type": "DataIntegrityError",
        },
    )


@app.exception_handler(ReportNotFoundError)
async def report_not_found_handler(request: Request, exc: ReportNotFoundError) -> JSONResponse:
    return JSONResponse(
        status_code=status.HTTP_404_NOT_FOUND,
        content={
            "success": False,
            "data": None,
            "error": str(exc),
            "error_type": "ReportNotFoundError",
            "context": {"report_id": exc.report_id},
        },
    )


@app.exception_handler(InvalidSignatureStateError)
async def invalid_signature_state_handler(request: Request, exc: InvalidSignatureStateError) -> JSONResponse:
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={
            "success": False,
            "data": None,
            "error": str(exc),
            "error_type": "InvalidSignatureStateError",
        },
    )


@app.exception_handler(DuplicateSignatureError)
async def duplicate_signature_handler(request: Request, exc: DuplicateSignatureError) -> JSONResponse:
    return JSONResponse(
        status_code=status.HTTP_409_CONFLICT,
        content={
            "success": False,
            "data": None,
            "error": str(exc),
            "error_type": "DuplicateSignatureError",
        },
    )


@app.exception_handler(AlignmentError)
async def alignment_error_handler(request: Request, exc: AlignmentError) -> JSONResponse:
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={
            "success": False,
            "data": None,
            "error": str(exc),
            "error_type": "AlignmentError",
            "context": {"batch_ids": exc.batch_ids, "reason": exc.reason},
        },
    )


@app.exception_handler(InvalidParameterError)
async def invalid_parameter_handler(request: Request, exc: InvalidParameterError) -> JSONResponse:
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={
            "success": False,
            "data": None,
            "error": str(exc),
            "error_type": "InvalidParameterError",
            "context": {
                "parameter": exc.parameter,
                "valid_parameters": exc.valid_parameters,
            },
        },
    )


@app.exception_handler(DatabaseConnectionError)
async def database_connection_handler(request: Request, exc: DatabaseConnectionError) -> JSONResponse:
    logger.error("Database connection failure: %s", exc)
    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        content={
            "success": False,
            "data": None,
            "error": "Service temporarily unavailable. Please retry later.",
            "error_type": "DatabaseConnectionError",
            "context": {"attempts": exc.attempts},
        },
    )


@app.exception_handler(OutlierInputError)
async def outlier_input_handler(request: Request, exc: OutlierInputError) -> JSONResponse:
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={
            "success": False,
            "data": None,
            "error": str(exc),
            "error_type": "OutlierInputError",
        },
    )


@app.exception_handler(DatabaseUnavailableError)
async def database_unavailable_handler(request: Request, exc: DatabaseUnavailableError) -> JSONResponse:
    logger.error("Database unavailable: %s", exc)
    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        content={
            "success": False,
            "data": None,
            "error": "Service temporarily unavailable. Please retry later.",
            "error_type": "DatabaseUnavailableError",
        },
    )


@app.exception_handler(SyntheticValidationError)
async def synthetic_validation_handler(request: Request, exc: SyntheticValidationError) -> JSONResponse:
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={
            "success": False,
            "data": None,
            "error": str(exc),
            "error_type": "SyntheticValidationError",
            "context": {"field": exc.field},
        },
    )


@app.exception_handler(GenerationError)
async def generation_error_handler(request: Request, exc: GenerationError) -> JSONResponse:
    logger.error("Synthetic data generation failure: %s", exc)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "success": False,
            "data": None,
            "error": str(exc),
            "error_type": "GenerationError",
            "context": {"seed": exc.seed},
        },
    )


@app.exception_handler(PersistenceError)
async def persistence_error_handler(request: Request, exc: PersistenceError) -> JSONResponse:
    logger.error("Synthetic data persistence failure: %s", exc)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "success": False,
            "data": None,
            "error": "Failed to persist synthetic data.",
            "error_type": "PersistenceError",
            "context": {"batch_id": exc.batch_id},
        },
    )


@app.exception_handler(ScenarioNotFoundError)
async def scenario_not_found_handler(request: Request, exc: ScenarioNotFoundError) -> JSONResponse:
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={
            "success": False,
            "data": None,
            "error": str(exc),
            "error_type": "ScenarioNotFoundError",
            "context": {"scenario": exc.scenario, "available": exc.available},
        },
    )


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
    """Wrap FastAPI HTTPExceptions in the standard envelope format."""
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "success": False,
            "data": None,
            "error": exc.detail,
            "error_type": "HTTPException",
        },
        headers=getattr(exc, "headers", None),
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    """Wrap Pydantic/FastAPI validation errors in the standard envelope format."""
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={
            "success": False,
            "data": None,
            "error": str(exc),
            "error_type": "ValidationError",
        },
    )


# --- Global exception handler ---


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled exception on %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "success": False,
            "data": None,
            "error": "Internal server error",
            "error_type": "InternalServerError",
        },
    )


# --- Health check ---


@app.get("/health", tags=["system"])
async def health_check() -> dict[str, str]:
    return {"status": "ok"}


# --- API routers ---

# OAuth2 token endpoint at /token for Swagger UI "Authorize" button
app.include_router(token_router)
# Auth endpoints under /api/v1/auth/ for the frontend
app.include_router(auth_router, prefix=settings.api_v1_prefix)
app.include_router(audit_router, prefix=settings.api_v1_prefix)
app.include_router(bioprocess_router, prefix=settings.api_v1_prefix)
app.include_router(reports_router, prefix=settings.api_v1_prefix)
app.include_router(synthetic_router, prefix=settings.api_v1_prefix)
app.include_router(training_router, prefix=settings.api_v1_prefix)
app.include_router(predict_router, prefix=settings.api_v1_prefix)
app.include_router(monitor_router, prefix=settings.api_v1_prefix)
