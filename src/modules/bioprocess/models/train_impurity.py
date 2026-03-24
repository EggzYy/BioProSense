"""Training pipeline for the ImpurityClassifier Random Forest models.

Loads training data, validates SHA-256 checksums, tunes hyperparameters
with Optuna, trains three separate Random Forest models (HCP, aggregates,
charge variants), computes SHAP artifacts, and registers each model in
MLflow Registry when accuracy > 90%.

Requirements: 8.1, 8.2, 8.3
"""

from __future__ import annotations

import json
import logging
import tempfile
from pathlib import Path
from typing import Any

import mlflow
import mlflow.sklearn
import numpy as np
import optuna
import pandas as pd
import shap
import yaml
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score
from sklearn.model_selection import train_test_split

from .optuna_tuning import run_study
from .train_titer import verify_checksums

logger = logging.getLogger(__name__)

_CONFIG_PATH = Path(__file__).parent / "configs" / "impurity_classifier.yaml"

# MLflow registry names for the three impurity models
_REGISTRY_NAMES = {
    "hcp": "ImpurityClassifier_HCP",
    "aggregates": "ImpurityClassifier_Aggregates",
    "charge_variants": "ImpurityClassifier_ChargeVariants",
}


def _load_config(config_path: Path | None = None) -> dict[str, Any]:
    """Load impurity classifier YAML configuration."""
    path = config_path or _CONFIG_PATH
    with open(path) as f:
        return yaml.safe_load(f)


def _build_optuna_objective(
    X_train: pd.DataFrame,
    y_train: pd.Series,
    X_val: pd.DataFrame,
    y_val: pd.Series,
    config: dict[str, Any],
) -> callable:
    """Build an Optuna objective that trains a Random Forest with trial-suggested params.

    The objective returns the validation accuracy (to be maximised).
    """

    def objective(trial: optuna.Trial) -> float:
        defaults = config.get("hyperparameters", {})

        params = {
            "n_estimators": trial.suggest_int("n_estimators", 50, 300),
            "max_depth": trial.suggest_int("max_depth", 3, 20),
            "min_samples_split": trial.suggest_int("min_samples_split", 2, 20),
            "min_samples_leaf": trial.suggest_int("min_samples_leaf", 1, 10),
            "random_state": defaults.get("random_state", 42),
        }

        model = RandomForestClassifier(**params)
        model.fit(X_train, y_train)

        y_pred = model.predict(X_val)
        accuracy = accuracy_score(y_val, y_pred)
        return accuracy

    return objective


