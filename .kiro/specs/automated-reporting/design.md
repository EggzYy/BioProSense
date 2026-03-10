# Design Document: Automated Reporting (M1.4)

## Overview

The Automated Reporting module extends BioProSense with GMP-compliant PDF report generation for biopharmaceutical batch manufacturing. It produces three report types: per-batch reports (triggered automatically on batch completion), weekly trend summaries (scheduled Monday 06:00 UTC), and monthly manufacturing performance dashboards. All reports enforce 21 CFR Part 11 compliance through electronic signature workflows (analyst → supervisor), SHA-256 data integrity verification before generation, and immutable audit logging of every report lifecycle event.

The module integrates with existing BatchAnalyzer, SPCChartGenerator, LIMSClient, and AuditLogger components. PDF generation uses ReportLab with Plotly charts exported as static images. Report generation is event-driven: batch completion events arrive via Kafka (topic `bioprocess.batch-events`) or database polling, triggering the report pipeline. The electronic signature model supports sign-off meaning, IP address capture, and timestamp recording per 21 CFR Part 11 requirements.

Performance target: batch report generation completes within 10 minutes of the batch completion event. Data integrity is enforced by verifying SHA-256 checksums on all process data rows before any report is generated — checksum mismatch raises `DataIntegrityError` and blocks generation entirely.

## Architecture

```mermaid
graph TD
    subgraph Event Sources
        KE[Kafka: batch-events topic]
        CRON[Scheduler: cron triggers]
    end

    subgraph Reporting Module
        EL[EventListener]
        RO[ReportOrchestrator]
        BRG[BatchReportGenerator]
        WRG[WeeklyTrendGenerator]
        MRG[MonthlyDashboardGenerator]
        PDF[PDFBuilder - ReportLab]
        CE[ChartExporter - Plotly → PNG]
        SIG[SignatureService]
        DIV[DataIntegrityVerifier]
    end

    subgraph Existing Components
        BA[BatchAnalyzer]
        SPC[SPCChartGenerator]
        LIMS[LIMSClient]
        AL[AuditLogger]
        DB[(TimescaleDB)]
        AUTH[Auth / JWT]
    end

    subgraph Storage
        FS[File System: reports/]
    end

    KE --> EL
    CRON --> RO
    EL --> RO
    RO --> DIV
    DIV --> DB
    RO --> BRG
    RO --> WRG
    RO --> MRG
    BRG --> BA
    BRG --> SPC
    BRG --> LIMS
    BRG --> PDF
    WRG --> PDF
    MRG --> PDF
    PDF --> CE
    CE --> SPC
    RO --> SIG
    SIG --> AUTH
    SIG --> AL
    RO --> AL
    PDF --> FS
```

## Sequence Diagrams

### Batch Report Generation (Event-Driven)

```mermaid
sequenceDiagram
    participant K as Kafka Consumer
    participant RO as ReportOrchestrator
    participant DIV as DataIntegrityVerifier
    participant DB as TimescaleDB
    participant BA as BatchAnalyzer
    participant SPC as SPCChartGenerator
    participant LIMS as LIMSClient
    participant PDF as PDFBuilder
    participant AL as AuditLogger
    participant FS as File System

    K->>RO: batch_completed(batch_id)
    RO->>AL: log(report_generation_started, batch_id)
    RO->>DIV: verify_batch_data(batch_id)
    DIV->>DB: SELECT process_data WHERE batch_id
    DIV->>DIV: verify SHA-256 checksums
    alt Checksum mismatch
        DIV-->>RO: raise DataIntegrityError
        RO->>AL: log(data_integrity_violation, batch_id)
        RO-->>K: generation blocked
    end
    DIV-->>RO: data verified
    RO->>DB: fetch Batch record
    RO->>BA: compare_batches(batch_id, golden_batch)
    BA-->>RO: ComparisonResult
    RO->>SPC: generate_chart(batch_id, parameters)
    SPC-->>RO: SPCChartResult[]
    RO->>LIMS: fetch_results(batch_id)
    LIMS-->>RO: LIMSResult[]
    RO->>PDF: build_batch_report(batch, comparison, spc, lims)
    PDF->>PDF: render sections + embed chart PNGs
    PDF-->>RO: pdf_bytes
    RO->>FS: write report file
    RO->>AL: log(report_generated, batch_id, checksum)
    RO-->>K: report ready (pending signature)
```

### Electronic Signature Workflow

```mermaid
sequenceDiagram
    participant AN as Analyst (ANALYST role)
    participant API as Report API
    participant SIG as SignatureService
    participant AUTH as Auth
    participant AL as AuditLogger
    participant DB as TimescaleDB

    AN->>API: POST /reports/{id}/sign (meaning="Reviewed and verified")
    API->>AUTH: validate JWT, require_role(ANALYST)
    AUTH-->>API: User (analyst)
    API->>SIG: apply_signature(report_id, user, meaning, ip)
    SIG->>DB: check report exists, status=generated
    SIG->>DB: INSERT signature (user_id, timestamp, ip, meaning, role=analyst)
    SIG->>DB: UPDATE report status → analyst_signed
    SIG->>AL: log(signature_applied, report_id, analyst)
    SIG-->>API: signature recorded

    Note over API: Supervisor approval follows same flow
    Note over API: with require_role(APPROVER) and status → approved
```

### Weekly Trend Summary Generation

