"""FastAPI prediction and monitoring endpoints for the Predictive Models module.

Wires together FeatureEngineer, TiterPredictor, ImpurityClassifier,
ViabilityTrajectoryModel, DownstreamYieldModel, and ModelMonitor behind
a set of REST endpoints.  Every prediction request passes through input
validation, security logging, audit logging, and model monitoring.

Requirements: 2.1, 3.1, 4.1, 5.1, 6.2, 8.5, 9.5, 10.1, 11.1-11.5, 12.1, 12.5
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.auth import User, get_current_user, require_role
from src.core.database import get_db
from src.schemas.bioprocess import ApiResponse
from src.schemas.predictive_models import (
    ConfidenceInterval,
    InsufficientDataError,
    PredictionResult,
)

from .feature_engineering import DatabaseUnavailableError, FeatureEngineer
from .titer_predictor import TiterPredictor
from .impurity_classifier import ImpurityClassifier
from .viability_trajectory import ViabilityTrajectoryModel
from .downstream_yield import DownstreamYieldModel
from .model_monitor import ModelMonitor
from .utils.audit_logger import PredictiveAuditLogger
from .utils.model_utils import ModelLoadError
from .utils.security_logger import SecurityLogger
from .utils.input_validator import InputValidator, OutlierInputError

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Routers — two prefixes: /predict and /monitor
# ---------------------------------------------------------------------------

predict_router = APIRouter(prefix="/predict", tags=["predictions"])
monitor_router = APIRouter(prefix="/monitor", tags=["monitoring"])


# ---------------------------------------------------------------------------
# Request schemas
# ---------------------------------------------------------------------------


class PredictTiterBody(BaseModel):
    """Request body for titer prediction."""

    batch_id: str = Field(..., description="Batch identifier (e.g. BIO-2024-001)")
    prediction_day: int = Field(..., ge=1, le=14, description="Culture day (1-14)")


class PredictImpurityBody(BaseModel):
    """Request body for impurity classification."""

    batch_id: str = Field(..., description="Batch identifier")
    prediction_day: int = Field(..., ge=1, le=14, description="Culture day (1-14)")


class PredictViabilityBody(BaseModel):
    """Request body for viability trajectory forecast."""

    batch_id: str = Field(..., description="Batch identifier")
    current_day: int = Field(..., ge=1, le=14, description="Current culture day (1-14)")
    forecast_hours: int = Field(default=48, ge=1, le=48, description="Hours to forecast (1-48)")


class PredictDownstreamYieldBody(BaseModel):
    """Request body for downstream yield prediction."""

    batch_id: str = Field(..., description="Batch identifier")
    prediction_day: int = Field(..., ge=1, le=14, description="Culture day (1-14)")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _extract_ip(request: Request) -> str:
    """Extract client IP address from the request."""
    if request.client:
        return request.client.host
    return "unknown"


def _build_prediction_result(
    *,
    model_name: str,
    model_version: str,
    batch_id: str,
    prediction_day: int,
    prediction: float | dict[str, Any],
    confidence_interval: ConfidenceInterval | None = None,
    feature_importances: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Build a standardised PredictionResult dict."""
    result = PredictionResult(
        model_name=model_name,
        model_version=model_version,
        batch_id=batch_id,
        prediction_day=prediction_day,
        prediction=prediction,
        confidence_interval=confidence_interval,
        feature_importances=feature_importances,
        timestamp=datetime.now(timezone.utc),
    )
    return result.model_dump(mode="json")


# ---------------------------------------------------------------------------
# POST /api/v1/predict/titer
# ---------------------------------------------------------------------------


