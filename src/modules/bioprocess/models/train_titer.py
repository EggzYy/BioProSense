"""Training pipeline for the TiterPredictor XGBoost model.

Loads training data (from a DataFrame or TimescaleDB), validates SHA-256
checksums, engineers features, tunes hyperparameters with Optuna, trains
the final model, computes SHAP artifacts, and registers the model in
MLflow Registry when R² > 0.85.

Requirements: 8.1, 8.2, 8.3, 10.7
"""

from __future__ import annotations

import hashlib
import json
import logging
import tempfile
from pathlib import Path
from typing import Any

import mlflow
import mlflow.xgboost
import numpy as np
import optuna
import pandas as pd
import shap
import xgboost as xgb
import yaml
from sklearn.metrics import mean_squared_error, r2_score
from sklearn.model_selection import train_test_split

from .optuna_tuning import run_study

logger = logging.getLogger(__name__)

# Default config path
_CONFIG_PATH = Path(__file__).parent / "configs" / "titer_predictor.yaml"

# MLflow model name for registry
_REGISTRY_MODEL_NAME = "TiterPredictor"


def _load_config(config_path: Path | None = None) -> dict[str, Any]:
    """Load titer predictor YAML configuration."""
    path = config_path or _CONFIG_PATH
    with open(path) as f:
        return yaml.safe_load(f)


def verify_checksums(
    df: pd.DataFrame,
    checksum_column: str = "checksum",
    data_columns: list[str] | None = None,
    max_failure_rate: float = 0.01,
) -> tuple[pd.DataFrame, float]:
    """Verify SHA-256 checksums on training data rows.

    For each row that has a checksum value, recomputes SHA-256 over the
    concatenated string representation of *data_columns* and compares it
    to the stored checksum.  Rows without a checksum column or with null
    checksums are considered valid (no checksum to verify).

    Args:
        df: Training DataFrame.
        checksum_column: Column name containing expected SHA-256 hex digests.
        data_columns: Columns to include in the hash.  Defaults to all
            columns except *checksum_column*.
        max_failure_rate: Maximum fraction of rows allowed to fail (default 1 %).

    Returns:
        Tuple of (valid_df, failure_rate).

    Raises:
        ValueError: If more than *max_failure_rate* of rows fail validation.
    """
    if checksum_column not in df.columns:
        logger.info("No checksum column '%s' found; skipping validation", checksum_column)
        return df, 0.0

    cols = data_columns or [c for c in df.columns if c != checksum_column]

    has_checksum = df[checksum_column].notna()
    rows_to_check = df[has_checksum]

    if rows_to_check.empty:
        logger.info("No rows with checksums to verify")
        return df, 0.0

    failed = 0
    valid_mask = pd.Series(True, index=df.index)

    for idx in rows_to_check.index:
        row_data = "|".join(str(df.at[idx, c]) for c in cols)
        computed = hashlib.sha256(row_data.encode("utf-8")).hexdigest()
        expected = str(df.at[idx, checksum_column]).strip()
        if computed != expected:
            failed += 1
            valid_mask.at[idx] = False

    total_checked = len(rows_to_check)
    failure_rate = failed / total_checked if total_checked > 0 else 0.0

    logger.info(
        "Checksum validation: %d/%d failed (%.2f%%)",
        failed,
        total_checked,
        failure_rate * 100,
    )

    if failure_rate > max_failure_rate:
        raise ValueError(
            f"SHA-256 checksum validation failed: {failure_rate:.2%} of rows "
            f"failed (threshold: {max_failure_rate:.2%}). "
            f"Rejecting training data per Requirement 10.7."
        )

    valid_df = df[valid_mask].copy()
    return valid_df, failure_rate



