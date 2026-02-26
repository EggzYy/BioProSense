"""Unit tests for BatchAnalyzer component.

Tests batch comparison, golden batch identification, multivariate analysis,
and deviation score calculation with mocked database queries.

**Validates: Requirements 1.1-1.10, 2.1-2.10, 3.1-3.10, 4.1-4.10**
"""

import pytest
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

from src.modules.bioprocess.analytics.batch_analyzer import (
    BatchAnalyzer,
    ComparisonResult,
    GoldenBatchResult,
    MVAResults,
)
from src.modules.bioprocess.analytics.exceptions import (
    BatchNotFoundError,
    InsufficientDataError,
    AlignmentError,
)
from src.models.bioprocess import Batch, ProcessData


@pytest.fixture
def mock_db_session():
    """Mock SQLAlchemy async session."""
    session = AsyncMock()
    return session


@pytest.fixture
def mock_audit_logger():
    """Mock audit logger."""
    logger = AsyncMock()
    logger.log = AsyncMock()
    return logger


@pytest.fixture
def batch_analyzer(mock_db_session, mock_audit_logger):
    """Create BatchAnalyzer instance with mocked dependencies."""
    return BatchAnalyzer(mock_db_session, mock_audit_logger)


@pytest.fixture
def sample_batch():
    """Create sample batch object."""
    batch = MagicMock(spec=Batch)
    batch.batch_id = "BIO-2024-001"
    batch.product = "mAb-001"
    batch.facility = "Site-A"
    batch.bioreactor_id = "BR-01"
    batch.scale_liters = 2000.0
    batch.final_titer_g_l = 5.2
    batch.final_viability_pct = 95.5
    batch.quality_status = "released"
    batch.start_date = datetime(2024, 1, 1)
    batch.end_date = datetime(2024, 1, 15)
    return batch


@pytest.fixture
def sample_process_data():
    """Create sample process data points."""
    base_time = datetime(2024, 1, 1)
    data_points = []
    
    for i in range(100):
        time = base_time + timedelta(hours=i)
        
        # pH data
        dp_ph = MagicMock(spec=ProcessData)
        dp_ph.time = time
        dp_ph.batch_id = "BIO-2024-001"
        dp_ph.parameter_name = "pH"
        dp_ph.parameter_value = 7.0 + np.random.normal(0, 0.05)
        dp_ph.unit = "pH"
        data_points.append(dp_ph)
        
        # DO data
        dp_do = MagicMock(spec=ProcessData)
        dp_do.time = time
        dp_do.batch_id = "BIO-2024-001"
        dp_do.parameter_name = "DO"
        dp_do.parameter_value = 50.0 + np.random.normal(0, 2.0)
        dp_do.unit = "%"
        data_points.append(dp_do)
        
        # Temperature data
        dp_temp = MagicMock(spec=ProcessData)
        dp_temp.time = time
        dp_temp.batch_id = "BIO-2024-001"
        dp_temp.parameter_name = "temperature"
        dp_temp.parameter_value = 37.0 + np.random.normal(0, 0.2)
        dp_temp.unit = "C"
        data_points.append(dp_temp)
    
    return data_points


class TestBatchComparison:
    """Test batch comparison functionality."""
    
    @pytest.mark.asyncio
    async def test_compare_batches_with_2_batches(
        self, batch_analyzer, mock_db_session, sample_batch, sample_process_data
    ):
        """Test batch comparison with minimum 2 batches."""
        # Setup mocks
        mock_db_session.get = AsyncMock(return_value=sample_batch)
        
        # Mock query results
        mock_result = AsyncMock()
        mock_result.scalars = MagicMock(return_value=MagicMock(all=MagicMock(return_value=sample_process_data[:100])))
        mock_db_session.execute = AsyncMock(return_value=mock_result)
        
        # Execute
        result = await batch_analyzer.compare_batches(
            batch_ids=["BIO-2024-001", "BIO-2024-002"],
            metrics=["pH", "DO"],
            alignment_method='interpolation'
        )
        
        # Verify
        assert isinstance(result, ComparisonResult)
        assert result.reference_batch == "BIO-2024-001"
        assert len(result.deviation_scores) == 2
        assert result.deviation_scores["BIO-2024-001"] == 0.0  # Self-comparison
        assert result.alignment_method == 'interpolation'
        assert result.aligned_data is not None
    
    @pytest.mark.asyncio
    async def test_compare_batches_with_5_batches(
        self, batch_analyzer, mock_db_session, sample_batch, sample_process_data
    ):
        """Test batch comparison with 5 batches."""
        # Setup mocks
        mock_db_session.get = AsyncMock(return_value=sample_batch)
        mock_result = AsyncMock()
        mock_result.scalars = MagicMock(return_value=MagicMock(all=MagicMock(return_value=sample_process_data[:100])))
        mock_db_session.execute = AsyncMock(return_value=mock_result)
        
        # Execute
        batch_ids = [f"BIO-2024-{i:03d}" for i in range(1, 6)]
        result = await batch_analyzer.compare_batches(
            batch_ids=batch_ids,
            metrics=["pH", "DO", "temperature"],
            alignment_method='interpolation'
        )
        
        # Verify
        assert len(result.deviation_scores) == 5
        assert result.reference_batch == "BIO-2024-001"
        assert all(score >= 0 for score in result.deviation_scores.values())
    
    @pytest.mark.asyncio
    async def test_compare_batches_with_20_batches(
        self, batch_analyzer, mock_db_session, sample_batch, sample_process_data
    ):
        """Test batch comparison with maximum 20 batches."""
        # Setup mocks
        mock_db_session.get = AsyncMock(return_value=sample_batch)
        mock_result = AsyncMock()
        mock_result.scalars = MagicMock(return_value=MagicMock(all=MagicMock(return_value=sample_process_data[:100])))
        mock_db_session.execute = AsyncMock(return_value=mock_result)
        
        # Execute
        batch_ids = [f"BIO-2024-{i:03d}" for i in range(1, 21)]
        result = await batch_analyzer.compare_batches(
            batch_ids=batch_ids,
            metrics=["pH"],
            alignment_method='interpolation'
        )
        
        # Verify
        assert len(result.deviation_scores) == 20
        assert all(score >= 0 for score in result.deviation_scores.values())
    
    @pytest.mark.asyncio
    async def test_compare_batches_dtw_alignment(
        self, batch_analyzer, mock_db_session, sample_batch
    ):
        """Test batch comparison with DTW alignment method."""
        # Create separate process data for each batch
        base_time = datetime(2024, 1, 1)
        
        # Batch 1 data - pH around 7.0
        batch1_data = []
        for i in range(50):
            dp = MagicMock(spec=ProcessData)
            dp.time = base_time + timedelta(hours=i)
            dp.batch_id = "BIO-2024-001"
            dp.parameter_name = "pH"
            dp.parameter_value = 7.0 + 0.01 * i  # Slight upward trend
            dp.unit = "pH"
            batch1_data.append(dp)
        
        # Batch 2 data - pH around 7.1
        batch2_data = []
        for i in range(50):
            dp = MagicMock(spec=ProcessData)
            dp.time = base_time + timedelta(hours=i)
            dp.batch_id = "BIO-2024-002"
            dp.parameter_name = "pH"
            dp.parameter_value = 7.1 + 0.01 * i  # Slight upward trend, higher baseline
            dp.unit = "pH"
            batch2_data.append(dp)
        
        # Setup mocks
        mock_db_session.get = AsyncMock(return_value=sample_batch)
        
        # Track which batch is being queried based on call order
        # Order: batch1, batch2 (for 2 batches, 1 metric each)
        call_data = [batch1_data, batch2_data]
        call_index = [0]
        
        async def mock_execute(query):
            mock_result = AsyncMock()
            data = call_data[call_index[0]]
            mock_result.scalars = MagicMock(return_value=MagicMock(all=MagicMock(return_value=data)))
            call_index[0] += 1
            return mock_result
        
        mock_db_session.execute = mock_execute
        
        # Execute
        result = await batch_analyzer.compare_batches(
            batch_ids=["BIO-2024-001", "BIO-2024-002"],
            metrics=["pH"],
            alignment_method='dtw'
        )
        
        # Verify
        assert result.alignment_method == 'dtw'
        assert result.aligned_data is not None
        assert len(result.deviation_scores) == 2
        assert result.deviation_scores["BIO-2024-001"] == 0.0  # Self-comparison
        assert result.deviation_scores["BIO-2024-002"] >= 0  # Should have some deviation
    
    @pytest.mark.asyncio
    async def test_compare_batches_self_comparison_zero_deviation(
        self, batch_analyzer, mock_db_session, sample_batch, sample_process_data
    ):
        """Test that self-comparison returns zero deviation score."""
        # Setup mocks
        mock_db_session.get = AsyncMock(return_value=sample_batch)
        mock_result = AsyncMock()
        mock_result.scalars = MagicMock(return_value=MagicMock(all=MagicMock(return_value=sample_process_data[:100])))
        mock_db_session.execute = AsyncMock(return_value=mock_result)
        
        # Execute
        result = await batch_analyzer.compare_batches(
            batch_ids=["BIO-2024-001", "BIO-2024-002"],
            metrics=["pH"],
            reference_batch="BIO-2024-001"
        )
        
        # Verify
        assert result.deviation_scores["BIO-2024-001"] == 0.0
    
    @pytest.mark.asyncio
    async def test_compare_batches_invalid_batch_count_too_few(
        self, batch_analyzer
    ):
        """Test error handling for fewer than 2 batches."""
        with pytest.raises(ValueError, match="batch_ids must contain 2-20 batches"):
            await batch_analyzer.compare_batches(
                batch_ids=["BIO-2024-001"],
                metrics=["pH"]
            )
    
    @pytest.mark.asyncio
    async def test_compare_batches_invalid_batch_count_too_many(
        self, batch_analyzer
    ):
        """Test error handling for more than 20 batches."""
        batch_ids = [f"BIO-2024-{i:03d}" for i in range(1, 22)]
        
        with pytest.raises(ValueError, match="batch_ids must contain 2-20 batches"):
            await batch_analyzer.compare_batches(
                batch_ids=batch_ids,
                metrics=["pH"]
            )
    
    @pytest.mark.asyncio
    async def test_compare_batches_batch_not_found(
        self, batch_analyzer, mock_db_session
    ):
        """Test error handling for non-existent batch_id."""
        mock_db_session.get = AsyncMock(return_value=None)
        
        with pytest.raises(BatchNotFoundError):
            await batch_analyzer.compare_batches(
                batch_ids=["BIO-2024-001", "BIO-2024-999"],
                metrics=["pH"]
            )
    
    @pytest.mark.asyncio
    async def test_compare_batches_invalid_alignment_method(
        self, batch_analyzer, mock_db_session, sample_batch
    ):
        """Test error handling for invalid alignment method."""
        mock_db_session.get = AsyncMock(return_value=sample_batch)
        
        with pytest.raises(ValueError, match="alignment_method must be"):
            await batch_analyzer.compare_batches(
                batch_ids=["BIO-2024-001", "BIO-2024-002"],
                metrics=["pH"],
                alignment_method='invalid'
            )


