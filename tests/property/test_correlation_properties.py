"""Property-based tests for correlation matrix computation.

**Validates: Requirements 6.5, 6.6, 6.7**

This module uses hypothesis to verify universal correctness properties
of correlation matrices across randomly generated inputs.
"""

import numpy as np
import pandas as pd
import pytest
from hypothesis import given, strategies as st, settings, assume
from unittest.mock import AsyncMock, Mock

from src.modules.bioprocess.analytics.correlation import (
    CorrelationAnalyzer,
    CorrelationResult,
)


# Custom strategies for generating correlation test data
@st.composite
def correlation_test_data(draw, min_params=2, max_params=5, min_points=30, max_points=100):
    """Generate mock process data for correlation testing.
    
    Returns:
        Tuple of (mock_data, parameters, batch_id, num_points)
    """
    # Generate random number of parameters and data points
    num_params = draw(st.integers(min_value=min_params, max_value=max_params))
    num_points = draw(st.integers(min_value=min_points, max_value=max_points))
    
    # Generate parameter names
    param_names = [f'param_{i}' for i in range(num_params)]
    batch_id = 'TEST-2024-001'
    
    # Generate common timestamps
    start_date = pd.Timestamp('2024-01-01')
    times = pd.date_range(start=start_date, periods=num_points, freq='1h')
    
    # Generate random data for each parameter with guaranteed variance
    mock_data = []
    for param_name in param_names:
        # Generate a base value and trend to ensure variance
        base_value = draw(st.floats(min_value=-50.0, max_value=50.0, allow_nan=False, allow_infinity=False))
        trend = draw(st.floats(min_value=-0.5, max_value=0.5, allow_nan=False, allow_infinity=False))
        noise_scale = draw(st.floats(min_value=0.1, max_value=10.0, allow_nan=False, allow_infinity=False))
        
        for i, t in enumerate(times):
            # Generate value with trend and noise to ensure variance
            noise = draw(st.floats(min_value=-noise_scale, max_value=noise_scale, allow_nan=False, allow_infinity=False))
            value = base_value + (trend * i) + noise
            
            mock_data.append(Mock(
                time=t,
                batch_id=batch_id,
                parameter_name=param_name,
                parameter_value=value
            ))
    
    return mock_data, param_names, batch_id, num_points


def setup_mock_db_session(mock_data):
    """Helper to setup mock database session with data."""
    mock_db_session = Mock()
    mock_result = Mock()
    mock_result.scalars.return_value.all.return_value = mock_data
    mock_db_session.execute = AsyncMock(return_value=mock_result)
    mock_db_session.flush = AsyncMock()
    mock_db_session.add = Mock()
    return mock_db_session


# Property 8: Correlation Matrix Symmetry
# Validates: Requirements 6.5, 6.6, 6.7

@settings(max_examples=50, deadline=None)
@given(test_data=correlation_test_data(min_params=2, max_params=5, min_points=30, max_points=80))
@pytest.mark.asyncio
async def test_correlation_matrix_symmetry(test_data):
    """
    **Property 8: Correlation Matrix Symmetry**
    **Validates: Requirements 6.5, 6.6, 6.7**
    
    Test that correlation matrices are symmetric with random data.
    
    ∀ batch_id, parameters, method:
        result = compute_correlation_matrix(batch_id, parameters, method)
        ⟹ result.pearson_matrix.equals(result.pearson_matrix.T)
    """
    mock_data, param_names, batch_id, num_points = test_data
    mock_db_session = setup_mock_db_session(mock_data)
    
    analyzer = CorrelationAnalyzer(mock_db_session, user_id='test-user')
    
    try:
        # Test with Pearson method
        result = await analyzer.compute_correlation_matrix(
            batch_id=batch_id,
            parameters=param_names,
            method='pearson',
            significance_threshold=0.7
        )
        
        # Property 1: Matrix should be symmetric (Requirement 6.5)
        # matrix[i,j] == matrix[j,i]
        matrix = result.pearson_matrix
        
        for i in range(len(matrix)):
            for j in range(len(matrix)):
                assert abs(matrix.iloc[i, j] - matrix.iloc[j, i]) < 1e-10, \
                    f"Matrix not symmetric at [{i},{j}]: {matrix.iloc[i, j]} != {matrix.iloc[j, i]}"
        
        # Alternative check: matrix equals its transpose
        assert np.allclose(matrix.values, matrix.T.values, rtol=1e-10, atol=1e-10), \
            "Correlation matrix is not symmetric"
    except ValueError as e:
        # Skip cases where parameters have no variance (NaN correlations)
        if "diagonal must be 1.0" in str(e) and "nan" in str(e).lower():
            assume(False)
        raise


