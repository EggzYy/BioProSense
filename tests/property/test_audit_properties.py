"""Property-based tests for audit trail immutability.

**Property 9: Audit Trail Immutability**
**Validates: Requirements 2.10, 3.10, 5.15, 6.10, 8.1-8.8**

This module uses hypothesis to verify that:
1. Every analytics operation creates exactly one audit entry
2. Audit entries are immutable (no UPDATE or DELETE operations)
3. All required fields are present in audit entries
"""

import pytest
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch
from hypothesis import given, strategies as st, settings, assume
from sqlalchemy import select

from src.core.audit import AuditLog, AuditLogger
from src.modules.bioprocess.analytics.batch_analyzer import BatchAnalyzer
from src.modules.bioprocess.analytics.spc import SPCChartGenerator
from src.modules.bioprocess.analytics.correlation import CorrelationAnalyzer


# ---------------------------------------------------------------------------
# Hypothesis strategies for generating audit log data
# ---------------------------------------------------------------------------

# Valid action types from the spec
VALID_ACTIONS = [
    "batch_comparison",
    "golden_batch_identification",
    "multivariate_analysis",
    "spc_chart_generation",
    "correlation_analysis",
    "deviation_score_calculation",
]

# Valid entity types from the spec
VALID_ENTITY_TYPES = ["batch", "analysis", "report", "model_prediction"]


@st.composite
def audit_entry_data(draw):
    """Generate valid audit entry data."""
    action = draw(st.sampled_from(VALID_ACTIONS))
    entity_type = draw(st.sampled_from(VALID_ENTITY_TYPES))
    
    # Generate batch ID in format [A-Z]{3}-\d{4}-\d{3}
    entity_id = f"BIO-{draw(st.integers(min_value=2020, max_value=2030))}-{draw(st.integers(min_value=1, max_value=999)):03d}"
    
    # Optional user_id
    user_id = draw(st.one_of(
        st.none(),
        st.text(min_size=1, max_size=50, alphabet=st.characters(whitelist_categories=('Lu', 'Ll', 'Nd', 'Pd')))
    ))
    
    # Optional IP address (simplified - just use a simple pattern)
    ip_address = draw(st.one_of(
        st.none(),
        st.just("192.168.1.100"),
        st.just("10.0.0.50"),
        st.just("172.16.0.1"),
    ))
    
    # Generate JSON-serializable details
    details = draw(st.one_of(
        st.none(),
        st.dictionaries(
            keys=st.text(min_size=1, max_size=20, alphabet=st.characters(whitelist_categories=('Lu', 'Ll'))),
            values=st.one_of(
                st.text(max_size=50),
                st.integers(),
                st.floats(allow_nan=False, allow_infinity=False),
                st.booleans(),
                st.none(),
            ),
            min_size=0,
            max_size=5,
        )
    ))
    
    return {
        "action": action,
        "entity_type": entity_type,
        "entity_id": entity_id,
        "user_id": user_id,
        "ip_address": ip_address,
        "details": details,
    }


# ---------------------------------------------------------------------------
# Property 9: Audit Trail Immutability
# Validates: Requirements 2.10, 3.10, 5.15, 6.10, 8.1-8.8
# ---------------------------------------------------------------------------

@settings(max_examples=50, deadline=None)
@given(entry_data=audit_entry_data())
@pytest.mark.asyncio
async def test_audit_entry_creation_has_all_required_fields(entry_data):
    """
    **Property 9.1: Audit Entry Completeness**
    **Validates: Requirements 8.1, 8.2, 8.3, 8.4, 8.5, 8.6, 8.7**
    
    Every audit entry must have all required fields:
    - event_time (UTC timestamp)
    - action (operation type)
    - entity_type (type of entity)
    - entity_id (identifier)
    - user_id (optional but field exists)
    - details (optional but field exists)
    - ip_address (optional but field exists)
    
    ∀ operation:
        entry = create_audit_entry(operation)
        ⟹ entry.event_time is not None
        ∧ entry.action is not None
        ∧ entry.entity_type is not None
        ∧ entry.entity_id is not None
        ∧ hasattr(entry, 'user_id')
        ∧ hasattr(entry, 'details')
        ∧ hasattr(entry, 'ip_address')
    """
    # Arrange
    mock_session = AsyncMock()
    mock_session.add = MagicMock()
    mock_session.flush = AsyncMock()
    
    audit_logger = AuditLogger(mock_session)
    
    # Act
    entry = await audit_logger.create_entry(**entry_data)
    
    # Assert - Required fields are present and non-null
    assert entry.event_time is not None, "event_time must not be None"
    assert entry.action is not None, "action must not be None"
    assert entry.entity_type is not None, "entity_type must not be None"
    assert entry.entity_id is not None, "entity_id must not be None"
    
    # Assert - Optional fields exist (may be None)
    assert hasattr(entry, 'user_id'), "entry must have user_id field"
    assert hasattr(entry, 'details'), "entry must have details field"
    assert hasattr(entry, 'ip_address'), "entry must have ip_address field"
    
    # Assert - event_time is UTC timezone-aware
    assert entry.event_time.tzinfo == timezone.utc, "event_time must be UTC"
    
    # Assert - Values match input
    assert entry.action == entry_data["action"]
    assert entry.entity_type == entry_data["entity_type"]
    assert entry.entity_id == entry_data["entity_id"]
    assert entry.user_id == entry_data["user_id"]
    assert entry.ip_address == entry_data["ip_address"]
    assert entry.details == entry_data["details"]
    
    # Assert - Database operations called
    mock_session.add.assert_called_once()
    mock_session.flush.assert_called_once()


