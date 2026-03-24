"""Bioprocess API endpoints — /api/v1/bioprocess/*.

Endpoint stubs are defined here; full implementations will be added in M1.5.
"""

import asyncio
import json
import logging
from datetime import datetime, timedelta, timezone

import pandas as pd

from fastapi import APIRouter, Depends, HTTPException, Query, Request, WebSocket, WebSocketDisconnect, status
from jose import JWTError, jwt as jose_jwt
from kafka import KafkaConsumer as _KafkaConsumer
from kafka.errors import KafkaError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.auth import User, get_current_user, require_role
from src.core.audit import AuditLogger
from src.core.config import get_settings
from src.core.database import get_db
from src.core.rate_limit import rate_limit
from src.modules.bioprocess.analytics.batch_analyzer import BatchAnalyzer
from src.modules.bioprocess.analytics.exceptions import (
    AlignmentError,
    BatchNotFoundError,
    DatabaseConnectionError,
    DataIntegrityError,
    InsufficientDataError,
    InvalidParameterError,
)
from src.models.bioprocess import Batch, ProcessData
from src.modules.bioprocess.models.feature_engineering import FeatureEngineer
from src.modules.bioprocess.models.impurity_classifier import ImpurityClassifier
from src.modules.bioprocess.models.model_monitor import ModelMonitor
from src.modules.bioprocess.models.titer_predictor import TiterPredictor
from src.modules.bioprocess.models.utils.input_validator import InputValidator, OutlierInputError
from src.modules.bioprocess.models.downstream_yield import DownstreamYieldModel
from src.modules.bioprocess.models.viability_trajectory import ViabilityTrajectoryModel
from src.schemas.predictive_models import (
    DownstreamYieldRequest,
    ImpurityClassificationRequest,
    ViabilityForecastRequest,
    InsufficientDataError as SchemaInsufficientDataError,
)
from src.schemas.bioprocess import (
    ApiResponse,
    BatchComparisonRequest,
    BatchComparisonResponse,
    BatchDetailResponse,
    BatchSummary,
    CorrelationRequest,
    DeviationScoreRequest,
    GoldenBatchRequest,
    MVARequest,
    PaginationMeta,
    ParameterStats,
    SPCChartRequest,
    TiterPredictionRequest,
    TiterPredictionResponse,
)

router = APIRouter(prefix="/bioprocess", tags=["bioprocess"])

logger = logging.getLogger(__name__)


@router.get("/batches", response_model=ApiResponse)
async def list_batches(
    facility: str | None = None,
    product: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    status: str | None = None,
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=100, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ApiResponse:
    """List batches with optional filters and pagination."""
    # Build dynamic WHERE clause
    conditions = []

    if facility is not None:
        conditions.append(Batch.facility == facility)

    if product is not None:
        conditions.append(Batch.product == product)

    if status is not None:
        conditions.append(Batch.quality_status == status)

    if start_date is not None:
        try:
            parsed_start = datetime.fromisoformat(start_date)
        except (ValueError, TypeError):
            raise HTTPException(
                status_code=422,
                detail=f"Invalid ISO-8601 start_date: {start_date}",
            )
        conditions.append(Batch.start_date >= parsed_start)

    if end_date is not None:
        try:
            parsed_end = datetime.fromisoformat(end_date)
        except (ValueError, TypeError):
            raise HTTPException(
                status_code=422,
                detail=f"Invalid ISO-8601 end_date: {end_date}",
            )
        conditions.append(Batch.start_date <= parsed_end)

    # COUNT query for total matching rows
    count_stmt = select(func.count()).select_from(Batch)
    if conditions:
        count_stmt = count_stmt.where(*conditions)
    total_result = await db.execute(count_stmt)
    total = total_result.scalar_one()

    # SELECT with ORDER BY, OFFSET, LIMIT
    offset = (page - 1) * limit
    query_stmt = select(Batch).order_by(Batch.start_date.desc()).offset(offset).limit(limit)
    if conditions:
        query_stmt = query_stmt.where(*conditions)
    result = await db.execute(query_stmt)
    rows = result.scalars().all()

    # Map ORM rows to Pydantic BatchSummary
    summaries = [BatchSummary.model_validate(row, from_attributes=True) for row in rows]

    return ApiResponse(
        success=True,
        data=summaries,
        meta=PaginationMeta(total=total, page=page, limit=limit),
    )


@router.delete("/batches/{batch_id}", response_model=ApiResponse)
async def delete_batch(
    batch_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role("admin")),
) -> ApiResponse:
    """Delete a batch and its process data. Requires admin role."""
    from sqlalchemy import delete as sa_delete

    batch = await db.get(Batch, batch_id)
    if batch is None:
        raise BatchNotFoundError(batch_id)

    # Delete process_data first (FK dependency), then the batch
    await db.execute(
        sa_delete(ProcessData).where(ProcessData.batch_id == batch_id)
    )
    await db.execute(
        sa_delete(Batch).where(Batch.batch_id == batch_id)
    )

    return ApiResponse(success=True, data={"batch_id": batch_id, "deleted": True})


