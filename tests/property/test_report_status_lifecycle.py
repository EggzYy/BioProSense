"""Property-based tests for report status lifecycle.

**Property 5: Report Status Lifecycle**

Uses Hypothesis to generate random sequences of status transitions and
verifies that only the forward path
``generating → generated → analyst_signed → approved`` succeeds,
backward transitions are rejected, and ``failed`` is terminal and
reachable only from ``generating``.

**Validates: Requirements 3.1, 3.2, 3.3, 3.4, 4.1, 4.2, 4.3**
"""

from __future__ import annotations

import pytest
from hypothesis import given, settings, strategies as st

from src.models.reporting import ReportStatus
from src.modules.bioprocess.reporting.signature_service import (
    _VALID_TRANSITIONS,
    validate_status_transition,
)

ALL_STATUSES = list(ReportStatus)

# The single valid forward chain (excluding the generating→failed branch)
FORWARD_CHAIN = [
    ReportStatus.GENERATING,
    ReportStatus.GENERATED,
    ReportStatus.ANALYST_SIGNED,
    ReportStatus.APPROVED,
]

TERMINAL_STATUSES = {ReportStatus.APPROVED, ReportStatus.FAILED}

status_st = st.sampled_from(ALL_STATUSES)


@pytest.mark.property
class TestReportStatusLifecycle:
    """Property 5 — Report status lifecycle invariants.

    **Validates: Requirements 3.1, 3.2, 3.3, 3.4, 4.1, 4.2, 4.3**
    """

    # ---- forward chain always valid ----

    def test_forward_chain_all_valid(self):
        """The canonical forward path must be accepted at every step."""
        for i in range(len(FORWARD_CHAIN) - 1):
            current, target = FORWARD_CHAIN[i], FORWARD_CHAIN[i + 1]
            assert validate_status_transition(current, target), (
                f"Forward transition {current} → {target} should be valid"
            )

    def test_generating_to_failed_valid(self):
        """``failed`` is reachable from ``generating``."""
        assert validate_status_transition(ReportStatus.GENERATING, ReportStatus.FAILED)

    # ---- backward transitions always rejected ----

    @settings(max_examples=50)
    @given(current=status_st, target=status_st)
    def test_backward_transitions_rejected(self, current: ReportStatus, target: ReportStatus):
        """Any transition going backward in the chain must be rejected."""
        if current in FORWARD_CHAIN and target in FORWARD_CHAIN:
            ci = FORWARD_CHAIN.index(current)
            ti = FORWARD_CHAIN.index(target)
            if ti < ci:
                assert not validate_status_transition(current, target), (
                    f"Backward transition {current} → {target} should be rejected"
                )

    # ---- terminal statuses have no outgoing transitions ----

    @settings(max_examples=30)
    @given(target=status_st)
    def test_terminal_statuses_have_no_outgoing(self, target: ReportStatus):
        """``approved`` and ``failed`` are terminal — no transitions out."""
        for terminal in TERMINAL_STATUSES:
            assert not validate_status_transition(terminal, target), (
                f"Terminal status {terminal} should not transition to {target}"
            )

    # ---- failed only reachable from generating ----

    @settings(max_examples=30)
    @given(current=status_st)
    def test_failed_only_from_generating(self, current: ReportStatus):
        """``failed`` is reachable only from ``generating``."""
        result = validate_status_transition(current, ReportStatus.FAILED)
        if current == ReportStatus.GENERATING:
            assert result
        else:
            assert not result

    # ---- random pair coverage ----

    @settings(max_examples=100)
    @given(current=status_st, target=status_st)
    def test_transition_matches_allowed_set(self, current: ReportStatus, target: ReportStatus):
        """validate_status_transition agrees with the _VALID_TRANSITIONS map."""
        expected = target in _VALID_TRANSITIONS.get(current, set())
        assert validate_status_transition(current, target) == expected
