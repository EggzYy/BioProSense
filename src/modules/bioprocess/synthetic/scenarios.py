"""Scenario engine for synthetic bioprocess data generation.

Provides predefined and custom scenario templates that modify baseline
parameter trajectories to simulate real-world manufacturing events such as
SPC violations, equipment failures, contamination, and process optimisation.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any

import numpy as np

from src.modules.bioprocess.synthetic.exceptions import ScenarioNotFoundError


# ---------------------------------------------------------------------------
# Enums & data classes
# ---------------------------------------------------------------------------

class ScenarioType(str, Enum):
    """Supported scenario types for synthetic data generation."""

    NORMAL = "normal"
    SPC_VIOLATION = "spc_violation"
    EQUIPMENT_FAILURE = "equipment_failure"
    CONTAMINATION = "contamination"
    PROCESS_OPTIMIZATION = "optimization"
    GOLDEN_BATCH = "golden"


@dataclass(frozen=True)
class ScenarioDefinition:
    """Immutable definition of a generation scenario.

    Attributes
    ----------
    name:
        Human-readable scenario name (matches ``ScenarioType.value``).
    description:
        Short explanation of what the scenario simulates.
    parameter_modifications:
        Mapping of parameter name → modification spec.  Each spec is a dict
        with keys understood by ``ScenarioEngine.apply_scenario``:
        - ``"offset"`` – additive shift applied at deviation timepoints.
        - ``"scale"``  – multiplicative factor applied at deviation timepoints.
        - ``"dropout"`` – if ``True``, values are set to ``NaN`` (sensor loss).
        - ``"noise_multiplier"`` – extra noise factor (1.0 = baseline).
    deviation_timepoints:
        Batch days at which deviations are injected.
    quality_impact:
        ``"none"``, ``"minor"``, or ``"major"`` – describes expected effect
        on product quality.
    """

    name: str
    description: str
    parameter_modifications: dict[str, dict[str, Any]] = field(default_factory=dict)
    deviation_timepoints: list[int] = field(default_factory=list)
    quality_impact: str = "none"  # "none" | "minor" | "major"


# ---------------------------------------------------------------------------
# Scenario engine
# ---------------------------------------------------------------------------

class ScenarioEngine:
    """Manages scenario templates and applies modifications to trajectories.

    Built-in scenarios are loaded on construction.  Custom scenarios can be
    registered at runtime via :meth:`register_custom_scenario`.

    Uses a module-level singleton to avoid re-creating scenario definitions
    on every request (they are immutable/frozen dataclasses).
    """

    _shared_instance: ScenarioEngine | None = None

    @classmethod
    def get_shared(cls) -> ScenarioEngine:
        """Return a cached singleton instance (scenarios are static)."""
        if cls._shared_instance is None:
            cls._shared_instance = cls()
        return cls._shared_instance

    def __init__(self) -> None:
        self._scenarios: dict[str, ScenarioDefinition] = {}
        self._load_builtin_scenarios()

    # ------------------------------------------------------------------
    # Public query API
    # ------------------------------------------------------------------

    def get_scenario(self, scenario_type: str) -> ScenarioDefinition:
        """Return the :class:`ScenarioDefinition` for *scenario_type*.

        Raises
        ------
        ScenarioNotFoundError
            If *scenario_type* is not registered.
        """
        try:
            return self._scenarios[scenario_type]
        except KeyError:
            raise ScenarioNotFoundError(
                scenario=scenario_type,
                available=list(self._scenarios.keys()),
            )

    def list_scenarios(self) -> list[ScenarioDefinition]:
        """Return all registered scenario definitions."""
        return list(self._scenarios.values())

    # ------------------------------------------------------------------
    # Custom scenario registration
    # ------------------------------------------------------------------

    def register_custom_scenario(self, scenario: ScenarioDefinition) -> None:
        """Register (or overwrite) a custom scenario definition."""
        self._scenarios[scenario.name] = scenario

    # ------------------------------------------------------------------
    # Scenario application
    # ------------------------------------------------------------------

    def apply_scenario(
        self,
        base_parameters: dict[str, np.ndarray],
        scenario: ScenarioDefinition,
        duration_days: int,
    ) -> dict[str, np.ndarray]:
        """Apply *scenario* modifications to *base_parameters* in-place copy.

        Parameters
        ----------
        base_parameters:
            Mapping of parameter name → 1-D value array.  A ``"timestamps"``
            key (fractional days) is expected but left unmodified.
        scenario:
            The scenario whose modifications should be applied.
        duration_days:
            Total batch duration in days (used to locate deviation windows).

        Returns
        -------
        New dict with the same keys; arrays are copies so the caller's
        originals are not mutated.
        """
        result: dict[str, np.ndarray] = {}
        timestamps = base_parameters.get("timestamps")

        for name, values in base_parameters.items():
            if name == "timestamps":
                result[name] = values.copy()
                continue

            modified = values.copy()
            mods = scenario.parameter_modifications.get(name)
            if mods and timestamps is not None:
                modified = self._apply_modifications(
                    modified, timestamps, mods, scenario.deviation_timepoints, duration_days,
                )
            result[name] = modified

        return result

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _apply_modifications(
        trajectory: np.ndarray,
        timestamps: np.ndarray,
        mods: dict[str, Any],
        deviation_days: list[int],
        duration_days: int,
    ) -> np.ndarray:
        """Apply a single parameter's modification spec to its trajectory."""
        # Build a boolean mask covering all deviation windows.
        # Each deviation day opens a window of ±0.5 days.
        mask = np.zeros(len(trajectory), dtype=bool)
        for day in deviation_days:
            if day < 0 or day > duration_days:
                continue
            mask |= (timestamps >= day - 0.5) & (timestamps <= day + 0.5)

        # Dropout: set affected region to NaN (simulates sensor loss)
        if mods.get("dropout"):
            trajectory[mask] = np.nan
            return trajectory

        # Multiplicative scale
        scale = mods.get("scale")
        if scale is not None:
            trajectory[mask] = trajectory[mask] * scale

        # Additive offset
        offset = mods.get("offset")
        if offset is not None:
            trajectory[mask] = trajectory[mask] + offset

        # Noise adjustment (multiplier > 1 adds noise, < 1 smooths)
        noise_mult = mods.get("noise_multiplier")
        if noise_mult is not None and noise_mult != 1.0:
            valid = trajectory[~np.isnan(trajectory)]
            if len(valid) > 1:
                if noise_mult < 1.0:
                    # Smooth: blend toward local mean to reduce variability
                    mean_val = np.mean(valid)
                    trajectory[mask] = trajectory[mask] * noise_mult + mean_val * (1.0 - noise_mult)
                else:
                    rng = np.random.default_rng()
                    std = float(np.std(valid))
                    extra = rng.normal(0.0, std * (noise_mult - 1.0), size=int(mask.sum()))
                    trajectory[mask] = trajectory[mask] + extra

        return trajectory

    # ------------------------------------------------------------------
    # Built-in scenario definitions
    # ------------------------------------------------------------------

    def _load_builtin_scenarios(self) -> None:
        """Populate the registry with the six predefined scenarios."""

        # 1. Normal operation – no deviations
        self._scenarios[ScenarioType.NORMAL.value] = ScenarioDefinition(
            name=ScenarioType.NORMAL.value,
            description=(
                "Normal manufacturing operation with no significant deviations. "
                "Parameters follow typical trajectories with baseline noise."
            ),
            parameter_modifications={},
            deviation_timepoints=[],
            quality_impact="none",
        )

        # 2. SPC violation – Western Electric rule triggers
        self._scenarios[ScenarioType.SPC_VIOLATION.value] = ScenarioDefinition(
            name=ScenarioType.SPC_VIOLATION.value,
            description=(
                "Generates batches that trigger Western Electric SPC rules via "
                "sustained shifts and increased variability in pH and DO."
            ),
            parameter_modifications={
                "pH": {"offset": 0.35, "noise_multiplier": 2.5},
                "DO": {"offset": -12.0, "noise_multiplier": 2.0},
            },
            deviation_timepoints=[5, 6, 7, 8],
            quality_impact="minor",
        )

        # 3. Equipment failure – sensor dropout / bioreactor malfunction
        self._scenarios[ScenarioType.EQUIPMENT_FAILURE.value] = ScenarioDefinition(
            name=ScenarioType.EQUIPMENT_FAILURE.value,
            description=(
                "Simulates sensor dropout (DO probe) and a temperature "
                "excursion caused by a cooling-system malfunction."
            ),
            parameter_modifications={
                "DO": {"dropout": True},
                "temperature": {"offset": 1.5},
            },
            deviation_timepoints=[8, 9],
            quality_impact="major",
        )

        # 4. Contamination event – rapid pH drop & viability loss
        self._scenarios[ScenarioType.CONTAMINATION.value] = ScenarioDefinition(
            name=ScenarioType.CONTAMINATION.value,
            description=(
                "Simulates a microbial contamination event with rapid pH drop, "
                "lactate spike, and VCD crash."
            ),
            parameter_modifications={
                "pH": {"offset": -0.6},
                "lactate": {"scale": 2.0},
                "VCD": {"scale": 0.3},
            },
            deviation_timepoints=[6, 7],
            quality_impact="major",
        )

        # 5. Process optimisation – tighter control, better outcomes
        self._scenarios[ScenarioType.PROCESS_OPTIMIZATION.value] = ScenarioDefinition(
            name=ScenarioType.PROCESS_OPTIMIZATION.value,
            description=(
                "Represents an optimised process with tighter parameter control "
                "and improved titer outcome."
            ),
            parameter_modifications={
                "pH": {"noise_multiplier": 0.5},
                "DO": {"noise_multiplier": 0.5},
                "temperature": {"noise_multiplier": 0.5},
                "titer": {"scale": 1.15},
            },
            # Applied across the full batch (every day)
            deviation_timepoints=list(range(0, 15)),
            quality_impact="none",
        )

        # 6. Golden batch – minimal variability, optimal outcomes
        self._scenarios[ScenarioType.GOLDEN_BATCH.value] = ScenarioDefinition(
            name=ScenarioType.GOLDEN_BATCH.value,
            description=(
                "Reference golden batch with minimal parameter variability "
                "and optimal quality outcomes."
            ),
            parameter_modifications={
                "pH": {"noise_multiplier": 0.3},
                "DO": {"noise_multiplier": 0.3},
                "temperature": {"noise_multiplier": 0.3},
                "glucose": {"noise_multiplier": 0.3},
                "lactate": {"noise_multiplier": 0.3},
                "VCD": {"noise_multiplier": 0.3},
                "titer": {"scale": 1.2, "noise_multiplier": 0.3},
            },
            deviation_timepoints=list(range(0, 15)),
            quality_impact="none",
        )
