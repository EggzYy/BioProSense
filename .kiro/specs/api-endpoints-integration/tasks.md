# Implementation Plan: API Endpoints & Integration (M1.5)

## Overview

Replace stub REST endpoints in `src/api/v1/bioprocess.py` with full database-backed implementations. Wire up all M1.2 batch analytics, M1.3 predictive model endpoints, M1.4 reporting endpoints, WebSocket real-time streaming, and JWT authentication across all routes. All new Pydantic schemas go in `src/schemas/`, endpoint logic stays in `src/api/v1/bioprocess.py`, and integration tests land in `tests/integration/`.

## Tasks

- [x] 1. Add new Pydantic schemas and response models
  - [x] 1.1 Create `BatchDetailResponse`, `ParameterStats`, `BatchComparisonResponse`, `PaginationMeta` schemas in `src/schemas/bioprocess.py`
    - Add `ParameterStats` model with `min`, `max`, `mean`, `std`, `count`, `unit` fields
    - Add `BatchDetailResponse` with all batch fields plus `parameter_summary: dict[str, ParameterStats]`
    - Add `BatchComparisonResponse` with `batch_id`, `reference_batches`, `aligned_timeseries`, `deviation_scores`, `alignment_method`
    - Add `PaginationMeta` with `total`, `page`, `limit` fields
    - _Requirements: 1.1, 1.5, 2.1, 2.2, 4.1, 4.4_

  - [x] 1.2 Create reporting schemas in `src/schemas/bioprocess.py` or a new `src/schemas/reporting.py`
    - Add `SignatureRequest` with `meaning: str` (min_length=1, max_length=500)
    - Add `WeeklyTrendRequest` with optional `week_start` ISO-8601 field
    - Add `MonthlyDashboardRequest` with `year` (2020–2100) and `month` (1–12)
    - Add `ReportSummaryResponse`, `ReportDetailResponse`, `SignatureResponse` models
    - _Requirements: 14.5, 15.1, 16.1, 17.6, 18.1, 18.2_

  - [x] 1.3 Add `ViabilityForecastRequest`, `ImpurityClassificationRequest`, `DownstreamYieldRequest`, `PredictBatchTiterRequest` schemas if not already present in `src/schemas/predictive_models.py`
    - Ensure field validators: `current_day` [1,14], `forecast_hours` [1,48], `prediction_day` [1,14]
    - _Requirements: 10.6, 11.6, 12.6_

- [x] 2. Implement Batch CRUD endpoints
  - [x] 2.1 Implement `list_batches` with filtering and pagination in `src/api/v1/bioprocess.py`
    - Replace stub with dynamic WHERE clause builder for facility, product, quality_status, start_date, end_date
    - Parse ISO-8601 dates; return 422 on invalid format
    - Execute COUNT query for total, SELECT with OFFSET/LIMIT ordered by start_date DESC
    - Enforce `page >= 1`, `1 <= limit <= 500`, default limit 100
    - Return Envelope_Response with BatchSummary list and PaginationMeta
    - Wire `Depends(get_current_user)` for reader-level auth
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 6.3, 7.1_

  - [x] 2.2 Write property tests for list_batches filtering and pagination
    - **Property 1: Filter correctness** — every returned batch matches all specified filters
    - **Property 2: Pagination correctness** — `len(data) <= limit`, meta fields match request, results ordered by start_date DESC
    - **Property 3: Invalid date rejection** — non-ISO-8601 strings return 422
    - **Validates: Requirements 1.2, 1.3, 1.4, 1.5, 1.6**

  - [x] 2.3 Implement `get_batch_details` with parameter summary in `src/api/v1/bioprocess.py`
    - Replace stub with batch lookup by PK; raise `BatchNotFoundError` if None
    - Aggregate ProcessData per parameter using SQL GROUP BY with min, max, avg, stddev, count
    - Set `std` to 0.0 when stddev returns None (single data point)
    - Return BatchDetailResponse in Envelope_Response
    - Wire `Depends(get_current_user)` for reader-level auth
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 6.3, 7.1_

  - [x] 2.4 Write property test for batch detail parameter statistics
    - **Property 4: Batch detail parameter statistics completeness** — each parameter has min, max, mean, std, count, unit consistent with underlying data
    - **Property 5: Non-existent batch returns 404** — any non-existent batch_id returns 404 with BatchNotFoundError
    - **Validates: Requirements 2.1, 2.2, 2.3**

  - [x] 2.5 Implement `compare_batch` endpoint in `src/api/v1/bioprocess.py`
    - Replace stub with BatchAnalyzer integration
    - If `reference_batches` is None, auto-select golden batch via `identify_golden_batch()`
    - Call `compare_batches()` and `calculate_deviation_score()`
    - Return BatchComparisonResponse in Envelope_Response
    - Wire `Depends(get_current_user)` for reader-level auth
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.5, 6.3, 7.1_

  - [x] 2.6 Write property tests for batch comparison
    - **Property 9: Comparison with explicit references** — returned reference_batches matches specified IDs
    - **Property 10: Comparison response completeness** — response includes aligned_timeseries, deviation_scores, reference_batches, alignment_method
    - **Validates: Requirements 4.1, 4.2, 4.4**

