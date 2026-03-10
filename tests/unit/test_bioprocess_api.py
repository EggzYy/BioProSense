"""Unit tests for bioprocess API endpoints."""

import pytest
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi import status
from httpx import ASGITransport, AsyncClient

from src.core.auth import create_access_token
from src.main import app
from src.modules.bioprocess.analytics.batch_analyzer import (
    ComparisonResult,
    GoldenBatchResult,
)
from src.modules.bioprocess.analytics.exceptions import (
    AlignmentError,
    BatchNotFoundError,
    InsufficientDataError,
)


@pytest.fixture
def auth_token():
    """Create a valid JWT token for testing."""
    return create_access_token(
        data={"sub": "test_user", "roles": ["reader", "analyst"]}
    )


@pytest.fixture
def auth_headers(auth_token):
    """Create authorization headers with JWT token."""
    return {"Authorization": f"Bearer {auth_token}"}


class TestBatchComparisonEndpoint:
    """Test suite for POST /api/v1/bioprocess/batches/compare endpoint."""

    @pytest.mark.asyncio
    async def test_compare_batches_success(self, auth_headers):
        """Test successful batch comparison with valid inputs."""
        # Arrange
        request_data = {
            "batch_ids": ["BIO-2024-001", "BIO-2024-002", "BIO-2024-003"],
            "metrics": ["pH", "DO", "temperature"],
            "reference_batch": "BIO-2024-001",
            "alignment_method": "interpolation"
        }
        
        # Mock ComparisonResult
        mock_result = ComparisonResult(
            aligned_data=MagicMock(to_dict=lambda orient: {"data": [[7.0, 50.0, 37.0]]}),
            reference_batch="BIO-2024-001",
            deviation_scores={"BIO-2024-002": 5.2, "BIO-2024-003": 8.7},
            alignment_method="interpolation",
            timestamp=datetime.utcnow().isoformat()
        )
        
        # Mock BatchAnalyzer.compare_batches
        with patch("src.api.v1.bioprocess.BatchAnalyzer") as mock_analyzer_class:
            mock_analyzer = AsyncMock()
            mock_analyzer.compare_batches.return_value = mock_result
            mock_analyzer_class.return_value = mock_analyzer
            
            # Mock rate limiter to allow request
            with patch("src.core.rate_limit.get_rate_limiter") as mock_get_limiter:
                mock_limiter = AsyncMock()
                mock_limiter.check_rate_limit.return_value = (True, 1, 0)
                mock_get_limiter.return_value = mock_limiter
                
                # Act
                async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                    response = await client.post(
                        "/api/v1/bioprocess/batches/compare",
                        json=request_data,
                        headers=auth_headers
                    )
                
                # Assert
                assert response.status_code == status.HTTP_200_OK
                data = response.json()
                assert data["success"] is True
                assert "aligned_data" in data["data"]
                assert data["data"]["reference_batch"] == "BIO-2024-001"
                assert "deviation_scores" in data["data"]
                
                # Verify analyzer was called with correct parameters
                mock_analyzer.compare_batches.assert_called_once()
                call_kwargs = mock_analyzer.compare_batches.call_args.kwargs
                assert call_kwargs["batch_ids"] == request_data["batch_ids"]
                assert call_kwargs["metrics"] == request_data["metrics"]
                assert call_kwargs["reference_batch"] == request_data["reference_batch"]
                assert call_kwargs["alignment_method"] == request_data["alignment_method"]
                assert call_kwargs["user_id"] == "test_user"

    @pytest.mark.asyncio
    async def test_compare_batches_batch_not_found(self, auth_headers):
        """Test batch comparison with non-existent batch ID."""
        # Arrange
        request_data = {
            "batch_ids": ["BIO-2024-001", "BIO-9999-999"],
            "metrics": ["pH", "DO"],
            "alignment_method": "interpolation"
        }
        
        # Mock BatchAnalyzer to raise BatchNotFoundError
        with patch("src.api.v1.bioprocess.BatchAnalyzer") as mock_analyzer_class:
            mock_analyzer = AsyncMock()
            mock_analyzer.compare_batches.side_effect = BatchNotFoundError("BIO-9999-999")
            mock_analyzer_class.return_value = mock_analyzer
            
            # Mock rate limiter to allow request
            with patch("src.core.rate_limit.get_rate_limiter") as mock_get_limiter:
                mock_limiter = AsyncMock()
                mock_limiter.check_rate_limit.return_value = (True, 1, 0)
                mock_get_limiter.return_value = mock_limiter
                
                # Act
                async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                    response = await client.post(
                        "/api/v1/bioprocess/batches/compare",
                        json=request_data,
                        headers=auth_headers
                    )
                
                # Assert
                assert response.status_code == status.HTTP_404_NOT_FOUND
                assert "BIO-9999-999" in response.json()["detail"]

    @pytest.mark.asyncio
    async def test_compare_batches_insufficient_data(self, auth_headers):
        """Test batch comparison with insufficient data points."""
        # Arrange
        request_data = {
            "batch_ids": ["BIO-2024-001", "BIO-2024-002"],
            "metrics": ["pH"],
            "alignment_method": "interpolation"
        }
        
        # Mock BatchAnalyzer to raise InsufficientDataError
        with patch("src.api.v1.bioprocess.BatchAnalyzer") as mock_analyzer_class:
            mock_analyzer = AsyncMock()
            mock_analyzer.compare_batches.side_effect = InsufficientDataError(
                operation="batch comparison",
                required=20,
                available=5
            )
            mock_analyzer_class.return_value = mock_analyzer
            
            # Mock rate limiter to allow request
            with patch("src.core.rate_limit.get_rate_limiter") as mock_get_limiter:
                mock_limiter = AsyncMock()
                mock_limiter.check_rate_limit.return_value = (True, 1, 0)
                mock_get_limiter.return_value = mock_limiter
                
                # Act
                async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                    response = await client.post(
                        "/api/v1/bioprocess/batches/compare",
                        json=request_data,
                        headers=auth_headers
                    )
                
                # Assert
                assert response.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
                assert "20 data points" in response.json()["detail"]

    @pytest.mark.asyncio
    async def test_compare_batches_unauthorized(self):
        """Test batch comparison without authentication."""
        # Arrange
        request_data = {
            "batch_ids": ["BIO-2024-001", "BIO-2024-002"],
            "metrics": ["pH"],
            "alignment_method": "interpolation"
        }
        
        # Act - no auth headers
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post(
                "/api/v1/bioprocess/batches/compare",
                json=request_data
            )
        
        # Assert
        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    @pytest.mark.asyncio
    async def test_compare_batches_rate_limit_exceeded(self, auth_headers):
        """Test batch comparison rate limiting (100 requests/minute per user)."""
        # Arrange
        request_data = {
            "batch_ids": ["BIO-2024-001", "BIO-2024-002"],
            "metrics": ["pH"],
            "alignment_method": "interpolation"
        }
        
        # Mock ComparisonResult
        mock_result = ComparisonResult(
            aligned_data=MagicMock(to_dict=lambda orient: {"data": [[7.0]]}),
            reference_batch="BIO-2024-001",
            deviation_scores={"BIO-2024-002": 5.2},
            alignment_method="interpolation",
            timestamp="2024-01-01T00:00:00"
        )
        
        # Mock BatchAnalyzer
        with patch("src.api.v1.bioprocess.BatchAnalyzer") as mock_analyzer_class:
            mock_analyzer = AsyncMock()
            mock_analyzer.compare_batches.return_value = mock_result
            mock_analyzer_class.return_value = mock_analyzer
            
            # Mock rate limiter to block request
            with patch("src.core.rate_limit.get_rate_limiter") as mock_get_limiter:
                mock_limiter = AsyncMock()
                mock_limiter.check_rate_limit.return_value = (False, 100, 30)
                mock_get_limiter.return_value = mock_limiter
                
                # Act
                async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                    response = await client.post(
                        "/api/v1/bioprocess/batches/compare",
                        json=request_data,
                        headers=auth_headers
                    )
                
                # Assert
                assert response.status_code == status.HTTP_429_TOO_MANY_REQUESTS
                assert "Rate limit exceeded" in response.json()["detail"]
                assert "100 requests per 60 seconds" in response.json()["detail"]
                assert response.headers.get("Retry-After") == "30"

    @pytest.mark.asyncio
    async def test_compare_batches_rate_limit_allows_under_limit(self, auth_headers):
        """Test batch comparison allows requests under rate limit."""
        # Arrange
        request_data = {
            "batch_ids": ["BIO-2024-001", "BIO-2024-002"],
            "metrics": ["pH"],
            "alignment_method": "interpolation"
        }
        
        # Mock ComparisonResult
        mock_result = ComparisonResult(
            aligned_data=MagicMock(to_dict=lambda orient: {"data": [[7.0]]}),
            reference_batch="BIO-2024-001",
            deviation_scores={"BIO-2024-002": 5.2},
            alignment_method="interpolation",
            timestamp="2024-01-01T00:00:00"
        )
        
        # Mock BatchAnalyzer
        with patch("src.api.v1.bioprocess.BatchAnalyzer") as mock_analyzer_class:
            mock_analyzer = AsyncMock()
            mock_analyzer.compare_batches.return_value = mock_result
            mock_analyzer_class.return_value = mock_analyzer
            
            # Mock rate limiter to allow request
            with patch("src.core.rate_limit.get_rate_limiter") as mock_get_limiter:
                mock_limiter = AsyncMock()
                mock_limiter.check_rate_limit.return_value = (True, 50, 0)
                mock_get_limiter.return_value = mock_limiter
                
                # Act
                async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                    response = await client.post(
                        "/api/v1/bioprocess/batches/compare",
                        json=request_data,
                        headers=auth_headers
                    )
                
                # Assert
                assert response.status_code == status.HTTP_200_OK
                data = response.json()
                assert data["success"] is True


