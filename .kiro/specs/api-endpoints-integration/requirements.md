# Requirements Document

## Introduction

This document defines the requirements for the BioProSense API Endpoints & Integration feature (M1.5). The feature replaces stub REST endpoints with full database-backed implementations, exposes all M1.2 batch analytics operations, all M1.3 predictive model endpoints (titer, viability, impurity, downstream yield, model monitoring), all M1.4 automated reporting endpoints (batch reports, weekly/monthly summaries, electronic signatures), adds a WebSocket real-time streaming endpoint, enforces JWT authentication across all routes, ensures OpenAPI documentation completeness, and provides integration tests with ≥80% coverage on the `api/` package.

## Glossary

- **API_Router**: The FastAPI router that handles HTTP and WebSocket requests at the `/api/v1/bioprocess/` path prefix.
- **Batch_Query_Service**: The component that executes filtered, paginated queries against the `batches` table in TimescaleDB.
- **Batch_Detail_Service**: The component that fetches a single batch record and computes per-parameter aggregate statistics from process data.
- **Titer_Prediction_Service**: The component that validates batch state, builds feature DataFrames, invokes the TiterPredictor ML model, and creates audit log entries.
- **Batch_Comparison_Service**: The component that compares a target batch against reference batches using the BatchAnalyzer, returning aligned time-series and deviation scores.
- **WebSocket_Stream_Handler**: The component that authenticates WebSocket connections and streams Kafka sensor readings filtered by bioreactor ID.
- **Auth_Middleware**: The JWT authentication layer that validates tokens and enforces role-based access control on all endpoints except `/health`.
- **Envelope_Response**: The standard API response format `{"success": bool, "data": ..., "error": ...}`.
- **PaginationMeta**: Metadata object containing `total`, `page`, and `limit` fields returned with paginated list responses.
- **BatchSummary**: A Pydantic response model containing core batch fields for list responses.
- **BatchDetailResponse**: A Pydantic response model extending batch fields with a `parameter_summary` dictionary of per-parameter statistics.
- **TiterPredictionRequest**: A Pydantic request model with a `prediction_day` field constrained to [1, 14].
- **TiterPredictionResponse**: A Pydantic response model containing `predicted_titer_g_l`, `confidence_interval_90`, and `model_version`.
- **BatchComparisonResponse**: A Pydantic response model containing `aligned_timeseries`, `deviation_scores`, and `reference_batches`.
- **AuditLogger**: The component that creates immutable audit log entries for GMP compliance (21 CFR Part 11).
- **QualityStatus**: An enumeration with values `"pending"`, `"released"`, `"rejected"` representing batch lifecycle states.
- **Viability_Prediction_Service**: The component that invokes the ViabilityTrajectoryModel (LSTM) to forecast cell viability and detect early warning alerts.
- **Impurity_Classification_Service**: The component that invokes the ImpurityClassifier (Random Forest) to classify batch impurity levels as accept/reject.
- **Downstream_Yield_Prediction_Service**: The component that invokes the DownstreamYieldModel (GBM) to predict chromatography step yield.
- **Model_Monitor_Service**: The component that calculates PSI drift scores for deployed models and reports drift status.
- **Report_Generation_Service**: The component that orchestrates PDF report generation (batch, weekly trend, monthly dashboard) via the ReportOrchestrator.
- **Signature_Service**: The component that manages 21 CFR Part 11 electronic signatures with a two-step sign-off workflow (analyst review → supervisor approval).
- **ReportRecord**: An ORM model representing report metadata including type, status, file path, checksum, and generation timestamp.
- **ReportStatus**: An enumeration with values `"generating"`, `"generated"`, `"analyst_signed"`, `"approved"`, `"failed"` representing report lifecycle states.
- **ElectronicSignature**: An ORM model representing a 21 CFR Part 11 electronic signature with user_id, role, meaning, IP address, and timestamp.
- **ViabilityForecastRequest**: A Pydantic request model with `batch_id`, `current_day` [1,14], and `forecast_hours` [1,48].
- **ImpurityClassificationRequest**: A Pydantic request model with `batch_id` and `prediction_day` [1,14].
- **DownstreamYieldRequest**: A Pydantic request model with `batch_id` and `prediction_day` [1,14].
- **SignatureRequest**: A Pydantic request model with `meaning` (free-text description of signature purpose).

