"""Unit tests for CorrelationAnalyzer component."""

from datetime import datetime, timezone
from unittest.mock import AsyncMock, Mock

import numpy as np
import pandas as pd
import pytest

from src.modules.bioprocess.analytics.correlation import (
    CorrelationAnalyzer,
    CorrelationResult,
)
from src.modules.bioprocess.analytics.exceptions import (
    BatchNotFoundError,
    InsufficientDataError,
)
from src.models.bioprocess import ProcessData


def setup_async_mock_db(mock_db_session, mock_data):
    """Helper to setup async mock database session."""
    mock_result = Mock()
    mock_result.scalars.return_value.all.return_value = mock_data
    mock_db_session.execute = AsyncMock(return_value=mock_result)
    mock_db_session.flush = AsyncMock()
    mock_db_session.add = Mock()
    return mock_db_session


class TestComputeCorrelationMatrix:
    """Test correlation matrix computation."""
    
    @pytest.mark.asyncio
    async def test_pearson_correlation_with_known_data(self, mock_db_session):
        """Test Pearson correlation with known correlated data (Req 6.1, 6.2)."""
        # Create mock data with known correlation
        # pH and temperature perfectly correlated (r = 1.0)
        # DO negatively correlated with pH (r = -0.9)
        times = pd.date_range('2024-01-01', periods=50, freq='H')
        
        mock_data = []
        for i, t in enumerate(times):
            mock_data.extend([
                Mock(
                    time=t,
                    batch_id='TEST-001',
                    parameter_name='pH',
                    parameter_value=7.0 + i * 0.01
                ),
                Mock(
                    time=t,
                    batch_id='TEST-001',
                    parameter_name='temperature',
                    parameter_value=36.0 + i * 0.01
                ),
                Mock(
                    time=t,
                    batch_id='TEST-001',
                    parameter_name='DO',
                    parameter_value=50.0 - i * 0.1
                ),
            ])
        
        # Mock database query
        mock_result = Mock()
        mock_result.scalars.return_value.all.return_value = mock_data
        mock_db_session.execute = AsyncMock(return_value=mock_result)
        mock_db_session.flush = AsyncMock()
        mock_db_session.add = Mock()
        
        analyzer = CorrelationAnalyzer(mock_db_session, user_id='test-user')
        result = await analyzer.compute_correlation_matrix(
            batch_id='TEST-001',
            parameters=['pH', 'temperature', 'DO'],
            method='pearson',
            significance_threshold=0.7
        )
        
        assert isinstance(result, CorrelationResult)
        assert not result.pearson_matrix.empty
        assert result.spearman_matrix.empty  # Only Pearson requested
        
        # Check matrix properties
        assert result.pearson_matrix.shape == (3, 3)
        assert list(result.pearson_matrix.columns) == ['pH', 'temperature', 'DO']
        
        # Check diagonal is 1.0
        assert all(abs(result.pearson_matrix.iloc[i, i] - 1.0) < 1e-10 for i in range(3))
        
        # Check symmetry
        assert np.allclose(result.pearson_matrix.values, result.pearson_matrix.T.values)
        
        # Check pH-temperature correlation is high (positive)
        assert result.pearson_matrix.loc['pH', 'temperature'] > 0.95
        
        # Check pH-DO correlation is negative
        assert result.pearson_matrix.loc['pH', 'DO'] < -0.8
    
    @pytest.mark.asyncio
    async def test_spearman_correlation_with_monotonic_relationship(self, mock_db_session):
        """Test Spearman correlation with monotonic relationships (Req 6.3)."""
        # Create data with non-linear but monotonic relationship
        times = pd.date_range('2024-01-01', periods=50, freq='H')
        
        mock_data = []
        for i, t in enumerate(times):
            # Exponential relationship (monotonic but not linear)
            mock_data.extend([
                Mock(
                    time=t,
                    batch_id='TEST-001',
                    parameter_name='glucose',
                    parameter_value=10.0 * np.exp(-i * 0.05)
                ),
                Mock(
                    time=t,
                    batch_id='TEST-001',
                    parameter_name='VCD',
                    parameter_value=2.0 * (1 - np.exp(-i * 0.05))
                ),
            ])
        
        setup_async_mock_db(mock_db_session, mock_data)
        
        analyzer = CorrelationAnalyzer(mock_db_session, user_id='test-user')
        result = await analyzer.compute_correlation_matrix(
            batch_id='TEST-001',
            parameters=['glucose', 'VCD'],
            method='spearman',
            significance_threshold=0.7
        )
        
        assert not result.spearman_matrix.empty
        assert result.pearson_matrix.empty  # Only Spearman requested
        
        # Spearman should detect strong negative monotonic relationship
        assert result.spearman_matrix.loc['glucose', 'VCD'] < -0.9
    
    @pytest.mark.asyncio
    async def test_both_correlation_methods(self, mock_db_session):
        """Test computing both Pearson and Spearman matrices (Req 6.4)."""
        times = pd.date_range('2024-01-01', periods=50, freq='H')
        
        mock_data = []
        for i, t in enumerate(times):
            mock_data.extend([
                Mock(time=t, batch_id='TEST-001', parameter_name='pH', parameter_value=7.0 + i * 0.01),
                Mock(time=t, batch_id='TEST-001', parameter_name='DO', parameter_value=40.0 + i * 0.1),
            ])
        
        setup_async_mock_db(mock_db_session, mock_data)
        
        analyzer = CorrelationAnalyzer(mock_db_session, user_id='test-user')
        result = await analyzer.compute_correlation_matrix(
            batch_id='TEST-001',
            parameters=['pH', 'DO'],
            method='both',
            significance_threshold=0.7
        )
        
        # Both matrices should be populated
        assert not result.pearson_matrix.empty
        assert not result.spearman_matrix.empty
        assert result.pearson_matrix.shape == (2, 2)
        assert result.spearman_matrix.shape == (2, 2)
    
    @pytest.mark.asyncio
    async def test_matrix_symmetry(self, mock_db_session):
        """Test correlation matrix is symmetric (Req 6.5)."""
        times = pd.date_range('2024-01-01', periods=50, freq='H')
        
        mock_data = []
        for i, t in enumerate(times):
            mock_data.extend([
                Mock(time=t, batch_id='TEST-001', parameter_name='pH', parameter_value=7.0 + np.random.normal(0, 0.1)),
                Mock(time=t, batch_id='TEST-001', parameter_name='DO', parameter_value=40.0 + np.random.normal(0, 2)),
                Mock(time=t, batch_id='TEST-001', parameter_name='temp', parameter_value=37.0 + np.random.normal(0, 0.1)),
            ])
        
        setup_async_mock_db(mock_db_session, mock_data)
        
        analyzer = CorrelationAnalyzer(mock_db_session, user_id='test-user')
        result = await analyzer.compute_correlation_matrix(
            batch_id='TEST-001',
            parameters=['pH', 'DO', 'temp'],
            method='pearson',
            significance_threshold=0.7
        )
        
        # Check symmetry: matrix[i,j] == matrix[j,i]
        matrix = result.pearson_matrix
        for i in range(len(matrix)):
            for j in range(len(matrix)):
                assert abs(matrix.iloc[i, j] - matrix.iloc[j, i]) < 1e-10
    
    @pytest.mark.asyncio
    async def test_diagonal_equals_one(self, mock_db_session):
        """Test correlation matrix diagonal values equal 1.0 (Req 6.6)."""
        times = pd.date_range('2024-01-01', periods=50, freq='H')
        
        mock_data = []
        for i, t in enumerate(times):
            mock_data.extend([
                Mock(time=t, batch_id='TEST-001', parameter_name='pH', parameter_value=7.0 + i * 0.01),
                Mock(time=t, batch_id='TEST-001', parameter_name='DO', parameter_value=40.0 + i * 0.1),
            ])
        
        setup_async_mock_db(mock_db_session, mock_data)
        
        analyzer = CorrelationAnalyzer(mock_db_session, user_id='test-user')
        result = await analyzer.compute_correlation_matrix(
            batch_id='TEST-001',
            parameters=['pH', 'DO'],
            method='pearson',
            significance_threshold=0.7
        )
        
        # Check diagonal values
        matrix = result.pearson_matrix
        for i in range(len(matrix)):
            assert abs(matrix.iloc[i, i] - 1.0) < 1e-10
    
    @pytest.mark.asyncio
    async def test_values_in_range_minus_one_to_one(self, mock_db_session):
        """Test all correlation values in range [-1, 1] (Req 6.7)."""
        times = pd.date_range('2024-01-01', periods=50, freq='H')
        
        np.random.seed(42)
        mock_data = []
        for i, t in enumerate(times):
            mock_data.extend([
                Mock(time=t, batch_id='TEST-001', parameter_name='pH', parameter_value=7.0 + np.random.normal(0, 0.1)),
                Mock(time=t, batch_id='TEST-001', parameter_name='DO', parameter_value=40.0 + np.random.normal(0, 2)),
                Mock(time=t, batch_id='TEST-001', parameter_name='temp', parameter_value=37.0 + np.random.normal(0, 0.1)),
            ])
        
        setup_async_mock_db(mock_db_session, mock_data)
        
        analyzer = CorrelationAnalyzer(mock_db_session, user_id='test-user')
        result = await analyzer.compute_correlation_matrix(
            batch_id='TEST-001',
            parameters=['pH', 'DO', 'temp'],
            method='pearson',
            significance_threshold=0.7
        )
        
        # Check all values in [-1, 1]
        matrix = result.pearson_matrix
        assert matrix.min().min() >= -1.0
        assert matrix.max().max() <= 1.0
    
    @pytest.mark.asyncio
    async def test_significance_threshold_filtering(self, mock_db_session):
        """Test significance threshold filtering (Req 6.8)."""
        times = pd.date_range('2024-01-01', periods=50, freq='H')
        
        mock_data = []
        for i, t in enumerate(times):
            # Create strong correlation between pH and temp
            # Weak correlation between pH and DO
            mock_data.extend([
                Mock(time=t, batch_id='TEST-001', parameter_name='pH', parameter_value=7.0 + i * 0.01),
                Mock(time=t, batch_id='TEST-001', parameter_name='temp', parameter_value=36.0 + i * 0.01),
                Mock(time=t, batch_id='TEST-001', parameter_name='DO', parameter_value=40.0 + np.random.normal(0, 5)),
            ])
        
        setup_async_mock_db(mock_db_session, mock_data)
        
        analyzer = CorrelationAnalyzer(mock_db_session, user_id='test-user')
        result = await analyzer.compute_correlation_matrix(
            batch_id='TEST-001',
            parameters=['pH', 'temp', 'DO'],
            method='pearson',
            significance_threshold=0.7
        )
        
        # Should only include correlations with |r| > 0.7
        for param1, param2, corr in result.significant_correlations:
            assert abs(corr) > 0.7
        
        # pH-temp should be in significant correlations
        sig_pairs = [(p1, p2) for p1, p2, _ in result.significant_correlations]
        assert ('pH', 'temp') in sig_pairs or ('temp', 'pH') in sig_pairs
    
    @pytest.mark.asyncio
    async def test_batch_not_found_error(self, mock_db_session):
        """Test error handling for non-existent batch (Req 9.7)."""
        # Mock empty result
        mock_result = Mock()
        mock_result.scalars.return_value.all.return_value = []
        mock_db_session.execute = AsyncMock(return_value=mock_result)
        
        analyzer = CorrelationAnalyzer(mock_db_session, user_id='test-user')
        
        with pytest.raises(BatchNotFoundError) as exc_info:
            await analyzer.compute_correlation_matrix(
                batch_id='NONEXISTENT',
                parameters=['pH', 'DO'],
                method='pearson'
            )
        
        assert 'NONEXISTENT' in str(exc_info.value)
    
    @pytest.mark.asyncio
    async def test_insufficient_data_error(self, mock_db_session):
        """Test error handling for insufficient data points (Req 6.1, 9.8)."""
        # Create only 20 data points (need 30 minimum)
        times = pd.date_range('2024-01-01', periods=20, freq='H')
        
        mock_data = []
        for i, t in enumerate(times):
            mock_data.extend([
                Mock(time=t, batch_id='TEST-001', parameter_name='pH', parameter_value=7.0),
                Mock(time=t, batch_id='TEST-001', parameter_name='DO', parameter_value=40.0),
            ])
        
        mock_result = Mock()
        mock_result.scalars.return_value.all.return_value = mock_data
        mock_db_session.execute = AsyncMock(return_value=mock_result)
        
        analyzer = CorrelationAnalyzer(mock_db_session, user_id='test-user')
        
        with pytest.raises(InsufficientDataError) as exc_info:
            await analyzer.compute_correlation_matrix(
                batch_id='TEST-001',
                parameters=['pH', 'DO'],
                method='pearson'
            )
        
        assert 'Correlation analysis' in str(exc_info.value)
        assert '30' in str(exc_info.value)
        assert '20' in str(exc_info.value)
    
    @pytest.mark.asyncio
    async def test_fewer_than_two_parameters_error(self, mock_db_session):
        """Test error handling for fewer than 2 parameters."""
        analyzer = CorrelationAnalyzer(mock_db_session, user_id='test-user')
        
        with pytest.raises(ValueError, match="At least 2 parameters required"):
            await analyzer.compute_correlation_matrix(
                batch_id='TEST-001',
                parameters=['pH'],  # Only 1 parameter
                method='pearson'
            )
    
    @pytest.mark.asyncio
    async def test_invalid_significance_threshold(self, mock_db_session):
        """Test error handling for invalid significance threshold."""
        analyzer = CorrelationAnalyzer(mock_db_session, user_id='test-user')
        
        with pytest.raises(ValueError, match="Significance threshold must be in"):
            await analyzer.compute_correlation_matrix(
                batch_id='TEST-001',
                parameters=['pH', 'DO'],
                method='pearson',
                significance_threshold=1.5  # Invalid: > 1.0
            )
    
    @pytest.mark.asyncio
    async def test_missing_parameter_in_batch_data(self, mock_db_session):
        """Test error handling when requested parameter not in batch data."""
        times = pd.date_range('2024-01-01', periods=50, freq='H')
        
        # Only provide pH data, not DO
        mock_data = []
        for i, t in enumerate(times):
            mock_data.append(
                Mock(time=t, batch_id='TEST-001', parameter_name='pH', parameter_value=7.0)
            )
        
        mock_result = Mock()
        mock_result.scalars.return_value.all.return_value = mock_data
        mock_db_session.execute = AsyncMock(return_value=mock_result)
        
        analyzer = CorrelationAnalyzer(mock_db_session, user_id='test-user')
        
        with pytest.raises(ValueError, match="Parameters not found in batch data"):
            await analyzer.compute_correlation_matrix(
                batch_id='TEST-001',
                parameters=['pH', 'DO'],  # DO not in data
                method='pearson'
            )
    
    @pytest.mark.asyncio
    async def test_audit_logging(self, mock_db_session):
        """Test audit logging for correlation operations (Req 6.10)."""
        times = pd.date_range('2024-01-01', periods=50, freq='H')
        
        mock_data = []
        for i, t in enumerate(times):
            mock_data.extend([
                Mock(time=t, batch_id='TEST-001', parameter_name='pH', parameter_value=7.0 + i * 0.01),
                Mock(time=t, batch_id='TEST-001', parameter_name='DO', parameter_value=40.0 + i * 0.1),
            ])
        
        setup_async_mock_db(mock_db_session, mock_data)
        
        analyzer = CorrelationAnalyzer(mock_db_session, user_id='test-user')
        await analyzer.compute_correlation_matrix(
            batch_id='TEST-001',
            parameters=['pH', 'DO'],
            method='pearson',
            significance_threshold=0.7
        )
        
        # Verify audit log was called (through log_audit_event)
        # The mock_db_session should have been used to add audit entry
        assert mock_db_session.add.called


