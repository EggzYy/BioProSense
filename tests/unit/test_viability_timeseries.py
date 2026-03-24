"""Unit tests for viability parameter in synthetic time-series generation.

Task 4.1: Viability key present with correct array length.
Task 4.2: Viability values are biologically plausible.
Task 4.3: _PARAMETER_UNITS includes viability mapping.
"""

from __future__ import annotations

import numpy as np
import pytest

from src.modules.bioprocess.synthetic.timeseries import (
    PARAMETER_SPECS,
    TimeSeriesGenerator,
)
from src.modules.bioprocess.synthetic.persistence import _PARAMETER_UNITS

# Fixed seed for deterministic tests
SEED = 42
DURATION = 14
FREQ = 0.0167
PRODUCT = "mAb-A"


def _make_result(quality: str = "normal", seed: int = SEED) -> dict[str, np.ndarray]:
    gen = TimeSeriesGenerator(np.random.RandomState(seed))
    return gen.generate_batch_timeseries(DURATION, FREQ, PRODUCT, quality)


# ---------------------------------------------------------------------------
# Task 4.1 — viability key present with correct array length
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestViabilityPresence:
    """Verify generate_batch_timeseries() output contains viability."""

    def test_viability_key_in_output(self):
        result = _make_result()
        assert "viability" in result

    def test_viability_length_matches_timestamps(self):
        result = _make_result()
        assert len(result["viability"]) == len(result["timestamps"])

    def test_viability_length_matches_other_params(self):
        result = _make_result()
        for param in ("pH", "DO", "temperature", "glucose", "lactate", "VCD", "titer", "DCW"):
            assert len(result["viability"]) == len(result[param]), (
                f"viability length != {param} length"
            )


# ---------------------------------------------------------------------------
# Task 4.2 — viability values are biologically plausible
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestViabilityBiologicalPlausibility:
    """Verify viability trajectory is realistic for cell culture."""

    def test_all_values_in_valid_range(self):
        result = _make_result()
        arr = result["viability"]
        assert arr.min() >= 0.0
        assert arr.max() <= 100.0

    def test_starts_high(self):
        """Viability should start above 85% (cells are healthy at inoculation)."""
        result = _make_result()
        assert result["viability"][0] > 85.0

    def test_no_nan_values(self):
        result = _make_result()
        assert not np.any(np.isnan(result["viability"]))

    def test_quality_outcome_influences_trajectory(self):
        """High quality batches should end with higher viability than low quality."""
        high = _make_result(quality="high", seed=99)
        low = _make_result(quality="low", seed=99)

        # Compare the mean of the last 10% of the trajectory
        n = len(high["viability"])
        tail = max(1, n // 10)
        high_tail_mean = np.mean(high["viability"][-tail:])
        low_tail_mean = np.mean(low["viability"][-tail:])

        assert high_tail_mean > low_tail_mean, (
            f"High quality tail mean ({high_tail_mean:.1f}) should exceed "
            f"low quality tail mean ({low_tail_mean:.1f})"
        )

    def test_viability_spec_range(self):
        """PARAMETER_SPECS viability entry should define [0, 100]."""
        spec = PARAMETER_SPECS["viability"]
        assert spec.min_value == 0.0
        assert spec.max_value == 100.0
        assert spec.unit == "%"


# ---------------------------------------------------------------------------
# Task 4.3 — _PARAMETER_UNITS includes viability
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestParameterUnitsViability:
    """Verify persistence layer knows the viability unit."""

    def test_viability_in_parameter_units(self):
        assert "viability" in _PARAMETER_UNITS

    def test_viability_unit_is_percent(self):
        assert _PARAMETER_UNITS["viability"] == "%"