## Requirements

### Requirement 1: List Batches with Filtering and Pagination

**User Story:** As a bioprocess engineer, I want to list batches with optional filters and pagination, so that I can browse and locate specific batch records efficiently.

#### Acceptance Criteria

1. WHEN a user sends a GET request to `/api/v1/bioprocess/batches` with valid authentication, THE Batch_Query_Service SHALL return an Envelope_Response containing a list of BatchSummary objects and a PaginationMeta object.
2. WHEN the `facility`, `product`, or `quality_status` query parameters are provided, THE Batch_Query_Service SHALL return only batches matching all specified filter values.
3. WHEN the `start_date` and `end_date` query parameters are provided as valid ISO-8601 strings, THE Batch_Query_Service SHALL return only batches whose `start_date` falls within the specified range (inclusive).
4. WHEN the `page` and `limit` query parameters are provided, THE Batch_Query_Service SHALL return at most `limit` results starting from the offset `(page - 1) * limit`, ordered by `start_date` descending.
5. THE PaginationMeta SHALL contain a `total` field reflecting the count of all matching rows across all pages, a `page` field equal to the requested page, and a `limit` field equal to the requested limit.
6. WHEN the `start_date` or `end_date` query parameter is not a valid ISO-8601 string, THE Batch_Query_Service SHALL return a 422 response with a descriptive error message.
7. THE Batch_Query_Service SHALL enforce `page >= 1` and `1 <= limit <= 500` with a default limit of 100.

### Requirement 2: Get Batch Details with Parameter Summary

**User Story:** As a bioprocess engineer, I want to retrieve full details for a specific batch including process parameter statistics, so that I can review batch performance at a glance.

#### Acceptance Criteria

1. WHEN a user sends a GET request to `/api/v1/bioprocess/batches/{batch_id}` with valid authentication, THE Batch_Detail_Service SHALL return an Envelope_Response containing a BatchDetailResponse object.
2. THE BatchDetailResponse SHALL include all batch fields and a `parameter_summary` dictionary keyed by parameter name, where each entry contains `min`, `max`, `mean`, `std`, `count`, and `unit` values.
3. WHEN the requested `batch_id` does not exist in the database, THE Batch_Detail_Service SHALL return a 404 Envelope_Response with `error_type` set to `"BatchNotFoundError"` and the `batch_id` in the error context.
4. WHEN a parameter has only one data point, THE Batch_Detail_Service SHALL set the `std` value to 0.0 for that parameter.
5. THE Batch_Detail_Service SHALL compute parameter statistics using database-level aggregate functions (min, max, avg, stddev, count) rather than loading all rows into application memory.

### Requirement 3: Predict Batch Titer

**User Story:** As a process analyst, I want to predict the final titer for an in-progress batch, so that I can make proactive process decisions based on ML model forecasts.

#### Acceptance Criteria

1. WHEN an analyst sends a POST request to `/api/v1/bioprocess/batches/{batch_id}/predict-titer` with a valid TiterPredictionRequest body, THE Titer_Prediction_Service SHALL return an Envelope_Response containing a TiterPredictionResponse object.
2. WHEN the requested batch does not exist, THE Titer_Prediction_Service SHALL return a 404 response.
3. WHEN the requested batch has `quality_status` other than `"pending"` or has a non-null `end_date`, THE Titer_Prediction_Service SHALL return a 422 response indicating the batch is not in-progress.
4. WHEN no process data rows exist for the batch up to the `prediction_day` cutoff, THE Titer_Prediction_Service SHALL return a 422 response with an InsufficientDataError.
5. WHEN a prediction is successfully generated, THE Titer_Prediction_Service SHALL create an audit log entry with action `"titer_prediction"`, the `batch_id`, the `prediction_day`, the `predicted_titer_g_l`, and the `model_version`.
6. THE Titer_Prediction_Service SHALL accept `prediction_day` values in the range [1, 14] and reject values outside this range with a 422 validation error.
7. IF the TiterPredictor model is unavailable from MLflow, THEN THE Titer_Prediction_Service SHALL return a 503 response indicating the prediction model is temporarily unavailable.