@router.get("/batches/{batch_id}", response_model=ApiResponse)
async def get_batch_details(
    batch_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ApiResponse:
    """Get detailed batch information including process parameter summary."""
    batch = await db.get(Batch, batch_id)
    if batch is None:
        raise BatchNotFoundError(batch_id)

    # Aggregate ProcessData stats per parameter using DB-level functions
    stats_stmt = (
        select(
            ProcessData.parameter_name,
            func.min(ProcessData.parameter_value).label("min"),
            func.max(ProcessData.parameter_value).label("max"),
            func.avg(ProcessData.parameter_value).label("mean"),
            func.stddev(ProcessData.parameter_value).label("std"),
            func.count(ProcessData.parameter_value).label("count"),
            ProcessData.unit,
        )
        .where(ProcessData.batch_id == batch_id)
        .group_by(ProcessData.parameter_name, ProcessData.unit)
    )
    stats_result = await db.execute(stats_stmt)
    stats_rows = stats_result.all()

    parameter_summary: dict[str, ParameterStats] = {}
    for row in stats_rows:
        parameter_summary[row.parameter_name] = ParameterStats(
            min=row.min,
            max=row.max,
            mean=row.mean,
            std=row.std if row.std is not None else 0.0,
            count=row.count,
            unit=row.unit,
        )

    detail = BatchDetailResponse.model_validate(batch, from_attributes=True)
    detail.parameter_summary = parameter_summary

    return ApiResponse(success=True, data=detail)


@router.get("/batches/{batch_id}/process-data", response_model=ApiResponse)
async def get_process_data(
    batch_id: str,
    parameter: str | None = None,
    limit: int = Query(default=5000, ge=1, le=50000),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ApiResponse:
    """Return time-series process data for a batch, optionally filtered by parameter."""
    # Verify batch exists
    batch = await db.get(Batch, batch_id)
    if batch is None:
        raise BatchNotFoundError(batch_id)

    stmt = (
        select(
            ProcessData.time,
            ProcessData.batch_id,
            ProcessData.parameter_name,
            ProcessData.parameter_value,
            ProcessData.unit,
        )
        .where(ProcessData.batch_id == batch_id)
        .order_by(ProcessData.time)
        .limit(limit)
    )
    if parameter is not None:
        stmt = stmt.where(ProcessData.parameter_name == parameter)

    result = await db.execute(stmt)
    rows = result.all()

    data = [
        {
            "time": row.time.isoformat(),
            "batch_id": row.batch_id,
            "parameter_name": row.parameter_name,
            "parameter_value": row.parameter_value,
            "unit": row.unit,
        }
        for row in rows
    ]
    return ApiResponse(success=True, data=data)


@router.post("/batches/predict-titer", response_model=ApiResponse)
async def predict_batch_titer(
    request: TiterPredictionRequest,
    http_request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role("analyst")),
) -> ApiResponse:
    """Predict final titer for an in-progress batch.

    Validates batch state, builds features, runs TiterPredictor, and
    creates a GMP audit log entry.
    """
    batch_id = request.batch_id

    # Step 1: Validate batch exists
    batch = await db.get(Batch, batch_id)
    if batch is None:
        raise BatchNotFoundError(batch_id)

    # Step 2: Validate batch is in-progress
    if batch.quality_status != "pending" or batch.end_date is not None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Batch {batch_id} is not in-progress. Status: {batch.quality_status}",
        )

    # Step 3: Query process data up to prediction_day cutoff
    cutoff = batch.start_date + timedelta(days=request.prediction_day)
    stmt = (
        select(ProcessData)
        .where(ProcessData.batch_id == batch_id)
        .where(ProcessData.time <= cutoff)
        .order_by(ProcessData.time)
    )
    result = await db.execute(stmt)
    process_rows = result.scalars().all()

    if not process_rows:
        raise InsufficientDataError(
            operation="titer_prediction",
            required=1,
            available=0,
        )

    # Step 4: Build feature DataFrame from process data
    feature_engineer = FeatureEngineer(db_session=db)
    try:
        feature_vector = await feature_engineer.engineer_features(
            batch_id=batch_id,
            up_to_day=request.prediction_day,
        )
    except InsufficientDataError:
        raise
    except Exception as exc:
        logger.warning("Feature engineering failed for batch %s: %s", batch_id, exc)
        raise InsufficientDataError(
            operation="titer_prediction",
            required=10,
            available=0,
        ) from exc

    features_df = pd.DataFrame([feature_vector.features])

    # Step 5: Run TiterPredictor
    try:
        predictor = TiterPredictor()
        prediction = predictor.predict(features_df)
    except Exception as exc:
        logger.error("TiterPredictor failed for batch %s: %s", batch_id, exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Prediction model is temporarily unavailable",
        ) from exc

    # Step 6: Create audit log entry
    audit_logger = AuditLogger(db)
    ip_address = http_request.client.host if http_request.client else None
    await audit_logger.create_entry(
        action="titer_prediction",
        entity_type="batch",
        entity_id=batch_id,
        user_id=current_user.username,
        details={
            "prediction_day": request.prediction_day,
            "predicted_titer_g_l": prediction["predicted_titer_g_l"],
            "model_version": prediction["model_version"],
        },
        ip_address=ip_address,
    )
    await db.commit()

    # Step 7: Return response
    response = TiterPredictionResponse(
        predicted_titer_g_l=prediction["predicted_titer_g_l"],
        confidence_interval_90=prediction["confidence_interval_90"] or (0.0, 0.0),
        model_version=prediction["model_version"],
        feature_importances=prediction.get("feature_importances"),
    )
    return ApiResponse(success=True, data=response.model_dump())


