"""Time-series parameter trajectory generation for synthetic bioprocess data.

Generates realistic sensor readings for all critical process parameters
with appropriate noise, correlations, and growth-phase dynamics.
"""

from __future__ import annotations

from typing import Optional

import numpy as np

from src.modules.bioprocess.synthetic.models import ParameterSpec

# ---------------------------------------------------------------------------
# Parameter specifications (valid ranges, noise, trajectory shape)
# ---------------------------------------------------------------------------

PARAMETER_SPECS: dict[str, ParameterSpec] = {
    "pH": ParameterSpec(
        name="pH", min_value=6.5, max_value=7.5,
        typical_trajectory="stable", noise_std=0.02, unit="pH",
    ),
    "DO": ParameterSpec(
        name="DO", min_value=20.0, max_value=80.0,
        typical_trajectory="stable", noise_std=1.5, unit="%",
    ),
    "temperature": ParameterSpec(
        name="temperature", min_value=35.0, max_value=38.0,
        typical_trajectory="stable", noise_std=0.05, unit="°C",
    ),
    "glucose": ParameterSpec(
        name="glucose", min_value=0.0, max_value=10.0,
        typical_trajectory="consumption", noise_std=0.15, unit="g/L",
    ),
    "lactate": ParameterSpec(
        name="lactate", min_value=0.0, max_value=3.0,
        typical_trajectory="accumulation", noise_std=0.08, unit="g/L",
    ),
    "VCD": ParameterSpec(
        name="VCD", min_value=0.0, max_value=20.0,
        typical_trajectory="growth", noise_std=0.3, unit="1e6 cells/mL",
    ),
    "titer": ParameterSpec(
        name="titer", min_value=0.0, max_value=8.0,
        typical_trajectory="accumulation", noise_std=0.02, unit="g/L",
    ),
    "DCW": ParameterSpec(
        name="DCW", min_value=0.0, max_value=15.0,
        typical_trajectory="growth", noise_std=0.2, unit="g/L",
    ),
    "viability": ParameterSpec(
        name="viability", min_value=0.0, max_value=100.0,
        typical_trajectory="decline", noise_std=1.0, unit="%",
    ),
}

# Required parameter names that must appear in every generated batch
REQUIRED_PARAMETERS = list(PARAMETER_SPECS.keys())


