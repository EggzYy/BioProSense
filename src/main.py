"""BioProSense Platform — FastAPI application entrypoint."""

import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from src.api.v1.bioprocess import router as bioprocess_router
from src.api.v1.reports import router as reports_router
from src.core.config import get_settings
from src.modules.bioprocess.models.router import monitor_router, predict_router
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

logger = logging.getLogger(__name__)
settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Startup and shutdown events."""
    logger.info("BioProSense starting up (env=%s)", settings.environment)
    # MLflow initialisation is best-effort; don't block startup if unavailable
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


# --- Global exception handler ---


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled exception on %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"success": False, "data": None, "error": "Internal server error"},
    )


# --- Health check ---


@app.get("/health", tags=["system"])
async def health_check() -> dict[str, str]:
    return {"status": "ok"}


# --- API routers ---

app.include_router(bioprocess_router, prefix=settings.api_v1_prefix)
app.include_router(reports_router, prefix=settings.api_v1_prefix)
app.include_router(predict_router, prefix=settings.api_v1_prefix)
app.include_router(monitor_router, prefix=settings.api_v1_prefix)
