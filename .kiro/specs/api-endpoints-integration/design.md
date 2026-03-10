# Design Document: API Endpoints & Integration (M1.5)

## Overview

This design covers the implementation of the BioProSense REST API layer (M1.5), replacing stub endpoints with full database-backed implementations, exposing all M1.2 batch analytics operations (comparison, golden batch, MVA, deviation score, SPC, correlation), all M1.3 predictive model endpoints (titer, viability, impurity, downstream yield, model drift monitoring), all M1.4 automated reporting endpoints (batch report generation, weekly/monthly summaries, electronic signatures, report listing/download), adding a WebSocket real-time streaming endpoint, wiring up JWT authentication middleware across all routes, ensuring OpenAPI documentation completeness, and providing integration tests with ≥80% coverage on the `api/` package.

The existing codebase already provides: a FastAPI app with lifespan management and centralized exception handlers (`src/main.py`), JWT auth with role-based access control (`src/core/auth.py`), async SQLAlchemy sessions (`src/core/database.py`), ORM models for `Batch`, `ProcessData`, and `AuditLog` (`src/models/bioprocess.py`), ORM models for `ReportRecord` and `ElectronicSignature` (`src/models/reporting.py`), Pydantic schemas (`src/schemas/bioprocess.py`, `src/schemas/predictive_models.py`), a `BatchAnalyzer` with `compare_batches`, `calculate_deviation_score`, `identify_golden_batch`, and `multivariate_analysis` (`src/modules/bioprocess/analytics/batch_analyzer.py`), SPC chart generation (`src/modules/bioprocess/analytics/spc.py`), correlation analysis (`src/modules/bioprocess/analytics/correlation.py`), a prediction router with `TiterPredictor`, `ImpurityClassifier`, `ViabilityTrajectoryModel`, and `DownstreamYieldModel` (`src/modules/bioprocess/models/router.py`), a `ModelMonitor` for PSI drift detection (`src/modules/bioprocess/models/model_monitor.py`), a `ReportOrchestrator` for batch/weekly/monthly PDF generation (`src/modules/bioprocess/reporting/orchestrator.py`), a `SignatureService` for 21 CFR Part 11 electronic signatures (`src/modules/bioprocess/reporting/signature_service.py`), and a Kafka `SensorDataConsumer` (`src/modules/bioprocess/ingestion/kafka_consumer.py`). The stub endpoints in `src/api/v1/bioprocess.py` (`list_batches`, `get_batch_details`, `predict_batch_titer`, `compare_batch`) need to be replaced with real implementations, and new endpoints need to be added for the remaining predictive models, reporting, and monitoring.

## Architecture

```mermaid
graph TD
    Client[HTTP/WS Client] -->|REST| FW[FastAPI Router]
    Client -->|WebSocket| WS[WebSocket Handler]
    
    FW -->|Auth Dependency| AUTH[JWT Auth Middleware]
    WS -->|Auth on Connect| AUTH
    
    AUTH -->|get_current_user| FW
    
    subgraph "Batch CRUD (M1.2)"
        FW -->|GET /batches| LB[list_batches]
        FW -->|GET /batches/:id| GBD[get_batch_details]
        FW -->|GET /batches/:id/comparison| CB[compare_batch]
    end
    
    subgraph "Predictive Models (M1.3)"
        FW -->|POST /batches/:id/predict-titer| PT[predict_titer]
        FW -->|POST /batches/:id/predict-viability| PV[predict_viability]
        FW -->|POST /batches/:id/classify-impurity| PI[classify_impurity]
        FW -->|POST /batches/:id/predict-downstream-yield| PD[predict_downstream_yield]
        FW -->|GET /monitor/psi/:model| PSI[get_psi_score]
    end
    
    subgraph "Reporting (M1.4)"
        FW -->|POST /reports/batch/:id| RBR[generate_batch_report]
        FW -->|POST /reports/weekly-trend| RWT[generate_weekly_trend]
        FW -->|POST /reports/monthly-dashboard| RMD[generate_monthly_dashboard]
        FW -->|POST /reports/:id/sign| RSG[apply_signature]
        FW -->|GET /reports| RL[list_reports]
        FW -->|GET /reports/:id/download| RDL[download_report]
    end
    
    LB -->|SQLAlchemy| DB[(TimescaleDB)]
    GBD -->|SQLAlchemy| DB
    CB -->|BatchAnalyzer| BA[BatchAnalyzer]
    BA -->|SQLAlchemy| DB
    
    PT -->|TiterPredictor| ML[MLflow Models]
    PV -->|ViabilityTrajectoryModel| ML
    PI -->|ImpurityClassifier| ML
    PD -->|DownstreamYieldModel| ML
    PSI -->|ModelMonitor| ML
    PT -->|FeatureEngineer| DB
    PI -->|FeatureEngineer| DB
    PD -->|FeatureEngineer| DB
    
    RBR -->|ReportOrchestrator| RO[ReportOrchestrator]
    RWT -->|ReportOrchestrator| RO
    RMD -->|ReportOrchestrator| RO
    RSG -->|SignatureService| SS[SignatureService]
    RO -->|SQLAlchemy| DB
    RO -->|DataIntegrityVerifier| DB
    SS -->|SQLAlchemy| DB
    
    WS -->|KafkaConsumer| KF[Kafka Topic]
    KF -->|sensor-data.bioreactor-{id}| WS
    
    PT -->|Audit Log| AL[AuditLogger]
    PV -->|Audit Log| AL
    PI -->|Audit Log| AL
    PD -->|Audit Log| AL
    RBR -->|Audit Log| AL
    RSG -->|Audit Log| AL
    AL -->|Insert| DB
```

## Sequence Diagrams

### M1.5.1 — List Batches

```mermaid
sequenceDiagram
    participant C as Client
    participant R as Router
    participant A as Auth
    participant DB as TimescaleDB

    C->>R: GET /api/v1/bioprocess/batches?facility=X&page=1&limit=100
    R->>A: get_current_user(token)
    A-->>R: User(roles=[reader])
    R->>DB: SELECT COUNT(*) FROM batches WHERE filters
    DB-->>R: total_count
    R->>DB: SELECT * FROM batches WHERE filters OFFSET/LIMIT
    DB-->>R: rows[]
    R-->>C: {success: true, data: [BatchSummary...], meta: {total, page, limit}}
```

### M1.5.3 — Predict Titer

```mermaid
sequenceDiagram
    participant C as Client
    participant R as Router
    participant A as Auth
    participant DB as TimescaleDB
    participant TP as TiterPredictor
    participant AL as AuditLogger

    C->>R: POST /api/v1/bioprocess/batches/{id}/predict-titer {prediction_day: 7}
    R->>A: require_role("analyst")
    A-->>R: User(roles=[analyst])
    R->>DB: SELECT * FROM batches WHERE batch_id = id
    DB-->>R: batch (or 404)
    R->>R: Validate batch.quality_status == "pending" (in-progress)
    R->>DB: SELECT * FROM process_data WHERE batch_id = id AND time <= day_cutoff
    DB-->>R: process_data rows
    R->>TP: predict(features_df)
    TP-->>R: {predicted_titer_g_l, confidence_interval_90, model_version, feature_importances}
    R->>AL: create_entry(action="titer_prediction", entity_id=batch_id, ...)
    AL->>DB: INSERT INTO audit_log
    R-->>C: {success: true, data: {predicted_titer_g_l, confidence_interval_90, model_version}}
```

### M1.5.5 — WebSocket Real-Time Stream

```mermaid
sequenceDiagram
    participant C as Client
    participant WS as WebSocket Handler
    participant A as Auth
    participant KF as Kafka

    C->>WS: WS /api/v1/bioprocess/realtime/{bioreactor_id}/stream?token=JWT
    WS->>A: validate JWT from query param
    A-->>WS: User (or close 1008)
    WS->>KF: Subscribe to bioprocess.sensor-data (filter bioreactor_id)
    loop Every message
        KF-->>WS: SensorReading JSON
        WS-->>C: SensorReading JSON frame
    end
    loop Every 30s
        WS-->>C: ping frame
    end
    C->>WS: close
    WS->>KF: Unsubscribe / close consumer
```

### M1.5.6 — Predict Viability

```mermaid
sequenceDiagram
    participant C as Client
    participant R as Router
    participant A as Auth
    participant DB as TimescaleDB
    participant VM as ViabilityTrajectoryModel
    participant AL as AuditLogger

    C->>R: POST /api/v1/bioprocess/batches/{id}/predict-viability {current_day: 5, forecast_hours: 48}
    R->>A: require_role("analyst")
    A-->>R: User(roles=[analyst])
    R->>VM: forecast(batch_id, current_day, forecast_hours)
    VM->>DB: Query VCD, glucose, lactate time-series
    DB-->>VM: process_data rows
    VM-->>R: {forecast, alert_triggered, alert_time, model_version}
    R->>AL: log_prediction(action="viability_prediction", ...)
    AL->>DB: INSERT INTO audit_log
    R-->>C: {success: true, data: {forecast, alert_triggered, alert_time, model_version}}
```

### M1.5.7 — Classify Impurity

