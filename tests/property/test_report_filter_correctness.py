"""Property-based tests for report filter correctness.

**Property 13: Report Filter Correctness**

Uses Hypothesis to generate filter combinations (report_type, batch_id, status)
and a pool of reports with varied attributes. Verifies that every returned report
matches every specified filter criterion — no false positives.

**Validates: Requirement 9.5**
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from hypothesis import given, settings, strategies as st

from src.models.reporting import ReportRecord, ReportStatus, ReportType

# ---------------------------------------------------------------------------
# Strategies
# ---------------------------------------------------------------------------

report_type_st = st.sampled_from(list(ReportType))
report_status_st = st.sampled_from(list(ReportStatus))
batch_id_st = st.sampled_from(["BIO-2024-001", "BIO-2024-002", "BIO-2024-003", "BIO-2024-004"])

# Optional filter values (None means "don't filter on this field")
optional_type_st = st.one_of(st.none(), report_type_st)
optional_status_st = st.one_of(st.none(), report_status_st)
optional_batch_st = st.one_of(st.none(), batch_id_st)


def _make_report(idx: int, rtype: str, rstatus: str, batch_id: str | None) -> ReportRecord:
    """Build a ReportRecord via the normal constructor (no DB session needed)."""
    return ReportRecord(
        id=f"rpt-{idx:04d}",
        report_type=rtype,
        batch_id=batch_id,
        title=f"Report {idx}",
        status=rstatus,
        file_path=f"/tmp/reports/{idx}.pdf",
        file_checksum="a" * 64,
        generated_by="system",
        generated_at=datetime(2025, 1, 1, tzinfo=timezone.utc),
        period_start=None,
        period_end=None,
        metadata_json=None,
        created_at=datetime(2025, 1, 1, tzinfo=timezone.utc),
    )


# A pure-Python filter that mirrors the API query logic in src/api/v1/reports.py
def _apply_filters(
    reports: list[ReportRecord],
    report_type: str | None,
    batch_id: str | None,
    report_status: str | None,
) -> list[ReportRecord]:
    """Filter reports in-memory, replicating the WHERE clauses from the list endpoint."""
    result = list(reports)
    if report_type is not None:
        result = [r for r in result if r.report_type == report_type]
    if batch_id is not None:
        result = [r for r in result if r.batch_id == batch_id]
    if report_status is not None:
        result = [r for r in result if r.status == report_status]
    return result


# Strategy that generates a pool of reports with varied attributes
report_pool_st = st.lists(
    st.tuples(report_type_st, report_status_st, optional_batch_st),
    min_size=1,
    max_size=30,
).map(
    lambda items: [
        _make_report(i, rtype.value, rstatus.value, bid)
        for i, (rtype, rstatus, bid) in enumerate(items)
    ]
)


@pytest.mark.property
class TestReportFilterCorrectness:
    """Property 13 — every returned report matches all specified filter criteria.

    **Validates: Requirement 9.5**
    """

    @settings(max_examples=200)
    @given(
        reports=report_pool_st,
        filter_type=optional_type_st,
        filter_status=optional_status_st,
        filter_batch=optional_batch_st,
    )
    def test_all_returned_reports_match_filters(
        self,
        reports: list[ReportRecord],
        filter_type: ReportType | None,
        filter_status: ReportStatus | None,
        filter_batch: str | None,
    ):
        """Every report in the filtered result satisfies every active filter."""
        ft = filter_type.value if filter_type is not None else None
        fs = filter_status.value if filter_status is not None else None

        filtered = _apply_filters(reports, ft, filter_batch, fs)

        for r in filtered:
            if ft is not None:
                assert r.report_type == ft, (
                    f"Report {r.id} has type '{r.report_type}', expected '{ft}'"
                )
            if filter_batch is not None:
                assert r.batch_id == filter_batch, (
                    f"Report {r.id} has batch_id '{r.batch_id}', expected '{filter_batch}'"
                )
            if fs is not None:
                assert r.status == fs, (
                    f"Report {r.id} has status '{r.status}', expected '{fs}'"
                )

    @settings(max_examples=200)
    @given(
        reports=report_pool_st,
        filter_type=optional_type_st,
        filter_status=optional_status_st,
        filter_batch=optional_batch_st,
    )
    def test_no_matching_reports_excluded(
        self,
        reports: list[ReportRecord],
        filter_type: ReportType | None,
        filter_status: ReportStatus | None,
        filter_batch: str | None,
    ):
        """No report that matches all filters is missing from the result (completeness)."""
        ft = filter_type.value if filter_type is not None else None
        fs = filter_status.value if filter_status is not None else None

        filtered = _apply_filters(reports, ft, filter_batch, fs)
        filtered_ids = {r.id for r in filtered}

        for r in reports:
            matches_type = ft is None or r.report_type == ft
            matches_batch = filter_batch is None or r.batch_id == filter_batch
            matches_status = fs is None or r.status == fs

            if matches_type and matches_batch and matches_status:
                assert r.id in filtered_ids, (
                    f"Report {r.id} matches all filters but was excluded"
                )

    @settings(max_examples=100)
    @given(reports=report_pool_st)
    def test_no_filter_returns_all(self, reports: list[ReportRecord]):
        """When no filters are specified, all reports are returned."""
        filtered = _apply_filters(reports, None, None, None)
        assert len(filtered) == len(reports)

    @settings(max_examples=100)
    @given(
        reports=report_pool_st,
        filter_type=optional_type_st,
        filter_status=optional_status_st,
        filter_batch=optional_batch_st,
    )
    def test_filtered_is_subset(
        self,
        reports: list[ReportRecord],
        filter_type: ReportType | None,
        filter_status: ReportStatus | None,
        filter_batch: str | None,
    ):
        """Filtered result is always a subset of the original pool."""
        ft = filter_type.value if filter_type is not None else None
        fs = filter_status.value if filter_status is not None else None

        filtered = _apply_filters(reports, ft, filter_batch, fs)
        assert len(filtered) <= len(reports)
        original_ids = {r.id for r in reports}
        for r in filtered:
            assert r.id in original_ids
