"""Statistical validation for synthetic bioprocess data.

Provides single-batch validation (parameter ranges, temporal consistency,
completeness) and population-level validation (coefficient of variation,
titer-VCD correlation, batch-to-batch variability).
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from scipy import stats

from src.modules.bioprocess.synthetic.timeseries import (
    PARAMETER_SPECS,
    REQUIRED_PARAMETERS,
)


# ---------------------------------------------------------------------------
# Result data classes
# ---------------------------------------------------------------------------


@dataclass
class ValidationResult:
    """Outcome of a single-batch validation."""

    passed: bool
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


@dataclass
class PopulationValidationResult:
    """Outcome of a multi-batch population validation."""

    passed: bool
    titer_cv: float | None = None
    titer_vcd_correlation: float | None = None
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Validator
# ---------------------------------------------------------------------------


class StatisticalValidator:
    """Validates statistical properties of generated synthetic data.

    Supports two levels of validation:
    - **Batch-level**: parameter ranges, temporal consistency, completeness.
    - **Population-level**: coefficient of variation, titer-VCD correlation,
      batch-to-batch variability across multiple batches.
    """

    # ------------------------------------------------------------------
    # Single-batch validation
    # ------------------------------------------------------------------

    def validate_batch(
        self,
        timeseries_data: dict[str, np.ndarray],
    ) -> ValidationResult:
        """Validate a single generated batch.

        Checks
        ------
        - All required parameters are present.
        - Every value falls within the declared valid range.
        - Timestamps are monotonically increasing with no duplicates.
        - No NaN / Inf values.
        - All parameter arrays have the same length as timestamps.

        Returns
        -------
        ValidationResult with ``passed=True`` only when zero errors are found.
        """
        errors: list[str] = []
        warnings: list[str] = []

        # --- Completeness ---
        for param in REQUIRED_PARAMETERS:
            if param not in timeseries_data:
                errors.append(f"Missing required parameter: {param}")

        if "timestamps" not in timeseries_data:
            errors.append("Missing 'timestamps' array")
            # Can't do further checks without timestamps
            return ValidationResult(passed=False, warnings=warnings, errors=errors)

        ts = timeseries_data["timestamps"]
        n = len(ts)

        # --- Temporal consistency ---
        if n < 2:
            warnings.append(f"Very short time-series ({n} points)")
        else:
            diffs = np.diff(ts)
            if not np.all(diffs > 0):
                errors.append("Timestamps are not strictly monotonically increasing")
            if len(ts) != len(np.unique(ts)):
                errors.append("Duplicate timestamps detected")

        # --- Parameter ranges, length, NaN/Inf ---
        for param_name, spec in PARAMETER_SPECS.items():
            arr = timeseries_data.get(param_name)
            if arr is None:
                continue  # already flagged in completeness check

            if len(arr) != n:
                errors.append(
                    f"{param_name}: length {len(arr)} != timestamps length {n}"
                )

            if np.any(np.isnan(arr)):
                errors.append(f"{param_name}: contains NaN values")
            if np.any(np.isinf(arr)):
                errors.append(f"{param_name}: contains Inf values")

            if arr.min() < spec.min_value:
                errors.append(
                    f"{param_name}: min {arr.min():.4f} below range {spec.min_value}"
                )
            if arr.max() > spec.max_value:
                errors.append(
                    f"{param_name}: max {arr.max():.4f} above range {spec.max_value}"
                )

        return ValidationResult(
            passed=len(errors) == 0,
            warnings=warnings,
            errors=errors,
        )

    # ------------------------------------------------------------------
    # Population-level validation
    # ------------------------------------------------------------------

    def validate_batch_population(
        self,
        batch_timeseries: list[dict[str, np.ndarray]],
    ) -> PopulationValidationResult:
        """Validate statistical properties across multiple batches.

        Checks
        ------
        - Coefficient of variation of final titer < 15 %.
        - Pearson correlation between final titer and peak VCD > 0.5.
        - Batch-to-batch variability within expected ranges.

        Parameters
        ----------
        batch_timeseries:
            List of timeseries dicts as returned by
            ``TimeSeriesGenerator.generate_batch_timeseries``.

        Returns
        -------
        PopulationValidationResult with metrics and pass/fail.
        """
        errors: list[str] = []
        warnings: list[str] = []

        if len(batch_timeseries) < 2:
            errors.append(
                "Population validation requires at least 2 batches"
            )
            return PopulationValidationResult(
                passed=False, warnings=warnings, errors=errors,
            )

        final_titers: list[float] = []
        peak_vcds: list[float] = []

        for i, ts_data in enumerate(batch_timeseries):
            titer = ts_data.get("titer")
            vcd = ts_data.get("VCD")
            if titer is None or vcd is None:
                warnings.append(f"Batch {i}: missing titer or VCD, skipped")
                continue
            final_titers.append(float(titer[-1]))
            peak_vcds.append(float(vcd.max()))

        if len(final_titers) < 2:
            errors.append("Not enough valid batches for population statistics")
            return PopulationValidationResult(
                passed=False, warnings=warnings, errors=errors,
            )

        titers = np.array(final_titers)
        vcds = np.array(peak_vcds)

        # --- Coefficient of variation for final titer ---
        mean_titer = float(np.mean(titers))
        std_titer = float(np.std(titers, ddof=1))
        titer_cv = (std_titer / mean_titer * 100.0) if mean_titer > 0 else float("inf")

        if titer_cv >= 15.0:
            errors.append(
                f"Final titer CV {titer_cv:.1f}% >= 15% threshold"
            )

        # --- Titer-VCD correlation ---
        corr, _ = stats.pearsonr(titers, vcds)
        titer_vcd_corr = float(corr)

        if titer_vcd_corr <= 0.5:
            errors.append(
                f"Titer-VCD correlation {titer_vcd_corr:.3f} <= 0.5 threshold"
            )

        # --- Batch-to-batch variability sanity ---
        if std_titer < 0.01:
            warnings.append(
                "Extremely low titer variability — batches may be near-identical"
            )

        return PopulationValidationResult(
            passed=len(errors) == 0,
            titer_cv=titer_cv,
            titer_vcd_correlation=titer_vcd_corr,
            warnings=warnings,
            errors=errors,
        )
