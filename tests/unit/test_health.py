"""Tests for the /health endpoint in src/main.py."""

from fastapi.testclient import TestClient

from src.main import app


def test_health_returns_ok():
    client = TestClient(app)
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
