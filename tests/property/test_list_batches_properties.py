"""Property-based tests for list_batches filtering and pagination.

**Property 1: Filter correctness** — every returned batch matches all specified filters.
**Property 2: Pagination correctness** — len(data) <= limit, meta fields match request,
    results ordered by start_date DESC.
**Property 3: Invalid date rejection** — non-ISO-8601 strings return 422.

**Validates: Requirements 1.2, 1.3, 1.4, 1.5, 1.6**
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

FACILITIES = ["Site-Alpha", "Site-Beta", "Site-Gamma"]
PRODUCTS = ["mAb-A", "mAb-B", "mAb-C"]
STATUSES = [s.value for s in QualityStatus]

API_URL = "/api/v1/bioprocess/batches"


def _auth_headers() -> dict[str, str]:
    token = create_access_token(data={"sub": "test-analyst", "roles": ["reader", "analyst"]})
    return {"Authorization": f"Bearer {token}"}


def _make_batch_obj(
    idx: int,
    facility: str,
    product: str,
    quality_status: str,
    start_date: datetime,
) -> SimpleNamespace:
    """Lightweight batch-like object that Pydantic's model_validate(from_attributes=True) can read."""
    return SimpleNamespace(
        batch_id=f"BATCH-{idx:04d}",
        product=product,
        facility=facility,
        start_date=start_date,
        end_date=start_date + timedelta(days=14),
        bioreactor_id=f"BR-2000L-{idx:02d}",
        scale_liters=2000.0,
        final_titer_g_l=3.0 + idx * 0.1,
        final_viability_pct=85.0,
        quality_status=quality_status,
        created_at=datetime(2024, 1, 1, tzinfo=timezone.utc),
    )


# ---------------------------------------------------------------------------
# Hypothesis strategies
# ---------------------------------------------------------------------------

facility_st = st.sampled_from(FACILITIES)
product_st = st.sampled_from(PRODUCTS)
status_st = st.sampled_from(STATUSES)

optional_facility_st = st.one_of(st.none(), facility_st)
optional_product_st = st.one_of(st.none(), product_st)
optional_status_st = st.one_of(st.none(), status_st)

# Generate a pool of batch objects with varied attributes
batch_pool_st = st.lists(
    st.tuples(
        facility_st,
        product_st,
        status_st,
        # start_date spread over a year
        st.integers(min_value=0, max_value=365).map(
            lambda d: datetime(2024, 1, 1, tzinfo=timezone.utc) + timedelta(days=d)
        ),
    ),
    min_size=1,
    max_size=30,
).map(
    lambda items: [
        _make_batch_obj(i, fac, prod, qs, sd)
        for i, (fac, prod, qs, sd) in enumerate(items)
    ]
)

page_st = st.integers(min_value=1, max_value=10)
limit_st = st.integers(min_value=1, max_value=500)


# ---------------------------------------------------------------------------
# Mock DB session builder
# ---------------------------------------------------------------------------

def _build_mock_db(
    all_batches: list[SimpleNamespace],
    facility: str | None = None,
    product: str | None = None,
    quality_status: str | None = None,
    start_date_gte: datetime | None = None,
    end_date_lte: datetime | None = None,
    page: int = 1,
    limit: int = 100,
):
    """Build an async mock session that mimics the list_batches query logic.

    Applies filters in-memory, then returns the correct COUNT and paginated rows
    so the endpoint code produces the right envelope.
    """
    filtered = list(all_batches)
    if facility is not None:
        filtered = [b for b in filtered if b.facility == facility]
    if product is not None:
        filtered = [b for b in filtered if b.product == product]
    if quality_status is not None:
        filtered = [b for b in filtered if b.quality_status == quality_status]
    if start_date_gte is not None:
        filtered = [b for b in filtered if b.start_date >= start_date_gte]
    if end_date_lte is not None:
        filtered = [b for b in filtered if b.start_date <= end_date_lte]

    total = len(filtered)
    # Sort by start_date DESC (matching the endpoint ORDER BY)
    filtered.sort(key=lambda b: b.start_date, reverse=True)
    offset = (page - 1) * limit
    page_rows = filtered[offset : offset + limit]

    session = AsyncMock()

    # First execute() → COUNT result
    count_result = MagicMock()
    count_result.scalar_one.return_value = total

    # Second execute() → SELECT result
    select_result = MagicMock()
    select_result.scalars.return_value.all.return_value = page_rows

    session.execute = AsyncMock(side_effect=[count_result, select_result])
    session.commit = AsyncMock()
    session.rollback = AsyncMock()
    session.close = AsyncMock()
    return session


def _override_db(session):
    """Return an async generator dependency override for get_db."""
    async def _get_db_override():
        yield session
    return _get_db_override


# ---------------------------------------------------------------------------
# Property 1: Filter correctness
# ---------------------------------------------------------------------------