@router.post("/batches/predict-viability", response_model=ApiResponse)
async def predict_viability(
    request: ViabilityForecastRequest,
    http_request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role("analyst")),
) -> ApiResponse:
    """Forecast viability trajectory using ViabilityTrajectoryModel (LSTM).

    Delegates to ViabilityTrajectoryModel.forecast(), creates an audit log
    entry, and returns the forecast with alert status.
    """
    batch_id = request.batch_id

    # Step 1: Validate batch exists
    batch = await db.get(Batch, batch_id)
    if batch is None:
        raise BatchNotFoundError(batch_id)

    # Step 2: Run viability forecast via ViabilityTrajectoryModel
    model = ViabilityTrajectoryModel(db_session=db)
    try:
        forecast_result = await model.forecast(
            batch_id=batch_id,
            current_day=request.current_day,
            forecast_hours=request.forecast_hours,
        )
    except SchemaInsufficientDataError as exc:
        raise InsufficientDataError(
            operation="viability_prediction",
            required=exc.required,
            available=exc.available,
        ) from exc
    except ValueError as exc:
        logger.warning("Viability forecast failed for batch %s: %s", batch_id, exc)
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    except Exception as exc:
        logger.error("ViabilityTrajectoryModel failed for batch %s: %s", batch_id, exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Viability prediction model is temporarily unavailable",
        ) from exc

    # Step 3: Create audit log entry
    audit_logger = AuditLogger(db)
    ip_address = http_request.client.host if http_request.client else None
    await audit_logger.create_entry(
        action="viability_prediction",
        entity_type="batch",
        entity_id=batch_id,
        user_id=current_user.username,
        details={
            "current_day": request.current_day,
            "forecast_hours": request.forecast_hours,
            "alert_triggered": forecast_result["alert_triggered"],
            "alert_time": forecast_result["alert_time"],
            "model_version": forecast_result["model_version"],
        },
        ip_address=ip_address,
    )
    await db.commit()

    # Step 4: Build and return response
    response_data = {
        "forecast": forecast_result["forecast"],
        "alert_triggered": forecast_result["alert_triggered"],
        "alert_time": forecast_result["alert_time"],
        "forecast_horizon_hours": forecast_result["forecast_horizon_hours"],
        "model_name": "ViabilityTrajectoryModel",
        "model_version": forecast_result["model_version"],
        "batch_id": batch_id,
    }
    return ApiResponse(success=True, data=response_data)


@router.post("/batches/classify-impurity", response_model=ApiResponse)
async def classify_impurity(
    request: ImpurityClassificationRequest,
    http_request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role("analyst")),
) -> ApiResponse:
    """Classify batch impurity levels using ImpurityClassifier (Random Forest).

    Runs FeatureEngineer to build feature vector, validates via InputValidator,
    then calls ImpurityClassifier.classify() to produce accept/reject decision.
    """
    batch_id = request.batch_id

    # Step 1: Validate batch exists
    batch = await db.get(Batch, batch_id)
    if batch is None:
        raise BatchNotFoundError(batch_id)

    # Step 2: Engineer features
    feature_engineer = FeatureEngineer(db_session=db)
    try:
        feature_vector = await feature_engineer.engineer_features(
            batch_id=batch_id,
            up_to_day=request.prediction_day,
        )
    except InsufficientDataError:
        raise
    except Exception as exc:
        logger.warning("Feature engineering failed for batch %s: %s", batch_id, exc)
        raise InsufficientDataError(
            operation="impurity_classification",
            required=10,
            available=0,
        ) from exc

    # Step 3: Validate features via InputValidator
    validator = InputValidator()
    try:
        validator.validate_dict(feature_vector.features)
    except OutlierInputError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Outlier input detected: {exc}",
        ) from exc

    # Step 4: Classify impurity
    features_df = pd.DataFrame([feature_vector.features])
    try:
        classifier = ImpurityClassifier()
        result = classifier.classify(features_df)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    except Exception as exc:
        logger.error("ImpurityClassifier failed for batch %s: %s", batch_id, exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Impurity classification model is temporarily unavailable",
        ) from exc

    # Step 5: Create audit log entry
    audit_logger = AuditLogger(db)
    ip_address = http_request.client.host if http_request.client else None
    await audit_logger.create_entry(
        action="impurity_classification",
        entity_type="batch",
        entity_id=batch_id,
        user_id=current_user.username,
        details={
            "prediction_day": request.prediction_day,
            "classification": result["classification"],
            "confidence": result["confidence"],
            "impurity_predictions": result["impurity_predictions"],
            "model_version": result["model_version"],
        },
        ip_address=ip_address,
    )
    await db.commit()

    # Step 6: Return response
    response_data = {
        "classification": result["classification"],
        "confidence": result["confidence"],
        "impurity_predictions": result["impurity_predictions"],
        "model_name": "ImpurityClassifier",
        "model_version": result["model_version"],
        "batch_id": batch_id,
    }
    return ApiResponse(success=True, data=response_data)


