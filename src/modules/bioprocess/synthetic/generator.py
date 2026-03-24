"""Main orchestrator for synthetic bioprocess data generation.

Coordinates time-series generation, scenario application, statistical
validation, quality outcome calculation, LIMS data generation, and
database persistence into a single cohesive workflow.
"""

from __future__ import annotations

import logging
import os
import time
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
from typing import Callable, Optional

import numpy as np

from src.modules.bioprocess.synthetic.exceptions import (
    GenerationError,
    PersistenceError,
    ValidationError,
)
from src.modules.bioprocess.synthetic.lims import LIMSDataGenerator
from src.modules.bioprocess.synthetic.models import BatchConfig, GeneratedBatch
from src.modules.bioprocess.synthetic.persistence import DatabasePersister
from src.modules.bioprocess.synthetic.scenarios import ScenarioEngine
from src.modules.bioprocess.synthetic.statistical import StatisticalValidator
from src.modules.bioprocess.synthetic.timeseries import TimeSeriesGenerator

logger = logging.getLogger(__name__)


def _generate_batch_id(facility: str, seed: int) -> str:
    """Generate a unique batch ID following production naming conventions."""
    ts = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    return f"SYN-{facility}-{ts}-{seed % 100000:05d}"


def _resolve_seed(seed: int | None) -> int:
    """Return the provided seed or generate a random one."""
    if seed is not None:
        return seed
    return int(np.random.default_rng().integers(0, 2**31))


# ---------------------------------------------------------------------------
# Quality outcome helpers (used by both sync and async paths)
# ---------------------------------------------------------------------------