### Requirement 4: Compare Batch Against References

**User Story:** As a bioprocess engineer, I want to compare a batch against reference batches, so that I can identify deviations from expected process behavior.

#### Acceptance Criteria

1. WHEN a user sends a GET request to `/api/v1/bioprocess/batches/{batch_id}/comparison` with valid authentication, THE Batch_Comparison_Service SHALL return an Envelope_Response containing a BatchComparisonResponse object.
2. WHEN the `reference_batches` query parameter is provided, THE Batch_Comparison_Service SHALL compare the target batch against the specified reference batch IDs.
3. WHEN the `reference_batches` query parameter is not provided, THE Batch_Comparison_Service SHALL auto-select a golden batch using the BatchAnalyzer `identify_golden_batch()` method.
4. THE BatchComparisonResponse SHALL include `aligned_timeseries` data, `deviation_scores` per parameter, the list of `reference_batches` used, and the `alignment_method`.
5. WHEN the requested `batch_id` does not exist, THE Batch_Comparison_Service SHALL return a 404 response.

### Requirement 5: WebSocket Real-Time Sensor Streaming

**User Story:** As a bioprocess engineer, I want to receive real-time sensor data for a specific bioreactor via WebSocket, so that I can monitor process parameters as they are measured.

#### Acceptance Criteria

1. WHEN a client connects to `/api/v1/bioprocess/realtime/{bioreactor_id}/stream` with a valid JWT token in the `token` query parameter, THE WebSocket_Stream_Handler SHALL accept the connection and begin streaming sensor readings.
2. WHEN a Kafka message is received on the `bioprocess.sensor-data` topic with a `bioreactor_id` matching the requested bioreactor, THE WebSocket_Stream_Handler SHALL forward the sensor reading as a JSON text frame to the client.
3. WHILE a WebSocket connection is active, THE WebSocket_Stream_Handler SHALL send a ping frame containing a `type` of `"ping"` and a UTC `timestamp` every 30 seconds.
4. WHEN the client disconnects, THE WebSocket_Stream_Handler SHALL close the Kafka consumer and release all associated resources.
5. IF the JWT token in the query parameter is missing or invalid, THEN THE WebSocket_Stream_Handler SHALL close the connection with WebSocket close code 1008 (Policy Violation).
6. IF the Kafka broker becomes unreachable during streaming, THEN THE WebSocket_Stream_Handler SHALL close the WebSocket connection with close code 1011 (Internal Error) and log the error.

### Requirement 6: JWT Authentication and Role-Based Access Control

**User Story:** As a system administrator, I want all API endpoints to require JWT authentication with role-based access control, so that only authorized users can access sensitive bioprocess data and operations.

#### Acceptance Criteria

1. THE Auth_Middleware SHALL require a valid JWT token for all API endpoints except the `/health` endpoint.
2. WHEN a request is made without a valid JWT token, THE Auth_Middleware SHALL return a 401 response.
3. WHEN an authenticated user with the `reader` role accesses GET endpoints (`/batches`, `/batches/{id}`, `/batches/{id}/comparison`, `/reports`, `/reports/{id}`, `/reports/{id}/signatures`, `/monitor/psi/{model_name}`), THE Auth_Middleware SHALL permit the request.
4. WHEN an authenticated user without the `analyst` role sends a POST request to any prediction endpoint or report generation endpoint, THE Auth_Middleware SHALL return a 403 response.
5. WHEN an authenticated user without the `approver` role attempts to apply an approver-level signature, THE Signature_Service SHALL return a 403 response.
6. WHEN a WebSocket connection is attempted, THE Auth_Middleware SHALL validate the JWT token provided in the `token` query parameter rather than the Authorization header.

