"""End-to-end workflow tests for the Batch Analytics Engine.

Tests the complete flow from API call through analytics components to response
verification. Uses mocked database sessions and dependency overrides since
there is no live Docker TimescaleDB in the test environment.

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
from src.modules.bioprocess.analytics.spc import (
    ControlLimits,
    SPCChartResult,
    SPCViolation,
)

_transport = ASGITransport(app=app)

# ---------------------------------------------------------------------------
# Constants & helpers
# ---------------------------------------------------------------------------

BASE_URL = "http://test"
COMPARE_URL = "/api/v1/bioprocess/batches/compare"
GOLDEN_URL = "/api/v1/bioprocess/batches/golden"


def _mva_url(batch_id: str) -> str:
    return f"/api/v1/bioprocess/batches/{batch_id}/mva"


def _spc_url(batch_id: str) -> str:
    return f"/api/v1/bioprocess/batches/{batch_id}/spc"


def _correlation_url(batch_id: str) -> str:
    return f"/api/v1/bioprocess/batches/{batch_id}/correlation"



# ---------------------------------------------------------------------------
# Auth helpers
# ---------------------------------------------------------------------------

def _analyst_headers() -> dict[str, str]:
    token = create_access_token(data={"sub": "e2e-analyst", "roles": ["reader", "analyst"]})
    return {"Authorization": f"Bearer {token}"}


def _approver_headers() -> dict[str, str]:
    token = create_access_token(data={"sub": "e2e-approver", "roles": ["reader", "approver"]})
    return {"Authorization": f"Bearer {token}"}


# ---------------------------------------------------------------------------
# Rate-limiter mock (needed for compare endpoint which uses @rate_limit)
# ---------------------------------------------------------------------------

def _mock_rate_limiter():
    ctx = patch("src.core.rate_limit.get_rate_limiter")
    mock_get = ctx.start()
    limiter = AsyncMock()
    limiter.check_rate_limit.return_value = (True, 1, 0)
    mock_get.return_value = limiter
    return ctx


# ---------------------------------------------------------------------------
# SPC DB dependency override
# ---------------------------------------------------------------------------

def _spc_db_override(batch_id: str, n_points: int = 50):
    """Override get_db for the SPC endpoint which queries the DB directly."""
    from src.core.database import get_db

    async def mock_get_db():
        mock_db = AsyncMock()

        async def mock_execute(query, params=None):
            result_obj = MagicMock()
            if "SELECT batch_id FROM batches" in str(query):
                result_obj.fetchone.return_value = (batch_id,)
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
# End-to-end workflow tests
# =========================================================================

@pytest.mark.integration
class TestEndToEndWorkflows:
    """End-to-end workflow tests covering the complete flow from API call
    through analytics components to response verification."""

    # -----------------------------------------------------------------
    # 1. Batch comparison workflow
    # -----------------------------------------------------------------

    @pytest.mark.asyncio
    async def test_batch_comparison_workflow(self):
        """Seed mock DB → POST /compare → verify aligned_data, deviation_scores,
        reference_batch in response."""
        headers = _analyst_headers()
        request_data = {
            "batch_ids": ["BIO-2024-001", "BIO-2024-002", "BIO-2024-003"],
            "metrics": ["pH", "DO", "temperature"],
            "reference_batch": "BIO-2024-001",
            "alignment_method": "interpolation",
        }

        mock_aligned = MagicMock()
        mock_aligned.to_dict.return_value = {
            "index": [0, 1, 2],
            "columns": ["pH", "DO", "temperature"],
            "data": [[7.0, 45.0, 37.0], [7.1, 46.0, 37.1], [7.0, 44.0, 36.9]],
        }
        comparison_result = ComparisonResult(
            aligned_data=mock_aligned,
            reference_batch="BIO-2024-001",
            deviation_scores={
                "BIO-2024-001": 0.0,
                "BIO-2024-002": 8.3,
                "BIO-2024-003": 15.7,
            },
            alignment_method="interpolation",
            timestamp=datetime.utcnow().isoformat(),
        )

        with patch("src.api.v1.bioprocess.BatchAnalyzer") as cls:
            analyzer = AsyncMock()
            analyzer.compare_batches.return_value = comparison_result
            cls.return_value = analyzer
            rl_ctx = _mock_rate_limiter()
            try:
                async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                    resp = await client.post(COMPARE_URL, json=request_data, headers=headers)

                assert resp.status_code == status.HTTP_200_OK
                body = resp.json()
                assert body["success"] is True

                data = body["data"]
                assert "aligned_data" in data
                assert data["reference_batch"] == "BIO-2024-001"
                assert "deviation_scores" in data
                assert data["deviation_scores"]["BIO-2024-001"] == 0.0
                assert data["deviation_scores"]["BIO-2024-002"] == 8.3
                assert data["alignment_method"] == "interpolation"
            finally:
                rl_ctx.stop()

    # -----------------------------------------------------------------
    # 2. Golden batch identification workflow
    # -----------------------------------------------------------------

    @pytest.mark.asyncio
    async def test_golden_batch_identification_workflow(self):
        """Seed mock DB → POST /golden → verify golden_batch_id, scores,
        criteria_weights, individual_scores."""
        headers = _analyst_headers()
        request_data = {
            "candidate_batches": ["BIO-2024-001", "BIO-2024-002", "BIO-2024-003"],
        }

        golden_result = GoldenBatchResult(
            golden_batch_id="BIO-2024-002",
            scores={
                "BIO-2024-001": 82.1,
                "BIO-2024-002": 94.7,
                "BIO-2024-003": 78.5,
            },
            criteria_weights={
                "final_titer_g_l": 0.35,
                "final_viability_pct": 0.25,
                "process_stability": 0.20,
                "impurity_score": 0.20,
            },
            individual_scores={
                "BIO-2024-001": {
                    "final_titer_g_l": 85.0,
                    "final_viability_pct": 80.0,
                    "process_stability": 78.0,
                    "impurity_score": 82.0,
                },
                "BIO-2024-002": {
                    "final_titer_g_l": 98.0,
                    "final_viability_pct": 92.0,
                    "process_stability": 90.0,
                    "impurity_score": 95.0,
                },
                "BIO-2024-003": {
                    "final_titer_g_l": 75.0,
                    "final_viability_pct": 78.0,
                    "process_stability": 82.0,
                    "impurity_score": 80.0,
                },
            },
            timestamp=datetime.utcnow().isoformat(),
        )

        with patch("src.api.v1.bioprocess.BatchAnalyzer") as cls:
            analyzer = AsyncMock()
            analyzer.identify_golden_batch.return_value = golden_result
            cls.return_value = analyzer
            async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                resp = await client.post(GOLDEN_URL, json=request_data, headers=headers)

        assert resp.status_code == status.HTTP_200_OK
        body = resp.json()
        assert body["success"] is True

        data = body["data"]
        assert data["golden_batch_id"] == "BIO-2024-002"
        assert "scores" in data
        assert data["scores"]["BIO-2024-002"] == 94.7
        assert "criteria_weights" in data
        assert abs(sum(data["criteria_weights"].values()) - 1.0) < 0.001
        assert "individual_scores" in data
        assert "BIO-2024-002" in data["individual_scores"]
        assert data["individual_scores"]["BIO-2024-002"]["final_titer_g_l"] == 98.0

    # -----------------------------------------------------------------
    # 3. SPC chart generation workflow with known violations
    # -----------------------------------------------------------------

    @pytest.mark.asyncio
    async def test_spc_chart_workflow_with_violations(self):
        """Seed mock DB with violation data → POST /spc → verify figure,
        control_limits, violations with correct rule numbers."""
        headers = _analyst_headers()
        batch_id = "BIO-2024-001"
        request_data = {"parameter_name": "pH"}

        fig = go.Figure()
        fig.add_trace(go.Scatter(x=list(range(50)), y=[7.0 + (i % 3) * 0.1 for i in range(50)]))

        spc_result = SPCChartResult(
            figure=fig,
            control_limits=ControlLimits(ucl=7.35, lcl=6.65, center_line=7.0, sigma=0.117),
            violations=[
                SPCViolation(
                    rule_number=1,
                    rule_description="One point beyond 3σ",
                    violation_indices=[10],
                    timestamps=["2024-01-01T10:00:00"],
                    severity="critical",
                ),
                SPCViolation(
                    rule_number=2,
                    rule_description="Nine consecutive points on same side",
                    violation_indices=[20, 21, 22, 23, 24, 25, 26, 27, 28],
                    timestamps=[f"2024-01-01T{20+i}:00:00" for i in range(9)],
                    severity="warning",
                ),
                SPCViolation(
                    rule_number=5,
                    rule_description="Two of three beyond 2σ",
                    violation_indices=[40, 41],
                    timestamps=["2024-01-02T16:00:00", "2024-01-02T17:00:00"],
                    severity="warning",
                ),
            ],
            data_points=50,
            parameter_name="pH",
            batch_id=batch_id,
        )

        _spc_db_override(batch_id, n_points=50)
        try:
            with patch("src.modules.bioprocess.analytics.spc.SPCChartGenerator") as spc_cls:
                spc = MagicMock()
                spc.generate_chart.return_value = spc_result
                spc_cls.return_value = spc
                async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                    resp = await client.post(_spc_url(batch_id), json=request_data, headers=headers)

            assert resp.status_code == status.HTTP_200_OK
            body = resp.json()
            assert body["success"] is True

            data = body["data"]
            assert "figure" in data
            assert data["figure"]  # non-empty JSON string

            cl = data["control_limits"]
            assert cl["ucl"] == 7.35
            assert cl["lcl"] == 6.65
            assert cl["center_line"] == 7.0
            assert cl["sigma"] == 0.117

            violations = data["violations"]
            assert len(violations) == 3
            rule_numbers = [v["rule_number"] for v in violations]
            assert 1 in rule_numbers
            assert 2 in rule_numbers
            assert 5 in rule_numbers

            # Verify severity classification
            for v in violations:
                if v["rule_number"] == 1:
                    assert v["severity"] == "critical"
                elif v["rule_number"] in (2, 5):
                    assert v["severity"] == "warning"
        finally:
            app.dependency_overrides.clear()

    # -----------------------------------------------------------------
    # 4. Multivariate analysis workflow
    # -----------------------------------------------------------------

    @pytest.mark.asyncio
    async def test_multivariate_analysis_workflow(self):
        """Seed mock DB → POST /mva → verify pca_scores, pca_loadings,
        explained_variance."""
        headers = _analyst_headers()
        batch_id = "BIO-2024-001"
        request_data = {
            "batch_id": batch_id,
            "variables": ["pH", "DO", "temperature"],
            "n_components": 3,
        }

        mva_result = MVAResults(
            pca_scores=[[1.2, -0.5, 0.3], [0.8, 0.7, -0.2], [-1.0, 0.1, 0.5]],
            pca_loadings=[[0.6, 0.3, 0.1], [0.3, 0.5, 0.2], [0.1, 0.2, 0.7]],
            explained_variance=[0.55, 0.30, 0.15],
            pls_coefficients=None,
            feature_names=["pH", "DO", "temperature"],
            timestamp=datetime.utcnow().isoformat(),
        )

        with patch("src.api.v1.bioprocess.BatchAnalyzer") as cls:
            analyzer = AsyncMock()
            analyzer.multivariate_analysis.return_value = mva_result
            cls.return_value = analyzer
            async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                resp = await client.post(_mva_url(batch_id), json=request_data, headers=headers)

        assert resp.status_code == status.HTTP_200_OK
        body = resp.json()
        assert body["success"] is True

        data = body["data"]
        assert "pca_scores" in data
        assert len(data["pca_scores"]) == 3
        assert len(data["pca_scores"][0]) == 3

        assert "pca_loadings" in data
        assert len(data["pca_loadings"]) == 3

        assert "explained_variance" in data
        assert sum(data["explained_variance"]) == pytest.approx(1.0)

        assert data["feature_names"] == ["pH", "DO", "temperature"]
        assert data["pls_coefficients"] is None

    # -----------------------------------------------------------------
    # 5. Correlation analysis workflow
    # -----------------------------------------------------------------

    @pytest.mark.asyncio
    async def test_correlation_analysis_workflow(self):
        """Seed mock DB → POST /correlation → verify pearson_matrix,
        spearman_matrix, significant_correlations."""
        headers = _analyst_headers()
        batch_id = "BIO-2024-001"
        request_data = {
            "parameters": ["pH", "DO", "temperature"],
            "method": "both",
            "significance_threshold": 0.7,
        }

        pearson = pd.DataFrame(
            [[1.0, 0.85, -0.3], [0.85, 1.0, 0.1], [-0.3, 0.1, 1.0]],
            index=["pH", "DO", "temperature"],
            columns=["pH", "DO", "temperature"],
        )
        spearman = pd.DataFrame(
            [[1.0, 0.82, -0.25], [0.82, 1.0, 0.15], [-0.25, 0.15, 1.0]],
            index=["pH", "DO", "temperature"],
            columns=["pH", "DO", "temperature"],
        )
        corr_result = CorrelationResult(
            pearson_matrix=pearson,
            spearman_matrix=spearman,
            significant_correlations=[("pH", "DO", 0.85)],
            quality_correlations={},
            timestamp=datetime.utcnow().isoformat(),
        )

        with patch("src.modules.bioprocess.analytics.correlation.CorrelationAnalyzer") as cls:
            analyzer = AsyncMock()
            analyzer.compute_correlation_matrix.return_value = corr_result
            cls.return_value = analyzer
            async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                resp = await client.post(
                    _correlation_url(batch_id), json=request_data, headers=headers
                )

        assert resp.status_code == status.HTTP_200_OK
        body = resp.json()
        assert body["success"] is True

        data = body["data"]
        assert "pearson_matrix" in data
        assert "spearman_matrix" in data
        assert "significant_correlations" in data

        # Verify matrix structure
        pm = data["pearson_matrix"]
        assert "pH" in pm
        assert pm["pH"]["pH"] == 1.0
        assert pm["pH"]["DO"] == 0.85

        sm = data["spearman_matrix"]
        assert "pH" in sm
        assert sm["pH"]["DO"] == 0.82

        # Verify significant correlations
        sig = data["significant_correlations"]
        assert len(sig) == 1
        assert sig[0][0] == "pH"
        assert sig[0][1] == "DO"
        assert sig[0][2] == 0.85
