# Implementation Plan: Batch Analytics Engine

## Overview

This implementation plan breaks down the Batch Analytics Engine into discrete, testable components following Test-Driven Development (TDD) principles. The engine provides GMP-compliant batch comparison, golden batch identification, multivariate analysis, and statistical process control capabilities for bioprocess manufacturing data.

The implementation uses Python 3.11+ with FastAPI, SQLAlchemy, pandas, scikit-learn, and TimescaleDB. All tasks build incrementally, with testing integrated throughout to catch errors early.

## Tasks

- [x] 1. Set up project structure and core infrastructure
  - Create directory structure: `src/modules/bioprocess/analytics/`
  - Create `__init__.py` files for proper package structure
  - Set up SQLAlchemy models in `src/models/bioprocess.py`
  - Create error classes in `src/modules/bioprocess/analytics/exceptions.py`
  - Set up test directory structure: `tests/unit/`, `tests/integration/`, `tests/property/`
  - Create `tests/conftest.py` with shared fixtures
  - Configure pytest with `pytest.ini` (async support, coverage settings)
  - _Requirements: 8.1, 8.2, 9.1, 9.2_

- [-] 2. Implement data models and validation
  - [x] 2.1 Create SQLAlchemy models for BatchRecord, ProcessDataPoint, AuditLogEntry
    - Implement `BatchRecord` model with quality status enum
    - Implement `ProcessDataPoint` model with TimescaleDB hypertable support
    - Implement `AuditLogEntry` model with immutability constraints
    - Add database indexes for query optimization
    - _Requirements: 9.1, 9.2, 9.3, 9.4, 9.5, 9.6_

  - [x] 2.2 Write unit tests for data models
    - Test batch_id format validation
    - Test parameter value range validation (pH, DO, temperature, glucose, lactate, VCD)
    - Test quality status transitions
    - Test audit log immutability
    - _Requirements: 9.1, 9.2, 9.3, 9.4, 9.5, 9.6_


  - [x] 2.3 Create Pydantic validation models for API requests
    - Implement `BatchComparisonRequest` with batch_id format validation
    - Implement `GoldenBatchRequest` with quality criteria validation
    - Implement `MVARequest` with component count validation
    - Implement `SPCChartRequest` with parameter validation
    - _Requirements: 9.1, 9.2, 9.7, 9.8, 9.9_

  - [x] 2.4 Write unit tests for Pydantic models
    - Test batch_id regex validation
    - Test parameter name whitelist validation
    - Test quality criteria weight sum validation
    - Test numeric range validations
    - Run again python -m pytest tests/unit/test_data_models.py -v PLUS python -m pytest tests/unit/test_analytics_schemas.py -v --tb=short and solve "ERROR: Coverage failure" and "FAIL Required test coverage of 80% not reached"
    - _Requirements: 9.1, 9.2, 9.7, 9.8, 9.9_

- [x] 3. Implement custom exception classes
  - Create `BatchNotFoundError` with batch_id context
  - Create `InsufficientDataError` with required vs available counts
  - Create `DataIntegrityError` for checksum failures
  - Create `AlignmentError` for time-series alignment failures
  - Create `InvalidParameterError` with valid parameter suggestions
  - _Requirements: 9.7, 9.8, 9.9, 9.10_