### Requirement 7: Standard API Response Format

**User Story:** As an API consumer, I want all endpoints to return responses in a consistent envelope format, so that I can write predictable client-side parsing logic.

#### Acceptance Criteria

1. THE API_Router SHALL return all successful responses in the Envelope_Response format with `success` set to `true` and the result in the `data` field.
2. THE API_Router SHALL return all error responses in the Envelope_Response format with `success` set to `false`, a descriptive `error` message, and an `error_type` field.
3. WHEN a BatchNotFoundError occurs, THE API_Router SHALL return a 404 Envelope_Response with `error_type` set to `"BatchNotFoundError"`.
4. WHEN an InsufficientDataError occurs, THE API_Router SHALL return a 422 Envelope_Response with the operation context in the error details.

### Requirement 8: Audit Logging for Predictions

**User Story:** As a quality assurance manager, I want all prediction operations to be audit-logged, so that the platform maintains GMP compliance under 21 CFR Part 11.

#### Acceptance Criteria

1. WHEN a titer prediction is executed, THE AuditLogger SHALL create an immutable audit log entry containing the action, entity type, entity ID, user ID, prediction details, and the client IP address.
2. THE AuditLogger SHALL store audit entries as append-only records that cannot be modified or deleted after creation.

### Requirement 9: Integration Test Coverage

**User Story:** As a developer, I want integration tests covering the full request/response cycle for all endpoints, so that I can verify end-to-end correctness with real infrastructure.

#### Acceptance Criteria

1. THE integration test suite SHALL achieve at least 80% code coverage on the `src/api/` package.
2. THE integration test suite SHALL test the full request/response cycle for all endpoints (batch CRUD, all four prediction models, model monitoring, report generation, electronic signatures, WebSocket stream) against a real database and Kafka instance.
3. THE integration test suite SHALL verify that all response payloads conform to their respective Pydantic schema definitions using `model_validate()`.
4. THE integration test suite SHALL verify that authentication is enforced on all endpoints except `/health`.
5. THE integration test suite SHALL seed the test database with at least 5 fixture batches with varying quality statuses and 14 days of hourly process data across multiple parameters.

### Requirement 10: Predict Viability Trajectory

**User Story:** As a process analyst, I want to forecast cell viability trajectory for an in-progress batch, so that I can receive early warnings before viability drops below critical thresholds.

#### Acceptance Criteria

1. WHEN an analyst sends a POST request to `/api/v1/bioprocess/batches/{batch_id}/predict-viability` with a valid ViabilityForecastRequest body, THE Viability_Prediction_Service SHALL return an Envelope_Response containing the forecast trajectory, alert status, and model version.
2. WHEN the requested batch does not exist, THE Viability_Prediction_Service SHALL return a 404 response.
3. WHEN no sufficient process data exists for the batch, THE Viability_Prediction_Service SHALL return a 422 response with an InsufficientDataError.
4. THE response SHALL include `alert_triggered` (boolean), `alert_time` (ISO-8601 or null), and `forecast_horizon_hours` fields.
5. WHEN a viability prediction is successfully generated, THE AuditLogger SHALL create an audit log entry with action details including model name, model version, batch_id, and forecast parameters.
6. THE ViabilityForecastRequest SHALL accept `current_day` values in [1, 14] and `forecast_hours` values in [1, 48].

### Requirement 11: Classify Batch Impurity

**User Story:** As a process analyst, I want to classify batch impurity levels, so that I can make early accept/reject decisions based on ML model predictions.

#### Acceptance Criteria

