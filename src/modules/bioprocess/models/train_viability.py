"""Training pipeline for the ViabilityTrajectoryModel PyTorch LSTM.

Loads training sequences, fits a StandardScaler, tunes LSTM hyperparameters
with Optuna, trains the final model with teacher forcing and MSE loss,
applies gradient clipping when gradient norms exceed the configured
threshold, logs gradient norms to MLflow, saves the scaler artifact
alongside the model, and registers in MLflow Registry when R² > 0.80.

Requirements: 8.1, 8.2, 8.3, 9.4
"""

from __future__ import annotations

import json
import logging
import tempfile
from pathlib import Path
from typing import Any

import mlflow
import mlflow.pytorch
import numpy as np
import optuna
import torch
import torch.nn as nn
import yaml
from sklearn.metrics import r2_score
from sklearn.preprocessing import StandardScaler

from .optuna_tuning import run_study

logger = logging.getLogger(__name__)

_CONFIG_PATH = Path(__file__).parent / "configs" / "viability_trajectory.yaml"
_REGISTRY_MODEL_NAME = "ViabilityTrajectory"

# Input features: VCD, glucose, lactate, viability
_NUM_FEATURES = 4
# Viability is the prediction target (index 3)
_VIABILITY_INDEX = 3


def _load_config(config_path: Path | None = None) -> dict[str, Any]:
    """Load viability trajectory YAML configuration."""
    path = config_path or _CONFIG_PATH
    with open(path) as f:
        return yaml.safe_load(f)


# ------------------------------------------------------------------
# LSTM Model Definition
# ------------------------------------------------------------------