- [x] 4. Implement TimeSeriesUtils component
  - [x] 4.1 Implement time-series alignment functions
    - Implement `align_timeseries_interpolation()` with linear, cubic, nearest methods
    - Implement `align_timeseries_dtw()` with Dynamic Time Warping
    - Handle missing values with configurable strategies (forward_fill, interpolate, drop)
    - Implement `handle_missing_values()` with max_gap_minutes constraint
    - _Requirements: 7.1, 7.2, 7.3, 7.4, 7.6_

  - [x] 4.2 Write unit tests for time-series alignment
    - Test interpolation with different sampling frequencies
    - Test DTW alignment with known time-series pairs
    - Test missing value handling strategies
    - Test edge cases: empty series, single point, all NaN
    - _Requirements: 7.1, 7.2, 7.3, 7.4, 7.6_

  - [x] 4.3 Write property test for time-series alignment
    - **Property 7: Time-Series Alignment Preservation**
    - **Validates: Requirements 7.4, 7.6, 7.10**
    - Test that aligned data stays within original time ranges
    - Test that no extrapolation occurs beyond original bounds
    - Use hypothesis to generate random time-series pairs

  - [x] 4.4 Implement normalization functions
    - Implement `normalize_minmax()` with configurable feature range
    - Implement `normalize_zscore()` with optional reference statistics
    - Ensure deterministic behavior with fixed random states
    - _Requirements: 7.7, 7.8, 7.9_

  - [x] 4.5 Write unit tests for normalization
    - Test min-max normalization bounds [0, 1]
    - Test z-score normalization (mean=0, std=1)
    - Test reference-based z-score normalization
    - Test edge cases: constant values, single value
    - _Requirements: 7.7, 7.8, 7.9_

- [x] 5. Checkpoint - Ensure all tests pass
  - Run pytest with coverage report
  - Verify all TimeSeriesUtils tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 6. Implement CorrelationAnalyzer component
  - [x] 6.1 Implement correlation matrix computation
    - Implement `compute_correlation_matrix()` with Pearson and Spearman methods
    - Calculate significance threshold filtering
    - Ensure matrix symmetry and diagonal = 1.0
    - Add audit logging for correlation operations
    - _Requirements: 6.1, 6.2, 6.3, 6.4, 6.5, 6.6, 6.7, 6.8_

  - [x] 6.2 Write unit tests for correlation analysis
    - Test Pearson correlation with known correlated data
    - Test Spearman correlation with monotonic relationships
    - Test significance threshold filtering
    - Test matrix properties (symmetry, diagonal)
    - _Requirements: 6.1, 6.2, 6.3, 6.4, 6.5, 6.6, 6.7_

  - [x] 6.3 Write property test for correlation matrix
    - **Property 8: Correlation Matrix Symmetry**
    - **Validates: Requirements 6.5, 6.6, 6.7**
    - Test matrix symmetry with random data
    - Test diagonal values equal 1.0
    - Test all values in range [-1, 1]
    - Use hypothesis to generate random parameter matrices

  - [x] 6.4 Implement quality driver identification
    - Implement `identify_quality_drivers()` for multi-batch analysis
    - Correlate process parameters with quality outcomes
    - Sort results by absolute correlation value
    - _Requirements: 6.9, 6.10_

  - [x] 6.5 Write unit tests for quality driver identification
    - Test correlation with quality metrics across batches
    - Test minimum correlation threshold filtering
    - Test sorting by absolute correlation value
    - _Requirements: 6.9, 6.10_

