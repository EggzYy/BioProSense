"""Unit tests for ChartExporter — Plotly-to-PNG conversion."""

import pytest
import plotly.graph_objects as go

from src.modules.bioprocess.analytics.spc import ControlLimits, SPCChartResult, SPCViolation
from src.modules.bioprocess.reporting.chart_exporter import ChartExporter

PNG_HEADER = b"\x89PNG"


@pytest.fixture
def exporter() -> ChartExporter:
    return ChartExporter()


@pytest.fixture
def simple_figure() -> go.Figure:
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=[1, 2, 3], y=[4, 5, 6]))
    return fig


@pytest.fixture
def spc_result(simple_figure: go.Figure) -> SPCChartResult:
    return SPCChartResult(
        figure=simple_figure,
        control_limits=ControlLimits(ucl=10.0, lcl=0.0, center_line=5.0, sigma=1.67),
        violations=[],
        data_points=3,
        parameter_name="pH",
        batch_id="BATCH-001",
    )


@pytest.mark.unit
class TestExportToPng:
    def test_returns_non_empty_png_bytes(self, exporter: ChartExporter, simple_figure: go.Figure) -> None:
        result = exporter.export_to_png(simple_figure)
        assert len(result) > 0
        assert result[:4] == PNG_HEADER

    def test_custom_dimensions(self, exporter: ChartExporter, simple_figure: go.Figure) -> None:
        result = exporter.export_to_png(simple_figure, width=1200, height=600)
        assert len(result) > 0
        assert result[:4] == PNG_HEADER


@pytest.mark.unit
class TestExportSpcChart:
    def test_returns_png_bytes(self, exporter: ChartExporter, spc_result: SPCChartResult) -> None:
        result = exporter.export_spc_chart(spc_result)
        assert len(result) > 0
        assert result[:4] == PNG_HEADER


@pytest.mark.unit
class TestCreateTrendChart:
    def test_returns_png_bytes(self, exporter: ChartExporter) -> None:
        result = exporter.create_trend_chart(
            x_values=[1, 2, 3, 4],
            y_values=[10.0, 12.5, 11.0, 13.0],
            title="pH Trend",
            x_label="Time (h)",
            y_label="pH",
        )
        assert len(result) > 0
        assert result[:4] == PNG_HEADER


@pytest.mark.unit
class TestCreateBarChart:
    def test_returns_png_bytes(self, exporter: ChartExporter) -> None:
        result = exporter.create_bar_chart(
            categories=["Released", "Rejected", "Pending"],
            values=[15.0, 3.0, 2.0],
            title="Batch Status",
        )
        assert len(result) > 0
        assert result[:4] == PNG_HEADER
