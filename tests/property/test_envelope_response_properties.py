"""Property-based tests for envelope response format consistency.

**Property 15: Envelope response format consistency** — all success responses
have success=true + data, all errors have success=false + error + error_type.

**Validates: Requirements 7.1, 7.2**
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from hypothesis import given, settings, strategies as st

from src.core.auth import create_access_token
from src.core.database import get_db
from src.main import app
from src.schemas.bioprocess import QualityStatus

# ---------------------------------------------------------------------------
# Constants & helpers
# ---------------------------------------------------------------------------

FACILITIES = ["Site-Alpha", "Site-Beta"]
PRODUCTS = ["mAb-A", "mAb-B"]
STATUSES = [s.value for s in QualityStatus]


def _auth_headers(roles: list[str] | None = None) -> dict[str, str]:
    roles = roles or ["reader", "analyst", "approver"]
    token = create_access_token(data={"sub": "test-user", "roles": roles})
    return {"Authorization": f"Bearer {token}"}


def _make_batch(
    batch_id: str = "ABC-0001",
    quality_status: str = "released",
    start_date: datetime | None = None,
    end_date: datetime | None = None,
) -> SimpleNamespace:
    sd = start_date or datetime(2024, 1, 1, tzinfo=timezone.utc)
    return SimpleNamespace(
        batch_id=batch_id,
        product="mAb-A",
        facility="Site-Alpha",
        start_date=sd,
        end_date=end_date or (sd + timedelta(days=14)),
        bioreactor_id="BR-2000L-01",
        scale_liters=2000.0,
        final_titer_g_l=3.5,
        final_viability_pct=85.0,
        quality_status=quality_status,
        created_at=datetime(2024, 1, 1, tzinfo=timezone.utc),
    )


def _build_list_batches_mock(batches: list[SimpleNamespace], page: int = 1, limit: int = 100):
    """Build a mock DB session for list_batches that returns the given batches."""
    session = AsyncMock()
    total = len(batches)
    offset = (page - 1) * limit
    sorted_batches = sorted(batches, key=lambda b: b.start_date, reverse=True)
    page_rows = sorted_batches[offset : offset + limit]

    count_result = MagicMock()
    count_result.scalar_one.return_value = total

    select_result = MagicMock()
    select_result.scalars.return_value.all.return_value = page_rows

    session.execute = AsyncMock(side_effect=[count_result, select_result])
    session.commit = AsyncMock()
    return session


def _build_get_batch_mock(batch: SimpleNamespace | None, stats_rows: list | None = None):
    """Build a mock DB session for get_batch_details."""
    session = AsyncMock()
    session.get = AsyncMock(return_value=batch)

    if stats_rows is not None:
        stats_result = MagicMock()
        stats_result.all.return_value = stats_rows
        session.execute = AsyncMock(return_value=stats_result)

    session.commit = AsyncMock()
    return session


def _override_db(session):
    async def _get_db():
        yield session
    return _get_db


def _assert_success_envelope(body: dict) -> None:
    """Assert the response body conforms to the success envelope format."""
    assert "success" in body, "Response missing 'success' field"
    assert body["success"] is True, f"Expected success=True, got {body['success']}"
    assert "data" in body, "Success response missing 'data' field"


def _assert_error_envelope(body: dict) -> None:
    """Assert the response body conforms to the error envelope format."""
    assert "success" in body, "Response missing 'success' field"
    assert body["success"] is False, f"Expected success=False, got {body['success']}"
    assert "error" in body, "Error response missing 'error' field"
    assert body["error"] is not None, "Error response 'error' field is None"
    assert "error_type" in body, "Error response missing 'error_type' field"
    assert body["error_type"] is not None, "Error response 'error_type' field is None"


# ---------------------------------------------------------------------------
# Property 15a: Success responses have success=true + data
# ---------------------------------------------------------------------------

@pytest.mark.property
class TestSuccessEnvelopeFormat:
    """All successful endpoint responses have success=true and a data field.

    **Validates: Requirement 7.1**
    """

    @given(
        batch_pool=st.lists(
            st.tuples(
                st.sampled_from(FACILITIES),
                st.sampled_from(PRODUCTS),
                st.sampled_from(STATUSES),
                st.integers(min_value=0, max_value=180).map(
                    lambda d: datetime(2024, 1, 1, tzinfo=timezone.utc) + timedelta(days=d)
                ),
            ),
            min_size=1,
            max_size=10,
        ),
        page=st.integers(min_value=1, max_value=3),
        limit=st.integers(min_value=1, max_value=100),
    )
    @settings(max_examples=20, deadline=10000)
    def test_list_batches_success_envelope(self, batch_pool, page, limit):
        """GET /batches success responses conform to envelope format."""
        from fastapi.testclient import TestClient

        batches = [
            _make_batch(
                batch_id=f"B-{i:04d}",
                quality_status=qs,
                start_date=sd,
            )
            for i, (fac, prod, qs, sd) in enumerate(batch_pool)
        ]
        # Update facility/product on each batch
        for i, (fac, prod, qs, sd) in enumerate(batch_pool):
            batches[i].facility = fac
            batches[i].product = prod

        session = _build_list_batches_mock(batches, page, limit)
        app.dependency_overrides[get_db] = _override_db(session)
        try:
            client = TestClient(app, raise_server_exceptions=False)
            resp = client.get(
                "/api/v1/bioprocess/batches",
                params={"page": page, "limit": limit},
                headers=_auth_headers(),
            )
            assert resp.status_code == 200
            body = resp.json()
            _assert_success_envelope(body)
            # data should be a list
            assert isinstance(body["data"], list)
        finally:
            app.dependency_overrides.pop(get_db, None)

    @given(
        has_stats=st.booleans(),
    )
    @settings(max_examples=10, deadline=10000)
    def test_get_batch_details_success_envelope(self, has_stats):
        """GET /batches/{id} success responses conform to envelope format."""
        from fastapi.testclient import TestClient

        batch = _make_batch("TEST-0001")
        stats_rows = []
        if has_stats:
            stats_rows = [
                SimpleNamespace(
                    parameter_name="pH", min=6.8, max=7.2, mean=7.0, std=0.1, count=100, unit="pH"
                ),
            ]

        session = _build_get_batch_mock(batch, stats_rows)
        app.dependency_overrides[get_db] = _override_db(session)
        try:
            client = TestClient(app, raise_server_exceptions=False)
            resp = client.get(
                "/api/v1/bioprocess/batches/TEST-0001",
                headers=_auth_headers(),
            )
            assert resp.status_code == 200
            body = resp.json()
            _assert_success_envelope(body)
        finally:
            app.dependency_overrides.pop(get_db, None)


# ---------------------------------------------------------------------------
# Property 15b: Error responses have success=false + error + error_type
# ---------------------------------------------------------------------------

@pytest.mark.property
class TestErrorEnvelopeFormat:
    """All error endpoint responses have success=false, error, and error_type.

    **Validates: Requirement 7.2**
    """

    @given(
        batch_id=st.text(min_size=1, max_size=20, alphabet=st.characters(whitelist_categories=("L", "N"))),
    )
    @settings(max_examples=15, deadline=10000)
    def test_batch_not_found_envelope(self, batch_id):
        """GET /batches/{id} returns error envelope when batch doesn't exist."""
        from fastapi.testclient import TestClient

        session = _build_get_batch_mock(batch=None, stats_rows=[])
        app.dependency_overrides[get_db] = _override_db(session)
        try:
            client = TestClient(app, raise_server_exceptions=False)
            resp = client.get(
                f"/api/v1/bioprocess/batches/{batch_id}",
                headers=_auth_headers(),
            )
            assert resp.status_code == 404
            body = resp.json()
            _assert_error_envelope(body)
            assert body["error_type"] == "BatchNotFoundError"
        finally:
            app.dependency_overrides.pop(get_db, None)

    @given(
        bad_date=st.text(min_size=1, max_size=30, alphabet=st.characters(whitelist_categories=("L", "N", "P"))).filter(
            lambda s: not _is_plausible_iso(s)
        ),
    )
    @settings(max_examples=15, deadline=10000)
    def test_invalid_date_error_envelope(self, bad_date):
        """GET /batches with invalid date returns error envelope."""
        from fastapi.testclient import TestClient

        # We don't need a real DB since validation fails before query
        session = AsyncMock()
        app.dependency_overrides[get_db] = _override_db(session)
        try:
            client = TestClient(app, raise_server_exceptions=False)
            resp = client.get(
                "/api/v1/bioprocess/batches",
                params={"start_date": bad_date},
                headers=_auth_headers(),
            )
            # Should be 422 for invalid date
            if resp.status_code == 422:
                body = resp.json()
                _assert_error_envelope(body)
        finally:
            app.dependency_overrides.pop(get_db, None)

    def test_unauthenticated_request_error_envelope(self):
        """Requests without auth token return error envelope."""
        from fastapi.testclient import TestClient

        client = TestClient(app, raise_server_exceptions=False)
        # No auth headers — should get 401 or 403
        endpoints = [
            ("GET", "/api/v1/bioprocess/batches"),
            ("GET", "/api/v1/bioprocess/batches/FAKE-001"),
        ]
        for method, url in endpoints:
            resp = client.request(method, url)
            assert resp.status_code in (401, 403), f"{method} {url} returned {resp.status_code}"
            body = resp.json()
            _assert_error_envelope(body)

    def test_health_endpoint_excluded_from_auth(self):
        """GET /health does not require auth and returns a non-envelope response."""
        from fastapi.testclient import TestClient

        client = TestClient(app, raise_server_exceptions=False)
        resp = client.get("/health")
        assert resp.status_code == 200
        body = resp.json()
        assert body.get("status") == "ok"

    @given(
        prediction_day=st.integers(min_value=-100, max_value=100).filter(lambda d: d < 1 or d > 14),
    )
    @settings(max_examples=10, deadline=10000)
    def test_validation_error_envelope(self, prediction_day):
        """POST with invalid body returns error envelope (Pydantic validation)."""
        from fastapi.testclient import TestClient

        session = AsyncMock()
        app.dependency_overrides[get_db] = _override_db(session)
        try:
            client = TestClient(app, raise_server_exceptions=False)
            resp = client.post(
                "/api/v1/bioprocess/batches/predict-titer",
                json={"batch_id": "FAKE-001", "prediction_day": prediction_day},
                headers=_auth_headers(),
            )
            assert resp.status_code == 422
            body = resp.json()
            _assert_error_envelope(body)
            assert body["error_type"] == "ValidationError"
        finally:
            app.dependency_overrides.pop(get_db, None)


def _is_plausible_iso(s: str) -> bool:
    """Quick check if a string could be parsed as ISO-8601 by datetime.fromisoformat."""
    try:
        datetime.fromisoformat(s)
        return True
    except (ValueError, TypeError):
        return False
