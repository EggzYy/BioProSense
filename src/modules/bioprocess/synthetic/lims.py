"""LIMS analytical data generation for synthetic batches.

Generates realistic HPLC, flow cytometry, and mass spectrometry results
that correlate with the batch's process parameter trajectories and align
with the batch timeline.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Optional

import numpy as np

from src.modules.bioprocess.synthetic.exceptions import GenerationError


@dataclass(frozen=True)
class LIMSSample:
    """A single LIMS analytical result."""

    sample_id: str
    batch_id: str
    result_type: str  # "hplc", "flow_cytometry", "mass_spec"
    parameter_name: str
    parameter_value: float
    unit: str
    analysis_timestamp: datetime
    instrument_id: str


@dataclass
class LIMSDataSet:
    """Collection of all LIMS results for a batch."""

    batch_id: str
    hplc_results: list[LIMSSample] = field(default_factory=list)
    flow_cytometry_results: list[LIMSSample] = field(default_factory=list)
    mass_spec_results: list[LIMSSample] = field(default_factory=list)

    @property
    def all_results(self) -> list[LIMSSample]:
        return self.hplc_results + self.flow_cytometry_results + self.mass_spec_results

    @property
    def total_count(self) -> int:
        return len(self.all_results)


# Typical LIMS sampling days for a 14-day batch
_DEFAULT_SAMPLING_DAYS = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14]

# HPLC parameters with units and typical ranges
_HPLC_PARAMS: dict[str, dict] = {
    "titer": {"unit": "g/L", "min": 0.0, "max": 8.0},
    "aggregates": {"unit": "%", "min": 0.5, "max": 8.0},
    "charge_variants": {"unit": "%", "min": 10.0, "max": 40.0},
    "purity": {"unit": "%", "min": 85.0, "max": 99.5},
}

# Flow cytometry parameters
_FLOW_PARAMS: dict[str, dict] = {
    "VCD": {"unit": "1e6 cells/mL", "min": 0.0, "max": 20.0},
    "viability": {"unit": "%", "min": 30.0, "max": 100.0},
}

# Mass spectrometry quality attributes
_MASS_SPEC_PARAMS: dict[str, dict] = {
    "HCP": {"unit": "ppm", "min": 5.0, "max": 200.0},
    "glycosylation_g0f": {"unit": "%", "min": 20.0, "max": 60.0},
    "glycosylation_g1f": {"unit": "%", "min": 15.0, "max": 45.0},
    "deamidation": {"unit": "%", "min": 0.5, "max": 10.0},
}


class LIMSDataGenerator:
    """Generates realistic LIMS analytical data for synthetic batches.

    All randomness flows through a seeded ``numpy.random.RandomState``
    for deterministic, reproducible generation.
    """

    def __init__(self, random_state: np.random.RandomState) -> None:
        self.rng = random_state

    def generate(
        self,
        batch_id: str,
        duration_days: int,
        start_time: datetime,
        timeseries_data: dict[str, np.ndarray],
        quality_outcome: Optional[str] = None,
    ) -> LIMSDataSet:
        """Generate a complete set of LIMS results for a batch.

        Parameters
        ----------
        batch_id:
            Unique batch identifier.
        duration_days:
            Batch duration in days.
        start_time:
            Batch start timestamp (LIMS timestamps are offset from this).
        timeseries_data:
            Dict of parameter trajectories from TimeSeriesGenerator.
            Used to correlate LIMS results with online sensor data.
        quality_outcome:
            ``"high"``, ``"normal"``, or ``"low"`` — influences quality
            attribute values.

        Returns
        -------
        LIMSDataSet with HPLC, flow cytometry, and mass spec results.
        """
        outcome = quality_outcome or "normal"
        sampling_days = [d for d in _DEFAULT_SAMPLING_DAYS if d <= duration_days]

        try:
            dataset = LIMSDataSet(batch_id=batch_id)
            dataset.hplc_results = self._generate_hplc(
                batch_id, sampling_days, start_time, timeseries_data, outcome,
            )
            dataset.flow_cytometry_results = self._generate_flow_cytometry(
                batch_id, sampling_days, start_time, timeseries_data, outcome,
            )
            dataset.mass_spec_results = self._generate_mass_spec(
                batch_id, sampling_days, start_time, timeseries_data, outcome,
            )
            return dataset
        except Exception as exc:
            raise GenerationError(
                f"LIMS data generation failed for {batch_id}: {exc}",
            ) from exc


    # ------------------------------------------------------------------
    # HPLC results
    # ------------------------------------------------------------------

    def _generate_hplc(
        self,
        batch_id: str,
        sampling_days: list[int],
        start_time: datetime,
        timeseries_data: dict[str, np.ndarray],
        quality_outcome: str,
    ) -> list[LIMSSample]:
        """Generate HPLC results (titer, aggregates, charge variants, purity)."""
        results: list[LIMSSample] = []
        titer_ts = timeseries_data.get("titer")
        timestamps = timeseries_data.get("timestamps")

        for day in sampling_days:
            ts = start_time + timedelta(days=day, hours=self.rng.uniform(8, 12))
            sample_id = f"{batch_id}-HPLC-D{day:02d}"

            # Titer from HPLC — correlated with online titer sensor
            titer_val = self._sample_from_trajectory(
                titer_ts, timestamps, day, fallback=0.0,
            )
            # HPLC measurement has its own noise
            titer_val = max(0.0, titer_val + self.rng.normal(0, 0.05))

            results.append(LIMSSample(
                sample_id=sample_id,
                batch_id=batch_id,
                result_type="hplc",
                parameter_name="titer",
                parameter_value=round(float(np.clip(titer_val, 0.0, 8.0)), 3),
                unit="g/L",
                analysis_timestamp=ts,
                instrument_id="HPLC-001",
            ))

            # Aggregates — increase over time, worse for low quality
            agg_base = 1.0 + (day / max(sampling_days[-1], 1)) * 3.0
            agg_shift = {"high": -0.5, "normal": 0.0, "low": 1.5}
            agg_val = agg_base + agg_shift.get(quality_outcome, 0.0)
            agg_val += self.rng.normal(0, 0.3)

            results.append(LIMSSample(
                sample_id=sample_id,
                batch_id=batch_id,
                result_type="hplc",
                parameter_name="aggregates",
                parameter_value=round(float(np.clip(agg_val, 0.5, 8.0)), 2),
                unit="%",
                analysis_timestamp=ts,
                instrument_id="HPLC-001",
            ))

            # Charge variants — relatively stable with slight drift
            cv_base = 25.0 + self.rng.normal(0, 2.0)
            cv_val = cv_base + (day / max(sampling_days[-1], 1)) * 5.0

            results.append(LIMSSample(
                sample_id=sample_id,
                batch_id=batch_id,
                result_type="hplc",
                parameter_name="charge_variants",
                parameter_value=round(float(np.clip(cv_val, 10.0, 40.0)), 2),
                unit="%",
                analysis_timestamp=ts,
                instrument_id="HPLC-002",
            ))

            # Purity — starts high, decreases slightly
            purity_base = 98.0 - (day / max(sampling_days[-1], 1)) * 5.0
            purity_shift = {"high": 1.0, "normal": 0.0, "low": -3.0}
            purity_val = purity_base + purity_shift.get(quality_outcome, 0.0)
            purity_val += self.rng.normal(0, 0.5)

            results.append(LIMSSample(
                sample_id=sample_id,
                batch_id=batch_id,
                result_type="hplc",
                parameter_name="purity",
                parameter_value=round(float(np.clip(purity_val, 85.0, 99.5)), 2),
                unit="%",
                analysis_timestamp=ts,
                instrument_id="HPLC-002",
            ))

        return results


    # ------------------------------------------------------------------
    # Flow cytometry results
    # ------------------------------------------------------------------

    def _generate_flow_cytometry(
        self,
        batch_id: str,
        sampling_days: list[int],
        start_time: datetime,
        timeseries_data: dict[str, np.ndarray],
        quality_outcome: str,
    ) -> list[LIMSSample]:
        """Generate flow cytometry results (VCD, viability) correlated with online VCD."""
        results: list[LIMSSample] = []
        vcd_ts = timeseries_data.get("VCD")
        timestamps = timeseries_data.get("timestamps")

        for day in sampling_days:
            ts = start_time + timedelta(days=day, hours=self.rng.uniform(9, 11))
            sample_id = f"{batch_id}-FLOW-D{day:02d}"

            # VCD from flow cytometry — correlated with online VCD sensor
            vcd_val = self._sample_from_trajectory(
                vcd_ts, timestamps, day, fallback=0.5,
            )
            # Offline measurement has slight bias and noise vs online
            vcd_val = vcd_val * self.rng.uniform(0.95, 1.05)
            vcd_val += self.rng.normal(0, 0.2)

            results.append(LIMSSample(
                sample_id=sample_id,
                batch_id=batch_id,
                result_type="flow_cytometry",
                parameter_name="VCD",
                parameter_value=round(float(np.clip(vcd_val, 0.0, 20.0)), 2),
                unit="1e6 cells/mL",
                analysis_timestamp=ts,
                instrument_id="FLOW-001",
            ))

            # Viability — high early, declines in late culture
            t_frac = day / max(sampling_days[-1], 1)
            if t_frac < 0.7:
                viability_base = 95.0 - t_frac * 5.0
            else:
                # Decline phase
                decline_frac = (t_frac - 0.7) / 0.3
                viability_base = 91.5 - decline_frac * 25.0

            viability_shift = {"high": 3.0, "normal": 0.0, "low": -8.0}
            viability_val = viability_base + viability_shift.get(quality_outcome, 0.0)
            viability_val += self.rng.normal(0, 1.5)

            results.append(LIMSSample(
                sample_id=sample_id,
                batch_id=batch_id,
                result_type="flow_cytometry",
                parameter_name="viability",
                parameter_value=round(float(np.clip(viability_val, 30.0, 100.0)), 1),
                unit="%",
                analysis_timestamp=ts,
                instrument_id="FLOW-001",
            ))

        return results


    # ------------------------------------------------------------------
    # Mass spectrometry results
    # ------------------------------------------------------------------

    def _generate_mass_spec(
        self,
        batch_id: str,
        sampling_days: list[int],
        start_time: datetime,
        timeseries_data: dict[str, np.ndarray],
        quality_outcome: str,
    ) -> list[LIMSSample]:
        """Generate mass spectrometry results for quality attributes.

        Mass spec is typically run less frequently — days 0, 7, 14 (or
        closest available sampling days).
        """
        results: list[LIMSSample] = []
        # Mass spec only at key timepoints
        ms_days = [d for d in sampling_days if d in (0, 3, 7, 10, 14)]
        if not ms_days:
            ms_days = [sampling_days[0], sampling_days[-1]]

        for day in ms_days:
            ts = start_time + timedelta(days=day, hours=self.rng.uniform(10, 14))
            sample_id = f"{batch_id}-MS-D{day:02d}"
            t_frac = day / max(sampling_days[-1], 1)

            # HCP (host cell protein) — increases over culture, worse for low quality
            hcp_base = 20.0 + t_frac * 80.0
            hcp_shift = {"high": -10.0, "normal": 0.0, "low": 40.0}
            hcp_val = hcp_base + hcp_shift.get(quality_outcome, 0.0)
            hcp_val += self.rng.normal(0, 5.0)

            results.append(LIMSSample(
                sample_id=sample_id,
                batch_id=batch_id,
                result_type="mass_spec",
                parameter_name="HCP",
                parameter_value=round(float(np.clip(hcp_val, 5.0, 200.0)), 1),
                unit="ppm",
                analysis_timestamp=ts,
                instrument_id="MS-001",
            ))

            # Glycosylation G0F — relatively stable
            g0f_val = self.rng.uniform(35.0, 45.0) + self.rng.normal(0, 2.0)
            results.append(LIMSSample(
                sample_id=sample_id,
                batch_id=batch_id,
                result_type="mass_spec",
                parameter_name="glycosylation_g0f",
                parameter_value=round(float(np.clip(g0f_val, 20.0, 60.0)), 2),
                unit="%",
                analysis_timestamp=ts,
                instrument_id="MS-001",
            ))

            # Glycosylation G1F
            g1f_val = self.rng.uniform(25.0, 35.0) + self.rng.normal(0, 2.0)
            results.append(LIMSSample(
                sample_id=sample_id,
                batch_id=batch_id,
                result_type="mass_spec",
                parameter_name="glycosylation_g1f",
                parameter_value=round(float(np.clip(g1f_val, 15.0, 45.0)), 2),
                unit="%",
                analysis_timestamp=ts,
                instrument_id="MS-001",
            ))

            # Deamidation — increases over time
            deam_base = 1.0 + t_frac * 5.0
            deam_val = deam_base + self.rng.normal(0, 0.5)
            results.append(LIMSSample(
                sample_id=sample_id,
                batch_id=batch_id,
                result_type="mass_spec",
                parameter_name="deamidation",
                parameter_value=round(float(np.clip(deam_val, 0.5, 10.0)), 2),
                unit="%",
                analysis_timestamp=ts,
                instrument_id="MS-001",
            ))

        return results


    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _sample_from_trajectory(
        trajectory: np.ndarray | None,
        timestamps: np.ndarray | None,
        day: int,
        fallback: float,
    ) -> float:
        """Sample a value from a time-series trajectory at a given day.

        Finds the closest timestamp to *day* and returns the corresponding
        value.  Returns *fallback* if the trajectory is unavailable.
        """
        if trajectory is None or timestamps is None or len(trajectory) == 0:
            return fallback
        idx = int(np.argmin(np.abs(timestamps - float(day))))
        return float(trajectory[idx])
