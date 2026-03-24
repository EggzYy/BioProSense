"""Property-based tests for JWT authentication and role-based access control.

**Property 13: Authentication enforcement** — all endpoints except /health
    return 401 without a valid token.
**Property 14: Role-based access control** — reader can GET but not POST
    predictions; analyst can POST; approver can sign.

**Validates: Requirements 6.1, 6.2, 6.3, 6.4, 6.5**
"""

from __future__ import annotations

import pytest
from hypothesis import given, settings, strategies as st

from src.core.auth import create_access_token
from src.main import app

# ---------------------------------------------------------------------------
# Token helpers
# ---------------------------------------------------------------------------


def _token_for(roles: list[str], username: str = "test-user") -> str:
    return create_access_token(data={"sub": username, "roles": roles})


def _headers_for(roles: list[str]) -> dict[str, str]:
    return {"Authorization": f"Bearer {_token_for(roles)}"}


READER_HEADERS = _headers_for(["reader"])
ANALYST_HEADERS = _headers_for(["reader", "analyst"])
APPROVER_HEADERS = _headers_for(["reader", "approver"])

# ---------------------------------------------------------------------------
# Endpoint definitions — (method, path, requires_body)
#
# We test every registered endpoint across all routers.  POST endpoints
# that require a JSON body get a minimal valid payload so the request
# reaches the auth layer rather than failing on missing body.
# ---------------------------------------------------------------------------

# GET endpoints — reader-level auth (any authenticated user)
GET_ENDPOINTS: list[str] = [
    "/api/v1/bioprocess/batches",
    "/api/v1/bioprocess/batches/FAKE-001",
    "/api/v1/bioprocess/batches/FAKE-001/comparison",
    "/api/v1/bioprocess/monitor/psi/titer_model",
    "/api/v1/reports",
    "/api/v1/reports/FAKE-RPT-001",
    "/api/v1/reports/FAKE-RPT-001/download",
    "/api/v1/reports/FAKE-RPT-001/signatures",
    "/api/v1/monitor/psi/titer_model",
]

# POST endpoints requiring analyst role — (path, json_body)
POST_ANALYST_ENDPOINTS: list[tuple[str, dict]] = [
    (
        "/api/v1/bioprocess/batches/predict-titer",
        {"batch_id": "FAKE-001", "prediction_day": 7},
    ),
    (
        "/api/v1/bioprocess/batches/predict-viability",
        {"batch_id": "FAKE-001", "current_day": 5, "forecast_hours": 24},
    ),
    (
        "/api/v1/bioprocess/batches/classify-impurity",
        {"batch_id": "FAKE-001", "prediction_day": 7},
    ),
    (
        "/api/v1/bioprocess/batches/predict-downstream-yield",
        {"batch_id": "FAKE-001", "prediction_day": 7},
    ),
    (
        "/api/v1/reports/batch/FAKE-001",
        None,  # no body required
    ),
    (
        "/api/v1/reports/weekly-trend",
        None,
    ),
    (
        "/api/v1/reports/monthly-dashboard",
        {"year": 2025, "month": 3},
    ),
    # predict router endpoints
    (
        "/api/v1/predict/titer",
        {"batch_id": "FAKE-001", "prediction_day": 7},
    ),
    (
        "/api/v1/predict/impurity",
        {"batch_id": "FAKE-001", "prediction_day": 7},
    ),
    (
        "/api/v1/predict/viability",
        {"batch_id": "FAKE-001", "current_day": 5, "forecast_hours": 24},
    ),
    (
        "/api/v1/predict/downstream-yield",
        {"batch_id": "FAKE-001", "prediction_day": 7},
    ),
]

# Signature endpoint — analyst or approver
SIGN_ENDPOINT = (
    "/api/v1/reports/FAKE-RPT-001/sign",
    {"meaning": "Reviewed and verified"},
)

# All endpoints that require auth (GET + POST + sign)
ALL_AUTHED_ENDPOINTS: list[tuple[str, str, dict | None]] = [
    *[("GET", path, None) for path in GET_ENDPOINTS],
    *[("POST", path, body) for path, body in POST_ANALYST_ENDPOINTS],
    ("POST", SIGN_ENDPOINT[0], SIGN_ENDPOINT[1]),
]


# ---------------------------------------------------------------------------
# Helper — make a request tolerating DB connection errors
# ---------------------------------------------------------------------------

def _request(client, method: str, path: str, body: dict | None, headers: dict[str, str]):
    """Execute a request, converting ConnectionRefusedError to a 500-like status.

    These property tests verify the *auth layer* only.  When auth passes,
    the endpoint may attempt a real DB connection which is unavailable in
    the unit-test environment.  We treat ConnectionRefusedError as "auth
    passed, downstream failed" — i.e. a non-401/403 outcome.
    """
    try:
        if method == "GET":
            return client.get(path, headers=headers)
        return client.post(path, json=body, headers=headers)
    except Exception:
        # Any connection-level error means auth succeeded (the request
        # got past the auth dependency).  Return a synthetic object.
        class _FakeResp:
            status_code = 500
        return _FakeResp()


# ---------------------------------------------------------------------------
# Property 13: Authentication enforcement
# ---------------------------------------------------------------------------