class TestDeviationScoring:
    """Test deviation score calculation."""
    
    @pytest.mark.asyncio
    async def test_calculate_deviation_score_basic(
        self, batch_analyzer, mock_db_session, sample_batch, sample_process_data
    ):
        """Test basic deviation score calculation."""
        # Setup mocks
        mock_db_session.get = AsyncMock(return_value=sample_batch)
        mock_result = AsyncMock()
        mock_result.scalars = MagicMock(return_value=MagicMock(all=MagicMock(return_value=sample_process_data[:50])))
        mock_db_session.execute = AsyncMock(return_value=mock_result)
        
        # Execute
        result = await batch_analyzer.calculate_deviation_score(
            batch_id="BIO-2024-002",
            reference_batch="BIO-2024-001",
            variables=["pH", "DO"]
        )
        
        # Verify
        assert 'overall_score' in result
        assert result['overall_score'] >= 0
        assert 'pH' in result
        assert 'DO' in result
    
    @pytest.mark.asyncio
    async def test_calculate_deviation_score_self_comparison(
        self, batch_analyzer, mock_db_session, sample_batch
    ):
        """Test that self-comparison returns exactly zero."""
        # Setup mocks
        mock_db_session.get = AsyncMock(return_value=sample_batch)
        
        # Execute
        result = await batch_analyzer.calculate_deviation_score(
            batch_id="BIO-2024-001",
            reference_batch="BIO-2024-001"
        )
        
        # Verify
        assert result['overall_score'] == 0.0
        assert result.get('deviation_level') == 'acceptable'
        # All numeric (non-level) scores should be 0.0
        assert all(
            score == 0.0
            for key, score in result.items()
            if key not in ('overall_score', 'deviation_level') and not key.endswith('_level')
        )
    
    @pytest.mark.asyncio
    async def test_calculate_deviation_score_per_parameter_breakdown(
        self, batch_analyzer, mock_db_session, sample_batch, sample_process_data
    ):
        """Test per-parameter breakdown in deviation scores."""
        # Setup mocks
        mock_db_session.get = AsyncMock(return_value=sample_batch)
        mock_result = AsyncMock()
        mock_result.scalars = MagicMock(return_value=MagicMock(all=MagicMock(return_value=sample_process_data[:50])))
        mock_db_session.execute = AsyncMock(return_value=mock_result)
        
        # Execute
        result = await batch_analyzer.calculate_deviation_score(
            batch_id="BIO-2024-002",
            reference_batch="BIO-2024-001",
            variables=["pH", "DO", "temperature"]
        )
        
        # Verify
        assert 'pH' in result
        assert 'DO' in result
        assert 'temperature' in result
        assert all(isinstance(result[key], float) for key in ['pH', 'DO', 'temperature'])
    
    @pytest.mark.asyncio
    async def test_calculate_deviation_score_batch_not_found(
        self, batch_analyzer, mock_db_session
    ):
        """Test error handling for non-existent batch."""
        mock_db_session.get = AsyncMock(return_value=None)
        
        with pytest.raises(BatchNotFoundError):
            await batch_analyzer.calculate_deviation_score(
                batch_id="BIO-2024-999",
                reference_batch="BIO-2024-001"
            )

    def _make_execute_side_effect(self, variables_data: list[tuple[list[float], list[float]]]):
        """
        Build an execute() side_effect list for calculate_deviation_score().

        For each variable the method issues two queries in order:
          1. batch data
          2. reference data

        variables_data is a list of (batch_values, ref_values) tuples, one per variable.
        Returns a list of AsyncMock results ready to be used as side_effect.
        """
        side_effects = []
        for batch_vals, ref_vals in variables_data:
            for values in (batch_vals, ref_vals):
                data_points = []
                for v in values:
                    dp = MagicMock(spec=ProcessData)
                    dp.parameter_value = v
                    data_points.append(dp)
                mock_result = AsyncMock()
                mock_result.scalars = MagicMock(
                    return_value=MagicMock(all=MagicMock(return_value=data_points))
                )
                side_effects.append(mock_result)
        return side_effects

    @pytest.mark.asyncio
    async def test_deviation_level_acceptable(
        self, batch_analyzer, mock_db_session, sample_batch
    ):
        """Test that near-identical batches produce 'acceptable' deviation level.

        With ref_std=0.05 and batch_mean ≈ ref_mean (diff=0.01):
          param_score = 0.01 / 0.05 * 10 = 2.0  → 'acceptable' (< 10)
        """
        mock_db_session.get = AsyncMock(return_value=sample_batch)

        # pH: ref mean=7.0, std≈0.05; batch mean=7.01 → score ≈ 2.0
        ref_ph = [7.0 + 0.05 * (i % 3 - 1) for i in range(30)]   # mean=7.0, std≈0.05
        batch_ph = [v + 0.01 for v in ref_ph]                      # mean=7.01

        # DO: ref mean=50.0, std≈2.0; batch mean=50.2 → score ≈ 1.0
        ref_do = [50.0 + 2.0 * (i % 3 - 1) for i in range(30)]
        batch_do = [v + 0.2 for v in ref_do]

        side_effects = self._make_execute_side_effect([
            (batch_ph, ref_ph),
            (batch_do, ref_do),
        ])
        mock_db_session.execute = AsyncMock(side_effect=side_effects)

        result = await batch_analyzer.calculate_deviation_score(
            batch_id="BIO-2024-002",
            reference_batch="BIO-2024-001",
            variables=["pH", "DO"],
        )

        assert result['deviation_level'] == 'acceptable', (
            f"Expected 'acceptable', got '{result['deviation_level']}' "
            f"(overall_score={result['overall_score']:.2f})"
        )
        assert result['overall_score'] < 10.0

    @pytest.mark.asyncio
    async def test_deviation_level_moderate(
        self, batch_analyzer, mock_db_session, sample_batch
    ):
        """Test that moderately different batches produce 'moderate' deviation level.

        With ref_std=0.05 and diff=0.1:
          param_score = 0.1 / 0.05 * 10 = 20.0  → 'moderate' (10–30)
        """
        mock_db_session.get = AsyncMock(return_value=sample_batch)

        # pH: ref std≈0.05, batch shifted by +0.1 → score ≈ 20.0
        ref_ph = [7.0 + 0.05 * (i % 3 - 1) for i in range(30)]
        batch_ph = [v + 0.10 for v in ref_ph]

        # DO: ref std≈2.0, batch shifted by +4.0 → score ≈ 20.0
        ref_do = [50.0 + 2.0 * (i % 3 - 1) for i in range(30)]
        batch_do = [v + 4.0 for v in ref_do]

        side_effects = self._make_execute_side_effect([
            (batch_ph, ref_ph),
            (batch_do, ref_do),
        ])
        mock_db_session.execute = AsyncMock(side_effect=side_effects)

        result = await batch_analyzer.calculate_deviation_score(
            batch_id="BIO-2024-002",
            reference_batch="BIO-2024-001",
            variables=["pH", "DO"],
        )

        assert result['deviation_level'] == 'moderate', (
            f"Expected 'moderate', got '{result['deviation_level']}' "
            f"(overall_score={result['overall_score']:.2f})"
        )
        assert 10.0 <= result['overall_score'] < 30.0

    @pytest.mark.asyncio
    async def test_deviation_level_significant(
        self, batch_analyzer, mock_db_session, sample_batch
    ):
        """Test that highly different batches produce 'significant' deviation level.

        With ref_std=0.05 and diff=0.25:
          param_score = 0.25 / 0.05 * 10 = 50.0  → 'significant' (≥ 30)
        """
        mock_db_session.get = AsyncMock(return_value=sample_batch)

        # pH: ref std≈0.05, batch shifted by +0.25 → score ≈ 50.0
        ref_ph = [7.0 + 0.05 * (i % 3 - 1) for i in range(30)]
        batch_ph = [v + 0.25 for v in ref_ph]

        # DO: ref std≈2.0, batch shifted by +10.0 → score ≈ 50.0
        ref_do = [50.0 + 2.0 * (i % 3 - 1) for i in range(30)]
        batch_do = [v + 10.0 for v in ref_do]

        side_effects = self._make_execute_side_effect([
            (batch_ph, ref_ph),
            (batch_do, ref_do),
        ])
        mock_db_session.execute = AsyncMock(side_effect=side_effects)

        result = await batch_analyzer.calculate_deviation_score(
            batch_id="BIO-2024-002",
            reference_batch="BIO-2024-001",
            variables=["pH", "DO"],
        )

        assert result['deviation_level'] == 'significant', (
            f"Expected 'significant', got '{result['deviation_level']}' "
            f"(overall_score={result['overall_score']:.2f})"
        )
        assert result['overall_score'] >= 30.0

    @pytest.mark.asyncio
    async def test_deviation_score_bounded_at_100(
        self, batch_analyzer, mock_db_session, sample_batch
    ):
        """Test that scores are capped at 100 even for extreme differences.

        With ref_std=0.05 and diff=100.0:
          raw_score = 100.0 / 0.05 * 10 = 20000  → capped at 100.0
        """
        mock_db_session.get = AsyncMock(return_value=sample_batch)

        # Extreme difference: batch is 100 units away from reference
        ref_ph = [7.0 + 0.05 * (i % 3 - 1) for i in range(30)]
        batch_ph = [v + 100.0 for v in ref_ph]

        ref_do = [50.0 + 2.0 * (i % 3 - 1) for i in range(30)]
        batch_do = [v + 500.0 for v in ref_do]

        side_effects = self._make_execute_side_effect([
            (batch_ph, ref_ph),
            (batch_do, ref_do),
        ])
        mock_db_session.execute = AsyncMock(side_effect=side_effects)

        result = await batch_analyzer.calculate_deviation_score(
            batch_id="BIO-2024-002",
            reference_batch="BIO-2024-001",
            variables=["pH", "DO"],
        )

        assert result['overall_score'] <= 100.0, (
            f"overall_score {result['overall_score']} exceeds 100"
        )
        assert result['pH'] <= 100.0
        assert result['DO'] <= 100.0

    @pytest.mark.asyncio
    async def test_deviation_score_per_parameter_levels(
        self, batch_analyzer, mock_db_session, sample_batch
    ):
        """Test that each parameter has a corresponding _level key with a valid classification."""
        mock_db_session.get = AsyncMock(return_value=sample_batch)

        ref_ph = [7.0 + 0.05 * (i % 3 - 1) for i in range(30)]
        batch_ph = [v + 0.05 for v in ref_ph]   # moderate-ish

        ref_do = [50.0 + 2.0 * (i % 3 - 1) for i in range(30)]
        batch_do = [v + 1.0 for v in ref_do]    # acceptable

        side_effects = self._make_execute_side_effect([
            (batch_ph, ref_ph),
            (batch_do, ref_do),
        ])
        mock_db_session.execute = AsyncMock(side_effect=side_effects)

        result = await batch_analyzer.calculate_deviation_score(
            batch_id="BIO-2024-002",
            reference_batch="BIO-2024-001",
            variables=["pH", "DO"],
        )

        valid_levels = {'acceptable', 'moderate', 'significant'}

        assert 'pH_level' in result, "'pH_level' key missing from result"
        assert 'DO_level' in result, "'DO_level' key missing from result"
        assert result['pH_level'] in valid_levels, (
            f"'pH_level' value '{result['pH_level']}' not in {valid_levels}"
        )
        assert result['DO_level'] in valid_levels, (
            f"'DO_level' value '{result['DO_level']}' not in {valid_levels}"
        )