def _build_optuna_objective(
    X_train: pd.DataFrame,
    y_train: pd.Series,
    X_val: pd.DataFrame,
    y_val: pd.Series,
    config: dict[str, Any],
) -> callable:
    """Build an Optuna objective that trains XGBoost with trial-suggested params.

    The objective returns the validation R² score (to be maximised).
    """

    def objective(trial: optuna.Trial) -> float:
        defaults = config.get("hyperparameters", {})

        params = {
            "max_depth": trial.suggest_int("max_depth", 3, 10),
            "n_estimators": trial.suggest_int("n_estimators", 100, 500),
            "learning_rate": trial.suggest_float("learning_rate", 0.01, 0.3, log=True),
            "subsample": trial.suggest_float("subsample", 0.6, 1.0),
            "colsample_bytree": trial.suggest_float("colsample_bytree", 0.6, 1.0),
            "min_child_weight": trial.suggest_int("min_child_weight", 1, 10),
            "gamma": trial.suggest_float("gamma", 0.0, 1.0),
            "reg_alpha": trial.suggest_float("reg_alpha", 1e-3, 10.0, log=True),
            "reg_lambda": trial.suggest_float("reg_lambda", 1e-3, 10.0, log=True),
            "objective": defaults.get("objective", "reg:squarederror"),
            "eval_metric": defaults.get("eval_metric", "rmse"),
        }

        model = xgb.XGBRegressor(**params, random_state=42)
        model.fit(
            X_train,
            y_train,
            eval_set=[(X_val, y_val)],
            verbose=False,
        )

        y_pred = model.predict(X_val)
        r2 = r2_score(y_val, y_pred)
        return r2

    return objective


def train_titer_model(
    training_data: pd.DataFrame,
    target_column: str = "final_titer_g_l",
    feature_columns: list[str] | None = None,
    *,
    config_path: Path | None = None,
    experiment_name: str = "bioprocess/titer-predictor",
    n_trials: int = 50,
    test_size: float = 0.2,
    random_state: int = 42,
    checksum_column: str = "checksum",
    register_model: bool = True,
) -> dict[str, Any]:
    """Train a TiterPredictor XGBoost model with Optuna hyperparameter tuning.

    End-to-end pipeline:
    1. Verify SHA-256 checksums on training data (Req 10.7)
    2. Split data into train/validation sets
    3. Run Optuna study to find best hyperparameters (Req 8.4)
    4. Train final model on full training data with best params
    5. Compute R² and RMSE metrics (Req 8.1)
    6. Compute SHAP feature importances and log as MLflow artifacts (Req 8.3)
    7. Log hyperparameters and metrics to MLflow (Req 8.1)
    8. Register model in MLflow Registry if R² > 0.85 (Req 8.2)

    Args:
        training_data: DataFrame containing features and target.
        target_column: Name of the target column.
        feature_columns: Feature column names.  If *None*, all columns
            except *target_column* and *checksum_column* are used.
        config_path: Path to YAML config (defaults to built-in config).
        experiment_name: MLflow experiment name.
        n_trials: Number of Optuna trials.
        test_size: Fraction of data for validation.
        random_state: Random seed for reproducibility.
        checksum_column: Column with SHA-256 checksums (Req 10.7).
        register_model: Whether to register the model if threshold is met.

    Returns:
        Dict with keys: ``r2``, ``rmse``, ``best_params``,
        ``registered`` (bool), ``mlflow_run_id``.

    Raises:
        ValueError: If checksum validation fails (>1 % failure rate).
    """
    config = _load_config(config_path)
    r2_threshold = config.get("registration_threshold", {}).get("r2", 0.85)

    # ------------------------------------------------------------------
    # Step 1: Verify SHA-256 checksums (Req 10.7)
    # ------------------------------------------------------------------
    training_data, failure_rate = verify_checksums(
        training_data,
        checksum_column=checksum_column,
    )
    logger.info("Training data after checksum validation: %d rows", len(training_data))

    # ------------------------------------------------------------------
    # Step 2: Prepare features and target
    # ------------------------------------------------------------------
    exclude_cols = {target_column, checksum_column}
    if feature_columns is None:
        feature_columns = [c for c in training_data.columns if c not in exclude_cols]

    X = training_data[feature_columns].copy()
    y = training_data[target_column].copy()

    X_train, X_val, y_train, y_val = train_test_split(
        X, y, test_size=test_size, random_state=random_state,
    )

    # ------------------------------------------------------------------
    # Step 3: Optuna hyperparameter tuning (Req 8.4)
    # ------------------------------------------------------------------
    objective_fn = _build_optuna_objective(X_train, y_train, X_val, y_val, config)

    study = run_study(
        objective_fn,
        study_name="titer-predictor-tuning",
        direction="maximize",
        n_trials=n_trials,
        experiment_name=experiment_name,
        parent_run_name="titer-tuning",
    )

    best_params = study.best_params
    logger.info("Best Optuna params: %s (R²=%.4f)", best_params, study.best_value)

    # ------------------------------------------------------------------
    # Step 4-8: Train final model and log to MLflow
    # ------------------------------------------------------------------
    defaults = config.get("hyperparameters", {})
    final_params = {
        **best_params,
        "objective": defaults.get("objective", "reg:squarederror"),
        "eval_metric": defaults.get("eval_metric", "rmse"),
    }

    mlflow.set_experiment(experiment_name)

    with mlflow.start_run(run_name="titer-final-model") as run:
        # Log all hyperparameters (Req 8.1)
        mlflow.log_params(final_params)
        mlflow.log_param("n_trials", n_trials)
        mlflow.log_param("test_size", test_size)
        mlflow.log_param("random_state", random_state)
        mlflow.log_param("checksum_failure_rate", failure_rate)
        mlflow.log_param("training_rows", len(training_data))

        # Train final model on full training split
        final_model = xgb.XGBRegressor(**final_params, random_state=random_state)
        final_model.fit(
            X_train,
            y_train,
            eval_set=[(X_val, y_val)],
            verbose=False,
        )

        # Compute metrics (Req 8.1)
        y_pred = final_model.predict(X_val)
        r2 = float(r2_score(y_val, y_pred))
        rmse = float(np.sqrt(mean_squared_error(y_val, y_pred)))

        mlflow.log_metric("r2", r2)
        mlflow.log_metric("rmse", rmse)
        logger.info("Final model metrics: R²=%.4f, RMSE=%.4f", r2, rmse)

        # Compute and log SHAP artifacts (Req 8.3)
        _log_shap_artifacts(final_model, X_val, feature_columns)

        # Log the model to MLflow
        mlflow.xgboost.log_model(
            final_model,
            name="model",
            input_example=X_val.iloc[:1],
        )

        # Register model if R² exceeds threshold (Req 8.2)
        registered = False
        if register_model and r2 > r2_threshold:
            model_uri = f"runs:/{run.info.run_id}/model"
            result = mlflow.register_model(model_uri, _REGISTRY_MODEL_NAME)
            registered = True
            logger.info(
                "Model registered as '%s' version %s (R²=%.4f > %.2f)",
                _REGISTRY_MODEL_NAME,
                result.version,
                r2,
                r2_threshold,
            )
        elif register_model:
            logger.info(
                "Model NOT registered: R²=%.4f <= threshold %.2f",
                r2,
                r2_threshold,
            )

        return {
            "r2": r2,
            "rmse": rmse,
            "best_params": best_params,
            "registered": registered,
            "mlflow_run_id": run.info.run_id,
        }