@settings(max_examples=30, deadline=None)
@given(
    entry_data1=audit_entry_data(),
    entry_data2=audit_entry_data(),
)
@pytest.mark.asyncio
async def test_multiple_operations_create_multiple_audit_entries(entry_data1, entry_data2):
    """
    **Property 9.2: One Entry Per Operation**
    **Validates: Requirements 8.1, 8.8**
    
    Each operation creates exactly one audit entry.
    Multiple operations create multiple distinct entries.
    
    ∀ operation1, operation2:
        initial_count = count_audit_entries()
        execute(operation1)
        mid_count = count_audit_entries()
        execute(operation2)
        final_count = count_audit_entries()
        ⟹ mid_count == initial_count + 1
        ∧ final_count == initial_count + 2
    """
    # Arrange
    mock_session = AsyncMock()
    add_calls = []
    
    def track_add(entry):
        add_calls.append(entry)
    
    mock_session.add = MagicMock(side_effect=track_add)
    mock_session.flush = AsyncMock()
    
    audit_logger = AuditLogger(mock_session)
    
    # Act - Create first entry
    initial_count = len(add_calls)
    entry1 = await audit_logger.create_entry(**entry_data1)
    mid_count = len(add_calls)
    
    # Act - Create second entry
    entry2 = await audit_logger.create_entry(**entry_data2)
    final_count = len(add_calls)
    
    # Assert - Each operation created exactly one entry
    assert mid_count == initial_count + 1, "First operation should create exactly one entry"
    assert final_count == initial_count + 2, "Second operation should create exactly one entry"
    
    # Assert - Entries are distinct
    assert entry1 is not entry2, "Entries should be distinct objects"
    
    # Assert - Both entries have required fields
    assert entry1.action is not None
    assert entry2.action is not None
    assert entry1.entity_id is not None
    assert entry2.entity_id is not None


@settings(max_examples=20, deadline=None)
@given(entry_data=audit_entry_data())
@pytest.mark.asyncio
async def test_audit_entry_timestamps_are_sequential(entry_data):
    """
    **Property 9.3: Timestamp Ordering**
    **Validates: Requirements 8.2**
    
    Audit entries created sequentially have non-decreasing timestamps.
    
    ∀ operation1, operation2 where operation1 executed before operation2:
        entry1 = create_audit_entry(operation1)
        entry2 = create_audit_entry(operation2)
        ⟹ entry1.event_time <= entry2.event_time
    """
    # Arrange
    mock_session = AsyncMock()
    mock_session.add = MagicMock()
    mock_session.flush = AsyncMock()
    
    audit_logger = AuditLogger(mock_session)
    
    # Act - Create two entries sequentially
    entry1 = await audit_logger.create_entry(**entry_data)
    
    # Modify entry_data slightly for second entry
    entry_data2 = entry_data.copy()
    entry_data2["entity_id"] = f"BIO-2024-999"
    
    entry2 = await audit_logger.create_entry(**entry_data2)
    
    # Assert - Timestamps are non-decreasing
    assert entry1.event_time <= entry2.event_time, (
        f"Timestamps should be non-decreasing: "
        f"{entry1.event_time} should be <= {entry2.event_time}"
    )


@settings(max_examples=20, deadline=None)
@given(entry_data=audit_entry_data())
@pytest.mark.asyncio
async def test_audit_entry_action_is_valid(entry_data):
    """
    **Property 9.4: Valid Action Types**
    **Validates: Requirements 8.4**
    
    All audit entries have valid action types from the allowed vocabulary.
    
    ∀ entry ∈ audit_log:
        entry.action ∈ VALID_ACTIONS
    """
    # Arrange
    mock_session = AsyncMock()
    mock_session.add = MagicMock()
    mock_session.flush = AsyncMock()
    
    audit_logger = AuditLogger(mock_session)
    
    # Act
    entry = await audit_logger.create_entry(**entry_data)
    
    # Assert - Action is from valid vocabulary
    assert entry.action in VALID_ACTIONS, (
        f"Action '{entry.action}' is not in valid action vocabulary: {VALID_ACTIONS}"
    )


