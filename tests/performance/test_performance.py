"""Performance tests for the Batch Analytics Engine.

Unit-level performance tests using mocked data. They verify that the analytics
algorithms themselves complete within time bounds, not end-to-end API response
times. Mocked DB calls return instantly so measured time is purely computation.

**Validates: Requirements 10.1, 10.2, 10.3, 10.4, 10.5, 10.6**
"""

import time
from datetime import datetime, timedelta

import numpy as np
import pandas as pd
import pytest
from unittest.mock import AsyncMock, MagicMock

from src.models.bioprocess import Batch, ProcessData
from src.modules.bioprocess.analytics.batch_analyzer import BatchAnalyzer
from src.modules.bioprocess.analytics.spc import SPCChartGenerator


# ---------------------------------------------------------------------------
# Helpers – synthetic data generation
# ---------------------------------------------------------------------------

HOURS_14_DAYS = 14 * 24  # 336 data points per parameter


def _make_batch(batch_id: str, titer: float = 4.0, viability: float = 90.0) -> MagicMock:
    """Create a mock Batch object with realistic attributes."""
    batch = MagicMock(spec=Batch)
    batch.batch_id = batch_id
    batch.product = "mAb-A"
    batch.facility = "Site-Alpha"
    batch.bioreactor_id = "BR-2000L-01"
    batch.scale_liters = 2000.0
    batch.final_titer_g_l = titer
    batch.final_viability_pct = viability
    batch.quality_status = "released"
    batch.start_date = datetime(2024, 1, 1)
    batch.end_date = datetime(2024, 1, 15)
    batch.total_impurities_pct = 2.0
    return batch


def _make_process_data_points(
    batch_id: str,
    parameter_name: str,
    n_points: int = HOURS_14_DAYS,
    base_value: float = 7.0,
    noise_std: float = 0.05,
    seed: int = 42,
) -> list[MagicMock]:
    """Create a list of mock ProcessData points with realistic time-series."""
    rng = np.random.RandomState(seed)
    base_time = datetime(2024, 1, 1)
    points = []
    for i in range(n_points):
        dp = MagicMock(spec=ProcessData)
        dp.time = base_time + timedelta(hours=i)
        dp.batch_id = batch_id
        dp.parameter_name = parameter_name
        dp.parameter_value = float(base_value + rng.normal(0, noise_std))
        dp.unit = "unit"
        points.append(dp)
    return points


# Parameter configs: (name, base_value, noise_std)
PARAM_CONFIGS = [
    ("pH", 7.0, 0.05),
    ("DO", 50.0, 3.0),
    ("temperature", 37.0, 0.15),
]


def _build_data_map(
    batch_ids: list[str],
    params: list[tuple[str, float, float]] | None = None,
) -> dict[tuple[str, str], list[MagicMock]]:
    """Build a lookup of (batch_id, param_name) → process data points."""
    if params is None:
        params = PARAM_CONFIGS
    data_map: dict[tuple[str, str], list[MagicMock]] = {}
    for idx, bid in enumerate(batch_ids):
        for pname, base, noise in params:
            data_map[(bid, pname)] = _make_process_data_points(
                bid, pname,
                base_value=base + idx * 0.1,
                noise_std=noise,
                seed=42 + idx,
            )
    return data_map


def _extract_query_filters(query) -> tuple[str | None, str | None]:
    """Best-effort extraction of batch_id and parameter_name from a compiled query.

    Falls back to string-based matching when the clause tree isn't inspectable.
    """
    batch_id = None
    param_name = None

    try:
        q_str = str(query.compile(compile_kwargs={"literal_binds": True}))
    except Exception:
        q_str = str(query)

    # Look for literal string values in the compiled SQL
    import re
    # Match quoted strings in WHERE clause
    literals = re.findall(r"'([^']+)'", q_str)
    for lit in literals:
        # Heuristic: batch IDs contain dashes and digits
        if re.match(r"[A-Z]+-\d+-\d+", lit):
            batch_id = lit
        elif lit in ("pH", "DO", "temperature", "glucose", "lactate", "VCD"):
            param_name = lit

    return batch_id, param_name


