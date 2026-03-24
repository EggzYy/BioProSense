"""Training API endpoints for ML model training jobs.

Supports three training modes:
- **synthetic**: Train on synthetic batch data (default)
- **real**: Train on real (non-synthetic) batch data
- **scenario_aware**: Train on synthetic data with scenario category as a feature

Users can select specific batches and provide a custom model name.
Training runs execute in background threads with status tracked in-memory.
"""

from __future__ import annotations

import hashlib
import logging
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from enum import Enum
from typing import Any

import numpy as np
import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.auth import User, require_role
from src.core.database import get_db
from src.models.bioprocess import Batch, ProcessData
from src.schemas.bioprocess import ApiResponse

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/training", tags=["training"])

_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="train")


# ---------------------------------------------------------------------------
# In-memory job store
# ---------------------------------------------------------------------------


class JobStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class TrainingJob(BaseModel):
    job_id: str
    model_type: str
    status: JobStatus = JobStatus.PENDING
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    started_at: datetime | None = None
    completed_at: datetime | None = None
    result: dict[str, Any] | None = None
    error: str | None = None
    config: dict[str, Any] = Field(default_factory=dict)


_jobs: dict[str, TrainingJob] = {}


# ---------------------------------------------------------------------------
# Request schemas
# ---------------------------------------------------------------------------


class TrainModelRequest(BaseModel):
    """Request body for triggering a model training job."""

    model_type: str = Field(
        ...,
        description="Model to train: titer, impurity, viability, downstream_yield",
        pattern=r"^(titer|impurity|viability|downstream_yield)$",
    )
    data_source: str = Field(
        default="synthetic",
        description="Data source: synthetic, real, or scenario_aware",
        pattern=r"^(synthetic|real|scenario_aware)$",
    )
    batch_ids: list[str] | None = Field(
        default=None,
        description="Specific batch IDs to train on. If None, uses all matching batches.",
    )
    scenarios: list[str] | None = Field(
        default=None,
        description="Filter synthetic batches by scenario (e.g. ['normal', 'spc_violation'])",
    )
    model_name: str | None = Field(
        default=None,
        description="Custom model name for MLflow registry. Auto-generated if not provided.",
    )
    n_trials: int = Field(default=10, ge=1, le=200, description="Optuna trials")
    test_size: float = Field(default=0.2, ge=0.05, le=0.5, description="Validation fraction")
    register_model: bool = Field(default=True, description="Register in MLflow if threshold met")


# ---------------------------------------------------------------------------
# Data loading
# ---------------------------------------------------------------------------


async def _load_training_data(
    db: AsyncSession,
    *,
    data_source: str,
    batch_ids: list[str] | None = None,
    scenarios: list[str] | None = None,
) -> tuple[pd.DataFrame, dict[str, str]]:
    """Load batch process data from the database.

    Returns (process_data_df, batch_scenario_map) where batch_scenario_map
    maps batch_id -> generation_scenario (or 'real' for non-synthetic).
    """
    # Build batch filter query
    batch_query = select(Batch.batch_id, Batch.generation_scenario, Batch.is_synthetic)

    if batch_ids:
        batch_query = batch_query.where(Batch.batch_id.in_(batch_ids))
    elif data_source == "real":
        batch_query = batch_query.where(Batch.is_synthetic.is_(False))
    else:
        # synthetic or scenario_aware
        batch_query = batch_query.where(Batch.is_synthetic.is_(True))
        if scenarios:
            batch_query = batch_query.where(Batch.generation_scenario.in_(scenarios))

    batch_result = await db.execute(batch_query)
    batch_rows = batch_result.all()

    if not batch_rows:
        source_label = "real" if data_source == "real" else "synthetic"
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"No {source_label} batch data found matching the criteria.",
        )

    valid_batch_ids = [r[0] for r in batch_rows]
    batch_scenario_map = {
        r[0]: (r[1] or "real") for r in batch_rows
    }

    # Load process data for selected batches
    result = await db.execute(
        select(
            ProcessData.batch_id,
            ProcessData.parameter_name,
            ProcessData.parameter_value,
            ProcessData.time,
        )
        .where(ProcessData.batch_id.in_(valid_batch_ids))
        .order_by(ProcessData.batch_id, ProcessData.time)
    )
    rows = result.all()

    if not rows:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Selected batches have no process data.",
        )

    df = pd.DataFrame(rows, columns=["batch_id", "parameter_name", "parameter_value", "time"])
    return df, batch_scenario_map