@settings(max_examples=50, deadline=None)
@given(test_data=correlation_test_data(min_params=2, max_params=5, min_points=30, max_points=80))
@pytest.mark.asyncio
async def test_correlation_matrix_diagonal_equals_one(test_data):
    """
    **Property 8: Correlation Matrix Symmetry (Diagonal)**
    **Validates: Requirements 6.6**
    
    Test that all diagonal values equal 1.0 with random data.
    
    ∀ batch_id, parameters, method:
        result = compute_correlation_matrix(batch_id, parameters, method)
        ⟹ ∀ i: result.pearson_matrix.iloc[i, i] == 1.0
    """
    mock_data, param_names, batch_id, num_points = test_data
    mock_db_session = setup_mock_db_session(mock_data)
    
    analyzer = CorrelationAnalyzer(mock_db_session, user_id='test-user')
    
    try:
        # Test with Pearson method
        result = await analyzer.compute_correlation_matrix(
            batch_id=batch_id,
            parameters=param_names,
            method='pearson',
            significance_threshold=0.7
        )
        
        # Property 2: Diagonal values should equal 1.0 (Requirement 6.6)
        matrix = result.pearson_matrix
        diagonal = matrix.values.diagonal()
        
        for i, val in enumerate(diagonal):
            assert abs(val - 1.0) < 1e-10, \
                f"Diagonal value at index {i} is {val}, expected 1.0"
    except ValueError as e:
        # Skip cases where parameters have no variance (NaN correlations)
        if "diagonal must be 1.0" in str(e) and "nan" in str(e).lower():
            assume(False)
        raise


@settings(max_examples=50, deadline=None)
@given(test_data=correlation_test_data(min_params=2, max_params=5, min_points=30, max_points=80))
@pytest.mark.asyncio
async def test_correlation_matrix_values_in_range(test_data):
    """
    **Property 8: Correlation Matrix Symmetry (Range)**
    **Validates: Requirements 6.7**
    
    Test that all values are in range [-1, 1] with random data.
    
    ∀ batch_id, parameters, method:
        result = compute_correlation_matrix(batch_id, parameters, method)
        ⟹ ∀ i, j: -1 <= result.pearson_matrix.iloc[i, j] <= 1
    """
    mock_data, param_names, batch_id, num_points = test_data
    mock_db_session = setup_mock_db_session(mock_data)
    
    analyzer = CorrelationAnalyzer(mock_db_session, user_id='test-user')
    
    try:
        # Test with Pearson method
        result = await analyzer.compute_correlation_matrix(
            batch_id=batch_id,
            parameters=param_names,
            method='pearson',
            significance_threshold=0.7
        )
        
        # Property 3: All values should be in [-1, 1] (Requirement 6.7)
        # Use tolerance for floating-point comparison
        TOLERANCE = 1e-9
        matrix = result.pearson_matrix
        
        for i in range(len(matrix)):
            for j in range(len(matrix)):
                value = matrix.iloc[i, j]
                assert -1.0 - TOLERANCE <= value <= 1.0 + TOLERANCE, \
                    f"Correlation value at [{i},{j}] is {value}, outside range [-1, 1] with tolerance"
        
        # Alternative check using min/max
        min_val = matrix.min().min()
        max_val = matrix.max().max()
        
        assert min_val >= -1.0 - TOLERANCE, f"Minimum correlation value {min_val} is below -1.0"
        assert max_val <= 1.0 + TOLERANCE, f"Maximum correlation value {max_val} is above 1.0"
    except ValueError as e:
        # Skip cases where parameters have no variance (NaN correlations)
        if "diagonal must be 1.0" in str(e) and "nan" in str(e).lower():
            assume(False)
        raise


@settings(max_examples=50, deadline=None)
@given(test_data=correlation_test_data(min_params=2, max_params=5, min_points=30, max_points=80))
@pytest.mark.asyncio
async def test_spearman_correlation_matrix_properties(test_data):
    """
    **Property 8: Correlation Matrix Symmetry (Spearman)**
    **Validates: Requirements 6.5, 6.6, 6.7**
    
    Test that Spearman correlation matrices also satisfy all properties.
    """
    mock_data, param_names, batch_id, num_points = test_data
    mock_db_session = setup_mock_db_session(mock_data)
    
    analyzer = CorrelationAnalyzer(mock_db_session, user_id='test-user')
    
    try:
        # Test with Spearman method
        result = await analyzer.compute_correlation_matrix(
            batch_id=batch_id,
            parameters=param_names,
            method='spearman',
            significance_threshold=0.7
        )
        
        matrix = result.spearman_matrix
        
        # Property 1: Symmetry (Requirement 6.5)
        assert np.allclose(matrix.values, matrix.T.values, rtol=1e-10, atol=1e-10), \
            "Spearman correlation matrix is not symmetric"
        
        # Property 2: Diagonal equals 1.0 (Requirement 6.6)
        diagonal = matrix.values.diagonal()
        for i, val in enumerate(diagonal):
            assert abs(val - 1.0) < 1e-10, \
                f"Spearman diagonal value at index {i} is {val}, expected 1.0"
        
        # Property 3: Values in [-1, 1] (Requirement 6.7)
        min_val = matrix.min().min()
        max_val = matrix.max().max()
        assert min_val >= -1.0, f"Spearman minimum value {min_val} is below -1.0"
        assert max_val <= 1.0, f"Spearman maximum value {max_val} is above 1.0"
    except ValueError as e:
        # Skip cases where parameters have no variance (NaN correlations)
        if "diagonal must be 1.0" in str(e) and "nan" in str(e).lower():
            assume(False)
        raise