def _log_shap_artifacts(
    model: xgb.XGBRegressor,
    X_val: pd.DataFrame,
    feature_columns: list[str],
) -> None:
    """Compute SHAP values and log summary plot + importances as MLflow artifacts."""
    try:
        # XGBoost 3.x stores base_score as '[1.23E0]' (array notation) which
        # SHAP 0.49.x can't parse — it does float(base_score) and crashes.
        # Monkey-patch Python's built-in float to handle the bracket format.
        import builtins

        _builtin_float = builtins.float

        class _PatchedFloat(_builtin_float):
            """float subclass that strips XGBoost 3.x array brackets."""

            def __new__(cls, x=0):  # type: ignore[no-untyped-def]
                if isinstance(x, str) and x.startswith("[") and x.endswith("]"):
                    x = x.strip("[]")
                return _builtin_float.__new__(cls, x)

        builtins.float = _PatchedFloat  # type: ignore[assignment]
        try:
            explainer = shap.TreeExplainer(model)
            shap_values = explainer.shap_values(X_val)
        finally:
            builtins.float = _builtin_float  # always restore

        # Mean absolute SHAP values per feature
        mean_abs_shap = np.abs(shap_values).mean(axis=0)
        importance_dict = {
            col: float(val)
            for col, val in zip(feature_columns, mean_abs_shap)
        }
        # Sort descending
        importance_dict = dict(
            sorted(importance_dict.items(), key=lambda kv: kv[1], reverse=True)
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            # Save feature importances as JSON
            importances_path = Path(tmpdir) / "shap_feature_importances.json"
            with open(importances_path, "w") as f:
                json.dump(importance_dict, f, indent=2)
            mlflow.log_artifact(str(importances_path))

            # Save raw SHAP values as numpy array
            shap_path = Path(tmpdir) / "shap_values.npy"
            np.save(str(shap_path), shap_values)
            mlflow.log_artifact(str(shap_path))

        logger.info("SHAP artifacts logged to MLflow")
    except Exception:
        logger.warning("Failed to compute/log SHAP artifacts", exc_info=True)