```mermaid
sequenceDiagram
    participant C as Client
    participant R as Router
    participant A as Auth
    participant DB as TimescaleDB
    participant FE as FeatureEngineer
    participant IC as ImpurityClassifier
    participant AL as AuditLogger

    C->>R: POST /api/v1/bioprocess/batches/{id}/classify-impurity {prediction_day: 7}
    R->>A: require_role("analyst")
    A-->>R: User(roles=[analyst])
    R->>FE: engineer_features(batch_id, prediction_day)
    FE->>DB: Query process_data
    DB-->>FE: feature rows
    FE-->>R: FeatureVector
    R->>IC: classify(features_df)
    IC-->>R: {classification, confidence, impurity_predictions, model_version}
    R->>AL: log_prediction(action="impurity_classification", ...)
    AL->>DB: INSERT INTO audit_log
    R-->>C: {success: true, data: {classification, confidence, impurity_predictions}}
```

### M1.5.8 — Predict Downstream Yield

```mermaid
sequenceDiagram
    participant C as Client
    participant R as Router
    participant A as Auth
    participant DB as TimescaleDB
    participant FE as FeatureEngineer
    participant DY as DownstreamYieldModel
    participant AL as AuditLogger

    C->>R: POST /api/v1/bioprocess/batches/{id}/predict-downstream-yield {prediction_day: 10}
    R->>A: require_role("analyst")
    A-->>R: User(roles=[analyst])
    R->>FE: engineer_features(batch_id, prediction_day)
    FE->>DB: Query process_data
    DB-->>FE: feature rows
    FE-->>R: FeatureVector
    R->>DY: predict_yield(features_df)
    DY-->>R: {predicted_yield_pct, confidence_interval_90, risk_level, model_version}
    R->>AL: log_prediction(action="downstream_yield_prediction", ...)
    AL->>DB: INSERT INTO audit_log
    R-->>C: {success: true, data: {predicted_yield_pct, confidence_interval_90, risk_level}}
```

### M1.5.9 — Generate Batch Report

```mermaid
sequenceDiagram
    participant C as Client
    participant R as Router
    participant A as Auth
    participant RO as ReportOrchestrator
    participant DIV as DataIntegrityVerifier
    participant DB as TimescaleDB
    participant AL as AuditLogger

    C->>R: POST /api/v1/bioprocess/reports/batch/{batch_id}
    R->>A: require_role("analyst")
    A-->>R: User(roles=[analyst])
    R->>RO: generate_batch_report(batch_id, user_id, ip_address)
    RO->>AL: audit "report_generation_started"
    RO->>DIV: verify_batch_data(batch_id)
    DIV->>DB: Verify SHA-256 checksums
    DIV-->>RO: OK (or DataIntegrityError)
    RO->>DB: Fetch batch + process_data + SPC
    DB-->>RO: data
    RO->>RO: Generate PDF (ReportLab)
    RO->>DB: INSERT ReportRecord (status=generated)
    RO->>AL: audit "report_generated"
    RO-->>R: ReportRecord
    R-->>C: {success: true, data: {id, report_type, status, file_path, file_checksum, ...}}
```

### M1.5.10 — Electronic Signature Workflow

```mermaid
sequenceDiagram
    participant C as Client
    participant R as Router
    participant A as Auth
    participant SS as SignatureService
    participant DB as TimescaleDB
    participant AL as AuditLogger

    C->>R: POST /api/v1/bioprocess/reports/{report_id}/sign {meaning: "Reviewed and verified"}
    R->>A: require_role("analyst") or require_role("approver")
    A-->>R: User(roles=[analyst])
    R->>SS: apply_signature(report_id, user, meaning, ip_address)
    SS->>DB: SELECT report WHERE id = report_id
    DB-->>SS: ReportRecord (status=generated)
    SS->>SS: Validate: analyst can sign generated reports
    SS->>DB: Check no duplicate signature from this user
    SS->>DB: INSERT ElectronicSignature
    SS->>DB: UPDATE report SET status = analyst_signed
    SS->>AL: audit "signature_applied"
    SS-->>R: ElectronicSignature
    R-->>C: {success: true, data: {id, user_id, role, meaning, signed_at}}
```

## Components and Interfaces

### Component 1: Batch Query Service (inline in router)

**Purpose**: Executes filtered, paginated queries against the `batches` table.

```python
async def list_batches(
    facility: str | None,
    product: str | None,
    start_date: str | None,   # ISO-8601
    end_date: str | None,     # ISO-8601
    status: str | None,       # QualityStatus value
    page: int,                # >= 1
    limit: int,               # 1..500, default 100
    db: AsyncSession,
    current_user: User,
) -> ApiResponse:
    """Returns paginated BatchSummary list with PaginationMeta."""
```

**Responsibilities**:
- Build dynamic WHERE clause from non-None filter params
- Parse `start_date`/`end_date` as ISO-8601 datetime, return 422 on invalid format
- Execute COUNT query for total, then SELECT with OFFSET/LIMIT
- Map ORM `Batch` rows to `BatchSummary` Pydantic models
- Return standard envelope with `PaginationMeta`

### Component 2: Batch Detail Service (inline in router)

```python
async def get_batch_details(
    batch_id: str,
    db: AsyncSession,
    current_user: User,
) -> ApiResponse:
    """Returns full batch record with process parameter summary."""
```

**Responsibilities**:
- Query `Batch` by PK; raise `BatchNotFoundError` if None (→ 404 via exception handler)
- Aggregate `ProcessData` for the batch: min, max, mean, std per parameter_name
- Return batch fields + `parameter_summary` dict

### Component 3: Titer Prediction Endpoint

```python
async def predict_batch_titer(
    batch_id: str,
    request: TiterPredictionRequest,  # {prediction_day: int}  1..14
    db: AsyncSession,
    current_user: User,              # require_role("analyst")
    http_request: Request,
) -> ApiResponse:
    """Calls TiterPredictor and logs audit entry."""
```

**Responsibilities**:
- Validate batch exists and is in-progress (`quality_status == "pending"`, `end_date is None`); 422 otherwise
- Query process data up to `prediction_day` cutoff
- Build feature DataFrame via `feature_engineering` module
- Call `TiterPredictor.predict(features_df)`
- Create audit log entry with prediction details
- Return `TiterPredictionResponse`

### Component 4: Batch Comparison Endpoint

```python
async def compare_batch(
    batch_id: str,
    reference_batches: list[str] | None,  # Query param
    db: AsyncSession,
    current_user: User,
    http_request: Request,
) -> ApiResponse:
    """Compares batch against references using BatchAnalyzer."""
```

**Responsibilities**:
- If `reference_batches` is None, auto-select golden batch via `BatchAnalyzer.identify_golden_batch()`
- Call `BatchAnalyzer.compare_batches()` with `[batch_id] + reference_batches`
- Call `BatchAnalyzer.calculate_deviation_score()` for the target batch
- Return aligned time-series data + deviation scores

### Component 5: WebSocket Real-Time Stream

```python
@router.websocket("/realtime/{bioreactor_id}/stream")
async def realtime_stream(
    websocket: WebSocket,
    bioreactor_id: str,
) -> None:
    """Streams sensor readings from Kafka for a specific bioreactor."""
```

**Responsibilities**:
- Authenticate via `token` query parameter (JWT validation)
- Close with code 1008 (Policy Violation) on auth failure
- Create a Kafka consumer subscribed to `bioprocess.sensor-data` topic
- Filter messages by `bioreactor_id` field
- Send each matching `SensorReading` as JSON text frame
- Send WebSocket ping every 30 seconds
- Clean up Kafka consumer on disconnect or error


### Component 6: Auth Middleware Wiring

**Purpose**: Ensure all endpoints except `/health` require JWT authentication with appropriate roles.

```python
# Role requirements per endpoint:
# --- Batch CRUD (M1.2) ---
# GET  /batches                              → reader (any authenticated)
# GET  /batches/{id}                         → reader
# GET  /batches/{id}/comparison              → reader
# POST /batches/compare                      → analyst (already wired)
# POST /batches/golden-batch                 → analyst (already wired)
# POST /batches/multivariate-analysis        → analyst (already wired)
# POST /batches/deviation-score              → analyst (already wired)
# POST /batches/spc-chart                    → analyst (already wired)
# POST /batches/correlation                  → analyst (already wired)
# --- Predictive Models (M1.3) ---
# POST /batches/{id}/predict-titer           → analyst
# POST /batches/{id}/predict-viability       → analyst
# POST /batches/{id}/classify-impurity       → analyst
# POST /batches/{id}/predict-downstream-yield → analyst
# GET  /monitor/psi/{model_name}             → reader
# --- Reporting (M1.4) ---
# POST /reports/batch/{batch_id}             → analyst
# POST /reports/weekly-trend                 → analyst
# POST /reports/monthly-dashboard            → analyst
# GET  /reports                              → reader
# GET  /reports/{report_id}                  → reader
# GET  /reports/{report_id}/download         → reader
# GET  /reports/{report_id}/signatures       → reader
# POST /reports/{report_id}/sign             → analyst or approver
# --- WebSocket ---
# WS   /realtime/{id}/stream                 → reader
```

