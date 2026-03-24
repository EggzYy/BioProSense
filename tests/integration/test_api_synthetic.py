"""Integration tests for the synthetic data REST API endpoints.

Tests cover:
- POST /api/v1/synthetic/batches (single generation)
- POST /api/v1/synthetic/batches/bulk (bulk generation)
- GET  /api/v1/synthetic/scenarios (scenario listing)
- DELETE /api/v1/synthetic/batches/{batch_id} (deletion with permissions)
- POST /api/v1/synthetic/stream/start (streaming start)
- POST /api/v1/synthetic/stream/stop (streaming stop)
- GET  /api/v1/synthetic/batches/{batch_id}/status (stream status)

Requirements: 22.1-22.10
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import ASGITransport, AsyncClient

from src.core.auth import create_access_token
from src.main import app

BASE_URL = "http://test"
PREFIX = "/api/v1/synthetic"


# ---------------------------------------------------------------------------
# Auth fixtures
# ---------------------------------------------------------------------------


@pytest.fixture()
def analyst_token() -> str:
    return create_access_token(data={"sub": "test-analyst", "roles": ["reader", "analyst"]})


@pytest.fixture()
def admin_token() -> str:
    return create_access_token(data={"sub": "test-admin", "roles": ["admin"]})


@pytest.fixture()
def reader_token() -> str:
    return create_access_token(data={"sub": "test-reader", "roles": ["reader"]})


@pytest.fixture()
def analyst_headers(analyst_token) -> dict[str, str]:
    return {"Authorization": f"Bearer {analyst_token}"}


@pytest.fixture()
def admin_headers(admin_token) -> dict[str, str]:
    return {"Authorization": f"Bearer {admin_token}"}


@pytest.fixture()
def reader_headers(reader_token) -> dict[str, str]:
    return {"Authorization": f"Bearer {reader_token}"}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

VALID_BATCH_REQUEST = {
    "product": "mAb-A",
    "facility": "Site-Alpha",
    "scale_liters": 2000.0,
    "duration_days": 14,
    "sampling_frequency_hz": 0.0167,
    "scenario": "normal",
    "seed": 42,
    "quality_outcome": "normal",
    "include_lims_data": False,
}


def _mock_generated_batch():
    """Return a mock GeneratedBatch-like object."""
    from src.modules.bioprocess.synthetic.models import BatchConfig, GeneratedBatch

    config = BatchConfig(**VALID_BATCH_REQUEST)
    return GeneratedBatch(
        batch_id="SYN-Site-Alpha-20260314-00042",
        config=config,
        seed_used=42,
        generation_time_seconds=1.5,
        record_count=1000,
    )


# ---------------------------------------------------------------------------
# POST /synthetic/batches — single batch generation
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_generate_batch_success(analyst_headers):
    """Valid batch generation request returns 201 with batch data."""
    mock_batch = _mock_generated_batch()

    with patch(
        "src.api.v1.synthetic.SyntheticDataGenerator.generate_batch",
        new_callable=AsyncMock,
        return_value=mock_batch,
    ):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url=BASE_URL) as client:
            resp = await client.post(
                f"{PREFIX}/batches",
                json=VALID_BATCH_REQUEST,
                headers=analyst_headers,
            )

    assert resp.status_code == 201
    body = resp.json()
    assert body["success"] is True
    assert body["data"]["batch_id"] == mock_batch.batch_id
    assert body["data"]["seed_used"] == 42
    assert body["data"]["scenario"] == "normal"


@pytest.mark.asyncio
async def test_generate_batch_invalid_quality_outcome(analyst_headers):
    """Invalid quality_outcome triggers 422."""
    bad_request = {**VALID_BATCH_REQUEST, "quality_outcome": "invalid"}

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url=BASE_URL) as client:
        resp = await client.post(
            f"{PREFIX}/batches",
            json=bad_request,
            headers=analyst_headers,
        )

    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_generate_batch_invalid_scenario(analyst_headers):
    """Invalid scenario triggers 422."""
    bad_request = {**VALID_BATCH_REQUEST, "scenario": "nonexistent"}

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url=BASE_URL) as client:
        resp = await client.post(
            f"{PREFIX}/batches",
            json=bad_request,
            headers=analyst_headers,
        )

    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_generate_batch_requires_analyst_role(reader_headers):
    """Reader role cannot generate batches (403)."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url=BASE_URL) as client:
        resp = await client.post(
            f"{PREFIX}/batches",
            json=VALID_BATCH_REQUEST,
            headers=reader_headers,
        )

    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_generate_batch_unauthenticated():
    """No auth token returns 401."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url=BASE_URL) as client:
        resp = await client.post(f"{PREFIX}/batches", json=VALID_BATCH_REQUEST)

    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_generate_batch_generation_error(analyst_headers):
    """GenerationError from the generator returns 500."""
    from src.modules.bioprocess.synthetic.exceptions import GenerationError

    with patch(
        "src.api.v1.synthetic.SyntheticDataGenerator.generate_batch",
        new_callable=AsyncMock,
        side_effect=GenerationError("boom", seed=42),
    ):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url=BASE_URL) as client:
            resp = await client.post(
                f"{PREFIX}/batches",
                json=VALID_BATCH_REQUEST,
                headers=analyst_headers,
            )

    assert resp.status_code == 500
    body = resp.json()
    assert body["success"] is False


# ---------------------------------------------------------------------------
# POST /synthetic/batches/bulk — bulk generation
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_bulk_generate_success(analyst_headers):
    """Valid bulk request returns list of generated batches."""
    mock_batch = _mock_generated_batch()

    with patch(
        "src.api.v1.synthetic.SyntheticDataGenerator.generate_bulk",
        new_callable=AsyncMock,
        return_value=[mock_batch, mock_batch],
    ):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url=BASE_URL) as client:
            resp = await client.post(
                f"{PREFIX}/batches/bulk",
                json={"config": VALID_BATCH_REQUEST, "count": 2},
                headers=analyst_headers,
            )

    assert resp.status_code == 200
    body = resp.json()
    assert body["success"] is True
    assert len(body["data"]["batches"]) == 2
    assert body["data"]["total_generation_time_seconds"] >= 0


@pytest.mark.asyncio
async def test_bulk_generate_invalid_count(analyst_headers):
    """Count outside 1-100 triggers 422."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url=BASE_URL) as client:
        resp = await client.post(
            f"{PREFIX}/batches/bulk",
            json={"config": VALID_BATCH_REQUEST, "count": 0},
            headers=analyst_headers,
        )

    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_bulk_generate_requires_analyst(reader_headers):
    """Reader role cannot bulk generate (403)."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url=BASE_URL) as client:
        resp = await client.post(
            f"{PREFIX}/batches/bulk",
            json={"config": VALID_BATCH_REQUEST, "count": 1},
            headers=reader_headers,
        )

    assert resp.status_code == 403


# ---------------------------------------------------------------------------
# GET /synthetic/scenarios — scenario listing
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_list_scenarios_success(analyst_headers):
    """Authenticated user can list all scenarios."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url=BASE_URL) as client:
        resp = await client.get(f"{PREFIX}/scenarios", headers=analyst_headers)

    assert resp.status_code == 200
    body = resp.json()
    assert body["success"] is True
    scenarios = body["data"]
    assert isinstance(scenarios, list)
    assert len(scenarios) >= 6  # 6 built-in scenarios
    names = {s["name"] for s in scenarios}
    assert "normal" in names
    assert "contamination" in names
    assert "golden" in names


