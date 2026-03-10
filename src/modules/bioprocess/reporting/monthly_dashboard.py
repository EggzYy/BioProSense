"""Monthly manufacturing performance dashboard PDF generator using ReportLab.

Produces a PDF containing OEE proxy chart, right-first-time rate chart,
average titer vs. target chart, and batch completion statistics.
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
    from src.schemas.reporting import MonthlyDashboardContext

logger = logging.getLogger(__name__)


class MonthlyDashboardGenerator:
    """Builds a monthly dashboard PDF from a MonthlyDashboardContext."""

    def __init__(self, chart_exporter: ChartExporter | None = None) -> None:
        self._chart_exporter = chart_exporter or ChartExporter()
        self._styles = getSampleStyleSheet()
        self._styles.add(ParagraphStyle(name="SectionHeader", fontSize=14, spaceAfter=6, spaceBefore=12, leading=18))

    def generate(self, context: MonthlyDashboardContext) -> bytes:
        """Generate a monthly dashboard PDF.

        Args:
            context: Monthly KPI data.

        Returns:
            PDF file bytes starting with ``%PDF-`` header.
        """
        buf = io.BytesIO()
        doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm,
                                topMargin=20 * mm, bottomMargin=20 * mm)
        elements: list = []

        elements.extend(self._build_header(context))
        elements.extend(self._build_kpi_table(context))
        elements.extend(self._build_oee_chart(context))
        elements.extend(self._build_rft_chart(context))
        elements.extend(self._build_titer_vs_target_chart(context))

        doc.build(elements)
        return buf.getvalue()

    # ------------------------------------------------------------------
    # Private section builders
    # ------------------------------------------------------------------

    def _build_header(self, ctx: MonthlyDashboardContext) -> list:
        elements: list = []
        elements.append(Paragraph(
            f"Monthly Dashboard — {ctx.year}-{ctx.month:02d}", self._styles["Title"],
        ))
        elements.append(Spacer(1, 4 * mm))
        return elements

    def _build_kpi_table(self, ctx: MonthlyDashboardContext) -> list:
        d = ctx.data
        elements: list = []
        elements.append(Paragraph("Key Performance Indicators", self._styles["SectionHeader"]))

        data = [
            ["OEE Proxy", f"{d.oee_proxy:.1%}"],
            ["Right-First-Time Rate", f"{d.right_first_time_rate:.1%}"],
            ["Average Titer (g/L)", f"{d.average_titer:.3f}" if d.average_titer is not None else "N/A"],
            ["Target Titer (g/L)", f"{d.target_titer:.3f}"],
            ["Total Batches", str(d.batch_count)],
            ["Batches On Target", str(d.batches_on_target)],
        ]
        table = Table(data, colWidths=[55 * mm, 50 * mm])
        table.setStyle(TableStyle([
            ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
            ("BACKGROUND", (0, 0), (0, -1), colors.Color(0.9, 0.9, 0.9)),
            ("FONTSIZE", (0, 0), (-1, -1), 9),
        ]))
        elements.append(table)
        elements.append(Spacer(1, 6 * mm))
        return elements

    def _build_oee_chart(self, ctx: MonthlyDashboardContext) -> list:
        elements: list = []
        elements.append(Paragraph("OEE Proxy", self._styles["SectionHeader"]))
        try:
            d = ctx.data
            categories = ["Availability", "Performance", "Quality", "OEE"]
            # OEE = A × P × Q; show each component as equal root for visualization
            cube_root = d.oee_proxy ** (1.0 / 3.0) if d.oee_proxy > 0 else 0.0
            values = [cube_root, cube_root, cube_root, d.oee_proxy]
            png = self._chart_exporter.create_bar_chart(categories, values, "OEE Proxy Breakdown")
            elements.append(Image(io.BytesIO(png), width=160 * mm, height=80 * mm))
            elements.append(Spacer(1, 4 * mm))
        except Exception:
            logger.warning("Failed to render OEE chart", exc_info=True)
        return elements

    def _build_rft_chart(self, ctx: MonthlyDashboardContext) -> list:
        elements: list = []
        elements.append(Paragraph("Right-First-Time Rate", self._styles["SectionHeader"]))
        try:
            d = ctx.data
            categories = ["On Target", "Off Target"]
            values = [float(d.batches_on_target), float(d.batch_count - d.batches_on_target)]
            png = self._chart_exporter.create_bar_chart(categories, values, "Right-First-Time")
            elements.append(Image(io.BytesIO(png), width=160 * mm, height=80 * mm))
            elements.append(Spacer(1, 4 * mm))
        except Exception:
            logger.warning("Failed to render RFT chart", exc_info=True)
        return elements

    def _build_titer_vs_target_chart(self, ctx: MonthlyDashboardContext) -> list:
        elements: list = []
        elements.append(Paragraph("Average Titer vs. Target", self._styles["SectionHeader"]))
        try:
            d = ctx.data
            categories = ["Average Titer", "Target Titer"]
            avg = d.average_titer if d.average_titer is not None else 0.0
            values = [avg, d.target_titer]
            png = self._chart_exporter.create_bar_chart(categories, values, "Titer vs. Target")
            elements.append(Image(io.BytesIO(png), width=160 * mm, height=80 * mm))
            elements.append(Spacer(1, 4 * mm))
        except Exception:
            logger.warning("Failed to render titer vs target chart", exc_info=True)
        return elements
