"""Shared pytest fixtures for unit and integration tests.

Unit tests (tests/unit/) use only mock/in-memory fixtures.
Integration tests (tests/integration/) require `docker compose up -d`.
"""

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from src.core.auth import create_access_token
from src.main import app
from src.schemas.bioprocess import QualityStatus


# ---------------------------------------------------------------------------
# FastAPI test client
# ---------------------------------------------------------------------------

@pytest.fixture()
def client() -> TestClient:
    return TestClient(app)


@pytest.fixture()
def auth_headers() -> dict[str, str]:
    """JWT headers for an analyst-role user."""
    token = create_access_token(
        data={"sub": "test-analyst", "roles": ["reader", "analyst"]},
    )
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def admin_auth_headers() -> dict[str, str]:
    """JWT headers for an admin-role user."""
    token = create_access_token(
        data={"sub": "test-admin", "roles": ["admin"]},
    )
    return {"Authorization": f"Bearer {token}"}


# ---------------------------------------------------------------------------
# Sample batch data
# ---------------------------------------------------------------------------

@pytest.fixture()
def sample_batch_dict() -> dict:
    """Minimal batch record as a plain dict."""
    return {
        "batch_id": "TEST-001",
        "product": "mAb-A",
        "start_date": datetime(2024, 1, 1, tzinfo=timezone.utc),
        "end_date": datetime(2024, 1, 15, tzinfo=timezone.utc),
        "facility": "Site-Alpha",
        "bioreactor_id": "BR-2000L-01",
        "scale_liters": 2000.0,
        "final_titer_g_l": 3.5,
        "final_viability_pct": 85.0,
        "quality_status": QualityStatus.RELEASED,
        "created_at": datetime.now(timezone.utc),
    }


@pytest.fixture()
def sample_batches() -> list[dict]:
    """A set of 5 batches with varying quality outcomes for analytics tests."""
    base_date = datetime(2024, 1, 1, tzinfo=timezone.utc)
    batches = []
    for i in range(5):
        batches.append({
            "batch_id": f"BATCH-{i + 1:03d}",
            "product": "mAb-A",
            "start_date": base_date + timedelta(days=i * 15),
            "end_date": base_date + timedelta(days=i * 15 + 14),
            "facility": "Site-Alpha",
            "bioreactor_id": f"BR-2000L-0{i + 1}",
            "scale_liters": 2000.0,
            "final_titer_g_l": 3.0 + i * 0.3,
            "final_viability_pct": 80.0 + i * 2,
            "quality_status": QualityStatus.RELEASED if i < 4 else QualityStatus.REJECTED,
            "created_at": datetime.now(timezone.utc),
        })
    return batches


@pytest.fixture()
def sample_sensor_reading() -> dict:
    """Single valid sensor reading."""
    return {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "batch_id": "TEST-001",
        "parameter_name": "pH",
        "parameter_value": 7.0,
        "unit": "pH",
        "data_source": "opcua",
    }


@pytest.fixture()
def sample_process_data() -> list[dict]:
    """Time-series process data for a 14-day batch (hourly pH, DO, temperature)."""
    base_time = datetime(2024, 1, 1, tzinfo=timezone.utc)
    data = []
    for hour in range(14 * 24):
        t = base_time + timedelta(hours=hour)
        day_frac = hour / 24.0
        data.extend([
            {
                "time": t,
                "batch_id": "TEST-001",
                "parameter_name": "pH",
                "parameter_value": 7.0 + 0.1 * (day_frac / 14),
                "unit": "pH",
                "data_source": "opcua",
            },
            {
                "time": t,
                "batch_id": "TEST-001",
                "parameter_name": "DO",
                "parameter_value": 40.0 + 10 * (day_frac / 14),
                "unit": "%",
                "data_source": "opcua",
            },
            {
                "time": t,
                "batch_id": "TEST-001",
                "parameter_name": "temperature",
                "parameter_value": 36.5 + 0.5 * (day_frac / 14),
                "unit": "°C",
                "data_source": "opcua",
            },
        ])
    return data