- [x] 7. Implement SPCChartGenerator component
  - [x] 7.1 Implement control limits calculation
    - Implement `calculate_control_limits()` with configurable sigma multiplier
    - Calculate UCL, LCL, center line, and sigma
    - Ensure UCL > center_line > LCL ordering
    - _Requirements: 5.1, 5.2, 5.3_

  - [x] 7.2 Write unit tests for control limits
    - Test control limit calculation with known statistical data
    - Test UCL/LCL ordering property
    - Test sigma multiplier variations (2σ, 3σ)
    - _Requirements: 5.1, 5.2, 5.3_

  - [x] 7.3 Write property test for control limits
    - **Property 5: Control Limits Ordering**
    - **Validates: Requirements 5.2, 5.3**
    - Test LCL < center_line < UCL for random data
    - Test sigma > 0 for all valid inputs
    - Use hypothesis to generate random time-series data

  - [x] 7.4 Implement Western Electric rules detection
    - Implement Rule 1: One point beyond 3σ (critical severity)
    - Implement Rule 2: Nine consecutive points on same side (warning)
    - Implement Rule 3: Six consecutive monotonic points (warning)
    - Implement Rule 4: Fourteen alternating points (info)
    - Implement Rule 5: Two of three beyond 2σ (warning)
    - Implement Rule 6: Four of five beyond 1σ (warning)
    - Implement Rule 7: Fifteen within 1σ (info)
    - Implement Rule 8: Eight beyond 1σ (warning)
    - _Requirements: 5.4, 5.5, 5.6, 5.7, 5.8, 5.9, 5.10, 5.11, 5.12_

  - [x] 7.5 Write unit tests for Western Electric rules
    - Test each rule independently with crafted violation data
    - Test Rule 1 with single point beyond 3σ
    - Test Rule 2 with nine consecutive points on same side
    - Test Rule 3 with six monotonic points
    - Test Rule 4 with fourteen alternating points
    - Test Rule 5 with two of three beyond 2σ
    - Test Rule 6 with four of five beyond 1σ
    - Test Rule 7 with fifteen within 1σ
    - Test Rule 8 with eight beyond 1σ
    - Test violation severity classification
    - _Requirements: 5.5, 5.6, 5.7, 5.8, 5.9, 5.10, 5.11, 5.12_

  - [x] 7.6 Write property test for violation detection
    - **Property 6: Western Electric Violation Validity**
    - **Validates: Requirements 5.5-5.13**
    - Test all violations have valid rule numbers (1-8)
    - Test all violation indices are valid
    - Test all severities are in allowed set
    - Use hypothesis to generate random control chart data

  - [x] 7.7 Implement SPC chart generation with Plotly
    - Implement `generate_chart()` with control limit lines
    - Add violation markers to chart
    - Create interactive Plotly figure
    - Add audit logging for chart generation
    - _Requirements: 5.13, 5.14, 5.15_

  - [x] 7.8 Write unit tests for chart generation
    - Test Plotly figure creation
    - Test control limit lines in figure
    - Test violation markers placement
    - Test chart with no violations
    - _Requirements: 5.13, 5.14, 5.15_

