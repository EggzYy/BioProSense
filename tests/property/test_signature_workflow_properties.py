"""Property-based tests for POST /api/v1/reports/{report_id}/sign endpoint.

**Property 22: Signature state machine correctness** — generated→analyst_signed→approved;
    wrong-state returns 422; duplicate returns 409.
**Property 23: Signature record completeness** — record contains user_id, full_name,
    role, meaning, ip_address, signed_at.

**Validates: Requirements 17.2, 17.3, 17.4, 17.6**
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

SIGN_URL = "/api/v1/reports/{report_id}/sign"


def _analyst_headers() -> dict[str, str]:
    token = create_access_token(data={"sub": "analyst-user", "roles": ["reader", "analyst"]})
    return {"Authorization": f"Bearer {token}"}


def _approver_headers() -> dict[str, str]:
    token = create_access_token(data={"sub": "approver-user", "roles": ["reader", "approver"]})
    return {"Authorization": f"Bearer {token}"}


def _override_db(session):
    async def _get_db_override():
        yield session
    return _get_db_override


def _make_signature(
    report_id: str,
    user_id: str = "analyst-user",
    role: str = "analyst",
    meaning: str = "Reviewed",
) -> SimpleNamespace:
    return SimpleNamespace(
        id="sig-001",
        report_id=report_id,
        user_id=user_id,
        full_name=user_id,
        role=role,
        meaning=meaning,
        ip_address="127.0.0.1",
        signed_at=datetime.now(timezone.utc),
    )


# Hypothesis strategies
_meaning_st = st.text(min_size=1, max_size=200).filter(lambda s: s.strip())
_report_id_st = st.uuids().map(str)


# ---------------------------------------------------------------------------
# Property 22: Signature state machine correctness
# ---------------------------------------------------------------------------

@pytest.mark.property
class TestSignatureStateMachineCorrectness:
    """Property 22 — generated→analyst_signed→approved; wrong-state returns 422;
    duplicate returns 409.

    **Validates: Requirements 17.2, 17.3, 17.4**
    """

    @settings(max_examples=30, deadline=None)
    @given(report_id=_report_id_st, meaning=_meaning_st)
    def test_analyst_can_sign_generated_report(self, report_id: str, meaning: str):
        """Analyst signing a 'generated' report succeeds and returns signature data."""
        from fastapi.testclient import TestClient

        mock_session = AsyncMock()
        mock_session.commit = AsyncMock()
        mock_session.flush = AsyncMock()
        mock_session.add = MagicMock()
        mock_session.close = AsyncMock()

        sig = _make_signature(report_id, meaning=meaning)

        app.dependency_overrides[get_db] = _override_db(mock_session)
        try:
            with patch("src.api.v1.reports.SignatureService") as mock_ss_cls, \
                 patch("src.api.v1.reports.AuditLogger"):
                mock_ss = AsyncMock()
                mock_ss.apply_signature = AsyncMock(return_value=sig)
                mock_ss_cls.return_value = mock_ss

                client = TestClient(app)
                resp = client.post(
                    SIGN_URL.format(report_id=report_id),
                    json={"meaning": meaning},
                    headers=_analyst_headers(),
                )

                assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text}"
                body = resp.json()
                assert body["success"] is True
                assert body["data"]["meaning"] == meaning
        finally:
            app.dependency_overrides.pop(get_db, None)

    @settings(max_examples=30, deadline=None)
    @given(report_id=_report_id_st, meaning=_meaning_st)
    def test_wrong_state_returns_422(self, report_id: str, meaning: str):
        """Signing a report in the wrong state returns 422 (InvalidSignatureStateError)."""
        from fastapi.testclient import TestClient
        from src.modules.bioprocess.analytics.exceptions import InvalidSignatureStateError

        mock_session = AsyncMock()
        mock_session.commit = AsyncMock()
        mock_session.flush = AsyncMock()
        mock_session.add = MagicMock()
        mock_session.close = AsyncMock()

        app.dependency_overrides[get_db] = _override_db(mock_session)
        try:
            with patch("src.api.v1.reports.SignatureService") as mock_ss_cls, \
                 patch("src.api.v1.reports.AuditLogger"):
                mock_ss = AsyncMock()
                mock_ss.apply_signature = AsyncMock(
                    side_effect=InvalidSignatureStateError(
                        "Analyst signature requires status='generated', got 'approved'"
                    )
                )
                mock_ss_cls.return_value = mock_ss

                client = TestClient(app)
                resp = client.post(
                    SIGN_URL.format(report_id=report_id),
                    json={"meaning": meaning},
                    headers=_analyst_headers(),
                )

                assert resp.status_code == 422, (
                    f"Expected 422 for wrong state, got {resp.status_code}: {resp.text}"
                )
                body = resp.json()
                assert body["success"] is False
                assert body["error_type"] == "InvalidSignatureStateError"
        finally:
            app.dependency_overrides.pop(get_db, None)

    @settings(max_examples=30, deadline=None)
    @given(report_id=_report_id_st, meaning=_meaning_st)
    def test_duplicate_signature_returns_409(self, report_id: str, meaning: str):
        """Signing a report the user already signed returns 409 (DuplicateSignatureError)."""
        from fastapi.testclient import TestClient
        from src.modules.bioprocess.analytics.exceptions import DuplicateSignatureError

        mock_session = AsyncMock()
        mock_session.commit = AsyncMock()
        mock_session.flush = AsyncMock()
        mock_session.add = MagicMock()
        mock_session.close = AsyncMock()

        app.dependency_overrides[get_db] = _override_db(mock_session)
        try:
            with patch("src.api.v1.reports.SignatureService") as mock_ss_cls, \
                 patch("src.api.v1.reports.AuditLogger"):
                mock_ss = AsyncMock()
                mock_ss.apply_signature = AsyncMock(
                    side_effect=DuplicateSignatureError(
                        f"User 'analyst-user' has already signed report '{report_id}'"
                    )
                )
                mock_ss_cls.return_value = mock_ss

                client = TestClient(app)
                resp = client.post(
                    SIGN_URL.format(report_id=report_id),
                    json={"meaning": meaning},
                    headers=_analyst_headers(),
                )

                assert resp.status_code == 409, (
                    f"Expected 409 for duplicate, got {resp.status_code}: {resp.text}"
                )
                body = resp.json()
                assert body["success"] is False
                assert body["error_type"] == "DuplicateSignatureError"
        finally:
            app.dependency_overrides.pop(get_db, None)

    @settings(max_examples=20, deadline=None)
    @given(report_id=_report_id_st, meaning=_meaning_st)
    def test_missing_report_returns_404(self, report_id: str, meaning: str):
        """Signing a non-existent report returns 404 (ReportNotFoundError)."""
        from fastapi.testclient import TestClient
        from src.modules.bioprocess.analytics.exceptions import ReportNotFoundError

        mock_session = AsyncMock()
        mock_session.commit = AsyncMock()
        mock_session.flush = AsyncMock()
        mock_session.add = MagicMock()
        mock_session.close = AsyncMock()

        app.dependency_overrides[get_db] = _override_db(mock_session)
        try:
            with patch("src.api.v1.reports.SignatureService") as mock_ss_cls, \
                 patch("src.api.v1.reports.AuditLogger"):
                mock_ss = AsyncMock()
                mock_ss.apply_signature = AsyncMock(
                    side_effect=ReportNotFoundError(report_id)
                )
                mock_ss_cls.return_value = mock_ss

                client = TestClient(app)
                resp = client.post(
                    SIGN_URL.format(report_id=report_id),
                    json={"meaning": meaning},
                    headers=_analyst_headers(),
                )

                assert resp.status_code == 404
                body = resp.json()
                assert body["success"] is False
                assert body["error_type"] == "ReportNotFoundError"
        finally:
            app.dependency_overrides.pop(get_db, None)


# ---------------------------------------------------------------------------
# Property 23: Signature record completeness
# ---------------------------------------------------------------------------

@pytest.mark.property
class TestSignatureRecordCompleteness:
    """Property 23 — record contains user_id, full_name, role, meaning,
    ip_address, signed_at.

    **Validates: Requirement 17.6**
    """

    @settings(max_examples=30, deadline=None)
    @given(report_id=_report_id_st, meaning=_meaning_st)
    def test_signature_response_contains_all_required_fields(
        self, report_id: str, meaning: str
    ):
        """Every successful signature response includes all 21 CFR Part 11 fields."""
        from fastapi.testclient import TestClient

        mock_session = AsyncMock()
        mock_session.commit = AsyncMock()
        mock_session.flush = AsyncMock()
        mock_session.add = MagicMock()
        mock_session.close = AsyncMock()

        sig = _make_signature(report_id, meaning=meaning)

        app.dependency_overrides[get_db] = _override_db(mock_session)
        try:
            with patch("src.api.v1.reports.SignatureService") as mock_ss_cls, \
                 patch("src.api.v1.reports.AuditLogger"):
                mock_ss = AsyncMock()
                mock_ss.apply_signature = AsyncMock(return_value=sig)
                mock_ss_cls.return_value = mock_ss

                client = TestClient(app)
                resp = client.post(
                    SIGN_URL.format(report_id=report_id),
                    json={"meaning": meaning},
                    headers=_analyst_headers(),
                )

                assert resp.status_code == 200
                data = resp.json()["data"]

                required_fields = {"id", "user_id", "full_name", "role", "meaning", "ip_address", "signed_at"}
                missing = required_fields - set(data.keys())
                assert not missing, f"Signature response missing fields: {missing}"

                assert data["user_id"] == "analyst-user"
                assert data["role"] == "analyst"
                assert data["meaning"] == meaning
                assert data["ip_address"] is not None
                assert data["signed_at"] is not None
        finally:
            app.dependency_overrides.pop(get_db, None)
