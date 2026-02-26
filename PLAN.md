# BioproSense — Module 1: Bioprocess Data Analytics Engine
## Development Plan

> **Source specs:** `BioproSenseFrameworkSpecs.md` (architecture/strategy) · `BioproSenseCodeSpecs.md` (implementation)
> **Task tracking:** see `TASKS.md`

---

## 1. Overview

Module 1 provides real-time manufacturing process monitoring, batch analytics, quality prediction, and automated GMP-compliant reporting for biopharmaceutical production. It is the platform's data foundation — all other modules depend on the batch and process data it manages.

**Scope:**
- Real-time data ingestion from DCS/SCADA systems via OPC-UA protocol
- Batch comparison, golden batch identification, and multivariate analysis
- Predictive models for titer, cell viability, and impurities
- Statistical process control (SPC) charts
- Automated batch report generation (21 CFR Part 11 compliant)
- FastAPI REST + WebSocket API layer

**Out of scope for Module 1:** Market intelligence, regulatory monitoring, ERP integration (Modules 2–9).

---

## 2. Architecture

### 2.1 Data Flow

```
┌────────────────────────────────────────────────────────────────┐
│  Data Sources                                                  │
│  ├── Bioreactor sensors (OPC-UA, 1–60s interval)              │
│  ├── Analytical instruments (HPLC, flow cytometry via LIMS)   │
│  ├── Manufacturing execution (Syncade REST API, real-time)    │
│  └── Quality lab (SQL mirror, hourly sync)                    │
└──────────────────────┬─────────────────────────────────────────┘
                       ↓
┌──────────────────────────────────────────┐
│  Ingestion Layer                         │
│  ├── OPC-UA Client (asyncua)             │
│  ├── Kafka Producer (kafka-python)       │
│  └── Pydantic validation schemas         │
└──────────────────────┬───────────────────┘
                       ↓
┌──────────────────────────────────────────┐
│  Storage Layer                           │
│  ├── TimescaleDB: batches table          │
│  └── TimescaleDB: process_data           │
│      (hypertable, partitioned by time)   │
└──────────────────────┬───────────────────┘
                       ↓
┌──────────────────────────────────────────┐
│  Analytics Engine                        │
│  ├── BatchAnalyzer (comparison, golden   │
│  │   batch, PCA/PLS, SPC)               │
│  └── Feature engineering pipeline        │
└──────────────────────┬───────────────────┘
                       ↓
┌──────────────────────────────────────────┐
│  Predictive Models (MLflow-managed)      │
│  ├── TiterPredictor (XGBoost)            │
│  ├── ViabilityTrajectoryModel (LSTM)     │
│  ├── ImpurityClassifier (Random Forest)  │
│  └── DownstreamYieldModel (GBM)         │
└──────────────────────┬───────────────────┘
                       ↓
┌──────────────────────────────────────────┐
│  API Layer (FastAPI)                     │
│  ├── REST endpoints (/api/v1/bioprocess) │
│  └── WebSocket stream (real-time data)  │
└──────────────────────┬───────────────────┘
                       ↓
┌──────────────────────────────────────────┐
│  Outputs                                 │
│  ├── Real-time dashboards                │
│  ├── PDF batch reports (21 CFR P11)      │
│  └── Alert notifications (SMS/email)     │
└──────────────────────────────────────────┘
```

### 2.2 Key Source Files

| Component | File Path |
|-----------|-----------|
| FastAPI app | `src/main.py` |
| Bioprocess router | `src/api/v1/bioprocess.py` |
| BatchAnalyzer | `src/modules/bioprocess/analytics/batch_analyzer.py` |
| OPC-UA client | `src/modules/bioprocess/ingestion/opcua_client.py` |
| Kafka producer | `src/modules/bioprocess/ingestion/kafka_producer.py` |
| Kafka consumer | `src/modules/bioprocess/ingestion/kafka_consumer.py` |
| TiterPredictor | `src/modules/bioprocess/models/titer_predictor.py` |
| ViabilityLSTM | `src/modules/bioprocess/models/viability_lstm.py` |
| ImpurityClassifier | `src/modules/bioprocess/models/impurity_classifier.py` |
| Report generator | `src/modules/bioprocess/reporting/report_generator.py` |
| Audit trail | `src/core/audit.py` |
| DB config | `src/core/database.py` |
| Pydantic schemas | `src/schemas/bioprocess.py` |

