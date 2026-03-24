"""Property-based test for MissingGreenlet bug condition exploration.

**Property 1: Fault Condition** — _report_to_response raises MissingGreenlet
when report.signatures has NOT been eagerly loaded.

This test encodes the EXPECTED behaviour: _report_to_response should return a
valid dict with a ``signatures`` list.  On UNFIXED code the property will FAIL
because accessing the lazy relationship triggers MissingGreenlet, confirming
the bug exists.

**Validates: Requirements 1.1, 1.2, 1.3, 1.4**
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from hypothesis import given, settings, strategies as st
from sqlalchemy.exc import MissingGreenlet

from src.api.v1.reports import _report_to_response
from src.models.reporting import ReportStatus, ReportType


# ---------------------------------------------------------------------------
# Strategies
# ---------------------------------------------------------------------------

_report_type_st = st.sampled_from(list(ReportType))
_report_status_st = st.sampled_from(list(ReportStatus))
_report_id_st = st.uuids().map(str)

_batch_id_st = st.one_of(
    st.none(),
    st.text(
        alphabet=st.characters(whitelist_categories=("L", "N"), whitelist_characters="-"),
        min_size=1,
        max_size=50,
    ).map(lambda s: s.strip() or "B-1"),
)

_title_st = st.text(min_size=1, max_size=200).map(lambda s: s.strip() or "Report")

_file_path_st = st.text(min_size=1, max_size=100).map(
    lambda s: f"/tmp/reports/{s.strip() or 'report'}.pdf"
)

_checksum_st = st.text(alphabet="0123456789abcdef", min_size=64, max_size=64)

_generated_by_st = st.one_of(st.none(), st.just("system"), st.just("test-analyst"))

_generated_at_st = st.datetimes(
    min_value=datetime(2020, 1, 1),
    max_value=datetime(2026, 12, 31),
    timezones=st.just(timezone.utc),
)


# ---------------------------------------------------------------------------
# Proxy that simulates unloaded lazy relationship
# ---------------------------------------------------------------------------


class _UnloadedSignaturesProxy:
    """Report-like object whose ``.signatures`` raises MissingGreenlet.

    Simulates a ReportRecord fetched without ``selectinload`` — the exact
    condition that triggers the bug in async SQLAlchemy.
    """

    def __init__(self, **kwargs):
        for k, v in kwargs.items():
            if k == "signatures":
                continue
            object.__setattr__(self, k, v)

    def __getattr__(self, name: str):
        if name == "signatures":
            raise MissingGreenlet(
                "greenlet_spawn has not been called; can't call await_only() "
                "here. Was IO attempted in an unexpected place?"
            )
        raise AttributeError(name)


def _make_unloaded_report(
    report_id: str,
    report_type: str,
    batch_id: str | None,
    title: str,
    status: str,
    file_path: str,
    file_checksum: str,
    generated_by: str | None,
    generated_at: datetime,
) -> _UnloadedSignaturesProxy:
    """Build a report-like object whose .signatures raises MissingGreenlet."""
    return _UnloadedSignaturesProxy(
        id=report_id,
        report_type=report_type,
        batch_id=batch_id,
        title=title,
        status=status,
        file_path=file_path,
        file_checksum=file_checksum,
        generated_by=generated_by,
        generated_at=generated_at,
    )


# ---------------------------------------------------------------------------
# Property 1: Fault Condition — MissingGreenlet on Unloaded Signatures
# ---------------------------------------------------------------------------


@pytest.mark.property
class TestReportGreenletFaultCondition:
    """Property 1 — _report_to_response should return a valid dict with a
    signatures list for ANY ReportRecord, even when signatures were not eagerly
    loaded.

    On UNFIXED code this property FAILS because accessing the unloaded
    relationship raises MissingGreenlet, confirming the bug.
    """

    @settings(max_examples=50, deadline=None)
    @given(
        report_id=_report_id_st,
        report_type=_report_type_st,
        batch_id=_batch_id_st,
        title=_title_st,
        status=_report_status_st,
        file_path=_file_path_st,
        file_checksum=_checksum_st,
        generated_by=_generated_by_st,
        generated_at=_generated_at_st,
    )
    def test_report_to_response_returns_valid_dict_with_signatures(
        self,
        report_id: str,
        report_type: str,
        batch_id: str | None,
        title: str,
        status: str,
        file_path: str,
        file_checksum: str,
        generated_by: str | None,
        generated_at: datetime,
    ):
        """For any ReportRecord with unloaded signatures,
        _report_to_response SHOULD return a valid dict with a signatures list.

        On unfixed code this raises MissingGreenlet — confirming the bug
        condition: report.signatures NOT eagerly loaded AND
        _report_to_response accesses report.signatures.
        """
        report = _make_unloaded_report(
            report_id=report_id,
            report_type=report_type,
            batch_id=batch_id,
            title=title,
            status=status,
            file_path=file_path,
            file_checksum=file_checksum,
            generated_by=generated_by,
            generated_at=generated_at,
        )

        # Expected behaviour: returns a valid dict with a signatures list.
        # On unfixed code: raises MissingGreenletError (test FAILS).
        result = _report_to_response(report)

        assert isinstance(result, dict), "Expected a dict response"
        assert "signatures" in result, "Response must contain 'signatures' key"
        assert isinstance(result["signatures"], list), "signatures must be a list"
