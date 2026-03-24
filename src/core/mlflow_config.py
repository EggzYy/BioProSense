"""MLflow tracking server configuration.

Sets up connection to MLflow tracking URI and creates default experiments
for the bioprocess module.
"""

import logging
import socket

import mlflow

from src.core.config import get_settings

logger = logging.getLogger(__name__)

EXPERIMENTS = {
    "titer-predictor": "bioprocess/titer-predictor",
    "viability-trajectory": "bioprocess/viability-trajectory",
    "impurity-classifier": "bioprocess/impurity-classifier",
    "downstream-yield": "bioprocess/downstream-yield",
}


def _mlflow_server_reachable(uri: str, timeout: float = 2.0) -> bool:
    """Quick TCP check to see if the MLflow tracking server is listening."""
    try:
        from urllib.parse import urlparse

        parsed = urlparse(uri)
        host = parsed.hostname or "localhost"
        port = parsed.port or 5000
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except (OSError, ValueError):
        return False


def configure_mlflow() -> None:
    """Initialize MLflow tracking URI and create default experiments.

    Performs a fast TCP probe first so we don't block startup for 30+ seconds
    waiting on urllib3 retries when the tracking server is down.
    """
    settings = get_settings()
    mlflow.set_tracking_uri(settings.mlflow_tracking_uri)

    if not _mlflow_server_reachable(settings.mlflow_tracking_uri):
        logger.warning(
            "MLflow tracking server not reachable at %s — model tracking disabled",
            settings.mlflow_tracking_uri,
        )
        return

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
