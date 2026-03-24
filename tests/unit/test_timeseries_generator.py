"""Unit tests for TimeSeriesGenerator.

Covers requirements 2.1-2.11:
- 2.1 Sensor readings at specified frequency for entire batch duration
- 2.2 pH trajectories between 6.5 and 7.5
- 2.3 DO trajectories between 20% and 80%
- 2.4 Temperature trajectories between 35°C and 38°C
- 2.5 Glucose trajectories between 0 and 10 g/L (consumption)
- 2.6 Lactate trajectories between 0 and 3 g/L (accumulation then consumption)
- 2.7 VCD trajectories between 0 and 20 (growth and decline phases)
- 2.8 Titer trajectories between 0 and 8 g/L (accumulation)
- 2.9 Realistic measurement noise
- 2.10 Monotonically increasing timestamps
- 2.11 No data gaps in time series
- 3.2 Titer-VCD correlation > 0.5
"""

import numpy as np
import pytest
from scipy import stats

from src.modules.bioprocess.synthetic.timeseries import (
    PARAMETER_SPECS,
    REQUIRED_PARAMETERS,
    TimeSeriesGenerator,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture()
def rng() -> np.random.RandomState:
    return np.random.RandomState(42)


@pytest.fixture()
def generator(rng: np.random.RandomState) -> TimeSeriesGenerator:
    return TimeSeriesGenerator(rng)


@pytest.fixture()
def batch_data(generator: TimeSeriesGenerator) -> dict[str, np.ndarray]:
    """Standard 14-day batch at low frequency for fast tests."""
    return generator.generate_batch_timeseries(
        duration_days=14,
        sampling_frequency_hz=0.0167,
        product_type="mAb-A",
        quality_outcome="normal",
    )


# ---------------------------------------------------------------------------
# Parameter specs
# ---------------------------------------------------------------------------

@pytest.mark.unit
class TestParameterSpecs:
    def test_all_required_parameters_have_specs(self) -> None:
        for param in REQUIRED_PARAMETERS:
            assert param in PARAMETER_SPECS

    def test_specs_have_valid_ranges(self) -> None:
        for name, spec in PARAMETER_SPECS.items():
            assert spec.max_value > spec.min_value, f"{name} range invalid"
            assert spec.noise_std >= 0, f"{name} noise_std negative"


# ---------------------------------------------------------------------------
# Completeness (Req 2.1, 2.11)
# ---------------------------------------------------------------------------

@pytest.mark.unit
class TestCompleteness:
    def test_all_required_parameters_present(
        self, batch_data: dict[str, np.ndarray],
    ) -> None:
        for param in REQUIRED_PARAMETERS:
            assert param in batch_data, f"Missing parameter: {param}"

    def test_timestamps_present(self, batch_data: dict[str, np.ndarray]) -> None:
        assert "timestamps" in batch_data

    def test_all_arrays_same_length_as_timestamps(
        self, batch_data: dict[str, np.ndarray],
    ) -> None:
        n = len(batch_data["timestamps"])
        for name, arr in batch_data.items():
            if name == "timestamps":
                continue
            assert len(arr) == n, f"{name} length {len(arr)} != {n}"

    def test_no_nan_values_in_normal_batch(
        self, batch_data: dict[str, np.ndarray],
    ) -> None:
        for name, arr in batch_data.items():
            assert not np.any(np.isnan(arr)), f"{name} contains NaN"

    def test_no_inf_values(self, batch_data: dict[str, np.ndarray]) -> None:
        for name, arr in batch_data.items():
            assert not np.any(np.isinf(arr)), f"{name} contains Inf"


# ---------------------------------------------------------------------------
# Temporal consistency (Req 2.10)
# ---------------------------------------------------------------------------

@pytest.mark.unit
class TestTemporalConsistency:
    def test_timestamps_monotonically_increasing(
        self, batch_data: dict[str, np.ndarray],
    ) -> None:
        ts = batch_data["timestamps"]
        diffs = np.diff(ts)
        assert np.all(diffs > 0)

    def test_no_duplicate_timestamps(
        self, batch_data: dict[str, np.ndarray],
    ) -> None:
        ts = batch_data["timestamps"]
        assert len(ts) == len(np.unique(ts))

    def test_timestamps_span_full_duration(
        self, batch_data: dict[str, np.ndarray],
    ) -> None:
        ts = batch_data["timestamps"]
        assert ts[0] == pytest.approx(0.0)
        assert ts[-1] == pytest.approx(14.0)


# ---------------------------------------------------------------------------
# Parameter range validation (Req 2.2-2.8)
# ---------------------------------------------------------------------------

@pytest.mark.unit
class TestParameterRanges:
    def test_ph_in_range(self, batch_data: dict[str, np.ndarray]) -> None:
        ph = batch_data["pH"]
        assert ph.min() >= 6.5
        assert ph.max() <= 7.5

    def test_do_in_range(self, batch_data: dict[str, np.ndarray]) -> None:
        do = batch_data["DO"]
        assert do.min() >= 20.0
        assert do.max() <= 80.0

    def test_temperature_in_range(self, batch_data: dict[str, np.ndarray]) -> None:
        temp = batch_data["temperature"]
        assert temp.min() >= 35.0
        assert temp.max() <= 38.0

    def test_glucose_in_range(self, batch_data: dict[str, np.ndarray]) -> None:
        glucose = batch_data["glucose"]
        assert glucose.min() >= 0.0
        assert glucose.max() <= 10.0

    def test_lactate_in_range(self, batch_data: dict[str, np.ndarray]) -> None:
        lactate = batch_data["lactate"]
        assert lactate.min() >= 0.0
        assert lactate.max() <= 3.0

    def test_vcd_in_range(self, batch_data: dict[str, np.ndarray]) -> None:
        vcd = batch_data["VCD"]
        assert vcd.min() >= 0.0
        assert vcd.max() <= 20.0

    def test_titer_in_range(self, batch_data: dict[str, np.ndarray]) -> None:
        titer = batch_data["titer"]
        assert titer.min() >= 0.0
        assert titer.max() <= 8.0

    def test_dcw_in_range(self, batch_data: dict[str, np.ndarray]) -> None:
        dcw = batch_data["DCW"]
        assert dcw.min() >= 0.0
        assert dcw.max() <= 15.0

    def test_viability_in_range(self, batch_data: dict[str, np.ndarray]) -> None:
        viability = batch_data["viability"]
        assert viability.min() >= 0.0
        assert viability.max() <= 100.0


# ---------------------------------------------------------------------------
# Trajectory shape validation (Req 2.5-2.8)
# ---------------------------------------------------------------------------

@pytest.mark.unit
class TestTrajectoryShapes:
    def test_glucose_decreases_over_time(
        self, batch_data: dict[str, np.ndarray],
    ) -> None:
        glucose = batch_data["glucose"]
        # First quarter should be higher than last quarter on average
        q1 = np.mean(glucose[: len(glucose) // 4])
        q4 = np.mean(glucose[-len(glucose) // 4 :])
        assert q1 > q4

    def test_titer_increases_over_time(
        self, batch_data: dict[str, np.ndarray],
    ) -> None:
        titer = batch_data["titer"]
        q1 = np.mean(titer[: len(titer) // 4])
        q4 = np.mean(titer[-len(titer) // 4 :])
        assert q4 > q1

    def test_vcd_shows_growth_then_decline(
        self, batch_data: dict[str, np.ndarray],
    ) -> None:
        vcd = batch_data["VCD"]
        n = len(vcd)
        # Mid-batch VCD should be higher than both start and end
        early = np.mean(vcd[: n // 5])
        mid = np.mean(vcd[n // 3 : 2 * n // 3])
        late = np.mean(vcd[-n // 5 :])
        assert mid > early
        assert mid > late


# ---------------------------------------------------------------------------
# Correlation enforcement (Req 3.2)
# ---------------------------------------------------------------------------

@pytest.mark.unit
class TestCorrelation:
    def test_titer_vcd_positive_correlation(self) -> None:
        """Across multiple seeds, final titer should correlate with peak VCD."""
        final_titers = []
        peak_vcds = []
        for seed in range(20):
            rng = np.random.RandomState(seed)
            gen = TimeSeriesGenerator(rng)
            data = gen.generate_batch_timeseries(14, 0.0167, "mAb-A", "normal")
            final_titers.append(data["titer"][-1])
            peak_vcds.append(data["VCD"].max())

        corr, _ = stats.pearsonr(final_titers, peak_vcds)
        assert corr > 0.5, f"Titer-VCD correlation {corr:.3f} <= 0.5"


# ---------------------------------------------------------------------------
# Noise addition (Req 2.9)
# ---------------------------------------------------------------------------

@pytest.mark.unit
class TestNoise:
    def test_noise_adds_variability(self, generator: TimeSeriesGenerator) -> None:
        """Noise should make trajectories non-constant even for stable params."""
        data = generator.generate_batch_timeseries(14, 0.0167, "mAb-A", "normal")
        # Temperature is "stable" but should have some noise
        temp = data["temperature"]
        assert np.std(temp) > 0.0

    def test_noise_is_parameter_specific(self) -> None:
        """Different parameters should have different noise levels."""
        rng = np.random.RandomState(42)
        gen = TimeSeriesGenerator(rng)
        data = gen.generate_batch_timeseries(14, 0.0167, "mAb-A", "normal")
        # pH noise should be much smaller than DO noise
        ph_std = np.std(data["pH"])
        do_std = np.std(data["DO"])
        assert do_std > ph_std


# ---------------------------------------------------------------------------
# Quality outcome effects
# ---------------------------------------------------------------------------

@pytest.mark.unit
class TestQualityOutcome:
    def test_high_quality_higher_peak_vcd(self) -> None:
        rng_h = np.random.RandomState(42)
        gen_h = TimeSeriesGenerator(rng_h)
        data_h = gen_h.generate_batch_timeseries(14, 0.0167, "mAb-A", "high")

        rng_l = np.random.RandomState(42)
        gen_l = TimeSeriesGenerator(rng_l)
        data_l = gen_l.generate_batch_timeseries(14, 0.0167, "mAb-A", "low")

        assert data_h["VCD"].max() > data_l["VCD"].max()

    def test_high_quality_higher_final_titer(self) -> None:
        rng_h = np.random.RandomState(42)
        gen_h = TimeSeriesGenerator(rng_h)
        data_h = gen_h.generate_batch_timeseries(14, 0.0167, "mAb-A", "high")

        rng_l = np.random.RandomState(42)
        gen_l = TimeSeriesGenerator(rng_l)
        data_l = gen_l.generate_batch_timeseries(14, 0.0167, "mAb-A", "low")

        assert data_h["titer"][-1] > data_l["titer"][-1]


# ---------------------------------------------------------------------------
# Determinism (Req 7.1)
# ---------------------------------------------------------------------------

@pytest.mark.unit
class TestDeterminism:
    def test_same_seed_same_output(self) -> None:
        gen1 = TimeSeriesGenerator(np.random.RandomState(42))
        gen2 = TimeSeriesGenerator(np.random.RandomState(42))
        d1 = gen1.generate_batch_timeseries(14, 0.0167, "mAb-A", "normal")
        d2 = gen2.generate_batch_timeseries(14, 0.0167, "mAb-A", "normal")
        for param in REQUIRED_PARAMETERS:
            np.testing.assert_array_equal(d1[param], d2[param])

    def test_different_seeds_different_output(self) -> None:
        gen1 = TimeSeriesGenerator(np.random.RandomState(1))
        gen2 = TimeSeriesGenerator(np.random.RandomState(2))
        d1 = gen1.generate_batch_timeseries(14, 0.0167, "mAb-A", "normal")
        d2 = gen2.generate_batch_timeseries(14, 0.0167, "mAb-A", "normal")
        assert not np.array_equal(d1["titer"], d2["titer"])


# ---------------------------------------------------------------------------
# Edge cases
# ---------------------------------------------------------------------------

@pytest.mark.unit
class TestEdgeCases:
    def test_minimum_duration(self, rng: np.random.RandomState) -> None:
        gen = TimeSeriesGenerator(rng)
        data = gen.generate_batch_timeseries(1, 0.0167, "mAb-A", "normal")
        assert len(data["timestamps"]) >= 2

    def test_n_points_calculation(self) -> None:
        # 14 days at 0.0167 Hz ≈ 14 * 86400 * 0.0167 ≈ 20,200 points
        n = TimeSeriesGenerator._calc_n_points(14, 0.0167)
        assert n > 20000
        assert n < 25000

    def test_n_points_minimum_two(self) -> None:
        n = TimeSeriesGenerator._calc_n_points(1, 0.0000001)
        assert n >= 2
