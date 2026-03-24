"""Integration tests for all bioprocess analytics API endpoints.

Tests cover:
- Batch comparison (POST /api/v1/bioprocess/batches/compare)
- Golden batch identification (POST /api/v1/bioprocess/batches/golden)
- Multivariate analysis (POST /api/v1/bioprocess/batches/{batch_id}/mva)
- Deviation score (POST /api/v1/bioprocess/batches/{batch_id}/deviation)
- SPC chart generation (POST /api/v1/bioprocess/batches/{batch_id}/spc)
- Correlation analysis (POST /api/v1/bioprocess/batches/{batch_id}/correlation)
- Authentication and authorization
- Rate limiting
- Error responses (404, 422, 500)

Requirements: All requirements
"""

import pytest
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pandas as pd
import plotly.graph_objects as go
from fastapi import status
from httpx import ASGITransport, AsyncClient

from src.core.auth import create_access_token
from src.main import app
from src.modules.bioprocess.analytics.batch_analyzer import (
    ComparisonResult,
    GoldenBatchResult,
    MVAResults,
)
from src.modules.bioprocess.analytics.correlation import CorrelationResult
from src.modules.bioprocess.analytics.exceptions import (
    AlignmentError,
    BatchNotFoundError,
    InsufficientDataError,
)
from src.modules.bioprocess.analytics.spc import (
    ControlLimits,
    SPCChartResult,
    SPCViolation,
)

_transport = ASGITransport(app=app)

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

BASE_URL = "http://test"
COMPARE_URL = "/api/v1/bioprocess/batches/compare"
GOLDEN_URL = "/api/v1/bioprocess/batches/golden"


def _mva_url(batch_id: str) -> str:
    return f"/api/v1/bioprocess/batches/{batch_id}/mva"


def _deviation_url(batch_id: str) -> str:
    return f"/api/v1/bioprocess/batches/{batch_id}/deviation"


def _spc_url(batch_id: str) -> str:
    return f"/api/v1/bioprocess/batches/{batch_id}/spc"


def _correlation_url(batch_id: str) -> str:
    return f"/api/v1/bioprocess/batches/{batch_id}/correlation"


@pytest.fixture()
def analyst_headers() -> dict[str, str]:
    """JWT headers for analyst-role user."""
    token = create_access_token(data={"sub": "int-analyst", "roles": ["reader", "analyst"]})
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def reader_headers() -> dict[str, str]:
    """JWT headers for reader-only user."""
    token = create_access_token(data={"sub": "int-reader", "roles": ["reader"]})
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def approver_headers() -> dict[str, str]:
    """JWT headers for approver-role user."""
    token = create_access_token(data={"sub": "int-approver", "roles": ["reader", "approver"]})
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def admin_headers() -> dict[str, str]:
    """JWT headers for admin-role user."""
    token = create_access_token(data={"sub": "int-admin", "roles": ["admin"]})
    return {"Authorization": f"Bearer {token}"}


def _mock_rate_limiter(allowed: bool = True, count: int = 1, retry_after: int = 0):
    """Return a context-manager patch for the rate limiter."""
    ctx = patch("src.core.rate_limit.get_rate_limiter")
    mock_get = ctx.start()
    limiter = AsyncMock()
    limiter.check_rate_limit.return_value = (allowed, count, retry_after)
    mock_get.return_value = limiter
    return ctx, limiter


def _mock_comparison_result(**overrides) -> ComparisonResult:
    defaults = dict(
        aligned_data=MagicMock(to_dict=lambda orient: {"data": [[7.0, 50.0]]}),
        reference_batch="BIO-2024-001",
        deviation_scores={"BIO-2024-001": 0.0, "BIO-2024-002": 5.2},
        alignment_method="interpolation",
        timestamp=datetime.utcnow().isoformat(),
    )
    defaults.update(overrides)
    return ComparisonResult(**defaults)


def _mock_golden_result(**overrides) -> GoldenBatchResult:
    defaults = dict(
        golden_batch_id="BIO-2024-001",
        scores={"BIO-2024-001": 92.5, "BIO-2024-002": 85.3},
        criteria_weights={"final_titer_g_l": 0.35, "final_viability_pct": 0.25,
                          "process_stability": 0.20, "impurity_score": 0.20},
        individual_scores={
            "BIO-2024-001": {"final_titer_g_l": 95.0, "final_viability_pct": 90.0,
                             "process_stability": 88.0, "impurity_score": 92.0},
            "BIO-2024-002": {"final_titer_g_l": 88.0, "final_viability_pct": 82.0,
                             "process_stability": 80.0, "impurity_score": 85.0},
        },
        timestamp=datetime.utcnow().isoformat(),
    )
    defaults.update(overrides)
    return GoldenBatchResult(**defaults)


def _mock_mva_result(**overrides) -> MVAResults:
    defaults = dict(
        pca_scores=[[1.0, 2.0, 3.0], [4.0, 5.0, 6.0]],
        pca_loadings=[[0.5, 0.3, 0.2], [0.4, 0.4, 0.2], [0.1, 0.3, 0.6]],
        explained_variance=[0.5, 0.3, 0.2],
        pls_coefficients=None,
        feature_names=["pH", "DO", "temperature"],
        timestamp=datetime.utcnow().isoformat(),
    )
    defaults.update(overrides)
    return MVAResults(**defaults)