**Responsibilities**:
- Add `Depends(get_current_user)` to all GET endpoints (reader-level)
- Add `Depends(require_role("analyst"))` to all POST prediction and report generation endpoints
- Signature endpoint: validate user has `analyst` or `approver` role; the `SignatureService` enforces the correct role-to-state mapping
- WebSocket: extract token from query param, validate manually since OAuth2 bearer doesn't apply to WS

### Component 7: Viability Prediction Endpoint

```python
async def predict_viability(
    batch_id: str,
    request: ViabilityForecastRequest,  # {current_day: int, forecast_hours: int}
    db: AsyncSession,
    current_user: User,              # require_role("analyst")
    http_request: Request,
) -> ApiResponse:
    """Forecasts viability trajectory using ViabilityTrajectoryModel (LSTM)."""
```

**Responsibilities**:
- Delegate to `ViabilityTrajectoryModel.forecast(batch_id, current_day, forecast_hours)` which handles its own DB queries
- Build standardized `PredictionResult` with `alert_triggered`, `alert_time`, `forecast_horizon_hours`
- Log to `ModelMonitor` for drift tracking
- Create audit log entry and security log entry
- Return envelope response with forecast data

### Component 8: Impurity Classification Endpoint

```python
async def classify_impurity(
    batch_id: str,
    request: ImpurityClassificationRequest,  # {prediction_day: int}
    db: AsyncSession,
    current_user: User,              # require_role("analyst")
    http_request: Request,
) -> ApiResponse:
    """Classifies batch impurity levels using ImpurityClassifier (Random Forest)."""
```

**Responsibilities**:
- Run `FeatureEngineer.engineer_features(batch_id, prediction_day)` to build feature vector
- Validate features via `InputValidator`
- Call `ImpurityClassifier.classify(features_df)`
- Return `classification` (accept/reject), `confidence`, `impurity_predictions` per impurity type
- Create audit and security log entries

### Component 9: Downstream Yield Prediction Endpoint

```python
async def predict_downstream_yield(
    batch_id: str,
    request: DownstreamYieldRequest,  # {prediction_day: int}
    db: AsyncSession,
    current_user: User,              # require_role("analyst")
    http_request: Request,
) -> ApiResponse:
    """Predicts chromatography yield using DownstreamYieldModel (GBM)."""
```

**Responsibilities**:
- Run `FeatureEngineer.engineer_features(batch_id, prediction_day)` to build feature vector
- Validate features via `InputValidator`
- Call `DownstreamYieldModel.predict_yield(features_df)`
- Return `predicted_yield_pct`, `confidence_interval_90`, `risk_level`
- Create audit and security log entries

### Component 10: Model Drift Monitoring Endpoint

```python
async def get_psi_score(
    model_name: str,                 # Path param
    window_days: int = 30,           # Query param, default 30
    db: AsyncSession,
    current_user: User,              # reader-level
    http_request: Request,
) -> ApiResponse:
    """Returns PSI drift score for a deployed model."""
```

**Responsibilities**:
- Call `ModelMonitor.calculate_psi(model_name, window_days)`
- Return `psi_score`, `drift_detected` (true when PSI ≥ 0.2), `window_days`, `timestamp`
- Create audit and security log entries

### Component 11: Batch Report Generation Endpoint

```python
async def generate_batch_report(
    batch_id: str,
    db: AsyncSession,
    current_user: User,              # require_role("analyst")
    http_request: Request,
) -> ApiResponse:
    """Generates a GMP-compliant PDF batch report via ReportOrchestrator."""
```

**Responsibilities**:
- Instantiate `ReportOrchestrator` with DB session, `AuditLogger`, `DataIntegrityVerifier`
- Call `orchestrator.generate_batch_report(batch_id, user_id, ip_address)`
- Orchestrator handles: audit start → checksum verification → data fetch → SPC charts → LIMS fetch → PDF build → file write → persist `ReportRecord` → audit complete
- Return `ReportRecord` metadata in envelope response
- On `DataIntegrityError`, return 422; on `BatchNotFoundError`, return 404

### Component 12: Weekly Trend Report Endpoint

```python
async def generate_weekly_trend(
    week_start: str | None = None,   # ISO-8601 date, optional
    db: AsyncSession,
    current_user: User,              # require_role("analyst")
) -> ApiResponse:
    """Generates a weekly trend summary PDF."""
```

**Responsibilities**:
- Parse `week_start` as ISO-8601 date or default to previous Monday
- Call `orchestrator.generate_weekly_trend(week_start)`
- Return `ReportRecord` metadata

### Component 13: Monthly Dashboard Report Endpoint

```python
async def generate_monthly_dashboard(
    year: int,
    month: int,                      # 1..12
    db: AsyncSession,
    current_user: User,              # require_role("analyst")
) -> ApiResponse:
    """Generates a monthly manufacturing performance dashboard PDF."""
```

**Responsibilities**:
- Validate `month` in [1, 12]
- Call `orchestrator.generate_monthly_dashboard(year, month)`
- Return `ReportRecord` metadata with KPI summary

### Component 14: Electronic Signature Endpoint

```python
async def apply_signature(
    report_id: str,
    request: SignatureRequest,       # {meaning: str}
    db: AsyncSession,
    current_user: User,              # analyst or approver
    http_request: Request,
) -> ApiResponse:
    """Applies a 21 CFR Part 11 electronic signature to a report."""
```

**Responsibilities**:
- Instantiate `SignatureService` with DB session and `AuditLogger`
- Call `signature_service.apply_signature(report_id, user, meaning, ip_address)`
- Service enforces: report exists → correct status for role → no duplicate → create signature → advance status → audit
- Return `ElectronicSignature` record
- On `ReportNotFoundError` → 404; `InvalidSignatureStateError` → 422; `DuplicateSignatureError` → 409

### Component 15: Report Listing and Retrieval Endpoints

```python
async def list_reports(
    report_type: str | None = None,
    batch_id: str | None = None,
    status: str | None = None,
    page: int = 1,
    limit: int = 100,
    db: AsyncSession,
    current_user: User,
) -> ApiResponse:
    """Returns paginated list of ReportRecord summaries with optional filters."""

async def get_report(
    report_id: str,
    db: AsyncSession,
    current_user: User,
) -> ApiResponse:
    """Returns full ReportRecord including electronic signatures."""

async def get_report_signatures(
    report_id: str,
    db: AsyncSession,
    current_user: User,
) -> ApiResponse:
    """Returns list of electronic signatures for a report."""
```

**Responsibilities**:
- `list_reports`: Build dynamic WHERE clause from filters, paginate, return `ReportRecord` summaries
- `get_report`: Fetch by PK with eager-loaded signatures; 404 if not found
- `get_report_signatures`: Delegate to `SignatureService.get_signatures(report_id)`

### Component 16: Report Download Endpoint

```python
async def download_report(
    report_id: str,
    db: AsyncSession,
    current_user: User,
) -> FileResponse:
    """Returns the PDF file for a generated report."""
```

**Responsibilities**:
- Fetch `ReportRecord` by PK; 404 if not found
- Verify file exists on disk at `report.file_path`; 404 if file missing
- Return `FileResponse` with `Content-Type: application/pdf`

## Data Models

### Batch (existing ORM — no changes)

```python
class Batch(Base):
    __tablename__ = "batches"
    batch_id: str          # PK, String(50)
    product: str           # String(100)
    start_date: datetime   # DateTime(tz=True)
    end_date: datetime | None
    facility: str          # String(50)
    bioreactor_id: str     # String(50)
    scale_liters: float
    final_titer_g_l: float | None
    final_viability_pct: float | None
    quality_status: str    # "pending" | "released" | "rejected"
    created_at: datetime
```

### BatchSummary (existing Pydantic — response model for list endpoint)

```python
class BatchSummary(BaseModel):
    batch_id: str
    product: str
    start_date: datetime
    end_date: datetime | None
    facility: str
    bioreactor_id: str
    scale_liters: float
    final_titer_g_l: float | None
    final_viability_pct: float | None
    quality_status: QualityStatus
```

### BatchDetailResponse (new — extends BatchSummary with parameter summary)

```python
class BatchDetailResponse(BaseModel):
    """Full batch detail with process parameter statistics."""
    batch_id: str
    product: str
    start_date: datetime
    end_date: datetime | None
    facility: str
    bioreactor_id: str
    scale_liters: float
    final_titer_g_l: float | None
    final_viability_pct: float | None
    quality_status: QualityStatus
    created_at: datetime
    parameter_summary: dict[str, ParameterStats]

class ParameterStats(BaseModel):
    """Aggregated statistics for a single process parameter."""
    min: float
    max: float
    mean: float
    std: float
    count: int
    unit: str | None
```

### BatchComparisonResponse (new — response for GET comparison endpoint)

```python
class BatchComparisonResponse(BaseModel):
    """Comparison result for a single batch against references."""
    batch_id: str
    reference_batches: list[str]
    aligned_timeseries: dict  # serialized DataFrame (split orient)
    deviation_scores: dict[str, float]
    alignment_method: str
```

### TiterPredictionRequest (existing — body for predict-titer)

```python
class TiterPredictionRequest(BaseModel):
    prediction_day: int = Field(ge=1, le=14)
```

