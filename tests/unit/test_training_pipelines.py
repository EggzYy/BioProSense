"""Unit tests for training pipelines.

Tests Optuna objective wrapper MLflow logging, model registration
threshold logic, SHA-256 checksum validation, and gradient clipping
during LSTM training.

Requirements: 8.1, 8.2, 8.4, 9.4, 10.7
"""

from __future__ import annotations

import hashlib
from unittest.mock import MagicMock, patch, call

import numpy as np
import pandas as pd
import pytest
import torch
import torch.nn as nn

from src.modules.bioprocess.models.optuna_tuning import (
    mlflow_objective_wrapper,
    run_study,
)
from src.modules.bioprocess.models.train_titer import verify_checksums
from src.modules.bioprocess.models.train_viability import (
    ViabilityLSTM,
    _compute_gradient_norm,
    _train_epoch,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_checksum_df(n_rows: int = 10, corrupt_indices: list[int] | None = None) -> pd.DataFrame:
    """Create a DataFrame with valid SHA-256 checksums, optionally corrupting some."""
    data_cols = ["feature_a", "feature_b", "target"]
    rows = []
    for i in range(n_rows):
        row = {"feature_a": float(i), "feature_b": float(i * 2), "target": float(i * 0.5)}
        row_data = "|".join(str(row[c]) for c in data_cols)
        row["checksum"] = hashlib.sha256(row_data.encode("utf-8")).hexdigest()
        rows.append(row)

    df = pd.DataFrame(rows)

    if corrupt_indices:
        for idx in corrupt_indices:
            df.at[idx, "checksum"] = "0" * 64  # invalid checksum

    return df


# ---------------------------------------------------------------------------
# Test: Optuna objective wrapper logs trials to MLflow (Req 8.4)
# ---------------------------------------------------------------------------

class TestOptunaObjectiveWrapper:
    """Tests for mlflow_objective_wrapper and run_study."""

    @patch("src.modules.bioprocess.models.optuna_tuning.mlflow")
    def test_wrapper_calls_original_objective(self, mock_mlflow):
        """The wrapper should invoke the original objective and return its value."""
        mock_mlflow.start_run.return_value.__enter__ = MagicMock(return_value=MagicMock())
        mock_mlflow.start_run.return_value.__exit__ = MagicMock(return_value=False)

        original = MagicMock(return_value=0.92)
        wrapped = mlflow_objective_wrapper(original, parent_run_id="parent-123")

        trial = MagicMock()
        trial.number = 0
        trial.params = {"lr": 0.01, "depth": 5}

        result = wrapped(trial)

        original.assert_called_once_with(trial)
        assert result == 0.92

    @patch("src.modules.bioprocess.models.optuna_tuning.mlflow")
    def test_wrapper_logs_params_and_metric(self, mock_mlflow):
        """Each trial should log its params and objective_value to MLflow."""
        mock_mlflow.start_run.return_value.__enter__ = MagicMock(return_value=MagicMock())
        mock_mlflow.start_run.return_value.__exit__ = MagicMock(return_value=False)

        original = MagicMock(return_value=0.88)
        wrapped = mlflow_objective_wrapper(original)

        trial = MagicMock()
        trial.number = 3
        trial.params = {"lr": 0.05, "n_estimators": 200}

        wrapped(trial)

        mock_mlflow.log_param.assert_any_call("lr", 0.05)
        mock_mlflow.log_param.assert_any_call("n_estimators", 200)
        mock_mlflow.log_metric.assert_called_with("objective_value", 0.88)

    @patch("src.modules.bioprocess.models.optuna_tuning.mlflow")
    def test_wrapper_handles_pruned_trial(self, mock_mlflow):
        """Pruned trials should be tagged and re-raised."""
        import optuna

        mock_mlflow.start_run.return_value.__enter__ = MagicMock(return_value=MagicMock())
        mock_mlflow.start_run.return_value.__exit__ = MagicMock(return_value=False)

        original = MagicMock(side_effect=optuna.TrialPruned())
        wrapped = mlflow_objective_wrapper(original)

        trial = MagicMock()
        trial.number = 1
        trial.params = {}

        with pytest.raises(optuna.TrialPruned):
            wrapped(trial)

        mock_mlflow.set_tag.assert_any_call("pruned", "True")

    @patch("src.modules.bioprocess.models.optuna_tuning.mlflow")
    @patch("src.modules.bioprocess.models.optuna_tuning.optuna")
    def test_run_study_creates_study_and_logs_best(self, mock_optuna, mock_mlflow):
        """run_study should create a study, optimize, and log best trial."""
        # Set up mock study
        mock_study = MagicMock()
        mock_study.best_trial = MagicMock()
        mock_study.best_trial.value = 0.95
        mock_study.best_trial.number = 7
        mock_study.best_trial.params = {"lr": 0.01}
        mock_study.best_value = 0.95
        mock_optuna.create_study.return_value = mock_study

        mock_run = MagicMock()
        mock_run.info.run_id = "run-abc"
        mock_mlflow.start_run.return_value.__enter__ = MagicMock(return_value=mock_run)
        mock_mlflow.start_run.return_value.__exit__ = MagicMock(return_value=False)

        objective = MagicMock(return_value=0.9)

        result = run_study(
            objective,
            study_name="test-study",
            direction="maximize",
            n_trials=10,
            experiment_name="test-exp",
        )

        mock_optuna.create_study.assert_called_once()
        mock_study.optimize.assert_called_once()
        mock_mlflow.log_metric.assert_any_call("best_objective_value", 0.95)
        mock_mlflow.set_tag.assert_any_call("best_trial_number", "7")
        assert result is mock_study


# ---------------------------------------------------------------------------
# Test: Model registration threshold logic (Req 8.2)
# ---------------------------------------------------------------------------

class TestModelRegistrationThresholds:
    """Tests that models are registered only when metrics exceed thresholds."""

    @patch("src.modules.bioprocess.models.train_titer.run_study")
    @patch("src.modules.bioprocess.models.train_titer.mlflow")
    @patch("src.modules.bioprocess.models.train_titer.xgb")
    @patch("src.modules.bioprocess.models.train_titer.shap")
    @patch("src.modules.bioprocess.models.train_titer._load_config")
    def test_titer_registers_when_r2_above_threshold(
        self, mock_config, mock_shap, mock_xgb, mock_mlflow, mock_run_study
    ):
        """Titer model should be registered when R² > 0.85."""
        mock_config.return_value = {
            "registration_threshold": {"r2": 0.85},
            "hyperparameters": {"objective": "reg:squarederror", "eval_metric": "rmse"},
        }

        # Mock Optuna study
        mock_study = MagicMock()
        mock_study.best_params = {"max_depth": 6, "n_estimators": 200, "learning_rate": 0.05}
        mock_run_study.return_value = mock_study

        # Mock XGBoost model that produces high R²
        mock_model = MagicMock()
        mock_model.predict.return_value = np.array([1.0, 2.0, 3.0, 4.0])
        mock_xgb.XGBRegressor.return_value = mock_model

        # Mock SHAP
        mock_explainer = MagicMock()
        mock_explainer.shap_values.return_value = np.zeros((4, 3))
        mock_shap.TreeExplainer.return_value = mock_explainer

        # Mock MLflow run context
        mock_run = MagicMock()
        mock_run.info.run_id = "run-123"
        mock_mlflow.start_run.return_value.__enter__ = MagicMock(return_value=mock_run)
        mock_mlflow.start_run.return_value.__exit__ = MagicMock(return_value=False)
        mock_mlflow.register_model.return_value = MagicMock(version="1")

        # Create training data with target that matches predictions for high R²
        df = pd.DataFrame({
            "f1": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0],
            "f2": [2.0, 4.0, 6.0, 8.0, 10.0, 12.0, 14.0, 16.0, 18.0, 20.0],
            "f3": [0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 4.5, 5.0],
            "final_titer_g_l": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0],
        })

        from src.modules.bioprocess.models.train_titer import train_titer_model

        with patch("src.modules.bioprocess.models.train_titer.r2_score", return_value=0.90), \
             patch("src.modules.bioprocess.models.train_titer.mean_squared_error", return_value=0.01):
            result = train_titer_model(df, n_trials=1, register_model=True)

        assert result["registered"] is True
        mock_mlflow.register_model.assert_called_once()

    @patch("src.modules.bioprocess.models.train_titer.run_study")
    @patch("src.modules.bioprocess.models.train_titer.mlflow")
    @patch("src.modules.bioprocess.models.train_titer.xgb")
    @patch("src.modules.bioprocess.models.train_titer.shap")
    @patch("src.modules.bioprocess.models.train_titer._load_config")
    def test_titer_does_not_register_when_r2_below_threshold(
        self, mock_config, mock_shap, mock_xgb, mock_mlflow, mock_run_study
    ):
        """Titer model should NOT be registered when R² <= 0.85."""
        mock_config.return_value = {
            "registration_threshold": {"r2": 0.85},
            "hyperparameters": {"objective": "reg:squarederror", "eval_metric": "rmse"},
        }

        mock_study = MagicMock()
        mock_study.best_params = {"max_depth": 6, "n_estimators": 200, "learning_rate": 0.05}
        mock_run_study.return_value = mock_study

        mock_model = MagicMock()
        mock_model.predict.return_value = np.array([1.0, 2.0, 3.0, 4.0])
        mock_xgb.XGBRegressor.return_value = mock_model

        mock_explainer = MagicMock()
        mock_explainer.shap_values.return_value = np.zeros((4, 3))
        mock_shap.TreeExplainer.return_value = mock_explainer

        mock_run = MagicMock()
        mock_run.info.run_id = "run-456"
        mock_mlflow.start_run.return_value.__enter__ = MagicMock(return_value=mock_run)
        mock_mlflow.start_run.return_value.__exit__ = MagicMock(return_value=False)

        df = pd.DataFrame({
            "f1": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0],
            "f2": [2.0, 4.0, 6.0, 8.0, 10.0, 12.0, 14.0, 16.0, 18.0, 20.0],
            "f3": [0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 4.5, 5.0],
            "final_titer_g_l": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0],
        })

        from src.modules.bioprocess.models.train_titer import train_titer_model

        with patch("src.modules.bioprocess.models.train_titer.r2_score", return_value=0.70), \
             patch("src.modules.bioprocess.models.train_titer.mean_squared_error", return_value=1.0):
            result = train_titer_model(df, n_trials=1, register_model=True)

        assert result["registered"] is False
        mock_mlflow.register_model.assert_not_called()

    @patch("src.modules.bioprocess.models.train_impurity._train_single_model")
    @patch("src.modules.bioprocess.models.train_impurity.verify_checksums")
    @patch("src.modules.bioprocess.models.train_impurity.mlflow")
    @patch("src.modules.bioprocess.models.train_impurity._load_config")
    def test_impurity_registers_when_accuracy_above_threshold(
        self, mock_config, mock_mlflow, mock_verify, mock_train_single
    ):
        """Impurity models should be registered when accuracy > 0.90."""
        mock_config.return_value = {
            "registration_threshold": {"accuracy": 0.90},
            "hyperparameters": {"random_state": 42},
        }

        df = pd.DataFrame({
            "f1": range(20),
            "hcp_ppm": [0] * 10 + [1] * 10,
            "aggregates_pct": [0] * 10 + [1] * 10,
            "charge_variants_pct": [0] * 10 + [1] * 10,
        })
        mock_verify.return_value = (df, 0.0)

        # Each single model returns accuracy > 0.90 and registered=True
        mock_train_single.return_value = {
            "accuracy": 0.95,
            "best_params": {},
            "registered": True,
            "mlflow_run_id": "run-imp",
        }

        from src.modules.bioprocess.models.train_impurity import train_impurity_models

        result = train_impurity_models(df, n_trials=1)

        for impurity_type in ["hcp", "aggregates", "charge_variants"]:
            assert result[impurity_type]["registered"] is True
            assert result[impurity_type]["accuracy"] == 0.95

    @patch("src.modules.bioprocess.models.train_impurity._train_single_model")
    @patch("src.modules.bioprocess.models.train_impurity.verify_checksums")
    @patch("src.modules.bioprocess.models.train_impurity.mlflow")
    @patch("src.modules.bioprocess.models.train_impurity._load_config")
    def test_impurity_does_not_register_when_accuracy_below_threshold(
        self, mock_config, mock_mlflow, mock_verify, mock_train_single
    ):
        """Impurity models should NOT be registered when accuracy <= 0.90."""
        mock_config.return_value = {
            "registration_threshold": {"accuracy": 0.90},
            "hyperparameters": {"random_state": 42},
        }

        df = pd.DataFrame({
            "f1": range(20),
            "hcp_ppm": [0] * 10 + [1] * 10,
            "aggregates_pct": [0] * 10 + [1] * 10,
            "charge_variants_pct": [0] * 10 + [1] * 10,
        })
        mock_verify.return_value = (df, 0.0)

        mock_train_single.return_value = {
            "accuracy": 0.85,
            "best_params": {},
            "registered": False,
            "mlflow_run_id": "run-imp-low",
        }

        from src.modules.bioprocess.models.train_impurity import train_impurity_models

        result = train_impurity_models(df, n_trials=1)

        for impurity_type in ["hcp", "aggregates", "charge_variants"]:
            assert result[impurity_type]["registered"] is False

    @patch("src.modules.bioprocess.models.train_viability.run_study")
    @patch("src.modules.bioprocess.models.train_viability.mlflow")
    @patch("src.modules.bioprocess.models.train_viability._load_config")
    @patch("src.modules.bioprocess.models.train_viability._evaluate_model")
    def test_viability_registers_when_r2_above_threshold(
        self, mock_eval, mock_config, mock_mlflow, mock_run_study
    ):
        """Viability model should be registered when R² > 0.80."""
        mock_config.return_value = {
            "registration_threshold": {"r2": 0.80},
            "hyperparameters": {
                "hidden_size": 16, "num_layers": 1, "dropout": 0.0,
                "learning_rate": 0.001, "batch_size": 4, "epochs": 1,
                "teacher_forcing_ratio": 0.0,
            },
            "training": {"gradient_clip_max_norm": 5.0, "gradient_norm_threshold": 10.0},
            "input": {"lookback_hours": 4, "parameters": ["VCD", "glucose", "lactate", "viability"]},
            "forecast": {"max_hours": 2},
        }

        mock_study = MagicMock()
        mock_study.best_params = {"hidden_size": 16, "num_layers": 1, "dropout": 0.0, "learning_rate": 0.001}
        mock_run_study.return_value = mock_study

        mock_eval.return_value = 0.88  # Above threshold

        mock_run = MagicMock()
        mock_run.info.run_id = "run-viab"
        mock_mlflow.start_run.return_value.__enter__ = MagicMock(return_value=mock_run)
        mock_mlflow.start_run.return_value.__exit__ = MagicMock(return_value=False)
        mock_mlflow.register_model.return_value = MagicMock(version="1")

        # Create enough synthetic data for sequences (lookback=4, horizon=2 → need ≥ 6 timesteps)
        data = np.random.default_rng(42).normal(size=(20, 4)).astype(np.float32)

        from src.modules.bioprocess.models.train_viability import train_viability_model

        result = train_viability_model(data, n_trials=1)

        assert result["registered"] is True
        mock_mlflow.register_model.assert_called_once()

    @patch("src.modules.bioprocess.models.train_viability.run_study")
    @patch("src.modules.bioprocess.models.train_viability.mlflow")
    @patch("src.modules.bioprocess.models.train_viability._load_config")
    @patch("src.modules.bioprocess.models.train_viability._evaluate_model")
    def test_viability_does_not_register_when_r2_below_threshold(
        self, mock_eval, mock_config, mock_mlflow, mock_run_study
    ):
        """Viability model should NOT be registered when R² <= 0.80."""
        mock_config.return_value = {
            "registration_threshold": {"r2": 0.80},
            "hyperparameters": {
                "hidden_size": 16, "num_layers": 1, "dropout": 0.0,
                "learning_rate": 0.001, "batch_size": 4, "epochs": 1,
                "teacher_forcing_ratio": 0.0,
            },
            "training": {"gradient_clip_max_norm": 5.0, "gradient_norm_threshold": 10.0},
            "input": {"lookback_hours": 4, "parameters": ["VCD", "glucose", "lactate", "viability"]},
            "forecast": {"max_hours": 2},
        }

        mock_study = MagicMock()
        mock_study.best_params = {"hidden_size": 16, "num_layers": 1, "dropout": 0.0, "learning_rate": 0.001}
        mock_run_study.return_value = mock_study

        mock_eval.return_value = 0.60  # Below threshold

        mock_run = MagicMock()
        mock_run.info.run_id = "run-viab-low"
        mock_mlflow.start_run.return_value.__enter__ = MagicMock(return_value=mock_run)
        mock_mlflow.start_run.return_value.__exit__ = MagicMock(return_value=False)

        data = np.random.default_rng(42).normal(size=(20, 4)).astype(np.float32)

        from src.modules.bioprocess.models.train_viability import train_viability_model

        result = train_viability_model(data, n_trials=1)

        assert result["registered"] is False
        mock_mlflow.register_model.assert_not_called()

    @patch("src.modules.bioprocess.models.train_downstream.run_study")
    @patch("src.modules.bioprocess.models.train_downstream.mlflow")
    @patch("src.modules.bioprocess.models.train_downstream.lgb")
    @patch("src.modules.bioprocess.models.train_downstream.shap")
    @patch("src.modules.bioprocess.models.train_downstream._load_config")
    def test_downstream_registers_when_r2_above_threshold(
        self, mock_config, mock_shap, mock_lgb, mock_mlflow, mock_run_study
    ):
        """Downstream model should be registered when R² > 0.75."""
        mock_config.return_value = {
            "registration_threshold": {"r2": 0.75},
            "hyperparameters": {},
        }

        mock_study = MagicMock()
        mock_study.best_params = {"num_leaves": 31, "max_depth": 8, "learning_rate": 0.05}
        mock_run_study.return_value = mock_study

        mock_model = MagicMock()
        mock_model.predict.return_value = np.array([1.0, 2.0])
        mock_lgb.LGBMRegressor.return_value = mock_model

        mock_explainer = MagicMock()
        mock_explainer.shap_values.return_value = np.zeros((2, 3))
        mock_shap.TreeExplainer.return_value = mock_explainer

        mock_run = MagicMock()
        mock_run.info.run_id = "run-ds"
        mock_mlflow.start_run.return_value.__enter__ = MagicMock(return_value=mock_run)
        mock_mlflow.start_run.return_value.__exit__ = MagicMock(return_value=False)
        mock_mlflow.register_model.return_value = MagicMock(version="1")

        df = pd.DataFrame({
            "f1": range(10), "f2": range(10, 20), "f3": range(20, 30),
            "yield_pct": [80.0] * 10,
        })

        from src.modules.bioprocess.models.train_downstream import train_downstream_model

        with patch("src.modules.bioprocess.models.train_downstream.r2_score", return_value=0.82), \
             patch("src.modules.bioprocess.models.train_downstream.mean_squared_error", return_value=0.5):
            result = train_downstream_model(df, n_trials=1)

        assert result["registered"] is True
        mock_mlflow.register_model.assert_called_once()

    @patch("src.modules.bioprocess.models.train_downstream.run_study")
    @patch("src.modules.bioprocess.models.train_downstream.mlflow")
    @patch("src.modules.bioprocess.models.train_downstream.lgb")
    @patch("src.modules.bioprocess.models.train_downstream.shap")
    @patch("src.modules.bioprocess.models.train_downstream._load_config")
    def test_downstream_does_not_register_when_r2_below_threshold(
        self, mock_config, mock_shap, mock_lgb, mock_mlflow, mock_run_study
    ):
        """Downstream model should NOT be registered when R² <= 0.75."""
        mock_config.return_value = {
            "registration_threshold": {"r2": 0.75},
            "hyperparameters": {},
        }

        mock_study = MagicMock()
        mock_study.best_params = {"num_leaves": 31, "max_depth": 8, "learning_rate": 0.05}
        mock_run_study.return_value = mock_study

        mock_model = MagicMock()
        mock_model.predict.return_value = np.array([1.0, 2.0])
        mock_lgb.LGBMRegressor.return_value = mock_model

        mock_explainer = MagicMock()
        mock_explainer.shap_values.return_value = np.zeros((2, 3))
        mock_shap.TreeExplainer.return_value = mock_explainer

        mock_run = MagicMock()
        mock_run.info.run_id = "run-ds-low"
        mock_mlflow.start_run.return_value.__enter__ = MagicMock(return_value=mock_run)
        mock_mlflow.start_run.return_value.__exit__ = MagicMock(return_value=False)

        df = pd.DataFrame({
            "f1": range(10), "f2": range(10, 20), "f3": range(20, 30),
            "yield_pct": [80.0] * 10,
        })

        from src.modules.bioprocess.models.train_downstream import train_downstream_model

        with patch("src.modules.bioprocess.models.train_downstream.r2_score", return_value=0.50), \
             patch("src.modules.bioprocess.models.train_downstream.mean_squared_error", return_value=5.0):
            result = train_downstream_model(df, n_trials=1)

        assert result["registered"] is False
        mock_mlflow.register_model.assert_not_called()