def _mock_correlation_result(**overrides) -> CorrelationResult:
    pearson = pd.DataFrame(
        [[1.0, 0.85], [0.85, 1.0]],
        index=["pH", "DO"], columns=["pH", "DO"],
    )
    spearman = pd.DataFrame(
        [[1.0, 0.82], [0.82, 1.0]],
        index=["pH", "DO"], columns=["pH", "DO"],
    )
    defaults = dict(
        pearson_matrix=pearson,
        spearman_matrix=spearman,
        significant_correlations=[("pH", "DO", 0.85)],
        quality_correlations={},
        timestamp=datetime.utcnow().isoformat(),
    )
    defaults.update(overrides)
    return CorrelationResult(**defaults)


def _mock_spc_result(batch_id: str = "BIO-2024-001", **overrides) -> SPCChartResult:
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=[1, 2, 3], y=[7.0, 7.1, 6.9]))
    defaults = dict(
        figure=fig,
        control_limits=ControlLimits(ucl=7.3, lcl=6.7, center_line=7.0, sigma=0.1),
        violations=[
            SPCViolation(
                rule_number=1,
                rule_description="One point beyond 3σ",
                violation_indices=[15],
                timestamps=["2024-01-01T10:00:00"],
                severity="critical",
            )
        ],
        data_points=50,
        parameter_name="pH",
        batch_id=batch_id,
    )
    defaults.update(overrides)
    return SPCChartResult(**defaults)


def _spc_db_override(batch_id: str, n_points: int = 50, batch_exists: bool = True):
    """Return a dependency override for the SPC endpoint's direct DB queries."""
    from src.core.database import get_db

    async def mock_get_db():
        mock_db = AsyncMock()

        async def mock_execute(query, params=None):
            result_obj = MagicMock()
            if "SELECT batch_id FROM batches" in str(query):
                result_obj.fetchone.return_value = (batch_id,) if batch_exists else None
            else:
                result_obj.fetchall.return_value = [
                    (datetime(2024, 1, 1) + timedelta(hours=i), 7.0 + (i % 3) * 0.1)
                    for i in range(n_points)
                ]
            return result_obj

        mock_db.execute = mock_execute
        yield mock_db

    app.dependency_overrides[get_db] = mock_get_db
    return get_db


# =========================================================================
# 1. Batch Comparison Integration Tests
# =========================================================================