# ---------------------------------------------------------------------------
# Feature engineering
# ---------------------------------------------------------------------------


def _pivot_batch_features(
    df: pd.DataFrame,
    batch_scenario_map: dict[str, str],
    *,
    include_scenario: bool = False,
) -> pd.DataFrame:
    """Pivot raw process data into a feature matrix (one row per batch).

    When include_scenario=True, adds one-hot encoded scenario columns
    so the model can learn scenario-specific patterns.
    """
    # Aggregate per batch+parameter: mean, std, min, max, last
    agg = (
        df.groupby(["batch_id", "parameter_name"])["parameter_value"]
        .agg(["mean", "std", "min", "max", "last"])
        .reset_index()
    )

    pivoted = agg.pivot_table(
        index="batch_id",
        columns="parameter_name",
        values=["mean", "std", "min", "max", "last"],
    )
    pivoted.columns = [f"{stat}_{param}" for stat, param in pivoted.columns]
    pivoted = pivoted.reset_index()
    pivoted = pivoted.fillna(0.0)

    # Targets
    if "last_titer" in pivoted.columns:
        pivoted["final_titer_g_l"] = pivoted["last_titer"]
    else:
        pivoted["final_titer_g_l"] = 0.0

    if "last_DO" in pivoted.columns:
        pivoted["yield_pct"] = pivoted["last_DO"].clip(30, 95)
    else:
        pivoted["yield_pct"] = 70.0

    pivoted["hcp_ppm"] = (pivoted.get("std_temperature", pd.Series(0.1)) * 200 + 50).clip(10, 500)
    pivoted["aggregates_pct"] = (pivoted.get("mean_lactate", pd.Series(1.0)) * 0.5).clip(0.1, 10)
    rng = np.random.default_rng(42)
    pivoted["charge_variants_pct"] = rng.normal(15, 3, len(pivoted)).clip(5, 40)

    # Scenario metadata
    if include_scenario:
        pivoted["scenario"] = pivoted["batch_id"].map(batch_scenario_map).fillna("unknown")
        scenario_dummies = pd.get_dummies(pivoted["scenario"], prefix="scenario")
        pivoted = pd.concat([pivoted, scenario_dummies], axis=1)
        # Keep the raw scenario column for reference but drop from features later
    else:
        pivoted["scenario"] = pivoted["batch_id"].map(batch_scenario_map).fillna("unknown")

    # Checksum (must match verify_checksums algorithm)
    non_meta_cols = [c for c in pivoted.columns if c not in ("checksum", "scenario")]
    pivoted["checksum"] = pivoted.apply(
        lambda row: hashlib.sha256(
            "|".join(str(row[c]) for c in non_meta_cols).encode("utf-8")
        ).hexdigest(),
        axis=1,
    )

    return pivoted


# ---------------------------------------------------------------------------
# Training runner
# ---------------------------------------------------------------------------

# Columns that are never features
_TARGET_COLS = {"batch_id", "final_titer_g_l", "yield_pct", "hcp_ppm",
                "aggregates_pct", "charge_variants_pct", "checksum", "scenario"}


