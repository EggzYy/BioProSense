# Requirements Document

## Introduction

The Automated Reporting module provides GMP-compliant PDF report generation for the BioProSense bioprocess data analytics platform. It supports three report types (batch, weekly trend, monthly dashboard), enforces 21 CFR Part 11 electronic signature workflows, verifies data integrity via SHA-256 checksums before generation, and maintains immutable audit trails for all report lifecycle events. This document captures the functional requirements derived from the approved technical design.

## Glossary

- **Report_Orchestrator**: Central coordinator that receives report generation triggers, enforces data integrity verification, delegates to the appropriate report generator, and manages the signature workflow lifecycle.
- **Data_Integrity_Verifier**: Component that verifies SHA-256 checksums on all process data rows for a batch before report generation.
- **Batch_Report_Generator**: Component that builds the PDF content for a single batch report using ReportLab.
- **Weekly_Trend_Generator**: Component that builds the weekly trend summary PDF with aggregated batch statistics.
- **Monthly_Dashboard_Generator**: Component that builds the monthly manufacturing performance dashboard PDF.
- **Signature_Service**: Component that manages the 21 CFR Part 11 electronic signature workflow with two-step sign-off (analyst → supervisor).
- **Chart_Exporter**: Component that converts Plotly figures to static PNG images for embedding in PDFs.
- **Batch_Event_Listener**: Kafka consumer that listens for batch completion events and triggers automated report generation.
- **Report_Record**: Database entity storing report metadata including type, status, file path, checksum, and generation timestamp.
- **Electronic_Signature**: Database entity recording a user's signature on a report with user ID, role, meaning, IP address, and timestamp.
- **Report_API**: REST API endpoints for report generation, signing, retrieval, listing, and download.
- **Audit_Logger**: Existing component that creates immutable audit log entries for GMP compliance.
- **SPC_Chart_Generator**: Existing component that generates Statistical Process Control charts for process parameters.
- **LIMS_Client**: Existing component that fetches laboratory analytical results from the LIMS system.
- **Batch_Analyzer**: Existing component that performs batch comparison and golden batch analysis.

## Requirements

### Requirement 1: Batch Report Generation

**User Story:** As a process analyst, I want to generate a PDF batch report for a completed batch, so that I can document the manufacturing process and quality outcomes for regulatory review.

#### Acceptance Criteria

1. WHEN a batch completion event is received via Kafka on the `bioprocess.batch-events` topic, THE Report_Orchestrator SHALL automatically trigger batch report generation for the completed batch.
2. WHEN a user with the ANALYST role submits a batch report generation request via the Report_API, THE Report_Orchestrator SHALL generate a batch report for the specified batch.
3. WHEN generating a batch report, THE Batch_Report_Generator SHALL produce a PDF document containing batch summary, process parameter trend charts, SPC violation summary, quality outcomes, and LIMS analytical results sections.
4. WHEN a batch report is generated, THE Report_Orchestrator SHALL persist a Report_Record with status `generated`, the file path, and a SHA-256 checksum of the PDF bytes.
5. WHEN a batch report PDF is generated, THE Batch_Report_Generator SHALL return non-empty bytes that begin with a valid `%PDF-` header.
6. WHEN generating process parameter trend charts, THE Batch_Report_Generator SHALL include a chart for each parameter (pH, dissolved oxygen, temperature, glucose, lactate, VCD) that has at least 10 data points.

### Requirement 2: Data Integrity Verification

**User Story:** As a quality assurance manager, I want all process data to be verified for integrity before any report is generated, so that I can trust that reports reflect untampered manufacturing data.

#### Acceptance Criteria

1. WHEN a report generation is triggered, THE Data_Integrity_Verifier SHALL verify SHA-256 checksums on all process data rows for the batch before any PDF generation begins.
2. IF a SHA-256 checksum mismatch is detected during verification, THEN THE Data_Integrity_Verifier SHALL raise a DataIntegrityError, block report generation entirely, and log the violation to the audit trail with the specific batch ID, parameter name, and timestamp of the mismatched row.
3. WHEN all process data checksums are verified successfully, THE Data_Integrity_Verifier SHALL return a VerificationResult containing the number of rows verified and the verification timestamp in UTC.
4. WHEN verifying batch data, THE Data_Integrity_Verifier SHALL recalculate each checksum using `calculate_checksum(parameter_value, time, batch_id)` and compare it against the stored checksum column.

### Requirement 3: Electronic Signature Workflow