---

## 3. Technology Stack (Module 1)

| Layer | Technology | Version |
|-------|-----------|---------|
| Language | Python | 3.11+ |
| Dependency management | Poetry | latest |
| API framework | FastAPI | 0.104+ |
| ASGI server | Uvicorn | latest |
| Time-series DB | PostgreSQL + TimescaleDB | PG 15+, TSDB 2.13+ |
| Cache | Redis | 7.2+ |
| Streaming | Apache Kafka | latest |
| OPC-UA client | asyncua | latest |
| ORM / migrations | SQLAlchemy + Alembic | latest |
| Data manipulation | Pandas, Polars | 2.1+, 0.19+ |
| ML (tabular) | XGBoost, scikit-learn | 2.0+, 1.3+ |
| ML (sequential) | PyTorch | 2.1+ |
| Model tracking | MLflow | 2.9+ |
| Hyperparameter opt | Optuna | 3.4+ |
| Validation | Pydantic | v2 |
| Visualization | Plotly, Dash | 5.18+, 2.14+ |
| PDF generation | ReportLab or WeasyPrint | latest |
| Testing | pytest, pytest-cov | 7.4+, 4.1+ |
| Containerization | Docker + Docker Compose | 24.0+ |
| CI/CD | GitHub Actions | — |

---

## 4. Development Phases

### Phase 0: Project Foundation
**Goal:** Working infrastructure before any module code.

| Task | Deliverable |
|------|------------|
| Initialize poetry project | `pyproject.toml` with all deps |
| Docker Compose setup | PG+TimescaleDB, Redis, Kafka, Zookeeper, MLflow |
| TimescaleDB schema | `batches` + `process_data` hypertable |
| Alembic migrations | Initial migration file |
| pytest + CI | GitHub Actions pipeline, 80% coverage gate |
| FastAPI skeleton | `src/main.py` with `/health` endpoint |

### Phase 1: M1.1 — Data Ingestion Layer
**Priority:** P0 | **Estimated:** 80 hours | **Dependencies:** Phase 0

| Task | Deliverable |
|------|------------|
| OPC-UA client | `asyncua`-based async client for DCS/SCADA |
| Kafka producer | Publish sensor readings to `bioprocess.sensor-data` topic |
| Kafka consumer | Consume + write to TimescaleDB with validation |
| Pydantic schemas | `SensorReading`, `BatchRecord` with range validation |
| Retry / DLQ | Exponential backoff on OPC-UA disconnect; dead-letter queue for malformed msgs |
| Unit tests | >80% coverage on ingestion components |

### Phase 2: M1.2 — Batch Analytics Engine
**Priority:** P0 | **Estimated:** 120 hours | **Dependencies:** Phase 1

| Task | Deliverable |
|------|------------|
| `BatchAnalyzer.compare_batches()` | DataFrame with aligned time-series per metric |
| `BatchAnalyzer.identify_golden_batch()` | Scoring algorithm returning best batch_id |
| `BatchAnalyzer.multivariate_analysis()` | PCA + PLS via scikit-learn, Dict with results |
| `BatchAnalyzer.calculate_deviation_score()` | Float score vs. reference batch |
| SPC chart generator | Western Electric rules, Plotly charts |
| Time-series alignment | DTW or interpolation-based alignment utility |
| Correlation matrix | Root cause analysis helper |
| Unit tests | >80% coverage, synthetic batch data fixtures |

### Phase 3: M1.3 — Predictive Models
**Priority:** P1 | **Estimated:** 160 hours | **Dependencies:** Phases 1 + 2

