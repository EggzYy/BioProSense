"""Performance tests for synthetic data generation.

Validates:
- Req 8.1: Single 14-day batch at 1Hz completes within 120 seconds
- Req 8.1: Single 14-day batch at ~1/minute (0.0167 Hz) completes within 30 seconds
- Req 20.1, 20.4, 20.9: (Frontend perf covered in Playwright E2E tests)
"""

import time

import numpy as np
import pytest

from src.modules.bioprocess.synthetic.timeseries import TimeSeriesGenerator


@pytest.mark.slow
@pytest.mark.timeout(180)
def test_batch_generation_14_days_1hz_under_120s():
    """Generate a 14-day batch at 1 Hz and verify it completes within 120 seconds.

    This produces ~1,209,600 data points (14 * 86400) — a CPU-intensive workload.
    The 120-second threshold is generous to accommodate CI variability.

    **Validates: Requirements 8.1, 20.1**
    """
    rng = np.random.RandomState(42)
    gen = TimeSeriesGenerator(rng)

    start = time.perf_counter()
    data = gen.generate_batch_timeseries(
        duration_days=14,
        sampling_frequency_hz=1.0,
        product_type="mAb-A",
        quality_outcome="normal",
    )
    elapsed = time.perf_counter() - start

    # Verify data was actually generated
    assert "timestamps" in data
    assert "pH" in data
    assert "VCD" in data
    assert "titer" in data

    expected_points = 14 * 86400  # 1,209,600
    # Allow small tolerance on point count (linspace endpoint handling)
    assert len(data["timestamps"]) >= expected_points - 1

    assert elapsed < 120.0, f"Generation took {elapsed:.2f}s, expected < 120s"


@pytest.mark.slow
@pytest.mark.timeout(60)
def test_batch_generation_14_days_per_minute_under_30s():
    """Generate a 14-day batch at ~1/minute (0.0167 Hz) within 30 seconds.

    This produces ~20,160 data points (14 * 24 * 60) — much lighter than 1 Hz.

    **Validates: Requirement 8.1**
    """
    rng = np.random.RandomState(42)
    gen = TimeSeriesGenerator(rng)

    start = time.perf_counter()
    data = gen.generate_batch_timeseries(
        duration_days=14,
        sampling_frequency_hz=0.0167,
        product_type="mAb-A",
        quality_outcome="normal",
    )
    elapsed = time.perf_counter() - start

    # Verify data was actually generated
    assert "timestamps" in data
    assert len(data["timestamps"]) > 0

    assert elapsed < 30.0, f"Generation took {elapsed:.2f}s, expected < 30s"
