# Implementation Plan: Automated Reporting (M1.4)

## Overview

Implement GMP-compliant automated PDF report generation for BioProSense. The module produces batch reports (event-driven), weekly trend summaries (scheduled), and monthly dashboards. It enforces 21 CFR Part 11 electronic signatures, SHA-256 data integrity verification, and immutable audit logging. Implementation uses ReportLab for PDFs, Plotly+kaleido for chart export, and integrates with existing BatchAnalyzer, SPCChartGenerator, LIMSClient, and AuditLogger components.

## Tasks

- [x] 1. Define data models, schemas, and domain exceptions
  - [x] 1.1 Create SQLAlchemy ORM models for ReportRecord and ElectronicSignature
    - Add `ReportRecord` and `ElectronicSignature` models in `src/models/reporting.py`
    - Define `ReportType`, `ReportStatus`, and `SignatureRole` StrEnum classes
    - Include all columns, foreign keys, and constraints as specified in the design
    - _Requirements: 4.1, 4.2, 11.1_

  - [x] 1.2 Create Pydantic request/response schemas for reporting
    - Add `ReportGenerateRequest`, `SignReportRequest`, `ReportResponse`, `SignatureResponse`, `WeeklyTrendData`, `MonthlyDashboardData` in `src/schemas/reporting.py`
    - Add context dataclasses: `BatchReportContext`, `WeeklyTrendContext`, `MonthlyDashboardContext`, `VerificationResult`
    - _Requirements: 9.1, 9.2, 9.3, 6.2, 7.1_

  - [x] 1.3 Define domain exceptions for the reporting module
    - Add `ReportNotFoundError`, `InvalidSignatureStateError`, `DuplicateSignatureError` to `src/modules/bioprocess/analytics/exceptions.py`
    - _Requirements: 3.3, 3.4, 3.5, 10.4_

- [x] 2. Implement ChartExporter and DataIntegrityVerifier
  - [x] 2.1 Implement ChartExporter for Plotly-to-PNG conversion
    - Create `src/modules/bioprocess/reporting/chart_exporter.py`
    - Implement `export_to_png()`, `export_spc_chart()`, `create_trend_chart()`, `create_bar_chart()`
    - Use kaleido engine with default 800×400 dimensions
    - _Requirements: 8.1, 8.2, 8.3_

  - [x] 2.2 Write property test for ChartExporter (Property 11: Chart Export Validity)
    - **Property 11: Chart Export Validity**
    - Use Hypothesis to generate arbitrary valid Plotly figures and x/y data
    - Verify all exports produce non-empty PNG bytes
    - **Validates: Requirements 8.1, 8.2, 8.3**

  - [x] 2.3 Implement DataIntegrityVerifier
    - Create `src/modules/bioprocess/reporting/data_integrity.py`
    - Implement `verify_batch_data()` with SHA-256 checksum recalculation per row
    - Raise `DataIntegrityError` on first mismatch with audit logging
    - Return `VerificationResult` on success
    - _Requirements: 2.1, 2.2, 2.3, 2.4_

  - [x] 2.4 Write property test for checksum determinism (Property 2: Checksum Determinism)
    - **Property 2: Checksum Determinism**
    - Use Hypothesis to generate arbitrary (parameter_value, timestamp, batch_id) tuples
    - Verify `calculate_checksum()` always returns the same 64-char hex string for same inputs
    - **Validates: Requirement 2.4**

- [x] 3. Implement PDF report generators
  - [x] 3.1 Implement BatchReportGenerator
    - Create `src/modules/bioprocess/reporting/batch_report.py`
    - Implement `generate(context: BatchReportContext) -> bytes` using ReportLab
    - Render sections: batch summary header, process parameter trend charts, SPC violation table, quality outcomes, LIMS analytical results
    - Embed Plotly charts as PNG via ChartExporter
    - Handle missing LIMS data with "LIMS data unavailable" placeholder
    - _Requirements: 1.3, 1.5, 1.6, 10.1, 10.5_

  - [x] 3.2 Write property test for PDF validity (Property 3: PDF Validity and Content Completeness)
    - **Property 3: PDF Validity and Content Completeness**
    - Use Hypothesis to generate valid BatchReportContext instances
    - Verify output is non-empty bytes starting with `%PDF-` header
    - **Validates: Requirements 1.3, 1.5**

  - [x] 3.3 Write property test for SPC chart threshold (Property 4: SPC Chart Threshold)
    - **Property 4: SPC Chart Threshold**
    - Use Hypothesis to generate process data with varying data point counts
    - Verify SPC chart included when >= 10 points, omitted when < 10 points
    - **Validates: Requirements 1.6, 10.5**

  - [x] 3.4 Implement WeeklyTrendGenerator
    - Create `src/modules/bioprocess/reporting/weekly_trend.py`
    - Implement `generate(context: WeeklyTrendContext) -> bytes` using ReportLab
    - Render weekly summary header, batch count, mean titer trend chart, viability trend chart, SPC violation summary
    - _Requirements: 6.2, 6.4_

  - [x] 3.5 Implement MonthlyDashboardGenerator
    - Create `src/modules/bioprocess/reporting/monthly_dashboard.py`
    - Implement `generate(context: MonthlyDashboardContext) -> bytes` using ReportLab
    - Render OEE proxy chart, right-first-time rate chart, average titer vs. target chart, batch completion statistics
    - _Requirements: 7.1, 7.2, 7.3_

