"""BioProSense Platform — FastAPI application entrypoint."""

import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from src.api.v1.bioprocess import router as bioprocess_router
from src.core.config import get_settings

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
