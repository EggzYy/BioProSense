"""Property-based tests for ChartExporter PNG export validity.

**Validates: Requirements 8.1, 8.2, 8.3**

Uses Hypothesis to verify that all ChartExporter methods produce valid,
non-empty PNG bytes for arbitrary valid inputs.
"""

import plotly.graph_objects as go
import pytest
from hypothesis import HealthCheck, given, settings, strategies as st

from src.modules.bioprocess.analytics.spc import (
    ControlLimits,
    SPCChartResult,
    SPCViolation,
)
from src.modules.bioprocess.reporting.chart_exporter import ChartExporter

PNG_HEADER = b"\x89PNG"

# ---------------------------------------------------------------------------
# Strategies
# ---------------------------------------------------------------------------

chart_floats = st.floats(min_value=-1e6, max_value=1e6, allow_nan=False, allow_infinity=False, allow_subnormal=False)
short_text = st.text(min_size=1, max_size=30, alphabet=st.characters(whitelist_categories=("L", "N", "Z")))


@st.composite
def plotly_figure(draw):
    """Generate a minimal valid Plotly figure with at least 1 data point."""
    n = draw(st.integers(min_value=1, max_value=10))
    x = draw(st.lists(chart_floats, min_size=n, max_size=n))
    y = draw(st.lists(chart_floats, min_size=n, max_size=n))
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=x, y=y, mode="lines+markers"))
    return fig


@st.composite
def spc_chart_result(draw):
    """Generate a valid SPCChartResult with a real Plotly figure."""
    fig = draw(plotly_figure())
    cl = ControlLimits(
        ucl=draw(chart_floats.filter(lambda x: x > 0)),
        lcl=draw(chart_floats.filter(lambda x: x < 0)),
        center_line=0.0,
        sigma=draw(st.floats(min_value=0.01, max_value=100.0, allow_nan=False, allow_infinity=False)),
    )
    violations = draw(st.lists(
        st.builds(
            SPCViolation,
            rule_number=st.integers(min_value=1, max_value=8),
            rule_description=st.just("Test rule"),
            violation_indices=st.just([0]),
            timestamps=st.just(["2024-01-01T00:00:00"]),
            severity=st.sampled_from(["critical", "warning", "info"]),
        ),
        min_size=0,
        max_size=3,
    ))
    return SPCChartResult(
        figure=fig,
        control_limits=cl,
        violations=violations,
        data_points=draw(st.integers(min_value=1, max_value=100)),
        parameter_name=draw(short_text),
        batch_id=draw(short_text),
    )


# ---------------------------------------------------------------------------
# Property 11: Chart Export Validity
# ---------------------------------------------------------------------------

@pytest.mark.property
class TestChartExportValidity:
    """Property 11: Chart Export Validity — all exports produce valid PNG bytes.

    **Validates: Requirements 8.1, 8.2, 8.3**
    """

    exporter = ChartExporter()

    @settings(max_examples=5, deadline=None, suppress_health_check=[HealthCheck.too_slow])
    @given(fig=plotly_figure())
    def test_export_to_png_produces_valid_png(self, fig: go.Figure):
        """Any valid Plotly figure exports to non-empty bytes with PNG header.

        **Validates: Requirements 8.1**
        """
        result = self.exporter.export_to_png(fig)
        assert isinstance(result, bytes)
        assert len(result) > 0
        assert result[:4] == PNG_HEADER

    @settings(max_examples=5, deadline=None, suppress_health_check=[HealthCheck.too_slow])
    @given(spc=spc_chart_result())
    def test_export_spc_chart_produces_valid_png(self, spc: SPCChartResult):
        """Any valid SPCChartResult exports to non-empty PNG bytes.

        **Validates: Requirements 8.2**
        """
        result = self.exporter.export_spc_chart(spc)
        assert isinstance(result, bytes)
        assert len(result) > 0
        assert result[:4] == PNG_HEADER

    @settings(max_examples=5, deadline=None, suppress_health_check=[HealthCheck.too_slow])
    @given(data=st.data())
    def test_create_trend_chart_produces_valid_png(self, data):
        """Trend charts with arbitrary finite x/y values produce valid PNG.

        **Validates: Requirements 8.3**
        """
        n = data.draw(st.integers(min_value=1, max_value=10))
        x_vals = data.draw(st.lists(chart_floats, min_size=n, max_size=n))
        y_vals = data.draw(st.lists(chart_floats, min_size=n, max_size=n))
        title = data.draw(short_text)
        x_label = data.draw(short_text)
        y_label = data.draw(short_text)

        result = self.exporter.create_trend_chart(x_vals, y_vals, title, x_label, y_label)
        assert isinstance(result, bytes)
        assert len(result) > 0
        assert result[:4] == PNG_HEADER

    @settings(max_examples=5, deadline=None, suppress_health_check=[HealthCheck.too_slow])
    @given(data=st.data())
    def test_create_bar_chart_produces_valid_png(self, data):
        """Bar charts with arbitrary categories/values produce valid PNG.

        **Validates: Requirements 8.3**
        """
        n = data.draw(st.integers(min_value=1, max_value=10))
        categories = data.draw(st.lists(short_text, min_size=n, max_size=n))
        values = data.draw(st.lists(chart_floats, min_size=n, max_size=n))
        title = data.draw(short_text)

        result = self.exporter.create_bar_chart(categories, values, title)
        assert isinstance(result, bytes)
        assert len(result) > 0
        assert result[:4] == PNG_HEADER