```mermaid
sequenceDiagram
    participant CRON as Scheduler (Monday 06:00 UTC)
    participant RO as ReportOrchestrator
    participant DB as TimescaleDB
    participant PDF as PDFBuilder
    participant CE as ChartExporter
    participant AL as AuditLogger
    participant FS as File System

    CRON->>RO: generate_weekly_trend()
    RO->>DB: SELECT batches WHERE end_date IN last 7 days
    RO->>DB: aggregate: batch_count, mean_titer, viability_trends
    RO->>DB: SELECT SPC violations for week
    RO->>CE: generate trend charts (Plotly → PNG)
    CE-->>RO: chart images
    RO->>PDF: build_weekly_report(aggregates, charts)
    PDF-->>RO: pdf_bytes
    RO->>FS: write report file
    RO->>AL: log(weekly_report_generated, week_range)
```


## Components and Interfaces

### Component 1: ReportOrchestrator

**Purpose**: Central coordinator that receives report generation triggers, enforces data integrity verification, delegates to the appropriate report generator, and manages the signature workflow lifecycle.

**Interface**:
```python
class ReportOrchestrator:
    def __init__(
        self,
        db_session: AsyncSession,
        audit_logger: AuditLogger,
        integrity_verifier: DataIntegrityVerifier,
        lims_client: LIMSClient,
    ) -> None: ...

    async def generate_batch_report(
        self, batch_id: str, user_id: str | None = None, ip_address: str | None = None
    ) -> ReportRecord: ...

    async def generate_weekly_trend(
        self, week_start: datetime | None = None
    ) -> ReportRecord: ...

    async def generate_monthly_dashboard(
        self, year: int, month: int
    ) -> ReportRecord: ...
```

**Responsibilities**:
- Verify data integrity (SHA-256 checksums) before any report generation
- Fetch batch data, SPC results, LIMS results, and analytics
- Delegate PDF construction to the appropriate generator
- Persist report metadata (ReportRecord) to database
- Log all report lifecycle events to audit trail

### Component 2: DataIntegrityVerifier

**Purpose**: Verifies SHA-256 checksums on all process data rows for a batch before report generation. Blocks generation and raises `DataIntegrityError` on any mismatch.

**Interface**:
```python
class DataIntegrityVerifier:
    def __init__(self, db_session: AsyncSession, audit_logger: AuditLogger) -> None: ...

    async def verify_batch_data(
        self, batch_id: str, user_id: str | None = None, ip_address: str | None = None
    ) -> VerificationResult: ...
```

**Responsibilities**:
- Query all ProcessData rows for a batch
- Recalculate SHA-256 checksum for each row using `calculate_checksum()`
- Compare against stored checksum column
- Raise `DataIntegrityError` on first mismatch, logging the violation
- Return `VerificationResult` with row count and verification timestamp on success

### Component 3: BatchReportGenerator

**Purpose**: Builds the PDF content for a single batch report using ReportLab. Assembles sections: batch summary, process parameter trends, SPC violations, quality outcomes, analytical results (LIMS).

**Interface**:
```python
class BatchReportGenerator:
    def __init__(self, chart_exporter: ChartExporter) -> None: ...

    def generate(self, context: BatchReportContext) -> bytes: ...
```

**Responsibilities**:
- Render batch header (batch_id, product, facility, bioreactor, scale, dates)
- Render process parameter trend charts (pH, DO, temperature, glucose, lactate, VCD)
- Render SPC violation summary table with severity indicators
- Render quality outcomes section (final titer, viability, quality_status)
- Render LIMS analytical results table (HPLC, flow cytometry)
- Return valid PDF bytes

### Component 4: WeeklyTrendGenerator

**Purpose**: Builds the weekly trend summary PDF. Aggregates batch count, mean titer, viability trends, and SPC violations for the past 7 days.

**Interface**:
```python
class WeeklyTrendGenerator:
    def __init__(self, chart_exporter: ChartExporter) -> None: ...

    def generate(self, context: WeeklyTrendContext) -> bytes: ...
```

**Responsibilities**:
- Render weekly summary header with date range
- Render batch count and completion statistics
- Render mean titer trend chart across batches
- Render viability trend chart
- Render SPC violation summary (count by rule, severity breakdown)

### Component 5: MonthlyDashboardGenerator

**Purpose**: Builds the monthly manufacturing performance dashboard PDF with KPI charts generated by Plotly and embedded as images.

**Interface**:
```python
class MonthlyDashboardGenerator:
    def __init__(self, chart_exporter: ChartExporter) -> None: ...

    def generate(self, context: MonthlyDashboardContext) -> bytes: ...
```

**Responsibilities**:
- Render monthly KPI header (year, month, facility)
- Render OEE proxy chart (availability × performance × quality)
- Render right-first-time rate chart
- Render average titer vs. target comparison chart
- Render batch completion statistics table

### Component 6: SignatureService

**Purpose**: Manages the 21 CFR Part 11 electronic signature workflow. Enforces the two-step sign-off: analyst review → supervisor approval. Records user_id, timestamp, IP address, and meaning of signature.

**Interface**:
```python
class SignatureService:
    def __init__(self, db_session: AsyncSession, audit_logger: AuditLogger) -> None: ...

    async def apply_signature(
        self,
        report_id: str,
        user: User,
        meaning: str,
        ip_address: str,
    ) -> ElectronicSignature: ...

    async def get_signatures(self, report_id: str) -> list[ElectronicSignature]: ...
```

**Responsibilities**:
- Validate report exists and is in correct state for signing
- Enforce role-based signing order (ANALYST first, then APPROVER)
- Record signature with user_id, full_name, role, timestamp (UTC), IP address, meaning
- Update report status through lifecycle: `generated` → `analyst_signed` → `approved`
- Log every signature event to audit trail
- Reject duplicate signatures from same user on same report

### Component 7: ChartExporter

