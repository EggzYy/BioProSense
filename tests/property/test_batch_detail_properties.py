"""Property-based tests for GET /api/v1/bioprocess/batches/{batch_id} endpoint.

**Property 4: Batch detail parameter statistics completeness** — each parameter has
    min, max, mean, std, count, unit consistent with underlying data.
**Property 5: Non-existent batch returns 404** — any non-existent batch_id returns 404
    with BatchNotFoundError.

**Validates: Requirements 2.1, 2.2, 2.3**
"""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from hypothesis import given, settings, strategies as st

from src.core.auth import create_access_token
from src.core.database import get_db
from src.main import app

# ---------------------------------------------------------------------------
# Constants & helpers
# ---------------------------------------------------------------------------

API_URL = "/api/v1/bioprocess/batches"

BIOPROCESS_PARAMS = ["pH", "DO", "temperature", "glucose", "lactate", "VCD"]
UNITS = ["pH", "%", "°C", "g/L", "mmol/L", "cells/mL", None]


def _auth_headers() -> dict[str, str]:
    token = create_access_token(data={"sub": "test-analyst", "roles": ["reader", "analyst"]})
    return {"Authorization": f"Bearer {token}"}


def _make_batch_obj(batch_id: str = "BATCH-001") -> SimpleNamespace:
    return SimpleNamespace(
        batch_id=batch_id,
        product="mAb-A",
        facility="Site-Alpha",
        start_date=datetime(2024, 1, 1, tzinfo=timezone.utc),
        end_date=datetime(2024, 1, 15, tzinfo=timezone.utc),
        bioreactor_id="BR-2000L-01",
        scale_liters=2000.0,
        final_titer_g_l=3.5,
        final_viability_pct=85.0,
        quality_status="released",
        created_at=datetime(2024, 1, 1, tzinfo=timezone.utc),
    )


def _make_stats_row(
    param_name: str,
    min_v: float,
    max_v: float,
    mean_v: float,
    std_v: float | None,
    count_v: int,
    unit: str | None,
) -> SimpleNamespace:
    return SimpleNamespace(
        parameter_name=param_name,
        min=min_v,
        max=max_v,
        mean=mean_v,
        std=std_v,
        count=count_v,
        unit=unit,
    )


def _build_mock_db(batch_obj, stats_rows: list):
    """Build a mock async session for get_batch_details."""
    session = AsyncMock()
    session.get = AsyncMock(return_value=batch_obj)
    stats_result = MagicMock()
    stats_result.all.return_value = stats_rows
    session.execute = AsyncMock(return_value=stats_result)
    session.commit = AsyncMock()
    session.close = AsyncMock()
    return session


def _override_db(session):
    async def _get_db_override():
        yield session
    return _get_db_override


# ---------------------------------------------------------------------------
# Hypothesis strategies
# ---------------------------------------------------------------------------

# Strategy for a single parameter stats row with consistent constraints
_param_stats_st = st.tuples(
    st.sampled_from(BIOPROCESS_PARAMS),
    # Generate min and max, then derive mean between them
    st.floats(min_value=0.0, max_value=1000.0, allow_nan=False, allow_infinity=False),
    st.floats(min_value=0.0, max_value=1000.0, allow_nan=False, allow_infinity=False),
    # std: None (single data point) or a non-negative float
    st.one_of(
        st.none(),
        st.floats(min_value=0.0, max_value=100.0, allow_nan=False, allow_infinity=False),
    ),
    st.integers(min_value=1, max_value=10000),
    st.sampled_from(UNITS),
).map(lambda t: {
    "param_name": t[0],
    "min_v": min(t[1], t[2]),
    "max_v": max(t[1], t[2]),
    "mean_v": (min(t[1], t[2]) + max(t[1], t[2])) / 2.0,
    "std_v": t[3],
    "count_v": t[4],
    "unit": t[5],
})

# Strategy for 1-5 parameters with unique names
_param_list_st = st.lists(
    _param_stats_st,
    min_size=1,
    max_size=5,
    unique_by=lambda d: d["param_name"],
)

# Strategy for batch_id strings (non-empty, printable ASCII, no slashes)
_batch_id_st = st.text(
    alphabet=st.characters(whitelist_categories=("L", "N"), whitelist_characters="-_"),
    min_size=1,
    max_size=30,
)


# ---------------------------------------------------------------------------
# Property 4: Batch detail parameter statistics completeness
# ---------------------------------------------------------------------------