def _run_training(job: TrainingJob, feature_df: pd.DataFrame, raw_df: pd.DataFrame | None = None) -> None:
    """Execute the training pipeline synchronously (runs in a worker thread)."""
    job.status = JobStatus.RUNNING
    job.started_at = datetime.now(timezone.utc)

    try:
        # Pre-flight: verify MLflow tracking server is reachable
        from src.core.mlflow_config import _mlflow_server_reachable
        from src.core.config import get_settings

        settings = get_settings()
        if not _mlflow_server_reachable(settings.mlflow_tracking_uri):
            raise RuntimeError(
                f"MLflow tracking server is not reachable at {settings.mlflow_tracking_uri}. "
                "Ensure the MLflow service is running (docker compose up mlflow)."
            )

        model_type = job.model_type
        n_trials = job.config.get("n_trials", 10)
        test_size = job.config.get("test_size", 0.2)
        register_model = job.config.get("register_model", True)
        custom_name = job.config.get("model_name")
        job.config.get("data_source", "synthetic")

        # Build experiment name incorporating custom model name
        base_experiment = f"bioprocess/{model_type}"
        if custom_name:
            base_experiment = f"bioprocess/{custom_name}"

        feature_cols = [c for c in feature_df.columns if c not in _TARGET_COLS]

        if model_type == "titer":
            from src.modules.bioprocess.models.train_titer import train_titer_model

            result = train_titer_model(
                feature_df,
                target_column="final_titer_g_l",
                feature_columns=feature_cols,
                experiment_name=base_experiment,
                n_trials=n_trials,
                test_size=test_size,
                register_model=register_model,
            )

        elif model_type == "impurity":
            from src.modules.bioprocess.models.train_impurity import train_impurity_models

            result = train_impurity_models(
                feature_df,
                feature_columns=feature_cols,
                experiment_name=base_experiment,
                n_trials=n_trials,
                test_size=test_size,
                register_model=register_model,
            )

        elif model_type == "viability":
            from src.modules.bioprocess.models.train_viability import train_viability_model

            # Viability LSTM needs raw time-series with shape (timesteps, 4)
            # columns: VCD, glucose, lactate, viability — NOT the pivoted
            # feature matrix (which has one row per batch).
            if raw_df is None:
                raise ValueError("Raw process data is required for viability training")

            viability_params = ["VCD", "glucose", "lactate", "viability"]
            ts_frames: list[pd.DataFrame] = []
            for bid in raw_df["batch_id"].unique():
                batch_df = raw_df[raw_df["batch_id"] == bid]
                pivoted = batch_df.pivot_table(
                    index="time",
                    columns="parameter_name",
                    values="parameter_value",
                ).sort_index()
                # Keep only the 4 required columns (skip batch if missing any)
                if all(p in pivoted.columns for p in viability_params):
                    ts_frames.append(pivoted[viability_params])

            if not ts_frames:
                raise ValueError(
                    "No batches contain all required viability parameters: "
                    + ", ".join(viability_params)
                )

            # Concatenate all batches into a single time-series array
            combined = pd.concat(ts_frames, ignore_index=True).fillna(method="ffill").fillna(0.0)
            result = train_viability_model(
                combined.values.astype(np.float32),
                experiment_name=base_experiment,
                n_trials=min(n_trials, 20),
                register_model=register_model,
            )

        elif model_type == "downstream_yield":
            from src.modules.bioprocess.models.train_downstream import train_downstream_model

            result = train_downstream_model(
                feature_df,
                target_column="yield_pct",
                feature_columns=feature_cols,
                experiment_name=base_experiment,
                n_trials=n_trials,
                test_size=test_size,
                register_model=register_model,
            )
        else:
            raise ValueError(f"Unknown model type: {model_type}")

        # Serialize numpy types
        serialized: dict[str, Any] = {}
        for k, v in result.items():
            if isinstance(v, (np.floating, np.integer)):
                serialized[k] = float(v)
            elif isinstance(v, dict):
                serialized[k] = {
                    sk: float(sv) if isinstance(sv, (np.floating, np.integer)) else sv
                    for sk, sv in v.items()
                }
            else:
                serialized[k] = v

        job.result = serialized
        job.status = JobStatus.COMPLETED
        job.completed_at = datetime.now(timezone.utc)
        logger.info("Training job %s completed: %s", job.job_id, serialized)

    except Exception as exc:
        job.status = JobStatus.FAILED
        job.completed_at = datetime.now(timezone.utc)
        job.error = str(exc)
        logger.exception("Training job %s failed", job.job_id)


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@router.post("/jobs", response_model=ApiResponse)
async def start_training_job(
    body: TrainModelRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role("admin")),
) -> ApiResponse:
    """Start a model training job (admin only).

    Supports three data source modes:
    - synthetic: Train on synthetic batch data (optionally filtered by scenario)
    - real: Train on real (non-synthetic) batch data
    - scenario_aware: Train on synthetic data with scenario one-hot features
    """
    # Check for already-running job of same model type
    for j in _jobs.values():
        if j.model_type == body.model_type and j.status in (JobStatus.PENDING, JobStatus.RUNNING):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"A {body.model_type} training job is already running (job_id={j.job_id})",
            )

    # Load data
    raw_df, batch_scenario_map = await _load_training_data(
        db,
        data_source=body.data_source,
        batch_ids=body.batch_ids,
        scenarios=body.scenarios,
    )

    # Pivot into features
    include_scenario = body.data_source == "scenario_aware"
    feature_df = _pivot_batch_features(raw_df, batch_scenario_map, include_scenario=include_scenario)

    if len(feature_df) < 5:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Need at least 5 batches for training, found {len(feature_df)}.",
        )

    # Build scenario summary for the job config
    scenario_counts = {}
    if "scenario" in feature_df.columns:
        scenario_counts = feature_df["scenario"].value_counts().to_dict()

    job = TrainingJob(
        job_id=str(uuid.uuid4()),
        model_type=body.model_type,
        config={
            "n_trials": body.n_trials,
            "test_size": body.test_size,
            "register_model": body.register_model,
            "model_name": body.model_name,
            "data_source": body.data_source,
            "training_batches": len(feature_df),
            "scenario_counts": scenario_counts,
            "selected_batch_ids": body.batch_ids,
            "selected_scenarios": body.scenarios,
        },
    )
    _jobs[job.job_id] = job

    # Drop scenario column before training (it's metadata, not a feature)
    # unless scenario_aware mode where dummies are already added
    if not include_scenario and "scenario" in feature_df.columns:
        feature_df = feature_df.drop(columns=["scenario"])

    # For scenario_aware, drop the raw scenario column (keep dummies)
    if include_scenario and "scenario" in feature_df.columns:
        feature_df = feature_df.drop(columns=["scenario"])

    _executor.submit(_run_training, job, feature_df, raw_df)

    return ApiResponse(success=True, data=job.model_dump(mode="json"))


