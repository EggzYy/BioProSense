"""21 CFR Part 11 electronic signature service.

Manages the two-step sign-off workflow: analyst review → supervisor approval.
Records user_id, timestamp, IP address, and meaning of each signature.
Enforces role-based validation, duplicate rejection, and status lifecycle.
"""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.audit import AuditLogger
from src.core.auth import Role, User
from src.models.reporting import (
    ElectronicSignature,
    ReportRecord,
    ReportStatus,
    SignatureRole,
)
from src.modules.bioprocess.analytics.exceptions import (
    DuplicateSignatureError,
    InvalidSignatureStateError,
    ReportNotFoundError,
)


# Valid status transitions: current_status → set of allowed next statuses
_VALID_TRANSITIONS: dict[ReportStatus, set[ReportStatus]] = {
    ReportStatus.GENERATING: {ReportStatus.GENERATED, ReportStatus.FAILED},
    ReportStatus.GENERATED: {ReportStatus.ANALYST_SIGNED},
    ReportStatus.ANALYST_SIGNED: {ReportStatus.APPROVED},
    # APPROVED and FAILED are terminal
}

# Maps signature role → (required report status, next report status)
_ROLE_STATE_MAP: dict[SignatureRole, tuple[ReportStatus, ReportStatus]] = {
    SignatureRole.ANALYST: (ReportStatus.GENERATED, ReportStatus.ANALYST_SIGNED),
    SignatureRole.APPROVER: (ReportStatus.ANALYST_SIGNED, ReportStatus.APPROVED),
}


def validate_status_transition(current: ReportStatus, target: ReportStatus) -> bool:
    """Check whether a status transition is allowed by the lifecycle rules."""
    allowed = _VALID_TRANSITIONS.get(current, set())
    return target in allowed


class SignatureService:
    """Manages 21 CFR Part 11 electronic signatures with two-step sign-off.

    Lifecycle: generated → analyst_signed → approved
    """

    def __init__(self, db_session: AsyncSession, audit_logger: AuditLogger) -> None:
        self.db = db_session
        self.audit = audit_logger

    async def apply_signature(
        self,
        report_id: str,
        user: User,
        meaning: str,
        ip_address: str,
    ) -> ElectronicSignature:
        """Apply an electronic signature to a report.

        Args:
            report_id: UUID of the report to sign.
            user: Authenticated user (must have ANALYST or APPROVER role).
            meaning: Free-text meaning of the signature (21 CFR Part 11).
            ip_address: Signer's IP address for traceability.

        Returns:
            The persisted ElectronicSignature record.

        Raises:
            ReportNotFoundError: If report_id does not exist.
            InvalidSignatureStateError: If report is not in the correct state for the user's role.
            DuplicateSignatureError: If the user has already signed this report.
        """
        # 1. Fetch report
        report = await self._get_report(report_id)

        # 2. Determine signature role from user roles
        signature_role = self._resolve_signature_role(user)

        # 3. Validate report is in the correct state for this role
        required_status, next_status = _ROLE_STATE_MAP[signature_role]
        if report.status != required_status:
            raise InvalidSignatureStateError(
                f"{signature_role.value.capitalize()} signature requires status='{required_status}', "
                f"got '{report.status}'"
            )

        # 4. Reject duplicate signatures from the same user
        await self._check_duplicate(report_id, user.username)

        # 5. Create signature record
        now = datetime.now(timezone.utc)
        signature = ElectronicSignature(
            id=str(uuid4()),
            report_id=report_id,
            user_id=user.username,
            full_name=user.full_name or user.username,
            role=signature_role.value,
            meaning=meaning,
            ip_address=ip_address,
            signed_at=now,
        )
        self.db.add(signature)

        # 6. Advance report status
        report.status = next_status.value
        await self.db.commit()

        # 7. Audit log
        await self.audit.create_entry(
            action="signature_applied",
            entity_type="report",
            entity_id=report_id,
            user_id=user.username,
            ip_address=ip_address,
            details={
                "role": signature_role.value,
                "meaning": meaning,
                "new_status": next_status.value,
            },
        )

        return signature

    async def get_signatures(self, report_id: str) -> list[ElectronicSignature]:
        """Return all signatures for a report, ordered by signed_at."""
        result = await self.db.execute(
            select(ElectronicSignature)
            .where(ElectronicSignature.report_id == report_id)
            .order_by(ElectronicSignature.signed_at)
        )
        return list(result.scalars().all())

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    async def _get_report(self, report_id: str) -> ReportRecord:
        result = await self.db.execute(
            select(ReportRecord).where(ReportRecord.id == report_id)
        )
        report = result.scalars().first()
        if report is None:
            raise ReportNotFoundError(report_id)
        return report

    @staticmethod
    def _resolve_signature_role(user: User) -> SignatureRole:
        """Map user roles to the appropriate signature role.

        APPROVER takes precedence if the user holds both roles, because
        an approver signing implies supervisor-level authority.
        However, the state machine still enforces that an analyst must
        sign first — so an APPROVER cannot sign a ``generated`` report.
        """
        if Role.APPROVER in user.roles:
            return SignatureRole.APPROVER
        if Role.ANALYST in user.roles:
            return SignatureRole.ANALYST
        raise InvalidSignatureStateError("User must have ANALYST or APPROVER role to sign reports")

    async def _check_duplicate(self, report_id: str, user_id: str) -> None:
        result = await self.db.execute(
            select(ElectronicSignature).where(
                ElectronicSignature.report_id == report_id,
                ElectronicSignature.user_id == user_id,
            )
        )
        if result.scalars().first() is not None:
            raise DuplicateSignatureError(
                f"User '{user_id}' has already signed report '{report_id}'"
            )
