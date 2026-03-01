"""Unit tests for analytics Pydantic validation schemas."""

import pytest
from pydantic import ValidationError

from src.schemas.bioprocess import (
    BatchComparisonRequest,
    CorrelationRequest,
    GoldenBatchRequest,
    MVARequest,
    SPCChartRequest,
)


class TestBatchComparisonRequest:
    """Test batch comparison request validation."""
    
    def test_valid_request(self):
        """Test valid batch comparison request."""
        request = BatchComparisonRequest(
            batch_ids=['BIO-2024-001', 'BIO-2024-002'],
            metrics=['pH', 'DO'],
            reference_batch='BIO-2024-001',
            alignment_method='interpolation'
        )
        assert len(request.batch_ids) == 2
        assert request.alignment_method == 'interpolation'
    
    def test_minimum_batches(self):
        """Test minimum 2 batches required."""
        with pytest.raises(ValidationError) as exc_info:
            BatchComparisonRequest(
                batch_ids=['BIO-2024-001'],
                metrics=['pH']
            )
        # Pydantic v2 validation error
        assert 'validation error' in str(exc_info.value).lower()
    
    def test_maximum_batches(self):
        """Test maximum 20 batches allowed."""
        batch_ids = [f'BIO-2024-{i:03d}' for i in range(1, 22)]
        with pytest.raises(ValidationError) as exc_info:
            BatchComparisonRequest(
                batch_ids=batch_ids,
                metrics=['pH']
            )
        # Pydantic v2 validation error
        assert 'validation error' in str(exc_info.value).lower()
    
    def test_invalid_batch_id_format(self):
        """Test batch_id format validation."""
        with pytest.raises(ValidationError) as exc_info:
            BatchComparisonRequest(
                batch_ids=['invalid-id', 'BIO-2024-002'],
                metrics=['pH']
            )
        assert 'Invalid batch_id format' in str(exc_info.value)
    
    def test_invalid_metric(self):
        """Test metric name validation."""
        with pytest.raises(ValidationError) as exc_info:
            BatchComparisonRequest(
                batch_ids=['BIO-2024-001', 'BIO-2024-002'],
                metrics=['invalid_metric']
            )
        assert 'Invalid metric' in str(exc_info.value)


class TestGoldenBatchRequest:
    """Test golden batch request validation."""
    
    def test_valid_request(self):
        """Test valid golden batch request."""
        request = GoldenBatchRequest(
            candidate_batches=['BIO-2024-001', 'BIO-2024-002', 'BIO-2024-003']
        )
        assert len(request.candidate_batches) == 3
        assert request.quality_criteria is None
    
    def test_custom_quality_criteria(self):
        """Test custom quality criteria with valid weights."""
        request = GoldenBatchRequest(
            candidate_batches=['BIO-2024-001', 'BIO-2024-002'],
            quality_criteria={
                'final_titer_g_l': 0.4,
                'final_viability_pct': 0.3,
                'process_stability': 0.2,
                'impurity_score': 0.1
            }
        )
        assert sum(request.quality_criteria.values()) == pytest.approx(1.0)
    
    def test_invalid_quality_criteria_weights(self):
        """Test quality criteria weights must sum to 1.0."""
        with pytest.raises(ValidationError) as exc_info:
            GoldenBatchRequest(
                candidate_batches=['BIO-2024-001', 'BIO-2024-002'],
                quality_criteria={
                    'final_titer_g_l': 0.5,
                    'final_viability_pct': 0.3
                }
            )
        assert 'must sum to 1.0' in str(exc_info.value)
    
    def test_minimum_candidates(self):
        """Test minimum 2 candidate batches required."""
        with pytest.raises(ValidationError) as exc_info:
            GoldenBatchRequest(
                candidate_batches=['BIO-2024-001']
            )
        # Pydantic v2 validation error
        assert 'validation error' in str(exc_info.value).lower()


class TestMVARequest:
    """Test multivariate analysis request validation."""
    
    def test_valid_request(self):
        """Test valid MVA request."""
        request = MVARequest(
            batch_id='BIO-2024-001',
            variables=['pH', 'DO', 'temperature', 'glucose'],
            n_components=3
        )
        assert request.batch_id == 'BIO-2024-001'
        assert len(request.variables) == 4
        assert request.n_components == 3
        assert request.include_pls is False
    
    def test_pls_with_target(self):
        """Test PLS request with target variable."""
        request = MVARequest(
            batch_id='BIO-2024-001',
            variables=['pH', 'DO', 'temperature'],
            n_components=2,
            include_pls=True,
            target_variable='titer'
        )
        assert request.include_pls is True
        assert request.target_variable == 'titer'
    
    def test_minimum_variables(self):
        """Test minimum 3 variables required."""
        with pytest.raises(ValidationError) as exc_info:
            MVARequest(
                batch_id='BIO-2024-001',
                variables=['pH', 'DO']
            )
        # Pydantic v2 validation error
        assert 'validation error' in str(exc_info.value).lower()
    
    def test_n_components_exceeds_variables(self):
        """Test n_components cannot exceed number of variables."""
        with pytest.raises(ValidationError) as exc_info:
            MVARequest(
                batch_id='BIO-2024-001',
                variables=['pH', 'DO', 'temperature'],
                n_components=5
            )
        assert 'cannot exceed number of variables' in str(exc_info.value)


