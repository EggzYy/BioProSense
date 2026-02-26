"""Data ingestion layer — OPC-UA, Kafka, and LIMS integration."""

from src.modules.bioprocess.ingestion.kafka_consumer import SensorDataConsumer
from src.modules.bioprocess.ingestion.kafka_producer import SensorDataProducer
from src.modules.bioprocess.ingestion.lims_client import LIMSClient
from src.modules.bioprocess.ingestion.opcua_client import OPCUAClient

__all__ = [
    "LIMSClient",
    "OPCUAClient",
    "SensorDataConsumer",
    "SensorDataProducer",
]
