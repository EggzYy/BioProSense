"""ReportOrchestrator — central coordinator for GMP-compliant report generation.

Receives report generation triggers, enforces data integrity verification,
delegates to the appropriate PDF generator, and manages the report lifecycle.

Requirements: 1.1, 1.4, 2.1, 5.1, 5.2, 5.5, 6.1, 6.3, 7.2, 7.3,
              10.1, 10.2, 10.3, 10.4, 11.1, 11.2
"""

import logging
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.audit import AuditLogger, compute_sha256
from src.core.config import get_settings
from src.models.bioprocess import Batch, ProcessData
from src.models.reporting import ReportRecord, ReportStatus, ReportType
from src.modules.bioprocess.analytics.exceptions import BatchNotFoundError
from src.modules.bioprocess.analytics.spc import SPCChartGenerator
from src.modules.bioprocess.reporting.batch_report import BatchReportGenerator
from src.modules.bioprocess.reporting.chart_exporter import ChartExporter
from src.modules.bioprocess.reporting.data_integrity import DataIntegrityVerifier
from src.modules.bioprocess.reporting.monthly_dashboard import MonthlyDashboardGenerator
from src.modules.bioprocess.reporting.weekly_trend import WeeklyTrendGenerator
from src.schemas.reporting import (
    BatchReportContext,
    MonthlyDashboardContext,
    MonthlyDashboardData,
    WeeklyTrendContext,
    WeeklyTrendData,
)

logger = logging.getLogger(__name__)