@predict_router.post("/titer", response_model=ApiResponse)
async def predict_titer(
    body: PredictTiterBody,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role("analyst")),
) -> ApiResponse:
    """Predict final titer for a batch using the FeatureEngineer → TiterPredictor pipeline.

    Requirements: 2.1, 8.5, 9.5, 10.1, 11.1, 12.1, 12.5
    """
    ip_address = _extract_ip(request)
    audit_logger = PredictiveAuditLogger(db)
    security_logger = SecurityLogger(db)

    try:
        # 1. Feature engineering
        fe = FeatureEngineer(db_session=db)
        fv = await fe.engineer_features(body.batch_id, body.prediction_day)

        # 2. Input validation (outlier / non-finite rejection)
        validator = InputValidator()
        validator.validate_dict(fv.features)

        # 3. Convert to DataFrame for model
        features_df = pd.DataFrame([fv.features])

        # 4. Run TiterPredictor
        predictor = TiterPredictor()
        raw_result = predictor.predict(features_df, return_confidence=True)

        # 5. Build confidence interval
        ci = None
        if raw_result.get("confidence_interval_90"):
            lower, upper = raw_result["confidence_interval_90"]
            ci = ConfidenceInterval(lower=lower, upper=upper)

        # 6. Build standardised result
        prediction_result = _build_prediction_result(
            model_name="TiterPredictor",
            model_version=raw_result.get("model_version", "0.0.0"),
            batch_id=body.batch_id,
            prediction_day=body.prediction_day,
            prediction=raw_result["predicted_titer_g_l"],
            confidence_interval=ci,
            feature_importances=raw_result.get("feature_importances"),
        )

        # 7. Log to ModelMonitor
        try:
            from mlflow.tracking import MlflowClient

            monitor = ModelMonitor(db_session=db, mlflow_client=MlflowClient())
            await monitor.log_prediction(
                model_name="TiterPredictor",
                features=features_df,
                prediction=raw_result["predicted_titer_g_l"],
                batch_id=body.batch_id,
            )
        except Exception:
            logger.warning("ModelMonitor logging failed — continuing", exc_info=True)

        # 8. Audit log
        await audit_logger.log_prediction(
            user_id=current_user.username,
            batch_id=body.batch_id,
            model_name="TiterPredictor",
            model_version=raw_result.get("model_version", "0.0.0"),
            prediction_result=prediction_result,
            raw_input_features=fv.features,
            ip_address=ip_address,
        )

        # 9. Security log
        await security_logger.log_request(
            user_id=current_user.username,
            ip_address=ip_address,
            endpoint="/api/v1/predict/titer",
            features=fv.features,
            model_name="TiterPredictor",
            batch_id=body.batch_id,
        )

        return ApiResponse(success=True, data=prediction_result)

    except InsufficientDataError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))
    except OutlierInputError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))
    except DatabaseUnavailableError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable. Please retry later.",
        )
    except ModelLoadError as exc:
        logger.error("Titer model unavailable: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Titer prediction model is temporarily unavailable. Please retry later.",
        )
    except HTTPException:
        raise
    except Exception:
        logger.exception("Unexpected error in predict_titer")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An unexpected error occurred during titer prediction",
        )


# ---------------------------------------------------------------------------
# POST /api/v1/predict/impurity
# ---------------------------------------------------------------------------


@predict_router.post("/impurity", response_model=ApiResponse)
async def predict_impurity(
    body: PredictImpurityBody,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role("analyst")),
) -> ApiResponse:
    """Classify batch impurity levels using the FeatureEngineer → ImpurityClassifier pipeline.

    Requirements: 3.1, 8.5, 10.1, 12.1, 12.5
    """
    ip_address = _extract_ip(request)
    audit_logger = PredictiveAuditLogger(db)
    security_logger = SecurityLogger(db)

    try:
        # 1. Feature engineering
        fe = FeatureEngineer(db_session=db)
        fv = await fe.engineer_features(body.batch_id, body.prediction_day)

        # 2. Input validation
        validator = InputValidator()
        validator.validate_dict(fv.features)

        # 3. Convert to DataFrame
        features_df = pd.DataFrame([fv.features])

        # 4. Run ImpurityClassifier
        classifier = ImpurityClassifier(audit_logger=audit_logger)
        raw_result = classifier.classify(features_df)

        # 5. Build standardised result
        prediction_result = _build_prediction_result(
            model_name="ImpurityClassifier",
            model_version=raw_result.get("model_version", "0.0.0"),
            batch_id=body.batch_id,
            prediction_day=body.prediction_day,
            prediction=raw_result["impurity_predictions"],
            confidence_interval=None,
            feature_importances=None,
        )
        # Attach classification and confidence to the response data
        prediction_result["classification"] = raw_result["classification"]
        prediction_result["confidence"] = raw_result["confidence"]

        # 6. Log to ModelMonitor
        try:
            from mlflow.tracking import MlflowClient

            monitor = ModelMonitor(db_session=db, mlflow_client=MlflowClient())
            await monitor.log_prediction(
                model_name="ImpurityClassifier",
                features=features_df,
                prediction=raw_result["classification"],
                batch_id=body.batch_id,
            )
        except Exception:
            logger.warning("ModelMonitor logging failed — continuing", exc_info=True)

        # 7. Audit log
        await audit_logger.log_prediction(
            user_id=current_user.username,
            batch_id=body.batch_id,
            model_name="ImpurityClassifier",
            model_version=raw_result.get("model_version", "0.0.0"),
            prediction_result=prediction_result,
            raw_input_features=fv.features,
            ip_address=ip_address,
        )

        # 8. Security log
        await security_logger.log_request(
            user_id=current_user.username,
            ip_address=ip_address,
            endpoint="/api/v1/predict/impurity",
            features=fv.features,
            model_name="ImpurityClassifier",
            batch_id=body.batch_id,
        )

        return ApiResponse(success=True, data=prediction_result)

    except InsufficientDataError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))
    except OutlierInputError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))
    except DatabaseUnavailableError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable. Please retry later.",
        )
    except ModelLoadError as exc:
        logger.error("Impurity model unavailable: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Impurity classification model is temporarily unavailable. Please retry later.",
        )
    except HTTPException:
        raise
    except Exception:
        logger.exception("Unexpected error in predict_impurity")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An unexpected error occurred during impurity classification",
        )