**Purpose**: Converts Plotly figures to static PNG images suitable for embedding in ReportLab PDFs.

**Interface**:
```python
class ChartExporter:
    def export_to_png(self, figure: go.Figure, width: int = 800, height: int = 400) -> bytes: ...

    def export_spc_chart(self, spc_result: SPCChartResult) -> bytes: ...

    def create_trend_chart(
        self, x_values: list, y_values: list, title: str, x_label: str, y_label: str
    ) -> bytes: ...

    def create_bar_chart(
        self, categories: list[str], values: list[float], title: str
    ) -> bytes: ...
```

**Responsibilities**:
- Export Plotly figures to PNG bytes using kaleido engine
- Provide convenience methods for common chart types (trend, bar, SPC)
- Handle chart sizing and DPI for print-quality PDF embedding

### Component 8: BatchEventListener

**Purpose**: Kafka consumer that listens for batch completion events and triggers automated report generation.

**Interface**:
```python
class BatchEventListener:
    def __init__(
        self,
        orchestrator: ReportOrchestrator,
        bootstrap_servers: str,
        topic: str = "bioprocess.batch-events",
    ) -> None: ...

    async def start(self) -> None: ...
    async def stop(self) -> None: ...
    async def handle_event(self, event: BatchEvent) -> None: ...
```

**Responsibilities**:
- Consume messages from `bioprocess.batch-events` Kafka topic
- Filter for `batch_completed` event type
- Trigger `ReportOrchestrator.generate_batch_report()` on completion events
- Handle consumer errors gracefully with logging

## Data Models

### Model 1: ReportRecord (SQLAlchemy ORM)

```python
class ReportType(StrEnum):
    BATCH = "batch"
    WEEKLY_TREND = "weekly_trend"
    MONTHLY_DASHBOARD = "monthly_dashboard"


class ReportStatus(StrEnum):
    GENERATING = "generating"
    GENERATED = "generated"
    ANALYST_SIGNED = "analyst_signed"
    APPROVED = "approved"
    FAILED = "failed"


class ReportRecord(Base):
    __tablename__ = "reports"

    id: Mapped[str] = mapped_column(String(50), primary_key=True)  # UUID
    report_type: Mapped[str] = mapped_column(String(30), nullable=False)
    batch_id: Mapped[str | None] = mapped_column(String(50), ForeignKey("batches.batch_id"), nullable=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="generating")
    file_path: Mapped[str] = mapped_column(String(500), nullable=False)
    file_checksum: Mapped[str] = mapped_column(String(64), nullable=False)  # SHA-256 of PDF bytes
    generated_by: Mapped[str | None] = mapped_column(String(100), nullable=True)  # user_id or "system"
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))
    period_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    period_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    metadata_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))
```

**Validation Rules**:
- `id` is a UUID4 string, generated at creation time
- `report_type` must be one of: `batch`, `weekly_trend`, `monthly_dashboard`
- `batch_id` is required when `report_type` is `batch`, null otherwise
- `status` follows lifecycle: `generating` → `generated` → `analyst_signed` → `approved` (or `failed`)
- `file_checksum` is SHA-256 hex digest of the generated PDF bytes
- `generated_at` is always UTC timezone-aware

### Model 2: ElectronicSignature (SQLAlchemy ORM)

```python
class SignatureRole(StrEnum):
    ANALYST = "analyst"
    APPROVER = "approver"


class ElectronicSignature(Base):
    __tablename__ = "electronic_signatures"

    id: Mapped[str] = mapped_column(String(50), primary_key=True)  # UUID
    report_id: Mapped[str] = mapped_column(String(50), ForeignKey("reports.id"), nullable=False)
    user_id: Mapped[str] = mapped_column(String(100), nullable=False)
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    role: Mapped[str] = mapped_column(String(30), nullable=False)  # analyst | approver
    meaning: Mapped[str] = mapped_column(String(500), nullable=False)  # e.g. "Reviewed and verified"
    ip_address: Mapped[str] = mapped_column(String(45), nullable=False)
    signed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("NOW()"))
```

**Validation Rules**:
- `meaning` is a free-text field describing the significance of the signature (21 CFR Part 11 requirement)
- `role` must be `analyst` or `approver`
- `ip_address` captures the signer's IP for traceability
- `signed_at` is always UTC timezone-aware
- A report can have at most one analyst signature and one approver signature

### Model 3: Pydantic Schemas (Request/Response)

```python
class ReportGenerateRequest(BaseModel):
    batch_id: str = Field(min_length=1, max_length=50)

class SignReportRequest(BaseModel):
    meaning: str = Field(min_length=1, max_length=500, description="Meaning of signature per 21 CFR Part 11")

class ReportResponse(BaseModel):
    id: str
    report_type: ReportType
    batch_id: str | None
    title: str
    status: ReportStatus
    file_path: str
    file_checksum: str
    generated_by: str | None
    generated_at: datetime
    signatures: list[SignatureResponse] = []
    model_config = {"from_attributes": True}

class SignatureResponse(BaseModel):
    id: str
    user_id: str
    full_name: str
    role: str
    meaning: str
    signed_at: datetime
    model_config = {"from_attributes": True}

class WeeklyTrendData(BaseModel):
    week_start: datetime
    week_end: datetime
    batch_count: int
    mean_titer: float | None
    mean_viability: float | None
    spc_violation_count: int
    batches_released: int
    batches_rejected: int

class MonthlyDashboardData(BaseModel):
    year: int
    month: int
    oee_proxy: float  # 0.0 - 1.0
    right_first_time_rate: float  # 0.0 - 1.0
    average_titer: float | None
    target_titer: float
    batch_count: int
    batches_on_target: int
```

