"""Property-based tests for GET /api/v1/reports/{report_id}/download endpoint.

**Property 25: Report download content type** — successful download has
    Content-Type application/pdf; missing file returns 404.

**Validates: Requirements 19.1, 19.3**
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

DOWNLOAD_URL = "/api/v1/reports/{report_id}/download"


def _reader_headers() -> dict[str, str]:
    token = create_access_token(data={"sub": "test-reader", "roles": ["reader"]})
    return {"Authorization": f"Bearer {token}"}


def _override_db(session):
    async def _get_db_override():
        yield session
    return _get_db_override


def _make_report(report_id: str, file_path: str = "/tmp/test.pdf") -> SimpleNamespace:
    return SimpleNamespace(
        id=report_id,
        report_type="batch",
        batch_id="BATCH-001",
        title="Test Report",
        status="generated",
        file_path=file_path,
        file_checksum="abc123",
        generated_by="test-analyst",
        generated_at=datetime(2024, 1, 15, tzinfo=timezone.utc),
        signatures=[],
    )


def _build_mock_session_with_report(report):
    """Build a mock session that returns a report from execute."""
    session = AsyncMock()
    session.commit = AsyncMock()
    session.flush = AsyncMock()
    session.close = AsyncMock()

    result_mock = MagicMock()
    result_mock.scalars.return_value.first.return_value = report
    session.execute = AsyncMock(return_value=result_mock)
    return session


def _build_mock_session_no_report():
    """Build a mock session that returns None (report not found)."""
    session = AsyncMock()
    session.commit = AsyncMock()
    session.flush = AsyncMock()
    session.close = AsyncMock()

    result_mock = MagicMock()
    result_mock.scalars.return_value.first.return_value = None
    session.execute = AsyncMock(return_value=result_mock)
    return session


_report_id_st = st.uuids().map(str)


# ---------------------------------------------------------------------------
# Property 25: Report download content type
# ---------------------------------------------------------------------------

@pytest.mark.property
class TestReportDownloadContentType:
    """Property 25 — successful download has Content-Type application/pdf;
    missing file returns 404.

    **Validates: Requirements 19.1, 19.3**
    """

    @settings(max_examples=20, deadline=None)
    @given(report_id=_report_id_st)
    def test_successful_download_returns_pdf_content_type(self, report_id: str):
        """When the report and file exist, response has Content-Type application/pdf."""
        from fastapi.testclient import TestClient

        report = _make_report(report_id, file_path="/tmp/test_report.pdf")
        mock_session = _build_mock_session_with_report(report)
        app.dependency_overrides[get_db] = _override_db(mock_session)

        try:
            with patch("src.api.v1.reports.Path") as mock_path_cls:
                mock_path = MagicMock()
                mock_path.exists.return_value = True
                mock_path.read_bytes.return_value = b"%PDF-1.4 fake pdf content"
                mock_path.name = "test_report.pdf"
                mock_path_cls.return_value = mock_path

                client = TestClient(app)
                resp = client.get(
                    DOWNLOAD_URL.format(report_id=report_id),
                    headers=_reader_headers(),
                )

                assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text}"
                assert resp.headers["content-type"] == "application/pdf"
        finally:
            app.dependency_overrides.pop(get_db, None)

    @settings(max_examples=20, deadline=None)
    @given(report_id=_report_id_st)
    def test_missing_file_returns_404(self, report_id: str):
        """When the report exists but the PDF file is missing on disk, returns 404."""
        from fastapi.testclient import TestClient

        report = _make_report(report_id, file_path="/tmp/nonexistent.pdf")
        mock_session = _build_mock_session_with_report(report)
        app.dependency_overrides[get_db] = _override_db(mock_session)

        try:
            with patch("src.api.v1.reports.Path") as mock_path_cls:
                mock_path = MagicMock()
                mock_path.exists.return_value = False
                mock_path_cls.return_value = mock_path

                client = TestClient(app)
                resp = client.get(
                    DOWNLOAD_URL.format(report_id=report_id),
                    headers=_reader_headers(),
                )

                assert resp.status_code == 404
                body = resp.json()
                assert body["success"] is False
                assert "not found" in body["error"].lower()
        finally:
            app.dependency_overrides.pop(get_db, None)

    @settings(max_examples=20, deadline=None)
    @given(report_id=_report_id_st)
    def test_nonexistent_report_returns_404(self, report_id: str):
        """When the report_id doesn't exist, returns 404."""
        from fastapi.testclient import TestClient

        mock_session = _build_mock_session_no_report()
        app.dependency_overrides[get_db] = _override_db(mock_session)

        try:
            client = TestClient(app)
            resp = client.get(
                DOWNLOAD_URL.format(report_id=report_id),
                headers=_reader_headers(),
            )

            assert resp.status_code == 404
            body = resp.json()
            assert body["success"] is False
            assert body["error_type"] == "ReportNotFoundError"
        finally:
            app.dependency_overrides.pop(get_db, None)