- [x] 4. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 5. Implement SignatureService and report status lifecycle
  - [x] 5.1 Implement SignatureService
    - Create `src/modules/bioprocess/reporting/signature_service.py`
    - Implement `apply_signature()` with role-based validation (ANALYST on `generated`, APPROVER on `analyst_signed`)
    - Enforce duplicate signature rejection per (report_id, user_id)
    - Record user_id, full_name, role, meaning, ip_address, signed_at (UTC)
    - Advance report status through lifecycle on each signature
    - Log all signature events to audit trail
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 5.3_

  - [x] 5.2 Write property test for report status lifecycle (Property 5: Report Status Lifecycle)
    - **Property 5: Report Status Lifecycle**
    - Use Hypothesis to generate random sequences of status transitions
    - Verify only `generating → generated → analyst_signed → approved` succeeds; backward transitions rejected; `failed` terminal from `generating` only
    - **Validates: Requirements 3.1, 3.2, 3.3, 3.4, 4.1, 4.2, 4.3**

  - [x] 5.3 Write property test for signature ordering (Property 6: Signature Ordering)
    - **Property 6: Signature Ordering**
    - Verify that if an approver signature exists, an analyst signature with strictly earlier timestamp also exists
    - **Validates: Requirement 3.6**

  - [x] 5.4 Write property test for signature uniqueness (Property 7: Signature Uniqueness)
    - **Property 7: Signature Uniqueness**
    - Verify at most one signature per (report_id, user_id) pair; duplicate rejected with DuplicateSignatureError
    - **Validates: Requirement 3.5**

- [x] 6. Implement ReportOrchestrator
  - [x] 6.1 Implement ReportOrchestrator core
    - Create `src/modules/bioprocess/reporting/orchestrator.py`
    - Implement `generate_batch_report()`: integrity verification → data fetch → SPC charts → LIMS fetch → PDF build → file write → persist ReportRecord → audit log
    - Implement `generate_weekly_trend()`: determine week boundaries → query batches → compute aggregates (mean titer, mean viability, SPC violations) → PDF build → persist
    - Implement `generate_monthly_dashboard()`: compute OEE proxy, right-first-time rate, average titer vs. target → PDF build → persist
    - Handle LIMS failure gracefully (continue with placeholder)
    - Set report status to `failed` on PDF generation or file write errors
    - _Requirements: 1.1, 1.4, 2.1, 5.1, 5.2, 5.5, 6.1, 6.3, 7.2, 7.3, 10.1, 10.2, 10.3, 10.4, 11.1, 11.2_

  - [x] 6.2 Write property test for data integrity gate (Property 1: Data Integrity Gate)
    - **Property 1: Data Integrity Gate**
    - Use Hypothesis to generate batch data with valid and invalid checksums
    - Verify: successful report → all checksums valid; any mismatch → DataIntegrityError raised, no report generated
    - **Validates: Requirements 2.1, 2.2, 2.3, 2.4**

  - [x] 6.3 Write property test for weekly trend aggregation (Property 10: Weekly Trend Aggregation Accuracy)
    - **Property 10: Weekly Trend Aggregation Accuracy**
    - Use Hypothesis to generate sets of batches with random titers/viabilities
    - Verify batch_count, mean_titer (arithmetic mean of non-null values), mean_viability match expected
    - **Validates: Requirements 6.2, 6.3**

  - [x] 6.4 Write property test for LIMS graceful degradation (Property 12: LIMS Graceful Degradation)
    - **Property 12: LIMS Graceful Degradation**
    - Mock LIMS failure, verify report still generates valid PDF with placeholder
    - **Validates: Requirement 10.1**

  - [x] 6.5 Write property test for file checksum consistency (Property 9: File Checksum Consistency)
    - **Property 9: File Checksum Consistency**
    - Verify `report.file_checksum == sha256(read_bytes(report.file_path))` for any generated report
    - **Validates: Requirements 11.1, 11.3**