- [x] 8. Checkpoint - Ensure all tests pass
  - Run pytest with coverage report
  - Verify CorrelationAnalyzer and SPCChartGenerator tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 9. Implement BatchAnalyzer core component
  - [x] 9.1 Implement batch comparison functionality
    - Implement `compare_batches()` with 2-20 batch support
    - Query process_data from TimescaleDB
    - Call TimeSeriesUtils for alignment (DTW or interpolation)
    - Calculate deviation scores using Euclidean distance
    - Add audit logging for comparison operations
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 1.8, 1.9, 1.10_

  - [x] 9.2 Write unit tests for batch comparison
    - Test with 2, 5, and 20 batches
    - Test both alignment methods (DTW, interpolation)
    - Test deviation score calculation
    - Test self-comparison returns zero deviation
    - Test error handling for invalid batch_ids
    - Test error handling for < 2 or > 20 batches
    - Mock database queries with synthetic data
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 1.8, 1.9, 1.10_

  - [x] 9.3 Write property test for batch comparison
    - **Property 1: Batch Comparison Determinism**
    - **Validates: Requirements 1.5, 1.7**
    - Test identical inputs produce identical outputs
    - Test deviation scores are deterministic
    - Use hypothesis to generate random batch configurations

  - [x] 9.4 Write property test for deviation scores
    - **Property 2: Deviation Score Non-Negativity**
    - **Validates: Requirements 1.6, 4.2, 4.6, 4.7, 4.8**
    - Test all deviation scores are non-negative
    - Test self-comparison returns exactly zero
    - Use hypothesis to generate random batch data

  - [x] 9.5 Implement deviation score calculation
    - Implement `calculate_deviation_score()` with multivariate distance
    - Normalize scores to 0-100 scale
    - Provide per-parameter breakdown
    - Classify deviation levels (0-10: acceptable, 10-30: moderate, 30+: significant)
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.5, 4.6, 4.7, 4.8, 4.9, 4.10_

  - [x] 9.6 Write unit tests for deviation scoring
    - Test Euclidean distance calculation
    - Test normalization to 0-100 scale
    - Test per-parameter breakdown
    - Test deviation level classification
    - Test error handling for non-existent batches
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.5, 4.6, 4.7, 4.8, 4.9, 4.10_

  - [x] 9.7 Implement golden batch identification
    - Implement `identify_golden_batch()` with composite scoring
    - Use default quality criteria weights (titer: 0.35, viability: 0.25, stability: 0.20, impurities: 0.20)
    - Support custom quality criteria with weight validation
    - Calculate individual criterion scores (normalized 0-100)
    - Select batch with highest composite score
    - Add audit logging for golden batch selection
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7, 2.8, 2.9, 2.10_

  - [x] 9.8 Write unit tests for golden batch identification
    - Test with default quality criteria
    - Test with custom quality criteria
    - Test weight validation (sum to 1.0)
    - Test highest score selection
    - Test score normalization to [0, 100]
    - Test exclusion of non-released batches
    - Mock quality metrics data
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7, 2.8, 2.9, 2.10_

  - [x] 9.9 Write property test for golden batch selection
    - **Property 3: Golden Batch Selection Consistency**
    - **Validates: Requirements 2.4, 2.5, 2.6, 2.7**
    - Test golden batch is always from candidate set
    - Test golden batch has highest score
    - Test all scores in range [0, 100]
    - Use hypothesis to generate random candidate batches

  - [x] 9.10 Implement multivariate analysis (PCA/PLS)
    - Implement `multivariate_analysis()` with scikit-learn PCA
    - Extract specified number of principal components (default 3)
    - Calculate PCA scores, loadings, explained variance
    - Optionally perform PLS regression with target variable
    - Ensure deterministic results with fixed random_state
    - Add audit logging for MVA operations
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7, 3.8, 3.9, 3.10_

  - [x] 9.11 Write unit tests for multivariate analysis
    - Test PCA with 3, 5, and 10 components
    - Test PCA scores shape (n_samples, n_components)
    - Test PCA loadings shape (n_features, n_components)
    - Test explained variance sum <= 1.0
    - Test PLS with target variable
    - Test error handling for n_components > n_features
    - Test error handling for insufficient data
    - Mock batch data with known covariance structure
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7, 3.8, 3.9, 3.10_

  - [x] 9.12 Write property test for PCA
    - **Property 4: PCA Explained Variance Bounds**
    - **Validates: Requirements 3.2, 3.3, 3.4, 3.5**
    - Test explained variance sum in [0, 1]
    - Test correct dimensionality of outputs
    - Use hypothesis to generate random parameter matrices

  - [x] 9.13 Implement multivariate batch evolution tracking
    - Implement `multivariate_batch_evolution()` with rolling window PCA
    - Track PCA scores over time through batch lifecycle
    - Calculate deviation from golden batch over time
    - Return DataFrame with time, PC1, PC2, PC3, deviation_from_golden
    - _Requirements: 3.1, 3.2, 3.3_

  - [x] 9.14 Write unit tests for batch evolution
    - Test rolling window PCA calculation
    - Test time-series output format
    - Test deviation tracking over time
    - _Requirements: 3.1, 3.2, 3.3_

