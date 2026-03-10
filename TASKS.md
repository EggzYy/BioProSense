# BioproSense — Module 1: Bioprocess Data Analytics Engine
## Task Tracking

> **Development Plan:** see `PLAN.md`
> **Spec sources:** `BioproSenseFrameworkSpecs.md` · `BioproSenseCodeSpecs.md`
> **Last updated:** 2026-02-25

---

## Legend

| Symbol | Status |
|--------|--------|
| `[ ]` | Pending |
| `[~]` | In Progress |
| `[x]` | Done |
| `[!]` | Blocked (see note) |

**Priority:** P0 = must-have blocker · P1 = required for release · P2 = nice-to-have

---

## Progress Summary

| Group | Total | Done | In Progress | Pending |
|-------|-------|------|-------------|---------|
| M1.0 Foundation | 8 | 8 | 0 | 0 |
| M1.1 Data Ingestion | 6 | 6 | 0 | 0 |
| M1.2 Batch Analytics | 8 | 0 | 0 | 8 |
| M1.3 Predictive Models | 10 | 0 | 0 | 10 |
| M1.4 Automated Reporting | 8 | 0 | 0 | 8 |
| M1.5 API Endpoints | 20 | 0 | 0 | 20 |
| **Total** | **60** | **14** | **0** | **46** |

> Update this table as tasks are completed.

---

## M1.0: Project Foundation

**Priority:** P0 | **Estimated:** 32 hours | **Blocks:** M1.1, M1.2, M1.3, M1.4, M1.5

### Infrastructure

- [x] **M1.0.1** Initialize project with Poetry (`pyproject.toml` + `poetry.lock`)
  - All deps locked: FastAPI, SQLAlchemy, asyncua, kafka-python, torch, xgboost, scikit-learn, mlflow, pandas, pydantic, alembic, pytest, ruff, mypy
  - `src/` layout created (`modules/bioprocess/`, `api/v1/`, `core/`, `schemas/`)

- [x] **M1.0.2** Docker Compose with full dev stack
  - Services: PostgreSQL 15 + TimescaleDB 2.13, Redis 7.2, Kafka + Zookeeper, MLflow tracking server
  - Health checks on all services
  - File: `docker/docker-compose.yml`

- [x] **M1.0.3** TimescaleDB schema + Alembic migrations
  - Tables: `batches`, `process_data` (hypertable), `audit_log`
  - Indexes: `idx_pd_batch`, `idx_pd_param` (see `PLAN.md §5`)
  - Initial migration: `migrations/versions/0001_initial_schema.py`

- [x] **M1.0.4** GitHub Actions CI pipeline
  - Triggers: push to `main` + PRs
  - Steps: ruff lint → mypy → pytest with 80% coverage gate
  - File: `.github/workflows/ci.yml`

### Application Bootstrap

- [x] **M1.0.5** FastAPI app skeleton
  - `src/main.py` with lifespan, CORS, exception handlers
  - `GET /health` endpoint returning `{ "status": "ok" }`
  - API router registered under `/api/v1/`

- [x] **M1.0.6** Database connection layer
  - Async SQLAlchemy engine pointing to TimescaleDB
  - Session factory + dependency injection
  - File: `src/core/database.py`

- [x] **M1.0.7** MLflow tracking server configuration
  - Artifact store connected to local or S3 backend
  - Default experiment created: `bioprocess-module-1`
  - File: `src/core/mlflow_config.py`

- [x] **M1.0.8** Core Pydantic settings
  - All config via env vars (no hardcoded values)
  - Validates required env vars at startup (fail fast)
  - File: `src/core/config.py`

---

## M1.1: Data Ingestion Layer

**Priority:** P0 | **Estimated:** 80 hours | **Depends on:** M1.0 | **Blocks:** M1.2

### Implementation

- [x] **M1.1.1** OPC-UA client for DCS/SCADA integration
  - Library: `asyncua`
  - Connects to DeltaV / Emerson endpoints
  - Subscribes to nodes: pH, DO, temperature, glucose, lactate, VCD, titer
  - Auto-reconnect with exponential backoff on disconnect
  - File: `src/modules/bioprocess/ingestion/opcua_client.py`
  - **Acceptance:** Reads at 1 Hz; reconnects within 30s on disconnect

- [x] **M1.1.2** Kafka producer for sensor streams
  - Topic: `bioprocess.sensor-data`
  - Publishes `SensorReading` JSON messages with batch_id, timestamp, parameter, value, unit
  - File: `src/modules/bioprocess/ingestion/kafka_producer.py`
  - **Acceptance:** End-to-end latency OPC-UA → Kafka < 2s