# ---------------------------------------------------------------------------
# POST /api/v1/predict/viability
# ---------------------------------------------------------------------------


@predict_router.post("/viability", response_model=ApiResponse)
async def predict_viability(
    body: PredictViabilityBody,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role("analyst")),
) -> ApiResponse:
    """Forecast viability trajectory using the ViabilityTrajectoryModel.

    Requirements: 4.1, 8.5, 10.1, 12.5
    """
    ip_address = _extract_ip(request)
    audit_logger = PredictiveAuditLogger(db)
    security_logger = SecurityLogger(db)

    try:
        # 1. Run ViabilityTrajectoryModel (handles its own DB queries)
        model = ViabilityTrajectoryModel(db_session=db)
        raw_result = await model.forecast(
            batch_id=body.batch_id,
            current_day=body.current_day,
            forecast_hours=body.forecast_hours,
        )

        # 2. Build standardised result
        prediction_result = _build_prediction_result(
            model_name="ViabilityTrajectory",
            model_version=raw_result.get("model_version", "0.0.0"),
            batch_id=body.batch_id,
            prediction_day=body.current_day,
            prediction=raw_result["forecast"],
        )
        prediction_result["alert_triggered"] = raw_result["alert_triggered"]
        prediction_result["alert_time"] = raw_result["alert_time"]
        prediction_result["forecast_horizon_hours"] = raw_result["forecast_horizon_hours"]

        # 3. Log to ModelMonitor
        try:
            from mlflow.tracking import MlflowClient

            monitor = ModelMonitor(db_session=db, mlflow_client=MlflowClient())
            await monitor.log_prediction(
                model_name="ViabilityTrajectory",
                features=pd.DataFrame(),  # no tabular features for LSTM
                prediction=raw_result["alert_triggered"],
                batch_id=body.batch_id,
            )
        except Exception:
            logger.warning("ModelMonitor logging failed — continuing", exc_info=True)

        # 4. Audit log
        await audit_logger.log_prediction(
            user_id=current_user.username,
            batch_id=body.batch_id,
            model_name="ViabilityTrajectory",
            model_version=raw_result.get("model_version", "0.0.0"),
            prediction_result=prediction_result,
            raw_input_features={
                "current_day": body.current_day,
                "forecast_hours": body.forecast_hours,
            },
            ip_address=ip_address,
        )

        # 5. Security log
        await security_logger.log_request(
            user_id=current_user.username,
            ip_address=ip_address,
            endpoint="/api/v1/predict/viability",
            features={
                "batch_id": body.batch_id,
                "current_day": body.current_day,
                "forecast_hours": body.forecast_hours,
            },
            model_name="ViabilityTrajectory",
            batch_id=body.batch_id,
        )

        return ApiResponse(success=True, data=prediction_result)

    except InsufficientDataError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))
    except DatabaseUnavailableError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable. Please retry later.",
        )
    except ModelLoadError as exc:
        logger.error("Viability model unavailable: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Viability prediction model is temporarily unavailable. Please retry later.",
        )
    except HTTPException:
        raise
    except Exception:
        logger.exception("Unexpected error in predict_viability")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An unexpected error occurred during viability forecasting",
        )


# ---------------------------------------------------------------------------
# POST /api/v1/predict/downstream-yield
# ---------------------------------------------------------------------------


