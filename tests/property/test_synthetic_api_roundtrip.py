"""Property test CP-5: Round-Trip Property for API Serialization.

Validates Requirements 22.2, 22.3:
- A BatchGenerationRequest serialized to JSON and deserialized back
  produces an identical model.
- A BatchGenerationResponse round-trips through JSON without data loss.
- The API response envelope preserves all fields from the generation result.

Uses Hypothesis to generate arbitrary valid request/response payloads and
verify lossless serialization.
"""

from __future__ import annotations

import json

import pytest
from hypothesis import given, settings, strategies as st

from src.schemas.synthetic import (
    BatchGenerationRequest,
    BatchGenerationResponse,
    ScenarioInfo,
    StreamStatusResponse,
)

# ---------------------------------------------------------------------------
# Strategies
# ---------------------------------------------------------------------------

VALID_SCENARIOS = ["normal", "spc_violation", "equipment_failure", "contamination", "optimization", "golden"]
VALID_QUALITY_OUTCOMES = [None, "high", "normal", "low"]

batch_generation_request_st = st.builds(
    BatchGenerationRequest,
    product=st.text(min_size=1, max_size=50, alphabet=st.characters(whitelist_categories=("L", "N", "Pd"))),
    facility=st.text(min_size=1, max_size=30, alphabet=st.characters(whitelist_categories=("L", "N", "Pd"))),
    scale_liters=st.floats(min_value=0.1, max_value=20000.0, allow_nan=False, allow_infinity=False),
    duration_days=st.integers(min_value=1, max_value=30),
    sampling_frequency_hz=st.floats(min_value=0.0000116, max_value=0.0167, allow_nan=False, allow_infinity=False),
    scenario=st.sampled_from(VALID_SCENARIOS),
    seed=st.one_of(st.none(), st.integers(min_value=0, max_value=2**31 - 1)),
    quality_outcome=st.sampled_from(VALID_QUALITY_OUTCOMES),
    include_lims_data=st.booleans(),
)

batch_generation_response_st = st.builds(
    BatchGenerationResponse,
    batch_id=st.text(min_size=1, max_size=50, alphabet=st.characters(whitelist_categories=("L", "N", "Pd"))),
    seed_used=st.integers(min_value=0, max_value=2**31 - 1),
    generation_time_seconds=st.floats(min_value=0.0, max_value=3600.0, allow_nan=False, allow_infinity=False),
    record_count=st.integers(min_value=0, max_value=10_000_000),
    scenario=st.sampled_from(VALID_SCENARIOS),
)

scenario_info_st = st.builds(
    ScenarioInfo,
    name=st.sampled_from(VALID_SCENARIOS),
    description=st.text(min_size=1, max_size=200),
    typical_use_case=st.text(min_size=1, max_size=200),
    quality_impact=st.sampled_from(["none", "minor", "major"]),
)

stream_status_st = st.builds(
    StreamStatusResponse,
    batch_id=st.text(min_size=1, max_size=50, alphabet=st.characters(whitelist_categories=("L", "N", "Pd"))),
    is_active=st.booleans(),
    current_day=st.floats(min_value=0.0, max_value=30.0, allow_nan=False, allow_infinity=False),
    data_points_sent=st.integers(min_value=0, max_value=10_000_000),
)


# ---------------------------------------------------------------------------
# Property tests
# ---------------------------------------------------------------------------


@pytest.mark.property
class TestRoundTripSerialization:
    """CP-5: Round-trip serialization preserves all data."""

    @given(request=batch_generation_request_st)
    @settings(max_examples=100, deadline=None)
    def test_batch_generation_request_roundtrip(self, request: BatchGenerationRequest):
        """BatchGenerationRequest survives JSON round-trip."""
        json_str = request.model_dump_json()
        restored = BatchGenerationRequest.model_validate_json(json_str)

        assert restored.product == request.product
        assert restored.facility == request.facility
        assert restored.scale_liters == pytest.approx(request.scale_liters, rel=1e-6)
        assert restored.duration_days == request.duration_days
        assert restored.sampling_frequency_hz == pytest.approx(request.sampling_frequency_hz, rel=1e-6)
        assert restored.scenario == request.scenario
        assert restored.seed == request.seed
        assert restored.quality_outcome == request.quality_outcome
        assert restored.include_lims_data == request.include_lims_data

    @given(response=batch_generation_response_st)
    @settings(max_examples=100, deadline=None)
    def test_batch_generation_response_roundtrip(self, response: BatchGenerationResponse):
        """BatchGenerationResponse survives JSON round-trip."""
        json_str = response.model_dump_json()
        restored = BatchGenerationResponse.model_validate_json(json_str)

        assert restored.batch_id == response.batch_id
        assert restored.seed_used == response.seed_used
        assert restored.generation_time_seconds == pytest.approx(
            response.generation_time_seconds, rel=1e-6,
        )
        assert restored.record_count == response.record_count
        assert restored.scenario == response.scenario

    @given(response=batch_generation_response_st)
    @settings(max_examples=50, deadline=None)
    def test_envelope_wrapping_preserves_data(self, response: BatchGenerationResponse):
        """Wrapping in the standard API envelope preserves all fields."""
        envelope = {
            "success": True,
            "data": response.model_dump(),
            "error": None,
        }
        # Simulate JSON serialization (as the API would do)
        raw = json.dumps(envelope)
        parsed = json.loads(raw)

        assert parsed["success"] is True
        assert parsed["error"] is None
        restored = BatchGenerationResponse.model_validate(parsed["data"])
        assert restored.batch_id == response.batch_id
        assert restored.seed_used == response.seed_used
        assert restored.record_count == response.record_count

    @given(info=scenario_info_st)
    @settings(max_examples=50, deadline=None)
    def test_scenario_info_roundtrip(self, info: ScenarioInfo):
        """ScenarioInfo survives JSON round-trip."""
        json_str = info.model_dump_json()
        restored = ScenarioInfo.model_validate_json(json_str)

        assert restored.name == info.name
        assert restored.description == info.description
        assert restored.typical_use_case == info.typical_use_case
        assert restored.quality_impact == info.quality_impact

    @given(status=stream_status_st)
    @settings(max_examples=50, deadline=None)
    def test_stream_status_roundtrip(self, status: StreamStatusResponse):
        """StreamStatusResponse survives JSON round-trip."""
        json_str = status.model_dump_json()
        restored = StreamStatusResponse.model_validate_json(json_str)

        assert restored.batch_id == status.batch_id
        assert restored.is_active == status.is_active
        assert restored.current_day == pytest.approx(status.current_day, rel=1e-6)
        assert restored.data_points_sent == status.data_points_sent

    @given(request=batch_generation_request_st)
    @settings(max_examples=50, deadline=None)
    def test_request_dict_roundtrip(self, request: BatchGenerationRequest):
        """model_dump → model_validate round-trip is lossless."""
        d = request.model_dump()
        restored = BatchGenerationRequest.model_validate(d)
        assert restored == request