@pytest.mark.asyncio
async def test_list_scenarios_has_required_fields(analyst_headers):
    """Each scenario has name, description, typical_use_case, quality_impact."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url=BASE_URL) as client:
        resp = await client.get(f"{PREFIX}/scenarios", headers=analyst_headers)

    body = resp.json()
    for scenario in body["data"]:
        assert "name" in scenario
        assert "description" in scenario
        assert "typical_use_case" in scenario
        assert "quality_impact" in scenario


@pytest.mark.asyncio
async def test_list_scenarios_unauthenticated():
    """Unauthenticated request returns 401."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url=BASE_URL) as client:
        resp = await client.get(f"{PREFIX}/scenarios")

    assert resp.status_code == 401


# ---------------------------------------------------------------------------
# DELETE /synthetic/batches/{batch_id} — deletion with permissions
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_delete_synthetic_batch_success(admin_headers):
    """Admin can delete a synthetic batch."""
    mock_batch = MagicMock()
    mock_batch.is_synthetic = True

    with (
        patch("src.api.v1.synthetic.DatabasePersister.cleanup_synthetic_data", new_callable=AsyncMock, return_value=1),
    ):
        # Patch db.get to return our mock batch
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url=BASE_URL) as client:
            # We need to mock the db session's get method
            from src.core.database import get_db

            async def _mock_db():
                session = AsyncMock()
                session.get = AsyncMock(return_value=mock_batch)
                yield session

            app.dependency_overrides[get_db] = _mock_db
            try:
                resp = await client.delete(
                    f"{PREFIX}/batches/SYN-TEST-001",
                    headers=admin_headers,
                )
            finally:
                app.dependency_overrides.pop(get_db, None)

    assert resp.status_code == 200
    body = resp.json()
    assert body["success"] is True
    assert body["data"]["deleted"] == 1


@pytest.mark.asyncio
async def test_delete_production_batch_forbidden(admin_headers):
    """Deleting a production (non-synthetic) batch returns 403."""
    mock_batch = MagicMock()
    mock_batch.is_synthetic = False

    from src.core.database import get_db

    async def _mock_db():
        session = AsyncMock()
        session.get = AsyncMock(return_value=mock_batch)
        yield session

    app.dependency_overrides[get_db] = _mock_db
    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url=BASE_URL) as client:
            resp = await client.delete(
                f"{PREFIX}/batches/PROD-001",
                headers=admin_headers,
            )
    finally:
        app.dependency_overrides.pop(get_db, None)

    assert resp.status_code == 403
    body = resp.json()
    assert body["success"] is False


