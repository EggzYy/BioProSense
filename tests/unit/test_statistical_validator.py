"""Unit tests for StatisticalValidator.

Covers requirements:
- 2.2-2.8 Parameter range validation
- 2.10 Temporal consistency (monotonic timestamps)
- 2.11 Completeness (no missing parameters)
- 3.1 Final titer CV < 15%
- 3.2 Titer-VCD correlation > 0.5
- 3.5 Batch-to-batch variability
"""

import numpy as np
import pytest

from src.modules.bioprocess.synthetic.statistical import (
    PopulationValidationResult,
    StatisticalValidator,
    ValidationResult,
)
from src.modules.bioprocess.synthetic.timeseries import (
    PARAMETER_SPECS,
    REQUIRED_PARAMETERS,
    TimeSeriesGenerator,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture()
def validator() -> StatisticalValidator:
    return StatisticalValidator()


@pytest.fixture()
def valid_batch_data() -> dict[str, np.ndarray]:
    """A valid 14-day batch generated with known seed."""
    rng = np.random.RandomState(42)
    gen = TimeSeriesGenerator(rng)
    return gen.generate_batch_timeseries(14, 0.0167, "mAb-A", "normal")


@pytest.fixture()
def minimal_valid_data() -> dict[str, np.ndarray]:
    """Minimal valid data with 10 points for fast tests."""
    n = 10
    ts = np.linspace(0.0, 14.0, n)
    return {
        "timestamps": ts,
        "pH": np.full(n, 7.0),
        "DO": np.full(n, 50.0),
        "temperature": np.full(n, 36.5),
        "glucose": np.linspace(8.0, 1.0, n),
        "lactate": np.linspace(0.0, 1.5, n),
        "VCD": np.concatenate([np.linspace(0.5, 12.0, 7), np.linspace(12.0, 8.0, 3)]),
        "titer": np.linspace(0.0, 4.0, n),
        "DCW": np.linspace(0.3, 7.0, n),
        "viability": np.linspace(98.0, 70.0, n),
    }


# ---------------------------------------------------------------------------
# Single-batch validation — passing cases
# ---------------------------------------------------------------------------

@pytest.mark.unit
class TestValidateBatchPassing:
    def test_valid_generated_batch_passes(
        self, validator: StatisticalValidator, valid_batch_data: dict[str, np.ndarray],
    ) -> None:
        result = validator.validate_batch(valid_batch_data)
        assert isinstance(result, ValidationResult)
        assert result.passed is True
        assert len(result.errors) == 0

    def test_minimal_valid_data_passes(
        self, validator: StatisticalValidator, minimal_valid_data: dict[str, np.ndarray],
    ) -> None:
        result = validator.validate_batch(minimal_valid_data)
        assert result.passed is True

    def test_result_has_warnings_list(
        self, validator: StatisticalValidator, valid_batch_data: dict[str, np.ndarray],
    ) -> None:
        result = validator.validate_batch(valid_batch_data)
        assert isinstance(result.warnings, list)


# ---------------------------------------------------------------------------
# Single-batch validation — completeness errors
# ---------------------------------------------------------------------------

@pytest.mark.unit
class TestValidateBatchCompleteness:
    def test_missing_timestamps_fails(
        self, validator: StatisticalValidator, minimal_valid_data: dict[str, np.ndarray],
    ) -> None:
        del minimal_valid_data["timestamps"]
        result = validator.validate_batch(minimal_valid_data)
        assert result.passed is False
        assert any("timestamps" in e.lower() for e in result.errors)

    def test_missing_required_parameter_fails(
        self, validator: StatisticalValidator, minimal_valid_data: dict[str, np.ndarray],
    ) -> None:
        del minimal_valid_data["pH"]
        result = validator.validate_batch(minimal_valid_data)
        assert result.passed is False
        assert any("pH" in e for e in result.errors)

    def test_missing_multiple_parameters_reports_all(
        self, validator: StatisticalValidator, minimal_valid_data: dict[str, np.ndarray],
    ) -> None:
        del minimal_valid_data["pH"]
        del minimal_valid_data["DO"]
        result = validator.validate_batch(minimal_valid_data)
        assert result.passed is False
        assert len(result.errors) >= 2


# ---------------------------------------------------------------------------
# Single-batch validation — temporal consistency errors
# ---------------------------------------------------------------------------

@pytest.mark.unit
class TestValidateBatchTemporal:
    def test_non_monotonic_timestamps_fails(
        self, validator: StatisticalValidator, minimal_valid_data: dict[str, np.ndarray],
    ) -> None:
        ts = minimal_valid_data["timestamps"]
        ts[5], ts[6] = ts[6], ts[5]  # swap two timestamps
        result = validator.validate_batch(minimal_valid_data)
        assert result.passed is False
        assert any("monotonic" in e.lower() for e in result.errors)

    def test_duplicate_timestamps_fails(
        self, validator: StatisticalValidator, minimal_valid_data: dict[str, np.ndarray],
    ) -> None:
        ts = minimal_valid_data["timestamps"]
        ts[3] = ts[2]  # duplicate
        result = validator.validate_batch(minimal_valid_data)
        assert result.passed is False
        assert any("duplicate" in e.lower() for e in result.errors)

    def test_very_short_timeseries_warns(
        self, validator: StatisticalValidator,
    ) -> None:
        data = {
            "timestamps": np.array([0.0]),
            **{p: np.array([PARAMETER_SPECS[p].min_value + 1.0]) for p in REQUIRED_PARAMETERS},
        }
        result = validator.validate_batch(data)
        assert any("short" in w.lower() for w in result.warnings)


# ---------------------------------------------------------------------------
# Single-batch validation — range errors
# ---------------------------------------------------------------------------

@pytest.mark.unit
class TestValidateBatchRanges:
    def test_ph_below_range_fails(
        self, validator: StatisticalValidator, minimal_valid_data: dict[str, np.ndarray],
    ) -> None:
        minimal_valid_data["pH"][0] = 5.0  # below 6.5
        result = validator.validate_batch(minimal_valid_data)
        assert result.passed is False
        assert any("pH" in e and "below" in e.lower() for e in result.errors)

    def test_ph_above_range_fails(
        self, validator: StatisticalValidator, minimal_valid_data: dict[str, np.ndarray],
    ) -> None:
        minimal_valid_data["pH"][0] = 8.0  # above 7.5
        result = validator.validate_batch(minimal_valid_data)
        assert result.passed is False
        assert any("pH" in e and "above" in e.lower() for e in result.errors)

    def test_nan_values_fail(
        self, validator: StatisticalValidator, minimal_valid_data: dict[str, np.ndarray],
    ) -> None:
        minimal_valid_data["DO"][3] = np.nan
        result = validator.validate_batch(minimal_valid_data)
        assert result.passed is False
        assert any("NaN" in e for e in result.errors)

    def test_inf_values_fail(
        self, validator: StatisticalValidator, minimal_valid_data: dict[str, np.ndarray],
    ) -> None:
        minimal_valid_data["temperature"][0] = np.inf
        result = validator.validate_batch(minimal_valid_data)
        assert result.passed is False
        assert any("Inf" in e for e in result.errors)

    def test_length_mismatch_fails(
        self, validator: StatisticalValidator, minimal_valid_data: dict[str, np.ndarray],
    ) -> None:
        minimal_valid_data["glucose"] = np.array([1.0, 2.0])  # wrong length
        result = validator.validate_batch(minimal_valid_data)
        assert result.passed is False
        assert any("length" in e.lower() for e in result.errors)


# ---------------------------------------------------------------------------
# Population-level validation — passing cases
# ---------------------------------------------------------------------------

@pytest.mark.unit
class TestValidatePopulationPassing:
    def test_valid_population_passes(self, validator: StatisticalValidator) -> None:
        batches = []
        for seed in range(10):
            rng = np.random.RandomState(seed)
            gen = TimeSeriesGenerator(rng)
            data = gen.generate_batch_timeseries(14, 0.0167, "mAb-A", "normal")
            batches.append(data)

        result = validator.validate_batch_population(batches)
        assert isinstance(result, PopulationValidationResult)
        assert result.passed is True
        assert result.titer_cv is not None
        assert result.titer_vcd_correlation is not None

    def test_population_metrics_reasonable(self, validator: StatisticalValidator) -> None:
        batches = []
        for seed in range(15):
            rng = np.random.RandomState(seed)
            gen = TimeSeriesGenerator(rng)
            data = gen.generate_batch_timeseries(14, 0.0167, "mAb-A", "normal")
            batches.append(data)

        result = validator.validate_batch_population(batches)
        assert result.titer_cv is not None
        assert result.titer_cv < 15.0
        assert result.titer_vcd_correlation is not None
        assert result.titer_vcd_correlation > 0.5


# ---------------------------------------------------------------------------
# Population-level validation — failing cases
# ---------------------------------------------------------------------------

@pytest.mark.unit
class TestValidatePopulationFailing:
    def test_single_batch_fails(self, validator: StatisticalValidator) -> None:
        rng = np.random.RandomState(42)
        gen = TimeSeriesGenerator(rng)
        data = gen.generate_batch_timeseries(14, 0.0167, "mAb-A", "normal")
        result = validator.validate_batch_population([data])
        assert result.passed is False
        assert any("at least 2" in e for e in result.errors)

    def test_empty_list_fails(self, validator: StatisticalValidator) -> None:
        result = validator.validate_batch_population([])
        assert result.passed is False

    def test_high_cv_fails(self, validator: StatisticalValidator) -> None:
        """Artificially create batches with wildly different final titers."""
        batches = []
        for i in range(5):
            n = 10
            ts = np.linspace(0.0, 14.0, n)
            # Wildly different final titers to force CV > 15%
            titer_final = 1.0 + i * 3.0
            data = {
                "timestamps": ts,
                "titer": np.linspace(0.0, titer_final, n),
                "VCD": np.full(n, 10.0 + i),
            }
            # Add remaining required params
            for p in REQUIRED_PARAMETERS:
                if p not in data:
                    data[p] = np.full(n, (PARAMETER_SPECS[p].min_value + PARAMETER_SPECS[p].max_value) / 2)
            batches.append(data)

        result = validator.validate_batch_population(batches)
        assert result.titer_cv is not None
        assert result.titer_cv >= 15.0

    def test_missing_titer_or_vcd_warns(self, validator: StatisticalValidator) -> None:
        """Batches missing titer/VCD should be skipped with a warning."""
        n = 10
        ts = np.linspace(0.0, 14.0, n)
        batch_ok = {
            "timestamps": ts,
            "titer": np.linspace(0.0, 4.0, n),
            "VCD": np.full(n, 10.0),
        }
        batch_missing = {
            "timestamps": ts,
            # No titer or VCD
        }
        result = validator.validate_batch_population([batch_ok, batch_missing])
        # Only 1 valid batch → not enough for population stats
        assert result.passed is False
