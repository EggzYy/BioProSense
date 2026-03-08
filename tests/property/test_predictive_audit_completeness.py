"""Property-based tests for predictive audit log completeness.

**Property 13: Audit Log Completeness**
**Validates: Requirements 10.1, 10.5, 10.6, 12.5**

For any prediction event, the audit_log entry contains user_id, batch_id,
model_name, model_version, prediction result (JSON), raw input features,
timestamp (UTC), and IP address.
"""

import json
from datetime import timezone
from unittest.mock import AsyncMock, MagicMock

import pytest
from hypothesis import given, settings, strategies as st

from src.modules.bioprocess.models.utils.audit_logger import (
    PredictiveAuditLog,
    PredictiveAuditLogger,
)

# ---------------------------------------------------------------------------
# Hypothesis strategies
# ---------------------------------------------------------------------------

VALID_MODEL_NAMES = [
    "TiterPredictor",
    "ImpurityClassifier",
    "ViabilityTrajectory",
    "DownstreamYield",
]


@st.composite
def user_ids(draw: st.DrawFn) -> str:
    """Non-empty user identifier strings."""
    return draw(
        st.text(
            min_size=1,
            max_size=80,
            alphabet=st.characters(whitelist_categories=("Lu", "Ll", "Nd", "Pd")),
        )
    )


@st.composite
def batch_ids(draw: st.DrawFn) -> str:
    """Batch IDs matching ``[A-Z]{3}-\\d{4}-\\d{3}``."""
    prefix = draw(st.text(min_size=3, max_size=3, alphabet=st.characters(whitelist_categories=("Lu",))))
    year = draw(st.integers(min_value=2020, max_value=2030))
    seq = draw(st.integers(min_value=0, max_value=999))
    return f"{prefix}-{year}-{seq:03d}"


@st.composite
def model_versions(draw: st.DrawFn) -> str:
    """Semantic version strings like ``1.2.3``."""
    major = draw(st.integers(min_value=0, max_value=99))
    minor = draw(st.integers(min_value=0, max_value=99))
    patch = draw(st.integers(min_value=0, max_value=99))
    return f"{major}.{minor}.{patch}"


@st.composite
def json_dicts(draw: st.DrawFn) -> dict:
    """JSON-serialisable dictionaries with safe values."""
    return draw(
        st.dictionaries(
            keys=st.text(
                min_size=1,
                max_size=30,
                alphabet=st.characters(whitelist_categories=("Lu", "Ll", "Nd")),
            ),
            values=st.one_of(
                st.text(max_size=50),
                st.integers(min_value=-10_000, max_value=10_000),
                st.floats(allow_nan=False, allow_infinity=False, min_value=-1e6, max_value=1e6),
                st.booleans(),
            ),
            min_size=1,
            max_size=10,
        )
    )


@st.composite
def ip_addresses(draw: st.DrawFn) -> str | None:
    """Optional IPv4 address strings."""
    return draw(
        st.one_of(
            st.none(),
            st.tuples(
                st.integers(min_value=1, max_value=255),
                st.integers(min_value=0, max_value=255),
                st.integers(min_value=0, max_value=255),
                st.integers(min_value=1, max_value=254),
            ).map(lambda t: f"{t[0]}.{t[1]}.{t[2]}.{t[3]}"),
        )
    )


@st.composite
def prediction_event_data(draw: st.DrawFn) -> dict:
    """Complete prediction event data for ``log_prediction``."""
    return {
        "user_id": draw(user_ids()),
        "batch_id": draw(batch_ids()),
        "model_name": draw(st.sampled_from(VALID_MODEL_NAMES)),
        "model_version": draw(model_versions()),
        "prediction_result": draw(json_dicts()),
        "raw_input_features": draw(json_dicts()),
        "ip_address": draw(ip_addresses()),
    }


# ---------------------------------------------------------------------------
# Property 13: Audit Log Completeness
# Validates: Requirements 10.1, 10.5, 10.6, 12.5
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@settings(max_examples=50, deadline=None)
@given(event=prediction_event_data())
async def test_audit_entry_contains_all_required_fields(event: dict):
    """
    **Property 13: Audit Log Completeness**
    **Validates: Requirements 10.1, 10.5, 10.6, 12.5**

    For any prediction event, the created audit entry contains non-null
    user_id, batch_id, model_name, model_version, prediction_result,
    raw_input_features, a UTC timestamp, and the ip_address field.
    All stored values match the inputs, and JSON payloads round-trip.

    ∀ prediction_event:
        entry = log_prediction(prediction_event)
        ⟹ entry.user_id is not None ∧ entry.user_id == event.user_id
        ∧ entry.batch_id is not None ∧ entry.batch_id == event.batch_id
        ∧ entry.model_name is not None ∧ entry.model_name == event.model_name
        ∧ entry.model_version is not None ∧ entry.model_version == event.model_version
        ∧ entry.prediction_result is not None ∧ is_json(entry.prediction_result)
        ∧ entry.raw_input_features is not None ∧ is_json(entry.raw_input_features)
        ∧ entry.timestamp is not None ∧ entry.timestamp.tzinfo == UTC
        ∧ hasattr(entry, 'ip_address') ∧ entry.ip_address == event.ip_address
    """
    # Arrange — mock db session (INSERT-only)
    mock_session = AsyncMock()
    mock_session.add = MagicMock()
    mock_session.flush = AsyncMock()

    audit_logger = PredictiveAuditLogger(mock_session)

    # Act
    entry: PredictiveAuditLog = await audit_logger.log_prediction(**event)

    # --- Required non-null fields ---
    assert entry.user_id is not None, "user_id must not be None"
    assert entry.batch_id is not None, "batch_id must not be None"
    assert entry.model_name is not None, "model_name must not be None"
    assert entry.model_version is not None, "model_version must not be None"
    assert entry.prediction_result is not None, "prediction_result must not be None"
    assert entry.raw_input_features is not None, "raw_input_features must not be None"
    assert entry.timestamp is not None, "timestamp must not be None"

    # --- ip_address field exists (may be None) ---
    assert hasattr(entry, "ip_address"), "entry must have ip_address field"
    assert entry.ip_address == event["ip_address"], "ip_address must match input"

    # --- Values match inputs ---
    assert entry.user_id == event["user_id"]
    assert entry.batch_id == event["batch_id"]
    assert entry.model_name == event["model_name"]
    assert entry.model_version == event["model_version"]
    assert entry.prediction_result == event["prediction_result"]
    assert entry.raw_input_features == event["raw_input_features"]

    # --- Timestamp is UTC ---
    assert entry.timestamp.tzinfo is not None, "timestamp must be timezone-aware"
    assert entry.timestamp.tzinfo == timezone.utc, "timestamp must be UTC"

    # --- JSON payloads round-trip (Req 10.5 legibility) ---
    pred_json = json.dumps(entry.prediction_result)
    assert json.loads(pred_json) == event["prediction_result"], (
        "prediction_result must round-trip through JSON"
    )

    feat_json = json.dumps(entry.raw_input_features)
    assert json.loads(feat_json) == event["raw_input_features"], (
        "raw_input_features must round-trip through JSON"
    )

    # --- DB INSERT was performed ---
    mock_session.add.assert_called_once()
    mock_session.flush.assert_called_once()