@pytest.mark.integration
class TestBatchComparisonIntegration:
    """Integration tests for POST /api/v1/bioprocess/batches/compare."""

    @pytest.mark.asyncio
    async def test_compare_batches_success(self, analyst_headers):
        """Successful comparison with interpolation alignment."""
        data = {
            "batch_ids": ["BIO-2024-001", "BIO-2024-002"],
            "metrics": ["pH", "DO"],
            "reference_batch": "BIO-2024-001",
            "alignment_method": "interpolation",
        }
        with patch("src.api.v1.bioprocess.BatchAnalyzer") as cls:
            analyzer = AsyncMock()
            analyzer.compare_batches.return_value = _mock_comparison_result()
            cls.return_value = analyzer
            rl_ctx, _ = _mock_rate_limiter()
            try:
                async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                    resp = await client.post(COMPARE_URL, json=data, headers=analyst_headers)
                assert resp.status_code == status.HTTP_200_OK
                body = resp.json()
                assert body["success"] is True
                assert "aligned_data" in body["data"]
                assert body["data"]["reference_batch"] == "BIO-2024-001"
                assert "deviation_scores" in body["data"]
            finally:
                rl_ctx.stop()

    @pytest.mark.asyncio
    async def test_compare_batches_dtw_method(self, analyst_headers):
        """Successful comparison with DTW alignment method."""
        data = {
            "batch_ids": ["BIO-2024-001", "BIO-2024-002", "BIO-2024-003"],
            "metrics": ["pH", "temperature"],
            "alignment_method": "dtw",
        }
        result = _mock_comparison_result(alignment_method="dtw")
        with patch("src.api.v1.bioprocess.BatchAnalyzer") as cls:
            analyzer = AsyncMock()
            analyzer.compare_batches.return_value = result
            cls.return_value = analyzer
            rl_ctx, _ = _mock_rate_limiter()
            try:
                async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                    resp = await client.post(COMPARE_URL, json=data, headers=analyst_headers)
                assert resp.status_code == status.HTTP_200_OK
                assert resp.json()["data"]["alignment_method"] == "dtw"
            finally:
                rl_ctx.stop()

    @pytest.mark.asyncio
    async def test_compare_batches_validation_too_few(self, analyst_headers):
        """Validation error when fewer than 2 batch IDs provided."""
        data = {"batch_ids": ["BIO-2024-001"], "metrics": ["pH"], "alignment_method": "interpolation"}
        async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
            resp = await client.post(COMPARE_URL, json=data, headers=analyst_headers)
        assert resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY

    @pytest.mark.asyncio
    async def test_compare_batches_validation_invalid_metric(self, analyst_headers):
        """Validation error for invalid metric name."""
        data = {
            "batch_ids": ["BIO-2024-001", "BIO-2024-002"],
            "metrics": ["invalid_metric"],
            "alignment_method": "interpolation",
        }
        async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
            resp = await client.post(COMPARE_URL, json=data, headers=analyst_headers)
        assert resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY

    @pytest.mark.asyncio
    async def test_compare_batches_batch_not_found(self, analyst_headers):
        """404 when a batch ID does not exist."""
        data = {
            "batch_ids": ["BIO-2024-001", "BIO-9999-999"],
            "metrics": ["pH"],
            "alignment_method": "interpolation",
        }
        with patch("src.api.v1.bioprocess.BatchAnalyzer") as cls:
            analyzer = AsyncMock()
            analyzer.compare_batches.side_effect = BatchNotFoundError("BIO-9999-999")
            cls.return_value = analyzer
            rl_ctx, _ = _mock_rate_limiter()
            try:
                async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                    resp = await client.post(COMPARE_URL, json=data, headers=analyst_headers)
                assert resp.status_code == status.HTTP_404_NOT_FOUND
                assert "BIO-9999-999" in resp.json()["error"]
            finally:
                rl_ctx.stop()

    @pytest.mark.asyncio
    async def test_compare_batches_alignment_error(self, analyst_headers):
        """422 when alignment fails."""
        data = {
            "batch_ids": ["BIO-2024-001", "BIO-2024-002"],
            "metrics": ["pH"],
            "alignment_method": "dtw",
        }
        with patch("src.api.v1.bioprocess.BatchAnalyzer") as cls:
            analyzer = AsyncMock()
            analyzer.compare_batches.side_effect = AlignmentError(
                ["BIO-2024-001", "BIO-2024-002"], "No overlapping time ranges"
            )
            cls.return_value = analyzer
            rl_ctx, _ = _mock_rate_limiter()
            try:
                async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                    resp = await client.post(COMPARE_URL, json=data, headers=analyst_headers)
                assert resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
            finally:
                rl_ctx.stop()

    @pytest.mark.asyncio
    async def test_compare_batches_internal_error(self, analyst_headers):
        """500 on unexpected exception."""
        data = {
            "batch_ids": ["BIO-2024-001", "BIO-2024-002"],
            "metrics": ["pH"],
            "alignment_method": "interpolation",
        }
        with patch("src.api.v1.bioprocess.BatchAnalyzer") as cls:
            analyzer = AsyncMock()
            analyzer.compare_batches.side_effect = RuntimeError("unexpected")
            cls.return_value = analyzer
            rl_ctx, _ = _mock_rate_limiter()
            try:
                async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                    resp = await client.post(COMPARE_URL, json=data, headers=analyst_headers)
                assert resp.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR
            finally:
                rl_ctx.stop()


# =========================================================================
# 2. Golden Batch Identification Integration Tests
# =========================================================================

