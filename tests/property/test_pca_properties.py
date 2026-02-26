"""Property-based tests for PCA explained variance bounds and dimensionality.

**Validates: Requirements 3.2, 3.3, 3.4, 3.5**

This module uses hypothesis to verify that multivariate_analysis() always
produces PCA results with:
  - explained variance ratios that sum to at most 1.0 and are non-negative
  - PCA scores with correct shape (n_samples, n_components)
  - PCA loadings with correct shape (n_features, n_components)
"""

import math
import pytest
import numpy as np
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock
from hypothesis import given, strategies as st, settings, assume

from src.modules.bioprocess.analytics.batch_analyzer import BatchAnalyzer, MVAResults
from src.models.bioprocess import Batch, ProcessData


# ---------------------------------------------------------------------------
# Bioprocess variable definitions
# ---------------------------------------------------------------------------

BIOPROCESS_VARIABLES = {
    "pH":          (6.5,  7.5),
    "DO":          (20.0, 80.0),
    "temperature": (35.0, 38.0),
    "glucose":     (0.5,  18.0),
    "lactate":     (0.1,  4.5),
    "VCD":         (0.5,  28.0),
}

ALL_VARIABLE_NAMES = list(BIOPROCESS_VARIABLES.keys())


# ---------------------------------------------------------------------------
# Hypothesis strategies
# ---------------------------------------------------------------------------

@st.composite
def pca_config(draw):
    """
    Generate a random but realistic PCA configuration.

    Returns a dict with:
      - batch_id: str
      - variables: list of 3-6 variable names (unique)
      - n_components: int in [1, n_variables]
      - n_points: int in [max(n_components + 1, 10), 50]
      - data: dict[variable_name] -> list[float]  (sinusoidal bioprocess values)
    """
    # Pick 3-6 variables
    n_variables = draw(st.integers(min_value=3, max_value=6))
    variables = draw(
        st.lists(
            st.sampled_from(ALL_VARIABLE_NAMES),
            min_size=n_variables,
            max_size=n_variables,
            unique=True,
        )
    )

    # n_components must be <= n_variables
    n_components = draw(st.integers(min_value=1, max_value=n_variables))

    # n_points must be > n_components and at least 10
    min_points = max(n_components + 1, 10)
    n_points = draw(st.integers(min_value=min_points, max_value=50))

    batch_id = draw(
        st.from_regex(r"[A-Z]{3}-20[0-9]{2}-[0-9]{3}", fullmatch=True)
    )

    # Generate sinusoidal bioprocess data for each variable
    data = {}
    for var in variables:
        lo, hi = BIOPROCESS_VARIABLES[var]
        base_value = draw(
            st.floats(
                min_value=lo + 0.1 * (hi - lo),
                max_value=hi - 0.1 * (hi - lo),
                allow_nan=False,
                allow_infinity=False,
            )
        )
        noise = draw(
            st.floats(
                min_value=0.001,
                max_value=0.05 * (hi - lo),
                allow_nan=False,
                allow_infinity=False,
            )
        )
        values = [
            float(np.clip(base_value + noise * math.sin(i * 0.1), lo, hi))
            for i in range(n_points)
        ]
        data[var] = values

    return {
        "batch_id": batch_id,
        "variables": variables,
        "n_components": n_components,
        "n_points": n_points,
        "data": data,
    }


# ---------------------------------------------------------------------------
# Mock helpers
# ---------------------------------------------------------------------------

def _make_mock_batch(batch_id: str) -> MagicMock:
    """Create a mock Batch ORM object."""
    batch = MagicMock(spec=Batch)
    batch.batch_id = batch_id
    batch.product = "mAb-001"
    batch.facility = "Site-A"
    batch.bioreactor_id = "BR-01"
    batch.scale_liters = 2000.0
    batch.final_titer_g_l = 5.0
    batch.final_viability_pct = 95.0
    batch.quality_status = "released"
    batch.start_date = datetime(2024, 1, 1)
    batch.end_date = datetime(2024, 1, 15)
    return batch


def _make_process_data_points(
    batch_id: str,
    variable: str,
    values: list,
) -> list:
    """Create a list of mock ProcessData ORM objects for one variable."""
    base_time = datetime(2024, 1, 1)
    points = []
    for i, val in enumerate(values):
        dp = MagicMock(spec=ProcessData)
        dp.time = base_time + timedelta(hours=i)
        dp.batch_id = batch_id
        dp.parameter_name = variable
        dp.parameter_value = float(val)
        dp.unit = "unit"
        points.append(dp)
    return points


def _build_mock_db_session(config: dict) -> AsyncMock:
    """
    Build a mock AsyncSession for multivariate_analysis().

    Call sequence inside multivariate_analysis():
      1. db_session.get(Batch, batch_id)  — once
      2. db_session.execute(query)        — once per variable, in order
    """
    batch_id = config["batch_id"]
    variables = config["variables"]
    data = config["data"]

    # Build ordered execute() side-effects — one result per variable
    execute_side_effects = []
    for var in variables:
        points = _make_process_data_points(batch_id, var, data[var])
        mock_result = MagicMock()
        mock_result.scalars = MagicMock(
            return_value=MagicMock(all=MagicMock(return_value=points))
        )
        execute_side_effects.append(mock_result)

    session = AsyncMock()
    session.get = AsyncMock(return_value=_make_mock_batch(batch_id))
    session.execute = AsyncMock(side_effect=execute_side_effects)
    return session


# ---------------------------------------------------------------------------
# Property 4: PCA Explained Variance Bounds
# Validates: Requirements 3.2, 3.3, 3.4, 3.5
# ---------------------------------------------------------------------------