## Key Functions with Formal Specifications

### Function 1: ReportOrchestrator.generate_batch_report()

```python
async def generate_batch_report(
    self, batch_id: str, user_id: str | None = None, ip_address: str | None = None
) -> ReportRecord:
```

**Preconditions:**
- `batch_id` exists in the `batches` table
- Batch `quality_status` is not `pending` (batch must be completed)
- All `process_data` rows for `batch_id` have non-null `checksum` values
- Database session is active and connected

**Postconditions:**
- All process data checksums verified (SHA-256 match)
- PDF file written to `{report_output_dir}/{batch_id}/batch_report_{timestamp}.pdf`
- `ReportRecord` persisted with `status = "generated"` and valid `file_checksum`
- Audit log entry created with action `report_generated`
- If checksum verification fails: `DataIntegrityError` raised, no PDF generated, audit log records violation

**Loop Invariants:** N/A

### Function 2: DataIntegrityVerifier.verify_batch_data()

```python
async def verify_batch_data(
    self, batch_id: str, user_id: str | None = None, ip_address: str | None = None
) -> VerificationResult:
```

**Preconditions:**
- `batch_id` exists in the `batches` table
- At least one `process_data` row exists for `batch_id`

**Postconditions:**
- Returns `VerificationResult(rows_verified=N, verified_at=<utc_timestamp>)` if all checksums match
- Raises `DataIntegrityError` on first checksum mismatch
- Audit log entry created for any integrity violation

**Loop Invariants:**
- For each row `i` processed: all rows `0..i-1` have verified checksums matching stored values

### Function 3: SignatureService.apply_signature()

```python
async def apply_signature(
    self, report_id: str, user: User, meaning: str, ip_address: str
) -> ElectronicSignature:
```

**Preconditions:**
- `report_id` exists in `reports` table
- `user` has role `ANALYST` or `APPROVER`
- If `user.role == ANALYST`: report status must be `generated`
- If `user.role == APPROVER`: report status must be `analyst_signed`
- `meaning` is non-empty string
- `ip_address` is valid IPv4 or IPv6 address
- User has not already signed this report

**Postconditions:**
- `ElectronicSignature` record persisted with user_id, full_name, role, meaning, ip_address, signed_at (UTC)
- Report status updated: `generated` → `analyst_signed` (analyst) or `analyst_signed` → `approved` (approver)
- Audit log entry created with action `signature_applied` including signer details
- Returns the created `ElectronicSignature`

**Loop Invariants:** N/A

### Function 4: BatchReportGenerator.generate()

```python
def generate(self, context: BatchReportContext) -> bytes:
```

**Preconditions:**
- `context.batch` is a valid `Batch` record with all required fields
- `context.process_data` contains at least one parameter's time-series data
- `context.spc_results` is a list of `SPCChartResult` (may be empty)
- `context.lims_results` is a list of `LIMSResult` (may be empty)

**Postconditions:**
- Returns non-empty `bytes` that constitute a valid PDF document
- PDF contains all required sections: batch summary, parameter trends, SPC violations, quality outcomes, analytical results
- All Plotly charts are embedded as PNG images in the PDF
- PDF bytes are deterministic for the same input context (excluding generation timestamp)

**Loop Invariants:**
- For each parameter in `context.process_data`: a trend chart section is added to the PDF

### Function 5: WeeklyTrendGenerator.generate()

```python
def generate(self, context: WeeklyTrendContext) -> bytes:
```

**Preconditions:**
- `context.week_start` and `context.week_end` define a 7-day range
- `context.week_end > context.week_start`
- `context.aggregates` contains computed `WeeklyTrendData`

**Postconditions:**
- Returns non-empty `bytes` that constitute a valid PDF document
- PDF contains batch count, mean titer trend, viability trend, SPC violation summary
- All charts embedded as PNG images

**Loop Invariants:** N/A

## Algorithmic Pseudocode

### Batch Report Generation Algorithm

```python
async def generate_batch_report(orchestrator, batch_id, user_id, ip_address):
    """
    ALGORITHM: Batch Report Generation Pipeline
    INPUT: batch_id (str), user_id (str | None), ip_address (str | None)
    OUTPUT: ReportRecord with status="generated"
    """
    # Step 1: Log report generation start
    await audit_logger.create_entry(
        action="report_generation_started",
        entity_type="report", entity_id=batch_id,
        user_id=user_id, ip_address=ip_address,
    )

    # Step 2: Verify data integrity (MUST pass before any generation)
    # INVARIANT: all process_data rows for batch_id have valid SHA-256 checksums
    verification = await integrity_verifier.verify_batch_data(batch_id, user_id, ip_address)
    # raises DataIntegrityError on mismatch → blocks generation

    # Step 3: Fetch batch record
    batch = await db.get(Batch, batch_id)
    if batch is None:
        raise BatchNotFoundError(batch_id)

    # Step 4: Fetch process data time-series grouped by parameter
    process_data = await fetch_process_data_by_parameter(db, batch_id)
    # Returns: dict[str, pd.Series]  (parameter_name → time-indexed values)

    # Step 5: Generate SPC charts for each parameter
    spc_results: list[SPCChartResult] = []
    spc_generator = SPCChartGenerator()
    for param_name, series in process_data.items():
        if len(series) >= 10:  # minimum points for meaningful SPC
            result = spc_generator.generate_chart(batch_id, param_name, series)
            spc_results.append(result)

    # Step 6: Fetch LIMS analytical results
    lims_results = await lims_client.fetch_results(batch_id)

    # Step 7: Build PDF
    context = BatchReportContext(
        batch=batch,
        process_data=process_data,
        spc_results=spc_results,
        lims_results=lims_results,
        generated_at=datetime.now(timezone.utc),
    )
    pdf_bytes = batch_report_generator.generate(context)

    # Step 8: Write PDF to filesystem
    file_path = f"{settings.report_output_dir}/{batch_id}/batch_report_{timestamp_str}.pdf"
    os.makedirs(os.path.dirname(file_path), exist_ok=True)
    Path(file_path).write_bytes(pdf_bytes)

    # Step 9: Persist report record
    report = ReportRecord(
        id=str(uuid4()),
        report_type=ReportType.BATCH,
        batch_id=batch_id,
        title=f"Batch Report - {batch_id}",
        status=ReportStatus.GENERATED,
        file_path=file_path,
        file_checksum=compute_sha256(pdf_bytes),
        generated_by=user_id or "system",
        generated_at=datetime.now(timezone.utc),
    )
    db.add(report)
    await db.commit()

    # Step 10: Log completion
    await audit_logger.create_entry(
        action="report_generated",
        entity_type="report", entity_id=report.id,
        user_id=user_id, ip_address=ip_address,
        details={"batch_id": batch_id, "file_checksum": report.file_checksum},
    )

    return report
```