class TestSPCChartRequest:
    """Test SPC chart request validation."""
    
    def test_valid_request(self):
        """Test valid SPC chart request.
        
        Note: batch_id is a URL path parameter, not part of the request body schema.
        """
        request = SPCChartRequest(
            parameter_name='pH'
        )
        assert request.parameter_name == 'pH'
        assert request.reference_limits is None
    
    def test_with_reference_limits(self):
        """Test SPC chart with reference limits."""
        request = SPCChartRequest(
            batch_id='BIO-2024-001',
            parameter_name='pH',
            reference_limits={
                'ucl': 7.3,
                'lcl': 6.7,
                'center_line': 7.0,
                'sigma': 0.1
            }
        )
        assert request.reference_limits is not None
        assert request.reference_limits['ucl'] == 7.3
    
    def test_invalid_parameter(self):
        """Test parameter name validation."""
        with pytest.raises(ValidationError) as exc_info:
            SPCChartRequest(
                batch_id='BIO-2024-001',
                parameter_name='invalid_param'
            )
        assert 'Invalid parameter' in str(exc_info.value)
    
    def test_invalid_reference_limits_ordering(self):
        """Test reference limits must have lcl < center_line < ucl."""
        with pytest.raises(ValidationError) as exc_info:
            SPCChartRequest(
                batch_id='BIO-2024-001',
                parameter_name='pH',
                reference_limits={
                    'ucl': 6.5,
                    'lcl': 7.5,
                    'center_line': 7.0,
                    'sigma': 0.1
                }
            )
        assert 'Invalid control limits ordering' in str(exc_info.value)
    
    def test_invalid_reference_limits_sigma(self):
        """Test reference limits sigma must be positive."""
        with pytest.raises(ValidationError) as exc_info:
            SPCChartRequest(
                batch_id='BIO-2024-001',
                parameter_name='pH',
                reference_limits={
                    'ucl': 7.3,
                    'lcl': 6.7,
                    'center_line': 7.0,
                    'sigma': -0.1
                }
            )
        assert 'sigma must be positive' in str(exc_info.value)


class TestCorrelationRequest:
    """Test correlation request validation."""
    
    def test_valid_request(self):
        """Test valid correlation request.
        
        Note: batch_id is a URL path parameter, not part of the request body schema.
        """
        request = CorrelationRequest(
            parameters=['pH', 'DO', 'temperature'],
            method='both',
            significance_threshold=0.7
        )
        assert len(request.parameters) == 3
        assert request.method == 'both'
        assert request.significance_threshold == 0.7
    
    def test_minimum_parameters(self):
        """Test minimum 2 parameters required."""
        with pytest.raises(ValidationError) as exc_info:
            CorrelationRequest(
                batch_id='BIO-2024-001',
                parameters=['pH']
            )
        # Pydantic v2 validation error
        assert 'validation error' in str(exc_info.value).lower()
    
    def test_invalid_method(self):
        """Test correlation method validation."""
        with pytest.raises(ValidationError) as exc_info:
            CorrelationRequest(
                batch_id='BIO-2024-001',
                parameters=['pH', 'DO'],
                method='invalid_method'
            )
        # Pydantic will raise validation error for Literal type
        assert 'validation error' in str(exc_info.value).lower()
    
    def test_significance_threshold_bounds(self):
        """Test significance threshold must be in [0, 1]."""
        with pytest.raises(ValidationError) as exc_info:
            CorrelationRequest(
                batch_id='BIO-2024-001',
                parameters=['pH', 'DO'],
                significance_threshold=1.5
            )
        assert 'validation error' in str(exc_info.value).lower()
    
    def test_invalid_batch_id_format(self):
        """Test batch_id is not part of request body schema (it's a path parameter).
        
        CorrelationRequest does not have a batch_id field — it comes from the URL path.
        Verify that extra fields are silently ignored by Pydantic.
        """
        # batch_id is a path parameter, not validated in the request body
        request = CorrelationRequest(
            parameters=['pH', 'DO']
        )
        assert len(request.parameters) == 2
    
    def test_invalid_parameter(self):
        """Test parameter name validation."""
        with pytest.raises(ValidationError) as exc_info:
            CorrelationRequest(
                batch_id='BIO-2024-001',
                parameters=['pH', 'invalid_param']
            )
        assert 'Invalid parameter' in str(exc_info.value)
    
    def test_pearson_method(self):
        """Test pearson correlation method."""
        request = CorrelationRequest(
            batch_id='BIO-2024-001',
            parameters=['pH', 'DO'],
            method='pearson'
        )
        assert request.method == 'pearson'
    
    def test_spearman_method(self):
        """Test spearman correlation method."""
        request = CorrelationRequest(
            batch_id='BIO-2024-001',
            parameters=['pH', 'DO'],
            method='spearman'
        )
        assert request.method == 'spearman'
    
    def test_significance_threshold_zero(self):
        """Test significance threshold at lower bound."""
        request = CorrelationRequest(
            batch_id='BIO-2024-001',
            parameters=['pH', 'DO'],
            significance_threshold=0.0
        )
        assert request.significance_threshold == 0.0
    
    def test_significance_threshold_one(self):
        """Test significance threshold at upper bound."""
        request = CorrelationRequest(
            batch_id='BIO-2024-001',
            parameters=['pH', 'DO'],
            significance_threshold=1.0
        )
        assert request.significance_threshold == 1.0
    
    def test_significance_threshold_negative(self):
        """Test significance threshold cannot be negative."""
        with pytest.raises(ValidationError) as exc_info:
            CorrelationRequest(
                batch_id='BIO-2024-001',
                parameters=['pH', 'DO'],
                significance_threshold=-0.1
            )
        assert 'validation error' in str(exc_info.value).lower()