**User Story:** As a regulatory compliance officer, I want reports to follow a two-step electronic signature workflow (analyst review then supervisor approval), so that the platform meets 21 CFR Part 11 requirements for electronic records.

#### Acceptance Criteria

1. WHEN a user with the ANALYST role signs a report in `generated` status, THE Signature_Service SHALL record an Electronic_Signature with user_id, full_name, role, meaning, IP address, and UTC timestamp, and advance the report status to `analyst_signed`.
2. WHEN a user with the APPROVER role signs a report in `analyst_signed` status, THE Signature_Service SHALL record an Electronic_Signature and advance the report status to `approved`.
3. IF an ANALYST attempts to sign a report that is not in `generated` status, THEN THE Signature_Service SHALL reject the signature with an InvalidSignatureStateError.
4. IF an APPROVER attempts to sign a report that is not in `analyst_signed` status, THEN THE Signature_Service SHALL reject the signature with an InvalidSignatureStateError.
5. IF a user attempts to sign a report that the same user has already signed, THEN THE Signature_Service SHALL reject the signature with a DuplicateSignatureError.
6. WHEN an Electronic_Signature with role `approver` exists for a report, THE Signature_Service SHALL ensure that an Electronic_Signature with role `analyst` also exists for that report with a strictly earlier `signed_at` timestamp.

### Requirement 4: Report Status Lifecycle

**User Story:** As a system administrator, I want report status transitions to follow a strict lifecycle, so that the audit trail accurately reflects the state of each report at every point in time.

#### Acceptance Criteria

1. THE Report_Orchestrator SHALL enforce the following status lifecycle for reports: `generating` → `generated` → `analyst_signed` → `approved`.
2. THE Report_Orchestrator SHALL treat `failed` as a terminal status reachable only from `generating`.
3. IF a status transition is attempted that violates the lifecycle order, THEN THE Report_Orchestrator SHALL reject the transition.

### Requirement 5: Audit Trail

**User Story:** As a GMP auditor, I want every report lifecycle event to be immutably logged, so that I can trace the complete history of report generation, signing, and any integrity violations.

#### Acceptance Criteria

1. WHEN report generation starts, THE Report_Orchestrator SHALL create an audit log entry with action `report_generation_started`, the batch ID, user ID, and IP address.
2. WHEN a report is successfully generated, THE Report_Orchestrator SHALL create an audit log entry with action `report_generated`, the report ID, batch ID, and file checksum.
3. WHEN an electronic signature is applied, THE Signature_Service SHALL create an audit log entry with action `signature_applied`, the report ID, signer user ID, role, meaning, IP address, and resulting status.
4. WHEN a data integrity violation is detected, THE Data_Integrity_Verifier SHALL create an audit log entry with action `data_integrity_violation`, the batch ID, parameter name, timestamp, expected checksum, and stored checksum.
5. WHEN a report generation fails, THE Report_Orchestrator SHALL create an audit log entry with the failure details and set the report status to `failed`.

### Requirement 6: Weekly Trend Summary

**User Story:** As a manufacturing manager, I want a weekly trend summary report generated automatically every Monday at 06:00 UTC, so that I can review the previous week's batch performance and SPC violations.

#### Acceptance Criteria

1. WHEN the scheduled trigger fires on Monday at 06:00 UTC, THE Report_Orchestrator SHALL generate a weekly trend summary PDF covering the previous 7-day period.
2. WHEN generating a weekly trend summary, THE Weekly_Trend_Generator SHALL include batch count, mean titer, mean viability, SPC violation count, batches released, and batches rejected for the period.
3. WHEN computing weekly aggregates, THE Report_Orchestrator SHALL calculate mean titer as the arithmetic mean of non-null `final_titer_g_l` values from batches completed within the week range.
4. WHEN generating a weekly trend summary, THE Weekly_Trend_Generator SHALL embed trend charts for titer and viability as PNG images in the PDF.

### Requirement 7: Monthly Dashboard

**User Story:** As a site director, I want a monthly manufacturing performance dashboard, so that I can review KPIs including OEE proxy, right-first-time rate, and titer performance against targets.

#### Acceptance Criteria

1. WHEN a monthly dashboard generation is triggered, THE Monthly_Dashboard_Generator SHALL produce a PDF containing OEE proxy chart, right-first-time rate chart, average titer vs. target comparison chart, and batch completion statistics.
2. WHEN generating the monthly dashboard, THE Report_Orchestrator SHALL compute the OEE proxy as availability × performance × quality for the specified month.
3. WHEN generating the monthly dashboard, THE Report_Orchestrator SHALL compute the right-first-time rate as the ratio of batches meeting quality targets on the first attempt to total batches for the month.