### TiterPredictionResponse (existing — response for predict-titer)

```python
class TiterPredictionResponse(BaseModel):
    predicted_titer_g_l: float
    confidence_interval_90: tuple[float, float] | None
    model_version: str
```

### ViabilityForecastRequest (existing — body for predict-viability)

```python
class ViabilityForecastRequest(BaseModel):
    batch_id: str
    current_day: int = Field(ge=1, le=14)
    forecast_hours: int = Field(default=48, ge=1, le=48)
```

### ImpurityClassificationRequest (existing — body for classify-impurity)

```python
class ImpurityClassificationRequest(BaseModel):
    batch_id: str
    prediction_day: int = Field(ge=1, le=14)
```

### DownstreamYieldRequest (existing — body for predict-downstream-yield)

```python
class DownstreamYieldRequest(BaseModel):
    batch_id: str
    prediction_day: int = Field(ge=1, le=14)
```

### SignatureRequest (new — body for electronic signature)

```python
class SignatureRequest(BaseModel):
    """Request body for applying an electronic signature."""
    meaning: str = Field(..., min_length=1, max_length=500,
                         description="Free-text meaning of signature (21 CFR Part 11)")
```

### ReportGenerateRequest (new — optional body for weekly/monthly reports)

```python
class WeeklyTrendRequest(BaseModel):
    """Optional request body for weekly trend generation."""
    week_start: str | None = Field(None, description="ISO-8601 date for week start; defaults to previous Monday")

class MonthlyDashboardRequest(BaseModel):
    """Request body for monthly dashboard generation."""
    year: int = Field(..., ge=2020, le=2100)
    month: int = Field(..., ge=1, le=12)
```

### ReportRecord (existing ORM — no changes)

```python
class ReportRecord(Base):
    __tablename__ = "reports"
    id: str                    # UUID4, PK
    report_type: str           # "batch" | "weekly_trend" | "monthly_dashboard"
    batch_id: str | None       # FK to batches (null for periodic reports)
    title: str
    status: str                # "generating" | "generated" | "analyst_signed" | "approved" | "failed"
    file_path: str
    file_checksum: str         # SHA-256 hex digest
    generated_by: str | None
    generated_at: datetime
    period_start: datetime | None
    period_end: datetime | None
    metadata_json: dict | None
    signatures: list[ElectronicSignature]  # relationship
```

### ElectronicSignature (existing ORM — no changes)

```python
class ElectronicSignature(Base):
    __tablename__ = "electronic_signatures"
    id: str                    # UUID4, PK
    report_id: str             # FK to reports
    user_id: str
    full_name: str
    role: str                  # "analyst" | "approver"
    meaning: str
    ip_address: str
    signed_at: datetime
```

### ReportSummaryResponse (new — response for report list/detail)

```python
class ReportSummaryResponse(BaseModel):
    """Report metadata returned in list and detail responses."""
    id: str
    report_type: str
    batch_id: str | None
    title: str
    status: str
    file_checksum: str
    generated_by: str | None
    generated_at: datetime
    period_start: datetime | None
    period_end: datetime | None

class ReportDetailResponse(ReportSummaryResponse):
    """Report detail including electronic signatures."""
    signatures: list[SignatureResponse]

class SignatureResponse(BaseModel):
    """Electronic signature in API responses."""
    id: str
    user_id: str
    full_name: str
    role: str
    meaning: str
    ip_address: str
    signed_at: datetime
```

## Algorithmic Pseudocode

### Algorithm 1: list_batches Query Builder

```python
async def _build_batch_query(
    db: AsyncSession,
    facility: str | None,
    product: str | None,
    start_date: str | None,
    end_date: str | None,
    quality_status: str | None,
    page: int,
    limit: int,
) -> tuple[list[Batch], int]:
    """
    Build filtered, paginated batch query.
    
    Preconditions:
        - page >= 1, 1 <= limit <= 500
        - start_date/end_date are ISO-8601 or None
        - quality_status is a valid QualityStatus value or None
    
    Postconditions:
        - Returns (rows, total_count) where len(rows) <= limit
        - total_count reflects all matching rows (not just current page)
        - rows are ordered by start_date DESC
    """
    stmt = select(Batch)
    count_stmt = select(func.count()).select_from(Batch)

    # Apply filters dynamically
    if facility is not None:
        stmt = stmt.where(Batch.facility == facility)
        count_stmt = count_stmt.where(Batch.facility == facility)
    if product is not None:
        stmt = stmt.where(Batch.product == product)
        count_stmt = count_stmt.where(Batch.product == product)
    if start_date is not None:
        parsed = datetime.fromisoformat(start_date)
        stmt = stmt.where(Batch.start_date >= parsed)
        count_stmt = count_stmt.where(Batch.start_date >= parsed)
    if end_date is not None:
        parsed = datetime.fromisoformat(end_date)
        stmt = stmt.where(Batch.start_date <= parsed)
        count_stmt = count_stmt.where(Batch.start_date <= parsed)
    if quality_status is not None:
        stmt = stmt.where(Batch.quality_status == quality_status)
        count_stmt = count_stmt.where(Batch.quality_status == quality_status)

    # Pagination
    offset = (page - 1) * limit
    stmt = stmt.order_by(Batch.start_date.desc()).offset(offset).limit(limit)

    total = (await db.execute(count_stmt)).scalar_one()
    rows = (await db.execute(stmt)).scalars().all()

    return list(rows), total
```

**Preconditions:**
- `db` is a valid async session
- `page >= 1`, `1 <= limit <= 500` (enforced by FastAPI Query validators)
- Date strings are ISO-8601 format or None

**Postconditions:**
- Returns `(rows, total_count)` where `len(rows) <= limit`
- `total_count` is the count of all matching rows across all pages
- Rows are ordered by `start_date` descending

**Loop Invariants:** N/A (no loops — single SQL execution)

### Algorithm 2: Batch Detail with Parameter Aggregation

```python
async def _get_batch_with_summary(
    db: AsyncSession,
    batch_id: str,
) -> dict:
    """
    Fetch batch and compute per-parameter statistics.
    
    Preconditions:
        - batch_id is a non-empty string
    
    Postconditions:
        - Raises BatchNotFoundError if batch does not exist
        - Returns dict with batch fields + parameter_summary
        - Each parameter in summary has min, max, mean, std, count, unit
    """
    # Step 1: Fetch batch
    batch = await db.get(Batch, batch_id)
    if batch is None:
        raise BatchNotFoundError(batch_id)

    # Step 2: Aggregate process data per parameter
    stmt = (
        select(
            ProcessData.parameter_name,
            func.min(ProcessData.parameter_value).label("min_val"),
            func.max(ProcessData.parameter_value).label("max_val"),
            func.avg(ProcessData.parameter_value).label("mean_val"),
            func.stddev(ProcessData.parameter_value).label("std_val"),
            func.count(ProcessData.parameter_value).label("count_val"),
            func.min(ProcessData.unit).label("unit"),
        )
        .where(ProcessData.batch_id == batch_id)
        .group_by(ProcessData.parameter_name)
    )
    result = await db.execute(stmt)
    param_rows = result.all()

    parameter_summary = {
        row.parameter_name: {
            "min": float(row.min_val),
            "max": float(row.max_val),
            "mean": float(row.mean_val),
            "std": float(row.std_val) if row.std_val is not None else 0.0,
            "count": row.count_val,
            "unit": row.unit,
        }
        for row in param_rows
    }

    return {**_batch_to_dict(batch), "parameter_summary": parameter_summary}
```

**Preconditions:**
- `batch_id` is a non-empty string
- `db` is a valid async session

**Postconditions:**
- Raises `BatchNotFoundError` if batch does not exist (handled by centralized 404 handler)
- Returns dict with all batch fields plus `parameter_summary`
- Each parameter entry has `min`, `max`, `mean`, `std`, `count`, `unit`
- `std` defaults to 0.0 when only one data point exists (stddev returns None)

### Algorithm 3: Titer Prediction with Audit

```python
async def _predict_titer(
    db: AsyncSession,
    batch_id: str,
    prediction_day: int,
    user: User,
    ip_address: str | None,
) -> dict:
    """
    Validate batch state, build features, predict, and audit.
    
    Preconditions:
        - 1 <= prediction_day <= 14
        - batch exists in database
        - batch is in-progress (quality_status == "pending", end_date is None)
    
    Postconditions:
        - Returns TiterPredictionResponse fields
        - Audit log entry created with action="titer_prediction"
        - No mutation to batch or process_data tables
    """
    # Step 1: Validate batch exists and is in-progress
    batch = await db.get(Batch, batch_id)
    if batch is None:
        raise BatchNotFoundError(batch_id)
    if batch.quality_status != "pending" or batch.end_date is not None:
        raise HTTPException(
            status_code=422,
            detail=f"Batch {batch_id} is not in-progress. Status: {batch.quality_status}",
        )

    # Step 2: Query process data up to prediction_day
    cutoff = batch.start_date + timedelta(days=prediction_day)
    stmt = (
        select(ProcessData)
        .where(ProcessData.batch_id == batch_id)
        .where(ProcessData.time <= cutoff)
        .order_by(ProcessData.time)
    )
    result = await db.execute(stmt)
    process_rows = result.scalars().all()

    if not process_rows:
        raise InsufficientDataError(
            operation="titer_prediction",
            required=1,
            available=0,
        )

    # Step 3: Build feature DataFrame
    features_df = build_features_from_process_data(process_rows, prediction_day)

    # Step 4: Predict
    predictor = TiterPredictor()
    prediction = predictor.predict(features_df)

    # Step 5: Audit log
    audit_logger = AuditLogger(db)
    await audit_logger.create_entry(
        action="titer_prediction",
        entity_type="batch",
        entity_id=batch_id,
        user_id=user.username,
        details={
            "prediction_day": prediction_day,
            "predicted_titer_g_l": prediction["predicted_titer_g_l"],
            "model_version": prediction["model_version"],
        },
        ip_address=ip_address,
    )

    return {
        "predicted_titer_g_l": prediction["predicted_titer_g_l"],
        "confidence_interval_90": prediction["confidence_interval_90"],
        "model_version": prediction["model_version"],
    }
```