class ViabilityLSTM(nn.Module):
    """PyTorch LSTM for viability trajectory prediction.

    Architecture matches the inference model in ``viability_trajectory.py``:
    configurable LSTM layers with a linear output head that produces
    one viability value per timestep.

    Args:
        input_size: Number of input features (default 4).
        hidden_size: LSTM hidden dimension (default 64).
        num_layers: Number of stacked LSTM layers (default 2).
        dropout: Dropout between LSTM layers (default 0.2).
    """

    def __init__(
        self,
        input_size: int = _NUM_FEATURES,
        hidden_size: int = 64,
        num_layers: int = 2,
        dropout: float = 0.2,
    ) -> None:
        super().__init__()
        self.hidden_size = hidden_size
        self.num_layers = num_layers

        self.lstm = nn.LSTM(
            input_size=input_size,
            hidden_size=hidden_size,
            num_layers=num_layers,
            dropout=dropout if num_layers > 1 else 0.0,
            batch_first=True,
        )
        self.fc = nn.Linear(hidden_size, 1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        """Forward pass.

        Args:
            x: Input tensor of shape ``(batch, seq_len, input_size)``.

        Returns:
            Predictions of shape ``(batch, seq_len, 1)``.
        """
        lstm_out, _ = self.lstm(x)
        return self.fc(lstm_out)


# ------------------------------------------------------------------
# Sequence Dataset Helpers
# ------------------------------------------------------------------

def create_sequences(
    data: np.ndarray,
    lookback: int = 24,
    forecast_horizon: int = 48,
) -> tuple[np.ndarray, np.ndarray]:
    """Create sliding-window sequences from time-series data.

    Args:
        data: Array of shape ``(timesteps, num_features)``.
        lookback: Number of input timesteps per sequence.
        forecast_horizon: Number of output timesteps to predict.

    Returns:
        Tuple of ``(X, y)`` where:
        - X has shape ``(num_sequences, lookback, num_features)``
        - y has shape ``(num_sequences, forecast_horizon)`` containing
          viability values only.
    """
    X_list: list[np.ndarray] = []
    y_list: list[np.ndarray] = []

    total = len(data)
    for i in range(total - lookback - forecast_horizon + 1):
        X_list.append(data[i : i + lookback])
        y_list.append(data[i + lookback : i + lookback + forecast_horizon, _VIABILITY_INDEX])

    return np.array(X_list), np.array(y_list)


# ------------------------------------------------------------------
# Training Loop with Teacher Forcing
# ------------------------------------------------------------------

def _train_epoch(
    model: ViabilityLSTM,
    X_train: torch.Tensor,
    y_train: torch.Tensor,
    optimizer: torch.optim.Optimizer,
    criterion: nn.Module,
    teacher_forcing_ratio: float,
    gradient_clip_max_norm: float,
    gradient_norm_threshold: float,
    batch_size: int,
) -> tuple[float, list[float]]:
    """Run one training epoch with teacher forcing and conditional gradient clipping.

    Args:
        model: The LSTM model.
        X_train: Input sequences ``(N, lookback, features)``.
        y_train: Target viability ``(N, forecast_horizon)``.
        optimizer: Optimizer instance.
        criterion: Loss function (MSE).
        teacher_forcing_ratio: Probability of using ground truth as next input.
        gradient_clip_max_norm: Max norm for gradient clipping (Req 9.4).
        gradient_norm_threshold: Threshold above which clipping is applied.
        batch_size: Mini-batch size.

    Returns:
        Tuple of (epoch_loss, gradient_norms) where gradient_norms is a
        list of per-batch gradient norms.
    """
    model.train()
    n_samples = X_train.size(0)
    indices = torch.randperm(n_samples)
    total_loss = 0.0
    n_batches = 0
    grad_norms: list[float] = []

    for start in range(0, n_samples, batch_size):
        end = min(start + batch_size, n_samples)
        batch_idx = indices[start:end]
        x_batch = X_train[batch_idx]
        y_batch = y_train[batch_idx]

        forecast_len = y_batch.size(1)
        use_teacher_forcing = torch.rand(1).item() < teacher_forcing_ratio

        # Forward pass through the lookback window to get hidden state
        lstm_out, (h, c) = model.lstm(x_batch)
        predictions: list[torch.Tensor] = []

        # Start with the last input timestep
        current_input = x_batch[:, -1:, :]  # (batch, 1, features)

        for t in range(forecast_len):
            out, (h, c) = model.lstm(current_input, (h, c))
            pred = model.fc(out)  # (batch, 1, 1)
            predictions.append(pred.squeeze(-1))  # (batch, 1)

            if use_teacher_forcing and t < forecast_len - 1:
                # Use ground truth viability as the viability feature
                next_input = current_input.clone()
                next_input[:, :, _VIABILITY_INDEX] = y_batch[:, t].unsqueeze(1)
                current_input = next_input
            else:
                # Use model's own prediction as the viability feature
                next_input = current_input.clone()
                next_input[:, :, _VIABILITY_INDEX] = pred.squeeze(-1)
                current_input = next_input

        pred_seq = torch.cat(predictions, dim=1)  # (batch, forecast_len)
        loss = criterion(pred_seq, y_batch)

        optimizer.zero_grad()
        loss.backward()

        # Compute gradient norm and conditionally clip (Req 9.4)
        grad_norm = _compute_gradient_norm(model)
        grad_norms.append(grad_norm)

        if grad_norm > gradient_norm_threshold:
            nn.utils.clip_grad_norm_(model.parameters(), max_norm=gradient_clip_max_norm)

        optimizer.step()

        total_loss += loss.item()
        n_batches += 1

    epoch_loss = total_loss / max(n_batches, 1)
    return epoch_loss, grad_norms


def _compute_gradient_norm(model: nn.Module) -> float:
    """Compute the total L2 norm of all model gradients."""
    total_norm_sq = 0.0
    for p in model.parameters():
        if p.grad is not None:
            total_norm_sq += p.grad.data.norm(2).item() ** 2
    return total_norm_sq ** 0.5


# ------------------------------------------------------------------
# Optuna Objective
# ------------------------------------------------------------------

def _build_optuna_objective(
    X_train: torch.Tensor,
    y_train: torch.Tensor,
    X_val: torch.Tensor,
    y_val: torch.Tensor,
    config: dict[str, Any],
) -> callable:
    """Build an Optuna objective for LSTM hyperparameter tuning.

    Tunes hidden_size, num_layers, dropout, and learning_rate.
    Returns validation R² (to be maximised).
    """
    training_cfg = config.get("training", {})
    hyper_cfg = config.get("hyperparameters", {})
    teacher_forcing_ratio = hyper_cfg.get("teacher_forcing_ratio", 0.5)
    gradient_clip_max_norm = training_cfg.get("gradient_clip_max_norm", 5.0)
    gradient_norm_threshold = training_cfg.get("gradient_norm_threshold", 10.0)
    batch_size = hyper_cfg.get("batch_size", 32)
    # Use fewer epochs for tuning trials
    tuning_epochs = min(hyper_cfg.get("epochs", 100), 20)

    def objective(trial: optuna.Trial) -> float:
        hidden_size = trial.suggest_int("hidden_size", 32, 128)
        num_layers = trial.suggest_int("num_layers", 1, 3)
        dropout = trial.suggest_float("dropout", 0.0, 0.5)
        learning_rate = trial.suggest_float("learning_rate", 1e-4, 1e-2, log=True)

        model = ViabilityLSTM(
            input_size=_NUM_FEATURES,
            hidden_size=hidden_size,
            num_layers=num_layers,
            dropout=dropout,
        )
        optimizer = torch.optim.Adam(model.parameters(), lr=learning_rate)
        criterion = nn.MSELoss()

        for _ in range(tuning_epochs):
            _train_epoch(
                model, X_train, y_train, optimizer, criterion,
                teacher_forcing_ratio=teacher_forcing_ratio,
                gradient_clip_max_norm=gradient_clip_max_norm,
                gradient_norm_threshold=gradient_norm_threshold,
                batch_size=batch_size,
            )

        # Evaluate on validation set
        r2 = _evaluate_model(model, X_val, y_val)
        return r2

    return objective


def _evaluate_model(
    model: ViabilityLSTM,
    X_val: torch.Tensor,
    y_val: torch.Tensor,
) -> float:
    """Evaluate model on validation data and return R² score."""
    model.eval()
    with torch.no_grad():
        forecast_len = y_val.size(1)
        lstm_out, (h, c) = model.lstm(X_val)
        predictions: list[torch.Tensor] = []
        current_input = X_val[:, -1:, :]

        for t in range(forecast_len):
            out, (h, c) = model.lstm(current_input, (h, c))
            pred = model.fc(out)
            predictions.append(pred.squeeze(-1))
            next_input = current_input.clone()
            next_input[:, :, _VIABILITY_INDEX] = pred.squeeze(-1)
            current_input = next_input

        pred_seq = torch.cat(predictions, dim=1)

    y_true = y_val.numpy().flatten()
    y_pred = pred_seq.numpy().flatten()
    return float(r2_score(y_true, y_pred))


# ------------------------------------------------------------------
# Main Training Function
# ------------------------------------------------------------------

def train_viability_model(
    training_data: np.ndarray | Any,
    *,
    config_path: Path | None = None,
    experiment_name: str = "bioprocess/viability-trajectory",
    n_trials: int = 50,
    test_fraction: float = 0.2,
    random_state: int = 42,
    register_model: bool = True,
) -> dict[str, Any]:
    """Train a ViabilityTrajectory LSTM model with Optuna hyperparameter tuning.

    End-to-end pipeline:
    1. Fit a StandardScaler on training data and save as artifact (Req 8.1)
    2. Create sliding-window sequences
    3. Run Optuna study for LSTM hyperparameters (Req 8.4)
    4. Train final LSTM with teacher forcing and MSE loss
    5. Apply gradient clipping when norms exceed threshold (Req 9.4)
    6. Log gradient norms to MLflow (Req 9.4)
    7. Compute R² on validation set (Req 8.1)
    8. Save scaler artifact alongside model (Req 8.1)
    9. Register model in MLflow Registry if R² > 0.80 (Req 8.2)

    Args:
        training_data: Array of shape ``(timesteps, 4)`` with columns
            [VCD, glucose, lactate, viability], or a pandas DataFrame
            with those columns.
        config_path: Path to YAML config (defaults to built-in config).
        experiment_name: MLflow experiment name.
        n_trials: Number of Optuna trials.
        test_fraction: Fraction of sequences for validation.
        random_state: Random seed for reproducibility.
        register_model: Whether to register the model if threshold is met.

    Returns:
        Dict with keys: ``r2``, ``best_params``, ``registered`` (bool),
        ``mlflow_run_id``, ``epochs_trained``.
    """
    config = _load_config(config_path)
    hyper_cfg = config.get("hyperparameters", {})
    training_cfg = config.get("training", {})
    input_cfg = config.get("input", {})

    r2_threshold = config.get("registration_threshold", {}).get("r2", 0.80)
    lookback = input_cfg.get("lookback_hours", 24)
    forecast_hours = config.get("forecast", {}).get("max_hours", 48)
    epochs = hyper_cfg.get("epochs", 100)
    batch_size = hyper_cfg.get("batch_size", 32)
    teacher_forcing_ratio = hyper_cfg.get("teacher_forcing_ratio", 0.5)
    gradient_clip_max_norm = training_cfg.get("gradient_clip_max_norm", 5.0)
    gradient_norm_threshold = training_cfg.get("gradient_norm_threshold", 10.0)

    # ------------------------------------------------------------------
    # Step 1: Convert input and fit StandardScaler
    # ------------------------------------------------------------------
    import pandas as pd

    if isinstance(training_data, pd.DataFrame):
        params = input_cfg.get("parameters", ["VCD", "glucose", "lactate", "viability"])
        raw = training_data[params].values.astype(np.float32)
    else:
        raw = np.asarray(training_data, dtype=np.float32)

    scaler = StandardScaler()
    scaled_data = scaler.fit_transform(raw)
    logger.info("StandardScaler fitted on %d timesteps", len(raw))

    # ------------------------------------------------------------------
    # Step 2: Create sliding-window sequences
    # ------------------------------------------------------------------
    X_all, y_all = create_sequences(scaled_data, lookback=lookback, forecast_horizon=forecast_hours)
    logger.info("Created %d sequences (lookback=%d, horizon=%d)", len(X_all), lookback, forecast_hours)

    if len(X_all) == 0:
        raise ValueError(
            f"Insufficient data to create sequences: need at least "
            f"{lookback + forecast_hours} timesteps, got {len(raw)}"
        )

    # Train/validation split
    np.random.seed(random_state)
    n_val = max(1, int(len(X_all) * test_fraction))
    indices = np.random.permutation(len(X_all))
    val_idx = indices[:n_val]
    train_idx = indices[n_val:]

    X_train = torch.tensor(X_all[train_idx], dtype=torch.float32)
    y_train = torch.tensor(y_all[train_idx], dtype=torch.float32)
    X_val = torch.tensor(X_all[val_idx], dtype=torch.float32)
    y_val = torch.tensor(y_all[val_idx], dtype=torch.float32)

    # ------------------------------------------------------------------
    # Step 3: Optuna hyperparameter tuning (Req 8.4)
    # ------------------------------------------------------------------
    objective_fn = _build_optuna_objective(X_train, y_train, X_val, y_val, config)

    study = run_study(
        objective_fn,
        study_name="viability-trajectory-tuning",
        direction="maximize",
        n_trials=n_trials,
        experiment_name=experiment_name,
        parent_run_name="viability-tuning",
    )

    best_params = study.best_params
    logger.info("Best Optuna params: %s (R²=%.4f)", best_params, study.best_value)

    # ------------------------------------------------------------------
    # Step 4-9: Train final model and log to MLflow
    # ------------------------------------------------------------------
    torch.manual_seed(random_state)

    final_model = ViabilityLSTM(
        input_size=_NUM_FEATURES,
        hidden_size=best_params.get("hidden_size", hyper_cfg.get("hidden_size", 64)),
        num_layers=best_params.get("num_layers", hyper_cfg.get("num_layers", 2)),
        dropout=best_params.get("dropout", hyper_cfg.get("dropout", 0.2)),
    )
    lr = best_params.get("learning_rate", hyper_cfg.get("learning_rate", 0.001))
    optimizer = torch.optim.Adam(final_model.parameters(), lr=lr)
    criterion = nn.MSELoss()

    mlflow.set_experiment(experiment_name)

    with mlflow.start_run(run_name="viability-final-model") as run:
        # Log hyperparameters (Req 8.1)
        mlflow.log_params(best_params)
        mlflow.log_param("epochs", epochs)
        mlflow.log_param("batch_size", batch_size)
        mlflow.log_param("teacher_forcing_ratio", teacher_forcing_ratio)
        mlflow.log_param("gradient_clip_max_norm", gradient_clip_max_norm)
        mlflow.log_param("gradient_norm_threshold", gradient_norm_threshold)
        mlflow.log_param("lookback", lookback)
        mlflow.log_param("forecast_hours", forecast_hours)
        mlflow.log_param("n_trials", n_trials)
        mlflow.log_param("training_sequences", len(train_idx))
        mlflow.log_param("validation_sequences", len(val_idx))

        # Training loop
        for epoch in range(epochs):
            epoch_loss, grad_norms = _train_epoch(
                final_model, X_train, y_train, optimizer, criterion,
                teacher_forcing_ratio=teacher_forcing_ratio,
                gradient_clip_max_norm=gradient_clip_max_norm,
                gradient_norm_threshold=gradient_norm_threshold,
                batch_size=batch_size,
            )

            # Log gradient norms to MLflow (Req 9.4)
            mean_grad_norm = float(np.mean(grad_norms)) if grad_norms else 0.0
            max_grad_norm = float(np.max(grad_norms)) if grad_norms else 0.0
            mlflow.log_metric("train_loss", epoch_loss, step=epoch)
            mlflow.log_metric("mean_gradient_norm", mean_grad_norm, step=epoch)
            mlflow.log_metric("max_gradient_norm", max_grad_norm, step=epoch)

            if (epoch + 1) % 10 == 0:
                logger.info(
                    "Epoch %d/%d — loss=%.6f, mean_grad_norm=%.4f, max_grad_norm=%.4f",
                    epoch + 1, epochs, epoch_loss, mean_grad_norm, max_grad_norm,
                )

        # Compute R² on validation set (Req 8.1)
        r2 = _evaluate_model(final_model, X_val, y_val)
        mlflow.log_metric("r2", r2)
        logger.info("Final model R²=%.4f", r2)

        # Save scaler artifact alongside model (Req 8.1)
        _save_scaler_artifact(scaler)

        # Log the PyTorch model to MLflow
        mlflow.pytorch.log_model(
            final_model,
            artifact_path="model",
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
            "best_params": best_params,
            "registered": registered,
            "mlflow_run_id": run.info.run_id,
            "epochs_trained": epochs,
        }


def _save_scaler_artifact(scaler: StandardScaler) -> None:
    """Save the StandardScaler as an MLflow artifact."""
    try:
        import joblib

        with tempfile.TemporaryDirectory() as tmpdir:
            scaler_path = Path(tmpdir) / "scaler.joblib"
            joblib.dump(scaler, str(scaler_path))
            mlflow.log_artifact(str(scaler_path))

            # Also save scaler params as JSON for portability
            scaler_params = {
                "mean": scaler.mean_.tolist(),
                "scale": scaler.scale_.tolist(),
                "var": scaler.var_.tolist(),
                "n_features": int(scaler.n_features_in_),
            }
            params_path = Path(tmpdir) / "scaler_params.json"
            with open(params_path, "w") as f:
                json.dump(scaler_params, f, indent=2)
            mlflow.log_artifact(str(params_path))

        logger.info("Scaler artifact saved to MLflow")
    except Exception:
        logger.warning("Failed to save scaler artifact", exc_info=True)