### Data Integrity Verification Algorithm

```python
async def verify_batch_data(verifier, batch_id, user_id, ip_address):
    """
    ALGORITHM: SHA-256 Checksum Verification
    INPUT: batch_id (str)
    OUTPUT: VerificationResult or raises DataIntegrityError
    PRECONDITION: batch_id exists, process_data rows exist
    POSTCONDITION: all rows verified OR DataIntegrityError raised on first mismatch
    """
    # Fetch all process data rows for the batch
    rows = await db.execute(
        select(ProcessData).where(ProcessData.batch_id == batch_id)
    )
    process_data_rows = rows.scalars().all()

    if not process_data_rows:
        raise InsufficientDataError("data_integrity_verification", required=1, available=0)

    # LOOP INVARIANT: all rows[0..i-1] have verified checksums
    for row in process_data_rows:
        if row.checksum is None:
            continue  # rows without checksums are skipped (legacy data)

        expected = calculate_checksum(row.parameter_value, row.time, row.batch_id)

        if expected != row.checksum:
            # Log critical violation
            await audit_logger.create_entry(
                action="data_integrity_violation",
                entity_type="process_data", entity_id=batch_id,
                user_id=user_id, ip_address=ip_address,
                details={
                    "parameter_name": row.parameter_name,
                    "timestamp": row.time.isoformat(),
                    "expected_checksum": expected,
                    "stored_checksum": row.checksum,
                },
            )
            raise DataIntegrityError(
                batch_id=batch_id,
                parameter_name=row.parameter_name,
                timestamp=row.time.isoformat(),
            )

    return VerificationResult(
        rows_verified=len(process_data_rows),
        verified_at=datetime.now(timezone.utc),
    )
```

### Electronic Signature Algorithm

```python
async def apply_signature(service, report_id, user, meaning, ip_address):
    """
    ALGORITHM: 21 CFR Part 11 Electronic Signature
    INPUT: report_id, user (User), meaning (str), ip_address (str)
    OUTPUT: ElectronicSignature record
    PRECONDITION: report exists, user has correct role, report in correct state
    POSTCONDITION: signature recorded, report status advanced, audit logged
    """
    # Step 1: Fetch report and validate existence
    report = await db.get(ReportRecord, report_id)
    if report is None:
        raise ReportNotFoundError(report_id)

    # Step 2: Determine expected role and validate state
    if Role.ANALYST in user.roles:
        if report.status != ReportStatus.GENERATED:
            raise InvalidSignatureStateError(
                f"Analyst signature requires status='generated', got '{report.status}'"
            )
        signature_role = SignatureRole.ANALYST
        next_status = ReportStatus.ANALYST_SIGNED
    elif Role.APPROVER in user.roles:
        if report.status != ReportStatus.ANALYST_SIGNED:
            raise InvalidSignatureStateError(
                f"Approver signature requires status='analyst_signed', got '{report.status}'"
            )
        signature_role = SignatureRole.APPROVER
        next_status = ReportStatus.APPROVED
    else:
        raise InsufficientPermissionsError("User must have ANALYST or APPROVER role")

    # Step 3: Check for duplicate signature
    existing = await db.execute(
        select(ElectronicSignature).where(
            ElectronicSignature.report_id == report_id,
            ElectronicSignature.user_id == user.username,
        )
    )
    if existing.scalar_one_or_none() is not None:
        raise DuplicateSignatureError(f"User {user.username} already signed report {report_id}")

    # Step 4: Create signature record
    signature = ElectronicSignature(
        id=str(uuid4()),
        report_id=report_id,
        user_id=user.username,
        full_name=user.full_name or user.username,
        role=signature_role,
        meaning=meaning,
        ip_address=ip_address,
        signed_at=datetime.now(timezone.utc),
    )
    db.add(signature)

    # Step 5: Advance report status
    report.status = next_status
    await db.commit()

    # Step 6: Audit log
    await audit_logger.create_entry(
        action="signature_applied",
        entity_type="report", entity_id=report_id,
        user_id=user.username, ip_address=ip_address,
        details={
            "role": signature_role,
            "meaning": meaning,
            "new_status": next_status,
        },
    )

    return signature
```

### Weekly Trend Aggregation Algorithm