- [x] **M1.1.3** Kafka consumer + TimescaleDB writer
  - Consumes from `bioprocess.sensor-data`
  - Validates each message against `SensorReading` Pydantic schema
  - Writes to `process_data` with SHA-256 checksum
  - Dead-letter queue (DLQ): malformed messages → `bioprocess.sensor-data.dlq` topic
  - File: `src/modules/bioprocess/ingestion/kafka_consumer.py`
  - **Acceptance:** Zero data loss on consumer crash + restart; DLQ captures invalid msgs

- [x] **M1.1.4** Pydantic validation schemas
  - `SensorReading`: timestamp, batch_id, parameter_name, value, unit, data_source
  - `BatchRecord`: all batch fields, quality_status enum
  - Range validators per parameter (pH: 6.5–7.5, DO: 20–80%, temp: 35–38°C, etc.)
  - `LIMSResult`: sample_id, batch_id, result_type, parameter mapping
  - File: `src/schemas/bioprocess.py`

- [x] **M1.1.5** LIMS integration for analytical data
  - REST API client for LabWare / Thermo Fisher
  - Hourly sync of HPLC, mass spec, flow cytometry results
  - Maps LIMS result codes to `parameter_name` vocabulary
  - File: `src/modules/bioprocess/ingestion/lims_client.py`

- [x] **M1.1.6** Unit tests for ingestion components
  - Mock OPC-UA server (use `asyncua` simulator or fixture)
  - Mock Kafka with `pytest-kafka` or in-memory substitute
  - Test: valid message → TimescaleDB write; invalid message → DLQ
  - Coverage: ≥ 80% on `ingestion/` package

---

## M1.2: Batch Analytics Engine

**Priority:** P0 | **Estimated:** 120 hours | **Depends on:** M1.1 | **Blocks:** M1.3, M1.4

### BatchAnalyzer Class

- [x] **M1.2.1** `BatchAnalyzer.compare_batches(batch_ids, metrics, reference_batch)`
  - Queries `process_data` for specified batches + metrics
  - Aligns time-series (DTW or linear interpolation)
  - Returns stacked DataFrame with one column per batch per metric
  - File: `src/modules/bioprocess/analytics/batch_analyzer.py`
  - **Acceptance:** Handles missing time points; works for 2–20 batches

- [x] **M1.2.2** `BatchAnalyzer.identify_golden_batch(candidate_batches, quality_criteria)`
  - Scores each candidate by weighted combination of: final titer, viability, impurity levels, process stability
  - Returns batch_id with highest score
  - **Acceptance:** Deterministic; scores documented in audit log

- [x] **M1.2.3** `BatchAnalyzer.multivariate_analysis(batch_id, variables)`
  - PCA: explained variance, scores, loadings (scikit-learn `PCA`)
  - PLS: latent variable model (scikit-learn `PLSRegression`)
  - Returns `Dict` with PCA scores, loadings, explained_variance; PLS coefficients
  - **Acceptance:** Reproducible with fixed random state; results JSON-serializable

- [x] **M1.2.4** `BatchAnalyzer.calculate_deviation_score(batch_id, reference)`
  - Euclidean distance in multivariate process space vs. reference
  - Normalized 0–100 scale
  - Returns float + breakdown by parameter
  - **Acceptance:** Score < 10 for batches within ±2σ of reference

- [x] **M1.2.5** `BatchAnalyzer.multivariate_batch_evolution(batch_id)`
  - Tracks PCA scores over time through the batch lifecycle
  - Detects trajectory deviations from golden batch evolution
  - Returns `MVAResults` dataclass

### Supporting Utilities

- [x] **M1.2.6** SPC chart generator (Western Electric rules)
  - Computes control limits (UCL, LCL) for each parameter
  - Applies all 8 Western Electric violation rules
  - Returns Plotly figure + list of violations with timestamps
  - File: `src/modules/bioprocess/analytics/spc.py`
  - **Acceptance:** All 8 rules implemented; violations flagged correctly on test data

- [x] **M1.2.7** Time-series alignment and normalization utilities
  - DTW alignment for variable-length batch comparisons
  - Min-max and z-score normalization helpers
  - File: `src/modules/bioprocess/analytics/timeseries_utils.py`

- [x] **M1.2.8** Correlation matrix and root cause analysis helpers
  - Pearson + Spearman correlation between parameters
  - Highlights parameters with |r| > 0.7 relative to quality outcomes
  - File: `src/modules/bioprocess/analytics/correlation.py`

