"""Bioprocess API endpoints — /api/v1/bioprocess/*.

Endpoint stubs are defined here; full implementations will be added in M1.5.
"""

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.auth import User, get_current_user, require_role
from src.core.audit import AuditLogger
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
from src.schemas.bioprocess import (
    ApiResponse,
    BatchComparisonRequest,
    CorrelationRequest,
    DeviationScoreRequest,
    GoldenBatchRequest,
    MVARequest,
    PaginationMeta,
    SPCChartRequest,
)

router = APIRouter(prefix="/bioprocess", tags=["bioprocess"])


@router.get("/batches", response_model=ApiResponse)
async def list_batches(
    facility: str | None = None,
    product: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    status: str | None = None,
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=100, ge=1, le=500),
) -> ApiResponse:
    """List batches with optional filters and pagination."""
    # Stub — full implementation in M1.5.1
    return ApiResponse(success=True, data=[], meta=PaginationMeta(total=0, page=page, limit=limit))


@router.get("/batches/{batch_id}", response_model=ApiResponse)
async def get_batch_details(batch_id: str) -> ApiResponse:
    """Get detailed batch information including process summary."""
    # Stub — full implementation in M1.5.2
    return ApiResponse(success=True, data=None, error=f"Batch {batch_id} — stub")


@router.post("/batches/{batch_id}/predict-titer", response_model=ApiResponse)
async def predict_batch_titer(batch_id: str, prediction_day: int = 7) -> ApiResponse:
    """Predict final titer for an in-progress batch."""
    # Stub — full implementation in M1.5.3
    return ApiResponse(success=True, data=None, error="Prediction not yet implemented")


@router.get("/batches/{batch_id}/comparison", response_model=ApiResponse)
async def compare_batch(
    batch_id: str,
    reference_batches: list[str] | None = Query(default=None),
) -> ApiResponse:
    """Compare batch against reference batches."""
    # Stub — full implementation in M1.5.4
    return ApiResponse(success=True, data=None, error="Comparison not yet implemented")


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
    except Exception as e:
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
        ip_address = None
        if http_request:
            ip_address = http_request.client.host if http_request.client else None
        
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
    except Exception as e:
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
        ip_address = None
        if http_request:
            ip_address = http_request.client.host if http_request.client else None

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
    except Exception as e:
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
        ip_address = None
        if http_request:
            ip_address = http_request.client.host if http_request.client else None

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
    except Exception as e:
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
        ip_address = None
        if http_request:
            ip_address = http_request.client.host if http_request.client else None

        # Query process data for the specified parameter
        from sqlalchemy import select, text
        from src.models.bioprocess import ProcessData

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
    except Exception as e:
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
    except Exception as e:
        # Log unexpected errors but don't expose internal details
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An unexpected error occurred during correlation analysis",
        )