@settings(max_examples=50, deadline=None)
@given(config=pca_config())
@pytest.mark.asyncio
async def test_pca_explained_variance_sum_in_unit_interval(config):
    """
    **Property 4: PCA Explained Variance Bounds**
    **Validates: Requirements 3.2, 3.5**

    The sum of all explained variance ratios must lie in [0, 1] for any
    valid PCA configuration.

    ∀ valid (batch_id, variables, n_components, data):
        result = multivariate_analysis(batch_id, variables, n_components)
        ⟹ 0.0 <= sum(result.explained_variance) <= 1.0
    """
    db = _build_mock_db_session(config)
    analyzer = BatchAnalyzer(db, audit_logger=None)

    result = await analyzer.multivariate_analysis(
        batch_id=config["batch_id"],
        variables=config["variables"],
        n_components=config["n_components"],
    )

    assert isinstance(result, MVAResults)
    total_variance = sum(result.explained_variance)
    assert 0.0 <= total_variance <= 1.0 + 1e-9, (
        f"Explained variance sum {total_variance} is outside [0, 1] "
        f"(n_variables={len(config['variables'])}, "
        f"n_components={config['n_components']}, "
        f"n_points={config['n_points']})"
    )


@settings(max_examples=50, deadline=None)
@given(config=pca_config())
@pytest.mark.asyncio
async def test_pca_explained_variance_non_negative(config):
    """
    **Property 4: PCA Explained Variance Bounds**
    **Validates: Requirements 3.5**

    Every individual explained variance ratio must be >= 0.

    ∀ valid (batch_id, variables, n_components, data):
        result = multivariate_analysis(batch_id, variables, n_components)
        ⟹ ∀ ev ∈ result.explained_variance: ev >= 0.0
    """
    db = _build_mock_db_session(config)
    analyzer = BatchAnalyzer(db, audit_logger=None)

    result = await analyzer.multivariate_analysis(
        batch_id=config["batch_id"],
        variables=config["variables"],
        n_components=config["n_components"],
    )

    for i, ev in enumerate(result.explained_variance):
        assert ev >= 0.0, (
            f"explained_variance[{i}] = {ev} is negative "
            f"(n_components={config['n_components']})"
        )


@settings(max_examples=50, deadline=None)
@given(config=pca_config())
@pytest.mark.asyncio
async def test_pca_scores_dimensionality(config):
    """
    **Property 4: PCA Explained Variance Bounds**
    **Validates: Requirements 3.3**

    PCA scores must have shape (n_samples, n_components).

    ∀ valid (batch_id, variables, n_components, n_points, data):
        result = multivariate_analysis(batch_id, variables, n_components)
        ⟹ len(result.pca_scores) == n_points
        ∧ len(result.pca_scores[0]) == n_components
    """
    db = _build_mock_db_session(config)
    analyzer = BatchAnalyzer(db, audit_logger=None)

    result = await analyzer.multivariate_analysis(
        batch_id=config["batch_id"],
        variables=config["variables"],
        n_components=config["n_components"],
    )

    n_points = config["n_points"]
    n_components = config["n_components"]

    assert len(result.pca_scores) == n_points, (
        f"pca_scores has {len(result.pca_scores)} rows, expected {n_points}"
    )
    assert len(result.pca_scores[0]) == n_components, (
        f"pca_scores has {len(result.pca_scores[0])} columns, expected {n_components}"
    )


@settings(max_examples=50, deadline=None)
@given(config=pca_config())
@pytest.mark.asyncio
async def test_pca_loadings_dimensionality(config):
    """
    **Property 4: PCA Explained Variance Bounds**
    **Validates: Requirements 3.4**

    PCA loadings must have shape (n_features, n_components).

    ∀ valid (batch_id, variables, n_components, data):
        result = multivariate_analysis(batch_id, variables, n_components)
        ⟹ len(result.pca_loadings) == n_features
        ∧ len(result.pca_loadings[0]) == n_components
    """
    db = _build_mock_db_session(config)
    analyzer = BatchAnalyzer(db, audit_logger=None)

    result = await analyzer.multivariate_analysis(
        batch_id=config["batch_id"],
        variables=config["variables"],
        n_components=config["n_components"],
    )

    n_features = len(config["variables"])
    n_components = config["n_components"]

    assert len(result.pca_loadings) == n_features, (
        f"pca_loadings has {len(result.pca_loadings)} rows, expected {n_features}"
    )
    assert len(result.pca_loadings[0]) == n_components, (
        f"pca_loadings has {len(result.pca_loadings[0])} columns, expected {n_components}"
    )


@settings(max_examples=50, deadline=None)
@given(config=pca_config())
@pytest.mark.asyncio
async def test_pca_explained_variance_count_matches_n_components(config):
    """
    **Property 4: PCA Explained Variance Bounds**
    **Validates: Requirements 3.2**

    The number of explained variance values must equal n_components.

    ∀ valid (batch_id, variables, n_components, data):
        result = multivariate_analysis(batch_id, variables, n_components)
        ⟹ len(result.explained_variance) == n_components
    """
    db = _build_mock_db_session(config)
    analyzer = BatchAnalyzer(db, audit_logger=None)

    result = await analyzer.multivariate_analysis(
        batch_id=config["batch_id"],
        variables=config["variables"],
        n_components=config["n_components"],
    )

    assert len(result.explained_variance) == config["n_components"], (
        f"explained_variance has {len(result.explained_variance)} values, "
        f"expected {config['n_components']}"
    )
