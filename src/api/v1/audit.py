"""Audit API endpoints — /api/v1/audit/*.

Provides endpoints for logging and querying audit events.
Frontend export/print actions are logged here for GMP compliance.
"""

import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.auth import User, get_current_user, require_role
from src.core.audit import AuditLog, log_audit_event
from src.core.database import get_db
from src.schemas.audit import (
    ALLOWED_AUDIT_ACTIONS,
    AuditEventRequest,
    AuditEventResponse,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/audit", tags=["audit"])


def _audit_log_to_response(entry: AuditLog) -> dict:
    """Convert an AuditLog ORM instance to a serialisable dict."""
    return AuditEventResponse(
        id=entry.id,
        event_time=entry.event_time,
        user_id=entry.user_id,
        action=entry.action,
        entity_type=entry.entity_type,
        entity_id=entry.entity_id,
        details=entry.details,
        ip_address=entry.ip_address,
    ).model_dump(mode="json")


# ---------------------------------------------------------------------------
# POST /api/v1/audit/events — log an audit event from the frontend
# ---------------------------------------------------------------------------

@router.post("/events", status_code=status.HTTP_201_CREATED)
async def create_audit_event(
    body: AuditEventRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Log an audit event (any authenticated user)."""
    if body.action not in ALLOWED_AUDIT_ACTIONS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Action '{body.action}' is not allowed. Allowed actions: {sorted(ALLOWED_AUDIT_ACTIONS)}",
        )

    ip_address = request.client.host if request.client else None

    entry = await log_audit_event(
        db,
        action=body.action,
        user_id=current_user.username,
        entity_type=body.entity_type,
        entity_id=body.entity_id,
        details=body.details,
        ip_address=ip_address,
    )

    return {"success": True, "data": _audit_log_to_response(entry), "error": None}


# ---------------------------------------------------------------------------
# GET /api/v1/audit/events — list audit events (admin only)
# ---------------------------------------------------------------------------

@router.get("/events")
async def list_audit_events(
    action: str | None = Query(default=None, description="Filter by action"),
    entity_type: str | None = Query(default=None, description="Filter by entity type"),
    user_id: str | None = Query(default=None, description="Filter by user ID"),
    start_date: str | None = Query(default=None, description="Filter from date (ISO 8601)"),
    end_date: str | None = Query(default=None, description="Filter to date (ISO 8601)"),
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role("admin")),
):
    """List audit events with optional filters and pagination (admin only)."""
    query = select(AuditLog)
    count_query = select(func.count()).select_from(AuditLog)

    if action is not None:
        query = query.where(AuditLog.action == action)
        count_query = count_query.where(AuditLog.action == action)
    if entity_type is not None:
        query = query.where(AuditLog.entity_type == entity_type)
        count_query = count_query.where(AuditLog.entity_type == entity_type)
    if user_id is not None:
        query = query.where(AuditLog.user_id == user_id)
        count_query = count_query.where(AuditLog.user_id == user_id)
    if start_date is not None:
        try:
            dt = datetime.fromisoformat(start_date)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            query = query.where(AuditLog.event_time >= dt)
            count_query = count_query.where(AuditLog.event_time >= dt)
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Invalid start_date format: {start_date}",
            )
    if end_date is not None:
        try:
            dt = datetime.fromisoformat(end_date)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            query = query.where(AuditLog.event_time <= dt)
            count_query = count_query.where(AuditLog.event_time <= dt)
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Invalid end_date format: {end_date}",
            )

    total = (await db.execute(count_query)).scalar() or 0

    offset = (page - 1) * limit
    query = query.order_by(AuditLog.event_time.desc()).offset(offset).limit(limit)
    result = await db.execute(query)
    events = result.scalars().all()

    data = [_audit_log_to_response(e) for e in events]
    return {
        "success": True,
        "data": data,
        "error": None,
        "meta": {"total": total, "page": page, "limit": limit},
    }


# ---------------------------------------------------------------------------
# GET /api/v1/audit/events/{event_id} — get a single audit event (admin only)
# ---------------------------------------------------------------------------

@router.get("/events/{event_id}")
async def get_audit_event(
    event_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role("admin")),
):
    """Return a single audit event by ID (admin only)."""
    result = await db.execute(select(AuditLog).where(AuditLog.id == event_id))
    entry = result.scalars().first()
    if entry is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Audit event {event_id} not found",
        )
    return {"success": True, "data": _audit_log_to_response(entry), "error": None}