- [x] 3. Implement Predictive Model endpoints
  - [x] 3.1 Implement `predict_batch_titer` endpoint in `src/api/v1/bioprocess.py`
    - Replace stub with full implementation: validate batch exists and is in-progress
    - Query process data up to prediction_day cutoff
    - Build feature DataFrame via feature_engineering module
    - Call `TiterPredictor.predict(features_df)`
    - Create audit log entry with action="titer_prediction"
    - Return 404 for missing batch, 422 for non-in-progress or insufficient data, 503 for MLflow unavailable
    - Wire `Depends(require_role("analyst"))` auth
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7, 6.4, 7.1, 8.1_

  - [x] 3.2 Write property tests for titer prediction
    - **Property 6: Non-in-progress batch prediction rejection** — batch with status != "pending" or end_date not null returns 422
    - **Property 7: Prediction day range validation** — prediction_day outside [1,14] returns 422
    - **Property 8: Audit log creation on prediction** — successful prediction creates audit entry with model name, version, batch_id, user_id, IP
    - **Validates: Requirements 3.3, 3.5, 3.6, 8.1**

  - [x] 3.3 Implement `predict_viability` endpoint in `src/api/v1/bioprocess.py`
    - Delegate to `ViabilityTrajectoryModel.forecast(batch_id, current_day, forecast_hours)`
    - Build PredictionResult with alert_triggered, alert_time, forecast_horizon_hours
    - Create audit log entry
    - Return 404 for missing batch, 422 for insufficient data
    - Wire `Depends(require_role("analyst"))` auth
    - _Requirements: 10.1, 10.2, 10.3, 10.4, 10.5, 10.6, 6.4, 8.1_

  - [x] 3.4 Write property test for viability prediction
    - **Property 16: Viability forecast response completeness** — response includes alert_triggered (bool), alert_time (str|null), forecast_horizon_hours (int), forecast array, model_name, model_version
    - **Validates: Requirements 10.1, 10.4**

  - [x] 3.5 Implement `classify_impurity` endpoint in `src/api/v1/bioprocess.py`
    - Run FeatureEngineer.engineer_features(batch_id, prediction_day)
    - Validate features via InputValidator
    - Call ImpurityClassifier.classify(features_df)
    - Return classification (accept/reject), confidence, impurity_predictions
    - Create audit log entry
    - Return 404 for missing batch, 422 for insufficient data or outlier input
    - Wire `Depends(require_role("analyst"))` auth
    - _Requirements: 11.1, 11.2, 11.3, 11.4, 11.5, 11.6, 6.4, 8.1_

  - [x] 3.6 Write property test for impurity classification
    - **Property 17: Impurity classification response completeness** — classification in {"accept","reject"}, confidence in [0,1], impurity_predictions dict present
    - **Validates: Requirements 11.1, 11.4**

  - [x] 3.7 Implement `predict_downstream_yield` endpoint in `src/api/v1/bioprocess.py`
    - Run FeatureEngineer.engineer_features(batch_id, prediction_day)
    - Validate features via InputValidator
    - Call DownstreamYieldModel.predict_yield(features_df)
    - Return predicted_yield_pct, confidence_interval_90, risk_level
    - Create audit log entry
    - Return 404 for missing batch, 422 for insufficient data or outlier input
    - Wire `Depends(require_role("analyst"))` auth
    - _Requirements: 12.1, 12.2, 12.3, 12.4, 12.5, 12.6, 6.4, 8.1_

  - [x] 3.8 Write property test for downstream yield prediction
    - **Property 18: Downstream yield response completeness** — predicted_yield_pct is float, confidence_interval_90 has lower < upper (when present), risk_level is string
    - **Validates: Requirements 12.1, 12.4**

  - [x] 3.9 Implement `get_psi_score` model drift monitoring endpoint in `src/api/v1/bioprocess.py`
    - Call `ModelMonitor.calculate_psi(model_name, window_days)`
    - Return psi_score, drift_detected (true when PSI >= 0.2), window_days, timestamp
    - Default window_days to 30
    - Return 422 for unrecognized model or insufficient data
    - Wire `Depends(get_current_user)` for reader-level auth
    - _Requirements: 13.1, 13.2, 13.3, 13.4, 6.3_

  - [x] 3.10 Write property test for PSI drift detection
    - **Property 19: PSI drift detection threshold** — drift_detected is true iff psi_score >= 0.2
    - **Validates: Requirement 13.2**

