"""MLflow tracking server configuration.

Sets up connection to MLflow tracking URI and creates default experiments
for the bioprocess module.
"""

import logging

import mlflow

from src.core.config import get_settings

logger = logging.getLogger(__name__)

EXPERIMENTS = {
    "titer-predictor": "bioprocess/titer-predictor",
    "viability-trajectory": "bioprocess/viability-trajectory",
    "impurity-classifier": "bioprocess/impurity-classifier",
    "downstream-yield": "bioprocess/downstream-yield",
}


def configure_mlflow() -> None:
    """Initialize MLflow tracking URI and create default experiments."""
    settings = get_settings()
    mlflow.set_tracking_uri(settings.mlflow_tracking_uri)

    try:
        if mlflow.get_experiment_by_name(settings.mlflow_default_experiment) is None:
            mlflow.create_experiment(settings.mlflow_default_experiment)
            logger.info("Created MLflow experiment: %s", settings.mlflow_default_experiment)

        for key, experiment_name in EXPERIMENTS.items():
            if mlflow.get_experiment_by_name(experiment_name) is None:
                mlflow.create_experiment(experiment_name)
                logger.info("Created MLflow experiment: %s", experiment_name)
    except Exception:
        logger.warning("MLflow tracking server not available — model tracking disabled")


def get_experiment_name(model_key: str) -> str:
    """Return the MLflow experiment name for a given model key."""
    return EXPERIMENTS.get(model_key, get_settings().mlflow_default_experiment)
