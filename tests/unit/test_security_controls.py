"""Unit tests for security controls: input validation, rate limiting, and security logging.

Requirements: 12.1, 12.2, 12.5
"""

from __future__ import annotations

import math
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pandas as pd
import pytest

from src.modules.bioprocess.models.utils.input_validator import (
    InputValidator,
    OutlierInputError,
    TrainingDistributionStats,
)
from src.modules.bioprocess.models.utils.security_logger import (
    SecurityLogger,
    compute_feature_hash,
)


# ===================================================================
# InputValidator — NaN / inf rejection (Req 12.1)
# ===================================================================


class TestInputValidatorNanInf:
    """Test NaN and infinity rejection."""

    def _make_validator(self) -> InputValidator:
        stats = TrainingDistributionStats(
            means={"f1": 10.0, "f2": 20.0},
            stds={"f1": 2.0, "f2": 3.0},
        )
        return InputValidator(training_stats=stats)

    def test_nan_rejected_in_dict(self):
        v = self._make_validator()
        with pytest.raises(OutlierInputError, match="NaN"):
            v.validate_dict({"f1": float("nan"), "f2": 20.0})

    def test_positive_inf_rejected_in_dict(self):
        v = self._make_validator()
        with pytest.raises(OutlierInputError, match="infinity"):
            v.validate_dict({"f1": float("inf"), "f2": 20.0})

    def test_negative_inf_rejected_in_dict(self):
        v = self._make_validator()
        with pytest.raises(OutlierInputError, match="infinity"):
            v.validate_dict({"f1": float("-inf"), "f2": 20.0})

    def test_nan_rejected_in_dataframe(self):
        v = self._make_validator()
        df = pd.DataFrame([{"f1": float("nan"), "f2": 20.0}])
        with pytest.raises(OutlierInputError, match="NaN"):
            v.validate(df)

    def test_inf_rejected_in_dataframe(self):
        v = self._make_validator()
        df = pd.DataFrame([{"f1": float("inf"), "f2": 20.0}])
        with pytest.raises(OutlierInputError, match="infinity"):
            v.validate(df)

    def test_multiple_violations_reported(self):
        v = self._make_validator()
        with pytest.raises(OutlierInputError) as exc_info:
            v.validate_dict({"f1": float("nan"), "f2": float("inf")})
        assert len(exc_info.value.violations) == 2

    def test_valid_values_accepted(self):
        v = self._make_validator()
        # Should not raise
        v.validate_dict({"f1": 10.0, "f2": 20.0})


# ===================================================================
# InputValidator — Outlier rejection (> 5σ) (Req 12.1)
# ===================================================================


class TestInputValidatorOutlier:
    """Test outlier detection beyond 5 standard deviations."""

    def _make_validator(self) -> InputValidator:
        stats = TrainingDistributionStats(
            means={"f1": 100.0, "f2": 50.0},
            stds={"f1": 10.0, "f2": 5.0},
        )
        return InputValidator(training_stats=stats)

    def test_value_at_exactly_5_sigma_accepted(self):
        v = self._make_validator()
        # mean=100, std=10, 5σ = 50 → value=150 is exactly at boundary
        v.validate_dict({"f1": 150.0, "f2": 50.0})

    def test_value_just_beyond_5_sigma_rejected(self):
        v = self._make_validator()
        # mean=100, std=10, value=150.1 → z=5.01 > 5
        with pytest.raises(OutlierInputError):
            v.validate_dict({"f1": 150.1, "f2": 50.0})

    def test_negative_outlier_rejected(self):
        v = self._make_validator()
        # mean=100, std=10, value=49.9 → z=5.01 > 5
        with pytest.raises(OutlierInputError):
            v.validate_dict({"f1": 49.9, "f2": 50.0})

    def test_within_range_accepted(self):
        v = self._make_validator()
        v.validate_dict({"f1": 110.0, "f2": 55.0})

    def test_zero_std_skips_outlier_check(self):
        """When std=0, outlier check is skipped (avoids division by zero)."""
        stats = TrainingDistributionStats(
            means={"f1": 10.0},
            stds={"f1": 0.0},
        )
        v = InputValidator(training_stats=stats)
        # Any finite value should be accepted
        v.validate_dict({"f1": 999999.0})

    def test_no_training_stats_skips_outlier_check(self):
        """Without training stats, only NaN/inf are checked."""
        v = InputValidator(training_stats=None)
        v.validate_dict({"f1": 999999.0})

    def test_unknown_feature_skips_outlier_check(self):
        """Features not in training stats skip the σ check."""
        stats = TrainingDistributionStats(
            means={"f1": 10.0},
            stds={"f1": 2.0},
        )
        v = InputValidator(training_stats=stats)
        # "f_unknown" has no stats → only NaN/inf check applies
        v.validate_dict({"f1": 10.0, "f_unknown": 999999.0})

    def test_custom_sigma_threshold(self):
        """Custom sigma threshold is respected."""
        stats = TrainingDistributionStats(
            means={"f1": 100.0},
            stds={"f1": 10.0},
        )
        v = InputValidator(training_stats=stats, sigma_threshold=3.0)
        # mean=100, std=10, value=131 → z=3.1 > 3
        with pytest.raises(OutlierInputError):
            v.validate_dict({"f1": 131.0})


