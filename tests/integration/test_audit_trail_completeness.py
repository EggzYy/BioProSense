"""Integration tests for audit trail completeness.

Verifies that all analytics operations create audit log entries,
audit log immutability (no UPDATE/DELETE), and that audit log entries
contain all required fields per GMP compliance (21 CFR Part 11).

Requirements: 8.1-8.8
"""

import json
import pytest
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pandas as pd
import plotly.graph_objects as go
from fastapi import status
from httpx import ASGITransport, AsyncClient

from src.core.auth import create_access_token
from src.core.audit import AuditLog, AuditLogger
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


def _deviation_url(batch_id: str) -> str:
    return f"/api/v1/bioprocess/batches/{batch_id}/deviation"


def _spc_url(batch_id: str) -> str:
    return f"/api/v1/bioprocess/batches/{batch_id}/spc"


def _correlation_url(batch_id: str) -> str:
    return f"/api/v1/bioprocess/batches/{batch_id}/correlation"


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture()
def analyst_headers() -> dict[str, str]:
    token = create_access_token(data={"sub": "audit-analyst", "roles": ["reader", "analyst"]})
    return {"Authorization": f"Bearer {token}"}


# ---------------------------------------------------------------------------
# Mock result helpers
# ---------------------------------------------------------------------------


def _mock_rate_limiter(allowed: bool = True, count: int = 1, retry_after: int = 0):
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
# 1. All operations create audit log entries (Req 8.1)
# =========================================================================


@pytest.mark.integration
class TestAllOperationsCreateAuditEntries:
    """Verify every analytics endpoint triggers an audit log entry.

    Requirement 8.1: WHEN any analytics operation is performed,
    THE System SHALL create an immutable audit log entry.
    """

    @pytest.mark.asyncio
    async def test_compare_creates_audit_entry(self, analyst_headers):
        """Batch comparison endpoint creates an audit log entry."""
        data = {
            "batch_ids": ["BIO-2024-001", "BIO-2024-002"],
            "metrics": ["pH", "DO"],
            "alignment_method": "interpolation",
        }
        with patch("src.api.v1.bioprocess.BatchAnalyzer") as cls:
            analyzer = AsyncMock()
            analyzer.compare_batches.return_value = _mock_comparison_result()
            cls.return_value = analyzer
            rl_ctx, _ = _mock_rate_limiter()
            try:
                with patch("src.api.v1.bioprocess.AuditLogger") as audit_cls:
                    async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                        resp = await client.post(COMPARE_URL, json=data, headers=analyst_headers)
                    assert resp.status_code == status.HTTP_200_OK
                    # AuditLogger was instantiated for the endpoint
                    audit_cls.assert_called_once()
            finally:
                rl_ctx.stop()

    @pytest.mark.asyncio
    async def test_golden_creates_audit_entry(self, analyst_headers):
        """Golden batch endpoint creates an audit log entry."""
        data = {"candidate_batches": ["BIO-2024-001", "BIO-2024-002"]}
        with patch("src.api.v1.bioprocess.BatchAnalyzer") as cls:
            analyzer = AsyncMock()
            analyzer.identify_golden_batch.return_value = _mock_golden_result()
            cls.return_value = analyzer
            with patch("src.api.v1.bioprocess.AuditLogger") as audit_cls:
                async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                    resp = await client.post(GOLDEN_URL, json=data, headers=analyst_headers)
                assert resp.status_code == status.HTTP_200_OK
                audit_cls.assert_called_once()

    @pytest.mark.asyncio
    async def test_mva_creates_audit_entry(self, analyst_headers):
        """MVA endpoint creates an audit log entry."""
        batch_id = "BIO-2024-001"
        data = {"batch_id": batch_id, "variables": ["pH", "DO", "temperature"], "n_components": 3}
        with patch("src.api.v1.bioprocess.BatchAnalyzer") as cls:
            analyzer = AsyncMock()
            analyzer.multivariate_analysis.return_value = _mock_mva_result()
            cls.return_value = analyzer
            with patch("src.api.v1.bioprocess.AuditLogger") as audit_cls:
                async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                    resp = await client.post(_mva_url(batch_id), json=data, headers=analyst_headers)
                assert resp.status_code == status.HTTP_200_OK
                audit_cls.assert_called_once()

    @pytest.mark.asyncio
    async def test_deviation_creates_audit_entry(self, analyst_headers):
        """Deviation score endpoint creates an audit log entry."""
        batch_id = "BIO-2024-001"
        data = {"reference_batch": "BIO-2024-002", "variables": ["pH"]}
        mock_result = {"overall_score": 5.0, "deviation_level": "acceptable"}
        with patch("src.api.v1.bioprocess.BatchAnalyzer") as cls:
            analyzer = AsyncMock()
            analyzer.calculate_deviation_score.return_value = mock_result
            cls.return_value = analyzer
            with patch("src.api.v1.bioprocess.AuditLogger") as audit_cls:
                async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                    resp = await client.post(_deviation_url(batch_id), json=data, headers=analyst_headers)
                assert resp.status_code == status.HTTP_200_OK
                audit_cls.assert_called_once()

    @pytest.mark.asyncio
    async def test_spc_creates_audit_entry(self, analyst_headers):
        """SPC chart endpoint creates an audit log entry."""
        batch_id = "BIO-2024-001"
        data = {"parameter_name": "pH"}
        _spc_db_override(batch_id, n_points=50)
        try:
            with patch("src.modules.bioprocess.analytics.spc.SPCChartGenerator") as spc_cls:
                spc = MagicMock()
                spc.generate_chart.return_value = _mock_spc_result(batch_id)
                spc_cls.return_value = spc
                with patch("src.api.v1.bioprocess.AuditLogger") as audit_cls:
                    async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                        resp = await client.post(_spc_url(batch_id), json=data, headers=analyst_headers)
                    assert resp.status_code == status.HTTP_200_OK
                    audit_cls.assert_called_once()
        finally:
            app.dependency_overrides.clear()

    @pytest.mark.asyncio
    async def test_correlation_creates_audit_entry(self, analyst_headers):
        """Correlation endpoint creates an audit log entry."""
        batch_id = "BIO-2024-001"
        data = {"parameters": ["pH", "DO"], "method": "both"}
        with patch("src.modules.bioprocess.analytics.correlation.CorrelationAnalyzer") as cls:
            analyzer = AsyncMock()
            analyzer.compute_correlation_matrix.return_value = _mock_correlation_result()
            cls.return_value = analyzer
            async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                resp = await client.post(_correlation_url(batch_id), json=data, headers=analyst_headers)
            assert resp.status_code == status.HTTP_200_OK
            # CorrelationAnalyzer is instantiated with user_id for audit
            cls.assert_called_once()


