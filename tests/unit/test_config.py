"""Tests for src/core/config.py."""

from src.core.config import Settings, get_settings


def test_default_settings():
    """Settings should load with sensible defaults."""
    s = Settings()
    assert s.environment == "development"
    assert s.app_name == "BioProSense"
    assert s.api_v1_prefix == "/api/v1"
    assert s.database_pool_size == 10
    assert s.kafka_sensor_topic == "bioprocess.sensor-data"
    assert s.mlflow_default_experiment == "bioprocess-module-1"
    assert s.access_token_expire_minutes == 15


def test_get_settings_returns_settings_instance():
    s = get_settings()
    assert isinstance(s, Settings)


def test_settings_env_override(monkeypatch):
    """Environment variables should override defaults."""
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("LOG_LEVEL", "WARNING")
    monkeypatch.setenv("DATABASE_POOL_SIZE", "50")
    s = Settings()
    assert s.environment == "production"
    assert s.log_level == "WARNING"
    assert s.database_pool_size == 50
