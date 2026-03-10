"""Property-based tests for checksum determinism.

**Validates: Requirement 2.4**

Uses Hypothesis to verify that calculate_checksum() is a pure, deterministic
function: same inputs always produce the same 64-character hex SHA-256 digest.
"""

import re
from datetime import datetime, timezone

import pytest
from hypothesis import given, settings, strategies as st

from src.core.audit import calculate_checksum

HEX_64_RE = re.compile(r"^[0-9a-f]{64}$")

# ---------------------------------------------------------------------------
# Strategies
# ---------------------------------------------------------------------------

param_values = st.floats(allow_nan=False, allow_infinity=False)
utc_datetimes = st.datetimes(timezones=st.just(timezone.utc))
batch_ids = st.text(min_size=1, max_size=50)


# ---------------------------------------------------------------------------
# Property 2: Checksum Determinism
# ---------------------------------------------------------------------------

@pytest.mark.property
class TestChecksumDeterminism:
    """Property 2: Checksum Determinism — same inputs always yield the same
    64-char hex SHA-256 digest.

    **Validates: Requirement 2.4**
    """

    @settings(max_examples=100, deadline=None)
    @given(value=param_values, ts=utc_datetimes, bid=batch_ids)
    def test_same_inputs_return_identical_checksum(
        self, value: float, ts: datetime, bid: str
    ):
        """Calling calculate_checksum twice with the same inputs returns
        an identical result.

        **Validates: Requirement 2.4**
        """
        result_a = calculate_checksum(value, ts, bid)
        result_b = calculate_checksum(value, ts, bid)
        assert result_a == result_b

    @settings(max_examples=100, deadline=None)
    @given(value=param_values, ts=utc_datetimes, bid=batch_ids)
    def test_checksum_is_64_char_hex(self, value: float, ts: datetime, bid: str):
        """The checksum is always a 64-character lowercase hex string.

        **Validates: Requirement 2.4**
        """
        result = calculate_checksum(value, ts, bid)
        assert isinstance(result, str)
        assert len(result) == 64
        assert HEX_64_RE.match(result), f"Not a valid hex string: {result}"

    def test_different_inputs_produce_different_checksums(self):
        """A few fixed examples with different inputs should yield distinct
        checksums (collision resistance sanity check).

        **Validates: Requirement 2.4**
        """
        ts = datetime(2024, 6, 15, 12, 0, 0, tzinfo=timezone.utc)

        c1 = calculate_checksum(7.2, ts, "BATCH-001")
        c2 = calculate_checksum(7.3, ts, "BATCH-001")  # different value
        c3 = calculate_checksum(7.2, ts, "BATCH-002")  # different batch_id
        c4 = calculate_checksum(
            7.2,
            datetime(2024, 6, 15, 12, 0, 1, tzinfo=timezone.utc),
            "BATCH-001",
        )  # different timestamp

        checksums = {c1, c2, c3, c4}
        assert len(checksums) == 4, "Expected 4 distinct checksums for 4 distinct inputs"