### Tests

- [x] **M1.2.9** Unit tests for analytics engine
  - Synthetic batch data fixtures in `tests/conftest.py`
  - Test: `compare_batches` alignment correctness
  - Test: `identify_golden_batch` ranking order
  - Test: SPC rules detect known violations in test dataset
  - Coverage: ≥ 80% on `analytics/` package

---

## M1.3: Predictive Models

**Priority:** P1 | **Estimated:** 160 hours | **Depends on:** M1.1, M1.2 | **Blocks:** M1.5 (predict endpoint)

### Feature Engineering

- [x] **M1.3.1** Feature engineering pipeline
  - Transforms `process_data` rows → tabular ML features per batch
  - Features: rolling means, slopes, area-under-curve, variability metrics per parameter per day
  - Stateless transformer class (no mutation); outputs new DataFrame
  - File: `src/modules/bioprocess/models/feature_engineering.py`
  - **Acceptance:** Handles missing time points; output schema documented

### Models

- [x] **M1.3.2** TiterPredictor — XGBoost
  - Input: Days 0–N process features (N configurable, typically 7)
  - Output: predicted final titer (g/L) + 90% prediction interval
  - Training script: `src/modules/bioprocess/models/train_titer.py`
  - MLflow experiment: `bioprocess/titer-predictor`
  - **Acceptance:** R² > 0.85 on held-out validation set using Day 0–7 features

- [x] **M1.3.3** TiterPredictor — MLflow logging
  - Log params, metrics (R², RMSE, MAE), model artifact
  - Register model as `TiterPredictor` in MLflow Model Registry
  - SHAP explainability values computed and logged as artifact

- [x] **M1.3.4** ImpurityClassifier — Random Forest
  - Classifies each batch as: accept / reject based on HCP, aggregates, variant levels
  - Separate binary classifiers per impurity type if needed
  - MLflow experiment: `bioprocess/impurity-classifier`
  - **Acceptance:** Accuracy > 90% on held-out test set

- [x] **M1.3.5** ViabilityTrajectoryModel — LSTM (PyTorch)
  - Input: time-series of VCD, glucose, lactate up to current day
  - Output: predicted viability trajectory for next 24–48 hours
  - Alert trigger: predicted viability < 80% at any point in forecast window
  - MLflow experiment: `bioprocess/viability-trajectory`
  - **Acceptance:** Generates alert ≥ 24h before viability drop in backtesting

- [x] **M1.3.6** DownstreamYieldModel — Gradient Boosting
  - Predicts chromatography step yield from upstream process features
  - Enables early identification of batches likely to fail downstream
  - MLflow experiment: `bioprocess/downstream-yield`

### Optimization & Serving

- [x] **M1.3.7** Optuna hyperparameter tuning
  - Tuning scripts for all 4 models
  - Best params logged to MLflow; stored in `src/modules/bioprocess/models/configs/`

- [x] **M1.3.8** Model serving via FastAPI + MLflow
  - Load production models from MLflow Registry at app startup
  - Prediction endpoints call loaded models synchronously
  - Handle model loading failure gracefully (health check degraded)

- [x] **M1.3.9** Model monitoring and drift detection
  - Track prediction distribution vs. training distribution (PSI metric)
  - Trigger retraining job via Celery when PSI > 0.2
  - Log monitoring metrics to MLflow and Prometheus

### Tests

- [x] **M1.3.10** Model tests
  - Unit: feature engineering output shape and dtype correctness
  - Integration: train on synthetic data → assert accuracy thresholds met
  - Integration: model loaded from MLflow → prediction returns correct schema

---

## M1.4: Automated Reporting

**Priority:** P1 | **Estimated:** 60 hours | **Depends on:** M1.2

### PDF Reports

- [x] **M1.4.1** PDF batch report template
  - Library: ReportLab (primary) or WeasyPrint
  - Sections: batch summary, process parameter trends, SPC violations, quality outcomes, analytical results
  - Company branding placeholder (header/footer)
  - File: `src/modules/bioprocess/reporting/report_generator.py`

- [x] **M1.4.2** Automated batch report generation
  - Triggered on batch status change to `completed` (event via Kafka or DB trigger)
  - Report stored in filesystem or S3 with path recorded in `batches` table
  - **Acceptance:** Report generated < 10 minutes after batch completion event

- [x] **M1.4.3** Electronic signature support (21 CFR Part 11)
  - Sign-off workflow: analyst review → supervisor approval
  - Records: user_id, timestamp, IP address, meaning of signature
  - Stored in `audit_log` table; PDF watermarked with "SIGNED" on approval
  - File: `src/modules/bioprocess/reporting/signatures.py`

