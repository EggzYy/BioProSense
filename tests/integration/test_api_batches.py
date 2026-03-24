"""Integration tests for batch CRUD endpoints.

Covers:
- GET /api/v1/bioprocess/batches (list with filters + pagination)
- GET /api/v1/bioprocess/batches/{batch_id} (detail with parameter_summary)
- GET /api/v1/bioprocess/batches/{batch_id}/comparison (batch comparison)
- 404 for non-existent batch
- Pydantic schema conformance via model_validate()

Requirements: 9.1, 9.2, 9.3
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import status

from src.schemas.bioprocess import (
    BatchComparisonResponse,
    BatchDetailResponse,
    BatchSummary,
    PaginationMeta,
    ParameterStats,
)


BATCHES_URL = "/api/v1/bioprocess/batches"


def _detail_url(batch_id: str) -> str:
    return f"{BATCHES_URL}/{batch_id}"


def _comparison_url(batch_id: str) -> str:
    return f"{BATCHES_URL}/{batch_id}/comparison"


# =========================================================================
# 1. List Batches
# =========================================================================


@pytest.mark.integration
class TestListBatches:
    @pytest.mark.asyncio
    async def test_list_batches_returns_envelope(self, client, analyst_headers):
        resp = await client.get(BATCHES_URL, headers=analyst_headers)
        assert resp.status_code == status.HTTP_200_OK
        body = resp.json()
        assert body["success"] is True
        assert isinstance(body["data"], list)
        assert body["meta"] is not None
        # Validate meta conforms to PaginationMeta
        PaginationMeta.model_validate(body["meta"])

    @pytest.mark.asyncio
    async def test_list_batches_pagination_defaults(self, client, analyst_headers):
        resp = await client.get(BATCHES_URL, headers=analyst_headers)
        body = resp.json()
        meta = body["meta"]
        assert meta["page"] == 1
        assert meta["limit"] == 100

    @pytest.mark.asyncio
    async def test_list_batches_custom_pagination(self, client, analyst_headers):
        resp = await client.get(BATCHES_URL, params={"page": 1, "limit": 2}, headers=analyst_headers)
        assert resp.status_code == status.HTTP_200_OK
        body = resp.json()
        assert body["meta"]["limit"] == 2

    @pytest.mark.asyncio
    async def test_list_batches_filter_by_facility(self, client, analyst_headers):
        resp = await client.get(BATCHES_URL, params={"facility": "Site-Alpha"}, headers=analyst_headers)
        assert resp.status_code == status.HTTP_200_OK

    @pytest.mark.asyncio
    async def test_list_batches_filter_by_product(self, client, analyst_headers):
        resp = await client.get(BATCHES_URL, params={"product": "mAb-B"}, headers=analyst_headers)
        assert resp.status_code == status.HTTP_200_OK

    @pytest.mark.asyncio
    async def test_list_batches_filter_by_status(self, client, analyst_headers):
        resp = await client.get(BATCHES_URL, params={"status": "released"}, headers=analyst_headers)
        assert resp.status_code == status.HTTP_200_OK

    @pytest.mark.asyncio
    async def test_list_batches_invalid_start_date_returns_422(self, client, analyst_headers):
        resp = await client.get(BATCHES_URL, params={"start_date": "not-a-date"}, headers=analyst_headers)
        assert resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY

    @pytest.mark.asyncio
    async def test_list_batches_invalid_end_date_returns_422(self, client, analyst_headers):
        resp = await client.get(BATCHES_URL, params={"end_date": "bad"}, headers=analyst_headers)
        assert resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY

    @pytest.mark.asyncio
    async def test_list_batches_valid_date_range(self, client, analyst_headers):
        resp = await client.get(
            BATCHES_URL,
            params={"start_date": "2024-01-01T00:00:00+00:00", "end_date": "2024-06-01T00:00:00+00:00"},
            headers=analyst_headers,
        )
        assert resp.status_code == status.HTTP_200_OK

    @pytest.mark.asyncio
    async def test_list_batches_requires_auth(self, client):
        resp = await client.get(BATCHES_URL)
        assert resp.status_code == status.HTTP_401_UNAUTHORIZED

    @pytest.mark.asyncio
    async def test_list_batches_reader_allowed(self, client, reader_headers):
        resp = await client.get(BATCHES_URL, headers=reader_headers)
        assert resp.status_code == status.HTTP_200_OK

    @pytest.mark.asyncio
    async def test_list_batches_schema_conformance(self, client, analyst_headers):
        """Every item in data should conform to BatchSummary schema."""
        resp = await client.get(BATCHES_URL, headers=analyst_headers)
        body = resp.json()
        for item in body["data"]:
            BatchSummary.model_validate(item)


# =========================================================================
# 2. Get Batch Details
# =========================================================================


@pytest.mark.integration
class TestGetBatchDetails:
    @pytest.mark.asyncio
    async def test_get_batch_detail_success(self, client, analyst_headers):
        resp = await client.get(_detail_url("INTG-001"), headers=analyst_headers)
        assert resp.status_code == status.HTTP_200_OK
        body = resp.json()
        assert body["success"] is True
        data = body["data"]
        assert data["batch_id"] == "INTG-001"

    @pytest.mark.asyncio
    async def test_batch_detail_includes_parameter_summary(self, client, analyst_headers):
        resp = await client.get(_detail_url("INTG-001"), headers=analyst_headers)
        data = resp.json()["data"]
        assert "parameter_summary" in data
        ps = data["parameter_summary"]
        # Should have pH, DO, temperature from seeded data
        for param in ["pH", "DO", "temperature"]:
            assert param in ps
            stats = ps[param]
            ParameterStats.model_validate(stats)
            assert stats["count"] > 0
            assert stats["min"] <= stats["mean"] <= stats["max"]

    @pytest.mark.asyncio
    async def test_batch_detail_schema_conformance(self, client, analyst_headers):
        resp = await client.get(_detail_url("INTG-001"), headers=analyst_headers)
        data = resp.json()["data"]
        BatchDetailResponse.model_validate(data)

    @pytest.mark.asyncio
    async def test_batch_detail_not_found(self, client, analyst_headers):
        resp = await client.get(_detail_url("NONEXISTENT"), headers=analyst_headers)
        assert resp.status_code == status.HTTP_404_NOT_FOUND
        body = resp.json()
        assert body["success"] is False
        assert body["error_type"] == "BatchNotFoundError"

    @pytest.mark.asyncio
    async def test_batch_detail_requires_auth(self, client):
        resp = await client.get(_detail_url("INTG-001"))
        assert resp.status_code == status.HTTP_401_UNAUTHORIZED

    @pytest.mark.asyncio
    async def test_batch_detail_reader_allowed(self, client, reader_headers):
        resp = await client.get(_detail_url("INTG-001"), headers=reader_headers)
        assert resp.status_code == status.HTTP_200_OK


# =========================================================================
# 3. Compare Batch
# =========================================================================


@pytest.mark.integration
class TestCompareBatch:
    @pytest.mark.asyncio
    async def test_compare_with_explicit_references(self, client, analyst_headers):
        """Comparison with explicit reference_batches returns expected structure."""
        with patch("src.api.v1.bioprocess.BatchAnalyzer") as cls:
            analyzer = AsyncMock()
            mock_result = MagicMock()
            mock_result.aligned_data.to_dict.return_value = {"columns": ["pH"], "data": [[7.0]]}
            mock_result.deviation_scores = {"pH": 2.5}
            mock_result.alignment_method = "interpolation"
            analyzer.compare_batches.return_value = mock_result
            analyzer.identify_golden_batch = AsyncMock()
            cls.return_value = analyzer

            resp = await client.get(
                _comparison_url("INTG-001"),
                params={"reference_batches": ["INTG-002"]},
                headers=analyst_headers,
            )

        assert resp.status_code == status.HTTP_200_OK
        body = resp.json()
        assert body["success"] is True
        data = body["data"]
        BatchComparisonResponse.model_validate(data)
        assert data["batch_id"] == "INTG-001"
        assert "INTG-002" in data["reference_batches"]
        assert "aligned_timeseries" in data
        assert "deviation_scores" in data
        assert "alignment_method" in data

    @pytest.mark.asyncio
    async def test_compare_auto_golden_batch(self, client, analyst_headers):
        """When no reference_batches provided, auto-selects golden batch."""
        with patch("src.api.v1.bioprocess.BatchAnalyzer") as cls:
            analyzer = AsyncMock()
            golden = MagicMock()
            golden.golden_batch_id = "INTG-002"
            analyzer.identify_golden_batch.return_value = golden

            mock_result = MagicMock()
            mock_result.aligned_data.to_dict.return_value = {"columns": ["pH"], "data": [[7.0]]}
            mock_result.deviation_scores = {"pH": 1.0}
            mock_result.alignment_method = "interpolation"
            analyzer.compare_batches.return_value = mock_result
            cls.return_value = analyzer

            resp = await client.get(_comparison_url("INTG-001"), headers=analyst_headers)

        assert resp.status_code == status.HTTP_200_OK
        data = resp.json()["data"]
        assert data["reference_batches"] == ["INTG-002"]

    @pytest.mark.asyncio
    async def test_compare_batch_not_found(self, client, analyst_headers):
        resp = await client.get(_comparison_url("NONEXISTENT"), headers=analyst_headers)
        assert resp.status_code == status.HTTP_404_NOT_FOUND

    @pytest.mark.asyncio
    async def test_compare_requires_auth(self, client):
        resp = await client.get(_comparison_url("INTG-001"))
        assert resp.status_code == status.HTTP_401_UNAUTHORIZED

    @pytest.mark.asyncio
    async def test_compare_reader_allowed(self, client, reader_headers):
        """Reader role should be able to access comparison endpoint."""
        with patch("src.api.v1.bioprocess.BatchAnalyzer") as cls:
            analyzer = AsyncMock()
            mock_result = MagicMock()
            mock_result.aligned_data.to_dict.return_value = {}
            mock_result.deviation_scores = {}
            mock_result.alignment_method = "interpolation"
            analyzer.compare_batches.return_value = mock_result
            analyzer.identify_golden_batch = AsyncMock(
                return_value=MagicMock(golden_batch_id="INTG-002")
            )
            cls.return_value = analyzer

            resp = await client.get(_comparison_url("INTG-001"), headers=reader_headers)

        assert resp.status_code == status.HTTP_200_OK