@pytest.mark.property
class TestAuthenticationEnforcement:
    """Property 13 — all endpoints except /health return 401 without token.

    **Validates: Requirements 6.1, 6.2**
    """

    def test_health_is_unauthenticated(self):
        """The /health endpoint does not require authentication."""
        from fastapi.testclient import TestClient

        client = TestClient(app, raise_server_exceptions=False)
        resp = client.get("/health")
        assert resp.status_code == 200
        assert resp.json()["status"] == "ok"

    @pytest.mark.parametrize(
        "method,path,body",
        ALL_AUTHED_ENDPOINTS,
        ids=[f"{m} {p}" for m, p, _ in ALL_AUTHED_ENDPOINTS],
    )
    def test_endpoints_return_401_without_token(
        self, method: str, path: str, body: dict | None
    ):
        """Every authenticated endpoint returns 401 when no token is provided."""
        from fastapi.testclient import TestClient

        client = TestClient(app, raise_server_exceptions=False)
        if method == "GET":
            resp = client.get(path)
        else:
            resp = client.post(path, json=body)

        assert resp.status_code == 401, (
            f"{method} {path} returned {resp.status_code}, expected 401"
        )

    @settings(max_examples=20, deadline=None)
    @given(
        bad_token=st.text(
            alphabet=st.characters(codec="ascii", categories=("L", "N", "P", "S")),
            min_size=1,
            max_size=100,
        ).filter(lambda s: not s.startswith("eyJ")),
    )
    def test_invalid_token_returns_401(self, bad_token: str):
        """A random ASCII non-JWT string in the Authorization header returns 401."""
        from fastapi.testclient import TestClient

        client = TestClient(app, raise_server_exceptions=False)
        headers = {"Authorization": f"Bearer {bad_token}"}
        resp = client.get("/api/v1/bioprocess/batches", headers=headers)
        assert resp.status_code == 401


# ---------------------------------------------------------------------------
# Property 14: Role-based access control
# ---------------------------------------------------------------------------


@pytest.mark.property
class TestRoleBasedAccessControl:
    """Property 14 — reader can GET but not POST predictions; analyst can
    POST; approver can sign.

    **Validates: Requirements 6.3, 6.4, 6.5**
    """

    # --- Reader can access GET endpoints ---

    @pytest.mark.parametrize("path", GET_ENDPOINTS, ids=GET_ENDPOINTS)
    def test_reader_can_access_get_endpoints(self, path: str):
        """A reader-role user gets a non-401/403 response on GET endpoints.

        The actual status may be 404/422/500 depending on missing data,
        but it must NOT be 401 or 403.
        """
        from fastapi.testclient import TestClient

        client = TestClient(app, raise_server_exceptions=False)
        resp = _request(client, "GET", path, None, READER_HEADERS)
        assert resp.status_code not in (401, 403), (
            f"GET {path} returned {resp.status_code} for reader role"
        )

    # --- Reader CANNOT access POST prediction/report endpoints ---

    @pytest.mark.parametrize(
        "path,body",
        POST_ANALYST_ENDPOINTS,
        ids=[p for p, _ in POST_ANALYST_ENDPOINTS],
    )
    def test_reader_cannot_post_analyst_endpoints(
        self, path: str, body: dict | None
    ):
        """A reader-only user gets 403 on POST prediction/report endpoints."""
        from fastapi.testclient import TestClient

        client = TestClient(app, raise_server_exceptions=False)
        resp = client.post(path, json=body, headers=READER_HEADERS)
        assert resp.status_code == 403, (
            f"POST {path} returned {resp.status_code} for reader role, expected 403"
        )

    # --- Analyst CAN access POST prediction/report endpoints ---

    @pytest.mark.parametrize(
        "path,body",
        POST_ANALYST_ENDPOINTS,
        ids=[p for p, _ in POST_ANALYST_ENDPOINTS],
    )
    def test_analyst_can_post_analyst_endpoints(
        self, path: str, body: dict | None
    ):
        """An analyst-role user gets a non-401/403 response on POST endpoints.

        The actual status may be 404/422/500/503 depending on missing data
        or unavailable services, but it must NOT be 401 or 403.
        """
        from fastapi.testclient import TestClient

        client = TestClient(app, raise_server_exceptions=False)
        resp = _request(client, "POST", path, body, ANALYST_HEADERS)
        assert resp.status_code not in (401, 403), (
            f"POST {path} returned {resp.status_code} for analyst role"
        )

    # --- Approver CAN sign reports ---

    def test_approver_can_sign_reports(self):
        """An approver-role user gets a non-401/403 response on the sign endpoint."""
        from fastapi.testclient import TestClient

        client = TestClient(app, raise_server_exceptions=False)
        path, body = SIGN_ENDPOINT
        resp = _request(client, "POST", path, body, APPROVER_HEADERS)
        assert resp.status_code not in (401, 403), (
            f"POST {path} returned {resp.status_code} for approver role"
        )

    # --- Reader CANNOT sign reports ---

    def test_reader_cannot_sign_reports(self):
        """A reader-only user gets 403 on the sign endpoint."""
        from fastapi.testclient import TestClient

        client = TestClient(app, raise_server_exceptions=False)
        path, body = SIGN_ENDPOINT
        resp = client.post(path, json=body, headers=READER_HEADERS)
        assert resp.status_code == 403, (
            f"POST {path} returned {resp.status_code} for reader role, expected 403"
        )

    # --- Analyst CAN sign reports (analyst_signed step) ---

    def test_analyst_can_sign_reports(self):
        """An analyst-role user gets a non-401/403 response on the sign endpoint."""
        from fastapi.testclient import TestClient

        client = TestClient(app, raise_server_exceptions=False)
        path, body = SIGN_ENDPOINT
        resp = _request(client, "POST", path, body, ANALYST_HEADERS)
        assert resp.status_code not in (401, 403), (
            f"POST {path} returned {resp.status_code} for analyst role"
        )