- [x] 4. Checkpoint — Ensure all batch CRUD and prediction endpoint tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 5. Implement Reporting endpoints
  - [x] 5.1 Implement `generate_batch_report` endpoint in `src/api/v1/bioprocess.py`
    - Instantiate ReportOrchestrator with DB session, AuditLogger, DataIntegrityVerifier
    - Call orchestrator.generate_batch_report(batch_id, user_id, ip_address)
    - Return ReportRecord metadata in Envelope_Response
    - Return 404 for missing batch, 422 for DataIntegrityError
    - Wire `Depends(require_role("analyst"))` auth
    - _Requirements: 14.1, 14.2, 14.3, 14.4, 14.5, 14.6, 6.4_

  - [x] 5.2 Write property tests for batch report generation
    - **Property 20: Report generation audit trail** — at least two audit entries (started + completed/failed)
    - **Property 21: Data integrity gate for reports** — checksum mismatch prevents report generation, returns 422
    - **Validates: Requirements 14.2, 14.6**

  - [x] 5.3 Implement `generate_weekly_trend` endpoint in `src/api/v1/bioprocess.py`
    - Parse optional week_start as ISO-8601 date; default to previous Monday
    - Call orchestrator.generate_weekly_trend(week_start)
    - Return ReportRecord metadata
    - Wire `Depends(require_role("analyst"))` auth
    - _Requirements: 15.1, 15.2, 15.3, 6.4_

  - [x] 5.4 Implement `generate_monthly_dashboard` endpoint in `src/api/v1/bioprocess.py`
    - Validate month in [1, 12]
    - Call orchestrator.generate_monthly_dashboard(year, month)
    - Return ReportRecord metadata with KPI summary
    - Wire `Depends(require_role("analyst"))` auth
    - _Requirements: 16.1, 16.2, 16.3, 6.4_

  - [x] 5.5 Implement `apply_signature` electronic signature endpoint in `src/api/v1/bioprocess.py`
    - Instantiate SignatureService with DB session and AuditLogger
    - Call signature_service.apply_signature(report_id, user, meaning, ip_address)
    - Return ElectronicSignature record in Envelope_Response
    - Return 404 for missing report, 422 for InvalidSignatureStateError, 409 for DuplicateSignatureError
    - Wire auth: validate user has analyst or approver role
    - _Requirements: 17.1, 17.2, 17.3, 17.4, 17.5, 17.6, 17.7, 6.4, 6.5_

  - [x] 5.6 Write property tests for electronic signature workflow
    - **Property 22: Signature state machine correctness** — generated→analyst_signed→approved; wrong-state returns 422; duplicate returns 409
    - **Property 23: Signature record completeness** — record contains user_id, full_name, role, meaning, ip_address, signed_at
    - **Validates: Requirements 17.2, 17.3, 17.4, 17.6**

  - [x] 5.7 Implement `list_reports`, `get_report`, `get_report_signatures` endpoints in `src/api/v1/bioprocess.py`
    - list_reports: dynamic WHERE clause from report_type, batch_id, status filters; paginate
    - get_report: fetch by PK with eager-loaded signatures; 404 if not found
    - get_report_signatures: delegate to SignatureService.get_signatures(report_id)
    - Wire `Depends(get_current_user)` for reader-level auth
    - _Requirements: 18.1, 18.2, 18.3, 18.4, 6.3_

  - [x] 5.8 Write property test for report listing filters
    - **Property 24: Report listing filter correctness** — every returned report matches all specified filter values
    - **Validates: Requirement 18.1**

  - [x] 5.9 Implement `download_report` endpoint in `src/api/v1/bioprocess.py`
    - Fetch ReportRecord by PK; 404 if not found
    - Verify file exists on disk; 404 if missing
    - Return FileResponse with Content-Type: application/pdf
    - Wire `Depends(get_current_user)` for reader-level auth
    - _Requirements: 19.1, 19.2, 19.3, 6.3_

  - [x] 5.10 Write property test for report download
    - **Property 25: Report download content type** — successful download has Content-Type application/pdf; missing file returns 404
    - **Validates: Requirements 19.1, 19.3**

