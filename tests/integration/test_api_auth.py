"""Integration tests for JWT authentication and RBAC enforcement.

Covers:
- All endpoints return 401 without token
- Reader can access GET endpoints but not POST prediction/report endpoints (403)
- Analyst can access POST prediction and report endpoints
- Approver can sign reports
- /health is accessible without auth

Requirements: 9.4
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import status


# ---------------------------------------------------------------------------
# Endpoint collections
# ---------------------------------------------------------------------------

# GET endpoints that require reader-level auth
_GET_ENDPOINTS = [
    "/api/v1/bioprocess/batches",
    "/api/v1/bioprocess/batches/INTG-001",
    "/api/v1/bioprocess/batches/INTG-001/comparison",
    "/api/v1/reports",
]

# POST endpoints that require analyst role
_POST_ANALYST_ENDPOINTS = [
    ("/api/v1/bioprocess/batches/predict-titer", {"batch_id": "INTG-005", "prediction_day": 7}),
    ("/api/v1/bioprocess/batches/predict-viability", {"batch_id": "INTG-005", "current_day": 5, "forecast_hours": 24}),
    ("/api/v1/bioprocess/batches/classify-impurity", {"batch_id": "INTG-005", "prediction_day": 7}),
    ("/api/v1/bioprocess/batches/predict-downstream-yield", {"batch_id": "INTG-005", "prediction_day": 7}),
    ("/api/v1/reports/batch/INTG-001", None),
    ("/api/v1/reports/monthly-dashboard", {"year": 2024, "month": 3}),
]

# GET endpoints that require auth (for PSI monitoring)
_GET_AUTH_ENDPOINTS = [
    "/api/v1/bioprocess/monitor/psi/TiterPredictor",
]


# =========================================================================
# 1. No-auth → 401
# =========================================================================


@pytest.mark.integration
class TestAuthEnforcement401:
    """All endpoints except /health return 401 without a token."""

    @pytest.mark.asyncio
    @pytest.mark.parametrize("url", _GET_ENDPOINTS + _GET_AUTH_ENDPOINTS)
    async def test_get_endpoints_require_auth(self, client, url):
        resp = await client.get(url)
        assert resp.status_code == status.HTTP_401_UNAUTHORIZED, f"GET {url} should require auth"

    @pytest.mark.asyncio
    @pytest.mark.parametrize("url,body", _POST_ANALYST_ENDPOINTS)
    async def test_post_endpoints_require_auth(self, client, url, body):
        if body is not None:
            resp = await client.post(url, json=body)
        else:
            resp = await client.post(url)
        assert resp.status_code == status.HTTP_401_UNAUTHORIZED, f"POST {url} should require auth"

    @pytest.mark.asyncio
    async def test_sign_endpoint_requires_auth(self, client):
        resp = await client.post(
            "/api/v1/reports/RPT-001/sign",
            json={"meaning": "Review"},
        )
        assert resp.status_code == status.HTTP_401_UNAUTHORIZED

    @pytest.mark.asyncio
    async def test_report_detail_requires_auth(self, client):
        resp = await client.get("/api/v1/reports/RPT-001")
        assert resp.status_code == status.HTTP_401_UNAUTHORIZED

    @pytest.mark.asyncio
    async def test_report_download_requires_auth(self, client):
        resp = await client.get("/api/v1/reports/RPT-001/download")
        assert resp.status_code == status.HTTP_401_UNAUTHORIZED

    @pytest.mark.asyncio
    async def test_report_signatures_requires_auth(self, client):
        resp = await client.get("/api/v1/reports/RPT-001/signatures")
        assert resp.status_code == status.HTTP_401_UNAUTHORIZED


# =========================================================================
# 2. /health is unauthenticated
# =========================================================================


@pytest.mark.integration
class TestHealthNoAuth:
    @pytest.mark.asyncio
    async def test_health_accessible_without_auth(self, client):
        resp = await client.get("/health")
        assert resp.status_code == status.HTTP_200_OK
        assert resp.json()["status"] == "ok"


# =========================================================================
# 3. Reader role — GET allowed, POST denied
# =========================================================================


@pytest.mark.integration
class TestReaderRole:
    @pytest.mark.asyncio
    async def test_reader_can_list_batches(self, client, reader_headers):
        resp = await client.get("/api/v1/bioprocess/batches", headers=reader_headers)
        assert resp.status_code == status.HTTP_200_OK

    @pytest.mark.asyncio
    async def test_reader_can_get_batch_detail(self, client, reader_headers):
        resp = await client.get("/api/v1/bioprocess/batches/INTG-001", headers=reader_headers)
        assert resp.status_code == status.HTTP_200_OK

    @pytest.mark.asyncio
    async def test_reader_can_list_reports(self, client, reader_headers):
        resp = await client.get("/api/v1/reports", headers=reader_headers)
        assert resp.status_code == status.HTTP_200_OK

    @pytest.mark.asyncio
    async def test_reader_cannot_predict_titer(self, client, reader_headers):
        resp = await client.post(
            "/api/v1/bioprocess/batches/predict-titer",
            json={"batch_id": "INTG-005", "prediction_day": 7},
            headers=reader_headers,
        )
        assert resp.status_code == status.HTTP_403_FORBIDDEN

    @pytest.mark.asyncio
    async def test_reader_cannot_predict_viability(self, client, reader_headers):
        resp = await client.post(
            "/api/v1/bioprocess/batches/predict-viability",
            json={"batch_id": "INTG-005", "current_day": 5, "forecast_hours": 24},
            headers=reader_headers,
        )
        assert resp.status_code == status.HTTP_403_FORBIDDEN

    @pytest.mark.asyncio
    async def test_reader_cannot_classify_impurity(self, client, reader_headers):
        resp = await client.post(
            "/api/v1/bioprocess/batches/classify-impurity",
            json={"batch_id": "INTG-005", "prediction_day": 7},
            headers=reader_headers,
        )
        assert resp.status_code == status.HTTP_403_FORBIDDEN

    @pytest.mark.asyncio
    async def test_reader_cannot_predict_yield(self, client, reader_headers):
        resp = await client.post(
            "/api/v1/bioprocess/batches/predict-downstream-yield",
            json={"batch_id": "INTG-005", "prediction_day": 7},
            headers=reader_headers,
        )
        assert resp.status_code == status.HTTP_403_FORBIDDEN

    @pytest.mark.asyncio
    async def test_reader_cannot_generate_batch_report(self, client, reader_headers):
        resp = await client.post("/api/v1/reports/batch/INTG-001", headers=reader_headers)
        assert resp.status_code == status.HTTP_403_FORBIDDEN

    @pytest.mark.asyncio
    async def test_reader_cannot_generate_weekly_trend(self, client, reader_headers):
        resp = await client.post("/api/v1/reports/weekly-trend", headers=reader_headers)
        assert resp.status_code == status.HTTP_403_FORBIDDEN

    @pytest.mark.asyncio
    async def test_reader_cannot_generate_monthly_dashboard(self, client, reader_headers):
        resp = await client.post(
            "/api/v1/reports/monthly-dashboard",
            json={"year": 2024, "month": 3},
            headers=reader_headers,
        )
        assert resp.status_code == status.HTTP_403_FORBIDDEN

    @pytest.mark.asyncio
    async def test_reader_cannot_sign_report(self, client, reader_headers):
        resp = await client.post(
            "/api/v1/reports/RPT-001/sign",
            json={"meaning": "Review"},
            headers=reader_headers,
        )
        assert resp.status_code == status.HTTP_403_FORBIDDEN


# =========================================================================
# 4. Analyst role — POST prediction/report allowed
# =========================================================================


@pytest.mark.integration
class TestAnalystRole:
    @pytest.mark.asyncio
    async def test_analyst_can_predict_titer(self, client, analyst_headers):
        """Analyst can POST to titer prediction (may get 422 for non-in-progress, but not 403)."""
        _API = "src.api.v1.bioprocess"
        with (
            patch(f"{_API}.FeatureEngineer") as fe_cls,
            patch(f"{_API}.TiterPredictor") as tp_cls,
            patch(f"{_API}.AuditLogger") as al_cls,
        ):
            fe = AsyncMock()
            from src.schemas.predictive_models import FeatureVector
            from datetime import datetime, timezone
            fe.engineer_features.return_value = FeatureVector(
                batch_id="BIO-2024-001", prediction_day=7,
                features={"pH_mean": 7.0}, feature_names=["pH_mean"],
                timestamp=datetime.now(timezone.utc),
            )
            fe_cls.return_value = fe
            tp = MagicMock()
            tp.predict.return_value = {
                "predicted_titer_g_l": 4.0,
                "confidence_interval_90": (3.5, 4.5),
                "model_version": "1.0.0",
            }
            tp_cls.return_value = tp
            al = AsyncMock()
            al.create_entry = AsyncMock()
            al_cls.return_value = al

            resp = await client.post(
                "/api/v1/bioprocess/batches/predict-titer",
                json={"batch_id": "INTG-005", "prediction_day": 7},
                headers=analyst_headers,
            )
        # Should not be 403
        assert resp.status_code != status.HTTP_403_FORBIDDEN

    @pytest.mark.asyncio
    async def test_analyst_can_generate_batch_report(self, client, analyst_headers):
        from src.models.reporting import ReportRecord
        from datetime import datetime, timezone
        report = ReportRecord()
        report.id = "RPT-TEST"
        report.report_type = "batch"
        report.batch_id = "INTG-001"
        report.title = "Test"
        report.status = "generated"
        report.file_path = "/tmp/test.pdf"
        report.file_checksum = "abc"
        report.generated_by = "test-analyst"
        report.generated_at = datetime.now(timezone.utc)
        report.signatures = []

        with (
            patch("src.api.v1.reports.ReportOrchestrator") as orch_cls,
            patch("src.api.v1.reports.DataIntegrityVerifier"),
        ):
            orch = AsyncMock()
            orch.generate_batch_report.return_value = report
            orch_cls.return_value = orch

            resp = await client.post("/api/v1/reports/batch/INTG-001", headers=analyst_headers)

        assert resp.status_code != status.HTTP_403_FORBIDDEN


# =========================================================================
# 5. Approver role — can sign reports
# =========================================================================


@pytest.mark.integration
class TestApproverRole:
    @pytest.mark.asyncio
    async def test_approver_can_sign_report(self, client, approver_headers):
        from src.models.reporting import ElectronicSignature
        from datetime import datetime, timezone
        from uuid import uuid4

        sig = ElectronicSignature()
        sig.id = str(uuid4())
        sig.report_id = "RPT-001"
        sig.user_id = "test-approver"
        sig.full_name = "Test Approver"
        sig.role = "approver"
        sig.meaning = "Approved"
        sig.ip_address = "127.0.0.1"
        sig.signed_at = datetime.now(timezone.utc)

        with patch("src.api.v1.reports.SignatureService") as svc_cls:
            svc = AsyncMock()
            svc.apply_signature.return_value = sig
            svc_cls.return_value = svc

            resp = await client.post(
                "/api/v1/reports/RPT-001/sign",
                json={"meaning": "Approved for release"},
                headers=approver_headers,
            )

        assert resp.status_code == status.HTTP_200_OK
        assert resp.json()["data"]["role"] == "approver"