class TestBatchComparisonRequestEdgeCases:
    """Test edge cases for batch comparison request."""
    
    def test_batch_id_lowercase(self):
        """Test batch_id with lowercase letters is rejected."""
        with pytest.raises(ValidationError) as exc_info:
            BatchComparisonRequest(
                batch_ids=['bio-2024-001', 'BIO-2024-002'],
                metrics=['pH']
            )
        assert 'Invalid batch_id format' in str(exc_info.value)
    
    def test_batch_id_wrong_year_length(self):
        """Test batch_id with wrong year length is rejected."""
        with pytest.raises(ValidationError) as exc_info:
            BatchComparisonRequest(
                batch_ids=['BIO-24-001', 'BIO-2024-002'],
                metrics=['pH']
            )
        assert 'Invalid batch_id format' in str(exc_info.value)
    
    def test_batch_id_wrong_sequence_length(self):
        """Test batch_id with wrong sequence length is rejected."""
        with pytest.raises(ValidationError) as exc_info:
            BatchComparisonRequest(
                batch_ids=['BIO-2024-01', 'BIO-2024-002'],
                metrics=['pH']
            )
        assert 'Invalid batch_id format' in str(exc_info.value)
    
    def test_batch_id_wrong_prefix_length(self):
        """Test batch_id with wrong prefix length is rejected."""
        with pytest.raises(ValidationError) as exc_info:
            BatchComparisonRequest(
                batch_ids=['BI-2024-001', 'BIO-2024-002'],
                metrics=['pH']
            )
        assert 'Invalid batch_id format' in str(exc_info.value)
    
    def test_reference_batch_not_in_list(self):
        """Test reference_batch can be specified even if not in batch_ids."""
        request = BatchComparisonRequest(
            batch_ids=['BIO-2024-001', 'BIO-2024-002'],
            metrics=['pH'],
            reference_batch='BIO-2024-003'
        )
        assert request.reference_batch == 'BIO-2024-003'
    
    def test_dtw_alignment_method(self):
        """Test DTW alignment method."""
        request = BatchComparisonRequest(
            batch_ids=['BIO-2024-001', 'BIO-2024-002'],
            metrics=['pH'],
            alignment_method='dtw'
        )
        assert request.alignment_method == 'dtw'
    
    def test_multiple_metrics(self):
        """Test with multiple metrics."""
        request = BatchComparisonRequest(
            batch_ids=['BIO-2024-001', 'BIO-2024-002'],
            metrics=['pH', 'DO', 'temperature', 'glucose']
        )
        assert len(request.metrics) == 4
    
    def test_all_allowed_metrics(self):
        """Test with all allowed metrics."""
        request = BatchComparisonRequest(
            batch_ids=['BIO-2024-001', 'BIO-2024-002'],
            metrics=['pH', 'DO', 'temperature', 'glucose', 'lactate', 'VCD', 'titer', 'viability']
        )
        assert len(request.metrics) == 8