**Preconditions:**
- `1 <= prediction_day <= 14` (enforced by Pydantic schema)
- Batch exists in database
- Batch is in-progress (`quality_status == "pending"`, `end_date is None`)

**Postconditions:**
- Returns prediction result dict with `predicted_titer_g_l`, `confidence_interval_90`, `model_version`
- Audit log entry created with action `"titer_prediction"`
- No mutation to `batches` or `process_data` tables

### Algorithm 4: WebSocket Stream with Heartbeat

```python
async def _stream_sensor_data(
    websocket: WebSocket,
    bioreactor_id: str,
) -> None:
    """
    Stream Kafka sensor data over WebSocket with 30s heartbeat.
    
    Preconditions:
        - WebSocket connection is accepted
        - JWT token validated from query param
        - bioreactor_id is a valid bioreactor identifier
    
    Postconditions:
        - Kafka consumer is always closed on exit (finally block)
        - WebSocket is closed cleanly on disconnect
    
    Loop Invariants:
        - Kafka consumer remains subscribed to topic throughout loop
        - heartbeat_task is always cancelled on exit
    """
    consumer = KafkaConsumer(
        settings.kafka_sensor_topic,
        bootstrap_servers=settings.kafka_bootstrap_servers.split(","),
        value_deserializer=lambda m: json.loads(m.decode("utf-8")),
        auto_offset_reset="latest",
        consumer_timeout_ms=1000,
    )

    async def heartbeat():
        while True:
            await asyncio.sleep(30)
            await websocket.send_json({"type": "ping", "timestamp": datetime.now(timezone.utc).isoformat()})

    heartbeat_task = asyncio.create_task(heartbeat())

    try:
        while True:
            records = await asyncio.to_thread(consumer.poll, 1000)
            for tp, messages in records.items():
                for msg in messages:
                    reading = msg.value
                    if reading.get("bioreactor_id") == bioreactor_id:
                        await websocket.send_json(reading)
    except WebSocketDisconnect:
        pass
    finally:
        heartbeat_task.cancel()
        consumer.close()
```

**Preconditions:**
- WebSocket connection accepted after JWT validation
- `bioreactor_id` is a non-empty string

**Postconditions:**
- Kafka consumer is always closed on exit (guaranteed by `finally`)
- Heartbeat task is always cancelled on exit
- WebSocket closes cleanly

**Loop Invariants:**
- Kafka consumer remains subscribed throughout the streaming loop
- Heartbeat task runs concurrently, sending ping every 30 seconds

### Algorithm 5: Viability Prediction Pipeline

```python
async def _predict_viability(
    db: AsyncSession,
    batch_id: str,
    current_day: int,
    forecast_hours: int,
    user: User,
    ip_address: str,
) -> dict:
    """
    Forecast viability trajectory via ViabilityTrajectoryModel.
    
    Preconditions:
        - 1 <= current_day <= 14, 1 <= forecast_hours <= 48
        - batch_id exists in database
    
    Postconditions:
        - Returns forecast trajectory, alert_triggered, alert_time, model_version
        - Audit log entry created
        - No mutation to batch or process_data tables
    """
    model = ViabilityTrajectoryModel(db_session=db)
    raw_result = await model.forecast(
        batch_id=batch_id,
        current_day=current_day,
        forecast_hours=forecast_hours,
    )

    prediction_result = _build_prediction_result(
        model_name="ViabilityTrajectory",
        model_version=raw_result.get("model_version", "0.0.0"),
        batch_id=batch_id,
        prediction_day=current_day,
        prediction=raw_result["forecast"],
    )
    prediction_result["alert_triggered"] = raw_result["alert_triggered"]
    prediction_result["alert_time"] = raw_result["alert_time"]
    prediction_result["forecast_horizon_hours"] = raw_result["forecast_horizon_hours"]

    # Audit + security logging (same pattern as titer)
    await audit_logger.log_prediction(...)
    await security_logger.log_request(...)

    return prediction_result
```

### Algorithm 6: Impurity Classification Pipeline

```python
async def _classify_impurity(
    db: AsyncSession,
    batch_id: str,
    prediction_day: int,
    user: User,
    ip_address: str,
) -> dict:
    """
    Classify batch impurity levels via FeatureEngineer → ImpurityClassifier.
    
    Preconditions:
        - 1 <= prediction_day <= 14
        - batch_id exists with sufficient process data
    
    Postconditions:
        - Returns classification (accept/reject), confidence, impurity_predictions
        - Audit log entry created
    """
    # 1. Feature engineering
    fe = FeatureEngineer(db_session=db)
    fv = await fe.engineer_features(batch_id, prediction_day)

    # 2. Input validation
    validator = InputValidator()
    validator.validate_dict(fv.features)

    # 3. Classify
    features_df = pd.DataFrame([fv.features])
    classifier = ImpurityClassifier(audit_logger=audit_logger)
    raw_result = classifier.classify(features_df)

    # 4. Build result with classification + confidence
    prediction_result = _build_prediction_result(
        model_name="ImpurityClassifier",
        model_version=raw_result.get("model_version", "0.0.0"),
        batch_id=batch_id,
        prediction_day=prediction_day,
        prediction=raw_result["impurity_predictions"],
    )
    prediction_result["classification"] = raw_result["classification"]
    prediction_result["confidence"] = raw_result["confidence"]

    return prediction_result
```

### Algorithm 7: Downstream Yield Prediction Pipeline

```python
async def _predict_downstream_yield(
    db: AsyncSession,
    batch_id: str,
    prediction_day: int,
    user: User,
    ip_address: str,
) -> dict:
    """
    Predict chromatography yield via FeatureEngineer → DownstreamYieldModel.
    
    Preconditions:
        - 1 <= prediction_day <= 14
        - batch_id exists with sufficient process data
    
    Postconditions:
        - Returns predicted_yield_pct, confidence_interval_90, risk_level
        - Audit log entry created
    """
    # 1. Feature engineering
    fe = FeatureEngineer(db_session=db)
    fv = await fe.engineer_features(batch_id, prediction_day)

    # 2. Input validation
    validator = InputValidator()
    validator.validate_dict(fv.features)

    # 3. Predict
    features_df = pd.DataFrame([fv.features])
    model = DownstreamYieldModel(audit_logger=audit_logger)
    raw_result = model.predict_yield(features_df)

    # 4. Build result with yield + risk
    ci = None
    if raw_result.get("confidence_interval_90"):
        lower, upper = raw_result["confidence_interval_90"]
        ci = ConfidenceInterval(lower=lower, upper=upper)

    prediction_result = _build_prediction_result(
        model_name="DownstreamYield",
        model_version=raw_result.get("model_version", "0.0.0"),
        batch_id=batch_id,
        prediction_day=prediction_day,
        prediction=raw_result["predicted_yield_pct"],
        confidence_interval=ci,
    )
    prediction_result["risk_level"] = raw_result["risk_level"]

    return prediction_result
```

### Algorithm 8: Batch Report Generation with Integrity Verification

```python
async def _generate_batch_report(
    db: AsyncSession,
    batch_id: str,
    user_id: str,
    ip_address: str,
) -> ReportRecord:
    """
    Generate a GMP-compliant PDF batch report.
    
    Preconditions:
        - batch_id exists in database
        - Process data checksums are valid
    
    Postconditions:
        - PDF file written to configured output directory
        - ReportRecord persisted with status "generated"
        - Audit log entries for start and completion
        - On failure: ReportRecord status set to "failed"
    """
    orchestrator = ReportOrchestrator(
        db_session=db,
        audit_logger=AuditLogger(db),
        integrity_verifier=DataIntegrityVerifier(db, AuditLogger(db)),
    )
    # Orchestrator handles full pipeline:
    # audit start → verify checksums → fetch batch + process_data →
    # generate SPC charts → fetch LIMS results → build PDF →
    # write file → persist ReportRecord → audit complete
    return await orchestrator.generate_batch_report(batch_id, user_id, ip_address)
```

### Algorithm 9: Electronic Signature Application