```python
async def generate_weekly_trend(orchestrator, week_start=None):
    """
    ALGORITHM: Weekly Trend Summary Generation
    INPUT: week_start (datetime | None, defaults to previous Monday 00:00 UTC)
    OUTPUT: ReportRecord for weekly trend PDF
    """
    # Step 1: Determine week boundaries
    if week_start is None:
        today = datetime.now(timezone.utc).date()
        days_since_monday = today.weekday()
        week_start = datetime.combine(
            today - timedelta(days=days_since_monday + 7), time.min, tzinfo=timezone.utc
        )
    week_end = week_start + timedelta(days=7)

    # Step 2: Query completed batches in the week
    batches = await db.execute(
        select(Batch).where(
            Batch.end_date >= week_start,
            Batch.end_date < week_end,
        )
    )
    batch_list = batches.scalars().all()

    # Step 3: Compute aggregates
    batch_count = len(batch_list)
    titers = [b.final_titer_g_l for b in batch_list if b.final_titer_g_l is not None]
    viabilities = [b.final_viability_pct for b in batch_list if b.final_viability_pct is not None]
    mean_titer = sum(titers) / len(titers) if titers else None
    mean_viability = sum(viabilities) / len(viabilities) if viabilities else None

    released = sum(1 for b in batch_list if b.quality_status == "released")
    rejected = sum(1 for b in batch_list if b.quality_status == "rejected")

    # Step 4: Count SPC violations for the week (query audit_log or recompute)
    spc_violation_count = await count_spc_violations_in_range(db, week_start, week_end)

    # Step 5: Build context and generate PDF
    context = WeeklyTrendContext(
        week_start=week_start, week_end=week_end,
        aggregates=WeeklyTrendData(
            week_start=week_start, week_end=week_end,
            batch_count=batch_count, mean_titer=mean_titer,
            mean_viability=mean_viability,
            spc_violation_count=spc_violation_count,
            batches_released=released, batches_rejected=rejected,
        ),
        batch_list=batch_list,
    )
    pdf_bytes = weekly_trend_generator.generate(context)

    # Step 6: Persist and audit (same pattern as batch report)
    report = await persist_report(
        report_type=ReportType.WEEKLY_TREND,
        title=f"Weekly Trend Summary - {week_start.date()} to {week_end.date()}",
        pdf_bytes=pdf_bytes,
        period_start=week_start, period_end=week_end,
    )
    return report
```

## Example Usage

### REST API Endpoints

```python
# POST /api/v1/reports/batch — Generate batch report on demand
@router.post("/reports/batch", response_model=ApiResponse)
async def generate_batch_report(
    request: ReportGenerateRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_role(Role.ANALYST)),
    ip_address: str = Depends(get_client_ip),
):
    orchestrator = ReportOrchestrator(db, AuditLogger(db), DataIntegrityVerifier(db, AuditLogger(db)), LIMSClient())
    report = await orchestrator.generate_batch_report(request.batch_id, user.username, ip_address)
    return ApiResponse(success=True, data=ReportResponse.model_validate(report))


# POST /api/v1/reports/{report_id}/sign — Apply electronic signature
@router.post("/reports/{report_id}/sign", response_model=ApiResponse)
async def sign_report(
    report_id: str,
    request: SignReportRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
    ip_address: str = Depends(get_client_ip),
):
    sig_service = SignatureService(db, AuditLogger(db))
    signature = await sig_service.apply_signature(report_id, user, request.meaning, ip_address)
    return ApiResponse(success=True, data=SignatureResponse.model_validate(signature))


# GET /api/v1/reports/{report_id} — Get report with signatures
@router.get("/reports/{report_id}", response_model=ApiResponse)
async def get_report(
    report_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_role(Role.READER)),
):
    report = await db.get(ReportRecord, report_id)
    if not report:
        raise ReportNotFoundError(report_id)
    return ApiResponse(success=True, data=ReportResponse.model_validate(report))


# GET /api/v1/reports/{report_id}/download — Download PDF
@router.get("/reports/{report_id}/download")
async def download_report(
    report_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_role(Role.READER)),
):
    report = await db.get(ReportRecord, report_id)
    if not report:
        raise ReportNotFoundError(report_id)
    return FileResponse(report.file_path, media_type="application/pdf", filename=Path(report.file_path).name)


# GET /api/v1/reports — List reports with filtering
@router.get("/reports", response_model=ApiResponse)
async def list_reports(
    report_type: ReportType | None = None,
    batch_id: str | None = None,
    status: ReportStatus | None = None,
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_role(Role.READER)),
):
    # Query with optional filters, pagination
    ...
```

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system — essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: Data Integrity Gate

*For any* batch ID and set of process data rows, if `generate_batch_report(batch_id)` returns a report successfully, then all process data rows for that batch have `calculate_checksum(row.parameter_value, row.time, row.batch_id) == row.checksum`. If any row has a mismatched checksum, a DataIntegrityError is raised and no report is generated.

**Validates: Requirements 2.1, 2.2, 2.3, 2.4**

### Property 2: Checksum Determinism

*For any* parameter_value, timestamp, and batch_id, calling `calculate_checksum(parameter_value, time, batch_id)` multiple times with the same inputs always returns the same 64-character hexadecimal string.

**Validates: Requirement 2.4**

### Property 3: PDF Validity and Content Completeness

*For any* valid BatchReportContext, `BatchReportGenerator.generate(context)` returns non-empty bytes that begin with a `%PDF-` header and the PDF contains all required sections: batch summary, process parameter trend charts, SPC violation summary, quality outcomes, and analytical results.

**Validates: Requirements 1.3, 1.5**

### Property 4: SPC Chart Threshold

*For any* batch context and process parameter, if the parameter has at least 10 data points then an SPC chart is included in the report for that parameter; if the parameter has fewer than 10 data points then the SPC chart is omitted and the remaining report sections are still generated.