class TestIdentifyQualityDrivers:
    """Test quality driver identification."""
    
    @pytest.mark.asyncio
    async def test_fewer_than_two_batches_error(self, mock_db_session):
        """Test error handling for fewer than 2 batches (Req 6.9)."""
        analyzer = CorrelationAnalyzer(mock_db_session, user_id='test-user')
        
        with pytest.raises(ValueError, match="At least 2 batches required"):
            await analyzer.identify_quality_drivers(
                batch_ids=['BATCH-001'],  # Only 1 batch
                quality_metric='final_titer_g_l'
            )
    
    @pytest.mark.asyncio
    async def test_correlation_with_quality_metrics(self, mock_db_session):
        """Test correlation between process parameters and quality metrics (Req 6.9, 6.10)."""
        from src.models.bioprocess import Batch
        
        # Create mock batches with quality metrics
        mock_batches = [
            Mock(batch_id='BATCH-001', final_titer_g_l=3.0, final_viability_pct=80.0),
            Mock(batch_id='BATCH-002', final_titer_g_l=3.5, final_viability_pct=85.0),
            Mock(batch_id='BATCH-003', final_titer_g_l=4.0, final_viability_pct=90.0),
        ]
        
        # Create mock process data
        # pH increases with titer (strong positive correlation)
        # DO decreases with titer (strong negative correlation)
        # temp has weak correlation
        mock_process_data = []
        for i, batch in enumerate(mock_batches):
            # pH data (positively correlated with titer)
            for _ in range(10):
                mock_process_data.append(Mock(
                    batch_id=batch.batch_id,
                    parameter_name='pH',
                    parameter_value=7.0 + i * 0.1
                ))
            # DO data (negatively correlated with titer)
            for _ in range(10):
                mock_process_data.append(Mock(
                    batch_id=batch.batch_id,
                    parameter_name='DO',
                    parameter_value=50.0 - i * 5.0
                ))
            # Temperature data (weak correlation)
            for _ in range(10):
                mock_process_data.append(Mock(
                    batch_id=batch.batch_id,
                    parameter_name='temperature',
                    parameter_value=37.0 + np.random.normal(0, 0.1)
                ))
        
        # Setup mock database responses
        async def mock_execute(query):
            mock_result = Mock()
            # Determine what query is being executed based on call count
            if not hasattr(mock_execute, 'call_count'):
                mock_execute.call_count = 0
            mock_execute.call_count += 1
            
            if mock_execute.call_count == 1:
                # First call: batch query
                mock_result.scalars.return_value.all.return_value = mock_batches
            elif mock_execute.call_count == 2:
                # Second call: parameter names query
                mock_result.all.return_value = [('pH',), ('DO',), ('temperature',)]
            else:
                # Subsequent calls: process data queries
                param_name = ['pH', 'DO', 'temperature'][(mock_execute.call_count - 3) % 3]
                filtered_data = [p for p in mock_process_data if p.parameter_name == param_name]
                mock_result.scalars.return_value.all.return_value = filtered_data
            
            return mock_result
        
        mock_db_session.execute = AsyncMock(side_effect=mock_execute)
        mock_db_session.flush = AsyncMock()
        mock_db_session.add = Mock()
        
        analyzer = CorrelationAnalyzer(mock_db_session, user_id='test-user')
        
        result = await analyzer.identify_quality_drivers(
            batch_ids=['BATCH-001', 'BATCH-002', 'BATCH-003'],
            quality_metric='final_titer_g_l',
            min_correlation=0.5
        )
        
        # Verify result is a dict
        assert isinstance(result, dict)
        
        # Should have correlations for pH and DO (above threshold)
        # Temperature should be filtered out (below threshold)
        assert 'pH' in result
        assert 'DO' in result
        
        # pH should have positive correlation with titer
        assert result['pH'] > 0.5
        
        # DO should have negative correlation with titer
        assert result['DO'] < -0.5
        
        # Results should be sorted by absolute correlation value
        correlations = list(result.values())
        abs_correlations = [abs(c) for c in correlations]
        assert abs_correlations == sorted(abs_correlations, reverse=True)
    
    @pytest.mark.asyncio
    async def test_minimum_correlation_threshold_filtering(self, mock_db_session):
        """Test that results are filtered by minimum correlation threshold (Req 6.9)."""
        from src.models.bioprocess import Batch
        
        # Create mock batches
        mock_batches = [
            Mock(batch_id='BATCH-001', final_titer_g_l=3.0),
            Mock(batch_id='BATCH-002', final_titer_g_l=3.5),
            Mock(batch_id='BATCH-003', final_titer_g_l=4.0),
        ]
        
        # Create mock process data with weak correlation
        mock_process_data = []
        for i, batch in enumerate(mock_batches):
            for _ in range(10):
                # Random data with weak correlation
                mock_process_data.append(Mock(
                    batch_id=batch.batch_id,
                    parameter_name='pH',
                    parameter_value=7.0 + np.random.normal(0, 0.5)
                ))
        
        # Setup mock database responses
        async def mock_execute(query):
            mock_result = Mock()
            if not hasattr(mock_execute, 'call_count'):
                mock_execute.call_count = 0
            mock_execute.call_count += 1
            
            if mock_execute.call_count == 1:
                mock_result.scalars.return_value.all.return_value = mock_batches
            elif mock_execute.call_count == 2:
                mock_result.all.return_value = [('pH',)]
            else:
                mock_result.scalars.return_value.all.return_value = mock_process_data
            
            return mock_result
        
        mock_db_session.execute = AsyncMock(side_effect=mock_execute)
        mock_db_session.flush = AsyncMock()
        mock_db_session.add = Mock()
        
        analyzer = CorrelationAnalyzer(mock_db_session, user_id='test-user')
        
        # Use high threshold - should filter out weak correlations
        result = await analyzer.identify_quality_drivers(
            batch_ids=['BATCH-001', 'BATCH-002', 'BATCH-003'],
            quality_metric='final_titer_g_l',
            min_correlation=0.9  # Very high threshold
        )
        
        # Should return empty dict since correlation is weak
        assert isinstance(result, dict)
        # Weak random correlation should be filtered out
        assert len(result) == 0 or all(abs(v) >= 0.9 for v in result.values())
    
    @pytest.mark.asyncio
    async def test_sorted_by_absolute_correlation_value(self, mock_db_session):
        """Test that results are sorted by absolute correlation value (Req 6.9)."""
        from src.models.bioprocess import Batch
        
        # Create mock batches
        mock_batches = [
            Mock(batch_id='BATCH-001', final_titer_g_l=3.0),
            Mock(batch_id='BATCH-002', final_titer_g_l=3.5),
            Mock(batch_id='BATCH-003', final_titer_g_l=4.0),
        ]
        
        # Create mock process data with different correlation strengths
        mock_process_data = []
        for i, batch in enumerate(mock_batches):
            # Strong positive correlation
            for _ in range(10):
                mock_process_data.append(Mock(
                    batch_id=batch.batch_id,
                    parameter_name='pH',
                    parameter_value=7.0 + i * 0.2
                ))
            # Moderate negative correlation
            for _ in range(10):
                mock_process_data.append(Mock(
                    batch_id=batch.batch_id,
                    parameter_name='DO',
                    parameter_value=50.0 - i * 3.0
                ))
            # Weak positive correlation
            for _ in range(10):
                mock_process_data.append(Mock(
                    batch_id=batch.batch_id,
                    parameter_name='glucose',
                    parameter_value=10.0 + i * 0.5
                ))
        
        # Setup mock database responses
        async def mock_execute(query):
            mock_result = Mock()
            if not hasattr(mock_execute, 'call_count'):
                mock_execute.call_count = 0
            mock_execute.call_count += 1
            
            if mock_execute.call_count == 1:
                mock_result.scalars.return_value.all.return_value = mock_batches
            elif mock_execute.call_count == 2:
                mock_result.all.return_value = [('pH',), ('DO',), ('glucose',)]
            else:
                param_name = ['pH', 'DO', 'glucose'][(mock_execute.call_count - 3) % 3]
                filtered_data = [p for p in mock_process_data if p.parameter_name == param_name]
                mock_result.scalars.return_value.all.return_value = filtered_data
            
            return mock_result
        
        mock_db_session.execute = AsyncMock(side_effect=mock_execute)
        mock_db_session.flush = AsyncMock()
        mock_db_session.add = Mock()
        
        analyzer = CorrelationAnalyzer(mock_db_session, user_id='test-user')
        
        result = await analyzer.identify_quality_drivers(
            batch_ids=['BATCH-001', 'BATCH-002', 'BATCH-003'],
            quality_metric='final_titer_g_l',
            min_correlation=0.5
        )
        
        # Verify sorting by absolute value
        correlations = list(result.values())
        abs_correlations = [abs(c) for c in correlations]
        assert abs_correlations == sorted(abs_correlations, reverse=True), \
            "Results should be sorted by absolute correlation value (descending)"
    
    @pytest.mark.asyncio
    async def test_audit_logging_for_quality_drivers(self, mock_db_session):
        """Test audit logging for quality driver identification (Req 6.10)."""
        from src.models.bioprocess import Batch
        
        # Create minimal mock data
        mock_batches = [
            Mock(batch_id='BATCH-001', final_titer_g_l=3.0),
            Mock(batch_id='BATCH-002', final_titer_g_l=3.5),
        ]
        
        # Setup mock database responses
        async def mock_execute(query):
            mock_result = Mock()
            if not hasattr(mock_execute, 'call_count'):
                mock_execute.call_count = 0
            mock_execute.call_count += 1
            
            if mock_execute.call_count == 1:
                mock_result.scalars.return_value.all.return_value = mock_batches
            elif mock_execute.call_count == 2:
                mock_result.all.return_value = [('pH',)]
            else:
                mock_result.scalars.return_value.all.return_value = []
            
            return mock_result
        
        mock_db_session.execute = AsyncMock(side_effect=mock_execute)
        mock_db_session.flush = AsyncMock()
        mock_db_session.add = Mock()
        
        analyzer = CorrelationAnalyzer(mock_db_session, user_id='test-user')
        
        result = await analyzer.identify_quality_drivers(
            batch_ids=['BATCH-001', 'BATCH-002'],
            quality_metric='final_titer_g_l',
            min_correlation=0.5
        )
        
        # Verify result is a dict
        assert isinstance(result, dict)
        
        # Verify audit log was called
        assert mock_db_session.add.called


class TestCorrelationResultDataclass:
    """Test CorrelationResult dataclass."""
    
    def test_correlation_result_creation(self):
        """Test creating CorrelationResult instance."""
        pearson = pd.DataFrame([[1.0, 0.8], [0.8, 1.0]], columns=['pH', 'DO'], index=['pH', 'DO'])
        spearman = pd.DataFrame([[1.0, 0.75], [0.75, 1.0]], columns=['pH', 'DO'], index=['pH', 'DO'])
        
        result = CorrelationResult(
            pearson_matrix=pearson,
            spearman_matrix=spearman,
            significant_correlations=[('pH', 'DO', 0.8)],
            quality_correlations={'pH': 0.6, 'DO': 0.4},
            timestamp=datetime.now(timezone.utc).isoformat()
        )
        
        assert result.pearson_matrix.shape == (2, 2)
        assert result.spearman_matrix.shape == (2, 2)
        assert len(result.significant_correlations) == 1
        assert 'pH' in result.quality_correlations