class TestGoldenBatchIdentification:
    """Test golden batch identification."""
    
    @pytest.mark.asyncio
    async def test_identify_golden_batch_basic(
        self, batch_analyzer, mock_db_session
    ):
        """Test basic golden batch identification."""
        # Create multiple batches with different quality metrics
        batches = []
        for i in range(1, 4):
            batch = MagicMock(spec=Batch)
            batch.batch_id = f"BIO-2024-{i:03d}"
            batch.final_titer_g_l = 5.0 + i * 0.5
            batch.final_viability_pct = 90.0 + i * 2.0
            batch.quality_status = "released"
            batches.append(batch)
        
        # Setup mock to return different batches
        mock_db_session.get = AsyncMock(side_effect=batches)
        
        # Execute
        result = await batch_analyzer.identify_golden_batch(
            candidate_batches=["BIO-2024-001", "BIO-2024-002", "BIO-2024-003"]
        )
        
        # Verify
        assert isinstance(result, GoldenBatchResult)
        assert result.golden_batch_id in ["BIO-2024-001", "BIO-2024-002", "BIO-2024-003"]
        assert len(result.scores) == 3
        assert all(0 <= score <= 100 for score in result.scores.values())
    
    @pytest.mark.asyncio
    async def test_identify_golden_batch_custom_criteria(
        self, batch_analyzer, mock_db_session
    ):
        """Test golden batch identification with custom quality criteria."""
        # Create batches
        batches = []
        for i in range(1, 3):
            batch = MagicMock(spec=Batch)
            batch.batch_id = f"BIO-2024-{i:03d}"
            batch.final_titer_g_l = 5.0 + i * 0.5
            batch.final_viability_pct = 90.0 + i * 2.0
            batch.quality_status = "released"
            batches.append(batch)
        
        mock_db_session.get = AsyncMock(side_effect=batches)
        
        # Custom criteria
        custom_criteria = {
            'final_titer_g_l': 0.40,
            'final_viability_pct': 0.30,
            'process_stability': 0.20,
            'impurity_score': 0.10
        }
        
        # Execute
        result = await batch_analyzer.identify_golden_batch(
            candidate_batches=["BIO-2024-001", "BIO-2024-002"],
            quality_criteria=custom_criteria
        )
        
        # Verify
        assert result.criteria_weights == custom_criteria
    
    @pytest.mark.asyncio
    async def test_identify_golden_batch_highest_score_selected(
        self, batch_analyzer, mock_db_session
    ):
        """Test that batch with highest composite score is selected."""
        # Create batches with clear winner
        batch1 = MagicMock(spec=Batch)
        batch1.batch_id = "BIO-2024-001"
        batch1.final_titer_g_l = 3.0
        batch1.final_viability_pct = 85.0
        batch1.quality_status = "released"
        
        batch2 = MagicMock(spec=Batch)
        batch2.batch_id = "BIO-2024-002"
        batch2.final_titer_g_l = 6.0  # Much higher
        batch2.final_viability_pct = 95.0  # Much higher
        batch2.quality_status = "released"
        
        mock_db_session.get = AsyncMock(side_effect=[batch1, batch2])
        
        # Execute
        result = await batch_analyzer.identify_golden_batch(
            candidate_batches=["BIO-2024-001", "BIO-2024-002"]
        )
        
        # Verify - batch2 should have higher score
        assert result.scores["BIO-2024-002"] > result.scores["BIO-2024-001"]
        assert result.golden_batch_id == "BIO-2024-002"
    
    @pytest.mark.asyncio
    async def test_identify_golden_batch_too_few_candidates(
        self, batch_analyzer
    ):
        """Test error handling for fewer than 2 candidates."""
        with pytest.raises(ValueError, match="At least 2 candidate batches required"):
            await batch_analyzer.identify_golden_batch(
                candidate_batches=["BIO-2024-001"]
            )
    
    @pytest.mark.asyncio
    async def test_identify_golden_batch_invalid_criteria_weights(
        self, batch_analyzer
    ):
        """Test error handling for invalid quality criteria weights."""
        invalid_criteria = {
            'final_titer_g_l': 0.40,
            'final_viability_pct': 0.30,
            'process_stability': 0.20,
            'impurity_score': 0.05  # Sum = 0.95, not 1.0
        }
        
        with pytest.raises(ValueError, match="Quality criteria weights must sum to 1.0"):
            await batch_analyzer.identify_golden_batch(
                candidate_batches=["BIO-2024-001", "BIO-2024-002"],
                quality_criteria=invalid_criteria
            )

    def _make_empty_execute_mock(self):
        """Return an execute mock that yields empty process data (stability defaults to 50.0)."""
        mock_result = AsyncMock()
        mock_result.scalars = MagicMock(return_value=MagicMock(all=MagicMock(return_value=[])))
        return AsyncMock(return_value=mock_result)

    @pytest.mark.asyncio
    async def test_identify_golden_batch_excludes_non_released_batches(
        self, batch_analyzer, mock_db_session
    ):
        """Test that non-released batches are excluded from golden batch scoring.

        **Validates: Requirements 2.1, 2.2**
        """
        # 2 released batches + 1 quarantine batch
        batch1 = MagicMock(spec=Batch)
        batch1.batch_id = "BIO-2024-001"
        batch1.final_titer_g_l = 5.0
        batch1.final_viability_pct = 92.0
        batch1.quality_status = "released"

        batch2 = MagicMock(spec=Batch)
        batch2.batch_id = "BIO-2024-002"
        batch2.final_titer_g_l = 6.0
        batch2.final_viability_pct = 95.0
        batch2.quality_status = "released"

        batch3 = MagicMock(spec=Batch)
        batch3.batch_id = "BIO-2024-003"
        batch3.final_titer_g_l = 8.0  # High titer but quarantined
        batch3.final_viability_pct = 98.0
        batch3.quality_status = "quarantine"

        mock_db_session.get = AsyncMock(side_effect=[batch1, batch2, batch3])
        # _calculate_process_stability calls execute() once per released batch
        mock_db_session.execute = self._make_empty_execute_mock()

        result = await batch_analyzer.identify_golden_batch(
            candidate_batches=["BIO-2024-001", "BIO-2024-002", "BIO-2024-003"]
        )

        # Only the 2 released batches should appear in scores
        assert "BIO-2024-003" not in result.scores, (
            "Quarantine batch should be excluded from scoring"
        )
        assert set(result.scores.keys()) == {"BIO-2024-001", "BIO-2024-002"}
        assert result.golden_batch_id in {"BIO-2024-001", "BIO-2024-002"}

    @pytest.mark.asyncio
    async def test_identify_golden_batch_excludes_batches_without_quality_metrics(
        self, batch_analyzer, mock_db_session
    ):
        """Test that batches missing quality metrics are excluded from scoring.

        **Validates: Requirements 2.1, 2.3**
        """
        batch1 = MagicMock(spec=Batch)
        batch1.batch_id = "BIO-2024-001"
        batch1.final_titer_g_l = 5.0
        batch1.final_viability_pct = 92.0
        batch1.quality_status = "released"

        batch2 = MagicMock(spec=Batch)
        batch2.batch_id = "BIO-2024-002"
        batch2.final_titer_g_l = 6.0
        batch2.final_viability_pct = 95.0
        batch2.quality_status = "released"

        batch3 = MagicMock(spec=Batch)
        batch3.batch_id = "BIO-2024-003"
        batch3.final_titer_g_l = None  # Missing titer metric
        batch3.final_viability_pct = 97.0
        batch3.quality_status = "released"

        mock_db_session.get = AsyncMock(side_effect=[batch1, batch2, batch3])
        mock_db_session.execute = self._make_empty_execute_mock()

        result = await batch_analyzer.identify_golden_batch(
            candidate_batches=["BIO-2024-001", "BIO-2024-002", "BIO-2024-003"]
        )

        # Batch without titer metric should be excluded
        assert "BIO-2024-003" not in result.scores, (
            "Batch with None final_titer_g_l should be excluded from scoring"
        )
        assert set(result.scores.keys()) == {"BIO-2024-001", "BIO-2024-002"}

    @pytest.mark.asyncio
    async def test_identify_golden_batch_score_normalization(
        self, batch_analyzer, mock_db_session
    ):
        """Test that titer scores are normalized to [0, 100] relative to the max.

        With titers 3.0, 6.0, 9.0:
          - titer=9.0 → score = (9.0/9.0)*100 = 100.0
          - titer=6.0 → score = (6.0/9.0)*100 ≈ 66.67
          - titer=3.0 → score = (3.0/9.0)*100 ≈ 33.33

        **Validates: Requirements 2.4, 2.5**
        """
        batch1 = MagicMock(spec=Batch)
        batch1.batch_id = "BIO-2024-001"
        batch1.final_titer_g_l = 3.0
        batch1.final_viability_pct = 90.0
        batch1.quality_status = "released"

        batch2 = MagicMock(spec=Batch)
        batch2.batch_id = "BIO-2024-002"
        batch2.final_titer_g_l = 6.0
        batch2.final_viability_pct = 90.0
        batch2.quality_status = "released"

        batch3 = MagicMock(spec=Batch)
        batch3.batch_id = "BIO-2024-003"
        batch3.final_titer_g_l = 9.0
        batch3.final_viability_pct = 90.0
        batch3.quality_status = "released"

        mock_db_session.get = AsyncMock(side_effect=[batch1, batch2, batch3])
        mock_db_session.execute = self._make_empty_execute_mock()

        result = await batch_analyzer.identify_golden_batch(
            candidate_batches=["BIO-2024-001", "BIO-2024-002", "BIO-2024-003"]
        )

        titer_scores = {
            bid: result.individual_scores[bid]['final_titer_g_l']
            for bid in result.individual_scores
        }

        assert titer_scores["BIO-2024-003"] == pytest.approx(100.0, abs=0.1), (
            f"Max titer batch should score 100.0, got {titer_scores['BIO-2024-003']}"
        )
        assert titer_scores["BIO-2024-002"] == pytest.approx(66.67, abs=0.1), (
            f"Mid titer batch should score ~66.67, got {titer_scores['BIO-2024-002']}"
        )
        assert titer_scores["BIO-2024-001"] == pytest.approx(33.33, abs=0.1), (
            f"Low titer batch should score ~33.33, got {titer_scores['BIO-2024-001']}"
        )
        # All scores must be in [0, 100]
        assert all(0.0 <= s <= 100.0 for s in titer_scores.values())

    @pytest.mark.asyncio
    async def test_identify_golden_batch_with_impurity_data(
        self, batch_analyzer, mock_db_session
    ):
        """Test impurity score calculation: score = max(0, 100 - impurity_pct * 10).

        batch1: total_impurities_pct=2.0 → impurity_score = max(0, 100 - 20) = 80.0
        batch2: total_impurities_pct=5.0 → impurity_score = max(0, 100 - 50) = 50.0

        **Validates: Requirements 2.6, 2.7**
        """
        batch1 = MagicMock(spec=Batch)
        batch1.batch_id = "BIO-2024-001"
        batch1.final_titer_g_l = 5.0
        batch1.final_viability_pct = 92.0
        batch1.quality_status = "released"
        batch1.total_impurities_pct = 2.0

        batch2 = MagicMock(spec=Batch)
        batch2.batch_id = "BIO-2024-002"
        batch2.final_titer_g_l = 5.0
        batch2.final_viability_pct = 92.0
        batch2.quality_status = "released"
        batch2.total_impurities_pct = 5.0

        mock_db_session.get = AsyncMock(side_effect=[batch1, batch2])
        mock_db_session.execute = self._make_empty_execute_mock()

        result = await batch_analyzer.identify_golden_batch(
            candidate_batches=["BIO-2024-001", "BIO-2024-002"]
        )

        impurity_score_1 = result.individual_scores["BIO-2024-001"]["impurity_score"]
        impurity_score_2 = result.individual_scores["BIO-2024-002"]["impurity_score"]

        assert impurity_score_1 == pytest.approx(80.0, abs=0.01), (
            f"Expected impurity_score=80.0 for 2% impurities, got {impurity_score_1}"
        )
        assert impurity_score_2 == pytest.approx(50.0, abs=0.01), (
            f"Expected impurity_score=50.0 for 5% impurities, got {impurity_score_2}"
        )
        # Lower impurities → higher score → batch1 should win on impurity criterion
        assert impurity_score_1 > impurity_score_2

    @pytest.mark.asyncio
    async def test_identify_golden_batch_audit_logging(
        self, batch_analyzer, mock_db_session, mock_audit_logger
    ):
        """Test that audit_logger.log is called with golden batch details.

        **Validates: Requirements 2.9, 2.10**
        """
        batch1 = MagicMock(spec=Batch)
        batch1.batch_id = "BIO-2024-001"
        batch1.final_titer_g_l = 4.0
        batch1.final_viability_pct = 90.0
        batch1.quality_status = "released"

        batch2 = MagicMock(spec=Batch)
        batch2.batch_id = "BIO-2024-002"
        batch2.final_titer_g_l = 7.0
        batch2.final_viability_pct = 96.0
        batch2.quality_status = "released"

        mock_db_session.get = AsyncMock(side_effect=[batch1, batch2])
        mock_db_session.execute = self._make_empty_execute_mock()

        result = await batch_analyzer.identify_golden_batch(
            candidate_batches=["BIO-2024-001", "BIO-2024-002"]
        )

        # Audit logger must have been called exactly once
        mock_audit_logger.log.assert_called_once()

        call_kwargs = mock_audit_logger.log.call_args
        # Support both positional and keyword argument styles
        details = (
            call_kwargs.kwargs.get('details')
            if call_kwargs.kwargs
            else call_kwargs[1].get('details', call_kwargs[0][3] if len(call_kwargs[0]) > 3 else None)
        )

        assert details is not None, "Audit log call missing 'details' argument"
        assert result.golden_batch_id in str(details), (
            "Audit log details should reference the golden batch id"
        )
        assert "BIO-2024-001" in str(details) or "candidate_batches" in str(details), (
            "Audit log details should reference candidate batches"
        )