@pytest.mark.property
class TestBatchDetailParameterStatsCompleteness:
    """Property 4 — each parameter has min, max, mean, std, count, unit
    consistent with underlying data.

    **Validates: Requirements 2.1, 2.2**
    """

    @settings(max_examples=50, deadline=None)
    @given(params=_param_list_st)
    def test_all_parameters_present_with_required_fields(self, params: list[dict]):
        """Every parameter in the mock data appears in the response with all stat fields."""
        from fastapi.testclient import TestClient

        batch = _make_batch_obj("BATCH-PROP4")
        stats_rows = [
            _make_stats_row(
                p["param_name"], p["min_v"], p["max_v"], p["mean_v"],
                p["std_v"], p["count_v"], p["unit"],
            )
            for p in params
        ]

        mock_session = _build_mock_db(batch, stats_rows)
        app.dependency_overrides[get_db] = _override_db(mock_session)
        try:
            client = TestClient(app)
            resp = client.get(f"{API_URL}/BATCH-PROP4", headers=_auth_headers())

            assert resp.status_code == 200
            body = resp.json()
            assert body["success"] is True

            ps = body["data"]["parameter_summary"]

            # Every generated parameter must appear in the response
            assert len(ps) == len(params), (
                f"Expected {len(params)} parameters, got {len(ps)}"
            )

            for p in params:
                name = p["param_name"]
                assert name in ps, f"Parameter '{name}' missing from response"

                entry = ps[name]

                # All required fields present
                for field in ("min", "max", "mean", "std", "count", "unit"):
                    assert field in entry, f"Field '{field}' missing for parameter '{name}'"

                # min <= mean <= max
                assert entry["min"] <= entry["mean"], (
                    f"{name}: min ({entry['min']}) > mean ({entry['mean']})"
                )
                assert entry["mean"] <= entry["max"], (
                    f"{name}: mean ({entry['mean']}) > max ({entry['max']})"
                )

                # count >= 1
                assert entry["count"] >= 1, (
                    f"{name}: count ({entry['count']}) < 1"
                )

                # std >= 0
                assert entry["std"] >= 0.0, (
                    f"{name}: std ({entry['std']}) < 0"
                )

                # unit matches
                assert entry["unit"] == p["unit"], (
                    f"{name}: unit '{entry['unit']}' != expected '{p['unit']}'"
                )
        finally:
            app.dependency_overrides.pop(get_db, None)

    @settings(max_examples=50, deadline=None)
    @given(
        count=st.integers(min_value=1, max_value=5000),
        unit=st.sampled_from(UNITS),
    )
    def test_std_none_becomes_zero(self, count: int, unit: str | None):
        """When std is None in the DB result (single data point), the response std is 0.0."""
        from fastapi.testclient import TestClient

        batch = _make_batch_obj("BATCH-STD0")
        stats_rows = [
            _make_stats_row("pH", 7.0, 7.0, 7.0, None, count, unit),
        ]

        mock_session = _build_mock_db(batch, stats_rows)
        app.dependency_overrides[get_db] = _override_db(mock_session)
        try:
            client = TestClient(app)
            resp = client.get(f"{API_URL}/BATCH-STD0", headers=_auth_headers())

            assert resp.status_code == 200
            ps = resp.json()["data"]["parameter_summary"]
            assert ps["pH"]["std"] == 0.0, (
                f"Expected std=0.0 when DB returns None, got {ps['pH']['std']}"
            )
        finally:
            app.dependency_overrides.pop(get_db, None)


# ---------------------------------------------------------------------------
# Property 5: Non-existent batch returns 404
# ---------------------------------------------------------------------------

@pytest.mark.property
class TestNonExistentBatchReturns404:
    """Property 5 — any non-existent batch_id returns 404 with BatchNotFoundError.

    **Validates: Requirement 2.3**
    """

    @settings(max_examples=50, deadline=None)
    @given(batch_id=_batch_id_st)
    def test_missing_batch_returns_404_with_error_type(self, batch_id: str):
        """A GET for any non-existent batch_id returns 404 with error_type BatchNotFoundError."""
        from fastapi.testclient import TestClient

        # Mock db.get() returning None → batch not found
        mock_session = _build_mock_db(None, [])
        app.dependency_overrides[get_db] = _override_db(mock_session)
        try:
            client = TestClient(app)
            resp = client.get(f"{API_URL}/{batch_id}", headers=_auth_headers())

            assert resp.status_code == 404, (
                f"Expected 404 for batch_id='{batch_id}', got {resp.status_code}"
            )

            body = resp.json()
            assert body["success"] is False
            assert body.get("error_type") == "BatchNotFoundError", (
                f"Expected error_type='BatchNotFoundError', got '{body.get('error_type')}'"
            )
        finally:
            app.dependency_overrides.pop(get_db, None)
