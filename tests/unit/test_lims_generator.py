"""Unit tests for the LIMS synthetic data generator.

Validates HPLC, flow cytometry, and mass spectrometry result generation
including timeline alignment, VCD correlation, and quality outcome effects.
"""

from datetime import datetime, timezone

import numpy as np
import pytest

from src.modules.bioprocess.synthetic.lims import (
    LIMSDataGenerator,
    LIMSDataSet,
)


@pytest.fixture()
def rng() -> np.random.RandomState:
    return np.random.RandomState(42)


@pytest.fixture()
def generator(rng: np.random.RandomState) -> LIMSDataGenerator:
    return LIMSDataGenerator(rng)


@pytest.fixture()
def start_time() -> datetime:
    return datetime(2025, 1, 1, tzinfo=timezone.utc)


@pytest.fixture()
def sample_timeseries() -> dict[str, np.ndarray]:
    """Minimal 14-day timeseries with 100 points for testing."""
    n = 100
    timestamps = np.linspace(0.0, 14.0, n)
    t_norm = timestamps / 14.0
    vcd = 12.0 / (1.0 + np.exp(-10.0 * (t_norm - 0.35)))
    titer = np.cumsum(vcd) / n * 0.35
    return {"timestamps": timestamps, "VCD": vcd, "titer": titer}


class TestLIMSDataGenerator:
    """Core generation tests."""

    def test_generate_returns_lims_dataset(
        self, generator: LIMSDataGenerator, start_time: datetime,
        sample_timeseries: dict,
    ) -> None:
        result = generator.generate(
            batch_id="BATCH-001", duration_days=14,
            start_time=start_time, timeseries_data=sample_timeseries,
        )
        assert isinstance(result, LIMSDataSet)
        assert result.batch_id == "BATCH-001"
        assert result.total_count > 0

    def test_all_result_types_present(
        self, generator: LIMSDataGenerator, start_time: datetime,
        sample_timeseries: dict,
    ) -> None:
        result = generator.generate(
            batch_id="BATCH-001", duration_days=14,
            start_time=start_time, timeseries_data=sample_timeseries,
        )
        assert len(result.hplc_results) > 0
        assert len(result.flow_cytometry_results) > 0
        assert len(result.mass_spec_results) > 0

    def test_all_results_have_correct_batch_id(
        self, generator: LIMSDataGenerator, start_time: datetime,
        sample_timeseries: dict,
    ) -> None:
        result = generator.generate(
            batch_id="TEST-B42", duration_days=14,
            start_time=start_time, timeseries_data=sample_timeseries,
        )
        for sample in result.all_results:
            assert sample.batch_id == "TEST-B42"

    def test_timestamps_within_batch_window(
        self, generator: LIMSDataGenerator, start_time: datetime,
        sample_timeseries: dict,
    ) -> None:
        from datetime import timedelta
        end_time = start_time + timedelta(days=15)  # allow some margin
        result = generator.generate(
            batch_id="BATCH-001", duration_days=14,
            start_time=start_time, timeseries_data=sample_timeseries,
        )
        for sample in result.all_results:
            assert start_time <= sample.analysis_timestamp <= end_time


class TestHPLCGeneration:
    """HPLC-specific tests."""

    def test_hplc_parameters_present(
        self, generator: LIMSDataGenerator, start_time: datetime,
        sample_timeseries: dict,
    ) -> None:
        result = generator.generate(
            batch_id="BATCH-001", duration_days=14,
            start_time=start_time, timeseries_data=sample_timeseries,
        )
        param_names = {s.parameter_name for s in result.hplc_results}
        assert "titer" in param_names
        assert "aggregates" in param_names
        assert "charge_variants" in param_names
        assert "purity" in param_names

    def test_hplc_daily_sampling(
        self, generator: LIMSDataGenerator, start_time: datetime,
        sample_timeseries: dict,
    ) -> None:
        result = generator.generate(
            batch_id="BATCH-001", duration_days=14,
            start_time=start_time, timeseries_data=sample_timeseries,
        )
        # 15 days (0-14) × 4 parameters = 60 HPLC results
        assert len(result.hplc_results) == 60

    def test_hplc_values_in_range(
        self, generator: LIMSDataGenerator, start_time: datetime,
        sample_timeseries: dict,
    ) -> None:
        result = generator.generate(
            batch_id="BATCH-001", duration_days=14,
            start_time=start_time, timeseries_data=sample_timeseries,
        )
        for s in result.hplc_results:
            if s.parameter_name == "titer":
                assert 0.0 <= s.parameter_value <= 8.0
            elif s.parameter_name == "aggregates":
                assert 0.5 <= s.parameter_value <= 8.0
            elif s.parameter_name == "charge_variants":
                assert 10.0 <= s.parameter_value <= 40.0
            elif s.parameter_name == "purity":
                assert 85.0 <= s.parameter_value <= 99.5