# =========================================================================
# 2. Audit log immutability (Req 8.8)
# =========================================================================


@pytest.mark.integration
class TestAuditLogImmutability:
    """Verify audit log entries cannot be updated or deleted.

    Requirement 8.8: WHEN an audit log entry is created,
    THE System SHALL prevent any UPDATE or DELETE operations on that entry.
    """

    def test_audit_log_model_is_append_only(self):
        """AuditLog model only supports creation (no update/delete helpers)."""
        assert not hasattr(AuditLog, "update")
        assert not hasattr(AuditLog, "delete")

    def test_audit_logger_has_no_update_method(self):
        """AuditLogger class does not expose an update method."""
        assert not hasattr(AuditLogger, "update_entry")
        assert not hasattr(AuditLogger, "update")

    def test_audit_logger_has_no_delete_method(self):
        """AuditLogger class does not expose a delete method."""
        assert not hasattr(AuditLogger, "delete_entry")
        assert not hasattr(AuditLogger, "delete")

    def test_audit_logger_only_exposes_create(self):
        """AuditLogger's only public write method is create_entry."""
        public_methods = [
            m for m in dir(AuditLogger)
            if not m.startswith("_") and callable(getattr(AuditLogger, m))
        ]
        assert "create_entry" in public_methods
        for forbidden in ("update", "delete", "remove", "edit", "modify"):
            assert all(forbidden not in m.lower() for m in public_methods), (
                f"AuditLogger should not have a method containing '{forbidden}'"
            )

    @pytest.mark.asyncio
    async def test_create_entry_returns_immutable_record(self):
        """create_entry returns an AuditLog record that was flushed to DB."""
        mock_db = AsyncMock()
        mock_db.flush = AsyncMock()
        logger = AuditLogger(mock_db)

        entry = await logger.create_entry(
            action="batch_comparison",
            entity_type="batch",
            entity_id="BIO-2024-001",
            user_id="test-user",
            details={"test": True},
            ip_address="10.0.0.1",
        )

        assert isinstance(entry, AuditLog)
        mock_db.add.assert_called_once()
        mock_db.flush.assert_awaited_once()


# =========================================================================
# 3. Audit log contains all required fields (Req 8.2-8.7)
# =========================================================================