- [x] 10. Checkpoint - Ensure all tests pass
  - Run pytest with coverage report
  - Verify BatchAnalyzer tests pass
  - Verify all property-based tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 11. Implement audit logging and data integrity
  - [x] 11.1 Create AuditLogger class
    - Implement `create_entry()` for immutable audit log entries
    - Record event_time, user_id, action, entity_type, entity_id, details, ip_address
    - Ensure JSON-serializable details
    - Prevent UPDATE/DELETE operations on audit_log table
    - _Requirements: 8.1, 8.2, 8.3, 8.4, 8.5, 8.6, 8.7, 8.8_

  - [x] 11.2 Write unit tests for audit logging
    - Test audit entry creation
    - Test immutability constraints
    - Test JSON serialization of details
    - Test all required fields present
    - _Requirements: 8.1, 8.2, 8.3, 8.4, 8.5, 8.6, 8.7, 8.8_

  - [x] 11.3 Write property test for audit trail
    - **Property 9: Audit Trail Immutability**
    - **Validates: Requirements 2.10, 3.10, 5.15, 6.10, 8.1-8.8**
    - Test every operation creates exactly one audit entry
    - Test audit entries are immutable
    - Use hypothesis to generate random operations

  - [x] 11.4 Implement data integrity verification
    - Implement `calculate_checksum()` for SHA-256 checksums
    - Implement `verify_data_integrity()` for checksum verification
    - Raise DataIntegrityError on checksum mismatch
    - Log critical security events for integrity violations
    - _Requirements: 8.9, 8.10, 8.11, 12.1, 12.2, 12.3, 12.4_

  - [x] 11.5 Write unit tests for data integrity
    - Test SHA-256 checksum calculation
    - Test checksum verification with valid data
    - Test DataIntegrityError on mismatch
    - Test security event logging
    - _Requirements: 8.9, 8.10, 8.11, 12.1, 12.2, 12.3, 12.4_

  - [x] 11.6 Write property test for data integrity
    - **Property 10: Data Integrity Verification**
    - **Validates: Requirements 8.9, 8.10, 8.11, 12.1-12.4**
    - Test all process data has valid checksums
    - Use hypothesis to generate random process data

- [ ] 12. Implement FastAPI endpoints
  - [x] 12.1 Create batch comparison endpoint
    - Implement POST `/api/v1/bioprocess/batches/compare`
    - Use Pydantic validation for request body
    - Call BatchAnalyzer.compare_batches()
    - Return ComparisonResult as JSON
    - Add authentication and authorization checks
    - Add rate limiting (100 requests/minute per user)
    - _Requirements: 1.1-1.10, 11.1, 11.2, 11.3, 11.8_

  - [x] 12.2 Create golden batch identification endpoint
    - Implement POST `/api/v1/bioprocess/batches/golden`
    - Require 'analyst' or 'approver' role
    - Call BatchAnalyzer.identify_golden_batch()
    - Return GoldenBatchResult as JSON
    - _Requirements: 2.1-2.10, 11.4, 11.5, 11.6_

  - [x] 12.3 Create multivariate analysis endpoint
    - Implement POST `/api/v1/bioprocess/batches/{batch_id}/mva`
    - Call BatchAnalyzer.multivariate_analysis()
    - Return MVAResults as JSON (convert numpy arrays to lists)
    - _Requirements: 3.1-3.10_

  - [x] 12.4 Create deviation score endpoint
    - Implement POST `/api/v1/bioprocess/batches/{batch_id}/deviation`
    - Call BatchAnalyzer.calculate_deviation_score()
    - Return deviation scores with classification
    - _Requirements: 4.1-4.10_

  - [x] 12.5 Create SPC chart generation endpoint
    - Implement POST `/api/v1/bioprocess/batches/{batch_id}/spc`
    - Call SPCChartGenerator.generate_chart()
    - Return SPCChartResult with Plotly figure JSON
    - _Requirements: 5.1-5.15_

  - [x] 12.6 Create correlation analysis endpoint
    - Implement POST `/api/v1/bioprocess/batches/{batch_id}/correlation`
    - Call CorrelationAnalyzer.compute_correlation_matrix()
    - Return CorrelationResult as JSON
    - _Requirements: 6.1-6.10_

  - [x] 12.7 Write integration tests for API endpoints
    - Test batch comparison endpoint with test database
    - Test golden batch identification endpoint
    - Test multivariate analysis endpoint
    - Test deviation score endpoint
    - Test SPC chart generation endpoint
    - Test correlation analysis endpoint
    - Test authentication and authorization
    - Test rate limiting
    - Test error responses (404, 422, 500)
    - _Requirements: All requirements_