def _setup_mock_session(
    batch_ids: list[str],
    params: list[tuple[str, float, float]] | None = None,
) -> AsyncMock:
    """Create a mock DB session that returns the correct data per query.

    Uses query introspection to match (batch_id, parameter_name) and return
    only the relevant process data points.
    """
    session = AsyncMock()

    # Batch lookup
    batches = {
        bid: _make_batch(bid, titer=4.0 + i * 0.3, viability=88.0 + i)
        for i, bid in enumerate(batch_ids)
    }
    session.get = AsyncMock(side_effect=lambda _cls, bid: batches.get(bid))

    # Process data lookup
    data_map = _build_data_map(batch_ids, params)

    # Flat list of all points for queries that can't be matched
    all_points = []
    for pts in data_map.values():
        all_points.extend(pts)

    def _execute_side_effect(query):
        result_mock = MagicMock()
        bid, pname = _extract_query_filters(query)

        if bid and pname and (bid, pname) in data_map:
            result_mock.scalars.return_value.all.return_value = data_map[(bid, pname)]
        elif bid:
            # Return all params for this batch (used by _calculate_process_stability)
            matched = []
            for (b, _p), pts in data_map.items():
                if b == bid:
                    matched.extend(pts)
            result_mock.scalars.return_value.all.return_value = matched
        else:
            # Fallback: return a small default set
            first_key = next(iter(data_map))
            result_mock.scalars.return_value.all.return_value = data_map[first_key]

        return result_mock

    session.execute = AsyncMock(side_effect=_execute_side_effect)
    return session


def _mock_audit_logger() -> AsyncMock:
    logger = AsyncMock()
    logger.log = AsyncMock()
    logger.create_entry = AsyncMock()
    return logger


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def audit_logger():
    return _mock_audit_logger()


@pytest.fixture
def spc_generator(audit_logger):
    return SPCChartGenerator(audit_logger=audit_logger)


@pytest.fixture
def spc_data():
    """336-point time-series for SPC chart testing (14 days, hourly)."""
    rng = np.random.RandomState(42)
    n = HOURS_14_DAYS
    time_index = pd.date_range(start="2024-01-01", periods=n, freq="h")
    values = 50.0 + rng.normal(0, 5, n)
    return pd.Series(values, index=time_index)


# ---------------------------------------------------------------------------
# Performance test classes
# ---------------------------------------------------------------------------

class TestBatchComparisonPerformance:
    """Test batch comparison response times.

    Validates: Requirements 10.1, 10.2
    """

    @pytest.mark.asyncio
    async def test_comparison_2_to_5_batches_under_2s(self, audit_logger):
        """2-5 batch comparison should complete in < 2 seconds."""
        batch_ids = [f"BIO-2024-{i:03d}" for i in range(1, 6)]
        session = _setup_mock_session(batch_ids)
        analyzer = BatchAnalyzer(session, audit_logger)

        start = time.perf_counter()
        result = await analyzer.compare_batches(
            batch_ids=batch_ids,
            metrics=["pH", "DO", "temperature"],
            alignment_method="interpolation",
        )
        elapsed = time.perf_counter() - start

        assert result is not None
        assert len(result.deviation_scores) == 5
        assert elapsed < 2.0, f"Took {elapsed:.2f}s, expected < 2s"

    @pytest.mark.asyncio
    async def test_comparison_10_to_20_batches_under_5s(self, audit_logger):
        """10-20 batch comparison should complete in < 5 seconds."""
        batch_ids = [f"BIO-2024-{i:03d}" for i in range(1, 16)]
        session = _setup_mock_session(batch_ids)
        analyzer = BatchAnalyzer(session, audit_logger)

        start = time.perf_counter()
        result = await analyzer.compare_batches(
            batch_ids=batch_ids,
            metrics=["pH", "DO", "temperature"],
            alignment_method="interpolation",
        )
        elapsed = time.perf_counter() - start

        assert result is not None
        assert len(result.deviation_scores) == 15
        assert elapsed < 5.0, f"Took {elapsed:.2f}s, expected < 5s"


