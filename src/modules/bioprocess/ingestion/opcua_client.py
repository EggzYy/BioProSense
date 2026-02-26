"""OPC-UA client for DCS/SCADA integration (DeltaV / Emerson).

Subscribes to bioreactor sensor nodes at 1 Hz and forwards readings
to a callback (typically the Kafka producer).

Auto-reconnects with exponential backoff on disconnect.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from dataclasses import dataclass, field

from asyncua import Client, ua
from asyncua.common.subscription import DataChangeNotif

from src.core.config import get_settings
from src.schemas.bioprocess import SensorReading, DataSource

logger = logging.getLogger(__name__)


@dataclass
class NodeConfig:
    """Maps an OPC-UA node ID to a bioprocess parameter."""

    node_id: str
    parameter_name: str
    unit: str


DEFAULT_NODES: list[NodeConfig] = [
    NodeConfig(node_id="ns=2;s=Bioreactor.pH", parameter_name="pH", unit="pH"),
    NodeConfig(node_id="ns=2;s=Bioreactor.DO", parameter_name="DO", unit="%"),
    NodeConfig(node_id="ns=2;s=Bioreactor.Temperature", parameter_name="temperature", unit="°C"),
    NodeConfig(node_id="ns=2;s=Bioreactor.Glucose", parameter_name="glucose", unit="g/L"),
    NodeConfig(node_id="ns=2;s=Bioreactor.Lactate", parameter_name="lactate", unit="g/L"),
    NodeConfig(node_id="ns=2;s=Bioreactor.VCD", parameter_name="VCD", unit="1e6 cells/mL"),
    NodeConfig(node_id="ns=2;s=Bioreactor.Titer", parameter_name="titer", unit="g/L"),
]

ReadingCallback = Callable[[SensorReading], Awaitable[None]]


class SubscriptionHandler:
    """Handles OPC-UA data-change notifications."""

    def __init__(
        self,
        node_map: dict[str, NodeConfig],
        batch_id: str,
        callback: ReadingCallback,
    ) -> None:
        self._node_map = node_map
        self._batch_id = batch_id
        self._callback = callback

    def datachange_notification(self, node: ua.NodeId, val: object, data: DataChangeNotif) -> None:
        node_id_str = node.to_string()
        config = self._node_map.get(node_id_str)
        if config is None:
            logger.warning("Received data for unknown node: %s", node_id_str)
            return

        try:
            reading = SensorReading(
                timestamp=datetime.now(timezone.utc),
                batch_id=self._batch_id,
                parameter_name=config.parameter_name,
                parameter_value=float(val),
                unit=config.unit,
                data_source=DataSource.OPCUA,
            )
            asyncio.get_event_loop().create_task(self._callback(reading))
        except Exception:
            logger.exception("Failed to process OPC-UA reading for node %s", node_id_str)


@dataclass
class OPCUAClient:
    """Async OPC-UA client with auto-reconnect and exponential backoff.

    Usage::

        client = OPCUAClient(batch_id="BATCH-001", on_reading=my_callback)
        await client.start()   # blocks while connected; reconnects on failure
        await client.stop()
    """

    batch_id: str
    on_reading: ReadingCallback
    endpoint: str = field(default_factory=lambda: get_settings().opcua_endpoint)
    nodes: list[NodeConfig] = field(default_factory=lambda: list(DEFAULT_NODES))
    max_reconnect_delay: int = field(default_factory=lambda: get_settings().opcua_reconnect_max_delay)
    subscription_interval_ms: int = field(default_factory=lambda: get_settings().opcua_subscription_interval_ms)

    _running: bool = field(default=False, init=False, repr=False)
    _client: Client | None = field(default=None, init=False, repr=False)

    async def start(self) -> None:
        """Connect and subscribe. Reconnects with exponential backoff on failure."""
        self._running = True
        backoff = 1.0

        while self._running:
            try:
                await self._connect_and_subscribe()
                backoff = 1.0
                while self._running:
                    await asyncio.sleep(1)
            except asyncio.CancelledError:
                break
            except Exception:
                logger.exception("OPC-UA connection lost, reconnecting in %.1fs", backoff)
                await self._disconnect()
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, self.max_reconnect_delay)

        await self._disconnect()

    async def stop(self) -> None:
        """Signal the client to stop and disconnect."""
        self._running = False
        await self._disconnect()

    async def _connect_and_subscribe(self) -> None:
        self._client = Client(url=self.endpoint)
        await self._client.connect()
        logger.info("Connected to OPC-UA server at %s", self.endpoint)

        node_map: dict[str, NodeConfig] = {n.node_id: n for n in self.nodes}
        handler = SubscriptionHandler(
            node_map=node_map,
            batch_id=self.batch_id,
            callback=self.on_reading,
        )

        subscription = await self._client.create_subscription(
            period=self.subscription_interval_ms,
            handler=handler,
        )

        for node_cfg in self.nodes:
            node = self._client.get_node(node_cfg.node_id)
            await subscription.subscribe_data_change(node)
            logger.info("Subscribed to %s (%s)", node_cfg.parameter_name, node_cfg.node_id)

    async def _disconnect(self) -> None:
        if self._client is not None:
            try:
                await self._client.disconnect()
            except Exception:
                logger.debug("Error during OPC-UA disconnect", exc_info=True)
            finally:
                self._client = None