@router.post("/batches/predict-downstream-yield", response_model=ApiResponse)
async def predict_downstream_yield(
    request: DownstreamYieldRequest,
    http_request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role("analyst")),
) -> ApiResponse:
    """Predict chromatography step yield using DownstreamYieldModel (GBM).

    Runs FeatureEngineer to build feature vector, validates via InputValidator,
    then calls DownstreamYieldModel.predict_yield() to produce yield prediction.
    """
    batch_id = request.batch_id

    # Step 1: Validate batch exists
    batch = await db.get(Batch, batch_id)
    if batch is None:
        raise BatchNotFoundError(batch_id)

    # Step 2: Engineer features
    feature_engineer = FeatureEngineer(db_session=db)
    try:
        feature_vector = await feature_engineer.engineer_features(
            batch_id=batch_id,
            up_to_day=request.prediction_day,
        )
    except InsufficientDataError:
        raise
    except Exception as exc:
        logger.warning("Feature engineering failed for batch %s: %s", batch_id, exc)
        raise InsufficientDataError(
            operation="downstream_yield_prediction",
            required=10,
            available=0,
        ) from exc

    # Step 3: Validate features via InputValidator
    validator = InputValidator()
    try:
        validator.validate_dict(feature_vector.features)
    except OutlierInputError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Outlier input detected: {exc}",
        ) from exc

    # Step 4: Predict downstream yield
    features_df = pd.DataFrame([feature_vector.features])
    try:
        model = DownstreamYieldModel()
        result = model.predict_yield(features_df)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    except Exception as exc:
        logger.error("DownstreamYieldModel failed for batch %s: %s", batch_id, exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Downstream yield prediction model is temporarily unavailable",
        ) from exc

    # Step 5: Create audit log entry
    audit_logger = AuditLogger(db)
    ip_address = http_request.client.host if http_request.client else None
    await audit_logger.create_entry(
        action="downstream_yield_prediction",
        entity_type="batch",
        entity_id=batch_id,
        user_id=current_user.username,
        details={
            "prediction_day": request.prediction_day,
            "predicted_yield_pct": result["predicted_yield_pct"],
            "confidence_interval_90": result["confidence_interval_90"],
            "risk_level": result["risk_level"],
            "model_version": result["model_version"],
        },
        ip_address=ip_address,
    )
    await db.commit()

    # Step 6: Return response
    response_data = {
        "predicted_yield_pct": result["predicted_yield_pct"],
        "confidence_interval_90": result["confidence_interval_90"],
        "risk_level": result["risk_level"],
        "model_name": "DownstreamYieldModel",
        "model_version": result["model_version"],
        "batch_id": batch_id,
    }
    return ApiResponse(success=True, data=response_data)


@router.get("/batches/{batch_id}/comparison", response_model=ApiResponse)
async def compare_batch(
    batch_id: str,
    reference_batches: list[str] | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ApiResponse:
    """Compare batch against reference batches."""
    audit_logger = AuditLogger(db)
    analyzer = BatchAnalyzer(db, audit_logger)

    # Verify target batch exists
    batch = await db.get(Batch, batch_id)
    if batch is None:
        raise BatchNotFoundError(batch_id)

    # Auto-select golden batch if no references provided
    if reference_batches is None:
        # Query all released batches as candidates
        released_stmt = select(Batch.batch_id).where(Batch.quality_status == "released")
        released_result = await db.execute(released_stmt)
        candidate_ids = [row[0] for row in released_result.all()]

        if len(candidate_ids) < 2:
            # Not enough released batches for golden batch identification
            response = BatchComparisonResponse(
                batch_id=batch_id,
                reference_batches=[],
                aligned_timeseries={},
                deviation_scores={},
                alignment_method="interpolation",
            )
            return ApiResponse(success=True, data=response)

        golden_result = await analyzer.identify_golden_batch(candidate_batches=candidate_ids)
        reference_batches = [golden_result.golden_batch_id]

    # Build full list of batch IDs for comparison
    all_batch_ids = [batch_id] + [ref for ref in reference_batches if ref != batch_id]

    metrics = ["pH", "DO", "temperature", "glucose", "lactate", "VCD"]

    comparison_result = await analyzer.compare_batches(
        batch_ids=all_batch_ids,
        metrics=metrics,
        reference_batch=reference_batches[0],
    )

    response = BatchComparisonResponse(
        batch_id=batch_id,
        reference_batches=reference_batches,
        aligned_timeseries=comparison_result.aligned_data.to_dict(orient="split"),
        deviation_scores=comparison_result.deviation_scores,
        alignment_method=comparison_result.alignment_method,
    )

    return ApiResponse(success=True, data=response)



@router.post("/batches/compare", response_model=ApiResponse)
@rate_limit(max_requests=100, window_seconds=60)
async def compare_batches(
    request: BatchComparisonRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    http_request: Request = None,
) -> ApiResponse:
    """Compare multiple batches across key process parameters.
    
    Performs time-series alignment and calculates deviation scores for 2-20 batches.
    Requires authentication. Rate limited to 100 requests/minute per user.
    
    Args:
        request: BatchComparisonRequest with batch_ids, metrics, reference_batch, alignment_method
        db: Database session dependency
        current_user: Authenticated user from JWT token
        http_request: FastAPI request object for IP address extraction
    
    Returns:
        ApiResponse with ComparisonResult containing aligned data and deviation scores
    
    Raises:
        HTTPException 404: If any batch_id does not exist
        HTTPException 422: If validation fails or alignment fails
        HTTPException 429: If rate limit exceeded (100 requests/minute per user)
        HTTPException 500: If unexpected error occurs
    
    Requirements: 1.1-1.10, 11.1, 11.2, 11.3, 11.8
    """
    
    try:
        # Initialize audit logger and batch analyzer
        audit_logger = AuditLogger(db)
        analyzer = BatchAnalyzer(db, audit_logger)
        
        # Extract IP address for audit logging
        ip_address = None
        if http_request:
            ip_address = http_request.client.host if http_request.client else None
        
        # Perform batch comparison
        result = await analyzer.compare_batches(
            batch_ids=request.batch_ids,
            metrics=request.metrics,
            reference_batch=request.reference_batch,
            alignment_method=request.alignment_method,
            user_id=current_user.username,
            ip_address=ip_address,
        )
        
        # Convert result to JSON-serializable format
        response_data = {
            "aligned_data": result.aligned_data.to_dict(orient="split"),
            "reference_batch": result.reference_batch,
            "deviation_scores": result.deviation_scores,
            "alignment_method": result.alignment_method,
            "timestamp": result.timestamp,
        }
        
        return ApiResponse(
            success=True,
            data=response_data,
            meta=None,
        )
        
    except BatchNotFoundError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e),
        )
    except (ValueError, AlignmentError, InsufficientDataError, InvalidParameterError) as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(e),
        )
    except DataIntegrityError:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="A data integrity violation was detected. The operation has been blocked.",
        )
    except DatabaseConnectionError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable. Please retry later.",
        )
    except Exception:
        # Log unexpected errors but don't expose internal details
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An unexpected error occurred during batch comparison",
        )