| Task | Deliverable |
|------|------------|
| Feature engineering pipeline | Transforms raw process_data → ML-ready features |
| `TiterPredictor` (XGBoost) | R² > 0.85 by Day 7 of 14-day culture |
| `ViabilityTrajectoryModel` (LSTM) | 24h advance warning for <80% viability |
| `ImpurityClassifier` (RF) | >90% accuracy for accept/reject |
| `DownstreamYieldModel` (GBM) | Chromatography yield prediction |
| Optuna tuning | Hyperparameter search for all models |
| MLflow tracking | Experiment logging, model registry |
| Prediction API endpoints | Served via FastAPI, loaded from MLflow |
| Drift detection | Monitor prediction accuracy, trigger retraining |
| Tests | Unit + integration, accuracy assertions on held-out data |

### Phase 4: M1.4 — Automated Reporting
**Priority:** P1 | **Estimated:** 60 hours | **Dependencies:** Phase 2

| Task | Deliverable |
|------|------------|
| PDF template | ReportLab/WeasyPrint batch report layout |
| Auto-generation trigger | Event-driven on batch completion |
| Electronic signatures | 21 CFR Part 11 compliant sign-off workflow |
| Audit trail | Immutable log, SHA-256 raw data checksums |
| Weekly/monthly summaries | Aggregated trend reports |
| LIMS integration | REST API calls to LabWare/Thermo for analytical data |
| Tests | Report generation, signature flow |

### Phase 5: M1.5 — API Endpoints
**Priority:** P0 | **Estimated:** 40 hours | **Dependencies:** Phases 2 + 3

| Task | Deliverable |
|------|------------|
| `GET /batches` | List + filter (facility, product, date, status) |
| `GET /batches/{id}` | Batch detail |
| `POST /batches/{id}/predict-titer` | Call TiterPredictor, return prediction + CI |
| `GET /batches/{id}/comparison` | Call BatchAnalyzer, return comparison DataFrame |
| `WS /realtime/{bioreactor_id}/stream` | WebSocket streaming from Kafka |
| OAuth2/JWT middleware | Auth on all endpoints |
| OpenAPI docs | Auto-generated Swagger UI at `/docs` |
| Integration tests | All endpoints tested against test DB |

---

## 5. Database Schema

```sql
-- Core batch record
CREATE TABLE batches (
    batch_id          VARCHAR(50) PRIMARY KEY,
    product           VARCHAR(100),
    start_date        TIMESTAMP,
    end_date          TIMESTAMP,
    facility          VARCHAR(50),
    bioreactor_id     VARCHAR(50),
    scale_liters      FLOAT,
    final_titer_g_l   FLOAT,
    final_viability_pct FLOAT,
    quality_status    VARCHAR(20),  -- 'pending', 'released', 'rejected'
    created_at        TIMESTAMP DEFAULT NOW()
);

-- Time-series sensor + analytical data (TimescaleDB hypertable)
CREATE TABLE process_data (
    time             TIMESTAMP NOT NULL,
    batch_id         VARCHAR(50) REFERENCES batches(batch_id),
    parameter_name   VARCHAR(50),   -- 'pH', 'DO', 'temperature', 'glucose', etc.
    parameter_value  FLOAT,
    unit             VARCHAR(20),
    data_source      VARCHAR(50),   -- 'opcua', 'lims', 'manual'
    checksum         VARCHAR(64)    -- SHA-256 of raw value for data integrity
);
SELECT create_hypertable('process_data', 'time');

-- Performance indexes
CREATE INDEX idx_pd_batch    ON process_data(batch_id, time DESC);
CREATE INDEX idx_pd_param    ON process_data(parameter_name, time DESC);

-- Immutable audit trail (GMP compliance)
CREATE TABLE audit_log (
    id               BIGSERIAL PRIMARY KEY,
    event_time       TIMESTAMP DEFAULT NOW(),
    user_id          VARCHAR(100),
    action           VARCHAR(100),  -- 'data_transform', 'model_predict', 'report_sign'
    entity_type      VARCHAR(50),
    entity_id        VARCHAR(100),
    details          JSONB,
    ip_address       VARCHAR(45)
);
```