- [x] **M1.4.4** Audit trail and data integrity
  - Every report generation event logged to `audit_log`
  - Raw data SHA-256 checksums verified before report generation
  - Any checksum mismatch raises `DataIntegrityError` and blocks report generation
  - File: `src/core/audit.py`

- [x] **M1.4.5** Weekly trend summary report
  - Aggregates: batch count, mean titer, viability trends, SPC violations per week
  - Auto-generated every Monday 06:00 UTC via Celery Beat
  - PDF + JSON outputs

- [x] **M1.4.6** Monthly manufacturing performance dashboard
  - KPIs: OEE proxy, right-first-time rate, average titer vs. target
  - Plotly charts embedded in PDF

- [x] **M1.4.7** LIMS REST API integration
  - Pull analytical results (HPLC, flow cytometry) for batch from LabWare / Thermo
  - Map to standardized parameter vocabulary
  - Retry 3× on HTTP 5xx before failing gracefully
  - File: `src/modules/bioprocess/ingestion/lims_client.py` (shared with M1.1.5)

- [x] **M1.4.8** Tests for reporting
  - Unit: PDF generation produces valid PDF bytes
  - Unit: signature workflow records correct user + timestamp
  - Unit: checksum mismatch raises correct error
  - Integration: full batch report end-to-end with test DB data

---

## M1.5: API Endpoints & Integration

**Priority:** P0 | **Estimated:** 40 hours | **Depends on:** M1.2, M1.3, M1.4, M1.4

### REST Endpoints — Batch CRUD (M1.2)

- [ ] **M1.5.1** `GET /api/v1/bioprocess/batches`
  - Query params: `facility`, `product`, `start_date`, `end_date`, `status`
  - Pagination: `page`, `limit` (default 100, max 500)
  - Returns list of batch summaries with envelope `{ success, data, meta }`
  - File: `src/api/v1/bioprocess.py`

- [ ] **M1.5.2** `GET /api/v1/bioprocess/batches/{batch_id}`
  - Returns full batch detail including process parameter summary
  - 404 if batch not found (structured error response)

- [ ] **M1.5.4** `GET /api/v1/bioprocess/batches/{batch_id}/comparison`
  - Query params: `reference_batches` (optional list of batch_ids)
  - If no references provided, auto-selects golden batch
  - Calls `BatchAnalyzer.compare_batches()` + `calculate_deviation_score()`
  - Returns aligned time-series data + deviation scores

### REST Endpoints — Predictive Models (M1.3)

- [ ] **M1.5.3** `POST /api/v1/bioprocess/batches/{batch_id}/predict-titer`
  - Body: `{ "prediction_day": int }` (1–14)
  - Calls `TiterPredictor` loaded from MLflow
  - Returns: `{ "predicted_titer_g_l": float, "confidence_interval_90": [lo, hi], "model_version": str }`
  - Returns 422 if batch not in-progress
  - Audit log entry created for every prediction call

- [ ] **M1.5.9** `POST /api/v1/bioprocess/batches/{batch_id}/predict-viability`
  - Body: `{ "batch_id": str, "current_day": int, "forecast_hours": int }`
  - Calls `ViabilityTrajectoryModel` (LSTM)
  - Returns: forecast trajectory, alert_triggered, alert_time, model_version
  - Audit log entry created

- [ ] **M1.5.10** `POST /api/v1/bioprocess/batches/{batch_id}/classify-impurity`
  - Body: `{ "batch_id": str, "prediction_day": int }`
  - Calls `FeatureEngineer` → `ImpurityClassifier` (Random Forest)
  - Returns: classification (accept/reject), confidence, impurity_predictions
  - Audit log entry created

- [ ] **M1.5.11** `POST /api/v1/bioprocess/batches/{batch_id}/predict-downstream-yield`
  - Body: `{ "batch_id": str, "prediction_day": int }`
  - Calls `FeatureEngineer` → `DownstreamYieldModel` (GBM)
  - Returns: predicted_yield_pct, confidence_interval_90, risk_level
  - Audit log entry created

- [ ] **M1.5.12** `GET /api/v1/bioprocess/monitor/psi/{model_name}`
  - Query params: `window_days` (default 30)
  - Calls `ModelMonitor.calculate_psi()`
  - Returns: psi_score, drift_detected, window_days, timestamp

### REST Endpoints — Reporting (M1.4)

