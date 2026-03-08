"""Generic Optuna hyperparameter tuning utilities with MLflow integration.

Provides a reusable objective wrapper that logs each trial's parameters and
objective value to MLflow as nested runs, plus a convenience helper to create
and execute an Optuna study with full MLflow tracking.

Requirement: 8.4
"""

from __future__ import annotations

import logging
from typing import Any, Callable, Protocol

import mlflow
import optuna

logger = logging.getLogger(__name__)


class ObjectiveFn(Protocol):
    """Protocol for an Optuna objective function."""

    def __call__(self, trial: optuna.Trial) -> float: ...


def mlflow_objective_wrapper(
    objective_fn: ObjectiveFn,
    parent_run_id: str | None = None,
) -> Callable[[optuna.Trial], float]:
    """Wrap an Optuna objective so each trial is logged to MLflow.

    Each trial is executed inside a nested MLflow child run.  The wrapper
    logs every parameter suggested by the trial and the resulting objective
    value.  Pruned trials are recorded with a ``pruned=True`` tag.

    Args:
        objective_fn: The original objective callable that accepts an
            ``optuna.Trial`` and returns a float metric.
        parent_run_id: Optional MLflow run ID to use as the parent for
            nested child runs.  When *None*, the currently active run is
            used as the parent.

    Returns:
        A wrapped objective callable suitable for ``study.optimize()``.
    """

    def _wrapped(trial: optuna.Trial) -> float:
        run_name = f"trial-{trial.number}"
        with mlflow.start_run(run_name=run_name, nested=True) as child_run:
            try:
                value = objective_fn(trial)
            except optuna.TrialPruned:
                mlflow.set_tag("pruned", "True")
                mlflow.log_metric("objective_value", float("nan"))
                logger.info("Trial %d pruned", trial.number)
                raise

            # Log all suggested parameters
            for key, param_value in trial.params.items():
                mlflow.log_param(key, param_value)

            mlflow.log_metric("objective_value", value)
            mlflow.set_tag("trial_number", str(trial.number))
            logger.info(
                "Trial %d finished: objective=%.6f params=%s",
                trial.number,
                value,
                trial.params,
            )
        return value

    return _wrapped


def run_study(
    objective_fn: ObjectiveFn,
    *,
    study_name: str,
    direction: str = "maximize",
    n_trials: int = 50,
    experiment_name: str | None = None,
    parent_run_name: str | None = None,
    study_kwargs: dict[str, Any] | None = None,
    optimize_kwargs: dict[str, Any] | None = None,
) -> optuna.Study:
    """Create and run an Optuna study with MLflow tracking.

    A parent MLflow run is created for the entire study, and each trial is
    logged as a nested child run via :func:`mlflow_objective_wrapper`.

    Args:
        objective_fn: Objective callable (``trial -> float``).
        study_name: Name for the Optuna study.
        direction: Optimization direction (``"maximize"`` or ``"minimize"``).
        n_trials: Number of trials to run.
        experiment_name: MLflow experiment name.  If provided, the experiment
            is set before starting the parent run.
        parent_run_name: Display name for the parent MLflow run.  Defaults to
            ``study_name``.
        study_kwargs: Extra keyword arguments forwarded to
            ``optuna.create_study``.
        optimize_kwargs: Extra keyword arguments forwarded to
            ``study.optimize`` (e.g. ``timeout``, ``callbacks``).

    Returns:
        The completed :class:`optuna.Study` instance.
    """
    if experiment_name is not None:
        mlflow.set_experiment(experiment_name)

    study = optuna.create_study(
        study_name=study_name,
        direction=direction,
        **(study_kwargs or {}),
    )

    run_name = parent_run_name or study_name
    with mlflow.start_run(run_name=run_name) as parent_run:
        mlflow.log_param("study_name", study_name)
        mlflow.log_param("direction", direction)
        mlflow.log_param("n_trials", n_trials)

        wrapped = mlflow_objective_wrapper(
            objective_fn, parent_run_id=parent_run.info.run_id
        )

        study.optimize(wrapped, n_trials=n_trials, **(optimize_kwargs or {}))

        # Log best trial summary to the parent run
        if study.best_trial is not None:
            best = study.best_trial
            mlflow.log_metric("best_objective_value", best.value)
            for key, val in best.params.items():
                mlflow.log_param(f"best_{key}", val)
            mlflow.set_tag("best_trial_number", str(best.number))

        logger.info(
            "Study '%s' complete – best value: %.6f",
            study_name,
            study.best_value,
        )

    return study
