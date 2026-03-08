"""Property 8: Viability Forecast Structure and Bounds.

For any valid forecast_hours in [1, 48], forecast list length equals
forecast_hours and all viability_pct in [0.0, 100.0].

**Validates: Requirements 4.2, 4.3**
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import numpy as np
import pytest
import torch
from hypothesis import given, settings, HealthCheck
from hypothesis import strategies as st

from src.modules.bioprocess.models.viability_trajectory import (
    ViabilityTrajectoryModel,
    _INPUT_PARAMETERS,
    _LOOKBACK_HOURS,
    _NUM_FEATURES,
)

# Strategy: forecast_hours in [1, 48] per Req 4.1
forecast_hours_st = st.integers(min_value=1, max_value=48)


class MockLSTM(torch.nn.Module):
    """Mock LSTM that echoes the last input timestep as prediction."""

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        # x shape: (batch, seq_len, num_features)
        # Return last timestep as next prediction: (batch, 1, num_features)
        return x[:, -1:, :]


class MockScaler:
    """Identity scaler — transform and inverse_transform are no-ops."""

    def transform(self, data: np.ndarray) -> np.ndarray:
        return data

    def inverse_transform(self, data: np.ndarray) -> np.ndarray:
        return data


def _make_batch(batch_id: str = "ABC-1234-001") -> SimpleNamespace:
    return SimpleNamespace(
        batch_id=batch_id,
        start_date=datetime(2024, 1, 1, tzinfo=timezone.utc),
    )


def _build_mock_session(batch: SimpleNamespace) -> AsyncMock:
    """Build an AsyncMock session that returns the batch and 24+ rows per parameter."""
    session = AsyncMock()

    # First execute call: batch query
    batch_result = MagicMock()
    batch_result.scalars.return_value.first.return_value = batch

    # Subsequent calls: one per parameter, each returning >= 24 rows
    current_time = batch.start_date + timedelta(days=7)
    lookback_time = current_time - timedelta(hours=_LOOKBACK_HOURS)

    param_results = []
    for _param in _INPUT_PARAMETERS:
        rows = []
        for h in range(_LOOKBACK_HOURS + 1):
            t = lookback_time + timedelta(hours=h)
            # Viability-like values in a reasonable range (70-95)
            val = 85.0 + 2.0 * np.sin(h * 0.3)
            rows.append((t, val))
        r = MagicMock()
        r.all.return_value = rows
        param_results.append(r)

    session.execute = AsyncMock(
        side_effect=[batch_result] + param_results,
    )
    return session


def _build_model(forecast_hours: int = 48) -> ViabilityTrajectoryModel:
    """Create a ViabilityTrajectoryModel with mocked internals (no MLflow)."""
    batch = _make_batch()
    session = _build_mock_session(batch)

    model = ViabilityTrajectoryModel.__new__(ViabilityTrajectoryModel)
    model._model_uri = "models:/ViabilityTrajectory/Production"
    model._db = session
    # Pre-set model internals to skip MLflow loading
    model._model = MockLSTM()
    model._model.eval()
    model._scaler = MockScaler()
    model._model_version = "1.0.0"

    return model


@pytest.mark.asyncio
@settings(max_examples=50, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(forecast_hours=forecast_hours_st)
async def test_forecast_length_equals_forecast_hours(forecast_hours: int):
    """Forecast list length must equal the requested forecast_hours.

    **Validates: Requirements 4.2**
    """
    model = _build_model()

    result = await model.forecast(
        batch_id="ABC-1234-001",
        current_day=7,
        forecast_hours=forecast_hours,
    )

    assert len(result["forecast"]) == forecast_hours, (
        f"Expected forecast length {forecast_hours}, "
        f"got {len(result['forecast'])}"
    )


@pytest.mark.asyncio
@settings(max_examples=50, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(forecast_hours=forecast_hours_st)
async def test_all_viability_pct_in_valid_range(forecast_hours: int):
    """Every viability_pct in the forecast must be in [0.0, 100.0].

    **Validates: Requirements 4.3**
    """
    model = _build_model()

    result = await model.forecast(
        batch_id="ABC-1234-001",
        current_day=7,
        forecast_hours=forecast_hours,
    )

    for entry in result["forecast"]:
        v = entry["viability_pct"]
        assert 0.0 <= v <= 100.0, (
            f"viability_pct {v} at hour {entry['hour']} is outside "
            f"[0.0, 100.0] for forecast_hours={forecast_hours}"
        )
