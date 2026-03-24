"""Chart exporter for converting Plotly figures to PNG images for PDF embedding.

Provides convenience methods for common chart types (trend, bar, SPC) used
in batch reports, weekly trend summaries, and monthly dashboards.
"""

import plotly.graph_objects as go

from src.modules.bioprocess.analytics.spc import SPCChartResult

DEFAULT_WIDTH = 800
DEFAULT_HEIGHT = 400


class ChartExporter:
    """Converts Plotly figures to static PNG images for ReportLab PDF embedding."""

    def export_to_png(self, figure: go.Figure, width: int = DEFAULT_WIDTH, height: int = DEFAULT_HEIGHT) -> bytes:
        """Export a Plotly figure to PNG bytes using the kaleido engine.

        Args:
            figure: Plotly figure to export.
            width: Image width in pixels (default 800).
            height: Image height in pixels (default 400).

        Returns:
            PNG image bytes.
        """
        return figure.to_image(format="png", width=width, height=height, engine="kaleido")  # type: ignore[return-value]

    def export_spc_chart(self, spc_result: SPCChartResult) -> bytes:
        """Export an SPC chart result to PNG bytes.

        Args:
            spc_result: SPCChartResult containing the Plotly figure.

        Returns:
            PNG image bytes suitable for PDF embedding.
        """
        return self.export_to_png(spc_result.figure)

    def create_trend_chart(
        self, x_values: list, y_values: list, title: str, x_label: str, y_label: str
    ) -> bytes:
        """Create a trend line chart and return PNG bytes.

        Args:
            x_values: X-axis values (e.g. timestamps).
            y_values: Y-axis values (e.g. measurements).
            title: Chart title.
            x_label: X-axis label.
            y_label: Y-axis label.

        Returns:
            PNG image bytes.
        """
        fig = go.Figure()
        fig.add_trace(go.Scatter(x=x_values, y=y_values, mode="lines+markers"))
        fig.update_layout(title=title, xaxis_title=x_label, yaxis_title=y_label)
        return self.export_to_png(fig)

    def create_bar_chart(self, categories: list[str], values: list[float], title: str) -> bytes:
        """Create a bar chart and return PNG bytes.

        Args:
            categories: Category labels for the x-axis.
            values: Numeric values for each category.
            title: Chart title.

        Returns:
            PNG image bytes.
        """
        fig = go.Figure()
        fig.add_trace(go.Bar(x=categories, y=values))
        fig.update_layout(title=title)
        return self.export_to_png(fig)