---

## 6. API Design

**Base prefix:** `/api/v1/bioprocess`

| Method | Path | Description |
|--------|------|-------------|
| GET | `/batches` | List batches; filters: `facility`, `product`, `start_date`, `end_date`, `status`; default limit 100 |
| GET | `/batches/{batch_id}` | Full batch detail including process summary |
| POST | `/batches/{batch_id}/predict-titer` | Predict final titer; body: `{ "prediction_day": int }` |
| GET | `/batches/{batch_id}/comparison` | Compare vs. references; query: `reference_batches` (optional list) |
| WS | `/realtime/{bioreactor_id}/stream` | WebSocket: live sensor stream from Kafka |

**Response envelope:**
```json
{
  "success": true,
  "data": { ... },
  "error": null,
  "meta": { "total": 100, "page": 1, "limit": 20 }
}
```

---

## 7. Key Performance Targets

| Metric | Target |
|--------|--------|
| Data ingestion latency | < 5 seconds (OPC-UA → TimescaleDB) |
| Batch report generation | < 10 minutes after batch completion |
| Titer prediction R² | > 0.85 by Day 7 of 14-day culture |
| Viability early warning | 24 hours before drop below 80% |
| Impurity classifier accuracy | > 90% for accept/reject decision |
| System uptime | > 99.5% (excluding scheduled maintenance) |
| Data loss events | Zero per quarter |
| Test coverage | ≥ 80% across all module code |

---

## 8. GMP / Regulatory Compliance

**Applicable regulations:** FDA 21 CFR Part 11 · EU GMP Annex 11 · GAMP 5

| Requirement | Implementation |
|------------|----------------|
| Audit trails | Immutable `audit_log` table; every data transform logged |
| Electronic signatures | Sign-off workflow in `reporting/` with user identity + timestamp |
| Version control | All scripts + models in Git; production use requires validation tag |
| Data integrity | SHA-256 checksums on all raw data stored in `process_data.checksum` |
| Model validation | IQ/OQ/PQ documentation required before production model deployment |
| Access control | OAuth2/JWT; role-based permissions (read / analyst / approver) |

---

## 9. Key Design Decisions

| Decision | Choice | Rationale |
|----------|--------|-----------|
| Time-series storage | TimescaleDB hypertables | Automatic time partitioning; compressed chunks; native time aggregation |
| Streaming | Kafka | Sub-5s latency; replay capability; decouples producers from consumers |
| OPC-UA library | `asyncua` | Async-native; supports modern OPC-UA security profiles |
| Titer model | XGBoost | Tabular process data; high interpretability via SHAP; meets R² target in trials |
| Viability model | LSTM (PyTorch) | Sequential dynamics; captures temporal patterns OPC-UA can't |
| Model serving | MLflow + FastAPI | Versioned registry; instant rollback; no model binaries in Git |
| PDF generation | ReportLab (primary) | Mature, GMP-used library; full layout control; no browser dependency |
| Auth | OAuth2 + JWT | Industry standard; supports OIDC for SSO integration |

---

## 10. Testing Strategy

```
tests/
├── unit/          # No DB, no network. Mock all I/O.
├── integration/   # Requires: docker compose up -d
│   ├── test_ingestion_pipeline.py   # Kafka → TimescaleDB round-trip
│   ├── test_api_endpoints.py        # FastAPI TestClient against test DB
│   └── test_model_serving.py        # MLflow model load + prediction
└── conftest.py    # Fixtures: test DB, sample batch data, mock Kafka
```

**Coverage gate:** 80% enforced in CI (`--cov-fail-under=80`)

**Model accuracy tests:** Use held-out synthetic batch dataset (generated in `conftest.py`). Assert:
- TiterPredictor: R² > 0.85
- ImpurityClassifier: accuracy > 0.90
- ViabilityModel: alert raised ≥ 24h before simulated viability drop

**TDD workflow:**
1. Write test (RED) → 2. Minimal implementation (GREEN) → 3. Refactor → 4. Verify coverage
