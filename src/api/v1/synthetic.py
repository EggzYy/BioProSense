"""Synthetic data generation API endpoints — /api/v1/synthetic/*.

Provides REST endpoints for generating, managing, and streaming
synthetic bioprocess manufacturing data.
"""

from __future__ import annotations

import logging
import time

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.auth import User, get_current_user, require_role
from src.core.database import get_db
from src.models.bioprocess import Batch
from src.modules.bioprocess.synthetic.exceptions import (
    GenerationError,
    PersistenceError,
    ScenarioNotFoundError,
    ValidationError as SyntheticValidationError,
)
from src.modules.bioprocess.synthetic.generator import SyntheticDataGenerator
from src.modules.bioprocess.synthetic.models import BatchConfig
from src.modules.bioprocess.synthetic.persistence import DatabasePersister
from src.modules.bioprocess.synthetic.scenarios import ScenarioEngine
from src.modules.bioprocess.synthetic.streaming import StreamingManager
from src.schemas.synthetic import (
    BatchGenerationRequest,
    BatchGenerationResponse,
    BulkGenerationRequest,
    BulkGenerationResponse,
    ScenarioInfo,
    StreamStartRequest,
    StreamStatusResponse,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/synthetic", tags=["synthetic"])

# Module-level streaming manager (shared across requests)
_streaming_manager = StreamingManager()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _to_batch_config(req: BatchGenerationRequest) -> BatchConfig:
    """Convert an API request schema to the internal BatchConfig model."""
    return BatchConfig(
        product=req.product,
        facility=req.facility,
        scale_liters=req.scale_liters,
        duration_days=req.duration_days,
        sampling_frequency_hz=req.sampling_frequency_hz,
        scenario=req.scenario,
        seed=req.seed,
        quality_outcome=req.quality_outcome,
        include_lims_data=req.include_lims_data,
    )


# ---------------------------------------------------------------------------
# POST /synthetic/batches — Generate a single synthetic batch
# ---------------------------------------------------------------------------


@router.post(
    "/batches",
    response_model=dict,
    status_code=status.HTTP_201_CREATED,
)
async def generate_batch(
    request: BatchGenerationRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role("analyst")),
) -> dict:
    """Generate a single synthetic batch record.

    Requires analyst or admin role.
    """
    config = _to_batch_config(request)
    persister = DatabasePersister(db)
    generator = SyntheticDataGenerator(db_persister=persister)

    try:
        result = await generator.generate_batch(config)
    except SyntheticValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    except ScenarioNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    except PersistenceError as exc:
        logger.error("Persistence failure during batch generation: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to persist generated batch data.",
        ) from exc
    except GenerationError as exc:
        logger.error("Generation failure: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        ) from exc

    response = BatchGenerationResponse(
        batch_id=result.batch_id,
        seed_used=result.seed_used,
        generation_time_seconds=result.generation_time_seconds,
        record_count=result.record_count,
        scenario=config.scenario,
    )
    return {"success": True, "data": response.model_dump(), "error": None}


# ---------------------------------------------------------------------------
# POST /synthetic/batches/bulk — Bulk generate synthetic batches
# ---------------------------------------------------------------------------


@router.post("/batches/bulk", response_model=dict)
async def generate_bulk(
    request: BulkGenerationRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role("analyst")),
) -> dict:
    """Generate multiple synthetic batches in bulk (1–100).

    Requires analyst or admin role.
    """
    config = _to_batch_config(request.config)
    persister = DatabasePersister(db)
    generator = SyntheticDataGenerator(db_persister=persister)

    t0 = time.monotonic()
    try:
        results = await generator.generate_bulk(config, count=request.count)
    except SyntheticValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    except ScenarioNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    except PersistenceError as exc:
        logger.error("Persistence failure during bulk generation: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to persist generated batch data.",
        ) from exc
    except GenerationError as exc:
        logger.error("Bulk generation failure: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        ) from exc

    elapsed = time.monotonic() - t0
    batch_responses = [
        BatchGenerationResponse(
            batch_id=r.batch_id,
            seed_used=r.seed_used,
            generation_time_seconds=r.generation_time_seconds,
            record_count=r.record_count,
            scenario=config.scenario,
        )
        for r in results
    ]
    response = BulkGenerationResponse(
        batches=batch_responses,
        total_generation_time_seconds=round(elapsed, 3),
    )
    return {"success": True, "data": response.model_dump(), "error": None}


# ---------------------------------------------------------------------------
# GET /synthetic/scenarios — List available scenario templates
# ---------------------------------------------------------------------------


@router.get("/scenarios", response_model=dict)
async def list_scenarios(
    current_user: User = Depends(get_current_user),
) -> dict:
    """Return all available scenario templates."""
    engine = ScenarioEngine()
    scenarios = engine.list_scenarios()

    # Map quality_impact to a typical use-case description
    _use_cases: dict[str, str] = {
        "normal": "Baseline testing and ML model training with realistic data",
        "spc_violation": "Validating SPC alerting and Western Electric rule detection",
        "equipment_failure": "Testing sensor dropout handling and alarm systems",
        "contamination": "Verifying contamination detection and emergency workflows",
        "optimization": "Demonstrating process improvement outcomes",
        "golden": "Creating reference batches for comparison analytics",
    }

    items = [
        ScenarioInfo(
            name=s.name,
            description=s.description,
            typical_use_case=_use_cases.get(s.name, "General testing"),
            quality_impact=s.quality_impact,
        ).model_dump()
        for s in scenarios
    ]
    return {"success": True, "data": items, "error": None}


# ---------------------------------------------------------------------------
# DELETE /synthetic/batches/{batch_id} — Delete a synthetic batch
# ---------------------------------------------------------------------------


@router.delete("/batches/{batch_id}", response_model=dict)
async def delete_synthetic_batch(
    batch_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role("admin")),
) -> dict:
    """Delete a synthetic batch. Requires admin role.

    Returns 403 if the batch is production (non-synthetic) data.
    Returns 404 if the batch does not exist.
    """
    batch = await db.get(Batch, batch_id)
    if batch is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Batch '{batch_id}' not found.",
        )

    if not batch.is_synthetic:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cannot delete production data. Only synthetic batches may be removed.",
        )

    persister = DatabasePersister(db)
    try:
        deleted = await persister.cleanup_synthetic_data(batch_ids=[batch_id])
    except PersistenceError as exc:
        logger.error("Failed to delete synthetic batch %s: %s", batch_id, exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to delete synthetic batch.",
        ) from exc

    return {
        "success": True,
        "data": {"batch_id": batch_id, "deleted": deleted},
        "error": None,
    }