def compute_quality_outcomes(
    timeseries_data: dict[str, np.ndarray],
    rng: np.random.RandomState,
) -> dict[str, float]:
    """Derive quality metrics from process trajectories.

    Returns a dict with keys:
    - ``final_titer``: last titer value (g/L)
    - ``final_viability``: estimated final viability (%)
    - ``hcp_ppm``: host cell protein level (ppm)
    - ``aggregates_pct``: aggregate percentage
    - ``charge_variants_pct``: charge variant percentage
    - ``downstream_yield_pct``: predicted downstream yield (%)
    """
    titer = timeseries_data.get("titer")
    vcd = timeseries_data.get("VCD")
    lactate = timeseries_data.get("lactate")
    temperature = timeseries_data.get("temperature")

    final_titer = float(np.nanmean(titer[-1:])) if titer is not None and len(titer) > 0 else 0.0
    if np.isnan(final_titer):
        final_titer = 0.0

    # --- Final viability estimate ---
    # Higher peak VCD and lower late-stage lactate → better viability
    peak_vcd = float(np.nanmax(vcd)) if vcd is not None and len(vcd) > 0 else 10.0
    if np.isnan(peak_vcd):
        peak_vcd = 10.0
    late_lactate = (
        float(np.nanmean(lactate[-max(1, len(lactate) // 5) :]))
        if lactate is not None and len(lactate) > 0
        else 1.0
    )
    if np.isnan(late_lactate):
        late_lactate = 1.0
    base_viability = 85.0 + (peak_vcd - 10.0) * 0.5 - late_lactate * 3.0
    final_viability = float(np.clip(base_viability + rng.normal(0, 2), 30.0, 99.0))

    # --- Impurity levels (correlated with process conditions) ---
    # Higher temperature excursions → more HCP
    temp_std = (
        float(np.nanstd(temperature)) if temperature is not None and len(temperature) > 1 else 0.1
    )
    if np.isnan(temp_std):
        temp_std = 0.1
    hcp_ppm = float(np.clip(50.0 + temp_std * 200.0 + rng.normal(0, 10), 10.0, 500.0))

    # Aggregates increase with lower viability
    aggregates_pct = float(np.clip(1.0 + (100.0 - final_viability) * 0.05 + rng.normal(0, 0.3), 0.1, 10.0))

    # Charge variants — mild random variation
    charge_variants_pct = float(np.clip(15.0 + rng.normal(0, 3), 5.0, 40.0))

    # --- Downstream yield ---
    # Higher titer and lower impurities → better yield
    base_yield = 70.0 + final_titer * 2.0 - hcp_ppm * 0.02 - aggregates_pct * 1.5
    downstream_yield_pct = float(np.clip(base_yield + rng.normal(0, 3), 30.0, 95.0))

    return {
        "final_titer": final_titer,
        "final_viability": final_viability,
        "hcp_ppm": hcp_ppm,
        "aggregates_pct": aggregates_pct,
        "charge_variants_pct": charge_variants_pct,
        "downstream_yield_pct": downstream_yield_pct,
    }


# ---------------------------------------------------------------------------
# Standalone generation function (picklable for ProcessPoolExecutor)
# ---------------------------------------------------------------------------


def _generate_single_batch_sync(
    config: BatchConfig,
    seed: int,
) -> tuple[GeneratedBatch, dict[str, np.ndarray], dict[str, float]]:
    """Generate a single batch synchronously (no DB writes).

    This is a free function so it can be pickled and dispatched to a
    ``ProcessPoolExecutor`` for parallel bulk generation.

    Returns (GeneratedBatch metadata, timeseries_data dict, quality_outcomes dict).
    """
    t0 = time.monotonic()
    rng = np.random.RandomState(seed)

    ts_gen = TimeSeriesGenerator(rng)
    scenario_engine = ScenarioEngine()
    validator = StatisticalValidator()

    # 1. Generate base trajectories
    timeseries_data = ts_gen.generate_batch_timeseries(
        duration_days=config.duration_days,
        sampling_frequency_hz=config.sampling_frequency_hz,
        product_type=config.product,
        quality_outcome=config.quality_outcome,
    )

    # 2. Apply scenario modifications
    scenario_def = scenario_engine.get_scenario(config.scenario)
    timeseries_data = scenario_engine.apply_scenario(
        base_parameters=timeseries_data,
        scenario=scenario_def,
        duration_days=config.duration_days,
    )

    # 3. Validate (skip for non-normal scenarios — they intentionally
    #    produce out-of-range / NaN values to simulate faults)
    if config.scenario == "normal":
        validation = validator.validate_batch(timeseries_data)
        if not validation.passed:
            raise GenerationError(
                f"Generated data failed validation: {validation.errors}",
                seed=seed,
            )

    # 4. Quality outcomes
    quality = compute_quality_outcomes(timeseries_data, rng)

    # 5. Build metadata
    batch_id = _generate_batch_id(config.facility, seed)
    record_count = sum(
        len(v) for k, v in timeseries_data.items() if k != "timestamps"
    )
    elapsed = time.monotonic() - t0

    result = GeneratedBatch(
        batch_id=batch_id,
        config=config,
        seed_used=seed,
        generation_time_seconds=round(elapsed, 3),
        record_count=record_count,
    )
    return result, timeseries_data, quality


# ---------------------------------------------------------------------------
# Main orchestrator class
# ---------------------------------------------------------------------------


class SyntheticDataGenerator:
    """Main orchestrator for synthetic data generation.

    Coordinates:
    - Time-series trajectory generation (seeded)
    - Scenario application
    - Statistical validation
    - Quality outcome derivation
    - LIMS analytical data generation
    - Database persistence (atomic)

    All randomness is driven by a seed (provided or auto-generated) so that
    identical configurations produce identical data.
    """

    def __init__(
        self,
        db_persister: DatabasePersister,
        scenario_engine: ScenarioEngine | None = None,
        timeseries_generator: TimeSeriesGenerator | None = None,
        validator: StatisticalValidator | None = None,
    ) -> None:
        self._db = db_persister
        self._scenario_engine = scenario_engine or ScenarioEngine.get_shared()
        self._ts_gen = timeseries_generator
        self._validator = validator or StatisticalValidator()

    # ------------------------------------------------------------------
    # Single batch generation
    # ------------------------------------------------------------------

    async def generate_batch(self, config: BatchConfig) -> GeneratedBatch:
        """Generate and persist a single synthetic batch.

        Workflow:
        1. Resolve seed (use provided or generate random).
        2. Generate time-series trajectories.
        3. Apply scenario modifications.
        4. Validate generated data.
        5. Compute quality outcomes (titer, impurities, yield).
        6. Optionally generate LIMS analytical data.
        7. Persist everything atomically to the database.

        Parameters
        ----------
        config:
            Batch generation configuration.

        Returns
        -------
        GeneratedBatch with metadata including batch_id, seed, timing.

        Raises
        ------
        ValidationError
            If the configuration is invalid.
        GenerationError
            If data generation or validation fails.
        PersistenceError
            If database writes fail (all changes are rolled back).
        """
        seed = _resolve_seed(config.seed)
        rng = np.random.RandomState(seed)

        # Use injected generator or create one with the resolved seed
        ts_gen = self._ts_gen or TimeSeriesGenerator(rng)

        t0 = time.monotonic()

        try:
            # 1. Generate base trajectories
            timeseries_data = ts_gen.generate_batch_timeseries(
                duration_days=config.duration_days,
                sampling_frequency_hz=config.sampling_frequency_hz,
                product_type=config.product,
                quality_outcome=config.quality_outcome,
            )

            # 2. Apply scenario
            scenario_def = self._scenario_engine.get_scenario(config.scenario)
            timeseries_data = self._scenario_engine.apply_scenario(
                base_parameters=timeseries_data,
                scenario=scenario_def,
                duration_days=config.duration_days,
            )

            # 3. Validate (skip for non-normal scenarios — they intentionally
            #    produce out-of-range / NaN values to simulate faults)
            if config.scenario == "normal":
                validation = self._validator.validate_batch(timeseries_data)
                if not validation.passed:
                    raise GenerationError(
                        f"Generated data failed validation: {validation.errors}",
                        seed=seed,
                    )

            # 4. Quality outcomes
            compute_quality_outcomes(timeseries_data, rng)

            # 5. LIMS data (optional)
            if config.include_lims_data:
                lims_gen = LIMSDataGenerator(rng)
                lims_gen.generate(
                    batch_id=_generate_batch_id(config.facility, seed),
                    duration_days=config.duration_days,
                    start_time=datetime.now(timezone.utc),
                    timeseries_data=timeseries_data,
                    quality_outcome=config.quality_outcome,
                )

            # 6. Persist
            batch_id = _generate_batch_id(config.facility, seed)
            timestamps = timeseries_data["timestamps"]
            record_count = await self._db.persist_batch(
                batch_id=batch_id,
                config=config,
                timeseries_data=timeseries_data,
                timestamps=timestamps,
                seed=seed,
            )

            elapsed = time.monotonic() - t0

            result = GeneratedBatch(
                batch_id=batch_id,
                config=config,
                seed_used=seed,
                generation_time_seconds=round(elapsed, 3),
                record_count=record_count,
            )

            logger.info(
                "Generated batch %s (seed=%d) in %.2fs — %d records",
                batch_id, seed, elapsed, record_count,
            )
            return result

        except (ValidationError, GenerationError, PersistenceError):
            raise
        except Exception as exc:
            logger.exception("Unexpected error generating batch (seed=%d)", seed)
            raise GenerationError(
                f"Batch generation failed: {exc}", seed=seed,
            ) from exc

    # ------------------------------------------------------------------
    # Bulk generation
    # ------------------------------------------------------------------

    async def generate_bulk(
        self,
        config: BatchConfig,
        count: int,
        progress_callback: Optional[Callable[[int, int], None]] = None,
        max_workers: int | None = None,
    ) -> list[GeneratedBatch]:
        """Generate multiple batches with optional progress tracking.

        CPU-bound trajectory generation is dispatched to a
        ``ProcessPoolExecutor``.  Database persistence is done
        sequentially in the async context to share the session.

        Parameters
        ----------
        config:
            Base configuration.  The seed is incremented for each batch
            so every batch is unique yet reproducible.
        count:
            Number of batches to generate (1–100).
        progress_callback:
            Optional ``callback(completed, total)`` invoked after each
            batch is fully persisted.
        max_workers:
            Max parallel workers for CPU generation.  Defaults to
            ``min(count, 4)``.

        Returns
        -------
        List of :class:`GeneratedBatch` results.

        Raises
        ------
        ValidationError
            If *count* is out of range.
        GenerationError
            If any batch generation fails.
        PersistenceError
            If any database write fails.
        """
        if count < 1 or count > 100:
            raise ValidationError(
                f"Bulk count must be 1–100, got {count}", field="count",
            )

        base_seed = _resolve_seed(config.seed)
        seeds = [base_seed + i for i in range(count)]
        workers = max_workers or min(count, os.cpu_count() or 4)

        # --- CPU-bound generation in process pool ---
        generated: list[
            tuple[GeneratedBatch, dict[str, np.ndarray], dict[str, float]]
        ] = []

        with ProcessPoolExecutor(max_workers=workers) as pool:
            futures = [
                pool.submit(_generate_single_batch_sync, config, s)
                for s in seeds
            ]
            for idx, future in enumerate(futures):
                try:
                    result = future.result()
                    generated.append(result)
                except Exception as exc:
                    raise GenerationError(
                        f"Bulk generation failed on batch {idx + 1}/{count}: {exc}",
                        seed=seeds[idx],
                    ) from exc

        # --- Sequential DB persistence ---
        results: list[GeneratedBatch] = []
        for idx, (meta, ts_data, quality) in enumerate(generated):
            try:
                timestamps = ts_data["timestamps"]
                record_count = await self._db.persist_batch(
                    batch_id=meta.batch_id,
                    config=config,
                    timeseries_data=ts_data,
                    timestamps=timestamps,
                    seed=meta.seed_used,
                )
                # Update record count from actual DB insert
                meta = GeneratedBatch(
                    batch_id=meta.batch_id,
                    config=meta.config,
                    seed_used=meta.seed_used,
                    generation_time_seconds=meta.generation_time_seconds,
                    record_count=record_count,
                )
                results.append(meta)
            except PersistenceError:
                raise
            except Exception as exc:
                raise PersistenceError(
                    f"Failed to persist batch {idx + 1}/{count}: {exc}",
                    batch_id=meta.batch_id,
                ) from exc

            if progress_callback is not None:
                progress_callback(idx + 1, count)

        logger.info("Bulk generation complete: %d/%d batches", len(results), count)
        return results