- [x] 6. Checkpoint — Ensure all reporting endpoint tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 7. Implement WebSocket real-time streaming
  - [x] 7.1 Implement `realtime_stream` WebSocket endpoint in `src/api/v1/bioprocess.py`
    - Authenticate via `token` query parameter (JWT validation); close with 1008 on failure
    - Create Kafka consumer subscribed to `bioprocess.sensor-data` topic
    - Filter messages by bioreactor_id field
    - Send matching SensorReading as JSON text frame
    - Send ping frame every 30 seconds with type="ping" and UTC timestamp
    - Clean up Kafka consumer on disconnect (finally block)
    - Close with 1011 on Kafka broker failure
    - _Requirements: 5.1, 5.2, 5.3, 5.4, 5.5, 5.6, 6.6_

  - [x] 7.2 Write property tests for WebSocket streaming
    - **Property 11: WebSocket message filtering by bioreactor ID** — only messages matching requested bioreactor_id are forwarded
    - **Property 12: WebSocket invalid token rejection** — missing/invalid JWT closes with code 1008
    - **Validates: Requirements 5.2, 5.5**

- [x] 8. Wire JWT authentication across all routes
  - [x] 8.1 Add auth dependencies to all endpoints in `src/api/v1/bioprocess.py`
    - Add `Depends(get_current_user)` to all GET endpoints (reader-level)
    - Add `Depends(require_role("analyst"))` to all POST prediction and report generation endpoints
    - Signature endpoint: validate analyst or approver role
    - Verify `/health` remains unauthenticated
    - _Requirements: 6.1, 6.2, 6.3, 6.4, 6.5, 6.6_

  - [x] 8.2 Write property tests for authentication and RBAC
    - **Property 13: Authentication enforcement** — all endpoints except /health return 401 without token
    - **Property 14: Role-based access control** — reader can GET but not POST predictions; analyst can POST; approver can sign
    - **Validates: Requirements 6.1, 6.2, 6.3, 6.4, 6.5**