class TestMultivariateAnalysis:
    """Test multivariate analysis (PCA/PLS)."""
    
    @pytest.mark.asyncio
    async def test_multivariate_analysis_pca_basic(
        self, batch_analyzer, mock_db_session, sample_batch, sample_process_data
    ):
        """Test basic PCA analysis."""
        # Setup mocks
        mock_db_session.get = AsyncMock(return_value=sample_batch)
        mock_result = AsyncMock()
        mock_result.scalars = MagicMock(return_value=MagicMock(all=MagicMock(return_value=sample_process_data[:100])))
        mock_db_session.execute = AsyncMock(return_value=mock_result)
        
        # Execute
        result = await batch_analyzer.multivariate_analysis(
            batch_id="BIO-2024-001",
            variables=["pH", "DO", "temperature"],
            n_components=3
        )
        
        # Verify
        assert isinstance(result, MVAResults)
        assert len(result.pca_scores) > 0
        assert len(result.pca_loadings) > 0
        assert len(result.explained_variance) == 3
        assert sum(result.explained_variance) <= 1.0
        assert result.pls_coefficients is None
    
    @pytest.mark.asyncio
    async def test_multivariate_analysis_with_pls(
        self, batch_analyzer, mock_db_session, sample_batch, sample_process_data
    ):
        """Test PCA with PLS regression."""
        # Setup mocks
        mock_db_session.get = AsyncMock(return_value=sample_batch)
        mock_result = AsyncMock()
        mock_result.scalars = MagicMock(return_value=MagicMock(all=MagicMock(return_value=sample_process_data[:100])))
        mock_db_session.execute = AsyncMock(return_value=mock_result)
        
        # Execute
        result = await batch_analyzer.multivariate_analysis(
            batch_id="BIO-2024-001",
            variables=["pH", "DO", "temperature"],
            n_components=3,
            include_pls=True,
            target_variable="final_titer_g_l"
        )
        
        # Verify
        assert result.pls_coefficients is not None
        assert len(result.pls_coefficients) > 0
    
    @pytest.mark.asyncio
    async def test_multivariate_analysis_too_few_variables(
        self, batch_analyzer
    ):
        """Test error handling for fewer than 3 variables."""
        with pytest.raises(ValueError, match="At least 3 variables required"):
            await batch_analyzer.multivariate_analysis(
                batch_id="BIO-2024-001",
                variables=["pH", "DO"],
                n_components=2
            )
    
    @pytest.mark.asyncio
    async def test_multivariate_analysis_components_exceed_variables(
        self, batch_analyzer
    ):
        """Test error handling when n_components exceeds number of variables."""
        with pytest.raises(ValueError, match="n_components.*cannot exceed"):
            await batch_analyzer.multivariate_analysis(
                batch_id="BIO-2024-001",
                variables=["pH", "DO", "temperature"],
                n_components=5
            )
    
    @pytest.mark.asyncio
    async def test_multivariate_analysis_pls_requires_target(
        self, batch_analyzer
    ):
        """Test error handling when PLS requested without target variable."""
        with pytest.raises(ValueError, match="target_variable is required"):
            await batch_analyzer.multivariate_analysis(
                batch_id="BIO-2024-001",
                variables=["pH", "DO", "temperature"],
                n_components=2,
                include_pls=True,
                target_variable=None
            )
    
    @pytest.mark.asyncio
    async def test_multivariate_analysis_batch_not_found(
        self, batch_analyzer, mock_db_session
    ):
        """Test error handling for non-existent batch."""
        mock_db_session.get = AsyncMock(return_value=None)
        
        with pytest.raises(BatchNotFoundError):
            await batch_analyzer.multivariate_analysis(
                batch_id="BIO-2024-999",
                variables=["pH", "DO", "temperature"]
            )

    # ------------------------------------------------------------------ #
    # Helper                                                               #
    # ------------------------------------------------------------------ #

    @staticmethod
    def _make_variable_data(
        variable: str,
        n_points: int,
        base_value: float,
        noise: float = 0.1,
        batch_id: str = "BIO-2024-001",
    ):
        """Build a list of mock ProcessData points for a single variable.

        Uses a realistic sinusoidal oscillation so the data has non-trivial
        covariance structure for PCA.
        """
        base_time = datetime(2024, 1, 1)
        points = []
        for i in range(n_points):
            dp = MagicMock(spec=ProcessData)
            dp.time = base_time + timedelta(hours=i)
            dp.batch_id = batch_id
            dp.parameter_name = variable
            dp.parameter_value = base_value + noise * np.sin(i * 0.1)
            dp.unit = "unit"
            points.append(dp)
        return points

    def _make_execute_side_effects_mva(self, variables_data: list):
        """Build execute() side_effect list for multivariate_analysis().

        multivariate_analysis() issues one execute() per variable in order.
        variables_data is a list of pre-built data-point lists, one per variable.
        """
        side_effects = []
        for data_points in variables_data:
            mock_result = AsyncMock()
            mock_result.scalars = MagicMock(
                return_value=MagicMock(all=MagicMock(return_value=data_points))
            )
            side_effects.append(mock_result)
        return side_effects

    # ------------------------------------------------------------------ #
    # New tests                                                            #
    # ------------------------------------------------------------------ #

    @pytest.mark.asyncio
    async def test_multivariate_analysis_pca_scores_shape(
        self, batch_analyzer, mock_db_session, sample_batch
    ):
        """Test PCA scores have shape (n_samples, n_components).

        **Validates: Requirements 3.1, 3.3**
        """
        n_points = 50
        n_components = 3
        variables = ["pH", "DO", "temperature", "glucose", "lactate"]

        mock_db_session.get = AsyncMock(return_value=sample_batch)
        variable_data = [
            self._make_variable_data("pH", n_points, 7.0, 0.05),
            self._make_variable_data("DO", n_points, 50.0, 2.0),
            self._make_variable_data("temperature", n_points, 37.0, 0.2),
            self._make_variable_data("glucose", n_points, 4.0, 0.3),
            self._make_variable_data("lactate", n_points, 1.5, 0.1),
        ]
        mock_db_session.execute = AsyncMock(
            side_effect=self._make_execute_side_effects_mva(variable_data)
        )

        result = await batch_analyzer.multivariate_analysis(
            batch_id="BIO-2024-001",
            variables=variables,
            n_components=n_components,
        )

        assert len(result.pca_scores) == n_points, (
            f"Expected {n_points} rows in pca_scores, got {len(result.pca_scores)}"
        )
        assert len(result.pca_scores[0]) == n_components, (
            f"Expected {n_components} columns in pca_scores, got {len(result.pca_scores[0])}"
        )

    @pytest.mark.asyncio
    async def test_multivariate_analysis_pca_loadings_shape(
        self, batch_analyzer, mock_db_session, sample_batch
    ):
        """Test PCA loadings have shape (n_features, n_components).

        **Validates: Requirements 3.1, 3.4**
        """
        n_points = 50
        n_components = 3
        variables = ["pH", "DO", "temperature", "glucose", "lactate"]
        n_features = len(variables)

        mock_db_session.get = AsyncMock(return_value=sample_batch)
        variable_data = [
            self._make_variable_data("pH", n_points, 7.0, 0.05),
            self._make_variable_data("DO", n_points, 50.0, 2.0),
            self._make_variable_data("temperature", n_points, 37.0, 0.2),
            self._make_variable_data("glucose", n_points, 4.0, 0.3),
            self._make_variable_data("lactate", n_points, 1.5, 0.1),
        ]
        mock_db_session.execute = AsyncMock(
            side_effect=self._make_execute_side_effects_mva(variable_data)
        )

        result = await batch_analyzer.multivariate_analysis(
            batch_id="BIO-2024-001",
            variables=variables,
            n_components=n_components,
        )

        assert len(result.pca_loadings) == n_features, (
            f"Expected {n_features} rows in pca_loadings, got {len(result.pca_loadings)}"
        )
        assert len(result.pca_loadings[0]) == n_components, (
            f"Expected {n_components} columns in pca_loadings, got {len(result.pca_loadings[0])}"
        )

    @pytest.mark.asyncio
    async def test_multivariate_analysis_explained_variance_sum(
        self, batch_analyzer, mock_db_session, sample_batch
    ):
        """Test explained variance ratios sum to at most 1.0 and each is in [0, 1].

        **Validates: Requirements 3.2, 3.5**
        """
        n_points = 50
        n_components = 3
        variables = ["pH", "DO", "temperature", "glucose", "lactate"]

        mock_db_session.get = AsyncMock(return_value=sample_batch)
        variable_data = [
            self._make_variable_data("pH", n_points, 7.0, 0.05),
            self._make_variable_data("DO", n_points, 50.0, 2.0),
            self._make_variable_data("temperature", n_points, 37.0, 0.2),
            self._make_variable_data("glucose", n_points, 4.0, 0.3),
            self._make_variable_data("lactate", n_points, 1.5, 0.1),
        ]
        mock_db_session.execute = AsyncMock(
            side_effect=self._make_execute_side_effects_mva(variable_data)
        )

        result = await batch_analyzer.multivariate_analysis(
            batch_id="BIO-2024-001",
            variables=variables,
            n_components=n_components,
        )

        assert sum(result.explained_variance) <= 1.0 + 1e-9, (
            f"Explained variance sum {sum(result.explained_variance):.6f} exceeds 1.0"
        )
        assert all(0.0 <= v <= 1.0 for v in result.explained_variance), (
            f"Some explained variance values out of [0, 1]: {result.explained_variance}"
        )

    @pytest.mark.asyncio
    async def test_multivariate_analysis_with_5_components(
        self, batch_analyzer, mock_db_session, sample_batch
    ):
        """Test PCA with 5 components returns 5 explained variance values summing <= 1.0.

        **Validates: Requirements 3.2, 3.5**
        """
        n_points = 50
        n_components = 5
        variables = ["pH", "DO", "temperature", "glucose", "lactate"]

        mock_db_session.get = AsyncMock(return_value=sample_batch)
        variable_data = [
            self._make_variable_data("pH", n_points, 7.0, 0.05),
            self._make_variable_data("DO", n_points, 50.0, 2.0),
            self._make_variable_data("temperature", n_points, 37.0, 0.2),
            self._make_variable_data("glucose", n_points, 4.0, 0.3),
            self._make_variable_data("lactate", n_points, 1.5, 0.1),
        ]
        mock_db_session.execute = AsyncMock(
            side_effect=self._make_execute_side_effects_mva(variable_data)
        )

        result = await batch_analyzer.multivariate_analysis(
            batch_id="BIO-2024-001",
            variables=variables,
            n_components=n_components,
        )

        assert len(result.explained_variance) == n_components, (
            f"Expected {n_components} explained variance values, got {len(result.explained_variance)}"
        )
        assert sum(result.explained_variance) <= 1.0 + 1e-9, (
            f"Explained variance sum {sum(result.explained_variance):.6f} exceeds 1.0"
        )

    @pytest.mark.asyncio
    async def test_multivariate_analysis_pls_coefficients_shape(
        self, batch_analyzer, mock_db_session, sample_batch
    ):
        """Test PLS coefficients are returned and non-empty when PLS is requested.

        **Validates: Requirements 3.6, 3.7**
        """
        n_points = 50
        variables = ["pH", "DO", "temperature"]

        mock_db_session.get = AsyncMock(return_value=sample_batch)
        variable_data = [
            self._make_variable_data("pH", n_points, 7.0, 0.05),
            self._make_variable_data("DO", n_points, 50.0, 2.0),
            self._make_variable_data("temperature", n_points, 37.0, 0.2),
        ]
        mock_db_session.execute = AsyncMock(
            side_effect=self._make_execute_side_effects_mva(variable_data)
        )

        # final_titer_g_l is read directly from the batch object (no extra execute call)
        sample_batch.final_titer_g_l = 5.2

        result = await batch_analyzer.multivariate_analysis(
            batch_id="BIO-2024-001",
            variables=variables,
            n_components=3,
            include_pls=True,
            target_variable="final_titer_g_l",
        )

        assert result.pls_coefficients is not None, "pls_coefficients should not be None"
        assert len(result.pls_coefficients) > 0, "pls_coefficients should be non-empty"

    @pytest.mark.asyncio
    async def test_multivariate_analysis_feature_names_preserved(
        self, batch_analyzer, mock_db_session, sample_batch
    ):
        """Test that feature_names in the result match the input variables exactly.

        **Validates: Requirements 3.1**
        """
        n_points = 50
        variables = ["pH", "DO", "temperature"]

        mock_db_session.get = AsyncMock(return_value=sample_batch)
        variable_data = [
            self._make_variable_data("pH", n_points, 7.0, 0.05),
            self._make_variable_data("DO", n_points, 50.0, 2.0),
            self._make_variable_data("temperature", n_points, 37.0, 0.2),
        ]
        mock_db_session.execute = AsyncMock(
            side_effect=self._make_execute_side_effects_mva(variable_data)
        )

        result = await batch_analyzer.multivariate_analysis(
            batch_id="BIO-2024-001",
            variables=variables,
            n_components=3,
        )

        assert result.feature_names == variables, (
            f"Expected feature_names={variables}, got {result.feature_names}"
        )

    @pytest.mark.asyncio
    async def test_multivariate_analysis_insufficient_data(
        self, batch_analyzer, mock_db_session, sample_batch
    ):
        """Test InsufficientDataError when data points < n_components.

        With only 2 data points and n_components=3, PCA cannot be performed.

        **Validates: Requirements 3.9**
        """
        n_points = 2  # Fewer than n_components=3
        variables = ["pH", "DO", "temperature"]

        mock_db_session.get = AsyncMock(return_value=sample_batch)
        variable_data = [
            self._make_variable_data("pH", n_points, 7.0, 0.05),
            self._make_variable_data("DO", n_points, 50.0, 2.0),
            self._make_variable_data("temperature", n_points, 37.0, 0.2),
        ]
        mock_db_session.execute = AsyncMock(
            side_effect=self._make_execute_side_effects_mva(variable_data)
        )

        with pytest.raises(InsufficientDataError):
            await batch_analyzer.multivariate_analysis(
                batch_id="BIO-2024-001",
                variables=variables,
                n_components=3,
            )


