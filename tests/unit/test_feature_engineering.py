"""Unit tests for FeatureEngineer.

Requirements: 1.1, 1.3, 1.4, 1.6, 1.7, 9.2
"""

from __future__ import annotations

import json
import math
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.modules.bioprocess.models.feature_engineering import (
    DatabaseUnavailableError,
    FeatureEngineer,
)
from src.schemas.predictive_models import InsufficientDataError

NOW = datetime(2024, 1, 1, tzinfo=timezone.utc)
BATCH_ID = "ABC-1234-001"
PARAMS = ["pH", "DO"]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_batch():
    """Create a lightweight batch-like object (avoids SQLAlchemy instrumentation)."""
    from types import SimpleNamespace
    return SimpleNamespace(
        batch_id=BATCH_ID,
        start_date=NOW,
        end_date=NOW + timedelta(days=14),
        product="mAb-A",
        facility="Site-Alpha",
        bioreactor_id="BR-2000L-01",
        scale_liters=2000.0,
    )


def _make_rows(batch: Batch, up_to_day: int, params: list[str], pts_per_day: int = 24):
    """Return {param: [(time, value), ...]}."""
    rows: dict[str, list] = {}
    for param in params:
        r = []
        for d in range(up_to_day):
            for h in range(pts_per_day):
                t = batch.start_date + timedelta(days=d, hours=h)
                r.append((t, 5.0 + 0.1 * d + 0.01 * h))
        rows[param] = r
    return rows


def _build_session(batch, rows, params):
    session = AsyncMock()
    batch_result = MagicMock()
    batch_result.scalars.return_value.first.return_value = batch

    param_results = []
    for p in params:
        r = MagicMock()
        r.all.return_value = rows.get(p, [])
        param_results.append(r)

    session.execute = AsyncMock(side_effect=[batch_result] + param_results)
    return session


# ---------------------------------------------------------------------------
# Feature computation with synthetic data (Req 1.1)
# ---------------------------------------------------------------------------

class TestFeatureComputation:
    @pytest.mark.asyncio
    async def test_correct_feature_count(self):
        batch = _make_batch()
        up_to_day = 3
        rows = _make_rows(batch, up_to_day, PARAMS)
        session = _build_session(batch, rows, PARAMS)

        fe = FeatureEngineer(db_session=session, cache=None)
        fv = await fe.engineer_features(BATCH_ID, up_to_day, PARAMS)

        expected = len(PARAMS) * 7 * up_to_day
        assert len(fv.features) == expected

    @pytest.mark.asyncio
    async def test_all_values_finite(self):
        batch = _make_batch()
        up_to_day = 2
        rows = _make_rows(batch, up_to_day, PARAMS)
        session = _build_session(batch, rows, PARAMS)

        fe = FeatureEngineer(db_session=session, cache=None)
        fv = await fe.engineer_features(BATCH_ID, up_to_day, PARAMS)

        for name, val in fv.features.items():
            assert math.isfinite(val), f"{name} = {val}"

    @pytest.mark.asyncio
    async def test_feature_names_pattern(self):
        batch = _make_batch()
        up_to_day = 2
        rows = _make_rows(batch, up_to_day, PARAMS)
        session = _build_session(batch, rows, PARAMS)

        fe = FeatureEngineer(db_session=session, cache=None)
        fv = await fe.engineer_features(BATCH_ID, up_to_day, PARAMS)

        import re
        pat = re.compile(r"^(.+)_(mean|std|slope|auc|cv|range|delta)_day(\d+)$")
        for name in fv.feature_names:
            assert pat.match(name), f"Bad feature name: {name}"


# ---------------------------------------------------------------------------
# Forward-fill for missing data (Req 1.6)
# ---------------------------------------------------------------------------

class TestForwardFill:
    @pytest.mark.asyncio
    async def test_forward_fill_when_day_has_no_data(self):
        """Day 2 has no data points — should forward-fill from day 1."""
        batch = _make_batch()
        up_to_day = 2
        # Only generate data for day 0 (enough points to pass the 10-point check)
        rows: dict[str, list] = {}
        for param in PARAMS:
            r = []
            for h in range(24):
                t = batch.start_date + timedelta(hours=h)
                r.append((t, 7.0))
            rows[param] = r

        session = _build_session(batch, rows, PARAMS)
        fe = FeatureEngineer(db_session=session, cache=None)
        fv = await fe.engineer_features(BATCH_ID, up_to_day, PARAMS)

        # Day 2 features should exist (forward-filled)
        for param in PARAMS:
            assert f"{param}_mean_day2" in fv.features


# ---------------------------------------------------------------------------
# Cache hit / miss (Req 1.4)
# ---------------------------------------------------------------------------