@router.post("/batches/golden", response_model=ApiResponse)
async def identify_golden_batch(
    request: GoldenBatchRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    http_request: Request = None,
) -> ApiResponse:
    """Identify the optimal golden batch from candidates based on quality criteria.
    
    Scores and ranks batches using composite quality metrics to identify the best
    reference batch. Only released batches with complete quality metrics are considered.
    Requires 'analyst' or 'approver' role.
    
    Args:
        request: GoldenBatchRequest with candidate_batches and optional quality_criteria
        db: Database session dependency
        current_user: Authenticated user with analyst or approver role
        http_request: FastAPI request object for IP address extraction
    
    Returns:
        ApiResponse with GoldenBatchResult containing golden_batch_id, scores, and criteria
    
    Raises:
        HTTPException 403: If user lacks analyst or approver role
        HTTPException 404: If any batch_id does not exist
        HTTPException 422: If validation fails (< 2 candidates, invalid criteria weights)
        HTTPException 500: If unexpected error occurs
    
    Requirements: 2.1-2.10, 11.4, 11.5, 11.6
    """
    # Check for analyst or approver role
    if "analyst" not in current_user.roles and "approver" not in current_user.roles and "admin" not in current_user.roles:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Insufficient permissions. Requires 'analyst' or 'approver' role.",
        )
    
    try:
        # Initialize audit logger and batch analyzer
        audit_logger = AuditLogger(db)
        analyzer = BatchAnalyzer(db, audit_logger)
        
        # Extract IP address for audit logging
        if http_request:
            pass
        
        # Perform golden batch identification
        result = await analyzer.identify_golden_batch(
            candidate_batches=request.candidate_batches,
            quality_criteria=request.quality_criteria,
        )
        
        # Convert result to JSON-serializable format
        response_data = {
            "golden_batch_id": result.golden_batch_id,
            "scores": result.scores,
            "criteria_weights": result.criteria_weights,
            "individual_scores": result.individual_scores,
            "timestamp": result.timestamp,
        }
        
        return ApiResponse(
            success=True,
            data=response_data,
            meta=None,
        )
        
    except BatchNotFoundError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e),
        )
    except (ValueError, InvalidParameterError) as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(e),
        )
    except DataIntegrityError:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="A data integrity violation was detected. The operation has been blocked.",
        )
    except DatabaseConnectionError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable. Please retry later.",
        )
    except Exception:
        # Log unexpected errors but don't expose internal details
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An unexpected error occurred during golden batch identification",
        )


