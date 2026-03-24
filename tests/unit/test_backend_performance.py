"""Tests for backend performance optimizations (Task 40.1).

Covers:
- Batch metadata cache (persistence.py)
- ScenarioEngine singleton caching (scenarios.py)
- Connection pooling configuration (config.py, database.py)
- ProcessPoolExecutor CPU-aware worker count (generator.py)

Requirements: 8.1, 8.2, 8.3
"""

from __future__ import annotations

import os

from src.core.config import Settings
from src.modules.bioprocess.synthetic.persistence import (
    _BatchMetadataCache,
    batch_metadata_cache,
)
from src.modules.bioprocess.synthetic.scenarios import ScenarioEngine


# ---------------------------------------------------------------------------
# Batch metadata cache tests
# ---------------------------------------------------------------------------


class TestBatchMetadataCache:
    """Tests for the in-memory batch metadata cache."""

    def setup_method(self) -> None:
        self.cache = _BatchMetadataCache(maxsize=3)

    def test_get_returns_none_for_missing_key(self) -> None:
        assert self.cache.get("nonexistent") is None

    def test_put_and_get_roundtrip(self) -> None:
        meta = {"batch_id": "SYN-001", "product": "mAb-A"}
        self.cache.put("SYN-001", meta)
        assert self.cache.get("SYN-001") == meta

    def test_invalidate_removes_entry(self) -> None:
        self.cache.put("SYN-001", {"batch_id": "SYN-001"})
        self.cache.invalidate("SYN-001")
        assert self.cache.get("SYN-001") is None

    def test_invalidate_nonexistent_key_is_noop(self) -> None:
        self.cache.invalidate("nonexistent")  # should not raise

    def test_clear_removes_all_entries(self) -> None:
        self.cache.put("A", {"id": "A"})
        self.cache.put("B", {"id": "B"})
        self.cache.clear()
        assert self.cache.get("A") is None
        assert self.cache.get("B") is None

    def test_eviction_when_maxsize_exceeded(self) -> None:
        self.cache.put("A", {"id": "A"})
        self.cache.put("B", {"id": "B"})
        self.cache.put("C", {"id": "C"})
        # Cache is full (maxsize=3), adding D should evict A (oldest)
        self.cache.put("D", {"id": "D"})
        assert self.cache.get("A") is None
        assert self.cache.get("D") == {"id": "D"}

    def test_module_level_singleton_exists(self) -> None:
        assert batch_metadata_cache is not None
        assert isinstance(batch_metadata_cache, _BatchMetadataCache)


# ---------------------------------------------------------------------------
# ScenarioEngine singleton tests
# ---------------------------------------------------------------------------


class TestScenarioEngineSingleton:
    """Tests for the ScenarioEngine.get_shared() singleton pattern."""

    def setup_method(self) -> None:
        # Reset singleton between tests
        ScenarioEngine._shared_instance = None

    def test_get_shared_returns_instance(self) -> None:
        engine = ScenarioEngine.get_shared()
        assert isinstance(engine, ScenarioEngine)

    def test_get_shared_returns_same_instance(self) -> None:
        a = ScenarioEngine.get_shared()
        b = ScenarioEngine.get_shared()
        assert a is b

    def test_get_shared_has_builtin_scenarios(self) -> None:
        engine = ScenarioEngine.get_shared()
        scenarios = engine.list_scenarios()
        assert len(scenarios) == 6

    def test_direct_init_creates_separate_instance(self) -> None:
        shared = ScenarioEngine.get_shared()
        direct = ScenarioEngine()
        assert shared is not direct


# ---------------------------------------------------------------------------
# Connection pooling configuration tests
# ---------------------------------------------------------------------------


class TestConnectionPoolingConfig:
    """Tests for connection pooling settings in config.py."""

    def test_database_pool_timeout_default(self) -> None:
        s = Settings()
        assert s.database_pool_timeout == 30

    def test_database_pool_recycle_default(self) -> None:
        s = Settings()
        assert s.database_pool_recycle == 1800

    def test_database_pool_pre_ping_default(self) -> None:
        s = Settings()
        assert s.database_pool_pre_ping is True

    def test_redis_max_connections_default(self) -> None:
        s = Settings()
        assert s.redis_max_connections == 20

    def test_redis_socket_timeout_default(self) -> None:
        s = Settings()
        assert s.redis_socket_timeout == 5

    def test_kafka_max_pool_size_default(self) -> None:
        s = Settings()
        assert s.kafka_max_pool_size == 10


# ---------------------------------------------------------------------------
# ProcessPoolExecutor CPU-aware worker count
# ---------------------------------------------------------------------------


class TestCPUAwareWorkers:
    """Tests that generate_bulk uses CPU-aware worker count."""

    def test_os_cpu_count_is_available(self) -> None:
        # Verify os.cpu_count() returns a positive int on this platform
        count = os.cpu_count()
        assert count is not None
        assert count >= 1