- [x] 7. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 8. Implement Report API endpoints
  - [x] 8.1 Create report API router
    - Create `src/api/v1/reports.py`
    - Implement `POST /api/v1/reports/batch` — trigger batch report generation (requires ANALYST role)
    - Implement `POST /api/v1/reports/{report_id}/sign` — apply electronic signature (requires ANALYST or APPROVER role)
    - Implement `GET /api/v1/reports/{report_id}` — get report with signatures (requires READER role)
    - Implement `GET /api/v1/reports/{report_id}/download` — download PDF as binary response with `application/pdf` content type (requires READER role)
    - Implement `GET /api/v1/reports` — list reports with optional filters (report_type, batch_id, status) and pagination
    - Return 404 for non-existent report_id
    - Use standard API envelope `{"success": bool, "data": ..., "error": ...}`
    - _Requirements: 9.1, 9.2, 9.3, 9.4, 9.5, 9.6_

  - [x] 8.2 Register report router and exception handlers in main app
    - Add report router to `src/main.py`
    - Map `ReportNotFoundError` → 404, `InvalidSignatureStateError` → 409, `DuplicateSignatureError` → 409, `DataIntegrityError` → 500
    - _Requirements: 9.6, 10.2, 10.3_

  - [x] 8.3 Write property test for report filter correctness (Property 13: Report Filter Correctness)
    - **Property 13: Report Filter Correctness**
    - Use Hypothesis to generate filter combinations (report_type, batch_id, status)
    - Verify all returned reports match every specified filter criterion
    - **Validates: Requirement 9.5**

- [x] 9. Implement BatchEventListener (Kafka consumer)
  - [x] 9.1 Implement BatchEventListener
    - Create `src/modules/bioprocess/reporting/event_listener.py`
    - Implement Kafka consumer for `bioprocess.batch-events` topic
    - Filter for `batch_completed` event type and trigger `ReportOrchestrator.generate_batch_report()`
    - Handle consumer errors gracefully with logging (continue consuming on error)
    - Implement `start()` and `stop()` lifecycle methods
    - _Requirements: 1.1, 12.1, 12.2, 12.3_

- [x] 10. Create Alembic migration and add kaleido dependency
  - [x] 10.1 Create Alembic migration for reports and electronic_signatures tables
    - Add migration script creating `reports` table with all columns, indexes, and foreign key to `batches`
    - Add migration script creating `electronic_signatures` table with foreign key to `reports`
    - _Requirements: 4.1, 11.1_

  - [x] 10.2 Add kaleido to project dependencies
    - Add `kaleido` to `pyproject.toml` via Poetry
    - _Requirements: 8.1_

- [x] 11. Wire module together and add configuration
  - [x] 11.1 Add reporting configuration to Settings
    - Add `report_output_dir` setting to `src/core/config.py`
    - _Requirements: 11.2_

  - [x] 11.2 Create reporting module `__init__.py` with factory/wiring
    - Create `src/modules/bioprocess/reporting/__init__.py`
    - Wire ReportOrchestrator, DataIntegrityVerifier, SignatureService, ChartExporter, and all generators together
    - _Requirements: 1.1, 1.2_

  - [x] 11.3 Write property test for audit completeness (Property 8: Audit Completeness)
    - **Property 8: Audit Completeness**
    - Run full report lifecycle (generate → analyst sign → approver sign) and verify corresponding audit log entries exist for each event
    - **Validates: Requirements 5.1, 5.2, 5.3, 5.4, 5.5**

  - [x] 11.4 Write property test for timestamp consistency (Property 14: Timestamp Consistency)
    - **Property 14: Timestamp Consistency**
    - Verify `signature.signed_at` is timezone-aware UTC and `>= report.generated_at` for any signature
    - **Validates: Requirements 3.1, 3.2**

- [x] 12. Final checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

## Notes

- Each task references specific requirements for traceability
- Checkpoints ensure incremental validation
- Property tests validate universal correctness properties from the design document
- Unit tests validate specific examples and edge cases
- The design uses Python throughout, so all implementation tasks use Python
- All existing components (AuditLogger, SPCChartGenerator, LIMSClient, BatchAnalyzer) are assumed available and tested