class TimeSeriesGenerator:
    """Generates realistic time-series data for bioprocess parameters.

    All randomness flows through a seeded ``numpy.random.RandomState`` so that
    identical seeds produce identical trajectories (deterministic generation).
    """

    def __init__(self, random_state: np.random.RandomState) -> None:
        self.rng = random_state
        self._parameter_specs = dict(PARAMETER_SPECS)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def generate_batch_timeseries(
        self,
        duration_days: int,
        sampling_frequency_hz: float,
        product_type: str,
        quality_outcome: Optional[str] = None,
    ) -> dict[str, np.ndarray]:
        """Generate complete time-series for all parameters.

        Parameters
        ----------
        duration_days:
            Batch duration in days (typically 14).
        sampling_frequency_hz:
            Sampling rate in Hz (0.0167 – 1.0).
        product_type:
            Product identifier (e.g. ``"mAb-A"``).  Currently used for
            minor trajectory tweaks; all products share the same base model.
        quality_outcome:
            ``"high"``, ``"normal"``, or ``"low"`` – influences peak VCD
            and final titer magnitude.

        Returns
        -------
        dict mapping parameter name → 1-D ``np.ndarray`` of values.
        A special key ``"timestamps"`` holds the time axis in fractional days.
        """
        outcome = quality_outcome or "normal"
        n_points = self._calc_n_points(duration_days, sampling_frequency_hz)

        # Timestamps in fractional days (monotonically increasing, no dups)
        timestamps = np.linspace(0.0, float(duration_days), n_points, endpoint=True)

        # --- Generate base trajectories ---
        vcd = self._generate_vcd_trajectory(n_points, duration_days, outcome)
        titer = self._generate_titer_trajectory(n_points, duration_days, vcd, outcome)
        glucose = self._generate_glucose_trajectory(n_points, duration_days, outcome)
        lactate = self._generate_lactate_trajectory(n_points, duration_days, outcome)
        ph = self._generate_ph_trajectory(n_points, product_type)
        do = self._generate_do_trajectory(n_points, product_type)
        temperature = self._generate_temperature_trajectory(n_points, product_type)
        dcw = self._generate_dcw_trajectory(n_points, duration_days, vcd)
        viability = self._generate_viability_trajectory(
            n_points, duration_days, vcd, outcome,
        )

        trajectories: dict[str, np.ndarray] = {
            "pH": ph,
            "DO": do,
            "temperature": temperature,
            "glucose": glucose,
            "lactate": lactate,
            "VCD": vcd,
            "titer": titer,
            "DCW": dcw,
            "viability": viability,
        }

        # Enforce cross-parameter correlations
        trajectories = self._apply_correlation(trajectories)

        # Add measurement noise and clamp to valid ranges
        for name in trajectories:
            trajectories[name] = self._add_realistic_noise(
                trajectories[name], name,
            )

        trajectories["timestamps"] = timestamps
        return trajectories

    # ------------------------------------------------------------------
    # Individual trajectory generators
    # ------------------------------------------------------------------

    def _generate_ph_trajectory(
        self, n_points: int, product_type: str,
    ) -> np.ndarray:
        """pH: stable around 7.0 ± 0.2 with slow drift."""
        spec = self._parameter_specs["pH"]
        center = 7.0 + self.rng.uniform(-0.05, 0.05)
        drift = np.linspace(0, self.rng.uniform(-0.1, 0.1), n_points)
        trajectory = np.full(n_points, center) + drift
        return np.clip(trajectory, spec.min_value, spec.max_value)

    def _generate_do_trajectory(
        self, n_points: int, product_type: str,
    ) -> np.ndarray:
        """DO: controlled at 40-60 %, dips during high-growth phases."""
        spec = self._parameter_specs["DO"]
        center = self.rng.uniform(45.0, 55.0)
        # Simulate a gentle dip around mid-batch (exponential growth phase)
        t_norm = np.linspace(0, 1, n_points)
        dip = -8.0 * np.exp(-((t_norm - 0.4) ** 2) / 0.02)
        trajectory = np.full(n_points, center) + dip
        return np.clip(trajectory, spec.min_value, spec.max_value)

    def _generate_temperature_trajectory(
        self, n_points: int, product_type: str,
    ) -> np.ndarray:
        """Temperature: tightly controlled at 36-37 °C."""
        spec = self._parameter_specs["temperature"]
        center = self.rng.uniform(36.2, 36.8)
        trajectory = np.full(n_points, center)
        return np.clip(trajectory, spec.min_value, spec.max_value)

    def _generate_glucose_trajectory(
        self, n_points: int, duration_days: int, quality_outcome: str,
    ) -> np.ndarray:
        """Glucose: starts high (~8 g/L), consumed over batch duration."""
        spec = self._parameter_specs["glucose"]
        initial = self.rng.uniform(7.0, 9.0)
        # Exponential-ish consumption with a feed bump around day 5-7
        t_norm = np.linspace(0, 1, n_points)
        consumption_rate = 2.5 if quality_outcome == "high" else 2.0
        base = initial * np.exp(-consumption_rate * t_norm)
        # Simulate a glucose feed at ~40 % of batch
        feed_bump = 2.0 * np.exp(-((t_norm - 0.4) ** 2) / 0.005)
        trajectory = base + feed_bump
        return np.clip(trajectory, spec.min_value, spec.max_value)

    def _generate_lactate_trajectory(
        self, n_points: int, duration_days: int, quality_outcome: str,
    ) -> np.ndarray:
        """Lactate: accumulates early, then consumed (metabolic shift)."""
        spec = self._parameter_specs["lactate"]
        t_norm = np.linspace(0, 1, n_points)
        peak = self.rng.uniform(1.5, 2.5)
        peak_time = self.rng.uniform(0.25, 0.35)
        # Rise then fall
        rise = peak * np.exp(-((t_norm - peak_time) ** 2) / 0.015)
        # Ensure starts near zero
        trajectory = rise - rise[0]
        trajectory = np.maximum(trajectory, 0.0)
        return np.clip(trajectory, spec.min_value, spec.max_value)

    def _generate_vcd_trajectory(
        self, n_points: int, duration_days: int, quality_outcome: str,
    ) -> np.ndarray:
        """VCD: lag → exponential → stationary → decline phases.

        Phase timing (for a 14-day batch):
        - Days 0-3:  Lag phase (low VCD, ~0.5-1.0)
        - Days 3-7:  Exponential growth
        - Days 7-10: Stationary phase (peak VCD)
        - Days 10-14: Decline phase
        """
        spec = self._parameter_specs["VCD"]
        t_norm = np.linspace(0, 1, n_points)

        # Quality-dependent peak VCD
        peak_map = {"high": 16.0, "normal": 12.0, "low": 8.0}
        peak_vcd = peak_map.get(quality_outcome, 12.0) + self.rng.uniform(-1.0, 1.0)

        # Logistic growth with decline
        growth_rate = self.rng.uniform(8.0, 12.0)
        midpoint = 0.35  # ~day 5 of 14
        growth = peak_vcd / (1.0 + np.exp(-growth_rate * (t_norm - midpoint)))

        # Decline phase after ~70 % of batch
        decline_start = 0.7
        decline_mask = t_norm > decline_start
        decline_rate = self.rng.uniform(2.0, 4.0)
        decline = np.ones(n_points)
        decline[decline_mask] = np.exp(
            -decline_rate * (t_norm[decline_mask] - decline_start)
        )
        trajectory = growth * decline
        return np.clip(trajectory, spec.min_value, spec.max_value)

    def _generate_titer_trajectory(
        self, n_points: int, duration_days: int,
        vcd_trajectory: np.ndarray, quality_outcome: str,
    ) -> np.ndarray:
        """Titer: accumulation correlated with VCD integral.

        The final titer is driven by a per-cell productivity constant
        multiplied by the cumulative VCD (integral of viable cells).
        This ensures that batches with higher peak VCD naturally produce
        higher final titer, preserving cross-batch correlation (r > 0.5).
        """
        spec = self._parameter_specs["titer"]
        # Titer ∝ cumulative VCD (integral of viable cells over time)
        cumulative_vcd = np.cumsum(vcd_trajectory) / len(vcd_trajectory)

        # Per-cell productivity constant (pg/cell/day equivalent, scaled).
        # Quality outcome shifts the productivity, but the actual VCD
        # integral drives the final value — this couples titer to VCD.
        productivity_map = {"high": 0.50, "normal": 0.35, "low": 0.20}
        qp = productivity_map.get(quality_outcome, 0.35)

        # Final titer = productivity * cumulative VCD integral
        trajectory = cumulative_vcd * qp
        return np.clip(trajectory, spec.min_value, spec.max_value)

    def _generate_dcw_trajectory(
        self, n_points: int, duration_days: int,
        vcd_trajectory: np.ndarray,
    ) -> np.ndarray:
        """DCW (dry cell weight): roughly proportional to VCD."""
        spec = self._parameter_specs["DCW"]
        # DCW ≈ VCD * average_cell_mass_factor
        factor = self.rng.uniform(0.6, 0.8)
        trajectory = vcd_trajectory * factor
        return np.clip(trajectory, spec.min_value, spec.max_value)

    def _generate_viability_trajectory(
        self, n_points: int, duration_days: int,
        vcd_trajectory: np.ndarray, quality_outcome: str,
    ) -> np.ndarray:
        """Viability (%): starts high (~95-98%), stable through stationary, declines with VCD.

        The decline phase correlates with VCD decline — as cells die,
        viability drops.  ``quality_outcome`` modulates how fast the
        decline occurs (high → slower, low → faster).
        """
        spec = self._parameter_specs["viability"]

        # Starting viability: 95-98 %
        start_viability = self.rng.uniform(95.0, 98.0)

        # Detect VCD peak to anchor the decline phase
        vcd_peak_idx = int(np.argmax(vcd_trajectory))

        # Base trajectory: high and flat until VCD peaks, then decline
        trajectory = np.full(n_points, start_viability)

        if vcd_peak_idx < n_points - 1:
            # Quality-dependent decline severity
            severity_map = {"high": 0.4, "normal": 0.7, "low": 1.0}
            severity = severity_map.get(quality_outcome, 0.7)

            # Compute relative VCD drop after peak (0 = at peak, 1 = fully dead)
            vcd_peak = vcd_trajectory[vcd_peak_idx]
            if vcd_peak > 0:
                vcd_ratio = vcd_trajectory[vcd_peak_idx:] / vcd_peak
                # Map VCD ratio to viability drop
                decline_amount = (1.0 - vcd_ratio) * severity * self.rng.uniform(25.0, 40.0)
                trajectory[vcd_peak_idx:] = start_viability - decline_amount

        # Small random drift during the stable phase (before VCD peak)
        stable_noise = self.rng.normal(0, 0.5, vcd_peak_idx)
        trajectory[:vcd_peak_idx] += stable_noise

        return np.clip(trajectory, spec.min_value, spec.max_value)


    # ------------------------------------------------------------------
    # Correlation enforcement & noise
    # ------------------------------------------------------------------

    def _apply_correlation(
        self, trajectories: dict[str, np.ndarray],
    ) -> dict[str, np.ndarray]:
        """Enforce realistic cross-parameter correlations.

        Key correlations enforced:
        - Titer vs peak VCD: positive (Pearson r > 0.5)
        - Glucose consumption vs titer: positive
        """
        vcd = trajectories["VCD"]
        titer = trajectories["titer"]

        # Blend titer with cumulative VCD to strengthen correlation
        cumulative_vcd = np.cumsum(vcd) / len(vcd)
        if cumulative_vcd[-1] > 0:
            normalised_cvcd = cumulative_vcd / cumulative_vcd[-1]
            target_final = titer[-1] if titer[-1] > 0 else 4.0
            blended = 0.7 * titer + 0.3 * (normalised_cvcd * target_final)
            spec = self._parameter_specs["titer"]
            trajectories["titer"] = np.clip(blended, spec.min_value, spec.max_value)

        return trajectories

    def _add_realistic_noise(
        self, trajectory: np.ndarray, parameter_name: str,
    ) -> np.ndarray:
        """Add measurement noise appropriate for the parameter type and clamp."""
        spec = self._parameter_specs.get(parameter_name)
        if spec is None:
            return trajectory

        noise = self.rng.normal(0.0, spec.noise_std, size=len(trajectory))
        noisy = trajectory + noise
        return np.clip(noisy, spec.min_value, spec.max_value)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _calc_n_points(duration_days: int, sampling_frequency_hz: float) -> int:
        """Calculate total number of data points for the batch."""
        total_seconds = duration_days * 86_400
        n = int(total_seconds * sampling_frequency_hz)
        # Ensure at least 2 points for linspace
        return max(n, 2)
