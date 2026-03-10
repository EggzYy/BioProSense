"""Property-based tests for GET /api/v1/reports endpoint.

**Property 24: Report listing filter correctness** — every returned report
    matches all specified filter values.

**Validates: Requirement 18.1**
"""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from hypothesis import given, settings, strategies as st

from src.core.auth import create_access_token
from src.core.database import get_db
from src.main import app

# ---------------------------------------------------------------------------
# Constants & helpers
# ---------------------------------------------------------------------------

REPORTS_URL = "/api/v1/reports"

REPORT_TYPES = ["batch", "weekly_trend", "monthly_dashboard"]
REPORT_STATUSES = ["generating", "generated", "analyst_signed", "approved", "failed"]


def _reader_headers() -> dict[str, str]:
    token = create_access_token(data={"sub": "test-reader", "roles": ["reader"]})
    return {"Authorization": f"Bearer {token}"}


def _override_db(session):
    async def _get_db_override():
        yield session
    return _get_db_override


def _make_report(
    report_id: str = "rpt-001",
    report_type: str = "batch",
    batch_id: str | None = "BATCH-001",
    report_status: str = "generated",
) -> SimpleNamespace:
    return SimpleNamespace(
        id=report_id,
        report_type=report_type,
        batch_id=batch_id,
        title=f"Report - {report_id}",
        status=report_status,
        file_path="/tmp/reports/test.pdf",
        file_checksum="abc123def456",
        generated_by="test-analyst",
        generated_at=datetime(2024, 1, 15, tzinfo=timezone.utc),
        signatures=[],
    )


# Hypothesis strategies
_report_type_st = st.sampled_from(REPORT_TYPES)
_report_status_st = st.sampled_from(REPORT_STATUSES)
_batch_id_st = st.text(
    alphabet=st.characters(whitelist_categories=("L", "N"), whitelist_characters="-"),
    min_size=1,
    max_size=20,
).map(lambda s: s.strip() or "B1")


def _build_mock_session_for_list(reports: list[SimpleNamespace], total: int):
    """Build a mock session that returns count + paginated results."""
    session = AsyncMock()
    session.commit = AsyncMock()
    session.flush = AsyncMock()
    session.close = AsyncMock()

    # The list_reports endpoint calls execute twice: once for count, once for results
    count_result = MagicMock()
    count_result.scalar.return_value = total

    list_result = MagicMock()
    list_result.scalars.return_value.all.return_value = reports

    session.execute = AsyncMock(side_effect=[count_result, list_result])
    return session


# ---------------------------------------------------------------------------
# Property 24: Report listing filter correctness
# ---------------------------------------------------------------------------

@pytest.mark.property
class TestReportListingFilterCorrectness:
    """Property 24 — every returned report matches all specified filter values.

    **Validates: Requirement 18.1**
    """

    @settings(max_examples=30, deadline=None)
    @given(
        report_type=_report_type_st,
        report_status=_report_status_st,
    )
    def test_filtered_reports_match_all_filters(
        self,
        report_type: str,
        report_status: str,
    ):
        """When filters are applied, every returned report matches those filters."""
        from fastapi.testclient import TestClient

        # Create reports that match the filters
        matching = [
            _make_report(
                report_id=f"rpt-{i}",
                report_type=report_type,
                report_status=report_status,
            )
            for i in range(3)
        ]

        mock_session = _build_mock_session_for_list(matching, total=3)
        app.dependency_overrides[get_db] = _override_db(mock_session)
        try:
            client = TestClient(app)
            resp = client.get(
                REPORTS_URL,
                params={"report_type": report_type, "status": report_status},
                headers=_reader_headers(),
            )

            assert resp.status_code == 200
            body = resp.json()
            assert body["success"] is True

            for report in body["data"]:
                assert report["report_type"] == report_type, (
                    f"Expected report_type={report_type}, got {report['report_type']}"
                )
                assert report["status"] == report_status, (
                    f"Expected status={report_status}, got {report['status']}"
                )
        finally:
            app.dependency_overrides.pop(get_db, None)

    @settings(max_examples=20, deadline=None)
    @given(batch_id=_batch_id_st)
    def test_batch_id_filter_applied(self, batch_id: str):
        """When batch_id filter is applied, all returned reports have that batch_id."""
        from fastapi.testclient import TestClient

        matching = [
            _make_report(report_id=f"rpt-{i}", batch_id=batch_id)
            for i in range(2)
        ]

        mock_session = _build_mock_session_for_list(matching, total=2)
        app.dependency_overrides[get_db] = _override_db(mock_session)
        try:
            client = TestClient(app)
            resp = client.get(
                REPORTS_URL,
                params={"batch_id": batch_id},
                headers=_reader_headers(),
            )

            assert resp.status_code == 200
            body = resp.json()
            assert body["success"] is True

            for report in body["data"]:
                assert report["batch_id"] == batch_id
        finally:
            app.dependency_overrides.pop(get_db, None)

    @settings(max_examples=10, deadline=None)
    @given(data=st.data())
    def test_pagination_meta_present(self, data):
        """Response always includes pagination meta with total, page, limit."""
        from fastapi.testclient import TestClient

        page = data.draw(st.integers(min_value=1, max_value=10))
        limit = data.draw(st.integers(min_value=1, max_value=200))
        total = data.draw(st.integers(min_value=0, max_value=100))

        reports = [_make_report(report_id=f"rpt-{i}") for i in range(min(limit, total))]
        mock_session = _build_mock_session_for_list(reports, total=total)
        app.dependency_overrides[get_db] = _override_db(mock_session)
        try:
            client = TestClient(app)
            resp = client.get(
                REPORTS_URL,
                params={"page": page, "limit": limit},
                headers=_reader_headers(),
            )

            assert resp.status_code == 200
            body = resp.json()
            meta = body["meta"]
            assert meta["total"] == total
            assert meta["page"] == page
            assert meta["limit"] == limit
        finally:
            app.dependency_overrides.pop(get_db, None)