- [x] 13. Implement performance optimizations
  - [x] 13.1 Add database query optimizations
    - Create composite indexes on (batch_id, time) and (parameter_name, time)
    - Implement query result caching with Redis (TTL: 5 minutes)
    - Use TimescaleDB continuous aggregates for hourly averages
    - Implement data streaming with pandas chunksize for large datasets
    - _Requirements: 10.1, 10.2, 10.3, 10.4, 10.5, 10.6, 10.7_

  - [x] 13.2 Add parallel processing for batch operations
    - Implement parallel deviation score calculations using ThreadPoolExecutor
    - Use IncrementalPCA for large datasets
    - Implement batch comparison parallelization
    - _Requirements: 10.1, 10.2, 10.3, 10.4, 10.5, 10.9_

  - [x] 13.3 Implement caching strategy
    - Cache batch data with Redis (key: `batch:{batch_id}:data:{parameter}`, TTL: 5 min)
    - Cache quality metrics (key: `batch:{batch_id}:quality_metrics`, TTL: 1 hour)
    - Cache PCA models (key: `batch:{batch_id}:pca_model`, TTL: 1 hour)
    - Cache golden batch ID (key: `golden_batch:{product}`, TTL: 24 hours)
    - Implement cache invalidation on data updates
    - _Requirements: 10.10_

  - [x] 13.4 Write performance tests
    - Test batch comparison response time (2-5 batches < 2s, 10-20 batches < 5s)
    - Test golden batch identification response time (< 3s)
    - Test multivariate analysis response time (< 4s)
    - Test deviation score response time (< 1s)
    - Test SPC chart generation response time (< 2s)
    - _Requirements: 10.1, 10.2, 10.3, 10.4, 10.5, 10.6_

- [x] 14. Implement error handling and resilience
  - [x] 14.1 Add database connection retry logic
    - Implement retry decorator with exponential backoff (3 attempts: 1s, 2s, 4s)
    - Handle DatabaseConnectionError gracefully
    - Return 503 status on all retry failures
    - Log connection failures to audit trail
    - _Requirements: 9.11, 9.12_

  - [x] 14.2 Add comprehensive error handling
    - Handle BatchNotFoundError → 404 response
    - Handle InsufficientDataError → 422 response
    - Handle DataIntegrityError → 500 response (log critical event)
    - Handle AlignmentError → 422 response
    - Handle InvalidParameterError → 422 response
    - Provide helpful error messages with context
    - _Requirements: 9.7, 9.8, 9.9, 9.10_

  - [x] 14.3 Write integration tests for error scenarios
    - Test non-existent batch_id handling
    - Test insufficient data handling
    - Test data integrity violation handling
    - Test alignment failure handling
    - Test invalid parameter handling
    - Test database connection failure and retry
    - _Requirements: 9.7, 9.8, 9.9, 9.10, 9.11, 9.12_

- [x] 15. Final integration and end-to-end testing
  - [x] 15.1 Write end-to-end workflow tests
    - Test complete batch comparison workflow (seed DB → API call → verify results)
    - Test golden batch identification workflow
    - Test SPC chart generation workflow with known violations
    - Test multivariate analysis workflow
    - Test correlation analysis workflow
    - Use Docker Compose with test TimescaleDB instance
    - _Requirements: All requirements_

  - [x] 15.2 Verify audit trail completeness
    - Test all operations create audit log entries
    - Test audit log immutability
    - Test audit log contains all required fields
    - _Requirements: 8.1-8.8_

  - [x] 15.3 Run full test suite with coverage report
    - Run all unit tests
    - Run all property-based tests
    - Run all integration tests
    - Verify 80%+ code coverage
    - Generate coverage report

- [x] 16. Final checkpoint - Ensure all tests pass
  - Run complete test suite
  - Verify all endpoints functional
  - Verify all performance targets met
  - Verify all security requirements met
  - Ensure all tests pass, ask the user if questions arise.

## Notes

- Tasks marked with `*` are optional and can be skipped for faster MVP
- Each task references specific requirements for traceability
- Checkpoints ensure incremental validation
- Property tests validate universal correctness properties from design document
- Unit tests validate specific examples and edge cases
- Integration tests verify end-to-end workflows with real database
- Target 80%+ code coverage enforced in CI
- All analytics operations must create audit log entries for GMP compliance
- Use Python 3.11+ with FastAPI, SQLAlchemy, pandas, scikit-learn, TimescaleDB