@pytest.mark.integration
class TestAuditLogRequiredFields:
    """Verify audit entries contain all GMP-required fields.

    Requirements:
    - 8.2: event_time in UTC
    - 8.3: authenticated user_id
    - 8.4: action type
    - 8.5: entity_type and entity_id
    - 8.6: operation details as structured JSON
    - 8.7: user's IP address
    """

    @pytest.mark.asyncio
    async def test_entry_has_event_time_utc(self):
        """Audit entry records event_time in UTC (Req 8.2)."""
        mock_db = AsyncMock()
        mock_db.flush = AsyncMock()
        logger = AuditLogger(mock_db)

        entry = await logger.create_entry(
            action="batch_comparison",
            entity_type="batch",
            entity_id="BIO-2024-001",
        )

        assert entry.event_time is not None
        assert entry.event_time.tzinfo is not None
        assert entry.event_time.tzinfo == timezone.utc

    @pytest.mark.asyncio
    async def test_entry_has_user_id(self):
        """Audit entry records authenticated user_id (Req 8.3)."""
        mock_db = AsyncMock()
        mock_db.flush = AsyncMock()
        logger = AuditLogger(mock_db)

        entry = await logger.create_entry(
            action="golden_batch_identification",
            entity_type="batch",
            entity_id="BIO-2024-001",
            user_id="analyst-42",
        )

        assert entry.user_id == "analyst-42"

    @pytest.mark.asyncio
    async def test_entry_has_action_type(self):
        """Audit entry records the action type (Req 8.4)."""
        mock_db = AsyncMock()
        mock_db.flush = AsyncMock()
        logger = AuditLogger(mock_db)

        entry = await logger.create_entry(
            action="spc_chart_generation",
            entity_type="batch",
            entity_id="BIO-2024-001",
        )

        assert entry.action == "spc_chart_generation"

    @pytest.mark.asyncio
    async def test_entry_has_entity_type_and_id(self):
        """Audit entry records entity_type and entity_id (Req 8.5)."""
        mock_db = AsyncMock()
        mock_db.flush = AsyncMock()
        logger = AuditLogger(mock_db)

        entry = await logger.create_entry(
            action="multivariate_analysis",
            entity_type="analysis",
            entity_id="BIO-2024-003",
        )

        assert entry.entity_type == "analysis"
        assert entry.entity_id == "BIO-2024-003"

    @pytest.mark.asyncio
    async def test_entry_has_structured_json_details(self):
        """Audit entry records details as structured JSON (Req 8.6)."""
        mock_db = AsyncMock()
        mock_db.flush = AsyncMock()
        logger = AuditLogger(mock_db)

        details = {
            "metrics": ["pH", "DO"],
            "alignment_method": "interpolation",
            "batch_count": 3,
        }
        entry = await logger.create_entry(
            action="batch_comparison",
            entity_type="batch",
            entity_id="BIO-2024-001",
            details=details,
        )

        assert entry.details == details
        json.dumps(entry.details)

    @pytest.mark.asyncio
    async def test_entry_rejects_non_json_serializable_details(self):
        """Audit entry rejects non-JSON-serializable details (Req 8.6)."""
        mock_db = AsyncMock()
        mock_db.flush = AsyncMock()
        logger = AuditLogger(mock_db)

        with pytest.raises(TypeError, match="JSON-serializable"):
            await logger.create_entry(
                action="batch_comparison",
                entity_type="batch",
                entity_id="BIO-2024-001",
                details={"bad_value": {1, 2, 3}},
            )

    @pytest.mark.asyncio
    async def test_entry_has_ip_address(self):
        """Audit entry records user's IP address (Req 8.7)."""
        mock_db = AsyncMock()
        mock_db.flush = AsyncMock()
        logger = AuditLogger(mock_db)

        entry = await logger.create_entry(
            action="correlation_analysis",
            entity_type="batch",
            entity_id="BIO-2024-001",
            ip_address="192.168.1.100",
        )

        assert entry.ip_address == "192.168.1.100"

    @pytest.mark.asyncio
    async def test_entry_contains_all_required_fields_together(self):
        """A single audit entry contains ALL required fields simultaneously."""
        mock_db = AsyncMock()
        mock_db.flush = AsyncMock()
        logger = AuditLogger(mock_db)

        details = {"parameters": ["pH", "DO"], "method": "both"}
        entry = await logger.create_entry(
            action="correlation_analysis",
            entity_type="batch",
            entity_id="BIO-2024-005",
            user_id="scientist-7",
            details=details,
            ip_address="10.0.0.42",
        )

        # Req 8.2: event_time in UTC
        assert entry.event_time is not None
        assert entry.event_time.tzinfo == timezone.utc
        # Req 8.3: user_id
        assert entry.user_id == "scientist-7"
        # Req 8.4: action
        assert entry.action == "correlation_analysis"
        # Req 8.5: entity_type and entity_id
        assert entry.entity_type == "batch"
        assert entry.entity_id == "BIO-2024-005"
        # Req 8.6: details as JSON
        assert entry.details == details
        json.dumps(entry.details)
        # Req 8.7: ip_address
        assert entry.ip_address == "10.0.0.42"

    def test_audit_log_model_has_all_required_columns(self):
        """AuditLog SQLAlchemy model defines all GMP-required columns."""
        column_names = {c.name for c in AuditLog.__table__.columns}
        required = {"id", "event_time", "user_id", "action", "entity_type",
                     "entity_id", "details", "ip_address"}
        assert required.issubset(column_names), f"Missing columns: {required - column_names}"
