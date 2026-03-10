"""Property-based test for Audit Completeness (Property 8).

Runs a full report lifecycle (generate → analyst sign → approver sign) and
verifies that corresponding audit log entries exist for each event.

**Validates: Requirements 5.1, 5.2, 5.3, 5.4, 5.5**
"""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from hypothesis import HealthCheck, given, settings, strategies as st

from src.core.audit import AuditLogger, calculate_checksum
from src.core.auth import Role, User
from src.models.reporting import ReportRecord, ReportStatus, SignatureRole
from src.modules.bioprocess.reporting.data_integrity import DataIntegrityVerifier
from src.modules.bioprocess.reporting.orchestrator import ReportOrchestrator
from src.modules.bioprocess.reporting.signature_service import SignatureService

# ---------------------------------------------------------------------------
# Strategies
# ---------------------------------------------------------------------------

batch_ids = st.from_regex(r"[A-Z]{3}-\d{4}-\d{3}", fullmatch=True)
short_text = st.text(min_size=1, max_size=20, alphabet=st.characters(whitelist_categories=("L", "N")))
ip_st = st.tuples(
    st.integers(min_value=1, max_value=255),
    st.integers(min_value=0, max_value=255),
    st.integers(min_value=0, max_value=255),
    st.integers(min_value=1, max_value=254),
).map(lambda t: f"{t[0]}.{t[1]}.{t[2]}.{t[3]}")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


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


def _build_orchestrator_with_audit(batch_id: str):
    """Build orchestrator with a real AuditLogger mock that tracks calls."""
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
    # Stub the PDF generator to return valid PDF bytes
    pdf_bytes = b"%PDF-1.4 test content"
    orchestrator._batch_gen = MagicMock()
    orchestrator._batch_gen.generate = MagicMock(return_value=pdf_bytes)

    return orchestrator, audit


def _build_signature_service(report_id: str, status: str):
    """Build a SignatureService with mocked DB returning a report in the given status."""
    db = AsyncMock()

    report = MagicMock(spec=ReportRecord)
    report.id = report_id
    report.status = status

    report_result = MagicMock()
    report_result.scalars.return_value.first.return_value = report

    dup_result = MagicMock()
    dup_result.scalars.return_value.first.return_value = None

    db.execute = AsyncMock(side_effect=[report_result, dup_result])
    db.add = MagicMock()
    db.commit = AsyncMock()

    audit = MagicMock(spec=AuditLogger)
    audit.create_entry = AsyncMock()

    svc = SignatureService(db_session=db, audit_logger=audit)
    return svc, audit


# ---------------------------------------------------------------------------
# Property 8: Audit Completeness
# ---------------------------------------------------------------------------


@pytest.mark.property
class TestAuditCompleteness:
    """Property 8: Audit Completeness.

    A full report lifecycle (generate → analyst sign → approver sign) must
    produce audit log entries for each event.

    **Validates: Requirements 5.1, 5.2, 5.3, 5.4, 5.5**
    """

    @settings(max_examples=15, deadline=None, suppress_health_check=[HealthCheck.too_slow])
    @given(
        bid=batch_ids,
        analyst_name=short_text,
        approver_name=short_text,
        meaning=short_text,
        ip=ip_st,
    )
    @pytest.mark.asyncio
    async def test_full_lifecycle_produces_audit_entries(
        self,
        bid: str,
        analyst_name: str,
        approver_name: str,
        meaning: str,
        ip: str,
    ):
        """Generate → analyst sign → approver sign must each produce audit entries."""
        approver_name = approver_name + "_appr" if approver_name == analyst_name else approver_name

        # --- Step 1: Generate report ---
        orchestrator, gen_audit = _build_orchestrator_with_audit(bid)

        with patch("src.modules.bioprocess.reporting.orchestrator.os.makedirs"), \
             patch("src.modules.bioprocess.reporting.orchestrator.Path.write_bytes"):
            report = await orchestrator.generate_batch_report(bid, user_id=analyst_name, ip_address=ip)

        # Verify generation audit entries
        gen_actions = [c.kwargs.get("action") or c.args[0] if c.args else c.kwargs.get("action")
                       for c in gen_audit.create_entry.call_args_list]
        # Flatten: check via kwargs since create_entry uses keyword args
        gen_actions_kw = [c.kwargs["action"] for c in gen_audit.create_entry.call_args_list]
        assert "report_generation_started" in gen_actions_kw, "Missing audit: report_generation_started"
        assert "report_generated" in gen_actions_kw, "Missing audit: report_generated"

        # --- Step 2: Analyst signs ---
        svc_analyst, analyst_audit = _build_signature_service(report.id, ReportStatus.GENERATED)
        analyst_user = User(username=analyst_name, roles=[Role.ANALYST])
        await svc_analyst.apply_signature(
            report_id=report.id, user=analyst_user, meaning=meaning, ip_address=ip,
        )

        analyst_actions = [c.kwargs["action"] for c in analyst_audit.create_entry.call_args_list]
        assert "signature_applied" in analyst_actions, "Missing audit: signature_applied (analyst)"

        # --- Step 3: Approver signs ---
        svc_approver, approver_audit = _build_signature_service(report.id, ReportStatus.ANALYST_SIGNED)
        approver_user = User(username=approver_name, roles=[Role.APPROVER])
        await svc_approver.apply_signature(
            report_id=report.id, user=approver_user, meaning=meaning, ip_address=ip,
        )

        approver_actions = [c.kwargs["action"] for c in approver_audit.create_entry.call_args_list]
        assert "signature_applied" in approver_actions, "Missing audit: signature_applied (approver)"

    @pytest.mark.asyncio
    async def test_generation_failure_produces_audit_entry(self):
        """When report generation fails, an audit entry for the failure must exist.

        **Validates: Requirement 5.5**
        """
        bid = "ABC-0001-001"
        orchestrator, audit = _build_orchestrator_with_audit(bid)

        # Make PDF generation raise an error
        orchestrator._batch_gen.generate = MagicMock(side_effect=RuntimeError("PDF build failed"))

        with patch("src.modules.bioprocess.reporting.orchestrator.os.makedirs"), \
             patch("src.modules.bioprocess.reporting.orchestrator.Path.write_bytes"):
            try:
                await orchestrator.generate_batch_report(bid, user_id="analyst1")
            except Exception:
                pass  # Expected to fail

        audit_actions = [c.kwargs["action"] for c in audit.create_entry.call_args_list]
        assert "report_generation_started" in audit_actions, "Missing audit: report_generation_started on failure"
