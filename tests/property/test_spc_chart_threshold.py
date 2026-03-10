"""Property-based tests for SPC chart threshold in batch reports.

**Property 4: SPC Chart Threshold**

Uses Hypothesis to generate process data with varying data point counts and
verify that SPC charts are included when >= 10 points and omitted when < 10.

**Validates: Requirements 1.6, 10.5**
"""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, call

import pytest
from hypothesis import HealthCheck, given, settings, strategies as st

from src.modules.bioprocess.analytics.spc import ControlLimits, SPCChartResult, SPCViolation
from src.modules.bioprocess.reporting.batch_report import BatchReportGenerator, SPC_MIN_DATA_POINTS
from src.schemas.reporting import BatchReportContext

safe_floats = st.floats(min_value=-1e6, max_value=1e6, allow_nan=False, allow_infinity=False, allow_subnormal=False)

# Minimal valid PNG for mocking
_STUB_PNG = (
    b"\x89PNG\r\n\x1a\n"
    b"\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
    b"\x00\x00\x00\nIDATx\x9cc\x00\x01\x00\x00\x05\x00\x01"
    b"\r\n\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
)


def _make_batch():
    return SimpleNamespace(
        batch_id="TST-0001-001",
        product="mAb-A",
        facility="Site-Alpha",
        bioreactor_id="BR-2000L-01",
        scale_liters=2000.0,
        start_date=datetime(2024, 1, 1, tzinfo=timezone.utc),
        end_date=datetime(2024, 1, 15, tzinfo=timezone.utc),
        final_titer_g_l=3.5,
        final_viability_pct=92.0,
        quality_status="released",
    )


def _make_spc_result(param_name: str, data_points: int) -> SPCChartResult:
    fig = MagicMock()
    fig.to_image.return_value = _STUB_PNG
    return SPCChartResult(
        figure=fig,
        control_limits=ControlLimits(ucl=10.0, lcl=-10.0, center_line=0.0, sigma=1.0),
        violations=[],
        data_points=data_points,
        parameter_name=param_name,
        batch_id="TST-0001-001",
    )


def _stub_chart_exporter():
    exporter = MagicMock()
    exporter.create_trend_chart.return_value = _STUB_PNG
    exporter.export_spc_chart.return_value = _STUB_PNG
    exporter.create_bar_chart.return_value = _STUB_PNG
    exporter.export_to_png.return_value = _STUB_PNG
    return exporter


# ---------------------------------------------------------------------------
# Property 4: SPC Chart Threshold
# ---------------------------------------------------------------------------


@pytest.mark.property
class TestSPCChartThreshold:
    """Property 4 — SPC charts included iff data_points >= 10.

    **Validates: Requirements 1.6, 10.5**
    """

    @settings(max_examples=15, deadline=None, suppress_health_check=[HealthCheck.too_slow])
    @given(n_points=st.integers(min_value=10, max_value=100))
    def test_spc_chart_included_when_enough_points(self, n_points: int):
        """SPC chart is rendered when parameter has >= 10 data points."""
        exporter = _stub_chart_exporter()
        generator = BatchReportGenerator(chart_exporter=exporter)

        spc = _make_spc_result("pH", n_points)
        ctx = BatchReportContext(
            batch=_make_batch(),
            process_data={"pH": [1.0] * n_points},
            spc_results=[spc],
            lims_results=[],
            generated_at=datetime.now(timezone.utc),
        )

        result = generator.generate(ctx)
        assert result[:5] == b"%PDF-"
        # export_spc_chart should have been called for the qualifying SPC result
        exporter.export_spc_chart.assert_called()

    @settings(max_examples=15, deadline=None, suppress_health_check=[HealthCheck.too_slow])
    @given(n_points=st.integers(min_value=1, max_value=SPC_MIN_DATA_POINTS - 1))
    def test_spc_chart_omitted_when_insufficient_points(self, n_points: int):
        """SPC chart is NOT rendered when parameter has < 10 data points."""
        exporter = _stub_chart_exporter()
        generator = BatchReportGenerator(chart_exporter=exporter)

        spc = _make_spc_result("pH", n_points)
        ctx = BatchReportContext(
            batch=_make_batch(),
            process_data={"pH": [1.0] * max(n_points, 2)},
            spc_results=[spc],
            lims_results=[],
            generated_at=datetime.now(timezone.utc),
        )

        result = generator.generate(ctx)
        assert result[:5] == b"%PDF-"
        # export_spc_chart should NOT have been called
        exporter.export_spc_chart.assert_not_called()

    @settings(max_examples=10, deadline=None, suppress_health_check=[HealthCheck.too_slow])
    @given(
        above=st.integers(min_value=10, max_value=50),
        below=st.integers(min_value=1, max_value=9),
    )
    def test_mixed_spc_results_filters_correctly(self, above: int, below: int):
        """Only SPC results with >= 10 points get their chart exported."""
        exporter = _stub_chart_exporter()
        generator = BatchReportGenerator(chart_exporter=exporter)

        spc_above = _make_spc_result("pH", above)
        spc_below = _make_spc_result("DO", below)

        ctx = BatchReportContext(
            batch=_make_batch(),
            process_data={"pH": [1.0] * above, "DO": [2.0] * max(below, 2)},
            spc_results=[spc_above, spc_below],
            lims_results=[],
            generated_at=datetime.now(timezone.utc),
        )

        result = generator.generate(ctx)
        assert result[:5] == b"%PDF-"

        # Only the above-threshold SPC result should have been exported
        assert exporter.export_spc_chart.call_count == 1
        exporter.export_spc_chart.assert_called_once_with(spc_above)