class TestCaching:
    @pytest.mark.asyncio
    async def test_cache_miss_then_hit(self):
        batch = _make_batch()
        up_to_day = 1
        rows = _make_rows(batch, up_to_day, PARAMS)

        store: dict[str, bytes] = {}
        cache = AsyncMock()
        cache.get = AsyncMock(side_effect=lambda k: store.get(k))
        cache.set = AsyncMock(side_effect=lambda k, v, ex=None: store.__setitem__(k, v))

        session = _build_session(batch, rows, PARAMS)
        fe = FeatureEngineer(db_session=session, cache=cache)

        fv1 = await fe.engineer_features(BATCH_ID, up_to_day, PARAMS)
        assert cache.set.called

        # Second call — DB should not be hit
        session2 = AsyncMock()
        session2.execute = AsyncMock(side_effect=AssertionError("DB should not be called"))
        fe2 = FeatureEngineer(db_session=session2, cache=cache)
        fv2 = await fe2.engineer_features(BATCH_ID, up_to_day, PARAMS)

        assert fv1.features == fv2.features

    @pytest.mark.asyncio
    async def test_no_cache_still_works(self):
        batch = _make_batch()
        rows = _make_rows(batch, 1, PARAMS)
        session = _build_session(batch, rows, PARAMS)

        fe = FeatureEngineer(db_session=session, cache=None)
        fv = await fe.engineer_features(BATCH_ID, 1, PARAMS)
        assert len(fv.features) > 0


# ---------------------------------------------------------------------------
# InsufficientDataError (Req 1.7)
# ---------------------------------------------------------------------------

class TestInsufficientData:
    @pytest.mark.asyncio
    async def test_raises_when_fewer_than_10_points(self):
        batch = _make_batch()
        # Only 5 data points per param
        rows = _make_rows(batch, 1, PARAMS, pts_per_day=5)
        session = _build_session(batch, rows, PARAMS)

        fe = FeatureEngineer(db_session=session, cache=None)
        with pytest.raises(InsufficientDataError) as exc_info:
            await fe.engineer_features(BATCH_ID, 1, PARAMS)

        assert exc_info.value.required == 10
        assert exc_info.value.available == 5


# ---------------------------------------------------------------------------
# DB retry with exponential backoff (Req 9.2)
# ---------------------------------------------------------------------------

class TestDBRetry:
    @pytest.mark.asyncio
    async def test_retries_on_transient_failure(self):
        """First two DB calls fail, third succeeds."""
        batch = _make_batch()
        rows = _make_rows(batch, 1, PARAMS)

        batch_result = MagicMock()
        batch_result.scalars.return_value.first.return_value = batch

        param_results = []
        for p in PARAMS:
            r = MagicMock()
            r.all.return_value = rows[p]
            param_results.append(r)

        # Batch query: fail twice then succeed
        session = AsyncMock()
        session.execute = AsyncMock(
            side_effect=[
                ConnectionError("DB down"),
                ConnectionError("DB down"),
                batch_result,
            ] + param_results,
        )

        fe = FeatureEngineer(db_session=session, cache=None)
        # Patch sleep to avoid real delays
        import src.modules.bioprocess.models.feature_engineering as fe_mod
        original_sleep = fe_mod.asyncio.sleep
        fe_mod.asyncio.sleep = AsyncMock()
        try:
            fv = await fe.engineer_features(BATCH_ID, 1, PARAMS)
            assert len(fv.features) > 0
        finally:
            fe_mod.asyncio.sleep = original_sleep

    @pytest.mark.asyncio
    async def test_raises_database_unavailable_after_all_retries(self):
        session = AsyncMock()
        session.execute = AsyncMock(side_effect=ConnectionError("DB down"))

        fe = FeatureEngineer(db_session=session, cache=None)

        import src.modules.bioprocess.models.feature_engineering as fe_mod
        original_sleep = fe_mod.asyncio.sleep
        fe_mod.asyncio.sleep = AsyncMock()
        try:
            with pytest.raises(DatabaseUnavailableError):
                await fe.engineer_features(BATCH_ID, 1, PARAMS)
        finally:
            fe_mod.asyncio.sleep = original_sleep


# ---------------------------------------------------------------------------
# Input validation
# ---------------------------------------------------------------------------

class TestInputValidation:
    @pytest.mark.asyncio
    async def test_invalid_batch_id_rejected(self):
        session = AsyncMock()
        fe = FeatureEngineer(db_session=session, cache=None)
        with pytest.raises(ValueError, match="batch_id"):
            await fe.engineer_features("bad-id", 7)

    @pytest.mark.asyncio
    async def test_invalid_up_to_day_rejected(self):
        session = AsyncMock()
        fe = FeatureEngineer(db_session=session, cache=None)
        with pytest.raises(ValueError, match="up_to_day"):
            await fe.engineer_features("ABC-1234-001", 0)

    @pytest.mark.asyncio
    async def test_up_to_day_15_rejected(self):
        session = AsyncMock()
        fe = FeatureEngineer(db_session=session, cache=None)
        with pytest.raises(ValueError, match="up_to_day"):
            await fe.engineer_features("ABC-1234-001", 15)