- [x] 9. Ensure envelope response format consistency
  - [x] 9.1 Verify all endpoints return standard Envelope_Response format
    - Confirm success responses use `{"success": true, "data": ...}` format
    - Confirm error responses use `{"success": false, "error": ..., "error_type": ...}` format
    - Verify centralized exception handlers in `src/main.py` cover BatchNotFoundError, InsufficientDataError, ReportNotFoundError, InvalidSignatureStateError, DuplicateSignatureError, DataIntegrityError
    - Add any missing exception handlers
    - _Requirements: 7.1, 7.2, 7.3, 7.4_

  - [x] 9.2 Write property test for envelope response format
    - **Property 15: Envelope response format consistency** — all success responses have success=true+data, all errors have success=false+error+error_type
    - **Validates: Requirements 7.1, 7.2**

- [x] 10. Checkpoint — Ensure all unit and property tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 11. Write integration tests
  - [x] 11.1 Create test fixtures and database seeding in `tests/integration/conftest.py`
    - Seed 5 fixture batches with varying quality statuses (3 released, 1 rejected, 1 pending/in-progress)
    - Seed 14 days of hourly process data across pH, DO, temperature parameters per batch
    - Create auth fixtures for reader, analyst, and approver roles
    - Set up httpx.AsyncClient with FastAPI TestClient
    - _Requirements: 9.5_

  - [x] 11.2 Write integration tests for batch CRUD endpoints in `tests/integration/test_api_batches.py`
    - Test list_batches with filters and pagination against real DB
    - Test get_batch_details returns parameter_summary with correct stats
    - Test compare_batch with auto golden batch and explicit references
    - Test 404 for non-existent batch
    - Verify response payloads conform to Pydantic schemas via model_validate()
    - _Requirements: 9.1, 9.2, 9.3_

  - [x] 11.3 Write integration tests for all prediction endpoints in `tests/integration/test_api_predictions.py`
    - Test predict_titer returns valid response with seeded data
    - Test predict_viability returns forecast with alert fields
    - Test classify_impurity returns classification and confidence
    - Test predict_downstream_yield returns yield_pct and risk_level
    - Test get_psi_score returns drift status
    - Test 422 for non-in-progress batch, insufficient data
    - Verify audit log entries created for each prediction
    - _Requirements: 9.1, 9.2, 9.3_

  - [x] 11.4 Write integration tests for reporting endpoints in `tests/integration/test_api_reports.py`
    - Test generate_batch_report produces ReportRecord with status "generated"
    - Test generate_weekly_trend and generate_monthly_dashboard
    - Test electronic signature workflow: analyst sign → approver sign → status "approved"
    - Test list_reports with filters returns correct subsets
    - Test get_report includes signatures
    - Test download_report returns PDF bytes
    - Test 404 for missing report, 422 for wrong signature state, 409 for duplicate signature
    - _Requirements: 9.1, 9.2, 9.3_

  - [x] 11.5 Write integration tests for auth enforcement in `tests/integration/test_api_auth.py`
    - Test all endpoints return 401 without token
    - Test reader can access GET endpoints but not POST prediction/report endpoints (403)
    - Test analyst can access POST prediction and report endpoints
    - Test approver can sign reports
    - Verify /health is accessible without auth
    - _Requirements: 9.4_

  - [x] 11.6 Write integration test for WebSocket streaming in `tests/integration/test_api_websocket.py`
    - Test WebSocket connects with valid token and receives sensor data
    - Test WebSocket rejects invalid token with close code 1008
    - Test ping frames are sent periodically
    - _Requirements: 9.2_

- [x] 12. Final checkpoint — Ensure all tests (integration, performance, property, unit, ...) pass and coverage ≥80%
  - Ensure all tests pass, ask the user if questions arise.
  - Run `poetry run pytest tests/ --cov=src/api --cov-report=term-missing` and verify ≥80% coverage on `src/api/` package
  - _Requirements: 9.1_

## Notes

- Each task references specific requirements for traceability
- Checkpoints ensure incremental validation
- Property tests validate universal correctness properties from the design document
- Unit tests validate specific examples and edge cases
- Integration tests require `docker compose up` for TimescaleDB and Kafka
- All endpoints use async SQLAlchemy sessions — no blocking I/O in the event loop