@pytest.mark.integration
class TestGoldenBatchIntegration:
    """Integration tests for POST /api/v1/bioprocess/batches/golden."""

    @pytest.mark.asyncio
    async def test_golden_batch_success(self, analyst_headers):
        """Successful golden batch identification with default criteria."""
        data = {"candidate_batches": ["BIO-2024-001", "BIO-2024-002"]}
        with patch("src.api.v1.bioprocess.BatchAnalyzer") as cls:
            analyzer = AsyncMock()
            analyzer.identify_golden_batch.return_value = _mock_golden_result()
            cls.return_value = analyzer
            async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                resp = await client.post(GOLDEN_URL, json=data, headers=analyst_headers)
            assert resp.status_code == status.HTTP_200_OK
            body = resp.json()
            assert body["success"] is True
            assert body["data"]["golden_batch_id"] == "BIO-2024-001"
            assert "scores" in body["data"]
            assert "criteria_weights" in body["data"]
            assert "individual_scores" in body["data"]

    @pytest.mark.asyncio
    async def test_golden_batch_default_criteria(self, analyst_headers):
        """Verify default criteria weights are used when none provided."""
        data = {"candidate_batches": ["BIO-2024-001", "BIO-2024-002"]}
        with patch("src.api.v1.bioprocess.BatchAnalyzer") as cls:
            analyzer = AsyncMock()
            analyzer.identify_golden_batch.return_value = _mock_golden_result()
            cls.return_value = analyzer
            async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                resp = await client.post(GOLDEN_URL, json=data, headers=analyst_headers)
            assert resp.status_code == status.HTTP_200_OK
            call_kwargs = analyzer.identify_golden_batch.call_args.kwargs
            assert call_kwargs["quality_criteria"] is None

    @pytest.mark.asyncio
    async def test_golden_batch_custom_criteria(self, analyst_headers):
        """Custom quality criteria weights accepted."""
        data = {
            "candidate_batches": ["BIO-2024-001", "BIO-2024-002"],
            "quality_criteria": {"titer": 0.5, "viability": 0.5},
        }
        with patch("src.api.v1.bioprocess.BatchAnalyzer") as cls:
            analyzer = AsyncMock()
            analyzer.identify_golden_batch.return_value = _mock_golden_result()
            cls.return_value = analyzer
            async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                resp = await client.post(GOLDEN_URL, json=data, headers=analyst_headers)
            assert resp.status_code == status.HTTP_200_OK

    @pytest.mark.asyncio
    async def test_golden_batch_reader_denied(self, reader_headers):
        """Reader role is denied access (403)."""
        data = {"candidate_batches": ["BIO-2024-001", "BIO-2024-002"]}
        async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
            resp = await client.post(GOLDEN_URL, json=data, headers=reader_headers)
        assert resp.status_code == status.HTTP_403_FORBIDDEN

    @pytest.mark.asyncio
    async def test_golden_batch_analyst_allowed(self, analyst_headers):
        """Analyst role is allowed."""
        data = {"candidate_batches": ["BIO-2024-001", "BIO-2024-002"]}
        with patch("src.api.v1.bioprocess.BatchAnalyzer") as cls:
            analyzer = AsyncMock()
            analyzer.identify_golden_batch.return_value = _mock_golden_result()
            cls.return_value = analyzer
            async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                resp = await client.post(GOLDEN_URL, json=data, headers=analyst_headers)
            assert resp.status_code == status.HTTP_200_OK

    @pytest.mark.asyncio
    async def test_golden_batch_approver_allowed(self, approver_headers):
        """Approver role is allowed."""
        data = {"candidate_batches": ["BIO-2024-001", "BIO-2024-002"]}
        with patch("src.api.v1.bioprocess.BatchAnalyzer") as cls:
            analyzer = AsyncMock()
            analyzer.identify_golden_batch.return_value = _mock_golden_result()
            cls.return_value = analyzer
            async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                resp = await client.post(GOLDEN_URL, json=data, headers=approver_headers)
            assert resp.status_code == status.HTTP_200_OK

    @pytest.mark.asyncio
    async def test_golden_batch_not_found(self, analyst_headers):
        """404 when candidate batch not found."""
        data = {"candidate_batches": ["BIO-2024-001", "BIO-9999-999"]}
        with patch("src.api.v1.bioprocess.BatchAnalyzer") as cls:
            analyzer = AsyncMock()
            analyzer.identify_golden_batch.side_effect = BatchNotFoundError("BIO-9999-999")
            cls.return_value = analyzer
            async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                resp = await client.post(GOLDEN_URL, json=data, headers=analyst_headers)
            assert resp.status_code == status.HTTP_404_NOT_FOUND

    @pytest.mark.asyncio
    async def test_golden_batch_validation_too_few(self, analyst_headers):
        """Validation error with fewer than 2 candidates."""
        data = {"candidate_batches": ["BIO-2024-001"]}
        async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
            resp = await client.post(GOLDEN_URL, json=data, headers=analyst_headers)
        assert resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY


# =========================================================================
# 3. Multivariate Analysis Integration Tests
# =========================================================================

@pytest.mark.integration
class TestMultivariateAnalysisIntegration:
    """Integration tests for POST /api/v1/bioprocess/batches/{batch_id}/mva."""

    @pytest.mark.asyncio
    async def test_mva_success(self, analyst_headers):
        """Successful PCA analysis."""
        batch_id = "BIO-2024-001"
        data = {
            "batch_id": batch_id,
            "variables": ["pH", "DO", "temperature"],
            "n_components": 3,
        }
        with patch("src.api.v1.bioprocess.BatchAnalyzer") as cls:
            analyzer = AsyncMock()
            analyzer.multivariate_analysis.return_value = _mock_mva_result()
            cls.return_value = analyzer
            async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                resp = await client.post(_mva_url(batch_id), json=data, headers=analyst_headers)
            assert resp.status_code == status.HTTP_200_OK
            body = resp.json()
            assert body["success"] is True
            assert "pca_scores" in body["data"]
            assert "pca_loadings" in body["data"]
            assert "explained_variance" in body["data"]
            assert body["data"]["feature_names"] == ["pH", "DO", "temperature"]

    @pytest.mark.asyncio
    async def test_mva_with_pls(self, analyst_headers):
        """PCA + PLS analysis with target variable."""
        batch_id = "BIO-2024-001"
        data = {
            "batch_id": batch_id,
            "variables": ["pH", "DO", "temperature"],
            "n_components": 2,
            "include_pls": True,
            "target_variable": "titer",
        }
        result = _mock_mva_result(pls_coefficients=[0.3, 0.5, 0.2])
        with patch("src.api.v1.bioprocess.BatchAnalyzer") as cls:
            analyzer = AsyncMock()
            analyzer.multivariate_analysis.return_value = result
            cls.return_value = analyzer
            async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                resp = await client.post(_mva_url(batch_id), json=data, headers=analyst_headers)
            assert resp.status_code == status.HTTP_200_OK
            assert resp.json()["data"]["pls_coefficients"] is not None

    @pytest.mark.asyncio
    async def test_mva_batch_not_found(self, analyst_headers):
        """404 when batch does not exist."""
        batch_id = "BIO-9999-999"
        data = {"batch_id": batch_id, "variables": ["pH", "DO", "temperature"]}
        with patch("src.api.v1.bioprocess.BatchAnalyzer") as cls:
            analyzer = AsyncMock()
            analyzer.multivariate_analysis.side_effect = BatchNotFoundError(batch_id)
            cls.return_value = analyzer
            async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                resp = await client.post(_mva_url(batch_id), json=data, headers=analyst_headers)
            assert resp.status_code == status.HTTP_404_NOT_FOUND

    @pytest.mark.asyncio
    async def test_mva_insufficient_data(self, analyst_headers):
        """422 when insufficient data for analysis."""
        batch_id = "BIO-2024-001"
        data = {"batch_id": batch_id, "variables": ["pH", "DO", "temperature"]}
        with patch("src.api.v1.bioprocess.BatchAnalyzer") as cls:
            analyzer = AsyncMock()
            analyzer.multivariate_analysis.side_effect = InsufficientDataError(
                "multivariate analysis", required=20, available=5
            )
            cls.return_value = analyzer
            async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                resp = await client.post(_mva_url(batch_id), json=data, headers=analyst_headers)
            assert resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY

    @pytest.mark.asyncio
    async def test_mva_invalid_components(self, analyst_headers):
        """Validation error when n_components > number of variables."""
        batch_id = "BIO-2024-001"
        data = {
            "batch_id": batch_id,
            "variables": ["pH", "DO", "temperature"],
            "n_components": 5,
        }
        async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
            resp = await client.post(_mva_url(batch_id), json=data, headers=analyst_headers)
        assert resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY


# =========================================================================
# 4. Deviation Score Integration Tests
# =========================================================================

@pytest.mark.integration
class TestDeviationScoreIntegration:
    """Integration tests for POST /api/v1/bioprocess/batches/{batch_id}/deviation."""

    @pytest.mark.asyncio
    async def test_deviation_success(self, analyst_headers):
        """Successful deviation score calculation."""
        batch_id = "BIO-2024-001"
        data = {
            "reference_batch": "BIO-2024-002",
            "variables": ["pH", "DO", "temperature"],
        }
        mock_result = {
            "overall_score": 12.5,
            "deviation_level": "moderate",
            "pH": {"score": 8.0, "level": "acceptable"},
            "DO": {"score": 15.0, "level": "moderate"},
            "temperature": {"score": 14.5, "level": "moderate"},
        }
        with patch("src.api.v1.bioprocess.BatchAnalyzer") as cls:
            analyzer = AsyncMock()
            analyzer.calculate_deviation_score.return_value = mock_result
            cls.return_value = analyzer
            async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                resp = await client.post(_deviation_url(batch_id), json=data, headers=analyst_headers)
            assert resp.status_code == status.HTTP_200_OK
            body = resp.json()
            assert body["success"] is True
            assert body["data"]["overall_score"] == 12.5

    @pytest.mark.asyncio
    async def test_deviation_batch_not_found(self, analyst_headers):
        """404 when batch does not exist."""
        batch_id = "BIO-9999-999"
        data = {"reference_batch": "BIO-2024-002"}
        with patch("src.api.v1.bioprocess.BatchAnalyzer") as cls:
            analyzer = AsyncMock()
            analyzer.calculate_deviation_score.side_effect = BatchNotFoundError(batch_id)
            cls.return_value = analyzer
            async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                resp = await client.post(_deviation_url(batch_id), json=data, headers=analyst_headers)
            assert resp.status_code == status.HTTP_404_NOT_FOUND

    @pytest.mark.asyncio
    async def test_deviation_alignment_error(self, analyst_headers):
        """422 when alignment fails between batches."""
        batch_id = "BIO-2024-001"
        data = {"reference_batch": "BIO-2024-002"}
        with patch("src.api.v1.bioprocess.BatchAnalyzer") as cls:
            analyzer = AsyncMock()
            analyzer.calculate_deviation_score.side_effect = AlignmentError(
                [batch_id, "BIO-2024-002"], "No overlapping time ranges"
            )
            cls.return_value = analyzer
            async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                resp = await client.post(_deviation_url(batch_id), json=data, headers=analyst_headers)
            assert resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY

    @pytest.mark.asyncio
    async def test_deviation_self_comparison(self, analyst_headers):
        """Self-comparison returns zero deviation."""
        batch_id = "BIO-2024-001"
        data = {"reference_batch": "BIO-2024-001"}
        mock_result = {"overall_score": 0.0, "deviation_level": "acceptable"}
        with patch("src.api.v1.bioprocess.BatchAnalyzer") as cls:
            analyzer = AsyncMock()
            analyzer.calculate_deviation_score.return_value = mock_result
            cls.return_value = analyzer
            async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                resp = await client.post(_deviation_url(batch_id), json=data, headers=analyst_headers)
            assert resp.status_code == status.HTTP_200_OK
            assert resp.json()["data"]["overall_score"] == 0.0


# =========================================================================
# 5. SPC Chart Generation Integration Tests
# =========================================================================