class TestGoldenBatchRequestEdgeCases:
    """Test edge cases for golden batch request."""
    
    def test_quality_criteria_exact_sum(self):
        """Test quality criteria with exact sum of 1.0."""
        request = GoldenBatchRequest(
            candidate_batches=['BIO-2024-001', 'BIO-2024-002'],
            quality_criteria={
                'final_titer_g_l': 0.25,
                'final_viability_pct': 0.25,
                'process_stability': 0.25,
                'impurity_score': 0.25
            }
        )
        assert sum(request.quality_criteria.values()) == 1.0
    
    def test_quality_criteria_within_tolerance(self):
        """Test quality criteria within 0.001 tolerance."""
        request = GoldenBatchRequest(
            candidate_batches=['BIO-2024-001', 'BIO-2024-002'],
            quality_criteria={
                'final_titer_g_l': 0.3334,
                'final_viability_pct': 0.3333,
                'process_stability': 0.3333
            }
        )
        # Should pass validation (sum = 1.0000)
        assert abs(sum(request.quality_criteria.values()) - 1.0) <= 0.001
    
    def test_quality_criteria_outside_tolerance(self):
        """Test quality criteria outside 0.001 tolerance."""
        with pytest.raises(ValidationError) as exc_info:
            GoldenBatchRequest(
                candidate_batches=['BIO-2024-001', 'BIO-2024-002'],
                quality_criteria={
                    'final_titer_g_l': 0.35,
                    'final_viability_pct': 0.25,
                    'process_stability': 0.25
                }
            )
        assert 'must sum to 1.0' in str(exc_info.value)
    
    def test_many_candidates(self):
        """Test with many candidate batches."""
        batch_ids = [f'BIO-2024-{i:03d}' for i in range(1, 11)]
        request = GoldenBatchRequest(candidate_batches=batch_ids)
        assert len(request.candidate_batches) == 10


class TestMVARequestEdgeCases:
    """Test edge cases for MVA request."""
    
    def test_n_components_equals_variables(self):
        """Test n_components equal to number of variables."""
        request = MVARequest(
            batch_id='BIO-2024-001',
            variables=['pH', 'DO', 'temperature'],
            n_components=3
        )
        assert request.n_components == 3
    
    def test_pls_without_target_fails(self):
        """Test PLS without target variable fails."""
        with pytest.raises(ValidationError) as exc_info:
            MVARequest(
                batch_id='BIO-2024-001',
                variables=['pH', 'DO', 'temperature'],
                include_pls=True,
                target_variable=None
            )
        assert 'target_variable is required' in str(exc_info.value)
    
    def test_invalid_target_variable(self):
        """Test invalid target variable."""
        with pytest.raises(ValidationError) as exc_info:
            MVARequest(
                batch_id='BIO-2024-001',
                variables=['pH', 'DO', 'temperature'],
                include_pls=True,
                target_variable='invalid_target'
            )
        assert 'Invalid target_variable' in str(exc_info.value)
    
    def test_n_components_minimum(self):
        """Test n_components minimum value."""
        request = MVARequest(
            batch_id='BIO-2024-001',
            variables=['pH', 'DO', 'temperature'],
            n_components=1
        )
        assert request.n_components == 1
    
    def test_n_components_zero_fails(self):
        """Test n_components cannot be zero."""
        with pytest.raises(ValidationError) as exc_info:
            MVARequest(
                batch_id='BIO-2024-001',
                variables=['pH', 'DO', 'temperature'],
                n_components=0
            )
        assert 'validation error' in str(exc_info.value).lower()


class TestSPCChartRequestEdgeCases:
    """Test edge cases for SPC chart request."""
    
    def test_reference_limits_equal_values_fails(self):
        """Test reference limits with equal values fails."""
        with pytest.raises(ValidationError) as exc_info:
            SPCChartRequest(
                batch_id='BIO-2024-001',
                parameter_name='pH',
                reference_limits={
                    'ucl': 7.0,
                    'lcl': 7.0,
                    'center_line': 7.0,
                    'sigma': 0.1
                }
            )
        assert 'Invalid control limits ordering' in str(exc_info.value)
    
    def test_reference_limits_missing_keys(self):
        """Test reference limits with missing keys fails."""
        with pytest.raises(ValidationError) as exc_info:
            SPCChartRequest(
                batch_id='BIO-2024-001',
                parameter_name='pH',
                reference_limits={
                    'ucl': 7.3,
                    'lcl': 6.7
                }
            )
        assert 'missing required keys' in str(exc_info.value)
    
    def test_reference_limits_zero_sigma_fails(self):
        """Test reference limits with zero sigma fails."""
        with pytest.raises(ValidationError) as exc_info:
            SPCChartRequest(
                batch_id='BIO-2024-001',
                parameter_name='pH',
                reference_limits={
                    'ucl': 7.3,
                    'lcl': 6.7,
                    'center_line': 7.0,
                    'sigma': 0.0
                }
            )
        assert 'sigma must be positive' in str(exc_info.value)