- [ ] **M1.5.13** `POST /api/v1/bioprocess/reports/batch/{batch_id}`
  - Calls `ReportOrchestrator.generate_batch_report()`
  - Verifies data integrity (SHA-256 checksums) before generation
  - Returns: ReportRecord metadata (id, report_type, status, file_path, file_checksum)
  - Audit log entries for start and completion

- [ ] **M1.5.14** `POST /api/v1/bioprocess/reports/weekly-trend`
  - Body: `{ "week_start": str | null }` (ISO-8601, defaults to previous Monday)
  - Calls `ReportOrchestrator.generate_weekly_trend()`
  - Returns: ReportRecord metadata

- [ ] **M1.5.15** `POST /api/v1/bioprocess/reports/monthly-dashboard`
  - Body: `{ "year": int, "month": int }`
  - Calls `ReportOrchestrator.generate_monthly_dashboard()`
  - Returns: ReportRecord metadata

- [ ] **M1.5.16** `POST /api/v1/bioprocess/reports/{report_id}/sign`
  - Body: `{ "meaning": str }`
  - Calls `SignatureService.apply_signature()`
  - Enforces two-step workflow: analyst → approver
  - Returns: ElectronicSignature record

- [ ] **M1.5.17** `GET /api/v1/bioprocess/reports`
  - Query params: `report_type`, `batch_id`, `status`, `page`, `limit`
  - Returns: paginated list of ReportRecord summaries

- [ ] **M1.5.18** `GET /api/v1/bioprocess/reports/{report_id}`
  - Returns: full ReportRecord including electronic signatures
  - 404 if report not found

- [ ] **M1.5.19** `GET /api/v1/bioprocess/reports/{report_id}/signatures`
  - Returns: list of electronic signatures ordered by signed_at

- [ ] **M1.5.20** `GET /api/v1/bioprocess/reports/{report_id}/download`
  - Returns: PDF file as binary response (Content-Type: application/pdf)
  - 404 if report or file not found

### WebSocket

- [ ] **M1.5.5** `WebSocket /api/v1/bioprocess/realtime/{bioreactor_id}/stream`
  - Opens Kafka consumer for bioreactor's sensor topic
  - Streams `SensorReading` JSON messages in real-time
  - Sends heartbeat ping every 30s
  - Closes cleanly on client disconnect

### Security & Docs

- [ ] **M1.5.6** OAuth2/JWT authentication middleware
  - Auth required on all endpoints except `/health`
  - Roles: `reader` (GET only), `analyst` (GET + POST predictions + report generation), `approver` (report signing)
  - File: `src/core/auth.py`

- [ ] **M1.5.7** OpenAPI/Swagger documentation
  - All endpoints documented with request/response schemas
  - Available at `/docs` (Swagger UI) and `/redoc`
  - Include example payloads

### Tests

- [ ] **M1.5.8** Integration tests for all endpoints
  - Use `httpx.AsyncClient` with FastAPI `TestClient`
  - Test DB seeded with fixture batches in `tests/conftest.py`
  - Test: auth rejected on missing/invalid JWT
  - Test: all 200/404/422/409 response shapes match schema
  - Test: all four prediction endpoints return valid responses
  - Test: report generation, signature workflow, listing, download
  - Test: WebSocket stream delivers messages at 1 Hz
  - Coverage: ≥ 80% on `api/` package

---

## M1.6: Backlog / Future

> Items identified from specs but deferred beyond Module 1 initial release.

- [ ] **BL.01** Alert system: SMS/email notifications on SPC violation or viability warning
- [ ] **BL.02** Blockchain audit trail option for critical batch records (SHA-256 anchoring)
- [ ] **BL.03** IQ/OQ/PQ validation documentation package for GMP system qualification
- [ ] **BL.04** Kafka consumer group scaling (multiple consumer instances)
- [ ] **BL.05** React frontend dashboard for real-time monitoring
- [ ] **BL.06** Syncade REST API integration for manufacturing execution data
- [ ] **BL.07** Mobile-responsive dashboard (future platform goal)
- [ ] **BL.08** Model retraining pipeline with Celery + Airflow (or similar) orchestration
- [ ] **BL.09** Qdrant vector search integration for batch similarity lookup

---

## Notes

- Task IDs (M1.x.y) match the spec's `implementation_tasks` YAML structure for traceability.
- Update **Progress Summary** table at the top whenever tasks are completed.
- When blocking issues arise, create a note under the blocked task with `[!]` status and explain the blocker.
- All code must follow TDD: write test → fail → implement → pass → refactor (see `CLAUDE.md`).
