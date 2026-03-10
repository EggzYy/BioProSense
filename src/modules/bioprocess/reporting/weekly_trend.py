"""Weekly trend summary PDF generator using ReportLab.

Produces a PDF containing batch count, mean titer trend chart,
viability trend chart, and SPC violation summary for the past 7 days.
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
    from src.schemas.reporting import WeeklyTrendContext

logger = logging.getLogger(__name__)


class WeeklyTrendGenerator:
    """Builds a weekly trend summary PDF from a WeeklyTrendContext."""

    def __init__(self, chart_exporter: ChartExporter | None = None) -> None:
        self._chart_exporter = chart_exporter or ChartExporter()
        self._styles = getSampleStyleSheet()
        self._styles.add(ParagraphStyle(name="SectionHeader", fontSize=14, spaceAfter=6, spaceBefore=12, leading=18))

    def generate(self, context: WeeklyTrendContext) -> bytes:
        """Generate a weekly trend summary PDF.

        Args:
            context: Aggregated weekly data and batch list.

        Returns:
            PDF file bytes starting with ``%PDF-`` header.
        """
        buf = io.BytesIO()
        doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm,
                                topMargin=20 * mm, bottomMargin=20 * mm)
        elements: list = []

        elements.extend(self._build_header(context))
        elements.extend(self._build_summary_table(context))
        elements.extend(self._build_titer_chart(context))
        elements.extend(self._build_viability_chart(context))
        elements.extend(self._build_spc_summary(context))

        doc.build(elements)
        return buf.getvalue()

    # ------------------------------------------------------------------
    # Private section builders
    # ------------------------------------------------------------------

    def _build_header(self, ctx: WeeklyTrendContext) -> list:
        elements: list = []
        start_str = ctx.week_start.strftime("%Y-%m-%d")
        end_str = ctx.week_end.strftime("%Y-%m-%d")
        elements.append(Paragraph(f"Weekly Trend Summary — {start_str} to {end_str}", self._styles["Title"]))
        elements.append(Spacer(1, 4 * mm))
        return elements

    def _build_summary_table(self, ctx: WeeklyTrendContext) -> list:
        agg = ctx.aggregates
        elements: list = []
        elements.append(Paragraph("Summary", self._styles["SectionHeader"]))

        data = [
            ["Batch Count", str(agg.batch_count)],
            ["Mean Titer (g/L)", f"{agg.mean_titer:.3f}" if agg.mean_titer is not None else "N/A"],
            ["Mean Viability (%)", f"{agg.mean_viability:.1f}" if agg.mean_viability is not None else "N/A"],
            ["SPC Violations", str(agg.spc_violation_count)],
            ["Batches Released", str(agg.batches_released)],
            ["Batches Rejected", str(agg.batches_rejected)],
        ]
        table = Table(data, colWidths=[50 * mm, 50 * mm])
        table.setStyle(TableStyle([
            ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
            ("BACKGROUND", (0, 0), (0, -1), colors.Color(0.9, 0.9, 0.9)),
            ("FONTSIZE", (0, 0), (-1, -1), 9),
        ]))
        elements.append(table)
        elements.append(Spacer(1, 6 * mm))
        return elements

    def _build_titer_chart(self, ctx: WeeklyTrendContext) -> list:
        """Mean titer trend chart across batches in the week."""
        elements: list = []
        batches_with_titer = [b for b in ctx.batch_list if getattr(b, "final_titer_g_l", None) is not None]
        if not batches_with_titer:
            return elements

        elements.append(Paragraph("Titer Trend", self._styles["SectionHeader"]))
        try:
            x_vals = [str(getattr(b, "batch_id", "")) for b in batches_with_titer]
            y_vals = [float(b.final_titer_g_l) for b in batches_with_titer]
            png = self._chart_exporter.create_bar_chart(x_vals, y_vals, "Final Titer by Batch")
            elements.append(Image(io.BytesIO(png), width=160 * mm, height=80 * mm))
            elements.append(Spacer(1, 4 * mm))
        except Exception:
            logger.warning("Failed to render titer trend chart", exc_info=True)
        return elements

    def _build_viability_chart(self, ctx: WeeklyTrendContext) -> list:
        """Viability trend chart across batches in the week."""
        elements: list = []
        batches_with_viab = [b for b in ctx.batch_list if getattr(b, "final_viability_pct", None) is not None]
        if not batches_with_viab:
            return elements

        elements.append(Paragraph("Viability Trend", self._styles["SectionHeader"]))
        try:
            x_vals = [str(getattr(b, "batch_id", "")) for b in batches_with_viab]
            y_vals = [float(b.final_viability_pct) for b in batches_with_viab]
            png = self._chart_exporter.create_bar_chart(x_vals, y_vals, "Final Viability by Batch")
            elements.append(Image(io.BytesIO(png), width=160 * mm, height=80 * mm))
            elements.append(Spacer(1, 4 * mm))
        except Exception:
            logger.warning("Failed to render viability trend chart", exc_info=True)
        return elements

    def _build_spc_summary(self, ctx: WeeklyTrendContext) -> list:
        agg = ctx.aggregates
        elements: list = []
        elements.append(Paragraph("SPC Violation Summary", self._styles["SectionHeader"]))
        elements.append(Paragraph(
            f"Total SPC violations detected during the week: {agg.spc_violation_count}",
            self._styles["Normal"],
        ))
        elements.append(Spacer(1, 4 * mm))
        return elements