@router.post("/batches/{batch_id}/mva", response_model=ApiResponse)
async def multivariate_analysis(
    batch_id: str,
    request: MVARequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    http_request: Request = None,
) -> ApiResponse:
    """Perform multivariate analysis (PCA/PLS) on batch data.

    Performs Principal Component Analysis (PCA) and optionally Partial Least Squares (PLS)
    regression on process parameters to identify key drivers and relationships.
    Requires authentication.

    Args:
        batch_id: Batch identifier from URL path
        request: MVARequest with variables, n_components, include_pls, target_variable
        db: Database session dependency
        current_user: Authenticated user from JWT token
        http_request: FastAPI request object for IP address extraction

    Returns:
        ApiResponse with MVAResults containing PCA scores, loadings, explained variance,
        and optional PLS coefficients

    Raises:
        HTTPException 404: If batch_id does not exist
        HTTPException 422: If validation fails (insufficient data, invalid parameters)
        HTTPException 500: If unexpected error occurs

    Requirements: 3.1-3.10
    """
    try:
        # Initialize audit logger and batch analyzer
        audit_logger = AuditLogger(db)
        analyzer = BatchAnalyzer(db, audit_logger)

        # Extract IP address for audit logging
        if http_request:
            pass

        # Perform multivariate analysis
        result = await analyzer.multivariate_analysis(
            batch_id=batch_id,
            variables=request.variables,
            n_components=request.n_components,
            include_pls=request.include_pls,
            target_variable=request.target_variable,
        )

        # Result is already JSON-serializable (lists instead of numpy arrays)
        response_data = {
            "pca_scores": result.pca_scores,
            "pca_loadings": result.pca_loadings,
            "explained_variance": result.explained_variance,
            "pls_coefficients": result.pls_coefficients,
            "feature_names": result.feature_names,
            "timestamp": result.timestamp,
        }

        return ApiResponse(
            success=True,
            data=response_data,
            meta=None,
        )

    except BatchNotFoundError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e),
        )
    except (ValueError, InsufficientDataError, InvalidParameterError) as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(e),
        )
    except DataIntegrityError:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="A data integrity violation was detected. The operation has been blocked.",
        )
    except DatabaseConnectionError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable. Please retry later.",
        )
    except Exception:
        # Log unexpected errors but don't expose internal details
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An unexpected error occurred during multivariate analysis",
        )


@router.post("/batches/{batch_id}/deviation", response_model=ApiResponse)
async def calculate_deviation_score(
    batch_id: str,
    request: DeviationScoreRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    http_request: Request = None,
) -> ApiResponse:
    """Calculate deviation score for a batch against a reference batch.

    Calculates normalized Euclidean distance in multivariate space between the target
    batch and a reference batch. Returns overall deviation score (0-100) with per-parameter
    breakdown and classification levels:
    - 0-10: Within ±2σ of reference (acceptable)
    - 10-30: Moderate deviation (investigate)
    - 30+: Significant deviation (action required)

    Requires authentication.

    Args:
        batch_id: Batch identifier from URL path (batch to evaluate)
        request: DeviationScoreRequest with reference_batch and optional variables
        db: Database session dependency
        current_user: Authenticated user from JWT token
        http_request: FastAPI request object for IP address extraction

    Returns:
        ApiResponse with deviation scores including:
        - overall_score: Composite deviation score (0-100)
        - deviation_level: Classification ('acceptable', 'moderate', 'significant')
        - Per-parameter scores and levels

    Raises:
        HTTPException 404: If batch_id or reference_batch does not exist
        HTTPException 422: If validation fails or alignment fails
        HTTPException 500: If unexpected error occurs

    Requirements: 4.1-4.10
    """
    try:
        # Initialize audit logger and batch analyzer
        audit_logger = AuditLogger(db)
        analyzer = BatchAnalyzer(db, audit_logger)

        # Extract IP address for audit logging
        if http_request:
            pass

        # Calculate deviation score
        result = await analyzer.calculate_deviation_score(
            batch_id=batch_id,
            reference_batch=request.reference_batch,
            variables=request.variables,
        )

        # Result is already JSON-serializable dict
        return ApiResponse(
            success=True,
            data=result,
            meta=None,
        )

    except BatchNotFoundError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e),
        )
    except (ValueError, AlignmentError, InsufficientDataError, InvalidParameterError) as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(e),
        )
    except DataIntegrityError:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="A data integrity violation was detected. The operation has been blocked.",
        )
    except DatabaseConnectionError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable. Please retry later.",
        )
    except Exception:
        # Log unexpected errors but don't expose internal details
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An unexpected error occurred during deviation score calculation",
        )