# ===================================================================
# Rate limiting (Req 12.2)
# ===================================================================


class TestPredictionRateLimitMiddleware:
    """Test prediction rate limiting middleware."""

    @pytest.mark.asyncio
    async def test_non_prediction_path_not_rate_limited(self):
        from src.modules.bioprocess.models.utils.prediction_rate_limit import (
            PredictionRateLimitMiddleware,
        )

        mock_app = AsyncMock()
        mock_limiter = AsyncMock()
        middleware = PredictionRateLimitMiddleware(
            mock_app, rate_limiter=mock_limiter
        )

        request = MagicMock()
        request.url.path = "/api/v1/batches"
        call_next = AsyncMock(return_value=MagicMock())

        await middleware.dispatch(request, call_next)

        call_next.assert_called_once_with(request)
        mock_limiter.check_rate_limit.assert_not_called()

    @pytest.mark.asyncio
    async def test_prediction_path_is_rate_limited(self):
        from src.modules.bioprocess.models.utils.prediction_rate_limit import (
            PredictionRateLimitMiddleware,
        )

        mock_app = AsyncMock()
        mock_limiter = AsyncMock()
        mock_limiter.check_rate_limit = AsyncMock(return_value=(True, 5, 0))

        middleware = PredictionRateLimitMiddleware(
            mock_app, rate_limiter=mock_limiter
        )

        request = MagicMock()
        request.url.path = "/api/v1/predict/titer"
        request.headers = {"X-User-ID": "analyst-42"}
        request.client.host = "10.0.0.1"

        mock_response = MagicMock()
        mock_response.headers = {}
        call_next = AsyncMock(return_value=mock_response)

        await middleware.dispatch(request, call_next)

        mock_limiter.check_rate_limit.assert_called_once()
        call_args = mock_limiter.check_rate_limit.call_args
        assert call_args.kwargs["max_requests"] == 100
        assert call_args.kwargs["window_seconds"] == 60

    @pytest.mark.asyncio
    async def test_rate_limit_exceeded_returns_429(self):
        from src.modules.bioprocess.models.utils.prediction_rate_limit import (
            PredictionRateLimitMiddleware,
        )

        mock_app = AsyncMock()
        mock_limiter = AsyncMock()
        mock_limiter.check_rate_limit = AsyncMock(return_value=(False, 100, 30))

        middleware = PredictionRateLimitMiddleware(
            mock_app, rate_limiter=mock_limiter
        )

        request = MagicMock()
        request.url.path = "/api/v1/predict/titer"
        request.headers = {"X-User-ID": "analyst-42"}
        request.client.host = "10.0.0.1"

        call_next = AsyncMock()

        response = await middleware.dispatch(request, call_next)

        assert response.status_code == 429
        assert response.headers["Retry-After"] == "30"
        call_next.assert_not_called()

    @pytest.mark.asyncio
    async def test_redis_failure_allows_request(self):
        from src.modules.bioprocess.models.utils.prediction_rate_limit import (
            PredictionRateLimitMiddleware,
        )

        mock_app = AsyncMock()
        mock_limiter = AsyncMock()
        mock_limiter.check_rate_limit = AsyncMock(
            side_effect=ConnectionError("Redis down")
        )

        middleware = PredictionRateLimitMiddleware(
            mock_app, rate_limiter=mock_limiter
        )

        request = MagicMock()
        request.url.path = "/api/v1/predict/titer"
        request.headers = {"X-User-ID": "analyst-42"}
        request.client.host = "10.0.0.1"

        call_next = AsyncMock(return_value=MagicMock())

        await middleware.dispatch(request, call_next)

        # Request should still go through
        call_next.assert_called_once()