def _log_shap_artifacts(
    model: RandomForestClassifier,
    X_val: pd.DataFrame,
    feature_columns: list[str],
    impurity_type: str,
) -> None:
    """Compute SHAP values and log feature importances as MLflow artifacts."""
    try:
        explainer = shap.TreeExplainer(model)
        shap_values = explainer.shap_values(X_val)

        # For multi-class classifiers shap_values may be:
        #  - a list of 2D arrays (one per class), or
        #  - a single 3D array of shape (n_samples, n_features, n_classes).
        # Aggregate across classes by taking the mean absolute value.
        if isinstance(shap_values, list):
            # Stack into (n_classes, n_samples, n_features) then mean over classes
            shap_arr = np.mean(np.abs(np.array(shap_values)), axis=0)
        elif shap_values.ndim == 3:
            # Shape (n_samples, n_features, n_classes) — mean over classes
            shap_arr = np.mean(np.abs(shap_values), axis=2)
        else:
            shap_arr = np.abs(shap_values)

        mean_abs_shap = shap_arr.mean(axis=0)
        importance_dict = {
            col: float(val)
            for col, val in zip(feature_columns, mean_abs_shap)
        }
        importance_dict = dict(
            sorted(importance_dict.items(), key=lambda kv: kv[1], reverse=True)
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            importances_path = Path(tmpdir) / f"shap_feature_importances_{impurity_type}.json"
            with open(importances_path, "w") as f:
                json.dump(importance_dict, f, indent=2)
            mlflow.log_artifact(str(importances_path))

            shap_path = Path(tmpdir) / f"shap_values_{impurity_type}.npy"
            np.save(str(shap_path), shap_arr.mean(axis=0) if shap_arr.ndim > 1 else shap_arr)
            mlflow.log_artifact(str(shap_path))

        logger.info("SHAP artifacts logged for %s", impurity_type)
    except Exception:
        logger.warning("Failed to compute/log SHAP artifacts for %s", impurity_type, exc_info=True)


def _train_single_model(
    X_train: pd.DataFrame,
    y_train: pd.Series,
    X_val: pd.DataFrame,
    y_val: pd.Series,
    impurity_type: str,
    feature_columns: list[str],
    config: dict[str, Any],
    *,
    n_trials: int = 50,
    experiment_name: str = "bioprocess/impurity-classifier",
    register_model: bool = True,
) -> dict[str, Any]:
    """Train a single Random Forest model for one impurity type.

    Runs Optuna tuning, trains the final model, logs SHAP artifacts,
    and optionally registers in MLflow Registry.

    Returns:
        Dict with ``accuracy``, ``best_params``, ``registered``, ``mlflow_run_id``.
    """
    accuracy_threshold = config.get("registration_threshold", {}).get("accuracy", 0.90)
    registry_name = _REGISTRY_NAMES[impurity_type]

    # Optuna hyperparameter tuning (Req 8.4)
    objective_fn = _build_optuna_objective(X_train, y_train, X_val, y_val, config)

    study = run_study(
        objective_fn,
        study_name=f"impurity-{impurity_type}-tuning",
        direction="maximize",
        n_trials=n_trials,
        experiment_name=experiment_name,
        parent_run_name=f"impurity-{impurity_type}-tuning",
    )

    best_params = study.best_params
    best_params["random_state"] = config.get("hyperparameters", {}).get("random_state", 42)
    logger.info(
        "Best Optuna params for %s: %s (accuracy=%.4f)",
        impurity_type,
        best_params,
        study.best_value,
    )

    # Train final model and log to MLflow
    with mlflow.start_run(run_name=f"impurity-{impurity_type}-final") as run:
        mlflow.log_params(best_params)
        mlflow.log_param("impurity_type", impurity_type)

        final_model = RandomForestClassifier(**best_params)
        final_model.fit(X_train, y_train)

        y_pred = final_model.predict(X_val)
        accuracy = float(accuracy_score(y_val, y_pred))

        mlflow.log_metric("accuracy", accuracy)
        logger.info("Final %s model accuracy: %.4f", impurity_type, accuracy)

        # SHAP artifacts (Req 8.3)
        _log_shap_artifacts(final_model, X_val, feature_columns, impurity_type)

        # Log model to MLflow
        mlflow.sklearn.log_model(
            final_model,
            name="model",
            input_example=X_val.iloc[:1],
        )

        # Register if accuracy exceeds threshold (Req 8.2)
        registered = False
        if register_model and accuracy > accuracy_threshold:
            model_uri = f"runs:/{run.info.run_id}/model"
            result = mlflow.register_model(model_uri, registry_name)
            registered = True
            logger.info(
                "Model registered as '%s' version %s (accuracy=%.4f > %.2f)",
                registry_name,
                result.version,
                accuracy,
                accuracy_threshold,
            )
        elif register_model:
            logger.info(
                "Model NOT registered for %s: accuracy=%.4f <= threshold %.2f",
                impurity_type,
                accuracy,
                accuracy_threshold,
            )

        return {
            "accuracy": accuracy,
            "best_params": best_params,
            "registered": registered,
            "mlflow_run_id": run.info.run_id,
        }


def train_impurity_models(
    training_data: pd.DataFrame,
    target_columns: dict[str, str] | None = None,
    feature_columns: list[str] | None = None,
    *,
    config_path: Path | None = None,
    experiment_name: str = "bioprocess/impurity-classifier",
    n_trials: int = 50,
    test_size: float = 0.2,
    random_state: int = 42,
    checksum_column: str = "checksum",
    register_model: bool = True,
) -> dict[str, Any]:
    """Train three ImpurityClassifier Random Forest models with Optuna tuning.

    End-to-end pipeline:
    1. Verify SHA-256 checksums on training data (Req 10.7)
    2. Split data into train/validation sets
    3. For each impurity type (HCP, aggregates, charge variants):
       a. Run Optuna study to find best hyperparameters (Req 8.4)
       b. Train final model with best params
       c. Compute accuracy metric (Req 8.1)
       d. Compute SHAP feature importances and log as MLflow artifacts (Req 8.3)
       e. Log hyperparameters and metrics to MLflow (Req 8.1)
       f. Register model in MLflow Registry if accuracy > 90% (Req 8.2)

    Args:
        training_data: DataFrame containing features and target columns.
        target_columns: Mapping of impurity type to target column name.
            Defaults to ``{"hcp": "hcp_ppm", "aggregates": "aggregates_pct",
            "charge_variants": "charge_variants_pct"}``.
        feature_columns: Feature column names.  If *None*, all columns
            except target and checksum columns are used.
        config_path: Path to YAML config (defaults to built-in config).
        experiment_name: MLflow experiment name.
        n_trials: Number of Optuna trials per model.
        test_size: Fraction of data for validation.
        random_state: Random seed for reproducibility.
        checksum_column: Column with SHA-256 checksums.
        register_model: Whether to register models if threshold is met.

    Returns:
        Dict keyed by impurity type, each containing ``accuracy``,
        ``best_params``, ``registered`` (bool), ``mlflow_run_id``.

    Raises:
        ValueError: If checksum validation fails (>1 % failure rate).
    """
    config = _load_config(config_path)

    if target_columns is None:
        target_columns = {
            "hcp": "hcp_ppm",
            "aggregates": "aggregates_pct",
            "charge_variants": "charge_variants_pct",
        }

    # ------------------------------------------------------------------
    # Step 1: Verify SHA-256 checksums (Req 10.7)
    # ------------------------------------------------------------------
    training_data, failure_rate = verify_checksums(
        training_data,
        checksum_column=checksum_column,
    )
    logger.info("Training data after checksum validation: %d rows", len(training_data))

    # ------------------------------------------------------------------
    # Step 2: Determine feature columns
    # ------------------------------------------------------------------
    exclude_cols = set(target_columns.values()) | {checksum_column}
    if feature_columns is None:
        feature_columns = [c for c in training_data.columns if c not in exclude_cols]

    X = training_data[feature_columns].copy()

    # ------------------------------------------------------------------
    # Step 3: Train each impurity model
    # ------------------------------------------------------------------
    mlflow.set_experiment(experiment_name)
    results: dict[str, Any] = {}

    for impurity_type, target_col in target_columns.items():
        logger.info("Training %s model (target=%s)", impurity_type, target_col)

        y_raw = training_data[target_col].copy()

        # Discretize continuous targets into risk categories for classification.
        # Uses tercile-based binning: low / medium / high risk.
        y = pd.cut(y_raw, bins=3, labels=["low", "medium", "high"])

        X_train, X_val, y_train, y_val = train_test_split(
            X, y, test_size=test_size, random_state=random_state,
        )

        model_result = _train_single_model(
            X_train,
            y_train,
            X_val,
            y_val,
            impurity_type=impurity_type,
            feature_columns=feature_columns,
            config=config,
            n_trials=n_trials,
            experiment_name=experiment_name,
            register_model=register_model,
        )

        results[impurity_type] = model_result

    logger.info(
        "Impurity training complete — accuracies: %s",
        {k: v["accuracy"] for k, v in results.items()},
    )

    return results