@settings(max_examples=20, deadline=None)
@given(entry_data=audit_entry_data())
@pytest.mark.asyncio
async def test_audit_entry_entity_type_is_valid(entry_data):
    """
    **Property 9.5: Valid Entity Types**
    **Validates: Requirements 8.5**
    
    All audit entries have valid entity types from the allowed vocabulary.
    
    ∀ entry ∈ audit_log:
        entry.entity_type ∈ VALID_ENTITY_TYPES
    """
    # Arrange
    mock_session = AsyncMock()
    mock_session.add = MagicMock()
    mock_session.flush = AsyncMock()
    
    audit_logger = AuditLogger(mock_session)
    
    # Act
    entry = await audit_logger.create_entry(**entry_data)
    
    # Assert - Entity type is from valid vocabulary
    assert entry.entity_type in VALID_ENTITY_TYPES, (
        f"Entity type '{entry.entity_type}' is not in valid entity type vocabulary: {VALID_ENTITY_TYPES}"
    )


@settings(max_examples=20, deadline=None)
@given(entry_data=audit_entry_data())
@pytest.mark.asyncio
async def test_audit_entry_details_are_json_serializable(entry_data):
    """
    **Property 9.6: JSON Serialization**
    **Validates: Requirements 8.6**
    
    All audit entry details are JSON-serializable for GMP compliance.
    
    ∀ entry ∈ audit_log:
        entry.details is None ∨ is_json_serializable(entry.details)
    """
    # Arrange
    mock_session = AsyncMock()
    mock_session.add = MagicMock()
    mock_session.flush = AsyncMock()
    
    audit_logger = AuditLogger(mock_session)
    
    # Act
    entry = await audit_logger.create_entry(**entry_data)
    
    # Assert - Details are None or JSON-serializable
    if entry.details is not None:
        import json
        try:
            json_str = json.dumps(entry.details)
            reconstructed = json.loads(json_str)
            assert reconstructed == entry.details, "Details should round-trip through JSON"
        except (TypeError, ValueError) as e:
            pytest.fail(f"Details are not JSON-serializable: {e}")


@settings(max_examples=20, deadline=None)
@given(entry_data=audit_entry_data())
@pytest.mark.asyncio
async def test_audit_entry_immutability_no_update_allowed(entry_data):
    """
    **Property 9.7: Immutability - No Updates**
    **Validates: Requirements 8.8**
    
    Audit entries are immutable - no UPDATE operations allowed.
    This test verifies the conceptual immutability by ensuring
    that the audit logger only performs INSERT operations (add + flush).
    
    ∀ entry ∈ audit_log:
        ¬∃ UPDATE operation on entry
    """
    # Arrange
    mock_session = AsyncMock()
    mock_session.add = MagicMock()
    mock_session.flush = AsyncMock()
    
    # Track that no update-like operations are called
    mock_session.merge = MagicMock()
    mock_session.delete = MagicMock()
    
    audit_logger = AuditLogger(mock_session)
    
    # Act
    entry = await audit_logger.create_entry(**entry_data)
    
    # Assert - Only add and flush were called (INSERT operations)
    mock_session.add.assert_called_once()
    mock_session.flush.assert_called_once()
    
    # Assert - No update or delete operations
    mock_session.merge.assert_not_called()
    mock_session.delete.assert_not_called()


@settings(max_examples=10, deadline=None)
@given(
    action=st.sampled_from(VALID_ACTIONS),
    n_operations=st.integers(min_value=1, max_value=5),
)
@pytest.mark.asyncio
async def test_multiple_operations_of_same_type_create_distinct_entries(action, n_operations):
    """
    **Property 9.8: Distinct Entries for Repeated Operations**
    **Validates: Requirements 8.1, 8.2**
    
    Multiple operations of the same type create distinct audit entries
    with different timestamps.
    
    ∀ action_type, n:
        entries = [create_audit_entry(action_type) for _ in range(n)]
        ⟹ len(entries) == n
        ∧ all entries have distinct event_time values (or very close)
    """
    # Arrange
    mock_session = AsyncMock()
    add_calls = []
    
    def track_add(entry):
        add_calls.append(entry)
    
    mock_session.add = MagicMock(side_effect=track_add)
    mock_session.flush = AsyncMock()
    
    audit_logger = AuditLogger(mock_session)
    
    # Act - Create multiple entries of the same action type
    entries = []
    for i in range(n_operations):
        entry = await audit_logger.create_entry(
            action=action,
            entity_type="batch",
            entity_id=f"BIO-2024-{i:03d}",
        )
        entries.append(entry)
    
    # Assert - Correct number of entries created
    assert len(entries) == n_operations, f"Should create {n_operations} entries"
    assert len(add_calls) == n_operations, f"Should call add() {n_operations} times"
    
    # Assert - All entries have the same action
    for entry in entries:
        assert entry.action == action
    
    # Assert - All entries have distinct entity_ids
    entity_ids = [entry.entity_id for entry in entries]
    assert len(set(entity_ids)) == n_operations, "All entries should have distinct entity_ids"
    
    # Assert - All entries have timestamps (may be very close but should exist)
    for entry in entries:
        assert entry.event_time is not None
        assert entry.event_time.tzinfo == timezone.utc