```python
async def _apply_signature(
    db: AsyncSession,
    report_id: str,
    user: User,
    meaning: str,
    ip_address: str,
) -> ElectronicSignature:
    """
    Apply a 21 CFR Part 11 electronic signature.
    
    Preconditions:
        - report_id exists in database
        - User has analyst or approver role
        - Report is in correct status for user's role
        - User has not already signed this report
    
    Postconditions:
        - ElectronicSignature record created
        - Report status advanced (generated → analyst_signed, or analyst_signed → approved)
        - Audit log entry created
    
    State Machine:
        generated --[analyst signs]--> analyst_signed --[approver signs]--> approved
    """
    service = SignatureService(db_session=db, audit_logger=AuditLogger(db))
    return await service.apply_signature(report_id, user, meaning, ip_address)
```

## Key Functions with Formal Specifications

### build_features_from_process_data()

```python
def build_features_from_process_data(
    process_rows: list[ProcessData],
    prediction_day: int,
) -> pd.DataFrame:
    """
    Transform raw process data rows into a single-row feature DataFrame
    suitable for TiterPredictor.predict().
    """
```

**Preconditions:**
- `len(process_rows) >= 1`
- All rows belong to the same `batch_id`
- `1 <= prediction_day <= 14`

**Postconditions:**
- Returns a single-row DataFrame
- Columns match TiterPredictor's expected feature schema
- All values are finite (no NaN/Inf)

### _batch_to_dict()

```python
def _batch_to_dict(batch: Batch) -> dict:
    """Convert ORM Batch to serializable dict matching BatchSummary fields."""
```

**Preconditions:**
- `batch` is a valid ORM Batch instance

**Postconditions:**
- Returns dict with all BatchSummary fields
- `start_date` and `end_date` are ISO-8601 strings
- `quality_status` is a string value

## Example Usage

```python
# Example 1: List batches with filters
response = client.get(
    "/api/v1/bioprocess/batches",
    params={"facility": "Site-Alpha", "product": "mAb-A", "page": 1, "limit": 50},
    headers=auth_headers,
)
assert response.status_code == 200
body = response.json()
assert body["success"] is True
assert len(body["data"]) <= 50
assert body["meta"]["page"] == 1

# Example 2: Get batch details
response = client.get(
    "/api/v1/bioprocess/batches/BATCH-001",
    headers=auth_headers,
)
assert response.status_code == 200
body = response.json()
assert "parameter_summary" in body["data"]
assert "pH" in body["data"]["parameter_summary"]

# Example 3: Predict titer (analyst role required)
response = client.post(
    "/api/v1/bioprocess/batches/BATCH-001/predict-titer",
    json={"prediction_day": 7},
    headers=analyst_headers,
)
assert response.status_code == 200
body = response.json()
assert 0 <= body["data"]["predicted_titer_g_l"] <= 20

# Example 4: Batch comparison with auto golden batch
response = client.get(
    "/api/v1/bioprocess/batches/BATCH-001/comparison",
    headers=auth_headers,
)
assert response.status_code == 200
body = response.json()
assert "deviation_scores" in body["data"]

# Example 5: Batch comparison with explicit references
response = client.get(
    "/api/v1/bioprocess/batches/BATCH-001/comparison",
    params={"reference_batches": ["BATCH-002", "BATCH-003"]},
    headers=auth_headers,
)

# Example 6: WebSocket stream
async with client.websocket_connect(
    f"/api/v1/bioprocess/realtime/BR-2000L-01/stream?token={jwt_token}"
) as ws:
    msg = await asyncio.wait_for(ws.receive_json(), timeout=5.0)
    assert "parameter_name" in msg or msg.get("type") == "ping"

# Example 7: Auth rejected — no token
response = client.get("/api/v1/bioprocess/batches")
assert response.status_code == 401

# Example 8: Auth rejected — wrong role
response = client.post(
    "/api/v1/bioprocess/batches/BATCH-001/predict-titer",
    json={"prediction_day": 7},
    headers=reader_only_headers,
)
assert response.status_code == 403

# Example 9: Predict viability (analyst role required)
response = client.post(
    "/api/v1/bioprocess/batches/BATCH-001/predict-viability",
    json={"batch_id": "BIO-2024-001", "current_day": 5, "forecast_hours": 48},
    headers=analyst_headers,
)
assert response.status_code == 200
body = response.json()
assert "alert_triggered" in body["data"]
assert "forecast" in body["data"]["prediction"]

# Example 10: Classify impurity
response = client.post(
    "/api/v1/bioprocess/batches/BATCH-001/classify-impurity",
    json={"batch_id": "BIO-2024-001", "prediction_day": 7},
    headers=analyst_headers,
)
assert response.status_code == 200
body = response.json()
assert body["data"]["classification"] in ("accept", "reject")
assert 0 <= body["data"]["confidence"] <= 1

# Example 11: Predict downstream yield
response = client.post(
    "/api/v1/bioprocess/batches/BATCH-001/predict-downstream-yield",
    json={"batch_id": "BIO-2024-001", "prediction_day": 10},
    headers=analyst_headers,
)
assert response.status_code == 200
body = response.json()
assert "predicted_yield_pct" in body["data"]["prediction"]
assert "risk_level" in body["data"]

# Example 12: Model drift monitoring
response = client.get(
    "/api/v1/bioprocess/monitor/psi/TiterPredictor",
    params={"window_days": 30},
    headers=auth_headers,
)
assert response.status_code == 200
body = response.json()
assert "psi_score" in body["data"]
assert isinstance(body["data"]["drift_detected"], bool)

# Example 13: Generate batch report
response = client.post(
    "/api/v1/bioprocess/reports/batch/BATCH-001",
    headers=analyst_headers,
)
assert response.status_code == 200
body = response.json()
assert body["data"]["report_type"] == "batch"
assert body["data"]["status"] == "generated"
report_id = body["data"]["id"]

# Example 14: Apply analyst signature
response = client.post(
    f"/api/v1/bioprocess/reports/{report_id}/sign",
    json={"meaning": "Reviewed and verified batch data"},
    headers=analyst_headers,
)
assert response.status_code == 200
body = response.json()
assert body["data"]["role"] == "analyst"

# Example 15: Apply approver signature
response = client.post(
    f"/api/v1/bioprocess/reports/{report_id}/sign",
    json={"meaning": "Approved for release"},
    headers=approver_headers,
)
assert response.status_code == 200
body = response.json()
assert body["data"]["role"] == "approver"

# Example 16: List reports with filters
response = client.get(
    "/api/v1/bioprocess/reports",
    params={"report_type": "batch", "status": "approved", "page": 1, "limit": 20},
    headers=auth_headers,
)
assert response.status_code == 200
body = response.json()
assert all(r["report_type"] == "batch" for r in body["data"])

# Example 17: Download report PDF
response = client.get(
    f"/api/v1/bioprocess/reports/{report_id}/download",
    headers=auth_headers,
)
assert response.status_code == 200
assert response.headers["content-type"] == "application/pdf"

# Example 18: Generate weekly trend report
response = client.post(
    "/api/v1/bioprocess/reports/weekly-trend",
    json={"week_start": "2026-03-02T00:00:00Z"},
    headers=analyst_headers,
)
assert response.status_code == 200
assert response.json()["data"]["report_type"] == "weekly_trend"

# Example 19: Generate monthly dashboard
response = client.post(
    "/api/v1/bioprocess/reports/monthly-dashboard",
    json={"year": 2026, "month": 2},
    headers=analyst_headers,
)
assert response.status_code == 200
assert response.json()["data"]["report_type"] == "monthly_dashboard"

# Example 20: Get report signatures
response = client.get(
    f"/api/v1/bioprocess/reports/{report_id}/signatures",
    headers=auth_headers,
)
assert response.status_code == 200
assert len(response.json()["data"]) == 2  # analyst + approver
```

## Error Handling

### Error Scenario 1: Batch Not Found (404)

**Condition**: `batch_id` does not exist in `batches` table
**Response**: Handled by centralized `batch_not_found_handler` in `main.py` → `{"success": false, "data": null, "error": "Batch 'X' not found", "error_type": "BatchNotFoundError", "context": {"batch_id": "X"}}`
**Recovery**: Client retries with valid batch_id

### Error Scenario 2: Batch Not In-Progress (422)

**Condition**: `predict-titer` called on a batch with `quality_status != "pending"` or `end_date is not None`
**Response**: `HTTPException(422, detail="Batch X is not in-progress")`
**Recovery**: Client should only predict on active batches

### Error Scenario 3: Insufficient Process Data (422)

**Condition**: No process data rows exist for the batch up to `prediction_day`
**Response**: Handled by centralized `insufficient_data_handler` → 422 with operation context
**Recovery**: Wait for more sensor data to be ingested

### Error Scenario 4: Invalid Date Format (422)

**Condition**: `start_date` or `end_date` query param is not valid ISO-8601
**Response**: `HTTPException(422, detail="Invalid date format")`
**Recovery**: Client sends ISO-8601 formatted dates

### Error Scenario 5: WebSocket Auth Failure (1008)

**Condition**: Missing or invalid JWT token in WebSocket query param
**Response**: WebSocket close with code 1008 (Policy Violation)
**Recovery**: Client reconnects with valid token