# ---------------------------------------------------------------------------
# Analytics-specific fixtures
# ---------------------------------------------------------------------------

@pytest.fixture()
def mock_db_session():
    """Mock SQLAlchemy async session for unit tests."""
    from unittest.mock import AsyncMock, Mock
    session = AsyncMock()
    session.execute = AsyncMock()
    session.commit = AsyncMock()
    session.rollback = AsyncMock()
    session.close = AsyncMock()
    return session


@pytest.fixture()
def mock_audit_logger():
    """Mock audit logger for unit tests."""
    from unittest.mock import Mock
    logger = Mock()
    logger.create_entry = Mock()
    return logger


@pytest.fixture()
def synthetic_batch_timeseries():
    """Generate synthetic time-series data for batch analytics testing."""
    import pandas as pd
    import numpy as np
    
    # 14-day batch with hourly sampling
    hours = 14 * 24
    time_index = pd.date_range(start='2024-01-01', periods=hours, freq='H')
    
    # Generate realistic bioprocess data with trends
    np.random.seed(42)  # Deterministic for testing
    
    data = pd.DataFrame({
        'time': time_index,
        'pH': 7.0 + 0.1 * np.sin(np.linspace(0, 2*np.pi, hours)) + np.random.normal(0, 0.02, hours),
        'DO': 40 + 10 * np.linspace(0, 1, hours) + np.random.normal(0, 2, hours),
        'temperature': 37.0 + np.random.normal(0, 0.1, hours),
        'glucose': 10 - 8 * np.linspace(0, 1, hours) + np.random.normal(0, 0.5, hours),
        'lactate': 0.5 + 2 * np.linspace(0, 1, hours) + np.random.normal(0, 0.2, hours),
        'VCD': 2 + 8 * (1 - np.exp(-np.linspace(0, 3, hours))) + np.random.normal(0, 0.5, hours),
    })
    
    return data


@pytest.fixture()
def multiple_batch_timeseries():
    """Generate time-series data for multiple batches with varying characteristics."""
    import pandas as pd
    import numpy as np
    
    np.random.seed(42)
    batches = {}
    
    for i in range(5):
        hours = 14 * 24
        time_index = pd.date_range(start=f'2024-0{i+1}-01', periods=hours, freq='H')
        
        # Each batch has slightly different characteristics
        offset = i * 0.1
        batches[f'BATCH-{i+1:03d}'] = pd.DataFrame({
            'time': time_index,
            'pH': 7.0 + offset + 0.1 * np.sin(np.linspace(0, 2*np.pi, hours)) + np.random.normal(0, 0.02, hours),
            'DO': 40 + offset * 10 + 10 * np.linspace(0, 1, hours) + np.random.normal(0, 2, hours),
            'temperature': 37.0 + offset * 0.5 + np.random.normal(0, 0.1, hours),
            'glucose': 10 - 8 * np.linspace(0, 1, hours) + np.random.normal(0, 0.5, hours),
            'VCD': 2 + (8 + offset * 2) * (1 - np.exp(-np.linspace(0, 3, hours))) + np.random.normal(0, 0.5, hours),
        })
    
    return batches


@pytest.fixture()
def spc_violation_data():
    """Generate time-series data with known Western Electric rule violations."""
    import pandas as pd
    import numpy as np
    
    np.random.seed(42)
    n = 100
    
    # Base data around mean=50, std=5
    data = np.random.normal(50, 5, n)
    
    # Inject Rule 1 violation: point beyond 3σ
    data[10] = 50 + 3.5 * 5  # Beyond UCL
    
    # Inject Rule 2 violation: 9 consecutive points on same side
    data[20:29] = 52  # All above center line
    
    # Inject Rule 3 violation: 6 consecutive increasing
    data[40:46] = np.linspace(45, 55, 6)
    
    # Inject Rule 5 violation: 2 of 3 beyond 2σ
    data[60] = 50 + 2.2 * 5
    data[61] = 50 + 2.3 * 5
    data[62] = 50 + 0.5 * 5
    
    time_index = pd.date_range(start='2024-01-01', periods=n, freq='H')
    return pd.Series(data, index=time_index)
