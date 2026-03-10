"""Property-based tests for electronic signature ordering.

**Property 6: Signature Ordering**

Verifies that if an approver signature exists on a report, an analyst
signature with a strictly earlier ``signed_at`` timestamp also exists.
This is enforced by the SignatureService state machine: an approver can
only sign a report in ``analyst_signed`` status, which requires a prior
analyst signature.

**Validates: Requirement 3.6**
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from hypothesis import HealthCheck, given, settings, strategies as st

from src.core.auth import Role, User
from src.models.reporting import (
    ElectronicSignature,
    ReportRecord,
    ReportStatus,
    SignatureRole,
)
from src.modules.bioprocess.reporting.signature_service import SignatureService

short_text = st.text(min_size=1, max_size=20, alphabet=st.characters(whitelist_categories=("L", "N")))
ip_st = st.tuples(
    st.integers(min_value=1, max_value=255),
    st.integers(min_value=0, max_value=255),
    st.integers(min_value=0, max_value=255),
    st.integers(min_value=1, max_value=254),
).map(lambda t: f"{t[0]}.{t[1]}.{t[2]}.{t[3]}")


def _make_report(report_id: str = "RPT-001", status: str = ReportStatus.GENERATED) -> MagicMock:
    report = MagicMock(spec=ReportRecord)
    report.id = report_id
    report.status = status
    return report


def _make_user(username: str, role: str, full_name: str | None = None) -> User:
    return User(username=username, roles=[role], full_name=full_name or username)


def _build_db_session(report: MagicMock, existing_signatures: list | None = None):
    """Build a mock async session that returns the report and handles signature queries."""
    session = AsyncMock()

    # Track signatures added via session.add()
    added: list = []
    session.add = MagicMock(side_effect=lambda obj: added.append(obj))
    session.commit = AsyncMock()

    # execute() is called for: get_report, check_duplicate
    report_result = MagicMock()
    report_result.scalars.return_value.first.return_value = report

    dup_result = MagicMock()
    dup_result.scalars.return_value.first.return_value = None  # no duplicate

    session.execute = AsyncMock(side_effect=[report_result, dup_result])
    session._added = added
    return session


def _build_audit_logger():
    audit = AsyncMock()
    audit.create_entry = AsyncMock()
    return audit


@pytest.mark.property
class TestSignatureOrdering:
    """Property 6 — Approver signature implies earlier analyst signature.

    **Validates: Requirement 3.6**
    """

    @settings(max_examples=15, deadline=None, suppress_health_check=[HealthCheck.too_slow])
    @given(
        analyst_name=short_text,
        approver_name=short_text,
        analyst_meaning=short_text,
        approver_meaning=short_text,
        analyst_ip=ip_st,
        approver_ip=ip_st,
    )
    @pytest.mark.asyncio
    async def test_approver_signature_has_earlier_analyst(
        self,
        analyst_name: str,
        approver_name: str,
        analyst_meaning: str,
        approver_meaning: str,
        analyst_ip: str,
        approver_ip: str,
    ):
        """Full sign-off flow: analyst signs first, then approver.

        After both signatures, the approver's signed_at must be strictly
        later than the analyst's signed_at.
        """
        # Ensure distinct usernames so duplicate check doesn't fire
        approver_name = approver_name + "_approver" if approver_name == analyst_name else approver_name

        report_id = "RPT-ORDER-001"

        # --- Analyst signs (report in GENERATED state) ---
        report_analyst = _make_report(report_id, ReportStatus.GENERATED)
        db_analyst = _build_db_session(report_analyst)
        audit = _build_audit_logger()
        svc_analyst = SignatureService(db_session=db_analyst, audit_logger=audit)

        analyst_user = _make_user(analyst_name, Role.ANALYST)
        analyst_sig = await svc_analyst.apply_signature(
            report_id=report_id,
            user=analyst_user,
            meaning=analyst_meaning,
            ip_address=analyst_ip,
        )

        # --- Approver signs (report now in ANALYST_SIGNED state) ---
        report_approver = _make_report(report_id, ReportStatus.ANALYST_SIGNED)
        db_approver = _build_db_session(report_approver)
        svc_approver = SignatureService(db_session=db_approver, audit_logger=audit)

        approver_user = _make_user(approver_name, Role.APPROVER)
        approver_sig = await svc_approver.apply_signature(
            report_id=report_id,
            user=approver_user,
            meaning=approver_meaning,
            ip_address=approver_ip,
        )

        # --- Property assertion ---
        assert analyst_sig.signed_at < approver_sig.signed_at, (
            f"Analyst signed_at ({analyst_sig.signed_at}) must be strictly before "
            f"approver signed_at ({approver_sig.signed_at})"
        )
        assert analyst_sig.role == SignatureRole.ANALYST
        assert approver_sig.role == SignatureRole.APPROVER

    @pytest.mark.asyncio
    async def test_approver_cannot_sign_without_analyst(self):
        """An approver cannot sign a report still in ``generated`` status."""
        from src.modules.bioprocess.analytics.exceptions import InvalidSignatureStateError

        report = _make_report("RPT-002", ReportStatus.GENERATED)
        db = _build_db_session(report)
        audit = _build_audit_logger()
        svc = SignatureService(db_session=db, audit_logger=audit)

        approver = _make_user("supervisor1", Role.APPROVER)
        with pytest.raises(InvalidSignatureStateError):
            await svc.apply_signature(
                report_id="RPT-002",
                user=approver,
                meaning="Approved",
                ip_address="10.0.0.1",
            )
