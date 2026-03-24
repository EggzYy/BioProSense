"""Shared fixtures for predictive-model property tests."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.modules.bioprocess.models.feature_engineering import FeatureEngineer


BATCH_ID_RE = re.compile(r"^[A-Z][A-Z0-9_-]{2,}(-[A-Za-z0-9_]+)+$")

# Default 8 critical parameters used by FeatureEngineer
DEFAULT_PARAMETERS = [
    "pH", "DO", "temperature", "glucose", "lactate", "VCD", "titer", "viability",
]


def _make_batch(batch_id: str = "ABC-1234-001"):
    """Create a lightweight batch-like object (avoids SQLAlchemy instrumentation)."""
    from types import SimpleNamespace
    return SimpleNamespace(
        batch_id=batch_id,
        start_date=datetime(2024, 1, 1, tzinfo=timezone.utc),
        end_date=datetime(2024, 1, 15, tzinfo=timezone.utc),
        product="mAb-A",
        facility="Site-Alpha",
        bioreactor_id="BR-2000L-01",
        scale_liters=2000.0,
    )


def _make_process_rows(
    batch,
    up_to_day: int,
    params: list[str],
    points_per_day: int = 24,
) -> dict[str, list]:
    """Generate synthetic process_data rows keyed by parameter name.

    Returns a dict mapping parameter name to a list of (time, value) tuples
    that the mock DB session will return.
    """
    start = batch.start_date
    rows: dict[str, list] = {}
    for param in params:
        param_rows = []
        for day in range(up_to_day):
            for h in range(points_per_day):
                t = start + timedelta(days=day, hours=h)
                # Deterministic but varied value
                val = 5.0 + 0.1 * day + 0.01 * h
                param_rows.append((t, val))
        rows[param] = param_rows
    return rows


def build_mock_session(
    batch,
    process_rows: dict[str, list],
    params: list[str],
):
    """Return an ``AsyncMock`` session whose ``.execute()`` returns the right rows.

    The first call returns the batch; subsequent calls return process_data rows
    for each parameter in order.
    """
    session = AsyncMock()

    # We need to track which call we're on.  The FeatureEngineer issues:
    #   1. One query for the Batch (via _query_batch)
    #   2. One query per parameter (via _query_process_data)
    # Each of those may be retried, but on success the retry wrapper returns
    # the result of the first successful attempt.

    batch_result = MagicMock()
    batch_result.scalars.return_value.first.return_value = batch

    param_results = []
    for param in params:
        r = MagicMock()
        r.all.return_value = process_rows.get(param, [])
        param_results.append(r)

    # side_effect list: batch query first, then one per param
    session.execute = AsyncMock(
        side_effect=[batch_result] + param_results,
    )
    return session


@pytest.fixture()
def default_batch():
    return _make_batch()


@pytest.fixture()
def feature_engineer_factory():
    """Factory that returns ``(FeatureEngineer, batch)`` for a given up_to_day and params."""

    def _create(
        up_to_day: int = 7,
        params: list[str] | None = None,
        batch_id: str = "ABC-1234-001",
        points_per_day: int = 24,
    ):
        params = params or DEFAULT_PARAMETERS
        batch = _make_batch(batch_id)
        rows = _make_process_rows(batch, up_to_day, params, points_per_day)
        session = build_mock_session(batch, rows, params)
        fe = FeatureEngineer(db_session=session, cache=None)
        return fe, batch, params

    return _create