### Error Scenario 6: Kafka Unavailable During WebSocket Stream

**Condition**: Kafka broker unreachable during WebSocket streaming
**Response**: WebSocket close with code 1011 (Internal Error), log error
**Recovery**: Client reconnects; Kafka consumer auto-recovers on next connection

### Error Scenario 7: MLflow Model Unavailable (503)

**Condition**: TiterPredictor cannot load model from MLflow
**Response**: `HTTPException(503, detail="Prediction model temporarily unavailable")`
**Recovery**: Retry after MLflow service recovers

### Error Scenario 8: Database Unavailable (503)

**Condition**: TimescaleDB unreachable during any prediction or report operation
**Response**: `HTTPException(503, detail="Service temporarily unavailable. Please retry later.")`
**Recovery**: Retry after database recovers

### Error Scenario 9: Outlier Input Features (422)

**Condition**: Feature values fall outside expected ranges during impurity or downstream yield prediction
**Response**: `HTTPException(422, detail="Outlier input detected: ...")`
**Recovery**: Client verifies batch data quality before prediction

### Error Scenario 10: Data Integrity Verification Failure (422)

**Condition**: SHA-256 checksum mismatch detected during batch report generation
**Response**: `HTTPException(422, detail="Data integrity verification failed for batch X")`
**Recovery**: Investigate data corruption; re-ingest affected data

### Error Scenario 11: Report Not Found (404)

**Condition**: `report_id` does not exist in `reports` table
**Response**: `{"success": false, "error": "Report 'X' not found", "error_type": "ReportNotFoundError"}`
**Recovery**: Client retries with valid report_id

### Error Scenario 12: Invalid Signature State (422)

**Condition**: Analyst tries to sign a report that is not in `generated` status, or approver tries to sign a report not in `analyst_signed` status
**Response**: `HTTPException(422, detail="Analyst signature requires status='generated', got 'approved'")`
**Recovery**: Client checks report status before signing

### Error Scenario 13: Duplicate Signature (409)

**Condition**: User has already signed the same report
**Response**: `HTTPException(409, detail="User 'X' has already signed report 'Y'")`
**Recovery**: No action needed; signature already applied

### Error Scenario 14: Report File Not Found on Disk (404)

**Condition**: Report record exists in DB but PDF file is missing from filesystem
**Response**: `HTTPException(404, detail="Report file not found on disk")`
**Recovery**: Re-generate the report

## Testing Strategy

### Unit Testing Approach

Unit tests mock the database session and external services (MLflow, Kafka) to test endpoint logic in isolation.

**Key test cases:**
- `test_list_batches_returns_paginated_results` — mock DB returns N batches, verify envelope shape and pagination meta
- `test_list_batches_filters_by_facility` — verify WHERE clause includes facility filter
- `test_list_batches_invalid_date_returns_422` — non-ISO date string
- `test_get_batch_details_returns_parameter_summary` — mock batch + process data, verify aggregation
- `test_get_batch_details_not_found_returns_404` — mock DB returns None
- `test_predict_titer_success` — mock TiterPredictor, verify response shape and audit log creation
- `test_predict_titer_batch_not_in_progress_returns_422` — batch with status "released"
- `test_predict_titer_no_data_returns_422` — empty process data
- `test_predict_viability_success` — mock ViabilityTrajectoryModel, verify alert_triggered and forecast fields
- `test_predict_viability_insufficient_data_returns_422` — no VCD/glucose/lactate data
- `test_classify_impurity_success` — mock ImpurityClassifier, verify classification and confidence
- `test_classify_impurity_outlier_input_returns_422` — feature values outside expected ranges
- `test_predict_downstream_yield_success` — mock DownstreamYieldModel, verify yield_pct and risk_level
- `test_predict_downstream_yield_insufficient_data_returns_422` — empty features
- `test_get_psi_score_success` — mock ModelMonitor, verify psi_score and drift_detected
- `test_get_psi_score_unknown_model_returns_422` — unrecognized model name
- `test_generate_batch_report_success` — mock ReportOrchestrator, verify ReportRecord response
- `test_generate_batch_report_integrity_failure_returns_422` — checksum mismatch
- `test_generate_batch_report_batch_not_found_returns_404` — non-existent batch
- `test_generate_weekly_trend_success` — verify report_type is "weekly_trend"
- `test_generate_monthly_dashboard_success` — verify report_type is "monthly_dashboard"
- `test_apply_signature_analyst_success` — analyst signs generated report
- `test_apply_signature_approver_success` — approver signs analyst_signed report
- `test_apply_signature_wrong_state_returns_422` — approver tries to sign generated report
- `test_apply_signature_duplicate_returns_409` — same user signs twice
- `test_apply_signature_report_not_found_returns_404` — non-existent report
- `test_list_reports_with_filters` — filter by report_type, batch_id, status
- `test_get_report_detail_includes_signatures` — verify signatures array
- `test_download_report_returns_pdf` — verify Content-Type and binary response
- `test_download_report_file_missing_returns_404` — report exists but file deleted
- `test_compare_batch_auto_golden` — no reference_batches param, verify golden batch selection
- `test_compare_batch_explicit_references` — with reference_batches param
- `test_auth_rejected_no_token_401` — request without Authorization header
- `test_auth_rejected_wrong_role_403` — reader calling analyst endpoint

**Coverage target**: ≥80% on `src/api/` package

### Property-Based Testing Approach

**Property Test Library**: Hypothesis

**Properties to test:**
- For any valid combination of filter params, `list_batches` returns `len(data) <= limit`
- For any `page >= 1` and `limit in [1..500]`, pagination meta is consistent: `meta.page == page`, `meta.limit == limit`
- For any valid `prediction_day` in [1..14], predict-titer returns `0 <= predicted_titer_g_l <= 20`
- For any batch with `quality_status != "pending"`, predict-titer returns 422
- For any valid `current_day` in [1..14] and `forecast_hours` in [1..48], predict-viability returns a forecast array and boolean `alert_triggered`
- For any valid `prediction_day` in [1..14], classify-impurity returns `classification` in {"accept", "reject"} and `confidence` in [0, 1]
- For any valid `prediction_day` in [1..14], predict-downstream-yield returns `predicted_yield_pct` in [0, 100] and `risk_level` as a string
- For any report in `generated` status, an analyst signature advances it to `analyst_signed`; for any report in `analyst_signed` status, an approver signature advances it to `approved`
- For any report_type filter in {"batch", "weekly_trend", "monthly_dashboard"}, list_reports returns only reports of that type

### Integration Testing Approach

Integration tests use `httpx.AsyncClient` with the FastAPI `TestClient`, seeded test database, and real (dockerized) Kafka.

**Test database seeding:**
- 5 fixture batches with varying statuses (3 released, 1 rejected, 1 pending/in-progress)
- Process data for each batch (14 days, hourly, 3 parameters: pH, DO, temperature)

**Integration test cases:**
- Full request/response cycle for all endpoints with real DB
- All four prediction endpoints return valid responses with seeded data
- Model drift monitoring returns PSI scores for known models
- Batch report generation produces a valid ReportRecord with status "generated"
- Weekly trend and monthly dashboard reports generate successfully
- Electronic signature workflow: analyst sign → approver sign → report status is "approved"
- Report listing with filters returns correct subsets
- Report download returns valid PDF bytes
- WebSocket stream delivers messages at ~1 Hz from Kafka
- Auth middleware blocks unauthenticated requests on all endpoints except `/health`
- Response shapes match Pydantic schemas (validated via `ApiResponse.model_validate()`)
- Pagination works correctly across multiple pages

## Performance Considerations

- `list_batches`: Uses database-level pagination (OFFSET/LIMIT) to avoid loading all rows into memory. Index on `(facility, product, start_date)` recommended for filter performance.
- `get_batch_details`: Parameter aggregation uses SQL `GROUP BY` with aggregate functions (min, max, avg, stddev, count) — computed in the database, not in Python.
- `predict_batch_titer`: TiterPredictor model is loaded once (singleton pattern in existing code) and reused across requests. Feature engineering is the main latency contributor.
- `predict_viability`: ViabilityTrajectoryModel (LSTM) runs inference on CPU; forecast computation is the main latency contributor. Model loaded once at startup.
- `classify_impurity` / `predict_downstream_yield`: Feature engineering via `FeatureEngineer` is the bottleneck; model inference (Random Forest / GBM) is fast. Both use the singleton model pattern.
- `generate_batch_report`: PDF generation with SPC charts is CPU-intensive (ReportLab + Plotly). Expected latency: 5–30 seconds depending on data volume. Consider running as a background task for large batches.
- `list_reports`: Uses database-level pagination. Index on `(report_type, status, batch_id)` recommended.
- `apply_signature`: Lightweight DB operation; latency dominated by audit logging.
- `download_report`: Streams file from disk via `FileResponse`; no significant memory overhead.
- WebSocket streaming: Kafka consumer runs in a thread via `asyncio.to_thread()` to avoid blocking the event loop. One consumer per WebSocket connection; consider connection pooling if many concurrent streams are expected.
- All endpoints use async SQLAlchemy sessions — no thread pool exhaustion under concurrent load.
- Rate limiting on all prediction endpoints (100 req/min per user) via existing `PredictionRateLimitMiddleware`.

