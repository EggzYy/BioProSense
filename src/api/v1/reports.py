"""Report API endpoints — /api/v1/reports/*.

GMP-compliant report generation, electronic signatures, retrieval, and download.
"""

import logging
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import JSONResponse, Response
from sqlalchemy import select, func
from sqlalchemy.exc import MissingGreenlet
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.core.auth import User, get_current_user, require_role
from src.core.audit import AuditLogger
from src.core.database import get_db
from src.models.reporting import ReportRecord
from src.modules.bioprocess.analytics.exceptions import (
    ReportNotFoundError,
)
from src.modules.bioprocess.reporting.data_integrity import DataIntegrityVerifier
from src.modules.bioprocess.reporting.orchestrator import ReportOrchestrator
from src.modules.bioprocess.reporting.signature_service import SignatureService
from src.schemas.reporting import (
    MonthlyDashboardRequest,
    ReportResponse,
    SignatureResponse,
    SignReportRequest,
    WeeklyTrendRequest,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/reports", tags=["reports"])


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _report_to_response(report: ReportRecord) -> dict:
    """Convert a ReportRecord ORM instance to a serialisable dict."""
    try:
        raw_sigs = report.signatures or []
    except MissingGreenlet:
        # Safety net: if signatures were not eagerly loaded (e.g. selectinload
        # was omitted from the query), fall back to an empty list rather than
        # letting the error propagate as a 500.  The query-layer fix
        # (selectinload / db.refresh) is the primary defence; this catch is
        # defence-in-depth.
        logger.warning(
            "MissingGreenlet when accessing report.signatures for report %s "
            "— falling back to empty list. Ensure selectinload is used.",
            getattr(report, "id", "?"),
        )
        raw_sigs = []
    sigs = [
        SignatureResponse.model_validate(s).model_dump(mode="json")
        for s in raw_sigs
    ]
    return ReportResponse(
        id=report.id,
        report_type=report.report_type,
        batch_id=report.batch_id,
        title=report.title,
        status=report.status,
        file_path=report.file_path,
        file_checksum=report.file_checksum,
        generated_by=report.generated_by,
        generated_at=report.generated_at,
        signatures=sigs,
    ).model_dump(mode="json")


async def _get_report_or_404(db: AsyncSession, report_id: str) -> ReportRecord:
    """Fetch a report by ID or raise ReportNotFoundError."""
    result = await db.execute(
        select(ReportRecord).where(ReportRecord.id == report_id).options(selectinload(ReportRecord.signatures))
    )
    report = result.scalars().first()
    if report is None:
        raise ReportNotFoundError(report_id)
    return report


# ---------------------------------------------------------------------------
# POST /api/v1/reports/batch — trigger batch report generation
# ---------------------------------------------------------------------------

@router.post("/batch/{batch_id}", status_code=status.HTTP_201_CREATED)
async def generate_batch_report(
    batch_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role("analyst")),
):
    """Trigger batch report generation (requires ANALYST role)."""
    ip_address = request.client.host if request.client else None

    audit_logger = AuditLogger(db)
    verifier = DataIntegrityVerifier(db_session=db, audit_logger=audit_logger)
    orchestrator = ReportOrchestrator(
        db_session=db,
        audit_logger=audit_logger,
        integrity_verifier=verifier,
        lims_client=None,
    )

    report = await orchestrator.generate_batch_report(
        batch_id=batch_id,
        user_id=current_user.username,
        ip_address=ip_address,
    )

    await db.refresh(report, ["signatures"])
    return {"success": True, "data": _report_to_response(report), "error": None}


# ---------------------------------------------------------------------------
# POST /api/v1/reports/{report_id}/sign — apply electronic signature
# ---------------------------------------------------------------------------

