"""Unit tests for the ScenarioEngine.

Covers requirements 4.1-4.8:
- 4.1 Normal operation scenario
- 4.2 SPC violation scenario
- 4.3 Equipment failure scenario
- 4.4 Contamination event scenario
- 4.5 Process optimisation scenario
- 4.6 Scenario application modifies trajectories
- 4.7 Custom scenario registration
- 4.8 Deviations at realistic timepoints
"""

import numpy as np
import pytest

from src.modules.bioprocess.synthetic.exceptions import ScenarioNotFoundError
from src.modules.bioprocess.synthetic.scenarios import (
    ScenarioDefinition,
    ScenarioEngine,
    ScenarioType,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture()
def engine() -> ScenarioEngine:
    return ScenarioEngine()


@pytest.fixture()
def base_parameters() -> dict[str, np.ndarray]:
    """14-day batch at ~1 point/day (15 points) with realistic baselines."""
    n = 15
    timestamps = np.linspace(0.0, 14.0, n)
    return {
        "timestamps": timestamps,
        "pH": np.full(n, 7.0),
        "DO": np.full(n, 50.0),
        "temperature": np.full(n, 36.5),
        "glucose": np.linspace(8.0, 1.0, n),
        "lactate": np.linspace(0.0, 1.5, n),
        "VCD": np.concatenate([np.linspace(0.5, 12.0, 10), np.linspace(12.0, 8.0, 5)]),
        "titer": np.linspace(0.0, 4.0, n),
        "DCW": np.linspace(0.3, 7.0, n),
    }


# ---------------------------------------------------------------------------
# 4.1-4.5  Built-in scenario existence & metadata
# ---------------------------------------------------------------------------

class TestBuiltinScenarios:
    """Verify all six built-in scenarios are registered with correct metadata."""

    def test_normal_scenario_exists(self, engine: ScenarioEngine) -> None:
        s = engine.get_scenario("normal")
        assert s.name == "normal"
        assert s.quality_impact == "none"
        assert s.parameter_modifications == {}
        assert s.deviation_timepoints == []

    def test_spc_violation_scenario(self, engine: ScenarioEngine) -> None:
        s = engine.get_scenario("spc_violation")
        assert s.quality_impact == "minor"
        assert "pH" in s.parameter_modifications
        assert "DO" in s.parameter_modifications
        assert len(s.deviation_timepoints) > 0

    def test_equipment_failure_scenario(self, engine: ScenarioEngine) -> None:
        s = engine.get_scenario("equipment_failure")
        assert s.quality_impact == "major"
        assert s.parameter_modifications["DO"].get("dropout") is True
        assert "temperature" in s.parameter_modifications

    def test_contamination_scenario(self, engine: ScenarioEngine) -> None:
        s = engine.get_scenario("contamination")
        assert s.quality_impact == "major"
        assert s.parameter_modifications["pH"]["offset"] < 0  # pH drops
        assert s.parameter_modifications["VCD"]["scale"] < 1  # VCD crashes

    def test_optimization_scenario(self, engine: ScenarioEngine) -> None:
        s = engine.get_scenario("optimization")
        assert s.quality_impact == "none"
        # Noise should be reduced (< 1.0)
        assert s.parameter_modifications["pH"]["noise_multiplier"] < 1.0

    def test_golden_batch_scenario(self, engine: ScenarioEngine) -> None:
        s = engine.get_scenario("golden")
        assert s.quality_impact == "none"
        # All major parameters should have reduced noise
        for param in ("pH", "DO", "temperature", "glucose", "VCD"):
            assert s.parameter_modifications[param]["noise_multiplier"] < 1.0

    def test_list_scenarios_returns_all_six(self, engine: ScenarioEngine) -> None:
        scenarios = engine.list_scenarios()
        names = {s.name for s in scenarios}
        expected = {t.value for t in ScenarioType}
        assert names == expected

    def test_scenario_type_enum_values(self) -> None:
        assert ScenarioType.NORMAL.value == "normal"
        assert ScenarioType.SPC_VIOLATION.value == "spc_violation"
        assert ScenarioType.EQUIPMENT_FAILURE.value == "equipment_failure"
        assert ScenarioType.CONTAMINATION.value == "contamination"
        assert ScenarioType.PROCESS_OPTIMIZATION.value == "optimization"
        assert ScenarioType.GOLDEN_BATCH.value == "golden"


# ---------------------------------------------------------------------------
# 4.6  Scenario application modifies trajectories
# ---------------------------------------------------------------------------

class TestApplyScenario:
    """Verify apply_scenario correctly modifies parameter trajectories."""

    def test_normal_scenario_leaves_data_unchanged(
        self, engine: ScenarioEngine, base_parameters: dict[str, np.ndarray],
    ) -> None:
        scenario = engine.get_scenario("normal")
        result = engine.apply_scenario(base_parameters, scenario, duration_days=14)
        for name in base_parameters:
            np.testing.assert_array_equal(result[name], base_parameters[name])

    def test_spc_violation_shifts_ph(
        self, engine: ScenarioEngine, base_parameters: dict[str, np.ndarray],
    ) -> None:
        scenario = engine.get_scenario("spc_violation")
        result = engine.apply_scenario(base_parameters, scenario, duration_days=14)
        # pH should be shifted upward in the deviation window
        assert np.max(result["pH"]) > np.max(base_parameters["pH"])

    def test_equipment_failure_creates_nan_dropout(
        self, engine: ScenarioEngine, base_parameters: dict[str, np.ndarray],
    ) -> None:
        scenario = engine.get_scenario("equipment_failure")
        result = engine.apply_scenario(base_parameters, scenario, duration_days=14)
        # DO should have NaN values in the dropout window
        assert np.any(np.isnan(result["DO"]))
        # Temperature should be shifted up
        assert np.max(result["temperature"]) > np.max(base_parameters["temperature"])

    def test_contamination_drops_vcd(
        self, engine: ScenarioEngine, base_parameters: dict[str, np.ndarray],
    ) -> None:
        scenario = engine.get_scenario("contamination")
        result = engine.apply_scenario(base_parameters, scenario, duration_days=14)
        # VCD should be reduced in the deviation window (scale=0.3)
        # Find points in the deviation window (days 6-7)
        ts = base_parameters["timestamps"]
        mask = ((ts >= 5.5) & (ts <= 7.5))
        if np.any(mask):
            assert np.mean(result["VCD"][mask]) < np.mean(base_parameters["VCD"][mask])

    def test_optimization_reduces_noise(
        self, engine: ScenarioEngine, base_parameters: dict[str, np.ndarray],
    ) -> None:
        scenario = engine.get_scenario("optimization")
        result = engine.apply_scenario(base_parameters, scenario, duration_days=14)
        # With noise_multiplier < 1, values should be smoothed toward mean
        # pH baseline is constant 7.0, so smoothing keeps it near 7.0
        assert np.allclose(result["pH"], 7.0, atol=0.1)

    def test_golden_batch_boosts_titer(
        self, engine: ScenarioEngine, base_parameters: dict[str, np.ndarray],
    ) -> None:
        scenario = engine.get_scenario("golden")
        result = engine.apply_scenario(base_parameters, scenario, duration_days=14)
        # Titer has scale=1.2, so values in deviation window should increase
        ts = base_parameters["timestamps"]
        mask = (ts >= 0.0) & (ts <= 14.0)
        # At least some titer values should be higher
        assert np.sum(result["titer"][mask] > base_parameters["titer"][mask]) > 0

    def test_apply_does_not_mutate_originals(
        self, engine: ScenarioEngine, base_parameters: dict[str, np.ndarray],
    ) -> None:
        originals = {k: v.copy() for k, v in base_parameters.items()}
        scenario = engine.get_scenario("contamination")
        engine.apply_scenario(base_parameters, scenario, duration_days=14)
        for name in originals:
            np.testing.assert_array_equal(base_parameters[name], originals[name])

    def test_timestamps_are_preserved(
        self, engine: ScenarioEngine, base_parameters: dict[str, np.ndarray],
    ) -> None:
        scenario = engine.get_scenario("spc_violation")
        result = engine.apply_scenario(base_parameters, scenario, duration_days=14)
        np.testing.assert_array_equal(result["timestamps"], base_parameters["timestamps"])


# ---------------------------------------------------------------------------
# 4.7  Custom scenario registration
# ---------------------------------------------------------------------------

class TestCustomScenario:
    """Verify custom scenarios can be registered and applied."""

    def test_register_and_retrieve_custom_scenario(self, engine: ScenarioEngine) -> None:
        custom = ScenarioDefinition(
            name="my_custom",
            description="A custom test scenario",
            parameter_modifications={"pH": {"offset": -1.0}},
            deviation_timepoints=[3, 4],
            quality_impact="minor",
        )
        engine.register_custom_scenario(custom)
        retrieved = engine.get_scenario("my_custom")
        assert retrieved.name == "my_custom"
        assert retrieved.description == "A custom test scenario"

    def test_custom_scenario_appears_in_list(self, engine: ScenarioEngine) -> None:
        custom = ScenarioDefinition(
            name="custom_two",
            description="Another custom scenario",
        )
        engine.register_custom_scenario(custom)
        names = {s.name for s in engine.list_scenarios()}
        assert "custom_two" in names

    def test_custom_scenario_can_overwrite_builtin(self, engine: ScenarioEngine) -> None:
        replacement = ScenarioDefinition(
            name="normal",
            description="Overwritten normal scenario",
            parameter_modifications={"pH": {"offset": 0.5}},
            deviation_timepoints=[1],
            quality_impact="minor",
        )
        engine.register_custom_scenario(replacement)
        s = engine.get_scenario("normal")
        assert s.description == "Overwritten normal scenario"

    def test_custom_scenario_is_applied(
        self, engine: ScenarioEngine, base_parameters: dict[str, np.ndarray],
    ) -> None:
        custom = ScenarioDefinition(
            name="ph_spike",
            description="Spike pH on day 5",
            parameter_modifications={"pH": {"offset": 2.0}},
            deviation_timepoints=[5],
            quality_impact="major",
        )
        engine.register_custom_scenario(custom)
        result = engine.apply_scenario(base_parameters, custom, duration_days=14)
        ts = base_parameters["timestamps"]
        mask = (ts >= 4.5) & (ts <= 5.5)
        if np.any(mask):
            assert np.all(result["pH"][mask] > base_parameters["pH"][mask])


# ---------------------------------------------------------------------------
# 4.8  Deviations at realistic timepoints
# ---------------------------------------------------------------------------

class TestDeviationTimepoints:
    """Verify deviations only affect the specified time windows."""

    def test_deviation_only_in_window(
        self, engine: ScenarioEngine, base_parameters: dict[str, np.ndarray],
    ) -> None:
        """Offset should only apply within ±0.5 days of deviation timepoints."""
        custom = ScenarioDefinition(
            name="precise_offset",
            description="Offset pH on day 10 only",
            parameter_modifications={"pH": {"offset": 5.0}},
            deviation_timepoints=[10],
            quality_impact="minor",
        )
        result = engine.apply_scenario(base_parameters, custom, duration_days=14)
        ts = base_parameters["timestamps"]
        outside_mask = (ts < 9.5) | (ts > 10.5)
        # Points outside the window should be unchanged
        np.testing.assert_array_equal(result["pH"][outside_mask], base_parameters["pH"][outside_mask])

    def test_out_of_range_deviation_days_are_ignored(
        self, engine: ScenarioEngine, base_parameters: dict[str, np.ndarray],
    ) -> None:
        custom = ScenarioDefinition(
            name="oob_days",
            description="Deviation days outside batch range",
            parameter_modifications={"pH": {"offset": 5.0}},
            deviation_timepoints=[-1, 20],
            quality_impact="none",
        )
        result = engine.apply_scenario(base_parameters, custom, duration_days=14)
        np.testing.assert_array_equal(result["pH"], base_parameters["pH"])


# ---------------------------------------------------------------------------
# Error handling
# ---------------------------------------------------------------------------

class TestErrorHandling:
    """Verify proper error handling for invalid inputs."""

    def test_get_unknown_scenario_raises(self, engine: ScenarioEngine) -> None:
        with pytest.raises(ScenarioNotFoundError) as exc_info:
            engine.get_scenario("nonexistent")
        assert "nonexistent" in str(exc_info.value)
        assert exc_info.value.available  # should list available scenarios

    def test_scenario_not_found_lists_available(self, engine: ScenarioEngine) -> None:
        with pytest.raises(ScenarioNotFoundError) as exc_info:
            engine.get_scenario("bad_name")
        assert "normal" in exc_info.value.available