@pytest.mark.integration
class TestSPCChartIntegration:
    """Integration tests for POST /api/v1/bioprocess/batches/{batch_id}/spc."""

    @pytest.mark.asyncio
    async def test_spc_success(self, analyst_headers):
        """Successful SPC chart generation."""
        batch_id = "BIO-2024-001"
        data = {"parameter_name": "pH"}
        _spc_db_override(batch_id, n_points=50)
        try:
            with patch("src.modules.bioprocess.analytics.spc.SPCChartGenerator") as spc_cls:
                spc = MagicMock()
                spc.generate_chart.return_value = _mock_spc_result(batch_id)
                spc_cls.return_value = spc
                async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                    resp = await client.post(_spc_url(batch_id), json=data, headers=analyst_headers)
                assert resp.status_code == status.HTTP_200_OK
                body = resp.json()
                assert body["success"] is True
                assert "figure" in body["data"]
                assert body["data"]["control_limits"]["ucl"] == 7.3
                assert body["data"]["data_points"] == 50
                assert len(body["data"]["violations"]) == 1
        finally:
            app.dependency_overrides.clear()

    @pytest.mark.asyncio
    async def test_spc_batch_not_found(self, analyst_headers):
        """404 when batch does not exist."""
        batch_id = "BIO-9999-999"
        data = {"parameter_name": "pH"}
        _spc_db_override(batch_id, batch_exists=False)
        try:
            async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                resp = await client.post(_spc_url(batch_id), json=data, headers=analyst_headers)
            assert resp.status_code == status.HTTP_404_NOT_FOUND
        finally:
            app.dependency_overrides.clear()

    @pytest.mark.asyncio
    async def test_spc_insufficient_data(self, analyst_headers):
        """422 when fewer than 20 data points."""
        batch_id = "BIO-2024-001"
        data = {"parameter_name": "pH"}
        _spc_db_override(batch_id, n_points=10)
        try:
            async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                resp = await client.post(_spc_url(batch_id), json=data, headers=analyst_headers)
            assert resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
        finally:
            app.dependency_overrides.clear()

    @pytest.mark.asyncio
    async def test_spc_with_reference_limits(self, analyst_headers):
        """SPC chart with custom reference limits."""
        batch_id = "BIO-2024-001"
        data = {
            "parameter_name": "pH",
            "reference_limits": {"ucl": 7.5, "lcl": 6.5, "center_line": 7.0, "sigma": 0.167},
        }
        result = _mock_spc_result(
            batch_id,
            control_limits=ControlLimits(ucl=7.5, lcl=6.5, center_line=7.0, sigma=0.167),
            violations=[],
        )
        _spc_db_override(batch_id, n_points=50)
        try:
            with patch("src.modules.bioprocess.analytics.spc.SPCChartGenerator") as spc_cls:
                spc = MagicMock()
                spc.generate_chart.return_value = result
                spc_cls.return_value = spc
                async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                    resp = await client.post(_spc_url(batch_id), json=data, headers=analyst_headers)
                assert resp.status_code == status.HTTP_200_OK
                assert resp.json()["data"]["control_limits"]["ucl"] == 7.5
                assert resp.json()["data"]["violations"] == []
        finally:
            app.dependency_overrides.clear()


# =========================================================================
# 6. Correlation Analysis Integration Tests
# =========================================================================

@pytest.mark.integration
class TestCorrelationAnalysisIntegration:
    """Integration tests for POST /api/v1/bioprocess/batches/{batch_id}/correlation."""

    @pytest.mark.asyncio
    async def test_correlation_success(self, analyst_headers):
        """Successful correlation analysis with both methods."""
        batch_id = "BIO-2024-001"
        data = {"parameters": ["pH", "DO"], "method": "both", "significance_threshold": 0.7}
        with patch("src.modules.bioprocess.analytics.correlation.CorrelationAnalyzer") as cls:
            analyzer = AsyncMock()
            analyzer.compute_correlation_matrix.return_value = _mock_correlation_result()
            cls.return_value = analyzer
            async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                resp = await client.post(_correlation_url(batch_id), json=data, headers=analyst_headers)
            assert resp.status_code == status.HTTP_200_OK
            body = resp.json()
            assert body["success"] is True
            assert "pearson_matrix" in body["data"]
            assert "spearman_matrix" in body["data"]
            assert len(body["data"]["significant_correlations"]) == 1

    @pytest.mark.asyncio
    async def test_correlation_batch_not_found(self, analyst_headers):
        """404 when batch does not exist."""
        batch_id = "BIO-9999-999"
        data = {"parameters": ["pH", "DO"], "method": "both"}
        with patch("src.modules.bioprocess.analytics.correlation.CorrelationAnalyzer") as cls:
            analyzer = AsyncMock()
            analyzer.compute_correlation_matrix.side_effect = BatchNotFoundError(batch_id)
            cls.return_value = analyzer
            async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                resp = await client.post(_correlation_url(batch_id), json=data, headers=analyst_headers)
            assert resp.status_code == status.HTTP_404_NOT_FOUND

    @pytest.mark.asyncio
    async def test_correlation_insufficient_data(self, analyst_headers):
        """422 when insufficient data points."""
        batch_id = "BIO-2024-001"
        data = {"parameters": ["pH", "DO", "temperature"], "method": "both"}
        with patch("src.modules.bioprocess.analytics.correlation.CorrelationAnalyzer") as cls:
            analyzer = AsyncMock()
            analyzer.compute_correlation_matrix.side_effect = InsufficientDataError(
                "Correlation analysis", required=30, available=10
            )
            cls.return_value = analyzer
            async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                resp = await client.post(_correlation_url(batch_id), json=data, headers=analyst_headers)
            assert resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY

    @pytest.mark.asyncio
    async def test_correlation_pearson_method(self, analyst_headers):
        """Pearson-only correlation analysis."""
        batch_id = "BIO-2024-001"
        data = {"parameters": ["pH", "DO"], "method": "pearson"}
        result = _mock_correlation_result(spearman_matrix=pd.DataFrame())
        with patch("src.modules.bioprocess.analytics.correlation.CorrelationAnalyzer") as cls:
            analyzer = AsyncMock()
            analyzer.compute_correlation_matrix.return_value = result
            cls.return_value = analyzer
            async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                resp = await client.post(_correlation_url(batch_id), json=data, headers=analyst_headers)
            assert resp.status_code == status.HTTP_200_OK
            assert resp.json()["data"]["spearman_matrix"] == {}

    @pytest.mark.asyncio
    async def test_correlation_spearman_method(self, analyst_headers):
        """Spearman-only correlation analysis."""
        batch_id = "BIO-2024-001"
        data = {"parameters": ["pH", "DO"], "method": "spearman"}
        result = _mock_correlation_result(pearson_matrix=pd.DataFrame())
        with patch("src.modules.bioprocess.analytics.correlation.CorrelationAnalyzer") as cls:
            analyzer = AsyncMock()
            analyzer.compute_correlation_matrix.return_value = result
            cls.return_value = analyzer
            async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                resp = await client.post(_correlation_url(batch_id), json=data, headers=analyst_headers)
            assert resp.status_code == status.HTTP_200_OK
            assert resp.json()["data"]["pearson_matrix"] == {}