# ---------------------------------------------------------------------------
# Test: SHA-256 checksum validation (Req 10.7)
# ---------------------------------------------------------------------------

class TestChecksumValidation:
    """Tests for verify_checksums in train_titer.py."""

    def test_passes_when_all_checksums_match(self):
        """All valid checksums should pass with 0% failure rate."""
        df = _make_checksum_df(n_rows=10)
        valid_df, failure_rate = verify_checksums(df)

        assert failure_rate == 0.0
        assert len(valid_df) == 10

    def test_raises_when_failure_rate_exceeds_threshold(self):
        """Should raise ValueError when >1% of checksums fail."""
        # Corrupt 2 out of 10 rows = 20% failure rate
        df = _make_checksum_df(n_rows=10, corrupt_indices=[0, 1])

        with pytest.raises(ValueError, match="SHA-256 checksum validation failed"):
            verify_checksums(df, max_failure_rate=0.01)

    def test_handles_missing_checksum_column(self):
        """Should skip validation gracefully when checksum column is absent."""
        df = pd.DataFrame({"feature_a": [1.0, 2.0], "target": [0.5, 1.0]})

        valid_df, failure_rate = verify_checksums(df)

        assert failure_rate == 0.0
        assert len(valid_df) == 2

    def test_handles_null_checksums(self):
        """Rows with null checksums should be treated as valid (nothing to verify)."""
        df = _make_checksum_df(n_rows=5)
        # Set some checksums to NaN
        df.at[0, "checksum"] = None
        df.at[1, "checksum"] = float("nan")

        valid_df, failure_rate = verify_checksums(df)

        # Only 3 rows have checksums to check, all should pass
        assert failure_rate == 0.0
        assert len(valid_df) == 5

    def test_removes_corrupted_rows_below_threshold(self):
        """Corrupted rows should be removed when failure rate is within threshold."""
        # 100 rows, corrupt 1 = 1% failure rate, threshold is 5%
        df = _make_checksum_df(n_rows=100, corrupt_indices=[50])

        valid_df, failure_rate = verify_checksums(df, max_failure_rate=0.05)

        assert failure_rate == 0.01
        assert len(valid_df) == 99
        assert 50 not in valid_df.index


