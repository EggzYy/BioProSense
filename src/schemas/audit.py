"""Pydantic schemas for audit API endpoints."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


# Allowed actions that can be logged from the frontend
ALLOWED_AUDIT_ACTIONS = frozenset({
    "export_csv",
    "export_excel",
    "print_view",
})


class AuditEventRequest(BaseModel):
    """Request body for POST /api/v1/audit/events."""

    action: str = Field(..., min_length=1, max_length=100, description="Action type")
    entity_type: str = Field(..., min_length=1, max_length=50, description="Entity type")
    entity_id: str | None = Field(default=None, max_length=100, description="Entity identifier")
    details: dict[str, Any] | None = Field(default=None, description="Additional details")


class AuditEventResponse(BaseModel):
    """Response for a single audit event."""

    id: int
    event_time: datetime
    user_id: str | None
    action: str
    entity_type: str | None
    entity_id: str | None
    details: dict[str, Any] | None
    ip_address: str | None


class AuditEventListResponse(BaseModel):
    """Paginated list response for audit events."""

    events: list[AuditEventResponse]
    total: int
    page: int
    limit: int