@router.post("/{report_id}/sign")
async def sign_report(
    report_id: str,
    body: SignReportRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Apply an electronic signature to a report (ANALYST or APPROVER role).

    Both analysts and approvers may sign; the SignatureService enforces
    the exact role-to-state mapping (analyst signs generated → analyst_signed,
    approver signs analyst_signed → approved).
    """
    allowed_roles = {"analyst", "approver", "admin"}
    if not allowed_roles.intersection(current_user.roles):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Insufficient permissions",
        )
    ip_address = request.client.host if request.client else None

    audit_logger = AuditLogger(db)
    sig_service = SignatureService(db_session=db, audit_logger=audit_logger)

    signature = await sig_service.apply_signature(
        report_id=report_id,
        user=current_user,
        meaning=body.meaning,
        ip_address=ip_address or "unknown",
    )

    sig_data = SignatureResponse.model_validate(signature).model_dump(mode="json")
    return {"success": True, "data": sig_data, "error": None}


# ---------------------------------------------------------------------------
# GET /api/v1/reports/{report_id} — get report with signatures
# ---------------------------------------------------------------------------

@router.get("/{report_id}")
async def get_report(
    report_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Return report metadata including all associated signatures."""
    report = await _get_report_or_404(db, report_id)
    return {"success": True, "data": _report_to_response(report), "error": None}


# ---------------------------------------------------------------------------
# GET /api/v1/reports/{report_id}/download — download PDF binary
# ---------------------------------------------------------------------------

@router.get("/{report_id}/download")
async def download_report(
    report_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Download the generated PDF file as a binary response."""
    report = await _get_report_or_404(db, report_id)

    file_path = Path(report.file_path)
    if not file_path.exists():
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content={"success": False, "data": None, "error": "Report PDF file not found on disk"},
        )

    pdf_bytes = file_path.read_bytes()
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{file_path.name}"'},
    )


# ---------------------------------------------------------------------------
# GET /api/v1/reports — list reports with optional filters + pagination
# ---------------------------------------------------------------------------

@router.get("")
async def list_reports(
    report_type: str | None = Query(default=None, description="Filter by report type"),
    batch_id: str | None = Query(default=None, description="Filter by batch ID"),
    report_status: str | None = Query(default=None, alias="status", description="Filter by status"),
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """List reports with optional filters and pagination."""
    query = select(ReportRecord)
    count_query = select(func.count()).select_from(ReportRecord)

    if report_type is not None:
        query = query.where(ReportRecord.report_type == report_type)
        count_query = count_query.where(ReportRecord.report_type == report_type)
    if batch_id is not None:
        query = query.where(ReportRecord.batch_id == batch_id)
        count_query = count_query.where(ReportRecord.batch_id == batch_id)
    if report_status is not None:
        query = query.where(ReportRecord.status == report_status)
        count_query = count_query.where(ReportRecord.status == report_status)

    # Total count
    total = (await db.execute(count_query)).scalar() or 0

    # Paginated results
    offset = (page - 1) * limit
    query = query.order_by(ReportRecord.generated_at.desc()).offset(offset).limit(limit)
    query = query.options(selectinload(ReportRecord.signatures))
    result = await db.execute(query)
    reports = result.scalars().all()

    data = [_report_to_response(r) for r in reports]
    return {
        "success": True,
        "data": data,
        "error": None,
        "meta": {"total": total, "page": page, "limit": limit},
    }


# ---------------------------------------------------------------------------
# POST /api/v1/reports/weekly-trend — generate weekly trend report
# ---------------------------------------------------------------------------

@router.post("/weekly-trend", status_code=status.HTTP_201_CREATED)
async def generate_weekly_trend(
    body: WeeklyTrendRequest | None = None,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role("analyst")),
):
    """Generate a weekly trend summary PDF (requires ANALYST role).

    If ``week_start`` is omitted, defaults to the previous Monday-to-Sunday period.

    Requirements: 15.1, 15.2, 15.3, 6.4
    """
    week_start_dt: datetime | None = None
    if body and body.week_start:
        try:
            parsed = datetime.fromisoformat(body.week_start)
            week_start_dt = parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed
        except ValueError:
            return JSONResponse(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                content={
                    "success": False,
                    "data": None,
                    "error": f"Invalid ISO-8601 date: {body.week_start}",
                    "error_type": "ValidationError",
                },
            )

    audit_logger = AuditLogger(db)
    verifier = DataIntegrityVerifier(db_session=db, audit_logger=audit_logger)
    orchestrator = ReportOrchestrator(
        db_session=db,
        audit_logger=audit_logger,
        integrity_verifier=verifier,
    )

    report = await orchestrator.generate_weekly_trend(week_start=week_start_dt)
    await db.refresh(report, ["signatures"])
    return {"success": True, "data": _report_to_response(report), "error": None}


# ---------------------------------------------------------------------------
# POST /api/v1/reports/monthly-dashboard — generate monthly dashboard report
# ---------------------------------------------------------------------------

@router.post("/monthly-dashboard", status_code=status.HTTP_201_CREATED)
async def generate_monthly_dashboard(
    body: MonthlyDashboardRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role("analyst")),
):
    """Generate a monthly manufacturing performance dashboard PDF (requires ANALYST role).

    Requirements: 16.1, 16.2, 16.3, 6.4
    """
    audit_logger = AuditLogger(db)
    verifier = DataIntegrityVerifier(db_session=db, audit_logger=audit_logger)
    orchestrator = ReportOrchestrator(
        db_session=db,
        audit_logger=audit_logger,
        integrity_verifier=verifier,
    )

    report = await orchestrator.generate_monthly_dashboard(year=body.year, month=body.month)
    await db.refresh(report, ["signatures"])
    return {"success": True, "data": _report_to_response(report), "error": None}


# ---------------------------------------------------------------------------
# GET /api/v1/reports/{report_id}/signatures — list signatures for a report
# ---------------------------------------------------------------------------

@router.get("/{report_id}/signatures")
async def get_report_signatures(
    report_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Return all electronic signatures for a report, ordered by signed_at.

    Requirements: 18.4, 6.3
    """
    audit_logger = AuditLogger(db)
    sig_service = SignatureService(db_session=db, audit_logger=audit_logger)
    signatures = await sig_service.get_signatures(report_id)
    data = [SignatureResponse.model_validate(s).model_dump(mode="json") for s in signatures]
    return {"success": True, "data": data, "error": None}
