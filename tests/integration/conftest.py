"""Integration test fixtures and database seeding for M1.5 API endpoints.

Provides:
- 5 fixture batches with varying quality statuses (3 released, 1 rejected, 1 pending/in-progress)
- 14 days of hourly process data across pH, DO, temperature per batch
- Auth fixtures for reader, analyst, and approver roles
- httpx.AsyncClient wired to the FastAPI app

Requirements: 9.5
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from httpx import ASGITransport, AsyncClient

from src.core.auth import create_access_token
from src.core.database import get_db
from src.main import app
from src.models.bioprocess import AuditLog, Batch, ProcessData
from src.models.reporting import ElectronicSignature, ReportRecord

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

BASE_URL = "http://test"

BATCH_CONFIGS: list[dict[str, Any]] = [
    {
        "batch_id": "INTG-001",
        "product": "mAb-A",
        "facility": "Site-Alpha",
        "bioreactor_id": "BR-2000L-01",
        "scale_liters": 2000.0,
        "final_titer_g_l": 3.5,
        "final_viability_pct": 88.0,
        "quality_status": "released",
    },
    {
        "batch_id": "INTG-002",
        "product": "mAb-A",
        "facility": "Site-Alpha",
        "bioreactor_id": "BR-2000L-02",
        "scale_liters": 2000.0,
        "final_titer_g_l": 4.1,
        "final_viability_pct": 91.0,
        "quality_status": "released",
    },
    {
        "batch_id": "INTG-003",
        "product": "mAb-B",
        "facility": "Site-Beta",
        "bioreactor_id": "BR-2000L-03",
        "scale_liters": 2000.0,
        "final_titer_g_l": 3.8,
        "final_viability_pct": 85.0,
        "quality_status": "released",
    },
    {
        "batch_id": "INTG-004",
        "product": "mAb-A",
        "facility": "Site-Alpha",
        "bioreactor_id": "BR-2000L-04",
        "scale_liters": 2000.0,
        "final_titer_g_l": 1.2,
        "final_viability_pct": 55.0,
        "quality_status": "rejected",
    },
    {
        # In-progress batch: no end_date, pending status, no final values
        "batch_id": "INTG-005",
        "product": "mAb-A",
        "facility": "Site-Alpha",
        "bioreactor_id": "BR-2000L-05",
        "scale_liters": 2000.0,
        "final_titer_g_l": None,
        "final_viability_pct": None,
        "quality_status": "pending",
    },
]

PARAMETERS = [
    ("pH", "pH", 7.0, 0.05),
    ("DO", "%", 40.0, 2.0),
    ("temperature", "°C", 36.8, 0.15),
]


# ---------------------------------------------------------------------------
# In-memory mock DB session
# ---------------------------------------------------------------------------


class _InMemoryDB:
    """Minimal in-memory store that mimics async SQLAlchemy session for integration tests."""

    def __init__(self) -> None:
        self.batches: dict[str, Batch] = {}
        self.process_data: list[ProcessData] = []
        self.audit_logs: list[AuditLog] = []
        self.reports: dict[str, ReportRecord] = {}
        self.signatures: list[ElectronicSignature] = []

    def seed_batches(self) -> None:
        base_date = datetime(2024, 1, 1, tzinfo=timezone.utc)
        for i, cfg in enumerate(BATCH_CONFIGS):
            start = base_date + timedelta(days=i * 16)
            end = start + timedelta(days=14) if cfg["quality_status"] != "pending" else None
            b = Batch()
            b.batch_id = cfg["batch_id"]
            b.product = cfg["product"]
            b.facility = cfg["facility"]
            b.bioreactor_id = cfg["bioreactor_id"]
            b.scale_liters = cfg["scale_liters"]
            b.final_titer_g_l = cfg["final_titer_g_l"]
            b.final_viability_pct = cfg["final_viability_pct"]
            b.quality_status = cfg["quality_status"]
            b.start_date = start
            b.end_date = end
            b.created_at = start
            b.process_data = []
            self.batches[cfg["batch_id"]] = b

    def seed_process_data(self) -> None:
        for batch_id, batch in self.batches.items():
            for hour in range(14 * 24):  # 14 days, hourly
                t = batch.start_date + timedelta(hours=hour)
                day_frac = hour / (14 * 24)
                for param_name, unit, base_val, noise in PARAMETERS:
                    # Deterministic variation based on hour
                    variation = math.sin(hour * 0.1) * noise
                    pd_row = ProcessData()
                    pd_row.time = t
                    pd_row.batch_id = batch_id
                    pd_row.parameter_name = param_name
                    pd_row.parameter_value = base_val + variation + day_frac * noise
                    pd_row.unit = unit
                    pd_row.data_source = "opcua"
                    self.process_data.append(pd_row)


# Singleton for the test session
_db_store = _InMemoryDB()
_db_store.seed_batches()
_db_store.seed_process_data()


def _build_mock_session() -> AsyncMock:
    """Build a mock AsyncSession that serves data from _db_store."""

    session = AsyncMock()

    async def mock_get(model_cls, pk):
        if model_cls is Batch:
            return _db_store.batches.get(pk)
        if model_cls is ReportRecord:
            return _db_store.reports.get(pk)
        return None

    session.get = mock_get

    async def mock_execute(stmt, *args, **kwargs):
        result = MagicMock()

        # Try multiple approaches to get a string representation of the statement
        stmt_str = ""
        try:
            stmt_str = str(stmt)
        except Exception:
            pass

        # Also check the statement's column_descriptions or froms for table detection
        _has_group_by = hasattr(stmt, "_group_by_clauses") and len(list(getattr(stmt, "_group_by_clauses", []))) > 0
        _columns = []
        try:
            _columns = [str(c.key) if hasattr(c, "key") else str(c) for c in getattr(stmt, "selected_columns", [])]
        except Exception:
            pass

        # Detect aggregate queries by checking for group_by or aggregate column labels
        _is_aggregate = _has_group_by or any(
            label in _columns for label in ("min", "max", "mean", "std", "count")
        )

        # Detect table from the statement string or from clause
        _is_process_data = "process_data" in stmt_str.lower()
        # Report detection: the ReportRecord model maps to "reports" table
        _is_reports = " reports" in stmt_str.lower() or "reports." in stmt_str.lower()
        # Batch detection: match "batches" table but NOT when it's actually a report query
        _is_batches = not _is_reports and ("batches" in stmt_str.lower() or ("batch" in stmt_str.lower() and not _is_process_data))
        # COUNT query: only match SELECT count(*) style queries, not queries that use count() as one column among many
        _is_count = "count" in stmt_str.lower() and not _is_aggregate

        # Also detect via column inspection
        if not _is_process_data and not _is_batches:
            col_str = " ".join(_columns).lower()
            if "parameter_name" in col_str or "parameter_value" in col_str:
                _is_process_data = True
            elif "batch_id" in col_str and "product" in col_str:
                _is_batches = True

        # Handle COUNT queries
        if _is_count:
            if _is_reports:
                count_val = len(_db_store.reports)
                result.scalar_one.return_value = count_val
                result.scalar.return_value = count_val
            else:
                count_val = len(_db_store.batches)
                result.scalar_one.return_value = count_val
                result.scalar.return_value = count_val
            return result

        # Handle process_data aggregate queries (GROUP BY with stddev/avg/min/max)
        if _is_process_data and _is_aggregate:
            # Try to extract batch_id filter from the WHERE clause
            target_batch_id = None
            try:
                whereclause = getattr(stmt, "whereclause", None)
                if whereclause is not None:
                    wc_str = str(whereclause)
                    for bid in _db_store.batches:
                        if bid in wc_str:
                            target_batch_id = bid
                            break
            except Exception:
                pass

            # Build aggregated stats per parameter
            rows = []
            for param_name, unit, _, _ in PARAMETERS:
                vals = [
                    pd.parameter_value
                    for pd in _db_store.process_data
                    if pd.parameter_name == param_name
                    and (target_batch_id is None or pd.batch_id == target_batch_id)
                ]
                if vals:
                    mean_val = sum(vals) / len(vals)
                    row = MagicMock()
                    row.parameter_name = param_name
                    row.min = min(vals)
                    row.max = max(vals)
                    row.mean = mean_val
                    row.std = (sum((v - mean_val) ** 2 for v in vals) / len(vals)) ** 0.5 if len(vals) > 1 else None
                    row.count = len(vals)
                    row.unit = unit
                    rows.append(row)
            result.all.return_value = rows
            return result

        # Handle batch queries (non-aggregate)
        if _is_batches and not _is_process_data:
            batches = list(_db_store.batches.values())
            scalars_mock = MagicMock()
            scalars_mock.all.return_value = batches
            scalars_mock.first.return_value = batches[0] if batches else None
            result.scalars.return_value = scalars_mock
            # Also support result.all() for single-column selects like select(Batch.batch_id)
            # These return tuples, e.g. [("INTG-001",), ("INTG-002",)]
            result.all.return_value = [(b.batch_id,) for b in batches]
            return result

        # Handle process_data SELECT queries (non-aggregate)
        if _is_process_data:
            scalars_mock = MagicMock()
            scalars_mock.all.return_value = _db_store.process_data[:50]
            result.scalars.return_value = scalars_mock
            return result

        # Handle report queries
        if _is_reports:
            reports = list(_db_store.reports.values())
            scalars_mock = MagicMock()
            scalars_mock.all.return_value = reports
            scalars_mock.first.return_value = reports[0] if reports else None
            result.scalars.return_value = scalars_mock
            return result

        # Default
        scalars_mock = MagicMock()
        scalars_mock.all.return_value = []
        scalars_mock.first.return_value = None
        result.scalars.return_value = scalars_mock
        result.all.return_value = []
        return result

    session.execute = AsyncMock(side_effect=mock_execute)
    session.commit = AsyncMock()
    session.rollback = AsyncMock()
    session.close = AsyncMock()
    session.flush = AsyncMock()
    session.add = MagicMock()

    return session


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture()
def db_store():
    """Expose the in-memory DB store for direct manipulation in tests."""
    return _db_store


@pytest.fixture(autouse=True)
def _override_db():
    """Override the get_db dependency with our mock session for all integration tests."""
    async def _mock_get_db():
        yield _build_mock_session()

    app.dependency_overrides[get_db] = _mock_get_db
    yield
    app.dependency_overrides.pop(get_db, None)
    # Clean up mutable state added during tests (reports, signatures, audit_logs)
    _db_store.reports.clear()
    _db_store.signatures.clear()
    _db_store.audit_logs.clear()


@pytest.fixture()
async def client():
    """Async httpx client wired to the FastAPI app.

    Uses ``async with`` to ensure proper cleanup of the transport.
    pytest-asyncio (auto mode via marker) handles the event loop.
    """
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url=BASE_URL) as c:
        yield c


# ---------------------------------------------------------------------------
# Auth fixtures
# ---------------------------------------------------------------------------


@pytest.fixture()
def reader_token() -> str:
    return create_access_token(data={"sub": "test-reader", "roles": ["reader"]})


@pytest.fixture()
def analyst_token() -> str:
    return create_access_token(data={"sub": "test-analyst", "roles": ["reader", "analyst"]})


@pytest.fixture()
def approver_token() -> str:
    return create_access_token(
        data={"sub": "test-approver", "roles": ["reader", "approver"], "full_name": "Test Approver"},
    )


@pytest.fixture()
def reader_headers(reader_token) -> dict[str, str]:
    return {"Authorization": f"Bearer {reader_token}"}


@pytest.fixture()
def analyst_headers(analyst_token) -> dict[str, str]:
    return {"Authorization": f"Bearer {analyst_token}"}


@pytest.fixture()
def approver_headers(approver_token) -> dict[str, str]:
    return {"Authorization": f"Bearer {approver_token}"}