# ---------------------------------------------------------------------------
# POST /synthetic/stream/start — Start a streaming session
# ---------------------------------------------------------------------------


@router.post("/stream/start", response_model=dict, status_code=status.HTTP_201_CREATED)
async def start_stream(
    request: StreamStartRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role("analyst")),
) -> dict:
    """Start a real-time synthetic data streaming session.

    Requires analyst or admin role.
    """
    config = _to_batch_config(request.config)

    # Use a no-op emitter; real WebSocket connections are handled separately.
    # The API endpoint registers the stream so status can be queried.
    class _NoOpEmitter:
        async def send_json(self, data: dict) -> None:
            pass

    try:
        await _streaming_manager.start_stream(
            config=config,
            websocket_manager=_NoOpEmitter(),
            batch_id=request.batch_id,
            db_session=db,
        )
    except SyntheticValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    except GenerationError as exc:
        logger.error("Stream generation failure: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        ) from exc

    return {
        "success": True,
        "data": {"batch_id": request.batch_id, "status": "streaming"},
        "error": None,
    }


# ---------------------------------------------------------------------------
# POST /synthetic/stream/stop — Stop a streaming session
# ---------------------------------------------------------------------------


@router.post("/stream/stop", response_model=dict)
async def stop_stream(
    batch_id: str,
    current_user: User = Depends(require_role("analyst")),
) -> dict:
    """Stop an active streaming session.

    Requires analyst or admin role.
    """
    try:
        await _streaming_manager.stop_stream(batch_id)
    except SyntheticValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    return {
        "success": True,
        "data": {"batch_id": batch_id, "status": "stopped"},
        "error": None,
    }


# ---------------------------------------------------------------------------
# GET /synthetic/batches/{batch_id}/status — Stream status
# ---------------------------------------------------------------------------


@router.get("/batches/{batch_id}/status", response_model=dict)
async def get_stream_status(
    batch_id: str,
    current_user: User = Depends(get_current_user),
) -> dict:
    """Get the status of a streaming session for a batch."""
    try:
        info = _streaming_manager.get_stream_status(batch_id)
    except SyntheticValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    response = StreamStatusResponse(
        batch_id=info["batch_id"],
        is_active=info["is_active"],
        current_day=info["current_day"],
        data_points_sent=info["data_points_sent"],
    )
    return {"success": True, "data": response.model_dump(), "error": None}