@predict_router.post("/downstream-yield", response_model=ApiResponse)
async def predict_downstream_yield(
    body: PredictDownstreamYieldBody,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role("analyst")),
) -> ApiResponse:
    """Predict downstream chromatography yield using FeatureEngineer → DownstreamYieldModel.

    Requirements: 5.1, 8.5, 10.1, 12.1, 12.5
    """
    ip_address = _extract_ip(request)
    audit_logger = PredictiveAuditLogger(db)
    security_logger = SecurityLogger(db)

    try:
        # 1. Feature engineering
        fe = FeatureEngineer(db_session=db)
        fv = await fe.engineer_features(body.batch_id, body.prediction_day)

        # 2. Input validation
        validator = InputValidator()
        validator.validate_dict(fv.features)

        # 3. Convert to DataFrame
        features_df = pd.DataFrame([fv.features])

        # 4. Run DownstreamYieldModel
        model = DownstreamYieldModel(audit_logger=audit_logger)
        raw_result = model.predict_yield(features_df)

        # 5. Build confidence interval
        ci = None
        if raw_result.get("confidence_interval_90"):
            lower, upper = raw_result["confidence_interval_90"]
            ci = ConfidenceInterval(lower=lower, upper=upper)

        # 6. Build standardised result
        prediction_result = _build_prediction_result(
            model_name="DownstreamYield",
            model_version=raw_result.get("model_version", "0.0.0"),
            batch_id=body.batch_id,
            prediction_day=body.prediction_day,
            prediction=raw_result["predicted_yield_pct"],
            confidence_interval=ci,
        )
        prediction_result["risk_level"] = raw_result["risk_level"]

        # 7. Log to ModelMonitor
        try:
            from mlflow.tracking import MlflowClient

            monitor = ModelMonitor(db_session=db, mlflow_client=MlflowClient())
            await monitor.log_prediction(
                model_name="DownstreamYield",
                features=features_df,
                prediction=raw_result["predicted_yield_pct"],
                batch_id=body.batch_id,
            )
        except Exception:
            logger.warning("ModelMonitor logging failed — continuing", exc_info=True)

        # 8. Audit log
        await audit_logger.log_prediction(
            user_id=current_user.username,
            batch_id=body.batch_id,
            model_name="DownstreamYield",
            model_version=raw_result.get("model_version", "0.0.0"),
            prediction_result=prediction_result,
            raw_input_features=fv.features,
            ip_address=ip_address,
        )

        # 9. Security log
        await security_logger.log_request(
            user_id=current_user.username,
            ip_address=ip_address,
            endpoint="/api/v1/predict/downstream-yield",
            features=fv.features,
            model_name="DownstreamYield",
            batch_id=body.batch_id,
        )

        return ApiResponse(success=True, data=prediction_result)

    except InsufficientDataError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))
    except OutlierInputError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))
    except DatabaseUnavailableError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable. Please retry later.",
        )
    except ModelLoadError as exc:
        logger.error("Downstream yield model unavailable: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Downstream yield prediction model is temporarily unavailable. Please retry later.",
        )
    except HTTPException:
        raise
    except Exception:
        logger.exception("Unexpected error in predict_downstream_yield")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An unexpected error occurred during downstream yield prediction",
        )


# ---------------------------------------------------------------------------
# GET /api/v1/monitor/psi/{model_name}
# ---------------------------------------------------------------------------


@monitor_router.get("/psi/{model_name}", response_model=ApiResponse)
async def get_psi_score(
    model_name: str,
    window_days: int = 30,
    request: Request = None,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ApiResponse:
    """Return the PSI drift score for the specified model.

    Requirements: 6.2, 11.5
    """
    ip_address = _extract_ip(request) if request else "unknown"
    audit_logger = PredictiveAuditLogger(db)
    security_logger = SecurityLogger(db)

    try:
        from mlflow.tracking import MlflowClient

        monitor = ModelMonitor(db_session=db, mlflow_client=MlflowClient())
        psi_score = await monitor.calculate_psi(
            model_name=model_name,
            window_days=window_days,
        )

        result = {
            "model_name": model_name,
            "psi_score": psi_score,
            "window_days": window_days,
            "drift_detected": psi_score >= 0.2,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

        # Audit log
        await audit_logger.log_prediction(
            user_id=current_user.username,
            batch_id="",
            model_name=model_name,
            model_version="N/A",
            prediction_result=result,
            raw_input_features={"window_days": window_days},
            ip_address=ip_address,
            reason="PSI monitoring query",
        )

        # Security log
        await security_logger.log_request(
            user_id=current_user.username,
            ip_address=ip_address,
            endpoint=f"/api/v1/monitor/psi/{model_name}",
            features={"model_name": model_name, "window_days": window_days},
            model_name=model_name,
        )

        return ApiResponse(success=True, data=result)

    except InsufficientDataError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))
    except HTTPException:
        raise
    except Exception:
        logger.exception("Unexpected error in get_psi_score")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An unexpected error occurred during PSI calculation",
        )