class ReportOrchestrator:
    """Central coordinator for report generation, integrity verification, and lifecycle management."""

    def __init__(
        self,
        db_session: AsyncSession,
        audit_logger: AuditLogger,
        integrity_verifier: DataIntegrityVerifier,
        lims_client: object | None = None,
    ) -> None:
        self.db = db_session
        self.audit_logger = audit_logger
        self.integrity_verifier = integrity_verifier
        self.lims_client = lims_client
        self._settings = get_settings()
        self._chart_exporter = ChartExporter()
        self._batch_gen = BatchReportGenerator(self._chart_exporter)
        self._weekly_gen = WeeklyTrendGenerator(self._chart_exporter)
        self._monthly_gen = MonthlyDashboardGenerator(self._chart_exporter)
        self._spc_gen = SPCChartGenerator()

    # ------------------------------------------------------------------
    # Batch report
    # ------------------------------------------------------------------

    async def generate_batch_report(
        self, batch_id: str, user_id: str | None = None, ip_address: str | None = None
    ) -> ReportRecord:
        """Generate a batch report with full integrity verification pipeline.

        Steps: audit start → verify checksums → fetch data → SPC charts →
        LIMS fetch → PDF build → file write → persist record → audit complete.
        """
        # Step 1: Audit — generation started
        await self.audit_logger.create_entry(
            action="report_generation_started",
            entity_type="report",
            entity_id=batch_id,
            user_id=user_id,
            ip_address=ip_address,
        )

        # Create initial report record in "generating" state
        report_id = str(uuid4())
        now = datetime.now(timezone.utc)
        ts_str = now.strftime("%Y%m%dT%H%M%SZ")
        file_path = str(
            Path(self._settings.report_output_dir) / batch_id / f"batch_report_{ts_str}.pdf"
        )
        report = ReportRecord(
            id=report_id,
            report_type=ReportType.BATCH,
            batch_id=batch_id,
            title=f"Batch Report - {batch_id}",
            status=ReportStatus.GENERATING,
            file_path=file_path,
            file_checksum="",  # placeholder until PDF generated
            generated_by=user_id or "system",
            generated_at=now,
        )
        self.db.add(report)
        await self.db.flush()

        try:
            # Step 2: Data integrity verification
            await self.integrity_verifier.verify_batch_data(batch_id, user_id, ip_address)

            # Step 3: Fetch batch record
            batch = await self.db.get(Batch, batch_id)
            if batch is None:
                raise BatchNotFoundError(batch_id)

            # Step 4: Fetch process data grouped by parameter
            process_data = await self._fetch_process_data(batch_id)

            # Step 5: Generate SPC charts for parameters with >= 10 points
            import pandas as pd

            spc_results = []
            for param_name, rows in process_data.items():
                if len(rows) >= 10:
                    times = [r["time"] for r in rows]
                    values = [r["value"] for r in rows]
                    series = pd.Series(values, index=pd.DatetimeIndex(times))
                    result = self._spc_gen.generate_chart(batch_id, param_name, series)
                    spc_results.append(result)

            # Step 6: Fetch LIMS results (graceful degradation)
            lims_results = await self._fetch_lims_results(batch_id)

            # Step 7: Build PDF
            context = BatchReportContext(
                batch=batch,
                process_data={k: [r["value"] for r in v] for k, v in process_data.items()},
                spc_results=spc_results,
                lims_results=lims_results,
                generated_at=now,
            )
            pdf_bytes = self._batch_gen.generate(context)

            # Step 8: Write PDF to filesystem
            os.makedirs(os.path.dirname(file_path), exist_ok=True)
            Path(file_path).write_bytes(pdf_bytes)

            # Step 9: Update report record
            checksum = compute_sha256(pdf_bytes)
            report.status = ReportStatus.GENERATED
            report.file_checksum = checksum
            await self.db.commit()

            # Step 10: Audit — generation complete
            await self.audit_logger.create_entry(
                action="report_generated",
                entity_type="report",
                entity_id=report.id,
                user_id=user_id,
                ip_address=ip_address,
                details={"batch_id": batch_id, "file_checksum": checksum},
            )

            return report

        except Exception:
            report.status = ReportStatus.FAILED
            await self.db.commit()
            await self.audit_logger.create_entry(
                action="report_generation_failed",
                entity_type="report",
                entity_id=report.id,
                user_id=user_id,
                ip_address=ip_address,
                details={"batch_id": batch_id, "error": "See logs for details"},
            )
            raise

    # ------------------------------------------------------------------
    # Weekly trend
    # ------------------------------------------------------------------

    async def generate_weekly_trend(
        self, week_start: datetime | None = None
    ) -> ReportRecord:
        """Generate a weekly trend summary PDF for the previous 7-day period."""
        # Determine week boundaries
        if week_start is None:
            today = datetime.now(timezone.utc).date()
            days_since_monday = today.weekday()
            week_start = datetime(
                *(today - timedelta(days=days_since_monday + 7)).timetuple()[:3],
                tzinfo=timezone.utc,
            )
        week_end = week_start + timedelta(days=7)

        # Query completed batches in the week
        result = await self.db.execute(
            select(Batch).where(Batch.end_date >= week_start, Batch.end_date < week_end)
        )
        batch_list = list(result.scalars().all())

        # Compute aggregates
        batch_count = len(batch_list)
        titers = [b.final_titer_g_l for b in batch_list if b.final_titer_g_l is not None]
        viabilities = [b.final_viability_pct for b in batch_list if b.final_viability_pct is not None]
        mean_titer = sum(titers) / len(titers) if titers else None
        mean_viability = sum(viabilities) / len(viabilities) if viabilities else None
        released = sum(1 for b in batch_list if b.quality_status == "released")
        rejected = sum(1 for b in batch_list if b.quality_status == "rejected")

        # SPC violation count (count audit log entries for the period)
        spc_violation_count = await self._count_spc_violations(week_start, week_end)

        aggregates = WeeklyTrendData(
            week_start=week_start,
            week_end=week_end,
            batch_count=batch_count,
            mean_titer=mean_titer,
            mean_viability=mean_viability,
            spc_violation_count=spc_violation_count,
            batches_released=released,
            batches_rejected=rejected,
        )
        context = WeeklyTrendContext(
            week_start=week_start,
            week_end=week_end,
            aggregates=aggregates,
            batch_list=batch_list,
        )
        pdf_bytes = self._weekly_gen.generate(context)

        report = await self._persist_report(
            report_type=ReportType.WEEKLY_TREND,
            title=f"Weekly Trend Summary - {week_start.date()} to {week_end.date()}",
            pdf_bytes=pdf_bytes,
            period_start=week_start,
            period_end=week_end,
        )
        return report

    # ------------------------------------------------------------------
    # Monthly dashboard
    # ------------------------------------------------------------------

    async def generate_monthly_dashboard(self, year: int, month: int) -> ReportRecord:
        """Generate a monthly manufacturing performance dashboard PDF."""
        period_start = datetime(year, month, 1, tzinfo=timezone.utc)
        if month == 12:
            period_end = datetime(year + 1, 1, 1, tzinfo=timezone.utc)
        else:
            period_end = datetime(year, month + 1, 1, tzinfo=timezone.utc)

        result = await self.db.execute(
            select(Batch).where(Batch.end_date >= period_start, Batch.end_date < period_end)
        )
        batch_list = list(result.scalars().all())
        batch_count = len(batch_list)

        # Compute KPIs
        titers = [b.final_titer_g_l for b in batch_list if b.final_titer_g_l is not None]
        average_titer = sum(titers) / len(titers) if titers else None
        target_titer = 5.0  # configurable target

        released = sum(1 for b in batch_list if b.quality_status == "released")
        rejected = sum(1 for b in batch_list if b.quality_status == "rejected")
        completed = released + rejected
        right_first_time_rate = released / completed if completed > 0 else 0.0

        # OEE proxy = availability × performance × quality
        availability = completed / batch_count if batch_count > 0 else 0.0
        performance = (average_titer / target_titer) if average_titer and target_titer else 0.0
        performance = min(performance, 1.0)
        quality = right_first_time_rate
        oee_proxy = availability * performance * quality

        batches_on_target = sum(
            1 for b in batch_list
            if b.final_titer_g_l is not None and b.final_titer_g_l >= target_titer
        )

        data = MonthlyDashboardData(
            year=year,
            month=month,
            oee_proxy=max(0.0, min(1.0, oee_proxy)),
            right_first_time_rate=max(0.0, min(1.0, right_first_time_rate)),
            average_titer=average_titer,
            target_titer=target_titer,
            batch_count=batch_count,
            batches_on_target=batches_on_target,
        )
        context = MonthlyDashboardContext(year=year, month=month, data=data)
        pdf_bytes = self._monthly_gen.generate(context)

        report = await self._persist_report(
            report_type=ReportType.MONTHLY_DASHBOARD,
            title=f"Monthly Dashboard - {year}-{month:02d}",
            pdf_bytes=pdf_bytes,
            period_start=period_start,
            period_end=period_end,
        )
        return report

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    async def _fetch_process_data(self, batch_id: str) -> dict[str, list[dict]]:
        """Fetch process data grouped by parameter name."""
        result = await self.db.execute(
            select(ProcessData)
            .where(ProcessData.batch_id == batch_id)
            .order_by(ProcessData.time)
        )
        rows = result.scalars().all()
        grouped: dict[str, list[dict]] = {}
        for row in rows:
            grouped.setdefault(row.parameter_name, []).append(
                {"time": row.time, "value": row.parameter_value}
            )
        return grouped

    async def _fetch_lims_results(self, batch_id: str) -> list:
        """Fetch LIMS results with graceful degradation on failure."""
        if self.lims_client is None:
            return []
        try:
            return await self.lims_client.fetch_results(batch_id)
        except Exception:
            logger.warning("LIMS fetch failed for batch %s, continuing without LIMS data", batch_id)
            return []

    async def _count_spc_violations(self, start: datetime, end: datetime) -> int:
        """Count SPC violation audit log entries in a date range."""
        from src.core.audit import AuditLog

        result = await self.db.execute(
            select(func.count(AuditLog.id)).where(
                AuditLog.action == "spc_chart_generation",
                AuditLog.event_time >= start,
                AuditLog.event_time < end,
            )
        )
        return result.scalar() or 0

    async def _persist_report(
        self,
        *,
        report_type: ReportType,
        title: str,
        pdf_bytes: bytes,
        period_start: datetime | None = None,
        period_end: datetime | None = None,
        batch_id: str | None = None,
        user_id: str | None = None,
    ) -> ReportRecord:
        """Write PDF to disk and persist a ReportRecord."""
        now = datetime.now(timezone.utc)
        ts_str = now.strftime("%Y%m%dT%H%M%SZ")
        subdir = report_type.value
        file_path = str(
            Path(self._settings.report_output_dir) / subdir / f"{subdir}_{ts_str}.pdf"
        )
        os.makedirs(os.path.dirname(file_path), exist_ok=True)
        Path(file_path).write_bytes(pdf_bytes)

        checksum = compute_sha256(pdf_bytes)
        report = ReportRecord(
            id=str(uuid4()),
            report_type=report_type,
            batch_id=batch_id,
            title=title,
            status=ReportStatus.GENERATED,
            file_path=file_path,
            file_checksum=checksum,
            generated_by=user_id or "system",
            generated_at=now,
            period_start=period_start,
            period_end=period_end,
        )
        self.db.add(report)
        await self.db.commit()

        await self.audit_logger.create_entry(
            action="report_generated",
            entity_type="report",
            entity_id=report.id,
            user_id=user_id,
            details={"report_type": report_type.value, "file_checksum": checksum},
        )
        return report
