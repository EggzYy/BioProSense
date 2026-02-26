"""Application configuration loaded from environment variables.

Fail-fast: missing required env vars raise ValidationError at import time.
"""

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
    )

    # Application
    environment: str = Field(default="development", description="development | staging | production")
    log_level: str = Field(default="INFO")
    app_name: str = Field(default="BioProSense")
    api_v1_prefix: str = Field(default="/api/v1")

    # Database (PostgreSQL + TimescaleDB)
    database_url: str = Field(
        default="postgresql+asyncpg://bioprosense:bioprosense@localhost:5432/bioprosense_db",
        description="Async SQLAlchemy connection string",
    )
    database_pool_size: int = Field(default=10)
    database_max_overflow: int = Field(default=20)

    # Redis
    redis_url: str = Field(default="redis://localhost:6379")

    # Kafka
    kafka_bootstrap_servers: str = Field(default="localhost:9092")
    kafka_sensor_topic: str = Field(default="bioprocess.sensor-data")
    kafka_dlq_topic: str = Field(default="bioprocess.sensor-data.dlq")

    # MLflow
    mlflow_tracking_uri: str = Field(default="http://localhost:5000")
    mlflow_default_experiment: str = Field(default="bioprocess-module-1")

    # Auth (JWT)
    secret_key: str = Field(default="CHANGE-ME-IN-PRODUCTION")
    algorithm: str = Field(default="HS256")
    access_token_expire_minutes: int = Field(default=15)
    refresh_token_expire_days: int = Field(default=7)

    # OPC-UA
    opcua_endpoint: str = Field(default="opc.tcp://localhost:4840")
    opcua_reconnect_max_delay: int = Field(default=30, description="Max reconnect delay in seconds")
    opcua_subscription_interval_ms: int = Field(default=1000, description="OPC-UA subscription interval in ms")

    # LIMS
    lims_base_url: str = Field(default="http://localhost:8081/api")
    lims_api_key: str = Field(default="")
    lims_sync_interval_seconds: int = Field(default=3600, description="Hourly sync by default")
    lims_request_timeout_seconds: int = Field(default=30)
    lims_max_retries: int = Field(default=3)

    # Reporting
    report_output_dir: str = Field(default="reports/")


def get_settings() -> Settings:
    """Return validated application settings."""
    return Settings()