**Validates: Requirements 1.6, 10.5**

### Property 5: Report Status Lifecycle

*For any* report and any sequence of status transition attempts, only transitions following the order `generating` → `generated` → `analyst_signed` → `approved` succeed. Backward transitions are rejected. `failed` is a terminal state reachable only from `generating`. Analyst signatures are accepted only when status is `generated`, and approver signatures are accepted only when status is `analyst_signed`.

**Validates: Requirements 3.1, 3.2, 3.3, 3.4, 4.1, 4.2, 4.3**

### Property 6: Signature Ordering

*For any* report, if an ElectronicSignature with `role=approver` exists, then an ElectronicSignature with `role=analyst` also exists for that report with a strictly earlier `signed_at` timestamp.

**Validates: Requirement 3.6**

### Property 7: Signature Uniqueness

*For any* report and user, at most one ElectronicSignature exists for the pair `(report_id, user_id)`. A second signature attempt by the same user on the same report is rejected with a DuplicateSignatureError.

**Validates: Requirement 3.5**

### Property 8: Audit Completeness

*For any* report lifecycle event (generation started, report generated, signature applied, data integrity violation, generation failed), a corresponding AuditLog entry exists with matching entity_id, action, user_id, and ip_address.

**Validates: Requirements 5.1, 5.2, 5.3, 5.4, 5.5**

### Property 9: File Checksum Consistency

*For any* generated report, `report.file_checksum` equals `compute_sha256(read_bytes(report.file_path))`. The stored SHA-256 checksum always matches the actual PDF file bytes on disk.

**Validates: Requirements 11.1, 11.3**

### Property 10: Weekly Trend Aggregation Accuracy

*For any* set of batches completed within a week range, the weekly trend aggregates satisfy: `batch_count == count(batches)`, `mean_titer == arithmetic_mean(non-null final_titer_g_l values)`, and `mean_viability == arithmetic_mean(non-null final_viability_pct values)`.

**Validates: Requirements 6.2, 6.3**

### Property 11: Chart Export Validity

*For any* valid Plotly figure, SPC chart result, or set of x/y values with title and labels, the Chart_Exporter produces non-empty PNG bytes.

**Validates: Requirements 8.1, 8.2, 8.3**

### Property 12: LIMS Graceful Degradation

*For any* batch report generation where the LIMS_Client returns an error or times out, the Report_Orchestrator still produces a valid PDF with a "LIMS data unavailable" placeholder instead of the LIMS section.

**Validates: Requirement 10.1**

### Property 13: Report Filter Correctness

*For any* combination of report list filters (report_type, batch_id, status), all returned reports match every specified filter criterion.

**Validates: Requirement 9.5**

### Property 14: Timestamp Consistency

*For any* signature on a report, `signature.signed_at` is timezone-aware UTC and `signature.signed_at >= report.generated_at`.

**Validates: Requirements 3.1, 3.2**

## Error Handling

### Error Scenario 1: Data Integrity Violation

**Condition**: SHA-256 checksum mismatch detected during `verify_batch_data()`
**Response**: `DataIntegrityError` raised, report generation blocked entirely, HTTP 500 returned
**Recovery**: Manual investigation required. Audit log contains the specific row (batch_id, parameter_name, timestamp) with mismatched checksums. No automatic retry — data tampering must be investigated.

### Error Scenario 2: Batch Not Found

**Condition**: `batch_id` does not exist in the `batches` table
**Response**: `BatchNotFoundError` raised, HTTP 404 returned via existing exception handler
**Recovery**: Client retries with correct batch_id. No side effects.

### Error Scenario 3: Insufficient Process Data

**Condition**: No `process_data` rows exist for the batch, or fewer than minimum required for SPC analysis
**Response**: `InsufficientDataError` raised, HTTP 422 returned. Report generation proceeds without SPC charts if data exists but is below SPC threshold (10 points).
**Recovery**: Wait for more data ingestion, then retry.

### Error Scenario 4: LIMS Fetch Failure

**Condition**: LIMS API returns HTTP 5xx after 3 retries, or network timeout
**Response**: Report generation continues without LIMS section. LIMS results section shows "LIMS data unavailable" placeholder. Warning logged.
**Recovery**: LIMS section can be populated on report regeneration once LIMS is available.

### Error Scenario 5: Invalid Signature State

**Condition**: Analyst tries to sign a report that is not in `generated` state, or approver tries to sign before analyst
**Response**: `InvalidSignatureStateError` raised, HTTP 409 (Conflict) returned
**Recovery**: Client must wait for the correct state transition before retrying.

### Error Scenario 6: Duplicate Signature

**Condition**: Same user attempts to sign the same report twice
**Response**: `DuplicateSignatureError` raised, HTTP 409 returned
**Recovery**: No action needed — signature already recorded.

### Error Scenario 7: PDF Generation Failure

**Condition**: ReportLab or Plotly chart export fails (e.g., memory, invalid data)
**Response**: Report status set to `failed`, error details logged to audit trail, HTTP 500 returned
**Recovery**: Investigate error details in audit log, fix data issues, retry generation.

### Error Scenario 8: File System Write Failure

**Condition**: Cannot write PDF to `report_output_dir` (permissions, disk full)
**Response**: Report status set to `failed`, `IOError` logged, HTTP 500 returned
**Recovery**: Fix filesystem issue, retry generation. Report record exists with `failed` status for traceability.

## Testing Strategy

### Unit Testing Approach

Unit tests mock all external dependencies (database, filesystem, LIMS, Kafka) and verify component logic in isolation.