class TestGoldenBatchIdentificationEndpoint:
    """Test suite for POST /api/v1/bioprocess/batches/golden endpoint."""

    @pytest.mark.asyncio
    async def test_identify_golden_batch_success(self, auth_headers):
        """Test successful golden batch identification with valid inputs."""
        # Arrange
        request_data = {
            "candidate_batches": ["BIO-2024-001", "BIO-2024-002", "BIO-2024-003"],
            "quality_criteria": {
                "final_titer_g_l": 0.40,
                "final_viability_pct": 0.30,
                "process_stability": 0.20,
                "impurity_score": 0.10
            }
        }
        
        # Mock GoldenBatchResult
        mock_result = GoldenBatchResult(
            golden_batch_id="BIO-2024-002",
            scores={
                "BIO-2024-001": 85.3,
                "BIO-2024-002": 92.7,
                "BIO-2024-003": 78.9
            },
            criteria_weights=request_data["quality_criteria"],
            individual_scores={
                "BIO-2024-001": {
                    "final_titer_g_l": 90.0,
                    "final_viability_pct": 85.0,
                    "process_stability": 80.0,
                    "impurity_score": 85.0
                },
                "BIO-2024-002": {
                    "final_titer_g_l": 100.0,
                    "final_viability_pct": 92.0,
                    "process_stability": 88.0,
                    "impurity_score": 90.0
                },
                "BIO-2024-003": {
                    "final_titer_g_l": 75.0,
                    "final_viability_pct": 80.0,
                    "process_stability": 82.0,
                    "impurity_score": 78.0
                }
            },
            timestamp=datetime.utcnow().isoformat()
        )
        
        # Mock BatchAnalyzer.identify_golden_batch
        with patch("src.api.v1.bioprocess.BatchAnalyzer") as mock_analyzer_class:
            mock_analyzer = AsyncMock()
            mock_analyzer.identify_golden_batch.return_value = mock_result
            mock_analyzer_class.return_value = mock_analyzer
            
            # Act
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                response = await client.post(
                    "/api/v1/bioprocess/batches/golden",
                    json=request_data,
                    headers=auth_headers
                )
            
            # Assert
            assert response.status_code == status.HTTP_200_OK
            data = response.json()
            assert data["success"] is True
            assert data["data"]["golden_batch_id"] == "BIO-2024-002"
            assert "scores" in data["data"]
            assert "criteria_weights" in data["data"]
            assert "individual_scores" in data["data"]
            assert data["data"]["scores"]["BIO-2024-002"] == 92.7
            
            # Verify analyzer was called with correct parameters
            mock_analyzer.identify_golden_batch.assert_called_once()
            call_kwargs = mock_analyzer.identify_golden_batch.call_args.kwargs
            assert call_kwargs["candidate_batches"] == request_data["candidate_batches"]
            assert call_kwargs["quality_criteria"] == request_data["quality_criteria"]

    @pytest.mark.asyncio
    async def test_identify_golden_batch_default_criteria(self, auth_headers):
        """Test golden batch identification with default quality criteria."""
        # Arrange
        request_data = {
            "candidate_batches": ["BIO-2024-001", "BIO-2024-002"]
        }
        
        # Mock GoldenBatchResult with default criteria
        mock_result = GoldenBatchResult(
            golden_batch_id="BIO-2024-001",
            scores={"BIO-2024-001": 88.5, "BIO-2024-002": 82.3},
            criteria_weights={
                "final_titer_g_l": 0.35,
                "final_viability_pct": 0.25,
                "process_stability": 0.20,
                "impurity_score": 0.20
            },
            individual_scores={
                "BIO-2024-001": {
                    "final_titer_g_l": 95.0,
                    "final_viability_pct": 90.0,
                    "process_stability": 85.0,
                    "impurity_score": 75.0
                },
                "BIO-2024-002": {
                    "final_titer_g_l": 85.0,
                    "final_viability_pct": 88.0,
                    "process_stability": 80.0,
                    "impurity_score": 70.0
                }
            },
            timestamp=datetime.utcnow().isoformat()
        )
        
        # Mock BatchAnalyzer.identify_golden_batch
        with patch("src.api.v1.bioprocess.BatchAnalyzer") as mock_analyzer_class:
            mock_analyzer = AsyncMock()
            mock_analyzer.identify_golden_batch.return_value = mock_result
            mock_analyzer_class.return_value = mock_analyzer
            
            # Act
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                response = await client.post(
                    "/api/v1/bioprocess/batches/golden",
                    json=request_data,
                    headers=auth_headers
                )
            
            # Assert
            assert response.status_code == status.HTTP_200_OK
            data = response.json()
            assert data["success"] is True
            assert data["data"]["golden_batch_id"] == "BIO-2024-001"
            # Verify default criteria were used
            assert data["data"]["criteria_weights"]["final_titer_g_l"] == 0.35
            assert data["data"]["criteria_weights"]["final_viability_pct"] == 0.25

    @pytest.mark.asyncio
    async def test_identify_golden_batch_not_found(self, auth_headers):
        """Test golden batch identification with non-existent batch ID."""
        # Arrange
        request_data = {
            "candidate_batches": ["BIO-2024-001", "BIO-9999-999"]
        }
        
        # Mock BatchAnalyzer to raise BatchNotFoundError
        with patch("src.api.v1.bioprocess.BatchAnalyzer") as mock_analyzer_class:
            mock_analyzer = AsyncMock()
            mock_analyzer.identify_golden_batch.side_effect = BatchNotFoundError("BIO-9999-999")
            mock_analyzer_class.return_value = mock_analyzer
            
            # Act
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                response = await client.post(
                    "/api/v1/bioprocess/batches/golden",
                    json=request_data,
                    headers=auth_headers
                )
            
            # Assert
            assert response.status_code == status.HTTP_404_NOT_FOUND
            assert "BIO-9999-999" in response.json()["detail"]

    @pytest.mark.asyncio
    async def test_identify_golden_batch_invalid_criteria_weights(self, auth_headers):
        """Test golden batch identification with invalid quality criteria weights."""
        # Arrange - weights don't sum to 1.0
        request_data = {
            "candidate_batches": ["BIO-2024-001", "BIO-2024-002"],
            "quality_criteria": {
                "final_titer_g_l": 0.50,
                "final_viability_pct": 0.30,
                "process_stability": 0.10,
                "impurity_score": 0.05  # Sum = 0.95, not 1.0
            }
        }
        
        # Act - Pydantic validation should catch this
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post(
                "/api/v1/bioprocess/batches/golden",
                json=request_data,
                headers=auth_headers
            )
        
        # Assert
        assert response.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
        assert "sum to 1.0" in response.json()["detail"][0]["msg"]

    @pytest.mark.asyncio
    async def test_identify_golden_batch_insufficient_candidates(self, auth_headers):
        """Test golden batch identification with fewer than 2 candidates."""
        # Arrange
        request_data = {
            "candidate_batches": ["BIO-2024-001"]  # Only 1 candidate
        }
        
        # Act - Pydantic validation should catch this
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post(
                "/api/v1/bioprocess/batches/golden",
                json=request_data,
                headers=auth_headers
            )
        
        # Assert
        assert response.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY

    @pytest.mark.asyncio
    async def test_identify_golden_batch_unauthorized(self):
        """Test golden batch identification without authentication."""
        # Arrange
        request_data = {
            "candidate_batches": ["BIO-2024-001", "BIO-2024-002"]
        }
        
        # Act - no auth headers
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post(
                "/api/v1/bioprocess/batches/golden",
                json=request_data
            )
        
        # Assert
        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    @pytest.mark.asyncio
    async def test_identify_golden_batch_forbidden_reader_role(self):
        """Test golden batch identification with reader role (insufficient permissions)."""
        # Arrange
        request_data = {
            "candidate_batches": ["BIO-2024-001", "BIO-2024-002"]
        }
        
        # Create token with only reader role
        reader_token = create_access_token(
            data={"sub": "reader_user", "roles": ["reader"]}
        )
        reader_headers = {"Authorization": f"Bearer {reader_token}"}
        
        # Act
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post(
                "/api/v1/bioprocess/batches/golden",
                json=request_data,
                headers=reader_headers
            )
        
        # Assert
        assert response.status_code == status.HTTP_403_FORBIDDEN
        assert "Insufficient permissions" in response.json()["detail"]

    @pytest.mark.asyncio
    async def test_identify_golden_batch_approver_role_allowed(self):
        """Test golden batch identification with approver role (should be allowed)."""
        # Arrange
        request_data = {
            "candidate_batches": ["BIO-2024-001", "BIO-2024-002"]
        }
        
        # Create token with approver role
        approver_token = create_access_token(
            data={"sub": "approver_user", "roles": ["approver"]}
        )
        approver_headers = {"Authorization": f"Bearer {approver_token}"}
        
        # Mock GoldenBatchResult
        mock_result = GoldenBatchResult(
            golden_batch_id="BIO-2024-001",
            scores={"BIO-2024-001": 90.0, "BIO-2024-002": 85.0},
            criteria_weights={
                "final_titer_g_l": 0.35,
                "final_viability_pct": 0.25,
                "process_stability": 0.20,
                "impurity_score": 0.20
            },
            individual_scores={
                "BIO-2024-001": {
                    "final_titer_g_l": 95.0,
                    "final_viability_pct": 90.0,
                    "process_stability": 85.0,
                    "impurity_score": 85.0
                },
                "BIO-2024-002": {
                    "final_titer_g_l": 85.0,
                    "final_viability_pct": 88.0,
                    "process_stability": 82.0,
                    "impurity_score": 80.0
                }
            },
            timestamp=datetime.utcnow().isoformat()
        )
        
        # Mock BatchAnalyzer.identify_golden_batch
        with patch("src.api.v1.bioprocess.BatchAnalyzer") as mock_analyzer_class:
            mock_analyzer = AsyncMock()
            mock_analyzer.identify_golden_batch.return_value = mock_result
            mock_analyzer_class.return_value = mock_analyzer
            
            # Act
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                response = await client.post(
                    "/api/v1/bioprocess/batches/golden",
                    json=request_data,
                    headers=approver_headers
                )
            
            # Assert
            assert response.status_code == status.HTTP_200_OK
            data = response.json()
            assert data["success"] is True
            assert data["data"]["golden_batch_id"] == "BIO-2024-001"



