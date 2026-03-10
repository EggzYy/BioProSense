"""Property-based tests for POST /api/v1/bioprocess/batches/{batch_id}/classify-impurity.

**Property 17: Impurity classification response completeness** — classification
    in {"accept","reject"}, confidence in [0,1], impurity_predictions dict present.

**Validates: Requirements 11.1, 11.4**
"""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from hypothesis import given, settings, strategies as st

from src.core.auth import create_access_token
from src.core.database import get_db
from src.main import app

# ---------------------------------------------------------------------------
# Constants & helpers
# ---------------------------------------------------------------------------

API_URL = "/api/v1/bioprocess/batches"

# Hypothesis strategies
_valid_prediction_day_st = st.integers(min_value=1, max_value=14)
_classification_st = st.sampled_from(["accept", "reject"])
_confidence_st = st.floats(min_value=0.0, max_value=1.0, allow_nan=False, allow_infinity=False)


def _analyst_headers() -> dict[str, str]:
    token = create_access_token(data={"sub": "test-analyst", "roles": ["reader", "analyst"]})
    return {"Authorization": f"Bearer {token}"}


def _make_batch_obj(batch_id: str = "BATCH-IMP-001") -> SimpleNamespace:
    return SimpleNamespace(
        batch_id=batch_id,
        product="mAb-A",
        facility="Site-Alpha",
        start_date=datetime(2024, 1, 1, tzinfo=timezone.utc),
        end_date=None,
        bioreactor_id="BR-2000L-01",
        scale_liters=2000.0,
        final_titer_g_l=None,
        final_viability_pct=None,
        quality_status="pending",
        created_at=datetime(2024, 1, 1, tzinfo=timezone.utc),
    )


MOCK_FEATURE_VECTOR = SimpleNamespace(
    batch_id="BATCH-IMP-001",
    prediction_day=7,
    features={"pH_mean": 7.0, "DO_mean": 42.0, "temperature_mean": 37.0},
    feature_names=["pH_mean", "DO_mean", "temperature_mean"],
    timestamp=datetime.now(timezone.utc),
)


def _make_classify_result(classification: str, confidence: float) -> dict:
    """Build a mock result dict matching ImpurityClassifier.classify() output."""
    return {
        "classification": classification,
        "confidence": confidence,
        "impurity_predictions": {
            "HCP": 0.12,
            "DNA": 0.05,
            "Aggregates": 0.08,
        },
        "model_version": "2.1.0",
    }


def _build_mock_db(batch_obj):
    """Build a mock async session for classify_impurity."""
    session = AsyncMock()
    session.get = AsyncMock(return_value=batch_obj)
    session.commit = AsyncMock()
    session.flush = AsyncMock()
    session.add = MagicMock()
    session.close = AsyncMock()
    return session


def _override_db(session):
    async def _get_db_override():
        yield session
    return _get_db_override


# ---------------------------------------------------------------------------
# Property 17: Impurity classification response completeness
# ---------------------------------------------------------------------------

@pytest.mark.property
class TestImpurityClassificationResponseCompleteness:
    """Property 17 — classification in {"accept","reject"}, confidence in [0,1],
    impurity_predictions dict present.

    **Validates: Requirements 11.1, 11.4**
    """

    @settings(max_examples=50, deadline=None)
    @given(
        prediction_day=_valid_prediction_day_st,
        classification=_classification_st,
        confidence=_confidence_st,
    )
    def test_response_contains_all_required_fields(
        self,
        prediction_day: int,
        classification: str,
        confidence: float,
    ):
        """For any valid prediction_day, classification, and confidence, a successful
        impurity classification response contains all required fields with correct types."""
        from fastapi.testclient import TestClient

        batch_id = "BATCH-IMP-001"
        batch = _make_batch_obj(batch_id=batch_id)
        mock_session = _build_mock_db(batch)
        app.dependency_overrides[get_db] = _override_db(mock_session)

        classify_result = _make_classify_result(classification, confidence)

        try:
            with (
                patch("src.api.v1.bioprocess.FeatureEngineer") as mock_fe_cls,
                patch("src.api.v1.bioprocess.InputValidator") as mock_iv_cls,
                patch("src.api.v1.bioprocess.ImpurityClassifier") as mock_ic_cls,
                patch("src.api.v1.bioprocess.AuditLogger") as mock_audit_cls,
            ):
                # FeatureEngineer mock
                mock_fe = AsyncMock()
                mock_fe.engineer_features = AsyncMock(return_value=MOCK_FEATURE_VECTOR)
                mock_fe_cls.return_value = mock_fe

                # InputValidator mock
                mock_iv = MagicMock()
                mock_iv.validate_dict = MagicMock(return_value=None)
                mock_iv_cls.return_value = mock_iv

                # ImpurityClassifier mock
                mock_ic = MagicMock()
                mock_ic.classify = MagicMock(return_value=classify_result)
                mock_ic_cls.return_value = mock_ic

                # AuditLogger mock
                mock_audit = AsyncMock()
                mock_audit.create_entry = AsyncMock()
                mock_audit_cls.return_value = mock_audit

                client = TestClient(app)
                resp = client.post(
                    f"{API_URL}/{batch_id}/classify-impurity",
                    json={
                        "batch_id": batch_id,
                        "prediction_day": prediction_day,
                    },
                    headers=_analyst_headers(),
                )

                assert resp.status_code == 200, (
                    f"Expected 200, got {resp.status_code}: {resp.text}"
                )

                body = resp.json()
                assert body["success"] is True
                data = body["data"]

                # classification must be in {"accept", "reject"}
                assert data["classification"] in {"accept", "reject"}, (
                    f"classification should be 'accept' or 'reject', got {data['classification']!r}"
                )
                assert data["classification"] == classification

                # confidence must be a float in [0, 1]
                assert isinstance(data["confidence"], (int, float)), (
                    f"confidence should be numeric, got {type(data['confidence'])}"
                )
                assert 0.0 <= data["confidence"] <= 1.0, (
                    f"confidence should be in [0, 1], got {data['confidence']}"
                )

                # impurity_predictions must be a dict
                assert isinstance(data["impurity_predictions"], dict), (
                    f"impurity_predictions should be dict, got {type(data['impurity_predictions'])}"
                )

                # model_name must be a string
                assert isinstance(data["model_name"], str), (
                    f"model_name should be str, got {type(data['model_name'])}"
                )
                assert data["model_name"] == "ImpurityClassifier"

                # model_version must be a string
                assert isinstance(data["model_version"], str), (
                    f"model_version should be str, got {type(data['model_version'])}"
                )

                # batch_id must match
                assert data["batch_id"] == batch_id

        finally:
            app.dependency_overrides.pop(get_db, None)