### Requirement 8: Chart Export

**User Story:** As a report consumer, I want charts embedded in reports to be clear and print-quality, so that I can review process trends and KPIs in the generated PDFs.

#### Acceptance Criteria

1. WHEN a Plotly figure is provided, THE Chart_Exporter SHALL export it to PNG bytes using the kaleido engine with default dimensions of 800×400 pixels.
2. WHEN an SPC chart result is provided, THE Chart_Exporter SHALL export the SPC chart to PNG bytes suitable for PDF embedding.
3. WHEN generating trend or bar charts, THE Chart_Exporter SHALL accept x/y values, title, and axis labels and return PNG bytes.

### Requirement 9: Report API Endpoints

**User Story:** As a platform user, I want REST API endpoints to generate, sign, view, list, and download reports, so that I can interact with the reporting module programmatically.

#### Acceptance Criteria

1. WHEN a POST request is made to `/api/v1/reports/batch` with a valid batch_id by a user with the ANALYST role, THE Report_API SHALL trigger batch report generation and return the report metadata in the standard API envelope.
2. WHEN a POST request is made to `/api/v1/reports/{report_id}/sign` with a valid meaning, THE Report_API SHALL apply the electronic signature and return the signature metadata.
3. WHEN a GET request is made to `/api/v1/reports/{report_id}` by a user with the READER role, THE Report_API SHALL return the report metadata including all associated signatures.
4. WHEN a GET request is made to `/api/v1/reports/{report_id}/download` by a user with the READER role, THE Report_API SHALL return the PDF file as a binary response with `application/pdf` content type.
5. WHEN a GET request is made to `/api/v1/reports` with optional filters (report_type, batch_id, status), THE Report_API SHALL return a paginated list of matching reports.
6. IF a report_id does not exist, THEN THE Report_API SHALL return HTTP 404 with a descriptive error in the standard API envelope.

### Requirement 10: Error Handling and Graceful Degradation

**User Story:** As a system operator, I want the reporting module to handle failures gracefully, so that partial failures do not corrupt data and recoverable errors allow retry.

#### Acceptance Criteria

1. IF the LIMS_Client returns an error or times out after retries, THEN THE Report_Orchestrator SHALL continue report generation without the LIMS section and include a "LIMS data unavailable" placeholder in the PDF.
2. IF PDF generation fails due to a ReportLab or chart export error, THEN THE Report_Orchestrator SHALL set the report status to `failed`, log the error details to the audit trail, and return HTTP 500.
3. IF the file system write fails (permissions or disk full), THEN THE Report_Orchestrator SHALL set the report status to `failed`, log the error, and return HTTP 500.
4. IF a batch_id does not exist in the batches table, THEN THE Report_Orchestrator SHALL raise a BatchNotFoundError and return HTTP 404.
5. IF insufficient process data exists for a batch (fewer than 10 data points for a parameter), THEN THE Batch_Report_Generator SHALL omit the SPC chart for that parameter and continue generating the remaining report sections.

### Requirement 11: File Integrity and Storage

**User Story:** As a compliance officer, I want generated PDF files to be verifiable for integrity at any time, so that I can detect any post-generation tampering.

#### Acceptance Criteria

1. WHEN a report PDF is generated, THE Report_Orchestrator SHALL compute a SHA-256 checksum of the PDF bytes and store it in the Report_Record `file_checksum` field.
2. WHEN a report PDF is stored, THE Report_Orchestrator SHALL write the file to the path `{report_output_dir}/{batch_id}/batch_report_{timestamp}.pdf` for batch reports.
3. THE Report_Record SHALL maintain the invariant that `file_checksum` equals the SHA-256 hex digest of the bytes stored at `file_path`.

### Requirement 12: Kafka Event Consumption

**User Story:** As a platform operator, I want batch completion events from Kafka to automatically trigger report generation, so that batch reports are produced without manual intervention.

#### Acceptance Criteria

1. WHEN the Batch_Event_Listener receives a message on the `bioprocess.batch-events` Kafka topic with event type `batch_completed`, THE Batch_Event_Listener SHALL trigger batch report generation via the Report_Orchestrator.
2. IF the Batch_Event_Listener encounters a consumer error, THEN THE Batch_Event_Listener SHALL log the error and continue consuming subsequent messages.
3. WHEN the Batch_Event_Listener starts, THE Batch_Event_Listener SHALL connect to the configured Kafka bootstrap servers and subscribe to the `bioprocess.batch-events` topic.
