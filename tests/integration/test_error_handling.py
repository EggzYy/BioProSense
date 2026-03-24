"""Integration tests for error handling and resilience.

Tests cover:
- Non-existent batch_id handling (404)
- Insufficient data handling (422)
- Data integrity violation handling (500)
- Alignment failure handling (422)
- Invalid parameter handling (422)
- Database connection failure and retry (503)

Requirements: 9.7, 9.8, 9.9, 9.10, 9.11, 9.12
"""

import pytest
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi import status
from httpx import ASGITransport, AsyncClient
from sqlalchemy.exc import OperationalError

from src.core.auth import create_access_token
from src.main import app
from src.modules.bioprocess.analytics.exceptions import (
    AlignmentError,
    BatchNotFoundError,
    DatabaseConnectionError,
    DataIntegrityError,
    InsufficientDataError,
    InvalidParameterError,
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


@pytest.fixture()
def analyst_headers() -> dict[str, str]:
    token = create_access_token(data={"sub": "err-analyst", "roles": ["reader", "analyst"]})
    return {"Authorization": f"Bearer {token}"}


def _mock_rate_limiter():
    ctx = patch("src.core.rate_limit.get_rate_limiter")
    mock_get = ctx.start()
    limiter = AsyncMock()
    limiter.check_rate_limit.return_value = (True, 1, 0)
    mock_get.return_value = limiter
    return ctx, limiter


def _spc_db_override(batch_id: str, n_points: int = 50, batch_exists: bool = True):
    """Dependency override for SPC endpoint's direct DB queries."""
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
# 1. Non-existent batch_id handling → 404
# =========================================================================

@pytest.mark.integration
class TestBatchNotFoundErrors:
    """Verify all endpoints return 404 for non-existent batch_ids."""

    @pytest.mark.asyncio
    async def test_compare_batch_not_found(self, analyst_headers):
        """Compare endpoint returns 404 when a batch_id does not exist."""
        data = {
            "batch_ids": ["BIO-9999-001", "BIO-9999-002"],
            "metrics": ["pH"],
            "alignment_method": "interpolation",
        }
        rl_ctx, _ = _mock_rate_limiter()
        try:
            with patch("src.api.v1.bioprocess.BatchAnalyzer") as cls:
                analyzer = AsyncMock()
                analyzer.compare_batches.side_effect = BatchNotFoundError("BIO-9999-001")
                cls.return_value = analyzer
                async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                    resp = await client.post(COMPARE_URL, json=data, headers=analyst_headers)
            assert resp.status_code == status.HTTP_404_NOT_FOUND
            assert "BIO-9999-001" in resp.json()["error"]
        finally:
            rl_ctx.stop()

    @pytest.mark.asyncio
    async def test_golden_batch_not_found(self, analyst_headers):
        """Golden batch endpoint returns 404 when a candidate batch does not exist."""
        data = {"candidate_batches": ["BIO-9999-001", "BIO-9999-002"]}
        with patch("src.api.v1.bioprocess.BatchAnalyzer") as cls:
            analyzer = AsyncMock()
            analyzer.identify_golden_batch.side_effect = BatchNotFoundError("BIO-9999-001")
            cls.return_value = analyzer
            async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                resp = await client.post(GOLDEN_URL, json=data, headers=analyst_headers)
        assert resp.status_code == status.HTTP_404_NOT_FOUND
        assert "BIO-9999-001" in resp.json()["error"]

    @pytest.mark.asyncio
    async def test_mva_batch_not_found(self, analyst_headers):
        """MVA endpoint returns 404 for non-existent batch."""
        batch_id = "BIO-9999-001"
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
    async def test_deviation_batch_not_found(self, analyst_headers):
        """Deviation endpoint returns 404 for non-existent batch."""
        batch_id = "BIO-9999-001"
        data = {"reference_batch": "BIO-2024-002"}
        with patch("src.api.v1.bioprocess.BatchAnalyzer") as cls:
            analyzer = AsyncMock()
            analyzer.calculate_deviation_score.side_effect = BatchNotFoundError(batch_id)
            cls.return_value = analyzer
            async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                resp = await client.post(_deviation_url(batch_id), json=data, headers=analyst_headers)
        assert resp.status_code == status.HTTP_404_NOT_FOUND
        assert batch_id in resp.json()["error"]

    @pytest.mark.asyncio
    async def test_spc_batch_not_found(self, analyst_headers):
        """SPC endpoint returns 404 for non-existent batch."""
        batch_id = "BIO-9999-001"
        data = {"parameter_name": "pH"}
        _spc_db_override(batch_id, batch_exists=False)
        try:
            async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                resp = await client.post(_spc_url(batch_id), json=data, headers=analyst_headers)
            assert resp.status_code == status.HTTP_404_NOT_FOUND
        finally:
            app.dependency_overrides.clear()

    @pytest.mark.asyncio
    async def test_correlation_batch_not_found(self, analyst_headers):
        """Correlation endpoint returns 404 for non-existent batch."""
        batch_id = "BIO-9999-001"
        data = {"parameters": ["pH", "DO"], "method": "both"}
        with patch("src.modules.bioprocess.analytics.correlation.CorrelationAnalyzer") as cls:
            analyzer = AsyncMock()
            analyzer.compute_correlation_matrix.side_effect = BatchNotFoundError(batch_id)
            cls.return_value = analyzer
            async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                resp = await client.post(_correlation_url(batch_id), json=data, headers=analyst_headers)
        assert resp.status_code == status.HTTP_404_NOT_FOUND


# =========================================================================
# 2. Insufficient data handling → 422
# =========================================================================

@pytest.mark.integration
class TestInsufficientDataErrors:
    """Verify endpoints return 422 when insufficient data is available."""

    @pytest.mark.asyncio
    async def test_compare_insufficient_data(self, analyst_headers):
        """Compare endpoint returns 422 for insufficient data."""
        data = {
            "batch_ids": ["BIO-2024-001", "BIO-2024-002"],
            "metrics": ["pH"],
            "alignment_method": "interpolation",
        }
        rl_ctx, _ = _mock_rate_limiter()
        try:
            with patch("src.api.v1.bioprocess.BatchAnalyzer") as cls:
                analyzer = AsyncMock()
                analyzer.compare_batches.side_effect = InsufficientDataError(
                    "batch comparison", required=20, available=5
                )
                cls.return_value = analyzer
                async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                    resp = await client.post(COMPARE_URL, json=data, headers=analyst_headers)
            assert resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
            assert "20" in resp.json()["error"]
            assert "5" in resp.json()["error"]
        finally:
            rl_ctx.stop()

    @pytest.mark.asyncio
    async def test_mva_insufficient_data(self, analyst_headers):
        """MVA endpoint returns 422 for insufficient data."""
        batch_id = "BIO-2024-001"
        data = {"batch_id": batch_id, "variables": ["pH", "DO", "temperature"]}
        with patch("src.api.v1.bioprocess.BatchAnalyzer") as cls:
            analyzer = AsyncMock()
            analyzer.multivariate_analysis.side_effect = InsufficientDataError(
                "PCA analysis", required=10, available=3
            )
            cls.return_value = analyzer
            async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                resp = await client.post(_mva_url(batch_id), json=data, headers=analyst_headers)
        assert resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
        assert "10" in resp.json()["error"]

    @pytest.mark.asyncio
    async def test_deviation_insufficient_data(self, analyst_headers):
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
    async def test_spc_insufficient_data(self, analyst_headers):
        """SPC endpoint returns 422 when fewer than 20 data points."""
        batch_id = "BIO-2024-001"
        data = {"parameter_name": "pH"}
        _spc_db_override(batch_id, n_points=5)
        try:
            async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                resp = await client.post(_spc_url(batch_id), json=data, headers=analyst_headers)
            assert resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
            assert "20" in resp.json()["error"]
        finally:
            app.dependency_overrides.clear()

    @pytest.mark.asyncio
    async def test_correlation_insufficient_data(self, analyst_headers):
        """Correlation endpoint returns 422 for insufficient data."""
        batch_id = "BIO-2024-001"
        data = {"parameters": ["pH", "DO"], "method": "both"}
        with patch("src.modules.bioprocess.analytics.correlation.CorrelationAnalyzer") as cls:
            analyzer = AsyncMock()
            analyzer.compute_correlation_matrix.side_effect = InsufficientDataError(
                "correlation analysis", required=30, available=10
            )
            cls.return_value = analyzer
            async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                resp = await client.post(_correlation_url(batch_id), json=data, headers=analyst_headers)
        assert resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY


# =========================================================================
# 3. Data integrity violation handling → 500
# =========================================================================

@pytest.mark.integration
class TestDataIntegrityErrors:
    """Verify endpoints return 500 for data integrity violations."""

    @pytest.mark.asyncio
    async def test_compare_data_integrity_error(self, analyst_headers):
        """Compare endpoint returns 500 on data integrity violation."""
        data = {
            "batch_ids": ["BIO-2024-001", "BIO-2024-002"],
            "metrics": ["pH"],
            "alignment_method": "interpolation",
        }
        rl_ctx, _ = _mock_rate_limiter()
        try:
            with patch("src.api.v1.bioprocess.BatchAnalyzer") as cls:
                analyzer = AsyncMock()
                analyzer.compare_batches.side_effect = DataIntegrityError(
                    "BIO-2024-001", "pH", "2024-01-01T00:00:00"
                )
                cls.return_value = analyzer
                async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                    resp = await client.post(COMPARE_URL, json=data, headers=analyst_headers)
            assert resp.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR
            assert "integrity" in resp.json()["error"].lower()
        finally:
            rl_ctx.stop()

    @pytest.mark.asyncio
    async def test_mva_data_integrity_error(self, analyst_headers):
        """MVA endpoint returns 500 on data integrity violation."""
        batch_id = "BIO-2024-001"
        data = {"batch_id": batch_id, "variables": ["pH", "DO", "temperature"]}
        with patch("src.api.v1.bioprocess.BatchAnalyzer") as cls:
            analyzer = AsyncMock()
            analyzer.multivariate_analysis.side_effect = DataIntegrityError(
                "BIO-2024-001", "DO", "2024-01-01T12:00:00"
            )
            cls.return_value = analyzer
            async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                resp = await client.post(_mva_url(batch_id), json=data, headers=analyst_headers)
        assert resp.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR
        assert "integrity" in resp.json()["error"].lower()

    @pytest.mark.asyncio
    async def test_deviation_data_integrity_error(self, analyst_headers):
        """Deviation endpoint returns 500 on data integrity violation."""
        batch_id = "BIO-2024-001"
        data = {"reference_batch": "BIO-2024-002"}
        with patch("src.api.v1.bioprocess.BatchAnalyzer") as cls:
            analyzer = AsyncMock()
            analyzer.calculate_deviation_score.side_effect = DataIntegrityError(
                "BIO-2024-001", "temperature", "2024-01-02T00:00:00"
            )
            cls.return_value = analyzer
            async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                resp = await client.post(_deviation_url(batch_id), json=data, headers=analyst_headers)
        assert resp.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR


# =========================================================================
# 4. Alignment failure handling → 422
# =========================================================================

@pytest.mark.integration
class TestAlignmentErrors:
    """Verify endpoints return 422 for alignment failures."""

    @pytest.mark.asyncio
    async def test_compare_alignment_error(self, analyst_headers):
        """Compare endpoint returns 422 on alignment failure."""
        data = {
            "batch_ids": ["BIO-2024-001", "BIO-2024-002"],
            "metrics": ["pH"],
            "alignment_method": "interpolation",
        }
        rl_ctx, _ = _mock_rate_limiter()
        try:
            with patch("src.api.v1.bioprocess.BatchAnalyzer") as cls:
                analyzer = AsyncMock()
                analyzer.compare_batches.side_effect = AlignmentError(
                    ["BIO-2024-001", "BIO-2024-002"],
                    "No overlapping time ranges between batches",
                )
                cls.return_value = analyzer
                async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                    resp = await client.post(COMPARE_URL, json=data, headers=analyst_headers)
            assert resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
            assert "overlapping" in resp.json()["error"].lower()
        finally:
            rl_ctx.stop()

    @pytest.mark.asyncio
    async def test_deviation_alignment_error(self, analyst_headers):
        """Deviation endpoint returns 422 on alignment failure."""
        batch_id = "BIO-2024-001"
        data = {"reference_batch": "BIO-2024-002"}
        with patch("src.api.v1.bioprocess.BatchAnalyzer") as cls:
            analyzer = AsyncMock()
            analyzer.calculate_deviation_score.side_effect = AlignmentError(
                ["BIO-2024-001", "BIO-2024-002"],
                "Incompatible sampling frequencies",
            )
            cls.return_value = analyzer
            async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                resp = await client.post(_deviation_url(batch_id), json=data, headers=analyst_headers)
        assert resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
        assert "sampling" in resp.json()["error"].lower()


# =========================================================================
# 5. Invalid parameter handling → 422
# =========================================================================

@pytest.mark.integration
class TestInvalidParameterErrors:
    """Verify endpoints return 422 for invalid parameter names."""

    @pytest.mark.asyncio
    async def test_compare_invalid_parameter(self, analyst_headers):
        """Compare endpoint returns 422 for invalid parameter name."""
        data = {
            "batch_ids": ["BIO-2024-001", "BIO-2024-002"],
            "metrics": ["pH"],
            "alignment_method": "interpolation",
        }
        rl_ctx, _ = _mock_rate_limiter()
        try:
            with patch("src.api.v1.bioprocess.BatchAnalyzer") as cls:
                analyzer = AsyncMock()
                analyzer.compare_batches.side_effect = InvalidParameterError(
                    "invalid_param", ["pH", "DO", "temperature", "glucose", "lactate", "VCD"]
                )
                cls.return_value = analyzer
                async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                    resp = await client.post(COMPARE_URL, json=data, headers=analyst_headers)
            assert resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
            assert "invalid_param" in resp.json()["error"].lower()
        finally:
            rl_ctx.stop()

    @pytest.mark.asyncio
    async def test_mva_invalid_parameter(self, analyst_headers):
        """MVA endpoint returns 422 for invalid parameter name raised by analyzer."""
        batch_id = "BIO-2024-001"
        data = {"batch_id": batch_id, "variables": ["pH", "DO", "temperature"]}
        with patch("src.api.v1.bioprocess.BatchAnalyzer") as cls:
            analyzer = AsyncMock()
            analyzer.multivariate_analysis.side_effect = InvalidParameterError(
                "temperature", ["pH", "DO"]
            )
            cls.return_value = analyzer
            async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                resp = await client.post(_mva_url(batch_id), json=data, headers=analyst_headers)
        assert resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY

    @pytest.mark.asyncio
    async def test_deviation_invalid_parameter(self, analyst_headers):
        """Deviation endpoint returns 422 for invalid parameter name."""
        batch_id = "BIO-2024-001"
        data = {"reference_batch": "BIO-2024-002", "variables": ["unknown"]}
        with patch("src.api.v1.bioprocess.BatchAnalyzer") as cls:
            analyzer = AsyncMock()
            analyzer.calculate_deviation_score.side_effect = InvalidParameterError(
                "unknown", ["pH", "DO", "temperature"]
            )
            cls.return_value = analyzer
            async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                resp = await client.post(_deviation_url(batch_id), json=data, headers=analyst_headers)
        assert resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY

    @pytest.mark.asyncio
    async def test_correlation_invalid_parameter(self, analyst_headers):
        """Correlation endpoint returns 422 for invalid parameter name."""
        batch_id = "BIO-2024-001"
        data = {"parameters": ["pH", "nonexistent"], "method": "both"}
        with patch("src.modules.bioprocess.analytics.correlation.CorrelationAnalyzer") as cls:
            analyzer = AsyncMock()
            analyzer.compute_correlation_matrix.side_effect = InvalidParameterError(
                "nonexistent", ["pH", "DO", "temperature"]
            )
            cls.return_value = analyzer
            async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                resp = await client.post(_correlation_url(batch_id), json=data, headers=analyst_headers)
        assert resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY


# =========================================================================
# 6. Database connection failure and retry → 503
# =========================================================================

@pytest.mark.integration
class TestDatabaseConnectionErrors:
    """Verify endpoints return 503 on database connection failure."""

    @pytest.mark.asyncio
    async def test_compare_db_connection_error(self, analyst_headers):
        """Compare endpoint returns 503 on database connection failure."""
        data = {
            "batch_ids": ["BIO-2024-001", "BIO-2024-002"],
            "metrics": ["pH"],
            "alignment_method": "interpolation",
        }
        rl_ctx, _ = _mock_rate_limiter()
        try:
            with patch("src.api.v1.bioprocess.BatchAnalyzer") as cls:
                analyzer = AsyncMock()
                analyzer.compare_batches.side_effect = DatabaseConnectionError(
                    message="Connection refused", attempts=3
                )
                cls.return_value = analyzer
                async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                    resp = await client.post(COMPARE_URL, json=data, headers=analyst_headers)
            assert resp.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
            assert "unavailable" in resp.json()["error"].lower()
        finally:
            rl_ctx.stop()

    @pytest.mark.asyncio
    async def test_golden_db_connection_error(self, analyst_headers):
        """Golden batch endpoint returns 503 on database connection failure."""
        data = {"candidate_batches": ["BIO-2024-001", "BIO-2024-002"]}
        with patch("src.api.v1.bioprocess.BatchAnalyzer") as cls:
            analyzer = AsyncMock()
            analyzer.identify_golden_batch.side_effect = DatabaseConnectionError(
                message="Connection timed out", attempts=3
            )
            cls.return_value = analyzer
            async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                resp = await client.post(GOLDEN_URL, json=data, headers=analyst_headers)
        assert resp.status_code == status.HTTP_503_SERVICE_UNAVAILABLE

    @pytest.mark.asyncio
    async def test_mva_db_connection_error(self, analyst_headers):
        """MVA endpoint returns 503 on database connection failure."""
        batch_id = "BIO-2024-001"
        data = {"batch_id": batch_id, "variables": ["pH", "DO", "temperature"]}
        with patch("src.api.v1.bioprocess.BatchAnalyzer") as cls:
            analyzer = AsyncMock()
            analyzer.multivariate_analysis.side_effect = DatabaseConnectionError(
                message="Connection lost", attempts=3
            )
            cls.return_value = analyzer
            async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                resp = await client.post(_mva_url(batch_id), json=data, headers=analyst_headers)
        assert resp.status_code == status.HTTP_503_SERVICE_UNAVAILABLE

    @pytest.mark.asyncio
    async def test_deviation_db_connection_error(self, analyst_headers):
        """Deviation endpoint returns 503 on database connection failure."""
        batch_id = "BIO-2024-001"
        data = {"reference_batch": "BIO-2024-002"}
        with patch("src.api.v1.bioprocess.BatchAnalyzer") as cls:
            analyzer = AsyncMock()
            analyzer.calculate_deviation_score.side_effect = DatabaseConnectionError(
                message="Connection refused", attempts=3
            )
            cls.return_value = analyzer
            async with AsyncClient(transport=_transport, base_url=BASE_URL) as client:
                resp = await client.post(_deviation_url(batch_id), json=data, headers=analyst_headers)
        assert resp.status_code == status.HTTP_503_SERVICE_UNAVAILABLE


# =========================================================================
# 7. Retry decorator unit-level integration test
# =========================================================================

@pytest.mark.integration
class TestRetryDecorator:
    """Verify the retry decorator retries and eventually raises DatabaseConnectionError."""

    @pytest.mark.asyncio
    async def test_retry_succeeds_on_second_attempt(self):
        """Operation succeeds after first failure with retry."""
        from src.core.resilience import with_db_retry

        call_count = 0

        @with_db_retry(max_attempts=3, backoff_delays=[0.01, 0.02, 0.04])
        async def flaky_operation():
            nonlocal call_count
            call_count += 1
            if call_count < 2:
                raise OperationalError("connection lost", {}, None)
            return "success"

        result = await flaky_operation()
        assert result == "success"
        assert call_count == 2

    @pytest.mark.asyncio
    async def test_retry_exhausted_raises_db_connection_error(self):
        """All retries exhausted raises DatabaseConnectionError."""
        from src.core.resilience import with_db_retry

        call_count = 0

        @with_db_retry(max_attempts=3, backoff_delays=[0.01, 0.02, 0.04])
        async def always_fails():
            nonlocal call_count
            call_count += 1
            raise OperationalError("connection refused", {}, None)

        with pytest.raises(DatabaseConnectionError) as exc_info:
            await always_fails()
        assert exc_info.value.attempts == 3
        assert call_count == 3

    @pytest.mark.asyncio
    async def test_retry_does_not_catch_non_retryable_errors(self):
        """Non-retryable exceptions propagate immediately without retry."""
        from src.core.resilience import with_db_retry

        call_count = 0

        @with_db_retry(max_attempts=3, backoff_delays=[0.01, 0.02, 0.04])
        async def raises_value_error():
            nonlocal call_count
            call_count += 1
            raise ValueError("bad input")

        with pytest.raises(ValueError, match="bad input"):
            await raises_value_error()
        assert call_count == 1  # No retries for non-retryable errors