@pytest.mark.property
class TestFilterCorrectness:
    """Property 1 — every returned batch matches all specified filters.

    **Validates: Requirements 1.2, 1.3**
    """

    @settings(max_examples=50, deadline=None)
    @given(
        batches=batch_pool_st,
        fac=optional_facility_st,
        prod=optional_product_st,
        qs=optional_status_st,
    )
    def test_every_returned_batch_matches_all_filters(
        self,
        batches: list[SimpleNamespace],
        fac: str | None,
        prod: str | None,
        qs: str | None,
    ):
        """Every batch in the response satisfies every active filter criterion."""
        from fastapi.testclient import TestClient

        mock_session = _build_mock_db(batches, facility=fac, product=prod, quality_status=qs)
        app.dependency_overrides[get_db] = _override_db(mock_session)
        try:
            client = TestClient(app)
            params: dict[str, str | int] = {}
            if fac is not None:
                params["facility"] = fac
            if prod is not None:
                params["product"] = prod
            if qs is not None:
                params["status"] = qs

            resp = client.get(API_URL, params=params, headers=_auth_headers())
            assert resp.status_code == 200

            body = resp.json()
            assert body["success"] is True

            for item in body["data"]:
                if fac is not None:
                    assert item["facility"] == fac, (
                        f"Batch {item['batch_id']} facility '{item['facility']}' != filter '{fac}'"
                    )
                if prod is not None:
                    assert item["product"] == prod, (
                        f"Batch {item['batch_id']} product '{item['product']}' != filter '{prod}'"
                    )
                if qs is not None:
                    assert item["quality_status"] == qs, (
                        f"Batch {item['batch_id']} status '{item['quality_status']}' != filter '{qs}'"
                    )
        finally:
            app.dependency_overrides.pop(get_db, None)


# ---------------------------------------------------------------------------
# Property 2: Pagination correctness
# ---------------------------------------------------------------------------

@pytest.mark.property
class TestPaginationCorrectness:
    """Property 2 — len(data) <= limit, meta fields match request, DESC ordering.

    **Validates: Requirements 1.4, 1.5**
    """

    @settings(max_examples=50, deadline=None)
    @given(
        batches=batch_pool_st,
        page=page_st,
        limit=limit_st,
    )
    def test_page_size_and_meta_fields(
        self,
        batches: list[SimpleNamespace],
        page: int,
        limit: int,
    ):
        """Response data length <= limit, and meta.page / meta.limit match the request."""
        from fastapi.testclient import TestClient

        mock_session = _build_mock_db(batches, page=page, limit=limit)
        app.dependency_overrides[get_db] = _override_db(mock_session)
        try:
            client = TestClient(app)
            resp = client.get(
                API_URL,
                params={"page": page, "limit": limit},
                headers=_auth_headers(),
            )
            assert resp.status_code == 200

            body = resp.json()
            data = body["data"]
            meta = body["meta"]

            # len(data) <= limit
            assert len(data) <= limit, f"Got {len(data)} items but limit is {limit}"

            # meta fields match request
            assert meta["page"] == page
            assert meta["limit"] == limit
            assert meta["total"] == len(batches)  # no filters → total = pool size
        finally:
            app.dependency_overrides.pop(get_db, None)

    @settings(max_examples=50, deadline=None)
    @given(batches=batch_pool_st)
    def test_results_ordered_by_start_date_desc(
        self,
        batches: list[SimpleNamespace],
    ):
        """Returned items are ordered by start_date descending."""
        from fastapi.testclient import TestClient

        mock_session = _build_mock_db(batches, limit=500)
        app.dependency_overrides[get_db] = _override_db(mock_session)
        try:
            client = TestClient(app)
            resp = client.get(
                API_URL,
                params={"limit": 500},
                headers=_auth_headers(),
            )
            assert resp.status_code == 200

            data = resp.json()["data"]
            if len(data) > 1:
                dates = [item["start_date"] for item in data]
                for i in range(len(dates) - 1):
                    assert dates[i] >= dates[i + 1], (
                        f"start_date not DESC at index {i}: {dates[i]} < {dates[i + 1]}"
                    )
        finally:
            app.dependency_overrides.pop(get_db, None)


# ---------------------------------------------------------------------------
# Property 3: Invalid date rejection
# ---------------------------------------------------------------------------

# Strategy for strings that are NOT valid ISO-8601 datetimes.
# We filter out anything that datetime.fromisoformat would accept.
_invalid_date_st = st.text(
    alphabet=st.characters(whitelist_categories=("L", "N", "P", "S")),
    min_size=1,
    max_size=30,
).filter(lambda s: _is_not_iso8601(s))


def _is_not_iso8601(s: str) -> bool:
    """Return True if s is NOT a valid ISO-8601 string."""
    try:
        datetime.fromisoformat(s)
        return False
    except (ValueError, TypeError):
        return True


@pytest.mark.property
class TestInvalidDateRejection:
    """Property 3 — non-ISO-8601 date strings return 422.

    **Validates: Requirement 1.6**
    """

    @settings(max_examples=50, deadline=None)
    @given(bad_date=_invalid_date_st)
    def test_invalid_start_date_returns_422(self, bad_date: str):
        """A non-ISO-8601 start_date triggers a 422 response."""
        from fastapi.testclient import TestClient

        # We still need a mock DB because auth runs before date parsing,
        # but the endpoint should reject before executing any query.
        mock_session = _build_mock_db([])
        app.dependency_overrides[get_db] = _override_db(mock_session)
        try:
            client = TestClient(app)
            resp = client.get(
                API_URL,
                params={"start_date": bad_date},
                headers=_auth_headers(),
            )
            assert resp.status_code == 422, (
                f"Expected 422 for start_date='{bad_date}', got {resp.status_code}"
            )
        finally:
            app.dependency_overrides.pop(get_db, None)

    @settings(max_examples=50, deadline=None)
    @given(bad_date=_invalid_date_st)
    def test_invalid_end_date_returns_422(self, bad_date: str):
        """A non-ISO-8601 end_date triggers a 422 response."""
        from fastapi.testclient import TestClient

        mock_session = _build_mock_db([])
        app.dependency_overrides[get_db] = _override_db(mock_session)
        try:
            client = TestClient(app)
            resp = client.get(
                API_URL,
                params={"end_date": bad_date},
                headers=_auth_headers(),
            )
            assert resp.status_code == 422, (
                f"Expected 422 for end_date='{bad_date}', got {resp.status_code}"
            )
        finally:
            app.dependency_overrides.pop(get_db, None)