**Key test cases**:
- `test_batch_report_generates_valid_pdf`: Mock batch data, verify `generate()` returns bytes starting with `%PDF-`
- `test_signature_records_correct_user_and_timestamp`: Mock report in `generated` state, apply analyst signature, verify user_id, signed_at, meaning, ip_address fields
- `test_checksum_mismatch_raises_error`: Insert process data with tampered checksum, verify `DataIntegrityError` raised and audit log entry created
- `test_signature_ordering_enforced`: Verify approver cannot sign before analyst, analyst cannot sign report in wrong state
- `test_duplicate_signature_rejected`: Apply signature, attempt same user again, verify rejection
- `test_report_status_transitions`: Verify `generated` → `analyst_signed` → `approved` lifecycle
- `test_weekly_trend_aggregation`: Mock batch data for a week, verify correct batch_count, mean_titer, violation_count
- `test_monthly_dashboard_kpis`: Mock monthly data, verify OEE proxy and right-first-time calculations
- `test_lims_failure_graceful_degradation`: Mock LIMS returning 500, verify report generates without LIMS section

### Property-Based Testing Approach

**Property Test Library**: Hypothesis

**Properties to test**:
- `test_pdf_always_valid_for_any_batch_data`: Generate batch reports with arbitrary valid batch data (Hypothesis strategies for Batch, ProcessData), verify PDF bytes always start with `%PDF-` and have length > 0
- `test_checksum_verification_deterministic`: For any (parameter_value, timestamp, batch_id), `calculate_checksum()` always returns the same 64-char hex string
- `test_signature_state_machine`: Generate random sequences of signature operations, verify state machine invariants hold (no backward transitions, ordering enforced)
- `test_weekly_aggregation_consistency`: For any set of batches with random titers/viabilities, verify mean_titer equals arithmetic mean of non-null values

### Integration Testing Approach

Integration tests require Docker Compose services (TimescaleDB, Kafka, Redis).

**Key integration tests**:
- `test_full_batch_report_end_to_end`: Insert batch + process_data into test DB, trigger report generation, verify PDF file exists on disk, report record in DB, audit log entries
- `test_kafka_event_triggers_report`: Publish `batch_completed` event to Kafka, verify report generated within timeout
- `test_signature_workflow_end_to_end`: Generate report, apply analyst signature, apply approver signature, verify final status is `approved`
- `test_data_integrity_blocks_report`: Insert process data with invalid checksum, attempt report generation, verify blocked with audit trail

## Performance Considerations

- **Batch report generation target**: < 10 minutes after batch completion event. The bottleneck is SPC chart generation for multiple parameters — parallelize chart generation using `asyncio.gather()` for independent parameters.
- **Plotly chart export**: Use `kaleido` engine for server-side PNG export (no browser dependency). Pre-size charts to avoid re-rendering.
- **Database queries**: Use batch queries (`SELECT ... WHERE batch_id = ? ORDER BY time`) with existing TimescaleDB indexes (`idx_pd_batch_param_time`). Avoid N+1 queries by fetching all process data in a single query grouped by parameter.
- **PDF file size**: Embed charts as compressed PNG (not SVG) to keep PDF size manageable. Target < 15MB per batch report.
- **Weekly/monthly reports**: These aggregate across multiple batches. Use SQL aggregation (`AVG`, `COUNT`, `SUM`) rather than loading all rows into Python.
- **Memory**: Stream large process data sets rather than loading entire batch into memory. Use pandas chunked reading for batches with > 100K data points.

## Security Considerations

- **21 CFR Part 11 compliance**: Electronic signatures include user_id, timestamp, IP address, and meaning. All signature events are immutably logged.
- **EU GMP Annex 11**: Audit trail covers all report lifecycle events. Data integrity verified via SHA-256 checksums before report generation.
- **Role-based access**: Report generation requires `ANALYST` role. Signing requires `ANALYST` or `APPROVER`. Viewing/downloading requires `READER`. Admin can access all.
- **Immutable audit log**: All report events (generation, signing, integrity violations) are append-only in `audit_log` table. No UPDATE or DELETE operations permitted.
- **PDF integrity**: Generated PDF checksum (SHA-256) stored in `reports.file_checksum`. Can be verified at any time to detect post-generation tampering.
- **IP address capture**: All signature and generation events record the client IP address for traceability.
- **Report file access**: PDF files stored on server filesystem. Access controlled through API endpoints with JWT authentication — no direct filesystem access exposed.

## Dependencies

- **ReportLab** — PDF generation library (already in project dependencies)
- **Plotly** — Chart generation (already in project dependencies)
- **kaleido** — Plotly static image export engine (new dependency, needed for server-side PNG export)
- **Existing components** (no new dependencies):
  - `src/core/audit.py` — AuditLogger, compute_sha256, calculate_checksum, verify_data_integrity, DataIntegrityError
  - `src/core/auth.py` — User, Role, require_role, get_current_user
  - `src/core/config.py` — Settings (report_output_dir)
  - `src/models/bioprocess.py` — Batch, ProcessData, AuditLog
  - `src/modules/bioprocess/analytics/spc.py` — SPCChartGenerator, SPCChartResult
  - `src/modules/bioprocess/analytics/batch_analyzer.py` — BatchAnalyzer, ComparisonResult
  - `src/modules/bioprocess/ingestion/lims_client.py` — LIMSClient
  - `src/modules/bioprocess/analytics/exceptions.py` — BatchNotFoundError, InsufficientDataError, DataIntegrityError
  - `src/schemas/bioprocess.py` — BatchRecord, LIMSResult, ApiResponse, QualityStatus
