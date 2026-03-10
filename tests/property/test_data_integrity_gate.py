"""Property-based test for Data Integrity Gate (Property 1).

Verifies that the ReportOrchestrator enforces data integrity before
generating any batch report: valid checksums → report succeeds;
any mismatch → DataIntegrityError raised, no report generated.

**Validates: Requirements 2.1, 2.2, 2.3, 2.4**
"""

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from hypothesis import given, settings, strategies as st

from src.core.audit import AuditLogger, calculate_checksum
from src.modules.bioprocess.analytics.exceptions import DataIntegrityError
from src.modules.bioprocess.reporting.data_integrity import DataIntegrityVerifier
from src.modules.bioprocess.reporting.orchestrator import ReportOrchestrator

# ---------------------------------------------------------------------------
# Strategies
# ---------------------------------------------------------------------------

param_names = st.sampled_from(["pH", "DO", "temperature", "glucose", "lactate", "VCD"])
param_values = st.floats(min_value=-1e6, max_value=1e6, allow_nan=False, allow_infinity=False)
utc_datetimes = st.datetimes(
    min_value=datetime(2020, 1, 1),
    max_value=datetime(2030, 1, 1),
    timezones=st.just(timezone.utc),
)
batch_ids = st.from_regex(r"[A-Z]{3}-\d{4}-\d{3}", fullmatch=True)


@st.composite
def valid_process_rows(draw, batch_id: str | None = None):
    """Generate a list of process data rows with VALID checksums."""
    bid = batch_id or draw(batch_ids)
    n = draw(st.integers(min_value=1, max_value=10))
    rows = []
    for _ in range(n):
        pname = draw(param_names)
        val = draw(param_values)
        ts = draw(utc_datetimes)
        checksum = calculate_checksum(val, ts, bid)
        row = MagicMock()
        row.batch_id = bid
        row.parameter_name = pname
        row.parameter_value = val
        row.time = ts
        row.checksum = checksum
        rows.append(row)
    return bid, rows


@st.composite
def rows_with_one_bad_checksum(draw):
    """Generate process data rows where exactly one has a tampered checksum."""
    bid = draw(batch_ids)
    n = draw(st.integers(min_value=1, max_value=10))
    bad_idx = draw(st.integers(min_value=0, max_value=n - 1))
    rows = []
    for i in range(n):
        pname = draw(param_names)
        val = draw(param_values)
        ts = draw(utc_datetimes)
        if i == bad_idx:
            checksum = "0" * 64  # tampered
        else:
            checksum = calculate_checksum(val, ts, bid)
        row = MagicMock()
        row.batch_id = bid
        row.parameter_name = pname
        row.parameter_value = val
        row.time = ts
        row.checksum = checksum
        rows.append(row)
    return bid, rows, bad_idx


def _mock_db_with_rows(rows, batch_id):
    """Create a mock db session that returns the given rows for process data queries."""
    db = AsyncMock()
    result_mock = MagicMock()
    result_mock.scalars.return_value.all.return_value = rows
    db.execute = AsyncMock(return_value=result_mock)

    # db.get(Batch, batch_id) returns a fake batch
    batch = SimpleNamespace(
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
    db.get = AsyncMock(return_value=batch)
    db.add = MagicMock()
    db.flush = AsyncMock()
    db.commit = AsyncMock()
    return db


# ---------------------------------------------------------------------------
# Property 1: Data Integrity Gate
# ---------------------------------------------------------------------------


@pytest.mark.property
class TestDataIntegrityGate:
    """Property 1: Data Integrity Gate.

    For any batch data, if all checksums are valid the report generation
    proceeds past the integrity check. If any checksum is invalid,
    DataIntegrityError is raised and no report is produced.
    """

    @settings(max_examples=30, deadline=None)
    @given(data=valid_process_rows())
    @pytest.mark.asyncio
    async def test_valid_checksums_pass_verification(self, data):
        """All valid checksums → verification succeeds, no DataIntegrityError.

        **Validates: Requirements 2.1, 2.3**
        """
        bid, rows = data
        db = _mock_db_with_rows(rows, bid)
        audit = MagicMock(spec=AuditLogger)
        audit.create_entry = AsyncMock()
        verifier = DataIntegrityVerifier(db, audit)

        result = await verifier.verify_batch_data(bid)
        assert result.rows_verified == len(rows)
        assert result.verified_at.tzinfo is not None

    @settings(max_examples=30, deadline=None)
    @given(data=rows_with_one_bad_checksum())
    @pytest.mark.asyncio
    async def test_bad_checksum_raises_integrity_error(self, data):
        """Any checksum mismatch → DataIntegrityError raised.

        **Validates: Requirements 2.2, 2.4**
        """
        bid, rows, bad_idx = data
        db = _mock_db_with_rows(rows, bid)
        audit = MagicMock(spec=AuditLogger)
        audit.create_entry = AsyncMock()
        verifier = DataIntegrityVerifier(db, audit)

        with pytest.raises(DataIntegrityError):
            await verifier.verify_batch_data(bid)

        # Audit logger must have been called for the violation
        audit.create_entry.assert_awaited()
        call_kwargs = audit.create_entry.call_args.kwargs
        assert call_kwargs["action"] == "data_integrity_violation"

    @settings(max_examples=20, deadline=None)
    @given(data=rows_with_one_bad_checksum())
    @pytest.mark.asyncio
    async def test_bad_checksum_blocks_report_generation(self, data):
        """When integrity check fails, the orchestrator sets status to failed
        and re-raises the error — no PDF is generated.

        **Validates: Requirements 2.1, 2.2**
        """
        bid, rows, _ = data
        db = _mock_db_with_rows(rows, bid)
        audit = MagicMock(spec=AuditLogger)
        audit.create_entry = AsyncMock()
        verifier = DataIntegrityVerifier(db, audit)

        orchestrator = ReportOrchestrator(
            db_session=db,
            audit_logger=audit,
            integrity_verifier=verifier,
            lims_client=None,
        )

        with pytest.raises(DataIntegrityError):
            await orchestrator.generate_batch_report(bid, user_id="analyst1")