1. WHEN an analyst sends a POST request to `/api/v1/bioprocess/batches/{batch_id}/classify-impurity` with a valid ImpurityClassificationRequest body, THE Impurity_Classification_Service SHALL return an Envelope_Response containing the classification result, confidence score, and model version.
2. WHEN the requested batch does not exist, THE Impurity_Classification_Service SHALL return a 404 response.
3. WHEN no sufficient process data exists for the batch, THE Impurity_Classification_Service SHALL return a 422 response with an InsufficientDataError.
4. THE response SHALL include `classification` (accept/reject), `confidence` (float), and `impurity_predictions` (per-impurity-type breakdown).
5. WHEN an impurity classification is successfully generated, THE AuditLogger SHALL create an audit log entry with the classification result and model version.
6. THE ImpurityClassificationRequest SHALL accept `prediction_day` values in the range [1, 14].

### Requirement 12: Predict Downstream Yield

**User Story:** As a process analyst, I want to predict chromatography step yield for a batch, so that I can identify batches likely to underperform downstream early in the process.

#### Acceptance Criteria

1. WHEN an analyst sends a POST request to `/api/v1/bioprocess/batches/{batch_id}/predict-downstream-yield` with a valid DownstreamYieldRequest body, THE Downstream_Yield_Prediction_Service SHALL return an Envelope_Response containing the predicted yield percentage, confidence interval, risk level, and model version.
2. WHEN the requested batch does not exist, THE Downstream_Yield_Prediction_Service SHALL return a 404 response.
3. WHEN no sufficient process data exists for the batch, THE Downstream_Yield_Prediction_Service SHALL return a 422 response with an InsufficientDataError.
4. THE response SHALL include `predicted_yield_pct` (float), `confidence_interval_90` (lower/upper), and `risk_level` (string).
5. WHEN a downstream yield prediction is successfully generated, THE AuditLogger SHALL create an audit log entry with the prediction result and model version.
6. THE DownstreamYieldRequest SHALL accept `prediction_day` values in the range [1, 14].

### Requirement 13: Model Drift Monitoring

**User Story:** As a data scientist, I want to query PSI drift scores for deployed models, so that I can monitor model health and trigger retraining when drift is detected.

#### Acceptance Criteria

1. WHEN a user sends a GET request to `/api/v1/bioprocess/monitor/psi/{model_name}` with valid authentication, THE Model_Monitor_Service SHALL return an Envelope_Response containing the PSI score, drift detection status, and monitoring window.
2. THE response SHALL include `model_name`, `psi_score` (float), `window_days` (int), `drift_detected` (boolean, true when PSI ≥ 0.2), and `timestamp`.
3. WHEN the model name is not recognized or insufficient prediction data exists, THE Model_Monitor_Service SHALL return a 422 response.
4. THE `window_days` query parameter SHALL default to 30 if not provided.

### Requirement 14: Generate Batch Report

**User Story:** As a quality assurance manager, I want to generate a GMP-compliant PDF batch report, so that I can document batch performance with full data integrity verification.

#### Acceptance Criteria

1. WHEN an analyst sends a POST request to `/api/v1/bioprocess/reports/batch/{batch_id}` with valid authentication, THE Report_Generation_Service SHALL generate a PDF batch report and return an Envelope_Response containing the ReportRecord metadata.
2. THE Report_Generation_Service SHALL verify data integrity (SHA-256 checksums) before generating the report. WHEN a checksum mismatch is detected, THE service SHALL return a 422 response with a DataIntegrityError.
3. WHEN the requested batch does not exist, THE Report_Generation_Service SHALL return a 404 response.
4. THE generated report SHALL include batch summary, process parameter trends, SPC violations, quality outcomes, and LIMS analytical results (when available).
5. THE ReportRecord response SHALL include `id`, `report_type`, `batch_id`, `title`, `status`, `file_path`, `file_checksum`, `generated_by`, and `generated_at`.
6. THE Report_Generation_Service SHALL create audit log entries for both the start and completion (or failure) of report generation.

### Requirement 15: Generate Weekly Trend Report