@router.post("/batches/{batch_id}/spc", response_model=ApiResponse)
async def generate_spc_chart(
    batch_id: str,
    request: SPCChartRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    http_request: Request = None,
) -> ApiResponse:
    """Generate Statistical Process Control chart with Western Electric rules.

    Creates an SPC chart for a specified process parameter with control limits
    (UCL, LCL, center line) and detects violations using all 8 Western Electric rules.
    Returns interactive Plotly figure JSON with violation markers.

    Requires authentication.

    Args:
        batch_id: Batch identifier from URL path
        request: SPCChartRequest with parameter_name and optional reference_limits
        db: Database session dependency
        current_user: Authenticated user from JWT token
        http_request: FastAPI request object for IP address extraction

    Returns:
        ApiResponse with SPCChartResult containing:
        - figure: Plotly figure JSON
        - control_limits: UCL, LCL, center_line, sigma
        - violations: List of detected Western Electric rule violations
        - data_points: Number of data points in chart
        - parameter_name: Process parameter name
        - batch_id: Batch identifier

    Raises:
        HTTPException 404: If batch_id does not exist
        HTTPException 422: If insufficient data points (< 20) or validation fails
        HTTPException 500: If unexpected error occurs

    Requirements: 5.1-5.15
    """
    try:
        # Import SPCChartGenerator and ControlLimits
        from src.modules.bioprocess.analytics.spc import SPCChartGenerator, ControlLimits

        # Initialize audit logger and SPC generator
        audit_logger = AuditLogger(db)
        spc_generator = SPCChartGenerator(audit_logger)

        # Extract IP address for audit logging
        if http_request:
            pass

        # Query process data for the specified parameter
        from sqlalchemy import text

        # First check if batch exists
        batch_query = text("SELECT batch_id FROM batches WHERE batch_id = :batch_id")
        batch_result = await db.execute(batch_query, {"batch_id": batch_id})
        if batch_result.fetchone() is None:
            raise BatchNotFoundError(batch_id)

        # Query process data
        data_query = text("""
            SELECT time, parameter_value
            FROM process_data
            WHERE batch_id = :batch_id AND parameter_name = :parameter_name
            ORDER BY time
        """)

        result = await db.execute(
            data_query,
            {"batch_id": batch_id, "parameter_name": request.parameter_name}
        )
        rows = result.fetchall()

        if not rows:
            raise InsufficientDataError(
                operation="SPC chart generation",
                required=20,
                available=0
            )

        # Convert to pandas Series
        import pandas as pd
        times = [row[0] for row in rows]
        values = [row[1] for row in rows]
        data = pd.Series(values, index=pd.DatetimeIndex(times))

        # Check minimum data points requirement
        if len(data) < 20:
            raise InsufficientDataError(
                operation="SPC chart generation",
                required=20,
                available=len(data)
            )

        # Convert reference_limits dict to ControlLimits object if provided
        reference_limits = None
        if request.reference_limits:
            reference_limits = ControlLimits(
                ucl=request.reference_limits['ucl'],
                lcl=request.reference_limits['lcl'],
                center_line=request.reference_limits['center_line'],
                sigma=request.reference_limits['sigma']
            )

        # Generate SPC chart
        spc_result = spc_generator.generate_chart(
            batch_id=batch_id,
            parameter_name=request.parameter_name,
            data=data,
            reference_limits=reference_limits
        )

        # Convert Plotly figure to JSON
        figure_json = spc_result.figure.to_json()

        # Convert result to JSON-serializable format
        response_data = {
            "figure": figure_json,
            "control_limits": {
                "ucl": spc_result.control_limits.ucl,
                "lcl": spc_result.control_limits.lcl,
                "center_line": spc_result.control_limits.center_line,
                "sigma": spc_result.control_limits.sigma
            },
            "violations": [
                {
                    "rule_number": v.rule_number,
                    "rule_description": v.rule_description,
                    "violation_indices": v.violation_indices,
                    "timestamps": v.timestamps,
                    "severity": v.severity
                }
                for v in spc_result.violations
            ],
            "data_points": spc_result.data_points,
            "parameter_name": spc_result.parameter_name,
            "batch_id": spc_result.batch_id
        }

        return ApiResponse(
            success=True,
            data=response_data,
            meta=None,
        )

    except BatchNotFoundError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e),
        )
    except (ValueError, InsufficientDataError, InvalidParameterError) as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(e),
        )
    except DataIntegrityError:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="A data integrity violation was detected. The operation has been blocked.",
        )
    except DatabaseConnectionError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable. Please retry later.",
        )
    except Exception:
        # Log unexpected errors but don't expose internal details
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An unexpected error occurred during SPC chart generation",
        )



@router.post("/batches/{batch_id}/correlation", response_model=ApiResponse)
async def compute_correlation_analysis(
    batch_id: str,
    request: CorrelationRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    http_request: Request = None,
) -> ApiResponse:
    """Compute correlation matrix between process parameters for root cause analysis.

    Calculates Pearson and/or Spearman correlation coefficients between specified
    process parameters to identify relationships and potential root causes of quality
    issues. Returns correlation matrices and significant correlations exceeding the
    threshold.

    Requires authentication.

    Args:
        batch_id: Batch identifier from URL path
        request: CorrelationRequest with parameters, method, significance_threshold
        db: Database session dependency
        current_user: Authenticated user from JWT token
        http_request: FastAPI request object for IP address extraction

    Returns:
        ApiResponse with CorrelationResult containing:
        - pearson_matrix: Pearson correlation matrix (if method='pearson' or 'both')
        - spearman_matrix: Spearman correlation matrix (if method='spearman' or 'both')
        - significant_correlations: List of (param1, param2, correlation) tuples
        - quality_correlations: Empty dict (populated by identify_quality_drivers)
        - timestamp: ISO 8601 timestamp

    Raises:
        HTTPException 404: If batch_id does not exist
        HTTPException 422: If insufficient data points (< 30) or validation fails
        HTTPException 500: If unexpected error occurs

    Requirements: 6.1-6.10
    """
    try:
        # Import CorrelationAnalyzer
        from src.modules.bioprocess.analytics.correlation import CorrelationAnalyzer

        # Initialize correlation analyzer with user_id for audit logging
        analyzer = CorrelationAnalyzer(db, user_id=current_user.username)

        # Compute correlation matrix
        result = await analyzer.compute_correlation_matrix(
            batch_id=batch_id,
            parameters=request.parameters,
            method=request.method,
            significance_threshold=request.significance_threshold,
        )

        # Convert pandas DataFrames to JSON-serializable format
        response_data = {
            "pearson_matrix": result.pearson_matrix.to_dict() if not result.pearson_matrix.empty else {},
            "spearman_matrix": result.spearman_matrix.to_dict() if not result.spearman_matrix.empty else {},
            "significant_correlations": result.significant_correlations,
            "quality_correlations": result.quality_correlations,
            "timestamp": result.timestamp,
        }

        return ApiResponse(
            success=True,
            data=response_data,
            meta=None,
        )

    except BatchNotFoundError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e),
        )
    except (ValueError, InsufficientDataError, InvalidParameterError) as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(e),
        )
    except DataIntegrityError:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="A data integrity violation was detected. The operation has been blocked.",
        )
    except DatabaseConnectionError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable. Please retry later.",
        )
    except Exception:
        # Log unexpected errors but don't expose internal details
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An unexpected error occurred during correlation analysis",
        )