class TestFlowCytometryGeneration:
    """Flow cytometry-specific tests."""

    def test_flow_parameters_present(
        self, generator: LIMSDataGenerator, start_time: datetime,
        sample_timeseries: dict,
    ) -> None:
        result = generator.generate(
            batch_id="BATCH-001", duration_days=14,
            start_time=start_time, timeseries_data=sample_timeseries,
        )
        param_names = {s.parameter_name for s in result.flow_cytometry_results}
        assert "VCD" in param_names
        assert "viability" in param_names

    def test_flow_vcd_correlates_with_online(
        self, generator: LIMSDataGenerator, start_time: datetime,
        sample_timeseries: dict,
    ) -> None:
        """Flow cytometry VCD should roughly track the online VCD trajectory."""
        result = generator.generate(
            batch_id="BATCH-001", duration_days=14,
            start_time=start_time, timeseries_data=sample_timeseries,
        )
        flow_vcds = [
            s.parameter_value for s in result.flow_cytometry_results
            if s.parameter_name == "VCD"
        ]
        # VCD should increase from early to mid-batch
        early = flow_vcds[:3]
        mid = flow_vcds[5:8]
        assert np.mean(mid) > np.mean(early)

    def test_flow_values_in_range(
        self, generator: LIMSDataGenerator, start_time: datetime,
        sample_timeseries: dict,
    ) -> None:
        result = generator.generate(
            batch_id="BATCH-001", duration_days=14,
            start_time=start_time, timeseries_data=sample_timeseries,
        )
        for s in result.flow_cytometry_results:
            if s.parameter_name == "VCD":
                assert 0.0 <= s.parameter_value <= 20.0
            elif s.parameter_name == "viability":
                assert 30.0 <= s.parameter_value <= 100.0


class TestMassSpecGeneration:
    """Mass spectrometry-specific tests."""

    def test_mass_spec_parameters_present(
        self, generator: LIMSDataGenerator, start_time: datetime,
        sample_timeseries: dict,
    ) -> None:
        result = generator.generate(
            batch_id="BATCH-001", duration_days=14,
            start_time=start_time, timeseries_data=sample_timeseries,
        )
        param_names = {s.parameter_name for s in result.mass_spec_results}
        assert "HCP" in param_names
        assert "glycosylation_g0f" in param_names
        assert "glycosylation_g1f" in param_names
        assert "deamidation" in param_names

    def test_mass_spec_fewer_timepoints_than_hplc(
        self, generator: LIMSDataGenerator, start_time: datetime,
        sample_timeseries: dict,
    ) -> None:
        result = generator.generate(
            batch_id="BATCH-001", duration_days=14,
            start_time=start_time, timeseries_data=sample_timeseries,
        )
        # Mass spec runs at key timepoints only (days 0, 3, 7, 10, 14)
        assert len(result.mass_spec_results) < len(result.hplc_results)

    def test_mass_spec_values_in_range(
        self, generator: LIMSDataGenerator, start_time: datetime,
        sample_timeseries: dict,
    ) -> None:
        result = generator.generate(
            batch_id="BATCH-001", duration_days=14,
            start_time=start_time, timeseries_data=sample_timeseries,
        )
        for s in result.mass_spec_results:
            if s.parameter_name == "HCP":
                assert 5.0 <= s.parameter_value <= 200.0
            elif s.parameter_name == "glycosylation_g0f":
                assert 20.0 <= s.parameter_value <= 60.0
            elif s.parameter_name == "glycosylation_g1f":
                assert 15.0 <= s.parameter_value <= 45.0
            elif s.parameter_name == "deamidation":
                assert 0.5 <= s.parameter_value <= 10.0


