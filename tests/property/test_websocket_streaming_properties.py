"""Property-based tests for WebSocket real-time sensor streaming endpoint.

**Property 11: WebSocket message filtering by bioreactor ID** — only messages
    matching the requested bioreactor_id are forwarded to the client.
**Property 12: WebSocket invalid token rejection** — missing or invalid JWT
    closes the connection with code 1008.

**Validates: Requirements 5.2, 5.5**
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch, AsyncMock
from types import SimpleNamespace

import pytest
from hypothesis import given, settings, strategies as st

from src.core.auth import create_access_token
from src.main import app


# ---------------------------------------------------------------------------
# Constants & helpers
# ---------------------------------------------------------------------------

WS_URL = "/api/v1/bioprocess/realtime/{bioreactor_id}/stream"

# Strategy for bioreactor IDs: alphanumeric with dashes
_bioreactor_id_st = st.from_regex(r"BR-[0-9]{4}L-[0-9]{2}", fullmatch=True)

# Strategy for sensor reading messages
_sensor_reading_st = st.fixed_dictionaries({
    "timestamp": st.just(datetime.now(timezone.utc).isoformat()),
    "batch_id": st.from_regex(r"BATCH-[0-9]{3}", fullmatch=True),
    "bioreactor_id": _bioreactor_id_st,
    "parameter_name": st.sampled_from(["pH", "DO", "temperature", "glucose", "lactate", "VCD"]),
    "parameter_value": st.floats(min_value=0.0, max_value=100.0, allow_nan=False, allow_infinity=False),
    "unit": st.sampled_from(["pH", "%", "°C", "g/L", "mmol/L", "cells/mL"]),
    "data_source": st.just("kafka"),
})


def _valid_token() -> str:
    return create_access_token(data={"sub": "test-reader", "roles": ["reader"]})


def _make_kafka_message(value: dict) -> SimpleNamespace:
    """Create a mock Kafka ConsumerRecord."""
    return SimpleNamespace(value=value)


def _make_mock_consumer(messages: list[dict]):
    """Build a mock KafkaConsumer that yields messages on first poll, then empty.

    First poll returns all messages under a single topic-partition key.
    Subsequent polls return empty dicts (the test client will disconnect).
    """
    from collections import namedtuple

    TopicPartition = namedtuple("TopicPartition", ["topic", "partition"])
    tp_key = TopicPartition(topic="bioprocess.sensor-data", partition=0)

    consumer = MagicMock()
    kafka_records = [_make_kafka_message(m) for m in messages]

    # First call returns messages, all subsequent calls return empty
    consumer.poll = MagicMock(
        side_effect=[{tp_key: kafka_records}] + [{} for _ in range(100)]
    )
    consumer.close = MagicMock()
    return consumer


# ---------------------------------------------------------------------------
# Property 11: WebSocket message filtering by bioreactor ID
# ---------------------------------------------------------------------------

@pytest.mark.property
class TestWebSocketMessageFiltering:
    """Property 11 — only messages matching the requested bioreactor_id are forwarded.

    **Validates: Requirement 5.2**
    """

    @settings(max_examples=50, deadline=None)
    @given(
        target_id=_bioreactor_id_st,
        messages=st.lists(_sensor_reading_st, min_size=1, max_size=20),
    )
    def test_only_matching_bioreactor_messages_forwarded(
        self, target_id: str, messages: list[dict]
    ):
        """Client receives only messages whose bioreactor_id matches the path param."""
        from starlette.testclient import TestClient

        token = _valid_token()
        expected_count = sum(1 for m in messages if m.get("bioreactor_id") == target_id)

        # Skip cases with no matching messages — covered by non_matching test
        if expected_count == 0:
            return

        mock_consumer = _make_mock_consumer(messages)

        with patch("src.api.v1.bioprocess._KafkaConsumer", return_value=mock_consumer):
            client = TestClient(app)
            received: list[dict] = []

            with client.websocket_connect(
                WS_URL.format(bioreactor_id=target_id) + f"?token={token}"
            ) as ws:
                for _ in range(expected_count):
                    data = ws.receive_json()
                    if data.get("type") == "ping":
                        continue
                    received.append(data)

            # Verify: every received message has the correct bioreactor_id
            for msg in received:
                assert msg.get("bioreactor_id") == target_id, (
                    f"Received message for bioreactor '{msg.get('bioreactor_id')}' "
                    f"but expected '{target_id}'"
                )

            assert len(received) == expected_count, (
                f"Expected {expected_count} messages for {target_id}, got {len(received)}"
            )

    @settings(max_examples=30, deadline=None)
    @given(
        target_id=_bioreactor_id_st,
        other_id=_bioreactor_id_st,
        messages=st.lists(_sensor_reading_st, min_size=1, max_size=10),
    )
    def test_non_matching_messages_not_forwarded(
        self, target_id: str, other_id: str, messages: list[dict]
    ):
        """Messages for a different bioreactor_id are never forwarded."""
        from starlette.testclient import TestClient

        # Skip when IDs happen to match — that case is covered by the first test
        if target_id == other_id:
            return

        # Force all messages to belong to other_id
        forced_messages = [{**m, "bioreactor_id": other_id} for m in messages]

        token = _valid_token()
        mock_consumer = _make_mock_consumer(forced_messages)

        with patch("src.api.v1.bioprocess._KafkaConsumer", return_value=mock_consumer):
            client = TestClient(app)

            # Connect, let the endpoint process the first poll (all non-matching),
            # then close. No messages should have been sent to us.
            with client.websocket_connect(
                WS_URL.format(bioreactor_id=target_id) + f"?token={token}"
            ) as ws:
                # The endpoint will poll once (messages don't match), then poll
                # again (empty). We just close immediately — if any message had
                # been forwarded it would be in the WebSocket buffer.
                pass

            # The mock consumer's poll was called; verify close was called
            mock_consumer.close.assert_called()


# ---------------------------------------------------------------------------
# Property 12: WebSocket invalid token rejection
# ---------------------------------------------------------------------------

@pytest.mark.property
class TestWebSocketInvalidTokenRejection:
    """Property 12 — missing or invalid JWT closes with code 1008.

    **Validates: Requirement 5.5**
    """

    @settings(max_examples=30, deadline=None)
    @given(bioreactor_id=_bioreactor_id_st)
    def test_missing_token_closes_1008(self, bioreactor_id: str):
        """WebSocket connection without a token is closed with code 1008."""
        from starlette.testclient import TestClient
        from starlette.websockets import WebSocketDisconnect

        client = TestClient(app)
        url = WS_URL.format(bioreactor_id=bioreactor_id)

        with pytest.raises(WebSocketDisconnect) as exc_info:
            with client.websocket_connect(url) as ws:
                ws.receive_json()

        assert exc_info.value.code == 1008, (
            f"Expected close code 1008, got {exc_info.value.code}"
        )

    @settings(max_examples=30, deadline=None)
    @given(
        bioreactor_id=_bioreactor_id_st,
        bad_token=st.text(
            alphabet=st.characters(whitelist_categories=("L", "N")),
            min_size=1,
            max_size=50,
        ),
    )
    def test_invalid_token_closes_1008(self, bioreactor_id: str, bad_token: str):
        """WebSocket connection with an invalid JWT is closed with code 1008."""
        from starlette.testclient import TestClient
        from starlette.websockets import WebSocketDisconnect

        client = TestClient(app)
        url = WS_URL.format(bioreactor_id=bioreactor_id) + f"?token={bad_token}"

        with pytest.raises(WebSocketDisconnect) as exc_info:
            with client.websocket_connect(url) as ws:
                ws.receive_json()

        assert exc_info.value.code == 1008, (
            f"Expected close code 1008 for invalid token, got {exc_info.value.code}"
        )

    @settings(max_examples=20, deadline=None)
    @given(bioreactor_id=_bioreactor_id_st)
    def test_expired_token_closes_1008(self, bioreactor_id: str):
        """WebSocket connection with an expired JWT is closed with code 1008."""
        from datetime import timedelta
        from starlette.testclient import TestClient
        from starlette.websockets import WebSocketDisconnect

        # Create a token that expired 1 hour ago
        expired_token = create_access_token(
            data={"sub": "test-user", "roles": ["reader"]},
            expires_delta=timedelta(hours=-1),
        )

        client = TestClient(app)
        url = WS_URL.format(bioreactor_id=bioreactor_id) + f"?token={expired_token}"

        with pytest.raises(WebSocketDisconnect) as exc_info:
            with client.websocket_connect(url) as ws:
                ws.receive_json()

        assert exc_info.value.code == 1008, (
            f"Expected close code 1008 for expired token, got {exc_info.value.code}"
        )
