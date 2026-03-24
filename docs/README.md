# BioProSense Platform — Documentation

## Quick Start

### Prerequisites

- Python 3.12+
- Node.js 18+ and npm
- Docker and Docker Compose
- `uv` package manager (Python)

### 1. Clone and configure

```bash
cp .env.template .env
# Edit .env with your database credentials and settings
```

### 2. Start infrastructure services

```bash
docker compose -f docker/docker-compose.yml up -d
```

This starts PostgreSQL (with TimescaleDB), Redis, Kafka, and MLflow.

### 3. Install backend dependencies

```bash
uv sync
```

### 4. Run database migrations

```bash
uv run alembic upgrade head
```

### 5. Start the backend

```bash
uv run uvicorn src.main:app --reload --host 0.0.0.0 --port 8000
```

The API is available at `http://localhost:8000`. Interactive docs at `http://localhost:8000/docs`.

### 6. Install and start the frontend

```bash
cd frontend
cp .env.template .env
npm install
npm run dev
```

The dashboard is available at `http://localhost:5173`.

---

## Project Structure

```
src/                    Backend (Python / FastAPI)
├── api/v1/             REST API endpoints
├── core/               Auth, config, database, caching
├── models/             SQLAlchemy ORM models
├── schemas/            Pydantic request/response schemas
└── modules/
    └── bioprocess/     Module 1: Bioprocess Analytics
        ├── analytics/  Batch analysis, SPC, correlation
        ├── models/     ML predictive models
        ├── reporting/  GMP-compliant reports
        └── synthetic/  Synthetic data generation

frontend/               Frontend (React / TypeScript)
├── src/
│   ├── core/           API client, auth, routing, theme
│   ├── shared/         Reusable components, hooks, utils
│   ├── layout/         AppShell, Header, Sidebar
│   └── modules/
│       └── module1/    Bioprocess Analytics pages
└── tests/              Unit, integration, E2E tests
```

---

## Running Tests

### Backend

```bash
# All tests
uv run pytest

# By category
uv run pytest -m unit
uv run pytest -m integration
uv run pytest -m property

# Single file
uv run pytest tests/unit/test_scenario_engine.py -v
```

### Frontend

```bash
cd frontend

# Unit tests
npx vitest --run

# E2E tests (requires running backend)
npx playwright test
```

---

## API Documentation

- **Interactive docs:** `http://localhost:8000/docs` (Swagger UI)
- **Synthetic Data API:** [docs/api/synthetic-data-api.md](api/synthetic-data-api.md)

---

## Key Concepts

### Roles

| Role       | Permissions                                              |
|------------|----------------------------------------------------------|
| `reader`   | View batches, reports, and predictions                   |
| `analyst`  | All reader permissions + generate synthetic data, reports |
| `approver` | All analyst permissions + sign reports                   |
| `admin`    | Full access including user management and data deletion  |

### Synthetic Data

The synthetic data engine generates realistic bioprocess batch data for testing and development. See the [Synthetic Data API docs](api/synthetic-data-api.md) for endpoint details.

### Module Architecture

The frontend supports 9 modules. Currently only Module 1 (Bioprocess Data Analytics) is active. Modules 2–9 are registered as disabled placeholders. See the [Module Development Guide](module-development-guide.md) for adding new modules.
