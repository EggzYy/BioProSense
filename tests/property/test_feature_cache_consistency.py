"""Property 3: Feature Cache Consistency.

For any batch_id and up_to_day, calling engineer_features twice within TTL
returns identical values and the second call is served from cache.

Validates: Requirements 1.4, 1.5, 1.8
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest
from hypothesis import given, settings, HealthCheck
from hypothesis import strategies as st

from tests.property.conftest import (
    DEFAULT_PARAMETERS,
    _make_batch,
    _make_process_rows,
    build_mock_session,
)
from src.modules.bioprocess.models.feature_engineering import FeatureEngineer


@pytest.mark.asyncio
@settings(max_examples=10, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(up_to_day=st.integers(min_value=1, max_value=14))
async def test_second_call_returns_identical_cached_result(up_to_day: int):
    params = DEFAULT_PARAMETERS
    batch = _make_batch()
    rows = _make_process_rows(batch, up_to_day, params)

    # --- Build a fake Redis that stores/returns data ---
    store: dict[str, bytes] = {}

    cache = AsyncMock()

    async def _get(key):
        return store.get(key)

    async def _set(key, value, ex=None):
        store[key] = value

    cache.get = AsyncMock(side_effect=_get)
    cache.set = AsyncMock(side_effect=_set)

    # First call: DB is queried
    session1 = build_mock_session(batch, rows, params)
    fe = FeatureEngineer(db_session=session1, cache=cache)
    fv1 = await fe.engineer_features("ABC-1234-001", up_to_day, params)

    # Second call: should come from cache (new session never queried)
    session2 = AsyncMock()
    session2.execute = AsyncMock(side_effect=AssertionError("DB should not be called"))
    fe2 = FeatureEngineer(db_session=session2, cache=cache)
    fv2 = await fe2.engineer_features("ABC-1234-001", up_to_day, params)

    # Values must be identical
    assert fv1.features == fv2.features
    assert fv1.feature_names == fv2.feature_names
    assert fv1.batch_id == fv2.batch_id
    assert fv1.prediction_day == fv2.prediction_day