class TestBatchEvolution:
    """Test batch evolution tracking."""
    
    @pytest.mark.asyncio
    async def test_multivariate_batch_evolution_basic(
        self, batch_analyzer, mock_db_session, sample_batch, sample_process_data
    ):
        """Test basic batch evolution tracking."""
        # Setup mocks
        mock_db_session.get = AsyncMock(return_value=sample_batch)
        mock_result = AsyncMock()
        mock_result.scalars = MagicMock(return_value=MagicMock(all=MagicMock(return_value=sample_process_data)))
        mock_db_session.execute = AsyncMock(return_value=mock_result)
        
        # Execute
        result = await batch_analyzer.multivariate_batch_evolution(
            batch_id="BIO-2024-001",
            window_hours=24
        )
        
        # Verify
        assert isinstance(result, pd.DataFrame)
        assert 'time' in result.columns
        assert 'PC1' in result.columns
        assert 'PC2' in result.columns
        assert 'PC3' in result.columns
        assert 'deviation_from_golden' in result.columns
    
    @pytest.mark.asyncio
    async def test_multivariate_batch_evolution_batch_not_found(
        self, batch_analyzer, mock_db_session
    ):
        """Test error handling for non-existent batch."""
        mock_db_session.get = AsyncMock(return_value=None)
        
        with pytest.raises(BatchNotFoundError):
            await batch_analyzer.multivariate_batch_evolution(
                batch_id="BIO-2024-999"
            )

    # ------------------------------------------------------------------ #
    # Helper                                                               #
    # ------------------------------------------------------------------ #

    @staticmethod
    def _make_evolution_data(n_points: int, parameters: dict, base_time=None):
        """Create mock ProcessData for batch evolution.

        parameters: dict of {param_name: (base_value, noise)}
        Returns list of ProcessData mocks, one per (time, parameter) combination.
        """
        if base_time is None:
            base_time = datetime(2024, 1, 1)
        data_points = []
        for i in range(n_points):
            time = base_time + timedelta(hours=i)
            for param_name, (base_val, noise) in parameters.items():
                dp = MagicMock(spec=ProcessData)
                dp.time = time
                dp.batch_id = "BIO-2024-001"
                dp.parameter_name = param_name
                dp.parameter_value = base_val + noise * np.sin(i * 0.2)
                dp.unit = "unit"
                data_points.append(dp)
        return data_points

    def _make_evolution_execute_mock(self, data_points):
        """Return an execute mock that yields the given data points."""
        mock_result = AsyncMock()
        mock_result.scalars = MagicMock(
            return_value=MagicMock(all=MagicMock(return_value=data_points))
        )
        return AsyncMock(return_value=mock_result)

    # ------------------------------------------------------------------ #
    # New tests                                                            #
    # ------------------------------------------------------------------ #

    @pytest.mark.asyncio
    async def test_multivariate_batch_evolution_output_length(
        self, batch_analyzer, mock_db_session, sample_batch
    ):
        """Test that result has one row per time point.

        **Validates: Requirements 3.1, 3.2**
        """
        n_points = 50
        parameters = {"pH": (7.0, 0.05), "DO": (50.0, 2.0), "temperature": (37.0, 0.2)}
        data_points = self._make_evolution_data(n_points, parameters)

        mock_db_session.get = AsyncMock(return_value=sample_batch)
        mock_db_session.execute = self._make_evolution_execute_mock(data_points)

        result = await batch_analyzer.multivariate_batch_evolution(
            batch_id="BIO-2024-001",
            window_hours=10,
        )

        assert len(result) == n_points, (
            f"Expected {n_points} rows (one per time point), got {len(result)}"
        )

    @pytest.mark.asyncio
    async def test_multivariate_batch_evolution_deviation_non_negative(
        self, batch_analyzer, mock_db_session, sample_batch
    ):
        """Test that all deviation_from_golden values are >= 0.

        Deviation is a Euclidean distance so it must always be non-negative.

        **Validates: Requirements 3.1, 3.3**
        """
        n_points = 50
        parameters = {"pH": (7.0, 0.05), "DO": (50.0, 2.0), "temperature": (37.0, 0.2)}
        data_points = self._make_evolution_data(n_points, parameters)

        mock_db_session.get = AsyncMock(return_value=sample_batch)
        mock_db_session.execute = self._make_evolution_execute_mock(data_points)

        result = await batch_analyzer.multivariate_batch_evolution(
            batch_id="BIO-2024-001",
            window_hours=10,
        )

        assert (result["deviation_from_golden"] >= 0.0).all(), (
            "All deviation_from_golden values must be non-negative"
        )

    @pytest.mark.asyncio
    async def test_multivariate_batch_evolution_early_points_zero(
        self, batch_analyzer, mock_db_session, sample_batch
    ):
        """Test that the first window_hours rows have all-zero PC scores and deviation.

        Before a full window is available the implementation returns zeros.

        **Validates: Requirements 3.1, 3.2, 3.3**
        """
        n_points = 50
        window_hours = 24
        parameters = {"pH": (7.0, 0.05), "DO": (50.0, 2.0), "temperature": (37.0, 0.2)}
        data_points = self._make_evolution_data(n_points, parameters)

        mock_db_session.get = AsyncMock(return_value=sample_batch)
        mock_db_session.execute = self._make_evolution_execute_mock(data_points)

        result = await batch_analyzer.multivariate_batch_evolution(
            batch_id="BIO-2024-001",
            window_hours=window_hours,
        )

        early = result.iloc[:window_hours]
        assert (early["PC1"] == 0.0).all(), "PC1 should be 0.0 for early time points"
        assert (early["PC2"] == 0.0).all(), "PC2 should be 0.0 for early time points"
        assert (early["PC3"] == 0.0).all(), "PC3 should be 0.0 for early time points"
        assert (early["deviation_from_golden"] == 0.0).all(), (
            "deviation_from_golden should be 0.0 for early time points"
        )

    @pytest.mark.asyncio
    async def test_multivariate_batch_evolution_later_points_nonzero(
        self, batch_analyzer, mock_db_session, sample_batch
    ):
        """Test that rows after the initial window have non-zero PC1 values.

        With sufficient variation in the data, rolling PCA should produce
        non-trivial scores once a full window is available.

        **Validates: Requirements 3.1, 3.2**
        """
        n_points = 60
        window_hours = 10
        # Use larger noise to ensure PCA produces non-zero scores
        parameters = {
            "pH": (7.0, 0.5),
            "DO": (50.0, 5.0),
            "temperature": (37.0, 1.0),
        }
        data_points = self._make_evolution_data(n_points, parameters)

        mock_db_session.get = AsyncMock(return_value=sample_batch)
        mock_db_session.execute = self._make_evolution_execute_mock(data_points)

        result = await batch_analyzer.multivariate_batch_evolution(
            batch_id="BIO-2024-001",
            window_hours=window_hours,
        )

        later = result.iloc[window_hours:]
        assert len(later) > 0, "There should be rows after the initial window"
        assert (later["PC1"] != 0.0).any(), (
            "At least some PC1 values after the window should be non-zero"
        )

    @pytest.mark.asyncio
    async def test_multivariate_batch_evolution_insufficient_features(
        self, batch_analyzer, mock_db_session, sample_batch
    ):
        """Test that fewer than 3 features returns an empty DataFrame with correct columns.

        **Validates: Requirements 3.1**
        """
        n_points = 30
        # Only 2 parameters — below the 3-feature minimum
        parameters = {"pH": (7.0, 0.05), "DO": (50.0, 2.0)}
        data_points = self._make_evolution_data(n_points, parameters)

        mock_db_session.get = AsyncMock(return_value=sample_batch)
        mock_db_session.execute = self._make_evolution_execute_mock(data_points)

        result = await batch_analyzer.multivariate_batch_evolution(
            batch_id="BIO-2024-001",
        )

        assert isinstance(result, pd.DataFrame), "Result should be a DataFrame"
        assert len(result) == 0, "Result should be empty when fewer than 3 features"
        expected_columns = {"time", "PC1", "PC2", "PC3", "deviation_from_golden"}
        assert set(result.columns) == expected_columns, (
            f"Expected columns {expected_columns}, got {set(result.columns)}"
        )