# =========================================================================
# 7. Authentication Integration Tests
# =========================================================================

@pytest.mark.integration
class TestAuthenticationIntegration:
    """Integration tests for authentication across all endpoints."""

    @pytest.mark.asyncio
    async def test_no_token_returns_401(self):
        """All endpoints reject requests without a token."""
        endpoints = [
            ("POST", COMPARE_URL, {"batch_ids": ["BIO-2024-001", "BIO-2024-002"], "metrics": ["pH"], "alignment_method": "interpolation"}),
            ("POST", GOLDEN_URL, {"candidate_batches": ["BIO-2024-001", "BIO-2024-002"]}),
            ("POST", _mva_url("BIO-2024-001"), {"batch_id": "BIO-2024-001", "variables": ["pH", "DO", "temperature"]}),
            ("POST", _deviation_url("BIO-2024-001"), {"reference_batch": "BIO-2024-002"}),
            ("POST", _spc_url("BIO-2024-001"), {"parameter_name": "pH"}),
            ("POST", _correlation_url("BIO-2024-001"), {"parameters": ["pH", "DO"]}),
        ]
        async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
            for method, url, body in endpoints:
                resp = await client.post(url, json=body)
                assert resp.status_code == status.HTTP_401_UNAUTHORIZED, f"Expected 401 for {url}"

    @pytest.mark.asyncio
    async def test_expired_token_returns_401(self):
        """Expired JWT token is rejected."""
        from datetime import timedelta
        token = create_access_token(
            data={"sub": "expired-user", "roles": ["analyst"]},
            expires_delta=timedelta(seconds=-10),
        )
        headers = {"Authorization": f"Bearer {token}"}
        data = {
            "batch_ids": ["BIO-2024-001", "BIO-2024-002"],
            "metrics": ["pH"],
            "alignment_method": "interpolation",
        }
        async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
            resp = await client.post(COMPARE_URL, json=data, headers=headers)
        assert resp.status_code == status.HTTP_401_UNAUTHORIZED

    @pytest.mark.asyncio
    async def test_invalid_token_returns_401(self):
        """Malformed JWT token is rejected."""
        headers = {"Authorization": "Bearer not-a-valid-jwt-token"}
        data = {
            "batch_ids": ["BIO-2024-001", "BIO-2024-002"],
            "metrics": ["pH"],
            "alignment_method": "interpolation",
        }
        async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
            resp = await client.post(COMPARE_URL, json=data, headers=headers)
        assert resp.status_code == status.HTTP_401_UNAUTHORIZED


# =========================================================================
# 8. Rate Limiting Integration Tests
# =========================================================================