class TestMultivariateAnalysisEndpoint:
    """Test suite for POST /api/v1/bioprocess/batches/{batch_id}/mva endpoint."""

    @pytest.mark.asyncio
    async def test_multivariate_analysis_success(self, auth_headers):
        """Test successful multivariate analysis with valid inputs."""
        # Arrange
        batch_id = "BIO-2024-001"
        request_data = {
            "batch_id": batch_id,
            "variables": ["pH", "DO", "temperature", "glucose"],
            "n_components": 3,
            "include_pls": False,
            "target_variable": None
        }
        
        # Mock MVAResults
        from src.modules.bioprocess.analytics.batch_analyzer import MVAResults
        mock_result = MVAResults(
            pca_scores=[[1.2, -0.5, 0.3], [0.8, 0.2, -0.1], [-0.3, 0.7, 0.4]],
            pca_loadings=[[0.5, 0.3, 0.2], [0.4, -0.5, 0.1], [0.3, 0.2, -0.6], [0.6, 0.4, 0.3]],
            explained_variance=[0.45, 0.30, 0.15],
            pls_coefficients=None,
            feature_names=["pH", "DO", "temperature", "glucose"],
            timestamp=datetime.utcnow().isoformat()
        )
        
        # Mock BatchAnalyzer.multivariate_analysis
        with patch("src.api.v1.bioprocess.BatchAnalyzer") as mock_analyzer_class:
            mock_analyzer = AsyncMock()
            mock_analyzer.multivariate_analysis.return_value = mock_result
            mock_analyzer_class.return_value = mock_analyzer
            
            # Act
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                response = await client.post(
                    f"/api/v1/bioprocess/batches/{batch_id}/mva",
                    json=request_data,
                    headers=auth_headers
                )
            
            # Assert
            assert response.status_code == status.HTTP_200_OK
            data = response.json()
            assert data["success"] is True
            assert "pca_scores" in data["data"]
            assert "pca_loadings" in data["data"]
            assert "explained_variance" in data["data"]
            assert data["data"]["pls_coefficients"] is None
            assert data["data"]["feature_names"] == ["pH", "DO", "temperature", "glucose"]
            assert len(data["data"]["explained_variance"]) == 3
            assert sum(data["data"]["explained_variance"]) <= 1.0
            
            # Verify analyzer was called with correct parameters
            mock_analyzer.multivariate_analysis.assert_called_once()
            call_kwargs = mock_analyzer.multivariate_analysis.call_args.kwargs
            assert call_kwargs["batch_id"] == batch_id
            assert call_kwargs["variables"] == request_data["variables"]
            assert call_kwargs["n_components"] == request_data["n_components"]
            assert call_kwargs["include_pls"] == request_data["include_pls"]
            assert call_kwargs["target_variable"] == request_data["target_variable"]

    @pytest.mark.asyncio
    async def test_multivariate_analysis_with_pls(self, auth_headers):
        """Test multivariate analysis with PLS regression enabled."""
        # Arrange
        batch_id = "BIO-2024-001"
        request_data = {
            "batch_id": batch_id,
            "variables": ["pH", "DO", "temperature", "glucose"],  # Need at least 3 variables
            "n_components": 2,
            "include_pls": True,
            "target_variable": "titer"  # Use "titer" from ALLOWED_PARAMETERS
        }
        
        # Mock MVAResults with PLS coefficients
        from src.modules.bioprocess.analytics.batch_analyzer import MVAResults
        mock_result = MVAResults(
            pca_scores=[[1.2, -0.5], [0.8, 0.2], [-0.3, 0.7]],
            pca_loadings=[[0.5, 0.3], [0.4, -0.5], [0.3, 0.2], [0.6, 0.4]],
            explained_variance=[0.55, 0.30],
            pls_coefficients=[0.42, -0.18, 0.35, 0.28],
            feature_names=["pH", "DO", "temperature", "glucose"],
            timestamp=datetime.utcnow().isoformat()
        )
        
        # Mock BatchAnalyzer.multivariate_analysis
        with patch("src.api.v1.bioprocess.BatchAnalyzer") as mock_analyzer_class:
            mock_analyzer = AsyncMock()
            mock_analyzer.multivariate_analysis.return_value = mock_result
            mock_analyzer_class.return_value = mock_analyzer
            
            # Act
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                response = await client.post(
                    f"/api/v1/bioprocess/batches/{batch_id}/mva",
                    json=request_data,
                    headers=auth_headers
                )
            
            # Assert
            assert response.status_code == status.HTTP_200_OK
            data = response.json()
            assert data["success"] is True
            assert data["data"]["pls_coefficients"] is not None
            assert len(data["data"]["pls_coefficients"]) == 4
            assert data["data"]["pls_coefficients"] == [0.42, -0.18, 0.35, 0.28]

    @pytest.mark.asyncio
    async def test_multivariate_analysis_batch_not_found(self, auth_headers):
        """Test multivariate analysis with non-existent batch ID."""
        # Arrange
        batch_id = "BIO-9999-999"
        request_data = {
            "batch_id": batch_id,
            "variables": ["pH", "DO", "temperature"],
            "n_components": 2,
            "include_pls": False,
            "target_variable": None
        }
        
        # Mock BatchAnalyzer to raise BatchNotFoundError
        with patch("src.api.v1.bioprocess.BatchAnalyzer") as mock_analyzer_class:
            mock_analyzer = AsyncMock()
            mock_analyzer.multivariate_analysis.side_effect = BatchNotFoundError(batch_id)
            mock_analyzer_class.return_value = mock_analyzer
            
            # Act
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                response = await client.post(
                    f"/api/v1/bioprocess/batches/{batch_id}/mva",
                    json=request_data,
                    headers=auth_headers
                )
            
            # Assert
            assert response.status_code == status.HTTP_404_NOT_FOUND
            assert batch_id in response.json()["detail"]

    @pytest.mark.asyncio
    async def test_multivariate_analysis_insufficient_data(self, auth_headers):
        """Test multivariate analysis with insufficient data points."""
        # Arrange
        batch_id = "BIO-2024-001"
        request_data = {
            "batch_id": batch_id,
            "variables": ["pH", "DO", "temperature"],
            "n_components": 3,
            "include_pls": False,
            "target_variable": None
        }
        
        # Mock BatchAnalyzer to raise InsufficientDataError
        with patch("src.api.v1.bioprocess.BatchAnalyzer") as mock_analyzer_class:
            mock_analyzer = AsyncMock()
            mock_analyzer.multivariate_analysis.side_effect = InsufficientDataError(
                operation="PCA",
                required=3,
                available=2
            )
            mock_analyzer_class.return_value = mock_analyzer
            
            # Act
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                response = await client.post(
                    f"/api/v1/bioprocess/batches/{batch_id}/mva",
                    json=request_data,
                    headers=auth_headers
                )
            
            # Assert
            assert response.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
            assert "3 data points" in response.json()["detail"]

    @pytest.mark.asyncio
    async def test_multivariate_analysis_invalid_n_components(self, auth_headers):
        """Test multivariate analysis with n_components exceeding number of variables."""
        # Arrange
        batch_id = "BIO-2024-001"
        request_data = {
            "batch_id": batch_id,
            "variables": ["pH", "DO", "temperature"],  # 3 variables
            "n_components": 5,  # More than variables
            "include_pls": False,
            "target_variable": None
        }
        
        # Mock BatchAnalyzer to raise ValueError
        with patch("src.api.v1.bioprocess.BatchAnalyzer") as mock_analyzer_class:
            mock_analyzer = AsyncMock()
            mock_analyzer.multivariate_analysis.side_effect = ValueError(
                "n_components (5) cannot exceed number of variables (3)"
            )
            mock_analyzer_class.return_value = mock_analyzer
            
            # Act
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                response = await client.post(
                    f"/api/v1/bioprocess/batches/{batch_id}/mva",
                    json=request_data,
                    headers=auth_headers
                )
            
            # Assert
            assert response.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
            # Check that the error is about n_components validation
            detail = response.json()["detail"]
            assert isinstance(detail, list)
            assert any("cannot exceed" in str(err.get("msg", "")) for err in detail)

    @pytest.mark.asyncio
    async def test_multivariate_analysis_pls_without_target(self, auth_headers):
        """Test multivariate analysis with PLS enabled but no target variable."""
        # Arrange
        batch_id = "BIO-2024-001"
        request_data = {
            "batch_id": batch_id,
            "variables": ["pH", "DO", "temperature"],
            "n_components": 2,
            "include_pls": True,
            "target_variable": None  # Missing target for PLS
        }
        
        # Act - Pydantic validation should catch this
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post(
                f"/api/v1/bioprocess/batches/{batch_id}/mva",
                json=request_data,
                headers=auth_headers
            )
        
        # Assert
        assert response.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
        # Check that the error is about target_variable
        detail = response.json()["detail"]
        assert isinstance(detail, list)
        assert any("target_variable" in str(err) for err in detail)

    @pytest.mark.asyncio
    async def test_multivariate_analysis_unauthorized(self):
        """Test multivariate analysis without authentication."""
        # Arrange
        batch_id = "BIO-2024-001"
        request_data = {
            "batch_id": batch_id,
            "variables": ["pH", "DO", "temperature"],
            "n_components": 2,
            "include_pls": False,
            "target_variable": None
        }
        
        # Act - no auth headers
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post(
                f"/api/v1/bioprocess/batches/{batch_id}/mva",
                json=request_data
            )
        
        # Assert
        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    @pytest.mark.asyncio
    async def test_multivariate_analysis_few_variables(self, auth_headers):
        """Test multivariate analysis with fewer than 3 variables."""
        # Arrange
        batch_id = "BIO-2024-001"
        request_data = {
            "batch_id": batch_id,
            "variables": ["pH", "DO"],  # Only 2 variables, need at least 3
            "n_components": 2,
            "include_pls": False,
            "target_variable": None
        }
        
        # Act - Pydantic validation should catch this
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post(
                f"/api/v1/bioprocess/batches/{batch_id}/mva",
                json=request_data,
                headers=auth_headers
            )
        
        # Assert
        assert response.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY


class TestDeviationScoreEndpoint:
    """Test suite for POST /api/v1/bioprocess/batches/{batch_id}/deviation endpoint."""

    @pytest.mark.asyncio
    async def test_calculate_deviation_score_success(self, auth_headers):
        """Test successful deviation score calculation with valid inputs."""
        # Arrange
        batch_id = "BIO-2024-002"
        request_data = {
            "reference_batch": "BIO-2024-001",
            "variables": ["pH", "DO", "temperature", "glucose"]
        }
        
        # Mock deviation score result
        mock_result = {
            "overall_score": 15.3,
            "deviation_level": "moderate",
            "pH": 8.2,
            "pH_level": "acceptable",
            "DO": 12.5,
            "DO_level": "moderate",
            "temperature": 18.7,
            "temperature_level": "moderate",
            "glucose": 22.1,
            "glucose_level": "moderate"
        }
        
        # Mock BatchAnalyzer.calculate_deviation_score
        with patch("src.api.v1.bioprocess.BatchAnalyzer") as mock_analyzer_class:
            mock_analyzer = AsyncMock()
            mock_analyzer.calculate_deviation_score.return_value = mock_result
            mock_analyzer_class.return_value = mock_analyzer
            
            # Act
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                response = await client.post(
                    f"/api/v1/bioprocess/batches/{batch_id}/deviation",
                    json=request_data,
                    headers=auth_headers
                )
            
            # Assert
            assert response.status_code == status.HTTP_200_OK
            data = response.json()
            assert data["success"] is True
            assert data["data"]["overall_score"] == 15.3
            assert data["data"]["deviation_level"] == "moderate"
            assert "pH" in data["data"]
            assert "DO" in data["data"]
            assert "temperature" in data["data"]
            assert "glucose" in data["data"]
            
            # Verify analyzer was called with correct parameters
            mock_analyzer.calculate_deviation_score.assert_called_once()
            call_kwargs = mock_analyzer.calculate_deviation_score.call_args.kwargs
            assert call_kwargs["batch_id"] == batch_id
            assert call_kwargs["reference_batch"] == request_data["reference_batch"]
            assert call_kwargs["variables"] == request_data["variables"]

    @pytest.mark.asyncio
    async def test_calculate_deviation_score_default_variables(self, auth_headers):
        """Test deviation score calculation with default variables."""
        # Arrange
        batch_id = "BIO-2024-002"
        request_data = {
            "reference_batch": "BIO-2024-001"
            # No variables specified - should use defaults
        }
        
        # Mock deviation score result with default variables
        mock_result = {
            "overall_score": 8.5,
            "deviation_level": "acceptable",
            "pH": 5.2,
            "pH_level": "acceptable",
            "DO": 7.8,
            "DO_level": "acceptable",
            "temperature": 9.1,
            "temperature_level": "acceptable",
            "glucose": 10.3,
            "glucose_level": "moderate",
            "lactate": 8.7,
            "lactate_level": "acceptable",
            "VCD": 6.9,
            "VCD_level": "acceptable"
        }
        
        # Mock BatchAnalyzer.calculate_deviation_score
        with patch("src.api.v1.bioprocess.BatchAnalyzer") as mock_analyzer_class:
            mock_analyzer = AsyncMock()
            mock_analyzer.calculate_deviation_score.return_value = mock_result
            mock_analyzer_class.return_value = mock_analyzer
            
            # Act
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                response = await client.post(
                    f"/api/v1/bioprocess/batches/{batch_id}/deviation",
                    json=request_data,
                    headers=auth_headers
                )
            
            # Assert
            assert response.status_code == status.HTTP_200_OK
            data = response.json()
            assert data["success"] is True
            assert data["data"]["overall_score"] == 8.5
            assert data["data"]["deviation_level"] == "acceptable"
            
            # Verify analyzer was called with None for variables (will use defaults)
            mock_analyzer.calculate_deviation_score.assert_called_once()
            call_kwargs = mock_analyzer.calculate_deviation_score.call_args.kwargs
            assert call_kwargs["variables"] is None

    @pytest.mark.asyncio
    async def test_calculate_deviation_score_self_comparison(self, auth_headers):
        """Test deviation score calculation when comparing batch to itself."""
        # Arrange
        batch_id = "BIO-2024-001"
        request_data = {
            "reference_batch": "BIO-2024-001",  # Same as batch_id
            "variables": ["pH", "DO", "temperature"]
        }
        
        # Mock deviation score result - should be all zeros
        mock_result = {
            "overall_score": 0.0,
            "deviation_level": "acceptable",
            "pH": 0.0,
            "pH_level": "acceptable",
            "DO": 0.0,
            "DO_level": "acceptable",
            "temperature": 0.0,
            "temperature_level": "acceptable"
        }
        
        # Mock BatchAnalyzer.calculate_deviation_score
        with patch("src.api.v1.bioprocess.BatchAnalyzer") as mock_analyzer_class:
            mock_analyzer = AsyncMock()
            mock_analyzer.calculate_deviation_score.return_value = mock_result
            mock_analyzer_class.return_value = mock_analyzer
            
            # Act
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                response = await client.post(
                    f"/api/v1/bioprocess/batches/{batch_id}/deviation",
                    json=request_data,
                    headers=auth_headers
                )
            
            # Assert
            assert response.status_code == status.HTTP_200_OK
            data = response.json()
            assert data["success"] is True
            assert data["data"]["overall_score"] == 0.0
            assert data["data"]["deviation_level"] == "acceptable"

    @pytest.mark.asyncio
    async def test_calculate_deviation_score_batch_not_found(self, auth_headers):
        """Test deviation score calculation with non-existent batch ID."""
        # Arrange
        batch_id = "BIO-9999-999"
        request_data = {
            "reference_batch": "BIO-2024-001",
            "variables": ["pH", "DO"]
        }
        
        # Mock BatchAnalyzer to raise BatchNotFoundError
        with patch("src.api.v1.bioprocess.BatchAnalyzer") as mock_analyzer_class:
            mock_analyzer = AsyncMock()
            mock_analyzer.calculate_deviation_score.side_effect = BatchNotFoundError(batch_id)
            mock_analyzer_class.return_value = mock_analyzer
            
            # Act
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                response = await client.post(
                    f"/api/v1/bioprocess/batches/{batch_id}/deviation",
                    json=request_data,
                    headers=auth_headers
                )
            
            # Assert
            assert response.status_code == status.HTTP_404_NOT_FOUND
            assert batch_id in response.json()["detail"]

    @pytest.mark.asyncio
    async def test_calculate_deviation_score_reference_not_found(self, auth_headers):
        """Test deviation score calculation with non-existent reference batch."""
        # Arrange
        batch_id = "BIO-2024-001"
        request_data = {
            "reference_batch": "BIO-9999-999",
            "variables": ["pH", "DO"]
        }
        
        # Mock BatchAnalyzer to raise BatchNotFoundError for reference
        with patch("src.api.v1.bioprocess.BatchAnalyzer") as mock_analyzer_class:
            mock_analyzer = AsyncMock()
            mock_analyzer.calculate_deviation_score.side_effect = BatchNotFoundError("BIO-9999-999")
            mock_analyzer_class.return_value = mock_analyzer
            
            # Act
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                response = await client.post(
                    f"/api/v1/bioprocess/batches/{batch_id}/deviation",
                    json=request_data,
                    headers=auth_headers
                )
            
            # Assert
            assert response.status_code == status.HTTP_404_NOT_FOUND
            assert "BIO-9999-999" in response.json()["detail"]

    @pytest.mark.asyncio
    async def test_calculate_deviation_score_alignment_error(self, auth_headers):
        """Test deviation score calculation with alignment failure."""
        # Arrange
        batch_id = "BIO-2024-002"
        request_data = {
            "reference_batch": "BIO-2024-001",
            "variables": ["pH", "DO"]
        }
        
        # Mock BatchAnalyzer to raise AlignmentError
        with patch("src.api.v1.bioprocess.BatchAnalyzer") as mock_analyzer_class:
            mock_analyzer = AsyncMock()
            mock_analyzer.calculate_deviation_score.side_effect = AlignmentError(
                [batch_id, request_data["reference_batch"]],
                "No overlapping time ranges for comparison"
            )
            mock_analyzer_class.return_value = mock_analyzer
            
            # Act
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                response = await client.post(
                    f"/api/v1/bioprocess/batches/{batch_id}/deviation",
                    json=request_data,
                    headers=auth_headers
                )
            
            # Assert
            assert response.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
            assert "overlapping time ranges" in response.json()["detail"]

    @pytest.mark.asyncio
    async def test_calculate_deviation_score_invalid_variable(self, auth_headers):
        """Test deviation score calculation with invalid variable name."""
        # Arrange
        batch_id = "BIO-2024-002"
        request_data = {
            "reference_batch": "BIO-2024-001",
            "variables": ["pH", "invalid_param"]  # Invalid parameter
        }
        
        # Act - Pydantic validation should catch this
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post(
                f"/api/v1/bioprocess/batches/{batch_id}/deviation",
                json=request_data,
                headers=auth_headers
            )
        
        # Assert
        assert response.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
        detail = response.json()["detail"]
        assert isinstance(detail, list)
        assert any("invalid_param" in str(err) for err in detail)

    @pytest.mark.asyncio
    async def test_calculate_deviation_score_invalid_batch_format(self, auth_headers):
        """Test deviation score calculation with invalid batch ID format."""
        # Arrange
        batch_id = "INVALID-BATCH"
        request_data = {
            "reference_batch": "BIO-2024-001",
            "variables": ["pH", "DO"]
        }
        
        # Mock BatchAnalyzer to raise BatchNotFoundError (invalid format won't be found)
        with patch("src.api.v1.bioprocess.BatchAnalyzer") as mock_analyzer_class:
            mock_analyzer = AsyncMock()
            mock_analyzer.calculate_deviation_score.side_effect = BatchNotFoundError(batch_id)
            mock_analyzer_class.return_value = mock_analyzer
            
            # Act
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                response = await client.post(
                    f"/api/v1/bioprocess/batches/{batch_id}/deviation",
                    json=request_data,
                    headers=auth_headers
                )
            
            # Assert - Should get 404 since batch doesn't exist
            assert response.status_code == status.HTTP_404_NOT_FOUND
            assert batch_id in response.json()["detail"]

    @pytest.mark.asyncio
    async def test_calculate_deviation_score_invalid_reference_format(self, auth_headers):
        """Test deviation score calculation with invalid reference batch format."""
        # Arrange
        batch_id = "BIO-2024-002"
        request_data = {
            "reference_batch": "INVALID-REF",  # Invalid format
            "variables": ["pH", "DO"]
        }
        
        # Act - Pydantic validation should catch this
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post(
                f"/api/v1/bioprocess/batches/{batch_id}/deviation",
                json=request_data,
                headers=auth_headers
            )
        
        # Assert
        assert response.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
        detail = response.json()["detail"]
        assert isinstance(detail, list)
        assert any("reference_batch" in str(err) for err in detail)

    @pytest.mark.asyncio
    async def test_calculate_deviation_score_unauthorized(self):
        """Test deviation score calculation without authentication."""
        # Arrange
        batch_id = "BIO-2024-002"
        request_data = {
            "reference_batch": "BIO-2024-001",
            "variables": ["pH", "DO"]
        }
        
        # Act - no auth headers
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post(
                f"/api/v1/bioprocess/batches/{batch_id}/deviation",
                json=request_data
            )
        
        # Assert
        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    @pytest.mark.asyncio
    async def test_calculate_deviation_score_significant_deviation(self, auth_headers):
        """Test deviation score calculation with significant deviation level."""
        # Arrange
        batch_id = "BIO-2024-003"
        request_data = {
            "reference_batch": "BIO-2024-001",
            "variables": ["pH", "DO", "temperature"]
        }
        
        # Mock deviation score result with significant deviation
        mock_result = {
            "overall_score": 45.8,
            "deviation_level": "significant",
            "pH": 38.2,
            "pH_level": "significant",
            "DO": 52.5,
            "DO_level": "significant",
            "temperature": 46.7,
            "temperature_level": "significant"
        }
        
        # Mock BatchAnalyzer.calculate_deviation_score
        with patch("src.api.v1.bioprocess.BatchAnalyzer") as mock_analyzer_class:
            mock_analyzer = AsyncMock()
            mock_analyzer.calculate_deviation_score.return_value = mock_result
            mock_analyzer_class.return_value = mock_analyzer
            
            # Act
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                response = await client.post(
                    f"/api/v1/bioprocess/batches/{batch_id}/deviation",
                    json=request_data,
                    headers=auth_headers
                )
            
            # Assert
            assert response.status_code == status.HTTP_200_OK
            data = response.json()
            assert data["success"] is True
            assert data["data"]["overall_score"] == 45.8
            assert data["data"]["deviation_level"] == "significant"
            assert data["data"]["pH_level"] == "significant"
            assert data["data"]["DO_level"] == "significant"
            assert data["data"]["temperature_level"] == "significant"



