# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

---

## Project: BioproSense Platform — Module 1: Bioprocess Data Analytics Engine

Python-based enterprise analytics framework for biopharmaceutical manufacturing operations. Built with FastAPI, TimescaleDB, Kafka, and MLflow. GMP-compliant (21 CFR Part 11 / EU GMP Annex 11).

---

## Common Commands

```bash
# Install dependencies
poetry install

# Run all tests with coverage (80% threshold enforced)
pytest --cov=src --cov-report=term-missing --cov-fail-under=80

# Run a single test file
pytest tests/unit/test_batch_analyzer.py -v

# Run a single test by name
pytest -k "test_titer_prediction_accuracy" -v

# Start infrastructure (PostgreSQL/TimescaleDB, Redis, Kafka, MLflow)
docker compose up -d

# Apply database migrations
alembic upgrade head

# Generate a new migration
alembic revision --autogenerate -m "description"

# Start FastAPI dev server
uvicorn src.main:app --reload --port 8000

# Open MLflow model tracking UI
mlflow ui --port 5000

# Lint and format
ruff check src/ tests/
ruff format src/ tests/

# Type checking
mypy src/
```

---

## Architecture

### Data Flow (Module 1)

```
OPC-UA / SCADA / LIMS sources
        ↓
Kafka Streaming Layer  (1 Hz+ ingestion, <5s latency target)
        ↓
TimescaleDB hypertables  (batches, process_data)
        ↓
BatchAnalyzer  (comparison, SPC, PCA/PLS, golden batch identification)
        ↓
Predictive Models  (XGBoost titer, LSTM viability, RF impurity)
        ↓
FastAPI REST + WebSocket endpoints
        ↓
PDF Reports (auto-generated, 21 CFR Part 11 signed)
```

### Directory Structure (once scaffolded)

```
src/
├── main.py                     # FastAPI application entrypoint
├── core/
│   ├── config.py               # Settings (pydantic-settings)
│   ├── database.py             # SQLAlchemy async engine + TimescaleDB
│   ├── auth.py                 # OAuth2/JWT middleware
│   └── audit.py               # Immutable audit trail logging
├── modules/
│   └── bioprocess/
│       ├── ingestion/          # OPC-UA client, Kafka producer/consumer
│       ├── analytics/          # BatchAnalyzer, SPC, PCA/PLS
│       ├── models/             # TiterPredictor, ViabilityLSTM, ImpurityClassifier
│       └── reporting/          # PDF generation, LIMS integration
├── api/
│   └── v1/
│       └── bioprocess.py       # FastAPI router (/api/v1/bioprocess/*)
└── schemas/
    └── bioprocess.py           # Pydantic request/response models

tests/
├── unit/                       # Pure function tests, no DB/network
├── integration/                # Tests against real DB + Kafka (docker compose)
└── conftest.py                 # Fixtures (test DB, mock Kafka, sample batches)

docker/
├── Dockerfile
└── docker-compose.yml          # PostgreSQL+TimescaleDB, Redis, Kafka, MLflow

migrations/                     # Alembic migration files
mlruns/                         # MLflow local tracking (gitignored)
```

---

## Key Conventions

### Database
- All time-series data uses **TimescaleDB hypertables** — never plain PostgreSQL tables for sensor data.
- Schema lives in `migrations/`. Never modify `process_data` or `batches` tables directly — always use `alembic revision`.
- `process_data` is partitioned by `time` column; always include time range filters in queries for performance.

### Data Validation
- All API inputs validated with **Pydantic** at the boundary. No raw dict parsing inside modules.
- Sensor data validated against expected ranges before writing to DB (data validation pipeline in `src/modules/bioprocess/ingestion/`).

### ML Models
- All models tracked and versioned in **MLflow** — never commit `.pkl`, `.pt`, or other model binaries to Git.
- Load models via `mlflow.pyfunc.load_model()` using registered model names.
- Retraining is triggered programmatically; model promotion to "Production" requires manual MLflow registry approval.

### GMP / 21 CFR Part 11 Compliance
- Every data transformation that touches batch or sensor data must write an entry to the audit trail (`src/core/audit.py`). Audit records are immutable (append-only table).
- Raw data files must be checksummed with SHA-256 on ingest; store checksum in `process_data.checksum`.
- Batch reports require electronic signature before finalization — see `src/modules/bioprocess/reporting/`.
- All analysis scripts and models must be versioned in Git with validation tags before use in production.

### Immutability
- Never mutate existing data objects in-place. Return new instances (dataclasses, Pydantic models, or `copy()`).
- DataFrame transformations: always return new DataFrames; do not use `inplace=True`.

### Error Handling
- Handle errors explicitly at every layer. FastAPI endpoints return structured error responses (never raw exceptions).
- Kafka consumers implement dead-letter queues for malformed messages.
- OPC-UA disconnects trigger automatic retry with exponential backoff.

---

## API Prefix

All Module 1 endpoints are mounted at `/api/v1/bioprocess/`.

WebSocket streaming: `ws://host/api/v1/bioprocess/realtime/{bioreactor_id}/stream`

---

## Testing Notes

- **Unit tests** (`tests/unit/`): pure functions only, no external dependencies. Use `pytest-mock` for isolation.
- **Integration tests** (`tests/integration/`): require `docker compose up -d` to be running. Marked with `@pytest.mark.integration`.
- Run only unit tests: `pytest tests/unit/ -v`
- Coverage threshold: 80% enforced in CI. Do not lower this value.
- Model accuracy tests use synthetic batch data generated by `tests/conftest.py` fixtures.

---

## Regulatory References

- FDA 21 CFR Part 11 — electronic records and signatures
- EU GMP Annex 11 — computerized systems
- GAMP 5 — software validation guidance

See `PLAN.md` for full compliance checklist.
