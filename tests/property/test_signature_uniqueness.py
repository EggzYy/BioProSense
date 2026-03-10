"""Property-based tests for electronic signature uniqueness.

**Property 7: Signature Uniqueness**

Verifies that at most one signature per (report_id, user_id) pair is
allowed. A second attempt by the same user on the same report must be
rejected with ``DuplicateSignatureError``.

**Validates: Requirement 3.5**
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest
from hypothesis import HealthCheck, given, settings, strategies as st

from src.core.auth import Role, User
from src.models.reporting import (
    ElectronicSignature,
    ReportRecord,
    ReportStatus,
)
from src.modules.bioprocess.analytics.exceptions import DuplicateSignatureError
from src.modules.bioprocess.reporting.signature_service import SignatureService

short_text = st.text(min_size=1, max_size=20, alphabet=st.characters(whitelist_categories=("L", "N")))
ip_st = st.tuples(
    st.integers(min_value=1, max_value=255),
    st.integers(min_value=0, max_value=255),
    st.integers(min_value=0, max_value=255),
    st.integers(min_value=1, max_value=254),
).map(lambda t: f"{t[0]}.{t[1]}.{t[2]}.{t[3]}")


def _make_user(username: str, role: str) -> User:
    return User(username=username, roles=[role], full_name=username)


def _build_session_first_sign(report_id: str):
    """Session for the first (successful) signature — no existing duplicate."""
    session = AsyncMock()
    session.add = MagicMock()
    session.commit = AsyncMock()

    report = MagicMock(spec=ReportRecord)
    report.id = report_id
    report.status = ReportStatus.GENERATED

    report_result = MagicMock()
    report_result.scalars.return_value.first.return_value = report

    dup_result = MagicMock()
    dup_result.scalars.return_value.first.return_value = None

    session.execute = AsyncMock(side_effect=[report_result, dup_result])
    return session


def _build_session_duplicate(report_id: str, user_id: str):
    """Session for the second (duplicate) signature — existing sig found."""
    session = AsyncMock()
    session.add = MagicMock()
    session.commit = AsyncMock()

    report = MagicMock(spec=ReportRecord)
    report.id = report_id
    report.status = ReportStatus.GENERATED

    report_result = MagicMock()
    report_result.scalars.return_value.first.return_value = report

    existing_sig = MagicMock(spec=ElectronicSignature)
    existing_sig.user_id = user_id
    dup_result = MagicMock()
    dup_result.scalars.return_value.first.return_value = existing_sig

    session.execute = AsyncMock(side_effect=[report_result, dup_result])
    return session


def _build_audit():
    audit = AsyncMock()
    audit.create_entry = AsyncMock()
    return audit


@pytest.mark.property
class TestSignatureUniqueness:
    """Property 7 — At most one signature per (report_id, user_id).

    **Validates: Requirement 3.5**
    """

    @settings(max_examples=15, deadline=None, suppress_health_check=[HealthCheck.too_slow])
    @given(username=short_text, meaning=short_text, ip=ip_st)
    @pytest.mark.asyncio
    async def test_duplicate_signature_rejected(
        self,
        username: str,
        meaning: str,
        ip: str,
    ):
        """Second signature by the same user on the same report raises DuplicateSignatureError."""
        report_id = "RPT-UNIQ-001"
        user = _make_user(username, Role.ANALYST)
        audit = _build_audit()

        # First signature succeeds
        db_first = _build_session_first_sign(report_id)
        svc = SignatureService(db_session=db_first, audit_logger=audit)
        sig = await svc.apply_signature(
            report_id=report_id, user=user, meaning=meaning, ip_address=ip,
        )
        assert sig.user_id == username

        # Second signature by same user is rejected
        db_dup = _build_session_duplicate(report_id, username)
        svc_dup = SignatureService(db_session=db_dup, audit_logger=audit)
        with pytest.raises(DuplicateSignatureError):
            await svc_dup.apply_signature(
                report_id=report_id, user=user, meaning=meaning, ip_address=ip,
            )

    @settings(max_examples=10, deadline=None, suppress_health_check=[HealthCheck.too_slow])
    @given(
        user_a=short_text,
        user_b=short_text,
        meaning=short_text,
        ip=ip_st,
    )
    @pytest.mark.asyncio
    async def test_different_users_can_sign(
        self,
        user_a: str,
        user_b: str,
        meaning: str,
        ip: str,
    ):
        """Two distinct users can each sign the same report (analyst then approver)."""
        # Ensure distinct usernames
        user_b = user_b + "_b" if user_a == user_b else user_b

        report_id = "RPT-UNIQ-002"
        audit = _build_audit()

        # Analyst signs
        analyst = _make_user(user_a, Role.ANALYST)
        db_a = _build_session_first_sign(report_id)
        svc_a = SignatureService(db_session=db_a, audit_logger=audit)
        sig_a = await svc_a.apply_signature(
            report_id=report_id, user=analyst, meaning=meaning, ip_address=ip,
        )
        assert sig_a.user_id == user_a

        # Approver signs (report now analyst_signed)
        approver = _make_user(user_b, Role.APPROVER)
        session_b = AsyncMock()
        session_b.add = MagicMock()
        session_b.commit = AsyncMock()

        report_b = MagicMock(spec=ReportRecord)
        report_b.id = report_id
        report_b.status = ReportStatus.ANALYST_SIGNED

        rpt_result = MagicMock()
        rpt_result.scalars.return_value.first.return_value = report_b
        dup_result = MagicMock()
        dup_result.scalars.return_value.first.return_value = None

        session_b.execute = AsyncMock(side_effect=[rpt_result, dup_result])
        svc_b = SignatureService(db_session=session_b, audit_logger=audit)
        sig_b = await svc_b.apply_signature(
            report_id=report_id, user=approver, meaning=meaning, ip_address=ip,
        )
        assert sig_b.user_id == user_b