**User Story:** As a manufacturing manager, I want to generate weekly trend summary reports, so that I can review manufacturing performance over the past week.

#### Acceptance Criteria

1. WHEN an analyst sends a POST request to `/api/v1/bioprocess/reports/weekly-trend` with an optional `week_start` ISO-8601 date parameter, THE Report_Generation_Service SHALL generate a weekly trend PDF and return the ReportRecord metadata.
2. WHEN `week_start` is not provided, THE Report_Generation_Service SHALL default to the previous Monday-to-Sunday period.
3. THE weekly trend report SHALL include batch count, mean titer, mean viability, SPC violation count, batches released, and batches rejected for the period.

### Requirement 16: Generate Monthly Dashboard Report

**User Story:** As a manufacturing manager, I want to generate monthly manufacturing performance dashboards, so that I can review KPIs including OEE proxy, right-first-time rate, and titer vs. target.

#### Acceptance Criteria

1. WHEN an analyst sends a POST request to `/api/v1/bioprocess/reports/monthly-dashboard` with `year` and `month` parameters, THE Report_Generation_Service SHALL generate a monthly dashboard PDF and return the ReportRecord metadata.
2. THE monthly dashboard SHALL include OEE proxy, right-first-time rate, average titer vs. target, batch count, and batches on target.
3. WHEN no batches exist for the specified month, THE Report_Generation_Service SHALL generate a report with zero-value KPIs rather than returning an error.

### Requirement 17: Electronic Signature Workflow

**User Story:** As a quality assurance manager, I want to apply 21 CFR Part 11 compliant electronic signatures to reports, so that the platform maintains GMP compliance with a two-step sign-off workflow.

#### Acceptance Criteria

1. WHEN an analyst sends a POST request to `/api/v1/bioprocess/reports/{report_id}/sign` with a valid SignatureRequest body, THE Signature_Service SHALL apply an electronic signature and advance the report status.
2. THE signature workflow SHALL enforce a two-step process: analyst review (generated → analyst_signed) → supervisor approval (analyst_signed → approved).
3. WHEN the report is not in the correct status for the user's role, THE Signature_Service SHALL return a 422 response with an InvalidSignatureStateError.
4. WHEN the user has already signed the report, THE Signature_Service SHALL return a 409 response with a DuplicateSignatureError.
5. WHEN the report does not exist, THE Signature_Service SHALL return a 404 response.
6. THE ElectronicSignature record SHALL include `user_id`, `full_name`, `role`, `meaning`, `ip_address`, and `signed_at`.
7. THE Signature_Service SHALL create an audit log entry for every signature applied.

### Requirement 18: List and Retrieve Reports

**User Story:** As a bioprocess engineer, I want to list and retrieve report metadata, so that I can find and download generated reports.

#### Acceptance Criteria

1. WHEN a user sends a GET request to `/api/v1/bioprocess/reports` with valid authentication, THE API SHALL return a paginated list of ReportRecord summaries with optional filters for `report_type`, `batch_id`, and `status`.
2. WHEN a user sends a GET request to `/api/v1/bioprocess/reports/{report_id}` with valid authentication, THE API SHALL return the full ReportRecord including its electronic signatures.
3. WHEN the requested report does not exist, THE API SHALL return a 404 response.
4. WHEN a user sends a GET request to `/api/v1/bioprocess/reports/{report_id}/signatures`, THE API SHALL return the list of electronic signatures for that report ordered by `signed_at`.

### Requirement 19: Download Report PDF

**User Story:** As a bioprocess engineer, I want to download generated report PDFs, so that I can review and archive batch documentation.

#### Acceptance Criteria

1. WHEN a user sends a GET request to `/api/v1/bioprocess/reports/{report_id}/download` with valid authentication, THE API SHALL return the PDF file as a binary response with `Content-Type: application/pdf`.
2. WHEN the report does not exist, THE API SHALL return a 404 response.
3. WHEN the report file is not found on disk, THE API SHALL return a 404 response with a descriptive error message.