class TestSPCChartEndpoint:
    """Test suite for POST /api/v1/bioprocess/batches/{batch_id}/spc endpoint."""

    @pytest.mark.asyncio
    async def test_generate_spc_chart_success(self, auth_headers):
        """Test successful SPC chart generation with valid inputs."""
        # Arrange
        batch_id = "BIO-2024-001"
        request_data = {
            "parameter_name": "pH",
            "reference_limits": None
        }
        
        # Mock SPCChartResult
        from src.modules.bioprocess.analytics.spc import (
            SPCChartResult,
            ControlLimits,
            SPCViolation
        )
        import plotly.graph_objects as go
        
        mock_figure = go.Figure()
        mock_figure.add_trace(go.Scatter(x=[1, 2, 3], y=[7.0, 7.1, 6.9]))
        
        mock_control_limits = ControlLimits(
            ucl=7.3,
            lcl=6.7,
            center_line=7.0,
            sigma=0.1
        )
        
        mock_violations = [
            SPCViolation(
                rule_number=1,
                rule_description="One point beyond 3σ from center line",
                violation_indices=[15],
                timestamps=["2024-01-01T10:00:00"],
                severity="critical"
            )
        ]
        
        mock_result = SPCChartResult(
            figure=mock_figure,
            control_limits=mock_control_limits,
            violations=mock_violations,
            data_points=50,
            parameter_name="pH",
            batch_id=batch_id
        )
        
        # Mock SPCChartGenerator.generate_chart - patch where it's imported FROM
        with patch("src.modules.bioprocess.analytics.spc.SPCChartGenerator") as mock_spc_class:
            mock_spc = MagicMock()
            mock_spc.generate_chart.return_value = mock_result
            mock_spc_class.return_value = mock_spc
            
            # Mock database session using FastAPI dependency override
            async def mock_get_db():
                mock_db = AsyncMock()
                
                async def mock_execute(query, params=None):
                    mock_result_obj = MagicMock()
                    if "SELECT batch_id FROM batches" in str(query):
                        mock_result_obj.fetchone.return_value = (batch_id,)
                    else:  # process_data query
                        mock_result_obj.fetchall.return_value = [
                            (datetime(2024, 1, 1, 0, 0, 0) + timedelta(hours=i), 7.0 + (i % 3) * 0.1)
                            for i in range(50)
                        ]
                    return mock_result_obj
                
                mock_db.execute = mock_execute
                yield mock_db
            
            # Override the dependency
            from src.api.v1.bioprocess import get_db
            app.dependency_overrides[get_db] = mock_get_db
            
            try:
                # Act
                async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                    response = await client.post(
                        f"/api/v1/bioprocess/batches/{batch_id}/spc",
                        json=request_data,
                        headers=auth_headers
                    )
                
                # Assert
                assert response.status_code == status.HTTP_200_OK
                data = response.json()
                assert data["success"] is True
                assert "figure" in data["data"]
                assert "control_limits" in data["data"]
                assert "violations" in data["data"]
                assert data["data"]["control_limits"]["ucl"] == 7.3
                assert data["data"]["control_limits"]["lcl"] == 6.7
                assert data["data"]["control_limits"]["center_line"] == 7.0
                assert data["data"]["data_points"] == 50
                assert data["data"]["parameter_name"] == "pH"
                assert data["data"]["batch_id"] == batch_id
                assert len(data["data"]["violations"]) == 1
                assert data["data"]["violations"][0]["rule_number"] == 1
                assert data["data"]["violations"][0]["severity"] == "critical"
            finally:
                # Clean up dependency override
                app.dependency_overrides.clear()

    @pytest.mark.asyncio
    async def test_generate_spc_chart_batch_not_found(self, auth_headers):
        """Test SPC chart generation with non-existent batch ID."""
        # Arrange
        batch_id = "BIO-9999-999"
        request_data = {
            "parameter_name": "pH",
            "reference_limits": None
        }
        
        # Mock database session using FastAPI dependency override
        async def mock_get_db():
            mock_db = AsyncMock()
            
            async def mock_execute(query, params=None):
                mock_result_obj = MagicMock()
                # Batch not found - return None
                mock_result_obj.fetchone.return_value = None
                return mock_result_obj
            
            mock_db.execute = mock_execute
            yield mock_db
        
        # Override the dependency
        from src.api.v1.bioprocess import get_db
        app.dependency_overrides[get_db] = mock_get_db
        
        try:
            # Act
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                response = await client.post(
                    f"/api/v1/bioprocess/batches/{batch_id}/spc",
                    json=request_data,
                    headers=auth_headers
                )
            
            # Assert
            assert response.status_code == status.HTTP_404_NOT_FOUND
            assert batch_id in response.json()["detail"]
        finally:
            # Clean up dependency override
            app.dependency_overrides.clear()

    @pytest.mark.asyncio
    async def test_generate_spc_chart_insufficient_data(self, auth_headers):
        """Test SPC chart generation with insufficient data points (< 20)."""
        # Arrange
        batch_id = "BIO-2024-001"
        request_data = {
            "parameter_name": "pH",
            "reference_limits": None
        }
        
        # Mock database session using FastAPI dependency override
        async def mock_get_db():
            mock_db = AsyncMock()
            
            async def mock_execute(query, params=None):
                mock_result_obj = MagicMock()
                if "SELECT batch_id FROM batches" in str(query):
                    mock_result_obj.fetchone.return_value = (batch_id,)
                else:  # process_data query - only 10 data points
                    mock_result_obj.fetchall.return_value = [
                        (datetime(2024, 1, 1, 0, 0, 0) + timedelta(hours=i), 7.0)
                        for i in range(10)
                    ]
                return mock_result_obj
            
            mock_db.execute = mock_execute
            yield mock_db
        
        # Override the dependency
        from src.api.v1.bioprocess import get_db
        app.dependency_overrides[get_db] = mock_get_db
        
        try:
            # Act
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                response = await client.post(
                    f"/api/v1/bioprocess/batches/{batch_id}/spc",
                    json=request_data,
                    headers=auth_headers
                )
            
            # Assert
            assert response.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
            assert "20 data points" in response.json()["detail"]
        finally:
            # Clean up dependency override
            app.dependency_overrides.clear()

    @pytest.mark.asyncio
    async def test_generate_spc_chart_unauthorized(self):
        """Test SPC chart generation without authentication."""
        # Arrange
        batch_id = "BIO-2024-001"
        request_data = {
            "parameter_name": "pH",
            "reference_limits": None
        }
        
        # Act - no auth headers
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post(
                f"/api/v1/bioprocess/batches/{batch_id}/spc",
                json=request_data
            )
        
        # Assert
        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    @pytest.mark.asyncio
    async def test_generate_spc_chart_with_reference_limits(self, auth_headers):
        """Test SPC chart generation with custom reference limits."""
        # Arrange
        batch_id = "BIO-2024-001"
        request_data = {
            "parameter_name": "pH",
            "reference_limits": {
                "ucl": 7.5,
                "lcl": 6.5,
                "center_line": 7.0,
                "sigma": 0.167
            }
        }
        
        # Mock SPCChartResult
        from src.modules.bioprocess.analytics.spc import (
            SPCChartResult,
            ControlLimits,
            SPCViolation
        )
        import plotly.graph_objects as go
        
        mock_figure = go.Figure()
        mock_figure.add_trace(go.Scatter(x=[1, 2, 3], y=[7.0, 7.1, 6.9]))
        
        mock_control_limits = ControlLimits(
            ucl=7.5,
            lcl=6.5,
            center_line=7.0,
            sigma=0.167
        )
        
        mock_result = SPCChartResult(
            figure=mock_figure,
            control_limits=mock_control_limits,
            violations=[],
            data_points=50,
            parameter_name="pH",
            batch_id=batch_id
        )
        
        # Mock SPCChartGenerator.generate_chart
        with patch("src.modules.bioprocess.analytics.spc.SPCChartGenerator") as mock_spc_class:
            mock_spc = MagicMock()
            mock_spc.generate_chart.return_value = mock_result
            mock_spc_class.return_value = mock_spc
            
            # Mock database session using FastAPI dependency override
            async def mock_get_db():
                mock_db = AsyncMock()
                
                async def mock_execute(query, params=None):
                    mock_result_obj = MagicMock()
                    if "SELECT batch_id FROM batches" in str(query):
                        mock_result_obj.fetchone.return_value = (batch_id,)
                    else:  # process_data query
                        mock_result_obj.fetchall.return_value = [
                            (datetime(2024, 1, 1, 0, 0, 0) + timedelta(hours=i), 7.0 + (i % 3) * 0.1)
                            for i in range(50)
                        ]
                    return mock_result_obj
                
                mock_db.execute = mock_execute
                yield mock_db
            
            # Override the dependency
            from src.api.v1.bioprocess import get_db
            app.dependency_overrides[get_db] = mock_get_db
            
            try:
                # Act
                async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                    response = await client.post(
                        f"/api/v1/bioprocess/batches/{batch_id}/spc",
                        json=request_data,
                        headers=auth_headers
                    )
                
                # Assert
                assert response.status_code == status.HTTP_200_OK
                data = response.json()
                assert data["success"] is True
                assert data["data"]["control_limits"]["ucl"] == 7.5
                assert data["data"]["control_limits"]["lcl"] == 6.5
                assert data["data"]["control_limits"]["center_line"] == 7.0
                assert len(data["data"]["violations"]) == 0
            finally:
                # Clean up dependency override
                app.dependency_overrides.clear()



