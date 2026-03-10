"""Property-based test for File Checksum Consistency (Property 9).

Verifies that for any generated report, the stored file_checksum equals
sha256(pdf_bytes) — the checksum recorded in the ReportRecord always
matches the actual PDF content written to disk.

**Validates: Requirements 11.1, 11.3**
"""

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, call, patch

import pytest
from hypothesis import given, settings, strategies as st

from src.core.audit import AuditLogger, calculate_checksum, compute_sha256
from src.modules.bioprocess.reporting.data_integrity import DataIntegrityVerifier
from src.modules.bioprocess.reporting.orchestrator import ReportOrchestrator

# ---------------------------------------------------------------------------
# Strategies
# ---------------------------------------------------------------------------

batch_ids = st.from_regex(r"[A-Z]{3}-\d{4}-\d{3}", fullmatch=True)
# Generate arbitrary PDF-like byte content
pdf_contents = st.binary(min_size=10, max_size=5000).map(lambda b: b"%PDF-1.4 " + b)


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


def _make_process_row(batch_id: str):
    ts = datetime(2024, 1, 5, 12, 0, 0, tzinfo=timezone.utc)
    row = MagicMock()
    row.batch_id = batch_id
    row.parameter_name = "pH"
    row.parameter_value = 7.2
    row.time = ts
    row.checksum = calculate_checksum(7.2, ts, batch_id)
    return row


def _build_orchestrator(batch_id: str, pdf_bytes: bytes):
    """Build orchestrator that produces the given pdf_bytes."""
    batch = _make_batch(batch_id)
    rows = [_make_process_row(batch_id)]

    db = AsyncMock()
    verify_result = MagicMock()
    verify_result.scalars.return_value.all.return_value = rows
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

    orchestrator = ReportOrchestrator(
        db_session=db,
        audit_logger=audit,
        integrity_verifier=verifier,
        lims_client=None,
    )
    orchestrator._batch_gen = MagicMock()
    orchestrator._batch_gen.generate = MagicMock(return_value=pdf_bytes)
    return orchestrator


# ---------------------------------------------------------------------------
# Property 9: File Checksum Consistency
# ---------------------------------------------------------------------------


@pytest.mark.property
class TestFileChecksumConsistency:
    """Property 9: File Checksum Consistency.

    For any generated report, report.file_checksum == sha256(pdf_bytes).
    """

    @settings(max_examples=30, deadline=None)
    @given(bid=batch_ids, pdf=pdf_contents)
    @pytest.mark.asyncio
    async def test_checksum_matches_pdf_bytes(self, bid: str, pdf: bytes):
        """The stored file_checksum always equals sha256 of the actual PDF bytes.

        **Validates: Requirements 11.1, 11.3**
        """
        orchestrator = _build_orchestrator(bid, pdf)
        written_bytes = None

        def capture_write(data):
            nonlocal written_bytes
            written_bytes = data

        with patch("src.modules.bioprocess.reporting.orchestrator.os.makedirs"), \
             patch("src.modules.bioprocess.reporting.orchestrator.Path.write_bytes", side_effect=capture_write):
            report = await orchestrator.generate_batch_report(bid, user_id="analyst1")

        expected_checksum = compute_sha256(pdf)
        assert report.file_checksum == expected_checksum
        assert len(report.file_checksum) == 64

        # The bytes that would have been written match what the generator produced
        assert written_bytes == pdf