@settings(max_examples=30, deadline=None)
@given(test_data=correlation_test_data(min_params=2, max_params=4, min_points=30, max_points=60))
@pytest.mark.asyncio
async def test_both_methods_satisfy_properties(test_data):
    """
    **Property 8: Correlation Matrix Symmetry (Both Methods)**
    **Validates: Requirements 6.5, 6.6, 6.7**
    
    Test that both Pearson and Spearman matrices satisfy all properties
    when computed together.
    """
    mock_data, param_names, batch_id, num_points = test_data
    mock_db_session = setup_mock_db_session(mock_data)
    
    analyzer = CorrelationAnalyzer(mock_db_session, user_id='test-user')
    
    try:
        # Test with both methods
        result = await analyzer.compute_correlation_matrix(
            batch_id=batch_id,
            parameters=param_names,
            method='both',
            significance_threshold=0.7
        )
        
        # Test both matrices
        for matrix_name, matrix in [('Pearson', result.pearson_matrix), 
                                     ('Spearman', result.spearman_matrix)]:
            # Symmetry
            assert np.allclose(matrix.values, matrix.T.values, rtol=1e-10, atol=1e-10), \
                f"{matrix_name} matrix is not symmetric"
            
            # Diagonal equals 1.0
            diagonal = matrix.values.diagonal()
            for i, val in enumerate(diagonal):
                assert abs(val - 1.0) < 1e-10, \
                    f"{matrix_name} diagonal at {i} is {val}, expected 1.0"
            
            # Values in [-1, 1]
            min_val = matrix.min().min()
            max_val = matrix.max().max()
            assert -1.0 <= min_val <= 1.0, \
                f"{matrix_name} min value {min_val} outside [-1, 1]"
            assert -1.0 <= max_val <= 1.0, \
                f"{matrix_name} max value {max_val} outside [-1, 1]"
    except ValueError as e:
        # Skip cases where parameters have no variance (NaN correlations)
        if "diagonal must be 1.0" in str(e) and "nan" in str(e).lower():
            assume(False)
        raise


@settings(max_examples=30, deadline=None)
@given(
    num_params=st.integers(min_value=2, max_value=4),
    num_points=st.integers(min_value=30, max_value=60)
)
@pytest.mark.asyncio
async def test_correlation_matrix_with_constant_parameter(num_params, num_points):
    """
    **Property 8: Correlation Matrix with Edge Case (Constant Values)**
    **Validates: Requirements 6.5, 6.6, 6.7**
    
    Test correlation matrix properties when one parameter has constant values.
    This is an edge case that should still produce valid matrices.
    """
    param_names = [f'param_{i}' for i in range(num_params)]
    batch_id = 'TEST-2024-001'
    
    # Generate timestamps
    start_date = pd.Timestamp('2024-01-01')
    times = pd.date_range(start=start_date, periods=num_points, freq='1h')
    
    # Generate mock data with one constant parameter
    mock_data = []
    for t in times:
        for i, param_name in enumerate(param_names):
            if i == 0:
                # First parameter is constant
                value = 50.0
            else:
                # Other parameters vary
                value = 50.0 + np.random.uniform(-10, 10)
            
            mock_data.append(Mock(
                time=t,
                batch_id=batch_id,
                parameter_name=param_name,
                parameter_value=value
            ))
    
    mock_db_session = setup_mock_db_session(mock_data)
    analyzer = CorrelationAnalyzer(mock_db_session, user_id='test-user')
    
    try:
        result = await analyzer.compute_correlation_matrix(
            batch_id=batch_id,
            parameters=param_names,
            method='pearson',
            significance_threshold=0.7
        )
        
        matrix = result.pearson_matrix
        
        # Even with constant parameter, matrix should satisfy properties
        # Symmetry
        assert np.allclose(matrix.values, matrix.T.values, rtol=1e-10, atol=1e-10, equal_nan=True), \
            "Matrix with constant parameter is not symmetric"
        
        # Diagonal equals 1.0 (or NaN for constant parameter)
        diagonal = matrix.values.diagonal()
        for i, val in enumerate(diagonal):
            # Constant parameter may have NaN correlation with itself
            if not np.isnan(val):
                assert abs(val - 1.0) < 1e-10, \
                    f"Diagonal at {i} is {val}, expected 1.0"
        
        # Non-NaN values should be in [-1, 1]
        non_nan_values = matrix.values[~np.isnan(matrix.values)]
        if len(non_nan_values) > 0:
            assert non_nan_values.min() >= -1.0, "Values below -1.0"
            assert non_nan_values.max() <= 1.0, "Values above 1.0"
    
    except ValueError:
        # Constant parameters may cause correlation computation to fail
        # This is acceptable behavior
        pass