@router.get("/jobs", response_model=ApiResponse)
async def list_training_jobs(
    current_user: User = Depends(require_role("analyst")),
) -> ApiResponse:
    """List all training jobs (most recent first)."""
    jobs = sorted(_jobs.values(), key=lambda j: j.created_at, reverse=True)
    return ApiResponse(success=True, data=[j.model_dump(mode="json") for j in jobs])


@router.get("/jobs/{job_id}", response_model=ApiResponse)
async def get_training_job(
    job_id: str,
    current_user: User = Depends(require_role("analyst")),
) -> ApiResponse:
    """Get status and results of a specific training job."""
    job = _jobs.get(job_id)
    if not job:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Training job {job_id} not found",
        )
    return ApiResponse(success=True, data=job.model_dump(mode="json"))


@router.get("/batches", response_model=ApiResponse)
async def list_available_batches(
    data_source: str = "synthetic",
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role("analyst")),
) -> ApiResponse:
    """List batches available for training, grouped by scenario."""
    query = select(
        Batch.batch_id,
        Batch.product,
        Batch.is_synthetic,
        Batch.generation_scenario,
        Batch.start_date,
    )

    if data_source == "real":
        query = query.where(Batch.is_synthetic.is_(False))
    else:
        query = query.where(Batch.is_synthetic.is_(True))

    query = query.order_by(Batch.start_date.desc())
    result = await db.execute(query)
    rows = result.all()

    batches = [
        {
            "batch_id": r[0],
            "product": r[1],
            "is_synthetic": r[2],
            "scenario": r[3] or "real",
            "start_date": r[4].isoformat() if r[4] else None,
        }
        for r in rows
    ]

    return ApiResponse(success=True, data=batches)


@router.get("/models", response_model=ApiResponse)
async def list_model_info(
    current_user: User = Depends(require_role("analyst")),
) -> ApiResponse:
    """Return metadata about available model types and their configs."""
    models = [
        {
            "model_type": "titer",
            "name": "Titer Predictor",
            "algorithm": "XGBoost Regressor",
            "metric": "R²",
            "threshold": 0.85,
            "description": "Predicts final titer (g/L) from in-process parameters",
        },
        {
            "model_type": "impurity",
            "name": "Impurity Classifier",
            "algorithm": "Random Forest",
            "metric": "Accuracy",
            "threshold": 0.90,
            "description": "Classifies HCP, aggregates, and charge variant risk levels",
        },
        {
            "model_type": "viability",
            "name": "Viability Trajectory",
            "algorithm": "LSTM (PyTorch)",
            "metric": "R²",
            "threshold": 0.80,
            "description": "Forecasts cell viability trajectory over 48 hours",
        },
        {
            "model_type": "downstream_yield",
            "name": "Downstream Yield",
            "algorithm": "LightGBM Regressor",
            "metric": "R²",
            "threshold": 0.75,
            "description": "Predicts chromatography step yield percentage",
        },
    ]
    return ApiResponse(success=True, data=models)


@router.get("/mlflow-status", response_model=ApiResponse)
async def mlflow_status(
    current_user: User = Depends(require_role("analyst")),
) -> ApiResponse:
    """Check whether the MLflow tracking server is reachable."""
    from src.core.mlflow_config import _mlflow_server_reachable
    from src.core.config import get_settings

    settings = get_settings()
    reachable = _mlflow_server_reachable(settings.mlflow_tracking_uri)
    return ApiResponse(
        success=True,
        data={
            "reachable": reachable,
            "tracking_uri": settings.mlflow_tracking_uri,
        },
    )