## Security Considerations

- All endpoints except `/health` require JWT authentication via `get_current_user` dependency.
- Role-based access: `reader` for GET endpoints, `analyst` for POST prediction and report generation, `approver` for report signing.
- WebSocket auth uses query parameter token (since WebSocket doesn't support Authorization header in browser). Token is validated on connection open; invalid tokens result in immediate close (1008).
- Audit logging for all prediction and reporting operations (21 CFR Part 11 compliance). Audit entries are immutable (append-only).
- Electronic signatures record user_id, full_name, role, meaning, IP address, and timestamp per 21 CFR Part 11.
- Data integrity verification (SHA-256 checksums) before report generation prevents reports from being generated on corrupted data.
- Rate limiting on prediction endpoints (100 req/min per user) via existing `PredictionRateLimitMiddleware`.
- Input validation via Pydantic schemas prevents injection and malformed data.
- Security logging on all prediction endpoints records user, IP, endpoint, and features for forensic analysis.

## Dependencies

- **Existing (no new dependencies)**:
  - `fastapi`, `uvicorn` — web framework
  - `sqlalchemy[asyncio]`, `asyncpg` — async database access
  - `pydantic`, `pydantic-settings` — validation and config
  - `python-jose`, `passlib` — JWT auth
  - `kafka-python` — Kafka consumer for WebSocket streaming
  - `pandas`, `numpy` — feature engineering for predictions
  - `torch` — ViabilityTrajectoryModel (LSTM) inference
  - `scikit-learn`, `xgboost` — TiterPredictor, ImpurityClassifier, DownstreamYieldModel inference
  - `mlflow` — model loading for all predictive models + model monitoring
  - `reportlab`, `plotly` — PDF report generation with charts
  - `httpx` — async test client
  - `pytest`, `pytest-asyncio`, `pytest-cov`, `pytest-mock` — testing
  - `hypothesis` — property-based testing


## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system — essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: Filter correctness

*For any* set of batches in the database and *for any* combination of filter parameters (facility, product, quality_status, start_date, end_date), every batch returned by the list endpoint must match all specified filter values, and every batch in the database that matches all filters must appear in the result set (across all pages).

**Validates: Requirements 1.2, 1.3**

### Property 2: Pagination correctness

*For any* valid `page >= 1` and `limit` in [1, 500], the list batches endpoint must return at most `limit` results, the PaginationMeta `page` field must equal the requested page, the `limit` field must equal the requested limit, the `total` field must equal the count of all matching rows, and results must be ordered by `start_date` descending.

**Validates: Requirements 1.4, 1.5**

### Property 3: Invalid date rejection

*For any* string that is not a valid ISO-8601 datetime, passing it as `start_date` or `end_date` to the list batches endpoint must return a 422 response.

**Validates: Requirement 1.6**

### Property 4: Batch detail parameter statistics completeness

*For any* existing batch with process data, the batch detail response must include a `parameter_summary` dictionary where each key is a parameter name and each value contains `min`, `max`, `mean`, `std`, `count`, and `unit` fields, and the statistical values must be consistent with the underlying process data rows.

**Validates: Requirements 2.1, 2.2**

### Property 5: Non-existent batch returns 404

*For any* `batch_id` that does not exist in the database, GET `/batches/{batch_id}`, POST `/batches/{batch_id}/predict-titer`, POST `/batches/{batch_id}/predict-viability`, POST `/batches/{batch_id}/classify-impurity`, POST `/batches/{batch_id}/predict-downstream-yield`, GET `/batches/{batch_id}/comparison`, and POST `/reports/batch/{batch_id}` must all return a 404 Envelope_Response with the appropriate error type.

**Validates: Requirements 2.3, 3.2, 4.5, 10.2, 11.2, 12.2, 14.3**

### Property 6: Non-in-progress batch prediction rejection

*For any* batch whose `quality_status` is not `"pending"` or whose `end_date` is not null, calling predict-titer must return a 422 response indicating the batch is not in-progress.

**Validates: Requirement 3.3**

### Property 7: Prediction day range validation

*For any* integer outside the range [1, 14], submitting it as `prediction_day` to predict-titer, classify-impurity, or predict-downstream-yield, or as `current_day` to predict-viability, must return a 422 validation error.

**Validates: Requirements 3.6, 10.6, 11.6, 12.6**

### Property 8: Audit log creation on prediction

*For any* successful prediction (titer, viability, impurity, downstream yield), an audit log entry must be created containing the model name, model version, batch_id, prediction parameters, the user ID, and the client IP address.

**Validates: Requirements 3.5, 8.1, 10.5, 11.5, 12.5**

### Property 9: Comparison with explicit references

*For any* set of valid reference batch IDs passed to the comparison endpoint, the returned `reference_batches` list must contain exactly the specified IDs.

**Validates: Requirement 4.2**

### Property 10: Comparison response completeness

*For any* successful batch comparison, the response must include `aligned_timeseries`, `deviation_scores`, `reference_batches`, and `alignment_method` fields.

**Validates: Requirements 4.1, 4.4**

### Property 11: WebSocket message filtering by bioreactor ID

*For any* Kafka sensor message, the WebSocket stream for a given `bioreactor_id` must forward the message if and only if the message's `bioreactor_id` field matches the requested bioreactor.

**Validates: Requirement 5.2**

### Property 12: WebSocket invalid token rejection

*For any* missing or invalid JWT token provided in the WebSocket `token` query parameter, the WebSocket handler must close the connection with close code 1008 (Policy Violation).

**Validates: Requirement 5.5**

### Property 13: Authentication enforcement

*For any* API endpoint except `/health`, a request without a valid JWT token must receive a 401 response.

**Validates: Requirements 6.1, 6.2**

### Property 14: Role-based access control

*For any* authenticated user with only the `reader` role, GET endpoints must be accessible (2xx response), and all POST prediction, report generation, and signature endpoints must return a 403 response. *For any* authenticated user with the `analyst` role, both GET and POST prediction/report endpoints must be accessible. *For any* authenticated user with the `approver` role, signature endpoints must be accessible for approver-level signing.

**Validates: Requirements 6.3, 6.4, 6.5**

### Property 15: Envelope response format consistency

*For any* request to any API endpoint, successful responses must have `{"success": true, "data": ...}` format, and error responses must have `{"success": false, "error": ..., "error_type": ...}` format.

**Validates: Requirements 7.1, 7.2**

### Property 16: Viability forecast response completeness

*For any* successful viability prediction, the response must include `alert_triggered` (boolean), `alert_time` (ISO-8601 string or null), `forecast_horizon_hours` (integer), and `forecast` (array of predicted values), along with `model_name` and `model_version`.

**Validates: Requirements 10.1, 10.4**

### Property 17: Impurity classification response completeness

*For any* successful impurity classification, the response must include `classification` with value in {"accept", "reject"}, `confidence` as a float in [0, 1], and `impurity_predictions` as a per-impurity-type breakdown dict.

**Validates: Requirements 11.1, 11.4**

### Property 18: Downstream yield response completeness

*For any* successful downstream yield prediction, the response must include `predicted_yield_pct` as a float, `confidence_interval_90` with `lower` < `upper` (when present), and `risk_level` as a string.

**Validates: Requirements 12.1, 12.4**

### Property 19: PSI drift detection threshold

*For any* PSI score returned by the model monitoring endpoint, `drift_detected` must be `true` if and only if `psi_score >= 0.2`.

**Validates: Requirement 13.2**

### Property 20: Report generation audit trail

*For any* successful batch report generation, at least two audit log entries must be created: one for `report_generation_started` and one for `report_generated`. On failure, a `report_generation_failed` entry must be created and the ReportRecord status must be `"failed"`.

**Validates: Requirements 14.6, 14.2**

### Property 21: Data integrity gate for reports

*For any* batch report generation request, if any process data row has a SHA-256 checksum mismatch, the report must not be generated and a 422 response with `DataIntegrityError` must be returned.

**Validates: Requirement 14.2**

### Property 22: Signature state machine correctness

*For any* report, the signature workflow must enforce the state machine: `generated` → (analyst signs) → `analyst_signed` → (approver signs) → `approved`. An analyst cannot sign a report not in `generated` status. An approver cannot sign a report not in `analyst_signed` status. No user can sign the same report twice.

**Validates: Requirements 17.2, 17.3, 17.4**

### Property 23: Signature record completeness

*For any* successfully applied electronic signature, the record must contain `user_id`, `full_name`, `role` (analyst or approver), `meaning` (non-empty string), `ip_address`, and `signed_at` (UTC timestamp).

**Validates: Requirement 17.6**

### Property 24: Report listing filter correctness

*For any* combination of filter parameters (report_type, batch_id, status), every report returned by the list endpoint must match all specified filter values.

**Validates: Requirement 18.1**

### Property 25: Report download content type

*For any* successful report download, the response must have `Content-Type: application/pdf` and contain valid PDF bytes. *For any* report whose file is missing from disk, the download endpoint must return 404.

**Validates: Requirements 19.1, 19.3**