# ---------------------------------------------------------------------------
# Test: Gradient clipping during LSTM training (Req 9.4)
# ---------------------------------------------------------------------------

class TestGradientClipping:
    """Tests for gradient clipping in the viability LSTM training loop."""

    def test_compute_gradient_norm_returns_correct_l2_norm(self):
        """_compute_gradient_norm should return the L2 norm of all gradients."""
        model = nn.Linear(3, 1)
        # Manually set gradients
        model.weight.grad = torch.tensor([[3.0, 4.0, 0.0]])
        model.bias.grad = torch.tensor([0.0])

        norm = _compute_gradient_norm(model)

        # L2 norm of [3, 4, 0, 0] = 5.0
        assert abs(norm - 5.0) < 1e-5

    def test_compute_gradient_norm_with_no_gradients(self):
        """Should return 0.0 when no gradients are set."""
        model = nn.Linear(2, 1)
        # No backward pass, so no gradients
        norm = _compute_gradient_norm(model)
        assert norm == 0.0

    def test_train_epoch_applies_gradient_clipping(self):
        """Gradient clipping should be applied when norms exceed threshold."""
        model = ViabilityLSTM(input_size=4, hidden_size=8, num_layers=1, dropout=0.0)
        optimizer = torch.optim.Adam(model.parameters(), lr=0.01)
        criterion = nn.MSELoss()

        # Create small synthetic data
        rng = np.random.default_rng(42)
        X = torch.tensor(rng.normal(size=(4, 6, 4)), dtype=torch.float32)
        y = torch.tensor(rng.normal(size=(4, 3)), dtype=torch.float32)

        with patch("src.modules.bioprocess.models.train_viability.nn.utils.clip_grad_norm_") as mock_clip:
            _train_epoch(
                model, X, y, optimizer, criterion,
                teacher_forcing_ratio=0.0,
                gradient_clip_max_norm=5.0,
                gradient_norm_threshold=0.0,  # threshold=0 ensures clipping always fires
                batch_size=4,
            )

            # With threshold=0, clipping should be called for every batch
            assert mock_clip.call_count > 0
            # Verify max_norm=5.0 is used
            for c in mock_clip.call_args_list:
                assert c.kwargs.get("max_norm", c.args[1] if len(c.args) > 1 else None) == 5.0

    def test_train_epoch_skips_clipping_below_threshold(self):
        """Gradient clipping should NOT be applied when norms are below threshold."""
        model = ViabilityLSTM(input_size=4, hidden_size=8, num_layers=1, dropout=0.0)
        optimizer = torch.optim.Adam(model.parameters(), lr=0.001)
        criterion = nn.MSELoss()

        # Small data with small values to keep gradients small
        X = torch.tensor(np.ones((4, 6, 4)) * 0.01, dtype=torch.float32)
        y = torch.tensor(np.ones((4, 3)) * 0.01, dtype=torch.float32)

        with patch("src.modules.bioprocess.models.train_viability.nn.utils.clip_grad_norm_") as mock_clip:
            _train_epoch(
                model, X, y, optimizer, criterion,
                teacher_forcing_ratio=0.0,
                gradient_clip_max_norm=5.0,
                gradient_norm_threshold=1e6,  # Very high threshold — clipping should not fire
                batch_size=4,
            )

            mock_clip.assert_not_called()

    def test_train_epoch_returns_gradient_norms(self):
        """_train_epoch should return a list of per-batch gradient norms."""
        model = ViabilityLSTM(input_size=4, hidden_size=8, num_layers=1, dropout=0.0)
        optimizer = torch.optim.Adam(model.parameters(), lr=0.01)
        criterion = nn.MSELoss()

        X = torch.tensor(np.random.default_rng(0).normal(size=(8, 6, 4)), dtype=torch.float32)
        y = torch.tensor(np.random.default_rng(0).normal(size=(8, 3)), dtype=torch.float32)

        loss, grad_norms = _train_epoch(
            model, X, y, optimizer, criterion,
            teacher_forcing_ratio=0.0,
            gradient_clip_max_norm=5.0,
            gradient_norm_threshold=10.0,
            batch_size=4,
        )

        assert isinstance(grad_norms, list)
        assert len(grad_norms) > 0
        assert all(isinstance(n, float) for n in grad_norms)
        assert all(n >= 0.0 for n in grad_norms)

    def test_viability_lstm_forward_shape(self):
        """ViabilityLSTM forward pass should produce correct output shape."""
        model = ViabilityLSTM(input_size=4, hidden_size=16, num_layers=1, dropout=0.0)
        x = torch.randn(2, 10, 4)
        out = model(x)
        assert out.shape == (2, 10, 1)
