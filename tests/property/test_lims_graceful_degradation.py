"""Property-based test for LIMS Graceful Degradation (Property 12).

Verifies that when the LIMS client fails, the ReportOrchestrator still
produces a valid PDF report (with placeholder) rather than crashing.

**Validates: Requirement 10.1**
"""

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from hypothesis import given, settings, strategies as st

from src.core.audit import AuditLogger, calculate_checksum
from src.modules.bioprocess.reporting.data_integrity import DataIntegrityVerifier
from src.modules.bioprocess.reporting.orchestrator import ReportOrchestrator
from src.schemas.reporting import VerificationResult

# ---------------------------------------------------------------------------
# Strategies
# ---------------------------------------------------------------------------

batch_ids = st.from_regex(r"[A-Z]{3}-\d{4}-\d{3}", fullmatch=True)
lims_errors = st.sampled_from([
    ConnectionError("LIMS connection refused"),
    TimeoutError("LIMS request timed out"),
    RuntimeError("LIMS HTTP 503"),
    Exception("LIMS unknown error"),
])


def _make_batch(batch_id: str):
    return SimpleNamespace(
        batch_id=batch_id,
        product="mAb-A",
        start_date=datetime(2024, 1, 1, tzinfo=timezone.utc),
        end_date=datetime(2024, 1, 15, tzinfo=timezone.utc),
        facility="Site-Alpha",
        bioreactor_id="BR-2000L-01",
        scale_liters=2000.0,
        final_titer_g_l=4.5,
        final_viability_pct=92.0,
        quality_status="released",
    )


def _make_process_row(batch_id: str, param: str, value: float, ts: datetime):
    row = MagicMock()
    row.batch_id = batch_id
    row.parameter_name = param
    row.parameter_value = value
    row.time = ts
    row.checksum = calculate_checksum(value, ts, batch_id)
    return row


def _build_orchestrator_with_failing_lims(batch_id: str, lims_error: Exception):
    """Build an orchestrator where LIMS client raises the given error."""
    batch = _make_batch(batch_id)
    t1 = datetime(2024, 1, 5, 12, 0, 0, tzinfo=timezone.utc)
    rows = [_make_process_row(batch_id, "pH", 7.2, t1)]

    db = AsyncMock()

    # verify_batch_data query
    verify_result = MagicMock()
    verify_result.scalars.return_value.all.return_value = rows

    # fetch_process_data query
    process_result = MagicMock()
    process_result.scalars.return_value.all.return_value = rows

    db.execute = AsyncMock(side_effect=[verify_result, process_result])
    db.get = AsyncMock(return_value=batch)
    db.add = MagicMock()
    db.flush = AsyncMock()
    db.commit = AsyncMock()

    audit = MagicMock(spec=AuditLogger)
    audit.create_entry = AsyncMock()

    verifier = DataIntegrityVerifier(db, audit)

    # LIMS client that always fails
    lims = AsyncMock()
    lims.fetch_results = AsyncMock(side_effect=lims_error)

    orchestrator = ReportOrchestrator(
        db_session=db,
        audit_logger=audit,
        integrity_verifier=verifier,
        lims_client=lims,
    )
    # Mock PDF generator to avoid kaleido overhead
    orchestrator._batch_gen = MagicMock()
    orchestrator._batch_gen.generate = MagicMock(return_value=b"%PDF-1.4 fake report")
    return orchestrator


# ---------------------------------------------------------------------------
# Property 12: LIMS Graceful Degradation
# ---------------------------------------------------------------------------


@pytest.mark.property
class TestLIMSGracefulDegradation:
    """Property 12: LIMS Graceful Degradation.

    When the LIMS client fails, the orchestrator still produces a valid
    report rather than propagating the error.
    """

    @settings(max_examples=20, deadline=None)
    @given(bid=batch_ids, err=lims_errors)
    @pytest.mark.asyncio
    async def test_lims_failure_still_produces_report(self, bid: str, err: Exception):
        """LIMS failure → report still generated with placeholder.

        **Validates: Requirement 10.1**
        """
        orchestrator = _build_orchestrator_with_failing_lims(bid, err)

        with patch("src.modules.bioprocess.reporting.orchestrator.os.makedirs"), \
             patch("src.modules.bioprocess.reporting.orchestrator.Path.write_bytes"):
            report = await orchestrator.generate_batch_report(bid, user_id="analyst1")

        assert report is not None
        assert report.status == "generated"
        assert report.batch_id == bid
        assert len(report.file_checksum) == 64

        # The batch generator was called (report was produced despite LIMS failure)
        orchestrator._batch_gen.generate.assert_called_once()

        # Verify the context passed to the generator has empty lims_results
        ctx = orchestrator._batch_gen.generate.call_args[0][0]
        assert ctx.lims_results == []