class TestGoldenBatchPerformance:
    """Test golden batch identification response time.

    Validates: Requirement 10.3
    """

    @pytest.mark.asyncio
    async def test_golden_batch_under_3s(self, audit_logger):
        """Golden batch identification should complete in < 3 seconds."""
        batch_ids = [f"BIO-2024-{i:03d}" for i in range(1, 11)]
        session = _setup_mock_session(batch_ids)
        analyzer = BatchAnalyzer(session, audit_logger)

        start = time.perf_counter()
        result = await analyzer.identify_golden_batch(
            candidate_batches=batch_ids,
        )
        elapsed = time.perf_counter() - start

        assert result is not None
        assert result.golden_batch_id in batch_ids
        assert elapsed < 3.0, f"Took {elapsed:.2f}s, expected < 3s"


class TestMultivariateAnalysisPerformance:
    """Test multivariate analysis response time.

    Validates: Requirement 10.4
    """

    @pytest.mark.asyncio
    async def test_mva_under_4s(self, audit_logger):
        """Multivariate analysis should complete in < 4 seconds."""
        batch_id = "BIO-2024-001"
        variables = ["pH", "DO", "temperature"]
        session = _setup_mock_session([batch_id])
        analyzer = BatchAnalyzer(session, audit_logger)

        start = time.perf_counter()
        result = await analyzer.multivariate_analysis(
            batch_id=batch_id,
            variables=variables,
            n_components=3,
        )
        elapsed = time.perf_counter() - start

        assert result is not None
        assert len(result.feature_names) == 3
        assert elapsed < 4.0, f"Took {elapsed:.2f}s, expected < 4s"


class TestDeviationScorePerformance:
    """Test deviation score response time.

    Validates: Requirement 10.5
    """

    @pytest.mark.asyncio
    async def test_deviation_score_under_1s(self, audit_logger):
        """Deviation score calculation should complete in < 1 second."""
        batch_ids = ["BIO-2024-001", "BIO-2024-002"]
        session = _setup_mock_session(batch_ids)
        analyzer = BatchAnalyzer(session, audit_logger)

        start = time.perf_counter()
        result = await analyzer.calculate_deviation_score(
            batch_id="BIO-2024-001",
            reference_batch="BIO-2024-002",
            variables=["pH", "DO", "temperature"],
        )
        elapsed = time.perf_counter() - start

        assert result is not None
        assert "overall_score" in result
        assert elapsed < 1.0, f"Took {elapsed:.2f}s, expected < 1s"


class TestSPCChartPerformance:
    """Test SPC chart generation response time.

    Validates: Requirement 10.6
    """

    def test_spc_chart_under_2s(self, spc_generator, spc_data):
        """SPC chart generation should complete in < 2 seconds.

        A warm-up call is made first to exclude one-time Plotly import
        overhead from the measurement. The requirement targets algorithm
        computation time, not library loading.
        """
        # Warm-up: ensure Plotly internals are loaded
        _warmup_data = pd.Series([1.0, 2.0, 3.0] * 10, index=pd.date_range("2024-01-01", periods=30, freq="h"))
        spc_generator.generate_chart(batch_id="WARMUP", parameter_name="x", data=_warmup_data)

        start = time.perf_counter()
        result = spc_generator.generate_chart(
            batch_id="BIO-2024-001",
            parameter_name="pH",
            data=spc_data,
        )
        elapsed = time.perf_counter() - start

        assert result is not None
        assert result.data_points == len(spc_data)
        assert elapsed < 2.0, f"Took {elapsed:.2f}s, expected < 2s"