@pytest.mark.asyncio
async def test_delete_nonexistent_batch_404(admin_headers):
    """Deleting a batch that doesn't exist returns 404."""
    from src.core.database import get_db

    async def _mock_db():
        session = AsyncMock()
        session.get = AsyncMock(return_value=None)
        yield session

    app.dependency_overrides[get_db] = _mock_db
    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url=BASE_URL) as client:
            resp = await client.delete(
                f"{PREFIX}/batches/NONEXISTENT",
                headers=admin_headers,
            )
    finally:
        app.dependency_overrides.pop(get_db, None)

    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_delete_requires_admin(analyst_headers):
    """Non-admin role cannot delete batches (403)."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url=BASE_URL) as client:
        resp = await client.delete(
            f"{PREFIX}/batches/SYN-TEST-001",
            headers=analyst_headers,
        )

    assert resp.status_code == 403


# ---------------------------------------------------------------------------
# Streaming endpoints
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_stream_start_success(analyst_headers):
    """Starting a stream returns 201."""
    with patch(
        "src.api.v1.synthetic._streaming_manager.start_stream",
        new_callable=AsyncMock,
    ):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url=BASE_URL) as client:
            resp = await client.post(
                f"{PREFIX}/stream/start",
                json={
                    "config": VALID_BATCH_REQUEST,
                    "batch_id": "STREAM-001",
                },
                headers=analyst_headers,
            )

    assert resp.status_code == 201
    body = resp.json()
    assert body["success"] is True
    assert body["data"]["batch_id"] == "STREAM-001"
    assert body["data"]["status"] == "streaming"


@pytest.mark.asyncio
async def test_stream_start_duplicate_422(analyst_headers):
    """Starting a stream for an already-active batch_id returns 422."""
    from src.modules.bioprocess.synthetic.exceptions import ValidationError as SynVal

    with patch(
        "src.api.v1.synthetic._streaming_manager.start_stream",
        new_callable=AsyncMock,
        side_effect=SynVal("Stream already active for batch STREAM-001", field="batch_id"),
    ):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url=BASE_URL) as client:
            resp = await client.post(
                f"{PREFIX}/stream/start",
                json={
                    "config": VALID_BATCH_REQUEST,
                    "batch_id": "STREAM-001",
                },
                headers=analyst_headers,
            )

    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_stream_stop_success(analyst_headers):
    """Stopping an active stream returns 200."""
    with patch(
        "src.api.v1.synthetic._streaming_manager.stop_stream",
        new_callable=AsyncMock,
    ):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url=BASE_URL) as client:
            resp = await client.post(
                f"{PREFIX}/stream/stop",
                params={"batch_id": "STREAM-001"},
                headers=analyst_headers,
            )

    assert resp.status_code == 200
    body = resp.json()
    assert body["success"] is True
    assert body["data"]["status"] == "stopped"


@pytest.mark.asyncio
async def test_stream_stop_not_found(analyst_headers):
    """Stopping a non-active stream returns 404."""
    from src.modules.bioprocess.synthetic.exceptions import ValidationError as SynVal

    with patch(
        "src.api.v1.synthetic._streaming_manager.stop_stream",
        new_callable=AsyncMock,
        side_effect=SynVal("No active stream for batch X", field="batch_id"),
    ):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url=BASE_URL) as client:
            resp = await client.post(
                f"{PREFIX}/stream/stop",
                params={"batch_id": "X"},
                headers=analyst_headers,
            )

    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_stream_status_success(analyst_headers):
    """Getting status of an active stream returns data."""
    mock_status = {
        "batch_id": "STREAM-001",
        "is_active": True,
        "current_day": 3.5,
        "data_points_sent": 500,
    }

    with patch(
        "src.api.v1.synthetic._streaming_manager.get_stream_status",
        return_value=mock_status,
    ):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url=BASE_URL) as client:
            resp = await client.get(
                f"{PREFIX}/batches/STREAM-001/status",
                headers=analyst_headers,
            )

    assert resp.status_code == 200
    body = resp.json()
    assert body["success"] is True
    assert body["data"]["batch_id"] == "STREAM-001"
    assert body["data"]["is_active"] is True
    assert body["data"]["current_day"] == 3.5


@pytest.mark.asyncio
async def test_stream_status_not_found(analyst_headers):
    """Getting status of a non-active stream returns 404."""
    from src.modules.bioprocess.synthetic.exceptions import ValidationError as SynVal

    with patch(
        "src.api.v1.synthetic._streaming_manager.get_stream_status",
        side_effect=SynVal("No active stream for batch X", field="batch_id"),
    ):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url=BASE_URL) as client:
            resp = await client.get(
                f"{PREFIX}/batches/X/status",
                headers=analyst_headers,
            )

    assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Envelope format consistency
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_all_responses_use_envelope_format(analyst_headers):
    """All successful responses follow {success, data, error} envelope."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url=BASE_URL) as client:
        resp = await client.get(f"{PREFIX}/scenarios", headers=analyst_headers)

    body = resp.json()
    assert "success" in body
    assert "data" in body
    assert "error" in body