@pytest.mark.integration
class TestRateLimitIntegration:
    """Integration tests for rate limiting on the compare endpoint."""

    @pytest.mark.asyncio
    async def test_under_limit_allowed(self, analyst_headers):
        """Requests under the rate limit are allowed."""
        data = {
            "batch_ids": ["BIO-2024-001", "BIO-2024-002"],
            "metrics": ["pH"],
            "alignment_method": "interpolation",
        }
        with patch("src.api.v1.bioprocess.BatchAnalyzer") as cls:
            analyzer = AsyncMock()
            analyzer.compare_batches.return_value = _mock_comparison_result()
            cls.return_value = analyzer
            rl_ctx, limiter = _mock_rate_limiter(allowed=True, count=50)
            try:
                async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                    resp = await client.post(COMPARE_URL, json=data, headers=analyst_headers)
                assert resp.status_code == status.HTTP_200_OK
            finally:
                rl_ctx.stop()

    @pytest.mark.asyncio
    async def test_at_limit_blocked(self, analyst_headers):
        """Requests at the rate limit are blocked with 429 and Retry-After header."""
        data = {
            "batch_ids": ["BIO-2024-001", "BIO-2024-002"],
            "metrics": ["pH"],
            "alignment_method": "interpolation",
        }
        rl_ctx, _ = _mock_rate_limiter(allowed=False, count=100, retry_after=30)
        try:
            async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                resp = await client.post(COMPARE_URL, json=data, headers=analyst_headers)
            assert resp.status_code == status.HTTP_429_TOO_MANY_REQUESTS
            assert "Rate limit exceeded" in resp.json()["error"]
            assert resp.headers.get("Retry-After") == "30"
        finally:
            rl_ctx.stop()


# =========================================================================
# 9. Error Responses Integration Tests
# =========================================================================

@pytest.mark.integration
class TestErrorResponsesIntegration:
    """Integration tests for error response codes across endpoints."""

    @pytest.mark.asyncio
    async def test_404_batch_not_found_mva(self, analyst_headers):
        """MVA endpoint returns 404 for non-existent batch."""
        batch_id = "BIO-9999-999"
        data = {"batch_id": batch_id, "variables": ["pH", "DO", "temperature"]}
        with patch("src.api.v1.bioprocess.BatchAnalyzer") as cls:
            analyzer = AsyncMock()
            analyzer.multivariate_analysis.side_effect = BatchNotFoundError(batch_id)
            cls.return_value = analyzer
            async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                resp = await client.post(_mva_url(batch_id), json=data, headers=analyst_headers)
            assert resp.status_code == status.HTTP_404_NOT_FOUND
            assert batch_id in resp.json()["error"]

    @pytest.mark.asyncio
    async def test_422_validation_error_invalid_batch_format(self, analyst_headers):
        """Validation error for invalid batch_id format."""
        data = {
            "batch_ids": ["INVALID", "BIO-2024-002"],
            "metrics": ["pH"],
            "alignment_method": "interpolation",
        }
        async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
            resp = await client.post(COMPARE_URL, json=data, headers=analyst_headers)
        assert resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY

    @pytest.mark.asyncio
    async def test_422_insufficient_data_deviation(self, analyst_headers):
        """Deviation endpoint returns 422 for insufficient data."""
        batch_id = "BIO-2024-001"
        data = {"reference_batch": "BIO-2024-002"}
        with patch("src.api.v1.bioprocess.BatchAnalyzer") as cls:
            analyzer = AsyncMock()
            analyzer.calculate_deviation_score.side_effect = InsufficientDataError(
                "deviation scoring", required=20, available=3
            )
            cls.return_value = analyzer
            async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                resp = await client.post(_deviation_url(batch_id), json=data, headers=analyst_headers)
            assert resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY

    @pytest.mark.asyncio
    async def test_500_internal_error_golden(self, analyst_headers):
        """Golden batch endpoint returns 500 on unexpected error."""
        data = {"candidate_batches": ["BIO-2024-001", "BIO-2024-002"]}
        with patch("src.api.v1.bioprocess.BatchAnalyzer") as cls:
            analyzer = AsyncMock()
            analyzer.identify_golden_batch.side_effect = RuntimeError("db crash")
            cls.return_value = analyzer
            async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                resp = await client.post(GOLDEN_URL, json=data, headers=analyst_headers)
            assert resp.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR

    @pytest.mark.asyncio
    async def test_500_internal_error_correlation(self, analyst_headers):
        """Correlation endpoint returns 500 on unexpected error."""
        batch_id = "BIO-2024-001"
        data = {"parameters": ["pH", "DO"], "method": "both"}
        with patch("src.modules.bioprocess.analytics.correlation.CorrelationAnalyzer") as cls:
            analyzer = AsyncMock()
            analyzer.compute_correlation_matrix.side_effect = RuntimeError("unexpected")
            cls.return_value = analyzer
            async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                resp = await client.post(_correlation_url(batch_id), json=data, headers=analyst_headers)
            assert resp.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR

    @pytest.mark.asyncio
    async def test_500_internal_error_spc(self, analyst_headers):
        """SPC endpoint returns 500 on unexpected error."""
        batch_id = "BIO-2024-001"
        data = {"parameter_name": "pH"}
        _spc_db_override(batch_id, n_points=50)
        try:
            with patch("src.modules.bioprocess.analytics.spc.SPCChartGenerator") as spc_cls:
                spc = MagicMock()
                spc.generate_chart.side_effect = RuntimeError("chart crash")
                spc_cls.return_value = spc
                async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                    resp = await client.post(_spc_url(batch_id), json=data, headers=analyst_headers)
                assert resp.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR
        finally:
            app.dependency_overrides.clear()
