"""Unit tests for predictive model schemas.

Tests validation rules for FeatureVector, PredictionResult, ConfidenceInterval,
and InsufficientDataError.

Requirements: 7.1, 7.2, 7.3, 7.4, 7.5
"""

import math
from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from src.schemas.predictive_models import (
    ConfidenceInterval,
    FeatureVector,
    InsufficientDataError,
    PredictionResult,
)

NOW = datetime.now(timezone.utc)


# ---------------------------------------------------------------------------
# FeatureVector — batch_id validation (Req 7.1)
# ---------------------------------------------------------------------------

class TestFeatureVectorBatchId:
    """batch_id must match [A-Z]{3}-\\d{4}-\\d{3}."""

    @pytest.mark.parametrize("batch_id", ["ABC-1234-001", "XYZ-9999-999", "MON-0001-100"])
    def test_valid_batch_ids(self, batch_id: str):
        fv = FeatureVector(
            batch_id=batch_id,
            prediction_day=7,
            features={"pH_mean_day1": 7.0},
            feature_names=["pH_mean_day1"],
            timestamp=NOW,
        )
        assert fv.batch_id == batch_id

    @pytest.mark.parametrize(
        "batch_id",
        [
            "abc-1234-001",   # lowercase
            "AB-1234-001",    # only 2 letters
            "ABCD-1234-001",  # 4 letters
            "ABC-123-001",    # 3-digit year
            "ABC-12345-001",  # 5-digit year
            "ABC-1234-01",    # 2-digit seq
            "ABC-1234-0001",  # 4-digit seq
            "",               # empty
            "INVALID",        # no dashes
        ],
    )
    def test_invalid_batch_ids(self, batch_id: str):
        with pytest.raises(ValidationError, match="batch_id"):
            FeatureVector(
                batch_id=batch_id,
                prediction_day=7,
                features={"pH_mean_day1": 7.0},
                feature_names=["pH_mean_day1"],
                timestamp=NOW,
            )


# ---------------------------------------------------------------------------
# FeatureVector — prediction_day (up_to_day) range validation (Req 7.2)
# ---------------------------------------------------------------------------

class TestFeatureVectorPredictionDay:
    """prediction_day must be in [1, 14]."""

    @pytest.mark.parametrize("day", [1, 7, 14])
    def test_valid_days(self, day: int):
        fv = FeatureVector(
            batch_id="ABC-1234-001",
            prediction_day=day,
            features={"pH_mean_day1": 7.0},
            feature_names=["pH_mean_day1"],
            timestamp=NOW,
        )
        assert fv.prediction_day == day

    @pytest.mark.parametrize("day", [0, -1, 15, 100])
    def test_invalid_days(self, day: int):
        with pytest.raises(ValidationError):
            FeatureVector(
                batch_id="ABC-1234-001",
                prediction_day=day,
                features={"pH_mean_day1": 7.0},
                feature_names=["pH_mean_day1"],
                timestamp=NOW,
            )


# ---------------------------------------------------------------------------
# FeatureVector — finiteness validation (Req 7.3)
# ---------------------------------------------------------------------------

class TestFeatureVectorFiniteness:
    """All feature values must be finite (no NaN, inf, -inf)."""

    def test_finite_values_accepted(self):
        fv = FeatureVector(
            batch_id="ABC-1234-001",
            prediction_day=7,
            features={"a": 1.0, "b": -3.14, "c": 0.0},
            feature_names=["a", "b", "c"],
            timestamp=NOW,
        )
        assert len(fv.features) == 3

    @pytest.mark.parametrize("bad_value", [float("nan"), float("inf"), float("-inf")])
    def test_non_finite_values_rejected(self, bad_value: float):
        with pytest.raises(ValidationError, match="non-finite"):
            FeatureVector(
                batch_id="ABC-1234-001",
                prediction_day=7,
                features={"good": 1.0, "bad": bad_value},
                feature_names=["good", "bad"],
                timestamp=NOW,
            )


# ---------------------------------------------------------------------------
# ConfidenceInterval — lower < upper (Req 7.5)
# ---------------------------------------------------------------------------

class TestConfidenceInterval:
    """lower must be strictly less than upper."""

    def test_valid_interval(self):
        ci = ConfidenceInterval(lower=1.0, upper=5.0)
        assert ci.lower < ci.upper

    def test_equal_bounds_rejected(self):
        with pytest.raises(ValidationError, match="strictly less"):
            ConfidenceInterval(lower=3.0, upper=3.0)

    def test_inverted_bounds_rejected(self):
        with pytest.raises(ValidationError, match="strictly less"):
            ConfidenceInterval(lower=5.0, upper=1.0)


# ---------------------------------------------------------------------------
# PredictionResult — model_version semver (Req 7.4)
# ---------------------------------------------------------------------------

class TestPredictionResultVersion:
    """model_version must follow semantic versioning MAJOR.MINOR.PATCH."""

    @pytest.mark.parametrize("version", ["1.0.0", "0.1.0", "12.34.56"])
    def test_valid_semver(self, version: str):
        pr = PredictionResult(
            model_name="TiterPredictor",
            model_version=version,
            batch_id="ABC-1234-001",
            prediction_day=7,
            prediction=3.5,
            timestamp=NOW,
        )
        assert pr.model_version == version

    @pytest.mark.parametrize(
        "version",
        [
            "1.0",        # missing patch
            "1",           # only major
            "v1.0.0",     # prefix
            "1.0.0-beta", # pre-release tag
            "1.0.0.0",    # extra segment
            "",            # empty
            "abc",         # non-numeric
        ],
    )
    def test_invalid_semver(self, version: str):
        with pytest.raises(ValidationError, match="model_version"):
            PredictionResult(
                model_name="TiterPredictor",
                model_version=version,
                batch_id="ABC-1234-001",
                prediction_day=7,
                prediction=3.5,
                timestamp=NOW,
            )


# ---------------------------------------------------------------------------
# PredictionResult — confidence_interval integration
# ---------------------------------------------------------------------------

class TestPredictionResultConfidenceInterval:
    """PredictionResult should accept valid CI and reject invalid CI."""

    def test_with_valid_ci(self):
        pr = PredictionResult(
            model_name="TiterPredictor",
            model_version="1.0.0",
            batch_id="ABC-1234-001",
            prediction_day=7,
            prediction=3.5,
            confidence_interval=ConfidenceInterval(lower=2.0, upper=5.0),
            timestamp=NOW,
        )
        assert pr.confidence_interval is not None
        assert pr.confidence_interval.lower < pr.confidence_interval.upper

    def test_without_ci(self):
        pr = PredictionResult(
            model_name="TiterPredictor",
            model_version="1.0.0",
            batch_id="ABC-1234-001",
            prediction_day=7,
            prediction=3.5,
            timestamp=NOW,
        )
        assert pr.confidence_interval is None

    def test_with_invalid_ci_rejected(self):
        with pytest.raises(ValidationError):
            PredictionResult(
                model_name="TiterPredictor",
                model_version="1.0.0",
                batch_id="ABC-1234-001",
                prediction_day=7,
                prediction=3.5,
                confidence_interval=ConfidenceInterval(lower=5.0, upper=2.0),
                timestamp=NOW,
            )


# ---------------------------------------------------------------------------
# InsufficientDataError
# ---------------------------------------------------------------------------

class TestInsufficientDataError:
    def test_attributes(self):
        err = InsufficientDataError(parameter="pH", required=10, available=3)
        assert err.parameter == "pH"
        assert err.required == 10
        assert err.available == 3
        assert "pH" in str(err)
        assert "10" in str(err)
        assert "3" in str(err)