@router.get("/monitor/psi/{model_name}", response_model=ApiResponse)
async def get_psi_score(
    model_name: str,
    window_days: int = Query(default=30, ge=7, le=90),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    http_request: Request = None,
) -> ApiResponse:
    """Return PSI drift score for a deployed model.

    Calculates the Population Stability Index (PSI) to detect model drift
    by comparing training vs production feature distributions over the
    specified window.

    Args:
        model_name: Registered model name (path parameter).
        window_days: Number of days of production data to consider (default 30).
        db: Database session dependency.
        current_user: Authenticated user (reader-level).
        http_request: FastAPI request object.

    Returns:
        ApiResponse with psi_score, drift_detected, window_days, model_name, timestamp.

    Raises:
        HTTPException 422: Unrecognized model or insufficient prediction data.

    Requirements: 13.1, 13.2, 13.3, 13.4, 6.3
    """
    try:
        from mlflow.tracking import MlflowClient

        monitor = ModelMonitor(db_session=db, mlflow_client=MlflowClient())
        psi_score = await monitor.calculate_psi(
            model_name=model_name,
            window_days=window_days,
        )

        response_data = {
            "model_name": model_name,
            "psi_score": psi_score,
            "window_days": window_days,
            "drift_detected": psi_score >= 0.2,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

        return ApiResponse(success=True, data=response_data)

    except InsufficientDataError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        )
    except Exception:
        logger.exception("Unexpected error in get_psi_score for model %s", model_name)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An unexpected error occurred during PSI calculation",
        )


# ---------------------------------------------------------------------------
# WebSocket — Real-time sensor streaming
# ---------------------------------------------------------------------------


@router.websocket("/realtime/{bioreactor_id}/stream")
async def realtime_stream(
    websocket: WebSocket,
    bioreactor_id: str,
) -> None:
    """Stream sensor readings from Kafka for a specific bioreactor.

    Authenticates via ``token`` query parameter (JWT). Subscribes to the
    ``bioprocess.sensor-data`` Kafka topic and forwards only messages whose
    ``bioreactor_id`` field matches the path parameter. Sends a ping frame
    every 30 seconds to keep the connection alive.

    Close codes:
        1008 — Policy Violation (auth failure)
        1011 — Internal Error (Kafka broker failure)

    Requirements: 5.1, 5.2, 5.3, 5.4, 5.5, 5.6, 6.6
    """
    ws_settings = get_settings()

    # --- Authenticate via query-param token ---
    token: str | None = websocket.query_params.get("token")
    if not token:
        await websocket.close(code=1008, reason="Missing authentication token")
        return

    try:
        payload = jose_jwt.decode(token, ws_settings.secret_key, algorithms=[ws_settings.algorithm])
        username: str | None = payload.get("sub")
        if username is None:
            await websocket.close(code=1008, reason="Invalid token payload")
            return
    except JWTError:
        await websocket.close(code=1008, reason="Invalid or expired token")
        return

    await websocket.accept()

    # --- Create Kafka consumer ---
    consumer: _KafkaConsumer | None = None
    try:
        servers = ws_settings.kafka_bootstrap_servers.split(",")
        consumer = _KafkaConsumer(
            ws_settings.kafka_sensor_topic,
            bootstrap_servers=servers,
            group_id=f"ws-stream-{bioreactor_id}-{username}",
            auto_offset_reset="latest",
            enable_auto_commit=True,
            value_deserializer=lambda raw: json.loads(raw.decode("utf-8")),
            consumer_timeout_ms=1000,  # non-blocking poll
        )

        last_ping = asyncio.get_event_loop().time()

        while True:
            # Poll Kafka in a thread to avoid blocking the event loop
            records = await asyncio.to_thread(consumer.poll, 500)

            for _tp, messages in records.items():
                for msg in messages:
                    data = msg.value
                    # Filter by bioreactor_id
                    if data.get("bioreactor_id") == bioreactor_id:
                        await websocket.send_json(data)

            # Send ping every 30 seconds
            now = asyncio.get_event_loop().time()
            if now - last_ping >= 30:
                ping_frame = {
                    "type": "ping",
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                }
                await websocket.send_json(ping_frame)
                last_ping = now

    except WebSocketDisconnect:
        logger.info("WebSocket client disconnected for bioreactor %s", bioreactor_id)
    except KafkaError as exc:
        logger.error("Kafka broker failure for bioreactor %s: %s", bioreactor_id, exc)
        try:
            await websocket.close(code=1011, reason="Kafka broker failure")
        except Exception:
            pass
    except Exception:
        logger.exception("Unexpected error in WebSocket stream for bioreactor %s", bioreactor_id)
        try:
            await websocket.close(code=1011, reason="Internal server error")
        except Exception:
            pass
    finally:
        if consumer is not None:
            try:
                consumer.close()
            except Exception:
                logger.warning("Error closing Kafka consumer for bioreactor %s", bioreactor_id)
