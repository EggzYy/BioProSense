"""Property-based tests for GET /api/v1/bioprocess/batches/{batch_id}/comparison endpoint.

**Property 9: Comparison with explicit references** — returned reference_batches matches
    specified IDs.
**Property 10: Comparison response completeness** — response includes aligned_timeseries,
    deviation_scores, reference_batches, alignment_method.

**Validates: Requirements 4.1, 4.2, 4.4**
"""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pandas as pd
import pytest
from hypothesis import given, settings, strategies as st

from src.core.auth import create_access_token
from src.core.database import get_db
from src.main import app

# ---------------------------------------------------------------------------
# Constants & helpers
# ---------------------------------------------------------------------------

API_URL = "/api/v1/bioprocess/batches"


def _auth_headers() -> dict[str, str]:
    token = create_access_token(data={"sub": "test-analyst", "roles": ["reader", "analyst"]})
    return {"Authorization": f"Bearer {token}"}


def _make_batch_obj(batch_id: str) -> SimpleNamespace:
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


def _make_comparison_result(batch_ids: list[str], reference_batch: str) -> SimpleNamespace:
    """Create a mock ComparisonResult matching BatchAnalyzer.compare_batches return type."""
    return SimpleNamespace(
        aligned_data=pd.DataFrame({"time": [1, 2], "pH": [7.0, 7.1]}),
        reference_batch=reference_batch,
        deviation_scores={bid: 0.0 if bid == reference_batch else 5.0 for bid in batch_ids},
        alignment_method="interpolation",
        timestamp=datetime.now(timezone.utc).isoformat(),
    )


def _build_mock_db(batch_obj: SimpleNamespace | None) -> AsyncMock:
    """Build a mock async session for compare_batch.

    The endpoint calls ``db.get(Batch, batch_id)`` to verify the target batch exists.
    """
    session = AsyncMock()
    session.get = AsyncMock(return_value=batch_obj)
    session.commit = AsyncMock()
    session.close = AsyncMock()
    return session


def _override_db(session: AsyncMock):
    async def _get_db_override():
        yield session
    return _get_db_override


# ---------------------------------------------------------------------------
# Hypothesis strategies
# ---------------------------------------------------------------------------

# Batch IDs: alphanumeric with dashes, 3-20 chars
_batch_id_st = st.text(
    alphabet=st.characters(whitelist_categories=("L", "N"), whitelist_characters="-"),
    min_size=3,
    max_size=20,
).filter(lambda s: s.strip("-") and not s.startswith("-") and not s.endswith("-"))

# 1-3 unique reference batch IDs
_reference_ids_st = st.lists(
    _batch_id_st,
    min_size=1,
    max_size=3,
    unique=True,
)


# ---------------------------------------------------------------------------
# Property 9: Comparison with explicit references
# ---------------------------------------------------------------------------

@pytest.mark.property
class TestComparisonWithExplicitReferences:
    """Property 9 — returned reference_batches matches specified IDs.

    **Validates: Requirements 4.1, 4.2**
    """

    @settings(max_examples=50, deadline=None)
    @given(
        target_id=_batch_id_st,
        ref_ids=_reference_ids_st,
    )
    def test_reference_batches_match_specified_ids(
        self,
        target_id: str,
        ref_ids: list[str],
    ):
        """The response reference_batches field exactly matches the query parameter IDs."""
        from fastapi.testclient import TestClient

        # Ensure target_id is not in ref_ids to avoid ambiguity
        ref_ids = [rid for rid in ref_ids if rid != target_id]
        if not ref_ids:
            ref_ids = ["REF-FALLBACK-001"]

        batch_obj = _make_batch_obj(target_id)
        mock_session = _build_mock_db(batch_obj)
        app.dependency_overrides[get_db] = _override_db(mock_session)

        all_batch_ids = [target_id] + ref_ids
        mock_result = _make_comparison_result(all_batch_ids, ref_ids[0])

        try:
            with (
                patch.object(
                    type(mock_session).get,
                    "__call__",
                    new_callable=lambda: lambda *a, **kw: AsyncMock(return_value=batch_obj),
                ) if False else patch(
                    "src.api.v1.bioprocess.BatchAnalyzer"
                ) as mock_analyzer_cls,
            ):
                mock_analyzer = AsyncMock()
                mock_analyzer.compare_batches = AsyncMock(return_value=mock_result)
                mock_analyzer_cls.return_value = mock_analyzer

                client = TestClient(app)
                params = [("reference_batches", rid) for rid in ref_ids]
                resp = client.get(
                    f"{API_URL}/{target_id}/comparison",
                    params=params,
                    headers=_auth_headers(),
                )

                assert resp.status_code == 200, (
                    f"Expected 200, got {resp.status_code}: {resp.text}"
                )

                body = resp.json()
                assert body["success"] is True

                data = body["data"]
                assert data["reference_batches"] == ref_ids, (
                    f"Expected reference_batches={ref_ids}, got {data['reference_batches']}"
                )
        finally:
            app.dependency_overrides.pop(get_db, None)