class TestCorrelationAnalysisEndpoint:
    """Test suite for POST /api/v1/bioprocess/batches/{batch_id}/correlation endpoint."""

    @pytest.mark.asyncio
    async def test_compute_correlation_analysis_success(self, auth_headers):
        """Test successful correlation analysis with valid inputs."""
        # Arrange
        batch_id = "BIO-2024-001"
        request_data = {
            "batch_id": batch_id,
            "parameters": ["pH", "DO", "temperature", "glucose"],
            "method": "both",
            "significance_threshold": 0.7
        }
        
        # Mock CorrelationResult
        from src.modules.bioprocess.analytics.correlation import CorrelationResult
        import pandas as pd
        
        # Create mock correlation matrices
        pearson_matrix = pd.DataFrame(
            [[1.0, 0.85, -0.62, 0.45],
             [0.85, 1.0, -0.55, 0.38],
             [-0.62, -0.55, 1.0, -0.72],
             [0.45, 0.38, -0.72, 1.0]],
            index=["pH", "DO", "temperature", "glucose"],
            columns=["pH", "DO", "temperature", "glucose"]
        )
        
        spearman_matrix = pd.DataFrame(
            [[1.0, 0.82, -0.65, 0.48],
             [0.82, 1.0, -0.58, 0.41],
             [-0.65, -0.58, 1.0, -0.75],
             [0.48, 0.41, -0.75, 1.0]],
            index=["pH", "DO", "temperature", "glucose"],
            columns=["pH", "DO", "temperature", "glucose"]
        )
        
        mock_result = CorrelationResult(
            pearson_matrix=pearson_matrix,
            spearman_matrix=spearman_matrix,
            significant_correlations=[
                ("pH", "DO", 0.85),
                ("temperature", "glucose", -0.72),
                ("temperature", "DO", -0.55)
            ],
            quality_correlations={},
            timestamp=datetime.utcnow().isoformat()
        )
        
        # Mock CorrelationAnalyzer.compute_correlation_matrix
        with patch("src.modules.bioprocess.analytics.correlation.CorrelationAnalyzer") as mock_analyzer_class:
            mock_analyzer = AsyncMock()
            mock_analyzer.compute_correlation_matrix.return_value = mock_result
            mock_analyzer_class.return_value = mock_analyzer
            
            # Act
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                response = await client.post(
                    f"/api/v1/bioprocess/batches/{batch_id}/correlation",
                    json=request_data,
                    headers=auth_headers
                )
            
            # Assert
            assert response.status_code == status.HTTP_200_OK
            data = response.json()
            assert data["success"] is True
            assert "pearson_matrix" in data["data"]
            assert "spearman_matrix" in data["data"]
            assert "significant_correlations" in data["data"]
            assert len(data["data"]["significant_correlations"]) == 3
            assert data["data"]["significant_correlations"][0] == ["pH", "DO", 0.85]
            
            # Verify analyzer was called with correct parameters
            mock_analyzer.compute_correlation_matrix.assert_called_once()
            call_kwargs = mock_analyzer.compute_correlation_matrix.call_args.kwargs
            assert call_kwargs["batch_id"] == batch_id
            assert call_kwargs["parameters"] == request_data["parameters"]
            assert call_kwargs["method"] == request_data["method"]
            assert call_kwargs["significance_threshold"] == request_data["significance_threshold"]

    @pytest.mark.asyncio
    async def test_compute_correlation_analysis_pearson_only(self, auth_headers):
        """Test correlation analysis with Pearson method only."""
        # Arrange
        batch_id = "BIO-2024-001"
        request_data = {
            "batch_id": batch_id,
            "parameters": ["pH", "DO", "temperature"],
            "method": "pearson",
            "significance_threshold": 0.6
        }
        
        # Mock CorrelationResult with only Pearson matrix
        from src.modules.bioprocess.analytics.correlation import CorrelationResult
        import pandas as pd
        
        pearson_matrix = pd.DataFrame(
            [[1.0, 0.75, -0.68],
             [0.75, 1.0, -0.52],
             [-0.68, -0.52, 1.0]],
            index=["pH", "DO", "temperature"],
            columns=["pH", "DO", "temperature"]
        )
        
        mock_result = CorrelationResult(
            pearson_matrix=pearson_matrix,
            spearman_matrix=pd.DataFrame(),  # Empty for pearson-only
            significant_correlations=[
                ("pH", "DO", 0.75),
                ("pH", "temperature", -0.68)
            ],
            quality_correlations={},
            timestamp=datetime.utcnow().isoformat()
        )
        
        # Mock CorrelationAnalyzer.compute_correlation_matrix
        with patch("src.modules.bioprocess.analytics.correlation.CorrelationAnalyzer") as mock_analyzer_class:
            mock_analyzer = AsyncMock()
            mock_analyzer.compute_correlation_matrix.return_value = mock_result
            mock_analyzer_class.return_value = mock_analyzer
            
            # Act
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                response = await client.post(
                    f"/api/v1/bioprocess/batches/{batch_id}/correlation",
                    json=request_data,
                    headers=auth_headers
                )
            
            # Assert
            assert response.status_code == status.HTTP_200_OK
            data = response.json()
            assert data["success"] is True
            assert data["data"]["pearson_matrix"] != {}
            assert data["data"]["spearman_matrix"] == {}
            assert len(data["data"]["significant_correlations"]) == 2

    @pytest.mark.asyncio
    async def test_compute_correlation_analysis_spearman_only(self, auth_headers):
        """Test correlation analysis with Spearman method only."""
        # Arrange
        batch_id = "BIO-2024-001"
        request_data = {
            "batch_id": batch_id,
            "parameters": ["pH", "DO"],
            "method": "spearman",
            "significance_threshold": 0.8
        }
        
        # Mock CorrelationResult with only Spearman matrix
        from src.modules.bioprocess.analytics.correlation import CorrelationResult
        import pandas as pd
        
        spearman_matrix = pd.DataFrame(
            [[1.0, 0.88],
             [0.88, 1.0]],
            index=["pH", "DO"],
            columns=["pH", "DO"]
        )
        
        mock_result = CorrelationResult(
            pearson_matrix=pd.DataFrame(),  # Empty for spearman-only
            spearman_matrix=spearman_matrix,
            significant_correlations=[
                ("pH", "DO", 0.88)
            ],
            quality_correlations={},
            timestamp=datetime.utcnow().isoformat()
        )
        
        # Mock CorrelationAnalyzer.compute_correlation_matrix
        with patch("src.modules.bioprocess.analytics.correlation.CorrelationAnalyzer") as mock_analyzer_class:
            mock_analyzer = AsyncMock()
            mock_analyzer.compute_correlation_matrix.return_value = mock_result
            mock_analyzer_class.return_value = mock_analyzer
            
            # Act
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                response = await client.post(
                    f"/api/v1/bioprocess/batches/{batch_id}/correlation",
                    json=request_data,
                    headers=auth_headers
                )
            
            # Assert
            assert response.status_code == status.HTTP_200_OK
            data = response.json()
            assert data["success"] is True
            assert data["data"]["pearson_matrix"] == {}
            assert data["data"]["spearman_matrix"] != {}
            assert len(data["data"]["significant_correlations"]) == 1

    @pytest.mark.asyncio
    async def test_compute_correlation_analysis_batch_not_found(self, auth_headers):
        """Test correlation analysis with non-existent batch ID."""
        # Arrange
        batch_id = "BIO-9999-999"
        request_data = {
            "batch_id": batch_id,
            "parameters": ["pH", "DO"],
            "method": "both",
            "significance_threshold": 0.7
        }
        
        # Mock CorrelationAnalyzer to raise BatchNotFoundError
        with patch("src.modules.bioprocess.analytics.correlation.CorrelationAnalyzer") as mock_analyzer_class:
            mock_analyzer = AsyncMock()
            mock_analyzer.compute_correlation_matrix.side_effect = BatchNotFoundError(batch_id)
            mock_analyzer_class.return_value = mock_analyzer
            
            # Act
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                response = await client.post(
                    f"/api/v1/bioprocess/batches/{batch_id}/correlation",
                    json=request_data,
                    headers=auth_headers
                )
            
            # Assert
            assert response.status_code == status.HTTP_404_NOT_FOUND
            assert batch_id in response.json()["detail"]

    @pytest.mark.asyncio
    async def test_compute_correlation_analysis_insufficient_data(self, auth_headers):
        """Test correlation analysis with insufficient data points (< 30)."""
        # Arrange
        batch_id = "BIO-2024-001"
        request_data = {
            "batch_id": batch_id,
            "parameters": ["pH", "DO", "temperature"],
            "method": "both",
            "significance_threshold": 0.7
        }
        
        # Mock CorrelationAnalyzer to raise InsufficientDataError
        with patch("src.modules.bioprocess.analytics.correlation.CorrelationAnalyzer") as mock_analyzer_class:
            mock_analyzer = AsyncMock()
            mock_analyzer.compute_correlation_matrix.side_effect = InsufficientDataError(
                operation="Correlation analysis",
                required=30,
                available=15
            )
            mock_analyzer_class.return_value = mock_analyzer
            
            # Act
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                response = await client.post(
                    f"/api/v1/bioprocess/batches/{batch_id}/correlation",
                    json=request_data,
                    headers=auth_headers
                )
            
            # Assert
            assert response.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
            assert "30 data points" in response.json()["detail"]

    @pytest.mark.asyncio
    async def test_compute_correlation_analysis_invalid_parameters(self, auth_headers):
        """Test correlation analysis with fewer than 2 parameters."""
        # Arrange
        batch_id = "BIO-2024-001"
        request_data = {
            "batch_id": batch_id,
            "parameters": ["pH"],  # Only 1 parameter, need at least 2
            "method": "both",
            "significance_threshold": 0.7
        }
        
        # Act - Pydantic validation should catch this
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post(
                f"/api/v1/bioprocess/batches/{batch_id}/correlation",
                json=request_data,
                headers=auth_headers
            )
        
        # Assert
        assert response.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY

    @pytest.mark.asyncio
    async def test_compute_correlation_analysis_invalid_threshold(self, auth_headers):
        """Test correlation analysis with invalid significance threshold."""
        # Arrange
        batch_id = "BIO-2024-001"
        request_data = {
            "batch_id": batch_id,
            "parameters": ["pH", "DO"],
            "method": "both",
            "significance_threshold": 1.5  # Invalid, must be in [0, 1]
        }
        
        # Act - Pydantic validation should catch this
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post(
                f"/api/v1/bioprocess/batches/{batch_id}/correlation",
                json=request_data,
                headers=auth_headers
            )
        
        # Assert
        assert response.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY

    @pytest.mark.asyncio
    async def test_compute_correlation_analysis_unauthorized(self):
        """Test correlation analysis without authentication."""
        # Arrange
        batch_id = "BIO-2024-001"
        request_data = {
            "batch_id": batch_id,
            "parameters": ["pH", "DO"],
            "method": "both",
            "significance_threshold": 0.7
        }
        
        # Act - no auth headers
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post(
                f"/api/v1/bioprocess/batches/{batch_id}/correlation",
                json=request_data
            )
        
        # Assert
        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    @pytest.mark.asyncio
    async def test_compute_correlation_analysis_no_significant_correlations(self, auth_headers):
        """Test correlation analysis when no correlations exceed threshold."""
        # Arrange
        batch_id = "BIO-2024-001"
        request_data = {
            "parameters": ["pH", "DO", "temperature"],
            "method": "both",
            "significance_threshold": 0.95  # Very high threshold
        }
        
        # Mock CorrelationResult with no significant correlations
        from src.modules.bioprocess.analytics.correlation import CorrelationResult
        import pandas as pd
        
        pearson_matrix = pd.DataFrame(
            [[1.0, 0.25, -0.18],
             [0.25, 1.0, -0.12],
             [-0.18, -0.12, 1.0]],
            index=["pH", "DO", "temperature"],
            columns=["pH", "DO", "temperature"]
        )
        
        spearman_matrix = pd.DataFrame(
            [[1.0, 0.22, -0.15],
             [0.22, 1.0, -0.10],
             [-0.15, -0.10, 1.0]],
            index=["pH", "DO", "temperature"],
            columns=["pH", "DO", "temperature"]
        )
        
        mock_result = CorrelationResult(
            pearson_matrix=pearson_matrix,
            spearman_matrix=spearman_matrix,
            significant_correlations=[],  # No significant correlations
            quality_correlations={},
            timestamp=datetime.utcnow().isoformat()
        )
        
        # Mock CorrelationAnalyzer.compute_correlation_matrix
        with patch("src.modules.bioprocess.analytics.correlation.CorrelationAnalyzer") as mock_analyzer_class:
            mock_analyzer = AsyncMock()
            mock_analyzer.compute_correlation_matrix.return_value = mock_result
            mock_analyzer_class.return_value = mock_analyzer
            
            # Act
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                response = await client.post(
                    f"/api/v1/bioprocess/batches/{batch_id}/correlation",
                    json=request_data,
                    headers=auth_headers
                )
            
            # Assert
            assert response.status_code == status.HTTP_200_OK
            data = response.json()
            assert data["success"] is True
            assert len(data["data"]["significant_correlations"]) == 0
            assert data["data"]["pearson_matrix"] != {}
            assert data["data"]["spearman_matrix"] != {}