class TestQualityOutcomeEffects:
    """Quality outcome should influence LIMS values."""

    @pytest.mark.parametrize("outcome", ["high", "normal", "low"])
    def test_generation_succeeds_for_all_outcomes(
        self, generator: LIMSDataGenerator, start_time: datetime,
        sample_timeseries: dict, outcome: str,
    ) -> None:
        result = generator.generate(
            batch_id="BATCH-001", duration_days=14,
            start_time=start_time, timeseries_data=sample_timeseries,
            quality_outcome=outcome,
        )
        assert result.total_count > 0

    def test_high_quality_has_lower_hcp(
        self, start_time: datetime, sample_timeseries: dict,
    ) -> None:
        """High quality batches should have lower HCP on average."""
        high_hcps = []
        low_hcps = []
        for seed in range(10):
            rng = np.random.RandomState(seed)
            gen = LIMSDataGenerator(rng)
            high = gen.generate(
                "B-H", 14, start_time, sample_timeseries, quality_outcome="high",
            )
            high_hcps.extend(
                s.parameter_value for s in high.mass_spec_results
                if s.parameter_name == "HCP"
            )
            rng2 = np.random.RandomState(seed + 1000)
            gen2 = LIMSDataGenerator(rng2)
            low = gen2.generate(
                "B-L", 14, start_time, sample_timeseries, quality_outcome="low",
            )
            low_hcps.extend(
                s.parameter_value for s in low.mass_spec_results
                if s.parameter_name == "HCP"
            )
        assert np.mean(high_hcps) < np.mean(low_hcps)


class TestShortBatch:
    """Edge case: batch shorter than 14 days."""

    def test_short_batch_generates_correctly(
        self, generator: LIMSDataGenerator, start_time: datetime,
    ) -> None:
        ts = np.linspace(0.0, 5.0, 50)
        vcd = np.full(50, 5.0)
        titer = np.linspace(0.0, 2.0, 50)
        data = {"timestamps": ts, "VCD": vcd, "titer": titer}
        result = generator.generate(
            batch_id="SHORT-001", duration_days=5,
            start_time=start_time, timeseries_data=data,
        )
        assert result.total_count > 0
        # Only days 0-5 should be sampled
        for s in result.all_results:
            day_offset = (s.analysis_timestamp - start_time).total_seconds() / 86400
            assert day_offset <= 6.0  # allow margin for hour offset


class TestDeterminism:
    """Same seed should produce identical LIMS data."""

    def test_same_seed_same_results(
        self, start_time: datetime, sample_timeseries: dict,
    ) -> None:
        gen1 = LIMSDataGenerator(np.random.RandomState(99))
        gen2 = LIMSDataGenerator(np.random.RandomState(99))
        r1 = gen1.generate("B-001", 14, start_time, sample_timeseries)
        r2 = gen2.generate("B-001", 14, start_time, sample_timeseries)
        assert r1.total_count == r2.total_count
        for s1, s2 in zip(r1.all_results, r2.all_results):
            assert s1.parameter_value == s2.parameter_value
            assert s1.parameter_name == s2.parameter_name


class TestBatchConfigIntegration:
    """Verify LIMS generation respects the include_lims_data flag on BatchConfig."""

    def test_include_lims_data_flag_defaults_true(self) -> None:
        from src.modules.bioprocess.synthetic.models import BatchConfig
        config = BatchConfig(
            product="mAb-A", facility="FAC-01",
            scale_liters=2000, duration_days=14,
            sampling_frequency_hz=0.1, scenario="normal",
        )
        assert config.include_lims_data is True

    def test_include_lims_data_flag_can_be_disabled(self) -> None:
        from src.modules.bioprocess.synthetic.models import BatchConfig
        config = BatchConfig(
            product="mAb-A", facility="FAC-01",
            scale_liters=2000, duration_days=14,
            sampling_frequency_hz=0.1, scenario="normal",
            include_lims_data=False,
        )
        assert config.include_lims_data is False

    def test_conditional_lims_generation(
        self, generator: LIMSDataGenerator, start_time: datetime,
        sample_timeseries: dict,
    ) -> None:
        """Simulate the orchestrator pattern: only generate LIMS when flag is True."""
        from src.modules.bioprocess.synthetic.models import BatchConfig

        config_with = BatchConfig(
            product="mAb-A", facility="FAC-01",
            scale_liters=2000, duration_days=14,
            sampling_frequency_hz=0.1, include_lims_data=True,
        )
        config_without = BatchConfig(
            product="mAb-A", facility="FAC-01",
            scale_liters=2000, duration_days=14,
            sampling_frequency_hz=0.1, include_lims_data=False,
        )

        # With LIMS enabled
        lims_data = None
        if config_with.include_lims_data:
            lims_data = generator.generate(
                batch_id="B-WITH", duration_days=config_with.duration_days,
                start_time=start_time, timeseries_data=sample_timeseries,
            )
        assert lims_data is not None
        assert lims_data.total_count > 0

        # With LIMS disabled
        lims_data_off = None
        if config_without.include_lims_data:
            lims_data_off = generator.generate(
                batch_id="B-WITHOUT", duration_days=config_without.duration_days,
                start_time=start_time, timeseries_data=sample_timeseries,
            )
        assert lims_data_off is None