# ---------------------------------------------------------------------------
# Property 10: Comparison response completeness
# ---------------------------------------------------------------------------

@pytest.mark.property
class TestComparisonResponseCompleteness:
    """Property 10 — response includes aligned_timeseries, deviation_scores,
    reference_batches, alignment_method.

    **Validates: Requirements 4.1, 4.4**
    """

    @settings(max_examples=50, deadline=None)
    @given(
        target_id=_batch_id_st,
        ref_ids=_reference_ids_st,
    )
    def test_response_contains_all_required_fields(
        self,
        target_id: str,
        ref_ids: list[str],
    ):
        """Every successful comparison response contains all required fields with correct types."""
        from fastapi.testclient import TestClient

        ref_ids = [rid for rid in ref_ids if rid != target_id]
        if not ref_ids:
            ref_ids = ["REF-FALLBACK-002"]

        batch_obj = _make_batch_obj(target_id)
        mock_session = _build_mock_db(batch_obj)
        app.dependency_overrides[get_db] = _override_db(mock_session)

        all_batch_ids = [target_id] + ref_ids
        mock_result = _make_comparison_result(all_batch_ids, ref_ids[0])

        try:
            with patch("src.api.v1.bioprocess.BatchAnalyzer") as mock_analyzer_cls:
                mock_analyzer = AsyncMock()
                mock_analyzer.compare_batches = AsyncMock(return_value=mock_result)
                mock_analyzer_cls.return_value = mock_analyzer

                client = TestClient(app)
                params = [("reference_batches", rid) for rid in ref_ids]
                resp = client.get(
                    f"{API_URL}/{target_id}/comparison",
                    params=params,
                    headers=_auth_headers(),
                )

                assert resp.status_code == 200, (
                    f"Expected 200, got {resp.status_code}: {resp.text}"
                )

                body = resp.json()
                assert body["success"] is True

                data = body["data"]

                # All required fields present
                required_fields = [
                    "batch_id",
                    "reference_batches",
                    "aligned_timeseries",
                    "deviation_scores",
                    "alignment_method",
                ]
                for field in required_fields:
                    assert field in data, f"Missing required field '{field}' in response"

                # batch_id matches the target
                assert data["batch_id"] == target_id

                # Type checks
                assert isinstance(data["reference_batches"], list), (
                    f"reference_batches should be list, got {type(data['reference_batches'])}"
                )
                assert isinstance(data["aligned_timeseries"], dict), (
                    f"aligned_timeseries should be dict, got {type(data['aligned_timeseries'])}"
                )
                assert isinstance(data["deviation_scores"], dict), (
                    f"deviation_scores should be dict, got {type(data['deviation_scores'])}"
                )
                assert isinstance(data["alignment_method"], str), (
                    f"alignment_method should be str, got {type(data['alignment_method'])}"
                )
                assert len(data["alignment_method"]) > 0, "alignment_method should be non-empty"
        finally:
            app.dependency_overrides.pop(get_db, None)