# ===================================================================
# Security logging with feature hash (Req 12.5)
# ===================================================================


class TestSecurityLogger:
    """Test security audit log entries with feature hash."""

    @pytest.mark.asyncio
    async def test_log_request_creates_entry(self):
        mock_session = AsyncMock()
        sec_logger = SecurityLogger(mock_session)

        entry = await sec_logger.log_request(
            user_id="analyst-42",
            ip_address="10.0.0.1",
            endpoint="/api/v1/predict/titer",
            features={"pH_mean_day1": 7.2, "DO_mean_day1": 40.0},
            model_name="TiterPredictor",
            batch_id="BIO-2024-001",
        )

        mock_session.add.assert_called_once()
        mock_session.flush.assert_called_once()
        added = mock_session.add.call_args[0][0]
        assert added.user_id == "analyst-42"
        assert added.ip_address == "10.0.0.1"
        assert added.endpoint == "/api/v1/predict/titer"
        assert added.model_name == "TiterPredictor"
        assert added.batch_id == "BIO-2024-001"
        assert len(added.feature_hash) == 64  # SHA-256 hex

    @pytest.mark.asyncio
    async def test_feature_hash_is_deterministic(self):
        features = {"pH_mean_day1": 7.2, "DO_mean_day1": 40.0}
        h1 = compute_feature_hash(features)
        h2 = compute_feature_hash(features)
        assert h1 == h2

    @pytest.mark.asyncio
    async def test_feature_hash_order_independent(self):
        h1 = compute_feature_hash({"a": 1.0, "b": 2.0})
        h2 = compute_feature_hash({"b": 2.0, "a": 1.0})
        assert h1 == h2

    @pytest.mark.asyncio
    async def test_different_features_different_hash(self):
        h1 = compute_feature_hash({"a": 1.0})
        h2 = compute_feature_hash({"a": 2.0})
        assert h1 != h2

    @pytest.mark.asyncio
    async def test_log_entry_has_timestamp(self):
        mock_session = AsyncMock()
        sec_logger = SecurityLogger(mock_session)

        await sec_logger.log_request(
            user_id="user1",
            ip_address="127.0.0.1",
            endpoint="/api/v1/predict/titer",
            features={"f1": 1.0},
        )

        added = mock_session.add.call_args[0][0]
        assert added.timestamp is not None
        assert added.timestamp.tzinfo is not None  # UTC-aware

    @pytest.mark.asyncio
    async def test_check_replay_queries_by_hash_and_window(self):
        mock_session = AsyncMock()
        mock_result = MagicMock()
        mock_result.scalar_one.return_value = 1
        mock_session.execute = AsyncMock(return_value=mock_result)

        sec_logger = SecurityLogger(mock_session)
        is_replay = await sec_logger.check_replay(
            feature_hash="abc123" * 10 + "abcd",
            window_seconds=60,
        )

        assert is_replay is True
        mock_session.execute.assert_called_once()

    @pytest.mark.asyncio
    async def test_check_replay_returns_false_when_no_match(self):
        mock_session = AsyncMock()
        mock_result = MagicMock()
        mock_result.scalar_one.return_value = 0
        mock_session.execute = AsyncMock(return_value=mock_result)

        sec_logger = SecurityLogger(mock_session)
        is_replay = await sec_logger.check_replay(
            feature_hash="unique_hash_" + "0" * 52,
            window_seconds=60,
        )

        assert is_replay is False
