"""Unit tests for the LIMS integration client."""

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from src.modules.bioprocess.ingestion.lims_client import LIMSClient
from src.schemas.bioprocess import LIMS_PARAMETER_MAP, DataSource, LIMSResult


def _sample_lims_api_response() -> list[dict]:
    return [
        {
            "sample_id": "S-001",
            "batch_id": "BATCH-001",
            "result_type": "hplc",
            "result_code": "SEC_MONOMER",
            "parameter_name": "SEC Monomer",
            "value": 3.45,
            "unit": "g/L",
            "analysis_timestamp": "2024-06-01T10:00:00+00:00",
            "instrument_id": "HPLC-01",
        },
        {
            "sample_id": "S-002",
            "batch_id": "BATCH-001",
            "result_type": "flow_cytometry",
            "result_code": "VCD_FLOW",
            "parameter_name": "Viable Cell Density",
            "value": 25.5,
            "unit": "1e6 cells/mL",
            "analysis_timestamp": "2024-06-01T11:00:00+00:00",
            "instrument_id": "FC-01",
        },
    ]


class TestLIMSParameterMapping:
    def test_sec_monomer_maps_to_titer(self) -> None:
        assert LIMS_PARAMETER_MAP["SEC_MONOMER"] == "titer"

    def test_vcd_flow_maps_to_vcd(self) -> None:
        assert LIMS_PARAMETER_MAP["VCD_FLOW"] == "VCD"

    def test_hcp_elisa_maps_to_hcp(self) -> None:
        assert LIMS_PARAMETER_MAP["HCP_ELISA"] == "HCP"


class TestLIMSClientFetch:
    @pytest.mark.asyncio
    async def test_fetch_results_parses_response(self) -> None:
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = _sample_lims_api_response()
        mock_response.raise_for_status = MagicMock()

        with patch("src.modules.bioprocess.ingestion.lims_client.httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.get = AsyncMock(return_value=mock_response)
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=False)
            mock_client_cls.return_value = mock_client

            client = LIMSClient(base_url="http://fake-lims/api", api_key="test-key")
            results = await client.fetch_results(batch_id="BATCH-001")

        assert len(results) == 2
        assert results[0].parameter_name == "titer"
        assert results[0].parameter_value == 3.45
        assert results[1].parameter_name == "VCD"

    @pytest.mark.asyncio
    async def test_fetch_retries_on_5xx(self) -> None:
        error_response = MagicMock()
        error_response.status_code = 503
        error_response.request = MagicMock()

        ok_response = MagicMock()
        ok_response.status_code = 200
        ok_response.json.return_value = []
        ok_response.raise_for_status = MagicMock()

        call_count = 0

        async def mock_get(*args, **kwargs):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                return error_response
            return ok_response

        with patch("src.modules.bioprocess.ingestion.lims_client.httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.get = mock_get
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=False)
            mock_client_cls.return_value = mock_client

            client = LIMSClient(base_url="http://fake-lims/api", api_key="")
            results = await client.fetch_results(batch_id="BATCH-001")

        assert call_count == 2
        assert results == []


class TestLIMSClientConversion:
    def test_to_sensor_readings_converts_correctly(self) -> None:
        lims_results = [
            LIMSResult(
                sample_id="S-001",
                batch_id="BATCH-001",
                result_type="hplc",
                parameter_name="titer",
                parameter_value=3.45,
                unit="g/L",
                analysis_timestamp=datetime(2024, 6, 1, 10, 0, 0, tzinfo=timezone.utc),
            ),
        ]

        readings = LIMSClient.to_sensor_readings(lims_results)
        assert len(readings) == 1
        assert readings[0].data_source == DataSource.LIMS
        assert readings[0].batch_id == "BATCH-001"
        assert readings[0].parameter_name == "titer"
        assert readings[0].parameter_value == 3.45
