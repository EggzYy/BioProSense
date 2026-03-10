"""Property-based test for Timestamp Consistency (Property 14).

Verifies that ``signature.signed_at`` is timezone-aware UTC and is
greater than or equal to ``report.generated_at`` for any signature
applied to a report.

**Validates: Requirements 3.1, 3.2**
"""

from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest
from hypothesis import HealthCheck, given, settings, strategies as st

from src.core.auth import Role, User
from src.models.reporting import ElectronicSignature, ReportRecord, ReportStatus, SignatureRole
from src.modules.bioprocess.reporting.signature_service import SignatureService

# ---------------------------------------------------------------------------
# Strategies
# ---------------------------------------------------------------------------

short_text = st.text(min_size=1, max_size=20, alphabet=st.characters(whitelist_categories=("L", "N")))
ip_st = st.tuples(
    st.integers(min_value=1, max_value=255),
    st.integers(min_value=0, max_value=255),
    st.integers(min_value=0, max_value=255),
    st.integers(min_value=1, max_value=254),
).map(lambda t: f"{t[0]}.{t[1]}.{t[2]}.{t[3]}")

# Generate report generated_at timestamps in the past (before "now")
generated_at_st = st.datetimes(
    min_value=datetime(2024, 1, 1),
    max_value=datetime(2025, 12, 31),
    timezones=st.just(timezone.utc),
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _build_service(report_id: str, status: str, generated_at: datetime):
    """Build a SignatureService with a mocked report carrying the given generated_at."""
    db = AsyncMock()

    report = MagicMock(spec=ReportRecord)
    report.id = report_id
    report.status = status
    report.generated_at = generated_at

    report_result = MagicMock()
    report_result.scalars.return_value.first.return_value = report

    dup_result = MagicMock()
    dup_result.scalars.return_value.first.return_value = None

    db.execute = AsyncMock(side_effect=[report_result, dup_result])
    db.add = MagicMock()
    db.commit = AsyncMock()

    audit = AsyncMock()
    audit.create_entry = AsyncMock()

    svc = SignatureService(db_session=db, audit_logger=audit)
    return svc, report


# ---------------------------------------------------------------------------
# Property 14: Timestamp Consistency
# ---------------------------------------------------------------------------


@pytest.mark.property
class TestTimestampConsistency:
    """Property 14: Timestamp Consistency.

    For any signature on a report, ``signature.signed_at`` must be
    timezone-aware UTC and ``>= report.generated_at``.

    **Validates: Requirements 3.1, 3.2**
    """

    @settings(max_examples=20, deadline=None, suppress_health_check=[HealthCheck.too_slow])
    @given(
        username=short_text,
        meaning=short_text,
        ip=ip_st,
        generated_at=generated_at_st,
    )
    @pytest.mark.asyncio
    async def test_analyst_signature_timestamp_is_utc_and_after_generated_at(
        self,
        username: str,
        meaning: str,
        ip: str,
        generated_at: datetime,
    ):
        """Analyst signature signed_at is timezone-aware UTC and >= generated_at."""
        svc, report = _build_service("RPT-TS-001", ReportStatus.GENERATED, generated_at)
        user = User(username=username, roles=[Role.ANALYST])

        sig = await svc.apply_signature(
            report_id="RPT-TS-001", user=user, meaning=meaning, ip_address=ip,
        )

        # signed_at must be timezone-aware
        assert sig.signed_at.tzinfo is not None, "signed_at must be timezone-aware"
        # signed_at must be UTC
        assert sig.signed_at.tzinfo == timezone.utc, "signed_at must be UTC"
        # signed_at must be >= report.generated_at
        assert sig.signed_at >= report.generated_at, (
            f"signed_at ({sig.signed_at}) must be >= generated_at ({report.generated_at})"
        )

    @settings(max_examples=20, deadline=None, suppress_health_check=[HealthCheck.too_slow])
    @given(
        username=short_text,
        meaning=short_text,
        ip=ip_st,
        generated_at=generated_at_st,
    )
    @pytest.mark.asyncio
    async def test_approver_signature_timestamp_is_utc_and_after_generated_at(
        self,
        username: str,
        meaning: str,
        ip: str,
        generated_at: datetime,
    ):
        """Approver signature signed_at is timezone-aware UTC and >= generated_at."""
        svc, report = _build_service("RPT-TS-002", ReportStatus.ANALYST_SIGNED, generated_at)
        user = User(username=username, roles=[Role.APPROVER])

        sig = await svc.apply_signature(
            report_id="RPT-TS-002", user=user, meaning=meaning, ip_address=ip,
        )

        assert sig.signed_at.tzinfo is not None, "signed_at must be timezone-aware"
        assert sig.signed_at.tzinfo == timezone.utc, "signed_at must be UTC"
        assert sig.signed_at >= report.generated_at, (
            f"signed_at ({sig.signed_at}) must be >= generated_at ({report.generated_at})"
        )
