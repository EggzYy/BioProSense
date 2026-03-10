"""Automated Reporting module — GMP-compliant PDF report generation.

Provides factory functions to wire together the reporting components:
ReportOrchestrator, DataIntegrityVerifier, SignatureService, ChartExporter,
BatchReportGenerator, WeeklyTrendGenerator, MonthlyDashboardGenerator,
and BatchEventListener.
"""

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.audit import AuditLogger
from src.modules.bioprocess.reporting.chart_exporter import ChartExporter
from src.modules.bioprocess.reporting.data_integrity import DataIntegrityVerifier
from src.modules.bioprocess.reporting.orchestrator import ReportOrchestrator
from src.modules.bioprocess.reporting.signature_service import SignatureService

__all__ = [
    "ChartExporter",
    "DataIntegrityVerifier",
    "ReportOrchestrator",
    "SignatureService",
    "create_orchestrator",
    "create_signature_service",
]


def create_orchestrator(
    db_session: AsyncSession,
    lims_client: object | None = None,
) -> ReportOrchestrator:
    """Build a fully-wired ReportOrchestrator.

    Args:
        db_session: Active async database session.
        lims_client: Optional LIMS client for analytical results.

    Returns:
        Configured ReportOrchestrator ready for report generation.
    """
    audit_logger = AuditLogger(db_session)
    verifier = DataIntegrityVerifier(db_session, audit_logger)
    return ReportOrchestrator(
        db_session=db_session,
        audit_logger=audit_logger,
        integrity_verifier=verifier,
        lims_client=lims_client,
    )


def create_signature_service(db_session: AsyncSession) -> SignatureService:
    """Build a fully-wired SignatureService.

    Args:
        db_session: Active async database session.

    Returns:
        Configured SignatureService ready for electronic signatures.
    """
    audit_logger = AuditLogger(db_session)
    return SignatureService(db_session=db_session, audit_logger=audit_logger)
