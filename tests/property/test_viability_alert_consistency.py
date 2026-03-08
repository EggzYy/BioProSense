"""Property 9: Viability Alert Consistency.

alert_triggered is True iff at least one viability_pct < 80.0, and
alert_time equals the timestamp of the first such prediction.

**Validates: Requirements 4.4, 4.5**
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
    _ALERT_THRESHOLD,
    _INPUT_PARAMETERS,
    _LOOKBACK_HOURS,
    _NUM_FEATURES,
    _VIABILITY_INDEX,
)

# ---------------------------------------------------------------------------
# Strategies
# ---------------------------------------------------------------------------

# List of viability values in [0, 100] — length determines forecast_hours
viability_values_st = st.lists(
    st.floats(min_value=0.0, max_value=100.0, allow_nan=False, allow_infinity=False),
    min_size=1,
    max_size=48,
)


# ---------------------------------------------------------------------------
# Controlled LSTM mock
# ---------------------------------------------------------------------------

class ControlledLSTM(torch.nn.Module):
    """LSTM mock that produces controlled viability values.

    Each forward call returns a tensor whose viability index (3) is set
    to the next value from the provided list.  Other feature indices are
    copied from the last input timestep so they stay in a reasonable
    range.
    """

    def __init__(self, viability_values: list[float]) -> None:
        super().__init__()
        self._values = viability_values
        self._call_idx = 0

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        # x shape: (batch, seq_len, num_features)
        output = x[:, -1:, :].clone()
        if self._call_idx < len(self._values):
            output[0, 0, _VIABILITY_INDEX] = self._values[self._call_idx]
            self._call_idx += 1
        return output


# ---------------------------------------------------------------------------
# Helpers (same pattern as test_viability_forecast_bounds.py)
# ---------------------------------------------------------------------------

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
    """Build an AsyncMock session returning the batch and 24+ rows per param."""
    session = AsyncMock()

    batch_result = MagicMock()
    batch_result.scalars.return_value.first.return_value = batch

    current_time = batch.start_date + timedelta(days=7)
    lookback_time = current_time - timedelta(hours=_LOOKBACK_HOURS)

    param_results = []
    for _param in _INPUT_PARAMETERS:
        rows = []
        for h in range(_LOOKBACK_HOURS + 1):
            t = lookback_time + timedelta(hours=h)
            val = 85.0 + 2.0 * np.sin(h * 0.3)
            rows.append((t, val))
        r = MagicMock()
        r.all.return_value = rows
        param_results.append(r)

    session.execute = AsyncMock(side_effect=[batch_result] + param_results)
    return session


def _build_model(viability_values: list[float]) -> ViabilityTrajectoryModel:
    """Create a ViabilityTrajectoryModel with a ControlledLSTM."""
    batch = _make_batch()
    session = _build_mock_session(batch)

    model = ViabilityTrajectoryModel.__new__(ViabilityTrajectoryModel)
    model._model_uri = "models:/ViabilityTrajectory/Production"
    model._db = session
    model._model = ControlledLSTM(viability_values)
    model._model.eval()
    model._scaler = MockScaler()
    model._model_version = "1.0.0"
    return model


# ---------------------------------------------------------------------------
# Property test
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
@settings(
    max_examples=50,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
@given(viability_values=viability_values_st)
async def test_alert_triggered_iff_any_viability_below_threshold(
    viability_values: list[float],
) -> None:
    """alert_triggered is True iff at least one viability_pct < 80.0.

    **Validates: Requirements 4.4, 4.5**
    """
    forecast_hours = len(viability_values)
    model = _build_model(viability_values)

    result = await model.forecast(
        batch_id="ABC-1234-001",
        current_day=7,
        forecast_hours=forecast_hours,
    )

    forecast = result["forecast"]
    alert_triggered = result["alert_triggered"]
    alert_time = result["alert_time"]

    # Values are clipped to [0, 100] by the model, so apply same clipping
    clipped = [max(0.0, min(100.0, v)) for v in viability_values]

    any_below = any(v < _ALERT_THRESHOLD for v in clipped)

    # Property: alert_triggered == True iff any viability_pct < 80.0
    assert alert_triggered == any_below, (
        f"alert_triggered={alert_triggered} but expected {any_below} "
        f"for clipped viability values {clipped}"
    )

    if any_below:
        # alert_time must equal the timestamp of the FIRST entry below threshold
        first_idx = next(i for i, v in enumerate(clipped) if v < _ALERT_THRESHOLD)
        expected_alert_time = forecast[first_idx]["timestamp"]
        assert alert_time == expected_alert_time, (
            f"alert_time={alert_time} but expected {expected_alert_time} "
            f"(first below-threshold entry at index {first_idx})"
        )
    else:
        # No alert: alert_time must be None
        assert alert_time is None, (
            f"alert_time should be None when no viability < 80.0, "
            f"got {alert_time}"
        )
