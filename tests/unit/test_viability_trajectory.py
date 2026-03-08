"""Unit tests for ViabilityTrajectoryModel.

Tests LSTM forward pass, normalization round-trip, alert triggering,
no-alert scenarios, and InsufficientDataError handling.

Requirements: 4.1, 4.2, 4.4, 4.5, 4.7
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import numpy as np
import pytest
import torch

from src.modules.bioprocess.models.viability_trajectory import (
    ViabilityTrajectoryModel,
    _ALERT_THRESHOLD,
    _INPUT_PARAMETERS,
    _LOOKBACK_HOURS,
    _NUM_FEATURES,
    _VIABILITY_INDEX,
)
from src.schemas.predictive_models import InsufficientDataError


# ---------------------------------------------------------------------------
# Mock helpers
# ---------------------------------------------------------------------------

class MockLSTM(torch.nn.Module):
    """Mock LSTM that echoes the last input timestep as prediction."""

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return x[:, -1:, :]


class ControlledLSTM(torch.nn.Module):
    """LSTM mock that produces controlled viability values per call."""

    def __init__(self, viability_values: list[float]) -> None:
        super().__init__()
        self._values = viability_values
        self._idx = 0

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        output = x[:, -1:, :].clone()
        if self._idx < len(self._values):
            output[0, 0, _VIABILITY_INDEX] = self._values[self._idx]
            self._idx += 1
        return output


class MockScaler:
    """Identity scaler — transform and inverse_transform are no-ops."""

    def transform(self, data: np.ndarray) -> np.ndarray:
        return data

    def inverse_transform(self, data: np.ndarray) -> np.ndarray:
        return data


class RealishScaler:
    """Scaler that applies a linear shift so round-trip can be verified."""

    def __init__(self, offset: float = 10.0, scale: float = 2.0):
        self._offset = offset
        self._scale = scale

    def transform(self, data: np.ndarray) -> np.ndarray:
        return (data - self._offset) / self._scale

    def inverse_transform(self, data: np.ndarray) -> np.ndarray:
        return data * self._scale + self._offset


def _make_batch(batch_id: str = "ABC-1234-001") -> SimpleNamespace:
    return SimpleNamespace(
        batch_id=batch_id,
        start_date=datetime(2024, 1, 1, tzinfo=timezone.utc),
    )


def _build_mock_session(
    batch: SimpleNamespace,
    insufficient_param: str | None = None,
) -> AsyncMock:
    """Build an AsyncMock session.

    If *insufficient_param* is set, that parameter returns fewer than 24
    rows to trigger InsufficientDataError.
    """
    session = AsyncMock()

    # First execute call: batch query
    batch_result = MagicMock()
    batch_result.scalars.return_value.first.return_value = batch

    current_time = batch.start_date + timedelta(days=7)
    lookback_time = current_time - timedelta(hours=_LOOKBACK_HOURS)

    param_results = []
    for param in _INPUT_PARAMETERS:
        num_rows = 5 if param == insufficient_param else 25
        rows = []
        for h in range(num_rows):
            t = lookback_time + timedelta(hours=h)
            val = 85.0 + 2.0 * np.sin(h * 0.3)
            rows.append((t, val))
        r = MagicMock()
        r.all.return_value = rows
        param_results.append(r)

    session.execute = AsyncMock(side_effect=[batch_result] + param_results)
    return session


def _build_model(
    session: AsyncMock | None = None,
    lstm: torch.nn.Module | None = None,
    scaler: object | None = None,
) -> ViabilityTrajectoryModel:
    """Create a ViabilityTrajectoryModel with mocked internals."""
    batch = _make_batch()
    if session is None:
        session = _build_mock_session(batch)

    model = ViabilityTrajectoryModel.__new__(ViabilityTrajectoryModel)
    model._model_uri = "models:/ViabilityTrajectory/Production"
    model._db = session
    model._model = lstm or MockLSTM()
    if hasattr(model._model, "eval"):
        model._model.eval()
    model._scaler = scaler or MockScaler()
    model._model_version = "1.0.0"
    return model


# ---------------------------------------------------------------------------
# Test: LSTM forward pass with synthetic sequences (Req 4.1, 4.2)
# ---------------------------------------------------------------------------

class TestLSTMForwardPass:
    """Verify forecast returns expected structure with synthetic sequences."""

    @pytest.mark.asyncio
    async def test_forecast_returns_expected_keys(self):
        model = _build_model()
        result = await model.forecast("ABC-1234-001", current_day=7, forecast_hours=12)

        assert "forecast" in result
        assert "alert_triggered" in result
        assert "alert_time" in result
        assert "model_version" in result
        assert "forecast_horizon_hours" in result

    @pytest.mark.asyncio
    async def test_forecast_length_matches_requested_hours(self):
        model = _build_model()
        for hours in (1, 12, 24, 48):
            model = _build_model()  # fresh session side_effect each time
            result = await model.forecast("ABC-1234-001", current_day=7, forecast_hours=hours)
            assert len(result["forecast"]) == hours

    @pytest.mark.asyncio
    async def test_each_entry_has_required_keys(self):
        model = _build_model()
        result = await model.forecast("ABC-1234-001", current_day=7, forecast_hours=6)

        for entry in result["forecast"]:
            assert "hour" in entry
            assert "timestamp" in entry
            assert "viability_pct" in entry

    @pytest.mark.asyncio
    async def test_hour_numbers_are_sequential(self):
        model = _build_model()
        result = await model.forecast("ABC-1234-001", current_day=7, forecast_hours=10)

        hours = [e["hour"] for e in result["forecast"]]
        assert hours == list(range(1, 11))

    @pytest.mark.asyncio
    async def test_model_version_returned(self):
        model = _build_model()
        result = await model.forecast("ABC-1234-001", current_day=7, forecast_hours=6)
        assert result["model_version"] == "1.0.0"


# ---------------------------------------------------------------------------
# Test: Normalization / Denormalization round-trip (Req 4.6)
# ---------------------------------------------------------------------------

class TestNormalizationDenormalization:
    """Verify normalize then denormalize returns original data."""

    def test_round_trip_with_real_scaler(self):
        scaler = RealishScaler(offset=10.0, scale=2.0)
        model = _build_model(scaler=scaler)

        original = np.array([
            [85.0, 5.0, 1.2, 90.0],
            [84.0, 5.1, 1.3, 89.0],
            [83.0, 5.2, 1.4, 88.0],
        ])

        normalised = model._normalise(original)
        recovered = model._denormalise(normalised)

        np.testing.assert_allclose(recovered, original, atol=1e-10)

    def test_fallback_normalisation_without_scaler(self):
        """When no scaler is set, fallback min-max normalisation is used."""
        model = _build_model(scaler=None)
        model._scaler = None  # force no scaler

        data = np.array([
            [10.0, 20.0, 30.0, 40.0],
            [20.0, 40.0, 60.0, 80.0],
        ])

        normalised = model._normalise(data)

        # Min-max: min row should be all 0, max row should be all 1
        np.testing.assert_allclose(normalised[0], [0.0, 0.0, 0.0, 0.0])
        np.testing.assert_allclose(normalised[1], [1.0, 1.0, 1.0, 1.0])

    def test_fallback_denormalisation_returns_identity(self):
        """When no scaler is set, denormalise returns data unchanged."""
        model = _build_model(scaler=None)
        model._scaler = None

        data = np.array([[0.5, 0.6, 0.7, 0.8]])
        result = model._denormalise(data)

        np.testing.assert_array_equal(result, data)


# ---------------------------------------------------------------------------
# Test: Alert triggering with declining viability (Req 4.4, 4.5)
# ---------------------------------------------------------------------------

class TestAlertTriggering:
    """Verify alert_triggered=True when viability drops below 80%."""

    @pytest.mark.asyncio
    async def test_alert_triggered_on_decline(self):
        # Viability starts above 80 then drops below
        values = [90.0, 85.0, 78.0, 70.0, 65.0, 60.0]
        lstm = ControlledLSTM(values)
        model = _build_model(lstm=lstm)

        result = await model.forecast("ABC-1234-001", current_day=7, forecast_hours=6)

        assert result["alert_triggered"] is True

    @pytest.mark.asyncio
    async def test_alert_time_is_first_drop(self):
        # First drop below 80 is at index 2 (hour 3)
        values = [90.0, 85.0, 78.0, 70.0, 65.0, 60.0]
        lstm = ControlledLSTM(values)
        model = _build_model(lstm=lstm)

        result = await model.forecast("ABC-1234-001", current_day=7, forecast_hours=6)

        # alert_time should match the timestamp of the 3rd entry (index 2)
        expected_time = result["forecast"][2]["timestamp"]
        assert result["alert_time"] == expected_time

    @pytest.mark.asyncio
    async def test_alert_on_immediate_drop(self):
        """Alert at the very first forecast hour."""
        values = [75.0, 70.0, 65.0]
        lstm = ControlledLSTM(values)
        model = _build_model(lstm=lstm)

        result = await model.forecast("ABC-1234-001", current_day=7, forecast_hours=3)

        assert result["alert_triggered"] is True
        assert result["alert_time"] == result["forecast"][0]["timestamp"]


# ---------------------------------------------------------------------------
# Test: No alert with stable viability (Req 4.4, 4.5)
# ---------------------------------------------------------------------------

class TestNoAlert:
    """Verify alert_triggered=False when all viability >= 80%."""

    @pytest.mark.asyncio
    async def test_no_alert_all_above_threshold(self):
        values = [95.0, 92.0, 90.0, 88.0, 85.0, 82.0]
        lstm = ControlledLSTM(values)
        model = _build_model(lstm=lstm)

        result = await model.forecast("ABC-1234-001", current_day=7, forecast_hours=6)

        assert result["alert_triggered"] is False
        assert result["alert_time"] is None

    @pytest.mark.asyncio
    async def test_no_alert_exactly_at_threshold(self):
        """Viability exactly at 80% should NOT trigger alert (< 80 required)."""
        values = [80.0, 80.0, 80.0]
        lstm = ControlledLSTM(values)
        model = _build_model(lstm=lstm)

        result = await model.forecast("ABC-1234-001", current_day=7, forecast_hours=3)

        assert result["alert_triggered"] is False
        assert result["alert_time"] is None


# ---------------------------------------------------------------------------
# Test: InsufficientDataError with < 24h of data (Req 4.7)
# ---------------------------------------------------------------------------

class TestInsufficientData:
    """Verify InsufficientDataError raised when < 24 data points."""

    @pytest.mark.asyncio
    async def test_raises_for_insufficient_viability_data(self):
        batch = _make_batch()
        session = _build_mock_session(batch, insufficient_param="viability")
        model = _build_model(session=session)

        with pytest.raises(InsufficientDataError) as exc_info:
            await model.forecast("ABC-1234-001", current_day=7, forecast_hours=12)

        assert "viability" in str(exc_info.value)
        assert exc_info.value.parameter == "viability"
        assert exc_info.value.available == 5
        assert exc_info.value.required == _LOOKBACK_HOURS

    @pytest.mark.asyncio
    async def test_raises_for_insufficient_vcd_data(self):
        batch = _make_batch()
        session = _build_mock_session(batch, insufficient_param="VCD")
        model = _build_model(session=session)

        with pytest.raises(InsufficientDataError) as exc_info:
            await model.forecast("ABC-1234-001", current_day=7, forecast_hours=12)

        assert exc_info.value.parameter == "VCD"

    @pytest.mark.asyncio
    async def test_error_message_contains_counts(self):
        batch = _make_batch()
        session = _build_mock_session(batch, insufficient_param="glucose")
        model = _build_model(session=session)

        with pytest.raises(InsufficientDataError, match=r"requires 24.*only 5"):
            await model.forecast("ABC-1234-001", current_day=7, forecast_hours=12)
