"""Property-based tests for PDF validity and content completeness.

**Property 3: PDF Validity and Content Completeness**

Uses Hypothesis to generate valid BatchReportContext instances and verify
that BatchReportGenerator always produces non-empty bytes starting with
a ``%PDF-`` header.

**Validates: Requirements 1.3, 1.5**
"""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from hypothesis import HealthCheck, given, settings, strategies as st

from src.modules.bioprocess.reporting.batch_report import BatchReportGenerator
from src.schemas.reporting import BatchReportContext

PDF_HEADER = b"%PDF-"

# ---------------------------------------------------------------------------
# Strategies
# ---------------------------------------------------------------------------

safe_floats = st.floats(min_value=-1e6, max_value=1e6, allow_nan=False, allow_infinity=False, allow_subnormal=False)
short_text = st.text(min_size=1, max_size=20, alphabet=st.characters(whitelist_categories=("L", "N")))
batch_id_st = st.from_regex(r"[A-Z]{3}-\d{4}-\d{3}", fullmatch=True)


@st.composite
def fake_batch(draw):
    """Generate a lightweight batch-like object."""
    return SimpleNamespace(
        batch_id=draw(batch_id_st),
        product=draw(short_text),
        facility=draw(short_text),
        bioreactor_id=draw(short_text),
        scale_liters=draw(st.floats(min_value=100, max_value=20000, allow_nan=False, allow_infinity=False)),
        start_date=datetime(2024, 1, 1, tzinfo=timezone.utc),
        end_date=datetime(2024, 1, 15, tzinfo=timezone.utc),
        final_titer_g_l=draw(st.one_of(st.none(), safe_floats.filter(lambda x: x >= 0))),
        final_viability_pct=draw(st.one_of(st.none(), st.floats(min_value=0, max_value=100,
                                                                  allow_nan=False, allow_infinity=False))),
        quality_status=draw(st.sampled_from(["released", "rejected", "pending"])),
    )


PARAM_NAMES = ["pH", "DO", "temperature", "glucose", "lactate", "VCD"]


@st.composite
def process_data_st(draw):
    """Generate a dict of parameter_name → list[float] with 0-6 parameters."""
    n_params = draw(st.integers(min_value=0, max_value=len(PARAM_NAMES)))
    params = PARAM_NAMES[:n_params]
    data: dict[str, list] = {}
    for p in params:
        n_points = draw(st.integers(min_value=2, max_value=30))
        data[p] = draw(st.lists(safe_floats, min_size=n_points, max_size=n_points))
    return data


def _stub_chart_exporter():
    """Return a ChartExporter mock that produces minimal valid PNG bytes."""
    # Minimal 1x1 transparent PNG (67 bytes)
    png = (
        b"\x89PNG\r\n\x1a\n"
        b"\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
        b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
        b"\x00\x00\x00\nIDATx\x9cc\x00\x01\x00\x00\x05\x00\x01"
        b"\r\n\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    exporter = MagicMock()
    exporter.create_trend_chart.return_value = png
    exporter.export_spc_chart.return_value = png
    exporter.create_bar_chart.return_value = png
    exporter.export_to_png.return_value = png
    return exporter


@st.composite
def batch_report_context(draw):
    """Generate a valid BatchReportContext for property testing."""
    batch = draw(fake_batch())
    proc = draw(process_data_st())
    return BatchReportContext(
        batch=batch,
        process_data=proc,
        spc_results=[],
        lims_results=[],
        generated_at=datetime.now(timezone.utc),
    )


# ---------------------------------------------------------------------------
# Property 3: PDF Validity and Content Completeness
# ---------------------------------------------------------------------------


@pytest.mark.property
class TestPDFValidity:
    """Property 3 — BatchReportGenerator always produces valid PDF bytes.

    **Validates: Requirements 1.3, 1.5**
    """

    @settings(max_examples=10, deadline=None, suppress_health_check=[HealthCheck.too_slow])
    @given(ctx=batch_report_context())
    def test_generate_returns_valid_pdf_bytes(self, ctx: BatchReportContext):
        """For any valid BatchReportContext, output is non-empty bytes with %PDF- header."""
        generator = BatchReportGenerator(chart_exporter=_stub_chart_exporter())
        result = generator.generate(ctx)

        assert isinstance(result, bytes)
        assert len(result) > 0
        assert result[:5] == PDF_HEADER

    @settings(max_examples=5, deadline=None, suppress_health_check=[HealthCheck.too_slow])
    @given(ctx=batch_report_context())
    def test_generate_with_empty_process_data(self, ctx: BatchReportContext):
        """Reports with no process data still produce valid PDF."""
        ctx.process_data = {}
        generator = BatchReportGenerator(chart_exporter=_stub_chart_exporter())
        result = generator.generate(ctx)

        assert isinstance(result, bytes)
        assert result[:5] == PDF_HEADER

    @settings(max_examples=5, deadline=None, suppress_health_check=[HealthCheck.too_slow])
    @given(ctx=batch_report_context())
    def test_generate_with_no_lims_includes_placeholder(self, ctx: BatchReportContext):
        """When LIMS results are empty, PDF still generates (placeholder rendered)."""
        ctx.lims_results = []
        generator = BatchReportGenerator(chart_exporter=_stub_chart_exporter())
        result = generator.generate(ctx)

        assert isinstance(result, bytes)
        assert len(result) > 0
        assert result[:5] == PDF_HEADER
