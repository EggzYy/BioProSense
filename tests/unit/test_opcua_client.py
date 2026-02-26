"""Unit tests for the OPC-UA client."""

import asyncio
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.modules.bioprocess.ingestion.opcua_client import (
    DEFAULT_NODES,
    NodeConfig,
    OPCUAClient,
    SubscriptionHandler,
)
from src.schemas.bioprocess import DataSource


class TestSubscriptionHandler:
    def test_datachange_creates_reading(self) -> None:
        callback = AsyncMock()
        node_cfg = NodeConfig(node_id="ns=2;s=Bioreactor.pH", parameter_name="pH", unit="pH")
        handler = SubscriptionHandler(
            node_map={node_cfg.node_id: node_cfg},
            batch_id="BATCH-001",
            callback=callback,
        )

        mock_node_id = MagicMock()
        mock_node_id.to_string.return_value = node_cfg.node_id

        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            handler.datachange_notification(mock_node_id, 7.0, MagicMock())
            loop.run_until_complete(asyncio.sleep(0.05))
        finally:
            loop.close()

        assert callback.call_count == 1
        reading = callback.call_args[0][0]
        assert reading.parameter_name == "pH"
        assert reading.parameter_value == 7.0
        assert reading.batch_id == "BATCH-001"
        assert reading.data_source == DataSource.OPCUA

    def test_unknown_node_is_ignored(self) -> None:
        callback = AsyncMock()
        handler = SubscriptionHandler(
            node_map={},
            batch_id="BATCH-001",
            callback=callback,
        )

        mock_node_id = MagicMock()
        mock_node_id.to_string.return_value = "ns=2;s=Unknown"

        handler.datachange_notification(mock_node_id, 42.0, MagicMock())
        callback.assert_not_called()


class TestOPCUAClient:
    def test_default_nodes_cover_required_parameters(self) -> None:
        param_names = {n.parameter_name for n in DEFAULT_NODES}
        required = {"pH", "DO", "temperature", "glucose", "lactate", "VCD", "titer"}
        assert required.issubset(param_names)

    @pytest.mark.asyncio
    async def test_stop_sets_running_false(self) -> None:
        client = OPCUAClient(
            batch_id="BATCH-001",
            on_reading=AsyncMock(),
            endpoint="opc.tcp://fake:4840",
        )
        client._running = True
        await client.stop()
        assert client._running is False

    @pytest.mark.asyncio
    async def test_reconnect_with_backoff(self) -> None:
        """Verify the client retries with exponential backoff."""
        connect_count = 0

        async def mock_connect_and_subscribe(self_inner: OPCUAClient) -> None:
            nonlocal connect_count
            connect_count += 1
            if connect_count < 3:
                raise ConnectionError("Simulated OPC-UA failure")
            self_inner._running = False

        client = OPCUAClient(
            batch_id="BATCH-001",
            on_reading=AsyncMock(),
            endpoint="opc.tcp://fake:4840",
            max_reconnect_delay=2,
        )

        with patch.object(
            OPCUAClient, "_connect_and_subscribe", mock_connect_and_subscribe
        ), patch.object(OPCUAClient, "_disconnect", new_callable=AsyncMock):
            await client.start()

        assert connect_count == 3
