"""Batch report PDF generator using ReportLab.

Produces a GMP-compliant PDF containing batch summary, process parameter
trend charts, SPC violation table, quality outcomes, and LIMS analytical results.
"""

from __future__ import annotations

import io
import logging
from typing import TYPE_CHECKING

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    Image,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from src.modules.bioprocess.reporting.chart_exporter import ChartExporter

if TYPE_CHECKING:
    from src.schemas.reporting import BatchReportContext

logger = logging.getLogger(__name__)

# Minimum data points required for SPC chart inclusion
SPC_MIN_DATA_POINTS = 10


class BatchReportGenerator:
    """Builds a batch report PDF from a BatchReportContext."""

    def __init__(self, chart_exporter: ChartExporter | None = None) -> None:
        self._chart_exporter = chart_exporter or ChartExporter()
        self._styles = getSampleStyleSheet()
        self._styles.add(ParagraphStyle(name="SectionHeader", fontSize=14, spaceAfter=6, spaceBefore=12, leading=18))

    def generate(self, context: BatchReportContext) -> bytes:
        """Generate a batch report PDF.

        Args:
            context: All data needed to render the report.

        Returns:
            PDF file bytes starting with ``%PDF-`` header.
        """
        buf = io.BytesIO()
        doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm,
                                topMargin=20 * mm, bottomMargin=20 * mm)
        elements: list = []

        elements.extend(self._build_header(context))
        elements.extend(self._build_process_charts(context))
        elements.extend(self._build_spc_table(context))
        elements.extend(self._build_quality_outcomes(context))
        elements.extend(self._build_lims_section(context))

        doc.build(elements)
        return buf.getvalue()

    # ------------------------------------------------------------------
    # Private section builders
    # ------------------------------------------------------------------

    def _build_header(self, ctx: BatchReportContext) -> list:
        """Batch summary header section."""
        batch = ctx.batch
        elements: list = []
        elements.append(Paragraph(f"Batch Report — {batch.batch_id}", self._styles["Title"]))
        elements.append(Spacer(1, 4 * mm))

        header_data = [
            ["Product", str(getattr(batch, "product", "N/A")),
             "Facility", str(getattr(batch, "facility", "N/A"))],
            ["Bioreactor", str(getattr(batch, "bioreactor_id", "N/A")),
             "Scale (L)", str(getattr(batch, "scale_liters", "N/A"))],
            ["Start Date", str(getattr(batch, "start_date", "N/A")),
             "End Date", str(getattr(batch, "end_date", "N/A"))],
        ]
        table = Table(header_data, colWidths=[30 * mm, 55 * mm, 30 * mm, 55 * mm])
        table.setStyle(TableStyle([
            ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
            ("BACKGROUND", (0, 0), (0, -1), colors.Color(0.9, 0.9, 0.9)),
            ("BACKGROUND", (2, 0), (2, -1), colors.Color(0.9, 0.9, 0.9)),
            ("FONTSIZE", (0, 0), (-1, -1), 9),
        ]))
        elements.append(table)
        elements.append(Spacer(1, 6 * mm))
        return elements

    def _build_process_charts(self, ctx: BatchReportContext) -> list:
        """Process parameter trend charts (one per parameter with >= SPC_MIN_DATA_POINTS)."""
        elements: list = []
        if not ctx.process_data:
            return elements

        elements.append(Paragraph("Process Parameter Trends", self._styles["SectionHeader"]))

        for param_name, values in ctx.process_data.items():
            if len(values) < 2:
                continue
            try:
                x_vals = list(range(len(values)))
                y_vals = [float(v) for v in values]
                png_bytes = self._chart_exporter.create_trend_chart(
                    x_vals, y_vals, param_name, "Sample", param_name,
                )
                img = Image(io.BytesIO(png_bytes), width=160 * mm, height=80 * mm)
                elements.append(img)
                elements.append(Spacer(1, 3 * mm))
            except Exception:
                logger.warning("Failed to render chart for parameter %s", param_name, exc_info=True)

        return elements

    def _build_spc_table(self, ctx: BatchReportContext) -> list:
        """SPC violation summary table."""
        elements: list = []
        elements.append(Paragraph("SPC Violation Summary", self._styles["SectionHeader"]))

        # Filter SPC results: only include parameters with enough data points
        relevant_spc = [r for r in ctx.spc_results if r.data_points >= SPC_MIN_DATA_POINTS]

        if not relevant_spc:
            elements.append(Paragraph("No SPC violations to report.", self._styles["Normal"]))
            elements.append(Spacer(1, 4 * mm))
            return elements

        # Embed SPC chart images for qualifying parameters
        for spc_result in relevant_spc:
            try:
                png_bytes = self._chart_exporter.export_spc_chart(spc_result)
                img = Image(io.BytesIO(png_bytes), width=160 * mm, height=80 * mm)
                elements.append(Paragraph(f"SPC — {spc_result.parameter_name}", self._styles["Normal"]))
                elements.append(img)
                elements.append(Spacer(1, 2 * mm))
            except Exception:
                logger.warning("Failed to render SPC chart for %s", spc_result.parameter_name, exc_info=True)

        # Violations table
        all_violations = []
        for spc_result in relevant_spc:
            for v in spc_result.violations:
                all_violations.append([
                    spc_result.parameter_name,
                    f"Rule {v.rule_number}",
                    v.rule_description,
                    v.severity,
                    str(len(v.violation_indices)),
                ])

        if all_violations:
            table_data = [["Parameter", "Rule", "Description", "Severity", "Count"]] + all_violations
            table = Table(table_data, repeatRows=1)
            table.setStyle(TableStyle([
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ("BACKGROUND", (0, 0), (-1, 0), colors.Color(0.85, 0.85, 0.85)),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]))
            elements.append(table)

        elements.append(Spacer(1, 4 * mm))
        return elements

    def _build_quality_outcomes(self, ctx: BatchReportContext) -> list:
        """Quality outcomes section."""
        batch = ctx.batch
        elements: list = []
        elements.append(Paragraph("Quality Outcomes", self._styles["SectionHeader"]))

        data = [
            ["Final Titer (g/L)", str(getattr(batch, "final_titer_g_l", "N/A"))],
            ["Final Viability (%)", str(getattr(batch, "final_viability_pct", "N/A"))],
            ["Quality Status", str(getattr(batch, "quality_status", "N/A"))],
        ]
        table = Table(data, colWidths=[50 * mm, 60 * mm])
        table.setStyle(TableStyle([
            ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
            ("BACKGROUND", (0, 0), (0, -1), colors.Color(0.9, 0.9, 0.9)),
            ("FONTSIZE", (0, 0), (-1, -1), 9),
        ]))
        elements.append(table)
        elements.append(Spacer(1, 4 * mm))
        return elements

    def _build_lims_section(self, ctx: BatchReportContext) -> list:
        """LIMS analytical results section. Shows placeholder when data is unavailable."""
        elements: list = []
        elements.append(Paragraph("LIMS Analytical Results", self._styles["SectionHeader"]))

        if not ctx.lims_results:
            elements.append(Paragraph("LIMS data unavailable", self._styles["Normal"]))
            elements.append(Spacer(1, 4 * mm))
            return elements

        table_data = [["Sample ID", "Type", "Parameter", "Value", "Unit", "Timestamp"]]
        for r in ctx.lims_results:
            table_data.append([
                str(r.sample_id),
                str(r.result_type),
                str(r.parameter_name),
                f"{r.parameter_value:.4f}",
                str(r.unit),
                str(r.analysis_timestamp),
            ])

        table = Table(table_data, repeatRows=1)
        table.setStyle(TableStyle([
            ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
            ("BACKGROUND", (0, 0), (-1, 0), colors.Color(0.85, 0.85, 0.85)),
            ("FONTSIZE", (0, 0), (-1, -1), 8),
        ]))
        elements.append(table)
        elements.append(Spacer(1, 4 * mm))
        return elements
